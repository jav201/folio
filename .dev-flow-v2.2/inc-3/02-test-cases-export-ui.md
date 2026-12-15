# Test cases — Export UI and Reviewed Copy

Independent blind acceptance test matrix for folder-level safe copy, single-hunk copy confirmation, Export Report modal entrypoints, export format/scope/inline/clipboard controls, and hostile export destination refusals.

## Folder-Level Reviewed Safe Copy

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-009/1 | Press `>` on nested `left_only` file `new_sub/deep/release.txt` where `right/new_sub` does not exist; `CompareSyncModal` opens with `AUTO_FOCUS` on `#cmp-sync-commit`, zero directories are created before commit, and pressing `Esc` leaves `right/new_sub` absent and `CompareScreen.modified` `False` | `test_cmpu_009_copy_opens_modal_and_cancel_writes_zero_bytes_or_dirs` | full |
| R-CMPU-009/2 | Press `>` on nested `left_only` file `new_sub/deep/release.txt` (`needs_mkdir=True`) and commit via `#cmp-sync-commit`; destination subdirectories and exact file bytes are written atomically, `CompareScreen.modified` becomes `True`, and re-compare transitions the row to `same` | `test_cmpu_009_ltr_commit_creates_subdir_copies_and_recompares` | full |
| R-CMPU-009/3 | Press `<` on `right_only` file `from_right.txt` and commit via `Alt+C`; left file is created with identical bytes, `CompareScreen.modified` becomes `True`, and re-compare transitions the row to `same` | `test_cmpu_009_rtl_commit_copies_right_to_left_and_recompares` | full |
| R-CMPU-009/4 | Press `>` on `diff_content` rows with `keep_both` (default writes non-colliding sibling), `skip` (`Alt+P` once leaves destination intact), and `overwrite` (`Alt+P` twice replaces destination atomically and re-compares to `same`) | `test_cmpu_009_collision_policies_keep_both_skip_and_overwrite` | full |
| R-CMPU-009/5 | Press `>` on symlink source row, pre-existing and TOCTOU-swapped symlink destination target (`right/a.txt -> outside_secret.txt`, including under `overwrite`), symlinked destination ancestor, `type_mismatch`, `error`, and missing-source (`>` on `right_only`) rows; all are refused cleanly without touching `outside_secret.txt` | `test_cmpu_009_ui_refuses_symlinks_mismatch_error_and_missing_source` | full |
| R-CMPU-009/6 | Direct unit checks on `plan_compare_row_copy` (`T-509`): valid L-to-R and R-to-L with `needs_mkdir=False` and `True` (without creating dirs), plus refusals on symlink source/target/ancestor, `error`, `type_mismatch`, missing source, invalid direction, basename mismatch, NUL, `..`, `.`, backslash, drive prefix, and UNC `rel_path` | `test_cmpu_009_plan_compare_row_copy_unit_guards` | partial |
| R-CMPU-009/7 | Direct unit checks on `safe_ensure_dest_subdir` and `execute_compare_row_copy` (`T-519`): atomic `keep_both`, `skip`, `overwrite`, nested subdir creation, regular directory copy, symlink ancestor refusal, symlink destination target refusal under `policy="overwrite"` leaving `outside_secret.txt` untouched, symlink source refusal, and file-vs-dir mismatch refusal | `test_cmpu_009_safe_subdir_and_execute_row_copy_symlink_proof` | partial |

## Confirmed Single-Hunk Copy in File Diff Mode

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-010/1 | Press `>` on Hunk 1 in Split text File Diff (`T-513`): opens `HunkCopyConfirmModal` focused on `#cmp-hunk-confirm` without writing; Cancel writes zero bytes and keeps `modified == False`; Confirm splices only Hunk 1 L-to-R (Hunk 2 stays untouched), re-diffs immediately, and sets `modified == True` | `test_cmpu_010_split_ltr_confirm_splices_only_selected_hunk_and_cancel_noop` | full |
| R-CMPU-010/2 | Toggle Unified text File Diff (`u`), step via `]` to Hunk 2, press `<`, and confirm in `HunkCopyConfirmModal`; splices only Hunk 2 R-to-L using unified hunk mapping (Hunk 1 stays untouched), re-diffs immediately, and sets `modified == True` | `test_cmpu_010_unified_mode_rtl_hunk_copy_uses_unified_hunk_mapping` | full |
| R-CMPU-010/3 | Open `HunkCopyConfirmModal` via `>`, externally modify destination file (stale edit) or swap destination to a symlink to `outside_secret.txt` before clicking `#cmp-hunk-confirm`; surfaces refusal cleanly without overwriting destination or symlink target and keeps `modified == False` | `test_cmpu_010_stale_edit_and_symlink_swap_refused_without_overwrite` | full |
| R-CMPU-010/4 | In auto-routed binary Hex Diff and manually toggled `h` Hex Diff, pressing `>` or `<` refuses cleanly with a notice without opening `HunkCopyConfirmModal` or modifying either file | `test_cmpu_010_hex_mode_refuses_hunk_copy` | full |
| R-CMPU-010/5 | In text File Diff on identical files (zero hunks), pressing `>` or `<` refuses cleanly without opening `HunkCopyConfirmModal`, crashing, or modifying either file | `test_cmpu_010_zero_hunk_identical_file_refuses_hunk_copy` | full |

