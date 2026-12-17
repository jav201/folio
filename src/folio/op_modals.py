"""Modals for Copy/Move pre-flight (with Recent Destinations), Workspace Hub, and Name prompts."""
from __future__ import annotations

import stat
import threading
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Sequence

from rich.cells import cell_len
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Click, Resize
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from folio.actions import ActionError, copy_text_to_clipboard
from folio.bookmarks import ARCHIVE_GROUP, RootSummary
from folio.fileops import (
    POLICIES,
    POLICY_LABELS,
    ExtractOutcome,
    ExtractPlan,
    OperationOutcome,
    OperationPlan,
    TrashOutcome,
    ZipOutcome,
    ZipPlan,
    execute_extract,
    execute_transfer,
    execute_zip,
    plan_extract,
    plan_transfer,
    plan_zip,
    send_to_trash,
)
from folio.fs_safe import (
    PathHealthCache,
    is_network_path,
    is_valid_path_input,
    probe_dir_access,
    safe_exists,
    safe_is_dir,
    safe_resolve,
    safe_stat,
)
from folio.models import clip, fmt_bytes
from folio.places import (
    ClipboardPath,
    SmartPlace,
    _place_norm_key,
    complete_path_prefix,
)
from folio.themes import PALETTES
from folio.tools import (
    CommandRunResult,
    ToolError,
    ToolSpec,
    ToolTarget,
    build_adhoc_pwsh_spec,
    resolve_tools_for_target,
    save_user_tool,
)
from folio.widgets import _single_line, tail_clip

if TYPE_CHECKING:
    from folio.app import FolioApp


# Single-source structured keymap: (section_title, palette_role, ((key_label, description, action_name), ...))
# Every action_name is validated by unit tests against live FolioApp / FolioTree / QuickDock actions.
KEYMAP_SECTIONS: tuple[tuple[str, str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "GROUPS & ROOTS",
        "accent",
        (
            ("[ / ]", "Switch active group", "next_group"),
            ("1 - 9", "Jump to pinned slot in group", "jump_pin"),
            ("p", "Pin / unpin selected folder", "pin_toggle"),
            ("Ctrl+G", "Assign folder to a group", "assign_group"),
            ("Ctrl+O", "Workspace Hub (all groups)", "quick_jump"),
            ("Ctrl+L", "Jump to path / Smart Places", "path_jump"),
            ("a", "Open local folder by path", "add_folder"),
            ("Bksp / u", "Go up to parent folder (..)", "parent_folder"),
        ),
    ),
    (
        "NAVIGATION & FILTER",
        "source",
        (
            ("↑↓  j/k", "Move cursor (Tree or Dock)", "next_row"),
            ("←→  h/l", "Collapse/Expand · Dock: group", "expand_node"),
            ("Alt+←", "Navigate back in pane", "nav_back"),
            ("Alt+→", "Navigate forward in pane", "nav_forward"),
            ("g / G", "Jump to top / bottom of tree", "first_row"),
            ("Tab", "Cycle Dock / Tree / Dossier", "focus_next"),
            ("/", "Instant filename filter", "focus_filter"),
            ("Ctrl+F", "Content search (text/bin/doc)", "content_search"),
            ("Alt+R", "Toggle regex search mode", "toggle_search_regex"),
            ("Alt+E", "Filter search by ext: token", "focus_ext_filter"),
            ("F3 / ⇧F3", "Next / prev content match", "next_content_match"),
            ("Esc", "Clear filter/clip · back", "escape_back"),
            ("o", "Cycle sort order", "cycle_sort"),
        ),
    ),
    (
        "EXPLORER & ROOT FINDER",
        "accent",
        (
            ("f", "Toggle Workbench / Explorer", "toggle_explorer"),
            ("J", "Toggle Explorer Places rail", "toggle_explorer_places_rail"),
            ("Alt+V", "Jump to clipboard path", "jump_clipboard_path"),
            ("d", "Cycle drives & root anchors", "explorer_cycle_anchor"),
            ("Alt+F", "Finder scope (All / Dirs)", "explorer_toggle_find_scope"),
            ("Alt+D", "Toggle Finder fast/deep cap", "explorer_toggle_deep"),
            ("Alt+H", "Toggle hidden / ignored dirs", "explorer_toggle_hidden"),
            ("g", "Reveal Finder hit in Miller", "explorer_reveal_hit"),
            ("O", "Sort opposite Explorer pane", "cycle_other_explorer_sort"),
        ),
    ),
    (
        "QUICK ACTIONS & TOOLS",
        "accent",
        (
            ("y", "Copy selected / marked path(s)", "copy_path"),
            ("e", "Open file with OS default app", "open_os"),
            ("x", "Reveal in Explorer / file mgr", "reveal_fm"),
            ("!", "Open terminal in folder", "open_shell"),
            ("s", "Send to Tool / tools.json", "send_to_tool"),
            (":", "Ad-hoc cmd (Bash / Pwsh)", "adhoc_pwsh"),
            ("` / ^T", "Toggle Bash terminal drawer", "toggle_bash_drawer"),
            ("Alt+B", "Toggle Bash / PowerShell", "toggle_command_shell"),
            ("Alt+Y", "Copy Bash drawer output", "bash_copy_output"),
            ("Alt+!", "Fullscreen interactive Bash", "open_fullscreen_bash"),
            ("I", "Inspect file with loaded plugin", "plugin_inspect"),
        ),
    ),
    (
        "QUEUE & SAFE FILE OPS",
        "ready",
        (
            ("Space", "Mark+next · Shift+↑↓ range", "toggle_mark"),
            ("V / ^A", "Visual range / Select all", "toggle_visual"),
            ("X", "Clear marked queue", "clear_marks"),
            ("c / ^C", "Stage Copy in file clipboard", "copy_op"),
            ("m / ^X", "Stage Cut in file clipboard", "cut_op"),
            ("v / ^V", "Paste clipboard into folder", "paste_op"),
            ("z", "Zip marked / Extract .zip", "zip_op"),
            ("C", "Compare folders / files & export", "compare"),
            ("D / Del", "OS Trash (f / ↵ confirms)", "trash_op"),
            ("R / n / N", "Rename / New file / folder", "rename_item"),
        ),
    ),
    (
        "DUAL SPLIT & SYSTEM",
        "source",
        (
            ("S / Alt+Z", "Dual-Folder split / Pane zoom", "toggle_dual_split"),
            ("\\ / Alt↑↓", "Switch active Pane A / B", "switch_dual_pane"),
            ("t/AltT/b/w", "Theme / Polarity / Bars / Layout", "cycle_palette"),
            ("l", "Toggle Cockpit / Event Log", "toggle_log"),
            ("r/F5/^R", "Refresh folder (auto-detect on)", "rescan"),
            ("Ctrl+P", "Command palette (by name)", "command_palette"),
            ("Q / q", "Quit & cd shell / Quit", "quit_cd"),
            ("?", "Toggle this keymap reference", "help"),
        ),
    ),
)

KEYMAP_ALIAS_ACTIONS: Mapping[str, str] = MappingProxyType(
    {
        "prev_group": "next_group",
        "prev_content_match": "next_content_match",
        "new_file": "rename_item",
        "new_folder": "rename_item",
        "focus_pane_a": "switch_dual_pane",
        "focus_pane_b": "switch_dual_pane",
        "toggle_pane_zoom": "toggle_dual_split",
        "cycle_bars": "cycle_palette",
        "cycle_polarity": "cycle_palette",
        "cycle_layout_mode": "cycle_palette",
        "quit": "quit_cd",
    }
)


def _binding_key_and_action(binding: object) -> tuple[str, str]:
    if isinstance(binding, tuple):
        key = str(binding[0]) if len(binding) > 0 else ""
        action = str(binding[1]) if len(binding) > 1 else ""
    else:
        key = str(getattr(binding, "key", ""))
        action = str(getattr(binding, "action", ""))
    action_name = action.split("(", 1)[0].strip()
    return key.strip(), action_name


def _is_digit_binding_key(key: str) -> bool:
    parts = [p.strip() for p in key.split(",") if p.strip()]
    return bool(parts) and all(len(p) == 1 and p.isdigit() for p in parts)


