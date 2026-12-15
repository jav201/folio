"""THROWAWAY — Round 6 folio v2 Revamp TUI Prototype (Options A, B, C).

Interactive standalone Textual prototype comparing 3 structural architectures across
the 4 revamp pillars at 150x44 (half-1440p) and 120x34 (standard workbench):

  Scenes (press 1/2/3 or s to cycle):
    1. places_net   — Auto-Recommended Smart Places + [NET] drive + grayed-out restricted folders
    2. search_regex — Unified Name+Content Search with ext: filter + Regex mode & cheat strip
    3. bash_term    — Built-in Bash Terminal inside folio (Git Bash / WSL / Linux bash)

  Options (press a/b/c to switch live):
    A — Integrated Rail & Slide-Up Drawers (zero mode switch; auto-skip locked; bottom Bash)
    B — Launchpad Deck + Split Sheets + Right-Height Bash (max canvas; hover-locked notice)
    C — Persistent QuickDock Auto-Places + Bottom-Grouped Restricted + Tabbed Bottom Console

Run interactively:
    python prototypes/revamp-r6/folio_revamp_proto.py
Export headless SVGs:
    python prototypes/revamp-r6/folio_revamp_proto.py --shot
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.theme import Theme
from textual.widgets import Input, Static

from folio.models import clip, fmt_bytes
from folio.themes import PALETTES


@dataclass(frozen=True)
class PlaceRow:
    label: str
    path: str
    source: str  # QA | 1D | VS | CD | GIT | CLP
    age: str
    is_net: bool = False


@dataclass(frozen=True)
class NetFolderRow:
    name: str
    access: str  # "ok" | "denied" | "offline"
    group: str = ""
    files_hint: int = 0
    reason: str = ""


@dataclass(frozen=True)
class NetFileRow:
    name: str
    ext: str
    size: int
    modified: str


@dataclass(frozen=True)
class SearchHitRow:
    rel_path: str
    line_no: int
    prefix: str
    match: str
    suffix: str
    ext: str


# --- Realistic Windows Corporate Network + Engineering Fixtures ---

NET_ROOT = r"Z:\Eng_Powertrain_Share"
ACTIVE_PROJECT = r"Z:\Eng_Powertrain_Share\EV_MOTOR_2026"
CLIPBOARD_PATH = r"D:\Releases\Q4_DELIVERABLE_V42\pkg"

RECOMMENDED_PLACES: tuple[PlaceRow, ...] = (
    PlaceRow("OneDrive - Work", r"C:\Users\eng\OneDrive - Work\Calibration", "1D", "3m ago"),
    PlaceRow("EV_MOTOR_2026", r"Z:\Eng_Powertrain_Share\EV_MOTOR_2026", "VS", "11m ago", is_net=True),
    PlaceRow("Downloads", r"C:\Users\eng\Downloads", "QA", "24m ago"),
    PlaceRow("s19_app", r"C:\Users\eng\Github\s19_app", "GIT", "1h ago"),
    PlaceRow("Q4_Bench_Drops", r"D:\Projects\Q4_Bench_Drops", "CD", "2h ago"),
)

DRIVE_ANCHORS: tuple[tuple[str, str, bool, bool], ...] = (
    ("~", r"C:\Users\eng", False, True),
    ("C:", r"C:\\", False, True),
    ("D:", r"D:\\", False, True),
    ("Z:", r"Z:\\", True, True),
    ("N:", r"N:\\", True, False),
)

NET_FOLDERS: tuple[NetFolderRow, ...] = (
    NetFolderRow("EV_MOTOR_2026", "ok", group="Work", files_hint=18),
    NetFolderRow("IT_Admin_Only", "denied", reason="NTFS ACL denied (WinError 5)"),
    NetFolderRow("Bench_Logs", "ok", files_hint=42),
    NetFolderRow("HR_Payroll", "denied", reason="NTFS ACL denied (WinError 5)"),
    NetFolderRow("CAN_Matrices", "ok", group="Work", files_hint=9),
    NetFolderRow("SecOps_Keys", "denied", reason="Restricted security share (WinError 5)"),
    NetFolderRow("Releases_Q4", "ok", files_hint=27),
    NetFolderRow("Legacy_VN_Mirror", "offline", reason="Network share unreachable (WinError 53)"),
)

PROJECT_FILES: tuple[NetFileRow, ...] = (
    NetFileRow("torque_map_v42.a2l", "A2L", 492_400, "Today 08:29"),
    NetFileRow("inverter_ctrl.c", "C", 68_120, "Today 08:18"),
    NetFileRow("limits.h", "H", 12_480, "Today 08:15"),
    NetFileRow("thermal_derate.json", "JSON", 18_420, "Today 08:10"),
    NetFileRow("dyno_summary_q4.csv", "CSV", 174_280, "Yesterday"),
    NetFileRow("inverter_fw_v42.s19", "S19", 2_840_000, "Yesterday"),
    NetFileRow("canfd_signals.dbc", "DBC", 94_100, "09 Dec 2026"),
)

SEARCH_HITS: tuple[SearchHitRow, ...] = (
    SearchHitRow("calibration/torque_map_v42.a2l", 14, "  /begin CHARACTERISTIC ", "TORQUE_LIM_420", "  /* peak */", "A2L"),
    SearchHitRow("calibration/torque_map_v42.a2l", 88, "  PARAM_FLOOR = ", "TORQUE_LIM_01", "  /* idle Nm */", "A2L"),
    SearchHitRow("calibration/torque_map_v42.a2l", 142, "  DERATE_CAP  = ", "TORQUE_LIM_280", "  /* >125C */", "A2L"),
    SearchHitRow("src/inverter_ctrl.c", 204, "  return clamp_nm(req, ", "TORQUE_LIM_90", ", max_iq);", "C"),
    SearchHitRow("src/inverter_ctrl.c", 267, "  if (stator_c > 130) lim = ", "TORQUE_LIM_280", ";", "C"),
    SearchHitRow("include/limits.h", 41, "  #define ", "TORQUE_LIM_00", "   0.0f", "H"),
    SearchHitRow("include/limits.h", 42, "  #define ", "TORQUE_LIM_420", " 420.0f", "H"),
    SearchHitRow("include/limits.h", 43, "  #define ", "TORQUE_LIM_280", " 280.0f", "H"),
)

MATCH_PREVIEW_LINES: tuple[tuple[int, str, bool], ...] = (
    (10, "  /begin MODULE INVERTER_MAIN \"Torque Limits\"", False),
    (11, "    /* Stator thermal & peak envelope v4.2 */", False),
    (12, "    AXIS_PTS RPM_GRID 0 1250 2500 4500 6500", False),
    (13, "", False),
    (14, "    /begin CHARACTERISTIC TORQUE_LIM_420  /* peak */", True),
    (15, "      \"Peak stator torque envelope (Nm)\"", False),
    (16, "      CURVE 0x80042100 __UWORD_S 0 420.0", False),
    (17, "      FORMAT \"%6.1\"  UNIT \"Nm\"", False),
    (18, "    /end CHARACTERISTIC", False),
    (19, "", False),
    (20, "    /* Thermal foldback curve (>125 C) */", False),
    (21, "    LIMIT_REF TORQUE_LIM_280  /* derated */", False),
)

BASH_SESSION_LINES: tuple[tuple[str, str], ...] = (
    ("prompt", "eng@WORKSTATION /z/Eng_Powertrain_Share/EV_MOTOR_2026 (main)"),
    ("cmd", "$ grep -rn \"TORQUE_LIM_\" --include=\"*.a2l\" --include=\"*.h\" . | head -n 4"),
    ("hit", "./calibration/torque_map_v42.a2l:14:  /begin CHARACTERISTIC TORQUE_LIM_420"),
    ("hit", "./calibration/torque_map_v42.a2l:88:  PARAM_FLOOR = TORQUE_LIM_01"),
    ("hit", "./include/limits.h:41:  #define TORQUE_LIM_00   0.0f"),
    ("hit", "./include/limits.h:42:  #define TORQUE_LIM_420 420.0f"),
    ("cmd", "$ git status -sb"),
    ("ok", "## main...origin/main [ahead 1]"),
    ("warn", " M calibration/torque_map_v42.a2l"),
    ("dim", "?? dyno_summary_q4.csv"),
    ("cmd", "$ wc -l calibration/*.a2l src/*.c"),
    ("ink", "   418 calibration/torque_map_v42.a2l"),
    ("ink", "   612 src/inverter_ctrl.c"),
    ("ink", "  1030 total"),
)

# Neutral dim gray for locked/inaccessible folders (pure achromatic gray -> immune to hue quantization)
LOCKED_INK = "#6E6E6E"
LOCKED_TAG = "#808080"


def _source_style(pal: dict[str, str], src: str) -> str:
    if src == "1D":
        return f"bold {pal['source']}"
    if src == "VS":
        return f"bold {pal['accent']}"
    if src == "GIT":
        return f"bold {pal['ready']}"
    if src == "CLP":
        return f"bold {pal['warn']}"
    return str(pal["dim"])


class TopBar(Static):
    can_focus = False

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(80, self.content_size.width or 120)
        out = Text(no_wrap=True, overflow="crop")
        out.append("FOLIO ", style=f"bold {pal['accent']}")

        scene_labels = (
            ("places_net", "1 PLACES+NET"),
            ("search_regex", "2 SEARCH+REGEX"),
            ("bash_term", "3 BASH TERM"),
        )
        for sid, lbl in scene_labels:
            if app.scene == sid:
                out.append(f" {lbl} ", style=f"bold {pal['ground']} on {pal['accent']}")
            else:
                out.append(f" {lbl} ", style=f"{pal['dim']} on {pal['panel']}")
            out.append(" ")

        opt_names = {
            "A": "OPT A · INTEGRATED RAIL",
            "B": "OPT B · LAUNCHPAD + SHEETS",
            "C": "OPT C · DOCK PLACES + TABS",
        }
        out.append(f" {opt_names[app.option]} ", style=f"bold {pal['ready']} on {pal['panel']}")

        right = " [NET] Z:\\Eng_Powertrain_Share "
        used = len(out.plain)
        if w - used > len(right) + 1:
            out.append(" " * (w - used - len(right)))
            out.append(right, style=f"bold {pal['warn']} on {pal['elevated']}")
        return out


class ActionStrip(Static):
    """Context-sensitive top bar: Ctrl+L Jump / Search 2.0 bar (+ Regex Cheat Strip in A & C)."""

    can_focus = False

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(80, self.content_size.width or 120)
        out = Text(no_wrap=True, overflow="crop")

        if app.scene == "search_regex":
            if app.option == "B":
                out.append(" Ctrl+F ", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(" Search Sheet open over Z:\\Eng_Powertrain_Share\\EV_MOTOR_2026  ", style=str(pal["dim"]))
                out.append("Esc closes sheet", style=str(pal["source"]))
                return out

            out.append(" Ctrl+F ", style=f"bold {pal['ground']} on {pal['accent']}")
            out.append(" TORQUE_LIM_\\d+ ", style=f"bold {pal['ink']} on {pal['elevated']}")
            out.append("  ")
            out.append(" CONTENT ", style=f"bold {pal['ground']} on {pal['source']}")
            out.append(" ")
            out.append(" ext:a2l,c,h ", style=f"bold {pal['ground']} on {pal['ready']}")
            out.append(" ")
            if app.regex_on:
                out.append(" .* REGEX ", style=f"bold {pal['ground']} on {pal['warn']}")
            else:
                out.append(" LITERAL ", style=f"{pal['dim']} on {pal['elevated']}")
            out.append("  12 hits · 4 files · 18 ms (rg)\n", style=str(pal["source"]))

            # Line 1: Conditional 1-row Regex Quick-Cheat strip
            if app.regex_on:
                cheat = " REGEX CHEAT: ^start · end$ · \\d+ digits · .* any · a|b or · \\. dot · [A-Z] set  |  "
                out.append(clip(cheat, max(40, w - 18)).rstrip(), style=str(pal["dim"]))
                out.append("VALID REGEX", style=f"bold {pal['ready']}")
            else:
                out.append(" Alt+R regex · Alt+C content/name · Alt+E ext filter · Alt+D deep · Esc clear", style=str(pal["dim"]))
            return out

        # places_net & bash_term: Ctrl+L live jump bar + clipboard path chip
        out.append(" Ctrl+L ", style=f"bold {pal['ground']} on {pal['accent']}")
        path_txt = ACTIVE_PROJECT if app.scene == "bash_term" else NET_ROOT
        out.append(f" {path_txt} ", style=f"bold {pal['ink']} on {pal['elevated']}")
        out.append(" ")
        out.append(" [NET] ", style=f"bold {pal['ground']} on {pal['warn']}")
        clip_chip = " [CLIPBOARD -> Q4_DELIVERABLE_V42/pkg (Enter)] "
        used = len(out.plain)
        if w - used >= len(clip_chip) + 2:
            out.append(" " * (w - used - len(clip_chip)))
            out.append(clip_chip, style=f"bold {pal['warn']} on {pal['panel']}")
        elif w - used >= 20:
            out.append("  Tab autocompletes", style=str(pal["dim"]))
        return out


class QuickDockProto(Static):
    """Option C Persistent QuickDock (Pins + AUTO-PLACES [a-e] + Marked Queue)."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(20, self.content_size.width or 24)
        out = Text(no_wrap=True, overflow="crop")

        out.append(clip("◀ WORK (3) ▶", w).rstrip() + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(clip("[/] grp ^G set a open", w).rstrip() + "\n\n", style=str(pal["dim"]))
        for idx, (lbl, is_net) in enumerate((("EV_MOTOR_2026", True), ("Q4_Drop", False), ("s19_app", False)), start=1):
            tag = " NET" if is_net else ""
            lw = max(6, w - 5 - len(tag))
            if idx == 1:
                out.append(f"▸[{idx}] {clip(lbl, lw).rstrip()}{tag}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f" [{idx}]", style=f"bold {pal['accent']}")
                out.append(f" {clip(lbl, lw).rstrip()}", style=str(pal["ink"]))
                if tag:
                    out.append(tag, style=f"bold {pal['warn']}")
                out.append("\n")

        out.append("\nAUTO-PLACES (SMART)\n", style=f"bold {pal['source']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        keys = "abcde"
        for k, pl in zip(keys, RECOMMENDED_PLACES):
            src_tag = f" {pl.source}"
            lw = max(6, w - 5 - len(src_tag))
            out.append(f" [{k}]", style=f"bold {pal['source']}")
            out.append(f" {clip(pl.label, lw).rstrip()}", style=str(pal["ink"]))
            out.append(src_tag + "\n", style=_source_style(pal, pl.source))

        out.append(" [v]", style=f"bold {pal['warn']}")
        out.append(f" {clip('Clipboard: pkg', max(6, w - 5)).rstrip()}\n", style=f"bold {pal['warn']}")

        out.append("\nDRIVES\n", style=f"bold {pal['dim']}")
        out.append(" ~  C:  D:  ", style=str(pal["ink"]))
        out.append("Z:NET", style=f"bold {pal['warn']}")
        out.append("  ")
        out.append("N:!", style=LOCKED_TAG)
        out.append("\n")

        out.append("\nMARKED QUEUE (2)\n", style=f"bold {pal['accent']}")
        out.append("  * torque_map_v42.a2l\n", style=str(pal["ink"]))
        out.append("  * inverter_ctrl.c\n", style=str(pal["ink"]))
        out.append("  560 KB · c/m/z/s", style=str(pal["dim"]))
        return out


class LeftRailPane(Static):
    """Option A Left Column: Smart Places + Drives (places_net/bash_term) OR Search Scope (search_regex)."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(20, self.content_size.width or 28)
        out = Text(no_wrap=True, overflow="crop")

        if app.scene == "search_regex":
            out.append("SEARCH SCOPE\n", style=f"bold {pal['accent']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            out.append("▾ EV_MOTOR_2026 [NET]\n", style=f"bold {pal['accent']} on {pal['selected']}")
            out.append("  ▸ calibration/\n", style=str(pal["ink"]))
            out.append("  ▸ src/\n", style=str(pal["ink"]))
            out.append("  ▸ include/\n", style=str(pal["ink"]))
            out.append("  ⊘ IT_Admin  LOCKED\n", style=LOCKED_INK)
            out.append("\nACTIVE FILTERS\n", style=f"bold {pal['source']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            out.append("  Alt+C  Mode:  ", style=str(pal["dim"]))
            out.append("CONTENT\n", style=f"bold {pal['source']}")
            out.append("  Alt+E  Exts:  ", style=str(pal["dim"]))
            out.append(".a2l .c .h\n", style=f"bold {pal['ready']}")
            out.append("  Alt+R  Regex: ", style=str(pal["dim"]))
            out.append("ON (.*)\n" if app.regex_on else "OFF\n", style=f"bold {pal['warn']}")
            out.append("  Alt+D  Depth: ", style=str(pal["dim"]))
            out.append("FAST (rg)\n", style=str(pal["ink"]))
            out.append("\nSTATS\n", style=f"bold {pal['dim']}")
            out.append("  12 hits · 4 files\n", style=str(pal["ink"]))
            out.append("  18 ms · 3 locked skipped\n", style=str(pal["dim"]))
            out.append("  1 scanned PDF skipped", style=str(pal["dim"]))
            return out

        out.append("★ RECOMMENDED (AUTO)\n", style=f"bold {pal['accent']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for idx, pl in enumerate(RECOMMENDED_PLACES):
            src = f"[{pl.source}]"
            age = pl.age if w >= 28 else ""
            lw = max(8, w - len(src) - len(age) - 4)
            is_hi = idx == 1 and app.scene == "bash_term"
            if is_hi:
                out.append(f"▸ {clip(pl.label, lw).rstrip():<{lw}} {src}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f"  {clip(pl.label, lw).rstrip():<{lw}} ", style=str(pal["ink"]))
                out.append(src, style=_source_style(pal, pl.source))
                if age:
                    out.append(f" {age}", style=str(pal["dim"]))
                out.append("\n")

        out.append("\n  p Pin · x Dismiss\n", style=str(pal["dim"]))
        out.append("\nDRIVES & MOUNTS\n", style=f"bold {pal['source']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for lbl, raw, is_net, online in DRIVE_ANCHORS:
            if not online:
                out.append(f"  ⊘ {lbl} [NET] offline\n", style=LOCKED_INK)
            elif lbl == "Z:":
                out.append(f"▸ {lbl} [NET] Eng_Share\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                tag = " [NET]" if is_net else ""
                out.append(f"  {lbl} {clip(raw, max(6, w - 12)).rstrip()}{tag}\n", style=str(pal["ink"]))
        return out


class FolderListPane(Static):
    """Miller Center Folders column showing accessible + grayed-out restricted folders."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(22, self.content_size.width or 32)
        out = Text(no_wrap=True, overflow="crop")

        # Line 0: Anchor chips with [NET] distinction
        out.append("ROOTS ", style=f"bold {pal['dim']}")
        for lbl, _raw, is_net, online in DRIVE_ANCHORS:
            if not online:
                out.append(f" {lbl}! ", style=f"{LOCKED_TAG} on {pal['panel']}")
            elif lbl == "Z:":
                out.append(f" {lbl} NET ", style=f"bold {pal['ground']} on {pal['warn']}")
            else:
                out.append(f" {lbl} ", style=f"{pal['ink']} on {pal['elevated']}")
            out.append(" ")
        out.append("\n")

        ok_rows = [f for f in NET_FOLDERS if f.access == "ok"]
        locked_rows = [f for f in NET_FOLDERS if f.access != "ok"]

        # Line 1: Compact heading (never wraps)
        hdr_pre = "FOLDERS: "
        cnt_tag = f" ({len(ok_rows)} ok · {len(locked_rows)} locked)"
        f_name = clip("Eng_Powertrain_Share", max(8, w - len(hdr_pre) - len(cnt_tag))).rstrip()
        out.append(hdr_pre, style=f"bold {pal['dim']}")
        out.append(f_name, style=f"bold {pal['source']}")
        out.append(cnt_tag + "\n", style=str(pal["dim"]))
        out.append("─" * w + "\n", style=str(pal["track"]))

        if app.option == "C":
            # Option C: All accessible folders cleanly grouped at top, locked under bottom divider
            for idx, f in enumerate(ok_rows):
                is_sel = idx == (app.folder_cursor % len(ok_rows))
                badge = f" ★ {f.group}" if f.group else ""
                nw = max(8, w - len(badge) - 4)
                if is_sel:
                    row = f"▸ {clip(f.name, nw).rstrip():<{nw}}{badge} ›"
                    out.append(clip(row, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(f"  {clip(f.name, nw).rstrip()}", style=str(pal["ink"]))
                    if badge:
                        out.append(badge, style=f"bold {pal['accent']}")
                    out.append("\n")
            out.append("\n")
            div = f"── ⊘ RESTRICTED ({len(locked_rows)} · AUTO-SKIPPED) "
            out.append(clip(div + "─" * w, w).rstrip() + "\n", style=LOCKED_TAG)
            for f in locked_rows:
                tag = "OFFLINE" if f.access == "offline" else "LOCKED"
                nw = max(8, w - len(tag) - 5)
                out.append(f"  ⊘ {clip(f.name, nw).rstrip():<{nw}} {tag}\n", style=LOCKED_INK)
            return out

        # Option A: Inline dimmed + auto-skipped (cursor only lands on ok rows)
        # Option B: Inline dimmed + hoverable-locked (in B we highlight IT_Admin_Only to show notice)
        for idx, f in enumerate(NET_FOLDERS):
            is_locked = f.access != "ok"
            is_sel = idx == app.folder_cursor
            if is_locked:
                tag = "! OFFLINE" if f.access == "offline" else "⊘ LOCKED"
                nw = max(8, w - len(tag) - 5)
                if is_sel and app.option == "B":
                    row = f"▪ {clip(f.name, nw).rstrip():<{nw}} {tag}"
                    out.append(clip(row, w).rstrip() + "\n", style=f"bold {LOCKED_TAG} on {pal['elevated']}")
                else:
                    out.append(f"  {clip(f.name, nw).rstrip():<{nw}} {tag}\n", style=LOCKED_INK)
            else:
                badge = f" ★ {f.group}" if f.group else ""
                nw = max(8, w - len(badge) - 4)
                if is_sel:
                    row = f"▸ {clip(f.name, nw).rstrip():<{nw}}{badge} ›"
                    out.append(clip(row, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(f"  {clip(f.name, nw).rstrip()}", style=str(pal["ink"]))
                    if badge:
                        out.append(badge, style=f"bold {pal['accent']}")
                    out.append("\n")

        out.append("\n")
        if app.option == "A":
            out.append(clip("  ↑↓ auto-skips locked · 0 SMB crashes", w).rstrip(), style=str(pal["dim"]))
        else:
            out.append(clip("  Locked rows blocked · y copies path", w).rstrip(), style=str(pal["dim"]))
        return out


class FilesOrHitsPane(Static):
    """Files table (places_net/bash_term) OR streaming Regex+Ext Search Hits table (search_regex)."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 44)
        out = Text(no_wrap=True, overflow="crop")

        if app.scene == "search_regex":
            out.append("MATCHES ", style=f"bold {pal['accent']}")
            out.append(clip("12 hits · 4 files · ext:a2l,c,h · ", max(10, w - 14)).rstrip(), style=str(pal["source"]))
            out.append("REGEX\n", style=f"bold {pal['warn']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            for idx, hit in enumerate(SEARCH_HITS):
                is_sel = idx == app.hit_cursor
                loc = f"{hit.rel_path}:{hit.line_no}"
                loc_w = min(28, max(15, int(w * 0.42)))
                rem = max(8, w - 2 - loc_w - 1)
                m_txt = clip(hit.match, rem).rstrip()
                side_budget = max(0, rem - len(m_txt))
                pre_w = side_budget // 2
                suf_w = max(0, side_budget - pre_w)
                pre_txt = clip(hit.prefix.strip() + " ", pre_w).rstrip() if pre_w >= 4 else ""
                if pre_txt and not pre_txt.endswith(" "):
                    pre_txt = pre_txt[:-1] + " " if len(pre_txt) >= pre_w else pre_txt + " "
                suf_txt = clip(hit.suffix, suf_w).rstrip() if suf_w >= 3 else ""
                if is_sel:
                    out.append("▸ ", style=f"bold {pal['accent']} on {pal['selected']}")
                    out.append(f"{clip(loc, loc_w).rstrip():<{loc_w}} ", style=f"bold {pal['ink']} on {pal['selected']}")
                    if pre_txt:
                        out.append(pre_txt, style=f"{pal['dim']} on {pal['selected']}")
                    out.append(m_txt, style=f"bold {pal['ground']} on {pal['warn']}")
                    if suf_txt:
                        out.append(suf_txt, style=f"{pal['dim']} on {pal['selected']}")
                    out.append("\n")
                else:
                    out.append("  ", style=str(pal["dim"]))
                    out.append(f"{clip(loc, loc_w).rstrip():<{loc_w}} ", style=str(pal["source"]))
                    if pre_txt:
                        out.append(pre_txt, style=str(pal["dim"]))
                    out.append(m_txt, style=f"bold {pal['warn']}")
                    if suf_txt:
                        out.append(suf_txt, style=str(pal["dim"]))
                    out.append("\n")
            out.append("\n" + clip("  ↵ Workbench · e open :line · g reveal", w).rstrip(), style=str(pal["dim"]))
            return out

        out.append("FILES IN: ", style=f"bold {pal['dim']}")
        out.append("EV_MOTOR_2026 ", style=f"bold {pal['ink']}")
        out.append(f"({len(PROJECT_FILES)})\n", style=str(pal["source"]))
        show_mtime = w >= 48
        size_w = 9
        type_w = 5
        mtime_w = 11 if show_mtime else 0
        name_w = max(12, w - 2 - type_w - size_w - mtime_w - (3 if show_mtime else 2))
        hdr = f"  {'NAME ▲':<{name_w}} {'TYPE':<{type_w}} {'SIZE':>{size_w}}" + (f" {'MODIFIED':>{mtime_w}}" if show_mtime else "")
        out.append(clip(hdr, w).rstrip() + "\n", style=f"bold {pal['dim']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for idx, fl in enumerate(PROJECT_FILES):
            is_sel = idx == 0
            line = f"{'▸ ' if is_sel else '  '}{clip(fl.name, name_w).rstrip():<{name_w}} {fl.ext:<{type_w}} {fmt_bytes(fl.size):>{size_w}}"
            if show_mtime:
                line += f" {clip(fl.modified, mtime_w).rstrip():>{mtime_w}}"
            if is_sel:
                out.append(clip(line, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(clip(line, w).rstrip() + "\n", style=str(pal["ink"]))
        return out


class DossierPane(Static):
    """Right Live Dossier: Folder/ACL status (places_net), Match-Centered Preview (search_regex), or File preview."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 38)
        out = Text(no_wrap=True, overflow="crop")

        if app.scene == "search_regex":
            out.append("MATCH PREVIEW · L0014\n", style=f"bold {pal['accent']}")
            out.append(clip("calibration/torque_map_v42.a2l", w).rstrip() + "\n", style=f"bold {pal['source']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            out.append(" n/N next hit  e open :14  y copy\n\n", style=str(pal["dim"]))
            for ln, txt, is_hit in MATCH_PREVIEW_LINES:
                if is_hit:
                    body = txt.lstrip()
                    pos = body.find("TORQUE_LIM_420")
                    avail = max(10, w - 6)
                    pre = body[:pos]
                    tok = "TORQUE_LIM_420"
                    post = body[pos + len(tok) :]
                    if len(pre) + len(tok) > avail:
                        pre = "…" + pre[-(max(0, avail - len(tok) - 1)) :]
                    post_w = max(0, avail - len(pre) - len(tok))
                    out.append(f"{ln:>4}▸ ", style=f"bold {pal['accent']} on {pal['selected']}")
                    out.append(pre, style=f"{pal['ink']} on {pal['selected']}")
                    out.append(tok, style=f"bold {pal['ground']} on {pal['warn']}")
                    if post_w > 0:
                        out.append(clip(post, post_w).rstrip(), style=f"{pal['ink']} on {pal['selected']}")
                    out.append("\n")
                else:
                    out.append(f"{ln:>4}  ", style=str(pal["dim"]))
                    out.append(clip(txt, max(8, w - 6)).rstrip() + "\n", style=str(pal["ink"]))
            return out

        out.append("LIVE DOSSIER\n", style=f"bold {pal['accent']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append("EV_MOTOR_2026\n", style=f"bold {pal['ink']}")
        out.append(clip("NETWORK SHARE · SMB OK (14 ms)", w).rstrip() + "\n", style=f"bold {pal['warn']}")
        out.append(clip("18 files · 4.1 MB · 3 locked skipped", w).rstrip() + "\n\n", style=str(pal["dim"]))
        out.append(clip(" [e] Open  [x] FM  [`] Bash", w).rstrip() + "\n", style=f"bold {pal['source']}")
        out.append(clip(" [y] Path  [p] Pin [c/m] Copy", w).rstrip() + "\n\n", style=str(pal["dim"]))
        out.append("PREVIEW · torque_map_v42.a2l\n", style=f"bold {pal['source']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for ln, txt, _ in MATCH_PREVIEW_LINES[:7]:
            out.append(f"{ln:>4}  {clip(txt, max(8, w - 6)).rstrip()}\n", style=str(pal["ink"]))
        return out


class OptionBLaunchpadPane(Static):
    """Option B Scene 1: Full-canvas Smart Places Launchpad Deck + Hover-Locked Network Access Inspector."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(50, self.content_size.width or 72)
        out = Text(no_wrap=True, overflow="crop")

        out.append(clip("SMART PLACES LAUNCHPAD (AUTO · J TOGGLES)", w).rstrip() + "\n", style=f"bold {pal['accent']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append(" CLIPBOARD ", style=f"bold {pal['ground']} on {pal['warn']}")
        out.append(f" {clip(CLIPBOARD_PATH, max(12, w - 21)).rstrip()} (↵)\n\n", style=f"bold {pal['warn']}")

        out.append(clip("RECOMMENDED (QUICK ACCESS · ONEDRIVE · VS CODE · GIT)", w).rstrip() + "\n", style=f"bold {pal['source']}")
        for idx, pl in enumerate(RECOMMENDED_PLACES):
            is_sel = idx == 0
            lw = 15
            age_w = 7
            pw = max(10, w - lw - age_w - 11)
            row_prefix = "▸ " if is_sel else "  "
            if is_sel:
                line = f"{row_prefix}[{pl.source:<3}] {clip(pl.label, lw).rstrip():<{lw}} {clip(pl.path, pw).rstrip():<{pw}} {pl.age:>{age_w}}"
                out.append(clip(line, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(row_prefix, style=str(pal["dim"]))
                out.append(f"[{pl.source:<3}] ", style=_source_style(pal, pl.source))
                out.append(f"{clip(pl.label, lw).rstrip():<{lw}} ", style=str(pal["ink"]))
                out.append(f"{clip(pl.path, pw).rstrip():<{pw}} ", style=str(pal["dim"]))
                out.append(f"{pl.age:>{age_w}}\n", style=str(pal["warn"] if pl.is_net else pal["dim"]))

        out.append("\n" + clip("  p Pin · x Dismiss · Esc -> Miller Explorer", w).rstrip() + "\n\n", style=str(pal["dim"]))
        out.append(clip("DRIVES & NETWORK STATUS (ASYNC · NON-BLOCKING)", w).rstrip() + "\n", style=f"bold {pal['source']}")
        out.append("  [~] [C:] [D:] ", style=str(pal["ink"]))
        out.append("[Z: NET 14ms] ", style=f"bold {pal['warn']}")
        out.append("[N: OFFLINE!]", style=LOCKED_TAG)
        return out


class OptionBLockedNoticePane(Static):
    """Option B Right Panel in Scene 1: Shows hovered-locked folder + explanation card."""

    can_focus = False

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 42)
        out = Text(no_wrap=True, overflow="crop")
        out.append(clip("LOCKED INSPECTOR (OPTION B)", w).rstrip() + "\n", style=f"bold {LOCKED_TAG}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append("⊘ IT_Admin_Only\n", style=f"bold {LOCKED_TAG}")
        out.append(clip(r"Z:\Eng_Powertrain_Share\IT_Admin_Only", w).rstrip() + "\n\n", style=LOCKED_INK)
        out.append(" ACCESS DENIED ", style=f"bold {pal['ground']} on {pal['alert']}")
        out.append(" WinError 5\n\n", style=str(pal["dim"]))
        out.append(clip(" ->/↵   blocked (no crash)", w).rstrip() + "\n", style=str(pal["dim"]))
        out.append(clip(" Space  blocked (no mark)", w).rstrip() + "\n", style=str(pal["dim"]))
        out.append(clip(" y      still copies path", w).rstrip() + "\n\n", style=str(pal["source"]))
        out.append(clip(" Share health cached (30s)", w).rstrip() + "\n", style=str(pal["dim"]))
        out.append(clip(" Zero freeze on offline VPN", w).rstrip(), style=str(pal["dim"]))
        return out


class OptionBSearchSheet(Static):
    """Option B Scene 2: Dedicated Search 2.0 Overlay Sheet header + Regex preset chips."""

    can_focus = False

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(70, self.content_size.width or 110)
        out = Text(no_wrap=True, overflow="crop")
        out.append(" SEARCH 2.0 SHEET · Z:\\Eng_Powertrain_Share\\EV_MOTOR_2026 ", style=f"bold {pal['accent']}")
        out.append("  12 hits · 4 files · 18 ms (rg)\n", style=str(pal["source"]))
        out.append(" PATTERN: ", style=f"bold {pal['dim']}")
        out.append(" TORQUE_LIM_\\d+ ", style=f"bold {pal['ink']} on {pal['elevated']}")
        out.append("  EXT: ", style=f"bold {pal['dim']}")
        out.append(" a2l, c, h ", style=f"bold {pal['ground']} on {pal['ready']}")
        out.append("  ")
        out.append(" ● CONTENT ", style=f"bold {pal['ground']} on {pal['source']}")
        out.append(" ○ NAME ", style=f"{pal['dim']} on {pal['panel']}")
        out.append("  ")
        out.append(" ● .* REGEX ", style=f"bold {pal['ground']} on {pal['warn']}")
        out.append("\n")
        out.append(" PRESETS: ", style=f"bold {pal['dim']}")
        for chip in ("\\d+ digits", "a|b either", "^start", "end$", ".* any", "\\. dot", "[A-Z] class"):
            out.append(f" {chip} ", style=f"{pal['ink']} on {pal['elevated']}")
            out.append(" ")
        out.append(" VALID", style=f"bold {pal['ready']}")
        return out


class BashDrawerPane(Static):
    """Built-in Bash Terminal surface (Bottom drawer in A, Right full-height in B, Tab 1 in C)."""

    can_focus = True

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(36, self.content_size.width or 90)
        h = max(8, self.content_size.height or 12)
        out = Text(no_wrap=True, overflow="crop")

        if app.option == "C":
            # Option C: Tabbed Bottom Workbench Console
            out.append(" 1 BASH (Git Bash) ", style=f"bold {pal['ground']} on {pal['accent']}")
            out.append(" ")
            out.append(" 2 MARKED QUEUE (2) ", style=f"{pal['dim']} on {pal['elevated']}")
            out.append(" ")
            out.append(" 3 ACTIVITY LOG ", style=f"{pal['dim']} on {pal['elevated']}")
            out.append("  cwd: /z/.../EV_MOTOR_2026  ", style=str(pal["source"]))
            out.append("Alt+! full", style=str(pal["dim"]))
            out.append("\n")
        else:
            hdr = "BASH TERMINAL (Git Bash) "
            out.append(hdr, style=f"bold {pal['accent']}")
            out.append("· /z/Eng_Powertrain_Share/EV_MOTOR_2026 ", style=str(pal["source"]))
            if w >= 84:
                out.append("│ sync:ON │ Alt+! fullscreen · ^C stop · Alt+Y copy", style=str(pal["dim"]))
            out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        body_cap = max(3, h - 4)
        lines = BASH_SESSION_LINES[-body_cap:]
        for kind, line in lines:
            clipped = clip(line, w).rstrip()
            if kind == "prompt":
                out.append(clipped + "\n", style=f"bold {pal['ready']}")
            elif kind == "cmd":
                out.append(clipped + "\n", style=f"bold {pal['ink']}")
            elif kind == "hit":
                pos = clipped.find("TORQUE_LIM_")
                if pos != -1:
                    out.append(clipped[:pos], style=str(pal["source"]))
                    out.append(clipped[pos : pos + 14], style=f"bold {pal['warn']}")
                    out.append(clipped[pos + 14 :] + "\n", style=str(pal["ink"]))
                else:
                    out.append(clipped + "\n", style=str(pal["source"]))
            elif kind == "ok":
                out.append(clipped + "\n", style=f"bold {pal['ready']}")
            elif kind == "warn":
                out.append(clipped + "\n", style=f"bold {pal['warn']}")
            elif kind == "dim":
                out.append(clipped + "\n", style=str(pal["dim"]))
            else:
                out.append(clipped + "\n", style=str(pal["ink"]))

        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append("bash $ ", style=f"bold {pal['accent']}")
        out.append("grep -rn \"DERATE\" *.a2l_", style=f"bold {pal['ink']}")
        tokens = "  {path}  {dir}  {marked(2)}  ↑↓ hist"
        if w - 34 >= len(tokens):
            out.append(tokens, style=str(pal["dim"]))
        return out


class LegendBar(Static):
    can_focus = False

    def render(self) -> Text:
        app: RevampProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        pairs = [
            ("a/b/c", "Switch Option"),
            ("1/2/3", "Scene"),
            ("Ctrl+L", "Jump+Places"),
            ("Ctrl+F", "Search+Regex"),
            ("`", "Bash Term"),
            ("Alt+←/→", "Back/Fwd"),
            ("q", "Quit"),
        ]
        for key, label in pairs:
            out.append(f" {key}", style=f"bold {pal['accent']}")
            out.append(f" {label} ", style=str(pal["dim"]))
        return out


class RevampProtoApp(App[None]):
    CSS = """
    Screen {
        background: $ground;
        color: $ink;
    }
    .hidden {
        display: none;
    }
    #top-bar {
        height: 1;
        background: $panel;
        padding: 0 1;
    }
    #action-strip {
        height: auto;
        max-height: 3;
        background: $ground;
        border-bottom: solid $track;
        padding: 0 1;
    }
    #main-body {
        height: 1fr;
    }
    #opt-b-sheet-hdr {
        height: 5;
        background: $panel;
        border: solid $accent;
        padding: 0 1;
    }
    #workspace {
        height: 1fr;
    }
    #dock-c {
        width: 26;
        height: 100%;
        background: $panel;
        border-right: solid $track;
        padding: 0 1;
    }
    #left-rail {
        width: 28%;
        height: 100%;
        background: $panel;
        border-right: solid $track;
        padding: 0 1;
    }
    #b-launchpad {
        width: 46%;
        height: 100%;
        background: $panel;
        border-right: solid $track;
        padding: 0 1;
    }
    #b-locked-notice {
        width: 25%;
        height: 100%;
        background: $panel;
        padding: 0 1;
    }
    #folder-col {
        width: 30%;
        height: 100%;
        background: $ground;
        border-right: solid $track;
        padding: 0 1;
    }
    #files-col {
        width: 1fr;
        height: 100%;
        background: $ground;
        border-right: solid $track;
        padding: 0 1;
    }
    #dossier-col {
        width: 30%;
        height: 100%;
        background: $panel;
        padding: 0 1;
    }
    #bash-right {
        width: 46%;
        height: 100%;
        background: $panel;
        border-left: solid $accent;
        padding: 0 1;
    }
    #bash-bottom {
        height: 12;
        background: $panel;
        border-top: solid $accent;
        padding: 0 1;
    }
    #status-line {
        height: 2;
        background: $panel;
        border-top: solid $track;
        padding: 0 1;
    }
    #legend {
        height: 1;
        background: $ground;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("a", "set_opt('A')", "Option A", show=False),
        Binding("b", "set_opt('B')", "Option B", show=False),
        Binding("c", "set_opt('C')", "Option C", show=False),
        Binding("1", "set_scene('places_net')", "Scene 1", show=False),
        Binding("2", "set_scene('search_regex')", "Scene 2", show=False),
        Binding("3", "set_scene('bash_term')", "Scene 3", show=False),
        Binding("s", "next_scene", "Next scene", show=False),
        Binding("r", "toggle_regex", "Toggle regex", show=False),
        Binding("up", "move(-1)", "Up", show=False),
        Binding("down", "move(1)", "Down", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, option: str = "A", scene: str = "places_net", ready_file: str = "") -> None:
        super().__init__()
        self.option = option.upper()
        self.scene = scene
        self._ready_file = Path(ready_file) if ready_file else None
        self.regex_on = True
        self.folder_cursor = 1 if self.option == "B" else 0
        self.hit_cursor = 0

        p = PALETTES["corgi"]
        t = p.tokens
        self.register_theme(Theme(
            name="corgi",
            primary=t["accent"],
            secondary=t["source"],
            warning=t["warn"],
            error=t["alert"],
            success=t["ready"],
            accent=t["accent"],
            foreground=t["ink"],
            background=t["ground"],
            surface=t["panel"],
            panel=t["panel"],
            boost=t["selected"],
            dark=p.dark,
            variables=dict(t),
        ))
        self.theme = "corgi"

    @property
    def pal(self) -> dict[str, str]:
        return PALETTES["corgi"].tokens

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def compose(self) -> ComposeResult:
        yield TopBar(id="top-bar")
        yield ActionStrip(id="action-strip")
        with Vertical(id="main-body"):
            yield OptionBSearchSheet(id="opt-b-sheet-hdr", classes="hidden")
            with Horizontal(id="workspace"):
                yield QuickDockProto(id="dock-c", classes="hidden")
                yield LeftRailPane(id="left-rail")
                yield OptionBLaunchpadPane(id="b-launchpad", classes="hidden")
                yield FolderListPane(id="folder-col")
                yield OptionBLockedNoticePane(id="b-locked-notice", classes="hidden")
                yield FilesOrHitsPane(id="files-col")
                yield DossierPane(id="dossier-col")
                yield BashDrawerPane(id="bash-right", classes="hidden")
            yield BashDrawerPane(id="bash-bottom", classes="hidden")
        yield Static(id="status-line")
        yield LegendBar(id="legend")

    def on_mount(self) -> None:
        self._sync_layout()
        self.call_after_refresh(self._after_ready)

    def _after_ready(self) -> None:
        self._sync_layout()
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")
            self._ready_file = None

    def on_resize(self) -> None:
        self.call_after_refresh(self._sync_layout)

    def _sync_layout(self) -> None:
        w = max(80, self.size.width or 120)
        h = max(24, self.size.height or 34)
        opt = self.option
        sc = self.scene

        dock_c = self.query_one("#dock-c")
        left_rail = self.query_one("#left-rail")
        b_launch = self.query_one("#b-launchpad")
        b_locked = self.query_one("#b-locked-notice")
        folder_col = self.query_one("#folder-col")
        files_col = self.query_one("#files-col")
        dossier_col = self.query_one("#dossier-col")
        bash_right = self.query_one("#bash-right")
        bash_bottom = self.query_one("#bash-bottom")
        b_sheet_hdr = self.query_one("#opt-b-sheet-hdr")
        status_line = self.query_one("#status-line", Static)

        # Reset all optional containers first
        for wgt in (dock_c, left_rail, b_launch, b_locked, folder_col, files_col, dossier_col, bash_right, bash_bottom, b_sheet_hdr):
            wgt.set_class(True, "hidden")

        if opt == "A":
            if sc == "places_net":
                left_rail.set_class(False, "hidden")
                folder_col.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(w < 135, "hidden")
                left_rail.styles.width = "26%" if w >= 135 else "30%"
                folder_col.styles.width = "28%" if w >= 135 else "34%"
                dossier_col.styles.width = "24%"
            elif sc == "search_regex":
                left_rail.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(False, "hidden")
                left_rail.styles.width = "22%"
                dossier_col.styles.width = "32%"
            else:  # bash_term
                left_rail.set_class(w < 135, "hidden")
                folder_col.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(False, "hidden")
                bash_bottom.set_class(False, "hidden")
                left_rail.styles.width = "22%"
                folder_col.styles.width = "24%" if w >= 135 else "32%"
                dossier_col.styles.width = "28%" if w >= 135 else "32%"
                bash_bottom.styles.height = 14 if h >= 40 else 11

        elif opt == "B":
            if sc == "places_net":
                b_launch.set_class(False, "hidden")
                folder_col.set_class(False, "hidden")
                b_locked.set_class(False, "hidden")
                b_launch.styles.width = "46%"
                folder_col.styles.width = "29%"
                b_locked.styles.width = "25%"
            elif sc == "search_regex":
                b_sheet_hdr.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(False, "hidden")
                dossier_col.styles.width = "44%"
            else:  # bash_term -> full-height right Bash split!
                folder_col.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                bash_right.set_class(False, "hidden")
                folder_col.styles.width = "26%"
                bash_right.styles.width = "46%"

        else:  # opt == "C"
            dock_c.set_class(False, "hidden")
            dock_c.styles.width = 25 if w >= 135 else 23
            if sc == "places_net":
                folder_col.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(w < 135, "hidden")
                folder_col.styles.width = "30%" if w >= 135 else "38%"
                dossier_col.styles.width = "25%"
            elif sc == "search_regex":
                files_col.set_class(False, "hidden")
                dossier_col.set_class(False, "hidden")
                dossier_col.styles.width = "32%"
            else:  # bash_term -> Tabbed Bottom Workbench Console
                folder_col.set_class(False, "hidden")
                files_col.set_class(False, "hidden")
                dossier_col.set_class(w < 135, "hidden")
                bash_bottom.set_class(False, "hidden")
                folder_col.styles.width = "26%" if w >= 135 else "34%"
                dossier_col.styles.width = "25%"
                bash_bottom.styles.height = 13 if h >= 40 else 10

        status = Text(no_wrap=True, overflow="crop")
        status.append(" LOG · ", style=f"bold {self.pal['accent']}")
        if sc == "places_net":
            status.append("Probed Z:\\Eng_Powertrain_Share (SMB 14 ms) · 3 ACL-restricted + 1 offline folder grayed out", style=str(self.pal["ink"]))
        elif sc == "search_regex":
            status.append("Content Regex 'TORQUE_LIM_\\d+' (ext:a2l,c,h) · 12 hits in 4 files (18 ms via rg) · 3 locked dirs skipped", style=str(self.pal["ink"]))
        else:
            status.append("Git Bash attached · cwd synced to /z/Eng_Powertrain_Share/EV_MOTOR_2026 · Alt+! for full interactive shell", style=str(self.pal["ink"]))
        status_line.update(status)

        for wid in ("#top-bar", "#action-strip", "#dock-c", "#left-rail", "#b-launchpad", "#b-locked-notice", "#opt-b-sheet-hdr", "#folder-col", "#files-col", "#dossier-col", "#bash-right", "#bash-bottom", "#legend"):
            self.query_one(wid).refresh()

    def action_set_opt(self, opt: str) -> None:
        self.option = opt
        self.folder_cursor = 1 if opt == "B" else 0
        self._sync_layout()

    def action_set_scene(self, scene: str) -> None:
        self.scene = scene
        self._sync_layout()

    def action_next_scene(self) -> None:
        order = ("places_net", "search_regex", "bash_term")
        self.scene = order[(order.index(self.scene) + 1) % len(order)]
        self._sync_layout()

    def action_toggle_regex(self) -> None:
        self.regex_on = not self.regex_on
        self._sync_layout()

    def action_move(self, delta: int) -> None:
        if self.scene == "search_regex":
            self.hit_cursor = max(0, min(len(SEARCH_HITS) - 1, self.hit_cursor + delta))
        elif self.option == "A":
            # Auto-skip locked folders
            idx = self.folder_cursor
            while 0 <= idx + delta < len(NET_FOLDERS):
                idx += delta
                if NET_FOLDERS[idx].access == "ok":
                    self.folder_cursor = idx
                    break
        elif self.option == "B":
            self.folder_cursor = max(0, min(len(NET_FOLDERS) - 1, self.folder_cursor + delta))
        else:
            ok_len = sum(1 for f in NET_FOLDERS if f.access == "ok")
            self.folder_cursor = max(0, min(ok_len - 1, self.folder_cursor + delta))
        self._sync_layout()


