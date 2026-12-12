# Frozen Interfaces — inc-5 (Unified Search 2.0)

## Scope (4 source files max)
1. `src/folio/search.py`
2. `src/folio/explorer.py`
3. `src/folio/explorer_widgets.py`
4. `src/folio/app.py`

## Shared Data Contracts (`src/folio/search.py`)

```python
MAX_REGEX_PATTERN_LEN = 512
MAX_PDF_BYTES = 16 * 1024 * 1024
REGEX_CHEAT_FULL = "^start · end$ · \\d+ digits · .* any · a|b or · \\. dot · [A-Z] set"
REGEX_CHEAT_COMPACT = "^start end$ \\d+ .* a|b \\. [A-Z]"

@dataclass(frozen=True, slots=True)
class SearchQuery:
    raw: str
    pattern: str
    mode: Literal["name", "content"]
    extensions: tuple[str, ...]
    is_regex: bool
    compiled: re.Pattern[str] | None
    regex_error: str
    case_sensitive: bool = False

@dataclass(frozen=True, slots=True)
class MatchExcerpt:
    location: str
    text: str
    line_no: int = 0
    col_start: int = -1
    col_end: int = -1

@dataclass(frozen=True, slots=True)
class ContentHit:
    path: str
    rel_path: str
    folder_path: str
    name: str
    size: int | None
    count: int
    excerpts: tuple[MatchExcerpt, ...]
    engine: str = "py"  # "rg" | "py"

@dataclass(frozen=True, slots=True)
class SearchProgress:
    generation: int
    seq: int
    query: str
    hits: tuple[ContentHit, ...]
    searched_files: int
    dirs_scanned: int
    engine: str = "py"

@dataclass(frozen=True, slots=True)
class SearchFinished:
    generation: int
    seq: int
    query: str
    hits: tuple[ContentHit, ...]
    searched_files: int
    dirs_scanned: int
    unsupported: int
    scanned_pdfs: int
    denied: int
    partial: int
    skipped_mounts: int
    stop_reason: str
    cancelled: bool
    engine: str = "py"

StreamSearchEvent = SearchProgress | SearchFinished
```

## Module Contracts

### `src/folio/search.py`
- `validate_regex(pattern: str, *, case_sensitive: bool = False) -> tuple[re.Pattern[str] | None, str]`
  - Empty pattern returns `(None, "")`.
  - Pattern longer than `MAX_REGEX_PATTERN_LEN` returns `(None, "Pattern too long (max 512 chars)")`.
  - Invalid regex catches `re.error` and returns `(None, sanitized_error[:72])` — never raises!
  - Valid regex compiles with `re.IGNORECASE` unless `case_sensitive=True`.
- `parse_search_query(raw: str, *, mode: Literal["name", "content"] = "name", regex_flag: bool = False, ext_override: str = "") -> SearchQuery`
  - Extracts inline `ext:a2l,c,h` (case-insensitive prefix, comma/semicolon-separated) and, when `not regex_flag`, standalone `*.ext` glob tokens.
  - Merges `ext_override` tokens into sorted, unique, lowercase dotted extensions (e.g., `(".a2l", ".c")`); invalid/empty ext tokens are ignored cleanly.
  - When `not regex_flag` and remaining pattern is `/body/` (`len >= 3`, starts and ends with `/`, not `//`), unwraps `body` and sets `is_regex=True`.
  - Validates regex via `validate_regex` whenever `is_regex` is `True`.
- `matches_extensions(path_or_name: str, extensions: tuple[str, ...]) -> bool`
  - Returns `True` when `extensions` is empty or `Path(path_or_name).suffix.lower() in extensions`.
- `filter_tree_rows(root: Entry | None, expanded: set[str], sort_mode: str, query: SearchQuery, *, content_active: bool = False) -> list[tuple[Entry, int, int]]`
  - When `content_active` is `True`, includes files with `node.matches > 0` and their ancestor branches.
  - When `query.is_regex and query.regex_error`, returns `[]` cleanly.
  - Filters files by both `matches_extensions` and pattern (`compiled.search` for regex, casefold substring for literal); when `query.extensions` is non-empty, folders match only if they contain a matching descendant.
- `search_files(file_paths, query, generation, *, cancel_event=None, on_complete=None, regex=False, extensions=(), on_progress=None) -> SearchResult`
  - Preserves backward compatibility with existing callers and `tests/test_search.py`.
  - Supports `SearchQuery` or raw string query, `regex`, `extensions`, literal/regex text search with `line_no`/`col_start`/`col_end`, binary ASCII/UTF-16LE, OOXML, and PDF text extraction (`pdftotext` argv-only or stdlib `BT..ET` / bounded `FlateDecode` fallback).
  - PDFs with no extractable text (scanned PDFs / minimal test fixtures lacking PDF text objects) are classified as `unsupported` with zero fabricated hits.
  - Strips ANSI/OSC/CSI/C0/C1 escapes from every `MatchExcerpt.text`.
- `stream_content_search(file_paths, query: SearchQuery, generation: int, *, root_dir="", cancel_event=None, on_event=None, max_hits=500, emit_interval_s=0.08, clock=time.monotonic) -> SearchFinished`
  - Streams `SearchProgress` and terminal `SearchFinished` with `ContentHit` records over an explicit list of candidate files.
- `detect_rg_executable(which=shutil.which) -> str | None`
  - Resolves `rg` binary path on `PATH` or returns `None`.
