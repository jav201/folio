# folio v2.1 inc-1 graph

## Nodes

is_watchable_local_dir
req: R-WATCH-002, R-WATCH-003
in: str|Path path; PathHealthCache? health_cache; Callable? is_remote_fn
out: bool
func: rejects empty, whitespace, NUL, remote network share, and cached denied or offline paths without issuing directory scans
module: src/folio/fs_watch.py
examples: (T-201) `""` or `"/tmp\x00x"` -> `False`; `"\\\\srv\\share"` or cached `"denied"` -> `False`; local `"/tmp/work"` -> `True`

capture_dir_snapshot
req: R-WATCH-001, R-WATCH-002, R-WATCH-003, R-WATCH-004
in: str|Path path; int max_entries; PathHealthCache? health_cache; Callable? is_remote_fn
out: DirectoryWatchSnapshot
func: captures mtime_ns, bounded sorted direct child names and non-symlink-following kinds for a watchable local directory returning an empty snapshot on hostile, missing, remote, or unreadable paths
module: src/folio/fs_watch.py
examples: (T-202) local dir with `sub/` and `a.txt` -> `exists=True`, `entries=(("a.txt", "f"), ("sub", "d"))`, `truncated=False`; dir with 5 entries and `max_entries=3` -> `entry_count=3`, `truncated=True`; remote or missing path -> `exists=False`, `entries=()`

capture_many_snapshots
req: R-WATCH-001, R-WATCH-003, R-WATCH-005
in: Sequence[str] paths; int max_entries; int max_dirs; PathHealthCache? health_cache; Callable? is_remote_fn; Event? cancel_event
out: dict[str, DirectoryWatchSnapshot]
func: deduplicates candidate paths, skips remote and unhealthy directories without scanning, enforces max_dirs and cooperative cancellation, and returns normalized-key snapshots
module: src/folio/fs_watch.py
examples: (T-203) `[local_a, local_a, "\\\\srv\\share"]` -> dict with only `norm_key(local_a)` scanned; set `cancel_event` stops scanning early

detect_changed_dirs
req: R-WATCH-005
in: Mapping[str, DirectoryWatchSnapshot] previous; Mapping[str, DirectoryWatchSnapshot] current
out: tuple[str, ...]
func: compares overlapping watched directory keys and returns deterministically sorted paths whose existence, mtime_ns, entry_count, child names, child kinds, or truncation state changed
module: src/folio/fs_watch.py
examples: (T-204) creating subfolder `newdir` inside watched dir -> returns `(watched_dir,)`; identical snapshots or newly navigated dir -> returns `()`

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
func: translates click x-coordinate into content space and dispatches forced new folder creation or manual refresh when hitting a registered chip span
module: src/folio/widgets.py
examples: (T-206) clicking inside `"new_folder"` span -> calls `action_new_folder(force_create=True)`; clicking inside `"refresh"` span -> calls `action_rescan(force=True)`

KeyLegendBar.render
req: R-REF-003
in: KeyLegendBar self
out: Text
func: renders single-line width-packed key legend surfacing N +Dir and r Refr cues at widths >= 112 in Explorer and Workbench without overflowing viewport width or dropping core chips
module: src/folio/widgets.py
examples: (T-207) 120-col Explorer and Workbench renders both contain `N` `+Dir` and `r` `Refr` with rendered cell width <= content width

MillerCurrentPane.render
req: R-REF-003
in: MillerCurrentPane self
out: Text
func: renders Explorer center folder column including N New folder and r / F5 Refresh discoverability hint when the current folder has no subfolders
module: src/folio/explorer_widgets.py
examples: (T-208) empty Explorer center directory -> rendered output includes `N New folder` and `r / F5 Refresh`

FolioApp.compose
req: R-REF-002
in: FolioApp self
out: ComposeResult
func: mounts clickable TopBar widget with id #top-bar in place of plain Static so header action chips handle clicks
module: src/folio/app.py
examples: (T-209) mounted FolioApp queries `#top-bar` as an instance of `TopBar`

FolioApp.on_mount
req: R-REF-004
in: FolioApp self
out: None
func: initializes workspace views and starts the repeating local directory watch poll interval timer when fs_watch_enabled is True
module: src/folio/app.py
examples: (T-210) mounted FolioApp with `fs_watch_enabled=True` -> `_fs_watch_timer` is active and non-None

FolioApp.on_unmount
req: R-REF-006
in: FolioApp self
out: None
func: stops the repeating filesystem watch timer and signals active watch worker cancellation alongside existing worker teardown
module: src/folio/app.py
examples: (T-211) unmounting FolioApp -> calls `_stop_fs_watch()`, clears `_fs_watch_timer`, and sets `_fs_watch_cancel`

FolioApp.on_app_focus
req: R-REF-004
in: FolioApp self; AppFocus event
out: None
func: triggers an immediate non-blocking local directory watch poll when the terminal window regains focus
module: src/folio/app.py
examples: (T-212) posting `AppFocus` after external `mkdir` -> dispatches watch poll with `reason="focus"` and refreshes active view

