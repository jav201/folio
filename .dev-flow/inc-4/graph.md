# folio revamp inc-4 graph

## Nodes

MillerParentPane.render
req: R-RAIL-001, R-CLIP-001
in: MillerParentPane self
out: Text rendered
func: renders Option A Explorer Places rail with explicit height budgeting so DRIVES never clips, clickable sanitized CLIPBOARD chip, RECOMMENDED Smart Places with source badges, and dimmed locked-gray inaccessible rows
module: src/folio/explorer_widgets.py
examples: (T-108) Places rail with 20 Smart Places, ANSI labels, and clipboard path at 120x34 -> renders `[CLIPBOARD]`, `RECOMMENDED`, `[1D]`, and `DRIVES` with ANSI escapes stripped and all lines within viewport height
examples: (T-109) cached offline Smart Place -> rendered in dimmed gray with `OFFLINE` tag

MillerParentPane.on_click
req: R-RAIL-002, R-CLIP-001
in: MillerParentPane self; object event
out: None
func: silently ignores clicks on cached inaccessible Places rail rows with zero cursor or event-log mutation and activates clicked accessible Smart Place, Clipboard chip, or Drive via explorer_activate_places_rail_item
module: src/folio/explorer_widgets.py
examples: (T-110) click on cached offline Smart Place row -> explorer_dir, explorer_places_cursor, and event_log unchanged
examples: (T-111) click on `[CLIPBOARD]` chip row -> navigates Explorer to clipboard target_dir

MillerParentPane.action_activate_row
req: R-RAIL-002, R-CLIP-001
in: MillerParentPane self
out: None
func: activates highlighted Places rail row via explorer_activate_places_rail_item when Places rail is active and focuses center or right pane outside Places rail
module: src/folio/explorer_widgets.py
examples: (T-127) focused Places rail on accessible Smart Place + Enter -> jumps Explorer and closes J toggle

MillerParentPane.action_pin_place
req: R-RAIL-003
in: MillerParentPane self
out: None
func: delegates pin keypress in Places rail mode to explorer_pin_selected_place and falls back to action_pin_toggle outside Places rail
module: src/folio/explorer_widgets.py
examples: (T-112) focused Places rail on Smart Place + `p` -> pins place into active group

MillerParentPane.action_dismiss_place
req: R-RAIL-004
in: MillerParentPane self
out: None
func: delegates dismiss keypress in Places rail mode to explorer_dismiss_selected_place and falls back to action_reveal_fm outside Places rail
module: src/folio/explorer_widgets.py
examples: (T-113) focused Places rail on Smart Place + `x` -> dismisses place permanently

KeyLegendBar.render
req: R-LEG-001
in: KeyLegendBar self
out: Text rendered
func: packs single-line context-aware Places rail key hints (Jump, Pin, Hide, Parent/Center, Path) via width-aware _pack_chips exempting focused Places rail from marked-queue override and shows J Places and ^L Path in Explorer browse mode within terminal width
module: src/folio/widgets.py
examples: (T-114) Explorer Places rail focused at 80x24 and 120x34 (even with marked items) -> single line <= content_w containing `Pin`, `Hide`, and `Parent`

FuzzyWorkspaceHubModal._rebuild
req: R-HUB-001
in: FuzzyWorkspaceHubModal self
out: None
func: rebuilds Workspace Hub with #auto chip after #All, non-blocking root existence checks, deduplicated non-dismissed sanitized Smart Places tagged AUTO, and index-keyed Option IDs keeping 5 modal buttons
module: src/folio/op_modals.py
examples: (T-115) query `"#auto"` in Workspace Hub -> lists only deduplicated Smart Places with source badges, sanitized escapes, and zero DuplicateID crashes

FuzzyWorkspaceHubModal._highlighted_path
req: R-HUB-001
in: FuzzyWorkspaceHubModal self
out: str? path
func: resolves highlighted option path from unified _visible_entries across bookmark roots, Smart Places, and add-new fallback so Enter opens Smart Places cleanly
module: src/folio/op_modals.py
examples: (T-128) Enter from `#hub-query` with `#auto` Smart Place highlighted -> dismisses with Smart Place path instead of `__add__`

