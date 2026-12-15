"""THROWAWAY — Round 7 folio v2.2 Fast Exportable Compare Tool Prototype (Options A, B, C).

Interactive standalone Textual prototype comparing 3 structurally distinct Compare Tool
architectures across 3 scenes at 150x44 (wide desktop) and 120x34 (standard laptop):

  Scenes (press 1/2/3 or s to cycle):
    1. folder_diff   — Fast progressive Folder Compare (3-tier metadata + 4 KB edge + 64 KB chunk)
    2. file_hex_diff — Anchor-split File Diff (intra-line spans) & chunked Binary Hex Diff
    3. export_sync   — Export Compare Report (HTML / Markdown / CSV / Unified .diff) & Safe Sync

  Options (press a/b/c to switch live):
    A — Full-Screen WinMerge/BC Classic + Centered Export Modal (max side-by-side width)
    B — Master-Detail Live Preview Workbench + Slide-Up Bottom Export Bar (zero drill loop)
    C — Tri-Band Visual Triage Dashboard (Proportional Diff Bar + Vertical Hunk Minimap + Sync/Export Dock)

Run interactively:
    python prototypes/compare-r7/folio_compare_proto.py
Export headless SVGs:
    python prototypes/compare-r7/folio_compare_proto.py --shot
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from pathlib import Path

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.theme import Theme
from textual.widgets import Static

from folio.models import fmt_bytes
from folio.themes import PALETTES

# --- Helpers (exact terminal cell-width clipping, zero overflow) ---


def _clip_cells(text: str, max_cells: int) -> str:
    """Clip text cleanly to <= max_cells terminal display columns."""
    if max_cells <= 0 or not text:
        return ""
    if cell_len(text) <= max_cells:
        return text
    if max_cells == 1:
        return "…"
    out: list[str] = []
    used = 0
    limit = max_cells - 1
    for ch in text:
        cw = cell_len(ch)
        if used + cw > limit:
            break
        out.append(ch)
        used += cw
    return "".join(out) + "…"


def _pad_cells(text: str, width: int, *, align: str = "left") -> str:
    clipped = _clip_cells(text, width)
    gap = max(0, width - cell_len(clipped))
    if align == "right":
        return (" " * gap) + clipped
    return clipped + (" " * gap)


def _pack_chips(pairs: list[tuple[str, str]], max_w: int) -> list[tuple[str, str]]:
    packed: list[tuple[str, str]] = []
    used = 0
    for key, lbl in pairs:
        cw = cell_len(key) + cell_len(lbl) + (4 if packed else 3)
        if packed and used + cw > max_w:
            break
        packed.append((key, lbl))
        used += cw
    return packed


# --- Realistic Engineering Compare Fixtures (EV_MOTOR_V41 vs EV_MOTOR_V42) ---

LEFT_ROOT = r"D:\Releases\EV_MOTOR_V41"
RIGHT_ROOT = r"D:\Releases\EV_MOTOR_V42"


@dataclass(frozen=True)
class FolderDiffFixture:
    rel_path: str
    status: str  # "diff_content" | "diff_size" | "left_only" | "right_only" | "same" | "type_mismatch"
    left_size: int | None
    right_size: int | None
    left_mtime: str
    right_mtime: str
    phase: str  # "edge-4K" | "size-0B" | "meta-0B" | "chunk-64K"
    marked_dir: str = ""  # "L->R" | "R->L" | ""
    is_binary: bool = False


FOLDER_ROWS: tuple[FolderDiffFixture, ...] = (
    FolderDiffFixture("src/inverter_ctrl.c", "diff_content", 68_120, 68_490, "Dec 12 09:14", "Dec 14 16:42", "size-0B", "L->R"),
    FolderDiffFixture("cal/torque_map.a2l", "diff_content", 492_400, 492_400, "Dec 12 09:10", "Dec 14 16:40", "edge-4K", "L->R"),
    FolderDiffFixture("fw/inverter_fw.s19", "diff_content", 2_840_000, 2_840_000, "Dec 12 08:55", "Dec 14 16:38", "edge-4K", "", True),
    FolderDiffFixture("config/thermal_derate.json", "diff_size", 18_420, 19_105, "Dec 11 18:20", "Dec 14 15:12", "size-0B", "R->L"),
    FolderDiffFixture("include/limits.h", "diff_content", 12_480, 12_640, "Dec 12 09:12", "Dec 14 16:41", "size-0B"),
    FolderDiffFixture("can/canfd_signals.dbc", "diff_size", 94_100, 96_840, "Dec 10 14:05", "Dec 14 14:30", "size-0B"),
    FolderDiffFixture("docs/legacy_calibration.md", "left_only", 14_320, None, "Nov 28 11:02", "—", "meta-0B"),
    FolderDiffFixture("scripts/old_flash.ps1", "left_only", 6_210, None, "Nov 19 16:44", "—", "meta-0B"),
    FolderDiffFixture("tests/test_derate_v42.py", "right_only", None, 11_840, "—", "Dec 14 16:22", "meta-0B", "R->L"),
    FolderDiffFixture("docs/release_notes_v42.md", "right_only", None, 8_920, "—", "Dec 14 16:45", "meta-0B"),
    FolderDiffFixture("cal/adc_lookup_table.bin", "diff_content", 524_288, 524_288, "Dec 12 09:01", "Dec 14 16:39", "chunk-64K", "", True),
    FolderDiffFixture("src/pwm_driver.c", "same", 41_200, 41_200, "Dec 01 10:15", "Dec 01 10:15", "meta-0B"),
    FolderDiffFixture("src/fault_table.h", "same", 19_800, 19_800, "Dec 01 10:15", "Dec 01 10:15", "meta-0B"),
    FolderDiffFixture("README.md", "same", 9_450, 9_450, "Dec 05 13:20", "Dec 05 13:20", "meta-0B"),
)


@dataclass(frozen=True)
class CodeDiffLine:
    kind: str  # "equal" | "replace" | "delete" | "insert"
    lno: int | None
    rno: int | None
    left: str
    right: str
    l_span: tuple[int, int] | None = None
    r_span: tuple[int, int] | None = None
    hunk: int = 0


CODE_DIFF_LINES: tuple[CodeDiffLine, ...] = (
    CodeDiffLine("equal", 138, 138, "static int32_t clamp_phase_torque(const InvState *st, int32_t req_nm) {", "static int32_t clamp_phase_torque(const InvState *st, int32_t req_nm) {"),
    CodeDiffLine("equal", 139, 139, "    const int32_t temp_c = st->igbt_temp_c;", "    const int32_t temp_c = st->igbt_temp_c;"),
    CodeDiffLine("replace", 140, 140, "    int32_t max_nm = TORQUE_LIM_410;  /* peak 410 Nm */", "    int32_t max_nm = TORQUE_LIM_420;  /* peak 420 Nm */", (21, 35), (21, 35), hunk=1),
    CodeDiffLine("replace", 141, 141, "    if (temp_c >= 115) {", "    if (temp_c >= 110 && st->coolant_flow_lpm < 6) {", (18, 21), (18, 50), hunk=1),
    CodeDiffLine("replace", 142, 142, "        max_nm = (max_nm * 70) / 100;", "        max_nm = (max_nm * 65) / 100;  /* early derate */", (27, 29), (27, 57), hunk=1),
    CodeDiffLine("equal", 143, 143, "    }", "    }"),
    CodeDiffLine("insert", None, 144, "", "    if (st->dc_bus_mv < DC_UNDERVOLT_MV) {", None, (4, 42), hunk=2),
    CodeDiffLine("insert", None, 145, "", "        return safe_ramp_down(st, req_nm, RAMP_FAST_MS);", None, (8, 56), hunk=2),
    CodeDiffLine("insert", None, 146, "", "    }", None, (4, 5), hunk=2),
    CodeDiffLine("equal", 144, 147, "    if (req_nm > max_nm) {", "    if (req_nm > max_nm) {"),
    CodeDiffLine("equal", 145, 148, "        return max_nm;", "        return max_nm;"),
    CodeDiffLine("delete", 146, None, "    /* legacy v41 deadband workaround */", "", (4, 40), None, hunk=3),
    CodeDiffLine("delete", 147, None, "    if (req_nm > -2 && req_nm < 2) { return 0; }", "", (4, 48), None, hunk=3),
    CodeDiffLine("equal", 148, 149, "    return (req_nm < -max_nm) ? -max_nm : req_nm;", "    return (req_nm < -max_nm) ? -max_nm : req_nm;"),
    CodeDiffLine("equal", 149, 150, "}", "}"),
    CodeDiffLine("equal", 150, 151, "", ""),
    CodeDiffLine("replace", 151, 152, "uint16_t get_fw_cal_crc16(void) { return 0xA41C; }", "uint16_t get_fw_cal_crc16(void) { return 0xB92F; }", (41, 47), (41, 47), hunk=4),
)


@dataclass(frozen=True)
class HexDiffRow:
    offset: int
    left_bytes: tuple[int, ...]
    right_bytes: tuple[int, ...]


HEX_DIFF_ROWS: tuple[HexDiffRow, ...] = (
    HexDiffRow(0x00001000, (0x53, 0x33, 0x15, 0x00, 0x00, 0x10, 0x00, 0x45, 0x56, 0x34, 0x31, 0x00, 0x01, 0x9A, 0x00, 0x4B),
                           (0x53, 0x33, 0x15, 0x00, 0x00, 0x10, 0x00, 0x45, 0x56, 0x34, 0x32, 0x00, 0x01, 0xA4, 0x00, 0x40)),
    HexDiffRow(0x00001010, (0x20, 0x00, 0x04, 0x00, 0x00, 0x73, 0x00, 0x46, 0x00, 0x00, 0x19, 0xA0, 0x00, 0x00, 0xFF, 0x10),
                           (0x20, 0x00, 0x04, 0x00, 0x00, 0x6E, 0x00, 0x41, 0x00, 0x00, 0x19, 0xA0, 0x00, 0x00, 0xFF, 0x10)),
    HexDiffRow(0x00001020, (0x43, 0x41, 0x4C, 0x5F, 0x54, 0x4F, 0x52, 0x51, 0x00, 0x00, 0x01, 0x9A, 0xA4, 0x1C, 0x0D, 0x0A),
                           (0x43, 0x41, 0x4C, 0x5F, 0x54, 0x4F, 0x52, 0x51, 0x00, 0x00, 0x01, 0xA4, 0xB9, 0x2F, 0x0D, 0x0A)),
    HexDiffRow(0x00001030, (0x00, 0x00, 0x00, 0x00, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90, 0xA0, 0xB0, 0xC0),
                           (0x00, 0x00, 0x00, 0x00, 0x10, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90, 0xA0, 0xB0, 0xC0)),
    HexDiffRow(0x00001040, (0xDE, 0xAD, 0xBE, 0xEF, 0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB),
                           (0xDE, 0xAD, 0xBE, 0xEF, 0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB)),
    HexDiffRow(0x00001050, (0x01, 0x02, 0x03, 0x04, 0x7F, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x4F, 0x4B, 0x34, 0x31),
                           (0x01, 0x02, 0x03, 0x04, 0x7F, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00, 0x00, 0x4F, 0x4B, 0x34, 0x32)),
)


def _append_code_span(
    out: Text,
    text: str,
    width: int,
    span: tuple[int, int] | None,
    base_style: str,
    hi_style: str,
) -> None:
    clipped = _clip_cells(text, width)
    if span is not None and 0 <= span[0] < span[1]:
        s0 = min(span[0], len(clipped))
        s1 = min(span[1], len(clipped))
        if s0 > 0:
            out.append(clipped[:s0], style=base_style)
        if s1 > s0:
            out.append(clipped[s0:s1], style=hi_style)
        if s1 < len(clipped):
            out.append(clipped[s1:], style=base_style)
    else:
        out.append(clipped, style=base_style)
    pad = max(0, width - cell_len(clipped))
    if pad:
        out.append(" " * pad, style=base_style)


def _status_badge(status: str, pal: dict[str, str]) -> tuple[str, str]:
    if status in {"diff_content", "diff_size"}:
        return ("≠ DIFF", f"bold {pal['warn']}")
    if status == "left_only":
        return ("< LEFT", f"bold {pal['source']}")
    if status == "right_only":
        return ("> RGHT", f"bold {pal['ready']}")
    if status == "same":
        return ("= SAME", str(pal["dim"]))
    return ("! ERR ", f"bold {pal['alert']}")


# --- Interactive Canvas Widget (Focusable, Renders Active Option x Scene) ---


class CompareProtoCanvas(Static):
    """Focusable main workspace rendering Options A, B, and C across all 3 scenes."""

    can_focus = True

    def render(self) -> Text:
        app: CompareProtoApp = self.app  # type: ignore[assignment]
        w = max(60, self.content_size.width or (app.size.width - 2))
        h = max(18, self.content_size.height or (app.size.height - 3))
        opt = app.option
        sc = app.scene
        if opt == "A":
            if sc == "folder_diff":
                return self._render_opt_a_folder(app, w, h)
            if sc == "file_hex_diff":
                return self._render_opt_a_file(app, w, h)
            return self._render_opt_a_export(app, w, h)
        if opt == "B":
            if sc == "folder_diff":
                return self._render_opt_b_master_detail(app, w, h)
            if sc == "file_hex_diff":
                return self._render_opt_b_hex(app, w, h)
            return self._render_opt_b_export_drawer(app, w, h)
        # Option C
        if sc == "folder_diff":
            return self._render_opt_c_triage(app, w, h)
        if sc == "file_hex_diff":
            return self._render_opt_c_minimap(app, w, h)
        return self._render_opt_c_sync_export(app, w, h)

    # ------------------------------------------------------------------
    # OPTION A — Full-Screen WinMerge / BC Classic + Centered Export Modal
    # ------------------------------------------------------------------

    def _render_opt_a_header(self, app: CompareProtoApp, out: Text, w: int, subtitle: str) -> None:
        pal = app.pal
        bg = f"on {pal['elevated']}"
        right_w = cell_len(" E Export ") + 1 + cell_len(" Esc Close ")
        out.append(" COMPARE ", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(" FAST ", style=f"bold {pal['ground']} on {pal['ready']}")
        fixed_l = cell_len(" COMPARE ") + cell_len(" FAST ")
        path_txt = _clip_cells(f"  {LEFT_ROOT}  ⇄  {RIGHT_ROOT}", max(8, w - fixed_l - right_w - 1))
        out.append(path_txt, style=f"bold {pal['ink']} {bg}")
        pad = max(1, w - fixed_l - cell_len(path_txt) - right_w)
        out.append(" " * pad, style=bg)
        out.append(" E Export ", style=f"bold {pal['ground']} on {pal['source']}")
        out.append(" ", style=bg)
        out.append(" Esc Close ", style=f"{pal['ink']} on {pal['panel']}")
        out.append("\n")

        # Filter & Telemetry bar
        chips = (
            (" FILTER ", f"bold {pal['dim']} on {pal['panel']}"),
            (" 1 All 1420 ", f"{pal['dim']} on {pal['panel']}"),
            (" 2 Diff 11 ", f"bold {pal['ground']} on {pal['warn']}"),
            (" 3 Left 2 ", f"{pal['source']} on {pal['panel']}"),
            (" 4 Right 2 ", f"{pal['ready']} on {pal['panel']}"),
            (" 5 Same 1405 ", f"{pal['dim']} on {pal['panel']}"),
        )
        chips_w = 0
        for txt, st in chips:
            out.append(txt, style=st)
            chips_w += cell_len(txt)
        sub_txt = _clip_cells(subtitle, max(6, w - chips_w - 1))
        pad2 = max(1, w - chips_w - cell_len(sub_txt))
        out.append(" " * pad2, style=f"on {pal['panel']}")
        out.append(sub_txt, style=f"{pal['source']} on {pal['panel']}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

    def _render_opt_a_folder(self, app: CompareProtoApp, w: int, h: int) -> Text:
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        self._render_opt_a_header(app, out, w, "1,420 files · 0.14s · 0B skipped 1,409 ")

        # Column widths: Left (half) | Center Status (10) | Right (half)
        stat_w = 10
        side_w = (w - stat_w - 4) // 2
        size_w = 9
        mtime_w = 12 if side_w >= 46 else 0
        name_w = max(12, side_w - size_w - mtime_w - 4)
        hdr_bg = f"on {pal['elevated']}"
        meta_bg = f"on {pal['panel']}"

        def _col_hdr(side_lbl: str) -> str:
            s = f"  {_pad_cells(side_lbl, name_w)} {_pad_cells('SIZE', size_w, align='right')}"
            if mtime_w:
                s += f" {_pad_cells('MODIFIED', mtime_w, align='right')}"
            return _pad_cells(s, side_w)

        out.append(_col_hdr("LEFT · EV_MOTOR_V41"), style=f"bold {pal['source']} {hdr_bg}")
        out.append(" │ ", style=f"{pal['track']} {hdr_bg}")
        out.append(_pad_cells("STATUS", stat_w), style=f"bold {pal['accent']} {hdr_bg}")
        out.append("│ ", style=f"{pal['track']} {hdr_bg}")
        out.append(_col_hdr("RIGHT · EV_MOTOR_V42"), style=f"bold {pal['ready']} {hdr_bg}")
        rem = max(0, w - (side_w * 2 + stat_w + 5))
        if rem:
            out.append(" " * rem, style=hdr_bg)
        out.append("\n")

        max_rows = max(4, h - 7)
        sel_idx = app.cursor % len(FOLDER_ROWS)
        for idx, r in enumerate(FOLDER_ROWS[:max_rows]):
            is_sel = idx == sel_idx
            st_lbl, st_style = _status_badge(r.status, pal)
            l_name = r.rel_path if r.left_size is not None else "—"
            r_name = r.rel_path if r.right_size is not None else "—"
            l_sz = fmt_bytes(r.left_size) if r.left_size is not None else "—"
            r_sz = fmt_bytes(r.right_size) if r.right_size is not None else "—"
            ptr = "▸ " if is_sel else "  "

            if is_sel:
                row_bg = f"bold {pal['ink']} on {pal['selected']}"
                l_txt = f"{ptr}{_pad_cells(l_name, name_w)} {_pad_cells(l_sz, size_w, align='right')}"
                if mtime_w:
                    l_txt += f" {_pad_cells(r.left_mtime, mtime_w, align='right')}"
                r_txt = f"  {_pad_cells(r_name, name_w)} {_pad_cells(r_sz, size_w, align='right')}"
                if mtime_w:
                    r_txt += f" {_pad_cells(r.right_mtime, mtime_w, align='right')}"
                out.append(_pad_cells(l_txt, side_w), style=f"bold {pal['accent']} on {pal['selected']}")
                out.append(" │ ", style=row_bg)
                out.append(_pad_cells(st_lbl, stat_w), style=f"bold {pal['warn']} on {pal['selected']}")
                out.append("│ ", style=row_bg)
                out.append(_pad_cells(r_txt, side_w), style=row_bg)
            else:
                l_fg = pal["dim"] if r.left_size is None else (pal["source"] if r.status == "left_only" else pal["ink"])
                r_fg = pal["dim"] if r.right_size is None else (pal["ready"] if r.status == "right_only" else pal["ink"])
                out.append(ptr + _pad_cells(l_name, name_w), style=str(l_fg))
                out.append(" " + _pad_cells(l_sz, size_w, align="right"), style=f"{pal['ink']} {meta_bg}")
                if mtime_w:
                    out.append(" " + _pad_cells(r.left_mtime, mtime_w, align="right"), style=f"{pal['dim']} {meta_bg}")
                l_used = 2 + name_w + 1 + size_w + (1 + mtime_w if mtime_w else 0)
                if l_used < side_w:
                    out.append(" " * (side_w - l_used), style=meta_bg)
                out.append(" │ ", style=str(pal["track"]))
                out.append(_pad_cells(st_lbl, stat_w), style=st_style)
                out.append("│ ", style=str(pal["track"]))
                out.append("  " + _pad_cells(r_name, name_w), style=str(r_fg))
                out.append(" " + _pad_cells(r_sz, size_w, align="right"), style=f"{pal['ink']} {meta_bg}")
                if mtime_w:
                    out.append(" " + _pad_cells(r.right_mtime, mtime_w, align="right"), style=f"{pal['dim']} {meta_bg}")
                r_used = 2 + name_w + 1 + size_w + (1 + mtime_w if mtime_w else 0)
                if r_used < side_w:
                    out.append(" " * (side_w - r_used), style=meta_bg)
            out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))
        cur = FOLDER_ROWS[sel_idx]
        foot = (
            f" SELECTED: {cur.rel_path} · tier={cur.phase} · "
            f"Enter=Side-by-Side Diff · > Copy L->R (pre-flight) · < Copy R->L · E Export"
        )
        out.append(_clip_cells(foot, w), style=str(pal["dim"]))
        return out

    def _render_opt_a_file(self, app: CompareProtoApp, w: int, h: int) -> Text:
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        t1, t2, t3 = " FILE DIFF ", " src/inverter_ctrl.c ", " HUNK 1/4 "
        r1, r2 = " E Export ", " Esc Folder "
        opts_full = "  [-w WS:off] [-i Case:off] [u Split] [h Text]"
        opts_compact = "  [-w WS:off] [-i Case:off] [u Split]"
        fixed_w = cell_len(t1) + cell_len(t2) + cell_len(t3) + cell_len(r1) + 1 + cell_len(r2)
        opts = opts_full if (fixed_w + cell_len(opts_full) + 1 <= w) else _clip_cells(opts_compact, max(0, w - fixed_w - 1))
        mid_pad = max(1, w - fixed_w - cell_len(opts))
        out.append(t1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(t2, style=f"bold {pal['ink']} {bg}")
        out.append(t3, style=f"bold {pal['ground']} on {pal['warn']}")
        if opts:
            out.append(opts, style=f"{pal['source']} {bg}")
        out.append(" " * mid_pad, style=bg)
        out.append(r1, style=f"bold {pal['ground']} on {pal['source']}")
        out.append(" ", style=bg)
        out.append(r2, style=f"{pal['ink']} on {pal['panel']}")
        out.append("\n")

        gutter_w = 5
        side_w = (w - gutter_w) // 2
        right_side_w = w - gutter_w - side_w
        lno_w = 4
        code_w = max(12, side_w - lno_w - 2)
        hdr_bg = f"on {pal['panel']}"
        out.append(_pad_cells("  LN  EV_MOTOR_V41/src/inverter_ctrl.c (68.1 KB · UTF-8 · LF)", side_w), style=f"bold {pal['source']} {hdr_bg}")
        out.append("  Δ  ", style=f"bold {pal['accent']} {hdr_bg}")
        out.append(_pad_cells("  LN  EV_MOTOR_V42/src/inverter_ctrl.c (68.5 KB · UTF-8 · LF)", right_side_w), style=f"bold {pal['ready']} {hdr_bg}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        max_rows = max(6, h - 6)
        for dl in CODE_DIFF_LINES[:max_rows]:
            lno = f"{dl.lno:4d}" if dl.lno is not None else "    "
            rno = f"{dl.rno:4d}" if dl.rno is not None else "    "
            if dl.kind == "equal":
                l_base, r_base = str(pal["dim"]), str(pal["dim"])
                l_hi, r_hi = l_base, r_base
                g_txt, g_st = "  │  ", str(pal["track"])
            elif dl.kind == "replace":
                l_base = f"{pal['ink']} on #2A1B1B"
                r_base = f"{pal['ink']} on #18291C"
                l_hi = f"bold {pal['ground']} on {pal['alert']}"
                r_hi = f"bold {pal['ground']} on {pal['ready']}"
                g_txt, g_st = "  ~  ", f"bold {pal['warn']} on {pal['selected']}"
            elif dl.kind == "insert":
                l_base = f"{pal['dim']} on {pal['panel']}"
                r_base = f"{pal['ink']} on #18291C"
                l_hi = l_base
                r_hi = f"bold {pal['ready']} on #1F3B24"
                g_txt, g_st = "  +  ", f"bold {pal['ready']} on #18291C"
            else:
                l_base = f"{pal['ink']} on #2A1B1B"
                r_base = f"{pal['dim']} on {pal['panel']}"
                l_hi = f"bold {pal['alert']} on #442225"
                r_hi = r_base
                g_txt, g_st = "  -  ", f"bold {pal['alert']} on #2A1B1B"

            out.append(f"{lno} ", style=f"{pal['dim']} on {pal['panel']}")
            _append_code_span(out, dl.left, code_w, dl.l_span, l_base, l_hi)
            out.append(" ", style=l_base)
            out.append(g_txt, style=g_st)
            out.append(f"{rno} ", style=f"{pal['dim']} on {pal['panel']}")
            _append_code_span(out, dl.right, code_w, dl.r_span, r_base, r_hi)
            out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))
        foot = " Anchor-split diff: 0.8 ms · intra-line computed lazily on 17 visible rows · ]/[ next/prev hunk · > apply hunk L->R"
        out.append(_clip_cells(foot, w), style=str(pal["source"]))
        return out

    def _render_opt_a_export(self, app: CompareProtoApp, w: int, h: int) -> Text:
        """Option A Scene 3: Dimmed compare table behind centered Export Compare Report modal."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        self._render_opt_a_header(app, out, w, "Export Modal active · Esc returns to diff ")

        modal_w = min(78, w - 10)
        left_pad = max(2, (w - modal_w) // 2)
        bg_line = " " * left_pad
        m_bg = f"on {pal['elevated']}"
        b_st = f"bold {pal['accent']} {m_bg}"
        i_st = f"{pal['ink']} {m_bg}"
        d_st = f"{pal['dim']} {m_bg}"

        def _box_row(content: str, style: str = i_st) -> None:
            out.append(bg_line)
            out.append("│ ", style=b_st)
            out.append(_pad_cells(content, modal_w - 4), style=style)
            out.append(" │\n", style=b_st)

        out.append("\n")
        out.append(bg_line)
        out.append("╭" + "─" * (modal_w - 2) + "╮\n", style=b_st)
        _box_row("EXPORT COMPARE REPORT · EV_MOTOR_V41 ⇄ EV_MOTOR_V42", f"bold {pal['accent']} {m_bg}")
        out.append(bg_line)
        out.append("├" + "─" * (modal_w - 2) + "┤\n", style=f"{pal['track']} {m_bg}")
        _box_row("Format (1-4 or Tab):", d_st)
        out.append(bg_line)
        out.append("│ ", style=b_st)
        f1 = " ● [1] HTML Side-by-Side "
        f2 = "  ○ [2] Markdown  ○ [3] CSV  ○ [4] Unified .diff"
        out.append(f1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(f2, style=i_st)
        rem_f = max(0, (modal_w - 4) - cell_len(f1) - cell_len(f2))
        if rem_f:
            out.append(" " * rem_f, style=m_bg)
        out.append(" │\n", style=b_st)
        _box_row("", m_bg)
        _box_row("Scope:  [●] Differences only (15 items)    [ ] All rows (1,420 items)", i_st)
        _box_row("Inline: [x] Embed intra-line file diffs (text files <= 1 MB)", i_st)
        _box_row("", m_bg)
        _box_row("Output file (atomic temp + os.replace; never overwrites symlinks):", d_st)
        _box_row("  D:\\Releases\\compare_EV_MOTOR_V41_vs_V42_20261214.html", f"bold {pal['source']} on {pal['selected']}")
        _box_row("", m_bg)
        out.append(bg_line)
        out.append("│ ", style=b_st)
        b1 = " Enter  Export Report "
        b2 = " y  Export + Copy Path "
        b3 = " Esc  Cancel "
        out.append(b1, style=f"bold {pal['ground']} on {pal['ready']}")
        out.append("   ", style=m_bg)
        out.append(b2, style=f"bold {pal['ground']} on {pal['source']}")
        out.append("   ", style=m_bg)
        out.append(b3, style=f"{pal['ink']} on {pal['panel']}")
        rem_b = max(0, (modal_w - 4) - cell_len(b1) - 3 - cell_len(b2) - 3 - cell_len(b3))
        if rem_b:
            out.append(" " * rem_b, style=m_bg)
        out.append(" │\n", style=b_st)
        out.append(bg_line)
        out.append("╰" + "─" * (modal_w - 2) + "╯\n", style=b_st)
        out.append("\n" + bg_line + _clip_cells("Safety: HTML escaped (no XSS) · CSV formula-safe · git-apply .diff", modal_w), style=str(pal["dim"]))
        return out

    # ------------------------------------------------------------------
    # OPTION B — Master-Detail Live Preview Workbench + Slide-Up Export Bar
    # ------------------------------------------------------------------

    def _render_opt_b_master_detail(self, app: CompareProtoApp, w: int, h: int) -> Text:
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        b_l1, b_l2 = " COMPARE WORKBENCH ", " FAST · 0.14s "
        b_r1, b_r2 = " z Zoom ", " E Export "
        fixed = cell_len(b_l1) + cell_len(b_l2) + cell_len(b_r1) + 1 + cell_len(b_r2)
        crumb = _clip_cells("  EV_MOTOR_V41 ⇄ EV_MOTOR_V42  (11 diff · 2 left · 2 right)", max(10, w - fixed - 1))
        out.append(b_l1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(b_l2, style=f"bold {pal['ground']} on {pal['ready']}")
        out.append(crumb, style=f"bold {pal['ink']} {bg}")
        pad = max(1, w - fixed - cell_len(crumb))
        out.append(" " * pad, style=bg)
        out.append(b_r1, style=f"{pal['ink']} on {pal['panel']}")
        out.append(" ", style=bg)
        out.append(b_r2, style=f"bold {pal['ground']} on {pal['source']}")
        out.append("\n")

        left_w = max(34, int(w * 0.35))
        right_w = max(40, w - left_w - 3)
        hdr_bg = f"on {pal['panel']}"
        out.append(_pad_cells(" DIFF TREE [2 Diff Only · 15]", left_w), style=f"bold {pal['accent']} {hdr_bg}")
        out.append(" │ ", style=f"{pal['track']} {hdr_bg}")
        out.append(_pad_cells(" LIVE DIFF PREVIEW · src/inverter_ctrl.c (Hunk 1/4 · Unified)", right_w), style=f"bold {pal['source']} {hdr_bg}")
        out.append("\n")
        out.append("─" * left_w + "─┼─" + "─" * right_w + "\n", style=str(pal["track"]))

        body_rows = max(8, h - 5)
        sel_idx = app.cursor % len(FOLDER_ROWS)
        code_w = max(16, right_w - 11)
        for i in range(body_rows):
            # Left cell: folder tree row (exact 5-cell tag column so │ stays straight on [BIN])
            if i < len(FOLDER_ROWS):
                fr = FOLDER_ROWS[i]
                is_sel = i == sel_idx
                st_lbl, st_st = _status_badge(fr.status, pal)
                st_short = st_lbl[:1]
                tag = "[BIN]" if fr.is_binary else f"{fr.phase[:4]}"
                tag_cell = f" {tag:>5}"  # 6 cells
                nw = max(10, left_w - 4 - 6)
                if is_sel:
                    l_row = f"▸ {st_short} {_pad_cells(fr.rel_path, nw)}{tag_cell}"
                    out.append(_pad_cells(l_row, left_w), style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append("  ", style=str(pal["dim"]))
                    out.append(st_short + " ", style=st_st)
                    out.append(_pad_cells(fr.rel_path, nw), style=str(pal["ink"] if fr.status != "same" else pal["dim"]))
                    out.append(tag_cell, style=f"{pal['dim']} on {pal['panel']}")
                    used_l = 4 + nw + 6
                    if used_l < left_w:
                        out.append(" " * (left_w - used_l), style=f"on {pal['panel']}")
            else:
                out.append(" " * left_w)

            out.append(" │ ", style=str(pal["track"]))

            # Right cell: live unified preview of selected file
            if i < len(CODE_DIFF_LINES):
                dl = CODE_DIFF_LINES[i]
                if dl.kind == "equal":
                    ln = f"{dl.lno or 0:4d} {dl.rno or 0:4d} "
                    out.append(ln, style=f"{pal['dim']} on {pal['panel']}")
                    out.append(_pad_cells(" " + dl.left, code_w), style=str(pal["dim"]))
                elif dl.kind == "replace":
                    ln = f"{dl.lno or 0:4d}→{dl.rno or 0:4d} "
                    out.append(ln, style=f"bold {pal['warn']} on {pal['selected']}")
                    _append_code_span(out, "~" + dl.right, code_w, (dl.r_span[0] + 1, dl.r_span[1] + 1) if dl.r_span else None, f"{pal['ink']} on #18291C", f"bold {pal['ground']} on {pal['ready']}")
                elif dl.kind == "insert":
                    ln = f"     {dl.rno or 0:4d} "
                    out.append(ln, style=f"bold {pal['ready']} on #18291C")
                    out.append(_pad_cells("+" + dl.right, code_w), style=f"{pal['ready']} on #18291C")
                else:
                    ln = f"{dl.lno or 0:4d}      "
                    out.append(ln, style=f"bold {pal['alert']} on #2A1B1B")
                    out.append(_pad_cells("-" + dl.left, code_w), style=f"{pal['alert']} on #2A1B1B")
            else:
                out.append(" " * right_w)
            out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append(_clip_cells(" Arrow up/down previews every file live without Enter/Esc ping-pong · Enter/z zooms full side-by-side · E slides Export bar", w), style=str(pal["dim"]))
        return out

    def _render_opt_b_hex(self, app: CompareProtoApp, w: int, h: int) -> Text:
        """Option B Scene 2: Zoomed Full-Width Chunked Hex Diff on binary/firmware file (.s19 / .bin)."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        h1 = " HEX DIFF [ZOOM] "
        h2 = " fw/inverter_fw.s19 · 2.84 MB (64 KB windowed · 0 full-file RAM) "
        h3 = " E Export "
        h2_c = _clip_cells(h2, max(16, w - cell_len(h1) - cell_len(h3) - 1))
        out.append(h1, style=f"bold {pal['ground']} on {pal['warn']}")
        out.append(h2_c, style=f"bold {pal['ink']} {bg}")
        pad = max(1, w - cell_len(h1) - cell_len(h2_c) - cell_len(h3))
        out.append(" " * pad, style=bg)
        out.append(h3, style=f"bold {pal['ground']} on {pal['source']}")
        out.append("\n")

        out.append(" OFFSET     ", style=f"bold {pal['dim']} on {pal['panel']}")
        half_w = max(36, (w - 15) // 2)
        right_half_w = max(36, w - 15 - half_w)
        show_ascii = half_w >= 64
        half_hdr = "LEFT · EV_MOTOR_V41 (16 B/row · ASCII)" if show_ascii else "LEFT · EV_MOTOR_V41 (16 B/row · Hex)"
        out.append(_pad_cells(half_hdr, half_w), style=f"bold {pal['source']} on {pal['panel']}")
        out.append(" │ ", style=f"{pal['track']} on {pal['panel']}")
        out.append(_pad_cells("RIGHT · EV_MOTOR_V42 (changed bytes illuminated)", right_half_w), style=f"bold {pal['ready']} on {pal['panel']}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))
        for hr in HEX_DIFF_ROWS:
            changed = [i for i in range(16) if hr.left_bytes[i] != hr.right_bytes[i]]
            off_st = f"bold {pal['warn']} on {pal['selected']}" if changed else f"{pal['dim']} on {pal['panel']}"
            out.append(f" 0x{hr.offset:08X} ", style=off_st)
            # Left hex
            l_used = 0
            for i, b in enumerate(hr.left_bytes):
                diff_b = b != hr.right_bytes[i]
                sep = " " if i < 15 else ""
                tok = f"{b:02X}{sep}"
                st = f"bold {pal['ground']} on {pal['alert']}" if diff_b else str(pal["ink"] if changed else pal["dim"])
                out.append(tok, style=st)
                l_used += len(tok)
            if show_ascii:
                asc = "  " + "".join(chr(b) if 32 <= b < 127 else "." for b in hr.left_bytes)
                out.append(asc, style=str(pal["source"] if changed else pal["dim"]))
                l_used += len(asc)
            if l_used < half_w:
                out.append(" " * (half_w - l_used))
            out.append(" │ ", style=str(pal["track"]))
            # Right hex
            r_used = 0
            for i, b in enumerate(hr.right_bytes):
                diff_b = b != hr.left_bytes[i]
                sep = " " if i < 15 else ""
                tok = f"{b:02X}{sep}"
                st = f"bold {pal['ground']} on {pal['ready']}" if diff_b else str(pal["ink"] if changed else pal["dim"])
                out.append(tok, style=st)
                r_used += len(tok)
            if show_ascii:
                asc = "  " + "".join(chr(b) if 32 <= b < 127 else "." for b in hr.right_bytes)
                out.append(asc, style=str(pal["ready"] if changed else pal["dim"]))
                r_used += len(asc)
            out.append("\n")

        out.append("\n")
        out.append("  DIFF SUMMARY (streamed 64 KB chunks · stopped scanning on diff windows):\n", style=f"bold {pal['accent']}")
        out.append("   • 0x00001000..0x0000100F : 3 bytes changed (version string EV41 -> EV42, torque byte 9A -> A4, checksum 4B -> 40)\n", style=str(pal["ink"]))
        out.append("   • 0x00001010..0x0000101F : 2 bytes changed (IGBT threshold 0x73/115C -> 0x6E/110C, derate 0x46/70% -> 0x41/65%)\n", style=str(pal["ink"]))
        out.append("   • 0x00001020..0x0000102F : 3 bytes changed (CAL_TORQ CRC16 A41C -> B92F)\n", style=str(pal["ink"]))
        out.append("   • 0x00001050..0x0000105F : 2 bytes changed (footer revision OK41 -> OK42)\n", style=str(pal["ink"]))
        return out

    def _render_opt_b_export_drawer(self, app: CompareProtoApp, w: int, h: int) -> Text:
        """Option B Scene 3: Master-detail diff stays visible above + 4-row Slide-Up Bottom Export Bar."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        top_part = self._render_opt_b_master_detail(app, w, max(10, h - 5))
        out.append_text(top_part)
        out.append("\n")
        bg = f"on {pal['elevated']}"
        out.append("━" * w + "\n", style=f"bold {pal['accent']}")
        d_chips = (
            (" EXPORT DRAWER ", f"bold {pal['ground']} on {pal['accent']}"),
            (" [1] HTML ", f"bold {pal['ground']} on {pal['ready']}"),
            (" [2] Markdown ", f"{pal['ink']} on {pal['panel']}"),
            (" [3] CSV ", f"{pal['ink']} on {pal['panel']}"),
            (" [4] Unified .diff ", f"{pal['ink']} on {pal['panel']}"),
            ("  Scope: Diff Only (15) ", f"{pal['warn']} {bg}"),
        )
        used1 = 0
        for txt, st in d_chips:
            out.append(txt, style=st)
            used1 += cell_len(txt)
        if used1 < w:
            out.append(" " * (w - used1), style=bg)
        out.append("\n")
        lbl_s = " Save to: "
        act_s = "  Enter Save  y Save+Copy  Esc Tuck"
        path_box = _clip_cells(r"D:\Releases\compare_EV_MOTOR_V41_vs_V42.html", max(20, w - cell_len(lbl_s) - cell_len(act_s) - 4))
        p_tok = f" {path_box} "
        out.append(lbl_s, style=f"bold {pal['dim']} {bg}")
        out.append(p_tok, style=f"bold {pal['source']} on {pal['selected']}")
        out.append(act_s, style=f"{pal['ink']} {bg}")
        used2 = cell_len(lbl_s) + cell_len(p_tok) + cell_len(act_s)
        if used2 < w:
            out.append(" " * (w - used2), style=bg)
        out.append("\n")
        ready_msg = " ✓ READY · Atomic temp+replace · Diff stays visible above (just like Bash Drawer)"
        out.append(_pad_cells(ready_msg, w), style=f"{pal['ready']} on {pal['panel']}")
        return out

    # ------------------------------------------------------------------
    # OPTION C — Tri-Band Visual Triage Dashboard (Proportional Bar + Minimap + Sync/Export Dock)
    # ------------------------------------------------------------------

    def _render_opt_c_proportional_bar(self, pal: dict[str, str], out: Text, w: int) -> None:
        """Signature hero that RENDERS proportional diff distribution blocks (not just numbers)."""
        bar_w = max(24, w - 38)
        # Visual proportions amplified slightly so small diff/left/right bands stay clearly readable
        n_diff = max(6, int(bar_w * 0.28))
        n_left = max(4, int(bar_w * 0.12))
        n_right = max(4, int(bar_w * 0.12))
        n_same = max(4, bar_w - n_diff - n_left - n_right)
        out.append(" DIFF MAP ", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(" ", style=f"on {pal['panel']}")
        out.append("█" * n_diff, style=f"{pal['warn']}")
        out.append("▓" * n_left, style=f"{pal['source']}")
        out.append("▓" * n_right, style=f"{pal['ready']}")
        out.append("░" * n_same, style=f"{pal['track']}")
        out.append("  ≠11 ", style=f"bold {pal['warn']}")
        out.append("<2 ", style=f"bold {pal['source']}")
        out.append(">2 ", style=f"bold {pal['ready']}")
        out.append("=1405", style=str(pal["dim"]))
        out.append("\n")

    def _render_opt_c_triage(self, app: CompareProtoApp, w: int, h: int) -> Text:
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        c1 = " COMPARE TRIAGE "
        c2 = f" {_clip_cells(LEFT_ROOT, 24)} ⇄ {_clip_cells(RIGHT_ROOT, 24)} "
        c3 = " 3 QUEUED SYNC "
        c4 = " E Export "
        out.append(c1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(c2, style=f"bold {pal['ink']} {bg}")
        out.append(c3, style=f"bold {pal['ground']} on {pal['ready']}")
        pad = max(1, w - cell_len(c1) - cell_len(c2) - cell_len(c3) - cell_len(c4))
        out.append(" " * pad, style=bg)
        out.append(c4, style=f"bold {pal['ground']} on {pal['source']}")
        out.append("\n")

        # Hero proportional diff distribution bar
        self._render_opt_c_proportional_bar(pal, out, w)
        out.append("─" * w + "\n", style=str(pal["track"]))

        # Unified triage table with directional sync arrows & fast-tier provenance
        hdr_bg = f"on {pal['elevated']}"
        meta_bg = f"on {pal['panel']}"
        path_w = max(24, w - 58)
        hdr_line = (
            f"  {_pad_cells('SYNC', 6)} {_pad_cells('PATH (EV_MOTOR_V41 ⇄ V42)', path_w)} "
            f"{_pad_cells('STATUS', 8)} {_pad_cells('LEFT', 9, align='right')} "
            f"{_pad_cells('RIGHT', 9, align='right')} {_pad_cells('DELTA', 9, align='right')} {_pad_cells('TIER', 9)}"
        )
        out.append(_pad_cells(hdr_line, w), style=f"bold {pal['dim']} {hdr_bg}")
        out.append("\n")

        max_rows = max(6, h - 7)
        sel_idx = app.cursor % len(FOLDER_ROWS)
        for idx, r in enumerate(FOLDER_ROWS[:max_rows]):
            is_sel = idx == sel_idx
            st_lbl, st_st = _status_badge(r.status, pal)
            sync_tag = " → L→R" if r.marked_dir == "L->R" else (" ← R→L" if r.marked_dir == "R->L" else "   ·  ")
            l_sz = fmt_bytes(r.left_size) if r.left_size is not None else "—"
            r_sz = fmt_bytes(r.right_size) if r.right_size is not None else "—"
            if r.left_size is not None and r.right_size is not None:
                delta = r.right_size - r.left_size
                d_str = "±0 B" if delta == 0 else (f"+{delta} B" if delta > 0 else f"{delta} B")
            elif r.left_size is None:
                d_str = "NEW R"
            else:
                d_str = "ONLY L"
            ptr = "▸ " if is_sel else "  "
            if is_sel:
                row = (
                    f"{ptr}{_pad_cells(sync_tag, 6)} {_pad_cells(r.rel_path, path_w)} "
                    f"{_pad_cells(st_lbl, 8)} {_pad_cells(l_sz, 9, align='right')} "
                    f"{_pad_cells(r_sz, 9, align='right')} {_pad_cells(d_str, 9, align='right')} {_pad_cells(r.phase, 9)}"
                )
                out.append(_pad_cells(row, w), style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                sync_st = f"bold {pal['ready']}" if r.marked_dir == "L->R" else (f"bold {pal['source']}" if r.marked_dir == "R->L" else str(pal["dim"]))
                out.append(ptr, style=str(pal["dim"]))
                out.append(_pad_cells(sync_tag, 6) + " ", style=sync_st)
                out.append(_pad_cells(r.rel_path, path_w) + " ", style=str(pal["ink"] if r.status != "same" else pal["dim"]))
                out.append(_pad_cells(st_lbl, 8) + " ", style=st_st)
                out.append(_pad_cells(l_sz, 9, align="right") + " ", style=f"{pal['ink']} {meta_bg}")
                out.append(_pad_cells(r_sz, 9, align="right") + " ", style=f"{pal['ink']} {meta_bg}")
                out.append(_pad_cells(d_str, 9, align="right") + " ", style=f"{pal['warn'] if d_str != '±0 B' else pal['dim']} {meta_bg}")
                out.append(_pad_cells(r.phase, 9), style=f"{pal['source']} {meta_bg}")
            out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append(_clip_cells(" Space/>/< queue directional sync · Enter file diff + vertical hunk minimap · S commit queued sync · E export", w), style=str(pal["dim"]))
        return out

    def _render_opt_c_minimap(self, app: CompareProtoApp, w: int, h: int) -> Text:
        """Option C Scene 2: Side-by-side file diff flanked by a 4-col rendered vertical Hunk Minimap rail."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        m1 = " FILE DIFF + MINIMAP "
        m2 = " src/inverter_ctrl.c · 1,840 lines · 4 hunks · 0.8 ms "
        m3 = " E Export "
        out.append(m1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(m2, style=f"bold {pal['ink']} {bg}")
        pad = max(1, w - cell_len(m1) - cell_len(m2) - cell_len(m3))
        out.append(" " * pad, style=bg)
        out.append(m3, style=f"bold {pal['ground']} on {pal['source']}")
        out.append("\n")

        map_w = 6
        gutter_w = 3
        side_w = (w - map_w - gutter_w - 1) // 2
        right_side_w = w - map_w - gutter_w - 1 - side_w
        code_w = max(10, side_w - 5)
        hdr_bg = f"on {pal['panel']}"
        out.append(_pad_cells(" MAP ", map_w), style=f"bold {pal['accent']} {hdr_bg}")
        out.append("│", style=f"{pal['track']} {hdr_bg}")
        out.append(_pad_cells(" LN  LEFT · EV_MOTOR_V41", side_w), style=f"bold {pal['source']} {hdr_bg}")
        out.append(" Δ ", style=f"bold {pal['accent']} {hdr_bg}")
        out.append(_pad_cells(" LN  RIGHT · EV_MOTOR_V42", right_side_w), style=f"bold {pal['ready']} {hdr_bg}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        # Vertical hunk minimap density pattern across entire 1,840-line file
        minimap_pattern = [
            ("░░", pal["dim"]),
            ("▓▶", pal["warn"]),   # active viewport + hunk 1
            ("█▶", pal["ready"]),  # hunk 2
            ("▓▶", pal["alert"]),  # hunk 3
            ("░░", pal["dim"]),
            ("░░", pal["dim"]),
            ("▓▓", pal["warn"]),   # hunk 4 lower in file
            ("░░", pal["dim"]),
            ("░░", pal["dim"]),
            ("██", pal["ready"]),
            ("░░", pal["dim"]),
            ("▓▓", pal["warn"]),
            ("░░", pal["dim"]),
            ("░░", pal["dim"]),
            ("██", pal["alert"]),
            ("░░", pal["dim"]),
            ("▓▓", pal["warn"]),
        ]
        max_rows = max(6, h - 6)
        for idx, dl in enumerate(CODE_DIFF_LINES[:max_rows]):
            mglyph, mcol = minimap_pattern[idx % len(minimap_pattern)]
            out.append(f" {mglyph}  ", style=f"bold {mcol} on {pal['panel']}")
            out.append("│", style=str(pal["track"]))
            lno = f"{dl.lno:4d}" if dl.lno is not None else "    "
            rno = f"{dl.rno:4d}" if dl.rno is not None else "    "
            if dl.kind == "equal":
                l_base, r_base, l_hi, r_hi = str(pal["dim"]), str(pal["dim"]), str(pal["dim"]), str(pal["dim"])
                g_txt, g_st = " │ ", str(pal["track"])
            elif dl.kind == "replace":
                l_base, r_base = f"{pal['ink']} on #2A1B1B", f"{pal['ink']} on #18291C"
                l_hi, r_hi = f"bold {pal['ground']} on {pal['alert']}", f"bold {pal['ground']} on {pal['ready']}"
                g_txt, g_st = " ~ ", f"bold {pal['warn']} on {pal['selected']}"
            elif dl.kind == "insert":
                l_base, r_base = f"{pal['dim']} on {pal['panel']}", f"{pal['ink']} on #18291C"
                l_hi, r_hi = l_base, f"bold {pal['ready']} on #1F3B24"
                g_txt, g_st = " + ", f"bold {pal['ready']} on #18291C"
            else:
                l_base, r_base = f"{pal['ink']} on #2A1B1B", f"{pal['dim']} on {pal['panel']}"
                l_hi, r_hi = f"bold {pal['alert']} on #442225", r_base
                g_txt, g_st = " - ", f"bold {pal['alert']} on #2A1B1B"

            out.append(f"{lno} ", style=f"{pal['dim']} on {pal['panel']}")
            _append_code_span(out, dl.left, code_w, dl.l_span, l_base, l_hi)
            out.append(g_txt, style=g_st)
            out.append(f"{rno} ", style=f"{pal['dim']} on {pal['panel']}")
            _append_code_span(out, dl.right, code_w, dl.r_span, r_base, r_hi)
            out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append(_clip_cells(" Minimap rail shows full-file hunk locations + viewport marker (▶) · ]/[ jump hunk · > apply hunk L->R", w), style=str(pal["source"]))
        return out

    def _render_opt_c_sync_export(self, app: CompareProtoApp, w: int, h: int) -> Text:
        """Option C Scene 3: Split Bottom Action Dock — Batch Sync Pre-Flight (left) + Export Report (right)."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['elevated']}"
        s1 = " COMPARE TRIAGE · SYNC & EXPORT DOCK "
        s2 = " EV_MOTOR_V41 ⇄ EV_MOTOR_V42 "
        out.append(s1, style=f"bold {pal['ground']} on {pal['accent']}")
        out.append(s2, style=f"bold {pal['ink']} {bg}")
        pad = max(1, w - cell_len(s1) - cell_len(s2))
        out.append(" " * pad, style=bg)
        out.append("\n")
        self._render_opt_c_proportional_bar(pal, out, w)
        out.append("─" * w + "\n", style=str(pal["track"]))

        # Compact top summary of queued items
        for r in FOLDER_ROWS[: min(6, max(4, h - 14))]:
            st_lbl, st_st = _status_badge(r.status, pal)
            sync_tag = "→ L→R" if r.marked_dir == "L->R" else ("← R→L" if r.marked_dir == "R->L" else "  ·  ")
            sync_st = f"bold {pal['ready']}" if r.marked_dir == "L->R" else (f"bold {pal['source']}" if r.marked_dir == "R->L" else str(pal["dim"]))
            out.append(f"  {sync_tag}  ", style=sync_st)
            out.append(_pad_cells(r.rel_path, max(20, w - 34)), style=str(pal["ink"]))
            out.append(f"  {st_lbl}  {r.phase}\n", style=st_st)

        # Split bottom dock: Left = Batch Sync Pre-Flight (via fileops.py), Right = Export Report
        out.append("━" * w + "\n", style=f"bold {pal['accent']}")
        half = (w - 3) // 2
        right_half = w - 3 - half
        hdr_bg = f"on {pal['elevated']}"
        out.append(_pad_cells(" BATCH SYNC PRE-FLIGHT (fileops.py safe plan)", half), style=f"bold {pal['ready']} {hdr_bg}")
        out.append(" │ ", style=f"{pal['track']} {hdr_bg}")
        out.append(_pad_cells(" EXPORT REPORT (atomic temp + os.replace)", right_half), style=f"bold {pal['source']} {hdr_bg}")
        out.append("\n")

        dock_pairs = [
            ("  Queued: 3 files (2 L→R, 1 R→L · 579 KB total)", "  Format: [●] HTML  [ ] MD  [ ] CSV  [ ] .diff"),
            ("   → src/inverter_ctrl.c  (overwrite · .bak ok)", "  Scope : [●] Diff only (15)  [ ] All (1,420)"),
            ("   → cal/torque_map.a2l   (overwrite · .bak ok)", "  Output: D:\\Releases\\compare_v41_v42.html"),
            ("   ← tests/test_derate_v42.py  (new file in L)", "  Extras: [x] Copy saved path to clipboard"),
            ("  [S] Review & Commit via fileops  [X] Clear", "  [Enter] Export HTML   [U] Quick Unified .diff"),
        ]
        for l_txt, r_txt in dock_pairs:
            out.append(_pad_cells(l_txt, half), style=f"{pal['ink']} on {pal['panel']}")
            out.append(" │ ", style=f"{pal['track']} on {pal['panel']}")
            out.append(_pad_cells(r_txt, right_half), style=f"{pal['ink']} on {pal['panel']}")
            out.append("\n")
        return out


class ProtoSwitcherBar(Static):
    """Top 1-row prototype variant & scene switcher."""

    can_focus = False

    def render(self) -> Text:
        app: CompareProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.content_size.width or (app.size.width - 2))
        out = Text(no_wrap=True, overflow="crop")
        bg = f"on {pal['panel']}"
        out.append("FOLIO PROTO R7 ", style=f"bold {pal['accent']} {bg}")
        for code, lbl in (("A", "A:Classic Modal"), ("B", "B:Master-Detail"), ("C", "C:Triage+Minimap")):
            st = f"bold {pal['ground']} on {pal['accent']}" if app.option == code else f"{pal['dim']} {bg}"
            out.append(f" {lbl} ", style=st)
            out.append(" ", style=bg)
        out.append("│ ", style=f"{pal['track']} {bg}")
        for idx, (sc_id, sc_lbl) in enumerate((("folder_diff", "1:Folder"), ("file_hex_diff", "2:File/Hex"), ("export_sync", "3:Export")), start=1):
            st = f"bold {pal['ground']} on {pal['source']}" if app.scene == sc_id else f"{pal['dim']} {bg}"
            out.append(f" {sc_lbl} ", style=st)
            out.append(" ", style=bg)
        sz = f"{app.size.width}x{app.size.height}"
        rem = max(0, w - cell_len(out.plain) - len(sz) - 1)
        if rem > 0:
            out.append(" " * rem + sz, style=f"{pal['dim']} {bg}")
        return out


class ProtoLegendBar(Static):
    """Bottom 1-row context-aware key legend bar."""

    can_focus = False

    def render(self) -> Text:
        app: CompareProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.content_size.width or (app.size.width - 2))
        out = Text(no_wrap=True, overflow="crop")
        pairs = [
            ("a/b/c", "Option"),
            ("1/2/3", "Scene"),
            ("↑↓", "Row"),
            ("↵", "Diff"),
            ("]/[", "Hunk"),
            (">/<", "Copy"),
            ("E", "Export"),
            ("m", "Mode"),
            ("?", "Help"),
            ("q", "Quit"),
        ]
        packed = _pack_chips(pairs, w)
        key_st = f"bold {pal['ground']} on {pal['accent']}"
        lbl_st = f"{pal['ink']} on {pal['elevated']}"
        sep_st = f"{pal['dim']} on {pal['elevated']}"
        for idx, (k, l) in enumerate(packed):
            if idx:
                out.append(" ", style=sep_st)
            out.append(f" {k} ", style=key_st)
            out.append(f" {l}", style=lbl_st)
        return out


class CompareProtoApp(App[None]):
    """THROWAWAY Round 7 Compare Tool TUI Prototype (Options A, B, C)."""

    CSS = """
    Screen { background: $ground; color: $ink; layout: vertical; }
    #proto-top { height: 1; background: $panel; padding: 0 1; }
    #proto-canvas { height: 1fr; background: $ground; padding: 0 1; }
    #proto-canvas:focus { border-left: thick $accent; }
    #proto-legend { height: 1; background: $elevated; padding: 0 1; }
    """

    BINDINGS = [
        Binding("a", "set_option('A')", "Option A", show=False),
        Binding("b", "set_option('B')", "Option B", show=False),
        Binding("c", "set_option('C')", "Option C", show=False),
        Binding("1", "set_scene('folder_diff')", "Folder scene", show=False),
        Binding("2", "set_scene('file_hex_diff')", "File/Hex scene", show=False),
        Binding("3", "set_scene('export_sync')", "Export scene", show=False),
        Binding("s", "cycle_scene", "Cycle scene", show=False),
        Binding("up", "move_cursor(-1)", "Up", show=False),
        Binding("down", "move_cursor(1)", "Down", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        *,
        option: str = "A",
        scene: str = "folder_diff",
        ready_file: str = "",
    ) -> None:
        super().__init__()
        self.option = option.upper() if option.upper() in {"A", "B", "C"} else "A"
        self.scene = scene if scene in {"folder_diff", "file_hex_diff", "export_sync"} else "folder_diff"
        self.cursor: int = 0
        self._ready_file = Path(ready_file) if ready_file else None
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

    @property
    def pal(self) -> dict[str, str]:
        return PALETTES["corgi"].tokens

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def compose(self) -> ComposeResult:
        yield ProtoSwitcherBar(id="proto-top")
        yield CompareProtoCanvas(id="proto-canvas")
        yield ProtoLegendBar(id="proto-legend")

    def on_mount(self) -> None:
        self.query_one("#proto-canvas", CompareProtoCanvas).focus()
        self.call_after_refresh(self._signal_ready)

    def _signal_ready(self) -> None:
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")
            self._ready_file = None

    def _refresh_all(self) -> None:
        self.query_one("#proto-top", ProtoSwitcherBar).refresh()
        self.query_one("#proto-canvas", CompareProtoCanvas).refresh()
        self.query_one("#proto-legend", ProtoLegendBar).refresh()

    def action_set_option(self, opt: str) -> None:
        self.option = opt
        self._refresh_all()

    def action_set_scene(self, sc: str) -> None:
        self.scene = sc
        self._refresh_all()

    def action_cycle_scene(self) -> None:
        order = ("folder_diff", "file_hex_diff", "export_sync")
        self.scene = order[(order.index(self.scene) + 1) % len(order)]
        self._refresh_all()

    def action_move_cursor(self, delta: int) -> None:
        self.cursor = (self.cursor + delta) % len(FOLDER_ROWS)
        self._refresh_all()


async def _export_all_svgs() -> None:
    svg_dir = Path(__file__).resolve().parent / "captures" / "svg"
    svg_dir.mkdir(parents=True, exist_ok=True)
    for opt in ("A", "B", "C"):
        for sc in ("folder_diff", "file_hex_diff", "export_sync"):
            for cols, rows in ((150, 44), (120, 34)):
                app = CompareProtoApp(option=opt, scene=sc)
                async with app.run_test(size=(cols, rows), notifications=False) as pilot:
                    await pilot.pause(0.05)
                    out = svg_dir / f"opt{opt}__{sc}_{cols}x{rows}.svg"
                    app.save_screenshot(str(out))
                    print(f"SVG {out.name} ({out.stat().st_size} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Round 7 folio Compare Tool TUI Prototype")
    ap.add_argument("--option", default="A", choices=["A", "B", "C"])
    ap.add_argument("--scene", default="folder_diff", choices=["folder_diff", "file_hex_diff", "export_sync"])
    ap.add_argument("--ready-file", default="")
    ap.add_argument("--shot", action="store_true", help="Export all 18 headless SVGs")
    args = ap.parse_args()
    if args.shot:
        asyncio.run(_export_all_svgs())
        return
    CompareProtoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
