# Code-Wire extractor report

- Marks found: 103
- Graph nodes parsed: 103
- Real calls between marked nodes: 236
- Findings: 85 (83 drift, 2 info)
- Ambiguous call resolutions (a name matched several defs): 399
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
| Info: nodes replaced by a later graph (`--layered`) | 1 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:452 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:455 |
| `BookmarkStore.relink_path` | `probe_dir_access` | src/folio/bookmarks.py:624 |
| `BookmarkStore.relink_path` | `safe_is_dir` | src/folio/bookmarks.py:622 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `FolioApp._dispatch_pane_b_access_probe` | `probe_folder_access_map` | src/folio/app.py:1973 |
| `FolioApp._dispatch_pin_health_refresh` | `probe_folder_access_map` | src/folio/app.py:1019 |
| `FolioApp._dispatch_places_refresh` | `discover_places` | src/folio/app.py:1107 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:2725 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:2682 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:2915 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2865 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2641 |
| `FolioApp._explorer_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:2917 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:2880, src/folio/app.py:2891 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:2870 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:2869 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:957, src/folio/app.py:963 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:958, src/folio/app.py:964 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2606 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:2083, src/folio/app.py:2086, src/folio/app.py:2091, src/folio/app.py:2094, src/folio/app.py:2104, src/folio/app.py:2108, src/folio/app.py:2110 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:2087 |
| `FolioApp.action_escape_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3167, src/folio/app.py:3544, src/folio/app.py:4517, src/folio/app.py:4522, src/folio/app.py:4528, src/folio/app.py:4557, src/folio/app.py:4567, src/folio/app.py:4583, src/folio/app.py:5500, src/folio/app.py:5505 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3096 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1609, src/folio/app.py:1622 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.load_folder` | src/folio/app.py:1686 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1676 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:1614, src/folio/app.py:1628, src/folio/app.py:3544 |
| `FolioApp.action_jump_clipboard_path` | `detect_clipboard_path` | src/folio/app.py:1605 |
| `FolioApp.action_jump_clipboard_path` | `is_network_path` | src/folio/app.py:1287, src/folio/app.py:1302, src/folio/app.py:1308 |
| `FolioApp.action_jump_clipboard_path` | `probe_dir_access` | src/folio/app.py:1327 |
| `FolioApp.action_jump_clipboard_path` | `read_clipboard_text` | src/folio/app.py:1276 |
| `FolioApp.action_jump_clipboard_path` | `safe_is_dir` | src/folio/app.py:1320, src/folio/app.py:3091 |
| `FolioApp.action_jump_clipboard_path` | `safe_resolve` | src/folio/app.py:1323 |
| `FolioApp.action_nav_back` | `FolioApp._explorer_load_dir` | src/folio/app.py:1244 |
| `FolioApp.action_nav_back` | `FolioApp.load_folder` | src/folio/app.py:1249 |
| `FolioApp.action_nav_back` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1238 |
| `FolioApp.action_nav_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3544 |
| `FolioApp.action_nav_back` | `is_network_path` | src/folio/app.py:1202 |
| `FolioApp.action_nav_back` | `probe_dir_access` | src/folio/app.py:1223 |
| `FolioApp.action_nav_back` | `safe_is_dir` | src/folio/app.py:1212 |
| `FolioApp.action_nav_back` | `safe_resolve` | src/folio/app.py:1217 |
| `FolioApp.action_nav_forward` | `FolioApp._explorer_load_dir` | src/folio/app.py:1244 |
| `FolioApp.action_nav_forward` | `FolioApp.load_folder` | src/folio/app.py:1249 |
| `FolioApp.action_nav_forward` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1238 |
| `FolioApp.action_nav_forward` | `FolioApp.refresh_surfaces` | src/folio/app.py:3544 |
| `FolioApp.action_nav_forward` | `is_network_path` | src/folio/app.py:1202 |
| `FolioApp.action_nav_forward` | `probe_dir_access` | src/folio/app.py:1223 |
| `FolioApp.action_nav_forward` | `safe_is_dir` | src/folio/app.py:1212 |
| `FolioApp.action_nav_forward` | `safe_resolve` | src/folio/app.py:1217 |
| `FolioApp.action_path_jump` | `BookmarkStore.all_roots_by_frecency` | src/folio/app.py:1653 |
| `FolioApp.action_path_jump` | `detect_clipboard_path` | src/folio/app.py:1656 |
| `FolioApp.action_path_jump` | `read_clipboard_text` | src/folio/app.py:1276 |
| `FolioApp.action_restore_dismissed_places` | `BookmarkStore.restore_dismissed_places` | src/folio/app.py:1588 |
| `FolioApp.action_restore_dismissed_places` | `FolioApp._dispatch_places_refresh` | src/folio/app.py:1596 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1428, src/folio/app.py:1443 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.refresh_surfaces` | src/folio/app.py:1422, src/folio/app.py:1430, src/folio/app.py:1437, src/folio/app.py:1445 |
| `FolioApp.action_toggle_explorer_places_rail` | `detect_clipboard_path` | src/folio/app.py:1335 |
| `FolioApp.action_toggle_explorer_places_rail` | `read_clipboard_text` | src/folio/app.py:1276 |
| `FolioApp.dismiss_smart_place` | `BookmarkStore.dismiss_place` | src/folio/app.py:1546 |
| `FolioApp.dismiss_smart_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1555 |
| `FolioApp.dismiss_smart_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1562 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp._explorer_load_dir` | src/folio/app.py:3096 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1453, src/folio/app.py:1484 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.refresh_surfaces` | src/folio/app.py:1487, src/folio/app.py:3544 |
| `FolioApp.explorer_activate_places_rail_item` | `is_network_path` | src/folio/app.py:1287, src/folio/app.py:1302, src/folio/app.py:1308 |
| `FolioApp.explorer_activate_places_rail_item` | `probe_dir_access` | src/folio/app.py:1327 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_is_dir` | src/folio/app.py:1320, src/folio/app.py:3091 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_resolve` | src/folio/app.py:1323 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.dismiss_smart_place` | src/folio/app.py:1583 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1569 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3103 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:3145 |
| `FolioApp.explorer_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:3112, src/folio/app.py:3142 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:3134 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2865 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2641 |
| `FolioApp.explorer_move_center` | `FolioApp.refresh_surfaces` | src/folio/app.py:2996 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:3058 |
| `FolioApp.explorer_move_parent` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:3036 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3487 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:3513 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:3504 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp._dispatch_pin_health_refresh` | src/folio/app.py:1534 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1498, src/folio/app.py:1517, src/folio/app.py:1533 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1520, src/folio/app.py:1538 |
| `FolioApp.explorer_pin_selected_place` | `is_network_path` | src/folio/app.py:1287, src/folio/app.py:1302, src/folio/app.py:1308 |
| `FolioApp.explorer_pin_selected_place` | `probe_dir_access` | src/folio/app.py:1327 |
| `FolioApp.explorer_pin_selected_place` | `safe_is_dir` | src/folio/app.py:1320 |
| `FolioApp.explorer_pin_selected_place` | `safe_resolve` | src/folio/app.py:1323 |
| `FolioApp.explorer_places_rail_items` | `is_network_path` | src/folio/app.py:1363, src/folio/app.py:1388, src/folio/app.py:1395 |
| `FolioApp.explorer_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:3397 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3086 |
| `FolioApp.explorer_select_parent_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:3544 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:3081 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2865 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2641 |
| `FolioApp.explorer_toggle_mark` | `FolioApp.refresh_surfaces` | src/folio/app.py:3290, src/folio/app.py:3302 |
| `FolioApp.load_folder` | `BookmarkStore.group_for_path` | src/folio/app.py:1831 |
| `FolioApp.load_folder` | `FolioApp.refresh_surfaces` | src/folio/app.py:1838 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:1771 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:1774 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:1793 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2865 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2641 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2861 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2641 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2767 |
| `FolioApp.on_pane_b_access_probe_message` | `list_directory_split` | src/folio/app.py:2436 |
| `FolioApp.on_pin_health_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1051 |
| `FolioApp.on_places_discovered_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1138 |
| `FolioApp.on_places_discovered_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:1141 |
| `FolioApp.on_places_discovered_message` | `is_network_path` | src/folio/app.py:1132, src/folio/app.py:1287 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_load_dir` | src/folio/app.py:3096 |
| `FolioApp.open_drive_anchor` | `FolioApp.load_folder` | src/folio/app.py:1733 |
| `FolioApp.open_drive_anchor` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1725 |
| `FolioApp.open_drive_anchor` | `FolioApp.refresh_surfaces` | src/folio/app.py:3544 |
| `FolioApp.open_drive_anchor` | `probe_dir_access` | src/folio/app.py:1713 |
| `FolioApp.open_drive_anchor` | `safe_is_dir` | src/folio/app.py:1699, src/folio/app.py:3091 |
| `FolioApp.open_drive_anchor` | `safe_resolve` | src/folio/app.py:1708 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp._explorer_load_dir` | src/folio/app.py:3096 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.load_folder` | src/folio/app.py:2500 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2492 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.refresh_surfaces` | src/folio/app.py:2488, src/folio/app.py:3544 |
| `FolioApp.open_folder_in_active_pane` | `is_network_path` | src/folio/app.py:1287, src/folio/app.py:1302, src/folio/app.py:1308 |
| `FolioApp.open_folder_in_active_pane` | `probe_dir_access` | src/folio/app.py:1327 |
| `FolioApp.open_folder_in_active_pane` | `safe_is_dir` | src/folio/app.py:1320, src/folio/app.py:3091 |
| `FolioApp.open_folder_in_active_pane` | `safe_resolve` | src/folio/app.py:1323 |
| `FolioApp.pane_b_drill_in` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2239 |
| `FolioApp.pane_b_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:4504 |
| `FolioApp.pane_b_load_dir` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:2164 |
| `FolioApp.pane_b_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:2166 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:2144 |
| `FolioApp.pane_b_load_dir` | `probe_dir_access` | src/folio/app.py:2128 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:2119 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:2123 |
| `FolioApp.pane_b_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:2338 |
| `FolioApp.refresh_surfaces` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2606, src/folio/app.py:3869, src/folio/app.py:4238 |
| `FolioApp.refresh_surfaces` | `list_directory_split` | src/folio/app.py:2436 |
| `FuzzyWorkspaceHubModal._rebuild` | `BookmarkStore.all_roots_by_frecency` | src/folio/op_modals.py:528 |
| `FuzzyWorkspaceHubModal._rebuild` | `is_network_path` | src/folio/op_modals.py:552 |
| `FuzzyWorkspaceHubModal.action_archive_selected` | `FolioApp.refresh_surfaces` | src/folio/op_modals.py:729 |
| `FuzzyWorkspaceHubModal.action_archive_selected` | `FuzzyWorkspaceHubModal._rebuild` | src/folio/op_modals.py:730 |
| `FuzzyWorkspaceHubModal.action_dismiss_selected` | `FolioApp.dismiss_smart_place` | src/folio/op_modals.py:713 |
| `FuzzyWorkspaceHubModal.action_dismiss_selected` | `FuzzyWorkspaceHubModal._rebuild` | src/folio/op_modals.py:714 |
| `MillerCurrentPane.on_click` | `FolioApp.explorer_drill_in` | src/folio/explorer_widgets.py:644 |
| `MillerCurrentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerCurrentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `MillerParentPane.action_activate_row` | `FolioApp.explorer_activate_places_rail_item` | src/folio/explorer_widgets.py:152 |
| `MillerParentPane.action_dismiss_place` | `FolioApp.explorer_dismiss_selected_place` | src/folio/explorer_widgets.py:168 |
| `MillerParentPane.action_pin_place` | `FolioApp.explorer_pin_selected_place` | src/folio/explorer_widgets.py:160 |
| `MillerParentPane.on_click` | `FolioApp.explorer_activate_places_rail_item` | src/folio/explorer_widgets.py:194 |
| `MillerParentPane.on_click` | `FolioApp.explorer_places_rail_items` | src/folio/explorer_widgets.py:183 |
| `MillerParentPane.on_click` | `FolioApp.explorer_select_parent_path` | src/folio/explorer_widgets.py:201 |
| `MillerParentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerParentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `MillerParentPane.render` | `FolioApp.explorer_places_rail_items` | src/folio/explorer_widgets.py:216 |
| `PathHealthCache.get_or_probe` | `probe_dir_access` | src/folio/fs_safe.py:340 (ref) |
| `PathJumpModal._rebuild_options` | `complete_path_prefix` | src/folio/op_modals.py:1858 |
| `PathJumpModal._submit_path` | `is_network_path` | src/folio/op_modals.py:1945, src/folio/op_modals.py:1951, src/folio/op_modals.py:1970 |
| `PathJumpModal._submit_path` | `probe_dir_access` | src/folio/op_modals.py:1980 |
| `PathJumpModal._submit_path` | `safe_is_dir` | src/folio/op_modals.py:1969 |
| `PathJumpModal._submit_path` | `safe_resolve` | src/folio/op_modals.py:1966, src/folio/op_modals.py:1975 |
| `PathJumpModal._submit_path` | `safe_stat` | src/folio/op_modals.py:1964 |
| `PathJumpModal.action_jump_clipboard` | `PathJumpModal._submit_path` | src/folio/op_modals.py:2028 |
| `PathJumpModal.action_tab_complete` | `PathJumpModal._rebuild_options` | src/folio/op_modals.py:2022 |
| `PathJumpModal.action_tab_complete` | `complete_path_prefix` | src/folio/op_modals.py:2008 |
| `QuickDock.action_activate_item` | `FolioApp.open_folder_in_active_pane` | src/folio/widgets.py:186 |
| `QuickDock.action_activate_item` | `safe_is_dir` | src/folio/widgets.py:178 |
| `QuickDock.on_click` | `FolioApp.open_drive_anchor` | src/folio/widgets.py:228, src/folio/widgets.py:233 |
| `QuickDock.on_click` | `QuickDock.action_activate_item` | src/folio/widgets.py:238 |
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

