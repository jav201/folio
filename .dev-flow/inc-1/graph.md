# folio revamp inc-1 graph

## Nodes

safe_is_dir
req: R-NET-001
in: str path
out: bool result
func: checks whether path is an existing directory and returns False on empty, NUL, PermissionError, or OSError
module: src/folio/fs_safe.py
examples: (T-1) path `""` -> result `False`
examples: (T-2) path "bad\x00path" -> result `False`

safe_exists
req: R-NET-002
in: str path
out: bool result
func: checks whether path exists and returns False on empty, NUL, PermissionError, or OSError
module: src/folio/fs_safe.py
examples: (T-3) path `""` -> result `False`
examples: (T-4) path "denied/share" raising PermissionError -> result `False`

safe_resolve
req: R-NET-003, R-NET-004
in: str path
out: str resolved
func: resolves path safely, returning empty string on empty or NUL input and falling back to normalized abspath on OSError or PermissionError
module: src/folio/fs_safe.py
examples: (T-5) path `""` -> resolved `""`
examples: (T-6) path "Z:/restricted" when resolve raises PermissionError -> resolved "Z:/restricted"

safe_stat
req: R-NET-005
in: str path; bool follow_symlinks = False
out: object? stat_result
func: queries lstat or stat on path and returns None on empty, NUL, PermissionError, or OSError
module: src/folio/fs_safe.py
examples: (T-7) path `""` -> stat_result `None`
examples: (T-8) path "Z:/offline" raising OSError -> stat_result `None`

is_network_path
req: R-NET-006
in: str path; str? platform_name = None; (Callable) str->int? drive_type_fn = None
out: bool remote
func: classifies UNC paths and Windows DRIVE_REMOTE drives as remote and local or POSIX paths as non-remote
module: src/folio/fs_safe.py
examples: (T-9) path "\\\\server\\share\\proj" -> remote `True`
examples: (T-10) path "Z:\\Work" with drive_type_fn returning `4` on "nt" -> remote `True`
examples: (T-11) path "C:\\Users\\dev" with drive_type_fn returning `3` on "nt" -> remote `False`

probe_dir_access
req: R-NET-007
in: str path; (Callable) str->object? scandir_fn = None
out: str access
func: probes whether a directory can be listed, returning ok, denied on PermissionError or WinError 5, or offline on missing, invalid, or other OSError
module: src/folio/fs_safe.py
examples: (T-12) readable directory -> access `"ok"`
examples: (T-13) directory raising PermissionError -> access `"denied"`
examples: (T-14) missing directory -> access `"offline"`

PathHealthCache.get_or_probe
req: R-NET-008
in: str path; (Callable) str->str? probe_fn = None
out: str access
func: returns cached AccessState within TTL window without calling probe_fn again, or probes and stores fresh state on miss or expiry
module: src/folio/fs_safe.py
modify: [Data: PathHealthCache._entries] (replace)
examples: (T-15) second call within `30` seconds -> access `"ok"` with probe call count `1`
examples: (T-16) call after TTL expiry -> probe call count `2`

list_system_anchors
req: R-EXP-001
in: str? platform_name = None; object? home = None; int? drive_mask = None; list[object]? posix_mount_roots = None; (Callable) str->int? drive_type_fn = None
out: tuple[AnchorRoot, ...] anchors
func: enumerates home and drive or mount root anchors and sets is_remote True for Windows DRIVE_REMOTE drives
module: src/folio/explorer.py
examples: (T-17) Windows mask for C and Z with Z drive_type `4` -> anchor "Z:" has is_remote `True`, anchor "C:" has is_remote `False`

