"""Safe pre-flight planner and executor for Copy, Move, Rename, and New Folder."""
from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from folio.models import norm_key

POLICIES = ("keep_both", "skip", "overwrite")
POLICY_LABELS: dict[str, str] = {
    "keep_both": "KEEP BOTH (default)",
    "skip": "SKIP existing",
    "overwrite": "OVERWRITE existing",
}


class FileOpError(RuntimeError):
    """Raised when a single-item file operation (rename/mkdir) is rejected or fails."""


class _TransferCancelled(Exception):
    """Internal cooperative cancellation sentinel for multi-file directory copies."""


@dataclass(frozen=True, slots=True)
class PlannedItem:
    source: str
    name: str
    kind: str  # "file" | "folder"
    size: int
    raw_destination: str
    resolved_destination: str
    collision: bool
    blocked_reason: str = ""


@dataclass(frozen=True, slots=True)
class OperationPlan:
    verb: str  # "COPY" | "MOVE"
    destination_dir: str
    policy: str
    items: tuple[PlannedItem, ...]
    total_bytes: int
    collision_count: int
    blocked_count: int
    free_bytes: int | None
    destination_error: str = ""
    space_warning: str = ""

    @property
    def can_commit(self) -> bool:
        return (
            not self.destination_error
            and len(self.items) > 0
            and self.blocked_count == 0
        )


@dataclass(frozen=True, slots=True)
class OperationOutcome:
    verb: str
    destination_dir: str
    succeeded: tuple[tuple[str, str], ...]  # (source, resolved_dest)
    skipped: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]  # (source, error_reason)
    cancelled: bool = False


