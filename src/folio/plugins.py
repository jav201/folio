"""Versioned, fault-isolated entry-points plugin seam for folio v2.3.

Discovers optional external file-inspector plugins registered under the
``folio.plugins`` entry-point group, validates strict API/metadata contracts,
enforces local-path and read-only palette guards, and eagerly materializes and
sanitizes Rich Dossier renderables and Textual Screen launches.
"""
from __future__ import annotations

from dataclasses import dataclass
import importlib.metadata
import os
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Callable, Iterable, Literal, Mapping, Protocol, runtime_checkable

from rich.color import Color, ColorType
from rich.color_triplet import ColorTriplet
from rich.console import Console, RenderableType
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.screen import Screen

from folio.fs_safe import is_network_path, is_valid_path_input

# ── Frozen public constants ────────────────────────────────────────────────────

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

# ── Internal constants & linear-time CWE-150 / bidi regexes ───────────────────

_MISSING = object()
_REQUIRED_HOOKS: tuple[str, ...] = ("matches", "render_dossier", "open_screen")
_TRUTHY_DISABLE_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})

# Linear-time CWE-150 regexes (matching and extending bash_runner.py coverage):
# 1. String sequences: 7-bit OSC/DCS/SOS/PM/APC and 8-bit C1 equivalents,
#    terminated by BEL, 7-bit ST (ESC \), 8-bit ST (0x9c), or end-of-string.
_ANSI_STRING_SEQ_RE = re.compile(
    r"(?:\x1b[\]PX^_]|[\x90\x98\x9d\x9e\x9f])"
    r"[^\x07\x1b\x9c]*(?:\x1b(?!\\)[^\x07\x1b\x9c]*)*"
    r"(?:\x07|\x1b\\|\x9c|\Z)"
)
# 2. Complete 7/8-bit CSI, incomplete CSI, 2/3-byte ESC sequences, and lone ESC.
_ESC_OR_CSI_RE = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
    r"|(?:\x1b\[|\x9b)[0-?]*[ -/]*(?![@-~])"
    r"|\x1b[ -/]*[0-~]"
    r"|\x1b"
)
# 3. Line breaks collapsed into single spaces in single-line plugin metadata/diagnostics.
_LINE_BREAK_RE = re.compile(r"(?:\r\n|\r|\n|\u0085|\u2028|\u2029)+")
# 4. All C0/C1 controls (0x00-0x1F, 0x7F-0x9F), Unicode line/para breaks, and
#    Unicode bidi overrides/isolates/marks (U+202A-202E, U+2066-2069, U+200E-200F, U+061C).
_CTRL_AND_BIDI_RE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)

__all__ = [
    "PLUGIN_API_VERSION",
    "PLUGIN_ENTRY_POINT_GROUP",
    "PLUGIN_DISABLE_ENV",
    "PLUGIN_ID_RE",
    "PLUGIN_EXT_RE",
    "MAX_PLUGIN_LABEL_LEN",
    "MAX_PLUGIN_DIAG_LEN",
    "MAX_PLUGIN_EXTENSIONS",
    "MAX_PLUGIN_EXT_LEN",
    "MAX_EXTENSION_SCAN_ITEMS",
    "MIN_DOSSIER_WIDTH",
    "DEFAULT_DOSSIER_MAX_LINES",
    "MAX_DOSSIER_SEGMENTS_PER_LINE",
    "FolioPlugin",
    "PluginDiagnostic",
    "LoadedPlugin",
    "DossierPluginResult",
    "ScreenPluginResult",
    "PluginRegistry",
    "sanitize_plugin_text",
    "normalize_plugin_extensions",
    "is_plugins_disabled",
    "validate_plugin_object",
    "discover_plugins",
    "safe_render_dossier",
    "safe_open_screen",
]


# ── Protocol & frozen data records ────────────────────────────────────────────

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


# ── Internal helpers ──────────────────────────────────────────────────────────

def _is_type(obj: object) -> bool:
    """C-level class check immune to forged __class__ properties."""
    return issubclass(type(obj), type)


