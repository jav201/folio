# Test Cases — Compare Workbench UI

Independent black-box test matrix derived solely from requirements, frozen interfaces, graph specification, and E3 rulings.

## Smart Compare Launch

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-001/1 | Two regular folders marked in workbench -> press `C` -> `CompareScreen` opens directly in folder mode with diff rows | `test_v22_inc3_ui.py::test_two_marked_folders_launch_compare` | full |
| R-CMPU-001/2 | Two regular files marked in workbench -> press `C` -> `CompareScreen` opens directly in file diff mode with `#cmp-file-view` focused | `test_v22_inc3_ui.py::test_two_marked_files_launch_direct_file_compare` | full |
| R-CMPU-001/3 | Dual Split active with zero marked items -> press `C` -> `CompareScreen` opens directly in folder mode instead of picker | `test_v22_inc3_ui.py::test_dual_split_launches_folder_compare` | full |
| R-CMPU-001/4 | Single pane with zero marked items -> press `C` -> `ComparePickerModal` opens pre-filled with active directory and launches compare on valid submit | `test_v22_inc3_ui.py::test_picker_fallback_prefilled_and_submit` | full |
| R-CMPU-001/5 | Command palette query `"compare"` -> `FolioCommands` yields Compare command hit whose callback opens compare UI | `test_v22_inc3_ui.py::test_command_palette_exposes_compare_action` | full |
| R-CMPU-001/6 | `resolve_compare_targets` priority across two dirs, two files over Dual Split, mixed/missing/symlink marked items, Dual Split valid/invalid dirs, and active-dir fallback | `test_v22_inc3_ui.py::test_resolve_compare_targets_priority_and_validation` | partial |

## Launch Guards and Picker Validation

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-002/1 | Active `ModalScreen` (`HelpModal`) on stack -> press `C` -> compare launch blocked and stack unchanged | `test_v22_inc3_ui.py::test_compare_blocked_when_modal_active` | full |
| R-CMPU-002/2 | `/` filter `Input` focused -> press `C` -> compare launch blocked and input retains focus | `test_v22_inc3_ui.py::test_compare_blocked_when_filter_input_focused` | full |
| R-CMPU-002/3 | `ComparePickerModal` submitted with empty, ANSI-missing, NUL-containing, and file-vs-folder paths -> modal stays open with sanitized inline error in `#cmp-picker-error` | `test_v22_inc3_ui.py::test_picker_modal_rejects_empty_missing_nul_and_mismatch` | full |
| R-CMPU-002/4 | `validate_compare_pair` rejects empty, whitespace, missing, NUL, ANSI-hostile, FIFO/symlink, and file-vs-folder mismatch while accepting valid pairs | `test_v22_inc3_ui.py::test_validate_compare_pair_hostile_inputs` | partial |

## Background Folder Scan, Cancellation, and Generation Guard

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-003/1 | Folder comparison runs `compare_folders` off the UI thread and populates `#cmp-folder-table` with all status categories | `test_v22_inc3_ui.py::test_folder_compare_runs_off_ui_thread_and_populates_table` | full |
| R-CMPU-003/2 | In-flight slow folder scan -> press `Esc` -> sets `cancel_event` and keeps `CompareScreen` open; second `Esc` dismisses | `test_v22_inc3_ui.py::test_escape_cancels_inflight_scan_without_closing_screen` | partial |
| R-CMPU-003/3 | Rapid mode switch (`m`) starts generation 2 while slow generation 1 finishes late -> stale generation 1 rows discarded and generation 2 rows preserved | `test_v22_inc3_ui.py::test_stale_generation_worker_result_discarded_after_mode_switch` | partial |
| R-CMPU-003/4 | Dismissing/unmounting `CompareScreen` mid-scan sets `cancel_event` and drops late callbacks without `NoActiveAppError` or `ScreenStackError` | `test_v22_inc3_ui.py::test_unmount_cancels_active_worker_cleanly_without_errors` | partial |

