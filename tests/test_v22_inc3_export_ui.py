"""Independent blind acceptance tests for folio v2.2 increment 3 (Group export_ui).

Covers:
- R-CMPU-009: Reviewed folder-level Left-to-Right and Right-to-Left safe copy
- R-CMPU-010: Confirmed single-hunk copy in File Diff mode (split & unified)
- R-CMPU-011: Export Report modal entrypoints across folder, file, and hex diff views
- R-CMPU-012: Centered Export Report modal formats, toggles, extension tracking, and clipboard copy
- R-CMPU-013: Hostile export destination refusal inside Export Report modal

Written strictly blind against .dev-flow-v2.2/inc-3/ frozen contracts
(01-requirements.md, interfaces.md, graph.md, 03-rulings.md).
"""
from __future__ import annotations

import asyncio
import csv
import dataclasses
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from rich.text import Text
from textual.widgets import Button, Input, Static

import folio.actions as actions_mod
import folio.app as app_mod
from folio.actions import ActionError, ActionResult
from folio.app import FolioApp


# ---------------------------------------------------------------------------
# Fixtures & Helpers (strictly isolated from operator clipboard / home / FS watch)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate every test from the operator's real clipboard, home folder, and config."""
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

    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for key in list(os.environ):
        if key.casefold().startswith("onedrive"):
            monkeypatch.delenv(key, raising=False)

    copied: list[str] = []

    def _safe_copy(text: str, **_kwargs: Any) -> ActionResult:
        copied.append(text)
        return ActionResult(True, "Copied (isolated)", backend="mock")

    _patch_clipboard(monkeypatch, _safe_copy)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


def _patch_clipboard(
    monkeypatch: pytest.MonkeyPatch,
    fn: Callable[..., Any],
) -> None:
    """Patch copy_text_to_clipboard across folio.actions, folio.app, and folio.compare_screen."""
    monkeypatch.setattr(actions_mod, "copy_text_to_clipboard", fn)
    monkeypatch.setattr(app_mod, "copy_text_to_clipboard", fn, raising=False)
    try:
        import folio.compare_screen as compare_screen_mod
    except ImportError:
        compare_screen_mod = None
    if compare_screen_mod is not None:
        monkeypatch.setattr(
            compare_screen_mod,
            "copy_text_to_clipboard",
            fn,
            raising=False,
        )


def _can_symlink(tmp_path: Path) -> bool:
    """Return True if os.symlink succeeds on this OS/privilege level (F-8 Windows CI guard)."""
    if not hasattr(os, "symlink"):
        return False
    probe_target = tmp_path / ".sym_probe_target"
    probe_link = tmp_path / ".sym_probe_link"
    try:
        probe_target.write_text("ok", encoding="utf-8")
        os.symlink(probe_target, probe_link)
        return True
    except (OSError, NotImplementedError):
        return False
    finally:
        for p in (probe_link, probe_target):
            try:
                p.unlink()
            except OSError:
                pass


def _require_symlink(tmp_path: Path) -> None:
    if not _can_symlink(tmp_path):
        pytest.skip("os.symlink unavailable without privilege on this platform")


def _symlink(src: Path, dst: Path, *, target_is_directory: bool = False) -> None:
    os.symlink(src, dst, target_is_directory=target_is_directory)


def _make_app(
    tmp_path: Path,
    initial_path: str | Path,
) -> FolioApp:
    """Create a fully isolated FolioApp with fs_watch disabled."""
    return FolioApp(
        initial_path=initial_path,
        bookmarks_path=tmp_path / "bookmarks.json",
        tools_path=tmp_path / "tools.json",
        fs_watch_enabled=False,
        explore=False,
        layout_mode="compact",
    )


def _widget_text(widget: Any) -> str:
    """Extract plain text from a Static or Button widget."""
    if isinstance(widget, Button):
        lbl = widget.label
        return lbl.plain if isinstance(lbl, Text) else str(lbl)
    if isinstance(widget, Static):
        rendered = widget.render()
        return rendered.plain if isinstance(rendered, Text) else str(rendered)
    return str(widget)


def _collect_compare_notices(app: FolioApp, screen: Any) -> str:
    """Gather visible status notices across CompareScreen widgets and app notifications."""
    parts: list[str] = []
    for wid in ("#cmp-footer", "#cmp-header", "#cmp-folder-table", "#cmp-file-view"):
        try:
            w = screen.query_one(wid)
        except Exception:
            continue
        notice_attr = getattr(w, "status_notice", "")
        if notice_attr:
            parts.append(str(notice_attr))
        parts.append(_widget_text(w))
    for note in getattr(app, "_notifications", ()):
        msg = getattr(note, "message", note)
        parts.append(str(msg))
    return "\n".join(parts)


def _modal_bound_sources(modal: Any) -> tuple[Any, Any]:
    """Return (folder_result, file_result) bound to a CompareExportModal instance."""
    folder_res = getattr(modal, "folder_result", None)
    if folder_res is None:
        folder_res = getattr(modal, "_folder_result", None)
    file_res = getattr(modal, "file_result", None)
    if file_res is None:
        file_res = getattr(modal, "_file_result", None)
    return folder_res, file_res


async def _wait_until(
    pilot: Any,
    predicate: Callable[[], Any],
    *,
    timeout: float = 6.0,
    desc: str = "condition",
) -> Any:
    """Poll Textual Pilot until predicate() returns a truthy value or fail loudly."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        val = predicate()
        if val:
            return val
        await pilot.pause(0.02)
    raise AssertionError(f"Timed out after {timeout:.1f}s waiting for {desc}")


async def _open_compare_via_picker(
    pilot: Any,
    app: FolioApp,
    left: Path,
    right: Path,
) -> Any:
    """Launch CompareScreen for two folders or two files via C -> ComparePickerModal."""
    from folio.compare_screen import ComparePickerModal, CompareScreen

    await pilot.pause(0.05)
    await pilot.press("C")
    await _wait_until(
        pilot,
        lambda: isinstance(app.screen, ComparePickerModal)
        and bool(app.screen.query("#cmp-left-input"))
        and bool(app.screen.query("#cmp-right-input")),
        desc="ComparePickerModal to open and mount inputs via C",
    )
    picker = app.screen
    picker.query_one("#cmp-left-input", Input).value = str(left)
    picker.query_one("#cmp-right-input", Input).value = str(right)
    await pilot.pause()
    await pilot.click("#cmp-start-btn")
    await _wait_until(
        pilot,
        lambda: isinstance(app.screen, CompareScreen)
        and bool(app.screen.query("#cmp-folder-table"))
        and bool(app.screen.query("#cmp-filter-input"))
        and bool(app.screen.query("#cmp-file-view")),
        desc="CompareScreen to open and mount children from ComparePickerModal",
    )
    return app.screen


async def _wait_folder_ready(
    pilot: Any,
    screen: Any,
    *,
    prev_result: Any = None,
    min_rows: int = 1,
) -> tuple[Any, Any]:
    """Wait until CompareScreen's folder comparison worker has finished populating rows."""
    table = screen.query_one("#cmp-folder-table")

    def _ready() -> bool:
        res = getattr(screen, "_folder_result", None)
        if res is None or res is prev_result:
            return False
        return len(table.rows) >= min_rows

    await _wait_until(pilot, _ready, desc="folder compare scan completion")
    return table, getattr(screen, "_folder_result", None)


async def _select_folder_row(pilot: Any, table: Any, rel_path: str) -> Any:
    """Move CompareFolderTable cursor deterministically to the row with rel_path."""
    idx = next(
        (i for i, row in enumerate(table.rows) if row.rel_path == rel_path),
        None,
    )
    assert idx is not None, (
        f"Expected row {rel_path!r} in {[r.rel_path for r in table.rows]}"
    )
    table.jump_first()
    if idx > 0:
        table.move_cursor(idx)
    await pilot.pause()
    sel = table.selected_row()
    assert sel is not None and sel.rel_path == rel_path
    return sel


def _make_two_hunk_files(work: Path) -> tuple[Path, Path]:
    """Create two 26-line text files with 2 widely separated hunks (lines 1 and 22)."""
    ctx = [f"ctx-{i:02d}" for i in range(2, 22)]
    tail = [f"tail-{i:02d}" for i in range(23, 27)]
    left_lines = ["alpha-left", *ctx, "omega-left", *tail]
    right_lines = ["alpha-right", *ctx, "omega-right", *tail]
    left_file = work / "left.txt"
    right_file = work / "right.txt"
    left_file.write_text("\n".join(left_lines) + "\n", encoding="utf-8")
    right_file.write_text("\n".join(right_lines) + "\n", encoding="utf-8")
    return left_file, right_file


