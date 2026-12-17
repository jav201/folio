"""Adaptive 5x3 literal Textual Theme registry and DATAVIZ-compliant density bars (v2.5).

Provides 5 visual languages x 3 gate-verified polarity modes (15 literal `Theme` objects):
  - `corgi`     : Charcoal Synth Dark <-> OP-1 Field Aluminium Light <-> HC AAA
  - `darkside`  : OLED Studio Dark <-> Daylight Studio Light <-> HC AAA
  - `ledger`    : Accounting Folio Light <-> Night-Desk Carbon Dark <-> HC Paper AAA
  - `workbench` : Carbon Slate Dark <-> Mirrored Neutral Light <-> HC AAA
  - `blueprint` : Prussian Cyanotype Dark <-> Diazo Whiteprint Light <-> HC AAA

Every theme guarantees:
  - Carbon 3-layer surface nesting (`ground != panel != elevated`)
  - WCAG AA (>= 4.5:1) body & semantic roles across all 4 surfaces; HC AAA (>= 7.0:1)
  - WCAG 1.4.11 control borders (`border-control` >= 3.0:1; HC >= 4.5:1)
  - Zero Rich 256-color HLS grey-cliff (`0.005 < s < 0.15`) traps
  - >= 20 deg hue separation across semantic roles (`accent`, `source`, `ready`, `warn`, `alert`)
  - 1:1 `Theme.variables` key parity across all Dark, Light, and HC themes
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import time

from rich.text import Text
from textual.theme import Theme

BAR_FORMS = ("block", "braille", "line")
BLOCK_FRACTIONS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")

LANGUAGE_ORDER = ("corgi", "darkside", "ledger", "workbench", "blueprint")
POLARITY_MODES = ("dark", "light", "hc")
NATIVE_MODE: dict[str, str] = {
    "corgi": "dark",
    "darkside": "dark",
    "ledger": "light",
    "workbench": "dark",
    "blueprint": "dark",
}

# Backward-compatible primary language cycle order (`t` key)
PALETTE_ORDER = LANGUAGE_ORDER


@dataclass(frozen=True, slots=True)
class Palette:
    name: str
    label: str
    note: str
    dark: bool
    tokens: dict[str, str]
    language: str = "corgi"
    polarity: str = "dark"


_THEME_META: dict[str, tuple[str, str, str, str]] = {
    "corgi": ("Corgi", "Graphite synth with functional orange actions", "corgi", "dark"),
    "corgi-light": ("Corgi · Light", "OP-1 Field aluminium daylight counterpart", "corgi", "light"),
    "corgi-hc": ("Corgi · HC AAA", "High-contrast AAA charcoal synth (>= 7:1)", "corgi", "hc"),
    "darkside": ("Darkside", "OLED studio black with electric blue actions", "darkside", "dark"),
    "darkside-light": ("Darkside · Light", "Daylight studio mirror with cobalt actions", "darkside", "light"),
    "darkside-hc": ("Darkside · HC AAA", "High-contrast AAA OLED studio (>= 7:1)", "darkside", "hc"),
    "ledger": ("Ledger", "Warm archival paper folio with navy actions", "ledger", "light"),
    "ledger-dark": ("Ledger · Dark", "Night-desk carbon counterpart for archival folio", "ledger", "dark"),
    "ledger-hc": ("Ledger · HC AAA", "High-contrast AAA crisp archival paper (>= 7:1)", "ledger", "hc"),
    "workbench": ("Workbench", "3-layer Carbon slate operational baseline", "workbench", "dark"),
    "workbench-light": ("Workbench · Light", "Mirrored neutral daylight workbench", "workbench", "light"),
    "workbench-hc": ("Workbench · HC AAA", "High-contrast AAA slate workbench (>= 7:1)", "workbench", "hc"),
    "blueprint": ("Blueprint", "Prussian cyanotype technical drawing ground", "blueprint", "dark"),
    "blueprint-light": ("Blueprint · Light", "Diazo whiteprint redline daylight sheet", "blueprint", "light"),
    "blueprint-hc": ("Blueprint · HC AAA", "High-contrast AAA cyanotype sheet (>= 7:1)", "blueprint", "hc"),
}

# 15 literal Theme(...) objects — single source of truth audited directly by tui_lint TUI-COL-05
THEMES: tuple[Theme, ...] = (
    # --- 1. Corgi (Dark / OP-1 Field Light / HC AAA) ---
    Theme(
        name="corgi",
        primary="#FF7A26",
        secondary="#5CC0EB",
        warning="#F2C92E",
        error="#FF4F6B",
        success="#6AD47B",
        accent="#FF7A26",
        foreground="#F2F2F2",
        background="#0D0D0D",
        surface="#1A1A1A",
        panel="#262626",
        boost="#302014",
        dark=True,
        variables={
            "ground": "#0D0D0D",
            "panel": "#1A1A1A",
            "elevated": "#262626",
            "ink": "#F2F2F2",
            "dim": "#A6A6A6",
            "text-muted": "#A6A6A6",
            "accent": "#FF7A26",
            "source": "#5CC0EB",
            "ready": "#6AD47B",
            "warn": "#F2C92E",
            "alert": "#FF4F6B",
            "track": "#474747",
            "border-control": "#7D7D7D",
            "selected": "#302014",
        },
    ),
    Theme(
        name="corgi-light",
        primary="#9E3500",
        secondary="#005A8D",
        warning="#705300",
        error="#AE1232",
        success="#15662B",
        accent="#9E3500",
        foreground="#141414",
        background="#EBEBEB",
        surface="#F5F5F5",
        panel="#E0E0E0",
        boost="#EEDCC9",
        dark=False,
        variables={
            "ground": "#EBEBEB",
            "panel": "#F5F5F5",
            "elevated": "#E0E0E0",
            "ink": "#141414",
            "dim": "#4D4D4D",
            "text-muted": "#4D4D4D",
            "accent": "#9E3500",
            "source": "#005A8D",
            "ready": "#15662B",
            "warn": "#705300",
            "alert": "#AE1232",
            "track": "#B5B5B5",
            "border-control": "#666666",
            "selected": "#EEDCC9",
        },
    ),
    Theme(
        name="corgi-hc",
        primary="#FFA34D",
        secondary="#80E2FF",
        warning="#FFE252",
        error="#FF8FA0",
        success="#7CF59A",
        accent="#FFA34D",
        foreground="#FFFFFF",
        background="#000000",
        surface="#0E0E0E",
        panel="#1C1C1C",
        boost="#26170A",
        dark=True,
        variables={
            "ground": "#000000",
            "panel": "#0E0E0E",
            "elevated": "#1C1C1C",
            "ink": "#FFFFFF",
            "dim": "#D4D4D4",
            "text-muted": "#D4D4D4",
            "accent": "#FFA34D",
            "source": "#80E2FF",
            "ready": "#7CF59A",
            "warn": "#FFE252",
            "alert": "#FF8FA0",
            "track": "#666666",
            "border-control": "#B0B0B0",
            "selected": "#26170A",
        },
    ),
    # --- 2. Darkside (Dark / Daylight Studio Light / HC AAA) ---
    Theme(
        name="darkside",
        primary="#5AA9FF",
        secondary="#5CD6B5",
        warning="#F5C43D",
        error="#FF6370",
        success="#78DC6E",
        accent="#5AA9FF",
        foreground="#F2F2F2",
        background="#06080C",
        surface="#10151E",
        panel="#192130",
        boost="#142842",
        dark=True,
        variables={
            "ground": "#06080C",
            "panel": "#10151E",
            "elevated": "#192130",
            "ink": "#F2F2F2",
            "dim": "#A6A6A6",
            "text-muted": "#A6A6A6",
            "accent": "#5AA9FF",
            "source": "#5CD6B5",
            "ready": "#78DC6E",
            "warn": "#F5C43D",
            "alert": "#FF6370",
            "track": "#364459",
            "border-control": "#6E7C94",
            "selected": "#142842",
        },
    ),
    Theme(
        name="darkside-light",
        primary="#1155B8",
        secondary="#0B6859",
        warning="#7A5300",
        error="#B31B2C",
        success="#1F6B28",
        accent="#1155B8",
        foreground="#121212",
        background="#EAEAEA",
        surface="#F7F7F7",
        panel="#DCDCDC",
        boost="#C6DCF5",
        dark=False,
        variables={
            "ground": "#EAEAEA",
            "panel": "#F7F7F7",
            "elevated": "#DCDCDC",
            "ink": "#121212",
            "dim": "#4A4A4A",
            "text-muted": "#4A4A4A",
            "accent": "#1155B8",
            "source": "#0B6859",
            "ready": "#1F6B28",
            "warn": "#7A5300",
            "alert": "#B31B2C",
            "track": "#B3B3B3",
            "border-control": "#666666",
            "selected": "#C6DCF5",
        },
    ),
    Theme(
        name="darkside-hc",
        primary="#85C4FF",
        secondary="#7DF0CE",
        warning="#FFE066",
        error="#FF949E",
        success="#93F288",
        accent="#85C4FF",
        foreground="#FFFFFF",
        background="#000000",
        surface="#0A0F18",
        panel="#151E2E",
        boost="#0F223D",
        dark=True,
        variables={
            "ground": "#000000",
            "panel": "#0A0F18",
            "elevated": "#151E2E",
            "ink": "#FFFFFF",
            "dim": "#D4D4D4",
            "text-muted": "#D4D4D4",
            "accent": "#85C4FF",
            "source": "#7DF0CE",
            "ready": "#93F288",
            "warn": "#FFE066",
            "alert": "#FF949E",
            "track": "#666666",
            "border-control": "#B3B3B3",
            "selected": "#0F223D",
        },
    ),
    # --- 3. Ledger (Accounting Folio Light / Night-Desk Dark / HC Paper AAA) ---
    Theme(
        name="ledger",
        primary="#1D3E8F",
        secondary="#0A5961",
        warning="#734600",
        error="#A61C1C",
        success="#175C28",
        accent="#1D3E8F",
        foreground="#1A1A1A",
        background="#EFE8D8",
        surface="#F7F3E8",
        panel="#E5DCC8",
        boost="#DCD0B6",
        dark=False,
        variables={
            "ground": "#EFE8D8",
            "panel": "#F7F3E8",
            "elevated": "#E5DCC8",
            "ink": "#1A1A1A",
            "dim": "#4C4C4C",
            "text-muted": "#4C4C4C",
            "accent": "#1D3E8F",
            "source": "#0A5961",
            "ready": "#175C28",
            "warn": "#734600",
            "alert": "#A61C1C",
            "track": "#B5A78A",
            "border-control": "#6B6049",
            "selected": "#DCD0B6",
        },
    ),
    Theme(
        name="ledger-dark",
        primary="#7AA8FF",
        secondary="#63CFD6",
        warning="#F0BA46",
        error="#FF7575",
        success="#7AD689",
        accent="#7AA8FF",
        foreground="#F4F0E6",
        background="#14120E",
        surface="#201D17",
        panel="#2E2920",
        boost="#3B3221",
        dark=True,
        variables={
            "ground": "#14120E",
            "panel": "#201D17",
            "elevated": "#2E2920",
            "ink": "#F4F0E6",
            "dim": "#BDB39E",
            "text-muted": "#BDB39E",
            "accent": "#7AA8FF",
            "source": "#63CFD6",
            "ready": "#7AD689",
            "warn": "#F0BA46",
            "alert": "#FF7575",
            "track": "#544B3A",
            "border-control": "#918266",
            "selected": "#3B3221",
        },
    ),
    Theme(
        name="ledger-hc",
        primary="#0C2B78",
        secondary="#054A52",
        warning="#5E3800",
        error="#820A0A",
        success="#0B471A",
        accent="#0C2B78",
        foreground="#000000",
        background="#F5F5F5",
        surface="#FFFFFF",
        panel="#EAEAEA",
        boost="#E0E0E0",
        dark=False,
        variables={
            "ground": "#F5F5F5",
            "panel": "#FFFFFF",
            "elevated": "#EAEAEA",
            "ink": "#000000",
            "dim": "#333333",
            "text-muted": "#333333",
            "accent": "#0C2B78",
            "source": "#054A52",
            "ready": "#0B471A",
            "warn": "#5E3800",
            "alert": "#820A0A",
            "track": "#8C8C8C",
            "border-control": "#4A4A4A",
            "selected": "#E0E0E0",
        },
    ),
    # --- 4. Workbench (Carbon Slate Dark / Mirrored Neutral Light / HC AAA) ---
    Theme(
        name="workbench",
        primary="#6CA9FF",
        secondary="#55D4DE",
        warning="#F2BA41",
        error="#FF6B78",
        success="#57D494",
        accent="#6CA9FF",
        foreground="#F0F0F0",
        background="#0B0F19",
        surface="#121826",
        panel="#1C263B",
        boost="#1B2F4D",
        dark=True,
        variables={
            "ground": "#0B0F19",
            "panel": "#121826",
            "elevated": "#1C263B",
            "ink": "#F0F0F0",
            "dim": "#A8A8A8",
            "text-muted": "#A8A8A8",
            "accent": "#6CA9FF",
            "source": "#55D4DE",
            "ready": "#57D494",
            "warn": "#F2BA41",
            "alert": "#FF6B78",
            "track": "#364561",
            "border-control": "#6F83A6",
            "selected": "#1B2F4D",
        },
    ),
    Theme(
        name="workbench-light",
        primary="#1554B8",
        secondary="#0B6573",
        warning="#7D5000",
        error="#B51829",
        success="#126B3F",
        accent="#1554B8",
        foreground="#141414",
        background="#EAEAEA",
        surface="#F7F7F7",
        panel="#DEDEDE",
        boost="#C8DCFA",
        dark=False,
        variables={
            "ground": "#EAEAEA",
            "panel": "#F7F7F7",
            "elevated": "#DEDEDE",
            "ink": "#141414",
            "dim": "#4A4A4A",
            "text-muted": "#4A4A4A",
            "accent": "#1554B8",
            "source": "#0B6573",
            "ready": "#126B3F",
            "warn": "#7D5000",
            "alert": "#B51829",
            "track": "#B3B3B3",
            "border-control": "#666666",
            "selected": "#C8DCFA",
        },
    ),
    Theme(
        name="workbench-hc",
        primary="#8DC0FF",
        secondary="#7AEAF2",
        warning="#FFDA66",
        error="#FF96A0",
        success="#7AEBA8",
        accent="#8DC0FF",
        foreground="#FFFFFF",
        background="#000000",
        surface="#0D1321",
        panel="#17223B",
        boost="#122442",
        dark=True,
        variables={
            "ground": "#000000",
            "panel": "#0D1321",
            "elevated": "#17223B",
            "ink": "#FFFFFF",
            "dim": "#D4D4D4",
            "text-muted": "#D4D4D4",
            "accent": "#8DC0FF",
            "source": "#7AEAF2",
            "ready": "#7AEBA8",
            "warn": "#FFDA66",
            "alert": "#FF96A0",
            "track": "#666666",
            "border-control": "#B3B3B3",
            "selected": "#122442",
        },
    ),
    # --- 5. Blueprint (Prussian Cyanotype Dark / Diazo Whiteprint Light / HC AAA) ---
    Theme(
        name="blueprint",
        primary="#FF9E57",
        secondary="#6CE0F5",
        warning="#F2D14B",
        error="#FF8A95",
        success="#6FE0A0",
        accent="#FF9E57",
        foreground="#F2F7FC",
        background="#07182B",
        surface="#0D2440",
        panel="#143357",
        boost="#16385E",
        dark=True,
        variables={
            "ground": "#07182B",
            "panel": "#0D2440",
            "elevated": "#143357",
            "ink": "#F2F7FC",
            "dim": "#A6C2E0",
            "text-muted": "#A6C2E0",
            "accent": "#FF9E57",
            "source": "#6CE0F5",
            "ready": "#6FE0A0",
            "warn": "#F2D14B",
            "alert": "#FF8A95",
            "track": "#2C5582",
            "border-control": "#6796C9",
            "selected": "#16385E",
        },
    ),
    Theme(
        name="blueprint-light",
        primary="#9C3400",
        secondary="#085A73",
        warning="#6E4F00",
        error="#A61424",
        success="#116338",
        accent="#9C3400",
        foreground="#0D223B",
        background="#E6EFF8",
        surface="#F2F7FC",
        panel="#D8E6F5",
        boost="#C8DCF0",
        dark=False,
        variables={
            "ground": "#E6EFF8",
            "panel": "#F2F7FC",
            "elevated": "#D8E6F5",
            "ink": "#0D223B",
            "dim": "#334F70",
            "text-muted": "#334F70",
            "accent": "#9C3400",
            "source": "#085A73",
            "ready": "#116338",
            "warn": "#6E4F00",
            "alert": "#A61424",
            "track": "#9EB8D4",
            "border-control": "#4A6E94",
            "selected": "#C8DCF0",
        },
    ),
    Theme(
        name="blueprint-hc",
        primary="#FFB87D",
        secondary="#85EEFF",
        warning="#FFE46B",
        error="#FFA3AC",
        success="#8CF5B8",
        accent="#FFB87D",
        foreground="#FFFFFF",
        background="#000B17",
        surface="#06172B",
        panel="#0E2642",
        boost="#102B4A",
        dark=True,
        variables={
            "ground": "#000B17",
            "panel": "#06172B",
            "elevated": "#0E2642",
            "ink": "#FFFFFF",
            "dim": "#CCE4FF",
            "text-muted": "#CCE4FF",
            "accent": "#FFB87D",
            "source": "#85EEFF",
            "ready": "#8CF5B8",
            "warn": "#FFE46B",
            "alert": "#FFA3AC",
            "track": "#4D7DB0",
            "border-control": "#99C4F2",
            "selected": "#102B4A",
        },
    ),
)


PALETTES: dict[str, Palette] = {
    th.name: Palette(
        name=th.name,
        label=_THEME_META[th.name][0],
        note=_THEME_META[th.name][1],
        dark=th.dark,
        tokens=dict(th.variables),
        language=_THEME_META[th.name][2],
        polarity=_THEME_META[th.name][3],
    )
    for th in THEMES
}

ALL_PALETTE_NAMES: tuple[str, ...] = tuple(PALETTES.keys())


def parse_palette_key(name: str) -> tuple[str, str]:
    """Return `(language, polarity)` for any valid palette key, defaulting cleanly."""
    pal = PALETTES.get(name)
    if pal is None:
        return ("corgi", "dark")
    return (pal.language, pal.polarity)


def resolve_palette_key(language: str, polarity: str) -> str:
    """Resolve `(language, polarity)` to its registered theme key in `PALETTES`."""
    lang = language if language in LANGUAGE_ORDER else "corgi"
    mode = polarity if polarity in POLARITY_MODES else NATIVE_MODE[lang]
    if mode == NATIVE_MODE[lang]:
        return lang
    candidate = f"{lang}-{mode}"
    return candidate if candidate in PALETTES else lang


def next_language_key(current: str) -> str:
    """Cycle `t` through `LANGUAGE_ORDER` cleanly from any active polarity."""
    lang, _mode = parse_palette_key(current)
    idx = LANGUAGE_ORDER.index(lang)
    next_lang = LANGUAGE_ORDER[(idx + 1) % len(LANGUAGE_ORDER)]
    return resolve_palette_key(next_lang, NATIVE_MODE[next_lang])


def next_polarity_key(current: str) -> str:
    """Cycle `Alt+T` through `dark -> light -> hc` for the active language."""
    lang, mode = parse_palette_key(current)
    idx = POLARITY_MODES.index(mode)
    next_mode = POLARITY_MODES[(idx + 1) % len(POLARITY_MODES)]
    return resolve_palette_key(lang, next_mode)


def render_bar(
    value: float,
    maximum: float,
    form: str,
    width: int,
    filled_color: str,
    track_color: str,
) -> Text:
    """Render a fixed-width proportional bar (`block`, `braille`, or `line`).

    Obeys DATAVIZ.md Laws 1, 3, and 4:
      - Law 1 (greyscale distinct): `braille` uses `⣿`/`⡇` filled vs `⣀` unlit track.
      - Law 3 (microbar floor): any positive `value > 0` lights at least 1 sub-cell unit.
      - Law 4 (empty/zero safe): `<= 0` or `maximum <= 0` renders an inked unlit track.
    """
    w = max(0, int(width))
    out = Text()
    if w == 0:
        return out
    positive = value > 0 and maximum > 0
    frac = 0.0 if not positive else min(1.0, max(0.0, value / maximum))
    if form == "block":
        units = 0 if not positive else max(1, min(w * 8, round(w * 8 * frac)))
        full, rem = divmod(units, 8)
        if full:
            out.append("█" * full, style=filled_color)
        if rem:
            out.append(BLOCK_FRACTIONS[rem], style=filled_color)
        empty = w - full - (1 if rem else 0)
        if empty > 0:
            out.append("░" * empty, style=track_color)
    elif form == "braille":
        units = 0 if not positive else max(1, min(w * 2, round(w * 2 * frac)))
        full, rem = divmod(units, 2)
        if full:
            out.append("⣿" * full, style=filled_color)
        if rem:
            out.append("⡇", style=filled_color)
        empty = w - full - (1 if rem else 0)
        if empty > 0:
            out.append("⣀" * empty, style=track_color)
    elif form == "line":
        full = 0 if not positive else max(1, min(w, round(w * frac)))
        if full:
            out.append("━" * full, style=filled_color)
        empty = w - full
        if empty > 0:
            out.append("─" * empty, style=track_color)
    else:
        raise ValueError(f"Unknown bar form: {form}")
    return out


# Categorical glyph + semantic-role pairings (DATAVIZ Law 1 greyscale distinct + PALETTE >= 20 deg)
CATEGORY_STYLE_SLOTS: tuple[tuple[str, str], ...] = (
    ("█", "accent"),
    ("▓", "source"),
    ("▒", "ready"),
    ("░", "warn"),
    ("▪", "dim"),
)

_SPARK_RAMP: tuple[str, ...] = ("·", "▁", "▂", "▃", "▄", "▅", "▆", "▇", "█")


def resolve_dossier_tier(width: int, height: int = 34) -> str:
    """Resolve scale-responsive chart aperture (`S` | `M` | `L`) from Dossier pane size."""
    if width < 34 or height <= 18:
        return "S"
    if width >= 58 and height >= 26:
        return "L"
    return "M"


def category_slot(index: int, pal: Mapping[str, str]) -> tuple[str, str]:
    """Return `(glyph, color_hex)` for the `index`-th categorical series."""
    glyph, role = CATEGORY_STYLE_SLOTS[index % len(CATEGORY_STYLE_SLOTS)]
    return glyph, str(pal[role])


def render_stacked_composition(
    slices: Sequence[tuple[str, float]],
    width: int,
    pal: Mapping[str, str],
) -> Text:
    """Render a 1-row 100% stacked composition bar (DATAVIZ Laws 1, 3, 4)."""
    w = max(0, int(width))
    out = Text()
    if w == 0:
        return out
    positive = [(i, lbl, float(val)) for i, (lbl, val) in enumerate(slices) if val > 0]
    total = sum(v for _, _, v in positive)
    if not positive or total <= 0:
        out.append("·" * w, style=str(pal["track"]))
        return out

    # Allocate exact integer cells summing to `w` with Law 3 1-cell floor when space allows
    raw = [w * (v / total) for _, _, v in positive]
    counts = [int(x) for x in raw]
    if w >= len(positive):
        for idx in range(len(counts)):
            if counts[idx] == 0:
                counts[idx] = 1
    diff = w - sum(counts)
    if diff > 0:
        order = sorted(range(len(raw)), key=lambda i: raw[i] - int(raw[i]), reverse=True)
        for i in order[:diff]:
            counts[i] += 1
    elif diff < 0:
        # Trim largest buckets down while preserving >= 1 where possible
        for _ in range(-diff):
            best = max(range(len(counts)), key=lambda i: counts[i])
            if counts[best] > 0:
                counts[best] -= 1

    for pos_idx, (orig_i, _lbl, _val) in enumerate(positive):
        c = counts[pos_idx]
        if c <= 0:
            continue
        glyph, color = category_slot(orig_i, pal)
        out.append(glyph * c, style=color)
    return out


def render_recency_spark(
    mtimes: Sequence[float],
    width: int,
    pal: Mapping[str, str],
    *,
    now: float | None = None,
    window_days: int = 30,
) -> Text:
    """Render a fixed-window file-activity sparkline (DATAVIZ Laws 3 & 4, explicit window)."""
    w = max(6, min(30, int(width)))
    out = Text()
    now_ts = time.time() if now is None else float(now)
    span_sec = max(1.0, float(window_days) * 86400.0)
    start_ts = now_ts - span_sec

    bins = [0] * w
    recent_n = 0
    older_n = 0
    for ts in mtimes:
        if ts is None or ts <= 0:
            continue
        if ts < start_ts:
            older_n += 1
            continue
        frac = min(0.999999, max(0.0, (ts - start_ts) / span_sec))
        b_idx = int(frac * w)
        bins[b_idx] += 1
        recent_n += 1

    peak = max(bins) if bins else 0
    for b_idx, cnt in enumerate(bins):
        if cnt <= 0 or peak <= 0:
            out.append(_SPARK_RAMP[0], style=str(pal["track"]))
        else:
            lvl = max(1, min(len(_SPARK_RAMP) - 1, round((cnt / peak) * (len(_SPARK_RAMP) - 1))))
            col = str(pal["accent"]) if cnt == peak else str(pal["source"])
            out.append(_SPARK_RAMP[lvl], style=col)

    out.append(f" {recent_n:,}/{window_days}d", style=str(pal["dim"]))
    if older_n > 0:
        out.append(f" (+{older_n:,} old)", style=str(pal["dim"]))
    return out


def render_byte_profile_bar(
    printable_pct: float,
    nul_pct: float,
    high_pct: float,
    entropy: float,
    verdict: str,
    width: int,
    pal: Mapping[str, str],
    *,
    tier: str = "M",
) -> Text:
    """Render a 1-row binary byte-class bar (TXT/NUL/BIN) + Shannon entropy readout."""
    out = Text()
    ent_color = str(pal["warn"]) if entropy >= 7.2 else (str(pal["source"]) if entropy >= 4.5 else str(pal["ready"]))
    if tier == "S" or width < 32:
        out.append(f"H={entropy:.2f}/8 ", style=f"bold {ent_color}")
        out.append(verdict, style=str(pal["dim"]))
        return out

    bar_w = max(10, min(28, width - 22))
    slices = [
        ("TXT", max(0.0, printable_pct)),
        ("BIN", max(0.0, high_pct)),
        ("NUL", max(0.0, nul_pct)),
    ]
    total = sum(v for _, v in slices)
    if total <= 0:
        out.append("·" * bar_w, style=str(pal["track"]))
    else:
        # Custom semantic role mapping for binary inspection: TXT=ready █, BIN=accent ▓, NUL=dim ░
        raw = [bar_w * (v / total) for _, v in slices]
        counts = [int(x) for x in raw]
        active = [i for i, (_, v) in enumerate(slices) if v > 0]
        if bar_w >= len(active):
            for i in active:
                if counts[i] == 0:
                    counts[i] = 1
        diff = bar_w - sum(counts)
        if diff > 0:
            order = sorted(active, key=lambda i: raw[i] - int(raw[i]), reverse=True)
            for i in order[:diff]:
                counts[i] += 1
        elif diff < 0:
            for _ in range(-diff):
                best = max(active, key=lambda i: counts[i])
                if counts[best] > 0:
                    counts[best] -= 1
        styles = (
            ("█", str(pal["ready"])),
            ("▓", str(pal["accent"])),
            ("░", str(pal["dim"])),
        )
        for i, c in enumerate(counts):
            if c > 0:
                g, col = styles[i]
                out.append(g * c, style=col)

    out.append(f" H={entropy:.2f}/8 ", style=f"bold {ent_color}")
    out.append(verdict, style=str(pal["dim"]))
    return out
