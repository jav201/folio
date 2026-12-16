# Requirements, folio revamp, increment 4

## User stories

**US-4.** As an operator navigating across Windows and Linux folders every day, I want my automatically discovered Smart Places surfaced right inside Explorer's left rail and Workspace Hub with one-key pin graduation and permanent dismissal, so that frequent locations are one keystroke away without clutter.

**US-5.** As a keyboard-first operator, I want an inline Clipboard path jump chip and `Alt+V` quick jump inside Explorer plus context-aware Places Rail key hints, so that copied paths from tickets, emails, or chats open immediately without typing.

## Requirements

### R-RAIL-001 Smart Places Explorer left rail rendering and toggle

- **Story:** US-4
- **Statement:** When Explorer is at a filesystem root or the Places rail toggle is active in browse mode, the system shall render `RECOMMENDED` Smart Places with source badges above `DRIVES` in the left rail, display cached inaccessible items in dimmed gray, and strip terminal escapes from labels.
- **Pass threshold:** 4/4 rail render invariants
- **Negative control:** a mutant that omits the `RECOMMENDED` section from the Explorer left rail when Smart Places exist

### R-RAIL-002 Smart Places left rail navigation, auto-skip, and click jump

- **Story:** US-4
- **Statement:** When the operator moves the cursor, activates a row, or clicks inside the Explorer Places rail, the system shall auto-skip cached inaccessible rows, ignore clicks on inaccessible rows, and jump Explorer directly to an accessible selected place or drive.
- **Pass threshold:** 4/4 navigation invariants
- **Negative control:** a mutant that allows clicking a cached offline place row in the Explorer Places rail to navigate

### R-RAIL-003 One-key pin graduation from Smart Places rail

- **Story:** US-4
- **Statement:** When the operator presses pin on a highlighted Smart Place row in the Explorer Places rail, the system shall validate accessibility, graduate the folder into the active bookmark group, remove it from displayed Smart Places, and refresh workspace surfaces.
- **Pass threshold:** 3/3 pin graduation outcomes
- **Negative control:** a mutant that fails to pin the highlighted Smart Place into the bookmark store when pin is pressed

### R-RAIL-004 One-key permanent dismissal and restoration of Smart Places

- **Story:** US-4
- **Statement:** When the operator presses dismiss on a highlighted Smart Place row in the Explorer Places rail or invokes dismissed-places restoration, the system shall persist the dismissal in the bookmark store, remove the place from the rail immediately, and restore dismissed entries with a discovery refresh on request.
- **Pass threshold:** 4/4 dismiss and restore outcomes
- **Negative control:** a mutant that removes a Smart Place from memory without persisting the dismissal in the bookmark store

### R-CLIP-001 Inline Clipboard path jump chip and Alt+V Explorer jump

- **Story:** US-5
- **Statement:** When a valid clipboard path is detected in Explorer, the system shall render a sanitized clickable `[CLIPBOARD]` chip at the top of the Places rail and jump Explorer to the target folder on chip click or `Alt+V` and refuse inaccessible targets cleanly.
- **Pass threshold:** 4/4 clipboard jump behaviors
- **Negative control:** a mutant that hides the `[CLIPBOARD]` chip in the Explorer Places rail when a valid clipboard path is present

### R-LEG-001 Context-aware Places rail key legend and help registration

- **Story:** US-5
- **Statement:** When the Explorer Places rail or Explorer browse mode renders key hints or help keymaps, the system shall surface Places rail shortcuts for jump, pin, hide, and toggle without exceeding single-line footer width.
- **Pass threshold:** 3/3 legend and keymap checks
- **Negative control:** a mutant that omits Places rail pin and hide key hints when the Explorer Places rail is focused

### R-HUB-001 Recommended `#auto` Smart Places in Workspace Hub

- **Story:** US-4
- **Statement:** When the operator opens Workspace Hub via `Ctrl+O` or filters by `#auto`, the system shall display deduplicated Smart Places with source badges using non-blocking root existence checks and index-keyed options, strip terminal escapes, and open the selected place on confirmation.
- **Pass threshold:** 4/4 Hub integration behaviors
- **Negative control:** a mutant that omits Smart Places when filtering Workspace Hub by `#auto`

### R-HUB-002 Smart Place dismissal and action guards in Workspace Hub

- **Story:** US-4
- **Statement:** When the operator invokes dismiss, archive, relink, or rename group on a highlighted Smart Place row in Workspace Hub, the system shall persist permanent dismissal and rebuild the list on dismiss and log a non-crashing notice on archive, relink, or rename group without mutating pins.
- **Pass threshold:** 3/3 Hub Smart Place actions
- **Negative control:** a mutant that crashes with an unhandled error when archive or relink is pressed on a Smart Place row in Workspace Hub

## Slice

| Function | File | Requirements |
|---|---|---|
| MillerParentPane.render | src/folio/explorer_widgets.py | R-RAIL-001, R-CLIP-001 |
| MillerParentPane.on_click | src/folio/explorer_widgets.py | R-RAIL-002, R-CLIP-001 |
| MillerParentPane.action_activate_row | src/folio/explorer_widgets.py | R-RAIL-002, R-CLIP-001 |
| MillerParentPane.action_pin_place | src/folio/explorer_widgets.py | R-RAIL-003 |
| MillerParentPane.action_dismiss_place | src/folio/explorer_widgets.py | R-RAIL-004 |
| KeyLegendBar.render | src/folio/widgets.py | R-LEG-001 |
| FuzzyWorkspaceHubModal._rebuild | src/folio/op_modals.py | R-HUB-001 |
| FuzzyWorkspaceHubModal._highlighted_path | src/folio/op_modals.py | R-HUB-001 |
| FuzzyWorkspaceHubModal.action_dismiss_selected | src/folio/op_modals.py | R-HUB-002 |
| FuzzyWorkspaceHubModal.action_archive_selected | src/folio/op_modals.py | R-HUB-002 |
| FuzzyWorkspaceHubModal.action_relink_selected | src/folio/op_modals.py | R-HUB-002 |
| FuzzyWorkspaceHubModal.action_rename_group | src/folio/op_modals.py | R-HUB-002 |
| FolioApp.action_toggle_explorer_places_rail | src/folio/app.py | R-RAIL-001 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-RAIL-001 |
| FolioApp.action_escape_back | src/folio/app.py | R-RAIL-001 |
| FolioApp.explorer_places_rail_items | src/folio/app.py | R-RAIL-001, R-RAIL-002, R-CLIP-001 |
| FolioApp.explorer_move_parent | src/folio/app.py | R-RAIL-002 |
| FolioApp.explorer_activate_places_rail_item | src/folio/app.py | R-RAIL-002, R-CLIP-001 |
| FolioApp.explorer_pin_selected_place | src/folio/app.py | R-RAIL-003 |
| FolioApp.dismiss_smart_place | src/folio/app.py | R-RAIL-004, R-HUB-002 |
| FolioApp.explorer_dismiss_selected_place | src/folio/app.py | R-RAIL-004 |
| FolioApp.action_restore_dismissed_places | src/folio/app.py | R-RAIL-004 |
| FolioApp.action_jump_clipboard_path | src/folio/app.py | R-CLIP-001 |
| FolioApp.open_folder_in_active_pane | src/folio/app.py | R-HUB-001 |