def audit_keymap_coverage(
    app_bindings: Sequence[object],
    *,
    action_owners: Sequence[type] | None = None,
    sections: Sequence[tuple[str, str, Sequence[tuple[str, str, str]]]] = KEYMAP_SECTIONS,
    alias_map: Mapping[str, str] = KEYMAP_ALIAS_ACTIONS,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Audit live non-digit bindings against `KEYMAP_SECTIONS` and live action handlers.

    Returns sorted `(undocumented_actions, phantom_actions)`.
    """
    if action_owners is None:
        from folio.app import FolioApp
        from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane
        from folio.widgets import FolioTree, QuickDock, SecondaryFolderPane

        owners: Sequence[type] = (
            FolioApp,
            FolioTree,
            QuickDock,
            SecondaryFolderPane,
            MillerCurrentPane,
            ExplorerFilesFinderPane,
        )
    else:
        owners = action_owners

    def _has_handler(action_name: str) -> bool:
        if not action_name:
            return False
        method = f"action_{action_name}"
        return any(callable(getattr(cls, method, None)) for cls in owners)

    primary_actions: set[str] = set()
    phantom: set[str] = set()
    for _title, _role, rows in sections:
        for _key_lbl, _desc, action_name in rows:
            act = str(action_name).split("(", 1)[0].strip()
            if not act:
                continue
            if not _has_handler(act):
                phantom.add(act)
            else:
                primary_actions.add(act)

    valid_aliases: set[str] = set()
    for alias_raw, target_raw in alias_map.items():
        alias = str(alias_raw).split("(", 1)[0].strip()
        target = str(target_raw).split("(", 1)[0].strip()
        if not alias:
            continue
        if not target or target not in primary_actions:
            phantom.add(alias)
            continue
        if not _has_handler(alias):
            phantom.add(alias)
            continue
        valid_aliases.add(alias)

    documented = primary_actions | valid_aliases
    undocumented: set[str] = set()
    for binding in app_bindings:
        key, act = _binding_key_and_action(binding)
        if not act or _is_digit_binding_key(key):
            continue
        if act not in documented:
            undocumented.add(act)

    return tuple(sorted(undocumented)), tuple(sorted(phantom))


def _render_keymap_section(
    title: str,
    role: str,
    rows: Sequence[tuple[str, str, str]],
    pal: dict[str, str],
    col_w: int,
) -> list[Text]:
    """Render one color-coded keymap section into fixed-width non-wrapping Rich Text lines."""
    lines: list[Text] = []
    hdr = Text(no_wrap=True, overflow="crop")
    hdr_label = f"{title} "
    rule_len = max(2, col_w - len(hdr_label))
    hdr.append(hdr_label, style=f"bold {pal[role]}")
    hdr.append("─" * rule_len, style=str(pal["track"]))
    lines.append(hdr)

    key_w = 11
    desc_w = max(12, col_w - key_w - 2)
    for key_lbl, desc, _action in rows:
        ln = Text(no_wrap=True, overflow="crop")
        key_pad = max(0, (key_w - 1) - cell_len(key_lbl))
        ln.append(f" {key_lbl}{' ' * key_pad}", style=f"bold {pal['accent']} on {pal['elevated']}")
        ln.append("  ", style=str(pal["dim"]))
        ln.append(f"{clip(desc, desc_w):<{desc_w}}", style=str(pal["ink"]))
        lines.append(ln)
    return lines


class HelpModal(ModalScreen[None]):
    """Color-coded, responsive 2-column (120x34) / 1-column scrollable (80x24) keymap reference."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("question_mark", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
        Binding("down", "scroll_down", "Down", show=False),
        Binding("j", "scroll_down", "Down", show=False),
        Binding("up", "scroll_up", "Up", show=False),
        Binding("k", "scroll_up", "Up", show=False),
        Binding("pagedown", "page_down", "Page down", show=False),
        Binding("pageup", "page_up", "Page up", show=False),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-dialog"):
            yield Static("FOLIO · KEYMAP REFERENCE", id="modal-title")
            yield Static(
                "c/m/v: Copy/Cut/Paste · f: Expl · S: Split · ↑↓/PgUp/Dn · Esc/? close",
                id="help-subtitle",
            )
            with VerticalScroll(id="help-scroll"):
                yield Static("", id="help-body")
            with Horizontal(id="modal-buttons"):
                yield Button("esc  Close", id="close-btn", variant="primary", compact=True)

    def on_mount(self) -> None:
        self._render_keymap()

    def on_resize(self, _event: Resize) -> None:
        self._render_keymap()

    def _render_keymap(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        vw = app.size.width
        out = Text(no_wrap=True, overflow="crop")

        if vw >= 96:
            # #help-dialog inner width at 120 cols = 100 - 4(pad) - 2(border) - 2(scrollbar) = 92
            usable = max(80, min(92, vw - 12))
            col_w = (usable - 3) // 2
            left_secs = KEYMAP_SECTIONS[:3]
            right_secs = KEYMAP_SECTIONS[3:]
            left_lines: list[Text] = []
            for idx, (title, role, rows) in enumerate(left_secs):
                if idx:
                    left_lines.append(Text(""))
                left_lines.extend(_render_keymap_section(title, role, rows, pal, col_w))
            right_lines: list[Text] = []
            for idx, (title, role, rows) in enumerate(right_secs):
                if idx:
                    right_lines.append(Text(""))
                right_lines.extend(_render_keymap_section(title, role, rows, pal, col_w))

            total = max(len(left_lines), len(right_lines))
            blank_left = Text(" " * col_w)
            for i in range(total):
                if i:
                    out.append("\n")
                l_line = left_lines[i] if i < len(left_lines) else blank_left
                if l_line.cell_len < col_w:
                    padded = l_line.copy()
                    padded.append(" " * (col_w - l_line.cell_len))
                    out.append_text(padded)
                else:
                    out.append_text(l_line)
                out.append("   ")
                if i < len(right_lines):
                    out.append_text(right_lines[i])
        else:
            col_w = max(44, min(68, vw - 10))
            first = True
            for title, role, rows in KEYMAP_SECTIONS:
                if not first:
                    out.append("\n\n")
                first = False
                sec_lines = _render_keymap_section(title, role, rows, pal, col_w)
                for j, ln in enumerate(sec_lines):
                    if j:
                        out.append("\n")
                    out.append_text(ln)

        self.query_one("#help-body", Static).update(out)

    def action_scroll_down(self) -> None:
        self.query_one("#help-scroll", VerticalScroll).scroll_down(animate=False)

    def action_scroll_up(self) -> None:
        self.query_one("#help-scroll", VerticalScroll).scroll_up(animate=False)

    def action_page_down(self) -> None:
        self.query_one("#help-scroll", VerticalScroll).scroll_page_down(animate=False)

    def action_page_up(self) -> None:
        self.query_one("#help-scroll", VerticalScroll).scroll_page_up(animate=False)

    def on_button_pressed(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class OperationReviewModal(ModalScreen[OperationOutcome | None]):
    """Interactive pre-flight plan & commit dialog with BL-03 remembered Recent Destinations."""

    AUTO_FOCUS = "#op-dest"
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+c", "commit", "Commit"),
        Binding("alt+p", "cycle_policy", "Policy"),
        Binding("alt+1", "pick_quick(1)", "Dest 1", show=False),
        Binding("alt+2", "pick_quick(2)", "Dest 2", show=False),
        Binding("alt+3", "pick_quick(3)", "Dest 3", show=False),
    ]

    def __init__(self, verb: str, source_paths: list[str], initial_dest: str) -> None:
        super().__init__()
        self.verb = verb.upper()
        self.source_paths = source_paths
        self.initial_dest = initial_dest
        self.policy = "keep_both"
        self.current_plan: OperationPlan | None = None
        self._quick_dests: list[tuple[str, str]] = []  # (label, path)
        self._transfer_running = False
        self._cancel_event: threading.Event | None = None

    def compose(self) -> ComposeResult:
        app: FolioApp = self.app  # type: ignore[assignment]
        rec_dests = app.bookmarks.recent_destinations(group=app.active_group, limit=3)
        if rec_dests:
            self._quick_dests = [(d.label, d.path) for d in rec_dests]
            row_lbl = "Recent dest: "
        else:
            self._quick_dests = [(bm.label, bm.path) for bm in app.bookmarks.pins[:3]]
            row_lbl = "Quick dest:  "

        with Vertical(id="op-dialog"):
            yield Static(f"{self.verb} · REVIEW OPERATION PLAN", id="op-title", markup=False)
            yield Static("", id="op-summary", markup=False)
            with Horizontal(id="op-dest-row"):
                yield Static("Destination: ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Destination directory path", id="op-dest")
            if self._quick_dests:
                with Horizontal(id="op-pins-row"):
                    yield Static(row_lbl, id="op-pins-lbl")
                    for idx, (lbl, _path) in enumerate(self._quick_dests, start=1):
                        yield Button(Text(f"Alt+{idx} {clip(lbl, 14).rstrip()}"), id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body", markup=False)
            with Horizontal(id="op-buttons"):
                yield Button(f"Alt+C  Commit {self.verb.lower()}", id="op-commit", variant="primary", compact=True)
                yield Button("Alt+P  Policy", id="op-policy", compact=True)
                yield Button("esc  Cancel", id="op-cancel", compact=True)

    def on_mount(self) -> None:
        self._refresh_plan()

    def _refresh_plan(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        dest = self.query_one("#op-dest", Input).value
        plan = plan_transfer(self.verb, self.source_paths, dest, policy=self.policy)
        self.current_plan = plan

        summary = (
            f"{len(plan.items)} source(s) · {fmt_bytes(plan.total_bytes)} · "
            f"{plan.collision_count} collision(s) · {POLICY_LABELS[plan.policy]}"
        )
        if plan.blocked_count:
            summary += f" · {plan.blocked_count} BLOCKED"
        self.query_one("#op-summary", Static).update(summary)

        body = Text()
        body.append("01 · SOURCES\n", style=f"bold {pal['source']}")
        for item in plan.items:
            mark = "✗" if item.blocked_reason else ("!" if item.collision else "✓")
            tone = str(pal["alert"] if item.blocked_reason else pal["warn"] if item.collision else pal["ready"])
            body.append(f"  {mark} ", style=f"bold {tone}")
            body.append(f"{item.name:<28} {fmt_bytes(item.size):>9}\n", style=str(pal["ink"]))
            if item.blocked_reason:
                body.append(f"    BLOCKED: {item.blocked_reason}\n", style=f"bold {pal['alert']}")
            elif item.collision and plan.policy == "keep_both":
                body.append(f"    -> {Path(item.resolved_destination).name} (kept both)\n", style=str(pal["warn"]))
            elif item.collision and plan.policy == "skip":
                body.append("    -> skipped (already exists)\n", style=str(pal["dim"]))
            elif item.collision and plan.policy == "overwrite":
                body.append("    -> OVERWRITES existing item\n", style=f"bold {pal['alert']}")

        body.append("\n02 · DESTINATION & SPACE\n", style=f"bold {pal['source']}")
        if plan.destination_error:
            body.append(f"  ✗ {plan.destination_error}\n", style=f"bold {pal['alert']}")
        else:
            free_lbl = fmt_bytes(plan.free_bytes) if plan.free_bytes is not None else "unknown"
            body.append(f"  {plan.destination_dir}  (free: {free_lbl})\n", style=str(pal["ink"]))
            if plan.space_warning:
                body.append(f"  ! {plan.space_warning}\n", style=f"bold {pal['warn']}")

        body.append("03 · POLICY (Alt+P)  ", style=f"bold {pal['source']}")
        body.append(f"{POLICY_LABELS[plan.policy]}\n", style=f"bold {pal['accent']}")

        body.append("04 · PREFLIGHT       ", style=f"bold {pal['source']}")
        if plan.can_commit:
            overwrites = plan.collision_count if plan.policy == "overwrite" else 0
            body.append(
                f"✓ Ready to {plan.verb.lower()} {len(plan.items)} item(s) · {overwrites} overwrite(s) · 0 deletions\n",
                style=str(pal["ready"]),
            )
        else:
            body.append("✗ Resolve blocked items or destination before committing.\n", style=f"bold {pal['alert']}")

        self.query_one("#op-body", Static).update(body)
        self.query_one("#op-commit", Button).disabled = not plan.can_commit

    def on_input_changed(self, event: Input.Changed) -> None:
        if not self._transfer_running and event.input.id == "op-dest":
            self._refresh_plan()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if not self._transfer_running and event.input.id == "op-dest":
            self.action_commit()

    def action_pick_quick(self, slot: int) -> None:
        if self._transfer_running:
            return
        if 1 <= slot <= len(self._quick_dests):
            self.query_one("#op-dest", Input).value = self._quick_dests[slot - 1][1]
            self._refresh_plan()

    def action_cycle_policy(self) -> None:
        if self._transfer_running:
            return
        idx = POLICIES.index(self.policy)
        self.policy = POLICIES[(idx + 1) % len(POLICIES)]
        self._refresh_plan()

    def _update_progress(self, idx: int, total: int, name: str) -> None:
        if not self.is_mounted:
            return
        self.query_one("#op-summary", Static).update(
            f"{self.verb} running · {idx}/{total} · {clip(name, 28).rstrip()} · Esc cancels"
        )

    def _finish_transfer(self, outcome: OperationOutcome) -> None:
        self._transfer_running = False
        self._cancel_event = None
        if self.is_mounted:
            self.dismiss(outcome)

    def action_commit(self) -> None:
        if self._transfer_running or self.current_plan is None or not self.current_plan.can_commit:
            return
        plan = self.current_plan
        self._transfer_running = True
        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self.query_one("#op-dest", Input).disabled = True
        self.query_one("#op-commit", Button).disabled = True
        self.query_one("#op-policy", Button).disabled = True
        for idx in range(1, len(self._quick_dests) + 1):
            for btn in self.query(f"#qdest-{idx}"):
                btn.disabled = True
        self.query_one("#op-cancel", Button).label = "esc  Abort"
        self.query_one("#op-summary", Static).update(
            f"{self.verb} running · 0/{len(plan.items)} · Esc cancels"
        )

        def _worker() -> None:
            def _on_prog(idx: int, total: int, name: str) -> None:
                try:
                    self.app.call_from_thread(self._update_progress, idx, total, name)
                except RuntimeError:
                    pass

            outcome = execute_transfer(plan, cancel_event=cancel_event, on_progress=_on_prog)
            try:
                self.app.call_from_thread(self._finish_transfer, outcome)
            except RuntimeError:
                pass

        self.run_worker(_worker, name="folio-transfer", group="folio-transfer", thread=True, exclusive=True)

    def action_cancel(self) -> None:
        if self._transfer_running:
            if self._cancel_event is not None:
                self._cancel_event.set()
            self.query_one("#op-cancel", Button).disabled = True
            self.query_one("#op-summary", Static).update(f"Cancelling {self.verb.lower()} after current item…")
            return
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "op-commit":
            self.action_commit()
        elif bid == "op-policy":
            self.action_cycle_policy()
        elif bid == "op-cancel":
            self.action_cancel()
        elif bid.startswith("qdest-"):
            self.action_pick_quick(int(bid.split("-", 1)[1]))


class FuzzyWorkspaceHubModal(ModalScreen[str | None]):
    """Ctrl+O frecency-ranked fuzzy switcher across all groups, #auto Smart Places, archived, and offline roots."""

    AUTO_FOCUS = "#hub-query"
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("down", "list_down", "Next", show=False),
        Binding("up", "list_up", "Prev", show=False),
        Binding("alt+a", "archive_selected", "Archive"),
        Binding("alt+l", "relink_selected", "Relink"),
        Binding("alt+g", "cycle_group_filter", "Group"),
        Binding("alt+r", "rename_group", "Rename group"),
        Binding("alt+x", "dismiss_selected", "Dismiss place", show=False),
        Binding("alt+n", "add_new", "Add folder"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._visible_roots: list[RootSummary] = []
        self._visible_entries: list[tuple[str, str, RootSummary | SmartPlace | None]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="hub-dialog"):
            yield Static("WORKSPACE HUB · ALL GROUPS & FRECENCY", id="modal-title")
            yield Input(
                placeholder="Filter by name, path, #group, #auto, offline, archived · Alt+X hide · Enter opens…",
                id="hub-query",
            )
            yield Static("", id="hub-chips")
            yield OptionList(id="hub-list")
            with Horizontal(id="modal-buttons"):
                yield Button("↵ Open", id="open-btn", variant="primary", compact=True)
                yield Button("Alt+A Arch", id="arch-btn", compact=True)
                yield Button("Alt+L Link", id="relink-btn", compact=True)
                yield Button("Alt+G Grp", id="grp-btn", compact=True)
                yield Button("esc Close", id="close-btn", compact=True)

    def on_mount(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        q = self.query_one("#hub-query", Input).value.strip().casefold()
        all_roots = app.bookmarks.all_roots_by_frecency(exists_fn=app._nonblocking_root_exists)
        groups = app.bookmarks.groups()

        root_keys: set[str] = set()
        for r in all_roots:
            rk = _place_norm_key(r.path)
            if rk:
                root_keys.add(rk)
        dismissed_keys: set[str] = set()
        for dp in app.bookmarks.dismissed_places:
            if dp:
                dismissed_keys.add(dp)
                dk = _place_norm_key(dp)
                if dk:
                    dismissed_keys.add(dk)

        auto_places: list[SmartPlace] = []
        seen_places: set[str] = set()
        for sp in app.smart_places:
            if not is_valid_path_input(sp.path):
                continue
            pk = _place_norm_key(sp.path)
            if not pk or pk in root_keys or pk in dismissed_keys or pk in seen_places:
                continue
            if sp.is_remote or is_network_path(sp.path):
                if app._cached_health_state(sp.path) in {"denied", "offline"}:
                    continue
            seen_places.add(pk)
            auto_places.append(sp)

        chips = Text(no_wrap=True, overflow="crop")
        all_active = (q == "#all") or (not q.startswith("#"))
        chips.append(" #All ", style=f"bold {pal['ground']} on {pal['accent']}" if all_active else str(pal["dim"]))
        auto_active = q == "#auto"
        chips.append(" #auto ", style=f"bold {pal['ground']} on {pal['accent']}" if auto_active else str(pal["dim"]))
        for g in groups:
            clean_g = _single_line(g)
            if not clean_g or clean_g.casefold() in {"all", "auto"}:
                continue
            g_active = q == f"#{g.casefold()}"
            chips.append(
                f" #{clean_g} ",
                style=f"bold {pal['ground']} on {pal['accent']}" if g_active else str(pal["dim"]),
            )
        chips.append(
            f"  · Alt+X hide · {len(all_roots)} roots · Alt+N add · Alt+R rename",
            style=str(pal["dim"]),
        )
        self.query_one("#hub-chips", Static).update(chips)

        ol = self.query_one("#hub-list", OptionList)
        ol.clear_options()
        self._visible_roots = []
        self._visible_entries = []
        path_w = 34 if app.size.width >= 100 else 22

        include_roots = q != "#auto"
        include_places = (q in {"", "#all", "#", "#auto"}) or (
            not q.startswith("#") and q not in {"offline", "archived"}
        )

        if include_roots:
            for r in all_roots:
                clean_grp = _single_line(r.group)
                clean_lbl = _single_line(r.label)
                clean_path = _single_line(r.path)
                if q.startswith("#"):
                    tok = q[1:]
                    if tok and tok != "all" and tok not in r.group.casefold():
                        continue
                elif q == "offline":
                    if not r.offline:
                        continue
                elif q == "archived":
                    if not r.archived:
                        continue
                elif q:
                    hay = f"{clean_lbl} {clean_path} {clean_grp} {'offline' if r.offline else ''} {'archived' if r.archived else ''}".casefold()
                    if q not in hay:
                        continue
                idx = len(self._visible_entries)
                self._visible_roots.append(r)
                self._visible_entries.append(("root", r.path, r))
                row = Text(no_wrap=True, overflow="crop")
                if r.offline:
                    row.append(f"{'! OFFLINE':<10}", style=f"bold {pal['alert']}")
                elif r.archived:
                    row.append(f"{ARCHIVE_GROUP.upper():<10}", style=str(pal["dim"]))
                elif r.pinned:
                    row.append("★ ", style=f"bold {pal['accent']}")
                    row.append(f"{clip(clean_grp, 8):<8}", style=f"bold {pal['source']}")
                else:
                    row.append(f"· {clip(clean_grp, 8):<8}", style=str(pal["dim"]))
                row.append("  ")
                row.append(f"{clip(clean_lbl, 16):<16}", style=f"bold {pal['ink']}")
                row.append("  ")
                row.append(f"{tail_clip(clean_path, path_w):<{path_w}}", style=str(pal["dim"]))
                row.append(f"  {r.visits:>2}×", style=str(pal["source"]))
                ol.add_option(Option(row, id=str(idx)))

        if include_places:
            place_path_w = max(12, path_w - 6)
            for sp in auto_places:
                clean_badge = _single_line(sp.badge) or "[AUTO]"
                clean_lbl = _single_line(sp.label) or _single_line(Path(sp.path).name or sp.path)
                clean_path = _single_line(sp.path)
                clean_src = _single_line(sp.source)
                if q and q not in {"#auto", "#all", "#"}:
                    hay = f"{clean_lbl} {clean_path} {clean_badge} {clean_src} auto".casefold()
                    if q not in hay:
                        continue
                idx = len(self._visible_entries)
                self._visible_entries.append(("place", sp.path, sp))
                row = Text(no_wrap=True, overflow="crop")
                row.append("★ ", style=f"bold {pal['accent']}")
                row.append(f"{'AUTO':<8}", style=f"bold {pal['ready']}")
                row.append("  ")
                row.append(f"{clip(clean_badge, 6):<5}", style=f"bold {pal['source']}")
                row.append(" ")
                row.append(f"{clip(clean_lbl, 16):<16}", style=f"bold {pal['ink']}")
                row.append("  ")
                row.append(f"{tail_clip(clean_path, place_path_w):<{place_path_w}}", style=str(pal["dim"]))
                ol.add_option(Option(row, id=str(idx)))

        if not self._visible_entries:
            idx = len(self._visible_entries)
            self._visible_entries.append(("add", "__add__", None))
            empty_row = Text("+ Open a new local folder… (Alt+N)", style=f"bold {pal['accent']}", no_wrap=True)
            ol.add_option(Option(empty_row, id=str(idx)))
        if ol.option_count:
            ol.highlighted = 0

    def action_list_down(self) -> None:
        ol = self.query_one("#hub-list", OptionList)
        if ol.option_count and not ol.has_focus:
            ol.action_cursor_down()

    def action_list_up(self) -> None:
        ol = self.query_one("#hub-list", OptionList)
        if ol.option_count and not ol.has_focus:
            ol.action_cursor_up()

    def _highlighted_entry(self) -> tuple[str, str, RootSummary | SmartPlace | None] | None:
        if not self._visible_entries:
            return None
        ol = self.query_one("#hub-list", OptionList)
        idx = ol.highlighted
        if idx is None or idx < 0 or idx >= len(self._visible_entries):
            return self._visible_entries[0]
        return self._visible_entries[idx]

    def _highlighted_path(self) -> str | None:
        entry = self._highlighted_entry()
        if entry is None:
            return None
        return entry[1]

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "hub-query":
            self._rebuild()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "hub-query":
            chosen = self._highlighted_path()
            self.dismiss(chosen)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        oid = str(event.option.id or "")
        if oid.isdigit():
            idx = int(oid)
            if 0 <= idx < len(self._visible_entries):
                self.dismiss(self._visible_entries[idx][1])
                return
        chosen = self._highlighted_path()
        if chosen is not None:
            self.dismiss(chosen)

    def action_dismiss_selected(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        entry = self._highlighted_entry()
        if entry is None or entry[0] != "place":
            app.log_event("Select an #auto Smart Place to hide it")
            return
        app.dismiss_smart_place(entry[1])
        self._rebuild()

    def action_archive_selected(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        entry = self._highlighted_entry()
        if entry is None or entry[0] == "add":
            return
        if entry[0] != "root":
            app.log_event("Smart Places cannot be archived · press Alt+X to hide instead")
            return
        path = entry[1]
        archived = app.bookmarks.toggle_archive(path)
        verb = "Archived" if archived else "Restored"
        app.log_event(f"{verb} {_single_line(Path(path).name or path)}")
        app.refresh_surfaces()
        self._rebuild()

    def action_cycle_group_filter(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        inp = self.query_one("#hub-query", Input)
        cycle: list[str] = ["", "#auto"]
        seen: set[str] = {"", "#auto"}
        for g in app.bookmarks.groups():
            tok = f"#{g.casefold()}"
            if tok not in seen:
                seen.add(tok)
                cycle.append(f"#{g.lower()}")
        cur = inp.value.strip().casefold()
        cycle_cf = [c.casefold() for c in cycle]
        if cur in cycle_cf:
            nxt = cycle[(cycle_cf.index(cur) + 1) % len(cycle)]
        else:
            nxt = cycle[1] if len(cycle) > 1 else ""
        inp.value = nxt
        self._rebuild()

    def action_relink_selected(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        entry = self._highlighted_entry()
        if entry is None or entry[0] == "add":
            return
        if entry[0] != "root":
            app.log_event("Smart Places cannot be relinked · open or hide with Alt+X")
            return
        self.dismiss(f"__relink__:{entry[1]}")

    def action_rename_group(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        q = self.query_one("#hub-query", Input).value.strip()
        if q.casefold() == "#auto":
            app.log_event("'#auto' is a built-in Smart Places filter and cannot be renamed")
            return
        entry = self._highlighted_entry()
        target_grp = ""
        if q.startswith("#") and len(q) > 1:
            tok = q[1:].casefold()
            if tok == "all":
                if entry is not None and entry[0] == "place":
                    app.log_event("Smart Places do not belong to a user group · select a root to rename its group")
                    return
                if entry is not None and entry[0] == "root" and isinstance(entry[2], RootSummary):
                    target_grp = entry[2].group
                else:
                    target_grp = app.active_group
            else:
                for g in app.bookmarks.groups():
                    if g.casefold() == tok or tok in g.casefold():
                        target_grp = g
                        break
                if not target_grp:
                    app.log_event(f"No user group matches {_single_line(q)}")
                    return
        else:
            if entry is not None and entry[0] == "place":
                app.log_event("Smart Places do not belong to a user group · select a root to rename its group")
                return
            if entry is not None and entry[0] == "root" and isinstance(entry[2], RootSummary):
                target_grp = entry[2].group
            else:
                target_grp = app.active_group
        self.dismiss(f"__rename_group__:{target_grp}")

    def action_add_new(self) -> None:
        self.dismiss("__add__")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "open-btn":
            self.dismiss(self._highlighted_path())
        elif bid == "arch-btn":
            self.action_archive_selected()
        elif bid == "relink-btn":
            self.action_relink_selected()
        elif bid == "grp-btn":
            self.action_cycle_group_filter()
        elif bid == "add-btn":
            self.action_add_new()
        else:
            self.action_close()


class NamePromptModal(ModalScreen[str | None]):
    """Compact 1-input modal shared by Rename (`R`), New Folder (`N`), and Assign Group (`G`)."""

    AUTO_FOCUS = "#name-input"
    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(
        self,
        title: str,
        help_text: str,
        initial: str = "",
        submit_label: str = "Apply",
        placeholder: str = "Enter name",
    ) -> None:
        super().__init__()
        self._title = title
        self._help = help_text
        self._initial = initial
        self._submit_label = submit_label
        self._placeholder = placeholder

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(self._title, id="modal-title", markup=False)
            yield Static(self._help, id="modal-help", markup=False)
            yield Input(value=self._initial, placeholder=self._placeholder, id="name-input")
            yield Static("", id="modal-error", markup=False)
            with Horizontal(id="modal-buttons"):
                yield Button(Text(self._submit_label), id="apply-btn", variant="primary", compact=True)
                yield Button("esc  Cancel", id="cancel-btn", compact=True)

    def _submit(self) -> None:
        raw = self.query_one("#name-input", Input).value.strip()
        err = self.query_one("#modal-error", Static)
        if not raw:
            err.update("Name cannot be empty.")
            return
        if "/" in raw or "\\" in raw or "\0" in raw or raw in {".", ".."}:
            err.update("Use a plain name with no path separators.")
            return
        self.dismiss(raw)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "name-input":
            self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "apply-btn":
            self._submit()
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ZipCreateModal(ModalScreen[ZipOutcome | None]):
    """Pre-flight modal for bundling selected or marked items into a .zip archive."""

    AUTO_FOCUS = "#op-name"
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+c", "commit", "Create zip"),
        Binding("alt+p", "cycle_policy", "Policy"),
        Binding("alt+1", "pick_quick(1)", "Dest 1", show=False),
        Binding("alt+2", "pick_quick(2)", "Dest 2", show=False),
        Binding("alt+3", "pick_quick(3)", "Dest 3", show=False),
    ]

    def __init__(self, source_paths: list[str], initial_name: str, initial_dest: str) -> None:
        super().__init__()
        self.source_paths = source_paths
        self.initial_name = initial_name
        self.initial_dest = initial_dest
        self.policy = "keep_both"
        self.current_plan: ZipPlan | None = None
        self._quick_dests: list[tuple[str, str]] = []
        self._transfer_running = False
        self._cancel_event: threading.Event | None = None

    def compose(self) -> ComposeResult:
        app: FolioApp = self.app  # type: ignore[assignment]
        rec_dests = app.bookmarks.recent_destinations(group=app.active_group, limit=3)
        if rec_dests:
            self._quick_dests = [(d.label, d.path) for d in rec_dests]
            row_lbl = "Recent dest: "
        else:
            self._quick_dests = [(bm.label, bm.path) for bm in app.bookmarks.pins[:3]]
            row_lbl = "Quick dest:  "

        with Vertical(id="op-dialog"):
            yield Static("ZIP · CREATE ARCHIVE", id="op-title", markup=False)
            yield Static("", id="op-summary", markup=False)
            with Horizontal(id="op-name-row"):
                yield Static("Archive:     ", id="op-name-lbl")
                yield Input(value=self.initial_name, placeholder="archive_name.zip", id="op-name")
            with Horizontal(id="op-dest-row"):
                yield Static("Destination: ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Destination directory path", id="op-dest")
            if self._quick_dests:
                with Horizontal(id="op-pins-row"):
                    yield Static(row_lbl, id="op-pins-lbl")
                    for idx, (lbl, _path) in enumerate(self._quick_dests, start=1):
                        yield Button(Text(f"Alt+{idx} {clip(lbl, 14).rstrip()}"), id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body", markup=False)
            with Horizontal(id="op-buttons"):
                yield Button("Alt+C  Create .zip", id="op-commit", variant="primary", compact=True)
                yield Button("Alt+P  Policy", id="op-policy", compact=True)
                yield Button("esc  Cancel", id="op-cancel", compact=True)

    def on_mount(self) -> None:
        self._refresh_plan()

    def _refresh_plan(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        name = self.query_one("#op-name", Input).value
        dest = self.query_one("#op-dest", Input).value
        plan = plan_zip(self.source_paths, dest, name, policy=self.policy)
        self.current_plan = plan

        summary = f"{len(plan.sources)} source(s) · {fmt_bytes(plan.total_bytes)} · {POLICY_LABELS[plan.policy]}"
        if plan.collision:
            summary += " · collision"
        self.query_one("#op-summary", Static).update(summary)

        body = Text()
        body.append("01 · SOURCES TO ARCHIVE\n", style=f"bold {pal['source']}")
        for item in plan.sources:
            body.append("  ✓ ", style=f"bold {pal['ready']}")
            body.append(f"{clip(item.name, 30):<30} {fmt_bytes(item.size):>9}\n", style=str(pal["ink"]))

        body.append("\n02 · OUTPUT ARCHIVE\n", style=f"bold {pal['source']}")
        if plan.name_error:
            body.append(f"  ✗ {plan.name_error}\n", style=f"bold {pal['alert']}")
        elif plan.destination_error:
            body.append(f"  ✗ {plan.destination_error}\n", style=f"bold {pal['alert']}")
        elif plan.blocked_reason:
            body.append(f"  ✗ {plan.blocked_reason}\n", style=f"bold {pal['alert']}")
        else:
            body.append(f"  {plan.resolved_archive}\n", style=str(pal["ink"]))
            if plan.collision and plan.policy == "keep_both":
                body.append(f"  ! Exists -> writes {plan.archive_name} (kept both)\n", style=str(pal["warn"]))
            elif plan.collision and plan.policy == "skip":
                body.append("  ! Exists -> will skip without modifying\n", style=str(pal["dim"]))
            elif plan.collision and plan.policy == "overwrite":
                body.append("  ! Exists -> OVERWRITES existing archive\n", style=f"bold {pal['alert']}")
            if plan.space_warning:
                body.append(f"  ! {plan.space_warning}\n", style=f"bold {pal['warn']}")

        body.append("\n03 · SAFETY PREFLIGHT\n", style=f"bold {pal['source']}")
        if plan.can_commit:
            body.append("  ✓ Atomic temp-file write · symlinks skipped · Esc aborts cleanly\n", style=str(pal["ready"]))
        else:
            body.append("  ✗ Fix archive name or destination before committing.\n", style=f"bold {pal['alert']}")

        self.query_one("#op-body", Static).update(body)
        self.query_one("#op-commit", Button).disabled = not plan.can_commit

    def on_input_changed(self, event: Input.Changed) -> None:
        if not self._transfer_running and event.input.id in {"op-name", "op-dest"}:
            self._refresh_plan()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if not self._transfer_running and event.input.id in {"op-name", "op-dest"}:
            self.action_commit()

    def action_pick_quick(self, slot: int) -> None:
        if self._transfer_running:
            return
        if 1 <= slot <= len(self._quick_dests):
            self.query_one("#op-dest", Input).value = self._quick_dests[slot - 1][1]
            self._refresh_plan()

    def action_cycle_policy(self) -> None:
        if self._transfer_running:
            return
        idx = POLICIES.index(self.policy)
        self.policy = POLICIES[(idx + 1) % len(POLICIES)]
        self._refresh_plan()

    def _update_progress(self, idx: int, total: int, name: str) -> None:
        if self.is_mounted:
            self.query_one("#op-summary", Static).update(
                f"ZIP running · {idx}/{total} · {clip(name, 28).rstrip()} · Esc cancels"
            )

    def _finish(self, outcome: ZipOutcome) -> None:
        self._transfer_running = False
        self._cancel_event = None
        if self.is_mounted:
            self.dismiss(outcome)

    def action_commit(self) -> None:
        if self._transfer_running or self.current_plan is None or not self.current_plan.can_commit:
            return
        plan = self.current_plan
        self._transfer_running = True
        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self.query_one("#op-name", Input).disabled = True
        self.query_one("#op-dest", Input).disabled = True
        self.query_one("#op-commit", Button).disabled = True
        self.query_one("#op-policy", Button).disabled = True
        for idx in range(1, len(self._quick_dests) + 1):
            for btn in self.query(f"#qdest-{idx}"):
                btn.disabled = True
        self.query_one("#op-cancel", Button).label = "esc  Abort"
        self.query_one("#op-summary", Static).update("ZIP running · scanning entries · Esc cancels")

        def _worker() -> None:
            def _on_prog(idx: int, total: int, name: str) -> None:
                try:
                    self.app.call_from_thread(self._update_progress, idx, total, name)
                except RuntimeError:
                    pass

            outcome = execute_zip(plan, cancel_event=cancel_event, on_progress=_on_prog)
            try:
                self.app.call_from_thread(self._finish, outcome)
            except RuntimeError:
                pass

        self.run_worker(_worker, name="folio-zip", group="folio-transfer", thread=True, exclusive=True)

    def action_cancel(self) -> None:
        if self._transfer_running:
            if self._cancel_event is not None:
                self._cancel_event.set()
            self.query_one("#op-cancel", Button).disabled = True
            self.query_one("#op-summary", Static).update("Cancelling zip · discarding temp archive…")
            return
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "op-commit":
            self.action_commit()
        elif bid == "op-policy":
            self.action_cycle_policy()
        elif bid == "op-cancel":
            self.action_cancel()
        elif bid.startswith("qdest-"):
            self.action_pick_quick(int(bid.split("-", 1)[1]))


class ZipExtractModal(ModalScreen[ExtractOutcome | None]):
    """Pre-flight modal for safely extracting a .zip archive (Zip Slip guarded)."""

    AUTO_FOCUS = "#op-dest"
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+c", "commit", "Extract"),
        Binding("alt+p", "cycle_policy", "Policy"),
        Binding("alt+1", "pick_quick(1)", "Dest 1", show=False),
        Binding("alt+2", "pick_quick(2)", "Dest 2", show=False),
        Binding("alt+3", "pick_quick(3)", "Dest 3", show=False),
    ]

    def __init__(self, archive_path: str, initial_dest: str) -> None:
        super().__init__()
        self.archive_path = archive_path
        self.initial_dest = initial_dest
        self.policy = "keep_both"
        self.current_plan: ExtractPlan | None = None
        self._quick_dests: list[tuple[str, str]] = []
        self._transfer_running = False
        self._cancel_event: threading.Event | None = None

    def compose(self) -> ComposeResult:
        app: FolioApp = self.app  # type: ignore[assignment]
        rec_dests = app.bookmarks.recent_destinations(group=app.active_group, limit=3)
        if rec_dests:
            self._quick_dests = [(d.label, d.path) for d in rec_dests]
            row_lbl = "Recent dest: "
        else:
            self._quick_dests = [(bm.label, bm.path) for bm in app.bookmarks.pins[:3]]
            row_lbl = "Quick dest:  "

        with Vertical(id="op-dialog"):
            yield Static(f"EXTRACT ZIP · {clip(Path(self.archive_path).name, 46).rstrip()}", id="op-title", markup=False)
            yield Static("", id="op-summary", markup=False)
            with Horizontal(id="op-dest-row"):
                yield Static("Extract to:  ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Target directory path", id="op-dest")
            if self._quick_dests:
                with Horizontal(id="op-pins-row"):
                    yield Static(row_lbl, id="op-pins-lbl")
                    for idx, (lbl, _path) in enumerate(self._quick_dests, start=1):
                        yield Button(Text(f"Alt+{idx} {clip(lbl, 14).rstrip()}"), id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body", markup=False)
            with Horizontal(id="op-buttons"):
                yield Button("Alt+C  Extract here", id="op-commit", variant="primary", compact=True)
                yield Button("Alt+P  Policy", id="op-policy", compact=True)
                yield Button("esc  Cancel", id="op-cancel", compact=True)

    def on_mount(self) -> None:
        self._refresh_plan()

    def _refresh_plan(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        dest = self.query_one("#op-dest", Input).value
        plan = plan_extract(self.archive_path, dest, policy=self.policy)
        self.current_plan = plan

        summary = f"{plan.entry_count} file(s) · {fmt_bytes(plan.total_uncompressed)} uncompressed · {POLICY_LABELS[plan.policy]}"
        self.query_one("#op-summary", Static).update(summary)

        body = Text()
        body.append("01 · ARCHIVE INSPECTION\n", style=f"bold {pal['source']}")
        if plan.archive_error:
            body.append(f"  ✗ {plan.archive_error}\n", style=f"bold {pal['alert']}")
        else:
            body.append(f"  Archive:      {plan.archive_path}\n", style=str(pal["ink"]))
            body.append(f"  Entries:      {plan.entry_count:,} file(s) · {fmt_bytes(plan.total_uncompressed)}\n", style=str(pal["ink"]))
            if plan.encrypted_count:
                body.append(f"  ! Encrypted:  {plan.encrypted_count:,} member(s) require password (will skip)\n", style=f"bold {pal['warn']}")
            if plan.unsafe_entries:
                body.append(f"  ✗ BLOCKED:    {len(plan.unsafe_entries)} unsafe path traversal member(s) (Zip Slip)\n", style=f"bold {pal['alert']}")

        body.append("\n02 · TARGET DIRECTORY\n", style=f"bold {pal['source']}")
        if plan.destination_error:
            body.append(f"  ✗ {plan.destination_error}\n", style=f"bold {pal['alert']}")
        else:
            tag = " (will create folder)" if plan.will_create_dir else ""
            body.append(f"  {plan.destination_dir}{tag}\n", style=str(pal["ink"]))
            free_lbl = fmt_bytes(plan.free_bytes) if plan.free_bytes is not None else "unknown"
            body.append(f"  Free space: {free_lbl}\n", style=str(pal["dim"]))
            if plan.space_warning:
                body.append(f"  ! {plan.space_warning}\n", style=f"bold {pal['warn']}")

        body.append("\n03 · SAFETY PREFLIGHT\n", style=f"bold {pal['source']}")
        if plan.can_commit:
            body.append("  ✓ Zip Slip guard verified · Esc aborts cleanly\n", style=str(pal["ready"]))
        else:
            body.append("  ✗ Cannot extract this archive to the chosen destination.\n", style=f"bold {pal['alert']}")

        self.query_one("#op-body", Static).update(body)
        self.query_one("#op-commit", Button).disabled = not plan.can_commit

    def on_input_changed(self, event: Input.Changed) -> None:
        if not self._transfer_running and event.input.id == "op-dest":
            self._refresh_plan()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if not self._transfer_running and event.input.id == "op-dest":
            self.action_commit()

    def action_pick_quick(self, slot: int) -> None:
        if self._transfer_running:
            return
        if 1 <= slot <= len(self._quick_dests):
            base = self._quick_dests[slot - 1][1]
            self.query_one("#op-dest", Input).value = str(Path(base) / Path(self.archive_path).stem)
            self._refresh_plan()

    def action_cycle_policy(self) -> None:
        if self._transfer_running:
            return
        idx = POLICIES.index(self.policy)
        self.policy = POLICIES[(idx + 1) % len(POLICIES)]
        self._refresh_plan()

    def _update_progress(self, idx: int, total: int, name: str) -> None:
        if self.is_mounted:
            self.query_one("#op-summary", Static).update(
                f"EXTRACT running · {idx}/{total} · {clip(name, 28).rstrip()} · Esc cancels"
            )

    def _finish(self, outcome: ExtractOutcome) -> None:
        self._transfer_running = False
        self._cancel_event = None
        if self.is_mounted:
            self.dismiss(outcome)

    def action_commit(self) -> None:
        if self._transfer_running or self.current_plan is None or not self.current_plan.can_commit:
            return
        plan = self.current_plan
        self._transfer_running = True
        cancel_event = threading.Event()
        self._cancel_event = cancel_event

        self.query_one("#op-dest", Input).disabled = True
        self.query_one("#op-commit", Button).disabled = True
        self.query_one("#op-policy", Button).disabled = True
        for idx in range(1, len(self._quick_dests) + 1):
            for btn in self.query(f"#qdest-{idx}"):
                btn.disabled = True
        self.query_one("#op-cancel", Button).label = "esc  Abort"
        self.query_one("#op-summary", Static).update(f"EXTRACT running · 0/{plan.entry_count} · Esc cancels")

        def _worker() -> None:
            def _on_prog(idx: int, total: int, name: str) -> None:
                try:
                    self.app.call_from_thread(self._update_progress, idx, total, name)
                except RuntimeError:
                    pass

            outcome = execute_extract(plan, cancel_event=cancel_event, on_progress=_on_prog)
            try:
                self.app.call_from_thread(self._finish, outcome)
            except RuntimeError:
                pass

        self.run_worker(_worker, name="folio-extract", group="folio-transfer", thread=True, exclusive=True)

    def action_cancel(self) -> None:
        if self._transfer_running:
            if self._cancel_event is not None:
                self._cancel_event.set()
            self.query_one("#op-cancel", Button).disabled = True
            self.query_one("#op-summary", Static).update("Cancelling extract after current entry…")
            return
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "op-commit":
            self.action_commit()
        elif bid == "op-policy":
            self.action_cycle_policy()
        elif bid == "op-cancel":
            self.action_cancel()
        elif bid.startswith("qdest-"):
            self.action_pick_quick(int(bid.split("-", 1)[1]))


class TrashConfirmModal(ModalScreen[TrashOutcome | None]):
    """Pre-flight confirmation for moving selected/marked items to OS Recycle Bin / Trash.

    Ergonomic adjacent-key confirmation prevents accidental double-tap deletion:
    - Trigger with `D` -> confirm with adjacent `f` (or `y` / `Enter` / `Alt+D`)
    - Trigger with `Delete` -> confirm with nearby `Enter` (or `f` / `y`)
    - Pressing `D`, `Delete`, or `Space` again does nothing; `Esc` or `n` cancels.
    """

    AUTO_FOCUS = "#op-scroll"
    CSS = """
    TrashConfirmModal #op-dialog { border: heavy $alert; }
    TrashConfirmModal #op-title { color: $alert; }
    TrashConfirmModal #op-scroll:focus { border-left: heavy $alert; }
    TrashConfirmModal #op-commit.-error { background: $alert; color: $ground; text-style: bold; }
    TrashConfirmModal #op-commit.-error:focus { background: $alert; color: $ground; text-style: bold underline; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("n", "cancel", "Cancel", show=False),
        Binding("f", "commit", "Confirm Trash"),
        Binding("y", "commit", "Confirm Trash", show=False),
        Binding("enter", "commit", "Confirm Trash", show=False),
        Binding("alt+d", "commit", "Confirm Trash", show=False),
    ]

    def __init__(self, source_paths: list[str]) -> None:
        super().__init__()
        self.source_paths = source_paths
        self._transfer_running = False

    def compose(self) -> ComposeResult:
        with Vertical(id="op-dialog"):
            yield Static("DELETE · MOVE TO OS RECYCLE BIN / TRASH", id="op-title", markup=False)
            yield Static(
                f"{len(self.source_paths)} item(s) · press f / y / Enter to confirm · Esc / n to cancel",
                id="op-summary",
                markup=False,
            )
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body", markup=False)
            with Horizontal(id="op-buttons"):
                yield Button("f / ↵  Confirm Trash", id="op-commit", variant="error", compact=True)
                yield Button("Esc / n  Cancel", id="op-cancel", compact=True)

    def on_mount(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        body = Text()
        body.append("ITEMS TO MOVE TO OS TRASH\n", style=f"bold {pal['alert']}")
        for raw in self.source_paths:
            p = Path(raw)
            kind = "DIR " if (p.is_dir() and not p.is_symlink()) else "FILE"
            body.append(f"  ! [{kind}] ", style=f"bold {pal['alert']}")
            body.append(f"{p.name}\n", style=str(pal["ink"]))
            body.append(f"    {raw}\n", style=str(pal["dim"]))
        body.append("\nCONFIRM & SAFETY\n", style=f"bold {pal['source']}")
        body.append(
            "  ✓ Press f (next to D), y, or Enter to confirm · Esc / n cancels.\n"
            "  ✓ Uses Windows Recycle Bin (FOF_ALLOWUNDO) / Linux Trash (gio / XDG).\n"
            "  ✓ Permanent rm is never performed by folio.\n",
            style=str(pal["ready"]),
        )
        self.query_one("#op-body", Static).update(body)

    def _finish(self, outcome: TrashOutcome) -> None:
        self._transfer_running = False
        if self.is_mounted:
            self.dismiss(outcome)

    def action_commit(self) -> None:
        if self._transfer_running:
            return
        self._transfer_running = True
        self.query_one("#op-commit", Button).disabled = True
        self.query_one("#op-cancel", Button).disabled = True
        self.query_one("#op-summary", Static).update("Moving item(s) to OS Trash…")

        def _worker() -> None:
            outcome = send_to_trash(self.source_paths)
            try:
                self.app.call_from_thread(self._finish, outcome)
            except RuntimeError:
                pass

        self.run_worker(_worker, name="folio-trash", group="folio-transfer", thread=True, exclusive=True)

    def action_cancel(self) -> None:
        if not self._transfer_running:
            self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "op-commit":
            self.action_commit()
        else:
            self.action_cancel()


class ToolLauncherModal(ModalScreen[ToolSpec | str | None]):
    """`s` / `:` Send-To & PowerShell modal: saved tools, `> alias` ad-hoc runner, MRU history & Alt+S save."""

    AUTO_FOCUS = "#hub-query"
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("down", "list_down", "Next", show=False),
        Binding("up", "list_up", "Prev", show=False),
        Binding("alt+m", "toggle_adhoc_mode", "Mode"),
        Binding("alt+s", "save_adhoc", "Save"),
        Binding("alt+e", "edit_tools", "Edit tools.json"),
    ]

    def __init__(self, target: ToolTarget, tools_path: Path | None = None, *, initial_query: str = "") -> None:
        super().__init__()
        self.target = target
        self.tools_path = tools_path
        self._initial_query = initial_query
        self.adhoc_mode = "capture"  # "capture" | "interactive"
        self._all_tools: list[ToolSpec] = []
        self._visible_tools: list[ToolSpec] = []
        self._tools_err = ""
        self._status_flash = ""

    def compose(self) -> ComposeResult:
        tgt_lbl = (
            f"{len(self.target.marked)} marked item(s)"
            if self.target.marked
            else f"{self.target.kind}: {clip(self.target.name, 36).rstrip()}"
        )
        heading = "POWERSHELL COMMAND" if self._initial_query.startswith(">") else "SEND TO / RUN TOOL"
        with Vertical(id="hub-dialog"):
            yield Static(f"{heading} · {tgt_lbl}", id="modal-title", markup=False)
            yield Input(
                value=self._initial_query,
                placeholder="Filter tools, or '> alias' / '> Get-Content {path} -Tail 40' · ↑↓ select…",
                id="hub-query",
            )
            yield Static("", id="hub-chips")
            yield OptionList(id="hub-list")
            with Horizontal(id="modal-buttons"):
                yield Button("Enter Run", id="run-btn", variant="primary", compact=True)
                yield Button("Alt+M Mode", id="mode-btn", compact=True)
                yield Button("Alt+S Save", id="save-btn", compact=True)
                yield Button("Alt+E Edit", id="edit-btn", compact=True)
                yield Button("esc Close", id="close-btn", compact=True)

    def on_mount(self) -> None:
        self._all_tools, self._tools_err = resolve_tools_for_target(
            self.target,
            tools_path=self.tools_path,
        )
        inp = self.query_one("#hub-query", Input)
        inp.cursor_position = len(inp.value)
        self._rebuild()

    def _rebuild(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        raw_q = self.query_one("#hub-query", Input).value.strip()
        q = raw_q.casefold()

        chips = Text(no_wrap=True, overflow="crop")
        if self._tools_err:
            chips.append(f"! {clip(self._tools_err, 36).rstrip()}  ", style=f"bold {pal['alert']}")
        elif self._status_flash:
            chips.append(f"✓ {clip(self._status_flash, 36).rstrip()}  ", style=f"bold {pal['ready']}")
        chips.append(f" {len(self._all_tools)} tools ", style=f"bold {pal['ground']} on {pal['source']}")
        chips.append(" · '>' mode: ", style=str(pal["dim"]))
        chips.append(f" {self.adhoc_mode.upper()} ", style=f"bold {pal['ground']} on {pal['accent']}")
        chips.append(" · {path} {dir} {marked}", style=str(pal["dim"]))
        self.query_one("#hub-chips", Static).update(chips)

        ol = self.query_one("#hub-list", OptionList)
        ol.clear_options()
        self._visible_tools = []

        if raw_q.startswith(">"):
            cmd_part = raw_q[1:].strip()
            history = app.bookmarks.recent_commands
            m_tag = self.adhoc_mode[:4].upper()
            if cmd_part:
                spec = build_adhoc_pwsh_spec(
                    cmd_part,
                    mode=self.adhoc_mode,
                    use_marked=bool(self.target.marked),
                )
                self._visible_tools.append(spec)
                arg_hint = "inline tokens" if not spec.args else ("{marked}" if self.target.marked else self.target.name)
                row = Text(no_wrap=True, overflow="crop")
                row.append(f"[PS {m_tag}]", style=f"bold {pal['accent']}")
                row.append(f"   {clip(cmd_part, 36):<36}  ", style=f"bold {pal['ink']}")
                row.append(f"({clip(arg_hint, 22).rstrip()})", style=str(pal["dim"]))
                ol.add_option(Option(row, id="0"))
                for h_cmd in history:
                    if cmd_part.casefold() in h_cmd.casefold() and h_cmd.casefold() != cmd_part.casefold():
                        h_spec = build_adhoc_pwsh_spec(
                            h_cmd,
                            mode=self.adhoc_mode,
                            use_marked=bool(self.target.marked),
                        )
                        idx = len(self._visible_tools)
                        self._visible_tools.append(h_spec)
                        hrow = Text(no_wrap=True, overflow="crop")
                        hrow.append(f"[HIST {m_tag}]", style=f"bold {pal['warn']}")
                        hrow.append(f" {clip(h_cmd, 54)}", style=str(pal["ink"]))
                        ol.add_option(Option(hrow, id=str(idx)))
            elif history:
                for h_cmd in history:
                    h_spec = build_adhoc_pwsh_spec(
                        h_cmd,
                        mode=self.adhoc_mode,
                        use_marked=bool(self.target.marked),
                    )
                    idx = len(self._visible_tools)
                    self._visible_tools.append(h_spec)
                    hrow = Text(no_wrap=True, overflow="crop")
                    hrow.append(f"[HIST {m_tag}]", style=f"bold {pal['warn']}")
                    hrow.append(f" {clip(h_cmd, 54)}", style=str(pal["ink"]))
                    ol.add_option(Option(hrow, id=str(idx)))
            else:
                hint_row = Text(
                    "Type PowerShell alias or pipeline (e.g. > my-alias · > Get-Content {path} -Tail 40)",
                    style=str(pal["dim"]),
                    no_wrap=True,
                    overflow="crop",
                )
                ol.add_option(Option(hint_row, id="__hint__"))
            if ol.option_count:
                ol.highlighted = 0
            return

        for spec in self._all_tools:
            if q:
                hay = f"{spec.label} {spec.command} {' '.join(spec.argv)} {spec.kind} {spec.mode} {spec.description}".casefold()
                if q not in hay:
                    continue
            idx = len(self._visible_tools)
            self._visible_tools.append(spec)
            mode_tag = {"capture": "CAPT", "interactive": "TERM", "detached": "GUI "}.get(spec.mode, "RUN ")
            kind_tag = {"pwsh_alias": "PS", "ps1": "PS1", "argv": "CLI"}.get(spec.kind, "CMD")
            badge_color = pal["accent"] if spec.kind in {"pwsh_alias", "ps1"} else pal["source"]
            desc = spec.description or spec.command or " ".join(spec.argv)
            trow = Text(no_wrap=True, overflow="crop")
            trow.append("★" if not spec.builtin else " ", style=f"bold {pal['ready']}")
            trow.append(f"[{kind_tag:<3} {mode_tag}]", style=f"bold {badge_color}")
            trow.append(f"  {clip(spec.label, 28):<28}  ", style=f"bold {pal['ink']}")
            trow.append(clip(desc, 34).rstrip(), style=str(pal["dim"]))
            ol.add_option(Option(trow, id=str(idx)))

        if not self._visible_tools:
            empty_row = Text(
                "+ Edit tools.json to add your PowerShell aliases & scripts (Alt+E)",
                style=f"bold {pal['accent']}",
                no_wrap=True,
            )
            ol.add_option(Option(empty_row, id="__edit_tools__"))
        if ol.option_count:
            ol.highlighted = 0

    def action_list_down(self) -> None:
        ol = self.query_one("#hub-list", OptionList)
        if ol.option_count and not ol.has_focus:
            ol.action_cursor_down()

    def action_list_up(self) -> None:
        ol = self.query_one("#hub-list", OptionList)
        if ol.option_count and not ol.has_focus:
            ol.action_cursor_up()

    def _selected_result(self) -> ToolSpec | str | None:
        ol = self.query_one("#hub-list", OptionList)
        idx = ol.highlighted
        if idx is None or idx < 0:
            idx = 0
        if idx < len(self._visible_tools):
            return self._visible_tools[idx]
        if not self._visible_tools:
            raw_q = self.query_one("#hub-query", Input).value.strip()
            if not raw_q.startswith(">"):
                return "__edit_tools__"
        return None

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "hub-query":
            self._status_flash = ""
            self._rebuild()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "hub-query":
            chosen = self._selected_result()
            if chosen is not None:
                self.dismiss(chosen)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        oid = str(event.option.id or "")
        if oid == "__edit_tools__":
            self.dismiss("__edit_tools__")
            return
        if oid.isdigit():
            i = int(oid)
            if 0 <= i < len(self._visible_tools):
                self.dismiss(self._visible_tools[i])

    def action_toggle_adhoc_mode(self) -> None:
        self.adhoc_mode = "interactive" if self.adhoc_mode == "capture" else "capture"
        self._rebuild()

    def action_save_adhoc(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        chosen = self._selected_result()
        if not isinstance(chosen, ToolSpec) or not chosen.id.startswith("__adhoc_pwsh__"):
            self._status_flash = "Type '> cmd' first to save"
            self._rebuild()
            return
        try:
            saved_path = save_user_tool(chosen, tools_path=self.tools_path)
        except ToolError as exc:
            self._tools_err = str(exc)
            app.log_event(str(exc), severity="error")
        else:
            self._tools_err = ""
            self._status_flash = f"Saved to {saved_path.name}"
            self._all_tools, self._tools_err = resolve_tools_for_target(self.target, tools_path=self.tools_path)
            app.log_event(f"Saved '{chosen.command}' to {saved_path}")
        self._rebuild()

    def action_edit_tools(self) -> None:
        self.dismiss("__edit_tools__")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "run-btn":
            chosen = self._selected_result()
            if chosen is not None:
                self.dismiss(chosen)
        elif bid == "mode-btn":
            self.action_toggle_adhoc_mode()
        elif bid == "save-btn":
            self.action_save_adhoc()
        elif bid == "edit-btn":
            self.action_edit_tools()
        else:
            self.action_close()


class CommandOutputModal(ModalScreen[None]):
    """Displays captured stdout, stderr, and exit code from a `capture` mode tool run."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("enter", "close", "Close", show=False),
        Binding("alt+y", "copy_output", "Copy output"),
    ]

    def __init__(self, result: CommandRunResult) -> None:
        super().__init__()
        self.result = result

    def compose(self) -> ComposeResult:
        r = self.result
        status = (
            "TIMED OUT"
            if r.timed_out
            else (f"ERROR · {r.error}" if r.error else (f"✓ exit 0" if r.returncode == 0 else f"✗ exit {r.returncode}"))
        )
        with Vertical(id="op-dialog"):
            yield Static(f"OUTPUT · {clip(r.tool_label, 54).rstrip()}", id="op-title", markup=False)
            yield Static(f"{status} · cwd: {clip(r.cwd, 52).rstrip()}", id="op-summary", markup=False)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body", markup=False)
            with Horizontal(id="op-buttons"):
                yield Button("Alt+Y  Copy output", id="copy-out-btn", compact=True)
                yield Button("esc  Close", id="close-btn", variant="primary", compact=True)

    def on_mount(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        r = self.result
        body = Text()
        body.append("COMMAND\n", style=f"bold {pal['source']}")
        body.append(f"  {' '.join(r.argv)}\n\n", style=str(pal["dim"]))
        if r.error:
            body.append(f"ERROR\n  {r.error}\n\n", style=f"bold {pal['alert']}")
        if r.stdout.strip():
            body.append("STDOUT\n", style=f"bold {pal['ready']}")
            body.append(r.stdout.rstrip() + "\n\n", style=str(pal["ink"]))
        if r.stderr.strip():
            body.append("STDERR\n", style=f"bold {pal['alert']}")
            body.append(r.stderr.rstrip() + "\n", style=str(pal["warn"]))
        if not r.stdout.strip() and not r.stderr.strip() and not r.error:
            body.append("(no output produced)\n", style=str(pal["dim"]))
        self.query_one("#op-body", Static).update(body)

    def action_copy_output(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        text = self.result.stdout.strip() or self.result.stderr.strip() or self.result.error
        if not text:
            app.log_event("No command output to copy", severity="warning")
            return
        try:
            copy_text_to_clipboard(text)
        except ActionError as exc:
            app.log_event(f"Copy output failed · {exc}", severity="error")
        else:
            app.log_event(f"Copied {len(text):,} chars of command output")

    def action_close(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "copy-out-btn":
            self.action_copy_output()
        else:
            self.action_close()


def _looks_like_path(raw: str) -> bool:
    """Return True if raw input looks like a filesystem or UNC path rather than a fuzzy query."""
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    if not s:
        return False
    if s.startswith(("/", "\\", "~", ".")):
        return True
    if "/" in s or "\\" in s:
        return True
    if len(s) >= 2 and s[0].isascii() and s[0].isalpha() and s[1] == ":":
        return True
    return False


def _is_subsequence(needle: str, haystack: str) -> bool:
    """Return True if every character of needle appears in order inside haystack."""
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _fuzzy_match_rank(query_cf: str, label_cf: str, path_cf: str, extra_cf: str) -> int | None:
    """Return match tier (lower is better) or None if the candidate does not match query."""
    if not query_cf:
        return 0
    if label_cf == query_cf or label_cf.startswith(query_cf):
        return 0
    if query_cf in label_cf:
        return 1
    if query_cf in path_cf or query_cf in extra_cf:
        return 2
    tokens = [tok for tok in query_cf.split() if tok]
    if len(tokens) > 1:
        hay = f"{label_cf} {path_cf} {extra_cf}"
        if all(tok in hay for tok in tokens):
            return 3
        return None
    if "/" not in query_cf and "\\" not in query_cf and _is_subsequence(query_cf, label_cf):
        return 4
    return None


def _common_dir_prefix(matches: Sequence[str]) -> str:
    """Return longest case-insensitive common prefix across directory completion matches."""
    if not matches:
        return ""
    if len(matches) == 1:
        return matches[0]
    first = matches[0]
    prefix_len = len(first)
    for other in matches[1:]:
        limit = min(prefix_len, len(other))
        idx = 0
        while idx < limit and first[idx].casefold() == other[idx].casefold():
            idx += 1
        prefix_len = idx
        if prefix_len == 0:
            break
    return first[:prefix_len]


class _ClipboardJumpChip(Static):
    """Clickable single-line clipboard jump chip that never steals Input focus."""

    def on_click(self, event: Click) -> None:
        event.stop()
        modal = self.screen
        if isinstance(modal, PathJumpModal):
            modal.action_jump_clipboard()


class PathJumpModal(ModalScreen[str | None]):
    """Live Ctrl+L Path Jump bar with fuzzy filtering, clipboard chip, and Tab completion."""

    AUTO_FOCUS = "#jump-input"
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("down", "list_down", "Next", show=False),
        Binding("up", "list_up", "Prev", show=False),
        Binding("tab", "tab_complete", "Complete", priority=True),
        Binding("alt+v", "jump_clipboard", "Clipboard", show=False),
    ]

    def __init__(
        self,
        current_dir: str,
        smart_places: Sequence[SmartPlace] = (),
        pinned: Sequence[RootSummary] = (),
        recents: Sequence[RootSummary] = (),
        clipboard_path: ClipboardPath | None = None,
        health_cache: PathHealthCache | None = None,
    ) -> None:
        super().__init__()
        self.current_dir = current_dir
        self.smart_places = tuple(smart_places)
        self.pinned = tuple(pinned)
        self.recents = tuple(recents)
        self.clipboard_path = clipboard_path
        self.health_cache = health_cache
        self._visible_paths: list[str] = []
        self._list_navigated: bool = False

    def _pal(self) -> dict[str, str]:
        pal = getattr(self.app, "pal", None)
        if isinstance(pal, dict):
            return pal
        return PALETTES["corgi"].tokens

    def compose(self) -> ComposeResult:
        with Vertical(id="jump-dialog"):
            yield Static("JUMP TO PATH · SMART PLACES & COMPLETION", id="modal-title", markup=False)
            yield Input(
                value="",
                placeholder="Jump to path or search places... (Tab completes)",
                id="jump-input",
            )
            chip_classes = "" if self.clipboard_path is not None else "hidden"
            yield _ClipboardJumpChip("", id="jump-clip-chip", markup=False, classes=chip_classes)
            yield OptionList(id="jump-list")
            yield Static("", id="jump-error", markup=False)

    def on_mount(self) -> None:
        self._render_clipboard_chip()
        self._rebuild_options()

    def _render_clipboard_chip(self) -> None:
        chip = self.query_one("#jump-clip-chip", Static)
        if self.clipboard_path is None:
            chip.add_class("hidden")
            chip.display = False
            chip.update("")
            return
        pal = self._pal()
        clean_target = _single_line(self.clipboard_path.target_dir)
        line = Text(no_wrap=True, overflow="crop")
        line.append("[CLIPBOARD]", style=f"bold {pal['ground']} on {pal['accent']}")
        line.append(" Alt+V -> ", style=f"bold {pal['accent']}")
        line.append(clean_target, style=str(pal["ink"]))
        chip.remove_class("hidden")
        chip.display = True
        chip.update(line)

    def _rebuild_options(self) -> None:
        pal = self._pal()
        raw_q = self.query_one("#jump-input", Input).value
        q_stripped = raw_q.strip()
        q_cf = q_stripped.casefold()
        ol = self.query_one("#jump-list", OptionList)
        ol.clear_options()
        self._visible_paths = []

        # Collect candidates: (rank, section_order, seq, badge, badge_role, clean_label, clean_path, raw_path)
        rows: list[tuple[int, int, int, str, str, str, str, str]] = []
        seen_keys: set[str] = set()
        seq = 0

        def _try_add(
            raw_path: str,
            label: str,
            badge: str,
            badge_role: str,
            section_order: int,
            extra: str = "",
            *,
            always_include: bool = False,
        ) -> None:
            nonlocal seq
            if not is_valid_path_input(raw_path):
                return
            nk = _place_norm_key(raw_path)
            if not nk or nk in seen_keys:
                return
            clean_lbl = _single_line(label) or _single_line(Path(raw_path).name or raw_path)
            clean_path = _single_line(raw_path)
            clean_badge = _single_line(badge) or "[PL]"
            clean_extra = _single_line(f"{clean_badge} {extra}")
            if always_include:
                rank: int | None = 0
            else:
                rank = _fuzzy_match_rank(
                    q_cf,
                    clean_lbl.casefold(),
                    clean_path.casefold(),
                    clean_extra.casefold(),
                )
            if rank is None:
                return
            seen_keys.add(nk)
            rows.append((rank, section_order, seq, clean_badge, badge_role, clean_lbl, clean_path, raw_path))
            seq += 1

        if q_stripped and "\x00" not in raw_q and _looks_like_path(raw_q):
            completions = complete_path_prefix(
                raw_q,
                base_dir=self.current_dir,
                health_cache=self.health_cache,
                limit=30,
            )
            for comp_path in completions:
                _try_add(
                    comp_path,
                    Path(comp_path).name or comp_path,
                    "[DIR]",
                    "ready",
                    0,
                    always_include=True,
                )

        for sp in self.smart_places:
            badge_role = "accent" if sp.badge in {"[GIT]", "[VS]", "[1D]"} else "source"
            _try_add(sp.path, sp.label, sp.badge, badge_role, 1, extra=sp.source)

        for pin in self.pinned:
            if pin.archived:
                continue
            badge = "[OFF]" if pin.offline else "[PIN]"
            role = "alert" if pin.offline else "accent"
            _try_add(pin.path, pin.label, badge, role, 2, extra=pin.group)

        for rec in self.recents:
            if rec.archived:
                continue
            badge = "[OFF]" if rec.offline else "[REC]"
            role = "alert" if rec.offline else "dim"
            _try_add(rec.path, rec.label, badge, role, 3, extra=rec.group)

        if q_cf:
            rows.sort(key=lambda item: (item[0], item[1], item[2]))

        vw = getattr(self.app.size, "width", 80) if hasattr(self.app, "size") else 80
        label_w = 24 if vw >= 100 else 18

        for idx, (_rank, _sec, _seq, clean_badge, badge_role, clean_lbl, clean_path, raw_path) in enumerate(rows):
            self._visible_paths.append(raw_path)
            row = Text(no_wrap=True, overflow="crop")
            row.append(f"{clean_badge:<6}", style=f"bold {pal.get(badge_role, pal['accent'])}")
            row.append(" ")
            row.append(clip(clean_lbl, label_w), style=f"bold {pal['ink']}")
            row.append("  ")
            row.append(clean_path, style=str(pal["dim"]))
            ol.add_option(Option(row, id=str(idx)))

        if ol.option_count:
            ol.highlighted = 0

    def _highlighted_path(self) -> str | None:
        if not self._visible_paths:
            return None
        ol = self.query_one("#jump-list", OptionList)
        idx = ol.highlighted
        if idx is None or idx < 0 or idx >= len(self._visible_paths):
            return self._visible_paths[0]
        return self._visible_paths[idx]

    def _set_error(self, message: str) -> None:
        self.query_one("#jump-error", Static).update(_single_line(message))

    def _submit_path(self, raw: str) -> None:
        if raw is None or not isinstance(raw, str):
            self._set_error("Enter a folder path.")
            return
        if "\x00" in raw:
            self._set_error("Invalid path: contains NUL character.")
            return
        cleaned = raw.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
            cleaned = cleaned[1:-1].strip()
        if not is_valid_path_input(cleaned):
            self._set_error("Enter a valid folder path.")
            return

        try:
            expanded_path = Path(cleaned).expanduser()
            expanded = str(expanded_path)
        except (PermissionError, OSError, RuntimeError, ValueError):
            self._set_error(f"Invalid path: {_single_line(cleaned)}")
            return

        is_remote = is_network_path(expanded)
        if not is_remote and not expanded_path.is_absolute() and is_valid_path_input(self.current_dir):
            try:
                expanded = str(Path(self.current_dir) / expanded_path)
            except (PermissionError, OSError, RuntimeError, ValueError):
                pass
            is_remote = is_network_path(expanded)

        if is_remote and self.health_cache is not None:
            cached = self.health_cache.get(expanded)
            if cached is None:
                trimmed = expanded.rstrip("\\/")
                if trimmed and trimmed != expanded:
                    cached = self.health_cache.get(trimmed)
            if cached in {"denied", "offline"}:
                self._set_error(f"Remote folder {cached}: {_single_line(expanded)}")
                return

        cand = expanded
        st = safe_stat(expanded, follow_symlinks=True)
        if st is not None and stat.S_ISREG(st.st_mode):
            resolved_file = safe_resolve(expanded)
            cand = str(Path(resolved_file or expanded).parent)

        if not safe_is_dir(cand):
            if self.health_cache is not None and is_network_path(cand):
                self.health_cache.set(cand, "offline")
            self._set_error(f"Folder not found: {_single_line(cleaned)}")
            return

        resolved = safe_resolve(cand)
        if not resolved:
            self._set_error(f"Invalid folder path: {_single_line(cleaned)}")
            return

        access = probe_dir_access(resolved)
        if access != "ok":
            if self.health_cache is not None:
                self.health_cache.set(resolved, access)
                if cand != resolved:
                    self.health_cache.set(cand, access)
            self._set_error(f"Folder {access}: {_single_line(resolved)}")
            return

        self.dismiss(resolved)

    def action_list_down(self) -> None:
        ol = self.query_one("#jump-list", OptionList)
        if ol.option_count:
            if not ol.has_focus:
                ol.action_cursor_down()
            self._list_navigated = True

    def action_list_up(self) -> None:
        ol = self.query_one("#jump-list", OptionList)
        if ol.option_count:
            if not ol.has_focus:
                ol.action_cursor_up()
            self._list_navigated = True

    def action_tab_complete(self) -> None:
        inp = self.query_one("#jump-input", Input)
        matches = complete_path_prefix(
            inp.value,
            base_dir=self.current_dir,
            health_cache=self.health_cache,
        )
        if matches:
            completed = _common_dir_prefix(matches)
            if completed and completed != inp.value:
                with inp.prevent(Input.Changed):
                    inp.value = completed
        inp.cursor_position = len(inp.value)
        inp.focus()
        self._list_navigated = False
        self._set_error("")
        self._rebuild_options()

    def action_jump_clipboard(self) -> None:
        if self.clipboard_path is None:
            return
        self._submit_path(self.clipboard_path.target_dir)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "jump-input":
            return
        self._list_navigated = False
        self._set_error("")
        self._rebuild_options()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "jump-input":
            return
        raw = event.value
        highlighted = self._highlighted_path()
        if (not raw or not raw.strip() or "\x00" in raw) and not self._list_navigated:
            self._submit_path(raw)
            return
        if self._list_navigated and highlighted is not None:
            self._submit_path(highlighted)
            return
        cleaned_probe = raw.strip()
        if len(cleaned_probe) >= 2 and cleaned_probe[0] == cleaned_probe[-1] and cleaned_probe[0] in ('"', "'"):
            cleaned_probe = cleaned_probe[1:-1].strip()
        probe_exists = False
        if not _looks_like_path(raw) and is_valid_path_input(cleaned_probe):
            # Scope non-absolute existence probes strictly to self.current_dir (never process CWD!)
            cur_dir = self.current_dir
            if is_valid_path_input(cur_dir):
                cur_remote = is_network_path(cur_dir)
                if not cur_remote or (self.health_cache is not None and self.health_cache.get(cur_dir) == "ok"):
                    try:
                        cand_probe = Path(cur_dir) / cleaned_probe
                        probe_exists = safe_stat(cand_probe, follow_symlinks=False) is not None
                    except (PermissionError, OSError, RuntimeError, ValueError):
                        probe_exists = False
        if _looks_like_path(raw) or probe_exists:
            self._submit_path(raw)
            return
        if highlighted is not None:
            self._submit_path(highlighted)
            return
        self._submit_path(raw)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        oid = str(event.option.id or "")
        if oid.isdigit():
            idx = int(oid)
            if 0 <= idx < len(self._visible_paths):
                self._submit_path(self._visible_paths[idx])
