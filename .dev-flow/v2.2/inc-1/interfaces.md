# Frozen Interfaces — folio v2.2 inc-1 (Fast Progressive Folder Compare Engine)

Updated after Stage E3 design & security review (`F-1` through `F-10`).

## Scope (1 source file — well within 4-source-file increment cap)
1. `src/folio/compare_folder.py` (NEW — Group `core`, pure stdlib + `folio.fs_safe`, zero Textual/Rich imports)

## Constants & Bounds (`src/folio/compare_folder.py`)

```python
DEFAULT_EDGE_BYTES: int = 4096
MAX_EDGE_BYTES: int = 16 * 1024 * 1024        # 16 MiB upper bound (F-3)
DEFAULT_CHUNK_BYTES: int = 65536
MAX_CHUNK_BYTES: int = 16 * 1024 * 1024       # 16 MiB upper bound (F-3)
DEFAULT_MTIME_TOLERANCE_S: float = 2.0
DEFAULT_MAX_DEPTH: int = 64
DEFAULT_MAX_ENTRIES: int = 200_000            # per-tree cap (F-9)
DEFAULT_MAX_WORKERS: int = 4
MAX_WORKERS_CAP: int = 32                     # thread exhaustion upper cap (F-3)
DEFAULT_PROGRESS_INTERVAL_S: float = 0.05

VALID_COMPARE_MODES: frozenset[str] = frozenset({"fast", "content", "size_only"})
VALID_FILTER_KINDS: frozenset[str] = frozenset(
    {"all", "diff", "left_only", "right_only", "same", "link", "error"}
)
DIFF_STATUSES: frozenset[str] = frozenset({"diff_size", "diff_content", "type_mismatch"})
```

## Immutable Data Contracts (`@dataclass(frozen=True, slots=True)`)