- `search_directory_content(root, query: SearchQuery, generation: int, *, cancel_event=None, on_event=None, rg_path=None, use_rg=True, max_dirs=..., max_seconds=..., max_depth=..., max_hits=..., show_hidden=False, stay_on_filesystem=True, dev_for_path=None, health_cache=None, clock=time.monotonic) -> SearchFinished`
  - Returns immediately on invalid regex (`stop_reason="invalid_regex"`) or empty pattern.
  - Uses `rg --json --no-heading --line-number --column --ignore-case` (plus `-F` when literal, `--glob *.ext` per extension, `--max-depth`, `--hidden`, `--one-file-system` on POSIX, `--`, `query.pattern`, `root`) via explicit `argv` list (`shell=False`) when `rg` is available and `extensions` does not exclusively target OOXML/PDF/binary formats; terminates/kills subprocess cleanly on cancel/timeout/hit cap.
  - Falls back transparently to pure-Python anti-hang directory walker (`os.scandir`, `st_dev`, `health_cache` skip of `denied`/`offline`, `max_dirs`, `max_seconds`, `max_depth`, `max_hits`, `cancel_event`) when `rg` is unavailable, fails to launch, or non-text extensions are requested.
- `build_match_centered_preview(path: str, *, line_no: int, col_start: int = -1, col_end: int = -1, match_index: int = 0, total_matches: int = 1, radius: int = 6, query_label: str = "") -> FilePreview`
  - Streams bounded lines around `line_no` (`±radius`), sanitizes terminal escapes, marks the active hit line with `▸ L{line_no:04d} │ `, and returns `FilePreview(kind="text", ..., encoding="MATCH")`.

### `src/folio/explorer.py`
- `find_under_root(..., *, extensions: tuple[str, ...] = (), regex: bool = False, compiled_regex: re.Pattern[str] | None = None, regex_error: str = "") -> FindFinished`
  - Backward-compatible extension of recursive filename finder.
  - Invalid regex returns 0 hits with `stop_reason="invalid_regex"`.
  - Supports extension-only queries (`ext:a2l` with empty text tokens), filtering emitted hits to files matching `extensions` while still traversing subdirectories.
  - Matches regex against entry name or relative path when `regex=True`.

### `src/folio/explorer_widgets.py`
- `ExplorerFilesFinderPane`:
  - Renders `_render_content_drawer(app, w, h)` whenever `app.explorer_content_active` is `True`.
  - Full-width `elevated` column header band (`FILE : LINE`, `MATCH EXCERPT`, `HITS / SIZE`) and `panel`-shaded right metadata column delimiting hits/size from match snippets across all palettes (`corgi`, `darkside`, `ledger`).
  - Highlights the matched span in each excerpt using `Rich.Text` spans (zero markup parsing, CWE-150 sanitized, strictly `<= w` single-line per row).
  - Supports click-select, `g` reveal hit folder, and `Enter` open file/folder for content hits cleanly.

### `src/folio/app.py` (`FolioApp` & `FolioCommands`)
- **Top Bar & Conditional Cheat Strip (`compose` & `refresh_surfaces`):**
  - `#filter-row` contains `#search-mode-pill` (`NAME` / `CONTENT`), `#filter-input`, and `#filter-badge` (active `ext:` pill, `.* REGEX` pill, hit/engine summary).
  - `#regex-cheat-strip` sits directly below `#filter-row`, `classes="hidden"` when `search_regex_mode` is `False` (0 height), unhidden (`height: 1`) when `search_regex_mode` is `True`, showing regex hints + live `VALID` / red error status.
- **Bindings & Command Palette:**
  - `Ctrl+F` (`action_content_search`) activates `CONTENT` mode in **both** Explorer and Workbench.
  - `/` (`action_focus_filter`) activates `NAME` mode in **both** Explorer and Workbench.
  - `Alt+R` (`action_toggle_search_regex`) toggles `search_regex_mode` (guarded against `ModalScreen`), refreshes live validation and cheat strip, and re-filters Workbench name view immediately.
  - `Alt+E` (`action_focus_ext_filter`) focuses `#filter-input` (guarded against `ModalScreen`) and seeds/highlights `ext:` token cleanly.
  - `F3` / `Shift+F3` (`action_next_content_match` / `action_prev_content_match`) step `content_match_cursor` across excerpts/hits and refresh centered Dossier preview.
  - `n` (`action_new_file`) / `N` (`action_new_folder`) delegate to next/prev content match ONLY when active content results are displayed and focus is not in `ModalScreen`/`Input`; otherwise preserve New file / New folder behavior unchanged.
  - `FolioCommands._items` registers `Alt+R`, `Alt+E`, `F3`, and `Shift+F3` Search 2.0 entries.
- **Async Explorer Content Search:**
  - `ExplorerContentEventMessage` (`handler_name = "on_explorer_content_event_message"`).
  - `_start_explorer_content_search(raw_query)` increments `explorer_content_generation`, cancels prior worker, uses `DEFAULT_*` or `DEEP_*` budgets (`Alt+D`), and spawns thread worker running `search_directory_content`.
  - `on_explorer_content_event_message` ignores stale `generation != self.explorer_content_generation` or stale `seq <= self.explorer_content_last_seq`, updates `explorer_content_hits`, clamps `explorer_right_cursor`, and refreshes surfaces & Match-Centered Dossier.
  - `Esc`, view switch, and `on_unmount` cancel active search workers cleanly.
