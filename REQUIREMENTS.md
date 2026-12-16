# Folio — Canonical Requirements

Single repository-wide requirements canon for `folio` (21 user stories, 181 active requirements), organized by subsystem.

## Modules

| Module | Subsystem | Prefixes | Requirements |
|---|---|---|---|
| S1 | Filesystem Safety, Network Shares & Cloud Reparse | `R-NET-*`, `R-CLD-*` | 23 |
| S2 | Explorer, Expanded Tree State & File Operations | `R-EXP-*`, `R-FOLD-*`, `R-FO-*`, `R-DIR-*`, `R-CLP-*` | 30 |
| S3 | Refresh Chrome & Local Filesystem Auto-Detection | `R-WATCH-*`, `R-REF-*` | 11 |
| S4 | Navigation, QuickDock, Smart Places, Jump & Workspace Chrome | `R-BK-*`, `R-QD-*`, `R-WB-*`, `R-PB-*`, `R-PL-*`, `R-JMP-*`, `R-NAV-*`, `R-RAIL-*`, `R-CLIP-*`, `R-LEG-*`, `R-HUB-*` | 29 |
| S5 | Unified Search | `R-SRCH-*` | 10 |
| S6 | Built-in Bash Terminal Drawer | `R-BASH-*` | 9 |
| S7 | Folder, File & Hex Compare Tool | `R-CMPF-*`, `R-CMPD-*`, `R-CMPE-*`, `R-CMPU-*` | 46 |
| S8 | Plugin Seam & Plugin UI Integration | `R-PLG-*`, `R-PLGU-*` | 21 |
| S9 | Keymap Help & Drift Guard | `R-HLP-*` | 2 |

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

**US-12.** As an engineer comparing two large project or release folders without WinMerge or Beyond Compare installed, I want a fast progressive pure-Python folder comparison engine that skips unchanged files at zero byte-read cost, probes same-size edges before short-circuit streaming, protects against symlinks, loops, special files, remote shares, and oversized trees, supports live progress and cancellation, and filters rows deterministically, so that folder diffs finish rapidly and never hang or exhaust memory.

**US-13.** As an engineer inspecting changed text or binary files in folio without WinMerge or Beyond Compare, I want a fast anchor-split line diff engine with whitespace, case, and line-ending controls, lazy viewport-only intra-line character highlights, bounded 64 KB windowed binary Hex Diff for firmware and large files, and safe atomic single-hunk copy, so that large source files and multi-megabyte binaries open instantaneously without UI freezes or out-of-memory errors.

**US-14.** As an engineer comparing release folders, source code, and firmware binaries directly inside folio without WinMerge or Beyond Compare, I want an interactive Option A Classic Modal Compare Workbench launchable via `C`, Dual Split, two marked items, or a path picker with a responsive symmetric folder table, filter chips, full-width Side-by-Side and Unified text diff, 64 KB Binary Hex Diff, hunk stepping, and reviewed Left-Right copy actions, so that I inspect differences and synchronize changes rapidly and safely without leaving the terminal.

**US-15.** As an engineer sharing or archiving comparison results with teammates or auditors, I want to export any folder comparison or file diff on demand via `E`, `Ctrl+E`, or the compare header `[E Export]` chip to self-contained HTML Side-by-Side, Markdown, CSV, or Unified `.diff` files written atomically with XSS, CSV formula-injection, and symlink-overwrite protections, so that compare evidence is portable, accurate, and safe to open anywhere.

**US-16.** As an operator extending folio with domain-specific file inspectors from sibling packages such as s19_app, I want a thin, versioned, fault-isolated entry-points plugin seam with an explicit disable switch, so that installed plugins integrate cleanly without coupling folio core to external packages or risking crashes from broken plugins.

**US-17.** As an operator browsing local folders in folio, I want discovered external plugins to enhance the live Dossier with a compact preview and launch full-screen plugin inspectors via a dedicated shortcut, Dossier chip, and Command Palette while keeping startup fast, fault-isolated, and disableable, so that domain tools like s19_app integrate seamlessly into my file workbench without risking UI regressions.

**US-18.** As a Windows operator working with Microsoft OneDrive and SharePoint synced folders, I want cloud-synced folders to open, scan, watch, preview, compare, and extract as normal directories without triggering unwanted cloud downloads or appearing as unavailable links and without weakening symlink or NTFS junction blocking, so that I can browse and manage SharePoint mirrors reliably.

**US-19.** As an operator moving and copying files across folders, I want Copy (`c` / `Ctrl+C`) and Cut (`m` / `Ctrl+X`) to stage items into a live clipboard without opening a blocking dialog, and Paste (`v` / `Ctrl+V`) to copy or move them immediately into the active folder while prompting a review dialog only on collisions, low space, or blocked transfers, so that file operations feel instant and predictable.

**US-20.** As an operator pressing `?` to look up shortcuts, I want the keymap help modal to list every live application shortcut accurately including search, Bash drawer, clipboard, and navigation bindings, backed by an automated drift check, so that the help guide never goes stale again.

**US-21.** As an operator navigating multiple directories in the Workbench tree, I want expanded folders to stay expanded when switching roots, stepping into child or parent folders, toggling Explorer and Workbench, or rescanning, so that I do not have to re-expand the same folder hierarchy repeatedly.

## S1 — Filesystem Safety, Network Shares & Cloud Reparse (23 requirements)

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

### R-CLD-001 Cloud reparse tag allowlist classifier

- **Story:** US-18
- **Statement:** The system shall classify Microsoft Cloud Files reparse tags covering the masked cloud tag range `0x9000001A` through `0x9000F01A` and the legacy OneDrive reparse tag `0x80000021` as safe cloud reparse tags and reject symbolic link tags, mount point tags, unrecognized reparse tags, booleans, non-integers, zero, negative integers, and values exceeding 32-bit unsigned bounds.
- **Pass threshold:** 8/8 cloud-base, cloud-variant, onedrive-legacy, symlink-tag, mount-point-tag, unknown-tag, bool-and-non-int, and out-of-range tag cases
- **Negative control:** a mutant that returns false for `0x9000601A` or returns true for `0xA000000C`

### R-CLD-002 Fail-closed link versus cloud stat classification

- **Story:** US-18
- **Statement:** The system shall validate stat mode, reparse tag, and file attribute fields as 32-bit unsigned non-boolean integers before classification, classify symbolic link modes, malformed or out-of-range fields including `False`, `0.0`, negative values, or corrupt attributes alongside cloud tags, non-cloud reparse tags, and untagged reparse-point attributes as link entries without raising overflow errors, and classify valid explicit cloud reparse entries without symbolic link modes as non-link entries.
- **Pass threshold:** 10/10 symlink-mode, symlink-with-cloud-tag-still-link, cloud-dir-non-link, onedrive-tag-non-link, junction-tag-link, untagged-reparse-attr-link, false-and-zero-float-fail-closed, negative-and-overflow-mode-no-crash, corrupt-attr-with-cloud-tag-fail-closed, and plain-stat-non-link cases
- **Negative control:** a mutant that treats any entry with the reparse-point file attribute as a link despite a valid cloud reparse tag or lets negative or boolean stat fields bypass fail-closed classification

### R-CLD-003 Unhydrated cloud placeholder file detection

- **Story:** US-18
- **Statement:** The system shall classify non-directory non-link stat metadata carrying valid 32-bit unsigned Windows offline, recall-on-open, or recall-on-data-access file attribute flags without the directory file attribute as an unhydrated cloud placeholder and return false without raising for directories, link entries, missing metadata, negative or malformed attributes, out-of-range modes, and hydrated local files.
- **Pass threshold:** 9/9 offline-file, recall-on-open-file, recall-on-data-access-file, cloud-directory-mode-false, directory-attr-flag-false, symlink-false, negative-attr-false, overflow-mode-false, and local-regular-file-false cases
- **Negative control:** a mutant that returns false for files carrying `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` or returns true for cloud directories or negative file attributes

### R-CLD-004 Safe traversable directory stat predicate

- **Story:** US-18
- **Statement:** The system shall classify stat metadata as a safe traversable directory for valid 32-bit unsigned directory modes passing non-link classification and return false without raising for missing metadata, regular files, out-of-range modes, symbolic links, junctions, and untagged reparse-point directories.
- **Pass threshold:** 7/7 plain-dir, cloud-reparse-dir, regular-file, overflow-mode-false, symlink-dir, junction-dir, and untagged-reparse-dir cases
- **Negative control:** a mutant that returns true for a directory carrying an untagged reparse-point attribute or returns false for a cloud reparse directory

### R-CLD-005 Guarded Windows extended-length prefix fallback on local drive access checks

- **Story:** US-18
- **Statement:** If a Windows extended-length local drive path check or directory readability probe fails with a non-denied operating-system error or negative existence result on a strictly normalized rooted drive path free of forward slashes, NUL characters, dot traversal segments, trailing spaces or dots, and Windows reserved device names, then the system shall retry once using the unprefixed drive path with per-attempt handle cleanup and never retry denied winerrors, permission errors, runtime errors, value errors, or UNC paths.
- **Pass threshold:** 10/10 probe-fallback-ok, is-dir-fallback-true, exists-fallback-true, stat-fallback-ok, denied-winerror-no-retry, runtime-and-value-error-no-retry, drive-relative-and-dotdot-rejected, reserved-device-name-rejected, trailing-space-and-dot-rejected, and unc-path-no-strip cases
- **Negative control:** a mutant that skips the unprefixed drive path retry on a non-denied operating-system error or strips extended prefixes on reserved device names or dot-dot paths

### R-CLD-006 Directory scan cloud folder traversal and fail-closed stat verification