- `AddFolderModal._submit`: src/folio/app.py:463, src/folio/app.py:467
- `BookmarkStore.group_for_path`: src/folio/app.py:4772
- `BookmarkStore.is_pinned`: src/folio/app.py:4829
- `BookmarkStore.relink_path`: src/folio/app.py:4654
- `FolioApp._dispatch_pane_b_access_probe`: src/folio/app.py:2199
- `FolioApp._dispatch_pin_health_refresh`: src/folio/app.py:3698, src/folio/app.py:4660, src/folio/app.py:4786, src/folio/app.py:4839, src/folio/app.py:5370, src/folio/app.py:935
- `FolioApp._dispatch_places_refresh`: src/folio/app.py:5371, src/folio/app.py:936
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:2925, src/folio/app.py:3743, src/folio/app.py:4758, src/folio/app.py:5387
- `FolioApp._explorer_load_dir`: src/folio/app.py:2623, src/folio/app.py:2625, src/folio/app.py:2926, src/folio/app.py:3162, src/folio/app.py:3744, src/folio/app.py:3760, src/folio/app.py:3762, src/folio/app.py:4788, src/folio/app.py:4841, src/folio/app.py:5338, src/folio/app.py:5388
- `FolioApp._resolve_startup_folder`: src/folio/app.py:920, src/folio/app.py:930
- `FolioApp._seed_pane_b_path`: src/folio/app.py:2516
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:598
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:577
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:127, src/folio/explorer_widgets.py:140
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:604, src/folio/explorer_widgets.py:903, src/folio/widgets.py:1771
- `FolioApp.explorer_places_rail_items`: src/folio/app.py:3675, src/folio/app.py:5374, src/folio/app.py:926
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:619, src/folio/explorer_widgets.py:900
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:607, src/folio/explorer_widgets.py:888
- `FolioApp.load_folder`: src/folio/app.py:3695, src/folio/app.py:4600, src/folio/app.py:4620, src/folio/app.py:4661, src/folio/app.py:4819, src/folio/app.py:932
- `FolioApp.open_folder_in_active_pane`: src/folio/app.py:4645
- `FolioApp.pane_b_drill_in`: src/folio/widgets.py:1537, src/folio/widgets.py:1540
- `FolioApp.pane_b_load_dir`: src/folio/app.py:2175, src/folio/app.py:2252, src/folio/app.py:2379, src/folio/app.py:2519, src/folio/app.py:4594, src/folio/app.py:4811
- `FolioApp.pane_b_select_all`: src/folio/widgets.py:1552
- `FolioApp.refresh_surfaces`: src/folio/app.py:1754, src/folio/app.py:1859, src/folio/app.py:1878, src/folio/app.py:2201, src/folio/app.py:2214, src/folio/app.py:2224, src/folio/app.py:2279, src/folio/app.py:2298, src/folio/app.py:2308, src/folio/app.py:2321, src/folio/app.py:2367, src/folio/app.py:2376, src/folio/app.py:2382, src/folio/app.py:2476, src/folio/app.py:2512, src/folio/app.py:2520, src/folio/app.py:2539, src/folio/app.py:2546, src/folio/app.py:2928, src/folio/app.py:2948, src/folio/app.py:2964, src/folio/app.py:3010, src/folio/app.py:3019, src/folio/app.py:3029, src/folio/app.py:3157, src/folio/app.py:3331, src/folio/app.py:3343, src/folio/app.py:3353, src/folio/app.py:3379, src/folio/app.py:3448, src/folio/app.py:3462, src/folio/app.py:3582, src/folio/app.py:3631, src/folio/app.py:3639, src/folio/app.py:3678, src/folio/app.py:3697, src/folio/app.py:3721, src/folio/app.py:3732, src/folio/app.py:3748, src/folio/app.py:4091, src/folio/app.py:4343, src/folio/app.py:4352, src/folio/app.py:4384, src/folio/app.py:4404, src/folio/app.py:4411, src/folio/app.py:4425, src/folio/app.py:4445, src/folio/app.py:4459, src/folio/app.py:4481, src/folio/app.py:4487, src/folio/app.py:4629, src/folio/app.py:4691, src/folio/app.py:4717, src/folio/app.py:4734, src/folio/app.py:4790, src/folio/app.py:4843, src/folio/app.py:5073, src/folio/app.py:5211, src/folio/app.py:5293, src/folio/app.py:5366, src/folio/app.py:5380, src/folio/app.py:5392, src/folio/app.py:5400, src/folio/app.py:5407, src/folio/app.py:5420, src/folio/app.py:5447, src/folio/app.py:5469, src/folio/app.py:5478, src/folio/app.py:5486, src/folio/app.py:927, src/folio/app.py:940, src/folio/widgets.py:1140, src/folio/widgets.py:1148, src/folio/widgets.py:1161
- `FuzzyWorkspaceHubModal._highlighted_path`: src/folio/op_modals.py:692, src/folio/op_modals.py:702, src/folio/op_modals.py:808
- `FuzzyWorkspaceHubModal._rebuild`: prototypes/evolution-r2/folio_evo_proto.py:125, prototypes/evolution-r2/folio_evo_proto.py:158, prototypes/evolution-r2/folio_evo_proto.py:166, src/folio/op_modals.py:521, src/folio/op_modals.py:688, src/folio/op_modals.py:749
- `FuzzyWorkspaceHubModal.action_archive_selected`: src/folio/op_modals.py:810
- `FuzzyWorkspaceHubModal.action_relink_selected`: src/folio/op_modals.py:812
- `FuzzyWorkspaceHubModal.action_rename_group`: src/folio/app.py:4643
- `PathJumpModal._rebuild_options`: src/folio/op_modals.py:1788, src/folio/op_modals.py:2038
- `PathJumpModal._submit_path`: src/folio/op_modals.py:2046, src/folio/op_modals.py:2049, src/folio/op_modals.py:2067, src/folio/op_modals.py:2070, src/folio/op_modals.py:2072, src/folio/op_modals.py:2079
- `PathJumpModal.action_jump_clipboard`: src/folio/op_modals.py:1733
- `find_under_root`: src/folio/app.py:3591
- `is_network_path`: src/folio/app.py:1639, src/folio/op_modals.py:2059
- `list_directory_split`: src/folio/app.py:2183, src/folio/app.py:3566
- `list_system_anchors`: src/folio/app.py:3704, src/folio/app.py:775
- `plan_extract`: src/folio/op_modals.py:1127
- `plan_transfer`: src/folio/op_modals.py:341
- `plan_zip`: src/folio/op_modals.py:940
- `safe_create_file`: src/folio/app.py:5276
- `safe_create_folder`: src/folio/app.py:5322
- `safe_is_dir`: src/folio/app.py:1647, src/folio/app.py:2172, src/folio/app.py:2174, src/folio/app.py:2616, src/folio/app.py:2619, src/folio/app.py:2622, src/folio/app.py:3553, src/folio/app.py:3694, src/folio/app.py:4807, src/folio/app.py:4919, src/folio/app.py:5022, src/folio/app.py:5026, src/folio/app.py:5030, src/folio/app.py:5033
- `safe_rename`: src/folio/app.py:5225
- `safe_resolve`: src/folio/app.py:2615
- `safe_stat`: src/folio/op_modals.py:2063
- `send_to_trash`: src/folio/op_modals.py:1325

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
- `src/folio/explorer_widgets.py:621` — `event`: graph `object` vs code `events.Click`
- `src/folio/explorer_widgets.py:172` — `event`: graph `object` vs code `events.Click`
- `src/folio/app.py:2703` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:152` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:604` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:417` — `source_path`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:446` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:470` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:1105` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:1105` — `which`: graph `Optional[object]` vs code `Callable[[str], str | None] | None`
- `src/folio/fileops.py:1105` — `run_cmd`: graph `Optional[object]` vs code `Callable[..., object]`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph `Optional[object]` vs code `Callable[[str], None]`
- `src/folio/widgets.py:198` — `event`: graph `object` vs code `events.Click`
- `src/folio/widgets.py:1554` — `event`: graph `object` vs code `events.Click`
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
- `src/folio/app.py:2114` — graph `None` vs code `bool`

## Info: nodes replaced by a later graph (`--layered`)

- `graphs` — 3 replaced by a later graph: `MillerParentPane.render`, `MillerParentPane.on_click`, `FolioApp.explorer_move_parent`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:436` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