def _is_instance(obj: object, cls: type[Any] | tuple[type[Any], ...]) -> bool:
    """C-level subclass check on type(obj), immune to forged or raising __class__ properties."""
    return issubclass(type(obj), cls)


def _safe_type_name(obj_or_cls: object, *, is_cls: bool = False) -> str:
    """Safely read a class/type name without letting metaclass __name__ descriptors escape."""
    target = obj_or_cls if (is_cls and _is_type(obj_or_cls)) else type(obj_or_cls)
    try:
        raw = getattr(target, "__name__", None)
        if type(raw) is str and raw:
            return raw
    except Exception:
        pass
    return "type" if is_cls else "object"


def _safe_str(raw: object) -> str:
    """Convert raw to built-in str; catch Exception only and fall back to safe type name."""
    if type(raw) is str:
        return raw
    try:
        text = str(raw)
    except Exception:
        return _safe_type_name(raw)
    return text if type(text) is str else str.__str__(text)


def _format_exc_reason(prefix: str, exc: Exception) -> str:
    """Format an exception message without risking failing __str__ or unstripped escapes."""
    detail = sanitize_plugin_text(exc, max_len=MAX_PLUGIN_DIAG_LEN)
    exc_type = _safe_type_name(exc)
    raw = f"{prefix}: {exc_type}: {detail}" if detail else f"{prefix}: {exc_type}"
    return sanitize_plugin_text(raw, max_len=MAX_PLUGIN_DIAG_LEN)


def _sanitize_dossier_line(line: str) -> str:
    """Strip full CWE-150 escapes, C0/C1 controls, and Unicode bidi overrides from one line."""
    if not line:
        return ""
    out = _ANSI_STRING_SEQ_RE.sub("", line)
    out = _ESC_OR_CSI_RE.sub("", out)
    if "\t" in out:
        out = out.replace("\t", "    ")
    out = _CTRL_AND_BIDI_RE.sub("", out)
    return out


def _sanitize_color(color: object) -> Color | None:
    """Rebuild a clean Rich Color from validated exact-int channels; drop malformed or hostile colors."""
    if type(color) is not Color:
        return None
    ctype = color.type
    if ctype is ColorType.DEFAULT:
        return Color.default()
    if ctype in (ColorType.STANDARD, ColorType.WINDOWS):
        num = color.number
        if type(num) is int and 0 <= num <= 15:
            return Color.from_ansi(num)
        return None
    if ctype is ColorType.EIGHT_BIT:
        num = color.number
        if type(num) is int and 0 <= num <= 255:
            return Color.from_ansi(num)
        return None
    if ctype is ColorType.TRUECOLOR:
        trip = color.triplet
        if type(trip) is ColorTriplet:
            r, g, b = trip.red, trip.green, trip.blue
            if (
                type(r) is int
                and type(g) is int
                and type(b) is int
                and 0 <= r <= 255
                and 0 <= g <= 255
                and 0 <= b <= 255
            ):
                return Color.from_rgb(r, g, b)
        return None
    return None


def _sanitize_style(style: Style | None) -> Style | None:
    """Rebuild Rich Style keeping only validated visual SGR attributes; drop link and meta."""
    if style is None or not _is_instance(style, Style):
        return None
    color = _sanitize_color(style.color)
    bgcolor = _sanitize_color(style.bgcolor)
    bold = style.bold if type(style.bold) is bool else None
    dim = style.dim if type(style.dim) is bool else None
    italic = style.italic if type(style.italic) is bool else None
    underline = style.underline if type(style.underline) is bool else None
    strike = style.strike if type(style.strike) is bool else None
    reverse = style.reverse if type(style.reverse) is bool else None
    if (
        color is None
        and bgcolor is None
        and bold is None
        and dim is None
        and italic is None
        and underline is None
        and strike is None
        and reverse is None
    ):
        return None
    return Style(
        color=color,
        bgcolor=bgcolor,
        bold=bold,
        dim=dim,
        italic=italic,
        underline=underline,
        strike=strike,
        reverse=reverse,
    )


