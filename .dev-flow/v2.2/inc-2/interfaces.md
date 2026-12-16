# Frozen Interfaces — folio v2.2 inc-2 (Fast File/Hex Diff Engine & Atomic Compare Exporters)

Updated after Stage E3 design & security review (`F-1` through `F-9`).

## Scope (2 source files — well within 4-source-file increment cap)
1. `src/folio/compare_file.py` (NEW — Group `diff`, pure stdlib + `folio.fs_safe` + `folio.compare_folder`, zero Textual/Rich imports)
2. `src/folio/compare_export.py` (NEW — Group `export`, pure stdlib + `folio.fs_safe` + `folio.compare_folder` + `folio.compare_file`, zero Textual/Rich imports)

---

## Group `diff` (`src/folio/compare_file.py`)

### Constants & Bounds
```python
DEFAULT_MAX_TEXT_BYTES: int = 8 * 1024 * 1024       # 8 MiB default text-diff ceiling
MAX_TEXT_BYTES_CAP: int = 64 * 1024 * 1024          # 64 MiB hard ceiling
DEFAULT_MAX_INTRALINE_CHARS: int = 4096             # cap per line for intra-line char diff
MAX_INTRALINE_CHARS_CAP: int = 65536
MAX_MATCHER_BLOCK_AREA: int = 250_000               # F-1: O(N^3) guard on inter-anchor SequenceMatcher blocks
MAX_INTRALINE_AREA: int = 65_536                    # F-1: O(N^3) guard on char SequenceMatcher
DEFAULT_HEX_WINDOW_BYTES: int = 65536               # 64 KB binary hex window
MAX_HEX_WINDOW_BYTES: int = 1024 * 1024             # 1 MiB hard hex window cap
HEX_ROW_BYTES: int = 16
DEFAULT_BINARY_SCAN_CHUNK: int = 65536
DEFAULT_UNIFIED_CONTEXT: int = 3
MAX_UNIFIED_CONTEXT: int = 100

VALID_HUNK_DIRECTIONS: frozenset[str] = frozenset({"left_to_right", "right_to_left"})
VALID_STEP_DIRECTIONS: frozenset[str] = frozenset({"next", "prev"})
```

### Immutable Data Contracts (`@dataclass(frozen=True, slots=True)`)
```python
@dataclass(frozen=True, slots=True)
class FileDiffOptions:
    ignore_whitespace: bool = False
    ignore_case: bool = False
    ignore_eol: bool = False
    max_text_bytes: int = DEFAULT_MAX_TEXT_BYTES
    max_intraline_chars: int = DEFAULT_MAX_INTRALINE_CHARS
    context_lines: int = DEFAULT_UNIFIED_CONTEXT
    follow_symlinks: bool = False


@dataclass(frozen=True, slots=True)
class FileDiffLine:
    kind: str                  # "equal" | "replace" | "delete" | "insert"
    left_lineno: int | None    # 1-based line number on left or None
    right_lineno: int | None   # 1-based line number on right or None
    left_text: str             # display text (trailing \r\n / \n / \r stripped)
    right_text: str            # display text (trailing \r\n / \n / \r stripped)
    hunk_id: int               # 0 for equal, 1..H for non-equal rows


@dataclass(frozen=True, slots=True)
class FileDiffHunk:
    hunk_id: int               # 1-based contiguous hunk index
    row_start: int             # 0-based start index in FileDiffResult.lines
    row_end: int               # 0-based exclusive end index in FileDiffResult.lines
    left_start: int            # 0-based start index in left raw lines
    left_end: int              # 0-based exclusive end index in left raw lines
    right_start: int           # 0-based start index in right raw lines
    right_end: int             # 0-based exclusive end index in right raw lines


@dataclass(frozen=True, slots=True)
class FileDiffResult:
    left_path: str
    right_path: str
    status: str                # "ok" | "identical" | "binary" | "oversized" | "link" | "error"
    lines: tuple[FileDiffLine, ...]
    hunks: tuple[FileDiffHunk, ...]
    left_line_count: int
    right_line_count: int
    added_lines: int
    deleted_lines: int
    replaced_lines: int
    left_size: int | None
    right_size: int | None
    left_encoding: str         # "utf-8" | "utf-8-sig" | "latin-1" | ""
    right_encoding: str
    left_eol: str              # "LF" | "CRLF" | "CR" | "MIXED" | "NONE"
    right_eol: str
    elapsed_s: float
    error: str | None = None
    bytes_read: int = 0                        # F-5: exact raw bytes read from disk
    context_lines: int = DEFAULT_UNIFIED_CONTEXT  # F-4: carries FileDiffOptions.context_lines
    left_has_trailing_newline: bool = True     # F-4: for '\ No newline at end of file'
    right_has_trailing_newline: bool = True    # F-4: for '\ No newline at end of file'
    left_sha256: str = ""                      # F-2: full raw-byte SHA-256 for stale-edit guard
    right_sha256: str = ""                     # F-2: full raw-byte SHA-256 for stale-edit guard


@dataclass(frozen=True, slots=True)
class HexDiffRow:
    offset: int                # 16-byte aligned byte offset
    left_bytes: bytes          # 0..16 bytes
    right_bytes: bytes         # 0..16 bytes
    diff_mask: tuple[bool, ...] # len == max(len(left_bytes), len(right_bytes)) (F-8)
    left_ascii: str            # printable ASCII (0x20..0x7E) else '.'
    right_ascii: str


@dataclass(frozen=True, slots=True)
class HexDiffResult:
    left_path: str
    right_path: str
    status: str                # "ok" (changed_bytes > 0) | "identical_window" (changed_bytes == 0) | "link" | "error"
    offset: int                # 16-byte aligned start offset
    window_bytes: int
    left_total_size: int
    right_total_size: int
    bytes_read: int
    changed_bytes: int
    rows: tuple[HexDiffRow, ...]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class HunkCopyResult:
    ok: bool
    direction: str             # "left_to_right" | "right_to_left"
    hunk_id: int
    target_path: str
    bytes_written: int
    preserved_eol: str         # "LF" | "CRLF"
    error: str | None = None
```

