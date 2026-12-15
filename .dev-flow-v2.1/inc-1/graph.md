# folio v2.1 inc-1 graph

## Nodes

is_watchable_local_dir
req: R-WATCH-002, R-WATCH-003
in: str|Path path; PathHealthCache? health_cache; Callable? is_remote_fn
out: bool
func: rejects empty, whitespace, NUL, device-UNC, POSIX remote mount, remote network share, and cached denied or offline paths without issuing directory scans
module: src/folio/fs_watch.py
examples: (T-201) `""`, `"   "`, `"/tmp\x00x"`, `"\\\\.\\UNC\\srv\\share"`, `"\\\\srv\\share"`, or cached `"denied"`/`"offline"` -> `False` with 0 scans; local `"/tmp/work"` -> `True`

capture_dir_snapshot
req: R-WATCH-001, R-WATCH-002, R-WATCH-003, R-WATCH-004
in: str|Path path; int max_entries; PathHealthCache? health_cache; Callable? is_remote_fn
out: DirectoryWatchSnapshot
func: captures mtime_ns, bounded sorted direct child names and non-symlink/junction-following kinds for a watchable local directory without calling lstat on POSIX DirEntry children, checking ancestor symlinks against Linux remote mounts, catching per-child errors, recording directory scandir failures into health_cache, and returning an empty snapshot on hostile, missing, reparse-point, remote, or unreadable paths
module: src/folio/fs_watch.py
examples: (T-202) local dir with `sub/`, `a.txt`, and symlink `lnk` -> `exists=True`, `entries=(("a.txt", "f"), ("lnk", "l"), ("sub", "d"))`, `truncated=False`; dir with 5 entries and `max_entries=3` -> `entry_count=3`, `truncated=True`; remote, symlink-ancestor-to-remote, missing, or unreadable path -> `exists=False`, `entries=()`

capture_many_snapshots
req: R-WATCH-001, R-WATCH-003, R-WATCH-005
in: Sequence[str] paths; int max_entries; int max_dirs; PathHealthCache? health_cache; Callable? is_remote_fn; Event? cancel_event
out: dict[str, DirectoryWatchSnapshot]
func: deduplicates candidate paths with guarded norm_key, skips remote and unhealthy directories without scanning, enforces max_dirs and cooperative cancellation, and returns normalized-key snapshots
module: src/folio/fs_watch.py
examples: (T-203) `[local_a, local_a, "\\\\srv\\share"]` -> dict with only `norm_key(local_a)` scanned; `max_dirs=1` scans at most 1 dir; set `cancel_event` stops scanning early

detect_changed_dirs
req: R-WATCH-005
in: Mapping[str, DirectoryWatchSnapshot] previous; Mapping[str, DirectoryWatchSnapshot] current
out: tuple[str, ...]
func: compares overlapping watched directory keys strictly on exists, mtime_ns, entry_count, entries, and truncated ignoring path string spelling, returning deterministically sorted changed paths
module: src/folio/fs_watch.py
examples: (T-204) creating, deleting, renaming, or changing kind of child in watched dir -> returns `(watched_dir,)`; identical snapshots with `/tmp/a` vs `/tmp/a/` or newly navigated dir -> returns `()`

TopBar.set_bar_content
req: R-REF-002
in: TopBar self; Text text; Sequence[tuple[int, int, str]] action_spans
out: None
func: stores clickable chip cell spans for new_folder and refresh actions and updates the top bar rendered text
module: src/folio/widgets.py
examples: (T-205) `set_bar_content(txt, [(80, 88, "new_folder"), (89, 94, "refresh")])` -> stores both action spans and updates Static text

TopBar.on_click
req: R-REF-002, R-DIR-004, R-REF-001
in: TopBar self; Click event
out: None
func: ignores non-left clicks and CSS padding clicks where get_content_offset returns None, translates content x-coordinate, and dispatches forced new folder creation or manual refresh on chip hit
module: src/folio/widgets.py
examples: (T-206) clicking padding `x=0` (`content_off is None`) -> ignored; clicking `"new_folder"` span -> calls `action_new_folder(force_create=True)`; clicking `"refresh"` span -> calls `action_rescan(force=True)`

KeyLegendBar.render
req: R-REF-003
in: KeyLegendBar self
out: Text
func: renders single-line width-packed key legend surfacing N +Dir and r Refr cues across Explorer, Workbench, and Dual Split at widths >= 112 with zero dropped active controls and exact cell-width fit
module: src/folio/widgets.py
examples: (T-207) 112-col, 120-col, 148-col, and 200-col Explorer, Workbench, and Dual Split renders contain `N`/`+Dir`, `r`/`Refr`, `? Keys`, `q Quit`, and all mode chips with `cell_len <= content_w`

