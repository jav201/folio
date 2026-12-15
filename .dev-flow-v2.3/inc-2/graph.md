# Folio v2.3 inc-2 Plugin UI Integration graph

## Nodes

main
req: R-PLGU-001, R-PLGU-002
in: list[str]? argv=None
out: None result
func: parses CLI arguments including --no-plugins and launches FolioApp with no_plugins propagated
examples: (T-701) argv `["--no-plugins", "--empty"]` -> constructs FolioApp with `no_plugins=True, empty=True`
module: src/folio/app.py

FolioApp.__init__
req: R-PLGU-001, R-PLGU-002
in: str? initial_path=None, bool no_plugins=False, PluginRegistry? plugin_registry=None
out: None result
func: initializes plugin registry via discover_plugins(cli_no_plugins=no_plugins) unless injected and sets up bounded plugin dossier cache and diagnostic dedup set
examples: (T-702) `no_plugins=True` -> `self.plugin_registry == PluginRegistry(plugins=(), diagnostics=(), disabled=True)`; injected registry preserved verbatim
module: src/folio/app.py

FolioApp.on_mount
req: R-PLGU-001, R-PLGU-002
in: None unused=None
out: None result
func: logs startup plugin summary when plugins are loaded, logs disabled notice when plugin_registry.disabled is True, emits each startup PluginDiagnostic with matching severity, and stays quiet on zero-plugin enabled startup
examples: (T-703) 0 plugins enabled and 0 diagnostics -> 0 plugin event_log entries; 1 plugin loaded plus 1 warning diag -> logs loaded summary and warning diag; disabled -> logs warning disabled notice
module: src/folio/app.py

FolioApp._log_plugin_diagnostic
req: R-PLGU-001, R-PLGU-004, R-PLGU-007
in: PluginDiagnostic diag, str context_key="", bool dedupe=False
out: None result
func: emits a single sanitized plugin diagnostic to EventLog with severity mapped from diag.severity and optional deduplication key to prevent scroll spam
examples: (T-704) duplicate `(context_key, diag.plugin_id, diag.message)` with `dedupe=True` -> logged once; `dedupe=False` -> logged every invocation
module: src/folio/app.py

FolioApp._active_plugin_target
req: R-PLGU-003, R-PLGU-004, R-PLGU-005, R-PLGU-007, R-PLGU-008, R-PLGU-009
in: None unused=None
out: tuple[str,bool,bool,float?,int?] target
func: resolves active highlighted target `(path, is_dir, is_link, modified, size)` across Dual Pane B, Miller Explorer, and Workbench Tree views without filesystem stat calls
examples: (T-705) Workbench file selected -> `(entry.path, False, entry.is_link, entry.modified, entry.size)`; Explorer folder selected -> `(path, True, is_link, modified, size)`; Pane B active file -> Pane B file tuple
module: src/folio/app.py

FolioApp._plugin_dossier_for_path
req: R-PLGU-003, R-PLGU-004
in: str path, float? modified, int? size, bool is_link=False, int width=40
out: tuple[DossierPluginResult?,LoadedPlugin?] resolved
func: skips directories, symlinks, remote paths, and disabled or empty registries; resolves first matching plugin, caches safe_render_dossier keyed by `(plugin_id, path, modified, size, width, palette_name)`, logs deduplicated diagnostics, and returns `(result, matched_plugin)`
examples: (T-706) local `.s19` matching plugin returning Text -> `(DossierPluginResult(renderable=Text, ...), loaded)`; symlink `is_link=True` -> `(None, None)` with 0 plugin calls; plugin returning `None` -> `(DossierPluginResult(renderable=None, error=None), loaded)`
module: src/folio/app.py

