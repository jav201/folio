# Code-Wire extractor report

- Marks found: 36
- Graph nodes parsed: 42
- Real calls between marked nodes: 68
- Findings: 112 (112 drift, 0 info)
- Ambiguous call resolutions (a name matched several defs): 504
- Files that failed to parse: 0

Type normalisation: spaces and quotes dropped; `List/Dict/Tuple/Set` -> builtins; `X | None` and graph `X?` -> `Optional[X]`; graph `(Callable) A->B` -> `Callable[[A], B]`; graph `tuple(A a, B b)` -> `tuple[A, B]`. A bare graph container (`dict`) against a parameterised code type (`dict[str, Any]`) is info (loose match), not drift.

Call resolution is name-based (`f()`, `Class()` -> `__init__`, `self.m()`, `x.m()` -> top-level `m` or a marked method `m`); dynamic calls and callables passed as values are not seen. Tests excluded.

## Counts

| Kind | Count |
|---|---|
| Graph node without mark (no code yet) | 6 |
| Input in graph, not a parameter in code | 20 |
| Parameter in code, not an input in graph | 56 |
| Input type mismatch | 5 |
| Default value mismatch | 12 |
| Output type mismatch | 13 |

## Real calls between marked nodes

| Caller | Callee | Sites |
|---|---|---|
| `DossierInspector._append_plugin_dossier` | `sanitize_plugin_text` | src/folio/widgets.py:2161, src/folio/widgets.py:2162, src/folio/widgets.py:2191, src/folio/widgets.py:2192 |
| `DossierInspector.update_explorer_view` | `DossierInspector._append_plugin_dossier` | src/folio/widgets.py:2372 |
| `DossierInspector.update_view` | `DossierInspector._append_plugin_dossier` | src/folio/widgets.py:2480 |
| `FolioApp.__init__` | `discover_plugins` | src/folio/app.py:1319 |
| `FolioApp._log_plugin_diagnostic` | `sanitize_plugin_text` | src/folio/app.py:2693, src/folio/app.py:2697 |
| `FolioApp._plugin_dossier_for_path` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:2774, src/folio/app.py:2794 |
| `FolioApp._plugin_dossier_for_path` | `PluginRegistry.match_for_path` | src/folio/app.py:2772 |
| `FolioApp._plugin_dossier_for_path` | `_probe_local_regular_file` | src/folio/app.py:2770 |
| `FolioApp._plugin_dossier_for_path` | `safe_render_dossier` | src/folio/app.py:2789 |
| `FolioApp._refresh_explorer_dossier` | `DossierInspector.update_explorer_view` | src/folio/app.py:5440, src/folio/app.py:5470, src/folio/app.py:5492, src/folio/app.py:5511, src/folio/app.py:5551, src/folio/app.py:5575, src/folio/app.py:5598 |
| `FolioApp._refresh_explorer_dossier` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:5534 |
| `FolioApp._refresh_explorer_dossier` | `FolioApp._spawn_explorer_preview_worker` | src/folio/app.py:5524, src/folio/app.py:5612 |
| `FolioApp._refresh_explorer_dossier` | `PluginRegistry.match_for_path` | src/folio/app.py:5532 |
| `FolioApp._refresh_explorer_dossier` | `_probe_local_regular_file` | src/folio/app.py:5531 |
| `FolioApp._refresh_pane_b_dossier` | `DossierInspector.update_explorer_view` | src/folio/app.py:3430, src/folio/app.py:3441, src/folio/app.py:3463, src/folio/app.py:3489, src/folio/app.py:3513 |
| `FolioApp._refresh_pane_b_dossier` | `FolioApp._plugin_dossier_for_path` | src/folio/app.py:3504 |
| `FolioApp._spawn_explorer_preview_worker` | `PluginRegistry.match_for_path` | src/folio/app.py:5353 |
| `FolioApp._spawn_explorer_preview_worker` | `_probe_local_regular_file` | src/folio/app.py:5352 |
| `FolioApp._spawn_explorer_preview_worker` | `safe_render_dossier` | src/folio/app.py:5367 |
| `FolioApp._sync_active_plugin_match` | `FolioApp._active_plugin_target` | src/folio/app.py:2736 |
| `FolioApp._sync_active_plugin_match` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:2746 |
| `FolioApp._sync_active_plugin_match` | `PluginRegistry.match_for_path` | src/folio/app.py:2744 |
| `FolioApp._sync_active_plugin_match` | `_probe_local_regular_file` | src/folio/app.py:2741 |
| `FolioApp.action_cycle_palette` | `FolioApp.refresh_surfaces` | src/folio/app.py:7738 |
| `FolioApp.action_plugin_inspect` | `FolioApp._active_plugin_target` | src/folio/app.py:6884 |
| `FolioApp.action_plugin_inspect` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:6908, src/folio/app.py:6916, src/folio/app.py:6939 |
| `FolioApp.action_plugin_inspect` | `FolioApp.action_rescan` | src/folio/app.py:6931 |
| `FolioApp.action_plugin_inspect` | `PluginRegistry.match_for_path` | src/folio/app.py:6906 |
| `FolioApp.action_plugin_inspect` | `_probe_local_regular_file` | src/folio/app.py:6885 |
| `FolioApp.action_plugin_inspect` | `safe_open_screen` | src/folio/app.py:6914 |
| `FolioApp.action_plugin_inspect` | `sanitize_plugin_text` | src/folio/app.py:6902, src/folio/app.py:6910, src/folio/app.py:6929, src/folio/app.py:6936, src/folio/app.py:6944 |
| `FolioApp.action_rescan` | `FolioApp.refresh_surfaces` | src/folio/app.py:3207, src/folio/app.py:3244, src/folio/app.py:4050, src/folio/app.py:4722, src/folio/app.py:4755, src/folio/app.py:4770, src/folio/app.py:4774, src/folio/app.py:4816, src/folio/app.py:4905, src/folio/app.py:4939, src/folio/app.py:7600, src/folio/app.py:7633, src/folio/app.py:7644, src/folio/app.py:7653, src/folio/app.py:7671 |
| `FolioApp.action_rescan` | `FolioCommands.search` | src/folio/explorer.py:730, src/folio/explorer.py:733, src/folio/search.py:586, src/folio/search.py:749, src/folio/search.py:843 |
| `FolioApp.load_folder` | `FolioApp.refresh_surfaces` | src/folio/app.py:2871, src/folio/app.py:4755 |
| `FolioApp.on_explorer_preview_message` | `DossierInspector.update_explorer_view` | src/folio/app.py:5651 |
| `FolioApp.on_explorer_preview_message` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:5639, src/folio/app.py:5641 |
| `FolioApp.on_mount` | `FolioApp._log_plugin_diagnostic` | src/folio/app.py:1422 |
| `FolioApp.on_mount` | `FolioApp.load_folder` | src/folio/app.py:1437 |
| `FolioApp.on_mount` | `FolioApp.refresh_surfaces` | src/folio/app.py:1432, src/folio/app.py:4050 |
| `FolioApp.on_mount` | `sanitize_plugin_text` | src/folio/app.py:1414 |
| `FolioApp.refresh_key_legend` | `FolioApp._sync_active_plugin_match` | src/folio/app.py:6129 |
| `FolioApp.refresh_surfaces` | `DossierInspector.update_view` | src/folio/app.py:6119 |
| `FolioApp.refresh_surfaces` | `FolioApp._plugin_dossier_for_path` | src/folio/app.py:6110 |
| `FolioApp.refresh_surfaces` | `FolioApp._refresh_explorer_dossier` | src/folio/app.py:6088 |
| `FolioApp.refresh_surfaces` | `FolioApp._refresh_pane_b_dossier` | src/folio/app.py:6086, src/folio/app.py:6102 |
| `FolioApp.refresh_surfaces` | `FolioApp.refresh_key_legend` | src/folio/app.py:6089, src/folio/app.py:6125 |
| `FolioApp.refresh_surfaces` | `FolioCommands.search` | src/folio/search.py:586 |
| `FolioCommands._items` | `FolioApp._active_plugin_target` | src/folio/app.py:749 |
| `FolioCommands._items` | `FolioApp.action_plugin_inspect` | src/folio/app.py:760, src/folio/app.py:780 |
| `FolioCommands._items` | `FolioApp.action_rescan` | src/folio/app.py:841 |
| `FolioCommands._items` | `PluginRegistry.match_all_for_path` | src/folio/app.py:751 |
| `FolioCommands._items` | `_probe_local_regular_file` | src/folio/app.py:750 |
| `FolioCommands._items` | `sanitize_plugin_text` | src/folio/app.py:752, src/folio/app.py:754, src/folio/app.py:755, src/folio/app.py:770 |
| `FolioCommands.discover` | `FolioCommands._items` | src/folio/app.py:854 |
| `FolioCommands.search` | `FolioCommands._items` | src/folio/app.py:867 |
| `PluginRegistry.match_all_for_path` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:754 |
| `PluginRegistry.match_for_path` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:709 |
| `QuickDock.render` | `sanitize_plugin_text` | src/folio/widgets.py:372, src/folio/widgets.py:375 |
| `discover_plugins` | `is_plugins_disabled` | src/folio/plugins.py:775 |
| `discover_plugins` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:788, src/folio/plugins.py:804, src/folio/plugins.py:829, src/folio/plugins.py:926 |
| `discover_plugins` | `validate_plugin_object` | src/folio/plugins.py:914 |
| `main` | `FolioApp.__init__` | src/folio/app.py:8122 |
| `safe_open_screen` | `sanitize_plugin_text` | src/folio/plugins.py:1099, src/folio/plugins.py:1140, src/folio/plugins.py:1156, src/folio/plugins.py:198, src/folio/plugins.py:201 |
| `safe_render_dossier` | `KeyLegendBar.render` | src/folio/plugins.py:342 |
| `safe_render_dossier` | `QuickDock.render` | src/folio/plugins.py:342 |
| `safe_render_dossier` | `sanitize_plugin_text` | src/folio/plugins.py:1003, src/folio/plugins.py:1050, src/folio/plugins.py:198, src/folio/plugins.py:201 |
| `validate_plugin_object` | `normalize_plugin_extensions` | src/folio/plugins.py:647 |
| `validate_plugin_object` | `sanitize_plugin_text` | src/folio/plugins.py:198, src/folio/plugins.py:201, src/folio/plugins.py:499, src/folio/plugins.py:514, src/folio/plugins.py:538, src/folio/plugins.py:543, src/folio/plugins.py:571, src/folio/plugins.py:582, src/folio/plugins.py:583, src/folio/plugins.py:610, src/folio/plugins.py:616 |

