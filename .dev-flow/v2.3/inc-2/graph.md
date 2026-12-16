# Folio v2.3 inc-2 Plugin UI Integration graph

## Nodes

main
req: R-PLGU-001, R-PLGU-002
in: list[str]? argv=None
out: None result
func: parses CLI arguments including --no-plugins (reading sys.argv when argv is None) and launches FolioApp with no_plugins propagated
examples: (T-701) argv `["--no-plugins", "--empty"]` -> constructs FolioApp with `no_plugins=True, empty=True`
module: src/folio/app.py

_probe_local_regular_file
req: R-PLGU-003, R-PLGU-004, R-PLGU-007, R-PLGU-008
in: str path, bool is_dir=False, bool is_link=False
out: str status
func: checks remote network path first without stat I/O, then dir/cached link flags, then local os.lstat and os.path.islink and S_ISREG returning one of ok, empty, dir, link, remote, or nonregular
examples: (T-721) remote `"\\\\server\\share\\fw.s19"` -> `"remote"` with 0 lstat calls; Explorer FindHit symlink with cached `is_link=False` -> `"link"`; local FIFO -> `"nonregular"`; regular local `.s19` -> `"ok"`
module: src/folio/app.py

FolioApp.__init__
req: R-PLGU-001, R-PLGU-002
in: str? initial_path=None, bool no_plugins=False, PluginRegistry? plugin_registry=None
out: None result
func: initializes plugin registry via discover_plugins(cli_no_plugins=no_plugins) unless injected and sets up bounded plugin dossier cache, active-match memo, and diagnostic dedup set
examples: (T-702) `no_plugins=True` -> `self.plugin_registry == PluginRegistry(plugins=(), diagnostics=(), disabled=True)`; injected registry preserved verbatim
module: src/folio/app.py

FolioApp.on_mount
req: R-PLGU-001, R-PLGU-002
in: None unused=None
out: None result
func: logs sanitized startup plugin summary when plugins are loaded, logs disabled notice when plugin_registry.disabled is True, emits each startup PluginDiagnostic with matching severity, and stays quiet on zero-plugin enabled startup
examples: (T-703) 0 plugins enabled and 0 diagnostics -> 0 plugin event_log entries; 1 plugin loaded plus 1 warning diag -> logs sanitized loaded summary and warning diag; disabled -> logs warning disabled notice
module: src/folio/app.py

FolioApp._log_plugin_diagnostic
req: R-PLGU-001, R-PLGU-004, R-PLGU-007
in: PluginDiagnostic diag, str context_key="", bool dedupe=False
out: None result
func: emits a defensively sanitized plugin diagnostic to EventLog with severity mapped from diag.severity and optional bounded deduplication key to prevent scroll spam
examples: (T-704) duplicate `(context_key, diag.plugin_id, diag.message)` with `dedupe=True` -> logged once; hostile escapes in `diag` stripped before EventLog
module: src/folio/app.py

FolioApp._active_plugin_target
req: R-PLGU-003, R-PLGU-004, R-PLGU-005, R-PLGU-007, R-PLGU-008, R-PLGU-009
in: None unused=None
out: tuple[str,bool,bool,float?,int?] target
func: resolves active highlighted target `(path, is_dir, is_link, modified, size)` across Dual Pane B, Miller Explorer, and Workbench Tree views without remote stat calls
examples: (T-705) Workbench file selected -> `(entry.path, False, entry.is_link, entry.modified, entry.size)`; Explorer folder selected -> `(path, True, is_link, modified, size)`; Pane B active file -> Pane B file tuple
module: src/folio/app.py

FolioApp._sync_active_plugin_match
req: R-PLGU-009
in: None unused=None
out: LoadedPlugin? matched
func: updates cached `_active_plugin_match` for the active target using a lightweight memo keyed by `(path, is_dir, is_link)` and `_probe_local_regular_file`, returning immediately when disabled or empty
examples: (T-722) Explorer 120x34 focus moves from `#explorer-center` dir to `#explorer-right` `.s19` file -> `_active_plugin_match` updates immediately from `None` to S19 plugin
module: src/folio/app.py

