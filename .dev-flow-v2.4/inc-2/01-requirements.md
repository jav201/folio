# Requirements, folio v2.4, increment 2

## User stories

**US-18.** As a Windows operator working with Microsoft OneDrive and SharePoint synced folders, I want cloud-synced folders to open, preview, compare-target, and extract safely without triggering unwanted cloud downloads or appearing as unavailable links, so that I can work on SharePoint mirrors reliably.

**US-21.** As an operator navigating multiple directories in the Workbench tree, I want expanded folders to stay expanded when switching roots, stepping into child or parent folders, toggling Explorer and Workbench, or rescanning, so that I do not have to re-expand the same folder hierarchy repeatedly.

## Requirements

### R-EXP-001 Cloud-safe file preview and non-hydrating placeholder guard

- **Story:** US-18
- **Statement:** When reading a file preview, the system shall check link reparse classification before opening, return a non-hydrating cloud preview result with zero file open calls for unhydrated cloud placeholder files, retry extended-length local drive stat or open once via the guarded unprefixed path on non-denied operating-system errors, and preview hydrated cloud-tagged files normally.
- **Pass threshold:** 7/7 unhydrated-cloud-zero-open, hydrated-cloud-file-previewed, junction-and-untagged-reparse-blocked, extended-lstat-fallback, extended-open-fallback, denied-winerror-no-retry, and invalid-path-error cases
- **Negative control:** a mutant that opens an unhydrated cloud placeholder file for byte reading instead of returning a cloud preview

### R-EXP-002 Non-alert cloud placeholder rendering in Dossier

- **Story:** US-18
- **Statement:** When rendering a cloud placeholder file preview inside the Dossier inspector, the system shall display the cloud-only status message using a non-alert informational style distinct from error alert styling and avoid showing an unavailable alert banner.
- **Pass threshold:** 3/3 cloud-note-rendered, non-alert-style-applied, and error-still-alert-style cases
- **Negative control:** a mutant that renders cloud placeholder previews with the alert error color or omits the cloud preview note

### R-EXP-003 Cloud-safe archive extraction containment

- **Story:** US-18
- **Statement:** When validating archive extraction member paths against traversal and link escapes, the system shall permit existing directories and files carrying Microsoft cloud reparse tags inside the destination boundary and reject symbolic links, NTFS junctions, untagged reparse points, and malformed stat entries.
- **Pass threshold:** 6/6 cloud-dir-member-allowed, onedrive-dir-member-allowed, symlink-rejected, junction-tag-rejected, untagged-reparse-rejected, and dotdot-traversal-rejected cases
- **Negative control:** a mutant that rejects every member path carrying any non-zero reparse tag including Microsoft cloud tags

### R-EXP-004 Cloud-safe fast scan, compare-target, and plugin-target classification

- **Story:** US-18
- **Statement:** When running a fast single-directory refresh or classifying compare targets and local plugin file targets, the system shall treat Microsoft cloud reparse directories and hydrated regular files as normal directories or files, retry guarded extended-length local drive opens once on non-denied operating-system errors, fail closed on unrecovered entry stat errors, and reject symbolic links, junctions, and untagged reparse points.
- **Pass threshold:** 8/8 fast-scan-cloud-dir, fast-scan-extended-open-fallback, fast-scan-unrecovered-stat-fail-closed, fast-scan-untagged-reparse-link, compare-target-cloud-folder-and-file, compare-target-junction-and-untagged-none, plugin-probe-hydrated-cloud-ok, and plugin-probe-junction-and-untagged-link cases
- **Negative control:** a mutant that classifies a cloud reparse folder as a link in fast single-directory refresh or returns none for a cloud folder in compare-target classification

### R-EXP-005 Bounded per-root expanded folder preservation across root switches

- **Story:** US-21
- **Statement:** When switching the Workbench root folder to another directory and returning to a previously visited root, the system shall save the departing root's expanded folder set in a bounded per-root cache capped at 64 roots and 512 keys per root and restore the returning root's expanded folders with the active root expanded.
- **Pass threshold:** 5/5 switch-a-to-b-and-back-restores, root-always-expanded, lru-64-root-eviction, 512-key-per-root-cap, and reload-same-root-preserves cases
- **Negative control:** a mutant that unconditionally resets the expanded set to only the root key on every folder load