MillerCurrentPane.render
req: R-REF-003
in: MillerCurrentPane self
out: Text
func: renders Explorer center folder column including two compact <=23-cell discoverability lines for N New dir and r / F5 Refresh when the current folder has no subfolders so nothing clips on narrow Miller columns
module: src/folio/explorer_widgets.py
examples: (T-208) empty Explorer center directory at `(96, 24)`, `(120, 34)`, and `(150, 44)` -> renders `N New dir · n File` and `r / F5 Refresh` with every line `cell_len <= content_size.width`

FolioApp.compose
req: R-REF-002
in: FolioApp self
out: ComposeResult
func: mounts clickable TopBar widget with id #top-bar in place of plain Static so header action chips handle clicks without taking focus
module: src/folio/app.py
examples: (T-209) mounted FolioApp queries `#top-bar` as an instance of `TopBar` with `can_focus is False`

FolioApp.on_mount
req: R-REF-004
in: FolioApp self
out: None
func: initializes workspace views, dispatches an immediate local baseline watch seed poll, and starts the repeating local directory watch poll interval timer when fs_watch_enabled is True
module: src/folio/app.py
examples: (T-210) mounted FolioApp with `fs_watch_enabled=True` -> `_fs_watch_timer` is active and initial local baseline snapshot is seeded; with `fs_watch_enabled=False` -> `_fs_watch_timer` is None

FolioApp.on_unmount
req: R-REF-006
in: FolioApp self
out: None
func: stops the repeating filesystem watch timer and signals active watch worker cancellation alongside existing worker teardown without raising
module: src/folio/app.py
examples: (T-211) unmounting FolioApp -> calls `_stop_fs_watch()`, clears `_fs_watch_timer`, and sets `_fs_watch_cancel`

FolioApp.on_app_focus
req: R-REF-004
in: FolioApp self; AppFocus event
out: None
func: supersedes any in-flight timer poll and triggers an immediate non-blocking local directory watch poll when the terminal window regains focus, treating unseeded watched dirs as changed so rapid external edits are never missed
module: src/folio/app.py
examples: (T-212) posting `AppFocus` after external `mkdir` immediately after mount or `action_rescan` -> dispatches watch poll with `reason="focus"` and refreshes active local view while skipping remote shares

FolioApp._render_top_bar
req: R-REF-002
in: FolioApp self; int w; bool big; bool cockpit_on; bool narrow_explorer
out: None
func: sanitizes crumb and group with _single_line, measures strictly with cell_len against live width w - 2 on resize, reserves clickable +Dir N and refresh chips ahead of optional right metadata at w >= 96, and omits chips cleanly below 96 columns
module: src/folio/app.py
examples: (T-213) `w=96` (including DUAL + CJK path, or resized `140 -> 96`) and `w=120` -> renders `+Dir N` and refresh chip unclipped with exact `cell_len` action spans; `w=95` and `w=80` -> omits both chips and passes empty `action_spans`

FolioApp.refresh_surfaces
req: R-REF-002
in: FolioApp self
out: None
func: refreshes layout surfaces and delegates top-bar rendering to _render_top_bar for both Explorer and Workbench views
module: src/folio/app.py
examples: (T-214) switching between Explorer and Workbench at 120 cols -> `#top-bar` retains clickable `+Dir N` and refresh chips

FolioApp._insert_workbench_created_entry
req: R-DIR-002
in: FolioApp self; str parent_dir; Path created
out: bool
func: immediately inserts a newly created folder Entry under its parent in Workbench nodes_by_key and deduplicated children, expands parent, rebuilds tree, selects the created folder before rescan completes, and reports if hidden by an active filter
module: src/folio/app.py
examples: (T-215) creating `fresh_dir` inside Workbench root or subfolder -> `fresh_dir` appears immediately in `#tree.rows`, `selected_entry().name == "fresh_dir"`, and `parent` is in `expanded`

FolioApp.action_new_folder
req: R-DIR-001, R-DIR-002, R-DIR-003, R-DIR-004, R-DIR-005
in: FolioApp self; bool force_create
out: None
func: prompts for a new folder name honoring force_create during content search, creates the folder safely, makes it immediately visible and selected in Explorer center/right (syncing Pane B only on boundary-safe overlap), Workbench (even during active scan), or Pane B (syncing any overlapping Pane A dir via boundary-safe overlap), and logs errors cleanly on failure
module: src/folio/app.py
examples: (T-216) Explorer right-pane create inside child `sub` -> navigates into `sub`, selects new folder in `#explorer-center`, focuses `#explorer-center`; Pane B create in `explorer_dir` -> refreshes both Pane B and Pane A; duplicate name -> logs error without crash

