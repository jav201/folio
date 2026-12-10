"""Folio Rail TUI widgets: QuickDock, FolioTree, DossierInspector, EventLog."""
from __future__ import annotations

import os
from datetime import datetime
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.widgets import RichLog, Static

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


class QuickDock(Static):
    """Left Quick-Access Dock (Option 1): Group Switcher [ / ], [1]-[9] pins, Other Groups, Marked Queue."""

    can_focus = True

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(16, self.size.width - 1)
        out = Text(no_wrap=True, overflow="crop")
        active_key = norm_key(app.root.path) if app.root is not None else ""

        groups = app.bookmarks.groups()
        grp = app.active_group if app.active_group in groups else groups[0]
        grp_pins = app.bookmarks.pins_in_group(grp)

        pill = clip(f"◀ {grp.upper()} ({len(grp_pins)}) ▶", w).rstrip()
        out.append(pill + "\n", style=f"bold {pal['ground']} on {pal['accent']}")
        hint = "  [ / ] switch group" if len(groups) > 1 else "  ^G assign group"
        out.append(clip(hint, w).rstrip() + "\n\n", style=str(pal["dim"]))

        if grp_pins:
            for idx, bm in enumerate(grp_pins, start=1):
                active = bool(active_key) and norm_key(bm.path) == active_key
                offline = not os.path.isdir(bm.path)
                if offline:
                    line = f"[{idx}] {clip(bm.label, w - 7).rstrip()} !\n"
                    out.append(line, style=str(pal["alert"]))
                else:
                    line = f"[{idx}] {clip(bm.label, w - 5).rstrip()}\n"
                    style = f"bold {pal['accent']} on {pal['selected']}" if active else str(pal["ink"])
                    out.append(line, style=style)
        else:
            out.append("  p pins active root\n", style=str(pal["dim"]))

        other_groups = [g for g in groups if g != grp]
        if other_groups:
            out.append("\nOTHER GROUPS\n", style=f"bold {pal['dim']}")
            for og in other_groups[:4]:
                cnt = len(app.bookmarks.pins_in_group(og))
                line = f"  · {clip(og, max(6, w - 9)).rstrip():<9} ({cnt})\n"
                out.append(clip(line, w).rstrip() + "\n", style=str(pal["dim"]))
        else:
            out.append("\nRECENT ROOTS\n", style=f"bold {pal['dim']}")
            pin_keys = {norm_key(b.path) for b in grp_pins}
            recents = [r for r in app.bookmarks.recents if not r.archived and norm_key(r.path) not in pin_keys][:4]
            if recents:
                for rec in recents:
                    active = bool(active_key) and norm_key(rec.path) == active_key
                    line = f"  {clip(rec.label, w - 3).rstrip()}\n"
                    out.append(line, style=f"bold {pal['accent']}" if active else str(pal["dim"]))
            else:
                out.append("  ^O workspace hub\n", style=str(pal["dim"]))

        mq = app.marked
        out.append(f"\nMARKED QUEUE ({mq.count})\n", style=f"bold {pal['accent']}")
        if mq.count:
            for item in mq.items()[:4]:
                out.append(clip(f"  * {item.name}", w).rstrip() + "\n", style=str(pal["ink"]))
            if mq.count > 4:
                out.append(f"  +{mq.count - 4} more\n", style=str(pal["dim"]))
            out.append(clip(f"  {fmt_bytes(mq.total_bytes())} · c Copy", w).rstrip() + "\n", style=str(pal["source"]))
            out.append(clip("  y Paths · X Clear", w).rstrip(), style=str(pal["dim"]))
        else:
            out.append("  Space marks items\n  across folders", style=str(pal["dim"]))
        return out