def _freeze_palette(pal: Mapping[str, str]) -> Mapping[str, str]:
    """Wrap a fresh string-coerced copy of pal in a read-only MappingProxyType."""
    if not _is_instance(pal, Mapping):
        return MappingProxyType({})
    copied: dict[str, str] = {}
    for k, v in pal.items():
        copied[str(k)] = str(v)
    return MappingProxyType(copied)


def _guard_path(path: object, *, allow_remote: bool) -> tuple[Path | None, str | None]:
    """Enforce path type, syntax, and remote-share policy without filesystem stat calls."""
    if not _is_instance(path, (str, os.PathLike)):
        return None, f"invalid path type: {_safe_type_name(path)}"
    try:
        raw_path = path if _is_instance(path, str) else os.fspath(path)
    except Exception as exc:
        return None, _format_exc_reason("invalid path", exc)
    if not _is_instance(raw_path, str):
        return None, f"invalid path type: {_safe_type_name(raw_path)}"
    raw_str = raw_path if type(raw_path) is str else str.__str__(raw_path)
    if not is_valid_path_input(raw_str):
        return None, "invalid or empty path"
    if not allow_remote and is_network_path(raw_str):
        return None, "remote network path blocked"
    try:
        path_obj = path if _is_instance(path, Path) else Path(raw_str)
    except Exception as exc:
        return None, _format_exc_reason("invalid path", exc)
    return path_obj, None


def _materialize_rich_dossier(
    renderable: RenderableType,
    clamped_width: int,
    line_cap: int,
) -> Text:
    """Eagerly render a Rich renderable within strict line, char, and segment bounds."""
    console = Console(
        width=clamped_width,
        height=line_cap,
        force_terminal=True,
        color_system="truecolor",
        legacy_windows=False,
        markup=False,
        highlight=False,
        _environ={},
    )
    opts = console.options
    char_cap = max(clamped_width * 4, 512)
    seg_cap = line_cap * MAX_DOSSIER_SEGMENTS_PER_LINE

    lines: list[list[tuple[str, Style | None]]] = [[]]
    current_chars = 0
    seg_count = 0
    done = False

    rendered = console.render(renderable, opts)
    try:
        for seg in rendered:
            seg_count += 1
            if seg_count > seg_cap:
                break
            if not _is_instance(seg, Segment):
                continue
            if seg.control is not None:
                continue
            seg_text = seg.text
            if not _is_instance(seg_text, str) or not seg_text:
                continue
            raw_text = (
                seg_text if type(seg_text) is str else str.__str__(seg_text)
            ).replace("\r\n", "\n").replace("\r", "")
            # Strip terminated multi-byte ANSI string sequences before line-splitting
            # so Rich's own word-wrapping cannot split an OSC/DCS/APC sequence across lines.
            if "\n" in raw_text:
                st_idx = raw_text.rfind("\x1b\\")
                last_term = max(
                    raw_text.rfind("\x07"),
                    raw_text.rfind("\x9c"),
                    (st_idx + 1) if st_idx >= 0 else -1,
                )
                if last_term >= 0:
                    raw_text = (
                        _ANSI_STRING_SEQ_RE.sub("", raw_text[: last_term + 1])
                        + raw_text[last_term + 1 :]
                    )
            clean_style = _sanitize_style(seg.style)

            if "\n" not in raw_text:
                if current_chars < char_cap:
                    cleaned = _sanitize_dossier_line(raw_text)
                    if cleaned:
                        piece = cleaned[: char_cap - current_chars]
                        if piece:
                            lines[-1].append((piece, clean_style))
                            current_chars += len(piece)
            else:
                remaining_splits = (line_cap - len(lines)) + 1
                parts = raw_text.split("\n", remaining_splits)
                for part_idx, part in enumerate(parts):
                    if part_idx > 0:
                        if len(lines) >= line_cap:
                            done = True
                            break
                        lines.append([])
                        current_chars = 0
                    if part and current_chars < char_cap:
                        cleaned = _sanitize_dossier_line(part)
                        if cleaned:
                            piece = cleaned[: char_cap - current_chars]
                            if piece:
                                lines[-1].append((piece, clean_style))
                                current_chars += len(piece)
                if done:
                    break
    finally:
        close_fn = getattr(rendered, "close", None)
        if callable(close_fn):
            close_fn()

    # Drop the single trailing newline that Console.render appends at the end of output.
    if not done and len(lines) > 1 and not lines[-1]:
        lines.pop()

    out = Text(no_wrap=True)
    for line_idx, chunks in enumerate(lines):
        if line_idx > 0:
            out.append("\n")
        for chunk_text, chunk_style in chunks:
            if chunk_style is None:
                out.append(chunk_text)
            else:
                out.append(chunk_text, style=chunk_style)
    return out