list_directory_split
req: R-EXP-002, R-EXP-003
in: str path; bool show_hidden = False; str sort_mode = "name_asc"; str? folder_sort = None; str? file_sort = None; frozenset[str] pinned_keys = frozenset(); bool probe_access = False; object? health_cache = None
out: DirListing listing
func: lazily lists one directory through native_path, returns error string on OSError without raising, and annotates FolderItem.access when probe_access is True
module: src/folio/explorer.py
examples: (T-18) inaccessible directory -> listing.error non-empty, folders empty
examples: (T-19) directory with readable and denied child folders with probe_access `True` -> child access `"ok"` and `"denied"`

probe_folder_access_map
req: R-EXP-003
in: list[str] paths; object? health_cache = None; object? cancel_event = None; (Callable) str->str? probe_fn = None
out: dict[str, str] access_map
func: probes readability for each folder path via PathHealthCache until cancelled and returns a norm_key to access map
module: src/folio/explorer.py
examples: (T-20) two paths with ok and denied probes -> access_map maps keys to `"ok"` and `"denied"`

find_under_root
req: R-EXP-004
in: str root; str query; int generation; str scope = "all"; bool show_hidden = False
out: FindFinished result
func: runs BFS filename search through native_path, counting unreadable directories in skipped_errors without aborting
module: src/folio/explorer.py
examples: (T-21) tree containing one unreadable directory -> skipped_errors `1`, cancelled `False`

MillerCurrentPane.render
req: R-EXP-005, R-EXP-008
in: MillerCurrentPane self
out: Text rendered
func: renders remote drive chips with NET badge and renders denied or offline folder rows in dimmed neutral gray with LOCKED or OFFLINE tag
module: src/folio/explorer_widgets.py
examples: (T-22) folder with access `"denied"` -> rendered contains `"LOCKED"`
examples: (T-23) anchor with is_remote `True` -> rendered contains `"NET"`

MillerCurrentPane.on_click
req: R-EXP-007
in: MillerCurrentPane self; object event
out: None
func: ignores mouse clicks on denied or offline folder rows so selection and drill-in do not activate on inaccessible folders
module: src/folio/explorer_widgets.py
examples: (T-24) click on row with access `"denied"` -> cursor unchanged and no drill-in

MillerParentPane.render
req: R-EXP-006
in: MillerParentPane self
out: Text rendered
func: renders inaccessible sibling folders in dimmed neutral gray with locked indicator
module: src/folio/explorer_widgets.py
examples: (T-25) parent sibling with access `"denied"` -> rendered includes dimmed locked style

MillerParentPane.on_click
req: R-EXP-006
in: MillerParentPane self; object event
out: None
func: ignores clicks on inaccessible sibling folder rows instead of navigating into them
module: src/folio/explorer_widgets.py
examples: (T-26) click on sibling with access `"denied"` -> explorer_dir unchanged

ExplorerFilesFinderPane.render
req: R-EXP-008
in: ExplorerFilesFinderPane self
out: Text rendered
func: renders shaded column header band and shaded metadata column backgrounds for TYPE, SIZE, and MODIFIED to delimit columns visually
module: src/folio/explorer_widgets.py
examples: (T-27) rendered file table -> spans include background shading on metadata columns and header row

AddFolderModal._submit
req: R-NET-009
in: AddFolderModal self
out: None
func: validates and resolves user-entered folder path through safe_is_dir and safe_resolve without crashing on OSError
module: src/folio/app.py
examples: (T-28) path raising PermissionError -> modal error updated, no exception raised

FolioApp._resolve_startup_folder
req: R-NET-009
in: FolioApp self
out: str? startup_path
func: resolves startup path and last_root via safe_is_dir and safe_resolve, falling back safely to cwd when offline or denied
module: src/folio/app.py
examples: (T-29) last_root on offline share -> falls back to cwd without raising

FolioApp.load_folder
req: R-NET-009
in: FolioApp self; str? path
out: None
func: opens a local or network folder into Workbench using safe_is_dir and safe_resolve, logging an error instead of crashing when unavailable
module: src/folio/app.py
modify: [Data: FolioApp.root] (replace)
examples: (T-30) path raising OSError -> root unchanged and error logged

