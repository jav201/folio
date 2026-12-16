# folio v2.3 inc-1 graph

## Nodes

PluginDiagnostic
req: R-PLG-004, R-PLG-005, R-PLG-007, R-PLG-009, R-PLG-011
in: str entry_point; str? plugin_id; str severity; str message
out: PluginDiagnostic
func: immutable fault diagnostic recording sanitized entry point name, optional plugin id, severity (`warning` for contract/validation/refusal or `error` for raised Exception), and sanitized message
module: src/folio/plugins.py
examples: (T-601) `PluginDiagnostic(entry_point="bad", plugin_id=None, severity="warning", message="incompatible api_version 99")` -> immutable diagnostic record

LoadedPlugin
req: R-PLG-001, R-PLG-003, R-PLG-004
in: str id; str label; int api_version; tuple[str,...] extensions; str entry_point; FolioPlugin plugin
out: LoadedPlugin
func: immutable descriptor pairing a validated plugin instance with its strict slug id, non-blank sanitized label, exact integer API version, normalized lowercase dot-prefixed extensions, and sanitized entry point name
module: src/folio/plugins.py
examples: (T-602) valid s19 plugin -> `LoadedPlugin(id="s19", label="S19 Inspector", api_version=1, extensions=(".hex",".s19"), entry_point="s19", plugin=inst)`

DossierPluginResult
req: R-PLG-008, R-PLG-009
in: Text? renderable; str plugin_id; str label; PluginDiagnostic? error
out: DossierPluginResult
func: immutable outcome of a guarded Dossier preview render carrying the eagerly materialized and sanitized Rich Text renderable or None fallback, plugin identity, and optional fault diagnostic
module: src/folio/plugins.py
examples: (T-603) valid preview -> `renderable=Text("segments: 3"), plugin_id="s19", label="S19 Inspector", error=None`

ScreenPluginResult
req: R-PLG-010, R-PLG-011
in: Screen? screen; str plugin_id; str label; PluginDiagnostic? error
out: ScreenPluginResult
func: immutable outcome of a guarded full-screen inspector launch carrying a validated Textual Screen instance or None, plugin identity, and optional fault diagnostic
module: src/folio/plugins.py
examples: (T-604) valid screen -> `screen=InspectScreen(), plugin_id="s19", label="S19 Inspector", error=None`

sanitize_plugin_text
req: R-PLG-001, R-PLG-005, R-PLG-009, R-PLG-011
in: object raw; int max_len
out: str
func: safely stringifies raw (catching failing __str__ as type name), strips full CWE-150 OSC/DCS/SOS/PM/APC/CSI/incomplete-CSI/ESC/C0/C1 sequences and Unicode bidi overrides, collapses line breaks into single spaces, and caps length at max(0, max_len)
module: src/folio/plugins.py
examples: (T-605) `sanitize_plugin_text("S19\x1b]52;c;YQ==\x07\x1bP+q\x1b\\\x1b_G\x1b\\\x1b[31m\r\nApp", max_len=40)` -> `"S19 App"`

normalize_plugin_extensions
req: R-PLG-001
in: Iterable[object]? raw_extensions
out: tuple[str,...]
func: rejects bare str/bytes/bytearray inputs, consumes at most 256 items inside Exception guard, allowlists lowercase dot-prefixed extensions without separators or controls, deduplicates, sorts, and caps at 16 entries and 16 chars each
module: src/folio/plugins.py
examples: (T-606) `normalize_plugin_extensions(["S19", ".hex", "s19", "bad/ext", ".", ""])` -> `(".hex", ".s19")`; `normalize_plugin_extensions(".s19")` -> `()`

is_plugins_disabled
req: R-PLG-002
in: Mapping[str,str]? env; bool cli_no_plugins
out: bool
func: returns True when cli_no_plugins is True or FOLIO_NO_PLUGINS holds a case-insensitive truthy value in 1/true/yes/on
module: src/folio/plugins.py
examples: (T-607) `is_plugins_disabled(env={"FOLIO_NO_PLUGINS": " 1 "}, cli_no_plugins=False)` -> `True`; `is_plugins_disabled(env={"FOLIO_NO_PLUGINS": "0"}, cli_no_plugins=False)` -> `False`

validate_plugin_object
req: R-PLG-001, R-PLG-004, R-PLG-005
in: object candidate; str entry_point_name
out: tuple[LoadedPlugin?,PluginDiagnostic?]
func: sanitizes entry_point_name, guards attribute reads against Exception, rejects uninstantiated classes, checks exact non-bool int api_version == PLUGIN_API_VERSION, validates slug id with fullmatch \A...\Z, requires str label falling back to id if blank after sanitization, verifies callable matches/render_dossier/open_screen, normalizes extensions, and returns LoadedPlugin or PluginDiagnostic
module: src/folio/plugins.py
examples: (T-608) plugin with `api_version=True` or `id="s19\n"` or uninstantiated class -> `(None, PluginDiagnostic(entry_point="bad", plugin_id=None, severity="warning", message="..."))`