FolioApp._refresh_pane_b_dossier
req: R-PLGU-003, R-PLGU-004
in: DossierInspector insp
out: None result
func: renders Dual Pane B file Dossier with plugin preview and matched plugin metadata when matched on a regular local file, falling back cleanly to built-in FilePreview on None or error
examples: (T-707) Pane B highlights local `.s19` matching plugin -> `insp.update_explorer_view` receives `plugin_dossier` and `plugin_match`; symlink or non-matching file -> built-in preview
module: src/folio/app.py

FolioApp._refresh_explorer_dossier
req: R-PLGU-003, R-PLGU-004
in: bool force=False
out: None result
func: preserves Match Dossier priority during active content search, reuses cached plugin or built-in previews on regular local Explorer files, and dispatches Explorer preview worker on cache miss
examples: (T-708) `explorer_content_active=True` with hit -> renders built-in MATCH DOSSIER; normal local `.s19` -> renders plugin preview with `[I] Inspect` chip
module: src/folio/app.py

FolioApp._spawn_explorer_preview_worker
req: R-PLGU-003, R-PLGU-004
in: int gen, str path, bool is_dir, float? modified, int? size, bool is_link
out: None result
func: runs plugin matching and safe_render_dossier off the UI thread for regular local files in Explorer, falling back to read_file_preview when plugin returns None or fails, and posts ExplorerPreviewMessage carrying preview, plugin_dossier, plugin_match, and diagnostics
examples: (T-709) Explorer `.s19` worker -> returns `plugin_dossier` with `renderable` and skips redundant `read_file_preview`; failing plugin -> falls back to `read_file_preview` and carries error diagnostic
module: src/folio/app.py

FolioApp.on_explorer_preview_message
req: R-PLGU-003, R-PLGU-004
in: ExplorerPreviewMessage message
out: None result
func: applies non-stale Explorer preview messages, logs deduplicated plugin diagnostics on the UI thread, and updates DossierInspector with plugin_dossier and plugin_match or built-in preview fallback
examples: (T-710) fresh message with `plugin_dossier.renderable` -> updates DossierInspector with plugin section; stale generation -> dropped safely
module: src/folio/app.py

FolioApp.refresh_surfaces
req: R-PLGU-003, R-PLGU-004, R-PLGU-009
in: None unused=None
out: None result
func: updates Workbench DossierInspector with plugin preview or built-in fallback while preserving content-search match-centered excerpts, tracks cached active plugin match state for KeyLegendBar, and keeps TopBar exact two-chip layout untouched
examples: (T-711) Workbench regular local `.s19` outside content search -> Dossier shows plugin preview and KeyLegendBar includes `I Inspect`; `TopBar._action_spans` stays length 2
module: src/folio/app.py

FolioApp.action_plugin_inspect
req: R-PLGU-005, R-PLGU-006, R-PLGU-007
in: str? plugin_id=None
out: None result
func: suppresses action while ModalScreen or Input has focus; validates registry enabled, non-empty, local non-symlink file target, and plugin match; runs safe_open_screen with read-only palette; pushes Screen inside Exception guard; triggers forced rescan when dismiss result signals modification
examples: (T-712) tree focused on matching `.s19` -> pushes returned Screen and rescans on `dismiss(True)` or `dismiss({"modified": True})`; Input focused -> no-op; symlink/folder/error/push crash -> logs sanitized notice/diagnostic without crashing
module: src/folio/app.py

FolioCommands._items
req: R-PLGU-008
in: None unused=None
out: list[tuple[str,str,object]] items
func: exposes one `Inspect with <label> (I)` command per plugin matching the active regular local file plus a general `Inspect selected file with plugin (I)` entry reflecting registry status
examples: (T-713) 2 plugins match active `.s19` -> palette lists both `Inspect with <label> (I)` items plus general inspect item; 0 plugins loaded -> lists general item noting no plugins loaded
module: src/folio/app.py