def _export_chip_offset(header: Any) -> tuple[int, int]:
    """Locate the clickable [E Export] action span in CompareHeaderBar and return click offset."""
    spans = getattr(header, "_action_spans", [])
    export_spans = [s for s in spans if s[3] == "export"]
    assert export_spans, (
        f"Expected an 'export' action span in CompareHeaderBar._action_spans, got {spans!r}"
    )
    line_y, x0, x1, _action, _value = export_spans[0]
    assert x1 > x0, f"Invalid export action span bounds: {export_spans[0]!r}"
    plain_lines = _widget_text(header).splitlines()
    assert 0 <= line_y < len(plain_lines)
    assert "Export" in plain_lines[line_y] or "E" in plain_lines[line_y]
    pad_left = header.content_region.x - header.region.x
    pad_top = header.content_region.y - header.region.y
    return (pad_left + (x0 + x1) // 2, pad_top + line_y)


class _NtOsProxy:
    """Proxy wrapping stdlib os with name='nt' solely for isolated Windows reserved-name checks."""

    name = "nt"

    def __getattr__(self, attr: str) -> Any:
        return getattr(os, attr)


# ---------------------------------------------------------------------------
# R-CMPU-009: Reviewed folder-level Left-to-Right and Right-to-Left safe copy
# ---------------------------------------------------------------------------


def test_cmpu_009_copy_opens_modal_and_cancel_writes_zero_bytes_or_dirs(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/1: Pressing > opens CompareSyncModal; Cancel creates zero dirs/bytes (F-1)."""
    from folio.compare_screen import CompareScreen, CompareSyncModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    (left / "new_sub" / "deep").mkdir(parents=True)
    right.mkdir(parents=True)
    src_file = left / "new_sub" / "deep" / "release.txt"
    src_file.write_text("RELEASE_BUILD_42\n", encoding="utf-8")
    (left / "keep.txt").write_text("same\n", encoding="utf-8")
    (right / "keep.txt").write_text("same\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, _ = await _wait_folder_ready(pilot, screen, min_rows=2)

            await _select_folder_row(pilot, table, "new_sub/deep/release.txt")
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal to open on >",
            )
            modal = app.screen
            assert modal.focused is not None and modal.focused.id == "cmp-sync-commit"
            # F-1 invariant: opening pre-flight modal MUST NOT create missing subdirs or files.
            assert not (right / "new_sub").exists()

            modal_text = "\n".join(
                _widget_text(modal.query_one(wid))
                for wid in ("#cmp-sync-summary", "#cmp-sync-body", "#cmp-sync-policy")
            )
            assert "release.txt" in modal_text

            # Cancel via Escape must write zero bytes and create zero directories.
            await pilot.press("escape")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal to dismiss on Escape",
            )
            assert not (right / "new_sub").exists()
            assert screen.modified is False

    asyncio.run(_run())


def test_cmpu_009_ltr_commit_creates_subdir_copies_and_recompares(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/2: Committing nested L->R copy creates subdir, writes bytes, sets modified, re-compares."""
    from folio.compare_screen import CompareScreen, CompareSyncModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    (left / "new_sub" / "deep").mkdir(parents=True)
    right.mkdir(parents=True)
    payload = "NESTED_RELEASE_PAYLOAD_V2\n"
    (left / "new_sub" / "deep" / "release.txt").write_text(payload, encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, initial_res = await _wait_folder_ready(pilot, screen, min_rows=1)

            await _select_folder_row(pilot, table, "new_sub/deep/release.txt")
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal to open for nested L->R copy",
            )
            assert not (right / "new_sub").exists()

            await pilot.click("#cmp-sync-commit")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal to dismiss after commit",
            )
            dest = right / "new_sub" / "deep" / "release.txt"
            await _wait_until(
                pilot,
                lambda: dest.is_file()
                and getattr(screen, "_folder_result", None) is not initial_res,
                desc="re-compare completion after L->R commit",
            )
            assert dest.read_text(encoding="utf-8") == payload
            assert screen.modified is True
            row = next(
                r for r in table.rows if r.rel_path == "new_sub/deep/release.txt"
            )
            assert row.status == "same"

    asyncio.run(_run())


def test_cmpu_009_rtl_commit_copies_right_to_left_and_recompares(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/3: Pressing < on right_only and committing via Alt+C copies R->L safely and re-compares."""
    from folio.compare_screen import CompareScreen, CompareSyncModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    payload = "RIGHT_ORIGINATED_ARTIFACT\n"
    (right / "from_right.txt").write_text(payload, encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, initial_res = await _wait_folder_ready(pilot, screen, min_rows=1)

            await _select_folder_row(pilot, table, "from_right.txt")
            await pilot.press("<")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal to open on <",
            )
            assert not (left / "from_right.txt").exists()

            await pilot.press("alt+c")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal to dismiss after Alt+C commit",
            )
            dest = left / "from_right.txt"
            await _wait_until(
                pilot,
                lambda: dest.is_file()
                and getattr(screen, "_folder_result", None) is not initial_res,
                desc="re-compare completion after R->L commit",
            )
            assert dest.read_text(encoding="utf-8") == payload
            assert screen.modified is True
            row = next(r for r in table.rows if r.rel_path == "from_right.txt")
            assert row.status == "same"

    asyncio.run(_run())


def test_cmpu_009_collision_policies_keep_both_skip_and_overwrite(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/4: keep_both (default), skip (Alt+P), and overwrite (Alt+P x2) behave safely."""
    from folio.compare_screen import CompareScreen, CompareSyncModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)

    # Distinct lengths ensure differing status in fast/content/size_only modes;
    # keep left mtime current so overwrite matches left cleanly on re-compare.
    old_t = time.time() - 20.0
    for name, ltxt, rtxt in (
        ("alpha.txt", "ALPHA_LEFT_V1\n", "ALPHA_RIGHT_ORIGINAL_V2_LONGER\n"),
        ("beta.txt", "BETA_LEFT_V1\n", "BETA_RIGHT_ORIGINAL_V2_LONGER\n"),
        ("gamma.txt", "GAMMA_LEFT_V1\n", "GAMMA_RIGHT_ORIGINAL_V2_LONGER\n"),
    ):
        (left / name).write_text(ltxt, encoding="utf-8")
        rf = right / name
        rf.write_text(rtxt, encoding="utf-8")
        os.utime(rf, (old_t, old_t))

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, res_0 = await _wait_folder_ready(pilot, screen, min_rows=3)

            # 1) keep_both (default policy) on alpha.txt
            await _select_folder_row(pilot, table, "alpha.txt")
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal for keep_both",
            )
            await pilot.press("alt+c")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal dismiss after keep_both",
            )
            _, res_1 = await _wait_folder_ready(pilot, screen, prev_result=res_0, min_rows=4)
            assert (right / "alpha.txt").read_text(encoding="utf-8") == (
                "ALPHA_RIGHT_ORIGINAL_V2_LONGER\n"
            )
            siblings = [
                p
                for p in right.iterdir()
                if p.name.startswith("alpha") and p.name != "alpha.txt"
            ]
            assert len(siblings) == 1, f"Expected one keep_both sibling, got {siblings}"
            assert siblings[0].read_text(encoding="utf-8") == "ALPHA_LEFT_V1\n"
            assert screen.modified is True

            # 2) skip (Alt+P once) on beta.txt
            right_before_skip = {p.name for p in right.iterdir()}
            await _select_folder_row(pilot, table, "beta.txt")
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal for skip",
            )
            modal = app.screen
            await pilot.press("alt+p")
            await pilot.pause(0.05)
            policy_text = "\n".join(
                _widget_text(modal.query_one(wid))
                for wid in ("#cmp-sync-summary", "#cmp-sync-body", "#cmp-sync-policy")
            ).casefold()
            assert "skip" in policy_text
            await pilot.press("alt+c")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal dismiss after skip",
            )
            await pilot.pause(0.1)
            assert (right / "beta.txt").read_text(encoding="utf-8") == (
                "BETA_RIGHT_ORIGINAL_V2_LONGER\n"
            )
            assert {p.name for p in right.iterdir()} == right_before_skip

            # 3) overwrite (Alt+P twice) on gamma.txt
            res_before_overwrite = getattr(screen, "_folder_result", None)
            await _select_folder_row(pilot, table, "gamma.txt")
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareSyncModal),
                desc="CompareSyncModal for overwrite",
            )
            modal = app.screen
            await pilot.press("alt+p")
            await pilot.press("alt+p")
            await pilot.pause(0.05)
            policy_text = "\n".join(
                _widget_text(modal.query_one(wid))
                for wid in ("#cmp-sync-summary", "#cmp-sync-body", "#cmp-sync-policy")
            ).casefold()
            assert "overwrite" in policy_text
            await pilot.click("#cmp-sync-commit")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareSyncModal dismiss after overwrite",
            )
            await _wait_until(
                pilot,
                lambda: getattr(screen, "_folder_result", None) is not res_before_overwrite
                and any(
                    r.rel_path == "gamma.txt" and r.status == "same"
                    for r in table.rows
                ),
                desc="re-compare showing gamma.txt as same after overwrite",
            )
            assert (right / "gamma.txt").read_text(encoding="utf-8") == "GAMMA_LEFT_V1\n"

    asyncio.run(_run())


