"""Independent blind UI & integration tests for folio v2.3 increment 2 (Group `ui`).

Covers R-PLGU-001 through R-PLGU-010 and Stage E3 findings F-1 through F-7 strictly
from the frozen contracts in `.dev-flow-v2.3/inc-2/` (`01-requirements.md`, `graph.md`,
`interfaces.md`, `03-rulings.md`) without reading the `inc-2` implementation.

All operator state (home directory, bookmarks, tools, clipboard, environment,
entry-point discovery) is isolated by an autouse fixture. New `inc-2` helpers are
reached inside test bodies (never imported at module top) so every test collects
cleanly and fails authentically RED on base commit `ff142af`.
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping
import importlib.metadata
import os
from pathlib import Path
import stat
import threading
from types import MappingProxyType
from typing import Any, Callable

import pytest
from rich.cells import cell_len
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual.command import CommandInput, CommandList, CommandPalette
from textual.content import Content
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static

import folio.app as app_mod
from folio.actions import ActionResult
from folio.app import ExplorerPreviewMessage, FolioApp, FolioCommands
from folio.explorer import AnchorRoot, FindHit
from folio.fs_safe import is_network_path
from folio.models import Entry, norm_key
from folio.op_modals import HelpModal, KEYMAP_SECTIONS
from folio.plugins import (
    DossierPluginResult,
    LoadedPlugin,
    MIN_DOSSIER_WIDTH,
    PLUGIN_API_VERSION,
    PLUGIN_DISABLE_ENV,
    PLUGIN_ENTRY_POINT_GROUP,
    PluginDiagnostic,
    PluginRegistry,
)
from folio.search import ContentHit, FileMatch, MatchExcerpt
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane
from folio.widgets import (
    DossierInspector,
    FolioTree,
    KeyLegendBar,
    QuickDock,
    SecondaryFolderPane,
    TopBar,
)


# ---------------------------------------------------------------------------
# Operator state isolation (Rule 4 — never touch real clipboard/home/config)
# ---------------------------------------------------------------------------

_BIDI_CHARS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
_HOSTILE_ESCAPES = (
    "\x1b]52;c;YQ==\x07"
    "\x1b[31;1m"
    "\x9b32m"
    "\x07\x08"
    + _BIDI_CHARS
)


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate every test from real clipboard, home dir, env flags, and installed plugins."""
    folio_home = tmp_path / "_isolated_folio_home"
    user_home = tmp_path / "_isolated_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    (user_home / ".config").mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("FOLIO_HOME", str(folio_home))
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.setenv("USERPROFILE", str(user_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(user_home / ".config"))
    monkeypatch.setenv("APPDATA", str(user_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(user_home / "AppData" / "Local"))
    monkeypatch.delenv(PLUGIN_DISABLE_ENV, raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for key in list(os.environ):
        if key.casefold().startswith("onedrive"):
            monkeypatch.delenv(key, raising=False)

    copied: list[str] = []

    def _safe_copy(text: str, **_kwargs: Any) -> ActionResult:
        copied.append(text)
        return ActionResult(True, "Copied (isolated)", backend="mock")

    if hasattr(app_mod, "copy_text_to_clipboard"):
        monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _safe_copy)

    # Isolate entry_points for folio.plugins by default so host-installed packages
    # never leak into blind tests; individual tests override monkeypatch as needed.
    orig_ep = importlib.metadata.entry_points

    def _isolated_entry_points(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP:
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _isolated_entry_points)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


# ---------------------------------------------------------------------------
# Reusable test doubles (plugins, entry points, screens) & UI helpers
# ---------------------------------------------------------------------------


def _assert_clean_text(text: str, *, allow_newlines: bool = False) -> None:
    """Assert text has no ESC, C0/C1 control characters, or Unicode bidi overrides."""
    assert "\x1b" not in text, f"ESC leaked in {text!r}"
    for ch in text:
        code = ord(ch)
        if allow_newlines and ch == "\n":
            continue
        assert not (0x00 <= code <= 0x1F or code == 0x7F), (
            f"C0/DEL U+{code:04X} leaked in {text!r}"
        )
        assert not (0x80 <= code <= 0x9F), f"C1 U+{code:04X} leaked in {text!r}"
        assert not (
            0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069
        ), f"bidi U+{code:04X} leaked in {text!r}"


class _FakeEntryPoint:
    """Minimal importlib.metadata.EntryPoint stand-in for discovery tests."""

    def __init__(
        self,
        name: str,
        value: str,
        target: Any = None,
        *,
        load_error: Exception | None = None,
    ) -> None:
        self.name = name
        self.value = value
        self._target = target
        self._load_error = load_error

    def load(self) -> Any:
        if self._load_error is not None:
            raise self._load_error
        return self._target


class _InspectScreen(Screen[Any]):
    """Real non-modal Textual Screen returned by test plugins."""

    def __init__(
        self,
        target_path: Path,
        pal: Mapping[str, str],
        *,
        tag: str = "plugin-screen",
    ) -> None:
        super().__init__()
        self.target_path = target_path
        self.received_pal = pal
        self.tag = tag

    def compose(self) -> Any:
        yield Static(f"{self.tag}: {self.target_path.name}", id="plugin-screen-body")


class _TestPlugin:
    """Configurable compliant v1 FolioPlugin recording all host invocations."""

    def __init__(
        self,
        *,
        plugin_id: str = "s19",
        label: str = "S19 Inspector",
        api_version: Any = PLUGIN_API_VERSION,
        extensions: tuple[str, ...] = (".s19", ".hex"),
        match_fn: Callable[[Path], Any] | None = None,
        dossier_fn: Callable[[Path, int, Mapping[str, str]], Any] | None = None,
        screen_fn: Callable[[Path, Mapping[str, str]], Any] | None = None,
    ) -> None:
        self.id = plugin_id
        self.label = label
        self.api_version = api_version
        self.extensions = extensions
        self._match_fn = match_fn
        self._dossier_fn = dossier_fn
        self._screen_fn = screen_fn
        self.match_calls: list[Path] = []
        self.dossier_calls: list[tuple[Path, int, Mapping[str, str], int]] = []
        self.screen_calls: list[tuple[Path, Mapping[str, str]]] = []

    def matches(self, path: Path) -> Any:
        self.match_calls.append(path)
        if self._match_fn is not None:
            return self._match_fn(path)
        return path.suffix.lower() in self.extensions

    def render_dossier(
        self,
        path: Path,
        width: int,
        pal: Mapping[str, str],
    ) -> Any:
        self.dossier_calls.append((path, width, pal, threading.get_ident()))
        if self._dossier_fn is not None:
            return self._dossier_fn(path, width, pal)
        accent = pal.get("accent", "#ffffff")
        txt = Text()
        txt.append(f"S19 Records: 42 ({path.name})\n", style="bold")
        txt.append(f"Entry: 0x08000000 · Accent: {accent}")
        return txt

    def open_screen(self, path: Path, pal: Mapping[str, str]) -> Any:
        self.screen_calls.append((path, pal))
        if self._screen_fn is not None:
            return self._screen_fn(path, pal)
        return _InspectScreen(path, pal, tag=f"screen-{self.id}")


def _loaded(
    plugin: _TestPlugin,
    *,
    entry_point: str | None = None,
    label_override: str | None = None,
) -> LoadedPlugin:
    return LoadedPlugin(
        id=plugin.id,
        label=plugin.label if label_override is None else label_override,
        api_version=PLUGIN_API_VERSION,
        extensions=plugin.extensions,
        entry_point=entry_point or plugin.id,
        plugin=plugin,
    )


def _registry(
    *plugins: LoadedPlugin,
    diagnostics: tuple[PluginDiagnostic, ...] = (),
    disabled: bool = False,
) -> PluginRegistry:
    return PluginRegistry(
        plugins=tuple(plugins),
        diagnostics=diagnostics,
        disabled=disabled,
    )


def _make_app(
    tmp_path: Path,
    initial_path: str | Path | None = None,
    *,
    empty: bool = False,
    explore: bool = False,
    layout_mode: str = "compact",
    no_plugins: bool = False,
    plugin_registry: PluginRegistry | None = None,
) -> FolioApp:
    kwargs: dict[str, Any] = {
        "initial_path": initial_path,
        "empty": empty,
        "bookmarks_path": tmp_path / "bookmarks.json",
        "tools_path": tmp_path / "tools.json",
        "explore": explore,
        "layout_mode": layout_mode,
        "fs_watch_enabled": False,
    }
    if no_plugins:
        kwargs["no_plugins"] = True
    if plugin_registry is not None:
        kwargs["plugin_registry"] = plugin_registry
    return FolioApp(**kwargs)


def _static_plain(widget: Static) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def _dossier_body(app: FolioApp) -> Static:
    return app.query_one("#inspector", DossierInspector).query_one(
        "#inspector-body", Static
    )


def _dossier_plain(app: FolioApp) -> str:
    return _static_plain(_dossier_body(app))


def _assert_zero_overflow(widget: Static, label: str = "widget") -> str:
    rendered = widget.render()
    plain = rendered.plain if isinstance(rendered, Text) else str(rendered)
    content_w = widget.content_region.width
    assert content_w > 0, f"{label} has non-positive content width ({content_w})"
    lines = plain.splitlines()
    assert lines, f"{label} rendered empty text"
    for idx, line in enumerate(lines):
        w = cell_len(line)
        assert w <= content_w, (
            f"{label} line {idx} overflows content_w={content_w} "
            f"(got {w} cells): {line!r}"
        )
    return plain


async def _wait_until(
    pilot: Any,
    predicate: Callable[[], bool],
    *,
    timeout: float = 6.0,
    step: float = 0.05,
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


async def _wait_for_scan(pilot: Any, app: FolioApp) -> None:
    await _wait_until(
        pilot,
        lambda: app.root is not None and not app.scan_running,
        desc="workbench scan completion",
    )
    await pilot.pause(0.05)


async def _select_tree_file(pilot: Any, app: FolioApp, name: str) -> Entry:
    """Expand root if needed and move Workbench tree cursor to the row named `name`."""
    tree = app.query_one("#tree", FolioTree)
    await _wait_until(
        pilot,
        lambda: any(e.name == name for e, _, _ in tree.rows),
        desc=f"tree row {name!r}",
    )
    idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == name)
    tree._move(idx)
    await pilot.pause(0.05)
    cur = app.selected_entry()
    assert cur is not None and cur.name == name
    return cur


async def _focus_explorer_file(pilot: Any, app: FolioApp, name: str) -> None:
    """Wait for mount-ready & Explorer right listing to hold `name`, select it, and focus `#explorer-right`."""
    await pilot.pause(0.05)
    await _wait_until(
        pilot,
        lambda: any(
            getattr(f, "name", "") == name for f in app.explorer_right_listing.files
        ),
        desc=f"explorer right listing containing {name!r}",
    )
    idx = next(
        i
        for i, f in enumerate(app.explorer_right_listing.files)
        if getattr(f, "name", "") == name
    )
    app.explorer_right_cursor = idx
    app.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
    await pilot.pause(0.05)
    app.refresh_surfaces()
    await pilot.pause(0.05)


def _find_chip_visual_span(body: Static, chip_text: str = "[I] Inspect") -> tuple[int, int, int, bool]:
    """Locate `chip_text` dynamically across rendered Strips of `#inspector-body`.

    Returns `(visual_y, cell_x0, cell_x1, has_meta_marker)` without hand-counting positions.
    """
    height = max(1, body.content_size.height, body.virtual_size.height)
    for y in range(height):
        strip = body.render_line(y)
        plain = strip.text
        pos = plain.find(chip_text)
        if pos >= 0:
            x0 = cell_len(plain[:pos])
            x1 = x0 + cell_len(chip_text)
            has_meta = False
            col = 0
            for seg in strip:
                seg_w = cell_len(seg.text)
                if seg_w > 0 and col < x1 and (col + seg_w) > x0:
                    if seg.style is not None and seg.style.meta.get("folio_plugin_inspect") is True:
                        has_meta = True
                col += seg_w
            return (y, x0, x1, has_meta)
    raise AssertionError(f"{chip_text!r} not found in rendered lines of #inspector-body")


def _sample_s19_bytes() -> str:
    return (
        "S00600004844521B\n"
        "S1130000285F245F2212226A000424290008237C2A\n"
        "S9030000FC\n"
    )


class _UIThreadOnlyDict(dict[Any, Any]):
    """Dict asserting every mutation happens strictly on the designated UI thread (F-3)."""

    def __init__(self, ui_tid: int) -> None:
        super().__init__()
        self._ui_tid = ui_tid
        self.violations: list[tuple[str, int]] = []

    def _guard(self, op: str) -> None:
        tid = threading.get_ident()
        if tid != self._ui_tid:
            self.violations.append((op, tid))
            raise AssertionError(f"Cross-thread cache mutation ({op}) from tid={tid} != ui={self._ui_tid}")

    def __setitem__(self, key: Any, value: Any) -> None:
        self._guard("__setitem__")
        super().__setitem__(key, value)

    def clear(self) -> None:
        self._guard("clear")
        super().clear()

    def pop(self, *args: Any) -> Any:
        self._guard("pop")
        return super().pop(*args)


class _HostileMapping(Mapping[str, Any]):
    """Mapping subclass whose .get() raises unconditionally to test dismiss isolation (F-4)."""

    def __getitem__(self, key: str) -> Any:
        raise RuntimeError(f"hostile __getitem__({key!r})")

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 1

    def get(self, key: str, default: Any = None) -> Any:
        raise RuntimeError("hostile dismiss mapping .get() explosion")


def _content_has_click_action(content: Any) -> bool:
    """Return True if a Textual Content or Rich Text carries any click/action style meta."""
    if isinstance(content, Content):
        for span in content.spans:
            style = span.style
            if isinstance(style, str):
                if "@click" in style or "app.quit" in style:
                    return True
            elif style is not None:
                if getattr(style, "link", None):
                    return True
                meta = getattr(style, "meta", None)
                if isinstance(meta, Mapping) and ("@click" in meta or "click" in meta):
                    return True
        return False
    if isinstance(content, Text):
        for span in content.spans:
            style = span.style
            if isinstance(style, str):
                if "@click" in style or "app.quit" in style:
                    return True
            elif isinstance(style, Style):
                if style.link:
                    return True
                if "@click" in style.meta or "click" in style.meta:
                    return True
        return False
    return False


# ===========================================================================
# R-PLGU-001 — Startup plugin discovery and diagnostic logging
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_001_zero_plugin_quiet_startup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-001/1 (T-703): Zero-plugin enabled startup stays completely quiet in EventLog."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "notes.txt").write_text("hello\n", encoding="utf-8")

    orig_ep = importlib.metadata.entry_points
    calls: list[str] = []

    def _empty_eps(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP:
            calls.append(PLUGIN_ENTRY_POINT_GROUP)
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _empty_eps)
    app = _make_app(tmp_path, root)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert PLUGIN_ENTRY_POINT_GROUP in calls
        assert app.plugin_registry == PluginRegistry(plugins=(), diagnostics=(), disabled=False)
        plugin_events = [
            (sev, msg)
            for _ts, sev, msg in app.event_log.entries
            if "plugin" in msg.replace(str(tmp_path), "").casefold()
        ]
        assert plugin_events == [], f"Unexpected plugin startup logs: {plugin_events!r}"


@pytest.mark.asyncio
async def test_r_plgu_001_loaded_plugin_summary_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-001/2 (T-703): Loaded plugin discovery logs sanitized summary at information severity."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "fw.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    orig_ep = importlib.metadata.entry_points
    plug = _TestPlugin(plugin_id="s19", label=f"S19{_HOSTILE_ESCAPES} Inspector")
    ep = _FakeEntryPoint("s19", "pkg:s19", plug)
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda *a, **kw: (ep,) if kw.get("group") == PLUGIN_ENTRY_POINT_GROUP else orig_ep(*a, **kw),
    )

    app = _make_app(tmp_path, root)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert len(app.plugin_registry.plugins) == 1
        assert app.plugin_registry.plugins[0].id == "s19"
        summary_rows = [
            (sev, msg)
            for _ts, sev, msg in app.event_log.entries
            if msg.startswith("Plugins loaded (1):")
        ]
        assert len(summary_rows) == 1, f"Expected 1 loaded summary, got {app.event_log.entries!r}"
        sev, msg = summary_rows[0]
        assert sev == "information"
        assert "S19 Inspector" in msg
        _assert_clean_text(msg)


@pytest.mark.asyncio
async def test_r_plgu_001_startup_warning_and_error_diagnostic_logging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-001/3 (T-703, T-704): Warning & error startup diagnostics log with matching severity and sanitization."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "fw.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    good = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    bad_ver = _TestPlugin(plugin_id="old", label="Old Plugin", api_version=99)
    eps = (
        _FakeEntryPoint("a_good", "pkg:good", good),
        _FakeEntryPoint("b_warn", "pkg:warn", bad_ver),
        _FakeEntryPoint(
            f"c_err{_HOSTILE_ESCAPES}",
            "pkg:boom",
            load_error=RuntimeError(f"load crash{_HOSTILE_ESCAPES} details"),
        ),
    )
    orig_ep = importlib.metadata.entry_points
    monkeypatch.setattr(
        importlib.metadata,
        "entry_points",
        lambda *a, **kw: eps if kw.get("group") == PLUGIN_ENTRY_POINT_GROUP else orig_ep(*a, **kw),
    )

    app = _make_app(tmp_path, root)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert [p.id for p in app.plugin_registry.plugins] == ["s19"]
        entries = [(sev, msg) for _ts, sev, msg in app.event_log.entries]

        assert any(sev == "information" and "Plugins loaded (1):" in msg for sev, msg in entries)
        warn_rows = [msg for sev, msg in entries if sev == "warning" and msg.startswith("Plugin [")]
        err_rows = [msg for sev, msg in entries if sev == "error" and msg.startswith("Plugin [")]
        assert len(warn_rows) >= 1, f"Expected startup warning diagnostic in {entries!r}"
        assert len(err_rows) >= 1, f"Expected startup error diagnostic in {entries!r}"
        assert any("api_version" in m for m in warn_rows)
        assert any("load crash" in m for m in err_rows)
        for msg in warn_rows + err_rows:
            _assert_clean_text(msg)

        # Defense-in-depth (F-7): direct _log_plugin_diagnostic strips raw escapes even on
        # manually constructed diagnostics that bypassed inc-1 discovery.
        raw_diag = PluginDiagnostic(
            entry_point=f"ep{_HOSTILE_ESCAPES}",
            plugin_id=f"bad{_HOSTILE_ESCAPES}id",
            severity="error",
            message=f"direct{_HOSTILE_ESCAPES}\nline2",
        )
        app._log_plugin_diagnostic(raw_diag, dedupe=False)
        last_sev, last_msg = app.event_log.entries[-1][1], app.event_log.entries[-1][2]
        assert last_sev == "error"
        assert "direct" in last_msg and "line2" in last_msg
        _assert_clean_text(last_msg)


@pytest.mark.asyncio
async def test_r_plgu_001_injected_plugin_registry_passthrough(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-001/4 (T-702): Explicit `plugin_registry` passes through verbatim with 0 entry_points calls."""
    root = tmp_path / "proj"
    root.mkdir()
    plug = _TestPlugin(plugin_id="custom", label="Custom Inspector")
    injected = _registry(
        _loaded(plug),
        diagnostics=(
            PluginDiagnostic(
                entry_point="ep_injected",
                plugin_id="ep_injected",
                severity="warning",
                message="injected warning note",
            ),
        ),
    )

    orig_ep = importlib.metadata.entry_points

    def _forbid_ep(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP or (not args and not kwargs):
            raise AssertionError("entry_points must not be called when plugin_registry is injected")
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _forbid_ep)
    app = _make_app(tmp_path, root, plugin_registry=injected)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert app.plugin_registry is injected
        entries = [(sev, msg) for _ts, sev, msg in app.event_log.entries]
        assert any(sev == "information" and "Custom Inspector" in msg for sev, msg in entries)
        assert any(sev == "warning" and "injected warning note" in msg for sev, msg in entries)


# ===========================================================================
# R-PLGU-002 — Command-line and environment disable switches at startup
# ===========================================================================


def test_r_plgu_002_cli_no_plugins_flag_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-002/1 (T-701): `main(['--no-plugins', '--empty'])` propagates `no_plugins=True` cleanly."""
    orig_ep = importlib.metadata.entry_points
    ep_calls: list[Any] = []

    def _spy_ep(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP or (not args and not kwargs):
            ep_calls.append((args, kwargs))
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _spy_ep)

    launched: list[FolioApp] = []

    def _capture_run(self: FolioApp) -> None:
        launched.append(self)
        return None

    monkeypatch.setattr(FolioApp, "run", _capture_run)

    app_mod.main(["--no-plugins", "--empty"])
    assert len(launched) == 1
    app_disabled = launched[0]
    assert app_disabled.no_plugins is True
    assert app_disabled._start_empty is True
    assert app_disabled.plugin_registry == PluginRegistry(
        plugins=(), diagnostics=(), disabled=True
    )
    assert ep_calls == []

    # Default CLI without --no-plugins keeps no_plugins=False.
    app_mod.main(["--empty"])
    assert len(launched) == 2
    assert launched[1].no_plugins is False
    assert launched[1].plugin_registry.disabled is False


@pytest.mark.asyncio
async def test_r_plgu_002_app_constructor_no_plugins_propagation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-002/2 (T-702, T-703): `FolioApp(no_plugins=True)` disables discovery and logs warning notice."""
    root = tmp_path / "proj"
    root.mkdir()
    orig_ep = importlib.metadata.entry_points
    ep_calls: list[Any] = []

    def _spy_ep(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP or (not args and not kwargs):
            ep_calls.append((args, kwargs))
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _spy_ep)

    app = _make_app(tmp_path, root, no_plugins=True)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert app.no_plugins is True
        assert app.plugin_registry == PluginRegistry(plugins=(), diagnostics=(), disabled=True)
        assert ep_calls == []
        disabled_rows = [
            (sev, msg)
            for _ts, sev, msg in app.event_log.entries
            if "Plugins disabled" in msg
        ]
        assert len(disabled_rows) == 1
        assert disabled_rows[0][0] == "warning"


@pytest.mark.asyncio
async def test_r_plgu_002_env_disable_propagation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-002/3 (T-702, T-703): `FOLIO_NO_PLUGINS=1` disables discovery and logs warning notice."""
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv(PLUGIN_DISABLE_ENV, "1")
    orig_ep = importlib.metadata.entry_points
    ep_calls: list[Any] = []

    def _spy_ep(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP or (not args and not kwargs):
            ep_calls.append((args, kwargs))
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _spy_ep)

    app = _make_app(tmp_path, root, no_plugins=False)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert app.plugin_registry == PluginRegistry(plugins=(), diagnostics=(), disabled=True)
        assert ep_calls == []
        assert any(
            sev == "warning" and "Plugins disabled" in msg
            for _ts, sev, msg in app.event_log.entries
        )


@pytest.mark.asyncio
async def test_r_plgu_002_zero_entry_point_invocations_when_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-002/4 (T-701, T-702): Disabled startup never touches `importlib.metadata.entry_points`."""
    root = tmp_path / "proj"
    root.mkdir()

    orig_ep = importlib.metadata.entry_points

    def _boom_ep(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP or (not args and not kwargs):
            raise AssertionError("entry_points must never be called when plugins are disabled")
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _boom_ep)

    app_cli = _make_app(tmp_path, root, no_plugins=True)
    async with app_cli.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_cli)
        assert app_cli.plugin_registry.disabled is True

    monkeypatch.setenv(PLUGIN_DISABLE_ENV, "YES")
    app_env = _make_app(tmp_path, root, no_plugins=False)
    async with app_env.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_env)
        assert app_env.plugin_registry.disabled is True


# ===========================================================================
# R-PLGU-003 — Compact plugin Dossier preview with badge and clickable chip
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_003_workbench_plugin_dossier_preview_and_chip(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/1 (T-705, T-706, T-711, T-714, T-716): Workbench renders plugin preview, badge, and chip."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")
    readme = root / "readme.txt"
    readme.write_text("plain built-in text\n", encoding="utf-8")

    pal_checks: list[bool] = []

    def _render_s19(path: Path, width: int, pal: Mapping[str, str]) -> Text:
        assert isinstance(pal, MappingProxyType)
        assert width >= MIN_DOSSIER_WIDTH
        with pytest.raises(TypeError):
            pal["accent"] = "#000000"  # type: ignore[index]
        pal_checks.append(True)
        return Text(f"S19 Records: 42\nEntry: 0x08000000\nFile: {path.name}")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_render_s19)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        insp = app.query_one("#inspector", DossierInspector)
        body = _dossier_body(app)
        plain = _dossier_plain(app)

        assert pal_checks, "Plugin render_dossier was not invoked"
        assert "S19 Inspector" in plain
        assert "[I] Inspect" in plain
        assert "S19 Records: 42" in plain
        assert "Entry: 0x08000000" in plain
        assert "HEAD PREVIEW" not in plain

        vis_y, x0, x1, has_meta = _find_chip_visual_span(body, "[I] Inspect")
        assert has_meta is True, "Rendered [I] Inspect chip missing unforgeable folio_plugin_inspect meta"
        assert insp._inspect_chip_span == (vis_y, x0, x1)

        # Switching to unmatched file restores built-in preview and clears chip span.
        await _select_tree_file(pilot, app, "readme.txt")
        txt_plain = _dossier_plain(app)
        assert "plain built-in text" in txt_plain
        assert "S19 Records: 42" not in txt_plain
        assert insp._inspect_chip_span is None


@pytest.mark.asyncio
async def test_r_plgu_003_explorer_async_preview_ui_only_cache(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/2 (T-708, T-709, T-710, T-715): Explorer async worker renders preview without off-thread cache writes."""
    root = tmp_path / "exp_proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    loaded = _loaded(plug)
    app = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(loaded),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        ui_tid = threading.get_ident()
        guarded_cache = _UIThreadOnlyDict(ui_tid)
        app._plugin_dossier_cache = guarded_cache

        await _focus_explorer_file(pilot, app, "firmware.s19")
        await _wait_until(
            pilot,
            lambda: "S19 Records: 42" in _dossier_plain(app),
            desc="Explorer async plugin Dossier preview",
        )

        assert guarded_cache.violations == [], f"Off-thread cache mutation: {guarded_cache.violations}"
        assert len(guarded_cache) == 1
        ckey = next(iter(guarded_cache.keys()))
        assert ckey[0] == "s19"
        assert ckey[5] == app.palette_name

        plain = _dossier_plain(app)
        assert "[I] Inspect" in plain
        assert "S19 Inspector" in plain
        assert app.query_one("#inspector", DossierInspector)._inspect_chip_span is not None

        # Second refresh hits UI cache (no extra render_dossier call).
        calls_before = len(plug.dossier_calls)
        app._refresh_explorer_dossier(force=True)
        await pilot.pause(0.25)
        assert len(plug.dossier_calls) == calls_before

        # Stale palette message posted directly must NOT poison _plugin_dossier_cache (F-3).
        stale_key = ("s19", str(fw), None, 10, 40, "__other_palette__")
        stale_res = DossierPluginResult(
            renderable=Text("STALE PALETTE"),
            plugin_id="s19",
            label="S19 Inspector",
            error=None,
        )
        stale_msg = ExplorerPreviewMessage(
            app._explorer_preview_gen,
            str(fw),
            None,
            None,
            plugin_dossier=stale_res,
            plugin_match=loaded,
            plugin_diagnostics=(),
            plugin_cache_key=stale_key,
        )
        app.on_explorer_preview_message(stale_msg)
        assert stale_key not in app._plugin_dossier_cache

        # Stale generation message must be ignored completely.
        old_gen_key = ("s19", str(fw), None, 10, 41, app.palette_name)
        old_gen_msg = ExplorerPreviewMessage(
            app._explorer_preview_gen - 1,
            str(fw),
            None,
            None,
            plugin_dossier=stale_res,
            plugin_match=loaded,
            plugin_diagnostics=(),
            plugin_cache_key=old_gen_key,
        )
        app.on_explorer_preview_message(old_gen_msg)
        assert old_gen_key not in app._plugin_dossier_cache


@pytest.mark.asyncio
async def test_r_plgu_003_dual_pane_b_plugin_dossier_preview(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/3 (T-705, T-707, T-715): Dual Pane B renders plugin Dossier preview and chip."""
    dir_a = tmp_path / "pane_a"
    dir_b = tmp_path / "pane_b"
    dir_a.mkdir()
    dir_b.mkdir()
    (dir_a / "notes.txt").write_text("pane A file\n", encoding="utf-8")
    (dir_b / "boot.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, dir_a, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        app.action_toggle_dual_split()
        await pilot.pause(0.05)
        app.pane_b_load_dir(str(dir_b), refresh=True)
        app.action_focus_pane_b()
        await pilot.pause(0.05)

        entries = app._pane_b_entries()
        idx = next(i for i, e in enumerate(entries) if e.name == "boot.s19")
        app.pane_b_set_cursor(idx)
        app.refresh_surfaces()
        await pilot.pause(0.05)

        plain = _dossier_plain(app)
        assert "PANE B DOSSIER" in plain
        assert "S19 Records: 42 (boot.s19)" in plain
        assert "[I] Inspect" in plain
        assert app.query_one("#inspector", DossierInspector)._inspect_chip_span is not None


@pytest.mark.asyncio
async def test_r_plgu_003_palette_resize_rescan_and_load_cache_invalidation(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/4 (T-724, T-725, T-726): Palette switch, resize, rescan, and load_folder invalidate cache."""
    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()
    (dir1 / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")
    (dir2 / "other.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")

    # Part A: Explorer palette switch (`t`) invalidates _explorer_dossier_sig and re-renders.
    app_exp = _make_app(
        tmp_path,
        dir1,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        await _focus_explorer_file(pilot, app_exp, "firmware.s19")
        await _wait_until(
            pilot,
            lambda: len(plug.dossier_calls) >= 1 and "Accent:" in _dossier_plain(app_exp),
            desc="initial Explorer plugin preview",
        )
        first_pal = app_exp.palette_name
        first_accent = str(app_exp.pal["accent"])
        assert first_accent in _dossier_plain(app_exp)

        await pilot.press("t")
        assert app_exp.palette_name != first_pal
        new_accent = str(app_exp.pal["accent"])
        await _wait_until(
            pilot,
            lambda: new_accent in _dossier_plain(app_exp),
            desc="re-rendered Explorer plugin preview after palette switch",
        )

        # Forced rescan clears _plugin_dossier_cache and bumps _explorer_preview_gen.
        gen_before = app_exp._explorer_preview_gen
        assert len(app_exp._plugin_dossier_cache) >= 1
        app_exp.action_rescan(force=True)
        assert app_exp._explorer_preview_gen > gen_before
        assert app_exp._plugin_dossier_cache == {}

    # Part B: Workbench resize and load_folder invalidate cache.
    plug_wb = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app_wb = _make_app(tmp_path, dir1, plugin_registry=_registry(_loaded(plug_wb)))
    async with app_wb.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_wb)
        await _select_tree_file(pilot, app_wb, "firmware.s19")
        assert len(plug_wb.dossier_calls) >= 1
        w_before = plug_wb.dossier_calls[-1][1]

        await pilot.resize_terminal(160, 36)
        await pilot.pause(0.15)
        await _wait_until(
            pilot,
            lambda: plug_wb.dossier_calls[-1][1] != w_before,
            desc="Workbench plugin render_dossier re-invoked at wider width after resize",
        )
        assert plug_wb.dossier_calls[-1][1] > w_before

        assert len(app_wb._plugin_dossier_cache) >= 1
        app_wb.load_folder(str(dir2))
        assert app_wb._plugin_dossier_cache == {}


@pytest.mark.asyncio
async def test_r_plgu_003_text_and_binary_content_match_priority(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/5 (T-708, T-711): Text AND binary (`line_no==0`) content matches preempt plugin preview."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        assert "S19 Records: 42" in _dossier_plain(app)

        # 1. Workbench text content match (line_no=1) takes priority over plugin preview.
        calls_before = len(plug.dossier_calls)
        app.content_search_active = True
        app.content_query = "S00600004844521B"
        app.content_matches = {
            norm_key(str(fw)): FileMatch(
                path=str(fw),
                count=1,
                excerpts=(
                    MatchExcerpt(
                        location="line 1",
                        text="S00600004844521B",
                        line_no=1,
                        col_start=0,
                        col_end=16,
                    ),
                ),
            )
        }
        app._plugin_dossier_cache.clear()
        app.refresh_surfaces()
        await pilot.pause(0.05)

        plain_text_match = _dossier_plain(app)
        assert "MATCH EVIDENCE" in plain_text_match
        assert "S19 Records: 42" not in plain_text_match
        assert len(plug.dossier_calls) == calls_before

        # 2. Workbench binary content match (line_no == 0, F-3!) ALSO takes priority.
        app.content_matches = {
            norm_key(str(fw)): FileMatch(
                path=str(fw),
                count=1,
                excerpts=(
                    MatchExcerpt(
                        location="offset 0x0000",
                        text="HDR_MAGIC",
                        line_no=0,
                        col_start=-1,
                        col_end=-1,
                    ),
                ),
            )
        }
        app.refresh_surfaces()
        await pilot.pause(0.05)

        plain_bin_match = _dossier_plain(app)
        assert "MATCH EVIDENCE" in plain_bin_match
        assert "HDR_MAGIC" in plain_bin_match
        assert "S19 Records: 42" not in plain_bin_match
        assert len(plug.dossier_calls) == calls_before

    # 3. Explorer Match Dossier (`explorer_content_active=True`) takes priority over plugin.
    plug_exp = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app_exp = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug_exp)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        app_exp.explorer_content_active = True
        app_exp.explorer_content_query = "S006"
        app_exp.explorer_content_hits = (
            ContentHit(
                path=str(fw),
                rel_path="firmware.s19",
                folder_path=str(root),
                name="firmware.s19",
                size=fw.stat().st_size,
                count=1,
                excerpts=(
                    MatchExcerpt(
                        location="line 1",
                        text="S00600004844521B",
                        line_no=1,
                        col_start=0,
                        col_end=4,
                    ),
                ),
            ),
        )
        app_exp.explorer_right_cursor = 0
        app_exp._refresh_explorer_dossier(force=True)
        await pilot.pause(0.15)
        exp_plain = _dossier_plain(app_exp)
        assert "MATCH DOSSIER" in exp_plain
        assert "S19 Records: 42" not in exp_plain
        assert len(plug_exp.dossier_calls) == 0


@pytest.mark.asyncio
async def test_r_plgu_003_cjk_wide_label_header_clipping_and_alignment(
    tmp_path: Path,
) -> None:
    """R-PLGU-003/6 (T-716): Wide CJK plugin label stays clipped within cell width without wrapping chip."""
    root = tmp_path / "proj"
    root.mkdir()
    cjk_name = "固件镜像_テスト_ファームウェア.s19"
    (root / cjk_name).write_text(_sample_s19_bytes(), encoding="utf-8")

    wide_label = "固件解析器检查工具とても長いプラグイン名"
    plug = _TestPlugin(plugin_id="cjk", label=wide_label)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(106, 24)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, cjk_name)

        insp = app.query_one("#inspector", DossierInspector)
        body = _dossier_body(app)
        wrap_w = body.content_region.width
        assert wrap_w >= 20

        vis_y, x0, x1, has_meta = _find_chip_visual_span(body, "[I] Inspect")
        assert has_meta is True
        assert insp._inspect_chip_span == (vis_y, x0, x1)

        header_line = body.render_line(vis_y).text.rstrip()
        assert "[I] Inspect" in header_line
        assert cell_len(header_line) <= wrap_w, (
            f"Plugin header overflowed wrap_w={wrap_w}: cell_len={cell_len(header_line)}, {header_line!r}"
        )


# ===========================================================================
# R-PLGU-004 — Dossier fallback on plugin cancellation, error, or unsafe path
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_004_none_return_fallback_keeps_inspect_bar(
    tmp_path: Path,
) -> None:
    """R-PLGU-004/1 (T-706, T-716): `render_dossier -> None` falls back to built-in preview WITH `[I] Inspect` bar."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(
        plugin_id="s19",
        label="S19 Inspector",
        dossier_fn=lambda _p, _w, _pal: None,
    )

    # Workbench check
    app_wb = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))
    async with app_wb.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_wb)
        await _select_tree_file(pilot, app_wb, "firmware.s19")

        plain = _dossier_plain(app_wb)
        assert "HEAD PREVIEW" in plain
        assert "S00600004844521B" in plain
        assert "[I] Inspect" in plain
        assert app_wb.query_one("#inspector", DossierInspector)._inspect_chip_span is not None
        assert not any(sev == "error" for _ts, sev, _msg in app_wb.event_log.entries)

    # Explorer check (including pre-warmed built-in _preview_cache so F-3 precedence is proved)
    plug_exp = _TestPlugin(
        plugin_id="s19",
        label="S19 Inspector",
        dossier_fn=lambda _p, _w, _pal: None,
    )
    app_exp = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug_exp)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        await _focus_explorer_file(pilot, app_exp, "firmware.s19")
        await _wait_until(
            pilot,
            lambda: "HEAD PREVIEW" in _dossier_plain(app_exp) and "[I] Inspect" in _dossier_plain(app_exp),
            desc="Explorer None-return fallback with [I] Inspect bar",
        )
        # Re-refresh after built-in _preview_cache is warm: [I] Inspect MUST still be preserved!
        app_exp._refresh_explorer_dossier(force=True)
        await pilot.pause(0.1)
        plain_exp = _dossier_plain(app_exp)
        assert "HEAD PREVIEW" in plain_exp
        assert "[I] Inspect" in plain_exp
        assert app_exp.query_one("#inspector", DossierInspector)._inspect_chip_span is not None


@pytest.mark.asyncio
async def test_r_plgu_004_renderer_exception_fallback_and_sanitized_log(
    tmp_path: Path,
) -> None:
    """R-PLGU-004/2 (T-704, T-706, T-709): Raising `render_dossier` falls back and logs sanitized error."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    def _boom(_p: Path, _w: int, _pal: Mapping[str, str]) -> Any:
        raise RuntimeError(f"bad srec{_HOSTILE_ESCAPES} checksum")

    # Workbench check
    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_boom)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        plain = _dossier_plain(app)
        assert "HEAD PREVIEW" in plain
        assert "S00600004844521B" in plain
        err_msgs = [
            msg
            for _ts, sev, msg in app.event_log.entries
            if sev == "error" and "Plugin [s19]:" in msg
        ]
        assert len(err_msgs) == 1
        assert "bad srec" in err_msgs[0]
        _assert_clean_text(err_msgs[0])

    # Explorer check
    plug_exp = _TestPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_boom)
    app_exp = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug_exp)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        await _focus_explorer_file(pilot, app_exp, "firmware.s19")
        await _wait_until(
            pilot,
            lambda: "HEAD PREVIEW" in _dossier_plain(app_exp),
            desc="Explorer built-in fallback after plugin exception",
        )
        err_msgs_exp = [
            msg
            for _ts, sev, msg in app_exp.event_log.entries
            if sev == "error" and "Plugin [s19]:" in msg
        ]
        assert len(err_msgs_exp) >= 1
        assert "bad srec" in err_msgs_exp[0]
        _assert_clean_text(err_msgs_exp[0])


