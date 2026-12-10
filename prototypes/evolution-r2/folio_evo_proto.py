"""THROWAWAY: folio Round 2 prototype — Folder Grouping, Evolution & Recent Destinations (BL-01..03).

All 3 options keep the approved Variant B (Folio Rail) layout + Corgi palette and
simulate Month-6 scale (24 folders across Work, Clients, Repos, Archive + offline roots).

Run interactively:
    PYTHONPATH=src python prototypes/evolution-r2/folio_evo_proto.py --option 1
    (F1/F2/F3 switch Option 1/2/3 live; [ / ] cycles groups in Opt 1; Ctrl+O opens Hub; c Copy; q Quit)
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Resize
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

ROOT_SRC = Path(__file__).resolve().parents[2] / "src"
if str(ROOT_SRC) not in sys.path:
    sys.path.insert(0, str(ROOT_SRC))

from folio.models import clip, fmt_bytes  # noqa: E402
from folio.themes import PALETTES, render_bar  # noqa: E402


@dataclass(frozen=True)
class RootItem:
    label: str
    path: str
    group: str  # "Work" | "Clients" | "Repos" | "Archive"
    pinned: bool = False
    archived: bool = False
    offline: bool = False
    visits: int = 10
    last_used: str = "Today"
    default_target: str = ""


MONTH6_ROOTS: list[RootItem] = [
    RootItem("EV_MOTOR_2026", r"D:\Work\EV_MOTOR_2026", "Work", pinned=True, visits=48, last_used="Today 20:14", default_target=r"D:\Archive\Releases_2026"),
    RootItem("dyno_pack_q4", r"D:\Work\dyno_pack_q4", "Work", pinned=True, visits=31, last_used="Today 16:40"),
    RootItem("cal_baseline", r"D:\Work\cal_baseline", "Work", pinned=True, visits=19, last_used="Yesterday"),
    RootItem("usb_bench_log", r"E:\Bench\usb_bench_log", "Work", pinned=True, offline=True, visits=14, last_used="5 days ago"),
    RootItem("Client_Alpha", r"D:\Clients\Client_Alpha", "Clients", pinned=True, visits=37, last_used="Today 18:05", default_target=r"D:\Clients\Client_Alpha\Deliverables"),
    RootItem("Client_Beta", r"D:\Clients\Client_Beta", "Clients", pinned=True, visits=22, last_used="2 days ago"),
    RootItem("Proposals_2026", r"D:\Clients\Proposals_2026", "Clients", pinned=False, visits=16, last_used="3 days ago"),
    RootItem("folio", r"D:\Repos\folio", "Repos", pinned=True, visits=52, last_used="Today 20:55"),
    RootItem("s19_app", r"D:\Repos\s19_app", "Repos", pinned=True, visits=44, last_used="Today 19:20"),
    RootItem("traza", r"D:\Repos\traza", "Repos", pinned=False, visits=27, last_used="Yesterday"),
    RootItem("doc-extractor", r"D:\Repos\doc-extractor", "Repos", pinned=False, visits=18, last_used="4 days ago"),
    RootItem("EV_2025_RC1", r"D:\Archive\EV_2025_RC1", "Archive", archived=True, visits=9, last_used="Oct 2026"),
    RootItem("Client_Legacy", r"D:\Archive\Client_Legacy", "Archive", archived=True, visits=6, last_used="Sep 2026"),
    RootItem("Old_Lab_Data", r"F:\Old_Lab_Data", "Archive", archived=True, offline=True, visits=4, last_used="Aug 2026"),
]

GROUPS = ("Work", "Clients", "Repos", "Archive")

RECENT_DESTINATIONS: dict[str, list[tuple[str, str]]] = {
    "Work": [
        ("Releases_2026", r"D:\Archive\Releases_2026"),
        ("dyno_pack_q4", r"D:\Work\dyno_pack_q4\in"),
        ("Deliverables", r"D:\Clients\Client_Alpha\Deliverables"),
    ],
    "Clients": [
        ("Deliverables", r"D:\Clients\Client_Alpha\Deliverables"),
        ("Proposals_2026", r"D:\Clients\Proposals_2026"),
    ],
}

SAMPLE_FILES = [
    ("EV_MOTOR_2026", "Folder", 2_405_181_685, 0, True),
    ("calibration", "Folder", 400_556_032, 1, True),
    ("torque_map_v4.a2l", "A2L", 5_033_164, 2, False),
    ("measurements_q4.xlsx", "XLSX", 19_503_513, 2, False),
    ("Torque_review.docx", "DOCX", 1_363_148, 2, False),
    ("firmware", "Folder", 1_148_903_751, 1, True),
    ("ecu_image_v42.bin", "BIN", 33_554_432, 2, False),
    ("bootloader.s19", "S19", 2_516_582, 2, False),
    ("reports", "Folder", 671_088_640, 1, True),
    ("validation_2026.pdf", "PDF", 23_488_102, 2, False),
]


class FuzzyWorkspaceHubModal(ModalScreen[None]):
    """Ctrl+O Frecency-ranked fuzzy switcher across ALL groups, archived & offline roots."""

    AUTO_FOCUS = "#hub-query"
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("alt+a", "toggle_archive", "Archive"),
        Binding("alt+g", "filter_group", "Group"),
    ]

    def __init__(self, initial_query: str = "") -> None:
        super().__init__()
        self._query = initial_query
        self._show_archived = True

    def compose(self) -> ComposeResult:
        with Vertical(id="hub-dialog"):
            yield Static("WORKSPACE HUB · ALL GROUPS & FRECENCY (14 roots)", id="modal-title")
            yield Input(
                value=self._query,
                placeholder="Type to filter by name, path, or #group (e.g. #clients, #archive, offline)…",
                id="hub-query",
            )
            yield Static("", id="hub-chips")
            yield OptionList(id="hub-list")
            with Horizontal(id="modal-buttons"):
                yield Button("Enter  Open root", id="open-btn", variant="primary", compact=True)
                yield Button("Alt+A  Archive/Restore", id="arch-btn", compact=True)
                yield Button("Alt+G  Cycle #group", id="grp-btn", compact=True)
                yield Button("esc  Close", id="close-btn", compact=True)

    def on_mount(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        pal = PALETTES["corgi"].tokens
        q = self.query_one("#hub-query", Input).value.strip().casefold()
        chips = Text()
        for g in ("All", "Work", "Clients", "Repos", "Archive"):
            active = (q == f"#{g.casefold()}") or (g == "All" and not q.startswith("#"))
            if active:
                chips.append(f" #{g} ", style=f"bold {pal['ground']} on {pal['accent']}")
            else:
                chips.append(f" #{g} ", style=str(pal["dim"]))
        chips.append("   ·   sorted by frecency", style=str(pal["dim"]))
        self.query_one("#hub-chips", Static).update(chips)

        ol = self.query_one("#hub-list", OptionList)
        ol.clear_options()
        ranked = sorted(MONTH6_ROOTS, key=lambda r: (r.archived, -r.visits, r.label.casefold()))
        for r in ranked:
            if q.startswith("#"):
                grp_token = q[1:]
                if grp_token and grp_token not in r.group.casefold():
                    continue
            elif q:
                hay = f"{r.label} {r.path} {r.group} {'offline' if r.offline else ''} {'archived' if r.archived else ''}".casefold()
                if q not in hay:
                    continue
            badge = "! OFFLINE" if r.offline else ("ARCHIVED" if r.archived else f"★ {r.group:<7}" if r.pinned else f"· {r.group:<7}")
            line = f"{badge:<10}  {clip(r.label, 16)}  {clip(r.path, 26)}  {r.visits:>2}× · {r.last_used}"
            ol.add_option(Option(line, id=r.path))

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "hub-query":
            self._rebuild()

    def action_filter_group(self) -> None:
        inp = self.query_one("#hub-query", Input)
        order = ("", "#work", "#clients", "#repos", "#archive")
        cur = inp.value.strip().casefold()
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "#work"
        inp.value = nxt
        self._rebuild()

    def action_toggle_archive(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, _event: Button.Pressed) -> None:
        self.dismiss(None)


class RecentDestCopyModal(ModalScreen[None]):
    """Copy modal enhanced with BL-03 Remembered Recent Destinations per group."""

    AUTO_FOCUS = "#op-dest"
    BINDINGS = [Binding("escape", "close", "Cancel")]

    def compose(self) -> ComposeResult:
        pal = PALETTES["corgi"].tokens
        with Vertical(id="op-dialog"):
            yield Static("COPY · PRE-FLIGHT WITH RECENT DESTINATIONS (BL-03)", id="modal-title")
            yield Static("2 sources · 34.9 MB · 0 collisions · KEEP BOTH (default)", id="op-summary")
            with Horizontal(id="op-dest-row"):
                yield Static("Destination: ", id="op-dest-lbl")
                yield Input(value=r"D:\Archive\Releases_2026", id="op-dest")
            with Horizontal(id="op-rec-row"):
                yield Static("Recent dest: ", id="op-rec-lbl")
                for idx, (lbl, _p) in enumerate(RECENT_DESTINATIONS["Work"], start=1):
                    yield Button(f"Alt+{idx} {lbl}", id=f"rec-{idx}", compact=True)
            body = Text()
            body.append("01 · SOURCES (from EV_MOTOR_2026)\n", style=f"bold {pal['source']}")
            body.append("  ✓ ecu_image_v42.bin             32.0 MB\n")
            body.append("  ✓ Torque_review.docx             1.3 MB\n")
            body.append("\n02 · REMEMBERED WORKFLOW PAIR\n", style=f"bold {pal['source']}")
            body.append("  Work -> D:\\Archive\\Releases_2026  (used 9× last 30 days)\n", style=str(pal["accent"]))
            body.append("  Free space: 412.6 GB · 0 overwrites · 0 deletions\n", style=str(pal["ready"]))
            with VerticalScroll(id="op-scroll"):
                yield Static(body, id="op-body")
            with Horizontal(id="modal-buttons"):
                yield Button("Alt+C  Commit copy (2)", id="commit-btn", variant="primary", compact=True)
                yield Button("Alt+P  Policy: KEEP BOTH", id="pol-btn", compact=True)
                yield Button("esc  Cancel", id="cancel-btn", compact=True)

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, _event: Button.Pressed) -> None:
        self.dismiss(None)


class EvoDock(Static):
    """Left 24-col Quick-Access Dock rendered in 3 distinct Month-6 evolution patterns."""

    can_focus = True

    def render(self) -> Text:
        app: FolioEvoApp = self.app  # type: ignore[assignment]
        pal = PALETTES["corgi"].tokens
        w = max(18, self.size.width - 1)
        out = Text(no_wrap=True, overflow="crop")

        if app.option == "1":
            # OPTION 1: Workspace Group Switcher (`[` `]` cycles groups, [1]-[9] stay stable per group)
            grp = GROUPS[app.active_group_idx]
            grp_roots = [r for r in MONTH6_ROOTS if r.group == grp]
            out.append(f"◀ {grp.upper()} ({len(grp_roots)}) ▶\n", style=f"bold {pal['ground']} on {pal['accent']}")
            out.append("  [ / ] switch group\n\n", style=str(pal["dim"]))
            for idx, r in enumerate(grp_roots, start=1):
                active = idx == 1 and grp == "Work"
                if r.offline:
                    out.append(f"[{idx}] {clip(r.label, w - 7).rstrip()} !\n", style=str(pal["alert"]))
                else:
                    style = f"bold {pal['accent']} on {pal['selected']}" if active else str(pal["ink"])
                    out.append(f"[{idx}] {clip(r.label, w - 5).rstrip()}\n", style=style)
            out.append("\nOTHER GROUPS\n", style=f"bold {pal['dim']}")
            for g in GROUPS:
                if g != grp:
                    cnt = sum(1 for r in MONTH6_ROOTS if r.group == g)
                    out.append(f"  · {g:<9} ({cnt})\n", style=str(pal["dim"]))
            out.append("\nMARKED QUEUE (2)\n", style=f"bold {pal['accent']}")
            out.append(clip("  * ecu_image_v42.bin", w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(clip("  * Torque_review.docx", w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(clip("  33.3 MB · c Copy", w).rstrip(), style=str(pal["source"]))
            return out

        if app.option == "2":
            # OPTION 2: Collapsible Accordion Groups directly inside the Dock
            out.append("GROUPS · ^O Hub\n", style=f"bold {pal['dim']}")
            slot = 1
            for g in GROUPS:
                items = [r for r in MONTH6_ROOTS if r.group == g]
                expanded = g in app.expanded_groups
                chev = "▾" if expanded else "▸"
                out.append(f"{chev} {g.upper()} ({len(items)})\n", style=f"bold {pal['source'] if expanded else pal['dim']}")
                if expanded:
                    for r in items:
                        if r.offline:
                            out.append(f"  [{slot}] {clip(r.label, w - 9).rstrip()} !\n", style=str(pal["alert"]))
                        else:
                            active = r.label == "EV_MOTOR_2026"
                            st = f"bold {pal['accent']} on {pal['selected']}" if active else str(pal["ink"])
                            out.append(f"  [{slot}] {clip(r.label, w - 7).rstrip()}\n", style=st)
                        slot += 1
            out.append("\nMARKED QUEUE (2)\n", style=f"bold {pal['accent']}")
            out.append(clip("  * ecu_image_v42.bin", w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(clip("  * Torque_review.docx", w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(clip("  33.3 MB · c Copy", w).rstrip(), style=str(pal["source"]))
            return out

        # OPTION 3: Flat Hot-List + Quick Target Pair + All Groups inside Ctrl+O Hub
        out.append("TOP PINS [1]-[5]\n", style=f"bold {pal['dim']}")
        top_pins = [r for r in MONTH6_ROOTS if r.pinned and not r.archived][:5]
        for idx, r in enumerate(top_pins, start=1):
            active = idx == 1
            if r.offline:
                out.append(f"[{idx}] {clip(r.label, w - 7).rstrip()} !\n", style=str(pal["alert"]))
            else:
                st = f"bold {pal['accent']} on {pal['selected']}" if active else str(pal["ink"])
                out.append(f"[{idx}] {clip(r.label, w - 5).rstrip()}\n", style=st)
        out.append("  ^O all 14 (+4 grps)\n", style=str(pal["source"]))

        out.append("\nQUICK TARGET (BL-03)\n", style=f"bold {pal['dim']}")
        out.append("  → Releases_2026\n", style=f"bold {pal['ready']}")
        out.append("    used 9× · c Copy\n", style=str(pal["dim"]))

        out.append("\nMARKED QUEUE (2)\n", style=f"bold {pal['accent']}")
        out.append(clip("  * ecu_image_v42.bin", w).rstrip() + "\n", style=str(pal["ink"]))
        out.append(clip("  * Torque_review.docx", w).rstrip() + "\n", style=str(pal["ink"]))
        out.append(clip("  33.3 MB · y Path", w).rstrip(), style=str(pal["source"]))
        return out


class EvoTree(Static):
    can_focus = True

    def render(self) -> Text:
        pal = PALETTES["corgi"].tokens
        w = max(24, self.size.width)
        out = Text(no_wrap=True, overflow="crop")
        narrow = w < 48
        hdr_right = f"{'SIZE':>9}" if narrow else f"{'SCALE':<8}  {'TYPE':<6}  {'SIZE':>9}"
        hdr_left = "  NAME · o NAME A-Z"
        out.append(hdr_left, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_left) - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        max_sz = max(sz for _, _, sz, _, _ in SAMPLE_FILES)
        for idx, (name, ftype, sz, depth, is_dir) in enumerate(SAMPLE_FILES):
            sel = idx == 1
            marked = name in {"ecu_image_v42.bin", "Torque_review.docx"}
            ptr = "▸ " if sel else "  "
            mk = "* " if marked else "  "
            exp = "▾ " if is_dir else "  "
            prefix = ptr + mk + ("  " * depth) + exp
            nw = max(8, w - len(prefix) - len(hdr_right) - 2)
            row = Text(no_wrap=True, overflow="crop")
            row.append(prefix, style=str(pal["accent"] if sel else pal["dim"]))
            row.append(clip(name, nw))
            row.append("  ")
            if narrow:
                row.append(f"{fmt_bytes(sz):>9}", style=str(pal["source"]))
            else:
                row.append_text(render_bar(sz, max_sz, "block", 8, str(pal["accent"] if sel else pal["source"]), str(pal["track"])))
                row.append(f"  {clip(ftype, 6)}  {fmt_bytes(sz):>9}")
            if sel:
                row.stylize(f"bold {pal['accent']} on {pal['selected']}")
            out.append_text(row)
            if idx < len(SAMPLE_FILES) - 1:
                out.append("\n")
        return out


class EvoInspector(Static):
    can_focus = True

    def render(self) -> Text:
        app: FolioEvoApp = self.app  # type: ignore[assignment]
        pal = PALETTES["corgi"].tokens
        w = max(24, self.size.width - 2)
        out = Text()
        out.append("calibration\n", style=f"bold {pal['ink']}")
        out.append("Folder · 382.0 MB · Today 20:14\n", style=str(pal["source"]))
        out.append(clip(r"D:\Work\EV_MOTOR_2026\calibration", w).rstrip() + "\n", style=str(pal["dim"]))
        out.append("\n")
        for row in ([("e", "Open    "), ("x", "Explorer"), ("y", "CopyPath")], [("c", "Copy    "), ("m", "Move    "), ("!", "Shell   ")]):
            for k, lbl in row:
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        out.append("─" * min(w, 56) + "\n", style=str(pal["track"]))
        out.append("FORMAT PROFILE · 1,284 files · b BLOCK\n", style=f"bold {pal['dim']}")
        for lbl, cnt in (("Office / PDF", 412), ("A2L / Source", 308), ("CSV / Data", 296), ("Other", 268)):
            out.append(clip(lbl, max(8, w - 20)) + " ")
            out.append_text(render_bar(cnt, 412, "block", 10, str(pal["source"]), str(pal["track"])))
            out.append(f" {cnt:>6,}\n", style=str(pal["ink"]))
        out.append("\nEVOLUTION CONTEXT (Month 6)\n", style=f"bold {pal['dim']}")
        out.append("  Group    Work (4 roots · 1 offline)\n", style=str(pal["ink"]))
        out.append("  Target   → Releases_2026 (9× recent)\n", style=str(pal["ready"]))
        out.append(f"  Pattern  Option {app.option} · F1/F2/F3 switch\n", style=str(pal["dim"]))
        return out


class FolioEvoApp(App[None]):
    AUTO_FOCUS = "#tree"
    CSS = """
    Screen { background: $ground; color: $ink; }
    ModalScreen { align: center middle; background: rgba(0, 0, 0, 0.76); }
    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #filter-row { height: 1; background: $panel; padding: 0 1; }
    #filter-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; }
    #workspace { height: 1fr; }
    #dock { width: 24; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #tree { width: 1fr; height: 100%; background: $ground; padding: 0 1; }
    #tree:focus { border-left: heavy $accent; }
    #inspector { width: 38%; height: 100%; background: $panel; border-left: tall $track; padding: 0 1; }
    #inspector:focus { border-left: heavy $accent; }
    #status-line { height: 1; background: $panel; color: $dim; padding: 0 1; }
    Footer { height: 1; background: $elevated; color: $ink; }
    Footer > .footer--key { background: $accent; color: $ground; text-style: bold; }

    #hub-dialog, #op-dialog { width: 92; max-width: 94%; height: 24; max-height: 92%; padding: 1 2; background: $panel; border: heavy $accent; }
    #modal-title { text-style: bold; color: $accent; height: 1; margin-bottom: 1; }
    #op-summary { color: $source; text-style: bold; height: 1; margin-bottom: 1; }
    #hub-query, #op-dest { height: 1; border: none; padding: 0 1; background: $ground; color: $ink; margin-bottom: 1; }
    #hub-query:focus, #op-dest:focus { background: $selected; border-left: heavy $accent; }
    #hub-chips { height: 1; margin-bottom: 1; }
    #hub-list { height: 1fr; background: $ground; border: tall $track; margin-bottom: 1; }
    #hub-list:focus { border: tall $accent; }
    #op-dest-row, #op-rec-row { height: 1; margin-bottom: 1; }
    #op-dest-lbl, #op-rec-lbl { width: 13; color: $dim; }
    #op-dest { width: 1fr; margin-bottom: 0; }
    #op-rec-row Button { margin-right: 1; }
    #op-scroll { height: 1fr; border-top: tall $track; border-bottom: tall $track; margin-bottom: 1; }
    #modal-buttons { height: 1; }
    #modal-buttons Button { margin-right: 2; }
    Button { border: none; background: $elevated; color: $ink; }
    Button.-primary { background: $track; color: $ink; }
    Button:focus, Button.-primary:focus { background: $accent; color: $ground; text-style: bold; }
    .hidden { display: none; }
    """
    BINDINGS = [
        Binding("f1", "opt('1')", "Opt 1", show=False),
        Binding("f2", "opt('2')", "Opt 2", show=False),
        Binding("f3", "opt('3')", "Opt 3", show=False),
        Binding("left_square_bracket", "prev_group", "Prev grp", show=False),
        Binding("right_square_bracket", "next_group", "Next grp", show=False),
        Binding("ctrl+o", "open_hub", "Hub"),
        Binding("slash", "focus_filter", "Filter"),
        Binding("c", "open_copy", "Copy"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, option: str = "1", scene: str = "dock", ready_file: str = "") -> None:
        super().__init__()
        self.option = option
        self.scene = scene
        self.ready_file = Path(ready_file) if ready_file else None
        self.active_group_idx = 0
        self.expanded_groups = {"Work", "Repos"}
        p = PALETTES["corgi"]
        t = p.tokens
        self.register_theme(Theme(
            name=p.name, primary=t["accent"], secondary=t["source"], warning=t["warn"],
            error=t["alert"], success=t["ready"], accent=t["accent"], foreground=t["ink"],
            background=t["ground"], surface=t["panel"], panel=t["panel"], boost=t["selected"],
            dark=p.dark, variables=dict(t),
        ))
        self.theme = "corgi"

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def compose(self) -> ComposeResult:
        yield Static(id="top-bar")
        with Horizontal(id="filter-row"):
            yield Input(placeholder="/ filter files · Ctrl+F content · Ctrl+O all 14 roots", id="filter-input")
            yield Static(id="filter-badge")
        with Horizontal(id="workspace"):
            yield EvoDock(id="dock")
            yield EvoTree(id="tree")
            yield EvoInspector(id="inspector")
        yield Static(id="status-line")
        yield Footer()

    def on_mount(self) -> None:
        self._sync()
        if self.scene == "hub":
            self.push_screen(FuzzyWorkspaceHubModal(initial_query=""))
        elif self.scene == "hub_filtered":
            self.push_screen(FuzzyWorkspaceHubModal(initial_query="#clients"))
        elif self.scene == "copy_recent":
            self.push_screen(RecentDestCopyModal())
        self.call_after_refresh(self._after_ready)

    def _after_ready(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.query_one("#tree", EvoTree).focus()
        self._sync()
        if self.ready_file is not None:
            self.ready_file.parent.mkdir(parents=True, exist_ok=True)
            self.ready_file.write_text("ready", encoding="utf-8")

    def on_resize(self, _e: Resize) -> None:
        self.call_after_refresh(self._sync)

    def _sync(self) -> None:
        pal = PALETTES["corgi"].tokens
        w = self.size.width
        show_dock = w >= 106
        show_insp = w >= 100
        self.query_one("#dock", EvoDock).set_class(not show_dock, "hidden")
        self.query_one("#inspector", EvoInspector).set_class(not show_insp, "hidden")

        opt_names = {"1": "Opt 1 · Group Switcher [ ]", "2": "Opt 2 · Accordion Groups", "3": "Opt 3 · Flat Hot-List + ^O Hub"}
        top = Text(no_wrap=True, overflow="crop")
        top.append("FOLIO  ", style=f"bold {pal['accent']}")
        top.append(r"D:\Work\EV_MOTOR_2026\calibration", style=str(pal["ink"]))
        right = f"  {opt_names[self.option]} · 2 marked"
        if len(top) + len(right) < w:
            top.append(" " * max(1, w - len(top) - len(right) - 2))
            top.append(right, style=str(pal["source"]))
        self.query_one("#top-bar", Static).update(top)

        self.query_one("#filter-badge", Static).update(Text("NAME FILTER · ^F Content", style=str(pal["dim"])))
        st = Text()
        st.append("l LOG · ", style=f"bold {pal['accent']}")
        st.append("Month-6 scale: 14 roots · 4 groups · 2 offline (! badge) · 3 archived", style=str(pal["ink"]))
        self.query_one("#status-line", Static).update(st)
        self.query_one("#dock", EvoDock).refresh()
        self.query_one("#tree", EvoTree).refresh()
        self.query_one("#inspector", EvoInspector).refresh()

    def action_opt(self, opt: str) -> None:
        self.option = opt
        self._sync()

    def action_prev_group(self) -> None:
        self.active_group_idx = (self.active_group_idx - 1) % len(GROUPS)
        self._sync()

    def action_next_group(self) -> None:
        self.active_group_idx = (self.active_group_idx + 1) % len(GROUPS)
        self._sync()

    def action_open_hub(self) -> None:
        self.push_screen(FuzzyWorkspaceHubModal())

    def action_focus_filter(self) -> None:
        self.query_one("#filter-input", Input).focus()

    def action_open_copy(self) -> None:
        self.push_screen(RecentDestCopyModal())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--option", default="1", choices=("1", "2", "3"))
    ap.add_argument("--scene", default="dock", choices=("dock", "hub", "hub_filtered", "copy_recent"))
    ap.add_argument("--ready-file", default="")
    args = ap.parse_args()
    FolioEvoApp(option=args.option, scene=args.scene, ready_file=args.ready_file).run()


if __name__ == "__main__":
    main()