## Export Report Modal Entrypoints and Guards

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-011/1 | Press `E` in loaded Folder Compare (`T-514`): opens `CompareExportModal` bound strictly to `folder_result` (`file_result is None`) with `AUTO_FOCUS` on `#cmp-export-run` | `test_cmpu_011_E_in_folder_compare_opens_export_modal_bound_to_folder` | full |
| R-CMPU-011/2 | Press `Ctrl+E` in loaded text File Diff and in auto-routed Binary Hex Diff: opens `CompareExportModal` bound strictly to `file_result` (`folder_result is None`) and allows export | `test_cmpu_011_ctrl_e_in_file_diff_and_hex_diff_opens_export_modal_bound_to_file` | full |
| R-CMPU-011/3 | Left-clicking (`button == 1`) header `[E Export]` chip in `CompareHeaderBar` opens `CompareExportModal` in folder and file diff views; right-clicking (`button == 3`) the same chip is ignored | `test_cmpu_011_header_export_chip_left_click_opens_and_right_click_ignored` | full |
| R-CMPU-011/4 | Focus `#cmp-filter-input` via `/` in Folder Compare and press `E` and `Ctrl+E`; `CompareExportModal` does not open and `E` types into `#cmp-filter-input` | `test_cmpu_011_filter_input_focus_blocks_E_and_ctrl_e` | full |
| R-CMPU-011/5 | Press `E` while a gated folder scan is still running, after mid-scan `Esc` cancellation (`_folder_result.cancelled is True`), and when `_folder_result.error is not None`; displays a non-blocking notice without opening `CompareExportModal`, then opens normally after clean refresh | `test_cmpu_011_active_cancelled_and_errored_scan_blocks_export_modal` | partial |

## Export Report Modal Formats, Toggles, and Clipboard Copy

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-012/1 | Inside `CompareExportModal` (`AUTO_FOCUS == "#cmp-export-run"`): press `1`, `2`, `3`, `4` to switch `html`, `markdown`, `csv`, `unified_diff` and auto-update `#cmp-export-path` extension (including parent-dir dots `/tmp/rel.v2/audit.html` -> `.diff`); press `s` to toggle `diff_only`/`all`; press `i` to toggle inline diffs; verify focusing `#cmp-export-path` accepts `1siy` literally without firing hotkeys | `test_cmpu_012_modal_hotkeys_format_scope_inline_and_input_guard` | full |
| R-CMPU-012/2 | Export all 4 formats (`1` HTML, `2` Markdown, `3` CSV, `4` Unified `.diff`) from Folder Compare via `Enter` / `#cmp-export-run`, verifying valid file contents per format, `s` scope filtering (`diff_only` excludes `same.txt`, `all` includes it), and `i` inline diff toggling | `test_cmpu_012_export_all_four_formats_and_scope_inline_wiring` | full |
| R-CMPU-012/3 | In single-file `CompareExportModal`, press `3` (CSV): refuses cleanly with an inline notice without crashing or writing a `.csv` file, while exporting HTML/Markdown/Unified `.diff` succeeds | `test_cmpu_012_single_file_mode_disables_csv_with_notice` | full |
| R-CMPU-012/4 | Press `y` inside `CompareExportModal`: writes report atomically to disk, invokes mocked `copy_text_to_clipboard` with the exact output path, and dismisses with `result.ok == True` | `test_cmpu_012_y_exports_and_copies_path_to_clipboard` | partial |
| R-CMPU-012/5 | With mocked `copy_text_to_clipboard` raising `ActionError` (headless host), press `y` inside `CompareExportModal`: report is written atomically, modal still dismisses with `result.ok == True`, and a non-fatal clipboard warning is surfaced | `test_cmpu_012_y_handles_headless_clipboard_action_error_nonfatally` | partial |
| R-CMPU-012/6 | Direct unit checks on `update_export_path_extension` (`T-508`): parent-dir dots (`/tmp/rel.v2/audit.html`), Windows separators (`C:\dir.v1\audit.html`), case-insensitive `.HTML`/`.TXT`, dotfile `.html`, unknown extension, trailing `/` and `\`, `.`/`..` basenames, and empty path with `default_dir` | `test_cmpu_012_update_export_path_extension_edge_cases` | partial |

## Hostile Export Destination Refusal

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-013/1 | Submit a regular symbolic link (`link.html -> secret.txt`) and a dangling symbolic link (`dangling.html -> missing_target.txt`) inside `CompareExportModal` (`T-515`): modal stays open, `#cmp-export-error` renders sanitized refusal, `secret.txt` stays untouched, and `missing_target.txt` is not created | `test_cmpu_013_refuses_regular_and_dangling_symlink_destinations` | full |
| R-CMPU-013/2 | Submit an existing directory path inside `CompareExportModal`: modal stays open, `#cmp-export-error` renders sanitized refusal, and existing directory contents remain untouched | `test_cmpu_013_refuses_existing_directory_destination` | full |
| R-CMPU-013/3 | Submit a path inside a non-existent parent directory inside `CompareExportModal`: modal stays open, `#cmp-export-error` renders sanitized refusal, and missing parent directory is not created | `test_cmpu_013_refuses_missing_parent_directory` | full |
| R-CMPU-013/4 | Submit an empty / whitespace-only destination path inside `CompareExportModal`: modal stays open with sanitized `#cmp-export-error`, and retrying with a valid path exports cleanly | `test_cmpu_013_refuses_empty_path_and_allows_retry_after_refusal` | full |
| R-CMPU-013/5 | Submit Windows reserved device names (`CON.html`, `NUL.md`) inside `CompareExportModal` with `compare_export.os` proxied to `name == "nt"`: modal stays open, `#cmp-export-error` renders sanitized refusal, and no file is written | `test_cmpu_013_refuses_windows_reserved_device_names` | partial |
