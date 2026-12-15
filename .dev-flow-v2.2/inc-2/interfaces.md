# Frozen Interfaces — folio v2.2 inc-2 (Fast File/Hex Diff Engine & Atomic Compare Exporters)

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
    left_text: str             # display text (trailing EOL stripped)
    right_text: str            # display text (trailing EOL stripped)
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
    left_encoding: str
    right_encoding: str
    left_eol: str              # "LF" | "CRLF" | "CR" | "MIXED" | "NONE"
    right_eol: str
    elapsed_s: float
    error: str | None = None


@dataclass(frozen=True, slots=True)
class HexDiffRow:
    offset: int                # 16-byte aligned byte offset
    left_bytes: bytes          # 0..16 bytes
    right_bytes: bytes         # 0..16 bytes
    diff_mask: tuple[bool, ...]
    left_ascii: str            # printable ASCII (0x20..0x7E) else '.'
    right_ascii: str


@dataclass(frozen=True, slots=True)
class HexDiffResult:
    left_path: str
    right_path: str
    status: str                # "ok" | "identical_window" | "link" | "error"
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
- `compare_text_files(left_path: str | Path, right_path: str | Path, options: FileDiffOptions | None = None) -> FileDiffResult`
  - Validates `options` (strict int/bool bounds, `1 <= max_text_bytes <= MAX_TEXT_BYTES_CAP`, `1 <= max_intraline_chars <= MAX_INTRALINE_CHARS_CAP`, `0 <= context_lines <= MAX_UNIFIED_CONTEXT`) and both paths (`is_valid_path_input`).
  - Opens both files via descriptor-safe `_open_regular_file(path, follow_symlinks=options.follow_symlinks)` (POSIX `O_NOFOLLOW | O_NONBLOCK`, `fstat` `S_ISREG`, Windows reparse check). Maps `ELOOP` -> `status="link"`, non-regular/OS error -> `status="error"` (sanitized via `_sanitize_error_text`).
  - Rejects `st_size > max_text_bytes` BEFORE reading (`status="oversized"`); reads strictly `<= max_text_bytes + 1` bytes to catch concurrent growth past cap (`status="oversized"`).
  - Checks `b"\x00"` in raw bytes -> `status="binary"` without text decoding.
  - Decodes UTF-8 (`utf-8-sig` on BOM, else `utf-8`, fallback `latin-1`), classifies dominant EOL (`LF`, `CRLF`, `CR`, `MIXED`, `NONE`).
  - Normalizes comparison keys using `ignore_eol`, `ignore_whitespace` (collapses/strips horizontal whitespace runs), and `ignore_case` (`.casefold()`), keeping original raw line text (without trailing EOL) in `FileDiffLine.left_text` / `right_text`.
  - Runs fast anchor-split alignment: common prefix/suffix trim -> unique matching line LIS anchors (`O(K log K)`) -> `difflib.SequenceMatcher(None, ..., autojunk=False)` on bounded inter-anchor blocks only.
  - Emits aligned `FileDiffLine` rows, contiguous 1-based `FileDiffHunk` spans, exact `added_lines`/`deleted_lines`/`replaced_lines`, and `status="identical"` when `len(hunks) == 0` else `"ok"`.

- `compute_intraline_spans(left_text: str, right_text: str, *, max_chars: int = DEFAULT_MAX_INTRALINE_CHARS) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]`
  - Lazy viewport-only character highlight spans `(left_spans, right_spans)` as sorted non-overlapping half-open `(start, end)` pairs.
  - Returns `((), ())` when `left_text == right_text`, `max_chars < 1`, or either string exceeds `max_chars`.

- `format_unified_diff(result: FileDiffResult, *, context_lines: int | None = None, left_label: str | None = None, right_label: str | None = None) -> tuple[str, ...]`
  - Emits standard unified diff lines (`--- <left_label>`, `+++ <right_label>`, `@@ -l_start,l_count +r_start,r_count @@`, `' '`/`'-'`/`'+'` body lines) with stripped CR/LF header labels.
  - Returns `()` when `result.status not in {"ok", "identical"}` or `len(result.hunks) == 0` or invalid negative `context_lines`.

- `step_hunk_index(hunks: Sequence[FileDiffHunk], current_row: int, direction: str = "next", *, wrap: bool = True) -> int | None`
  - Returns target `row_start` for `"next"` or `"prev"`, wrapping when `wrap=True`, or `None` when `hunks` is empty or `direction` invalid.