Top-level sites (no marked node above them):

- `FolioApp._refresh_explorer_dossier`: src/folio/app.py:4860, src/folio/app.py:4987, src/folio/app.py:6166
- `FolioApp._refresh_pane_b_dossier`: src/folio/app.py:3085
- `FolioApp.action_rescan`: src/folio/app.py:3630, src/folio/app.py:7063, src/folio/app.py:7101, src/folio/app.py:7159, src/folio/app.py:7248, src/folio/app.py:7297, src/folio/app.py:7322, src/folio/app.py:7380, src/folio/app.py:7390, src/folio/app.py:7394, src/folio/app.py:7530, src/folio/app.py:7548, src/folio/app.py:7554, src/folio/app.py:8045, src/folio/widgets.py:697
- `FolioApp.load_folder`: src/folio/app.py:2159, src/folio/app.py:2590, src/folio/app.py:2636, src/folio/app.py:3555, src/folio/app.py:4690, src/folio/app.py:5062, src/folio/app.py:6583, src/folio/app.py:6603, src/folio/app.py:6644, src/folio/app.py:6807
- `FolioApp.on_mount`: .dev-flow-v2.2/inc-3/evidence/capture_live_vte.py:117, .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:156
- `FolioApp.refresh_key_legend`: src/folio/app.py:6172, src/folio/app.py:6175, src/folio/app.py:7804, src/folio/app.py:7826, src/folio/explorer_widgets.py:250, src/folio/explorer_widgets.py:254, src/folio/explorer_widgets.py:698, src/folio/explorer_widgets.py:702, src/folio/explorer_widgets.py:990, src/folio/explorer_widgets.py:994, src/folio/widgets.py:281, src/folio/widgets.py:289
- `FolioApp.refresh_surfaces`: src/folio/app.py:1451, src/folio/app.py:1888, src/folio/app.py:2050, src/folio/app.py:2333, src/folio/app.py:2341, src/folio/app.py:2348, src/folio/app.py:2356, src/folio/app.py:2397, src/folio/app.py:2429, src/folio/app.py:2447, src/folio/app.py:2470, src/folio/app.py:2519, src/folio/app.py:2533, src/folio/app.py:2673, src/folio/app.py:2900, src/folio/app.py:2918, src/folio/app.py:3257, src/folio/app.py:3267, src/folio/app.py:3321, src/folio/app.py:3340, src/folio/app.py:3350, src/folio/app.py:3363, src/folio/app.py:3379, src/folio/app.py:3408, src/folio/app.py:3417, src/folio/app.py:3423, src/folio/app.py:3532, src/folio/app.py:3543, src/folio/app.py:3567, src/folio/app.py:3575, src/folio/app.py:3594, src/folio/app.py:3601, src/folio/app.py:3894, src/folio/app.py:3987, src/folio/app.py:4063, src/folio/app.py:4083, src/folio/app.py:4099, src/folio/app.py:4130, src/folio/app.py:4144, src/folio/app.py:4161, src/folio/app.py:4179, src/folio/app.py:4262, src/folio/app.py:4292, src/folio/app.py:4309, src/folio/app.py:4319, src/folio/app.py:4455, src/folio/app.py:4469, src/folio/app.py:4498, src/folio/app.py:4512, src/folio/app.py:4522, src/folio/app.py:4548, src/folio/app.py:4565, src/folio/app.py:4618, src/folio/app.py:4634, src/folio/app.py:4865, src/folio/app.py:4876, src/folio/app.py:4992, src/folio/app.py:5000, src/folio/app.py:5044, src/folio/app.py:5064, src/folio/app.py:5088, src/folio/app.py:5101, src/folio/app.py:5119, src/folio/app.py:5674, src/folio/app.py:6147, src/folio/app.py:6156, src/folio/app.py:6196, src/folio/app.py:6234, src/folio/app.py:6240, src/folio/app.py:6251, src/folio/app.py:6262, src/folio/app.py:6270, src/folio/app.py:6338, src/folio/app.py:6358, src/folio/app.py:6375, src/folio/app.py:6403, src/folio/app.py:6410, src/folio/app.py:6414, src/folio/app.py:6428, src/folio/app.py:6450, src/folio/app.py:6454, src/folio/app.py:6461, src/folio/app.py:6480, src/folio/app.py:6495, src/folio/app.py:6500, src/folio/app.py:6506, src/folio/app.py:6524, src/folio/app.py:6540, src/folio/app.py:6550, src/folio/app.py:6566, src/folio/app.py:6612, src/folio/app.py:6674, src/folio/app.py:6700, src/folio/app.py:6717, src/folio/app.py:6777, src/folio/app.py:6831, src/folio/app.py:7161, src/folio/app.py:7299, src/folio/app.py:7388, src/folio/app.py:7487, src/folio/app.py:7576, src/folio/app.py:7702, src/folio/app.py:7727, src/folio/app.py:7746, src/folio/app.py:7802, src/folio/app.py:7821, src/folio/app.py:8060, src/folio/app.py:8068, src/folio/app.py:8073, src/folio/op_modals.py:729, src/folio/widgets.py:1310, src/folio/widgets.py:1318, src/folio/widgets.py:1331
- `FolioCommands.search`: src/folio/app.py:6279, src/folio/bash_runner.py:571, src/folio/search.py:695
- `KeyLegendBar.render`: .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:175, .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:200
- `QuickDock.render`: .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:175, .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:200
- `main`: .dev-flow-v2.2/inc-3/evidence/capture_live_vte.py:244, .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:305, prototypes/bigscreen-r4/capture_vte.py:91, prototypes/compare-r7/capture_vte.py:98, prototypes/dualfolder-r5/capture_vte.py:97, prototypes/evolution-r2/capture_vte.py:87, prototypes/explorer-r3/capture_vte.py:86, prototypes/revamp-r6/capture_vte.py:98, prototypes/ui-redesign/capture_vte.py:94
- `validate_plugin_object`: .dev-flow-v2.3/inc-2/evidence/capture_live_vte.py:147