@pytest.mark.asyncio
async def test_r_plgu_004_directory_target_skipped(tmp_path: Path) -> None:
    """R-PLGU-004/3 (T-706, T-715): Directory named `subdir.s19` skips plugins with 0 calls."""
    root = tmp_path / "proj"
    root.mkdir()
    sub = root / "subdir.s19"
    sub.mkdir()
    (sub / "inside.txt").write_text("hi\n", encoding="utf-8")

    probe = app_mod._probe_local_regular_file
    assert probe(str(sub), is_dir=True, is_link=False) == "dir"
    assert probe(str(sub), is_dir=False, is_link=False) == "dir"

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "subdir.s19")

        plain = _dossier_plain(app)
        assert "FORMAT PROFILE" in plain
        assert "S19 Records: 42" not in plain
        assert plug.match_calls == []
        assert plug.dossier_calls == []


@pytest.mark.asyncio
async def test_r_plgu_004_symlink_and_explorer_finder_lstat_skip(
    tmp_path: Path,
) -> None:
    """R-PLGU-004/4 (T-706, T-721): Local symlink and Explorer Finder `FindHit` (`is_link=False`) skip via lstat."""
    root = tmp_path / "proj"
    root.mkdir()
    real = root / "real.s19"
    real.write_text(_sample_s19_bytes(), encoding="utf-8")
    link = root / "link.s19"
    os.symlink(real, link)

    # F-2: Even when caller claims is_link=False, _probe_local_regular_file catches symlink via lstat.
    probe = app_mod._probe_local_regular_file
    assert probe(str(link), is_dir=False, is_link=False) == "link"
    assert probe(str(real), is_dir=False, is_link=False) == "ok"

    # Workbench symlink selection: 0 plugin calls.
    plug_wb = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app_wb = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug_wb)))
    async with app_wb.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_wb)
        await _select_tree_file(pilot, app_wb, "link.s19")
        assert "Symbolic link" in _dossier_plain(app_wb)
        assert not any(p.name == "link.s19" for p in plug_wb.match_calls)
        assert not any(p.name == "link.s19" for p, _, _, _ in plug_wb.dossier_calls)

    # Explorer Finder mode (FindHit has no is_link field -> _resolve_explorer_dossier_target returns is_link=False).
    plug_find = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app_exp = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug_find)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        app_exp.explorer_finder_active = True
        app_exp.explorer_find_hits = (
            FindHit(
                path=str(link),
                rel_path="link.s19",
                name="link.s19",
                is_dir=False,
                size=real.stat().st_size,
                folder_path=str(root),
            ),
        )
        app_exp.explorer_right_cursor = 0
        app_exp.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
        app_exp._refresh_explorer_dossier(force=True)
        await _wait_until(
            pilot,
            lambda: "Reading bounded preview" not in _dossier_plain(app_exp),
            desc="Explorer Finder symlink worker completion",
        )
        assert "S19 Records: 42" not in _dossier_plain(app_exp)
        assert plug_find.match_calls == []
        assert plug_find.dossier_calls == []