class FolioTree(Static):
    """Non-wrapping adaptive center file & folder tree with proportional density bars."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("left", "collapse_node", "Collapse", show=False),
        Binding("h", "collapse_node", "Collapse", show=False),
        Binding("right", "expand_node", "Expand", show=False),
        Binding("space", "toggle_mark", "Mark"),
        Binding("enter", "inspect", "Open"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.rows: list[tuple[Entry, int, int]] = []
        self.cursor: int = 0
        self._offset: int = 0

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
        self.refresh()
        self.app.on_selection_changed()  # type: ignore[attr-defined]

    def action_prev_row(self) -> None:
        self._move(self.cursor - 1)

    def action_next_row(self) -> None:
        self._move(self.cursor + 1)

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
        if cur is None or app.root is None or cur.uid == app.root.uid:
            return
        marked_now = app.marked.toggle(cur, app.root.path)
        verb = "Marked" if marked_now else "Unmarked"
        app.log_event(f"{verb} {cur.name} · {app.marked.count} in queue")
        app.refresh_surfaces()

    def action_inspect(self) -> None:
        self.app.action_open_inspector()  # type: ignore[attr-defined]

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

        show_hits = app.content_search_active and bool(app.content_query)
        if w < 44:
            col_mode = "tiny"
            hdr_right = f"{'HITS' if show_hits else 'SIZE':>9}"
        elif show_hits:
            col_mode = "hits"
            hdr_right = f"{'SCALE':<8}  {'SIZE':>9}  {'HITS':>5}"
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
        hdr_left = f"  NAME · {sort_lbl}"
        if len(hdr_left) + len(hdr_right) + 2 > w:
            hdr_left = "  NAME"
        out.append(hdr_left, style=f"bold {pal['dim']}")
        out.append(" " * max(1, w - len(hdr_left) - len(hdr_right)))
        out.append(hdr_right + "\n", style=f"bold {pal['dim']}")

        if not self.rows:
            out.append("\n  No matching files or folders.\n", style=f"bold {pal['warn']}")
            out.append("  Press Esc to clear the active filter.", style=str(pal["dim"]))
            return out

        visible = h - 1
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
            row.append(prefix, style=str(pal["accent"]) if selected else str(pal["dim"]))
            row.append(clip(entry.name, name_w))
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


class DossierInspector(VerticalScroll):
    """Right Live Dossier Inspector: 2x3 action chips, folder profile, streaming file preview."""

    can_focus = True

    def compose(self) -> ComposeResult:
        yield Static(id="inspector-body")

    def update_view(self, entry: Entry | None, preview: FilePreview | None) -> None:
        self.query_one("#inspector-body", Static).update(self._build_text(entry, preview))

    def _build_text(self, entry: Entry | None, preview: FilePreview | None) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(24, self.size.width - 2)
        out = Text()

        if entry is None:
            out.append("Select a file or folder to inspect.\n", style=str(pal["dim"]))
            return out

        out.append(clip(entry.name, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        meta_line = f"{entry.filetype} · {fmt_bytes(entry.size, entry.state)} · {fmt_time(entry.modified)}"
        out.append(clip(meta_line, w).rstrip() + "\n", style=str(pal["source"]))
        out.append(clip(entry.path, w).rstrip() + "\n", style=str(pal["dim"]))

        # Balanced 2x3 Quick-Action Chip Deck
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

        out.append("─" * min(w, 64) + "\n", style=str(pal["track"]))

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
                lw = max(8, w - 21)
                for lbl, cnt in prof:
                    out.append(clip(lbl, lw) + " ")
                    out.append_text(render_bar(cnt, pmax, app.bar_form, 10, str(pal["source"]), str(pal["track"])))
                    out.append(f" {cnt:>6,}\n", style=str(pal["ink"]))
            else:
                note = "Scanning folder…" if app.scan_running else "Empty folder (0 files)"
                out.append(f"  {note}\n", style=str(pal["dim"]))

            out.append("\nDIRECT ITEMS\n", style=f"bold {pal['dim']}")
            if entry.children:
                for child in entry.children[:6]:
                    nw = max(8, w - 14)
                    out.append(f"  {clip(child.name, nw)}  {fmt_bytes(child.size, child.state):>9}\n", style=str(pal["ink"]))
            else:
                out.append("  No direct children\n", style=str(pal["dim"]))
            out.append(f"\nSurvey: {entry.state.upper()} · {entry.scanned_at}\n", style=str(pal["dim"]))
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

        # File preview section
        if preview is None:
            out.append("Preview pending…\n", style=str(pal["dim"]))
            return out

        if preview.kind in {"error", "encrypted", "link", "empty"}:
            tone = str(pal["alert"] if preview.kind in {"error", "encrypted"} else pal["warn"] if preview.kind == "link" else pal["dim"])
            out.append(f"{preview.note}\n", style=f"bold {tone}")
            return out

        if preview.kind == "binary":
            out.append("BINARY HEX + STRINGS PREVIEW\n", style=f"bold {pal['accent']}")
            for ln in preview.hex_lines[:10]:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["source"]))
            if preview.strings:
                out.append("\nSTRINGS SAMPLE\n", style=f"bold {pal['dim']}")
                out.append(clip(" · ".join(preview.strings), w).rstrip() + "\n", style=str(pal["ink"]))
            out.append(f"\n{preview.note}\n", style=str(pal["dim"]))
            return out

        out.append("HEAD PREVIEW\n", style=f"bold {pal['source']}")
        for ln in preview.head_lines:
            out.append(clip(ln, w).rstrip() + "\n", style=str(pal["ink"]))
        if preview.tail_lines:
            out.append("\nTAIL PREVIEW\n", style=f"bold {pal['dim']}")
            for ln in preview.tail_lines:
                out.append(clip(ln, w).rstrip() + "\n", style=str(pal["dim"]))
        out.append(f"\n{preview.note}\n", style=str(pal["dim"]))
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
