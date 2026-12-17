"""Tests for Folio v2.5 Increment FL-4: Compare Diff Composition Bar, Size Deltas & Alt+Z Zoom."""
from __future__ import annotations

from pathlib import Path

import pytest
from rich.cells import cell_len
from rich.text import Text

from folio.app import FolioApp
from folio.compare_screen import CompareScreen
from folio.compare_widgets import (
    CompareFileDiffView,
    CompareFolderTable,
    CompareHeaderBar,
    build_diff_composition_line,
    compute_folder_columns,
    format_size_delta,
)
from folio.themes import PALETTES


def _mk_compare_pair(tmp_path: Path) -> tuple[Path, Path]:
    left = tmp_path / "left_dir"
    right = tmp_path / "right_dir"
    left.mkdir()
    right.mkdir()
    # Grown file (+11 B ▲)
    (left / "grown.txt").write_text("line one\n", encoding="utf-8")
    (right / "grown.txt").write_text("line one\nextra bytes\n", encoding="utf-8")
    # Shrunk file (-14 B ▼)
    (left / "shrunk.txt").write_text("alpha beta gamma delta\n", encoding="utf-8")
    (right / "shrunk.txt").write_text("alpha ok\n", encoding="utf-8")
    # Same file
    (left / "same.txt").write_text("identical content\n", encoding="utf-8")
    (right / "same.txt").write_text("identical content\n", encoding="utf-8")
    # Left-only & right-only
    (left / "only_left.txt").write_text("left payload\n", encoding="utf-8")
    (right / "only_right.txt").write_text("right payload\n", encoding="utf-8")
    return left, right


def _render_plain(widget) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def test_format_size_delta_signs_and_narrow_glyphs() -> None:
    assert format_size_delta(10, 21) == ("+11 B ▲", 1)
    assert format_size_delta(20, 16) == ("-4 B ▼", -1)
    assert format_size_delta(48, 48) == ("0 B", 0)
    assert format_size_delta(None, 12) == ("", 0)
    assert format_size_delta(12, None) == ("", 0)
    for lbl, _ in (format_size_delta(10, 21), format_size_delta(20, 16)):
        for ch in lbl:
            assert cell_len(ch) <= 1


def test_build_diff_composition_line_microbar_floor_and_zero_overflow() -> None:
    pal = PALETTES["corgi"].tokens
    # Rare 1-of-1000 error still gets >= 1 ◆ glyph (DATAVIZ Law 3 microbar floor)
    counts = {"diff": 120, "left_only": 80, "right_only": 99, "same": 700, "error": 1, "link": 0}
    for w in (40, 80, 120, 150):
        line = build_diff_composition_line(counts, w, pal)
        plain = line.plain
        assert cell_len(plain) <= w, f"Overflow at w={w}: {cell_len(plain)} > {w}"
        assert "\n" not in plain
        assert "▓" in plain
        assert "█" in plain
        assert "▒" in plain
        assert "◆" in plain
        assert "░" in plain

    empty = build_diff_composition_line({"all": 0}, 80, pal)
    assert cell_len(empty.plain) <= 80
    assert "empty" in empty.plain


@pytest.mark.asyncio
async def test_compare_screen_composition_bar_deltas_and_alt_z_zoom(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    left, right = _mk_compare_pair(tmp_path)
    app = FolioApp(initial_path=str(left), bookmarks_path=tmp_path / "bm.json", palette_name="corgi")
    async with app.run_test(size=(120, 34)) as pilot:
        # Wait for initial workbench scan
        for _ in range(25):
            await pilot.pause(0.05)
            if not app.scan_running:
                break

        screen = CompareScreen(str(left), str(right), initial_kind="folder", mode="content")
        app.push_screen(screen)
        for _ in range(40):
            await pilot.pause(0.05)
            table = screen.query_one("#cmp-folder-table", CompareFolderTable)
            if not screen._folder_busy and len(table.rows) >= 5:
                break
        await pilot.pause(0.08)

        # Verify column formula unchanged
        assert compute_folder_columns(120) == (52, 10, 39, 9, 0)

        header = screen.query_one("#cmp-header", CompareHeaderBar)
        header_plain = _render_plain(header)
        header_lines = header_plain.splitlines()
        assert len(header_lines) == 3, f"Expected 3-row header with Diff Composition Bar:\n{header_plain}"
        assert "COMP" in header_lines[2]
        assert "▓" in header_lines[2]
        for ln in header_lines:
            assert cell_len(ln) <= header.content_region.width

        # Verify clickable spans still reside on lines 0 and 1
        span_lines = {sp[0] for sp in header._action_spans}
        assert span_lines == {0, 1}

        # Verify diverging size-delta indicators appear in folder table with zero overflow
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        table_plain = _render_plain(table)
        assert "+12 B ▲" in table_plain or "▲" in table_plain, f"Missing growth delta in:\n{table_plain}"
        assert "-14 B ▼" in table_plain or "▼" in table_plain, f"Missing shrink delta in:\n{table_plain}"
        for ln in table_plain.splitlines():
            assert cell_len(ln) <= table.content_region.width

        # Test Alt+Z zoom in Folder Compare view & Esc unzoom without dismissing CompareScreen
        normal_table_h = table.size.height
        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert screen.diff_zoomed
        assert header.has_class("hidden")
        assert screen.query_one("#cmp-footer").has_class("hidden")
        assert table.size.height > normal_table_h
        assert "ZOOM" in _render_plain(table)

        await pilot.press("escape")
        await pilot.pause(0.08)
        assert not screen.diff_zoomed
        assert app.screen is screen
        assert not header.has_class("hidden")

        # Select grown.txt and drill into File Diff view
        for idx, row in enumerate(table.rows):
            if row.rel_path == "grown.txt":
                table.cursor = idx
                break
        await pilot.pause(0.05)
        await pilot.press("enter")
        for _ in range(30):
            await pilot.pause(0.05)
            if screen.active_view == "file" and not screen._file_busy:
                break
        await pilot.pause(0.08)

        file_view = screen.query_one("#cmp-file-view", CompareFileDiffView)
        assert screen.active_view == "file"
        # File header remains exact 2 rows
        assert len(_render_plain(header).splitlines()) == 2
        normal_file_h = file_view.size.height

        # Alt+Z maximizes CompareFileDiffView (+3 vertical rows) and renders ZOOM badge
        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert screen.diff_zoomed
        assert header.has_class("hidden")
        assert screen.query_one("#cmp-footer").has_class("hidden")
        assert file_view.size.height == normal_file_h + 3
        split_zoom_plain = _render_plain(file_view)
        assert "ZOOM" in split_zoom_plain
        for ln in split_zoom_plain.splitlines():
            assert cell_len(ln) <= file_view.content_region.width

        # Switch to Unified mode while zoomed — ZOOM stays cleanly inside width
        await pilot.press("u")
        await pilot.pause(0.08)
        uni_zoom_plain = _render_plain(file_view)
        assert "ZOOM" in uni_zoom_plain
        for ln in uni_zoom_plain.splitlines():
            assert cell_len(ln) <= file_view.content_region.width

        # 1st Esc unzooms WITHOUT leaving file diff view
        await pilot.press("escape")
        await pilot.pause(0.08)
        assert not screen.diff_zoomed
        assert screen.active_view == "file"
        assert not header.has_class("hidden")

        # 2nd Esc returns cleanly to folder table
        await pilot.press("escape")
        await pilot.pause(0.08)
        assert screen.active_view == "folder"
