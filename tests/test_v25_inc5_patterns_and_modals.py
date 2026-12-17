"""Tests for Folio v2.5 Increment FL-5: Middle Truncation, Recovery Cards, Modals & Chip Split."""
from __future__ import annotations

from pathlib import Path

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual.widgets import Button, Static

from folio.app import FolioApp
from folio.compare_folder import compare_folders
from folio.compare_screen import CompareExportModal
from folio.op_modals import TrashConfirmModal
from folio.widgets import DossierInspector, FolioTree, middle_clip_path


def _render_plain(widget) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def test_middle_clip_path_preserves_anchor_and_leaf_across_platforms() -> None:
    posix = "/home/javiergranados/Github/folio/src/folio/widgets.py"
    clipped = middle_clip_path(posix, 32)
    assert cell_len(clipped) <= 32
    assert clipped.startswith("/home/…/")
    assert clipped.endswith("/widgets.py")

    win = r"C:\Users\javier\Projects\ecu\calibration.a2l"
    win_clip = middle_clip_path(win, 30)
    assert cell_len(win_clip) <= 30
    assert win_clip.startswith("C:\\")
    assert "…" in win_clip
    assert win_clip.endswith("calibration.a2l")

    unc = r"\\fileserver\engineering\releases\v25\flash.s19"
    unc_clip = middle_clip_path(unc, 34)
    assert cell_len(unc_clip) <= 34
    assert "…" in unc_clip
    assert unc_clip.endswith("flash.s19")

    # Never overflows at any small width or single long leaf
    for sample in (posix, win, unc, "super_long_single_filename_without_slashes_2026.bin"):
        for w in (1, 2, 4, 8, 15, 24, 40):
            out = middle_clip_path(sample, w)
            assert cell_len(out) <= w, f"Overflow for {sample!r} at w={w}: {out!r}"

    # Short paths pass through untouched
    assert middle_clip_path("/tmp/a.txt", 40) == "/tmp/a.txt"
    assert middle_clip_path("", 10) == ""
    assert middle_clip_path(posix, 0) == ""


def _span_bg_hex(style: object) -> str:
    bg = getattr(style, "background", None)
    if bg is not None and hasattr(bg, "hex"):
        return str(bg.hex).lower()
    if bg is not None and hasattr(bg, "name"):
        return str(bg.name).lower()
    return str(style).lower()


@pytest.mark.asyncio
async def test_zero_hit_recovery_card_and_destructive_dossier_chip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "readme.txt").write_text("hello folio\n", encoding="utf-8")

    app = FolioApp(initial_path=str(ws), bookmarks_path=tmp_path / "bm.json", palette_name="corgi")
    async with app.run_test(size=(120, 34)) as pilot:
        for _ in range(25):
            await pilot.pause(0.05)
            if not app.scan_running:
                break

        # Verify DossierInspector styles [D] with destructive alert background while [e] uses accent
        insp = app.query_one("#inspector", DossierInspector)
        body = insp.query_one("#inspector-body", Static)
        rendered = body.render()
        plain_body = rendered.plain
        pal = app.pal
        d_bgs = [
            _span_bg_hex(sp.style)
            for sp in rendered.spans
            if plain_body[sp.start : sp.end] == "[D]"
        ]
        e_bgs = [
            _span_bg_hex(sp.style)
            for sp in rendered.spans
            if plain_body[sp.start : sp.end] == "[e]"
        ]
        assert d_bgs and pal["alert"].lower() in d_bgs[0]
        assert e_bgs and pal["accent"].lower() in e_bgs[0]

        # Apply non-matching filter -> structured 3-part recovery card
        app.filter_query = "zzz_missing_item"
        tree = app.query_one("#tree", FolioTree)
        tree.rebuild(preserve=False)
        await pilot.pause(0.05)
        plain = _render_plain(tree)
        assert "○ No matching files or folders" in plain
        assert "zzz_missing_item" in plain
        assert "Esc" in plain and "Clear filter" in plain


@pytest.mark.asyncio
async def test_trash_confirm_modal_uses_error_variant_cta(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    ws = tmp_path / "ws"
    ws.mkdir()
    victim = ws / "old_dump.bin"
    victim.write_bytes(b"\x00\x01\x02\x03")

    app = FolioApp(initial_path=str(ws), bookmarks_path=tmp_path / "bm.json", palette_name="workbench")
    async with app.run_test(size=(120, 34)) as pilot:
        for _ in range(20):
            await pilot.pause(0.05)
            if not app.scan_running:
                break

        modal = TrashConfirmModal([str(victim)])
        app.push_screen(modal)
        await pilot.pause(0.08)

        commit_btn = modal.query_one("#op-commit", Button)
        cancel_btn = modal.query_one("#op-cancel", Button)
        assert commit_btn.variant == "error"
        assert cancel_btn.variant != "error"

        await pilot.press("escape")
        await pilot.pause(0.05)


@pytest.mark.asyncio
async def test_compare_export_modal_unified_radios_and_calm_unchecked_box(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    left = tmp_path / "l"
    right = tmp_path / "r"
    left.mkdir()
    right.mkdir()
    (left / "a.txt").write_text("one\n", encoding="utf-8")
    (right / "a.txt").write_text("two\n", encoding="utf-8")
    res = compare_folders(str(left), str(right))

    app = FolioApp(initial_path=str(left), bookmarks_path=tmp_path / "bm.json", palette_name="corgi")
    async with app.run_test(size=(120, 34)) as pilot:
        for _ in range(20):
            await pilot.pause(0.05)
            if not app.scan_running:
                break

        modal = CompareExportModal(folder_result=res, default_dir=str(tmp_path))
        app.push_screen(modal)
        await pilot.pause(0.08)

        fmt_plain = _render_plain(modal.query_one("#cmp-export-fmt", Static))
        scope_plain = _render_plain(modal.query_one("#cmp-export-scope", Static))
        inline_widget = modal.query_one("#cmp-export-inline", Static)
        inline_checked = inline_widget.render()

        # Unified radio glyphs ● / ○ across Format and Scope (never [●])
        assert "●" in fmt_plain and "○" in fmt_plain
        assert "●" in scope_plain and "○" in scope_plain
        assert "[●]" not in scope_plain
        assert "[✓]" in inline_checked.plain

        # Unchecked inline checkbox uses calm neutral elevated fill, NOT alarming warn fill
        await pilot.press("i")
        await pilot.pause(0.05)
        inline_unchecked = inline_widget.render()
        assert "[ ]" in inline_unchecked.plain
        unchecked_bgs = " ".join(_span_bg_hex(sp.style) for sp in inline_unchecked.spans)
        assert app.pal["warn"].lower() not in unchecked_bgs
        assert app.pal["elevated"].lower() in unchecked_bgs
