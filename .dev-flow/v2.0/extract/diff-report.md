# Code-Wire extractor report

- Marks found: 161
- Graph nodes parsed: 161
- Real calls between marked nodes: 363
- Findings: 207 (205 drift, 2 info)
- Ambiguous call resolutions (a name matched several defs): 413
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Parameter in code, not an input in graph | 34 |
| Input type mismatch | 82 |
| Default value mismatch | 56 |
| Output type mismatch | 33 |
| Info: nodes replaced by a later graph (`--layered`) | 1 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:547 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:550 |
| `BashDrawer.append_output` | `sanitize_bash_ansi` | src/folio/widgets.py:2396 |
| `BashRunner.run_command` | `build_bash_command_argv` | src/folio/bash_runner.py:482 |
| `BashRunner.run_command` | `safe_is_dir` | src/folio/bash_runner.py:503, src/folio/bash_runner.py:641 |
| `BashRunner.run_command` | `sanitize_bash_ansi` | src/folio/bash_runner.py:547 |
| `BookmarkStore.relink_path` | `probe_dir_access` | src/folio/bookmarks.py:624 |
| `BookmarkStore.relink_path` | `safe_is_dir` | src/folio/bookmarks.py:622 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:124 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:122 |
| `ExplorerFilesFinderPane.render` | `ExplorerFilesFinderPane._render_content_drawer` | src/folio/explorer_widgets.py:1393 |
| `FolioApp._dispatch_pane_b_access_probe` | `probe_folder_access_map` | src/folio/app.py:2180 |
| `FolioApp._dispatch_pin_health_refresh` | `probe_folder_access_map` | src/folio/app.py:1197 |
| `FolioApp._dispatch_places_refresh` | `discover_places` | src/folio/app.py:1285 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:2950 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:2907 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:3140 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:3090 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2866 |
| `FolioApp._explorer_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:3142 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:3105, src/folio/app.py:3116 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:3095 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:3094 |
| `FolioApp._preview_for` | `build_match_centered_preview` | src/folio/app.py:4308 |
| `FolioApp._refresh_explorer_dossier` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:4380 |
| `FolioApp._refresh_explorer_dossier` | `build_match_centered_preview` | src/folio/app.py:4508 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:1131, src/folio/app.py:1137 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:1132, src/folio/app.py:1138 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:2290, src/folio/app.py:2293, src/folio/app.py:2298, src/folio/app.py:2301, src/folio/app.py:2311, src/folio/app.py:2315, src/folio/app.py:2317 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:2294 |
| `FolioApp._start_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:5295, src/folio/app.py:5302, src/folio/app.py:5306, src/folio/app.py:5320 |
| `FolioApp._start_content_search` | `_SearchFolioTree.rebuild` | src/folio/app.py:5294 |
| `FolioApp._start_content_search` | `parse_search_query` | src/folio/app.py:5299 |
| `FolioApp._start_content_search` | `search_files` | src/folio/app.py:5323 |
| `FolioApp._start_explorer_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852, src/folio/app.py:3868, src/folio/app.py:3872, src/folio/app.py:3914 |
| `FolioApp._start_explorer_content_search` | `list_directory_split` | src/folio/app.py:3894 |
| `FolioApp._start_explorer_content_search` | `parse_search_query` | src/folio/app.py:3861 |
| `FolioApp._start_explorer_content_search` | `safe_is_dir` | src/folio/app.py:3879 |
| `FolioApp._start_explorer_content_search` | `search_directory_content` | src/folio/app.py:3924 |
| `FolioApp._start_explorer_find` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852, src/folio/app.py:4005, src/folio/app.py:4039 |
| `FolioApp._start_explorer_find` | `find_under_root` | src/folio/app.py:4048 |
| `FolioApp._start_explorer_find` | `list_directory_split` | src/folio/app.py:4023 |
| `FolioApp._start_explorer_find` | `parse_search_query` | src/folio/app.py:3998 |
| `FolioApp._start_explorer_find` | `safe_is_dir` | src/folio/app.py:4008 |
| `FolioApp.action_bash_cancel` | `BashDrawer.append_output` | src/folio/app.py:6630 |
| `FolioApp.action_bash_cancel` | `BashDrawer.refresh_header` | src/folio/app.py:6631 |
| `FolioApp.action_bash_cancel` | `BashRunner.cancel` | src/folio/app.py:6626 |
| `FolioApp.action_content_search` | `FolioApp.refresh_surfaces` | src/folio/app.py:5138, src/folio/app.py:5149 |
| `FolioApp.action_escape_back` | `FolioApp.action_toggle_log` | src/folio/app.py:5413, src/folio/app.py:5440 |
| `FolioApp.action_escape_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3413, src/folio/app.py:3819, src/folio/app.py:3852, src/folio/app.py:5388, src/folio/app.py:5393, src/folio/app.py:5399, src/folio/app.py:5417, src/folio/app.py:5433, src/folio/app.py:5443, src/folio/app.py:5459, src/folio/app.py:6457 |
| `FolioApp.action_escape_back` | `_SearchFolioTree.rebuild` | src/folio/app.py:5458 |
| `FolioApp.action_explorer_reveal_hit` | `FolioApp._explorer_load_dir` | src/folio/app.py:4239, src/folio/app.py:4241 |
| `FolioApp.action_explorer_reveal_hit` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.action_focus_ext_filter` | `parse_search_query` | src/folio/app.py:4675 |
| `FolioApp.action_focus_filter` | `FolioApp.refresh_surfaces` | src/folio/app.py:5120, src/folio/app.py:5126 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3340 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1793, src/folio/app.py:1806 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.load_folder` | src/folio/app.py:1870 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1860 |
| `FolioApp.action_jump_clipboard_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:1798, src/folio/app.py:1812, src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.action_jump_clipboard_path` | `detect_clipboard_path` | src/folio/app.py:1789 |
| `FolioApp.action_jump_clipboard_path` | `is_network_path` | src/folio/app.py:1466, src/folio/app.py:1481, src/folio/app.py:1487 |
| `FolioApp.action_jump_clipboard_path` | `probe_dir_access` | src/folio/app.py:1506 |
| `FolioApp.action_jump_clipboard_path` | `read_clipboard_text` | src/folio/app.py:1455 |
| `FolioApp.action_jump_clipboard_path` | `safe_is_dir` | src/folio/app.py:1499, src/folio/app.py:3334 |
| `FolioApp.action_jump_clipboard_path` | `safe_resolve` | src/folio/app.py:1502 |
| `FolioApp.action_nav_back` | `FolioApp._explorer_load_dir` | src/folio/app.py:1423 |
| `FolioApp.action_nav_back` | `FolioApp.load_folder` | src/folio/app.py:1428 |
| `FolioApp.action_nav_back` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1416 |
| `FolioApp.action_nav_back` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.action_nav_back` | `is_network_path` | src/folio/app.py:1380 |
| `FolioApp.action_nav_back` | `probe_dir_access` | src/folio/app.py:1401 |
| `FolioApp.action_nav_back` | `safe_is_dir` | src/folio/app.py:1390 |
| `FolioApp.action_nav_back` | `safe_resolve` | src/folio/app.py:1395 |
| `FolioApp.action_nav_forward` | `FolioApp._explorer_load_dir` | src/folio/app.py:1423 |
| `FolioApp.action_nav_forward` | `FolioApp.load_folder` | src/folio/app.py:1428 |
| `FolioApp.action_nav_forward` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1416 |
| `FolioApp.action_nav_forward` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.action_nav_forward` | `is_network_path` | src/folio/app.py:1380 |
| `FolioApp.action_nav_forward` | `probe_dir_access` | src/folio/app.py:1401 |
| `FolioApp.action_nav_forward` | `safe_is_dir` | src/folio/app.py:1390 |
| `FolioApp.action_nav_forward` | `safe_resolve` | src/folio/app.py:1395 |
| `FolioApp.action_new_file` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831 |
| `FolioApp.action_new_file` | `FolioApp.action_next_content_match` | src/folio/app.py:6168 |
| `FolioApp.action_new_file` | `FolioApp.refresh_surfaces` | src/folio/app.py:6196 |
| `FolioApp.action_new_file` | `safe_create_file` | src/folio/app.py:6179 |
| `FolioApp.action_new_folder` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831 |
| `FolioApp.action_new_folder` | `FolioApp._explorer_load_dir` | src/folio/app.py:6245 |
| `FolioApp.action_new_folder` | `FolioApp.action_prev_content_match` | src/folio/app.py:6218 |
| `FolioApp.action_new_folder` | `safe_create_folder` | src/folio/app.py:6229 |
| `FolioApp.action_next_content_match` | `FolioApp.refresh_surfaces` | src/folio/app.py:5227, src/folio/app.py:5247, src/folio/app.py:5264 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:2406 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._dispatch_pin_health_refresh` | src/folio/app.py:6277 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._dispatch_places_refresh` | src/folio/app.py:6278 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831, src/folio/app.py:6294 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._explorer_load_dir` | src/folio/app.py:6295 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._start_explorer_content_search` | src/folio/app.py:6301 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp._start_explorer_find` | src/folio/app.py:6303 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:6281 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2382 |
| `FolioApp.action_open_fullscreen_bash` | `FolioApp.refresh_surfaces` | src/folio/app.py:2408, src/folio/app.py:6287, src/folio/app.py:6299, src/folio/app.py:6309, src/folio/app.py:6316, src/folio/app.py:6329 |
| `FolioApp.action_open_fullscreen_bash` | `_SearchFolioTree.rebuild` | src/folio/app.py:6328 |
| `FolioApp.action_open_fullscreen_bash` | `build_interactive_argv` | src/folio/app.py:6687 |
| `FolioApp.action_open_fullscreen_bash` | `detect_clipboard_path` | src/folio/app.py:1514 |
| `FolioApp.action_open_fullscreen_bash` | `list_directory_split` | src/folio/app.py:2390 |
| `FolioApp.action_open_fullscreen_bash` | `read_clipboard_text` | src/folio/app.py:1455 |
| `FolioApp.action_open_fullscreen_bash` | `safe_is_dir` | src/folio/app.py:2379, src/folio/app.py:2381, src/folio/app.py:6677, src/folio/app.py:6681 |
| `FolioApp.action_path_jump` | `BookmarkStore.all_roots_by_frecency` | src/folio/app.py:1837 |
| `FolioApp.action_path_jump` | `detect_clipboard_path` | src/folio/app.py:1840 |
| `FolioApp.action_path_jump` | `read_clipboard_text` | src/folio/app.py:1455 |
| `FolioApp.action_prev_content_match` | `FolioApp.refresh_surfaces` | src/folio/app.py:5227, src/folio/app.py:5247, src/folio/app.py:5264 |
| `FolioApp.action_restore_dismissed_places` | `BookmarkStore.restore_dismissed_places` | src/folio/app.py:1772 |
| `FolioApp.action_restore_dismissed_places` | `FolioApp._dispatch_places_refresh` | src/folio/app.py:1780 |
| `FolioApp.action_send_to_tool` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831 |
| `FolioApp.action_send_to_tool` | `build_adhoc_command_spec` | src/folio/app.py:5828 |
| `FolioApp.action_send_to_tool` | `build_tool_argv` | src/folio/app.py:5840 |
| `FolioApp.action_send_to_tool` | `safe_is_dir` | src/folio/app.py:5801 |
| `FolioApp.action_toggle_bash_drawer` | `FolioApp.refresh_surfaces` | src/folio/app.py:6457, src/folio/app.py:6477 |
| `FolioApp.action_toggle_command_shell` | `FolioApp.refresh_surfaces` | src/folio/app.py:6716 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1612, src/folio/app.py:1627 |
| `FolioApp.action_toggle_explorer_places_rail` | `FolioApp.refresh_surfaces` | src/folio/app.py:1606, src/folio/app.py:1614, src/folio/app.py:1621, src/folio/app.py:1629 |
| `FolioApp.action_toggle_explorer_places_rail` | `detect_clipboard_path` | src/folio/app.py:1514 |
| `FolioApp.action_toggle_explorer_places_rail` | `read_clipboard_text` | src/folio/app.py:1455 |
| `FolioApp.action_toggle_log` | `FolioApp.refresh_surfaces` | src/folio/app.py:6725, src/folio/app.py:6730 |
| `FolioApp.action_toggle_search_regex` | `FolioApp.refresh_surfaces` | src/folio/app.py:5158 |
| `FolioApp.action_toggle_search_regex` | `_SearchFolioTree.rebuild` | src/folio/app.py:5157 |
| `FolioApp.dismiss_smart_place` | `BookmarkStore.dismiss_place` | src/folio/app.py:1730 |
| `FolioApp.dismiss_smart_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1739 |
| `FolioApp.dismiss_smart_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1746 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp._explorer_load_dir` | src/folio/app.py:3340 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1637, src/folio/app.py:1668 |
| `FolioApp.explorer_activate_places_rail_item` | `FolioApp.refresh_surfaces` | src/folio/app.py:1671, src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.explorer_activate_places_rail_item` | `is_network_path` | src/folio/app.py:1466, src/folio/app.py:1481, src/folio/app.py:1487 |
| `FolioApp.explorer_activate_places_rail_item` | `probe_dir_access` | src/folio/app.py:1506 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_is_dir` | src/folio/app.py:1499, src/folio/app.py:3334 |
| `FolioApp.explorer_activate_places_rail_item` | `safe_resolve` | src/folio/app.py:1502 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.dismiss_smart_place` | src/folio/app.py:1767 |
| `FolioApp.explorer_dismiss_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1753 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3347 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:3389 |
| `FolioApp.explorer_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:3356, src/folio/app.py:3386 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:3378 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:3090 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2866 |
| `FolioApp.explorer_move_center` | `FolioApp.refresh_surfaces` | src/folio/app.py:3221 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:3299 |
| `FolioApp.explorer_move_parent` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:3277 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:3761 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:3787 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.refresh_surfaces` | src/folio/app.py:3852 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:3778 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp._dispatch_pin_health_refresh` | src/folio/app.py:1718 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1682, src/folio/app.py:1701, src/folio/app.py:1717 |
| `FolioApp.explorer_pin_selected_place` | `FolioApp.refresh_surfaces` | src/folio/app.py:1704, src/folio/app.py:1722 |
| `FolioApp.explorer_pin_selected_place` | `is_network_path` | src/folio/app.py:1466, src/folio/app.py:1481, src/folio/app.py:1487 |
| `FolioApp.explorer_pin_selected_place` | `probe_dir_access` | src/folio/app.py:1506 |
| `FolioApp.explorer_pin_selected_place` | `safe_is_dir` | src/folio/app.py:1499 |
| `FolioApp.explorer_pin_selected_place` | `safe_resolve` | src/folio/app.py:1502 |
| `FolioApp.explorer_places_rail_items` | `is_network_path` | src/folio/app.py:1547, src/folio/app.py:1572, src/folio/app.py:1579 |
| `FolioApp.explorer_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:3661 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:3329 |
| `FolioApp.explorer_select_parent_path` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:3322 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:3090 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2866 |
| `FolioApp.explorer_toggle_mark` | `FolioApp.refresh_surfaces` | src/folio/app.py:3550, src/folio/app.py:3564 |
| `FolioApp.load_folder` | `BashRunner.cancel` | src/folio/app.py:1992 |
| `FolioApp.load_folder` | `BookmarkStore.group_for_path` | src/folio/app.py:2033 |
| `FolioApp.load_folder` | `FolioApp.refresh_surfaces` | src/folio/app.py:2040, src/folio/app.py:3852 |
| `FolioApp.load_folder` | `_SearchFolioTree.rebuild` | src/folio/app.py:2039 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:1972 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:1975 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:1995 |
| `FolioApp.on_bash_finished_message` | `BashDrawer.append_output` | src/folio/app.py:6581 |
| `FolioApp.on_bash_finished_message` | `BashDrawer.refresh_header` | src/folio/app.py:6611 |
| `FolioApp.on_bash_finished_message` | `FolioApp._explorer_load_dir` | src/folio/app.py:6602 |
| `FolioApp.on_bash_finished_message` | `FolioApp.pane_b_load_dir` | src/folio/app.py:6598 |
| `FolioApp.on_bash_finished_message` | `safe_is_dir` | src/folio/app.py:6592 |
| `FolioApp.on_bash_output_message` | `BashDrawer.append_output` | src/folio/app.py:6570 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:3090 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2866 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:3086 |
| `FolioApp.on_explorer_content_event_message` | `FolioApp._refresh_explorer_dossier` | src/folio/app.py:3959 |
| `FolioApp.on_explorer_content_event_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:3964, src/folio/app.py:3975 |
| `FolioApp.on_explorer_content_event_message` | `parse_search_query` | src/folio/app.py:4675 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2866 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2992 |
| `FolioApp.on_input_changed` | `FolioApp.refresh_surfaces` | src/folio/app.py:5080 |
| `FolioApp.on_input_changed` | `_SearchFolioTree.rebuild` | src/folio/app.py:5079 |
| `FolioApp.on_input_changed` | `parse_search_query` | src/folio/app.py:4675 |
| `FolioApp.on_input_submitted` | `FolioApp._start_content_search` | src/folio/app.py:5107 |
| `FolioApp.on_input_submitted` | `FolioApp._start_explorer_content_search` | src/folio/app.py:5098 |
| `FolioApp.on_input_submitted` | `FolioApp._start_explorer_find` | src/folio/app.py:5102 |
| `FolioApp.on_input_submitted` | `FolioApp.submit_bash_drawer_command` | src/folio/app.py:5092 |
| `FolioApp.on_key` | `BashDrawer.step_history` | src/folio/app.py:1936 |
| `FolioApp.on_key` | `FolioApp.action_bash_cancel` | src/folio/app.py:1929 |
| `FolioApp.on_key` | `FolioApp.refresh_surfaces` | src/folio/app.py:1955 |
| `FolioApp.on_pane_b_access_probe_message` | `FolioApp._preview_for` | src/folio/app.py:2674 |
| `FolioApp.on_pane_b_access_probe_message` | `list_directory_split` | src/folio/app.py:2643 |
| `FolioApp.on_pin_health_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1229 |
| `FolioApp.on_places_discovered_message` | `FolioApp.explorer_places_rail_items` | src/folio/app.py:1316 |
| `FolioApp.on_places_discovered_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:1319 |
| `FolioApp.on_places_discovered_message` | `is_network_path` | src/folio/app.py:1310, src/folio/app.py:1466 |
| `FolioApp.on_unmount` | `BashRunner.cancel` | src/folio/app.py:1153, src/folio/app.py:1160 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_load_dir` | src/folio/app.py:3340 |
| `FolioApp.open_drive_anchor` | `FolioApp.load_folder` | src/folio/app.py:1917 |
| `FolioApp.open_drive_anchor` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1909 |
| `FolioApp.open_drive_anchor` | `FolioApp.refresh_surfaces` | src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.open_drive_anchor` | `probe_dir_access` | src/folio/app.py:1897 |
| `FolioApp.open_drive_anchor` | `safe_is_dir` | src/folio/app.py:1883, src/folio/app.py:3334 |
| `FolioApp.open_drive_anchor` | `safe_resolve` | src/folio/app.py:1892 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp._explorer_load_dir` | src/folio/app.py:3340 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.load_folder` | src/folio/app.py:2707 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2699 |
| `FolioApp.open_folder_in_active_pane` | `FolioApp.refresh_surfaces` | src/folio/app.py:2695, src/folio/app.py:3819, src/folio/app.py:3852 |
| `FolioApp.open_folder_in_active_pane` | `is_network_path` | src/folio/app.py:1466, src/folio/app.py:1481, src/folio/app.py:1487 |
| `FolioApp.open_folder_in_active_pane` | `probe_dir_access` | src/folio/app.py:1506 |
| `FolioApp.open_folder_in_active_pane` | `safe_is_dir` | src/folio/app.py:1499, src/folio/app.py:3334 |
| `FolioApp.open_folder_in_active_pane` | `safe_resolve` | src/folio/app.py:1502 |
| `FolioApp.pane_b_drill_in` | `FolioApp.pane_b_load_dir` | src/folio/app.py:2446 |
| `FolioApp.pane_b_drill_in` | `FolioApp.refresh_surfaces` | src/folio/app.py:5372 |
| `FolioApp.pane_b_load_dir` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:2371 |
| `FolioApp.pane_b_load_dir` | `FolioApp.refresh_surfaces` | src/folio/app.py:2373 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:2351 |
| `FolioApp.pane_b_load_dir` | `probe_dir_access` | src/folio/app.py:2335 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:2326 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:2330 |
| `FolioApp.pane_b_select_all` | `FolioApp.refresh_surfaces` | src/folio/app.py:2545 |
| `FolioApp.refresh_surfaces` | `BashDrawer.refresh_header` | src/folio/app.py:4896 |
| `FolioApp.refresh_surfaces` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831, src/folio/app.py:4924 |
| `FolioApp.refresh_surfaces` | `FolioApp._preview_for` | src/folio/app.py:2674, src/folio/app.py:5009 |
| `FolioApp.refresh_surfaces` | `FolioApp._refresh_explorer_dossier` | src/folio/app.py:4969 |
| `FolioApp.refresh_surfaces` | `list_directory_split` | src/folio/app.py:2643 |
| `FolioApp.refresh_surfaces` | `parse_search_query` | src/folio/app.py:4675 |
| `FolioApp.submit_bash_drawer_command` | `BashDrawer.append_output` | src/folio/app.py:6492, src/folio/app.py:6510, src/folio/app.py:6520 |
| `FolioApp.submit_bash_drawer_command` | `BashDrawer.refresh_header` | src/folio/app.py:6533 |
| `FolioApp.submit_bash_drawer_command` | `BashRunner.cancel` | src/folio/app.py:6523 |
| `FolioApp.submit_bash_drawer_command` | `BashRunner.run_command` | src/folio/app.py:6554 |
| `FolioApp.submit_bash_drawer_command` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2831 |
| `FolioApp.submit_bash_drawer_command` | `expand_bash_placeholders` | src/folio/app.py:6501 |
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
| `QuickDock.action_activate_item` | `FolioApp.open_folder_in_active_pane` | src/folio/widgets.py:188 |
| `QuickDock.action_activate_item` | `safe_is_dir` | src/folio/widgets.py:180 |
| `QuickDock.on_click` | `FolioApp.open_drive_anchor` | src/folio/widgets.py:230, src/folio/widgets.py:235 |
| `QuickDock.on_click` | `QuickDock.action_activate_item` | src/folio/widgets.py:240 |
| `_SearchFolioTree.rebuild` | `filter_tree_rows` | src/folio/app.py:318, src/folio/app.py:327 |
| `_SearchFolioTree.rebuild` | `parse_search_query` | src/folio/app.py:317, src/folio/app.py:326 |
| `build_adhoc_command_spec` | `build_adhoc_bash_spec` | src/folio/tools.py:404 |
| `build_adhoc_command_spec` | `detect_bash_backend` | src/folio/tools.py:400 |
| `build_bash_command_argv` | `to_wsl_path` | src/folio/bash_runner.py:303 |
| `build_interactive_argv` | `to_wsl_path` | src/folio/bash_runner.py:318 |
| `build_match_centered_preview` | `to_native_path` | src/folio/search.py:2173 |
| `build_tool_argv` | `build_bash_command_argv` | src/folio/tools.py:321 |
| `build_tool_argv` | `detect_bash_backend` | src/folio/tools.py:298 |
| `build_tool_argv` | `expand_bash_placeholders` | src/folio/tools.py:307 |
| `build_tool_argv` | `to_wsl_path` | src/folio/tools.py:232 |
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
| `expand_bash_placeholders` | `to_wsl_path` | src/folio/bash_runner.py:247 |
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

- `AddFolderModal._submit`: src/folio/app.py:558, src/folio/app.py:562
- `BookmarkStore.group_for_path`: src/folio/app.py:5652
- `BookmarkStore.is_pinned`: src/folio/app.py:5710
- `BookmarkStore.relink_path`: src/folio/app.py:5530
- `FolioApp._dispatch_pin_health_refresh`: src/folio/app.py:1109, src/folio/app.py:4165, src/folio/app.py:5536, src/folio/app.py:5666, src/folio/app.py:5720
- `FolioApp._dispatch_places_refresh`: src/folio/app.py:1110
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:3150, src/folio/app.py:4212, src/folio/app.py:5638
- `FolioApp._explorer_load_dir`: src/folio/app.py:2848, src/folio/app.py:2850, src/folio/app.py:3151, src/folio/app.py:3408, src/folio/app.py:4213, src/folio/app.py:5668, src/folio/app.py:5722
- `FolioApp._refresh_explorer_dossier`: src/folio/app.py:4087, src/folio/app.py:5049
- `FolioApp._resolve_startup_folder`: src/folio/app.py:1094, src/folio/app.py:1104
- `FolioApp._seed_pane_b_path`: src/folio/app.py:2723
- `FolioApp._start_explorer_content_search`: src/folio/app.py:4197, src/folio/app.py:4215
- `FolioApp._start_explorer_find`: src/folio/app.py:4186, src/folio/app.py:4199, src/folio/app.py:4217
- `FolioApp.action_explorer_reveal_hit`: src/folio/explorer_widgets.py:186, src/folio/explorer_widgets.py:924
- `FolioApp.action_send_to_tool`: src/folio/app.py:5780
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:651
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:630
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:175, src/folio/explorer_widgets.py:188
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:657, src/folio/explorer_widgets.py:956, src/folio/widgets.py:1800
- `FolioApp.explorer_places_rail_items`: src/folio/app.py:1100, src/folio/app.py:4136
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:672, src/folio/explorer_widgets.py:953
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:660, src/folio/explorer_widgets.py:941
- `FolioApp.load_folder`: src/folio/app.py:1106, src/folio/app.py:4162, src/folio/app.py:5476, src/folio/app.py:5496, src/folio/app.py:5537, src/folio/app.py:5700
- `FolioApp.open_folder_in_active_pane`: src/folio/app.py:5521
- `FolioApp.pane_b_drill_in`: src/folio/widgets.py:1566, src/folio/widgets.py:1569
- `FolioApp.pane_b_load_dir`: src/folio/app.py:2459, src/folio/app.py:2586, src/folio/app.py:2726, src/folio/app.py:5470, src/folio/app.py:5691
- `FolioApp.pane_b_select_all`: src/folio/widgets.py:1581
- `FolioApp.refresh_surfaces`: src/folio/app.py:1101, src/folio/app.py:1114, src/folio/app.py:2061, src/folio/app.py:2080, src/folio/app.py:2421, src/folio/app.py:2431, src/folio/app.py:2486, src/folio/app.py:2505, src/folio/app.py:2515, src/folio/app.py:2528, src/folio/app.py:2574, src/folio/app.py:2583, src/folio/app.py:2589, src/folio/app.py:2683, src/folio/app.py:2719, src/folio/app.py:2727, src/folio/app.py:2746, src/folio/app.py:2753, src/folio/app.py:3153, src/folio/app.py:3173, src/folio/app.py:3189, src/folio/app.py:3235, src/folio/app.py:3252, src/folio/app.py:3270, src/folio/app.py:3403, src/folio/app.py:3593, src/folio/app.py:3607, src/folio/app.py:3617, src/folio/app.py:3643, src/folio/app.py:3714, src/folio/app.py:3730, src/folio/app.py:4092, src/folio/app.py:4100, src/folio/app.py:4144, src/folio/app.py:4164, src/folio/app.py:4188, src/folio/app.py:4201, src/folio/app.py:4219, src/folio/app.py:4657, src/folio/app.py:5030, src/folio/app.py:5039, src/folio/app.py:5342, src/folio/app.py:5346, src/folio/app.py:5353, src/folio/app.py:5505, src/folio/app.py:5567, src/folio/app.py:5593, src/folio/app.py:5610, src/folio/app.py:5670, src/folio/app.py:5724, src/folio/app.py:5968, src/folio/app.py:6106, src/folio/app.py:6273, src/folio/app.py:6359, src/folio/app.py:6384, src/folio/app.py:6393, src/folio/app.py:6401, src/folio/widgets.py:1169, src/folio/widgets.py:1177, src/folio/widgets.py:1190
- `FolioCommands._items`: src/folio/app.py:643, src/folio/app.py:648
- `FuzzyWorkspaceHubModal._highlighted_path`: src/folio/op_modals.py:692, src/folio/op_modals.py:702, src/folio/op_modals.py:808
- `FuzzyWorkspaceHubModal._rebuild`: prototypes/evolution-r2/folio_evo_proto.py:125, prototypes/evolution-r2/folio_evo_proto.py:158, prototypes/evolution-r2/folio_evo_proto.py:166, src/folio/op_modals.py:521, src/folio/op_modals.py:688, src/folio/op_modals.py:749
- `FuzzyWorkspaceHubModal.action_archive_selected`: src/folio/op_modals.py:810
- `FuzzyWorkspaceHubModal.action_relink_selected`: src/folio/op_modals.py:812
- `FuzzyWorkspaceHubModal.action_rename_group`: src/folio/app.py:5519
- `PathJumpModal._rebuild_options`: src/folio/op_modals.py:1788, src/folio/op_modals.py:2038
- `PathJumpModal._submit_path`: src/folio/op_modals.py:2046, src/folio/op_modals.py:2049, src/folio/op_modals.py:2067, src/folio/op_modals.py:2070, src/folio/op_modals.py:2072, src/folio/op_modals.py:2079
- `PathJumpModal.action_jump_clipboard`: src/folio/op_modals.py:1733
- `_SearchFolioTree.rebuild`: prototypes/ui-redesign/folio_proto.py:1120, prototypes/ui-redesign/folio_proto.py:972, src/folio/app.py:2060, src/folio/app.py:2072, src/folio/app.py:5352, src/folio/app.py:6358
- `detect_bash_backend`: src/folio/app.py:1002
- `is_network_path`: src/folio/app.py:1823, src/folio/op_modals.py:2059
- `list_system_anchors`: src/folio/app.py:4171, src/folio/app.py:911
- `plan_extract`: src/folio/op_modals.py:1127
- `plan_transfer`: src/folio/op_modals.py:341
- `plan_zip`: src/folio/op_modals.py:940
- `safe_is_dir`: src/folio/app.py:1831, src/folio/app.py:2841, src/folio/app.py:2844, src/folio/app.py:2847, src/folio/app.py:4161, src/folio/app.py:5687, src/folio/app.py:5917, src/folio/app.py:5921, src/folio/app.py:5925, src/folio/app.py:5928
- `safe_rename`: src/folio/app.py:6120
- `safe_resolve`: src/folio/app.py:2840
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
- `src/folio/app.py:4459` — parameter `force: bool` not in graph
- `src/folio/tools.py:382` — parameter `platform_name: str | None` not in graph
- `src/folio/tools.py:382` — parameter `which: Callable[[str], str | None] | None` not in graph
- `src/folio/tools.py:382` — parameter `exists_fn: Callable[[str], bool] | None` not in graph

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
- `src/folio/app.py:2928` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:152` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:604` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:417` — `source_path`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:446` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:470` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:1105` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:1105` — `which`: graph `Optional[object]` vs code `Callable[[str], str | None] | None`
- `src/folio/fileops.py:1105` — `run_cmd`: graph `Optional[object]` vs code `Callable[..., object]`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph `Optional[object]` vs code `Callable[[str], None]`
- `src/folio/widgets.py:200` — `event`: graph `object` vs code `events.Click`
- `src/folio/widgets.py:1583` — `event`: graph `object` vs code `events.Click`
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
- `src/folio/bash_runner.py:101` — `which`: graph `Optional[Callable]` vs code `Callable[[str], str | None] | None`
- `src/folio/bash_runner.py:101` — `env`: graph `Optional[Mapping]` vs code `Mapping[str, str] | None`
- `src/folio/bash_runner.py:101` — `exists_fn`: graph `Optional[Callable]` vs code `Callable[[str], bool] | None`
- `src/folio/bash_runner.py:441` — `on_output`: graph `Optional[Callable]` vs code `Callable[[int, str], None] | None`
- `src/folio/bash_runner.py:441` — `on_finish`: graph `Optional[Callable]` vs code `Callable[[BashRunResult], None] | None`
- `src/folio/tools.py:382` — `backend`: graph `Optional[BashBackend]` vs code `BashBackend | None | object`
- `src/folio/tools.py:275` — `which`: graph `Optional[Callable]` vs code `Callable[[str], str | None] | None`
- `src/folio/tools.py:275` — `bash_backend`: graph `Optional[BashBackend]` vs code `BashBackend | None | object`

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
- `src/folio/app.py:312` — `preserve`: graph no default vs code default `True`
- `src/folio/bash_runner.py:101` — `platform_name`: graph no default vs code default `None`
- `src/folio/bash_runner.py:101` — `which`: graph no default vs code default `None`
- `src/folio/bash_runner.py:101` — `env`: graph no default vs code default `None`
- `src/folio/bash_runner.py:101` — `exists_fn`: graph no default vs code default `None`
- `src/folio/bash_runner.py:218` — `path`: graph no default vs code default `''`
- `src/folio/bash_runner.py:218` — `dir_path`: graph no default vs code default `''`
- `src/folio/bash_runner.py:218` — `marked`: graph no default vs code default `()`
- `src/folio/bash_runner.py:218` — `backend_kind`: graph no default vs code default `'posix-bash'`
- `src/folio/bash_runner.py:296` — `cwd`: graph no default vs code default `''`
- `src/folio/bash_runner.py:311` — `cwd`: graph no default vs code default `''`
- `src/folio/bash_runner.py:441` — `on_output`: graph no default vs code default `None`
- `src/folio/bash_runner.py:441` — `on_finish`: graph no default vs code default `None`
- `src/folio/bash_runner.py:657` — `up_to_generation`: graph no default vs code default `None`
- `src/folio/tools.py:359` — `mode`: graph no default vs code default `'capture'`
- `src/folio/tools.py:359` — `use_marked`: graph no default vs code default `False`
- `src/folio/tools.py:382` — `preferred_shell`: graph no default vs code default `'bash'`
- `src/folio/tools.py:382` — `mode`: graph no default vs code default `'capture'`
- `src/folio/tools.py:382` — `use_marked`: graph no default vs code default `False`
- `src/folio/tools.py:382` — `backend`: graph no default vs code default `_UNSET`
- `src/folio/tools.py:275` — `platform_name`: graph no default vs code default `None`
- `src/folio/tools.py:275` — `which`: graph no default vs code default `None`
- `src/folio/tools.py:275` — `bash_backend`: graph no default vs code default `_UNSET`
- `src/folio/widgets.py:2321` — `running`: graph no default vs code default `False`
- `src/folio/widgets.py:2321` — `last_exit`: graph no default vs code default `None`
- `src/folio/widgets.py:2321` — `shell_pref`: graph no default vs code default `'bash'`
- `src/folio/widgets.py:2387` — `is_command_echo`: graph no default vs code default `False`
- `src/folio/app.py:6461` — `allow_in_input`: graph no default vs code default `True`
- `src/folio/app.py:5782` — `initial_query`: graph no default vs code default `''`