FolioApp._plugin_dossier_for_path
req: R-PLGU-003, R-PLGU-004
in: str path, float? modified, int? size, bool is_link=False, int width=40
out: tuple[DossierPluginResult?,LoadedPlugin?] resolved
func: enforces `_probe_local_regular_file` before invoking plugins; resolves first matching plugin, caches safe_render_dossier keyed by `(plugin_id, path, modified, size, width, palette_name)` on UI thread, logs deduplicated diagnostics, and returns `(result, matched_plugin)`
examples: (T-706) local regular `.s19` matching plugin returning Text -> `(DossierPluginResult(renderable=Text, ...), loaded)`; symlink or FIFO -> `(None, None)` with 0 plugin calls; plugin returning `None` -> `(DossierPluginResult(renderable=None, error=None), loaded)`
module: src/folio/app.py

FolioApp._refresh_pane_b_dossier
req: R-PLGU-003, R-PLGU-004
in: DossierInspector insp
out: None result
func: renders Dual Pane B file Dossier with plugin preview and matched plugin metadata when matched on a regular local non-denied file, falling back cleanly to built-in FilePreview on None or error
examples: (T-707) Pane B highlights local `.s19` matching plugin -> `insp.update_explorer_view` receives `plugin_dossier` and `plugin_match`; symlink or non-matching file -> built-in preview
module: src/folio/app.py

FolioApp._refresh_explorer_dossier
req: R-PLGU-003, R-PLGU-004
in: bool force=False
out: None result
func: preserves Match Dossier priority during active content search, includes palette_name and dossier_w in `_explorer_dossier_sig`, checks plugin cache and match before built-in `_preview_cache`, and dispatches Explorer preview worker on cache miss
examples: (T-708) `explorer_content_active=True` with hit -> renders built-in MATCH DOSSIER; palette switch invalidates sig and re-renders plugin preview with new palette tokens
module: src/folio/app.py

FolioApp._spawn_explorer_preview_worker
req: R-PLGU-003, R-PLGU-004
in: int gen, str path, bool is_dir, float? modified, int? size, bool is_link
out: None result
func: snapshots immutable `(pal_name, dict(self.pal), dossier_w, self.plugin_registry)` on UI thread, probes local regular file and runs safe_render_dossier off UI thread without mutating shared caches, falls back to read_file_preview on None/error, and posts ExplorerPreviewMessage carrying plugin_cache_key and diagnostics
examples: (T-709) Explorer `.s19` worker -> returns `plugin_dossier` and `plugin_cache_key` without writing `_plugin_dossier_cache` from worker thread; failing plugin -> falls back to `read_file_preview` and carries error diagnostic
module: src/folio/app.py

FolioApp.on_explorer_preview_message
req: R-PLGU-003, R-PLGU-004
in: ExplorerPreviewMessage message
out: None result
func: drops stale generation or Pane-B-active messages, writes `_plugin_dossier_cache` strictly on UI thread when `cache_key[5] == self.palette_name`, logs deduplicated plugin diagnostics, and updates DossierInspector with plugin_dossier and plugin_match or built-in preview fallback
examples: (T-710) fresh message matching current generation and palette -> caches and updates DossierInspector with plugin section; Pane B active or palette changed mid-flight -> stale message dropped without cache poisoning
module: src/folio/app.py

FolioApp.refresh_surfaces
req: R-PLGU-003, R-PLGU-004, R-PLGU-009
in: None unused=None
out: None result
func: updates Workbench DossierInspector with plugin preview or built-in fallback while preserving text and binary content-match excerpts and skipping denied/offline entries, refreshes KeyLegendBar with synced plugin match, and keeps TopBar exact two-chip layout untouched
examples: (T-711) Workbench regular local `.s19` outside content search -> Dossier shows plugin preview and KeyLegendBar includes `I Inspect`; binary content-match active -> built-in MATCH EVIDENCE preserved; `TopBar._action_spans` stays length 2
module: src/folio/app.py

