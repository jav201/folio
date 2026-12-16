# Code-Wire extractor report

- Marks found: 39
- Graph nodes parsed: 39
- Real calls between marked nodes: 106
- Findings: 80 (80 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 505
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Input in graph, not a parameter in code | 11 |
| Parameter in code, not an input in graph | 9 |
| Input type mismatch | 4 |
| Default value mismatch | 25 |
| Output type mismatch | 30 |
| Return unannotated in code (cannot compare) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `FolioApp._preview_for_path` | `read_file_preview` | src/folio/app.py:5396, src/folio/app.py:5408 |
| `FolioApp._prune_expanded_for_current_root` | `FolioApp._save_expanded_state` | src/folio/app.py:2947 |
| `FolioApp._prune_expanded_for_current_root` | `_is_descendant_path_key` | src/folio/app.py:2944, src/folio/app.py:477 |
| `FolioApp._restore_expanded_state` | `_is_descendant_path_key` | src/folio/app.py:2916, src/folio/app.py:2917, src/folio/app.py:2920, src/folio/app.py:2924, src/folio/app.py:477 |
| `FolioApp._save_expanded_state` | `_is_descendant_path_key` | src/folio/app.py:477 |
| `FolioApp._scan_single_dir_metadata` | `is_denied_error` | src/folio/app.py:1735, src/folio/app.py:1766, src/folio/app.py:1776 |
| `FolioApp._scan_single_dir_metadata` | `is_link_reparse_stat` | src/folio/app.py:1786 |
| `FolioApp._scan_single_dir_metadata` | `is_safe_traversable_dir_stat` | src/folio/app.py:1725, src/folio/app.py:1790 |
| `FolioApp._scan_single_dir_metadata` | `safe_stat` | src/folio/app.py:1724, src/folio/app.py:1780 |
| `FolioApp._scan_single_dir_metadata` | `strip_local_extended_prefix` | src/folio/app.py:1737 |
| `FolioApp._spawn_explorer_preview_worker` | `_probe_local_regular_file` | src/folio/app.py:5579 |
| `FolioApp._spawn_explorer_preview_worker` | `read_file_preview` | src/folio/app.py:5604, src/folio/app.py:5616 |
| `FolioApp.action_plugin_inspect` | `_probe_local_regular_file` | src/folio/app.py:7109 |
| `FolioApp.action_toggle_explorer` | `FolioApp._preview_for_path` | src/folio/app.py:5442 |
| `FolioApp.action_toggle_explorer` | `FolioApp._save_expanded_state` | src/folio/app.py:5246 |
| `FolioApp.action_toggle_explorer` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5751, src/folio/app.py:5839 |
| `FolioApp.action_toggle_explorer` | `FolioApp.load_folder` | src/folio/app.py:5287 |
| `FolioApp.action_toggle_explorer` | `_probe_local_regular_file` | src/folio/app.py:2826, src/folio/app.py:2854, src/folio/app.py:5758 |
| `FolioApp.action_toggle_explorer` | `capture_dir_snapshot` | src/folio/fs_watch.py:436 |
| `FolioApp.action_toggle_explorer` | `probe_dir_access` | src/folio/explorer.py:392, src/folio/explorer.py:465, src/folio/places.py:1686, src/folio/places.py:1692 |
| `FolioApp.action_toggle_explorer` | `safe_is_dir` | src/folio/app.py:3969, src/folio/app.py:3972, src/folio/app.py:3975, src/folio/app.py:4226, src/folio/app.py:5286 |
| `FolioApp.action_toggle_explorer` | `safe_stat` | src/folio/places.py:1678 |
| `FolioApp.load_folder` | `FolioApp._preview_for_path` | src/folio/app.py:5442 |
| `FolioApp.load_folder` | `FolioApp._restore_expanded_state` | src/folio/app.py:2999 |
| `FolioApp.load_folder` | `FolioApp._save_expanded_state` | src/folio/app.py:2977 |
| `FolioApp.load_folder` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5751, src/folio/app.py:5839 |
| `FolioApp.load_folder` | `_probe_local_regular_file` | src/folio/app.py:2826, src/folio/app.py:2854, src/folio/app.py:5758 |
| `FolioApp.load_folder` | `capture_dir_snapshot` | src/folio/fs_watch.py:436 |
| `FolioApp.load_folder` | `probe_dir_access` | src/folio/explorer.py:392 |
| `FolioApp.load_folder` | `safe_is_dir` | src/folio/app.py:2953 |
| `FolioApp.load_folder` | `safe_stat` | src/folio/app.py:2980 |
| `FolioApp.on_scan_message` | `FolioApp._preview_for_path` | src/folio/app.py:5442 |
| `FolioApp.on_scan_message` | `FolioApp._prune_expanded_for_current_root` | src/folio/app.py:3064 |
| `FolioApp.on_scan_message` | `FolioApp._save_expanded_state` | src/folio/app.py:3133 |
| `FolioApp.on_scan_message` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5751, src/folio/app.py:5839 |
| `FolioApp.on_scan_message` | `_is_descendant_path_key` | src/folio/app.py:3077, src/folio/app.py:3084, src/folio/app.py:3102, src/folio/app.py:3120 |
| `FolioApp.on_scan_message` | `_probe_local_regular_file` | src/folio/app.py:2826, src/folio/app.py:2854, src/folio/app.py:5758 |
| `FolioApp.on_scan_message` | `probe_dir_access` | src/folio/explorer.py:392 |
| `MetadataScanner._open_scandir` | `is_denied_error` | src/folio/scanner.py:126 |
| `MetadataScanner._open_scandir` | `strip_local_extended_prefix` | src/folio/scanner.py:128 |
| `MetadataScanner._read_directory` | `MetadataScanner._open_scandir` | src/folio/scanner.py:149 |
| `MetadataScanner._read_directory` | `is_denied_error` | src/folio/scanner.py:166, src/folio/scanner.py:176, src/folio/scanner.py:228 |
| `MetadataScanner._read_directory` | `is_link_reparse_stat` | src/folio/scanner.py:186 |
| `MetadataScanner._read_directory` | `is_safe_traversable_dir_stat` | src/folio/scanner.py:190 |
| `MetadataScanner._read_directory` | `safe_stat` | src/folio/scanner.py:180 |
| `_classify_compare_target` | `is_link_reparse_stat` | src/folio/app.py:693 |
| `_classify_compare_target` | `safe_stat` | src/folio/app.py:692 |
| `_is_safe_zip_member` | `is_link_reparse_stat` | src/folio/fileops.py:849 |
| `_is_safe_zip_member` | `safe_stat` | src/folio/fileops.py:848 |
| `_open_regular_file` | `is_denied_error` | src/folio/compare_folder.py:835, src/folio/compare_folder.py:855 |
| `_open_regular_file` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:842 |
| `_open_regular_file` | `strip_local_extended_prefix` | src/folio/compare_folder.py:837, src/folio/compare_folder.py:859 |
| `_probe_local_regular_file` | `is_link_reparse_stat` | src/folio/app.py:503 |
| `_probe_local_regular_file` | `is_unhydrated_cloud_stat` | src/folio/app.py:512 |
| `_probe_local_regular_file` | `safe_stat` | src/folio/app.py:500 |
| `_read_zip_preview` | `is_denied_error` | src/folio/preview.py:120 |
| `_read_zip_preview` | `strip_local_extended_prefix` | src/folio/preview.py:122 |
| `_validate_root_dir` | `is_denied_error` | src/folio/compare_folder.py:453 |
| `_validate_root_dir` | `strip_local_extended_prefix` | src/folio/compare_folder.py:455 |
| `_walk_tree_entries` | `is_denied_error` | src/folio/compare_folder.py:595 |
| `_walk_tree_entries` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:667 |
| `_walk_tree_entries` | `strip_local_extended_prefix` | src/folio/compare_folder.py:597 |
| `capture_dir_snapshot` | `is_denied_error` | src/folio/fs_watch.py:366 |
| `capture_dir_snapshot` | `safe_stat` | src/folio/fs_watch.py:343 |
| `capture_dir_snapshot` | `src/folio/fs_watch.py:_is_reparse_point` | src/folio/fs_watch.py:308, src/folio/fs_watch.py:348 |
| `capture_dir_snapshot` | `strip_local_extended_prefix` | src/folio/fs_watch.py:368 |
| `execute_extract` | `_is_safe_zip_member` | src/folio/fileops.py:1071 |
| `execute_extract` | `is_denied_error` | src/folio/fileops.py:869 |
| `execute_extract` | `safe_stat` | src/folio/fileops.py:150 |
| `execute_extract` | `strip_local_extended_prefix` | src/folio/fileops.py:871 |
| `is_link_reparse_stat` | `is_cloud_reparse_tag` | src/folio/fs_safe.py:93 |
| `is_safe_traversable_dir_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:126 |
| `is_unhydrated_cloud_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:100 |
| `plan_extract` | `_is_safe_zip_member` | src/folio/fileops.py:1002, src/folio/fileops.py:1010 |
| `plan_extract` | `is_denied_error` | src/folio/fileops.py:869, src/folio/fileops.py:910, src/folio/fileops.py:948 |
| `plan_extract` | `is_link_reparse_stat` | src/folio/fileops.py:962 |
| `plan_extract` | `probe_dir_access` | src/folio/fileops.py:968, src/folio/fileops.py:979 |
| `plan_extract` | `safe_exists` | src/folio/fileops.py:898, src/folio/fileops.py:964, src/folio/fileops.py:977 |
| `plan_extract` | `safe_is_dir` | src/folio/fileops.py:966, src/folio/fileops.py:977 |
| `plan_extract` | `safe_stat` | src/folio/fileops.py:900 |
| `plan_extract` | `strip_local_extended_prefix` | src/folio/fileops.py:871, src/folio/fileops.py:912, src/folio/fileops.py:920, src/folio/fileops.py:950 |
| `plan_transfer` | `is_link_reparse_stat` | src/folio/fileops.py:182, src/folio/fileops.py:226 |
| `plan_transfer` | `probe_dir_access` | src/folio/fileops.py:188, src/folio/fileops.py:253 |
| `plan_transfer` | `safe_exists` | src/folio/fileops.py:184 |
| `plan_transfer` | `safe_is_dir` | src/folio/fileops.py:186 |
| `plan_transfer` | `safe_stat` | src/folio/fileops.py:105, src/folio/fileops.py:119, src/folio/fileops.py:150, src/folio/fileops.py:179, src/folio/fileops.py:217, src/folio/fileops.py:279 |
| `plan_zip` | `is_link_reparse_stat` | src/folio/fileops.py:647, src/folio/fileops.py:681 |
| `plan_zip` | `probe_dir_access` | src/folio/fileops.py:653, src/folio/fileops.py:693 |
| `plan_zip` | `safe_exists` | src/folio/fileops.py:649 |
| `plan_zip` | `safe_is_dir` | src/folio/fileops.py:651 |
| `plan_zip` | `safe_stat` | src/folio/fileops.py:105, src/folio/fileops.py:119, src/folio/fileops.py:150, src/folio/fileops.py:644, src/folio/fileops.py:674, src/folio/fileops.py:704 |
| `probe_dir_access` | `is_denied_error` | src/folio/fs_safe.py:449 |
| `probe_dir_access` | `strip_local_extended_prefix` | src/folio/fs_safe.py:451 |
| `read_file_preview` | `_read_zip_preview` | src/folio/preview.py:261 |
| `read_file_preview` | `is_denied_error` | src/folio/preview.py:200, src/folio/preview.py:211, src/folio/preview.py:231, src/folio/preview.py:268 |
| `read_file_preview` | `is_link_reparse_stat` | src/folio/preview.py:215 |
| `read_file_preview` | `is_unhydrated_cloud_stat` | src/folio/preview.py:218 |
| `read_file_preview` | `strip_local_extended_prefix` | src/folio/preview.py:202, src/folio/preview.py:233 |
| `safe_exists` | `is_denied_error` | src/folio/fs_safe.py:264 |
| `safe_exists` | `strip_local_extended_prefix` | src/folio/fs_safe.py:266 |
| `safe_is_dir` | `is_denied_error` | src/folio/fs_safe.py:235 |
| `safe_is_dir` | `strip_local_extended_prefix` | src/folio/fs_safe.py:237 |
| `safe_stat` | `is_denied_error` | src/folio/fs_safe.py:319 |
| `safe_stat` | `strip_local_extended_prefix` | src/folio/fs_safe.py:321 |
| `src/folio/compare_folder.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/compare_folder.py:209 |
| `src/folio/fs_watch.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/fs_watch.py:104 |

Top-level sites (no marked node above them):

- `DossierInspector._append_preview_body`: src/folio/widgets.py:2375, src/folio/widgets.py:2483
- `FolioApp._scan_single_dir_metadata`: src/folio/app.py:1945
- `FolioApp.action_plugin_inspect`: src/folio/app.py:810, src/folio/app.py:830
- `FolioApp.load_folder`: src/folio/app.py:1484, src/folio/app.py:2247, src/folio/app.py:2678, src/folio/app.py:2724, src/folio/app.py:3778, src/folio/app.py:4913, src/folio/app.py:6807, src/folio/app.py:6827, src/folio/app.py:6868, src/folio/app.py:7031
- `MetadataScanner._read_directory`: src/folio/scanner.py:262
- `_classify_compare_target`: src/folio/app.py:717, src/folio/app.py:718, src/folio/app.py:728, src/folio/app.py:732
- `_open_regular_file`: src/folio/compare_export.py:417, src/folio/compare_file.py:1242, src/folio/compare_file.py:1243, src/folio/compare_file.py:1372, src/folio/compare_file.py:1373, src/folio/compare_file.py:1585, src/folio/compare_file.py:632, src/folio/compare_file.py:653, src/folio/compare_folder.py:1059, src/folio/compare_folder.py:1061, src/folio/compare_screen.py:582
- `_probe_local_regular_file`: src/folio/app.py:800
- `_validate_root_dir`: src/folio/compare_folder.py:1392, src/folio/compare_folder.py:1409
- `_walk_tree_entries`: src/folio/compare_folder.py:1529, src/folio/compare_folder.py:1543, src/folio/compare_folder.py:1565 (ref), src/folio/compare_folder.py:1573 (ref)
- `execute_extract`: src/folio/op_modals.py:1222
- `plan_extract`: src/folio/op_modals.py:1125
- `plan_transfer`: src/folio/op_modals.py:345
- `plan_zip`: src/folio/op_modals.py:938
- `probe_dir_access`: src/folio/app.py:2220, src/folio/app.py:2323, src/folio/app.py:2704, src/folio/app.py:3393, src/folio/bookmarks.py:618, src/folio/fs_safe.py:542 (ref), src/folio/op_modals.py:1976, src/folio/places.py:1473, src/folio/places.py:346, src/folio/places.py:416, src/folio/places.py:784, src/folio/places.py:839
- `safe_is_dir`: src/folio/app.py:1514, src/folio/app.py:1520, src/folio/app.py:1868, src/folio/app.py:1899, src/folio/app.py:2209, src/folio/app.py:2316, src/folio/app.py:2640, src/folio/app.py:2690, src/folio/app.py:3349, src/folio/app.py:3352, src/folio/app.py:3357, src/folio/app.py:3360, src/folio/app.py:3370, src/folio/app.py:3374, src/folio/app.py:3376, src/folio/app.py:3384, src/folio/app.py:3439, src/folio/app.py:3441, src/folio/app.py:4452, src/folio/app.py:4464, src/folio/app.py:4507, src/folio/app.py:4904, src/folio/app.py:5004, src/folio/app.py:5131, src/folio/app.py:7018, src/folio/app.py:7227, src/folio/app.py:7343, src/folio/app.py:7347, src/folio/app.py:7351, src/folio/app.py:7354, src/folio/app.py:770, src/folio/app.py:8168, src/folio/app.py:8253, src/folio/app.py:8257, src/folio/bash_runner.py:517, src/folio/bash_runner.py:657, src/folio/bookmarks.py:616, src/folio/explorer.py:575, src/folio/fileops.py:471, src/folio/fileops.py:494, src/folio/op_modals.py:1965, src/folio/places.py:1473, src/folio/places.py:1733, src/folio/places.py:1792, src/folio/places.py:346, src/folio/places.py:742, src/folio/places.py:784, src/folio/places.py:839, src/folio/search.py:1938, src/folio/widgets.py:214
- `safe_stat`: src/folio/app.py:7653, src/folio/fileops.py:1170, src/folio/fileops.py:1175, src/folio/fileops.py:1206, src/folio/fileops.py:1233, src/folio/fileops.py:446, src/folio/fileops.py:457, src/folio/fileops.py:478, src/folio/fileops.py:501, src/folio/op_modals.py:1960, src/folio/op_modals.py:2057, src/folio/places.py:398, src/folio/places.py:414, src/folio/places.py:417
- `src/folio/compare_folder.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832
- `src/folio/fs_watch.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832

## Input in graph, not a parameter in code

- `src/folio/compare_folder.py:397` — graph input `raw_root` not a parameter of `_validate_root_dir`
- `src/folio/compare_folder.py:397` — graph input `side_label` not a parameter of `_validate_root_dir`
- `src/folio/fileops.py:155` — graph input `sources` not a parameter of `plan_transfer`
- `src/folio/fileops.py:622` — graph input `sources` not a parameter of `plan_zip`
- `src/folio/fileops.py:1034` — graph input `progress` not a parameter of `execute_extract`
- `src/folio/fileops.py:1034` — graph input `cancel` not a parameter of `execute_extract`
- `src/folio/app.py:7086` — graph input `from_palette` not a parameter of `FolioApp.action_plugin_inspect`
- `src/folio/app.py:5381` — graph input `tall` not a parameter of `FolioApp._preview_for_path`
- `src/folio/app.py:5381` — graph input `hex_w` not a parameter of `FolioApp._preview_for_path`
- `src/folio/app.py:5527` — graph input `width` not a parameter of `FolioApp._spawn_explorer_preview_worker`
- `src/folio/app.py:5527` — graph input `hex_w` not a parameter of `FolioApp._spawn_explorer_preview_worker`

## Parameter in code, not an input in graph

- `src/folio/compare_folder.py:397` — parameter `path: str | Path` not in graph
- `src/folio/compare_folder.py:397` — parameter `is_remote_fn: Callable[[str | Path], bool] | None` not in graph
- `src/folio/fileops.py:155` — parameter `source_paths: Sequence[str]` not in graph
- `src/folio/fileops.py:622` — parameter `source_paths: Sequence[str]` not in graph
- `src/folio/fileops.py:1034` — parameter `cancel_event: threading.Event | None` not in graph
- `src/folio/fileops.py:1034` — parameter `on_progress: Callable[[int, int, str], None] | None` not in graph
- `src/folio/app.py:7086` — parameter `allow_input_focus: bool` not in graph
- `src/folio/app.py:5527` — parameter `gen: int` not in graph
- `src/folio/app.py:5527` — parameter `is_dir: bool` not in graph

## Input type mismatch

- `src/folio/fs_safe.py:406` — `scandir_fn`: graph `Optional[Callable]` vs code `Callable[[str], object] | None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_folder.py:487` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:487` — `on_discover`: graph `Optional[Callable]` vs code `Callable[[int], None] | None`

## Default value mismatch

- `src/folio/fs_safe.py:302` — `follow_symlinks`: graph no default vs code default `False`
- `src/folio/fs_safe.py:406` — `scandir_fn`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `max_entries`: graph no default vs code default `DEFAULT_WATCH_MAX_ENTRIES`
- `src/folio/fs_watch.py:318` — `health_cache`: graph no default vs code default `None`
- `src/folio/fs_watch.py:318` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/compare_folder.py:487` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_folder.py:487` — `on_discover`: graph no default vs code default `None`
- `src/folio/preview.py:104` — `max_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:104` — `max_line_len`: graph no default vs code default `MAX_LINE_LEN`
- `src/folio/preview.py:172` — `is_link`: graph no default vs code default `False`
- `src/folio/preview.py:172` — `max_head_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:172` — `max_tail_lines`: graph no default vs code default `MAX_TAIL_LINES`
- `src/folio/preview.py:172` — `hex_bytes`: graph no default vs code default `HEX_BYTES`
- `src/folio/preview.py:172` — `hex_width`: graph no default vs code default `8`
- `src/folio/preview.py:172` — `max_strings`: graph no default vs code default `6`
- `src/folio/preview.py:172` — `max_zip_lines`: graph no default vs code default `MAX_HEAD_LINES`
- `src/folio/preview.py:172` — `max_line_len`: graph no default vs code default `MAX_LINE_LEN`
- `src/folio/fileops.py:830` — `is_dir`: graph no default vs code default `False`
- `src/folio/fileops.py:155` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/fileops.py:622` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/fileops.py:877` — `policy`: graph no default vs code default `'keep_both'`
- `src/folio/app.py:484` — `is_dir`: graph no default vs code default `False`
- `src/folio/app.py:484` — `is_link`: graph no default vs code default `False`
- `src/folio/app.py:7086` — `plugin_id`: graph no default vs code default `None`
- `src/folio/app.py:5381` — `is_link`: graph no default vs code default `False`

## Output type mismatch

- `src/folio/fs_safe.py:400` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:52` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:63` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:97` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:118` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:129` — graph `None` vs code `str | None`
- `src/folio/fs_safe.py:217` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:246` — graph `None` vs code `bool`
- `src/folio/fs_safe.py:302` — graph `None` vs code `os.stat_result | None`
- `src/folio/fs_safe.py:406` — graph `None` vs code `AccessState`
- `src/folio/scanner.py:133` — graph `None` vs code `tuple[DirectoryMetadata, list[str]]`
- `src/folio/fs_watch.py:102` — graph `None` vs code `bool`
- `src/folio/fs_watch.py:318` — graph `None` vs code `DirectoryWatchSnapshot`
- `src/folio/compare_folder.py:207` — graph `None` vs code `bool`
- `src/folio/compare_folder.py:397` — graph `None` vs code `tuple[str | None, bool, str | None]`
- `src/folio/compare_folder.py:487` — graph `None` vs code `tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]`
- `src/folio/compare_folder.py:818` — graph `None` vs code `tuple[BinaryIO, os.stat_result]`
- `src/folio/preview.py:104` — graph `None` vs code `FilePreview`
- `src/folio/preview.py:172` — graph `None` vs code `FilePreview`
- `src/folio/fileops.py:830` — graph `None` vs code `tuple[bool, Path]`
- `src/folio/fileops.py:155` — graph `None` vs code `OperationPlan`
- `src/folio/fileops.py:622` — graph `None` vs code `ZipPlan`
- `src/folio/fileops.py:877` — graph `None` vs code `ExtractPlan`
- `src/folio/fileops.py:1034` — graph `None` vs code `ExtractOutcome`
- `src/folio/app.py:484` — graph `None` vs code `Literal['ok', 'empty', 'dir', 'link', 'remote', 'nonregular', 'cloud']`
- `src/folio/app.py:686` — graph `None` vs code `str | None`
- `src/folio/app.py:1719` — graph `None` vs code `DirectoryMetadata | None`
- `src/folio/app.py:5381` — graph `None` vs code `FilePreview`
- `src/folio/app.py:441` — graph `None` vs code `bool`
- `src/folio/app.py:2896` — graph `None` vs code `set[str]`

## Return unannotated in code (cannot compare)

- `src/folio/scanner.py:119` — graph `None`, no return annotation
