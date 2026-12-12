# Code-Wire extractor report

- Marks found: 35
- Graph nodes parsed: 35
- Real calls between marked nodes: 64
- Findings: 40 (39 drift, 1 info)
- Ambiguous call resolutions (a name matched several defs): 311
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Parameter in code, not an input in graph | 12 |
| Input type mismatch | 24 |
| Output type mismatch | 3 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:323 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:326 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:1609 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:1566 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:1798 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:1749 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1525, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:1335, src/folio/app.py:1763, src/folio/app.py:1774 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:1754 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:1753 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:787, src/folio/app.py:793 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:788, src/folio/app.py:794 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:1050, src/folio/app.py:1053, src/folio/app.py:1058, src/folio/app.py:1061, src/folio/app.py:1071, src/folio/app.py:1075, src/folio/app.py:1077 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:1054 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1979, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:2021 |
| `FolioApp.explorer_drill_in` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:2010 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:1749 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1525, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.explorer_move_center` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:1926, src/folio/app.py:1935 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2362 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:2387 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:2379 |
| `FolioApp.explorer_select_all` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.explorer_select_all` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:1963 |
| `FolioApp.explorer_select_parent_path` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:1958 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:1749 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1525, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.explorer_toggle_mark` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.load_folder` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.load_folder` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:841 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:844 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:862 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:1749 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1525, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.on_explorer_access_probe_message` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:1525, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.on_explorer_right_listing_message` | `list_directory_split` | src/folio/app.py:1335 |
| `FolioApp.pane_b_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1490, src/folio/app.py:2738, src/folio/app.py:3093 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:1101, src/folio/app.py:1335 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:1085 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:1088 |
| `MillerCurrentPane.on_click` | `FolioApp.explorer_drill_in` | src/folio/explorer_widgets.py:368 |
| `MillerParentPane.on_click` | `FolioApp.explorer_select_parent_path` | src/folio/explorer_widgets.py:144 |
| `PathHealthCache.get_or_probe` | `probe_dir_access` | src/folio/fs_safe.py:340 (ref) |
| `find_under_root` | `safe_is_dir` | src/folio/explorer.py:562 |
| `find_under_root` | `to_native_path` | src/folio/explorer.py:572, src/folio/explorer.py:640 |
| `list_directory_split` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:390 |
| `list_directory_split` | `probe_dir_access` | src/folio/explorer.py:392 |
| `list_directory_split` | `to_native_path` | src/folio/explorer.py:360 |
| `list_system_anchors` | `is_network_path` | src/folio/explorer.py:256 |
| `probe_dir_access` | `to_native_path` | src/folio/fs_safe.py:231 |
| `probe_folder_access_map` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:459 |
| `probe_folder_access_map` | `probe_dir_access` | src/folio/explorer.py:466 |
| `safe_exists` | `to_native_path` | src/folio/fs_safe.py:101 |
| `safe_is_dir` | `to_native_path` | src/folio/fs_safe.py:86 |
| `safe_stat` | `to_native_path` | src/folio/fs_safe.py:143 |

Top-level sites (no marked node above them):

- `AddFolderModal._submit`: src/folio/app.py:334, src/folio/app.py:338
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:1808, src/folio/app.py:2612, src/folio/app.py:3602, src/folio/app.py:4223
- `FolioApp._explorer_load_dir`: src/folio/app.py:1507, src/folio/app.py:1509, src/folio/app.py:1809, src/folio/app.py:1972, src/folio/app.py:2037, src/folio/app.py:2613, src/folio/app.py:2629, src/folio/app.py:2631, src/folio/app.py:3631, src/folio/app.py:3682, src/folio/app.py:4179, src/folio/app.py:4224
- `FolioApp._resolve_startup_folder`: src/folio/app.py:754, src/folio/app.py:762
- `FolioApp._seed_pane_b_path`: src/folio/app.py:1400
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:322
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:301
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:110, src/folio/explorer_widgets.py:123
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:328, src/folio/explorer_widgets.py:627, src/folio/widgets.py:1324
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:343, src/folio/explorer_widgets.py:624
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:331, src/folio/explorer_widgets.py:612
- `FolioApp.load_folder`: src/folio/app.py:1386, src/folio/app.py:2565, src/folio/app.py:3449, src/folio/app.py:3469, src/folio/app.py:3505, src/folio/app.py:3661, src/folio/app.py:764
- `FolioApp.pane_b_load_dir`: src/folio/app.py:1130, src/folio/app.py:1183, src/folio/app.py:1196, src/folio/app.py:1299, src/folio/app.py:1382, src/folio/app.py:1403, src/folio/app.py:3443, src/folio/app.py:3654
- `find_under_root`: src/folio/app.py:2464
- `list_directory_split`: src/folio/app.py:1138, src/folio/app.py:2440
- `list_system_anchors`: src/folio/app.py:2573, src/folio/app.py:625
- `safe_is_dir`: src/folio/app.py:1127, src/folio/app.py:1129, src/folio/app.py:1378, src/folio/app.py:1500, src/folio/app.py:1503, src/folio/app.py:1506, src/folio/app.py:1968, src/folio/app.py:2427, src/folio/app.py:2564, src/folio/app.py:3650, src/folio/app.py:3760, src/folio/app.py:3863, src/folio/app.py:3867, src/folio/app.py:3871, src/folio/app.py:3874
- `safe_resolve`: src/folio/app.py:1499

