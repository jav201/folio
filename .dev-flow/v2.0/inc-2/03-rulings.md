# Rulings — inc-2

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow/inc-2/01-requirements.md`, `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow/inc-2/01-requirements.md`, `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-4 | E3 | BLOCKER | fixed | `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-5 | E3 | MAJOR | fixed | `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-6 | E3 | MAJOR | fixed | `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-7 | E3 | MAJOR | fixed | `.dev-flow/inc-2/interfaces.md`, `.dev-flow/inc-2/graph.md` |
| F-8 | E3 | MAJOR | fixed | `.dev-flow/inc-2/interfaces.md` |
| F-9 | E3 | MINOR | fixed | `.dev-flow/inc-2/01-requirements.md`, `.dev-flow/inc-2/graph.md` |
| F-10 | E5 | MAJOR | fixed | `src/folio/widgets.py`, `src/folio/app.py`, `tests/test_inc2_ui.py` |
| F-11 | E5 | MAJOR | fixed | `src/folio/fileops.py`, `tests/test_inc2_core.py` |
| F-12 | E5 | MAJOR | fixed | `.dev-flow/inc-2/02-test-cases-ui.md` |
| F-13 | E5 | MINOR | fixed | `src/folio/app.py`, `tests/test_inc2_ui.py` |
| F-14 | E5 | MINOR | fixed | `src/folio/fileops.py`, `tests/test_inc2_core.py` |
| F-15 | E5 | MINOR | rejected | `src/folio/widgets.py`, `src/folio/app.py` |

## Notes

- **F-1 (BLOCKER, fixed):** Updated `R-FO-001`, `interfaces.md`, and `graph.md` (`T-58`..`T-60`) so `plan_transfer`, `plan_zip`, and `plan_extract` return uncommittable structured plans (`can_commit=False` with `destination_error`/`archive_error`/`blocked_reason`) matching live `op_modals.py` callers, preserving symlink-dest rejection via `safe_stat(follow_symlinks=False)` and fail-closed `(False, dest_resolved)` in `_is_safe_zip_member` without `safe_resolve` fallback.
- **F-2 (BLOCKER, fixed):** Updated `R-FO-002`, `interfaces.md`, and `graph.md` (`T-61`..`T-64`) so `safe_rename`, `safe_create_folder`, and `safe_create_file` raise `FileOpError` on empty/NUL/permission-failing paths (using `to_native_path` and `safe_stat(follow_symlinks=False)`), while `send_to_trash` records failures in `TrashOutcome.failed` without raising (preventing `TrashConfirmModal` deadlock) and rejects `""` so CWD is never trashed.
- **F-3 (BLOCKER, fixed):** Updated `interfaces.md` and `graph.md` to set `#pane-b { background: $ground; }` in `FolioApp.CSS` (giving crisp 3-tier contrast against `on {pal['panel']}` metadata columns and `on {pal['elevated']}` header across all 3 palettes) and render `LOCKED`/`OFFLINE` on the name column for narrow widths (`w < 42`).
- **F-4 (BLOCKER, fixed):** Updated `interfaces.md` and `graph.md` so background workers probe with `health_cache=None` (never mutating shared cache off-thread), `on_pin_health_message` and `on_pane_b_access_probe_message` are the sole cache writers after verifying generation/dir match (making `T-76` non-vacuous), and specified all dispatch/invalidation/cancellation hooks (`on_mount`, `action_rescan` invalidating before `pane_b_refresh` in both modes, pin mutations, `pane_b_refresh`, `on_unmount`, dual-split close).
- **F-5 (MAJOR, fixed):** Updated `interfaces.md` and `graph.md` (`T-53`..`T-57`) so `relink_path` strips quotes before `is_valid_path_input`, checks `probe_dir_access(cleaned) == "ok"`, resolves strictly catching `(PermissionError, OSError, RuntimeError, ValueError) -> raise ValueError`, and all bookmark lookups normalize via `_safe_norm_key` catching deleted-CWD `OSError`.
- **F-6 (MAJOR, fixed):** Updated `interfaces.md` and `graph.md` (`T-65`..`T-67`, `T-77`) so `QuickDock.render` budgets upper sections inside `content_size.height` (keeping `DRIVES` visible at `110x24` and `120x34`), wraps drive chips up to 2 rows, renders remote+offline as `Z:NET!`, sanitizes all labels, and maps `on_click` X offset across padding and `:focus` border-left shift.
- **F-7 (MAJOR, fixed):** Updated `interfaces.md` and `graph.md` to propagate `FolderItem.access` in `_pane_b_entries`, guard `pane_b_click_select` (direct + Shift-range) and all Pane B selection/visual actions, verify readability in `pane_b_load_dir`, short-circuit `_refresh_pane_b_dossier` on non-`"ok"`, close all `FolioTree` bulk/mouse paths via `_is_markable`, and sanitize root/filetype/error banners.
- **F-8 (MAJOR, fixed):** Updated `interfaces.md` so `_single_line`, `_locked_ink`, and `_safe_norm_key` are defined locally in `src/folio/widgets.py` with zero import from `folio.explorer_widgets`, preventing top-level circular imports.
- **F-9 (MINOR, fixed):** Reconciled `plan_transfer` (`verb`), `send_to_trash` optional test seams, `pane_b_drill_in` (`inspect_files`), added `FolioApp._dispatch_pane_b_access_probe` modifying `[Data: FolioApp.pane_b_probe_generation]`, and added `QuickDock.action_activate_item` to `graph.md` and `01-requirements.md` Slice.
- **E2 Extraction Report:** Reviewed `.dev-flow/inc-2/extract/diff-report.md` (35 marks from `inc-1/graph.md`, 64 real calls, 0 parse failures, 40 notation-level findings). All 40 are benign Code-Wire notation simplifications vs Python type annotations; zero semantic drift or rework needed in `inc-1`.
- **F-10 (E5 MAJOR, fixed):** Sanitized `EventLog.record()`, `DossierInspector` (`_build_explorer_text`, `_build_text`), `CockpitConsole` (`item.path`, `last_tool_snippet`), and all `app.py` `open_drive_anchor` / `pane_b_*` log calls via `_single_line(...)` so ANSI/OSC 52/CSI/newlines cannot inject into terminal output or split the 1-line event strip.
- **F-11 (E5 MAJOR, fixed):** Hardened `src.resolve()` on symlink sources in `plan_transfer` and `plan_zip` to catch `(PermissionError, OSError, RuntimeError, ValueError)` and return an uncommittable plan (`can_commit=False` with loop/resolve reason); strengthened `tests/test_inc2_core.py` to assert `can_commit is False` across symlink resolution errors.
- **F-12 (E5 MAJOR, fixed):** Updated all 12 flagged test cases in `.dev-flow/inc-2/02-test-cases-ui.md` from `full` to `partial` per Role Card #4 audit (`16` `full` / `35` `partial` across 51 cases).
- **F-13 (E5 MINOR, fixed):** Made `pane_b_load_dir` return `bool` (True when committed, False when refused) so `open_folder_in_active_pane` and `open_drive_anchor` never overwrite a Pane B access-denied warning with a contradictory `INFO: Pane B: ...` event.
- **F-14 (E5 MINOR, fixed):** Updated `_is_safe_zip_member(..., is_dir=...)` to reject non-directory ZIP members with empty normalized parts (e.g. `"."`) as unsafe (`can_commit=False`).
- **F-15 (E5 MINOR, rejected):** Clicking inside the Pane B region focusing `#pane-b` via Textual's standard `MouseDown` focus behavior is expected dual-pane UX; `SecondaryFolderPane.on_click` still rejects selecting, marking, or drilling into the denied/offline row with zero cursor/dir/queue mutation.
