# Requirements, folio revamp, increment 1

## User stories

**US-1.** As an operator browsing Windows network shares and local drives, I want filesystem probes and Explorer navigation to stay responsive without crashing on slow or disconnected shares, so that I can navigate corporate drives reliably.

**US-2.** As an operator working in shared folders with restricted permissions, I want inaccessible folders clearly grayed out and unselectable and dense Explorer columns visually delimited with subtle shading, so that I never enter dead-end errors or lose track of column boundaries.

## Requirements

### R-NET-001 Safe directory check

- **Story:** US-1
- **Statement:** If a directory check receives an empty path, a NUL character, or raises a permission or operating-system error, then the system shall return false without raising an exception.
- **Pass threshold:** 4/4 error inputs
- **Negative control:** a mutant that lets permission errors propagate from the directory check

### R-NET-002 Safe existence check

- **Story:** US-1
- **Statement:** If an existence check receives an empty path, a NUL character, or raises a permission or operating-system error, then the system shall return false without raising an exception.
- **Pass threshold:** 4/4 error inputs
- **Negative control:** a mutant that lets operating-system errors propagate from the existence check

### R-NET-003 Safe path resolution

- **Story:** US-1
- **Statement:** If path resolution fails with a permission or operating-system error, then the system shall return a normalized absolute fallback path without raising an exception.
- **Pass threshold:** 2/2 error cases
- **Negative control:** a mutant that re-raises errors during path resolution

### R-NET-004 Safe hostile path rejection on resolution

- **Story:** US-1
- **Statement:** If path resolution receives an empty path or a path containing a NUL character, then the system shall return an empty string without raising an exception.
- **Pass threshold:** 2/2 hostile inputs
- **Negative control:** a mutant that resolves empty strings to the current working directory

### R-NET-005 Safe metadata stat

- **Story:** US-1
- **Statement:** If a metadata stat query receives an empty path, a NUL character, or raises a permission or operating-system error, then the system shall return none without raising an exception.
- **Pass threshold:** 4/4 error inputs
- **Negative control:** a mutant that lets stat errors propagate to callers

### R-NET-006 Remote network path classification

- **Story:** US-1
- **Statement:** When given a filesystem path, the system shall classify UNC network paths and Windows remote drive paths as remote and classify local drive or POSIX paths as non-remote.
- **Pass threshold:** 4/4 path classes
- **Negative control:** a mutant that always returns false for network path classification

### R-NET-007 Directory accessibility probe

- **Story:** US-2
- **Statement:** When probing a directory for readability, the system shall classify a readable folder as `ok`, a permission-denied folder as `denied`, and a missing, invalid, or unreachable folder as `offline`.
- **Pass threshold:** 3/3 access states
- **Negative control:** a mutant that classifies permission-denied folders as `ok`

### R-NET-008 Cached path health lookup

- **Story:** US-1
- **Statement:** While a cached path health entry remains within its time-to-live window, the system shall return the cached health state without invoking the underlying filesystem probe again.
- **Pass threshold:** >= 1 cached hit
- **Negative control:** a mutant that bypasses the health cache and probes on every lookup

### R-NET-009 Non-crashing folder open and startup guard

- **Story:** US-1
- **Statement:** If startup resolution, folder opening, or secondary pane loading encounters a path that raises a permission or operating-system error, then the system shall abort the load without crashing and record an error message in the event log.
- **Pass threshold:** 3/3 entry points
- **Negative control:** a mutant that invokes raw path resolution without catching errors during folder load

### R-EXP-001 Remote drive anchor tagging

- **Story:** US-1
- **Statement:** When listing system root anchors on Windows, the system shall mark each remote network drive anchor as remote and mark local drives and home anchors as non-remote.
- **Pass threshold:** 3/3 anchor types
- **Negative control:** a mutant that sets the remote flag to false on all Windows drive anchors

### R-EXP-002 Extended-length Explorer directory listing

- **Story:** US-1
- **Statement:** When listing a single directory in Explorer, the system shall pass the platform extended-length path to the directory scan and return an error message in the listing on access failure without raising.
- **Pass threshold:** 2/2 paths
- **Negative control:** a mutant that omits extended-length path conversion before scanning the directory

### R-EXP-003 Child folder accessibility annotation

- **Story:** US-2
- **Statement:** When Explorer directory listing runs with child access probing enabled, the system shall annotate each returned child folder with its probed access state of `ok`, `denied`, or `offline`.
- **Pass threshold:** 3/3 access states
- **Negative control:** a mutant that leaves every child folder access state fixed at `ok`

### R-EXP-004 Extended-length Root Finder traversal

