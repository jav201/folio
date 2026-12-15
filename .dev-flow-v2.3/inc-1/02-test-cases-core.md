# Test Cases — Core Plugin Seam

| Case | Example | Test | Full or partial |
| --- | --- | --- | --- |
| R-PLG-001/1 | `PLUGIN_API_VERSION == 1` exact non-bool int and contract constants plus runtime-checkable `FolioPlugin` | test_r_plg_001_exact_int_api_version | full |
| R-PLG-001/2 | `PLUGIN_ID_RE` accepts `s19` and 32-char slug and rejects trailing newline `s19\n`, uppercase, and 33-char slug | test_r_plg_001_slug_regex_no_trailing_newline | full |
| R-PLG-001/3 | Blank, whitespace, or escape-only `label` falls back to `id` and overlong label caps at 40 chars | test_r_plg_001_blank_label_fallback_and_cap | full |
| R-PLG-001/4 | `normalize_plugin_extensions` rejects bare `str`, `bytes`, `bytearray`, and `None` returning `()` | test_r_plg_001_bare_string_extension_rejection | full |
| R-PLG-001/5 | T-606 `["S19", ".hex", "s19", "bad/ext", ".", ""]` normalizes to `(".hex", ".s19")` with 16-entry, 16-char, and 256-scan caps | test_r_plg_001_extension_allowlist_and_caps | full |
| R-PLG-001/6 | T-601, T-602, T-610 frozen slotted dataclasses refuse mutation and `PluginRegistry.get` resolves by id | test_r_plg_001_immutable_metadata_and_registry_get | full |
| R-PLG-002/1 | `cli_no_plugins=True` disables discovery in `is_plugins_disabled` and `discover_plugins` | test_r_plg_002_cli_flag_disables_plugins | full |
| R-PLG-002/2 | T-607 `FOLIO_NO_PLUGINS` values `1`, ` 1 `, `true`, `TRUE`, `yes`, `on` return disabled via explicit env and patched `os.environ` | test_r_plg_002_env_truthy_values_disable_plugins | full |
| R-PLG-002/3 | T-607 `FOLIO_NO_PLUGINS` values `0`, `false`, `no`, `off`, empty, and unset leave plugins enabled | test_r_plg_002_env_falsy_passthrough | full |
| R-PLG-002/4 | Kill switch via CLI flag or env `1` makes strictly 0 calls to `entry_points_fn` and never calls `ep.load()` | test_r_plg_002_zero_entry_point_calls_when_disabled | full |
| R-PLG-002/5 | Disabled discovery returns `PluginRegistry(plugins=(), diagnostics=(), disabled=True)` | test_r_plg_002_disabled_registry_state | full |
| R-PLG-003/1 | Unsorted entry points sort deterministically by casefolded `(name, value)` with `group="folio.plugins"` | test_r_plg_003_deterministic_name_and_value_sort | full |
| R-PLG-003/2 | Class entry point with class-level `api_version=1` and `matches` is always instantiated via `cls()` | test_r_plg_003_class_instantiation | full |
| R-PLG-003/3 | Callable factory entry point is invoked once and its returned instance is loaded | test_r_plg_003_callable_factory_instantiation | full |
| R-PLG-003/4 | Pre-built callable instance implementing `__call__` and plain instance are accepted without invoking `__call__` | test_r_plg_003_prebuilt_callable_instance_accepted | full |
| R-PLG-003/5 | Empty entry-point group returns enabled empty registry via custom and default `entry_points` discovery | test_r_plg_003_empty_group_discovery | full |
| R-PLG-004/1 | T-608 `validate_plugin_object`, `discover_plugins` factory, and hostile metaclass `__name__` reject uninstantiated classes with `warning` | test_r_plg_004_uninstantiated_class_rejected | full |
| R-PLG-004/2 | T-608 `api_version` values `True`, `False`, `1.0`, `2`, `99`, `"1"`, `None` rejected with `warning` | test_r_plg_004_non_exact_or_wrong_api_version_rejected | full |
| R-PLG-004/3 | Missing or non-callable `matches`, `render_dossier`, or `open_screen` hook rejected with `warning` | test_r_plg_004_missing_or_non_callable_hook_rejected | full |
| R-PLG-004/4 | Non-string `label` (`None`, `123`, `["S19"]`) rejected with `warning` | test_r_plg_004_non_string_label_rejected | full |
| R-PLG-004/5 | T-608 invalid `id` including trailing newline `s19\n`, uppercase, empty, >32 chars, and non-str rejected with `warning` | test_r_plg_004_invalid_slug_id_rejected | full |
| R-PLG-004/6 | Duplicate `id` keeps first loaded plugin in sorted order and records a `warning` diagnostic for the second | test_r_plg_004_duplicate_id_first_wins | full |
| R-PLG-004/7 | Healthy sibling plugins still load in deterministic order alongside invalid candidates with sanitized diagnostics | test_r_plg_004_healthy_siblings_preserved | full |
| R-PLG-005/1 | Entry-point enumeration or iterator `Exception` is isolated into an `error` diagnostic | test_r_plg_005_enumeration_crash_isolated | full |
| R-PLG-005/2 | `ep.load()`, factory, ctor, `ep.name`/`ep.value`, all plugin attribute properties, and hostile `__class__`/`__name__` isolate cleanly | test_r_plg_005_import_factory_property_crash_isolated | full |
| R-PLG-005/3 | Failing `__str__()` falls back safely to `type(raw).__name__` in `sanitize_plugin_text` and diagnostics | test_r_plg_005_bad_str_fallback | full |
| R-PLG-005/4 | T-605 full CWE-150 (OSC-52, DCS, SOS, PM, APC, C1, CSI, incomplete CSI, ESC, C0) and bidi stripped across text, labels, entry points, and diagnostics | test_r_plg_005_full_cwe150_and_bidi_stripping | full |
| R-PLG-005/5 | `KeyboardInterrupt` and `asyncio.CancelledError` propagate uncaught across discovery, validation, and sanitization | test_r_plg_005_base_exception_passthrough | full |
| R-PLG-005/6 | T-609 `[ep_z_class, ep_b_crash, ep_a_factory, ep_a_dup]` yields ordered `("a", "z")` and 2 sanitized diagnostics | test_r_plg_005_healthy_sibling_isolation | full |
| R-PLG-006/1 | Non-path values (`123`, `None`, list) return no match with 0 matcher calls | test_r_plg_006_non_path_rejected_zero_calls | full |
| R-PLG-006/2 | Empty string path `""` returns no match with 0 matcher calls | test_r_plg_006_empty_path_rejected_zero_calls | full |
| R-PLG-006/3 | Whitespace-only path returns no match with 0 matcher calls | test_r_plg_006_whitespace_path_rejected_zero_calls | full |
| R-PLG-006/4 | Path containing NUL byte returns no match with 0 matcher calls | test_r_plg_006_nul_path_rejected_zero_calls | full |
| R-PLG-006/5 | T-611 backslash UNC, forward-slash UNC, extended UNC, and `Path("//server/share/...")` with `allow_remote=False` return no match with 0 calls | test_r_plg_006_unc_network_path_skipped_by_default | full |
| R-PLG-006/6 | UNC path with `allow_remote=True` invokes matchers and custom `os.PathLike` is normalized to `Path` | test_r_plg_006_allow_remote_opt_in_and_pathlike | full |
| R-PLG-007/1 | `match_for_path` evaluates plugins in registry order passing `Path` and returns the first strict `True` match | test_r_plg_007_first_match_priority | full |
| R-PLG-007/2 | Raising matcher records sanitized `error` diagnostic and lookup continues to healthy plugin while `BaseException` propagates | test_r_plg_007_throwing_matcher_skip_with_error_diag | full |
| R-PLG-007/3 | T-611 non-bool returns (`"yes"`, `1`, `0`, `None`, forged `__class__ -> bool`, crashing `__class__`) warn and skip in both matchers | test_r_plg_007_non_bool_return_warning_skip | full |
| R-PLG-007/4 | All-`False` matchers return `(None, ())` and `((), ())` with zero diagnostics | test_r_plg_007_non_matching_fallback | full |
| R-PLG-007/5 | T-612 `match_all_for_path` returns all strict-`True` plugins in order alongside `warning` and `error` diagnostics | test_r_plg_007_multi_match_listing | full |
| R-PLG-008/1 | T-613 `safe_render_dossier` passes read-only string-coerced `MappingProxyType` blocking mutation and keeping host `pal` intact | test_r_plg_008_readonly_palette_mutation_refused | full |
| R-PLG-008/2 | `safe_render_dossier` clamps narrow/bool/non-int `width` to 20, enforces `width` on `Table(expand=True)` under `TERM=dumb`, and clamps `max_lines` | test_r_plg_008_width_and_max_lines_clamped | full |
| R-PLG-008/3 | Invalid, non-path, and UNC remote paths silently return `renderable=None, error=None` with 0 calls; `allow_remote=True` renders | test_r_plg_008_invalid_and_remote_silent_none_fallback | full |
| R-PLG-008/4 | T-603 valid preview returns `DossierPluginResult` carrying `Text`, `plugin_id`, `label`, and `error=None` | test_r_plg_008_valid_renderable_and_metadata | full |
| R-PLG-008/5 | Renderer returning `None` cleanly returns `renderable=None, error=None` with plugin metadata | test_r_plg_008_none_cancel_clean | full |
| R-PLG-009/1 | Renderer, `__rich__()`, `__rich_console__()`, broken descriptors, malformed `Color` paint safety, and hostile `__class__`/`__name__` isolate cleanly | test_r_plg_009_renderer_and_paint_time_crash_fallback | full |
| R-PLG-009/2 | Returning uninstantiated class (`Text`, `Table`) or non-renderable yields `renderable=None` with `warning` diagnostic | test_r_plg_009_class_and_non_renderable_rejected | full |
| R-PLG-009/3 | T-613 raw string `"[red]\x1b[31mhi"` stays literal `"[red]hi"` with 0 spans and strips CWE-150 and bidi escapes | test_r_plg_009_literal_bracket_string_zero_spans | full |
| R-PLG-009/4 | T-613 visual SGR preserved while stripping `link`, `meta`, `Segment.control`, hostile `ColorTriplet`/`Color.number`/`Color.name`, and non-allowlisted SGR verified on raw ANSI bytes | test_r_plg_009_style_link_meta_and_control_stripped | full |
| R-PLG-009/5 | Rich `Table` and `Text` containing OSC-52, DCS, APC, CSI, and bidi materialize with all hostile escapes stripped | test_r_plg_009_table_and_text_osc52_stripped | full |
| R-PLG-009/6 | Infinite-segment renderables (single-line and multi-line) terminate cleanly within segment and per-line char caps | test_r_plg_009_infinite_generator_segment_bound | full |
| R-PLG-009/7 | Multi-line `str` and Rich renderables above `max_lines` truncate strictly to at most `max_lines` lines | test_r_plg_009_strict_line_cap_truncation | full |
| R-PLG-010/1 | T-604 `safe_open_screen` accepts real Textual `Screen` and `ModalScreen` instances and passes `Path` | test_r_plg_010_valid_screen_and_modal_screen_return | full |
| R-PLG-010/2 | `open_screen` returning `None` cleanly returns `screen=None, error=None` with plugin metadata | test_r_plg_010_none_clean_cancel | full |
| R-PLG-010/3 | `safe_open_screen` enforces read-only string-coerced `MappingProxyType` leaving host `pal` intact | test_r_plg_010_readonly_palette_enforced | full |
| R-PLG-010/4 | T-614 returning uninstantiated `Screen` or `ModalScreen` class is rejected with `screen=None` and `warning` diagnostic | test_r_plg_010_screen_class_rejected | full |
| R-PLG-011/1 | Invalid, non-path, and UNC remote paths return `screen=None` with `warning` diagnostic and 0 opener calls; `allow_remote=True` opens | test_r_plg_011_invalid_and_remote_path_warning_diag | full |
| R-PLG-011/2 | T-614 non-`Screen` return objects including forged `__class__ -> Screen`/`type`, crashing `__class__`, and hostile metaclass `__name__` return `warning` | test_r_plg_011_non_screen_warning_diag | full |
| R-PLG-011/3 | Raised `Exception` from `open_screen` returns `screen=None` with `error` diagnostic without propagating | test_r_plg_011_exception_error_diag | full |
| R-PLG-011/4 | T-614 CWE-150 escapes, bidi overrides, and failing `__str__` in opener error messages are sanitized | test_r_plg_011_control_escape_sanitization_in_error | full |
| R-PLG-011/5 | `KeyboardInterrupt` and `asyncio.CancelledError` from `open_screen` propagate uncaught | test_r_plg_011_base_exception_passthrough | full |
