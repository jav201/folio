# folio revamp inc-1 graph

## Nodes

to_native_path
req: R-NET-010
in: str path; bool? is_windows = None
out: str native
func: normalizes slashes and parent segments and adds Windows extended-length or UNC prefix while returning empty string for empty or NUL input
module: src/folio/fs_safe.py
examples: (T-1) path `"//server/share/a/../b"` with is_windows `True` -> native `"\\\\?\\UNC\\server\\share\\b"`
examples: (T-2) path `""` with is_windows `True` -> native `""`

safe_is_dir
req: R-NET-001
in: str path
out: bool result
func: checks whether path is an existing directory via to_native_path and returns False on empty, whitespace, NUL, PermissionError, OSError, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-3) path `""` -> result `False`
examples: (T-4) path `"bad\x00path"` -> result `False`

safe_exists
req: R-NET-002
in: str path
out: bool result
func: checks whether path exists via to_native_path and returns False on empty, whitespace, NUL, PermissionError, OSError, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-5) path `""` -> result `False`
examples: (T-6) path `"denied/share"` raising PermissionError -> result `False`

safe_resolve
req: R-NET-003, R-NET-004
in: str path
out: str resolved
func: resolves path safely, returning empty string on empty, whitespace, or NUL input and falling back to normalized abspath on PermissionError, OSError, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-7) path `"   "` -> resolved `""`
examples: (T-8) path `"Z:/restricted"` when resolve raises RuntimeError -> resolved `"Z:/restricted"`

safe_stat
req: R-NET-005
in: str path; bool follow_symlinks = False
out: object? stat_result
func: queries lstat or stat via to_native_path and returns None on empty, whitespace, NUL, PermissionError, OSError, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-9) path `""` -> stat_result `None`
examples: (T-10) path `"Z:/offline"` raising OSError -> stat_result `None`

is_network_path
req: R-NET-006
in: str path; str? platform_name = None; (Callable) str->int? drive_type_fn = None
out: bool remote
func: classifies UNC paths and Windows DRIVE_REMOTE drives as remote while classifying local drives, backslash or forward-slash extended device paths, empty UNC prefixes, and POSIX paths including triple-slash as non-remote
module: src/folio/fs_safe.py
examples: (T-11) path `"\\\\server\\share\\proj"` -> remote `True`
examples: (T-12) path `"\\\\?\\C:\\Users\\dev"` and `"//?/C:/Users/dev"` on `"nt"` with drive_type_fn `3` -> remote `False`
examples: (T-13) path `"///tmp/local"` on `"posix"` -> remote `False`
examples: (T-14) path `"Z:\\Work"` with drive_type_fn `4` on `"nt"` -> remote `True`

probe_dir_access
req: R-NET-007
in: str path; (Callable) str->object? scandir_fn = None
out: str access
func: probes directory readability via to_native_path, always closes the scan iterator handle, and returns ok, denied on PermissionError or SMB access-denied errors, or offline on missing, invalid, or other errors
module: src/folio/fs_safe.py
examples: (T-15) readable directory -> access `"ok"` and iterator closed
examples: (T-16) directory raising PermissionError -> access `"denied"`
examples: (T-17) missing or NUL directory -> access `"offline"`

PathHealthCache.get_or_probe
req: R-NET-008
in: str path; (Callable) str->str? probe_fn = None
out: str access
func: returns cached AccessState within TTL without holding lock during probe_fn I/O, ignores empty or NUL paths without poisoning cwd, and evicts oldest entries past max_entries
module: src/folio/fs_safe.py
modify: [Data: PathHealthCache._entries] (replace)
examples: (T-18) second call within `30` seconds -> access `"ok"` with probe call count `1`
examples: (T-19) empty path `""` -> access `"offline"` and `_entries` unchanged

list_system_anchors
req: R-EXP-001
in: str? platform_name = None; object? home = None; int? drive_mask = None; list[object]? posix_mount_roots = None; (Callable) str->int? drive_type_fn = None
out: tuple[AnchorRoot, ...] anchors
func: enumerates home and drive or mount root anchors, tags Windows DRIVE_REMOTE drives with is_remote True, and guards home and drive_type errors
module: src/folio/explorer.py
examples: (T-20) Windows mask for C and Z with Z drive_type `4` -> anchor `"Z:"` has is_remote `True`, anchor `"C:"` has is_remote `False`

