# Shared interfaces and ownership — inc-1 (post-E3 revision)

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `core` | `src/folio/fs_safe.py`, `src/folio/explorer.py` | `R-NET-001`, `R-NET-002`, `R-NET-003`, `R-NET-004`, `R-NET-005`, `R-NET-006`, `R-NET-007`, `R-NET-008`, `R-NET-010`, `R-EXP-001`, `R-EXP-002`, `R-EXP-003`, `R-EXP-004` |
| `ui` | `src/folio/explorer_widgets.py`, `src/folio/app.py` | `R-NET-009`, `R-EXP-005`, `R-EXP-006`, `R-EXP-007`, `R-EXP-008`, `R-EXP-009`, `R-EXP-010`, `R-EXP-011` |

## Frozen public contracts (consumed by inc-1 ui and downstream inc-2..inc-6)

### `src/folio/fs_safe.py`

- `AccessState = Literal["ok", "denied", "offline"]`
- `DRIVE_REMOTE = 4`
- `_DENIED_WINERRORS = frozenset({5, 65, 1314, 1326})`
- `is_valid_path_input(path: str | Path) -> bool`
  - Returns `False` when `str(path)` is empty, whitespace-only, or contains `\x00`. Does NOT strip valid non-whitespace paths (preserving legitimate leading/trailing spaces on POSIX).
- `to_native_path(path: str | Path, *, is_windows: bool | None = None) -> str`
  - Returns `""` for invalid (empty/whitespace/NUL) input.
  - On non-Windows (`is_windows=False`), returns `str(path)` unchanged.
  - On Windows (`is_windows=True`):
    - If already prefixed with `\\?\` or `\\?\UNC\`: normalizes slashes/segments safely and returns intact.
    - Converts `/` to `\`; if path starts with `\\` (UNC, including `//server/share` after slash conversion) and not `\\?\` or `\\.\`: normalizes via `ntpath.normpath` and prefixes `\\?\UNC\` (stripping leading `\\`).
    - Otherwise resolves via `ntpath.abspath` (falling back safely) and prefixes `\\?\`.
- `safe_is_dir(path: str | Path) -> bool`
  - Rejects invalid input -> `False`; expands user safely, uses `to_native_path`, catches `(PermissionError, OSError, RuntimeError, ValueError)` -> `False`.
- `safe_exists(path: str | Path) -> bool`
  - Rejects invalid input -> `False`; uses `to_native_path`, catches `(PermissionError, OSError, RuntimeError, ValueError)` -> `False`.
- `safe_resolve(path: str | Path) -> str`
  - Rejects invalid input -> `""`.
  - Expands user and calls `Path(expanded).resolve()`; on `(PermissionError, OSError, RuntimeError, ValueError)` falls back to `os.path.abspath(expanded)` (itself wrapped in `try/except (OSError, ValueError)` returning `expanded` or `""`).
- `safe_stat(path: str | Path, *, follow_symlinks: bool = False) -> os.stat_result | None`
  - Rejects invalid input -> `None`; uses `to_native_path`, catches `(PermissionError, OSError, RuntimeError, ValueError)` -> `None`.
- `is_network_path(path: str | Path, *, platform_name: str | None = None, drive_type_fn: Callable[[str], int] | None = None) -> bool`
  - Precedence (matching both `\` and `/` separators):
    1. Invalid (empty/whitespace/NUL) -> `False`.
    2. Case-insensitive prefix `\\?\unc\` or `//?/unc/` with at least one non-slash server character -> `True` (empty UNC body -> `False`).
    3. Strip `\\?\`, `//?/`, `\\.\`, or `//./` device prefix if present (NEVER treat local extended/device paths as UNC!).
    4. UNC check: starts with exactly two slashes (`\\` or `//`) followed by a non-slash character (so `///tmp` and `//` return `False`).
    5. On `plat == "nt"`, if stripped path starts with `[A-Za-z]:`, query `drive_type_fn(f"{letter.upper()}:\\") == DRIVE_REMOTE` (default Win32 `GetDriveTypeW` with `argtypes=[ctypes.c_wchar_p]`, `restype=ctypes.c_uint`), catching all exceptions -> `False`.
- `probe_dir_access(path: str | Path, *, scandir_fn: Callable[[str], object] | None = None) -> AccessState`
  - Invalid (empty/whitespace/NUL) -> `"offline"`.
  - Calls `(scandir_fn or os.scandir)(to_native_path(raw))` and ALWAYS closes the returned iterator (`with` context manager or `.close()` in `finally`) to avoid Win32 SMB handle/oplock leaks.
  - Returns `"ok"` on success; `"denied"` on `PermissionError`, `errno in (EACCES, EPERM)`, or `getattr(exc, "winerror", None) in _DENIED_WINERRORS`; `"offline"` on any other `(OSError, RuntimeError, ValueError)`.
- `PathHealthCache(ttl_seconds: float = 30.0, clock: Callable[[], float] = time.monotonic, max_entries: int = 2048)`
  - Thread-safe (`threading.Lock`). **INVARIANT: `_lock` protects dict operations ONLY and MUST NEVER be held across `probe_fn` I/O.**
  - Guards invalid (empty/whitespace/NUL) paths BEFORE calling `norm_key`: `get` -> `None`, `set`/`get_or_probe` -> `"offline"` without mutating `_entries`, `invalidate("")` -> no-op (`invalidate(None)` clears all).
  - Evicts expired entries first, then oldest entries when `len(_entries) >= max_entries`.

### `src/folio/explorer.py`

