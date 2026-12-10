"""Modals for Copy/Move pre-flight (with Recent Destinations), Workspace Hub, and Name prompts."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from folio.bookmarks import ARCHIVE_GROUP, RootSummary
from folio.fileops import (
    POLICIES,
    POLICY_LABELS,
    OperationOutcome,
    OperationPlan,
    execute_transfer,
    plan_transfer,
)
from folio.models import clip, fmt_bytes

if TYPE_CHECKING:
    from folio.app import FolioApp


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
            yield Static(f"{self.verb} · REVIEW OPERATION PLAN", id="op-title")
            yield Static("", id="op-summary")
            with Horizontal(id="op-dest-row"):
                yield Static("Destination: ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Destination directory path", id="op-dest")
            if self._quick_dests:
                with Horizontal(id="op-pins-row"):
                    yield Static(row_lbl, id="op-pins-lbl")
                    for idx, (lbl, _path) in enumerate(self._quick_dests, start=1):
                        yield Button(f"Alt+{idx} {clip(lbl, 14).rstrip()}", id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body")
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
            body.append(f"  {plan.destination_dir}\n", style=str(pal["ink"]))
            body.append(f"  Free space: {free_lbl}\n", style=str(pal["dim"]))
            if plan.space_warning:
                body.append(f"  ! {plan.space_warning}\n", style=f"bold {pal['warn']}")

        body.append("\n03 · COLLISION POLICY (Alt+P cycles)\n", style=f"bold {pal['source']}")
        body.append(f"  Active: {POLICY_LABELS[plan.policy]}\n", style=f"bold {pal['accent']}")

        body.append("\n04 · SAFETY PREFLIGHT\n", style=f"bold {pal['source']}")
        if plan.can_commit:
            overwrites = plan.collision_count if plan.policy == "overwrite" else 0
            body.append(
                f"  ✓ Ready to {plan.verb.lower()} {len(plan.items)} item(s) · {overwrites} overwrite(s) · 0 deletions\n",
                style=str(pal["ready"]),
            )
        else:
            body.append("  ✗ Resolve blocked items or destination before committing.\n", style=f"bold {pal['alert']}")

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
    """Ctrl+O frecency-ranked fuzzy switcher across all groups, archived, and offline roots."""

    AUTO_FOCUS = "#hub-query"
    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("alt+a", "archive_selected", "Archive"),
        Binding("alt+g", "cycle_group_filter", "Group"),
        Binding("alt+n", "add_new", "Add folder"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._visible_roots: list[RootSummary] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="hub-dialog"):
            yield Static("WORKSPACE HUB · ALL GROUPS & FRECENCY", id="modal-title")
            yield Input(
                placeholder="Type to filter by name, path, #group, offline, or archived…",
                id="hub-query",
            )
            yield Static("", id="hub-chips")
            yield OptionList(id="hub-list")
            with Horizontal(id="modal-buttons"):
                yield Button("Enter  Open", id="open-btn", variant="primary", compact=True)
                yield Button("Alt+A  Archive/Restore", id="arch-btn", compact=True)
                yield Button("Alt+G  Cycle #group", id="grp-btn", compact=True)
                yield Button("Alt+N  Add folder…", id="add-btn", compact=True)
                yield Button("esc  Close", id="close-btn", compact=True)

    def on_mount(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        q = self.query_one("#hub-query", Input).value.strip().casefold()
        all_roots = app.bookmarks.all_roots_by_frecency()
        groups = app.bookmarks.groups()

        chips = Text()
        for g in ("All",) + groups:
            active = (q == f"#{g.casefold()}") or (g == "All" and not q.startswith("#"))
            if active:
                chips.append(f" #{g} ", style=f"bold {pal['ground']} on {pal['accent']}")
            else:
                chips.append(f" #{g} ", style=str(pal["dim"]))
        chips.append(f"  ·  {len(all_roots)} roots", style=str(pal["dim"]))
        self.query_one("#hub-chips", Static).update(chips)

        ol = self.query_one("#hub-list", OptionList)
        ol.clear_options()
        self._visible_roots = []
        for r in all_roots:
            if q.startswith("#"):
                tok = q[1:]
                if tok and tok != "all" and tok not in r.group.casefold():
                    continue
            elif q:
                hay = f"{r.label} {r.path} {r.group} {'offline' if r.offline else ''} {'archived' if r.archived else ''}".casefold()
                if q not in hay:
                    continue
            self._visible_roots.append(r)
            badge = "! OFFLINE" if r.offline else (ARCHIVE_GROUP.upper() if r.archived else f"★ {r.group:<7}" if r.pinned else f"· {r.group:<7}")
            line = f"{badge:<10}  {clip(r.label, 16)}  {clip(r.path, 28)}  {r.visits:>2}×"
            ol.add_option(Option(line, id=r.path))
        if not self._visible_roots:
            ol.add_option(Option("+ Open a new local folder… (Alt+N)", id="__add__"))

    def _highlighted_path(self) -> str | None:
        ol = self.query_one("#hub-list", OptionList)
        idx = ol.highlighted
        if idx is None or idx < 0:
            if self._visible_roots:
                return self._visible_roots[0].path
            return None
        if idx < len(self._visible_roots):
            return self._visible_roots[idx].path
        return "__add__"

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "hub-query":
            self._rebuild()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "hub-query":
            chosen = self._highlighted_path()
            self.dismiss(chosen)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(str(event.option.id or ""))

    def action_archive_selected(self) -> None:
        path = self._highlighted_path()
        if not path or path == "__add__":
            return
        app: FolioApp = self.app  # type: ignore[assignment]
        archived = app.bookmarks.toggle_archive(path)
        verb = "Archived" if archived else "Restored"
        app.log_event(f"{verb} {Path(path).name}")
        app.refresh_surfaces()
        self._rebuild()

    def action_cycle_group_filter(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        inp = self.query_one("#hub-query", Input)
        cycle = [""] + [f"#{g.lower()}" for g in app.bookmarks.groups()]
        cur = inp.value.strip().casefold()
        nxt = cycle[(cycle.index(cur) + 1) % len(cycle)] if cur in cycle else cycle[1] if len(cycle) > 1 else ""
        inp.value = nxt
        self._rebuild()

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

    def __init__(self, title: str, help_text: str, initial: str = "", submit_label: str = "Apply") -> None:
        super().__init__()
        self._title = title
        self._help = help_text
        self._initial = initial
        self._submit_label = submit_label

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(self._title, id="modal-title")
            yield Static(self._help, id="modal-help")
            yield Input(value=self._initial, placeholder="Enter name", id="name-input")
            yield Static("", id="modal-error")
            with Horizontal(id="modal-buttons"):
                yield Button(self._submit_label, id="apply-btn", variant="primary", compact=True)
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
