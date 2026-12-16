# Requirements, folio revamp, increment 2

## User stories

**US-2.** As an operator working in shared folders with restricted permissions, I want inaccessible folders clearly grayed out and unselectable and dense Workbench and Dual Pane B columns visually delimited with subtle shading, so that I never enter dead-end errors or lose track of column boundaries.

**US-3.** As an operator with pinned bookmarks and file operations spanning local and corporate network drives, I want QuickDock to show drives at the bottom and check pin health asynchronously without freezing, and I want bookmark relinking and file operations to handle SMB and permission errors cleanly without crashing.

## Requirements

### R-BK-001 Safe bookmark relinking

- **Story:** US-3
- **Statement:** If bookmark relinking receives an empty, NUL-containing, missing, or permission-failing target path, then the system shall reject the target with a validation error without raising an unhandled operating-system or runtime exception.
- **Pass threshold:** 4/4 invalid targets
- **Negative control:** a mutant that calls raw path resolution during bookmark relinking without catching errors

### R-BK-002 Safe bookmark root listing and pin lookup

- **Story:** US-3
- **Statement:** When listing unified roots by frecency or checking pin membership, the system shall guard empty or NUL paths and tolerate permission or operating-system errors on offline roots without raising.
- **Pass threshold:** 3/3 hostile root cases
- **Negative control:** a mutant that skips empty-path guarding before normalizing pin lookup keys

### R-FO-001 Safe file operation planning on network and restricted paths

- **Story:** US-3
- **Statement:** If copy, move, zip, or extract planning encounters an empty, NUL-containing, symlink-loop, permission, runtime, or operating-system error during path probing or resolution, then the system shall return an uncommittable structured plan with an error reason instead of raising an unhandled exception.
- **Pass threshold:** 4/4 planning operations
- **Negative control:** a mutant that lets raw path resolution errors escape transfer planning unhandled

### R-FO-002 Safe single-item mutations and trash on restricted paths

- **Story:** US-3
- **Statement:** If rename, create folder, create file, or trash receives an empty, NUL-containing, or permission-failing path, then the system shall reject rename and creation with a structured file-operation error and record trash failures cleanly without raising or touching the working directory.
- **Pass threshold:** 4/4 mutation operations
- **Negative control:** a mutant that lets permission errors escape folder creation unhandled or trashes the working directory on an empty path

### R-QD-001 Non-blocking QuickDock pin availability rendering

- **Story:** US-3
- **Statement:** When QuickDock renders pinned folders, the system shall read cached pin availability from the health cache without invoking synchronous filesystem directory checks during rendering and mark cached offline or denied pins with an offline indicator.
- **Pass threshold:** 2/2 render invariants
- **Negative control:** a mutant that calls synchronous filesystem directory checks inside QuickDock rendering

### R-QD-002 Compact QuickDock Drives strip

- **Story:** US-3
- **Statement:** When QuickDock renders on screen, the system shall display a compact Drives strip at the bottom listing system root anchors with remote `NET` indicators and cached offline indicators and navigate to an accessible drive on click.
- **Pass threshold:** 3/3 drive strip behaviors
- **Negative control:** a mutant that omits the bottom Drives strip from QuickDock rendering

### R-QD-003 Background pin and anchor health refresh

- **Story:** US-3
- **Statement:** When QuickDock refreshes pin and drive availability, the system shall probe paths asynchronously in a generation-guarded background worker, discard stale updates, and cancel the worker on application exit.
- **Pass threshold:** 3/3 async invariants
- **Negative control:** a mutant that applies stale pin-health updates regardless of generation mismatch

### R-WB-001 Shaded column-space delimitation in Workbench tree

- **Story:** US-2
- **Statement:** The system shall render a full-width elevated column header band and shaded metadata columns on non-selected Workbench tree rows across dark and light palettes to visually delimit columns.
- **Pass threshold:** >= 2 shaded regions
- **Negative control:** a mutant that removes background shading from Workbench metadata columns

### R-WB-002 Grayed-out restricted folders and guards in Workbench tree

- **Story:** US-2
- **Statement:** When the Workbench tree renders or acts on folders with `denied` or `offline` states, the system shall display them in palette-safe dimmed gray with `LOCKED` or `OFFLINE` tags, strip terminal escape sequences and newlines, and block expanding or marking them with a non-crashing notice.
- **Pass threshold:** 4/4 tree safeguards
- **Negative control:** a mutant that omits `LOCKED` and `OFFLINE` tags or allows marking `denied` folders in Workbench

### R-PB-001 Shaded column-space delimitation in Dual Pane B

- **Story:** US-2
- **Statement:** The system shall render a full-width elevated column header band and shaded metadata columns on non-selected Dual Pane B rows across dark and light palettes to visually delimit columns.
- **Pass threshold:** >= 2 shaded regions
- **Negative control:** a mutant that removes background shading from Dual Pane B metadata columns

### R-PB-002 Grayed-out restricted folders and click rejection in Dual Pane B

- **Story:** US-2
- **Statement:** When Dual Pane B renders folders with `denied` or `offline` access states or receives a click on an inaccessible row, the system shall display them in dimmed gray with `LOCKED` or `OFFLINE` tags, strip terminal escape sequences and newlines, and ignore clicks on them.
- **Pass threshold:** 3/3 Pane B visual and click safeguards
- **Negative control:** a mutant that allows clicks on a `denied` folder row in Dual Pane B to select or drill into it

### R-PB-003 Dual Pane B background access probing and action blocking

- **Story:** US-2
- **Statement:** When Dual Pane B loads a directory or receives drill, mark, or select-all actions, the system shall probe child folder access in a generation-guarded background worker, discard stale probe results, and exclude or block `denied` and `offline` folders without crashing.
- **Pass threshold:** 4/4 Pane B guards
- **Negative control:** a mutant that includes `denied` folders during Dual Pane B select-all

## Slice

| Function | File | Requirements |
|---|---|---|
| BookmarkStore.relink_path | src/folio/bookmarks.py | R-BK-001 |
| BookmarkStore.all_roots_by_frecency | src/folio/bookmarks.py | R-BK-002 |
| BookmarkStore.is_pinned | src/folio/bookmarks.py | R-BK-002 |
| BookmarkStore.group_for_path | src/folio/bookmarks.py | R-BK-002 |
| plan_transfer | src/folio/fileops.py | R-FO-001 |
| plan_zip | src/folio/fileops.py | R-FO-001 |
| plan_extract | src/folio/fileops.py | R-FO-001 |
| safe_rename | src/folio/fileops.py | R-FO-002 |
| safe_create_folder | src/folio/fileops.py | R-FO-002 |
| safe_create_file | src/folio/fileops.py | R-FO-002 |
| send_to_trash | src/folio/fileops.py | R-FO-002 |
| QuickDock | src/folio/widgets.py | R-QD-001, R-QD-002 |
| QuickDock.action_activate_item | src/folio/widgets.py | R-QD-001 |
| FolioTree | src/folio/widgets.py | R-WB-001, R-WB-002 |
| SecondaryFolderPane | src/folio/widgets.py | R-PB-001, R-PB-002 |
| FolioApp | src/folio/app.py | R-QD-002, R-QD-003, R-PB-003 |
