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
- **Cached health lookup helper:** `app._cached_health_state(path: str) -> AccessState | None`:
  - Checks `app.health_cache.get(path)` and, if `None` and `is_network_path(path)`, checks `app.health_cache.get(path.rstrip("\\/"))` (ZERO sync FS I/O!).
- **Ordered Places Rail item record:**
  - `app.explorer_places_rail_items() -> list[tuple[str, str, str, str, str, bool]]`:
    - Returns ordered flat list of tuples `(kind, label, path, badge, access, is_remote)` where:
      - `kind`: `"clipboard" | "place" | "drive"`
      - `label`: sanitized display name via `_single_line`
      - `path`: target directory path (`clipboard_jump_path.target_dir` for `"clipboard"`, `place.path` for `"place"`, `anchor.path` for `"drive"`)
      - `badge`: `"[CLIPBOARD]"` for clipboard, `_single_line(place.badge)` for place, `_single_line(anchor.label)` for drive
      - `access`: `"denied" | "offline"` if `_cached_health_state(path) in {"denied", "offline"}` else `"ok"` (ZERO sync FS I/O!)
      - `is_remote`: `bool`
    - Filters `app.smart_places` against in-memory `bookmarks.pins` and `bookmarks.dismissed_places` via `_place_norm_key` (zero disk/FS I/O once loaded) so pinned/dismissed places never duplicate in `RECOMMENDED`.
    - Order:
      1. Optional `"clipboard"` item when `app.clipboard_jump_path is not None`
      2. Filtered `app.smart_places` items (`kind == "place"`)
      3. All `app.explorer_anchors` items (`kind == "drive"`)
- **Shared cursor sync helper:** `app._sync_places_cursor(items: Sequence[tuple[str, str, str, str, str, bool]]) -> int`:
  - If `items` has no row with `access == "ok"`, sets `self.explorer_places_cursor = -1` and returns `-1`.
  - If `0 <= self.explorer_places_cursor < len(items)` and `items[self.explorer_places_cursor][4] == "ok"`, keeps it.
  - Otherwise moves `self.explorer_places_cursor` to the first row with `access == "ok"` and returns it.
  - Called on `on_places_discovered_message`, toggle ON, pin, dismiss, move, and activate.
- **State attributes on `FolioApp`:**
  - `self.explorer_places_rail: bool = False`
  - `self.explorer_places_cursor: int = 0` (`-1` when all rows are inaccessible)
  - `self.clipboard_jump_path: ClipboardPath | None = None`

### `src/folio/explorer_widgets.py` (`MillerParentPane`)
- Initialize `self._row_kinds: list[tuple[int, int, str, str, str]] = []` in `__init__` and reset it at the start of `render()`.
- **Bindings on `MillerParentPane`:**
  - Preserve existing navigation bindings (`up`/`k`, `down`/`j`, `right`/`l`, `enter`, `home`/`g`, `end`/`G`), plus:
  - `Binding("p", "pin_place", "Pin place", show=False)` -> calls `app.explorer_pin_selected_place()` when `app.explorer_is_places_rail_active()`, else delegates to `app.action_pin_toggle()`.
  - `Binding("x", "dismiss_place", "Dismiss place", show=False)` -> calls `app.explorer_dismiss_selected_place()` when `app.explorer_is_places_rail_active()`, else delegates to `app.action_reveal_fm()`.
- **`MillerParentPane.action_activate_row()`:**
  - When `app.explorer_is_places_rail_active()`: invokes `app.explorer_activate_places_rail_item()`.
  - Otherwise preserves existing behavior (focus `#explorer-right` in Finder, `#explorer-center` in Browse).
