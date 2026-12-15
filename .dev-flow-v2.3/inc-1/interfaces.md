# Frozen Interfaces — folio v2.3 inc-1 (`src/folio/plugins.py`)

Single source of truth for `inc-1` implementation, `inc-1` blind tests, `inc-2` UI integration, and Phase 2 `s19_app.folio_plugin`.

## Constants

```python
PLUGIN_API_VERSION: int = 1
PLUGIN_ENTRY_POINT_GROUP: str = "folio.plugins"
PLUGIN_DISABLE_ENV: str = "FOLIO_NO_PLUGINS"
PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
MAX_PLUGIN_LABEL_LEN: int = 40
MAX_PLUGIN_DIAG_LEN: int = 200
MAX_PLUGIN_EXTENSIONS: int = 16
MAX_PLUGIN_EXT_LEN: int = 16
MIN_DOSSIER_WIDTH: int = 20
DEFAULT_DOSSIER_MAX_LINES: int = 40
```

## Protocol (`FolioPlugin`)

```python
@runtime_checkable
class FolioPlugin(Protocol):
    id: str
    label: str
    api_version: int

    def matches(self, path: Path) -> bool: ...
    def render_dossier(
        self,
        path: Path,
        width: int,
        pal: Mapping[str, str],
    ) -> RenderableType | None: ...
    def open_screen(
        self,
        path: Path,
        pal: Mapping[str, str],
    ) -> Screen[Any] | None: ...
```

Optional attribute on plugin instances: `extensions: Iterable[str]` (defaults to `()`).

## Data Records (all `@dataclass(frozen=True, slots=True)`)

```python
@dataclass(frozen=True, slots=True)
class PluginDiagnostic:
    entry_point: str
    plugin_id: str | None
    severity: Literal["warning", "error"]
    message: str

@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    id: str
    label: str
    api_version: int
    extensions: tuple[str, ...]
    entry_point: str
    plugin: FolioPlugin

@dataclass(frozen=True, slots=True)
class DossierPluginResult:
    renderable: RenderableType | None
    plugin_id: str
    label: str
    error: PluginDiagnostic | None = None

@dataclass(frozen=True, slots=True)
class ScreenPluginResult:
    screen: Screen[Any] | None
    plugin_id: str
    label: str
    error: PluginDiagnostic | None = None

@dataclass(frozen=True, slots=True)
class PluginRegistry:
    plugins: tuple[LoadedPlugin, ...] = ()
    diagnostics: tuple[PluginDiagnostic, ...] = ()
    disabled: bool = False

    def get(self, plugin_id: str) -> LoadedPlugin | None: ...
    def match_for_path(
        self,
        path: str | Path,
        *,
        allow_remote: bool = False,
    ) -> tuple[LoadedPlugin | None, tuple[PluginDiagnostic, ...]]: ...
    def match_all_for_path(
        self,
        path: str | Path,
        *,
        allow_remote: bool = False,
    ) -> tuple[tuple[LoadedPlugin, ...], tuple[PluginDiagnostic, ...]]: ...
```

## Functions

```python
def sanitize_plugin_text(raw: object, *, max_len: int = MAX_PLUGIN_DIAG_LEN) -> str: ...
def normalize_plugin_extensions(raw_extensions: Iterable[object] | None) -> tuple[str, ...]: ...
def is_plugins_disabled(
    *,
    env: Mapping[str, str] | None = None,
    cli_no_plugins: bool = False,
) -> bool: ...
def validate_plugin_object(
    candidate: object,
    entry_point_name: str,
) -> tuple[LoadedPlugin | None, PluginDiagnostic | None]: ...
def discover_plugins(
    *,
    group: str = PLUGIN_ENTRY_POINT_GROUP,
    env: Mapping[str, str] | None = None,
    cli_no_plugins: bool = False,
    entry_points_fn: Callable[..., Iterable[Any]] | None = None,
) -> PluginRegistry: ...
def safe_render_dossier(
    loaded: LoadedPlugin,
    path: str | Path,
    width: int,
    pal: Mapping[str, str],
    *,
    max_lines: int = DEFAULT_DOSSIER_MAX_LINES,
    allow_remote: bool = False,
) -> DossierPluginResult: ...
def safe_open_screen(
    loaded: LoadedPlugin,
    path: str | Path,
    pal: Mapping[str, str],
    *,
    allow_remote: bool = False,
) -> ScreenPluginResult: ...
```

## Key Invariants

1. `discover_plugins()` NEVER catches `KeyboardInterrupt` or `SystemExit`; catches `Exception` only.
2. When `is_plugins_disabled()` is True, `entry_points_fn` is NOT called (`0` calls) and `PluginRegistry(plugins=(), diagnostics=(), disabled=True)` is returned.
3. Factory detection: if `loaded_obj` is callable AND NOT an already-valid plugin instance with `api_version` + `matches`, call `loaded_obj()` with zero args; if `loaded_obj` is already a class/callable factory (e.g. `S19FolioPlugin` class or `create_plugin` function), instantiate it cleanly.
4. `matches()` returning non-`bool` truthy/falsy values is coerced via `bool(res) is True` ONLY when `isinstance(res, bool)`? Wait — specify cleanly: accept strict `bool` (or `bool(res)`? Let's review at E3 — returning `bool` strictly catches buggy matchers that accidentally return a non-empty error string `"error"`!). Let's explicitly require `res is True` (so `"error"` is NOT treated as a match, and if `not isinstance(res, bool)` record a diagnostic!).
5. `safe_render_dossier` wraps `pal` in `MappingProxyType(dict(pal))` and checks `is_valid_path_input(path)` + `is_network_path(path)` before calling `render_dossier`.
6. For `str` return from `render_dossier`: sanitize line-by-line (strip ANSI/OSC/DCS/CSI/C0/C1 control chars while preserving newlines), cap at `max_lines` lines (appending a single dim truncation note line if truncated? Or truncating cleanly to `max_lines` lines — let's keep `len(lines) <= max_lines` strictly!), and build `Text(..., no_wrap=True)` (so Rich markup like `[red]` is treated as literal text, never parsed!).
7. For `Text` return from `render_dossier`: strip any raw ESC/C0/C1 control chars from its text while preserving valid Rich spans (or rebuild spans cleanly across sanitized lines) and truncate to `max_lines` lines.
8. For arbitrary objects from `render_dossier`: accept only objects implementing `__rich__` or `__rich_console__` (Rich renderable protocol); reject anything else (e.g. `int`, `dict`, `list`) with `renderable=None` and a sanitized `PluginDiagnostic`.
9. `safe_open_screen` checks `isinstance(res, Screen)` for non-`None` return values; rejects any other object with `screen=None` and a sanitized `PluginDiagnostic`.
