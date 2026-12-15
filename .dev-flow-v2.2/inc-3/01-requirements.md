# Requirements, folio v2.2, increment 3

## User stories

**US-14.** As an engineer comparing release folders, source code, and firmware binaries directly inside folio without WinMerge or Beyond Compare, I want an interactive Option A Classic Modal Compare Workbench launchable via `C`, Dual Split, two marked items, or a path picker with a responsive symmetric folder table, filter chips, full-width Side-by-Side and Unified text diff, 64 KB Binary Hex Diff, hunk stepping, and reviewed Left-Right copy actions, so that I inspect differences and synchronize changes rapidly and safely without leaving the terminal.

**US-15.** As an engineer sharing or archiving comparison results with teammates or auditors, I want an on-demand Option A centered Export Report modal reachable via `E`, `Ctrl+E`, and a clickable compare header `[E Export]` chip from both folder and file diff views, supporting HTML Side-by-Side, Markdown, CSV, and Unified `.diff` formats with scope and inline-diff controls and clipboard path copy, so that portable comparison reports take one keystroke to produce safely.

## Requirements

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

## Slice

| Function | File | Requirements |
|---|---|---|
| CompareHeaderBar | src/folio/compare_widgets.py | R-CMPU-004, R-CMPU-005, R-CMPU-011 |
| CompareFolderTable | src/folio/compare_widgets.py | R-CMPU-004, R-CMPU-005 |
| CompareFileDiffView | src/folio/compare_widgets.py | R-CMPU-006, R-CMPU-007, R-CMPU-008 |
| ComparePickerModal | src/folio/compare_screen.py | R-CMPU-001, R-CMPU-002 |
| CompareExportModal | src/folio/compare_screen.py | R-CMPU-011, R-CMPU-012, R-CMPU-013 |
| CompareSyncModal | src/folio/compare_screen.py | R-CMPU-009 |
| execute_compare_row_copy | src/folio/compare_screen.py | R-CMPU-009 |
| HunkCopyConfirmModal | src/folio/compare_screen.py | R-CMPU-010 |
| CompareScreen | src/folio/compare_screen.py | R-CMPU-003, R-CMPU-004, R-CMPU-005, R-CMPU-006, R-CMPU-007, R-CMPU-008, R-CMPU-009, R-CMPU-010, R-CMPU-011, R-CMPU-012, R-CMPU-013 |
| resolve_compare_targets | src/folio/app.py | R-CMPU-001, R-CMPU-002 |
| action_compare | src/folio/app.py | R-CMPU-001, R-CMPU-002, R-CMPU-014 |
| FolioCommands | src/folio/app.py | R-CMPU-001, R-CMPU-014 |
| KeyLegendBar | src/folio/widgets.py | R-CMPU-014 |