FolioApp.refresh_key_legend
req: R-PLGU-009
in: None unused=None
out: None result
func: synchronizes `_active_plugin_match` via `_sync_active_plugin_match()` before refreshing KeyLegendBar so focus transitions in Explorer, Workbench, and Pane B always reflect current plugin match state
examples: (T-723) Explorer focus moves to `.s19` file in 120x34 -> `refresh_key_legend()` updates `_active_plugin_match` and KeyLegendBar immediately displays `I Inspect`
module: src/folio/app.py

FolioApp.action_cycle_palette
req: R-PLGU-003
in: None unused=None
out: None result
func: cycles host palette and resets `_explorer_dossier_sig` so cached Explorer and Workbench plugin previews immediately re-render with updated palette tokens
examples: (T-724) press `t` on matched Explorer `.s19` -> `_explorer_dossier_sig` cleared and plugin `render_dossier` invoked with new palette
module: src/folio/app.py

FolioApp.action_rescan
req: R-PLGU-003, R-PLGU-004, R-PLGU-009
in: bool force=False
out: None result
func: cancels in-flight Explorer preview workers and clears `_plugin_dossier_cache`, `_logged_plugin_diag_keys`, and `_active_plugin_match_memo` during rescan so stale pre-rescan worker results cannot repopulate caches
examples: (T-725) `action_rescan(force=True)` -> `_plugin_dossier_cache` emptied and `_explorer_preview_gen` incremented
module: src/folio/app.py

FolioApp.load_folder
req: R-PLGU-003
in: str path
out: None result
func: clears `_plugin_dossier_cache` and `_active_plugin_match_memo` alongside `_preview_cache` when loading a new root folder
examples: (T-726) loading new folder clears stale `_plugin_dossier_cache` entries from prior root
module: src/folio/app.py

FolioApp.action_plugin_inspect
req: R-PLGU-005, R-PLGU-006, R-PLGU-007
in: str? plugin_id=None, bool allow_input_focus=False
out: None result
func: suppresses action while `len(self.screen_stack) > 1` or ModalScreen active or (`not allow_input_focus` and Input focused); validates registry, local regular file via `_probe_local_regular_file`, and plugin match; runs safe_open_screen with read-only palette; pushes Screen inside Exception guard; safely inspects dismiss payload to trigger forced rescan on modification
examples: (T-712) tree focused on matching `.s19` -> pushes returned Screen and rescans on `dismiss(True)` or `dismiss({"modified": True})`; pushed plain plugin Screen -> pressing `I` suppressed; Input focused -> raw `I` suppressed while palette `allow_input_focus=True` launches; hostile dismiss dict or push crash isolated
module: src/folio/app.py

FolioCommands._items
req: R-PLGU-008
in: None unused=None
out: list[tuple[str,str,object]] items
func: exposes one sanitized `Inspect with <label> (I)` command per plugin matching the active local regular file (verified via `_probe_local_regular_file`) with `allow_input_focus=True` callback plus a general `Inspect selected file with plugin (I)` entry reflecting registry status
examples: (T-713) 2 plugins match active local regular `.s19` -> palette lists both sanitized `Inspect with <label> (I)` items plus general inspect item; symlink target -> 0 matching plugin entries
module: src/folio/app.py

FolioCommands.discover
req: R-PLGU-008
in: None unused=None
out: Hits hits
func: yields DiscoveryHit entries wrapping title in literal `Text(title)` with `text=title` and `help=textual_escape(help_text)` so hostile brackets in plugin labels or filenames never inject `@click` actions or raise MarkupError
examples: (T-727) label `"[bold][@click=app.quit]S19[/]"` and filename `"bad[/invalid].s19"` -> yields DiscoveryHit without MarkupError and zero click-action spans
module: src/folio/app.py

