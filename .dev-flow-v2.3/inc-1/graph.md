# folio v2.3 inc-1 graph

## Nodes

PluginDiagnostic
req: R-PLG-004, R-PLG-005, R-PLG-007, R-PLG-009, R-PLG-011
in: str entry_point; str? plugin_id; str severity; str message
out: PluginDiagnostic
func: immutable fault diagnostic recording sanitized entry point name, optional plugin id, severity, and error summary without leaking raw terminal escapes
module: src/folio/plugins.py
examples: (T-601) `PluginDiagnostic(entry_point="bad", plugin_id=None, severity="warning", message="incompatible api_version 99")` -> immutable diagnostic record

LoadedPlugin
req: R-PLG-001, R-PLG-003, R-PLG-004
in: str id; str label; int api_version; tuple[str,...] extensions; str entry_point; FolioPlugin plugin
out: LoadedPlugin
func: immutable descriptor pairing a validated plugin instance with its slug id, sanitized display label, API version, normalized lowercase dot-prefixed extensions, and entry point name
module: src/folio/plugins.py
examples: (T-602) valid s19 plugin -> `LoadedPlugin(id="s19", label="S19 Inspector", api_version=1, extensions=(".s19",".hex"), entry_point="s19", plugin=inst)`

DossierPluginResult
req: R-PLG-008, R-PLG-009
in: RenderableType? renderable; str plugin_id; str label; PluginDiagnostic? error
out: DossierPluginResult
func: immutable outcome of a guarded Dossier preview render carrying the sanitized Rich renderable or None fallback, plugin identity, and optional fault diagnostic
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
func: strips OSC, DCS, CSI, 2-byte ESC sequences, and C0/C1 control characters from plugin strings and exceptions, collapses line breaks into single spaces, and caps length at max_len
module: src/folio/plugins.py
examples: (T-605) `sanitize_plugin_text("S19\x1b]52;c;YQ==\x07\x1b[31m\r\nApp", max_len=40)` -> `"S19 App"`

normalize_plugin_extensions
req: R-PLG-001
in: Iterable[object]? raw_extensions
out: tuple[str,...]
func: normalizes plugin extension declarations into unique sorted lowercase dot-prefixed tokens capped at 16 entries and 16 chars each, ignoring hostile or non-string items
module: src/folio/plugins.py
examples: (T-606) `normalize_plugin_extensions(["S19", ".hex", "s19", "bad\x00ext", ""])` -> `(".hex", ".s19")`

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
func: checks api_version == PLUGIN_API_VERSION, slug id regex, required callables matches/render_dossier/open_screen, sanitizes label and extensions, and returns either LoadedPlugin or PluginDiagnostic
module: src/folio/plugins.py
examples: (T-608) plugin with `api_version=99` -> `(None, PluginDiagnostic(entry_point="bad", plugin_id=None, severity="warning", message="...api_version..."))`

discover_plugins
req: R-PLG-002, R-PLG-003, R-PLG-004, R-PLG-005
in: str group; Mapping[str,str]? env; bool cli_no_plugins; Callable? entry_points_fn
out: PluginRegistry
func: returns disabled empty registry when kill switch is active without calling entry_points_fn; otherwise enumerates and sorts entry points deterministically, loads factories or instances inside exception guards, deduplicates by id first-wins, and returns PluginRegistry
module: src/folio/plugins.py
examples: (T-609) `[ep_z_valid, ep_b_crash, ep_a_valid, ep_a_dup]` -> `registry.plugins` ordered `("a", "z")` and 2 sanitized diagnostics

PluginRegistry
req: R-PLG-001, R-PLG-002, R-PLG-003, R-PLG-006, R-PLG-007
in: tuple[LoadedPlugin,...] plugins; tuple[PluginDiagnostic,...] diagnostics; bool disabled
out: PluginRegistry
func: immutable loaded-plugin registry exposing deterministic lookup by id, path matching with invalid/remote path guards, and fault-isolated matcher iteration
module: src/folio/plugins.py
examples: (T-610) `PluginRegistry(plugins=(s19_loaded,), diagnostics=(), disabled=False).get("s19")` -> `s19_loaded`

PluginRegistry.match_for_path
req: R-PLG-006, R-PLG-007
in: str|Path path; bool allow_remote
out: tuple[LoadedPlugin?,tuple[PluginDiagnostic,...]]
func: returns (None, ()) without calling matchers on invalid paths or remote UNC/network paths unless allow_remote is True; otherwise evaluates plugin matchers in order, catching exceptions as diagnostics and returning the first True match
module: src/folio/plugins.py
examples: (T-611) `"\\\\server\\share\\fw.s19"` with `allow_remote=False` -> `(None, ())` with 0 matcher calls; local `"fw.s19"` where plugin 1 raises and plugin 2 matches -> `(plugin_2, (diag_1,))`

PluginRegistry.match_all_for_path
req: R-PLG-006, R-PLG-007
in: str|Path path; bool allow_remote
out: tuple[tuple[LoadedPlugin,...],tuple[PluginDiagnostic,...]]
func: returns all matching plugins for a valid local path in registry order while isolating any throwing matcher into diagnostics and enforcing invalid/remote path guards
module: src/folio/plugins.py
examples: (T-612) two plugins matching `"fw.s19"` and one throwing -> `((p1, p2), (diag_err,))`

safe_render_dossier
req: R-PLG-006, R-PLG-008, R-PLG-009
in: LoadedPlugin loaded; str|Path path; int width; Mapping[str,str] pal; int max_lines; bool allow_remote
out: DossierPluginResult
func: guards invalid/remote paths, clamps width >= 20, wraps pal in read-only MappingProxyType, calls loaded.plugin.render_dossier inside exception guard, neutralizes raw str markup/ANSI escapes into Text, sanitizes control chars in Text, enforces max_lines truncation, and rejects non-renderables cleanly
module: src/folio/plugins.py
examples: (T-613) renderer mutating `pal["accent"] = "#000"` raises `TypeError` caught cleanly -> `renderable=None`, `error!=None`, caller `pal` unchanged; string `"[red]\x1b[31mhi"` -> `Text("hi")` with 0 spans

safe_open_screen
req: R-PLG-006, R-PLG-010, R-PLG-011
in: LoadedPlugin loaded; str|Path path; Mapping[str,str] pal; bool allow_remote
out: ScreenPluginResult
func: guards invalid/remote paths, wraps pal in read-only MappingProxyType, calls loaded.plugin.open_screen inside exception guard, verifies non-None return is a Textual Screen instance, and returns sanitized diagnostic on exception or invalid return type
module: src/folio/plugins.py
examples: (T-614) opener returning `"not-a-screen"` -> `screen=None`, `error=PluginDiagnostic(..., message="...Screen...")`; opener raising `RuntimeError("boom\x1b[31m")` -> `screen=None`, sanitized diagnostic
