"""Production Option 3 Miller Crawler & Root Finder Drawer widgets for FolioApp."""
from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.widgets import Static

from folio.explorer import EXPLORER_SORT_LABELS, FileItem, FindHit, FolderItem
from folio.fs_safe import is_valid_path_input
from folio.models import clip, fmt_bytes, fmt_time, norm_key
from folio.search import ContentHit
from folio.themes import PALETTES
from folio.widgets import append_recovery_card, middle_clip_path, tail_clip

if TYPE_CHECKING:
    from folio.app import FolioApp

_HIGHLIGHT_EXTS = frozenset({"A2L", "S19", "BIN", "HEX", "PY", "JSON", "CSV", "PS1", "YAML", "YML", "TOML"})
_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)")
_ANSI_DCS_RE = re.compile(r"(?:\x1bP|\x90)[^\x1b\x9c]*(?:\x1b\\|\x9c|$)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_RE = re.compile(r"[\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _locked_ink(app: FolioApp) -> str:
    """Return WCAG contrast-safe dimmed neutral gray for locked/offline rows."""
    pal_obj = PALETTES.get(getattr(app, "palette_name", "corgi"))
    if pal_obj is not None and not pal_obj.dark:
        return "#756F63"
    return "#6E6E6E"


def _clip_cells(text: str, max_cells: int) -> str:
    """Clip text so its terminal display width (Rich cell_len) is <= max_cells."""
    if max_cells <= 0 or not text:
        return ""
    if cell_len(text) <= max_cells:
        return text
    if max_cells == 1:
        return "…"
    out_chars: list[str] = []
    used = 0
    limit = max_cells - 1
    for ch in text:
        cw = cell_len(ch)
        if used + cw > limit:
            break
        out_chars.append(ch)
        used += cw
    return "".join(out_chars) + "…"


def _tail_clip_cells(text: str, max_cells: int) -> str:
    """Keep trailing end of text so terminal display width (Rich cell_len) is <= max_cells."""
    if max_cells <= 0 or not text:
        return ""
    if cell_len(text) <= max_cells:
        return text
    if max_cells == 1:
        return "…"
    out_rev: list[str] = []
    used = 0
    limit = max_cells - 1
    for ch in reversed(text):
        cw = cell_len(ch)
        if used + cw > limit:
            break
        out_rev.append(ch)
        used += cw
    out_rev.reverse()
    return "…" + "".join(out_rev)


def _single_line(text: str) -> str:
    """Strip ANSI/OSC/CSI terminal escapes and C0/C1 controls and collapse line breaks."""
    if not text:
        return text
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_DCS_RE.sub("", cleaned)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    return cleaned


def _safe_norm_key(path: str) -> str:
    """Return norm_key(path) safely without crashing when path is empty or cwd is deleted."""
    if not is_valid_path_input(path):
        return ""
    try:
        return norm_key(path)
    except (OSError, ValueError):
        return ""


def _window_slice(total: int, cursor: int, capacity: int) -> tuple[int, int]:
    """Compute a stable viewport slice `[start, end)` that keeps `cursor` visible."""
    if total <= 0 or capacity <= 0:
        return (0, 0)
    if total <= capacity:
        return (0, total)
    clamped = max(0, min(cursor, total - 1))
    half = capacity // 2
    start = max(0, min(clamped - half, total - capacity))
    return (start, start + capacity)


def _pinned_group_for(app: FolioApp, path: str) -> str:
    """Return pinned group name for `path`, or empty string if not pinned or invalid."""
    if not is_valid_path_input(path):
        return ""
    try:
        if not app.bookmarks.is_pinned(path):
            return ""
        return app.bookmarks.group_for_path(path)
    except (OSError, ValueError):
        return ""


def _place_badge_style(pal: dict[str, str], badge: str) -> str:
    """Return palette-driven style for a Smart Place source badge."""
    if badge in {"[1D]", "[VS]", "[GIT]"}:
        return f"bold {pal['accent']}"
    if badge == "[QA]":
        return f"bold {pal['ready']}"
    return f"bold {pal['source']}"


class MillerParentPane(Static):
    """Option 3 Left Column: Parent siblings, Places rail (RECOMMENDED + DRIVES), or FIND ROOT."""

    can_focus = True
    BINDINGS = [
        Binding("up", "prev_row", "Up", show=False),
        Binding("k", "prev_row", "Up", show=False),
        Binding("down", "next_row", "Down", show=False),
        Binding("j", "next_row", "Down", show=False),
        Binding("right", "activate_row", "Enter", show=False),
        Binding("l", "activate_row", "Enter", show=False),
        Binding("enter", "activate_row", "Enter", show=False),
        Binding("home", "first_row", "Top", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("end", "last_row", "Bottom", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("p", "pin_place", "Pin place", show=False),
        Binding("x", "dismiss_place", "Dismiss place", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._row_paths: list[tuple[int, str, str]] = []  # (visual_y, folder_path, access)
        self._row_kinds: list[tuple[int, int, str, str, str]] = []  # (visual_y, item_idx, kind, path, access)

    @staticmethod
    def _places_rail_active(app: FolioApp) -> bool:
        fn = getattr(app, "explorer_is_places_rail_active", None)
        return bool(fn()) if callable(fn) else False

    def _drawer_active(self, app: FolioApp) -> bool:
        return bool(app.explorer_finder_active or getattr(app, "explorer_content_active", False))

    def _move(self, delta: int) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._drawer_active(app):
            return
        app.explorer_move_parent(delta)

    def action_prev_row(self) -> None:
        self._move(-1)

    def action_next_row(self) -> None:
        self._move(1)

    def action_first_row(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._drawer_active(app):
            app.action_explorer_reveal_hit()
            return
        app.explorer_move_parent(-10_000)

    def action_last_row(self) -> None:
        self._move(10_000)

    def action_activate_row(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._drawer_active(app):
            app.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
            return
        if self._places_rail_active(app):
            app.explorer_activate_places_rail_item()
            return
        app.query_one("#explorer-center", MillerCurrentPane).focus()

    def action_pin_place(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._places_rail_active(app):
            app.explorer_pin_selected_place()
            return
        app.action_pin_toggle()

    def action_dismiss_place(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._places_rail_active(app):
            app.explorer_dismiss_selected_place()
            return
        app.action_reveal_fm()

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if self._drawer_active(app):
            return
        if self._places_rail_active(app):
            for line_y, _item_idx, clicked_kind, clicked_path, access in self._row_kinds:
                if line_y == event.y:
                    if access != "ok":
                        return
                    target_key = _safe_norm_key(clicked_path)
                    live_items = app.explorer_places_rail_items()
                    live_idx = -1
                    for idx, it in enumerate(live_items):
                        if it[0] == clicked_kind and _safe_norm_key(it[2]) == target_key:
                            if it[4] != "ok":
                                return
                            live_idx = idx
                            break
                    if live_idx < 0:
                        return
                    app.explorer_places_cursor = live_idx
                    app.explorer_activate_places_rail_item()
                    return
            return
        for line_y, path, access in self._row_paths:
            if line_y == event.y:
                if access != "ok":
                    return
                app.explorer_select_parent_path(path)
                return

    def on_focus(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def on_blur(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def _render_places_rail(self, app: FolioApp, w: int, h: int, locked_fg: str) -> Text:
        """Render Option A Explorer Places rail with deterministic height budgeting."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        items = app.explorer_places_rail_items()

        raw_cur = int(getattr(app, "explorer_places_cursor", 0))
        if 0 <= raw_cur < len(items) and items[raw_cur][4] == "ok":
            cur_idx = raw_cur
        else:
            cur_idx = next((i for i, it in enumerate(items) if it[4] == "ok"), -1)

        clip_entries: list[tuple[int, tuple[str, str, str, str, str, bool]]] = []
        place_entries: list[tuple[int, tuple[str, str, str, str, str, bool]]] = []
        drive_entries: list[tuple[int, tuple[str, str, str, str, str, bool]]] = []
        for idx, item in enumerate(items):
            kind = item[0]
            if kind == "clipboard":
                clip_entries.append((idx, item))
            elif kind == "place":
                place_entries.append((idx, item))
            else:
                drive_entries.append((idx, item))

        line_y = 0

        def _emit_line(row: Text) -> None:
            nonlocal line_y
            row.truncate(w, overflow="crop")
            if line_y > 0:
                out.append("\n")
            out.append_text(row)
            line_y += 1

        # 1. Optional clickable [CLIPBOARD] chip at line 0
        if clip_entries and line_y < h:
            item_idx, (kind, label, path, badge, access, _is_remote) = clip_entries[0]
            clean_badge = clip(_single_line(badge) or "[CLIPBOARD]", min(12, w)).rstrip()
            clean_target = _single_line(path or label)
            is_sel = item_idx == cur_idx
            self._row_paths.append((line_y, path, access))
            self._row_kinds.append((line_y, item_idx, kind, path, access))
            row = Text(no_wrap=True, overflow="crop")
            if access != "ok":
                lock_tag = " LOCKED" if access == "denied" else " OFFLINE"
                rem = w - len(clean_badge) - len(lock_tag)
                if rem >= 5:
                    chip_txt = f"{clean_badge} {tail_clip(clean_target, rem - 1)}{lock_tag}"
                else:
                    chip_txt = clip(f"{clean_badge}{lock_tag}", w).rstrip()
                row.append(chip_txt, style=locked_fg)
            elif is_sel:
                sel_bg = pal["selected"]
                row.append("▸ ", style=f"bold {pal['accent']} on {sel_bg}")
                row.append(clean_badge, style=f"bold {pal['ground']} on {pal['accent']}")
                tail_budget = max(0, w - 2 - len(clean_badge) - 1)
                if tail_budget >= 4 and clean_target:
                    row.append(
                        f" {tail_clip(clean_target, tail_budget)}",
                        style=f"bold {pal['ink']} on {sel_bg}",
                    )
            else:
                row.append(clean_badge, style=f"bold {pal['ground']} on {pal['accent']}")
                tail_budget = max(0, w - len(clean_badge) - 1)
                if tail_budget >= 4 and clean_target:
                    row.append(f" {tail_clip(clean_target, tail_budget)}", style=str(pal["ink"]))
            _emit_line(row)

        # 2. Deterministic height budget reserving DRIVES & MOUNTS rows (F-3)
        avail = max(0, h - line_y)
        min_drive_rows = (
            min(len(drive_entries), max(2, min(4, avail // 3))) if drive_entries else 0
        )
        drive_reserve = (min_drive_rows + 1) if drive_entries else 0
        places_avail = max(0, avail - drive_reserve)

        # 3. RECOMMENDED Smart Places section
        if place_entries and places_avail >= 2 and line_y < h:
            hdr = Text(no_wrap=True, overflow="crop")
            if self.has_focus:
                if w >= 24:
                    hdr.append("★ RECOMMENDED", style=f"bold {pal['accent']}")
                    hdr.append(" (AUTO) p·x", style=str(pal["dim"]))
                elif w >= 18:
                    hdr.append("★ RECOMMENDED", style=f"bold {pal['accent']}")
                    hdr.append(" p·x", style=str(pal["dim"]))
                else:
                    hdr.append(clip("★ RECOMMENDED", w).rstrip(), style=f"bold {pal['accent']}")
            elif w >= 20:
                hdr.append("★ RECOMMENDED", style=f"bold {pal['accent']}")
                hdr.append(" (AUTO)", style=str(pal["dim"]))
            else:
                hdr.append(clip("★ RECOMMENDED", w).rstrip(), style=f"bold {pal['accent']}")
            _emit_line(hdr)

            place_cap = min(len(place_entries), places_avail - 1)
            place_active_rel = next(
                (rel for rel, (item_idx, _it) in enumerate(place_entries) if item_idx == cur_idx),
                0,
            )
            p_start, p_end = _window_slice(len(place_entries), place_active_rel, place_cap)
            for item_idx, (kind, label, path, badge, access, is_remote) in place_entries[p_start:p_end]:
                if line_y >= h:
                    break
                self._row_paths.append((line_y, path, access))
                self._row_kinds.append((line_y, item_idx, kind, path, access))
                clean_badge = clip(_single_line(badge) or "[PL]", min(8, w)).rstrip()
                clean_lbl = _single_line(label) or _single_line(Path(path).name or path)
                is_sel = item_idx == cur_idx
                row = Text(no_wrap=True, overflow="crop")
                if access != "ok":
                    lock_tag = " LOCKED" if access == "denied" else " OFFLINE"
                    prefix = f"× {clean_badge} "
                    if w - len(prefix) - len(lock_tag) < 4:
                        prefix = "× "
                    nw = max(0, w - len(prefix) - len(lock_tag))
                    if nw >= 2:
                        name_str = clip(clean_lbl, nw).rstrip()
                        row.append(f"{prefix}{name_str}{lock_tag}", style=locked_fg)
                    else:
                        row.append(clip(f"× {clean_lbl}{lock_tag}", w).rstrip(), style=locked_fg)
                else:
                    net_tag = " NET" if is_remote else ""
                    nw = max(0, w - 2 - len(clean_badge) - 1 - len(net_tag))
                    name_str = clip(clean_lbl, nw).rstrip() if nw > 0 else ""
                    badge_style = _place_badge_style(pal, clean_badge)
                    if is_sel:
                        sel_bg = pal["selected"]
                        row.append("▸ ", style=f"bold {pal['accent']} on {sel_bg}")
                        row.append(clean_badge, style=f"{badge_style} on {sel_bg}")
                        if name_str:
                            row.append(f" {name_str}", style=f"bold {pal['ink']} on {sel_bg}")
                        if is_remote:
                            row.append(" NET", style=f"bold {pal['warn']} on {sel_bg}")
                    else:
                        row.append("  ", style=str(pal["dim"]))
                        row.append(clean_badge, style=badge_style)
                        if name_str:
                            row.append(f" {name_str}", style=str(pal["ink"]))
                        if is_remote:
                            row.append(" NET", style=f"bold {pal['warn']}")
                _emit_line(row)

        # 4. DRIVES & MOUNTS section (always reserved inside h)
        if drive_entries and line_y + 1 < h:
            dhdr = Text(no_wrap=True, overflow="crop")
            dhdr.append(clip("DRIVES & MOUNTS", w).rstrip(), style=f"bold {pal['dim']}")
            _emit_line(dhdr)

            drive_cap = max(0, h - line_y)
            cur_key = _safe_norm_key(getattr(app, "explorer_dir", ""))
            drive_active_rel = next(
                (rel for rel, (item_idx, _it) in enumerate(drive_entries) if item_idx == cur_idx),
                None,
            )
            if drive_active_rel is None:
                drive_active_rel = next(
                    (
                        rel
                        for rel, (_idx, it) in enumerate(drive_entries)
                        if cur_key and _safe_norm_key(it[2]) == cur_key
                    ),
                    0,
                )
            d_start, d_end = _window_slice(len(drive_entries), drive_active_rel, drive_cap)
            for item_idx, (kind, label, path, badge, access, is_remote) in drive_entries[d_start:d_end]:
                if line_y >= h:
                    break
                self._row_paths.append((line_y, path, access))
                self._row_kinds.append((line_y, item_idx, kind, path, access))
                anc_lbl = _single_line(badge or label) or _single_line(path)
                clean_path = _single_line(path)
                is_sel = item_idx == cur_idx
                is_cur = bool(cur_key) and _safe_norm_key(path) == cur_key
                net_tag = " NET" if is_remote else ""
                row = Text(no_wrap=True, overflow="crop")
                if access != "ok":
                    lock_tag = " LOCKED" if access == "denied" else " OFFLINE"
                    nw = max(0, w - 2 - len(net_tag) - len(lock_tag))
                    if nw >= 2:
                        lbl_str = clip(anc_lbl, nw).rstrip()
                        row.append(f"× {lbl_str}{net_tag}{lock_tag}", style=locked_fg)
                    else:
                        row.append(clip(f"× {anc_lbl}{lock_tag}", w).rstrip(), style=locked_fg)
                else:
                    lbl_budget = max(4, w - 2 - len(net_tag))
                    anc_fit = clip(anc_lbl, lbl_budget).rstrip()
                    rest_budget = max(0, w - 2 - len(anc_fit) - len(net_tag))
                    path_str = middle_clip_path(clean_path, max(4, rest_budget - 2)) if rest_budget >= 6 else ""
                    if is_sel or is_cur:
                        sel_bg = pal["selected"]
                        marker = "▸ " if is_sel else "• "
                        row.append(marker, style=f"bold {pal['accent']} on {sel_bg}")
                        row.append(anc_fit, style=f"bold {pal['accent']} on {sel_bg}")
                        if is_remote:
                            row.append(" NET", style=f"bold {pal['warn']} on {sel_bg}")
                        if path_str:
                            rest = clip(f"  {path_str}", rest_budget).rstrip()
                            if rest:
                                row.append(rest, style=f"{pal['ink']} on {sel_bg}")
                    else:
                        row.append("  ", style=str(pal["dim"]))
                        row.append(anc_fit, style=str(pal["ink"]))
                        if is_remote:
                            row.append(" NET", style=f"bold {pal['warn']}")
                        if path_str:
                            rest = clip(f"  {path_str}", rest_budget).rstrip()
                            if rest:
                                row.append(rest, style=str(pal["dim"] if is_remote else pal["ink"]))
                _emit_line(row)

        if line_y == 0:
            out.append(clip("  (No places or drives)", w).rstrip(), style=str(pal["dim"]))
        return out

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        locked_fg = _locked_ink(app)
        w = self.content_size.width if self.content_size.width > 0 else 24
        h = max(6, self.content_size.height or 24)
        out = Text(no_wrap=True, overflow="crop")
        self._row_paths = []
        self._row_kinds = []

        if self._drawer_active(app):
            root_path = (
                (getattr(app, "explorer_content_root", "") or app.explorer_dir)
                if getattr(app, "explorer_content_active", False)
                else (app.explorer_find_root or app.explorer_dir)
            )
            root_name = _single_line(Path(root_path).name or root_path)
            hdr_title = "SEARCH ROOT\n" if getattr(app, "explorer_content_active", False) else "FIND ROOT\n"
            out.append(hdr_title, style=f"bold {pal['accent']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            out.append(f"▾ {clip(root_name, max(6, w - 3)).rstrip()}\n", style=f"bold {pal['accent']} on {pal['selected']}")
            cap = max(1, h - 3)
            for f in app.explorer_find_root_folders[:cap]:
                clean_name = _single_line(f.name)
                if f.access != "ok":
                    lock_tag = " LOCKED" if f.access == "denied" else " OFFLINE"
                    nw = max(4, w - 4 - len(lock_tag))
                    out.append(f"  × {clip(clean_name, nw).rstrip()}{lock_tag}\n", style=locked_fg)
                    continue
                grp = _pinned_group_for(app, f.path)
                mark = " ★" if grp else ""
                nw = max(6, w - 4 - len(mark))
                out.append(f"  ▸ {clip(clean_name, nw).rstrip()}", style=str(pal["dim"]))
                if mark:
                    out.append(mark, style=str(pal["accent"] if grp == app.active_group else pal["source"]))
                out.append("\n")
            if len(app.explorer_find_root_folders) > cap:
                out.append(f"  +{len(app.explorer_find_root_folders) - cap} more", style=str(pal["dim"]))
            return out

        if self._places_rail_active(app):
            return self._render_places_rail(app, w, h, locked_fg)

        # Browse mode: at filesystem root show system anchors, otherwise sibling folders of explorer_dir
        if app.explorer_parent_dir is None:
            out.append("ROOTS / DRIVES\n", style=f"bold {pal['dim']}")
            out.append("─" * w + "\n", style=str(pal["track"]))
            cur_key = _safe_norm_key(app.explorer_dir)
            cap = max(1, h - 2)
            anchors = app.explorer_anchors
            active_idx = next((i for i, a in enumerate(anchors) if cur_key and _safe_norm_key(a.path) == cur_key), 0)
            start, end = _window_slice(len(anchors), active_idx, cap)
            line_y = 2
            for anc in anchors[start:end]:
                is_cur = bool(cur_key) and _safe_norm_key(anc.path) == cur_key
                self._row_paths.append((line_y, anc.path, "ok"))
                anc_lbl = _single_line(anc.label)
                net_tag = " NET" if anc.is_remote else ""
                path_budget = max(6, w - len(anc_lbl) - len(net_tag) - 5)
                path_str = middle_clip_path(_single_line(anc.path), path_budget)
                if is_cur:
                    lbl = f"{anc_lbl}{net_tag}  {path_str}"
                    out.append(f"▸ {clip(lbl, w - 2).rstrip()}\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append("  ", style=str(pal["dim"]))
                    out.append(anc_lbl, style=str(pal["ink"]))
                    if anc.is_remote:
                        out.append(" NET", style=f"bold {pal['warn']}")
                    rest_budget = max(0, w - 2 - len(anc_lbl) - len(net_tag))
                    if rest_budget > 0:
                        rest = clip(f"  {path_str}", rest_budget).rstrip()
                        if rest:
                            out.append(rest, style=str(pal["dim"] if anc.is_remote else pal["ink"]))
                    out.append("\n")
                line_y += 1
            return out

        p_name = _single_line(Path(app.explorer_parent_dir).name or app.explorer_parent_dir)
        out.append("PARENT: ", style=f"bold {pal['dim']}")
        out.append(clip(p_name, max(6, w - 8)).rstrip() + "\n", style=f"bold {pal['ink']}")
        out.append("─" * w + "\n", style=str(pal["track"]))

        siblings: tuple[FolderItem, ...] = app.explorer_parent_folders
        if not siblings:
            out.append("  (No sibling folders)", style=str(pal["dim"]))
            return out

        cur_key = _safe_norm_key(app.explorer_dir)
        active_idx = next((i for i, f in enumerate(siblings) if cur_key and _safe_norm_key(f.path) == cur_key), 0)
        cap = max(1, h - 2)
        start, end = _window_slice(len(siblings), active_idx, cap)
        line_y = 2
        for f in siblings[start:end]:
            is_cur = bool(cur_key) and _safe_norm_key(f.path) == cur_key
            is_locked = f.access != "ok"
            self._row_paths.append((line_y, f.path, f.access))
            clean_name = _single_line(f.name)
            if is_locked:
                lock_tag = " LOCKED" if f.access == "denied" else " OFFLINE"
                nw = max(4, w - 2 - len(lock_tag))
                name_str = clip(clean_name, nw).rstrip()
                out.append(f"× {name_str}{lock_tag}\n", style=locked_fg)
            else:
                grp = _pinned_group_for(app, f.path)
                tag = " ★" if grp else ""
                nw = max(6, w - 3 - len(tag))
                name_str = clip(clean_name, nw).rstrip()
                if is_cur:
                    out.append(f"▸ {name_str}{tag}\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(f"  {name_str}", style=str(pal["ink"]))
                    if tag:
                        out.append(tag, style=str(pal["accent"] if grp == app.active_group else pal["source"]))
                    out.append("\n")
            line_y += 1
        return out


class MillerCurrentPane(Static):
    """Option 3 Center Column: Drive/Root chips + direct subfolders of `explorer_dir` (zero indentation drift)."""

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
        Binding("home", "first_row", "Top", show=False),
        Binding("g", "first_row", "Top", show=False),
        Binding("end", "last_row", "Bottom", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("right", "drill_in", "Drill in", show=False),
        Binding("l", "drill_in", "Drill in", show=False),
        Binding("left", "glide_up", "Parent", show=False),
        Binding("h", "glide_up", "Parent", show=False),
        Binding("u", "glide_up", "Parent", show=False),
        Binding("space", "toggle_mark", "Mark folder", show=False),
        Binding("V", "toggle_visual", "Visual range", show=False),
        Binding("ctrl+a", "select_all", "Select all folders", show=False),
        Binding("enter", "open_workbench", "Open in Workbench", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._chip_spans: list[tuple[int, int, str]] = []  # (x0, x1, anchor_path)
        self._sort_span: tuple[int, int] | None = None  # (x0, x1) on line 1
        self._row_indices: list[tuple[int, int]] = []  # (visual_y, folder_idx)

    def _move(self, delta: int) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        app.explorer_move_center(delta)

    def action_prev_row(self) -> None:
        self._move(-1)

    def action_next_row(self) -> None:
        self._move(1)

    def action_page_up(self) -> None:
        self._move(-max(5, (self.content_size.height or 16) - 6))

    def action_page_down(self) -> None:
        self._move(max(5, (self.content_size.height or 16) - 6))

    def action_first_row(self) -> None:
        self._move(-100_000)

    def action_last_row(self) -> None:
        self._move(100_000)

    def action_drill_in(self) -> None:
        self.app.explorer_drill_in()  # type: ignore[attr-defined]

    def action_glide_up(self) -> None:
        self.app.explorer_glide_up()  # type: ignore[attr-defined]

    def action_open_workbench(self) -> None:
        self.app.explorer_open_in_workbench()  # type: ignore[attr-defined]

    def action_toggle_mark(self) -> None:
        self.app.explorer_toggle_mark(pane="center", advance=True)  # type: ignore[attr-defined]

    def action_range_up(self) -> None:
        self.app.explorer_range_step("center", -1)  # type: ignore[attr-defined]

    def action_range_down(self) -> None:
        self.app.explorer_range_step("center", 1)  # type: ignore[attr-defined]

    def action_toggle_visual(self) -> None:
        self.app.explorer_toggle_visual("center")  # type: ignore[attr-defined]

    def action_select_all(self) -> None:
        self.app.explorer_select_all("center")  # type: ignore[attr-defined]

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if event.y == 0:
            for x0, x1, path in self._chip_spans:
                if x0 <= event.x < x1:
                    app.explorer_jump_to_dir(path)
                    return
            return
        if event.y == 1 and self._sort_span is not None:
            sx0, sx1 = self._sort_span
            if sx0 <= event.x < sx1:
                app.explorer_cycle_folder_sort()
                return
            return
        folders = app.explorer_center_listing.folders
        for line_y, idx in self._row_indices:
            if line_y == event.y:
                if idx < 0 or idx >= len(folders) or folders[idx].access != "ok":
                    return
                if event.ctrl or event.shift:
                    app.explorer_click_select("center", idx, ctrl=event.ctrl, shift=event.shift)
                elif idx == app.explorer_folder_cursor:
                    app.explorer_drill_in()
                else:
                    app.explorer_click_select("center", idx)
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
        locked_fg = _locked_ink(app)
        w = max(20, self.content_size.width or 34)
        h = max(8, self.content_size.height or 24)
        out = Text(no_wrap=True, overflow="crop")
        self._chip_spans = []
        self._row_indices = []

        # Line 0: Drive / Root anchor chips
        out.append("ROOTS ", style=f"bold {pal['dim']}")
        x_pos = 6
        active_anc = app.explorer_active_anchor_path()
        for anc in app.explorer_anchors:
            anc_lbl = _single_line(anc.label)
            chip_txt = f" {anc_lbl} NET " if anc.is_remote else f" {anc_lbl} "
            if x_pos + len(chip_txt) > w:
                break
            is_act = bool(active_anc) and norm_key(anc.path) == norm_key(active_anc)
            if is_act:
                style = f"bold {pal['ground']} on {pal['warn']}" if anc.is_remote else f"bold {pal['ground']} on {pal['accent']}"
            else:
                style = f"bold {pal['warn']} on {pal['elevated']}" if anc.is_remote else f"{pal['ink']} on {pal['elevated']}"
            out.append(chip_txt, style=style)
            self._chip_spans.append((x_pos, x_pos + len(chip_txt), anc.path))
            x_pos += len(chip_txt)
            if x_pos < w:
                out.append(" ")
                x_pos += 1
        dual_open = bool(getattr(app, "dual_open", False))
        if dual_open:
            is_a = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_chip = " PANE A " if w >= 30 else " A "
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_a else f"bold {pal['ground']} on {pal['ready']}"
            if w - x_pos >= len(role_chip) + 1:
                out.append(" " * (w - x_pos - len(role_chip)))
                out.append(role_chip, style=role_style)
        elif w - x_pos >= 8:
            out.append("d cycle", style=str(pal["dim"]))
        out.append("\n")

        # Line 1: Current folder heading + visible clickable sort pill (+ narrow-mode files cue)
        dir_name = _single_line(Path(app.explorer_dir).name or app.explorer_dir)
        folders = app.explorer_center_listing.folders
        sort_lbl = EXPLORER_SORT_LABELS.get(app.explorer_folder_sort, "A-Z")
        sort_pill_txt = f"o {sort_lbl}"
        vis_cue = " [VIS]" if (getattr(app, "explorer_visual_pane", "") == "center" and getattr(app, "explorer_visual_anchor", None) is not None) else ""
        narrow_cue = f" [Tab->{len(app.explorer_right_listing.files)}f]" if app.size.width < 96 else f" ({len(folders)}){vis_cue}"
        out.append("FOLDERS IN: ", style=f"bold {pal['dim']}")
        name_budget = max(6, w - 12 - len(narrow_cue) - len(sort_pill_txt) - 2)
        name_clipped = clip(dir_name, name_budget).rstrip()
        out.append(name_clipped, style=f"bold {pal['source']}")
        out.append(narrow_cue, style=str(pal["dim"]))
        used_l1 = 12 + len(name_clipped) + len(narrow_cue)
        self._sort_span = None
        if w - used_l1 >= len(sort_pill_txt) + 1:
            pad_l1 = w - used_l1 - len(sort_pill_txt)
            out.append(" " * pad_l1)
            sx0 = used_l1 + pad_l1
            out.append("o ", style=f"bold {pal['accent']}")
            out.append(sort_lbl, style=str(pal["source"]))
            self._sort_span = (sx0, sx0 + len(sort_pill_txt))
        out.append("\n")

        # Line 2: Full-width rule
        out.append("─" * w + "\n", style=str(pal["track"]))

        if app.explorer_center_listing.error:
            err_clean = _single_line(app.explorer_center_listing.error)
            out.append(f"  ! {clip(err_clean, w - 4).rstrip()}\n", style=f"bold {pal['alert']}")
            out.append("  ←/Backspace to return to parent", style=str(pal["dim"]))
            return out

        if not folders:
            n_files = len(app.explorer_center_listing.files)
            cause = (
                f"{n_files} file(s) ready on right — press → or Tab."
                if n_files
                else "No subfolders or files in this directory."
            )
            acts = [("→", "Files"), ("←", "Parent"), ("↵", "Workbench")] if n_files else [("←", "Parent"), ("↵", "Workbench")]
            append_recovery_card(
                out,
                title="(No subfolders here)",
                cause=cause,
                actions=acts,
                width=w,
                pal=pal,
                accent_key="source" if n_files else "dim",
            )
            out.append("  N", style=f"bold {pal['accent']}")
            if w >= 20:
                out.append(_clip_cells(" New dir · ", max(0, w - 3)), style=str(pal["dim"]))
                out.append("n", style=f"bold {pal['accent']}")
                out.append(_clip_cells(" File", max(0, w - 15)) + "\n", style=str(pal["dim"]))
            else:
                out.append(_clip_cells(" New dir", max(0, w - 3)) + "\n", style=str(pal["dim"]))
            out.append("  r / F5", style=f"bold {pal['accent']}")
            out.append(_clip_cells(" Refresh", max(0, w - 8)) + "\n", style=str(pal["dim"]))
            out.append("  p", style=f"bold {pal['accent']}")
            out.append(
                _clip_cells(f" pin -> {_single_line(app.active_group)}", max(0, w - 3)) + "\n",
                style=str(pal["dim"]),
            )
            out.append("  ^G", style=f"bold {pal['accent']}")
            out.append(_clip_cells(" assign group", max(0, w - 4)), style=str(pal["dim"]))
            return out

        # All-locked guard: never clamp negative cursor back to 0
        raw_cursor = app.explorer_folder_cursor
        all_locked = raw_cursor < 0 or all(f.access != "ok" for f in folders)
        has_selection = (not all_locked) and (0 <= raw_cursor < len(folders)) and (folders[raw_cursor].access == "ok")
        cur_idx = raw_cursor if has_selection else -1
        scroll_idx = cur_idx if cur_idx >= 0 else 0

        # Reserve space for all-locked notice and bottom inline hints when fitting
        notice_reserve = 1 if all_locked else 0
        show_hints = h >= 12 and len(folders) <= max(1, h - 8 - notice_reserve)
        reserve = (4 if show_hints else 0) + notice_reserve
        cap = max(1, h - 3 - reserve)
        start, end = _window_slice(len(folders), scroll_idx, cap)

        line_y = 3
        for idx in range(start, end):
            f = folders[idx]
            clean_name = _single_line(f.name)
            self._row_indices.append((line_y, idx))
            if f.access != "ok":
                lock_tag = " LOCKED" if f.access == "denied" else " OFFLINE"
                name_w = max(6, w - len(lock_tag) - 3)
                name_str = clip(clean_name, name_w).rstrip()
                pad = max(1, w - 2 - len(name_str) - len(lock_tag))
                row = f"× {name_str}{' ' * pad}{lock_tag}"
                out.append(clip(row, w).rstrip() + "\n", style=locked_fg)
            else:
                is_sel = has_selection and idx == cur_idx
                is_marked = app.marked.contains(f.path)
                grp = _single_line(_pinned_group_for(app, f.path))
                badge = f" ★ {clip(grp, 10).rstrip()}" if (grp and w >= 28) else (" ★" if grp else "")
                tail = " ›" if is_sel else ""
                prefix = "▸*" if (is_sel and is_marked) else ("▸ " if is_sel else ("* " if is_marked else "  "))
                name_w = max(8, w - len(badge) - len(tail) - 3)
                name_str = clip(clean_name, name_w).rstrip()
                pad = max(1, w - 2 - len(name_str) - len(badge) - len(tail))
                if is_sel:
                    row = f"{prefix}{name_str}{' ' * pad}{badge}{tail}"
                    out.append(clip(row, w).rstrip() + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
                else:
                    out.append(prefix, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
                    out.append(name_str, style=f"bold {pal['accent']}" if is_marked else str(pal["ink"]))
                    if badge:
                        out.append(" " * pad)
                        out.append(badge, style=f"bold {pal['accent']}" if grp == app.active_group else str(pal["source"]))
                    out.append("\n")
            line_y += 1

        if all_locked:
            notice = (
                "  All subfolders restricted/offline (0 accessible)"
                if w >= 50
                else ("  All folders locked (0 accessible)" if w >= 35 else "  0 accessible folders")
            )
            out.append(clip(notice, w).rstrip() + "\n", style=f"bold {pal['warn']}")

        if show_hints:
            out.append("\n  p", style=f"bold {pal['accent']}")
            out.append(f" pin -> {clip(_single_line(app.active_group), max(6, w - 12)).rstrip()}\n", style=str(pal["dim"]))
            out.append("  ^G", style=f"bold {pal['accent']}")
            out.append(" assign group\n", style=str(pal["dim"]))
            out.append("  ←/→", style=f"bold {pal['accent']}")
            out.append(" glide parent/child", style=str(pal["dim"]))
        elif end < len(folders) or start > 0:
            pos_txt = f"0/{len(folders)}" if cur_idx < 0 else f"{cur_idx + 1}/{len(folders)}"
            footer = f"  [{pos_txt}] · p pin->{_single_line(app.active_group)}"
            out.append(clip(footer, w).rstrip(), style=str(pal["dim"]))
        return out


class ExplorerFilesFinderPane(Static):
    """Option 3 Right Column: Live Files of highlighted folder (43%) OR wide Root Finder Drawer (74%)."""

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
        Binding("home", "first_row", "Top", show=False),
        Binding("end", "last_row", "Bottom", show=False),
        Binding("G", "last_row", "Bottom", show=False),
        Binding("g", "reveal_or_top", "Reveal / Top", show=False),
        Binding("left", "back_to_center", "Back to folders", show=False),
        Binding("h", "back_to_center", "Back to folders", show=False),
        Binding("right", "focus_dossier", "Focus live dossier", show=False),
        Binding("space", "toggle_mark", "Mark", show=False),
        Binding("V", "toggle_visual", "Visual range", show=False),
        Binding("ctrl+a", "select_all", "Select all", show=False),
        Binding("enter", "open_workbench", "Open in Workbench", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._row_indices: list[tuple[int, int]] = []  # (visual_y, row_idx)
        self._sort_span: tuple[int, int] | None = None  # (x0, x1) on line 0
        self._col_spans: list[tuple[int, int, str]] = []  # (x0, x1, target_sort_mode) on line 1

    def _move(self, delta: int) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        app.explorer_move_right(delta)

    def action_prev_row(self) -> None:
        self._move(-1)

    def action_next_row(self) -> None:
        self._move(1)

    def action_page_up(self) -> None:
        self._move(-max(5, (self.content_size.height or 16) - 5))

    def action_page_down(self) -> None:
        self._move(max(5, (self.content_size.height or 16) - 5))

    def action_first_row(self) -> None:
        self._move(-100_000)

    def action_last_row(self) -> None:
        self._move(100_000)

    def action_reveal_or_top(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if app.explorer_finder_active or getattr(app, "explorer_content_active", False):
            app.action_explorer_reveal_hit()
        else:
            self._move(-100_000)

    def action_back_to_center(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if app.explorer_finder_active or getattr(app, "explorer_content_active", False):
            return
        app.explorer_focus_center()

    def action_focus_dossier(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        if not app.is_big_screen:
            return
        app.query_one("#inspector").focus()

    def action_toggle_mark(self) -> None:
        self.app.explorer_toggle_mark(pane="right", advance=True)  # type: ignore[attr-defined]

    def action_range_up(self) -> None:
        self.app.explorer_range_step("right", -1)  # type: ignore[attr-defined]

    def action_range_down(self) -> None:
        self.app.explorer_range_step("right", 1)  # type: ignore[attr-defined]

    def action_toggle_visual(self) -> None:
        self.app.explorer_toggle_visual("right")  # type: ignore[attr-defined]

    def action_select_all(self) -> None:
        self.app.explorer_select_all("right")  # type: ignore[attr-defined]

    def action_open_workbench(self) -> None:
        self.app.explorer_open_in_workbench()  # type: ignore[attr-defined]

    def on_click(self, event: events.Click) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        drawer_on = bool(app.explorer_finder_active or getattr(app, "explorer_content_active", False))
        if event.y == 0 and self._sort_span is not None:
            sx0, sx1 = self._sort_span
            if sx0 <= event.x < sx1:
                if app.explorer_finder_active:
                    app.explorer_cycle_find_sort()
                elif not getattr(app, "explorer_content_active", False):
                    app.explorer_cycle_file_sort()
                return
        if event.y == 1 and not drawer_on:
            for x0, x1, col_mode in self._col_spans:
                if x0 <= event.x < x1:
                    app.explorer_set_file_sort(col_mode)
                    return
        for line_y, idx in self._row_indices:
            if line_y == event.y:
                app.explorer_click_select("right", idx, ctrl=event.ctrl, shift=event.shift)
                return

    def on_focus(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def on_blur(self) -> None:
        self.refresh()
        self.app.refresh_key_legend()  # type: ignore[attr-defined]

    def _render_finder(self, app: FolioApp, w: int, h: int) -> Text:
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        self._row_indices = []
        self._sort_span = None
        self._col_spans = []

        root_lbl = middle_clip_path(_single_line(app.explorer_find_root or app.explorer_dir), max(12, w - 48))
        hits: tuple[FindHit, ...] = app.explorer_find_hits
        mode_tag = " [DEEP]" if app.explorer_find_deep else ""
        sort_lbl = EXPLORER_SORT_LABELS.get(app.explorer_find_sort, "RANK")
        sort_pill = f"o {sort_lbl}"
        if app.explorer_find_running:
            status_tail = " · searching…"
        else:
            reason_map = {
                "hit_cap": "hit cap",
                "dir_cap": "dir cap",
                "time_cap": "time cap",
                "depth_cap": "depth cap",
            }
            parts: list[str] = []
            if app.explorer_find_stop_reason:
                parts.append(reason_map.get(app.explorer_find_stop_reason, app.explorer_find_stop_reason))
            if app.explorer_find_skipped_mounts:
                noun = "mount" if app.explorer_find_skipped_mounts == 1 else "mounts"
                parts.append(f"{app.explorer_find_skipped_mounts} {noun} skipped")
            if app.explorer_find_stop_reason in {"dir_cap", "time_cap", "depth_cap"} and not app.explorer_find_deep:
                parts.append("Alt+D deep")
            status_tail = f" · {' · '.join(parts)}" if parts else ""
        hdr_color = pal["warn"] if (app.explorer_find_running or app.explorer_find_stop_reason) else pal["source"]
        dual_open = bool(getattr(app, "dual_open", False))
        role_used = 0
        if dual_open:
            is_a = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_txt = (
                (" PANE A · ACTIVE " if is_a else " PANE A · → TARGET ")
                if w >= 58
                else (" A·ACT " if is_a else " A→TGT ")
            )
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_a else f"bold {pal['ground']} on {pal['ready']}"
            out.append(role_txt, style=role_style)
            out.append(" ")
            role_used = len(role_txt) + 1
        if w >= 54:
            prefix_txt = f"FIND RESULTS{mode_tag} "
            out.append(prefix_txt, style=f"bold {pal['accent']}")
            meta = clip(
                f"under {root_lbl} · {len(hits)} hits · {app.explorer_find_dirs} dirs{status_tail}",
                max(10, w - role_used - len(prefix_txt) - len(sort_pill) - 2),
            ).rstrip()
            out.append(meta, style=str(hdr_color))
            used_l0 = role_used + len(prefix_txt) + len(meta)
        else:
            prefix_txt = "FIND "
            out.append(prefix_txt, style=f"bold {pal['accent']}")
            meta = clip(
                f"{len(hits)} hits ({app.explorer_find_dirs} dirs){status_tail}",
                max(10, w - role_used - len(prefix_txt) - len(sort_pill) - 2),
            ).rstrip()
            out.append(meta, style=str(hdr_color))
            used_l0 = role_used + len(prefix_txt) + len(meta)
        if w - used_l0 >= len(sort_pill) + 1:
            pad_l0 = w - used_l0 - len(sort_pill)
            out.append(" " * pad_l0)
            sx0 = used_l0 + pad_l0
            out.append("o ", style=f"bold {pal['accent']}")
            out.append(sort_lbl, style=str(pal["source"]))
            self._sort_span = (sx0, sx0 + len(sort_pill))
        out.append("\n")

        out.append("─" * w + "\n", style=str(pal["track"]))

        if not hits:
            if app.explorer_find_running:
                out.append(f"  Searching under {middle_clip_path(_single_line(app.explorer_find_root), max(12, w - 20))}…\n", style=str(pal["warn"]))
            else:
                q_clean = _single_line(app.explorer_find_query)
                scope_lbl = app.explorer_find_scope
                acts = [("Esc", "Clear"), ("Alt+F", "Scope"), ("Alt+H", "Hidden")]
                if app.explorer_find_stop_reason and not app.explorer_find_deep:
                    acts.append(("Alt+D", "Deep"))
                append_recovery_card(
                    out,
                    title="No matches found",
                    cause=f"Query '{q_clean}' ({scope_lbl}) matched 0 items.",
                    actions=acts,
                    width=w,
                    pal=pal,
                    accent_key="warn",
                )
            return out

        cap = max(1, h - 4)
        cur_idx = max(0, min(app.explorer_right_cursor, len(hits) - 1))
        start, end = _window_slice(len(hits), cur_idx, cap)
        meta_bg = f"on {pal['panel']}"
        line_y = 2
        for idx in range(start, end):
            hit = hits[idx]
            is_sel = idx == cur_idx
            is_marked = app.marked.contains(hit.path)
            self._row_indices.append((line_y, idx))
            grp = _single_line(_pinned_group_for(app, hit.folder_path))
            tag = "[DIR ]" if hit.is_dir else "[FILE]"
            badge = f" ★ {clip(grp, 9).rstrip()}" if (grp and w >= 54) else (" ★" if grp else "")
            meta_txt = "folder" if hit.is_dir else (fmt_bytes(hit.size) if hit.size is not None else "—")
            meta_w = 9
            path_w = max(10, w - 10 - meta_w - len(badge) - 2)
            rel = tail_clip(_single_line(hit.rel_path), path_w)
            prefix = "▸*" if (is_sel and is_marked) else ("▸ " if is_sel else ("* " if is_marked else "  "))
            if is_sel:
                row = clip(f"{prefix}{tag} {rel:<{path_w}} {meta_txt:>{meta_w}}{badge}", w)
                if len(row) < w:
                    row += " " * (w - len(row))
                out.append(row + "\n", style=f"bold {pal['accent']} on {pal['selected']}")
            else:
                out.append(prefix, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
                out.append(tag, style=f"bold {pal['accent']}" if hit.is_dir else f"bold {pal['source']}")
                out.append(f" {rel:<{path_w}}", style=f"bold {pal['accent']}" if is_marked else str(pal["ink"]))
                out.append(f" {meta_txt:>{meta_w}}", style=f"{pal['dim']} {meta_bg}")
                used_x = len(prefix) + len(tag) + 1 + path_w + 1 + meta_w
                if badge:
                    b_fg = f"bold {pal['accent']}" if grp == app.active_group else str(pal["source"])
                    out.append(badge, style=f"{b_fg} {meta_bg}")
                    used_x += len(badge)
                if used_x < w:
                    out.append(" " * (w - used_x), style=meta_bg)
                out.append("\n")
            line_y += 1

        if w >= 56:
            out.append("\n  p", style=f"bold {pal['accent']}")
            out.append(f" pin->{clip(_single_line(app.active_group), 10).rstrip()} · ", style=str(pal["dim"]))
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

    def _render_content_drawer(self, app: FolioApp, w: int, h: int) -> Text:
        """Render Option A streaming Content Match Drawer with elevated header & shaded metadata column."""
        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        self._row_indices = []
        self._sort_span = None
        self._col_spans = []

        hits: tuple[ContentHit, ...] = tuple(getattr(app, "explorer_content_hits", ()))
        running = bool(getattr(app, "explorer_content_running", False))
        engine = str(getattr(app, "explorer_content_engine", "") or "").upper()
        stop_reason = str(getattr(app, "explorer_content_stop_reason", "") or "")
        scanned_pdfs = int(getattr(app, "explorer_content_scanned_pdfs", 0) or 0)
        dirs_n = int(getattr(app, "explorer_content_dirs", 0) or 0)
        root_raw = str(getattr(app, "explorer_content_root", "") or app.explorer_dir)
        root_lbl = middle_clip_path(_single_line(root_raw), max(10, w - 44))
        total_hits = sum(hit.count for hit in hits)

        def _emit(row: Text) -> None:
            row.truncate(w, overflow="crop")
            out.append_text(row)
            out.append("\n")

        # Line 0: Banner & status summary
        hdr0 = Text(no_wrap=True, overflow="crop")
        dual_open = bool(getattr(app, "dual_open", False))
        if dual_open:
            is_a = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_txt = (
                (" PANE A · ACTIVE " if is_a else " PANE A · → TARGET ")
                if w >= 58
                else (" A·ACT " if is_a else " A→TGT ")
            )
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_a else f"bold {pal['ground']} on {pal['ready']}"
            hdr0.append(role_txt, style=role_style)
            hdr0.append(" ")

        eng_tag = f"[{engine}] " if engine else ""
        mode_tag = " [DEEP]" if app.explorer_find_deep else ""
        prefix_txt = f"CONTENT MATCHES {eng_tag}" if w >= 48 else f"MATCHES {eng_tag}"
        hdr0.append(prefix_txt, style=f"bold {pal['accent']}")

        reason_map = {
            "hit_cap": "hit cap",
            "dir_cap": "dir cap",
            "time_cap": "time cap",
            "depth_cap": "depth cap",
            "invalid_regex": "invalid regex",
        }
        parts: list[str] = []
        if running:
            parts.append("searching…")
        elif stop_reason:
            parts.append(reason_map.get(stop_reason, stop_reason))
        if scanned_pdfs > 0:
            parts.append(f"{scanned_pdfs} scanned PDF")
        if stop_reason in {"dir_cap", "time_cap", "depth_cap"} and not app.explorer_find_deep:
            parts.append("Alt+D deep")
        status_tail = f" · {' · '.join(parts)}" if parts else ""
        hdr_color = pal["alert"] if stop_reason == "invalid_regex" else (pal["warn"] if (running or stop_reason) else pal["source"])
        if w >= 54:
            meta0 = f"{mode_tag.strip() + ' ' if mode_tag else ''}{total_hits} hits ({len(hits)} files) · {root_lbl}{status_tail}"
        else:
            meta0 = f"{total_hits}h/{len(hits)}f ({dirs_n}d){status_tail}"
        hdr0.append(meta0, style=str(hdr_color))
        _emit(hdr0)

        # Layout widths for columns: [prefix(2)] [FILE:LINE] [ ] [MATCH EXCERPT] [ ] [HITS SIZE (shaded)]
        show_size = w >= 54
        meta_w = 13 if show_size else 5
        rem = max(12, w - 2 - meta_w - 2)
        file_w = max(12, min(32, rem // 2 if w < 64 else (rem * 42) // 100))
        snip_w = max(0, rem - file_w - 1)

        # Line 1: Full-width elevated shaded column header band
        hdr_bg = f"on {pal['elevated']}"
        hdr1 = Text(no_wrap=True, overflow="crop")
        hdr1.append("  ", style=f"{pal['dim']} {hdr_bg}")
        hdr1.append(f"{'FILE : LINE':<{file_w}}", style=f"bold {pal['accent']} {hdr_bg}")
        cx = 2 + file_w
        if snip_w >= 8:
            hdr1.append(" ", style=hdr_bg)
            hdr1.append(f"{'MATCH EXCERPT':<{snip_w}}", style=f"bold {pal['dim']} {hdr_bg}")
            cx += 1 + snip_w
        hdr1.append(" ", style=hdr_bg)
        meta_hdr = f"{'HITS':>4} {'SIZE':>7}" if show_size else f"{'HITS':>4}"
        hdr1.append(f"{meta_hdr:>{meta_w}}", style=f"bold {pal['dim']} {hdr_bg}")
        cx += 1 + meta_w
        if cx < w:
            hdr1.append(" " * (w - cx), style=hdr_bg)
        _emit(hdr1)

        # Line 2: Divider
        out.append("─" * w + "\n", style=str(pal["track"]))

        if not hits:
            if running:
                row_e = Text(f"  Searching inside files under {middle_clip_path(_single_line(root_raw), max(10, w - 32))}…", style=str(pal["warn"]), no_wrap=True, overflow="crop")
                _emit(row_e)
            elif stop_reason == "invalid_regex":
                append_recovery_card(
                    out,
                    title="Invalid regular expression",
                    cause="Regex syntax could not be compiled.",
                    actions=[("Alt+R", "Literal mode"), ("Ctrl+F", "Edit"), ("Esc", "Clear")],
                    width=w,
                    pal=pal,
                    accent_key="alert",
                )
            else:
                q_clean = _single_line(getattr(app, "explorer_content_query", ""))
                searched_n = int(getattr(app, "explorer_content_searched", 0) or 0)
                pdf_tail = f" ({scanned_pdfs} scanned PDF(s) skipped)" if scanned_pdfs > 0 else ""
                append_recovery_card(
                    out,
                    title="No content matches found",
                    cause=f"Pattern '{q_clean}' checked {searched_n:,} file(s){pdf_tail}.",
                    actions=[("Esc", "Clear"), ("Alt+R", "Regex"), ("Alt+E", "ext:"), ("Alt+D", "Deep")],
                    width=w,
                    pal=pal,
                    accent_key="warn",
                )
            return out

        cap = max(1, h - 5)
        cur_idx = max(0, min(app.explorer_right_cursor, len(hits) - 1))
        start, end = _window_slice(len(hits), cur_idx, cap)
        meta_bg = f"on {pal['panel']}"
        line_y = 3
        active_ex_idx = int(getattr(app, "content_match_cursor", 0) or 0)

        for idx in range(start, end):
            hit = hits[idx]
            is_sel = idx == cur_idx
            is_marked = app.marked.contains(hit.path)
            self._row_indices.append((line_y, idx))

            ex = None
            if hit.excerpts:
                ex_i = active_ex_idx % len(hit.excerpts) if is_sel else 0
                ex = hit.excerpts[ex_i]

            loc_tag = f":{_single_line(ex.location)}" if (ex is not None and ex.location) else ""
            if cell_len(loc_tag) > max(6, file_w // 2):
                loc_tag = _clip_cells(loc_tag, max(6, file_w // 2))
            rel_budget = max(4, file_w - cell_len(loc_tag))
            rel_txt = _tail_clip_cells(_single_line(hit.rel_path), rel_budget)
            file_cell_w = cell_len(rel_txt) + cell_len(loc_tag)
            file_pad = " " * max(0, file_w - file_cell_w)

            cnt_txt = f"{hit.count:>3}×" if hit.count < 1000 else "999+"
            sz_txt = fmt_bytes(hit.size) if hit.size is not None else "—"
            meta_cell = f"{cnt_txt:>4} {sz_txt:>7}" if show_size else f"{cnt_txt:>4}"
            meta_cell = clip(meta_cell, meta_w)
            if len(meta_cell) < meta_w:
                meta_cell = f"{meta_cell:>{meta_w}}"

            prefix = "▸*" if (is_sel and is_marked) else ("▸ " if is_sel else ("* " if is_marked else "  "))
            row = Text(no_wrap=True, overflow="crop")
            if is_sel:
                sel_bg = f"on {pal['selected']}"
                row.append(prefix, style=f"bold {pal['accent']} {sel_bg}")
                row.append(rel_txt, style=f"bold {pal['ink']} {sel_bg}")
                if loc_tag:
                    row.append(loc_tag, style=f"bold {pal['accent']} {sel_bg}")
                if file_pad:
                    row.append(file_pad, style=sel_bg)
                if snip_w >= 8:
                    row.append(" ", style=sel_bg)
                    self._append_excerpt_cell(row, ex, snip_w, pal, selected=True)
                row.append(" ", style=sel_bg)
                row.append(meta_cell, style=f"bold {pal['accent']} {sel_bg}")
                rem_pad = w - row.cell_len
                if rem_pad > 0:
                    row.append(" " * rem_pad, style=sel_bg)
            else:
                row.append(prefix, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
                row.append(rel_txt, style=f"bold {pal['accent']}" if is_marked else str(pal["source"]))
                if loc_tag:
                    row.append(loc_tag, style=str(pal["dim"]))
                if file_pad:
                    row.append(file_pad)
                if snip_w >= 8:
                    row.append(" ")
                    self._append_excerpt_cell(row, ex, snip_w, pal, selected=False)
                row.append(" ", style=meta_bg)
                row.append(meta_cell, style=f"{pal['ink']} {meta_bg}")
                rem_pad = w - row.cell_len
                if rem_pad > 0:
                    row.append(" " * rem_pad, style=meta_bg)

            _emit(row)
            line_y += 1

        foot = Text(no_wrap=True, overflow="crop")
        if w >= 60:
            foot.append("  n/N", style=f"bold {pal['accent']}")
            foot.append(" match · ", style=str(pal["dim"]))
            foot.append("↵", style=f"bold {pal['accent']}")
            foot.append(" Open · ", style=str(pal["dim"]))
            foot.append("g", style=f"bold {pal['accent']}")
            foot.append(" reveal · ", style=str(pal["dim"]))
            foot.append("Alt+R", style=f"bold {pal['accent']}")
            foot.append(" regex · ", style=str(pal["dim"]))
            foot.append("Esc", style=f"bold {pal['accent']}")
            foot.append(" clear", style=str(pal["dim"]))
        else:
            foot.append("  n/N", style=f"bold {pal['accent']}")
            foot.append(" hit · ", style=str(pal["dim"]))
            foot.append("g", style=f"bold {pal['accent']}")
            foot.append(" tree · ", style=str(pal["dim"]))
            foot.append("Esc", style=f"bold {pal['accent']}")
            foot.append(" clear", style=str(pal["dim"]))
        foot.truncate(w, overflow="crop")
        out.append_text(foot)
        return out

    @staticmethod
    def _append_excerpt_cell(
        row: Text,
        ex: object | None,
        snip_w: int,
        pal: dict[str, str],
        *,
        selected: bool,
    ) -> None:
        """Append sanitized, width-bounded match excerpt with highlighted match span."""
        base_style = f"bold {pal['ink']} on {pal['selected']}" if selected else str(pal["ink"])
        hl_style = f"bold {pal['ground']} on {pal['accent']}"
        if ex is None:
            row.append(" " * snip_w, style=base_style)
            return
        raw_txt = _single_line(str(getattr(ex, "text", "") or ""))
        cs = int(getattr(ex, "col_start", -1))
        ce = int(getattr(ex, "col_end", -1))
        if not raw_txt:
            row.append(" " * snip_w, style=base_style)
            return
        # Window excerpt around [cs, ce] using display cell width so CJK chars never push metadata off-screen (F-20)
        if cell_len(raw_txt) > snip_w:
            if 0 <= cs <= ce <= len(raw_txt):
                win_start = max(0, cs - max(2, snip_w // 6))
                prefix = "…" if win_start > 0 else ""
                body_cells = max(1, snip_w - cell_len(prefix))
                sliced_chars: list[str] = []
                used_c = 0
                for ch in raw_txt[win_start:]:
                    cw = cell_len(ch)
                    if used_c + cw > body_cells:
                        break
                    sliced_chars.append(ch)
                    used_c += cw
                disp = prefix + "".join(sliced_chars)
                shift = len(prefix) - win_start
                cs = max(len(prefix), min(len(disp), cs + shift))
                ce = max(cs, min(len(disp), ce + shift))
            else:
                disp = _clip_cells(raw_txt, snip_w)
                cs, ce = -1, -1
        else:
            disp = raw_txt

        if 0 <= cs < ce <= len(disp):
            if cs > 0:
                row.append(disp[:cs], style=base_style)
            row.append(disp[cs:ce], style=hl_style)
            if ce < len(disp):
                row.append(disp[ce:], style=base_style)
        else:
            row.append(disp, style=base_style)
        pad = snip_w - cell_len(disp)
        if pad > 0:
            row.append(" " * pad, style=base_style)

    def render(self) -> Text:
        app: FolioApp = self.app  # type: ignore[assignment]
        w = self.content_size.width if self.content_size.width > 0 else 48
        h = max(8, self.content_size.height or 24)
        if getattr(app, "explorer_content_active", False):
            return self._render_content_drawer(app, w, h)
        if app.explorer_finder_active:
            return self._render_finder(app, max(24, w), h)

        pal = app.pal
        out = Text(no_wrap=True, overflow="crop")
        self._row_indices = []
        self._sort_span = None
        self._col_spans = []
        focused = self.has_focus

        target_path = app.explorer_right_listing.path or app.explorer_dir
        target_name = _single_line(Path(target_path).name or target_path)
        files: tuple[FileItem, ...] = app.explorer_right_listing.files
        grp = _single_line(_pinned_group_for(app, target_path))
        fsort = app.explorer_file_sort
        sort_lbl = EXPLORER_SORT_LABELS.get(fsort, "A-Z")
        sort_pill = f"o {sort_lbl}"

        dual_open = bool(getattr(app, "dual_open", False))
        role_used = 0
        if dual_open:
            is_a = str(getattr(app, "dual_active_pane", "A")) == "A"
            role_txt = (
                (" PANE A · ACTIVE " if is_a else " PANE A · → TARGET ")
                if w >= 58
                else (" A·ACT " if is_a else " A→TGT ")
            )
            role_style = f"bold {pal['ground']} on {pal['accent']}" if is_a else f"bold {pal['ground']} on {pal['ready']}"
            out.append(role_txt, style=role_style)
            out.append(" ")
            role_used = len(role_txt) + 1

        out.append("FILES IN: ", style=f"bold {pal['dim']}")
        vis_tag = " [VIS]" if (getattr(app, "explorer_visual_pane", "") == "right" and getattr(app, "explorer_visual_anchor", None) is not None) else ""
        cnt_txt = f" ({len(files)}){vis_tag}"
        grp_txt = f" ★ {clip(grp, 9).rstrip()}" if grp else ""
        name_budget = max(8, w - role_used - 10 - len(cnt_txt) - len(grp_txt) - len(sort_pill) - 2)
        name_clip = clip(target_name, name_budget).rstrip()
        out.append(name_clip, style=f"bold {pal['ink']}")
        out.append(cnt_txt, style=str(pal["source"]))
        if grp_txt:
            out.append(grp_txt, style=f"bold {pal['accent']}" if grp == app.active_group else str(pal["source"]))
        used_l0 = role_used + 10 + len(name_clip) + len(cnt_txt) + len(grp_txt)
        if w - used_l0 >= len(sort_pill) + 1:
            pad_l0 = w - used_l0 - len(sort_pill)
            out.append(" " * pad_l0)
            sx0 = used_l0 + pad_l0
            out.append("o ", style=f"bold {pal['accent']}")
            out.append(sort_lbl, style=str(pal["source"]))
            self._sort_span = (sx0, sx0 + len(sort_pill))
        out.append("\n")

        show_mtime = w >= 56
        show_type = w >= 38
        size_w = 9
        mtime_w = 12 if show_mtime else 0
        type_w = 6 if show_type else 0
        name_w = max(10, w - size_w - mtime_w - type_w - 6)

        # Clickable column headers with full-width elevated shaded band (never truncated)
        hdr_bg = f"on {pal['elevated']}"
        out.append("  ", style=f"{pal['dim']} {hdr_bg}")
        cx = 2
        name_hdr = "NAME ▲" if fsort == "name_asc" else ("NAME ▼" if fsort == "name_desc" else "NAME")
        out.append(
            f"{name_hdr:<{name_w}}",
            style=f"bold {pal['accent']} {hdr_bg}" if fsort in {"name_asc", "name_desc"} else f"bold {pal['dim']} {hdr_bg}",
        )
        self._col_spans.append((cx, cx + name_w, "name_toggle"))
        cx += name_w
        if show_type:
            type_hdr = "TYPE ▲" if fsort == "type_asc" else "TYPE"
            out.append(" ", style=hdr_bg)
            cx += 1
            out.append(
                f"{type_hdr:<{type_w}}",
                style=f"bold {pal['accent']} {hdr_bg}" if fsort == "type_asc" else f"bold {pal['dim']} {hdr_bg}",
            )
            self._col_spans.append((cx, cx + type_w, "type_asc"))
            cx += type_w
        size_hdr = "SIZE ▼" if fsort == "size_desc" else "SIZE"
        out.append(" ", style=hdr_bg)
        cx += 1
        out.append(
            f"{size_hdr:>{size_w}}",
            style=f"bold {pal['accent']} {hdr_bg}" if fsort == "size_desc" else f"bold {pal['dim']} {hdr_bg}",
        )
        self._col_spans.append((cx, cx + size_w, "size_desc"))
        cx += size_w
        if show_mtime:
            mtime_hdr = "MODIFIED ▼" if fsort == "modified_desc" else "MODIFIED"
            out.append(" ", style=hdr_bg)
            cx += 1
            out.append(
                f"{mtime_hdr:>{mtime_w}}",
                style=f"bold {pal['accent']} {hdr_bg}" if fsort == "modified_desc" else f"bold {pal['dim']} {hdr_bg}",
            )
            self._col_spans.append((cx, cx + mtime_w, "modified_desc"))
            cx += mtime_w
        if cx < w:
            out.append(" " * (w - cx), style=hdr_bg)
        out.append("\n")
        out.append("─" * w + "\n", style=str(pal["track"]))

        if app.explorer_right_listing.error:
            err_clean = _single_line(app.explorer_right_listing.error)
            out.append(f"  ! {clip(err_clean, w - 4).rstrip()}\n", style=f"bold {pal['alert']}")
            return out

        if not files:
            out.append("  (No direct files in this folder)\n", style=str(pal["dim"]))
            out.append("  → drill into subfolders or / Find under root", style=str(pal["dim"]))
            return out

        cap = max(1, h - 5)
        cur_idx = max(0, min(app.explorer_right_cursor, len(files) - 1))
        start, end = _window_slice(len(files), cur_idx, cap)
        try:
            insp_focused = app.query_one("#inspector").has_focus
        except Exception:
            insp_focused = False
        soft_active = (not focused) and insp_focused and getattr(app, "_explorer_last_focus_pane", "") == "right"
        meta_bg = f"on {pal['panel']}"
        line_y = 3
        for idx in range(start, end):
            fl = files[idx]
            is_sel = focused and idx == cur_idx
            is_soft = soft_active and idx == cur_idx
            is_marked = app.marked.contains(fl.path)
            self._row_indices.append((line_y, idx))
            prefix = "▸*" if ((is_sel or is_soft) and is_marked) else ("▸ " if (is_sel or is_soft) else ("* " if is_marked else "  "))
            n_col = clip(_single_line(fl.name), name_w).rstrip()
            ftype = clip("LINK" if fl.is_link else _single_line(fl.ext), type_w).rstrip()
            size_txt = fmt_bytes(fl.size) if fl.size is not None else "—"
            mtime_txt = clip(fmt_time(fl.modified), mtime_w).rstrip() if show_mtime else ""
            if is_sel or is_soft:
                row = f"{prefix}{n_col:<{name_w}}"
                if show_type:
                    row += f" {ftype:<{type_w}}"
                row += f" {size_txt:>{size_w}}"
                if show_mtime:
                    row += f" {mtime_txt:>{mtime_w}}"
                row = clip(row, w)
                if len(row) < w:
                    row += " " * (w - len(row))
                sel_fg = pal["accent"] if is_sel else pal["ink"]
                out.append(row + "\n", style=f"bold {sel_fg} on {pal['selected']}")
            else:
                out.append(prefix, style=f"bold {pal['accent']}" if is_marked else str(pal["dim"]))
                out.append(f"{n_col:<{name_w}}", style=f"bold {pal['accent']}" if is_marked else str(pal["ink"]))
                row_x = 2 + name_w
                if show_type:
                    t_color = pal["warn"] if fl.is_link else (pal["source"] if ftype in _HIGHLIGHT_EXTS else pal["dim"])
                    out.append(f" {ftype:<{type_w}}", style=f"{t_color} {meta_bg}")
                    row_x += 1 + type_w
                out.append(f" {size_txt:>{size_w}}", style=f"{pal['ink']} {meta_bg}")
                row_x += 1 + size_w
                if show_mtime:
                    out.append(f" {mtime_txt:>{mtime_w}}", style=f"{pal['dim']} {meta_bg}")
                    row_x += 1 + mtime_w
                if row_x < w:
                    out.append(" " * (w - row_x), style=meta_bg)
                out.append("\n")
            line_y += 1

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
