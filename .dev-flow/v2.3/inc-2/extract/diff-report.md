# Code-Wire extractor report

- Marks found: 9
- Graph nodes parsed: 14
- Real calls between marked nodes: 9
- Findings: 27 (27 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 498
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 5 |
| Input type mismatch | 1 |
| Default value mismatch | 12 |
| Output type mismatch | 9 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `PluginRegistry.match_all_for_path` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:754 |
| `PluginRegistry.match_for_path` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:709 |
| `discover_plugins` | `is_plugins_disabled` | src/folio/plugins.py:775 |
| `discover_plugins` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:788, src/folio/plugins.py:804, src/folio/plugins.py:829, src/folio/plugins.py:926 |
| `discover_plugins` | `validate_plugin_object` | src/folio/plugins.py:914 |
| `safe_open_screen` | `sanitize_plugin_text` | src/folio/plugins.py:1099, src/folio/plugins.py:1140, src/folio/plugins.py:1156, src/folio/plugins.py:198, src/folio/plugins.py:201 |
| `safe_render_dossier` | `sanitize_plugin_text` | src/folio/plugins.py:1003, src/folio/plugins.py:1050, src/folio/plugins.py:198, src/folio/plugins.py:201 |
| `validate_plugin_object` | `normalize_plugin_extensions` | src/folio/plugins.py:647 |
| `validate_plugin_object` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:499, src/folio/plugins.py:514, src/folio/plugins.py:538, src/folio/plugins.py:543, src/folio/plugins.py:571, src/folio/plugins.py:582, src/folio/plugins.py:583, src/folio/plugins.py:610, src/folio/plugins.py:616 |

## Graph node without mark (no code yet)

- `src/folio/plugins.py` — `PluginDiagnostic`
- `src/folio/plugins.py` — `LoadedPlugin`
- `src/folio/plugins.py` — `DossierPluginResult`
- `src/folio/plugins.py` — `ScreenPluginResult`
- `src/folio/plugins.py` — `PluginRegistry`

## Input type mismatch

- `src/folio/plugins.py:766` — `entry_points_fn`: graph `Optional[Callable]` vs code `Callable[..., Iterable[Any]] | None`

## Default value mismatch

- `src/folio/plugins.py:424` — `max_len`: graph no default vs code default `MAX_PLUGIN_DIAG_LEN`
- `src/folio/plugins.py:475` — `env`: graph no default vs code default `None`
- `src/folio/plugins.py:475` — `cli_no_plugins`: graph no default vs code default `False`
- `src/folio/plugins.py:766` — `group`: graph no default vs code default `PLUGIN_ENTRY_POINT_GROUP`
- `src/folio/plugins.py:766` — `env`: graph no default vs code default `None`
- `src/folio/plugins.py:766` — `cli_no_plugins`: graph no default vs code default `False`
- `src/folio/plugins.py:766` — `entry_points_fn`: graph no default vs code default `None`
- `src/folio/plugins.py:676` — `allow_remote`: graph no default vs code default `False`
- `src/folio/plugins.py:720` — `allow_remote`: graph no default vs code default `False`
- `src/folio/plugins.py:946` — `max_lines`: graph no default vs code default `DEFAULT_DOSSIER_MAX_LINES`
- `src/folio/plugins.py:946` — `allow_remote`: graph no default vs code default `False`
- `src/folio/plugins.py:1080` — `allow_remote`: graph no default vs code default `False`

## Output type mismatch

- `src/folio/plugins.py:424` — graph `None` vs code `str`
- `src/folio/plugins.py:438` — graph `None` vs code `tuple[str, ...]`
- `src/folio/plugins.py:475` — graph `None` vs code `bool`
- `src/folio/plugins.py:493` — graph `None` vs code `tuple[LoadedPlugin | None, PluginDiagnostic | None]`
- `src/folio/plugins.py:766` — graph `None` vs code `PluginRegistry`
- `src/folio/plugins.py:676` — graph `None` vs code `tuple[LoadedPlugin | None, tuple[PluginDiagnostic, ...]]`
- `src/folio/plugins.py:720` — graph `None` vs code `tuple[tuple[LoadedPlugin, ...], tuple[PluginDiagnostic, ...]]`
- `src/folio/plugins.py:946` — graph `None` vs code `DossierPluginResult`
- `src/folio/plugins.py:1080` — graph `None` vs code `ScreenPluginResult`
