"""Round 3 /tui-design prototype: 3 distinct Explorer / Folder Crawler + Root Finder layouts.

Option 1 — Explorer Split   : 2-pane Folders-only lazy tree (left) + Files / Finder table (right)
Option 2 — 3-Pane Curator   : Live QuickDock [1]-[9] (far-left) + Folders tree (center) + Files / Finder (right)
Option 3 — Miller Crawler   : 3-column Parent | Current Folders | Files glide + Root Finder drawer
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.events import Resize
from textual.theme import Theme
from textual.widgets import Input, Static

from folio.models import clip
from folio.themes import PALETTES


@dataclass(frozen=True, slots=True)
class MockFile:
    name: str
    ftype: str
    size: str
    mtime: str


@dataclass(frozen=True, slots=True)
class MockFolder:
    path: str
    name: str
    depth: int
    parent: str
    expanded: bool
    has_children: bool
    files: tuple[MockFile, ...]


@dataclass(frozen=True, slots=True)
class MockHit:
    rel_path: str
    full_path: str
    is_dir: bool
    meta: str
    folder_path: str


ANCHORS = ("~", "C:", "D:", "E:")

FOLDERS: tuple[MockFolder, ...] = (
    MockFolder(
        r"D:\Projects", "Projects", 0, "", True, True,
        (MockFile("README_ROOT.md", "MD", "2.1 KB", "08 Dec 2026"),),
    ),
    MockFolder(
        r"D:\Projects\Clients", "Clients", 1, r"D:\Projects", True, True,
        (MockFile("clients_index.xlsx", "XLSX", "44.0 KB", "09 Dec 2026"),),
    ),
    MockFolder(
        r"D:\Projects\Clients\Acme_Auto", "Acme_Auto", 2, r"D:\Projects\Clients", True, True,
        (
            MockFile("proposal_v3.docx", "DOCX", "118.4 KB", "Today 11:02"),
            MockFile("budget_2026.xlsx", "XLSX", "62.1 KB", "09 Dec 2026"),
            MockFile("scope_notes.md", "MD", "4.8 KB", "08 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\Clients\Acme_Auto\torque_bench", "torque_bench", 3, r"D:\Projects\Clients\Acme_Auto", False, False,
        (
            MockFile("torque_sweep.a2l", "A2L", "28.6 KB", "Today 09:14"),
            MockFile("bench_run_04.csv", "CSV", "94.2 KB", "09 Dec 2026"),
            MockFile("dyno_log.bin", "BIN", "384.0 KB", "07 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\EV_MOTOR_2026", "EV_MOTOR_2026", 1, r"D:\Projects", True, True,
        (
            MockFile("release_notes.md", "MD", "3.2 KB", "Today 08:50"),
            MockFile("manifest.json", "JSON", "1.4 KB", "09 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\EV_MOTOR_2026\calibration", "calibration", 2, r"D:\Projects\EV_MOTOR_2026", False, False,
        (
            MockFile("torque_map.a2l", "A2L", "41.2 KB", "Today 10:12"),
            MockFile("baseline.csv", "CSV", "18.4 KB", "Today 09:44"),
            MockFile("thermal_limit.csv", "CSV", "12.9 KB", "09 Dec 2026"),
            MockFile("ecu_v4_2.s19", "S19", "642.0 KB", "08 Dec 2026"),
            MockFile("cal_notes.md", "MD", "5.1 KB", "07 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\EV_MOTOR_2026\firmware", "firmware", 2, r"D:\Projects\EV_MOTOR_2026", False, False,
        (
            MockFile("ecu_image.bin", "BIN", "512.0 KB", "08 Dec 2026"),
            MockFile("bootloader.s19", "S19", "128.5 KB", "06 Dec 2026"),
            MockFile("checksums.sha256", "TXT", "0.4 KB", "08 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\EV_MOTOR_2026\reports", "reports", 2, r"D:\Projects\EV_MOTOR_2026", False, False,
        (
            MockFile("dv_summary.docx", "DOCX", "214.0 KB", "09 Dec 2026"),
            MockFile("dyno_charts.pdf", "PDF", "1.8 MB", "08 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\Internal_Tools", "Internal_Tools", 1, r"D:\Projects", True, True,
        (),
    ),
    MockFolder(
        r"D:\Projects\Internal_Tools\folio", "folio", 2, r"D:\Projects\Internal_Tools", False, True,
        (
            MockFile("pyproject.toml", "TOML", "0.7 KB", "Today 07:45"),
            MockFile("README.md", "MD", "9.1 KB", "Today 07:45"),
        ),
    ),
    MockFolder(
        r"D:\Projects\Internal_Tools\s19_app", "s19_app", 2, r"D:\Projects\Internal_Tools", False, True,
        (
            MockFile("s19_parser.py", "PY", "18.2 KB", "09 Dec 2026"),
            MockFile("layout_spec.md", "MD", "6.4 KB", "07 Dec 2026"),
        ),
    ),
    MockFolder(
        r"D:\Projects\Releases_2026", "Releases_2026", 1, r"D:\Projects", False, False,
        (
            MockFile("EV_MOTOR_rc4.zip", "ZIP", "1.4 MB", "Today 08:15"),
            MockFile("release_manifest.json", "JSON", "2.3 KB", "Today 08:15"),
        ),
    ),
    MockFolder(
        r"D:\Projects\Scratch_Logs", "Scratch_Logs", 1, r"D:\Projects", False, False,
        (
            MockFile("trace_01.log", "LOG", "88.4 KB", "08 Dec 2026"),
            MockFile("dump_raw.bin", "BIN", "2.1 MB", "05 Dec 2026"),
        ),
    ),
)

FINDER_HITS: tuple[MockHit, ...] = (
    MockHit("Clients/Acme_Auto/torque_bench", r"D:\Projects\Clients\Acme_Auto\torque_bench", True, "3 files", r"D:\Projects\Clients\Acme_Auto\torque_bench"),
    MockHit("EV_MOTOR_2026/calibration/torque_map.a2l", r"D:\Projects\EV_MOTOR_2026\calibration\torque_map.a2l", False, "41.2 KB", r"D:\Projects\EV_MOTOR_2026\calibration"),
    MockHit("Clients/Acme_Auto/torque_bench/torque_sweep.a2l", r"D:\Projects\Clients\Acme_Auto\torque_bench\torque_sweep.a2l", False, "28.6 KB", r"D:\Projects\Clients\Acme_Auto\torque_bench"),
    MockHit("EV_MOTOR_2026/calibration", r"D:\Projects\EV_MOTOR_2026\calibration", True, "5 files", r"D:\Projects\EV_MOTOR_2026\calibration"),
    MockHit("EV_MOTOR_2026/calibration/baseline.csv", r"D:\Projects\EV_MOTOR_2026\calibration\baseline.csv", False, "18.4 KB", r"D:\Projects\EV_MOTOR_2026\calibration"),
    MockHit("Releases_2026/EV_MOTOR_rc4.zip", r"D:\Projects\Releases_2026\EV_MOTOR_rc4.zip", False, "1.4 MB", r"D:\Projects\Releases_2026"),
)


class ProtoDockPane(Static):
    """Option 2 far-left live QuickDock showing active group [1]-[9] slots while crawling."""

    can_focus = True

    def render(self) -> Text:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(16, self.content_size.width or 20)
        out = Text(no_wrap=True, overflow="crop")
        grp = app.active_group
        pins = app.pins_in_group(grp)
        g_idx = app.groups.index(grp) + 1
        pill = clip(f"◀ {grp.upper()} ({g_idx}/{len(app.groups)}) ▶", w).rstrip()
        out.append(pill + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        out.append("[/]", style=f"bold {pal['accent']}")
        out.append(" grp ", style=str(pal["dim"]))
        out.append("^G", style=f"bold {pal['accent']}")
        out.append(" set\n\n", style=str(pal["dim"]))

        for idx, (label, path) in enumerate(pins, start=1):
            is_cur = path == app.current_folder().path
            if is_cur:
                out.append(f"[{idx}] {clip(label, w - 5).rstrip()}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f"[{idx}]", style=f"bold {pal['accent']}")
                out.append(f" {clip(label, w - 5).rstrip()}\n", style=str(pal["ink"]))

        out.append("\nOTHER GROUPS ", style=f"bold {pal['dim']}")
        out.append("[/]\n", style=f"bold {pal['accent']}")
        for og in app.groups:
            if og == grp:
                continue
            cnt = len(app.pins_in_group(og))
            nw = max(6, w - 7)
            out.append("· ", style=str(pal["dim"]))
            out.append(f"{clip(og, nw).rstrip():<{nw}}", style=str(pal["source"]))
            out.append(f" ({cnt})\n", style=str(pal["dim"]))

        out.append("\nMARKED QUEUE (0)\n", style=f"bold {pal['accent']}")
        out.append("  Space marks files\n  from right pane", style=str(pal["dim"]))
        return out


class ProtoFoldersPane(Static):
    """Pure folders-only lazy crawler pane (Options 1 & 2) OR Parent column (Option 3)."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
    ]

    def action_prev_row(self) -> None:
        self.app.move_folder(-1)  # type: ignore[attr-defined]

    def action_next_row(self) -> None:
        self.app.move_folder(1)  # type: ignore[attr-defined]

    def _render_anchors(self, out: Text, w: int, pal: dict[str, str], active_anchor: str) -> None:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        out.append("ROOTS ", style=f"bold {pal['dim']}")
        for anc in ANCHORS:
            if anc == active_anchor:
                out.append(f" {anc} ", style=f"bold {pal['ground']} on {pal['accent']}")
            else:
                out.append(f" {anc} ", style=f"{pal['ink']} on {pal['elevated']}")
            out.append(" ")
        if w >= 34:
            out.append(" d cycle", style=str(pal["dim"]))
        if app.size.width < 96:
            n_files = len(app.current_folder().files)
            tab_hint = f"Tab -> Files ({n_files})" if app.option == "1" else f"Tab -> Files ({n_files}) · Dock collapsed"
            used = len(out.plain)
            if w - used > len(tab_hint) + 1:
                out.append(" " * (w - used - len(tab_hint)))
                out.append(tab_hint, style=str(pal["source"]))
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

    def render(self) -> Text:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(18, self.content_size.width or 36)
        out = Text(no_wrap=True, overflow="crop")

        if app.option == "3":
            # Option 3 Left Col: Parent folders (or anchored Find Root)
            if app.scene == "finder":
                out.append("FIND ROOT\n", style=f"bold {pal['accent']}")
                out.append("─" * w + "\n", style=str(pal["track"]))
                out.append("▾ Projects\n", style=f"bold {pal['accent']} on {pal['selected']}")
                for f in FOLDERS:
                    if f.depth == 1:
                        grp = app.group_for(f.path)
                        mark = " ★" if grp else ""
                        out.append(f"  ▸ {clip(f.name, w - 7).rstrip()}", style=str(pal["dim"]))
                        if mark:
                            out.append(mark, style=str(pal["accent"]))
                        out.append("\n")
                return out

            out.append("PARENT: Projects\n", style=f"bold {pal['dim']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            top_dirs = [f for f in FOLDERS if f.depth == 1]
            cur_parent = app.current_folder().parent or r"D:\Projects\EV_MOTOR_2026"
            for f in top_dirs:
                active = f.path == cur_parent or f.path == app.current_folder().path
                grp = app.group_for(f.path)
                tag = " ★" if grp else ""
                nw = max(8, w - 5)
                if active:
                    out.append(f"▸ {clip(f.name, nw).rstrip()}{tag}\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(f"  {clip(f.name, nw).rstrip()}", style=str(pal["ink"]))
                    if tag:
                        out.append(tag, style=str(pal["source"]))
                    out.append("\n")
            return out

        # Options 1 & 2: Full Folders-Only Lazy Crawler Tree
        self._render_anchors(out, w, pal, app.active_anchor)
        for idx, f in enumerate(FOLDERS):
            is_sel = idx == app.folder_cursor
            indent = "  " * f.depth
            tri = "▾ " if f.expanded else ("▸ " if f.has_children else "· ")
            grp = app.group_for(f.path)
            badge = f" ★ {grp}" if (grp and w >= 34) else (" ★" if grp else "")
            name_w = max(8, w - len(indent) - len(badge) - 4)
            prefix = "▸" if is_sel else " "
            name_str = clip(f.name, name_w).rstrip()
            pad = max(1, w - len(indent) - len(tri) - len(name_str) - len(badge) - 2)
            if is_sel:
                out.append(
                    f"{prefix}{indent}{tri}{name_str}{' ' * pad}{badge}\n",
                    style=f"bold {pal['accent']} on {pal['selected']}",
                )
            else:
                out.append(f"{prefix}{indent}", style=str(pal["dim"]))
                out.append(tri, style=str(pal["source"] if f.has_children else pal["dim"]))
                out.append(name_str, style=str(pal["ink"]))
                if badge:
                    out.append(" " * pad)
                    out.append(badge, style=f"bold {pal['accent']}" if grp == app.active_group else str(pal["source"]))
                out.append("\n")
        return out


class ProtoMillerCenterPane(Static):
    """Option 3 Center Column: Current folder's direct subfolders (zero indentation drift)."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
    ]

    def action_prev_row(self) -> None:
        self.app.move_folder(-1)  # type: ignore[attr-defined]

    def action_next_row(self) -> None:
        self.app.move_folder(1)  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(18, self.content_size.width or 32)
        out = Text(no_wrap=True, overflow="crop")

        # Drive chips + current parent heading
        out.append("ROOTS ", style=f"bold {pal['dim']}")
        for anc in ANCHORS:
            if anc == app.active_anchor:
                out.append(f" {anc} ", style=f"bold {pal['ground']} on {pal['accent']}")
            else:
                out.append(f" {anc} ", style=f"{pal['ink']} on {pal['elevated']}")
            out.append(" ")
        out.append("\n")
        out.append("FOLDERS IN: ", style=f"bold {pal['dim']}")
        out.append("EV_MOTOR_2026", style=f"bold {pal['source']}")
        if app.size.width < 96:
            tab_hint = f"  [Tab -> {len(app.current_folder().files)} files]"
            out.append(tab_hint, style=str(pal["dim"]))
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        siblings = [f for f in FOLDERS if f.parent == r"D:\Projects\EV_MOTOR_2026"]
        cur = app.current_folder()
        for f in siblings:
            is_sel = f.path == cur.path
            grp = app.group_for(f.path)
            badge = f" ★ {grp}" if grp else ""
            name_w = max(8, w - len(badge) - 5)
            name_str = clip(f.name, name_w).rstrip()
            pad = max(1, w - len(name_str) - len(badge) - 4)
            if is_sel:
                out.append(f"▸ {name_str}{' ' * pad}{badge} ›\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(f"  {name_str}", style=str(pal["ink"]))
                if badge:
                    out.append(" " * pad)
                    out.append(badge, style=f"bold {pal['accent']}")
                out.append("\n")

        out.append("\n  p", style=f"bold {pal['accent']}")
        out.append(f" pin -> {app.active_group}\n", style=str(pal["dim"]))
        out.append("  ^G", style=f"bold {pal['accent']}")
        out.append(" assign group\n", style=str(pal["dim"]))
        out.append("  ←/→", style=f"bold {pal['accent']}")
        out.append(" glide parent/child", style=str(pal["dim"]))
        return out


class ProtoFilesFinderPane(Static):
    """Right pane across all 3 options: instant Files of highlighted folder OR live Root Finder hits."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_hit", "Up", show=False),
        Binding("k", "prev_hit", "Up", show=False),
        Binding("down", "next_hit", "Down", show=False),
        Binding("j", "next_hit", "Down", show=False),
    ]

    def action_prev_hit(self) -> None:
        self.app.move_right(-1)  # type: ignore[attr-defined]

    def action_next_hit(self) -> None:
        self.app.move_right(1)  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.content_size.width or 48)
        out = Text(no_wrap=True, overflow="crop")
        focused = self.has_focus

        if app.scene == "finder":
            if w >= 54:
                out.append("FIND RESULTS ", style=f"bold {pal['accent']}")
                out.append(
                    clip(f"under D:\\Projects · {len(FINDER_HITS)} hits · 42 dirs", w - 13).rstrip() + "\n",
                    style=str(pal["source"]),
                )
            else:
                out.append("FIND ", style=f"bold {pal['accent']}")
                out.append(
                    clip(f"D:\\Projects · {len(FINDER_HITS)} hits (42 dirs)", w - 5).rstrip() + "\n",
                    style=str(pal["source"]),
                )
            out.append("─" * w + "\n", style=str(pal["track"]))
            for idx, hit in enumerate(FINDER_HITS):
                is_sel = idx == app.right_cursor
                grp = app.group_for(hit.folder_path)
                tag = "[DIR ]" if hit.is_dir else "[FILE]"
                badge = f" ★ {grp}" if (grp and w >= 54) else (" ★" if grp else "")
                meta_w = 9
                path_w = max(12, w - 10 - meta_w - len(badge) - 2)
                rel = clip(hit.rel_path, path_w).rstrip()
                if is_sel:
                    line = f"▸ {tag} {rel:<{path_w}} {hit.meta:>{meta_w}}{badge}\n"
                    out.append(clip(line, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append("  ", style=str(pal["dim"]))
                    out.append(tag, style=f"bold {pal['accent']}" if hit.is_dir else f"bold {pal['source']}")
                    out.append(f" {rel:<{path_w}} ", style=str(pal["ink"]))
                    out.append(f"{hit.meta:>{meta_w}}", style=str(pal["dim"]))
                    if badge:
                        out.append(badge, style=f"bold {pal['accent']}" if grp == app.active_group else str(pal["source"]))
                    out.append("\n")
            if w >= 56:
                out.append("\n  p", style=f"bold {pal['accent']}")
                out.append(f" pin->{app.active_group} · ", style=str(pal["dim"]))
                out.append("^G", style=f"bold {pal['accent']}")
                out.append(" grp · ", style=str(pal["dim"]))
                out.append("g", style=f"bold {pal['accent']}")
                out.append(" reveal · ", style=str(pal["dim"]))
                out.append("↵", style=f"bold {pal['accent']}")
                out.append(" Open", style=str(pal["dim"]))
            else:
                out.append("\n  p", style=f"bold {pal['accent']}")
                out.append(" pin · ", style=str(pal["dim"]))
                out.append("^G", style=f"bold {pal['accent']}")
                out.append(" grp · ", style=str(pal["dim"]))
                out.append("g", style=f"bold {pal['accent']}")
                out.append(" tree · ", style=str(pal["dim"]))
                out.append("↵", style=f"bold {pal['accent']}")
                out.append(" Open", style=str(pal["dim"]))
            return out

        # Browse scene: instant files of highlighted folder
        cur = app.current_folder()
        grp = app.group_for(cur.path)
        out.append("FILES IN: ", style=f"bold {pal['dim']}")
        out.append(clip(cur.name, max(10, w - 26)).rstrip(), style=f"bold {pal['ink']}")
        out.append(f"  ({len(cur.files)} files)", style=str(pal["source"]))
        if grp:
            out.append(f"  ★ {grp}", style=f"bold {pal['accent']}")
        out.append("\n")

        show_mtime = w >= 54
        show_type = w >= 38
        size_w = 9
        mtime_w = 12 if show_mtime else 0
        type_w = 6 if show_type else 0
        name_w = max(12, w - size_w - mtime_w - type_w - 6)

        hdr = f"  {'NAME':<{name_w}}"
        if show_type:
            hdr += f" {'TYPE':<{type_w}}"
        hdr += f" {'SIZE':>{size_w}}"
        if show_mtime:
            hdr += f" {'MODIFIED':>{mtime_w}}"
        out.append(clip(hdr, w).rstrip() + "\n", style=f"bold {pal['dim']}")
        out.append("─" * w + "\n", style=str(pal["track"]))

        if not cur.files:
            out.append("  (No direct files in this folder — expand subfolders on left)\n", style=str(pal["dim"]))
            return out

        for idx, fl in enumerate(cur.files):
            is_sel = focused and idx == (app.right_cursor % len(cur.files))
            prefix = "▸ " if is_sel else "  "
            n_col = clip(fl.name, name_w).rstrip()
            if is_sel:
                line = f"{prefix}{n_col:<{name_w}}"
                if show_type:
                    line += f" {fl.ftype:<{type_w}}"
                line += f" {fl.size:>{size_w}}"
                if show_mtime:
                    line += f" {fl.mtime:>{mtime_w}}"
                out.append(clip(line, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(prefix, style=str(pal["dim"]))
                out.append(f"{n_col:<{name_w}}", style=str(pal["ink"]))
                if show_type:
                    t_color = pal["source"] if fl.ftype in {"A2L", "S19", "PY", "JSON", "CSV"} else pal["dim"]
                    out.append(f" {fl.ftype:<{type_w}}", style=str(t_color))
                out.append(f" {fl.size:>{size_w}}", style=str(pal["ink"]))
                if show_mtime:
                    out.append(f" {fl.mtime:>{mtime_w}}", style=str(pal["dim"]))
                out.append("\n")

        if w >= 52:
            out.append("\n  Tab", style=f"bold {pal['accent']}")
            out.append(" files · ", style=str(pal["dim"]))
            out.append("Space", style=f"bold {pal['accent']}")
            out.append(" mark · ", style=str(pal["dim"]))
            out.append("y", style=f"bold {pal['accent']}")
            out.append(" copy path · ", style=str(pal["dim"]))
            out.append("↵", style=f"bold {pal['accent']}")
            out.append(" Open", style=str(pal["dim"]))
        else:
            out.append("\n  Tab", style=f"bold {pal['accent']}")
            out.append(" files · ", style=str(pal["dim"]))
            out.append("Space", style=f"bold {pal['accent']}")
            out.append(" mark · ", style=str(pal["dim"]))
            out.append("↵", style=f"bold {pal['accent']}")
            out.append(" Open", style=str(pal["dim"]))
        return out


class ProtoKeyLegendBar(Static):
    """1-row contextual Explorer KeyLegendBar matching shipped folio Corgi style."""

    can_focus = False

    def render(self) -> Text:
        app: ExplorerProtoApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.size.width)
        out = Text(no_wrap=True, overflow="crop")
        if w >= 104:
            pairs = [
                ("f", "Work"),
                ("/", "Find"),
                ("p", "Pin"),
                ("^G", "Group"),
                ("[/]", "Grp"),
                ("↵", "Open"),
                ("Tab", "Pane"),
                ("d", "Drives"),
                ("1-3", "Opt"),
                ("?", "Keys"),
                ("q", "Quit"),
            ]
        else:
            pairs = [
                ("f", "Work"),
                ("/", "Find"),
                ("p", "Pin"),
                ("^G", "Grp"),
                ("↵", "Open"),
                ("Tab", "Pane"),
                ("q", "Quit"),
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


class ExplorerProtoApp(App[None]):
    """Interactive Round 3 Explorer prototype switching cleanly across Options 1, 2, and 3."""

    AUTO_FOCUS = "#folders"

    CSS = """
    Screen { background: $ground; color: $ink; }
    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #finder-row { height: 1; background: $panel; padding: 0 1; }
    #finder-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #finder-input:focus { background: $selected; border-left: heavy $accent; }
    #finder-badge { width: auto; height: 1; padding: 0 1; color: $source; }
    #workspace { height: 1fr; }
    #dock { width: 24; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #folders { width: 44%; height: 100%; background: $ground; border-right: tall $track; padding: 0 1; }
    #folders:focus { border-left: heavy $accent; }
    #miller-center { width: 34%; height: 100%; background: $ground; border-right: tall $track; padding: 0 1; }
    #miller-center:focus { border-left: heavy $accent; }
    #files { width: 1fr; height: 100%; background: $panel; padding: 0 1; }
    #files:focus { border-left: heavy $accent; }
    #event-log { height: 1; background: $panel; color: $ink; padding: 0 1; }
    #key-legend { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    .hidden { display: none; }
    """

    BINDINGS = [
        Binding("1", "set_option('1')", "Opt 1", show=False),
        Binding("2", "set_option('2')", "Opt 2", show=False),
        Binding("3", "set_option('3')", "Opt 3", show=False),
        Binding("slash", "toggle_finder", "Find"),
        Binding("escape", "clear_finder", "Clear", show=False),
        Binding("p", "pin_toggle", "Pin"),
        Binding("left_square_bracket", "prev_group", "Prev grp", show=False),
        Binding("right_square_bracket", "next_group", "Next grp", show=False),
        Binding("d", "cycle_anchor", "Drives", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, option: str = "1", scene: str = "browse", ready_file: str = "") -> None:
        super().__init__()
        self.option = option
        self.scene = scene
        self._ready_file = Path(ready_file) if ready_file else None
        self.pal = PALETTES["corgi"].tokens
        self.groups = ["Work", "Clients", "Repos"]
        self.active_group = "Work"
        self.active_anchor = "D:"
        self.folder_cursor = 5  # D:\Projects\EV_MOTOR_2026\calibration
        self.right_cursor = 0
        self.pins: dict[str, tuple[str, str]] = {
            r"D:\Projects\EV_MOTOR_2026": ("EV_MOTOR_2026", "Work"),
            r"D:\Projects\EV_MOTOR_2026\calibration": ("calibration", "Work"),
            r"D:\Projects\Releases_2026": ("Releases_2026", "Work"),
            r"D:\Projects\Clients": ("Clients", "Clients"),
            r"D:\Projects\Clients\Acme_Auto": ("Acme_Auto", "Clients"),
            r"D:\Projects\Internal_Tools\folio": ("folio", "Repos"),
            r"D:\Projects\Internal_Tools\s19_app": ("s19_app", "Repos"),
        }
        self.last_event = "Explorer ready · crawl folders on left, inspect files on right, press p to pin"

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

    def current_folder(self) -> MockFolder:
        return FOLDERS[max(0, min(self.folder_cursor, len(FOLDERS) - 1))]

    def group_for(self, path: str) -> str:
        rec = self.pins.get(path)
        return rec[1] if rec is not None else ""

    def pins_in_group(self, grp: str) -> list[tuple[str, str]]:
        return [(lbl, p) for p, (lbl, g) in self.pins.items() if g == grp]

    def compose(self) -> ComposeResult:
        yield Static(id="top-bar")
        with Horizontal(id="finder-row"):
            init_q = "torque" if self.scene == "finder" else ""
            yield Input(value=init_q, placeholder="/ Find folders & files under D:\\Projects… · Enter runs · Esc clears", id="finder-input")
            yield Static(id="finder-badge")
        with Horizontal(id="workspace"):
            yield ProtoDockPane(id="dock")
            yield ProtoFoldersPane(id="folders")
            yield ProtoMillerCenterPane(id="miller-center")
            yield ProtoFilesFinderPane(id="files")
        yield Static(id="event-log")
        yield ProtoKeyLegendBar(id="key-legend")

    def on_mount(self) -> None:
        self._apply_layout()
        self.call_after_refresh(self._after_mount)

    def _after_mount(self) -> None:
        self._apply_layout()
        target = "#files" if self.scene == "finder" else ("#miller-center" if self.option == "3" else "#folders")
        self.query_one(target).focus()
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")

    def on_resize(self, _event: Resize) -> None:
        self.call_after_refresh(self._apply_layout)

    def _apply_layout(self) -> None:
        w = max(40, self.size.width)
        narrow = w < 96
        dock = self.query_one("#dock", ProtoDockPane)
        folders = self.query_one("#folders", ProtoFoldersPane)
        miller = self.query_one("#miller-center", ProtoMillerCenterPane)
        files = self.query_one("#files", ProtoFilesFinderPane)

        if self.option == "1":
            dock.set_class(True, "hidden")
            miller.set_class(True, "hidden")
            folders.set_class(narrow and self.scene == "finder", "hidden")
            files.set_class(narrow and self.scene != "finder", "hidden")
            folders.styles.width = "100%" if narrow else "44%"
        elif self.option == "2":
            dock.set_class(narrow, "hidden")
            miller.set_class(True, "hidden")
            folders.set_class(narrow and self.scene == "finder", "hidden")
            files.set_class(narrow and self.scene != "finder", "hidden")
            folders.styles.width = "100%" if narrow else "38%"
        else:
            dock.set_class(True, "hidden")
            if self.scene == "finder":
                miller.set_class(True, "hidden")
                folders.set_class(narrow, "hidden")
                files.set_class(False, "hidden")
                folders.styles.width = "26%"
            else:
                folders.set_class(narrow, "hidden")
                miller.set_class(False, "hidden")
                files.set_class(narrow, "hidden")
                folders.styles.width = "23%"
                miller.styles.width = "100%" if narrow else "34%"

        pal = self.pal
        top = Text(no_wrap=True, overflow="crop")
        top.append("FOLIO ", style=f"bold {pal['accent']}")
        top.append(" WORKBENCH ", style=f"{pal['dim']} on {pal['panel']}")
        top.append(" ")
        top.append(" f EXPLORER ", style=f"bold {pal['ground']} on {pal['accent']}")
        opt_names = {"1": "OPT 1 · SPLIT", "2": "OPT 2 · 3-PANE CURATOR", "3": "OPT 3 · MILLER"}
        short_opts = {"1": "OPT 1", "2": "OPT 2", "3": "OPT 3"}
        right = (
            f"  {opt_names[self.option]} · Grp: {self.active_group.upper()}"
            if not narrow
            else f" {short_opts[self.option]} · {self.active_group}"
        )
        path_budget = max(12, w - len(top) - len(right) - 5)
        top.append(f"  {clip(self.current_folder().path, path_budget).rstrip()}", style=str(pal["ink"]))
        if len(top) + len(right) < w:
            top.append(" " * max(1, w - len(top) - len(right) - 2))
            top.append(right, style=str(pal["source"]))
        self.query_one("#top-bar", Static).update(top)

        inp = self.query_one("#finder-input", Input)
        inp.placeholder = (
            "/ Find folders & files under D:\\Projects… · Enter runs · Esc clears"
            if not narrow
            else "/ Find under Projects…"
        )

        badge = Text(no_wrap=True)
        if self.scene == "finder":
            badge.append(
                f"FIND: {len(FINDER_HITS)} hits · FOLDERS+FILES (Alt+F)" if not narrow else f"{len(FINDER_HITS)} hits · Alt+F",
                style=f"bold {pal['accent']}",
            )
        else:
            badge.append(
                "FIND ROOT: Projects · Alt+F scope · Alt+H hid" if not narrow else "ROOT: Projects · Alt+F",
                style=str(pal["dim"]),
            )
        self.query_one("#finder-badge", Static).update(badge)

        log_txt = Text(no_wrap=True, overflow="crop")
        log_txt.append(" l LOG · 09:20:00 i INFO · ", style=f"bold {pal['accent']}")
        log_txt.append(clip(self.last_event, max(16, w - 30)).rstrip(), style=str(pal["ink"]))
        self.query_one("#event-log", Static).update(log_txt)

        dock.refresh()
        folders.refresh()
        miller.refresh()
        files.refresh()
        self.query_one("#key-legend", ProtoKeyLegendBar).refresh()

    def move_folder(self, delta: int) -> None:
        self.folder_cursor = (self.folder_cursor + delta) % len(FOLDERS)
        self.right_cursor = 0
        self._apply_layout()

    def move_right(self, delta: int) -> None:
        pool = len(FINDER_HITS) if self.scene == "finder" else max(1, len(self.current_folder().files))
        self.right_cursor = (self.right_cursor + delta) % pool
        self._apply_layout()

    def action_set_option(self, opt: str) -> None:
        self.option = opt
        self._apply_layout()

    def action_toggle_finder(self) -> None:
        self.scene = "browse" if self.scene == "finder" else "finder"
        inp = self.query_one("#finder-input", Input)
        inp.value = "torque" if self.scene == "finder" else ""
        self._apply_layout()

    def action_clear_finder(self) -> None:
        self.scene = "browse"
        self.query_one("#finder-input", Input).value = ""
        self._apply_layout()

    def action_pin_toggle(self) -> None:
        path = FINDER_HITS[self.right_cursor].folder_path if self.scene == "finder" else self.current_folder().path
        name = path.rsplit("\\", 1)[-1]
        if path in self.pins:
            del self.pins[path]
            self.last_event = f"Unpinned {name}"
        else:
            self.pins[path] = (name, self.active_group)
            self.last_event = f"Pinned {name} in '{self.active_group}'"
        self._apply_layout()

    def action_prev_group(self) -> None:
        idx = self.groups.index(self.active_group)
        self.active_group = self.groups[(idx - 1) % len(self.groups)]
        self.last_event = f"Target group: {self.active_group}"
        self._apply_layout()

    def action_next_group(self) -> None:
        idx = self.groups.index(self.active_group)
        self.active_group = self.groups[(idx + 1) % len(self.groups)]
        self.last_event = f"Target group: {self.active_group}"
        self._apply_layout()

    def action_cycle_anchor(self) -> None:
        idx = ANCHORS.index(self.active_anchor)
        self.active_anchor = ANCHORS[(idx + 1) % len(ANCHORS)]
        self.last_event = f"Anchor root: {self.active_anchor}"
        self._apply_layout()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--option", default="1", choices=("1", "2", "3"))
    parser.add_argument("--scene", default="browse", choices=("browse", "finder"))
    parser.add_argument("--ready-file", default="")
    args = parser.parse_args()
    ExplorerProtoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
