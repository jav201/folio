# Rulings, folio v2.4, increment 2

All eight E3 design-and-security findings (2 BLOCKER, 4 MAJOR, 2 MINOR) were accepted and resolved in `01-requirements.md`, `interfaces.md`, and `graph.md` prior to re-running E1..E3 and starting E4.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `src/folio/app.py` _probe_local_regular_file |
| F-2 | E3 | BLOCKER | fixed | `src/folio/app.py` FolioApp._scan_single_dir_metadata |
| F-3 | E3 | MAJOR | fixed | `src/folio/app.py` FolioApp._restore_expanded_state |
| F-4 | E3 | MAJOR | fixed | `src/folio/preview.py` read_file_preview |
| F-5 | E3 | MAJOR | fixed | `src/folio/fileops.py` plan_extract |
| F-6 | E3 | MAJOR | fixed | `src/folio/app.py` FolioApp.on_scan_message |
| F-7 | E3 | MINOR | fixed | `src/folio/app.py` _is_descendant_path_key |
| F-8 | E3 | MINOR | fixed | `src/folio/app.py` FolioApp._preview_for_path |
