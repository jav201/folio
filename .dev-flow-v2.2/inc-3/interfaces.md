# Frozen Interfaces — folio v2.2 inc-3 (Interactive Option A Classic Modal Compare TUI)

Implements the locked Round 7 prototype verdict (**Option A — Classic Modal**) across exactly 4 source files.

## Scope & Worker Group Ownership (4 source files — max 4 source-file budget)
1. **Group `ui_widgets`:** `src/folio/compare_widgets.py` (NEW — Option A header bar, symmetric folder table, full-width side-by-side/unified/hex diff viewer)
2. **Group `ui_screen`:** `src/folio/compare_screen.py` (NEW — `CompareScreen`, `ComparePickerModal`, `CompareExportModal`, `CompareSyncModal`, `HunkCopyConfirmModal`)
3. **Group `app_shell`:** `src/folio/app.py` (MODIFIED — `resolve_compare_targets`, `action_compare`, `C` binding, `FolioCommands`, compare modal CSS) and `src/folio/widgets.py` (MODIFIED — 2-marked `C Cmp` cue in `KeyLegendBar`, preserving `TopBar` 2-chip contract untouched)

---

## Group `ui_widgets` (`src/folio/compare_widgets.py`)

### Constants
```python
COMPARE_FILTER_KINDS: tuple[str, ...] = (
    "all",
    "diff",
    "left_only",
    "right_only",
    "same",
    "link_error",
)
COMPARE_FILTER_KEYS: dict[str, str] = {
    "1": "all",
    "2": "diff",
    "3": "left_only",
    "4": "right_only",
    "5": "same",
    "6": "link_error",
}
COMPARE_MODES: tuple[str, ...] = ("fast", "content", "size_only")
WIDE_MTIME_SIDE_MIN: int = 58  # side_w >= 58 shows MODIFIED (wide >= 131 cols); <= 120 cols tucks MODIFIED
```

### Pure Layout & Filtering Helpers
- `compute_folder_columns(width: int) -> tuple[int, int, int, int, int]`:
  - Returns `(side_w, stat_w, name_w, size_w, mtime_w)` guaranteeing `side_w * 2 + stat_w + 5 <= max(width, 40)`.
  - Uses `stat_w = 10`, `size_w = 9`, `side_w = max(14, (max(40, width) - stat_w - 5) // 2)`, `mtime_w = 12 if side_w >= WIDE_MTIME_SIDE_MIN else 0`, `name_w = max(6, side_w - size_w - mtime_w - 4)`.
- `format_compare_mtime(mtime: float | None) -> str`:
  - Formats epoch seconds to compact 12-char timestamp (`"%b %d %H:%M"`), or `"—"` on `None` / invalid timestamp.
- `status_badge_spec(status: str, pal: dict[str, str]) -> tuple[str, str]`:
  - Maps `FolderCompareRow.status` to `(label, rich_style)`:
    - `"diff_content"` / `"diff_size"` -> `("≠ DIFF", f"bold {pal['warn']}")`
    - `"type_mismatch"` -> `("! TYPE", f"bold {pal['alert']}")`
    - `"left_only"` -> `("< LEFT", f"bold {pal['source']}")`
    - `"right_only"` -> `("> RGHT", f"bold {pal['ready']}")`
    - `"same"` -> `("= SAME", str(pal["dim"]))`
    - `"link"` -> `("@ LINK", f"bold {pal['accent']}")`
    - `"error"` / fallback -> `("! ERR ", f"bold {pal['alert']}")`
- `filter_folder_rows_ui(rows: Sequence[FolderCompareRow], *, kind: str = "all", query: str = "") -> tuple[FolderCompareRow, ...]`:
  - For `kind == "link_error"`, selects rows where `row.status in {"link", "error"}` and case-insensitive substring `query.strip().casefold() in row.rel_path.casefold()`.
  - For all other kinds, delegates directly to `compare_folder.filter_compare_rows(rows, kind=kind, query=query)`.

### Widgets & Messages
- `CompareHeaderAction(Message)`:
  - Attributes: `action: str` (`"export"` | `"close"` | `"filter"`), `value: str = ""` (filter kind when `action == "filter"`).
  - `CompareHeaderAction.handler_name = "on_compare_header_action"` pinned after class definition.
- `CompareRowActivated(Message)`:
  - Attribute: `row: FolderCompareRow`.
  - `CompareRowActivated.handler_name = "on_compare_row_activated"` pinned after class definition.
- `CompareHeaderBar(Static)`:
  - `can_focus = False`.
  - Records `_action_spans: list[tuple[int, int, int, str, str]]` (`(line_y, x0, x1, action, value)`).
  - `update_folder_header(left_root: str, right_root: str, mode: str, active_filter: str, counts: dict[str, int], subtitle: str, *, filter_query: str = "", busy: bool = False) -> None`.
  - `update_file_header(rel_label: str, hunk_pos: str, *, view_mode: str, ignore_ws: bool, ignore_case: bool, ignore_eol: bool, is_direct: bool, hex_info: str = "") -> None`.
  - `on_click(event: events.Click) -> None`: primary button (`button == 1`) only; resolves `(cx, cy)` via `event.get_content_offset(self)` (ignoring `None`) and posts `CompareHeaderAction`.
  - Sanitizes all paths/subtitles via `_single_line` and strictly clips every rendered row to `<= content_w` cells.
