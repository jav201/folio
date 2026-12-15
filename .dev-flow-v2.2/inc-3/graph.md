# Folio v2.2 inc-3 Compare TUI graph

## Nodes

compute_folder_columns
req: R-CMPU-004
in: int width
out: tuple[int,int,int,int,int] cols
func: computes Option A symmetric folder table column widths tucking modified dates below WIDE_MTIME_SIDE_MIN and size below 19-col side_w for zero overflow across all widths
examples: (T-501) width `150` -> cols `(67, 10, 42, 9, 12)`; width `120` -> cols `(52, 10, 39, 9, 0)`; width `40` -> cols `(12, 10, 10, 0, 0)`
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
func: renders Option A two-row folder compare header with sanitized paths, sparse-safe counts, resize caching, clickable filter chips, and clickable E Export and Esc Close chips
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
func: renders Option A full-width Side-by-Side text diff with bounded viewport-lazy intra-line spans, cached Unified diff lines, or width-tiered 64 KB Binary Hex Diff view
examples: (T-505) 3000-line replace diff at viewport height 24 -> last_span_computations <= 24; hex mode at width `120` -> renders compact 16-byte hex + 16-char ASCII <= 120 cells
module: src/folio/compare_widgets.py

CompareFileDiffView.jump_to_row
req: R-CMPU-008
in: int row_idx
out: None result
func: moves file diff cursor within active split, unified, or hex index space and adjusts viewport scroll_y so the target row is visible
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
func: updates the output file extension case-insensitively on the basename while preserving parent-dir dots, Windows separators, dotfile stems, and trailing-slash directories
examples: (T-508) current_path `"/tmp/rel.v2/audit.html"`, new_fmt `"unified_diff"` -> updated_path `"/tmp/rel.v2/audit.diff"`
module: src/folio/compare_screen.py

plan_compare_row_copy
req: R-CMPU-009
in: FolderCompareRow row, str direction, str left_root, str right_root
out: tuple[str?,str?,bool,str?] plan
func: resolves safe source and destination parent for folder compare copy enforcing strict rel_path checks plus live lstat refusal on symlink source, destination ancestors, and destination target
examples: (T-509) link row or symlink destination target, direction `"left_to_right"` -> plan `(None, None, False, "Refused: symbolic links cannot be copied or overwritten from Compare.")`
module: src/folio/compare_screen.py

execute_compare_row_copy
req: R-CMPU-009
in: str src_path, str dest_parent, str dest_root, str policy="keep_both", bool needs_mkdir=False
out: OperationOutcome outcome
func: executes symlink-proof atomic regular-file or directory copy for CompareSyncModal using descriptor-safe open, sibling temp, pre-replace lstat guard, and optional safe subdir creation
examples: (T-519) policy `"overwrite"` with symlink destination target -> failed contains symlink refusal and outside target stays unmodified
module: src/folio/compare_screen.py

CompareScreen.start_folder_compare
req: R-CMPU-003
in: bool reset_cursor=False
out: None result
func: cancels any active folder compare worker, increments generation counter, captures app reference safely, and runs compare_folders off the UI thread with throttled progress updates
examples: (T-510) rapid mode switch from `"fast"` to `"content"` -> superseded generation event discarded and latest generation rows applied
module: src/folio/compare_screen.py

CompareScreen.open_selected_file_diff
req: R-CMPU-006, R-CMPU-007
in: None unused=None
out: None result
func: opens selected compared file pair off the UI thread into Side-by-Side text diff or automatically routes binary and oversized pairs to 64 KB Hex Diff while preserving _file_result
examples: (T-511) NUL-byte firmware pair -> routes automatically to view_mode `"hex"` with 64 KB window loaded and `_file_result.status == "binary"` preserved
module: src/folio/compare_screen.py

CompareScreen.action_step_diff
req: R-CMPU-008
in: str direction="next"
out: None result
func: steps to next or previous hunk start row in split or unified index space or runs cancellable chunked binary diff jump passing cur_offset+16 for next and cur_offset for prev
examples: (T-512) direction `"next"` in hex mode at differing row `0x0` with next diff at `0x20000` -> scans from `0x10` and loads 64 KB hex window aligned at `0x20000`
module: src/folio/compare_screen.py

CompareScreen.action_copy_side
req: R-CMPU-009, R-CMPU-010
in: str direction="left_to_right"
out: None result
func: bound to greater_than_sign and less_than_sign, opens pre-flight CompareSyncModal in folder mode or HunkCopyConfirmModal in split or unified text diff mode without modifying files before confirmation
examples: (T-513) direction `"left_to_right"` in text diff hunk 1 -> opens HunkCopyConfirmModal; cancel writes zero bytes, confirm calls apply_hunk_copy and sets modified True
module: src/folio/compare_screen.py

CompareScreen.action_open_export
req: R-CMPU-011
in: None unused=None
out: None result
func: opens Option A centered CompareExportModal with strictly one bound source (folder_result XOR file_result) and blocks during active scan, cancelled or errored scan, or input focus
examples: (T-514) E pressed after folder scan finishes -> pushes CompareExportModal bound to current FolderCompareResult; blocked when `cancelled=True`
module: src/folio/compare_screen.py

CompareExportModal.start_export
req: R-CMPU-012, R-CMPU-013
in: bool copy_path=False
out: None result
func: executes export_compare_report off the UI thread with re-entrancy guard, handles headless clipboard ActionError gracefully, and keeps modal open with sanitized inline error on refusal
examples: (T-515) output_path pointing to symlink -> modal stays open, inline error mentions symlink refusal, and symlink target remains untouched
module: src/folio/compare_screen.py

resolve_compare_targets
req: R-CMPU-001, R-CMPU-002
in: Sequence[str] marked_paths, bool dual_open, str? pane_a_dir, str? pane_b_dir, str? active_dir
out: tuple[str,str,str] target
func: validates live non-symlink targets and resolves automatic compare pairs from two marked items or Dual Split panes or falls back to compare picker modal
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
func: displays two-marked C Cmp shortcut cue after Copy, Move, Zip inside KeyLegendBar packed against remaining badge width without overflowing or changing TopBar action chips
examples: (T-518) marked_n `2`, width `112` dual -> rendered contains `"C"`, `"Cmp"`, `"Copy"`, `"Move"`, `"Zip"` with cell_len <= content_w
module: src/folio/widgets.py
