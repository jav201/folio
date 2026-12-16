# Requirements, folio v2.4, increment 2

## User stories

**US-18.** As a Windows operator working with Microsoft OneDrive and SharePoint synced folders, I want cloud-synced folders to open, preview, compare-target, and extract safely without triggering unwanted cloud downloads or appearing as unavailable links, so that I can work on SharePoint mirrors reliably.

**US-21.** As an operator navigating multiple directories in the Workbench tree, I want expanded folders to stay expanded when switching roots, stepping into child or parent folders, toggling Explorer and Workbench, or rescanning, so that I do not have to re-expand the same folder hierarchy repeatedly.

## Requirements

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

## Slice

| Function | File | Requirements |
|---|---|---|
| _read_zip_preview | src/folio/preview.py | R-CLD-010 |
| read_file_preview | src/folio/preview.py | R-CLD-010 |
| DossierInspector._append_preview_body | src/folio/widgets.py | R-CLD-011 |
| _is_safe_zip_member | src/folio/fileops.py | R-CLD-012 |
| plan_transfer | src/folio/fileops.py | R-CLD-012 |
| plan_zip | src/folio/fileops.py | R-CLD-012 |
| plan_extract | src/folio/fileops.py | R-CLD-012 |
| execute_extract | src/folio/fileops.py | R-CLD-012 |
| _probe_local_regular_file | src/folio/app.py | R-CLD-013 |
| _classify_compare_target | src/folio/app.py | R-CLD-013 |
| FolioApp._scan_single_dir_metadata | src/folio/app.py | R-CLD-013 |
| FolioApp.action_plugin_inspect | src/folio/app.py | R-CLD-013 |
| FolioApp._preview_for_path | src/folio/app.py | R-CLD-010 |
| FolioApp._spawn_explorer_preview_worker | src/folio/app.py | R-CLD-010 |
| _is_descendant_path_key | src/folio/app.py | R-FOLD-002, R-FOLD-005 |
| FolioApp._save_expanded_state | src/folio/app.py | R-FOLD-001, R-FOLD-003 |
| FolioApp._restore_expanded_state | src/folio/app.py | R-FOLD-001, R-FOLD-002, R-FOLD-005 |
| FolioApp._prune_expanded_for_current_root | src/folio/app.py | R-FOLD-004 |
| FolioApp.load_folder | src/folio/app.py | R-FOLD-001, R-FOLD-002, R-FOLD-003 |
| FolioApp.on_scan_message | src/folio/app.py | R-FOLD-003, R-FOLD-004 |
| FolioApp.action_toggle_explorer | src/folio/app.py | R-FOLD-003 |
