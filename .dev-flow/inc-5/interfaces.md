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
MAX_PDF_DECOMPRESSED_BYTES = 4 * 1024 * 1024
MAX_PDF_STREAMS = 256
MAX_RG_JSON_LINE_BYTES = 256 * 1024
MAX_MATCH_PREVIEW_BYTES = 4 * 1024 * 1024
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
    col_start: int = -1  # char offset relative to final sanitized `text`
    col_end: int = -1    # char end offset relative to final sanitized `text`

@dataclass(frozen=True, slots=True)
class SearchResult:
    query: str
    generation: int
    matches: dict[str, FileMatch]
    searched_files: int
    total_files: int
    unsupported: int
    denied: int
    partial: int
    cancelled: bool
    scanned_pdfs: int = 0
    regex_error: str = ""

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
- `validate_regex(pattern: str, *, case_sensitive: bool = False) -> tuple[re.Pattern[str] | None, str]` (`F-4`, `F-6`)
  - Empty pattern returns `(None, "")`.
  - Pattern longer than `MAX_REGEX_PATTERN_LEN` returns `(None, "Pattern too long (max 512 chars)")`.
  - Static ReDoS guard rejects nested ambiguous quantifiers (e.g., `(a+)+`, `(.*)*`, `([a-z]+)*`, `(a|aa)+`) cleanly with concise error `"Nested quantifier rejected (ReDoS guard)"` without raising.
  - Invalid regex catches `re.error` and returns `(None, _clean_text(str(exc))[:72])` — strictly stripped of ANSI/OSC/CSI/C0/C1 escapes and line breaks (never raises, zero CWE-150 leakage!).
  - Valid regex compiles with `re.IGNORECASE` unless `case_sensitive=True`.
