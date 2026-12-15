# Folio v2 Revamp — Canonical Requirements

Consolidated canonical requirements specification for `folio` (`v2` revamp `inc-1` through `inc-6` plus `v2.1` `inc-1`, 11 user stories, 87 active requirements).

## User Stories

**US-1.** As an operator browsing Windows network shares and local drives, I want filesystem probes and Explorer navigation to stay responsive without crashing on slow or disconnected shares, so that I can navigate corporate drives reliably.
**US-2.** As an operator working in shared folders with restricted permissions, I want inaccessible folders clearly grayed out and unselectable and dense Explorer columns visually delimited with subtle shading, so that I never enter dead-end errors or lose track of column boundaries.
**US-3.** As an operator with pinned bookmarks and file operations spanning local and corporate network drives, I want QuickDock to show drives at the bottom and check pin health asynchronously without freezing, and I want bookmark relinking and file operations to handle SMB and permission errors cleanly without crashing.
**US-4.** As an operator navigating across Windows and Linux folders every day, I want folio to automatically discover my frequent folders from Known OS and cloud directories, Windows Quick Access or GTK bookmarks, VS Code workspaces, shell history, active Git repositories, and clipboard paths while letting me dismiss unwanted suggestions permanently, so that I rarely type folder paths manually.
**US-5.** As a keyboard-first operator, I want a live `Ctrl+L` path jump bar with fuzzy filtering, one-key clipboard jump, and Tab filesystem completion plus `Alt+Left` and `Alt+Right` back and forward history per pane, so that jumping directly to any path or retracing steps takes seconds without crashes on restricted folders.
**US-6.** As an engineer searching across code, logs, calibration files, and documents, I want to filter by file extension and use regular expressions with live syntax feedback for both filenames and inside-file content, so that I pinpoint exact matches without memorizing regex syntax or crashing on typos.
**US-7.** As a user working in Explorer or Workbench, I want to search inside file contents from both views with streaming shaded match results, fast `ripgrep` acceleration on hosts with it installed, honest PDF text extraction, and match-centered Dossier previews, so that I jump straight to the matching line.
**US-8.** As an engineer who knows Bash better than PowerShell on Windows and Linux, I want a built-in slide-up Bash terminal drawer right inside `folio` that detects Git Bash, WSL, or Linux Bash automatically, stays synced with my current folder, streams ANSI output, supports command history and `{path}`/`{dir}`/`{marked}` placeholders, and hands off to fullscreen Bash when needed, so that I run familiar Unix commands without leaving the file workbench.
**US-9.** As a keyboard-first operator, I want `folio`'s colon command bar and custom tool specifications to run via Bash by default on hosts with Bash installed while allowing one-key switching to PowerShell and graceful PowerShell fallback on hosts without Bash, so that everyday commands work smoothly across Windows and Linux.
**US-10.** As a user creating a new directory from the current folder in Explorer, Workbench, or Dual Split Pane B, I want the new folder created in the active folder and immediately visible and selected without restarting the app, with an always-accessible clickable chip and keyboard shortcut, so that folder creation feels instant and reliable.
**US-11.** As a user whose folders change externally or from the built-in Bash drawer, I want both an always-accessible manual refresh control that works even during an active scan and non-blocking local filesystem auto-detection that quietly syncs visible views without hanging network drives, so that I never have to restart the app to see new folders or files.

## INC-1 — Network & Access Safety (21 requirements)

### R-NET-001 Safe directory check

- **Story:** US-1
- **Statement:** If a directory check receives an empty or whitespace-only path, a NUL character, or raises a permission, runtime, value, or operating-system error, then the system shall return false without raising an exception.
- **Pass threshold:** 5/5 error inputs
- **Negative control:** a mutant that lets permission errors propagate from the directory check

### R-NET-002 Safe existence check

