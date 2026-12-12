# folio revamp inc-4 graph

## Nodes

MillerParentPane.render
req: R-RAIL-001, R-CLIP-001
in: MillerParentPane self
out: Text rendered
func: renders Option A Explorer Places rail when explorer_is_places_rail_active with clickable sanitized CLIPBOARD chip, RECOMMENDED Smart Places with source badges, DRIVES & MOUNTS, and dimmed locked-gray inaccessible rows
module: src/folio/explorer_widgets.py
examples: (T-108) Places rail active with OneDrive `[1D]` and clipboard path -> rendered contains `[CLIPBOARD]`, `RECOMMENDED`, `[1D]`, and `DRIVES` with ANSI escapes stripped
examples: (T-109) cached offline Smart Place -> rendered in dimmed gray with `OFFLINE` tag

MillerParentPane.on_click
req: R-RAIL-002, R-CLIP-001
in: MillerParentPane self; object event
out: None
func: ignores clicks on cached inaccessible Places rail rows and activates clicked accessible Smart Place, Clipboard chip, or Drive via explorer_activate_places_rail_item
module: src/folio/explorer_widgets.py
examples: (T-110) click on cached offline Smart Place row -> explorer_dir and explorer_places_cursor unchanged
examples: (T-111) click on `[CLIPBOARD]` chip row -> navigates Explorer to clipboard target_dir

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
func: renders single-line context-aware Places rail key hints (Jump, Pin, Hide, Parent, Path) when Places rail is focused and J Places in Explorer browse mode
module: src/folio/widgets.py
examples: (T-114) Explorer Places rail focused -> rendered single line contains `Pin`, `Hide`, and `Parent` within terminal width

FuzzyWorkspaceHubModal._rebuild
req: R-HUB-001
in: FuzzyWorkspaceHubModal self
out: None
func: rebuilds Workspace Hub with #auto chip, non-blocking root existence checks, deduplicated sanitized Smart Places tagged AUTO, and index-keyed Option IDs
module: src/folio/op_modals.py
examples: (T-115) query `"#auto"` in Workspace Hub -> lists only deduplicated Smart Places with source badges and zero DuplicateID crashes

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

FolioApp.action_toggle_explorer_places_rail
req: R-RAIL-001
in: FolioApp self
out: None
func: guards modal/Input/Finder mode and toggles explorer_places_rail in Explorer focusing #explorer-parent when enabled
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_rail] (replace)
examples: (T-119) press `J` from Explorer subfolder -> `explorer_places_rail` becomes `True` and `#explorer-parent` focuses

FolioApp.explorer_places_rail_items
req: R-RAIL-001, R-RAIL-002, R-CLIP-001
in: FolioApp self
out: list[tuple[str, str, str, str, str, bool]] items
func: builds ordered non-blocking Places rail rows (optional clipboard, smart_places, explorer_anchors) reading cached health states only
module: src/folio/app.py
examples: (T-120) clipboard_jump_path + 2 smart_places + 2 anchors -> returns 5 ordered tuples with cached access states

FolioApp.explorer_move_parent
req: R-RAIL-002
in: FolioApp self; int delta
out: None
func: moves explorer_places_cursor in Places rail mode auto-skipping cached inaccessible rows and preserves parent-sibling movement outside Places rail
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_cursor] (replace)
examples: (T-121) Places rail with `[ok0, offline1, ok2]` + move down -> cursor skips `1` and lands on `2`

FolioApp.explorer_activate_places_rail_item
req: R-RAIL-002, R-CLIP-001
in: FolioApp self
out: None
func: validates highlighted Places rail item via safe_is_dir and probe_dir_access, refuses inaccessible targets with warning, and jumps Explorer closing J rail toggle
module: src/folio/app.py
modify: [Data: FolioApp.explorer_places_rail] (replace)
examples: (T-122) activating accessible Smart Place -> Explorer jumps to place, `explorer_places_rail` resets `False`, and `#explorer-center` focuses

FolioApp.explorer_pin_selected_place
req: R-RAIL-003
in: FolioApp self
out: None
func: validates highlighted Smart Place readability, pins into active_group catching slot-full ValueError, removes from smart_places, and refreshes surfaces
module: src/folio/app.py
modify: [Data: FolioApp.smart_places] (replace)
examples: (T-123) pin highlighted Smart Place -> `bookmarks.is_pinned(path)` is `True` and place removed from `smart_places`

FolioApp.explorer_dismiss_selected_place
req: R-RAIL-004
in: FolioApp self
out: None
func: persists dismissal of highlighted Smart Place via bookmarks.dismiss_place, removes from smart_places, clamps cursor, and refreshes surfaces
module: src/folio/app.py
modify: [Data: FolioApp.smart_places] (replace); [Data: FolioApp.explorer_places_cursor] (replace)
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
func: guards modal/Input focus, validates detected clipboard target readability, warns if absent or inaccessible, and routes valid target to active pane
module: src/folio/app.py
examples: (T-126) valid clipboard_jump_path + Alt+V in Explorer -> navigates Explorer to `clipboard_jump_path.target_dir`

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