- `parse_search_query(raw: str, *, mode: Literal["name", "content"] = "name", regex_flag: bool = False, ext_override: str = "") -> SearchQuery` (`F-3`, `F-8`)
  - Extracts inline `ext:a2l,c,h` (case-insensitive prefix, comma/semicolon-separated) and, when `not regex_flag`, standalone `*.ext` glob tokens using boundary-preserving stripping so internal whitespace inside the core pattern (e.g. `"ASAP2  1"`) is preserved!
  - Strictly validates each extension against `^[a-z0-9][a-z0-9_+~-]{0,15}$` (no glob metacharacters `{`, `[`, `!`, `*`, `/`, `\`), normalizing to sorted unique lowercase dotted extensions (`(".a2l", ".c")`).
  - Merges `ext_override` tokens through the same validator.
  - When `not regex_flag` and core pattern is `/body/` (`len >= 3`, starts and ends with `/`, not `//`), unwraps `body` and sets `is_regex=True`.
  - Validates regex via `validate_regex` whenever `is_regex` is `True`.
- `matches_extensions(path_or_name: str, extensions: tuple[str, ...]) -> bool`
  - Returns `True` when `extensions` is empty or `Path(path_or_name).suffix.lower() in extensions`.
- `filter_tree_rows(root: Entry | None, expanded: set[str], sort_mode: str, query: SearchQuery, *, content_active: bool = False) -> list[tuple[Entry, int, int]]` (`F-1`, `F-9`)
  - When `content_active` is `True`, includes files with `node.matches > 0` and their ancestor branches (auto-expanding matching branches).
  - When `query.is_regex and query.regex_error`, returns `[]` cleanly.
  - When `query.pattern == ""` and `query.extensions == ()`, delegates directly to `flatten_tree(root, expanded, sort_mode, "")`.
  - When `query.extensions` is non-empty (even with `query.pattern == ""` extension-only filter!), includes only files satisfying `matches_extensions(node.name, query.extensions)` (plus pattern when non-empty) and auto-expands ancestor folders containing at least one matching descendant.
  - When `query.extensions` is empty and `query.pattern` is non-empty, matches files and folders against `query.compiled.search(node.name)` (regex) or `query.pattern.casefold() in node.name.casefold()` (literal) and auto-expands ancestor branches.
- `search_files(file_paths, query, generation, *, cancel_event=None, on_complete=None, regex=False, extensions=(), on_progress=None) -> SearchResult` (`F-4`, `F-6`, `F-8`)
  - Backward-compatible with existing callers and `tests/test_search.py`. Accepts `str | SearchQuery`.
  - When `query` is a `str`, constructs a `SearchQuery` via `parse_search_query(query, mode="content", regex_flag=regex)` merging explicit `extensions`; when explicit `regex=False` and `query` has no `ext:`/`/re/` wrapper, matches literally just like v1.
  - Skips files failing `matches_extensions` BEFORE `lstat`/`open` without incrementing `unsupported`.
  - Uses `is_valid_path_input` + `to_native_path` + `os.lstat` + `not stat.S_ISLNK` + `stat.S_ISREG` (rejecting symlinks/FIFOs safely).
  - Text lines, OOXML XML members (bounded `zf.open(info).read(remaining + 1)` preventing spoofed `info.file_size` zip bombs), binary ASCII & UTF-16LE printable runs (both literal and regex!), and PDF text (`pdftotext` via `[bin, "-q", "-enc", "UTF-8", "--", abs_path, "-"]` with `timeout=4.0` + bounded stdout cap, or stdlib `BT..ET` / bounded `zlib.decompressobj().decompress(data, max_length=...)` with per-stream + cumulative `4 MiB` + `256` stream caps + `/Encrypt` skip).
  - Zero-width regex guard: advances by `max(1, end - start)` and caps zero-width matches to `<= 1` per line.
  - PDFs with no extractable text are counted in `unsupported` AND `scanned_pdfs` with zero fabricated hits.
  - Sanitizes every `MatchExcerpt.text` (strips ANSI/OSC/CSI/C0/C1/newlines) and computes `col_start`/`col_end` strictly relative to the final sanitized windowed `MatchExcerpt.text`!
- `stream_content_search(file_paths, query: SearchQuery, generation: int, *, root_dir="", cancel_event=None, on_event=None, max_hits=500, emit_interval_s=0.08, clock=time.monotonic) -> SearchFinished`
  - Streams `SearchProgress` and terminal `SearchFinished` with `ContentHit` records over candidate files, honoring cancellation, invalid regex (`stop_reason="invalid_regex"`), hit caps, and scanned-PDF accounting.
- `detect_rg_executable(which=shutil.which) -> str | None`
  - Resolves `rg` binary path on `PATH` or returns `None`.
- `search_directory_content(root, query: SearchQuery, generation: int, *, cancel_event=None, on_event=None, rg_path=None, use_rg=True, max_dirs=..., max_seconds=..., max_depth=..., max_hits=..., show_hidden=False, stay_on_filesystem=True, dev_for_path=None, health_cache=None, clock=time.monotonic) -> SearchFinished` (`F-3`, `F-8`)
  - Returns immediately on invalid regex (`stop_reason="invalid_regex"`) or empty pattern.
  - Treats `health_cache` strictly **read-only** (`PathHealthCache | Mapping[str, AccessState] | None`; never writes off-thread!).
  - Uses `rg` fast-path for text search ONLY when: `use_rg` is True, `rg_bin` is found, `safe_is_dir(root)` is True, `dev_for_path is None`, and NO requested extension is in `_NON_TEXT_EXTS` (`.pdf`, `.docx`, `.xlsx`, `.pptx`, `.bin`, `.s19`, `.hex`, `.elf`, `.dll`, `.exe`). Explicit non-text filters (e.g. `ext:pdf`, `ext:docx`, `ext:bin`) or Workbench `Ctrl+F` route directly to the pure-Python binary/OOXML/PDF scanner; unfiltered Explorer `rg` fast-path is intentionally text-first for speed (`F-22`).
  - Pinned `rg` argv (`shell=False`, `stdin=DEVNULL`, `stderr=DEVNULL`):
    `[rg_bin, "--no-config", "--json", "--no-heading", "--line-number", "--column", "--no-follow", "--no-messages", "--max-filesize", "16M", ("--case-sensitive" if query.case_sensitive else "--ignore-case")]`
    + (`["-F"]` when literal)
    + (`[f"--iglob=*.{ext.lstrip('.')}"]` per validated extension)
    + (`["--hidden", "--no-ignore"]` when `show_hidden` else `[f"--glob=!{d}/**" for d in DEFAULT_IGNORED_DIRS]`)
    + (`["--max-depth", str(max_depth)]` ONLY when `max_depth > 0`)
    + (`["--one-file-system"]` on POSIX when `stay_on_filesystem`)
    + `["--", query.pattern, root_abs]`
  - Spawns daemon cancellation/deadline watchdog thread (`cancel_event.wait(timeout=remaining)` -> `proc.terminate()`/`proc.kill()`) and cleans up `proc` unconditionally in `finally`.
  - Caps JSON line reads at `MAX_RG_JSON_LINE_BYTES` (256 KiB), decodes both `lines.text` and base64 `lines.bytes`, converts UTF-8 byte `submatches[].start/end` into Python char offsets, sanitizes excerpts, and recomputes snippet-relative `col_start`/`col_end`.
  - Falls back transparently to pure-Python anti-hang walker on `rg` launch error or exit code `2` (e.g. Python lookaround/backref regexes unsupported by Rust `rg`), skipping `health_cache` `denied`/`offline` dirs, `DEFAULT_IGNORED_DIRS`, symlinks/junctions, cross-`st_dev` mounts, and honoring `max_dirs`, `max_seconds`, `max_depth`, `max_hits`, and `cancel_event`.
- `build_match_centered_preview(path: str, *, line_no: int, col_start: int = -1, col_end: int = -1, match_index: int = 0, total_matches: int = 1, radius: int = 6, query_label: str = "") -> FilePreview` (`F-4`, `F-5`, `F-9`)
  - Validates `is_valid_path_input`, `lstat`, `not S_ISLNK`, `S_ISREG`, and `to_native_path`.
  - If `line_no <= 0` or binary probe fails, returns clean non-dumping `FilePreview(kind="text", head_lines=(f"MATCH {match_index + 1}/{max(1, total_matches)} · {query_label}", "(Non-line match — see MATCH EVIDENCE / open externally with e)"), tail_lines=(), note=..., encoding="MATCH")`.
  - Streams up to `MAX_MATCH_PREVIEW_BYTES` (4 MiB), collects `[max(1, line_no - radius) .. line_no + radius]`, sanitizes every line (CWE-150 stripped, capped to 160 chars), prepends explicit match header `MATCH {match_index + 1}/{total} · L{line_no:04d}` + active line marker `▸ L{n:04d} │ {text}`, and sets `note=f"Match {match_index + 1}/{max(1, total_matches)} · L{line_no} · F3/n next · Shift+F3/N prev · e Open"`.

### `src/folio/explorer.py`
- `find_under_root(..., *, extensions: tuple[str, ...] = (), regex: bool = False, compiled_regex: re.Pattern[str] | None = None, regex_error: str = "") -> FindFinished` (`F-8`)
  - Backward-compatible extension of recursive filename finder.
  - When `regex=True` and `compiled_regex is None` and not `regex_error`, self-compiles via `validate_regex(query)` so direct callers never crash.
  - Invalid regex returns `0` hits with `stop_reason="invalid_regex"`.
  - Supports extension-only queries (`extensions != ()` with empty query tokens), traversing directories but emitting ONLY files matching `extensions` (never emitting directories named `foo.a2l` as extension hits!).
  - When `regex=True`, matches `compiled_regex.search(name)` (or `compiled_regex.search(rel_path)` ONLY when match spans into the entry's basename, preventing descendant spam!).

### `src/folio/explorer_widgets.py`
- `MillerParentPane`: guards navigation/clicks against `explorer_drawer_active` (`app.explorer_finder_active or app.explorer_content_active`). (`F-2`)
- `ExplorerFilesFinderPane`: (`F-2`, `F-6`)
  - Dispatches to `_render_content_drawer(app, w, h)` whenever `app.explorer_content_active` is `True`.
  - Uses actual `w = self.content_size.width if self.content_size.width > 0 else 48` (never flooring above real width) and truncates every rendered row via `row.truncate(w, overflow="crop")`.
  - Renders `PANE A` dual-split role banner parity when `app.dual_open` is `True`, full-width `elevated` column header band (`FILE : LINE`, `MATCH EXCERPT`, `HITS / SIZE`), sanitized excerpt with match span highlighted using snippet-relative `col_start`/`col_end`, and `panel`-shaded right metadata column across all palettes (`corgi`, `darkside`, `ledger`).
  - Handles click-select (`on_click`), `g` reveal (`action_reveal_or_top`), `Left` guard (`action_back_to_center`), and `Enter` open (`action_open_workbench`) for both `explorer_finder_active` and `explorer_content_active` cleanly!

### `src/folio/app.py` (`_SearchFolioTree`, `FolioApp`, `FolioCommands`, `ExplorerContentEventMessage`)
- **`_SearchFolioTree(FolioTree)` (`F-1`):**
  - Thin subclass yielded in `compose()` as `id="tree"` (keeps `isinstance(..., FolioTree)` 100% intact within 4-source-file budget!).
  - Overrides `rebuild(self, preserve: bool = True)` to parse active Workbench filter query via `parse_search_query` and delegate to `filter_tree_rows(app.root, app.expanded, app.sort_mode, parsed, content_active=app.content_search_active)`!
- **Top Search 2.0 Bar & Conditional Cheat Strip (`F-6`):**
  - `#filter-row`: `#search-mode-pill` (` NAME ` / ` CONT ` at `< 96`, ` NAME ` / ` CONTENT ` at `>= 96`), `#filter-input` (`min-width: 18`, `width: 1fr`), `#filter-badge` (width-capped at `< 96`, `text-wrap: nowrap; text-overflow: clip;`).
  - `#regex-cheat-strip`: directly below `#filter-row`, `height: 1; background: $elevated; padding: 0 1; text-wrap: nowrap; text-overflow: clip;`, `classes="hidden"` whenever `search_regex_mode` is `False` (0 vertical chrome cost!), unhidden when `True`, showing cheat tokens + `VALID` (`$ready`) or sanitized `INVALID: <err>` (`$alert`).
  - `#explorer-right`: `text-wrap: nowrap; text-overflow: clip;` in CSS.
- **State Machine & Mutual Exclusion (`F-2`, `F-5`, `F-7`, `F-8`, `F-9`):**
  - `ExplorerContentEventMessage.handler_name = "on_explorer_content_event_message"` assigned **after** class definition!
  - Property `explorer_drawer_active -> bool`: `self.explorer_finder_active or self.explorer_content_active`.
  - `_cancel_explorer_content()` / `_clear_explorer_content(refresh=True)` cleanly cancels worker, bumps `explorer_content_generation`, resets `explorer_content_active`, `explorer_content_running`, `explorer_content_hits`, `content_match_cursor`.
  - Starting Explorer content search clears `explorer_finder_active` (preserving `#filter-input`), sets `self._explorer_last_focus_pane = "right"`, passes immutable `MappingProxyType(self.health_cache.snapshot())` to `search_directory_content`, and uses `DEFAULT_*` or `DEEP_*` budgets (`Alt+D`).
  - Starting Filename Finder clears `explorer_content_active`.
  - All Explorer navigation/exit/cleanup sites (`explorer_jump_to_dir`, `explorer_select_parent_path`, `explorer_glide_up`, `_step_nav_history`, `load_folder`, `action_toggle_explorer`, `action_jump_pin`, `explorer_open_in_workbench`, `on_unmount`) cancel & clear Explorer content search cleanly.
  - `explorer_move_right`, `explorer_set_right_cursor`, `_explorer_selected_entry`, `_explorer_entries_for_pane`, `action_explorer_reveal_hit`, `explorer_open_in_workbench`, `action_escape_back`, `Alt+D`, `Alt+H`, `r` Rescan, `_pane_a_dir`, `_focus_pane_a_widget`, `action_toggle_log`, narrow `Tab`, and `explorer_is_places_rail_active` all honor `explorer_drawer_active` / `explorer_content_active`!
  - `on_input_changed`: updates live regex validation & `#regex-cheat-strip` in ALL modes (Explorer name/content, Workbench name/content); tracks `explorer_content_query` vs `explorer_find_query` separately; rebuilds Workbench `_SearchFolioTree` live in Workbench `name` mode!
  - `on_input_submitted`: dispatches `_start_explorer_content_search` (Explorer `content`), `_start_explorer_find` (Explorer `name`, parsed with `extensions`/`regex`), or `_start_content_search` (Workbench `content`, parsed with `extensions`/`regex`)!
  - `_resolve_explorer_dossier_target` & `_refresh_explorer_dossier`: support `explorer_content_active`, include `(self.explorer_content_active, active_line_no, self.content_match_cursor)` in `_explorer_dossier_sig`, and bypass `_preview_cache` for match-centered previews (never writing match previews into `_preview_cache`)!
  - `_preview_for`: guarded against `self._is_pane_b_active()`, bypasses `_preview_cache` when Workbench `content_search_active` has a match with `line_no > 0` for `entry`!
  - Resets `content_match_cursor = 0` whenever selected file path changes; `F3`/`Shift+F3` step across excerpts -> next/prev hit (jumping from folder to first matching file in Workbench).
  - Bindings (`priority=False`, all guarded against `ModalScreen`): `alt+r` (`action_toggle_search_regex`), `alt+e` (`action_focus_ext_filter`, idempotent cursor positioning), `f3` (`action_next_content_match`), `shift+f3` (`action_prev_content_match`), `/` (`action_focus_filter`, sets `search_input_mode = "name"` in both views), `ctrl+f` (`action_content_search`, sets `search_input_mode = "content"` in both views).
  - `n` (`action_new_file`) / `N` (`action_new_folder`): delegate to match stepping ONLY when `not ModalScreen`, `not Input`, `not _is_pane_b_active()`, `#dock` not focused, and active view has `>= 1` content hit; otherwise preserve exact New file / New folder behavior!
  - `FolioCommands._items`: registers `Alt+R`, `Alt+E`, `F3`, and `Shift+F3` Search 2.0 entries.
