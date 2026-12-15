# Frozen Interfaces — folio v2.3 inc-2 (UI Plugin Integration)

Single source of truth for `inc-2` implementation (disjoint file ownership across 3 source files: `src/folio/app.py`, `src/folio/widgets.py`, `src/folio/op_modals.py`) and independent blind tests (`tests/test_v23_inc2_plugins_ui.py`). Updated per E3 design & security review rulings (`F-1`..`F-7`).

## File Ownership (E4 Parallel Workers)

- **Worker A (`app-shell`):** `src/folio/app.py`
- **Worker B (`widgets-help`):** `src/folio/widgets.py`, `src/folio/op_modals.py`
- **Worker C (`blind-tester`):** `tests/test_v23_inc2_plugins_ui.py`, `.dev-flow-v2.3/inc-2/02-test-cases-ui.md`, `.dev-flow-v2.3/inc-2/suite.json`
- **Read-only (`inc-1`, frozen):** `src/folio/plugins.py` (DO NOT modify in `inc-2`)

## Local Regular-File Guard Helper (`src/folio/app.py`, F-2)

```python
def _probe_local_regular_file(
    path: str,
    *,
    is_dir: bool = False,
    is_link: bool = False,
) -> Literal["ok", "empty", "dir", "link", "remote", "nonregular"]:
    """Validate path before any plugin hook without ever stating remote network paths.

    Evaluation order (strict):
    1. Empty/whitespace/NUL (`not path or not is_valid_path_input(path)`) -> "empty"
    2. Remote check FIRST (`is_network_path(path)`) -> "remote" (ZERO os.lstat I/O!)
    3. Cached `is_link` -> "link"
    4. Cached `is_dir` -> "dir"
    5. Local `os.path.islink(native)` or `os.lstat(native)` (catching OSError -> "nonregular"):
       - `stat.S_ISLNK(st.st_mode)` or `os.path.islink(native)` -> "link"
       - `stat.S_ISDIR(st.st_mode)` -> "dir"
       - `not stat.S_ISREG(st.st_mode)` (FIFO, socket, block/char device) -> "nonregular"
       - else -> "ok"
    """
```

## CLI & `FolioApp` Public Constructor / State Contract (`src/folio/app.py`)

```python
def main(argv: list[str] | None = None) -> None:
    # Adds CLI flag:
    #   parser.add_argument("--no-plugins", action="store_true", help="Disable external folio.plugins discovery")
    # Parses `parser.parse_args(argv)` (compatible with 0-arg console script `folio = "folio.app:main"`).
    # Passes `no_plugins=args.no_plugins` to `FolioApp(...)`.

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
- `self._active_plugin_match: LoadedPlugin | None` — cached match for currently highlighted regular local file (`None` when disabled, empty, dir, symlink, non-regular, remote, or unmatched), synchronized on UI thread by `_sync_active_plugin_match()` and read purely by `KeyLegendBar.render()`.
- `self._active_plugin_match_memo: tuple[tuple[str, bool, bool], LoadedPlugin | None] | None` — lightweight 1-entry memo so repeated `refresh_key_legend()` calls on the same selection avoid redundant `lstat`/`matches()` calls; cleared on `action_rescan` and `load_folder`.
- `self._plugin_dossier_cache: dict[tuple[str, str, float | None, int | None, int, str], DossierPluginResult]` — bounded to `<= 64` entries; mutated **ONLY on the UI thread**; cleared on `action_rescan` and `load_folder`.
- `self._logged_plugin_diag_keys: set[tuple[str, str | None, str]]` — bounded deduplication set (`<= 256` entries); mutated **ONLY on the UI thread**; cleared on `action_rescan`.

## `ExplorerPreviewMessage` Extension (`src/folio/app.py`, F-3)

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
        plugin_cache_key: tuple[str, str, float | None, int | None, int, str] | None = None,
    ) -> None: ...
```