def _measure_size(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        try:
            return path.lstat().st_size
        except OSError:
            return 0
    total = 0
    try:
        for root, _dirs, files in os.walk(path, followlinks=False):
            for fname in files:
                try:
                    total += os.lstat(os.path.join(root, fname)).st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _is_same_or_descendant(parent: Path, candidate: Path) -> bool:
    try:
        p_norm = norm_key(str(parent))
        c_norm = norm_key(str(candidate))
        return os.path.commonpath((p_norm, c_norm)) == p_norm
    except ValueError:
        return False


def resolve_keep_both_path(dest_path: Path, reserved: set[str]) -> Path:
    """Compute a non-colliding sibling name (`stem - copy.ext`, `stem - copy 2.ext`, ...)."""
    is_dir_like = dest_path.suffix == ""
    stem = dest_path.name if is_dir_like else dest_path.stem
    suffix = "" if is_dir_like else dest_path.suffix
    parent = dest_path.parent

    counter = 1
    while True:
        tag = " - copy" if counter == 1 else f" - copy {counter}"
        candidate = parent / f"{stem}{tag}{suffix}"
        key = norm_key(str(candidate))
        if not candidate.exists() and not candidate.is_symlink() and key not in reserved:
            return candidate
        counter += 1


def plan_transfer(
    verb: str,
    source_paths: Sequence[str],
    destination_dir: str,
    policy: str = "keep_both",
) -> OperationPlan:
    """Build an immutable pre-flight plan before touching the filesystem."""
    verb_u = verb.upper()
    if verb_u not in {"COPY", "MOVE"}:
        raise ValueError(f"Unsupported transfer verb: {verb}")
    if policy not in POLICIES:
        raise ValueError(f"Unsupported collision policy: {policy}")

    dest_raw = destination_dir.strip()
    if not dest_raw or "\0" in dest_raw:
        return OperationPlan(verb_u, dest_raw, policy, (), 0, 0, 0, None, destination_error="Enter a destination folder path.")

    dest_path = Path(dest_raw).expanduser()
    if not dest_path.exists():
        return OperationPlan(verb_u, str(dest_path), policy, (), 0, 0, 0, None, destination_error="Destination folder does not exist.")
    if not dest_path.is_dir() or dest_path.is_symlink():
        return OperationPlan(verb_u, str(dest_path), policy, (), 0, 0, 0, None, destination_error="Destination must be a real directory.")

    dest_resolved = dest_path.resolve()
    free_bytes: int | None = None
    try:
        free_bytes = shutil.disk_usage(dest_resolved).free
    except OSError:
        free_bytes = None

    items: list[PlannedItem] = []
    reserved: set[str] = set()
    total_bytes = 0
    collisions = 0
    blocked = 0

    for raw_src in source_paths:
        src = Path(raw_src)
        name = src.name or str(src)
        if not src.exists() and not src.is_symlink():
            blocked += 1
            items.append(PlannedItem(str(src), name, "file", 0, str(dest_resolved / name), "", False, "Source no longer exists"))
            continue

        is_dir = src.is_dir() and not src.is_symlink()
        kind = "folder" if is_dir else "file"
        size = _measure_size(src)
        total_bytes += size
        raw_target = dest_resolved / name
        same_exact = norm_key(str(src)) == norm_key(str(raw_target))

        if is_dir and _is_same_or_descendant(src, dest_resolved):
            blocked += 1
            items.append(
                PlannedItem(str(src), name, kind, size, str(raw_target), "", False, "Cannot place a folder inside itself")
            )
            continue

        if verb_u == "MOVE" and same_exact:
            blocked += 1
            items.append(
                PlannedItem(str(src), name, kind, size, str(raw_target), "", True, "Source is already in this folder")
            )
            continue

        target_key = norm_key(str(raw_target))
        exists = raw_target.exists() or raw_target.is_symlink() or (target_key in reserved)
        if exists:
            collisions += 1
            if policy == "keep_both":
                final_target = resolve_keep_both_path(raw_target, reserved)
            elif policy == "skip":
                final_target = raw_target
            else:
                if same_exact:
                    blocked += 1
                    items.append(
                        PlannedItem(str(src), name, kind, size, str(raw_target), "", True, "Cannot overwrite a file with itself")
                    )
                    continue
                final_target = raw_target
        else:
            final_target = raw_target

        reserved.add(norm_key(str(final_target)))
        items.append(
            PlannedItem(
                source=str(src),
                name=name,
                kind=kind,
                size=size,
                raw_destination=str(raw_target),
                resolved_destination=str(final_target),
                collision=exists,
            )
        )

    space_warning = ""
    if free_bytes is not None and total_bytes > free_bytes and verb_u == "COPY":
        space_warning = f"Planned size ({total_bytes:,} B) exceeds free space ({free_bytes:,} B)"

    return OperationPlan(
        verb=verb_u,
        destination_dir=str(dest_resolved),
        policy=policy,
        items=tuple(items),
        total_bytes=total_bytes,
        collision_count=collisions,
        blocked_count=blocked,
        free_bytes=free_bytes,
        space_warning=space_warning,
    )


def execute_transfer(
    plan: OperationPlan,
    *,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> OperationOutcome:
    """Execute a pre-flight `OperationPlan`, reporting partial outcomes and failures explicitly."""
    if not plan.can_commit:
        reason = plan.destination_error or "Plan has blocked items or no sources"
        return OperationOutcome(plan.verb, plan.destination_dir, (), (), ((plan.destination_dir, reason),), False)

    succeeded: list[tuple[str, str]] = []
    skipped: list[str] = []
    failed: list[tuple[str, str]] = []
    cancelled = False
    total = len(plan.items)

    def _copy_file_checked(src_f: str, dst_f: str) -> str:
        if cancel_event is not None and cancel_event.is_set():
            raise _TransferCancelled()
        return shutil.copy2(src_f, dst_f)

    for idx, item in enumerate(plan.items, start=1):
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        if on_progress is not None:
            on_progress(idx, total, item.name)

        src = Path(item.source)
        dest = Path(item.resolved_destination)
        if item.collision and plan.policy == "skip":
            skipped.append(item.source)
            continue

        # Re-check runtime collisions under keep_both / skip right before write
        if dest.exists() or dest.is_symlink():
            if plan.policy == "skip":
                skipped.append(item.source)
                continue
            if plan.policy == "keep_both":
                dest = resolve_keep_both_path(Path(item.raw_destination), set())

        try:
            if not src.exists() and not src.is_symlink():
                raise FileNotFoundError(f"Source vanished: {src}")

            if plan.verb == "COPY":
                if src.is_symlink():
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    os.symlink(os.readlink(src), dest)
                elif src.is_dir():
                    if plan.policy == "overwrite" and dest.exists():
                        shutil.rmtree(dest)
                    shutil.copytree(src, dest, symlinks=True, copy_function=_copy_file_checked)
                else:
                    _copy_file_checked(str(src), str(dest))
            else:
                if plan.policy == "overwrite" and (dest.exists() or dest.is_symlink()):
                    if dest.is_dir() and not dest.is_symlink():
                        shutil.rmtree(dest)
                    else:
                        dest.unlink()
                shutil.move(str(src), str(dest))
        except _TransferCancelled:
            cancelled = True
            break
        except (OSError, shutil.Error) as exc:
            failed.append((item.source, str(exc)))
        else:
            succeeded.append((item.source, str(dest)))

    return OperationOutcome(
        verb=plan.verb,
        destination_dir=plan.destination_dir,
        succeeded=tuple(succeeded),
        skipped=tuple(skipped),
        failed=tuple(failed),
        cancelled=cancelled,
    )


def _validate_single_name(name: str, kind_label: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise FileOpError(f"Enter a {kind_label} name.")
    if "\0" in cleaned or "/" in cleaned or "\\" in cleaned:
        raise FileOpError(f"{kind_label.capitalize()} name cannot contain path separators or NUL.")
    if cleaned in {".", ".."}:
        raise FileOpError(f"Invalid {kind_label} name: {cleaned}")
    return cleaned


def safe_rename(source_path: str | Path, new_name: str) -> Path:
    """Rename a file or folder within its parent directory, refusing silent overwrites."""
    src = Path(source_path)
    if not src.exists() and not src.is_symlink():
        raise FileOpError(f"Item does not exist: {src}")
    cleaned = _validate_single_name(new_name, "new")
    target = src.parent / cleaned
    if norm_key(str(src)) == norm_key(str(target)) and src.name == cleaned:
        raise FileOpError("New name is identical to the current name.")
    if (target.exists() or target.is_symlink()) and norm_key(str(src)) != norm_key(str(target)):
        raise FileOpError(f"An item named '{cleaned}' already exists here.")
    try:
        src.rename(target)
    except OSError as exc:
        raise FileOpError(f"Rename failed: {exc}") from exc
    return target


def safe_create_folder(parent_dir: str | Path, folder_name: str) -> Path:
    """Create a single new subfolder inside `parent_dir`, refusing path traversal or duplicates."""
    parent = Path(parent_dir)
    if not parent.exists() or not parent.is_dir():
        raise FileOpError(f"Parent folder does not exist: {parent}")
    cleaned = _validate_single_name(folder_name, "folder")
    target = parent / cleaned
    if target.exists() or target.is_symlink():
        raise FileOpError(f"'{cleaned}' already exists in {parent.name}.")
    try:
        target.mkdir(exist_ok=False)
    except OSError as exc:
        raise FileOpError(f"Could not create folder: {exc}") from exc
    return target