- **Story:** US-18
- **Statement:** When scanning directories, the system shall traverse and emit child directories carrying Microsoft cloud reparse tags as normal folders, recover per-entry non-denied stat operating-system errors via one-shot safe stat retry before classifying, refuse to descend into any child directory whose stat metadata remains unavailable, preserve link classification on already confirmed symlinks or junctions, classify denied winerrors as denied, and count every entry error in directory issues.
- **Pass threshold:** 8/8 cloud-reparse-folder-traversed, onedrive-reparse-folder-traversed, stat-error-recovered-by-safe-stat-cloud-dir, unrecovered-stat-error-fail-closed-not-traversed, confirmed-link-preserved-on-error, denied-winerror-marked-denied, junction-and-symlink-blocked, and untagged-reparse-blocked cases
- **Negative control:** a mutant that marks a cloud reparse child directory as a link or descends into an unverified directory when stat metadata remains unavailable

### R-CLD-007 Directory scan extended-length local drive open fallback

- **Story:** US-18
- **Statement:** If opening a directory iterator for scanning via a guarded Windows extended-length local drive path raises a non-denied operating-system error prior to iterating entries, then the system shall retry opening once using the unprefixed local drive path without duplicating entries, keeping denied errors as denied and dual open failures as offline.
- **Pass threshold:** 4/4 extended-prefix-open-recovers-no-duplicates, denied-winerror-stays-denied, permission-error-stays-denied, and both-fail-stays-offline cases
- **Negative control:** a mutant that marks the directory offline immediately without retrying the unprefixed local drive path on a non-denied open error

### R-CLD-008 Background directory watcher cloud folder support and open fallback

- **Story:** US-18
- **Statement:** When capturing local directory watch snapshots, the system shall snapshot root directories and classify direct child directories carrying Microsoft cloud reparse tags as watchable directories, retry directory opening once via the guarded unprefixed local drive path on non-denied operating-system errors before caching offline health state, and keep empty snapshots or link classifications for symbolic links, NTFS junctions, and untagged reparse points.
- **Pass threshold:** 8/8 cloud-root-snapshotted, cloud-child-classified-dir, open-fallback-avoids-offline-poison, denied-winerror-caches-denied-no-retry, junction-root-empty, untagged-reparse-root-empty, untagged-reparse-child-link, and real-posix-direntry-no-stat-regression cases
- **Negative control:** a mutant that returns an empty watch snapshot for a root directory carrying a Microsoft cloud reparse tag or poisons health cache offline without retrying the guarded unprefixed path

### R-CLD-009 Folder and file comparison cloud support and extended-length fallback

- **Story:** US-18
- **Statement:** When comparing directories and files with link-following disabled, the system shall descend into and compare directories and regular files carrying Microsoft cloud reparse tags as normal entries, retry root stat, directory open, and regular-file lstat or open once via the guarded unprefixed local drive path on non-denied operating-system errors, and record symbolic links, NTFS junctions, and untagged reparse points as non-traversed links.
- **Pass threshold:** 7/7 cloud-dir-descended-and-compared, cloud-regular-file-compared, extended-root-and-dir-fallback, extended-file-open-fallback, junction-recorded-link, symlink-recorded-link, and untagged-reparse-recorded-link cases
- **Negative control:** a mutant that classifies a directory or file carrying a Microsoft cloud reparse tag as a link during folder comparison or skips the guarded unprefixed fallback on non-denied open errors

### R-CLD-010 Cloud-safe file preview and non-hydrating placeholder guard

- **Story:** US-18
- **Statement:** When reading a file preview, the system shall classify links via link reparse checks without unguarded secondary symlink lookups, evaluate unhydrated cloud placeholder attributes before empty-file checks to return a non-hydrating cloud preview with zero file opens, retry extended-length local drive stat or open once via the guarded unprefixed path on non-denied operating-system errors, classify denied winerrors without retrying, preview ZIP archives from the already-opened handle without reopening by path, and skip caching cloud placeholder previews so newly hydrated files refresh immediately.
- **Pass threshold:** 9/9 unhydrated-cloud-zero-open, zero-byte-unhydrated-cloud-not-empty, hydrated-cloud-file-previewed, zip-reuses-opened-handle-no-second-open, junction-and-untagged-reparse-blocked, extended-lstat-fallback, extended-open-fallback, denied-winerror-no-retry, and cloud-preview-not-cached cases
- **Negative control:** a mutant that opens an unhydrated cloud placeholder file for byte reading or caches cloud placeholder previews in the preview cache

### R-CLD-011 Non-alert cloud placeholder rendering in Dossier

- **Story:** US-18
- **Statement:** When rendering a cloud placeholder file preview inside the Dossier inspector, the system shall display the cloud-only status message using a non-alert informational style distinct from error alert styling and avoid showing an unavailable alert banner.
- **Pass threshold:** 3/3 cloud-note-rendered, non-alert-style-applied, and error-still-alert-style cases
- **Negative control:** a mutant that renders cloud placeholder previews with the alert error color or omits the cloud preview note

### R-CLD-012 Cloud-safe archive and transfer link containment

- **Story:** US-18
- **Statement:** When validating archive extraction members, archive destinations, and file transfer or zip sources and destinations, the system shall permit existing directories and files carrying Microsoft cloud reparse tags within boundaries, retry guarded extended-length local drive archive lookups once on non-denied operating-system errors, and reject symbolic links, NTFS junctions, untagged reparse points, malformed stat entries, and path traversal.
- **Pass threshold:** 8/8 zip-member-cloud-dir-allowed, zip-member-junction-and-untagged-rejected, plan-extract-cloud-dest-allowed, plan-extract-junction-dest-rejected, plan-extract-extended-fallback, plan-transfer-cloud-source-and-dest-allowed, plan-transfer-junction-source-and-dest-blocked, and plan-zip-junction-source-and-dest-blocked cases
- **Negative control:** a mutant that rejects cloud reparse tags in archive containment or allows an NTFS junction destination or source past transfer or zip pre-flight checks

### R-CLD-013 Cloud-safe single-directory refresh, compare-target, and non-hydrating plugin probing

- **Story:** US-18
- **Statement:** When running a single-directory metadata refresh or classifying compare targets and local plugin targets, the system shall treat Microsoft cloud reparse directories and hydrated regular files as normal directories or files, classify unhydrated cloud files as cloud placeholders so plugin matchers, dossier renderers, and inspector launches make zero plugin calls and emit a calm notice on explicit inspect, retry guarded extended-length local drive opens once on non-denied operating-system errors, fail closed on unrecovered entry stat errors, and reject symbolic links, junctions, and untagged reparse points.
- **Pass threshold:** 10/10 single-dir-cloud-root-and-child, single-dir-extended-open-fallback, single-dir-unrecovered-stat-fail-closed, single-dir-untagged-reparse-link, compare-target-cloud-folder-and-file, compare-target-junction-and-untagged-none, plugin-probe-hydrated-cloud-ok, plugin-probe-unhydrated-cloud-zero-plugin-calls, plugin-inspect-cloud-calm-notice, and plugin-probe-junction-and-untagged-link cases
- **Negative control:** a mutant that classifies a cloud reparse folder as a link in single-directory metadata refresh or returns ok for an unhydrated cloud placeholder file in local plugin probing

## S2 — Explorer, Expanded Tree State & File Operations (30 requirements)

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

### R-FOLD-001 Bounded per-root expanded folder preservation across root switches

- **Story:** US-21
- **Statement:** When switching the Workbench root folder to another directory and returning to a previously visited root, the system shall save only valid descendant expanded folder keys for the departing root in an LRU-bounded per-root cache capped at 64 roots and 512 keys per root with the root slot reserved and restore the returning root's expanded folders with recency refreshed and the active root expanded.
- **Pass threshold:** 6/6 switch-a-to-b-and-back-restores, root-always-expanded-in-512-cap, lru-64-root-eviction-with-restore-touch, non-descendant-keys-filtered-on-save, reload-same-root-preserves, and empty-initial-root-safe cases
- **Negative control:** a mutant that unconditionally resets the expanded set to only the root key on every folder load or drops the root key when the 512-key cap is exceeded

### R-FOLD-002 Ancestor and descendant expanded subtree continuity

- **Story:** US-21
- **Statement:** When switching the Workbench root to a descendant subfolder or back to an ancestor folder, the system shall carry forward boundary-safe expanded descendants from the departing root, preserve previously cached child expansions on ancestor-to-descendant jumps, and override stale parent cache entries inside the departing strict-child subtree on descendant-to-ancestor jumps so explicit child collapses persist.
- **Pass threshold:** 5/5 step-down-keeps-expanded-descendants, step-down-preserves-child-own-cache, step-up-keeps-child-and-grandchild-expanded, collapse-in-child-overrides-parent-cache, and sibling-subtrees-in-parent-still-restored cases
- **Negative control:** a mutant that wipes cached child expansions on ancestor-to-descendant jumps or re-expands a folder explicitly collapsed in the departing child root

### R-FOLD-003 Expanded state preservation across Explorer toggles, rescans, and pending selection

- **Story:** US-21
- **Statement:** When toggling between Workbench and Explorer views, opening a folder from Explorer into Workbench, or executing a Workbench rescan, the system shall preserve saved and active expanded folder keys across incremental directory updates, expand existing in-root ancestor directories of a valid pending selected target with cycle protection prior to rebuilding the tree on scan completion, and leave ancestors outside the active root unexpanded.
- **Pass threshold:** 5/5 workbench-explorer-workbench-roundtrip, explorer-open-in-workbench-restores-saved, rescan-keeps-expanded-mid-scan-and-after, pending-select-expands-in-root-ancestors-before-rebuild, and pending-select-out-of-root-and-nul-ignored cases
- **Negative control:** a mutant that clears expanded folder keys during rescan or Explorer toggles or skips rebuilding after expanding pending-selection ancestors

### R-FOLD-004 Post-scan pruning of vanished expanded folders

