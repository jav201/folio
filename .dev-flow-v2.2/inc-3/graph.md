# Folio v2.2 inc-3 Compare TUI graph

## Nodes

compute_folder_columns
req: R-CMPU-004
in: int width
out: tuple[int,int,int,int,int] cols
func: computes Option A symmetric folder table column widths and tucks modified dates when side_w < WIDE_MTIME_SIDE_MIN
examples: (T-501) width `150` -> cols `(67, 10, 42, 9, 12)`; width `120` -> cols `(52, 10, 39, 9, 0)`
module: src/folio/compare_widgets.py

filter_folder_rows_ui
req: R-CMPU-005
in: Sequence[FolderCompareRow] rows, str kind="all", str query=""
out: tuple[FolderCompareRow,...] filtered
func: filters folder compare rows by canonical kind including combined link_error bucket and case-insensitive path substring
examples: (T-502) rows `[diff_row, link_row, error_row, same_row]`, kind `"link_error"`, query `""` -> filtered `(link_row, error_row)`
module: src/folio/compare_widgets.py

CompareHeaderBar.update_folder_header
req: R-CMPU-004, R-CMPU-005, R-CMPU-011
in: str left_root, str right_root, str mode, str active_filter, dict[str,int] counts, str subtitle, str filter_query="", bool busy=False
out: None result
func: renders Option A two-row folder compare header with sanitized paths, clickable filter chips, and clickable E Export and Esc Close chips
examples: (T-503) width `120`, counts `{"all": 12, "diff": 4}`, active_filter `"diff"` -> clickable export span recorded and single-line width <= 120
module: src/folio/compare_widgets.py

CompareFolderTable.render
req: R-CMPU-004, R-CMPU-005
in: None unused=None
out: Text rendered
func: renders Option A symmetric Left | Status | Right table with responsive modified-date tucking, ANSI sanitization, and clamped cursor
examples: (T-504) width `120`, row rel_path `"a\x1b[31mb.txt"` -> rendered contains no `\x1b`, every line cell width <= 120, and modified column omitted
module: src/folio/compare_widgets.py

CompareFileDiffView.render
req: R-CMPU-006, R-CMPU-007
in: None unused=None
out: Text rendered
func: renders Option A full-width Side-by-Side text diff with viewport-lazy intra-line spans, Unified diff view, or 64 KB Binary Hex Diff view
examples: (T-505) 3000-line replace diff at viewport height 24 -> last_span_computations <= 24; hex mode 64 KB window -> renders aligned 00000000 offset rows
module: src/folio/compare_widgets.py

CompareFileDiffView.jump_to_row
req: R-CMPU-008
in: int row_idx
out: None result
func: moves file diff cursor to target hunk row and adjusts viewport scroll_y so the target row is visible
examples: (T-506) row_idx `45`, viewport height `20`, total lines `100` -> cursor_row `45` and `scroll_y <= 45 < scroll_y + 20`
module: src/folio/compare_widgets.py

validate_compare_pair
req: R-CMPU-002
in: str left_raw, str right_raw
out: tuple[str?,str?,str?,str?] validated
func: validates two user-entered compare paths rejecting empty, missing, NUL, special files, or file-vs-folder mismatches
examples: (T-507) left_raw `"/tmp/file.txt"`, right_raw `"/tmp/dir"` -> validated `(None, None, None, "Cannot compare a file with a folder.")`
module: src/folio/compare_screen.py

update_export_path_extension
req: R-CMPU-012
in: str current_path, str new_fmt, str left_root, str right_root, str default_dir=""
out: str updated_path
func: updates the output file extension cleanly when switching export formats while preserving user directory and filename stem
examples: (T-508) current_path `"/tmp/audit.html"`, new_fmt `"unified_diff"` -> updated_path `"/tmp/audit.diff"`
module: src/folio/compare_screen.py

plan_compare_row_copy
req: R-CMPU-009
in: FolderCompareRow row, str direction, str left_root, str right_root
out: tuple[str?,str?,bool,str?] plan
func: resolves safe source and destination parent for folder compare copy while refusing symlinks, error rows, type mismatches, and symlinked destination ancestors
examples: (T-509) link row, direction `"left_to_right"` -> plan `(None, None, False, "Refused: symbolic links cannot be copied from Compare.")`
module: src/folio/compare_screen.py