FuzzyWorkspaceHubModal.action_dismiss_selected
req: R-HUB-002
in: FuzzyWorkspaceHubModal self
out: None
func: permanently dismisses highlighted Smart Place from Workspace Hub via app.dismiss_smart_place and rebuilds options
module: src/folio/op_modals.py
examples: (T-116) Alt+X on Smart Place row in Hub -> persists dismissal and removes row from Hub list

FuzzyWorkspaceHubModal.action_archive_selected
req: R-HUB-002
in: FuzzyWorkspaceHubModal self
out: None
func: logs non-crashing info notice without mutating pins when invoked on a Smart Place row and preserves archive toggle for bookmark roots
module: src/folio/op_modals.py
examples: (T-117) Alt+A on Smart Place row in Hub -> logs info notice without crashing or modifying pins

FuzzyWorkspaceHubModal.action_relink_selected
req: R-HUB-002
in: FuzzyWorkspaceHubModal self
out: None
func: logs non-crashing info notice without dismissing to relink when invoked on a Smart Place row and preserves relink for bookmark roots
module: src/folio/op_modals.py
examples: (T-118) Alt+L on Smart Place row in Hub -> keeps Hub open with info notice and zero crash

FuzzyWorkspaceHubModal.action_rename_group
req: R-HUB-002
in: FuzzyWorkspaceHubModal self
out: None
func: refuses renaming synthetic #auto filter or highlighted Smart Place row with non-crashing info notice and preserves group rename for bookmark roots
module: src/folio/op_modals.py
examples: (T-129) Alt+R with `#auto` or Smart Place highlighted -> keeps Hub open with info notice and mutates no group

FolioApp.action_toggle_explorer_places_rail
req: R-RAIL-001
in: FolioApp self
out: None
func: guards modal/Input/Finder mode, refreshes clipboard, toggles explorer_places_rail in subfolder (focusing #explorer-parent ON or #explorer-center OFF), and focuses rail at filesystem root
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_rail] (replace); [Data: FolioApp.explorer_places_cursor] (replace); [Data: FolioApp.clipboard_jump_path] (replace)
examples: (T-119) press `J` from Explorer subfolder at 80x24 and 120x34 -> `explorer_places_rail` becomes `True`, `#explorer-parent` visible and focused

FolioApp.refresh_surfaces
req: R-RAIL-001
in: FolioApp self
out: None
func: reveals #explorer-parent at full width when explorer_places_rail is active on narrow viewports (< 96 cols), widens #explorer-parent to 25% on wide viewports when Places rail is active, and hides it when toggled off; Explorer history replay (_step_nav_history), glide-up (explorer_glide_up), and narrow dual-split focus (_focus_pane_a_widget) reset explorer_places_rail=False before focusing #explorer-center
module: src/folio/app.py
examples: (T-130) 80x24 Explorer with `explorer_places_rail=True` -> `#explorer-parent` unhidden with width > 0; Alt+Left / u / S exits narrow rail before focusing `#explorer-center`

FolioApp.action_escape_back
req: R-RAIL-001
in: FolioApp self
out: None
func: closes explorer_places_rail cleanly on Esc and returns focus to #explorer-center before other Explorer escape fallbacks
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_rail] (replace)
examples: (T-131) Places rail toggled ON + Esc -> `explorer_places_rail` resets `False` and `#explorer-center` focused

FolioApp.explorer_places_rail_items
req: R-RAIL-001, R-RAIL-002, R-CLIP-001
in: FolioApp self
out: list[tuple[str, str, str, str, str, bool]] items
func: builds ordered non-blocking Places rail rows filtering pinned/dismissed Smart Places in-memory and reading cached health with UNC trailing-slash fallback and zero FS I/O
module: src/folio/app.py
examples: (T-120) clipboard_jump_path + 2 smart_places + 2 anchors -> returns 5 ordered tuples with zero os.stat/scandir calls

FolioApp.explorer_move_parent
req: R-RAIL-002
in: FolioApp self; int delta
out: None
func: moves explorer_places_cursor in Places rail mode with clamped auto-skip across inaccessible rows (Home/End supported, -1 + warning if all blocked) and preserves parent-sibling nav outside Places rail
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_cursor] (replace)
examples: (T-121) Places rail with `[ok0, offline1, ok2]` + move down -> cursor skips `1` and lands on `2`