FolioApp._render_top_bar
req: R-REF-002
in: FolioApp self; int w; bool big; bool cockpit_on; bool narrow_explorer
out: None
func: builds top bar mode badges, breadcrumb, right metadata, and at widths >= 96 clickable +Dir N and refresh chips with exact cell_len spans omitting chips below 96 columns
module: src/folio/app.py
examples: (T-213) `w=120` -> renders `+Dir N` and refresh chip with valid action spans; `w=80` -> omits both chips and passes empty `action_spans`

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
func: immediately inserts a newly created folder Entry under its parent in Workbench nodes_by_key and children, expands parent, rebuilds tree, and selects the created folder before rescan completes
module: src/folio/app.py
examples: (T-215) creating `fresh_dir` inside Workbench root -> `fresh_dir` appears immediately in `#tree.rows`, `selected_entry().name == "fresh_dir"`, and `parent` is in `expanded`

FolioApp.action_new_folder
req: R-DIR-001, R-DIR-002, R-DIR-003, R-DIR-004, R-DIR-005
in: FolioApp self; bool force_create
out: None
func: prompts for a new folder name honoring force_create during content search, creates the folder safely, makes it immediately visible and selected in Explorer center/right, Workbench, or Pane B, and logs errors cleanly on failure
module: src/folio/app.py
examples: (T-216) Explorer right-pane create inside child `sub` -> navigates into `sub`, selects new folder in `#explorer-center`, focuses `#explorer-center`; duplicate name -> logs error without crash

FolioApp.action_rescan
req: R-REF-001
in: FolioApp self; bool force
out: None
func: invalidates health, directory, preview, and watch caches, refreshes Explorer and Pane B, and in Workbench cancels any active scanner and restarts a fresh scan when force is True
module: src/folio/app.py
examples: (T-217) pressing `F5` or `Ctrl+R` during an active Workbench scan -> cancels old scanner, increments `scan_generation`, and launches fresh scan

FolioApp._collect_watched_local_dirs
req: R-REF-004
in: FolioApp self; Sequence[str] extra_paths
out: tuple[str, ...]
func: gathers active Explorer, Workbench root and expanded dirs, Pane B, and optional extra paths filtered strictly through is_watchable_local_dir so remote or unhealthy shares are never polled
module: src/folio/app.py
examples: (T-218) Explorer at local dir with remote Pane B -> returns only local Explorer dirs and excludes remote Pane B

FolioApp._dispatch_fs_watch_poll
req: R-REF-004, R-REF-005
in: FolioApp self; str reason; Sequence[str] force_paths
out: int
func: launches a non-blocking daemon thread worker to snapshot watchable local directories, skipping timer polls during modals or active scans and reporting unseeded force_paths on Bash completion
module: src/folio/app.py
examples: (T-219) modal open during timer poll -> returns `0` without spawning worker; Bash completion with `force_paths=[cwd]` -> spawns worker and emits `FsWatchChangeMessage`

FolioApp.on_fs_watch_change_message
req: R-REF-004, R-REF-005
in: FolioApp self; FsWatchChangeMessage message
out: None
func: validates generation, updates bounded watch snapshot map, and delegates detected external changes to _apply_quiet_fs_changes outside modal screens
module: src/folio/app.py
examples: (T-220) stale generation message -> ignored; current generation with changed dir -> updates snapshots and calls `_apply_quiet_fs_changes`

FolioApp._apply_quiet_fs_changes
req: R-REF-004, R-REF-005
in: FolioApp self; Sequence[str] changed_dirs; str reason
out: bool
func: quietly syncs affected Explorer, Workbench, and Pane B views on detected filesystem changes while preserving focus, cursor target, active filter, and marked paths
module: src/folio/app.py
examples: (T-221) external `mkdir ext_dir` while Bash input focused -> `ext_dir` appears in Explorer/Workbench listing and `#bash-input` retains focus

FolioApp._stop_fs_watch
req: R-REF-006
in: FolioApp self
out: None
func: stops and clears the repeating watch timer, signals the watch cancel event, increments watch generation, and resets in-flight state safely
module: src/folio/app.py
examples: (T-222) calling `_stop_fs_watch()` with active timer and cancel event -> stops timer, sets cancel event, sets `_fs_watch_timer = None`, `_fs_watch_in_flight = False`

FolioApp.on_bash_finished_message
req: R-REF-005
in: FolioApp self; BashFinishedMessage message
out: None
func: handles Bash drawer command completion, syncing cwd changes as before and triggering an immediate local watch poll on same-directory completion without stealing Bash input focus
module: src/folio/app.py
examples: (T-223) running `mkdir from_bash` in Bash drawer without `cd` -> dispatches watch poll with `reason="bash"` and `force_paths=[cwd]` while `#bash-input` keeps focus

FolioCommands._items
req: R-DIR-004, R-REF-001
in: FolioCommands self
out: list[tuple[str, str, Callable]]
func: registers command palette New folder entry with force_create=True and Refresh/Rescan entry noting r, F5, and Ctrl+R with force=True
module: src/folio/app.py
examples: (T-224) invoking Command Palette New folder callback during content search -> opens NamePromptModal instead of stepping matches
