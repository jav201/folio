# Rulings, folio v2.2, increment 1

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `inc-1/graph.md` `_compare_file_pair`, `inc-1/interfaces.md` `_compare_file_pair`, `inc-1/01-requirements.md` R-CMPF-010 |
| F-2 | E3 | BLOCKER | fixed | `inc-1/interfaces.md` `_walk_tree_entries` and `_compare_file_pair`, `inc-1/01-requirements.md` R-CMPF-005/007 |
| F-3 | E3 | BLOCKER | fixed | `inc-1/interfaces.md` `FolderCompareOptions` and `_validate_options`, `inc-1/01-requirements.md` R-CMPF-016 |
| F-4 | E3 | MAJOR | fixed | `inc-1/interfaces.md` `_validate_root_dir`, `inc-1/01-requirements.md` R-CMPF-002/015 |
| F-5 | E3 | MAJOR | fixed | `inc-1/interfaces.md` `_walk_tree_entries`, `inc-1/01-requirements.md` R-CMPF-012 |
| F-6 | E3 | MAJOR | fixed | `inc-1/interfaces.md` `FolderCompareRow` and `compare_folders`, `inc-1/01-requirements.md` R-CMPF-001/007 |
| F-7 | E3 | MAJOR | fixed | `inc-1/graph.md` `_walk_tree_entries` and `compare_folders`, `inc-1/interfaces.md` `_walk_tree_entries` |
| F-8 | E3 | MAJOR | fixed | `inc-1/interfaces.md` `VALID_FILTER_KINDS`, `FolderCompareProgress`, `filter_compare_rows`, `inc-1/01-requirements.md` R-CMPF-011/013 |
| F-9 | E3 | MINOR | fixed | `inc-1/interfaces.md` `_walk_tree_entries`, `inc-1/01-requirements.md` R-CMPF-009 |
| F-10 | E3 | MINOR | fixed | `inc-1/interfaces.md` `_sanitize_error_text` and `FolderCompareRow`, `inc-1/01-requirements.md` Slice |

## E3 Design and Security Finding Notes

- **F-1 (design-gap, BLOCKER — fixed):** Updated `_compare_file_pair` return type to `tuple[FolderCompareRow | None, int, bool]`, updated `R-CMPF-010` to omit unverified cancelled pairs instead of misclassifying them, and mandated bounded in-flight future window (`effective_workers * 4`) plus `executor.shutdown(wait=True, cancel_futures=True)` in `finally`.
- **F-2 (design-gap, BLOCKER — fixed):** Updated `R-CMPF-005`, `R-CMPF-007`, `graph.md`, and `interfaces.md`: special files (FIFOs, sockets, devices) isolated as sanitized `error` rows during walk; `_compare_file_pair` opens descriptors with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` (POSIX) plus `os.fstat` `S_ISREG` and pre/post-read live size verification, mapping `ELOOP` to `link` and concurrent size drift to `diff_size`.
- **F-3 (design-gap, BLOCKER — fixed):** Added `R-CMPF-016` and `_validate_options` with explicit bounds (`mode in VALID_COMPARE_MODES`, `1 <= chunk_bytes <= 16 MiB`, `0 <= edge_bytes <= 16 MiB`, `max_depth >= 0`, `max_entries >= 1`, `max_workers >= 1` capped at `MAX_WORKERS_CAP = 32`, finite non-negative time tolerances).
- **F-4 (design-gap, MAJOR — fixed):** Updated `R-CMPF-002`, `R-CMPF-015`, `graph.md`, and `interfaces.md`: catch `(PermissionError, OSError, RuntimeError, ValueError)` across `expanduser()` and `os.stat`, detect device-UNC and padded-UNC paths, check Linux `/proc/mounts` including symlinked ancestors on both raw and expanded paths before `os.stat`, and fail closed to `is_remote=True` if `is_remote_fn` raises.
- **F-5 (design-gap, MAJOR — fixed):** Updated `R-CMPF-012`, `graph.md`, and `interfaces.md`: sort children lexicographically before key insertion so same-side case-insensitive collisions deterministically keep the lexicographically smallest exact `rel_path` and emit a sanitized `error` row for the colliding entry without descending into a colliding dir; pinned `left.rel_path` as canonical cross-side display casing.
- **F-6 (design-gap, MAJOR — fixed):** Added defaulted `left_kind` and `right_kind` (`"file" | "dir" | "link" | None`) to `FolderCompareRow`, removed unused speculative `include_dirs` option (per E3 preference to remove over guard), specified one-sided and paired link classification with exact `key + "/"` segment-boundary pruning for both `type_mismatch` and link-vs-dir pairs, and seeded root `(st_dev, st_ino)` plus `st_ino == 0` canonical-path cycle guard when `follow_symlinks=True`.
- **F-7 (design-gap, MAJOR — fixed):** Added `side` parameter to `_walk_tree_entries` for accurate `left_path`/`right_path` attribution on error rows, counted error rows toward per-tree `max_entries`, tracked `errored_dir_keys` to suppress duplicate empty-dir rows, and pinned full deterministic sort key `(rel_path.casefold(), rel_path, status, left_path or "", right_path or "")`.
- **F-8 (design-gap, MAJOR — fixed):** Aligned `VALID_FILTER_KINDS` with `counts` keys (`{"all", "diff", "left_only", "right_only", "same", "link", "error"}`), defined unrecognized `kind` -> `()`, updated `R-CMPF-011`/`R-CMPF-013`, and pinned orchestrator-thread-only progress serialization, callback exception safety, and `0 <= zero_byte_skipped <= verified_pairs <= total_pairs`.
- **F-9 (design-gap, MINOR — fixed):** Mandated `fnmatch.fnmatchcase` with explicit `case_sensitive` folding, excluded directory pruning, per-tree `max_entries`, `max_depth` subdir-skip trigger, and explicit `"/"` joining of `de.name`.
- **F-10 (design-gap, MINOR — fixed):** Aligned `_sanitize_error_text` with 4-stage OSC/DCS/CSI/ESC plus C0/C1 stripping, added `_sanitize_error_text` and `_validate_options` to `01-requirements.md` Slice, documented `"meta-0B"` phase on one-sided/type-mismatch rows, and documented `is_binary_hint` as Tier 1/2 only.
