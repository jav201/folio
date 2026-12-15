# Frozen Interfaces — folio v2.2 inc-1 (Fast Progressive Folder Compare Engine)

## Scope (1 source file — well within 4-source-file increment cap)
1. `src/folio/compare_folder.py` (NEW — Group `core`, pure stdlib + `folio.fs_safe`, zero Textual/Rich imports)

## Constants & Type Aliases (`src/folio/compare_folder.py`)

```python
DEFAULT_EDGE_BYTES: int = 4096
DEFAULT_CHUNK_BYTES: int = 65536
DEFAULT_MTIME_TOLERANCE_S: float = 2.0
DEFAULT_MAX_DEPTH: int = 64
DEFAULT_MAX_ENTRIES: int = 200_000
DEFAULT_MAX_WORKERS: int = 4
DEFAULT_PROGRESS_INTERVAL_S: float = 0.05

VALID_COMPARE_MODES: frozenset[str] = frozenset({"fast", "content", "size_only"})
VALID_FILTER_KINDS: frozenset[str] = frozenset(
    {"all", "diff", "left_only", "right_only", "same", "errors"}
)
DIFF_STATUSES: frozenset[str] = frozenset({"diff_size", "diff_content", "type_mismatch"})
```

## Immutable Data Contracts (`@dataclass(frozen=True, slots=True)`)

```python
@dataclass(frozen=True, slots=True)
class FolderCompareOptions:
    mode: str = "fast"                        # "fast" | "content" | "size_only"
    edge_bytes: int = DEFAULT_EDGE_BYTES      # 4 KB head + 4 KB tail probe
    chunk_bytes: int = DEFAULT_CHUNK_BYTES    # 64 KB bounded streaming chunk
    mtime_tolerance_s: float = DEFAULT_MTIME_TOLERANCE_S
    follow_symlinks: bool = False
    case_sensitive: bool | None = None        # None -> os.name != "nt"
    exclude_patterns: tuple[str, ...] = ()
    max_depth: int = DEFAULT_MAX_DEPTH
    max_entries: int = DEFAULT_MAX_ENTRIES
    max_workers: int = DEFAULT_MAX_WORKERS
    progress_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S
    include_dirs: bool = False


@dataclass(frozen=True, slots=True)
class FolderCompareRow:
    rel_path: str                             # forward-slash normalized display path
    status: str                               # same | diff_size | diff_content | left_only | right_only | type_mismatch | link | error
    phase: str                                # meta-0B | size-0B | edge-4K | chunk-64K | link | error
    left_path: str | None
    right_path: str | None
    left_size: int | None
    right_size: int | None
    left_mtime: float | None
    right_mtime: float | None
    is_dir: bool = False
    is_link: bool = False
    is_binary_hint: bool = False
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FolderCompareProgress:
    phase: str                                # "walk" | "verify" | "done"
    discovered_entries: int
    verified_pairs: int
    total_pairs: int
    bytes_read: int
    zero_byte_skipped: int


@dataclass(frozen=True, slots=True)
class FolderCompareResult:
    left_root: str
    right_root: str
    mode: str
    rows: tuple[FolderCompareRow, ...]
    counts: dict[str, int]                    # keys: all, diff, diff_size, diff_content, type_mismatch, left_only, right_only, same, link, error
    bytes_read: int
    zero_byte_skipped: int
    elapsed_s: float
    effective_workers: int
    truncated: bool = False
    cancelled: bool = False
    error: str | None = None
```

## Public & Internal Functions (`src/folio/compare_folder.py`)

- `_sanitize_error_text(exc: BaseException | str) -> str`
  - Strips ANSI CSI/OSC sequences and C0/C1 control characters (`\x00-\x1f`, `\x7f-\x9f`), collapses whitespace, and caps to 200 characters.

- `_validate_root_dir(path: str | Path, *, is_remote_fn: Callable[[str | Path], bool] | None = None) -> tuple[str | None, bool, str | None]`
  - Returns `(resolved_root, is_remote, error_message)`.
  - Rejects empty, whitespace-only, or NUL-containing input via `is_valid_path_input`.
  - Checks `is_remote` via `(is_remote_fn or is_network_path)` plus non-blocking Linux `/proc/mounts` check when `is_remote_fn is None`.
  - Calls `os.stat(to_native_path(expanded))` inside `try/except (PermissionError, OSError, ValueError)` and verifies `stat.S_ISDIR(st.st_mode)`.
  - Never raises; returns sanitized error message on any failure.