- **Story:** US-21
- **Statement:** When a non-cancelled Workbench scan finishes on an accessible root without root errors, the system shall prune keys from the active expanded set that no longer match existing folder nodes in the scanned tree, keep the active root key present, synchronize the per-root cache, and skip pruning during mid-scan directory updates, cancelled scans, or denied and offline root failures.
- **Pass threshold:** 5/5 vanished-folder-pruned-on-finish, existing-folders-and-root-kept, mid-scan-partial-update-never-prunes, cancelled-scan-never-prunes, and denied-or-offline-root-never-prunes-cache cases
- **Negative control:** a mutant that prunes expanded keys during mid-scan directory updates or prunes saved expanded keys when a root fails to scan offline or never prunes deleted folders on clean completion

### R-FOLD-005 Boundary-safe expanded-key containment against sibling prefixes, whitespace, and cross-drive paths

- **Story:** US-21
- **Statement:** If saved or departing expanded folder keys contain sibling prefix lookalikes, whitespace-only or NUL strings, trailing separators, mixed case, bare UNC share roots, or paths on a different drive root where common-path comparison raises a value error, then the system shall reject non-descendant and invalid keys and match normalized descendants cleanly without raising an exception.
- **Pass threshold:** 6/6 sibling-prefix-not-matched, empty-whitespace-and-nul-ignored, trailing-separator-matched, cross-drive-value-error-isolated, case-normalized-descendant-matched, and unc-share-root-matched cases
- **Negative control:** a mutant that uses raw string prefix matching instead of path-boundary containment or accepts whitespace-only keys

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

### R-CLP-001 Non-blocking clipboard staging for Copy and Cut with dual bindings

- **Story:** US-19
- **Statement:** When the operator invokes Copy via `c` or `Ctrl+C` or invokes Cut via `m` or `Ctrl+X` with marked items or an accessible non-root item focused outside modals, secondary screens, text inputs, non-file navigation rails, and active Bash states, the system shall stage the deduplicated source paths into the file clipboard with mode `COPY` or `CUT` without pushing a modal dialog, refuse to fall through to a parent directory for a locked or offline Explorer subfolder, log a sanitized staging notice, and refresh the interface.
- **Pass threshold:** 7/7 c-stages-copy-no-modal, ctrl-c-stages-copy-no-modal, m-stages-cut-no-modal, ctrl-x-stages-cut-no-modal, marked-queue-priority-and-dedup, locked-explorer-subfolder-never-stages-parent, and empty-or-root-selection-warns-without-clobbering cases
- **Negative control:** a mutant that pushes `OperationReviewModal` immediately on `c` or `m` or falls through to staging the parent directory for a locked Explorer subfolder

### R-CLP-002 Input, Bash drawer, navigation rail, and modal key isolation for clipboard shortcuts

- **Story:** US-19
- **Statement:** While a modal dialog, pushed secondary screen, text input, Bash terminal drawer, quick dock, or Explorer places rail has focus or a Bash drawer command is running, the system shall suppress raw file clipboard shortcuts so text editing copy-cut-paste and Bash `Ctrl+C` cancellation remain unaffected even after closing the Bash drawer with a running command, and still allow explicit command palette clipboard invocations from a previously focused text input.
- **Pass threshold:** 8/8 filter-input-ctrl-c-x-v-preserved, bash-input-ctrl-c-cancels-command, bash-running-closed-drawer-suppresses-and-ctrl-c-cancels, bash-drawer-focus-suppresses-clipboard, dock-and-places-rail-suppress-clipboard, modal-and-secondary-screen-suppress-clipboard, palette-explicit-invocation-from-input-allowed, and normal-tree-focus-restores-clipboard cases
- **Negative control:** a mutant that stages or pastes files with a text input focused or with a Bash drawer command running

### R-CLP-003 Active folder paste destination resolution across panes

- **Story:** US-19
- **Statement:** When resolving the destination directory for a clipboard paste, the system shall target the active Pane B directory for Pane B focus, the highlighted hit folder or search root during Explorer Finder or Content drawer mode, the displayed Explorer right-pane or center-pane directory in standard Explorer mode, and the highlighted folder or validated parent directory of a highlighted file (falling back to the active root and never process CWD on empty paths) in Workbench mode.
- **Pass threshold:** 7/7 workbench-highlighted-folder, workbench-highlighted-file-parent, workbench-root-and-empty-path-safe-fallback, pane-b-active-dir, explorer-center-dir, explorer-right-files-dir, and explorer-finder-or-content-drawer-hit-folder cases
- **Negative control:** a mutant that ignores Pane B or Explorer drawer hit folders or turns an empty highlighted path into process CWD

### R-CLP-004 Instant non-blocking paste on collision-free valid transfers with cancellation and generation safety

- **Story:** US-19
- **Statement:** When the operator invokes Paste via `v` or `Ctrl+V` with a non-empty clipboard and pre-flight validation reports zero collisions, zero blocked items, zero space warnings, and a valid destination directory, the system shall execute the transfer off the UI thread with unmount cancellation support without opening a confirmation modal, always clear the in-flight lock even on unexpected worker errors, retain the clipboard after `COPY` for repeated pastes, clear succeeded sources from the clipboard only for matching clipboard generations after `CUT` along with moved marked entries, record the destination, log a sanitized completion summary, and refresh running views.
- **Pass threshold:** 8/8 v-instant-copy-no-modal-keeps-clipboard, ctrl-v-instant-copy-repeat-paste, v-instant-cut-moves-and-clears-clipboard, ctrl-v-instant-cut-clears-marked-queue, worker-exception-releases-in-flight-lock, generation-guard-protects-restaged-clipboard, unmount-cancels-active-paste-worker, and pane-b-and-explorer-clipboard-transfers cases
- **Negative control:** a mutant that opens `OperationReviewModal` on zero-collision plans, clears the clipboard after `COPY`, leaves `_paste_in_flight` deadlocked on worker exception, or lets a stale `CUT` completion wipe a newly staged clipboard

### R-CLP-005 Collision, low-space, blocked transfer, invalid destination, and empty-clipboard safety

- **Story:** US-19
- **Statement:** If the operator invokes Paste on an empty clipboard, during an in-flight paste, or on a pre-flight plan reporting filename collisions, low disk space warnings, blocked sources such as same-folder move, self-into-child, missing sources, or NTFS junctions, or an invalid destination, then the system shall emit a non-blocking warning for empty or busy states and open the pre-flight review dialog for collisions, space warnings, or blocked transfers without writing files prior to confirmation.
- **Pass threshold:** 7/7 empty-clipboard-warns, paste-in-flight-reentrancy-blocked, collision-opens-review-modal-no-auto-write, space-warning-opens-review-modal, self-into-child-or-same-folder-move-opens-review-modal, invalid-destination-opens-review-modal, and modal-commit-cut-clears-clipboard cases
- **Negative control:** a mutant that silently overwrites colliding destination files, ignores `plan.space_warning` during instant paste, or starts overlapping concurrent paste workers

### R-CLP-006 Live clipboard indicator, width-safe Dossier strip, and unified Escape clipboard clearing

- **Story:** US-19
- **Statement:** When items are staged in the file clipboard, the system shall render a width-bounded live clipboard mode and count indicator taking precedence over the marked-queue legend bar inside the key legend bar without altering the top bar two-chip layout, render a width-clipped clipboard strip inside the Dossier inspector without wrapping action chip rows, expose clipboard actions in the command palette, and clear the file clipboard on `Esc` across Workbench, Explorer, and Pane B once higher-precedence modals, secondary screens, drawers, visual modes, secondary focus targets, filters, or logs are inactive.
- **Pass threshold:** 8/8 copy-chip-over-marked-queue-within-width, cut-chip-within-width, dossier-clipboard-strip-no-wrap-workbench-and-pane-b, top-bar-two-chip-preserved, command-palette-copy-cut-paste-clear-entries, esc-clears-clipboard-in-workbench-explorer-and-pane-b, esc-higher-precedence-and-dock-focus-preserved, and esc-blocked-on-pushed-secondary-screen cases
- **Negative control:** a mutant that hides the live clipboard badge behind the marked-queue early return or fails to clear the file clipboard on `Esc` in Explorer or Pane B

### R-CLP-007 Visual range shortcut migration to Shift-V across all panes

- **Story:** US-19
- **Statement:** When the operator presses `V` (`Shift+V`) in the Workbench tree, Dual Split Pane B, Explorer center folder pane, or Explorer right files pane, the system shall toggle visual range marking cleanly without colliding with lowercase `v` Paste, and display `V` as the visual range key cue in the key legend bar.
- **Pass threshold:** 5/5 workbench-tree-shift-v-visual, pane-b-shift-v-visual, explorer-center-shift-v-visual, explorer-right-shift-v-visual, and legend-bar-shows-shift-v-cue cases
- **Negative control:** a mutant that keeps lowercase `v` bound to visual range on `FolioTree` or `SecondaryFolderPane` so lowercase `v` fails to trigger Paste

## S3 — Refresh Chrome & Local Filesystem Auto-Detection (11 requirements)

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

## S4 — Navigation, QuickDock, Smart Places, Jump & Workspace Chrome (29 requirements)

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

### R-BK-003 Dismissed Smart Places persistence in bookmark store

- **Story:** US-4
- **Statement:** When a recommended Smart Place is dismissed or dismissed places are restored, the system shall persist normalized dismissed keys in backward-compatible schema v2 storage, guard empty or NUL inputs cleanly, and allow restoring all dismissed entries.
- **Pass threshold:** 4/4 persistence operations
- **Negative control:** a mutant that drops dismissed places during bookmark store reload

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

### R-PL-006 Background Smart Places refresh and unmount cancellation

- **Story:** US-4
- **Statement:** When Smart Places discovery refreshes asynchronously, the system shall run in a generation-guarded background worker without mutating the shared health cache off-thread, discard stale discovery messages, and cancel the active worker on application exit.
- **Pass threshold:** 3/3 async discovery invariants
- **Negative control:** a mutant that applies stale Smart Places discovery messages regardless of generation mismatch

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

