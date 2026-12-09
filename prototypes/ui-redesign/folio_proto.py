"""THROWAWAY: folio Round 1 UI redesign prototype — 3 radically different layouts.

Run interactively:
    python prototypes/ui-redesign/folio_proto.py --variant A
    (Press F1 / F2 / F3 to switch between Variants A, B, C live; q quits.)

Capture headless SVGs + economy metrics:
    python prototypes/ui-redesign/folio_proto.py shot --out prototypes/ui-redesign/captures/svg
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.events import Resize
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, Footer, Input, Static

# ---------------------------------------------------------------------------
# Palettes (one dedicated visual language per variant; all accents HLS s>=0.15)
# ---------------------------------------------------------------------------

VARIANT_PALETTES: dict[str, dict[str, str | bool]] = {
    "A": {
        # Corgi Engineering — graphite + aluminium + functional orange
        "name": "corgi",
        "label": "Corgi",
        "dark": True,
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
    "B": {
        # Darkside — OLED black + calm neutral ink + electric blue reserved for action
        "name": "darkside",
        "label": "Darkside",
        "dark": True,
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
    "C": {
        # Ledger — warm archival paper ground + dark ink + navy action
        "name": "ledger",
        "label": "Ledger",
        "dark": False,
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
}

BLOCK_FRACTIONS = ("", "▏", "▎", "▍", "▌", "▋", "▊", "▉")


def render_bar(value: float, maximum: float, form: str, width: int, filled: str, track: str) -> Text:
    frac = 0.0 if maximum <= 0 else min(1.0, max(0.0, value / maximum))
    out = Text()
    if form == "braille":
        units = round(width * 2 * frac)
        full, rem = divmod(units, 2)
        out.append("⣿" * full, style=filled)
        if rem:
            out.append("⡇", style=filled)
        out.append("⣿" * (width - full - bool(rem)), style=track)
    elif form == "block":
        units = round(width * 8 * frac)
        full, rem = divmod(units, 8)
        out.append("█" * full, style=filled)
        if rem:
            out.append(BLOCK_FRACTIONS[rem], style=filled)
        out.append("░" * (width - full - bool(rem)), style=track)
    else:
        full = round(width * frac)
        out.append("━" * full, style=filled)
        out.append("─" * (width - full), style=track)
    return out


def clip(value: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(value) <= width:
        return value.ljust(width)
    if width <= 3:
        return value[:width]
    return value[: width - 1] + "…"


def fmt_bytes(size: int | None) -> str:
    if size is None:
        return "—"
    if size >= 1024**3:
        return f"{size / 1024**3:.2f} GB"
    if size >= 1024**2:
        return f"{size / 1024**2:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


# ---------------------------------------------------------------------------
# Realistic domain fixture (Windows-first project folders, zero personal info)
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    uid: str
    name: str
    kind: str  # "folder" | "file"
    path: str
    files: int
    size: int | None
    modified: str
    filetype: str
    state: str = "fresh"  # "fresh" | "partial" | "denied" | "encrypted"
    matches: int = 0
    children: list[Entry] = field(default_factory=list)
    profile: list[tuple[str, int]] = field(default_factory=list)
    head: list[str] = field(default_factory=list)
    tail: list[str] = field(default_factory=list)
    hex_preview: list[str] = field(default_factory=list)


def build_fixture() -> Entry:
    return Entry(
        uid="root",
        name="EV_MOTOR_2026",
        kind="folder",
        path=r"D:\Projects\EV_MOTOR_2026",
        files=3548,
        size=int(2.24 * 1024**3),
        modified="Today 14:32",
        filetype="Folder",
        profile=[("BIN / HEX / S19", 1472), ("Office / PDF", 902), ("A2L / Source", 716), ("CSV / Data", 458)],
        children=[
            Entry(
                uid="calibration",
                name="calibration",
                kind="folder",
                path=r"D:\Projects\EV_MOTOR_2026\calibration",
                files=1284,
                size=int(382.0 * 1024**2),
                modified="Today 14:21",
                filetype="Folder",
                matches=24,
                profile=[("Office / PDF", 412), ("A2L / Source", 308), ("CSV / Data", 296), ("Other", 268)],
                children=[
                    Entry(
                        uid="a2l",
                        name="torque_map_v4.a2l",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\calibration\torque_map_v4.a2l",
                        files=1,
                        size=int(4.8 * 1024**2),
                        modified="Today 13:47",
                        filetype="A2L",
                        matches=14,
                        head=[
                            "0001  ASAP2_VERSION 1 71",
                            "0002  /begin PROJECT EV_DRIVE_CTRL",
                            "0003    /begin CHARACTERISTIC TORQUE_LIM_MAX",
                            '0004      "Peak shaft torque limit (Nm)"',
                            "0005      VALUE 0x8004A120 __SWORD_S 0 NO_COMPU",
                        ],
                        tail=[
                            "9412    /end GROUP",
                            "9413    /begin RECORD_LAYOUT RL_TORQUE_CURVE",
                            "9414      AXIS_PTS_X 1 SWORD INDEX_INCR DIRECT",
                            "9415    /end MODULE",
                            "9416  /end PROJECT",
                        ],
                    ),
                    Entry(
                        uid="xlsx",
                        name="measurements_torque.xlsx",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\calibration\measurements_torque.xlsx",
                        files=1,
                        size=int(18.6 * 1024**2),
                        modified="Today 14:21",
                        filetype="XLSX",
                        matches=6,
                        head=[
                            "Sheet: Dyno_Run_04 (324 rows x 12 cols)",
                            "rpm    | torque_nm | stator_c | rotor_c | v_dc",
                            "1500   | 242.4     | 68.1     | 79.4    | 398.2",
                            "3000   | 240.8     | 74.9     | 88.2    | 396.5",
                        ],
                        tail=[
                            "6000   | 168.0     | 91.2     | 114.6   | 391.0",
                            "Summary: peak_torque=242.4 Nm · margin=+4.2%",
                        ],
                    ),
                    Entry(
                        uid="csv",
                        name="old_calculations.csv",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\calibration\old_calculations.csv",
                        files=1,
                        size=int(2.1 * 1024**2),
                        modified="Yesterday",
                        filetype="CSV",
                        matches=0,
                        head=["ts_ms,iq_a,id_a,torque_est_nm", "0,12.4,-2.1,18.2", "10,48.1,-8.4,71.6"],
                        tail=["9840,140.2,-38.0,210.4", "9850,139.8,-37.9,209.9"],
                    ),
                    Entry(
                        uid="docx",
                        name="Torque_review_notes.docx",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\calibration\Torque_review_notes.docx",
                        files=1,
                        size=int(1.3 * 1024**2),
                        modified="Today 13:47",
                        filetype="DOCX",
                        matches=4,
                        head=[
                            "1. Scope: Thermal derating curve verification",
                            "2. Action: Cap TORQUE_LIM_MAX above 115 C rotor",
                            "3. Sign-off: Pending dyno validation pack v4.2",
                        ],
                        tail=["Appendix B: Calibration sign-off checklist (7/8 OK)"],
                    ),
                ],
            ),
            Entry(
                uid="firmware",
                name="firmware",
                kind="folder",
                path=r"D:\Projects\EV_MOTOR_2026\firmware",
                files=1472,
                size=int(1.07 * 1024**3),
                modified="Today 11:08",
                filetype="Folder",
                state="partial",
                matches=11,
                profile=[("BIN / HEX / S19", 1024), ("Config", 248), ("Docs", 200)],
                children=[
                    Entry(
                        uid="bin",
                        name="torque_ctrl_image.bin",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\firmware\torque_ctrl_image.bin",
                        files=1,
                        size=int(32.0 * 1024**2),
                        modified="Today 11:08",
                        filetype="BIN · binary",
                        matches=8,
                        hex_preview=[
                            "000000  4D 5A 90 00 03 00 00 00  MZ......",
                            "000010  54 4F 52 51 55 45 5F 43  TORQUE_C",
                            "000020  41 4C 5F 56 34 2E 32 00  AL_V4.2.",
                            "001A40  74 00 6F 00 72 00 71 00  t.o.r.q.",
                            "001A48  75 00 65 00 5F 00 6C 00  u.e._.l.",
                            "1FFFE0  49 4D 49 54 00 43 53 55  IMIT.CSU",
                        ],
                    ),
                    Entry(
                        uid="s19",
                        name="bootloader_v42.s19",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\firmware\bootloader_v42.s19",
                        files=1,
                        size=int(2.4 * 1024**2),
                        modified="Today 10:15",
                        filetype="S19",
                        matches=3,
                        head=[
                            "S00F0000626F6F746C6F616465722E733139A1",
                            "S3158000000000040020510100807301008075010080B2",
                            "S3158000001077010080790100807B0100800000000050",
                        ],
                        tail=["S7058000005129"],
                    ),
                    Entry(
                        uid="hex",
                        name="inverter_stage2.hex",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\firmware\inverter_stage2.hex",
                        files=1,
                        size=int(6.2 * 1024**2),
                        modified="2 days ago",
                        filetype="HEX",
                        matches=0,
                        head=[":0200000480007A", ":1000000020000400800001518000017380000175A2"],
                        tail=[":00000001FF"],
                    ),
                ],
            ),
            Entry(
                uid="reports",
                name="reports",
                kind="folder",
                path=r"D:\Projects\EV_MOTOR_2026\reports",
                files=486,
                size=int(640.0 * 1024**2),
                modified="Yesterday",
                filetype="Folder",
                matches=4,
                profile=[("PDF", 302), ("DOCX", 96), ("PPTX", 61), ("Other", 27)],
                children=[
                    Entry(
                        uid="pdf_ok",
                        name="validation_torque_2026.pdf",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\reports\validation_torque_2026.pdf",
                        files=1,
                        size=int(22.4 * 1024**2),
                        modified="Yesterday",
                        filetype="PDF · 48 pages",
                        matches=4,
                        head=["Page 1: Full-load thermal validation summary", "Page 14: Peak torque envelope passed (+4.2% margin)"],
                        tail=["Page 48: Approved for release candidate RC2"],
                    ),
                    Entry(
                        uid="pdf_enc",
                        name="supplier_encrypted.pdf",
                        kind="file",
                        path=r"D:\Projects\EV_MOTOR_2026\reports\supplier_encrypted.pdf",
                        files=1,
                        size=int(4.1 * 1024**2),
                        modified="12 Nov 2026",
                        filetype="PDF · encrypted",
                        state="encrypted",
                    ),
                ],
            ),
            Entry(
                uid="restricted",
                name="restricted_audit",
                kind="folder",
                path=r"D:\Projects\EV_MOTOR_2026\restricted_audit",
                files=0,
                size=None,
                modified="—",
                filetype="Folder",
                state="denied",
            ),
        ],
    )


BOOKMARKS = [
    ("1", "EV_MOTOR_2026", r"D:\Projects\EV_MOTOR_2026"),
    ("2", "s19_app", r"D:\Repos\s19_app"),
    ("3", "Releases_2026", r"D:\Archive\Releases_2026"),
    ("4", "Downloads", r"C:\Users\eng\Downloads"),
]

TARGET_FOLDER_FILES = [
    ("release_v4.1_pack.zip", "148.2 MB", "18 Nov 2026"),
    ("Torque_review_notes.docx", "1.1 MB", "19 Nov 2026  ! collision"),
    ("dyno_baseline_2025.xlsx", "12.4 MB", "03 Nov 2026"),
    ("checksums_rc1.sha256", "4.2 KB", "19 Nov 2026"),
    ("README_HANDOFF.md", "8.6 KB", "19 Nov 2026"),
]


# ---------------------------------------------------------------------------
# Safe Reviewed Copy/Move Modal (shared across all 3 variants)
# ---------------------------------------------------------------------------

class OperationReviewModal(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("c", "commit", "Copy"),
    ]

    def __init__(self, verb: str, entries: list[Entry], dest: str) -> None:
        super().__init__()
        self.verb = verb
        self.entries = entries
        self.dest = dest

    def compose(self) -> ComposeResult:
        total = sum(e.size or 0 for e in self.entries)
        with Vertical(id="op-dialog"):
            yield Static(f" {self.verb} · REVIEW OPERATION PLAN", id="op-title")
            yield Static(
                f" {len(self.entries)} sources · {fmt_bytes(total)} · 1 collision -> KEEP BOTH · 0 overwrites",
                id="op-summary",
            )
            body = Text()
            body.append("01 · SOURCES\n", style="bold")
            for item in self.entries:
                body.append(f"  ✓ {item.name:<28} {fmt_bytes(item.size):>9}  ")
                body.append(f"{item.path}\n", style="dim")
            body.append("\n02 · DESTINATION\n", style="bold")
            body.append(f"  {self.dest}  ")
            body.append("(existing · free space checked before write)\n", style="dim")
            body.append("\n03 · COLLISION POLICY\n", style="bold")
            body.append("  ! Torque_review_notes.docx already exists in destination\n")
            body.append("  KEEP BOTH (default) -> Torque_review_notes - copy.docx\n", style="bold")
            body.append("\n04 · SAFETY PREFLIGHT\n", style="bold")
            body.append("  ✓ All sources readable · 0 overwrites · 0 permanent deletions\n")
            with VerticalScroll(id="op-scroll"):
                yield Static(body, id="op-body")
            with Horizontal(id="op-buttons"):
                yield Button(f"c  Commit {self.verb.lower()} ({len(self.entries)})", id="op-commit", variant="primary", compact=True)
                yield Button("esc  Cancel", id="op-cancel", compact=True)

    def action_commit(self) -> None:
        self.app.log_event(f"{self.verb} preview confirmed · {len(self.entries)} items -> {self.dest}")
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "op-commit":
            self.action_commit()
        else:
            self.action_cancel()


# ---------------------------------------------------------------------------
# Command Palette Provider (first-class discoverability)
# ---------------------------------------------------------------------------

class FolioProtoCommands(Provider):
    def _items(self) -> list[tuple[str, str, object]]:
        app: FolioProtoApp = self.screen.app  # type: ignore[assignment]
        return [
            ("Variant A: Station Bench (Corgi)", "Top bookmark strip + split inspector + braille bars", lambda: app.switch_variant("A")),
            ("Variant B: Folio Rail (Darkside)", "Left pinned/recents/queue dock + table + eighth-block bars", lambda: app.switch_variant("B")),
            ("Variant C: Ledger Twin-Deck (Light)", "Dual-pane transfer + toggleable preview + hairline bars", lambda: app.switch_variant("C")),
            ("Filter files (/)", "Focus instant filename/path filter", app.action_focus_filter),
            ("Copy path (y)", "Copy selected or marked paths to clipboard", app.action_copy_path),
            ("Open file (e)", "Launch selected file with OS default app", app.action_open_os),
            ("Open folder in Explorer/FM (x)", "Reveal selected folder in OS file manager", app.action_reveal_fm),
            ("Open terminal here (!)", "Launch shell in selected folder", app.action_open_shell),
            ("Copy marked / selected (c)", "Open pre-flight Copy review modal", app.action_copy_op),
            ("Move marked / selected (m)", "Open pre-flight Move review modal", app.action_move_op),
        ]

    async def discover(self) -> Hits:
        for title, help_text, cb in self._items():
            yield DiscoveryHit(title, cb, help=help_text)

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for title, help_text, cb in self._items():
            score = matcher.match(title)
            if score > 0:
                yield Hit(score, matcher.highlight(title), cb, help=help_text)


# ---------------------------------------------------------------------------
# Reusable Focusable Widgets (shared state, distinct visual rendering per variant)
# ---------------------------------------------------------------------------

class FileTreeWidget(Static):
    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
        Binding("left", "collapse_node", "Collapse", show=False),
        Binding("right", "expand_node", "Expand", show=False),
        Binding("space", "toggle_mark", "Mark"),
        Binding("enter", "inspect", "Inspect"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.rows: list[tuple[Entry, int, int]] = []

    def rebuild(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        self.rows = []
        q = app.filter_query.strip().casefold()

        def matches_subtree(node: Entry) -> bool:
            if not q:
                return True
            if q in node.name.casefold() or node.matches > 0:
                return True
            return any(matches_subtree(c) for c in node.children)

        def walk(node: Entry, depth: int, sib_max: int) -> None:
            if not matches_subtree(node):
                return
            self.rows.append((node, depth, sib_max))
            if node.uid not in app.expanded and not q:
                return
            kids = [c for c in node.children if matches_subtree(c)]
            kmax = max((c.size or 0 for c in kids), default=1)
            for child in kids:
                walk(child, depth + 1, kmax)

        walk(app.root, 0, max(1, app.root.size or 1))
        if self.rows:
            app.cursor = max(0, min(len(self.rows) - 1, app.cursor))
        else:
            app.cursor = 0
        self.refresh()

    def current_entry(self) -> Entry | None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        if not self.rows:
            return None
        return self.rows[min(app.cursor, len(self.rows) - 1)][0]

    def action_prev_row(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        if self.rows:
            app.cursor = max(0, app.cursor - 1)
            app.sync_all()

    def action_next_row(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        if self.rows:
            app.cursor = min(len(self.rows) - 1, app.cursor + 1)
            app.sync_all()

    def action_collapse_node(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur and cur.uid in app.expanded:
            app.expanded.remove(cur.uid)
            app.sync_all()

    def action_expand_node(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur and cur.children:
            app.expanded.add(cur.uid)
            app.sync_all()

    def action_toggle_mark(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur and cur.uid != "root":
            if cur.uid in app.marked:
                app.marked.remove(cur.uid)
            else:
                app.marked.add(cur.uid)
            app.log_event(f"{len(app.marked)} item(s) marked")
            app.sync_all()

    def action_inspect(self) -> None:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        app.action_toggle_preview()

    def render(self) -> Text:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        variant = app.variant
        w = max(24, self.size.width)
        h = max(3, self.size.height)
        bar_form = {"A": "braille", "B": "block", "C": "line"}[variant]
        narrow = app.size.width < 100
        q_active = bool(app.filter_query.strip())

        out = Text(no_wrap=True, overflow="crop")
        # Adaptive column layout based on ACTUAL pane width `w` (never wraps!)
        if w < 44:
            col_mode = "tiny"
            hdr_right = f"{'HITS' if q_active else 'SIZE':>9}"
        elif variant == "A":
            col_mode = "A_wide" if w >= 58 else "compact_bar"
            if col_mode == "A_wide":
                hdr_right = f"{'WEIGHT':<10}  {'FILES':>6}  {'SIZE':>9}" + (f"  {'HITS':>4}" if q_active else "")
            else:
                hdr_right = f"{'WEIGHT':<8}  {'SIZE':>9}"
        elif variant == "B":
            if w >= 72:
                col_mode = "B_full"
                hdr_right = f"{'SCALE':<8}  {'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<10}"
            elif w >= 50:
                col_mode = "B_med"
                hdr_right = f"{'SCALE':<8}  {'TYPE':<6}  {'SIZE':>9}"
            else:
                col_mode = "compact_bar"
                hdr_right = f"{'SCALE':<8}  {'SIZE':>9}"
        else:
            if w >= 56:
                col_mode = "C_wide"
                hdr_right = f"{'SHARE':<8}  {'SIZE':>9}  {'MODIFIED':<10}"
            else:
                col_mode = "compact_bar"
                hdr_right = f"{'SHARE':<8}  {'SIZE':>9}"

        hdr_left = "  SOURCE TREE · o NAME A-Z" if variant != "B" else "  NAME"
        if len(hdr_left) + len(hdr_right) + 2 > w:
            hdr_left = "  ITEMS"
        out.append(hdr_left, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_left) - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        if not self.rows:
            out.append("\n  No matching files or folders.\n", style=f"bold {pal['warn']}")
            out.append("  Press Esc to clear the active filter.", style=str(pal["dim"]))
            return out

        visible = h - 1
        offset = max(0, min(app.cursor - visible + 1, max(0, len(self.rows) - visible)))
        if app.cursor < offset:
            offset = app.cursor

        for idx in range(offset, min(len(self.rows), offset + visible)):
            node, depth, sib_max = self.rows[idx]
            selected = idx == app.cursor
            is_marked = node.uid in app.marked
            ptr = "▸ " if selected else "  "
            mk = "* " if is_marked else "  "
            exp = "▾ " if (node.children and (node.uid in app.expanded or q_active)) else ("▸ " if node.children else "  ")
            indent = "  " * depth
            err = " !" if node.state in {"denied", "encrypted"} else ""
            prefix = ptr + mk + indent + exp

            name_w = max(8, w - len(prefix) - len(hdr_right) - 2 - len(err))
            row = Text(no_wrap=True, overflow="crop")
            row.append(prefix, style=str(pal["accent"]) if selected else str(pal["dim"]))
            row.append(clip(node.name, name_w))
            if err:
                row.append(err, style=f"bold {pal['alert']}")
            row.append("  ")

            bar_fg = str(pal["accent"] if selected else pal["source"])
            bar_bg = str(pal["track"])
            if col_mode == "tiny":
                val = str(node.matches) if q_active else fmt_bytes(node.size)
                row.append(f"{val:>9}", style=str(pal["accent"] if q_active and node.matches else pal["source"]))
            elif col_mode == "A_wide":
                row.append_text(render_bar(node.size or 0, sib_max, bar_form, 10, bar_fg, bar_bg))
                row.append(f"  {node.files:>6,}  {fmt_bytes(node.size):>9}")
                if q_active:
                    row.append(f"  {node.matches:>4}", style=f"bold {pal['accent']}")
            elif col_mode == "B_full":
                row.append_text(render_bar(node.size or 0, sib_max, bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {clip(node.filetype.split(' ')[0], 6)}  {fmt_bytes(node.size):>9}  {clip(node.modified, 10)}")
            elif col_mode == "B_med":
                row.append_text(render_bar(node.size or 0, sib_max, bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {clip(node.filetype.split(' ')[0], 6)}  {fmt_bytes(node.size):>9}")
            elif col_mode == "C_wide":
                row.append_text(render_bar(node.size or 0, sib_max, bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {fmt_bytes(node.size):>9}  {clip(node.modified, 10)}")
            else:
                row.append_text(render_bar(node.size or 0, sib_max, bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {fmt_bytes(node.size):>9}")

            if selected:
                bg = str(pal["selected"])
                fg = str(pal["accent"] if self.has_focus else pal["ink"])
                row.stylize(f"bold {fg} on {bg}")
            elif node.state in {"denied", "encrypted"}:
                row.stylize(str(pal["alert"]))
            elif node.state == "partial":
                row.stylize(str(pal["dim"]))
            out.append_text(row)
            if idx < min(len(self.rows), offset + visible) - 1:
                out.append("\n")
        return out


class QuickDockWidget(Static):
    """Variant B left quick-access sidebar: Pinned bookmarks, Recents, Marked queue."""
    can_focus = True
    BINDINGS = [
        Binding("1", "jump_bm('1')", "Pin 1", show=False),
        Binding("2", "jump_bm('2')", "Pin 2", show=False),
        Binding("3", "jump_bm('3')", "Pin 3", show=False),
        Binding("4", "jump_bm('4')", "Pin 4", show=False),
    ]

    def action_jump_bm(self, key: str) -> None:
        self.app.log_event(f"Switched root to bookmark [{key}]")  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(16, self.size.width - 1)
        out = Text()
        out.append("PINNED FOLDERS\n", style=f"bold {pal['dim']}")
        for idx, (k, label, _path) in enumerate(BOOKMARKS):
            active = idx == 0
            line = f"[{k}] {clip(label, w - 5).rstrip()}\n"
            out.append(line, style=f"bold {pal['accent']} on {pal['selected']}" if active else str(pal["ink"]))
        out.append("\nRECENT ROOTS\n", style=f"bold {pal['dim']}")
        for label in ("traza-lenses", "doc-extractor", "dyno_2026_q4"):
            out.append(f"  {clip(label, w - 3).rstrip()}\n", style=str(pal["dim"]))
        out.append(f"\nMARKED QUEUE ({len(app.marked)})\n", style=f"bold {pal['accent']}")
        if app.marked:
            for uid in sorted(app.marked)[:4]:
                node = app.find_entry(uid)
                if node:
                    out.append(f"  * {clip(node.name, w - 5).rstrip()}\n", style=str(pal["ink"]))
            out.append("  c Copy  m Move\n", style=str(pal["source"]))
            out.append("  y Copy paths", style=str(pal["source"]))
        else:
            out.append("  Space marks items\n  across folders", style=str(pal["dim"]))
        return out


class InspectorWidget(Static):
    """Live Inspector / Preview / Dual-Target right pane (adapts per variant)."""
    can_focus = True

    def render(self) -> Text:
        app: FolioProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        variant = app.variant
        bar_form = {"A": "braille", "B": "block", "C": "line"}[variant]
        w = max(24, self.size.width - 2)
        node = app.selected_entry()
        out = Text()

        # Variant C Dual-Pane Target mode (when not toggled to preview)
        if variant == "C" and not app.c_preview_mode:
            out.append("TARGET FOLDER (B) · p Preview\n", style=f"bold {pal['accent']}")
            out.append(clip(r"D:\Projects\Archive\2026", w).rstrip() + "\n", style=str(pal["dim"]))
            out.append("─" * min(w, 60) + "\n", style=str(pal["track"]))
            for fname, fsize, fmod in TARGET_FOLDER_FILES:
                is_col = "collision" in fmod
                nw = max(8, w - 26)
                out.append(f"  {clip(fname, nw)}  {fsize:>8}  ", style=str(pal["warn"] if is_col else pal["ink"]))
                out.append(clip(fmod, 14).rstrip() + "\n", style=str(pal["warn"] if is_col else pal["dim"]))
            out.append("\nTRANSFER READY\n", style=f"bold {pal['source']}")
            out.append(f"  Source -> Target: {len(app.marked) or 1} item(s)\n", style=str(pal["ink"]))
            out.append("  c Copy -> B   m Move -> B   n New dir\n", style=f"bold {pal['accent']}")
            if node and node.kind == "file":
                out.append("\nQUICK GLANCE · " + clip(node.name, w - 16).rstrip() + "\n", style=f"bold {pal['dim']}")
                snippet = (node.hex_preview or node.head)[:4]
                for ln in snippet:
                    out.append("  " + clip(ln, w - 2).rstrip() + "\n", style=str(pal["source"]))
            return out

        if node is None:
            return Text("Select a file or folder.", style=str(pal["dim"]))

        # Header + 1-line Quick Actions strip (Variant A & B)
        out.append(clip(node.name, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        out.append(f"{node.filetype} · {fmt_bytes(node.size)} · {node.modified}\n", style=str(pal["source"]))
        out.append(clip(node.path, w).rstrip() + "\n", style=str(pal["dim"]))

        if variant in {"A", "B"}:
            out.append("\n")
            row1 = [("e", "Open    "), ("x", "Explorer"), ("y", "CopyPath")]
            row2 = [("c", "Copy    "), ("m", "Move    "), ("!", "Shell   ")]
            if w >= 56:
                for k, lbl in (("e", "Open"), ("x", "FM"), ("y", "Path"), ("c", "Copy"), ("m", "Move"), ("!", "Shell")):
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")
            else:
                for chip_row in (row1, row2):
                    for k, lbl in chip_row:
                        out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                        out.append(f" {lbl} ", style=str(pal["ink"]))
                    out.append("\n")

        out.append("─" * min(w, 60) + "\n", style=str(pal["track"]))

        if node.state in {"denied", "encrypted"}:
            msg = "! Access denied — permissions required" if node.state == "denied" else "! Encrypted PDF — password required (0 pages indexed)"
            out.append(msg + "\n", style=f"bold {pal['alert']}")
            return out

        if node.kind == "folder":
            out.append(f"FORMAT PROFILE · {node.files:,} files · {fmt_bytes(node.size)}\n", style=f"bold {pal['dim']}")
            prof = node.profile or [("Files", max(1, node.files))]
            pmax = max(c for _, c in prof)
            lw = max(8, w - 22)
            for lbl, cnt in prof:
                out.append(clip(lbl, lw) + " ")
                out.append_text(render_bar(cnt, pmax, bar_form, 10, str(pal["source"]), str(pal["track"])))
                out.append(f" {cnt:>6,}\n", style=str(pal["ink"]))
            out.append("\nRECENT IN FOLDER\n", style=f"bold {pal['dim']}")
            for child in node.children[:4]:
                out.append(f"  {clip(child.name, max(8, w - 14))}  {fmt_bytes(child.size):>9}\n", style=str(pal["ink"]))
        elif node.hex_preview:
            out.append("BINARY HEX + STRINGS PREVIEW\n", style=f"bold {pal['accent']}")
            for ln in node.hex_preview:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["source"]))
        else:
            out.append("HEAD PREVIEW\n", style=f"bold {pal['source']}")
            for ln in node.head[:5]:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["ink"]))
            if node.tail:
                out.append("\nTAIL PREVIEW\n", style=f"bold {pal['dim']}")
                for ln in node.tail[:3]:
                    out.append(clip(ln, w).rstrip() + "\n", style=str(pal["dim"]))
        return out


# ---------------------------------------------------------------------------
# Main Runnable Prototype App (F1/F2/F3 switches variants live)
# ---------------------------------------------------------------------------

class FolioProtoApp(App[None]):
    AUTO_FOCUS = "#tree"
    ENABLE_COMMAND_PALETTE = True
    COMMANDS = App.COMMANDS | {FolioProtoCommands}

    CSS = """
    Screen { background: $ground; color: $ink; }
    ModalScreen { align: center middle; background: rgba(0, 0, 0, 0.72); }

    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #filter-row { height: 1; background: $panel; padding: 0 1; }
    #filter-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; }

    #workspace { height: 1fr; }
    #dock { width: 22; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #tree { width: 1fr; height: 100%; background: $ground; padding: 0 1; }
    #tree:focus { border-left: heavy $accent; }
    #inspector { width: 44%; height: 100%; background: $panel; border-left: tall $track; padding: 0 1; }
    #inspector:focus { border-left: heavy $accent; }

    #action-strip { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #status-line { height: 1; background: $panel; color: $dim; padding: 0 1; }

    Footer { height: 1; background: $elevated; color: $ink; }
    Footer > .footer--key { background: $accent; color: $ground; text-style: bold; }
    Footer > .footer--highlight { background: $selected; color: $accent; }

    #op-dialog { width: 88; max-width: 94%; height: 24; max-height: 92%; padding: 1 2; background: $panel; border: heavy $accent; }
    #op-title { text-style: bold; color: $accent; height: 1; }
    #op-summary { color: $source; text-style: bold; height: 1; margin-bottom: 1; }
    #op-scroll { height: 1fr; border-top: tall $track; border-bottom: tall $track; margin-bottom: 1; }
    #op-buttons { height: 1; }
    #op-buttons Button { margin-right: 2; }
    Button { border: none; background: $elevated; color: $ink; }
    Button.-primary { background: $track; color: $ink; }
    Button:focus, Button.-primary:focus { background: $accent; color: $ground; text-style: bold; }

    .hidden { display: none; }
    """

    BINDINGS = [
        Binding("f1", "var_a", "Var A", show=False),
        Binding("f2", "var_b", "Var B", show=False),
        Binding("f3", "var_c", "Var C", show=False),
        Binding("slash", "focus_filter", "Filter"),
        Binding("y", "copy_path", "Path"),
        Binding("e", "open_os", "Open", show=False),
        Binding("x", "reveal_fm", "Folder", show=False),
        Binding("c", "copy_op", "Copy"),
        Binding("m", "move_op", "Move"),
        Binding("p", "toggle_preview", "Preview", show=False),
        Binding("escape", "escape_back", "Back", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, variant: str = "A", scene: str = "browse", ready_file: str = "") -> None:
        super().__init__()
        self.variant = variant.upper()
        self.initial_scene = scene
        self.ready_file = Path(ready_file) if ready_file else None
        self.root = build_fixture()
        self.expanded: set[str] = {"root", "calibration", "firmware", "reports"}
        self.marked: set[str] = set()
        self.cursor = 1
        self.filter_query = ""
        self.c_preview_mode = False
        self.narrow_show_inspector = False
        self.last_status = "Ready · Windows-first workbench · F1/F2/F3 switch variants"

        for vid, p in VARIANT_PALETTES.items():
            self.register_theme(Theme(
                name=str(p["name"]),
                primary=str(p["accent"]),
                secondary=str(p["source"]),
                warning=str(p["warn"]),
                error=str(p["alert"]),
                success=str(p["ready"]),
                accent=str(p["accent"]),
                foreground=str(p["ink"]),
                background=str(p["ground"]),
                surface=str(p["panel"]),
                panel=str(p["panel"]),
                boost=str(p["selected"]),
                dark=bool(p["dark"]),
                variables={k: str(v) for k, v in p.items() if isinstance(v, str) and v.startswith("#")},
            ))
        self.theme = str(VARIANT_PALETTES[self.variant]["name"])

    @property
    def pal(self) -> dict[str, str | bool]:
        return VARIANT_PALETTES[self.variant]

    def get_theme_variable_defaults(self) -> dict[str, str]:
        p = VARIANT_PALETTES["A"]
        return {k: str(v) for k, v in p.items() if isinstance(v, str) and v.startswith("#")}

    def compose(self) -> ComposeResult:
        yield Static(id="top-bar")
        with Horizontal(id="filter-row"):
            yield Input(placeholder="/ filter files & folders · Esc clears", id="filter-input")
            yield Static(id="filter-badge")
        with Horizontal(id="workspace"):
            yield QuickDockWidget(id="dock")
            yield FileTreeWidget(id="tree")
            yield InspectorWidget(id="inspector")
        yield Static(id="action-strip")
        yield Static(id="status-line")
        yield Footer()

    def on_mount(self) -> None:
        self.apply_scene(self.initial_scene)
        self.call_after_refresh(self._after_ready)

    def _after_ready(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.query_one("#tree", FileTreeWidget).focus()
        self.sync_all()
        if self.ready_file is not None:
            self.ready_file.parent.mkdir(parents=True, exist_ok=True)
            self.ready_file.write_text("ready", encoding="utf-8")

    def on_resize(self, _event: Resize) -> None:
        self.call_after_refresh(self.sync_all)

    def find_entry(self, uid: str, node: Entry | None = None) -> Entry | None:
        cur = node or self.root
        if cur.uid == uid:
            return cur
        for child in cur.children:
            hit = self.find_entry(uid, child)
            if hit:
                return hit
        return None

    def selected_entry(self) -> Entry | None:
        return self.query_one("#tree", FileTreeWidget).current_entry()

    def select_uid(self, uid: str) -> None:
        tree = self.query_one("#tree", FileTreeWidget)
        tree.rebuild()
        for i, (node, _, _) in enumerate(tree.rows):
            if node.uid == uid:
                self.cursor = i
                break

    def apply_scene(self, scene: str) -> None:
        if isinstance(self.screen, ModalScreen):
            self.pop_screen()
        self.filter_query = ""
        self.query_one("#filter-input", Input).value = ""
        self.marked.clear()
        self.c_preview_mode = False
        self.narrow_show_inspector = False
        self.expanded = {"root", "calibration", "firmware", "reports"}

        if scene == "browse":
            self.select_uid("calibration")
            self.last_status = f"Variant {self.variant} ({self.pal['label']}) · Browsing D:\\Projects\\EV_MOTOR_2026"
        elif scene == "file_preview":
            self.select_uid("bin")
            self.c_preview_mode = True
            self.narrow_show_inspector = True
            self.last_status = "Previewing torque_ctrl_image.bin · binary hex + strings · [e] Open [y] Path"
        elif scene == "filter":
            self.filter_query = "torque"
            self.query_one("#filter-input", Input).value = "torque"
            self.select_uid("a2l")
            self.c_preview_mode = True
            self.last_status = "Instant filter 'torque' · 5 matching items · Esc clears"
        elif scene == "operation":
            self.marked.update({"docx", "xlsx", "bin"})
            self.select_uid("docx")
            self.last_status = "3 items staged for Copy -> D:\\Projects\\Archive\\2026"
            entries = [self.find_entry(u) for u in ("docx", "xlsx", "bin")]
            self.push_screen(OperationReviewModal("COPY", [e for e in entries if e], r"D:\Projects\Archive\2026"))

        self.sync_all()
        if not isinstance(self.screen, ModalScreen):
            self.query_one("#tree", FileTreeWidget).focus()

    def switch_variant(self, v: str) -> None:
        self.variant = v
        self.theme = str(VARIANT_PALETTES[v]["name"])
        self.log_event(f"Switched to Variant {v} · {self.pal['label']}")
        self.sync_all()

    def action_var_a(self) -> None:
        self.switch_variant("A")

    def action_var_b(self) -> None:
        self.switch_variant("B")

    def action_var_c(self) -> None:
        self.switch_variant("C")

    def action_focus_filter(self) -> None:
        self.query_one("#filter-input", Input).focus()

    def action_copy_path(self) -> None:
        n = self.selected_entry()
        count = len(self.marked) if self.marked else (1 if n else 0)
        self.log_event(f"Copied {count} Windows path(s) to clipboard · no files changed")

    def action_open_os(self) -> None:
        n = self.selected_entry()
        if n:
            self.log_event(f"Launched {n.name} via OS default handler")

    def action_reveal_fm(self) -> None:
        n = self.selected_entry()
        if n:
            self.log_event(f"Revealed {n.path} in File Explorer")

    def action_open_shell(self) -> None:
        n = self.selected_entry()
        if n:
            self.log_event(f"Opened terminal in {n.path}")

    def action_copy_op(self) -> None:
        entries = [self.find_entry(u) for u in sorted(self.marked)] if self.marked else [self.selected_entry()]
        valid = [e for e in entries if e is not None]
        if valid:
            self.push_screen(OperationReviewModal("COPY", valid, r"D:\Projects\Archive\2026"))

    def action_move_op(self) -> None:
        entries = [self.find_entry(u) for u in sorted(self.marked)] if self.marked else [self.selected_entry()]
        valid = [e for e in entries if e is not None]
        if valid:
            self.push_screen(OperationReviewModal("MOVE", valid, r"D:\Projects\Archive\2026"))

    def action_toggle_preview(self) -> None:
        if self.size.width < 100:
            self.narrow_show_inspector = not self.narrow_show_inspector
        elif self.variant == "C":
            self.c_preview_mode = not self.c_preview_mode
        else:
            self.query_one("#inspector", InspectorWidget).focus()
        self.sync_all()

    def action_escape_back(self) -> None:
        if self.query_one("#filter-input", Input).has_focus:
            self.query_one("#tree", FileTreeWidget).focus()
        elif self.narrow_show_inspector:
            self.narrow_show_inspector = False
            self.sync_all()
        elif self.filter_query:
            self.filter_query = ""
            self.query_one("#filter-input", Input).value = ""
            self.sync_all()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "filter-input":
            self.filter_query = event.value
            self.sync_all()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "filter-input":
            self.query_one("#tree", FileTreeWidget).focus()

    def log_event(self, message: str) -> None:
        self.last_status = message
        self.sync_all()

    def sync_all(self) -> None:
        w = self.size.width
        pal = self.pal
        wide_split = w >= 100
        show_dock = self.variant == "B" and w >= 106
        show_action_strip = self.variant == "C" and self.size.height >= 26

        dock = self.query_one("#dock", QuickDockWidget)
        tree = self.query_one("#tree", FileTreeWidget)
        insp = self.query_one("#inspector", InspectorWidget)
        strip = self.query_one("#action-strip", Static)

        dock.set_class(not show_dock, "hidden")
        strip.set_class(not show_action_strip, "hidden")

        if wide_split:
            tree.set_class(False, "hidden")
            insp.set_class(False, "hidden")
            insp.styles.width = "50%" if self.variant == "C" else ("38%" if self.variant == "B" else "44%")
        else:
            tree.set_class(self.narrow_show_inspector, "hidden")
            insp.set_class(not self.narrow_show_inspector, "hidden")
            insp.styles.width = "100%"

        tree.rebuild()

        # Top bar tailored per variant
        top = Text()
        if self.variant == "A":
            for i, (k, name, _p) in enumerate(BOOKMARKS):
                if i == 0:
                    top.append(f"[{k}] {name} ", style=f"bold {pal['ground']} on {pal['accent']}")
                else:
                    top.append(f" [{k}] {name}", style=str(pal["dim"]))
            right = f"  {self.root.files:,} files · {fmt_bytes(self.root.size)} · {len(self.marked)} marked"
            if len(top) + len(right) < w:
                top.append(" " * (w - len(top) - len(right) - 2))
                top.append(right, style=str(pal["source"]))
        elif self.variant == "B":
            cur = self.selected_entry()
            crumb = cur.path if cur else self.root.path
            top.append("FOLIO  ", style=f"bold {pal['accent']}")
            top.append(clip(crumb, max(12, w - 34)).rstrip(), style=str(pal["ink"]))
            right = f"  {fmt_bytes(self.root.size)} · {len(self.marked)} marked"
            if len(top) + len(right) < w:
                top.append(" " * (w - len(top) - len(right) - 2))
                top.append(right, style=str(pal["source"]))
        else:
            mode_lbl = "PREVIEW" if self.c_preview_mode else "TARGET B"
            top.append("FOLIO · LEDGER  ", style=f"bold {pal['accent']}")
            top.append(f"[A] {self.root.name}  <->  [{mode_lbl}] Archive\\2026", style=str(pal["ink"]))
            right = f"  {len(self.marked)} marked"
            if len(top) + len(right) < w:
                top.append(" " * (w - len(top) - len(right) - 2))
                top.append(right, style=f"bold {pal['source']}")
        self.query_one("#top-bar", Static).update(top)

        # Filter badge
        badge = Text()
        if self.filter_query.strip():
            badge.append(f"FILTER: {len(tree.rows)} hits", style=f"bold {pal['accent']}")
        else:
            badge.append("NAME FILTER · ^F Content", style=str(pal["dim"]))
        self.query_one("#filter-badge", Static).update(badge)

        # Variant C dedicated quick-action bar
        if show_action_strip:
            act = Text()
            for k, lbl in (("y", "Copy Path"), ("e", "Open"), ("x", "Explorer"), ("c", "Copy->B"), ("m", "Move->B"), ("p", "Preview/B"), ("!", "Shell")):
                act.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                act.append(f" {lbl}  ", style=str(pal["ink"]))
            strip.update(act)

        # Single-row status / bounded log latest
        st = Text()
        st.append("l LOG · ", style=f"bold {pal['accent']}")
        st.append(self.last_status, style=str(pal["ink"]))
        self.query_one("#status-line", Static).update(st)

        dock.refresh()
        insp.refresh()


async def capture_svgs(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    metrics: list[dict[str, object]] = []
    for variant in ("A", "B", "C"):
        for size in ((120, 34), (80, 24)):
            for scene in ("browse", "file_preview", "filter", "operation"):
                app = FolioProtoApp(variant=variant, scene=scene)
                async with app.run_test(size=size, notifications=False) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    fname = f"var{variant}__{scene}_{size[0]}x{size[1]}.svg"
                    app.save_screenshot(str(out_dir / fname))
                    if scene == "browse":
                        ws_h = app.query_one("#workspace").region.height
                        overhead = size[1] - ws_h
                        metrics.append({
                            "variant": variant,
                            "size": f"{size[0]}x{size[1]}",
                            "workspace_rows": ws_h,
                            "overhead_rows": overhead,
                            "overhead_pct": round(overhead / size[1] * 100, 1),
                        })
    (out_dir / "economy_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="run", choices=("run", "shot"))
    parser.add_argument("--variant", default="A", choices=("A", "B", "C"))
    parser.add_argument("--scene", default="browse", choices=("browse", "file_preview", "filter", "operation"))
    parser.add_argument("--ready-file", default="")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent / "captures" / "svg"))
    args = parser.parse_args()
    if args.command == "shot":
        asyncio.run(capture_svgs(Path(args.out)))
    else:
        FolioProtoApp(variant=args.variant, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
