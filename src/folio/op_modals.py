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
from folio.models import clip, fmt_bytes
from folio.tools import (
    CommandRunResult,
    ToolError,
    ToolSpec,
    ToolTarget,
    build_adhoc_pwsh_spec,
    resolve_tools_for_target,
    save_user_tool,
)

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
            yield Static("ZIP · CREATE ARCHIVE", id="op-title")
            yield Static("", id="op-summary")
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
                        yield Button(f"Alt+{idx} {clip(lbl, 14).rstrip()}", id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body")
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
            yield Static(f"EXTRACT ZIP · {clip(Path(self.archive_path).name, 46).rstrip()}", id="op-title")
            yield Static("", id="op-summary")
            with Horizontal(id="op-dest-row"):
                yield Static("Extract to:  ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Target directory path", id="op-dest")
            if self._quick_dests:
                with Horizontal(id="op-pins-row"):
                    yield Static(row_lbl, id="op-pins-lbl")
                    for idx, (lbl, _path) in enumerate(self._quick_dests, start=1):
                        yield Button(f"Alt+{idx} {clip(lbl, 14).rstrip()}", id=f"qdest-{idx}", compact=True)
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body")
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
    """Pre-flight confirmation for moving selected/marked items to OS Recycle Bin / Trash."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+d", "commit", "Move to Trash"),
    ]

    def __init__(self, source_paths: list[str]) -> None:
        super().__init__()
        self.source_paths = source_paths
        self._transfer_running = False

    def compose(self) -> ComposeResult:
        with Vertical(id="op-dialog"):
            yield Static("TRASH · MOVE TO OS RECYCLE BIN / TRASH", id="op-title")
            yield Static(f"{len(self.source_paths)} item(s) · reversible via OS Trash (never permanent rm)", id="op-summary")
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body")
            with Horizontal(id="op-buttons"):
                yield Button("Alt+D  Move to Trash", id="op-commit", variant="primary", compact=True)
                yield Button("esc  Cancel", id="op-cancel", compact=True)

    def on_mount(self) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        pal = app.pal
        body = Text()
        body.append("ITEMS TO MOVE TO OS TRASH\n", style=f"bold {pal['warn']}")
        for raw in self.source_paths:
            p = Path(raw)
            kind = "DIR " if (p.is_dir() and not p.is_symlink()) else "FILE"
            body.append(f"  ! [{kind}] ", style=f"bold {pal['warn']}")
            body.append(f"{p.name}\n", style=str(pal["ink"]))
            body.append(f"    {raw}\n", style=str(pal["dim"]))
        body.append("\nSAFETY NOTE\n", style=f"bold {pal['source']}")
        body.append(
            "  ✓ Uses Windows Recycle Bin (FOF_ALLOWUNDO) / Linux Trash (gio / XDG).\n"
            "  ✓ Permanent deletion is never performed by folio.\n",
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
            yield Static(f"{heading} · {tgt_lbl}", id="modal-title")
            yield Input(
                value=self._initial_query,
                placeholder="Filter tools, or '> alias' / '> Get-Content {path} -Tail 40'…",
                id="hub-query",
            )
            yield Static("", id="hub-chips")
            yield OptionList(id="hub-list")
            with Horizontal(id="modal-buttons"):
                yield Button("Enter  Run", id="run-btn", variant="primary", compact=True)
                yield Button("Alt+M  Mode", id="mode-btn", compact=True)
                yield Button("Alt+S  Save", id="save-btn", compact=True)
                yield Button("Alt+E  Edit", id="edit-btn", compact=True)
                yield Button("esc  Close", id="close-btn", compact=True)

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

        chips = Text()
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
                ol.add_option(Option(f"[PS {m_tag}]   {clip(cmd_part, 36)}  ({clip(arg_hint, 22)})", id="0"))
                for h_cmd in history:
                    if cmd_part.casefold() in h_cmd.casefold() and h_cmd.casefold() != cmd_part.casefold():
                        h_spec = build_adhoc_pwsh_spec(
                            h_cmd,
                            mode=self.adhoc_mode,
                            use_marked=bool(self.target.marked),
                        )
                        idx = len(self._visible_tools)
                        self._visible_tools.append(h_spec)
                        ol.add_option(Option(f"[HIST {m_tag}] {clip(h_cmd, 52)}", id=str(idx)))
            elif history:
                for h_cmd in history:
                    h_spec = build_adhoc_pwsh_spec(
                        h_cmd,
                        mode=self.adhoc_mode,
                        use_marked=bool(self.target.marked),
                    )
                    idx = len(self._visible_tools)
                    self._visible_tools.append(h_spec)
                    ol.add_option(Option(f"[HIST {m_tag}] {clip(h_cmd, 52)}", id=str(idx)))
            else:
                ol.add_option(
                    Option("Type PowerShell alias or pipeline (e.g. > my-alias  or  > Get-Content {path} -Tail 40)", id="__hint__")
                )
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
            src_tag = " " if spec.builtin else "★"
            desc = spec.description or spec.command or " ".join(spec.argv)
            line = f"{src_tag}[{kind_tag:<3} {mode_tag}]  {clip(spec.label, 28)}  {clip(desc, 32)}"
            ol.add_option(Option(line, id=str(idx)))

        if not self._visible_tools:
            ol.add_option(Option("+ Edit tools.json to add your PowerShell aliases & scripts (Alt+E)", id="__edit_tools__"))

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
            yield Static(f"OUTPUT · {clip(r.tool_label, 54).rstrip()}", id="op-title")
            yield Static(f"{status} · cwd: {clip(r.cwd, 52).rstrip()}", id="op-summary")
            with VerticalScroll(id="op-scroll"):
                yield Static("", id="op-body")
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