## Action, Concurrency & Security Contracts (`src/folio/app.py`)

- **Defense-in-depth sanitization (`F-7`):** Every plugin label, plugin id, entry-point name, diagnostic message, and untrusted file basename displayed in `EventLog`, `FolioCommands`, `DossierInspector`, or `QuickDock` passes through `sanitize_plugin_text(...)`.
- **`FolioApp.on_mount()`:**
  - If `self.plugin_registry.disabled`: logs `"Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)"` with `severity="warning"`.
  - Else if `self.plugin_registry.plugins`: logs sanitized `f"Plugins loaded ({len(self.plugin_registry.plugins)}): {', '.join(sanitize_plugin_text(p.label, max_len=MAX_PLUGIN_LABEL_LEN) for p in self.plugin_registry.plugins)}"` with `severity="information"`.
  - For every `diag` in `self.plugin_registry.diagnostics`: logs via `self._log_plugin_diagnostic(diag, dedupe=False)`.
  - If `not self.plugin_registry.disabled` and `not self.plugin_registry.plugins` and `not self.plugin_registry.diagnostics`: emits **0** plugin log entries (preserves zero-plugin startup quietness).
- **`FolioApp._log_plugin_diagnostic(diag, *, context_key="", dedupe=False)`:**
  - Sanitizes `who = sanitize_plugin_text(diag.plugin_id or diag.entry_point, max_len=MAX_PLUGIN_LABEL_LEN)` and `msg = sanitize_plugin_text(diag.message, max_len=MAX_PLUGIN_DIAG_LEN)`.
  - Emits `f"Plugin [{who}]: {msg}"` to `self.log_event(..., severity=diag.severity)`.
  - Deduplicates on `(context_key, who, msg)` inside `self._logged_plugin_diag_keys` when `dedupe=True`.
- **`FolioApp._active_plugin_target()`:**
  - Returns `(path, is_dir, is_link, modified, size)` from Dual Pane B (when `_is_pane_b_active()`), Explorer (`_resolve_explorer_dossier_target()` when `view_mode == "explorer"`), or Workbench (`selected_entry()`). Returns `("", True, False, None, None)` when nothing is selected.
- **`FolioApp._sync_active_plugin_match()` (`F-6`):**
  - Invoked from `refresh_key_legend()` BEFORE `KeyLegendBar.refresh()`.
  - Fast-path returns `None` if `self.plugin_registry.disabled` or `not self.plugin_registry.plugins`.
  - Resolves `path, is_dir, is_link, _m, _s = self._active_plugin_target()`.
  - Checks 1-entry memo `(path, is_dir, is_link)`; on miss runs `_probe_local_regular_file(path, is_dir=is_dir, is_link=is_link)` and, only if `"ok"`, runs `self.plugin_registry.match_for_path(path)` (logging matcher diagnostics with `dedupe=True`). Stores result in `self._active_plugin_match` and `self._active_plugin_match_memo`.
- **`FolioApp._dossier_plugin_width()`:**
  - Computes `max(MIN_DOSSIER_WIDTH, (insp.size.width - 2) if insp.size.width > 2 else 40)` safely inside `try/except Exception`.
- **`FolioApp._plugin_dossier_for_path(path, modified, size, *, is_link=False, width=40)` (`F-2`, `F-3`):**
  - Returns `(None, None)` immediately (0 plugin calls) if `self.plugin_registry.disabled`, `not self.plugin_registry.plugins`, or `_probe_local_regular_file(path, is_dir=False, is_link=is_link) != "ok"`.
  - Resolves `loaded, match_diags = self.plugin_registry.match_for_path(path)`; logs `match_diags` with `dedupe=True`. If `loaded is None`: returns `(None, None)`.
  - Computes `clamped_w = max(MIN_DOSSIER_WIDTH, width)` and `ckey = (loaded.id, path, modified, size, clamped_w, self.palette_name)`.
  - Returns cached result on hit; on miss calls `safe_render_dossier(loaded, path, clamped_w, self.pal)`, stores in bounded `self._plugin_dossier_cache` (`<= 64` entries), logs `res.error` if present (`dedupe=True`), and returns `(res, loaded)`.