## Graph node without mark (no code yet)

- `src/folio/plugins.py` — `PluginDiagnostic`
- `src/folio/plugins.py` — `LoadedPlugin`
- `src/folio/plugins.py` — `DossierPluginResult`
- `src/folio/plugins.py` — `ScreenPluginResult`
- `src/folio/plugins.py` — `PluginRegistry`
- `src/folio/op_modals.py` — `KEYMAP_SECTIONS`

## Input in graph, not a parameter in code

- `src/folio/app.py:8109` — graph input `argv=None` not a parameter of `main`
- `src/folio/app.py:424` — graph input `is_link=False` not a parameter of `_probe_local_regular_file`
- `src/folio/app.py:1125` — graph input `plugin_registry=None` not a parameter of `FolioApp.__init__`
- `src/folio/app.py:1401` — graph input `unused=None` not a parameter of `FolioApp.on_mount`
- `src/folio/app.py:2686` — graph input `dedupe=False` not a parameter of `FolioApp._log_plugin_diagnostic`
- `src/folio/app.py:2708` — graph input `unused=None` not a parameter of `FolioApp._active_plugin_target`
- `src/folio/app.py:2730` — graph input `unused=None` not a parameter of `FolioApp._sync_active_plugin_match`
- `src/folio/app.py:2759` — graph input `width=40` not a parameter of `FolioApp._plugin_dossier_for_path`
- `src/folio/app.py:5409` — graph input `force=False` not a parameter of `FolioApp._refresh_explorer_dossier`
- `src/folio/app.py:5936` — graph input `unused=None` not a parameter of `FolioApp.refresh_surfaces`
- `src/folio/app.py:6127` — graph input `unused=None` not a parameter of `FolioApp.refresh_key_legend`
- `src/folio/app.py:7730` — graph input `unused=None` not a parameter of `FolioApp.action_cycle_palette`
- `src/folio/app.py:7578` — graph input `force=False` not a parameter of `FolioApp.action_rescan`
- `src/folio/app.py:6862` — graph input `allow_input_focus=False` not a parameter of `FolioApp.action_plugin_inspect`
- `src/folio/app.py:743` — graph input `unused=None` not a parameter of `FolioCommands._items`
- `src/folio/app.py:852` — graph input `unused=None` not a parameter of `FolioCommands.discover`
- `src/folio/widgets.py:2023` — graph input `plugin_match=None` not a parameter of `DossierInspector.update_view`
- `src/folio/widgets.py:2043` — graph input `plugin_match=None` not a parameter of `DossierInspector.update_explorer_view`
- `src/folio/widgets.py:291` — graph input `unused=None` not a parameter of `QuickDock.render`
- `src/folio/widgets.py:706` — graph input `unused=None` not a parameter of `KeyLegendBar.render`