def test_cmpu_009_ui_refuses_symlinks_mismatch_error_and_missing_source(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/5: Refuses symlink source/dest/ancestor (incl. TOCTOU overwrite), error, mismatch, and missing-source."""
    _require_symlink(tmp_path)

    from folio.compare_screen import CompareScreen, CompareSyncModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    outside_dir = tmp_path / "outside_dir"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    outside_dir.mkdir(parents=True)

    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("ORIGINAL_SECRET", encoding="utf-8")

    # 1. Symlink source row
    _symlink(outside_secret, left / "src_link.txt")
    # 2. Pre-existing symlink destination target
    (left / "dst_link.txt").write_text("ATTACKER_PAYLOAD", encoding="utf-8")
    _symlink(outside_secret, right / "dst_link.txt")
    # 3. TOCTOU regular pair swapped to symlink destination under policy="overwrite"
    (left / "toctou.txt").write_text("ATTACKER_PAYLOAD", encoding="utf-8")
    (right / "toctou.txt").write_text("LEGIT_RIGHT_CONTENT_LONGER", encoding="utf-8")
    # 4. Symlinked destination ancestor directory
    (left / "anc").mkdir()
    (left / "anc" / "nested.txt").write_text("NESTED_PAYLOAD", encoding="utf-8")
    _symlink(outside_dir, right / "anc", target_is_directory=True)
    # 5. Type mismatch (file vs directory)
    (left / "mismatch").write_text("FILE_SIDE", encoding="utf-8")
    (right / "mismatch").mkdir()
    (right / "mismatch" / "keep.txt").write_text("DIR_SIDE", encoding="utf-8")
    # 6. Missing source for L->R (right_only)
    (right / "only_r.txt").write_text("ONLY_ON_RIGHT", encoding="utf-8")
    # 7. Unreadable directory to trigger an error row (non-root POSIX)
    unreadable = left / "unreadable_dir"
    unreadable.mkdir()
    (unreadable / "hidden.txt").write_text("secret", encoding="utf-8")
    if os.name != "nt":
        os.chmod(unreadable, 0o000)

    try:

        async def _run() -> None:
            app = _make_app(tmp_path, work)
            async with app.run_test(size=(150, 44)) as pilot:
                screen = await _open_compare_via_picker(pilot, app, left, right)
                table, _ = await _wait_folder_ready(pilot, screen, min_rows=5)

                # Refusal checks that must NEVER open CompareSyncModal
                immediate_refusals = [
                    "src_link.txt",
                    "dst_link.txt",
                    "mismatch",
                    "only_r.txt",
                ]
                if any(r.rel_path == "anc/nested.txt" for r in table.rows):
                    immediate_refusals.append("anc/nested.txt")
                elif any(r.rel_path == "anc" for r in table.rows):
                    immediate_refusals.append("anc")
                error_rows = [r.rel_path for r in table.rows if r.status == "error"]
                immediate_refusals.extend(error_rows)

                for rel in immediate_refusals:
                    await _select_folder_row(pilot, table, rel)
                    await pilot.press(">")
                    await pilot.pause(0.08)
                    assert isinstance(app.screen, CompareScreen), (
                        f"Row {rel!r} must be refused without opening CompareSyncModal"
                    )

                assert not (right / "src_link.txt").exists()
                assert not (left / "only_r.txt").exists()
                assert (right / "mismatch").is_dir()
                assert (right / "mismatch" / "keep.txt").read_text(encoding="utf-8") == "DIR_SIDE"
                assert list(outside_dir.iterdir()) == []
                assert outside_secret.read_text(encoding="utf-8") == "ORIGINAL_SECRET"

                # TOCTOU attack (F-1): open CompareSyncModal on regular toctou.txt,
                # switch policy to overwrite, then swap right/toctou.txt -> symlink(outside_secret)
                await _select_folder_row(pilot, table, "toctou.txt")
                await pilot.press(">")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareSyncModal),
                    desc="CompareSyncModal on toctou.txt",
                )
                await pilot.press("alt+p")
                await pilot.press("alt+p")
                await pilot.pause(0.05)

                # Swap regular destination file to symlink right before commit
                (right / "toctou.txt").unlink()
                _symlink(outside_secret, right / "toctou.txt")

                await pilot.click("#cmp-sync-commit")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareScreen),
                    desc="CompareSyncModal to finish after TOCTOU refusal",
                )
                await pilot.pause(0.1)
                assert outside_secret.read_text(encoding="utf-8") == "ORIGINAL_SECRET"
                assert (right / "toctou.txt").is_symlink()
                assert screen.modified is False

        asyncio.run(_run())
    finally:
        if os.name != "nt":
            os.chmod(unreadable, 0o700)


def test_cmpu_009_plan_compare_row_copy_unit_guards(tmp_path: Path) -> None:
    """R-CMPU-009/6: Direct unit verification of plan_compare_row_copy guards (T-509, F-1)."""
    _require_symlink(tmp_path)

    from folio.compare_screen import plan_compare_row_copy

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    (left / "deep" / "sub").mkdir(parents=True)
    right.mkdir(parents=True)

    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("ORIGINAL_SECRET", encoding="utf-8")
    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()

    (left / "plain.txt").write_text("LEFT_PLAIN", encoding="utf-8")
    (left / "deep" / "sub" / "nested.txt").write_text("NESTED", encoding="utf-8")
    (right / "only_r.txt").write_text("RIGHT_ONLY", encoding="utf-8")
    (left / "target_sym.txt").write_text("ATTACKER", encoding="utf-8")
    (right / "target_sym.txt").write_text("TEMP_BEFORE_SWAP_LONGER", encoding="utf-8")
    (left / "anc_dir").mkdir()
    (left / "anc_dir" / "child.txt").write_text("CHILD", encoding="utf-8")

    # Obtain authentic FolderCompareRow instances via real CompareScreen scan
    rows_by_rel: dict[str, Any] = {}

    async def _collect_rows() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, _ = await _wait_folder_ready(pilot, screen, min_rows=4)
            for row in table.rows:
                rows_by_rel[row.rel_path] = row

    asyncio.run(_collect_rows())

    plain_row = rows_by_rel["plain.txt"]
    nested_row = rows_by_rel["deep/sub/nested.txt"]
    only_r_row = rows_by_rel["only_r.txt"]
    target_sym_row = rows_by_rel["target_sym.txt"]
    anc_child_row = rows_by_rel["anc_dir/child.txt"]

    # 1. Valid L->R without mkdir
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        plain_row, "left_to_right", str(left), str(right)
    )
    assert err is None
    assert src == str(left / "plain.txt")
    assert dst_parent == str(right)
    assert needs_mkdir is False

    # 2. Valid nested L->R with needs_mkdir=True (MUST NOT create right/deep yet!)
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        nested_row, "left_to_right", str(left), str(right)
    )
    assert err is None
    assert src == str(left / "deep" / "sub" / "nested.txt")
    assert dst_parent == str(right / "deep" / "sub")
    assert needs_mkdir is True
    assert not (right / "deep").exists()

    # 3. Valid R->L
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        only_r_row, "right_to_left", str(left), str(right)
    )
    assert err is None
    assert src == str(right / "only_r.txt")
    assert dst_parent == str(left)
    assert needs_mkdir is False

    # 4. Missing source (L->R on right_only) & invalid direction
    assert plan_compare_row_copy(only_r_row, "left_to_right", str(left), str(right))[3]
    assert plan_compare_row_copy(plain_row, "invalid_dir", str(left), str(right))[3]

    # 5. Refused row flags/statuses: is_link, link, error, type_mismatch
    for mutated in (
        dataclasses.replace(plain_row, is_link=True),
        dataclasses.replace(plain_row, status="link"),
        dataclasses.replace(plain_row, status="error"),
        dataclasses.replace(plain_row, status="type_mismatch"),
    ):
        src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
            mutated, "left_to_right", str(left), str(right)
        )
        assert src is None and dst_parent is None and needs_mkdir is False and err

    # 6. Hostile rel_path inputs & basename mismatch
    for bad_rel in (
        "",
        ".",
        "..",
        "../plain.txt",
        "sub/../plain.txt",
        "./plain.txt",
        "sub//plain.txt",
        "plain\x00.txt",
        r"sub\plain.txt",
        "C:plain.txt",
        "//server/share/plain.txt",
        "different_name.txt",
    ):
        mutated = dataclasses.replace(plain_row, rel_path=bad_rel)
        src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
            mutated, "left_to_right", str(left), str(right)
        )
        assert src is None and dst_parent is None and err, (
            f"Hostile rel_path {bad_rel!r} must be refused"
        )

    # 7. Live symlink destination target (T-509 / F-1)
    (right / "target_sym.txt").unlink()
    _symlink(outside_secret, right / "target_sym.txt")
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        target_sym_row, "left_to_right", str(left), str(right)
    )
    assert src is None and dst_parent is None and err
    assert "link" in err.casefold() or "refus" in err.casefold()

    # 8. Live symlink destination ancestor
    _symlink(outside_dir, right / "anc_dir", target_is_directory=True)
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        anc_child_row, "left_to_right", str(left), str(right)
    )
    assert src is None and dst_parent is None and err

    # 9. Live symlink source (TOCTOU swap after scan)
    (left / "plain.txt").unlink()
    _symlink(outside_secret, left / "plain.txt")
    src, dst_parent, needs_mkdir, err = plan_compare_row_copy(
        plain_row, "left_to_right", str(left), str(right)
    )
    assert src is None and dst_parent is None and err
    assert outside_secret.read_text(encoding="utf-8") == "ORIGINAL_SECRET"


def test_cmpu_009_safe_subdir_and_execute_row_copy_symlink_proof(
    tmp_path: Path,
) -> None:
    """R-CMPU-009/7: Direct unit checks on safe_ensure_dest_subdir & execute_compare_row_copy (T-519, F-1)."""
    _require_symlink(tmp_path)

    from folio.compare_screen import execute_compare_row_copy, safe_ensure_dest_subdir

    left = tmp_path / "left"
    right = tmp_path / "right"
    outside_dir = tmp_path / "outside_dir"
    left.mkdir()
    right.mkdir()
    outside_dir.mkdir()
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("ORIGINAL_SECRET", encoding="utf-8")

    # 1. safe_ensure_dest_subdir normal creation
    err = safe_ensure_dest_subdir(str(right), str(right / "nested" / "level2"))
    assert err is None
    assert (right / "nested" / "level2").is_dir()

    # 2. safe_ensure_dest_subdir refuses symlink ancestor, file ancestor, and root escape
    _symlink(outside_dir, right / "sym_anc", target_is_directory=True)
    assert safe_ensure_dest_subdir(str(right), str(right / "sym_anc" / "sub")) is not None
    assert not (outside_dir / "sub").exists()

    (right / "file_blocker").write_text("not a dir", encoding="utf-8")
    assert safe_ensure_dest_subdir(str(right), str(right / "file_blocker" / "sub")) is not None

    assert safe_ensure_dest_subdir(str(right), str(outside_dir / "escaped")) is not None
    assert not (outside_dir / "escaped").exists()

    # 3. T-519: execute_compare_row_copy with policy="overwrite" on symlink dest target MUST refuse
    src_attack = left / "a.txt"
    src_attack.write_text("ATTACKER_PAYLOAD", encoding="utf-8")
    _symlink(outside_secret, right / "a.txt")
    outcome = execute_compare_row_copy(
        str(src_attack),
        str(right),
        dest_root=str(right),
        policy="overwrite",
        needs_mkdir=False,
    )
    assert len(outcome.failed) >= 1
    assert outside_secret.read_text(encoding="utf-8") == "ORIGINAL_SECRET"
    assert (right / "a.txt").is_symlink()

    # 4. Symlink source refused
    src_sym = left / "sym_src.txt"
    _symlink(outside_secret, src_sym)
    outcome_sym = execute_compare_row_copy(
        str(src_sym),
        str(right),
        dest_root=str(right),
        policy="overwrite",
        needs_mkdir=False,
    )
    assert len(outcome_sym.failed) >= 1
    assert not (right / "sym_src.txt").exists()

    # 5. File over existing directory refused under overwrite (no writing inside dir!)
    src_file = left / "clash"
    src_file.write_text("FILE_OVER_DIR", encoding="utf-8")
    (right / "clash").mkdir()
    outcome_dir_clash = execute_compare_row_copy(
        str(src_file),
        str(right),
        dest_root=str(right),
        policy="overwrite",
        needs_mkdir=False,
    )
    assert len(outcome_dir_clash.failed) >= 1

    # 6. F-12: Directory containing nested symlink MUST be refused before creating target dir or copying earlier files
    pkg_src = left / "pkg"
    pkg_src.mkdir()
    (pkg_src / "a_first.txt").write_text("FIRST_FILE", encoding="utf-8")
    _symlink(outside_secret, pkg_src / "z_nested_link.txt")
    outcome_pkg = execute_compare_row_copy(
        str(pkg_src),
        str(right),
        dest_root=str(right),
        policy="overwrite",
        needs_mkdir=False,
    )
    assert len(outcome_pkg.failed) >= 1
    assert not (right / "pkg").exists(), "F-12: partial directory created before rejecting nested symlink"
    assert (right / "clash").is_dir()
    assert not (right / "clash" / "clash").exists()

    # 6. Regular file skip, keep_both, overwrite, and needs_mkdir=True
    src_reg = left / "doc.txt"
    src_reg.write_text("NEW_VERSION", encoding="utf-8")
    dst_reg = right / "doc.txt"
    dst_reg.write_text("OLD_VERSION", encoding="utf-8")

    out_skip = execute_compare_row_copy(
        str(src_reg), str(right), dest_root=str(right), policy="skip"
    )
    assert not out_skip.failed
    assert out_skip.skipped == (str(src_reg),)
    assert dst_reg.read_text(encoding="utf-8") == "OLD_VERSION"

    out_kb = execute_compare_row_copy(
        str(src_reg), str(right), dest_root=str(right), policy="keep_both"
    )
    assert not out_kb.failed
    assert dst_reg.read_text(encoding="utf-8") == "OLD_VERSION"
    kb_siblings = [
        p for p in right.iterdir() if p.name.startswith("doc") and p.name != "doc.txt"
    ]
    assert len(kb_siblings) == 1
    assert kb_siblings[0].read_text(encoding="utf-8") == "NEW_VERSION"

    out_ow = execute_compare_row_copy(
        str(src_reg), str(right), dest_root=str(right), policy="overwrite"
    )
    assert not out_ow.failed
    assert dst_reg.read_text(encoding="utf-8") == "NEW_VERSION"

    out_mkdir = execute_compare_row_copy(
        str(src_reg),
        str(right / "fresh" / "sub"),
        dest_root=str(right),
        policy="keep_both",
        needs_mkdir=True,
    )
    assert not out_mkdir.failed
    assert (right / "fresh" / "sub" / "doc.txt").read_text(encoding="utf-8") == "NEW_VERSION"

    # 7. Regular empty directory copy succeeds cleanly
    src_empty_dir = left / "empty_dir"
    src_empty_dir.mkdir()
    out_dir = execute_compare_row_copy(
        str(src_empty_dir), str(right), dest_root=str(right), policy="keep_both"
    )
    assert not out_dir.failed
    assert (right / "empty_dir").is_dir()


# ---------------------------------------------------------------------------
# R-CMPU-010: Confirmed single-hunk copy in File Diff mode
# ---------------------------------------------------------------------------


def test_cmpu_010_split_ltr_confirm_splices_only_selected_hunk_and_cancel_noop(
    tmp_path: Path,
) -> None:
    """R-CMPU-010/1: Split mode > opens HunkCopyConfirmModal; Cancel is no-op; Confirm splices only Hunk 1 (T-513)."""
    from folio.compare_screen import CompareScreen, HunkCopyConfirmModal

    work = tmp_path / "work"
    work.mkdir()
    left_file, right_file = _make_two_hunk_files(work)
    orig_left = left_file.read_text(encoding="utf-8")
    orig_right = right_file.read_text(encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_file, right_file)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None
                and file_view.view_mode == "split",
                desc="Split text file diff to load",
            )
            assert file_view.current_hunk_id() == 1
            first_diff = file_view.diff_result

            # Trigger > -> HunkCopyConfirmModal opens WITHOUT writing
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, HunkCopyConfirmModal),
                desc="HunkCopyConfirmModal to open on >",
            )
            modal = app.screen
            assert modal.focused is not None and modal.focused.id == "cmp-hunk-confirm"
            assert right_file.read_text(encoding="utf-8") == orig_right

            # Cancel writes zero bytes and keeps modified == False
            await pilot.click("#cmp-hunk-cancel")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="HunkCopyConfirmModal to dismiss on Cancel",
            )
            assert right_file.read_text(encoding="utf-8") == orig_right
            assert left_file.read_text(encoding="utf-8") == orig_left
            assert screen.modified is False

            # Trigger > again and Confirm -> splices ONLY Hunk 1 L->R, re-diffs, sets modified=True
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, HunkCopyConfirmModal),
                desc="HunkCopyConfirmModal to reopen on >",
            )
            await pilot.click("#cmp-hunk-confirm")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen)
                and file_view.diff_result is not first_diff,
                desc="re-diff after confirmed L->R hunk copy",
            )
            updated_right_lines = right_file.read_text(encoding="utf-8").splitlines()
            assert updated_right_lines[0] == "alpha-left"
            assert updated_right_lines[21] == "omega-right"  # Hunk 2 MUST stay untouched!
            assert left_file.read_text(encoding="utf-8") == orig_left
            assert screen.modified is True
            assert len(file_view.diff_result.hunks) == 1

    asyncio.run(_run())

    # F-10: Esc during in-flight _hunk_busy MUST NOT dismiss CompareScreen with modified=False
    import folio.compare_file as compare_file_mod
    import folio.compare_screen as compare_screen_mod

    work2 = tmp_path / "work_hunk_busy"
    work2.mkdir()
    l2, r2 = _make_two_hunk_files(work2)
    hunk_started = threading.Event()
    hunk_release = threading.Event()
    orig_apply = compare_file_mod.apply_hunk_copy

    def _gated_apply(*args: Any, **kwargs: Any) -> Any:
        hunk_started.set()
        hunk_release.wait(timeout=5.0)
        return orig_apply(*args, **kwargs)

    orig_screen_apply = getattr(compare_screen_mod, "apply_hunk_copy", orig_apply)
    compare_file_mod.apply_hunk_copy = _gated_apply
    compare_screen_mod.apply_hunk_copy = _gated_apply

    async def _run_hunk_busy() -> None:
        app = _make_app(tmp_path, work2)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, l2, r2)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None and len(file_view.diff_result.hunks) == 2,
                desc="two-hunk file diff loaded for F-10",
            )
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, HunkCopyConfirmModal),
                desc="HunkCopyConfirmModal open for F-10",
            )
            await pilot.click("#cmp-hunk-confirm")
            await _wait_until(
                pilot,
                lambda: hunk_started.is_set() and getattr(screen, "_hunk_busy", False),
                desc="in-flight hunk worker active for F-10",
            )
            await pilot.press("escape")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen), (
                "F-10: Esc dismissed CompareScreen while _hunk_busy was True"
            )
            hunk_release.set()
            await _wait_until(
                pilot,
                lambda: not getattr(screen, "_hunk_busy", False) and screen.modified is True,
                desc="hunk worker finished and marked screen modified",
            )

    try:
        asyncio.run(_run_hunk_busy())
    finally:
        hunk_release.set()
        compare_file_mod.apply_hunk_copy = orig_apply
        compare_screen_mod.apply_hunk_copy = orig_screen_apply


def test_cmpu_010_unified_mode_rtl_hunk_copy_uses_unified_hunk_mapping(
    tmp_path: Path,
) -> None:
    """R-CMPU-010/2: Unified mode (u) step ] to Hunk 2 and < splices ONLY Hunk 2 R->L (F-3)."""
    from folio.compare_screen import CompareScreen, HunkCopyConfirmModal

    work = tmp_path / "work"
    work.mkdir()
    left_file, right_file = _make_two_hunk_files(work)
    orig_right = right_file.read_text(encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_file, right_file)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None
                and file_view.view_mode == "split",
                desc="text file diff to load before switching to unified",
            )
            await pilot.press("u")
            await _wait_until(
                pilot,
                lambda: file_view.view_mode == "unified",
                desc="switch to unified view via u",
            )
            # Step in unified mode until cursor targets Hunk 2
            for _ in range(4):
                if file_view.current_hunk_id() == 2:
                    break
                await pilot.press("]")
                await pilot.pause(0.05)
            assert file_view.current_hunk_id() == 2, (
                f"Expected unified cursor on hunk 2, got {file_view.current_hunk_id()}"
            )

            before_diff = file_view.diff_result
            await pilot.press("<")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, HunkCopyConfirmModal),
                desc="HunkCopyConfirmModal to open on < in unified mode",
            )
            await pilot.click("#cmp-hunk-confirm")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen)
                and file_view.diff_result is not before_diff,
                desc="re-diff after unified R->L hunk 2 copy",
            )
            updated_left_lines = left_file.read_text(encoding="utf-8").splitlines()
            assert updated_left_lines[0] == "alpha-left"  # Hunk 1 MUST stay untouched!
            assert updated_left_lines[21] == "omega-right"  # Hunk 2 copied R->L!
            assert right_file.read_text(encoding="utf-8") == orig_right
            assert screen.modified is True
            assert len(file_view.diff_result.hunks) == 1

    asyncio.run(_run())


def test_cmpu_010_stale_edit_and_symlink_swap_refused_without_overwrite(
    tmp_path: Path,
) -> None:
    """R-CMPU-010/3: External stale edit or symlink swap before confirm is refused cleanly without overwriting."""
    from folio.compare_screen import CompareScreen, HunkCopyConfirmModal

    work = tmp_path / "work"
    work.mkdir()
    left_file, right_file = _make_two_hunk_files(work)

    # 1) External stale edit before confirm
    async def _run_stale() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_file, right_file)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None,
                desc="file diff load for stale-edit test",
            )
            await pilot.press(">")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, HunkCopyConfirmModal),
                desc="HunkCopyConfirmModal open before external edit",
            )

            # Mutate destination externally before confirming
            stale_content = "EXTERNAL_CONCURRENT_EDIT_MUST_SURVIVE\n"
            right_file.write_text(stale_content, encoding="utf-8")
            future_t = time.time() + 10.0
            os.utime(right_file, (future_t, future_t))

            await pilot.click("#cmp-hunk-confirm")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="HunkCopyConfirmModal dismiss on stale-edit refusal",
            )
            await pilot.pause(0.1)
            assert right_file.read_text(encoding="utf-8") == stale_content
            assert screen.modified is False
            notices = _collect_compare_notices(app, screen).casefold()
            assert any(
                tok in notices
                for tok in ("stale", "modif", "chang", "refus", "error", "fail")
            ), f"Expected stale-edit refusal notice, got: {notices!r}"

    asyncio.run(_run_stale())

    # 2) Symlink swap on destination before confirm
    if _can_symlink(tmp_path):
        work2 = tmp_path / "work2"
        work2.mkdir()
        left2, right2 = _make_two_hunk_files(work2)
        outside_secret = tmp_path / "outside_hunk_secret.txt"
        outside_secret.write_text("HUNK_OUTSIDE_SECRET\n", encoding="utf-8")

        async def _run_symlink() -> None:
            app = _make_app(tmp_path, work2)
            async with app.run_test(size=(150, 44)) as pilot:
                screen = await _open_compare_via_picker(pilot, app, left2, right2)
                file_view = screen.query_one("#cmp-file-view")
                await _wait_until(
                    pilot,
                    lambda: file_view.diff_result is not None,
                    desc="file diff load for symlink-swap test",
                )
                await pilot.press(">")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, HunkCopyConfirmModal),
                    desc="HunkCopyConfirmModal open before symlink swap",
                )
                right2.unlink()
                os.symlink(outside_secret, right2)

                await pilot.click("#cmp-hunk-confirm")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareScreen),
                    desc="HunkCopyConfirmModal dismiss on symlink refusal",
                )
                await pilot.pause(0.1)
                assert outside_secret.read_text(encoding="utf-8") == "HUNK_OUTSIDE_SECRET\n"
                assert right2.is_symlink()
                assert screen.modified is False

        asyncio.run(_run_symlink())


def test_cmpu_010_hex_mode_refuses_hunk_copy(tmp_path: Path) -> None:
    """R-CMPU-010/4: Binary auto-routed Hex Diff and manual h Hex Diff refuse > and < cleanly."""
    from folio.compare_screen import CompareScreen

    work = tmp_path / "work"
    work.mkdir()
    left_bin = work / "left.bin"
    right_bin = work / "right.bin"
    orig_l = b"\x00\x01\x02\x03LEFT_BIN_PAYLOAD\x00\xff"
    orig_r = b"\x00\x01\x02\x03RGHT_BIN_PAYLOAD\x00\xfe"
    left_bin.write_bytes(orig_l)
    right_bin.write_bytes(orig_r)

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_bin, right_bin)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.view_mode == "hex" and file_view.hex_result is not None,
                desc="binary pair to auto-route into hex mode",
            )
            assert file_view.current_hunk_id() is None

            await pilot.press(">")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            await pilot.press("<")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            assert left_bin.read_bytes() == orig_l
            assert right_bin.read_bytes() == orig_r
            assert screen.modified is False

    asyncio.run(_run())

    # F-11: Manual 'h' Hex Diff on a text file WITH active hunks must also refuse > and < with notice
    left_txt = work / "text_l.txt"
    right_txt = work / "text_r.txt"
    left_txt.write_text("line_left_one\ncommon\n", encoding="utf-8")
    right_txt.write_text("line_right_one\ncommon\n", encoding="utf-8")

    async def _run_manual_hex() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_txt, right_txt)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.view_mode == "split"
                and file_view.diff_result is not None
                and len(file_view.diff_result.hunks) >= 1,
                desc="text file diff with active hunks loaded",
            )
            await pilot.press("h")
            await _wait_until(
                pilot,
                lambda: file_view.view_mode == "hex" and file_view.hex_result is not None,
                desc="manual h toggle switched text file into hex mode",
            )
            assert file_view.current_hunk_id() is None
            await pilot.press(">")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)
            notices = _collect_compare_notices(app, screen)
            assert "text diff" in notices.lower() or "hunk" in notices.lower()
            await pilot.press("<")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)
            assert left_txt.read_text(encoding="utf-8") == "line_left_one\ncommon\n"
            assert right_txt.read_text(encoding="utf-8") == "line_right_one\ncommon\n"
            assert screen.modified is False

    asyncio.run(_run_manual_hex())


def test_cmpu_010_zero_hunk_identical_file_refuses_hunk_copy(tmp_path: Path) -> None:
    """R-CMPU-010/5: Identical text files (zero hunks) refuse > and < without opening modal or crashing."""
    from folio.compare_screen import CompareScreen

    work = tmp_path / "work"
    work.mkdir()
    left_file = work / "same_l.txt"
    right_file = work / "same_r.txt"
    content = "line 1\nline 2\nline 3\n"
    left_file.write_text(content, encoding="utf-8")
    right_file.write_text(content, encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_file, right_file)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None,
                desc="identical text file diff to load",
            )
            assert file_view.current_hunk_id() is None

            await pilot.press(">")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            await pilot.press("<")
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            assert left_file.read_text(encoding="utf-8") == content
            assert right_file.read_text(encoding="utf-8") == content
            assert screen.modified is False

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# R-CMPU-011: Export Report modal entrypoints across folder and file diff views
# ---------------------------------------------------------------------------


def test_cmpu_011_E_in_folder_compare_opens_export_modal_bound_to_folder(
    tmp_path: Path,
) -> None:
    """R-CMPU-011/1: Pressing E in loaded Folder Compare opens CompareExportModal bound to folder_result (T-514)."""
    from folio.compare_screen import CompareExportModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "a.txt").write_text("left-a\n", encoding="utf-8")
    (right / "a.txt").write_text("right-a-different\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal to open via E in folder compare",
            )
            modal = app.screen
            assert modal.focused is not None and modal.focused.id == "cmp-export-run"
            folder_res, file_res = _modal_bound_sources(modal)
            assert folder_res is not None
            assert file_res is None

    asyncio.run(_run())


def test_cmpu_011_ctrl_e_in_file_diff_and_hex_diff_opens_export_modal_bound_to_file(
    tmp_path: Path,
) -> None:
    """R-CMPU-011/2: Ctrl+E in loaded File Diff and auto-routed Hex Diff binds strictly to file_result (F-5)."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    work.mkdir()
    left_txt, right_txt = _make_two_hunk_files(work)
    left_bin = work / "fw_a.bin"
    right_bin = work / "fw_b.bin"
    left_bin.write_bytes(b"\x00\x11\x22\x33BIN_LEFT\x00\xaa")
    right_bin.write_bytes(b"\x00\x11\x22\x33BIN_RGHT\x00\xbb")

    # 1) Text File Diff
    async def _run_text() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_txt, right_txt)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None,
                desc="text diff load before Ctrl+E",
            )
            await pilot.press("ctrl+e")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal to open via Ctrl+E in text File Diff",
            )
            modal = app.screen
            folder_res, file_res = _modal_bound_sources(modal)
            assert file_res is not None
            assert folder_res is None

    asyncio.run(_run_text())

    # 2) Auto-routed Binary Hex Diff (F-5: _file_result preserved and exportable)
    async def _run_hex() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_bin, right_bin)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.view_mode == "hex" and file_view.hex_result is not None,
                desc="binary pair to auto-route to hex diff",
            )
            assert getattr(screen, "_file_result", None) is not None
            assert screen._file_result.status == "binary"

            await pilot.press("ctrl+e")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal to open via Ctrl+E in Hex Diff",
            )
            modal = app.screen
            folder_res, file_res = _modal_bound_sources(modal)
            assert file_res is not None
            assert folder_res is None

            # Verify export actually completes in Hex Diff (single-source invariant holds)
            out_file = tmp_path / "hex_export.html"
            modal.query_one("#cmp-export-path", Input).value = str(out_file)
            await pilot.click("#cmp-export-run")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen) and out_file.is_file(),
                desc="Hex Diff report export to succeed",
            )
            assert out_file.stat().st_size > 0

    asyncio.run(_run_hex())


