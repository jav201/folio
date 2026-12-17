"""Option A Classic Modal Compare Workbench TUI widgets for Folio v2.2.

Provides:
- Pure responsive layout, timestamp formatting, badge styling, and UI row filtering helpers
- ``CompareHeaderBar``: two-row sanitized header with clickable filter/export/close chips
- ``CompareFolderTable``: symmetric ``Left | Status | Right`` folder comparison table
- ``CompareFileDiffView``: full-width Side-by-Side (viewport-lazy intra-line spans),
  cached Unified diff, and width-tiered 64 KB Binary Hex Diff viewer
"""
from __future__ import annotations

import bisect
from collections.abc import Sequence
from datetime import datetime
import math
import re

from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.geometry import Offset
from textual.message import Message
from textual.widgets import Static

from folio.compare_file import (
    DEFAULT_HEX_WINDOW_BYTES,
    HEX_ROW_BYTES,
    FileDiffHunk,
    FileDiffLine,
    FileDiffResult,
    HexDiffResult,
    HexDiffRow,
    compute_intraline_spans,
    format_unified_diff,
    step_hunk_index,
)
from folio.compare_folder import FolderCompareRow, filter_compare_rows
from folio.explorer_widgets import _clip_cells, _single_line, _tail_clip_cells
from folio.models import fmt_bytes
from folio.themes import PALETTES

COMPARE_FILTER_KINDS: tuple[str, ...] = (
    "all",
    "diff",
    "left_only",
    "right_only",
    "same",
    "link_error",
)
COMPARE_FILTER_KEYS: dict[str, str] = {
    "1": "all",
    "2": "diff",
    "3": "left_only",
    "4": "right_only",
    "5": "same",
    "6": "link_error",
}
COMPARE_MODES: tuple[str, ...] = ("fast", "content", "size_only")
WIDE_MTIME_SIDE_MIN: int = 58       # side_w >= 58 shows MODIFIED (wide >= 131 cols); <= 120 cols tucks MODIFIED
MAX_SPAN_CACHE_ENTRIES: int = 1024  # F-7: bounded viewport-lazy intra-line span cache

_VALID_VIEW_MODES: frozenset[str] = frozenset({"split", "unified", "hex"})

