# Shared Interfaces, folio v2.4, increment 3

Pinned before E2 and hardened after E3 design & security review (F-1..F-9).

## `src/folio/app.py`

### Bindings
- `Binding("c", "copy_op", "Copy", show=False)`
- `Binding("ctrl+c", "copy_op", "Copy", show=False)`
- `Binding("m", "cut_op", "Cut", show=False)`
- `Binding("ctrl+x", "cut_op", "Cut", show=False)`
- `Binding("v", "paste_op", "Paste", show=False)`
- `Binding("ctrl+v", "paste_op", "Paste", show=False)`
- `action_move_op` remains as a thin alias delegating to `action_cut_op`.

### State & Message
- `FileClipboardMode = Literal["COPY", "CUT"]`
- `self._file_clipboard: tuple[FileClipboardMode, tuple[str, ...]] | None = None`
- `self._clipboard_generation: int = 0` (incremented on every stage or clear)
- `self._paste_in_flight: bool = False`
- `self._paste_cancel: threading.Event | None = None` (cancelled in `on_unmount()`)
- `class PasteFinishedMessage(Message)`: carries `verb: str`, `destination: str`, `outcome: OperationOutcome`, `clipboard_generation: int`.

### Methods on `FolioApp` (E3-hardened)
- `_is_bash_focused(self) -> bool`: True when focused widget id is in `{"bash-drawer", "bash-input", "bash-log"}`.
- `_clipboard_shortcut_blocked(self, *, allow_input_focus: bool = False) -> bool`:
  - Returns `True` when `len(self.screen_stack) > 1` or `isinstance(self.screen, ModalScreen)` or `bool(getattr(self, "bash_running", False))` or `self._is_bash_focused()`.
  - Unless `allow_input_focus` is True, ALSO returns `True` when `isinstance(self.focused, (Input, TextArea))` or focused widget id is `"dock"` or (`focused_id == "explorer-parent"` and `self.explorer_is_places_rail_active()`).
- `on_key(self, event: Key)`:
  - Intercepts `event.key == "ctrl+c"` -> `action_bash_cancel()` whenever `len(self.screen_stack) == 1 and not isinstance(self.screen, ModalScreen)` and `(self.bash_running or (self.bash_drawer_open and in_bash))` (even if the Bash drawer was closed while a command is still running!).
- `on_unmount(self)`: cancels `self._paste_cancel` if active and sets it to `None`.
- `_collect_transfer_sources(self) -> tuple[str, ...]`:
  - Returns deduplicated `self.marked.sorted_paths()` (by `_safe_norm_key`) when non-empty.
  - Otherwise, if in Explorer center mode (not Pane B, not Finder/Content drawer, not right-pane focused) and `sub = self._explorer_highlighted_folder()` is non-None and `sub.access != "ok"`: returns `()` (NEVER falls through to `self.explorer_dir`).
  - Otherwise, if `cur = self.selected_entry()` is non-None and not `self._is_active_workbench_root(cur)` and `is_valid_path_input(cur.path)`: returns `(cur.path,)`.
  - Else returns `()`.
- `_active_paste_destination(self) -> str`:
  - Pane B active: `self.pane_b_dir or ""`.
  - Explorer mode:
    - If `self.explorer_content_active`: highlighted content hit's `folder_path`, else `self.explorer_content_root or self.explorer_dir or ""`.
    - Else if `self.explorer_finder_active`: highlighted finder hit's `folder_path`, else `self.explorer_find_root or self.explorer_dir or ""`.
    - Else if `#explorer-right` focused (or `#inspector` with `_explorer_last_focus_pane == "right"`): `self.explorer_right_listing.path or self.explorer_dir or ""`.
    - Else: `self.explorer_dir or ""`.
  - Workbench mode:
    - If `cur = self.selected_entry()` is non-None and `is_valid_path_input(cur.path)`: `cur.path` if `cur.kind == "folder"` else `str(Path(cur.path).parent)`.
    - Else: `self.root.path if self.root is not None else ""`.
- `clear_file_clipboard(self, *, announce: bool = True) -> int`: clears `_file_clipboard` to `None`, increments `_clipboard_generation`, logs sanitized count when `announce` and `count > 0`, refreshes surfaces, returns cleared count.
- `_stage_file_clipboard(self, mode: FileClipboardMode) -> bool`: collects sources, warns cleanly if empty without clobbering existing clipboard, stores `(mode, sources)`, increments `_clipboard_generation`, logs sanitized notice, refreshes surfaces, returns True.
- `action_copy_op(self, *, allow_input_focus: bool = False) -> None`
- `action_cut_op(self, *, allow_input_focus: bool = False) -> None`
- `action_move_op(self, *, allow_input_focus: bool = False) -> None` (alias -> `action_cut_op`)
- `action_paste_op(self, *, allow_input_focus: bool = False) -> None`:
  - Checks `_clipboard_shortcut_blocked(allow_input_focus=allow_input_focus)`.
  - Warns if `_file_clipboard is None` or `_paste_in_flight`.
  - Computes `dest = self._active_paste_destination()`, `transfer_verb = "MOVE" if mode == "CUT" else "COPY"`, `clip_gen = self._clipboard_generation`.
  - Runs `plan = plan_transfer(transfer_verb, list(sources), dest, policy="keep_both")`.
  - If `plan.destination_error` or `plan.blocked_count > 0` or `plan.collision_count > 0` or `bool(plan.space_warning)` or `not plan.can_commit`: opens `OperationReviewModal(transfer_verb, list(sources), dest)` with completion callback honoring `clip_gen` and `transfer_verb == "MOVE"` clipboard clearing.
  - Else: sets `self._paste_in_flight = True`, `cancel_ev = threading.Event(); self._paste_cancel = cancel_ev`, launches thread worker wrapping `execute_transfer(plan, cancel_event=cancel_ev)` in `try ... except Exception as exc:` synthesizing a failed `OperationOutcome` so `PasteFinishedMessage(transfer_verb, dest, outcome, clip_gen)` is ALWAYS posted; rolls back `_paste_in_flight`/`_paste_cancel` if `run_worker` itself raises.
