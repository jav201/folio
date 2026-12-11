"""Pure domain models, tree filtering/sorting, format profiles, and marked queue."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Sequence

SORT_MODES = ("name_asc", "name_desc", "size_desc", "modified_desc")
SORT_LABELS: dict[str, str] = {
    "name_asc": "NAME A-Z",
    "name_desc": "NAME Z-A",
    "size_desc": "SIZE ↓",
    "modified_desc": "RECENT ↓",
    "matches_desc": "HITS ↓",
}

_BINARY_EXTS = frozenset({".bin", ".hex", ".s19", ".mot", ".s28", ".s37", ".elf", ".exe", ".dll", ".so", ".img"})
_SOURCE_EXTS = frozenset({
    ".a2l", ".mac", ".py", ".c", ".h", ".cpp", ".hpp", ".rs", ".js", ".ts",
    ".json", ".yml", ".yaml", ".toml", ".xml", ".cdfx", ".md", ".txt", ".sh", ".ps1", ".sql",
})
_OFFICE_EXTS = frozenset({".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".odt"})
_DATA_EXTS = frozenset({".csv", ".tsv", ".parquet", ".log", ".ini", ".cfg"})


def norm_key(path: str) -> str:
    """Normalized key for deduplicating filesystem paths (case-insensitive on Windows)."""
    return os.path.normcase(os.path.abspath(path))


def classify_suffix(name: str, is_dir: bool, is_link: bool = False) -> tuple[str, str]:
    """Return (filetype_label, profile_bucket) from filename suffix without reading content."""
    if is_link:
        return ("Link · not followed", "Other")
    if is_dir:
        return ("Folder", "Folder")
    suffix = Path(name).suffix.lower()
    if not suffix:
        return ("File", "Other")
    label = suffix.lstrip(".").upper()
    if suffix in _BINARY_EXTS:
        return (label, "BIN / HEX / S19")
    if suffix in _SOURCE_EXTS:
        return (label, "A2L / Source")
    if suffix in _OFFICE_EXTS:
        return (label, "Office / PDF")
    if suffix in _DATA_EXTS:
        return (label, "CSV / Data")
    return (label, "Other")


@dataclass
class Entry:
    uid: str
    name: str
    kind: str  # "folder" | "file"
    path: str
    files: int | None = 0
    size: int | None = 0
    direct_files: int = 0
    direct_bytes: int = 0
    modified: float | None = None
    created: float | None = None
    filetype: str = "Folder"
    state: str = "fresh"  # fresh | partial | stale | denied | offline | encrypted
    issue: str = ""
    is_link: bool = False
    scanned_at: str = "—"
    scan_generation: int = 0
    has_complete: bool = False
    matches: int = 0
    direct_buckets: dict[str, int] = field(default_factory=dict)
    bucket_totals: dict[str, int] = field(default_factory=dict)
    children: list[Entry] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class MarkedItem:
    path: str
    name: str
    kind: str
    size: int | None
    root_path: str


class MarkedQueue:
    """Cross-folder staging queue of marked files and folders."""

    def __init__(self) -> None:
        self._items: dict[str, MarkedItem] = {}

    def toggle(self, entry: Entry, root_path: str) -> bool:
        """Toggle an entry in the marked queue. Returns True if now marked."""
        key = norm_key(entry.path)
        if key in self._items:
            del self._items[key]
            return False
        self._items[key] = MarkedItem(
            path=entry.path,
            name=entry.name,
            kind=entry.kind,
            size=entry.size,
            root_path=root_path,
        )
        return True

    def add(self, entry: Entry, root_path: str) -> None:
        self._items[norm_key(entry.path)] = MarkedItem(
            path=entry.path,
            name=entry.name,
            kind=entry.kind,
            size=entry.size,
            root_path=root_path,
        )

    def discard(self, path: str) -> None:
        self._items.pop(norm_key(path), None)

    def mark_many(self, entries: Sequence[Entry], root_path: str) -> int:
        """Add multiple entries to the marked queue. Returns count newly added."""
        added = 0
        for entry in entries:
            key = norm_key(entry.path)
            if key not in self._items:
                added += 1
            self._items[key] = MarkedItem(
                path=entry.path,
                name=entry.name,
                kind=entry.kind,
                size=entry.size,
                root_path=root_path,
            )
        return added

    def unmark_many(self, paths: Sequence[str]) -> int:
        """Remove multiple paths from the marked queue. Returns count removed."""
        removed = 0
        for path in paths:
            if self._items.pop(norm_key(path), None) is not None:
                removed += 1
        return removed

    def toggle_all(self, entries: Sequence[Entry], root_path: str) -> tuple[bool, int]:
        """Mark all entries, or unmark them if all are already marked. Returns (marked_now, count)."""
        if not entries:
            return False, 0
        if all(self.contains(e.path) for e in entries):
            removed = self.unmark_many([e.path for e in entries])
            return False, removed
        self.mark_many(entries, root_path)
        return True, len(entries)

    def clear(self) -> int:
        count = len(self._items)
        self._items.clear()
        return count

    def contains(self, path: str) -> bool:
        return norm_key(path) in self._items

    @property
    def count(self) -> int:
        return len(self._items)

    def items(self) -> list[MarkedItem]:
        return sorted(self._items.values(), key=lambda i: (i.path.casefold(), i.path))

    def sorted_paths(self) -> list[str]:
        return [item.path for item in self.items()]

    def total_bytes(self) -> int:
        return sum(item.size or 0 for item in self._items.values())


def recompute_folder_rollups(node: Entry, current_generation: int) -> None:
    """Recompute subtree file counts, bytes, format buckets, and honest freshness state."""
    if node.kind != "folder":
        return
    own_current = node.scan_generation == current_generation
    failed = own_current and bool(node.issue)
    if failed and not node.has_complete:
        node.files = None
        node.size = None
        node.bucket_totals = {}
        return

    files = node.direct_files
    size = node.direct_bytes
    buckets: dict[str, int] = dict(node.direct_buckets)
    for child in node.children:
        if child.kind == "folder":
            files += child.files or 0
            size += child.size or 0
            for bucket, count in child.bucket_totals.items():
                buckets[bucket] = buckets.get(bucket, 0) + count

    node.files = files
    node.size = size
    node.bucket_totals = buckets

    if failed or any(child.state == "stale" for child in node.children):
        node.state = "stale"
    elif not own_current:
        node.state = "stale" if node.has_complete else "partial"
    elif any(child.issue or child.state in {"partial", "denied", "offline"} for child in node.children):
        node.state = "partial"
    else:
        node.state = "fresh"


def format_profile(node: Entry, limit: int = 5) -> list[tuple[str, int]]:
    """Return top format categories sorted descending by file count."""
    items = sorted(node.bucket_totals.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(items) <= limit:
        return items
    head = items[: limit - 1]
    other_sum = sum(cnt for _, cnt in items[limit - 1 :])
    return head + [("Other", other_sum)]


def sort_children(nodes: list[Entry], sort_mode: str) -> list[Entry]:
    """Deterministic sibling ordering with case-insensitive name tie-breaking."""
    by_name = sorted(nodes, key=lambda n: (n.name.casefold(), n.name, n.uid))
    if sort_mode == "name_asc":
        return by_name
    if sort_mode == "name_desc":
        return sorted(by_name, key=lambda n: (n.name.casefold(), n.name), reverse=True)
    if sort_mode == "size_desc":
        return sorted(by_name, key=lambda n: -(n.size if n.size is not None else -1))
    if sort_mode == "modified_desc":
        return sorted(by_name, key=lambda n: -(n.modified if n.modified is not None else -1.0))
    if sort_mode == "matches_desc":
        return sorted(by_name, key=lambda n: -n.matches)
    return by_name


def flatten_tree(
    root: Entry | None,
    expanded: set[str],
    sort_mode: str = "name_asc",
    filter_query: str = "",
) -> list[tuple[Entry, int, int]]:
    """Flatten visible tree rows into (entry, depth, sibling_max_size).

    When `filter_query` is non-empty, performs instant case-insensitive substring
    matching across names/paths and auto-expands branches containing matches.
    """
    if root is None:
        return []
    q = filter_query.strip().casefold()
    match_cache: dict[str, bool] = {}

    def subtree_matches(node: Entry) -> bool:
        if not q:
            return True
        cached = match_cache.get(node.uid)
        if cached is not None:
            return cached
        hit = (q in node.name.casefold()) or (node.matches > 0) or any(subtree_matches(c) for c in node.children)
        match_cache[node.uid] = hit
        return hit

    rows: list[tuple[Entry, int, int]] = []

    def walk(node: Entry, depth: int, sib_max: int) -> None:
        if q and node is not root and not subtree_matches(node):
            return
        rows.append((node, depth, sib_max))
        if not q and node.uid not in expanded:
            return
        kids = [c for c in node.children if subtree_matches(c)]
        ordered = sort_children(kids, sort_mode)
        kmax = max((c.size or 0 for c in ordered), default=1)
        for child in ordered:
            walk(child, depth + 1, max(1, kmax))

    if q and not subtree_matches(root):
        return []
    walk(root, 0, max(1, root.size or 1))
    return rows


def fmt_bytes(size: int | None, state: str = "fresh") -> str:
    if size is None:
        return "—"
    prefix = "~" if state == "stale" else ""
    suffix = "+" if state == "partial" else ""
    if size >= 1024**3:
        text = f"{size / 1024**3:.2f} GB"
    elif size >= 1024**2:
        text = f"{size / 1024**2:.1f} MB"
    elif size >= 1024:
        text = f"{size / 1024:.1f} KB"
    else:
        text = f"{size} B"
    return f"{prefix}{text}{suffix}"


def fmt_count(value: int | None, state: str = "fresh") -> str:
    if value is None:
        return "—"
    prefix = "~" if state == "stale" else ""
    suffix = "+" if state == "partial" else ""
    return f"{prefix}{value:,}{suffix}"


def fmt_time(timestamp: float | None) -> str:
    if timestamp is None:
        return "—"
    try:
        dt = datetime.fromtimestamp(timestamp)
    except (OSError, OverflowError, ValueError):
        return "—"
    now = datetime.now()
    if dt.date() == now.date():
        return dt.strftime("Today %H:%M")
    return dt.strftime("%d %b %Y")


def clip(value: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(value) <= width:
        return value.ljust(width)
    if width <= 2:
        return value[:width]
    return value[: width - 1] + "…"
