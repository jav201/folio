from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    label: str
    note: str
    dark: bool
    tokens: dict[str, str]


PALETTES = {
    "atlas": Palette("Atlas", "Current botanical ground with teal actions", True, {
        "ground": "#0D1815", "panel": "#12251F", "ink": "#D8D5C8", "dim": "#87928B",
        "accent": "#37B8A5", "source": "#7DA7D9", "derived": "#C0A0D8", "ready": "#8FBD78",
        "warn": "#D99A2B", "alert": "#E0645F", "track": "#30453D", "selected": "#18352E",
    }),
    "nord": Palette("Nord", "Muted blue-grey with restrained semantic color", True, {
        "ground": "#2E3440", "panel": "#3B4252", "ink": "#ECEFF4", "dim": "#A9B4C3",
        "accent": "#96C8D4", "source": "#9BB8D6", "derived": "#D0AED8", "ready": "#A3BE8C",
        "warn": "#EBCB8B", "alert": "#EFA0A6", "track": "#4C566A", "selected": "#434C5E",
    }),
    "corgi": Palette("Corgi", "Graphite and aluminium with functional orange", True, {
        "ground": "#0D0D0D", "panel": "#1C1C1C", "ink": "#F2F2F2", "dim": "#A3A3A3",
        "accent": "#FF8A3D", "source": "#82B7D9", "derived": "#C8A3D8", "ready": "#A6C98A",
        "warn": "#FFB000", "alert": "#FF6B5E", "track": "#3A3A3A", "selected": "#2A241C",
    }),
    "darkside": Palette("Darkside", "Neutral information with blue reserved for action", True, {
        "ground": "#000000", "panel": "#121212", "ink": "#F5F5F5", "dim": "#989898",
        "accent": "#4D9FFF", "source": "#B9C0C8", "derived": "#B8B8C8", "ready": "#B8B8B8",
        "warn": "#FFD230", "alert": "#FF6B62", "track": "#363636", "selected": "#182A3A",
    }),
    "ledger": Palette("Ledger", "Paper ground with dark ink and navy actions", False, {
        "ground": "#E9E1CF", "panel": "#F2ECDD", "ink": "#1C1A15", "dim": "#635E52",
        "accent": "#2B3A67", "source": "#285E8E", "derived": "#73538C", "ready": "#3F6C45",
        "warn": "#85550F", "alert": "#A8261F", "track": "#C4B99F", "selected": "#D7CFBC",
    }),
}
