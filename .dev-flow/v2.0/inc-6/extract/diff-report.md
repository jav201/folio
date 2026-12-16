# Code-Wire extractor report

- Marks found: 134
- Graph nodes parsed: 134
- Real calls between marked nodes: 304
- Findings: 154 (152 drift, 2 info)
- Ambiguous call resolutions (a name matched several defs): 413
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Parameter in code, not an input in graph | 31 |
| Input type mismatch | 74 |
| Default value mismatch | 28 |
| Output type mismatch | 19 |
| Info: nodes replaced by a later graph (`--layered`) | 1 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:518 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:521 |
| `BookmarkStore.relink_path` | `probe_dir_access` | src/folio/bookmarks.py:624 |
| `BookmarkStore.relink_path` | `safe_is_dir` | src/folio/bookmarks.py:622 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:124 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:122 |
| `ExplorerFilesFinderPane.render` | `ExplorerFilesFinderPane._render_content_drawer` | src/folio/explorer_widgets.py:1393 |
| `FolioApp._dispatch_pane_b_access_probe` | `probe_folder_access_map` | src/folio/app.py:2085 |
| `FolioApp._dispatch_pin_health_refresh` | `probe_folder_access_map` | src/folio/app.py:1119 |
| `FolioApp._dispatch_places_refresh` | `discover_places` | src/folio/app.py:1207 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:2855 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:2812 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:3045 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2995 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2771 |
| `FolioApp._explorer_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:3047 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:3010, src/folio/app.py:3021 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:3000 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:2999 |
| `FolioApp._preview_for` | `build_match_centered_preview` | src/folio/app.py:4213 |
| `FolioApp._refresh_explorer_dossier` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:4285 |
| `FolioApp._refresh_explorer_dossier` | `build_match_centered_preview` | src/folio/app.py:4413 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:1054, src/folio/app.py:1060 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:1055, src/folio/app.py:1061 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2736 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:2195, src/folio/app.py:2198, src/folio/app.py:2203, src/folio/app.py:2206, src/folio/app.py:2216, src/folio/app.py:2220, src/folio/app.py:2222 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:2199 |
| `FolioApp._start_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:5173, src/folio/app.py:5180, src/folio/app.py:5184, src/folio/app.py:5198 |
| `FolioApp._start_content_search` | `_SearchFolioTree.rebuild` | src/folio/app.py:5172 |
| `FolioApp._start_content_search` | `parse_search_query` | src/folio/app.py:5177 |
| `FolioApp._start_content_search` | `search_files` | src/folio/app.py:5201 |
| `FolioApp._start_explorer_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757, src/folio/app.py:3773, src/folio/app.py:3777, src/folio/app.py:3819 |
| `FolioApp._start_explorer_content_search` | `list_directory_split` | src/folio/app.py:3799 |
| `FolioApp._start_explorer_content_search` | `parse_search_query` | src/folio/app.py:3766 |
| `FolioApp._start_explorer_content_search` | `safe_is_dir` | src/folio/app.py:3784 |
| `FolioApp._start_explorer_content_search` | `search_directory_content` | src/folio/app.py:3829 |
| `FolioApp._start_explorer_find` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757, src/folio/app.py:3910, src/folio/app.py:3944 |
| `FolioApp._start_explorer_find` | `find_under_root` | src/folio/app.py:3953 |
| `FolioApp._start_explorer_find` | `list_directory_split` | src/folio/app.py:3928 |
| `FolioApp._start_explorer_find` | `parse_search_query` | src/folio/app.py:3903 |
| `FolioApp._start_explorer_find` | `safe_is_dir` | src/folio/app.py:3913 |
| `FolioApp.action_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:5016, src/folio/app.py:5027 |
| `FolioApp.action_escape_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3318, src/folio/app.py:3724, src/folio/app.py:3757, src/folio/app.py:5263, src/folio/app.py:5268, src/folio/app.py:5274, src/folio/app.py:5292, src/folio/app.py:5308, src/folio/app.py:5318, src/folio/app.py:5334, src/folio/app.py:6276, src/folio/app.py:6281 |
| `FolioApp.action_escape_back` | `_SearchFolioTree.rebuild` | src/folio/app.py:5333 |
| `FolioApp.action_explorer_reveal_hit` | `FolioApp._explorer_load_dir` | src/folio/app.py:4144, src/folio/app.py:4146 |
| `FolioApp.action_explorer_reveal_hit` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.action_focus_ext_filter` | `parse_search_query` | src/folio/app.py:4580 |
| `FolioApp.action_focus_filter` | `FolioApp.refresh_surfaces` | src/folio/app.py:4998, src/folio/app.py:5004 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3245 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1715, src/folio/app.py:1728 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.load_folder` | src/folio/app.py:1792 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1782 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:1720, src/folio/app.py:1734, src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.action_jump_clipboard_path` | `detect_clipboard_path` | src/folio/app.py:1711 |
| `FolioApp.action_jump_clipboard_path` | `is_network_path` | src/folio/app.py:1388, src/folio/app.py:1403, src/folio/app.py:1409 |
| `FolioApp.action_jump_clipboard_path` | `probe_dir_access` | src/folio/app.py:1428 |
| `FolioApp.action_jump_clipboard_path` | `read_clipboard_text` | src/folio/app.py:1377 |
| `FolioApp.action_jump_clipboard_path` | `safe_is_dir` | src/folio/app.py:1421, src/folio/app.py:3239 |
| `FolioApp.action_jump_clipboard_path` | `safe_resolve` | src/folio/app.py:1424 |
| `FolioApp.action_nav_back` | `FolioApp._explorer_load_dir` | src/folio/app.py:1345 |
| `FolioApp.action_nav_back` | `FolioApp.load_folder` | src/folio/app.py:1350 |
| `FolioApp.action_nav_back` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1338 |
| `FolioApp.action_nav_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.action_nav_back` | `is_network_path` | src/folio/app.py:1302 |
| `FolioApp.action_nav_back` | `probe_dir_access` | src/folio/app.py:1323 |
| `FolioApp.action_nav_back` | `safe_is_dir` | src/folio/app.py:1312 |
| `FolioApp.action_nav_back` | `safe_resolve` | src/folio/app.py:1317 |
| `FolioApp.action_nav_forward` | `FolioApp._explorer_load_dir` | src/folio/app.py:1345 |
| `FolioApp.action_nav_forward` | `FolioApp.load_folder` | src/folio/app.py:1350 |
| `FolioApp.action_nav_forward` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1338 |
| `FolioApp.action_nav_forward` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.action_nav_forward` | `is_network_path` | src/folio/app.py:1302 |
| `FolioApp.action_nav_forward` | `probe_dir_access` | src/folio/app.py:1323 |
| `FolioApp.action_nav_forward` | `safe_is_dir` | src/folio/app.py:1312 |
| `FolioApp.action_nav_forward` | `safe_resolve` | src/folio/app.py:1317 |
| `FolioApp.action_new_file` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2736 |
| `FolioApp.action_new_file` | `FolioApp.action_next_content_match` | src/folio/app.py:6029 |
| `FolioApp.action_new_file` | `FolioApp.refresh_surfaces` | src/folio/app.py:6057 |
| `FolioApp.action_new_file` | `safe_create_file` | src/folio/app.py:6040 |
| `FolioApp.action_new_folder` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2736 |
| `FolioApp.action_new_folder` | `FolioApp._explorer_load_dir` | src/folio/app.py:6106 |
| `FolioApp.action_new_folder` | `FolioApp.action_prev_content_match` | src/folio/app.py:6079 |
| `FolioApp.action_new_folder` | `safe_create_folder` | src/folio/app.py:6090 |
| `FolioApp.action_next_content_match` | `FolioApp.refresh_surfaces` | src/folio/app.py:5105, src/folio/app.py:5125, src/folio/app.py:5142 |
| `FolioApp.action_path_jump` | `BookmarkStore.all_roots_by_frecency` | src/folio/app.py:1759 |
| `FolioApp.action_path_jump` | `detect_clipboard_path` | src/folio/app.py:1762 |
| `FolioApp.action_path_jump` | `read_clipboard_text` | src/folio/app.py:1377 |
| `FolioApp.action_prev_content_match` | `FolioApp.refresh_surfaces` | src/folio/app.py:5105, src/folio/app.py:5125, src/folio/app.py:5142 |
| `FolioApp.action_restore_dismissed_places` | `BookmarkStore.restore_dismissed_places` | src/folio/app.py:1694 |
| `FolioApp.action_restore_dismissed_places` | `FolioApp._dispatch_places_refresh` | src/folio/app.py:1702 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1534, src/folio/app.py:1549 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.refresh_surfaces` | src/folio/app.py:1528, src/folio/app.py:1536, src/folio/app.py:1543, src/folio/app.py:1551 |
| `FolioApp.action_toggle_explorer_places_rail` | `detect_clipboard_path` | src/folio/app.py:1436 |
| `FolioApp.action_toggle_explorer_places_rail` | `read_clipboard_text` | src/folio/app.py:1377 |
| `FolioApp.action_toggle_search_regex` | `FolioApp.refresh_surfaces` | src/folio/app.py:5036 |
| `FolioApp.action_toggle_search_regex` | `_SearchFolioTree.rebuild` | src/folio/app.py:5035 |
| `FolioApp.dismiss_smart_place` | `BookmarkStore.dismiss_place` | src/folio/app.py:1652 |
| `FolioApp.dismiss_smart_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1661 |
| `FolioApp.dismiss_smart_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1668 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp._explorer_load_dir` | src/folio/app.py:3245 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1559, src/folio/app.py:1590 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.refresh_surfaces` | src/folio/app.py:1593, src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.explorer_activate_places_rail_item` | `is_network_path` | src/folio/app.py:1388, src/folio/app.py:1403, src/folio/app.py:1409 |
| `FolioApp.explorer_activate_places_rail_item` | `probe_dir_access` | src/folio/app.py:1428 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_is_dir` | src/folio/app.py:1421, src/folio/app.py:3239 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_resolve` | src/folio/app.py:1424 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.dismiss_smart_place` | src/folio/app.py:1689 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1675 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3252 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:3294 |
| `FolioApp.explorer_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:3261, src/folio/app.py:3291 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:3283 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2995 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2771 |
| `FolioApp.explorer_move_center` | `FolioApp.refresh_surfaces` | src/folio/app.py:3126 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:3204 |
| `FolioApp.explorer_move_parent` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:3182 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3666 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:3692 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.refresh_surfaces` | src/folio/app.py:3757 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:3683 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp._dispatch_pin_health_refresh` | src/folio/app.py:1640 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1604, src/folio/app.py:1623, src/folio/app.py:1639 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1626, src/folio/app.py:1644 |
| `FolioApp.explorer_pin_selected_place` | `is_network_path` | src/folio/app.py:1388, src/folio/app.py:1403, src/folio/app.py:1409 |
| `FolioApp.explorer_pin_selected_place` | `probe_dir_access` | src/folio/app.py:1428 |
| `FolioApp.explorer_pin_selected_place` | `safe_is_dir` | src/folio/app.py:1421 |
| `FolioApp.explorer_pin_selected_place` | `safe_resolve` | src/folio/app.py:1424 |
| `FolioApp.explorer_places_rail_items` | `is_network_path` | src/folio/app.py:1469, src/folio/app.py:1494, src/folio/app.py:1501 |
| `FolioApp.explorer_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:3566 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3234 |
| `FolioApp.explorer_select_parent_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:3227 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2995 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2771 |
| `FolioApp.explorer_toggle_mark` | `FolioApp.refresh_surfaces` | src/folio/app.py:3455, src/folio/app.py:3469 |
| `FolioApp.load_folder` | `BookmarkStore.group_for_path` | src/folio/app.py:1938 |
| `FolioApp.load_folder` | `FolioApp.refresh_surfaces` | src/folio/app.py:1945, src/folio/app.py:3757 |
| `FolioApp.load_folder` | `_SearchFolioTree.rebuild` | src/folio/app.py:1944 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:1877 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:1880 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:1900 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2995 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2771 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2991 |
| `FolioApp.on_explorer_content_event_message` | `FolioApp._refresh_explorer_dossier` | src/folio/app.py:3864 |
| `FolioApp.on_explorer_content_event_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:3869, src/folio/app.py:3880 |
| `FolioApp.on_explorer_content_event_message` | `parse_search_query` | src/folio/app.py:4580 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2771 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2897 |
| `FolioApp.on_input_changed` | `FolioApp.refresh_surfaces` | src/folio/app.py:4966 |
| `FolioApp.on_input_changed` | `_SearchFolioTree.rebuild` | src/folio/app.py:4965 |
| `FolioApp.on_input_changed` | `parse_search_query` | src/folio/app.py:4580 |
| `FolioApp.on_input_submitted` | `FolioApp._start_content_search` | src/folio/app.py:4985 |
| `FolioApp.on_input_submitted` | `FolioApp._start_explorer_content_search` | src/folio/app.py:4976 |
| `FolioApp.on_input_submitted` | `FolioApp._start_explorer_find` | src/folio/app.py:4980 |
| `FolioApp.on_pane_b_access_probe_message` | `FolioApp._preview_for` | src/folio/app.py:2579 |
| `FolioApp.on_pane_b_access_probe_message` | `list_directory_split` | src/folio/app.py:2548 |
| `FolioApp.on_pin_health_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1151 |
| `FolioApp.on_places_discovered_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1238 |
| `FolioApp.on_places_discovered_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:1241 |
| `FolioApp.on_places_discovered_message` | `is_network_path` | src/folio/app.py:1232, src/folio/app.py:1388 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_load_dir` | src/folio/app.py:3245 |
| `FolioApp.open_drive_anchor` | `FolioApp.load_folder` | src/folio/app.py:1839 |
| `FolioApp.open_drive_anchor` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1831 |
| `FolioApp.open_drive_anchor` | `FolioApp.refresh_surfaces` | src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.open_drive_anchor` | `probe_dir_access` | src/folio/app.py:1819 |
| `FolioApp.open_drive_anchor` | `safe_is_dir` | src/folio/app.py:1805, src/folio/app.py:3239 |
| `FolioApp.open_drive_anchor` | `safe_resolve` | src/folio/app.py:1814 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp._explorer_load_dir` | src/folio/app.py:3245 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.load_folder` | src/folio/app.py:2612 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2604 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.refresh_surfaces` | src/folio/app.py:2600, src/folio/app.py:3724, src/folio/app.py:3757 |
| `FolioApp.open_folder_in_active_pane` | `is_network_path` | src/folio/app.py:1388, src/folio/app.py:1403, src/folio/app.py:1409 |
| `FolioApp.open_folder_in_active_pane` | `probe_dir_access` | src/folio/app.py:1428 |
| `FolioApp.open_folder_in_active_pane` | `safe_is_dir` | src/folio/app.py:1421, src/folio/app.py:3239 |
| `FolioApp.open_folder_in_active_pane` | `safe_resolve` | src/folio/app.py:1424 |
| `FolioApp.pane_b_drill_in` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2351 |
| `FolioApp.pane_b_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:5250 |
| `FolioApp.pane_b_load_dir` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:2276 |
| `FolioApp.pane_b_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:2278 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:2256 |
| `FolioApp.pane_b_load_dir` | `probe_dir_access` | src/folio/app.py:2240 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:2231 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:2235 |
| `FolioApp.pane_b_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:2450 |
| `FolioApp.refresh_surfaces` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2736, src/folio/app.py:4814 |
| `FolioApp.refresh_surfaces` | `FolioApp._preview_for` | src/folio/app.py:2579, src/folio/app.py:4899 |
| `FolioApp.refresh_surfaces` | `FolioApp._refresh_explorer_dossier` | src/folio/app.py:4859 |
| `FolioApp.refresh_surfaces` | `list_directory_split` | src/folio/app.py:2548 |
| `FolioApp.refresh_surfaces` | `parse_search_query` | src/folio/app.py:4580 |
| `FuzzyWorkspaceHubModal._rebuild` | `BookmarkStore.all_roots_by_frecency` | src/folio/op_modals.py:528 |
| `FuzzyWorkspaceHubModal._rebuild` | `is_network_path` | src/folio/op_modals.py:552 |
| `FuzzyWorkspaceHubModal.action_archive_selected` | `FolioApp.refresh_surfaces` | src/folio/op_modals.py:729 |
| `FuzzyWorkspaceHubModal.action_archive_selected` | `FuzzyWorkspaceHubModal._rebuild` | src/folio/op_modals.py:730 |
| `FuzzyWorkspaceHubModal.action_dismiss_selected` | `FolioApp.dismiss_smart_place` | src/folio/op_modals.py:713 |
| `FuzzyWorkspaceHubModal.action_dismiss_selected` | `FuzzyWorkspaceHubModal._rebuild` | src/folio/op_modals.py:714 |
| `MillerCurrentPane.on_click` | `FolioApp.explorer_drill_in` | src/folio/explorer_widgets.py:697 |
| `MillerCurrentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:124 |
| `MillerCurrentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:122 |
| `MillerParentPane.action_activate_row` | `FolioApp.explorer_activate_places_rail_item` | src/folio/explorer_widgets.py:200 |
| `MillerParentPane.action_dismiss_place` | `FolioApp.explorer_dismiss_selected_place` | src/folio/explorer_widgets.py:216 |
| `MillerParentPane.action_pin_place` | `FolioApp.explorer_pin_selected_place` | src/folio/explorer_widgets.py:208 |
| `MillerParentPane.on_click` | `FolioApp.explorer_activate_places_rail_item` | src/folio/explorer_widgets.py:242 |
| `MillerParentPane.on_click` | `FolioApp.explorer_places_rail_items` | src/folio/explorer_widgets.py:231 |
| `MillerParentPane.on_click` | `FolioApp.explorer_select_parent_path` | src/folio/explorer_widgets.py:249 |
| `MillerParentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:124 |
| `MillerParentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:122 |
| `MillerParentPane.render` | `FolioApp.explorer_places_rail_items` | src/folio/explorer_widgets.py:264 |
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
| `_SearchFolioTree.rebuild` | `filter_tree_rows` | src/folio/app.py:289, src/folio/app.py:298 |
| `_SearchFolioTree.rebuild` | `parse_search_query` | src/folio/app.py:288, src/folio/app.py:297 |
| `build_match_centered_preview` | `to_native_path` | src/folio/search.py:2173 |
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
| `filter_tree_rows` | `matches_extensions` | src/folio/search.py:709 |
| `find_under_root` | `matches_extensions` | src/folio/explorer.py:728 |
| `find_under_root` | `safe_is_dir` | src/folio/explorer.py:579 |
| `find_under_root` | `to_native_path` | src/folio/explorer.py:589, src/folio/explorer.py:657 |
| `find_under_root` | `validate_regex` | src/folio/explorer.py:529 |
| `list_directory_split` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:392 |
| `list_directory_split` | `probe_dir_access` | src/folio/explorer.py:394 |
| `list_directory_split` | `to_native_path` | src/folio/explorer.py:362 |
| `list_system_anchors` | `is_network_path` | src/folio/explorer.py:258 |
| `parse_search_query` | `validate_regex` | src/folio/search.py:613 |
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
| `probe_folder_access_map` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:461 |
| `probe_folder_access_map` | `probe_dir_access` | src/folio/explorer.py:468 |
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
| `search_directory_content` | `detect_rg_executable` | src/folio/search.py:1951 |
| `search_directory_content` | `matches_extensions` | src/folio/search.py:1755, src/folio/search.py:2077 |
| `search_directory_content` | `safe_is_dir` | src/folio/search.py:1946 |
| `search_directory_content` | `safe_resolve` | src/folio/search.py:1945 |
| `search_directory_content` | `to_native_path` | src/folio/search.py:1146, src/folio/search.py:1789, src/folio/search.py:1979, src/folio/search.py:2021 |
| `search_files` | `matches_extensions` | src/folio/search.py:1306 |
| `search_files` | `parse_search_query` | src/folio/search.py:1276 |
| `search_files` | `to_native_path` | src/folio/search.py:1146, src/folio/search.py:1368 |
| `send_to_trash` | `safe_resolve` | src/folio/fileops.py:1093 |
| `send_to_trash` | `safe_stat` | src/folio/fileops.py:1091, src/folio/fileops.py:1096, src/folio/fileops.py:1128, src/folio/fileops.py:1155, src/folio/fileops.py:147 |
| `stream_content_search` | `matches_extensions` | src/folio/search.py:1483 |
| `stream_content_search` | `to_native_path` | src/folio/search.py:1146, src/folio/search.py:1512 |

Top-level sites (no marked node above them):

- `AddFolderModal._submit`: src/folio/app.py:529, src/folio/app.py:533
- `BookmarkStore.group_for_path`: src/folio/app.py:5527
- `BookmarkStore.is_pinned`: src/folio/app.py:5585
- `BookmarkStore.relink_path`: src/folio/app.py:5405
- `FolioApp._dispatch_pane_b_access_probe`: src/folio/app.py:2311
- `FolioApp._dispatch_pin_health_refresh`: src/folio/app.py:1032, src/folio/app.py:4070, src/folio/app.py:5411, src/folio/app.py:5541, src/folio/app.py:5595, src/folio/app.py:6138
- `FolioApp._dispatch_places_refresh`: src/folio/app.py:1033, src/folio/app.py:6139
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:3055, src/folio/app.py:4117, src/folio/app.py:5513, src/folio/app.py:6155
- `FolioApp._explorer_load_dir`: src/folio/app.py:2753, src/folio/app.py:2755, src/folio/app.py:3056, src/folio/app.py:3313, src/folio/app.py:4118, src/folio/app.py:5543, src/folio/app.py:5597, src/folio/app.py:6156
- `FolioApp._refresh_explorer_dossier`: src/folio/app.py:3992, src/folio/app.py:4939
- `FolioApp._resolve_startup_folder`: src/folio/app.py:1017, src/folio/app.py:1027
- `FolioApp._seed_pane_b_path`: src/folio/app.py:2628
- `FolioApp._start_explorer_content_search`: src/folio/app.py:4102, src/folio/app.py:4120, src/folio/app.py:6162
- `FolioApp._start_explorer_find`: src/folio/app.py:4091, src/folio/app.py:4104, src/folio/app.py:4122, src/folio/app.py:6164
- `FolioApp.action_explorer_reveal_hit`: src/folio/explorer_widgets.py:186, src/folio/explorer_widgets.py:924
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:651
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:630
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:175, src/folio/explorer_widgets.py:188
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:657, src/folio/explorer_widgets.py:956, src/folio/widgets.py:1771
- `FolioApp.explorer_places_rail_items`: src/folio/app.py:1023, src/folio/app.py:4041, src/folio/app.py:6142
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:672, src/folio/explorer_widgets.py:953
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:660, src/folio/explorer_widgets.py:941
- `FolioApp.load_folder`: src/folio/app.py:1029, src/folio/app.py:4067, src/folio/app.py:5351, src/folio/app.py:5371, src/folio/app.py:5412, src/folio/app.py:5575
- `FolioApp.open_folder_in_active_pane`: src/folio/app.py:5396
- `FolioApp.pane_b_drill_in`: src/folio/widgets.py:1537, src/folio/widgets.py:1540
- `FolioApp.pane_b_load_dir`: src/folio/app.py:2287, src/folio/app.py:2364, src/folio/app.py:2491, src/folio/app.py:2631, src/folio/app.py:5345, src/folio/app.py:5566
- `FolioApp.pane_b_select_all`: src/folio/widgets.py:1552
- `FolioApp.refresh_surfaces`: src/folio/app.py:1024, src/folio/app.py:1037, src/folio/app.py:1860, src/folio/app.py:1966, src/folio/app.py:1985, src/folio/app.py:2313, src/folio/app.py:2326, src/folio/app.py:2336, src/folio/app.py:2391, src/folio/app.py:2410, src/folio/app.py:2420, src/folio/app.py:2433, src/folio/app.py:2479, src/folio/app.py:2488, src/folio/app.py:2494, src/folio/app.py:2588, src/folio/app.py:2624, src/folio/app.py:2632, src/folio/app.py:2651, src/folio/app.py:2658, src/folio/app.py:3058, src/folio/app.py:3078, src/folio/app.py:3094, src/folio/app.py:3140, src/folio/app.py:3157, src/folio/app.py:3175, src/folio/app.py:3308, src/folio/app.py:3498, src/folio/app.py:3512, src/folio/app.py:3522, src/folio/app.py:3548, src/folio/app.py:3619, src/folio/app.py:3635, src/folio/app.py:3997, src/folio/app.py:4005, src/folio/app.py:4049, src/folio/app.py:4069, src/folio/app.py:4093, src/folio/app.py:4106, src/folio/app.py:4124, src/folio/app.py:4562, src/folio/app.py:4920, src/folio/app.py:4929, src/folio/app.py:5220, src/folio/app.py:5224, src/folio/app.py:5231, src/folio/app.py:5380, src/folio/app.py:5442, src/folio/app.py:5468, src/folio/app.py:5485, src/folio/app.py:5545, src/folio/app.py:5599, src/folio/app.py:5829, src/folio/app.py:5967, src/folio/app.py:6134, src/folio/app.py:6148, src/folio/app.py:6160, src/folio/app.py:6170, src/folio/app.py:6177, src/folio/app.py:6190, src/folio/app.py:6220, src/folio/app.py:6245, src/folio/app.py:6254, src/folio/app.py:6262, src/folio/widgets.py:1140, src/folio/widgets.py:1148, src/folio/widgets.py:1161
- `FolioCommands._items`: src/folio/app.py:601, src/folio/app.py:606
- `FuzzyWorkspaceHubModal._highlighted_path`: src/folio/op_modals.py:692, src/folio/op_modals.py:702, src/folio/op_modals.py:808
- `FuzzyWorkspaceHubModal._rebuild`: prototypes/evolution-r2/folio_evo_proto.py:125, prototypes/evolution-r2/folio_evo_proto.py:158, prototypes/evolution-r2/folio_evo_proto.py:166, src/folio/op_modals.py:521, src/folio/op_modals.py:688, src/folio/op_modals.py:749
- `FuzzyWorkspaceHubModal.action_archive_selected`: src/folio/op_modals.py:810
- `FuzzyWorkspaceHubModal.action_relink_selected`: src/folio/op_modals.py:812
- `FuzzyWorkspaceHubModal.action_rename_group`: src/folio/app.py:5394
- `PathJumpModal._rebuild_options`: src/folio/op_modals.py:1788, src/folio/op_modals.py:2038
- `PathJumpModal._submit_path`: src/folio/op_modals.py:2046, src/folio/op_modals.py:2049, src/folio/op_modals.py:2067, src/folio/op_modals.py:2070, src/folio/op_modals.py:2072, src/folio/op_modals.py:2079
- `PathJumpModal.action_jump_clipboard`: src/folio/op_modals.py:1733
- `_SearchFolioTree.rebuild`: prototypes/ui-redesign/folio_proto.py:1120, prototypes/ui-redesign/folio_proto.py:972, src/folio/app.py:1965, src/folio/app.py:1977, src/folio/app.py:5230, src/folio/app.py:6189, src/folio/app.py:6219
- `is_network_path`: src/folio/app.py:1745, src/folio/op_modals.py:2059
- `list_directory_split`: src/folio/app.py:2295
- `list_system_anchors`: src/folio/app.py:4076, src/folio/app.py:855
- `plan_extract`: src/folio/op_modals.py:1127
- `plan_transfer`: src/folio/op_modals.py:341
- `plan_zip`: src/folio/op_modals.py:940
- `safe_is_dir`: src/folio/app.py:1753, src/folio/app.py:2284, src/folio/app.py:2286, src/folio/app.py:2746, src/folio/app.py:2749, src/folio/app.py:2752, src/folio/app.py:4066, src/folio/app.py:5562, src/folio/app.py:5675, src/folio/app.py:5778, src/folio/app.py:5782, src/folio/app.py:5786, src/folio/app.py:5789
- `safe_rename`: src/folio/app.py:5981
- `safe_resolve`: src/folio/app.py:2745
- `safe_stat`: src/folio/op_modals.py:2063
- `send_to_trash`: src/folio/op_modals.py:1325

## Parameter in code, not an input in graph

- `src/folio/explorer.py:483` — parameter `scope: str` not in graph
- `src/folio/explorer.py:483` — parameter `show_hidden: bool` not in graph
- `src/folio/explorer.py:483` — parameter `max_hits: int` not in graph
- `src/folio/explorer.py:483` — parameter `max_depth: int` not in graph
- `src/folio/explorer.py:483` — parameter `max_dirs: int` not in graph
- `src/folio/explorer.py:483` — parameter `max_seconds: float` not in graph
- `src/folio/explorer.py:483` — parameter `stay_on_filesystem: bool` not in graph
- `src/folio/explorer.py:483` — parameter `emit_interval_s: float` not in graph
- `src/folio/explorer.py:483` — parameter `batch_dirs: int` not in graph
- `src/folio/explorer.py:483` — parameter `batch_hits: int` not in graph
- `src/folio/explorer.py:483` — parameter `cancel_event: threading.Event | None` not in graph
- `src/folio/explorer.py:483` — parameter `on_update: Callable[[FindEvent], None] | None` not in graph
- `src/folio/explorer.py:483` — parameter `clock: Callable[[], float]` not in graph
- `src/folio/explorer.py:483` — parameter `dev_for_path: Callable[[str], int | None] | None` not in graph
- `src/folio/search.py:1292` — parameter `on_complete: Callable[[SearchResult], None] | None` not in graph
- `src/folio/search.py:1292` — parameter `on_progress: Callable[[SearchProgress], None] | None` not in graph
- `src/folio/search.py:1417` — parameter `max_hits: int` not in graph
- `src/folio/search.py:1417` — parameter `emit_interval_s: float` not in graph
- `src/folio/search.py:1417` — parameter `clock: Callable[[], float]` not in graph
- `src/folio/search.py:1880` — parameter `max_dirs: int` not in graph
- `src/folio/search.py:1880` — parameter `max_seconds: float` not in graph
- `src/folio/search.py:1880` — parameter `max_depth: int` not in graph
- `src/folio/search.py:1880` — parameter `max_hits: int` not in graph
- `src/folio/search.py:1880` — parameter `show_hidden: bool` not in graph
- `src/folio/search.py:1880` — parameter `stay_on_filesystem: bool` not in graph
- `src/folio/search.py:1880` — parameter `dev_for_path: Callable[[str], int | None] | None` not in graph
- `src/folio/search.py:1880` — parameter `health_cache: PathHealthCache | Mapping[str, AccessState] | None` not in graph
- `src/folio/search.py:1880` — parameter `emit_interval_s: float` not in graph
- `src/folio/search.py:1880` — parameter `clock: Callable[[], float]` not in graph
- `src/folio/search.py:2153` — parameter `query_label: str` not in graph
- `src/folio/app.py:4364` — parameter `force: bool` not in graph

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
- `src/folio/explorer.py:223` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/explorer.py:223` — `posix_mount_roots`: graph `Optional[list[object]]` vs code `Sequence[Path] | None`
- `src/folio/explorer.py:223` — `drive_type_fn`: graph `Callable[[str], Optional[int]]` vs code `Callable[[str], int] | None`
- `src/folio/explorer.py:336` — `path`: graph `str` vs code `str | Path`
- `src/folio/explorer.py:336` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:438` — `paths`: graph `list[str]` vs code `Sequence[str | Path]`
- `src/folio/explorer.py:438` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:438` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/explorer.py:438` — `probe_fn`: graph `Callable[[str], Optional[str]]` vs code `Callable[[str], AccessState] | None`
- `src/folio/explorer.py:483` — `root`: graph `str` vs code `str | Path`
- `src/folio/explorer.py:483` — `compiled_regex`: graph `Optional[Pattern]` vs code `re.Pattern[str] | None`
- `src/folio/explorer_widgets.py:674` — `event`: graph `object` vs code `events.Click`
- `src/folio/explorer_widgets.py:220` — `event`: graph `object` vs code `events.Click`
- `src/folio/app.py:2833` — `paths`: graph `list[str]` vs code `Sequence[str]`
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
- `src/folio/search.py:571` — `mode`: graph `str` vs code `Literal['name', 'content']`
- `src/folio/search.py:1292` — `query`: graph `str` vs code `str | SearchQuery`
- `src/folio/search.py:1292` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/search.py:1417` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/search.py:1417` — `on_event`: graph `Optional[Callable]` vs code `Callable[[StreamSearchEvent], None] | None`
- `src/folio/search.py:1554` — `which`: graph `Optional[Callable]` vs code `Callable[[str], str | None] | None`
- `src/folio/search.py:1880` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/search.py:1880` — `on_event`: graph `Optional[Callable]` vs code `Callable[[StreamSearchEvent], None] | None`

