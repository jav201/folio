"""Safe pre-flight planner and executor for Copy, Move, Zip, Extract, Trash, Rename, and Mkdir."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

from folio.models import norm_key
from folio.scanner import native_path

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


_WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
)
_WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*')


def _validate_single_name(name: str, kind_label: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise FileOpError(f"Enter a {kind_label} name.")
    if "\0" in cleaned or "/" in cleaned or "\\" in cleaned:
        raise FileOpError(f"{kind_label.capitalize()} name cannot contain path separators or NUL.")
    if any(ord(ch) < 32 for ch in cleaned):
        raise FileOpError(f"{kind_label.capitalize()} name cannot contain control characters.")
    if any(ch in _WINDOWS_ILLEGAL_CHARS for ch in cleaned):
        raise FileOpError(f"{kind_label.capitalize()} name cannot contain Windows-reserved characters (<>:\"|?*).")
    if cleaned in {".", ".."}:
        raise FileOpError(f"Invalid {kind_label} name: {cleaned}")
    if cleaned.endswith("."):
        raise FileOpError(f"{kind_label.capitalize()} name cannot end with a trailing dot.")
    stem = cleaned.split(".", 1)[0].rstrip(" ").casefold()
    if stem in _WINDOWS_RESERVED_NAMES:
        raise FileOpError(f"'{cleaned}' is a Windows-reserved device name.")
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


def safe_create_file(parent_dir: str | Path, file_name: str) -> Path:
    """Atomically create an empty file using the exact literal name & extension (never appends .txt)."""
    parent = Path(parent_dir)
    if not parent.exists() or not parent.is_dir():
        raise FileOpError(f"Parent folder does not exist: {parent}")
    cleaned = _validate_single_name(file_name, "file")
    target = parent / cleaned
    if target.exists() or target.is_symlink():
        raise FileOpError(f"'{cleaned}' already exists in {parent.name}.")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(native_path(str(target)), flags, 0o666)
    except FileExistsError as exc:
        raise FileOpError(f"'{cleaned}' already exists in {parent.name}.") from exc
    except OSError as exc:
        raise FileOpError(f"Could not create file: {exc}") from exc
    os.close(fd)
    return target


# --- Zip Create & Safe Extract (stdlib zipfile, Zip-Slip guarded) ---


@dataclass(frozen=True, slots=True)
class ZipSource:
    path: str
    name: str
    kind: str  # "file" | "folder"
    size: int


@dataclass(frozen=True, slots=True)
class ZipPlan:
    archive_name: str
    destination_dir: str
    raw_archive: str
    resolved_archive: str
    policy: str
    sources: tuple[ZipSource, ...]
    total_bytes: int
    collision: bool
    free_bytes: int | None
    destination_error: str = ""
    name_error: str = ""
    blocked_reason: str = ""
    space_warning: str = ""

    @property
    def can_commit(self) -> bool:
        return (
            not self.destination_error
            and not self.name_error
            and not self.blocked_reason
            and len(self.sources) > 0
            and bool(self.resolved_archive)
        )


@dataclass(frozen=True, slots=True)
class ZipOutcome:
    archive_path: str
    destination_dir: str
    files_added: int
    compressed_bytes: int
    skipped: bool = False
    cancelled: bool = False
    error: str = ""


@dataclass(frozen=True, slots=True)
class ExtractPlan:
    archive_path: str
    destination_dir: str
    policy: str
    entry_count: int
    total_uncompressed: int
    encrypted_count: int
    unsafe_entries: tuple[str, ...]
    free_bytes: int | None
    will_create_dir: bool = False
    archive_error: str = ""
    destination_error: str = ""
    space_warning: str = ""

    @property
    def can_commit(self) -> bool:
        return (
            not self.archive_error
            and not self.destination_error
            and len(self.unsafe_entries) == 0
            and self.entry_count > 0
            and self.encrypted_count < self.entry_count
        )


@dataclass(frozen=True, slots=True)
class ExtractOutcome:
    archive_path: str
    destination_dir: str
    extracted: tuple[str, ...]
    skipped: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]
    cancelled: bool = False


@dataclass(frozen=True, slots=True)
class TrashOutcome:
    trashed: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]
    backend: str


def _normalize_zip_name(raw_name: str) -> tuple[str, str]:
    cleaned = raw_name.strip()
    if not cleaned:
        return ("", "Enter a .zip archive filename.")
    if "\0" in cleaned or "/" in cleaned or "\\" in cleaned:
        return ("", "Archive filename cannot contain path separators or NUL.")
    if cleaned in {".", ".."}:
        return ("", f"Invalid archive filename: {cleaned}")
    if not cleaned.lower().endswith(".zip"):
        cleaned = f"{cleaned}.zip"
    return (cleaned, "")


def plan_zip(
    source_paths: Sequence[str],
    destination_dir: str,
    archive_name: str,
    policy: str = "keep_both",
) -> ZipPlan:
    """Build an immutable pre-flight plan for creating a .zip archive."""
    if policy not in POLICIES:
        raise ValueError(f"Unsupported collision policy: {policy}")

    norm_name, name_err = _normalize_zip_name(archive_name)
    dest_raw = destination_dir.strip()
    if not dest_raw or "\0" in dest_raw:
        return ZipPlan(norm_name, dest_raw, "", "", policy, (), 0, False, None, destination_error="Enter a destination folder path.", name_error=name_err)

    dest_path = Path(dest_raw).expanduser()
    if not dest_path.exists():
        return ZipPlan(norm_name, str(dest_path), "", "", policy, (), 0, False, None, destination_error="Destination folder does not exist.", name_error=name_err)
    if not dest_path.is_dir() or dest_path.is_symlink():
        return ZipPlan(norm_name, str(dest_path), "", "", policy, (), 0, False, None, destination_error="Destination must be a real directory.", name_error=name_err)

    dest_resolved = dest_path.resolve()
    try:
        free_bytes: int | None = shutil.disk_usage(dest_resolved).free
    except OSError:
        free_bytes = None

    sources: list[ZipSource] = []
    total_bytes = 0
    blocked = ""
    for raw_src in source_paths:
        src = Path(raw_src)
        if not src.exists() and not src.is_symlink():
            blocked = f"Source no longer exists: {src.name}"
            break
        is_dir = src.is_dir() and not src.is_symlink()
        size = _measure_size(src)
        total_bytes += size
        sources.append(ZipSource(str(src), src.name or str(src), "folder" if is_dir else "file", size))

    if name_err:
        return ZipPlan(norm_name, str(dest_resolved), "", "", policy, tuple(sources), total_bytes, False, free_bytes, name_error=name_err, blocked_reason=blocked)

    raw_archive = dest_resolved / norm_name
    collision = raw_archive.exists() or raw_archive.is_symlink()
    if collision and policy == "keep_both":
        resolved_archive = resolve_keep_both_path(raw_archive, set())
    else:
        resolved_archive = raw_archive

    # Guard against overwriting one of the source files directly with the archive
    res_key = norm_key(str(resolved_archive))
    for src_item in sources:
        if norm_key(src_item.path) == res_key:
            blocked = "Archive output path cannot overwrite a source file."
            break

    space_warning = ""
    if free_bytes is not None and total_bytes > free_bytes:
        space_warning = f"Uncompressed source size ({total_bytes:,} B) exceeds free space ({free_bytes:,} B)"

    return ZipPlan(
        archive_name=resolved_archive.name,
        destination_dir=str(dest_resolved),
        raw_archive=str(raw_archive),
        resolved_archive=str(resolved_archive),
        policy=policy,
        sources=tuple(sources),
        total_bytes=total_bytes,
        collision=collision,
        free_bytes=free_bytes,
        blocked_reason=blocked,
        space_warning=space_warning,
    )


def _unique_arc_root(name: str, used: set[str]) -> str:
    low = name.casefold()
    if low not in used:
        used.add(low)
        return name
    p = Path(name)
    stem, suffix = (p.name, "") if not p.suffix else (p.stem, p.suffix)
    n = 2
    while True:
        cand = f"{stem} ({n}){suffix}"
        if cand.casefold() not in used:
            used.add(cand.casefold())
            return cand
        n += 1


def execute_zip(
    plan: ZipPlan,
    *,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> ZipOutcome:
    """Create a .zip archive atomically via a temporary sibling file (no half-written archives on cancel)."""
    if not plan.can_commit:
        reason = plan.destination_error or plan.name_error or plan.blocked_reason or "Zip plan cannot commit"
        return ZipOutcome(plan.resolved_archive, plan.destination_dir, 0, 0, error=reason)

    target = Path(plan.resolved_archive)
    if target.exists() or target.is_symlink():
        if plan.policy == "skip":
            return ZipOutcome(str(target), plan.destination_dir, 0, 0, skipped=True)
        if plan.policy == "keep_both":
            target = resolve_keep_both_path(Path(plan.raw_archive), set())

    # Collect (disk_path, arcname) pairs up front so progress totals are accurate and symlinks are never followed
    target_key = norm_key(str(target))
    file_entries: list[tuple[Path, str]] = []
    used_roots: set[str] = set()
    for item in plan.sources:
        src = Path(item.path)
        if src.is_symlink():
            continue
        root_arc = _unique_arc_root(src.name or "item", used_roots)
        if src.is_file():
            if norm_key(str(src)) != target_key:
                file_entries.append((src, root_arc))
        elif src.is_dir():
            for walk_root, _dirs, files in os.walk(src, followlinks=False):
                for fname in sorted(files):
                    fpath = Path(walk_root) / fname
                    if fpath.is_symlink() or norm_key(str(fpath)) == target_key:
                        continue
                    rel = fpath.relative_to(src).as_posix()
                    file_entries.append((fpath, f"{root_arc}/{rel}"))

    tmp_path: str | None = None
    added = 0
    total = max(1, len(file_entries))
    try:
        with tempfile.NamedTemporaryFile(
            dir=str(target.parent),
            prefix=".folio-zip-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name

        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for idx, (fpath, arcname) in enumerate(file_entries, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    return ZipOutcome(str(target), plan.destination_dir, added, 0, cancelled=True)
                if on_progress is not None:
                    on_progress(idx, total, arcname)
                zf.write(fpath, arcname=arcname)
                added += 1

        if cancel_event is not None and cancel_event.is_set():
            return ZipOutcome(str(target), plan.destination_dir, added, 0, cancelled=True)

        os.replace(tmp_path, target)
        tmp_path = None
        comp_size = target.stat().st_size if target.exists() else 0
        return ZipOutcome(str(target), plan.destination_dir, added, comp_size)
    except (OSError, zipfile.BadZipFile) as exc:
        return ZipOutcome(str(target), plan.destination_dir, added, 0, error=str(exc))
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _is_safe_zip_member(dest_resolved: Path, member_name: str) -> tuple[bool, Path]:
    """Reject Zip Slip path traversal, absolute paths, drive letters, and NUL bytes."""
    if not member_name or "\0" in member_name:
        return (False, dest_resolved)
    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        return (False, dest_resolved)
    parts = [p for p in normalized.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        return (False, dest_resolved)
    if not parts:
        return (True, dest_resolved)
    candidate = (dest_resolved.joinpath(*parts)).resolve()
    try:
        common = os.path.commonpath((norm_key(str(dest_resolved)), norm_key(str(candidate))))
    except ValueError:
        return (False, dest_resolved)
    return (common == norm_key(str(dest_resolved)), candidate)


def plan_extract(
    archive_path: str,
    destination_dir: str,
    policy: str = "keep_both",
) -> ExtractPlan:
    """Inspect a .zip archive and validate safety (Zip Slip, encryption, free space) before extraction."""
    if policy not in POLICIES:
        raise ValueError(f"Unsupported collision policy: {policy}")

    arch = Path(archive_path)
    if not arch.exists() or not arch.is_file():
        return ExtractPlan(str(arch), destination_dir, policy, 0, 0, 0, (), None, archive_error="Archive file does not exist.")

    dest_raw = destination_dir.strip()
    if not dest_raw or "\0" in dest_raw:
        return ExtractPlan(str(arch), dest_raw, policy, 0, 0, 0, (), None, destination_error="Enter a destination folder path.")

    dest_path = Path(dest_raw).expanduser()
    will_create = False
    if dest_path.exists():
        if not dest_path.is_dir() or dest_path.is_symlink():
            return ExtractPlan(str(arch), str(dest_path), policy, 0, 0, 0, (), None, destination_error="Destination must be a directory.")
        dest_resolved = dest_path.resolve()
        space_probe = dest_resolved
    else:
        parent = dest_path.parent
        if not parent.exists() or not parent.is_dir():
            return ExtractPlan(str(arch), str(dest_path), policy, 0, 0, 0, (), None, destination_error="Destination parent folder does not exist.")
        dest_resolved = parent.resolve() / dest_path.name
        space_probe = parent.resolve()
        will_create = True

    try:
        free_bytes: int | None = shutil.disk_usage(space_probe).free
    except OSError:
        free_bytes = None

    entry_count = 0
    total_uncomp = 0
    encrypted = 0
    unsafe: list[str] = []
    try:
        with zipfile.ZipFile(arch, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    ok, _ = _is_safe_zip_member(dest_resolved, info.filename)
                    if not ok:
                        unsafe.append(info.filename)
                    continue
                entry_count += 1
                total_uncomp += info.file_size
                if info.flag_bits & 0x1:
                    encrypted += 1
                ok, _ = _is_safe_zip_member(dest_resolved, info.filename)
                if not ok:
                    unsafe.append(info.filename)
    except (OSError, zipfile.BadZipFile) as exc:
        return ExtractPlan(str(arch), str(dest_resolved), policy, 0, 0, 0, (), free_bytes, will_create, archive_error=f"Unreadable ZIP: {exc}")

    space_warning = ""
    if free_bytes is not None and total_uncomp > free_bytes:
        space_warning = f"Uncompressed size ({total_uncomp:,} B) exceeds free space ({free_bytes:,} B)"

    return ExtractPlan(
        archive_path=str(arch),
        destination_dir=str(dest_resolved),
        policy=policy,
        entry_count=entry_count,
        total_uncompressed=total_uncomp,
        encrypted_count=encrypted,
        unsafe_entries=tuple(unsafe),
        free_bytes=free_bytes,
        will_create_dir=will_create,
        space_warning=space_warning,
    )


def execute_extract(
    plan: ExtractPlan,
    *,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> ExtractOutcome:
    """Safely extract a verified ExtractPlan without Zip Slip or silent overwrites."""
    if not plan.can_commit:
        reason = plan.archive_error or plan.destination_error or ("Unsafe path traversal in archive" if plan.unsafe_entries else "Nothing extractable")
        return ExtractOutcome(plan.archive_path, plan.destination_dir, (), (), ((plan.archive_path, reason),))

    dest_root = Path(plan.destination_dir)
    try:
        dest_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return ExtractOutcome(plan.archive_path, plan.destination_dir, (), (), ((plan.destination_dir, str(exc)),))

    dest_resolved = dest_root.resolve()
    extracted: list[str] = []
    skipped: list[str] = []
    failed: list[tuple[str, str]] = []
    cancelled = False

    try:
        with zipfile.ZipFile(plan.archive_path, "r") as zf:
            file_infos = [i for i in zf.infolist() if not i.is_dir()]
            total = max(1, len(file_infos))
            for idx, info in enumerate(file_infos, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                if on_progress is not None:
                    on_progress(idx, total, info.filename)
                if info.flag_bits & 0x1:
                    failed.append((info.filename, "Encrypted member requires a password"))
                    continue
                ok, target = _is_safe_zip_member(dest_resolved, info.filename)
                if not ok:
                    failed.append((info.filename, "Blocked unsafe path traversal (Zip Slip)"))
                    continue

                if target.exists() or target.is_symlink():
                    if plan.policy == "skip":
                        skipped.append(info.filename)
                        continue
                    if plan.policy == "keep_both":
                        target = resolve_keep_both_path(target, set())

                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_fh, open(target, "wb") as dst_fh:
                        while True:
                            if cancel_event is not None and cancel_event.is_set():
                                cancelled = True
                                break
                            chunk = src_fh.read(65536)
                            if not chunk:
                                break
                            dst_fh.write(chunk)
                    if cancelled:
                        try:
                            target.unlink(missing_ok=True)
                        except OSError:
                            pass
                        break
                except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
                    failed.append((info.filename, str(exc)))
                else:
                    extracted.append(str(target))
    except (OSError, zipfile.BadZipFile) as exc:
        failed.append((plan.archive_path, str(exc)))

    return ExtractOutcome(
        archive_path=plan.archive_path,
        destination_dir=str(dest_resolved),
        extracted=tuple(extracted),
        skipped=tuple(skipped),
        failed=tuple(failed),
        cancelled=cancelled,
    )


# --- Reversible OS Trash / Recycle Bin (never permanent rm) ---


def _win32_send_to_recycle_bin(path: str) -> None:
    """Move a path to the Windows Recycle Bin using Win32 SHFileOperationW (FOF_ALLOWUNDO)."""
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    shell32.SHFileOperationW.restype = ctypes.c_int

    op = SHFILEOPSTRUCTW(
        hwnd=None,
        wFunc=FO_DELETE,
        pFrom=f"{os.path.abspath(path)}\0\0",
        pTo=None,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
        fAnyOperationsAborted=False,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    rc = shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0 or op.fAnyOperationsAborted:
        raise OSError(f"Windows Recycle Bin failed (code {rc})")


def _xdg_trash_fallback(path: Path) -> None:
    """Minimal FreeDesktop XDG Trash implementation (files/ + info/*.trashinfo) without permanent delete."""
    xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
    trash_root = (Path(xdg_data) if xdg_data else Path.home() / ".local" / "share") / "Trash"
    files_dir = trash_root / "files"
    info_dir = trash_root / "info"
    files_dir.mkdir(parents=True, exist_ok=True)
    info_dir.mkdir(parents=True, exist_ok=True)

    abs_src = path.resolve() if not path.is_symlink() else path
    base = path.name
    candidate = files_dir / base
    if candidate.exists() or candidate.is_symlink():
        candidate = resolve_keep_both_path(candidate, set())
    info_file = info_dir / f"{candidate.name}.trashinfo"
    encoded_path = urllib.parse.quote(str(abs_src), safe="/")
    stamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    info_file.write_text(f"[Trash Info]\nPath={encoded_path}\nDeletionDate={stamp}\n", encoding="utf-8")
    shutil.move(str(path), str(candidate))


def send_to_trash(
    paths: Sequence[str],
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
    run_cmd: Callable[..., object] = subprocess.run,
    win32_trash_fn: Callable[[str], None] = _win32_send_to_recycle_bin,
) -> TrashOutcome:
    """Move files or folders to the OS Recycle Bin / Trash (never permanently deletes)."""
    plat = sys.platform if platform_name is None else platform_name
    which_fn = shutil.which if which is None else which
    trashed: list[str] = []
    failed: list[tuple[str, str]] = []

    if plat == "win32":
        backend = "win32-recycle-bin"
        for raw in paths:
            p = Path(raw)
            if not p.exists() and not p.is_symlink():
                failed.append((raw, "Item no longer exists"))
                continue
            try:
                win32_trash_fn(str(p))
            except OSError as exc:
                failed.append((raw, str(exc)))
            else:
                trashed.append(raw)
        return TrashOutcome(tuple(trashed), tuple(failed), backend)

    gio = which_fn("gio")
    trash_put = which_fn("trash-put")
    backend = "gio-trash" if gio else ("trash-put" if trash_put else "xdg-trash")

    for raw in paths:
        p = Path(raw)
        if not p.exists() and not p.is_symlink():
            failed.append((raw, "Item no longer exists"))
            continue
        try:
            if gio:
                res = run_cmd([gio, "trash", "--", str(p)], capture_output=True, text=True, check=False, timeout=15)
                rc = getattr(res, "returncode", 0)
                if rc != 0:
                    stderr = (getattr(res, "stderr", "") or "").strip()
                    raise OSError(stderr or f"gio trash exited {rc}")
            elif trash_put:
                res = run_cmd([trash_put, "--", str(p)], capture_output=True, text=True, check=False, timeout=15)
                rc = getattr(res, "returncode", 0)
                if rc != 0:
                    stderr = (getattr(res, "stderr", "") or "").strip()
                    raise OSError(stderr or f"trash-put exited {rc}")
            else:
                _xdg_trash_fallback(p)
        except (OSError, subprocess.SubprocessError) as exc:
            failed.append((raw, str(exc)))
        else:
            trashed.append(raw)

    return TrashOutcome(tuple(trashed), tuple(failed), backend)