def _make_nonregular_fifo(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Create a real POSIX FIFO where supported, or a non-regular lstat target on Windows."""
    if hasattr(os, "mkfifo"):
        os.mkfifo(path)
        return
    path.write_bytes(b"")
    orig_lstat = os.lstat
    target_key = norm_key(str(path))

    def _fifo_lstat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        st = orig_lstat(p, *args, **kwargs)
        raw = os.fspath(p)
        if isinstance(raw, str):
            stripped = raw[4:] if raw.startswith("\\\\?\\") else raw
            if norm_key(stripped) == target_key:
                return os.stat_result((stat.S_IFIFO | 0o644, *st[1:]))
        return st

    monkeypatch.setattr(os, "lstat", _fifo_lstat)


@pytest.mark.asyncio
async def test_r_plgu_004_nonregular_fifo_file_skipped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-004/5 (T-706, T-721): Local non-regular FIFO returns `nonregular` and skips plugins with 0 calls."""
    root = tmp_path / "proj"
    root.mkdir()
    fifo = root / "pipe.s19"
    _make_nonregular_fifo(fifo, monkeypatch)

    probe = app_mod._probe_local_regular_file
    assert probe(str(fifo), is_dir=False, is_link=False) == "nonregular"

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "pipe.s19")

        res, matched = app._plugin_dossier_for_path(str(fifo), None, 0, is_link=False, width=40)
        assert res is None and matched is None
        assert "S19 Records: 42" not in _dossier_plain(app)
        assert plug.match_calls == []
        assert plug.dossier_calls == []


