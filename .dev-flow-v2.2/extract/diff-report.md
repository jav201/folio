# Code-Wire extractor report

- Marks found: 39
- Graph nodes parsed: 43
- Real calls between marked nodes: 57
- Findings: 112 (112 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 496
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 4 |
| Input in graph, not a parameter in code | 14 |
| Parameter in code, not an input in graph | 34 |
| Input type mismatch | 11 |
| Default value mismatch | 40 |
| Output type mismatch | 9 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `CompareExportModal.start_export` | `_sanitize_error_text` | src/folio/compare_screen.py:1254, src/folio/compare_screen.py:1264 |
| `CompareExportModal.start_export` | `export_compare_report` | src/folio/compare_screen.py:1244 |
| `CompareFileDiffView.render` | `compute_intraline_spans` | src/folio/compare_widgets.py:1652 |
| `CompareFolderTable.render` | `compute_folder_columns` | src/folio/compare_widgets.py:1011 |
| `CompareScreen.action_copy_side` | `CompareHeaderBar.update_folder_header` | src/folio/compare_screen.py:1793 |
| `CompareScreen.action_copy_side` | `_sanitize_error_text` | src/folio/compare_screen.py:1760, src/folio/compare_screen.py:2683 |
| `CompareScreen.action_copy_side` | `apply_hunk_copy` | src/folio/compare_screen.py:2652 |
| `CompareScreen.action_copy_side` | `plan_compare_row_copy` | src/folio/compare_screen.py:2676 |
| `CompareScreen.action_open_export` | `CompareHeaderBar.update_folder_header` | src/folio/compare_screen.py:1793 |
| `CompareScreen.action_open_export` | `_sanitize_error_text` | src/folio/compare_screen.py:125, src/folio/compare_screen.py:1760, src/folio/compare_screen.py:2741, src/folio/compare_screen.py:2769 |
| `CompareScreen.action_open_export` | `suggest_export_filename` | src/folio/compare_screen.py:1074 |
| `CompareScreen.action_step_diff` | `CompareFileDiffView.jump_to_row` | src/folio/compare_screen.py:2498 |
| `CompareScreen.action_step_diff` | `CompareHeaderBar.update_folder_header` | src/folio/compare_screen.py:1793 |
| `CompareScreen.action_step_diff` | `_sanitize_error_text` | src/folio/compare_screen.py:1760 |
| `CompareScreen.action_step_diff` | `compare_binary_window` | src/folio/compare_screen.py:2570 |
| `CompareScreen.action_step_diff` | `find_next_binary_diff_offset` | src/folio/compare_screen.py:2542 |
| `CompareScreen.open_selected_file_diff` | `CompareHeaderBar.update_folder_header` | src/folio/compare_screen.py:1793 |
| `CompareScreen.open_selected_file_diff` | `_sanitize_error_text` | src/folio/compare_screen.py:1760, src/folio/compare_screen.py:2255 |
| `CompareScreen.open_selected_file_diff` | `compare_binary_window` | src/folio/compare_screen.py:2146 |
| `CompareScreen.open_selected_file_diff` | `compare_text_files` | src/folio/compare_screen.py:2141 |
| `CompareScreen.start_folder_compare` | `CompareHeaderBar.update_folder_header` | src/folio/compare_screen.py:1793 |
| `CompareScreen.start_folder_compare` | `compare_folders` | src/folio/compare_screen.py:2009 |
| `FolioApp.action_compare` | `_sanitize_error_text` | src/folio/compare_screen.py:917 |
| `FolioApp.action_compare` | `resolve_compare_targets` | src/folio/app.py:3328 |
| `_compare_file_pair` | `_sanitize_error_text` | src/folio/compare_folder.py:1236, src/folio/compare_folder.py:1250 |
| `_validate_options` | `_sanitize_error_text` | src/folio/compare_folder.py:352, src/folio/compare_folder.py:356, src/folio/compare_folder.py:360, src/folio/compare_folder.py:364, src/folio/compare_folder.py:368, src/folio/compare_folder.py:372, src/folio/compare_folder.py:376, src/folio/compare_folder.py:380 |
| `_validate_root_dir` | `_sanitize_error_text` | src/folio/compare_folder.py:408, src/folio/compare_folder.py:448, src/folio/compare_folder.py:451 |
| `_walk_tree_entries` | `_sanitize_error_text` | src/folio/compare_folder.py:508 |
| `apply_hunk_copy` | `_sanitize_error_text` | src/folio/compare_file.py:1512, src/folio/compare_file.py:1529, src/folio/compare_file.py:1542, src/folio/compare_file.py:1609, src/folio/compare_file.py:1746, src/folio/compare_file.py:1790, src/folio/compare_file.py:223 |
| `compare_binary_window` | `_sanitize_error_text` | src/folio/compare_file.py:1174, src/folio/compare_file.py:1191, src/folio/compare_file.py:1289, src/folio/compare_file.py:223 |
| `compare_folders` | `_compare_file_pair` | src/folio/compare_folder.py:1844, src/folio/compare_folder.py:1889 (ref) |
| `compare_folders` | `_sanitize_error_text` | src/folio/compare_folder.py:1362, src/folio/compare_folder.py:1379, src/folio/compare_folder.py:1572 |
| `compare_folders` | `_validate_options` | src/folio/compare_folder.py:1331 |
| `compare_folders` | `_validate_root_dir` | src/folio/compare_folder.py:1348, src/folio/compare_folder.py:1365 |
| `compare_folders` | `_walk_tree_entries` | src/folio/compare_folder.py:1485, src/folio/compare_folder.py:1499, src/folio/compare_folder.py:1521 (ref), src/folio/compare_folder.py:1529 (ref) |
| `compare_text_files` | `_sanitize_error_text` | src/folio/compare_file.py:223, src/folio/compare_file.py:244, src/folio/compare_file.py:251, src/folio/compare_file.py:258, src/folio/compare_file.py:650, src/folio/compare_file.py:673, src/folio/compare_file.py:749 |
| `execute_compare_row_copy` | `_sanitize_error_text` | src/folio/compare_screen.py:470, src/folio/compare_screen.py:481, src/folio/compare_screen.py:490, src/folio/compare_screen.py:510, src/folio/compare_screen.py:514, src/folio/compare_screen.py:516, src/folio/compare_screen.py:518, src/folio/compare_screen.py:523, src/folio/compare_screen.py:536, src/folio/compare_screen.py:545, src/folio/compare_screen.py:557, src/folio/compare_screen.py:559, src/folio/compare_screen.py:563, src/folio/compare_screen.py:639, src/folio/compare_screen.py:643, src/folio/compare_screen.py:645, src/folio/compare_screen.py:674, src/folio/compare_screen.py:680, src/folio/compare_screen.py:695, src/folio/compare_screen.py:697, src/folio/compare_screen.py:711, src/folio/compare_screen.py:719, src/folio/compare_screen.py:730, src/folio/compare_screen.py:732, src/folio/compare_screen.py:770 |
| `export_compare_report` | `_sanitize_error_text` | src/folio/compare_export.py:1442, src/folio/compare_export.py:1473, src/folio/compare_export.py:1503, src/folio/compare_export.py:1528, src/folio/compare_export.py:1562, src/folio/compare_export.py:1607, src/folio/compare_export.py:1656, src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272 |
| `export_compare_report` | `render_compare_csv` | src/folio/compare_export.py:1596 |
| `export_compare_report` | `render_compare_html` | src/folio/compare_export.py:1583 |
| `export_compare_report` | `render_compare_markdown` | src/folio/compare_export.py:1589 |
| `export_compare_report` | `render_compare_unified_diff` | src/folio/compare_export.py:1600 |
| `filter_folder_rows_ui` | `filter_compare_rows` | src/folio/compare_widgets.py:370 |
| `find_next_binary_diff_offset` | `_sanitize_error_text` | src/folio/compare_file.py:223 |
| `plan_compare_row_copy` | `_sanitize_error_text` | src/folio/compare_screen.py:333, src/folio/compare_screen.py:366, src/folio/compare_screen.py:380, src/folio/compare_screen.py:395, src/folio/compare_screen.py:413, src/folio/compare_screen.py:422, src/folio/compare_screen.py:440 |
| `render_compare_csv` | `_sanitize_error_text` | src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272 |
| `render_compare_html` | `_sanitize_error_text` | src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272 |
| `render_compare_html` | `compare_text_files` | src/folio/compare_export.py:753 |
| `render_compare_html` | `compute_intraline_spans` | src/folio/compare_export.py:484 |
| `render_compare_markdown` | `_sanitize_error_text` | src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272 |
| `render_compare_markdown` | `compare_text_files` | src/folio/compare_export.py:1013 |
| `render_compare_markdown` | `format_unified_diff` | src/folio/compare_export.py:1025, src/folio/compare_export.py:1078 |
| `render_compare_unified_diff` | `_sanitize_error_text` | src/folio/compare_export.py:1155, src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272, src/folio/compare_export.py:432 |
| `render_compare_unified_diff` | `compare_text_files` | src/folio/compare_export.py:1307 |
| `render_compare_unified_diff` | `format_unified_diff` | src/folio/compare_export.py:1323, src/folio/compare_export.py:1421 |
| `update_export_path_extension` | `suggest_export_filename` | src/folio/compare_screen.py:271, src/folio/compare_screen.py:284 |
| `validate_compare_pair` | `_sanitize_error_text` | src/folio/compare_screen.py:203, src/folio/compare_screen.py:211, src/folio/compare_screen.py:220, src/folio/compare_screen.py:222 |

Top-level sites (no marked node above them):

- `CompareExportModal.start_export`: src/folio/compare_screen.py:1185, src/folio/compare_screen.py:1190, src/folio/compare_screen.py:1275, src/folio/compare_screen.py:1280, src/folio/compare_screen.py:1282
- `CompareFileDiffView.jump_to_row`: src/folio/compare_screen.py:2398, src/folio/compare_screen.py:2422, src/folio/compare_screen.py:2471, src/folio/compare_screen.py:2474, src/folio/compare_widgets.py:1451, src/folio/compare_widgets.py:1461, src/folio/compare_widgets.py:1527, src/folio/compare_widgets.py:1532, src/folio/compare_widgets.py:1603, src/folio/compare_widgets.py:1607
- `CompareScreen.action_open_export`: .dev-flow-v2.2/inc-3/evidence/capture_live_vte.py:147, src/folio/compare_screen.py:2284
- `CompareScreen.open_selected_file_diff`: src/folio/compare_screen.py:2278
- `CompareScreen.start_folder_compare`: src/folio/compare_screen.py:1738, src/folio/compare_screen.py:2056, src/folio/compare_screen.py:2325, src/folio/compare_screen.py:2331, src/folio/compare_screen.py:2606, src/folio/compare_screen.py:2630
- `_sanitize_error_text`: src/folio/compare_screen.py:1207, src/folio/compare_screen.py:1384, src/folio/compare_screen.py:1392, src/folio/compare_screen.py:1407, src/folio/compare_screen.py:1451, src/folio/compare_screen.py:1955, src/folio/compare_screen.py:2095, src/folio/compare_screen.py:2190, src/folio/compare_screen.py:2194, src/folio/compare_screen.py:2604, src/folio/compare_screen.py:2610, src/folio/compare_screen.py:2617, src/folio/compare_screen.py:975
- `compare_binary_window`: src/folio/compare_screen.py:2222
- `execute_compare_row_copy`: src/folio/compare_screen.py:1492
- `filter_folder_rows_ui`: src/folio/compare_screen.py:1910
- `format_unified_diff`: src/folio/compare_widgets.py:1206
- `plan_compare_row_copy`: src/folio/compare_screen.py:1356
- `step_hunk_index`: src/folio/compare_widgets.py:1530
- `update_export_path_extension`: src/folio/compare_screen.py:1159
- `validate_compare_pair`: src/folio/compare_screen.py:972

## Graph node without mark (no code yet)

- `src/folio/compare_folder.py` — `FolderCompareOptions`
- `src/folio/compare_folder.py` — `FolderCompareRow`
- `src/folio/compare_folder.py` — `FolderCompareProgress`
- `src/folio/compare_folder.py` — `FolderCompareResult`

## Input in graph, not a parameter in code

- `src/folio/compare_widgets.py:352` — graph input `query=""` not a parameter of `filter_folder_rows_ui`
- `src/folio/compare_widgets.py:421` — graph input `busy=False` not a parameter of `CompareHeaderBar.update_folder_header`
- `src/folio/compare_widgets.py:1005` — graph input `unused=None` not a parameter of `CompareFolderTable.render`
- `src/folio/compare_widgets.py:1657` — graph input `unused=None` not a parameter of `CompareFileDiffView.render`
- `src/folio/compare_screen.py:250` — graph input `default_dir=""` not a parameter of `update_export_path_extension`
- `src/folio/compare_screen.py:748` — graph input `needs_mkdir=False` not a parameter of `execute_compare_row_copy`
- `src/folio/compare_screen.py:1965` — graph input `reset_cursor=False` not a parameter of `CompareScreen.start_folder_compare`
- `src/folio/compare_screen.py:2238` — graph input `unused=None` not a parameter of `CompareScreen.open_selected_file_diff`
- `src/folio/compare_screen.py:2477` — graph input `direction="next"` not a parameter of `CompareScreen.action_step_diff`
- `src/folio/compare_screen.py:2660` — graph input `direction="left_to_right"` not a parameter of `CompareScreen.action_copy_side`
- `src/folio/compare_screen.py:2748` — graph input `unused=None` not a parameter of `CompareScreen.action_open_export`
- `src/folio/compare_screen.py:1220` — graph input `copy_path=False` not a parameter of `CompareExportModal.start_export`
- `src/folio/app.py:3314` — graph input `unused=None` not a parameter of `FolioApp.action_compare`
- `src/folio/widgets.py:635` — graph input `unused=None` not a parameter of `KeyLegendBar.render`

## Parameter in code, not an input in graph

- `src/folio/compare_widgets.py:352` — parameter `rows: Sequence[FolderCompareRow]` not in graph
- `src/folio/compare_widgets.py:352` — parameter `kind: str` not in graph
- `src/folio/compare_widgets.py:352` — parameter `query: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `left_root: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `right_root: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `mode: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `active_filter: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `counts: dict[str, int]` not in graph
- `src/folio/compare_widgets.py:421` — parameter `subtitle: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `filter_query: str` not in graph
- `src/folio/compare_widgets.py:421` — parameter `busy: bool` not in graph
- `src/folio/compare_screen.py:170` — parameter `left_raw: str` not in graph
- `src/folio/compare_screen.py:250` — parameter `current_path: str` not in graph
- `src/folio/compare_screen.py:250` — parameter `new_fmt: str` not in graph
- `src/folio/compare_screen.py:250` — parameter `left_root: str` not in graph
- `src/folio/compare_screen.py:250` — parameter `right_root: str` not in graph
- `src/folio/compare_screen.py:250` — parameter `default_dir: str` not in graph
- `src/folio/compare_screen.py:318` — parameter `row: FolderCompareRow` not in graph
- `src/folio/compare_screen.py:318` — parameter `direction: str` not in graph
- `src/folio/compare_screen.py:318` — parameter `left_root: str` not in graph
- `src/folio/compare_screen.py:748` — parameter `src_path: str` not in graph
- `src/folio/compare_screen.py:748` — parameter `dest_parent: str` not in graph
- `src/folio/compare_screen.py:748` — parameter `dest_root: str` not in graph
- `src/folio/compare_screen.py:748` — parameter `policy: str` not in graph
- `src/folio/compare_screen.py:748` — parameter `needs_mkdir: bool` not in graph
- `src/folio/compare_screen.py:1965` — parameter `reset_cursor: bool` not in graph
- `src/folio/compare_screen.py:2238` — parameter `row: FolderCompareRow | None` not in graph
- `src/folio/compare_screen.py:2477` — parameter `direction: str` not in graph
- `src/folio/compare_screen.py:2660` — parameter `direction: str` not in graph
- `src/folio/compare_screen.py:1220` — parameter `copy_path: bool` not in graph
- `src/folio/app.py:596` — parameter `marked_paths: Sequence[str]` not in graph
- `src/folio/app.py:596` — parameter `dual_open: bool` not in graph
- `src/folio/app.py:596` — parameter `pane_a_dir: str | None` not in graph
- `src/folio/app.py:596` — parameter `pane_b_dir: str | None` not in graph

## Input type mismatch

- `src/folio/compare_folder.py:394` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_folder.py:474` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:474` — `on_discover`: graph `Optional[Callable]` vs code `Callable[[int], None] | None`
- `src/folio/compare_folder.py:955` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:1313` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:1313` — `on_progress`: graph `Optional[Callable]` vs code `Callable[[FolderCompareProgress], None] | None`
- `src/folio/compare_folder.py:1313` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_file.py:1345` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_screen.py:170` — `right_raw`: graph `str left_raw, str` vs code `str`
- `src/folio/compare_screen.py:318` — `right_root`: graph `FolderCompareRow row, str direction, str left_root, str` vs code `str`
- `src/folio/app.py:596` — `active_dir`: graph `Sequence[str] marked_paths, bool dual_open, Optional[str] pane_a_dir, Optional[str] pane_b_dir, Optional[str]` vs code `str | None`

## Default value mismatch

- `src/folio/compare_folder.py:394` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/compare_folder.py:474` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_folder.py:474` — `on_discover`: graph no default vs code default `None`
- `src/folio/compare_folder.py:955` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_folder.py:1313` — `options`: graph no default vs code default `None`
- `src/folio/compare_folder.py:1313` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_folder.py:1313` — `on_progress`: graph no default vs code default `None`
- `src/folio/compare_folder.py:1313` — `is_remote_fn`: graph no default vs code default `None`
- `src/folio/compare_folder.py:1977` — `kind`: graph no default vs code default `'all'`
- `src/folio/compare_folder.py:1977` — `query`: graph no default vs code default `''`
- `src/folio/compare_file.py:582` — `options`: graph no default vs code default `None`
- `src/folio/compare_file.py:892` — `max_chars`: graph no default vs code default `DEFAULT_MAX_INTRALINE_CHARS`
- `src/folio/compare_file.py:996` — `context_lines`: graph no default vs code default `None`
- `src/folio/compare_file.py:996` — `left_label`: graph no default vs code default `None`
- `src/folio/compare_file.py:996` — `right_label`: graph no default vs code default `None`
- `src/folio/compare_file.py:1120` — `direction`: graph no default vs code default `'next'`
- `src/folio/compare_file.py:1120` — `wrap`: graph no default vs code default `True`
- `src/folio/compare_file.py:1149` — `offset`: graph no default vs code default `0`
- `src/folio/compare_file.py:1149` — `window_bytes`: graph no default vs code default `DEFAULT_HEX_WINDOW_BYTES`
- `src/folio/compare_file.py:1149` — `follow_symlinks`: graph no default vs code default `False`
- `src/folio/compare_file.py:1345` — `start_offset`: graph no default vs code default `0`
- `src/folio/compare_file.py:1345` — `direction`: graph no default vs code default `'next'`
- `src/folio/compare_file.py:1345` — `chunk_bytes`: graph no default vs code default `DEFAULT_BINARY_SCAN_CHUNK`
- `src/folio/compare_file.py:1345` — `follow_symlinks`: graph no default vs code default `False`
- `src/folio/compare_file.py:1345` — `cancel_event`: graph no default vs code default `None`
- `src/folio/compare_export.py:196` — `fmt`: graph no default vs code default `'html'`
- `src/folio/compare_export.py:196` — `timestamp`: graph no default vs code default `None`
- `src/folio/compare_export.py:614` — `folder_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:614` — `file_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:614` — `options`: graph no default vs code default `None`
- `src/folio/compare_export.py:891` — `folder_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:891` — `file_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:891` — `options`: graph no default vs code default `None`
- `src/folio/compare_export.py:1115` — `options`: graph no default vs code default `None`
- `src/folio/compare_export.py:1210` — `folder_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:1210` — `file_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:1210` — `options`: graph no default vs code default `None`
- `src/folio/compare_export.py:1536` — `folder_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:1536` — `file_result`: graph no default vs code default `None`
- `src/folio/compare_export.py:1536` — `options`: graph no default vs code default `None`

## Output type mismatch

- `src/folio/compare_folder.py:326` — graph `None` vs code `str`
- `src/folio/compare_folder.py:346` — graph `None` vs code `str | None`
- `src/folio/compare_folder.py:394` — graph `None` vs code `tuple[str | None, bool, str | None]`
- `src/folio/compare_folder.py:474` — graph `None` vs code `tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]`
- `src/folio/compare_folder.py:955` — graph `None` vs code `tuple[FolderCompareRow | None, int, bool]`
- `src/folio/compare_folder.py:1313` — graph `None` vs code `FolderCompareResult`
- `src/folio/compare_folder.py:1977` — graph `None` vs code `tuple[FolderCompareRow, ...]`
- `src/folio/compare_screen.py:170` — graph `tuple[Optional[str],Optional[str],Optional[str],Optional[str]]` vs code `tuple[str | None, str | None, str | None, str | None]`
- `src/folio/compare_screen.py:318` — graph `tuple[Optional[str],Optional[str],bool,Optional[str]]` vs code `tuple[str | None, str | None, bool, str | None]`