## S5 — Unified Search (10 requirements)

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

## S6 — Built-in Bash Terminal Drawer (9 requirements)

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

## S7 — Folder, File & Hex Compare Tool (46 requirements)

### R-CMPF-001 Recursive directory discovery and deterministic alignment

- **Story:** US-12
- **Statement:** When two accessible directories are compared, the system shall walk both directory trees without opening file contents during discovery, align entries by normalized relative path with per-side entry kind metadata, classify one-sided entries as `left_only` or `right_only`, classify file-versus-directory pairs as `type_mismatch` and prune descendants strictly under the mismatched directory boundary, and return rows sorted deterministically by relative path and tie-breakers.
- **Pass threshold:** 6/6 alignment, one-sided file and empty-dir, type-mismatch boundary pruning, nested-path, and deterministic-sort cases
- **Negative control:** a mutant that reverses deterministic relative-path sorting or misclassifies `type_mismatch` or prunes sibling prefix paths

### R-CMPF-002 Hostile, missing, and non-directory root rejection

- **Story:** US-12
- **Statement:** If either comparison root path is empty, whitespace-only, contains a NUL character, fails home-directory expansion, does not exist, is not a directory, or raises a permission or operating-system error during root validation, then the system shall return a structured error result with zero file bytes read and without raising an unhandled exception.
- **Pass threshold:** 7/7 empty, whitespace, NUL, bad-tilde, missing, file-as-root, and permission-denied root cases
- **Negative control:** a mutant that allows invalid, unexpandable, or missing root paths to raise an unhandled exception instead of returning a structured error result

### R-CMPF-003 Tier 0 zero-byte metadata triage

- **Story:** US-12
- **Statement:** When paired regular files are evaluated during metadata triage, the system shall classify differing file sizes as `diff_size` with zero bytes read, classify equal-size pairs in `size_only` mode as `same` with zero bytes read, and classify equal-size pairs whose modification timestamps match within the configured timestamp tolerance in `fast` mode as `same` with zero bytes read.
- **Pass threshold:** 4/4 size-mismatch, size-only equal, fast-mode mtime-match, and fast-mode mtime-mismatch cases
- **Negative control:** a mutant that opens and reads file contents for size-mismatched pairs or for matching size-and-mtime pairs in `fast` mode

### R-CMPF-004 Tier 1 bounded 4 KB head-and-tail edge probe

- **Story:** US-12
- **Statement:** When paired equal-size files require content verification and each file is larger than twice the configured edge-probe window, the system shall compare the head window and tail window bytes before full streaming, classify mismatching pairs as `diff_content` at the `edge-4K` phase, and read at most twice the edge window per file on edge mismatch.
- **Pass threshold:** 3/3 head-difference, tail-difference, and byte-read-ceiling cases
- **Negative control:** a mutant that skips the tail edge probe or reads the entire file even when the first or last 4096 bytes differ

### R-CMPF-005 Tier 2 bounded 64 KB short-circuit streaming and live-size TOCTOU safety

- **Story:** US-12
- **Statement:** When paired equal-size files pass Tier 1 edge probing or fit within twice the edge-probe window, the system shall verify regular-file descriptors and live file sizes before and after bounded 64 KB chunk streaming without loading full files into memory, stop immediately on the first differing chunk to classify `diff_content` at the `chunk-64K` phase, classify concurrent size drift as `diff_size`, and classify verified matching streams as `same`.
- **Pass threshold:** 5/5 interior-diff short-circuit, matching-content, small-file content, concurrent size-drift, and byte-ceiling cases
- **Negative control:** a mutant that continues reading remaining chunks after finding a differing chunk or misclassifies an interior-byte difference or concurrent file growth as `same`

### R-CMPF-006 Zero-byte empty file pair fast-path

- **Story:** US-12
- **Statement:** When both files in a paired regular-file entry have a size of zero bytes, the system shall classify the pair as `same` at the `meta-0B` phase with zero bytes read and without opening either file.
- **Pass threshold:** 2/2 fast-mode and content-mode zero-byte pair cases
- **Negative control:** a mutant that opens empty zero-byte files for chunk streaming instead of short-circuiting at Tier 0

### R-CMPF-007 Symbolic link, NTFS reparse-point, and special-file safety

- **Story:** US-12
- **Statement:** If directory discovery or file opening encounters a symbolic link or NTFS reparse point with link-following disabled or encounters a non-regular special file such as a named pipe, socket, or device node, then the system shall record links as `link` without descending into link targets or opening link file targets, prune descendants beneath a paired directory-versus-link entry, and isolate non-regular special files as sanitized `error` rows without blocking.
- **Pass threshold:** 5/5 symlinked directory loop, one-sided and paired symlink, link-versus-dir pruning, NTFS reparse-point, and non-blocking special-file cases
- **Negative control:** a mutant that descends into symbolic-link directories, opens symlink targets without no-follow protection, or opens a FIFO special file as a regular file

### R-CMPF-008 Per-entry permission and operating-system error isolation

- **Story:** US-12
- **Statement:** If scanning a subdirectory or opening a paired file raises a permission error or operating-system error, then the system shall record a side-attributed `error` row carrying a sanitized message stripped of ANSI escape sequences and control characters, suppress duplicate empty-directory rows for that errored directory, and continue comparing all remaining accessible entries.
- **Pass threshold:** 4/4 unreadable subdirectory, unreadable file pair, side-path attribution, and control-character error sanitization cases
- **Negative control:** a mutant that aborts the entire folder comparison or leaks raw ANSI or terminal control characters when an entry raises a permission error

### R-CMPF-009 Depth, entry-count, and exclude-pattern bounds

- **Story:** US-12
- **Statement:** If directory traversal reaches the configured maximum recursion depth on a subdirectory or reaches the per-tree maximum entry cap or encounters an entry matching a configured exclude pattern, then the system shall prune and omit excluded entries, stop traversal at the cap including error rows in the entry count, and mark the comparison result truncated for any triggered depth or entry cap.
- **Pass threshold:** 5/5 exclude-pattern directory pruning, case-aware exclude matching, max-depth truncation, max-entries truncation, and uncapped non-truncated cases
- **Negative control:** a mutant that ignores exclude patterns or fails to set the truncated flag when the maximum entry or depth cap is hit

### R-CMPF-010 Cooperative cancellation during walk and byte verification

- **Story:** US-12
- **Statement:** When the cancellation signal is triggered before or during directory traversal or chunked byte comparison, the system shall stop pending work promptly, omit unverified cancelled file pairs rather than misclassifying them as equal or errored, mark the comparison result cancelled, and return partial rows and telemetry without raising an exception.
- **Pass threshold:** 3/3 pre-cancelled, mid-walk cancelled, and mid-stream cancelled omission cases
- **Negative control:** a mutant that ignores the cancellation event during chunked file verification or emits cancelled pairs as `same`

### R-CMPF-011 Serialized progress callbacks and aggregate efficiency telemetry

- **Story:** US-12
- **Statement:** When a progress callback is supplied for folder comparison, the system shall deliver serialized monotonic progress snapshots on the orchestrator thread reporting discovered entries, verified pairs, bytes read, and zero-byte skipped counts, isolate callback exceptions without leaking worker threads, and finalize exact per-status totals and non-negative elapsed seconds in the returned result.
- **Pass threshold:** 5/5 callback delivery, monotonicity, callback-exception safety, status-count reconciliation, and zero-byte skip accounting cases
- **Negative control:** a mutant that never invokes the progress callback or miscounts status totals and zero-byte skipped pairs

### R-CMPF-012 Case-sensitivity pairing, collision determinism, and forward-slash normalization

- **Story:** US-12
- **Statement:** When directories are compared under case-insensitive or case-sensitive mode, the system shall align entries using case-folded keys under case-insensitive mode using left-side display casing, resolve same-side case-folded collisions deterministically by keeping the lexicographically smallest exact path and emitting a sanitized `error` row for the colliding entry, align by exact keys under case-sensitive mode, and join path segments with forward slashes without rewriting literal filename characters.
- **Pass threshold:** 4/4 case-insensitive pairing, same-side collision determinism, case-sensitive separation, and forward-slash segment joining cases
- **Negative control:** a mutant that hardcodes case-sensitive alignment or silently overwrites same-side case-folded colliding entries

### R-CMPF-013 Deterministic row filtering and substring query projection

- **Story:** US-12
- **Statement:** When folder comparison rows are filtered by canonical status category (`all`, `diff`, `left_only`, `right_only`, `same`, `link`, `error`) and an optional case-insensitive relative-path substring query, the system shall return a new tuple containing only matching rows in their original order without mutating the source rows and return an empty tuple for unrecognized filter categories.
- **Pass threshold:** 8/8 category filter modes, unrecognized category, substring query, combined filter, and non-mutation cases
- **Negative control:** a mutant that drops `diff_size` or `type_mismatch` rows from the `diff` category filter or ignores the substring query

### R-CMPF-014 Binary hint classification during byte verification

- **Story:** US-12
- **Statement:** When paired files are probed during Tier 1 or Tier 2 byte reads, the system shall flag a file pair as binary-hinted upon observing a NUL byte in the initial sampled bytes without issuing extra disk reads.
- **Pass threshold:** 2/2 binary NUL-byte detection and clean UTF-8 text non-binary detection cases
- **Negative control:** a mutant that fails to set the binary hint on NUL-containing files during byte verification

### R-CMPF-015 Remote-share single-worker concurrency cap

- **Story:** US-12
- **Statement:** If either comparison root is classified as a remote network share including device-UNC, padded-UNC, Linux remote mounts, symlinked remote ancestors, or a failing remote-detection probe, then the system shall cap file-verification worker concurrency to a single worker for that run.
- **Pass threshold:** 4/4 UNC and device-UNC remote cap, Linux remote-mount cap, failing-probe fail-closed cap, and local-root multi-worker cases
- **Negative control:** a mutant that spawns multiple concurrent file-verification workers against a remote network share or device-UNC path