def test_cmpu_011_header_export_chip_left_click_opens_and_right_click_ignored(
    tmp_path: Path,
) -> None:
    """R-CMPU-011/3: Left-click on header [E Export] chip opens CompareExportModal; right-click is ignored."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "app.py").write_text("x = 1\n", encoding="utf-8")
    (right / "app.py").write_text("x = 222\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            table, _ = await _wait_folder_ready(pilot, screen, min_rows=1)
            header = screen.query_one("#cmp-header")
            offset = _export_chip_offset(header)

            # Right-click (button=3) must be ignored
            await pilot.click(header, offset=offset, button=3)
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            # Left-click (button=1) opens CompareExportModal bound to folder_result
            await pilot.click(header, offset=offset, button=1)
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal via left-click on folder header [E Export] chip",
            )
            folder_res, file_res = _modal_bound_sources(app.screen)
            assert folder_res is not None and file_res is None

            await pilot.press("escape")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="return to CompareScreen after Escape",
            )

            # Drill into app.py -> File Diff view and test header chip click there too
            await _select_folder_row(pilot, table, "app.py")
            await pilot.press("enter")
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None,
                desc="drill into file diff for app.py",
            )
            file_offset = _export_chip_offset(header)

            await pilot.click(header, offset=file_offset, button=3)
            await pilot.pause(0.08)
            assert isinstance(app.screen, CompareScreen)

            await pilot.click(header, offset=file_offset, button=1)
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal via left-click on file diff header [E Export] chip",
            )
            folder_res2, file_res2 = _modal_bound_sources(app.screen)
            assert file_res2 is not None and folder_res2 is None

    asyncio.run(_run())


def test_cmpu_011_filter_input_focus_blocks_E_and_ctrl_e(tmp_path: Path) -> None:
    """R-CMPU-011/4: Focusing #cmp-filter-input blocks E and Ctrl+E from opening CompareExportModal (F-2)."""
    from folio.compare_screen import CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "Engine.py").write_text("v1\n", encoding="utf-8")
    (right / "Engine.py").write_text("v222\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("/")
            filter_input = screen.query_one("#cmp-filter-input", Input)
            await _wait_until(
                pilot,
                lambda: screen.focused is filter_input,
                desc="#cmp-filter-input to gain focus on /",
            )
            await pilot.press("E")
            await pilot.press("ctrl+e")
            await pilot.pause(0.08)

            assert isinstance(app.screen, CompareScreen)
            assert "E" in filter_input.value

    asyncio.run(_run())


def test_cmpu_011_active_cancelled_and_errored_scan_blocks_export_modal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-011/5: Active scan, cancelled=True, and error!=None block CompareExportModal with notice (F-5)."""
    import folio.compare_folder as compare_folder_mod
    import folio.compare_screen as compare_screen_mod
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "item.txt").write_text("left\n", encoding="utf-8")
    (right / "item.txt").write_text("right_longer\n", encoding="utf-8")

    real_compare_folders = compare_folder_mod.compare_folders
    scan_started = threading.Event()
    scan_release = threading.Event()
    inject_error = {"active": False}

    def _controlled_compare(*args: Any, **kwargs: Any) -> Any:
        cancel_ev = kwargs.get("cancel_event")
        if cancel_ev is None:
            for arg in args:
                if isinstance(arg, threading.Event):
                    cancel_ev = arg
                    break
        if not scan_release.is_set():
            scan_started.set()
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if scan_release.is_set():
                    break
                if cancel_ev is not None and cancel_ev.is_set():
                    break
                time.sleep(0.01)
        res = real_compare_folders(*args, **kwargs)
        if inject_error["active"]:
            return dataclasses.replace(res, error="Simulated folder scan I/O failure")
        return res

    monkeypatch.setattr(compare_folder_mod, "compare_folders", _controlled_compare)
    monkeypatch.setattr(
        compare_screen_mod, "compare_folders", _controlled_compare, raising=False
    )

    try:

        async def _run() -> None:
            app = _make_app(tmp_path, work)
            async with app.run_test(size=(150, 44)) as pilot:
                screen = await _open_compare_via_picker(pilot, app, left, right)
                await _wait_until(
                    pilot,
                    lambda: scan_started.is_set(),
                    desc="gated folder scan to start",
                )

                # (a) Active scan still running -> E must NOT open CompareExportModal
                await pilot.press("E")
                await pilot.pause(0.08)
                assert isinstance(app.screen, CompareScreen)
                busy_notices = _collect_compare_notices(app, screen)
                assert busy_notices.strip()

                # (b) Mid-scan Escape cancels worker -> _folder_result.cancelled == True -> E blocked
                await pilot.press("escape")
                await _wait_until(
                    pilot,
                    lambda: getattr(screen, "_folder_result", None) is not None
                    and getattr(screen._folder_result, "cancelled", False) is True,
                    desc="cancelled folder scan result after Esc",
                )
                assert isinstance(app.screen, CompareScreen)
                await pilot.press("E")
                await pilot.pause(0.08)
                assert isinstance(app.screen, CompareScreen)

                # (c) Errored folder scan -> _folder_result.error is not None -> E blocked
                scan_release.set()
                inject_error["active"] = True
                prev_res = screen._folder_result
                await pilot.press("r")
                await _wait_until(
                    pilot,
                    lambda: getattr(screen, "_folder_result", None) is not prev_res
                    and getattr(screen._folder_result, "error", None) is not None,
                    desc="errored folder scan result after refresh",
                )
                await pilot.press("E")
                await pilot.pause(0.08)
                assert isinstance(app.screen, CompareScreen)

                # (d) Clean refresh recovers -> E opens CompareExportModal
                inject_error["active"] = False
                err_res = screen._folder_result
                await pilot.press("r")
                await _wait_until(
                    pilot,
                    lambda: getattr(screen, "_folder_result", None) is not err_res
                    and getattr(screen._folder_result, "error", None) is None
                    and getattr(screen._folder_result, "cancelled", False) is False,
                    desc="clean folder scan after recovery refresh",
                )

                # (e) In-flight re-scan while a prior clean _folder_result exists -> E must STILL block
                scan_started.clear()
                scan_release.clear()
                await pilot.press("r")
                await _wait_until(
                    pilot,
                    lambda: scan_started.is_set() and getattr(screen, "_folder_busy", False),
                    desc="in-flight re-scan with prior _folder_result populated",
                )
                await pilot.press("E")
                await pilot.pause(0.08)
                assert isinstance(app.screen, CompareScreen), (
                    "E must not export stale _folder_result while a re-scan is running"
                )
                scan_release.set()
                await _wait_until(
                    pilot,
                    lambda: not getattr(screen, "_folder_busy", False),
                    desc="re-scan to complete",
                )

                await pilot.press("E")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareExportModal),
                    desc="CompareExportModal to open once scan is clean",
                )

        asyncio.run(_run())
    finally:
        scan_release.set()


# ---------------------------------------------------------------------------
# R-CMPU-012: Export Report modal format, scope, inline-diff, and clipboard copy
# ---------------------------------------------------------------------------


def test_cmpu_012_modal_hotkeys_format_scope_inline_and_input_guard(
    tmp_path: Path,
) -> None:
    """R-CMPU-012/1: 1/2/3/4 switch format & path ext; s/i toggle options; Input focus swallows 1siy (F-2)."""
    from folio.compare_screen import CompareExportModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "mod.py").write_text("a = 1\n", encoding="utf-8")
    (right / "mod.py").write_text("a = 222\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal to open",
            )
            modal = app.screen
            assert modal.focused is not None and modal.focused.id == "cmp-export-run"

            path_input = modal.query_one("#cmp-export-path", Input)
            scope_widget = modal.query_one("#cmp-export-scope")
            inline_widget = modal.query_one("#cmp-export-inline")

            assert path_input.value.strip() != ""

            # Format hotkeys 2 -> 3 -> 4 -> 1 track extensions automatically
            for key, expected_ext in (
                ("2", ".md"),
                ("3", ".csv"),
                ("4", ".diff"),
                ("1", ".html"),
            ):
                await pilot.press(key)
                await pilot.pause(0.03)
                assert path_input.value.lower().endswith(expected_ext), (
                    f"After pressing {key!r}, expected path ending with {expected_ext!r}, "
                    f"got {path_input.value!r}"
                )

            # Parent directory containing dots must be preserved when switching format
            path_input.value = "/tmp/rel.v2/audit.html"
            await pilot.press("4")
            await pilot.pause(0.03)
            assert path_input.value == "/tmp/rel.v2/audit.diff"

            # s toggles scope (diff_only <-> all)
            scope_initial = _widget_text(scope_widget)
            await pilot.press("s")
            await pilot.pause(0.03)
            scope_toggled = _widget_text(scope_widget)
            assert scope_toggled != scope_initial
            await pilot.press("s")
            await pilot.pause(0.03)
            assert _widget_text(scope_widget) == scope_initial

            # i toggles inline diff embedding
            inline_initial = _widget_text(inline_widget)
            await pilot.press("i")
            await pilot.pause(0.03)
            inline_toggled = _widget_text(inline_widget)
            assert inline_toggled != inline_initial
            await pilot.press("i")
            await pilot.pause(0.03)
            assert _widget_text(inline_widget) == inline_initial

            # F-2: When #cmp-export-path has focus, 1/s/i/y MUST type text and NOT trigger hotkeys
            path_input.value = "base_"
            path_input.focus()
            await pilot.pause(0.03)
            path_input.cursor_position = len(path_input.value)
            await pilot.press("1", "s", "i", "y")
            await pilot.pause(0.05)
            assert isinstance(app.screen, CompareExportModal)
            assert "1siy" in path_input.value
            assert _widget_text(scope_widget) == scope_initial
            assert _widget_text(inline_widget) == inline_initial

    asyncio.run(_run())


def test_cmpu_012_export_all_four_formats_and_scope_inline_wiring(
    tmp_path: Path,
) -> None:
    """R-CMPU-012/2: Exports HTML, Markdown, CSV, Unified .diff atomically and verifies s/i wiring."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    out_dir = tmp_path / "exports"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    (left / "same.txt").write_text("IDENTICAL_FILE_LINE\n", encoding="utf-8")
    (right / "same.txt").write_text("IDENTICAL_FILE_LINE\n", encoding="utf-8")
    (left / "changed.txt").write_text("LEFT_MARKER_TOKEN\ncommon\n", encoding="utf-8")
    (right / "changed.txt").write_text(
        "RIGHT_MARKER_TOKEN_LONGER\ncommon\n", encoding="utf-8"
    )
    (left / "only_left.txt").write_text("ONLY_LEFT_BODY\n", encoding="utf-8")

    async def _export_one(
        pilot: Any,
        app: FolioApp,
        *,
        fmt_key: str,
        dest: Path,
        toggle_scope: bool = False,
        toggle_inline: bool = False,
    ) -> str:
        await pilot.press("E")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareExportModal),
            desc=f"CompareExportModal open for {dest.name}",
        )
        modal = app.screen
        await pilot.press(fmt_key)
        if toggle_scope:
            await pilot.press("s")
        if toggle_inline:
            await pilot.press("i")
        modal.query_one("#cmp-export-path", Input).value = str(dest)
        await pilot.pause(0.03)
        # Enter submits via AUTO_FOCUS button #cmp-export-run
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen) and dest.is_file(),
            desc=f"export completion for {dest.name}",
        )
        return dest.read_text(encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=3)

            # 1. HTML (default inline vs toggled inline)
            html_default = await _export_one(
                pilot, app, fmt_key="1", dest=out_dir / "report_default.html"
            )
            html_toggled = await _export_one(
                pilot,
                app,
                fmt_key="1",
                dest=out_dir / "report_toggled.html",
                toggle_inline=True,
            )
            assert "<html" in html_default.casefold() or "<!doctype html" in html_default.casefold()
            assert "changed.txt" in html_default
            html_default_visible = re.sub(r"<[^>]+>", "", html_default)
            html_toggled_visible = re.sub(r"<[^>]+>", "", html_toggled)
            has_inline_default = (
                "LEFT_MARKER_TOKEN" in html_default_visible
                and "RIGHT_MARKER_TOKEN_LONGER" in html_default_visible
            )
            has_inline_toggled = (
                "LEFT_MARKER_TOKEN" in html_toggled_visible
                and "RIGHT_MARKER_TOKEN_LONGER" in html_toggled_visible
            )
            assert has_inline_default != has_inline_toggled, (
                "Toggling i must switch inline diff embedding on/off in exported report"
            )

            # 2. Markdown (diff_only excludes same.txt; toggling s includes same.txt)
            md_diff_only = await _export_one(
                pilot, app, fmt_key="2", dest=out_dir / "report_diff.md"
            )
            md_all = await _export_one(
                pilot,
                app,
                fmt_key="2",
                dest=out_dir / "report_all.md",
                toggle_scope=True,
            )
            assert "#" in md_diff_only and "changed.txt" in md_diff_only
            assert "same.txt" not in md_diff_only
            assert "same.txt" in md_all

            # 3. CSV
            csv_text = await _export_one(
                pilot, app, fmt_key="3", dest=out_dir / "report.csv"
            )
            parsed_rows = list(csv.reader(csv_text.splitlines()))
            assert len(parsed_rows) >= 2
            flat_csv = "\n".join(",".join(r) for r in parsed_rows)
            assert "changed.txt" in flat_csv

            # 4. Unified .diff
            diff_text = await _export_one(
                pilot, app, fmt_key="4", dest=out_dir / "report.diff"
            )
            assert "---" in diff_text and "+++" in diff_text and "@@" in diff_text
            assert "LEFT_MARKER_TOKEN" in diff_text
            assert "RIGHT_MARKER_TOKEN_LONGER" in diff_text

    asyncio.run(_run())


