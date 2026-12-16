# Code-Wire extractor report

- Marks found: 7
- Graph nodes parsed: 11
- Real calls between marked nodes: 9
- Findings: 28 (28 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 429
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 4 |
| Input type mismatch | 7 |
| Default value mismatch | 10 |
| Output type mismatch | 7 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `_compare_file_pair` | `_sanitize_error_text` | src/folio/compare_folder.py:1236, src/folio/compare_folder.py:1250 |
| `_validate_options` | `_sanitize_error_text` | src/folio/compare_folder.py:352, src/folio/compare_folder.py:356, src/folio/compare_folder.py:360, src/folio/compare_folder.py:364, src/folio/compare_folder.py:368, src/folio/compare_folder.py:372, src/folio/compare_folder.py:376, src/folio/compare_folder.py:380 |
| `_validate_root_dir` | `_sanitize_error_text` | src/folio/compare_folder.py:408, src/folio/compare_folder.py:448, src/folio/compare_folder.py:451 |
| `_walk_tree_entries` | `_sanitize_error_text` | src/folio/compare_folder.py:508 |
| `compare_folders` | `_compare_file_pair` | src/folio/compare_folder.py:1844, src/folio/compare_folder.py:1889 (ref) |
| `compare_folders` | `_sanitize_error_text` | src/folio/compare_folder.py:1362, src/folio/compare_folder.py:1379, src/folio/compare_folder.py:1572 |
| `compare_folders` | `_validate_options` | src/folio/compare_folder.py:1331 |
| `compare_folders` | `_validate_root_dir` | src/folio/compare_folder.py:1348, src/folio/compare_folder.py:1365 |
| `compare_folders` | `_walk_tree_entries` | src/folio/compare_folder.py:1485, src/folio/compare_folder.py:1499, src/folio/compare_folder.py:1521 (ref), src/folio/compare_folder.py:1529 (ref) |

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

## Output type mismatch

- `src/folio/compare_folder.py:326` — graph `None` vs code `str`
- `src/folio/compare_folder.py:346` — graph `None` vs code `str | None`
- `src/folio/compare_folder.py:394` — graph `None` vs code `tuple[str | None, bool, str | None]`
- `src/folio/compare_folder.py:474` — graph `None` vs code `tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]`
- `src/folio/compare_folder.py:955` — graph `None` vs code `tuple[FolderCompareRow | None, int, bool]`
- `src/folio/compare_folder.py:1313` — graph `None` vs code `FolderCompareResult`
- `src/folio/compare_folder.py:1977` — graph `None` vs code `tuple[FolderCompareRow, ...]`
