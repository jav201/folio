"""Atomic JSON persistence (schema v2) for grouped pins, recents, frecency, archive & destinations."""
from __future__ import annotations

import json
import ntpath
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from folio.fs_safe import is_valid_path_input, probe_dir_access, safe_is_dir
from folio.models import norm_key

MAX_PINS_PER_GROUP = 9
MAX_RECENTS = 24
MAX_DESTS_PER_GROUP = 6
MAX_COMMAND_HISTORY = 12
MAX_DISMISSED_PLACES = 200
DEFAULT_GROUP = "General"
ARCHIVE_GROUP = "Archive"


class BookmarkStorageError(RuntimeError):
    """Raised when bookmark storage cannot be written safely."""


@dataclass(frozen=True, slots=True)
class Bookmark:
    label: str
    path: str
    group: str = DEFAULT_GROUP
    archived: bool = False
    visits: int = 0
    last_opened: str = ""


@dataclass(frozen=True, slots=True)
class RecentRoot:
    label: str
    path: str
    last_opened: str
    group: str = DEFAULT_GROUP
    visits: int = 1
    archived: bool = False


@dataclass(frozen=True, slots=True)
class RootSummary:
    """Unified frecency-ranked record across pinned, recent, and archived roots."""

    label: str
    path: str
    group: str
    pinned: bool
    archived: bool
    offline: bool
    visits: int
    last_opened: str


@dataclass(frozen=True, slots=True)
class RecentDestination:
    label: str
    path: str
    group: str
    uses: int
    last_used: str


def default_config_dir() -> Path:
    """Resolve folio's local config directory (Windows-first, Linux/XDG secondary)."""
    override = os.environ.get("FOLIO_HOME", "").strip()
    if override:
        return Path(override)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            return Path(local_app) / "folio"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return Path(xdg) / "folio"
    return Path.home() / ".config" / "folio"


def default_bookmarks_path() -> Path:
    return default_config_dir() / "bookmarks.json"


def _label_for_path(path: str) -> str:
    p = Path(path)
    return p.name or str(p)


def _clean_group(group: str | None) -> str:
    cleaned = (group or "").strip()
    return cleaned or DEFAULT_GROUP


def _safe_norm_key(path: str) -> str:
    """Normalize a path key safely, returning '' on empty/NUL input or deleted-CWD errors.

    UNC paths strip trailing slashes/backslashes and casefold consistently across platforms.
    """
    if not is_valid_path_input(path):
        return ""
    raw = str(path)
    norm_slash = raw.replace("/", "\\")
    if norm_slash.lower().startswith("\\\\?\\unc\\"):
        rest = norm_slash[8:].lstrip("\\")
        if not rest:
            return ""
        normed = ntpath.normpath("\\\\" + rest).rstrip("\\")
        return normed.casefold() if normed and normed != "\\\\" else ""
    if (
        norm_slash.startswith("\\\\")
        and not norm_slash.startswith(("\\\\?\\", "\\\\.\\"))
        and len(norm_slash) > 2
        and norm_slash[2] != "\\"
    ):
        normed = ntpath.normpath(norm_slash).rstrip("\\")
        return normed.casefold() if normed and normed != "\\\\" else ""
    try:
        return norm_key(raw)
    except (OSError, RuntimeError, ValueError):
        return ""