- **Explorer Worker Thread-Safety & Cache Coherency (`F-3`):**
  - `_explorer_dossier_sig` includes `self.palette_name` and `dossier_w`.
  - `_refresh_explorer_dossier` checks plugin cache / match BEFORE built-in `_preview_cache` when plugins are enabled and non-empty so built-in `_preview_cache` never shadows plugins or drops `[I] Inspect` on `render_dossier -> None`.
  - `_spawn_explorer_preview_worker` snapshots immutable `(pal_name, dict(self.pal), dossier_w, self.plugin_registry)` on the UI thread BEFORE starting the thread. The worker thread NEVER reads `self.pal`/`self.palette_name` and NEVER writes `_plugin_dossier_cache` or `_logged_plugin_diag_keys`. It runs `_probe_local_regular_file`, `match_for_path`, and `safe_render_dossier`; if `renderable is None`, falls back to `read_file_preview(...)` in the same worker thread; posts `ExplorerPreviewMessage(..., plugin_dossier=..., plugin_match=..., plugin_diagnostics=..., plugin_cache_key=...)`.
  - `on_explorer_preview_message` checks `message.generation == self._explorer_preview_gen`, `self.view_mode == "explorer" and self.is_big_screen`, and `not self._is_pane_b_active()`. Writes `self._plugin_dossier_cache[ckey] = message.plugin_dossier` ONLY on the UI thread AND ONLY when `ckey[5] == self.palette_name`. Logs deduplicated `message.plugin_diagnostics` and `plugin_dossier.error` on UI thread.
  - `action_cycle_palette()` resets `self._explorer_dossier_sig = None` before calling `refresh_surfaces()`.
  - `action_rescan()` calls `self._cancel_explorer_preview()` and clears `self._plugin_dossier_cache`, `self._logged_plugin_diag_keys`, and `self._active_plugin_match_memo`.
  - `load_folder()` clears `self._plugin_dossier_cache` and `self._active_plugin_match_memo` alongside `self._preview_cache`.
- **Workbench Content-Match & Denied/Offline Priority (`F-3`):**
  - In Workbench `refresh_surfaces()`, suppress plugin Dossier whenever `cur.state in {"denied", "offline"}` OR `(self.content_search_active and fmatch is not None and fmatch.excerpts)` (covering both text and binary matches where `line_no == 0`).