## Parameter in code, not an input in graph

- `src/folio/app.py:8109` — parameter `argv: list[str] | None` not in graph
- `src/folio/app.py:424` — parameter `path: str` not in graph
- `src/folio/app.py:424` — parameter `is_dir: bool` not in graph
- `src/folio/app.py:424` — parameter `is_link: bool` not in graph
- `src/folio/app.py:1125` — parameter `initial_path: str | Path | None` not in graph
- `src/folio/app.py:1125` — parameter `empty: bool` not in graph
- `src/folio/app.py:1125` — parameter `palette_name: str | None` not in graph
- `src/folio/app.py:1125` — parameter `bar_form: str | None` not in graph
- `src/folio/app.py:1125` — parameter `bookmarks_path: str | Path | None` not in graph
- `src/folio/app.py:1125` — parameter `tools_path: str | Path | None` not in graph
- `src/folio/app.py:1125` — parameter `ready_file: str` not in graph
- `src/folio/app.py:1125` — parameter `cd_file: str | Path | None` not in graph
- `src/folio/app.py:1125` — parameter `explore: bool` not in graph
- `src/folio/app.py:1125` — parameter `layout_mode: str | None` not in graph
- `src/folio/app.py:1125` — parameter `fs_watch_enabled: bool` not in graph
- `src/folio/app.py:1125` — parameter `no_plugins: bool` not in graph
- `src/folio/app.py:1125` — parameter `plugin_registry: PluginRegistry | None` not in graph
- `src/folio/app.py:2686` — parameter `diag: PluginDiagnostic` not in graph
- `src/folio/app.py:2686` — parameter `context_key: str` not in graph
- `src/folio/app.py:2686` — parameter `dedupe: bool` not in graph
- `src/folio/app.py:2759` — parameter `path: str` not in graph
- `src/folio/app.py:2759` — parameter `modified: float | None` not in graph
- `src/folio/app.py:2759` — parameter `size: int | None` not in graph
- `src/folio/app.py:2759` — parameter `is_link: bool` not in graph
- `src/folio/app.py:2759` — parameter `width: int` not in graph
- `src/folio/app.py:5409` — parameter `force: bool` not in graph
- `src/folio/app.py:5300` — parameter `gen: int` not in graph
- `src/folio/app.py:5300` — parameter `path: str` not in graph
- `src/folio/app.py:5300` — parameter `is_dir: bool` not in graph
- `src/folio/app.py:5300` — parameter `modified: float | None` not in graph
- `src/folio/app.py:5300` — parameter `size: int | None` not in graph
- `src/folio/app.py:7578` — parameter `force: bool` not in graph
- `src/folio/app.py:6862` — parameter `plugin_id: str | None` not in graph
- `src/folio/app.py:6862` — parameter `allow_input_focus: bool` not in graph
- `src/folio/widgets.py:2023` — parameter `entry: Entry | None` not in graph
- `src/folio/widgets.py:2023` — parameter `preview: FilePreview | None` not in graph
- `src/folio/widgets.py:2023` — parameter `plugin_dossier: DossierPluginResult | None` not in graph
- `src/folio/widgets.py:2023` — parameter `plugin_match: LoadedPlugin | None` not in graph
- `src/folio/widgets.py:2043` — parameter `name: str` not in graph
- `src/folio/widgets.py:2043` — parameter `path: str` not in graph
- `src/folio/widgets.py:2043` — parameter `is_dir: bool` not in graph
- `src/folio/widgets.py:2043` — parameter `size: int | None` not in graph
- `src/folio/widgets.py:2043` — parameter `modified: float | None` not in graph
- `src/folio/widgets.py:2043` — parameter `filetype: str` not in graph
- `src/folio/widgets.py:2043` — parameter `pinned_group: str` not in graph
- `src/folio/widgets.py:2043` — parameter `listing: DirListing | None` not in graph
- `src/folio/widgets.py:2043` — parameter `preview: FilePreview | None` not in graph
- `src/folio/widgets.py:2043` — parameter `pending: bool` not in graph
- `src/folio/widgets.py:2043` — parameter `is_finder: bool` not in graph
- `src/folio/widgets.py:2043` — parameter `pane_badge: str` not in graph
- `src/folio/widgets.py:2043` — parameter `plugin_dossier: DossierPluginResult | None` not in graph
- `src/folio/widgets.py:2043` — parameter `plugin_match: LoadedPlugin | None` not in graph
- `src/folio/widgets.py:2111` — parameter `out: Text` not in graph
- `src/folio/widgets.py:2111` — parameter `plugin_dossier: DossierPluginResult | None` not in graph
- `src/folio/widgets.py:2111` — parameter `plugin_match: LoadedPlugin | None` not in graph
- `src/folio/widgets.py:2111` — parameter `w: int` not in graph