list_directory_split
req: R-EXP-002, R-EXP-003
in: str path; bool show_hidden = False; str sort_mode = "name_asc"; str? folder_sort = None; str? file_sort = None; frozenset[str] pinned_keys = frozenset(); bool probe_access = False; object? health_cache = None
out: DirListing listing
func: lists one directory via to_native_path, emits clean non-prefixed child paths, excludes symlinks and NTFS junctions from traversable folders, hydrates cached or probed FolderItem.access, and returns error listing on invalid or inaccessible paths
module: src/folio/explorer.py
examples: (T-21) path `"bad\x00path"` -> listing.error non-empty, folders empty
examples: (T-22) directory with readable and denied child folders with probe_access `True` -> child access `"ok"` and `"denied"` with clean paths

probe_folder_access_map
req: R-EXP-003
in: list[str] paths; object? health_cache = None; object? cancel_event = None; (Callable) str->str? probe_fn = None
out: dict[str, str] access_map
func: skips invalid paths and probes readability for valid folder paths via PathHealthCache until cancelled, returning a norm_key to access map
module: src/folio/explorer.py
examples: (T-23) paths with valid ok, valid denied, and empty `""` -> access_map maps only the two valid keys to `"ok"` and `"denied"`

find_under_root
req: R-EXP-004
in: str root; str query; int generation; str scope = "all"; bool show_hidden = False
out: FindFinished result
func: validates root via safe_is_dir, traverses subdirectories via to_native_path, emits clean non-prefixed hit paths, and counts unreadable directories in skipped_errors without aborting
module: src/folio/explorer.py
examples: (T-24) tree containing one unreadable directory -> skipped_errors `1`, cancelled `False`
examples: (T-25) empty root `""` -> skipped_errors `1`, hits empty

MillerCurrentPane.render
req: R-EXP-005, R-EXP-008, R-EXP-009
in: MillerCurrentPane self
out: Text rendered
func: renders remote drive chips with NET badge, renders denied or offline folder rows in palette-safe dimmed gray with LOCKED or OFFLINE tag, strips ANSI/OSC escape sequences and control characters including newlines, and displays an all-locked notice with zero highlighted rows when cursor is negative
module: src/folio/explorer_widgets.py
examples: (T-26) folder with access `"denied"` -> rendered contains `"LOCKED"` and strips OSC/CSI escapes
examples: (T-27) anchor with is_remote `True` -> rendered contains `"NET"`
examples: (T-28) all folders locked with cursor `-1` -> rendered shows all-locked notice and highlights zero rows

MillerCurrentPane.on_click
req: R-EXP-007
in: MillerCurrentPane self; object event
out: None
func: ignores mouse clicks on denied or offline folder rows so selection and drill-in never activate on inaccessible folders
module: src/folio/explorer_widgets.py
examples: (T-29) click on row with access `"denied"` -> cursor unchanged and no drill-in

MillerParentPane.render
req: R-EXP-006
in: MillerParentPane self
out: Text rendered
func: renders inaccessible sibling folders in palette-safe dimmed gray with locked indicator, strips ANSI/OSC escapes and newlines, guards empty explorer_dir when cwd is deleted, and tags remote anchors with NET
module: src/folio/explorer_widgets.py
examples: (T-30) parent sibling with access `"denied"` -> rendered includes dimmed locked style

MillerParentPane.on_click
req: R-EXP-006
in: MillerParentPane self; object event
out: None
func: ignores clicks on inaccessible sibling folder rows instead of navigating into them
module: src/folio/explorer_widgets.py
examples: (T-31) click on sibling with access `"denied"` -> explorer_dir unchanged

ExplorerFilesFinderPane.render
req: R-EXP-008
in: ExplorerFilesFinderPane self
out: Text rendered
func: renders full-width elevated column header band and shaded metadata columns for TYPE, SIZE, and MODIFIED across dark and light palettes
module: src/folio/explorer_widgets.py
examples: (T-32) rendered file table -> full-width header background on elevated token and metadata columns shaded on panel token

AddFolderModal._submit
req: R-NET-009
in: AddFolderModal self
out: None
func: validates and resolves user-entered folder path through safe_is_dir and safe_resolve without crashing on OSError or RuntimeError
module: src/folio/app.py
examples: (T-33) path raising PermissionError -> modal error updated, no exception raised