### Public Functions (`src/folio/compare_file.py`)
- `compare_text_files(left_path: str | Path, right_path: str | Path, options: FileDiffOptions | None = None) -> FileDiffResult` (`F-1`, `F-2`, `F-4`, `F-5`):
  - Validates `options` using strict-int (`not isinstance(..., bool)`) checks (`1 <= max_text_bytes <= MAX_TEXT_BYTES_CAP`, `1 <= max_intraline_chars <= MAX_INTRALINE_CHARS_CAP`, `0 <= context_lines <= MAX_UNIFIED_CONTEXT`, bool flags) and both paths (`is_valid_path_input`).
  - Opens both files via descriptor-safe `_open_regular_file(path, follow_symlinks=options.follow_symlinks)`. Maps `ELOOP` -> `status="link"`, non-regular/OS error -> `status="error"` (sanitized via `_sanitize_error_text`).
  - Rejects `st_size > max_text_bytes` BEFORE reading (`status="oversized"`, `bytes_read=0`); reads strictly `<= max_text_bytes + 1` bytes to catch concurrent growth past cap (`status="oversized"`). Records exact `bytes_read`.
  - Checks `b"\x00"` in raw bytes -> `status="binary"` without text decoding.
  - Computes `left_sha256` / `right_sha256` on the bounded raw bytes already read (`F-2`).
  - Decodes UTF-8 strictly (`utf-8-sig` ONLY when `raw.startswith(b"\xef\xbb\xbf")` AND UTF-8 decodes cleanly; otherwise `utf-8`, fallback `latin-1` — never stripping BOM bytes on `latin-1` fallback, `F-5`).
  - Splits lines STRICTLY on `\r\n`, `\n`, or `\r` (NEVER `str.splitlines()`, preserving `\x0b`, `\x0c`, `\x85`, `\u2028`, `\u2029` inside line bodies, `F-5`). Records `left_eol`/`right_eol` and `left_has_trailing_newline`/`right_has_trailing_newline` (`True` for empty files so `git apply` doesn't emit spurious markers on empty files).
  - Normalizes comparison keys on line body (`ignore_whitespace` collapses horizontal whitespace `[ \t]+` and strips leading/trailing horizontal whitespace; `ignore_case` applies `.casefold()`) BEFORE re-attaching preserved EOL when `not ignore_eol` (`F-5`).
  - **Iterative bounded anchor-split alignment (`F-1`):**
    - Uses an explicit iterative stack (no recursion limit).
    - Trims common prefix & suffix in `O(N)`.
    - Finds unique matching lines (count 1 on left & right) and their LIS (`O(K log K)` via `bisect`), pushing inter-anchor gaps onto the stack.
    - When a gap has zero unique anchors: if `len(a) * len(b) <= MAX_MATCHER_BLOCK_AREA` (`250_000`), runs `difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()`; otherwise emits a single deterministic linear block opcode (`replace` / `delete` / `insert`) in `O(len(a) + len(b))` time, guaranteeing sub-15 ms worst-case latency!
  - Unequal `replace` blocks pair `min(left_n, right_n)` `"replace"` rows followed by excess `"delete"` or `"insert"` rows within the same 1-based `hunk_id` (`F-5`).
  - Sets `status="identical"` when `len(hunks) == 0` else `"ok"`.

- `compute_intraline_spans(left_text: str, right_text: str, *, max_chars: int = DEFAULT_MAX_INTRALINE_CHARS) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]` (`F-1`, `F-9`):
  - Enforces strict-int `1 <= max_chars <= MAX_INTRALINE_CHARS_CAP` (returns `((), ())` on invalid/bool or `len(left_text) > max_chars` or `len(right_text) > max_chars` or `left_text == right_text`).
  - Trims common character prefix and suffix in `O(L)` first.
  - If `len(mid_l) * len(mid_r) <= MAX_INTRALINE_AREA` (`65_536`), runs exact `SequenceMatcher(None, mid_l, mid_r, autojunk=False).get_opcodes()` returning sorted non-overlapping half-open `(start, end)` pairs.
  - If `len(mid_l) * len(mid_r) > MAX_INTRALINE_AREA`, emits the single trimmed middle span (`((prefix, len(left_text) - suffix),)` / `((prefix, len(right_text) - suffix),)`) in `O(L)` time with zero cubic stall (`F-1`).

- `format_unified_diff(result: FileDiffResult, *, context_lines: int | None = None, left_label: str | None = None, right_label: str | None = None) -> tuple[str, ...]` (`F-4`):
  - Uses `result.context_lines` when `context_lines is None`, validating strict-int `0 <= ctx <= MAX_UNIFIED_CONTEXT` (returns `()` if invalid or `result.status != "ok"` or `len(result.hunks) == 0`).
  - Merges adjacent hunks whose context windows overlap or touch into single unified `@@` hunks.
  - Emits accurate `git apply`-compatible `@@ -l_start,l_count +r_start,r_count @@` headers (using preceding 1-based line `l_start` when `l_count == 0`, `0` when inserting at top of file).
  - Emits `\ No newline at end of file` immediately after the final left/right line when `not left_has_trailing_newline` / `not right_has_trailing_newline` and that final line appears in the hunk (`F-4`).
  - Defaults `left_label`/`right_label` to `"a/" + basename` / `"b/" + basename` (or `result.left_path` / `result.right_path` stripped of `\r`/`\n`/`\x00`, git C-quoting paths containing `\t`, `"`, or `\\`).

- `step_hunk_index(hunks: Sequence[FileDiffHunk], current_row: int, direction: str = "next", *, wrap: bool = True) -> int | None` (`F-9`):
  - Validates strict-int `current_row` and `direction in VALID_STEP_DIRECTIONS`; returns `None` if invalid or `hunks` is empty.
  - `"next"`: smallest `h.row_start > current_row` (or `hunks[0].row_start` if `wrap` else `None`).
  - `"prev"`: largest `h.row_start < current_row` (or `hunks[-1].row_start` if `wrap` else `None`).

- `compare_binary_window(left_path: str | Path, right_path: str | Path, *, offset: int = 0, window_bytes: int = DEFAULT_HEX_WINDOW_BYTES, follow_symlinks: bool = False) -> HexDiffResult` (`F-8`):
  - Validates strict-int `offset >= 0`, strict-int `1 <= window_bytes <= MAX_HEX_WINDOW_BYTES`, bool `follow_symlinks`, valid paths.
  - Aligns `aligned_offset = (offset // HEX_ROW_BYTES) * HEX_ROW_BYTES`.
  - Uses descriptor-safe `_open_regular_file` with guaranteed FD cleanup on partial-open failure.
  - Seeks to `min(aligned_offset, total_size)`, reads at most `window_bytes` per file, emits 16-byte `HexDiffRow` rows (`len(diff_mask) == max(len(left_bytes), len(right_bytes))`), returns `status="ok"` when `changed_bytes > 0` else `status="identical_window"`.

- `find_next_binary_diff_offset(left_path: str | Path, right_path: str | Path, *, start_offset: int = 0, direction: str = "next", chunk_bytes: int = DEFAULT_BINARY_SCAN_CHUNK, follow_symlinks: bool = False, cancel_event: threading.Event | None = None) -> int | None` (`F-8`):
  - Validates strict-int `start_offset >= 0`, `direction in VALID_STEP_DIRECTIONS`, strict-int `1 <= chunk_bytes <= MAX_HEX_WINDOW_BYTES`, bool `follow_symlinks`, valid paths.
  - Forward (`"next"`): inclusive scan over `[start_offset, max(left_size, right_size))`; any byte in `[min_size, max_size)` counts as differing; returns `(first_diff_byte // 16) * 16` or `None`.
  - Backward (`"prev"`): strictly exclusive scan over `[0, min(start_offset, max(left_size, right_size)))` (returns `None` if `start_offset == 0`); finds the last differing byte `< start_offset` (including unequal-length tail bytes) and returns `(last_diff_byte // 16) * 16` or `None`.
  - Honors `cancel_event` on every chunk; closes both descriptors in `finally`.

- `apply_hunk_copy(diff_result: FileDiffResult, hunk_id: int, direction: str) -> HunkCopyResult` (`F-2`):
  - Validates `direction in VALID_HUNK_DIRECTIONS`, `diff_result.status == "ok"`, strict-int `hunk_id` (`not isinstance(hunk_id, bool)`) in `1..len(diff_result.hunks)`.
  - Opens destination via `_open_regular_file(dst_path, follow_symlinks=False)` (atomic `O_NOFOLLOW`, refuses symlinks/reparse points/FIFOs, bounded at `MAX_TEXT_BYTES_CAP`), captures `dst_mode = stat.S_IMODE(st.st_mode)`, reads raw bytes, verifies full-file SHA-256 matches `diff_result.right_sha256` (or `left_sha256`) so stale edits are ALWAYS refused even on pure-insertion hunks (`F-2`).
  - Splits destination raw text strictly on `\r\n`/`\n`/`\r` keeping per-line EOLs verbatim for untouched lines, preserves destination encoding (`utf-8-sig` BOM, `utf-8`, `latin-1`) and dominant EOL (`CRLF` vs `LF`, falling back to source EOL or `LF` when dest is `"NONE"`), handles EOF missing-newline seams cleanly (appends dominant EOL before inserted lines after an unterminated final line; emits `b""` if all lines deleted).
  - Writes encoded bytes to sibling temp file in `dst_parent`, applies `os.chmod(tmp_fd, dst_mode)` on POSIX before closing, re-checks `os.lstat` symlink refusal right before `os.replace`, cleans up temp file on any error, and returns sanitized `HunkCopyResult(ok=False, error=...)` on any encode/OS/stale/symlink error without raising.

---

## Group `export` (`src/folio/compare_export.py`)

### Constants & Bounds
```python
VALID_EXPORT_FORMATS: frozenset[str] = frozenset({"html", "markdown", "csv", "unified_diff"})
VALID_EXPORT_SCOPES: frozenset[str] = frozenset({"diff_only", "all"})
FORMAT_EXTENSIONS: dict[str, str] = {
    "html": ".html",
    "markdown": ".md",
    "csv": ".csv",
    "unified_diff": ".diff",
}
DEFAULT_MAX_INLINE_FILE_BYTES: int = 1024 * 1024
DEFAULT_MAX_TOTAL_INLINE_BYTES: int = 8 * 1024 * 1024
MAX_INLINE_BUDGET_CAP: int = 64 * 1024 * 1024
CSV_COLUMNS: tuple[str, ...] = (
    "rel_path",
    "status",
    "phase",
    "left_size",
    "right_size",
    "left_mtime",
    "right_mtime",
    "left_kind",
    "right_kind",
    "is_binary_hint",
    "error",
)
```

### Immutable Data Contracts (`@dataclass(frozen=True, slots=True)`)
```python
@dataclass(frozen=True, slots=True)
class ExportOptions:
    fmt: str = "html"
    scope: str = "diff_only"                   # "diff_only" selects row.status != "same" (F-6)
    include_inline_diffs: bool = True
    max_inline_file_bytes: int = DEFAULT_MAX_INLINE_FILE_BYTES
    max_total_inline_bytes: int = DEFAULT_MAX_TOTAL_INLINE_BYTES
    diff_options: FileDiffOptions | None = None


@dataclass(frozen=True, slots=True)
class ExportResult:
    ok: bool
    fmt: str
    output_path: str
    bytes_written: int
    rows_exported: int
    inline_diffs_embedded: int
    inline_diffs_skipped: int
    error: str | None = None
```

### Public Functions (`src/folio/compare_export.py`)
- `suggest_export_filename(left_root: str, right_root: str, fmt: str = "html", *, timestamp: str | None = None) -> str` (`F-7`):
  - Extracts final non-empty segment splitting on BOTH `/` and `\`, sanitizes to `[A-Za-z0-9._-]` (stripping `..` and leading/trailing dots, capped at 32 chars, falling back to `"left"` / `"right"` if empty or Windows reserved device name).
  - Sanitizes caller-supplied `timestamp` to `[A-Za-z0-9_-]` (capped at 32 chars; falls back to UTC `YYYYMMDD_HHMMSS` if `None` or empty after sanitization).
  - Maps `fmt` via `FORMAT_EXTENSIONS.get(fmt, ".txt")`.

- `render_compare_html(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]` (`F-6`, `F-9`):
  - Standalone offline HTML (`<!DOCTYPE html>...</html>`) with zero external URLs (`http://`, `https://`, `//`) and zero `<script>` tags.
  - Selects rows for `scope="diff_only"` via `row.status != "same"` (`F-6`).
  - Slices raw intra-line text by `(start, end)` BEFORE `html.escape(..., quote=True)` (`F-9`).
  - Handles non-`"ok"` `FileDiffResult` (`identical`, `binary`, `oversized`, `link`, `error`) and `FolderCompareResult(error=...)` cleanly with structured notices (`F-6`).
  - Caps inline diffs per file (`min(diff_opts.max_text_bytes, max_inline_file_bytes)`, `follow_symlinks=False`, skipping `is_dir`/`is_link`/`is_binary_hint`) and stops embedding once cumulative rendered UTF-8 inline bytes would exceed `max_total_inline_bytes` (`F-6`).

- `render_compare_markdown(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]` (`F-6`, `F-9`):
  - Strips `\r`/`\n` from header metadata, escapes `\`, `|`, `<`, `>`, backticks, and newlines in table cells, uses dynamic backtick fences longer than any backtick run in embedded diff blocks, and enforces per-file + total rendered UTF-8 inline budgets.

- `render_compare_csv(folder_result: FolderCompareResult, *, options: ExportOptions | None = None) -> tuple[str, int]` (`F-6`):
  - RFC-4180 UTF-8 CSV (`lineterminator="\r\n"`) with `CSV_COLUMNS`, applying `scope="diff_only"` (`row.status != "same"`).
  - Neutralizes CWE-1236 formula triggers (`=`, `+`, `-`, `@`, `\t`, `\r`, `\n`, including when preceded by leading whitespace) on ALL string columns (`rel_path`, `status`, `phase`, `left_kind`, `right_kind`, `error`) by prefixing `"'"`.
  - Serializes `left_size`/`right_size` as integer strings or `""`, `left_mtime`/`right_mtime` as UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`) or `""`, `is_binary_hint` as `"true"`/`"false"`.