- **Story:** US-1
- **Statement:** If an existence check receives an empty or whitespace-only path, a NUL character, or raises a permission, runtime, value, or operating-system error, then the system shall return false without raising an exception.
- **Pass threshold:** 5/5 error inputs
- **Negative control:** a mutant that lets operating-system errors propagate from the existence check

### R-NET-003 Safe path resolution

- **Story:** US-1
- **Statement:** If path resolution fails with a permission, runtime, value, or operating-system error, then the system shall return a normalized absolute fallback path or empty string without raising an exception.
- **Pass threshold:** 3/3 error cases
- **Negative control:** a mutant that re-raises symlink-loop runtime errors during path resolution

### R-NET-004 Safe hostile path rejection on resolution

- **Story:** US-1
- **Statement:** If path resolution receives an empty or whitespace-only path or a path containing a NUL character, then the system shall return an empty string without raising an exception.
- **Pass threshold:** 3/3 hostile inputs
- **Negative control:** a mutant that resolves empty strings to the current working directory

### R-NET-005 Safe metadata stat

- **Story:** US-1
- **Statement:** If a metadata stat query receives an empty or whitespace-only path, a NUL character, or raises a permission, runtime, value, or operating-system error, then the system shall return none without raising an exception.
- **Pass threshold:** 5/5 error inputs
- **Negative control:** a mutant that lets stat errors propagate to callers

### R-NET-006 Remote network path classification

- **Story:** US-1
- **Statement:** When given a filesystem path, the system shall classify UNC network paths and Windows remote drive paths as remote and classify local drive, local extended-device, and POSIX paths as non-remote.
- **Pass threshold:** 6/6 path classes
- **Negative control:** a mutant that classifies local extended-device or triple-slash POSIX paths as remote

### R-NET-007 Directory accessibility probe

- **Story:** US-2
- **Statement:** When probing a directory for readability, the system shall close the scan handle promptly and classify a readable folder as `ok`, a permission-denied folder as `denied`, and a missing, invalid, or unreachable folder as `offline`.
- **Pass threshold:** 4/4 access outcomes
- **Negative control:** a mutant that classifies permission-denied folders as `ok`

### R-NET-008 Cached path health lookup

- **Story:** US-1
- **Statement:** While a cached path health entry remains within its time-to-live window, the system shall return the cached health state without invoking the underlying probe, ignore empty or NUL paths without poisoning other keys, and bound total cached entries.
- **Pass threshold:** 3/3 cache invariants
- **Negative control:** a mutant that stores empty paths under the current working directory cache key

### R-NET-009 Non-crashing folder open and startup guard

- **Story:** US-1
- **Statement:** If startup resolution, folder opening, Explorer seeding, or secondary pane loading encounters a path that raises a permission, runtime, value, or operating-system error, then the system shall abort the load without crashing and record an error message in the event log.
- **Pass threshold:** 4/4 entry points
- **Negative control:** a mutant that invokes raw path resolution without catching errors during folder load

### R-NET-010 Normalized extended-length path conversion

- **Story:** US-1
- **Statement:** When converting a path to Windows extended-length form, the system shall normalize slashes and parent segments before adding the extended or UNC prefix and return an empty string for empty or NUL paths.
- **Pass threshold:** 4/4 path forms
- **Negative control:** a mutant that skips UNC prefix handling for forward-slash UNC paths

### R-EXP-001 Remote drive anchor tagging

- **Story:** US-1
- **Statement:** When listing system root anchors on Windows, the system shall mark each remote network drive anchor as remote, mark local drives and home anchors as non-remote, and tolerate home-directory lookup errors without raising.
- **Pass threshold:** 3/3 anchor types
- **Negative control:** a mutant that sets the remote flag to false on all Windows drive anchors

### R-EXP-002 Extended-length Explorer directory listing

- **Story:** US-1
- **Statement:** When listing a single directory in Explorer, the system shall scan via the extended-length path, keep returned item paths free of extended-length prefixes, avoid classifying junctions as traversable folders, and return an error listing on invalid or inaccessible paths without raising.
- **Pass threshold:** 4/4 listing invariants
- **Negative control:** a mutant that leaks extended-length prefixes onto returned folder paths