@pytest.mark.asyncio
async def test_r_plgu_004_remote_unc_zero_stat_and_denied_offline_skip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-004/6 (T-721): Remote UNC path triggers 0 lstat calls; denied/offline entries skip plugins."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    probe = app_mod._probe_local_regular_file
    orig_lstat = os.lstat
    orig_islink = os.path.islink
    stat_calls: list[Any] = []

    def _spy_lstat(path: Any, *args: Any, **kwargs: Any) -> Any:
        s = os.fspath(path)
        if isinstance(s, str) and is_network_path(s):
            stat_calls.append(("lstat", s))
            raise AssertionError(f"os.lstat called on remote UNC path: {s!r}")
        return orig_lstat(path, *args, **kwargs)

    def _spy_islink(path: Any) -> bool:
        s = os.fspath(path)
        if isinstance(s, str) and is_network_path(s):
            stat_calls.append(("islink", s))
            raise AssertionError(f"os.path.islink called on remote UNC path: {s!r}")
        return orig_islink(path)

    monkeypatch.setattr(os, "lstat", _spy_lstat)
    monkeypatch.setattr(os.path, "islink", _spy_islink)

    assert probe(r"\\server\share\fw.s19") == "remote"
    assert probe("//server/share/fw.s19") == "remote"
    assert stat_calls == []

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)

        # Remote path through _plugin_dossier_for_path: 0 plugin calls, 0 lstat calls.
        res, matched = app._plugin_dossier_for_path(
            r"\\server\share\fw.s19", None, 128, is_link=False, width=40
        )
        assert res is None and matched is None
        assert stat_calls == []
        assert plug.match_calls == []
        assert plug.dossier_calls == []

        # Denied & offline Workbench entries suppress plugin preview (F-3).
        cur = await _select_tree_file(pilot, app, "firmware.s19")
        plug.match_calls.clear()
        plug.dossier_calls.clear()
        app._plugin_dossier_cache.clear()

        for blocked_state in ("denied", "offline"):
            cur.state = blocked_state
            cur.issue = f"Simulated {blocked_state}"
            app.refresh_surfaces()
            await pilot.pause(0.05)
            plain = _dossier_plain(app)
            assert f"Simulated {blocked_state}" in plain
            assert "S19 Records: 42" not in plain
            assert plug.dossier_calls == []