# ── Public sanitization, normalization, and kill-switch functions ─────────────

def sanitize_plugin_text(raw: object, *, max_len: int = MAX_PLUGIN_DIAG_LEN) -> str:
    """Safely stringify, strip CWE-150 escapes & bidi overrides, collapse newlines, and cap length."""
    text = _safe_str(raw)
    out = _ANSI_STRING_SEQ_RE.sub("", text)
    out = _ESC_OR_CSI_RE.sub("", out)
    out = _LINE_BREAK_RE.sub(" ", out)
    if "\t" in out:
        out = out.replace("\t", " ")
    out = _CTRL_AND_BIDI_RE.sub("", out)
    limit = max(0, max_len) if type(max_len) is int else MAX_PLUGIN_DIAG_LEN
    return out[:limit]


def normalize_plugin_extensions(raw_extensions: Iterable[object] | None) -> tuple[str, ...]:
    """Validate and normalize plugin extensions to a bounded sorted lowercase dot-prefixed tuple."""
    if raw_extensions is None or _is_instance(raw_extensions, (str, bytes, bytearray)):
        return ()
    try:
        iterator = iter(raw_extensions)
    except Exception:
        return ()

    seen: set[str] = set()
    scanned = 0
    while scanned < MAX_EXTENSION_SCAN_ITEMS:
        try:
            item = next(iterator)
        except StopIteration:
            break
        except Exception:
            break
        scanned += 1
        if not _is_instance(item, str):
            continue
        try:
            raw_item = item if type(item) is str else str.__str__(item)
            lowered = raw_item.lower()
        except Exception:
            continue
        if not PLUGIN_EXT_RE.fullmatch(lowered):
            continue
        ext = lowered if lowered.startswith(".") else f".{lowered}"
        if len(ext) > MAX_PLUGIN_EXT_LEN:
            continue
        seen.add(ext)

    return tuple(sorted(seen)[:MAX_PLUGIN_EXTENSIONS])


def is_plugins_disabled(
    *,
    env: Mapping[str, str] | None = None,
    cli_no_plugins: bool = False,
) -> bool:
    """Return True when CLI --no-plugins or a truthy FOLIO_NO_PLUGINS env var disables plugins."""
    if cli_no_plugins:
        return True
    env_map = os.environ if env is None else env
    raw = env_map.get(PLUGIN_DISABLE_ENV)
    if not _is_instance(raw, str):
        return False
    return raw.strip().casefold() in _TRUTHY_DISABLE_VALUES


# ── Validation, discovery, and registry ───────────────────────────────────────