### R-EXP-003 Child folder accessibility annotation

- **Story:** US-2
- **Statement:** When Explorer directory listing runs with a health cache or child access probing enabled, the system shall annotate each returned child folder with its cached or probed access state of `ok`, `denied`, or `offline`.
- **Pass threshold:** 3/3 access states
- **Negative control:** a mutant that leaves every child folder access state fixed at `ok`

### R-EXP-004 Extended-length Root Finder traversal

- **Story:** US-1
- **Statement:** When Root Finder traverses subdirectories under a root, the system shall scan via the extended-length path, emit clean non-prefixed hit paths, and count invalid or unreadable directories as skipped errors without aborting.
- **Pass threshold:** 3/3 traversal cases
- **Negative control:** a mutant that omits extended-length path conversion in Root Finder

### R-EXP-005 Grayed-out restricted folder and remote chip rendering

- **Story:** US-2
- **Statement:** When Explorer renders folders with `denied` or `offline` access states or remote drive anchors, the system shall render restricted folders in dimmed contrast-safe gray with a `LOCKED` or `OFFLINE` tag, strip terminal escape sequences and control characters including embedded newlines, and render remote drive chips with a `NET` indicator.
- **Pass threshold:** 5/5 visual indicators
- **Negative control:** a mutant that omits the `LOCKED` and `OFFLINE` tags from inaccessible folder rows

### R-EXP-006 Inaccessible sibling folder rendering and navigation rejection

- **Story:** US-2
- **Statement:** When the Explorer parent pane renders sibling folders or receives a click or keyboard move targeting an inaccessible sibling row, the system shall display inaccessible siblings in dimmed gray and prevent navigating into them.
- **Pass threshold:** 3/3 behaviors
- **Negative control:** a mutant that navigates into an inaccessible sibling folder on click

### R-EXP-007 Inaccessible center folder click rejection

- **Story:** US-2
- **Statement:** If the operator clicks an inaccessible folder row in the Explorer center pane, then the system shall ignore the click without changing selection or drilling into the folder.
- **Pass threshold:** >= 1 blocked click
- **Negative control:** a mutant that selects or drills into a locked folder row on click

### R-EXP-008 Shaded column-space delimitation in Explorer

- **Story:** US-2
- **Statement:** The system shall render full-width shaded header bands and shaded metadata columns on Explorer file tables and alternate distinct surface backgrounds across all four adjacent Explorer panes to visually delimit columns.
- **Pass threshold:** >= 3 shaded regions
- **Negative control:** a mutant that removes background shading from the Explorer file metadata columns

### R-EXP-009 Auto-skip inaccessible folders on Explorer navigation

- **Story:** US-2
- **Statement:** When navigating or loading folders in the Explorer center pane, the system shall automatically skip `denied` and `offline` folder rows and render a safe zero-selection notice for directories where every folder is inaccessible.
- **Pass threshold:** 4/4 navigation cases
- **Negative control:** a mutant that clamps negative all-locked cursor indices back to index zero

### R-EXP-010 Block drill, open, and mark on inaccessible folders

- **Story:** US-2
- **Statement:** If the operator invokes drill-in, open in Workbench, single mark, range mark, visual span, or select-all targeting `denied` or `offline` folders in Explorer, then the system shall exclude or block inaccessible folders and record a non-crashing access notice for direct blocked actions.
- **Pass threshold:** 5/5 blocked actions
- **Negative control:** a mutant that includes `denied` folders during Explorer select-all or drill-in

### R-EXP-011 Non-blocking generation-guarded Explorer background loading

