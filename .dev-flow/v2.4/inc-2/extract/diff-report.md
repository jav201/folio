# Code-Wire extractor report

- Marks found: 18
- Graph nodes parsed: 18
- Real calls between marked nodes: 32
- Findings: 33 (33 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 503
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Input in graph, not a parameter in code | 2 |
| Parameter in code, not an input in graph | 2 |
| Input type mismatch | 4 |
| Default value mismatch | 7 |
| Output type mismatch | 17 |
| Return unannotated in code (cannot compare) | 1 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `MetadataScanner._open_scandir` | `is_denied_error` | src/folio/scanner.py:126 |
| `MetadataScanner._open_scandir` | `strip_local_extended_prefix` | src/folio/scanner.py:128 |
| `MetadataScanner._read_directory` | `MetadataScanner._open_scandir` | src/folio/scanner.py:149 |
| `MetadataScanner._read_directory` | `is_denied_error` | src/folio/scanner.py:166, src/folio/scanner.py:176, src/folio/scanner.py:228 |
| `MetadataScanner._read_directory` | `is_link_reparse_stat` | src/folio/scanner.py:186 |
| `MetadataScanner._read_directory` | `is_safe_traversable_dir_stat` | src/folio/scanner.py:190 |
| `MetadataScanner._read_directory` | `safe_stat` | src/folio/scanner.py:180 |
| `_open_regular_file` | `is_denied_error` | src/folio/compare_folder.py:835, src/folio/compare_folder.py:855 |
| `_open_regular_file` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:842 |
| `_open_regular_file` | `strip_local_extended_prefix` | src/folio/compare_folder.py:837, src/folio/compare_folder.py:859 |
| `_validate_root_dir` | `is_denied_error` | src/folio/compare_folder.py:453 |
| `_validate_root_dir` | `strip_local_extended_prefix` | src/folio/compare_folder.py:455 |
| `_walk_tree_entries` | `is_denied_error` | src/folio/compare_folder.py:595 |
| `_walk_tree_entries` | `src/folio/compare_folder.py:_is_reparse_point` | src/folio/compare_folder.py:667 |
| `_walk_tree_entries` | `strip_local_extended_prefix` | src/folio/compare_folder.py:597 |
| `capture_dir_snapshot` | `is_denied_error` | src/folio/fs_watch.py:366 |
| `capture_dir_snapshot` | `safe_stat` | src/folio/fs_watch.py:343 |
| `capture_dir_snapshot` | `src/folio/fs_watch.py:_is_reparse_point` | src/folio/fs_watch.py:308, src/folio/fs_watch.py:348 |
| `capture_dir_snapshot` | `strip_local_extended_prefix` | src/folio/fs_watch.py:368 |
| `is_link_reparse_stat` | `is_cloud_reparse_tag` | src/folio/fs_safe.py:93 |
| `is_safe_traversable_dir_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:126 |
| `is_unhydrated_cloud_stat` | `is_link_reparse_stat` | src/folio/fs_safe.py:100 |
| `probe_dir_access` | `is_denied_error` | src/folio/fs_safe.py:449 |
| `probe_dir_access` | `strip_local_extended_prefix` | src/folio/fs_safe.py:451 |
| `safe_exists` | `is_denied_error` | src/folio/fs_safe.py:264 |
| `safe_exists` | `strip_local_extended_prefix` | src/folio/fs_safe.py:266 |
| `safe_is_dir` | `is_denied_error` | src/folio/fs_safe.py:235 |
| `safe_is_dir` | `strip_local_extended_prefix` | src/folio/fs_safe.py:237 |
| `safe_stat` | `is_denied_error` | src/folio/fs_safe.py:319 |
| `safe_stat` | `strip_local_extended_prefix` | src/folio/fs_safe.py:321 |
| `src/folio/compare_folder.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/compare_folder.py:209 |
| `src/folio/fs_watch.py:_is_reparse_point` | `is_link_reparse_stat` | src/folio/fs_watch.py:104 |

Top-level sites (no marked node above them):

- `MetadataScanner._read_directory`: src/folio/scanner.py:262
- `_open_regular_file`: src/folio/compare_export.py:417, src/folio/compare_file.py:1242, src/folio/compare_file.py:1243, src/folio/compare_file.py:1372, src/folio/compare_file.py:1373, src/folio/compare_file.py:1585, src/folio/compare_file.py:632, src/folio/compare_file.py:653, src/folio/compare_folder.py:1059, src/folio/compare_folder.py:1061, src/folio/compare_screen.py:582
- `_validate_root_dir`: src/folio/compare_folder.py:1392, src/folio/compare_folder.py:1409
- `_walk_tree_entries`: src/folio/compare_folder.py:1529, src/folio/compare_folder.py:1543, src/folio/compare_folder.py:1565 (ref), src/folio/compare_folder.py:1573 (ref)
- `capture_dir_snapshot`: src/folio/fs_watch.py:436
- `probe_dir_access`: src/folio/app.py:2126, src/folio/app.py:2229, src/folio/app.py:2610, src/folio/app.py:3158, src/folio/bookmarks.py:618, src/folio/explorer.py:392, src/folio/explorer.py:465, src/folio/fileops.py:184, src/folio/fileops.py:231, src/folio/fileops.py:630, src/folio/fileops.py:664, src/folio/fileops.py:892, src/folio/fileops.py:903, src/folio/fs_safe.py:542 (ref), src/folio/op_modals.py:1976, src/folio/places.py:1473, src/folio/places.py:1686, src/folio/places.py:1692, src/folio/places.py:346, src/folio/places.py:416, src/folio/places.py:784, src/folio/places.py:839
- `safe_exists`: src/folio/fileops.py:180, src/folio/fileops.py:626, src/folio/fileops.py:854, src/folio/fileops.py:888, src/folio/fileops.py:901
- `safe_is_dir`: src/folio/app.py:1461, src/folio/app.py:1467, src/folio/app.py:1774, src/folio/app.py:1805, src/folio/app.py:2115, src/folio/app.py:2222, src/folio/app.py:2546, src/folio/app.py:2596, src/folio/app.py:2790, src/folio/app.py:3114, src/folio/app.py:3117, src/folio/app.py:3122, src/folio/app.py:3125, src/folio/app.py:3135, src/folio/app.py:3139, src/folio/app.py:3141, src/folio/app.py:3149, src/folio/app.py:3204, src/folio/app.py:3206, src/folio/app.py:3734, src/folio/app.py:3737, src/folio/app.py:3740, src/folio/app.py:3991, src/folio/app.py:4217, src/folio/app.py:4229, src/folio/app.py:4272, src/folio/app.py:4669, src/folio/app.py:4769, src/folio/app.py:4896, src/folio/app.py:5049, src/folio/app.py:6777, src/folio/app.py:6976, src/folio/app.py:7092, src/folio/app.py:7096, src/folio/app.py:7100, src/folio/app.py:7103, src/folio/app.py:718, src/folio/app.py:7917, src/folio/app.py:8002, src/folio/app.py:8006, src/folio/bash_runner.py:517, src/folio/bash_runner.py:657, src/folio/bookmarks.py:616, src/folio/explorer.py:575, src/folio/fileops.py:182, src/folio/fileops.py:449, src/folio/fileops.py:472, src/folio/fileops.py:628, src/folio/fileops.py:890, src/folio/fileops.py:901, src/folio/op_modals.py:1965, src/folio/places.py:1473, src/folio/places.py:1733, src/folio/places.py:1792, src/folio/places.py:346, src/folio/places.py:742, src/folio/places.py:784, src/folio/places.py:839, src/folio/search.py:1938, src/folio/widgets.py:214
- `safe_stat`: src/folio/app.py:1670, src/folio/app.py:2813, src/folio/app.py:634, src/folio/app.py:7402, src/folio/fileops.py:102, src/folio/fileops.py:1093, src/folio/fileops.py:1098, src/folio/fileops.py:1129, src/folio/fileops.py:1156, src/folio/fileops.py:116, src/folio/fileops.py:147, src/folio/fileops.py:175, src/folio/fileops.py:213, src/folio/fileops.py:257, src/folio/fileops.py:424, src/folio/fileops.py:435, src/folio/fileops.py:456, src/folio/fileops.py:479, src/folio/fileops.py:621, src/folio/fileops.py:651, src/folio/fileops.py:675, src/folio/fileops.py:818, src/folio/fileops.py:856, src/folio/op_modals.py:1960, src/folio/op_modals.py:2057, src/folio/places.py:1678, src/folio/places.py:398, src/folio/places.py:414, src/folio/places.py:417
- `src/folio/compare_folder.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832
- `src/folio/fs_watch.py:_is_reparse_point`: src/folio/compare_export.py:1438, src/folio/compare_file.py:1772, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:223, src/folio/compare_screen.py:379, src/folio/compare_screen.py:394, src/folio/compare_screen.py:412, src/folio/compare_screen.py:439, src/folio/compare_screen.py:479, src/folio/compare_screen.py:508, src/folio/compare_screen.py:517, src/folio/compare_screen.py:534, src/folio/compare_screen.py:557, src/folio/compare_screen.py:625, src/folio/compare_screen.py:678, src/folio/compare_screen.py:696, src/folio/compare_screen.py:717, src/folio/compare_screen.py:731, src/folio/compare_screen.py:804, src/folio/compare_screen.py:832

## Input in graph, not a parameter in code

- `src/folio/compare_folder.py:397` — graph input `raw_root` not a parameter of `_validate_root_dir`
- `src/folio/compare_folder.py:397` — graph input `side_label` not a parameter of `_validate_root_dir`

## Parameter in code, not an input in graph

- `src/folio/compare_folder.py:397` — parameter `path: str | Path` not in graph
- `src/folio/compare_folder.py:397` — parameter `is_remote_fn: Callable[[str | Path], bool] | None` not in graph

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

## Return unannotated in code (cannot compare)

- `src/folio/scanner.py:119` — graph `None`, no return annotation
