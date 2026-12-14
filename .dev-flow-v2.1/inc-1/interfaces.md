# Frozen Interfaces — v2.1 inc-1 (Create Directory, Refresh, and Local FS Auto-Detection)

## Scope (4 source files max)
1. `src/folio/fs_watch.py` (NEW — Group `core`)
2. `src/folio/widgets.py` (Group `ui`)
3. `src/folio/explorer_widgets.py` (Group `ui`)
4. `src/folio/app.py` (Group `ui`)

## Shared Data Contracts (`src/folio/fs_watch.py`)

```python
DEFAULT_WATCH_POLL_SECONDS: float = 1.5
DEFAULT_WATCH_MAX_ENTRIES: int = 2000
MAX_WATCHED_DIRS: int = 16

@dataclass(frozen=True, slots=True)
class DirectoryWatchSnapshot:
    path: str
    exists: bool
    mtime_ns: int | None
    entry_count: int
    entries: tuple[tuple[str, str], ...]  # sorted (name, kind) where kind in {"d", "f", "l", "o"}
    truncated: bool = False
```

## Group `core` (`src/folio/fs_watch.py` — pure stdlib + `folio.fs_safe` + `folio.models`, zero UI imports)

- `is_watchable_local_dir(path: str | Path, *, health_cache: PathHealthCache | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None) -> bool`
  - Returns `False` for empty, whitespace-only, or NUL-containing paths (`not is_valid_path_input(path)`).
  - Returns `False` without filesystem I/O if `health_cache` caches `path` as `"denied"` or `"offline"`.
  - Returns `False` without filesystem I/O if `(is_remote_fn or is_network_path)(path)` returns `True`.
  - Never raises.

- `capture_dir_snapshot(path: str | Path, *, max_entries: int = DEFAULT_WATCH_MAX_ENTRIES, health_cache: PathHealthCache | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None) -> DirectoryWatchSnapshot`
  - Rejects invalid paths -> empty snapshot (`path=""`, `exists=False`, `mtime_ns=None`, `entry_count=0`, `entries=()`, `truncated=False`).
  - Rejects non-watchable paths (`not is_watchable_local_dir(...)`) -> empty snapshot with `path=str(path)` and zero `stat`/`scandir` calls.
  - Calls `safe_stat(raw, follow_symlinks=False)`; if missing or not a directory (`not stat.S_ISDIR(st.st_mode)`), returns empty snapshot without raising.
  - Scans `to_native_path(raw)` via `os.scandir`, capping at `cap = max(1, int(max_entries))`. If an extra entry beyond `cap` is observed, stops immediately and sets `truncated=True` while preserving `mtime_ns=int(st.st_mtime_ns)`.
  - Classifies each child without following symlinks: `is_symlink()` -> `"l"`, `is_dir(follow_symlinks=False)` -> `"d"`, `is_file(follow_symlinks=False)` -> `"f"`, else `"o"`.
  - Returns sorted `tuple(collected)` so filesystem iteration order never causes false positives. Never raises on `PermissionError`, `OSError`, `RuntimeError`, or `ValueError`.

- `capture_many_snapshots(paths: Sequence[str], *, max_entries: int = DEFAULT_WATCH_MAX_ENTRIES, max_dirs: int = MAX_WATCHED_DIRS, health_cache: PathHealthCache | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None, cancel_event: threading.Event | None = None) -> dict[str, DirectoryWatchSnapshot]`
  - Deduplicates candidate paths by `norm_key` (skipping invalid/unwatchable paths via `is_watchable_local_dir` before scanning).
  - Caps total scanned directories at `max(1, int(max_dirs))`.
  - Checks `cancel_event.is_set()` before each directory and returns partial dict early if cancelled.
  - Returns `{norm_key(p): DirectoryWatchSnapshot}`.

- `detect_changed_dirs(previous: Mapping[str, DirectoryWatchSnapshot], current: Mapping[str, DirectoryWatchSnapshot]) -> tuple[str, ...]`
  - Compares every key present in BOTH `previous` and `current`; keys only in `current` represent newly navigated directories (baseline seeding) and are not reported as external changes.
  - Reports `current[key].path` whenever `previous[key] != current[key]` (covers `exists`, `mtime_ns`, `entry_count`, `entries` names/kinds, and `truncated`).
  - Returns a deterministically sorted tuple of changed directory paths.

## Group `ui` (`src/folio/widgets.py`, `src/folio/explorer_widgets.py`, `src/folio/app.py`)

