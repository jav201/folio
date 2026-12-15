# Frozen Interfaces — folio v2.3 inc-1 (`src/folio/plugins.py`)

Single source of truth for `inc-1` implementation, `inc-1` blind tests, `inc-2` UI integration, and Phase 2 `s19_app.folio_plugin`. Updated per E3 rulings (`F-1`..`F-8`).

## Constants

```python
PLUGIN_API_VERSION: int = 1
PLUGIN_ENTRY_POINT_GROUP: str = "folio.plugins"
PLUGIN_DISABLE_ENV: str = "FOLIO_NO_PLUGINS"
PLUGIN_ID_RE = re.compile(r"\A[a-z0-9][a-z0-9._-]{0,31}\Z")
PLUGIN_EXT_RE = re.compile(r"\A\.?[a-z0-9][a-z0-9._+-]{0,14}\Z")
MAX_PLUGIN_LABEL_LEN: int = 40
MAX_PLUGIN_DIAG_LEN: int = 200
MAX_PLUGIN_EXTENSIONS: int = 16
MAX_PLUGIN_EXT_LEN: int = 16
MAX_EXTENSION_SCAN_ITEMS: int = 256
MIN_DOSSIER_WIDTH: int = 20
DEFAULT_DOSSIER_MAX_LINES: int = 40
MAX_DOSSIER_SEGMENTS_PER_LINE: int = 256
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
    renderable: Text | None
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

## Frozen Invariants (E3 F-1..F-8 Resolved)

1. **Exception-only isolation (F-8):** Every plugin boundary (`discover_plugins`, `validate_plugin_object`, `match_for_path`, `match_all_for_path`, `safe_render_dossier`, `safe_open_screen`, `sanitize_plugin_text`, `normalize_plugin_extensions`) catches `Exception` only — NEVER `BaseException` (preserving `KeyboardInterrupt`, `SystemExit`, and Python 3.12 `asyncio.CancelledError`).
2. **Severity taxonomy (F-7):** `PluginDiagnostic.severity` is `"warning"` for contract/validation rejections and refusals (uninstantiated class, wrong/bool/float `api_version`, invalid id, non-str `label`, missing hook, duplicate id, non-`bool` `matches()` return, class/non-renderable Dossier return, non-`Screen` return, blocked invalid/remote path in `safe_open_screen`) and `"error"` for raised `Exception`s (entry-point enumeration, import, factory, property access, matcher, `render_dossier` / eager materialization, `open_screen`).
3. **Kill switch (R-PLG-002):** When `is_plugins_disabled()` is True, `entry_points_fn` is NOT called (`0` calls) and `PluginRegistry(plugins=(), diagnostics=(), disabled=True)` is returned.
4. **Entry-point call & deterministic sort (F-5):** `discover_plugins` invokes `ep_fn(group=group)` (default `importlib.metadata.entry_points`) accepting any returned `Iterable`. Entry points are sorted deterministically by `(safe_str(ep.name).casefold(), safe_str(ep.value).casefold())` with per-entry exception isolation; `entry_point_name` is sanitized via `sanitize_plugin_text(raw, max_len=MAX_PLUGIN_LABEL_LEN)`.
5. **Class vs factory vs callable instance (F-2):**
   - If `isinstance(loaded_obj, type)`: ALWAYS instantiate via `loaded_obj()`.
   - Else if `callable(loaded_obj)` and NOT already holding `api_version` + callable `matches` (checked inside `try/except Exception`): call `loaded_obj()`.
   - Else: treat as pre-built instance.
   - `validate_plugin_object()` explicitly rejects `isinstance(candidate, type)` with `severity="warning"`.
6. **Strict validation (F-3, F-6, F-7):**
   - `api_version`: exact non-bool integer (`type(api_version) is int and api_version == PLUGIN_API_VERSION`).
   - `id`: `isinstance(plugin_id, str) and bool(PLUGIN_ID_RE.fullmatch(plugin_id))` (uses `\A...\Z`; rejects trailing `\n`).
   - `label`: requires `isinstance(raw_label, str)`; sanitized via `sanitize_plugin_text(raw_label, max_len=MAX_PLUGIN_LABEL_LEN).strip() or plugin_id` so labels are never blank.
   - `extensions`: `normalize_plugin_extensions` rejects bare `str`/`bytes`/`bytearray` (returning `()`), consumes at most `MAX_EXTENSION_SCAN_ITEMS` (256) items, validates against `PLUGIN_EXT_RE`, normalizes to lowercase dot-prefixed, deduplicates, sorts, and caps to `MAX_PLUGIN_EXTENSIONS` (16) and `MAX_PLUGIN_EXT_LEN` (16).
   - `sanitize_plugin_text`: catches failing `str(raw)` as `type(raw).__name__`, strips full CWE-150 (OSC, DCS, SOS, PM, APC, 8-bit C1, CSI, incomplete CSI, 2/3-byte ESC, lone ESC, C0/C1) and Unicode bidi overrides (`\u202a-\u202e`, `\u2066-\u2069`), collapses line breaks to single spaces, and clamps to `max(0, max_len)`.
7. **Strict path guards & non-stat boundary (F-7, F-8):**
   - All path entrypoints first require `isinstance(path, (str, os.PathLike))` before `is_valid_path_input(path)` and `is_network_path(path)` (unless `allow_remote=True`), then pass `Path(path)` to plugin hooks.
   - `folio.plugins` performs no filesystem `stat`/`realpath` calls; `inc-2` callers continue `preview.py`'s existing policy of skipping directories and `is_link` entries before invoking file plugins.
   - Invalid/remote refusal outcomes: `match_for_path` -> `(None, ())`; `match_all_for_path` -> `((), ())`; `safe_render_dossier` -> `DossierPluginResult(renderable=None, ..., error=None)` (silent preview fallback); `safe_open_screen` -> `ScreenPluginResult(screen=None, ..., error=PluginDiagnostic(..., severity="warning", message=...))`.
8. **Strict boolean matcher contract (F-4):** `matches()` MUST return `isinstance(res, bool)`. `res is True` matches; `res is False` does not match; any non-`bool` return records `PluginDiagnostic(severity="warning", ...)` and continues to subsequent plugins.
9. **Read-only palette & clamped bounds (F-4, F-7):** `safe_render_dossier` and `safe_open_screen` wrap `MappingProxyType({str(k): str(v) for k, v in pal.items()})`. `safe_render_dossier` clamps `width` to `max(MIN_DOSSIER_WIDTH, width)` (non-int/`bool` -> `MIN_DOSSIER_WIDTH`) and `max_lines` to `max(1, max_lines)` (non-int/`bool` -> `DEFAULT_DOSSIER_MAX_LINES`).
10. **Eager bounded Dossier render-and-sanitize (F-1, F-4):**
    - `None` -> `renderable=None, error=None`.
    - `isinstance(res, type)` -> reject with `severity="warning"`.
    - `isinstance(res, str)` -> strip CWE-150 & bidi line-by-line (never Rich markup parsed, so `[red]` / `[0x0800]` stays literal with 0 spans), bound per-line char width (`max(clamped_width * 4, 512)`) and `<= line_cap` lines, return `Text("\n".join(lines), no_wrap=True)`.
    - Rich renderables (`callable(getattr(res, "__rich__", None)) or callable(getattr(res, "__rich_console__", None))`) -> eagerly materialize inside `try/except Exception` using `Console(width=clamped_width, force_terminal=True, color_system="truecolor", legacy_windows=False, markup=False, highlight=False).render(res, opts)`, dropping `seg.control is not None`, stripping `Style.link` and `Style.meta` (preserving visual SGR attributes: `color`, `bgcolor`, `bold`, `dim`, `italic`, `underline`, `strike`, `reverse`), stripping CWE-150 & bidi from segment text, capping lines at `<= line_cap`, per-line chars at `max(clamped_width * 4, 512)`, and total iterated segments at `line_cap * MAX_DOSSIER_SEGMENTS_PER_LINE`, returning the resulting sanitized `Text`.
    - Anything else -> reject with `renderable=None` and `PluginDiagnostic(severity="warning", ...)`.
11. **Screen validation (R-PLG-010, R-PLG-011):** `safe_open_screen` accepts `None` (clean cancel, `error=None`) or `isinstance(res, Screen)` (and `not isinstance(res, type)`); rejects anything else with `screen=None` and `PluginDiagnostic(severity="warning", ...)`.
