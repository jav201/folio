# Shared interfaces and ownership — inc-4

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `rail` | `src/folio/explorer_widgets.py`, `src/folio/widgets.py` | `R-RAIL-001`, `R-RAIL-002`, `R-RAIL-003`, `R-RAIL-004`, `R-CLIP-001`, `R-LEG-001` |
| `controller` | `src/folio/op_modals.py`, `src/folio/app.py` | `R-RAIL-001`, `R-RAIL-002`, `R-RAIL-003`, `R-RAIL-004`, `R-CLIP-001`, `R-HUB-001`, `R-HUB-002` |

## Frozen contracts

### Shared Places Rail Model (`FolioApp` <-> `MillerParentPane` & `KeyLegendBar`)
- **Active Places Rail predicate:** `app.explorer_is_places_rail_active() -> bool`:
  - Returns `True` when `app.view_mode == "explorer"` and `not app.explorer_finder_active` and (`app.explorer_places_rail` or `app.explorer_parent_dir is None`).
- **Ordered Places Rail item record:**
  - `app.explorer_places_rail_items() -> list[tuple[str, str, str, str, str, bool]]`:
    - Returns ordered flat list of tuples `(kind, label, path, badge, access, is_remote)` where:
      - `kind`: `"clipboard" | "place" | "drive"`
      - `label`: sanitized display name
      - `path`: target directory path (`clipboard_jump_path.target_dir` for `"clipboard"`, `place.path` for `"place"`, `anchor.path` for `"drive"`)
      - `badge`: `"[CLIPBOARD]"` for clipboard, `place.badge` (`"[1D]"`, `"[VS]"`, `"[QA]"`, `"[GIT]"`, `"[CD]"`, `"[OS]"`) for place, `anchor.label` for drive
      - `access`: `"ok" | "denied" | "offline"` derived from `app.health_cache.get(path)` (ZERO sync I/O during list build / render!)
      - `is_remote`: `bool`
    - Order:
      1. Optional `"clipboard"` item when `app.clipboard_jump_path is not None`
      2. All `app.smart_places` items (`kind == "place"`)
      3. All `app.explorer_anchors` items (`kind == "drive"`)
- **State attributes on `FolioApp`:**
  - `self.explorer_places_rail: bool = False`
  - `self.explorer_places_cursor: int = 0` (`-1` when all rows are inaccessible)
  - `self.clipboard_jump_path: ClipboardPath | None = None`

### `src/folio/explorer_widgets.py` (`MillerParentPane`)
- **Bindings on `MillerParentPane`:**
  - Preserve existing navigation bindings (`up`/`k`, `down`/`j`, `right`/`l`, `enter`, `home`/`g`, `end`/`G`), plus:
  - `Binding("p", "pin_place", "Pin place", show=False)` -> calls `app.explorer_pin_selected_place()` when `app.explorer_is_places_rail_active()`, else delegates to `app.action_pin_toggle()`.
  - `Binding("x", "dismiss_place", "Dismiss place", show=False)` -> calls `app.explorer_dismiss_selected_place()` when `app.explorer_is_places_rail_active()`, else delegates to `app.action_reveal_fm()`.
  - Notice: in `MillerParentPane`, `p` and `x` only intercept when `#explorer-parent` has focus AND Places Rail is active! Outside Places Rail they delegate to normal `app` behavior (so `x` reveal FM and `p` pin toggle never regress!).
- **`MillerParentPane.action_activate_row()`:**
  - When `app.explorer_is_places_rail_active()`: invokes `app.explorer_activate_places_rail_item()` (jumps to selected clipboard/place/drive, refuses inaccessible rows cleanly).
  - Otherwise preserves existing behavior (focus `#explorer-right` in Finder, `#explorer-center` in Browse).
- **`MillerParentPane.render()`:**
  - When `app.explorer_is_places_rail_active()` (i.e. not Finder and (`app.explorer_places_rail` or `app.explorer_parent_dir is None`)):
    - Renders using `items = app.explorer_places_rail_items()` and records `self._row_paths: list[tuple[int, str, str]]` (`(line_y, path, access)`) AND `self._row_kinds: list[tuple[int, int, str, str, str]]` (`(line_y, item_idx, kind, path, access)`).
    - Top optional `[CLIPBOARD]` chip row (`[CLIPBOARD] <sanitized tail>`), clickable, `Alt+V` hint when space permits.
    - `★ RECOMMENDED (AUTO)` header + Smart Place rows (when any `"place"` items exist) with semantic badge (`[1D]`/`[VS]`/`[QA]`/`[GIT]`/`[CD]`/`[OS]`), sanitized `_single_line(label)`, `NET` tag if `is_remote`, dimmed `_locked_ink(app)` + `LOCKED`/`OFFLINE` tag if `access != "ok"`.
    - `DRIVES & MOUNTS` header + Drive rows (`anchor.label`, `NET` if remote, dimmed `_locked_ink` + `!`/`OFFLINE` if `access != "ok"`).
    - Budgets section height cleanly within `h` keeping highlighted cursor visible via `_window_slice`.
  - When NOT in Places Rail (normal parent-siblings browse mode or Finder mode): preserves existing rendering 100%.