FolioApp.action_rescan
req: R-REF-001
in: FolioApp self; bool force
out: None
func: cancels any active watch worker, clears watch snapshots, invalidates health_cache before Pane B refresh, clears directory and preview caches, preserves Explorer right-pane file cursor, cancels and restarts an active Workbench scan when force is True, and seeds a fresh local watch baseline
module: src/folio/app.py
examples: (T-217) pressing `r`, `F5`, or `Ctrl+R` during an active Workbench scan -> cancels old scanner, increments `scan_generation`, launches fresh scan, and keeps 0-arg `action_rescan()` compatibility

FolioApp._collect_watched_local_dirs
req: R-REF-004
in: FolioApp self; Sequence[str] extra_paths
out: tuple[str, ...]
func: gathers extra_paths, primary active dir, explorer_right_listing.path, pane_b_dir, explorer_parent_dir, and sorted Workbench expanded node paths filtered strictly through is_watchable_local_dir so remote or unhealthy shares are never polled
module: src/folio/app.py
examples: (T-218) Explorer at local dir with remote Pane B -> returns only local Explorer dirs and excludes remote Pane B; Workbench expanded keys resolve to real node paths in deterministic order

FolioApp._dispatch_fs_watch_poll
req: R-REF-004, R-REF-005
in: FolioApp self; str reason; Sequence[str] force_paths
out: int
func: launches a non-blocking daemon thread worker to snapshot watchable local directories, skipping timer polls during modals, in-flight polls, or active Workbench scans, superseding older polls on bash/focus/seed, filtering force_paths, and guarding post_message against shutdown RuntimeError
module: src/folio/app.py
examples: (T-219) modal open during timer poll -> returns `0` without spawning worker; Bash or focus poll while timer poll in flight -> cancels timer poll and emits `FsWatchChangeMessage`

FolioApp.on_fs_watch_change_message
req: R-REF-004, R-REF-005
in: FolioApp self; FsWatchChangeMessage message
out: None
func: drops stale generations without corrupting newer in-flight state, clears in-flight on matching generation, preserves prior baseline for changed keys suppressed during a ModalScreen so changes are picked up after modal close, prunes bounded _fs_watch_snapshots, and delegates detected external changes to _apply_quiet_fs_changes outside modal screens
module: src/folio/app.py
examples: (T-220) stale generation message -> ignored; change arriving during ModalScreen -> suppressed without overwriting changed baseline so next poll applies it; current generation outside modal -> prunes snapshots and calls `_apply_quiet_fs_changes`

FolioApp._apply_quiet_fs_changes
req: R-REF-004, R-REF-005
in: FolioApp self; Sequence[str] changed_dirs; str reason
out: bool
func: quietly syncs affected Explorer center/parent/right panes, Workbench changed directories via entry-capped non-symlink-following 1-level apply_directory_update, and Pane B without calling health_cache.invalidate or pin/places probes while preserving focus, cursor target, visual mode, active filter, and marked paths
module: src/folio/app.py
examples: (T-221) external `mkdir ext_dir` while Bash input focused -> `ext_dir` appears in Explorer/Workbench/Pane B with `#bash-input` retaining focus and 0 remote health probes triggered; symlink or oversized >2000-entry dir skipped cleanly without UI freeze

FolioApp._stop_fs_watch
req: R-REF-006
in: FolioApp self
out: None
func: idempotently stops and clears the repeating watch timer, signals the watch cancel event, increments watch generation, and resets in-flight state safely
module: src/folio/app.py
examples: (T-222) calling `_stop_fs_watch()` twice with active timer and cancel event -> stops timer, sets cancel event, sets `_fs_watch_timer = None`, `_fs_watch_in_flight = False` without raising

FolioApp.on_bash_finished_message
req: R-REF-005
in: FolioApp self; BashFinishedMessage message
out: None
func: handles Bash drawer command completion, syncing cwd changes as before and dispatching an immediate local watch poll with start_cwd and new_cwd on every non-cancelled completion without stealing Bash input focus
module: src/folio/app.py
examples: (T-223) running `mkdir from_bash` in Bash drawer without `cd` -> dispatches watch poll with `reason="bash"` and `force_paths=[cwd]` while `#bash-input` keeps focus

FolioCommands._items
req: R-DIR-004, R-REF-001
in: FolioCommands self
out: list[tuple[str, str, Callable]]
func: registers command palette New folder entry with force_create=True and Refresh/Rescan entry noting r, F5, and Ctrl+R with force=True
module: src/folio/app.py
examples: (T-224) invoking Command Palette New folder callback during content search -> opens NamePromptModal instead of stepping matches; Refresh callback calls `action_rescan(force=True)`