FolioCommands.search
req: R-PLGU-008
in: str query
out: Hits hits
func: yields Hit entries with `text=title` and `help=textual_escape(help_text)` preventing Rich/Textual markup parsing crashes or click injection in CommandPalette search results
examples: (T-728) query `"S19"` with filename `"bad[/invalid].s19"` -> yields Hit without MarkupError and zero injected action spans
module: src/folio/app.py

DossierInspector.update_view
req: R-PLGU-003, R-PLGU-004
in: Entry? entry, FilePreview? preview, DossierPluginResult? plugin_dossier=None, LoadedPlugin? plugin_match=None
out: None result
func: renders Workbench Dossier body with plugin preview section or matched inspect header above built-in preview and records clickable `[I] Inspect` chip span
examples: (T-714) `plugin_dossier` with renderable -> renders `PLUGIN · <label>` header, clickable `[I] Inspect` chip with meta marker, and sanitized `plugin_dossier.renderable`; `plugin_dossier=None` -> renders built-in FilePreview unchanged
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
func: computes true wrapped visual `line_y` via `out.wrap(...)` and cell-width clipped `(x0, x1)` via `cell_len`, attaches unforgeable `Style(..., meta={"folio_plugin_inspect": True})` to `[I] Inspect` chip, appends sanitized plugin Text when renderable is present, and returns True when plugin replaced built-in preview body
examples: (T-716) wrapped header at 106x24 or CJK filename/label -> visual `line_y` and `(x0, x1)` match real Textual `render_lines`, chip carries `folio_plugin_inspect` meta; `renderable=None, error=None` with `plugin_match` -> appends compact `[I] Inspect` bar and returns `False`
module: src/folio/widgets.py

DossierInspector.on_click
req: R-PLGU-005
in: Click event
out: None result
func: invokes `app.action_plugin_inspect()` when `_inspect_chip_span` is active and click matches either unforgeable `folio_plugin_inspect` style metadata or `#inspector-body` content offset inside `_inspect_chip_span`
examples: (T-717) click on scrolled, wrapped, or CJK `[I] Inspect` chip -> invokes `app.action_plugin_inspect()`; click outside chip -> no-op
module: src/folio/widgets.py

QuickDock.render
req: R-PLGU-009
in: None unused=None
out: Text rendered
func: renders a sanitized single-line plugin status (`PLG <n> · <labels>` or `PLG OFF`) gated strictly within `h` lines (including ultra-compact `h <= 7` with drives) keeping `_drive_spans` aligned, and adds 0 rows when zero plugins are loaded and enabled
examples: (T-718) 1 plugin `S19 Inspector` at height 24 -> line count `<= 24` and contains `PLG 1 · S19 Inspector`; height 7 with 2 drive rows -> line count `<= 7`; 0 plugins enabled -> identical line layout to v2.2.1 with no `PLG` line
module: src/folio/widgets.py

KeyLegendBar.render
req: R-PLGU-009
in: None unused=None
out: Text rendered
func: inserts `("I", "Inspect")` via `pairs.insert(-2, ...)` before `_pack_chips` in normal file-browsing modes only when `_active_plugin_match` is set, staying visible at 104, 120, and 145+ widths and keeping zero-plugin legend unchanged
examples: (T-719) active `.s19` matches loaded plugin at widths 104, 120, and 145 -> legend contains `I Inspect` within width; non-matching file or 0 plugins -> `I Inspect` omitted
module: src/folio/widgets.py

KEYMAP_SECTIONS
req: R-PLGU-010
in: None unused=None
out: tuple sections
func: includes `("I", "Inspect file with loaded plugin", "plugin_inspect")` in QUICK ACTIONS & TOOLS mapped to live `FolioApp.action_plugin_inspect` without exceeding two-column HelpModal height
examples: (T-720) `"plugin_inspect"` resolves to `FolioApp.action_plugin_inspect` and renders in HelpModal at 120x34 and 80x24
module: src/folio/op_modals.py
