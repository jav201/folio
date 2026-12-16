"""Unit and Pilot tests for multi-select ergonomics across Workbench, Explorer Folders/Files, and Root Finder."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from folio.app import FolioApp
from folio.models import Entry, MarkedQueue, norm_key
from folio.widgets import FolioTree, KeyLegendBar


def _build_multi_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "MULTI_WS"
    src_a = root / "alpha"
    src_b = root / "beta"
    src_c = root / "gamma"
    dest = tmp_path / "DEST_OUT"
    for d in (src_a, src_b, src_c, dest):
        d.mkdir(parents=True)
    for i in range(1, 6):
        (src_a / f"f{i:02d}.txt").write_text(f"alpha file {i}\n", encoding="utf-8")
    (src_b / "b01.txt").write_text("beta 1\n", encoding="utf-8")
    (src_c / "g01.txt").write_text("gamma 1\n", encoding="utf-8")
    return root, src_a, dest


def test_marked_queue_bulk_mark_unmark_and_toggle_all(tmp_path: Path):
    q = MarkedQueue()
    e1 = Entry(uid=norm_key(str(tmp_path / "a.txt")), name="a.txt", kind="file", path=str(tmp_path / "a.txt"), size=10)
    e2 = Entry(uid=norm_key(str(tmp_path / "b.txt")), name="b.txt", kind="file", path=str(tmp_path / "b.txt"), size=20)
    other = Entry(uid=norm_key(str(tmp_path / "other.txt")), name="other.txt", kind="file", path=str(tmp_path / "other.txt"), size=5)

    q.add(other, str(tmp_path))
    assert q.mark_many([e1, e2], str(tmp_path)) == 2
    assert q.mark_many([e1, e2], str(tmp_path)) == 0
    assert q.count == 3

    # toggle_all when all scope items are already marked -> unmarks ONLY scope items, preserving `other`
    marked_now, cnt = q.toggle_all([e1, e2], str(tmp_path))
    assert marked_now is False
    assert cnt == 2
    assert q.count == 1
    assert q.contains(other.path)

    # toggle_all again -> marks scope items back
    marked_now2, cnt2 = q.toggle_all([e1, e2], str(tmp_path))
    assert marked_now2 is True
    assert cnt2 == 2
    assert q.count == 3


@pytest.mark.asyncio
async def test_workbench_space_advance_shift_range_visual_ctrl_a_and_batch_zip(tmp_path: Path):
    _root, src_a, dest = _build_multi_fixture(tmp_path)
    bm = tmp_path / "bm_wb.json"

    app = FolioApp(initial_path=src_a, bookmarks_path=bm)
    async with app.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        tree = app.query_one("#tree", FolioTree)
        # Move to f01.txt (index 1 after root) and tap Space twice -> marks f01 & f02 and advances cursor to f03!
        await pilot.press("down")
        await pilot.press("space")
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 2
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f01.txt", "f02.txt"}
        assert tree.current_entry() is not None and tree.current_entry().name == "f03.txt"

        # KeyLegendBar switches contextually to batch-action strip
        legend_txt = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "2 MARKED" in legend_txt
        assert "Copy" in legend_txt
        assert "Cut" in legend_txt
        assert "Zip" in legend_txt

        # Clear marks, test Shift+Down range select from f02.txt -> marks f02, f03, f04
        await pilot.press("X")
        await pilot.pause()
        assert app.marked.count == 0
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "f02.txt")
        await pilot.press("shift+down")
        await pilot.press("shift+down")
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f02.txt", "f03.txt", "f04.txt"}

        # Clear, mark f01 pre-existing, then Visual mode (V) on f03 -> down to f05 -> back up to f04 -> V commits
        await pilot.press("X")
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "f01.txt")
        await pilot.press("space")  # marks f01, advances to f02
        await pilot.press("down")   # f03
        await pilot.press("V")      # enter Visual on f03
        await pilot.pause()
        assert "VISUAL" in app.query_one("#key-legend", KeyLegendBar).render().plain
        await pilot.press("down")   # f04
        await pilot.press("down")   # f05
        await pilot.press("up")     # retract to f04 -> f05 unmarks, f01 stays!
        await pilot.press("V")      # commit visual mode
        await pilot.pause()
        assert tree.visual_anchor is None
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f01.txt", "f03.txt", "f04.txt"}

        # Batch ZIP all 3 marked files via `z` -> destination `dest` -> Alt+C
        await pilot.press("z")
        await pilot.pause()
        app.screen.query_one("#op-dest").value = str(dest)
        app.screen.query_one("#op-name").value = "batch3.zip"
        await pilot.pause()
        await pilot.press("alt+c")
        await pilot.pause(0.2)
        await app.workers.wait_for_complete()
        await pilot.pause()
        arc = dest / "batch3.zip"
        assert arc.exists()
        with zipfile.ZipFile(arc) as zf:
            assert sorted(zf.namelist()) == ["f01.txt", "f03.txt", "f04.txt"]

        # Ctrl+A selects all 5 non-root files; second Ctrl+A unmarks all 5
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 5
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 0


@pytest.mark.asyncio
async def test_explorer_folders_and_files_multiselect_and_batch_copy_move(tmp_path: Path):
    root, src_a, dest = _build_multi_fixture(tmp_path)
    bm = tmp_path / "bm_exp.json"

    app = FolioApp(initial_path=root, bookmarks_path=bm, explore=True)
    async with app.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        # 1. Explorer Folders pane (MillerCurrentPane): Space marks folders & advances!
        await pilot.press("space")  # marks alpha, advances to beta
        await pilot.press("space")  # marks beta, advances to gamma
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"alpha", "beta"}
        center_txt = app.query_one("#explorer-center").render().plain
        assert "* alpha" in center_txt or "▸*alpha" in center_txt

        # Ctrl+A marks all 3 folders; second Ctrl+A unmarks all 3
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"alpha", "beta", "gamma"}
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 0

        # 2. Drill into leaf folder 'alpha' -> Explorer Files pane multi-select (Shift+Down + Visual + Esc)
        app.explorer_set_center_cursor(0)  # alpha
        await pilot.press("right")         # focuses Files pane on f01.txt
        await pilot.pause()
        await pilot.press("shift+down")    # marks f01 + f02
        await pilot.press("shift+down")    # marks f03 too
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f01.txt", "f02.txt", "f03.txt"}

        # Batch COPY all 3 selected files from Explorer -> dest via clipboard (`c`, navigate to dest, instant `v`)
        await pilot.press("c")
        await pilot.pause()
        assert app._file_clipboard is not None and app._file_clipboard[0] == "COPY"
        app.explorer_jump_to_dir(str(dest))
        await pilot.pause()
        await pilot.press("v")
        await pilot.pause(0.2)
        await app.workers.wait_for_complete()
        await pilot.pause()
        for nm in ("f01.txt", "f02.txt", "f03.txt"):
            assert (dest / nm).exists()
        await pilot.press("escape")  # clear COPY clipboard
        app.explorer_jump_to_dir(str(root))
        await pilot.pause()
        app.explorer_set_center_cursor(0)  # alpha
        await pilot.press("right")         # focuses Files pane on alpha
        await pilot.pause()

        # Batch CUT f04.txt & f05.txt using Visual mode (V + down + Esc exits visual keeping marks!) -> dest
        await pilot.press("X")
        app.explorer_set_right_cursor(3)  # f04.txt
        await pilot.press("V")
        await pilot.press("down")         # f05.txt
        await pilot.press("escape")       # exits Visual mode cleanly without clearing Finder or marks!
        await pilot.pause()
        assert app.explorer_visual_anchor is None
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f04.txt", "f05.txt"}

        await pilot.press("m")
        await pilot.pause()
        assert app._file_clipboard is not None and app._file_clipboard[0] == "CUT"
        app.explorer_jump_to_dir(str(dest))
        await pilot.pause()
        await pilot.press("v")
        await pilot.pause(0.2)
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (dest / "f04.txt").exists() and not (src_a / "f04.txt").exists()
        assert (dest / "f05.txt").exists() and not (src_a / "f05.txt").exists()
        assert app.marked.count == 0
        assert app._file_clipboard is None


@pytest.mark.asyncio
async def test_root_finder_multiselect_and_mouse_ctrl_shift_click(tmp_path: Path):
    root, src_a, _dest = _build_multi_fixture(tmp_path)
    bm = tmp_path / "bm_rf.json"

    # 1. Root Finder Ctrl+A & Shift+Down + Ctrl+A in #filter-input does NOT trigger mark-all
    app = FolioApp(initial_path=root, bookmarks_path=bm, explore=True)
    async with app.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("slash")
        app.query_one("#filter-input").value = ".txt"
        await pilot.press("ctrl+a")  # inside #filter-input -> must NOT mark files!
        await pilot.pause()
        assert app.marked.count == 0

        await pilot.press("enter")
        await pilot.pause(0.2)
        await app.workers.wait_for_complete()
        await pilot.pause(0.15)
        assert len(app.explorer_find_hits) == 7

        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 7
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 0

        # Mouse Ctrl+Click and Shift+Click in Explorer Files pane
        await pilot.press("escape")
        await pilot.pause()
        app.explorer_set_center_cursor(0)  # alpha
        await pilot.press("right")         # focus Files pane
        await pilot.pause()
        # Ctrl+Click row 0 (line_y = 3) and row 3 (line_y = 6) -> marks f01 and f04
        await pilot.click("#explorer-right", offset=(6, 3), control=True)
        await pilot.click("#explorer-right", offset=(6, 6), control=True)
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f01.txt", "f04.txt"}

        # Clear, click row 1 (line_y = 4) to anchor, Shift+Click row 4 (line_y = 7) -> marks f02..f05
        await pilot.press("X")
        await pilot.click("#explorer-right", offset=(6, 4))
        await pilot.click("#explorer-right", offset=(6, 7), shift=True)
        await pilot.pause()
        assert {Path(p).name for p in app.marked.sorted_paths()} == {"f02.txt", "f03.txt", "f04.txt", "f05.txt"}

    # 2. Mouse Ctrl+Click and Shift+Click in Workbench FolioTree
    app2 = FolioApp(initial_path=src_a, bookmarks_path=tmp_path / "bm_wb_mouse.json")
    async with app2.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        await app2.workers.wait_for_complete()
        await pilot.pause()
        # Line 0 is header, line 1 is root, line 2 is f01, line 3 is f02, line 5 is f04
        await pilot.click("#tree", offset=(8, 2), control=True)
        await pilot.click("#tree", offset=(8, 5), shift=True)
        await pilot.pause()
        assert {Path(p).name for p in app2.marked.sorted_paths()} == {"f01.txt", "f02.txt", "f03.txt", "f04.txt"}


@pytest.mark.asyncio
async def test_new_file_exact_extension_and_new_folder_across_workbench_and_explorer(tmp_path: Path):
    root, src_a, _dest = _build_multi_fixture(tmp_path)

    # 1. Workbench: `n` creates exact literal extension (e.g. script.ps1 & .env) and selects it
    app = FolioApp(initial_path=src_a, bookmarks_path=tmp_path / "bm_nf_wb.json")
    async with app.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("n")
        await pilot.pause()
        app.screen.query_one("#name-input").value = "deploy.ps1"
        await pilot.press("enter")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert (src_a / "deploy.ps1").is_file()
        assert not (src_a / "deploy.ps1.txt").exists()
        cur = app.selected_entry()
        assert cur is not None and cur.name == "deploy.ps1"

        # Dotfile with no .txt suffix
        await pilot.press("n")
        await pilot.pause()
        app.screen.query_one("#name-input").value = ".env"
        await pilot.press("enter")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (src_a / ".env").is_file()
        assert not (src_a / ".env.txt").exists()

    # 2. Explorer: `n` creates file in visible right folder & selects it; `N` creates folder in center & selects it
    app2 = FolioApp(initial_path=root, bookmarks_path=tmp_path / "bm_nf_exp.json", explore=True)
    async with app2.run_test(size=(160, 44), notifications=False) as pilot:
        await pilot.pause()
        # Center highlights `alpha`; press `n` -> creates inside `alpha` (visible in FILES IN: alpha)
        await pilot.press("n")
        await pilot.pause()
        app2.screen.query_one("#name-input").value = "calibration.a2l"
        await pilot.press("enter")
        await pilot.pause()
        assert (src_a / "calibration.a2l").is_file()
        assert not (src_a / "calibration.a2l.txt").exists()
        assert any(f.name == "calibration.a2l" for f in app2.explorer_right_listing.files)

        # Press `N` while focused in Center (`FOLDERS IN: MULTI_WS`) -> creates subfolder inside MULTI_WS & highlights it
        await pilot.press("N")
        await pilot.pause()
        app2.screen.query_one("#name-input").value = "delta_dir"
        await pilot.press("enter")
        await pilot.pause()
        assert (root / "delta_dir").is_dir()
        sub = app2._explorer_highlighted_folder()
        assert sub is not None and sub.name == "delta_dir"
