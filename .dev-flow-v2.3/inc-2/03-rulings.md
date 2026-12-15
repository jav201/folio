# Rulings, increment 2

All 7 Stage E3 design & security findings (`F-1`..`F-7`: 2 BLOCKER, 4 MAJOR, 1 MINOR — all `design-gap`) from independent reviewer (`939027a1`) were ruled `fixed` and resolved across `01-requirements.md`, `graph.md`, and `interfaces.md` before Stage E4. Both Stage E5 code & security findings (`F-8` MAJOR `impl`, `F-9` MINOR `impl`) from independent reviewer (`a6db3a52`) were reproduced RED (`evidence/e5-red.txt`) and resolved test-first without changing frozen interfaces.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `01-requirements.md` R-PLGU-008, `interfaces.md` `FolioCommands`, `graph.md` `FolioCommands._items`/`discover`/`search` |
| F-2 | E3 | BLOCKER | fixed | `01-requirements.md` R-PLGU-004/R-PLGU-007, `interfaces.md` `_probe_local_regular_file`, `graph.md` `_probe_local_regular_file` |
| F-3 | E3 | MAJOR | fixed | `01-requirements.md` R-PLGU-003/R-PLGU-004, `interfaces.md` `ExplorerPreviewMessage`/`_plugin_dossier_for_path`/`action_rescan`, `graph.md` `_spawn_explorer_preview_worker`/`on_explorer_preview_message`/`action_cycle_palette`/`action_rescan`/`load_folder` |
| F-4 | E3 | MAJOR | fixed | `01-requirements.md` R-PLGU-005/R-PLGU-006/R-PLGU-008, `interfaces.md` `action_plugin_inspect`/`FolioCommands`, `graph.md` `action_plugin_inspect` |
| F-5 | E3 | MAJOR | fixed | `01-requirements.md` R-PLGU-003/R-PLGU-005, `interfaces.md` `DossierInspector`, `graph.md` `DossierInspector._append_plugin_dossier`/`on_click` |
| F-6 | E3 | MAJOR | fixed | `01-requirements.md` R-PLGU-009, `interfaces.md` `_sync_active_plugin_match`/`KeyLegendBar`, `graph.md` `_sync_active_plugin_match`/`refresh_key_legend`/`KeyLegendBar.render` |
| F-7 | E3 | MINOR | fixed | `01-requirements.md` R-PLGU-001/R-PLGU-004/R-PLGU-007/R-PLGU-009, `interfaces.md` `QuickDock`/`_log_plugin_diagnostic`, `graph.md` `QuickDock.render`/`FolioApp._log_plugin_diagnostic` |
| F-8 | E5 | MAJOR | fixed | `src/folio/widgets.py` `_DossierBody`, `DossierInspector._sync_inspect_chip_span`, and `DossierInspector.on_click` |
| F-9 | E5 | MINOR | fixed | `src/folio/app.py` `FolioApp._spawn_explorer_preview_worker` and `FolioApp.on_explorer_preview_message` |
