# Shared Interfaces, folio v2.4, increment 3

Pinned before E2 graph design.

## `src/folio/app.py`

### Bindings
- `Binding("c", "copy_op", "Copy", show=False)`
- `Binding("ctrl+c", "copy_op", "Copy", show=False)`
- `Binding("m", "cut_op", "Cut", show=False)`
- `Binding("ctrl+x", "cut_op", "Cut", show=False)`
- `Binding("v", "paste_op", "Paste", show=False)`
- `Binding("ctrl+v", "paste_op", "Paste", show=False)`
- Note: `action_move_op` remains as a thin alias delegating to `action_cut_op` for backward compatibility.

### State & Message
- `FileClipboardMode = Literal["COPY", "CUT"]`
- `self._file_clipboard: tuple[FileClipboardMode, tuple[str, ...]] | None = None`
- `self._paste_in_flight: bool = False`
- `class PasteFinishedMessage(Message)`: carries `verb: str`, `destination: str`, `outcome: OperationOutcome`.

### Methods on `FolioApp`
- `_is_bash_focused(self) -> bool`: True when focused widget id is in `{"bash-drawer", "bash-input", "bash-log"}`.
- `_clipboard_shortcut_blocked(self) -> bool`: True when `len(self.screen_stack) > 1` or `isinstance(self.screen, ModalScreen)` or `isinstance(self.focused, (Input, TextArea))` or `self._is_bash_focused()`.
- `_collect_transfer_sources(self) -> tuple[str, ...]`: returns deduplicated marked queue paths (by `_safe_norm_key`), or `(cur.path,)` if `selected_entry()` is non-None and not `_is_active_workbench_root(cur)`, else `()`.
- `_active_paste_destination(self) -> str`:
  - If `self._is_pane_b_active()`: returns `self.pane_b_dir or ""`.
  - If `self.view_mode == "explorer"`: if `#explorer-right` (or `#inspector` with `_explorer_last_focus_pane == "right"`) is focused and not in finder/content drawer, returns `self.explorer_right_listing.path or self.explorer_dir or ""`; else returns `self.explorer_dir or ""`.
  - Workbench: if `cur = self.selected_entry()` is non-None, returns `cur.path` if `cur.kind == "folder"` else `str(Path(cur.path).parent)`; else returns `self.root.path if self.root is not None else ""`.
- `clear_file_clipboard(self, *, announce: bool = True) -> int`: clears `_file_clipboard`, logs sanitized count if `announce` and `count > 0`, refreshes surfaces, returns cleared count.
- `_stage_file_clipboard(self, mode: FileClipboardMode) -> bool`: collects sources, warns cleanly if empty without clobbering existing clipboard, stores `(mode, sources)`, logs sanitized staging notice, refreshes surfaces, returns True.
- `action_copy_op(self) -> None`: returns if `_clipboard_shortcut_blocked()`, else `_stage_file_clipboard("COPY")`.
- `action_cut_op(self) -> None`: returns if `_clipboard_shortcut_blocked()`, else `_stage_file_clipboard("CUT")`.
- `action_move_op(self) -> None`: delegates to `action_cut_op()`.
- `action_paste_op(self) -> None`:
  - Returns if `_clipboard_shortcut_blocked()`.
  - If `self._file_clipboard is None`: logs warning `"Clipboard is empty · press c or Ctrl+C to copy, m or Ctrl+X to cut"` and returns.
  - If `self._paste_in_flight`: logs warning `"Paste already in progress"` and returns.
  - Computes `dest = self._active_paste_destination()` and `transfer_verb = "MOVE" if mode == "CUT" else "COPY"`.
  - Runs `plan = plan_transfer(transfer_verb, list(sources), dest, policy="keep_both")`.
  - If `plan.destination_error` or `plan.blocked_count > 0` or `plan.collision_count > 0` or `not plan.can_commit`: opens `OperationReviewModal(transfer_verb, list(sources), dest)` with completion callback that updates marked queue, updates/clears `_file_clipboard` on `MOVE`, records destination, logs outcome, and triggers `action_rescan()`.
  - Else (clean collision-free valid plan): sets `self._paste_in_flight = True`, runs `execute_transfer(plan)` in a background thread worker (`group="folio-paste"`), and posts `PasteFinishedMessage` back to UI thread.