- `_walk_tree_entries(root: str, options: FolderCompareOptions, *, cancel_event: threading.Event | None = None, on_discover: Callable[[int], None] | None = None) -> tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], bool, bool]`
  - Iterative (non-recursive) `os.scandir(to_native_path(cur_dir))` walk returning `(entries_by_key, error_rows, truncated, cancelled)`.
  - Never opens file contents.
  - Excludes entries whose name or forward-slash `rel_path` matches any glob in `options.exclude_patterns`.
  - Detects symbolic links and Windows NTFS reparse points (`is_symlink()`, `is_junction()` if present, or `st_file_attributes & 0x0400`) via `follow_symlinks=False`; when `options.follow_symlinks` is `False`, records `is_link=True` without descending into symlinked directories.
  - When `options.follow_symlinks` is `True`, tracks visited `(st_dev, st_ino)` to prevent symlink directory cycles.
  - Enforces `max_depth` (depth 0 = direct children of root) and `max_entries`; sets `truncated=True` when either limit prevents further traversal.
  - Isolates per-directory and per-entry `(PermissionError, OSError)` into sanitized `error` rows and continues scanning sibling entries.
  - Checks `cancel_event.is_set()` before every directory and periodically during entry loops.
  - Aligns keys by `rel_path.casefold()` when case-insensitive (`not case_sensitive`) and `rel_path` when case-sensitive, always storing forward-slash `rel_path`.

- `_compare_file_pair(rel_path: str, left: _ScannedEntry, right: _ScannedEntry, options: FolderCompareOptions, *, cancel_event: threading.Event | None = None) -> tuple[FolderCompareRow, int, bool]`
  - Returns `(row, bytes_read, zero_byte_skipped)`.
  - Symlink guard: if `(left.is_link or right.is_link)` and `not options.follow_symlinks`, returns `status="link"`, `phase="link"`, `bytes_read=0`, `zero_byte_skipped=True` without opening either file.
  - Tier 0 (`0 B` read):
    - `left.size != right.size` -> `status="diff_size"`, `phase="size-0B"`, `zero_byte_skipped=True`.
    - `left.size == 0` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
    - `options.mode == "size_only"` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
    - `options.mode == "fast"` and `abs(left.mtime - right.mtime) <= options.mtime_tolerance_s` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
  - Tier 1 (when `edge_bytes > 0` and `size > 2 * edge_bytes`):
    - Reads first `edge_bytes` from each file, inspects `b"\x00"` in sampled bytes for `is_binary_hint`, short-circuits with `status="diff_content"`, `phase="edge-4K"` if head differs.
    - Checks `cancel_event`, seeks to `size - edge_bytes`, reads last `edge_bytes`, short-circuits with `status="diff_content"`, `phase="edge-4K"` if tail differs.
    - Proceeds to Tier 2 streaming ONLY the unverified interior `[edge_bytes, size - edge_bytes)`.
  - Tier 2 (bounded `chunk_bytes` streaming):
    - Streams remaining bytes in `chunk_bytes` chunks (with `b"\x00"` check on first read when Tier 1 was skipped), checking `cancel_event` each iteration and stopping immediately on the first differing chunk (`status="diff_content"`, `phase="chunk-64K"`).
    - All matching -> `status="same"`, `phase="chunk-64K"`.
  - Isolates `(PermissionError, OSError)` into sanitized `status="error"`, `phase="error"`.

- `compare_folders(left_root: str | Path, right_root: str | Path, options: FolderCompareOptions | None = None, *, cancel_event: threading.Event | None = None, on_progress: Callable[[FolderCompareProgress], None] | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None) -> FolderCompareResult`
  - Validates `options.mode` and both roots; returns structured error `FolderCompareResult` with `bytes_read=0` on any invalid option or root.
  - Sets `effective_workers = 1` if either root is classified as remote, else `max(1, int(options.max_workers))`.
  - Runs discovery, pairs entries (pruning descendants under `type_mismatch` directories; keeping empty one-sided directories as `is_dir=True` one-sided rows), runs Tier 0 triage immediately, verifies remaining pairs with bounded concurrency `effective_workers`, emits monotonic `FolderCompareProgress` updates, sorts rows deterministically by `(row.rel_path.casefold(), row.rel_path)`, and computes exact `counts` + `elapsed_s`.

- `filter_compare_rows(rows: Sequence[FolderCompareRow], *, kind: str = "all", query: str = "") -> tuple[FolderCompareRow, ...]`
  - Projects `rows` by status category (`all`, `diff`, `left_only`, `right_only`, `same`, `errors`) and optional case-insensitive substring match against `row.rel_path`, preserving original order without mutating `rows`.

## Downstream Consumers (Planned in `inc-2` and `inc-3`)
- **`inc-2` (`compare_export.py`)**: consumes `FolderCompareResult` (`left_root`, `right_root`, `mode`, `rows`, `counts`, `bytes_read`, `zero_byte_skipped`, `elapsed_s`, `truncated`, `cancelled`) and `filter_compare_rows` to emit HTML, Markdown, CSV, and Unified `.diff` reports.
- **`inc-3` (`compare_screen.py` — Option A Classic Modal)**: runs `compare_folders` in a Textual background worker with `cancel_event` and `on_progress`, renders `FolderCompareRow` fields (`rel_path`, `status`, `phase`, `left_size`, `right_size`, `left_mtime`, `right_mtime`, `is_dir`, `is_binary_hint`, `error`) in the symmetric `Left | Status | Right` table, and filters live via `filter_compare_rows`.
