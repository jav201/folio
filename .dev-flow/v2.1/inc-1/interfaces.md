# Frozen Interfaces — v2.1 inc-1 (Create Directory, Refresh, and Local FS Auto-Detection)

Updated after Stage E3 design review (`F-1` through `F-10`) and Stage E5 code review (`F-11` through `F-19`).

## Scope (4 source files max)
1. `src/folio/fs_watch.py` (NEW — Group `core`)
2. `src/folio/widgets.py` (Group `ui`)
3. `src/folio/explorer_widgets.py` (Group `ui`)
4. `src/folio/app.py` (Group `ui`)

> **4-file scope note (`F-10`):** `src/folio/op_modals.py` (`KEYMAP_SECTIONS`) is intentionally untouched to stay within the 4-source-file increment cap; `F5` / `Ctrl+R` appear in Command Palette (`FolioCommands._items`) and Explorer empty-folder hints, and `KEYMAP_SECTIONS` can be updated in a later increment.

## Shared Data Contracts (`src/folio/fs_watch.py`)

```python
DEFAULT_WATCH_POLL_SECONDS: float = 1.5
DEFAULT_WATCH_MAX_ENTRIES: int = 2000
MAX_WATCHED_DIRS: int = 16
MAX_WATCH_SNAPSHOT_CACHE: int = MAX_WATCHED_DIRS * 2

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
  - Explicitly rejects Windows device-UNC paths starting with `\\.\UNC\` (case-insensitive) and leading-whitespace UNC paths (`F-6`).
  - Returns `False` without filesystem I/O if `(is_remote_fn or is_network_path)(path)` returns `True`.
  - When `is_remote_fn is None` on Linux, checks non-blocking cached `/proc/mounts` network filesystem types (`cifs`, `smb3`, `smbfs`, `nfs`, `nfs4`, `sshfs`, `fuse.sshfs`, `fuse.gvfsd-fuse`, `davfs`, `afpfs`, `autofs`, `9p`) without touching mount targets, returning `False` for paths under remote mounts (`F-6`).
  - Never raises.

- `capture_dir_snapshot(path: str | Path, *, max_entries: int = DEFAULT_WATCH_MAX_ENTRIES, health_cache: PathHealthCache | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None) -> DirectoryWatchSnapshot`
  - Rejects invalid paths -> empty snapshot (`path=""`, `exists=False`, `mtime_ns=None`, `entry_count=0`, `entries=()`, `truncated=False`).
  - Rejects non-watchable paths (`not is_watchable_local_dir(...)`) -> empty snapshot with `path=str(path)` and zero `stat`/`scandir` calls.
  - Calls `safe_stat(raw, follow_symlinks=False)`; if missing, not a directory (`not stat.S_ISDIR(st.st_mode)`), or a Windows NTFS junction/reparse point (`bool(getattr(st, "st_file_attributes", 0) & 0x0400)`), returns empty snapshot without raising (`F-6`).
  - On Linux when `is_remote_fn is None` and remote mounts exist in `/proc/mounts`, walks ancestor path components step-by-step using `os.lstat` / `os.readlink` (checking `_is_linux_remote_mount` before descending into any resolved link target so the remote mount itself is never touched) and returns an empty snapshot if any ancestor symlink resolves onto a remote mount (`F-16`).
  - Scans `to_native_path(raw)` via `os.scandir`, capping at `cap = max(1, int(max_entries))`. If an extra entry beyond `cap` is observed, stops immediately and sets `truncated=True` while preserving `mtime_ns=int(st.st_mtime_ns)`.
  - On directory-level `(PermissionError, OSError)` from `os.scandir`, writes `_classify_access_error(exc)` into `health_cache` (when provided) so broken local dirs back off for the TTL instead of hammering every poll, and returns empty snapshot without raising (`F-6`).
  - Classifies each child inside a per-child `try/except (PermissionError, OSError, ValueError)` guard (falling back to `"o"` so one vanishing/restricted child never aborts the snapshot) without following symlinks or NTFS junctions (`is_symlink()`, `is_junction()` if available, or `FILE_ATTRIBUTE_REPARSE_POINT` -> `"l"`; `is_dir(follow_symlinks=False)` -> `"d"`; `is_file(follow_symlinks=False)` -> `"f"`; else `"o"`). On real POSIX `os.DirEntry` objects (`os.name != "nt" and isinstance(de, os.DirEntry)`), never invokes `de.stat(follow_symlinks=False)` so scanning a local parent such as `/mnt` never triggers `lstat()` on mounted remote filesystem children (`F-6`, `F-14`).
  - Returns sorted `tuple(collected)` so filesystem iteration order never causes false positives. Never raises.

- `capture_many_snapshots(paths: Sequence[str], *, max_entries: int = DEFAULT_WATCH_MAX_ENTRIES, max_dirs: int = MAX_WATCHED_DIRS, health_cache: PathHealthCache | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None, cancel_event: threading.Event | None = None) -> dict[str, DirectoryWatchSnapshot]`
  - Deduplicates candidate paths by `norm_key` inside a `try/except (OSError, ValueError)` guard (`F-6`), skipping invalid/unwatchable paths via `is_watchable_local_dir` before scanning.
  - Caps total scanned directories at `max(1, int(max_dirs))`.
  - Checks `cancel_event.is_set()` before each directory and returns partial dict early if cancelled.
  - Returns `{norm_key(p): DirectoryWatchSnapshot}`.

- `detect_changed_dirs(previous: Mapping[str, DirectoryWatchSnapshot], current: Mapping[str, DirectoryWatchSnapshot]) -> tuple[str, ...]`
  - Compares every key present in BOTH `previous` and `current`; keys only in `current` represent newly navigated directories (baseline seeding) and are not reported as external changes.
  - Compares `(snap.exists, snap.mtime_ns, snap.entry_count, snap.entries, snap.truncated)` explicitly — NEVER `snap.path` string spelling — so `/tmp/work` vs `/tmp/work/` or Windows case differences never produce false-positive diffs (`F-6`).
  - Returns a deterministically sorted tuple of `current[key].path` values.

## Group `ui` (`src/folio/widgets.py`, `src/folio/explorer_widgets.py`, `src/folio/app.py`)

### `src/folio/widgets.py`
- `class TopBar(Static)`:
  - `can_focus = False`
  - `set_bar_content(self, text: Text, action_spans: Sequence[tuple[int, int, str]] = ()) -> None`
  - `on_click(self, event: events.Click) -> None`: ignores non-primary mouse buttons (`getattr(event, "button", 1) != 1`); if `hasattr(event, "get_content_offset")`, calls `off = event.get_content_offset(self)` and returns immediately when `off is None` (ignoring CSS padding clicks; `F-8`); only falls back to `event.x` when `not hasattr(event, "get_content_offset")`. Dispatches `"new_folder"` -> `app.action_new_folder(force_create=True)` and `"refresh"` -> `app.action_rescan(force=True)`.
- `KeyLegendBar.render` (`F-3` measured exact budgets against `content_w = w - 2`):
  - **Workbench (`w >= 112`):** base `[("f", "Expl"), ("[/]", "Grp"), ("^O", "Hub"), ("Bksp", "Up"), ("/", "Filter"), ("N", "+Dir"), ("r", "Refr"), ("?", "Keys"), ("q", "Quit")]` (84 cells <= 110); inserts `("s", "Tools")` at `w >= 120`, `(":", "PS")` at `w >= 130`, `("w", "Mode")` & `("l", "Console")` at `w >= 145`, `("S", "Split")` at `w >= 148`, `("Spc", "Mark")` at `w >= 168`, `("1-9", "Pins")` & `("^P", "Cmds")` at `w >= 180`.
  - **Explorer single (`w >= 112`):** base `[("f", "Work"), ("/", "Find"), ("J", "Places"), ("^L", "Path"), ("o", "Sort"), ("d", "Drives"), ("N", "+Dir"), ("r", "Refr"), ("?", "Keys"), ("q", "Quit")]` (94 cells <= 110); inserts `("p", "Pin")` & `("↵", "Open")` at `w >= 126`, `("w", "Mode")` & `("l", "Console")` at `w >= 145`, `("S", "Split")` at `w >= 148`, `("Tab", "Pane")` & `("Spc", "Mark")` at `w >= 170`.
  - **Explorer dual (`w >= 112`):** base `[("f", "Work"), ("\\", f"Pane {dual_other}"), ("S", "Split"), ("J", "Places"), ("^L", "Path"), ("N", "+Dir"), ("r", "Refr"), ("o", "Sort"), ("?", "Keys"), ("q", "Quit")]` (95 cells <= 110); inserts `("/", "Find")` at `w >= 124`, `("p", "Pin")` at `w >= 134`, `("↵", "Open")` & `("d", "Drives")` at `w >= 145`, `("Spc", "Mark")` & `("Del", "Trash")` at `w >= 162`.
  - **Dual Split Workbench / Pane B (`w >= 112`):** base `[("\\", f"Pane {dual_other}"), ("S", "Unsplit"), ("c", f"Copy->{dual_other}"), ("m", f"Move->{dual_other}"), ("Del", "Trash"), ("n/N", "New"), ("r", "Refr"), ("?", "Keys"), ("q", "Quit")]` (95 cells <= 110); inserts `("o", "Sort")` at `w >= 120`, `("Spc", "Mark")` at `w >= 132`, `("1-9", "Pins")` & `("s", "Tools")` at `w >= 148`.
  - Zero dropped controls at `w in {112, 120, 145, 148, 150, 162, 200}` while keeping all existing asserted chips and `_pack_chips` overflow protection.

### `src/folio/explorer_widgets.py`
- `MillerCurrentPane.render` (`F-7`):
  - In empty-subfolders view (`if not folders:`), renders two compact lines (`<= 23` cells each, fitting at `96x24`, `120x34`, and `150x44` without horizontal cropping):
    - `  N New dir · n File` (20 cells)
    - `  r / F5 Refresh` (16 cells)

### `src/folio/app.py`
- `class FsWatchChangeMessage(Message)`: carries `(generation: int, reason: str, snapshots: dict[str, DirectoryWatchSnapshot], changed_dirs: tuple[str, ...])`, `handler_name = "on_fs_watch_change_message"`.
- `FolioApp.__init__`: accepts optional `fs_watch_enabled: bool = True`, initializes `self.fs_watch_enabled`, `self._fs_watch_snapshots: dict[str, DirectoryWatchSnapshot] = {}`, `self._fs_watch_generation: int = 0`, `self._fs_watch_cancel: threading.Event | None = None`, `self._fs_watch_in_flight: bool = False`, `self._fs_watch_timer: Timer | None = None` (`F-5`).
- Bindings: add `Binding("f5", "rescan", "Refresh", show=False)` and `Binding("ctrl+r", "rescan", "Refresh", show=False)` alongside existing `Binding("r", "rescan", "Rescan", show=False)`.
- Path-boundary overlap helper `_paths_overlap(a: str, b: str) -> bool`: uses `os.path.commonpath((norm_key(a), norm_key(b))) in {norm_key(a), norm_key(b)}` guarded against `ValueError`/`OSError`, preventing prefix collisions like `/tmp/app2` vs `/tmp/app` (`F-4`).
- `FolioApp.action_new_folder(self, force_create: bool = False) -> None`:
  - Only redirects to `action_prev_content_match()` when `(not force_create) and self._has_active_content_matches_for_nav()`.
  - Explorer: clears `_explorer_folder_cache` and `_explorer_dossier_sig`; if `self.dual_open and self.pane_b_dir and _paths_overlap(parent, self.pane_b_dir)`, clears `_pane_b_folder_cache` and calls `self.pane_b_refresh(refresh=False)` (`F-4`, `F-17`); if not in drawer, loads `parent` (`_explorer_load_dir(parent, select_child=str(created), refresh=True)`) and focuses `#explorer-center` so folders created from either center or right pane are immediately visible and selected.
  - Workbench: calls `_insert_workbench_created_entry(parent, created)` to insert the new folder entry into `nodes_by_key`, `parents_by_key`, `parent_node.children` (handling `parent == root.path` and deduplicating), expand `parent`, rebuild `#tree`, and select `created` immediately; if filtered out of `tree.rows` by an active filter/search, logs `f"Created folder {created.name} (hidden by active filter/search · Esc to view)"` (`F-9`); sets `_pending_workbench_select_path = str(created)` and calls `action_rescan(force=True)` so background metadata updates even during an active scan.
  - Dual Pane B: clears `_pane_b_folder_cache`, refreshes Pane B with `preserve_path=str(created)`, and refreshes Pane A if `_paths_overlap` matches ANY visible Pane A directory (`explorer_dir`, `explorer_parent_dir`, `explorer_right_listing.path` in Explorer; `root.path` in Workbench) (`F-4`).
  - On `FileOpError`: logs error event and preserves current navigation state.