def validate_plugin_object(
    candidate: object,
    entry_point_name: str,
) -> tuple[LoadedPlugin | None, PluginDiagnostic | None]:
    """Validate a plugin instance against the frozen v1 contract and metadata rules."""
    ep_name = sanitize_plugin_text(entry_point_name, max_len=MAX_PLUGIN_LABEL_LEN)

    if candidate is None:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message="plugin candidate is None",
        )

    if _is_type(candidate):
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message=sanitize_plugin_text(
                f"uninstantiated plugin class {_safe_type_name(candidate, is_cls=True)}",
                max_len=MAX_PLUGIN_DIAG_LEN,
            ),
        )

    # 1. Exact non-bool integer api_version == PLUGIN_API_VERSION
    try:
        raw_api = getattr(candidate, "api_version", _MISSING)
    except Exception as exc:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="error",
            message=_format_exc_reason("failed reading api_version", exc),
        )
    if raw_api is _MISSING:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message="missing required attribute api_version",
        )
    if type(raw_api) is not int or raw_api != PLUGIN_API_VERSION:
        bad_ver = sanitize_plugin_text(raw_api, max_len=40)
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message=sanitize_plugin_text(
                f"incompatible api_version {bad_ver} (expected {PLUGIN_API_VERSION})",
                max_len=MAX_PLUGIN_DIAG_LEN,
            ),
        )

    # 2. Strict slug identifier without trailing newlines
    try:
        raw_id = getattr(candidate, "id", _MISSING)
    except Exception as exc:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="error",
            message=_format_exc_reason("failed reading id", exc),
        )
    if raw_id is _MISSING:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message="missing required attribute id",
        )
    if not _is_instance(raw_id, str):
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message=sanitize_plugin_text(
                f"invalid plugin id type: {_safe_type_name(raw_id)}",
                max_len=MAX_PLUGIN_DIAG_LEN,
            ),
        )
    plugin_id = raw_id if type(raw_id) is str else str.__str__(raw_id)
    if not PLUGIN_ID_RE.fullmatch(plugin_id):
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=None,
            severity="warning",
            message=sanitize_plugin_text(
                f"invalid plugin id: {sanitize_plugin_text(plugin_id, max_len=40)}",
                max_len=MAX_PLUGIN_DIAG_LEN,
            ),
        )

    # 3. Required str label (sanitized; blank falls back to plugin_id)
    try:
        raw_label = getattr(candidate, "label", _MISSING)
    except Exception as exc:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=plugin_id,
            severity="error",
            message=_format_exc_reason("failed reading label", exc),
        )
    if raw_label is _MISSING:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=plugin_id,
            severity="warning",
            message="missing required attribute label",
        )
    if not _is_instance(raw_label, str):
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=plugin_id,
            severity="warning",
            message=sanitize_plugin_text(
                f"invalid plugin label type: {_safe_type_name(raw_label)}",
                max_len=MAX_PLUGIN_DIAG_LEN,
            ),
        )
    label_str = raw_label if type(raw_label) is str else str.__str__(raw_label)
    clean_label = sanitize_plugin_text(label_str, max_len=MAX_PLUGIN_LABEL_LEN).strip() or plugin_id

    # 4. Required callable hooks
    for hook_name in _REQUIRED_HOOKS:
        try:
            hook = getattr(candidate, hook_name, _MISSING)
        except Exception as exc:
            return None, PluginDiagnostic(
                entry_point=ep_name,
                plugin_id=plugin_id,
                severity="error",
                message=_format_exc_reason(f"failed reading hook {hook_name}", exc),
            )
        if hook is _MISSING or not callable(hook):
            return None, PluginDiagnostic(
                entry_point=ep_name,
                plugin_id=plugin_id,
                severity="warning",
                message=f"missing or non-callable hook: {hook_name}",
            )

    # 5. Optional extensions attribute
    try:
        raw_extensions = getattr(candidate, "extensions", _MISSING)
    except Exception as exc:
        return None, PluginDiagnostic(
            entry_point=ep_name,
            plugin_id=plugin_id,
            severity="error",
            message=_format_exc_reason("failed reading extensions", exc),
        )
    extensions = () if raw_extensions is _MISSING else normalize_plugin_extensions(raw_extensions)

    return (
        LoadedPlugin(
            id=plugin_id,
            label=clean_label,
            api_version=PLUGIN_API_VERSION,
            extensions=extensions,
            entry_point=ep_name,
            plugin=candidate,  # type: ignore[arg-type]
        ),
        None,
    )


