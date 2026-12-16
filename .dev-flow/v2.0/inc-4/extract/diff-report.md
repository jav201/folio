# Code-Wire extractor report

- Marks found: 82
- Graph nodes parsed: 82
- Real calls between marked nodes: 180
- Findings: 84 (83 drift, 1 info)
- Ambiguous call resolutions (a name matched several defs): 354
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Parameter in code, not an input in graph | 12 |
| Input type mismatch | 65 |
| Default value mismatch | 2 |
| Output type mismatch | 4 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:380 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:383 |
| `BookmarkStore.relink_path` | `probe_dir_access` | src/folio/bookmarks.py:624 |
| `BookmarkStore.relink_path` | `safe_is_dir` | src/folio/bookmarks.py:622 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `FolioApp._dispatch_pane_b_access_probe` | `probe_folder_access_map` | src/folio/app.py:1528 |
| `FolioApp._dispatch_pin_health_refresh` | `probe_folder_access_map` | src/folio/app.py:935 |
| `FolioApp._dispatch_places_refresh` | `discover_places` | src/folio/app.py:1017 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:2267 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:2224 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:2457 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2407 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2183, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:1991, src/folio/app.py:2422, src/folio/app.py:2433 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:2412 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:2411 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:873, src/folio/app.py:879 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:874, src/folio/app.py:880 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:1638, src/folio/app.py:1641, src/folio/app.py:1646, src/folio/app.py:1649, src/folio/app.py:1659, src/folio/app.py:1663, src/folio/app.py:1665 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:1642 |
| `FolioApp.action_nav_back` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.action_nav_back` | `FolioApp._explorer_load_dir` | src/folio/app.py:1156 |
| `FolioApp.action_nav_back` | `FolioApp.load_folder` | src/folio/app.py:1161 |
| `FolioApp.action_nav_back` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1151 |
| `FolioApp.action_nav_back` | `is_network_path` | src/folio/app.py:1115 |
| `FolioApp.action_nav_back` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.action_nav_back` | `probe_dir_access` | src/folio/app.py:1136 |
| `FolioApp.action_nav_back` | `safe_is_dir` | src/folio/app.py:1125 |
| `FolioApp.action_nav_back` | `safe_resolve` | src/folio/app.py:1130 |
| `FolioApp.action_nav_forward` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.action_nav_forward` | `FolioApp._explorer_load_dir` | src/folio/app.py:1156 |
| `FolioApp.action_nav_forward` | `FolioApp.load_folder` | src/folio/app.py:1161 |
| `FolioApp.action_nav_forward` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1151 |
| `FolioApp.action_nav_forward` | `is_network_path` | src/folio/app.py:1115 |
| `FolioApp.action_nav_forward` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.action_nav_forward` | `probe_dir_access` | src/folio/app.py:1136 |
| `FolioApp.action_nav_forward` | `safe_is_dir` | src/folio/app.py:1125 |
| `FolioApp.action_nav_forward` | `safe_resolve` | src/folio/app.py:1130 |
| `FolioApp.action_path_jump` | `BookmarkStore.all_roots_by_frecency` | src/folio/app.py:1213 |
| `FolioApp.action_path_jump` | `detect_clipboard_path` | src/folio/app.py:1216 |
| `FolioApp.action_path_jump` | `read_clipboard_text` | src/folio/app.py:1188 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2638, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:2680 |
| `FolioApp.explorer_drill_in` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:2669 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2407 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2183, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.explorer_move_center` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:2585, src/folio/app.py:2594 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3021 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:3046 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:3038 |
| `FolioApp.explorer_select_all` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.explorer_select_all` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:2622 |
| `FolioApp.explorer_select_parent_path` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:2617 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2407 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2183, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.explorer_toggle_mark` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.load_folder` | `BookmarkStore.group_for_path` | src/folio/app.py:1386 |
| `FolioApp.load_folder` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.load_folder` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:1327 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:1330 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:1348 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2407 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2183, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.on_explorer_access_probe_message` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:2183, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.on_explorer_right_listing_message` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.on_pane_b_access_probe_message` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.on_places_discovered_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.on_places_discovered_message` | `is_network_path` | src/folio/app.py:1042 |
| `FolioApp.on_places_discovered_message` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_load_dir` | src/folio/app.py:2631 |
| `FolioApp.open_drive_anchor` | `FolioApp.load_folder` | src/folio/app.py:1293 |
| `FolioApp.open_drive_anchor` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1285 |
| `FolioApp.open_drive_anchor` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.open_drive_anchor` | `probe_dir_access` | src/folio/app.py:1273 |
| `FolioApp.open_drive_anchor` | `safe_is_dir` | src/folio/app.py:1259, src/folio/app.py:2627 |
| `FolioApp.open_drive_anchor` | `safe_resolve` | src/folio/app.py:1268 |
| `FolioApp.pane_b_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.pane_b_drill_in` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1794 |
| `FolioApp.pane_b_drill_in` | `list_directory_split` | src/folio/app.py:1991 |
| `FolioApp.pane_b_load_dir` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:1719 |
| `FolioApp.pane_b_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:1699, src/folio/app.py:1991 |
| `FolioApp.pane_b_load_dir` | `probe_dir_access` | src/folio/app.py:1683 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:1674 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:1678 |
| `FolioApp.pane_b_select_all` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2148, src/folio/app.py:3398, src/folio/app.py:3753 |
| `FolioApp.pane_b_select_all` | `list_directory_split` | src/folio/app.py:1991 |
| `MillerCurrentPane.on_click` | `FolioApp.explorer_drill_in` | src/folio/explorer_widgets.py:368 |
| `MillerCurrentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerCurrentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `MillerParentPane.on_click` | `FolioApp.explorer_select_parent_path` | src/folio/explorer_widgets.py:144 |
| `MillerParentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerParentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `PathHealthCache.get_or_probe` | `probe_dir_access` | src/folio/fs_safe.py:340 (ref) |
| `PathJumpModal._rebuild_options` | `complete_path_prefix` | src/folio/op_modals.py:1713 |
| `PathJumpModal._submit_path` | `is_network_path` | src/folio/op_modals.py:1800, src/folio/op_modals.py:1806, src/folio/op_modals.py:1825 |
| `PathJumpModal._submit_path` | `probe_dir_access` | src/folio/op_modals.py:1835 |
| `PathJumpModal._submit_path` | `safe_is_dir` | src/folio/op_modals.py:1824 |
| `PathJumpModal._submit_path` | `safe_resolve` | src/folio/op_modals.py:1821, src/folio/op_modals.py:1830 |
| `PathJumpModal._submit_path` | `safe_stat` | src/folio/op_modals.py:1819 |
| `PathJumpModal.action_jump_clipboard` | `PathJumpModal._submit_path` | src/folio/op_modals.py:1883 |
| `PathJumpModal.action_tab_complete` | `PathJumpModal._rebuild_options` | src/folio/op_modals.py:1877 |
| `PathJumpModal.action_tab_complete` | `complete_path_prefix` | src/folio/op_modals.py:1863 |
| `QuickDock.action_activate_item` | `safe_is_dir` | src/folio/widgets.py:176 |
| `QuickDock.on_click` | `FolioApp.open_drive_anchor` | src/folio/widgets.py:226, src/folio/widgets.py:231 |
| `QuickDock.on_click` | `QuickDock.action_activate_item` | src/folio/widgets.py:236 |
| `complete_path_prefix` | `is_network_path` | src/folio/places.py:149 |
| `complete_path_prefix` | `safe_is_dir` | src/folio/places.py:1737, src/folio/places.py:1796 |
| `complete_path_prefix` | `to_native_path` | src/folio/places.py:1799 |
| `detect_clipboard_path` | `is_network_path` | src/folio/places.py:149 |
| `detect_clipboard_path` | `probe_dir_access` | src/folio/places.py:1689, src/folio/places.py:1695 |
| `detect_clipboard_path` | `safe_resolve` | src/folio/places.py:1684 |
| `detect_clipboard_path` | `safe_stat` | src/folio/places.py:1681 |
| `discover_known_and_repo_places` | `is_network_path` | src/folio/places.py:149 |
| `discover_known_and_repo_places` | `probe_dir_access` | src/folio/places.py:347, src/folio/places.py:417 |
| `discover_known_and_repo_places` | `safe_is_dir` | src/folio/places.py:347 |
| `discover_known_and_repo_places` | `safe_stat` | src/folio/places.py:399, src/folio/places.py:415, src/folio/places.py:418 |
| `discover_known_and_repo_places` | `to_native_path` | src/folio/places.py:429 |
| `discover_places` | `discover_known_and_repo_places` | src/folio/places.py:1379 |
| `discover_places` | `discover_quick_access_places` | src/folio/places.py:1404 |
| `discover_places` | `discover_shell_history_places` | src/folio/places.py:1427 |
| `discover_places` | `discover_vscode_places` | src/folio/places.py:1415 |
| `discover_places` | `is_network_path` | src/folio/places.py:149 |
| `discover_places` | `probe_dir_access` | src/folio/places.py:1474 |
| `discover_places` | `safe_is_dir` | src/folio/places.py:1474 |
| `discover_quick_access_places` | `is_network_path` | src/folio/places.py:149 |
| `discover_quick_access_places` | `probe_dir_access` | src/folio/places.py:787, src/folio/places.py:842 |
| `discover_quick_access_places` | `safe_is_dir` | src/folio/places.py:745, src/folio/places.py:787, src/folio/places.py:842 |
| `discover_quick_access_places` | `to_native_path` | src/folio/places.py:746, src/folio/places.py:817 |
| `discover_shell_history_places` | `is_network_path` | src/folio/places.py:149 |
| `discover_shell_history_places` | `to_native_path` | src/folio/places.py:1072 |
| `discover_vscode_places` | `is_network_path` | src/folio/places.py:149 |
| `discover_vscode_places` | `to_native_path` | src/folio/places.py:1014 |
| `find_under_root` | `safe_is_dir` | src/folio/explorer.py:562 |
| `find_under_root` | `to_native_path` | src/folio/explorer.py:572, src/folio/explorer.py:640 |
| `list_directory_split` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:390 |
| `list_directory_split` | `probe_dir_access` | src/folio/explorer.py:392 |
| `list_directory_split` | `to_native_path` | src/folio/explorer.py:360 |
| `list_system_anchors` | `is_network_path` | src/folio/explorer.py:256 |
| `plan_extract` | `probe_dir_access` | src/folio/fileops.py:890, src/folio/fileops.py:901 |
| `plan_extract` | `safe_exists` | src/folio/fileops.py:852, src/folio/fileops.py:886, src/folio/fileops.py:899 |
| `plan_extract` | `safe_is_dir` | src/folio/fileops.py:888, src/folio/fileops.py:899 |
| `plan_extract` | `safe_stat` | src/folio/fileops.py:854 |
| `plan_extract` | `to_native_path` | src/folio/fileops.py:851, src/folio/fileops.py:874 |
| `plan_transfer` | `probe_dir_access` | src/folio/fileops.py:185, src/folio/fileops.py:232 |
| `plan_transfer` | `safe_exists` | src/folio/fileops.py:181 |
| `plan_transfer` | `safe_is_dir` | src/folio/fileops.py:183 |
| `plan_transfer` | `safe_stat` | src/folio/fileops.py:102, src/folio/fileops.py:116, src/folio/fileops.py:147, src/folio/fileops.py:176, src/folio/fileops.py:214, src/folio/fileops.py:258 |
| `plan_transfer` | `to_native_path` | src/folio/fileops.py:111 |
| `plan_zip` | `probe_dir_access` | src/folio/fileops.py:635, src/folio/fileops.py:669 |
| `plan_zip` | `safe_exists` | src/folio/fileops.py:631 |
| `plan_zip` | `safe_is_dir` | src/folio/fileops.py:633 |
| `plan_zip` | `safe_stat` | src/folio/fileops.py:102, src/folio/fileops.py:116, src/folio/fileops.py:147, src/folio/fileops.py:626, src/folio/fileops.py:656, src/folio/fileops.py:680 |
| `plan_zip` | `to_native_path` | src/folio/fileops.py:111 |
| `probe_dir_access` | `to_native_path` | src/folio/fs_safe.py:231 |
| `probe_folder_access_map` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:459 |
| `probe_folder_access_map` | `probe_dir_access` | src/folio/explorer.py:466 |
| `safe_create_file` | `safe_is_dir` | src/folio/fileops.py:476 |
| `safe_create_file` | `safe_stat` | src/folio/fileops.py:483 |
| `safe_create_file` | `to_native_path` | src/folio/fileops.py:480 |
| `safe_create_folder` | `safe_is_dir` | src/folio/fileops.py:452 |
| `safe_create_folder` | `safe_stat` | src/folio/fileops.py:459 |
| `safe_create_folder` | `to_native_path` | src/folio/fileops.py:456 |
| `safe_exists` | `to_native_path` | src/folio/fs_safe.py:101 |
| `safe_is_dir` | `to_native_path` | src/folio/fs_safe.py:86 |
| `safe_rename` | `safe_stat` | src/folio/fileops.py:426, src/folio/fileops.py:437 |
| `safe_rename` | `to_native_path` | src/folio/fileops.py:423, src/folio/fileops.py:430 |
| `safe_stat` | `to_native_path` | src/folio/fs_safe.py:143 |
| `send_to_trash` | `safe_resolve` | src/folio/fileops.py:1093 |
| `send_to_trash` | `safe_stat` | src/folio/fileops.py:1091, src/folio/fileops.py:1096, src/folio/fileops.py:1128, src/folio/fileops.py:1155, src/folio/fileops.py:147 |