- `FolioApp.action_rescan(self, force: bool = True) -> None` (`F-1`, `F-10`):
  - Cancels any active watch worker (`_cancel_fs_watch_worker()`), clears `_fs_watch_snapshots`.
  - Invalidates `health_cache` FIRST (strictly before `pane_b_refresh` per `F-10` / `test_inc2_ui`), clears `_explorer_folder_cache`, `_pane_b_folder_cache`, `_preview_cache`, and `_explorer_dossier_sig`.
  - Explorer: preserves right-pane file via `preserve_file` when reloading (`F-10`).
  - Workbench: when `self.scan_running` and `force`, cancels `self.active_scanner`, clears `self.active_scanner = None` and `self.scan_running = False`, and launches a fresh scan with incremented `scan_generation`.
  - Dispatches an immediate `"seed"` watch poll so post-rescan external changes are detected (`F-1`).
  - `action_open_fullscreen_bash` continues calling `self.action_rescan()` with 0 args (`F-10`).
- `FolioApp._render_top_bar(self, w: int, *, big: bool, cockpit_on: bool, narrow_explorer: bool) -> None` (`F-8`, `F-12`):
  - Computes `content_w = max(38, top_bar.content_size.width if top_bar.outer_size.width == w and top_bar.content_size.width > 0 else (w - 2))` so terminal shrinks and grows immediately render for the live width `w` instead of stale pre-resize `content_size.width`; `TopBar.on_resize` triggers a top-bar refresh cleanly (`F-12`). Sanitizes `crumb` and `active_group` via `_single_line()`, measures and clips strictly via `cell_len` / `_clip_cells`.
  - When `w >= 96`: always reserves space for ` +Dir N ` (8 cells) + ` ` + ` ↻ r ` (5 cells) inside `content_w` ahead of optional right metadata (shrinking/omitting `right` first if `w=96` is tight with `DUAL` or scan badges), recording exact `(x0, x1, "new_folder")` and `(x0, x1, "refresh")` content cell spans.
  - When `w < 96`: omits both chips cleanly (`action_spans = ()`).