@pytest.mark.asyncio
async def test_r_plgu_004_deduplicated_diagnostic_logging_and_rescan_reset(
    tmp_path: Path,
) -> None:
    """R-PLGU-004/7 (T-704, T-725): Repeated refreshes log identical plugin error once; rescan resets dedup."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "broken.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    def _boom(_p: Path, _w: int, _pal: Mapping[str, str]) -> Any:
        raise RuntimeError("repeatable parse fault")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_boom)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "broken.s19")

        # Repeated refreshes and width changes should NOT spam EventLog.
        for width in (38, 40, 42, 44):
            app._plugin_dossier_for_path(str(fw), None, fw.stat().st_size, width=width)
        for _ in range(4):
            app.refresh_surfaces()
        await pilot.pause(0.05)

        fault_logs = [
            msg
            for _ts, sev, msg in app.event_log.entries
            if sev == "error" and "repeatable parse fault" in msg
        ]
        assert len(fault_logs) == 1, f"Expected deduplicated single log, got {fault_logs!r}"

        # Forced rescan clears _logged_plugin_diag_keys so the subsequent fault logs a second time.
        app.action_rescan(force=True)
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "broken.s19")
        fault_logs_after = [
            msg
            for _ts, sev, msg in app.event_log.entries
            if sev == "error" and "repeatable parse fault" in msg
        ]
        assert len(fault_logs_after) == 2

    # Explorer Big-Screen selection with a raising matches() hook must log strictly once (F-9).
    exp_root = tmp_path / "exp_dedupe"
    exp_root.mkdir()
    (exp_root / "bad_match.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    def _boom_match(path: Path) -> bool:
        raise RuntimeError("explorer matcher exploded")

    bad_match_plug = _TestPlugin(
        plugin_id="s19",
        label="S19 Inspector",
        match_fn=_boom_match,
    )
    app_exp = _make_app(
        tmp_path,
        exp_root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(bad_match_plug)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        await _focus_explorer_file(pilot, app_exp, "bad_match.s19")
        await _wait_until(
            pilot,
            lambda: "HEAD PREVIEW" in _dossier_plain(app_exp),
            desc="Explorer built-in preview fallback after raising matcher",
        )
        await pilot.pause(0.1)
        exp_match_logs = [
            msg
            for _ts, sev, msg in app_exp.event_log.entries
            if sev == "error" and "explorer matcher exploded" in msg
        ]
        assert len(exp_match_logs) == 1, f"Expected single deduplicated Explorer matcher error, got {exp_match_logs!r}"


# ===========================================================================
# R-PLGU-005 — Full-screen plugin inspector launch and post-dismiss rescan
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_005_shortcut_launch_workbench_readonly_palette(
    tmp_path: Path,
) -> None:
    """R-PLGU-005/1 (T-712): Pressing `I` on Workbench matching file pushes plugin Screen with read-only palette."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause(0.05)

        orig_accent = app.pal["accent"]
        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == fw
        assert isinstance(app.screen.received_pal, MappingProxyType)
        with pytest.raises(TypeError):
            app.screen.received_pal["accent"] = "#000000"  # type: ignore[index]
        assert app.pal["accent"] == orig_accent


@pytest.mark.asyncio
async def test_r_plgu_005_shortcut_launch_explorer_and_pane_b(
    tmp_path: Path,
) -> None:
    """R-PLGU-005/2 (T-705, T-712): Pressing `I` launches plugin Screen from Explorer and Dual Pane B."""
    dir_a = tmp_path / "exp_a"
    dir_b = tmp_path / "pane_b"
    dir_a.mkdir()
    dir_b.mkdir()
    fw_a = dir_a / "firmware_a.s19"
    fw_b = dir_b / "firmware_b.s19"
    fw_a.write_text(_sample_s19_bytes(), encoding="utf-8")
    fw_b.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(
        tmp_path,
        dir_a,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug)),
    )

    async with app.run_test(size=(148, 36)) as pilot:
        # 1. Explorer launch from #explorer-right
        await _focus_explorer_file(pilot, app, "firmware_a.s19")
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == fw_a
        app.screen.dismiss(None)
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1

        # 2. Dual Pane B launch from #pane-b
        app.action_toggle_dual_split()
        await pilot.pause(0.05)
        app.pane_b_load_dir(str(dir_b), refresh=True)
        app.action_focus_pane_b()
        await pilot.pause(0.05)
        idx = next(
            i for i, e in enumerate(app._pane_b_entries()) if e.name == "firmware_b.s19"
        )
        app.pane_b_set_cursor(idx)
        app.refresh_surfaces()
        await pilot.pause(0.05)

        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == fw_b


@pytest.mark.asyncio
async def test_r_plgu_005_wrapped_and_cjk_dossier_chip_click_launch(
    tmp_path: Path,
) -> None:
    """R-PLGU-005/3 (T-716, T-717): Clicking rendered `[I] Inspect` chip on wrapped 106x24 CJK header launches Screen."""
    nested = tmp_path / "very_long_nested_directory_name_to_force_header_wrap" / "subfolder_extra_width"
    nested.mkdir(parents=True)
    short_txt = nested / "a_short.txt"
    short_txt.write_text("hi\n", encoding="utf-8")
    cjk_file = nested / "ファームウェア_long_wrapped_テスト_0123456789.s19"
    cjk_file.write_text(_sample_s19_bytes(), encoding="utf-8")

    tall_preview = Text("\n".join(f"S19 Row {i:02d}: 0x{0x08000000 + i * 16:08X}" for i in range(30)))
    plug = _TestPlugin(
        plugin_id="s19",
        label="固件解析器 S19",
        dossier_fn=lambda p, w, pal: tall_preview,
    )
    app = _make_app(tmp_path, nested, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(106, 24)) as pilot:
        await _wait_for_scan(pilot, app)
        # Transition from short built-in preview (vscroll=False) to tall plugin preview (vscroll=True) (F-8).
        await _select_tree_file(pilot, app, short_txt.name)
        await pilot.pause(0.05)
        await _select_tree_file(pilot, app, cjk_file.name)
        await pilot.pause(0.1)

        insp = app.query_one("#inspector", DossierInspector)
        body = _dossier_body(app)
        vis_y, x0, x1, has_meta = _find_chip_visual_span(body, "[I] Inspect")
        assert has_meta is True
        assert insp._inspect_chip_span == (vis_y, x0, x1)

        # Off-chip click on row 0 AND directly on the divider line (vis_y - 1) must be no-ops (F-8).
        await pilot.click(offset=(body.content_region.x + 1, body.content_region.y))
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        await pilot.click(offset=(body.content_region.x + x0 + 1, body.content_region.y + vis_y - 1))
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1

        # Clicking directly on the rendered [I] Inspect chip launches the plugin screen.
        click_x = body.content_region.x + x0 + 1
        click_y = body.content_region.y + vis_y
        await pilot.click(offset=(click_x, click_y))
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == cjk_file
        app.screen.dismiss(None)
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1

        # Scrolled Dossier click also launches cleanly (T-717).
        insp.scroll_to(y=2, animate=False)
        await pilot.pause(0.05)
        assert insp.scroll_y == 2
        await pilot.click(offset=(insp.content_region.x + x0 + 1, insp.content_region.y + vis_y - 2))
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == cjk_file


@pytest.mark.asyncio
async def test_r_plgu_005_unmodified_dismiss_skips_rescan(tmp_path: Path) -> None:
    """R-PLGU-005/4 (T-712): Dismissing with `None`, `False`, or `{'modified': False}` does NOT rescan."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        rescan_calls: list[bool] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(force: bool = True) -> None:
            rescan_calls.append(force)
            orig_rescan(force=force)

        app.action_rescan = _spy_rescan  # type: ignore[method-assign]

        for payload in (None, False, {"modified": False}, {"modified": "yes"}):
            await pilot.press("I")
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 2
            app.screen.dismiss(payload)
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 1

        assert rescan_calls == []


@pytest.mark.asyncio
async def test_r_plgu_005_modified_dismiss_triggers_forced_rescan(
    tmp_path: Path,
) -> None:
    """R-PLGU-005/5 (T-712): Dismissing with `True` or `{'modified': True}` triggers `action_rescan(force=True)`."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        rescan_calls: list[bool] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(force: bool = True) -> None:
            rescan_calls.append(force)
            orig_rescan(force=force)

        app.action_rescan = _spy_rescan  # type: ignore[method-assign]

        for payload in (True, {"modified": True}):
            await pilot.press("I")
            await pilot.pause(0.05)
            assert len(app.screen_stack) == 2
            app.screen.dismiss(payload)
            await pilot.pause(0.05)
            await _wait_for_scan(pilot, app)
            await _select_tree_file(pilot, app, "firmware.s19")

        assert rescan_calls == [True, True]
        assert any(
            "finished with changes" in msg
            for _ts, _sev, msg in app.event_log.entries
        )


