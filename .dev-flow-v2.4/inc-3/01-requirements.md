# Requirements, folio v2.4, increment 3

## User stories

**US-19.** As an operator moving and copying files across folders, I want Copy (`c` / `Ctrl+C`) and Cut (`m` / `Ctrl+X`) to stage items into a live clipboard without opening a blocking dialog, and Paste (`v` / `Ctrl+V`) to copy or move them immediately into the active folder while prompting a review dialog only on collisions or blocked transfers, so that file operations feel instant and predictable.

**US-20.** As an operator pressing `?` to look up shortcuts, I want the keymap help modal to list every live application shortcut accurately including search, Bash drawer, clipboard, and navigation bindings, backed by an automated drift check, so that the help guide never goes stale again.

## Requirements

### R-CLP-001 Non-blocking clipboard staging for Copy and Cut with dual bindings

- **Story:** US-19
- **Statement:** When the operator invokes Copy via `c` or `Ctrl+C` or invokes Cut via `m` or `Ctrl+X` with marked items or a selectable non-root item focused outside modals, secondary screens, text inputs, and the Bash drawer, the system shall stage the deduplicated source paths into the file clipboard with mode `COPY` or `CUT` without pushing a modal dialog, log a sanitized staging notice, and refresh the interface.
- **Pass threshold:** 6/6 c-stages-copy-no-modal, ctrl-c-stages-copy-no-modal, m-stages-cut-no-modal, ctrl-x-stages-cut-no-modal, marked-queue-priority-and-dedup, and empty-or-root-selection-warns-without-clobbering cases
- **Negative control:** a mutant that pushes `OperationReviewModal` immediately when `c` or `m` is pressed instead of staging items into the file clipboard

### R-CLP-002 Input, Bash drawer, and modal key isolation for clipboard shortcuts

- **Story:** US-19
- **Statement:** While a modal dialog, pushed secondary screen, text input, or Bash terminal drawer has focus or a Bash drawer command is running, the system shall suppress file clipboard staging and pasting shortcuts so text editing copy-cut-paste and Bash `Ctrl+C` cancellation remain unaffected.
- **Pass threshold:** 6/6 filter-input-ctrl-c-x-v-preserved, bash-input-ctrl-c-cancels-command, bash-drawer-focus-suppresses-clipboard, modal-screen-suppresses-clipboard, pushed-secondary-screen-suppresses-clipboard, and normal-tree-focus-restores-clipboard cases
- **Negative control:** a mutant that stages or pastes files when a text input or Bash drawer has focus

### R-CLP-003 Active folder paste destination resolution across panes

- **Story:** US-19
- **Statement:** When resolving the destination directory for a clipboard paste, the system shall target the active Pane B directory for Pane B focus, the displayed Explorer right-pane or center-pane directory in Explorer mode, and the highlighted folder or parent directory of a highlighted file (falling back to the active root) in Workbench mode.
- **Pass threshold:** 6/6 workbench-highlighted-folder, workbench-highlighted-file-parent, workbench-root-fallback, pane-b-active-dir, explorer-center-dir, and explorer-right-files-dir cases
- **Negative control:** a mutant that ignores Pane B or Explorer active directory and always returns the Workbench root for paste destination

### R-CLP-004 Instant non-blocking paste on collision-free valid transfers

- **Story:** US-19
- **Statement:** When the operator invokes Paste via `v` or `Ctrl+V` with a non-empty clipboard and pre-flight validation reports zero collisions, zero blocked items, and a valid destination directory, the system shall execute the transfer off the UI thread without opening a confirmation modal, retain the clipboard after `COPY` for repeated pastes, clear succeeded sources from the clipboard and marked queue after `CUT`, record the destination, log a sanitized completion summary, and refresh the active view.
- **Pass threshold:** 6/6 v-instant-copy-no-modal-keeps-clipboard, ctrl-v-instant-copy-repeat-paste, v-instant-cut-moves-and-clears-clipboard, ctrl-v-instant-cut-clears-marked-queue, pane-a-to-pane-b-clipboard-transfer, and explorer-dir-to-dir-clipboard-transfer cases
- **Negative control:** a mutant that opens `OperationReviewModal` even when pre-flight reports zero collisions or clears the clipboard after a `COPY` paste or leaves the clipboard populated after a successful `CUT` paste

### R-CLP-005 Collision, blocked transfer, invalid destination, and empty-clipboard safety

- **Story:** US-19
- **Statement:** If the operator invokes Paste on an empty clipboard, during an in-flight paste, or on a pre-flight plan reporting filename collisions, blocked sources such as self-into-child or NTFS junctions, missing sources, or an invalid destination, then the system shall emit a non-blocking warning for empty or busy states and open the pre-flight review dialog for collisions or blocked transfers without writing files prior to confirmation.
- **Pass threshold:** 6/6 empty-clipboard-warns, paste-in-flight-reentrancy-blocked, collision-opens-review-modal-no-auto-write, self-into-child-or-blocked-opens-review-modal, invalid-destination-opens-review-modal, and modal-commit-cut-clears-clipboard cases
- **Negative control:** a mutant that silently overwrites colliding destination files without opening `OperationReviewModal` or starts overlapping concurrent paste workers

