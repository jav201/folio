# Rulings, folio v2.4, increment 3

All nine E3 design-and-security findings (4 BLOCKER, 4 MAJOR, 1 MINOR) were accepted and resolved in `01-requirements.md`, `interfaces.md`, and `graph.md` prior to re-running E1..E3 and starting E4.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `src/folio/app.py` FolioApp._clipboard_shortcut_blocked |
| F-2 | E3 | BLOCKER | fixed | `src/folio/app.py` FolioApp.action_paste_op |
| F-3 | E3 | BLOCKER | fixed | `src/folio/widgets.py` KeyLegendBar.render |
| F-4 | E3 | BLOCKER | fixed | `src/folio/app.py` FolioApp.action_escape_back |
| F-5 | E3 | MAJOR | fixed | `src/folio/app.py` FolioApp.action_paste_op |
| F-6 | E3 | MAJOR | fixed | `src/folio/app.py` FolioApp._collect_transfer_sources |
| F-7 | E3 | MAJOR | fixed | `src/folio/widgets.py` DossierInspector._build_text |
| F-8 | E3 | MAJOR | fixed | `src/folio/op_modals.py` audit_keymap_coverage |
| F-9 | E3 | MINOR | fixed | `src/folio/app.py` FolioCommands._items |
| F-10 | E5 | MAJOR | fixed | `src/folio/app.py` FolioApp._collect_transfer_sources |
| F-11 | E5 | MINOR | fixed | `tests/test_v24_inc3_clipboard_and_help.py` CWE-150 & Input edit assertions |
| F-12 | E5 | MINOR | fixed | `.dev-flow-v2.4/inc-3/02-test-cases-core.md` full-vs-partial honesty audit |
| F-13 | E5 | MINOR | fixed | `src/folio/app.py` FolioApp.action_paste_op._worker |
| F-14 | E5 | MINOR | fixed | `src/folio/op_modals.py` audit_keymap_coverage |
| F-15 | E5 | MINOR | fixed | `src/folio/widgets.py` CockpitConsole.refresh_cockpit |
