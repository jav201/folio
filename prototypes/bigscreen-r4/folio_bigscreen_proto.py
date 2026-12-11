"""Round 4 /tui-design 3-Option Big-Screen (1440p) Prototype for folio.

Compares three distinct Big-Screen architectures at half-1440p (150x44) and full-1440p (200x52):
  Option A — Command Center: Live QuickDock + Miller + Files + Live Dossier Preview (5 panes full / 4 half)
  Option B — Fluid Miller + Tall Preview: Calm 4-col Miller + Tall Dossier Preview (no Dock rail in Explorer)
  Option C — Full-Screen Cockpit: Expanded columns + Docked 6-row Split Console (Marked Queue | Live Log & Tool Output)

Interactive controls:
  a/b/c (or 1/2/3) switch option · f toggle Explorer/Workbench · / toggle Root Finder
  w cycle AUTO/BIG/COMPACT · up/down move selection (live preview updates) · p pin · q quit
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.events import Resize
from textual.theme import Theme
from textual.widgets import Input, Static

from folio.models import clip
from folio.themes import PALETTES, render_bar


@dataclass(frozen=True)
class MockFile:
    name: str
    ftype: str
    size: str
    size_bytes: int
    mtime: str
    preview_kind: str  # "text" | "binary" | "zip"
    preview_lines: tuple[str, ...]
    strings: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class MockFolder:
    name: str
    path: str
    parent: str
    files_count: int
    size_str: str
    size_bytes: int
    mtime: str
    files: tuple[MockFile, ...]


@dataclass(frozen=True)
class MockHit:
    rel_path: str
    folder_path: str
    is_dir: bool
    meta: str
    file_ref: MockFile | None = None


A2L_PREVIEW = (
    "/* ASAP2 Calibration Description · EV_MOTOR_2026 Rev 4.2 */",
    "ASAP2_VERSION 1 71",
    "/begin PROJECT EV_MOTOR_2026 \"Dual-Inverter Traction ECU\"",
    "  /begin HEADER \"Torque & Thermal Calibration Set\"",
    "    VERSION \"RC4.2.1\"",
    "    PROJECT_NO EV2026_TRACTION_04",
    "  /end HEADER",
    "  /begin MODULE Inverter_Main \"TC397 Main Control\"",
    "    /begin CHARACTERISTIC Torque_Max_Lim_Nm",
    "      \"Peak continuous shaft torque envelope (Nm)\"",
    "      CURVE 0x8004A120 __FLOAT32_IEEE 0 Nm_Conv 0.0 480.0",
    "      /begin AXIS_DESCR STD_AXIS Rotor_Speed_RPM RPM_Conv 12 0 14000",
    "      /end AXIS_DESCR",
    "    /end CHARACTERISTIC",
    "    /begin CHARACTERISTIC Thermal_Derate_Map",
    "      \"Stator temp derating factor vs DC bus voltage\"",
    "      MAP 0x8004A280 __FLOAT32_IEEE 0 Pct_Conv 0.0 100.0",
    "      /begin AXIS_DESCR STD_AXIS Stator_Temp_C Temp_Conv 8 60 175",
    "      /end AXIS_DESCR",
    "    /end CHARACTERISTIC",
    "    /begin MEASUREMENT Phase_Current_RMS_A",
    "      \"Filtered 3-phase stator RMS current\"",
    "      FLOAT32_IEEE Amp_Conv 0 0 0.0 650.0",
    "      ECU_ADDRESS 0x70012040",
    "    /end MEASUREMENT",
    "  /end MODULE",
    "/end PROJECT",
)

S19_HEX_16 = (
    "000000  53 30 30 46 30 30 30 30  45 56 5F 4D 4F 54 4F 52  S00F0000EV_MOTOR",
    "000010  5F 32 30 32 36 5F 52 43  34 0D 0A 53 33 31 35 38  _2026_RC4..S3158",
    "000020  30 30 30 30 30 30 30 34  41 32 30 30 30 38 30 30  00000004A2000800",
    "000030  30 31 46 34 30 30 30 30  30 32 35 38 30 30 30 30  01F4000002580000",
    "000040  30 33 45 38 30 30 30 30  44 39 0D 0A 53 33 31 35  03E80000D9..S315",
    "000050  38 30 30 30 30 30 31 30  30 30 34 38 30 30 30 30  8000001000480000",
    "000060  30 31 32 43 30 30 30 30  30 30 46 46 30 30 30 30  012C000000FF0000",
    "000070  37 32 39 41 42 43 44 45  34 31 0D 0A 53 33 31 35  729ABCDE41..S315",
    "000080  38 30 30 30 30 30 32 30  46 46 46 46 30 30 30 30  80000020FFFF0000",
    "000090  31 39 39 39 41 35 35 41  30 30 30 31 30 30 30 32  1999A55A00010002",
    "0000A0  30 30 30 33 30 30 30 34  38 42 0D 0A 53 37 30 35  000300048B..S705",
    "0000B0  38 30 30 30 30 30 30 30  37 41 0D 0A 00 00 00 00  800000007A......",
)

CSV_PREVIEW = (
    "rpm,torque_cmd_nm,torque_meas_nm,stator_c,vdc_bus,eff_pct",
    "500,120.0,119.4,42.1,398.2,91.4",
    "1000,240.0,239.1,44.8,397.9,93.8",
    "2000,360.0,358.9,49.3,396.5,95.2",
    "3000,420.0,418.7,56.0,395.1,96.1",
    "4500,450.0,448.2,64.5,393.8,96.4",
    "6000,410.0,409.0,73.2,392.0,95.9",
    "8000,325.0,324.1,84.7,390.4,94.6",
    "10000,260.0,259.3,96.1,389.2,93.1",
    "12000,210.0,208.8,108.4,388.5,91.8",
    "14000,175.0,174.0,119.0,387.9,90.2",
)

ZIP_PREVIEW = (
    "  627.0 KB  firmware/ecu_v4_2.s19",
    "   40.2 KB  calibration/torque_map.a2l",
    "   18.0 KB  calibration/baseline.csv",
    "   12.6 KB  calibration/thermal_limit.csv",
    "    5.1 KB  docs/release_notes_rc4.md",
    "    2.4 KB  checksums/sha256_manifest.txt",
)

F_TORQUE = MockFile(
    "torque_map.a2l", "A2L", "40.2 KB", 41200, "Today 12:55", "text", A2L_PREVIEW,
    note="UTF-8 · 16 KiB head + 8 KiB tail · 27 lines shown (Tall Big-Screen Preview)",
)
F_ECU = MockFile(
    "ecu_v4_2.s19", "S19", "627.0 KB", 642000, "Today 11:18", "binary", S19_HEX_16,
    strings=("EV_MOTOR_2026_RC4", "TC397_INV_MAIN", "TORQUE_MAP_V4", "CRC32_OK", "BOOT_REV_04"),
    note="Binary · 16-byte wide hex dump (192 B sample) + printable ASCII strings",
)
F_CSV = MockFile(
    "baseline.csv", "CSV", "18.0 KB", 18400, "Today 10:42", "text", CSV_PREVIEW,
    note="UTF-8 CSV · 6 columns · 11 rows shown",
)
F_THERM = MockFile(
    "thermal_limit.csv", "CSV", "12.6 KB", 12900, "09 Dec 2026", "text", CSV_PREVIEW[:8],
    note="UTF-8 CSV · thermal derating curve",
)
F_NOTES = MockFile(
    "cal_notes.md", "MD", "5.1 KB", 5100, "08 Dec 2026", "text",
    ("# EV_MOTOR_2026 Calibration Notes", "", "- Validated peak torque curve at 400V DC bus", "- Thermal derate starts at 145 C stator", "- Ready for RC4 zip package & dyno sign-off"),
    note="UTF-8 Markdown · 5 lines",
)
F_ZIP = MockFile(
    "EV_MOTOR_rc4.zip", "ZIP", "705.3 KB", 722200, "Today 12:10", "zip", ZIP_PREVIEW,
    note="ZIP · 6 files · 705.3 KB -> 1.4 MB (50% saved) · z Extract",
)

FOLDERS: tuple[MockFolder, ...] = (
    MockFolder("calibration", r"D:\Projects\EV_MOTOR_2026\calibration", r"D:\Projects\EV_MOTOR_2026", 5, "702.9 KB", 719600, "Today 12:55", (F_TORQUE, F_ECU, F_CSV, F_THERM, F_NOTES)),
    MockFolder("firmware", r"D:\Projects\EV_MOTOR_2026\firmware", r"D:\Projects\EV_MOTOR_2026", 3, "812.4 KB", 831900, "Today 11:18", (F_ECU, F_ZIP, F_NOTES)),
    MockFolder("reports", r"D:\Projects\EV_MOTOR_2026\reports", r"D:\Projects\EV_MOTOR_2026", 2, "23.1 KB", 23600, "09 Dec 2026", (F_CSV, F_NOTES)),
    MockFolder("releases", r"D:\Projects\EV_MOTOR_2026\releases", r"D:\Projects\EV_MOTOR_2026", 2, "710.4 KB", 727300, "Today 12:10", (F_ZIP, F_NOTES)),
)

PARENT_SIBLINGS = (
    ("Clients", r"D:\Projects\Clients", "Clients"),
    ("EV_MOTOR_2026", r"D:\Projects\EV_MOTOR_2026", "Work"),
    ("Releases_2026", r"D:\Projects\Releases_2026", "Work"),
    ("Internal_Tools", r"D:\Projects\Internal_Tools", ""),
    ("Scratch_Logs", r"D:\Projects\Scratch_Logs", ""),
)

FINDER_HITS: tuple[MockHit, ...] = (
    MockHit("EV_MOTOR_2026/calibration/torque_map.a2l", r"D:\Projects\EV_MOTOR_2026\calibration", False, "40.2 KB", F_TORQUE),
    MockHit("Clients/Acme_Auto/torque_bench", r"D:\Projects\Clients\Acme_Auto\torque_bench", True, "folder", None),
    MockHit("EV_MOTOR_2026/calibration/ecu_v4_2.s19", r"D:\Projects\EV_MOTOR_2026\calibration", False, "627.0 KB", F_ECU),
    MockHit("EV_MOTOR_2026/calibration/baseline.csv", r"D:\Projects\EV_MOTOR_2026\calibration", False, "18.0 KB", F_CSV),
    MockHit("Releases_2026/EV_MOTOR_rc4.zip", r"D:\Projects\Releases_2026", False, "705.3 KB", F_ZIP),
)

ANCHORS = ("~", "C:", "D:", "E:")

MARKED_ITEMS = (
    ("ecu_v4_2.s19", r"EV_MOTOR_2026\calibration", "627.0 KB"),
    ("torque_map.a2l", r"EV_MOTOR_2026\calibration", "40.2 KB"),
    ("baseline.csv", r"EV_MOTOR_2026\calibration", "18.0 KB"),
)

CONSOLE_LOG_LINES = (
    ("12:55:08", "INFO", "PowerShell capture `Get-FileHash ecu_v4_2.s19` -> SHA256 9F4A...82C1 (exit 0)"),
    ("12:54:41", "INFO", "Pinned [2] calibration in 'Work' · Explorer sort: ★PIN folders / SIZE↓ files"),
    ("12:54:12", "INFO", "Find 'torque' · 5 hit(s) across 48 dirs · 1 mount skipped (0.04s)"),
    ("12:53:05", "INFO", "Marked 3 items across EV_MOTOR_2026/calibration (685.2 KB ready for c/m/z/s)"),
)


class ProtoQuickDock(Static):
    """Expanded Big-Screen QuickDock (24-28 cols): Group Switcher, [1]-[9] Pins, Other Groups, Recents & Queue."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(18, self.content_size.width or 24)
        out = Text(no_wrap=True, overflow="crop")

        pill = clip("◀ WORK (1/3) ▶", w).rstrip()
        out.append(pill + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append("[/]", style=f"bold {pal['accent']}")
        out.append(" grp ", style=str(pal["dim"]))
        out.append("^G", style=f"bold {pal['accent']}")
        out.append(" set ", style=str(pal["dim"]))
        out.append("a", style=f"bold {pal['accent']}")
        out.append(" open\n\n", style=str(pal["dim"]))

        pins = [
            ("1", "EV_MOTOR_2026", False),
            ("2", "calibration", True),
            ("3", "Releases_2026", False),
            ("4", "firmware", False),
        ]
        for slot, lbl, act in pins:
            st = f"bold {pal['accent']}" if act else str(pal["ink"])
            out.append(f"[{slot}] ", style=f"bold {pal['accent']}")
            out.append(clip(lbl, w - 4).rstrip() + "\n", style=st)

        out.append("\nOTHER GROUPS ", style=f"bold {pal['dim']}")
        out.append("[/]\n", style=f"bold {pal['accent']}")
        for og, cnt in (("Clients", 3), ("Repos", 4)):
            nw = max(6, w - 8)
            out.append("· ", style=str(pal["dim"]))
            out.append(f"{clip(og, nw).rstrip():<{nw}}", style=str(pal["source"]))
            out.append(f" ({cnt})\n", style=str(pal["dim"]))

        out.append("\nRECENT ROOTS ", style=f"bold {pal['dim']}")
        out.append("^O\n", style=f"bold {pal['accent']}")
        for rec in ("Acme_Auto", "s19_app", "folio", "dyno_logs_2026"):
            out.append(f"  {clip(rec, w - 2).rstrip()}\n", style=str(pal["ink"]))

        out.append(f"\nMARKED QUEUE ({len(MARKED_ITEMS)})\n", style=f"bold {pal['accent']}")
        for name, _rel, sz in MARKED_ITEMS:
            nw = max(6, w - 12)
            out.append(f" * {clip(name, nw).rstrip():<{nw}} ", style=str(pal["ink"]))
            out.append(f"{sz:>8}\n", style=str(pal["dim"]))
        out.append(clip("  685.2 KB · c/m/z/s", w).rstrip() + "\n", style=str(pal["source"]))
        out.append(clip("  y Paths · X Clear", w).rstrip(), style=str(pal["dim"]))
        return out


class ProtoParentPane(Static):
    """Left Miller Parent / FIND ROOT column."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(14, self.content_size.width or 22)
        out = Text(no_wrap=True, overflow="crop")
        if app.scene == "finder":
            out.append("FIND ROOT\n", style=f"bold {pal['accent']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            out.append(f"▾ {clip('Projects', w - 2).rstrip()}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            for name, _p, grp in PARENT_SIBLINGS:
                mark = " ★" if grp else ""
                out.append(f"  ▸ {clip(name, w - 6).rstrip()}", style=str(pal["dim"]))
                if mark:
                    out.append(mark, style=str(pal["accent"] if grp == "Work" else pal["source"]))
                out.append("\n")
            return out

        out.append("PARENT: ", style=f"bold {pal['dim']}")
        out.append(clip("Projects", w - 8).rstrip() + "\n", style=f"bold {pal['ink']}")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for name, _p, grp in PARENT_SIBLINGS:
            act = name == "EV_MOTOR_2026"
            mark = " ★" if grp else ""
            nw = max(6, w - 3 - len(mark))
            if act:
                out.append(f"▸ {clip(name, nw).rstrip()}{mark}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f"  {clip(name, nw).rstrip()}", style=str(pal["ink"]))
                if mark:
                    out.append(mark, style=str(pal["accent"] if grp == "Work" else pal["source"]))
                out.append("\n")
        return out


class ProtoFoldersPane(Static):
    """Center Miller Current Folders pane with root chips and sort badge."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(18, self.content_size.width or 32)
        out = Text(no_wrap=True, overflow="crop")

        out.append("ROOTS ", style=f"bold {pal['dim']}")
        x = 6
        for anc in ANCHORS:
            chip = f" {anc} "
            if x + len(chip) > w:
                break
            st = f"bold {pal['ground']} on {pal['accent']}" if anc == "D:" else f"{pal['ink']} on {pal['elevated']}"
            out.append(chip, style=st)
            x += len(chip)
            if x < w:
                out.append(" ")
                x += 1
        if w - x >= 8:
            out.append("d cycle", style=str(pal["dim"]))
        out.append("\n")

        sort_pill = "o ★PIN"
        out.append("FOLDERS IN: ", style=f"bold {pal['dim']}")
        name_b = max(6, w - 12 - 5 - len(sort_pill) - 1)
        nm = clip("EV_MOTOR_2026", name_b).rstrip()
        out.append(nm, style=f"bold {pal['source']}")
        out.append(f" ({len(FOLDERS)})", style=str(pal["dim"]))
        used = 12 + len(nm) + 4
        if w - used >= len(sort_pill) + 1:
            out.append(" " * (w - used - len(sort_pill)))
            out.append("o ", style=f"bold {pal['accent']}")
            out.append("★PIN", style=str(pal["source"]))
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        for idx, f in enumerate(FOLDERS):
            sel = idx == app.folder_cursor
            grp = "Work" if f.name in {"calibration", "releases"} else ""
            badge = f" ★ {grp}" if (grp and w >= 28) else (" ★" if grp else "")
            tail = " ›" if sel else ""
            nw = max(6, w - len(badge) - len(tail) - 3)
            ns = clip(f.name, nw).rstrip()
            pad = max(1, w - 2 - len(ns) - len(badge) - len(tail))
            if sel:
                out.append(clip(f"▸ {ns}{' ' * pad}{badge}{tail}", w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f"  {ns}", style=str(pal["ink"]))
                if badge:
                    out.append(" " * pad)
                    out.append(badge, style=f"bold {pal['accent']}")
                out.append("\n")

        out.append("\n  p", style=f"bold {pal['accent']}")
        out.append(" pin -> Work\n", style=str(pal["dim"]))
        out.append("  ^G", style=f"bold {pal['accent']}")
        out.append(" assign group\n", style=str(pal["dim"]))
        out.append("  ←/→", style=f"bold {pal['accent']}")
        out.append(" glide parent/child", style=str(pal["dim"]))
        return out


class ProtoFilesFinderPane(Static):
    """Explorer Files table OR Root Finder hits list."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 48)
        out = Text(no_wrap=True, overflow="crop")

        if app.scene == "finder":
            sort_pill = "o RANK"
            hdr_pfx = "FIND RESULTS "
            meta = clip(f"under D:\\Projects · {len(FINDER_HITS)} hits · 48 dirs", max(10, w - len(hdr_pfx) - len(sort_pill) - 2)).rstrip()
            out.append(hdr_pfx, style=f"bold {pal['accent']}")
            out.append(meta, style=str(pal["source"]))
            used = len(hdr_pfx) + len(meta)
            if w - used >= len(sort_pill) + 1:
                out.append(" " * (w - used - len(sort_pill)))
                out.append("o ", style=f"bold {pal['accent']}")
                out.append("RANK", style=str(pal["source"]))
            out.append("\n")
            out.append("─" * w + "\n", style=str(pal["track"]))
            for idx, hit in enumerate(FINDER_HITS):
                sel = idx == app.file_cursor % len(FINDER_HITS)
                tag = "[DIR ]" if hit.is_dir else "[FILE]"
                badge = " ★ Work" if ("EV_MOTOR" in hit.rel_path and w >= 56) else (" ★" if "EV_MOTOR" in hit.rel_path else "")
                mw = 9
                pw = max(10, w - 10 - mw - len(badge) - 2)
                rel = clip(hit.rel_path, pw).rstrip()
                if sel:
                    out.append(clip(f"▸ {tag} {rel:<{pw}} {hit.meta:>{mw}}{badge}", w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append("  ", style=str(pal["dim"]))
                    out.append(tag, style=f"bold {pal['accent']}" if hit.is_dir else f"bold {pal['source']}")
                    out.append(f" {rel:<{pw}} ", style=str(pal["ink"]))
                    out.append(f"{hit.meta:>{mw}}", style=str(pal["dim"]))
                    if badge:
                        out.append(badge, style=f"bold {pal['accent']}")
                    out.append("\n")
            out.append("\n  p", style=f"bold {pal['accent']}")
            out.append(" pin · ", style=str(pal["dim"]))
            out.append("g", style=f"bold {pal['accent']}")
            out.append(" reveal · ", style=str(pal["dim"]))
            out.append("↵", style=f"bold {pal['accent']}")
            out.append(" Open · ", style=str(pal["dim"]))
            out.append("preview live ->", style=str(pal["source"]))
            return out

        cur = FOLDERS[app.folder_cursor]
        sort_pill = "o SIZE↓"
        out.append("FILES IN: ", style=f"bold {pal['dim']}")
        cnt = f" ({len(cur.files)})"
        grp = " ★ Work" if cur.name in {"calibration", "releases"} else ""
        nm = clip(cur.name, max(8, w - 10 - len(cnt) - len(grp) - len(sort_pill) - 2)).rstrip()
        out.append(nm, style=f"bold {pal['ink']}")
        out.append(cnt, style=str(pal["source"]))
        if grp:
            out.append(grp, style=f"bold {pal['accent']}")
        used = 10 + len(nm) + len(cnt) + len(grp)
        if w - used >= len(sort_pill) + 1:
            out.append(" " * (w - used - len(sort_pill)))
            out.append("o ", style=f"bold {pal['accent']}")
            out.append("SIZE↓", style=str(pal["source"]))
        out.append("\n")

        show_mtime = w >= 48
        show_type = w >= 34
        sw = 9
        mw = 12 if show_mtime else 0
        tw = 6 if show_type else 0
        nw = max(10, w - sw - mw - tw - 6)
        out.append("  ", style=str(pal["dim"]))
        out.append(f"{'NAME':<{nw}}", style=f"bold {pal['dim']}")
        if show_type:
            out.append(f" {'TYPE':<{tw}}", style=f"bold {pal['dim']}")
        out.append(f" {'SIZE ▼':>{sw}}", style=f"bold {pal['accent']}")
        if show_mtime:
            out.append(f" {'MODIFIED':>{mw}}", style=f"bold {pal['dim']}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        for idx, fl in enumerate(cur.files):
            sel = idx == (app.file_cursor % len(cur.files))
            mk = fl.name in {"ecu_v4_2.s19", "torque_map.a2l", "baseline.csv"}
            pfx = "▸*" if (sel and mk) else ("▸ " if sel else ("* " if mk else "  "))
            nc = clip(fl.name, nw).rstrip()
            if sel:
                row = f"{pfx}{nc:<{nw}}"
                if show_type:
                    row += f" {fl.ftype:<{tw}}"
                row += f" {fl.size:>{sw}}"
                if show_mtime:
                    row += f" {fl.mtime:>{mw}}"
                out.append(clip(row, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(pfx, style=f"bold {pal['accent']}" if mk else str(pal["dim"]))
                out.append(f"{nc:<{nw}}", style=str(pal["ink"]))
                if show_type:
                    tc = pal["source"] if fl.ftype in {"A2L", "S19", "CSV", "ZIP"} else pal["dim"]
                    out.append(f" {fl.ftype:<{tw}}", style=str(tc))
                out.append(f" {fl.size:>{sw}}", style=str(pal["ink"]))
                if show_mtime:
                    out.append(f" {fl.mtime:>{mw}}", style=str(pal["dim"]))
                out.append("\n")

        out.append("\n  Space", style=f"bold {pal['accent']}")
        out.append(" mark · ", style=str(pal["dim"]))
        out.append("o/O", style=f"bold {pal['accent']}")
        out.append(" sort · ", style=str(pal["dim"]))
        out.append("↵", style=f"bold {pal['accent']}")
        out.append(" Open", style=str(pal["dim"]))
        return out


class ProtoRichWorkbenchTree(Static):
    """Big-Screen Workbench FolioTree: 14-cell SCALE bar + FILES + TYPE + SIZE + MODIFIED."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.content_size.width or 90)
        out = Text(no_wrap=True, overflow="crop")

        bar_w = 14 if w >= 86 else 8
        show_files = w >= 92
        hdr_right = (
            f"{'SCALE':<{bar_w}}  {'FILES':>6}  {'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
            if show_files
            else f"{'SCALE':<{bar_w}}  {'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
        )
        hdr_left = "  NAME · o NAME A-Z"
        out.append(hdr_left, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_left) - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        rows = [
            (0, True, "EV_MOTOR_2026", "Folder", "12", "2.2 MB", 2200000, 2200000, "Today 12:55", False),
            (1, True, "calibration", "Folder", "5", "702.9 KB", 719600, 831900, "Today 12:55", False),
            (2, False, "torque_map.a2l", "A2L", "—", "40.2 KB", 41200, 642000, "Today 12:55", True),
            (2, False, "ecu_v4_2.s19", "S19", "—", "627.0 KB", 642000, 642000, "Today 11:18", True),
            (2, False, "baseline.csv", "CSV", "—", "18.0 KB", 18400, 642000, "Today 10:42", True),
            (2, False, "thermal_limit.csv", "CSV", "—", "12.6 KB", 12900, 642000, "09 Dec 2026", False),
            (2, False, "cal_notes.md", "MD", "—", "5.1 KB", 5100, 642000, "08 Dec 2026", False),
            (1, True, "firmware", "Folder", "3", "812.4 KB", 831900, 831900, "Today 11:18", False),
            (1, True, "releases", "Folder", "2", "710.4 KB", 727300, 831900, "Today 12:10", False),
            (1, True, "reports", "Folder", "2", "23.1 KB", 23600, 831900, "09 Dec 2026", False),
        ]
        sel_idx = 2 + (app.file_cursor % 5)
        for idx, (depth, is_dir, name, ftype, fcnt, sz, sb, smax, mtime, mk) in enumerate(rows):
            sel = idx == sel_idx
            pfx = ("▸ " if sel else "  ") + ("* " if mk else "  ") + ("  " * depth) + ("▾ " if (is_dir and depth <= 1 and name in {"EV_MOTOR_2026", "calibration"}) else ("▸ " if is_dir else "  "))
            nw = max(8, w - len(pfx) - len(hdr_right) - 2)
            row = Text(no_wrap=True, overflow="crop")
            row.append(pfx, style=str(pal["accent"] if sel else pal["dim"]))
            row.append(f"{clip(name, nw).rstrip():<{nw}}  ", style=f"bold {pal['accent']}" if sel else str(pal["ink"]))
            bfg = str(pal["accent"] if sel else pal["source"])
            row.append_text(render_bar(sb, smax, "block", bar_w, bfg, str(pal["track"])))
            if show_files:
                row.append(f"  {fcnt:>6}", style=str(pal["dim"]))
            row.append(f"  {ftype:<6}  {sz:>9}  {mtime:<11}")
            if sel:
                row.stylize(f"on {pal['selected']}")
            out.append_text(row)
            out.append("\n")
        return out


class ProtoTallDossierPane(Static):
    """Big-Screen Tall Live Dossier Preview (28+ lines text / 16-byte wide hex / ZIP manifest)."""

    can_focus = True

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(28, self.content_size.width or 56)
        h = max(12, self.content_size.height or 40)
        out = Text(no_wrap=True, overflow="crop")

        fl = app.active_preview_file()
        out.append("LIVE DOSSIER PREVIEW  ", style=f"bold {pal['accent']}")
        out.append(clip(fl.name, max(10, w - 24)).rstrip() + "\n", style=f"bold {pal['ink']}")
        out.append(f"{fl.ftype} · {fl.size} · {fl.mtime}\n", style=str(pal["source"]))
        out.append(clip(rf"D:\Projects\EV_MOTOR_2026\calibration\{fl.name}", w).rstrip() + "\n\n", style=str(pal["dim"]))

        # Compact 1-row quick-action chips when wide, 2-row when narrower
        chips = [("e", "Open"), ("x", "Explorer"), ("y", "CopyPath"), ("s", "Tools"), (":", "PS"), ("z", "Zip")]
        if w >= 68:
            for idx, (k, lbl) in enumerate(chips):
                if idx:
                    out.append("  ")
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl}", style=str(pal["ink"]))
            out.append("\n")
        else:
            for row_chips in (chips[:3], chips[3:]):
                for idx, (k, lbl) in enumerate(row_chips):
                    if idx:
                        out.append("  ")
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                    out.append(f" {lbl:<8}", style=str(pal["ink"]))
                out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        avail_lines = max(6, h - 10)
        if fl.preview_kind == "binary":
            out.append("BINARY 16-BYTE WIDE HEX DUMP\n", style=f"bold {pal['accent']}")
            for ln in fl.preview_lines[:avail_lines - 4]:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["source"]))
            if fl.strings:
                out.append("\nPRINTABLE STRINGS\n", style=f"bold {pal['dim']}")
                out.append(clip(" · ".join(fl.strings), w).rstrip() + "\n", style=str(pal["ink"]))
        elif fl.preview_kind == "zip":
            out.append("ZIP ARCHIVE MANIFEST (READ-ONLY)\n", style=f"bold {pal['accent']}")
            for ln in fl.preview_lines[:avail_lines - 2]:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["ink"]))
        else:
            out.append(f"HEAD PREVIEW (TALL BIG-SCREEN · {min(len(fl.preview_lines), avail_lines - 2)} LINES)\n", style=f"bold {pal['source']}")
            for idx, ln in enumerate(fl.preview_lines[: max(6, avail_lines - 2)], start=1):
                out.append(f"{idx:>2} ", style=str(pal["dim"]))
                out.append(clip(ln, max(10, w - 3)).rstrip() + "\n", style=str(pal["ink"]))

        out.append("\n" + clip(fl.note, w).rstrip(), style=str(pal["dim"]))
        return out


