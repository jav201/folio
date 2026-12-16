# Shared interfaces and ownership — inc-2

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `core` | `src/folio/bookmarks.py`, `src/folio/fileops.py` | `R-BK-001`, `R-BK-002`, `R-FO-001`, `R-FO-002` |
| `ui` | `src/folio/widgets.py`, `src/folio/app.py` | `R-QD-001`, `R-QD-002`, `R-QD-003`, `R-WB-001`, `R-WB-002`, `R-PB-001`, `R-PB-002`, `R-PB-003` |

## Frozen contracts

### `src/folio/bookmarks.py`
- Helper `_safe_norm_key(path: str) -> str`:
  - Returns `""` when `not is_valid_path_input(path)`. Calls `norm_key(path)` inside `try/except (OSError, ValueError)` and falls back to `""` (never crashes on deleted CWD with relative paths).
- `relink_path(old_path, new_path, *, label=None) -> RootSummary`:
  - Strips whitespace and surrounding single/double quotes (`cleaned = (new_path or "").strip().strip('"').strip("'")`), then validates via `is_valid_path_input(cleaned)`, `safe_is_dir(cleaned)`, and `probe_dir_access(cleaned) == "ok"`.
  - Resolves explicitly via `Path(cleaned).resolve()` inside `try/except (PermissionError, OSError, RuntimeError, ValueError)` (raising `ValueError` instead of falling back to `abspath`), so POSIX `chmod 000` directories, symlink loops, missing dirs, empty/quoted-empty strings, NUL paths, and `PermissionError` all raise `ValueError`.
  - Normalizes `old_path` and stored keys through `_safe_norm_key` so deleted CWD never raises `FileNotFoundError`.
- `is_pinned(path: str) -> bool` and `group_for_path(path: str) -> str`:
  - Use `_safe_norm_key(path)` and return `False` / `DEFAULT_GROUP` safely when empty, NUL, or unresolvable under deleted CWD.
- `all_roots_by_frecency(*, exists_fn: Callable[[str], bool] = safe_is_dir) -> list[RootSummary]`:
  - Uses `safe_is_dir` by default, normalizes stored keys via `_safe_norm_key`, and catches `(PermissionError, OSError, RuntimeError, ValueError)` from any custom `exists_fn` -> marks `offline=True`.

### `src/folio/fileops.py`
- Uses `is_valid_path_input`, `to_native_path`, `safe_exists`, `safe_is_dir`, `safe_resolve`, `safe_stat` from `folio.fs_safe` (and `_safe_norm_key` catching deleted-CWD `OSError`).
- **Planners (`plan_transfer`, `plan_zip`, `plan_extract`) — structured uncommittable plans (never raise `FileOpError` or raw OS/Runtime/ValueError, preserving live `op_modals.py` callers):**
  - Reject empty/whitespace/NUL/missing/permission-failing/symlink-loop sources, destinations, or archives by returning `OperationPlan` / `ZipPlan` / `ExtractPlan` with `can_commit is False` and a clear `destination_error`, `archive_error`, or per-item `blocked_reason`.
  - Preserve symlink-destination rejection via `safe_stat(dest, follow_symlinks=False)` (`stat.S_ISLNK`), never following symlinks as valid directories.
  - Inside `_is_safe_zip_member`: NEVER call `safe_resolve()` (whose `abspath` fallback could bypass CWE-22 Zip Slip containment on symlink loops/permission errors). Catch `(PermissionError, OSError, RuntimeError, ValueError)` on `Path.resolve()` and fail closed returning `(False, dest_resolved)`.
  - Inside `resolve_keep_both_path`: use `safe_stat(..., follow_symlinks=False)` inside the candidate loop so permission/OS errors cannot escape unhandled.
- **Single-item mutations (`safe_rename`, `safe_create_folder`, `safe_create_file`):**
  - Validate input path via `is_valid_path_input`, `to_native_path`, `safe_is_dir`, and `safe_stat(..., follow_symlinks=False)` (handling broken symlinks cleanly and eliminating legacy `scanner.native_path`).
  - Reject empty, whitespace, NUL, missing, or permission/OS/runtime-failing paths by raising `FileOpError`.
