# Rulings, increment 1

All 9 findings from the independent Stage E3 design and security review were verified and ruled `fixed` by targeted updates to `01-requirements.md`, `interfaces.md`, and `graph.md` before Stage E4.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `src/folio/fs_safe.py` to_native_path, `src/folio/explorer.py` list_directory_split and find_under_root |
| F-2 | E3 | BLOCKER | fixed | `src/folio/fs_safe.py` safe_resolve/safe_is_dir/safe_exists/safe_stat, `src/folio/explorer.py` list_directory_split and find_under_root |
| F-3 | E3 | BLOCKER | fixed | `src/folio/fs_safe.py` PathHealthCache, `src/folio/explorer.py` probe_folder_access_map |
| F-4 | E3 | BLOCKER | fixed | `src/folio/app.py` _explorer_highlighted_folder/explorer_select_all/explorer_move_parent/explorer_toggle_mark, `src/folio/explorer_widgets.py` MillerCurrentPane.render |
| F-5 | E3 | BLOCKER | fixed | `src/folio/app.py` _explorer_dispatch_right_listing/_explorer_dispatch_access_probe/on_explorer_access_probe_message/explorer_drill_in/_explorer_load_dir |
| F-6 | E3 | MAJOR | fixed | `src/folio/fs_safe.py` is_network_path, `src/folio/explorer.py` list_system_anchors |
| F-7 | E3 | MAJOR | fixed | `src/folio/app.py` FolioApp.CSS, `src/folio/explorer_widgets.py` ExplorerFilesFinderPane.render |
| F-8 | E3 | MAJOR | fixed | `src/folio/app.py` _seed_pane_b_path/_resolve_startup_folder/load_folder, `src/folio/explorer.py` list_directory_split, `src/folio/fs_safe.py` probe_dir_access |
| F-9 | E3 | MINOR | fixed | `src/folio/explorer_widgets.py` MillerCurrentPane.render and MillerParentPane.render |
| F-10 | E5 | MAJOR | fixed | `src/folio/explorer_widgets.py` _single_line and Explorer pane renderers |
| F-11 | E5 | MAJOR | fixed | `src/folio/explorer_widgets.py` _pinned_group_for and MillerParentPane.render, `src/folio/app.py` explorer_select_parent_path |
| F-12 | E5 | MAJOR | fixed | `src/folio/fs_safe.py` is_network_path |
| F-13 | E5 | MINOR | fixed | `src/folio/app.py` pane_b_refresh, _refresh_pane_b_dossier, _start_explorer_find, _spawn_explorer_preview_worker |
| F-14 | E5 | MINOR | fixed | `tests/test_inc1_core.py` test_r_net_007_scan_handle_closed_even_when_iteration_fails, `tests/test_inc1_ui.py` test_r_net_009_load_folder_oserror_and_resolve_runtime_error |