- **Story:** US-1
- **Statement:** When Explorer loads right-pane listings or child-folder accessibility updates asynchronously, the system shall separate right-listing and access-probe generations, discard stale or wrong-mode results, re-sync the right pane on probe-driven cursor shifts, and cancel active workers on mode exit.
- **Pass threshold:** 4/4 async invariants
- **Negative control:** a mutant that applies stale Explorer worker updates regardless of generation mismatch
## INC-2 — QuickDock Drives & Visual Delimitation (12 requirements)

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
## INC-3 — Smart Places Discovery & Path Jump (11 requirements)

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
## INC-4 — Explorer Places Rail & Workspace Hub Smart Places (8 requirements)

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
## INC-5 — Unified Search 2.0 (10 requirements)

### R-SRCH-001 Search query parsing, extension filters, and non-crashing regex validation

- **Story:** US-6
- **Statement:** When a search query string is parsed with mode, regex flag, or extension override inputs, the system shall extract normalized lowercase dotted extension filters and core pattern text and validate regular expressions into a compiled pattern or concise error hint without raising exceptions.
- **Pass threshold:** 5/5 query parsing and regex validation invariants
- **Negative control:** a mutant that strips extension filters or raises an unhandled regex error on malformed syntax

### R-SRCH-002 Extension and regex matching for Workbench and Explorer filename search

- **Story:** US-6
- **Statement:** When Workbench name filtering or Explorer recursive filename search runs with extension filters or regular expressions, the system shall return only entries matching both the active extension filter set and the literal or regular expression pattern without crashing on invalid syntax.
- **Pass threshold:** 4/4 filename filter and finder invariants
- **Negative control:** a mutant that ignores extension filters during filename matching and returns mismatched file extensions

### R-SRCH-003 Streaming content search across text, binary, OOXML, and PDF files

- **Story:** US-7
- **Statement:** When inside-file content search scans candidate files, the system shall stream matched lines with line numbers, column spans, and sanitized snippets across text, binary, OOXML, and text-bearing PDF files and honor extension filters, regular expressions, cancellation, and scanned-PDF unsupported accounting.
- **Pass threshold:** 5/5 content search engine invariants
- **Negative control:** a mutant that skips regex matching or fails to honor cancellation and scanned-PDF accounting

### R-SRCH-004 Ripgrep fast-path directory content search with flag-injection separation and Python fallback

- **Story:** US-7
- **Statement:** When directory content search executes under a root folder, the system shall invoke `ripgrep` via argument list with `--` flag separation on hosts with `ripgrep` available for text search and fall back to the pure-Python streaming scanner for absent `ripgrep`, unsupported regex syntax, or explicit non-text extension filters (`ext:pdf`, `ext:docx`, `ext:bin`) and enforce budgets and restricted-folder skipping.
- **Pass threshold:** 4/4 directory search and security invariants
- **Negative control:** a mutant that omits `--` before hyphen-prefixed patterns or skips pure-Python fallback

### R-SRCH-005 Match-centered Dossier preview builder and next or previous match stepping

- **Story:** US-7
- **Statement:** When a content match hit is inspected or stepped with next or previous match actions, the system shall construct a sanitized context preview centered on the active match line and advance cleanly across match excerpts without index errors.
- **Pass threshold:** 4/4 centered preview and stepping invariants
- **Negative control:** a mutant that returns a static head-only preview instead of centering lines around the matched line number

### R-SRCH-006 Unified top Search 2.0 bar across Workbench and Explorer

- **Story:** US-6
- **Statement:** While the application is running in Workbench or Explorer, the system shall display a unified top search bar with active `CONTENT` or `NAME` mode indicator, `Alt+R` regex toggle, `Alt+E` extension filter entry, live match summary badge, and modal input guards.
- **Pass threshold:** 4/4 unified search bar behaviors
- **Negative control:** a mutant that disables `Ctrl+F` content mode inside Explorer or drops `Alt+R` regex toggle state

### R-SRCH-007 Conditional single-row Regex Quick-Cheat strip with live syntax status

