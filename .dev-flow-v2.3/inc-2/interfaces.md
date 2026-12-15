# Frozen Interfaces — folio v2.3 inc-2 (UI Plugin Integration)

Single source of truth for `inc-2` implementation (disjoint file ownership across 3 source files: `src/folio/app.py`, `src/folio/widgets.py`, `src/folio/op_modals.py`) and independent blind tests (`tests/test_v23_inc2_plugins_ui.py`).

## File Ownership (E4 Parallel Workers)

- **Worker A (`app-shell`):** `src/folio/app.py`
- **Worker B (`widgets-help`):** `src/folio/widgets.py`, `src/folio/op_modals.py`
- **Worker C (`blind-tester`):** `tests/test_v23_inc2_plugins_ui.py`, `.dev-flow-v2.3/inc-2/02-test-cases-ui.md`, `.dev-flow-v2.3/inc-2/suite.json`
- **Read-only (`inc-1`, frozen):** `src/folio/plugins.py` (DO NOT modify in `inc-2`)

## CLI & `FolioApp` Public Constructor / State Contract (`src/folio/app.py`)

```python
# main(argv: list[str] | None = None) -> None:
# Adds CLI flag:
#   parser.add_argument("--no-plugins", action="store_true", help="Disable external folio.plugins discovery")
# Passes no_plugins=args.no_plugins to FolioApp(...).

class FolioApp(App[None]):
    # Added to BINDINGS:
    #   Binding("I", "plugin_inspect", "Inspect", show=False)

    def __init__(
        self,
        initial_path: str | Path | None = None,
        *,
        empty: bool = False,
        palette_name: str | None = None,
        bar_form: str | None = None,
        bookmarks_path: str | Path | None = None,
        tools_path: str | Path | None = None,
        ready_file: str = "",
        cd_file: str | Path | None = None,
        explore: bool = False,
        layout_mode: str | None = None,
        fs_watch_enabled: bool = True,
        no_plugins: bool = False,
        plugin_registry: PluginRegistry | None = None,
    ) -> None: ...
```

Attributes pinned on `FolioApp`:
- `self.no_plugins: bool` — `bool(no_plugins)`
- `self.plugin_registry: PluginRegistry` — `plugin_registry` if explicitly passed, else `discover_plugins(cli_no_plugins=bool(no_plugins))`
- `self._active_plugin_match: LoadedPlugin | None` — cached match for currently highlighted regular local file (`None` when disabled, empty, dir, symlink, remote, or unmatched), read by `KeyLegendBar.render()` without triggering file I/O.
- `self._plugin_dossier_cache: dict[tuple[str, str, float | None, int | None, int, str], DossierPluginResult]` — bounded to `<= 64` entries, cleared on `action_rescan(force=True)`.
- `self._logged_plugin_diag_keys: set[tuple[str, str | None, str]]` — bounded deduplication set (`<= 256` entries, cleared on `action_rescan(force=True)`) so scrolling/refreshing never floods `EventLog`.

## `ExplorerPreviewMessage` Extension (`src/folio/app.py`)

```python
class ExplorerPreviewMessage(Message):
    def __init__(
        self,
        generation: int,
        path: str,
        preview: FilePreview | None,
        listing: DirListing | None,
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
        plugin_diagnostics: tuple[PluginDiagnostic, ...] = (),
    ) -> None: ...
```

## Action & Method Contracts (`src/folio/app.py`)

- `FolioApp.on_mount()`:
  - If `self.plugin_registry.disabled`: logs `"Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)"` with `severity="warning"`.
  - Else if `self.plugin_registry.plugins`: logs `f"Plugins loaded ({len(self.plugin_registry.plugins)}): {', '.join(p.label for p in self.plugin_registry.plugins)}"` with `severity="information"`.
  - For every `diag` in `self.plugin_registry.diagnostics`: logs via `self._log_plugin_diagnostic(diag, dedupe=False)`.
  - If `not self.plugin_registry.disabled` and `not self.plugin_registry.plugins` and `not self.plugin_registry.diagnostics`: emits **0** plugin log entries (preserves zero-plugin startup quietness).