- **Trash (`send_to_trash`):**
  - Never raises `FileOpError` or unhandled `(PermissionError, OSError, RuntimeError, ValueError)` (preserving live `TrashConfirmModal` worker safety).
  - Rejects empty, whitespace, NUL, missing, or permission/runtime-failing targets by recording `(path, reason)` entries in `TrashOutcome.failed` without ever invoking the backend on CWD (`"."`). Uses `safe_stat(..., follow_symlinks=False)` so broken symlinks are recognized safely.

### `src/folio/widgets.py` & `src/folio/app.py`
- **Local helpers in `src/folio/widgets.py` (ZERO import from `folio.explorer_widgets` — prevents circular import):**
  - Define `_single_line(text: str) -> str` (strips ANSI/OSC/CSI escapes, C0/C1 controls, newlines), `_locked_ink(theme_name: str) -> str` (`#6E6E6E` dark, `#756F63` light `ledger`), and `_safe_norm_key(path: str) -> str` locally in `src/folio/widgets.py`.
- **QuickDock non-blocking health (`R-QD-001`):**
  - `QuickDock.render()` NEVER calls `os.path.isdir()` / `Path.is_dir()`; it reads `cached = app.health_cache.get(bm.path)` (O(1) dict lookup) and shows `!` offline style when `cached in {"denied", "offline"}`. All rendered labels are sanitized through `_single_line`.
  - `QuickDock.action_activate_item()` checks `safe_is_dir(value)` cleanly (replacing raw `os.path.isdir`).
- **QuickDock compact Drives strip (`R-QD-002`):**
  - Renders a `DRIVES` section at the bottom of `QuickDock` listing `app.explorer_anchors` (`~`, `C:`, `D:`, `Z:NET`, `N:!`, and `Z:NET!` when both remote and cached `denied`/`offline`).
  - Budgets upper optional sections (`OTHER GROUPS`, `RECENT ROOTS`, `MARKED QUEUE` preview lines) against `content_size.height` so `DRIVES` always reserves visible bottom rows even at `110×24` and `120×34`, while preserving `_collect_items()` ordering for keyboard navigation and exact `line_y` accounting across every rendered line.
  - Wraps drive chips cleanly onto up to 2 rows within inner content width `w`, recording hit spans `self._drive_spans: list[tuple[int, int, int, str]]` (`(line_y, x0, x1, path)`) and `self._last_content_offset_x: int`.
  - `QuickDock.on_click` translates outer `event.x` to content column `cx` accounting for padding + `:focus` border-left shift (via `event.get_content_offset(self)` with fallback to `event.x - self._last_content_offset_x`), invoking `app.open_drive_anchor(path)`.
  - `FolioApp.open_drive_anchor(path: str)` validates via `is_valid_path_input`, checks `health_cache.get(path)` (blocking cached `denied`/`offline` cleanly with a warning notice), and checks `safe_is_dir(path)` before routing to Pane B (if dual-split and Pane B focused), Explorer (if in Explorer mode), or Workbench (`load_folder`).
- **Background pin/anchor health worker (`R-QD-003`):**
  - `PinHealthMessage(generation: int, access_map: dict[str, AccessState])`.
  - `FolioApp._dispatch_pin_health_refresh() -> int` increments `self.pin_health_generation`, cancels `_pin_health_cancel`, and launches a daemon/thread worker that probes pinned roots + anchors with **`health_cache=None`** (never mutating `self.health_cache` directly from the worker thread!) and posts `PinHealthMessage`.
  - `on_pin_health_message` is the **sole writer** of worker results into `self.health_cache`: it checks `message.generation != self.pin_health_generation` first and returns immediately on mismatch; on match it stores `self.health_cache.set(path, state)` for each entry in `message.access_map` and refreshes `QuickDock`.
  - Dispatched from: `on_mount`, `action_rescan` (after `self.health_cache.invalidate()` in BOTH Workbench and Explorer modes), `action_pin_toggle`, `action_assign_group`, `action_relink_root`, and `action_toggle_explorer` (returning to Workbench). Cancelled in `on_unmount` (cancels `_pin_health_cancel` and increments `pin_health_generation`).