## Input type mismatch

- `src/folio/plugins.py:766` — `entry_points_fn`: graph `Optional[Callable]` vs code `Callable[..., Iterable[Any]] | None`
- `src/folio/app.py:5300` — `is_link`: graph `int gen, str path, bool is_dir, Optional[float] modified, Optional[int] size, bool` vs code `bool`
- `src/folio/app.py:2797` — `path`: graph `str` vs code `str | None`
- `src/folio/widgets.py:2111` — `pal`: graph `Text out, Optional[DossierPluginResult] plugin_dossier, Optional[LoadedPlugin] plugin_match, int w, dict[str,str]` vs code `dict[str, str]`
- `src/folio/widgets.py:2083` — `event`: graph `Click` vs code `events.Click`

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
- `src/folio/app.py:424` — graph `str` vs code `Literal['ok', 'empty', 'dir', 'link', 'remote', 'nonregular']`
- `src/folio/app.py:1125` — constructor node: graph `None` vs class `FolioApp`
- `src/folio/app.py:2708` — graph `tuple[str,bool,bool,Optional[float],Optional[int]]` vs code `tuple[str, bool, bool, float | None, int | None]`
- `src/folio/app.py:2759` — graph `tuple[Optional[DossierPluginResult],Optional[LoadedPlugin]]` vs code `tuple[DossierPluginResult | None, LoadedPlugin | None]`
