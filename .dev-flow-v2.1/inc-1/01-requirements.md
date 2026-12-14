# Requirements, folio v2.1, increment 1

## User stories

**US-10.** As a user creating a new directory from the current folder in Explorer, Workbench, or Dual Split Pane B, I want the new folder created in the active folder and immediately visible and selected without restarting the app, with an always-accessible clickable chip and keyboard shortcut, so that folder creation feels instant and reliable.

**US-11.** As a user whose folders change externally or from the built-in Bash drawer, I want both an always-accessible manual refresh control that works even during an active scan and non-blocking local filesystem auto-detection that quietly syncs visible views without hanging network drives, so that I never have to restart the app to see new folders or files.

## Requirements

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

## Slice

| Function | File | Requirements |
|---|---|---|
| is_watchable_local_dir | src/folio/fs_watch.py | R-WATCH-002, R-WATCH-003 |
| capture_dir_snapshot | src/folio/fs_watch.py | R-WATCH-001, R-WATCH-002, R-WATCH-003, R-WATCH-004 |
| capture_many_snapshots | src/folio/fs_watch.py | R-WATCH-001, R-WATCH-003, R-WATCH-005 |
| detect_changed_dirs | src/folio/fs_watch.py | R-WATCH-005 |
| TopBar.set_bar_content | src/folio/widgets.py | R-REF-002 |
| TopBar.on_click | src/folio/widgets.py | R-REF-002, R-DIR-004, R-REF-001 |
| KeyLegendBar.render | src/folio/widgets.py | R-REF-003 |
| MillerCurrentPane.render | src/folio/explorer_widgets.py | R-REF-003 |
| FolioApp.compose | src/folio/app.py | R-REF-002 |
| FolioApp.on_mount | src/folio/app.py | R-REF-004 |
| FolioApp.on_unmount | src/folio/app.py | R-REF-006 |
| FolioApp.on_app_focus | src/folio/app.py | R-REF-004 |
| FolioApp._render_top_bar | src/folio/app.py | R-REF-002 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-REF-002 |
| FolioApp._insert_workbench_created_entry | src/folio/app.py | R-DIR-002 |
| FolioApp.action_new_folder | src/folio/app.py | R-DIR-001, R-DIR-002, R-DIR-003, R-DIR-004, R-DIR-005 |
| FolioApp.action_rescan | src/folio/app.py | R-REF-001 |
| FolioApp._collect_watched_local_dirs | src/folio/app.py | R-REF-004 |
| FolioApp._dispatch_fs_watch_poll | src/folio/app.py | R-REF-004, R-REF-005 |
| FolioApp.on_fs_watch_change_message | src/folio/app.py | R-REF-004, R-REF-005 |
| FolioApp._apply_quiet_fs_changes | src/folio/app.py | R-REF-004, R-REF-005 |
| FolioApp._stop_fs_watch | src/folio/app.py | R-REF-006 |
| FolioApp.on_bash_finished_message | src/folio/app.py | R-REF-005 |
| FolioCommands._items | src/folio/app.py | R-DIR-004, R-REF-001 |
