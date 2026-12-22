"""Folio Rail TUI widgets: QuickDock, FolioTree, DossierInspector, EventLog, KeyLegendBar."""
from __future__ import annotations

import os
import re
from collections import deque
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import Console
from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, RichLog, Static

from folio.bash_runner import MAX_SCROLLBACK_LINES, BashBackend, sanitize_bash_ansi
from folio.explorer import EXPLORER_SORT_LABELS
from folio.fs_safe import is_valid_path_input, safe_is_dir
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
from folio.plugins import (
    MAX_PLUGIN_LABEL_LEN,
    DossierPluginResult,
    LoadedPlugin,
    sanitize_plugin_text,
)
from folio.preview import FilePreview
from folio.themes import (
    PALETTES,
    category_slot,
    render_bar,
    render_byte_profile_bar,
    render_recency_spark,
    render_stacked_composition,
    resolve_dossier_tier,
)

if TYPE_CHECKING:
    from folio.app import FolioApp
    from folio.explorer import AnchorRoot, DirListing

_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_RE = re.compile(r"[\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _single_line(text: str) -> str:
    """Strip ANSI/OSC/CSI terminal escapes and C0/C1 controls and collapse line breaks."""
    if not text:
        return text
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    return cleaned


def _locked_ink(theme_name: str) -> str:
    """Return WCAG contrast-safe dimmed neutral gray for locked/offline rows."""
    pal_obj = PALETTES.get(theme_name)
    if pal_obj is not None and not pal_obj.dark:
        return "#756F63"
    return "#6E6E6E"


def _safe_norm_key(path: str) -> str:
    """Return norm_key(path) safely without crashing when path is empty or cwd is deleted."""
    if not is_valid_path_input(path):
        return ""
    try:
        return norm_key(path)
    except (OSError, ValueError):
        return ""


def tail_clip(text: str, width: int) -> str:
    """Clip a long path keeping its distinctive tail (`…/Github/folio/tests`)."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width <= 2:
        return text[-width:]
    return "…" + text[-(width - 1) :]


def middle_clip_path(path: str, width: int) -> str:
    """Segment-aware middle truncation (PATTERNS-05): preserves root anchor and leaf name.

    Examples:
    - ``/home/javier/Github/folio/src/folio/app.py`` (w=32) -> ``/home/…/src/folio/app.py``
    - ``C:\\Users\\javier\\Projects\\ecu\\cal.a2l`` (w=30) -> ``C:\\Users\\…\\ecu\\cal.a2l``
    Always returns a string with ``cell_len(out) <= width`` when ``width > 0``.
    """
    if width <= 0 or not path:
        return ""
    if cell_len(path) <= width:
        return path
    if width <= 4:
        return _cell_clip(path, width)

    sep = "\\" if ("\\" in path and "/" not in path) else "/"
    raw = path.rstrip(sep) if len(path) > 1 else path

    # Separate root/drive anchor from interior path segments
    anchor = ""
    rest = raw
    if sep == "\\" and raw.startswith("\\\\"):
        parts_unc = [p for p in raw[2:].split("\\") if p]
        if len(parts_unc) >= 2:
            anchor = f"\\\\{parts_unc[0]}\\{parts_unc[1]}"
            segs = parts_unc[2:]
        else:
            segs = parts_unc
    elif sep == "\\" and len(raw) >= 2 and raw[1] == ":":
        parts_win = [p for p in raw.split("\\") if p]
        anchor = parts_win[0] if parts_win else raw[:2]
        segs = parts_win[1:]
    elif sep == "/" and raw.startswith("/"):
        parts_pos = [p for p in raw.split("/") if p]
        if parts_pos:
            anchor = f"/{parts_pos[0]}"
            segs = parts_pos[1:]
        else:
            anchor = "/"
            segs = []
    else:
        parts_rel = [p for p in raw.split(sep) if p]
        if len(parts_rel) >= 2:
            anchor = parts_rel[0]
            segs = parts_rel[1:]
        else:
            segs = parts_rel

    if not segs:
        return tail_clip(path, width)

    leaf = segs[-1]
    # Try preserving root anchor + as many trailing segments as fit
    if anchor:
        tail_segs: list[str] = [leaf]
        mid_prefix = f"{anchor}{sep}…{sep}"
        best = f"{mid_prefix}{leaf}"
        if cell_len(best) <= width:
            for seg in reversed(segs[:-1]):
                cand_tail = f"{seg}{sep}" + sep.join(tail_segs)
                cand = f"{mid_prefix}{cand_tail}"
                if cell_len(cand) <= width:
                    tail_segs.insert(0, seg)
                    best = cand
                else:
                    break
            return best
        # Anchor + ellipsis + leaf didn't fit; try minimal "/…/<leaf>" or "<drive>\…\<leaf>"
        short_anchor = sep if (sep == "/" and anchor.startswith("/")) else (anchor[:2] if (sep == "\\" and len(anchor) >= 2 and anchor[1] == ":") else "")
        if short_anchor:
            minimal = f"{short_anchor}{'' if short_anchor == sep else sep}…{sep}{leaf}"
            if cell_len(minimal) <= width:
                return minimal
    else:
        minimal = f"…{sep}{leaf}"
        if cell_len(minimal) <= width:
            return minimal

    # Final fallback: cell-safe tail truncation preserving end of leaf name
    if cell_len(leaf) + 1 <= width:
        return "…" + leaf
    limit = max(1, width - 1)
    kept: list[str] = []
    used = 0
    for ch in reversed(leaf):
        cw = cell_len(ch)
        if used + cw > limit:
            break
        kept.append(ch)
        used += cw
    return "…" + "".join(reversed(kept))


def append_recovery_card(
    out: Text,
    *,
    title: str,
    cause: str,
    actions: Sequence[tuple[str, str]],
    width: int,
    pal: dict[str, str],
    accent_key: str = "warn",
) -> None:
    """Append a structured 3-part empty/0-hit recovery card (PATTERNS-06)."""
    w = max(20, int(width))
    out.append("\n")
    out.append(_cell_clip(f"  ○ {title}", w) + "\n", style=f"bold {pal[accent_key]}")
    if cause:
        out.append(_cell_clip(f"    {cause}", w) + "\n", style=str(pal["dim"]))
    if actions:
        act_line = Text("    ", no_wrap=True, overflow="crop")
        for idx, (k, desc) in enumerate(actions):
            sep = " · " if idx else ""
            piece_len = cell_len(sep) + cell_len(k) + 1 + cell_len(desc)
            if cell_len(act_line.plain) + piece_len > w:
                break
            if sep:
                act_line.append(sep, style=str(pal["dim"]))
            act_line.append(k, style=f"bold {pal['accent']}")
            act_line.append(f" {desc}", style=str(pal["ink"]))
        out.append_text(act_line)
        out.append("\n")


def _cell_clip(text: str, max_cells: int) -> str:
    """Clip text so its rendered terminal cell width never exceeds `max_cells`."""
    if max_cells <= 0 or not text:
        return ""
    if cell_len(text) <= max_cells:
        return text
    if max_cells == 1:
        return "…"
    limit = max_cells - 1
    parts: list[str] = []
    used = 0
    for ch in text:
        cw = cell_len(ch)
        if used + cw > limit:
            break
        parts.append(ch)
        used += cw
    out = "".join(parts).rstrip() + "…"
    while out and cell_len(out) > max_cells:
        if parts:
            parts.pop()
            out = "".join(parts).rstrip() + "…"
        else:
            return ""
    return out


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
        self._row_item_indices: list[int] = []  # parallel _collect_items() index per _row_items entry
        self._pill_line: int = 0
        self._drive_spans: list[tuple[int, int, int, str]] = []  # (line_y, x0, x1, path)
        self._last_content_offset_x: int = 1
        self._pre_focus_offset_x: int | None = None
        self._pre_focus_drive_spans: list[tuple[int, int, int, str]] = []
        self._click_origin_offset_x: int | None = None
        self._click_origin_drive_spans: list[tuple[int, int, int, str]] = []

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
        pin_keys = {_safe_norm_key(b.path) for b in grp_pins} - {""}
        recents = [r for r in app.bookmarks.recents if not r.archived and _safe_norm_key(r.path) not in pin_keys][:3]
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
        if not safe_is_dir(value):
            app.health_cache.set(value, "offline")
            app.log_event(
                f"Folder offline: {_single_line(value)} · Ctrl+O to archive or remove",
                severity="error",
            )
            self.refresh()
            return
        app.open_folder_in_active_pane(value)

    def _clear_pre_focus_click_state(self) -> None:
        self._pre_focus_offset_x = None
        self._pre_focus_drive_spans = []

    def on_mouse_down(self, _event: events.MouseDown) -> None:
        self._click_origin_offset_x = self._pre_focus_offset_x
        self._click_origin_drive_spans = list(self._pre_focus_drive_spans)
        self._pre_focus_offset_x = None
        self._pre_focus_drive_spans = []

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        origin_off = self._click_origin_offset_x
        origin_spans = self._click_origin_drive_spans
        self._click_origin_offset_x = None
        self._click_origin_drive_spans = []

        content_off = event.get_content_offset(self) if hasattr(event, "get_content_offset") else None
        if origin_off is not None:
            cx = event.x - origin_off
            y = event.y
            spans = origin_spans or self._drive_spans
        elif content_off is not None:
            cx = content_off.x
            y = content_off.y
            spans = self._drive_spans
        else:
            cx = event.x - self._last_content_offset_x
            y = event.y
            spans = self._drive_spans

        if y == self._pill_line:
            if cx < max(1, (self.content_size.width or self.size.width) // 2):
                self.action_prev_group()
            else:
                self.action_next_group()
            return
        for line_y, x0, x1, path in spans:
            if line_y == y and x0 <= cx < x1:
                app.open_drive_anchor(path)
                return
        if origin_off is not None and content_off is not None:
            for line_y, x0, x1, path in self._drive_spans:
                if line_y == content_off.y and x0 <= content_off.x < x1:
                    app.open_drive_anchor(path)
                    return
        for row_idx, (_kind, _val, line_y) in enumerate(self._row_items):
            if line_y == y:
                self.cursor = self._row_item_indices[row_idx] if row_idx < len(self._row_item_indices) else row_idx
                self.action_activate_item()
                return

    def on_focus(self) -> None:
        self._pre_focus_offset_x = self._last_content_offset_x
        self._pre_focus_drive_spans = list(self._drive_spans)
        self.call_after_refresh(self._clear_pre_focus_click_state)
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def on_blur(self) -> None:
        self._pre_focus_offset_x = None
        self._pre_focus_drive_spans = []
        self._click_origin_offset_x = None
        self._click_origin_drive_spans = []
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(16, self.content_size.width or (self.size.width - 2))
        h = self.content_size.height or self.size.height or 24
        focused = self.has_focus
        if self.region.width > 0:
            self._last_content_offset_x = max(0, self.content_region.x - self.region.x)
        else:
            gutter_left = int(getattr(self.styles.gutter, "left", 0) or 0)
            self._last_content_offset_x = gutter_left if gutter_left > 0 else (2 if focused else 1)

        out = Text(no_wrap=True, overflow="crop")
        active_key = _safe_norm_key(app.root.path) if app.root is not None else ""
        dual_open = bool(getattr(app, "dual_open", False))
        dual_active = str(getattr(app, "dual_active_pane", "A"))
        pane_b_path = str(getattr(app, "pane_b_dir", "") or "")
        pane_b_key = _safe_norm_key(pane_b_path) if (dual_open and pane_b_path) else ""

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
        self._row_item_indices = []
        self._drive_spans = []
        line_y = 0

        # Pre-layout compact bottom DRIVES strip (up to 2 rows) so height budgeting always reserves room
        anchors: tuple[AnchorRoot, ...] = tuple(getattr(app, "explorer_anchors", ()) or ())
        drive_rows: list[list[tuple[str, str, AnchorRoot]]] = []
        if anchors:
            cur_row: list[tuple[str, str, AnchorRoot]] = []
            cur_x = 0
            for anc in anchors:
                anc_state = app.health_cache.get(anc.path)
                anc_offline = anc_state in {"denied", "offline"}
                suffix = f"{'NET' if anc.is_remote else ''}{'!' if anc_offline else ''}"
                max_lbl = max(1, w - 2 - len(suffix))
                clean_anc = clip(_single_line(anc.label), max_lbl).rstrip()
                chip_txt = f" {clean_anc}{suffix} "
                anc_key = _safe_norm_key(anc.path)
                is_act_anc = bool(active_key) and anc_key == active_key
                if anc_offline:
                    chip_style = f"bold {pal['alert']} on {pal['elevated']}"
                elif anc.is_remote:
                    chip_style = f"bold {pal['warn']} on {pal['elevated']}"
                elif is_act_anc:
                    chip_style = f"bold {pal['ground']} on {pal['accent']}"
                else:
                    chip_style = f"{pal['ink']} on {pal['elevated']}"
                need = len(chip_txt) if not cur_row else (1 + len(chip_txt))
                if cur_row and cur_x + need > w:
                    if len(drive_rows) >= 1:
                        break
                    drive_rows.append(cur_row)
                    cur_row = [(chip_txt, chip_style, anc)]
                    cur_x = len(chip_txt)
                else:
                    cur_row.append((chip_txt, chip_style, anc))
                    cur_x += need
            if cur_row:
                drive_rows.append(cur_row)

        reg = getattr(app, "plugin_registry", None)
        plugin_line_text: str | None = None
        plugin_disabled = False
        if reg is not None and getattr(reg, "disabled", False):
            plugin_disabled = True
            plugin_line_text = "PLG OFF (--no-plugins)"
        elif reg is not None:
            reg_plugins = tuple(getattr(reg, "plugins", ()) or ())
            if reg_plugins:
                lbls = ", ".join(
                    sanitize_plugin_text(getattr(p, "label", ""), max_len=MAX_PLUGIN_LABEL_LEN)
                    for p in reg_plugins
                )
                plugin_line_text = sanitize_plugin_text(
                    f"PLG {len(reg_plugins)} · {lbls}",
                    max_len=200,
                )

        drives_reserve = (2 + len(drive_rows)) if drive_rows else 0
        plugin_reserve = 1 if plugin_line_text else 0
        upper_budget = max(4, h - drives_reserve - plugin_reserve)

        # Line 0: Group switcher pill
        self._pill_line = line_y
        count_tag = f"{grp_idx}/{len(groups)}" if len(groups) > 1 else f"{len(grp_pins)}"
        clean_grp = _single_line(grp)
        pill = clip(f"◀ {clean_grp.upper()} ({count_tag}) ▶", w).rstrip()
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

        # Line 2: Blank line
        out.append("\n")
        line_y += 1

        # Active group pins [1]-[9] (read cached health only — zero sync filesystem isdir I/O)
        item_cursor = 0
        if grp_pins:
            max_pins = max(1, upper_budget - line_y)
            shown_pins = grp_pins[:max_pins]
            for idx, bm in enumerate(shown_pins, start=1):
                is_sel = focused and item_cursor == self.cursor
                bm_key = _safe_norm_key(bm.path)
                in_a = bool(active_key) and bm_key == active_key
                in_b = bool(pane_b_key) and bm_key == pane_b_key
                is_active = in_b if (dual_open and dual_active == "B") else in_a
                pane_tag = ""
                if dual_open:
                    if in_a and in_b:
                        pane_tag = " [AB]"
                    elif in_a:
                        pane_tag = " [A]"
                    elif in_b:
                        pane_tag = " [B]"
                cached_state = app.health_cache.get(bm.path)
                offline = cached_state in {"denied", "offline"}
                self._row_items.append(("pin", bm.path, line_y))
                self._row_item_indices.append(item_cursor)
                prefix = "▸" if is_sel else " "
                clean_lbl = _single_line(bm.label)
                lbl_w = max(5, w - 6 - len(pane_tag))
                if offline:
                    style = f"bold {pal['alert']} on {pal['selected']}" if is_sel else str(pal["alert"])
                    out.append(f"{prefix}[{idx}] {clip(clean_lbl, max(5, w - 8)).rstrip()} !\n", style=style)
                elif is_sel or is_active:
                    style = f"bold {pal['accent']} on {pal['selected']}"
                    out.append(f"{prefix}[{idx}] {clip(clean_lbl, lbl_w).rstrip()}{pane_tag}\n", style=style)
                else:
                    out.append(f"{prefix}[{idx}]", style=f"bold {pal['accent']}")
                    out.append(f" {clip(clean_lbl, lbl_w).rstrip()}", style=str(pal["ink"]))
                    if pane_tag:
                        tag_col = pal["accent"] if ((in_a and dual_active == "A") or (in_b and dual_active == "B")) else pal["ready"]
                        out.append(pane_tag, style=f"bold {tag_col}")
                    out.append("\n")
                item_cursor += 1
                line_y += 1
            if len(shown_pins) < len(grp_pins):
                item_cursor += len(grp_pins) - len(shown_pins)
        else:
            out.append("  p", style=f"bold {pal['accent']}")
            out.append(" pins active folder\n", style=str(pal["dim"]))
            line_y += 1

        # Optional sections share remaining upper_budget while reserving minimum lines for MARKED QUEUE
        other_groups = [g for g in groups if g != grp][:5]
        pin_keys = {_safe_norm_key(b.path) for b in grp_pins} - {""}
        recents = [r for r in app.bookmarks.recents if not r.archived and _safe_norm_key(r.path) not in pin_keys][:3]
        min_mq = 3 if (upper_budget - line_y) >= 3 else max(0, upper_budget - line_y)

        # Other groups (clickable & keyboard-selectable when Dock focused)
        if other_groups:
            opt_budget = max(0, upper_budget - line_y - min_mq)
            need_rec_min = 3 if recents else 0
            og_avail = (opt_budget - need_rec_min) if (opt_budget >= 3 + need_rec_min) else opt_budget
            max_og = min(len(other_groups), max(0, og_avail - 2))
            if max_og >= 1:
                # Keep focused selection visible inside the budgeted slice if cursor is in other_groups
                og_start = 0
                if focused and item_cursor <= self.cursor < item_cursor + len(other_groups):
                    rel = self.cursor - item_cursor
                    if rel >= max_og:
                        og_start = rel - max_og + 1
                out.append("\n")
                line_y += 1
                out.append("OTHER GROUPS ", style=f"bold {pal['dim']}")
                out.append("[/]\n", style=f"bold {pal['accent']}")
                line_y += 1
                for offset_idx, og in enumerate(other_groups[og_start : og_start + max_og]):
                    real_idx = item_cursor + og_start + offset_idx
                    is_sel = focused and real_idx == self.cursor
                    cnt = len(app.bookmarks.pins_in_group(og))
                    self._row_items.append(("group", og, line_y))
                    self._row_item_indices.append(real_idx)
                    prefix = "▸ " if is_sel else "· "
                    name_w = max(6, w - 8)
                    clean_og = _single_line(og)
                    label_txt = f"{prefix}{clip(clean_og, name_w).rstrip():<{name_w}} ({cnt})\n"
                    if is_sel:
                        out.append(clip(label_txt, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                    else:
                        out.append(prefix, style=str(pal["dim"]))
                        out.append(f"{clip(clean_og, name_w).rstrip():<{name_w}}", style=str(pal["source"]))
                        out.append(f" ({cnt})\n", style=str(pal["dim"]))
                    line_y += 1
            item_cursor += len(other_groups)

        # Recent roots (unpinned)
        if recents or not other_groups:
            opt_budget = max(0, upper_budget - line_y - min_mq)
            if recents:
                max_rec = min(len(recents), max(0, opt_budget - 2))
                if max_rec >= 1:
                    rec_start = 0
                    if focused and item_cursor <= self.cursor < item_cursor + len(recents):
                        rel = self.cursor - item_cursor
                        if rel >= max_rec:
                            rec_start = rel - max_rec + 1
                    out.append("\n")
                    line_y += 1
                    out.append("RECENT ROOTS ", style=f"bold {pal['dim']}")
                    out.append("^O\n", style=f"bold {pal['accent']}")
                    line_y += 1
                    for offset_idx, rec in enumerate(recents[rec_start : rec_start + max_rec]):
                        real_idx = item_cursor + rec_start + offset_idx
                        is_sel = focused and real_idx == self.cursor
                        is_active = bool(active_key) and _safe_norm_key(rec.path) == active_key
                        self._row_items.append(("recent", rec.path, line_y))
                        self._row_item_indices.append(real_idx)
                        prefix = "▸ " if is_sel else "  "
                        style = (
                            f"bold {pal['accent']} on {pal['selected']}"
                            if is_sel
                            else (f"bold {pal['accent']}" if is_active else str(pal["ink"]))
                        )
                        out.append(f"{prefix}{clip(_single_line(rec.label), w - 3).rstrip()}\n", style=style)
                        line_y += 1
                item_cursor += len(recents)
            elif opt_budget >= 3:
                out.append("\n")
                line_y += 1
                out.append("RECENT ROOTS ", style=f"bold {pal['dim']}")
                out.append("^O\n", style=f"bold {pal['accent']}")
                line_y += 1
                out.append("  ^O", style=f"bold {pal['accent']}")
                out.append(" all groups & hub\n", style=str(pal["dim"]))
                line_y += 1

        # Marked queue (budgeted inside upper_budget with exact line_y accounting)
        mq = app.marked
        mq_budget = max(0, upper_budget - line_y)
        if mq_budget >= 2:
            out.append("\n")
            line_y += 1
            out.append(f"MARKED QUEUE ({mq.count})\n", style=f"bold {pal['accent']}")
            line_y += 1
            body_budget = max(0, upper_budget - line_y)
            if mq.count:
                fixed_tail: list[tuple[str, str]] = [
                    (clip(f"  {fmt_bytes(mq.total_bytes())} · c/m/z/s", w).rstrip(), str(pal["source"]))
                ]
                if dual_open:
                    other = "B" if dual_active == "A" else "A"
                    fixed_tail.append((clip(f"  → Target: Pane {other}", w).rstrip(), f"bold {pal['ready']}"))
                fixed_tail.append((clip("  y Paths · X Clear", w).rstrip(), str(pal["dim"])))
                preview_budget = max(0, body_budget - len(fixed_tail))
                mq_items = mq.items()
                if preview_budget > 0:
                    if mq.count <= min(4, preview_budget):
                        show_n = mq.count
                        show_more = False
                    elif preview_budget == 1:
                        show_n = 1
                        show_more = False
                    else:
                        show_n = min(4, preview_budget - 1)
                        show_more = mq.count > show_n
                    for item in mq_items[:show_n]:
                        out.append(clip(f"  * {_single_line(item.name)}", w).rstrip() + "\n", style=str(pal["ink"]))
                        line_y += 1
                    if show_more:
                        out.append(f"  +{mq.count - show_n} more\n", style=str(pal["dim"]))
                        line_y += 1
                for txt_line, st_line in fixed_tail[: max(0, upper_budget - line_y)]:
                    out.append(txt_line + "\n", style=st_line)
                    line_y += 1
            else:
                if dual_open:
                    other = "B" if dual_active == "A" else "A"
                    if body_budget >= 1:
                        out.append(clip(f"  → Target: Pane {other}", w).rstrip() + "\n", style=f"bold {pal['ready']}")
                        line_y += 1
                    if body_budget >= 2:
                        out.append("  Space marks items\n", style=str(pal["dim"]))
                        line_y += 1
                else:
                    if body_budget >= 1:
                        out.append("  Space marks items\n", style=str(pal["dim"]))
                        line_y += 1
                    if body_budget >= 2:
                        out.append("  across folders\n", style=str(pal["dim"]))
                        line_y += 1
        elif mq_budget == 1:
            out.append(f"MARKED QUEUE ({mq.count})\n", style=f"bold {pal['accent']}")
            line_y += 1

        # Compact 1-line plugin status indicator (0 lines when enabled with 0 plugins)
        if plugin_line_text is not None and line_y + 1 + ((1 + len(drive_rows)) if drive_rows else 0) <= h:
            clipped_plg = _cell_clip(plugin_line_text, w)
            if plugin_disabled:
                out.append(clipped_plg, style=f"bold {pal['warn']}")
            elif " · " in clipped_plg:
                plg_head, plg_tail = clipped_plg.split(" · ", 1)
                out.append(plg_head, style=f"bold {pal['accent']}")
                out.append(" · ", style=str(pal["dim"]))
                out.append(plg_tail, style=str(pal["source"]))
            else:
                out.append(clipped_plg, style=f"bold {pal['accent']}")
            if drive_rows:
                out.append("\n")
            line_y += 1

        # Bottom compact DRIVES strip (always fits within content_size.height)
        if drive_rows:
            if line_y + 2 + len(drive_rows) <= h:
                out.append("\n")
                line_y += 1
            out.append("DRIVES\n", style=f"bold {pal['dim']}")
            line_y += 1
            for row_idx, row_chips in enumerate(drive_rows):
                x_pos = 0
                for c_idx, (chip_txt, chip_style, anc) in enumerate(row_chips):
                    if c_idx > 0:
                        out.append(" ")
                        x_pos += 1
                    out.append(chip_txt, style=chip_style)
                    self._drive_spans.append((line_y, x_pos, x_pos + len(chip_txt), anc.path))
                    x_pos += len(chip_txt)
                if row_idx < len(drive_rows) - 1:
                    out.append("\n")
                    line_y += 1
        return out


def _pack_chips(pairs: Sequence[tuple[str, str]], max_w: int) -> list[tuple[str, str]]:
    """Return the longest prefix of `(key, label)` chips whose cell width fits `max_w`."""
    packed: list[tuple[str, str]] = []
    used = 0
    for key, lbl in pairs:
        chip_w = cell_len(key) + cell_len(lbl) + (4 if packed else 3)
        if packed and used + chip_w > max_w:
            break
        packed.append((key, lbl))
        used += chip_w
    return packed


class TopBar(Static):
    """Clickable 1-row top navigation bar with non-focusing +Dir and Refresh action chips."""

    can_focus = False

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._action_spans: list[tuple[int, int, str]] = []

    def set_bar_content(
        self,
        text: Text,
        action_spans: Sequence[tuple[int, int, str]] = (),
    ) -> None:
        self._action_spans = list(action_spans)
        self.update(text)

    def on_resize(self, _event: events.Resize) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        render_bar = getattr(app, "_render_top_bar", None)
        if callable(render_bar) and app.is_running:
            w = max(40, app.size.width or self.outer_size.width or self.size.width)
            render_bar(
                w,
                big=app.is_big_screen,
                cockpit_on=app.is_cockpit_open,
                narrow_explorer=w < 96,
            )

    def on_click(self, event: events.Click) -> None:
        if getattr(event, "button", 1) != 1:
            return
        if hasattr(event, "get_content_offset"):
            content_off = event.get_content_offset(self)
            if content_off is None:
                return
            cx = content_off.x
        else:
            cx = event.x
        app: FolioApp = self.app  # type: ignore[assignment]
        for x0, x1, act in self._action_spans:
            if x0 <= cx < x1:
                if act == "new_folder":
                    app.action_new_folder(force_create=True)
                elif act == "refresh":
                    app.action_rescan(force=True)
                return


class KeyLegendBar(Static):
    """Context-aware, width-tiered 1-row bottom key legend bar (replaces sparse default Footer)."""

    can_focus = False

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(40, self.outer_size.width or self.size.width or app.size.width)
        content_w = max(38, self.content_size.width or (w - 2))
        out = Text(no_wrap=True, overflow="crop")
        try:
            focused = app.focused
        except Exception:
            focused = None
        fid = getattr(focused, "id", "") if focused is not None else ""

        bash_focused = bool(getattr(app, "bash_drawer_open", False)) and fid in {
            "bash-drawer",
            "bash-input",
            "bash-log",
        }
        if bash_focused:
            bpairs = [
                ("↵", "Run"),
                ("↑↓", "Hist"),
                ("^C", "Stop"),
                ("Alt+Y", "Copy"),
                ("Alt+!", "Full"),
                ("Esc", "Close"),
            ]
            if w >= 112:
                bpairs.insert(-1, ("Alt+B", "Shell"))
            bpairs = _pack_chips(bpairs, content_w)
            key_style = f"bold {pal['ground']} on {pal['accent']}"
            lbl_style = f"{pal['ink']} on {pal['elevated']}"
            sep_style = f"{pal['dim']} on {pal['elevated']}"
            for idx, (key, lbl) in enumerate(bpairs):
                if idx:
                    out.append(" ", style=sep_style)
                out.append(f" {key} ", style=key_style)
                out.append(f" {lbl}", style=lbl_style)
            return out

        dual_open = bool(getattr(app, "dual_open", False))
        dual_active = str(getattr(app, "dual_active_pane", "A"))
        dual_other = "B" if dual_active == "A" else "A"
        places_rail_fn = getattr(app, "explorer_is_places_rail_active", None)
        places_rail_focused = (
            fid == "explorer-parent"
            and not getattr(app, "explorer_finder_active", False)
            and bool(places_rail_fn() if callable(places_rail_fn) else False)
        )

        marked_n = app.marked.count
        if fid != "filter-input" and fid != "dock" and not places_rail_focused:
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

            if visual_active:
                badge_txt = " VISUAL "
                out.append(badge_txt, style=f"bold {pal['ground']} on {pal['warn']}")
                out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
                vpairs = [
                    ("↑↓", "Sweep"),
                    ("V", "Keep"),
                    ("Esc", "Exit"),
                    ("c", f"Copy->{dual_other}" if dual_open else "Copy"),
                    ("m", f"Cut->{dual_other}" if dual_open else "Cut"),
                    ("z", "Zip"),
                    ("X", "Clear"),
                ]
                vpairs = _pack_chips(vpairs, max(1, content_w - cell_len(badge_txt) - 1))
                key_style = f"bold {pal['ground']} on {pal['accent']}"
                lbl_style = f"{pal['ink']} on {pal['elevated']}"
                sep_style = f"{pal['dim']} on {pal['elevated']}"
                for idx, (key, lbl) in enumerate(vpairs):
                    if idx:
                        out.append(" ", style=sep_style)
                    out.append(f" {key} ", style=key_style)
                    out.append(f" {lbl}", style=lbl_style)
                return out

        file_clip = getattr(app, "_file_clipboard", None)
        if fid != "filter-input" and file_clip is not None:
            clip_mode, clip_items = file_clip
            clip_n = len(clip_items)
            badge_txt = f" CLIP: {clip_n} {clip_mode} "
            badge_bg = pal["warn"] if clip_mode == "CUT" else pal["ready"]
            out.append(badge_txt, style=f"bold {pal['ground']} on {badge_bg}")
            out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
            cpairs: list[tuple[str, str]] = [
                ("v/^V", "Paste"),
                ("Esc", "Clear"),
            ]
            if dual_open:
                cpairs.append(("\\", f"Pane {dual_other}"))
            if marked_n > 0:
                cpairs.append(("X", "ClearQ"))
            if w >= 112:
                cpairs.extend([("c", "Copy"), ("m", "Cut")])
            if w >= 128:
                cpairs.append(("?", "Keys"))
            cpairs = _pack_chips(cpairs, max(1, content_w - cell_len(badge_txt) - 1))
            key_style = f"bold {pal['ground']} on {pal['accent']}"
            lbl_style = f"{pal['ink']} on {pal['elevated']}"
            sep_style = f"{pal['dim']} on {pal['elevated']}"
            for idx, (key, lbl) in enumerate(cpairs):
                if idx:
                    out.append(" ", style=sep_style)
                out.append(f" {key} ", style=key_style)
                out.append(f" {lbl}", style=lbl_style)
            return out

        if fid != "filter-input" and fid != "dock" and not places_rail_focused and marked_n > 0:
            if dual_open:
                badge_txt = f" {marked_n} MARKED -> PANE {dual_other} " if w >= 112 else f" {marked_n} MARKED->{dual_other} "
            else:
                badge_txt = f" {marked_n} MARKED "
            out.append(badge_txt, style=f"bold {pal['ground']} on {pal['ready']}")
            out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")
            if dual_open and w >= 112:
                mpairs = [
                    ("c", f"Copy->{dual_other}"),
                    ("m", f"Cut->{dual_other}"),
                    ("z", "Zip"),
                    ("D", "Trash"),
                    ("y", "Paths"),
                    ("s", "Tool"),
                    ("\\", f"Pane {dual_other}"),
                    ("X", "Clear"),
                ]
                if w >= 145:
                    mpairs.extend([("V", "Range"), ("S", "Split")])
            elif dual_open:
                mpairs = [
                    ("c", "Copy"),
                    ("m", "Cut"),
                    ("z", "Zip"),
                    ("D", "Trash"),
                    ("\\", dual_other),
                    ("X", "Clear"),
                ]
            elif w >= 112:
                mpairs = [
                    ("c", "Copy"),
                    ("m", "Cut"),
                    ("z", "Zip"),
                    ("D", "Trash"),
                    ("y", "Paths"),
                    ("s", "Tool"),
                    ("Spc", "+/-"),
                    ("^A", "All"),
                    ("X", "Clear"),
                ]
                if w >= 145:
                    mpairs.extend([("V", "Range"), ("?", "Keys")])
            else:
                mpairs = [
                    ("c", "Copy"),
                    ("m", "Cut"),
                    ("z", "Zip"),
                    ("D", "Trash"),
                    ("y", "Paths"),
                    ("X", "Clear"),
                ]
            if marked_n == 2:
                mpairs.insert(3, ("C", "Cmp"))
            mpairs = _pack_chips(mpairs, max(1, content_w - cell_len(badge_txt) - 1))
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
                    ("m", f"Cut->{dual_other}"),
                    ("Del", "Trash"),
                    ("n/N", "New"),
                    ("r", "Refr"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
                if w >= 120:
                    pairs.insert(-2, ("o", "Sort"))
                if w >= 132:
                    pairs.insert(-2, ("Spc", "Mark"))
                if w >= 148:
                    pairs.insert(-2, ("1-9", "Pins"))
                    pairs.insert(-2, ("s", "Tools"))
            elif w >= 92:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Split"),
                    ("c", f"Cp->{dual_other}"),
                    ("m", f"Cut->{dual_other}"),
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
                    ("m", "Cut"),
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
            elif places_rail_focused:
                toggle_chip = (
                    ("J", "Parent")
                    if getattr(app, "explorer_parent_dir", None) is not None
                    else ("Esc", "Center")
                )
                pairs = [
                    ("↵", "Jump"),
                    ("p", "Pin"),
                    ("x", "Hide"),
                    toggle_chip,
                    ("^L", "Path"),
                    ("Alt+←", "Hist"),
                    ("?", "Keys"),
                    ("q", "Quit"),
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
                        ("J", "Places"),
                        ("^L", "Path"),
                        ("N", "+Dir"),
                        ("r", "Refr"),
                        ("o", "Sort"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 124:
                        pairs.insert(-2, ("/", "Find"))
                    if w >= 134:
                        pairs.insert(-2, ("p", "Pin"))
                    if w >= 145:
                        pairs.insert(-2, ("↵", "Open"))
                        pairs.insert(-2, ("d", "Drives"))
                    if w >= 162:
                        pairs.insert(-2, ("Spc", "Mark"))
                        pairs.insert(-2, ("Del", "Trash"))
                else:
                    pairs = [
                        ("f", "Work"),
                        ("/", "Find"),
                        ("J", "Places"),
                        ("^L", "Path"),
                        ("o", "Sort"),
                        ("d", "Drives"),
                        ("N", "+Dir"),
                        ("r", "Refr"),
                        ("?", "Keys"),
                        ("q", "Quit"),
                    ]
                    if w >= 126:
                        pairs.insert(-2, ("p", "Pin"))
                        pairs.insert(-2, ("↵", "Open"))
                    if w >= 145:
                        pairs.insert(-2, ("w", "Mode"))
                        pairs.insert(-2, ("l", "Console"))
                    if w >= 148:
                        pairs.insert(-2, ("S", "Split"))
                    if w >= 170:
                        pairs.insert(-2, ("Tab", "Pane"))
                        pairs.insert(-2, ("Spc", "Mark"))
            else:
                if dual_open:
                    pairs = [
                        ("f", "Work"),
                        ("\\", dual_other),
                        ("S", "Split"),
                        ("J", "Places"),
                        ("^L", "Path"),
                        ("↵", "Open"),
                        ("Tab", "Pane"),
                        ("q", "Quit"),
                    ]
                else:
                    pairs = [
                        ("f", "Work"),
                        ("J", "Places"),
                        ("^L", "Path"),
                        ("/", "Find"),
                        ("p", "Pin"),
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
                    ("m", f"Cut->{dual_other}"),
                    ("Del", "Trash"),
                    ("n/N", "New"),
                    ("r", "Refr"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
                if w >= 120:
                    pairs.insert(-2, ("o", "Sort"))
                if w >= 132:
                    pairs.insert(-2, ("Spc", "Mark"))
                if w >= 148:
                    pairs.insert(-2, ("1-9", "Pins"))
                    pairs.insert(-2, ("s", "Tools"))
            elif w >= 92:
                pairs = [
                    ("\\", f"Pane {dual_other}"),
                    ("S", "Split"),
                    ("c", f"Cp->{dual_other}"),
                    ("m", f"Cut->{dual_other}"),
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
                    ("m", "Cut"),
                    ("Del", "Del"),
                    ("?", "Keys"),
                    ("q", "Quit"),
                ]
        elif w >= 112:
            pairs = [
                ("f", "Expl"),
                ("[/]", "Grp"),
                ("^O", "Hub"),
                ("Bksp", "Up"),
                ("/", "Filter"),
                ("N", "+Dir"),
                ("r", "Refr"),
                ("?", "Keys"),
                ("q", "Quit"),
            ]
            if w >= 120:
                pairs.insert(-2, ("s", "Tools"))
            if w >= 130:
                pairs.insert(-2, (":", "PS"))
            if w >= 145:
                pairs.insert(-2, ("w", "Mode"))
                pairs.insert(-2, ("l", "Console"))
            if w >= 148:
                pairs.insert(-2, ("S", "Split"))
            if w >= 168:
                pairs.insert(-2, ("Spc", "Mark"))
            if w >= 180:
                pairs.insert(-2, ("1-9", "Pins"))
                pairs.insert(-2, ("^P", "Cmds"))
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

        matched_plugin = getattr(app, "_active_plugin_match", None)
        if (
            matched_plugin is not None
            and fid not in {"filter-input", "dock"}
            and not places_rail_focused
        ):
            pairs.insert(max(0, len(pairs) - 2), ("I", "Inspect"))

        pairs = _pack_chips(pairs, content_w)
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
        Binding("V", "toggle_visual", "Visual range", show=False),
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
        if app.root is None or entry.uid == app.root.uid:
            return False
        if entry.kind == "folder" and entry.state in {"denied", "offline"}:
            return False
        return True

    def _apply_visual_span(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self.visual_anchor is None or not self.rows or app.root is None:
            return
        lo = max(0, min(self.visual_anchor, self.cursor))
        hi = min(len(self.rows) - 1, max(self.visual_anchor, self.cursor))
        new_entries = [self.rows[i][0] for i in range(lo, hi + 1) if self._is_markable(self.rows[i][0])]
        new_paths = {e.path for e in new_entries}
        drop_paths = [p for p in self._visual_span_paths if p not in new_paths and _safe_norm_key(p) not in self._visual_preexisting]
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
        self._visual_preexisting = {_safe_norm_key(it.path) for it in app.marked.items()} - {""}
        self._visual_span_paths = set()
        self._apply_visual_span()
        app.log_event("Visual range mode · ↑↓ sweep · V keep · Esc exit")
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
            if cur.state in {"denied", "offline"}:
                app.log_event(f"Access {cur.state}: cannot expand {_single_line(cur.name)}", severity="warning")
                return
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
        if not self._is_markable(cur):
            app.log_event(f"Access {cur.state}: cannot mark {_single_line(cur.name)}", severity="warning")
            return
        self.clear_visual_mode()
        marked_now = app.marked.toggle(cur, app.root.path)
        self.mark_anchor = self.cursor
        verb = "Marked" if marked_now else "Unmarked"
        if self.cursor < len(self.rows) - 1:
            self.cursor += 1
        app.log_event(f"{verb} {_single_line(cur.name)} · {app.marked.count} in queue")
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
            if cur is not None:
                if cur.kind == "folder" and cur.state in {"denied", "offline"}:
                    app.log_event(f"Access {cur.state}: cannot mark {_single_line(cur.name)}", severity="warning")
                elif self._is_markable(cur):
                    marked_now = app.marked.toggle(cur, app.root.path)
                    verb = "Marked" if marked_now else "Unmarked"
                    app.log_event(f"{verb} {_single_line(cur.name)} · {app.marked.count} in queue")
        app.on_selection_changed()

    def action_inspect(self) -> None:
        self.app.action_open_inspector()  # type: ignore[attr-defined]

    def action_parent_folder(self) -> None:
        self.app.action_parent_folder()  # type: ignore[attr-defined]

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        locked_fg = _locked_ink(getattr(app, "palette_name", "corgi"))
        w = max(24, self.content_size.width or self.size.width)
        h = max(3, self.content_size.height or self.size.height)
        out = Text(no_wrap=True, overflow="crop")

        if app.root is None:
            append_recovery_card(
                out,
                title="NO FOLDER OPEN",
                cause="Open a local folder to inspect sizes, formats, and previews.",
                actions=[("a", "Open folder"), ("Ctrl+O", "Workspace Hub"), ("f", "Explorer")],
                width=w,
                pal=pal,
                accent_key="accent",
            )
            return out

        dual_open = bool(getattr(app, "dual_open", False))
        if dual_open:
            is_active = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_txt = " PANE A · ACTIVE " if is_active else " PANE A · → TARGET "
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_active else f"bold {pal['ground']} on {pal['ready']}"
            right_hint = "Alt+↓ / \\ Pane B" if (is_active and w >= 72) else ("\\ Pane B" if is_active else "\\ Focus A")
            out.append(role_txt, style=role_style)
            path_budget = max(8, w - len(role_txt) - len(right_hint) - 3)
            shown_path = middle_clip_path(_single_line(app.root.path), path_budget)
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
        if len(hdr_left) + len(hdr_right) + 1 > w:
            hdr_left = clip(hdr_left, max(4, w - len(hdr_right) - 1))
        hdr_bg = f"on {pal['elevated']}"
        hdr_style = f"bold {pal['dim']} {hdr_bg}"
        pad_hdr = max(1, w - len(hdr_left) - len(hdr_right))
        out.append(hdr_left, style=hdr_style)
        out.append(" " * pad_hdr, style=hdr_bg)
        out.append(hdr_right, style=hdr_style)
        used_hdr = len(hdr_left) + pad_hdr + len(hdr_right)
        if used_hdr < w:
            out.append(" " * (w - used_hdr), style=hdr_bg)
        out.append("\n")

        if not self.rows:
            if show_hits:
                cause = f"Content search '{_single_line(app.content_query)}' matched 0 files."
                acts = [("Esc", "Clear search"), ("Ctrl+F", "Edit query"), ("Alt+R", "Regex")]
            elif app.filter_query.strip():
                cause = f"Filter '{_single_line(app.filter_query)}' matched 0 items."
                acts = [("Esc", "Clear filter"), ("/", "Edit filter"), ("Ctrl+F", "Content search")]
            else:
                cause = "This folder currently contains no visible items."
                acts = [("n", "New file"), ("N", "New folder"), ("r", "Rescan")]
            append_recovery_card(
                out,
                title="No matching files or folders",
                cause=cause,
                actions=acts,
                width=w,
                pal=pal,
                accent_key="warn",
            )
            return out

        header_rows = 2 if dual_open else 1
        visible = max(1, h - header_rows)
        if self.cursor < self._offset:
            self._offset = self.cursor
        if self.cursor >= self._offset + visible:
            self._offset = self.cursor - visible + 1
        self._offset = min(self._offset, max(0, len(self.rows) - visible))

        q_active = bool(app.filter_query.strip()) or show_hits
        meta_bg = f"on {pal['panel']}"
        end_idx = min(len(self.rows), self._offset + visible)
        for idx in range(self._offset, end_idx):
            entry, depth, sib_max = self.rows[idx]
            selected = idx == self.cursor
            is_marked = app.marked.contains(entry.path)
            is_locked_folder = entry.kind == "folder" and entry.state in {"denied", "offline"}
            is_alert_other = (not is_locked_folder) and bool(
                entry.issue or entry.state in {"denied", "offline", "encrypted"}
            )
            is_stale_partial = (not is_locked_folder) and (not is_alert_other) and entry.state in {"partial", "stale"}

            ptr = "▸ " if selected else "  "
            mk = "* " if (is_marked and not is_locked_folder) else "  "
            if is_locked_folder:
                exp = "× "
                tag = " LOCKED" if entry.state == "denied" else " OFFLINE"
            else:
                exp = "▾ " if (entry.kind == "folder" and (entry.uid in app.expanded or q_active)) else (
                    "▸ " if entry.kind == "folder" else "  "
                )
                tag = " !" if is_alert_other else ""

            indent = "  " * depth
            prefix = ptr + mk + indent + exp
            clean_name = _single_line(entry.name)
            clean_ftype = _single_line(entry.filetype)
            name_w = max(4, w - len(prefix) - len(hdr_right) - 2 - len(tag))

            row = Text(no_wrap=True, overflow="crop")
            if is_locked_folder:
                row.append(ptr, style=locked_fg)
                row.append(mk, style=locked_fg)
                row.append(indent + exp, style=locked_fg)
                row.append(clip(clean_name, name_w), style=locked_fg)
                row.append(tag, style=locked_fg)
                row.append(" ", style=locked_fg)
            else:
                base_fg = str(pal["alert"]) if is_alert_other else (str(pal["dim"]) if is_stale_partial else "")
                row.append(ptr, style=str(pal["accent"]) if selected else (base_fg or str(pal["dim"])))
                row.append(mk, style=f"bold {pal['accent']}" if is_marked else (base_fg or str(pal["dim"])))
                row.append(indent + exp, style=str(pal["accent"]) if selected else (base_fg or str(pal["dim"])))
                name_style = (
                    f"bold {pal['accent']}"
                    if (is_marked and not selected and not is_alert_other)
                    else base_fg
                )
                row.append(clip(clean_name, name_w), style=name_style)
                if tag:
                    row.append(tag, style=f"bold {pal['alert']}")
                row.append(" ")

            if is_locked_folder:
                bar_fg_raw = locked_fg
                bar_bg_raw = locked_fg
                meta_fg = locked_fg
                dim_meta_fg = locked_fg
            elif is_alert_other:
                bar_fg_raw = str(pal["alert"])
                bar_bg_raw = str(pal["track"])
                meta_fg = str(pal["alert"])
                dim_meta_fg = str(pal["alert"])
            elif is_stale_partial:
                bar_fg_raw = str(pal["dim"])
                bar_bg_raw = str(pal["track"])
                meta_fg = str(pal["dim"])
                dim_meta_fg = str(pal["dim"])
            else:
                bar_fg_raw = str(pal["accent"] if selected and self.has_focus else pal["source"])
                bar_bg_raw = str(pal["track"])
                meta_fg = str(pal["ink"])
                dim_meta_fg = str(pal["dim"])

            bar_fg_s = bar_fg_raw if selected else f"{bar_fg_raw} {meta_bg}"
            bar_bg_s = bar_bg_raw if selected else f"{bar_bg_raw} {meta_bg}"
            meta_style = meta_fg if selected else f"{meta_fg} {meta_bg}"
            dim_meta_style = dim_meta_fg if selected else f"{dim_meta_fg} {meta_bg}"

            row.append(" ", style="" if selected else meta_bg)
            size_str = fmt_bytes(entry.size, entry.state)
            type_str = clip(clean_ftype.split(" ")[0], 6)

            if col_mode == "tiny":
                val = str(entry.matches) if show_hits else size_str
                val_fg = locked_fg if is_locked_folder else (
                    str(pal["alert"]) if is_alert_other else (
                        str(pal["accent"]) if (show_hits and entry.matches) else str(pal["source"])
                    )
                )
                row.append(f"{val:>9}", style=val_fg if selected else f"{val_fg} {meta_bg}")
            elif col_mode == "hits":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg_s, bar_bg_s))
                row.append(f"  {size_str:>9}", style=meta_style)
                hits_fg = locked_fg if is_locked_folder else (
                    f"bold {pal['accent']}" if entry.matches else dim_meta_fg
                )
                row.append(f"  {entry.matches:>5}", style=hits_fg if selected else f"{hits_fg} {meta_bg}")
            elif col_mode == "ultra":
                files_str = fmt_count(entry.files, entry.state) if entry.kind == "folder" else "—"
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 14, bar_fg_s, bar_bg_s))
                row.append(f"  {files_str:>7}", style=dim_meta_style)
                row.append(f"  {type_str}", style=dim_meta_style)
                row.append(f"  {size_str:>9}", style=meta_style)
                row.append(f"  {clip(fmt_time(entry.modified), 11)}", style=dim_meta_style)
            elif col_mode == "full":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg_s, bar_bg_s))
                row.append(f"  {type_str}", style=dim_meta_style)
                row.append(f"  {size_str:>9}", style=meta_style)
                row.append(f"  {clip(fmt_time(entry.modified), 11)}", style=dim_meta_style)
            elif col_mode == "med":
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg_s, bar_bg_s))
                row.append(f"  {type_str}", style=dim_meta_style)
                row.append(f"  {size_str:>9}", style=meta_style)
            else:
                row.append_text(render_bar(entry.size or 0, sib_max, app.bar_form, 8, bar_fg_s, bar_bg_s))
                row.append(f"  {size_str:>9}", style=meta_style)

            if len(row) < w:
                row.append(" " * (w - len(row)), style="" if selected else meta_bg)

            if selected:
                if is_locked_folder:
                    row.stylize(f"{locked_fg} on {pal['selected']}")
                else:
                    fg = str(pal["accent"] if self.has_focus else pal["ink"])
                    row.stylize(f"bold {fg} on {pal['selected']}")
            out.append_text(row)
            if idx < end_idx - 1:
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
        Binding("V", "toggle_visual", "Visual range", show=False),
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
        if event.y == 1:
            self.focus()
            lo, hi = self._sort_hit_cols
            content_off = event.get_content_offset(self) if hasattr(event, "get_content_offset") else None
            cx = content_off.x if content_off is not None else event.x
            if lo >= 0 and (lo <= cx <= hi or lo <= event.x <= hi):
                app.pane_b_cycle_sort()
            return
        if event.y < 2:
            self.focus()
            return
        row_idx = self._offset + (event.y - 2)
        listing = app.pane_b_listing
        if 0 <= row_idx < len(listing.folders) and listing.folders[row_idx].access != "ok":
            return
        self.focus()
        app.pane_b_click_select(row_idx, ctrl=event.ctrl, shift=event.shift, double=(event.chain >= 2))

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        locked_fg = _locked_ink(getattr(app, "palette_name", "corgi"))
        w = max(24, self.content_size.width or self.size.width)
        h = max(3, self.content_size.height or self.size.height)
        out = Text(no_wrap=True, overflow="crop")
        self._sort_hit_cols = (-1, -1)

        is_active = app.dual_active_pane == "B"
        role_txt = " PANE B · ACTIVE " if is_active else " PANE B · → TARGET "
        role_style = f"bold {pal['ground']} on {pal['accent']}" if is_active else f"bold {pal['ground']} on {pal['ready']}"
        right_hint = "Alt+↑ / \\ Pane A" if (is_active and w >= 72) else ("\\ Pane A" if is_active else "\\ Focus B")
        dir_path = _single_line(app.pane_b_dir or "No folder open")
        out.append(role_txt, style=role_style)
        path_budget = max(8, w - len(role_txt) - len(right_hint) - 3)
        shown_path = middle_clip_path(dir_path, path_budget)
        out.append(f" {shown_path}", style=f"bold {pal['ink']}" if is_active else str(pal["dim"]))
        used = len(role_txt) + 1 + len(shown_path)
        if w - used >= len(right_hint) + 1:
            out.append(" " * (w - used - len(right_hint)))
            out.append(right_hint, style=str(pal["source"] if is_active else pal["dim"]))
        out.append("\n")

        # Line 1: Full-width elevated column header band with clickable sort pill
        show_mtime = w >= 66
        show_type = w >= 42
        if show_mtime:
            hdr_right = f"{'TYPE':<6}  {'SIZE':>9}  {'MODIFIED':<11}"
        elif show_type:
            hdr_right = f"{'TYPE':<6}  {'SIZE':>9}"
        else:
            hdr_right = f"{'SIZE':>9}"

        hdr_bg = f"on {pal['elevated']}"
        vis_tag = " · VISUAL" if app.pane_b_visual_anchor is not None else ""
        sort_lbl = f"o {EXPLORER_SORT_LABELS.get(app.pane_b_sort, 'A-Z')}"
        base_left = f"  NAME{vis_tag}"
        if len(base_left) + 3 + len(sort_lbl) + len(hdr_right) + 2 <= w:
            out.append(base_left + " · ", style=f"bold {pal['dim']} {hdr_bg}")
            s_start = len(base_left) + 3
            self._sort_hit_cols = (s_start, s_start + len(sort_lbl) - 1)
            out.append(sort_lbl, style=f"bold {pal['source'] if is_active else pal['dim']} {hdr_bg}")
            hdr_left_len = s_start + len(sort_lbl)
        else:
            lbl = base_left if len(base_left) + len(hdr_right) + 2 <= w else "  NAME"
            if len(lbl) + len(hdr_right) + 1 > w:
                lbl = clip(lbl, max(4, w - len(hdr_right) - 1))
            out.append(lbl, style=f"bold {pal['dim']} {hdr_bg}")
            hdr_left_len = len(lbl)
        pad_hdr = max(1, w - hdr_left_len - len(hdr_right))
        out.append(" " * pad_hdr, style=hdr_bg)
        out.append(hdr_right, style=f"bold {pal['dim']} {hdr_bg}")
        used_hdr = hdr_left_len + pad_hdr + len(hdr_right)
        if used_hdr < w:
            out.append(" " * (w - used_hdr), style=hdr_bg)
        out.append("\n")

        listing = app.pane_b_listing
        if listing.error:
            err_clean = _single_line(listing.error)
            out.append(f"  ! {clip(err_clean, max(10, w - 4)).rstrip()}", style=f"bold {pal['alert']}")
            return out

        total = len(listing.folders) + len(listing.files)
        if total == 0:
            append_recovery_card(
                out,
                title="Empty folder",
                cause="No files or subfolders in this directory.",
                actions=[("n", "New file"), ("N", "New folder"), ("Bksp", "Up")],
                width=w,
                pal=pal,
                accent_key="source",
            )
            return out

        visible = max(1, h - 2)
        cursor = max(0, min(app.pane_b_cursor, total - 1))
        if cursor < self._offset:
            self._offset = cursor
        if cursor >= self._offset + visible:
            self._offset = cursor - visible + 1
        self._offset = min(self._offset, max(0, total - visible))

        pin_keys = {_safe_norm_key(b.path) for b in app.bookmarks.pins} - {""}
        n_folders = len(listing.folders)
        end_idx = min(total, self._offset + visible)
        meta_bg = f"on {pal['panel']}"
        for idx in range(self._offset, end_idx):
            is_dir = idx < n_folders
            selected = idx == cursor
            if is_dir:
                fld = listing.folders[idx]
                item_path = fld.path
                item_name = _single_line(fld.name)
                is_locked = fld.access != "ok"
                is_pinned = (not is_locked) and (_safe_norm_key(item_path) in pin_keys)
                type_str = "Folder"
                size_str = "—"
                mtime_val = fld.modified
                exp = "× " if is_locked else "▸ "
                lock_tag = " LOCKED" if fld.access == "denied" else (" OFFLINE" if fld.access == "offline" else "")
                pin_tag = " ★" if is_pinned else ""
                type_fg = locked_fg if is_locked else str(pal["source"])
            else:
                fl = listing.files[idx - n_folders]
                item_path = fl.path
                item_name = _single_line(fl.name)
                is_locked = False
                type_str = clip("LINK" if fl.is_link else _single_line(fl.ext), 6)
                size_str = fmt_bytes(fl.size)
                mtime_val = fl.modified
                exp = "  "
                lock_tag = ""
                pin_tag = ""
                type_fg = str(pal["warn"] if fl.is_link else pal["dim"])

            is_marked = (not is_locked) and app.marked.contains(item_path)
            ptr = "▸ " if (selected and not is_locked) else "  "
            mk = "* " if is_marked else "  "
            prefix = ptr + mk + exp
            name_tag = lock_tag or pin_tag
            name_w = max(4, w - len(prefix) - len(hdr_right) - 2 - len(name_tag))

            row = Text(no_wrap=True, overflow="crop")
            if is_locked:
                row.append(ptr, style=locked_fg)
                row.append(mk, style=locked_fg)
                row.append(exp, style=locked_fg)
                row.append(clip(item_name, name_w), style=locked_fg)
                row.append(lock_tag, style=locked_fg)
                row.append(" ", style=locked_fg)
            else:
                row.append(ptr, style=str(pal["accent"] if (selected and is_active) else pal["dim"]))
                row.append(mk, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
                row.append(exp, style=str(pal["accent"] if (selected and is_active) else (pal["source"] if is_dir else pal["dim"])))
                row.append(
                    clip(item_name, name_w),
                    style=f"bold {pal['accent']}" if (is_marked and not selected) else (str(pal["source"]) if (is_dir and not selected) else ""),
                )
                if pin_tag:
                    row.append(pin_tag, style=f"bold {pal['accent']}")
                row.append(" ")

            if is_locked:
                row.append(" ", style="" if selected else meta_bg)
                meta_txt = (
                    f"{type_str:<6}  {size_str:>9}  {clip(fmt_time(mtime_val), 11)}"
                    if show_mtime
                    else (f"{type_str:<6}  {size_str:>9}" if show_type else f"{size_str:>9}")
                )
                row.append(meta_txt, style=locked_fg if selected else f"{locked_fg} {meta_bg}")
            elif selected:
                row.append(" ")
                if show_mtime:
                    row.append(f"{type_str:<6}  {size_str:>9}  {clip(fmt_time(mtime_val), 11)}")
                elif show_type:
                    row.append(f"{type_str:<6}  {size_str:>9}")
                else:
                    row.append(f"{size_str:>9}")
            else:
                row.append(" ", style=meta_bg)
                if show_mtime:
                    row.append(f"{type_str:<6}", style=f"{type_fg} {meta_bg}")
                    row.append(f"  {size_str:>9}", style=f"{pal['ink']} {meta_bg}")
                    row.append(f"  {clip(fmt_time(mtime_val), 11)}", style=f"{pal['dim']} {meta_bg}")
                elif show_type:
                    row.append(f"{type_str:<6}", style=f"{type_fg} {meta_bg}")
                    row.append(f"  {size_str:>9}", style=f"{pal['ink']} {meta_bg}")
                else:
                    row.append(f"{size_str:>9}", style=f"{pal['ink']} {meta_bg}")

            if len(row) < w:
                row.append(" " * (w - len(row)), style="" if selected else meta_bg)

            if selected:
                if is_locked:
                    row.stylize(f"{locked_fg} on {pal['selected']}")
                else:
                    fg = str(pal["accent"] if (is_active and self.has_focus) else pal["ink"])
                    row.stylize(f"bold {fg} on {pal['selected']}")
            out.append_text(row)
            if idx < end_idx - 1:
                out.append("\n")
        return out


class _DossierBody(Static):
    """Dossier body widget that reconciles plugin chip span when scrollbar or resize alters width."""

    def on_resize(self, _event: events.Resize) -> None:
        sync_fn = getattr(self.parent, "_sync_inspect_chip_span", None)
        if callable(sync_fn):
            sync_fn()
            self.call_after_refresh(sync_fn)


class DossierInspector(VerticalScroll):
    """Right Live Dossier Inspector: 2x3 action chips, folder profile, streaming file preview."""

    can_focus = True
    BINDINGS = [
        Binding("enter", "explorer_open", "Open in Workbench", show=False),
        Binding("left", "explorer_back", "Back to Explorer pane", show=False),
    ]

    def __init__(self, *children, **kwargs) -> None:
        super().__init__(*children, **kwargs)
        self._inspect_chip_span_raw: tuple[int, int, int] | None = None
        self._inspect_chip_sync_w: int = 0
        self._last_resize_width: int = 0

    @property
    def _inspect_chip_span(self) -> tuple[int, int, int] | None:
        if self._inspect_chip_span_raw is not None:
            try:
                bw = self.query_one("#inspector-body", Static).content_size.width
            except Exception:
                bw = 0
            if bw > 0 and bw != self._inspect_chip_sync_w:
                self._sync_inspect_chip_span()
        return self._inspect_chip_span_raw

    @_inspect_chip_span.setter
    def _inspect_chip_span(self, value: tuple[int, int, int] | None) -> None:
        self._inspect_chip_span_raw = value
        self._inspect_chip_sync_w = 0

    def on_resize(self, _event: events.Resize) -> None:
        new_w = self.size.width
        prev_w = self._last_resize_width
        self._last_resize_width = new_w
        if self._inspect_chip_span_raw is not None:
            self._sync_inspect_chip_span()
            self.call_after_refresh(self._sync_inspect_chip_span)
        if prev_w <= 0 or new_w <= 0 or new_w == prev_w:
            return
        app: FolioApp = self.app  # type: ignore[assignment]
        refresh_fn = getattr(app, "refresh_surfaces", None)
        if callable(refresh_fn) and app.is_running:
            app.call_after_refresh(refresh_fn)

    def _sync_inspect_chip_span(self) -> None:
        """Reconcile `_inspect_chip_span` against post-layout rendered strips (scrollbar/wrap safe)."""
        if self._inspect_chip_span_raw is None:
            return
        try:
            if not self.display:
                self._inspect_chip_span_raw = None
                self._inspect_chip_sync_w = 0
                return
            body = self.query_one("#inspector-body", Static)
            bw = body.content_size.width
            bh = max(body.content_size.height, body.virtual_size.height)
        except Exception:
            return
        if bw <= 0 or bh <= 0:
            self._inspect_chip_span_raw = None
            self._inspect_chip_sync_w = 0
            return
        for y in range(bh):
            try:
                strip = body.render_line(y)
            except Exception:
                break
            x = 0
            x0: int | None = None
            x1: int = 0
            for seg in strip:
                seg_w = cell_len(seg.text)
                st = seg.style
                is_chip = bool(
                    st is not None
                    and getattr(st, "meta", None)
                    and st.meta.get("folio_plugin_inspect") is True
                )
                if is_chip and seg_w > 0:
                    if x0 is None:
                        x0 = x
                    x1 = x + seg_w
                x += seg_w
            if x0 is not None and x1 > x0:
                self._inspect_chip_span_raw = (y, x0, x1)
                self._inspect_chip_sync_w = bw
                return
        self._inspect_chip_span_raw = None
        self._inspect_chip_sync_w = bw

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
        yield _DossierBody(id="inspector-body")

    def update_view(
        self,
        entry: Entry | None,
        preview: FilePreview | None,
        *,
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
        pending: bool = False,
    ) -> None:
        self.query_one("#inspector-body", Static).update(
            self._build_text(
                entry,
                preview,
                plugin_dossier=plugin_dossier,
                plugin_match=plugin_match,
                pending=pending,
            )
        )
        if self._inspect_chip_span is not None:
            self._sync_inspect_chip_span()
            self.call_after_refresh(self._sync_inspect_chip_span)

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
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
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
                plugin_dossier=plugin_dossier,
                plugin_match=plugin_match,
            )
        )
        if self._inspect_chip_span is not None:
            self._sync_inspect_chip_span()
            self.call_after_refresh(self._sync_inspect_chip_span)

    def on_click(self, event: events.Click) -> None:
        if self._inspect_chip_span is None:
            return
        line_y, x0, x1 = self._inspect_chip_span
        style = getattr(event, "style", None)
        if style is not None:
            # Live Textual mouse clicks carry the rendered cell Style; trust the
            # unforgeable chip metadata directly so off-chip cells never false-trigger.
            hit = bool(
                getattr(style, "meta", None)
                and style.meta.get("folio_plugin_inspect") is True
            )
        else:
            hit = False
            try:
                body = self.query_one("#inspector-body", Static)
            except Exception:
                body = None
            if body is not None and hasattr(event, "get_content_offset"):
                off = event.get_content_offset(body)
                if off is not None and off.y == line_y and x0 <= off.x < x1:
                    hit = True
        if hit:
            fn = getattr(self.app, "action_plugin_inspect", None)
            if callable(fn):
                fn()

    def _append_plugin_dossier(
        self,
        out: Text,
        plugin_dossier: DossierPluginResult | None,
        plugin_match: LoadedPlugin | None,
        w: int,
        pal: dict[str, str],
    ) -> bool:
        self._inspect_chip_span = None
        has_renderable = plugin_dossier is not None and plugin_dossier.renderable is not None
        has_match_only = (
            not has_renderable
            and plugin_match is not None
            and (plugin_dossier is None or plugin_dossier.error is None)
        )
        if not has_renderable and not has_match_only:
            return False

        try:
            body = self.query_one("#inspector-body", Static)
            body_w = body.content_size.width
        except Exception:
            body_w = 0
        wrap_w = max(20, body_w if body_w > 0 else w)
        header_w = max(20, min(wrap_w, max(20, w)))

        if not out.plain:
            visual_y = 0
        else:
            if not out.plain.endswith("\n"):
                out.append("\n")
            con = Console(width=wrap_w, height=1, force_terminal=False, _environ={})
            visual_y = len(out.wrap(con, wrap_w)) - 1

        chip_txt = "[I] Inspect"
        chip_w = cell_len(chip_txt)
        chip_style = Style(
            color=str(pal["ground"]),
            bgcolor=str(pal["accent"]),
            bold=True,
            meta={"folio_plugin_inspect": True},
        )

        if has_renderable:
            assert plugin_dossier is not None and plugin_dossier.renderable is not None
            raw_lbl = plugin_dossier.label or (
                plugin_match.label if plugin_match is not None else plugin_dossier.plugin_id
            )
            clean_lbl = (
                sanitize_plugin_text(raw_lbl, max_len=MAX_PLUGIN_LABEL_LEN).strip()
                or sanitize_plugin_text(plugin_dossier.plugin_id, max_len=MAX_PLUGIN_LABEL_LEN).strip()
                or "plugin"
            )
            prefix = "PLUGIN · "
            avail_lbl = header_w - cell_len(prefix) - 1 - chip_w
            if avail_lbl >= 1:
                clipped_lbl = _cell_clip(clean_lbl, avail_lbl)
                out.append("PLUGIN", style=f"bold {pal['accent']}")
                out.append(" · ", style=str(pal["dim"]))
                out.append(clipped_lbl, style=f"bold {pal['source']}")
                left_cells = cell_len(prefix) + cell_len(clipped_lbl)
            else:
                out.append("PLUGIN", style=f"bold {pal['accent']}")
                left_cells = cell_len("PLUGIN")
            gap = max(1, header_w - left_cells - chip_w)
            out.append(" " * gap)
            chip_x0 = left_cells + gap
            chip_x1 = chip_x0 + chip_w
            out.append(chip_txt, style=chip_style)
            out.append("\n")
            self._inspect_chip_span = (visual_y, chip_x0, chip_x1)
            out.append_text(plugin_dossier.renderable)
            if not plugin_dossier.renderable.plain.endswith("\n"):
                out.append("\n")
            return True

        assert plugin_match is not None
        raw_lbl = plugin_match.label or plugin_match.id
        clean_lbl = (
            sanitize_plugin_text(raw_lbl, max_len=MAX_PLUGIN_LABEL_LEN).strip()
            or sanitize_plugin_text(plugin_match.id, max_len=MAX_PLUGIN_LABEL_LEN).strip()
            or "plugin"
        )
        sep = " · "
        avail_lbl = header_w - chip_w - cell_len(sep)
        clipped_lbl = _cell_clip(clean_lbl, avail_lbl)
        out.append(chip_txt, style=chip_style)
        if clipped_lbl:
            out.append(sep, style=str(pal["dim"]))
            out.append(clipped_lbl, style=f"bold {pal['source']}")
        out.append("\n")
        self._inspect_chip_span = (visual_y, 0, chip_w)
        return False

    def _append_preview_body(self, out: Text, preview: FilePreview | None, w: int, pal: dict[str, str], big: bool) -> None:
        if preview is None:
            out.append("Preview pending…\n", style=str(pal["dim"]))
            return
        if preview.kind in {"error", "encrypted", "link", "empty", "cloud"}:
            if preview.kind in {"error", "encrypted"}:
                tone = str(pal["alert"])
            elif preview.kind == "link":
                tone = str(pal["warn"])
            elif preview.kind == "cloud":
                tone = str(pal["source"])
            else:
                tone = str(pal["dim"])
            out.append(f"{preview.note}\n", style=f"bold {tone}")
            return
        if preview.kind == "binary":
            out.append("BINARY HEX + STRINGS PREVIEW\n", style=f"bold {pal['accent']}")
            bp = preview.byte_profile
            if bp is not None:
                tier = resolve_dossier_tier(w, max(20, self.size.height or 34))
                out.append_text(
                    render_byte_profile_bar(
                        bp.printable_pct,
                        bp.nul_pct,
                        bp.high_pct,
                        bp.entropy,
                        bp.verdict,
                        w,
                        pal,
                        tier=tier,
                    )
                )
                out.append("\n")
                if tier != "S":
                    leg = f"█ TXT {bp.printable_pct:.0f}% · ▓ BIN {bp.high_pct:.0f}% · ░ NUL {bp.nul_pct:.0f}%"
                    out.append(clip(leg, w).rstrip() + "\n", style=str(pal["dim"]))
                out.append("\n")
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

    def _append_clipboard_strip(
        self,
        out: Text,
        w: int,
        pal: dict[str, str],
        app: FolioApp,
    ) -> None:
        file_clip = getattr(app, "_file_clipboard", None)
        if file_clip is None:
            return
        clip_mode, clip_items = file_clip
        clip_n = len(clip_items)
        strip_w = min(w, self.content_size.width) if self.content_size.width > 0 else w
        strip_w = max(16, strip_w)
        badge_bg = pal["warn"] if clip_mode == "CUT" else pal["ready"]
        paste_lbl = f" Paste ({clip_n} {clip_mode})"
        clear_key = "[Esc]"
        clear_lbl = " Clear"
        full_w = cell_len("[v]") + cell_len(paste_lbl) + 2 + cell_len(clear_key) + cell_len(clear_lbl)
        if full_w <= strip_w:
            out.append("[v]", style=f"bold {pal['ground']} on {badge_bg}")
            out.append(paste_lbl, style=f"bold {pal['ink']}")
            out.append("  ")
            out.append(clear_key, style=f"bold {pal['ground']} on {pal['accent']}")
            out.append(clear_lbl, style=str(pal["dim"]))
            out.append("\n")
            return
        short_w = cell_len("[v]") + cell_len(paste_lbl)
        if short_w <= strip_w:
            out.append("[v]", style=f"bold {pal['ground']} on {badge_bg}")
            out.append(paste_lbl, style=f"bold {pal['ink']}")
            out.append("\n")
            return
        out.append(_cell_clip(f"[v]{paste_lbl}", strip_w), style=f"bold {pal['ground']} on {badge_bg}")
        out.append("\n")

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
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
    ) -> Text:
        self._inspect_chip_span = None
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        zoomed_insp = getattr(app, "zoomed_pane", None) == "inspector"
        w = max(24, self.size.width - 2)
        if zoomed_insp:
            app_w = getattr(getattr(app, "size", None), "width", 0) or 0
            if app_w > 0:
                w = max(w, app_w - 4)
        big = bool(getattr(app, "is_big_screen", False)) or zoomed_insp
        out = Text()

        if not path:
            out.append("Select a folder or file to preview.\n", style=str(pal["dim"]))
            return out

        badge = pane_badge or ("HIT DOSSIER" if is_finder else "LIVE DOSSIER")
        out.append(f"· {badge}" if not pane_badge else badge, style=f"bold {pal['accent'] if pane_badge else pal['dim']}")
        if pinned_group:
            out.append(f"  ★ {clip(_single_line(pinned_group), 14).rstrip()}", style=f"bold {pal['accent']}")
        out.append("\n")
        clean_name = _single_line(name or path)
        clean_path = _single_line(path)
        clean_ft = _single_line(filetype)
        out.append(clip(clean_name, w).rstrip() + "\n", style=f"bold {pal['ink']}")
        size_txt = "Folder" if is_dir else fmt_bytes(size)
        meta_line = f"{clean_ft} · {size_txt} · {fmt_time(modified)}"
        out.append(clip(meta_line, w).rstrip() + "\n", style=str(pal["source"]))
        out.append(middle_clip_path(clean_path, w) + "\n", style=str(pal["dim"]))

        out.append("\n")
        if pane_badge:
            if w >= 68:
                chips = [("e", "Open"), ("y", "Path"), ("c", "Copy"), ("m", "Cut"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")]
                for k, lbl in chips:
                    cap_bg = pal["alert"] if k == "D" else pal["accent"]
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {cap_bg}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")
            else:
                for chip_row in (
                    [("e", "Open  "), ("c", "Copy  "), ("m", "Cut   ")],
                    [("z", "Zip   "), ("D", "Del   "), ("y", "Path  ")],
                ):
                    for k, lbl in chip_row:
                        cap_bg = pal["alert"] if k == "D" else pal["accent"]
                        out.append(f"[{k}]", style=f"bold {pal['ground']} on {cap_bg}")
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

        self._append_clipboard_strip(out, w, pal, app)
        out.append("─" * min(w, 80 if big else 64) + "\n", style=str(pal["track"]))

        if is_dir:
            out.append("SHALLOW FOLDER SUMMARY\n", style=f"bold {pal['dim']}")
            if listing is not None and listing.error:
                out.append(f"! {_single_line(listing.error)}\n", style=f"bold {pal['alert']}")
            elif listing is not None:
                direct_bytes = sum(f.size or 0 for f in listing.files)
                out.append(
                    f"  {len(listing.folders):,} folder(s) · {len(listing.files):,} direct file(s) · {fmt_bytes(direct_bytes)}\n",
                    style=str(pal["ink"]),
                )
                tier = resolve_dossier_tier(w, max(20, self.size.height or 34))
                if tier != "S" and listing.files:
                    mtimes = [fl.modified for fl in listing.files if fl.modified]
                    if mtimes:
                        out.append("  ACT ", style=f"bold {pal['dim']}")
                        out.append_text(
                            render_recency_spark(mtimes, 18 if tier == "L" else 12, pal)
                        )
                        out.append("\n")
                out.append("\nDIRECT ITEMS\n", style=f"bold {pal['dim']}")
                shown = 0
                nw = max(10, w - 16)
                for sub in listing.folders[:6]:
                    out.append(f"  [DIR ] {clip(_single_line(sub.name), nw).rstrip()}\n", style=str(pal["source"]))
                    shown += 1
                for fl in listing.files[: max(0, 12 - shown)]:
                    out.append(
                        f"  {clip(_single_line(fl.name), nw)}  {fmt_bytes(fl.size):>9}\n",
                        style=str(pal["ink"]),
                    )
                    shown += 1
                if shown == 0:
                    out.append("  Empty folder\n", style=str(pal["dim"]))
            else:
                out.append("  Instant preview · no recursive scan needed\n", style=str(pal["dim"]))
            if pane_badge:
                pane_a = app._pane_a_dir() if hasattr(app, "_pane_a_dir") else ""
                a_lbl = _single_line(os.path.basename(pane_a.rstrip(os.sep)) or pane_a)
                if a_lbl:
                    out.append(
                        "\n" + clip(f"Target: → Pane A ({a_lbl})", w).rstrip() + "\n",
                        style=f"bold {pal['ready']}",
                    )
            else:
                out.append("\n  Press Enter to open full recursive survey in Workbench\n", style=str(pal["dim"]))
            return out

        if pending:
            if plugin_match is not None:
                self._append_plugin_dossier(out, None, plugin_match, w, pal)
            out.append("Reading bounded preview…\n", style=str(pal["dim"]))
            return out
        if not self._append_plugin_dossier(out, plugin_dossier, plugin_match, w, pal):
            self._append_preview_body(out, preview, w, pal, big)
        return out

    def _build_text(
        self,
        entry: Entry | None,
        preview: FilePreview | None,
        *,
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
        pending: bool = False,
    ) -> Text:
        self._inspect_chip_span = None
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        zoomed_insp = getattr(app, "zoomed_pane", None) == "inspector"
        w = max(24, self.size.width - 2)
        if zoomed_insp:
            app_w = getattr(getattr(app, "size", None), "width", 0) or 0
            if app_w > 0:
                w = max(w, app_w - 4)
        big = bool(getattr(app, "is_big_screen", False)) or zoomed_insp
        out = Text()

        if entry is None:
            out.append("Select a file or folder to inspect.\n", style=str(pal["dim"]))
            return out

        out.append(clip(_single_line(entry.name), w).rstrip() + "\n", style=f"bold {pal['ink']}")
        meta_line = f"{_single_line(entry.filetype)} · {fmt_bytes(entry.size, entry.state)} · {fmt_time(entry.modified)}"
        out.append(clip(meta_line, w).rstrip() + "\n", style=str(pal["source"]))
        out.append(middle_clip_path(_single_line(entry.path), w) + "\n", style=str(pal["dim"]))

        # Balanced Quick-Action Chip Deck (1-row only when w >= 68 so chips never wrap)
        out.append("\n")
        row1 = [("e", "Open    "), ("x", "Explorer"), ("y", "CopyPath")]
        row2 = [("c", "Copy    "), ("m", "Cut     "), ("D", "Delete  ")]
        if w >= 74:
            for k, lbl in (("e", "Open"), ("x", "FM"), ("y", "Path"), ("c", "Copy"), ("m", "Cut"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")):
                cap_bg = pal["alert"] if k == "D" else pal["accent"]
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {cap_bg}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        elif w >= 68:
            for k, lbl in (("e", "Open"), ("y", "Path"), ("c", "Copy"), ("m", "Cut"), ("z", "Zip"), ("D", "Del"), ("!", "Sh")):
                cap_bg = pal["alert"] if k == "D" else pal["accent"]
                out.append(f"[{k}]", style=f"bold {pal['ground']} on {cap_bg}")
                out.append(f" {lbl} ", style=str(pal["ink"]))
            out.append("\n")
        else:
            for chip_row in (row1, row2):
                for k, lbl in chip_row:
                    cap_bg = pal["alert"] if k == "D" else pal["accent"]
                    out.append(f"[{k}]", style=f"bold {pal['ground']} on {cap_bg}")
                    out.append(f" {lbl} ", style=str(pal["ink"]))
                out.append("\n")

        self._append_clipboard_strip(out, w, pal, app)
        out.append("─" * min(w, 80 if big else 64) + "\n", style=str(pal["track"]))

        if entry.issue or entry.state in {"denied", "offline"}:
            out.append(f"! {_single_line(entry.issue or entry.state.upper())}\n", style=f"bold {pal['alert']}")
            if entry.kind == "folder" and entry.files is None:
                return out

        if entry.kind == "folder":
            tier = resolve_dossier_tier(w, max(20, self.size.height or 34))
            count_lbl = fmt_count(entry.files, entry.state)
            prof_hdr = clip(f"FORMAT PROFILE · {count_lbl} files · b {app.bar_form.upper()}", w).rstrip()
            out.append(f"{prof_hdr}\n", style=f"bold {pal['dim']}")
            prof = format_profile(entry)
            if prof:
                total_prof = sum(cnt for _, cnt in prof)
                if tier != "S":
                    comp_w = max(14, min(w, 56 if tier == "L" else 42))
                    out.append_text(render_stacked_composition(prof, comp_w, pal))
                    out.append("\n")
                pmax = max(cnt for _, cnt in prof)
                bar_w = 14 if tier == "L" else (10 if tier == "M" else 6)
                show_pct = tier != "S" and w >= 38
                tail_w = (bar_w + 15) if show_pct else (bar_w + 10)
                lw = max(8, w - tail_w)
                for idx, (lbl, cnt) in enumerate(prof):
                    swatch, col = category_slot(idx, pal)
                    out.append(f"{swatch} ", style=col)
                    out.append(clip(lbl, lw) + " ", style=str(pal["ink"]))
                    out.append_text(render_bar(cnt, pmax, app.bar_form, bar_w, col, str(pal["track"])))
                    if show_pct and total_prof > 0:
                        pct = int(round(cnt / total_prof * 100))
                        out.append(f" {pct:>3d}% {cnt:>4,}\n", style=str(pal["ink"]))
                    else:
                        out.append(f" {cnt:>5,}\n", style=str(pal["ink"]))
            else:
                note = "Scanning folder…" if app.scan_running else "Empty folder (0 files)"
                out.append(f"  {note}\n", style=str(pal["dim"]))

            if tier != "S":
                mtimes: list[float] = []
                stack = list(entry.children)
                while stack and len(mtimes) < 500:
                    node = stack.pop()
                    if node.kind == "file":
                        if node.modified:
                            mtimes.append(node.modified)
                    elif node.children:
                        stack.extend(node.children)
                if mtimes:
                    out.append("\nACTIVITY\n", style=f"bold {pal['dim']}")
                    out.append("  ")
                    out.append_text(render_recency_spark(mtimes, 24 if tier == "L" else 14, pal))
                    out.append("\n")

            out.append("\nDIRECT ITEMS\n", style=f"bold {pal['dim']}")
            direct_limit = 12 if big else 6
            if entry.children:
                for child in entry.children[:direct_limit]:
                    nw = max(8, w - 14)
                    out.append(f"  {clip(_single_line(child.name), nw)}  {fmt_bytes(child.size, child.state):>9}\n", style=str(pal["ink"]))
            else:
                out.append("  No direct children\n", style=str(pal["dim"]))
            out.append(f"\nSurvey: {entry.state.upper()} · {entry.scanned_at}\n", style=str(pal["dim"]))
            if getattr(app, "dual_open", False) and getattr(app, "pane_b_dir", ""):
                b_lbl = _single_line(os.path.basename(app.pane_b_dir.rstrip(os.sep)) or app.pane_b_dir)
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

        allow_plugin = (not entry.is_link) and (entry.state not in {"denied", "offline"})
        if pending:
            if allow_plugin and plugin_match is not None:
                self._append_plugin_dossier(out, None, plugin_match, w, pal)
            out.append("Reading bounded preview…\n", style=str(pal["dim"]))
            return out
        if not (allow_plugin and self._append_plugin_dossier(out, plugin_dossier, plugin_match, w, pal)):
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
        self._live_ring: deque[float] = deque(maxlen=12)
        self._live_state: tuple[str, int, str] | None = None
        self._live_last_count: int = 0

    @property
    def has_live_telemetry(self) -> bool:
        return self._live_state is not None

    def set_live_telemetry(
        self,
        label: str,
        count: int,
        detail: str = "",
        *,
        sample: float | None = None,
    ) -> None:
        """Render a 1-row bounded-ring live telemetry strip on #event-latest (zero timers)."""
        clean_label = _single_line(label).upper()[:12] or "LIVE"
        clean_detail = _single_line(detail)
        safe_count = max(0, int(count))
        if self._live_state is None or self._live_state[0] != clean_label:
            self._live_ring.clear()
            self._live_last_count = 0
        if sample is not None:
            val = max(0.0, float(sample))
        elif self._live_ring:
            val = float(max(0, safe_count - self._live_last_count))
        else:
            val = float(safe_count)
        self._live_last_count = safe_count
        self._live_ring.append(val)
        self._live_state = (clean_label, safe_count, clean_detail)
        self._show_latest()

    def clear_live_telemetry(self, *, label: str | None = None) -> None:
        """Clear live telemetry and restore the standard latest event log row."""
        if self._live_state is None and not self._live_ring:
            return
        if label is not None and self._live_state is not None:
            if self._live_state[0] != (_single_line(label).upper()[:12] or "LIVE"):
                return
        self._live_state = None
        self._live_ring.clear()
        self._live_last_count = 0
        self._show_latest()

    def compose(self) -> ComposeResult:
        yield self.latest
        yield self.history

    def record(self, message: str, severity: str = "information", timestamp: str | None = None) -> None:
        moment = timestamp or datetime.now().strftime("%H:%M:%S")
        clean_msg = _single_line(message)
        self.entries.append((moment, severity, clean_msg))
        self.total_events += 1
        if len(self.entries) > self.MAX_ENTRIES:
            self.entries.pop(0)
            self.retheme()
        else:
            self._write_entry(moment, severity, clean_msg)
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
        if self._live_state is not None:
            label, count, detail = self._live_state
            w_self = self.size.width
            if w_self <= 0:
                app_size = getattr(self.app, "size", None)
                w_self = getattr(app_size, "width", 120) or 120
            avail = max(36, w_self - 2)
            row = Text()
            row.append(" ● LIVE ", style=f"bold {pal['ground']} on {pal['ready']}")
            row.append(f" {label} ", style=f"bold {pal['ink']}")
            spark_chars = "▁▂▃▄▅▆▇█"
            vals = list(self._live_ring)[-10:]
            peak = max(vals) if vals else 0.0
            pad_n = max(0, 10 - len(vals))
            if pad_n:
                row.append("·" * pad_n, style=str(pal["dim"]))
            for v in vals:
                if v <= 0.0:
                    row.append("·", style=str(pal["dim"]))
                elif peak <= 0.0:
                    row.append(spark_chars[0], style=str(pal["accent"]))
                else:
                    idx = max(0, min(7, int(round((v / peak) * 7))))
                    row.append(spark_chars[idx], style=str(pal["accent"]))
            row.append(f" {count:,}", style=f"bold {pal['source']}")
            if detail:
                rem = avail - cell_len(row.plain) - 3
                if rem >= 4:
                    row.append(f" · {clip(detail, rem).rstrip()}", style=str(pal["dim"]))
            self.latest.update(row)
            return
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
            q_out.append(clip("  Stage across folders, then run c Copy · m Cut · v Paste · z Zip · s Tool", qw).rstrip(), style=str(pal["dim"]))
        else:
            max_rows = 5
            show_items = items[: max_rows - 1] if count > max_rows else items[:max_rows]
            for idx, item in enumerate(show_items):
                tag = "[DIR ]" if item.kind == "folder" else "[FILE]"
                sz = "folder" if item.kind == "folder" else fmt_bytes(item.size)
                path_w = max(10, qw - 20)
                q_out.append("  ", style=str(pal["dim"]))
                q_out.append(tag, style=f"bold {pal['accent']}" if item.kind == "folder" else f"bold {pal['source']}")
                q_out.append(f" {middle_clip_path(_single_line(item.path), path_w):<{path_w}} ", style=str(pal["ink"]))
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

        tool_snippet = _single_line(getattr(app, "last_tool_snippet", ""))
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


class BashDrawer(Vertical):
    """Option A full-width slide-up Bottom Bash Terminal Drawer (hidden by default)."""

    def __init__(self, *, id: str | None = "bash-drawer", classes: str | None = "hidden") -> None:
        super().__init__(id=id, classes=classes)
        self._plain_lines: deque[str] = deque(maxlen=MAX_SCROLLBACK_LINES)
        self._history_index: int = -1
        self._history_draft: str = ""

    def compose(self) -> ComposeResult:
        yield Static("", id="bash-header", markup=False)
        yield RichLog(
            id="bash-log",
            max_lines=MAX_SCROLLBACK_LINES,
            min_width=20,
            wrap=True,
            highlight=False,
            markup=False,
            auto_scroll=True,
        )
        with Horizontal(id="bash-prompt-row"):
            yield Static("$ ", id="bash-prompt-prefix", markup=False)
            yield Input(
                placeholder="bash command ({path} {dir} {marked}) · ↑↓ history · Esc close",
                id="bash-input",
            )

    def refresh_header(
        self,
        backend: BashBackend | None,
        cwd: str,
        *,
        running: bool = False,
        last_exit: int | None = None,
        shell_pref: str = "bash",
    ) -> None:
        try:
            hdr = self.query_one("#bash-header", Static)
        except Exception:
            return
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        w = max(20, hdr.content_size.width or self.content_size.width or self.size.width or 80)

        out = Text(no_wrap=True, overflow="crop")
        if backend is not None:
            badge_txt = f" {backend.label} "
            badge_style = f"bold {pal['ground']} on {pal['accent']}"
        else:
            badge_txt = " NO BASH "
            badge_style = f"bold {pal['ground']} on {pal['alert']}"
        out.append(badge_txt, style=badge_style)
        out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")

        pref_txt = " :BASH " if shell_pref == "bash" else " :PS "
        out.append(pref_txt, style=f"bold {pal['source']} on {pal['panel']}")
        out.append(" ", style=f"{pal['dim']} on {pal['elevated']}")

        if running:
            st_txt = " RUNNING "
            st_style = f"bold {pal['ground']} on {pal['warn']}"
        elif last_exit is not None and last_exit != 0:
            st_txt = f" EXIT {last_exit} "
            st_style = f"bold {pal['ground']} on {pal['alert']}"
        else:
            st_txt = " READY "
            st_style = f"bold {pal['ground']} on {pal['ready']}"
        out.append(st_txt, style=st_style)

        right = ""
        if w >= 112:
            right = "^C Stop · Alt+Y Copy · Alt+! Full · Esc Close"
        elif w >= 86:
            right = "^C Stop · Esc Close"

        used = cell_len(out.plain)
        right_cost = (cell_len(right) + 2) if right else 0
        cwd_budget = w - used - right_cost - 2
        clean_cwd = _single_line(cwd or "")
        if clean_cwd and cwd_budget >= 6:
            out.append("  ", style=f"{pal['dim']} on {pal['elevated']}")
            out.append(middle_clip_path(clean_cwd, cwd_budget), style=f"{pal['ink']} on {pal['elevated']}")

        if right:
            rem = w - cell_len(out.plain) - cell_len(right)
            if rem >= 1:
                out.append(" " * rem, style=f"{pal['dim']} on {pal['elevated']}")
                out.append(right, style=f"{pal['dim']} on {pal['elevated']}")

        out.truncate(w, overflow="crop")
        hdr.update(out)

    def append_output(self, text_chunk: str, *, is_command_echo: bool = False) -> None:
        try:
            log = self.query_one("#bash-log", RichLog)
        except Exception:
            log = None
        pal = self.app.pal  # type: ignore[attr-defined]
        lines = text_chunk.split("\n")
        for raw_line in lines:
            sanitized = sanitize_bash_ansi(raw_line)
            rendered = Text.from_ansi(sanitized)
            if is_command_echo:
                rendered.stylize(f"bold {pal['accent']}")
            self._plain_lines.append(rendered.plain)
            if log is not None:
                log.write(rendered)

    def step_history(self, delta: int, history: Sequence[str]) -> None:
        try:
            inp = self.query_one("#bash-input", Input)
        except Exception:
            return
        if delta < 0:
            if not history:
                return
            if self._history_index == -1:
                self._history_draft = inp.value
                self._history_index = 0
            else:
                self._history_index = min(len(history) - 1, self._history_index + 1)
            new_val = history[self._history_index]
        elif delta > 0:
            if self._history_index == -1:
                return
            if not history or self._history_index <= 0:
                self._history_index = -1
                new_val = self._history_draft
            else:
                self._history_index = min(len(history) - 1, self._history_index - 1)
                new_val = history[self._history_index]
        else:
            return
        with inp.prevent(Input.Changed):
            inp.value = new_val
        inp.cursor_position = len(new_val)

    def reset_history_nav(self) -> None:
        self._history_index = -1
        self._history_draft = ""

    def plain_output_text(self) -> str:
        return "\n".join(self._plain_lines)

    def clear_output(self) -> None:
        self._plain_lines.clear()
        try:
            self.query_one("#bash-log", RichLog).clear()
        except Exception:
            pass