## Symmetric Folder Table, Responsive Layout, and Sanitization

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-004/1 | `compute_folder_columns` returns exact tuples at widths `150`, `120`, `53`, `52`, `40` and upholds zero-overflow invariants across widths `30..220` | `test_v22_inc3_ui.py::test_compute_folder_columns_breakpoints_and_invariant` | partial |
| R-CMPU-004/2 | Live `CompareScreen` at `150x44` displays MODIFIED dates, status badges, and zero overflow across `#cmp-folder-table` and `#cmp-header` | `test_v22_inc3_ui.py::test_wide_150x44_folder_table_shows_modified_and_badges` | full |
| R-CMPU-004/3 | Live `CompareScreen` at `120x34` tucks MODIFIED dates with `cell_len <= content_w` and zero line wrap, and updates cleanly across resize | `test_v22_inc3_ui.py::test_laptop_120x34_folder_table_tucks_modified_zero_overflow` | full |
| R-CMPU-004/4 | Hostile ANSI/OSC filenames (`a\x1b[31mb.txt`, OSC title sequence) render visibly with zero `\x1b` or `\x07` control bytes and zero overflow | `test_v22_inc3_ui.py::test_hostile_ansi_osc_filename_sanitized_in_folder_table` | full |

## Status Filters, Inline Path Filter, Mode Cycle, and Re-Compare

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-005/1 | Keys `1`..`6` filter `#cmp-folder-table` across `all`, `diff`, `left_only`, `right_only`, `same`, `link_error` with zero extra `compare_folders` calls | `test_v22_inc3_ui.py::test_status_filter_keys_1_to_6_without_rescan` | full |
| R-CMPU-005/2 | Left-clicking a filter chip span in `#cmp-header` updates visible folder rows without re-scanning disk | `test_v22_inc3_ui.py::test_header_filter_chip_click_filters_without_rescan` | full |
| R-CMPU-005/3 | `/` focuses `#cmp-filter-input`, filters case-insensitive path substring, suppresses `1`–`6`/`m`/`r`/`E` shortcuts while focused, and `Esc` returns focus to table | `test_v22_inc3_ui.py::test_inline_slash_filter_substring_and_shortcut_suppression` | full |
| R-CMPU-005/4 | `m` cycles `fast -> content -> size_only -> fast` re-running compare each time, and `r` re-reads disk to pick up newly added files | `test_v22_inc3_ui.py::test_mode_cycle_and_refresh_recompare` | full |
| R-CMPU-005/5 | Non-matching `/` filter yields 0 rows, clamps cursor cleanly (`selected_row() is None`), and handles navigation keys without crashing | `test_v22_inc3_ui.py::test_empty_filter_match_clamps_cursor_safely` | full |
| R-CMPU-005/6 | `filter_folder_rows_ui` selects combined `link` + `error` rows for `kind="link_error"` and filters case-insensitively by substring | `test_v22_inc3_ui.py::test_filter_folder_rows_ui_link_error_and_query` | partial |

## Side-by-Side and Unified Text Diff with Lazy Spans

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-006/1 | `Enter` on a changed text file row drills into full-width Side-by-Side `#cmp-file-view` displaying left and right lines with zero overflow | `test_v22_inc3_ui.py::test_enter_drills_into_side_by_side_text_diff` | full |
| R-CMPU-006/2 | `u` toggles Side-by-Side <-> cached Unified view (`_unified_lines` cached without re-calling `format_unified_diff` during `render()`) | `test_v22_inc3_ui.py::test_u_toggles_cached_unified_diff_view` | full |
| R-CMPU-006/3 | `w`, `i`, and `l` toggle ignore-whitespace, ignore-case, and ignore-EOL options and re-diff between hunks and identical status | `test_v22_inc3_ui.py::test_w_i_l_toggles_rediff_options` | full |
| R-CMPU-006/4 | 3,000-line all-replace file at viewport height 24 computes intra-line spans lazily (`1 <= last_span_computations <= 30`, never eager across 3,000 lines) | `test_v22_inc3_ui.py::test_large_3000_line_replace_viewport_lazy_spans` | full |
| R-CMPU-006/5 | `Esc` from drilled-in file diff returns to `#cmp-folder-table` keeping `CompareScreen` open | `test_v22_inc3_ui.py::test_escape_drills_back_to_folder_table` | full |
| R-CMPU-006/6 | `Esc` from direct two-file compare dismisses `CompareScreen` cleanly | `test_v22_inc3_ui.py::test_escape_dismisses_direct_two_file_compare` | full |