## Default value mismatch

- `src/folio/explorer.py:483` — `extensions`: graph no default vs code default `()`
- `src/folio/explorer.py:483` — `regex`: graph no default vs code default `False`
- `src/folio/explorer.py:483` — `compiled_regex`: graph no default vs code default `None`
- `src/folio/explorer.py:483` — `regex_error`: graph no default vs code default `''`
- `src/folio/fileops.py:1105` — `run_cmd`: graph default `None` vs code default `subprocess.run`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph default `None` vs code default `_win32_send_to_recycle_bin`
- `src/folio/search.py:543` — `case_sensitive`: graph no default vs code default `False`
- `src/folio/search.py:571` — `mode`: graph no default vs code default `'name'`
- `src/folio/search.py:571` — `regex_flag`: graph no default vs code default `False`
- `src/folio/search.py:571` — `ext_override`: graph no default vs code default `''`
- `src/folio/search.py:640` — `content_active`: graph no default vs code default `False`
- `src/folio/search.py:1292` — `cancel_event`: graph no default vs code default `None`
- `src/folio/search.py:1292` — `regex`: graph no default vs code default `False`
- `src/folio/search.py:1292` — `extensions`: graph no default vs code default `()`
- `src/folio/search.py:1417` — `root_dir`: graph no default vs code default `''`
- `src/folio/search.py:1417` — `cancel_event`: graph no default vs code default `None`
- `src/folio/search.py:1417` — `on_event`: graph no default vs code default `None`
- `src/folio/search.py:1554` — `which`: graph no default vs code default `None`
- `src/folio/search.py:1880` — `cancel_event`: graph no default vs code default `None`
- `src/folio/search.py:1880` — `on_event`: graph no default vs code default `None`
- `src/folio/search.py:1880` — `rg_path`: graph no default vs code default `None`
- `src/folio/search.py:1880` — `use_rg`: graph no default vs code default `True`
- `src/folio/search.py:2153` — `col_start`: graph no default vs code default `-1`
- `src/folio/search.py:2153` — `col_end`: graph no default vs code default `-1`
- `src/folio/search.py:2153` — `match_index`: graph no default vs code default `0`
- `src/folio/search.py:2153` — `total_matches`: graph no default vs code default `1`
- `src/folio/search.py:2153` — `radius`: graph no default vs code default `6`
- `src/folio/app.py:283` — `preserve`: graph no default vs code default `True`

