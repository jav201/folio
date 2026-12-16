# folio v2.4 inc-3 graph

## Nodes

PasteFinishedMessage
req: R-CLP-004
in: str verb; str destination; OperationOutcome outcome; int clipboard_generation
out: PasteFinishedMessage
func: Textual Message carrying background clipboard paste outcome and clipboard generation counter back to UI thread safely
module: src/folio/app.py
examples: (T-840) `PasteFinishedMessage("COPY", "/dest", outcome, 1)` -> delivered to `on_paste_finished_message`

FolioApp._is_bash_focused
req: R-CLP-002
in: None
out: bool
func: returns True when self.focused widget id is in {"bash-drawer", "bash-input", "bash-log"}
module: src/folio/app.py
examples: (T-841) focus on `#bash-input` -> `True`; focus on `#tree` -> `False`

FolioApp._clipboard_shortcut_blocked
req: R-CLP-001, R-CLP-002
in: bool allow_input_focus
out: bool
func: returns True when a modal or pushed secondary screen is active, when self.bash_running is True or _is_bash_focused() is True, or (unless allow_input_focus is True) when focus is on Input, TextArea, #dock, or active Explorer Places rail
module: src/folio/app.py
examples: (T-842) focus on `#filter-input` or `#dock` or `bash_running=True` -> `True`; `allow_input_focus=True` on `#filter-input` -> `False`; focus on `#tree` -> `False`

FolioApp.on_key
req: R-CLP-002
in: Key event
out: None
func: intercepts ctrl+c to cancel Bash command whenever on the main screen (len(screen_stack) == 1 and not ModalScreen) and either self.bash_running is True or (self.bash_drawer_open and focus is inside Bash drawer)
module: src/folio/app.py
examples: (T-842a) `bash_running=True` with closed drawer and `ctrl+c` -> calls `action_bash_cancel()` without staging clipboard

FolioApp.on_unmount
req: R-CLP-004
in: None
out: None
func: cancels any active self._paste_cancel threading.Event alongside scanner, watcher, and Bash workers on app unmount
module: src/folio/app.py
examples: (T-842b) active `_paste_cancel` event -> `on_unmount()` sets event and clears `_paste_cancel`

FolioApp._collect_transfer_sources
req: R-CLP-001
in: None
out: tuple[str,...]
func: returns deduplicated marked queue paths (by _safe_norm_key), refuses to fall through to parent explorer_dir when an inaccessible Explorer subfolder is highlighted, or returns single valid non-root selected_entry path, else empty tuple
module: src/folio/app.py
examples: (T-843) 2 marked paths -> 2-tuple; locked Explorer subfolder -> `()`; active Workbench root -> `()`

FolioApp._active_paste_destination
req: R-CLP-003
in: None
out: str
func: resolves active paste destination directory: pane_b_dir for Pane B, highlighted hit folder or search root for Explorer Finder/Content drawer, displayed Explorer right/center listing directory, or highlighted folder / validated file parent (never process CWD on empty path) in Workbench
module: src/folio/app.py
examples: (T-844) Pane B -> `pane_b_dir`; Finder hit in `sub/a.txt` -> `sub`; Workbench empty path -> `root.path` (never `"."`)

FolioApp.clear_file_clipboard
req: R-CLP-006
in: bool announce
out: int
func: clears self._file_clipboard to None, increments _clipboard_generation, logs sanitized count when announce is True and cleared count > 0, refreshes surfaces, and returns cleared count
module: src/folio/app.py
examples: (T-845) clipboard with 2 items -> clears to `None`, bumps generation, returns `2`, logs `"Cleared clipboard (2 item(s))"`

FolioApp._stage_file_clipboard
req: R-CLP-001
in: FileClipboardMode mode
out: bool
func: collects deduplicated transfer sources via _collect_transfer_sources, warns without clobbering existing clipboard when empty, stores (mode, sources) in self._file_clipboard, increments _clipboard_generation, pushes 0 modals, logs sanitized notice, and refreshes surfaces
module: src/folio/app.py
examples: (T-846) highlight `a.txt` + `_stage_file_clipboard("COPY")` -> `_file_clipboard == ("COPY", (".../a.txt",))`, 0 modals pushed