- **`FolioApp.action_plugin_inspect(self, plugin_id: str | None = None, *, allow_input_focus: bool = False) -> None` (`F-2`, `F-4`, `F-7`):**
  - Guard 1 (silent suppression per `R-PLGU-006`):
    - `if len(self.screen_stack) > 1 or isinstance(self.screen, ModalScreen): return`
    - `if not allow_input_focus and isinstance(self.focused, Input): return`
  - Guard 2: If `self.plugin_registry.disabled`: `self.log_event("Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)", severity="warning")`; return.
  - Guard 3: If `not self.plugin_registry.plugins`: `self.log_event("No plugins installed (entry-point group: folio.plugins)", severity="information")`; return.
  - Guard 4: Resolve `path, is_dir, is_link, _mod, _sz = self._active_plugin_target()`, then `status = _probe_local_regular_file(path, is_dir=is_dir, is_link=is_link)`:
    - `"empty"` or `"dir"` -> `self.log_event("Select a local file to inspect with a plugin", severity="warning")`; return.
    - `"link"` -> `self.log_event("Plugin inspect skipped on symbolic link", severity="warning")`; return.
    - `"remote"` -> `self.log_event("Plugin inspect skipped on remote network path", severity="warning")`; return.
    - `"nonregular"` -> `self.log_event("Plugin inspect skipped on non-regular or inaccessible file", severity="warning")`; return.
  - Guard 5: Select plugin:
    - If `plugin_id is not None`: `loaded = self.plugin_registry.get(plugin_id)`. If `loaded is None`: log sanitized warning and return.
    - Else: `loaded, match_diags = self.plugin_registry.match_for_path(path)`; log each `match_diags` (`dedupe=False`). If `loaded is None`: `clean_base = sanitize_plugin_text(os.path.basename(path), max_len=80)`; `self.log_event(f"No installed plugin handles {clean_base}", severity="information")`; return.
  - Launch: `res = safe_open_screen(loaded, path, self.pal)`:
    - If `res.error is not None`: `self._log_plugin_diagnostic(res.error, dedupe=False)`; return.
    - If `res.screen is None`: return cleanly.
    - Guarded dismiss callback (`F-4`):
      ```python
      def _on_plugin_screen_done(result: object) -> None:
          try:
              modified = result is True or (
                  isinstance(result, Mapping) and result.get("modified") is True
              )
          except Exception:
              modified = False
          if modified:
              clean_lbl = sanitize_plugin_text(loaded.label, max_len=MAX_PLUGIN_LABEL_LEN)
              self.log_event(f"{clean_lbl} finished with changes · rescanning")
              self.action_rescan(force=True)
      ```
    - Wrap `self.push_screen(res.screen, _on_plugin_screen_done)` in `try / except Exception as exc`: on failure, log sanitized `PluginDiagnostic(entry_point=loaded.entry_point, plugin_id=loaded.id, severity="error", message=sanitize_plugin_text(f"push_screen() failed: {type(exc).__name__}: {exc}"))` via `self._log_plugin_diagnostic(..., dedupe=False)`.
- **`FolioCommands._items()`, `discover()`, `search()` (`F-1`, `F-2`, `F-4`):**
  - When `not app.plugin_registry.disabled` and `app.plugin_registry.plugins`:
    - Resolve active target; ONLY if `_probe_local_regular_file(path, is_dir=is_dir, is_link=is_link) == "ok"`:
      - `matches, _ = app.plugin_registry.match_all_for_path(path)`
      - `clean_base = sanitize_plugin_text(os.path.basename(path), max_len=80)`
      - For each `loaded` in `matches`:
        - `clean_lbl = sanitize_plugin_text(loaded.label, max_len=MAX_PLUGIN_LABEL_LEN)`
        - `(f"Inspect with {clean_lbl} (I)", f"Plugin {loaded.id} · {clean_base}", lambda pid=loaded.id: app.action_plugin_inspect(plugin_id=pid, allow_input_focus=True))`
  - Always include general entry:
    - `("Inspect selected file with plugin (I)", <sanitized status help text>, lambda: app.action_plugin_inspect(allow_input_focus=True))`
  - **`FolioCommands.discover()`:** yields `DiscoveryHit(Text(title), cb, text=title, help=textual_escape(help_text))`
  - **`FolioCommands.search()`:** yields `Hit(score, matcher.highlight(title), cb, text=title, help=textual_escape(help_text))`

## Widget Contracts (`src/folio/widgets.py`)