- **Story:** US-6
- **Statement:** While regular expression search mode is active, the system shall reveal a single-row regex cheat strip displaying common token hints and live `VALID` or red syntax error status and hide the strip at zero vertical chrome cost with regular expression mode off.
- **Pass threshold:** 3/3 regex cheat strip behaviors
- **Negative control:** a mutant that leaves the regex cheat strip hidden during active regex mode or omits the error status for invalid syntax

### R-SRCH-008 Asynchronous generation-guarded Explorer content search

- **Story:** US-7
- **Statement:** When inside-file content search is submitted in Explorer, the system shall execute bounded asynchronous directory content scanning under the Explorer search root, honor `Alt+D` fast or deep caps, and discard results from superseded or cancelled generations.
- **Pass threshold:** 4/4 async Explorer content search behaviors
- **Negative control:** a mutant that accepts stale-generation content search messages into the active Explorer match list

### R-SRCH-009 Shaded streaming Match Drawer in Explorer results pane

- **Story:** US-7
- **Statement:** While Explorer content search results are displayed, the system shall render a streaming match drawer with full-width elevated headers, highlighted match snippets, and panel-shaded metadata columns with zero raw terminal escapes or Rich markup injection.
- **Pass threshold:** 4/4 match drawer rendering and safety invariants
- **Negative control:** a mutant that omits panel-shaded metadata delimitation or leaks raw ANSI escape sequences in match drawer rows

### R-SRCH-010 Search 2.0 command palette registration and contextual match navigation

- **Story:** US-7
- **Statement:** While Search 2.0 actions or active content matches are present, the system shall register regex toggle, extension filter, and next or previous match actions in the command palette and bindings and preserve `n` new-file and `N` new-folder behavior outside active content matches.
- **Pass threshold:** 3/3 command registration and contextual key invariants
- **Negative control:** a mutant that breaks `n` new-file creation outside active content search or omits Search 2.0 commands from the palette
## INC-6 — Built-in Bash Terminal Drawer (9 requirements)

### R-BASH-001 Cross-platform Bash backend detection and WSL path translation

- **Story:** US-8
- **Statement:** When Bash backend detection runs on Windows or POSIX hosts, the system shall prefer Git Bash over WSL on Windows, exclude System32, SysWOW64, Sysnative, and WindowsApps stubs from Git Bash detection, locate POSIX Bash on Linux or macOS, translate Windows drive paths to WSL mount paths rejecting UNC, device, or relative paths, and map single-letter `/mnt` mounts back to Windows drive roots.
- **Pass threshold:** 5/5 backend detection and WSL path translation invariants
- **Negative control:** a mutant that selects the System32 WSL stub ahead of Git Bash on Windows or fails to translate drive letters to `/mnt` paths

### R-BASH-002 Single-pass POSIX placeholder expansion and SGR-preserving ANSI sanitization

- **Story:** US-8
- **Statement:** When Bash command placeholders are expanded or terminal output chunks are sanitized, the system shall perform single-pass placeholder substitution with POSIX single-quoting rejecting NUL characters and malformed indices, strip 7-bit and 8-bit OSC, DCS, SOS, PM, APC, charset, incomplete ESC, non-SGR CSI, and control escapes, and preserve only bounded 7-bit SGR color sequences.
- **Pass threshold:** 4/4 quoting and ANSI sanitization invariants
- **Negative control:** a mutant that substitutes placeholders without POSIX quoting or leaks OSC 52 or 8-bit CSI escape sequences

### R-BASH-003 Streaming Bash runner with EXIT-trap cwd tracking, process-group cancellation, and interactive handoff

- **Story:** US-8
- **Statement:** When a Bash command executes through the built-in runner, the system shall launch the detected backend via argument list without a shell wrapper, stream bounded binary output chunks batched for UI responsiveness, track working directory changes via an EXIT-trap framed sentinel marker, cap scrollback lines, handle spawn failures cleanly, and terminate the child process tree on cancel or shutdown.
- **Pass threshold:** 5/5 streaming runner, cwd tracking, and process cleanup invariants
- **Negative control:** a mutant that drops EXIT-trap sentinel working directory updates or leaves a child process alive after cancellation

