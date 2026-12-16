# folio v2.4 inc-3 graph

## Nodes

PasteFinishedMessage
req: R-CLP-004
in: str verb; str destination; OperationOutcome outcome
out: PasteFinishedMessage
func: Textual Message carrying background clipboard paste outcome back to UI thread safely
module: src/folio/app.py
examples: (T-840) `PasteFinishedMessage("COPY", "/dest", outcome)` -> delivered to `on_paste_finished_message`

FolioApp._is_bash_focused
req: R-CLP-002
in: None
out: bool
func: returns True when self.focused widget id is in {"bash-drawer", "bash-input", "bash-log"}
module: src/folio/app.py
examples: (T-841) focus on `#bash-input` -> `True`; focus on `#tree` -> `False`

FolioApp._clipboard_shortcut_blocked
req: R-CLP-001, R-CLP-002
in: None
out: bool
func: returns True when a modal or pushed secondary screen is active (len(self.screen_stack) > 1 or isinstance(self.screen, ModalScreen)), when self.focused is Input or TextArea, or when _is_bash_focused() is True
module: src/folio/app.py
examples: (T-842) focus on `#filter-input` or open `HelpModal` or `#bash-input` -> `True`; focus on `#tree` -> `False`

FolioApp._collect_transfer_sources
req: R-CLP-001
in: None
out: tuple[str,...]
func: returns deduplicated marked queue paths (by _safe_norm_key preserving order), or single selected_entry path when non-None and not active Workbench root, else empty tuple
module: src/folio/app.py
examples: (T-843) 2 marked paths -> 2-tuple; 0 marked with file highlighted -> 1-tuple; active Workbench root highlighted -> `()`

FolioApp._active_paste_destination
req: R-CLP-003
in: None
out: str
func: resolves active paste destination directory: pane_b_dir when Pane B active, explorer right or center listing directory in Explorer mode, and highlighted folder or highlighted file's parent (falling back to root.path) in Workbench mode
module: src/folio/app.py
examples: (T-844) Pane B focused -> `pane_b_dir`; Explorer center -> `explorer_dir`; Workbench file row `sub/a.txt` -> `sub`; Workbench folder row `sub` -> `sub`

FolioApp.clear_file_clipboard
req: R-CLP-006
in: bool announce
out: int
func: clears self._file_clipboard to None, logs sanitized count when announce is True and cleared count > 0, refreshes surfaces, and returns cleared item count
module: src/folio/app.py
examples: (T-845) clipboard with 2 items -> clears to `None`, returns `2`, logs `"Cleared clipboard (2 item(s))"`

FolioApp._stage_file_clipboard
req: R-CLP-001
in: FileClipboardMode mode
out: bool
func: collects deduplicated transfer sources via _collect_transfer_sources, warns without clobbering existing clipboard when empty, stores (mode, sources) in self._file_clipboard without opening any modal, logs sanitized notice, and refreshes surfaces
module: src/folio/app.py
examples: (T-846) highlight `a.txt` + `_stage_file_clipboard("COPY")` -> `_file_clipboard == ("COPY", (".../a.txt",))`, 0 modals pushed

FolioApp.action_copy_op
req: R-CLP-001, R-CLP-002
in: None
out: None
func: bound to `c` and `ctrl+c`; exits cleanly if _clipboard_shortcut_blocked(), else stages `"COPY"` into _file_clipboard without pushing a modal
module: src/folio/app.py
examples: (T-847) `c` or `ctrl+c` on `#tree` stages COPY; `ctrl+c` on `#filter-input` leaves clipboard unchanged

FolioApp.action_cut_op
req: R-CLP-001, R-CLP-002
in: None
out: None
func: bound to `m` and `ctrl+x`; exits cleanly if _clipboard_shortcut_blocked(), else stages `"CUT"` into _file_clipboard without pushing a modal
module: src/folio/app.py
examples: (T-848) `m` or `ctrl+x` on `#tree` stages CUT; `ctrl+x` on `#filter-input` leaves clipboard unchanged

FolioApp.action_move_op
req: R-CLP-001, R-CLP-002
in: None
out: None
func: backward-compatible alias delegating directly to action_cut_op
module: src/folio/app.py
examples: (T-849) `action_move_op()` stages CUT into `_file_clipboard` identically to `action_cut_op()`