FolioApp.action_copy_op
req: R-CLP-001, R-CLP-002
in: bool allow_input_focus
out: None
func: bound to `c` and `ctrl+c`; exits cleanly if _clipboard_shortcut_blocked(allow_input_focus=allow_input_focus), else stages `"COPY"` into _file_clipboard without pushing a modal
module: src/folio/app.py
examples: (T-847) `c` or `ctrl+c` on `#tree` stages COPY; `ctrl+c` on `#filter-input` leaves clipboard unchanged

FolioApp.action_cut_op
req: R-CLP-001, R-CLP-002
in: bool allow_input_focus
out: None
func: bound to `m` and `ctrl+x`; exits cleanly if _clipboard_shortcut_blocked(allow_input_focus=allow_input_focus), else stages `"CUT"` into _file_clipboard without pushing a modal
module: src/folio/app.py
examples: (T-848) `m` or `ctrl+x` on `#tree` stages CUT; `ctrl+x` on `#filter-input` leaves clipboard unchanged

FolioApp.action_move_op
req: R-CLP-001, R-CLP-002
in: bool allow_input_focus
out: None
func: backward-compatible alias delegating directly to action_cut_op(allow_input_focus=allow_input_focus)
module: src/folio/app.py
examples: (T-849) `action_move_op()` stages CUT into `_file_clipboard` identically to `action_cut_op()`

FolioApp.action_paste_op
req: R-CLP-002, R-CLP-003, R-CLP-004, R-CLP-005
in: bool allow_input_focus
out: None
func: bound to `v` and `ctrl+v`; checks _clipboard_shortcut_blocked, warns on empty clipboard or _paste_in_flight, plans transfer against _active_paste_destination(), opens OperationReviewModal on collisions, space_warning, blocked items, or invalid destination, and otherwise runs execute_transfer off the UI thread with cancel_event and Exception-safe PasteFinishedMessage posting
module: src/folio/app.py
examples: (T-850) clean destination -> executes off UI thread with 0 modals; colliding filename or space_warning -> opens `OperationReviewModal` without writing before confirmation

FolioApp.on_paste_finished_message
req: R-CLP-004, R-CLP-005
in: PasteFinishedMessage message
out: None
func: always resets _paste_in_flight and _paste_cancel, discards moved paths from marked queue, clears succeeded sources from _file_clipboard only on MOVE when mode is CUT and clipboard_generation matches, keeps _file_clipboard on COPY, records destination, logs sanitized summary, and refreshes only if self.is_running
module: src/folio/app.py
examples: (T-851) worker exception -> `_paste_in_flight` returns to `False`; stale CUT finish after re-stage -> new clipboard preserved; clean COPY -> clipboard preserved

FolioApp.action_escape_back
req: R-CLP-006
in: None
out: None
func: guards len(screen_stack) > 1 or ModalScreen, honors Bash/visual/focus/log/search/finder/narrow precedence across Explorer, Workbench, and Pane B, and clears active _file_clipboard via clear_file_clipboard(announce=True) once higher-precedence states are inactive
module: src/folio/app.py
examples: (T-852) Explorer center, Pane B, or Workbench tree focused with staged clipboard -> `Esc` clears `_file_clipboard`; `#dock` focused -> returns focus to `#tree` without clearing clipboard

FolioCommands._items
req: R-CLP-002, R-CLP-006
in: None
out: list[tuple[str,str,Callable]]
func: exposes Copy (`c / Ctrl+C`), Cut (`m / Ctrl+X`), Paste (`v / Ctrl+V`), and Clear file clipboard (`Esc`) commands passing allow_input_focus=True so explicit palette launch works from text inputs
module: src/folio/app.py
examples: (T-853) palette items contain Paste (`v / Ctrl+V`) and Clear file clipboard commands with `allow_input_focus=True`

KeyLegendBar.render
req: R-CLP-006, R-CLP-007
in: None
out: Text
func: follows precedence bash > filter > visual (packed with `V Keep`) > active `_file_clipboard` (overriding `marked_n > 0` and `#dock`, rendering width-bounded `CLIP: N COPY`/`CLIP: N CUT` + `v/^V Paste`, `Esc Clear`) > `marked_n > 0` (`V Range`, `Cut`) > normal panes (`Cut`)
module: src/folio/widgets.py
examples: (T-854) 2 marked + 2 COPY staged -> renders `CLIP: 2 COPY` and `v/^V Paste` within 104, 120, and 150 cols with zero overflow; visual bar shows `V Keep`