### R-BASH-004 Bash-first tools integration and PowerShell fallback

- **Story:** US-9
- **Statement:** When an ad-hoc command or bash-kind tool specification builds an execution argument list, the system shall execute via the detected Bash backend by default on hosts with Bash available expanding command placeholders, trailing args, and interactive exit pause cleanly, and fall back to PowerShell on hosts without Bash or with PowerShell selected.
- **Pass threshold:** 4/4 Bash-first tool and PowerShell fallback invariants
- **Negative control:** a mutant that ignores preferred PowerShell mode or fails to fall back to PowerShell when no Bash backend is detected

### R-BASH-005 Option A full-width slide-up BashDrawer widget with MRU history and header

- **Story:** US-8
- **Statement:** While the built-in Bash drawer is open, the system shall render a full-width bottom drawer displaying the active backend badge, sanitized synced working directory, running or idle status, a wrap-enabled markup-disabled SGR-sanitized output log, and a prompt input supporting newest-first Up and Down command history navigation with draft restoration.
- **Pass threshold:** 4/4 Bash drawer rendering and history invariants
- **Negative control:** a mutant that breaks Up and Down command history navigation or fails to display the active backend badge in the Bash drawer header

### R-BASH-006 Drawer toggle lifecycle, Cockpit and EventLog tucking, and KeyLegendBar hints

- **Story:** US-8
- **Statement:** When the operator toggles the built-in Bash drawer via backtick outside inputs or Ctrl+T anywhere or closes it with Escape, the system shall keep the drawer hidden by default at zero height, tuck Cockpit console and expanded EventLog cleanly during drawer open state, guard log toggle during open state, restore Cockpit console and valid previous pane focus on close, and render single-line Bash drawer key hints taking precedence over visual and marked overrides within viewport width.
- **Pass threshold:** 5/5 drawer toggle, Cockpit tuck, and key legend invariants
- **Negative control:** a mutant that leaves the Bash drawer visible on initial startup or fails to tuck Cockpit console during drawer open state

### R-BASH-007 Live Bash drawer submission, streaming, Ctrl+C cancellation, Alt+Y copy, and unmount cleanup

- **Story:** US-8
- **Statement:** When the operator submits a command in the Bash drawer input, requests cancellation with Ctrl+C, copies output with Alt+Y outside modal screens, or unmounts the application, the system shall route input submission to asynchronous streaming with generation guards, sync active Pane B or Explorer only on real working directory changes to healthy folders, stop the active process group or clear idle input without quitting the application, copy plain output text safely, and terminate running child processes on unmount.
- **Pass threshold:** 5/5 live drawer execution, cancel, copy, and unmount invariants
- **Negative control:** a mutant that skips stopping the active Bash runner on Ctrl+C or skips process termination on unmount

### R-BASH-008 Fullscreen interactive Bash handoff via suspend

- **Story:** US-8
- **Statement:** When the operator invokes fullscreen interactive Bash handoff outside modal screens, the system shall verify a healthy working directory, launch the detected Bash backend interactively inside a suspended terminal context, refresh workspace state on exit, and log an honest warning without crashing on missing Bash or unsupported suspend environments.
- **Pass threshold:** 3/3 fullscreen interactive handoff invariants
- **Negative control:** a mutant that fails to suspend the application before launching fullscreen interactive Bash or crashes on missing Bash

### R-BASH-009 Alt+B shell preference persistence, Bash-first colon command routing, and palette registration

- **Story:** US-9
- **Statement:** When the application starts, the operator toggles command shell preference with Alt+B, or an ad-hoc command runs via the colon command bar, the system shall restore and persist the chosen shell preference in bookmarks, route colon commands through Bash by default with PowerShell fallback recording command history for both shells, and register Bash drawer, fullscreen handoff, and shell toggle actions in the command palette.
- **Pass threshold:** 4/4 shell preference, colon routing, and palette registration invariants
- **Negative control:** a mutant that fails to persist the Alt+B command shell preference in bookmarks or ignores Bash-first routing for colon commands