```python
@dataclass(frozen=True, slots=True)
class FolderCompareOptions:
    mode: str = "fast"                        # "fast" | "content" | "size_only"
    edge_bytes: int = DEFAULT_EDGE_BYTES      # 0 <= edge_bytes <= MAX_EDGE_BYTES
    chunk_bytes: int = DEFAULT_CHUNK_BYTES    # 1 <= chunk_bytes <= MAX_CHUNK_BYTES
    mtime_tolerance_s: float = DEFAULT_MTIME_TOLERANCE_S   # finite >= 0.0
    follow_symlinks: bool = False
    case_sensitive: bool | None = None        # None -> os.name != "nt"
    exclude_patterns: tuple[str, ...] = ()
    max_depth: int = DEFAULT_MAX_DEPTH        # >= 0
    max_entries: int = DEFAULT_MAX_ENTRIES    # >= 1 (per-tree)
    max_workers: int = DEFAULT_MAX_WORKERS    # >= 1 (capped at MAX_WORKERS_CAP)
    progress_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S  # finite >= 0.0
    # Note (F-6): speculative include_dirs flag removed; empty one-sided dirs are
    # always emitted as is_dir=True one-sided rows, shared dirs are traversed.


@dataclass(frozen=True, slots=True)
class FolderCompareRow:
    rel_path: str                             # forward-slash joined relative display path
    status: str                               # same | diff_size | diff_content | left_only | right_only | type_mismatch | link | error
    phase: str                                # meta-0B | size-0B | edge-4K | chunk-64K | link | error
    left_path: str | None
    right_path: str | None
    left_size: int | None
    right_size: int | None
    left_mtime: float | None
    right_mtime: float | None
    left_kind: str | None = None              # "file" | "dir" | "link" | None (F-6)
    right_kind: str | None = None             # "file" | "dir" | "link" | None (F-6)
    is_dir: bool = False
    is_link: bool = False
    is_binary_hint: bool = False              # Tier 1/2 sampled NUL-byte hint only; False on Tier 0 rows (F-10)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FolderCompareProgress:
    phase: str                                # "walk" | "verify" | "done"
    discovered_entries: int
    verified_pairs: int                       # Tier 0 skipped + completed Tier 1/2 pairs (0 <= zero_byte_skipped <= verified_pairs <= total_pairs)
    total_pairs: int                          # total paired file entries (Tier 0 + Tier 1/2)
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

- `_sanitize_error_text(exc: BaseException | str) -> str` (`F-10`):
  - Matches `folio`'s 4-stage ANSI/control stripper: removes OSC (`\x1b]...\x07|\x1b\\`), DCS (`\x1bP...\x1b\\`), CSI (`\x1b\[[0-?]*[ -/]*[@-~]`), 2-byte ESC (`\x1b[@-Z\\-_]`), and C0/C1 control characters (`[\x00-\x1f\x7f-\x9f]`); collapses whitespace and caps length at 200 chars.

- `_validate_options(options: FolderCompareOptions) -> str | None` (`F-3`):
  - Returns `None` if valid, else a sanitized error string.
  - Validates:
    - `options.mode in VALID_COMPARE_MODES`
    - `isinstance(options.chunk_bytes, int) and not isinstance(options.chunk_bytes, bool) and 1 <= options.chunk_bytes <= MAX_CHUNK_BYTES`
    - `isinstance(options.edge_bytes, int) and not isinstance(options.edge_bytes, bool) and 0 <= options.edge_bytes <= MAX_EDGE_BYTES`
    - `isinstance(options.max_depth, int) and not isinstance(options.max_depth, bool) and options.max_depth >= 0`
    - `isinstance(options.max_entries, int) and not isinstance(options.max_entries, bool) and options.max_entries >= 1`
    - `isinstance(options.max_workers, int) and not isinstance(options.max_workers, bool) and options.max_workers >= 1`
    - `math.isfinite(options.mtime_tolerance_s) and options.mtime_tolerance_s >= 0.0`
    - `math.isfinite(options.progress_interval_s) and options.progress_interval_s >= 0.0`

- `_validate_root_dir(path: str | Path, *, is_remote_fn: Callable[[str | Path], bool] | None = None) -> tuple[str | None, bool, str | None]` (`F-4`):
  - Returns `(resolved_root, is_remote, error_message)`.
  - Rejects empty, whitespace-only, or NUL-containing input via `is_valid_path_input`.
  - Detects device-UNC (`\\.\UNC\...`, `\\?\UNC\...`) and leading-whitespace UNC paths explicitly as remote.
  - Expands user home (`Path(raw).expanduser()`) inside `try/except (PermissionError, OSError, RuntimeError, ValueError)`.
  - Checks remote status on BOTH raw and expanded paths:
    - If `is_remote_fn` is provided, calls it inside `try/except Exception` failing closed to `is_remote=True`.
    - Otherwise checks `is_network_path` AND (on Linux) non-blocking `/proc/mounts` including symlinked ancestor traversal before `os.stat`.
  - Calls `os.stat(to_native_path(expanded))` inside `try/except (PermissionError, OSError, RuntimeError, ValueError)` and verifies `stat.S_ISDIR(st.st_mode)`.
  - Never raises.

- `_walk_tree_entries(root: str, side: str, options: FolderCompareOptions, *, cancel_event: threading.Event | None = None, on_discover: Callable[[int], None] | None = None) -> tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]` (`F-2`, `F-5`, `F-6`, `F-7`, `F-9`):
  - `side` is `"left"` or `"right"`; returns `(entries_by_key, error_rows, errored_dir_keys, truncated, cancelled)`.
  - Iterative (non-recursive) `os.scandir(to_native_path(cur_dir))` walk; never opens file contents.
  - Builds `rel_path` by explicitly joining `de.name` with `"/"` (never replacing literal backslashes on POSIX).
  - Applies `options.exclude_patterns` via `fnmatch.fnmatchcase` on entry name AND `rel_path` (folding both pattern and candidate with `.casefold()` when `not case_sensitive`), pruning excluded directories immediately without descending.
  - Detects symlinks and Windows NTFS reparse points (`is_symlink()`, `is_junction()` if available, or `st_file_attributes & 0x0400`) via `follow_symlinks=False`:
    - When `options.follow_symlinks` is `False`, records `kind="link"`, `is_link=True` without descending into symlink targets.
    - When `options.follow_symlinks` is `True`, seeds visited set with root's `(st_dev, st_ino)` (or canonical resolved path when `st_ino == 0`) to prevent cycles without colliding sibling dirs on `st_ino == 0` filesystems.
  - Classifies non-regular / non-dir / non-link special files (FIFOs, sockets, device nodes where `not S_ISREG` and `not S_ISDIR`) directly as side-attributed `error` rows (`error="Unsupported special file"`) without adding them to regular entries (`F-2`).
  - Handles same-side case-insensitive key collisions (`F-5`): sorts directory children lexicographically before insertion so collision resolution is 100% independent of `os.scandir` order; keeps the lexicographically smallest exact `rel_path`, emits a side-attributed `error` row for the colliding entry (`error="Case-insensitive path collision"`), and does not descend into a colliding directory.
  - Counts BOTH collected entries and error rows against per-tree `options.max_entries` (`F-7`, `F-9`).
  - Sets `truncated=True` on `max_depth` only when an actual subdirectory is skipped because `depth >= options.max_depth` (`F-9`).
  - Records `key` in `errored_dir_keys` whenever `os.scandir` on that subdirectory fails so `compare_folders` suppresses duplicate empty-dir rows (`F-7`).
  - Isolates per-directory and per-entry `(PermissionError, OSError)` into side-attributed sanitized `error` rows (`left_path` set when `side == "left"`, `right_path` set when `side == "right"`).

- `_compare_file_pair(rel_path: str, left: _ScannedEntry, right: _ScannedEntry, options: FolderCompareOptions, *, cancel_event: threading.Event | None = None) -> tuple[FolderCompareRow | None, int, bool]` (`F-1`, `F-2`, `F-10`):
  - Returns `(row_or_none, bytes_read, zero_byte_skipped)`. Returns `(None, bytes_read, False)` when `cancel_event` triggers mid-verification (`F-1`).
  - Symlink guard: if `(left.is_link or right.is_link)` and `not options.follow_symlinks`, returns `status="link"`, `phase="link"`, `bytes_read=0`, `zero_byte_skipped=True` without opening either file.
  - Tier 0 (`0 B` read):
    - `left.size != right.size` -> `status="diff_size"`, `phase="size-0B"`, `zero_byte_skipped=True`.
    - `left.size == 0` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
    - `options.mode == "size_only"` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
    - `options.mode == "fast"` and `left.mtime is not None and right.mtime is not None` and `abs(left.mtime - right.mtime) <= options.mtime_tolerance_s` -> `status="same"`, `phase="meta-0B"`, `zero_byte_skipped=True`.
  - Descriptor-safe open (`F-2`):
    - Opens both files via `_open_regular_file(path, follow_symlinks=options.follow_symlinks)` using `os.open` with `O_RDONLY | (O_NOFOLLOW if not follow_symlinks else 0) | O_NONBLOCK` on POSIX (and `O_RDONLY | O_BINARY` plus pre-open reparse check on Windows) wrapped in `os.fdopen`.
    - Maps `ELOOP` (symlink swap race) to `status="link"`, `phase="link"`; calls `os.fstat(fd)` on both descriptors verifying `stat.S_ISREG` (non-regular -> sanitized `status="error"`).
    - Uses live `fstat` sizes (`live_l`, `live_r`): if `live_l != live_r` -> `status="diff_size"`, `phase="size-0B"`; if `live_l == 0` -> `status="same"`, `phase="meta-0B"`.
  - Tier 1 (`edge_bytes > 0` and `live_size > 2 * edge_bytes`):
    - Reads first `edge_bytes` from each file, inspects `b"\x00"` in sampled bytes for `is_binary_hint`; short-read length mismatch -> `diff_size`; byte mismatch -> `status="diff_content"`, `phase="edge-4K"`.
    - Checks `cancel_event` (returns `(None, bytes_read, False)` if set); seeks to `live_size - edge_bytes`, reads last `edge_bytes`; short-read length mismatch -> `diff_size`; byte mismatch -> `status="diff_content"`, `phase="edge-4K"`.
    - Seeks to `edge_bytes` to stream ONLY the unverified interior `[edge_bytes, live_size - edge_bytes)`.
  - Tier 2 (bounded `chunk_bytes` streaming):
    - Streams remaining bytes in `chunk_bytes` chunks (checking `b"\x00"` on the very first read when Tier 1 was skipped), checking `cancel_event` each iteration (returning `(None, bytes_read, False)` if set), stopping immediately on the first differing chunk (`status="diff_content"`, `phase="chunk-64K"`), and treating unexpected short-read length mismatch as `diff_size`.
    - Before returning `same`, verifies post-read `os.fstat(fd).st_size == live_size` on both descriptors; concurrent growth/shrink -> `status="diff_size"`, `phase="size-0B"` (`F-2`).
  - Isolates `(PermissionError, OSError)` into sanitized `status="error"`, `phase="error"`.

- `compare_folders(left_root: str | Path, right_root: str | Path, options: FolderCompareOptions | None = None, *, cancel_event: threading.Event | None = None, on_progress: Callable[[FolderCompareProgress], None] | None = None, is_remote_fn: Callable[[str | Path], bool] | None = None) -> FolderCompareResult` (`F-1`..`F-10`):
  - Validates options via `_validate_options` and both roots via `_validate_root_dir`.
  - Computes `effective_workers = 1 if (left_remote or right_remote) else min(MAX_WORKERS_CAP, max(1, int(opts.max_workers)))`.
  - Checks pre-cancelled `cancel_event` -> returns `cancelled=True`, `rows=()`, `bytes_read=0`.
  - Walks left & right trees (`effective_workers >= 2` runs both walks concurrently, `effective_workers == 1` sequentially).
  - Pairing & pruning (`F-6`, `F-7`):
    - One-sided symlink (`is_link=True`, `follow_symlinks=False`) -> `status="link"`, `phase="link"`, `left_kind="link"` or `right_kind="link"`.
    - Paired entry where either side is a link (`not follow_symlinks`) -> `status="link"`, `phase="link"`; if the other side is a directory, prunes all descendants strictly matching `key + "/"` (`F-6`).
    - Paired directory vs file -> `status="type_mismatch"`, `phase="meta-0B"`, setting `left_kind`/`right_kind` accurately and pruning all descendants strictly matching `key + "/"` (`F-6`).
    - Shared directory (`left.is_dir and right.is_dir`) -> traversed only (no row emitted).
    - One-sided directory -> if not in `errored_dir_keys` and has no non-pruned descendants, emits `left_only`/`right_only` with `is_dir=True`, `phase="meta-0B"`.
    - One-sided regular file -> emits `left_only`/`right_only`, `phase="meta-0B"`.
    - Paired regular files -> Tier 0 triage immediately; remaining candidates verified with bounded in-flight window (`effective_workers * 4`) via `ThreadPoolExecutor(max_workers=effective_workers)` with `executor.shutdown(wait=True, cancel_futures=True)` in `finally` (`F-1`).
  - Progress callbacks (`F-8`): serialized strictly on the orchestrator thread (never invoked from worker threads directly), wrapped in `try/except Exception` so a raising callback never aborts or leaks workers. Always emits a final `"done"` snapshot on normal/cancelled completion when `on_progress` is supplied.
  - Sorts final rows deterministically by `(row.rel_path.casefold(), row.rel_path, row.status, row.left_path or "", row.right_path or "")` (`F-7`).
  - Computes exact `counts` dict (`all`, `diff`, `diff_size`, `diff_content`, `type_mismatch`, `left_only`, `right_only`, `same`, `link`, `error`) and `elapsed_s = max(0.0, time.perf_counter() - t0)`.

- `filter_compare_rows(rows: Sequence[FolderCompareRow], *, kind: str = "all", query: str = "") -> tuple[FolderCompareRow, ...]` (`F-8`):
  - Canonical `kind` values in `VALID_FILTER_KINDS`: `"all"`, `"diff"`, `"left_only"`, `"right_only"`, `"same"`, `"link"`, `"error"`. Unrecognized `kind` returns `()`.
  - Substring `query` stripped and matched case-insensitively (`q in row.rel_path.casefold()`).
  - Returns a fresh `tuple[FolderCompareRow, ...]` in original order without mutating `rows`.