### R-CMPF-016 Invalid compare option bounds rejection

- **Story:** US-12
- **Statement:** If folder comparison receives an unknown compare mode, non-positive or oversized chunk size, negative or oversized edge window, negative max depth, non-positive max entries, non-positive max workers, or negative or non-finite time tolerances, then the system shall return a structured error result with zero bytes read and without raising an unhandled exception.
- **Pass threshold:** 6/6 invalid mode, zero and negative chunk size, negative edge size, invalid depth or entries cap, invalid workers, and NaN or negative tolerance cases
- **Negative control:** a mutant that accepts `chunk_bytes=0` or an invalid compare mode without returning a structured error result

### R-CMPD-001 Anchor-split fast line diff, bounded matcher area, and hunk indexing

- **Story:** US-13
- **Statement:** When two text files are compared, the system shall split lines strictly on `CRLF`, `LF`, and `CR` boundaries, align lines using iterative unique-line anchor splitting with bounded block-matcher area fallback to prevent cubic stalls, emit deterministically paired side-by-side rows (`equal`, `replace`, `delete`, `insert`) with 1-based line numbers and contiguous 1-based hunk indices, and report exact added, deleted, and replaced line counts.
- **Pass threshold:** 6/6 equal, replace, insert, delete, form-feed non-split, and bounded-time repetitive-block cases
- **Negative control:** a mutant that collapses all hunks into hunk zero or misclassifies replaced lines as equal

### R-CMPD-002 Whitespace, case, and line-ending comparison options

- **Story:** US-13
- **Statement:** When text file comparison runs with ignore-whitespace, ignore-case, or ignore-EOL options enabled, the system shall normalize comparison keys on line bodies independently of preserved line endings according to the active flags so lines differing only in ignored horizontal whitespace, letter casing, or CRLF-versus-LF endings classify as `equal` and preserve original raw line text for display.
- **Pass threshold:** 4/4 ignore-whitespace, ignore-case, ignore-EOL, and strict-default cases
- **Negative control:** a mutant that ignores the whitespace, case, or line-ending normalization flags during line comparison

### R-CMPD-003 Viewport-lazy bounded intra-line character-span highlighting

- **Story:** US-13
- **Statement:** When intra-line highlight spans are requested for a replaced line pair, the system shall trim common character prefix and suffix, compute bounded non-overlapping character highlight spans lazily with an area-bounded fallback preventing cubic stalls on long lines, and return empty span tuples for identical strings or inputs exceeding the configured character cap.
- **Pass threshold:** 5/5 single-token replace, multi-token replace, identical strings, over-cap safety, and bounded-time long-line cases
- **Negative control:** a mutant that returns empty highlight spans for every replaced line pair

### R-CMPD-004 Safe text decoding, binary detection, and oversized-file cap

- **Story:** US-13
- **Statement:** If a file compared in text mode contains NUL bytes, exceeds the configured text-diff byte ceiling, is a non-regular special file, is a symbolic link with link-following disabled, or fails to open, then the system shall reject full text loading without exceeding the byte cap and return a structured result reporting exact bytes read and binary, oversized, link, or sanitized error status.
- **Pass threshold:** 5/5 NUL-binary, oversized-cap, symlink-blocked, special-file, and missing-or-denied error cases
- **Negative control:** a mutant that loads oversized or NUL-containing binary files completely into text-diff memory instead of returning a bounded rejection status

### R-CMPD-005 Bounded 64 KB windowed binary Hex Diff

- **Story:** US-13
- **Statement:** When two files are compared in binary hex mode at a requested byte offset and window size, the system shall align the offset to 16 bytes, read strictly at most the configured window size per file from disk using descriptor-safe regular-file opens, emit 16-byte rows with per-byte difference flags and printable ASCII projections, and report exact total file sizes, changed byte count, and `ok` or `identical_window` status.
- **Pass threshold:** 5/5 offset alignment, changed-byte mask, ASCII projection, different-length EOF padding, and byte-read ceiling cases
- **Negative control:** a mutant that reads past the requested window size or marks differing hex bytes as unchanged

### R-CMPD-006 Next and previous differing binary offset search

- **Story:** US-13
- **Statement:** When a caller searches forward inclusively from a byte offset or backward exclusively before a byte offset for a differing window in two binary files, the system shall scan sequentially in bounded 64 KB chunks without loading full files into RAM including unequal-length tail bytes, return the 16-byte aligned offset of the matching differing byte or `None` for identical remaining streams, and honor cooperative cancellation.
- **Pass threshold:** 5/5 forward hit, backward exclusive hit, unequal-length tail hit, identical-tail none, and cancellation cases
- **Negative control:** a mutant that always returns offset zero or ignores backward search direction

### R-CMPD-007 Git-compatible unified diff hunk generation and hunk navigation

- **Story:** US-13
- **Statement:** When unified diff lines or hunk-jump targets are requested from a file diff result, the system shall generate `git apply`-compatible unified context hunks with accurate zero-count line arithmetic, merged overlapping windows, C-quoted special header paths, and missing-trailing-newline markers, and step between hunk start rows without index errors on zero-hunk files.
- **Pass threshold:** 5/5 unified hunk headers, zero-count insertion arithmetic, no-trailing-newline marker, next-and-prev hunk stepping, and zero-hunk safety cases
- **Negative control:** a mutant that emits malformed unified hunk headers or raises an index error on zero-hunk navigation

### R-CMPD-008 Atomic single-hunk copy with digest guard, permissions, and EOL preservation

- **Story:** US-13
- **Statement:** When a caller applies a single indexed hunk from left to right or right to left, the system shall open the destination descriptor-safely refusing symbolic links and stale external modifications via full-file digest verification, splice only that hunk preserving untouched lines, encoding, UTF-8 BOM, permissions, and destination dominant line endings (`LF` or `CRLF`), write via an atomic temporary file and replace, and reject out-of-range or boolean hunk indices without modifying either file.
- **Pass threshold:** 6/6 L-to-R splice, R-to-L splice, CRLF and BOM preservation, stale-edit refusal on pure insert, symlink refusal, and invalid-hunk refusal cases
- **Negative control:** a mutant that overwrites a symbolic-link target or skips stale-edit verification or corrupts lines outside the selected hunk during hunk copy

### R-CMPD-009 Invalid diff option and hostile path rejection

- **Story:** US-13
- **Statement:** If file diff or hex diff receives invalid numeric or boolean bounds (non-positive window or max-bytes, boolean passed as integer, negative offset, negative or oversized context lines) or empty, whitespace-only, or NUL-containing paths, then the system shall return a structured error result with zero bytes read and without raising an unhandled exception.
- **Pass threshold:** 5/5 hostile paths, negative offset, zero and bool window, oversized window cap, and negative context cases
- **Negative control:** a mutant that accepts negative offsets or non-positive window sizes without returning a structured error result

### R-CMPE-001 Self-contained XSS-safe HTML Side-by-Side compare report

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `html`, the system shall generate a standalone offline HTML document containing zero external resource URLs and zero script tags, summary counts, filtered comparison rows, optional bounded inline file diffs with intra-line spans sliced before entity escaping, and full HTML entity escaping across all filenames, paths, error messages, and file contents.
- **Pass threshold:** 5/5 offline zero-CDN and zero-script check, summary counts, scope filtering, optional inline diff, and XSS script-tag escaping cases
- **Negative control:** a mutant that emits unescaped script tags from hostile filenames or file lines into HTML output

### R-CMPE-002 Markdown compare report generation

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `markdown`, the system shall generate a structured Markdown report with newline-sanitized root header metadata, status summary table, pipe-and-HTML-escaped row table honoring the selected scope filter, and optional dynamically-fenced unified diff blocks for changed text files.
- **Pass threshold:** 4/4 header metadata, status summary, pipe-and-HTML escaping in filenames, and optional inline diff block cases
- **Negative control:** a mutant that fails to escape pipe characters in filenames or omits rows from the Markdown table

### R-CMPE-003 RFC-4180 CSV export with spreadsheet formula-injection neutralization

- **Story:** US-15
- **Statement:** When a folder comparison is exported as `csv`, the system shall write UTF-8 RFC-4180 CSV rows carrying canonical columns (`rel_path`, `status`, `phase`, `left_size`, `right_size`, `left_mtime`, `right_mtime`, `left_kind`, `right_kind`, `is_binary_hint`, `error`) and neutralize spreadsheet formula triggers (`=`, `+`, `-`, `@`, tab, CR, LF, including after leading whitespace) on all string cells by prefixing a single quote.
- **Pass threshold:** 5/5 header schema, round-trip CSV parsing, formula-trigger and leading-whitespace neutralization, scope filtering, and clean-cell preservation cases
- **Negative control:** a mutant that writes raw formula-prefixed filenames into CSV cells without formula-injection neutralization

### R-CMPE-004 Git-apply-compatible Unified patch export

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `unified_diff`, the system shall generate `git apply`-compatible unified patch headers (`--- a/<rel_path>` and `+++ b/<rel_path>`, with `/dev/null` for one-sided text files) and valid `@@` hunks for changed text files, emit header notices skipping binary or oversized files without crashing, and sanitize CR, LF, NUL, and tab characters in header paths.
- **Pass threshold:** 5/5 multi-file unified patch format, one-sided `/dev/null` patch, single-file diff patch, binary-file skip notice, and hostile-filename sanitization cases
- **Negative control:** a mutant that omits unified patch file headers or crashes on binary files during unified patch export

### R-CMPE-005 Atomic temp-file write and symlink, special-file, and device-name refusal