### `src/folio/widgets.py`
- `class TopBar(Static)`:
  - `can_focus = False`
  - `set_bar_content(self, text: Text, action_spans: Sequence[tuple[int, int, str]] = ()) -> None`
  - `on_click(self, event: events.Click) -> None`: resolves content-relative `cx` via `event.get_content_offset(self)` (fallback `event.x`), dispatches `"new_folder"` -> `app.action_new_folder(force_create=True)` and `"refresh"` -> `app.action_rescan(force=True)`.
- `KeyLegendBar.render`:
  - At `w >= 112`, surfaces `("N", "+Dir")` and `("r", "Refr")` in normal Explorer and Workbench modes (and `("r", "Refr")` alongside existing `("n/N", "New")` in Dual Split) while preserving all existing asserted chips (`f Work`, `/ Find`, `d Drives`, `f Expl`, `[/] Grp`, `^O Hub`, `Bksp Up`, `? Keys`, `Split`, `Mode`, `Console`) and staying strictly within `content_w` via `_pack_chips`.

### `src/folio/explorer_widgets.py`
- `MillerCurrentPane.render`:
  - In empty-subfolders view (`if not folders:`), renders explicit inline hint line `  N New folder · n New file · r / F5 Refresh`.

### `src/folio/app.py`
- `class FsWatchChangeMessage(Message)`: carries `(generation: int, reason: str, snapshots: dict[str, DirectoryWatchSnapshot], changed_dirs: tuple[str, ...])`, `handler_name = "on_fs_watch_change_message"`.
- Bindings: add `Binding("f5", "rescan", "Refresh", show=False)` and `Binding("ctrl+r", "rescan", "Refresh", show=False)` alongside existing `Binding("r", "rescan", "Rescan", show=False)`.
- `FolioApp.action_new_folder(self, force_create: bool = False) -> None`:
  - Only redirects to `action_prev_content_match()` when `(not force_create) and self._has_active_content_matches_for_nav()`.
  - Explorer: clears `_explorer_folder_cache` and `_explorer_dossier_sig`; if not in drawer, loads `parent` (`_explorer_load_dir(parent, select_child=str(created), refresh=True)`) and focuses `#explorer-center` so folders created from either center or right pane are immediately visible and selected.
  - Workbench: calls `_insert_workbench_created_entry(parent, created)` to insert the new folder entry into `nodes_by_key`, `parents_by_key`, `parent_node.children`, expand `parent`, rebuild `#tree`, and move cursor immediately; then calls `action_rescan(force=True)` so background metadata updates even during an active scan.
  - Dual Pane B: clears `_pane_b_folder_cache`, refreshes Pane B with `preserve_path=str(created)`, and refreshes overlapping Pane A views.
  - On `FileOpError`: logs error event and preserves current navigation state.
- `FolioApp.action_rescan(self, force: bool = True) -> None`:
  - Invalidates `health_cache`, `_explorer_folder_cache`, `_pane_b_folder_cache`, `_preview_cache`, `_explorer_dossier_sig`, and `_fs_watch_snapshots`.
  - In Workbench when `self.scan_running` and `force`: cancels `self.active_scanner`, clears `self.scan_running = False`, and starts a fresh scan with incremented `scan_generation`.
- `FolioApp._render_top_bar(self, w: int, *, big: bool, cockpit_on: bool, narrow_explorer: bool) -> None`:
  - Renders top bar into `TopBar(id="top-bar")`, placing clickable ` +Dir N ` and ` ↻ r ` chips when `w >= 96` (with exact `cell_len` action spans) and omitting both chips when `w < 96`.
- `FolioApp` FS watch lifecycle:
  - `on_mount`: starts repeating timer `self._fs_watch_timer = self.set_interval(DEFAULT_WATCH_POLL_SECONDS, self._on_fs_watch_tick)` when `self.fs_watch_enabled`.
  - `on_unmount`: calls `_stop_fs_watch()` to stop timer and signal `_fs_watch_cancel`.
  - `on_app_focus`: dispatches `_dispatch_fs_watch_poll(reason="focus")`.
  - `on_bash_finished_message`: even when `new_cwd == res.start_cwd` (and not cancelled), dispatches `_dispatch_fs_watch_poll(reason="bash", force_paths=[new_cwd or res.start_cwd])`.
  - `_apply_quiet_fs_changes(self, changed_dirs: Sequence[str], *, reason: str = "timer") -> bool`: updates affected Explorer, Workbench, and Pane B views while preserving current focused widget, cursor target, active filter, and marked queue.
- `FolioCommands._items`: wires `"New folder (N)"` to `lambda: app.action_new_folder(force_create=True)` and `"Refresh / Rescan current folder (r / F5 / Ctrl+R)"` to `lambda: app.action_rescan(force=True)`.