- `FolioApp` FS watch lifecycle (`F-1`, `F-2`, `F-5`):
  - `on_mount`: dispatches initial `"seed"` watch poll after initial directory load and starts repeating timer `self._fs_watch_timer = self.set_interval(DEFAULT_WATCH_POLL_SECONDS, self._on_fs_watch_tick)` when `self.fs_watch_enabled`. Also dispatches `"seed"` after navigation loads (`load_folder`, `_explorer_load_dir`, `pane_b_load_dir`) when `self.is_running`.
  - `on_unmount`: calls `_stop_fs_watch()` (idempotent timer stop + cancel event set + generation bump + in-flight reset).
  - `on_app_focus`: dispatches `_dispatch_fs_watch_poll(reason="focus")` (cancels/supersedes any in-flight `"timer"` poll; treats any still-unseeded local watched dir as changed so post-mount/post-rescan external changes cannot be absorbed as baseline).
  - `on_bash_finished_message`: on ALL non-cancelled completions (`not res.cancelled`), dispatches `_dispatch_fs_watch_poll(reason="bash", force_paths=[p for p in (res.start_cwd, new_cwd) if p])` without stealing focus from `#bash-input`.
  - `_collect_watched_local_dirs`: deterministic priority order (`extra_paths` -> active primary dir -> `explorer_right_listing.path` -> `pane_b_dir` -> `explorer_parent_dir` -> sorted `nodes_by_key[k].path` for `k in self.expanded`), filtering every path through `is_watchable_local_dir`.
  - `_dispatch_fs_watch_poll`: `"timer"` skips if `not fs_watch_enabled`, modal open, `_fs_watch_in_flight`, or Workbench `scan_running`; `"bash"`/`"focus"`/`"seed"` supersede any older in-flight poll via `_cancel_fs_watch_worker()`. Worker wraps `self.post_message(...)` in `try/except RuntimeError` so unmount race never raises unhandled thread exceptions.
  - `on_fs_watch_change_message`: ignores stale generations (`message.generation != self._fs_watch_generation`), clears `_fs_watch_in_flight = False`; if `self.is_running and isinstance(self.screen, ModalScreen)`, suppresses `_apply_quiet_fs_changes` AND skips committing changed keys from `message.snapshots` into `_fs_watch_snapshots` so external changes arriving during a modal are never silently absorbed as baseline and are picked up once the modal closes (`F-13`); otherwise updates and prunes `_fs_watch_snapshots` (bounded `<= MAX_WATCH_SNAPSHOT_CACHE`) and delegates non-empty `changed_dirs` to `_apply_quiet_fs_changes`.
  - `_apply_quiet_fs_changes(self, changed_dirs: Sequence[str], *, reason: str = "timer") -> bool` (`F-2`, `F-15`):
    - NEVER calls `health_cache.invalidate()`, `_dispatch_pin_health_refresh()`, `_dispatch_places_refresh()`, or `action_rescan()`.
    - Preserves `prev_focused = self.focused` across all updates.
    - Explorer: pops changed keys from `_explorer_folder_cache`, sets `_explorer_dossier_sig = None`; if `explorer_dir` changed, re-lists `explorer_center_listing` directly (preserving highlighted folder by path, `_explorer_last_focus_pane`, `explorer_narrow_show_files`, visual anchor, and right-pane file via `preserve_file`, without writing nav history); if `explorer_parent_dir` changed, re-lists `explorer_parent_folders` quietly; if `explorer_right_listing.path` changed, dispatches right listing with `preserve_file`.
    - Workbench: refreshes each changed directory present in `nodes_by_key` (or `root`) via targeted 1-level `_scan_single_dir_metadata` + `apply_directory_update`, guarded by `is_watchable_local_dir`, `safe_stat(..., follow_symlinks=False)` + reparse-point check, `to_native_path`, `is_junction()`, and `DEFAULT_WATCH_MAX_ENTRIES` cap (returning `None` without truncating tree children on oversized/symlink/unwatchable dirs; `F-15`), preserving `#tree` cursor target, `expanded`, `filter_query`, `marked`, and `visual_anchor` without cancelling active scans.
    - Pane B: pops changed keys from `_pane_b_folder_cache` and calls `pane_b_refresh(preserve_path=keep_b, refresh=False)` preserving visual/marks.
    - Calls `self.refresh_surfaces()` once and restores `prev_focused` if drifted.
- `FolioCommands._items`: wires `"New folder (N)"` to `lambda: app.action_new_folder(force_create=True)` and `"Refresh / Rescan current folder (r / F5 / Ctrl+R)"` to `lambda: app.action_rescan(force=True)`.