- `render_compare_unified_diff(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]` (`F-4`, `F-6`):
  - Emits `git apply`-compatible patches (`--- a/<rel>` / `+++ b/<rel>`, `--- /dev/null` for `right_only`, `+++ /dev/null` for `left_only`, valid `@@` hunks, `\ No newline at end of file` markers, C-quoted special paths with `\r`/`\n`/`\x00` stripped).
  - Emits safe `# Skipped: <rel> (<reason>)` comments for binary, oversized, symlink, directory, or budget-exceeded entries without crashing; when `include_inline_diffs=False`, emits header summary comments only (`inline_diffs_embedded == 0`).

- `export_compare_report(output_path: str | Path, *, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> ExportResult` (`F-3`, `F-6`):
  - Validates `options` (strict-int budgets in `0..MAX_INLINE_BUDGET_CAP`, bool `include_inline_diffs`, valid `fmt`/`scope`, valid nested `diff_options`), rejects missing source OR dual-source (`folder_result` AND `file_result` both set), rejects `fmt="csv"` without `folder_result`.
  - Validates `output_path` WITHOUT calling `Path.resolve()`/`safe_resolve()` before symlink checks (`F-3`):
    - Rejects empty/whitespace/NUL paths, trailing `/` or `\` separators, unexpandable `~` (`RuntimeError`), and Windows reserved device basenames (`CON`, `PRN`, `AUX`, `NUL`, `COM1`..`COM9`, `LPT1`..`LPT9`).
    - Normalizes with `os.path.abspath(expanded)` so bare relative names (`"report.html"`) have valid `parent = os.path.dirname(abs_dst)`.
    - Calls `os.lstat(native_dst)` (catching only `FileNotFoundError`), refusing `S_ISLNK`, NTFS reparse points, `S_ISDIR`, and any non-regular special file (`not S_ISREG`).
    - Verifies `parent` is an existing directory.
  - Writes UTF-8 bytes to a sibling temp file in `parent`, closes FD before `os.replace` (Windows safe), re-checks `os.lstat` symlink refusal right before `os.replace`, cleans up temp file on any error, and returns `abs_dst` (never raw `\\?\`).
