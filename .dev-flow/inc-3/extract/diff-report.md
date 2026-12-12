# Code-Wire extractor report

- Marks found: 61
- Graph nodes parsed: 61
- Real calls between marked nodes: 119
- Findings: 54 (53 drift, 1 info)
- Ambiguous call resolutions (a name matched several defs): 334
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Parameter in code, not an input in graph | 12 |
| Input type mismatch | 35 |
| Default value mismatch | 2 |
| Output type mismatch | 4 |
| Info: graph names the bare container only (loose match) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `AddFolderModal._submit` | `safe_is_dir` | src/folio/app.py:359 |
| `AddFolderModal._submit` | `safe_resolve` | src/folio/app.py:362 |
| `BookmarkStore.relink_path` | `probe_dir_access` | src/folio/bookmarks.py:552 |
| `BookmarkStore.relink_path` | `safe_is_dir` | src/folio/bookmarks.py:550 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `ExplorerFilesFinderPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `FolioApp._dispatch_pane_b_access_probe` | `probe_folder_access_map` | src/folio/app.py:1198 |
| `FolioApp._dispatch_pin_health_refresh` | `probe_folder_access_map` | src/folio/app.py:889 |
| `FolioApp._explorer_dispatch_access_probe` | `probe_folder_access_map` | src/folio/app.py:1936 |
| `FolioApp._explorer_dispatch_right_listing` | `list_directory_split` | src/folio/app.py:1893 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_access_probe` | src/folio/app.py:2125 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2076 |
| `FolioApp._explorer_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:1852, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp._explorer_load_dir` | `list_directory_split` | src/folio/app.py:1660, src/folio/app.py:2090, src/folio/app.py:2101 |
| `FolioApp._explorer_load_dir` | `safe_is_dir` | src/folio/app.py:2081 |
| `FolioApp._explorer_load_dir` | `safe_resolve` | src/folio/app.py:2080 |
| `FolioApp._resolve_startup_folder` | `safe_is_dir` | src/folio/app.py:828, src/folio/app.py:834 |
| `FolioApp._resolve_startup_folder` | `safe_resolve` | src/folio/app.py:829, src/folio/app.py:835 |
| `FolioApp._seed_pane_b_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817 |
| `FolioApp._seed_pane_b_path` | `safe_is_dir` | src/folio/app.py:1308, src/folio/app.py:1311, src/folio/app.py:1316, src/folio/app.py:1319, src/folio/app.py:1329, src/folio/app.py:1333, src/folio/app.py:1335 |
| `FolioApp._seed_pane_b_path` | `safe_resolve` | src/folio/app.py:1312 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:2306, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.explorer_drill_in` | `FolioApp._explorer_load_dir` | src/folio/app.py:2348 |
| `FolioApp.explorer_drill_in` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.explorer_drill_in` | `safe_is_dir` | src/folio/app.py:2337 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2076 |
| `FolioApp.explorer_move_center` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:1852, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.explorer_move_center` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.explorer_move_parent` | `FolioApp._explorer_load_dir` | src/folio/app.py:2253, src/folio/app.py:2262 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:2689 |
| `FolioApp.explorer_open_in_workbench` | `FolioApp.load_folder` | src/folio/app.py:2714 |
| `FolioApp.explorer_open_in_workbench` | `safe_is_dir` | src/folio/app.py:2706 |
| `FolioApp.explorer_select_all` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.explorer_select_all` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.explorer_select_parent_path` | `FolioApp._explorer_load_dir` | src/folio/app.py:2290 |
| `FolioApp.explorer_select_parent_path` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.explorer_select_parent_path` | `safe_is_dir` | src/folio/app.py:2285 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2076 |
| `FolioApp.explorer_toggle_mark` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:1852, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.explorer_toggle_mark` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.load_folder` | `BookmarkStore.group_for_path` | src/folio/app.py:1056 |
| `FolioApp.load_folder` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.load_folder` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:998 |
| `FolioApp.load_folder` | `safe_resolve` | src/folio/app.py:1001 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:1019 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_dispatch_right_listing` | src/folio/app.py:2076 |
| `FolioApp.on_explorer_access_probe_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:1852, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.on_explorer_access_probe_message` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.on_explorer_right_listing_message` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:1852, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.on_explorer_right_listing_message` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.on_pane_b_access_probe_message` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.open_drive_anchor` | `FolioApp._explorer_load_dir` | src/folio/app.py:2299 |
| `FolioApp.open_drive_anchor` | `FolioApp.load_folder` | src/folio/app.py:964 |
| `FolioApp.open_drive_anchor` | `FolioApp.pane_b_load_dir` | src/folio/app.py:956 |
| `FolioApp.open_drive_anchor` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.open_drive_anchor` | `probe_dir_access` | src/folio/app.py:944 |
| `FolioApp.open_drive_anchor` | `safe_is_dir` | src/folio/app.py:2295, src/folio/app.py:930 |
| `FolioApp.open_drive_anchor` | `safe_resolve` | src/folio/app.py:939 |
| `FolioApp.pane_b_drill_in` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.pane_b_drill_in` | `FolioApp.pane_b_load_dir` | src/folio/app.py:1463 |
| `FolioApp.pane_b_drill_in` | `list_directory_split` | src/folio/app.py:1660 |
| `FolioApp.pane_b_load_dir` | `FolioApp._dispatch_pane_b_access_probe` | src/folio/app.py:1388 |
| `FolioApp.pane_b_load_dir` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.pane_b_load_dir` | `list_directory_split` | src/folio/app.py:1368, src/folio/app.py:1660 |
| `FolioApp.pane_b_load_dir` | `probe_dir_access` | src/folio/app.py:1353 |
| `FolioApp.pane_b_load_dir` | `safe_is_dir` | src/folio/app.py:1344 |
| `FolioApp.pane_b_load_dir` | `safe_resolve` | src/folio/app.py:1348 |
| `FolioApp.pane_b_select_all` | `FolioApp._explorer_highlighted_folder` | src/folio/app.py:1817, src/folio/app.py:3066, src/folio/app.py:3421 |
| `FolioApp.pane_b_select_all` | `list_directory_split` | src/folio/app.py:1660 |
| `MillerCurrentPane.on_click` | `FolioApp.explorer_drill_in` | src/folio/explorer_widgets.py:368 |
| `MillerCurrentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerCurrentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `MillerParentPane.on_click` | `FolioApp.explorer_select_parent_path` | src/folio/explorer_widgets.py:144 |
| `MillerParentPane.render` | `BookmarkStore.group_for_path` | src/folio/explorer_widgets.py:79 |
| `MillerParentPane.render` | `BookmarkStore.is_pinned` | src/folio/explorer_widgets.py:77 |
| `PathHealthCache.get_or_probe` | `probe_dir_access` | src/folio/fs_safe.py:340 (ref) |
| `QuickDock.action_activate_item` | `safe_is_dir` | src/folio/widgets.py:176 |
| `QuickDock.on_click` | `FolioApp.open_drive_anchor` | src/folio/widgets.py:226, src/folio/widgets.py:231 |
| `QuickDock.on_click` | `QuickDock.action_activate_item` | src/folio/widgets.py:236 |
| `find_under_root` | `safe_is_dir` | src/folio/explorer.py:562 |
| `find_under_root` | `to_native_path` | src/folio/explorer.py:572, src/folio/explorer.py:640 |
| `list_directory_split` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:390 |
| `list_directory_split` | `probe_dir_access` | src/folio/explorer.py:392 |
| `list_directory_split` | `to_native_path` | src/folio/explorer.py:360 |
| `list_system_anchors` | `is_network_path` | src/folio/explorer.py:256 |
| `plan_extract` | `probe_dir_access` | src/folio/fileops.py:890, src/folio/fileops.py:901 |
| `plan_extract` | `safe_exists` | src/folio/fileops.py:852, src/folio/fileops.py:886, src/folio/fileops.py:899 |
| `plan_extract` | `safe_is_dir` | src/folio/fileops.py:888, src/folio/fileops.py:899 |
| `plan_extract` | `safe_stat` | src/folio/fileops.py:854 |
| `plan_extract` | `to_native_path` | src/folio/fileops.py:851, src/folio/fileops.py:874 |
| `plan_transfer` | `probe_dir_access` | src/folio/fileops.py:185, src/folio/fileops.py:232 |
| `plan_transfer` | `safe_exists` | src/folio/fileops.py:181 |
| `plan_transfer` | `safe_is_dir` | src/folio/fileops.py:183 |
| `plan_transfer` | `safe_stat` | src/folio/fileops.py:102, src/folio/fileops.py:116, src/folio/fileops.py:147, src/folio/fileops.py:176, src/folio/fileops.py:214, src/folio/fileops.py:258 |
| `plan_transfer` | `to_native_path` | src/folio/fileops.py:111 |
| `plan_zip` | `probe_dir_access` | src/folio/fileops.py:635, src/folio/fileops.py:669 |
| `plan_zip` | `safe_exists` | src/folio/fileops.py:631 |
| `plan_zip` | `safe_is_dir` | src/folio/fileops.py:633 |
| `plan_zip` | `safe_stat` | src/folio/fileops.py:102, src/folio/fileops.py:116, src/folio/fileops.py:147, src/folio/fileops.py:626, src/folio/fileops.py:656, src/folio/fileops.py:680 |
| `plan_zip` | `to_native_path` | src/folio/fileops.py:111 |
| `probe_dir_access` | `to_native_path` | src/folio/fs_safe.py:231 |
| `probe_folder_access_map` | `PathHealthCache.get_or_probe` | src/folio/explorer.py:459 |
| `probe_folder_access_map` | `probe_dir_access` | src/folio/explorer.py:466 |
| `safe_create_file` | `safe_is_dir` | src/folio/fileops.py:476 |
| `safe_create_file` | `safe_stat` | src/folio/fileops.py:483 |
| `safe_create_file` | `to_native_path` | src/folio/fileops.py:480 |
| `safe_create_folder` | `safe_is_dir` | src/folio/fileops.py:452 |
| `safe_create_folder` | `safe_stat` | src/folio/fileops.py:459 |
| `safe_create_folder` | `to_native_path` | src/folio/fileops.py:456 |
| `safe_exists` | `to_native_path` | src/folio/fs_safe.py:101 |
| `safe_is_dir` | `to_native_path` | src/folio/fs_safe.py:86 |
| `safe_rename` | `safe_stat` | src/folio/fileops.py:426, src/folio/fileops.py:437 |
| `safe_rename` | `to_native_path` | src/folio/fileops.py:423, src/folio/fileops.py:430 |
| `safe_stat` | `to_native_path` | src/folio/fs_safe.py:143 |
| `send_to_trash` | `safe_resolve` | src/folio/fileops.py:1093 |
| `send_to_trash` | `safe_stat` | src/folio/fileops.py:1091, src/folio/fileops.py:1096, src/folio/fileops.py:1128, src/folio/fileops.py:1155, src/folio/fileops.py:147 |

