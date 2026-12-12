# folio revamp inc-2 graph

## Nodes

BookmarkStore.relink_path
req: R-BK-001
in: BookmarkStore self; str old_path; str new_path; str? label = None
out: RootSummary summary
func: validates and resolves relink target via safe_is_dir and safe_resolve and raises ValueError on empty, NUL, missing, or inaccessible targets without crashing
module: src/folio/bookmarks.py
examples: (T-53) new_path `"bad\x00path"` -> raises ValueError
examples: (T-54) new_path raising PermissionError -> raises ValueError

BookmarkStore.is_pinned
req: R-BK-002
in: BookmarkStore self; str path
out: bool pinned
func: guards empty, whitespace, or NUL path before normalizing pin key and returns False without raising
module: src/folio/bookmarks.py
examples: (T-55) path `""` with deleted cwd -> pinned `False`

BookmarkStore.group_for_path
req: R-BK-002
in: BookmarkStore self; str path
out: str group
func: guards empty, whitespace, or NUL path before normalizing key and returns DEFAULT_GROUP without raising
module: src/folio/bookmarks.py
examples: (T-56) path `"bad\x00path"` -> group `"General"`

BookmarkStore.all_roots_by_frecency
req: R-BK-002
in: BookmarkStore self; (Callable) str->bool exists_fn = safe_is_dir
out: list[RootSummary] roots
func: returns unified roots using safe_is_dir by default and catches OSError or RuntimeError from exists_fn as offline True
module: src/folio/bookmarks.py
examples: (T-57) exists_fn raising PermissionError -> root marked offline `True`

plan_transfer
req: R-FO-001
in: str kind; list[str] source_paths; str destination_dir; str policy = "keep_both"
out: OperationPlan plan
func: plans copy or move using fs_safe wrappers and raises FileOpError instead of unhandled OSError or RuntimeError on restricted or offline paths
module: src/folio/fileops.py
examples: (T-58) destination raising PermissionError -> raises FileOpError

plan_zip
req: R-FO-001
in: list[str] source_paths; str destination_dir; str archive_name; str policy = "keep_both"
out: ZipPlan plan
func: plans archive creation using fs_safe wrappers and raises FileOpError on permission or resolution errors
module: src/folio/fileops.py
examples: (T-59) destination raising OSError -> raises FileOpError

plan_extract
req: R-FO-001
in: str archive_path; str destination_dir; str policy = "keep_both"
out: ExtractPlan plan
func: plans archive extraction using fs_safe wrappers and raises FileOpError on permission or resolution errors
module: src/folio/fileops.py
examples: (T-60) archive_path raising PermissionError -> raises FileOpError

safe_rename
req: R-FO-002
in: str source_path; str new_name
out: Path renamed
func: validates source via fs_safe and raises FileOpError on invalid or permission-failing paths without crashing
module: src/folio/fileops.py
examples: (T-61) source_path `"bad\x00path"` -> raises FileOpError

safe_create_folder
req: R-FO-002
in: str parent_dir; str folder_name
out: Path created
func: validates parent via fs_safe and raises FileOpError on invalid or permission-failing parent paths
module: src/folio/fileops.py
examples: (T-62) parent_dir raising PermissionError -> raises FileOpError

safe_create_file
req: R-FO-002
in: str parent_dir; str file_name
out: Path created
func: validates parent via fs_safe and raises FileOpError on invalid or permission-failing parent paths
module: src/folio/fileops.py
examples: (T-63) parent_dir `""` -> raises FileOpError

send_to_trash
req: R-FO-002
in: list[str] paths
out: TrashOutcome outcome
func: checks targets via fs_safe and records failures cleanly without raising unhandled OSError on invalid or permission-denied paths
module: src/folio/fileops.py
examples: (T-64) paths `["bad\x00path"]` -> raises FileOpError

QuickDock.render
req: R-QD-001, R-QD-002
in: QuickDock self
out: Text rendered
func: renders pinned folders using only health_cache.get without synchronous isdir I/O and renders a compact clickable bottom Drives strip with NET and offline badges
module: src/folio/widgets.py
examples: (T-65) cached `"offline"` pin -> rendered contains `"!"` with zero os.path.isdir calls
examples: (T-66) remote anchor `"Z:"` -> rendered contains `"DRIVES"` and `"Z:NET"`

QuickDock.on_click
req: R-QD-002
in: QuickDock self; object event
out: None
func: opens clicked drive anchor via app.open_drive_anchor when click lands on a bottom Drives chip
module: src/folio/widgets.py
examples: (T-67) click on bottom drive chip -> calls open_drive_anchor with anchor path

FolioTree.render
req: R-WB-001, R-WB-002
in: FolioTree self
out: Text rendered
func: renders full-width elevated column header band, shaded metadata columns, palette-safe dimmed locked/offline folders with LOCKED or OFFLINE tags, and strips ANSI/OSC escapes and newlines
module: src/folio/widgets.py
examples: (T-68) non-selected row -> metadata columns shaded on panel token and header band on elevated token
examples: (T-69) folder entry with state `"denied"` -> rendered contains `"LOCKED"` in dimmed gray and strips escape codes

FolioTree.action_toggle_mark
req: R-WB-002
in: FolioTree self
out: None
func: blocks marking denied or offline folder entries in Workbench and logs a non-crashing access notice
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
func: renders full-width elevated column header band, shaded metadata columns, palette-safe dimmed locked/offline folders with LOCKED or OFFLINE tags, and strips ANSI/OSC escapes and newlines
module: src/folio/widgets.py
examples: (T-72) non-selected Pane B row -> metadata columns shaded on panel token and header band on elevated token
examples: (T-73) Pane B folder with access `"denied"` -> rendered contains `"LOCKED"` in dimmed gray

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
func: increments pin_health_generation, cancels prior pin health worker, and probes pinned roots and anchors asynchronously into health_cache
module: src/folio/app.py
modify: [Data: FolioApp.pin_health_generation] (replace)
examples: (T-75) second dispatch increments pin_health_generation from `1` to `2` and cancels generation `1`

FolioApp.on_pin_health_message
req: R-QD-003
in: FolioApp self; PinHealthMessage message
out: None
func: refreshes QuickDock only when message.generation matches pin_health_generation and discards stale results
module: src/folio/app.py
examples: (T-76) stale generation `1` while active is `2` -> update discarded

FolioApp.open_drive_anchor
req: R-QD-002
in: FolioApp self; str path
out: None
func: opens an accessible drive anchor from QuickDock Drives strip in the active pane or Explorer and blocks cached offline drives cleanly
module: src/folio/app.py
examples: (T-77) accessible drive path -> navigates to drive without crashing

FolioApp.on_pane_b_access_probe_message
req: R-PB-003
in: FolioApp self; PaneBAccessProbeMessage message
out: None
func: applies background child access states onto pane_b_listing only when generation and dir_path match and discards stale results
module: src/folio/app.py
modify: [Data: FolioApp.pane_b_listing] (replace)
examples: (T-78) stale generation `1` while active is `2` -> pane_b_listing unchanged

FolioApp.pane_b_select_all
req: R-PB-003
in: FolioApp self
out: None
func: excludes denied and offline folders from Dual Pane B select-all multi-select
module: src/folio/app.py
examples: (T-79) Pane B with 1 ok folder, 1 denied folder, and 1 file -> selects `2` accessible items only

FolioApp.pane_b_drill_in
req: R-PB-003
in: FolioApp self
out: None
func: refuses to drill into denied or offline folders in Dual Pane B and logs a non-crashing access notice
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