DossierInspector.update_view
req: R-PLGU-003, R-PLGU-004
in: Entry? entry, FilePreview? preview, DossierPluginResult? plugin_dossier=None, LoadedPlugin? plugin_match=None
out: None result
func: renders Workbench Dossier body with plugin preview section or matched inspect header above built-in preview and records clickable `[I] Inspect` chip span
examples: (T-714) `plugin_dossier` with renderable -> renders `PLUGIN · <label>` header, clickable `[I] Inspect` chip, and sanitized `plugin_dossier.renderable`; `plugin_dossier=None` -> renders built-in FilePreview unchanged
module: src/folio/widgets.py

DossierInspector.update_explorer_view
req: R-PLGU-003, R-PLGU-004
in: str name, str path, bool is_dir, int? size, float? modified, str filetype, DossierPluginResult? plugin_dossier=None, LoadedPlugin? plugin_match=None
out: None result
func: renders Explorer and Pane B Dossier body with plugin preview section or matched inspect header above built-in preview and records clickable `[I] Inspect` chip span
examples: (T-715) `is_dir=False`, `plugin_dossier` with renderable -> renders `PLUGIN · <label>` header, clickable `[I] Inspect` chip, and sanitized plugin body; `is_dir=True` -> ignores plugin preview and renders folder summary
module: src/folio/widgets.py

DossierInspector._append_plugin_dossier
req: R-PLGU-003, R-PLGU-004, R-PLGU-005
in: Text out, DossierPluginResult? plugin_dossier, LoadedPlugin? plugin_match, int w, dict[str,str] pal
out: bool replaced_body
func: appends compact plugin badge line and clickable `[I] Inspect` chip recording exact `(line_y, x0, x1)` content span, appends sanitized plugin Text when renderable is present, and returns True when plugin replaced built-in preview body
examples: (T-716) `plugin_dossier.renderable` present -> sets `_inspect_chip_span` on header line, appends renderable, returns `True`; `plugin_dossier` has `renderable=None, error=None` with `plugin_match` -> appends compact `[I] Inspect` bar and returns `False` so built-in preview renders below
module: src/folio/widgets.py

DossierInspector.on_click
req: R-PLGU-005
in: Click event
out: None result
func: maps click coordinates against `#inspector-body` content offset accounting for scroll and invokes `app.action_plugin_inspect()` when click lands inside `_inspect_chip_span`
examples: (T-717) click at `(line_y, x)` inside `_inspect_chip_span` -> invokes `app.action_plugin_inspect()`; click outside span -> no-op
module: src/folio/widgets.py

QuickDock.render
req: R-PLGU-009
in: None unused=None
out: Text rendered
func: reserves 1 bounded row for compact plugin status (`PLG <n> · <labels>` or `PLG OFF`) when plugins are loaded or disabled without overflowing dock height, and adds 0 rows when zero plugins are loaded and enabled
examples: (T-718) 1 plugin `S19 Inspector` at height 24 -> line count `<= 24` and contains `PLG 1 · S19 Inspector`; 0 plugins enabled -> identical line layout to v2.2.1 with no `PLG` line
module: src/folio/widgets.py

KeyLegendBar.render
req: R-PLGU-009
in: None unused=None
out: Text rendered
func: appends width-packed `I Inspect` chip in normal file-browsing modes only when the active highlighted file matches a loaded plugin, keeping zero-plugin legend unchanged
examples: (T-719) active `.s19` matches loaded plugin at width 120 -> legend contains `I Inspect` within width 120; non-matching file or 0 plugins -> `I Inspect` omitted
module: src/folio/widgets.py

KEYMAP_SECTIONS
req: R-PLGU-010
in: None unused=None
out: tuple sections
func: includes `("I", "Inspect file with loaded plugin", "plugin_inspect")` in QUICK ACTIONS & TOOLS mapped to live `FolioApp.action_plugin_inspect` without exceeding two-column HelpModal height
examples: (T-720) `"plugin_inspect"` resolves to `FolioApp.action_plugin_inspect` and renders in HelpModal at 120x34 and 80x24
module: src/folio/op_modals.py