- **`MillerParentPane.render()`:**
  - When `app.explorer_is_places_rail_active()`:
    - Renders using `items = app.explorer_places_rail_items()` and defensively computes read-only effective cursor index (clamping to first accessible or `-1`).
    - **Deterministic height budget inside `h` (F-3 — guarantees `DRIVES & MOUNTS` NEVER clips off bottom!):**
      - Optional `[CLIPBOARD]` chip takes 1 line at top if present (`line_y = 0`).
      - Remaining height `avail = max(2, h - (1 if has_clip else 0))`.
      - When `drives` is non-empty: reserve `min_drive_rows = min(len(drives), max(2, min(4, avail // 3)))` + 1 header line for `DRIVES & MOUNTS`.
      - Allocate `places_avail = max(0, avail - (min_drive_rows + 1 if drives else 0))`; when `places` is non-empty and `places_avail >= 2`, render 1 header line (`★ RECOMMENDED (AUTO)`) + `place_rows = min(len(places), places_avail - 1)` rows using `_window_slice` centered on active cursor when cursor is in `places`.
      - Give ALL remaining lines (`max(0, h - line_y - 1)`) to `DRIVES & MOUNTS` rows using `_window_slice` centered on active cursor (or current `explorer_dir` anchor when cursor is elsewhere).
      - NEVER render lines or append `_row_paths`/`_row_kinds` at `line_y >= h`!
    - Sanitize ALL displayed fields (`label`, `badge`, `path`, clipboard tail) via `_single_line(...)` and render as `Rich.Text` (zero markup parsing, CWE-150 safe).
    - Render inaccessible rows (`access != "ok"`) in `_locked_ink(app)` with `LOCKED`/`OFFLINE` tag (preserving `max(4, ...)` label width at narrow `w = 24`) and remote rows with `NET`.
  - When NOT in Places Rail: preserves existing Finder and parent-siblings rendering 100%.
- **`MillerParentPane.on_click(event)`:**
  - In Places Rail mode: matches `event.y` against `self._row_kinds`; if `access != "ok"`, returns immediately with ZERO cursor/navigation/event_log change!; if `access == "ok"`, sets `app.explorer_places_cursor = item_idx` and calls `app.explorer_activate_places_rail_item()`.
  - In normal parent-siblings mode: preserves existing `self._row_paths` click handling 100%.

### `src/folio/widgets.py` (`KeyLegendBar`)
- Add `_pack_chips(pairs: Sequence[tuple[str, str]], max_w: int) -> list[tuple[str, str]]` measuring exact cell width (`len(k) + len(lbl) + 4` per chip, accounting for leading space) so `KeyLegendBar.render().cell_len <= content_w` holds strictly at `80×24`, `104×24`, and `120×34` with zero horizontal overflow or cropped chips!
- Exempt focused `#explorer-parent` in Places Rail mode (`fid == "explorer-parent" and app.explorer_is_places_rail_active()`) from the `marked_n > 0` override (matching `fid == "dock"`).
- When `#explorer-parent` is focused and `app.explorer_is_places_rail_active()`:
  - Pack Places Rail chips: `[("↵", "Jump"), ("p", "Pin"), ("x", "Hide"), ("J", "Parent") if app.explorer_parent_dir is not None else ("Esc", "Center"), ("^L", "Path"), ("Alt+←", "Hist"), ("?", "Keys"), ("q", "Quit")]`.
- In normal Explorer browse mode (non-Finder):
  - Prioritize chips so `f Work`, `/ Find`, `J Places`, `^L Path`, `o Sort`, `d Drives`, `p Pin`, `↵ Open`, `? Keys`, `q Quit` fit cleanly within `content_w` at `120×34`, and `f Work`, `J Places`, `^L Path`, `/ Find`, `↵ Open`, `Tab Pane`, `q Quit` fit cleanly within `content_w` at `80×24`!

### `src/folio/op_modals.py` (`FuzzyWorkspaceHubModal` & `KEYMAP_SECTIONS`)
- **Register ONLY `FolioApp` actions in `KEYMAP_SECTIONS` (F-9, preserves `test_app_pilot.py:567`!):**
  - `("J", "Toggle Explorer Places rail", "toggle_explorer_places_rail")`
  - `("Alt+V", "Jump to clipboard path", "jump_clipboard_path")`