### R-EXP-006 Ancestor and descendant expanded subtree continuity

- **Story:** US-21
- **Statement:** When switching the Workbench root to a descendant subfolder or back to an ancestor folder, the system shall carry forward expanded descendants of the target root via boundary-safe path containment and let explicit collapses made inside the departing child subtree override older cached expanded keys for that subtree.
- **Pass threshold:** 4/4 step-down-keeps-expanded-descendants, step-up-keeps-child-and-grandchild-expanded, collapse-in-child-overrides-parent-cache, and sibling-subtrees-in-parent-still-restored cases
- **Negative control:** a mutant that drops departing expanded descendants on parent or child root transitions or re-expands a folder explicitly collapsed in the child root

### R-EXP-007 Expanded state preservation across Explorer toggles and rescans

- **Story:** US-21
- **Statement:** When toggling between Workbench and Explorer views, opening a folder from Explorer into Workbench, or executing a Workbench rescan, the system shall preserve saved and active expanded folder keys across incremental directory updates and expand ancestor directories of any pending selected target on scan completion.
- **Pass threshold:** 4/4 workbench-explorer-workbench-roundtrip, explorer-open-in-workbench-restores-saved, rescan-keeps-expanded-mid-scan-and-after, and pending-select-expands-ancestors cases
- **Negative control:** a mutant that clears expanded folder keys during rescan or Explorer-to-Workbench transitions

### R-EXP-008 Post-scan pruning of vanished expanded folders

- **Story:** US-21
- **Statement:** When a non-cancelled Workbench scan finishes, the system shall prune keys from the active expanded set that no longer match existing folder nodes in the scanned tree, keep the active root key present, synchronize the per-root cache, and skip pruning during mid-scan directory updates or cancelled scans.
- **Pass threshold:** 4/4 vanished-folder-pruned-on-finish, existing-folders-and-root-kept, mid-scan-partial-update-never-prunes, and cancelled-scan-never-prunes cases
- **Negative control:** a mutant that prunes expanded keys during mid-scan directory updates before child directories finish scanning or never prunes deleted folders on scan completion

### R-EXP-009 Boundary-safe expanded-key containment against sibling prefixes and cross-drive paths

- **Story:** US-21
- **Statement:** If saved or departing expanded folder keys contain sibling prefix lookalikes, empty or malformed values, or paths on a different drive root where common-path comparison raises a value error, then the system shall reject non-descendant and invalid keys cleanly without raising an exception or expanding unrelated sibling folders.
- **Pass threshold:** 4/4 sibling-prefix-not-matched, empty-and-nul-ignored, cross-drive-value-error-isolated, and case-normalized-descendant-matched cases
- **Negative control:** a mutant that uses raw string prefix matching instead of path-boundary containment so sibling prefix folders leak across roots

## Slice

| Function | File | Requirements |
|---|---|---|
| read_file_preview | src/folio/preview.py | R-EXP-001 |
| DossierInspector._append_preview_body | src/folio/widgets.py | R-EXP-002 |
| _is_safe_zip_member | src/folio/fileops.py | R-EXP-003 |
| _probe_local_regular_file | src/folio/app.py | R-EXP-004 |
| _classify_compare_target | src/folio/app.py | R-EXP-004 |
| FolioApp._fast_scan_single_dir | src/folio/app.py | R-EXP-004 |
| _is_descendant_path_key | src/folio/app.py | R-EXP-006, R-EXP-009 |
| FolioApp._save_expanded_state | src/folio/app.py | R-EXP-005, R-EXP-007 |
| FolioApp._restore_expanded_state | src/folio/app.py | R-EXP-005, R-EXP-006, R-EXP-009 |
| FolioApp._prune_expanded_for_current_root | src/folio/app.py | R-EXP-008 |
| FolioApp.load_folder | src/folio/app.py | R-EXP-005, R-EXP-006, R-EXP-007 |
| FolioApp.on_scan_message | src/folio/app.py | R-EXP-007, R-EXP-008 |
| FolioApp.action_toggle_view_mode | src/folio/app.py | R-EXP-007 |
