# Shared interfaces and ownership — inc-3

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `core` | `src/folio/places.py`, `src/folio/bookmarks.py` | `R-PL-001`, `R-PL-002`, `R-PL-003`, `R-PL-004`, `R-PL-005`, `R-BK-003` |
| `ui` | `src/folio/op_modals.py`, `src/folio/app.py` | `R-JMP-001`, `R-JMP-002`, `R-JMP-003`, `R-NAV-001`, `R-PL-006` |

## Frozen contracts

### `src/folio/places.py` (NEW)
- **Data records:**
  - `SmartPlace(frozen=True, slots=True)`: `label: str`, `path: str`, `source: str` (`"known" | "quick_access" | "vscode" | "shell_history" | "repo"`), `badge: str` (`"[1D]" | "[OS]" | "[QA]" | "[VS]" | "[CD]" | "[GIT]"`), `score: float`, `is_remote: bool = False`.
  - `ClipboardPath(frozen=True, slots=True)`: `path: str`, `target_dir: str`, `is_file: bool`, `is_remote: bool = False`.
- **Sanitization helper:** local `_clean_label(text: str) -> str` stripping ANSI/OSC/CSI escapes, C0/C1 controls, and newlines (zero circular imports!).
- **`discover_known_and_repo_places(*, home: Path | None = None, env: Mapping[str, str] | None = None, max_depth: int = 2, max_dirs: int = 200, max_seconds: float = 0.4, clock: Callable[[], float] = time.monotonic, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Discovers existing accessible Known OS / cloud dirs (`Desktop`, `Downloads`, `Documents`, `OneDrive`, `OneDriveCommercial`, `OneDriveConsumer`, `Google Drive`, `Dropbox` via `env` + `home`), labeling cloud dirs `[1D]` and OS dirs `[OS]`.
  - Shallow scans common dev roots (`Github`, `Projects`, `source/repos`, `dev`, `work`, `code`) under `home` for `.git` directories at depth `<= max_depth` (`<= 2`), respecting `max_dirs`, `max_seconds`, and `cancel_event`, skipping unreadable (`chmod 000`) directories cleanly, sorted by mtime freshness with badge `[GIT]`.
- **`parse_lnk_target(data: bytes) -> str | None`:**
  - Pure Python stdlib MS-SHLLINK binary parser (zero COM / zero subprocess).
  - Validates 76-byte header (`HeaderSize == 0x4C`) and LinkCLSID `00021401-0000-0000-C000-000000000046`.
  - Bounds-checks every offset before slicing so truncated/corrupt/hostile byte sequences return `None` without raising `struct.error`/`IndexError`/`UnicodeDecodeError`.
  - Extracts `LocalBasePathUnicode` / `LocalBasePath` + `CommonPathSuffixUnicode` / `CommonPathSuffix`, OR `CommonNetworkRelativeLink` (`NetName` + `CommonPathSuffix`), rejecting NUL/control characters cleanly.
- **`discover_quick_access_places(*, recent_dir: Path | None = None, gtk_bookmarks_path: Path | None = None, platform_name: str | None = None, max_files: int = 60, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Windows (`win32` or explicit `recent_dir`): scans newest `<= max_files` `.lnk` files in `recent_dir` (default `%APPDATA%/Microsoft/Windows/Recent`), parses each via `parse_lnk_target`, keeps valid non-empty targets (remote targets kept with `is_remote=True` without synchronous probing; local targets verified as accessible dirs or resolved parent dir if file? Wait: only existing accessible dirs or skip non-dirs!).
  - POSIX (`linux` or explicit `gtk_bookmarks_path`): parses `~/.config/gtk-3.0/bookmarks` `file://` URIs (percent-decoded, ignoring comments/malformed/non-file URIs).
  - All returned items carry `source="quick_access"`, `badge="[QA]"`.
- **`discover_vscode_places(*, vscode_dir: Path | None = None, env: Mapping[str, str] | None = None, home: Path | None = None, platform_name: str | None = None, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Reads `storage.json` (`openedPathsList`, `workspaces3`, `entries[].folderUri`, `entries[].workspace.configPath`) and `globalStorage/state.vscdb` (`history.recentlyOpenedPathsList` key in `ItemTable`).
  - Opens `state.vscdb` strictly read-only (`sqlite3.connect(f"file:{uri_path}?mode=ro&immutable=1", uri=True, timeout=0.2)` with `mode=ro` fallback — NEVER writes, creates `-wal`/`-shm`, or modifies the database!).
  - Decodes `file:///` URIs (percent-decoding `%20` etc., converting `/c:/path` -> `C:\path` on Windows or keeping POSIX `/path`), ignores `vscode-remote://` / malformed URIs, returns `source="vscode"`, `badge="[VS]"`.
- **`discover_shell_history_places(*, history_files: Sequence[Path] | None = None, home: Path | None = None, env: Mapping[str, str] | None = None, max_lines: int = 1000, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Pure read-only text parsing of PowerShell `ConsoleHost_history.txt`, `~/.bash_history`, and `~/.zsh_history` (handling zsh `: timestamp:0;cmd` prefix!).
  - Extracts target paths from `cd`, `Set-Location`, `sl`, `pushd`, `z` commands (stripping quotes, ignoring flags like `-`, `..`, `$VAR`, subshells `$(...)`, pipes/semicolons — ZERO shell execution!). Returns `source="shell_history"`, `badge="[CD]"`.
- **`discover_places(*, home: Path | None = None, env: Mapping[str, str] | None = None, platform_name: str | None = None, recent_dir: Path | None = None, gtk_bookmarks_path: Path | None = None, vscode_dir: Path | None = None, history_files: Sequence[Path] | None = None, pinned_keys: AbstractSet[str] = frozenset(), dismissed_keys: AbstractSet[str] = frozenset(), health_cache: PathHealthCache | None = None, max_places: int = 20, max_seconds: float = 0.8, clock: Callable[[], float] = time.monotonic, cancel_event: threading.Event | None = None) -> tuple[SmartPlace, ...]`:**
  - Runs all discovery sources respecting `cancel_event` and `max_seconds`.
  - Excludes any candidate whose normalized key is in `pinned_keys` or `dismissed_keys`.
  - For remote candidates (`is_network_path(p)`): reads `health_cache.get(p)` ONLY (NEVER calls `safe_is_dir` / `probe_dir_access` synchronously on uncached remote shares!); drops candidates cached `"denied"` or `"offline"`.
  - For local candidates: requires `is_valid_path_input(p)`, `safe_is_dir(p)`, and `probe_dir_access(p) == "ok"`.
  - Deduplicates by normalized path key, boosts score when discovered in multiple sources, sanitizes labels via `_clean_label`, sorts descending by `(score, label.casefold())`, caps at `max_places`.
- **`read_clipboard_text(*, platform_name: str | None = None, which=shutil.which, run_cmd=subprocess.run, win32_reader=None, timeout: float = 0.5) -> str | None`:**
  - Cross-platform bounded clipboard text reader (`win32` ctypes `CF_UNICODETEXT`, Wayland `wl-paste -n`, X11 `xclip -o -selection clipboard` / `xsel -ob`, macOS `pbpaste`); returns `None` cleanly on any timeout, missing binary, or OS error.
- **`detect_clipboard_path(raw_text: str | None, *, health_cache: PathHealthCache | None = None) -> ClipboardPath | None`:**
  - Rejects `None`, empty/whitespace, NUL, multi-line text, or strings > 512 chars; strips surrounding single/double quotes and whitespace.
  - For remote UNC paths (`is_network_path`): skips synchronous probing; returns `None` if `health_cache.get(cleaned) in {"denied", "offline"}`, else returns `ClipboardPath(path=cleaned, target_dir=cleaned, is_file=False, is_remote=True)`.
  - For local paths: expands `~`, verifies via `safe_stat(..., follow_symlinks=True)` -> if directory and `probe_dir_access(resolved) == "ok"`, returns `ClipboardPath(resolved, resolved, is_file=False, is_remote=False)`; if regular file and parent `probe_dir_access(parent) == "ok"`, returns `ClipboardPath(resolved, str(parent), is_file=True, is_remote=False)`; otherwise returns `None`.
- **`complete_path_prefix(prefix: str, *, base_dir: str = "", health_cache: PathHealthCache | None = None, limit: int = 30) -> list[str]`:**
  - Crash-proof, bounded directory prefix completion using `is_valid_path_input`, `to_native_path`, `safe_is_dir`, and `os.scandir` catching `(PermissionError, OSError, RuntimeError, ValueError)`.
  - Expands `~`; handles relative prefixes against `base_dir` (if valid); matches child directory names case-insensitively; skips children cached `"denied"`/`"offline"` in `health_cache`; returns sorted list capped at `limit`.

### `src/folio/bookmarks.py`
- Backward-compatible v2 field `"dismissed_places": list[str]` (defaults to `[]` if absent on load; normalized via `_safe_norm_key`, capped at 200 entries).
- `dismissed_places` property -> `list[str]`.
- `dismiss_place(path: str) -> bool`: validates via `_safe_norm_key`; returns `False` without crashing on `""`, whitespace, NUL, or already-dismissed; otherwise appends normalized key, caps at 200, saves atomically, returns `True`.
- `is_dismissed(path: str) -> bool`: guards via `_safe_norm_key`, returns `False` on invalid/deleted-CWD paths without raising.
- `restore_dismissed_places() -> int`: clears dismissed list, saves atomically if non-empty, returns number of restored entries.

### `src/folio/op_modals.py`
- **`PathJumpModal(ModalScreen[str | None])`:**
  - Constructor: `(current_dir: str, smart_places: Sequence[SmartPlace] = (), pinned: Sequence[RootSummary] = (), recents: Sequence[RootSummary] = (), clipboard_path: ClipboardPath | None = None, health_cache: PathHealthCache | None = None)`
  - Widgets: `#jump-input` (`Input`), `#jump-clip-chip` (`Static`, visible when `clipboard_path` is not None; `Alt+V` or click jumps directly to `clipboard_path.target_dir`), `#jump-list` (`OptionList` with live ranked rows: Clipboard chip if present, Smart Places with `[1D]`/`[VS]`/`[QA]`/`[GIT]`/`[CD]`/`[OS]`, Pinned `[PIN]`, Recent `[REC]`, and live directory completions `[DIR]` when input looks like a path), `#jump-error` (`Static` inline validation message).
  - Bindings: `escape` -> cancel (`dismiss(None)`), `down`/`up` -> navigate `#jump-list`, `tab` -> `action_tab_complete` (completes `#jump-input` using `complete_path_prefix`, inserting longest common prefix or single match and updating candidate list), `alt+v` -> `action_jump_clipboard`.
  - Validation on submit (`_submit_path(raw: str)`): validates via `is_valid_path_input`, expands `~`, resolves file path to parent folder if regular file, checks `safe_is_dir` AND `probe_dir_access(resolved) == "ok"` (for remote paths skips only if cached `"denied"`/`"offline"`, else checks `probe_dir_access` explicitly on user-initiated submit!). On invalid/missing/denied/offline target, updates `#jump-error` inline and keeps modal open (NEVER crashes or dismisses with an unreadable path!).
  - All rendered labels and paths are sanitized via local `_single_line` (`markup=False` / `Text`).

### `src/folio/app.py`
- **Messages & Workers (`R-PL-006`):**
  - `PlacesDiscoveredMessage(generation: int, places: tuple[SmartPlace, ...])` (explicitly pin `PlacesDiscoveredMessage.handler_name = "on_places_discovered_message"`).
  - State: `self.smart_places: tuple[SmartPlace, ...] = ()`, `self.places_generation: int = 0`, `self._places_cancel: threading.Event | None = None`.
  - `_dispatch_places_refresh() -> int`: increments `places_generation`, cancels prior `_places_cancel`, builds read-only `pinned_keys` + `dismissed_keys` snapshot on UI thread, probes off-thread via `discover_places(..., health_cache=None)` (read-only snapshot — NEVER mutates `self.health_cache` off-thread!), posts `PlacesDiscoveredMessage`.
  - `on_places_discovered_message(message)`: discards when `message.generation != self.places_generation`; on match updates `self.smart_places = message.places` and refreshes active surfaces if running.
  - Dispatched from `on_mount`, `action_rescan`, and after `dismiss_place`/`restore_dismissed_places`. Cancelled in `on_unmount` (`_cancel_places_worker` cancels event and bumps `places_generation`).
- **Path Jump (`R-JMP-003`):**
  - Binding `Binding("ctrl+l", "path_jump", "Jump path", show=False)`.
  - `action_path_jump()`: opens `PathJumpModal` with active pane's current dir, `self.smart_places`, pinned/recent roots, `detect_clipboard_path(self._read_clipboard_safe(), health_cache=self.health_cache)`, and `self.health_cache`.
  - `_apply_path_jump_result(target: str | None)`: routes `target` to Explorer (`explorer_jump_to_dir`), Dual Pane B (`pane_b_load_dir`), or Workbench (`load_folder`) according to active pane, recording the visit into per-pane history.
- **Per-Pane Navigation History (`R-NAV-001`):**
  - Bindings: `Binding("alt+left", "nav_back", "Back", show=False)`, `Binding("alt+right", "nav_forward", "Forward", show=False)`.
  - Independent bounded stacks (max 64 entries) per pane key (`"workbench"`, `"pane_b"`, `"explorer"`): `_nav_back: dict[str, list[str]]`, `_nav_forward: dict[str, list[str]]`, `_nav_current: dict[str, str]`, `_nav_replaying: bool`.
  - `_record_nav_visit(pane: str, path: str)`: no-op when `_nav_replaying` is `True` or normalized path equals current; pushes previous current onto `_nav_back[pane]` (capped at 64), clears `_nav_forward[pane]`, sets `_nav_current[pane] = resolved`. Wired into `load_folder`, `pane_b_load_dir`, and `_explorer_load_dir`!
  - `action_nav_back()` / `action_nav_forward()`: operates on active pane (`"explorer"` if `view_mode == "explorer"`, `"pane_b"` if `_is_pane_b_active()`, else `"workbench"`). Validates target via `is_valid_path_input`, `safe_is_dir`, and `probe_dir_access(target) == "ok"`: if offline/denied, logs a warning notice without crashing and keeps current folder intact (preserving stack integrity!). On success navigates under `_nav_replaying = True` (using `try/finally`) so replay NEVER pushes a duplicate entry!
