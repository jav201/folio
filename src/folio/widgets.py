"""Folio Rail TUI widgets: QuickDock, FolioTree, DossierInspector, EventLog, KeyLegendBar."""
from __future__ import annotations

import os
from datetime import datetime
from typing import TYPE_CHECKING

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import RichLog, Static

from folio.explorer import EXPLORER_SORT_LABELS
from folio.models import (
    SORT_LABELS,
    Entry,
    clip,
    flatten_tree,
    fmt_bytes,
    fmt_count,
    fmt_time,
    format_profile,
    norm_key,
)
from folio.preview import FilePreview
from folio.themes import render_bar

if TYPE_CHECKING:
    from folio.app import FolioApp
    from folio.explorer import DirListing


def tail_clip(text: str, width: int) -> str:
    """Clip a long path keeping its distinctive tail (`…/Github/folio/tests`)."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width <= 2:
        return text[-width:]
    return "…" + text[-(width - 1) :]


class QuickDock(Static):
    """Interactive Left Quick-Access Dock: Group Switcher [/], [1]-[9] pins, Other Groups, Recents & Queue."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_item", "Up", show=False),
        Binding("k", "prev_item", "Up", show=False),
        Binding("down", "next_item", "Down", show=False),
        Binding("j", "next_item", "Down", show=False),
        Binding("enter", "activate_item", "Open/Switch", show=False),
        Binding("space", "activate_item", "Open/Switch", show=False),
        Binding("left", "prev_group", "Prev group", show=False),
        Binding("h", "prev_group", "Prev group", show=False),
        Binding("right", "next_group", "Next group", show=False),
        Binding("l", "next_group", "Next group", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.cursor: int = 0
        self._row_items: list[tuple[str, str, int]] = []  # (kind, value, visual_line_y)
        self._pill_line: int = 0

    def _collect_items(self) -> list[tuple[str, str]]:
        """Return ordered navigable items `(kind, value)` currently displayed in the Dock."""
        app: FolioApp = self.app  # type: ignore[assignment]
        groups = app.bookmarks.groups()
        grp = app.active_group if app.active_group in groups else groups[0]
        grp_pins = app.bookmarks.pins_in_group(grp)
        items: list[tuple[str, str]] = [("pin", bm.path) for bm in grp_pins]
        other_groups = [g for g in groups if g != grp]
        for og in other_groups[:5]:
            items.append(("group", og))
        pin_keys = {norm_key(b.path) for b in grp_pins}
        recents = [r for r in app.bookmarks.recents if not r.archived and norm_key(r.path) not in pin_keys][:3]
        for rec in recents:
            items.append(("recent", rec.path))
        return items

    def highlighted_item(self) -> tuple[str, str] | None:
        items = self._collect_items()
        if not items:
            return None
        self.cursor = max(0, min(self.cursor, len(items) - 1))
        return items[self.cursor]

    def highlighted_path(self) -> str | None:
        item = self.highlighted_item()
        if item is not None and item[0] in {"pin", "recent"}:
            return item[1]
        return None

    def _move(self, delta: int) -> None:
        items = self._collect_items()
        if not items:
            return
        self.cursor = (self.cursor + delta) % len(items)
        self.refresh()

    def action_prev_item(self) -> None:
        self._move(-1)

    def action_next_item(self) -> None:
        self._move(1)

    def action_prev_group(self) -> None:
        self.cursor = 0
        self.app.action_prev_group()  # type: ignore[attr-defined]

    def action_next_group(self) -> None:
        self.cursor = 0
        self.app.action_next_group()  # type: ignore[attr-defined]

    def action_activate_item(self) -> None:
        item = self.highlighted_item()
        if item is None:
            return
        kind, value = item
        app: FolioApp = self.app  # type: ignore[assignment]
        if kind == "group":
            app.switch_to_group(value)
            self.cursor = 0
            self.refresh()
            return
        if not os.path.isdir(value):
            app.log_event(f"Folder offline: {value} · Ctrl+O to archive or remove", severity="error")
            return
        app.open_folder_in_active_pane(value)

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        y = event.y
        if y == self._pill_line:
            if event.x < max(1, self.content_size.width // 2):
                self.action_prev_group()
            else:
                self.action_next_group()
            return
        for idx, (_kind, _val, line_y) in enumerate(self._row_items):
            if line_y == y:
                self.cursor = idx
                self.action_activate_item()
                return

    def on_focus(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def on_blur(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(16, self.content_size.width or (self.size.width - 2))
        out = Text(no_wrap=True, overflow="crop")
        active_key = norm_key(app.root.path) if app.root is not None else ""
        dual_open = bool(getattr(app, "dual_open", False))
        dual_active = str(getattr(app, "dual_active_pane", "A"))
        pane_b_path = str(getattr(app, "pane_b_dir", "") or "")
        pane_b_key = norm_key(pane_b_path) if (dual_open and pane_b_path) else ""
        focused = self.has_focus

        groups = app.bookmarks.groups()
        grp = app.active_group if app.active_group in groups else groups[0]
        grp_idx = groups.index(grp) + 1 if grp in groups else 1
        grp_pins = app.bookmarks.pins_in_group(grp)

        items = self._collect_items()
        if items:
            self.cursor = max(0, min(self.cursor, len(items) - 1))
        else:
            self.cursor = 0
        self._row_items = []
        line_y = 0

        # Line 0: Group switcher pill
        self._pill_line = line_y
        count_tag = f"{grp_idx}/{len(groups)}" if len(groups) > 1 else f"{len(grp_pins)}"
        pill = clip(f"◀ {grp.upper()} ({count_tag}) ▶", w).rstrip()
        out.append(pill + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        line_y += 1

        # Line 1: Always-visible compact key cue (never hides [/], ^G, or a)
        if dual_open:
            out.append("[/]", style=f"bold {pal['accent']}")
            out.append(" grp ", style=str(pal["dim"]))
            out.append("1-9", style=f"bold {pal['accent']}")
            out.append(f"→Pane {dual_active}\n", style=str(pal["dim"]))
        else:
            out.append("[/]", style=f"bold {pal['accent']}")
            out.append(" grp ", style=str(pal["dim"]))
            out.append("^G", style=f"bold {pal['accent']}")
            out.append(" set ", style=str(pal["dim"]))
            out.append("a", style=f"bold {pal['accent']}")
            out.append(" open\n", style=str(pal["dim"]))
        line_y += 1

        # Blank line
        out.append("\n")
        line_y += 1

        # Active group pins [1]-[9]
        item_cursor = 0
        if grp_pins:
            for idx, bm in enumerate(grp_pins, start=1):
                is_sel = focused and item_cursor == self.cursor
                bm_key = norm_key(bm.path)
                in_a = bool(active_key) and bm_key == active_key
                in_b = bool(pane_b_key) and bm_key == pane_b_key
                is_active = (in_b if (dual_open and dual_active == "B") else in_a)
                pane_tag = ""
                if dual_open:
                    if in_a and in_b:
                        pane_tag = " [AB]"
                    elif in_a:
                        pane_tag = " [A]"
                    elif in_b:
                        pane_tag = " [B]"
                offline = not os.path.isdir(bm.path)
                self._row_items.append(("pin", bm.path, line_y))
                prefix = "▸" if is_sel else " "
                lbl_w = max(5, w - 6 - len(pane_tag))
                if offline:
                    style = f"bold {pal['alert']} on {pal['selected']}" if is_sel else str(pal["alert"])
                    out.append(f"{prefix}[{idx}] {clip(bm.label, w - 8).rstrip()} !\n", style=style)
                elif is_sel or is_active:
                    style = f"bold {pal['accent']} on {pal['selected']}"
                    out.append(f"{prefix}[{idx}] {clip(bm.label, lbl_w).rstrip()}{pane_tag}\n", style=style)
                else:
                    out.append(f"{prefix}[{idx}]", style=f"bold {pal['accent']}")
                    out.append(f" {clip(bm.label, lbl_w).rstrip()}", style=str(pal["ink"]))
                    if pane_tag:
                        tag_col = pal["accent"] if ((in_a and dual_active == "A") or (in_b and dual_active == "B")) else pal["ready"]
                        out.append(pane_tag, style=f"bold {tag_col}")
                    out.append("\n")
                item_cursor += 1
                line_y += 1
        else:
            out.append("  p", style=f"bold {pal['accent']}")
            out.append(" pins active folder\n", style=str(pal["dim"]))
            line_y += 1

        # Other groups (clickable & keyboard-selectable when Dock focused)
        other_groups = [g for g in groups if g != grp]
        if other_groups:
            out.append("\n")
            line_y += 1
            out.append("OTHER GROUPS ", style=f"bold {pal['dim']}")
            out.append("[/]\n", style=f"bold {pal['accent']}")
            line_y += 1
            for og in other_groups[:5]:
                is_sel = focused and item_cursor == self.cursor
                cnt = len(app.bookmarks.pins_in_group(og))
                self._row_items.append(("group", og, line_y))
                prefix = "▸ " if is_sel else "· "
                name_w = max(6, w - 8)
                label_txt = f"{prefix}{clip(og, name_w).rstrip():<{name_w}} ({cnt})\n"
                if is_sel:
                    out.append(clip(label_txt, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(prefix, style=str(pal["dim"]))
                    out.append(f"{clip(og, name_w).rstrip():<{name_w}}", style=str(pal["source"]))
                    out.append(f" ({cnt})\n", style=str(pal["dim"]))
                item_cursor += 1
                line_y += 1

        # Recent roots (unpinned)
        pin_keys = {norm_key(b.path) for b in grp_pins}
        recents = [r for r in app.bookmarks.recents if not r.archived and norm_key(r.path) not in pin_keys][:3]
        if recents or not other_groups:
            out.append("\n")
            line_y += 1
            out.append("RECENT ROOTS ", style=f"bold {pal['dim']}")
            out.append("^O\n", style=f"bold {pal['accent']}")
            line_y += 1
            if recents:
                for rec in recents:
                    is_sel = focused and item_cursor == self.cursor
                    is_active = bool(active_key) and norm_key(rec.path) == active_key
                    self._row_items.append(("recent", rec.path, line_y))
                    prefix = "▸ " if is_sel else "  "
                    style = (
                        f"bold {pal['accent']} on {pal['selected']}"
                        if is_sel
                        else (f"bold {pal['accent']}" if is_active else str(pal["ink"]))
                    )
                    out.append(f"{prefix}{clip(rec.label, w - 3).rstrip()}\n", style=style)
                    item_cursor += 1
                    line_y += 1
            else:
                out.append("  ^O", style=f"bold {pal['accent']}")
                out.append(" all groups & hub\n", style=str(pal["dim"]))
                line_y += 1

        # Marked queue
        mq = app.marked
        out.append(f"\nMARKED QUEUE ({mq.count})\n", style=f"bold {pal['accent']}")
        if mq.count:
            for item in mq.items()[:4]:
                out.append(clip(f"  * {item.name}", w).rstrip() + "\n", style=str(pal["ink"]))
            if mq.count > 4:
                out.append(f"  +{mq.count - 4} more\n", style=str(pal["dim"]))
            out.append(clip(f"  {fmt_bytes(mq.total_bytes())} · c/m/z/s", w).rstrip() + "\n", style=str(pal["source"]))
            if dual_open:
                other = "B" if dual_active == "A" else "A"
                out.append(clip(f"  → Target: Pane {other}", w).rstrip() + "\n", style=f"bold {pal['ready']}")
            out.append(clip("  y Paths · X Clear", w).rstrip(), style=str(pal["dim"]))
        else:
            if dual_open:
                other = "B" if dual_active == "A" else "A"
                out.append(clip(f"  → Target: Pane {other}", w).rstrip() + "\n", style=f"bold {pal['ready']}")
                out.append("  Space marks items", style=str(pal["dim"]))
            else:
                out.append("  Space marks items\n  across folders", style=str(pal["dim"]))
        return out


class KeyLegendBar(Static):
    """Context-aware, width-tiered 1-row bottom key legend bar (replaces sparse default Footer)."""

    can_focus = False

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.size.width)
        out = Text(no_wrap=True, overflow="crop")
        try:
            focused = app.focused
        except Exception:
            focused = None
        fid = getattr(focused, "id", "") if focused is not None else ""

        dual_open = bool(getattr(app, "dual_open", False))
        dual_active = str(getattr(app, "dual_active_pane", "A"))
        dual_other = "B" if dual_active == "A" else "A"

        if fid != "filter-input" and fid != "dock":
            visual_active = False
            try:
                if dual_open and getattr(app, "pane_b_visual_anchor", None) is not None:
                    visual_active = True
                elif getattr(app, "view_mode", "workbench") == "explorer":
                    visual_active = getattr(app, "explorer_visual_anchor", None) is not None
                else:
                    visual_active = app.query_one("#tree", FolioTree).visual_anchor is not None
            except Exception:
                visual_active = False

            marked_n = app.marked.count
            if visual_active:
                out.append(" VISUAL ", style=f"bold {pal['ground']} on {pal['warn']}")
                out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
                vpairs = [
                    ("↑↓", "Sweep"),
                    ("v", "Keep"),
                    ("Esc", "Exit"),
                    ("c", f"Copy->{dual_other}" if dual_open else "Copy"),
                    ("m", f"Move->{dual_other}" if dual_open else "Move"),
                    ("z", "Zip"),
                    ("X", "Clear"),
                ]
                key_style = f"bold {pal['ground']} on {pal['accent']}"
                lbl_style = f"{pal['ink']} on {pal['elevated']}"
                sep_style = f"{pal['dim']} on {pal['elevated']}"
                for idx, (key, lbl) in enumerate(vpairs):
                    if idx:
                        out.append(" ", style=sep_style)
                    out.append(f" {key} ", style=key_style)
                    out.append(f" {lbl}", style=lbl_style)
                return out

            if marked_n > 0:
                if dual_open:
                    badge_txt = f" {marked_n} MARKED -> PANE {dual_other} " if w >= 112 else f" {marked_n} MARKED->{dual_other} "
                else:
                    badge_txt = f" {marked_n} MARKED "
                out.append(badge_txt, style=f"bold {pal['ground']} on {pal['ready']}")
                out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
                if dual_open and w >= 112:
                    mpairs = [
                        ("c", f"Copy->{dual_other}"),
                        ("m", f"Move->{dual_other}"),
                        ("z", "Zip"),
                        ("D", "Trash"),
                        ("y", "Paths"),
                        ("s", "Tool"),
                        ("\\", f"Pane {dual_other}"),
                        ("X", "Clear"),
                    ]
                    if w >= 145:
                        mpairs.extend([("v", "Range"), ("S", "Split")])
                elif dual_open:
                    mpairs = [
                        ("c", "Copy"),
                        ("m", "Move"),
                        ("z", "Zip"),
                        ("D", "Trash"),
                        ("\\", dual_other),
                        ("X", "Clear"),
                    ]
                elif w >= 112:
                    mpairs = [
                        ("c", "Copy"),
                        ("m", "Move"),
                        ("z", "Zip"),
                        ("D", "Trash"),
                        ("y", "Paths"),
                        ("s", "Tool"),
                        ("Spc", "+/-"),
                        ("^A", "All"),
                        ("X", "Clear"),
                    ]
                    if w >= 145:
                        mpairs.extend([("v", "Range"), ("?", "Keys")])
                else:
                    mpairs = [
                        ("c", "Copy"),
                        ("m", "Move"),
                        ("z", "Zip"),
                        ("D", "Trash"),
                        ("y", "Paths"),
                        ("X", "Clear"),
                    ]
                key_style = f"bold {pal['ground']} on {pal['accent']}"
                lbl_style = f"{pal['ink']} on {pal['elevated']}"
                sep_style = f"{pal['dim']} on {pal['elevated']}"
                for idx, (key, lbl) in enumerate(mpairs):
                    if idx:
                        out.append(" ", style=sep_style)
                    out.append(f" {key} ", style=key_style)
                    out.append(f" {lbl}", style=lbl_style)
                return out

        if fid != "filter-input" and fid != "dock" and fid == "pane-b":
            if w >= 112:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Unsplit"),
                    ("c", f"Copy->{dual_other}"),
                    ("m", f"Move->{dual_other}"),
                    ("Del", "Trash"),
                    ("n/N", "New"),
                    ("Spc", "Mark"),
                    ("o", "Sort"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
                if w >= 145:
                    pairs.insert(-2, ("1-9", "Pins"))
                    pairs.insert(-2, ("s", "Tools"))
                    pairs.insert(-2, (":", "PS"))
            elif w >= 92:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Split"),
                    ("c", f"Cp->{dual_other}"),
                    ("m", f"Mv->{dual_other}"),
                    ("Del", "Trash"),
                    ("Spc", "Mark"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
            else:
                pairs = [
                    ("\\", dual_other),
                    ("S", "Split"),
                    ("c", "Copy"),
                    ("m", "Move"),
                    ("Del", "Del"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
        elif getattr(app, "view_mode", "workbench") == "explorer":
            if fid == "filter-input":
                pairs = [
                    ("↵", "Find"),
                    ("Esc", "Browse"),
                    ("Alt+F", "Scope"),
                    ("Alt+H", "Hidden"),
                ]
            elif getattr(app, "explorer_finder_active", False) and w >= 104:
                if dual_open:
                    pairs = [
                        ("f", "Work"),
                        ("\\", f"Pane {dual_other}"),
                        ("S", "Split"),
                        ("/", "Find"),
                        ("p", "Pin"),
                        ("g", "Reveal"),
                        ("o", "Sort"),
                        ("↵", "Open"),
                        ("Esc", "Clear"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 145:
                        pairs.insert(-2, ("Spc", "Mark"))
                        pairs.insert(-2, ("Del", "Trash"))
                        pairs.insert(-2, ("Alt+F", "Scope"))
                else:
                    pairs = [
                        ("f", "Work"),
                        ("/", "Find"),
                        ("p", "Pin"),
                        ("^G", "Grp"),
                        ("g", "Reveal"),
                        ("o", "Sort"),
                        ("↵", "Open"),
                        ("Alt+F", "Scope"),
                        ("Esc", "Clear"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 145:
                        pairs.insert(-2, ("Spc", "Mark"))
                        if w >= 148:
                            pairs.insert(-2, ("S", "Split"))
                        pairs.insert(-2, ("w", "Mode"))
                        pairs.insert(-2, ("l", "Console"))
            elif w >= 104:
                if dual_open:
                    pairs = [
                        ("f", "Work"),
                        ("\\", f"Pane {dual_other}"),
                        ("S", "Split"),
                        ("/", "Find"),
                        ("p", "Pin"),
                        ("o", "Sort"),
                        ("↵", "Open"),
                        ("Tab", "Pane"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 145:
                        pairs.insert(-2, ("Spc", "Mark"))
                        pairs.insert(-2, ("Del", "Trash"))
                        pairs.insert(-2, ("d", "Drives"))
                else:
                    pairs = [
                        ("f", "Work"),
                        ("/", "Find"),
                        ("p", "Pin"),
                        ("^G", "Grp"),
                        ("[/]", "Grp"),
                        ("o", "Sort"),
                        ("↵", "Open"),
                        ("Tab", "Pane"),
                        ("d", "Drives"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 145:
                        pairs.insert(-2, ("Spc", "Mark"))
                        if w >= 148:
                            pairs.insert(-2, ("S", "Split"))
                        pairs.insert(-2, ("w", "Mode"))
                        pairs.insert(-2, ("l", "Console"))
            else:
                if dual_open:
                    pairs = [
                        ("f", "Work"),
                        ("\\", dual_other),
                        ("S", "Split"),
                        ("p", "Pin"),
                        ("↵", "Open"),
                        ("Tab", "Pane"),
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
        elif fid == "dock":
            if w >= 96:
                pairs = [
                    ("↑↓", "Select"),
                    ("↵", "Open/Grp"),
                    ("←→", "Group"),
                    ("p", "Unpin"),
                    ("^G", "Set grp"),
                    ("a", "Open"),
                    ("Tab", "Tree"),
                    ("?", "Keys"),
                ]
            else:
                pairs = [
                    ("↑↓", "Select"),
                    ("↵", "Open"),
                    ("←→", "Grp"),
                    ("^G", "Set"),
                    ("Tab", "Tree"),
                    ("?", "Keys"),
                ]
        elif fid == "filter-input":
            pairs = [
                ("↵", "Apply"),
                ("Esc", "Tree"),
                ("^F", "Content search"),
            ]
        elif dual_open:
            if w >= 112:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Unsplit"),
                    ("c", f"Copy->{dual_other}"),
                    ("m", f"Move->{dual_other}"),
                    ("Del", "Trash"),
                    ("n/N", "New"),
                    ("Spc", "Mark"),
                    ("o", "Sort"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
                if w >= 145:
                    pairs.insert(-2, ("1-9", "Pins"))
                    pairs.insert(-2, ("s", "Tools"))
                    pairs.insert(-2, (":", "PS"))
            elif w >= 92:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Split"),
                    ("c", f"Cp->{dual_other}"),
                    ("m", f"Mv->{dual_other}"),
                    ("Del", "Trash"),
                    ("Spc", "Mark"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
            else:
                pairs = [
                    ("\\", dual_other),
                    ("S", "Split"),
                    ("c", "Copy"),
                    ("m", "Move"),
                    ("Del", "Del"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
        elif w >= 112:
            pairs = [
                ("f", "Expl"),
                ("[/]", "Grp"),
                ("1-9", "Pins"),
                ("^O", "Hub"),
                ("Bksp", "Up"),
                ("/", "Filter"),
                ("s", "Tools"),
                (":", "PS"),
                ("?", "Keys"),
                ("^P", "Cmds"),
                ("q", "Quit"),
            ]
            if w >= 145:
                pairs.insert(-3, ("Spc", "Mark"))
                if w >= 148:
                    pairs.insert(-3, ("S", "Split"))
                if w >= 162:
                    pairs.insert(-3, ("Del", "Trash"))
                pairs.insert(-3, ("w", "Mode"))
                pairs.insert(-3, ("l", "Console"))
        elif w >= 92:
            pairs = [
                ("f", "Expl"),
                ("[/]", "Grp"),
                ("^O", "Hub"),
                ("/", "Filter"),
                ("s", "Tools"),
                (":", "PS"),
                ("?", "Keys"),
                ("q", "Quit"),
            ]
        else:
            pairs = [
                ("f", "Expl"),
                ("[/]", "Grp"),
                ("^O", "Hub"),
                ("/", "Filter"),
                ("s", "Tools"),
                ("?", "Keys"),
                ("q", "Quit"),
            ]

        key_style = f"bold {pal['ground']} on {pal['accent']}"
        lbl_style = f"{pal['ink']} on {pal['elevated']}"
        sep_style = f"{pal['dim']} on {pal['elevated']}"
        for idx, (key, lbl) in enumerate(pairs):
            if idx:
                out.append(" ", style=sep_style)
            out.append(f" {key} ", style=key_style)
            out.append(f" {lbl}", style=lbl_style)
        return out


class FolioTree(Static):
    """Non-wrapping adaptive center file & folder tree with proportional density bars."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
        Binding("shift+up", "range_up", "Range mark up", show=False),
        Binding("shift+down", "range_down", "Range mark down", show=False),
        Binding("pageup", "page_up", "Page up", show=False),
        Binding("pagedown", "page_down", "Page down", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("left", "collapse_node", "Collapse", show=False),
        Binding("h", "collapse_node", "Collapse", show=False),
        Binding("right", "expand_node", "Expand", show=False),
        Binding("u", "parent_folder", "Parent dir", show=False),
        Binding("space", "toggle_mark", "Mark", show=False),
        Binding("v", "toggle_visual", "Visual range", show=False),
        Binding("ctrl+a", "select_all_visible", "Select all", show=False),
        Binding("enter", "inspect", "Open", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.rows: list[tuple[Entry, int, int]] = []
        self.cursor: int = 0
        self._offset: int = 0
        self.mark_anchor: int | None = None
        self.visual_anchor: int | None = None
        self._visual_span_paths: set[str] = set()
        self._visual_preexisting: set[str] = set()

    def clear_visual_mode(self) -> None:
        self.visual_anchor = None
        self._visual_span_paths.clear()
        self._visual_preexisting.clear()

    def _is_markable(self, entry: Entry) -> bool:
        app: FolioApp = self.app  # type: ignore[assignment]
        return app.root is not None and entry.uid != app.root.uid

    def _apply_visual_span(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self.visual_anchor is None or not self.rows or app.root is None:
            return
        lo = max(0, min(self.visual_anchor, self.cursor))
        hi = min(len(self.rows) - 1, max(self.visual_anchor, self.cursor))
        new_entries = [self.rows[i][0] for i in range(lo, hi + 1) if self._is_markable(self.rows[i][0])]
        new_paths = {e.path for e in new_entries}
        drop_paths = [p for p in self._visual_span_paths if p not in new_paths and norm_key(p) not in self._visual_preexisting]
        if drop_paths:
            app.marked.unmark_many(drop_paths)
        if new_entries:
            app.marked.mark_many(new_entries, app.root.path)
        self._visual_span_paths = new_paths

    def rebuild(self, preserve: bool = True) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        selected_uid = self.current_entry().uid if preserve and self.current_entry() is not None else None
        active_query = app.content_query if app.content_search_active else app.filter_query
        self.rows = flatten_tree(app.root, app.expanded, app.sort_mode, active_query)
        if not self.rows:
            self.cursor = 0
            self._offset = 0
        else:
            if selected_uid is not None:
                self.cursor = next(
                    (i for i, (entry, _, _) in enumerate(self.rows) if entry.uid == selected_uid),
                    min(self.cursor, len(self.rows) - 1),
                )
            else:
                self.cursor = min(self.cursor, len(self.rows) - 1)
        self.refresh()

    def current_entry(self) -> Entry | None:
        if not self.rows:
            return None
        return self.rows[min(self.cursor, len(self.rows) - 1)][0]

    def _move(self, target: int) -> None:
        if not self.rows:
            return
        self.cursor = max(0, min(len(self.rows) - 1, target))
        if self.visual_anchor is not None:
            self._apply_visual_span()
        self.refresh()
        self.app.on_selection_changed()  # type: ignore[attr-defined]

    def action_prev_row(self) -> None:
        self._move(self.cursor - 1)

    def action_next_row(self) -> None:
        self._move(self.cursor + 1)

    def action_page_up(self) -> None:
        step = max(5, (self.size.height or 16) - 2)
        self._move(self.cursor - step)

    def action_page_down(self) -> None:
        step = max(5, (self.size.height or 16) - 2)
        self._move(self.cursor + step)

    def action_range_up(self) -> None:
        self._range_step(-1)

    def action_range_down(self) -> None:
        self._range_step(1)

    def _range_step(self, delta: int) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if not self.rows or app.root is None:
            return
        if self.mark_anchor is None:
            self.mark_anchor = self.cursor
        cur = self.current_entry()
        to_mark: list[Entry] = []
        if cur is not None and self._is_markable(cur):
            to_mark.append(cur)
        nxt = max(0, min(len(self.rows) - 1, self.cursor + delta))
        self.cursor = nxt
        nxt_entry = self.current_entry()
        if nxt_entry is not None and self._is_markable(nxt_entry):
            to_mark.append(nxt_entry)
        if to_mark:
            app.marked.mark_many(to_mark, app.root.path)
            app.log_event(f"Range selected · {app.marked.count} in queue")
        self.refresh()
        app.on_selection_changed()

    def action_toggle_visual(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if not self.rows or app.root is None:
            return
        if self.visual_anchor is not None:
            self.clear_visual_mode()
            app.log_event(f"Visual range locked · {app.marked.count} in queue")
            app.refresh_surfaces()
            return
        self.visual_anchor = self.cursor
        self.mark_anchor = self.cursor
        self._visual_preexisting = {norm_key(it.path) for it in app.marked.items()}
        self._visual_span_paths = set()
        self._apply_visual_span()
        app.log_event("Visual range mode · ↑↓ sweep · v keep · Esc exit")
        app.refresh_surfaces()

    def action_select_all_visible(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if not self.rows or app.root is None:
            return
        self.clear_visual_mode()
        selectable = [e for e, _, _ in self.rows if self._is_markable(e)]
        if not selectable:
            return
        marked_now, count = app.marked.toggle_all(selectable, app.root.path)
        verb = "Marked" if marked_now else "Unmarked"
        app.log_event(f"{verb} all {count} visible item(s) · {app.marked.count} in queue")
        app.refresh_surfaces()

    def action_first_row(self) -> None:
        self._move(0)

    def action_last_row(self) -> None:
        self._move(len(self.rows) - 1)

    def action_collapse_node(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur is None:
            return
        if cur.uid in app.expanded:
            app.expanded.discard(cur.uid)
            self.rebuild(preserve=True)
            app.on_selection_changed()
            return
        parent_uid = app.parents_by_key.get(cur.uid)
        if parent_uid is not None:
            idx = next((i for i, (e, _, _) in enumerate(self.rows) if e.uid == parent_uid), None)
            if idx is not None:
                self._move(idx)

    def action_expand_node(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur is not None and cur.kind == "folder":
            app.expanded.add(cur.uid)
            self.rebuild(preserve=True)
            app.prioritize_selection()

    def action_toggle_mark(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        cur = self.current_entry()
        if cur is None or app.root is None:
            return
        if cur.uid == app.root.uid:
            if len(self.rows) > 1:
                self._move(1)
            return
        self.clear_visual_mode()
        marked_now = app.marked.toggle(cur, app.root.path)
        self.mark_anchor = self.cursor
        verb = "Marked" if marked_now else "Unmarked"
        if self.cursor < len(self.rows) - 1:
            self.cursor += 1
        app.log_event(f"{verb} {cur.name} · {app.marked.count} in queue")
        app.on_selection_changed()

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        header_rows = 2 if getattr(app, "dual_open", False) else 1
        if not self.rows or event.y < header_rows:
            self.focus()
            return
        row_idx = self._offset + (event.y - header_rows)
        if row_idx < 0 or row_idx >= len(self.rows):
            self.focus()
            return
        self.focus()
        self.clear_visual_mode()
        if event.shift and app.root is not None:
            anchor = self.mark_anchor if self.mark_anchor is not None else self.cursor
            lo, hi = min(anchor, row_idx), max(anchor, row_idx)
            batch = [self.rows[i][0] for i in range(lo, hi + 1) if self._is_markable(self.rows[i][0])]
            if batch:
                app.marked.mark_many(batch, app.root.path)
                app.log_event(f"Range marked {len(batch)} item(s) · {app.marked.count} in queue")
            self.cursor = row_idx
            app.on_selection_changed()
            return
        self.cursor = row_idx
        self.mark_anchor = row_idx
        if event.ctrl and app.root is not None:
            cur = self.current_entry()
            if cur is not None and self._is_markable(cur):
                marked_now = app.marked.toggle(cur, app.root.path)
                verb = "Marked" if marked_now else "Unmarked"
                app.log_event(f"{verb} {cur.name} · {app.marked.count} in queue")
        app.on_selection_changed()

    def action_inspect(self) -> None:
        self.app.action_open_inspector()  # type: ignore[attr-defined]

    def action_parent_folder(self) -> None:
        self.app.action_parent_folder()  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.size.width)
        h = max(3, self.size.height)
        out = Text(no_wrap=True, overflow="crop")

        if app.root is None:
            out.append("  NO FOLDER OPEN\n\n", style=f"bold {pal['ink']}")
            out.append("  Press a to add a local folder.\n", style=str(pal["dim"]))
            out.append("  Press Ctrl+O to switch pinned/recent folders.", style=str(pal["dim"]))
            return out

        dual_open = bool(getattr(app, "dual_open", False))
        if dual_open:
            is_active = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_txt = " PANE A · ACTIVE " if is_active else " PANE A · → TARGET "
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_active else f"bold {pal['ground']} on {pal['ready']}"
            right_hint = "Alt+↓ / \\ Pane B" if (is_active and w >= 72) else ("\\ Pane B" if is_active else "\\ Focus A")
            out.append(role_txt, style=role_style)
            path_budget = max(8, w - len(role_txt) - len(right_hint) - 3)
            shown_path = tail_clip(app.root.path, path_budget)
            out.append(f" {shown_path}", style=f"bold {pal['ink']}" if is_active else str(pal["dim"]))
            used = len(role_txt) + 1 + len(shown_path)
            if w - used >= len(right_hint) + 1:
                out.append(" " * (w - used - len(right_hint)))
                out.append(right_hint, style=str(pal["source"] if is_active else pal["dim"]))
            out.append("\n")

        show_hits = app.content_search_active and bool(app.content_query)
        if w < 44:
            col_mode = "tiny"
            hdr_right = f"{'HITS' if show_hits else 'SIZE':>9}"
        elif show_hits:
            col_mode = "hits"
            hdr_right = f"{'SCALE':<8}  {'SIZE':>9}  {'HITS':>5}"
        elif w >= 84:
            col_mode = "ultra"
            hdr_right = f"{'SCALE':<14}  {'FILES':>7}  {'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
        elif w >= 72:
            col_mode = "full"
            hdr_right = f"{'SCALE':<8}  {'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
        elif w >= 50:
            col_mode = "med"
            hdr_right = f"{'SCALE':<8}  {'TYPE':<6}  {'SIZE':>9}"
        else:
            col_mode = "bar"
            hdr_right = f"{'SCALE':<8}  {'SIZE':>9}"

        sort_lbl = f"o {SORT_LABELS.get(app.sort_mode, 'NAME A-Z')}"
        vis_tag = " · VISUAL" if self.visual_anchor is not None else ""
        hdr_left = f"  NAME{vis_tag} · {sort_lbl}"
        if len(hdr_left) + len(hdr_right) + 2 > w:
            hdr_left = f"  NAME{vis_tag}" if len(f"  NAME{vis_tag}") + len(hdr_right) + 2 <= w else "  NAME"
        out.append(hdr_left, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_left) - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        if not self.rows:
            out.append("\n  No matching files or folders.\n", style=f"bold {pal['warn']}")
            out.append("  Press Esc to clear the active filter.", style=str(pal["dim"]))
            return out

        header_rows = 2 if dual_open else 1
        visible = max(1, h - header_rows)
        if self.cursor < self._offset:
            self._offset = self.cursor
        if self.cursor >= self._offset + visible:
            self._offset = self.cursor - visible + 1
        self._offset = min(self._offset, max(0, len(self.rows) - visible))

        q_active = bool(app.filter_query.strip()) or show_hits
        for idx in range(self._offset, min(len(self.rows), self._offset + visible)):
            entry, depth, sib_max = self.rows[idx]
            selected = idx == self.cursor
            is_marked = app.marked.contains(entry.path)
            ptr = "▸ " if selected else "  "
            mk = "* " if is_marked else "  "
            exp = "▾ " if (entry.kind == "folder" and (entry.uid in app.expanded or q_active)) else (
                "▸ " if entry.kind == "folder" else "  "
            )
            indent = "  " * depth
            err = " !" if entry.issue or entry.state in {"denied", "offline", "encrypted"} else ""
            prefix = ptr + mk + indent + exp

            name_w = max(8, w - len(prefix) - len(hdr_right) - 2 - len(err))
            row = Text(no_wrap=True, overflow="crop")
            row.append(ptr, style=str(pal["accent"]) if selected else str(pal["dim"]))
            row.append(mk, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
            row.append(indent + exp, style=str(pal["accent"]) if selected else str(pal["dim"]))
            row.append(clip(entry.name, name_w), style=f"bold {pal['accent']}" if (is_marked and not selected) else "")
            if err:
                row.append(err, style=f"bold {pal['alert']}")
            row.append("  ")

            bar_fg = str(pal["accent"] if selected and self.has_focus else pal["source"])
            bar_bg = str(pal["track"])
            size_str = fmt_bytes(entry.size, entry.state)
            type_str = clip(entry.filetype.split(" ")[0], 6)

            if col_mode == "tiny":
                val = str(entry.matches) if show_hits else size_str
                row.append(f"{val:>9}", style=str(pal["accent"] if show_hits and entry.matches else pal["source"]))
            elif col_mode == "hits":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {size_str:>9}")
                row.append(f"  {entry.matches:>5}", style=f"bold {pal['accent']}" if entry.matches else str(pal["dim"]))
            elif col_mode == "ultra":
                files_str = fmt_count(entry.files, entry.state) if entry.kind == "folder" else "—"
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 14, bar_fg, bar_bg))
                row.append(f"  {files_str:>7}  {type_str}  {size_str:>9}  {clip(fmt_time(entry.modified), 11)}")
            elif col_mode == "full":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {type_str}  {size_str:>9}  {clip(fmt_time(entry.modified), 11)}")
            elif col_mode == "med":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {type_str}  {size_str:>9}")
            else:
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg, bar_bg))
                row.append(f"  {size_str:>9}")

            if selected:
                fg = str(pal["accent"] if self.has_focus else pal["ink"])
                row.stylize(f"bold {fg} on {pal['selected']}")
            elif entry.issue or entry.state in {"denied", "offline", "encrypted"}:
                row.stylize(str(pal["alert"]))
            elif entry.state in {"partial", "stale"}:
                row.stylize(str(pal["dim"]))
            out.append_text(row)
            if idx < min(len(self.rows), self._offset + visible) - 1:
                out.append("\n")
        return out


class SecondaryFolderPane(Static):
    """Stacked Bottom Pane B for Option A Dual-Folder Split (fast 1-level listing + full multi-select)."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
        Binding("shift+up", "range_up", "Range mark up", show=False),
        Binding("shift+down", "range_down", "Range mark down", show=False),
        Binding("pageup", "page_up", "Page up", show=False),
        Binding("pagedown", "page_down", "Page down", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("home", "first_row", "Top", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("end", "last_row", "Bottom", show=False),
        Binding("enter", "open_or_drill", "Open/Drill", show=False),
        Binding("right", "drill_in", "Drill in", show=False),
        Binding("left", "parent_dir", "Parent dir", show=False),
        Binding("h", "parent_dir", "Parent dir", show=False),
        Binding("u", "parent_dir", "Parent dir", show=False),
        Binding("space", "toggle_mark", "Mark", show=False),
        Binding("v", "toggle_visual", "Visual range", show=False),
        Binding("ctrl+a", "select_all", "Select all", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._offset: int = 0
        self._sort_hit_cols: tuple[int, int] = (-1, -1)

    def action_prev_row(self) -> None:
        self.app.pane_b_move(-1)  # type: ignore[attr-defined]

    def action_next_row(self) -> None:
        self.app.pane_b_move(1)  # type: ignore[attr-defined]

    def action_page_up(self) -> None:
        step = max(4, (self.size.height or 12) - 2)
        self.app.pane_b_move(-step)  # type: ignore[attr-defined]

    def action_page_down(self) -> None:
        step = max(4, (self.size.height or 12) - 2)
        self.app.pane_b_move(step)  # type: ignore[attr-defined]

    def action_first_row(self) -> None:
        self.app.pane_b_set_cursor(0)  # type: ignore[attr-defined]

    def action_last_row(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        total = len(app.pane_b_listing.folders) + len(app.pane_b_listing.files)
        if total > 0:
            app.pane_b_set_cursor(total - 1)

    def action_range_up(self) -> None:
        self.app.pane_b_range_step(-1)  # type: ignore[attr-defined]

    def action_range_down(self) -> None:
        self.app.pane_b_range_step(1)  # type: ignore[attr-defined]

    def action_open_or_drill(self) -> None:
        self.app.pane_b_drill_in(inspect_files=True)  # type: ignore[attr-defined]

    def action_drill_in(self) -> None:
        self.app.pane_b_drill_in(inspect_files=False)  # type: ignore[attr-defined]

    def action_parent_dir(self) -> None:
        self.app.pane_b_glide_up()  # type: ignore[attr-defined]

    def action_toggle_mark(self) -> None:
        self.app.pane_b_toggle_mark(advance=True)  # type: ignore[attr-defined]

    def action_toggle_visual(self) -> None:
        self.app.pane_b_toggle_visual()  # type: ignore[attr-defined]

    def action_select_all(self) -> None:
        self.app.pane_b_select_all()  # type: ignore[attr-defined]

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        self.focus()
        if event.y == 1:
            lo, hi = self._sort_hit_cols
            if lo >= 0 and lo <= event.x <= hi:
                app.pane_b_cycle_sort()
            return
        if event.y < 2:
            return
        row_idx = self._offset + (event.y - 2)
        app.pane_b_click_select(row_idx, ctrl=event.ctrl, shift=event.shift, double=(event.chain >= 2))

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.size.width)
        h = max(3, self.size.height)
        out = Text(no_wrap=True, overflow="crop")
        self._sort_hit_cols = (-1, -1)

        is_active = app.dual_active_pane == "B"
        role_txt = " PANE B · ACTIVE " if is_active else " PANE B · → TARGET "
        role_style = f"bold {pal['ground']} on {pal['accent']}" if is_active else f"bold {pal['ground']} on {pal['ready']}"
        right_hint = "Alt+↑ / \\ Pane A" if (is_active and w >= 72) else ("\\ Pane A" if is_active else "\\ Focus B")
        dir_path = app.pane_b_dir or "No folder open"
        out.append(role_txt, style=role_style)
        path_budget = max(8, w - len(role_txt) - len(right_hint) - 3)
        shown_path = tail_clip(dir_path, path_budget)
        out.append(f" {shown_path}", style=f"bold {pal['ink']}" if is_active else str(pal["dim"]))
        used = len(role_txt) + 1 + len(shown_path)
        if w - used >= len(right_hint) + 1:
            out.append(" " * (w - used - len(right_hint)))
            out.append(right_hint, style=str(pal["source"] if is_active else pal["dim"]))
        out.append("\n")

        # Line 1: Column header with clickable sort pill
        show_mtime = w >= 66
        show_type = w >= 42
        if show_mtime:
            hdr_right = f"{'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
        elif show_type:
            hdr_right = f"{'TYPE':<6}  {'SIZE':>9}"
        else:
            hdr_right = f"{'SIZE':>9}"

        vis_tag = " · VISUAL" if app.pane_b_visual_anchor is not None else ""
        sort_lbl = f"o {EXPLORER_SORT_LABELS.get(app.pane_b_sort, 'A-Z')}"
        base_left = f"  NAME{vis_tag}"
        if len(base_left) + 3 + len(sort_lbl) + len(hdr_right) + 2 <= w:
            out.append(base_left + " · ", style=f"bold {pal['dim']}")
            s_start = len(base_left) + 3
            self._sort_hit_cols = (s_start, s_start + len(sort_lbl) - 1)
            out.append(sort_lbl, style=f"bold {pal['source'] if is_active else pal['dim']}")
            hdr_left_len = s_start + len(sort_lbl)
        else:
            lbl = base_left if len(base_left) + len(hdr_right) + 2 <= w else "  NAME"
            out.append(lbl, style=f"bold {pal['dim']}")
            hdr_left_len = len(lbl)
        out.append(" " * max(1, w - hdr_left_len - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        listing = app.pane_b_listing
        if listing.error:
            out.append(f"  ! {clip(listing.error, max(10, w - 4)).rstrip()}", style=f"bold {pal['alert']}")
            return out

        total = len(listing.folders) + len(listing.files)
        if total == 0:
            out.append(
                clip("  Empty folder · n New file · N New folder · Backspace Up", w).rstrip(),
                style=str(pal["dim"]),
            )
            return out

        visible = max(1, h - 2)
        cursor = max(0, min(app.pane_b_cursor, total - 1))
        if cursor < self._offset:
            self._offset = cursor
        if cursor >= self._offset + visible:
            self._offset = cursor - visible + 1
        self._offset = min(self._offset, max(0, total - visible))

        pin_keys = {norm_key(b.path) for b in app.bookmarks.pins}
        n_folders = len(listing.folders)
        end_idx = min(total, self._offset + visible)
        for idx in range(self._offset, end_idx):
            is_dir = idx < n_folders
            selected = idx == cursor
            if is_dir:
                fld = listing.folders[idx]
                item_path = fld.path
                item_name = fld.name
                is_pinned = norm_key(item_path) in pin_keys
                type_str = "Folder"
                size_str = "—"
                mtime_val = fld.modified
                exp = "▸ "
                pin_tag = " ★" if is_pinned else ""
            else:
                fl = listing.files[idx - n_folders]
                item_path = fl.path
                item_name = fl.name
                type_str = clip("LINK" if fl.is_link else fl.ext, 6)
                size_str = fmt_bytes(fl.size)
                mtime_val = fl.modified
                exp = "  "
                pin_tag = ""

            is_marked = app.marked.contains(item_path)
            ptr = "▸ " if selected else "  "
            mk = "* " if is_marked else "  "
            prefix = ptr + mk + exp
            name_w = max(8, w - len(prefix) - len(hdr_right) - 2 - len(pin_tag))

            row = Text(no_wrap=True, overflow="crop")
            row.append(ptr, style=str(pal["accent"] if (selected and is_active) else pal["dim"]))
            row.append(mk, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
            row.append(exp, style=str(pal["accent"] if (selected and is_active) else (pal["source"] if is_dir else pal["dim"])))
            row.append(
                clip(item_name, name_w),
                style=f"bold {pal['accent']}" if (is_marked and not selected) else (str(pal["source"]) if (is_dir and not selected) else ""),
            )
            if pin_tag:
                row.append(pin_tag, style=f"bold {pal['accent']}")
            row.append("  ")

            if show_mtime:
                row.append(f"{type_str:<6}  {size_str:>9}  {clip(fmt_time(mtime_val), 11)}")
            elif show_type:
                row.append(f"{type_str:<6}  {size_str:>9}")
            else:
                row.append(f"{size_str:>9}")

            if selected:
                fg = str(pal["accent"] if (is_active and self.has_focus) else pal["ink"])
                row.stylize(f"bold {fg} on {pal['selected']}")
            out.append_text(row)
            if idx < end_idx - 1:
                out.append("\n")
        return out


class DossierInspector(VerticalScroll):
    """Right Live Dossier Inspector: 2x3 action chips, folder profile, streaming file preview."""

    can_focus = True
    BINDINGS = [
        Binding("enter", "explorer_open", "Open in Workbench", show=False),
        Binding("left", "explorer_back", "Back to Explorer pane", show=False),
    ]

    def action_explorer_open(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if app.view_mode == "explorer":
            app.explorer_open_in_workbench()

    def action_explorer_back(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if getattr(app, "dual_open", False) and getattr(app, "dual_active_pane", "A") == "B":
            app.query_one("#pane-b", SecondaryFolderPane).focus()
            return
        if app.view_mode == "explorer":
            target = (
                "#explorer-right"
                if (app.explorer_finder_active or app._explorer_last_focus_pane == "right")
                else "#explorer-center"
            )
            app.query_one(target).focus()

    def compose(self) -> ComposeResult:
        yield Static(id="inspector-body")

    def update_view(self, entry: Entry | None, preview: FilePreview | None) -> None:
        self.query_one("#inspector-body", Static).update(self._build_text(entry, preview))

    def update_explorer_view(
        self,
        *,
        name: str,
        path: str,
        is_dir: bool,
        size: int | None,
        modified: float | None,
        filetype: str,
        pinned_group: str = "",
        listing: DirListing | None = None,
        preview: FilePreview | None = None,
        pending: bool = False,
        is_finder: bool = False,
        pane_badge: str = "",
    ) -> None:
        self.query_one("#inspector-body", Static).update(
            self._build_explorer_text(
                name=name,
                path=path,
                is_dir=is_dir,
                size=size,
                modified=modified,
                filetype=filetype,
                pinned_group=pinned_group,
                listing=listing,
                preview=preview,
                pending=pending,
                is_finder=is_finder,
                pane_badge=pane_badge,
            )
        )

    def _append_preview_body(self, out: Text, preview: FilePreview | None, w: int, pal: dict[str, str], big: bool) -> None:
        if preview is None:
            out.append("Preview pending…\n", style=str(pal["dim"]))
            return
        if preview.kind in {"error", "encrypted", "link", "empty"}:
            tone = str(pal["alert"] if preview.kind in {"error", "encrypted"} else pal["warn"] if preview.kind == "link" else pal["dim"])
            out.append(f"{preview.note}\n", style=f"bold {tone}")
            return
        if preview.kind == "binary":
            out.append("BINARY HEX + STRINGS PREVIEW\n", style=f"bold {pal['accent']}")
            hex_limit = 18 if big else 10
            for ln in preview.hex_lines[:hex_limit]:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["source"]))
            if preview.strings:
                out.append("\nSTRINGS SAMPLE\n", style=f"bold {pal['dim']}")
                if big:
                    cur_line = ""
                    shown_lines = 0
                    for token in preview.strings:
                        candidate = f"{cur_line} · {token}" if cur_line else token
                        if cur_line and len(candidate) > w:
                            out.append(clip(cur_line, w).rstrip() + "\n", style=str(pal["ink"]))
                            shown_lines += 1
                            if shown_lines >= 3:
                                cur_line = ""
                                break
                            cur_line = token
                        else:
                            cur_line = candidate
                    if cur_line:
                        out.append(clip(cur_line, w).rstrip() + "\n", style=str(pal["ink"]))
                else:
                    out.append(clip(" · ".join(preview.strings), w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(f"\n{preview.note}\n", style=str(pal["dim"]))
            return

        hdr_lbl = "ZIP ARCHIVE MANIFEST\n" if preview.encoding == "ZIP" else "HEAD PREVIEW\n"
        out.append(hdr_lbl, style=f"bold {pal['source']}")
        for ln in preview.head_lines:
            out.append(clip(ln, w).rstrip() + "\n", style=str(pal["ink"]))
        if preview.tail_lines:
            tail_hdr = "\nARCHIVE NOTES\n" if preview.encoding == "ZIP" else "\nTAIL PREVIEW\n"
            out.append(tail_hdr, style=f"bold {pal['dim']}")
            for ln in preview.tail_lines:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["dim"]))
        out.append(f"\n{preview.note}\n", style=str(pal["dim"]))

    def _build_explorer_text(
        self,
        *,
        name: str,
        path: str,
        is_dir: bool,
        size: int | None,
        modified: float | None,
        filetype: str,
        pinned_group: str,
        listing: DirListing | None,
        preview: FilePreview | None,
        pending: bool,
        is_finder: bool,
        pane_badge: str = "",
    ) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.size.width - 2)
        big = bool(getattr(app, "is_big_screen", False))
        out = Text()

        if not path:
            out.append("Select a folder or file to preview.\n", style=str(pal["dim"]))
            return out

        badge = pane_badge or ("HIT DOSSIER" if is_finder else "LIVE DOSSIER")
        out.append(f"{badge}", style=f"bold {pal['accent'] if pane_badge else pal['dim']}")
        if pinned_group:
            out.append(f"  ★ {clip(pinned_group, 14).rstrip()}", style=f"bold {pal['accent']}")
        out.append("\n")
        out.append(clip(name or path, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        size_txt = "Folder" if is_dir else fmt_bytes(size)
        meta_line = f"{filetype} · {size_txt} · {fmt_time(modified)}"
        out.append(clip(meta_line, w).rstrip() + "\n", style=str(pal["source"]))
        out.append(clip(tail_clip(path, w), w).rstrip() + "\n", style=str(pal["dim"]))

        out.append("\n")
        if pane_badge:
            if w >= 68:
                chips = [("e", "Open"), ("y", "Path"), ("c", "Copy"), ("m", "Move"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")]
                for k, lbl in chips:
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")
            else:
                for chip_row in (
                    [("e", "Open  "), ("c", "Copy  "), ("m", "Move  ")],
                    [("z", "Zip   "), ("D", "Del   "), ("y", "Path  ")],
                ):
                    for k, lbl in chip_row:
                        out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                        out.append(f" {lbl} ", style=str(pal["ink"]))
                    out.append("\n")
        elif w >= 68:
            chips = [("↵", "Work"), ("p", "Pin"), ("^G", "Grp"), ("y", "Path"), ("D", "Del"), ("e", "Open"), ("!", "Sh")]
            for k, lbl in chips:
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        else:
            for chip_row in (
                [("↵", "Work  "), ("p", "Pin   "), ("^G", "Group ")],
                [("y", "Path  "), ("e", "Open  "), ("!", "Shell ")],
            ):
                for k, lbl in chip_row:
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")

        out.append("─" * min(w, 80 if big else 64) + "\n", style=str(pal["track"]))

        if is_dir:
            out.append("SHALLOW FOLDER SUMMARY\n", style=f"bold {pal['dim']}")
            if listing is not None and listing.error:
                out.append(f"! {listing.error}\n", style=f"bold {pal['alert']}")
            elif listing is not None:
                direct_bytes = sum(f.size or 0 for f in listing.files)
                out.append(
                    f"  {len(listing.folders):,} folder(s) · {len(listing.files):,} direct file(s) · {fmt_bytes(direct_bytes)}\n",
                    style=str(pal["ink"]),
                )
                out.append("\nDIRECT ITEMS\n", style=f"bold {pal['dim']}")
                shown = 0
                nw = max(10, w - 16)
                for sub in listing.folders[:6]:
                    out.append(f"  [DIR ] {clip(sub.name, nw).rstrip()}\n", style=str(pal["source"]))
                    shown += 1
                for fl in listing.files[: max(0, 12 - shown)]:
                    out.append(
                        f"  {clip(fl.name, nw)}  {fmt_bytes(fl.size):>9}\n",
                        style=str(pal["ink"]),
                    )
                    shown += 1
                if shown == 0:
                    out.append("  Empty folder\n", style=str(pal["dim"]))
            else:
                out.append("  Instant preview · no recursive scan needed\n", style=str(pal["dim"]))
            if pane_badge:
                pane_a = app._pane_a_dir() if hasattr(app, "_pane_a_dir") else ""
                a_lbl = os.path.basename(pane_a.rstrip(os.sep)) or pane_a
                if a_lbl:
                    out.append(
                        "\n" + clip(f"Target: → Pane A ({a_lbl})", w).rstrip() + "\n",
                        style=f"bold {pal['ready']}",
                    )
            else:
                out.append("\n  Press Enter to open full recursive survey in Workbench\n", style=str(pal["dim"]))
            return out

        if pending:
            out.append("Reading bounded preview…\n", style=str(pal["dim"]))
            return out
        self._append_preview_body(out, preview, w, pal, big)
        return out

    def _build_text(self, entry: Entry | None, preview: FilePreview | None) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.size.width - 2)
        big = bool(getattr(app, "is_big_screen", False))
        out = Text()

        if entry is None:
            out.append("Select a file or folder to inspect.\n", style=str(pal["dim"]))
            return out

        out.append(clip(entry.name, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        meta_line = f"{entry.filetype} · {fmt_bytes(entry.size, entry.state)} · {fmt_time(entry.modified)}"
        out.append(clip(meta_line, w).rstrip() + "\n", style=str(pal["source"]))
        out.append(clip(entry.path, w).rstrip() + "\n", style=str(pal["dim"]))

        # Balanced Quick-Action Chip Deck (1-row only when w >= 68 so chips never wrap)
        out.append("\n")
        row1 = [("e", "Open    "), ("x", "Explorer"), ("y", "CopyPath")]
        row2 = [("c", "Copy    "), ("m", "Move    "), ("D", "Delete  ")]
        if w >= 74:
            for k, lbl in (("e", "Open"), ("x", "FM"), ("y", "Path"), ("c", "Copy"), ("m", "Move"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")):
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        elif w >= 68:
            for k, lbl in (("e", "Open"), ("y", "Path"), ("c", "Copy"), ("m", "Move"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")):
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        else:
            for chip_row in (row1, row2):
                for k, lbl in chip_row:
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {pal['accent']}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")

        out.append("─" * min(w, 80 if big else 64) + "\n", style=str(pal["track"]))

        if entry.issue or entry.state in {"denied", "offline"}:
            out.append(f"! {entry.issue or entry.state.upper()}\n", style=f"bold {pal['alert']}")
            if entry.kind == "folder" and entry.files is None:
                return out

        if entry.kind == "folder":
            count_lbl = fmt_count(entry.files, entry.state)
            prof_hdr = clip(f"FORMAT PROFILE · {count_lbl} files · b {app.bar_form.upper()}", w).rstrip()
            out.append(f"{prof_hdr}\n", style=f"bold {pal['dim']}")
            prof = format_profile(entry)
            if prof:
                pmax = max(cnt for _, cnt in prof)
                bar_w = 14 if (big and w >= 52) else 10
                lw = max(8, w - (bar_w + 11))
                for lbl, cnt in prof:
                    out.append(clip(lbl, lw) + " ")
                    out.append_text(render_bar(cnt, pmax, app.bar_form, bar_w, str(pal["source"]), str(pal["track"])))
                    out.append(f" {cnt:>6,}\n", style=str(pal["ink"]))
            else:
                note = "Scanning folder…" if app.scan_running else "Empty folder (0 files)"
                out.append(f"  {note}\n", style=str(pal["dim"]))

            out.append("\nDIRECT ITEMS\n", style=f"bold {pal['dim']}")
            direct_limit = 12 if big else 6
            if entry.children:
                for child in entry.children[:direct_limit]:
                    nw = max(8, w - 14)
                    out.append(f"  {clip(child.name, nw)}  {fmt_bytes(child.size, child.state):>9}\n", style=str(pal["ink"]))
            else:
                out.append("  No direct children\n", style=str(pal["dim"]))
            out.append(f"\nSurvey: {entry.state.upper()} · {entry.scanned_at}\n", style=str(pal["dim"]))
            if getattr(app, "dual_open", False) and getattr(app, "pane_b_dir", ""):
                b_lbl = os.path.basename(app.pane_b_dir.rstrip(os.sep)) or app.pane_b_dir
                out.append(
                    clip(f"Target: → Pane B ({b_lbl})", w).rstrip() + "\n",
                    style=f"bold {pal['ready']}",
                )
            else:
                top_dests = app.bookmarks.recent_destinations(group=app.active_group, limit=1)
                if top_dests:
                    td = top_dests[0]
                    out.append(
                        clip(f"Target: → {td.label} ({td.uses}× recent)", w).rstrip() + "\n",
                        style=str(pal["ready"]),
                    )
            return out

        # File match evidence section (when Ctrl+F content search found hits here)
        fmatch = app.content_matches.get(norm_key(entry.path))
        if fmatch is not None and fmatch.excerpts:
            out.append(f"MATCH EVIDENCE · {fmatch.count} hit(s)\n", style=f"bold {pal['accent']}")
            for ex in fmatch.excerpts:
                out.append(f" ↳ {ex.location}\n", style=str(pal["source"]))
                out.append(f"   {clip(ex.text, max(10, w - 4)).rstrip()}\n", style=str(pal["ink"]))
            out.append("\n")

        self._append_preview_body(out, preview, w, pal, big)
        return out


class EventLog(Vertical):
    """Single-line bounded latest event strip + `l` expandable RichLog history (`markup=False`)."""

    MAX_ENTRIES = 200
    LEVELS = {
        "information": ("i", "INFO"),
        "warning": ("!", "WARN"),
        "error": ("×", "ERROR"),
    }

    def __init__(self) -> None:
        super().__init__(id="event-log")
        self.latest = Static(" l LOG · Ready", id="event-latest")
        self.history = RichLog(id="event-history", min_width=20, wrap=True, markup=False)
        self.entries: list[tuple[str, str, str]] = []
        self.total_events = 0

    def compose(self) -> ComposeResult:
        yield self.latest
        yield self.history

    def record(self, message: str, severity: str = "information", timestamp: str | None = None) -> None:
        moment = timestamp or datetime.now().strftime("%H:%M:%S")
        self.entries.append((moment, severity, message))
        self.total_events += 1
        if len(self.entries) > self.MAX_ENTRIES:
            self.entries.pop(0)
            self.retheme()
        else:
            self._write_entry(moment, severity, message)
        self._show_latest()

    def _color_for(self, severity: str) -> str:
        pal = self.app.pal  # type: ignore[attr-defined]
        if severity == "error":
            return str(pal["alert"])
        if severity == "warning":
            return str(pal["warn"])
        return str(pal["accent"])

    def _write_entry(self, moment: str, severity: str, message: str) -> None:
        mark, label = self.LEVELS.get(severity, self.LEVELS["information"])
        pal = self.app.pal  # type: ignore[attr-defined]
        row = Text(f"{moment}  {mark} {label:<5} · ", style=f"bold {self._color_for(severity)}")
        row.append(message, style=str(pal["ink"]))
        self.history.write(row)

    def _show_latest(self) -> None:
        pal = self.app.pal  # type: ignore[attr-defined]
        if not self.entries:
            self.latest.update(Text(" l LOG · Ready", style=str(pal["dim"])))
            return
        moment, severity, message = self.entries[-1]
        mark, label = self.LEVELS.get(severity, self.LEVELS["information"])
        discarded = self.total_events - len(self.entries)
        extra = f" +{discarded} old" if discarded else ""
        row = Text(f" l LOG{extra} · {moment} {mark} {label} · ", style=f"bold {self._color_for(severity)}")
        row.append(message, style=str(pal["ink"]))
        self.latest.update(row)

    def retheme(self) -> None:
        self.history.clear()
        for moment, severity, message in self.entries:
            self._write_entry(moment, severity, message)
        self._show_latest()


class CockpitConsole(Horizontal):
    """Big-Screen Option C docked 7-row split console: Marked Queue Staging | Live Activity & Last Tool."""

    can_focus = False

    def __init__(self) -> None:
        super().__init__(id="cockpit-console", classes="hidden")
        self.queue_pane = Static(id="cockpit-queue")
        self.activity_pane = Static(id="cockpit-activity")

    def compose(self) -> ComposeResult:
        yield self.queue_pane
        yield self.activity_pane

    def refresh_cockpit(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        total_w = max(80, app.size.width)
        qw = max(32, (self.queue_pane.content_size.width or (total_w // 2 - 3)))
        aw = max(32, (self.activity_pane.content_size.width or (total_w - total_w // 2 - 3)))

        # Left pane: Marked Queue Staging
        q_out = Text(no_wrap=True, overflow="crop")
        items = app.marked.items()
        count = len(items)
        total_bytes = fmt_bytes(app.marked.total_bytes()) if count else "0 B"
        q_hdr_left = f"MARKED QUEUE ({count} · {total_bytes})"
        q_hdr_right = "c/m/z/s · X Clear" if qw >= len(q_hdr_left) + 19 else "c/m/z · X"
        q_out.append("MARKED QUEUE ", style=f"bold {pal['accent']}")
        q_out.append(f"({count} · {total_bytes})", style=str(pal["source"]))
        q_pad = max(1, qw - len(q_hdr_left) - len(q_hdr_right))
        if len(q_hdr_left) + 1 + len(q_hdr_right) <= qw:
            q_out.append(" " * q_pad)
            q_out.append(q_hdr_right, style=str(pal["dim"]))
        q_out.append("\n")
        q_out.append("─" * qw + "\n", style=str(pal["track"]))

        if not items:
            q_out.append(clip("  Queue empty · press Space on any file or folder to stage", qw).rstrip() + "\n", style=str(pal["dim"]))
            q_out.append(clip("  Stage across folders, then run c Copy · m Move · z Zip · s Tool", qw).rstrip(), style=str(pal["dim"]))
        else:
            max_rows = 5
            show_items = items[: max_rows - 1] if count > max_rows else items[:max_rows]
            for idx, item in enumerate(show_items):
                tag = "[DIR ]" if item.kind == "folder" else "[FILE]"
                sz = "folder" if item.kind == "folder" else fmt_bytes(item.size)
                path_w = max(10, qw - 20)
                q_out.append("  ", style=str(pal["dim"]))
                q_out.append(tag, style=f"bold {pal['accent']}" if item.kind == "folder" else f"bold {pal['source']}")
                q_out.append(f" {tail_clip(item.path, path_w):<{path_w}} ", style=str(pal["ink"]))
                q_out.append(f"{sz:>9}", style=str(pal["dim"]))
                if idx < len(show_items) - 1 or count > max_rows:
                    q_out.append("\n")
            if count > max_rows:
                more = count - len(show_items)
                q_out.append(
                    clip(f"  +{more:,} more staged · press c/m/z/s to run or X to clear", qw).rstrip(),
                    style=str(pal["source"]),
                )
        self.queue_pane.update(q_out)

        # Right pane: Live Activity & Last Tool Output
        a_out = Text(no_wrap=True, overflow="crop")
        a_left = "ACTIVITY & LAST TOOL"
        tool_ok = getattr(app, "last_tool_ok", None)
        tool_tag = (" OK " if tool_ok else " ERR ") if tool_ok is not None else ""
        a_right = "l Collapse"
        a_out.append(a_left, style=f"bold {pal['accent']}")
        if tool_tag:
            a_out.append(" ")
            t_style = f"bold {pal['ground']} on {pal['ready']}" if tool_ok else f"bold {pal['ground']} on {pal['alert']}"
            a_out.append(tool_tag, style=t_style)
        used_a = len(a_left) + (len(tool_tag) + 1 if tool_tag else 0)
        if used_a + 1 + len(a_right) <= aw:
            a_out.append(" " * (aw - used_a - len(a_right)))
            a_out.append(a_right, style=str(pal["dim"]))
        a_out.append("\n")
        a_out.append("─" * aw + "\n", style=str(pal["track"]))

        tool_snippet = getattr(app, "last_tool_snippet", "")
        entries = list(app.event_log.entries)
        rows_budget = 5
        lines_written = 0
        if tool_snippet:
            rows_budget = 4
            t_col = str(pal["ready"] if tool_ok else pal["alert"])
            a_out.append("> ", style=f"bold {t_col}")
            a_out.append(clip(tool_snippet, max(10, aw - 2)).rstrip(), style=str(pal["ink"]))
            lines_written += 1

        recent = entries[-rows_budget:] if entries else []
        if not recent and not tool_snippet:
            a_out.append(clip("  Ready · recent file operations & PowerShell results stream here", aw).rstrip(), style=str(pal["dim"]))
        else:
            for moment, severity, message in recent:
                if lines_written:
                    a_out.append("\n")
                mark, _lbl = EventLog.LEVELS.get(severity, EventLog.LEVELS["information"])
                col = app.event_log._color_for(severity)
                prefix = f"{moment} {mark} "
                a_out.append(prefix, style=f"bold {col}")
                a_out.append(clip(message, max(8, aw - len(prefix))).rstrip(), style=str(pal["ink"]))
                lines_written += 1
        self.activity_pane.update(a_out)