Top-level sites (no marked node above them):

- `AddFolderModal._submit`: src/folio/app.py:391, src/folio/app.py:395
- `BookmarkStore.all_roots_by_frecency`: src/folio/op_modals.py:523
- `BookmarkStore.group_for_path`: src/folio/app.py:4278
- `BookmarkStore.is_pinned`: src/folio/app.py:4334
- `BookmarkStore.relink_path`: src/folio/app.py:4160
- `FolioApp._dispatch_pane_b_access_probe`: src/folio/app.py:1754
- `FolioApp._dispatch_pin_health_refresh`: src/folio/app.py:3227, src/folio/app.py:4166, src/folio/app.py:4292, src/folio/app.py:4344, src/folio/app.py:4875, src/folio/app.py:851
- `FolioApp._dispatch_places_refresh`: src/folio/app.py:4876, src/folio/app.py:852
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:2467, src/folio/app.py:3272, src/folio/app.py:4264, src/folio/app.py:4889
- `FolioApp._explorer_load_dir`: src/folio/app.py:2165, src/folio/app.py:2167, src/folio/app.py:2468, src/folio/app.py:2696, src/folio/app.py:3273, src/folio/app.py:3289, src/folio/app.py:3291, src/folio/app.py:4294, src/folio/app.py:4346, src/folio/app.py:4843, src/folio/app.py:4890
- `FolioApp._resolve_startup_folder`: src/folio/app.py:838, src/folio/app.py:846
- `FolioApp._seed_pane_b_path`: src/folio/app.py:2058
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:322
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:301
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:110, src/folio/explorer_widgets.py:123
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:328, src/folio/explorer_widgets.py:627, src/folio/widgets.py:1724
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:343, src/folio/explorer_widgets.py:624
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:331, src/folio/explorer_widgets.py:612
- `FolioApp.load_folder`: src/folio/app.py:1246, src/folio/app.py:2043, src/folio/app.py:3224, src/folio/app.py:4109, src/folio/app.py:4129, src/folio/app.py:4167, src/folio/app.py:4324, src/folio/app.py:848
- `FolioApp.pane_b_drill_in`: src/folio/widgets.py:1490, src/folio/widgets.py:1493
- `FolioApp.pane_b_load_dir`: src/folio/app.py:1236, src/folio/app.py:1730, src/folio/app.py:1807, src/folio/app.py:1934, src/folio/app.py:2039, src/folio/app.py:2061, src/folio/app.py:4103, src/folio/app.py:4317
- `FolioApp.pane_b_select_all`: src/folio/widgets.py:1505
- `PathJumpModal._rebuild_options`: src/folio/op_modals.py:1643, src/folio/op_modals.py:1893
- `PathJumpModal._submit_path`: src/folio/op_modals.py:1901, src/folio/op_modals.py:1904, src/folio/op_modals.py:1922, src/folio/op_modals.py:1925, src/folio/op_modals.py:1927, src/folio/op_modals.py:1934
- `PathJumpModal.action_jump_clipboard`: src/folio/op_modals.py:1588
- `find_under_root`: src/folio/app.py:3123
- `is_network_path`: src/folio/app.py:1199, src/folio/op_modals.py:1914
- `list_directory_split`: src/folio/app.py:1738, src/folio/app.py:3099
- `list_system_anchors`: src/folio/app.py:3233, src/folio/app.py:698
- `plan_extract`: src/folio/op_modals.py:982
- `plan_transfer`: src/folio/op_modals.py:339
- `plan_zip`: src/folio/op_modals.py:795
- `safe_create_file`: src/folio/app.py:4781
- `safe_create_folder`: src/folio/app.py:4827
- `safe_is_dir`: src/folio/app.py:1207, src/folio/app.py:1727, src/folio/app.py:1729, src/folio/app.py:2035, src/folio/app.py:2158, src/folio/app.py:2161, src/folio/app.py:2164, src/folio/app.py:3086, src/folio/app.py:3223, src/folio/app.py:4313, src/folio/app.py:4424, src/folio/app.py:4527, src/folio/app.py:4531, src/folio/app.py:4535, src/folio/app.py:4538
- `safe_rename`: src/folio/app.py:4730
- `safe_resolve`: src/folio/app.py:2157
- `safe_stat`: src/folio/op_modals.py:1918
- `send_to_trash`: src/folio/op_modals.py:1180

