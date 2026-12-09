"""THROWAWAY: Survey Atlas prototype; metadata-only scans, real path clipboard, no file mutations."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from clipboard import ClipboardError, set_clipboard_text
from metadata_scanner import DirectoryMetadata, MetadataScanner, ScanFinished, ScanUpdate
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Provider
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Resize
from textual.fuzzy import Matcher
from textual.message import Message
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, Footer, Input, OptionList, RichLog, Select, Static
from textual.widgets.option_list import Option
from themes import PALETTES
from usage import UsageSnapshot, UsageStorageError, ViewerHistory, default_history_path
from visualizations import BAR_FORMS, data_bar, sparkline

TOKENS = PALETTES["atlas"].tokens

SIZES = ((160, 40), (90, 30), (190, 50), (200, 45), (80, 24))
STATES = ("survey", "search", "file", "operation")
BASE_STOPWORDS = frozenset({
    "about", "after", "all", "and", "are", "but", "can", "for", "from", "has",
    "have", "into", "its", "not", "our", "out", "that", "the", "their", "then",
    "there", "these", "this", "through", "under", "use", "used", "was", "were",
    "when", "where", "which", "while", "with", "within", "you", "your",
})


@dataclass
class Node:
    uid: str
    name: str
    kind: str = "folder"
    files: int | None = 0
    size: int | None = 0
    hits: int | None = 0
    state: str = "fresh"
    scanned: str = "14:32"
    filetype: str = ""
    evidence: list[tuple[str, str]] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)
    opens: int = 0
    open_time: str = "0m"
    last_opened: str = "Never"
    modified: str = "Unknown"
    created: str = "Unknown"
    path: str = ""
    head: list[str] = field(default_factory=list)
    tail: list[str] = field(default_factory=list)
    corpus: str = ""
    topics: list[str] = field(default_factory=list)
    index_note: str = "Not indexed"
    source: str = "synthetic"
    direct_files: int = 0
    direct_bytes: int = 0
    scan_generation: int = 0
    has_complete: bool = False
    issue: str = ""
    usage_days: list[tuple[str, int]] = field(default_factory=list)
    usage_months: list[tuple[str, int]] = field(default_factory=list)


class MetadataUpdate(Message):
    def __init__(self, update: ScanUpdate) -> None:
        self.update = update
        super().__init__()


def mb(value: float) -> int:
    return int(value * 1024 * 1024)


def fixture(extreme: bool = False) -> Node:
    root = Node(
        "root",
        "EV_MOTOR_2026",
        files=4235,
        size=mb(2298),
        hits=75,
        scanned="14:32",
        children=[
            Node(
                "calibration",
                "calibration",
                files=1284,
                size=mb(382),
                hits=38,
                children=[
                    Node(
                        "a2l",
                        "calibration.a2l",
                        "file",
                        1,
                        mb(4.8),
                        18,
                        filetype="A2L · UTF-8",
                        evidence=[
                            ("line 1284", "MAP_ENGINE_TORQUE = calibration_torque_limit;"),
                            ("line 2091", "/* torque request: validated on bench B */"),
                        ],
                    ),
                    Node(
                        "docx",
                        "Torque review.docx",
                        "file",
                        1,
                        mb(1.3),
                        3,
                        filetype="Word · document.xml",
                        evidence=[
                            ("§ Calibration / paragraph 14", "The torque envelope remains conservative above 8200 rpm."),
                            ("§ Open items / paragraph 4", "Recheck torque derivation against the winter dataset."),
                        ],
                    ),
                    Node(
                        "xlsx",
                        "measurements.xlsx",
                        "file",
                        1,
                        mb(18.6),
                        12,
                        filetype="Excel · 6 sheets",
                        evidence=[
                            ("TorqueMap!D42", "torque_limit, 187.4, N·m, verified"),
                            ("Bench-03!F118", "measured_torque, 181.9, N·m"),
                        ],
                    ),
                    Node("csv", "old_calculations.csv", "file", 1, mb(2.1), 5, filetype="CSV · windows-1252"),
                ],
            ),
            Node(
                "firmware",
                "firmware",
                files=2100,
                size=mb(1100),
                hits=24,
                state="stale",
                scanned="13:47",
                children=[
                    Node(
                        "bin",
                        "image.bin",
                        "file",
                        1,
                        mb(32),
                        8,
                        filetype="Binary · mixed strings",
                        evidence=[
                            ("UTF-16LE · 0x001A40", "t.o.r.q.u.e._.l.i.m.i.t"),
                            ("ASCII · 0x004F10", "TORQUE_CAL_V3"),
                        ],
                    ),
                    Node("s19", "bootloader.s19", "file", 1, mb(2.4), 4, filetype="Motorola S-record · ASCII"),
                    Node("hex", "firmware.hex", "file", 1, mb(6.2), 6, filetype="Intel HEX · ASCII"),
                    Node(
                        "pptx",
                        "release_notes.pptx",
                        "file",
                        1,
                        mb(8.7),
                        6,
                        filetype="PowerPoint · 14 slides",
                        evidence=[("slide 8", "Torque calibration and bootloader compatibility")],
                    ),
                ],
            ),
            Node(
                "reports",
                "reports",
                files=486,
                size=mb(640),
                hits=9,
                children=[
                    Node(
                        "pdf",
                        "validation.pdf",
                        "file",
                        1,
                        mb(22.4),
                        9,
                        filetype="PDF · embedded text",
                        evidence=[
                            ("page 17", "Torque step response passed the acceptance band."),
                            ("page 31", "See torque calibration record in Appendix C."),
                        ],
                    ),
                    Node(
                        "encrypted",
                        "encrypted.pdf",
                        "file",
                        1,
                        mb(4.1),
                        None,
                        "encrypted",
                        filetype="PDF · encrypted",
                    ),
                ],
            ),
            Node(
                "incoming",
                "incoming",
                files=316,
                size=mb(90),
                hits=4,
                state="partial",
                scanned="scanning now",
                children=[
                    Node("notation", "interface.cfdx", "file", 1, mb(0.4), 2, filetype="CFDX · text detected"),
                    Node("xml", "project.xml", "file", 1, mb(0.8), 2, filetype="XML · UTF-8"),
                ],
            ),
            Node("archive", "archive", files=None, size=None, hits=None, state="offline", scanned="last seen Monday"),
            Node("restricted", "restricted", files=None, size=None, hits=None, state="denied", scanned="access denied"),
        ],
    )
    if extreme:
        root.children.insert(
            1,
            Node(
                "long",
                "validation_results_with_an_exceptionally_long_folder_name_2026_07_31",
                files=999999,
                size=mb(987654),
                hits=12345,
                state="partial",
                children=[
                    Node(
                        "longfile",
                        "torque_calibration_result_with_a_name_that_refuses_to_fit_any_reasonable_terminal.xml",
                        "file",
                        1,
                        mb(1234),
                        999,
                        filetype="XML · long path",
                    ),
                    Node("badxml", "corrupt-notation.xml", "file", 1, mb(3), None, "denied", filetype="XML · parse failed"),
                ],
            ),
        )
    enrich_fixture(root)
    return root


def enrich_fixture(root: Node) -> None:
    usage = {
        "root": (46, "6h 12m", "Today 14:28"),
        "calibration": (34, "2h 18m", "Today 14:18"),
        "a2l": (27, "46m", "Today 14:12"),
        "docx": (19, "1h 04m", "Today 13:47"),
        "xlsx": (31, "58m", "Today 14:21"),
        "csv": (4, "7m", "Monday 16:08"),
        "firmware": (22, "1h 31m", "Today 14:06"),
        "bin": (14, "38m", "Today 14:06"),
        "s19": (7, "12m", "Tuesday 10:14"),
        "hex": (11, "21m", "Tuesday 10:19"),
        "pptx": (8, "19m", "Wednesday 15:44"),
        "reports": (16, "52m", "Today 11:52"),
        "pdf": (23, "1h 12m", "Today 11:52"),
        "encrypted": (1, "<1m", "28 Jul 09:20"),
        "archive": (0, "0m", "Never"),
        "restricted": (0, "0m", "Never"),
        "incoming": (9, "14m", "Today 14:29"),
        "notation": (2, "3m", "Today 14:29"),
        "xml": (5, "8m", "Today 14:25"),
        "long": (88, "4h 06m", "31 Jul 18:02"),
        "longfile": (64, "2h 41m", "31 Jul 18:02"),
    }
    previews = {
        "a2l": (
            ["/begin PROJECT EV_Motor \"2026 calibration\"", "/begin HEADER", "  VERSION \"1.7.1\""],
            ["  /end CHARACTERISTIC", "/end MODULE", "/end PROJECT"],
        ),
        "docx": (
            ["Torque calibration review", "EV_MOTOR_2026 · Revision C", "Owner: Validation engineering"],
            ["Open item: repeat the winter bench run", "Approver: M. Torres", "Next review: 04 Aug 2026"],
        ),
        "xlsx": (
            ["TorqueMap | rpm | requested | limit", "Bench-03 | 8200 | 181.9 | 187.4", "Units | N·m"],
            ["Bench-03!F118 | measured_torque | 181.9", "Checks!B22 | winter_run | PENDING", "Summary | result | REVIEW"],
        ),
        "csv": (
            ["timestamp,rpm,torque_limit,result", "2026-07-28T10:14,8200,187.4,pass", "2026-07-28T10:15,8400,186.1,pass"],
            ["2026-07-28T11:58,10200,171.2,review", "2026-07-28T11:59,10400,169.8,review", "rows=18420; status=legacy"],
        ),
        "bin": (
            ["000000  4D 5A 90 00 03 00 00 00  MZ......", "000010  54 4F 52 51 55 45 5F 43  TORQUE_C", "000020  41 4C 5F 56 33 00 02 1A 40  AL_V3..."],
            ["1FFFE0  54 4F 52 51 55 45 5F 4C  TORQUE_L", "1FFFF0  49 4D 49 54 00 43 53 55  LIMIT.CSU", "1FFFF8  4D 3A 37 41 39 32 46 30  M:7A92F0"],
        ),
        "s19": (
            ["S00600004844521B", "S1130000544F525155455F43414C5F5633A2", "S1130010001A40004F10000000000000B8"],
            ["S105FFF0001A40C2", "S107FFF44353554D29", "S9030000FC"],
        ),
        "hex": (
            [":020000040000FA", ":10000000544F525155455F43414C5F5633009C", ":10001000001A40004F10000000000000000056"],
            [":10FFF000544F525155455F4C494D49540043A1", ":020000040001F9", ":00000001FF"],
        ),
        "pptx": (
            ["Slide 1 · EV motor release candidate", "Slide 2 · Calibration scope", "Slide 3 · Bench configuration"],
            ["Slide 12 · Known limitations", "Slide 13 · Winter validation actions", "Slide 14 · Approval and next steps"],
        ),
        "pdf": (
            ["EV MOTOR VALIDATION REPORT", "Document VLD-2026-041 · Revision B", "Test window: 21–28 July 2026"],
            ["Appendix C · Torque calibration record", "Limitation: winter dataset pending", "End of report · page 42"],
        ),
        "notation": (
            ["<cfdx version=\"2.1\">", "  <interface name=\"TorqueControl\">", "    <signal name=\"torque_limit\" unit=\"Nm\"/>"],
            ["    <signal name=\"checksum\" offset=\"0x1A40\"/>", "  </interface>", "</cfdx>"],
        ),
        "xml": (
            ["<?xml version=\"1.0\" encoding=\"UTF-8\"?>", "<project id=\"EV_MOTOR_2026\">", "  <module name=\"torque-control\"/>"],
            ["  <validation ref=\"VLD-2026-041\"/>", "  <status>review</status>", "</project>"],
        ),
    }
    topics = {
        "root": ["torque calibration", "firmware release", "validation"],
        "calibration": ["torque limits", "bench validation", "measurement maps"],
        "firmware": ["bootloader", "calibration strings", "checksums"],
        "reports": ["acceptance", "open items", "winter validation"],
        "incoming": ["interfaces", "project structure", "signal metadata"],
        "a2l": ["measurement maps", "torque limits", "memory layout"],
        "docx": ["torque envelope", "open items", "winter validation"],
        "xlsx": ["bench measurements", "acceptance limits", "winter dataset"],
        "bin": ["torque calibration", "bootloader", "checksums"],
        "s19": ["S-record", "bootloader", "memory segments"],
        "hex": ["Intel HEX", "firmware image", "extended addresses"],
        "pptx": ["release readiness", "compatibility", "approval"],
        "pdf": ["acceptance band", "test evidence", "limitations"],
        "notation": ["signal interface", "memory offsets", "checksums"],
        "xml": ["project modules", "validation links", "release status"],
    }
    corpora = {
        "a2l": "torque torque torque torque limit limit limit calibration calibration calibration map map rpm rpm bench memory characteristic measurement torque_limit",
        "docx": "torque torque torque envelope envelope calibration calibration limit limit validation validation bench winter winter open review approval rpm",
        "xlsx": "torque torque torque measured measured measurement measurement calibration limit limit bench bench rpm rpm winter dataset acceptance verified",
        "csv": "timestamp rpm rpm torque torque limit limit legacy result review pass measurement calibration",
        "bin": "torque torque torque torque torque limit limit limit calibration calibration calibration bootloader bootloader firmware checksum checksum encoder current speed safety TORQUE_CAL_V3",
        "s19": "srecord srecord bootloader bootloader firmware firmware torque calibration segment address checksum",
        "hex": "intel intel hex hex firmware firmware torque calibration address address checksum bootloader",
        "pptx": "release release torque torque calibration calibration bootloader compatibility compatibility approval validation limitations",
        "pdf": "torque torque torque validation validation acceptance acceptance calibration calibration evidence report report limit winter appendix",
        "notation": "interface interface signal signal torque torque limit checksum checksum cfdx offset unit",
        "xml": "project project module module torque validation validation release status xml",
        "ppt": "release torque calibration compatibility approval",
    }
    notes = {
        "calibration": "1,201/1,264 supported · 20 pending",
        "firmware": "1,934/2,036 supported · ~stale",
        "reports": "472/486 extracted · 1 encrypted",
        "bin": "2,146 strings · ASCII + UTF-16LE",
        "a2l": "UTF-8 · 48,210 lines · parsed",
        "docx": "182 paragraphs · 2 headings · parsed",
        "xlsx": "6 sheets · 18,420 rows · parsed",
        "pdf": "42 pages · embedded text · parsed",
        "s19": "Motorola S-record · records not decoded",
        "hex": "Intel HEX · records not decoded",
        "pptx": "14 slides · speaker notes excluded",
        "encrypted": "0 pages searched · password required",
    }
    usage_series = {
        "a2l": ([3, 4, 2, 5, 6, 1, 2], [2, 4, 5, 3, 6, 7]),
        "xlsx": ([2, 4, 1, 5, 3, 2, 4], [3, 4, 6, 5, 7, 6]),
        "bin": ([1, 0, 3, 2, 0, 1, 2], [1, 2, 2, 3, 2, 4]),
        "docx": ([2, 1, 3, 2, 1, 0, 2], [1, 3, 4, 4, 3, 4]),
        "pdf": ([3, 2, 4, 1, 3, 2, 1], [2, 4, 3, 5, 4, 5]),
    }
    day_labels = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    month_labels = ("Jun", "Jul", "Aug", "Sep", "Oct", "Nov")

    def walk(node: Node, parent_path: str) -> None:
        node.path = parent_path + "\\" + node.name
        node.opens, node.open_time, node.last_opened = usage.get(
            node.uid, (2 if node.kind == "file" else 6, "4m", "Not recorded")
        )
        if node.uid in usage_series:
            days, months = usage_series[node.uid]
            node.usage_days = list(zip(day_labels, days))
            node.usage_months = list(zip(month_labels, months))
        node.modified = "Today 13:47" if node.uid not in {"archive", "restricted"} else "Unavailable"
        node.created = "03 Feb 2026" if node.uid not in {"archive", "restricted"} else "Unavailable"
        node.head, node.tail = previews.get(node.uid, ([], []))
        node.topics = topics.get(node.uid, [])
        node.corpus = corpora.get(node.uid, " ".join([node.name, node.filetype, *(text for _, text in node.evidence)]))
        node.index_note = notes.get(node.uid, "Metadata known · content analysis pending")
        for child in node.children:
            walk(child, node.path)

    walk(root, "D:\\Projects")


def node_corpus(node: Node) -> str:
    if node.kind == "file":
        return node.corpus
    return " ".join(node_corpus(child) for child in node.children)


def frequent_terms(node: Node, project_stopwords: set[str]) -> list[tuple[str, int]]:
    blocked = BASE_STOPWORDS | project_stopwords
    words = re.findall(r"[a-z][a-z0-9]{2,}", node_corpus(node).casefold())
    return Counter(word for word in words if word not in blocked).most_common(6)


def section_heading(title: str, width: int, color: str, track: str) -> Text:
    heading = Text(f" {title} ", style=f"bold {color}")
    heading.append("─" * max(2, width - len(title) - 4), style=track)
    return heading


def fmt_count(value: int | None, state: str) -> str:
    if value is None:
        return "—"
    number = f"{value:,}"
    if state == "stale":
        return f"~{number}"
    if state == "partial":
        return f"{number}+"
    if state in {"offline", "denied"}:
        return "—"
    return number


def fmt_size(value: int | None, state: str) -> str:
    if value is None or state in {"offline", "denied"}:
        return "—"
    if value >= 1024**3:
        number = f"{value / 1024**3:.2f} GB"
    else:
        number = f"{value / 1024**2:.1f} MB"
    if state == "stale":
        return f"~{number}"
    if state == "partial":
        return f"{number}+"
    return number


def metadata_time(value: float | None) -> str:
    if value is None:
        return "Unavailable"
    try:
        return datetime.fromtimestamp(value).strftime("%d %b %Y %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return "Unavailable"


def clip(value: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(value) <= width:
        return value.ljust(width)
    if width == 1:
        return "…"
    left = max(1, (width - 1) // 2)
    right = max(1, width - 1 - left)
    return f"{value[:left]}…{value[-right:]}"


class SurveyTree(Static):
    can_focus = True
    ORDER_MODES = ("hits_desc", "name_asc", "name_desc", "hits_asc")
    ORDER_LABELS = {
        "hits_desc": "HITS ↓",
        "hits_asc": "HITS ↑",
        "name_asc": "NAME A–Z",
        "name_desc": "NAME Z–A",
    }
    BINDINGS = [
        Binding("enter", "detail", "Open"),
        Binding("space", "mark", "Mark"),
        Binding("y", "copy_path", "Path"),
        Binding("c", "copy", "Copy"),
        Binding("m", "move", "Move", show=False),
        Binding("o", "order", "Order"),
        Binding("v", "mode", "Measure", show=False),
        Binding("f", "refine", "Refine query", show=False),
        Binding("s", "stopwords", "Stopwords", show=False),
        Binding("up", "previous", "Up", show=False),
        Binding("k", "previous", "Up", show=False),
        Binding("down", "next", "Down", show=False),
        Binding("j", "next", "Down", show=False),
        Binding("left", "collapse", "Collapse", show=False),
        Binding("right", "expand", "Expand", show=False),
        Binding("g", "first", "Top", show=False),
        Binding("end", "last", "Bottom", show=False),
    ]

    def __init__(self, root: Node | None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.root = root
        self.rows: list[tuple[Node, int, int]] = []
        self.cursor = 0
        self._row_offset = 0
        self.marked: set[str] = set()
        self.expanded = {"root", "calibration", "firmware", "reports"}
        self.parents: dict[str, str | None] = {}
        self.sort_mode = "name_asc"

    def on_mount(self) -> None:
        self.rebuild()

    def reset(self, root: Node | None) -> None:
        self.root = root
        self.marked.clear()
        self.expanded = {"root", "calibration", "firmware", "reports"}
        self.sort_mode = "name_asc"
        self.cursor = 0
        self._row_offset = 0
        self.rebuild()
        self.cursor = next(
            (index for index, (node, depth, _) in enumerate(self.rows)
             if depth == 1 and node.state not in {"offline", "denied", "encrypted"}),
            min(self.cursor, max(0, len(self.rows) - 1)),
        )

    def rebuild(self, preserve: bool = False) -> None:
        selected_uid = self.current.uid if preserve and self.current is not None else None
        self.rows = []
        self.parents = {self.root.uid: None} if self.root is not None else {}
        if self.root is not None:
            def walk(node: Node, depth: int, maximum: int) -> None:
                self.rows.append((node, depth, maximum))
                if node.uid not in self.expanded:
                    return
                included = self.ordered_children([n for n in node.children if self.include_node(n)])
                values = [max(0, self.value(n)) for n in included]
                child_max = max(values, default=1)
                for child in included:
                    self.parents[child.uid] = node.uid
                    walk(child, depth + 1, child_max)
            walk(self.root, 0, max(1, self.value(self.root)))
        self.cursor = min(self.cursor, max(0, len(self.rows) - 1))
        if selected_uid is not None:
            self.cursor = next(
                (index for index, (node, _, _) in enumerate(self.rows) if node.uid == selected_uid),
                self.cursor,
            )
        self.refresh()

    def ordered_children(self, nodes: list[Node]) -> list[Node]:
        by_name = sorted(nodes, key=lambda node: (node.name.casefold(), node.name, node.uid))
        if self.sort_mode == "name_asc":
            return by_name
        if self.sort_mode == "name_desc":
            return sorted(by_name, key=lambda node: node.name.casefold(), reverse=True)
        descending = self.sort_mode == "hits_desc"
        return sorted(
            by_name,
            key=lambda node: (
                -(node.hits if node.hits is not None else -1)
                if descending
                else node.hits if node.hits is not None else float("inf")
            ),
        )

    def cycle_order(self) -> None:
        if self.root is None:
            return
        modes = ("name_asc", "name_desc") if self.root.source == "filesystem" else self.ORDER_MODES
        index = modes.index(self.sort_mode) if self.sort_mode in modes else -1
        self.sort_mode = modes[(index + 1) % len(modes)]
        self.rebuild(preserve=True)
        self.refresh()
        self.app.refresh_chrome()
        ties = " · hit ties A–Z" if self.root.source == "synthetic" else ""
        self.app.notify(f"Order: {self.ORDER_LABELS[self.sort_mode]} · siblings only{ties}", markup=False)

    def include_node(self, node: Node) -> bool:
        if not self.app.query_active:
            return True
        return bool(node.hits) or node.uid == "root"

    def value(self, node: Node) -> int:
        if self.app.mode == "files":
            return node.files or 0
        if self.app.mode == "matches":
            return node.hits or 0
        return node.size or 0

    @property
    def current(self) -> Node | None:
        if not self.rows:
            return None
        return self.rows[self.cursor][0]

    def move(self, delta: int) -> None:
        if self.rows:
            self.cursor = max(0, min(len(self.rows) - 1, self.cursor + delta))
            self.refresh()
            self.app.refresh_detail()
            self.app.prioritize_selection()

    def action_previous(self) -> None:
        self.move(-1)

    def action_next(self) -> None:
        self.move(1)

    def action_first(self) -> None:
        self.cursor = 0
        self.refresh()
        self.app.refresh_detail()
        self.app.prioritize_selection()

    def action_last(self) -> None:
        self.cursor = max(0, len(self.rows) - 1)
        self.refresh()
        self.app.refresh_detail()
        self.app.prioritize_selection()

    def action_collapse(self) -> None:
        node = self.current
        if node is None:
            return
        if node.uid in self.expanded:
            self.expanded.remove(node.uid)
        else:
            parent = self.parents.get(node.uid)
            if parent:
                self.cursor = next((i for i, row in enumerate(self.rows) if row[0].uid == parent), self.cursor)
        self.rebuild()
        self.app.refresh_detail()

    def action_expand(self) -> None:
        node = self.current
        if node and node.children:
            self.expanded.add(node.uid)
            self.rebuild()
            self.app.prioritize_selection()

    def action_mark(self) -> None:
        node = self.current
        if node and node.kind == "folder" or node and node.kind == "file":
            if node.uid in self.marked:
                self.marked.remove(node.uid)
            else:
                self.marked.add(node.uid)
            self.refresh()
            self.app.refresh_chrome()

    def action_copy_path(self) -> None:
        self.app.copy_path()

    def action_copy(self) -> None:
        self.app.open_operation("COPY")

    def action_move(self) -> None:
        self.app.open_operation("MOVE")

    def action_order(self) -> None:
        self.cycle_order()

    def action_mode(self) -> None:
        self.app.cycle_mode()

    def action_refine(self) -> None:
        self.app.refine_query()

    def action_stopwords(self) -> None:
        self.app.action_stopwords()

    def action_detail(self) -> None:
        self.app.show_detail()

    def bar(self, value: int, maximum: int, selected: bool) -> Text:
        return data_bar(
            value,
            maximum,
            self.app.bar_form,
            10,
            self.app.palette["accent"] if selected else self.app.palette["source"],
            self.app.palette["track"],
        )

    def render(self) -> Text:
        output = Text()
        width = max(20, self.size.width)
        compact = self.app.size.width < 128
        if self.root is None:
            output.append("  NO PROJECTS\n\n", style=f"bold {self.app.palette['ink']}")
            output.append("  Press a to add a folder.\n", style=self.app.palette["dim"])
            output.append("  Ctrl+O opens the project switcher.", style=self.app.palette["dim"])
            return output
        if not self.rows:
            output.append("  NO MATCHES IN CURRENT SCOPE\n\n", style=f"bold {self.app.palette['warn']}")
            output.append("  Esc clears the active query.", style=self.app.palette["dim"])
            return output
        query = self.app.query_active
        measure = "HITS" if query else self.app.mode.upper()
        if compact:
            metrics = f"{measure:>11}  {'OPENS':>6}"
        else:
            metrics = f"│{'MAP·LOCAL':<10}│  {'FILES':>9}  {'BYTES':>11}  {'OPENS':>6}"
            if query:
                metrics += f"  {'HITS':>7}"
        title = "  SURVEY / NESTED SCOPE"
        order_label = f"o {self.ORDER_LABELS[self.sort_mode]}"
        if len(title) + len(order_label) + len(metrics) + 4 > width:
            title = "  SURVEY"
        heading = Text(title, style=f"bold {self.app.palette['dim']}")
        heading.append(" · ")
        heading.append(order_label, style=f"bold {self.app.palette['accent']}")
        heading.append(" " * max(1, width - len(heading) - len(metrics)))
        heading.append(metrics, style=f"bold {self.app.palette['dim']}")
        output.append_text(heading)
        output.append("\n")
        visible_height = max(1, self.size.height - 1)
        if self.cursor < self._row_offset:
            self._row_offset = self.cursor
        if self.cursor >= self._row_offset + visible_height:
            self._row_offset = self.cursor - visible_height + 1
        self._row_offset = min(self._row_offset, max(0, len(self.rows) - visible_height))
        for index in range(self._row_offset, min(len(self.rows), self._row_offset + visible_height)):
            node, depth, maximum = self.rows[index]
            selected = index == self.cursor
            prefix = "> " if selected else "  "
            prefix += "* " if node.uid in self.marked else "  "
            disclosure = "▾" if node.children and node.uid in self.expanded else "▸" if node.children else " "
            left = prefix + disclosure + " " + "  " * depth
            error = " !" if node.issue or node.state in {"offline", "denied", "encrypted"} else ""
            if node.source == "synthetic":
                opens = f"{node.opens:,}"
            elif node.kind == "file":
                opens = f"{self.app.viewer_history.count(node.path):,}"
            else:
                opens = "—"
            if compact:
                value = fmt_count(node.hits, node.state) if query else (
                    fmt_count(node.files, node.state) if self.app.mode == "files" else fmt_size(node.size, node.state)
                )
                name_width = max(4, width - len(left) - len(metrics) - len(error) - 2)
                line = Text(left + clip(node.name, name_width) + "  ")
                line.append(f"{value:>11}  {opens:>6}", style=self.app.palette["source"])
            else:
                reserve = len(metrics)
                name_width = max(4, width - len(left) - reserve - 2)
                name_cell = clip(node.name, name_width)
                if error:
                    name_cell = clip(node.name, name_width - 2) + error
                line = Text(left + name_cell + "  ")
                line.append("│", style=self.app.palette["track"])
                line.append_text(self.bar(self.value(node), maximum, selected and self.has_focus))
                line.append("│", style=self.app.palette["track"])
                line.append("  ")
                line.append(f"{fmt_count(node.files, node.state):>9}  {fmt_size(node.size, node.state):>11}")
                line.append(f"  {opens:>6}", style=self.app.palette["source"])
                if query:
                    line.append(f"  {fmt_count(node.hits, node.state):>7}", style=self.app.palette["accent"])
            if compact:
                line.append(error, style=self.app.palette["alert"])
            if selected:
                line.stylize(f"bold {self.app.palette['accent']} on {self.app.palette['selected']}" if self.has_focus else f"bold on {self.app.palette['selected']}")
            elif node.issue or node.state in {"offline", "denied", "encrypted"}:
                line.stylize(self.app.palette["alert"])
            elif node.state in {"stale", "partial"}:
                line.stylize(self.app.palette["dim"])
            output.append_text(line)
            output.append("\n")
        return output


class DetailView(VerticalScroll):
    can_focus = True
    BINDINGS = [
        Binding("y", "copy_path", "Copy path"),
        Binding("c", "copy", "Copy"),
        Binding("m", "move", "Move"),
        Binding("v", "mode", "Measure", show=False),
        Binding("f", "refine", "Refine query"),
        Binding("s", "stopwords", "Stopwords"),
    ]

    def compose(self) -> ComposeResult:
        yield Static(id="detail-content")

    def on_mount(self) -> None:
        self.update_content()

    def update_content(self) -> None:
        self.query_one("#detail-content", Static).update(self.render())

    def action_copy_path(self) -> None:
        self.app.copy_path()

    def action_copy(self) -> None:
        self.app.open_operation("COPY")

    def action_move(self) -> None:
        self.app.open_operation("MOVE")

    def action_mode(self) -> None:
        self.app.cycle_mode()

    def action_refine(self) -> None:
        self.app.refine_query()

    def action_stopwords(self) -> None:
        self.app.action_stopwords()

    def render(self) -> Text:
        node = self.app.selected_node
        if node is None:
            return Text("  Select a project item to inspect it.", style=self.app.palette["dim"])
        width = max(24, self.size.width - 2)
        out = Text()
        out.append(f" {clip(node.name, width - 2).rstrip()}\n", style=f"bold {self.app.palette['ink']}")
        out.append(f" {node.filetype or node.kind.upper()} · {node.state.upper()}\n", style=self.app.palette["source"])
        out.append(f" {clip(node.path, width - 2).rstrip()}\n", style=self.app.palette["dim"])

        def field(label: str, value: str, color: str = self.app.palette["ink"]) -> None:
            out.append(f" {label:<13}", style=self.app.palette["dim"])
            out.append(f"{clip(value, max(4, width - 15)).rstrip()}\n", style=color)

        if node.source == "filesystem":
            out.append("\n")
            out.append_text(section_heading("SOURCE IDENTITY", width, self.app.palette["source"], self.app.palette["track"]))
            out.append("\n")
            field("Modified", node.modified)
            field("Created", node.created)
            field("Kind", node.filetype or node.kind.upper())
            if node.kind == "folder":
                field("Direct files", f"{node.direct_files:,}")
                field("Direct bytes", f"{node.direct_bytes:,} B")
                field("Subtree files", fmt_count(node.files, node.state))
                field("Subtree bytes", f"{node.size or 0:,} B · {fmt_size(node.size, node.state)}")
            else:
                field("Bytes", "Unavailable" if node.size is None else f"{node.size:,} B")
                snapshot = self.app.viewer_snapshot(node)
                history = self.app.viewer_history
                out.append("\n")
                out.append_text(section_heading("VIEWER ACTIVITY · h PRIVACY", width, self.app.palette["source"], self.app.palette["track"]))
                out.append("\n")
                field("Opens", f"{snapshot.total:,}× · internal viewer")
                field("Last opened", snapshot.last_opened.strftime("%d %b %Y %H:%M:%S") if snapshot.last_opened else "Never in visible history")
                if history.storage_error:
                    storage = "ERROR · memory only; store untouched"
                elif history.persistence_enabled:
                    storage = "ON · saved and restored locally"
                elif history.store_exists:
                    storage = "OFF · saved data retained"
                else:
                    storage = "OFF · memory only"
                field("Storage", storage)
                period = "DAYS" if self.app.usage_period == "days" else "MONTHS"
                unit = "day" if period == "DAYS" else "month"
                out.append("\n")
                out.append_text(section_heading(f"OPENS · {period} · u {'MONTHS' if period == 'DAYS' else 'DAYS'}", width, self.app.palette["source"], self.app.palette["track"]))
                out.append("\n")
                field("Window", snapshot.window)
                if snapshot.total:
                    labels = [label for label, _ in snapshot.series]
                    values = [value for _, value in snapshot.series]
                    field("Shown", f"{snapshot.shown} of {snapshot.total} visible opens")
                    out.append_text(sparkline(values, labels, self.app.palette["accent"], self.app.palette["dim"]))
                    out.append("\n")
                    out.append(f" Scale 0–{max(values)} opens/{unit} · visible events\n", style=self.app.palette["dim"])
                else:
                    empty = "No visible opens · saved history is off." if history.store_exists and not history.persistence_enabled else "No opens in visible history."
                    out.append(f" {empty}\n", style=self.app.palette["dim"])
                    out.append(" Enter opens · selection alone does not count.\n", style=self.app.palette["dim"])
                out.append(" Internal launches only · not Windows last-access time\n", style=self.app.palette["dim"])
            out.append("\n")
            out.append_text(section_heading("SURVEY / CONTENT", width, self.app.palette["accent"], self.app.palette["track"]))
            out.append("\n")
            field("Survey state", f"{node.state.upper()} · {node.scanned}")
            field("Extraction", "Not run · metadata only")
            out.append(" No file content was read; derived topics and search hits are unavailable.\n", style=self.app.palette["dim"])
            if node.issue:
                out.append("\n")
                out.append_text(section_heading("ATTENTION", width, self.app.palette["warn"], self.app.palette["track"]))
                out.append("\n")
                out.append(f" ! {clip(node.issue, width - 4).rstrip()}\n", style=self.app.palette["alert"])
            return out

        out.append("\n")
        out.append_text(section_heading("VIEWER ACTIVITY", width, self.app.palette["source"], self.app.palette["track"]))
        out.append("\n")
        field("Opens", f"{node.opens:,}× · {node.open_time} in viewer")
        field("Last opened", node.last_opened)
        if node.state in {"offline", "denied", "encrypted"}:
            out.append("\n")
            out.append_text(section_heading("ATTENTION", width, self.app.palette["warn"], self.app.palette["track"]))
            out.append("\n")
            message = {
                "offline": "! Root unavailable · cached identity only",
                "denied": "! Access denied · no content inferred",
                "encrypted": "! Password required · 0 pages searched",
            }[node.state]
            out.append(f" {message}\n", style=self.app.palette["alert"] if node.state != "offline" else self.app.palette["warn"])
            return out

        if node.kind == "folder":
            out.append("\n")
            out.append_text(section_heading("SOURCE IDENTITY", width, self.app.palette["source"], self.app.palette["track"]))
            out.append("\n")
            field("Modified", node.modified)
            field("Created", node.created)
            field("File system", "NTFS · local folder")
            out.append("\n")
            out.append_text(section_heading(f"FORMAT PROFILE · b {self.app.bar_form.upper()}", width, self.app.palette["source"], self.app.palette["track"]))
            out.append("\n")
            profiles = {
                "root": [("Source / firmware", 2100), ("Office / PDF", 902), ("Data / maps", 994), ("Other", 239)],
                "calibration": [("A2L / source", 308), ("Office / PDF", 412), ("CSV / measurements", 296), ("Other", 268)],
                "firmware": [("BIN / HEX / S19", 1472), ("Configuration", 308), ("Release notes", 164), ("Other", 156)],
                "reports": [("PDF", 302), ("Word", 96), ("PowerPoint", 61), ("Other", 27)],
                "incoming": [("XML / CFDX", 182), ("CSV", 76), ("Other", 58)],
            }
            profile = profiles.get(node.uid, [])
            if profile:
                maximum = max(count for _, count in profile)
                label_width = max(8, width - 23)
                for label, count in profile:
                    out.append(" " + clip(label, label_width) + " ")
                    out.append_text(data_bar(count, maximum, self.app.bar_form, 12, self.app.palette["source"], self.app.palette["track"]))
                    out.append(f" {count:>8,}\n")
                out.append(f" Scale 0–{maximum:,} files · one shared panel scale\n", style=self.app.palette["dim"])
            else:
                out.append(" Suffix profile pending · no totals inferred\n", style=self.app.palette["dim"])
            out.append("\n")
            out.append_text(section_heading("CONTENT COVERAGE", width, self.app.palette["accent"], self.app.palette["track"]))
            out.append("\n")
            field("Extraction", node.index_note)
            field("Survey state", f"{node.state.upper()} · {node.scanned}")
            out.append(" Survey coverage is independent of content coverage.\n", style=self.app.palette["dim"])
            if self.size.height >= 25:
                out.append("\n")
                out.append_text(section_heading("RECENT CHANGES", width, self.app.palette["source"], self.app.palette["track"]))
                out.append("\n")
                out.append(" 14:21  measurements.xlsx  modified\n", style=self.app.palette["ink"])
                out.append(" 13:47  Torque review.docx  viewed\n", style=self.app.palette["ink"])
                out.append(" 13:42  old_calculations.csv  indexed\n", style=self.app.palette["ink"])
        else:
            out.append("\n")
            out.append_text(section_heading("SOURCE IDENTITY", width, self.app.palette["source"], self.app.palette["track"]))
            out.append("\n")
            field("Modified", node.modified)
            field("Created", node.created)
            field("Attributes", "Archive · read/write")
            out.append("\n")
            out.append_text(section_heading("CONTENT INDEX", width, self.app.palette["accent"], self.app.palette["track"]))
            out.append("\n")
            field("Coverage", node.index_note)
            field("Index state", node.state.upper())
            series = node.usage_days if self.app.usage_period == "days" else node.usage_months
            if series:
                period = "DAYS" if self.app.usage_period == "days" else "MONTHS"
                unit = "day" if self.app.usage_period == "days" else "month"
                labels = [label for label, _ in series]
                values = [value for _, value in series]
                out.append("\n")
                out.append_text(section_heading(f"OPENS · {period} · u {'MONTHS' if period == 'DAYS' else 'DAYS'}", width, self.app.palette["source"], self.app.palette["track"]))
                out.append("\n")
                field("Window", "Last 7 days" if period == "DAYS" else "Last 6 months")
                field("Shown", f"{sum(values)} of {node.opens} total opens")
                out.append_text(sparkline(values, labels, self.app.palette["accent"], self.app.palette["dim"]))
                out.append("\n")
                out.append(f" Scale 0–{max(values)} opens/{unit} · synthetic viewer events\n", style=self.app.palette["dim"])
                out.append(" Internal launches only · not Windows last-access time\n", style=self.app.palette["dim"])
            if node.uid == "bin":
                out.append("\n")
                out.append_text(section_heading("MATCH EVIDENCE", width, self.app.palette["accent"], self.app.palette["track"]))
                out.append("\n")
                out.append(" 001A40  74 00 6F 00 72 00 71 00  t.o.r.q.\n", style=self.app.palette["source"])
                out.append(" 001A48  75 00 65 00 5F 00 6C 00  u.e._.l.\n", style=self.app.palette["source"])
                out.append(" 001A50  69 00 6D 00 69 00 74 00  i.m.i.t.\n", style=self.app.palette["source"])
            elif node.evidence:
                out.append("\n")
                out.append_text(section_heading("MATCH EVIDENCE", width, self.app.palette["accent"], self.app.palette["track"]))
                out.append("\n")
            if node.evidence:
                for source, excerpt in node.evidence[:3]:
                    out.append(f" ↳ {source}\n", style=self.app.palette["source"])
                    out.append(f" {clip(excerpt, width - 2).rstrip()}\n")
            elif self.app.query_active:
                out.append(" No extracted match evidence in this fixture.\n", style=self.app.palette["dim"])
        return out


class ContextView(Static):
    can_focus = True
    BINDINGS = [
        Binding("f", "refine", "Refine query"),
        Binding("s", "stopwords", "Stopwords"),
    ]

    def action_refine(self) -> None:
        self.app.refine_query()

    def action_stopwords(self) -> None:
        self.app.action_stopwords()

    def sections(self, node: Node) -> list[tuple[str, str, list[tuple[str, str]]]]:
        if node.source == "filesystem":
            direct = f"{node.direct_files:,} files · {node.direct_bytes:,} B" if node.kind == "folder" else "Unavailable" if node.size is None else f"{node.size:,} B"
            return [
                ("SOURCE · METADATA", self.app.palette["source"], [
                    (f"Name    {node.name}", self.app.palette["ink"]),
                    (f"Size    {direct}", self.app.palette["ink"]),
                    (f"State   {node.state} · {node.scanned}", self.app.palette["dim"]),
                    ("Content not read", self.app.palette["dim"]),
                ]),
                ("DERIVED · NOT RUN", self.app.palette["derived"], [
                    ("Topics  unavailable", self.app.palette["ink"]),
                    ("Terms   unavailable", self.app.palette["ink"]),
                    ("Hits    unavailable", self.app.palette["ink"]),
                    ("Method  extraction not run", self.app.palette["dim"]),
                ]),
                ("ACTIONS · LOCAL", self.app.palette["accent"], [
                    ("o Order name A–Z / Z–A", self.app.palette["accent"]),
                    ("r Rescan current folder", self.app.palette["ink"]),
                    ("a Open another folder", self.app.palette["ink"]),
                    ("l Open event log", self.app.palette["dim"]),
                ]),
            ]
        compact = self.size.width < 130
        very_compact = self.size.width < 100
        terms = frequent_terms(node, self.app.custom_stopwords)
        term_text = "  ".join(f"{word} {count}" for word, count in terms[:2 if compact else 4]) or "No terms after filtering"
        topic_text = " · ".join(node.topics[:1] if compact else node.topics) or "Topics await extracted content"
        suggestion = self.app.next_refinement(node)
        blocked = node.state in {"offline", "denied", "encrypted"}
        stopwords = f"{len(BASE_STOPWORDS)}+{len(self.app.custom_stopwords)} project [s]" if compact else f"{len(BASE_STOPWORDS)} common + {len(self.app.custom_stopwords)} project  [s edit]"
        if very_compact:
            derived = [
                ("Topics", self.app.palette["dim"]),
                ("  content not read" if blocked else f"  {topic_text}", self.app.palette["ink"]),
                ("Terms " + ("unavailable" if blocked else f"{terms[0][0]} {terms[0][1]}" if terms else "none"), self.app.palette["ink"]),
                (f"Stop {len(BASE_STOPWORDS)}+{len(self.app.custom_stopwords)} project [s]", self.app.palette["dim"]),
            ]
        else:
            derived = [
                ("Topics  " + ("Unavailable · not read" if blocked else topic_text), self.app.palette["ink"]),
                ("Terms   " + ("Unavailable" if blocked else term_text), self.app.palette["ink"]),
                (f"Stop    {stopwords}", self.app.palette["dim"]),
                ("Method  lexical counts · no AI inference", self.app.palette["dim"]),
            ]
        if node.kind == "file":
            derived.append((f"f Add   {suggestion or 'no new term'}" + ("" if compact else " · Enter runs query"), self.app.palette["accent"]))
            return [
                ("HEAD · SOURCE", self.app.palette["source"], [(line, self.app.palette["ink"]) for line in node.head[:5]] or [("No head preview", self.app.palette["dim"])]),
                ("TAIL · SOURCE", self.app.palette["source"], [(line, self.app.palette["ink"]) for line in node.tail[:5]] or [("No tail preview", self.app.palette["dim"])]),
                ("DERIVED · SYNTHETIC", self.app.palette["derived"], derived),
            ]
        return [
            (
                "SCOPE · SOURCE",
                self.app.palette["source"],
                [
                    (f"Branch  {node.name}", self.app.palette["ink"]),
                    ("Index   92% · 20 pending" if very_compact else f"Index   {node.index_note}", self.app.palette["ink"]),
                    (f"State   {node.state} · {node.scanned}", self.app.palette["dim"]),
                    ("Survey ≠ content coverage", self.app.palette["dim"]),
                ],
            ),
            ("DERIVED · SYNTHETIC", self.app.palette["derived"], derived),
            (
                "SEARCH LENSES · ACTION",
                self.app.palette["accent"],
                [
                    (f"f Add   {suggestion or 'no new term'}", self.app.palette["accent"]),
                    ((node.topics[0].replace(" ", "-") if node.topics else "unclassified") if very_compact else "Try     topic:" + (node.topics[0].replace(" ", "-") if node.topics else "unclassified"), self.app.palette["ink"]),
                    (("ext:a2l torque" if very_compact else "Try     " + ("ext:a2l torque" if compact else "ext:a2l torque  ·  type:office rpm")), self.app.palette["ink"]),
                    ("Scope project/branch" if very_compact else "Scope   " + ("project / branch / marked" if compact else "project / branch / marked above"), self.app.palette["dim"]),
                ],
            ),
        ]

    def render(self) -> Text:
        node = self.app.selected_node
        if node is None:
            return Text("")
        width = max(30, self.size.width - 2)
        separator = " │ "
        column_width = max(8, (width - 2 * len(separator)) // 3)
        sections = self.sections(node)
        rows: list[list[tuple[str, str]]] = []
        for title, color, entries in sections:
            rows.append([(title, f"bold {color}"), *entries])
        out = Text(" ")
        for row_index in range(max(len(row) for row in rows)):
            for column_index, row in enumerate(rows):
                value, style = row[row_index] if row_index < len(row) else ("", self.app.palette["ink"])
                out.append(clip(value, column_width), style=style)
                if column_index < 2:
                    out.append(separator, style=self.app.palette["track"])
            if row_index < max(len(row) for row in rows) - 1:
                out.append("\n ")
        return out


class EventLog(Vertical):
    LEVELS = {
        "information": ("i", "INFO"),
        "warning": ("!", "WARN"),
        "error": ("×", "ERROR"),
    }
    MAX_ENTRIES = 200

    def __init__(self) -> None:
        super().__init__(id="event-log")
        self.latest = Static(" l LOG · No events", id="event-latest")
        self.history = RichLog(id="event-history", min_width=20, wrap=True, markup=False)
        self.entries: list[tuple[str, str, str]] = []
        self.total_events = 0

    def compose(self) -> ComposeResult:
        yield self.latest
        yield self.history

    def clear(self) -> None:
        self.entries.clear()
        self.total_events = 0
        self.history.clear()
        self.latest.update(Text(" l LOG · No events", style=self.app.palette["dim"]))

    def write_entry(self, moment: str, severity: str, message: str) -> None:
        mark, label = self.LEVELS.get(severity, self.LEVELS["information"])
        color = self.app.palette["warn" if severity == "warning" else "alert" if severity == "error" else "accent"]
        entry = Text(f"{moment}  {mark} {label:<5} · ", style=f"bold {color}")
        entry.append(message, style=self.app.palette["ink"])
        self.history.write(entry)

    def show_latest(self) -> None:
        if not self.entries:
            self.latest.update(Text(" l LOG · No events", style=self.app.palette["dim"]))
            return
        moment, severity, message = self.entries[-1]
        mark, label = self.LEVELS.get(severity, self.LEVELS["information"])
        color = self.app.palette["warn" if severity == "warning" else "alert" if severity == "error" else "accent"]
        discarded = self.total_events - len(self.entries)
        prefix = f" l LOG{' +'+str(discarded)+' old' if discarded else ''} · {moment} {mark} {label} · "
        latest = Text(prefix, style=f"bold {color}")
        latest.append(message, style=self.app.palette["ink"])
        self.latest.update(latest)

    def retheme(self) -> None:
        self.history.clear()
        for moment, severity, message in self.entries:
            self.write_entry(moment, severity, message)
        self.show_latest()

    def record(self, message: str, severity: str = "information", timestamp: str | None = None) -> None:
        moment = timestamp or datetime.now().strftime("%H:%M:%S")
        self.entries.append((moment, severity, message))
        self.total_events += 1
        if len(self.entries) > self.MAX_ENTRIES:
            self.entries.pop(0)
            self.retheme()
        else:
            self.write_entry(moment, severity, message)
        self.show_latest()


class StopwordScreen(ModalScreen[None]):
    AUTO_FOCUS = "#new-stopword"
    BINDINGS = [Binding("escape", "close", "Close")]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="stopword-dialog"):
            yield Static("PROJECT STOPWORDS / DERIVED TERMS", id="dialog-title")
            yield Static(
                "Type a word and Enter to add it. Tab to the list; Enter removes a word.\n"
                f"{len(BASE_STOPWORDS)} common stopwords stay enabled. Changes affect this prototype session.",
                id="stopword-help",
            )
            yield Input(placeholder="Add a project stopword…", id="new-stopword")
            yield OptionList(id="stopword-list")
            yield Button("esc  Close", id="close")

    def on_mount(self) -> None:
        self.rebuild_words()

    def rebuild_words(self) -> None:
        options = self.query_one("#stopword-list", OptionList)
        options.clear_options()
        for word in sorted(self.app.custom_stopwords):
            options.add_option(Option(f"{word}  ·  Enter removes", id=f"word:{word}"))
        if options.option_count:
            options.highlighted = 0

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "new-stopword":
            return
        word = event.value.strip().casefold()
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", word):
            self.app.notify("Not added: use 2–32 letters, numbers, _ or -", markup=False)
            return
        self.app.custom_stopwords.add(word)
        event.input.value = ""
        self.rebuild_words()
        self.app.refresh_detail()
        self.app.notify(f"Stopword added: {word} · terms recalculated", markup=False)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if not event.option.id or not event.option.id.startswith("word:"):
            return
        word = event.option.id.removeprefix("word:")
        self.app.custom_stopwords.discard(word)
        self.rebuild_words()
        self.app.refresh_detail()
        self.query_one("#new-stopword", Input).focus()
        self.app.notify(f"Stopword removed: {word} · terms recalculated", markup=False)

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self) -> None:
        self.action_close()


class OperationScreen(ModalScreen[None]):
    AUTO_FOCUS = "#commit"
    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("c", "commit", "Simulate")]

    def __init__(self, verb: str, nodes: list[Node]) -> None:
        super().__init__()
        self.verb = verb
        self.nodes = nodes

    def compose(self) -> ComposeResult:
        total = sum(node.size or 0 for node in self.nodes)
        has_collision = any(node.uid == "docx" for node in self.nodes)
        plan = Text()
        plan.append_text(section_heading("01 · SOURCES", 96, self.app.palette["source"], self.app.palette["track"]))
        plan.append("\n")
        for node in self.nodes:
            recursive = " · recursive folder" if node.kind == "folder" else ""
            plan.append(" ✓ ", style=self.app.palette["ready"])
            plan.append(f"{node.name}{recursive}\n")
            plan.append(f"   {node.path}  ·  {fmt_size(node.size, node.state)}\n", style=self.app.palette["dim"])
        plan.append("\n")
        plan.append_text(section_heading("02 · DESTINATION", 96, self.app.palette["source"], self.app.palette["track"]))
        plan.append("\n D:\\Projects\\Archive\\2026\n")
        plan.append(" Existing folder · free space revalidated before commit\n", style=self.app.palette["dim"])
        plan.append("\n")
        plan.append_text(section_heading("03 · COLLISION POLICY", 96, self.app.palette["warn"], self.app.palette["track"]))
        plan.append("\n")
        if has_collision:
            plan.append(" ! ", style=self.app.palette["warn"])
            plan.append("Torque review.docx already exists\n")
            plan.append("   KEEP BOTH (default)  →  Torque review - copy.docx\n", style=self.app.palette["warn"])
            plan.append("   No source or destination file is overwritten.\n", style=self.app.palette["dim"])
        else:
            plan.append(" ✓ No collisions in this synthetic preflight\n", style=self.app.palette["ready"])
        plan.append("\n")
        plan.append_text(section_heading("04 · SAFETY / PREFLIGHT", 96, self.app.palette["ready"], self.app.palette["track"]))
        plan.append("\n")
        plan.append(f" ✓ {len(self.nodes)} sources readable  ·  {fmt_size(total, 'fresh')} planned\n", style=self.app.palette["ready"])
        plan.append(" ✓ 0 overwrites  ·  0 permanent deletions\n", style=self.app.palette["ready"])
        plan.append(" ↻ Recheck source identity, collisions, and free space before commit.\n", style=self.app.palette["ink"])

        with Vertical(id="dialog", classes="operation-dialog"):
            yield Static(f"{self.verb} / REVIEW OPERATION PLAN", id="dialog-title")
            yield Static(
                f"{len(self.nodes)} sources  ·  {fmt_size(total, 'fresh')}  ·  "
                f"{'1 collision → keep both' if has_collision else '0 collisions'}  ·  0 overwrites",
                id="operation-summary",
            )
            with VerticalScroll(id="operation-scroll"):
                yield Static(plan, id="operation-body")
            yield Static("PREVIEW ONLY · the simulation writes no files.", id="prototype-note")
            with Horizontal(id="dialog-buttons"):
                yield Button(f"c  Simulate {self.verb.lower()} {len(self.nodes)}", id="commit", variant="primary")
                yield Button("esc  Cancel", id="cancel")

    def action_commit(self) -> None:
        receipt = Text()
        receipt.append("PREVIEW COMPLETE · 0 FILES CHANGED\n\n", style=f"bold {self.app.palette['ready']}")
        receipt.append(f"Simulated: {self.verb} {len(self.nodes)} sources.\n", style=self.app.palette["ink"])
        receipt.append("No copy, move, rename, overwrite, or deletion was performed.\n\n", style=self.app.palette["ink"])
        receipt.append("Production next step\n", style=f"bold {self.app.palette['accent']}")
        receipt.append("Revalidate every source and destination, then request final confirmation.")
        self.query_one("#operation-body", Static).update(receipt)
        self.query_one("#prototype-note", Static).update("Outcome: preview complete · nothing written · Esc closes")
        self.query_one("#commit", Button).disabled = True

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "commit":
            self.action_commit()
        else:
            self.action_cancel()


class ClearHistoryScreen(ModalScreen[bool]):
    AUTO_FOCUS = "#cancel-clear"
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, project_name: str, project_path: str) -> None:
        super().__init__()
        self.project_name = project_name
        self.project_path = project_path

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="confirm-history-dialog"):
            yield Static("CLEAR VIEWER HISTORY / CONFIRM", id="dialog-title")
            yield Static(
                f"{self.project_name}\n{self.project_path}\n\n"
                "Delete this project's saved and in-memory viewer events?\n"
                "Other projects and every source file remain untouched.\n"
                "This cannot be undone.",
                id="clear-history-copy",
            )
            yield Static("Cancel is focused · Tab reaches Clear · Enter activates", id="prototype-note")
            with Horizontal(id="dialog-buttons"):
                yield Button("Clear project history", id="confirm-clear")
                yield Button("esc  Cancel", id="cancel-clear", variant="primary")

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm-clear")


class HistoryScreen(ModalScreen[None]):
    AUTO_FOCUS = "#history-toggle"
    BINDINGS = [
        Binding("p", "toggle_persistence", "Persistence"),
        Binding("x", "clear", "Clear history"),
        Binding("escape", "close", "Close"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="history-dialog"):
            yield Static("HISTORY / PRIVACY · CURRENT PROJECT", id="dialog-title")
            with VerticalScroll(id="history-scroll"):
                yield Static(id="history-summary")
            yield Static(
                "p Toggle persistence · x Clear this project's history · Esc Close",
                id="history-help",
            )
            with Horizontal(id="dialog-buttons"):
                yield Button("p Enable persistence", id="history-toggle", variant="primary")
                yield Button("x Clear project history", id="history-clear")
                yield Button("esc Close", id="history-close")

    def on_mount(self) -> None:
        self.refresh_status()

    def refresh_status(self) -> None:
        history = self.app.viewer_history
        root = self.app.root
        if history.storage_error:
            state = "ATTENTION · session available; store not changed"
        elif history.persistence_enabled:
            state = "ON · save events and restore them after restart"
        elif history.store_exists:
            state = "OFF · saved data retained; not loaded at startup"
        else:
            state = "OFF · nothing has been written"
        summary = Text()
        summary.append(f"Project\n  {root.name if root else 'None'}\n", style=self.app.palette["source"])
        summary.append(f"  {root.path if root else ''}\n", style=self.app.palette["dim"])
        summary.append(f"Visible opens\n  {history.project_count():,} · current project\n", style=self.app.palette["ink"])
        summary.append(f"Persistence\n  {state}\n", style=self.app.palette["warn"] if not history.persistence_enabled else self.app.palette["ready"])
        summary.append(f"Local store\n  {history.storage_path}\n\n", style=self.app.palette["dim"])
        summary.append("  Absolute paths + local timestamps with offsets · plain JSON\n", style=self.app.palette["ink"])
        summary.append("  No file contents · no network · selection does not count\n", style=self.app.palette["ink"])
        if history.storage_error:
            summary.append(f"\n! {history.storage_error}\n", style=self.app.palette["alert"])
        summary.append("\nDisabling is not deletion · clearing never deletes source files", style=self.app.palette["dim"])
        self.query_one("#history-summary", Static).update(summary)
        self.query_one("#history-toggle", Button).label = (
            "p Disable persistence" if history.persistence_enabled else "p Enable persistence"
        )

    def action_toggle_persistence(self) -> None:
        self.app.toggle_viewer_history()
        self.refresh_status()

    def action_clear(self) -> None:
        root = self.app.root
        if root is None:
            return

        def finished(confirmed: bool) -> None:
            if confirmed:
                self.app.clear_viewer_history()
            self.refresh_status()
            self.query_one("#history-clear", Button).focus()

        self.app.push_screen(ClearHistoryScreen(root.name, root.path), finished)

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "history-toggle":
            self.action_toggle_persistence()
        elif event.button.id == "history-clear":
            self.action_clear()
        else:
            self.action_close()


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape", "close", "Close"), Binding("question_mark", "close", "Close", show=False)]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("KEYMAP / ARCHIVE SURVEY", id="dialog-title")
            yield Static(
                "Ctrl+O project · a folder · r rescan · / locate · Enter open\n"
                "Arrows/j/k move · Left/right collapse/expand · Tab · Esc back\n"
                "o order · t palette · v measure · Space mark\n"
                "y selected/marked paths · c copy · m move · b bars · u usage\n"
                "Order: hits ↓ / A–Z / Z–A / hits ↑ · hit ties A–Z\n"
                "f add a suggested term to the query · Enter runs the query\n"
                "s project stopwords · recalculates frequent terms\n"
                "l event log · h history/privacy · Ctrl+P commands · ? keys · Ctrl+Q quit\n\n"
                "y copies full real paths as Unicode text · CRLF between multiple paths.\n"
                "Synthetic previews leave the clipboard unchanged · c/m remain non-writing plans.\n"
                "OPENS = internal viewer launches, not Windows access · h controls local persistence.\n"
                "Enter on a file records one open; moving selection never does · HITS = query matches.\n"
                "Source / derived / action colors follow the active palette.\n"
                "Ctrl+C/Ctrl+V Windows clipboard candidates (not connected).",
                id="help-body",
            )
            yield Button("esc  Close", id="close")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self) -> None:
        self.action_close()


class SurveySwitch(Static):
    can_focus = True
    BINDINGS = [Binding("space", "flip", "Toggle"), Binding("enter", "flip", "Toggle", show=False)]

    def __init__(self, label: str, checked: bool) -> None:
        super().__init__()
        self.label = label
        self.checked = checked

    def action_flip(self) -> None:
        self.checked = not self.checked
        self.refresh()

    def render(self) -> Text:
        track = "[──●]" if self.checked else "[·──]"
        word = "on " if self.checked else "off"
        prefix = "> " if self.has_focus else "  "
        return Text(f"{prefix}{track} {word}  {self.label}", style=f"bold {self.app.palette['accent']}" if self.has_focus else self.app.palette["ink"])


class SettingsScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape", "close", "Close")]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static("SETTINGS / COMPONENT CANARY", id="dialog-title")
            yield SurveySwitch("Include hidden files", True)
            yield SurveySwitch("Live search (prototype uses explicit commit)", False)
            yield Static("  Fallback encoding", classes="setting-label")
            yield Select((("Windows-1252", "cp1252"), ("ISO-8859-5", "iso5"), ("UTF-8", "utf8")), value="cp1252", compact=True, id="encoding")
            yield Static("  Background workers     -  2  +", classes="setting-label")
            yield Static("  Content extraction     ━━━━━━────  612/1,806", classes="setting-label")
            yield Button("esc  Close", id="close")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self) -> None:
        self.action_close()


class FolderScreen(ModalScreen[str | None]):
    AUTO_FOCUS = "#folder-path"
    BINDINGS = [Binding("escape", "close", "Close")]

    def compose(self) -> ComposeResult:
        current = self.app.root.path if self.app.root is not None and self.app.root.source == "filesystem" else ""
        with Vertical(id="dialog"):
            yield Static("OPEN LOCAL FOLDER / METADATA ONLY", id="dialog-title")
            yield Static("Paste or type a folder path. Quotes and environment variables are accepted.\nNo file contents are opened; no files are changed.", id="folder-help")
            yield Input(value=current, placeholder=r"D:\Projects\EV_Motor_2026", id="folder-path")
            yield Static("", id="folder-error")
            with Horizontal(id="dialog-buttons"):
                yield Button("enter  Scan folder", id="scan", variant="primary")
                yield Button("esc  Cancel", id="close")

    def submit(self) -> None:
        raw = self.query_one("#folder-path", Input).value.strip().strip('"')
        try:
            path = Path(os.path.expandvars(raw)).expanduser().resolve(strict=True)
            if not path.is_dir():
                raise NotADirectoryError(str(path))
        except (OSError, ValueError) as exc:
            message = f"Folder not opened: {exc}"
            self.query_one("#folder-error", Static).update(message)
            self.app.notify(message, severity="warning", markup=False)
            return
        self.dismiss(str(path))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "folder-path":
            self.submit()

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "scan":
            self.submit()
        else:
            self.action_close()


class ProjectScreen(ModalScreen[str | None]):
    BINDINGS = [Binding("escape", "close", "Close"), Binding("a", "add", "Add folder")]

    def compose(self) -> ComposeResult:
        root = self.app.root
        options = [] if root is None else [Option(f"{root.name} · {root.state} · {root.path}", id="current")]
        options.append(Option("Add a project folder… [a]", id="add"))
        with Vertical(id="dialog"):
            yield Static("PROJECTS", id="dialog-title")
            yield OptionList(*options)
            yield Button("esc  Close", id="close")

    def action_add(self) -> None:
        self.dismiss("add")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss("add" if event.option.id == "add" else None)

    def on_button_pressed(self) -> None:
        self.action_close()


class SurveyCommands(Provider):
    def commands(self):
        app = self.screen.app
        return (
            ("Locate in project", "Focus the query input", app.action_search),
            ("Open project", "Switch project roots", app.action_projects),
            ("Open local folder", "a · scan real filesystem metadata without reading content", app.action_add_project),
            ("Rescan current folder", "r · retain previous totals until fresh contributions arrive", app.action_rescan),
            ("Cycle measurement", "Files, bytes, or matches", app.cycle_mode),
            ("Cycle file order", f"o · {app.tree.ORDER_LABELS[app.tree.sort_mode]} · query hits or name; hit ties A–Z", app.action_order),
            ("Toggle event log", "l · show or hide the bounded event history", app.action_log),
            ("Cycle interface palette", f"t · current {PALETTES[app.palette_name].label} · preserve application state", app.action_palette),
            ("Cycle bar form", f"b · current {app.bar_form} · line, block, or braille", app.action_bars),
            ("Toggle viewer history window", "u · last 7 days or last 6 months; real files show visible events", app.action_usage),
            ("History and privacy", "h · opt into local persistence or clear this project's viewer events", app.action_history),
            ("Refine query with suggested term", "Add a derived term; Enter runs the query", app.refine_query),
            ("Manage project stopwords", "Add or remove terms excluded from frequency analysis", app.action_stopwords),
            ("Copy path", "y · copy selected or all marked real paths to the Windows clipboard", app.copy_path),
            ("Settings", "Open component settings", app.action_settings),
            ("Keymap", "Show all keyboard commands", app.action_help),
        )

    async def search(self, query):
        matcher = Matcher(query)
        for title, help_text, callback in self.commands():
            if (score := matcher.match(title)) > 0:
                yield Hit(score, matcher.highlight(title), callback, help=help_text)

    async def discover(self):
        for title, help_text, callback in self.commands():
            yield DiscoveryHit(title, callback, help=help_text)


class SurveyApp(App[None]):
    ENABLE_COMMAND_PALETTE = True
    COMMANDS = App.COMMANDS | {SurveyCommands}
    CSS = """
    Screen { background: $ground; color: $ink; }
    ModalScreen { align: center middle; background: rgba(3, 8, 6, 0.82); }
    #header { height: 4; border-bottom: heavy $track; }
    #project-bar { height: 1; padding: 0 1; background: $selected; }
    #query-row { height: 1; }
    #query { width: 1fr; height: 1; border: none; padding: 0 1; background: $ground; color: $ink; }
    #query:focus { border-left: heavy $accent; }
    #scope { height: 1; border: none; width: 22; padding: 0; background: $selected; color: $ink; }
    #scope SelectCurrent { height: 1; border: none; padding: 0 1; }
    #coverage { height: 1; padding: 0 1; color: $source; }
    #body { height: 1fr; }
    #tree { width: 60%; height: 100%; padding: 0 1; }
    #tree:focus { border-left: heavy $accent; }
    #detail { width: 40%; height: 100%; padding: 0 1; background: $panel; border-left: tall $track; }
    #detail:focus { border-left: heavy $accent; }
    #context { height: 10; padding: 0 1; background: $panel; border-top: heavy $track; }
    #context:focus { border-top: heavy $accent; }
    #event-log { height: 2; background: $panel; border-top: tall $track; padding: 0 1; }
    #event-latest { height: 1; }
    #event-history { display: none; height: 1fr; background: $ground; scrollbar-size: 1 1; }
    #event-history:focus { border-left: heavy $accent; }
    Footer { background: $selected; color: $ink; height: 1; }
    Footer > .footer--highlight { background: $accent; color: $ground; }
    Footer > .footer--key { color: $ground; background: $accent; }
    #dialog { width: 82; max-width: 92%; height: auto; max-height: 90%; padding: 1 2; background: $panel; border: heavy $accent; }
    #dialog-title { text-style: bold; color: $accent; margin-bottom: 1; }
    #dialog.operation-dialog { width: 112; height: 38; max-height: 92%; }
    #dialog.stopword-dialog { width: 72; }
    #dialog.history-dialog { width: 104; height: 28; max-height: 92%; }
    #dialog.confirm-history-dialog { width: 78; border: heavy $warn; }
    .confirm-history-dialog #dialog-title { color: $warn; }
    #history-scroll { height: 1fr; min-height: 10; margin-bottom: 1; scrollbar-size: 1 1; }
    #history-help, #clear-history-copy { margin-bottom: 1; }
    #operation-summary { color: $source; text-style: bold; margin-bottom: 1; }
    #operation-scroll { height: 1fr; min-height: 5; border-top: tall $track; border-bottom: tall $track; margin-bottom: 1; }
    #help-body { margin-bottom: 1; }
    #stopword-help, #folder-help { color: $dim; margin-bottom: 1; }
    #new-stopword, #folder-path { margin-bottom: 1; }
    #folder-error { color: $alert; min-height: 1; margin-bottom: 1; }
    #prototype-note { color: $warn; margin-bottom: 1; }
    #dialog-buttons { height: 3; }
    #dialog-buttons Button { margin-right: 2; }
    .setting-label { margin-top: 1; color: $dim; }
    SurveySwitch { height: 1; margin: 1 0; }
    #encoding { width: 34; }
    OptionList { height: 5; margin-bottom: 1; background: $ground; border: tall $track; }
    Button { height: 3; border: none; background: $selected; color: $ink; }
    Button.-primary { background: $track; color: $ink; }
    Button:focus, Button.-primary:focus { background: $accent; color: $ground; text-style: bold; }
    """
    BINDINGS = [
        Binding("ctrl+o", "projects", "Project", show=False),
        Binding("slash", "search", "Locate", show=False),
        Binding("o", "order", "Order"),
        Binding("t", "palette", "Theme"),
        Binding("b", "bars", "Bars", show=False),
        Binding("u", "usage", "Usage", show=False),
        Binding("h", "history", "History", show=False),
        Binding("l", "log", "Log", show=False),
        Binding("question_mark", "help", "Keys"),
        Binding("escape", "back", "Back", show=False),
        Binding("a", "add_project", "Add project", show=False),
        Binding("r", "rescan", "Rescan", show=False),
        Binding("ctrl+q", "quit", "Quit", show=False),
    ]

    def __init__(self, capture_state: str = "survey", control_file: str = "", status_file: str = "", palette_name: str = "corgi", bar_form: str = "braille", usage_period: str = "days", project_path: str = "", history_path: str = "", persist_history: bool = False) -> None:
        super().__init__()
        if palette_name not in PALETTES:
            raise ValueError(f"Unknown palette: {palette_name}")
        if bar_form not in BAR_FORMS:
            raise ValueError(f"Unknown bar form: {bar_form}")
        if usage_period not in {"days", "months"}:
            raise ValueError(f"Unknown usage period: {usage_period}")
        self.palette_name = palette_name
        self.bar_form = bar_form
        self.usage_period = usage_period
        for name, palette in PALETTES.items():
            tokens = palette.tokens
            self.register_theme(Theme(
                name=name,
                primary=tokens["accent"],
                secondary=tokens["source"],
                warning=tokens["warn"],
                error=tokens["alert"],
                success=tokens["ready"],
                accent=tokens["accent"],
                foreground=tokens["ink"],
                background=tokens["ground"],
                surface=tokens["panel"],
                panel=tokens["panel"],
                boost=tokens["selected"],
                dark=palette.dark,
                variables=dict(tokens),
            ))
        self.theme = palette_name
        self.root: Node | None = fixture()
        self.mode = "bytes"
        self.query_active = False
        self.query_running = False
        self.capture_state = capture_state
        self.capture_project = project_path
        self.capture_prepared_generation = -1
        self.capture_persist_history = persist_history
        self.viewer_history = ViewerHistory(storage_path=history_path or default_history_path())
        self.history_error_reported = ""
        self.control_file = Path(control_file) if control_file else None
        self.status_file = Path(status_file) if status_file else None
        self.control_stamp = 0.0
        self.detail_open = False
        self.custom_stopwords: set[str] = set()
        self.committed_query = ""
        self.log_open = False
        self.log_return_focus = None
        self._pending_events: list[tuple[str, str]] = []
        self.active_scanner: MetadataScanner | None = None
        self.scan_worker = None
        self.scan_generation = 0
        self.scan_running = False
        self.scan_directories = 0
        self.scan_found = 0
        self.scan_issues = 0
        self.scan_updated = "—"
        self.scanner_pause = 0.0
        self.real_nodes: dict[str, Node] = {}
        self.real_parents: dict[str, str | None] = {}

    def compose(self) -> ComposeResult:
        with Vertical(id="header"):
            yield Static(id="project-bar")
            with Horizontal(id="query-row"):
                yield Input(placeholder="/ locate in project · Enter commits", id="query")
                yield Select((("Project", "project"), ("Current branch", "branch"), ("Marked items", "marked")), value="project", compact=True, id="scope")
            yield Static(id="coverage")
        with Horizontal(id="body"):
            yield SurveyTree(self.root, id="tree")
            yield DetailView(id="detail")
        yield ContextView(id="context")
        self.event_log = EventLog()
        yield self.event_log
        yield Footer()

    @property
    def tree(self) -> SurveyTree:
        return self.query_one("#tree", SurveyTree)

    @property
    def selected_node(self) -> Node | None:
        return self.tree.current

    @property
    def palette(self) -> dict[str, str]:
        return PALETTES[self.palette_name].tokens

    def viewer_snapshot(self, node: Node) -> UsageSnapshot:
        return self.viewer_history.snapshot(node.path, self.usage_period)

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["atlas"].tokens)

    def get_system_commands(self, screen):
        for command in super().get_system_commands(screen):
            if command.title != "Theme":
                yield command

    def notify(self, message: str, *, title: str = "", severity: str = "information", timeout: float | None = None, markup: bool = True) -> None:
        log = getattr(self, "event_log", None)
        if log is None:
            self._pending_events.append((message, severity))
            return
        log.record(f"{title} · {message}" if title else message, severity)

    def action_log(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if not self.log_open:
            self.log_return_focus = self.focused
        self.log_open = not self.log_open
        self.event_log.history.display = self.log_open
        self.after_layout()
        if self.log_open:
            self.event_log.history.focus()
        else:
            target = self.log_return_focus
            if target is not None and target.is_attached and target.focusable and target.region.area > 0:
                target.focus()
            elif self.root is not None:
                self.tree.focus()

    def on_mount(self) -> None:
        if self.capture_project:
            self.load_project(self.capture_project)
        else:
            self.set_capture_state(self.capture_state)
        for message, severity in self._pending_events:
            self.event_log.record(message, severity)
        self._pending_events.clear()
        if self.capture_state != "log" and not self.capture_project:
            self.notify("Synthetic fixture · read-only preview", markup=False)
        self.call_after_refresh(self.after_layout)
        if self.control_file is not None:
            self.set_interval(0.15, self.check_control)

    def on_resize(self, event: Resize) -> None:
        self.call_after_refresh(self.after_layout)

    def on_unmount(self) -> None:
        if self.active_scanner is not None:
            self.active_scanner.cancel()

    def after_layout(self) -> None:
        wide = self.size.width >= 128
        empty = self.root is None
        self.tree.disabled = empty
        self.tree.styles.width = "60%" if wide and not empty else "100%"
        detail = self.query_one("#detail")
        detail.disabled = empty
        detail.styles.width = "40%" if wide else "100%"
        detail.styles.display = "none" if empty else "block" if wide or self.detail_open else "none"
        self.tree.styles.display = "block" if wide or not self.detail_open else "none"
        context = self.query_one("#context")
        context.disabled = empty
        context.styles.display = "none" if empty else "block"
        context.styles.height = 11 if self.size.height >= 45 else 10 if self.size.height >= 35 else 7
        self.event_log.styles.height = (7 if self.size.height >= 35 else 6) if self.log_open else 2
        real = self.root is not None and self.root.source == "filesystem"
        self.query_one("#query", Input).disabled = empty or real
        scope = self.query_one("#scope")
        scope.disabled = empty or real
        scope.styles.display = "none" if empty else "block"
        self.query_one(Footer).display = "none" if empty else "block"
        self.refresh_chrome()
        self.tree.refresh()
        detail.refresh()
        context.refresh()
        self.write_status()

    def refresh_chrome(self) -> None:
        project = self.root.name if self.root else "NO PROJECT"
        real = self.root is not None and self.root.source == "filesystem"
        query = f" · {self.query_one('#query', Input).value}" if self.query_active else ""
        title = (
            f" {project}  ·  {'FILESYSTEM' if real else 'SYNTHETIC'}  ·  {self.mode.upper()}  ·  {PALETTES[self.palette_name].label.upper()}  ·  {len(self.tree.marked)} marked{query}"
            if self.root is not None
            else f" NO PROJECT  ·  {PALETTES[self.palette_name].label.upper()}  ·  press a to add a folder or Ctrl+O to browse projects"
        )
        self.query_one("#project-bar", Static).update(title)
        self.query_one("#query", Input).placeholder = (
            "Content search not connected · metadata only" if real
            else "/ locate in project · Enter commits" if self.root is not None
            else "Add a project to begin"
        )
        if self.root is None:
            coverage = " SURVEY —  ·  CONTENT —  ·  add a project folder to begin"
        elif real:
            state = "scanning" if self.scan_running else self.root.state
            if self.size.width < 100:
                coverage = f" SURVEY {self.scan_directories}/{self.scan_found} dirs · {state}  │  CONTENT not run  │  {self.scan_issues} issues"
            elif self.size.width < 128:
                coverage = f" SURVEY {self.scan_directories}/{self.scan_found} dirs · {state}  │  CONTENT not run  │  {self.scan_issues} issues  │  {self.scan_updated}"
            else:
                coverage = (
                    f" SURVEY {self.scan_directories}/{self.scan_found} dirs · {fmt_count(self.root.files, self.root.state)} files · "
                    f"{fmt_size(self.root.size, self.root.state)} · {state}  │  CONTENT not run  │  "
                    f"{self.scan_issues} issues  │  updated {self.scan_updated}"
                )
        elif self.size.width < 100:
            coverage = " SURVEY 84% partial  │  CONTENT 92%  │  19 issues  │  14:32"
        elif self.size.width < 128:
            coverage = " SURVEY 84% partial  │  CONTENT 92% · 1,806/1,964  │  19 issues  │  14:32"
        else:
            coverage = (
                " SURVEY 84% · 3,548 entries · partial incoming  "
                "│  CONTENT 92% · 1,806/1,964 · 12 unsupported · 7 denied  "
                "│  updated 14:32"
            )
        self.query_one("#coverage", Static).update(coverage)
        self.refresh_detail()

    def refresh_detail(self) -> None:
        self.query_one("#detail", DetailView).update_content()
        self.query_one("#context", ContextView).refresh()

    def cycle_mode(self) -> None:
        modes = ["files", "bytes", "matches"] if self.query_active else ["files", "bytes"]
        self.mode = modes[(modes.index(self.mode) + 1) % len(modes)] if self.mode in modes else modes[0]
        self.tree.rebuild()
        self.refresh_chrome()

    def action_order(self) -> None:
        self.tree.cycle_order()

    def action_palette(self) -> None:
        names = list(PALETTES)
        self.set_palette(names[(names.index(self.palette_name) + 1) % len(names)])

    def set_palette(self, name: str) -> None:
        if name not in PALETTES:
            self.notify(f"Unknown palette: {name}", severity="error", markup=False)
            return
        if name == self.palette_name:
            return
        self.palette_name = name
        self.theme = name
        self.event_log.retheme()
        self.tree.refresh()
        self.refresh_chrome()
        palette = PALETTES[name]
        self.notify(f"Palette: {palette.label} · {palette.note}", markup=False)

    def action_bars(self) -> None:
        index = BAR_FORMS.index(self.bar_form)
        self.bar_form = BAR_FORMS[(index + 1) % len(BAR_FORMS)]
        self.tree.refresh()
        self.refresh_detail()
        if self.selected_node is not None and self.selected_node.kind == "folder" and self.size.width < 128:
            self.query_one("#detail", DetailView).scroll_to(y=12, animate=False)
        self.notify(f"Bar form: {self.bar_form.upper()} · values and scale unchanged", markup=False)

    def action_usage(self) -> None:
        node = self.selected_node
        if node is None:
            return
        if node.kind != "file":
            self.notify("Viewer history is available for files", markup=False)
            return
        real = node.source == "filesystem"
        if not real and (not node.usage_days or not node.usage_months):
            self.notify("No viewer history for this selection", markup=False)
            return
        self.usage_period = "months" if self.usage_period == "days" else "days"
        self.refresh_detail()
        source = "visible events" if real else "synthetic events"
        self.notify(f"Viewer window: {'last 6 months' if self.usage_period == 'months' else 'last 7 days'} · {source}", markup=False)

    def next_refinement(self, node: Node) -> str | None:
        query_words = set(re.findall(r"[a-z0-9_]+", self.query_one("#query", Input).value.casefold()))
        candidates = [word for word, _ in frequent_terms(node, self.custom_stopwords) if word not in query_words]
        return candidates[0] if candidates else None

    def refine_query(self) -> None:
        node = self.selected_node
        if node is None or isinstance(self.screen, ModalScreen):
            return
        if node.source == "filesystem":
            self.notify("Query refinement needs extracted content · metadata only", severity="warning", markup=False)
            return
        suggestion = self.next_refinement(node)
        if suggestion is None:
            self.notify("No new term to add · edit stopwords or change selection", markup=False)
            return
        query = self.query_one("#query", Input)
        query.value = f"{query.value.strip()} {suggestion}".strip()
        query.focus()
        query.cursor_position = len(query.value)
        self.notify(f"Added '{suggestion}' · Enter runs query · Esc restores committed query", markup=False)

    def action_stopwords(self) -> None:
        if self.root is not None and self.root.source == "filesystem":
            self.notify("Stopwords need extracted content · metadata only", severity="warning", markup=False)
            return
        if self.root is not None and not isinstance(self.screen, ModalScreen):
            self.push_screen(StopwordScreen())

    def action_search(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.root is not None and self.root.source == "filesystem":
            self.notify("Content search is not connected · metadata scan only", severity="warning", markup=False)
            return
        self.detail_open = False
        self.after_layout()
        self.query_one("#query", Input).focus()

    def action_back(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.query_one("#query", Input).has_focus:
            self.query_running = False
            self.query_one("#query", Input).value = self.committed_query
            self.tree.focus()
        elif self.log_open and self.event_log.history.has_focus:
            self.action_log()
        elif self.detail_open or self.query_one("#detail").has_focus:
            self.detail_open = False
            self.after_layout()
            self.tree.focus()
        elif self.query_active:
            self.query_active = False
            self.committed_query = ""
            self.query_one("#query", Input).value = ""
            self.mode = "bytes"
            self.tree.rebuild()
            self.refresh_chrome()

    def show_detail(self) -> None:
        node = self.selected_node
        if node is not None and node.source == "filesystem" and node.kind == "file":
            moment = self.viewer_history.record_open(node.path)
            node.opens = self.viewer_history.count(node.path)
            node.last_opened = moment.strftime("%d %b %Y %H:%M:%S")
            error = self.viewer_history.storage_error
            if error:
                self.notify(f"Viewer opened · {node.name} · {node.opens} visible · storage unavailable; memory only", severity="error", markup=False)
            else:
                disposition = "saved locally" if self.viewer_history.persistence_enabled else "this session"
                self.notify(f"Viewer opened · {node.name} · {node.opens} visible · {disposition}", markup=False)
            self.history_error_reported = error
        self.detail_open = True
        self.after_layout()
        self.query_one("#detail", DetailView).focus()

    def copy_path(self) -> None:
        node = self.selected_node
        if self.root is not None and self.root.source != "filesystem":
            self.notify("Path copy unavailable · synthetic preview · clipboard unchanged", severity="warning", markup=False)
            return
        marked = [self.real_nodes[uid] for uid in self.tree.marked if uid in self.real_nodes]
        nodes = marked if marked else [node] if node is not None and node.source == "filesystem" else []
        paths = sorted({item.path for item in nodes if item.path}, key=lambda path: (path.casefold(), path))
        if not paths:
            self.notify("No real file or folder selected · clipboard unchanged", severity="warning", markup=False)
            return
        text = "\r\n".join(paths)
        try:
            set_clipboard_text(text)
        except ClipboardError as error:
            self.notify(f"Path copy failed · {error} · no files changed", severity="error", markup=False)
        else:
            self.notify(
                f"Copied {len(paths)} {'path' if len(paths) == 1 else 'paths'} to Windows clipboard · "
                f"{len(text):,} characters · no files changed",
                markup=False,
            )
        self.write_status()

    def open_operation(self, verb: str) -> None:
        if self.root is None:
            return
        if self.root.source == "filesystem":
            self.notify(f"{verb} disabled · this increment is read-only", severity="warning", markup=False)
            return
        selected = set(self.tree.marked)
        if not selected and self.selected_node is not None:
            selected.add(self.selected_node.uid)
        nodes = [node for node, _, _ in self.tree.rows if node.uid in selected]
        if nodes:
            self.push_screen(OperationScreen(verb, nodes))

    def action_projects(self) -> None:
        def handle_project(result: str | None) -> None:
            if result == "add":
                self.action_add_project()
        self.push_screen(ProjectScreen(), handle_project)

    def action_history(self) -> None:
        if self.root is None or self.root.source != "filesystem":
            self.notify("Open a real folder to manage viewer history", markup=False)
            return
        if not isinstance(self.screen, ModalScreen):
            self.push_screen(HistoryScreen())

    def toggle_viewer_history(self) -> bool:
        try:
            enabled = self.viewer_history.toggle_persistence()
        except UsageStorageError as error:
            self.notify(f"History storage unchanged · {error}", severity="error", markup=False)
            return False
        if enabled:
            self.notify("Viewer persistence ON · current visible history saved locally", markup=False)
        else:
            self.notify("Viewer persistence OFF · saved history retained · new opens remain in memory", markup=False)
        return True

    def clear_viewer_history(self) -> bool:
        if self.root is None:
            return False
        try:
            cleared = self.viewer_history.clear_current_project()
        except UsageStorageError as error:
            self.notify(f"History not cleared · events and store unchanged · {error}", severity="error", markup=False)
            return False
        self.refresh_chrome()
        self.notify(f"Viewer history cleared · {cleared} events · {self.root.name} · source files untouched", markup=False)
        return True

    def report_history_error(self) -> None:
        error = self.viewer_history.storage_error
        if error and error != self.history_error_reported:
            self.notify(f"Viewer history uses memory only · store untouched · {error}", severity="error", markup=False)
        self.history_error_reported = error

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_settings(self) -> None:
        if self.root is not None and self.root.source == "filesystem":
            self.notify("Settings are not connected for filesystem projects", severity="warning", markup=False)
            return
        self.push_screen(SettingsScreen())

    def action_add_project(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.push_screen(FolderScreen(), self.load_project)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "query" or self.root is None:
            return
        if self.root.source == "filesystem":
            self.notify("Content search is not connected · metadata scan only", severity="warning", markup=False)
            return
        value = event.value.strip()
        self.committed_query = value
        self.query_active = bool(value)
        self.mode = "matches" if self.query_active else "bytes"
        self.tree.sort_mode = "hits_desc" if self.query_active else "name_asc"
        if self.query_active:
            self.tree.expanded.update({"root", "calibration", "firmware", "reports", "incoming"})
        self.tree.rebuild()
        self.tree.cursor = 1 if len(self.tree.rows) > 1 else 0
        self.tree.focus()
        self.refresh_chrome()
        self.notify(f"{75 if self.query_active else 0} matches · content coverage 92%", markup=False)

    def load_project(self, path: str | None) -> None:
        if not path:
            return
        if self.active_scanner is not None:
            self.active_scanner.cancel()
        self.scan_generation += 1
        root_path = Path(path)
        self.viewer_history.bind_project(str(root_path))
        if self.capture_persist_history:
            if not self.viewer_history.persistence_enabled:
                try:
                    self.viewer_history.enable_persistence()
                except UsageStorageError:
                    pass
            self.capture_persist_history = False
        self.capture_prepared_generation = -1
        try:
            metadata = root_path.stat()
            modified = metadata_time(metadata.st_mtime)
            created = metadata_time(metadata.st_ctime)
        except OSError:
            modified = created = "Unavailable"
        self.root = Node(
            "root",
            root_path.name or str(root_path),
            files=0,
            size=0,
            hits=None,
            state="partial",
            scanned="starting",
            filetype="Folder",
            path=str(root_path),
            modified=modified,
            created=created,
            index_note="Not run · metadata only",
            source="filesystem",
        )
        self.real_nodes = {"root": self.root}
        self.real_parents = {"root": None}
        self.mode = "bytes"
        self.query_active = False
        self.query_running = False
        self.committed_query = ""
        self.query_one("#query", Input).value = ""
        self.custom_stopwords.clear()
        self.detail_open = False
        self.log_open = False
        self.log_return_focus = None
        self.event_log.history.display = False
        self.event_log.clear()
        self.history_error_reported = ""
        self.tree.reset(self.root)
        self.tree.expanded = {"root"}
        self.scan_running = True
        self.scan_directories = 0
        self.scan_found = 1
        self.scan_issues = 0
        self.scan_updated = "—"
        self.after_layout()
        self.tree.focus()
        self.notify(f"Scan started · {self.root.path} · metadata only", markup=False)
        if self.viewer_history.persistence_enabled and self.viewer_history.project_count():
            self.notify(f"Viewer history loaded · {self.viewer_history.project_count()} visible events · persistence on", markup=False)
        elif self.viewer_history.store_exists and not self.viewer_history.storage_error and not self.viewer_history.persistence_enabled:
            self.notify("Saved viewer history retained but not loaded · h manages persistence", markup=False)
        self.report_history_error()
        self._start_scanner()

    def _start_scanner(self) -> None:
        if self.root is None:
            return
        scanner = MetadataScanner(Path(self.root.path), self.scan_generation, self._post_scan_update, self.scanner_pause)
        self.active_scanner = scanner
        self.prioritize_selection()
        self.scan_worker = self.run_worker(
            scanner.scan,
            name=f"metadata-{self.scan_generation}",
            group="metadata-scan",
            thread=True,
            exclusive=False,
        )

    def _post_scan_update(self, update: ScanUpdate) -> None:
        self.post_message(MetadataUpdate(update))

    def action_rescan(self) -> None:
        if self.root is None or self.root.source != "filesystem":
            self.notify("Rescan is available after opening a local folder", markup=False)
            return
        if self.scan_running:
            self.prioritize_selection()
            self.notify("Scan already running · current branch prioritized", markup=False)
            return
        if self.active_scanner is not None:
            self.active_scanner.cancel()
        self.scan_generation += 1
        self.scan_running = True
        self.scan_directories = 0
        self.scan_found = 1
        self.scan_issues = 0
        for node in self.real_nodes.values():
            if node.kind == "folder":
                node.state = "stale" if node.has_complete else "partial"
                node.issue = ""
        self.tree.rebuild(preserve=True)
        self.refresh_chrome()
        self.notify("Rescan started · previous totals remain until replaced", markup=False)
        self._start_scanner()

    def prioritize_selection(self) -> None:
        if not self.scan_running or self.active_scanner is None:
            return
        node = self.selected_node
        if node is None or node.source != "filesystem":
            return
        if node.kind != "folder":
            parent = self.real_parents.get(node.uid)
            node = self.real_nodes.get(parent or "root", self.root)
        self.active_scanner.prioritize(node.path)

    def on_metadata_update(self, message: MetadataUpdate) -> None:
        update = message.update
        if update.generation != self.scan_generation or self.root is None or self.root.source != "filesystem":
            return
        event = update.event
        if isinstance(event, DirectoryMetadata):
            self._apply_directory(event)
            return
        if isinstance(event, ScanFinished) and not event.cancelled:
            self._finish_scan(event)

    def _apply_directory(self, event: DirectoryMetadata) -> None:
        assert self.root is not None
        is_root = os.path.normcase(event.path) == os.path.normcase(self.root.path)
        node = self.root if is_root else self.real_nodes.get(event.path)
        if node is None:
            return
        selected_uid = self.tree.current.uid if self.tree.current is not None else None
        node.scan_generation = self.scan_generation
        node.scanned = datetime.fromtimestamp(event.scanned_at).strftime("%H:%M:%S")
        node.issue = event.error or ""
        if event.error:
            node.state = event.error_state
        else:
            old_children = {child.uid: child for child in node.children}
            children: list[Node] = []
            for entry in event.entries:
                existing = old_children.get(entry.path)
                modified = metadata_time(entry.modified)
                created = metadata_time(entry.created)
                if entry.is_dir:
                    child = existing if existing is not None and existing.kind == "folder" else Node(
                        entry.path,
                        entry.name,
                        files=0,
                        size=0,
                        hits=None,
                        state="partial",
                        source="filesystem",
                    )
                    child.name = entry.name
                    child.kind = "folder"
                    child.path = entry.path
                    child.source = "filesystem"
                    child.filetype = "Folder"
                    child.modified = modified
                    child.created = created
                    child.hits = None
                    child.index_note = "Not run · metadata only"
                    child.issue = ""
                    if child.scan_generation != self.scan_generation:
                        child.state = "stale" if child.has_complete else "partial"
                else:
                    suffix = Path(entry.name).suffix.upper().removeprefix(".")
                    filetype = "Link · not followed" if entry.is_link else f"{suffix} · suffix only" if suffix else "File · no suffix"
                    child = Node(
                        entry.path,
                        entry.name,
                        "file",
                        1,
                        entry.size,
                        None,
                        "fresh",
                        node.scanned,
                        filetype,
                        path=entry.path,
                        modified=modified,
                        created=created,
                        index_note="Not run · metadata only",
                        source="filesystem",
                        issue=entry.error or "",
                    )
                children.append(child)
                self.real_nodes[child.uid] = child
                self.real_parents[child.uid] = node.uid
            for uid in old_children.keys() - {child.uid for child in children}:
                self._forget_real_node(old_children[uid])
            node.children = children
            node.direct_files = event.direct_files
            node.direct_bytes = event.direct_bytes
            node.state = "partial"
        self._recompute_real_node(node)
        parent_uid = self.real_parents.get(node.uid)
        while parent_uid is not None:
            parent = self.real_nodes[parent_uid]
            self._recompute_real_node(parent)
            parent_uid = self.real_parents.get(parent.uid)
        self.scan_directories = event.scanned_directories
        self.scan_found = event.discovered_directories
        self.scan_issues = event.issues
        self.tree.rebuild(preserve=True)
        if selected_uid is not None and selected_uid not in self.real_nodes:
            self.tree.expanded.add(node.uid)
            self.tree.rebuild()
            self.tree.cursor = next(
                (index for index, (item, _, _) in enumerate(self.tree.rows) if item.uid == node.uid),
                self.tree.cursor,
            )
        self.refresh_chrome()
        if event.error:
            self.notify(
                f"{node.path} · {event.error} · previous totals retained when available",
                severity="warning" if event.error_state == "denied" else "error",
                markup=False,
            )

    def _forget_real_node(self, node: Node) -> None:
        for child in node.children:
            self._forget_real_node(child)
        self.real_nodes.pop(node.uid, None)
        self.real_parents.pop(node.uid, None)
        self.tree.marked.discard(node.uid)

    def _recompute_real_node(self, node: Node) -> None:
        if node.kind != "folder":
            return
        own_current = node.scan_generation == self.scan_generation
        failed = own_current and bool(node.issue)
        if failed and not node.has_complete:
            node.files = None
            node.size = None
            return
        files = node.direct_files
        size = node.direct_bytes
        for child in node.children:
            if child.kind == "folder":
                files += child.files or 0
                size += child.size or 0
        node.files = files
        node.size = size
        if failed or any(child.state == "stale" for child in node.children):
            node.state = "stale"
        elif not own_current:
            node.state = "stale" if node.has_complete else "partial"
        elif any(child.issue or child.state in {"partial", "denied", "offline"} for child in node.children):
            node.state = "partial"
        else:
            node.state = "fresh"

    def _finish_scan(self, event: ScanFinished) -> None:
        assert self.root is not None
        for node in self.real_nodes.values():
            if node.kind == "folder" and node.scan_generation == self.scan_generation and not node.issue:
                node.has_complete = True
        for node in reversed(list(self.real_nodes.values())):
            self._recompute_real_node(node)
        self.scan_running = False
        self.active_scanner = None
        self.scan_directories = event.scanned_directories
        self.scan_found = event.discovered_directories
        self.scan_issues = event.issues
        self.scan_updated = datetime.fromtimestamp(event.finished_at).strftime("%H:%M:%S")
        self.tree.rebuild(preserve=True)
        self.refresh_chrome()
        self.notify(
            f"Scan complete · {self.root.files or 0:,} files · {self.root.size or 0:,} B · "
            f"{event.scanned_directories} directories · {event.issues} issues · 0 content reads",
            severity="warning" if event.issues else "information",
            markup=False,
        )
        if self.capture_state.startswith(("usage_", "history_", "clipboard_")):
            self.prepare_real_capture()

    def prepare_real_capture(self) -> None:
        if self.capture_prepared_generation == self.scan_generation:
            return
        first_preparation = self.capture_prepared_generation < 0
        files = sorted(
            (node for node in self.real_nodes.values() if node.kind == "file"),
            key=lambda node: (node.name.casefold(), node.path),
        )
        if files:
            self.select_uid(files[0].uid)
        if first_preparation and self.capture_state in {"usage_days", "usage_months"} and files:
            for _ in range(3):
                self.show_detail()
                self.action_back()
            self.show_detail()
        if first_preparation and self.capture_state in {"history_panel", "history_clear"}:
            history_screen = HistoryScreen()
            self.push_screen(history_screen)
            if self.capture_state == "history_clear":
                history_screen.action_clear()
        if first_preparation and self.capture_state == "clipboard_copied" and files:
            self.tree.marked.update(file.uid for file in files)
            self.copy_path()
        self.capture_prepared_generation = self.scan_generation
        self.after_layout()
        self.focus_capture_state()

    def find_node(self, uid: str, node: Node | None = None) -> Node | None:
        node = node or self.root
        if node is None:
            return None
        if node.uid == uid:
            return node
        for child in node.children:
            found = self.find_node(uid, child)
            if found:
                return found
        return None

    def select_uid(self, uid: str) -> None:
        self.tree.rebuild()
        for index, (node, _, _) in enumerate(self.tree.rows):
            if node.uid == uid:
                self.tree.cursor = index
                break
        self.tree.refresh()
        self.refresh_detail()

    def set_capture_state(self, state: str) -> None:
        if self.active_scanner is not None:
            self.active_scanner.cancel()
            self.active_scanner = None
        self.scan_generation += 1
        self.scan_running = False
        if isinstance(self.screen, ModalScreen):
            self.pop_screen()
        self.capture_state = state
        self.mode = "bytes"
        self.query_active = False
        self.committed_query = ""
        self.detail_open = False
        self.log_open = False
        self.log_return_focus = None
        self.event_log.history.display = False
        self.event_log.clear()
        self.custom_stopwords = {"winter", "device"} if state == "stopwords" else set()
        self.root = fixture(extreme=state == "extreme")
        self.query_one("#query", Input).value = ""
        self.tree.reset(self.root)
        if state in {"search", "file", "order"}:
            self.query_one("#query", Input).value = "torque"
            self.committed_query = "torque"
            self.query_active = True
            self.mode = "matches"
            self.tree.sort_mode = "name_desc" if state == "order" else "hits_desc"
            self.tree.expanded.add("incoming")
            self.tree.rebuild()
            if state == "file":
                self.select_uid("bin")
                self.detail_open = self.size.width < 128
            elif state == "order":
                self.select_uid("xlsx")
        elif state == "profile":
            self.select_uid("calibration")
            self.detail_open = self.size.width < 128
        elif state == "operation":
            self.tree.marked.update({"docx", "xlsx", "bin"})
            nodes = [self.find_node(uid) for uid in ("docx", "xlsx", "bin")]
            self.push_screen(OperationScreen("COPY", [node for node in nodes if node is not None]))
        elif state == "empty":
            self.root = None
            self.tree.reset(None)
        elif state == "log":
            self.notify("Synthetic fixture · read-only preview", markup=False)
            self.notify("Order: NAME Z–A · selection and marks preserved", markup=False)
            self.notify("Firmware totals stale · previous complete contribution retained", severity="warning", markup=False)
            self.notify("restricted · access denied · no content inferred", severity="error", markup=False)
            self.action_log()
        elif state == "settings":
            self.push_screen(SettingsScreen())
        elif state == "stopwords":
            self.push_screen(StopwordScreen())
        if state != "log":
            self.notify(f"{state.replace('_', ' ').title()} view · synthetic read-only fixture", markup=False)
        self.call_after_refresh(self.after_layout)
        self.call_after_refresh(self.focus_capture_state)

    def focus_capture_state(self) -> None:
        if isinstance(self.screen, ModalScreen):
            self.write_status()
            return
        if self.capture_state == "log":
            self.event_log.history.focus()
        elif self.capture_state in {"file", "usage_days", "usage_months"} or (self.capture_state == "profile" and self.size.width < 128):
            detail = self.query_one("#detail", DetailView)
            detail.focus()
            if self.capture_state == "profile" and self.size.width < 128:
                detail.scroll_to(y=12, animate=False)
        else:
            self.tree.focus()
        self.write_status()

    def write_status(self) -> None:
        if self.status_file is None:
            return
        selected = self.selected_node
        real_file = selected is not None and selected.source == "filesystem" and selected.kind == "file"
        capture_ready = not self.capture_state.startswith(("usage_", "history_", "clipboard_")) or self.capture_prepared_generation == self.scan_generation
        self.status_file.parent.mkdir(parents=True, exist_ok=True)
        self.status_file.write_text(json.dumps({
            "width": self.size.width,
            "height": self.size.height,
            "state": self.capture_state,
            "screen": type(self.screen).__name__,
            "palette": self.palette_name,
            "selected": selected.uid if selected is not None else None,
            "marked": len(self.tree.marked),
            "opens": self.viewer_history.count(selected.path) if real_file else None,
            "ready": not self.scan_running and capture_ready,
        }), encoding="utf-8")

    def check_control(self) -> None:
        if self.control_file is None or not self.control_file.exists():
            return
        stamp = self.control_file.stat().st_mtime_ns
        if stamp == self.control_stamp:
            return
        self.control_stamp = stamp
        try:
            command = json.loads(self.control_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if command.get("command") == "quit":
            self.exit()
        elif command.get("palette"):
            self.set_palette(command["palette"])
        elif command.get("state"):
            self.set_capture_state(command["state"])

    async def run_history_seed(self) -> None:
        async with self.run_test(size=(190, 50), notifications=False) as pilot:
            await pilot.pause()
            await self.workers.wait_for_complete()
            await pilot.pause()
            await pilot.pause()
            assert self.capture_prepared_generation == self.scan_generation
            assert self.viewer_history.persistence_enabled
            assert self.viewer_history.project_count() == 4

    async def run_shots(self, output: Path) -> None:
        output.mkdir(parents=True, exist_ok=True)
        jobs = [(size, state) for size in SIZES for state in STATES]
        jobs += [((160, 40), state) for state in ("order", "log", "empty", "settings", "extreme", "stopwords")]
        for (width, height), state in jobs:
            app = SurveyApp(capture_state=state)
            async with app.run_test(size=(width, height), notifications=False) as pilot:
                await pilot.pause()
                await pilot.pause()
                app.save_screenshot(str(output / f"{width}x{height}_{state}.svg"))
        theme_output = output / "themes"
        theme_output.mkdir(parents=True, exist_ok=True)
        for palette_name in PALETTES:
            for (width, height), state in (((160, 40), "survey"), ((80, 24), "log")):
                app = SurveyApp(capture_state=state, palette_name=palette_name)
                async with app.run_test(size=(width, height), notifications=False) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    app.save_screenshot(str(theme_output / f"{palette_name}_{width}x{height}_{state}.svg"))
        visual_output = output / "visuals"
        visual_output.mkdir(parents=True, exist_ok=True)
        for palette_name in ("corgi", "darkside"):
            for bar_form in BAR_FORMS:
                for width, height in ((160, 40), (80, 24)):
                    app = SurveyApp(capture_state="profile", palette_name=palette_name, bar_form=bar_form)
                    async with app.run_test(size=(width, height), notifications=False) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        app.save_screenshot(str(visual_output / f"{palette_name}_{bar_form}_{width}x{height}_profile.svg"))
            for usage_period in ("days", "months"):
                app = SurveyApp(capture_state="file", palette_name=palette_name, usage_period=usage_period)
                async with app.run_test(size=(190, 50), notifications=False) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    app.save_screenshot(str(visual_output / f"{palette_name}_{usage_period}_190x50_file.svg"))
        from tempfile import TemporaryDirectory
        usage_output = output / "usage"
        usage_output.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="archive-survey-usage-") as project, TemporaryDirectory(prefix="archive-survey-storage-") as storage:
            Path(project, "calibration-notes.txt").write_text("capture fixture\n", encoding="utf-8")
            Path(project, "torque-map.a2l").write_text("capture fixture\n", encoding="utf-8")
            usage_jobs = (
                ("corgi", "usage_empty", "days"),
                ("corgi", "usage_days", "days"),
                ("corgi", "usage_months", "months"),
                ("darkside", "usage_days", "days"),
                ("corgi", "history_panel", "days"),
                ("corgi", "usage_restored", "days"),
                ("corgi", "history_clear", "days"),
                ("corgi", "clipboard_copied", "days"),
            )
            for palette_name, state, usage_period in usage_jobs:
                history_path = str(Path(storage, f"{palette_name}-{state}.json"))
                if state in {"usage_restored", "history_clear"}:
                    seed = SurveyApp(
                        capture_state="usage_days",
                        palette_name=palette_name,
                        project_path=project,
                        history_path=history_path,
                        persist_history=True,
                    )
                    await seed.run_history_seed()
                app = SurveyApp(
                    capture_state=state,
                    palette_name=palette_name,
                    usage_period=usage_period,
                    project_path=project,
                    history_path=history_path,
                )
                async with app.run_test(size=(190, 50), notifications=False) as pilot:
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    await pilot.pause()
                    assert app.capture_prepared_generation == app.scan_generation
                    expected = 0 if state in {"usage_empty", "history_panel", "clipboard_copied"} else 4
                    assert app.viewer_history.project_count() == expected
                    app.save_screenshot(str(usage_output / f"{palette_name}_{state}_190x50.svg"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", default="run", choices=("run", "shot", "history-seed"))
    parser.add_argument("--state", default="survey", choices=STATES + ("profile", "order", "log", "empty", "settings", "extreme", "stopwords", "usage_empty", "usage_days", "usage_months", "usage_restored", "history_panel", "history_clear", "clipboard_copied"))
    parser.add_argument("--palette", default="corgi", choices=list(PALETTES))
    parser.add_argument("--bars", default="braille", choices=BAR_FORMS)
    parser.add_argument("--period", default="days", choices=("days", "months"))
    parser.add_argument("--project", default="", help="Open a real folder; used by the real-folder capture states")
    parser.add_argument("--history-store", default="", help="Override the local history JSON path; used for isolated captures")
    parser.add_argument("--persist-history", action="store_true", help="Opt into local viewer-history persistence")
    parser.add_argument("--control-file", default="")
    parser.add_argument("--status-file", default="")
    parser.add_argument("--output", default=str(Path(__file__).parent / "captures" / "svg"))
    args = parser.parse_args()
    if args.command == "history-seed" and (not args.project or not args.history_store):
        parser.error("history-seed requires explicit --project and --history-store paths")
    if args.command == "shot":
        asyncio.run(SurveyApp().run_shots(Path(args.output)))
    else:
        app = SurveyApp(args.state, args.control_file, args.status_file, args.palette, args.bars, args.period, args.project, args.history_store, args.persist_history or args.command == "history-seed")
        if args.command == "history-seed":
            asyncio.run(app.run_history_seed())
        else:
            app.run()


if __name__ == "__main__":
    main()
