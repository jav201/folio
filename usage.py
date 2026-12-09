from __future__ import annotations

import json
import os
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable


class UsageStorageError(Exception):
    pass


@dataclass(frozen=True)
class ViewerEvent:
    identifier: str
    opened_at: datetime


@dataclass(frozen=True)
class UsageSnapshot:
    total: int
    shown: int
    last_opened: datetime | None
    window: str
    series: tuple[tuple[str, int], ...]


def default_history_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "ArchiveSurvey" / "viewer-history.json"
    return Path.home() / ".archive-survey" / "viewer-history.json"


class ViewerHistory:
    STORAGE_VERSION = 1

    def __init__(self, clock: Callable[[], datetime] = datetime.now, storage_path: str | Path | None = None) -> None:
        self._clock = clock
        self._project = ""
        self._projects: dict[str, dict[str, list[ViewerEvent]]] = {}
        self._storage_path = Path(storage_path) if storage_path else None
        self._storage_loaded = False
        self._persistence = False
        self._store_exists = False
        self._storage_error = ""

    @property
    def persistence_enabled(self) -> bool:
        return self._persistence

    @property
    def storage_path(self) -> str:
        return str(self._storage_path) if self._storage_path is not None else "Not configured"

    @property
    def storage_error(self) -> str:
        return self._storage_error

    @property
    def store_exists(self) -> bool:
        return self._store_exists

    @staticmethod
    def _normalize(path: str) -> str:
        if not path:
            raise ValueError("A project or file path is required")
        return os.path.normcase(os.path.abspath(path))

    @staticmethod
    def _local(moment: datetime) -> datetime:
        return moment.astimezone()

    @staticmethod
    def _inside(project: str, file_path: str) -> bool:
        try:
            return os.path.commonpath((project, file_path)) == project
        except ValueError:
            return False

    def _ensure_loaded(self) -> None:
        if self._storage_loaded or self._storage_path is None:
            return
        self._storage_loaded = True
        try:
            payload = self._read_payload()
            if payload is not None:
                self._store_exists = True
                self._persistence = payload["persistence"]
                if self._persistence:
                    self._projects = self._decode_projects(payload["projects"])
            self._storage_error = ""
        except UsageStorageError as error:
            self._persistence = False
            self._storage_error = str(error)

    def bind_project(self, project_path: str) -> None:
        self._ensure_loaded()
        self._project = self._normalize(project_path)

    def _file_key(self, file_path: str) -> str:
        if not self._project:
            raise ValueError("Bind a project before recording viewer activity")
        key = self._normalize(file_path)
        if not self._inside(self._project, key):
            raise ValueError("Viewer activity must belong to the current project")
        return key

    def record_open(self, file_path: str, opened_at: datetime | None = None) -> datetime:
        moment = self._local(opened_at or self._clock())
        event = ViewerEvent(uuid.uuid4().hex, moment)
        files = self._projects.setdefault(self._project, {})
        files.setdefault(self._file_key(file_path), []).append(event)
        if self._persistence:
            try:
                self._save()
            except UsageStorageError as error:
                self._storage_error = str(error)
        return moment

    def count(self, file_path: str) -> int:
        files = self._projects.get(self._project, {})
        return len(files.get(self._file_key(file_path), ()))

    def project_count(self) -> int:
        if not self._project:
            return 0
        return sum(len(events) for events in self._projects.get(self._project, {}).values())

    def enable_persistence(self) -> None:
        if self._storage_path is None:
            raise UsageStorageError("No history storage path is configured")
        try:
            payload = self._read_payload()
            persisted = self._decode_projects(payload["projects"]) if payload is not None else {}
            merged = self._merge_projects(persisted, self._projects)
            self._write_payload(True, merged)
        except UsageStorageError as error:
            self._storage_error = str(error)
            raise
        self._projects = merged
        self._persistence = True
        self._storage_loaded = True
        self._storage_error = ""

    def disable_persistence(self) -> None:
        if not self._persistence:
            return
        try:
            self._write_payload(False, self._projects)
        except UsageStorageError as error:
            self._storage_error = str(error)
            raise
        self._persistence = False
        self._storage_error = ""

    def toggle_persistence(self) -> bool:
        if self._persistence:
            self.disable_persistence()
        else:
            self.enable_persistence()
        return self._persistence

    def clear_current_project(self) -> int:
        if not self._project:
            raise ValueError("Bind a project before clearing viewer activity")
        try:
            payload = self._read_payload()
            persisted = self._decode_projects(payload["projects"]) if payload is not None else {}
            current = self._projects.get(self._project, {})
            saved = persisted.get(self._project, {})
            identifiers = {
                event.identifier
                for files in (current, saved)
                for events in files.values()
                for event in events
            }
            if payload is not None or self._persistence:
                combined = self._merge_projects(persisted, self._projects) if self._persistence else persisted
                combined.pop(self._project, None)
                self._write_payload(self._persistence, combined)
                if self._persistence:
                    self._projects = combined
            self._projects.pop(self._project, None)
            self._storage_error = ""
            return len(identifiers)
        except UsageStorageError as error:
            self._storage_error = str(error)
            raise

    def _read_payload(self) -> dict | None:
        if self._storage_path is None:
            return None
        try:
            if not self._storage_path.exists():
                return None
            payload = json.loads(self._storage_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise UsageStorageError(f"Cannot read history store: {error}") from error
        if not isinstance(payload, dict) or payload.get("version") != self.STORAGE_VERSION:
            raise UsageStorageError("History store has an unsupported or missing version")
        if type(payload.get("persistence")) is not bool or not isinstance(payload.get("projects"), dict):
            raise UsageStorageError("History store has an invalid preference or project collection")
        return payload

    def _decode_projects(self, projects: dict) -> dict[str, dict[str, list[ViewerEvent]]]:
        decoded: dict[str, dict[str, list[ViewerEvent]]] = {}
        try:
            for raw_root, raw_files in projects.items():
                root = self._normalize(raw_root)
                if root in decoded or not isinstance(raw_files, dict):
                    raise ValueError("duplicate root or invalid file collection")
                files: dict[str, list[ViewerEvent]] = {}
                identifiers: set[str] = set()
                for raw_file, raw_events in raw_files.items():
                    file_key = self._normalize(raw_file)
                    if not self._inside(root, file_key) or file_key in files or not isinstance(raw_events, list):
                        raise ValueError("file outside its project or invalid event collection")
                    events: list[ViewerEvent] = []
                    for record in raw_events:
                        if not isinstance(record, dict) or not isinstance(record.get("id"), str) or not record["id"]:
                            raise ValueError("invalid event identity")
                        if record["id"] in identifiers:
                            raise ValueError("duplicate event identity")
                        if not isinstance(record.get("opened_at"), str):
                            raise ValueError("invalid event timestamp")
                        moment = self._local(datetime.fromisoformat(record["opened_at"]))
                        identifiers.add(record["id"])
                        events.append(ViewerEvent(record["id"], moment))
                    files[file_key] = events
                decoded[root] = files
        except (TypeError, ValueError) as error:
            raise UsageStorageError(f"History store validation failed: {error}") from error
        return decoded

    @staticmethod
    def _merge_projects(
        base: dict[str, dict[str, list[ViewerEvent]]],
        extra: dict[str, dict[str, list[ViewerEvent]]],
    ) -> dict[str, dict[str, list[ViewerEvent]]]:
        merged = {root: {path: list(events) for path, events in files.items()} for root, files in base.items()}
        for root, files in extra.items():
            target = merged.setdefault(root, {})
            for path, events in files.items():
                existing = target.setdefault(path, [])
                identifiers = {event.identifier for event in existing}
                existing.extend(event for event in events if event.identifier not in identifiers)
        return merged

    def _save(self) -> None:
        self._write_payload(self._persistence, self._projects)
        self._storage_error = ""

    def _write_payload(self, persistence: bool, projects: dict[str, dict[str, list[ViewerEvent]]]) -> None:
        if self._storage_path is None:
            raise UsageStorageError("No history storage path is configured")
        encoded = {
            root: {
                path: [
                    {"id": event.identifier, "opened_at": event.opened_at.isoformat(timespec="microseconds")}
                    for event in sorted(events, key=lambda event: (event.opened_at, event.identifier))
                ]
                for path, events in sorted(files.items())
            }
            for root, files in sorted(projects.items())
        }
        payload = {
            "version": self.STORAGE_VERSION,
            "persistence": persistence,
            "projects": encoded,
        }
        temporary = ""
        try:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix="viewer-history-", suffix=".tmp", dir=self._storage_path.parent)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._storage_path)
            temporary = ""
            self._store_exists = True
        except OSError as error:
            raise UsageStorageError(f"Cannot write history store: {error}") from error
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def snapshot(self, file_path: str, period: str, now: datetime | None = None) -> UsageSnapshot:
        moment = self._local(now or self._clock())
        events = [event.opened_at for event in self._projects.get(self._project, {}).get(self._file_key(file_path), [])]
        if period == "days":
            days = [moment.date() - timedelta(days=offset) for offset in reversed(range(7))]
            counts = Counter(event.date() for event in events)
            series = tuple((day.strftime("%a"), counts[day]) for day in days)
            window = (
                f"{days[0]:%d %b} – {moment:%d %b %Y}"
                if days[0].year == moment.year
                else f"{days[0]:%d %b %Y} – {moment:%d %b %Y}"
            )
        elif period == "months":
            months: list[tuple[int, int]] = []
            current = moment.year * 12 + moment.month - 1
            for offset in reversed(range(6)):
                year, zero_based_month = divmod(current - offset, 12)
                months.append((year, zero_based_month + 1))
            counts_by_month = Counter((event.year, event.month) for event in events)
            series = tuple(
                (date(year, month, 1).strftime("%b"), counts_by_month[(year, month)])
                for year, month in months
            )
            first_year, first_month = months[0]
            window = f"{date(first_year, first_month, 1):%b %Y} – {moment:%b %Y}"
        else:
            raise ValueError(f"Unknown usage period: {period}")
        return UsageSnapshot(
            total=len(events),
            shown=sum(value for _, value in series),
            last_opened=max(events, default=None),
            window=window,
            series=series,
        )