class BookmarkStore:
    """Persisted store for grouped [1]-[9] pins, recents, archive, frecency & recent destinations."""

    SCHEMA_VERSION = 2

    def __init__(
        self,
        storage_path: str | Path | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._path = Path(storage_path) if storage_path else default_bookmarks_path()
        self._clock = clock
        self._pins: list[Bookmark] = []
        self._recents: list[RecentRoot] = []
        self._destinations: list[RecentDestination] = []
        self._preferences: dict[str, str] = {}
        self._recent_commands: list[str] = []
        self._dismissed_places: list[str] = []
        self._last_root: str = ""
        self._storage_error: str = ""
        self._loaded = False

    @property
    def storage_path(self) -> Path:
        return self._path

    @property
    def storage_error(self) -> str:
        return self._storage_error

    @property
    def pins(self) -> tuple[Bookmark, ...]:
        self.load()
        return tuple(b for b in self._pins if not b.archived)

    @property
    def all_pins(self) -> tuple[Bookmark, ...]:
        self.load()
        return tuple(self._pins)

    @property
    def recents(self) -> tuple[RecentRoot, ...]:
        self.load()
        return tuple(self._recents)

    @property
    def last_root(self) -> str:
        self.load()
        return self._last_root

    @property
    def preferences(self) -> dict[str, str]:
        self.load()
        return dict(self._preferences)

    def get_pref(self, key: str, default: str = "") -> str:
        self.load()
        return self._preferences.get(key, default)

    def set_pref(self, key: str, value: str) -> None:
        self.load()
        cleaned_key = key.strip()
        cleaned_val = value.strip()
        if not cleaned_key:
            return
        if self._preferences.get(cleaned_key) == cleaned_val:
            return
        self._preferences[cleaned_key] = cleaned_val
        self._save()

    @property
    def recent_commands(self) -> tuple[str, ...]:
        self.load()
        return tuple(self._recent_commands)

    @property
    def dismissed_places(self) -> list[str]:
        self.load()
        return list(self._dismissed_places)

    def dismiss_place(self, path: str) -> bool:
        """Persist a dismissed Smart Place normalized key with newest-kept cap."""
        self.load()
        key = _safe_norm_key(path)
        if not key or key in self._dismissed_places:
            return False
        self._dismissed_places.insert(0, key)
        del self._dismissed_places[MAX_DISMISSED_PLACES:]
        self._save()
        return True

    def is_dismissed(self, path: str) -> bool:
        """Return True if path matches a dismissed Smart Place key safely."""
        self.load()
        key = _safe_norm_key(path)
        if not key:
            return False
        return key in self._dismissed_places

    def restore_dismissed_places(self) -> int:
        """Clear all dismissed Smart Place keys, saving atomically if non-empty."""
        self.load()
        count = len(self._dismissed_places)
        if count == 0:
            return 0
        self._dismissed_places.clear()
        self._save()
        return count

    def record_command(self, command: str) -> None:
        """Record an ad-hoc PowerShell command in MRU history (deduplicated, capped)."""
        self.load()
        cleaned = command.strip().lstrip(">").strip()
        if not cleaned:
            return
        self._recent_commands = [c for c in self._recent_commands if c.casefold() != cleaned.casefold()]
        self._recent_commands.insert(0, cleaned)
        del self._recent_commands[MAX_COMMAND_HISTORY:]
        self._save()

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._storage_error = f"Bookmarks unreadable; running in memory ({exc})"
            return
        if not isinstance(raw, dict) or raw.get("version") not in {1, self.SCHEMA_VERSION}:
            self._storage_error = "Unsupported bookmarks schema; running in memory"
            return

        pins: list[Bookmark] = []
        seen_pins: set[str] = set()
        for item in raw.get("pins", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and is_valid_path_input(item["path"]):
                key = _safe_norm_key(item["path"]) or f"\x00raw:{item['path']}"
                if key not in seen_pins:
                    seen_pins.add(key)
                    label = item.get("label") if isinstance(item.get("label"), str) and item["label"].strip() else _label_for_path(item["path"])
                    grp = _clean_group(item.get("group") if isinstance(item.get("group"), str) else DEFAULT_GROUP)
                    archived = bool(item.get("archived", False))
                    visits = int(item.get("visits", 0)) if isinstance(item.get("visits"), int) else 0
                    last_op = item.get("last_opened") if isinstance(item.get("last_opened"), str) else ""
                    pins.append(Bookmark(label=label, path=item["path"], group=grp, archived=archived, visits=visits, last_opened=last_op))

        recents: list[RecentRoot] = []
        seen_recents: set[str] = set()
        for item in raw.get("recents", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and is_valid_path_input(item["path"]):
                key = _safe_norm_key(item["path"]) or f"\x00raw:{item['path']}"
                if key not in seen_recents and len(recents) < MAX_RECENTS:
                    seen_recents.add(key)
                    label = item.get("label") if isinstance(item.get("label"), str) and item["label"].strip() else _label_for_path(item["path"])
                    ts = item.get("last_opened") if isinstance(item.get("last_opened"), str) else ""
                    grp = _clean_group(item.get("group") if isinstance(item.get("group"), str) else DEFAULT_GROUP)
                    visits = int(item.get("visits", 1)) if isinstance(item.get("visits"), int) else 1
                    archived = bool(item.get("archived", False))
                    recents.append(RecentRoot(label=label, path=item["path"], last_opened=ts, group=grp, visits=visits, archived=archived))

        dests: list[RecentDestination] = []
        for item in raw.get("destinations", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].strip():
                label = item.get("label") if isinstance(item.get("label"), str) and item["label"].strip() else _label_for_path(item["path"])
                grp = _clean_group(item.get("group") if isinstance(item.get("group"), str) else DEFAULT_GROUP)
                uses = int(item.get("uses", 1)) if isinstance(item.get("uses"), int) else 1
                last_used = item.get("last_used") if isinstance(item.get("last_used"), str) else ""
                dests.append(RecentDestination(label=label, path=item["path"], group=grp, uses=uses, last_used=last_used))

        prefs: dict[str, str] = {}
        raw_prefs = raw.get("preferences", {})
        if isinstance(raw_prefs, dict):
            for k, v in raw_prefs.items():
                if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                    prefs[k.strip()] = v.strip()

        cmds: list[str] = []
        seen_cmds: set[str] = set()
        raw_cmds = raw.get("recent_commands", [])
        if isinstance(raw_cmds, list):
            for item in raw_cmds:
                if isinstance(item, str) and item.strip():
                    c = item.strip()
                    ck = c.casefold()
                    if ck not in seen_cmds and len(cmds) < MAX_COMMAND_HISTORY:
                        seen_cmds.add(ck)
                        cmds.append(c)

        dismissed: list[str] = []
        seen_dismissed: set[str] = set()
        raw_dismissed = raw.get("dismissed_places", [])
        if isinstance(raw_dismissed, list):
            for item in raw_dismissed:
                if isinstance(item, str) and is_valid_path_input(item):
                    dk = _safe_norm_key(item)
                    if dk and dk not in seen_dismissed and len(dismissed) < MAX_DISMISSED_PLACES:
                        seen_dismissed.add(dk)
                        dismissed.append(dk)

        last = raw.get("last_root", "")
        self._pins = pins
        self._recents = recents
        self._destinations = dests
        self._preferences = prefs
        self._recent_commands = cmds
        self._dismissed_places = dismissed
        self._last_root = last if isinstance(last, str) else ""
        self._storage_error = ""

    def _save(self) -> None:
        payload = {
            "version": self.SCHEMA_VERSION,
            "last_root": self._last_root,
            "pins": [
                {
                    "label": b.label,
                    "path": b.path,
                    "group": b.group,
                    "archived": b.archived,
                    "visits": b.visits,
                    "last_opened": b.last_opened,
                }
                for b in self._pins
            ],
            "recents": [
                {
                    "label": r.label,
                    "path": r.path,
                    "last_opened": r.last_opened,
                    "group": r.group,
                    "visits": r.visits,
                    "archived": r.archived,
                }
                for r in self._recents
            ],
            "destinations": [
                {
                    "label": d.label,
                    "path": d.path,
                    "group": d.group,
                    "uses": d.uses,
                    "last_used": d.last_used,
                }
                for d in self._destinations
            ],
            "preferences": dict(self._preferences),
            "recent_commands": list(self._recent_commands),
            "dismissed_places": list(self._dismissed_places),
        }
        tmp_path: str | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self._path.parent),
                prefix="bookmarks-",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                json.dump(payload, fh, indent=2, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self._path)
            tmp_path = None
            self._storage_error = ""
        except OSError as exc:
            self._storage_error = f"Could not save bookmarks ({exc})"
            raise BookmarkStorageError(self._storage_error) from exc
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    # --- Group & Pin Operations ---

    def groups(self) -> tuple[str, ...]:
        """Ordered list of active group names (always includes DEFAULT_GROUP if empty; Archive last if populated)."""
        self.load()
        seen: list[str] = []
        for b in self._pins:
            if not b.archived and b.group not in seen:
                seen.append(b.group)
        if not seen:
            seen.append(DEFAULT_GROUP)
        has_archived = any(b.archived for b in self._pins) or any(r.archived for r in self._recents)
        if has_archived and ARCHIVE_GROUP not in seen:
            seen.append(ARCHIVE_GROUP)
        return tuple(seen)

    def pins_in_group(self, group: str) -> tuple[Bookmark, ...]:
        """Return pins belonging to `group` (or archived items when `group == ARCHIVE_GROUP`)."""
        self.load()
        if group == ARCHIVE_GROUP:
            return tuple(b for b in self._pins if b.archived)
        return tuple(b for b in self._pins if not b.archived and b.group.casefold() == group.casefold())

    def get_pin(self, slot: int, group: str | None = None) -> Bookmark | None:
        """Return 1-based pinned slot [1]-[9] within `group` (or across active pins if `group is None`)."""
        self.load()
        pool = self.pins_in_group(group) if group is not None else self.pins
        if 1 <= slot <= len(pool):
            return pool[slot - 1]
        return None

    def is_pinned(self, path: str) -> bool:
        self.load()
        key = _safe_norm_key(path)
        if not key:
            return False
        return any(_safe_norm_key(b.path) == key and not b.archived for b in self._pins)

    def group_for_path(self, path: str) -> str:
        self.load()
        key = _safe_norm_key(path)
        if not key:
            return DEFAULT_GROUP
        for b in self._pins:
            if _safe_norm_key(b.path) == key:
                return ARCHIVE_GROUP if b.archived else b.group
        for r in self._recents:
            if _safe_norm_key(r.path) == key:
                return ARCHIVE_GROUP if r.archived else r.group
        return DEFAULT_GROUP

    def pin(self, path: str, label: str | None = None, *, group: str = DEFAULT_GROUP) -> Bookmark:
        """Pin a folder to `group` (max 9 per group) or update its label/group if already pinned."""
        self.load()
        abs_path = os.path.abspath(path)
        key = norm_key(abs_path)
        chosen_label = (label or "").strip() or _label_for_path(abs_path)
        chosen_group = _clean_group(group)
        if chosen_group == ARCHIVE_GROUP:
            chosen_group = DEFAULT_GROUP

        for idx, existing in enumerate(self._pins):
            if norm_key(existing.path) == key:
                if existing.group.casefold() != chosen_group.casefold() or existing.archived:
                    if len(self.pins_in_group(chosen_group)) >= MAX_PINS_PER_GROUP:
                        raise ValueError(f"Maximum of {MAX_PINS_PER_GROUP} pinned folders in '{chosen_group}'")
                updated = Bookmark(
                    label=chosen_label,
                    path=abs_path,
                    group=chosen_group,
                    archived=False,
                    visits=existing.visits,
                    last_opened=existing.last_opened,
                )
                self._pins[idx] = updated
                self._sync_recent_group(key, chosen_group, archived=False)
                self._save()
                return updated

        if len(self.pins_in_group(chosen_group)) >= MAX_PINS_PER_GROUP:
            raise ValueError(f"Maximum of {MAX_PINS_PER_GROUP} pinned folders in '{chosen_group}'; unpin or use another group")
        bm = Bookmark(label=chosen_label, path=abs_path, group=chosen_group, archived=False)
        self._pins.append(bm)
        self._sync_recent_group(key, chosen_group, archived=False)
        self._save()
        return bm

    def unpin(self, path: str) -> bool:
        self.load()
        key = norm_key(path)
        before = len(self._pins)
        self._pins = [b for b in self._pins if norm_key(b.path) != key]
        if len(self._pins) != before:
            self._save()
            return True
        return False

    def assign_group(self, path: str, group: str) -> Bookmark:
        """Assign a folder to a named group (pinning it there if not yet pinned)."""
        return self.pin(path, group=group)

    def rename_group(self, old_name: str, new_name: str) -> int:
        """Rename a folder group across pins, recents, destinations, and saved preference."""
        self.load()
        src = old_name.strip()
        dst = new_name.strip()
        if not src or not dst:
            raise ValueError("Group name cannot be empty")
        if src.casefold() == ARCHIVE_GROUP.casefold() or dst.casefold() == ARCHIVE_GROUP.casefold():
            raise ValueError(f"'{ARCHIVE_GROUP}' is reserved and cannot be renamed")
        if src == dst:
            return 0

        merging = src.casefold() != dst.casefold()
        if merging:
            src_active = [b for b in self._pins if not b.archived and b.group.casefold() == src.casefold()]
            dst_active = [b for b in self._pins if not b.archived and b.group.casefold() == dst.casefold()]
            if len(src_active) + len(dst_active) > MAX_PINS_PER_GROUP:
                raise ValueError(
                    f"Merging '{src}' into '{dst}' exceeds {MAX_PINS_PER_GROUP} pins; unpin an item first"
                )

        updated = 0
        for idx, b in enumerate(self._pins):
            if b.group.casefold() == src.casefold():
                self._pins[idx] = Bookmark(b.label, b.path, dst, b.archived, b.visits, b.last_opened)
                updated += 1
        for idx, r in enumerate(self._recents):
            if r.group.casefold() == src.casefold():
                self._recents[idx] = RecentRoot(r.label, r.path, r.last_opened, dst, r.visits, r.archived)
                updated += 1
        for idx, d in enumerate(self._destinations):
            if d.group.casefold() == src.casefold():
                self._destinations[idx] = RecentDestination(d.label, d.path, dst, d.uses, d.last_used)
                updated += 1
        if self._preferences.get("active_group", "").casefold() == src.casefold():
            self._preferences["active_group"] = dst
        if updated:
            self._save()
        return updated

    def delete_group(self, name: str) -> int:
        """Delete a named group, safely migrating all its folders back to General (zero lost roots)."""
        self.load()
        src = name.strip()
        if not src:
            raise ValueError("Group name cannot be empty")
        if src.casefold() in {DEFAULT_GROUP.casefold(), ARCHIVE_GROUP.casefold()}:
            raise ValueError(f"'{src}' is a built-in group and cannot be deleted")

        gen_active_count = sum(1 for b in self._pins if not b.archived and b.group.casefold() == DEFAULT_GROUP.casefold())
        migrated = 0
        new_pins: list[Bookmark] = []
        overflow_recents: list[RecentRoot] = []
        stamp = self._clock().isoformat(timespec="seconds")

        for b in self._pins:
            if b.group.casefold() == src.casefold():
                migrated += 1
                if b.archived:
                    new_pins.append(Bookmark(b.label, b.path, DEFAULT_GROUP, True, b.visits, b.last_opened))
                elif gen_active_count < MAX_PINS_PER_GROUP:
                    gen_active_count += 1
                    new_pins.append(Bookmark(b.label, b.path, DEFAULT_GROUP, False, b.visits, b.last_opened))
                else:
                    # Preserve overflow pin in recents rather than dropping the folder
                    overflow_recents.append(
                        RecentRoot(b.label, b.path, b.last_opened or stamp, DEFAULT_GROUP, max(1, b.visits), False)
                    )
            else:
                new_pins.append(b)
        self._pins = new_pins

        existing_recent_keys = {norm_key(r.path) for r in self._recents}
        for idx, r in enumerate(self._recents):
            if r.group.casefold() == src.casefold():
                self._recents[idx] = RecentRoot(r.label, r.path, r.last_opened, DEFAULT_GROUP, r.visits, r.archived)
                migrated += 1
        for ov in overflow_recents:
            if norm_key(ov.path) not in existing_recent_keys:
                self._recents.append(ov)
                existing_recent_keys.add(norm_key(ov.path))
        self._recents = self._recents[:MAX_RECENTS]

        for idx, d in enumerate(self._destinations):
            if d.group.casefold() == src.casefold():
                self._destinations[idx] = RecentDestination(d.label, d.path, DEFAULT_GROUP, d.uses, d.last_used)
                migrated += 1

        if self._preferences.get("active_group", "").casefold() == src.casefold():
            self._preferences["active_group"] = DEFAULT_GROUP
        if migrated:
            self._save()
        return migrated

    def relink_path(self, old_path: str, new_path: str, *, label: str | None = None) -> RootSummary:
        """Relink an offline or moved pinned/recent root to a new existing directory, preserving metadata."""
        self.load()
        raw_new = "" if new_path is None else str(new_path)
        cleaned = raw_new.strip().strip('"').strip("'")
        if not is_valid_path_input(cleaned):
            raise ValueError(f"Relink target is not an existing folder: {new_path}")
        try:
            cand = Path(cleaned).expanduser()
        except (PermissionError, OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Relink target cannot be resolved: {new_path} ({exc})") from exc
        if not safe_is_dir(cand):
            raise ValueError(f"Relink target is not an existing folder: {new_path}")
        access = probe_dir_access(cand)
        if access != "ok":
            raise ValueError(f"Relink target is not accessible ({access}): {new_path}")
        try:
            abs_new = str(cand.resolve())
        except (PermissionError, OSError, RuntimeError, ValueError) as exc:
            raise ValueError(f"Relink target cannot be resolved: {new_path} ({exc})") from exc
        old_key = _safe_norm_key(old_path)
        new_key = _safe_norm_key(abs_new)
        if not new_key:
            raise ValueError(f"Relink target cannot be normalized: {new_path}")
        if not old_key:
            raise ValueError("Selected folder was not found in pins or recents")
        old_default_lbl = _label_for_path(old_path)
        new_default_lbl = _label_for_path(abs_new)

        if new_key != old_key and any(_safe_norm_key(b.path) == new_key for b in self._pins):
            raise ValueError(f"'{new_default_lbl}' is already pinned separately")

        found = False
        result_label = (label or "").strip() or new_default_lbl
        result_group = DEFAULT_GROUP
        result_pinned = False
        result_archived = False
        result_visits = 0
        result_opened = ""

        for idx, b in enumerate(self._pins):
            if _safe_norm_key(b.path) == old_key:
                found = True
                chosen_lbl = (label or "").strip() or (new_default_lbl if b.label == old_default_lbl else b.label)
                self._pins[idx] = Bookmark(chosen_lbl, abs_new, b.group, b.archived, b.visits, b.last_opened)
                result_label, result_group = chosen_lbl, (ARCHIVE_GROUP if b.archived else b.group)
                result_pinned, result_archived = not b.archived, b.archived
                result_visits, result_opened = b.visits, b.last_opened
                break

        updated_recents: list[RecentRoot] = []
        seen_r: set[str] = set()
        for r in self._recents:
            rk = _safe_norm_key(r.path)
            if rk == old_key:
                found = True
                chosen_lbl = (label or "").strip() or (new_default_lbl if r.label == old_default_lbl else r.label)
                if new_key not in seen_r:
                    seen_r.add(new_key)
                    updated_recents.append(RecentRoot(chosen_lbl, abs_new, r.last_opened, r.group, r.visits, r.archived))
                if not result_pinned:
                    result_label = chosen_lbl
                    result_group = ARCHIVE_GROUP if r.archived else r.group
                    result_archived = r.archived
                result_visits = max(result_visits, r.visits)
                result_opened = max(result_opened, r.last_opened)
            else:
                dedup_rk = rk or f"\x00raw:{r.path}"
                if dedup_rk not in seen_r:
                    seen_r.add(dedup_rk)
                    updated_recents.append(r)
        self._recents = updated_recents

        if not found:
            raise ValueError("Selected folder was not found in pins or recents")

        if self._last_root and _safe_norm_key(self._last_root) == old_key:
            self._last_root = abs_new

        self._save()
        return RootSummary(
            label=result_label,
            path=abs_new,
            group=result_group,
            pinned=result_pinned,
            archived=result_archived,
            offline=False,
            visits=result_visits,
            last_opened=result_opened,
        )

    def toggle_archive(self, path: str) -> bool:
        """Toggle archived status for a pinned/recent root. Returns True if now archived."""
        self.load()
        abs_path = os.path.abspath(path)
        key = norm_key(abs_path)
        now_archived: bool | None = None

        for idx, b in enumerate(self._pins):
            if norm_key(b.path) == key:
                now_archived = not b.archived
                self._pins[idx] = Bookmark(
                    b.label, b.path, b.group, archived=now_archived, visits=b.visits, last_opened=b.last_opened,
                )
                break

        for idx, r in enumerate(self._recents):
            if norm_key(r.path) == key:
                if now_archived is None:
                    now_archived = not r.archived
                self._recents[idx] = RecentRoot(
                    r.label, r.path, r.last_opened, group=r.group, visits=r.visits, archived=now_archived,
                )
                break

        if now_archived is None:
            now_archived = True
            self._pins.append(Bookmark(_label_for_path(abs_path), abs_path, DEFAULT_GROUP, archived=True))

        self._save()
        return now_archived

    def _sync_recent_group(self, key: str, group: str, *, archived: bool) -> None:
        for idx, r in enumerate(self._recents):
            if norm_key(r.path) == key:
                self._recents[idx] = RecentRoot(r.label, r.path, r.last_opened, group=group, visits=r.visits, archived=archived)

    # --- Recents & Frecency ---

    def record_recent(self, path: str, label: str | None = None) -> RecentRoot:
        self.load()
        abs_path = os.path.abspath(path)
        key = norm_key(abs_path)
        chosen_label = (label or "").strip() or _label_for_path(abs_path)
        stamp = self._clock().isoformat(timespec="seconds")

        prev = next((r for r in self._recents if norm_key(r.path) == key), None)
        visits = (prev.visits + 1) if prev is not None else 1
        group = prev.group if prev is not None else DEFAULT_GROUP
        archived = prev.archived if prev is not None else False

        for idx, b in enumerate(self._pins):
            if norm_key(b.path) == key:
                group = b.group
                archived = b.archived
                visits = max(visits, b.visits + 1)
                self._pins[idx] = Bookmark(b.label, b.path, b.group, archived=b.archived, visits=visits, last_opened=stamp)
                break

        entry = RecentRoot(label=chosen_label, path=abs_path, last_opened=stamp, group=group, visits=visits, archived=archived)
        self._recents = [entry] + [r for r in self._recents if norm_key(r.path) != key]
        self._recents = self._recents[:MAX_RECENTS]
        self._last_root = abs_path
        self._save()
        return entry

    def all_roots_by_frecency(self, *, exists_fn: Callable[[str], bool] = safe_is_dir) -> list[RootSummary]:
        """Return unified pinned + recent + archived roots ranked by active status & visit frecency."""
        self.load()

        def _is_online(raw_path: str) -> bool:
            if not is_valid_path_input(raw_path):
                return False
            try:
                return bool(exists_fn(raw_path))
            except (PermissionError, OSError, RuntimeError, ValueError):
                return False

        merged: dict[str, RootSummary] = {}
        for b in self._pins:
            key = _safe_norm_key(b.path) or f"\x00raw:{b.path}"
            merged[key] = RootSummary(
                label=b.label,
                path=b.path,
                group=ARCHIVE_GROUP if b.archived else b.group,
                pinned=not b.archived,
                archived=b.archived,
                offline=not _is_online(b.path),
                visits=b.visits,
                last_opened=b.last_opened,
            )
        for r in self._recents:
            key = _safe_norm_key(r.path) or f"\x00raw:{r.path}"
            if key in merged:
                cur = merged[key]
                merged[key] = RootSummary(
                    label=cur.label,
                    path=cur.path,
                    group=cur.group,
                    pinned=cur.pinned,
                    archived=cur.archived,
                    offline=cur.offline,
                    visits=max(cur.visits, r.visits),
                    last_opened=max(cur.last_opened, r.last_opened),
                )
            else:
                merged[key] = RootSummary(
                    label=r.label,
                    path=r.path,
                    group=ARCHIVE_GROUP if r.archived else r.group,
                    pinned=False,
                    archived=r.archived,
                    offline=not _is_online(r.path),
                    visits=r.visits,
                    last_opened=r.last_opened,
                )
        return sorted(
            merged.values(),
            key=lambda s: (s.archived, -s.visits, s.last_opened == "", s.label.casefold()),
        )

    # --- BL-03 Remembered Recent Destinations ---

    def record_destination(self, dest_path: str, group: str = DEFAULT_GROUP) -> RecentDestination:
        self.load()
        abs_path = os.path.abspath(dest_path)
        key = norm_key(abs_path)
        grp = _clean_group(group)
        stamp = self._clock().isoformat(timespec="seconds")

        existing = next(
            (d for d in self._destinations if norm_key(d.path) == key and d.group.casefold() == grp.casefold()),
            None,
        )
        uses = (existing.uses + 1) if existing is not None else 1
        updated = RecentDestination(label=_label_for_path(abs_path), path=abs_path, group=grp, uses=uses, last_used=stamp)

        rest = [d for d in self._destinations if not (norm_key(d.path) == key and d.group.casefold() == grp.casefold())]
        same_grp = [updated] + [d for d in rest if d.group.casefold() == grp.casefold()]
        other_grp = [d for d in rest if d.group.casefold() != grp.casefold()]
        self._destinations = same_grp[:MAX_DESTS_PER_GROUP] + other_grp
        self._save()
        return updated

    def recent_destinations(self, group: str | None = None, limit: int = 3) -> tuple[RecentDestination, ...]:
        """Return top remembered destinations, prioritizing `group` then global usage frequency."""
        self.load()
        grp_cf = group.casefold() if group else ""
        ranked = sorted(
            self._destinations,
            key=lambda d: (0 if (grp_cf and d.group.casefold() == grp_cf) else 1, -d.uses, d.last_used),
        )
        deduped: list[RecentDestination] = []
        seen: set[str] = set()
        for d in ranked:
            k = norm_key(d.path)
            if k not in seen:
                seen.add(k)
                deduped.append(d)
                if len(deduped) >= limit:
                    break
        return tuple(deduped)
