# Requirements, folio revamp, increment 3

## User stories

**US-4.** As an operator navigating across Windows and Linux folders every day, I want folio to automatically discover my frequent folders from Known OS and cloud directories, Windows Quick Access or GTK bookmarks, VS Code workspaces, shell history, active Git repositories, and clipboard paths while letting me dismiss unwanted suggestions permanently, so that I rarely type folder paths manually.

**US-5.** As a keyboard-first operator, I want a live `Ctrl+L` path jump bar with fuzzy filtering, one-key clipboard jump, and Tab filesystem completion plus `Alt+Left` and `Alt+Right` back and forward history per pane, so that jumping directly to any path or retracing steps takes seconds without crashes on restricted folders.

## Requirements

### R-PL-001 Known OS, cloud, and active Git repository discovery

- **Story:** US-4
- **Statement:** When automatic places discovery scans known operating-system, cloud-sync, and shallow development root directories, the system shall return accessible existing folders with source badges and bounded scan limits without traversing deeper than two levels or raising on unreadable directories.
- **Pass threshold:** 3/3 discovery sources
- **Negative control:** a mutant that omits active Git repository scanning from automatic places discovery

### R-PL-002 Windows Quick Access ShellLink and Linux GTK bookmark parsing

- **Story:** US-4
- **Statement:** When automatic places discovery parses Windows Quick Access `.lnk` ShellLink binaries or Linux GTK bookmark files, the system shall extract valid folder targets using pure standard-library parsing and ignore corrupt, truncated, or non-directory entries without raising.
- **Pass threshold:** 4/4 parser cases
- **Negative control:** a mutant that lets truncated binary ShellLink files raise an unhandled error during parsing

### R-PL-003 VS Code workspace and shell history discovery

- **Story:** US-4
- **Statement:** When automatic places discovery reads VS Code recent workspace storage or PowerShell, Bash, and Zsh command history files, the system shall decode folder URIs and `cd` targets in read-only mode and ignore malformed entries without modifying source files or executing shell commands.
- **Pass threshold:** 4/4 history parsers
- **Negative control:** a mutant that fails to decode percent-encoded VS Code folder URIs into local directory paths

### R-PL-004 Ranked deduplication, dismissal filtering, and remote safety

- **Story:** US-4
- **Statement:** When automatic places discovery combines candidates across sources, the system shall deduplicate by normalized path, boost multi-source matches, exclude pinned and dismissed paths, strip control escapes from labels, and skip synchronous probing of uncached remote shares.
- **Pass threshold:** 5/5 ranking and safety invariants
- **Negative control:** a mutant that fails to exclude dismissed paths from discovered Smart Places

### R-PL-005 Clipboard path detection and Tab directory prefix completion

- **Story:** US-5
- **Statement:** When detecting a path from clipboard text or completing a typed directory prefix, the system shall strip quotes, resolve files to their parent folder, reject invalid or inaccessible local targets, and return bounded sorted directory completions without crashing.
- **Pass threshold:** 4/4 clipboard and completion cases
- **Negative control:** a mutant that returns raw invalid or NUL-containing clipboard text as a valid jump target

### R-BK-003 Dismissed Smart Places persistence in bookmark store

- **Story:** US-4
- **Statement:** When a recommended Smart Place is dismissed or dismissed places are restored, the system shall persist normalized dismissed keys in backward-compatible schema v2 storage, guard empty or NUL inputs cleanly, and allow restoring all dismissed entries.
- **Pass threshold:** 4/4 persistence operations
- **Negative control:** a mutant that drops dismissed places during bookmark store reload

### R-JMP-001 Live Path Jump modal fuzzy filter, clipboard chip, and Tab completion

- **Story:** US-5
- **Statement:** When the Path Jump modal opens and receives typed input, clipboard activation, or Tab completion, the system shall filter Smart Places, pins, and recents live, surface a detected clipboard path jump action, complete directory prefixes on Tab, and strip terminal escapes from rendered rows.
- **Pass threshold:** 4/4 Path Jump interactions
- **Negative control:** a mutant that ignores Tab directory completion inside the Path Jump modal

### R-JMP-002 Live Path Jump target validation and restricted-folder refusal

- **Story:** US-5
- **Statement:** If the user submits an empty, NUL-containing, missing, or inaccessible folder target in the Path Jump modal, then the system shall keep the modal open with an inline validation error and never crash or return the invalid path.
- **Pass threshold:** 4/4 invalid submissions
- **Negative control:** a mutant that dismisses the Path Jump modal with an unreadable `chmod 000` folder target

### R-JMP-003 Active-pane Path Jump routing via Ctrl+L

- **Story:** US-5
- **Statement:** When the user triggers Path Jump via `Ctrl+L` and confirms a valid path, the system shall route navigation to Explorer, Dual Pane B, or Workbench according to the active pane and record the visited folder in navigation history.
- **Pass threshold:** 3/3 active-pane routes
- **Negative control:** a mutant that routes Dual Pane B Path Jump results into Workbench instead of Pane B

### R-NAV-001 Per-pane Back and Forward navigation history

- **Story:** US-5
- **Statement:** When the user triggers Back via `Alt+Left` or Forward via `Alt+Right`, the system shall step through independent bounded per-pane navigation stacks for Workbench, Dual Pane B, and Explorer without duplicating history entries on replay and refuse offline historical folders with a warning.
- **Pass threshold:** 4/4 history invariants
- **Negative control:** a mutant that pushes a duplicate entry onto the back stack during Back navigation replay

### R-PL-006 Background Smart Places refresh and unmount cancellation

- **Story:** US-4
- **Statement:** When Smart Places discovery refreshes asynchronously, the system shall run in a generation-guarded background worker without mutating the shared health cache off-thread, discard stale discovery messages, and cancel the active worker on application exit.
- **Pass threshold:** 3/3 async discovery invariants
- **Negative control:** a mutant that applies stale Smart Places discovery messages regardless of generation mismatch

## Slice

| Function | File | Requirements |
|---|---|---|
| discover_known_and_repo_places | src/folio/places.py | R-PL-001 |
| parse_lnk_target | src/folio/places.py | R-PL-002 |
| discover_quick_access_places | src/folio/places.py | R-PL-002 |
| discover_vscode_places | src/folio/places.py | R-PL-003 |
| discover_shell_history_places | src/folio/places.py | R-PL-003 |
| discover_places | src/folio/places.py | R-PL-004 |
| read_clipboard_text | src/folio/places.py | R-PL-005 |
| detect_clipboard_path | src/folio/places.py | R-PL-005 |
| complete_path_prefix | src/folio/places.py | R-PL-005 |
| BookmarkStore.dismiss_place | src/folio/bookmarks.py | R-BK-003 |
| BookmarkStore.is_dismissed | src/folio/bookmarks.py | R-BK-003 |
| BookmarkStore.restore_dismissed_places | src/folio/bookmarks.py | R-BK-003 |
| PathJumpModal | src/folio/op_modals.py | R-JMP-001, R-JMP-002 |
| FolioApp.action_path_jump | src/folio/app.py | R-JMP-003 |
| FolioApp.action_nav_back | src/folio/app.py | R-NAV-001 |
| FolioApp.action_nav_forward | src/folio/app.py | R-NAV-001 |
| FolioApp._dispatch_places_refresh | src/folio/app.py | R-PL-006 |
| FolioApp.on_places_discovered_message | src/folio/app.py | R-PL-006 |