@dataclass(frozen=True, slots=True)
class PluginRegistry:
    plugins: tuple[LoadedPlugin, ...] = ()
    diagnostics: tuple[PluginDiagnostic, ...] = ()
    disabled: bool = False

    def get(self, plugin_id: str) -> LoadedPlugin | None:
        if not _is_instance(plugin_id, str):
            return None
        for loaded in self.plugins:
            if loaded.id == plugin_id:
                return loaded
        return None

    def match_for_path(
        self,
        path: str | Path,
        *,
        allow_remote: bool = False,
    ) -> tuple[LoadedPlugin | None, tuple[PluginDiagnostic, ...]]:
        if self.disabled or not self.plugins:
            return None, ()
        path_obj, _ = _guard_path(path, allow_remote=allow_remote)
        if path_obj is None:
            return None, ()

        diagnostics: list[PluginDiagnostic] = []
        for loaded in self.plugins:
            try:
                matched = loaded.plugin.matches(path_obj)
            except Exception as exc:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=loaded.entry_point,
                        plugin_id=loaded.id,
                        severity="error",
                        message=_format_exc_reason("matches() failed", exc),
                    )
                )
                continue
            if type(matched) is not bool:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=loaded.entry_point,
                        plugin_id=loaded.id,
                        severity="warning",
                        message=sanitize_plugin_text(
                            f"matches() returned non-bool {_safe_type_name(matched)}",
                            max_len=MAX_PLUGIN_DIAG_LEN,
                        ),
                    )
                )
                continue
            if matched is True:
                return loaded, tuple(diagnostics)
        return None, tuple(diagnostics)

    def match_all_for_path(
        self,
        path: str | Path,
        *,
        allow_remote: bool = False,
    ) -> tuple[tuple[LoadedPlugin, ...], tuple[PluginDiagnostic, ...]]:
        if self.disabled or not self.plugins:
            return (), ()
        path_obj, _ = _guard_path(path, allow_remote=allow_remote)
        if path_obj is None:
            return (), ()

        matches: list[LoadedPlugin] = []
        diagnostics: list[PluginDiagnostic] = []
        for loaded in self.plugins:
            try:
                matched = loaded.plugin.matches(path_obj)
            except Exception as exc:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=loaded.entry_point,
                        plugin_id=loaded.id,
                        severity="error",
                        message=_format_exc_reason("matches() failed", exc),
                    )
                )
                continue
            if type(matched) is not bool:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=loaded.entry_point,
                        plugin_id=loaded.id,
                        severity="warning",
                        message=sanitize_plugin_text(
                            f"matches() returned non-bool {_safe_type_name(matched)}",
                            max_len=MAX_PLUGIN_DIAG_LEN,
                        ),
                    )
                )
                continue
            if matched is True:
                matches.append(loaded)
        return tuple(matches), tuple(diagnostics)