@pytest.mark.asyncio
async def test_r_plgu_005_hostile_dismiss_payload_isolated(tmp_path: Path) -> None:
    """R-PLGU-005/6 (T-712): Hostile Mapping raising in `.get()` on dismiss is isolated cleanly (F-4)."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        rescan_calls: list[bool] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(force: bool = True) -> None:
            rescan_calls.append(force)
            orig_rescan(force=force)

        app.action_rescan = _spy_rescan  # type: ignore[method-assign]

        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2

        app.screen.dismiss(_HostileMapping())
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        assert rescan_calls == []


# ===========================================================================
# R-PLGU-006 — Modal, active secondary screen, and text-input suppression
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_006_filter_input_focus_suppresses_shortcut(
    tmp_path: Path,
) -> None:
    """R-PLGU-006/1 (T-712): Pressing `I` while `#filter-input` has focus types `I` and suppresses launch."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        inp = app.query_one("#filter-input", Input)
        inp.focus()
        await pilot.pause(0.05)
        assert app.focused is inp

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        assert "I" in inp.value


@pytest.mark.asyncio
async def test_r_plgu_006_open_modal_suppresses_shortcut(tmp_path: Path) -> None:
    """R-PLGU-006/2 (T-712): Pressing `I` while `ModalScreen` (`HelpModal`) is active is suppressed."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        app.action_help()
        await pilot.pause(0.05)
        assert isinstance(app.screen, ModalScreen)
        assert len(app.screen_stack) == 2

        await pilot.press("I")
        app.action_plugin_inspect()
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, HelpModal)
        assert plug.screen_calls == []


@pytest.mark.asyncio
async def test_r_plgu_006_pushed_plugin_screen_reentrancy_suppressed(
    tmp_path: Path,
) -> None:
    """R-PLGU-006/3 (T-712): Pressing `I` while non-modal plugin `Screen` is pushed suppresses re-entrancy (F-4)."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert not isinstance(app.screen, ModalScreen)
        assert len(plug.screen_calls) == 1

        # Pressing `I` again or invoking action directly must NOT push a second screen.
        await pilot.press("I")
        app.action_plugin_inspect()
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 2
        assert len(plug.screen_calls) == 1


@pytest.mark.asyncio
async def test_r_plgu_006_tree_focus_restoration_reenables_shortcut(
    tmp_path: Path,
) -> None:
    """R-PLGU-006/4 (T-712): Returning focus to `#tree` after closing input/modal re-enables `I`."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        # Focus filter input -> suppressed
        app.query_one("#filter-input", Input).focus()
        await pilot.pause(0.05)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1

        # Escape back to tree -> clears filter and restores focus
        await pilot.press("escape")
        await pilot.pause(0.05)
        await _select_tree_file(pilot, app, "firmware.s19")
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause(0.05)

        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)


# ===========================================================================
# R-PLGU-007 — Fault-isolated inspect launch refusals and screen push errors
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_007_disabled_plugins_launch_notice(tmp_path: Path) -> None:
    """R-PLGU-007/1 (T-712): Pressing `I` when plugins disabled logs warning without pushing screen."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    app = _make_app(tmp_path, root, no_plugins=True)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        before_count = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        new_entries = app.event_log.entries[before_count:]
        assert any(
            sev == "warning" and "Plugins disabled" in msg
            for _ts, sev, msg in new_entries
        )


@pytest.mark.asyncio
async def test_r_plgu_007_empty_registry_launch_notice(tmp_path: Path) -> None:
    """R-PLGU-007/2 (T-712): Pressing `I` with empty enabled registry logs no-plugins-installed notice."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    app = _make_app(tmp_path, root, plugin_registry=_registry())
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        before_count = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        new_entries = app.event_log.entries[before_count:]
        assert any(
            sev == "information"
            and "No plugins installed" in msg
            and PLUGIN_ENTRY_POINT_GROUP in msg
            for _ts, sev, msg in new_entries
        )


@pytest.mark.asyncio
async def test_r_plgu_007_unmatched_file_sanitized_basename_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-007/3 (T-712): Unmatched file with hostile ANSI/bidi basename logs sanitized notice (F-7)."""
    root = tmp_path / "proj"
    root.mkdir()
    hostile_name = "evil_\x1b[31m\u202e_file.txt"
    disk_name = hostile_name if os.name != "nt" else "evil_\u202e_file.txt"
    (root / disk_name).write_text("plain\n", encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, disk_name)
        if os.name == "nt":
            # NTFS forbids C0 ESC in real filenames; exercise the full ANSI + bidi basename payload cleanly.
            fake_path = str(root / hostile_name)
            monkeypatch.setattr(app, "_active_plugin_target", lambda: (fake_path, False, False, None, 6))
            monkeypatch.setattr(app_mod, "_probe_local_regular_file", lambda *a, **k: "ok")
        before_count = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        new_entries = app.event_log.entries[before_count:]
        matched_rows = [
            (sev, msg)
            for _ts, sev, msg in new_entries
            if "No installed plugin handles" in msg
        ]
        assert len(matched_rows) == 1
        sev, msg = matched_rows[0]
        assert sev == "information"
        assert "evil__file.txt" in msg
        _assert_clean_text(msg)


@pytest.mark.asyncio
async def test_r_plgu_007_directory_and_lstat_symlink_refusal(
    tmp_path: Path,
) -> None:
    """R-PLGU-007/4 (T-712, T-721): Directory and lstat-verified symlink (including Finder FindHit) refuse launch."""
    root = tmp_path / "proj"
    root.mkdir()
    subdir = root / "folder.s19"
    subdir.mkdir()
    real = root / "real.s19"
    real.write_text(_sample_s19_bytes(), encoding="utf-8")
    link = root / "link.s19"
    os.symlink(real, link)

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)

        # 1. Directory refusal
        await _select_tree_file(pilot, app, "folder.s19")
        before = len(app.event_log.entries)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        assert any(
            sev == "warning" and "Select a local file" in msg
            for _ts, sev, msg in app.event_log.entries[before:]
        )

        # 2. Workbench symlink refusal
        await _select_tree_file(pilot, app, "link.s19")
        before = len(app.event_log.entries)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        assert any(
            sev == "warning" and "symbolic link" in msg
            for _ts, sev, msg in app.event_log.entries[before:]
        )

    # 3. Explorer Finder FindHit symlink refusal (is_link=False on FindHit -> caught by lstat, F-2)
    plug_exp = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app_exp = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="big",
        plugin_registry=_registry(_loaded(plug_exp)),
    )
    async with app_exp.run_test(size=(148, 36)) as pilot:
        app_exp.explorer_finder_active = True
        app_exp.explorer_find_hits = (
            FindHit(
                path=str(link),
                rel_path="link.s19",
                name="link.s19",
                is_dir=False,
                size=real.stat().st_size,
                folder_path=str(root),
            ),
        )
        app_exp.explorer_right_cursor = 0
        app_exp.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
        await pilot.pause(0.05)
        before = len(app_exp.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app_exp.screen_stack) == 1
        assert plug_exp.screen_calls == []
        assert any(
            sev == "warning" and "symbolic link" in msg
            for _ts, sev, msg in app_exp.event_log.entries[before:]
        )


@pytest.mark.asyncio
async def test_r_plgu_007_nonregular_fifo_launch_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-007/5 (T-712, T-721): Pressing `I` on local non-regular FIFO refuses with warning (F-2)."""
    root = tmp_path / "proj"
    root.mkdir()
    fifo = root / "pipe.s19"
    _make_nonregular_fifo(fifo, monkeypatch)

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "pipe.s19")
        before = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        assert any(
            sev == "warning" and "non-regular" in msg
            for _ts, sev, msg in app.event_log.entries[before:]
        )


@pytest.mark.asyncio
async def test_r_plgu_007_remote_unc_launch_warning_zero_lstat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-007/6 (T-712, T-721): Inspect launch on remote UNC path warns with 0 lstat and 0 opener calls."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "local.txt").write_text("hi\n", encoding="utf-8")

    orig_lstat = os.lstat

    def _forbid_remote_lstat(path: Any, *args: Any, **kwargs: Any) -> Any:
        s = os.fspath(path)
        if isinstance(s, str) and is_network_path(s):
            raise AssertionError(f"os.lstat must not run on remote path {s!r}")
        return orig_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _forbid_remote_lstat)

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        monkeypatch.setattr(
            app,
            "_active_plugin_target",
            lambda: (r"\\server\share\fw.s19", False, False, None, 128),
        )
        before = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        assert plug.screen_calls == []
        assert any(
            sev == "warning" and "remote network path" in msg
            for _ts, sev, msg in app.event_log.entries[before:]
        )


@pytest.mark.asyncio
async def test_r_plgu_007_non_screen_none_unknown_and_opener_exception_isolated(
    tmp_path: Path,
) -> None:
    """R-PLGU-007/7 (T-704, T-712): Non-Screen return, None cancel, unknown id, and raising opener isolate cleanly."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    mode = {"kind": "non_screen"}

    def _open(path: Path, pal: Mapping[str, str]) -> Any:
        if mode["kind"] == "non_screen":
            return "not-a-textual-screen"
        if mode["kind"] == "boom":
            raise RuntimeError(f"opener boom{_HOSTILE_ESCAPES}!")
        return None

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=_open)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        # 1. Non-Screen return -> warning diagnostic, no push
        before = len(app.event_log.entries)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        assert any(
            sev == "warning" and "Plugin [s19]:" in msg
            for _ts, sev, msg in app.event_log.entries[before:]
        )

        # 2. Exception in open_screen -> sanitized error diagnostic, no push
        mode["kind"] = "boom"
        before = len(app.event_log.entries)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        err_msgs = [
            msg
            for _ts, sev, msg in app.event_log.entries[before:]
            if sev == "error" and "Plugin [s19]:" in msg
        ]
        assert len(err_msgs) == 1
        assert "opener boom" in err_msgs[0]
        _assert_clean_text(err_msgs[0])

        # 3. Clean None cancel -> no push, no error
        mode["kind"] = "none"
        before = len(app.event_log.entries)
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        assert not any(sev == "error" for _ts, sev, _msg in app.event_log.entries[before:])

        # 4. Unknown explicit plugin_id -> sanitized warning, no push
        before = len(app.event_log.entries)
        app.action_plugin_inspect(plugin_id=f"missing{_HOSTILE_ESCAPES}")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1
        warn_msgs = [
            msg
            for _ts, sev, msg in app.event_log.entries[before:]
            if sev == "warning"
        ]
        assert len(warn_msgs) == 1
        _assert_clean_text(warn_msgs[0])