- `FolioApp._log_plugin_diagnostic(diag: PluginDiagnostic, *, context_key: str = "", dedupe: bool = False) -> None`:
  - Message format: `f"Plugin [{diag.plugin_id or diag.entry_point}]: {diag.message}"` (already sanitized by `folio.plugins`, passed through `self.log_event(..., severity=diag.severity)`).
  - When `dedupe=True`, skips duplicate `(context_key, diag.plugin_id or diag.entry_point, diag.message)` keys already in `self._logged_plugin_diag_keys`.
- `FolioApp._active_plugin_target() -> tuple[str, bool, bool, float | None, int | None]`:
  - Returns `(path, is_dir, is_link, modified, size)` from Dual Pane B (when `_is_pane_b_active()`), Explorer (`_resolve_explorer_dossier_target()` when `view_mode == "explorer"`), or Workbench (`selected_entry()`). Returns `("", True, False, None, None)` when nothing is selected.
- `FolioApp._plugin_dossier_for_path(path: str, modified: float | None, size: int | None, *, is_link: bool = False, width: int = 40) -> tuple[DossierPluginResult | None, LoadedPlugin | None]`:
  - Returns `(None, None)` immediately (with 0 plugin calls) if `self.plugin_registry.disabled`, `not self.plugin_registry.plugins`, `not path`, `is_link`, or `is_network_path(path)`.
  - Calls `self.plugin_registry.match_for_path(path)`, logs any matcher diagnostics with `dedupe=True`.
  - If no match, returns `(None, None)`.
  - Checks `self._plugin_dossier_cache[(loaded.id, path, modified, size, clamped_w, self.palette_name)]`; on miss invokes `safe_render_dossier(loaded, path, clamped_w, self.pal)`, caches it, and logs `res.error` (if any) with `dedupe=True`.
  - Returns `(res, loaded)`.
- `FolioApp.action_plugin_inspect(self, plugin_id: str | None = None) -> None`:
  - Guard 1: `if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input): return` (silent suppression per `R-PLGU-006`).
  - Guard 2: If `self.plugin_registry.disabled`: `self.log_event("Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)", severity="warning")`; return.
  - Guard 3: If `not self.plugin_registry.plugins`: `self.log_event("No plugins installed (entry-point group: folio.plugins)", severity="information")`; return.
  - Guard 4: Resolve `path, is_dir, is_link, _mod, _sz = self._active_plugin_target()`.
    - If `not path or is_dir`: `self.log_event("Select a local file to inspect with a plugin", severity="warning")`; return.
    - If `is_link`: `self.log_event("Plugin inspect skipped on symbolic link", severity="warning")`; return.
    - If `is_network_path(path)`: `self.log_event("Plugin inspect skipped on remote network path", severity="warning")`; return.
  - Guard 5: Select plugin:
    - If `plugin_id is not None`: `loaded = self.plugin_registry.get(plugin_id)`. If `loaded is None`: log warning and return.
    - Else: `loaded, match_diags = self.plugin_registry.match_for_path(path)`; log each `match_diags` (`dedupe=False`). If `loaded is None`: `self.log_event(f"No installed plugin handles {os.path.basename(path)}", severity="information")`; return.
  - Launch: `res = safe_open_screen(loaded, path, self.pal)`.
    - If `res.error is not None`: `self._log_plugin_diagnostic(res.error, dedupe=False)`; return.
    - If `res.screen is None`: return cleanly.
    - Define callback:
      ```python
      def _on_plugin_screen_done(result: object) -> None:
          if result is True or (isinstance(result, dict) and bool(result.get("modified"))):
              self.log_event(f"{loaded.label} finished with changes · rescanning")
              self.action_rescan(force=True)
      ```
    - Wrap `self.push_screen(res.screen, _on_plugin_screen_done)` in `try / except Exception as exc`: on failure, log sanitized `error` diagnostic via `self._log_plugin_diagnostic(...)` without crashing!
- `FolioCommands._items()`:
  - When `not app.plugin_registry.disabled` and `app.plugin_registry.plugins`:
    - Resolve active target; if `path and not is_dir and not is_link and not is_network_path(path)`:
      - `matches, _ = app.plugin_registry.match_all_for_path(path)`
      - For each `loaded` in `matches`, include:
        `(f"Inspect with {loaded.label} (I)", f"Plugin {loaded.id} · {os.path.basename(path)}", lambda pid=loaded.id: app.action_plugin_inspect(plugin_id=pid))`
  - Always include general entry:
    `("Inspect selected file with plugin (I)", <status help text>, app.action_plugin_inspect)`
    where `<status help text>` reflects `"Disabled (--no-plugins)"`, `"No plugins loaded (folio.plugins)"`, or `f"{n} plugin(s) loaded: ..."`.

