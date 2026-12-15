# Rulings, v2.1 increment 1

All 10 Stage E3 findings (`F-1` through `F-10`) were resolved before implementation. All 6 Stage E5 BLOCKER/MAJOR findings (`F-11` through `F-16`) plus MINOR findings `F-17` and `F-19` were fixed test-first; `F-18` (MINOR, `Ctrl+R` in `#bash-input`) is deferred to the backlog.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`on_mount`, `action_rescan`, `on_app_focus`) |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`_apply_quiet_fs_changes`) |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`KeyLegendBar.render`) |
| F-4 | E3 | MAJOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`action_new_folder`, `_paths_overlap`) |
| F-5 | E3 | MAJOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`_dispatch_fs_watch_poll`, `on_fs_watch_change_message`, `on_bash_finished_message`) |
| F-6 | E3 | MAJOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`is_watchable_local_dir`, `capture_dir_snapshot`, `detect_changed_dirs`) |
| F-7 | E3 | MAJOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`MillerCurrentPane.render`) |
| F-8 | E3 | MAJOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`TopBar.on_click`, `_render_top_bar`) |
| F-9 | E3 | MINOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`_insert_workbench_created_entry`) |
| F-10 | E3 | MINOR | fixed | `.dev-flow-v2.1/inc-1/interfaces.md` and `graph.md` (`action_rescan`, `action_open_fullscreen_bash`) |
| F-11 | E5 | BLOCKER | fixed | `src/folio/app.py` (`FolioApp.action_rescan` modal guard removed, `tests/test_journeys.py` added to `suite.json`) |
| F-12 | E5 | MAJOR | fixed | `src/folio/app.py` (`FolioApp._render_top_bar`), `src/folio/widgets.py` (`TopBar.on_resize`), `interfaces.md`, `graph.md` |
| F-13 | E5 | MAJOR | fixed | `src/folio/app.py` (`FolioApp.on_fs_watch_change_message`), `interfaces.md`, `graph.md` |
| F-14 | E5 | MAJOR | fixed | `src/folio/fs_watch.py` (`_classify_dir_entry` skips POSIX `DirEntry.stat`) |
| F-15 | E5 | MAJOR | fixed | `src/folio/app.py` (`FolioApp._scan_single_dir_metadata`), `interfaces.md`, `graph.md` |
| F-16 | E5 | MAJOR | fixed | `src/folio/fs_watch.py` (`_resolves_through_linux_remote_mount`, `capture_dir_snapshot`), `interfaces.md`, `graph.md` |
| F-17 | E5 | MINOR | fixed | `src/folio/app.py` (`FolioApp.action_new_folder` Pane B overlap guard), `interfaces.md`, `graph.md` |
| F-18 | E5 | MINOR | deferred | `src/folio/app.py` (`FolioApp.BINDINGS` `ctrl+r` inside `#bash-input`) |
| F-19 | E5 | MINOR | fixed | `tests/test_v21_inc1_core.py`, `tests/test_v21_inc1_ui.py`, `02-test-cases-core.md`, `02-test-cases-ui.md` |
