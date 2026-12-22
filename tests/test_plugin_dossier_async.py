"""Regression tests for non-blocking async plugin dossiers, Explorer in-flight deduplication, and LRU cache."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from pathlib import Path
import threading
import time
from typing import Any

import pytest
from rich.text import Text
from textual.widgets import Static

from folio.app import (
    MAX_PLUGIN_DOSSIER_CACHE,
    FolioApp,
    PluginDossierMessage,
)
from folio.plugins import DossierPluginResult, LoadedPlugin, PluginRegistry
from folio.explorer_widgets import ExplorerFilesFinderPane
from folio.widgets import DossierInspector, FolioTree


class _SlowGatePlugin:
    """Plugin with controllable gate/delay to test non-blocking workers and deduplication."""

    api_version: int = 1
    id: str = "a2l"
    label: str = "A2L Analyzer"
    extensions: tuple[str, ...] = (".a2l",)

    def __init__(self, *, delay: float = 0.0, gate: threading.Event | None = None) -> None:
        self.delay = delay
        self.gate = gate
        self.started = threading.Event()
        self.calls: list[tuple[str, int, str]] = []
        self.threads: list[int] = []
        self._lock = threading.Lock()

    def matches(self, path: Path) -> bool:
        return path.suffix.lower() == ".a2l"

    def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Text:
        with self._lock:
            self.calls.append((str(path), width, str(pal.get("accent", ""))))
            self.threads.append(threading.get_ident())
        self.started.set()
        if self.gate is not None:
            self.gate.wait(timeout=5.0)
        if self.delay > 0:
            time.sleep(self.delay)
        return Text(f"A2L Dossier: {path.name} (w={width})")

    def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
        return None


def _registry(plug: Any) -> PluginRegistry:
    loaded = LoadedPlugin(
        id=plug.id,
        label=plug.label,
        api_version=1,
        extensions=plug.extensions,
        entry_point="a2l",
        plugin=plug,
    )
    return PluginRegistry(plugins=(loaded,), diagnostics=(), disabled=False)


def _dossier_plain(app: FolioApp) -> str:
    body = app.query_one("#inspector", DossierInspector).query_one("#inspector-body", Static)
    rendered = body.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


async def _wait_until(
    pilot: Any,
    predicate: Callable[[], bool],
    *,
    timeout: float = 5.0,
    step: float = 0.03,
    desc: str = "condition",
) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        if predicate():
            return
        if loop.time() >= deadline:
            raise AssertionError(f"Timed out after {timeout:.1f}s waiting for {desc}")
        await pilot.pause(step)


@pytest.mark.asyncio
async def test_workbench_plugin_dossier_is_async_non_blocking_and_deduped(
    tmp_path: Path,
) -> None:
    """Workbench selecting a slow .a2l file must not block the UI thread and must dedupe in-flight refreshes."""
    root = tmp_path / "wb_proj"
    root.mkdir()
    (root / "ecu.a2l").write_text("ASAP2_VERSION 1 71\n", encoding="utf-8")
    (root / "notes.txt").write_text("plain text\n", encoding="utf-8")

    gate = threading.Event()
    plug = _SlowGatePlugin(gate=gate)
    app = FolioApp(
        initial_path=str(root),
        bookmarks_path=tmp_path / "bm.json",
        explore=False,
        layout_mode="big",
        fs_watch_enabled=False,
        plugin_registry=_registry(plug),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        ui_tid = threading.get_ident()
        await _wait_until(pilot, lambda: app.root is not None and not app.scan_running, desc="scan")
        tree = app.query_one("#tree", FolioTree)
        idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "ecu.a2l")

        t0 = time.perf_counter()
        tree._move(idx)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # UI selection must return immediately instead of waiting on the 5s gated plugin.
        assert elapsed_ms < 1500.0, f"Workbench selection blocked UI thread for {elapsed_ms:.1f} ms"

        # Pending state + [I] Inspect chip visible immediately while worker is blocked on gate.
        pending_plain = _dossier_plain(app)
        assert "Reading bounded preview" in pending_plain
        assert "[I] Inspect" in pending_plain

        await _wait_until(pilot, plug.started.is_set, desc="worker start")
        assert plug.threads and ui_tid not in plug.threads

        # Repeated refresh_surfaces while in-flight must NOT spawn duplicate workers.
        app.refresh_surfaces()
        app.refresh_surfaces()
        await pilot.pause(0.05)
        assert len(plug.calls) == 1

        # Release worker gate and verify dossier renders and caches cleanly.
        gate.set()
        await _wait_until(
            pilot,
            lambda: "A2L Dossier: ecu.a2l" in _dossier_plain(app),
            desc="rendered A2L dossier",
        )
        assert len(plug.calls) == 1

        # Subsequent refresh_surfaces hits UI-thread LRU cache (zero extra plugin calls).
        app.refresh_surfaces()
        await pilot.pause(0.05)
        assert len(plug.calls) == 1


@pytest.mark.asyncio
async def test_workbench_rapid_navigation_cancels_stale_plugin_worker(
    tmp_path: Path,
) -> None:
    """Moving off a slow .a2l file before its worker finishes ignores the stale result."""
    root = tmp_path / "nav_proj"
    root.mkdir()
    (root / "slow.a2l").write_text("ASAP2_VERSION 1 71\n", encoding="utf-8")
    (root / "readme.txt").write_text("instant plain preview\n", encoding="utf-8")

    gate = threading.Event()
    plug = _SlowGatePlugin(gate=gate)
    app = FolioApp(
        initial_path=str(root),
        bookmarks_path=tmp_path / "bm.json",
        explore=False,
        layout_mode="big",
        fs_watch_enabled=False,
        plugin_registry=_registry(plug),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        await _wait_until(pilot, lambda: app.root is not None and not app.scan_running, desc="scan")
        tree = app.query_one("#tree", FolioTree)
        a2l_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "slow.a2l")
        txt_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "readme.txt")

        tree._move(a2l_idx)
        await _wait_until(pilot, plug.started.is_set, desc="slow worker start")

        # Navigate away while worker is still blocked.
        tree._move(txt_idx)
        await pilot.pause(0.05)
        assert "instant plain preview" in _dossier_plain(app)

        # Release old worker: stale generation must NOT overwrite readme.txt preview or poison cache.
        gate.set()
        await pilot.pause(0.10)
        assert "instant plain preview" in _dossier_plain(app)
        assert "A2L Dossier: slow.a2l" not in _dossier_plain(app)
        assert app._plugin_dossier_cache == {}


@pytest.mark.asyncio
async def test_pane_b_plugin_dossier_is_async_and_non_blocking(
    tmp_path: Path,
) -> None:
    """Dual Pane B dispatches plugin dossier rendering off the UI thread and updates cleanly."""
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    (dir_a / "notes.txt").write_text("pane A\n", encoding="utf-8")
    (dir_b / "cal.a2l").write_text("ASAP2_VERSION 1 71\n", encoding="utf-8")

    gate = threading.Event()
    plug = _SlowGatePlugin(gate=gate)
    app = FolioApp(
        initial_path=str(dir_a),
        bookmarks_path=tmp_path / "bm.json",
        explore=False,
        layout_mode="big",
        fs_watch_enabled=False,
        plugin_registry=_registry(plug),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        ui_tid = threading.get_ident()
        await _wait_until(pilot, lambda: app.root is not None and not app.scan_running, desc="scan")
        app.action_toggle_dual_split()
        await pilot.pause(0.05)
        app.pane_b_load_dir(str(dir_b), refresh=True)
        app.action_focus_pane_b()
        await pilot.pause(0.05)

        entries = app._pane_b_entries()
        idx = next(i for i, e in enumerate(entries) if e.name == "cal.a2l")
        t0 = time.perf_counter()
        app.pane_b_set_cursor(idx)
        app.refresh_surfaces()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 1500.0, f"Pane B selection blocked UI thread for {elapsed_ms:.1f} ms"
        assert "Reading bounded preview" in _dossier_plain(app)

        await _wait_until(pilot, plug.started.is_set, desc="pane B worker start")
        assert ui_tid not in plug.threads

        # Duplicate refresh while running stays deduped.
        app.refresh_surfaces()
        await pilot.pause(0.05)
        assert len(plug.calls) == 1

        gate.set()
        await _wait_until(
            pilot,
            lambda: "A2L Dossier: cal.a2l" in _dossier_plain(app),
            desc="pane B rendered dossier",
        )
        assert "PANE B DOSSIER" in _dossier_plain(app)


@pytest.mark.asyncio
async def test_explorer_in_flight_worker_not_respawned_by_refresh_or_fs_watch(
    tmp_path: Path,
) -> None:
    """Explorer must NOT cancel/re-spawn an in-flight plugin worker on refresh_surfaces or unrelated fs_watch."""
    root = tmp_path / "exp_proj"
    root.mkdir()
    (root / "ecu.a2l").write_text("ASAP2_VERSION 1 71\n", encoding="utf-8")

    gate = threading.Event()
    plug = _SlowGatePlugin(gate=gate)
    app = FolioApp(
        initial_path=str(root),
        bookmarks_path=tmp_path / "bm.json",
        explore=True,
        layout_mode="big",
        fs_watch_enabled=False,
        plugin_registry=_registry(plug),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        # Let Explorer mount settle its initial #explorer-center focus before focusing #explorer-right.
        await _wait_until(
            pilot,
            lambda: app.focused is not None
            and any(getattr(f, "name", "") == "ecu.a2l" for f in app.explorer_right_listing.files),
            desc="explorer mount and right listing",
        )
        await pilot.pause(0.05)
        right = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        app.explorer_right_cursor = next(
            i for i, f in enumerate(app.explorer_right_listing.files) if getattr(f, "name", "") == "ecu.a2l"
        )
        right.focus()
        await _wait_until(pilot, lambda: right.has_focus, desc="explorer-right focus")
        app._refresh_explorer_dossier()

        # Wait until debounce fires and worker 1 is genuinely IN FLIGHT.
        await _wait_until(pilot, plug.started.is_set, desc="explorer worker 1 start")
        assert app._explorer_preview_in_flight is True
        assert app._explorer_preview_timer is None
        assert len(plug.calls) == 1

        # Trigger repeated refresh_surfaces AND simulate unrelated fs_watch resetting _explorer_dossier_sig.
        app.refresh_surfaces()
        app._explorer_dossier_sig = None
        app._refresh_explorer_dossier()
        await pilot.pause(0.15)  # Past EXPLORER_PREVIEW_DEBOUNCE_S
        assert len(plug.calls) == 1, f"In-flight Explorer worker was re-spawned ({len(plug.calls)} calls)"

        # Release gate -> worker 1 completes and updates the UI.
        gate.set()
        await _wait_until(
            pilot,
            lambda: "A2L Dossier: ecu.a2l" in _dossier_plain(app),
            desc="explorer worker 1 completion",
        )
        assert app._explorer_preview_in_flight is False
        assert len(plug.calls) == 1


@pytest.mark.asyncio
async def test_plugin_dossier_cache_uses_lru_eviction_and_rejects_stale_palette(
    tmp_path: Path,
) -> None:
    """_plugin_dossier_cache evicts only the LRU entry at capacity and ignores stale-palette messages."""
    root = tmp_path / "lru_proj"
    root.mkdir()
    a2l = root / "ecu.a2l"
    a2l.write_text("ASAP2_VERSION 1 71\n", encoding="utf-8")

    plug = _SlowGatePlugin()
    reg = _registry(plug)
    loaded = reg.plugins[0]
    app = FolioApp(
        initial_path=str(root),
        bookmarks_path=tmp_path / "bm.json",
        explore=False,
        layout_mode="big",
        fs_watch_enabled=False,
        plugin_registry=reg,
    )

    async with app.run_test(size=(148, 36)) as pilot:
        await _wait_until(pilot, lambda: app.root is not None and not app.scan_running, desc="scan")
        app._plugin_dossier_cache.clear()

        # Fill cache to capacity (MAX_PLUGIN_DOSSIER_CACHE).
        keys = [
            ("a2l", f"/tmp/f_{i}.a2l", 1.0, 100, 48, app.palette_name)
            for i in range(MAX_PLUGIN_DOSSIER_CACHE)
        ]
        for idx, k in enumerate(keys):
            app._plugin_cache_put(
                k,
                DossierPluginResult(renderable=Text(f"R{idx}"), plugin_id="a2l", label="A2L", error=None),
            )
        assert len(app._plugin_dossier_cache) == MAX_PLUGIN_DOSSIER_CACHE

        # Touch keys[0] so keys[1] becomes the least-recently-used entry.
        assert app._plugin_cache_get(keys[0]) is not None

        extra_key = ("a2l", "/tmp/extra.a2l", 1.0, 100, 48, app.palette_name)
        app._plugin_cache_put(
            extra_key,
            DossierPluginResult(renderable=Text("EXTRA"), plugin_id="a2l", label="A2L", error=None),
        )
        assert len(app._plugin_dossier_cache) == MAX_PLUGIN_DOSSIER_CACHE
        assert keys[0] in app._plugin_dossier_cache
        assert keys[1] not in app._plugin_dossier_cache
        assert extra_key in app._plugin_dossier_cache

        # Stale palette PluginDossierMessage must not poison _plugin_dossier_cache.
        stale_key = ("a2l", str(a2l), 1.0, 100, 48, "__stale_palette__")
        app.on_plugin_dossier_message(
            PluginDossierMessage(
                app._plugin_dossier_gen,
                "workbench",
                str(a2l),
                1.0,
                100,
                DossierPluginResult(renderable=Text("STALE"), plugin_id="a2l", label="A2L", error=None),
                loaded,
                stale_key,
            )
        )
        assert stale_key not in app._plugin_dossier_cache