- **`FuzzyWorkspaceHubModal` (`R-HUB-001`, `R-HUB-002`, F-1, F-8):**
  - Keep `#modal-buttons` at 5 buttons (`80×24` has only 2 spare cols — surface `Alt+X hide` in `#hub-chips`/placeholder, NOT a 6th button!).
  - Bindings: add `Binding("alt+x", "dismiss_selected", "Dismiss place", show=False)`.
  - Stores `self._visible_entries: list[tuple[str, str, RootSummary | SmartPlace | None]]` (`(kind, path, obj)` where `kind in {"root", "place", "add"}`) AND keeps `self._visible_roots: list[RootSummary]` synced with root items.
  - Shared `_highlighted_entry() -> tuple[str, str, RootSummary | SmartPlace | None] | None` backed by `self._visible_entries`; route `_highlighted_path()`, `on_input_submitted`, `on_option_list_option_selected`, `open-btn`, `action_dismiss_selected`, `action_archive_selected`, `action_relink_selected`, and `action_rename_group` through `_highlighted_entry()`!
  - `_rebuild()`:
    - Calls `app.bookmarks.all_roots_by_frecency(exists_fn=app._nonblocking_root_exists)` (ZERO sync SMB I/O!).
    - Renders `#hub-chips` as `Rich.Text` with `#All`, `#auto` (right after `#All` so it never crops at `80×24`), and sanitized `_single_line(g)` user groups, plus `· Alt+X hide` hint.
    - Deduplicates `app.smart_places` against `all_roots` AND `app.bookmarks.dismissed_places` via `_place_norm_key`; skips remote Smart Places cached `"denied"`/`"offline"` via `app._cached_health_state(sp.path)`.
    - Filtering: `#auto` -> deduplicated Smart Places only; `#all` -> all roots + deduplicated Smart Places; `#<group>` -> matching group roots; `offline`/`archived` -> matching roots only; free-text/empty -> matching roots followed by matching deduplicated Smart Places.
    - Sanitizes ALL rendered fields (`g`, `r.group`, `r.label`, `r.path`, `sp.badge`, `sp.label`, `sp.path`) via `_single_line(...)` inside `Rich.Text`.
    - Uses index-based `Option(row, id=str(idx))` backed by `self._visible_entries` (zero `DuplicateID` crashes!).
  - `action_cycle_group_filter()`: deduplicates `cycle` preserving order (`["", "#auto"]` + user groups whose `#<lower>` is not already in `cycle`, preventing infinite loop on a user group named `"Auto"`!).
  - `action_dismiss_selected()`: if highlighted entry has `kind == "place"`, calls `app.dismiss_smart_place(path)` and rebuilds; else logs non-crashing info notice.
  - `action_archive_selected()`, `action_relink_selected()`, and `action_rename_group()`: if `q.casefold() == "#auto"` (for rename) or highlighted entry has `kind != "root"`, logs a non-crashing info notice without mutating pins or dismissing!

### `src/folio/app.py` (`FolioApp`)
- **Bindings & Command Palette (`FolioCommands`):**
  - `Binding("J", "toggle_explorer_places_rail", "Places rail", show=False)`
  - `Binding("alt+v", "jump_clipboard_path", "Clipboard jump", show=False)`
  - Register `"Toggle Explorer Places rail (J)"`, `"Jump to clipboard path (Alt+V)"`, and `"Restore dismissed Smart Places"` (`action_restore_dismissed_places`) in `FolioCommands`.