## Output type mismatch

- `src/folio/fs_safe.py:137` — graph `Optional[object]` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:222` — graph `str` vs code `AccessState`
- `src/folio/fs_safe.py:327` — graph `str` vs code `AccessState`
- `src/folio/explorer.py:483` — graph `None` vs code `FindFinished`
- `src/folio/explorer_widgets.py:1387` — graph `None` vs code `Text`
- `src/folio/app.py:2226` — graph `None` vs code `bool`
- `src/folio/search.py:543` — graph `tuple[Optional[Pattern] compiled, str` vs code `tuple[re.Pattern[str] | None, str]`
- `src/folio/search.py:571` — graph `None` vs code `SearchQuery`
- `src/folio/search.py:627` — graph `None` vs code `bool`
- `src/folio/search.py:640` — graph `list[tuple[Entry, int,` vs code `list[tuple[Entry, int, int]]`
- `src/folio/search.py:1292` — graph `None` vs code `SearchResult`
- `src/folio/search.py:1417` — graph `None` vs code `SearchFinished`
- `src/folio/search.py:1554` — graph `None` vs code `str | None`
- `src/folio/search.py:1880` — graph `None` vs code `SearchFinished`
- `src/folio/search.py:2153` — graph `None` vs code `FilePreview`
- `src/folio/explorer_widgets.py:1127` — graph `None` vs code `Text`
- `src/folio/app.py:984` — graph `None` vs code `ComposeResult`
- `src/folio/app.py:4194` — graph `None` vs code `FilePreview | None`
- `src/folio/app.py:542` — graph `list[tuple[str, str,` vs code `list[tuple[str, str, object]]`

## Info: nodes replaced by a later graph (`--layered`)

- `graphs` — 8 replaced by a later graph: `MillerParentPane.render`, `MillerParentPane.on_click`, `FolioApp.explorer_move_parent`, `find_under_root`, `ExplorerFilesFinderPane.render`, `FolioApp.refresh_surfaces`, `FolioApp.action_escape_back`, `FolioApp.explorer_open_in_workbench`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:438` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