Top-level sites (no marked node above them):

- `AddFolderModal._submit`: src/folio/app.py:370, src/folio/app.py:374
- `BookmarkStore.all_roots_by_frecency`: src/folio/op_modals.py:502
- `BookmarkStore.group_for_path`: src/folio/app.py:3946
- `BookmarkStore.is_pinned`: src/folio/app.py:4002
- `BookmarkStore.relink_path`: src/folio/app.py:3828
- `FolioApp._dispatch_pane_b_access_probe`: src/folio/app.py:1423
- `FolioApp._dispatch_pin_health_refresh`: src/folio/app.py:2895, src/folio/app.py:3834, src/folio/app.py:3960, src/folio/app.py:4012, src/folio/app.py:4543, src/folio/app.py:807
- `FolioApp._explorer_highlighted_folder`: src/folio/app.py:2135, src/folio/app.py:2940, src/folio/app.py:3932, src/folio/app.py:4556
- `FolioApp._explorer_load_dir`: src/folio/app.py:1834, src/folio/app.py:1836, src/folio/app.py:2136, src/folio/app.py:2364, src/folio/app.py:2941, src/folio/app.py:2957, src/folio/app.py:2959, src/folio/app.py:3962, src/folio/app.py:4014, src/folio/app.py:4511, src/folio/app.py:4557
- `FolioApp._resolve_startup_folder`: src/folio/app.py:794, src/folio/app.py:802
- `FolioApp._seed_pane_b_path`: src/folio/app.py:1727
- `FolioApp.explorer_drill_in`: src/folio/explorer_widgets.py:322
- `FolioApp.explorer_move_center`: src/folio/explorer_widgets.py:301
- `FolioApp.explorer_move_parent`: src/folio/explorer_widgets.py:110, src/folio/explorer_widgets.py:123
- `FolioApp.explorer_open_in_workbench`: src/folio/explorer_widgets.py:328, src/folio/explorer_widgets.py:627, src/folio/widgets.py:1724
- `FolioApp.explorer_select_all`: src/folio/explorer_widgets.py:343, src/folio/explorer_widgets.py:624
- `FolioApp.explorer_toggle_mark`: src/folio/explorer_widgets.py:331, src/folio/explorer_widgets.py:612
- `FolioApp.load_folder`: src/folio/app.py:1712, src/folio/app.py:2892, src/folio/app.py:3777, src/folio/app.py:3797, src/folio/app.py:3835, src/folio/app.py:3992, src/folio/app.py:804
- `FolioApp.pane_b_drill_in`: src/folio/widgets.py:1490, src/folio/widgets.py:1493
- `FolioApp.pane_b_load_dir`: src/folio/app.py:1399, src/folio/app.py:1476, src/folio/app.py:1603, src/folio/app.py:1708, src/folio/app.py:1730, src/folio/app.py:3771, src/folio/app.py:3985
- `FolioApp.pane_b_select_all`: src/folio/widgets.py:1505
- `find_under_root`: src/folio/app.py:2791
- `list_directory_split`: src/folio/app.py:1407, src/folio/app.py:2767
- `list_system_anchors`: src/folio/app.py:2901, src/folio/app.py:663
- `plan_extract`: src/folio/op_modals.py:961
- `plan_transfer`: src/folio/op_modals.py:318
- `plan_zip`: src/folio/op_modals.py:774
- `safe_create_file`: src/folio/app.py:4449
- `safe_create_folder`: src/folio/app.py:4495
- `safe_is_dir`: src/folio/app.py:1396, src/folio/app.py:1398, src/folio/app.py:1704, src/folio/app.py:1827, src/folio/app.py:1830, src/folio/app.py:1833, src/folio/app.py:2754, src/folio/app.py:2891, src/folio/app.py:3981, src/folio/app.py:4092, src/folio/app.py:4195, src/folio/app.py:4199, src/folio/app.py:4203, src/folio/app.py:4206
- `safe_rename`: src/folio/app.py:4398
- `safe_resolve`: src/folio/app.py:1826
- `send_to_trash`: src/folio/op_modals.py:1159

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
- `src/folio/app.py:1914` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:152` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:604` — `source_paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:417` — `source_path`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:446` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:470` — `parent_dir`: graph `str` vs code `str | Path`
- `src/folio/fileops.py:1105` — `paths`: graph `list[str]` vs code `Sequence[str]`
- `src/folio/fileops.py:1105` — `which`: graph `Optional[object]` vs code `Callable[[str], str | None] | None`
- `src/folio/fileops.py:1105` — `run_cmd`: graph `Optional[object]` vs code `Callable[..., object]`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph `Optional[object]` vs code `Callable[[str], None]`
- `src/folio/widgets.py:196` — `event`: graph `object` vs code `events.Click`
- `src/folio/widgets.py:1507` — `event`: graph `object` vs code `events.Click`

## Default value mismatch

- `src/folio/fileops.py:1105` — `run_cmd`: graph default `None` vs code default `subprocess.run`
- `src/folio/fileops.py:1105` — `win32_trash_fn`: graph default `None` vs code default `_win32_send_to_recycle_bin`

## Output type mismatch

- `src/folio/fs_safe.py:137` — graph `Optional[object]` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:222` — graph `str` vs code `AccessState`
- `src/folio/fs_safe.py:327` — graph `str` vs code `AccessState`
- `src/folio/app.py:1339` — graph `None` vs code `bool`

## Info: graph names the bare container only (loose match)

- `src/folio/explorer.py:436` — output: graph `dict[str, str]` vs code `dict[str, AccessState]`