FolioApp._resolve_startup_folder
req: R-NET-009
in: FolioApp self
out: str? startup_path
func: resolves startup path and last_root via safe_is_dir and safe_resolve, logs errors on inaccessible roots, and falls back safely to cwd without raising
module: src/folio/app.py
examples: (T-34) last_root on offline share -> logs error and falls back to cwd without raising

FolioApp.load_folder
req: R-NET-009
in: FolioApp self; str? path
out: None
func: opens a local or network folder into Workbench using safe_is_dir, safe_resolve, and safe_stat, cancelling Explorer workers and logging an error instead of crashing when unavailable
module: src/folio/app.py
modify: [Data: FolioApp.root] (replace)
examples: (T-35) path raising OSError -> root unchanged and error logged

FolioApp._seed_pane_b_path
req: R-NET-009
in: FolioApp self
out: str path
func: picks initial Pane B directory using safe_is_dir and safe_resolve without raising on offline or denied shares
module: src/folio/app.py
examples: (T-36) saved pane B path raising PermissionError -> skips saved path cleanly without raising

FolioApp.pane_b_load_dir
req: R-NET-009
in: FolioApp self; str path; str select_child = ""; bool refresh = True
out: None
func: loads Pane B directory through safe_is_dir and safe_resolve without raising on unavailable or denied shares
module: src/folio/app.py
modify: [Data: FolioApp.pane_b_dir] (replace)
examples: (T-37) path raising PermissionError -> pane_b_dir unchanged and error logged

FolioApp._explorer_highlighted_folder
req: R-EXP-009
in: FolioApp self
out: FolderItem? folder
func: returns None when center folder list is empty or cursor is negative and otherwise returns the folder at explorer_folder_cursor without clamping negative cursor to zero
module: src/folio/app.py
examples: (T-38) explorer_folder_cursor `-1` with locked folders -> returns `None`

FolioApp._explorer_load_dir
req: R-NET-009, R-EXP-009, R-EXP-011
in: FolioApp self; str path; str select_child = ""; bool refresh = True
out: None
func: loads center and parent Explorer directories safely via safe_resolve and warm health_cache, selects first accessible folder or sets cursor to -1, and dispatches async right listing and child access probe workers
module: src/folio/app.py
modify: [Data: FolioApp.explorer_center_listing] (replace); [Data: FolioApp.explorer_folder_cursor] (replace); [Data: FolioApp.explorer_parent_folders] (replace)
examples: (T-39) directory whose first folder is cached `"denied"` and second is `"ok"` -> explorer_folder_cursor `1`

FolioApp.explorer_move_center
req: R-EXP-009
in: FolioApp self; int delta
out: None
func: moves Explorer center folder cursor while automatically skipping denied and offline folders and handling all-locked directories safely with cursor -1
module: src/folio/app.py
modify: [Data: FolioApp.explorer_folder_cursor] (replace)
examples: (T-40) folders [ok, denied, ok] with cursor `0` and delta `1` -> explorer_folder_cursor `2`
examples: (T-41) folders [denied, offline] -> explorer_folder_cursor `-1`, no crash

FolioApp.explorer_move_parent
req: R-EXP-006
in: FolioApp self; int delta
out: None
func: moves across parent sibling folders while skipping denied and offline sibling folders
module: src/folio/app.py
examples: (T-42) siblings [ok_a, denied_b, ok_c] from `0` with delta `1` -> loads `ok_c`

FolioApp.explorer_select_parent_path
req: R-EXP-006, R-NET-009
in: FolioApp self; str path
out: None
func: blocks navigation into denied or offline parent sibling folders and validates path via safe_is_dir
module: src/folio/app.py
examples: (T-43) denied sibling path -> explorer_dir unchanged and warning logged

FolioApp.explorer_drill_in
req: R-EXP-010, R-EXP-011
in: FolioApp self
out: None
func: refuses to drill into denied or offline folders or stale mismatched right listings and logs a non-crashing access notice
module: src/folio/app.py
examples: (T-44) highlighted folder has access `"denied"` -> explorer_dir unchanged and warning logged

