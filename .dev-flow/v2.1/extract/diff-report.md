# Code-Wire extractor report

- Marks found: 24
- Graph nodes parsed: 24
- Real calls between marked nodes: 32
- Findings: 37 (37 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 413
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Input in graph, not a parameter in code | 1 |
| Parameter in code, not an input in graph | 1 |
| Input type mismatch | 6 |
| Default value mismatch | 17 |
| Output type mismatch | 12 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `FolioApp._apply_quiet_fs_changes` | `FolioApp._dispatch_fs_watch_poll` | src/folio/app.py:2817 |
| `FolioApp._apply_quiet_fs_changes` | `FolioApp.refresh_surfaces` | src/folio/app.py:1615, src/folio/app.py:2815, src/folio/app.py:2852 |
| `FolioApp._apply_quiet_fs_changes` | `is_watchable_local_dir` | src/folio/app.py:1400 |
| `FolioApp._collect_watched_local_dirs` | `is_watchable_local_dir` | src/folio/app.py:1282 |
| `FolioApp._dispatch_fs_watch_poll` | `FolioApp._collect_watched_local_dirs` | src/folio/app.py:1317 |
| `FolioApp._dispatch_fs_watch_poll` | `capture_many_snapshots` | src/folio/app.py:1334 |
| `FolioApp._dispatch_fs_watch_poll` | `detect_changed_dirs` | src/folio/app.py:1347 |
| `FolioApp._dispatch_fs_watch_poll` | `is_watchable_local_dir` | src/folio/app.py:1313 |
| `FolioApp._insert_workbench_created_entry` | `FolioApp.refresh_surfaces` | src/folio/app.py:6795 |
| `FolioApp._render_top_bar` | `TopBar.set_bar_content` | src/folio/app.py:5350 |
| `FolioApp.action_new_folder` | `FolioApp._apply_quiet_fs_changes` | src/folio/app.py:6836 |
| `FolioApp.action_new_folder` | `FolioApp._insert_workbench_created_entry` | src/folio/app.py:6838, src/folio/app.py:6859 |
| `FolioApp.action_new_folder` | `FolioApp.action_rescan` | src/folio/app.py:6839, src/folio/app.py:6857, src/folio/app.py:6863 |
| `FolioApp.action_new_folder` | `FolioApp.refresh_surfaces` | src/folio/app.py:5732, src/folio/app.py:5752, src/folio/app.py:5769 |
| `FolioApp.action_rescan` | `FolioApp._dispatch_fs_watch_poll` | src/folio/app.py:2817, src/folio/app.py:3587, src/folio/app.py:6907, src/folio/app.py:6946, src/folio/app.py:6951, src/folio/app.py:6961, src/folio/app.py:6980 |
| `FolioApp.action_rescan` | `FolioApp.refresh_surfaces` | src/folio/app.py:2815, src/folio/app.py:2852, src/folio/app.py:3585, src/folio/app.py:4257, src/folio/app.py:4290, src/folio/app.py:4305, src/folio/app.py:4309, src/folio/app.py:4351, src/folio/app.py:4440, src/folio/app.py:4474, src/folio/app.py:6906, src/folio/app.py:6939, src/folio/app.py:6950, src/folio/app.py:6959, src/folio/app.py:6977 |
| `FolioApp.on_app_focus` | `FolioApp._dispatch_fs_watch_poll` | src/folio/app.py:1227 |
| `FolioApp.on_bash_finished_message` | `FolioApp._dispatch_fs_watch_poll` | src/folio/app.py:2817, src/folio/app.py:3587, src/folio/app.py:7261 |
| `FolioApp.on_bash_finished_message` | `FolioApp.refresh_surfaces` | src/folio/app.py:2815, src/folio/app.py:3585 |
| `FolioApp.on_fs_watch_change_message` | `FolioApp._apply_quiet_fs_changes` | src/folio/app.py:1396 |
| `FolioApp.on_fs_watch_change_message` | `FolioApp._collect_watched_local_dirs` | src/folio/app.py:1386 |
| `FolioApp.on_mount` | `FolioApp._dispatch_fs_watch_poll` | src/folio/app.py:1168, src/folio/app.py:2488, src/folio/app.py:3587 |
| `FolioApp.on_mount` | `FolioApp.refresh_surfaces` | src/folio/app.py:1158, src/folio/app.py:2484, src/folio/app.py:3585, src/folio/app.py:4290 |
| `FolioApp.on_unmount` | `FolioApp._stop_fs_watch` | src/folio/app.py:1209 |
| `FolioApp.refresh_surfaces` | `FolioApp._render_top_bar` | src/folio/app.py:5469 |
| `FolioCommands._items` | `FolioApp.action_new_folder` | src/folio/app.py:676 |
| `FolioCommands._items` | `FolioApp.action_rescan` | src/folio/app.py:677 |
| `TopBar.on_click` | `FolioApp.action_new_folder` | src/folio/widgets.py:626 |
| `TopBar.on_click` | `FolioApp.action_rescan` | src/folio/widgets.py:628 |
| `capture_dir_snapshot` | `is_watchable_local_dir` | src/folio/fs_watch.py:336 |
| `capture_many_snapshots` | `capture_dir_snapshot` | src/folio/fs_watch.py:428 |
| `capture_many_snapshots` | `is_watchable_local_dir` | src/folio/fs_watch.py:424 |

Top-level sites (no marked node above them):

- `FolioApp._dispatch_fs_watch_poll`: src/folio/app.py:1230
- `FolioApp.action_rescan`: src/folio/app.py:6370, src/folio/app.py:6408, src/folio/app.py:6466, src/folio/app.py:6555, src/folio/app.py:6604, src/folio/app.py:6629, src/folio/app.py:6687, src/folio/app.py:6697, src/folio/app.py:6701, src/folio/app.py:7350
- `FolioApp.refresh_surfaces`: src/folio/app.py:1177, src/folio/app.py:1777, src/folio/app.py:2060, src/folio/app.py:2068, src/folio/app.py:2075, src/folio/app.py:2083, src/folio/app.py:2124, src/folio/app.py:2156, src/folio/app.py:2174, src/folio/app.py:2197, src/folio/app.py:2246, src/folio/app.py:2260, src/folio/app.py:2400, src/folio/app.py:2507, src/folio/app.py:2526, src/folio/app.py:2865, src/folio/app.py:2875, src/folio/app.py:2929, src/folio/app.py:2948, src/folio/app.py:2958, src/folio/app.py:2971, src/folio/app.py:2987, src/folio/app.py:3016, src/folio/app.py:3025, src/folio/app.py:3031, src/folio/app.py:3125, src/folio/app.py:3136, src/folio/app.py:3160, src/folio/app.py:3168, src/folio/app.py:3187, src/folio/app.py:3194, src/folio/app.py:3429, src/folio/app.py:3522, src/folio/app.py:3598, src/folio/app.py:3618, src/folio/app.py:3634, src/folio/app.py:3665, src/folio/app.py:3679, src/folio/app.py:3696, src/folio/app.py:3714, src/folio/app.py:3797, src/folio/app.py:3827, src/folio/app.py:3844, src/folio/app.py:3854, src/folio/app.py:3990, src/folio/app.py:4004, src/folio/app.py:4033, src/folio/app.py:4047, src/folio/app.py:4057, src/folio/app.py:4083, src/folio/app.py:4100, src/folio/app.py:4153, src/folio/app.py:4169, src/folio/app.py:4400, src/folio/app.py:4411, src/folio/app.py:4527, src/folio/app.py:4535, src/folio/app.py:4579, src/folio/app.py:4599, src/folio/app.py:4623, src/folio/app.py:4636, src/folio/app.py:4654, src/folio/app.py:5089, src/folio/app.py:5541, src/folio/app.py:5550, src/folio/app.py:5590, src/folio/app.py:5628, src/folio/app.py:5634, src/folio/app.py:5645, src/folio/app.py:5656, src/folio/app.py:5664, src/folio/app.py:5797, src/folio/app.py:5804, src/folio/app.py:5808, src/folio/app.py:5822, src/folio/app.py:5844, src/folio/app.py:5848, src/folio/app.py:5855, src/folio/app.py:5874, src/folio/app.py:5889, src/folio/app.py:5894, src/folio/app.py:5900, src/folio/app.py:5918, src/folio/app.py:5934, src/folio/app.py:5944, src/folio/app.py:5960, src/folio/app.py:6006, src/folio/app.py:6068, src/folio/app.py:6094, src/folio/app.py:6111, src/folio/app.py:6171, src/folio/app.py:6225, src/folio/app.py:6468, src/folio/app.py:6606, src/folio/app.py:6695, src/folio/app.py:6885, src/folio/app.py:7008, src/folio/app.py:7033, src/folio/app.py:7042, src/folio/app.py:7050, src/folio/app.py:7106, src/folio/app.py:7125, src/folio/app.py:7365, src/folio/app.py:7373, src/folio/app.py:7378, src/folio/op_modals.py:725, src/folio/widgets.py:1230, src/folio/widgets.py:1238, src/folio/widgets.py:1251
- `FolioCommands._items`: src/folio/app.py:689, src/folio/app.py:694

## Input in graph, not a parameter in code

- `src/folio/app.py:1225` — graph input `event` not a parameter of `FolioApp.on_app_focus`

## Parameter in code, not an input in graph

- `src/folio/app.py:1225` — parameter `_event: AppFocus` not in graph

## Input type mismatch

- `src/folio/fs_watch.py:247` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/fs_watch.py:390` — `paths`: graph `Sequence[str]` vs code `Sequence[str | Path]`
- `src/folio/fs_watch.py:390` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/fs_watch.py:390` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/widgets.py:611` — `event`: graph `Click` vs code `events.Click`

## Default value mismatch

- `src/folio/fs_watch.py:247` — `health_cache`: graph no default vs code default `None`
- `src/folio/fs_watch.py:247` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `max_entries`: graph no default vs code default `DEFAULT_WATCH_MAX_ENTRIES`
- `src/folio/fs_watch.py:318` — `health_cache`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/fs_watch.py:390` — `max_entries`: graph no default vs code default `DEFAULT_WATCH_MAX_ENTRIES`
- `src/folio/fs_watch.py:390` — `max_dirs`: graph no default vs code default `MAX_WATCHED_DIRS`
- `src/folio/fs_watch.py:390` — `health_cache`: graph no default vs code default `None`
- `src/folio/fs_watch.py:390` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/fs_watch.py:390` — `cancel_event`: graph no default vs code default `None`
- `src/folio/widgets.py:590` — `action_spans`: graph no default vs code default `()`
- `src/folio/app.py:6798` — `force_create`: graph no default vs code default `False`
- `src/folio/app.py:6887` — `force`: graph no default vs code default `True`
- `src/folio/app.py:1249` — `extra_paths`: graph no default vs code default `()`
- `src/folio/app.py:1288` — `reason`: graph no default vs code default `'timer'`
- `src/folio/app.py:1288` — `force_paths`: graph no default vs code default `()`
- `src/folio/app.py:1476` — `reason`: graph no default vs code default `'timer'`

## Output type mismatch

- `src/folio/fs_watch.py:247` — graph `None` vs code `bool`
- `src/folio/fs_watch.py:318` — graph `None` vs code `DirectoryWatchSnapshot`
- `src/folio/fs_watch.py:390` — graph `None` vs code `dict[str, DirectoryWatchSnapshot]`
- `src/folio/fs_watch.py:450` — graph `None` vs code `tuple[str, ...]`
- `src/folio/widgets.py:637` — graph `None` vs code `Text`
- `src/folio/explorer_widgets.py:704` — graph `None` vs code `Text`
- `src/folio/app.py:1115` — graph `None` vs code `ComposeResult`
- `src/folio/app.py:6714` — graph `None` vs code `bool`
- `src/folio/app.py:1249` — graph `None` vs code `tuple[str, ...]`
- `src/folio/app.py:1288` — graph `None` vs code `int`
- `src/folio/app.py:1476` — graph `None` vs code `bool`
- `src/folio/app.py:617` — graph `None` vs code `list[tuple[str, str, object]]`
