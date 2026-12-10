"""Atomic JSON persistence for pinned quick-access folders ([1]-[9]) and recent roots."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from folio.models import norm_key

MAX_PINS = 9
MAX_RECENTS = 8


class BookmarkStorageError(RuntimeError):
    """Raised when bookmark storage cannot be written safely."""


@dataclass(frozen=True, slots=True)
class Bookmark:
    label: str
    path: str


@dataclass(frozen=True, slots=True)
class RecentRoot:
    label: str
    path: str
    last_opened: str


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


class BookmarkStore:
    """Persisted store for numbered pinned folders, recent roots, and last-opened root."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        storage_path: str | Path | None = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._path = Path(storage_path) if storage_path else default_bookmarks_path()
        self._clock = clock
        self._pins: list[Bookmark] = []
        self._recents: list[RecentRoot] = []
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
        return tuple(self._pins)

    @property
    def recents(self) -> tuple[RecentRoot, ...]:
        self.load()
        return tuple(self._recents)

    @property
    def last_root(self) -> str:
        self.load()
        return self._last_root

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
        if not isinstance(raw, dict) or raw.get("version") != self.SCHEMA_VERSION:
            self._storage_error = "Unsupported bookmarks schema; running in memory"
            return

        pins: list[Bookmark] = []
        seen_pins: set[str] = set()
        for item in raw.get("pins", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].strip():
                key = norm_key(item["path"])
                if key not in seen_pins and len(pins) < MAX_PINS:
                    seen_pins.add(key)
                    label = item.get("label") if isinstance(item.get("label"), str) and item["label"].strip() else _label_for_path(item["path"])
                    pins.append(Bookmark(label=label, path=item["path"]))

        recents: list[RecentRoot] = []
        seen_recents: set[str] = set()
        for item in raw.get("recents", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].strip():
                key = norm_key(item["path"])
                if key not in seen_recents and len(recents) < MAX_RECENTS:
                    seen_recents.add(key)
                    label = item.get("label") if isinstance(item.get("label"), str) and item["label"].strip() else _label_for_path(item["path"])
                    ts = item.get("last_opened") if isinstance(item.get("last_opened"), str) else ""
                    recents.append(RecentRoot(label=label, path=item["path"], last_opened=ts))

        last = raw.get("last_root", "")
        self._pins = pins
        self._recents = recents
        self._last_root = last if isinstance(last, str) else ""
        self._storage_error = ""

    def _save(self) -> None:
        payload = {
            "version": self.SCHEMA_VERSION,
            "last_root": self._last_root,
            "pins": [{"label": b.label, "path": b.path} for b in self._pins],
            "recents": [{"label": r.label, "path": r.path, "last_opened": r.last_opened} for r in self._recents],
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

    def is_pinned(self, path: str) -> bool:
        self.load()
        key = norm_key(path)
        return any(norm_key(b.path) == key for b in self._pins)

    def pin(self, path: str, label: str | None = None) -> Bookmark:
        """Pin a folder to the next available slot ([1]-[9]) or update its label if already pinned."""
        self.load()
        abs_path = os.path.abspath(path)
        key = norm_key(abs_path)
        chosen_label = (label or "").strip() or _label_for_path(abs_path)
        for idx, existing in enumerate(self._pins):
            if norm_key(existing.path) == key:
                updated = Bookmark(label=chosen_label, path=abs_path)
                self._pins[idx] = updated
                self._save()
                return updated
        if len(self._pins) >= MAX_PINS:
            raise ValueError(f"Maximum of {MAX_PINS} pinned folders reached; unpin one first")
        bm = Bookmark(label=chosen_label, path=abs_path)
        self._pins.append(bm)
        self._save()
        return bm

    def unpin(self, path: str) -> bool:
        """Remove a pinned folder by path. Returns True if removed."""
        self.load()
        key = norm_key(path)
        before = len(self._pins)
        self._pins = [b for b in self._pins if norm_key(b.path) != key]
        if len(self._pins) != before:
            self._save()
            return True
        return False

    def get_pin(self, slot: int) -> Bookmark | None:
        """Return pinned bookmark for 1-based slot [1]-[9], or None."""
        self.load()
        if 1 <= slot <= len(self._pins):
            return self._pins[slot - 1]
        return None

    def record_recent(self, path: str, label: str | None = None) -> RecentRoot:
        """Record a recently opened project root and persist it as `last_root`."""
        self.load()
        abs_path = os.path.abspath(path)
        key = norm_key(abs_path)
        chosen_label = (label or "").strip() or _label_for_path(abs_path)
        stamp = self._clock().isoformat(timespec="seconds")
        entry = RecentRoot(label=chosen_label, path=abs_path, last_opened=stamp)
        self._recents = [entry] + [r for r in self._recents if norm_key(r.path) != key]
        self._recents = self._recents[:MAX_RECENTS]
        self._last_root = abs_path
        self._save()
        return entry
