# Frozen Interfaces — folio v2.2 inc-3 (Interactive Option A Classic Modal Compare TUI)

Updated after Stage E3 design, UX, and security review (`F-1` through `F-7`).
Implements the locked Round 7 prototype verdict (**Option A — Classic Modal**) across exactly 4 source files.

## Scope & Worker Group Ownership (4 source files — max 4 source-file budget)
1. **Group `ui_widgets`:** `src/folio/compare_widgets.py` (NEW — Option A header bar, symmetric folder table, full-width side-by-side/unified/hex diff viewer)
2. **Group `ui_screen`:** `src/folio/compare_screen.py` (NEW — `CompareScreen`, `ComparePickerModal`, `CompareExportModal`, `CompareSyncModal`, `HunkCopyConfirmModal`, safe atomic folder-row copy helpers)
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
WIDE_MTIME_SIDE_MIN: int = 58       # side_w >= 58 shows MODIFIED (wide >= 131 cols); <= 120 cols tucks MODIFIED
MAX_SPAN_CACHE_ENTRIES: int = 1024  # F-7: bounded viewport-lazy intra-line span cache
```

### Pure Layout & Filtering Helpers
- `compute_folder_columns(width: int) -> tuple[int, int, int, int, int]` (`F-4`):
  - Returns `(side_w, stat_w, name_w, size_w, mtime_w)` guaranteeing `side_w * 2 + stat_w + 5 <= max(width, 40)` AND `(2 + name_w + (1 + size_w if size_w else 0) + (1 + mtime_w if mtime_w else 0)) <= side_w` for ALL widths.
  - Uses `w = max(40, width)`, `stat_w = 10`, `side_w = max(12, (w - stat_w - 5) // 2)`.
  - `size_w = 9 if side_w >= 19 else 0`.
  - `mtime_w = 12 if side_w >= WIDE_MTIME_SIDE_MIN else 0`.
  - `overhead = 2 + (1 + size_w if size_w else 0) + (1 + mtime_w if mtime_w else 0) + (1 if size_w else 0)` wait — exact formula matching `T-501`:
    - When `size_w > 0` (`side_w >= 19`): `name_w = max(4, side_w - size_w - mtime_w - 4)` -> at `w=150`: `side_w=67, stat_w=10, mtime_w=12, size_w=9, name_w=42` (`2 + 42 + 1 + 9 + 1 + 12 = 67`); at `w=120`: `side_w=52, stat_w=10, mtime_w=0, size_w=9, name_w=39` (`2 + 39 + 1 + 9 = 51 <= 52`); at `w=53` (`side_w=19`): `name_w=6`, `2+6+1+9=18 <= 19`.
    - When `size_w == 0` (`side_w < 19`): `name_w = max(4, side_w - 2)` -> at `w=40` (`side_w=12`): `name_w=10`, `2 + 10 = 12 <= 12`, total `12*2 + 10 + 5 = 39 <= 40`.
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
- `CompareHeaderBar(Static)` (`F-7`):
  - `can_focus = False`.
  - Records `_action_spans: list[tuple[int, int, int, str, str]]` (`(line_y, x0, x1, action, value)`).
  - Caches last header payload (`_last_kind`, `_last_args`) and re-renders automatically in `on_resize` so `_action_spans` and width clipping never go stale.
  - Reads all `counts` keys via `.get(k, 0)` (summing `counts.get("link", 0) + counts.get("error", 0)` for `"link_error"`).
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
- `CompareFileDiffView(Static)` (`F-3`, `F-4`, `F-5`, `F-7`):
  - `can_focus = True`.
  - State: `view_mode: str` (`"split"` | `"unified"` | `"hex"`), `diff_result: FileDiffResult | None`, `hex_result: HexDiffResult | None`, `scroll_y: int`, `cursor_row: int`, `left_label: str`, `right_label: str`, `_span_cache: dict[int, tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]]`, `last_span_computations: int` (observable counter proving viewport-lazy intra-line computation), plus cached unified index tables: `_unified_lines: tuple[str, ...]`, `_unified_row_hunk_ids: tuple[int, ...]`, `_unified_hunk_starts: tuple[tuple[int, int], ...]` (`(hunk_id, unified_row_idx)`).
  - `set_file_diff(result: FileDiffResult | None, *, left_label: str = "", right_label: str = "", reset_scroll: bool = True) -> None`:
    - Clears `_span_cache` (never keyed by `id()`), resets `last_span_computations = 0`, precomputes `_unified_lines`, `_unified_row_hunk_ids`, and `_unified_hunk_starts` once from `result` (never inside `render()`), and re-clamps `cursor_row`/`scroll_y` cleanly (including empty files and `reset_scroll=False`).
  - `set_hex_diff(result: HexDiffResult | None, *, left_label: str = "", right_label: str = "") -> None`: updates 64 KB window state, resets `scroll_y = 0`, `cursor_row = 0`.
  - `set_view_mode(mode: str) -> None`: maps/clamps `cursor_row` and `scroll_y` cleanly when toggling between `"split"`, `"unified"`, and `"hex"` (mapping via active `hunk_id` between `"split"` and `"unified"`).
  - `visible_row_count() -> int`: returns exact body row budget `max(4, h - 4)`.
  - `current_hunk_id() -> int | None`:
    - Always returns `None` in `"hex"` mode or when `diff_result is None` or `diff_result.status != "ok"` or `not diff_result.hunks`.
    - In `"split"` mode: returns `diff_result.lines[cursor_row].hunk_id` if `> 0`, else nearest hunk id when cursor is on an `equal` line near a hunk? Specifically: returns `hunk_id` at `cursor_row` if `> 0`, else the first hunk whose `row_start >= cursor_row` (or last hunk if past the end) so `>`/`<` always targets a deterministic hunk, OR `None` if zero hunks.
    - In `"unified"` mode: resolves `hunk_id` from `_unified_row_hunk_ids[cursor_row]` (falling back to nearest hunk in `_unified_hunk_starts`), never indexing `diff_result.lines` with a unified row index (`F-3`).
  - `current_hex_row_offset() -> int`: returns byte offset of `hex_result.rows[cursor_row]` when in `"hex"` mode with non-empty rows, else `hex_result.offset if hex_result else 0` (`F-5`).
  - `step_active_hunk(direction: str) -> int | None`: steps `step_hunk_index(diff_result.hunks, cursor_row, direction)` in `"split"` mode, or steps `_unified_hunk_starts` in `"unified"` mode (`F-3`).
  - `jump_to_row(row_idx: int) -> None`: clamps `row_idx` to the active view's row count (`len(diff_result.lines)` in `"split"`, `len(_unified_lines)` in `"unified"`, `len(hex_result.rows)` in `"hex"`) and adjusts `scroll_y` so `cursor_row` is strictly inside `[scroll_y, scroll_y + visible_row_count())`.
  - `render() -> Text`:
    - In `"split"` mode: calls `compute_intraline_spans` STRICTLY for `replace` rows inside `lines[scroll_y : scroll_y + max_rows]`, caching per `row_idx` in `_span_cache` (bounded to `<= MAX_SPAN_CACHE_ENTRIES`) and incrementing `last_span_computations` only on cache miss.
    - In `"unified"` mode: renders cached `_unified_lines[scroll_y : scroll_y + max_rows]` with color-coded `@@`/`-`/`+`.
    - In `"hex"` mode (`F-4`): tiered zero-overflow layout by `w`:
      - `w >= 146`: spaced 16-byte hex + 16-char ASCII + `│ Δ │` (`146` cells)
      - `110 <= w < 146`: compact 32-char 16-byte hex + 16-char ASCII (`110` cells — preserves R-CMPU-007 ASCII projections at `w=120`!)
      - `92 <= w < 110`: 2-byte word-grouped hex, no ASCII (`92` cells — fits `w=100`)
      - `w < 92`: compact 32-char hex, no ASCII (`74` cells, clipped via `_clip_cells` if `w < 74`)
    - Handles non-`"ok"` `FileDiffResult` (`identical`, `binary`, `oversized`, `link`, `error`) and non-`"ok"` `HexDiffResult` with clean sanitized notices.

---

## Group `ui_screen` (`src/folio/compare_screen.py`)

### Pure Validation & Atomic Safe Copy Helpers (`F-1`, `F-6`)
- `validate_compare_pair(left_raw: str, right_raw: str) -> tuple[str | None, str | None, str | None, str | None]`:
  - Returns `(left_abs, right_abs, kind, error_msg)` where `kind` is `"folder"` or `"file"`.
  - Rejects empty, whitespace-only, NUL-containing, unexpandable `~`, missing, non-regular/non-dir special files, and file-vs-folder mismatches with sanitized single-line error strings. Never raises.
- `update_export_path_extension(current_path: str, new_fmt: str, left_root: str, right_root: str, *, default_dir: str = "") -> str` (`F-6`):
  - Splits strictly on the last `/` or `\` so dots in parent directories (`/tmp/rel.v2/audit.html`) and Windows backslashes (`C:\dir.v1\audit.html`) are preserved verbatim.
  - If `current_path.strip()` is empty, returns `os.path.join(default_dir, suggest_export_filename(left_root, right_root, new_fmt))` (or bare filename if `default_dir` empty).
  - If `current_path` ends with `/` or `\` or basename is `.` / `..`, appends `suggest_export_filename(left_root, right_root, new_fmt)` inside that directory.
  - Matches known export extensions (`.html`, `.md`, `.csv`, `.diff`, `.txt`) case-insensitively ONLY when `len(base) > len(ext)` (avoiding empty-stem dotfiles like `.html`); replaces with `new_ext` or appends `new_ext` if no known extension matched.
- `plan_compare_row_copy(row: FolderCompareRow, direction: str, left_root: str, right_root: str) -> tuple[str | None, str | None, bool, str | None]` (`F-1`):
  - Returns `(src_path, dest_parent_dir, needs_mkdir, error_msg)`.
  - Validates `direction in {"left_to_right", "right_to_left"}`.
  - Refuses `row.is_link`, `row.status in {"link", "error", "type_mismatch"}`, missing source side, NUL bytes, empty/`.`/`..` segments, backslashes, drive prefixes (`C:...`), UNC prefixes in `row.rel_path`, and basename mismatch between `src_path` and `rel_path`'s final segment.
  - Checks live `os.lstat(src_path)` (refusing missing, `S_ISLNK`, NTFS reparse points, and non-regular/non-dir special files).
  - Checks EVERY existing component along `dest_parent` under `dest_root` via `os.lstat` (refusing symlinks/reparse points/non-dirs).
  - Checks live `os.lstat(dest_target)` where `dest_target = os.path.join(dest_parent, basename)` (refusing `S_ISLNK`, NTFS reparse points, non-regular special files, and file-vs-dir type mismatches!).
- `safe_ensure_dest_subdir(dest_root: str, dest_parent: str) -> str | None` (`F-1`):
  - Creates missing intermediate subdirectories strictly beneath `dest_root` one component at a time, verifying `os.lstat` (`S_ISLNK` / NTFS reparse point / `S_ISDIR`) before descending or `os.mkdir`, returning `None` on success or a sanitized error string.
- `execute_compare_row_copy(src_path: str, dest_parent: str, *, dest_root: str, policy: str = "keep_both", needs_mkdir: bool = False) -> OperationOutcome` (`F-1`):
  - Pure, atomic, symlink-proof copy executor for CompareSyncModal (never calls `shutil.copy2` on a symlink target!).
  - On commit: calls `safe_ensure_dest_subdir(dest_root, dest_parent)` when `needs_mkdir=True`; re-verifies `os.lstat` on `src_path`, `dest_parent`, and `dest_target` (refusing symlinks, reparse points, special files, and file-vs-dir type mismatches).
  - Handles `policy`: `"skip"` returns `skipped=(src_path,)`; `"keep_both"` resolves non-colliding sibling via `fileops.resolve_keep_both_path` (verifying `os.lstat` is `None`); `"overwrite"` refuses symlink/directory target at `dest_target`.
  - Regular file copy: opens `src_path` via descriptor-safe `_open_regular_file(src_path, follow_symlinks=False)` (`O_NOFOLLOW | O_NONBLOCK` on POSIX + `fstat` `S_ISREG`), streams in 64 KB chunks to a sibling temp file in `dest_parent`, preserves mode (`os.chmod`), closes FD, re-checks `os.lstat(dest_target)` right before `os.replace(tmp_path, dest_target)`, and cleans up `tmp_path` on any error.
  - Empty/regular directory copy (`is_dir=True`): creates target directory via `os.mkdir` (or delegates safe non-symlink-target copy via `fileops.plan_transfer` + `fileops.execute_transfer` ONLY after verifying no symlink source/destination exists).
  - Returns `fileops.OperationOutcome` without raising.

### Screens & Modals (`F-2`, `F-5`, `F-6`, `F-7`)
- **Explicit `AUTO_FOCUS` (`F-2`):**
  - `ComparePickerModal.AUTO_FOCUS = "#cmp-left-input"`
  - `CompareExportModal.AUTO_FOCUS = "#cmp-export-run"` (so `1`–`4`, `s`, `i`, `y`, `Enter` work immediately without `#cmp-export-path` swallowing them!)
  - `CompareSyncModal.AUTO_FOCUS = "#cmp-sync-commit"`
  - `HunkCopyConfirmModal.AUTO_FOCUS = "#cmp-hunk-confirm"`
  - `CompareScreen.AUTO_FOCUS = "#cmp-folder-table"` (re-focused to `#cmp-file-view` on mount when `initial_kind == "file"`)
- **Post-dismiss Worker Safety (`F-2`):**
  - Every screen/modal with background threads (`CompareScreen`, `CompareExportModal`, `CompareSyncModal`) maintains `self._closed: bool = False`, sets `self._closed = True` in `on_unmount()`, captures `app_ref = self.app` on the UI thread BEFORE spawning daemon threads, wraps `app_ref.call_from_thread(...)` in `try/except RuntimeError`, checks `if self._closed or not self.is_attached: return` in every UI callback, and checks `if not self._closed and self.is_current:` before calling `self.dismiss(...)`.
- **`ComparePickerModal(ModalScreen[tuple[str, str, str, str] | None])`:**
  - Widget IDs: `#cmp-picker-dialog`, `#cmp-left-input`, `#cmp-right-input`, `#cmp-picker-mode`, `#cmp-picker-error`, `#cmp-start-btn`, `#cmp-cancel-btn`.
  - Returns `(left_abs, right_abs, kind, mode)` on valid submit, or `None` on `Esc`/Cancel.
- **`CompareExportModal(ModalScreen[ExportResult | None])` (`F-2`, `F-6`):**
  - Locked **Option A Centered Export Report Modal**.
  - `AUTO_FOCUS = "#cmp-export-run"`, `priority=False` bindings (`1`–`4`, `s`, `i`, `y`, `alt+e`, `escape`) guarded by `isinstance(self.focused, Input)` + `_exporting: bool` re-entrancy guard.
  - Widget IDs: `#cmp-export-dialog`, `#cmp-export-fmt`, `#cmp-export-scope`, `#cmp-export-inline`, `#cmp-export-path`, `#cmp-export-error`, `#cmp-export-run`, `#cmp-export-copy`, `#cmp-export-cancel`.
  - Runs `export_compare_report` off the UI thread; when `copy_path=True` and `result.ok`, calls `copy_text_to_clipboard(result.output_path)` inside the worker catching `ActionError` (dismissing with `result` and recording `self.clipboard_warning` so export never fails or hangs on headless hosts!).
  - On `not result.ok`: resets `_exporting = False`, keeps modal open, renders sanitized `result.error` inside `#cmp-export-error`.
- **`CompareSyncModal(ModalScreen[OperationOutcome | None])` (`F-1`, `F-2`):**
  - Pre-flight review modal for Folder Compare `>` / `<`.
  - Computes preview state directly from `plan_compare_row_copy` + `os.lstat` WITHOUT creating missing parent directories (`needs_mkdir=True` stays commit-enabled and mutates ZERO bytes/dirs on Cancel!).
  - Widget IDs: `#cmp-sync-dialog`, `#cmp-sync-summary`, `#cmp-sync-body`, `#cmp-sync-commit`, `#cmp-sync-policy`, `#cmp-sync-cancel`.
  - Policy defaults to `"keep_both"` (`Alt+P` cycles `keep_both` -> `skip` -> `overwrite`), executes `execute_compare_row_copy` off the UI thread ONLY on explicit commit (`Alt+C` / `#cmp-sync-commit`).
- **`HunkCopyConfirmModal(ModalScreen[bool])` (`F-2`):**
  - Explicit confirmation modal for File Diff `>` / `<`.
  - Widget IDs: `#cmp-hunk-dialog`, `#cmp-hunk-body`, `#cmp-hunk-confirm`, `#cmp-hunk-cancel`.
- **`CompareScreen(ModalScreen[bool])` (`F-2`, `F-3`, `F-5`, `F-7`):**
  - Full-screen Option A Compare Workbench (`width: 100%; height: 100%`).
  - Widget IDs: `#cmp-root`, `#cmp-header`, `#cmp-filter-row`, `#cmp-filter-input`, `#cmp-folder-table`, `#cmp-file-view`, `#cmp-footer`.
  - **Textual 8.2.8 verified bindings (`F-2`):** `greater_than_sign` (Copy L->R), `less_than_sign` (Copy R->L), `right_square_bracket` (`]`), `left_square_bracket` (`[`), `slash` (`/`), `E` and `ctrl+e` (Export), `1`–`6`, `m`, `r`, `u`, `h`, `w`, `i`, `l`, `pageup`, `pagedown`, `escape` — ALL non-`escape` bindings guarded by `isinstance(self.focused, Input)`!
  - **`Esc` precedence (`F-7`):** (1) blur/close `#cmp-filter-input` -> `#cmp-folder-table`; (2) cancel active worker (`_folder_cancel`/`_file_cancel`/`_hex_cancel`) without closing screen; (3) return from file/hex view to folder table when `initial_kind == "folder"`; (4) dismiss returning `self.modified`.
  - **Hex navigation (`F-5`):** `PgDn`/`PgUp` step `offset +/- DEFAULT_HEX_WINDOW_BYTES` clamped to `[0, max(0, ((max_size - 1) // window_bytes) * window_bytes)]` with boundary notice; `]` passes `start_offset = current_hex_row_offset() + HEX_ROW_BYTES`; `[` passes `start_offset = current_hex_row_offset()`.
  - **Export source exclusivity (`F-5`):** Keeps `_file_result` populated after auto-routing binary/oversized files to `"hex"`, passes strictly ONE source (`folder_result` XOR `file_result`) to `CompareExportModal`, and refuses export with a non-blocking notice during active scan or when `_folder_result` is `cancelled=True` or `error is not None`.

---

## Group `app_shell` (`src/folio/app.py`, `src/folio/widgets.py`)

- `resolve_compare_targets(marked_paths: Sequence[str], *, dual_open: bool, pane_a_dir: str | None, pane_b_dir: str | None, active_dir: str | None) -> tuple[str, str, str]` in `src/folio/app.py` (`F-7`):
  - Returns `(resolution, left_path, right_path)` where `resolution` is `"folder"` | `"file"` | `"picker"` | `"mismatch"`.
  - Validates live `os.lstat` / `safe_stat` (refusing missing paths and symlinks cleanly so vanished/symlinked marked items fall back to `"mismatch"` / `"picker"` rather than launching on broken paths).
  - Priority: (1) exactly 2 marked items (`both regular dirs -> "folder"`, `both regular files -> "file"`, `mixed or invalid -> "mismatch"`), (2) `dual_open` with 2 valid dirs -> `"folder"`, (3) fallback -> `"picker"` pre-filled with `active_dir`.
- `FolioApp.action_compare(self) -> None` in `src/folio/app.py`:
  - Bound to `Binding("C", "compare", "Compare", show=False)` and listed in `FolioCommands`.
  - Blocked when `isinstance(self.screen, ModalScreen)` or `isinstance(self.focused, Input)`.
  - On `CompareScreen` dismiss with `modified=True`, logs event and calls `self.action_rescan(force=True)`.
- `KeyLegendBar.render` in `src/folio/widgets.py` (`F-7`):
  - When `marked_n == 2`, inserts `("C", "Cmp")` after `c`/`m`/`z` in `mpairs` and packs with `_pack_chips(mpairs, max(1, content_w - cell_len(badge_txt) - 1))` so zero overflow occurs across widths `80..200` while preserving `Copy`/`Move`/`Zip` and leaving `TopBar` (`len(_action_spans) == 2`) completely untouched.