FolioApp.pane_b_load_dir
req: R-NET-009
in: FolioApp self; str path; str select_child = ""; bool refresh = True
out: None
func: loads Pane B directory through safe_is_dir and safe_resolve without raising on unavailable or denied shares
module: src/folio/app.py
modify: [Data: FolioApp.pane_b_dir] (replace)
examples: (T-31) path raising PermissionError -> pane_b_dir unchanged and error logged

FolioApp.explorer_move_center
req: R-EXP-009
in: FolioApp self; int delta
out: None
func: moves Explorer center folder cursor while automatically skipping denied and offline folders and handling all-locked directories safely
module: src/folio/app.py
modify: [Data: FolioApp.explorer_folder_cursor] (replace)
examples: (T-32) folders [ok, denied, ok] with cursor `0` and delta `1` -> explorer_folder_cursor `2`
examples: (T-33) folders [denied, offline] -> explorer_folder_cursor `-1`, no crash

FolioApp.explorer_drill_in
req: R-EXP-010
in: FolioApp self
out: None
func: refuses to drill into a denied or offline folder or one whose right listing reported access error, logging an access notice instead
module: src/folio/app.py
examples: (T-34) highlighted folder has access `"denied"` -> explorer_dir unchanged and warning logged

FolioApp.explorer_open_in_workbench
req: R-EXP-010
in: FolioApp self
out: None
func: refuses to open a denied or offline Explorer folder in Workbench and logs a non-crashing access notice
module: src/folio/app.py
examples: (T-35) highlighted folder has access `"denied"` -> view_mode stays `"explorer"` and warning logged

FolioApp.explorer_toggle_mark
req: R-EXP-010
in: FolioApp self; str pane = ""; bool advance = True
out: None
func: blocks marking denied or offline Explorer folders and logs an access notice without adding them to the marked queue
module: src/folio/app.py
examples: (T-36) pane `"center"` on `"denied"` folder -> marked count stays `0`

FolioApp._explorer_dispatch_async_probes
req: R-EXP-011
in: FolioApp self; str dir_path; str? parent_dir; str target_right_path; str preserve_file = ""
out: int generation
func: increments explorer_nav_generation, cancels prior Explorer nav worker, and dispatches non-blocking right-pane listing and child access probe workers
module: src/folio/app.py
modify: [Data: FolioApp.explorer_nav_generation] (replace)
examples: (T-37) second dispatch increments generation from `1` to `2` and cancels generation `1`

FolioApp.on_explorer_right_listing_message
req: R-EXP-011
in: FolioApp self; ExplorerRightListingMessage message
out: None
func: applies right-pane listing only when message.generation matches explorer_nav_generation and discards stale results
module: src/folio/app.py
modify: [Data: FolioApp.explorer_right_listing] (replace)
examples: (T-38) message with stale generation `1` while active generation is `2` -> explorer_right_listing unchanged

FolioApp.on_explorer_access_probe_message
req: R-EXP-011
in: FolioApp self; ExplorerAccessProbeMessage message
out: None
func: applies background child access states onto center and parent folder items only when generation matches and repositions cursor off newly detected locked rows
module: src/folio/app.py
modify: [Data: FolioApp.explorer_center_listing] (replace)
examples: (T-39) message with stale generation `1` while active generation is `2` -> explorer_center_listing unchanged
examples: (T-40) matching generation marks folder `0` as `"denied"` -> cursor advances to next `"ok"` folder

## Entities

[Data: PathHealthCache._entries]
in: dict[str, tuple[str, float]]
desc: TTL-bounded map from norm_key(path) to (access_state, monotonic_timestamp)

[Data: FolioApp.explorer_nav_generation]
in: int
desc: monotonically increasing generation counter cancelling stale Explorer async listing and access-probe workers

[Data: FolioApp.explorer_center_listing]
in: DirListing
desc: direct subfolders and files of explorer_dir with per-folder access states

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
