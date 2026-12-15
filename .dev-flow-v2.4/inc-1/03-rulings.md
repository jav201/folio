# Rulings, folio v2.4, increment 1

All six E3 design-and-security findings (2 BLOCKER, 3 MAJOR, 1 MINOR) were accepted and resolved in `00-increments.md`, `01-requirements.md`, `interfaces.md`, and `graph.md` prior to re-running E0..E3 and starting E4.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `src/folio/scanner.py` MetadataScanner._read_directory |
| F-2 | E3 | BLOCKER | fixed | `src/folio/fs_safe.py` strip_local_extended_prefix |
| F-3 | E3 | MAJOR | fixed | `src/folio/fs_safe.py` is_link_reparse_stat |
| F-4 | E3 | MAJOR | fixed | `src/folio/fs_safe.py` probe_dir_access |
| F-5 | E3 | MAJOR | fixed | `src/folio/fs_watch.py` capture_dir_snapshot |
| F-6 | E3 | MINOR | fixed | `src/folio/fs_safe.py` strip_local_extended_prefix |