## Bounded 64 KB Binary Hex Diff and Paging

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-007/1 | NUL-byte binary file pair auto-routes to `"hex"` mode with byte-level diff spans while preserving `_file_result.status == "binary"` | `test_v22_inc3_ui.py::test_binary_nul_file_auto_routes_to_hex_preserving_result` | full |
| R-CMPU-007/2 | Oversized ASCII file pair (`> max_text_bytes`) auto-routes to `"hex"` mode with bounded 64 KB window while preserving `_file_result.status == "oversized"` | `test_v22_inc3_ui.py::test_oversized_text_file_auto_routes_to_hex_preserving_result` | full |
| R-CMPU-007/3 | `h` toggles an open text diff manually into `"hex"` mode and back to `"split"` text diff | `test_v22_inc3_ui.py::test_h_toggles_text_and_hex_diff_manually` | full |
| R-CMPU-007/4 | Exact 128 KB (`2 * 64 KB`) binary pair: `PgDn` loads `0x10000`, second `PgDn` clamps at `0x10000` without empty window, `PgUp` returns and clamps at `0x0` | `test_v22_inc3_ui.py::test_hex_64kb_pgdn_pgup_paging_and_exact_multiple_clamp` | full |
| R-CMPU-007/5 | Hex Diff renders with `cell_len <= content_w` across widths `150`, `120` (preserving 16-char ASCII projections), `100`, and `80` | `test_v22_inc3_ui.py::test_hex_diff_zero_overflow_across_widths_and_120_ascii` | full |

## Hunk Navigation and Binary Diff Offset Jumping

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-008/1 | `]` and `[` step forward and backward across 3 separated hunks in both `"split"` and `"unified"` modes, keeping `cursor_row` visible and within active index bounds | `test_v22_inc3_ui.py::test_bracket_hunk_stepping_in_split_and_unified_modes` | full |
| R-CMPU-008/2 | `]` and `[` on an identical zero-hunk file display a boundary notice cleanly without raising index errors | `test_v22_inc3_ui.py::test_zero_hunk_identical_file_boundary_notice` | full |
| R-CMPU-008/3 | Hex mode with differing row `0x0` and next diff at `0x20000`: `]` scans from `0x10` (`cur_row_offset + 16`) landing at `0x20000`, and `[` jumps back exclusively to `0x0` | `test_v22_inc3_ui.py::test_hex_next_prev_diff_jump_past_first_row_and_back` | full |
| R-CMPU-008/4 | Hex mode with identical remaining bytes after `0x20000` (and before `0x0`): `]` and `[` surface a boundary notice cleanly without crashing | `test_v22_inc3_ui.py::test_hex_identical_tail_boundary_notice` | full |
| R-CMPU-008/5 | `CompareFileDiffView.jump_to_row(45)` at viewport height 24 scrolls row 45 into `[scroll_y, scroll_y + visible_row_count())` and clamps out-of-range indices | `test_v22_inc3_ui.py::test_file_diff_view_jump_to_row_clamping_unit` | partial |

## Shell Discoverability Cues and Post-Edit Rescan

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-CMPU-014/1 | Marking 2 items shows `C` + `Cmp` alongside `Copy`/`Move`/`Zip` in `#key-legend` with `cell_len <= content_w` at widths `80`, `112` (dual), `120`, and `148` | `test_v22_inc3_ui.py::test_two_marked_key_legend_cmp_cue_zero_overflow` | full |
| R-CMPU-014/2 | `#top-bar` keeps exact 2 `_action_spans` (`+Dir N`, `↻ r`) unchanged across unmarked, 2-marked, and Dual Split states | `test_v22_inc3_ui.py::test_top_bar_preserves_exact_two_action_spans` | full |
| R-CMPU-014/3 | `FolioCommands` surfaces the Compare command entry when searched in the command palette | `test_v22_inc3_ui.py::test_folio_commands_exposes_compare` | full |
| R-CMPU-014/4 | Closing `CompareScreen` with `modified=True` invokes `action_rescan(force=True)`, while closing with `modified=False` does not | `test_v22_inc3_ui.py::test_compare_close_rescan_only_when_modified_true` | partial |
