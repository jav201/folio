# folio revamp inc-2 graph

## Nodes

BookmarkStore.relink_path
req: R-BK-001
in: BookmarkStore self; str old_path; str new_path; str? label = None
out: RootSummary summary
func: strips quotes, validates via is_valid_path_input, safe_is_dir, probe_dir_access, and strict Path.resolve catching errors, raising ValueError on empty, NUL, missing, or inaccessible targets without crashing
module: src/folio/bookmarks.py
examples: (T-53) new_path `"bad\x00path"` or `'""'` -> raises ValueError
examples: (T-54) chmod 000 dir or Path.resolve raising PermissionError -> raises ValueError

BookmarkStore.is_pinned
req: R-BK-002
in: BookmarkStore self; str path
out: bool pinned
func: normalizes path via _safe_norm_key catching empty, NUL, or deleted-cwd OSError and returns False without raising
module: src/folio/bookmarks.py
examples: (T-55) path `""` or `"rel"` with deleted cwd -> pinned `False`

BookmarkStore.group_for_path
req: R-BK-002
in: BookmarkStore self; str path
out: str group
func: normalizes path via _safe_norm_key catching empty, NUL, or deleted-cwd OSError and returns DEFAULT_GROUP without raising
module: src/folio/bookmarks.py
examples: (T-56) path `"bad\x00path"` or `"rel"` with deleted cwd -> group `"General"`

BookmarkStore.all_roots_by_frecency
req: R-BK-002
in: BookmarkStore self; (Callable) str->bool exists_fn = safe_is_dir
out: list[RootSummary] roots
func: returns unified roots using safe_is_dir by default and catches PermissionError, OSError, RuntimeError, or ValueError from exists_fn as offline True
module: src/folio/bookmarks.py
examples: (T-57) exists_fn raising PermissionError -> root marked offline `True`

plan_transfer
req: R-FO-001
in: str verb; list[str] source_paths; str destination_dir; str policy = "keep_both"
out: OperationPlan plan
func: plans copy or move using fs_safe wrappers and symlink-safe stat, returning an uncommittable plan with destination_error or blocked_reason on empty, NUL, symlink-loop, permission, or OS errors without raising
module: src/folio/fileops.py
examples: (T-58) empty source `""` or destination raising PermissionError -> plan.can_commit is `False` with non-empty error reason

plan_zip
req: R-FO-001
in: list[str] source_paths; str destination_dir; str archive_name; str policy = "keep_both"
out: ZipPlan plan
func: plans archive creation using fs_safe wrappers, returning an uncommittable plan with error reason on empty, NUL, permission, or resolution errors without raising
module: src/folio/fileops.py
examples: (T-59) destination raising OSError -> plan.can_commit is `False` with non-empty destination_error

plan_extract
req: R-FO-001
in: str archive_path; str destination_dir; str policy = "keep_both"
out: ExtractPlan plan
func: plans archive extraction with fail-closed Zip Slip and symlink-loop checks, returning an uncommittable plan with error reason on permission, symlink-loop, or resolution errors without raising
module: src/folio/fileops.py
examples: (T-60) archive_path raising PermissionError or symlink loop inside dest -> plan.can_commit is `False` with error reason

safe_rename
req: R-FO-002
in: str source_path; str new_name
out: Path renamed
func: validates source via is_valid_path_input, to_native_path, and safe_stat(follow_symlinks=False) and raises FileOpError on empty, NUL, missing, or permission-failing paths without crashing
module: src/folio/fileops.py
examples: (T-61) source_path `""` or `"bad\x00path"` -> raises FileOpError

safe_create_folder
req: R-FO-002
in: str parent_dir; str folder_name
out: Path created
func: validates parent via is_valid_path_input, to_native_path, and safe_is_dir and raises FileOpError on empty, NUL, or permission-failing parent paths
module: src/folio/fileops.py
examples: (T-62) parent_dir raising PermissionError -> raises FileOpError

safe_create_file
req: R-FO-002
in: str parent_dir; str file_name
out: Path created
func: validates parent via is_valid_path_input, to_native_path, and safe_is_dir and raises FileOpError on empty, NUL, or permission-failing parent paths
module: src/folio/fileops.py
examples: (T-63) parent_dir `""` -> raises FileOpError

send_to_trash
req: R-FO-002
in: list[str] paths; str? platform_name = None; object? which = None; object? run_cmd = None; object? win32_trash_fn = None
out: TrashOutcome outcome
func: validates targets via is_valid_path_input and safe_stat(follow_symlinks=False) and records invalid or permission-denied targets in outcome.failed without raising or touching cwd
module: src/folio/fileops.py
examples: (T-64) paths `["", "bad\x00path"]` -> outcome.trashed is empty, len(outcome.failed) == 2, and backend never called on cwd

QuickDock.render
req: R-QD-001, R-QD-002
in: QuickDock self
out: Text rendered
func: renders pinned folders using only health_cache.get without synchronous isdir I/O, sanitizes labels, budgets height so bottom Drives fits, wraps chips up to 2 rows, and displays NET, offline !, and NET! badges
module: src/folio/widgets.py
examples: (T-65) cached `"offline"` pin -> rendered contains `"!"` with zero os.path.isdir calls
examples: (T-66) remote anchor `"Z:"` cached `"offline"` -> rendered contains `"DRIVES"` and `"Z:NET!"`

QuickDock.action_activate_item
req: R-QD-001
in: QuickDock self
out: None
func: activates selected QuickDock pin, recent root, or group using safe_is_dir instead of raw os.path.isdir without crashing on offline shares
module: src/folio/widgets.py
examples: (T-81) selected pin raising PermissionError -> warns offline without crashing