@pytest.mark.asyncio
async def test_r_plgu_007_synchronous_push_screen_exception_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-007/8 (T-704, T-712): Synchronous exception from `push_screen()` is caught and logged (F-4)."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        def _failing_push(*_a: Any, **_kw: Any) -> Any:
            raise RuntimeError(f"broken screen push{_HOSTILE_ESCAPES}")

        monkeypatch.setattr(app, "push_screen", _failing_push)
        before = len(app.event_log.entries)

        await pilot.press("I")
        await pilot.pause(0.05)

        assert len(app.screen_stack) == 1
        err_msgs = [
            msg
            for _ts, sev, msg in app.event_log.entries[before:]
            if sev == "error" and "Plugin [s19]:" in msg
        ]
        assert len(err_msgs) == 1
        assert "push_screen() failed" in err_msgs[0]
        assert "broken screen push" in err_msgs[0]
        _assert_clean_text(err_msgs[0])


# ===========================================================================
# R-PLGU-008 — Command palette plugin inspect discovery & safe markup escaping
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_008_palette_multi_plugin_and_general_entries(
    tmp_path: Path,
) -> None:
    """R-PLGU-008/1 (T-713): Command Palette lists one entry per matching plugin plus general entry."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug1 = _TestPlugin(plugin_id="s19", label="S19 Inspector", extensions=(".s19",))
    plug2 = _TestPlugin(plugin_id="hexview", label="Hex Viewer", extensions=(".s19",))
    app = _make_app(
        tmp_path,
        root,
        plugin_registry=_registry(_loaded(plug1), _loaded(plug2)),
    )

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        provider = FolioCommands(app.screen)
        items = provider._items()
        by_title = {title: (help_text, cb) for title, help_text, cb in items}

        assert "Inspect with S19 Inspector (I)" in by_title
        assert "Inspect with Hex Viewer (I)" in by_title
        assert "Inspect selected file with plugin (I)" in by_title

        assert "s19" in by_title["Inspect with S19 Inspector (I)"][0]
        assert "firmware.s19" in by_title["Inspect with S19 Inspector (I)"][0]
        assert "hexview" in by_title["Inspect with Hex Viewer (I)"][0]

        # Executing the second plugin end-to-end through the live CommandPalette launches `hexview`.
        await pilot.press("ctrl+p")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CommandPalette),
            desc="CommandPalette open for multi-plugin selection",
        )
        pal_inp = app.screen.query_one(Input)
        pal_inp.value = "Inspect with Hex Viewer"
        await _wait_until(
            pilot,
            lambda: app.screen.query_one(CommandList).option_count >= 1,
            desc="CommandPalette filtered to Hex Viewer",
        )
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, _InspectScreen),
            desc="Hex Viewer screen launched from live CommandPalette",
        )

        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.tag == "screen-hexview"
        assert app.screen.target_path == fw


@pytest.mark.asyncio
async def test_r_plgu_008_palette_zero_plugin_and_disabled_status_help(
    tmp_path: Path,
) -> None:
    """R-PLGU-008/2 (T-713): General inspect entry reflects zero-plugin and disabled registry cues."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    # Zero plugins enabled
    app_empty = _make_app(tmp_path, root, plugin_registry=_registry())
    async with app_empty.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_empty)
        await _select_tree_file(pilot, app_empty, "firmware.s19")

        items = FolioCommands(app_empty.screen)._items()
        inspect_with = [t for t, _, _ in items if t.startswith("Inspect with ")]
        assert inspect_with == []
        general = [h for t, h, _ in items if t == "Inspect selected file with plugin (I)"]
        assert len(general) == 1
        assert "0" in general[0] or "no plugin" in general[0].casefold() or "none" in general[0].casefold()

    # Disabled registry
    app_dis = _make_app(tmp_path, root, no_plugins=True)
    async with app_dis.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_dis)
        await _select_tree_file(pilot, app_dis, "firmware.s19")

        items = FolioCommands(app_dis.screen)._items()
        inspect_with = [t for t, _, _ in items if t.startswith("Inspect with ")]
        assert inspect_with == []
        general = [h for t, h, _ in items if t == "Inspect selected file with plugin (I)"]
        assert len(general) == 1
        assert "disabled" in general[0].casefold()


@pytest.mark.asyncio
async def test_r_plgu_008_palette_hostile_markup_and_click_escaping_live(
    tmp_path: Path,
) -> None:
    """R-PLGU-008/3 (T-727, T-728): Hostile label & filename render in live CommandPalette without MarkupError or @click (F-1)."""
    root = tmp_path / "proj"
    root.mkdir()
    hostile_filename = "bad[bold][@click=app.quit][not a style].s19"
    (root / hostile_filename).write_text(_sample_s19_bytes(), encoding="utf-8")

    hostile_label = "[bold][@click=app.quit]S19[/invalid]"
    plug = _TestPlugin(plugin_id="s19", label=hostile_label)
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, hostile_filename)

        # 1. Direct Provider contract check on discover() and search()
        provider = FolioCommands(app.screen)
        disc_hits = [h async for h in provider.discover()]
        plugin_disc = [h for h in disc_hits if hostile_label in (h.text or "")]
        assert len(plugin_disc) == 1, f"Missing hostile plugin DiscoveryHit in {[h.text for h in disc_hits]!r}"
        dh = plugin_disc[0]
        assert isinstance(dh.display, Text), "DiscoveryHit.display must be literal Rich Text, never raw str markup"
        assert hostile_label in dh.display.plain
        assert not _content_has_click_action(dh.display)
        assert dh.help is not None
        parsed_disc_help = Content.from_markup(dh.help)
        assert hostile_filename in parsed_disc_help.plain
        assert not _content_has_click_action(parsed_disc_help)

        search_hits = [h async for h in provider.search("S19")]
        plugin_search = [h for h in search_hits if hostile_label in (h.text or "")]
        assert len(plugin_search) == 1
        sh = plugin_search[0]
        assert isinstance(sh.match_display, Text)
        assert not _content_has_click_action(sh.match_display)
        assert sh.help is not None
        parsed_search_help = Content.from_markup(sh.help)
        assert hostile_filename in parsed_search_help.plain
        assert not _content_has_click_action(parsed_search_help)

        # 2. Live CommandPalette discover + search rendering without MarkupError or @click actions
        await pilot.press("ctrl+p")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CommandPalette),
            desc="CommandPalette open",
        )
        palette = app.screen
        assert isinstance(palette, CommandPalette)
        cmd_list = palette.query_one(CommandList)

        await _wait_until(
            pilot,
            lambda: any(
                hostile_label in str(opt.prompt)
                for opt in cmd_list.options
            ),
            desc="CommandPalette discover options containing hostile literal label",
        )
        for opt in cmd_list.options:
            assert not _content_has_click_action(opt.prompt), (
                f"Injected @click action detected in discover option: {opt.prompt!r}"
            )

        # Type "S19" in live CommandInput to exercise search() inside CommandPalette
        cmd_input = palette.query_one(CommandInput)
        cmd_input.value = "S19"
        await _wait_until(
            pilot,
            lambda: any(
                hostile_filename in str(opt.prompt) and hostile_label in str(opt.prompt)
                for opt in cmd_list.options
            ),
            desc="CommandPalette search results containing hostile filename and label",
        )
        for opt in cmd_list.options:
            assert not _content_has_click_action(opt.prompt), (
                f"Injected @click action detected in search option: {opt.prompt!r}"
            )


@pytest.mark.asyncio
async def test_r_plgu_008_palette_omits_symlink_and_nonregular_targets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-PLGU-008/4 (T-713, T-721): Symlink and FIFO targets omit matching plugin palette entries (F-2)."""
    root = tmp_path / "proj"
    root.mkdir()
    real = root / "real.s19"
    real.write_text(_sample_s19_bytes(), encoding="utf-8")
    link = root / "link.s19"
    os.symlink(real, link)
    fifo = root / "pipe.s19"
    _make_nonregular_fifo(fifo, monkeypatch)

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)

        for target_name in ("link.s19", "pipe.s19"):
            await _select_tree_file(pilot, app, target_name)
            plug.match_calls.clear()
            items = FolioCommands(app.screen)._items()
            matching_titles = [t for t, _, _ in items if t.startswith("Inspect with ")]
            assert matching_titles == [], f"Unsafe target {target_name} leaked into palette: {matching_titles}"
            assert plug.match_calls == []


@pytest.mark.asyncio
async def test_r_plgu_008_palette_explicit_launch_from_focused_input(
    tmp_path: Path,
) -> None:
    """R-PLGU-008/5 (T-712, T-713): Explicit palette command launches even while `#filter-input` has focus (F-4)."""
    root = tmp_path / "proj"
    root.mkdir()
    fw = root / "firmware.s19"
    fw.write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")

        inp = app.query_one("#filter-input", Input)
        inp.focus()
        await pilot.pause(0.05)
        assert app.focused is inp

        # Raw shortcut is suppressed while Input is focused...
        await pilot.press("I")
        await pilot.pause(0.05)
        assert len(app.screen_stack) == 1

        # ...but clearing the typed filter character while keeping focus on #filter-input
        # and selecting the entry end-to-end through live CommandPalette MUST launch (allow_input_focus=True).
        inp.value = ""
        await pilot.pause(0.05)
        assert app.focused is inp
        await pilot.press("ctrl+p")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CommandPalette),
            desc="CommandPalette open from focused Input",
        )
        pal_inp = app.screen.query_one(Input)
        pal_inp.value = "Inspect with S19 Inspector"
        await _wait_until(
            pilot,
            lambda: app.screen.query_one(CommandList).option_count >= 1,
            desc="CommandPalette filtered to S19 Inspector",
        )
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, _InspectScreen),
            desc="Plugin screen launched via live CommandPalette from focused Input",
        )

        assert len(app.screen_stack) == 2
        assert isinstance(app.screen, _InspectScreen)
        assert app.screen.target_path == fw


# ===========================================================================
# R-PLGU-009 — Quick dock status line, contextual key legend, top bar invariant
# ===========================================================================


@pytest.mark.asyncio
async def test_r_plgu_009_zero_plugin_quick_dock_silence(tmp_path: Path) -> None:
    """R-PLGU-009/1 (T-718): Zero-plugin enabled QuickDock renders NO `PLG` line."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "notes.txt").write_text("hi\n", encoding="utf-8")

    app = _make_app(tmp_path, root, plugin_registry=_registry())
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        assert app.plugin_registry.disabled is False
        assert app.plugin_registry.plugins == ()

        dock = app.query_one("#dock", QuickDock)
        plain = _assert_zero_overflow(dock, "QuickDock")
        assert "PLG" not in plain
        assert len(plain.splitlines()) <= dock.content_size.height