## Widget Contracts (`src/folio/widgets.py`)

### `DossierInspector`
- `self._inspect_chip_span: tuple[int, int, int] | None = None` — `(line_y, x0, x1)` content coordinates inside `#inspector-body` where `[I] Inspect` is rendered (`None` when not shown).
- `update_view(self, entry: Entry | None, preview: FilePreview | None, *, plugin_dossier: DossierPluginResult | None = None, plugin_match: LoadedPlugin | None = None) -> None`
- `update_explorer_view(self, ..., plugin_dossier: DossierPluginResult | None = None, plugin_match: LoadedPlugin | None = None) -> None`
- `_append_plugin_dossier(self, out: Text, plugin_dossier: DossierPluginResult | None, plugin_match: LoadedPlugin | None, w: int, pal: dict[str, str]) -> bool`:
  - Resets `self._inspect_chip_span = None` before building each view (`_build_text` / `_build_explorer_text`).
  - If `plugin_dossier is not None and plugin_dossier.renderable is not None`:
    - Computes current `line_y = out.plain.count("\n")`.
    - Builds single header line: `PLUGIN · <clipped label>` + spacer + `[I] Inspect` chip; records `self._inspect_chip_span = (line_y, chip_x0, chip_x1)`.
    - Appends `plugin_dossier.renderable` (already sanitized `Text`) + trailing newline if needed.
    - Returns `True` (caller skips `_append_preview_body`).
  - Else if `plugin_match is not None and (plugin_dossier is None or plugin_dossier.error is None)`:
    - Computes current `line_y = out.plain.count("\n")`.
    - Renders compact 1-line bar: `[I] Inspect` chip + ` · <clipped plugin_match.label>` recording `self._inspect_chip_span = (line_y, chip_x0, chip_x1)`, followed by `\n`.
    - Returns `False` (caller renders built-in `_append_preview_body` underneath).
  - Else:
    - Returns `False` (built-in preview renders untouched, e.g., when `plugin_dossier.error` is present or no plugin matched).
- `on_click(self, event: events.Click) -> None`:
  - Reads `span = self._inspect_chip_span`; if `span is None`: return.
  - Resolves click coordinates relative to `#inspector-body` via `event.get_content_offset(body)`.
  - If `off is not None and off.y == line_y and x0 <= off.x < x1`: invokes `self.app.action_plugin_inspect()`.

### `QuickDock`
- Reads `reg = getattr(app, "plugin_registry", None)`.
- Computes `plugin_line_text: str | None`:
  - If `reg is not None and reg.disabled`: `"PLG OFF (--no-plugins)"`
  - Else if `reg is not None and reg.plugins`: `f"PLG {len(reg.plugins)} · {', '.join(p.label for p in reg.plugins)}"`
  - Else: `None` (0 extra lines reserved, 100% identical to v2.2.1!)
- Reserves `plugin_reserve = 1 if plugin_line_text else 0` from `upper_budget` (`upper_budget = max(4, h - drives_reserve - plugin_reserve)`), and renders the clipped single-line status (`clip(plugin_line_text, w).rstrip()`) strictly inside `h` lines (above the `DRIVES` strip if space permits) so `QuickDock` NEVER exceeds `h` lines.

### `KeyLegendBar`
- Reads `matched = getattr(app, "_active_plugin_match", None)`.
- In normal (non-Bash, non-Visual, non-Marked, non-Filter, non-Dock, non-Places-rail) file-browsing modes, if `matched is not None`, includes `("I", "Inspect")` in the normal chip list BEFORE `_pack_chips(..., content_w)` so it never overflows narrow widths and stays omitted when `matched is None`.

### `TopBar` Invariant
- `TopBar` is NOT modified; `TopBar._action_spans` remains strictly `len == 2` (`new_folder`, `refresh`) at `w >= 96` and `()` below `w < 96`.

## Keymap Modal Contract (`src/folio/op_modals.py`)

- Append `("I", "Inspect file with loaded plugin", "plugin_inspect")` to `"QUICK ACTIONS & TOOLS"` in `KEYMAP_SECTIONS`.
- Right column remains 28 lines (`<=` left column's 31 lines), preserving 2-column 120x34 and 1-column 80x24 rendering without clipping.