discover_plugins
req: R-PLG-002, R-PLG-003, R-PLG-004, R-PLG-005
in: str group; Mapping[str,str]? env; bool cli_no_plugins; Callable? entry_points_fn
out: PluginRegistry
func: returns disabled empty registry when kill switch is active without calling entry_points_fn; otherwise calls entry_points_fn(group=group), sorts entry points deterministically by (name, value) with per-entry Exception guards, always instantiates classes and non-instance callable factories while preserving callable instances, validates and deduplicates by id first-wins, and catches Exception only
module: src/folio/plugins.py
examples: (T-609) `[ep_z_class, ep_b_crash, ep_a_factory, ep_a_dup]` -> `registry.plugins` ordered `("a", "z")` and 2 sanitized diagnostics

PluginRegistry
req: R-PLG-001, R-PLG-002, R-PLG-003, R-PLG-006, R-PLG-007
in: tuple[LoadedPlugin,...] plugins; tuple[PluginDiagnostic,...] diagnostics; bool disabled
out: PluginRegistry
func: immutable loaded-plugin registry exposing deterministic lookup by id, path matching with non-path/invalid/remote guards, and fault-isolated matcher iteration
module: src/folio/plugins.py
examples: (T-610) `PluginRegistry(plugins=(s19_loaded,), diagnostics=(), disabled=False).get("s19")` -> `s19_loaded`

PluginRegistry.match_for_path
req: R-PLG-006, R-PLG-007
in: str|Path path; bool allow_remote
out: tuple[LoadedPlugin?,tuple[PluginDiagnostic,...]]
func: returns (None, ()) without calling matchers on non-path, invalid, or remote UNC/network paths unless allow_remote is True; otherwise evaluates plugin matchers in order requiring strict bool True, recording warning diagnostic on non-bool returns and error diagnostic on raised Exception, returning first True match
module: src/folio/plugins.py
examples: (T-611) `"\\\\server\\share\\fw.s19"` with `allow_remote=False` -> `(None, ())` with 0 matcher calls; local `"fw.s19"` where plugin 1 raises, plugin 2 returns `"yes"`, and plugin 3 returns `True` -> `(plugin_3, (diag_err, diag_warn))`

PluginRegistry.match_all_for_path
req: R-PLG-006, R-PLG-007
in: str|Path path; bool allow_remote
out: tuple[tuple[LoadedPlugin,...],tuple[PluginDiagnostic,...]]
func: returns all matching plugins returning strict bool True for a valid local path in registry order while recording warning diagnostics for non-bool returns and error diagnostics for raised Exceptions and enforcing non-path/invalid/remote guards
module: src/folio/plugins.py
examples: (T-612) two plugins returning `True` on `"fw.s19"`, one returning `"err"`, and one raising -> `((p1, p2), (diag_warn, diag_err))`

safe_render_dossier
req: R-PLG-006, R-PLG-008, R-PLG-009
in: LoadedPlugin loaded; str|Path path; int width; Mapping[str,str] pal; int max_lines; bool allow_remote
out: DossierPluginResult
func: silently returns renderable=None, error=None on non-path/invalid/remote paths; clamps width >= 20 and max_lines >= 1 defending against bool/non-int; wraps string-coerced pal in MappingProxyType; catches Exception only; rejects class/non-renderable returns with warning diagnostic; neutralizes str into literal-bracket Text with 0 spans; eagerly materializes Rich renderables via bounded truecolor Console(markup=False) stripping control segments, Style.link, Style.meta, and CWE-150 escapes while capping lines, per-line chars, and total segments
module: src/folio/plugins.py
examples: (T-613) renderer mutating `pal["accent"] = "#000"` raises `TypeError` caught cleanly -> `renderable=None`, `error.severity="error"`, caller `pal` unchanged; string `"[red]\x1b[31mhi"` -> `Text("[red]hi")` with 0 spans; `Text("x", style=Style(color="#FF8A3D", link="https://e\x07\x1b]52;c;YQ==\x07", meta={"@click":"app.quit"}))` -> `Text("x")` preserving `#FF8A3D` with `link=None` and `meta={}`

safe_open_screen
req: R-PLG-006, R-PLG-010, R-PLG-011
in: LoadedPlugin loaded; str|Path path; Mapping[str,str] pal; bool allow_remote
out: ScreenPluginResult
func: returns screen=None with warning diagnostic on non-path/invalid/remote paths; wraps string-coerced pal in MappingProxyType; calls loaded.plugin.open_screen inside Exception-only guard; verifies non-None return is a Textual Screen instance and not a class; returns warning diagnostic on invalid return or error diagnostic on raised Exception
module: src/folio/plugins.py
examples: (T-614) opener returning `"not-a-screen"` or `ModalScreen` class -> `screen=None`, `error.severity="warning"`; opener raising `RuntimeError("boom\x1b[31m")` -> `screen=None`, `error.severity="error"`, sanitized message
