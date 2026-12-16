# Code-Wire extractor report

- Marks found: 20
- Graph nodes parsed: 24
- Real calls between marked nodes: 28
- Findings: 59 (59 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 435
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 4 |
| Input type mismatch | 8 |
| Default value mismatch | 40 |
| Output type mismatch | 7 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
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
| `export_compare_report` | `_sanitize_error_text` | src/folio/compare_export.py:1442, src/folio/compare_export.py:1473, src/folio/compare_export.py:1503, src/folio/compare_export.py:1528, src/folio/compare_export.py:1562, src/folio/compare_export.py:1607, src/folio/compare_export.py:1656, src/folio/compare_export.py:227, src/folio/compare_export.py:234, src/folio/compare_export.py:241, src/folio/compare_export.py:253, src/folio/compare_export.py:257, src/folio/compare_export.py:265, src/folio/compare_export.py:272 |
| `export_compare_report` | `render_compare_csv` | src/folio/compare_export.py:1596 |
| `export_compare_report` | `render_compare_html` | src/folio/compare_export.py:1583 |
| `export_compare_report` | `render_compare_markdown` | src/folio/compare_export.py:1589 |
| `export_compare_report` | `render_compare_unified_diff` | src/folio/compare_export.py:1600 |
| `find_next_binary_diff_offset` | `_sanitize_error_text` | src/folio/compare_file.py:223 |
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

## Graph node without mark (no code yet)

- `src/folio/compare_folder.py` — `FolderCompareOptions`
- `src/folio/compare_folder.py` — `FolderCompareRow`
- `src/folio/compare_folder.py` — `FolderCompareProgress`
- `src/folio/compare_folder.py` — `FolderCompareResult`

## Input type mismatch

- `src/folio/compare_folder.py:394` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_folder.py:474` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:474` — `on_discover`: graph `Optional[Callable]` vs code `Callable[[int], None] | None`
- `src/folio/compare_folder.py:955` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:1313` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`
- `src/folio/compare_folder.py:1313` — `on_progress`: graph `Optional[Callable]` vs code `Callable[[FolderCompareProgress], None] | None`
- `src/folio/compare_folder.py:1313` — `is_remote_fn`: graph `Optional[Callable]` vs code `Callable[[str | Path], bool] | None`
- `src/folio/compare_file.py:1345` — `cancel_event`: graph `Optional[Event]` vs code `threading.Event | None`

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