- **Story:** US-1
- **Statement:** When Root Finder traverses subdirectories under a root, the system shall scan directories through the platform extended-length path and count unreadable directories as skipped errors without aborting the search.
- **Pass threshold:** >= 1 skipped unreadable directory
- **Negative control:** a mutant that omits extended-length path conversion in Root Finder

### R-EXP-005 Grayed-out restricted folder and remote chip rendering

- **Story:** US-2
- **Statement:** When Explorer renders folders with `denied` or `offline` access states or remote drive anchors, the system shall render restricted folders in dimmed gray with a `LOCKED` or `OFFLINE` tag and render remote drive chips with a `NET` indicator.
- **Pass threshold:** 3/3 visual indicators
- **Negative control:** a mutant that omits the `LOCKED` and `OFFLINE` tags from inaccessible folder rows

### R-EXP-006 Inaccessible sibling folder rendering and click rejection

- **Story:** US-2
- **Statement:** When the Explorer parent pane renders sibling folders or receives a click on an inaccessible sibling row, the system shall display inaccessible siblings in dimmed gray and ignore clicks on them.
- **Pass threshold:** 2/2 behaviors
- **Negative control:** a mutant that navigates into an inaccessible sibling folder on click

### R-EXP-007 Inaccessible center folder click rejection

- **Story:** US-2
- **Statement:** If the operator clicks an inaccessible folder row in the Explorer center pane, then the system shall ignore the click without changing selection or drilling into the folder.
- **Pass threshold:** >= 1 blocked click
- **Negative control:** a mutant that selects or drills into a locked folder row on click

### R-EXP-008 Shaded column-space delimitation in Explorer

- **Story:** US-2
- **Statement:** The system shall render shaded column-space backgrounds on Explorer file metadata columns and column headers and apply a distinct surface background between adjacent Explorer panes to visually delimit columns.
- **Pass threshold:** >= 2 shaded regions
- **Negative control:** a mutant that removes background shading from the Explorer file metadata columns

### R-EXP-009 Auto-skip inaccessible folders on Explorer navigation

- **Story:** US-2
- **Statement:** When navigating folders in the Explorer center pane, the system shall automatically skip `denied` and `offline` folder rows and stay safe with an informative notice for directories where every folder is inaccessible.
- **Pass threshold:** 3/3 navigation cases
- **Negative control:** a mutant that allows the Explorer folder cursor to land on a `denied` folder

### R-EXP-010 Block drill, open, and mark on inaccessible folders

- **Story:** US-2
- **Statement:** If the operator invokes drill-in, open in Workbench, or mark actions targeting a `denied` or `offline` folder in Explorer, then the system shall block the action and record a non-crashing access notice in the event log.
- **Pass threshold:** 3/3 blocked actions
- **Negative control:** a mutant that drills into or marks a `denied` folder in Explorer

### R-EXP-011 Non-blocking generation-guarded Explorer background loading

- **Story:** US-1
- **Statement:** When Explorer loads right-pane listings or child-folder accessibility updates asynchronously, the system shall tag each background result with its request generation and discard any stale result whose generation does not match the latest active request.
- **Pass threshold:** >= 1 stale update discarded
- **Negative control:** a mutant that applies stale Explorer worker updates regardless of generation mismatch

## Slice

| Function | File | Requirements |
|---|---|---|
| safe_is_dir | src/folio/fs_safe.py | R-NET-001 |
| safe_exists | src/folio/fs_safe.py | R-NET-002 |
| safe_resolve | src/folio/fs_safe.py | R-NET-003, R-NET-004 |
| safe_stat | src/folio/fs_safe.py | R-NET-005 |
| is_network_path | src/folio/fs_safe.py | R-NET-006 |
| probe_dir_access | src/folio/fs_safe.py | R-NET-007 |
| PathHealthCache | src/folio/fs_safe.py | R-NET-008 |
| list_system_anchors | src/folio/explorer.py | R-EXP-001 |
| list_directory_split | src/folio/explorer.py | R-EXP-002, R-EXP-003 |
| probe_folder_access_map | src/folio/explorer.py | R-EXP-003 |
| find_under_root | src/folio/explorer.py | R-EXP-004 |
| MillerCurrentPane | src/folio/explorer_widgets.py | R-EXP-005, R-EXP-007, R-EXP-008 |
| MillerParentPane | src/folio/explorer_widgets.py | R-EXP-006 |
| ExplorerFilesFinderPane | src/folio/explorer_widgets.py | R-EXP-008 |
| FolioApp | src/folio/app.py | R-NET-009, R-EXP-009, R-EXP-010, R-EXP-011 |
