"""Visual palettes (Corgi default, Darkside, Ledger) and proportional density bars."""
from __future__ import annotations

from dataclasses import dataclass

from rich.text import Text

BAR_FORMS = ("block", "braille", "line")
BLOCK_FRACTIONS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")


@dataclass(frozen=True, slots=True)
class Palette:
    name: str
    label: str
    note: str
    dark: bool
    tokens: dict[str, str]


PALETTES: dict[str, Palette] = {
    "corgi": Palette(
        name="corgi",
        label="Corgi",
        note="Graphite ground with functional orange actions",
        dark=True,
        tokens={
            "ground": "#0D0D0D",
            "panel": "#1A1A1A",
            "elevated": "#242424",
            "ink": "#F2F2F2",
            "dim": "#A0A0A0",
            "accent": "#FF8A3D",
            "source": "#5CB8E4",
            "ready": "#7BC96F",
            "warn": "#FFB000",
            "alert": "#FF5C5C",
            "track": "#3A3A3A",
            "selected": "#2D2118",
        },
    ),
    "darkside": Palette(
        name="darkside",
        label="Darkside",
        note="OLED black with electric blue reserved for action",
        dark=True,
        tokens={
            "ground": "#05070A",
            "panel": "#10141B",
            "elevated": "#18202B",
            "ink": "#F0F4F8",
            "dim": "#909BA8",
            "accent": "#4D9FFF",
            "source": "#6BD4B1",
            "ready": "#7FD47A",
            "warn": "#F5C43D",
            "alert": "#FF6363",
            "track": "#2C3645",
            "selected": "#14273E",
        },
    ),
    "ledger": Palette(
        name="ledger",
        label="Ledger",
        note="Warm archival paper with dark ink and navy actions",
        dark=False,
        tokens={
            "ground": "#EAE2D0",
            "panel": "#F4EFE2",
            "elevated": "#DFD5BF",
            "ink": "#1C1A15",
            "dim": "#5E584B",
            "accent": "#23438C",
            "source": "#1B6B6B",
            "ready": "#2B6E3A",
            "warn": "#9A5B00",
            "alert": "#B32424",
            "track": "#BDB29B",
            "selected": "#D3C8B0",
        },
    ),
}

PALETTE_ORDER = ("corgi", "darkside", "ledger")


def render_bar(
    value: float,
    maximum: float,
    form: str,
    width: int,
    filled_color: str,
    track_color: str,
) -> Text:
    """Render a fixed-width proportional bar (`block`, `braille`, or `line`)."""
    frac = 0.0 if maximum <= 0 else min(1.0, max(0.0, value / maximum))
    out = Text()
    if form == "block":
        units = round(width * 8 * frac)
        full, rem = divmod(units, 8)
        out.append("█" * full, style=filled_color)
        if rem:
            out.append(BLOCK_FRACTIONS[rem], style=filled_color)
        out.append("░" * (width - full - bool(rem)), style=track_color)
    elif form == "braille":
        units = round(width * 2 * frac)
        full, rem = divmod(units, 2)
        out.append("⣿" * full, style=filled_color)
        if rem:
            out.append("⡇", style=filled_color)
        out.append("⣿" * (width - full - bool(rem)), style=track_color)
    elif form == "line":
        full = round(width * frac)
        out.append("━" * full, style=filled_color)
        out.append("─" * (width - full), style=track_color)
    else:
        raise ValueError(f"Unknown bar form: {form}")
    return out