- `CompareFolderTable(Static)`:
  - `can_focus = True`.
  - State: `rows: tuple[FolderCompareRow, ...]`, `cursor: int`, `scroll_y: int`, `left_label: str`, `right_label: str`, `status_notice: str`.
  - `set_rows(rows: Sequence[FolderCompareRow], *, left_label: str = "", right_label: str = "", preserve_rel: str = "") -> None`: clamps `cursor` and `scroll_y` cleanly (including empty `rows`).
  - `selected_row() -> FolderCompareRow | None`.
  - `move_cursor(delta: int) -> None`, `jump_first() -> None`, `jump_last() -> None`, `page_move(direction: int) -> None`.
  - `render() -> Text`: renders Option A symmetric `Left | Status | Right` table with `compute_folder_columns(w)`, `_single_line` sanitization, zero line wraps, zero horizontal overflow, and 1-line bottom telemetry strip.
- `CompareFileDiffView(Static)`:
  - `can_focus = True`.
  - State: `view_mode: str` (`"split"` | `"unified"` | `"hex"`), `diff_result: FileDiffResult | None`, `hex_result: HexDiffResult | None`, `scroll_y: int`, `cursor_row: int`, `left_label: str`, `right_label: str`, `_span_cache: dict[int, tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]]`, `last_span_computations: int` (observable counter proving viewport-lazy intra-line computation!).
  - `set_file_diff(result: FileDiffResult | None, *, left_label: str = "", right_label: str = "", reset_scroll: bool = True) -> None`: clears `_span_cache`, resets `last_span_computations = 0`.
  - `set_hex_diff(result: HexDiffResult | None, *, left_label: str = "", right_label: str = "") -> None`: switches/updates 64 KB window state and resets `scroll_y = 0`.
  - `visible_row_count() -> int`: returns exact body row budget `max(4, h - 4)`.
  - `current_hunk_id() -> int | None`: returns active hunk id at `cursor_row` (or nearest hunk if cursor is on an equal line inside a 1-hunk file, or `None` when no hunk).
  - `jump_to_row(row_idx: int) -> None`: sets `cursor_row = clamped`, centers/adjusts `scroll_y` so `cursor_row` is strictly visible inside `[scroll_y, scroll_y + visible_row_count())`.
  - `render() -> Text`:
    - In `"split"` mode: calls `compute_intraline_spans` STRICTLY for `replace` rows inside `lines[scroll_y : scroll_y + max_rows]` (caching per `row_idx` in `_span_cache` and incrementing `last_span_computations` only on cache miss).
    - In `"unified"` mode: renders `format_unified_diff(diff_result)` lines with color-coded `@@`/`-`/`+`.
    - In `"hex"` mode: renders 16-byte aligned `HexDiffRow` rows (`OFFSET | Left Hex + ASCII │ Δ │ Right Hex + ASCII`, auto-tucking ASCII below 108 cols so zero overflow occurs).
    - Handles non-`"ok"` `FileDiffResult` (`identical`, `binary`, `oversized`, `link`, `error`) and non-`"ok"` `HexDiffResult` with clean sanitized notices.

---

## Group `ui_screen` (`src/folio/compare_screen.py`)

### Pure Validation & Copy-Planning Helpers
- `validate_compare_pair(left_raw: str, right_raw: str) -> tuple[str | None, str | None, str | None, str | None]`:
  - Returns `(left_abs, right_abs, kind, error_msg)` where `kind` is `"folder"` or `"file"`.
  - Rejects empty, whitespace-only, NUL-containing, unexpandable `~`, missing, non-regular/non-dir special files, and file-vs-folder mismatches with sanitized single-line error strings. Never raises.
- `update_export_path_extension(current_path: str, new_fmt: str, left_root: str, right_root: str, *, default_dir: str = "") -> str`:
  - Preserves parent directory and filename stem of `current_path` while updating any known export extension (`.html`, `.md`, `.csv`, `.diff`, `.txt`) to `FORMAT_EXTENSIONS.get(new_fmt, ".txt")`; generates `suggest_export_filename` inside `default_dir` if `current_path.strip()` is empty.
- `plan_compare_row_copy(row: FolderCompareRow, direction: str, left_root: str, right_root: str) -> tuple[str | None, str | None, bool, str | None]`:
  - Returns `(src_path, dest_parent_dir, needs_mkdir, error_msg)`.
  - Refuses invalid `direction`, `row.is_link`, `row.status in {"link", "error", "type_mismatch"}`, missing source side, traversal `..` or absolute `row.rel_path`, and any existing symlink/reparse component along the destination parent path under `dest_root`.