- `compare_binary_window(left_path: str | Path, right_path: str | Path, *, offset: int = 0, window_bytes: int = DEFAULT_HEX_WINDOW_BYTES, follow_symlinks: bool = False) -> HexDiffResult`
  - Validates paths, strict int `offset >= 0`, `1 <= window_bytes <= MAX_HEX_WINDOW_BYTES`, bool `follow_symlinks`.
  - Aligns `aligned_offset = (offset // HEX_ROW_BYTES) * HEX_ROW_BYTES`.
  - Uses descriptor-safe `_open_regular_file`, seeks to `min(aligned_offset, total_size)`, reads at most `window_bytes` per file (`bytes_read <= 2 * window_bytes`), emits 16-byte `HexDiffRow` rows with per-byte `diff_mask` and safe printable ASCII.

- `find_next_binary_diff_offset(left_path: str | Path, right_path: str | Path, *, start_offset: int = 0, direction: str = "next", chunk_bytes: int = DEFAULT_BINARY_SCAN_CHUNK, follow_symlinks: bool = False, cancel_event: threading.Event | None = None) -> int | None`
  - Validates paths, `start_offset >= 0`, `direction in VALID_STEP_DIRECTIONS`, `1 <= chunk_bytes <= MAX_HEX_WINDOW_BYTES`.
  - Streams sequentially in `chunk_bytes` windows (forward from `start_offset`, or backward from `min(start_offset, max_size)` down to `0`), honoring `cancel_event`, returning the 16-byte aligned offset of the first (forward) or last (backward) differing byte, or `None` if identical/cancelled/invalid.

- `apply_hunk_copy(diff_result: FileDiffResult, hunk_id: int, direction: str) -> HunkCopyResult`
  - Validates `direction in VALID_HUNK_DIRECTIONS`, `diff_result.status == "ok"`, `1 <= hunk_id <= len(diff_result.hunks)`.
  - Refuses symlink or reparse-point destination (`os.lstat`) and non-regular files without modifying destination.
  - Re-reads destination cleanly, verifies destination still matches the expected hunk line slice (guards against stale external edits), splices ONLY the selected hunk's source lines preserving destination's dominant EOL (`CRLF` vs `LF`) and trailing newline presence, writes atomically via sibling temp file + `os.replace`, and cleans up temp file on error.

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
    scope: str = "diff_only"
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
- `suggest_export_filename(left_root: str, right_root: str, fmt: str = "html", *, timestamp: str | None = None) -> str`
  - Sanitizes left/right root basenames to `[A-Za-z0-9._-]` slugs (capped at 32 chars, no `..`, no control chars), appends timestamp (`YYYYMMDD_HHMMSS` UTC if omitted) and canonical format extension from `FORMAT_EXTENSIONS`.

- `render_compare_html(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]`
  - Generates 100% offline standalone HTML (zero `http://`, `https://`, or `//` resource URLs) with full `html.escape(..., quote=True)` on every path, filename, error, and line, summary stats, scoped row table, and budget-capped inline diffs.
  - Returns `(html_text, rows_exported, inline_diffs_embedded, inline_diffs_skipped)`.

- `render_compare_markdown(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]`
  - Generates structured Markdown with header metadata, status summary table, pipe/backslash/newline-escaped row table, and budget-capped dynamically-fenced unified diff blocks.
  - Returns `(md_text, rows_exported, inline_diffs_embedded, inline_diffs_skipped)`.

- `render_compare_csv(folder_result: FolderCompareResult, *, options: ExportOptions | None = None) -> tuple[str, int]`
  - Generates RFC-4180 UTF-8 CSV with `CSV_COLUMNS`, applying CWE-1236 formula-injection neutralization (prefixing `'` when a string cell or its left-stripped text starts with `=`, `+`, `-`, `@`, `\t`, `\r`, `\n`).
  - Returns `(csv_text, rows_exported)`.

- `render_compare_unified_diff(*, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> tuple[str, int, int, int]`
  - Generates `git apply`-compatible unified patch text (`--- a/<rel>`, `+++ b/<rel>`, valid `@@` hunks) with CR/LF/NUL-sanitized header paths and non-crashing skip notices for binary, oversized, or budget-exceeded entries.
  - Returns `(patch_text, rows_exported, inline_diffs_embedded, inline_diffs_skipped)`.

- `export_compare_report(output_path: str | Path, *, folder_result: FolderCompareResult | None = None, file_result: FileDiffResult | None = None, options: ExportOptions | None = None) -> ExportResult`
  - Validates options, source presence (`csv` requires `folder_result`), and destination path (rejects empty/whitespace/NUL, existing symlink/reparse point, existing directory, missing parent dir) without writing anything on failure.
  - Renders report and commits atomically via sibling temp file + `os.replace` (with pre-replace symlink guard and guaranteed temp cleanup on error).