def test_cmpu_012_single_file_mode_disables_csv_with_notice(tmp_path: Path) -> None:
    """R-CMPU-012/3: In single-file CompareExportModal, pressing 3 (CSV) refuses cleanly with inline notice."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    work.mkdir()
    left_file, right_file = _make_two_hunk_files(work)

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left_file, right_file)
            file_view = screen.query_one("#cmp-file-view")
            await _wait_until(
                pilot,
                lambda: file_view.diff_result is not None,
                desc="single-file diff to load",
            )
            await pilot.press("ctrl+e")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open in single-file mode",
            )
            modal = app.screen
            path_input = modal.query_one("#cmp-export-path", Input)
            path_before = path_input.value

            # Press 3 (CSV) -> must refuse without switching to .csv or crashing
            await pilot.press("3")
            await pilot.pause(0.05)
            assert isinstance(app.screen, CompareExportModal)
            assert not path_input.value.lower().endswith(".csv")
            assert path_input.value == path_before

            notice_blob = "\n".join(
                [
                    _widget_text(modal.query_one("#cmp-export-error")),
                    _widget_text(modal.query_one("#cmp-export-fmt")),
                    *(str(getattr(n, "message", n)) for n in getattr(app, "_notifications", ())),
                ]
            ).casefold()
            assert "csv" in notice_blob or "folder" in notice_blob

            # Switching to Unified .diff (4) still exports cleanly
            out_diff = tmp_path / "single.diff"
            await pilot.press("4")
            await pilot.pause(0.03)
            assert path_input.value.lower().endswith(".diff")
            path_input.value = str(out_diff)
            await pilot.press("enter")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen) and out_diff.is_file(),
                desc="single-file unified diff export",
            )
            assert "@@" in out_diff.read_text(encoding="utf-8")

    asyncio.run(_run())


def test_cmpu_012_y_exports_and_copies_path_to_clipboard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-012/4: Pressing y exports report and calls mocked copy_text_to_clipboard with output path."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    copied: list[str] = []

    def _record_copy(text: str, **_kwargs: Any) -> ActionResult:
        copied.append(text)
        return ActionResult(True, "Copied (test)", backend="mock")

    _patch_clipboard(monkeypatch, _record_copy)

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "a.txt").write_text("one\n", encoding="utf-8")
    (right / "a.txt").write_text("two_longer\n", encoding="utf-8")
    out_path = tmp_path / "copied_report.md"

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open before y export",
            )
            modal = app.screen
            dismissed: list[Any] = []
            orig_dismiss = modal.dismiss

            def _spy_dismiss(result: Any = None) -> Any:
                dismissed.append(result)
                return orig_dismiss(result)

            monkeypatch.setattr(modal, "dismiss", _spy_dismiss)

            await pilot.press("2")
            modal.query_one("#cmp-export-path", Input).value = str(out_path)
            await pilot.pause(0.03)

            # F-13: Esc while _exporting is True must NOT dismiss CompareExportModal prematurely
            import folio.compare_export as compare_export_mod
            import folio.compare_screen as compare_screen_mod

            exp_started = threading.Event()
            exp_release = threading.Event()
            orig_export = compare_export_mod.export_compare_report

            def _gated_export(*args: Any, **kwargs: Any) -> Any:
                exp_started.set()
                exp_release.wait(timeout=5.0)
                return orig_export(*args, **kwargs)

            monkeypatch.setattr(compare_screen_mod, "export_compare_report", _gated_export)
            try:
                await pilot.press("y")
                await _wait_until(
                    pilot,
                    lambda: exp_started.is_set() and getattr(modal, "_exporting", False),
                    desc="in-flight export started for F-13",
                )
                await pilot.press("escape")
                await pilot.pause(0.08)
                assert isinstance(app.screen, CompareExportModal), (
                    "F-13: Esc dismissed CompareExportModal while export worker was active"
                )
            finally:
                exp_release.set()

            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen) and out_path.is_file(),
                desc="y export and modal dismissal",
            )
            assert len(dismissed) == 1
            assert dismissed[0] is not None and dismissed[0].ok is True
            assert len(copied) == 1
            assert Path(copied[0]).resolve() == out_path.resolve()

    asyncio.run(_run())


def test_cmpu_012_y_handles_headless_clipboard_action_error_nonfatally(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-012/5: On headless clipboard ActionError, y still dismisses with result.ok==True and warns (F-6)."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    calls: list[str] = []

    def _failing_copy(text: str, **_kwargs: Any) -> ActionResult:
        calls.append(text)
        raise ActionError("No clipboard utility available in headless session")

    _patch_clipboard(monkeypatch, _failing_copy)

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "x.txt").write_text("alpha\n", encoding="utf-8")
    (right / "x.txt").write_text("beta_longer\n", encoding="utf-8")
    out_path = tmp_path / "headless_report.html"

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for headless clipboard test",
            )
            modal = app.screen
            dismissed: list[Any] = []
            orig_dismiss = modal.dismiss

            def _spy_dismiss(result: Any = None) -> Any:
                dismissed.append(result)
                return orig_dismiss(result)

            monkeypatch.setattr(modal, "dismiss", _spy_dismiss)

            modal.query_one("#cmp-export-path", Input).value = str(out_path)
            await pilot.pause(0.03)
            await pilot.press("y")

            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen) and out_path.is_file(),
                desc="headless y export to dismiss cleanly despite ActionError",
            )
            assert len(calls) == 1
            assert len(dismissed) == 1
            assert dismissed[0] is not None and dismissed[0].ok is True
            assert out_path.stat().st_size > 0

            clip_warn = str(getattr(modal, "clipboard_warning", "") or "")
            notices = _collect_compare_notices(app, screen).casefold()
            assert clip_warn.strip() or "clipboard" in notices or "warn" in notices, (
                "Expected non-fatal clipboard warning on headless ActionError"
            )

    asyncio.run(_run())


def test_cmpu_012_update_export_path_extension_edge_cases() -> None:
    """R-CMPU-012/6: Direct unit verification of update_export_path_extension edge cases (T-508, F-6)."""
    from folio.compare_screen import update_export_path_extension

    left_root = "/tmp/release_v1"
    right_root = "/tmp/release_v2"

    # T-508: parent directory containing dots
    assert (
        update_export_path_extension(
            "/tmp/rel.v2/audit.html", "unified_diff", left_root, right_root
        )
        == "/tmp/rel.v2/audit.diff"
    )

    # Windows backslash separators with parent directory dots
    assert (
        update_export_path_extension(
            r"C:\dir.v1\audit.html", "markdown", left_root, right_root
        )
        == r"C:\dir.v1\audit.md"
    )

    # Case-insensitive known extensions (.HTML, .TXT)
    assert (
        update_export_path_extension(
            "/tmp/AUDIT.HTML", "csv", left_root, right_root
        )
        == "/tmp/AUDIT.csv"
    )
    assert (
        update_export_path_extension(
            "/tmp/notes.TXT", "html", left_root, right_root
        )
        == "/tmp/notes.html"
    )

    # Dotfile with no stem (.html) must NOT collapse to empty stem ".md"
    assert (
        update_export_path_extension(
            "/tmp/.html", "markdown", left_root, right_root
        )
        == "/tmp/.html.md"
    )

    # Unknown extension appends new_ext without clobbering stem
    assert (
        update_export_path_extension(
            "/tmp/audit.v2", "markdown", left_root, right_root
        )
        == "/tmp/audit.v2.md"
    )

    # Trailing slash / backslash appends a real suggested filename (never "/tmp/out/.diff")
    trailing_posix = update_export_path_extension(
        "/tmp/out/", "unified_diff", left_root, right_root
    )
    assert trailing_posix.startswith("/tmp/out/")
    assert trailing_posix.endswith(".diff")
    assert trailing_posix != "/tmp/out/.diff"

    trailing_win = update_export_path_extension(
        "C:\\out\\", "csv", left_root, right_root
    )
    assert trailing_win.startswith("C:\\out\\")
    assert trailing_win.endswith(".csv")
    assert not trailing_win.endswith("\\.csv")

    # Dot / dotdot directory basename appends suggested filename
    dot_dir = update_export_path_extension(
        "/tmp/out/.", "html", left_root, right_root
    )
    assert dot_dir.endswith(".html")
    assert not dot_dir.endswith("/..html")
    assert not dot_dir.endswith("/.html")

    # Empty / whitespace input uses default_dir + suggested filename
    empty_res = update_export_path_extension(
        "   ", "markdown", left_root, right_root, default_dir="/tmp/reports"
    )
    assert empty_res.startswith("/tmp/reports")
    assert empty_res.endswith(".md")


# ---------------------------------------------------------------------------
# R-CMPU-013: Hostile export destination refusal inside Export Report modal
# ---------------------------------------------------------------------------


def test_cmpu_013_refuses_regular_and_dangling_symlink_destinations(
    tmp_path: Path,
) -> None:
    """R-CMPU-013/1: Regular & dangling symlink destinations keep modal open, show error, leave target untouched (T-515)."""
    _require_symlink(tmp_path)

    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    out_dir = tmp_path / "exports"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    (left / "a.txt").write_text("left\n", encoding="utf-8")
    (right / "a.txt").write_text("right_longer\n", encoding="utf-8")

    secret = tmp_path / "secret_target.txt"
    secret.write_text("SECRET_DO_NOT_OVERWRITE\n", encoding="utf-8")
    reg_link = out_dir / "report_link.html"
    _symlink(secret, reg_link)

    dangling_target = tmp_path / "nonexistent_target.txt"
    dangling_link = out_dir / "dangling_link.html"
    _symlink(dangling_target, dangling_link)

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            # 1) Regular symlink destination
            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for regular symlink test",
            )
            modal = app.screen
            modal.query_one("#cmp-export-path", Input).value = str(reg_link)
            await pilot.click("#cmp-export-run")
            err_widget = modal.query_one("#cmp-export-error")
            await _wait_until(
                pilot,
                lambda: _widget_text(err_widget).strip() != ""
                and not getattr(modal, "_exporting", False),
                desc="#cmp-export-error populated on regular symlink refusal",
            )
            assert isinstance(app.screen, CompareExportModal)
            err_text = _widget_text(err_widget)
            assert "\x1b" not in err_text
            assert secret.read_text(encoding="utf-8") == "SECRET_DO_NOT_OVERWRITE\n"
            assert reg_link.is_symlink()

            # Close and reopen cleanly for dangling symlink check
            await pilot.press("escape")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen),
                desc="CompareExportModal closed before dangling symlink test",
            )

            # 2) Dangling symlink destination
            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for dangling symlink test",
            )
            modal2 = app.screen
            modal2.query_one("#cmp-export-path", Input).value = str(dangling_link)
            await pilot.click("#cmp-export-run")
            err_widget2 = modal2.query_one("#cmp-export-error")
            await _wait_until(
                pilot,
                lambda: _widget_text(err_widget2).strip() != ""
                and not getattr(modal2, "_exporting", False),
                desc="#cmp-export-error populated on dangling symlink refusal",
            )
            assert isinstance(app.screen, CompareExportModal)
            assert "\x1b" not in _widget_text(err_widget2)
            assert not dangling_target.exists()
            assert dangling_link.is_symlink()

    asyncio.run(_run())


def test_cmpu_013_refuses_existing_directory_destination(tmp_path: Path) -> None:
    """R-CMPU-013/2: Submitting an existing directory keeps CompareExportModal open with inline error."""
    from folio.compare_screen import CompareExportModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    existing_dir = tmp_path / "existing_dir"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    existing_dir.mkdir(parents=True)
    sentinel = existing_dir / "keep.txt"
    sentinel.write_text("KEEP_ME\n", encoding="utf-8")
    (left / "a.txt").write_text("left\n", encoding="utf-8")
    (right / "a.txt").write_text("right_longer\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for directory refusal test",
            )
            modal = app.screen
            modal.query_one("#cmp-export-path", Input).value = str(existing_dir)
            await pilot.click("#cmp-export-run")
            err_widget = modal.query_one("#cmp-export-error")
            await _wait_until(
                pilot,
                lambda: _widget_text(err_widget).strip() != ""
                and not getattr(modal, "_exporting", False),
                desc="#cmp-export-error populated on directory refusal",
            )
            assert isinstance(app.screen, CompareExportModal)
            assert "\x1b" not in _widget_text(err_widget)
            assert existing_dir.is_dir()
            assert sentinel.read_text(encoding="utf-8") == "KEEP_ME\n"
            assert [p.name for p in existing_dir.iterdir()] == ["keep.txt"]

    asyncio.run(_run())


def test_cmpu_013_refuses_missing_parent_directory(tmp_path: Path) -> None:
    """R-CMPU-013/3: Submitting a path under a missing parent dir keeps modal open and creates no dir."""
    from folio.compare_screen import CompareExportModal

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "a.txt").write_text("left\n", encoding="utf-8")
    (right / "a.txt").write_text("right_longer\n", encoding="utf-8")

    missing_parent = tmp_path / "does_not_exist_parent"
    dest = missing_parent / "report.html"

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for missing-parent test",
            )
            modal = app.screen
            modal.query_one("#cmp-export-path", Input).value = str(dest)
            await pilot.click("#cmp-export-run")
            err_widget = modal.query_one("#cmp-export-error")
            await _wait_until(
                pilot,
                lambda: _widget_text(err_widget).strip() != ""
                and not getattr(modal, "_exporting", False),
                desc="#cmp-export-error populated on missing-parent refusal",
            )
            assert isinstance(app.screen, CompareExportModal)
            assert "\x1b" not in _widget_text(err_widget)
            assert not missing_parent.exists()

    asyncio.run(_run())


def test_cmpu_013_refuses_empty_path_and_allows_retry_after_refusal(
    tmp_path: Path,
) -> None:
    """R-CMPU-013/4: Empty/whitespace path keeps modal open with inline error, then valid retry succeeds."""
    from folio.compare_screen import CompareExportModal, CompareScreen

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "a.txt").write_text("left\n", encoding="utf-8")
    (right / "a.txt").write_text("right_longer\n", encoding="utf-8")
    valid_dest = tmp_path / "recovered_report.html"

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            await pilot.press("E")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareExportModal),
                desc="CompareExportModal open for empty-path test",
            )
            modal = app.screen
            path_input = modal.query_one("#cmp-export-path", Input)
            err_widget = modal.query_one("#cmp-export-error")

            path_input.value = "   "
            await pilot.click("#cmp-export-run")
            await _wait_until(
                pilot,
                lambda: _widget_text(err_widget).strip() != ""
                and not getattr(modal, "_exporting", False),
                desc="#cmp-export-error populated on empty path",
            )
            assert isinstance(app.screen, CompareExportModal)
            assert "\x1b" not in _widget_text(err_widget)

            # Retry with valid path verifies _exporting was properly reset
            path_input.value = str(valid_dest)
            await pilot.click("#cmp-export-run")
            await _wait_until(
                pilot,
                lambda: isinstance(app.screen, CompareScreen) and valid_dest.is_file(),
                desc="valid retry export after refusal",
            )
            assert valid_dest.stat().st_size > 0

    asyncio.run(_run())


def test_cmpu_013_refuses_windows_reserved_device_names(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-013/5: Windows reserved device names (CON.html, NUL.md) stay open with inline error."""
    import folio.compare_export as compare_export_mod
    from folio.compare_screen import CompareExportModal, CompareScreen

    # Proxy ONLY compare_export.os with name='nt' so Textual/pathlib remain native POSIX
    if hasattr(compare_export_mod, "os"):
        monkeypatch.setattr(compare_export_mod, "os", _NtOsProxy())

    work = tmp_path / "work"
    left = work / "left"
    right = work / "right"
    out_dir = tmp_path / "exports"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    (left / "a.txt").write_text("left\n", encoding="utf-8")
    (right / "a.txt").write_text("right_longer\n", encoding="utf-8")

    async def _run() -> None:
        app = _make_app(tmp_path, work)
        async with app.run_test(size=(150, 44)) as pilot:
            screen = await _open_compare_via_picker(pilot, app, left, right)
            await _wait_folder_ready(pilot, screen, min_rows=1)

            for reserved_name in ("CON.html", "NUL.md"):
                reserved_dest = out_dir / reserved_name
                await pilot.press("E")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareExportModal),
                    desc=f"CompareExportModal open for {reserved_name}",
                )
                modal = app.screen
                modal.query_one("#cmp-export-path", Input).value = str(reserved_dest)
                await pilot.click("#cmp-export-run")
                err_widget = modal.query_one("#cmp-export-error")
                await _wait_until(
                    pilot,
                    lambda: _widget_text(err_widget).strip() != ""
                    and not getattr(modal, "_exporting", False),
                    desc=f"#cmp-export-error populated for {reserved_name}",
                )
                assert isinstance(app.screen, CompareExportModal)
                assert "\x1b" not in _widget_text(err_widget)
                assert list(out_dir.iterdir()) == []

                await pilot.press("escape")
                await _wait_until(
                    pilot,
                    lambda: isinstance(app.screen, CompareScreen),
                    desc=f"CompareExportModal close after {reserved_name}",
                )

    asyncio.run(_run())
