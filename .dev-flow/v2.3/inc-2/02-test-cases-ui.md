# Test Cases — Plugin UI Integration

| Case | Example | Test | Full or partial |
| --- | --- | --- | --- |
| R-PLGU-001/1 | T-703 zero plugins enabled and zero diagnostics produce quiet startup with 0 plugin event log entries | test_r_plgu_001_zero_plugin_quiet_startup | full |
| R-PLGU-001/2 | T-703 loaded plugin startup logs sanitized information summary listing loaded plugin label | test_r_plgu_001_loaded_plugin_summary_log | full |
| R-PLGU-001/3 | T-703, T-704 startup warning and error diagnostics emit sanitized event log rows with matching severity | test_r_plgu_001_startup_warning_and_error_diagnostic_logging | full |
| R-PLGU-001/4 | T-702 test-injected `plugin_registry` passes through verbatim with zero `entry_points` calls | test_r_plgu_001_injected_plugin_registry_passthrough | full |
| R-PLGU-002/1 | T-701 `main(["--no-plugins", "--empty"])` propagates `no_plugins=True` and keeps registry disabled | test_r_plgu_002_cli_no_plugins_flag_parsing | full |
| R-PLGU-002/2 | T-702, T-703 `FolioApp(no_plugins=True)` keeps registry disabled and logs warning disabled notice | test_r_plgu_002_app_constructor_no_plugins_propagation | full |
| R-PLGU-002/3 | T-702, T-703 `FOLIO_NO_PLUGINS=1` disables discovery and logs warning disabled notice | test_r_plgu_002_env_disable_propagation | full |
| R-PLGU-002/4 | T-701, T-702 CLI flag and truthy env disable switches make strictly 0 calls to `entry_points` | test_r_plgu_002_zero_entry_point_invocations_when_disabled | full |
| R-PLGU-003/1 | T-705, T-706, T-711, T-714, T-716 Workbench matching `.s19` renders plugin Dossier preview, badge, and clickable `[I] Inspect` chip with meta marker | test_r_plgu_003_workbench_plugin_dossier_preview_and_chip | full |
| R-PLGU-003/2 | T-708, T-709, T-710, T-715 Explorer async worker renders plugin preview and populates cache strictly on UI thread while dropping stale messages | test_r_plgu_003_explorer_async_preview_ui_only_cache | full |
| R-PLGU-003/3 | T-705, T-707, T-715 Dual Pane B highlights local `.s19` and renders plugin Dossier preview with `[I] Inspect` chip | test_r_plgu_003_dual_pane_b_plugin_dossier_preview | full |
| R-PLGU-003/4 | T-724, T-725, T-726 palette switch (`t`), terminal resize, forced rescan, and `load_folder` invalidate cached plugin previews | test_r_plgu_003_palette_resize_rescan_and_load_cache_invalidation | full |
| R-PLGU-003/5 | T-708, T-711 Workbench text and binary (`line_no == 0`) content-match excerpts and Explorer Match Dossier take priority over plugin preview | test_r_plgu_003_text_and_binary_content_match_priority | full |
| R-PLGU-003/6 | T-716 CJK wide-character plugin label and filename stay clipped within cell width with chip span aligned to rendered lines | test_r_plgu_003_cjk_wide_label_header_clipping_and_alignment | full |
| R-PLGU-004/1 | T-706, T-716 `render_dossier` returning `None` falls back to built-in preview while retaining `[I] Inspect` bar in Workbench and Explorer | test_r_plgu_004_none_return_fallback_keeps_inspect_bar | full |
| R-PLGU-004/2 | T-704, T-706, T-709 `render_dossier` exception falls back cleanly to built-in preview and logs sanitized error diagnostic | test_r_plgu_004_renderer_exception_fallback_and_sanitized_log | full |
| R-PLGU-004/3 | T-706, T-715 directory named `subdir.s19` skips plugins with 0 calls and renders built-in folder view | test_r_plgu_004_directory_target_skipped | full |
| R-PLGU-004/4 | T-706, T-721 local symlink and Explorer Finder `FindHit` symlink (`is_link=False`) caught via `lstat` skip plugins with 0 calls | test_r_plgu_004_symlink_and_explorer_finder_lstat_skip | full |
| R-PLGU-004/5 | T-706, T-721 local POSIX FIFO (`os.mkfifo`) returns `nonregular` and skips plugins with 0 calls without blocking | test_r_plgu_004_nonregular_fifo_file_skipped | full |
| R-PLGU-004/6 | T-721 remote UNC network path returns `remote` with 0 `lstat` calls and denied/offline Workbench entries skip plugins | test_r_plgu_004_remote_unc_zero_stat_and_denied_offline_skip | full |
| R-PLGU-004/7 | T-704, T-725 repeated Workbench refreshes and Explorer Big-Screen raising `matches()` deduplicate diagnostics to 1 log each and `action_rescan` clears dedup state | test_r_plgu_004_deduplicated_diagnostic_logging_and_rescan_reset | full |
| R-PLGU-005/1 | T-712 pressing `I` on Workbench matching `.s19` pushes plugin `Screen` with read-only `MappingProxyType` palette | test_r_plgu_005_shortcut_launch_workbench_readonly_palette | full |
| R-PLGU-005/2 | T-705, T-712 pressing `I` in Explorer `#explorer-right` and Dual Pane B `#pane-b` launches plugin `Screen` for active file | test_r_plgu_005_shortcut_launch_explorer_and_pane_b | full |
| R-PLGU-005/3 | T-716, T-717 short-to-tall scrollbar transition at 106x24 CJK header aligns `_inspect_chip_span`, ignores divider clicks, and launches on unscrolled and scrolled chip clicks | test_r_plgu_005_wrapped_and_cjk_dossier_chip_click_launch | full |
| R-PLGU-005/4 | T-712 dismissing plugin screen with `None`, `False`, or `{"modified": False}` does not trigger rescan | test_r_plgu_005_unmodified_dismiss_skips_rescan | full |
| R-PLGU-005/5 | T-712 dismissing plugin screen with `True` or `{"modified": True}` logs change notice and calls `action_rescan(force=True)` | test_r_plgu_005_modified_dismiss_triggers_forced_rescan | full |
| R-PLGU-005/6 | T-712 dismissing plugin screen with hostile `Mapping` raising in `.get()` isolates cleanly without crashing or rescanning | test_r_plgu_005_hostile_dismiss_payload_isolated | full |
| R-PLGU-006/1 | T-712 pressing `I` while `#filter-input` has focus types into input and suppresses plugin launch | test_r_plgu_006_filter_input_focus_suppresses_shortcut | full |
| R-PLGU-006/2 | T-712 pressing `I` while `ModalScreen` (`HelpModal`) is active is silently suppressed | test_r_plgu_006_open_modal_suppresses_shortcut | full |
| R-PLGU-006/3 | T-712 pressing `I` while non-modal plugin `Screen` is already pushed suppresses duplicate screen stacking | test_r_plgu_006_pushed_plugin_screen_reentrancy_suppressed | full |
| R-PLGU-006/4 | T-712 returning focus to `#tree` after closing input/modal re-enables `I` inspect launch | test_r_plgu_006_tree_focus_restoration_reenables_shortcut | full |
| R-PLGU-007/1 | T-712 pressing `I` when plugins are disabled pushes no screen and logs warning disabled notice | test_r_plgu_007_disabled_plugins_launch_notice | full |
| R-PLGU-007/2 | T-712 pressing `I` with empty enabled registry pushes no screen and logs no-plugins-installed notice | test_r_plgu_007_empty_registry_launch_notice | full |
| R-PLGU-007/3 | T-712 pressing `I` on unmatched file with hostile ANSI/bidi basename logs sanitized notice without pushing a screen | test_r_plgu_007_unmatched_file_sanitized_basename_notice | full |
| R-PLGU-007/4 | T-712, T-721 pressing `I` on directory or symlink (including Finder `FindHit` `is_link=False`) logs warning refusal with 0 opener calls | test_r_plgu_007_directory_and_lstat_symlink_refusal | full |
| R-PLGU-007/5 | T-712, T-721 pressing `I` on local POSIX FIFO logs non-regular file warning refusal with 0 opener calls | test_r_plgu_007_nonregular_fifo_launch_refusal | full |
| R-PLGU-007/6 | T-712, T-721 launching inspect on remote UNC path logs remote warning with 0 `lstat` and 0 opener calls | test_r_plgu_007_remote_unc_launch_warning_zero_lstat | full |
| R-PLGU-007/7 | T-704, T-712 non-Screen return, `None` cancel, unknown `plugin_id`, and raising `open_screen()` isolate cleanly and log sanitized diagnostics | test_r_plgu_007_non_screen_none_unknown_and_opener_exception_isolated | full |
| R-PLGU-007/8 | T-704, T-712 synchronous exception raised by `push_screen()` is caught and logged as sanitized error diagnostic | test_r_plgu_007_synchronous_push_screen_exception_isolated | full |
| R-PLGU-008/1 | T-713 Command Palette lists one `Inspect with <label> (I)` per matching plugin plus general inspect entry and live `Ctrl+P` selection launches targeted plugin | test_r_plgu_008_palette_multi_plugin_and_general_entries | full |
| R-PLGU-008/2 | T-713 general inspect palette entry reflects zero-plugin and disabled registry status cues in help text | test_r_plgu_008_palette_zero_plugin_and_disabled_status_help | full |
| R-PLGU-008/3 | T-727, T-728 hostile markup label `[bold][@click=app.quit]S19[/]` and filename `bad[/invalid].s19` render safely in live `CommandPalette` discover and search with 0 `MarkupError` and 0 `@click` spans | test_r_plgu_008_palette_hostile_markup_and_click_escaping_live | full |
| R-PLGU-008/4 | T-713, T-721 symlink and FIFO targets omit matching plugin palette entries with 0 matcher calls | test_r_plgu_008_palette_omits_symlink_and_nonregular_targets | full |
| R-PLGU-008/5 | T-712, T-713 live `Ctrl+P` Command Palette selection while `#filter-input` has focus launches plugin screen cleanly (`allow_input_focus=True`) | test_r_plgu_008_palette_explicit_launch_from_focused_input | full |
| R-PLGU-009/1 | T-718 zero-plugin enabled `QuickDock` renders no `PLG` line and stays within height budget | test_r_plgu_009_zero_plugin_quick_dock_silence | full |
| R-PLGU-009/2 | T-718 loaded-plugin `QuickDock` renders sanitized `PLG N · ...` within height budget including ultra-compact `h=7` with drives keeping `_drive_spans` aligned | test_r_plgu_009_loaded_plugin_quick_dock_height_budget_and_h7 | full |
| R-PLGU-009/3 | T-718 disabled-plugin `QuickDock` renders `PLG OFF` within height budget | test_r_plgu_009_disabled_plugin_quick_dock_line | full |
| R-PLGU-009/4 | T-722, T-723 Explorer 120x34 `#explorer-center` to `#explorer-right` and Pane B focus transitions immediately sync `_active_plugin_match` and key legend | test_r_plgu_009_explorer_120x34_and_focus_transition_match_sync | full |
| R-PLGU-009/5 | T-719 `KeyLegendBar` displays `I Inspect` within width at 104, 120, and 145 columns for matching files and omits it for unmatched or zero-plugin views | test_r_plgu_009_key_legend_inspect_chip_widths_104_120_145 | full |
| R-PLGU-009/6 | T-711 `TopBar._action_spans` remains strictly length 2 (`new_folder`, `refresh`) at `w=120` with plugins loaded and matched | test_r_plgu_009_top_bar_exact_two_chip_invariant | full |
| R-PLGU-010/1 | T-720 `KEYMAP_SECTIONS` includes `("I", ..., "plugin_inspect")` in `QUICK ACTIONS & TOOLS` within two-column height bounds | test_r_plgu_010_keymap_sections_plugin_inspect_entry | full |
| R-PLGU-010/2 | T-720 `FolioApp.action_plugin_inspect` exists, is callable, and `BINDINGS` binds `I` to `plugin_inspect` | test_r_plgu_010_live_action_plugin_inspect_resolution | full |
| R-PLGU-010/3 | T-720 `HelpModal` renders the `I` plugin inspect shortcut cleanly without overflow at `120x34` and `80x24` | test_r_plgu_010_help_modal_renders_inspect_at_120x34_and_80x24 | full |