- **Narrow `80×24` & exit lifecycle (`F-2`, `F-12`):**
  - In `refresh_surfaces()` (`w < 96`, not Finder): when `self.explorer_places_rail` is `True`, unhide `#explorer-parent` (`set_class(False, "hidden")`, `width = "100%"`) and hide `#explorer-center` & `#explorer-right`; when `False`, hide `#explorer-parent` (preserving `tests/test_explorer_ui.py:234`).
  - On `big` wide screens (`w >= 145`, not Finder), when `self.explorer_places_rail` is `True`, allocate `#explorer-parent` `"25%"` (vs `"19%"` / `"21%"` for parent breadcrumbs) so Smart Places rows never suffer sub-16-col wrap crunch (`F-17`).
  - Reset `self.explorer_places_rail = False` on: `action_toggle_explorer_places_rail` toggling OFF (returning focus to `#explorer-center`), `action_escape_back()` (when `self.explorer_places_rail` is `True`, returning focus to `#explorer-center`), `explorer_jump_to_dir()`, `_step_nav_history()` (Explorer branch, `Alt+←`/`Alt+→`), `explorer_glide_up()` (`u`/`Backspace`), `_focus_pane_a_widget()` when narrow `< 96` (`S`/`\` dual split), narrow `Tab` (`on_key`), and exiting Explorer to Workbench!
- **Clipboard refresh lifecycle (`F-7`):**
  - `_refresh_clipboard_jump_path()` sets `self.clipboard_jump_path = detect_clipboard_path(self._read_clipboard_safe(), health_cache=self.health_cache)`.
  - Called on: Explorer entry (`action_toggle_explorer` into explorer), `action_toggle_explorer_places_rail` (turning ON), `action_rescan`, and `on_mount` ONLY when `self.view_mode == "explorer"` (zero clipboard subprocess on Workbench startup!).
- **Navigation, Pinning, Dismissal & Hub Confirmation (`F-1`, `F-5`, `F-6`):**
  - `action_toggle_explorer_places_rail()`: guards `ModalScreen`/`Input`/`view_mode != "explorer"`/`explorer_finder_active`; at filesystem root (`explorer_parent_dir is None`), syncs cursor, focuses `#explorer-parent`, refreshes clipboard, and logs `"Already at filesystem root · showing Places rail"`; in subfolder toggles `explorer_places_rail`, refreshes clipboard + syncs cursor + focuses `#explorer-parent` when ON, or resets `False` + focuses `#explorer-center` when OFF.
  - `explorer_move_parent(delta: int)`: in Places Rail mode uses clamping step over `explorer_places_rail_items()` (`delta <= -n` -> first ok, `delta >= n` -> last ok, `±1` -> next/prev ok clamped at ends; `-1` + warning when all inaccessible), refreshes `#explorer-parent`.
  - `explorer_activate_places_rail_item()`, `explorer_pin_selected_place()`, `action_jump_clipboard_path()`, and `open_folder_in_active_pane()`: validate strictly in order `is_valid_path_input` -> `_cached_health_state` -> `safe_is_dir` -> `safe_resolve` (non-empty) -> `probe_dir_access(resolved) == "ok"`; on failure cache denied/offline (including trimmed UNC), refresh surfaces so row grays out, and log `_single_line` warning!
  - `explorer_pin_selected_place()`: requires `kind == "place"` (else info notice), maps `ARCHIVE_GROUP -> DEFAULT_GROUP`, calls `bookmarks.pin(resolved, label=_single_line(label), group=grp)` catching `ValueError` (9-slot full -> warning), syncs `self.active_group = bm.group`, removes pinned path from `self.smart_places`, calls `_sync_places_cursor`, dispatches `_dispatch_pin_health_refresh()`, logs confirmation, refreshes surfaces.
  - `dismiss_smart_place(path: str) -> bool` & `explorer_dismiss_selected_place()`: persists via `bookmarks.dismiss_place(path)`, removes matching normalized path from `self.smart_places`, syncs cursor, logs notice, refreshes surfaces.
  - `action_restore_dismissed_places()`: clears via `bookmarks.restore_dismissed_places()`, logs count, dispatches `_dispatch_places_refresh()`.
  - `action_jump_clipboard_path()`: guards `ModalScreen`/`Input`; reads `raw = self._read_clipboard_safe()` — if `raw is not None`, recomputes `self.clipboard_jump_path = detect_clipboard_path(raw, health_cache=self.health_cache)`; if `self.clipboard_jump_path is None`, logs info/warning; validates target readability (clearing `self.clipboard_jump_path = None` + warning on failure); routes via `_apply_path_jump_result(resolved)`.
  - `action_quick_jump()` guards `ModalScreen`; `open_folder_in_active_pane(path)` validates strictly (caching denied/offline + warning on refusal, preserving `test_inc2_ui.py:1970`) and routes via `_active_nav_pane()` (`pane_b -> explorer_jump_to_dir -> load_folder`)!
