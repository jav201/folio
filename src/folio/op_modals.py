"""Pre-flight review modal for Copy/Move and compact prompt modal for Rename/New Folder."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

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
    """Interactive pre-flight plan & commit dialog for safe Copy / Move operations."""

    AUTO_FOCUS = "#op-dest"
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+c", "commit", "Commit"),
        Binding("alt+p", "cycle_policy", "Policy"),
    ]

    def __init__(self, verb: str, source_paths: list[str], initial_dest: str) -> None:
        super().__init__()
        self.verb = verb.upper()
        self.source_paths = source_paths
        self.initial_dest = initial_dest
        self.policy = "keep_both"
        self.current_plan: OperationPlan | None = None

    def compose(self) -> ComposeResult:
        app: FolioApp = self.app  # type: ignore[assignment]
        pins = app.bookmarks.pins[:4]
        with Vertical(id="op-dialog"):
            yield Static(f"{self.verb} · REVIEW OPERATION PLAN", id="op-title")
            yield Static("", id="op-summary")
            with Horizontal(id="op-dest-row"):
                yield Static("Destination: ", id="op-dest-lbl")
                yield Input(value=self.initial_dest, placeholder="Destination directory path", id="op-dest")
            if pins:
                with Horizontal(id="op-pins-row"):
                    yield Static("Quick dest: ", id="op-pins-lbl")
                    for idx, bm in enumerate(pins, start=1):
                        yield Button(f"[{idx}] {clip(bm.label, 14).rstrip()}", id=f"pin-{idx}", compact=True)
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
        commit_btn = self.query_one("#op-commit", Button)
        commit_btn.disabled = not plan.can_commit

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "op-dest":
            self._refresh_plan()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "op-dest":
            self.action_commit()

    def action_cycle_policy(self) -> None:
        idx = POLICIES.index(self.policy)
        self.policy = POLICIES[(idx + 1) % len(POLICIES)]
        self._refresh_plan()

    def action_commit(self) -> None:
        if self.current_plan is None or not self.current_plan.can_commit:
            return
        outcome = execute_transfer(self.current_plan)
        self.dismiss(outcome)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "op-commit":
            self.action_commit()
        elif bid == "op-policy":
            self.action_cycle_policy()
        elif bid == "op-cancel":
            self.action_cancel()
        elif bid.startswith("pin-"):
            slot = int(bid.split("-", 1)[1])
            app: FolioApp = self.app  # type: ignore[assignment]
            bm = app.bookmarks.get_pin(slot)
            if bm is not None:
                self.query_one("#op-dest", Input).value = bm.path
                self._refresh_plan()


class NamePromptModal(ModalScreen[str | None]):
    """Compact 1-input modal shared by Rename (`R`) and New Folder (`N`)."""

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