def discover_plugins(
    *,
    group: str = PLUGIN_ENTRY_POINT_GROUP,
    env: Mapping[str, str] | None = None,
    cli_no_plugins: bool = False,
    entry_points_fn: Callable[..., Iterable[Any]] | None = None,
) -> PluginRegistry:
    """Discover, deterministically sort, instantiate, validate, and deduplicate entry-point plugins."""
    if is_plugins_disabled(env=env, cli_no_plugins=cli_no_plugins):
        return PluginRegistry(plugins=(), diagnostics=(), disabled=True)

    ep_fn = importlib.metadata.entry_points if entry_points_fn is None else entry_points_fn
    diagnostics: list[PluginDiagnostic] = []
    raw_entries: list[Any] = []

    try:
        ep_iterable = ep_fn(group=group)
        iterator = iter(ep_iterable)
    except Exception as exc:
        diagnostics.append(
            PluginDiagnostic(
                entry_point=sanitize_plugin_text(group, max_len=MAX_PLUGIN_LABEL_LEN),
                plugin_id=None,
                severity="error",
                message=_format_exc_reason("entry-point discovery failed", exc),
            )
        )
        return PluginRegistry(plugins=(), diagnostics=tuple(diagnostics), disabled=False)

    while True:
        try:
            ep = next(iterator)
        except StopIteration:
            break
        except Exception as exc:
            diagnostics.append(
                PluginDiagnostic(
                    entry_point=sanitize_plugin_text(group, max_len=MAX_PLUGIN_LABEL_LEN),
                    plugin_id=None,
                    severity="error",
                    message=_format_exc_reason("entry-point enumeration failed", exc),
                )
            )
            break
        raw_entries.append(ep)

    # Extract sort keys with per-entry exception isolation.
    sortable: list[tuple[tuple[str, str, int], str, Any]] = []
    for idx, ep in enumerate(raw_entries):
        try:
            raw_name = getattr(ep, "name", "")
        except Exception as exc:
            diagnostics.append(
                PluginDiagnostic(
                    entry_point="<unknown>",
                    plugin_id=None,
                    severity="error",
                    message=_format_exc_reason("failed reading entry-point name", exc),
                )
            )
            continue

        ep_name = sanitize_plugin_text(raw_name, max_len=MAX_PLUGIN_LABEL_LEN)
        try:
            raw_value = getattr(ep, "value", "")
        except Exception as exc:
            diagnostics.append(
                PluginDiagnostic(
                    entry_point=ep_name,
                    plugin_id=None,
                    severity="error",
                    message=_format_exc_reason("failed reading entry-point value", exc),
                )
            )
            continue

        sort_key = (_safe_str(raw_name).casefold(), _safe_str(raw_value).casefold(), idx)
        sortable.append((sort_key, ep_name, ep))

    sortable.sort(key=lambda item: item[0])

    loaded_plugins: list[LoadedPlugin] = []
    seen_ids: set[str] = set()

    for _, ep_name, ep in sortable:
        try:
            loaded_obj = ep.load()
        except Exception as exc:
            diagnostics.append(
                PluginDiagnostic(
                    entry_point=ep_name,
                    plugin_id=None,
                    severity="error",
                    message=_format_exc_reason("failed loading entry point", exc),
                )
            )
            continue

        # Invariant 5 (F-2): classes always instantiate; callable factories instantiate
        # unless already a pre-built callable instance holding api_version + callable matches.
        if _is_type(loaded_obj):
            try:
                candidate = loaded_obj()
            except Exception as exc:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=ep_name,
                        plugin_id=None,
                        severity="error",
                        message=_format_exc_reason("plugin class instantiation failed", exc),
                    )
                )
                continue
        elif callable(loaded_obj):
            try:
                has_api = getattr(loaded_obj, "api_version", _MISSING) is not _MISSING
                matches_attr = getattr(loaded_obj, "matches", None)
                is_prebuilt_instance = has_api and callable(matches_attr)
            except Exception as exc:
                diagnostics.append(
                    PluginDiagnostic(
                        entry_point=ep_name,
                        plugin_id=None,
                        severity="error",
                        message=_format_exc_reason("failed inspecting plugin callable", exc),
                    )
                )
                continue

            if is_prebuilt_instance:
                candidate = loaded_obj
            else:
                try:
                    candidate = loaded_obj()
                except Exception as exc:
                    diagnostics.append(
                        PluginDiagnostic(
                            entry_point=ep_name,
                            plugin_id=None,
                            severity="error",
                            message=_format_exc_reason("plugin factory failed", exc),
                        )
                    )
                    continue
        else:
            candidate = loaded_obj

        validated, diag = validate_plugin_object(candidate, ep_name)
        if diag is not None:
            diagnostics.append(diag)
            continue
        assert validated is not None

        if validated.id in seen_ids:
            diagnostics.append(
                PluginDiagnostic(
                    entry_point=ep_name,
                    plugin_id=validated.id,
                    severity="warning",
                    message=sanitize_plugin_text(
                        f"duplicate plugin id {validated.id!r} ignored (first-wins)",
                        max_len=MAX_PLUGIN_DIAG_LEN,
                    ),
                )
            )
            continue

        seen_ids.add(validated.id)
        loaded_plugins.append(validated)

    return PluginRegistry(
        plugins=tuple(loaded_plugins),
        diagnostics=tuple(diagnostics),
        disabled=False,
    )


# ── Guarded dispatch helpers ──────────────────────────────────────────────────

