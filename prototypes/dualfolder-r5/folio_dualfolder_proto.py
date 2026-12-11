"""Round 5 Dual-Folder / Split Workspace TUI Prototype (Options A, B, C).

Interactive standalone Textual app comparing 3 Dual-Folder architectures across
Full-1440p (200x52) and Half-1440p (150x44) in both Workbench and Explorer modes:

- Option A: Stacked Top / Bottom Split (Folder A over Folder B, full column width)
- Option B: Side-by-Side Dual Commander (Full-height twin panes + bottom Cockpit)
- Option C: Adaptive Split (Stacked on half-1440p 150x44, Side-by-Side + Cockpit on full-1440p 200x52)

Keys: a/b/c (or 1/2/3) switch option · f Workbench/Explorer · Tab switch Pane A/B ·
      up/down move cursor · Space mark+next · q quit.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.theme import Theme
from textual.widgets import Input, Static

from folio.models import clip, fmt_bytes
from folio.themes import PALETTES, render_bar


@dataclass(frozen=True)
class MockItem:
    name: str
    kind: str  # "folder" | "file"
    filetype: str
    size: int
    files: int
    modified: str
    preview: tuple[str, ...]


PANE_A_PATH = r"D:\Projects\EV_MOTOR_2026\calibration"
PANE_B_PATH = r"D:\Releases\Q4_DELIVERABLE_V42\pkg"

PANE_A_FOLDERS: tuple[str, ...] = ("baseline_maps", "dyno_sweeps", "hil_logs", "thermal_tables")
PANE_B_FOLDERS: tuple[str, ...] = ("calibration_drop", "firmware_hex", "qa_signoff", "release_docs")

PANE_A_ITEMS: tuple[MockItem, ...] = (
    MockItem("baseline_maps", "folder", "Folder", 4_820_000, 14, "Today 08:12", ("Folder · 14 files · 4.6 MB", "  torque_base_v41.a2l", "  flux_lut_v41.csv", "  stator_derate.json")),
    MockItem("dyno_sweeps", "folder", "Folder", 18_400_000, 32, "Yesterday", ("Folder · 32 files · 17.5 MB", "  sweep_2000rpm.csv", "  sweep_6000rpm.csv", "  peak_thermal.mf4")),
    MockItem("torque_map_v42.a2l", "file", "A2L", 492_400, 1, "Today 08:29", (
        "   1  /* ASAP2 Calibration Map - EV Traction v4.2 */",
        "   2  ASAP2_VERSION 1 71",
        "   3  /begin PROJECT EV_TRACTION_2026 \"Dual-Motor\"",
        "   4    /begin MODULE INVERTER_MAIN \"Torque Limits\"",
        "   5      /begin CHARACTERISTIC TORQUE_LIM_MAX",
        "   6        \"Peak stator torque envelope (Nm)\"",
        "   7        CURVE 0x80042100 __UWORD_S 0 420",
        "   8      /end CHARACTERISTIC",
        "   9      PARAM_CELL_01 = 183.5  /* rpm=1250 */",
        "  10      PARAM_CELL_02 = 198.0  /* rpm=1750 */",
        "  11      PARAM_CELL_03 = 214.5  /* rpm=2250 */",
        "  12      PARAM_CELL_04 = 240.0  /* rpm=2750 */",
        "  13      PARAM_CELL_05 = 268.5  /* rpm=3250 */",
        "  14      PARAM_CELL_06 = 294.0  /* rpm=3750 */",
        "  15      PARAM_CELL_07 = 318.5  /* rpm=4250 */",
        "  16      PARAM_CELL_08 = 342.0  /* rpm=4750 */",
        "  17      PARAM_CELL_09 = 365.5  /* rpm=5250 */",
        "  18      PARAM_CELL_10 = 388.0  /* rpm=5750 */",
        "  19      PARAM_CELL_11 = 412.5  /* rpm=6250 */",
        "  20      PARAM_CELL_12 = 418.0  /* rpm=6750 */",
    )),
    MockItem("thermal_derate.json", "file", "JSON", 18_420, 1, "Today 08:15", (
        "   1  {",
        "   2    \"version\": \"4.2.1\",",
        "   3    \"stator_max_c\": 145,",
        "   4    \"derate_start_c\": 125,",
        "   5    \"coolant_flow_lpm\": 12.5,",
        "   6    \"pwm_foldback_khz\": 8.0",
        "   7  }",
    )),
    MockItem("dyno_summary_q4.csv", "file", "CSV", 174_280, 1, "Today 07:48", (
        "   1  rpm,torque_nm,dc_bus_v,stator_c,eff_pct",
        "   2  1250,183.5,399.1,64.2,94.8",
        "   3  2250,214.5,398.4,71.8,96.1",
        "   4  3250,268.5,397.9,79.5,96.7",
        "   5  4250,318.5,396.8,88.1,96.4",
    )),
    MockItem("ecu_cal_crc.sha256", "file", "SHA256", 128, 1, "Today 08:30", (
        "   1  a94a8fe5ccb19ba61c4c0873d391e987  torque_map_v42.a2l",
        "   2  4f9d31c87e2b99043a81f22e90127aa1  thermal_derate.json",
    )),
    MockItem("inverter_fw_v42.s19", "file", "S19", 2_840_000, 1, "Yesterday", (
        "   1  S00F0000494E565F5634320000004B",
        "   2  S315800400007F454C46020101000000000000000000B1",
        "   3  S3158004001002002800010000000080040834000000A4",
    )),
    MockItem("canfd_signals.dbc", "file", "DBC", 94_100, 1, "09 Dec 2026", (
        "   1  VERSION \"EV_CANFD_4.2\"",
        "   2  BO_ 512 INV_TORQUE_CMD: 16 VCU",
        "   3   SG_ TorqueReq_Nm : 0|16@1- (0.1,0) [-450|450] \"Nm\"",
    )),
)

PANE_B_ITEMS: tuple[MockItem, ...] = (
    MockItem("calibration_drop", "folder", "Folder", 1_120_000, 4, "Yesterday", ("Folder · 4 files · 1.1 MB", "  torque_map_v41.a2l", "  thermal_derate_v41.json")),
    MockItem("firmware_hex", "folder", "Folder", 6_240_000, 6, "08 Dec 2026", ("Folder · 6 files · 6.0 MB", "  bootloader_v41.s19", "  app_signed_v41.hex")),
    MockItem("release_manifest.md", "file", "MD", 8_420, 1, "Today 08:05", (
        "   1  # Q4 Deliverable Package v4.2",
        "   2  ",
        "   3  ## Pending Artifacts (Copy from Pane A -> Pane B)",
        "   4  - [ ] torque_map_v42.a2l",
        "   5  - [ ] thermal_derate.json",
        "   6  - [ ] dyno_summary_q4.csv",
        "   7  - [x] bootloader_v42.s19",
    )),
    MockItem("qa_checklist.csv", "file", "CSV", 12_910, 1, "Yesterday", (
        "   1  check_id,owner,status,notes",
        "   2  HIL-104,Powertrain,PASS,418Nm soak ok",
        "   3  CAL-208,Calibration,PENDING,awaiting v42 map",
    )),
    MockItem("package_v41.zip", "file", "ZIP", 3_910_000, 1, "07 Dec 2026", (
        "  481.0 KB  calibration/torque_map_v41.a2l",
        "   18.1 KB  calibration/thermal_derate.json",
        "    2.7 MB  firmware/inverter_fw_v41.s19",
    )),
    MockItem("signoff_notes.txt", "file", "TXT", 3_240, 1, "06 Dec 2026", (
        "   1  Sign-off targets: drop v4.2 maps into pkg/ and zip.",
        "   2  Verify SHA-256 checksums before uploading to release share.",
    )),
)


class ProtoQuickDock(Static):
    can_focus = True

    def render(self) -> Text:
        app: DualFolderProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(18, self.content_size.width or 24)
        out = Text(no_wrap=True, overflow="crop")
        out.append(clip("◀ POWERTRAIN (1/3) ▶", w) + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(clip(f"[/] grp · 1-9 -> Pane {app.active_pane}", w).rstrip() + "\n\n", style=str(pal["dim"]))
        pins = [
            ("1", "EV_MOTOR_2026", "A"),
            ("2", "calibration", "A"),
            ("3", "Q4_DELIVERABLE", "B"),
            ("4", "HIL_TESTBENCH", ""),
            ("5", "SCRIPTS", ""),
        ]
        for slot, lbl, badge in pins:
            tag = f" [{badge}]" if badge else ""
            out.append(f"[{slot}] ", style=f"bold {pal['accent']}")
            out.append(clip(lbl, max(6, w - 4 - len(tag))).rstrip(), style=str(pal["ink"]))
            if tag:
                col = pal["accent"] if badge == app.active_pane else pal["ready"]
                out.append(tag, style=f"bold {col}")
            out.append("\n")
        out.append("\nOTHER GROUPS [/]\n", style=f"bold {pal['dim']}")
        out.append(" · Releases       (3)\n", style=str(pal["source"]))
        out.append(" · Tools          (4)\n", style=str(pal["source"]))
        out.append("\nMARKED QUEUE ", style=f"bold {pal['accent']}")
        out.append(f"({len(app.marked_a) + len(app.marked_b)})\n", style=str(pal["source"]))
        for nm in list(app.marked_a)[:3]:
            out.append(clip(f" * {nm}", w).rstrip() + "\n", style=str(pal["ink"]))
        out.append(clip(f" → Target: Pane {'B' if app.active_pane == 'A' else 'A'}", w).rstrip(), style=f"bold {pal['ready']}")
        return out


class ProtoFolderPane(Static):
    """Interactive Pane A or Pane B supporting Workbench Tree OR Explorer Miller view."""

    can_focus = True

    def __init__(self, pane_id: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.pane_id = pane_id  # "A" | "B"

    def render(self) -> Text:
        app: DualFolderProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(28, self.content_size.width or 60)
        h = max(6, self.content_size.height or 18)
        out = Text(no_wrap=True, overflow="crop")

        is_active = app.active_pane == self.pane_id
        path = PANE_A_PATH if self.pane_id == "A" else PANE_B_PATH
        items = PANE_A_ITEMS if self.pane_id == "A" else PANE_B_ITEMS
        folders = PANE_A_FOLDERS if self.pane_id == "A" else PANE_B_FOLDERS
        cursor = app.cursor_a if self.pane_id == "A" else app.cursor_b
        marked = app.marked_a if self.pane_id == "A" else app.marked_b

        # Line 0: Pane Banner with crystal-clear ACTIVE vs AUTO-TARGET role badge
        role_txt = f" PANE {self.pane_id} · ACTIVE " if is_active else f" PANE {self.pane_id} · → TARGET "
        role_style = f"bold {pal['ground']} on {pal['accent']}" if is_active else f"bold {pal['ground']} on {pal['ready']}"
        mode_tag = "EXPL" if app.scene == "explorer" else "TREE"
        right_hint = "Tab switch" if not is_active else f"o A-Z · {mode_tag}"
        out.append(role_txt, style=role_style)
        path_budget = max(8, w - len(role_txt) - len(right_hint) - 3)
        out.append(f" {clip(path, path_budget).rstrip()}", style=f"bold {pal['ink']}" if is_active else str(pal["dim"]))
        used = len(role_txt) + 1 + min(len(path), path_budget)
        if w - used >= len(right_hint) + 1:
            out.append(" " * (w - used - len(right_hint)))
            out.append(right_hint, style=str(pal["source"] if is_active else pal["dim"]))
        out.append("\n")

        # Explorer dual view: split folder strip + files table cleanly inside the pane!
        if app.scene == "explorer":
            # Compact sibling folders ribbon on line 1, then full files table
            ribbon = "FOLDERS: " + "  ".join(f"▸{f}" for f in folders)
            out.append(clip(ribbon, w).rstrip() + "\n", style=str(pal["source"]))

        # Column header row
        show_mtime = w >= 66
        show_scale = app.scene == "workbench" and w >= 54
        show_type = w >= 42
        right_cols = ""
        if show_scale:
            right_cols += f"{'SCALE':<8}  "
        if show_type:
            right_cols += f"{'TYPE':<6}  "
        right_cols += f"{'SIZE':>8}"
        if show_mtime:
            right_cols += f"  {'MODIFIED':<11}"
        hdr_l = "  NAME"
        out.append(hdr_l, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_l) - len(right_cols)))
        out.append(right_cols + "\n", style=f"bold {pal['dim']}")
        out.append("─" * w + "\n", style=str(pal["track"]))

        sib_max = max((it.size for it in items), default=1)
        head_rows = 4 if app.scene == "explorer" else 3
        visible = max(1, h - head_rows)
        for idx, it in enumerate(items[:visible]):
            is_sel = idx == cursor
            is_mk = it.name in marked
            ptr = "▸ " if is_sel else "  "
            mk = "* " if is_mk else "  "
            exp = "▸ " if it.kind == "folder" else "  "
            prefix = ptr + mk + exp
            name_w = max(8, w - len(prefix) - len(right_cols) - 2)

            row = Text(no_wrap=True, overflow="crop")
            row.append(ptr, style=str(pal["accent"] if (is_sel and is_active) else pal["dim"]))
            row.append(mk, style=f"bold {pal['accent']}" if is_mk else str(pal["dim"]))
            row.append(exp, style=str(pal["source"] if it.kind == "folder" else pal["dim"]))
            name_style = f"bold {pal['accent']}" if (is_mk and not is_sel) else ""
            row.append(clip(it.name, name_w), style=name_style)
            row.append("  ")
            if show_scale:
                bar_fg = str(pal["accent"] if (is_sel and is_active) else pal["source"])
                row.append_text(render_bar(it.size, sib_max, "block", 8, bar_fg, str(pal["track"])))
                row.append("  ")
            if show_type:
                row.append(f"{clip(it.filetype, 6)}  ", style=str(pal["source"] if it.kind == "file" else pal["dim"]))
            row.append(f"{fmt_bytes(it.size):>8}")
            if show_mtime:
                row.append(f"  {clip(it.modified, 11)}", style=str(pal["dim"]))

            if is_sel:
                fg = str(pal["accent"] if is_active else pal["ink"])
                row.stylize(f"bold {fg} on {pal['selected']}")
            out.append_text(row)
            if idx < min(len(items), visible) - 1:
                out.append("\n")
        return out


class ProtoDossierPane(Static):
    """Shared Live Dossier showing whichever file is highlighted in the active Pane (A or B)."""

    can_focus = True

    def render(self) -> Text:
        app: DualFolderProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 48)
        h = max(10, self.content_size.height or 30)
        out = Text(no_wrap=True, overflow="crop")

        items = PANE_A_ITEMS if app.active_pane == "A" else PANE_B_ITEMS
        cur_idx = app.cursor_a if app.active_pane == "A" else app.cursor_b
        it = items[min(cur_idx, len(items) - 1)]
        other = "B" if app.active_pane == "A" else "A"

        out.append(f"LIVE DOSSIER ", style=f"bold {pal['dim']}")
        out.append(f" PANE {app.active_pane} ", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append("\n")
        out.append(clip(it.name, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        out.append(clip(f"{it.filetype} · {fmt_bytes(it.size)} · {it.modified}", w).rstrip() + "\n", style=str(pal["source"]))
        out.append(clip(f"Transfer default: Pane {app.active_pane} → Pane {other}", w).rstrip() + "\n\n", style=f"bold {pal['ready']}")

        for chip_row in (
            [("c", f"Copy->{other}"), ("m", f"Move->{other}"), ("z", "Zip")],
            [("e", "Open  "), ("y", "Path  "), ("!", "Shell")],
        ):
            for k, lbl in chip_row:
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")

        out.append("─" * min(w, 64) + "\n", style=str(pal["track"]))
        out.append("HEAD PREVIEW\n", style=f"bold {pal['source']}")
        budget = max(4, h - 10)
        for ln in it.preview[:budget]:
            out.append(clip(ln, w).rstrip() + "\n", style=str(pal["ink"]))
        return out


class ProtoCockpitConsole(Horizontal):
    can_focus = False

    def compose(self) -> ComposeResult:
        yield Static(id="cockpit-queue")
        yield Static(id="cockpit-activity")

    def refresh_cockpit(self) -> None:
        app: DualFolderProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        tw = max(80, app.size.width or 160)
        qw = max(32, tw // 2 - 4)
        aw = max(32, tw - tw // 2 - 4)
        other = "B" if app.active_pane == "A" else "A"
        other_name = (PANE_B_PATH if other == "B" else PANE_A_PATH).rsplit("\\", 1)[-1]

        q = Text(no_wrap=True, overflow="crop")
        marks = list(app.marked_a) + list(app.marked_b)
        hdr_l = f"MARKED QUEUE ({len(marks)} · 685.1 KB)"
        hdr_r = f"c/m -> Pane {other} ({other_name})"
        q.append("MARKED QUEUE ", style=f"bold {pal['accent']}")
        q.append(f"({len(marks)} · 685.1 KB)", style=str(pal["source"]))
        if len(hdr_l) + len(hdr_r) + 1 <= qw:
            q.append(" " * (qw - len(hdr_l) - len(hdr_r)))
            q.append(hdr_r, style=f"bold {pal['ready']}")
        q.append("\n" + "─" * qw + "\n", style=str(pal["track"]))
        for idx, nm in enumerate(marks[:4]):
            q.append("  [FILE] ", style=f"bold {pal['source']}")
            q.append(clip(f"calibration\\{nm}", max(10, qw - 18)).rstrip() + "\n", style=str(pal["ink"]))
        self.query_one("#cockpit-queue", Static).update(q)

        a = Text(no_wrap=True, overflow="crop")
        a.append("ACTIVITY & DUAL TRANSFER ", style=f"bold {pal['accent']}")
        a.append(" OK ", style=f"bold {pal['ground']} on {pal['ready']}")
        a.append("\n" + "─" * aw + "\n", style=str(pal["track"]))
        a.append(clip("08:48:12 i Dual split ON · Pane A -> Pane B auto-target active", aw).rstrip() + "\n", style=str(pal["ink"]))
        a.append(clip("08:48:19 i Marked 3 files in Pane A · press c Copy / m Move / z Zip", aw).rstrip() + "\n", style=str(pal["ink"]))
        a.append(clip("08:48:24 i PowerShell SHA-256 · exit 0 · checksums matched", aw).rstrip(), style=str(pal["dim"]))
        self.query_one("#cockpit-activity", Static).update(a)


class ProtoLegendBar(Static):
    can_focus = False

    def render(self) -> Text:
        app: DualFolderProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        other = "B" if app.active_pane == "A" else "A"
        marks = len(app.marked_a) + len(app.marked_b)
        out = Text(no_wrap=True, overflow="crop")
        out.append(f" OPT {app.option} ", style=f"bold {pal['ground']} on {pal['source']}")
        out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
        if marks:
            out.append(f" {marks} MARKED -> PANE {other} ", style=f"bold {pal['ground']} on {pal['ready']}")
            out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
        pairs = [
            ("Tab", f"Pane {other}"),
            ("c", f"Copy->{other}"),
            ("m", f"Move->{other}"),
            ("z", "Zip"),
            ("Spc", "Mark"),
            ("S", "Split"),
            ("a/b/c", "Option"),
            ("f", "Expl/WB"),
            ("q", "Quit"),
        ]
        k_st = f"bold {pal['ground']} on {pal['accent']}"
        l_st = f"{pal['ink']} on {pal['elevated']}"
        s_st = f"{pal['dim']} on {pal['elevated']}"
        for idx, (k, lbl) in enumerate(pairs):
            if idx:
                out.append(" ", style=s_st)
            out.append(f" {k} ", style=k_st)
            out.append(f" {lbl}", style=l_st)
        return out


class DualFolderProtoApp(App[None]):
    CSS = """
    Screen { background: $ground; color: $ink; }
    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #filter-row { height: 1; background: $panel; padding: 0 1; }
    #filter-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; }

    #workspace { height: 1fr; }
    #dock { width: 26; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }

    #panes-stack { width: 1fr; height: 100%; }
    #panes-side { width: 1fr; height: 100%; }

    .pane-top { height: 52%; width: 100%; background: $ground; border-bottom: tall $accent; padding: 0 1; }
    .pane-bottom { height: 1fr; width: 100%; background: $panel; padding: 0 1; }
    .pane-left { width: 1fr; height: 100%; background: $ground; border-right: tall $accent; padding: 0 1; }
    .pane-right { width: 1fr; height: 100%; background: $panel; padding: 0 1; }
    .pane-top:focus, .pane-bottom:focus, .pane-left:focus, .pane-right:focus { border-left: heavy $accent; }

    #dossier { width: 35%; height: 100%; background: $ground; border-left: tall $track; padding: 0 1; }
    #dossier:focus { border-left: heavy $accent; }

    #cockpit-console { height: 7; background: $panel; border-top: tall $accent; }
    #cockpit-queue { width: 50%; height: 100%; border-right: tall $track; padding: 0 1; }
    #cockpit-activity { width: 1fr; height: 100%; padding: 0 1; }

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
        Binding("f", "toggle_scene", "Scene", show=False),
        Binding("tab", "switch_pane", "Switch pane", show=False),
        Binding("up", "move_cursor(-1)", "Up", show=False),
        Binding("k", "move_cursor(-1)", "Up", show=False),
        Binding("down", "move_cursor(1)", "Down", show=False),
        Binding("j", "move_cursor(1)", "Down", show=False),
        Binding("space", "toggle_mark", "Mark", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, option: str = "A", scene: str = "workbench", ready_file: str = "") -> None:
        super().__init__()
        self.option = option.upper()
        self.scene = scene
        self._ready_file = Path(ready_file) if ready_file else None
        self.active_pane = "A"
        self.cursor_a = 2  # torque_map_v42.a2l
        self.cursor_b = 2  # release_manifest.md
        self.marked_a: list[str] = ["torque_map_v42.a2l", "thermal_derate.json", "dyno_summary_q4.csv"]
        self.marked_b: list[str] = []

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
        yield Static(id="top-bar")
        with Horizontal(id="filter-row"):
            yield Input(placeholder="/ filter active pane (Pane A) · Esc clears", id="filter-input")
            yield Static(id="filter-badge")
        with Horizontal(id="workspace"):
            yield ProtoQuickDock(id="dock")
            with Vertical(id="panes-stack"):
                yield ProtoFolderPane("A", id="stack-a", classes="pane-top")
                yield ProtoFolderPane("B", id="stack-b", classes="pane-bottom")
            with Horizontal(id="panes-side", classes="hidden"):
                yield ProtoFolderPane("A", id="side-a", classes="pane-left")
                yield ProtoFolderPane("B", id="side-b", classes="pane-right")
            yield ProtoDossierPane(id="dossier")
        yield ProtoCockpitConsole(id="cockpit-console", classes="hidden")
        yield Static(id="event-log")
        yield ProtoLegendBar(id="key-legend")

    def on_mount(self) -> None:
        self._apply_layout()
        self.call_after_refresh(self._after_ready)

    def _after_ready(self) -> None:
        self._apply_layout()
        self._focus_active_pane()
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")
            self._ready_file = None

    def on_resize(self) -> None:
        self.call_after_refresh(self._apply_layout)

    def _use_side_by_side(self) -> bool:
        w = self.size.width or 200
        if self.option == "A":
            return False
        if self.option == "B":
            return True
        # Option C: Adaptive — Stacked on half-1440p (<180), Side-by-Side on full-1440p (>=180)
        return w >= 180

    def _focus_active_pane(self) -> None:
        side = self._use_side_by_side()
        target_id = ("#side-a" if self.active_pane == "A" else "#side-b") if side else ("#stack-a" if self.active_pane == "A" else "#stack-b")
        try:
            self.query_one(target_id).focus()
        except Exception:
            pass

    def _apply_layout(self) -> None:
        w = max(80, self.size.width or 200)
        pal = self.pal
        side = self._use_side_by_side()
        wide_full = w >= 180

        dock = self.query_one("#dock", ProtoQuickDock)
        stack = self.query_one("#panes-stack")
        side_box = self.query_one("#panes-side")
        dossier = self.query_one("#dossier", ProtoDossierPane)
        cockpit = self.query_one("#cockpit-console", ProtoCockpitConsole)
        evlog = self.query_one("#event-log", Static)

        stack.set_class(side, "hidden")
        side_box.set_class(not side, "hidden")

        if self.option == "A":
            # Stacked Top/Bottom: QuickDock always visible (even at 150x44!), 1-line log keeps max rows for both folders
            dock.set_class(self.scene == "explorer" and not wide_full, "hidden")
            dock.styles.width = 26 if wide_full else 24
            dossier.styles.width = "34%" if wide_full else "33%"
            cockpit.set_class(True, "hidden")
            evlog.set_class(False, "hidden")
        elif self.option == "B":
            # Side-by-Side Dual Commander: full-height twin panes + bottom CockpitConsole!
            # At half-1440p (150x44), dock collapses so twin side-by-side panes stay wide enough
            dock.set_class(not wide_full, "hidden")
            dock.styles.width = 24
            dossier.styles.width = "29%" if wide_full else "27%"
            cockpit.set_class(False, "hidden")
            evlog.set_class(True, "hidden")
        else:
            # Option C: Adaptive! Stacked at 150x44 (with Dock visible!), Side-by-Side + Cockpit at 200x52!
            dock.set_class(False, "hidden")
            dock.styles.width = 24
            dossier.styles.width = "29%" if side else "33%"
            cockpit.set_class(not side, "hidden")
            evlog.set_class(side, "hidden")

        # Top Bar
        opt_labels = {
            "A": "OPT A · STACKED TOP/BOTTOM",
            "B": "OPT B · SIDE-BY-SIDE DUAL",
            "C": f"OPT C · ADAPTIVE ({'SIDE-BY-SIDE' if side else 'STACKED'})",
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
        top.append(" ")
        top.append(f" DUAL · {opt_labels[self.option]} ", style=f"bold {pal['ready']} on {pal['panel']}")
        right = f"  Pane A <-> Pane B · {len(self.marked_a) + len(self.marked_b)} marked"
        if len(top) + len(right) < w - 2:
            top.append(" " * (w - len(top) - len(right) - 2))
            top.append(right, style=str(pal["source"]))
        self.query_one("#top-bar", Static).update(top)

        # Filter badge
        badge = Text(no_wrap=True)
        other = "B" if self.active_pane == "A" else "A"
        badge.append(f"ACTIVE: PANE {self.active_pane} · AUTO-TARGET: PANE {other} (Tab flips)", style=f"bold {pal['source']}")
        self.query_one("#filter-badge", Static).update(badge)

        ev = Text(no_wrap=True, overflow="crop")
        ev.append(" l CONSOLE · ", style=f"bold {pal['accent']}")
        ev.append(
            f"Dual Split ({opt_labels[self.option]}) · Copy/Move from Pane {self.active_pane} auto-targets Pane {other}",
            style=str(pal["ink"]),
        )
        evlog.update(ev)

        if not cockpit.has_class("hidden"):
            cockpit.refresh_cockpit()
        dock.refresh()
        for pid in ("#stack-a", "#stack-b", "#side-a", "#side-b"):
            self.query_one(pid).refresh()
        dossier.refresh()
        self.query_one("#key-legend", ProtoLegendBar).refresh()

    def action_set_opt(self, opt: str) -> None:
        self.option = opt
        self._apply_layout()
        self._focus_active_pane()

    def action_toggle_scene(self) -> None:
        self.scene = "explorer" if self.scene == "workbench" else "workbench"
        self._apply_layout()

    def action_switch_pane(self) -> None:
        self.active_pane = "B" if self.active_pane == "A" else "A"
        self._apply_layout()
        self._focus_active_pane()

    def action_move_cursor(self, delta: int) -> None:
        if self.active_pane == "A":
            self.cursor_a = max(0, min(len(PANE_A_ITEMS) - 1, self.cursor_a + delta))
        else:
            self.cursor_b = max(0, min(len(PANE_B_ITEMS) - 1, self.cursor_b + delta))
        self._apply_layout()

    def action_toggle_mark(self) -> None:
        if self.active_pane == "A":
            nm = PANE_A_ITEMS[self.cursor_a].name
            if nm in self.marked_a:
                self.marked_a.remove(nm)
            else:
                self.marked_a.append(nm)
            self.cursor_a = min(len(PANE_A_ITEMS) - 1, self.cursor_a + 1)
        else:
            nm = PANE_B_ITEMS[self.cursor_b].name
            if nm in self.marked_b:
                self.marked_b.remove(nm)
            else:
                self.marked_b.append(nm)
            self.cursor_b = min(len(PANE_B_ITEMS) - 1, self.cursor_b + 1)
        self._apply_layout()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--option", default="A", choices=("A", "B", "C"))
    parser.add_argument("--scene", default="workbench", choices=("workbench", "explorer"))
    parser.add_argument("--ready-file", default="")
    args = parser.parse_args()
    DualFolderProtoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