- `AnchorRoot(label: str, path: str, kind: str, is_remote: bool = False)`
- `FolderItem(name: str, path: str, modified: float | None = None, is_link: bool = False, is_hidden: bool = False, access: AccessState = "ok")`
- `list_system_anchors(..., drive_type_fn: Callable[[str], int] | None = None) -> tuple[AnchorRoot, ...]`
  - Guards `Path.home()` against `RuntimeError`/`OSError` and guards `drive_type_fn` against exceptions.
- `list_directory_split(..., probe_access: bool = False, health_cache: PathHealthCache | None = None) -> DirListing`
  - Invalid (empty/whitespace/NUL) path -> `DirListing(path="", folders=(), files=(), error="Invalid path")`.
  - Scans `to_native_path(target)` and constructs clean user-facing paths with `os.path.join(target, entry.name)` (NEVER leaks `\\?\` from `entry.path`!).
  - Treats symlinks AND Windows NTFS junctions (`entry.is_junction()` if available) as links, not traversable child folders.
  - When `probe_access=True`, computes `access` via `health_cache.get_or_probe(child_path)` or `probe_dir_access(child_path)`.
  - When `probe_access=False` and `health_cache is not None`, hydrates warm O(1) `health_cache.get(child_path)` values (`"ok"` on miss) to prevent revisit flicker.
- `probe_folder_access_map(paths: Sequence[str], *, health_cache: PathHealthCache | None = None, cancel_event: threading.Event | None = None, probe_fn: Callable[[str], AccessState] | None = None) -> dict[str, AccessState]`
  - Skips invalid (empty/whitespace/NUL) paths without calling `norm_key`.
- `find_under_root(...)`
  - Rejects invalid (empty/whitespace/NUL) root cleanly (`skipped_errors=1`).
  - Uses `safe_is_dir(root_abs)` and scans via `to_native_path(cur_dir)` while emitting clean non-prefixed paths via `os.path.join(cur_dir, name)`.

### `src/folio/explorer_widgets.py` and `src/folio/app.py`

- **Locked visual tokens (WCAG ≥ 3.4:1 on every palette surface):**
  - Dark palettes (`corgi`, `darkside`): `#6E6E6E` (CR 3.81/3.41 on Corgi, 3.96/3.62 on Darkside).
  - Light palette (`ledger`): `#756F63` (CR 3.87 on ground, 4.34 on panel, 3.42 on elevated — clearly dimmer than Ledger `dim` `#5E584B`).
  - Tags: `LOCKED` (for `denied`), `OFFLINE` (for `offline`), `NET` (for `is_remote` anchors).
  - All dynamic names/error strings strip ANSI/OSC/CSI terminal escape sequences and C0/C1 control characters and collapse embedded line breaks before `Text.append` so OSC 52 / CSI injection cannot reach the terminal and click-map `line_y` indices never desync (C-17 + CWE-150 safe).
  - `_pinned_group_for`, `MillerParentPane.render`, and `explorer_select_parent_path` guard empty/invalid paths and deleted-`cwd` `OSError` before calling `norm_key`.
- **4-Pane Alternating Surface Elevation + Shaded Column-Space Delimitation (R-EXP-008):**
  - `#explorer-parent`: `$ground`
  - `#explorer-center`: `$panel`
  - `#explorer-right`: `$ground` (column header strip padded to full width `w` on `pal["elevated"]`; metadata columns `TYPE`, `SIZE`, `MODIFIED` shaded on `pal["panel"]`)
  - `#inspector.explorer-dossier`: `$panel`
- **Explorer Cursor & Multi-Select Invariants (R-EXP-006, R-EXP-009, R-EXP-010):**
  - `explorer_folder_cursor == -1` represents zero accessible folders (all-locked directory).
  - `_explorer_highlighted_folder()` returns `None` when `not folders` OR `explorer_folder_cursor < 0` (NEVER clamps `-1` to `0`); when `0 <= cursor < len(folders)`, returns `folders[cursor]` so direct action guards can inspect `sub.access != "ok"` and emit explicit R-EXP-010 notices.
  - `MillerCurrentPane.render()` highlights zero rows when `cursor < 0` and displays an explicit all-locked notice line.
  - Shared accessible-index stepping helper used by `_explorer_load_dir`, `explorer_move_center`, `explorer_set_center_cursor`, `explorer_toggle_mark` (advance), `explorer_range_step`, and `explorer_move_parent` (skipping locked siblings).
  - Center-pane multi-select (`explorer_toggle_mark`, `explorer_range_step`, `explorer_toggle_visual`, `_explorer_apply_visual_span`, `explorer_select_all`, `explorer_click_select`) skips/blocks `access != "ok"` folders and guards `anchor < 0`.
- **Dual-Channel Async Explorer Worker Messages (R-EXP-011):**
  - `explorer_right_generation` + `_explorer_right_cancel` (per cursor move / file sort / probe-triggered cursor shift)
  - `explorer_probe_generation` + `_explorer_probe_cancel` (per directory load / hidden toggle / rescan)
  - `ExplorerRightListingMessage(generation: int, target_path: str, listing: DirListing, preserve_file: str = "")`
  - `ExplorerAccessProbeMessage(generation: int, dir_path: str, parent_dir: str | None, access_map: dict[str, AccessState])`
  - Both handlers check `self.view_mode == "explorer"`, matching generation, AND matching `dir_path` / expected right target.
  - Active workers cancelled in `on_unmount`, `action_toggle_explorer`, and `load_folder`.
  - `explorer_drill_in` verifies `norm_key(self.explorer_right_listing.path) == norm_key(sub.path)` before applying the right-listing error/leaf-file heuristic; if still pending for an accessible folder, drills safely without acting on the previous folder's listing.