DossierInspector._build_text
req: R-CLP-006
in: Entry entry; FilePreview? preview; int w; bool big; DossierPluginResult? plugin_dossier; LoadedPlugin? plugin_match
out: Text
func: updates action chip label from Move to Cut and appends a dedicated width-clipped clipboard strip below the chip deck when _file_clipboard is active without wrapping chip rows
module: src/folio/widgets.py
examples: (T-855) file dossier displays `[m] Cut` and dedicated single-line `[v] Paste (1 COPY)` strip within width at 80, 120, and 150 cols

DossierInspector._build_explorer_text
req: R-CLP-006
in: Entry entry; FilePreview? preview; int w; bool big; str pane_badge; DossierPluginResult? plugin_dossier; LoadedPlugin? plugin_match
out: Text
func: updates Pane B / Explorer dossier chip label from Move to Cut and appends a dedicated width-clipped clipboard strip when _file_clipboard is active without wrapping chip rows
module: src/folio/widgets.py
examples: (T-855a) Pane B dossier displays `[m] Cut` and single-line clipped clipboard strip when active

FolioTree.action_toggle_visual
req: R-CLP-007
in: None
out: None
func: bound to `V` (Shift+V) instead of lowercase `v` on FolioTree so Visual Range works cleanly alongside lowercase `v` Paste
module: src/folio/widgets.py
examples: (T-856) `V` on FolioTree sets `visual_anchor`; `v` triggers `FolioApp.action_paste_op`

SecondaryFolderPane.action_toggle_visual
req: R-CLP-007
in: None
out: None
func: bound to `V` (Shift+V) instead of lowercase `v` on SecondaryFolderPane
module: src/folio/widgets.py
examples: (T-857) `V` on Pane B sets `pane_b_visual_anchor`; `v` triggers `FolioApp.action_paste_op`

MillerCurrentPane.action_toggle_visual
req: R-CLP-007
in: None
out: None
func: bound to `V` (Shift+V) instead of lowercase `v` on MillerCurrentPane
module: src/folio/explorer_widgets.py
examples: (T-858) `V` on Explorer center pane sets `explorer_visual_anchor`; `v` triggers `FolioApp.action_paste_op`

ExplorerFilesFinderPane.action_toggle_visual
req: R-CLP-007
in: None
out: None
func: bound to `V` (Shift+V) instead of lowercase `v` on ExplorerFilesFinderPane
module: src/folio/explorer_widgets.py
examples: (T-859) `V` on Explorer right pane sets `explorer_visual_anchor`; `v` triggers `FolioApp.action_paste_op`

audit_keymap_coverage
req: R-HLP-002
in: Sequence[object] app_bindings; Sequence[type]? action_owners; Sequence? sections; Mapping[str,str]? alias_map
out: tuple[tuple[str,...],tuple[str,...]]
func: uses deferred function-body imports for default action_owners, verifies every alias target exists in primary KEYMAP_SECTIONS actions (reporting dangling aliases as phantom without letting them cover bindings), checks every non-digit app binding action and every primary/alias handler, and returns sorted (undocumented_actions, phantom_actions)
module: src/folio/op_modals.py
examples: (T-860) `audit_keymap_coverage(FolioApp.BINDINGS)` -> `((), ())`; dangling alias `{"foo": "missing_primary"}` -> reported in `phantom_actions` and does not cover `foo`

HelpModal._render_keymap
req: R-HLP-001
in: None
out: None
func: renders updated complete KEYMAP_SECTIONS covering all live bindings with every key_lbl <= 10 cells and right_h <= left_h in responsive 2-column (>=96 cols) and 1-column (<96 cols) modes
module: src/folio/op_modals.py
examples: (T-861) HelpModal at 150x44, 120x34, and 80x24 contains `Alt+R`, `Alt+E`, `F3 / ⇧F3`, `Alt+B`, `Alt+Y`, `Alt+!`, `O`, `c / ^C`, `m / ^X`, `v / ^V`, `V / ^A`, `r/F5/^R` with `right_h <= left_h`

HelpModal.action_page_down
req: R-HLP-001
in: None
out: None
func: scrolls `#help-scroll` VerticalScroll down by one page without animation on PgDn
module: src/folio/op_modals.py
examples: (T-862) `pagedown` advances `#help-scroll` scroll position cleanly

HelpModal.action_page_up
req: R-HLP-001
in: None
out: None
func: scrolls `#help-scroll` VerticalScroll up by one page without animation on PgUp
module: src/folio/op_modals.py
examples: (T-863) `pageup` moves `#help-scroll` scroll position back cleanly