CompareScreen.start_folder_compare
req: R-CMPU-003
in: bool reset_cursor=False
out: None result
func: cancels any active folder compare worker, increments generation counter, and runs compare_folders off the UI thread with throttled progress updates
examples: (T-510) rapid mode switch from `"fast"` to `"content"` -> superseded generation event discarded and latest generation rows applied
module: src/folio/compare_screen.py

CompareScreen.open_selected_file_diff
req: R-CMPU-006, R-CMPU-007
in: None unused=None
out: None result
func: opens selected compared file pair off the UI thread into Side-by-Side text diff or automatically routes binary and oversized pairs to 64 KB Hex Diff
examples: (T-511) NUL-byte firmware pair -> routes automatically to view_mode `"hex"` with 64 KB window loaded
module: src/folio/compare_screen.py

CompareScreen.action_step_diff
req: R-CMPU-008
in: str direction="next"
out: None result
func: steps to next or previous hunk start row in text diff or runs cancellable chunked binary diff jump in hex mode
examples: (T-512) direction `"next"` in hex mode with diff at offset `0x20000` -> loads 64 KB hex window aligned at `0x20000`
module: src/folio/compare_screen.py

CompareScreen.action_copy_side
req: R-CMPU-009, R-CMPU-010
in: str direction="left_to_right"
out: None result
func: opens pre-flight CompareSyncModal in folder mode or HunkCopyConfirmModal in text file diff mode without modifying files before explicit confirmation
examples: (T-513) direction `"left_to_right"` in text diff hunk 1 -> opens HunkCopyConfirmModal; cancel writes zero bytes, confirm calls apply_hunk_copy and sets modified True
module: src/folio/compare_screen.py

CompareScreen.action_open_export
req: R-CMPU-011
in: None unused=None
out: None result
func: opens Option A centered CompareExportModal bound to active folder or file comparison result and blocks during an active scan or input focus
examples: (T-514) E pressed after folder scan finishes -> pushes CompareExportModal bound to current FolderCompareResult
module: src/folio/compare_screen.py

CompareExportModal.start_export
req: R-CMPU-012, R-CMPU-013
in: bool copy_path=False
out: None result
func: executes export_compare_report off the UI thread, copies output path to clipboard when requested, and keeps modal open with sanitized inline error on refusal
examples: (T-515) output_path pointing to symlink -> modal stays open, inline error mentions symlink refusal, and symlink target remains untouched
module: src/folio/compare_screen.py

resolve_compare_targets
req: R-CMPU-001, R-CMPU-002
in: Sequence[str] marked_paths, bool dual_open, str? pane_a_dir, str? pane_b_dir, str? active_dir
out: tuple[str,str,str] target
func: resolves automatic compare targets from two marked items or Dual Split panes or falls back to compare picker modal
examples: (T-516) marked_paths `[dir_a, dir_b]`, dual_open `False` -> target `("folder", dir_a, dir_b)`; marked_paths `[]`, dual_open `True` -> target `("folder", pane_a_dir, pane_b_dir)`
module: src/folio/app.py

FolioApp.action_compare
req: R-CMPU-001, R-CMPU-002, R-CMPU-014
in: None unused=None
out: None result
func: guards against modal or input focus, launches CompareScreen or ComparePickerModal, and triggers active-pane rescan on modified exit
examples: (T-517) C pressed with filter input focused -> blocked without pushing modal; CompareScreen exits with modified True -> calls action_rescan(force=True)
module: src/folio/app.py

KeyLegendBar.render
req: R-CMPU-014
in: None unused=None
out: Text rendered
func: displays two-marked C Cmp shortcut cue inside KeyLegendBar packed cleanly to viewport width without overflowing or changing TopBar action chips
examples: (T-518) marked_n `2`, width `120` -> rendered contains `"C"` and `"Cmp"` with cell_len <= content_w
module: src/folio/widgets.py