QuickDock.on_click
req: R-QD-002
in: QuickDock self; object event
out: None
func: translates outer click x to content column accounting for padding and focus border shift and invokes app.open_drive_anchor when clicking a bottom Drives chip
module: src/folio/widgets.py
examples: (T-67) click on bottom drive chip on focused or unfocused dock -> calls open_drive_anchor with anchor path

FolioTree.render
req: R-WB-001, R-WB-002
in: FolioTree self
out: Text rendered
func: renders full-width elevated column header band, shaded panel metadata columns, palette-safe dimmed locked/offline folders with LOCKED or OFFLINE tags, and strips ANSI/OSC escapes and newlines from names, filetypes, and root banner
module: src/folio/widgets.py
examples: (T-68) non-selected row -> metadata columns shaded on panel token and header band on elevated token
examples: (T-69) folder entry with state `"denied"` -> rendered contains `"LOCKED"` in dimmed gray and strips escape codes

FolioTree.action_toggle_mark
req: R-WB-002
in: FolioTree self
out: None
func: blocks marking denied or offline folder entries via _is_markable in Workbench and logs a non-crashing access notice
module: src/folio/widgets.py
examples: (T-70) current entry state `"denied"` -> marked count stays `0` and warning logged

FolioTree.action_expand_node
req: R-WB-002
in: FolioTree self
out: None
func: blocks expanding denied or offline folder entries in Workbench and logs a non-crashing access notice
module: src/folio/widgets.py
examples: (T-71) current entry state `"denied"` -> node not added to expanded and warning logged

SecondaryFolderPane.render
req: R-PB-001, R-PB-002
in: SecondaryFolderPane self
out: Text rendered
func: renders on $ground base with full-width elevated column header band, shaded panel metadata columns, palette-safe dimmed locked/offline folders with LOCKED or OFFLINE tags on the name column even at narrow width, and strips ANSI/OSC escapes and newlines
module: src/folio/widgets.py
examples: (T-72) non-selected Pane B row -> metadata columns shaded on panel token contrasting against ground base and header band on elevated token
examples: (T-73) Pane B folder with access `"denied"` at width `34` -> rendered contains `"LOCKED"` in dimmed gray

SecondaryFolderPane.on_click
req: R-PB-002
in: SecondaryFolderPane self; object event
out: None
func: ignores mouse clicks on denied or offline folder rows in Dual Pane B
module: src/folio/widgets.py
examples: (T-74) click on denied folder row -> pane_b_cursor unchanged and no drill-in

FolioApp._dispatch_pin_health_refresh
req: R-QD-003
in: FolioApp self
out: int generation
func: increments pin_health_generation, cancels prior worker, and probes pinned roots and anchors asynchronously without mutating shared health_cache off-thread
module: src/folio/app.py
modify: [Data: FolioApp.pin_health_generation] (replace)
examples: (T-75) second dispatch increments pin_health_generation from `1` to `2` and cancels generation `1`

FolioApp.on_pin_health_message
req: R-QD-003
in: FolioApp self; PinHealthMessage message
out: None
func: discards stale generations without writing health_cache and writes access_map into health_cache and refreshes QuickDock only when message.generation matches pin_health_generation
module: src/folio/app.py
examples: (T-76) stale generation `1` carrying `"offline"` while active is `2` -> health_cache unchanged and update discarded

FolioApp.open_drive_anchor
req: R-QD-002
in: FolioApp self; str path
out: None
func: validates drive path via is_valid_path_input, health_cache, and safe_is_dir, opening accessible drives in Pane B, Explorer, or Workbench and blocking cached offline drives cleanly
module: src/folio/app.py
examples: (T-77) accessible drive path -> navigates to drive without crashing

FolioApp._dispatch_pane_b_access_probe
req: R-PB-003
in: FolioApp self; str dir_path
out: int generation
func: increments pane_b_probe_generation, cancels prior Pane B probe worker, and probes child folder access off-thread without mutating shared health_cache
module: src/folio/app.py
modify: [Data: FolioApp.pane_b_probe_generation] (replace)
examples: (T-82) second dispatch increments pane_b_probe_generation from `1` to `2` and cancels generation `1`

FolioApp.on_pane_b_access_probe_message
req: R-PB-003
in: FolioApp self; PaneBAccessProbeMessage message
out: None
func: writes probed states into health_cache and applies them onto pane_b_listing only when generation and normalized dir_path match, discarding stale results
module: src/folio/app.py
modify: [Data: FolioApp.pane_b_listing] (replace)
examples: (T-78) stale generation `1` while active is `2` -> pane_b_listing and health_cache unchanged

FolioApp.pane_b_select_all
req: R-PB-003
in: FolioApp self
out: None
func: excludes denied and offline folders from Dual Pane B select-all multi-select
module: src/folio/app.py
examples: (T-79) Pane B with 1 ok folder, 1 denied folder, and 1 file -> selects `2` accessible items only

FolioApp.pane_b_drill_in
req: R-PB-003
in: FolioApp self; bool inspect_files = True
out: None
func: refuses to drill into denied or offline folders in Dual Pane B and verifies target readability via probe_dir_access before committing pane_b_dir
module: src/folio/app.py
examples: (T-80) selected Pane B folder has access `"denied"` -> pane_b_dir unchanged and warning logged

## Entities

[Data: FolioApp.pin_health_generation]
in: int
desc: monotonically increasing generation counter cancelling stale QuickDock pin health workers

[Data: FolioApp.pane_b_probe_generation]
in: int
desc: monotonically increasing generation counter cancelling stale Dual Pane B child access probe workers

[Data: FolioApp.pane_b_listing]
in: DirListing
desc: lazy 1-level directory listing for Dual Pane B with per-folder access states