### R-CLP-006 Live clipboard indicator and Escape clipboard clearing

- **Story:** US-19
- **Statement:** When items are staged in the file clipboard, the system shall render a width-bounded live clipboard mode and count indicator with Paste and Clear key cues inside the key legend bar without altering the top bar two-chip layout, expose clipboard actions in the command palette, and clear the file clipboard on `Esc` after higher-precedence modals, drawers, visual modes, filters, or logs are inactive.
- **Pass threshold:** 6/6 copy-chip-rendered-within-width, cut-chip-rendered-within-width, top-bar-two-chip-preserved, command-palette-copy-cut-paste-clear-entries, esc-clears-clipboard-with-log, and esc-higher-precedence-order-preserved cases
- **Negative control:** a mutant that omits the live clipboard badge from the key legend bar or fails to clear the file clipboard on `Esc`

### R-CLP-007 Visual range shortcut migration to Shift-V across all panes

- **Story:** US-19
- **Statement:** When the operator presses `V` (`Shift+V`) in the Workbench tree, Dual Split Pane B, Explorer center folder pane, or Explorer right files pane, the system shall toggle visual range marking cleanly without colliding with lowercase `v` Paste, and display `V` as the visual range key cue in the key legend bar.
- **Pass threshold:** 5/5 workbench-tree-shift-v-visual, pane-b-shift-v-visual, explorer-center-shift-v-visual, explorer-right-shift-v-visual, and legend-bar-shows-shift-v-cue cases
- **Negative control:** a mutant that keeps lowercase `v` bound to visual range on `FolioTree` or `SecondaryFolderPane` so lowercase `v` fails to trigger Paste

### R-HLP-001 Complete Help modal keymap covering all live bindings

- **Story:** US-20
- **Statement:** The system shall document every live non-digit application keybinding including regex search (`Alt+R`), extension filter (`Alt+E`), match navigation (`F3`/`Shift+F3`), Bash shell controls (`Alt+B`, `Alt+Y`, `Alt+!`), Explorer secondary sort (`O`), refresh (`r`/`F5`/`Ctrl+R`), clipboard (`c`/`Ctrl+C`, `m`/`Ctrl+X`, `v`/`Ctrl+V`), and Visual Range (`V`/`Ctrl+A`) inside the keymap help modal with right column height less than or equal to left column height and keyboard vertical scrolling including `PgUp` and `PgDn`.
- **Pass threshold:** 6/6 missing-v2x-bindings-present, clipboard-and-shift-v-bindings-present, right-col-le-left-col-invariant, help-modal-renders-120x34-and-150x44, help-modal-renders-narrow-80x24, and pageup-pagedown-scroll-supported cases
- **Negative control:** a mutant that removes `toggle_search_regex`, `paste_op`, or `open_fullscreen_bash` from the keymap help sections

### R-HLP-002 Automated keymap drift audit against live application bindings

- **Story:** US-20
- **Statement:** The system shall provide a deterministic keymap coverage audit that reports every undocumented non-digit application binding action and every phantom keymap action lacking a live callable handler on the application or its interactive panes, returning zero undocumented and zero phantom actions for the shipped keymap.
- **Pass threshold:** 4/4 shipped-keymap-zero-undocumented, shipped-keymap-zero-phantom, synthetic-extra-binding-detected-undocumented, and synthetic-phantom-entry-detected cases
- **Negative control:** a mutant that ignores undocumented actions in the keymap coverage audit and always returns empty gap tuples

## Slice

| Function | File | Requirements |
|---|---|---|
| PasteFinishedMessage | src/folio/app.py | R-CLP-004 |
| FolioApp._is_bash_focused | src/folio/app.py | R-CLP-002 |
| FolioApp._clipboard_shortcut_blocked | src/folio/app.py | R-CLP-001, R-CLP-002 |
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
| FolioCommands._items | src/folio/app.py | R-CLP-006 |
| KeyLegendBar.render | src/folio/widgets.py | R-CLP-006, R-CLP-007 |
| DossierInspector._build_text | src/folio/widgets.py | R-CLP-006 |
| FolioTree.action_toggle_visual | src/folio/widgets.py | R-CLP-007 |
| SecondaryFolderPane.action_toggle_visual | src/folio/widgets.py | R-CLP-007 |
| MillerCurrentPane.action_toggle_visual | src/folio/explorer_widgets.py | R-CLP-007 |
| ExplorerFilesFinderPane.action_toggle_visual | src/folio/explorer_widgets.py | R-CLP-007 |
| audit_keymap_coverage | src/folio/op_modals.py | R-HLP-002 |
| HelpModal._render_keymap | src/folio/op_modals.py | R-HLP-001 |
| HelpModal.action_page_down | src/folio/op_modals.py | R-HLP-001 |
| HelpModal.action_page_up | src/folio/op_modals.py | R-HLP-001 |
