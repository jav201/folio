# Code-Wire extractor report

- Marks found: 65
- Graph nodes parsed: 66
- Real calls between marked nodes: 159
- Findings: 124 (124 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 512
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 1 |
| Input in graph, not a parameter in code | 16 |
| Parameter in code, not an input in graph | 19 |
| Input type mismatch | 7 |
| Default value mismatch | 39 |
| Output type mismatch | 41 |
| Return unannotated in code (cannot compare) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `DossierInspector._build_explorer_text` | `DossierInspector._append_preview_body` | src/folio/widgets.py:2449 |
| `DossierInspector._build_text` | `DossierInspector._append_preview_body` | src/folio/widgets.py:2559 |
| `FolioApp._clipboard_shortcut_blocked` | `FolioApp._is_bash_focused` | src/folio/app.py:2807 |
| `FolioApp._preview_for_path` | `read_file_preview` | src/folio/app.py:5493, src/folio/app.py:5505 |
| `FolioApp._prune_expanded_for_current_root` | `FolioApp._save_expanded_state` | src/folio/app.py:3044 |
| `FolioApp._prune_expanded_for_current_root` | `_is_descendant_path_key` | src/folio/app.py:3041, src/folio/app.py:500 |
| `FolioApp._restore_expanded_state` | `_is_descendant_path_key` | src/folio/app.py:3013, src/folio/app.py:3014, src/folio/app.py:3017, src/folio/app.py:3021, src/folio/app.py:500 |
| `FolioApp._save_expanded_state` | `_is_descendant_path_key` | src/folio/app.py:500 |
| `FolioApp._scan_single_dir_metadata` | `is_denied_error` | src/folio/app.py:1799, src/folio/app.py:1830, src/folio/app.py:1840 |
| `FolioApp._scan_single_dir_metadata` | `is_link_reparse_stat` | src/folio/app.py:1850 |
| `FolioApp._scan_single_dir_metadata` | `is_safe_traversable_dir_stat` | src/folio/app.py:1789, src/folio/app.py:1854 |
| `FolioApp._scan_single_dir_metadata` | `safe_stat` | src/folio/app.py:1788, src/folio/app.py:1844 |
| `FolioApp._scan_single_dir_metadata` | `strip_local_extended_prefix` | src/folio/app.py:1801 |
| `FolioApp._spawn_explorer_preview_worker` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp._spawn_explorer_preview_worker` | `_probe_local_regular_file` | src/folio/app.py:5676 |
| `FolioApp._spawn_explorer_preview_worker` | `read_file_preview` | src/folio/app.py:5701, src/folio/app.py:5713 |
| `FolioApp._stage_file_clipboard` | `FolioApp._collect_transfer_sources` | src/folio/app.py:7578 |
| `FolioApp._stage_file_clipboard` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp._stage_file_clipboard` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp._stage_file_clipboard` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp._stage_file_clipboard` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp._stage_file_clipboard` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.action_copy_op` | `FolioApp._clipboard_shortcut_blocked` | src/folio/app.py:7648 |
| `FolioApp.action_copy_op` | `FolioApp._stage_file_clipboard` | src/folio/app.py:7650 |
| `FolioApp.action_cut_op` | `FolioApp._clipboard_shortcut_blocked` | src/folio/app.py:7654 |
| `FolioApp.action_cut_op` | `FolioApp._stage_file_clipboard` | src/folio/app.py:7656 |
| `FolioApp.action_escape_back` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.action_escape_back` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.action_escape_back` | `FolioApp.clear_file_clipboard` | src/folio/app.py:6859, src/folio/app.py:6907 |
| `FolioApp.action_escape_back` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.action_escape_back` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.action_escape_back` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.action_move_op` | `FolioApp.action_cut_op` | src/folio/app.py:7660 |
| `FolioApp.action_paste_op` | `FolioApp._active_paste_destination` | src/folio/app.py:7678 |
| `FolioApp.action_paste_op` | `FolioApp._clipboard_shortcut_blocked` | src/folio/app.py:7664 |
| `FolioApp.action_paste_op` | `plan_transfer` | src/folio/app.py:7681 |
| `FolioApp.action_paste_op` | `safe_stat` | src/folio/fileops.py:150 |
| `FolioApp.action_plugin_inspect` | `_probe_local_regular_file` | src/folio/app.py:7226 |
| `FolioApp.action_toggle_explorer` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.action_toggle_explorer` | `FolioApp._save_expanded_state` | src/folio/app.py:5343 |
| `FolioApp.action_toggle_explorer` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.action_toggle_explorer` | `FolioApp.load_folder` | src/folio/app.py:5384 |
| `FolioApp.action_toggle_explorer` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.action_toggle_explorer` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.action_toggle_explorer` | `capture_dir_snapshot` | src/folio/fs_watch.py:436 |
| `FolioApp.action_toggle_explorer` | `probe_dir_access` | src/folio/explorer.py:392, src/folio/explorer.py:465, src/folio/places.py:1686, src/folio/places.py:1692 |
| `FolioApp.action_toggle_explorer` | `safe_is_dir` | src/folio/app.py:4066, src/folio/app.py:4069, src/folio/app.py:4072, src/folio/app.py:4323, src/folio/app.py:5383 |
| `FolioApp.action_toggle_explorer` | `safe_stat` | src/folio/places.py:1678 |
| `FolioApp.clear_file_clipboard` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.clear_file_clipboard` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.clear_file_clipboard` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.clear_file_clipboard` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.clear_file_clipboard` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.load_folder` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.load_folder` | `FolioApp._restore_expanded_state` | src/folio/app.py:3096 |
| `FolioApp.load_folder` | `FolioApp._save_expanded_state` | src/folio/app.py:3074 |
| `FolioApp.load_folder` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.load_folder` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.load_folder` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.load_folder` | `capture_dir_snapshot` | src/folio/fs_watch.py:436 |
| `FolioApp.load_folder` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:3050 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:3077 |
| `FolioApp.on_key` | `FolioApp._is_bash_focused` | src/folio/app.py:2826 |
| `FolioApp.on_key` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.on_key` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.on_key` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.on_key` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.on_key` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.on_paste_finished_message` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.on_paste_finished_message` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.on_paste_finished_message` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.on_paste_finished_message` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.on_paste_finished_message` | `capture_dir_snapshot` | src/folio/fs_watch.py:436 |
| `FolioApp.on_paste_finished_message` | `probe_dir_access` | src/folio/app.py:3490, src/folio/explorer.py:392, src/folio/explorer.py:465, src/folio/places.py:1473, src/folio/places.py:1686, src/folio/places.py:1692, src/folio/places.py:416, src/folio/places.py:784, src/folio/places.py:839 |
| `FolioApp.on_paste_finished_message` | `safe_is_dir` | src/folio/app.py:3481, src/folio/app.py:3536, src/folio/app.py:3538, src/folio/app.py:4323, src/folio/app.py:5101, src/folio/app.py:5228, src/folio/explorer.py:575, src/folio/places.py:1473, src/folio/places.py:742, src/folio/places.py:784, src/folio/places.py:839, src/folio/search.py:1938 |
| `FolioApp.on_paste_finished_message` | `safe_stat` | src/folio/places.py:1678, src/folio/places.py:398, src/folio/places.py:414, src/folio/places.py:417 |
| `FolioApp.on_scan_message` | `FolioApp._preview_for_path` | src/folio/app.py:5539 |
| `FolioApp.on_scan_message` | `FolioApp._prune_expanded_for_current_root` | src/folio/app.py:3161 |
| `FolioApp.on_scan_message` | `FolioApp._save_expanded_state` | src/folio/app.py:3230 |
| `FolioApp.on_scan_message` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5849, src/folio/app.py:5937 |
| `FolioApp.on_scan_message` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `FolioApp.on_scan_message` | `_is_descendant_path_key` | src/folio/app.py:3174, src/folio/app.py:3181, src/folio/app.py:3199, src/folio/app.py:3217 |
| `FolioApp.on_scan_message` | `_probe_local_regular_file` | src/folio/app.py:2923, src/folio/app.py:2951, src/folio/app.py:5856 |
| `FolioApp.on_scan_message` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioCommands._items` | `FolioApp.action_copy_op` | src/folio/app.py:911 |
| `FolioCommands._items` | `FolioApp.action_cut_op` | src/folio/app.py:916 |
| `FolioCommands._items` | `FolioApp.action_paste_op` | src/folio/app.py:925 |
| `FolioCommands._items` | `FolioApp.action_plugin_inspect` | src/folio/app.py:834, src/folio/app.py:854 |
| `FolioCommands._items` | `FolioApp.clear_file_clipboard` | src/folio/app.py:934 |
| `FolioCommands._items` | `_probe_local_regular_file` | src/folio/app.py:824 |
| `MetadataScanner._open_scandir` | `is_denied_error` | src/folio/scanner.py:126 |
| `MetadataScanner._open_scandir` | `strip_local_extended_prefix` | src/folio/scanner.py:128 |
| `MetadataScanner._read_directory` | `MetadataScanner._open_scandir` | src/folio/scanner.py:149 |
| `MetadataScanner._read_directory` | `is_denied_error` | src/folio/scanner.py:166, src/folio/scanner.py:176, src/folio/scanner.py:228 |
| `MetadataScanner._read_directory` | `is_link_reparse_stat` | src/folio/scanner.py:186 |
| `MetadataScanner._read_directory` | `is_safe_traversable_dir_stat` | src/folio/scanner.py:190 |
| `MetadataScanner._read_directory` | `safe_stat` | src/folio/scanner.py:180 |
| `_classify_compare_target` | `is_link_reparse_stat` | src/folio/app.py:716 |
| `_classify_compare_target` | `safe_stat` | src/folio/app.py:715 |
| `_is_safe_zip_member` | `is_link_reparse_stat` | src/folio/fileops.py:849 |
| `_is_safe_zip_member` | `safe_stat` | src/folio/fileops.py:848 |
| `_open_regular_file` | `is_denied_error` | src/folio/compare_folder.py:835, src/folio/compare_folder.py:855 |
| `_open_regular_file` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:842 |
| `_open_regular_file` | `strip_local_extended_prefix` | src/folio/compare_folder.py:837, src/folio/compare_folder.py:859 |
| `_probe_local_regular_file` | `is_link_reparse_stat` | src/folio/app.py:526 |
| `_probe_local_regular_file` | `is_unhydrated_cloud_stat` | src/folio/app.py:535 |
| `_probe_local_regular_file` | `safe_stat` | src/folio/app.py:523 |
| `_read_zip_preview` | `is_denied_error` | src/folio/preview.py:120 |
| `_read_zip_preview` | `strip_local_extended_prefix` | src/folio/preview.py:122 |
| `_validate_root_dir` | `is_denied_error` | src/folio/compare_folder.py:453 |
| `_validate_root_dir` | `strip_local_extended_prefix` | src/folio/compare_folder.py:455 |
| `_walk_tree_entries` | `is_denied_error` | src/folio/compare_folder.py:595 |
| `_walk_tree_entries` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:667 |
| `_walk_tree_entries` | `strip_local_extended_prefix` | src/folio/compare_folder.py:597 |
| `capture_dir_snapshot` | `is_denied_error` | src/folio/fs_watch.py:366 |
| `capture_dir_snapshot` | `safe_stat` | src/folio/fs_watch.py:343 |
| `capture_dir_snapshot` | `src/folio/fs_watch.py:_is_reparse_point` | src/folio/fs_watch.py:308, src/folio/fs_watch.py:348 |
| `capture_dir_snapshot` | `strip_local_extended_prefix` | src/folio/fs_watch.py:368 |
| `execute_extract` | `_is_safe_zip_member` | src/folio/fileops.py:1071 |
| `execute_extract` | `is_denied_error` | src/folio/fileops.py:869 |
| `execute_extract` | `safe_stat` | src/folio/fileops.py:150 |
| `execute_extract` | `strip_local_extended_prefix` | src/folio/fileops.py:871 |
| `is_link_reparse_stat` | `is_cloud_reparse_tag` | src/folio/fs_safe.py:93 |
| `is_safe_traversable_dir_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:126 |
| `is_unhydrated_cloud_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:100 |
| `plan_extract` | `_is_safe_zip_member` | src/folio/fileops.py:1002, src/folio/fileops.py:1010 |
| `plan_extract` | `is_denied_error` | src/folio/fileops.py:869, src/folio/fileops.py:910, src/folio/fileops.py:948 |
| `plan_extract` | `is_link_reparse_stat` | src/folio/fileops.py:962 |
| `plan_extract` | `probe_dir_access` | src/folio/fileops.py:968, src/folio/fileops.py:979 |
| `plan_extract` | `safe_exists` | src/folio/fileops.py:898, src/folio/fileops.py:964, src/folio/fileops.py:977 |
| `plan_extract` | `safe_is_dir` | src/folio/fileops.py:966, src/folio/fileops.py:977 |
| `plan_extract` | `safe_stat` | src/folio/fileops.py:900 |
| `plan_extract` | `strip_local_extended_prefix` | src/folio/fileops.py:871, src/folio/fileops.py:912, src/folio/fileops.py:920, src/folio/fileops.py:950 |
| `plan_transfer` | `is_link_reparse_stat` | src/folio/fileops.py:182, src/folio/fileops.py:226 |
| `plan_transfer` | `probe_dir_access` | src/folio/fileops.py:188, src/folio/fileops.py:253 |
| `plan_transfer` | `safe_exists` | src/folio/fileops.py:184 |
| `plan_transfer` | `safe_is_dir` | src/folio/fileops.py:186 |
| `plan_transfer` | `safe_stat` | src/folio/fileops.py:105, src/folio/fileops.py:119, src/folio/fileops.py:150, src/folio/fileops.py:179, src/folio/fileops.py:217, src/folio/fileops.py:279 |
| `plan_zip` | `is_link_reparse_stat` | src/folio/fileops.py:647, src/folio/fileops.py:681 |
| `plan_zip` | `probe_dir_access` | src/folio/fileops.py:653, src/folio/fileops.py:693 |
| `plan_zip` | `safe_exists` | src/folio/fileops.py:649 |
| `plan_zip` | `safe_is_dir` | src/folio/fileops.py:651 |
| `plan_zip` | `safe_stat` | src/folio/fileops.py:105, src/folio/fileops.py:119, src/folio/fileops.py:150, src/folio/fileops.py:644, src/folio/fileops.py:674, src/folio/fileops.py:704 |
| `probe_dir_access` | `is_denied_error` | src/folio/fs_safe.py:449 |
| `probe_dir_access` | `strip_local_extended_prefix` | src/folio/fs_safe.py:451 |
| `read_file_preview` | `_read_zip_preview` | src/folio/preview.py:261 |
| `read_file_preview` | `is_denied_error` | src/folio/preview.py:200, src/folio/preview.py:211, src/folio/preview.py:231, src/folio/preview.py:268 |
| `read_file_preview` | `is_link_reparse_stat` | src/folio/preview.py:215 |
| `read_file_preview` | `is_unhydrated_cloud_stat` | src/folio/preview.py:218 |
| `read_file_preview` | `strip_local_extended_prefix` | src/folio/preview.py:202, src/folio/preview.py:233 |
| `safe_exists` | `is_denied_error` | src/folio/fs_safe.py:264 |
| `safe_exists` | `strip_local_extended_prefix` | src/folio/fs_safe.py:266 |
| `safe_is_dir` | `is_denied_error` | src/folio/fs_safe.py:235 |
| `safe_is_dir` | `strip_local_extended_prefix` | src/folio/fs_safe.py:237 |
| `safe_stat` | `is_denied_error` | src/folio/fs_safe.py:319 |
| `safe_stat` | `strip_local_extended_prefix` | src/folio/fs_safe.py:321 |
| `src/folio/compare_folder.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/compare_folder.py:209 |
| `src/folio/fs_watch.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/fs_watch.py:104 |

Top-level sites (no marked node above them):

- `DossierInspector._build_explorer_text`: src/folio/widgets.py:2095
- `DossierInspector._build_text`: src/folio/widgets.py:2066
- `FolioApp._scan_single_dir_metadata`: src/folio/app.py:2009
- `FolioApp.load_folder`: src/folio/app.py:1544, src/folio/app.py:2311, src/folio/app.py:2742, src/folio/app.py:2788, src/folio/app.py:3875, src/folio/app.py:5010, src/folio/app.py:6924, src/folio/app.py:6944, src/folio/app.py:6985, src/folio/app.py:7148
- `FolioCommands._items`: src/folio/app.py:953, src/folio/app.py:965
- `HelpModal._render_keymap`: src/folio/op_modals.py:333, src/folio/op_modals.py:336
- `KeyLegendBar.render`: .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:175, .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:200, .dev-flow-v2.4/inc-3/evidence/capture_live_vte.py:118, .dev-flow-v2.4/inc-3/evidence/capture_live_vte.py:119
- `MetadataScanner._read_directory`: src/folio/scanner.py:262
- `_classify_compare_target`: src/folio/app.py:740, src/folio/app.py:741, src/folio/app.py:751, src/folio/app.py:755
- `_open_regular_file`: src/folio/compare_export.py:417, src/folio/compare_file.py:1242, src/folio/compare_file.py:1243, src/folio/compare_file.py:1372, src/folio/compare_file.py:1373, src/folio/compare_file.py:1585, src/folio/compare_file.py:632, src/folio/compare_file.py:653, src/folio/compare_folder.py:1059, src/folio/compare_folder.py:1061, src/folio/compare_screen.py:582
- `_validate_root_dir`: src/folio/compare_folder.py:1392, src/folio/compare_folder.py:1409
- `_walk_tree_entries`: src/folio/compare_folder.py:1529, src/folio/compare_folder.py:1543, src/folio/compare_folder.py:1565 (ref), src/folio/compare_folder.py:1573 (ref)
- `execute_extract`: src/folio/op_modals.py:1349
- `plan_extract`: src/folio/op_modals.py:1252
- `plan_transfer`: src/folio/op_modals.py:472
- `plan_zip`: src/folio/op_modals.py:1065
- `probe_dir_access`: src/folio/app.py:2284, src/folio/app.py:2387, src/folio/app.py:2768, src/folio/bookmarks.py:618, src/folio/fs_safe.py:542 (ref), src/folio/op_modals.py:2103, src/folio/places.py:346
- `safe_is_dir`: src/folio/app.py:1574, src/folio/app.py:1580, src/folio/app.py:1932, src/folio/app.py:1963, src/folio/app.py:2273, src/folio/app.py:2380, src/folio/app.py:2704, src/folio/app.py:2754, src/folio/app.py:3446, src/folio/app.py:3449, src/folio/app.py:3454, src/folio/app.py:3457, src/folio/app.py:3467, src/folio/app.py:3471, src/folio/app.py:3473, src/folio/app.py:4549, src/folio/app.py:4561, src/folio/app.py:4604, src/folio/app.py:5001, src/folio/app.py:7135, src/folio/app.py:7344, src/folio/app.py:7460, src/folio/app.py:7464, src/folio/app.py:7468, src/folio/app.py:7471, src/folio/app.py:793, src/folio/app.py:8522, src/folio/app.py:8607, src/folio/app.py:8611, src/folio/bash_runner.py:517, src/folio/bash_runner.py:657, src/folio/bookmarks.py:616, src/folio/fileops.py:471, src/folio/fileops.py:494, src/folio/op_modals.py:2092, src/folio/places.py:1733, src/folio/places.py:1792, src/folio/places.py:346, src/folio/widgets.py:214
- `safe_stat`: src/folio/app.py:8007, src/folio/fileops.py:1170, src/folio/fileops.py:1175, src/folio/fileops.py:1206, src/folio/fileops.py:1233, src/folio/fileops.py:446, src/folio/fileops.py:457, src/folio/fileops.py:478, src/folio/fileops.py:501, src/folio/op_modals.py:2087, src/folio/op_modals.py:2184
- `src/folio/compare_folder.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832
- `src/folio/fs_watch.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832

## Graph node without mark (no code yet)

- `src/folio/app.py` — `PasteFinishedMessage`

## Input in graph, not a parameter in code

- `src/folio/compare_folder.py:397` — graph input `raw_root` not a parameter of `_validate_root_dir`
- `src/folio/compare_folder.py:397` — graph input `side_label` not a parameter of `_validate_root_dir`
- `src/folio/fileops.py:155` — graph input `sources` not a parameter of `plan_transfer`
- `src/folio/fileops.py:622` — graph input `sources` not a parameter of `plan_zip`
- `src/folio/fileops.py:1034` — graph input `progress` not a parameter of `execute_extract`
- `src/folio/fileops.py:1034` — graph input `cancel` not a parameter of `execute_extract`
- `src/folio/app.py:7203` — graph input `from_palette` not a parameter of `FolioApp.action_plugin_inspect`
- `src/folio/app.py:5478` — graph input `tall` not a parameter of `FolioApp._preview_for_path`
- `src/folio/app.py:5478` — graph input `hex_w` not a parameter of `FolioApp._preview_for_path`
- `src/folio/app.py:5624` — graph input `width` not a parameter of `FolioApp._spawn_explorer_preview_worker`
- `src/folio/app.py:5624` — graph input `hex_w` not a parameter of `FolioApp._spawn_explorer_preview_worker`
- `src/folio/widgets.py:2452` — graph input `w` not a parameter of `DossierInspector._build_text`
- `src/folio/widgets.py:2452` — graph input `big` not a parameter of `DossierInspector._build_text`
- `src/folio/widgets.py:2327` — graph input `entry` not a parameter of `DossierInspector._build_explorer_text`
- `src/folio/widgets.py:2327` — graph input `w` not a parameter of `DossierInspector._build_explorer_text`
- `src/folio/widgets.py:2327` — graph input `big` not a parameter of `DossierInspector._build_explorer_text`

## Parameter in code, not an input in graph

- `src/folio/compare_folder.py:397` — parameter `path: str | Path` not in graph
- `src/folio/compare_folder.py:397` — parameter `is_remote_fn: Callable[[str | Path], bool] | None` not in graph
- `src/folio/fileops.py:155` — parameter `source_paths: Sequence[str]` not in graph
- `src/folio/fileops.py:622` — parameter `source_paths: Sequence[str]` not in graph
- `src/folio/fileops.py:1034` — parameter `cancel_event: threading.Event | None` not in graph
- `src/folio/fileops.py:1034` — parameter `on_progress: Callable[[int, int, str], None] | None` not in graph
- `src/folio/app.py:7203` — parameter `allow_input_focus: bool` not in graph
- `src/folio/app.py:5624` — parameter `gen: int` not in graph
- `src/folio/app.py:5624` — parameter `is_dir: bool` not in graph
- `src/folio/widgets.py:2327` — parameter `name: str` not in graph
- `src/folio/widgets.py:2327` — parameter `path: str` not in graph
- `src/folio/widgets.py:2327` — parameter `is_dir: bool` not in graph
- `src/folio/widgets.py:2327` — parameter `size: int | None` not in graph
- `src/folio/widgets.py:2327` — parameter `modified: float | None` not in graph
- `src/folio/widgets.py:2327` — parameter `filetype: str` not in graph
- `src/folio/widgets.py:2327` — parameter `pinned_group: str` not in graph
- `src/folio/widgets.py:2327` — parameter `listing: DirListing | None` not in graph
- `src/folio/widgets.py:2327` — parameter `pending: bool` not in graph
- `src/folio/widgets.py:2327` — parameter `is_finder: bool` not in graph

## Input type mismatch

- `src/folio/fs_safe.py:406` — `scandir_fn`: graph `Optional[Callable]` vs code `Callable[[str], object] | None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_folder.py:487` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:487` — `on_discover`: graph `Optional[Callable]` vs code `Callable[[int], None] | None`
- `src/folio/widgets.py:2452` — `entry`: graph `Entry` vs code `Entry | None`
- `src/folio/op_modals.py:205` — `sections`: graph `Optional[Sequence]` vs code `Sequence[tuple[str, str, Sequence[tuple[str, str, str]]]]`
- `src/folio/op_modals.py:205` — `alias_map`: graph `Optional[Mapping[str,str]]` vs code `Mapping[str, str]`

## Default value mismatch

- `src/folio/fs_safe.py:302` — `follow_symlinks`: graph no default vs code default `False`
- `src/folio/fs_safe.py:406` — `scandir_fn`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `max_entries`: graph no default vs code default `DEFAULT_WATCH_MAX_ENTRIES`
- `src/folio/fs_watch.py:318` — `health_cache`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/compare_folder.py:487` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_folder.py:487` — `on_discover`: graph no default vs code default `None`
- `src/folio/preview.py:104` — `max_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:104` — `max_line_len`: graph no default vs code default `MAX_LINE_LEN`
- `src/folio/preview.py:172` — `is_link`: graph no default vs code default `False`
- `src/folio/preview.py:172` — `max_head_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:172` — `max_tail_lines`: graph no default vs code default `MAX_TAIL_LINES`
- `src/folio/preview.py:172` — `hex_bytes`: graph no default vs code default `HEX_BYTES`
- `src/folio/preview.py:172` — `hex_width`: graph no default vs code default `8`
- `src/folio/preview.py:172` — `max_strings`: graph no default vs code default `6`
- `src/folio/preview.py:172` — `max_zip_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:172` — `max_line_len`: graph no default vs code default `MAX_LINE_LEN`
- `src/folio/fileops.py:830` — `is_dir`: graph no default vs code default `False`
- `src/folio/fileops.py:155` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/fileops.py:622` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/fileops.py:877` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/app.py:507` — `is_dir`: graph no default vs code default `False`
- `src/folio/app.py:507` — `is_link`: graph no default vs code default `False`
- `src/folio/app.py:7203` — `plugin_id`: graph no default vs code default `None`
- `src/folio/app.py:5478` — `is_link`: graph no default vs code default `False`
- `src/folio/app.py:2801` — `allow_input_focus`: graph no default vs code default `False`
- `src/folio/app.py:7563` — `announce`: graph no default vs code default `True`
- `src/folio/app.py:7646` — `allow_input_focus`: graph no default vs code default `False`
- `src/folio/app.py:7652` — `allow_input_focus`: graph no default vs code default `False`
- `src/folio/app.py:7658` — `allow_input_focus`: graph no default vs code default `False`
- `src/folio/app.py:7662` — `allow_input_focus`: graph no default vs code default `False`
- `src/folio/widgets.py:2452` — `plugin_dossier`: graph no default vs code default `None`
- `src/folio/widgets.py:2452` — `plugin_match`: graph no default vs code default `None`
- `src/folio/widgets.py:2327` — `pane_badge`: graph no default vs code default `''`
- `src/folio/widgets.py:2327` — `plugin_dossier`: graph no default vs code default `None`
- `src/folio/widgets.py:2327` — `plugin_match`: graph no default vs code default `None`
- `src/folio/op_modals.py:205` — `action_owners`: graph no default vs code default `None`
- `src/folio/op_modals.py:205` — `sections`: graph no default vs code default `KEYMAP_SECTIONS`
- `src/folio/op_modals.py:205` — `alias_map`: graph no default vs code default `KEYMAP_ALIAS_ACTIONS`

## Output type mismatch

- `src/folio/fs_safe.py:400` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:52` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:63` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:97` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:118` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:129` — graph `None` vs code `str | None`
- `src/folio/fs_safe.py:217` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:246` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:302` — graph `None` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:406` — graph `None` vs code `AccessState`
- `src/folio/scanner.py:133` — graph `None` vs code `tuple[DirectoryMetadata, list[str]]`
- `src/folio/fs_watch.py:102` — graph `None` vs code `bool`
- `src/folio/fs_watch.py:318` — graph `None` vs code `DirectoryWatchSnapshot`
- `src/folio/compare_folder.py:207` — graph `None` vs code `bool`
- `src/folio/compare_folder.py:397` — graph `None` vs code `tuple[str | None, bool, str | None]`
- `src/folio/compare_folder.py:487` — graph `None` vs code `tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]`
- `src/folio/compare_folder.py:818` — graph `None` vs code `tuple[BinaryIO, os.stat_result]`
- `src/folio/preview.py:104` — graph `None` vs code `FilePreview`
- `src/folio/preview.py:172` — graph `None` vs code `FilePreview`
- `src/folio/fileops.py:830` — graph `None` vs code `tuple[bool, Path]`
- `src/folio/fileops.py:155` — graph `None` vs code `OperationPlan`
- `src/folio/fileops.py:622` — graph `None` vs code `ZipPlan`
- `src/folio/fileops.py:877` — graph `None` vs code `ExtractPlan`
- `src/folio/fileops.py:1034` — graph `None` vs code `ExtractOutcome`
- `src/folio/app.py:507` — graph `None` vs code `Literal['ok', 'empty', 'dir', 'link', 'remote', 'nonregular', 'cloud']`
- `src/folio/app.py:709` — graph `None` vs code `str | None`
- `src/folio/app.py:1783` — graph `None` vs code `DirectoryMetadata | None`
- `src/folio/app.py:5478` — graph `None` vs code `FilePreview`
- `src/folio/app.py:464` — graph `None` vs code `bool`
- `src/folio/app.py:2993` — graph `None` vs code `set[str]`
- `src/folio/app.py:2792` — graph `None` vs code `bool`
- `src/folio/app.py:2801` — graph `None` vs code `bool`
- `src/folio/app.py:7478` — graph `None` vs code `tuple[str, ...]`
- `src/folio/app.py:7534` — graph `None` vs code `str`
- `src/folio/app.py:7563` — graph `None` vs code `int`
- `src/folio/app.py:7576` — graph `None` vs code `bool`
- `src/folio/app.py:817` — graph `None` vs code `list[tuple[str, str, object]]`
- `src/folio/widgets.py:705` — graph `None` vs code `Text`
- `src/folio/widgets.py:2452` — graph `None` vs code `Text`
- `src/folio/widgets.py:2327` — graph `None` vs code `Text`
- `src/folio/op_modals.py:205` — graph `None` vs code `tuple[tuple[str, ...], tuple[str, ...]]`

## Return unannotated in code (cannot compare)

- `src/folio/scanner.py:119` — graph `None`, no return annotation
