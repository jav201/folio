# Shared interfaces and ownership — inc-1

## File ownership groups

| Group | Owned source files | Requirements |
|---|---|---|
| `core` | `src/folio/fs_safe.py`, `src/folio/explorer.py` | `R-NET-001`, `R-NET-002`, `R-NET-003`, `R-NET-004`, `R-NET-005`, `R-NET-006`, `R-NET-007`, `R-NET-008`, `R-EXP-001`, `R-EXP-002`, `R-EXP-003`, `R-EXP-004` |
| `ui` | `src/folio/explorer_widgets.py`, `src/folio/app.py` | `R-NET-009`, `R-EXP-005`, `R-EXP-006`, `R-EXP-007`, `R-EXP-008`, `R-EXP-009`, `R-EXP-010`, `R-EXP-011` |

## Frozen public contracts (consumed by inc-1 ui and downstream inc-2..inc-6)

### `src/folio/fs_safe.py`

- `AccessState = Literal["ok", "denied", "offline"]`
- `DRIVE_REMOTE = 4`
- `safe_is_dir(path: str | Path) -> bool`
  - Returns `False` on empty/whitespace string, NUL byte, `PermissionError`, `OSError`, or non-directory.
- `safe_exists(path: str | Path) -> bool`
  - Returns `False` on empty/whitespace string, NUL byte, `PermissionError`, or `OSError`.
- `safe_resolve(path: str | Path) -> str`
  - Returns `""` on empty/whitespace string or NUL byte.
  - Otherwise tries `Path(expanded).resolve()`; on `PermissionError` or `OSError`, returns `os.path.abspath(expanded)` without raising.
- `safe_stat(path: str | Path, *, follow_symlinks: bool = False) -> os.stat_result | None`
  - Returns `None` on empty/whitespace string, NUL byte, `PermissionError`, or `OSError`.
- `is_network_path(path: str | Path, *, platform_name: str | None = None, drive_type_fn: Callable[[str], int] | None = None) -> bool`
  - Returns `True` for UNC paths (`\\server\share`, `//server/share`, `\\?\UNC\...`) and on Windows (`nt`) when `GetDriveTypeW(drive_root) == 4` (`DRIVE_REMOTE`).
  - Returns `False` on empty/NUL/local/POSIX paths and never raises.
- `probe_dir_access(path: str | Path, *, scandir_fn: Callable[[str], object] | None = None) -> AccessState`
  - Empty/whitespace/NUL path -> `"offline"`.
  - Scans via `native_path(raw)` (or injected `scandir_fn`): success (opening iterator cleanly, reading at most 0 entries needed) -> `"ok"`; `PermissionError` or `OSError` with `winerror == 5` or `errno in (errno.EACCES, errno.EPERM)` -> `"denied"`; any other `OSError` -> `"offline"`.
- `PathHealthCache(ttl_seconds: float = 30.0, clock: Callable[[], float] = time.monotonic)`
  - Thread-safe (`threading.Lock`).
  - `get(path: str) -> AccessState | None`
  - `set(path: str, state: AccessState) -> AccessState`
  - `get_or_probe(path: str, *, probe_fn: Callable[[str], AccessState] | None = None) -> AccessState`
  - `invalidate(path: str | None = None) -> None`

### `src/folio/explorer.py`

- `AnchorRoot(label: str, path: str, kind: str, is_remote: bool = False)`
- `FolderItem(name: str, path: str, modified: float | None = None, is_link: bool = False, is_hidden: bool = False, access: AccessState = "ok")`
- `list_system_anchors(..., drive_type_fn: Callable[[str], int] | None = None) -> tuple[AnchorRoot, ...]`
- `list_directory_split(..., probe_access: bool = False, health_cache: PathHealthCache | None = None) -> DirListing`
- `probe_folder_access_map(paths: Sequence[str], *, health_cache: PathHealthCache | None = None, cancel_event: threading.Event | None = None, probe_fn: Callable[[str], AccessState] | None = None) -> dict[str, AccessState]`
  - Returns `{norm_key(p): state}` for each path until cancelled.

### `src/folio/explorer_widgets.py` and `src/folio/app.py`

- Locked visual constants: `LOCKED_TAG = "LOCKED"`, `OFFLINE_TAG = "OFFLINE"`, dimmed neutral gray tone derived safely per dark/light palette (`#6E6E6E` on dark palettes, `#8A8478` on light Ledger palette).
- Column-space delimitation:
  - `#explorer-center` sits on `$panel` while `#explorer-right` sits on `$ground`, visually separating sibling panes without heavy box borders.
  - `ExplorerFilesFinderPane` renders column header row on `pal["elevated"]` and shades metadata columns (`TYPE`, `SIZE`, `MODIFIED`) on `pal["panel"]` so `NAME` and metadata stay visually delimited across all three palettes (`corgi`, `darkside`, `ledger`).
- Async worker messages in `app.py`:
  - `ExplorerRightListingMessage(generation: int, target_path: str, listing: DirListing, preserve_file: str = "")`
  - `ExplorerAccessProbeMessage(generation: int, dir_path: str, parent_dir: str | None, access_map: dict[str, AccessState])`
  - Stale messages (`message.generation != self.explorer_nav_generation`) are discarded cleanly.