- **Shaded column-space delimitation & locked folders (`R-WB-001`, `R-WB-002`, `R-PB-001`, `R-PB-002`):**
  - `FolioApp.CSS` sets `#pane-b { width: 100%; height: 1fr; background: $ground; padding: 0 1; }` (matching `#tree` and `#explorer-right`), so `on {pal['panel']}` metadata shading has crisp contrast across `corgi`, `darkside`, and `ledger`.
  - `FolioTree.render` and `SecondaryFolderPane.render` render full-width `on {pal['elevated']}` column header bands (padded to `w`) and `on {pal['panel']}` shaded metadata columns (`SCALE`/`FILES`/`TYPE`/`SIZE`/`MODIFIED`/`HITS` in `FolioTree`; `TYPE`/`SIZE`/`MODIFIED` in `SecondaryFolderPane`) on non-selected rows across all 3 palettes.
  - Both renderers sanitize `app.root.path`, `entry.name`, `entry.filetype`, `dir_path`, and `listing.error` via `_single_line`, render `denied`/`offline` folders in `_locked_ink(theme_name)` with `LOCKED`/`OFFLINE` tags directly on the name column (so tags remain visible even at narrow Pane B widths `w < 42`).
  - `FolioTree._is_markable(entry)` returns `False` when `entry.kind == "folder" and entry.state in {"denied", "offline"}`, uniformly closing `action_toggle_mark`, `action_select_all_visible`, `_range_step`, `_apply_visual_span`, Shift+Click, and Ctrl+Click; direct blocked actions (`action_toggle_mark`, `action_expand_node`, Ctrl+Click) log a warning notice without modifying selection or expansion.
- **Dual Pane B probing & locked guards (`R-PB-003`):**
  - `PaneBAccessProbeMessage(generation: int, dir_path: str, access_map: dict[str, AccessState])`.
  - `FolioApp._dispatch_pane_b_access_probe(dir_path: str) -> int` increments `self.pane_b_probe_generation`, cancels `_pane_b_probe_cancel`, probes `pane_b_listing.folders` in a background worker with **`health_cache=None`** (never mutating shared `self.health_cache` off-thread), and posts `PaneBAccessProbeMessage`. Called from both `pane_b_load_dir` and `pane_b_refresh`.
  - `on_pane_b_access_probe_message` verifies `message.generation == self.pane_b_probe_generation` and `_safe_norm_key(message.dir_path) == _safe_norm_key(self.pane_b_dir)` before updating `self.health_cache.set(...)` and rebuilding `pane_b_listing` with updated `FolderItem.access` states.
  - `action_rescan` invalidates `self.health_cache.invalidate()` **before** calling `pane_b_refresh(refresh=False)` in both Workbench and Explorer modes.
  - `on_unmount` and closing Dual Split (`action_toggle_dual_split`) cancel `_pane_b_probe_cancel` and increment `pane_b_probe_generation`.
  - `_pane_b_entries()` propagates `FolderItem.access` onto `Entry.state`.
  - `pane_b_load_dir(path)` verifies `is_valid_path_input`, `safe_is_dir`, and `probe_dir_access(resolved) == "ok"` before committing `self.pane_b_dir` or persisting `dual_pane_b_path` (caching `"denied"`/`"offline"` and logging a warning on refusal).
  - `_refresh_pane_b_dossier()` short-circuits without calling synchronous `list_directory_split` when the focused folder is already known `denied`/`offline`.
  - `SecondaryFolderPane.on_click`, `pane_b_click_select` (direct + Shift-range), `pane_b_drill_in`, `pane_b_toggle_mark`, `pane_b_select_all`, `pane_b_range_step`, `pane_b_toggle_visual`, and `_pane_b_apply_visual_span` all reject or skip `denied`/`offline` folders.