## v2.1 INC-1 — Create Directory, Refresh Chrome, and Local FS Auto-Detection (16 requirements)

### R-WATCH-001 Local directory snapshot capture

- **Story:** US-11
- **Statement:** When a local accessible directory is snapshotted for change detection, the system shall record the directory modification timestamp, entry count, and bounded sorted direct child names and kinds without following symbolic links.
- **Pass threshold:** 4/4 snapshot invariants
- **Negative control:** a mutant that omits child entry names from the directory watch snapshot

### R-WATCH-002 Hostile, missing, and inaccessible path rejection in watcher

- **Story:** US-11
- **Statement:** If a directory snapshot request receives an empty or whitespace-only path, a NUL character, a missing path, a non-directory path, or raises a permission or operating-system error, then the system shall return an empty snapshot without raising an exception.
- **Pass threshold:** 5/5 hostile and error path cases
- **Negative control:** a mutant that lets operating-system or permission errors propagate from directory snapshot capture

### R-WATCH-003 Remote and network share exclusion from background polling

- **Story:** US-11
- **Statement:** If a directory path is classified as a remote network share or cached as denied or offline, then the system shall exclude that path from background watch snapshotting without issuing directory scans.
- **Pass threshold:** 3/3 remote and unhealthy path exclusions
- **Negative control:** a mutant that scans remote network shares during background watch polling

### R-WATCH-004 Bounded entry cap on large local directories

- **Story:** US-11
- **Statement:** If a local directory contains more direct entries than the configured watch scan cap, then the system shall stop scanning at the cap, mark the snapshot truncated, and retain the directory modification timestamp.
- **Pass threshold:** 2/2 entry cap and truncation invariants
- **Negative control:** a mutant that ignores the configured watch entry cap during directory scan

### R-WATCH-005 Directory change detection comparison

- **Story:** US-11
- **Statement:** When current directory snapshots are compared against previously recorded snapshots, the system shall report every watched directory whose modification timestamp, child names, child kinds, entry count, or existence changed and return no changes for identical snapshots.
- **Pass threshold:** 5/5 added, removed, renamed, kind-changed, and unchanged cases
- **Negative control:** a mutant that returns no changed directories after a new subfolder is created

### R-DIR-001 Explorer center and right-pane create-folder immediate visibility

- **Story:** US-10
- **Statement:** When the operator creates a folder in Explorer from either the center folder pane or the right files pane, the system shall invalidate stale explorer caches, navigate to the created folder's parent directory so the new subfolder appears in the center folder column, select the new subfolder, and focus the center folder pane.
- **Pass threshold:** 3/3 center, right-pane subfolder, and empty-dir Explorer create cases
- **Negative control:** a mutant that reloads the parent explorer root instead of navigating into the right-pane target subfolder after folder creation

### R-DIR-002 Workbench immediate folder insertion and active-scan safety

- **Story:** US-10
- **Statement:** When the operator creates a folder in Workbench, the system shall immediately insert the new folder entry into the active tree under its parent, expand the parent folder, select the new folder on screen before any background rescan completes, and trigger a fresh metadata scan even during an active scan.
- **Pass threshold:** 3/3 idle, active-scan, and file-selected Workbench create cases
- **Negative control:** a mutant that skips immediate tree insertion or returns early during an active Workbench scan after folder creation

### R-DIR-003 Dual Pane B create-folder immediate visibility and Pane A sync

- **Story:** US-10
- **Statement:** When the operator creates a folder in Dual Split Pane B, the system shall clear Pane B directory caches, refresh Pane B with the newly created folder selected, and refresh Pane A for overlapping directories.
- **Pass threshold:** 2/2 Pane B create and overlapping Pane A sync cases
- **Negative control:** a mutant that skips refreshing Pane B or drops selection of the newly created folder

### R-DIR-004 Force-create bypass for explicit New Folder action during content search