## Parameter in code, not an input in graph

- `src/folio/explorer.py:481` — parameter `max_hits: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_depth: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_dirs: int` not in graph
- `src/folio/explorer.py:481` — parameter `max_seconds: float` not in graph
- `src/folio/explorer.py:481` — parameter `stay_on_filesystem: bool` not in graph
- `src/folio/explorer.py:481` — parameter `emit_interval_s: float` not in graph
- `src/folio/explorer.py:481` — parameter `batch_dirs: int` not in graph
- `src/folio/explorer.py:481` — parameter `batch_hits: int` not in graph
- `src/folio/explorer.py:481` — parameter `cancel_event: threading.Event | None` not in graph
- `src/folio/explorer.py:481` — parameter `on_update: Callable[[FindEvent], None] | None` not in graph
- `src/folio/explorer.py:481` — parameter `clock: Callable[[], float]` not in graph
- `src/folio/explorer.py:481` — parameter `dev_for_path: Callable[[str], int | None] | None` not in graph

## Input type mismatch

- `src/folio/fs_safe.py:37` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:79` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:94` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:109` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:137` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:165` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:165` — `drive_type_fn`: graph `Callable[[str], Optional[int]]` vs code `Callable[[str], int] | None`
- `src/folio/fs_safe.py:222` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:222` — `scandir_fn`: graph `Callable[[str], Optional[object]]` vs code `Callable[[str], object] | None`
- `src/folio/fs_safe.py:327` — `path`: graph `str` vs code `str | Path`
- `src/folio/fs_safe.py:327` — `probe_fn`: graph `Callable[[str], Optional[str]]` vs code `Callable[[str], AccessState] | None`
- `src/folio/explorer.py:221` — `home`: graph `Optional[object]` vs code `Path | None`
- `src/folio/explorer.py:221` — `posix_mount_roots`: graph `Optional[list[object]]` vs code `Sequence[Path] | None`
- `src/folio/explorer.py:221` — `drive_type_fn`: graph `Callable[[str], Optional[int]]` vs code `Callable[[str], int] | None`
- `src/folio/explorer.py:334` — `path`: graph `str` vs code `str | Path`
- `src/folio/explorer.py:334` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:436` — `paths`: graph `list[str]` vs code `Sequence[str | Path]`
- `src/folio/explorer.py:436` — `health_cache`: graph `Optional[object]` vs code `PathHealthCache | None`
- `src/folio/explorer.py:436` — `cancel_event`: graph `Optional[object]` vs code `threading.Event | None`
- `src/folio/explorer.py:436` — `probe_fn`: graph `Callable[[str], Optional[str]]` vs code `Callable[[str], AccessState] | None`
- `src/folio/explorer.py:481` — `root`: graph `str` vs code `str | Path`
- `src/folio/explorer_widgets.py:345` — `event`: graph `object` vs code `events.Click`
- `src/folio/explorer_widgets.py:135` — `event`: graph `object` vs code `events.Click`
- `src/folio/app.py:1587` — `paths`: graph `list[str]` vs code `Sequence[str]`

## Output type mismatch

- `src/folio/fs_safe.py:137` — graph `Optional[object]` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:222` — graph `str` vs code `AccessState`
- `src/folio/fs_safe.py:327` — graph `str` vs code `AccessState`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:436` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