### `DossierInspector` (`F-5`, `F-7`)
- `self._inspect_chip_span: tuple[int, int, int] | None = None` — `(visual_line_y, cell_x0, cell_x1)` inside `#inspector-body` where `[I] Inspect` is rendered (`None` when not shown).
- `update_view(self, entry: Entry | None, preview: FilePreview | None, *, plugin_dossier: DossierPluginResult | None = None, plugin_match: LoadedPlugin | None = None) -> None`
- `update_explorer_view(self, ..., plugin_dossier: DossierPluginResult | None = None, plugin_match: LoadedPlugin | None = None) -> None`
- `_append_plugin_dossier(self, out: Text, plugin_dossier: DossierPluginResult | None, plugin_match: LoadedPlugin | None, w: int, pal: dict[str, str]) -> bool`:
  - Uses `wrap_w = max(20, (body.content_size.width if body_size > 0 else w))` and `visual_y = len(out.wrap(Console(width=wrap_w, height=1, _environ={}), wrap_w))` (exact visual line count matching Textual `body.render_lines` even when headers wrap or contain CJK characters!).
  - Cell-width clips sanitized label via `cell_len` so header line NEVER exceeds `wrap_w` cells.
  - Chip style carries unforgeable `Style(color=str(pal["ground"]), bgcolor=str(pal["accent"]), bold=True, meta={"folio_plugin_inspect": True})` (unforgeable by plugins because `inc-1` strips all `Style.meta`).
  - Records `self._inspect_chip_span = (visual_y, chip_x0, chip_x1)` computed in cell width (`cell_len`).
  - If `plugin_dossier is not None and plugin_dossier.renderable is not None`: appends header line, appends `plugin_dossier.renderable` + trailing newline if needed, returns `True`.
  - Else if `plugin_match is not None and (plugin_dossier is None or plugin_dossier.error is None)`: appends compact 1-line `[I] Inspect · <sanitized clipped label>` bar recording `_inspect_chip_span`, returns `False` so built-in preview renders below.
  - Else: returns `False`.
- `on_click(self, event: events.Click) -> None`:
  - If `self._inspect_chip_span is None`: return.
  - `meta_hit = bool(event.style is not None and event.style.meta.get("folio_plugin_inspect") is True)`
  - `off = event.get_content_offset(body)` -> `coord_hit = bool(off is not None and off.y == line_y and x0 <= off.x < x1)`
  - If `meta_hit or coord_hit`: invokes `self.app.action_plugin_inspect()`.

### `QuickDock` (`F-7`)
- Computes `plugin_line_text: str | None`:
  - If `reg is not None and reg.disabled`: `"PLG OFF (--no-plugins)"`
  - Else if `reg is not None and reg.plugins`: sanitized `f"PLG {len(reg.plugins)} · {', '.join(sanitize_plugin_text(p.label, max_len=MAX_PLUGIN_LABEL_LEN) for p in reg.plugins)}"`
  - Else: `None` (0 extra lines reserved, 100% identical to v2.2.1!).
- Reserves `plugin_reserve = 1 if plugin_line_text else 0` from `upper_budget`.
- Renders the clipped single-line status ONLY when `line_y + 1 + ((1 + len(drive_rows)) if drive_rows else 0) <= h` (guaranteeing `<= h` total lines even at ultra-compact `h <= 7`!), increments `line_y` cleanly before `DRIVES` so `_drive_spans` stay aligned, and omits trailing `\n` when `PLG` is the final line.

### `KeyLegendBar` (`F-6`)
- Reads `matched = getattr(app, "_active_plugin_match", None)` (pure read, zero I/O).
- In normal file-browsing modes (Explorer and Workbench, non-Bash/Visual/Marked/Filter/Dock/Places-rail), if `matched is not None`, inserts `("I", "Inspect")` via `pairs.insert(-2, ("I", "Inspect"))` BEFORE `_pack_chips(pairs, content_w)` so it stays reliably visible at widths 104, 120, and 145+ without overflowing.

### `TopBar` Invariant
- `TopBar` is NOT modified; `TopBar._action_spans` remains strictly `len == 2` (`new_folder`, `refresh`) at `w >= 96` and `()` below `w < 96`.

## Keymap Modal Contract (`src/folio/op_modals.py`)

- Append `("I", "Inspect file with loaded plugin", "plugin_inspect")` to `"QUICK ACTIONS & TOOLS"` in `KEYMAP_SECTIONS`.
- Right column remains 28 lines (`<=` left column's 31 lines), preserving 2-column 120x34 and 1-column 80x24 rendering without clipping.
