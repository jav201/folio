# Requirements, folio v2.3 plugin seam, increment 2

## User stories

**US-17.** As an operator browsing local folders in folio, I want discovered external plugins to enhance the live Dossier with a compact preview and launch full-screen plugin inspectors via a dedicated shortcut, Dossier chip, and Command Palette while keeping startup fast, fault-isolated, and disableable, so that domain tools like s19_app integrate seamlessly into my file workbench without risking UI regressions.

## Requirements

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

## Slice

| Function | File | Requirements |
|---|---|---|
| main | src/folio/app.py | R-PLGU-001, R-PLGU-002 |
| _probe_local_regular_file | src/folio/app.py | R-PLGU-003, R-PLGU-004, R-PLGU-007, R-PLGU-008 |
| FolioApp.__init__ | src/folio/app.py | R-PLGU-001, R-PLGU-002 |
| FolioApp.on_mount | src/folio/app.py | R-PLGU-001, R-PLGU-002 |
| FolioApp._log_plugin_diagnostic | src/folio/app.py | R-PLGU-001, R-PLGU-004, R-PLGU-007 |
| FolioApp._active_plugin_target | src/folio/app.py | R-PLGU-003, R-PLGU-004, R-PLGU-005, R-PLGU-007, R-PLGU-008, R-PLGU-009 |
| FolioApp._sync_active_plugin_match | src/folio/app.py | R-PLGU-009 |
| FolioApp._plugin_dossier_for_path | src/folio/app.py | R-PLGU-003, R-PLGU-004 |
| FolioApp._refresh_pane_b_dossier | src/folio/app.py | R-PLGU-003, R-PLGU-004 |
| FolioApp._refresh_explorer_dossier | src/folio/app.py | R-PLGU-003, R-PLGU-004 |
| FolioApp._spawn_explorer_preview_worker | src/folio/app.py | R-PLGU-003, R-PLGU-004 |
| FolioApp.on_explorer_preview_message | src/folio/app.py | R-PLGU-003, R-PLGU-004 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-PLGU-003, R-PLGU-004, R-PLGU-009 |
| FolioApp.refresh_key_legend | src/folio/app.py | R-PLGU-009 |
| FolioApp.action_cycle_palette | src/folio/app.py | R-PLGU-003 |
| FolioApp.action_rescan | src/folio/app.py | R-PLGU-003, R-PLGU-004, R-PLGU-009 |
| FolioApp.load_folder | src/folio/app.py | R-PLGU-003 |
| FolioApp.action_plugin_inspect | src/folio/app.py | R-PLGU-005, R-PLGU-006, R-PLGU-007 |
| FolioCommands._items | src/folio/app.py | R-PLGU-008 |
| FolioCommands.discover | src/folio/app.py | R-PLGU-008 |
| FolioCommands.search | src/folio/app.py | R-PLGU-008 |
| DossierInspector.update_view | src/folio/widgets.py | R-PLGU-003, R-PLGU-004 |
| DossierInspector.update_explorer_view | src/folio/widgets.py | R-PLGU-003, R-PLGU-004 |
| DossierInspector._append_plugin_dossier | src/folio/widgets.py | R-PLGU-003, R-PLGU-004, R-PLGU-005 |
| DossierInspector.on_click | src/folio/widgets.py | R-PLGU-005 |
| QuickDock.render | src/folio/widgets.py | R-PLGU-009 |
| KeyLegendBar.render | src/folio/widgets.py | R-PLGU-009 |
| KEYMAP_SECTIONS | src/folio/op_modals.py | R-PLGU-010 |