- **Story:** US-10
- **Statement:** When the operator invokes explicit folder creation via the top-bar chip or command palette during active content-match navigation, the system shall open the new-folder prompt rather than stepping to the previous content match.
- **Pass threshold:** 2/2 forced create versus keyboard match-step cases
- **Negative control:** a mutant that hijacks forced folder creation into previous content match navigation

### R-DIR-005 Create-folder error reporting without state corruption

- **Story:** US-10
- **Statement:** If folder creation fails due to an invalid name, duplicate name, or unavailable parent folder, then the system shall log an error event and preserve the current navigation state without crashing.
- **Pass threshold:** 3/3 invalid, duplicate, and missing-parent create failure cases
- **Negative control:** a mutant that swallows folder creation failures without logging an error

### R-REF-001 Keyboard refresh bindings and Workbench active-scan restart

- **Story:** US-11
- **Statement:** When the operator triggers manual refresh via `r`, `F5`, `Ctrl+R`, or the top-bar refresh chip, the system shall invalidate path-health and directory caches, refresh all active panes, and cancel and restart an active Workbench scan rather than returning early.
- **Pass threshold:** 4/4 keyboard bindings, cache invalidation, Explorer refresh, and active-scan restart cases
- **Negative control:** a mutant that leaves F5 unbound or returns early without restarting an active Workbench scan on manual refresh

### R-REF-002 Option A clickable top-bar New Folder and Refresh chips with narrow-width collapse

- **Story:** US-10
- **Statement:** While the application renders the top bar at terminal widths of at least 96 columns, the system shall display clickable `+Dir` and refresh chips that invoke forced folder creation and manual refresh on click and omit both chips on narrow widths below 96 columns.
- **Pass threshold:** 4/4 wide render, click-new-folder, click-refresh, and narrow collapse cases
- **Negative control:** a mutant that ignores mouse clicks on the top-bar new-folder or refresh chips

### R-REF-003 KeyLegendBar and Explorer empty-folder discoverability cues

- **Story:** US-11
- **Statement:** While the application renders the bottom key legend at widths of at least 112 columns or renders an empty Explorer center folder column, the system shall display the `N` new-folder and `r` refresh cues within viewport width without clipping active controls.
- **Pass threshold:** 3/3 Explorer legend, Workbench legend, and empty-folder hint cases
- **Negative control:** a mutant that omits the new-folder or refresh cue from the bottom key legend and empty-folder pane

### R-REF-004 Non-blocking background auto-detection and terminal focus-regain sync

- **Story:** US-11
- **Statement:** When a background watch poll or terminal focus-regain check detects an external directory change in a local accessible watched pane outside modal screens, the system shall quietly refresh the affected Explorer, Workbench, or Pane B listing preserving focus, cursor target, and marks and skipping remote network shares.
- **Pass threshold:** 5/5 Explorer external mkdir, Workbench external mkdir, Pane B external mkdir, modal suppression, and remote-skip cases
- **Negative control:** a mutant that skips refreshing Explorer or Workbench after an external folder is detected by the watch worker

### R-REF-005 Bash Drawer post-command same-directory change sync

- **Story:** US-11
- **Statement:** When a command finishes in the built-in Bash drawer without changing the working directory, the system shall trigger an immediate local watch check so folders or files created by the shell command appear in the active view without stealing focus from the Bash input.
- **Pass threshold:** 2/2 same-cwd Bash mkdir visibility and focus-preservation cases
- **Negative control:** a mutant that triggers refresh on Bash completion only after a working directory change

### R-REF-006 Watch timer and worker cleanup on application unmount

- **Story:** US-11
- **Statement:** When the application unmounts, the system shall stop the background directory watch timer and signal any active watch worker to cancel without raising an exception.
- **Pass threshold:** 2/2 timer stop and cancel-event cleanup cases
- **Negative control:** a mutant that leaves the watch timer active or fails to signal the watch cancel event on unmount