- **`MillerParentPane.on_click(event)`:**
  - In Places Rail mode: matches `event.y` against `self._row_kinds`; if `access != "ok"`, returns immediately (ignores click with ZERO cursor/navigation change!); if `access == "ok"`, sets `app.explorer_places_cursor = item_idx` and calls `app.explorer_activate_places_rail_item()`.
  - In normal parent-siblings mode: preserves existing `self._row_paths` click handling 100%.

### `src/folio/widgets.py` (`KeyLegendBar`)
- In `KeyLegendBar.render()`, when `app.view_mode == "explorer"` and not Finder mode:
  - If `#explorer-parent` is focused AND `app.explorer_is_places_rail_active()`: show Places Rail context hints: `[↵] Jump`, `[p] Pin`, `[x] Hide`, `[J] Parent`, `[^L] Path`, `[Alt+←] Hist` (fitting cleanly within single-line footer width `w` using existing `_pack_chips` / width-aware packing!).
  - In normal Explorer browse mode (focused on center/right/parent): include `[J] Places` and `[^L] Path` hints alongside core Explorer chips without overflowing 1 line at `80×24` or `120×34`!

### `src/folio/op_modals.py` (`FuzzyWorkspaceHubModal` & `KEYMAP_SECTIONS`)
- **Register in `KEYMAP_SECTIONS`:** `J` (Toggle Explorer Places rail) and `Alt+V` (Jump to clipboard path in Explorer).
- **`FuzzyWorkspaceHubModal` (`R-HUB-001`, `R-HUB-002`):**
  - Bindings: add `Binding("alt+x", "dismiss_selected", "Dismiss place", show=False)`.
  - Stores `self._visible_entries: list[tuple[str, str, RootSummary | SmartPlace | None]]` (`(kind, path, obj)` where `kind in {"root", "place", "add"}`) while keeping `self._visible_roots: list[RootSummary]` synced for any caller inspecting it.
  - `_rebuild()`:
    - Calls `app.bookmarks.all_roots_by_frecency(exists_fn=app._nonblocking_root_exists)` (ZERO sync SMB I/O!).
    - Adds `#auto` chip alongside `#All` and user groups (`#All`, `#auto`, `#Work`, ...).
    - Deduplicates `app.smart_places` against pinned/recent roots via `_place_norm_key` (keeping only Smart Places not already in `all_roots`).
    - Filtering:
      - `q == "#auto"`: shows ONLY deduplicated `app.smart_places`!
      - `q.startswith("#")` (other group): shows matching group roots (and `#all` shows all roots + deduplicated Smart Places).
      - `q == "offline"` / `q == "archived"`: shows matching roots only (preserves `test_pilot_hub_relink_offline_and_group_rename_delete`!).
      - Free-text query `q` or empty `""`: shows matching roots followed by matching deduplicated Smart Places!
    - Renders each Smart Place row with `AUTO` + badge (`[1D]`/`[VS]`/`[QA]`/`[GIT]`/`[CD]`/`[OS]`) + sanitized `_single_line(label)` + sanitized `tail_clip(path)`. Sanitizes root labels/paths via `_single_line` too!
    - Uses index-based `Option(row, id=str(idx))` backed by `self._visible_entries` (prevents `DuplicateID` crashes!). `on_option_list_option_selected` maps index back via `_visible_entries[idx]` -> returns `path` (or `"__add__"`).
  - `action_cycle_group_filter()`: cycles `["", "#auto"] + [f"#{g.lower()}" for g in app.bookmarks.groups()]`.
  - `action_dismiss_selected()`: if highlighted entry has `kind == "place"`, calls `app.dismiss_smart_place(path)` and rebuilds Hub list; if `kind != "place"`, logs non-crashing info notice.
  - `action_archive_selected()` & `action_relink_selected()`: if highlighted entry has `kind == "place"`, logs a non-crashing info notice (`"Smart Place is not pinned — press Enter to open or Alt+X to hide"`) without mutating pins or crashing!