- **Story:** US-15
- **Statement:** When writing any exported compare report to a destination path, the system shall refuse empty, NUL-containing, trailing-separator, directory, symbolic-link, non-regular special-file, or Windows reserved device-name destinations without modifying the target, write full UTF-8 bytes to a sibling temporary file with clean error cleanup, and commit via atomic replace returning exact written byte count and absolute path.
- **Pass threshold:** 6/6 atomic write success, bare relative path, symlink refusal without prior resolve, directory and trailing-slash refusal, special-file refusal, and temp-file cleanup on write error cases
- **Negative control:** a mutant that overwrites a symbolic-link target or writes directly to the destination file without atomic replace

### R-CMPE-006 Scope selection, inline-diff byte budget, and deterministic sanitized export naming

- **Story:** US-15
- **Statement:** When exporting a folder comparison with scope `diff_only` (all non-`same` rows) or `all` and optional inline diffs, the system shall export only rows matching the selected scope, cap embedded inline diffs at the configured per-file and total rendered UTF-8 byte budgets, and produce a sanitized deterministic default filename sanitizing roots and timestamp without path traversal or reserved device names.
- **Pass threshold:** 5/5 diff-only versus all scope, total inline budget cap, root and timestamp traversal sanitization, empty-root fallback, and format extension mapping cases
- **Negative control:** a mutant that ignores `diff_only` scope or embeds inline diffs past the configured total inline byte budget or leaves traversal characters in the suggested filename

### R-CMPE-007 Invalid export format, scope, dual-source, and budget rejection

- **Story:** US-15
- **Statement:** If export is invoked with an unknown format, unknown scope, invalid inline budget, invalid nested diff options, missing source compare result, or both folder and file results supplied simultaneously, then the system shall return a structured error outcome without creating or modifying any file on disk and without raising an unhandled exception.
- **Pass threshold:** 6/6 unknown format, unknown scope, negative and bool budget, missing source, dual-source rejection, and zero disk writes on rejection cases
- **Negative control:** a mutant that accepts an unknown export format or dual source without returning a structured error outcome

### R-CMPU-001 Smart compare launch from Dual Split, two marked items, or picker modal

- **Story:** US-14
- **Statement:** When the operator invokes compare via the `C` shortcut or command palette with no modal or text input focused, the system shall launch folder comparison automatically for two marked folders or active Dual Split folders, launch direct file comparison automatically for two marked files, or open the compare path picker modal pre-filled with the active folder.
- **Pass threshold:** 4/4 two-marked-folders, two-marked-files, Dual Split auto-pair, and picker-fallback cases
- **Negative control:** a mutant that always opens the picker modal and ignores active Dual Split folders and two marked items

### R-CMPU-002 Compare launch guards and picker modal hostile-path validation

- **Story:** US-14
- **Statement:** If the operator invokes the `C` shortcut with a modal or text input focused, or submits empty, missing, NUL-containing, or mismatched file-versus-folder paths in the compare path picker modal, then the system shall block compare launch and display a sanitized inline validation error without modifying files or crashing.
- **Pass threshold:** 5/5 modal guard, input-focus guard, missing path, NUL path, and file-versus-folder mismatch cases
- **Negative control:** a mutant that launches compare while a text input is focused or accepts mismatched file-and-folder paths in the picker

### R-CMPU-003 Progressive background folder comparison with cancellation and generation guard

- **Story:** US-14
- **Statement:** When folder comparison starts, changes mode, or refreshes in the compare workbench, the system shall execute folder scanning off the UI thread with live progress updates, discard stale worker results from superseded generations, and cancel active workers cooperatively on `Esc`, re-run, or screen unmount without leaking background threads.
- **Pass threshold:** 4/4 progressive completion, mid-scan `Esc` cancellation, stale-generation discard, and unmount cleanup cases
- **Negative control:** a mutant that accepts stale generation worker results or ignores the cancellation event on `Esc`

### R-CMPU-004 Option A symmetric folder table, responsive column tucking, and escape sanitization

- **Story:** US-14
- **Statement:** When rendering folder comparison results in the compare workbench, the system shall display the Option A symmetric `Left | Status | Right` table with status badges, sizes, and modified dates on wide desktop viewports (`>= 140` columns), automatically tuck modified dates on narrower laptop viewports (`<= 120` columns) with zero line wrapping or horizontal overflow, and sanitize all displayed filenames and error messages against terminal escape sequences.
- **Pass threshold:** 4/4 wide 150x44 layout, laptop 120x34 column tucking, zero-overflow cell bounds, and ANSI/OSC filename sanitization cases
- **Negative control:** a mutant that keeps modified dates uncompressed at narrow width causing overflow or emits raw ANSI escape sequences in table rows

### R-CMPU-005 Folder status filter chips, inline path filter, mode cycling, and re-compare

- **Story:** US-14
- **Statement:** When the operator activates a status filter key (`1` All, `2` Diff, `3` Left, `4` Right, `5` Same, `6` Links/Errors) or clickable header filter chip, types in the `/` inline path filter, cycles compare mode (`m`), or refreshes (`r`), the system shall update visible folder rows deterministically without re-reading disk for filter changes, suppress single-key navigation shortcuts during inline filter text entry, and clamp cursor bounds cleanly on empty matches.
- **Pass threshold:** 6/6 status filter keys, header chip click, `/` substring filter, input-focus shortcut suppression, `m` mode cycle, and empty-filter cursor safety cases
- **Negative control:** a mutant that ignores the active status filter or fires single-key shortcuts while typing inside the inline filter input

### R-CMPU-006 Option A Side-by-Side and Unified text diff with viewport-lazy intra-line highlights

- **Story:** US-14
- **Statement:** When the operator opens a compared text file pair from the folder table or direct two-file launch, the system shall run text diff off the UI thread, render Option A full-width Side-by-Side rows with `u` Unified toggle and `w`/`i`/`l` (whitespace, case, EOL) re-diff toggles, compute intra-line highlight spans lazily strictly for visible viewport rows, and return to the folder table on `Esc` or dismiss on direct two-file launch.
- **Pass threshold:** 6/6 side-by-side render, `u` unified toggle, `w`/`i`/`l` option toggles, viewport-lazy span cap on large file, folder drill-back `Esc`, and direct-file dismiss cases
- **Negative control:** a mutant that computes intra-line spans eagerly for every row of a multi-thousand-line file or ignores the `u` unified toggle

### R-CMPU-007 Bounded 64 KB Binary Hex Diff view, automatic binary routing, and offset paging

- **Story:** US-14
- **Statement:** When a compared file pair classifies as binary or oversized or the operator toggles Hex Diff (`h`), the system shall render a bounded 64 KB 16-byte-aligned Hex Diff view showing offset, left and right hex bytes, per-byte diff highlights, and printable ASCII projections with `PgUp` and `PgDn` window paging without reading the full file into memory.
- **Pass threshold:** 5/5 automatic binary routing, automatic oversized routing, manual `h` toggle, 64 KB window paging, and per-byte diff highlight cases
- **Negative control:** a mutant that fails to switch binary files to Hex Diff or breaks 64 KB window paging offsets

### R-CMPU-008 Hunk navigation and cancellable binary diff offset jumping

- **Story:** US-14
- **Statement:** When the operator presses `]` or `[` in text File Diff or Binary Hex Diff mode, the system shall jump to the next or previous text hunk start row or 16-byte aligned differing binary offset via a cancellable chunked scan, scroll the target row into view, and display a non-crashing boundary notice on zero hunks or identical remaining bytes.
- **Pass threshold:** 5/5 text next/prev hunk jump, zero-hunk safety, binary forward jump, binary backward exclusive jump, and identical-tail boundary notice cases
- **Negative control:** a mutant that fails to advance the viewport on `]` or raises an index error on a zero-hunk file

### R-CMPU-009 Reviewed folder-level Left-to-Right and Right-to-Left safe copy

- **Story:** US-14
- **Statement:** When the operator triggers folder-level copy (`>` left-to-right or `<` right-to-left) on a regular file or directory row, the system shall present an explicit pre-flight review dialog showing source, destination, collision status, and transfer policy without creating directories before commit, refuse symbolic links, symlink destination targets, error rows, type mismatches, and missing-source rows with a status notice, execute atomic non-symlink-following file copy on commit, and trigger re-compare on committed writes.
- **Pass threshold:** 6/6 L-to-R copy review commit, R-to-L copy review commit, cancel writes zero bytes or dirs, collision policy handling, symlink source and destination refusal, and missing-source refusal cases
- **Negative control:** a mutant that copies files immediately without pre-flight confirmation or overwrites a symbolic-link target during folder copy

### R-CMPU-010 Confirmed single-hunk copy in File Diff mode

- **Story:** US-14
- **Statement:** When the operator triggers single-hunk copy (`>` left-to-right or `<` right-to-left) on a hunk in text File Diff mode, the system shall require explicit confirmation before executing atomic single-hunk splice, re-diff immediately and mark the session modified on success, and surface stale-edit or symlink refusal errors cleanly without modifying either file.
- **Pass threshold:** 5/5 L-to-R confirmed hunk splice, R-to-L confirmed hunk splice, cancel writes zero bytes, stale-edit refusal error, and non-text/zero-hunk refusal cases
- **Negative control:** a mutant that applies hunk copy without confirmation or ignores stale-edit refusal errors

### R-CMPU-011 Export Report modal entrypoints across folder and file diff views

- **Story:** US-15
- **Statement:** When the operator presses `E` or `Ctrl+E` or left-clicks the compare header `[E Export]` chip from a loaded folder comparison or file diff with no text input focused, the system shall open the Option A centered Export Report modal bound to the active comparison result, and display a non-blocking notice during an active scan without opening a partial export.
- **Pass threshold:** 5/5 `E` key in folder view, `Ctrl+E` key in file diff view, clickable header `[E Export]` chip, text-input guard, and active-scan busy guard cases
- **Negative control:** a mutant that ignores the header `[E Export]` chip click or opens the export modal during an incomplete scan

### R-CMPU-012 Centered Export Report modal format, scope, inline-diff, and clipboard path copy