class ProtoCockpitConsole(Horizontal):
    """Option C Only: Docked 6-row Split Console (Marked Queue Staging | Live Activity & PowerShell Output)."""

    def compose(self) -> ComposeResult:
        yield Static(id="cockpit-queue")
        yield Static(id="cockpit-log")

    def refresh_console(self, pal: dict[str, str], total_w: int) -> None:
        qw = max(24, int(total_w * 0.42) - 4)
        lw = max(32, total_w - qw - 8)

        qtxt = Text(no_wrap=True, overflow="crop")
        q_head = f"MARKED QUEUE ({len(MARKED_ITEMS)} · 685.2 KB)  "
        q_hint = "c Copy · m Move · z Zip · s Tools · X Clear" if qw >= len(q_head) + 44 else "c/m/z/s · X Clear"
        qtxt.append(q_head, style=f"bold {pal['accent']}")
        qtxt.append(clip(q_hint, max(8, qw - len(q_head))).rstrip() + "\n", style=str(pal["dim"]))
        qtxt.append("─" * qw + "\n", style=str(pal["track"]))
        for name, rel, sz in MARKED_ITEMS:
            nw = max(12, min(22, qw // 3))
            rw = max(10, qw - nw - 13)
            qtxt.append(" * ", style=f"bold {pal['accent']}")
            qtxt.append(f"{clip(name, nw).rstrip():<{nw}} ", style=str(pal["ink"]))
            qtxt.append(f"{clip(rel, rw).rstrip():<{rw}} ", style=str(pal["dim"]))
            qtxt.append(f"{sz:>8}\n", style=str(pal["source"]))
        self.query_one("#cockpit-queue", Static).update(qtxt)

        ltxt = Text(no_wrap=True, overflow="crop")
        ltxt.append("LIVE ACTIVITY & LAST TOOL OUTPUT  ", style=f"bold {pal['source']}")
        ltxt.append("(: ad-hoc PS · l full log)\n", style=str(pal["dim"]))
        ltxt.append("─" * lw + "\n", style=str(pal["track"]))
        for ts, sev, msg in CONSOLE_LOG_LINES[:4]:
            ltxt.append(f"{ts} ", style=str(pal["dim"]))
            ltxt.append(f"{sev:<4} ", style=f"bold {pal['accent']}")
            ltxt.append(clip(msg, max(16, lw - 15)).rstrip() + "\n", style=str(pal["ink"]))
        self.query_one("#cockpit-log", Static).update(ltxt)


class ProtoLegendBar(Static):
    """1-row context KeyLegendBar."""

    can_focus = False

    def render(self) -> Text:
        app: BigScreenProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        if app.scene == "workbench":
            pairs = [
                ("f", "Expl"), ("w", "Big"), ("[/]", "Grp"), ("1-9", "Pins"), ("^O", "Hub"),
                ("/", "Filter"), ("^F", "Content"), ("o", "Sort"), ("s", "Tools"), (":", "PS"),
                ("a-c", "Opt"), ("?", "Keys"), ("q", "Quit"),
            ]
        elif app.scene == "finder":
            pairs = [
                ("f", "Work"), ("w", "Big"), ("/", "Find"), ("p", "Pin"), ("^G", "Grp"),
                ("g", "Reveal"), ("o", "Sort"), ("Alt+F", "Scope"), ("Alt+D", "Deep"),
                ("↵", "Open"), ("a-c", "Opt"), ("?", "Keys"), ("q", "Quit"),
            ]
        else:
            pairs = [
                ("f", "Work"), ("w", "Big"), ("/", "Find"), ("p", "Pin"), ("^G", "Grp"),
                ("[/]", "Grp"), ("o/O", "Sort"), ("↵", "Open"), ("Tab", "Pane"), ("d", "Drives"),
                ("a-c", "Opt"), ("?", "Keys"), ("q", "Quit"),
            ]
        ks = f"bold {pal['ground']} on {pal['accent']}"
        ls = f"{pal['ink']} on {pal['elevated']}"
        ss = f"{pal['dim']} on {pal['elevated']}"
        for idx, (k, lbl) in enumerate(pairs):
            if idx:
                out.append(" ", style=ss)
            out.append(f" {k} ", style=ks)
            out.append(f" {lbl}", style=ls)
        return out


class BigScreenProtoApp(App[None]):
    """Interactive Round 4 Big-Screen (1440p) prototype for Options A, B, and C."""

    AUTO_FOCUS = "#files"

    CSS = """
    Screen { background: $ground; color: $ink; }
    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #filter-row { height: 1; background: $panel; padding: 0 1; }
    #filter-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; }
    #main-body { height: 1fr; }
    #workspace { height: 1fr; }
    #dock { width: 25; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #parent { width: 16%; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #parent:focus { border-left: heavy $accent; }
    #folders { width: 20%; height: 100%; background: $ground; border-right: tall $track; padding: 0 1; }
    #folders:focus { border-left: heavy $accent; }
    #files { width: 26%; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #files:focus { border-left: heavy $accent; }
    #wb-tree { width: 1fr; height: 100%; background: $ground; border-right: tall $track; padding: 0 1; }
    #wb-tree:focus { border-left: heavy $accent; }
    #dossier { width: 1fr; height: 100%; background: $ground; padding: 0 1; }
    #dossier:focus { border-left: heavy $accent; }
    #cockpit-console { height: 7; background: $panel; border-top: tall $accent; padding: 0 1; }
    #cockpit-queue { width: 43%; height: 100%; border-right: tall $track; padding-right: 1; }
    #cockpit-log { width: 1fr; height: 100%; padding-left: 1; }
    #event-log { height: 1; background: $panel; color: $ink; padding: 0 1; }
    #key-legend { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    .hidden { display: none; }
    """

    BINDINGS = [
        Binding("a", "set_opt('A')", "Opt A", show=False),
        Binding("1", "set_opt('A')", "Opt A", show=False),
        Binding("b", "set_opt('B')", "Opt B", show=False),
        Binding("2", "set_opt('B')", "Opt B", show=False),
        Binding("c", "set_opt('C')", "Opt C", show=False),
        Binding("3", "set_opt('C')", "Opt C", show=False),
        Binding("f", "toggle_mode", "Mode", show=False),
        Binding("slash", "toggle_finder", "Find", show=False),
        Binding("up", "prev_item", "Up", show=False),
        Binding("k", "prev_item", "Up", show=False),
        Binding("down", "next_item", "Down", show=False),
        Binding("j", "next_item", "Down", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, option: str = "A", scene: str = "explorer", ready_file: str = "") -> None:
        super().__init__()
        self.option = option.upper()
        self.scene = scene
        self._ready_file = Path(ready_file) if ready_file else None
        self.pal = PALETTES["corgi"].tokens
        self.folder_cursor = 0
        self.file_cursor = 0  # 0 = torque_map.a2l (rich text preview); 1 = ecu_v4_2.s19 (16-byte hex!)
        if scene == "workbench":
            self.file_cursor = 1  # Show 16-byte wide hex dump on ecu_v4_2.s19 in Workbench!

        p = PALETTES["corgi"]
        t = p.tokens
        self.register_theme(Theme(
            name=p.name,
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

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def active_preview_file(self) -> MockFile:
        if self.scene == "finder":
            hit = FINDER_HITS[self.file_cursor % len(FINDER_HITS)]
            return hit.file_ref or F_TORQUE
        cur = FOLDERS[self.folder_cursor]
        return cur.files[self.file_cursor % len(cur.files)]

    def compose(self) -> ComposeResult:
        yield Static(id="top-bar")
        with Horizontal(id="filter-row"):
            init_q = "torque" if self.scene == "finder" else ""
            yield Input(value=init_q, placeholder="/ Find folders & files under D:\\Projects… · Enter runs · Esc clears", id="filter-input")
            yield Static(id="filter-badge")
        with Vertical(id="main-body"):
            with Horizontal(id="workspace"):
                yield ProtoQuickDock(id="dock")
                yield ProtoParentPane(id="parent")
                yield ProtoFoldersPane(id="folders")
                yield ProtoFilesFinderPane(id="files")
                yield ProtoRichWorkbenchTree(id="wb-tree")
                yield ProtoTallDossierPane(id="dossier")
            yield ProtoCockpitConsole(id="cockpit-console")
        yield Static(id="event-log")
        yield ProtoLegendBar(id="key-legend")

    def on_mount(self) -> None:
        self._apply_layout()
        self.call_after_refresh(self._after_mount)

    def _after_mount(self) -> None:
        self._apply_layout()
        target = "#wb-tree" if self.scene == "workbench" else "#files"
        self.query_one(target).focus()
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")

    def on_resize(self, _event: Resize) -> None:
        self.call_after_refresh(self._apply_layout)

    def _apply_layout(self) -> None:
        w = max(80, self.size.width)
        h = max(24, self.size.height)
        ultra_wide = w >= 180

        dock = self.query_one("#dock", ProtoQuickDock)
        parent = self.query_one("#parent", ProtoParentPane)
        folders = self.query_one("#folders", ProtoFoldersPane)
        files = self.query_one("#files", ProtoFilesFinderPane)
        wb_tree = self.query_one("#wb-tree", ProtoRichWorkbenchTree)
        dossier = self.query_one("#dossier", ProtoTallDossierPane)
        console = self.query_one("#cockpit-console", ProtoCockpitConsole)
        elog = self.query_one("#event-log", Static)

        show_console = self.option == "C" and h >= 38
        console.set_class(not show_console, "hidden")
        elog.set_class(show_console, "hidden")  # Option C integrates live log inside the docked cockpit console!

        if self.scene == "workbench":
            parent.set_class(True, "hidden")
            folders.set_class(True, "hidden")
            files.set_class(True, "hidden")
            dock.set_class(False, "hidden")
            wb_tree.set_class(False, "hidden")
            dossier.set_class(False, "hidden")
            dock.styles.width = 28 if ultra_wide else 25
            dossier.styles.width = "40%" if self.option == "A" else "42%"
        elif self.scene == "finder":
            wb_tree.set_class(True, "hidden")
            folders.set_class(True, "hidden")
            parent.set_class(False, "hidden")
            files.set_class(False, "hidden")
            dossier.set_class(False, "hidden")
            if self.option == "A":
                dock.set_class(False, "hidden")
                dock.styles.width = 24
                parent.styles.width = "14%"
                files.styles.width = "34%"
            else:
                dock.set_class(True, "hidden")
                parent.styles.width = "16%"
                files.styles.width = "45%"
        else:
            wb_tree.set_class(True, "hidden")
            folders.set_class(False, "hidden")
            files.set_class(False, "hidden")
            dossier.set_class(False, "hidden")
            if self.option == "A":
                dock.set_class(False, "hidden")
                dock.styles.width = 24
                parent.set_class(not ultra_wide, "hidden")
                if ultra_wide:
                    parent.styles.width = "14%"
                    folders.styles.width = "18%"
                    files.styles.width = "24%"
                else:
                    folders.styles.width = "23%"
                    files.styles.width = "27%"
            else:
                dock.set_class(True, "hidden")
                parent.set_class(False, "hidden")
                parent.styles.width = "15%"
                folders.styles.width = "20%"
                files.styles.width = "28%"

        pal = self.pal
        opt_labels = {
            "A": "OPT A · COMMAND CENTER",
            "B": "OPT B · FLUID MILLER+PREVIEW",
            "C": "OPT C · FULL-SCREEN COCKPIT",
        }
        top = Text(no_wrap=True, overflow="crop")
        top.append("FOLIO ", style=f"bold {pal['accent']}")
        if self.scene == "workbench":
            top.append(" WORKBENCH ", style=f"bold {pal['ground']} on {pal['accent']}")
            top.append(" ")
            top.append(" f EXPLORER ", style=f"{pal['dim']} on {pal['panel']}")
        else:
            top.append(" WORKBENCH ", style=f"{pal['dim']} on {pal['panel']}")
            top.append(" ")
            top.append(" f EXPLORER ", style=f"bold {pal['ground']} on {pal['accent']}")
        top.append(f"  D:\\Projects\\EV_MOTOR_2026\\calibration\\{self.active_preview_file().name}", style=str(pal["ink"]))
        right = f"  w BIG ({w}x{h}) · {opt_labels[self.option]} · Grp: WORK"
        if len(top) + len(right) < w - 2:
            top.append(" " * max(1, w - len(top) - len(right) - 2))
            top.append(right, style=str(pal["source"]))
        self.query_one("#top-bar", Static).update(top)

        badge = Text(no_wrap=True)
        if self.scene == "finder":
            badge.append("FIND: 5 hits · 48 dirs · 1 mount skipped · FOLDERS+FILES (Alt+F)", style=f"bold {pal['accent']}")
        elif self.scene == "workbench":
            badge.append("NAME FILTER · ^F Content · w BIG AUTO", style=str(pal["dim"]))
        else:
            badge.append("FIND ROOT: Projects · Alt+F scope · Alt+D deep · Alt+H hid", style=str(pal["dim"]))
        self.query_one("#filter-badge", Static).update(badge)

        log_txt = Text(no_wrap=True, overflow="crop")
        log_txt.append(" l LOG · 12:55:08 i INFO · ", style=f"bold {pal['accent']}")
        log_txt.append(clip(CONSOLE_LOG_LINES[0][2], max(20, w - 32)).rstrip(), style=str(pal["ink"]))
        elog.update(log_txt)

        if show_console:
            console.refresh_console(pal, w)

        dock.refresh()
        parent.refresh()
        folders.refresh()
        files.refresh()
        wb_tree.refresh()
        dossier.refresh()
        self.query_one("#key-legend", ProtoLegendBar).refresh()

    def action_set_opt(self, opt: str) -> None:
        self.option = opt
        self._apply_layout()

    def action_toggle_mode(self) -> None:
        self.scene = "explorer" if self.scene == "workbench" else "workbench"
        self._apply_layout()

    def action_toggle_finder(self) -> None:
        self.scene = "explorer" if self.scene == "finder" else "finder"
        inp = self.query_one("#filter-input", Input)
        inp.value = "torque" if self.scene == "finder" else ""
        self._apply_layout()

    def action_prev_item(self) -> None:
        self.file_cursor = (self.file_cursor - 1) % 5
        self._apply_layout()

    def action_next_item(self) -> None:
        self.file_cursor = (self.file_cursor + 1) % 5
        self._apply_layout()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--option", default="A", choices=("A", "B", "C"))
    parser.add_argument("--scene", default="explorer", choices=("explorer", "finder", "workbench"))
    parser.add_argument("--ready-file", default="")
    args = parser.parse_args()
    BigScreenProtoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