def safe_render_dossier(
    loaded: LoadedPlugin,
    path: str | Path,
    width: int,
    pal: Mapping[str, str],
    *,
    max_lines: int = DEFAULT_DOSSIER_MAX_LINES,
    allow_remote: bool = False,
) -> DossierPluginResult:
    """Invoke plugin Dossier preview with path guards, read-only palette, and eager bounded sanitization."""
    path_obj, _ = _guard_path(path, allow_remote=allow_remote)
    if path_obj is None:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=None,
        )

    clamped_width = max(MIN_DOSSIER_WIDTH, width) if type(width) is int else MIN_DOSSIER_WIDTH
    line_cap = max(1, max_lines) if type(max_lines) is int else DEFAULT_DOSSIER_MAX_LINES
    char_cap = max(clamped_width * 4, 512)
    readonly_pal = _freeze_palette(pal)

    try:
        res = loaded.plugin.render_dossier(path_obj, clamped_width, readonly_pal)
    except Exception as exc:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="error",
                message=_format_exc_reason("render_dossier() failed", exc),
            ),
        )

    if res is None:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=None,
        )

    if _is_type(res):
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="warning",
                message=sanitize_plugin_text(
                    f"render_dossier() returned uninstantiated class {_safe_type_name(res, is_cls=True)}",
                    max_len=MAX_PLUGIN_DIAG_LEN,
                ),
            ),
        )

    if _is_instance(res, str):
        raw_str = res if type(res) is str else str.__str__(res)
        norm = raw_str.replace("\r\n", "\n").replace("\r", "")
        if norm.endswith("\n"):
            norm = norm[:-1]
        parts = norm.split("\n", line_cap)[:line_cap]
        clean_lines = [_sanitize_dossier_line(line)[:char_cap] for line in parts]
        return DossierPluginResult(
            renderable=Text("\n".join(clean_lines), no_wrap=True),
            plugin_id=loaded.id,
            label=loaded.label,
            error=None,
        )

    try:
        is_rich = callable(getattr(res, "__rich__", None)) or callable(
            getattr(res, "__rich_console__", None)
        )
    except Exception as exc:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="error",
                message=_format_exc_reason("render_dossier() renderable inspection failed", exc),
            ),
        )

    if not is_rich:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="warning",
                message=sanitize_plugin_text(
                    f"render_dossier() returned non-renderable {_safe_type_name(res)}",
                    max_len=MAX_PLUGIN_DIAG_LEN,
                ),
            ),
        )

    try:
        sanitized_text = _materialize_rich_dossier(res, clamped_width, line_cap)
    except Exception as exc:
        return DossierPluginResult(
            renderable=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="error",
                message=_format_exc_reason("render_dossier() rendering failed", exc),
            ),
        )

    return DossierPluginResult(
        renderable=sanitized_text,
        plugin_id=loaded.id,
        label=loaded.label,
        error=None,
    )


def safe_open_screen(
    loaded: LoadedPlugin,
    path: str | Path,
    pal: Mapping[str, str],
    *,
    allow_remote: bool = False,
) -> ScreenPluginResult:
    """Invoke plugin full-screen inspector with path guards, read-only palette, and Screen validation."""
    path_obj, reason = _guard_path(path, allow_remote=allow_remote)
    if path_obj is None:
        return ScreenPluginResult(
            screen=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="warning",
                message=sanitize_plugin_text(
                    reason or "invalid path",
                    max_len=MAX_PLUGIN_DIAG_LEN,
                ),
            ),
        )

    readonly_pal = _freeze_palette(pal)

    try:
        res = loaded.plugin.open_screen(path_obj, readonly_pal)
    except Exception as exc:
        return ScreenPluginResult(
            screen=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="error",
                message=_format_exc_reason("open_screen() failed", exc),
            ),
        )

    if res is None:
        return ScreenPluginResult(
            screen=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=None,
        )

    if _is_type(res):
        return ScreenPluginResult(
            screen=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="warning",
                message=sanitize_plugin_text(
                    f"open_screen() returned uninstantiated class {_safe_type_name(res, is_cls=True)}",
                    max_len=MAX_PLUGIN_DIAG_LEN,
                ),
            ),
        )

    if not _is_instance(res, Screen):
        return ScreenPluginResult(
            screen=None,
            plugin_id=loaded.id,
            label=loaded.label,
            error=PluginDiagnostic(
                entry_point=loaded.entry_point,
                plugin_id=loaded.id,
                severity="warning",
                message=sanitize_plugin_text(
                    f"open_screen() returned non-Screen object {_safe_type_name(res)}",
                    max_len=MAX_PLUGIN_DIAG_LEN,
                ),
            ),
        )

    return ScreenPluginResult(
        screen=res,
        plugin_id=loaded.id,
        label=loaded.label,
        error=None,
    )