## Output type mismatch

- `src/folio/fs_safe.py:137` — graph `Optional[object]` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:222` — graph `str` vs code `AccessState`
- `src/folio/fs_safe.py:327` — graph `str` vs code `AccessState`
- `src/folio/explorer.py:483` — graph `None` vs code `FindFinished`
- `src/folio/explorer_widgets.py:1387` — graph `None` vs code `Text`
- `src/folio/app.py:2321` — graph `None` vs code `bool`
- `src/folio/widgets.py:589` — graph `None` vs code `Text`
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
- `src/folio/app.py:1059` — graph `None` vs code `ComposeResult`
- `src/folio/app.py:4289` — graph `None` vs code `FilePreview | None`
- `src/folio/app.py:571` — graph `list[tuple[str, str,` vs code `list[tuple[str, str, object]]`
- `src/folio/bash_runner.py:101` — graph `None` vs code `BashBackend | None`
- `src/folio/bash_runner.py:175` — graph `None` vs code `str`
- `src/folio/bash_runner.py:218` — graph `None` vs code `str`
- `src/folio/bash_runner.py:277` — graph `None` vs code `str`
- `src/folio/bash_runner.py:296` — graph `None` vs code `list[str]`
- `src/folio/bash_runner.py:311` — graph `None` vs code `list[str]`
- `src/folio/bash_runner.py:441` — graph `None` vs code `BashRunResult`
- `src/folio/bash_runner.py:657` — graph `None` vs code `bool`
- `src/folio/tools.py:359` — graph `None` vs code `ToolSpec`
- `src/folio/tools.py:382` — graph `None` vs code `ToolSpec`
- `src/folio/tools.py:275` — graph `tuple[list[str],` vs code `tuple[list[str], str]`
- `src/folio/widgets.py:2302` — graph `None` vs code `ComposeResult`
- `src/folio/app.py:1044` — graph `None` vs code `bool`

## Info: nodes replaced by a later graph (`--layered`)

- `graphs` — 13 replaced by a later graph: `MillerParentPane.render`, `MillerParentPane.on_click`, `FolioApp.explorer_move_parent`, `find_under_root`, `ExplorerFilesFinderPane.render`, `FolioApp.refresh_surfaces`, `FolioApp.action_escape_back`, `FolioApp.explorer_open_in_workbench`, `KeyLegendBar.render`, `FolioApp.compose`, `FolioApp.on_input_submitted`, `FolioApp.on_unmount`, `FolioCommands._items`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:438` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