@pytest.mark.asyncio
async def test_r_plgu_009_loaded_plugin_quick_dock_height_budget_and_h7(
    tmp_path: Path,
) -> None:
    """R-PLGU-009/2 (T-718): Loaded QuickDock renders sanitized `PLG N · ...` and never overflows even at h=7 with drives."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "fw.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    loaded_with_raw_escapes = _loaded(
        plug,
        label_override=f"S19{_HOSTILE_ESCAPES} Inspector",
    )
    app = _make_app(tmp_path, root, plugin_registry=_registry(loaded_with_raw_escapes))
    anchors = (
        AnchorRoot(label="Home", path=str(tmp_path), kind="home"),
        AnchorRoot(label="Data", path=str(root), kind="drive"),
        AnchorRoot(label="Work", path=str(root), kind="drive"),
        AnchorRoot(label="Share", path=r"\\srv\share", kind="mount", is_remote=True),
    )
    app.explorer_anchors = anchors
    path_to_labels: dict[str, set[str]] = {}
    for a in anchors:
        path_to_labels.setdefault(a.path, set()).add(a.label)

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        dock = app.query_one("#dock", QuickDock)
        plain = _assert_zero_overflow(dock, "QuickDock(34)")
        lines = plain.splitlines()
        assert len(lines) <= dock.content_size.height
        assert "PLG 1 · S19 Inspector" in plain
        _assert_clean_text(plain, allow_newlines=True)

        # Verify _drive_spans match actual rendered drive lines at normal height.
        assert dock._drive_spans, "Expected drive spans in QuickDock"
        for dy, dx0, dx1, anc_path in dock._drive_spans:
            assert 0 <= dy < len(lines)
            assert any(lbl[:3] in lines[dy] for lbl in path_to_labels[anc_path])
            assert 0 <= dx0 < dx1 <= dock.content_size.width

        # Ultra-compact h=7 with drives (11 rows total - 4 chrome rows = 7 dock rows, F-7!).
        await pilot.resize_terminal(120, 11)
        await pilot.pause(0.1)
        dock_h = dock.content_size.height
        assert dock_h == 7, f"Expected ultra-compact dock height 7, got {dock_h}"
        compact_plain = _assert_zero_overflow(dock, "QuickDock(h=7)")
        compact_lines = compact_plain.splitlines()
        assert len(compact_lines) <= dock_h, (
            f"QuickDock overflowed h={dock_h} with {len(compact_lines)} lines: {compact_lines!r}"
        )
        for dy, dx0, dx1, anc_path in dock._drive_spans:
            assert 0 <= dy < len(compact_lines) <= dock_h
            assert any(lbl[:3] in compact_lines[dy] for lbl in path_to_labels[anc_path])


@pytest.mark.asyncio
async def test_r_plgu_009_disabled_plugin_quick_dock_line(tmp_path: Path) -> None:
    """R-PLGU-009/3 (T-718): Disabled plugins render `PLG OFF` inside QuickDock within height budget."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "fw.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    app = _make_app(tmp_path, root, no_plugins=True)
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        dock = app.query_one("#dock", QuickDock)
        plain = _assert_zero_overflow(dock, "QuickDock(disabled)")
        assert "PLG OFF" in plain
        assert len(plain.splitlines()) <= dock.content_size.height


@pytest.mark.asyncio
async def test_r_plgu_009_explorer_120x34_and_focus_transition_match_sync(
    tmp_path: Path,
) -> None:
    """R-PLGU-009/4 (T-722, T-723): Explorer 120x34 `#explorer-center` -> `#explorer-right` and Pane B focus sync `_active_plugin_match` (F-6)."""
    root = tmp_path / "exp_sync"
    root.mkdir()
    sub = root / "sub_dir"
    sub.mkdir()
    (sub / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    pane_b_dir = tmp_path / "pane_b_sync"
    pane_b_dir.mkdir()
    (pane_b_dir / "boot.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(
        tmp_path,
        root,
        explore=True,
        layout_mode="auto",
        plugin_registry=_registry(_loaded(plug)),
    )

    async with app.run_test(size=(120, 34)) as pilot:
        # Non-big-screen Explorer (120 < 145): Dossier is hidden, so KeyLegendBar MUST sync via _sync_active_plugin_match.
        assert app.is_big_screen is False
        await _wait_until(
            pilot,
            lambda: any(
                getattr(f, "name", "") == "firmware.s19"
                for f in app.explorer_right_listing.files
            ),
            desc="Explorer right listing populated for sub_dir",
        )

        # Focused on #explorer-center (directory): no active plugin match.
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause(0.05)
        assert app._active_plugin_match is None
        legend = app.query_one("#key-legend", KeyLegendBar)
        assert "Inspect" not in _static_plain(legend)

        # Move focus to #explorer-right (highlighting firmware.s19) -> immediate match sync!
        app.explorer_right_cursor = 0
        app.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
        await pilot.pause(0.05)
        assert app._active_plugin_match is not None
        assert app._active_plugin_match.id == "s19"
        legend_plain = _assert_zero_overflow(legend, "KeyLegendBar(Explorer 120)")
        assert " I " in legend_plain and "Inspect" in legend_plain

        # Move focus back to #explorer-center -> clears match immediately.
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause(0.05)
        assert app._active_plugin_match is None
        assert "Inspect" not in _static_plain(legend)

        # Dual Pane B focus transition with .s19 file also syncs immediately.
        app.action_toggle_dual_split()
        await pilot.pause(0.05)
        app.pane_b_load_dir(str(pane_b_dir), refresh=True)
        app.action_focus_pane_b()
        await pilot.pause(0.05)
        idx = next(
            i for i, e in enumerate(app._pane_b_entries()) if e.name == "boot.s19"
        )
        app.pane_b_set_cursor(idx)
        app.refresh_surfaces()
        await pilot.pause(0.05)
        assert app._active_plugin_match is not None
        assert app._active_plugin_match.id == "s19"
        pane_b_legend = _assert_zero_overflow(legend, "KeyLegendBar(Pane B 120)")
        assert " I " in pane_b_legend and "Inspect" in pane_b_legend


@pytest.mark.asyncio
async def test_r_plgu_009_key_legend_inspect_chip_widths_104_120_145(
    tmp_path: Path,
) -> None:
    """R-PLGU-009/5 (T-719): `KeyLegendBar` shows `I Inspect` at widths 104, 120, and 145 for matching files and omits otherwise."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")
    (root / "readme.txt").write_text("plain\n", encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        legend = app.query_one("#key-legend", KeyLegendBar)

        for width in (104, 120, 145):
            await pilot.resize_terminal(width, 34)
            await pilot.pause(0.08)
            plain = _assert_zero_overflow(legend, f"KeyLegendBar(Workbench w={width})")
            assert " I " in plain and "Inspect" in plain, (
                f"Missing `I Inspect` at w={width}: {plain!r}"
            )

        # Unmatched file omits `I Inspect`.
        await _select_tree_file(pilot, app, "readme.txt")
        plain_txt = _assert_zero_overflow(legend, "KeyLegendBar(unmatched)")
        assert "Inspect" not in plain_txt

    # Zero-plugin app omits `I Inspect` even on `.s19` file.
    app_zero = _make_app(tmp_path, root, plugin_registry=_registry())
    async with app_zero.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app_zero)
        await _select_tree_file(pilot, app_zero, "firmware.s19")
        legend_zero = app_zero.query_one("#key-legend", KeyLegendBar)
        assert "Inspect" not in _static_plain(legend_zero)


@pytest.mark.asyncio
async def test_r_plgu_009_top_bar_exact_two_chip_invariant(
    tmp_path: Path,
) -> None:
    """R-PLGU-009/6 (T-711): `TopBar._action_spans` stays exact length 2 (`new_folder`, `refresh`) at w=120."""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "firmware.s19").write_text(_sample_s19_bytes(), encoding="utf-8")

    plug = _TestPlugin(plugin_id="s19", label="S19 Inspector")
    app = _make_app(tmp_path, root, plugin_registry=_registry(_loaded(plug)))

    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_for_scan(pilot, app)
        await _select_tree_file(pilot, app, "firmware.s19")
        assert app._active_plugin_match is not None

        top_bar = app.query_one("#top-bar", TopBar)
        spans = top_bar._action_spans
        assert len(spans) == 2, f"TopBar action chips drifted: {spans!r}"
        assert [act for _, _, act in spans] == ["new_folder", "refresh"]


# ===========================================================================
# R-PLGU-010 — Keymap help modal plugin inspect entry
# ===========================================================================


def test_r_plgu_010_keymap_sections_plugin_inspect_entry() -> None:
    """R-PLGU-010/1 (T-720): `KEYMAP_SECTIONS` includes `('I', ..., 'plugin_inspect')` within 2-column height bounds."""
    by_section = {title: rows for title, _role, rows in KEYMAP_SECTIONS}
    assert "QUICK ACTIONS & TOOLS" in by_section
    quick_rows = by_section["QUICK ACTIONS & TOOLS"]

    matches = [
        (key, desc, act)
        for key, desc, act in quick_rows
        if key == "I" and act == "plugin_inspect"
    ]
    assert len(matches) == 1, f"Missing ('I', ..., 'plugin_inspect') in QUICK ACTIONS & TOOLS: {quick_rows!r}"
    assert matches[0][1].strip(), "Keymap description must be non-empty"

    # Two-column HelpModal height invariant: right column must not exceed left column.
    def _col_lines(secs: tuple[Any, ...]) -> int:
        return sum(1 + len(rows) for _, _, rows in secs) + max(0, len(secs) - 1)

    left_h = _col_lines(KEYMAP_SECTIONS[:3])
    right_h = _col_lines(KEYMAP_SECTIONS[3:])
    assert right_h <= left_h, f"Right column ({right_h}) exceeds left column ({left_h})"


def test_r_plgu_010_live_action_plugin_inspect_resolution() -> None:
    """R-PLGU-010/2 (T-720): `FolioApp.action_plugin_inspect` exists, is callable, and `I` binding resolves to it."""
    assert hasattr(FolioApp, "action_plugin_inspect")
    assert callable(getattr(FolioApp, "action_plugin_inspect"))

    found_binding = False
    for b in FolioApp.BINDINGS:
        key = b[0] if isinstance(b, tuple) else getattr(b, "key", "")
        act = b[1] if isinstance(b, tuple) else getattr(b, "action", "")
        if key == "I" and act == "plugin_inspect":
            found_binding = True
            break
    assert found_binding, "FolioApp.BINDINGS missing Binding('I', 'plugin_inspect', ...)"


@pytest.mark.asyncio
async def test_r_plgu_010_help_modal_renders_inspect_at_120x34_and_80x24(
    tmp_path: Path,
) -> None:
    """R-PLGU-010/3 (T-720): `HelpModal` renders the `I` plugin inspect shortcut cleanly at 120x34 and 80x24."""
    root = tmp_path / "proj"
    root.mkdir()
    for size in ((120, 34), (80, 24)):
        app = _make_app(tmp_path, root)
        async with app.run_test(size=size) as pilot:
            await _wait_for_scan(pilot, app)
            app.action_help()
            await pilot.pause(0.05)
            assert isinstance(app.screen, HelpModal)

            body = app.screen.query_one("#help-body", Static)
            plain = _assert_zero_overflow(body, f"HelpModal({size[0]}x{size[1]})")
            assert any(
                " I " in line and "plugin" in line.casefold()
                for line in plain.splitlines()
            ), f"HelpModal at {size} missing `I` plugin inspect row:\n{plain}"
