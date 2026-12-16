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
- **Local helpers (ZERO circular imports):**
  - `_clean_label(text: str) -> str`: strips ANSI/OSC/CSI escapes, C0/C1 controls, and newlines.
  - `_fs_platform(platform_name: str | None) -> str | None`: maps `"win32"` -> `"nt"`, `"linux"`/`"darwin"`/`"posix"` -> `"posix"`, `None` -> `None` before calling `fs_safe.is_network_path(...)`.
  - `_place_norm_key(path: str, *, platform_name: str | None = None) -> str`: returns `""` when `not is_valid_path_input(path)`; for remote UNC paths strips trailing slashes/backslashes and casefolds cleanly so `\\nas\share\dir` and `\\NAS\Share\Dir\` deduplicate consistently across Linux and Windows; for local paths calls `norm_key` catching `(OSError, ValueError)`.
  - `_lookup_health(health_cache: PathHealthCache | Mapping[str, AccessState] | None, path: str) -> AccessState | None`: supports both a `PathHealthCache` (when called on UI thread) and an immutable `Mapping[str, AccessState]` snapshot (when called off-thread!).
- **`discover_known_and_repo_places(*, home: Path | None = None, env: Mapping[str, str] | None = None, platform_name: str | None = None, max_depth: int = 2, max_dirs: int = 200, max_seconds: float = 0.4, clock: Callable[[], float] = time.monotonic, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Discovers existing accessible Known OS / cloud dirs (`Desktop`, `Downloads`, `Documents`, plus case-insensitive `OneDrive`, `OneDriveCommercial`, `OneDriveConsumer` env keys and `OneDrive`/`Google Drive`/`Dropbox` under `home`), checking `is_network_path` before probing so remote cloud mounts are never hung on; labels cloud dirs `[1D]` and OS dirs `[OS]`.
  - Shallow scans common dev roots (`Github`, `Projects`, `source/repos`, `dev`, `work`, `code`) under `home` where depth 0 = each dev root (so `Github/demo` is depth 1 and `Github/org/demo` is depth 2, omitting depth 3+). Uses `entry.is_dir(follow_symlinks=False)` (never follows symlink loops or remote symlink mounts), prunes recursion on finding `.git` (dir or worktree file), skips heavy/hidden dirs (`node_modules`, `.venv`, `__pycache__`, `.git`, `.tox`, `.mypy_cache`, `target`, `dist`, `build`), respects `max_dirs`, `max_seconds`, and `cancel_event`, skips `chmod 000` dirs cleanly, sorts by mtime freshness with badge `[GIT]`.
- **`parse_lnk_target(data: bytes) -> str | None`:**
  - Pure Python stdlib MS-SHLLINK binary parser (zero COM / zero subprocess).
  - Validates `len(data) >= 76`, `HeaderSize == 0x4C`, and LinkCLSID `00021401-0000-0000-C000-000000000046`.
  - Checks `LinkFlags`: skips `LinkTargetIDList` (`2 + uint16 IDListSize`) when `LinkFlags & 0x01`; requires `LinkFlags & 0x02` (`HasLinkInfo`) and rejects `LinkFlags & 0x100` (`ForceNoLinkInfo`).
  - Handles both `LinkInfoHeaderSize >= 0x24` Unicode offsets (`LocalBasePathOffsetUnicode`, `CommonPathSuffixOffsetUnicode`) and `0x1C` ANSI offsets, AND `CommonNetworkRelativeLink` (`LinkInfoFlags & 0x02`, handling `NetNameOffset > 0x14` `NetNameOffsetUnicode` and joining `NetName + "\\" + CommonPathSuffix` when suffix is non-empty).
  - Reads UTF-16LE NUL-terminated strings strictly on **2-byte aligned offsets** (never naive `.find(b"\x00\x00")`), bounds-checks every offset against `len(data)`, and returns `None` cleanly on corrupt/truncated/hostile bytes.
  - Also exposes internal helper `_parse_lnk_with_attrs(data: bytes) -> tuple[str, int] | None` returning `(target, file_attributes)` so `discover_quick_access_places` can skip remote non-directory `.lnk` files (`file_attrs != 0 and (file_attrs & 0x10) == 0`) without probing!
- **`discover_quick_access_places(*, recent_dir: Path | None = None, gtk_bookmarks_path: Path | None = None, platform_name: str | None = None, max_files: int = 60, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Windows (`win32` or explicit `recent_dir`): scans newest `<= max_files` `.lnk` files in `recent_dir` (default `%APPDATA%/Microsoft/Windows/Recent`), reading at most `256 KiB` per file, parsing via MS-SHLLINK parser; skips non-directory `.lnk` targets (local targets verified via `safe_is_dir` & `probe_dir_access == "ok"`; remote targets kept with `is_remote=True` without synchronous probing unless `file_attrs != 0` and `FILE_ATTRIBUTE_DIRECTORY` `0x10` is clear).
  - POSIX (`linux` or explicit `gtk_bookmarks_path`): parses `~/.config/gtk-3.0/bookmarks` splitting each line on the first space (`line.split(" ", 1)`) so optional custom labels do not corrupt the URI; decodes `file://` URIs, rejects/classifies non-empty non-`localhost` `netloc` (never collapsing `file://remotehost/etc` into local `/etc`), skips non-directory/malformed lines.
  - All returned items carry `source="quick_access"`, `badge="[QA]"`.
- **`discover_vscode_places(*, vscode_dir: Path | None = None, env: Mapping[str, str] | None = None, home: Path | None = None, platform_name: str | None = None, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Reads `storage.json` (`openedPathsList`, `workspaces3`, `entries[].folderUri`, `entries[].workspace.configPath`) and `globalStorage/state.vscdb` (`history.recentlyOpenedPathsList` key in `ItemTable`).
  - Opens `state.vscdb` **strictly** read-only immutable: verifies `db_path.is_file()` and connects via `f"{db_path.resolve().as_uri()}?mode=ro&immutable=1"` (`uri=True, timeout=0.2`) with **NO** non-immutable `mode=ro` fallback (guarantees zero `-wal`/`-shm` creation on disk!). Catches `(sqlite3.Error, OSError, RuntimeError, ValueError)` cleanly.
  - Decodes `file://` URIs: percent-decodes `%20` and `%3A` (e.g. `file:///c%3A/Work` -> `C:\Work` on win32 or `C:/Work`), preserves UNC URIs (`file://server/share/dir` -> `\\server\share\dir` with `is_remote=True`, never collapsing `netloc` to local `/share/dir`), resolves `.code-workspace` `configPath` URIs to their parent directory, ignores `vscode-remote://` / malformed URIs. Returns `source="vscode"`, `badge="[VS]"`.
- **`discover_shell_history_places(*, history_files: Sequence[Path] | None = None, home: Path | None = None, env: Mapping[str, str] | None = None, platform_name: str | None = None, max_lines: int = 1000, cancel_event: threading.Event | None = None) -> list[SmartPlace]`:**
  - Reads the **tail** (newest `<= max_lines` from bounded `512 KiB` tail chunk, `errors="replace"`) of PowerShell `ConsoleHost_history.txt`, `~/.bash_history`, and `~/.zsh_history` (stripping zsh `: timestamp:0;` prefix).
  - Parses `cd`, `Set-Location`, `sl`, `pushd`, `z` arguments WITHOUT `shlex(posix=True)` (preserving Windows backslashes `C:\Work\Proj`!), handling optional flags (`--`, `-P`, `-L`, `-Path`, `-LiteralPath`), rejecting shell metacharacters (`` ` ``, `$`, `%`, `;`, `|`, `&`, `<`, `>`, `\x00`), expanding `~` against `home`, and skipping relative paths (`cd foo`, `..`, `-`) so CWD is never fabricated! ZERO shell execution. Returns `source="shell_history"`, `badge="[CD]"`.
- **`discover_places(*, home: Path | None = None, env: Mapping[str, str] | None = None, platform_name: str | None = None, recent_dir: Path | None = None, gtk_bookmarks_path: Path | None = None, vscode_dir: Path | None = None, history_files: Sequence[Path] | None = None, pinned_keys: AbstractSet[str] = frozenset(), dismissed_keys: AbstractSet[str] = frozenset(), health_cache: PathHealthCache | Mapping[str, AccessState] | None = None, max_places: int = 20, max_seconds: float = 0.8, clock: Callable[[], float] = time.monotonic, cancel_event: threading.Event | None = None) -> tuple[SmartPlace, ...]`:**
  - Runs all discovery sources respecting `cancel_event` and `max_seconds`.
  - Excludes any candidate whose normalized key (`_place_norm_key`) is in `pinned_keys` or `dismissed_keys`.
  - For remote candidates (`is_network_path(p, platform_name=_fs_platform(platform_name))`): reads `_lookup_health(health_cache, p)` ONLY (NEVER calls `safe_is_dir`/`probe_dir_access` synchronously on uncached remote shares!); drops candidates cached `"denied"` or `"offline"`.
  - For local candidates: requires `is_valid_path_input(p)`, `safe_is_dir(p)`, and `probe_dir_access(p) == "ok"`.
  - Deduplicates by `_place_norm_key`, boosts score when discovered in multiple sources, sanitizes labels via `_clean_label`, sorts descending by `(score, label.casefold())`, caps at `max_places`, returns `tuple[SmartPlace, ...]`.
- **`read_clipboard_text(*, platform_name: str | None = None, env: Mapping[str, str] | None = None, which=shutil.which, run_cmd=subprocess.run, win32_reader=None, timeout: float = 0.15, max_bytes: int = 4096) -> str | None`:**
  - Cross-platform bounded clipboard text reader (`win32` ctypes `CF_UNICODETEXT` capped via `GlobalSize`, Linux returns `None` immediately in 0ms when neither `WAYLAND_DISPLAY` nor `DISPLAY` is set in `env`, prefers `wl-paste -n` only when `WAYLAND_DISPLAY` is set, else `xclip -o -selection clipboard` / `xsel -ob`; macOS `pbpaste`). Caps output at `max_bytes`; returns `None` cleanly on any timeout, missing binary, or OS error.
- **`detect_clipboard_path(raw_text: str | None, *, health_cache: PathHealthCache | Mapping[str, AccessState] | None = None, platform_name: str | None = None) -> ClipboardPath | None`:**
  - Rejects `None`, empty/whitespace, NUL, multi-line text, or strings > 512 chars; strips surrounding single/double quotes and whitespace.
  - For remote UNC paths (`is_network_path(..., platform_name=_fs_platform(platform_name))`): skips synchronous probing; returns `None` if `_lookup_health(health_cache, cleaned) in {"denied", "offline"}`, else returns `ClipboardPath(path=cleaned, target_dir=cleaned, is_file=False, is_remote=True)`.
  - For local paths: expands `~`, verifies via `safe_stat(..., follow_symlinks=True)` -> if directory and `probe_dir_access(resolved) == "ok"`, returns `ClipboardPath(resolved, resolved, is_file=False, is_remote=False)`; if regular file and parent `probe_dir_access(parent) == "ok"`, returns `ClipboardPath(resolved, str(parent), is_file=True, is_remote=False)`; otherwise returns `None`.
- **`complete_path_prefix(prefix: str, *, base_dir: str = "", health_cache: PathHealthCache | Mapping[str, AccessState] | None = None, platform_name: str | None = None, limit: int = 30) -> list[str]`:**
  - Rejects invalid/NUL prefixes cleanly; expands `~` with trailing-separator awareness (so `"/tmp/demo/"` and `"~/"` split into `(parent="/tmp/demo", leaf="")` and list children of `/tmp/demo`, never siblings in `/tmp`!).
  - Handles relative prefixes against `base_dir` (if valid).
  - **Anti-hang remote-parent guard:** if `is_network_path(parent, platform_name=_fs_platform(platform_name))` and `_lookup_health(health_cache, parent) != "ok"`, immediately returns `[]` with zero I/O!
  - Uses `to_native_path`, `safe_is_dir`, and `os.scandir` catching `(PermissionError, OSError, RuntimeError, ValueError)`; matches child directory names case-insensitively; skips children cached `"denied"`/`"offline"` in `health_cache`; returns sorted list capped at `limit`.

### `src/folio/bookmarks.py`
- Backward-compatible v2 field `"dismissed_places": list[str]` (defaults to `[]` if absent on load; validated/normalized/deduplicated/capped at `MAX_DISMISSED_PLACES = 200` on `load()`).
- `dismissed_places` property -> defensive copy `list(self._dismissed_places)`.
- `dismiss_place(path: str) -> bool`: normalizes via `_safe_norm_key` (stripping trailing slashes on UNC paths); returns `False` on `""`, whitespace, NUL, or already-dismissed; inserts newest at index 0 and trims `del self._dismissed_places[MAX_DISMISSED_PLACES:]` (newest-kept eviction so the 201st entry is never dropped!), saves atomically, returns `True`.
- `is_dismissed(path: str) -> bool`: guards via `_safe_norm_key`, returns `False` on invalid/deleted-CWD paths without raising.
- `restore_dismissed_places() -> int`: clears dismissed list, saves atomically if non-empty, returns number of restored entries.

### `src/folio/op_modals.py`
- **`PathJumpModal(ModalScreen[str | None])`:**
  - Constructor: `(current_dir: str, smart_places: Sequence[SmartPlace] = (), pinned: Sequence[RootSummary] = (), recents: Sequence[RootSummary] = (), clipboard_path: ClipboardPath | None = None, health_cache: PathHealthCache | None = None)`
  - Widgets: `#jump-dialog`, `#jump-input` (`Input`, starts empty), `#jump-clip-chip` (`Button` or clickable `Static` with `markup=False`/`Text` visible when `clipboard_path` is not None; clicking or `Alt+V` invokes `_submit_path(clipboard_path.target_dir)`), `#jump-list` (`OptionList` with deduplicated rows by normalized path and index-based `Option(Text(...), id=str(idx))` backed by `self._visible_paths: list[str]` — NEVER raw path IDs to prevent `DuplicateID`!), `#jump-error` (`Static("", id="jump-error", markup=False)`).
  - Bindings: `escape` -> cancel (`dismiss(None)`), `down`/`up` -> `action_list_down`/`action_list_up` (sets `self._list_navigated = True`), `tab` -> `Binding("tab", "tab_complete", "Complete", priority=True)` (runs `complete_path_prefix`, inserts longest common prefix or single match, keeps focus on `#jump-input` with `cursor_position = len(inp.value)`, resets `self._list_navigated = False`), `alt+v` -> `action_jump_clipboard`.
  - **Deterministic `Enter` precedence (`on_input_submitted`):**
    1. If raw is empty/whitespace or contains `\x00` and `not self._list_navigated`: call `_submit_path(raw)`.
    2. Else if `self._list_navigated` and highlighted option exists: call `_submit_path(highlighted)`.
    3. Else if raw looks like a path (starts with `/`, `\`, `~`, `.`, or drive letter `X:`) or exists relative to `self.current_dir` (never probing process CWD, and skipping if `self.current_dir` is an uncached remote path): call `_submit_path(raw)`.
    4. Else if highlighted option exists: call `_submit_path(highlighted)`.
    5. Else: call `_submit_path(raw)`.
    `OptionList.OptionSelected` and `action_jump_clipboard` also route through `_submit_path(...)`!
  - **Validation in `_submit_path(raw: str)`:** checks `"\x00"` BEFORE stripping quotes, strips whitespace & matching outer quotes, validates `is_valid_path_input`, expands `~`, checks `health_cache.get(cleaned)` before probing remote paths, resolves regular files to parent dir, checks `safe_is_dir` AND `probe_dir_access(resolved) == "ok"` (writing denied/offline outcomes into `health_cache` on UI thread!). On failure updates `#jump-error` with sanitized `_single_line` text and keeps modal open.
  - All rendered labels/paths sanitized via `_single_line` (`markup=False`/`Text`).
  - Register `ctrl+l`, `alt+left`, `alt+right` in `KEYMAP_SECTIONS` in `op_modals.py`.

### `src/folio/app.py`
- **CSS in `FolioApp.CSS`:** Add responsive CSS rules for `#jump-dialog` (`max-height: 92%`), `#jump-input` (`height: 1; border: none;`), `#jump-clip-chip`, `#jump-list` (`height: 1fr;`), `#jump-list > .option-list--option-highlighted`, and `#jump-error` so `PathJumpModal` renders cleanly at `80×24` and `120×34` with zero `tui_audit` overflow!
- **Shared Active-Pane Priority Helper (`_active_nav_pane() -> str`):**
  - Strictly `1. "pane_b" if self._is_pane_b_active()`, `2. "explorer" if self.view_mode == "explorer"`, `3. "workbench"` (matching `selected_entry`, `open_drive_anchor`, `action_add_folder`, `action_parent_folder`!).
- **Messages & Workers (`R-PL-006`):**
  - `PlacesDiscoveredMessage(generation: int, places: tuple[SmartPlace, ...])` with explicit `PlacesDiscoveredMessage.handler_name = "on_places_discovered_message"`.
  - State: `self.smart_places: tuple[SmartPlace, ...] = ()`, `self.places_generation: int = 0`, `self._places_cancel: threading.Event | None = None`.
  - `_dispatch_places_refresh() -> int`: increments `places_generation`, cancels prior `_places_cancel`, returns `gen` immediately if `not self.is_running`; builds immutable `health_snapshot: dict[str, AccessState]` on UI thread from known pins/recents/anchors/prior `smart_places` (NEVER passing mutable `self.health_cache` off-thread!), probes off-thread via `discover_places(..., pinned_keys=..., dismissed_keys=..., health_cache=health_snapshot, cancel_event=cancel_ev)`, posts `PlacesDiscoveredMessage`.
  - `on_places_discovered_message(message)`: discards when `message.generation != self.places_generation`; on match re-filters `message.places` on UI thread against `self.health_cache.get(p.path) not in {"denied", "offline"}`, stores `self.smart_places`, refreshes surfaces if running.
  - Dispatched from `on_mount` and `action_rescan`. Cancelled in `on_unmount` (`_cancel_places_worker` cancels event and increments `places_generation`).
- **Path Jump (`R-JMP-003`):**
  - Binding `Binding("ctrl+l", "path_jump", "Jump path", show=False)` + registered in `FolioCommands`.
  - `action_path_jump()`: guards `if isinstance(self.screen, ModalScreen): return`; reads pinned/recent roots via non-blocking `exists_fn` backed by `self.health_cache` (zero sync SMB I/O!), reads clipboard via testable `self._read_clipboard_safe()` -> `detect_clipboard_path(..., health_cache=self.health_cache)`, pushes `PathJumpModal` with active pane's current dir and callback `_apply_path_jump_result`.
  - `_apply_path_jump_result(target: str | None)`: routes using `_active_nav_pane()` (`"pane_b"` -> `pane_b_load_dir` + focus `#pane-b`; `"explorer"` -> `explorer_jump_to_dir` + focus `#explorer-center`; `"workbench"` -> `load_folder` + focus `#tree`), recording into per-pane history.
- **Per-Pane Navigation History (`R-NAV-001`):**
  - Bindings `Binding("alt+left", "nav_back", "Back", show=False)` and `Binding("alt+right", "nav_forward", "Forward", show=False)` + registered in `FolioCommands`.
  - Independent bounded stacks (max 64 entries) per pane key (`"workbench"`, `"pane_b"`, `"explorer"`): `_nav_back`, `_nav_forward`, `_nav_current`, `_nav_replaying: bool`.
  - `_record_nav_visit(pane: str, path: str)`: no-op when `_nav_replaying` is `True` or normalized path equals current; pushes previous current onto `_nav_back[pane]` (capped at 64), clears `_nav_forward[pane]`, sets `_nav_current[pane] = resolved`. Wired into `load_folder`, `pane_b_load_dir`, and `_explorer_load_dir`.
  - `action_nav_back()` / `action_nav_forward()`: guards `if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input): return`; operates on `_active_nav_pane()`. Pops candidate from source stack; checks `health_cache` first for remote paths, then validates `is_valid_path_input`, `safe_is_dir`, and `probe_dir_access(target) == "ok"`: if unavailable/denied/offline, logs `_single_line` warning without pushing `current` onto opposite stack (dropping only the dead entry so older valid entries remain reachable!) and keeps current folder intact. On valid target, pushes `current` onto opposite stack (capped at 64), navigates under `try: self._nav_replaying = True ... finally: self._nav_replaying = False` (clearing `explorer_finder_active` on Explorer replay and verifying `pane_b_load_dir` returns `True`), and explicitly updates `self._nav_current[pane] = resolved`.