# Code-line sanitizer preserves tab indentation while stripping all ANSI/OSC/DCS/CSI/ESC and C0/C1 controls
_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)")
_ANSI_DCS_RE = re.compile(r"(?:\x1bP|\x90)[^\x1b\x9c]*(?:\x1b\\|\x9c|$)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_RE = re.compile(r"[\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")

__all__ = [
    "COMPARE_FILTER_KINDS",
    "COMPARE_FILTER_KEYS",
    "COMPARE_MODES",
    "WIDE_MTIME_SIDE_MIN",
    "MAX_SPAN_CACHE_ENTRIES",
    "compute_folder_columns",
    "format_compare_mtime",
    "format_size_delta",
    "build_diff_composition_line",
    "status_badge_spec",
    "filter_folder_rows_ui",
    "CompareHeaderAction",
    "CompareRowActivated",
    "CompareHeaderBar",
    "CompareFolderTable",
    "CompareFileDiffView",
]


# ---------------------------------------------------------------------------
# Internal Formatting & Standalone-Safe Widget Helpers
# ---------------------------------------------------------------------------


def _clean(text: object) -> str:
    """Sanitize arbitrary display text to a single escape-free terminal line."""
    if text is None:
        return ""
    raw = str(text)
    if not raw:
        return ""
    return _single_line(raw)


def _clean_code_line(text: object) -> str:
    """Sanitize a code/diff line keeping tab indentation while removing terminal escapes."""
    if text is None:
        return ""
    raw = str(text)
    if not raw:
        return ""
    cleaned = _ANSI_OSC_RE.sub("", raw)
    cleaned = _ANSI_DCS_RE.sub("", cleaned)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = cleaned.replace("\t", "    ")
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    return cleaned


def _pad_cells(text: str, width: int, *, align: str = "left") -> str:
    """Clip and pad ``text`` to exact ``width`` terminal cells."""
    if width <= 0:
        return ""
    clipped = _clip_cells(text, width)
    gap = max(0, width - cell_len(clipped))
    if align == "right":
        return (" " * gap) + clipped
    if align == "center":
        left_gap = gap // 2
        right_gap = gap - left_gap
        return (" " * left_gap) + clipped + (" " * right_gap)
    return clipped + (" " * gap)


def _get_pal(widget: Static) -> dict[str, str]:
    """Return active Folio palette tokens, falling back safely to Corgi when unmounted."""
    try:
        app = widget.app
    except Exception:
        return PALETTES["corgi"].tokens
    pal = getattr(app, "pal", None)
    if isinstance(pal, dict) and "ink" in pal:
        return pal
    return PALETTES["corgi"].tokens


def _is_dark_theme(widget: Static) -> bool:
    """Return True if the active Folio theme is dark (defaults to True standalone)."""
    try:
        app = widget.app
        pal_obj = PALETTES.get(getattr(app, "palette_name", "corgi"))
        if pal_obj is not None:
            return pal_obj.dark
    except Exception:
        pass
    return True


def _safe_content_size(widget: Static) -> tuple[int, int]:
    """Read ``(width, height)`` safely without triggering recursive compositor reflow."""
    if widget.is_attached:
        try:
            comp = widget.screen._compositor
            if widget not in comp._full_map:
                app_sz = widget.app.size
                return (app_sz.width or 0, app_sz.height or 0)
        except Exception:
            pass
    try:
        cs = widget.content_size
        cw = getattr(cs, "width", 0) or 0
        ch = getattr(cs, "height", 0) or 0
        if cw > 0 or ch > 0:
            return (cw, ch)
    except Exception:
        pass
    try:
        sz = widget.size
        return (getattr(sz, "width", 0) or 0, getattr(sz, "height", 0) or 0)
    except Exception:
        return (0, 0)


def _widget_width(widget: Static, *, default: int = 120, minimum: int = 1) -> int:
    """Resolve current content width safely both mounted and standalone."""
    w, _ = _safe_content_size(widget)
    if w <= 0:
        try:
            w = widget.app.size.width or 0
        except Exception:
            w = 0
    return max(minimum, w or default)


def _widget_height(widget: Static, *, default: int = 24, minimum: int = 1) -> int:
    """Resolve current content height safely both mounted and standalone."""
    _, h = _safe_content_size(widget)
    if h <= 0:
        try:
            h = widget.app.size.height or 0
        except Exception:
            h = 0
    return max(minimum, h or default)


def _safe_line_text(line: Text, max_width: int) -> Text:
    """Ensure a single-line ``Text`` object never exceeds ``max_width`` terminal cells."""
    if max_width <= 0:
        return Text("", no_wrap=True, overflow="crop")
    if cell_len(line.plain) > max_width:
        line.truncate(max_width, overflow="crop")
    return line


def _append_code_spans(
    out: Text,
    text: str,
    width: int,
    spans: Sequence[tuple[int, int]],
    base_style: str,
    hi_style: str,
) -> None:
    """Append ``text`` padded/clipped to exact ``width`` cells with intra-line highlight spans."""
    if width <= 0:
        return
    clipped = _clip_cells(text, width)
    n_clip = len(clipped)
    if spans and n_clip > 0:
        pos = 0
        for raw_s0, raw_s1 in spans:
            if raw_s1 <= pos:
                continue
            s0 = max(pos, min(raw_s0, n_clip))
            s1 = max(s0, min(raw_s1, n_clip))
            if s0 > pos:
                out.append(clipped[pos:s0], style=base_style)
            if s1 > s0:
                out.append(clipped[s0:s1], style=hi_style)
            pos = s1
            if pos >= n_clip:
                break
        if pos < n_clip:
            out.append(clipped[pos:], style=base_style)
    else:
        out.append(clipped, style=base_style)
    pad = max(0, width - cell_len(clipped))
    if pad:
        out.append(" " * pad, style=base_style)


def _diff_bg_tokens(pal: dict[str, str], dark: bool) -> dict[str, str]:
    """Return contrast-safe semantic diff background and highlight styles for dark/light palettes."""
    if dark:
        return {
            "del_bg": "#2A1B1B",
            "ins_bg": "#18291C",
            "del_hi": f"bold {pal['ground']} on {pal['alert']}",
            "ins_hi": f"bold {pal['ground']} on {pal['ready']}",
            "del_only_hi": f"bold {pal['alert']} on #442225",
            "ins_only_hi": f"bold {pal['ready']} on #1F3B24",
        }
    return {
        "del_bg": "#F2D5D5",
        "ins_bg": "#D4EAD7",
        "del_hi": f"bold {pal['ground']} on {pal['alert']}",
        "ins_hi": f"bold {pal['ground']} on {pal['ready']}",
        "del_only_hi": f"bold {pal['alert']} on #E6B8B8",
        "ins_only_hi": f"bold {pal['ready']} on #B6DFBC",
    }


def _hex_byte_diff(row: HexDiffRow, idx: int) -> bool:
    """Return True if byte lane ``idx`` differs between left and right."""
    if idx < len(row.diff_mask):
        return bool(row.diff_mask[idx])
    has_l = idx < len(row.left_bytes)
    has_r = idx < len(row.right_bytes)
    if has_l != has_r:
        return True
    if has_l and has_r:
        return row.left_bytes[idx] != row.right_bytes[idx]
    return False


def _safe_ascii_char(ascii_str: str, idx: int) -> str:
    """Return a strictly 1-cell printable ASCII char for lane ``idx``, or space if past EOF."""
    if idx >= len(ascii_str):
        return " "
    ch = ascii_str[idx]
    code = ord(ch)
    return ch if (0x20 <= code <= 0x7E) else "."


# ---------------------------------------------------------------------------
# Pure Layout, Formatting & Filtering Helpers
# ---------------------------------------------------------------------------


def compute_folder_columns(width: int) -> tuple[int, int, int, int, int]:
    """Compute Option A symmetric folder table widths ``(side_w, stat_w, name_w, size_w, mtime_w)``.

    Guarantees:
    - ``side_w * 2 + stat_w + 5 <= max(width, 40)``
    - ``2 + name_w + (1 + size_w if size_w else 0) + (1 + mtime_w if mtime_w else 0) <= side_w``
    """
    w = max(40, int(width))
    stat_w = 10
    side_w = max(12, (w - stat_w - 5) // 2)
    size_w = 9 if side_w >= 19 else 0
    mtime_w = 12 if side_w >= WIDE_MTIME_SIDE_MIN else 0
    if size_w > 0:
        name_w = max(4, side_w - size_w - mtime_w - 4)
    else:
        name_w = max(4, side_w - 2)
    return (side_w, stat_w, name_w, size_w, mtime_w)


def format_compare_mtime(mtime: float | None) -> str:
    """Format epoch seconds to a compact 12-cell timestamp (``%b %d %H:%M``) or ``—``."""
    if mtime is None or isinstance(mtime, bool) or not isinstance(mtime, (int, float)):
        return "—"
    if not math.isfinite(mtime):
        return "—"
    try:
        formatted = datetime.fromtimestamp(mtime).strftime("%b %d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "—"
    return _clip_cells(formatted, 12)


def format_size_delta(left_size: int | None, right_size: int | None) -> tuple[str, int]:
    """Format a diverging size-delta indicator ``(label, sign)`` for paired files.

    Returns ``("", 0)`` if either size is missing, ``("0 B", 0)`` when equal,
    ``("+<size> ▲", 1)`` when right grew, and ``("-<size> ▼", -1)`` when right shrank.
    """
    if left_size is None or right_size is None:
        return ("", 0)
    if isinstance(left_size, bool) or isinstance(right_size, bool):
        return ("", 0)
    delta = int(right_size) - int(left_size)
    if delta == 0:
        return ("0 B", 0)
    if delta > 0:
        return (f"+{fmt_bytes(delta)} ▲", 1)
    return (f"-{fmt_bytes(-delta)} ▼", -1)


def build_diff_composition_line(
    counts: dict[str, int],
    width: int,
    pal: dict[str, str],
) -> Text:
    """Build a 1-row stacked Diff Composition Bar (double-coded glyph + semantic role)."""
    w = max(1, int(width))
    panel_bg = f"on {pal['panel']}"
    c_diff = max(0, int(counts.get("diff", 0) or 0))
    c_left = max(0, int(counts.get("left_only", 0) or 0))
    c_right = max(0, int(counts.get("right_only", 0) or 0))
    c_same = max(0, int(counts.get("same", 0) or 0))
    if "link" in counts or "error" in counts:
        c_err = max(0, int(counts.get("link", 0) or 0)) + max(0, int(counts.get("error", 0) or 0))
    else:
        c_err = max(0, int(counts.get("link_error", 0) or 0))

    buckets: tuple[tuple[str, str, str, int], ...] = (
        ("Diff", "▓", str(pal["warn"]), c_diff),
        ("L", "█", str(pal["source"]), c_left),
        ("R", "▒", str(pal["ready"]), c_right),
        ("Err", "◆", str(pal["alert"]), c_err),
        ("Same", "░", str(pal["dim"]), c_same),
    )
    total = sum(b[3] for b in buckets)
    line = Text(no_wrap=True, overflow="crop")
    if total <= 0:
        line.append(_pad_cells(" COMP · empty", w), style=f"{pal['dim']} {panel_bg}")
        return _safe_line_text(line, w)

    prefix = " COMP " if w >= 48 else " "
    prefix_w = cell_len(prefix)
    active = [(lbl, g, col, cnt) for lbl, g, col, cnt in buckets if cnt > 0]

    full_legend: list[tuple[str, str]] = []
    compact_legend: list[tuple[str, str]] = []
    for lbl, g, col, cnt in active:
        pct = max(1, round((cnt / total) * 100)) if cnt > 0 else 0
        full_legend.append((f"  {g} {pct}% {lbl}", f"{col} {panel_bg}"))
        compact_legend.append((f" {g}{pct}%", f"{col} {panel_bg}"))

    full_leg_w = sum(cell_len(t) for t, _ in full_legend)
    compact_leg_w = sum(cell_len(t) for t, _ in compact_legend)

    chosen_legend: list[tuple[str, str]] = []
    if w - prefix_w - full_leg_w - 2 >= 14:
        chosen_legend = full_legend
        leg_w = full_leg_w
    elif w - prefix_w - compact_leg_w - 2 >= 10:
        chosen_legend = compact_legend
        leg_w = compact_leg_w
    else:
        leg_w = 0

    bar_w = max(4, min(44, w - prefix_w - leg_w - 1))
    raw = [bar_w * (cnt / total) for _, _, _, cnt in active]
    alloc = [int(x) for x in raw]
    if bar_w >= len(active):
        for i in range(len(active)):
            if alloc[i] == 0:
                alloc[i] = 1
    diff_cells = bar_w - sum(alloc)
    if diff_cells > 0:
        order = sorted(range(len(active)), key=lambda i: raw[i] - int(raw[i]), reverse=True)
        for i in order[:diff_cells]:
            alloc[i] += 1
    elif diff_cells < 0:
        for _ in range(-diff_cells):
            best = max(range(len(active)), key=lambda i: alloc[i])
            if alloc[best] > 0:
                alloc[best] -= 1

    line.append(prefix, style=f"bold {pal['dim']} {panel_bg}")
    for i, (_lbl, g, col, _cnt) in enumerate(active):
        c = alloc[i]
        if c > 0:
            line.append(g * c, style=f"{col} {panel_bg}")
    for txt, st in chosen_legend:
        if cell_len(line.plain) + cell_len(txt) <= w:
            line.append(txt, style=st)
    rem = max(0, w - cell_len(line.plain))
    if rem:
        line.append(" " * rem, style=panel_bg)
    return _safe_line_text(line, w)


def status_badge_spec(status: str, pal: dict[str, str]) -> tuple[str, str]:
    """Map ``FolderCompareRow.status`` to a compact 6-cell label and Rich style."""
    if status in {"diff_content", "diff_size"}:
        return ("≠ DIFF", f"bold {pal['warn']}")
    if status == "type_mismatch":
        return ("! TYPE", f"bold {pal['alert']}")
    if status == "left_only":
        return ("< LEFT", f"bold {pal['source']}")
    if status == "right_only":
        return ("> RGHT", f"bold {pal['ready']}")
    if status == "same":
        return ("= SAME", str(pal["dim"]))
    if status == "link":
        return ("@ LINK", f"bold {pal['accent']}")
    return ("! ERR ", f"bold {pal['alert']}")


def filter_folder_rows_ui(
    rows: Sequence[FolderCompareRow],
    *,
    kind: str = "all",
    query: str = "",
) -> tuple[FolderCompareRow, ...]:
    """Filter folder compare rows including the combined UI ``link_error`` bucket."""
    if kind == "link_error":
        q = query.strip().casefold() if isinstance(query, str) else ""
        out: list[FolderCompareRow] = []
        for row in rows:
            if row.status not in {"link", "error"}:
                continue
            if q and q not in row.rel_path.casefold():
                continue
            out.append(row)
        return tuple(out)
    return filter_compare_rows(rows, kind=kind, query=query)


# ---------------------------------------------------------------------------
# Messages (handler_name pinned AFTER class definition for Textual 8.2.8)
# ---------------------------------------------------------------------------


class CompareHeaderAction(Message):
    """Posted when a clickable header chip (export, close, or filter) is clicked."""

    def __init__(self, action: str, value: str = "") -> None:
        super().__init__()
        self.action = action
        self.value = value


# Pin handler_name AFTER class definition (Message.__init_subclass__ overwrites class-body values).
CompareHeaderAction.handler_name = "on_compare_header_action"


class CompareRowActivated(Message):
    """Posted when a folder compare row is activated via Enter or double-click."""

    def __init__(self, row: FolderCompareRow) -> None:
        super().__init__()
        self.row = row


CompareRowActivated.handler_name = "on_compare_row_activated"


# ---------------------------------------------------------------------------
# CompareHeaderBar
# ---------------------------------------------------------------------------


class CompareHeaderBar(Static):
    """Option A two/three-row Compare header with clickable chips and Diff Composition Bar."""

    DEFAULT_CSS = "CompareHeaderBar { width: 1fr; height: auto; min-height: 2; max-height: 3; }"
    can_focus = False

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._action_spans: list[tuple[int, int, int, str, str]] = []
        self._last_kind: str = ""
        self._last_args: dict[str, object] = {}
        self._last_render_width: int = 0
        self._rendered: Text = Text(" \n ", no_wrap=True, overflow="crop")

    def update_folder_header(
        self,
        left_root: str,
        right_root: str,
        mode: str,
        active_filter: str,
        counts: dict[str, int],
        subtitle: str,
        *,
        filter_query: str = "",
        busy: bool = False,
    ) -> None:
        """Render the Option A two-row folder compare header and record clickable spans."""
        self._last_kind = "folder"
        self._last_args = {
            "left_root": left_root,
            "right_root": right_root,
            "mode": mode,
            "active_filter": active_filter,
            "counts": dict(counts) if isinstance(counts, dict) else {},
            "subtitle": subtitle,
            "filter_query": filter_query,
            "busy": bool(busy),
        }
        self._rebuild_header()
        if self.is_attached:
            self.refresh(layout=True)

    def update_file_header(
        self,
        rel_label: str,
        hunk_pos: str,
        *,
        view_mode: str,
        ignore_ws: bool,
        ignore_case: bool,
        ignore_eol: bool,
        is_direct: bool,
        hex_info: str = "",
    ) -> None:
        """Render the Option A two-row file/hex diff header and record clickable spans."""
        self._last_kind = "file"
        self._last_args = {
            "rel_label": rel_label,
            "hunk_pos": hunk_pos,
            "view_mode": view_mode,
            "ignore_ws": bool(ignore_ws),
            "ignore_case": bool(ignore_case),
            "ignore_eol": bool(ignore_eol),
            "is_direct": bool(is_direct),
            "hex_info": hex_info,
        }
        self._rebuild_header()
        if self.is_attached:
            self.refresh(layout=True)

    def on_resize(self, _event: events.Resize) -> None:
        if self._last_kind:
            self._rebuild_header()
            if self.is_attached:
                self.refresh()

    def on_click(self, event: events.Click) -> None:
        if getattr(event, "button", 1) != 1:
            return
        if hasattr(event, "get_content_offset"):
            off = event.get_content_offset(self)
            if off is None:
                return
            cx, cy = off.x, off.y
        else:
            cx, cy = event.x, event.y
        for line_y, x0, x1, action, value in self._action_spans:
            if line_y == cy and x0 <= cx < x1:
                self.post_message(CompareHeaderAction(action, value))
                event.stop()
                return

    def render(self) -> Text:
        cur_w = _widget_width(self, default=120, minimum=1)
        if self._last_kind and cur_w != self._last_render_width:
            self._rebuild_header()
        return self._rendered

    def _rebuild_header(self) -> None:
        w = _widget_width(self, default=120, minimum=1)
        self._last_render_width = w
        if self._last_kind == "folder":
            self._rendered, self._action_spans = self._build_folder_header(w)
        elif self._last_kind == "file":
            self._rendered, self._action_spans = self._build_file_header(w)

    def _build_folder_header(
        self,
        w: int,
    ) -> tuple[Text, list[tuple[int, int, int, str, str]]]:
        pal = _get_pal(self)
        args = self._last_args
        left_root = _clean(args.get("left_root", ""))
        right_root = _clean(args.get("right_root", ""))
        raw_mode = _clean(args.get("mode", "fast")).lower()
        active_filter = str(args.get("active_filter", "all"))
        counts_raw = args.get("counts")
        counts: dict[str, int] = counts_raw if isinstance(counts_raw, dict) else {}
        subtitle = _clean(args.get("subtitle", ""))
        filter_query = _clean(args.get("filter_query", ""))
        busy = bool(args.get("busy", False))

        spans: list[tuple[int, int, int, str, str]] = []
        bg = f"on {pal['elevated']}"
        panel_bg = f"on {pal['panel']}"

        # --- Line 0: Badges + Paths + Right clickable [E Export] [Esc Close] ---
        line0 = Text(no_wrap=True, overflow="crop")
        if w >= 48:
            exp_txt = " E Export "
            cls_txt = " Esc Close "
        elif w >= 30:
            exp_txt = " E Exp "
            cls_txt = " Esc "
        else:
            exp_txt = " E "
            cls_txt = " X "
        exp_w = cell_len(exp_txt)
        cls_w = cell_len(cls_txt)
        sep_r = 1 if w >= (exp_w + cls_w + 1) else 0
        right_w = exp_w + sep_r + cls_w

        mode_map = {"fast": "FAST", "content": "CONTENT", "size_only": "SIZE"}
        mode_lbl = "SCANNING" if busy else mode_map.get(raw_mode, (raw_mode.upper()[:8] or "FAST"))
        mode_tok = f" {mode_lbl} "
        mode_st = f"bold {pal['ground']} on {pal['warn']}" if busy else f"bold {pal['ground']} on {pal['ready']}"
        title_tok = " COMPARE "

        left_budget = max(0, w - right_w)
        x0_used = 0
        if left_budget > 0:
            t_clipped = _clip_cells(title_tok, left_budget)
            line0.append(t_clipped, style=f"bold {pal['ground']} on {pal['accent']}")
            x0_used += cell_len(t_clipped)
        rem_l = max(0, left_budget - x0_used)
        if rem_l >= cell_len(mode_tok):
            line0.append(mode_tok, style=mode_st)
            x0_used += cell_len(mode_tok)
        elif rem_l >= 4:
            m_clipped = _clip_cells(mode_tok, rem_l)
            line0.append(m_clipped, style=mode_st)
            x0_used += cell_len(m_clipped)

        path_budget = max(0, left_budget - x0_used - 1)
        if path_budget >= 6 and (left_root or right_root):
            full_pair = f"  {left_root}  ⇄  {right_root}"
            if cell_len(full_pair) <= path_budget:
                path_txt = full_pair
            else:
                # Preserve distinctive tail names on both sides
                arrow = " ⇄ "
                inner_budget = max(2, path_budget - 2 - cell_len(arrow))
                half_l = inner_budget // 2
                half_r = inner_budget - half_l
                l_tail = _tail_clip_cells(left_root, half_l)
                r_tail = _tail_clip_cells(right_root, half_r)
                path_txt = _clip_cells(f"  {l_tail}{arrow}{r_tail}", path_budget)
            line0.append(path_txt, style=f"bold {pal['ink']} {bg}")
            x0_used += cell_len(path_txt)

        if right_w <= w:
            pad0 = max(0, w - x0_used - right_w)
            if pad0:
                line0.append(" " * pad0, style=bg)
                x0_used += pad0
            exp_x0 = x0_used
            exp_st = f"{pal['dim']} on {pal['panel']}" if busy else f"bold {pal['ground']} on {pal['source']}"
            line0.append(exp_txt, style=exp_st)
            x0_used += exp_w
            spans.append((0, exp_x0, x0_used, "export", ""))
            if sep_r:
                line0.append(" ", style=bg)
                x0_used += 1
            cls_x0 = x0_used
            line0.append(cls_txt, style=f"{pal['ink']} on {pal['panel']}")
            x0_used += cls_w
            spans.append((0, cls_x0, x0_used, "close", ""))
        else:
            line0 = _safe_line_text(line0, w)
        line0 = _safe_line_text(line0, w)

        # --- Line 1: Sparse-safe clickable Filter Chips + Query + Subtitle ---
        c_all = int(counts.get("all", 0) or 0)
        c_diff = int(counts.get("diff", 0) or 0)
        c_left = int(counts.get("left_only", 0) or 0)
        c_right = int(counts.get("right_only", 0) or 0)
        c_same = int(counts.get("same", 0) or 0)
        if "link" in counts or "error" in counts:
            c_link_err = int(counts.get("link", 0) or 0) + int(counts.get("error", 0) or 0)
        else:
            c_link_err = int(counts.get("link_error", 0) or 0)

        chip_defs: tuple[tuple[str, str, str, str, str], ...] = (
            ("all", f" 1 All {c_all} ", f" 1:{c_all} ", str(pal["accent"]), str(pal["dim"])),
            ("diff", f" 2 Diff {c_diff} ", f" 2:{c_diff} ", str(pal["warn"]), str(pal["warn"])),
            ("left_only", f" 3 Left {c_left} ", f" 3:{c_left} ", str(pal["source"]), str(pal["source"])),
            ("right_only", f" 4 Right {c_right} ", f" 4:{c_right} ", str(pal["ready"]), str(pal["ready"])),
            ("same", f" 5 Same {c_same} ", f" 5:{c_same} ", str(pal["dim"]), str(pal["dim"])),
            (
                "link_error",
                f" 6 Err {c_link_err} ",
                f" 6:{c_link_err} ",
                str(pal["alert"]),
                str(pal["alert"]) if c_link_err > 0 else str(pal["dim"]),
            ),
        )
        full_chips_w = sum(cell_len(d[1]) for d in chip_defs)
        use_prefix = w >= (full_chips_w + 18)
        use_compact = w < full_chips_w

        line1 = Text(no_wrap=True, overflow="crop")
        x1_used = 0
        if use_prefix:
            pref = " FILTER "
            line1.append(pref, style=f"bold {pal['dim']} {panel_bg}")
            x1_used += cell_len(pref)

        for kind, full_lbl, compact_lbl, active_bg, idle_fg in chip_defs:
            lbl = compact_lbl if use_compact else full_lbl
            cw = cell_len(lbl)
            if x1_used + cw > w:
                break
            if active_filter == kind:
                st = f"bold {pal['ground']} on {active_bg}"
            else:
                st = f"{idle_fg} {panel_bg}"
            cx0 = x1_used
            line1.append(lbl, style=st)
            x1_used += cw
            spans.append((1, cx0, x1_used, "filter", kind))

        if filter_query and (w - x1_used) >= 6:
            q_max = min(24, w - x1_used - 1)
            q_tok = _clip_cells(f" /{filter_query} ", q_max)
            if q_tok and x1_used + cell_len(q_tok) <= w:
                line1.append(q_tok, style=f"bold {pal['accent']} on {pal['selected']}")
                x1_used += cell_len(q_tok)

        rem1 = max(0, w - x1_used)
        if subtitle and rem1 >= 5:
            sub_txt = _clip_cells(subtitle + " ", rem1 - 1)
            pad1 = max(1, rem1 - cell_len(sub_txt))
            line1.append(" " * pad1, style=panel_bg)
            line1.append(sub_txt, style=f"{pal['source']} {panel_bg}")
        elif rem1 > 0:
            line1.append(" " * rem1, style=panel_bg)
        line1 = _safe_line_text(line1, w)

        total_items = c_diff + c_left + c_right + c_same + c_link_err
        out = Text(no_wrap=True, overflow="crop")
        out.append_text(line0)
        out.append("\n")
        out.append_text(line1)
        if total_items > 0 and w >= 40:
            line2 = build_diff_composition_line(counts, w, pal)
            out.append("\n")
            out.append_text(line2)
            self.styles.height = 3
        else:
            self.styles.height = 2
        return (out, spans)

    def _build_file_header(
        self,
        w: int,
    ) -> tuple[Text, list[tuple[int, int, int, str, str]]]:
        pal = _get_pal(self)
        args = self._last_args
        rel_label = _clean(args.get("rel_label", "")) or "file"
        hunk_pos = _clean(args.get("hunk_pos", ""))
        view_mode = str(args.get("view_mode", "split"))
        ignore_ws = bool(args.get("ignore_ws", False))
        ignore_case = bool(args.get("ignore_case", False))
        ignore_eol = bool(args.get("ignore_eol", False))
        is_direct = bool(args.get("is_direct", False))
        hex_info = _clean(args.get("hex_info", ""))

        spans: list[tuple[int, int, int, str, str]] = []
        bg = f"on {pal['elevated']}"
        panel_bg = f"on {pal['panel']}"

        # --- Line 0: Mode Pill + File Label + Hunk Pill + [E Export] [Esc Folder|Close] ---
        line0 = Text(no_wrap=True, overflow="crop")
        if w >= 52:
            exp_txt = " E Export "
            cls_txt = " Esc Close " if is_direct else " Esc Folder "
        elif w >= 32:
            exp_txt = " E Exp "
            cls_txt = " Esc "
        else:
            exp_txt = " E "
            cls_txt = " X "
        exp_w = cell_len(exp_txt)
        cls_w = cell_len(cls_txt)
        sep_r = 1 if w >= (exp_w + cls_w + 1) else 0
        right_w = exp_w + sep_r + cls_w

        is_hex = view_mode == "hex"
        badge_txt = " HEX DIFF " if is_hex else " FILE DIFF "
        badge_st = f"bold {pal['ground']} on {pal['warn']}" if is_hex else f"bold {pal['ground']} on {pal['accent']}"

        left_budget = max(0, w - right_w)
        x0_used = 0
        if left_budget > 0:
            b_clipped = _clip_cells(badge_txt, left_budget)
            line0.append(b_clipped, style=badge_st)
            x0_used += cell_len(b_clipped)

        hunk_tok = f" {hunk_pos} " if hunk_pos else ""
        hunk_w = cell_len(hunk_tok)
        reserve_hunk = hunk_w if (hunk_tok and left_budget - x0_used >= hunk_w + 8) else 0
        lbl_budget = max(0, left_budget - x0_used - reserve_hunk - 1)
        if lbl_budget >= 4:
            lbl_tok = _clip_cells(f" {rel_label} ", lbl_budget)
            line0.append(lbl_tok, style=f"bold {pal['ink']} {bg}")
            x0_used += cell_len(lbl_tok)

        if reserve_hunk > 0 and x0_used + hunk_w <= left_budget:
            line0.append(hunk_tok, style=f"bold {pal['ground']} on {pal['warn']}")
            x0_used += hunk_w

        if right_w <= w:
            pad0 = max(0, w - x0_used - right_w)
            if pad0:
                line0.append(" " * pad0, style=bg)
                x0_used += pad0
            exp_x0 = x0_used
            line0.append(exp_txt, style=f"bold {pal['ground']} on {pal['source']}")
            x0_used += exp_w
            spans.append((0, exp_x0, x0_used, "export", ""))
            if sep_r:
                line0.append(" ", style=bg)
                x0_used += 1
            cls_x0 = x0_used
            line0.append(cls_txt, style=f"{pal['ink']} on {pal['panel']}")
            x0_used += cls_w
            spans.append((0, cls_x0, x0_used, "close", ""))
        line0 = _safe_line_text(line0, w)

        # --- Line 1: View Mode + Diff Options + Optional Hex Window Telemetry ---
        line1 = Text(no_wrap=True, overflow="crop")
        x1_used = 0
        if is_hex:
            pills: list[tuple[str, str]] = [
                (" VIEW ", f"bold {pal['dim']} {panel_bg}"),
                (" h Hex ", f"bold {pal['ground']} on {pal['warn']}"),
                (" PgUp/PgDn 64KB ", f"{pal['source']} {panel_bg}"),
                (" ]/[ Diff ", f"{pal['ink']} {panel_bg}"),
            ]
        else:
            u_lbl = " u Unified " if view_mode == "unified" else " u Split "
            pills = [
                (" VIEW ", f"bold {pal['dim']} {panel_bg}"),
                (u_lbl, f"bold {pal['ground']} on {pal['accent']}"),
                (" h Hex ", f"{pal['dim']} {panel_bg}"),
                (
                    f" w WS:{'on' if ignore_ws else 'off'} ",
                    f"bold {pal['ground']} on {pal['source']}" if ignore_ws else f"{pal['dim']} {panel_bg}",
                ),
                (
                    f" i Case:{'on' if ignore_case else 'off'} ",
                    f"bold {pal['ground']} on {pal['source']}" if ignore_case else f"{pal['dim']} {panel_bg}",
                ),
                (
                    f" l EOL:{'on' if ignore_eol else 'off'} ",
                    f"bold {pal['ground']} on {pal['source']}" if ignore_eol else f"{pal['dim']} {panel_bg}",
                ),
            ]
        for txt, st in pills:
            tw = cell_len(txt)
            if x1_used + tw > w:
                break
            line1.append(txt, style=st)
            x1_used += tw

        rem1 = max(0, w - x1_used)
        if hex_info and rem1 >= 5:
            info_txt = _clip_cells(hex_info + " ", rem1 - 1)
            pad1 = max(1, rem1 - cell_len(info_txt))
            line1.append(" " * pad1, style=panel_bg)
            line1.append(info_txt, style=f"{pal['source']} {panel_bg}")
        elif rem1 > 0:
            line1.append(" " * rem1, style=panel_bg)
        line1 = _safe_line_text(line1, w)

        out = Text(no_wrap=True, overflow="crop")
        out.append_text(line0)
        out.append("\n")
        out.append_text(line1)
        self.styles.height = 2
        return (out, spans)


# ---------------------------------------------------------------------------
# CompareFolderTable
# ---------------------------------------------------------------------------


class CompareFolderTable(Static):
    """Option A symmetric ``Left | Status | Right`` folder comparison table."""

    DEFAULT_CSS = "CompareFolderTable { width: 1fr; height: 1fr; }"
    can_focus = True
    BINDINGS = [
        Binding("up", "cursor_up", "Up", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("down", "cursor_down", "Down", show=False),
        Binding("j", "cursor_down", "Down", show=False),
        Binding("pageup", "page_up", "Page Up", show=False),
        Binding("pagedown", "page_down", "Page Down", show=False),
        Binding("home", "first_row", "Top", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("end", "last_row", "Bottom", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("enter", "activate_row", "Open Diff", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.rows: tuple[FolderCompareRow, ...] = ()
        self.cursor: int = 0
        self._row_scroll_y: int = 0
        self.left_label: str = ""
        self.right_label: str = ""
        self.status_notice: str = ""
        self.zoomed: bool = False

    @property
    def scroll_y(self) -> int:
        return self._row_scroll_y

    @scroll_y.setter
    def scroll_y(self, value: int) -> None:
        self._row_scroll_y = max(0, int(value))

    @property
    def scroll_offset(self) -> Offset:
        return Offset(0, 0)

    def validate_scroll_y(self, value: float) -> int:
        return max(0, int(value))

    def _visible_rows(self) -> int:
        h = _widget_height(self, default=24, minimum=5)
        return max(1, h - 4)

    def _clamp_bounds(self) -> None:
        n = len(self.rows)
        if n <= 0:
            self.cursor = 0
            self.scroll_y = 0
            return
        self.cursor = max(0, min(self.cursor, n - 1))
        vis = self._visible_rows()
        max_scroll = max(0, n - vis)
        self.scroll_y = max(0, min(self.scroll_y, max_scroll))

    def _sync_scroll(self) -> None:
        n = len(self.rows)
        if n <= 0:
            self.cursor = 0
            self.scroll_y = 0
            return
        self.cursor = max(0, min(self.cursor, n - 1))
        vis = self._visible_rows()
        max_scroll = max(0, n - vis)
        if self.cursor < self.scroll_y:
            self.scroll_y = self.cursor
        elif self.cursor >= self.scroll_y + vis:
            self.scroll_y = self.cursor - vis + 1
        self.scroll_y = max(0, min(self.scroll_y, max_scroll))

    def set_rows(
        self,
        rows: Sequence[FolderCompareRow],
        *,
        left_label: str = "",
        right_label: str = "",
        preserve_rel: str = "",
    ) -> None:
        """Replace displayed rows, optionally preserving selection on ``preserve_rel``."""
        self.rows = tuple(rows)
        if left_label:
            self.left_label = left_label
        if right_label:
            self.right_label = right_label
        if preserve_rel and self.rows:
            for idx, row in enumerate(self.rows):
                if row.rel_path == preserve_rel:
                    self.cursor = idx
                    break
        self._sync_scroll()
        if self.is_attached:
            self.refresh()

    def selected_row(self) -> FolderCompareRow | None:
        if not self.rows:
            return None
        idx = max(0, min(self.cursor, len(self.rows) - 1))
        return self.rows[idx]

    def move_cursor(self, delta: int) -> None:
        if not self.rows:
            self.cursor = 0
            self.scroll_y = 0
            return
        self.cursor = max(0, min(self.cursor + int(delta), len(self.rows) - 1))
        self._sync_scroll()
        if self.is_attached:
            self.refresh()

    def jump_first(self) -> None:
        self.cursor = 0
        self.scroll_y = 0
        if self.is_attached:
            self.refresh()

    def jump_last(self) -> None:
        if not self.rows:
            self.cursor = 0
            self.scroll_y = 0
        else:
            self.cursor = len(self.rows) - 1
            self._sync_scroll()
        if self.is_attached:
            self.refresh()

    def page_move(self, direction: int) -> None:
        if direction == 0:
            return
        step = max(1, self._visible_rows() - 1)
        self.move_cursor(step if direction > 0 else -step)

    def action_cursor_up(self) -> None:
        self.move_cursor(-1)

    def action_cursor_down(self) -> None:
        self.move_cursor(1)

    def action_page_up(self) -> None:
        self.page_move(-1)

    def action_page_down(self) -> None:
        self.page_move(1)

    def action_first_row(self) -> None:
        self.jump_first()

    def action_last_row(self) -> None:
        self.jump_last()

    def action_activate_row(self) -> None:
        row = self.selected_row()
        if row is not None:
            self.post_message(CompareRowActivated(row))

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self.move_cursor(-3)
        event.stop()

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self.move_cursor(3)
        event.stop()

    def on_click(self, event: events.Click) -> None:
        if getattr(event, "button", 1) != 1:
            return
        self.focus()
        if hasattr(event, "get_content_offset"):
            off = event.get_content_offset(self)
            if off is None:
                return
            cy = off.y
        else:
            cy = event.y
        vis = self._visible_rows()
        if 2 <= cy < 2 + vis:
            row_idx = self.scroll_y + (cy - 2)
            if 0 <= row_idx < len(self.rows):
                self.cursor = row_idx
                self._sync_scroll()
                if self.is_attached:
                    self.refresh()
                if getattr(event, "chain", 1) >= 2:
                    self.post_message(CompareRowActivated(self.rows[row_idx]))
        event.stop()

    def render(self) -> Text:
        pal = _get_pal(self)
        raw_w = _widget_width(self, default=120, minimum=1)
        h = _widget_height(self, default=24, minimum=5)
        col_w = max(40, raw_w)
        side_w, stat_w, name_w, size_w, mtime_w = compute_folder_columns(col_w)

        self._clamp_bounds()
        max_rows = max(1, h - 4)
        hdr_bg = f"on {pal['elevated']}"
        meta_bg = f"on {pal['panel']}"

        out = Text(no_wrap=True, overflow="crop")

        # --- Line 0: Column Header ---
        l_hdr_lbl = f"LEFT · {_clean(self.left_label)}" if self.left_label else "LEFT"
        r_hdr_lbl = f"RIGHT · {_clean(self.right_label)}" if self.right_label else "RIGHT"

        def _col_hdr(side_lbl: str) -> str:
            s = f"  {_pad_cells(side_lbl, name_w)}"
            if size_w:
                s += f" {_pad_cells('SIZE', size_w, align='right')}"
            if mtime_w:
                s += f" {_pad_cells('MODIFIED', mtime_w, align='right')}"
            return _pad_cells(s, side_w)

        hdr_line = Text(no_wrap=True, overflow="crop")
        if self.zoomed and side_w >= 14:
            hdr_line.append(" ZOOM ", style=f"bold {pal['ground']} on {pal['warn']}")
            l_zoom_hdr = _col_hdr(l_hdr_lbl)
            hdr_line.append(_pad_cells(l_zoom_hdr[6:] if len(l_zoom_hdr) > 6 else l_hdr_lbl, side_w - 6), style=f"bold {pal['source']} {hdr_bg}")
        else:
            hdr_line.append(_col_hdr(l_hdr_lbl), style=f"bold {pal['source']} {hdr_bg}")
        hdr_line.append(" │ ", style=f"{pal['track']} {hdr_bg}")
        hdr_line.append(_pad_cells("STATUS", stat_w), style=f"bold {pal['accent']} {hdr_bg}")
        hdr_line.append("│ ", style=f"{pal['track']} {hdr_bg}")
        hdr_line.append(_col_hdr(r_hdr_lbl), style=f"bold {pal['ready']} {hdr_bg}")
        rem = max(0, col_w - (side_w * 2 + stat_w + 5))
        if rem:
            hdr_line.append(" " * rem, style=hdr_bg)
        out.append_text(_safe_line_text(hdr_line, raw_w))
        out.append("\n")

        # --- Line 1: Top Divider ---
        out.append("─" * raw_w + "\n", style=str(pal["track"]))

        # --- Body Rows (exact max_rows lines) ---
        visible_slice = self.rows[self.scroll_y : self.scroll_y + max_rows]
        emitted = 0
        if not visible_slice:
            empty_msg = _clean(self.status_notice) or "No items match the current filter."
            out.append(_clip_cells(f"  {empty_msg}", raw_w) + "\n", style=str(pal["dim"]))
            emitted = 1
        else:
            for rel_i, row in enumerate(visible_slice):
                abs_i = self.scroll_y + rel_i
                is_sel = abs_i == self.cursor
                row_line = self._render_folder_row(
                    row,
                    is_sel=is_sel,
                    pal=pal,
                    meta_bg=meta_bg,
                    side_w=side_w,
                    stat_w=stat_w,
                    name_w=name_w,
                    size_w=size_w,
                    mtime_w=mtime_w,
                    col_w=col_w,
                )
                out.append_text(_safe_line_text(row_line, raw_w))
                out.append("\n")
                emitted += 1

        while emitted < max_rows:
            out.append("\n")
            emitted += 1

        # --- Bottom Divider ---
        out.append("─" * raw_w + "\n", style=str(pal["track"]))

        # --- Bottom 1-line Telemetry Strip ---
        if self.status_notice:
            foot = f" {_clean(self.status_notice)}"
            foot_st = str(pal["warn"])
        else:
            cur = self.selected_row()
            if cur is not None:
                rel_clean = _clean(cur.rel_path)
                phase_clean = _clean(cur.phase)
                err_clean = _clean(cur.error)
                parts = [f"{self.cursor + 1}/{len(self.rows)}", rel_clean]
                if cur.status in {"diff_content", "diff_size"} and not cur.is_dir and not cur.is_link:
                    d_lbl, _d_sign = format_size_delta(cur.left_size, cur.right_size)
                    if d_lbl:
                        parts.append(f"Δ {d_lbl}")
                if phase_clean:
                    parts.append(f"tier={phase_clean}")
                if err_clean:
                    parts.append(f"err={err_clean}")
                parts.append("Alt+Z/Esc=Unzoom" if self.zoomed else "Enter=Diff · > L->R · < R->L · Alt+Z Zoom · E Export")
                foot = " " + " · ".join(parts)
            else:
                foot = " 0 items · 1-6 Filter · / Search · m Mode · r Refresh · E Export"
            foot_st = str(pal["dim"])
        out.append(_clip_cells(foot, raw_w), style=foot_st)
        return out

    def _render_folder_row(
        self,
        row: FolderCompareRow,
        *,
        is_sel: bool,
        pal: dict[str, str],
        meta_bg: str,
        side_w: int,
        stat_w: int,
        name_w: int,
        size_w: int,
        mtime_w: int,
        col_w: int,
    ) -> Text:
        line = Text(no_wrap=True, overflow="crop")
        st_lbl, st_style = status_badge_spec(row.status, pal)

        has_left = (row.left_path is not None) or (row.left_size is not None) or (row.left_kind is not None)
        has_right = (row.right_path is not None) or (row.right_size is not None) or (row.right_kind is not None)

        rel_clean = _clean(row.rel_path)
        disp_name = f"{rel_clean}/" if (row.is_dir and rel_clean and not rel_clean.endswith("/")) else rel_clean
        l_name = disp_name if has_left else "—"
        r_name = disp_name if has_right else "—"

        def _fmt_side_size(present: bool, size: int | None, kind: str | None) -> str:
            if not present:
                return "—"
            if kind == "dir" or (row.is_dir and size is None):
                return "<DIR>"
            if kind == "link" or (row.is_link and size is None):
                return "<LINK>"
            if size is not None:
                return fmt_bytes(size)
            return "—"

        l_sz = _fmt_side_size(has_left, row.left_size, row.left_kind)
        r_sz = _fmt_side_size(has_right, row.right_size, row.right_kind)
        l_mt = format_compare_mtime(row.left_mtime) if has_left else "—"
        r_mt = format_compare_mtime(row.right_mtime) if has_right else "—"

        ptr = "▸ " if is_sel else "  "
        side_used = 2 + name_w + (1 + size_w if size_w else 0) + (1 + mtime_w if mtime_w else 0)

        delta_lbl = ""
        delta_sign = 0
        if (
            col_w >= 112
            and size_w > 0
            and name_w >= 20
            and row.status in {"diff_content", "diff_size"}
            and not row.is_dir
            and not row.is_link
        ):
            delta_lbl, delta_sign = format_size_delta(row.left_size, row.right_size)
            if delta_lbl and cell_len(delta_lbl) + 8 > name_w:
                delta_lbl = ""
                delta_sign = 0

        if is_sel:
            sel_bg = f"on {pal['selected']}"
            row_bg = f"bold {pal['ink']} {sel_bg}"
            l_txt = f"{ptr}{_pad_cells(l_name, name_w)}"
            if size_w:
                l_txt += f" {_pad_cells(l_sz, size_w, align='right')}"
            if mtime_w:
                l_txt += f" {_pad_cells(l_mt, mtime_w, align='right')}"
            line.append(_pad_cells(l_txt, side_w), style=f"bold {pal['accent']} {sel_bg}")
            line.append(" │ ", style=row_bg)
            line.append(_pad_cells(st_lbl, stat_w), style=f"{st_style} {sel_bg}")
            line.append("│ ", style=row_bg)
            if delta_lbl:
                d_w = cell_len(delta_lbl)
                r_name_budget = max(4, name_w - d_w - 1)
                r_clip = _clip_cells(r_name, r_name_budget)
                gap_n = max(1, name_w - cell_len(r_clip) - d_w)
                d_col = pal["ready"] if delta_sign > 0 else (pal["alert"] if delta_sign < 0 else pal["dim"])
                line.append(f"  {r_clip}{' ' * gap_n}", style=row_bg)
                line.append(delta_lbl, style=f"bold {d_col} {sel_bg}")
                r_tail = ""
                if size_w:
                    r_tail += f" {_pad_cells(r_sz, size_w, align='right')}"
                if mtime_w:
                    r_tail += f" {_pad_cells(r_mt, mtime_w, align='right')}"
                if side_used < side_w:
                    r_tail += " " * (side_w - side_used)
                line.append(r_tail, style=row_bg)
            else:
                r_txt = f"  {_pad_cells(r_name, name_w)}"
                if size_w:
                    r_txt += f" {_pad_cells(r_sz, size_w, align='right')}"
                if mtime_w:
                    r_txt += f" {_pad_cells(r_mt, mtime_w, align='right')}"
                line.append(_pad_cells(r_txt, side_w), style=row_bg)
            rem = max(0, col_w - (side_w * 2 + stat_w + 5))
            if rem:
                line.append(" " * rem, style=sel_bg)
        else:
            l_fg = pal["dim"] if not has_left else (pal["source"] if row.status == "left_only" else pal["ink"])
            r_fg = pal["dim"] if not has_right else (pal["ready"] if row.status == "right_only" else pal["ink"])

            line.append(ptr + _pad_cells(l_name, name_w), style=str(l_fg))
            if size_w:
                line.append(" " + _pad_cells(l_sz, size_w, align="right"), style=f"{pal['ink'] if has_left else pal['dim']} {meta_bg}")
            if mtime_w:
                line.append(" " + _pad_cells(l_mt, mtime_w, align="right"), style=f"{pal['dim']} {meta_bg}")
            if side_used < side_w:
                line.append(" " * (side_w - side_used), style=meta_bg if size_w else "")

            line.append(" │ ", style=str(pal["track"]))
            line.append(_pad_cells(st_lbl, stat_w), style=st_style)
            line.append("│ ", style=str(pal["track"]))

            if delta_lbl:
                d_w = cell_len(delta_lbl)
                r_name_budget = max(4, name_w - d_w - 1)
                r_clip = _clip_cells(r_name, r_name_budget)
                gap_n = max(1, name_w - cell_len(r_clip) - d_w)
                d_col = pal["ready"] if delta_sign > 0 else (pal["alert"] if delta_sign < 0 else pal["dim"])
                line.append(f"  {r_clip}{' ' * gap_n}", style=str(r_fg))
                line.append(delta_lbl, style=f"bold {d_col}" if delta_sign != 0 else str(d_col))
            else:
                line.append("  " + _pad_cells(r_name, name_w), style=str(r_fg))
            if size_w:
                line.append(" " + _pad_cells(r_sz, size_w, align="right"), style=f"{pal['ink'] if has_right else pal['dim']} {meta_bg}")
            if mtime_w:
                line.append(" " + _pad_cells(r_mt, mtime_w, align="right"), style=f"{pal['dim']} {meta_bg}")
            if side_used < side_w:
                line.append(" " * (side_w - side_used), style=meta_bg if size_w else "")

        return line


# ---------------------------------------------------------------------------
# CompareFileDiffView
# ---------------------------------------------------------------------------


def _build_unified_index(
    result: FileDiffResult | None,
) -> tuple[tuple[str, ...], tuple[int, ...], tuple[tuple[int, int], ...]]:
    """Precompute unified diff lines and exact per-row/per-hunk index maps once (F-3)."""
    if result is None or result.status != "ok" or not result.hunks:
        return ((), (), ())

    unified_lines = format_unified_diff(result)
    if not unified_lines:
        return ((), (), ())

    ctx = result.context_lines
    groups: list[list[FileDiffHunk]] = []
    for hunk in result.hunks:
        if not groups:
            groups.append([hunk])
        else:
            prev = groups[-1][-1]
            if hunk.row_start - prev.row_end <= 2 * ctx:
                groups[-1].append(hunk)
            else:
                groups.append([hunk])

    left_last = result.left_line_count
    right_last = result.right_line_count
    left_no_nl = (not result.left_has_trailing_newline) and (left_last > 0)
    right_no_nl = (not result.right_has_trailing_newline) and (right_last > 0)
    total_rows = len(result.lines)

    # Lines 0 and 1 are "---" and "+++" headers
    row_hunk_ids: list[int] = [0, 0]
    hunk_starts: list[tuple[int, int]] = []
    seen_hunks: set[int] = set()

    for grp in groups:
        first_hunk = grp[0]
        last_hunk = grp[-1]
        win_start = max(0, first_hunk.row_start - ctx)
        win_end = min(total_rows, last_hunk.row_end + ctx)
        win_rows = result.lines[win_start:win_end]

        # "@@ -l,c +r,c @@" header line
        row_hunk_ids.append(first_hunk.hunk_id)

        idx = 0
        n_win = len(win_rows)
        while idx < n_win:
            row = win_rows[idx]
            if row.kind == "equal":
                is_l_eof_no_nl = left_no_nl and row.left_lineno == left_last
                is_r_eof_no_nl = right_no_nl and row.right_lineno == right_last
                if is_l_eof_no_nl and is_r_eof_no_nl:
                    row_hunk_ids.extend((0, 0))
                elif is_l_eof_no_nl != is_r_eof_no_nl:
                    row_hunk_ids.append(0)
                    if is_l_eof_no_nl:
                        row_hunk_ids.append(0)
                    row_hunk_ids.append(0)
                    if is_r_eof_no_nl:
                        row_hunk_ids.append(0)
                else:
                    row_hunk_ids.append(0)
                idx += 1
                continue

            del_rows: list[FileDiffLine] = []
            add_rows: list[FileDiffLine] = []
            run_hunk_id = row.hunk_id
            while idx < n_win and win_rows[idx].kind != "equal":
                cur = win_rows[idx]
                if run_hunk_id <= 0 and cur.hunk_id > 0:
                    run_hunk_id = cur.hunk_id
                if cur.left_lineno is not None:
                    del_rows.append(cur)
                if cur.right_lineno is not None:
                    add_rows.append(cur)
                idx += 1

            run_start_u = len(row_hunk_ids)
            if run_hunk_id > 0 and run_hunk_id not in seen_hunks:
                hunk_starts.append((run_hunk_id, run_start_u))
                seen_hunks.add(run_hunk_id)

            for d_row in del_rows:
                row_hunk_ids.append(run_hunk_id)
                if left_no_nl and d_row.left_lineno == left_last:
                    row_hunk_ids.append(run_hunk_id)

            for a_row in add_rows:
                row_hunk_ids.append(run_hunk_id)
                if right_no_nl and a_row.right_lineno == right_last:
                    row_hunk_ids.append(run_hunk_id)

    # Defensive length alignment (exact by construction with format_unified_diff)
    n_uni = len(unified_lines)
    if len(row_hunk_ids) < n_uni:
        row_hunk_ids.extend([0] * (n_uni - len(row_hunk_ids)))
    elif len(row_hunk_ids) > n_uni:
        del row_hunk_ids[n_uni:]

    return (unified_lines, tuple(row_hunk_ids), tuple(hunk_starts))


class CompareFileDiffView(Static):
    """Option A full-width Side-by-Side, Unified, and 64 KB Binary Hex Diff viewer."""

    DEFAULT_CSS = "CompareFileDiffView { width: 1fr; height: 1fr; }"
    can_focus = True
    BINDINGS = [
        Binding("up", "scroll_up", "Up", show=False),
        Binding("k", "scroll_up", "Up", show=False),
        Binding("down", "scroll_down", "Down", show=False),
        Binding("j", "scroll_down", "Down", show=False),
        Binding("home", "jump_top", "Top", show=False),
        Binding("g", "jump_top", "Top", show=False),
        Binding("end", "jump_bottom", "Bottom", show=False),
        Binding("G", "jump_bottom", "Bottom", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.view_mode: str = "split"
        self.diff_result: FileDiffResult | None = None
        self.hex_result: HexDiffResult | None = None
        self._row_scroll_y: int = 0
        self.cursor_row: int = 0
        self.left_label: str = ""
        self.right_label: str = ""
        self.zoomed: bool = False
        self._span_cache: dict[int, tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]] = {}
        self.last_span_computations: int = 0
        self._unified_lines: tuple[str, ...] = ()
        self._unified_row_hunk_ids: tuple[int, ...] = ()
        self._unified_hunk_starts: tuple[tuple[int, int], ...] = ()

    @property
    def scroll_y(self) -> int:
        return self._row_scroll_y

    @scroll_y.setter
    def scroll_y(self, value: int) -> None:
        self._row_scroll_y = max(0, int(value))

    @property
    def scroll_offset(self) -> Offset:
        return Offset(0, 0)

    def validate_scroll_y(self, value: float) -> int:
        return max(0, int(value))

    def visible_row_count(self) -> int:
        """Return exact body row budget ``max(4, h - 4)``."""
        h = _widget_height(self, default=24, minimum=4)
        return max(4, h - 4)

    def _active_row_count(self) -> int:
        if self.view_mode == "hex":
            if self.hex_result is None or self.hex_result.status not in {"ok", "identical_window"}:
                return 0
            return len(self.hex_result.rows)
        if self.view_mode == "unified":
            return len(self._unified_lines)
        if self.diff_result is None or self.diff_result.status not in {"ok", "identical"}:
            return 0
        return len(self.diff_result.lines)

    def _clamp_bounds(self) -> None:
        total = self._active_row_count()
        if total <= 0:
            self.cursor_row = 0
            self.scroll_y = 0
            return
        self.cursor_row = max(0, min(self.cursor_row, total - 1))
        vis = self.visible_row_count()
        max_scroll = max(0, total - vis)
        self.scroll_y = max(0, min(self.scroll_y, max_scroll))

    def _clamp_position(self) -> None:
        total = self._active_row_count()
        if total <= 0:
            self.cursor_row = 0
            self.scroll_y = 0
            return
        self.cursor_row = max(0, min(self.cursor_row, total - 1))
        vis = self.visible_row_count()
        max_scroll = max(0, total - vis)
        if self.cursor_row < self.scroll_y:
            self.scroll_y = self.cursor_row
        elif self.cursor_row >= self.scroll_y + vis:
            self.scroll_y = self.cursor_row - vis + 1
        self.scroll_y = max(0, min(self.scroll_y, max_scroll))

    def set_file_diff(
        self,
        result: FileDiffResult | None,
        *,
        left_label: str = "",
        right_label: str = "",
        reset_scroll: bool = True,
    ) -> None:
        """Bind a new text diff result, reset span cache, and precompute unified tables."""
        self.diff_result = result
        if left_label:
            self.left_label = left_label
        if right_label:
            self.right_label = right_label
        self._span_cache.clear()
        self.last_span_computations = 0
        self._unified_lines, self._unified_row_hunk_ids, self._unified_hunk_starts = _build_unified_index(result)
        if reset_scroll:
            self.cursor_row = 0
            self.scroll_y = 0
        self._clamp_position()
        if self.is_attached:
            self.refresh()

    def set_hex_diff(
        self,
        result: HexDiffResult | None,
        *,
        left_label: str = "",
        right_label: str = "",
    ) -> None:
        """Bind a 64 KB binary Hex Diff window result and reset cursor/scroll."""
        self.hex_result = result
        if left_label:
            self.left_label = left_label
        if right_label:
            self.right_label = right_label
        self.scroll_y = 0
        self.cursor_row = 0
        self._clamp_position()
        if self.is_attached:
            self.refresh()

    def set_view_mode(self, mode: str) -> None:
        """Switch between ``split``, ``unified``, and ``hex`` preserving active hunk when possible."""
        if mode not in _VALID_VIEW_MODES:
            return
        if mode == self.view_mode:
            self._clamp_position()
            return
        prev_mode = self.view_mode
        prev_hunk = self.current_hunk_id()
        self.view_mode = mode

        if prev_mode == "split" and mode == "unified":
            target_u = 0
            if prev_hunk is not None:
                for hid, u_idx in self._unified_hunk_starts:
                    if hid == prev_hunk:
                        target_u = u_idx
                        break
            self.jump_to_row(target_u)
            return

        if prev_mode == "unified" and mode == "split":
            target_s = 0
            if prev_hunk is not None and self.diff_result is not None:
                for hunk in self.diff_result.hunks:
                    if hunk.hunk_id == prev_hunk:
                        target_s = hunk.row_start
                        break
            self.jump_to_row(target_s)
            return

        self.cursor_row = 0
        self.scroll_y = 0
        self._clamp_position()
        if self.is_attached:
            self.refresh()

    def current_hunk_id(self) -> int | None:
        """Return active 1-based hunk id in split/unified mode, or ``None`` in hex/zero-hunk."""
        if self.view_mode == "hex":
            return None
        if self.diff_result is None or self.diff_result.status != "ok" or not self.diff_result.hunks:
            return None
        if self.view_mode == "unified":
            if not self._unified_row_hunk_ids or not self._unified_hunk_starts:
                return None
            idx = max(0, min(self.cursor_row, len(self._unified_row_hunk_ids) - 1))
            hid = self._unified_row_hunk_ids[idx]
            if hid > 0:
                return hid
            for h_id, u_start in self._unified_hunk_starts:
                if u_start >= idx:
                    return h_id
            return self._unified_hunk_starts[-1][0]

        # Split mode
        lines = self.diff_result.lines
        if not lines:
            return None
        idx = max(0, min(self.cursor_row, len(lines) - 1))
        hid = lines[idx].hunk_id
        if hid > 0:
            return hid
        for hunk in self.diff_result.hunks:
            if hunk.row_start >= idx:
                return hunk.hunk_id
        return self.diff_result.hunks[-1].hunk_id

    def current_hex_row_offset(self) -> int:
        """Return byte offset of the selected hex row (or window start offset)."""
        if self.hex_result is None:
            return 0
        if self.view_mode == "hex" and self.hex_result.rows:
            idx = max(0, min(self.cursor_row, len(self.hex_result.rows) - 1))
            return self.hex_result.rows[idx].offset
        return self.hex_result.offset

    def step_active_hunk(self, direction: str) -> int | None:
        """Step to next or previous hunk start row in split or unified index space."""
        if direction not in {"next", "prev"} or self.view_mode == "hex":
            return None
        if self.diff_result is None or self.diff_result.status != "ok" or not self.diff_result.hunks:
            return None

        if self.view_mode == "unified":
            if not self._unified_hunk_starts:
                return None
            starts = sorted(u_idx for _, u_idx in self._unified_hunk_starts)
            if direction == "next":
                pos = bisect.bisect_right(starts, self.cursor_row)
                target = starts[pos] if pos < len(starts) else starts[0]
            else:
                pos = bisect.bisect_left(starts, self.cursor_row) - 1
                target = starts[pos] if pos >= 0 else starts[-1]
            self.jump_to_row(target)
            return target

        target = step_hunk_index(self.diff_result.hunks, self.cursor_row, direction)
        if target is not None:
            self.jump_to_row(target)
        return target

    def jump_to_row(self, row_idx: int) -> None:
        """Move ``cursor_row`` within the active view and keep it visible in ``scroll_y``."""
        total = self._active_row_count()
        if total <= 0:
            self.cursor_row = 0
            self.scroll_y = 0
            if self.is_attached:
                self.refresh()
            return

        clamped = max(0, min(int(row_idx), total - 1))
        self.cursor_row = clamped
        vis = self.visible_row_count()
        max_scroll = max(0, total - vis)

        if clamped < self.scroll_y:
            if self.scroll_y - clamped == 1:
                self.scroll_y = clamped
            else:
                self.scroll_y = max(0, clamped - min(3, vis // 4))
        elif clamped >= self.scroll_y + vis:
            if clamped == self.scroll_y + vis:
                self.scroll_y = clamped - vis + 1
            else:
                self.scroll_y = max(0, clamped - min(3, vis // 4))

        self.scroll_y = max(0, min(self.scroll_y, max_scroll))
        if clamped < self.scroll_y:
            self.scroll_y = clamped
        elif clamped >= self.scroll_y + vis:
            self.scroll_y = clamped - vis + 1

        if self.is_attached:
            self.refresh()

    def scroll_by(self, delta: int) -> None:
        """Scroll cursor and viewport by ``delta`` rows within the active view."""
        total = self._active_row_count()
        if total <= 0:
            self.cursor_row = 0
            self.scroll_y = 0
            if self.is_attached:
                self.refresh()
            return
        step = int(delta)
        if step == 0:
            return
        vis = self.visible_row_count()
        max_scroll = max(0, total - vis)
        self.cursor_row = max(0, min(self.cursor_row + step, total - 1))
        if abs(step) > 1:
            self.scroll_y = max(0, min(self.scroll_y + step, max_scroll))
        if self.cursor_row < self.scroll_y:
            self.scroll_y = self.cursor_row
        elif self.cursor_row >= self.scroll_y + vis:
            self.scroll_y = self.cursor_row - vis + 1
        self.scroll_y = max(0, min(self.scroll_y, max_scroll))
        if self.is_attached:
            self.refresh()

    def action_scroll_up(self) -> None:
        self.scroll_by(-1)

    def action_scroll_down(self) -> None:
        self.scroll_by(1)

    def action_jump_top(self) -> None:
        self.jump_to_row(0)

    def action_jump_bottom(self) -> None:
        total = self._active_row_count()
        self.jump_to_row(max(0, total - 1))

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self.scroll_by(-3)
        event.stop()

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self.scroll_by(3)
        event.stop()

    def on_click(self, event: events.Click) -> None:
        if getattr(event, "button", 1) != 1:
            return
        self.focus()
        if hasattr(event, "get_content_offset"):
            off = event.get_content_offset(self)
            if off is None:
                return
            cy = off.y
        else:
            cy = event.y
        vis = self.visible_row_count()
        total = self._active_row_count()
        if 2 <= cy < 2 + vis and total > 0:
            row_idx = self.scroll_y + (cy - 2)
            if 0 <= row_idx < total:
                self.cursor_row = row_idx
                self._clamp_position()
                if self.is_attached:
                    self.refresh()
        event.stop()

    def _get_intraline_spans(
        self,
        row_idx: int,
        left_clean: str,
        right_clean: str,
    ) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:
        """Lazily compute and cache bounded intra-line spans for a single visible row."""
        cached = self._span_cache.get(row_idx)
        if cached is not None:
            return cached
        if len(self._span_cache) >= MAX_SPAN_CACHE_ENTRIES:
            oldest_key = next(iter(self._span_cache))
            del self._span_cache[oldest_key]
        spans = compute_intraline_spans(left_clean, right_clean)
        self._span_cache[row_idx] = spans
        self.last_span_computations += 1
        return spans

    def render(self) -> Text:
        pal = _get_pal(self)
        dark = _is_dark_theme(self)
        w = _widget_width(self, default=120, minimum=1)
        max_rows = self.visible_row_count()

        if self.view_mode == "hex":
            return self._render_hex_mode(pal, w, max_rows)
        if self.view_mode == "unified":
            return self._render_unified_mode(pal, dark, w, max_rows)
        return self._render_split_mode(pal, dark, w, max_rows)

    def _render_notice_box(
        self,
        pal: dict[str, str],
        w: int,
        max_rows: int,
        header: str,
        message: str,
        footer: str,
        *,
        msg_style: str = "",
    ) -> Text:
        out = Text(no_wrap=True, overflow="crop")
        hdr_bg = f"on {pal['panel']}"
        out.append(_pad_cells(_clean(header), w), style=f"bold {pal['accent']} {hdr_bg}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))
        body_st = msg_style or str(pal["warn"])
        out.append(_clip_cells("  " + _clean(message), w) + "\n", style=body_st)
        for _ in range(max(0, max_rows - 1)):
            out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))
        out.append(_clip_cells(" " + _clean(footer), w), style=str(pal["dim"]))
        return out

    def _side_header_meta(self, label: str, path: str, size: int | None, enc: str, eol: str) -> str:
        base = _clean(label) or _clean(path) or "file"
        meta_parts: list[str] = []
        if size is not None:
            meta_parts.append(fmt_bytes(size))
        if enc:
            meta_parts.append(_clean(enc).upper())
        if eol and eol != "NONE":
            meta_parts.append(_clean(eol))
        if meta_parts:
            return f"{base} ({' · '.join(meta_parts)})"
        return base

    def _render_split_mode(
        self,
        pal: dict[str, str],
        dark: bool,
        w: int,
        max_rows: int,
    ) -> Text:
        res = self.diff_result
        if res is None:
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                "SIDE-BY-SIDE DIFF",
                "Loading file diff…",
                "Esc return",
                msg_style=str(pal["dim"]),
            )

        if res.status in {"binary", "oversized", "link", "error"}:
            msg_map = {
                "binary": "Binary file detected — press [h] to inspect in 64 KB Binary Hex Diff.",
                "oversized": "File exceeds text diff size cap — press [h] to inspect in 64 KB Binary Hex Diff.",
                "link": "Symbolic link refused — symlinks are never followed during diff.",
                "error": f"Unable to diff files: {_clean(res.error) or 'read error'}",
            }
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                f"FILE DIFF · {_clean(self.left_label or res.left_path)}",
                msg_map[res.status],
                "h Hex Diff · E Export · Esc return",
                msg_style=str(pal["alert"] if res.status in {"link", "error"} else pal["warn"]),
            )

        self._clamp_bounds()
        diff_bg = _diff_bg_tokens(pal, dark)
        hdr_bg = f"on {pal['panel']}"
        gutter_w = 5 if w >= 50 else 3
        side_w = max(8, (w - gutter_w) // 2)
        right_side_w = max(8, w - gutter_w - side_w)

        max_lineno = max(res.left_line_count, res.right_line_count, 1)
        lno_w = min(6, max(4, len(str(max_lineno))))
        if side_w < lno_w + 5:
            lno_w = max(2, side_w - 4)
        left_code_w = max(1, side_w - lno_w - 1)
        right_code_w = max(1, right_side_w - lno_w - 1)

        l_hdr = self._side_header_meta(self.left_label, res.left_path, res.left_size, res.left_encoding, res.left_eol)
        r_hdr = self._side_header_meta(self.right_label, res.right_path, res.right_size, res.right_encoding, res.right_eol)

        out = Text(no_wrap=True, overflow="crop")
        hdr_line = Text(no_wrap=True, overflow="crop")
        if self.zoomed and side_w >= 14:
            hdr_line.append(" ZOOM ", style=f"bold {pal['ground']} on {pal['warn']}")
            hdr_line.append(_pad_cells(f" LN  {l_hdr}", side_w - 6), style=f"bold {pal['source']} {hdr_bg}")
        else:
            hdr_line.append(_pad_cells(f"  LN  {l_hdr}", side_w), style=f"bold {pal['source']} {hdr_bg}")
        hdr_line.append("  Δ  " if gutter_w == 5 else " Δ ", style=f"bold {pal['accent']} {hdr_bg}")
        hdr_line.append(_pad_cells(f"  LN  {r_hdr}", right_side_w), style=f"bold {pal['ready']} {hdr_bg}")
        out.append_text(_safe_line_text(hdr_line, w))
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        lines = res.lines
        emitted = 0
        if not lines:
            msg = "✓ Files are identical (both files are empty)." if res.status == "identical" else "No diff lines."
            out.append(_clip_cells(f"  {msg}", w) + "\n", style=str(pal["ready"] if res.status == "identical" else pal["dim"]))
            emitted = 1
        else:
            start = self.scroll_y
            end = min(len(lines), start + max_rows)
            for row_idx in range(start, end):
                dl = lines[row_idx]
                is_cur = row_idx == self.cursor_row
                lno = str(dl.left_lineno)[-lno_w:].rjust(lno_w) if dl.left_lineno is not None else (" " * lno_w)
                rno = str(dl.right_lineno)[-lno_w:].rjust(lno_w) if dl.right_lineno is not None else (" " * lno_w)

                l_clean = _clean_code_line(dl.left_text)
                r_clean = _clean_code_line(dl.right_text)
                l_spans: tuple[tuple[int, int], ...] = ()
                r_spans: tuple[tuple[int, int], ...] = ()

                if dl.kind == "equal":
                    l_base = f"{pal['ink']} on {pal['selected']}" if is_cur else str(pal["dim"])
                    r_base = l_base
                    l_hi, r_hi = l_base, r_base
                    g_sym = "▸" if is_cur else "│"
                    g_txt = f"  {g_sym}  " if gutter_w == 5 else f" {g_sym} "
                    g_st = f"bold {pal['accent']} on {pal['selected']}" if is_cur else str(pal["track"])
                elif dl.kind == "replace":
                    l_spans, r_spans = self._get_intraline_spans(row_idx, l_clean, r_clean)
                    l_base = f"{pal['ink']} on {diff_bg['del_bg']}"
                    r_base = f"{pal['ink']} on {diff_bg['ins_bg']}"
                    l_hi = diff_bg["del_hi"]
                    r_hi = diff_bg["ins_hi"]
                    g_txt = ("▸ ~  " if is_cur else "  ~  ") if gutter_w == 5 else ("▸~" if is_cur else " ~ ")
                    if len(g_txt) < gutter_w:
                        g_txt = g_txt.ljust(gutter_w)
                    g_st = f"bold {pal['accent']} on {pal['selected']}" if is_cur else f"bold {pal['warn']} on {pal['selected']}"
                elif dl.kind == "insert":
                    l_base = f"{pal['dim']} on {pal['panel']}"
                    r_base = f"{pal['ink']} on {diff_bg['ins_bg']}"
                    l_hi = l_base
                    r_hi = diff_bg["ins_only_hi"]
                    g_txt = ("▸ +  " if is_cur else "  +  ") if gutter_w == 5 else ("▸+" if is_cur else " + ")
                    if len(g_txt) < gutter_w:
                        g_txt = g_txt.ljust(gutter_w)
                    g_st = f"bold {pal['accent']} on {pal['selected']}" if is_cur else f"bold {pal['ready']} on {diff_bg['ins_bg']}"
                else:  # delete
                    l_base = f"{pal['ink']} on {diff_bg['del_bg']}"
                    r_base = f"{pal['dim']} on {pal['panel']}"
                    l_hi = diff_bg["del_only_hi"]
                    r_hi = r_base
                    g_txt = ("▸ -  " if is_cur else "  -  ") if gutter_w == 5 else ("▸-" if is_cur else " - ")
                    if len(g_txt) < gutter_w:
                        g_txt = g_txt.ljust(gutter_w)
                    g_st = f"bold {pal['accent']} on {pal['selected']}" if is_cur else f"bold {pal['alert']} on {diff_bg['del_bg']}"

                lno_st = f"bold {pal['accent']} on {pal['selected']}" if is_cur else f"{pal['dim']} on {pal['panel']}"
                row_txt = Text(no_wrap=True, overflow="crop")
                row_txt.append(f"{lno} ", style=lno_st)
                _append_code_spans(row_txt, l_clean, left_code_w, l_spans, l_base, l_hi)
                row_txt.append(g_txt, style=g_st)
                row_txt.append(f"{rno} ", style=lno_st)
                _append_code_spans(row_txt, r_clean, right_code_w, r_spans, r_base, r_hi)
                out.append_text(_safe_line_text(row_txt, w))
                out.append("\n")
                emitted += 1

        while emitted < max_rows:
            out.append("\n")
            emitted += 1

        out.append("─" * w + "\n", style=str(pal["track"]))
        if res.status == "identical":
            foot = (
                f" ✓ Files are identical ({len(lines)} lines · 0 hunks · {res.elapsed_s * 1000:.1f} ms) · "
                f"u Unified · h Hex · Esc return"
            )
            foot_st = str(pal["ready"])
        else:
            cur_h = self.current_hunk_id()
            h_str = f"hunk {cur_h}/{len(res.hunks)}" if cur_h is not None else "0 hunks"
            foot = (
                f" Split diff: {res.elapsed_s * 1000:.1f} ms · row {self.cursor_row + 1}/{max(1, len(lines))} · "
                f"{h_str} (+{res.added_lines} -{res.deleted_lines} ~{res.replaced_lines}) · "
                f"]/[ Hunk · > L->R · < R->L · u Unified · h Hex"
            )
            foot_st = str(pal["source"])
        out.append(_clip_cells(foot, w), style=foot_st)
        return out

    def _render_unified_mode(
        self,
        pal: dict[str, str],
        dark: bool,
        w: int,
        max_rows: int,
    ) -> Text:
        res = self.diff_result
        if res is None:
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                "UNIFIED DIFF",
                "Loading file diff…",
                "Esc return",
                msg_style=str(pal["dim"]),
            )
        if res.status == "identical" or not self._unified_lines:
            if res.status in {"binary", "oversized", "link", "error"}:
                return self._render_split_mode(pal, dark, w, max_rows)
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                f"UNIFIED DIFF · {_clean(self.left_label or res.left_path)}",
                "✓ Files are identical (0 unified diff hunks).",
                "u Split · h Hex · E Export · Esc return",
                msg_style=str(pal["ready"]),
            )

        self._clamp_bounds()
        diff_bg = _diff_bg_tokens(pal, dark)
        hdr_bg = f"on {pal['panel']}"
        hdr_txt = (
            f" UNIFIED DIFF · {_clean(self.left_label or res.left_path)} ⇄ "
            f"{_clean(self.right_label or res.right_path)} "
            f"(+{res.added_lines} -{res.deleted_lines} ~{res.replaced_lines} · {len(res.hunks)} hunks)"
        )

        out = Text(no_wrap=True, overflow="crop")
        if self.zoomed and w >= 14:
            u_hdr = Text(no_wrap=True, overflow="crop")
            u_hdr.append(" ZOOM ", style=f"bold {pal['ground']} on {pal['warn']}")
            u_hdr.append(_pad_cells(hdr_txt, w - 6), style=f"bold {pal['source']} {hdr_bg}")
            out.append_text(_safe_line_text(u_hdr, w))
        else:
            out.append(_pad_cells(hdr_txt, w), style=f"bold {pal['source']} {hdr_bg}")
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        u_lines = self._unified_lines
        start = self.scroll_y
        end = min(len(u_lines), start + max_rows)
        emitted = 0
        for u_idx in range(start, end):
            raw_line = u_lines[u_idx]
            clean_line = _clean_code_line(raw_line)
            is_cur = u_idx == self.cursor_row
            ptr = "▸ " if is_cur else "  "
            if raw_line.startswith("@@"):
                st = f"bold {pal['accent']} on {pal['selected'] if is_cur else pal['elevated']}"
            elif raw_line.startswith(("---", "+++")):
                st = f"bold {pal['source']} on {pal['selected'] if is_cur else pal['panel']}"
            elif raw_line.startswith("-"):
                st = f"bold {pal['alert']} on {pal['selected']}" if is_cur else f"{pal['alert']} on {diff_bg['del_bg']}"
            elif raw_line.startswith("+"):
                st = f"bold {pal['ready']} on {pal['selected']}" if is_cur else f"{pal['ready']} on {diff_bg['ins_bg']}"
            elif raw_line.startswith("\\"):
                st = f"italic {pal['dim']} on {pal['selected']}" if is_cur else f"italic {pal['dim']}"
            else:
                st = f"{pal['ink']} on {pal['selected']}" if is_cur else str(pal["dim"])
            out.append(_pad_cells(ptr + clean_line, w), style=st)
            out.append("\n")
            emitted += 1

        while emitted < max_rows:
            out.append("\n")
            emitted += 1

        out.append("─" * w + "\n", style=str(pal["track"]))
        cur_h = self.current_hunk_id()
        h_str = f"hunk {cur_h}/{len(res.hunks)}" if cur_h is not None else "0 hunks"
        foot = (
            f" Unified diff · row {self.cursor_row + 1}/{len(u_lines)} · {h_str} · "
            f"]/[ Hunk · > L->R · < R->L · u Split · h Hex"
        )
        out.append(_clip_cells(foot, w), style=str(pal["source"]))
        return out

    def _render_hex_mode(
        self,
        pal: dict[str, str],
        w: int,
        max_rows: int,
    ) -> Text:
        hx = self.hex_result
        if hx is None:
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                "HEX DIFF (64 KB WINDOWED)",
                "Loading 64 KB binary window…",
                "PgUp/PgDn 64KB · ]/[ Next/Prev Diff · h Text · Esc return",
                msg_style=str(pal["dim"]),
            )
        if hx.status in {"link", "error"}:
            msg = (
                "Symbolic link refused in Hex Diff — symlinks are never followed."
                if hx.status == "link"
                else f"Hex Diff error: {_clean(hx.error) or 'unable to read binary window'}"
            )
            return self._render_notice_box(
                pal,
                w,
                max_rows,
                f"HEX DIFF · {_clean(self.left_label or hx.left_path)}",
                msg,
                "h Text · E Export · Esc return",
                msg_style=str(pal["alert"]),
            )

        self._clamp_bounds()
        hdr_bg = f"on {pal['panel']}"
        l_lbl = _clean(self.left_label) or _clean(hx.left_path) or "LEFT"
        r_lbl = _clean(self.right_label) or _clean(hx.right_path) or "RIGHT"

        # Tiered zero-overflow Hex Diff layout (F-4)
        # Tier 1: w >= 146 -> spaced 16B hex + 16-char ASCII + │Δ│ (145 cells)
        # Tier 2: 110 <= w < 146 -> compact 32-char hex + 16-char ASCII + │Δ│ (110 cells)
        # Tier 3: 92 <= w < 110 -> 2-byte word-grouped hex, no ASCII (92 cells)
        # Tier 4: w < 92 -> compact 32-char hex, no ASCII (74 cells, clipped if w < 74)
        if w >= 146:
            tier = 1
        elif w >= 110:
            tier = 2
        elif w >= 92:
            tier = 3
        else:
            tier = 4

        out = Text(no_wrap=True, overflow="crop")
        hdr_line = Text(no_wrap=True, overflow="crop")
        if self.zoomed and w >= 20:
            hdr_line.append(" ZOOM ", style=f"bold {pal['ground']} on {pal['warn']}")
            hex_rem = max(1, w - 6)
            hex_lbl = f" HEX DIFF · {l_lbl} ⇄ {r_lbl} (Alt+Z/Esc unzoom)"
            hdr_line.append(_pad_cells(hex_lbl, hex_rem), style=f"bold {pal['source']} {hdr_bg}")
        elif tier == 1:
            hdr_line.append(" OFFSET   │ ", style=f"bold {pal['dim']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"LEFT · {l_lbl} (16B Hex + ASCII)", 64), style=f"bold {pal['source']} {hdr_bg}")
            hdr_line.append(" │Δ│ ", style=f"bold {pal['accent']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"RIGHT · {r_lbl} (16B Hex + ASCII)", 64), style=f"bold {pal['ready']} {hdr_bg}")
            if w > 145:
                hdr_line.append(" " * (w - 145), style=hdr_bg)
        elif tier == 2:
            hdr_line.append("OFFSET  │", style=f"bold {pal['dim']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"LEFT · {l_lbl} (Hex+ASCII)", 49), style=f"bold {pal['source']} {hdr_bg}")
            hdr_line.append("│Δ│", style=f"bold {pal['accent']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"RIGHT · {r_lbl} (Hex+ASCII)", 49), style=f"bold {pal['ready']} {hdr_bg}")
            if w > 110:
                hdr_line.append(" " * (w - 110), style=hdr_bg)
        elif tier == 3:
            hdr_line.append("OFFSET  │", style=f"bold {pal['dim']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"LEFT · {l_lbl} (Word Hex)", 39), style=f"bold {pal['source']} {hdr_bg}")
            hdr_line.append("│ Δ │", style=f"bold {pal['accent']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"RIGHT · {r_lbl} (Word Hex)", 39), style=f"bold {pal['ready']} {hdr_bg}")
            if w > 92:
                hdr_line.append(" " * (w - 92), style=hdr_bg)
        else:
            hdr_line.append("OFFSET  │", style=f"bold {pal['dim']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"LEFT · {l_lbl}", 32), style=f"bold {pal['source']} {hdr_bg}")
            hdr_line.append("│", style=f"bold {pal['accent']} {hdr_bg}")
            hdr_line.append(_pad_cells(f"RIGHT · {r_lbl}", 32), style=f"bold {pal['ready']} {hdr_bg}")
            if w > 74:
                hdr_line.append(" " * (w - 74), style=hdr_bg)
        out.append_text(_safe_line_text(hdr_line, w))
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        rows = hx.rows
        emitted = 0
        if not rows:
            out.append(
                _clip_cells(f"  Empty binary window at 0x{hx.offset:08X} (0 bytes).", w) + "\n",
                style=str(pal["dim"]),
            )
            emitted = 1
        else:
            start = self.scroll_y
            end = min(len(rows), start + max_rows)
            for row_idx in range(start, end):
                hr = rows[row_idx]
                is_cur = row_idx == self.cursor_row
                row_txt = self._render_hex_row(hr, tier=tier, is_cur=is_cur, pal=pal)
                out.append_text(_safe_line_text(row_txt, w))
                out.append("\n")
                emitted += 1

        while emitted < max_rows:
            out.append("\n")
            emitted += 1

        out.append("─" * w + "\n", style=str(pal["track"]))
        win_kb = max(1, (hx.window_bytes or DEFAULT_HEX_WINDOW_BYTES) // 1024)
        cur_off = self.current_hex_row_offset()
        win_state = "identical window" if hx.status == "identical_window" else f"{hx.changed_bytes} changed B"
        foot = (
            f" Hex 0x{cur_off:08X} (win 0x{hx.offset:08X} · {win_kb}KB · {win_state} · "
            f"L:{fmt_bytes(hx.left_total_size)} R:{fmt_bytes(hx.right_total_size)}) · "
            f"PgUp/PgDn window · ]/[ Next/Prev diff · h Text"
        )
        out.append(_clip_cells(foot, w), style=str(pal["ready"] if hx.status == "identical_window" else pal["warn"]))
        return out

    def _render_hex_row(
        self,
        hr: HexDiffRow,
        *,
        tier: int,
        is_cur: bool,
        pal: dict[str, str],
    ) -> Text:
        row_changed = any(hr.diff_mask) if hr.diff_mask else (hr.left_bytes != hr.right_bytes)
        line = Text(no_wrap=True, overflow="crop")

        if is_cur:
            off_st = f"bold {pal['ground']} on {pal['accent']}"
            norm_st = f"{pal['ink']} on {pal['selected']}"
            l_asc_norm = f"{pal['source']} on {pal['selected']}"
            r_asc_norm = f"{pal['ready']} on {pal['selected']}"
        elif row_changed:
            off_st = f"bold {pal['warn']} on {pal['selected']}"
            norm_st = str(pal["ink"])
            l_asc_norm = str(pal["source"])
            r_asc_norm = str(pal["ready"])
        else:
            off_st = f"{pal['dim']} on {pal['panel']}"
            norm_st = str(pal["dim"])
            l_asc_norm = str(pal["dim"])
            r_asc_norm = str(pal["dim"])

        l_hi = f"bold {pal['ground']} on {pal['alert']}"
        r_hi = f"bold {pal['ground']} on {pal['ready']}"
        delta_ch = "Δ" if row_changed else " "
        delta_st = f"bold {pal['warn']}" if row_changed else str(pal["track"])
        sep_st = str(pal["track"])

        def _append_hex_bytes(
            data: bytes,
            hi_style: str,
            *,
            spacing: str,
        ) -> None:
            n_data = len(data)
            for i in range(HEX_ROW_BYTES):
                diff_b = _hex_byte_diff(hr, i)
                byte_txt = f"{data[i]:02X}" if i < n_data else "  "
                line.append(byte_txt, style=hi_style if diff_b else norm_st)
                if spacing == "spaced" and i < HEX_ROW_BYTES - 1:
                    line.append(" ", style=norm_st)
                elif spacing == "word" and (i % 2 == 1) and i < HEX_ROW_BYTES - 1:
                    line.append(" ", style=norm_st)

        def _append_ascii(ascii_str: str, normal_asc_st: str, hi_style: str) -> None:
            for i in range(HEX_ROW_BYTES):
                ch = _safe_ascii_char(ascii_str, i)
                diff_b = _hex_byte_diff(hr, i)
                line.append(ch, style=hi_style if diff_b else normal_asc_st)

        if tier == 1:
            # 12 + 64 + 5 + 64 = 145 cells <= 146
            ptr = "▸" if is_cur else " "
            line.append(f"{ptr}{hr.offset:08X}", style=off_st)
            line.append(" │ ", style=sep_st)
            _append_hex_bytes(hr.left_bytes, l_hi, spacing="spaced")
            line.append(" ", style=norm_st)
            _append_ascii(hr.left_ascii, l_asc_norm, l_hi)
            line.append(" │", style=sep_st)
            line.append(delta_ch, style=delta_st)
            line.append("│ ", style=sep_st)
            _append_hex_bytes(hr.right_bytes, r_hi, spacing="spaced")
            line.append(" ", style=norm_st)
            _append_ascii(hr.right_ascii, r_asc_norm, r_hi)
        elif tier == 2:
            # 9 + 49 + 3 + 49 = 110 cells
            line.append(f"{hr.offset:08X}", style=off_st)
            line.append("│", style=sep_st)
            _append_hex_bytes(hr.left_bytes, l_hi, spacing="compact")
            line.append(" ", style=norm_st)
            _append_ascii(hr.left_ascii, l_asc_norm, l_hi)
            line.append("│", style=sep_st)
            line.append(delta_ch, style=delta_st)
            line.append("│", style=sep_st)
            _append_hex_bytes(hr.right_bytes, r_hi, spacing="compact")
            line.append(" ", style=norm_st)
            _append_ascii(hr.right_ascii, r_asc_norm, r_hi)
        elif tier == 3:
            # 9 + 39 + 5 + 39 = 92 cells
            line.append(f"{hr.offset:08X}", style=off_st)
            line.append("│", style=sep_st)
            _append_hex_bytes(hr.left_bytes, l_hi, spacing="word")
            line.append("│ ", style=sep_st)
            line.append(delta_ch, style=delta_st)
            line.append(" │", style=sep_st)
            _append_hex_bytes(hr.right_bytes, r_hi, spacing="word")
        else:
            # 9 + 32 + 1 + 32 = 74 cells (truncated cleanly if w < 74)
            line.append(f"{hr.offset:08X}", style=off_st)
            line.append("│", style=sep_st)
            _append_hex_bytes(hr.left_bytes, l_hi, spacing="compact")
            line.append("│", style=delta_st if row_changed else sep_st)
            _append_hex_bytes(hr.right_bytes, r_hi, spacing="compact")

        return line