### `src/folio/app.py` (`FolioApp`)
- **Bindings & Command Palette (`FolioCommands`):**
  - `Binding("J", "toggle_explorer_places_rail", "Places rail", show=False)`
  - `Binding("alt+v", "jump_clipboard_path", "Clipboard jump", show=False)`
  - Register `"Toggle Explorer Places rail (J)"`, `"Jump to clipboard path (Alt+V)"`, and `"Restore dismissed Smart Places"` (`action_restore_dismissed_places`) in `FolioCommands`.
- **`_refresh_clipboard_jump_path()`:** calls `detect_clipboard_path(self._read_clipboard_safe(), health_cache=self.health_cache)` and sets `self.clipboard_jump_path` cleanly (0ms on headless Linux!). Invoked on Explorer entry (`action_toggle_explorer` entering explorer), `on_mount`, and `action_rescan`.
- **`action_toggle_explorer_places_rail()`:** guards `if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input) or self.view_mode != "explorer" or self.explorer_finder_active: return`; toggles `self.explorer_places_rail`; when turning ON, initializes `self.explorer_places_cursor` to first accessible item (or `-1`) and focuses `#explorer-parent`; refreshes surfaces.
- **`explorer_is_places_rail_active() -> bool`** and **`explorer_places_rail_items() -> list[tuple[str, str, str, str, str, bool]]`** (exact contract above).
- **`explorer_move_parent(delta: int)`:**
  - When `self.explorer_is_places_rail_active()`: moves `self.explorer_places_cursor` over `explorer_places_rail_items()`, auto-skipping `access != "ok"` rows (wrapping/clamping cleanly; sets `-1` and logs warning if all rows are inaccessible), refreshes `#explorer-parent` without jumping until activated!
  - Otherwise preserves existing parent-sibling navigation 100%.
- **`explorer_activate_places_rail_item()`:**
  - Validates highlighted Places Rail item (`access == "ok"`, `is_valid_path_input`, `safe_is_dir`, `probe_dir_access(resolved) == "ok"`); if inaccessible, caches denied/offline state, logs `_single_line` warning, and stays in current folder; on valid directory sets `self.explorer_places_rail = False`, calls `self.explorer_jump_to_dir(resolved)` (recording nav history!), and focuses `#explorer-center`.
- **`explorer_pin_selected_place()`:**
  - Requires `self.explorer_is_places_rail_active()` and highlighted item `kind == "place"`.
  - Validates `safe_is_dir(path)` and `probe_dir_access(path) == "ok"` (caching & warning if inaccessible); calls `self.bookmarks.pin(resolved, label=label, group=self.active_group)` catching `ValueError` (e.g. 9-slot group full -> warning log!); on success removes that normalized path from `self.smart_places`, clamps `explorer_places_cursor`, logs confirmation, and refreshes QuickDock + Explorer!
- **`dismiss_smart_place(path: str) -> bool`** and **`explorer_dismiss_selected_place()`:**
  - Persists via `self.bookmarks.dismiss_place(path)`, removes matching normalized path from `self.smart_places`, clamps `explorer_places_cursor` cleanly (skipping inaccessible rows), logs notice, refreshes surfaces.
- **`action_restore_dismissed_places()`:**
  - Calls `count = self.bookmarks.restore_dismissed_places()`, logs restored count, and dispatches `self._dispatch_places_refresh()`!
- **`action_jump_clipboard_path()`:**
  - Guards `if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input): return` (so `PathJumpModal`'s own `Alt+V` runs undisturbed!).
  - Refreshes `self._refresh_clipboard_jump_path()` (using existing `self.clipboard_jump_path` if `_read_clipboard_safe()` returns `None`? NO — refresh from `_read_clipboard_safe()` ONLY if `self.clipboard_jump_path is None`, OR refresh live cleanly so tests setting `app.clipboard_jump_path` OR patching `_read_clipboard_safe` both work! Specifically: if `raw := self._read_clipboard_safe()`: update `self.clipboard_jump_path = detect_clipboard_path(raw, health_cache=self.health_cache)`; then use `self.clipboard_jump_path`!).
  - Validates target via `is_valid_path_input`, remote `health_cache`, `safe_is_dir`, and `probe_dir_access(resolved) == "ok"`; warns on inaccessible/absent target; routes via `_apply_path_jump_result(resolved)` (honoring `_active_nav_pane()`!).