FolioApp.action_paste_op
req: R-CLP-002, R-CLP-003, R-CLP-004, R-CLP-005
in: None
out: None
func: bound to `v` and `ctrl+v`; checks _clipboard_shortcut_blocked(), warns on empty clipboard or in-flight paste, plans transfer against _active_paste_destination(), opens OperationReviewModal only on collisions/blocked/invalid destination, and executes clean transfers off the UI thread posting PasteFinishedMessage
module: src/folio/app.py
examples: (T-850) clean destination -> executes off UI thread with 0 modals; colliding filename -> opens `OperationReviewModal` without writing before confirmation

FolioApp.on_paste_finished_message
req: R-CLP-004, R-CLP-005
in: PasteFinishedMessage message
out: None
func: clears _paste_in_flight, discards moved paths from marked queue, clears succeeded sources from _file_clipboard on MOVE while keeping _file_clipboard on COPY, records destination, logs sanitized summary, and triggers action_rescan on writes
module: src/folio/app.py
examples: (T-851) COPY outcome -> `_file_clipboard` retained; MOVE outcome with all succeeded -> `_file_clipboard is None` and marked paths discarded

FolioApp.action_escape_back
req: R-CLP-006
in: None
out: None
func: preserves modal/bash/visual/focus/log/search/finder/narrow precedence and clears active self._file_clipboard via clear_file_clipboard(announce=True) when no higher-precedence state consumes Escape
module: src/folio/app.py
examples: (T-852) tree focused with staged clipboard and no active filter/visual -> `Esc` clears `_file_clipboard` to `None`

FolioCommands._items
req: R-CLP-006
in: None
out: list[tuple[str,str,Callable]]
func: exposes updated Copy (`c / Ctrl+C`), Cut (`m / Ctrl+X`), Paste (`v / Ctrl+V`), and Clear file clipboard (`Esc`) commands in the Command Palette
module: src/folio/app.py
examples: (T-853) palette items contain Paste (`v / Ctrl+V`) and Clear file clipboard commands

KeyLegendBar.render
req: R-CLP-006, R-CLP-007
in: None
out: Text
func: renders width-bounded live `CLIP: N COPY` or `CLIP: N CUT` badge with Paste and Clear chips when _file_clipboard is non-None (packed within content_w with zero overflow) and displays `V` for Visual Range cues
module: src/folio/widgets.py
examples: (T-854) clipboard with 2 COPY items at 104, 120, 150 cols -> renders `CLIP: 2 COPY` and `v/^V Paste` with zero overflow; visual bar shows `V Keep`

DossierInspector._build_text
req: R-CLP-006
in: Entry entry; FilePreview? preview; int w; bool big; DossierPluginResult? plugin_dossier; LoadedPlugin? plugin_match
out: Text
func: updates Dossier action chips to show `m Cut` and contextual `v Paste` when clipboard is staged without altering TopBar chips
module: src/folio/widgets.py
examples: (T-855) file dossier displays `[c] Copy`, `[m] Cut`, and `[v] Paste` when clipboard active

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
func: deterministically extracts normalized non-digit action names from app_bindings and audits them against KEYMAP_SECTIONS plus KEYMAP_ALIAS_ACTIONS, returning sorted (undocumented_actions, phantom_actions)
module: src/folio/op_modals.py
examples: (T-860) `audit_keymap_coverage(FolioApp.BINDINGS)` -> `((), ())`; extra synthetic binding `Binding("alt+z", "secret_action")` -> `(("secret_action",), ())`

HelpModal._render_keymap
req: R-HLP-001
in: None
out: None
func: renders updated complete KEYMAP_SECTIONS covering all live bindings in responsive 2-column (>=96 cols, right_h <= left_h) and 1-column (<96 cols) modes
module: src/folio/op_modals.py
examples: (T-861) HelpModal at 150x44, 120x34, and 80x24 contains `Alt+R`, `Alt+E`, `F3`, `Alt+B`, `Alt+Y`, `Alt+!`, `O`, `c / ^C`, `m / ^X`, `v / ^V`, `V / ^A`, `r/F5/^R` with `right_h <= left_h`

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