- **Story:** US-15
- **Statement:** When the Option A centered Export Report modal is open, the system shall allow choosing `HTML`, `Markdown`, `CSV` (folder comparisons only), or `Unified .diff`, toggling `diff_only` versus `all` scope and inline diff embedding, auto-suggesting a sanitized output filename whose extension updates with the selected format, and writing the report atomically off the UI thread on `Enter` or exporting and copying the output path to clipboard on `y`.
- **Pass threshold:** 6/6 all 4 formats from folder compare, CSV disabled notice in single-file mode, scope and inline toggles, extension auto-tracking, atomic `Enter` export, and `y` export-plus-clipboard copy cases
- **Negative control:** a mutant that writes the wrong format or leaves the previous format extension stale after switching formats in the export modal

### R-CMPU-013 Hostile export destination refusal inside Export Report modal

- **Story:** US-15
- **Statement:** If the operator submits an export destination pointing to a symbolic link, existing directory, missing parent directory, reserved device name, or empty path inside the Export Report modal, then the system shall keep the modal open, display the sanitized refusal error inline, and leave any existing file or symlink target untouched.
- **Pass threshold:** 5/5 symlink refusal, directory refusal, missing-parent refusal, empty-path refusal, and target-untouched invariant cases
- **Negative control:** a mutant that dismisses the modal silently on export failure or overwrites a symbolic-link target from the export modal

### R-CMPU-014 Non-intrusive shell discoverability cues and post-edit active-pane rescan

- **Story:** US-14
- **Statement:** When two items are marked in the main workbench, the command palette is queried, or the compare workbench closes after committed file or hunk writes, the system shall surface the `C` Compare shortcut cue without overflowing the key legend bar or altering existing top-bar action chip counts, and trigger an active-pane rescan to reflect committed writes.
- **Pass threshold:** 4/4 two-marked `C Cmp` legend cue with zero overflow, command palette entry, top-bar 2-chip preservation, and post-modify rescan trigger cases
- **Negative control:** a mutant that skips the active-pane rescan after modified compare exit or overflows the key legend bar with the compare cue

## S8 — Plugin Seam & Plugin UI Integration (21 requirements)

### R-PLG-001 Versioned plugin contract and immutable registry metadata

- **Story:** US-16
- **Statement:** The system shall define a versioned plugin contract at exact integer API version 1 with normalized immutable plugin metadata holding a strict slug identifier without trailing newlines, a non-blank sanitized display label falling back to the identifier, and a bounded allowlisted lowercase dot-prefixed extension list rejecting bare string inputs.
- **Pass threshold:** 6/6 exact integer API version, slug regex without trailing newline, blank label fallback, bare-string extension rejection, allowlist normalization, and immutable metadata cases
- **Negative control:** a mutant that sets the expected plugin API version constant to 2 instead of 1

### R-PLG-002 Explicit plugin kill switch via CLI flag or environment variable

- **Story:** US-16
- **Statement:** When plugin loading is disabled by the command-line no-plugins flag or a truthy disable environment variable, the system shall return a disabled empty registry without invoking entry-point discovery or importing any external plugin module.
- **Pass threshold:** 5/5 CLI flag, env truthy values, env falsy passthrough, zero entry-point calls, and disabled flag cases
- **Negative control:** a mutant that still invokes entry-point discovery when the disable environment variable is set to 1

### R-PLG-003 Deterministic entry-point discovery and factory or class loading

- **Story:** US-16
- **Statement:** When plugin discovery runs with plugins enabled, the system shall query the folio plugins entry-point group deterministically sorted by entry-point name and value, always instantiate class objects and callable factories, accept pre-built instances, and return all valid plugins in deterministic order.
- **Pass threshold:** 5/5 deterministic name-and-value sort order, class instantiation, callable factory instantiation, pre-built callable instance acceptance, and empty-group discovery cases
- **Negative control:** a mutant that skips instantiating plugin class objects or drops valid factory-created plugins

### R-PLG-004 API version, required method, identifier, class, and duplicate rejection

- **Story:** US-16
- **Statement:** If a discovered plugin candidate is an uninstantiated class, declares a boolean, float, or incompatible API version, omits a required callable hook, supplies a non-string label or invalid identifier, or duplicates an already loaded identifier, then the system shall reject that candidate with a warning diagnostic naming the sanitized entry point and reason and continue loading valid plugins.
- **Pass threshold:** 7/7 uninstantiated class, bool/float/wrong API version, missing hook, non-string label, trailing-newline invalid slug id, duplicate id first-wins, and sibling preservation cases
- **Negative control:** a mutant that accepts boolean True or API version 99 or overwrites the first plugin on duplicate id

### R-PLG-005 Fault isolation during discovery and full CWE-150 escape sanitization

- **Story:** US-16
- **Statement:** If entry-point enumeration, attribute reading, module import, plugin factory execution, or string conversion raises an Exception or supplies hostile OSC, DCS, APC, CSI, control, or Unicode bidi characters in metadata or error text, then the system shall isolate the failure as an error diagnostic without catching BaseException, strip all hostile escapes from labels, entry points, and diagnostics, and preserve healthy plugins.
- **Pass threshold:** 6/6 enumeration crash, import/factory/property crash, bad-str fallback, full CWE-150 and bidi stripping, BaseException passthrough, and healthy-sibling isolation cases
- **Negative control:** a mutant that leaves raw DCS, APC, or OSC-52 sequences unstripped in plugin labels or diagnostic messages

### R-PLG-006 Deterministic path matching with invalid-path, non-path, and remote-path guards

- **Story:** US-16
- **Statement:** If a path supplied for plugin lookup is not a string or path-like object, is empty or whitespace-only, contains a NUL byte, or targets a remote network share without remote matching explicitly enabled, then the system shall return no matching plugin without invoking any plugin matcher.
- **Pass threshold:** 6/6 non-path int/None rejection, empty path, whitespace path, NUL path, UNC network path skip, and explicit allow-remote opt-in cases
- **Negative control:** a mutant that invokes plugin matchers on a UNC network path when remote matching is disabled

### R-PLG-007 Fault-isolated plugin path matching with strict boolean enforcement

- **Story:** US-16
- **Statement:** When resolving a local path against loaded plugins, the system shall evaluate matchers in deterministic registry order, require a strict boolean return value with a warning diagnostic on non-boolean results and an error diagnostic on raised Exceptions without stopping lookup, and return the first plugin returning True.
- **Pass threshold:** 5/5 first-match priority, throwing-matcher skip with error diagnostic, non-bool return warning skip, non-matching fallback, and multi-match listing cases
- **Negative control:** a mutant that aborts plugin lookup on the first raising matcher or treats a non-empty error string from a matcher as a match

### R-PLG-008 Guarded Dossier preview dispatch with read-only palette protection and clamped bounds

- **Story:** US-16
- **Statement:** When rendering a plugin Dossier preview for a valid local path, the system shall clamp width to at least 20 columns and line limit to at least 1, pass a read-only string-coerced palette mapping so plugins cannot mutate host theme tokens, silently return no renderable and no error on invalid or remote paths, and tag valid renderables with plugin metadata.
- **Pass threshold:** 5/5 read-only palette mutation refusal, narrow-width and non-positive max-lines clamp, invalid/remote silent None fallback, valid renderable return, and None plugin cancel cases
- **Negative control:** a mutant that passes the mutable host palette dict directly so a plugin can overwrite host palette keys

### R-PLG-009 Dossier preview eager bounded rendering, escape and action stripping, and fault isolation

- **Story:** US-16
- **Statement:** If a plugin Dossier renderer raises an Exception, returns a class or non-renderable object, returns raw markup strings or renderables carrying terminal control segments, hyperlink escapes, click-action metadata, or paint-time errors, or exceeds the line or segment cap, then the system shall catch faults as sanitized diagnostics, keep raw string brackets literal with zero markup spans, eagerly materialize Rich renderables stripping control segments, links, click metadata, and CWE-150 escapes, and truncate cleanly within the line cap.
- **Pass threshold:** 7/7 renderer/paint-time crash fallback, class/non-renderable rejection, literal bracket string with zero spans, Style link and click-meta stripping, Table/Text OSC-52 stripping, infinite-generator segment bound, and strict line-cap truncation cases
- **Negative control:** a mutant that preserves Style link or click-action metadata on rendered Dossier Text or fails to truncate lines above the line cap

### R-PLG-010 Guarded full-screen inspector launch with read-only palette and Screen validation

- **Story:** US-16
- **Statement:** When launching a plugin screen for a valid local path, the system shall pass a read-only string-coerced palette mapping, verify that any non-None return value is a Textual Screen instance and not a class, and return the screen result for the host to push.
- **Pass threshold:** 4/4 valid Screen and ModalScreen return, None clean cancel, read-only palette enforcement, and Screen-class rejection cases
- **Negative control:** a mutant that accepts an arbitrary non-Screen object or uninstantiated Screen class returned from the screen opener hook

### R-PLG-011 Screen launch fault isolation, path refusal diagnostics, and sanitized error reporting

- **Story:** US-16
- **Statement:** If a screen launch receives an invalid, non-path, or blocked remote path, or a plugin screen opener raises an Exception or returns a non-Screen object, then the system shall return no screen and record a sanitized diagnostic with warning severity for refusals or invalid returns and error severity for raised Exceptions without catching BaseException.
- **Pass threshold:** 5/5 invalid/remote path warning diagnostic, non-Screen warning diagnostic, Exception error diagnostic, control-escape sanitization in error text, and BaseException passthrough cases
- **Negative control:** a mutant that lets an Exception from the screen opener propagate unhandled out of the dispatch helper

### R-PLGU-001 Startup plugin discovery and diagnostic logging