## Parameter in code, not an input in graph

- `src/folio/explorer.py:481` — parameter `max_hits: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_depth: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_dirs: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_seconds: float` not in graph
- `src/folio/explorer.py:481` — parameter `stay_on_filesystem: bool` not in graph
- `src/folio/explorer.py:481` — parameter `emit_interval_s: float` not in graph
- `src/folio/explorer.py:481` — parameter `batch_dirs: int` not in graph
- `src/folio/explorer.py:481` — parameter `batch_hits: int` not in graph
- `src/folio/explorer.py:481` — parameter `cancel_event: threading.Event | None` not in graph
- `src/folio/explorer.py:481` — parameter `on_update: Callable[[FindEvent], None] | None` not in graph
- `src/folio/explorer.py:481` — parameter `clock: Callable[[], float]` not in graph
- `src/folio/explorer.py:481` — parameter `dev_for_path: Callable[[str], int | None] | None` not in graph

## Input type mismatch

- `src/folio/fs_safe.py:37` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:79` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:94` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:109` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:137` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:165` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:165` — `drive_type_fn`: graph `Callable[[str], Optional[int]]` vs code `Callable[[str], int] | None`
- `src/folio/fs_safe.py:222` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:222` — `scandir_fn`: graph `Callable[[str], Optional[object]]` vs code `Callable[[str], object] | None`
- `src/folio/fs_safe.py:327` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:327` — `probe_fn`: graph `Callable[[str], Optional[str]]` vs code `Callable[[str], AccessState] | None`
- `src/folio/explorer.py:221` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/explorer.py:221` — `posix_mount_roots`: graph `Optional[list[object]]` vs code `Sequence[Path] | None`
- `src/folio/explorer.py:221` — `drive_type_fn`: graph `Callable[[str], Optional[int]]` vs code `Callable[[str], int] | None`
- `src/folio/explorer.py:334` — `path`: graph `str` vs code `str | Path`
- `src/folio/explorer.py:334` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:436` — `paths`: graph `list[str]` vs code `Sequence[str | Path]`
- `src/folio/explorer.py:436` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:436` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/explorer.py:436` — `probe_fn`: graph `Callable[[str], Optional[str]]` vs code `Callable[[str], AccessState] | None`
- `src/folio/explorer.py:481` — `root`: graph `str` vs code `str | Path`
- `src/folio/explorer_widgets.py:345` — `event`: graph `object` vs code `events.Click`
- `src/folio/explorer_widgets.py:135` — `event`: graph `object` vs code `events.Click`
- `src/folio/app.py:2245` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:152` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:604` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:417` — `source_path`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:446` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:470` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:1105` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:1105` — `which`: graph `Optional[object]` vs code `Callable[[str], str | None] | None`
- `src/folio/fileops.py:1105` — `run_cmd`: graph `Optional[object]` vs code `Callable[..., object]`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph `Optional[object]` vs code `Callable[[str], None]`
- `src/folio/widgets.py:196` — `event`: graph `object` vs code `events.Click`
- `src/folio/widgets.py:1507` — `event`: graph `object` vs code `events.Click`
- `src/folio/places.py:303` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:303` — `env`: graph `Optional[object]` vs code `Mapping[str, str] | None`
- `src/folio/places.py:303` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/places.py:719` — `recent_dir`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:719` — `gtk_bookmarks_path`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:719` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/places.py:950` — `vscode_dir`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:950` — `env`: graph `Optional[object]` vs code `Mapping[str, str] | None`
- `src/folio/places.py:950` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:950` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/places.py:1232` — `history_files`: graph `Optional[list[object]]` vs code `Sequence[Path] | None`
- `src/folio/places.py:1232` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:1232` — `env`: graph `Optional[object]` vs code `Mapping[str, str] | None`
- `src/folio/places.py:1232` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/places.py:1344` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:1344` — `env`: graph `Optional[object]` vs code `Mapping[str, str] | None`
- `src/folio/places.py:1344` — `recent_dir`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:1344` — `gtk_bookmarks_path`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:1344` — `vscode_dir`: graph `Optional[object]` vs code `Path | None`
- `src/folio/places.py:1344` — `history_files`: graph `Optional[list[object]]` vs code `Sequence[Path] | None`
- `src/folio/places.py:1344` — `pinned_keys`: graph `object` vs code `AbstractSet[str]`
- `src/folio/places.py:1344` — `dismissed_keys`: graph `object` vs code `AbstractSet[str]`
- `src/folio/places.py:1344` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | Mapping[str, AccessState] | None`
- `src/folio/places.py:1344` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/places.py:1577` — `env`: graph `Optional[object]` vs code `Mapping[str, str] | None`
- `src/folio/places.py:1577` — `which`: graph `Optional[object]` vs code `Callable[[str], str | None] | None`
- `src/folio/places.py:1577` — `run_cmd`: graph `Optional[object]` vs code `Callable[..., object] | None`
- `src/folio/places.py:1577` — `win32_reader`: graph `Optional[object]` vs code `Callable[[], str | None] | None`
- `src/folio/places.py:1644` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | Mapping[str, AccessState] | None`
- `src/folio/places.py:1711` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | Mapping[str, AccessState] | None`

## Default value mismatch

- `src/folio/fileops.py:1105` — `run_cmd`: graph default `None` vs code default `subprocess.run`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph default `None` vs code default `_win32_send_to_recycle_bin`

## Output type mismatch

- `src/folio/fs_safe.py:137` — graph `Optional[object]` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:222` — graph `str` vs code `AccessState`
- `src/folio/fs_safe.py:327` — graph `str` vs code `AccessState`
- `src/folio/app.py:1669` — graph `None` vs code `bool`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:436` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