def export_svgs() -> None:
    here = Path(__file__).resolve().parent
    svg_dir = here / "captures" / "svg"
    svg_dir.mkdir(parents=True, exist_ok=True)
    plan = [
        (opt, sc, cols, rows)
        for opt in ("A", "B", "C")
        for sc in ("places_net", "search_regex", "bash_term")
        for cols, rows in ((150, 44), (120, 34))
    ]

    async def _run_one(opt: str, sc: str, cols: int, rows: int) -> None:
        app = RevampProtoApp(option=opt, scene=sc)
        async with app.run_test(size=(cols, rows)) as pilot:
            await pilot.pause()
            await pilot.pause()
            out = svg_dir / f"opt{opt}__{sc}_{cols}x{rows}.svg"
            app.save_screenshot(str(out))

    for opt, sc, cols, rows in plan:
        asyncio.run(_run_one(opt, sc, cols, rows))
    print(f"Exported {len(plan)} headless SVGs to {svg_dir}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--option", default="A", choices=("A", "B", "C"))
    parser.add_argument("--scene", default="places_net", choices=("places_net", "search_regex", "bash_term"))
    parser.add_argument("--ready-file", default="")
    parser.add_argument("--shot", action="store_true")
    args = parser.parse_args()
    if args.shot:
        export_svgs()
        return
    RevampProtoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