FolioApp.explorer_open_in_workbench
req: R-EXP-010
in: FolioApp self
out: None
func: refuses to open a denied or offline Explorer folder in Workbench and logs a non-crashing access notice
module: src/folio/app.py
examples: (T-45) highlighted folder has access `"denied"` -> view_mode stays `"explorer"` and warning logged

FolioApp.explorer_toggle_mark
req: R-EXP-010
in: FolioApp self; str pane = ""; bool advance = True
out: None
func: blocks marking denied or offline Explorer folders, logs an access notice, and advances cursor only onto accessible folders
module: src/folio/app.py
examples: (T-46) pane `"center"` on `"denied"` folder -> marked count stays `0`

FolioApp.explorer_select_all
req: R-EXP-010
in: FolioApp self; str pane
out: None
func: selects or clears only accessible folders in the Explorer center pane and excludes denied or offline folders from multi-select
module: src/folio/app.py
examples: (T-47) center pane with 2 ok and 2 denied folders -> selects `2` accessible folders only

FolioApp._explorer_dispatch_right_listing
req: R-EXP-011
in: FolioApp self; str target_path; str preserve_file = ""
out: int generation
func: increments explorer_right_generation, cancels prior right-listing worker, and loads right-pane listing asynchronously without cancelling active child access probes
module: src/folio/app.py
modify: [Data: FolioApp.explorer_right_generation] (replace)
examples: (T-48) second right dispatch increments explorer_right_generation from `1` to `2` without changing explorer_probe_generation

FolioApp._explorer_dispatch_access_probe
req: R-EXP-011
in: FolioApp self; str dir_path; str? parent_dir; list[str] paths
out: int generation
func: increments explorer_probe_generation, cancels prior access-probe worker, and runs background probe_folder_access_map without blocking UI
module: src/folio/app.py
modify: [Data: FolioApp.explorer_probe_generation] (replace)
examples: (T-49) second probe dispatch increments explorer_probe_generation from `1` to `2` and cancels generation `1`

FolioApp.on_explorer_right_listing_message
req: R-EXP-011
in: FolioApp self; ExplorerRightListingMessage message
out: None
func: applies right-pane listing only when in explorer mode, generation matches explorer_right_generation, and target_path matches active target
module: src/folio/app.py
modify: [Data: FolioApp.explorer_right_listing] (replace)
examples: (T-50) stale generation `1` while active explorer_right_generation is `2` -> explorer_right_listing unchanged

FolioApp.on_explorer_access_probe_message
req: R-EXP-011
in: FolioApp self; ExplorerAccessProbeMessage message
out: None
func: applies background child and parent access states only when in explorer mode with matching generation and dir_path, repositions cursor off newly locked rows, and re-dispatches right listing on cursor shift
module: src/folio/app.py
modify: [Data: FolioApp.explorer_center_listing] (replace); [Data: FolioApp.explorer_parent_folders] (replace); [Data: FolioApp.explorer_folder_cursor] (replace)
examples: (T-51) stale generation `1` while active explorer_probe_generation is `2` -> explorer_center_listing unchanged
examples: (T-52) matching generation marks folder `0` as `"denied"` -> cursor advances to next `"ok"` folder and re-dispatches right listing

## Entities

[Data: PathHealthCache._entries]
in: dict[str, tuple[str, float]]
desc: bounded TTL map from norm_key(path) to (access_state, monotonic_timestamp)

[Data: FolioApp.explorer_right_generation]
in: int
desc: monotonically increasing generation counter cancelling stale right-pane listing workers

[Data: FolioApp.explorer_probe_generation]
in: int
desc: monotonically increasing generation counter cancelling stale child-folder access-probe workers

[Data: FolioApp.explorer_center_listing]
in: DirListing
desc: direct subfolders and files of explorer_dir with per-folder access states

[Data: FolioApp.explorer_parent_folders]
in: tuple[FolderItem, ...]
desc: sibling folders of explorer_dir in parent pane with per-folder access states

[Data: FolioApp.explorer_right_listing]
in: DirListing
desc: live right-pane files listing of highlighted accessible subfolder

[Data: FolioApp.explorer_folder_cursor]
in: int
desc: index of active accessible folder in explorer_center_listing.folders or -1 when all folders are inaccessible

[Data: FolioApp.root]
in: Entry?
desc: active Workbench root Entry

[Data: FolioApp.pane_b_dir]
in: str
desc: active Dual Split Pane B directory path