- `on_paste_finished_message(self, message: PasteFinishedMessage) -> None`: clears `self._paste_in_flight = False`, discards succeeded sources from `self.marked` on `MOVE`, on `MOVE` removes succeeded sources from `_file_clipboard` (clearing `_file_clipboard` to `None` when none remain), preserves `_file_clipboard` on `COPY`, records destination on `ok_n > 0`, logs sanitized completion summary, and runs `action_rescan()` on `ok_n > 0` else `refresh_surfaces()`.
- `action_escape_back(self) -> None`: after modal/bash/visual/focus/log/search/finder/narrow guards, if `self._file_clipboard is not None`, calls `self.clear_file_clipboard(announce=True)` and returns.
- `FolioCommands._items`: updates Copy/Cut labels and adds Paste (`v / Ctrl+V`) and Clear file clipboard (`Esc`) entries.

## `src/folio/widgets.py` & `src/folio/explorer_widgets.py`

- Visual Range binding moved from `"v"` to `"V"` (`Shift+V`) on all 4 interactive panes:
  - `FolioTree.BINDINGS` (`widgets.py`)
  - `SecondaryFolderPane.BINDINGS` (`widgets.py`)
  - `MillerCurrentPane.BINDINGS` (`explorer_widgets.py`)
  - `ExplorerFilesFinderPane.BINDINGS` (`explorer_widgets.py`)
- `KeyLegendBar.render` (`widgets.py`):
  - Visual mode chips display `("V", "Keep")` and `("V", "Range")`.
  - When `app._file_clipboard` is non-None (and not Bash/filter/visual), renders a width-bounded high-contrast badge (` CLIP: N COPY ` in `pal["ready"]` or ` CLIP: N CUT ` in `pal["warn"]`) + packed chips (`v/^V Paste`, `Esc Clear`, plus contextual actions) within `content_w` with zero overflow.
- `DossierInspector._build_text` (`widgets.py`): updates `("m", "Move")` chip label to `("m", "Cut")` and adds `("v", "Paste")` when clipboard is active.

## `src/folio/op_modals.py`

- `KEYMAP_SECTIONS`: maintains all 6 canonical sections with `right_h <= left_h`, documenting every live non-digit binding including `Alt+R`, `Alt+E`, `F3 / ⇧F3`, `Alt+B`, `Alt+Y`, `Alt+!`, `O`, `r/F5/^R`, `c / ^C` (`copy_op`), `m / ^X` (`cut_op`), `v / ^V` (`paste_op`), `z` (`zip_op`), and `V / ^A` (`toggle_visual`).
- `KEYMAP_ALIAS_ACTIONS: Mapping[str, str]`: maps compact multi-key companion actions (e.g., `prev_group -> next_group`, `prev_content_match -> next_content_match`, `focus_pane_a -> switch_dual_pane`, `focus_pane_b -> switch_dual_pane`, `cycle_bars -> cycle_palette`, `cycle_layout_mode -> cycle_palette`, `new_file -> rename_item`, `new_folder -> rename_item`, `quit -> quit_cd`, `move_op -> cut_op`) to the primary row action documenting them.
- `audit_keymap_coverage(app_bindings, *, action_owners=None, sections=KEYMAP_SECTIONS, alias_map=KEYMAP_ALIAS_ACTIONS) -> tuple[tuple[str, ...], tuple[str, ...]]`:
  - Returns `(undocumented_actions, phantom_actions)` as sorted deterministic tuples.
  - Normalizes parameterized actions (`"toggle_bash_drawer(False)"` -> `"toggle_bash_drawer"`), skips digit pin slots (`"1"`..`"9"` / `"jump_pin"` still covered via `jump_pin` row!), checks every binding action against `primary_actions | set(alias_map)`, and verifies every primary + alias action resolves to a callable `action_<name>` on `action_owners` (defaulting to `(FolioApp, FolioTree, QuickDock, SecondaryFolderPane, MillerCurrentPane, ExplorerFilesFinderPane)` plus Textual built-in `focus_next` / `command_palette`).
- `HelpModal`: adds `Binding("pageup", "page_up", ...)` and `Binding("pagedown", "page_down", ...)` (`action_page_up` / `action_page_down` calling `VerticalScroll.scroll_page_up/down(animate=False)`), and updates subtitle to highlight clipboard shortcuts.