- `on_paste_finished_message(self, message: PasteFinishedMessage) -> None`:
  - Always resets `self._paste_in_flight = False` and `self._paste_cancel = None`.
  - Discards succeeded sources from `self.marked` on `MOVE`.
  - Only when `verb == "MOVE"`, `self._file_clipboard is not None`, `self._file_clipboard[0] == "CUT"`, and `message.clipboard_generation == self._clipboard_generation`: removes succeeded source keys from `_file_clipboard` (clearing to `None` and incrementing `_clipboard_generation` when empty). Preserves `_file_clipboard` on `COPY`.
  - Records destination on `ok_n > 0`, logs sanitized completion summary, and if `self.is_running`: calls `action_rescan()` on `ok_n > 0` else `refresh_surfaces()`.
- `action_escape_back(self) -> None`:
  - Guards `if len(self.screen_stack) > 1 or isinstance(self.screen, ModalScreen): return`.
  - Precedence: Bash drawer -> Pane B visual -> Explorer higher-precedence guards (Places rail, Explorer visual, filter-input, inspector, log, content, finder, narrow-files, `#explorer-parent` focus, Pane B active with `#pane-b` unfocused) -> **clipboard clear** -> fallback focus; Workbench higher-precedence guards (tree visual, filter-input, log, narrow-inspector, `#inspector`/`#dock` focus, filter/content query) -> **clipboard clear** -> fallback focus.
- `FolioCommands._items`: updates Copy (`c / Ctrl+C`), Cut (`m / Ctrl+X`), adds Paste (`v / Ctrl+V`) and Clear file clipboard (`Esc`), passing `allow_input_focus=True` on explicit palette invocation.

## `src/folio/widgets.py` & `src/folio/explorer_widgets.py`

- Visual Range binding moved `"v"` -> `"V"` on all 4 interactive panes (`FolioTree`, `SecondaryFolderPane`, `MillerCurrentPane`, `ExplorerFilesFinderPane`).
- `KeyLegendBar.render` precedence: `bash_focused` > `filter-input` > `visual_active` (packed with `_pack_chips`, `("V", "Keep")`) > **`app._file_clipboard is not None`** (overrides `marked_n > 0`, `#dock`, and normal panes; renders `CLIP: N COPY` / `CLIP: N CUT` + packed `v/^V Paste`, `Esc Clear`, and contextual chips within `content_w`) > `marked_n > 0` (`("V", "Range")`, `"Cut"`) > normal panes (`"Cut"`).
- `DossierInspector._build_text` & `DossierInspector._build_explorer_text`: rename `("m", "Move")` -> `("m", "Cut")`; when `app._file_clipboard is not None`, render a dedicated single-line width-clipped clipboard strip below the chip deck (`[v] Paste (N COPY/CUT)  [Esc] Clear`) with zero line wrap at 80x24, 120x34, and 150x44.

## `src/folio/op_modals.py`

- `KEYMAP_SECTIONS`: 6 canonical sections, `right_h <= left_h`, every `cell_len(key_lbl) <= 10`, all primary row actions on `(FolioApp, FolioTree, QuickDock)`, covering all live non-digit bindings.
- `KEYMAP_ALIAS_ACTIONS: Mapping[str, str]`: maps compact companion actions to their primary row action in `KEYMAP_SECTIONS`.
- `audit_keymap_coverage(app_bindings, *, action_owners=None, sections=KEYMAP_SECTIONS, alias_map=KEYMAP_ALIAS_ACTIONS) -> tuple[tuple[str, ...], tuple[str, ...]]`:
  - Uses deferred function-body imports for default `action_owners` (`FolioApp`, `FolioTree`, `QuickDock`, `SecondaryFolderPane`, `MillerCurrentPane`, `ExplorerFilesFinderPane`) to avoid circular imports.
  - Verifies every `(alias, target)` in `alias_map` has `target in primary_actions`; dangling aliases are reported in `phantom_actions` and do NOT cover live bindings.
  - Verifies every primary and valid alias action resolves to a callable `action_<name>` on `action_owners`.
  - Returns sorted `(undocumented_actions, phantom_actions)`.
- `HelpModal`: adds `pageup` / `pagedown` scrolling (`action_page_up` / `action_page_down`) and updated clipboard subtitle.
