# Shared interfaces and ownership — inc-2

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `core` | `src/folio/bookmarks.py`, `src/folio/fileops.py` | `R-BK-001`, `R-BK-002`, `R-FO-001`, `R-FO-002` |
| `ui` | `src/folio/widgets.py`, `src/folio/app.py` | `R-QD-001`, `R-QD-002`, `R-QD-003`, `R-WB-001`, `R-WB-002`, `R-PB-001`, `R-PB-002`, `R-PB-003` |

## Frozen contracts

### `src/folio/bookmarks.py`
- `relink_path(old_path, new_path, *, label=None) -> RootSummary`:
  - Validates via `is_valid_path_input`, `safe_is_dir`, and `safe_resolve`; rejects invalid/missing/inaccessible paths with `ValueError` (never unhandled `PermissionError`/`OSError`/`RuntimeError`).
- `is_pinned(path: str) -> bool` and `group_for_path(path: str) -> str`:
  - Reject empty/invalid paths safely via `is_valid_path_input` before calling `norm_key` (zero deleted-`cwd` crash!).
- `all_roots_by_frecency(*, exists_fn: Callable[[str], bool] = safe_is_dir) -> list[RootSummary]`:
  - Uses `safe_is_dir` by default and catches `(PermissionError, OSError, RuntimeError, ValueError)` from any custom `exists_fn` -> treats as `offline=True`.

### `src/folio/fileops.py`
- Uses `is_valid_path_input`, `safe_exists`, `safe_is_dir`, `safe_resolve`, `safe_stat` from `folio.fs_safe` across `plan_transfer`, `plan_zip`, `plan_extract`, `safe_rename`, `safe_create_folder`, `safe_create_file`, and `send_to_trash`.
- Hostile inputs (`""`, `"   "`, NUL) or `PermissionError`/`OSError`/`RuntimeError` during probing/resolution raise `FileOpError` cleanly (never unhandled `OSError`/`RuntimeError`).

### `src/folio/widgets.py` & `src/folio/app.py`
- **QuickDock non-blocking health (`R-QD-001`):** `QuickDock.render()` NEVER calls `os.path.isdir()` / `Path.is_dir()`; it reads `cached = app.health_cache.get(bm.path)` (O(1) dict lookup) and shows `!` offline style when `cached in {"denied", "offline"}`. On activation (`action_activate_item`), checks `safe_is_dir(value)` cleanly.
- **QuickDock compact Drives strip (`R-QD-002`):** Renders a `DRIVES` section at the bottom of `QuickDock` showing `app.explorer_anchors` (`~`, `C:`, `D:`, `Z:NET`, `N:!` when cached offline/denied) with clickable hit spans `self._drive_spans: list[tuple[int, int, int, str]]` (`(line_y, x0, x1, path)`); clicking a drive invokes `app.open_drive_anchor(path)`.
- **Background pin/anchor health worker (`R-QD-003`):**
  - `PinHealthMessage(generation: int, access_map: dict[str, AccessState])`
  - `FolioApp._dispatch_pin_health_refresh()` increments `self.pin_health_generation`, cancels `_pin_health_cancel`, probes pinned roots + anchors in background thread using `probe_folder_access_map(..., health_cache=self.health_cache)`, and posts `PinHealthMessage`.
  - `on_pin_health_message` discards stale generations (`message.generation != self.pin_health_generation`) and refreshes `QuickDock`. Cancelled in `on_unmount`.
- **Shaded column-space delimitation & locked folders (`R-WB-001`, `R-WB-002`, `R-PB-001`, `R-PB-002`):**
  - `FolioTree.render` and `SecondaryFolderPane.render` render full-width `on {pal['elevated']}` column header bands (padded to `w`) and `on {pal['panel']}` shaded metadata columns (`SCALE`/`FILES`/`TYPE`/`SIZE`/`MODIFIED`/`HITS` in `FolioTree`; `TYPE`/`SIZE`/`MODIFIED` in `SecondaryFolderPane`) on non-selected rows across `corgi`, `darkside`, and `ledger`.
  - Dimmed locked gray: `#6E6E6E` on dark palettes, `#756F63` on light `ledger` palette, with `LOCKED`/`OFFLINE` tag and ANSI/OSC/newline sanitization via shared `_single_line` helper.
  - `FolioTree`: blocks expand (`action_expand_node`) and mark (`action_toggle_mark`, `action_select_all_visible`, `_apply_visual_span`) on `entry.state in {"denied", "offline"}` with a warning log notice for direct blocked actions.
  - `SecondaryFolderPane`: ignores clicks on `access != "ok"` folders; `pane_b_load_dir` dispatches background `PaneBAccessProbeMessage(generation: int, dir_path: str, access_map: dict[str, AccessState])` with generation guard (`pane_b_probe_generation`); `pane_b_drill_in`, `pane_b_toggle_mark`, `pane_b_select_all`, `pane_b_range_step`, `_pane_b_apply_visual_span` exclude/block `access != "ok"` folders.