- `safe_ensure_dest_subdir(dest_root: str, dest_parent: str) -> str | None`:
  - Creates missing intermediate subdirectories strictly beneath `dest_root` one component at a time, checking `os.lstat` (`S_ISLNK` / NTFS reparse point) before descending or creating, returning `None` on success or a sanitized error string.

### Screens & Modals
- `ComparePickerModal(ModalScreen[tuple[str, str, str, str] | None])`:
  - Widget IDs: `#cmp-picker-dialog`, `#cmp-left-input`, `#cmp-right-input`, `#cmp-picker-mode`, `#cmp-picker-error`, `#cmp-start-btn`, `#cmp-cancel-btn`.
  - Returns `(left_abs, right_abs, kind, mode)` on valid submit, or `None` on `Esc`/Cancel.
- `CompareExportModal(ModalScreen[ExportResult | None])`:
  - Locked **Option A Centered Export Report Modal**.
  - Widget IDs: `#cmp-export-dialog`, `#cmp-export-fmt`, `#cmp-export-scope`, `#cmp-export-inline`, `#cmp-export-path`, `#cmp-export-error`, `#cmp-export-run`, `#cmp-export-copy`, `#cmp-export-cancel`.
  - Keys: `1` HTML, `2` Markdown, `3` CSV (refused inline when `folder_result is None`), `4` Unified `.diff`, `s` toggle scope (`diff_only`/`all`), `i` toggle inline diffs, `Enter`/`Alt+E` export off UI thread, `y` export + copy output path to clipboard via `copy_text_to_clipboard`, `Esc` cancel.
  - On `not result.ok`: keeps modal open and renders sanitized `result.error` inside `#cmp-export-error`.
- `CompareSyncModal(ModalScreen[OperationOutcome | None])`:
  - Pre-flight review modal for Folder Compare `>` / `<`.
  - Widget IDs: `#cmp-sync-dialog`, `#cmp-sync-summary`, `#cmp-sync-body`, `#cmp-sync-commit`, `#cmp-sync-policy`, `#cmp-sync-cancel`.
  - Defaults policy to `"keep_both"` (`Alt+P` cycles `keep_both` -> `skip` -> `overwrite`), shows collision status and `needs_mkdir` notice, executes `safe_ensure_dest_subdir` + `fileops.plan_transfer` + `fileops.execute_transfer` off the UI thread ONLY on explicit commit (`Alt+C` / `#cmp-sync-commit`).
- `HunkCopyConfirmModal(ModalScreen[bool])`:
  - Explicit confirmation modal for File Diff `>` / `<`.
  - Widget IDs: `#cmp-hunk-dialog`, `#cmp-hunk-body`, `#cmp-hunk-confirm`, `#cmp-hunk-cancel`.
  - Returns `True` on explicit confirm (`Enter`/`y`/button), `False` on `Esc`/Cancel.
- `CompareScreen(ModalScreen[bool])`:
  - Full-screen Option A Compare Workbench (`width: 100%; height: 100%`).
  - Widget IDs: `#cmp-root`, `#cmp-header`, `#cmp-filter-row`, `#cmp-filter-input`, `#cmp-folder-table`, `#cmp-file-view`, `#cmp-footer`.
  - Supports `initial_kind="folder"` (2 directories) and `initial_kind="file"` (direct 2-file compare).
  - Generation-guarded background workers (`_folder_gen`, `_file_gen`, `_hex_gen`) with cooperative `threading.Event` cancellation on `Esc`, re-run, or `on_unmount`.
  - Dismisses returning `self.modified: bool`.

---

## Group `app_shell` (`src/folio/app.py`, `src/folio/widgets.py`)

- `resolve_compare_targets(marked_paths: Sequence[str], *, dual_open: bool, pane_a_dir: str | None, pane_b_dir: str | None, active_dir: str | None) -> tuple[str, str, str]` in `src/folio/app.py`:
  - Returns `(resolution, left_path, right_path)` where `resolution` is `"folder"` | `"file"` | `"picker"` | `"mismatch"`.
  - Priority: (1) exactly 2 marked items (`both dirs -> "folder"`, `both regular files -> "file"`, `mixed -> "mismatch"`), (2) `dual_open` with 2 valid dirs -> `"folder"`, (3) fallback -> `"picker"` pre-filled with `active_dir`.
- `FolioApp.action_compare(self) -> None` in `src/folio/app.py`:
  - Bound to `Binding("C", "compare", "Compare", show=False)` and listed in `FolioCommands`.
  - Blocked when `isinstance(self.screen, ModalScreen)` or `isinstance(self.focused, Input)`.
  - On `CompareScreen` dismiss with `modified=True`, logs event and calls `self.action_rescan(force=True)`.
- `KeyLegendBar.render` in `src/folio/widgets.py`:
  - When `marked_n == 2`, includes `("C", "Cmp")` in `mpairs` packed via `_pack_chips` so zero horizontal overflow occurs. Leaves `TopBar` (`_action_spans` count == 2) completely untouched.