FolioApp.explorer_activate_places_rail_item
req: R-RAIL-002, R-CLIP-001
in: FolioApp self
out: None
func: validates highlighted Places rail item strictly (valid -> cached health -> safe_is_dir -> safe_resolve -> probe_dir_access), caches and warns on failure, and jumps Explorer closing J toggle
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_rail] (replace)
examples: (T-122) activating accessible Smart Place -> Explorer jumps to place, `explorer_places_rail` resets `False`, and `#explorer-center` focuses

FolioApp.explorer_pin_selected_place
req: R-RAIL-003
in: FolioApp self
out: None
func: validates highlighted Smart Place strictly, handles ARCHIVE_GROUP fallback and 9-slot ValueError, pins sanitized label, removes from smart_places, syncs cursor, dispatches pin health refresh, and refreshes surfaces
module: src/folio/app.py
modify: [Data: FolioApp.smart_places] (replace); [Data: FolioApp.explorer_places_cursor] (replace)
examples: (T-123) pin highlighted Smart Place -> `bookmarks.is_pinned(path)` is `True` and place removed from `smart_places`

FolioApp.dismiss_smart_place
req: R-RAIL-004, R-HUB-002
in: FolioApp self; str path
out: bool dismissed
func: persists permanent dismissal via bookmarks.dismiss_place, removes matching normalized path from smart_places, syncs explorer_places_cursor, logs notice, and refreshes surfaces
module: src/folio/app.py
modify: [Data: FolioApp.smart_places] (replace); [Data: FolioApp.explorer_places_cursor] (replace)
examples: (T-132) dismiss_smart_place(valid_path) -> persists in bookmarks, removes from smart_places, returns `True`

FolioApp.explorer_dismiss_selected_place
req: R-RAIL-004
in: FolioApp self
out: None
func: dismisses highlighted Places rail Smart Place via dismiss_smart_place and logs info notice if highlighted row is not a Smart Place
module: src/folio/app.py
examples: (T-124) dismiss highlighted Smart Place -> `bookmarks.is_dismissed(path)` is `True` and place removed from `smart_places`

FolioApp.action_restore_dismissed_places
req: R-RAIL-004
in: FolioApp self
out: None
func: clears persisted dismissed places via bookmarks.restore_dismissed_places, logs count, and dispatches background Smart Places refresh
module: src/folio/app.py
examples: (T-125) restore with 2 dismissed places -> `dismissed_places` empty and `places_generation` incremented

FolioApp.action_jump_clipboard_path
req: R-CLIP-001
in: FolioApp self
out: None
func: guards modal/Input focus, recomputes clipboard_jump_path when raw clipboard is non-None, validates readability clearing stale target on failure, and routes valid target via active pane precedence
module: src/folio/app.py
modify: [Data: FolioApp.clipboard_jump_path] (replace)
examples: (T-126) valid clipboard_jump_path + Alt+V in Explorer -> navigates Explorer to `clipboard_jump_path.target_dir`

FolioApp.open_folder_in_active_pane
req: R-HUB-001
in: FolioApp self; str path
out: None
func: validates path strictly (valid -> cached health -> safe_is_dir -> safe_resolve -> probe_dir_access) refusing offline/denied targets with warning and routes via _active_nav_pane (pane_b -> explorer -> workbench)
module: src/folio/app.py
examples: (T-133) confirming Smart Place in Ctrl+O Hub while in Explorer -> jumps Explorer via explorer_jump_to_dir without ejecting to Workbench

## Entities

[Data: FolioApp.explorer_places_rail]
in: bool
desc: whether the Explorer left rail is explicitly showing Recommended Smart Places and Drives via J toggle

[Data: FolioApp.explorer_places_cursor]
in: int
desc: active row index inside Explorer Places rail (-1 when all rows are inaccessible)

[Data: FolioApp.smart_places]
in: tuple[SmartPlace, ...]
desc: cached tuple of ranked automatic Smart Places displayed in Places rail, Path Jump, and Workspace Hub

[Data: FolioApp.clipboard_jump_path]
in: ClipboardPath?
desc: latest validated clipboard folder target shown as inline chip in Explorer Places rail and jumped to via Alt+V
