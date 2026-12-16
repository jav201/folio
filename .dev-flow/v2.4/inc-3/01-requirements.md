# Requirements, folio v2.4, increment 3

## User stories

**US-19.** As an operator moving and copying files across folders, I want Copy (`c` / `Ctrl+C`) and Cut (`m` / `Ctrl+X`) to stage items into a live clipboard without opening a blocking dialog, and Paste (`v` / `Ctrl+V`) to copy or move them immediately into the active folder while prompting a review dialog only on collisions, low space, or blocked transfers, so that file operations feel instant and predictable.

**US-20.** As an operator pressing `?` to look up shortcuts, I want the keymap help modal to list every live application shortcut accurately including search, Bash drawer, clipboard, and navigation bindings, backed by an automated drift check, so that the help guide never goes stale again.

## Requirements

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

## Slice

| Function | File | Requirements |
|---|---|---|
| PasteFinishedMessage | src/folio/app.py | R-CLP-004 |
| FolioApp._is_bash_focused | src/folio/app.py | R-CLP-002 |
| FolioApp._clipboard_shortcut_blocked | src/folio/app.py | R-CLP-001, R-CLP-002 |
| FolioApp.on_key | src/folio/app.py | R-CLP-002 |
| FolioApp.on_unmount | src/folio/app.py | R-CLP-004 |
| FolioApp._collect_transfer_sources | src/folio/app.py | R-CLP-001 |
| FolioApp._active_paste_destination | src/folio/app.py | R-CLP-003 |
| FolioApp.clear_file_clipboard | src/folio/app.py | R-CLP-006 |
| FolioApp._stage_file_clipboard | src/folio/app.py | R-CLP-001 |
| FolioApp.action_copy_op | src/folio/app.py | R-CLP-001, R-CLP-002 |
| FolioApp.action_cut_op | src/folio/app.py | R-CLP-001, R-CLP-002 |
| FolioApp.action_move_op | src/folio/app.py | R-CLP-001, R-CLP-002 |
| FolioApp.action_paste_op | src/folio/app.py | R-CLP-002, R-CLP-003, R-CLP-004, R-CLP-005 |
| FolioApp.on_paste_finished_message | src/folio/app.py | R-CLP-004, R-CLP-005 |
| FolioApp.action_escape_back | src/folio/app.py | R-CLP-006 |
| FolioCommands._items | src/folio/app.py | R-CLP-002, R-CLP-006 |
| KeyLegendBar.render | src/folio/widgets.py | R-CLP-006, R-CLP-007 |
| DossierInspector._build_text | src/folio/widgets.py | R-CLP-006 |
| DossierInspector._build_explorer_text | src/folio/widgets.py | R-CLP-006 |
| FolioTree.action_toggle_visual | src/folio/widgets.py | R-CLP-007 |
| SecondaryFolderPane.action_toggle_visual | src/folio/widgets.py | R-CLP-007 |
| MillerCurrentPane.action_toggle_visual | src/folio/explorer_widgets.py | R-CLP-007 |
| ExplorerFilesFinderPane.action_toggle_visual | src/folio/explorer_widgets.py | R-CLP-007 |
| audit_keymap_coverage | src/folio/op_modals.py | R-HLP-002 |
| HelpModal._render_keymap | src/folio/op_modals.py | R-HLP-001 |
| HelpModal.action_page_down | src/folio/op_modals.py | R-HLP-001 |
| HelpModal.action_page_up | src/folio/op_modals.py | R-HLP-001 |