- **Story:** US-17
- **Statement:** When the application starts with plugins enabled, the system shall discover external plugins into the active registry, emit each sanitized startup diagnostic to the event log with matching severity, and log a sanitized loaded plugin summary only for non-empty registries so zero-plugin startup remains quiet.
- **Pass threshold:** 4/4 zero-plugin quiet startup, loaded plugin summary log, startup warning and error diagnostic logging, and test-injected registry passthrough cases
- **Negative control:** a mutant that skips startup plugin discovery and leaves the active registry always empty

### R-PLGU-002 Command-line and environment disable switches at startup

- **Story:** US-17
- **Statement:** When the application starts with the command-line no-plugins flag or a truthy plugin disable environment variable, the system shall bypass entry-point discovery, keep the active registry disabled and empty, and record a disabled plugin notice in the event log.
- **Pass threshold:** 4/4 CLI no-plugins flag parsing, app constructor no-plugins propagation, environment disable propagation, and zero entry-point invocation cases
- **Negative control:** a mutant that ignores the command-line no-plugins flag and still runs plugin discovery

### R-PLGU-003 Compact plugin Dossier preview with badge and clickable inspect chip

- **Story:** US-17
- **Statement:** When a regular non-symlink local file matching a loaded plugin is inspected outside active text or binary content-match excerpt mode, the system shall render the sanitized plugin preview inside the Dossier below the file header with a cell-width-bounded plugin badge and a clickable inspect chip across Workbench, Explorer, and Dual Pane B views, invalidating cached renders on palette switch, resize, or forced rescan.
- **Pass threshold:** 6/6 Workbench plugin preview, Explorer async plugin preview without cross-thread cache mutation, Dual Pane B plugin preview, palette-switch and resize cache invalidation, text and binary content-match excerpt priority, and CJK wide-label header alignment cases
- **Negative control:** a mutant that bypasses plugin Dossier rendering and always displays only the built-in preview

### R-PLGU-004 Dossier fallback on plugin cancellation, error, or unsafe path

- **Story:** US-17
- **Statement:** If a plugin Dossier renderer returns no renderable or fails, or the highlighted target is a directory, symlink verified via local lstat, non-regular special file, denied or offline entry, or remote network path checked prior to local stat, then the system shall fall back cleanly to the built-in preview without crashing and log any sanitized plugin diagnostic to the event log without per-refresh spam.
- **Pass threshold:** 7/7 None-return fallback, renderer exception fallback with diagnostic log, directory skip, symlink and Explorer finder symlink lstat skip, non-regular file skip, remote network path zero-stat skip, and deduplicated diagnostic logging cases
- **Negative control:** a mutant that invokes plugin Dossier rendering on a symlink or non-regular file instead of falling back to built-in preview

### R-PLGU-005 Full-screen plugin inspector launch and post-dismiss rescan

- **Story:** US-17
- **Statement:** When the operator activates the inspect shortcut or clicks the Dossier inspect chip including across wrapped or wide-character headers on a matching regular local file, the system shall open the plugin screen with the read-only host palette, push it onto the screen stack, and safely trigger a forced folder rescan after dismissal reporting modifications.
- **Pass threshold:** 6/6 shortcut launch in Workbench, shortcut launch in Explorer and Pane B, wrapped and CJK Dossier chip click launch, unmodified dismiss without rescan, modified dismiss triggering rescan, and hostile dismiss payload isolation cases
- **Negative control:** a mutant that discards the returned plugin screen instead of pushing it onto the application screen stack

### R-PLGU-006 Modal, active secondary screen, and text-input suppression of the inspect shortcut

- **Story:** US-17
- **Statement:** While a modal dialog, pushed secondary screen, or text input has focus, the system shall suppress the raw inspect shortcut without interrupting typing, modal navigation, or pushing duplicate full-screen plugin views.
- **Pass threshold:** 4/4 filter input suppression, open modal suppression, pushed non-modal plugin screen re-entrancy suppression, and normal tree focus restoration cases
- **Negative control:** a mutant that omits the secondary-screen and input focus guard on the inspect shortcut action

### R-PLGU-007 Fault-isolated inspect launch refusals and screen push errors

- **Story:** US-17
- **Statement:** If an inspect launch targets a directory, symlink verified via local lstat, non-regular special file, or remote path, finds plugins disabled or unmatched, or receives a failed, non-screen, or unpushable result from the plugin opener, then the system shall keep the workbench responsive without pushing a screen and log a sanitized status or diagnostic message to the event log.
- **Pass threshold:** 8/8 disabled notice, empty-registry notice, unmatched-file notice with sanitized basename, directory and lstat symlink refusal, non-regular file refusal, remote-path warning, non-screen and opener exception isolation, and synchronous push-screen exception isolation cases
- **Negative control:** a mutant that allows an exception raised during screen launch or push to propagate unhandled

### R-PLGU-008 Command palette plugin inspect discovery with safe literal markup escaping

- **Story:** US-17
- **Statement:** When the operator opens the command palette, the system shall list an inspect command for every loaded plugin matching the active regular local file alongside a general plugin inspect entry using sanitized literal non-markup titles and escaped help text so brackets in plugin labels or filenames never inject actions or raise markup errors, allowing explicit palette launch even from a previously focused text input.
- **Pass threshold:** 5/5 matching-file multi-plugin entries, general inspect entry with zero plugins and disabled status cue, hostile markup and click-action bracket escaping without MarkupError, symlink and non-regular target omission, and explicit palette launch from focused text input cases
- **Negative control:** a mutant that omits matching plugin entries from the command palette provider or passes unescaped markup text to palette hits

### R-PLGU-009 Quick dock status line, contextual key legend chip, and top bar invariant

- **Story:** US-17
- **Statement:** When plugins are loaded or explicitly disabled, the system shall render a height-budgeted compact plugin status line inside the quick dock that never overflows even at ultra-compact dock heights, keep the active plugin match synchronized across Explorer, Workbench, and Pane B focus transitions so the key legend bar surfaces the inspect chip reliably at standard and wide widths, and keep the top bar action chip layout unchanged.
- **Pass threshold:** 6/6 zero-plugin dock silence, loaded-plugin dock line within height budget including ultra-compact height, disabled-plugin dock line, fresh Explorer 120x34 and focus-transition match sync, contextual key legend inspect chip visible at 104, 120, and 145 columns, and top bar exact two-chip invariant cases
- **Negative control:** a mutant that omits the loaded-plugin status line from the quick dock when plugins are installed

### R-PLGU-010 Keymap help modal plugin inspect entry

- **Story:** US-17
- **Statement:** The system shall list the inspect shortcut mapped to the live plugin inspect action inside the keymap help modal without exceeding the two-column modal layout bounds.
- **Pass threshold:** 3/3 keymap section entry presence, live action method resolution, and rendered help modal display cases
- **Negative control:** a mutant that removes the inspect shortcut entry from the keymap help sections table

## S9 — Keymap Help & Drift Guard (2 requirements)

### R-HLP-001 Complete Help modal keymap covering all live bindings

- **Story:** US-20
- **Statement:** The system shall document every live non-digit application keybinding including regex search (`Alt+R`), extension filter (`Alt+E`), match navigation (`F3`/`Shift+F3`), Bash shell controls (`Alt+B`, `Alt+Y`, `Alt+!`), Explorer secondary sort (`O`), refresh (`r`/`F5`/`Ctrl+R`), clipboard (`c`/`Ctrl+C`, `m`/`Ctrl+X`, `v`/`Ctrl+V`), and Visual Range (`V`/`Ctrl+A`) inside the keymap help modal using labels within the 10-cell key column budget, right column height less than or equal to left column height, and keyboard vertical scrolling including `PgUp` and `PgDn`.
- **Pass threshold:** 7/7 missing-v2x-bindings-present, clipboard-and-shift-v-bindings-present, key-labels-within-10-cell-width, right-col-le-left-col-invariant, help-modal-renders-120x34-and-150x44, help-modal-renders-narrow-80x24, and pageup-pagedown-scroll-supported cases
- **Negative control:** a mutant that removes `toggle_search_regex`, `paste_op`, or `open_fullscreen_bash` from the keymap help sections

### R-HLP-002 Automated keymap drift audit against live application bindings

- **Story:** US-20
- **Statement:** The system shall provide a deterministic keymap coverage audit using deferred default-owner imports that reports every undocumented non-digit application binding action, every dangling alias whose target action is absent from primary keymap rows, and every phantom keymap action lacking a live callable handler on the application or its interactive panes, returning zero undocumented and zero phantom actions for the shipped keymap.
- **Pass threshold:** 5/5 shipped-keymap-zero-undocumented, shipped-keymap-zero-phantom, synthetic-extra-binding-detected-undocumented, synthetic-phantom-entry-detected, and dangling-alias-detected-and-not-covering-binding cases
- **Negative control:** a mutant that ignores undocumented actions or allows a dangling alias to cover a live binding in the keymap coverage audit

## Requirement ID Remediation Note

During canon consolidation, the 9 requirements originally added under duplicate `R-EXP-001..009` ids (which collided with existing S2 Explorer `R-EXP-001..011`) were re-numbered cleanly without changing any requirement statement, pass threshold, or negative control:

| Subsystem | Prior duplicate | Canonical ID |
|---|---|---|
| S1 — Cloud Reparse & Preview Safety | `R-EXP-001` | `R-CLD-010` |
| S1 — Cloud Reparse & Preview Safety | `R-EXP-002` | `R-CLD-011` |
| S1 — Cloud Reparse & Preview Safety | `R-EXP-003` | `R-CLD-012` |
| S1 — Cloud Reparse & Preview Safety | `R-EXP-004` | `R-CLD-013` |
| S2 — Expanded Tree State | `R-EXP-005` | `R-FOLD-001` |
| S2 — Expanded Tree State | `R-EXP-006` | `R-FOLD-002` |
| S2 — Expanded Tree State | `R-EXP-007` | `R-FOLD-003` |
| S2 — Expanded Tree State | `R-EXP-008` | `R-FOLD-004` |
| S2 — Expanded Tree State | `R-EXP-009` | `R-FOLD-005` |
