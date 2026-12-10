"""Streaming literal content search across text, binary (ASCII/UTF-16LE), and stdlib OOXML."""
from __future__ import annotations

import os
import re
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from folio.models import Entry, norm_key
from folio.scanner import native_path

MAX_TEXT_BYTES = 16 * 1024 * 1024
MAX_BIN_BYTES = 8 * 1024 * 1024
MAX_OOXML_BYTES = 8 * 1024 * 1024
MAX_EXCERPTS_PER_FILE = 4
EXCERPT_LEN = 88

_OOXML_EXTS = frozenset({".docx", ".xlsx", ".pptx"})
_UNSUPPORTED_EXTS = frozenset({".pdf", ".zip", ".7z", ".rar", ".gz", ".tar", ".png", ".jpg", ".jpeg", ".gif", ".mp4", ".mp3", ".wav"})
_XML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True, slots=True)
class MatchExcerpt:
    location: str
    text: str


@dataclass(frozen=True, slots=True)
class FileMatch:
    path: str
    count: int
    excerpts: tuple[MatchExcerpt, ...]


@dataclass(frozen=True, slots=True)
class SearchResult:
    query: str
    generation: int
    matches: dict[str, FileMatch]  # keyed by norm_key(path)
    searched_files: int
    total_files: int
    unsupported: int
    denied: int
    partial: int
    cancelled: bool


def _snippet(text: str, pos: int, needle_len: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= EXCERPT_LEN:
        return clean
    start = max(0, pos - 24)
    end = min(len(clean), start + EXCERPT_LEN)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


def _search_ooxml(path: str, needle_cf: str) -> tuple[int, list[MatchExcerpt], str]:
    """Search OOXML `.docx`/`.xlsx`/`.pptx` XML text members with zip-bomb byte cap."""
    total_hits = 0
    excerpts: list[MatchExcerpt] = []
    read_bytes = 0
    status = "ok"
    try:
        with zipfile.ZipFile(native_path(path), "r") as zf:
            xml_members = [
                info for info in zf.infolist()
                if info.filename.endswith(".xml")
                and (
                    info.filename.startswith("word/")
                    or info.filename.startswith("xl/")
                    or info.filename.startswith("ppt/")
                )
            ]
            if not xml_members:
                return 0, [], "unsupported"
            for info in xml_members:
                if info.flag_bits & 0x1:  # encrypted zip entry
                    return 0, [], "unsupported"
                if read_bytes + info.file_size > MAX_OOXML_BYTES:
                    status = "partial"
                    break
                raw = zf.read(info.filename)
                read_bytes += len(raw)
                plain = _XML_TAG_RE.sub(" ", raw.decode("utf-8", errors="replace"))
                plain_cf = plain.casefold()
                idx = plain_cf.find(needle_cf)
                while idx != -1:
                    total_hits += 1
                    if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                        excerpts.append(MatchExcerpt(info.filename, _snippet(plain, idx, len(needle_cf))))
                    idx = plain_cf.find(needle_cf, idx + max(1, len(needle_cf)))
    except PermissionError:
        return 0, [], "denied"
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return 0, [], "unsupported"
    return total_hits, excerpts, status


def _search_binary(data: bytes, needle: str, truncated: bool) -> tuple[int, list[MatchExcerpt], str]:
    """Search raw binary bytes for case-insensitive ASCII and UTF-16LE literal matches."""
    total_hits = 0
    excerpts: list[MatchExcerpt] = []

    ascii_needle = needle.encode("ascii", errors="ignore").lower()
    if ascii_needle:
        low = data.lower()
        pos = low.find(ascii_needle)
        while pos != -1:
            total_hits += 1
            if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                win = data[max(0, pos - 12) : min(len(data), pos + len(ascii_needle) + 28)]
                readable = "".join(chr(b) if 32 <= b < 127 else "." for b in win)
                excerpts.append(MatchExcerpt(f"0x{pos:06X} ASCII", readable[:EXCERPT_LEN]))
            pos = low.find(ascii_needle, pos + max(1, len(ascii_needle)))

    if ascii_needle:
        u16_pattern = re.compile(
            b"".join(
                (re.escape(bytes([b]).lower()) + b"\x00" if not (97 <= b <= 122) else b"[" + bytes([b, b - 32]) + b"]\x00")
                for b in ascii_needle
            )
        )
        for m in u16_pattern.finditer(data):
            total_hits += 1
            if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                pos = m.start()
                win = data[max(0, pos - 16) : min(len(data), m.end() + 32)]
                decoded = win.decode("utf-16-le", errors="ignore")
                readable = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in decoded)
                excerpts.append(MatchExcerpt(f"0x{pos:06X} UTF-16LE", readable[:EXCERPT_LEN]))

    return total_hits, excerpts, ("partial" if truncated else "ok")


def _search_single_file(path: str, needle: str) -> tuple[int, list[MatchExcerpt], str]:
    """Search one file; returns (hit_count, excerpts, status in {'ok','partial','unsupported','denied'})."""
    p = Path(path)
    if p.is_symlink():
        return 0, [], "unsupported"
    ext = p.suffix.lower()
    if ext in _UNSUPPORTED_EXTS:
        return 0, [], "unsupported"
    if ext in _OOXML_EXTS:
        return _search_ooxml(path, needle.casefold())

    try:
        st = os.lstat(native_path(path))
    except PermissionError:
        return 0, [], "denied"
    except OSError:
        return 0, [], "unsupported"

    size = st.st_size
    if size == 0:
        return 0, [], "ok"

    try:
        with open(native_path(path), "rb") as fh:
            probe = fh.read(4096)
            is_bin = b"\x00" in probe or (
                len(probe) > 0 and sum(1 for b in probe if b < 9 or (13 < b < 32) or b == 127) / len(probe) > 0.25
            )
            if is_bin:
                rest = fh.read(max(0, MAX_BIN_BYTES - len(probe)))
                return _search_binary(probe + rest, needle, truncated=size > MAX_BIN_BYTES)

            # Stream text line by line up to MAX_TEXT_BYTES
            fh.seek(0)
            needle_cf = needle.casefold()
            hits = 0
            excerpts: list[MatchExcerpt] = []
            read_total = 0
            partial = False
            for line_no, raw_line in enumerate(fh, start=1):
                read_total += len(raw_line)
                if read_total > MAX_TEXT_BYTES:
                    partial = True
                    break
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError:
                    line = raw_line.decode("cp1252", errors="replace")
                line_cf = line.casefold()
                idx = line_cf.find(needle_cf)
                while idx != -1:
                    hits += 1
                    if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                        excerpts.append(MatchExcerpt(f"L{line_no:04d}", _snippet(line, idx, len(needle_cf))))
                    idx = line_cf.find(needle_cf, idx + max(1, len(needle_cf)))
            return hits, excerpts, ("partial" if partial else "ok")
    except PermissionError:
        return 0, [], "denied"
    except OSError:
        return 0, [], "unsupported"


def search_files(
    file_paths: Iterable[str],
    query: str,
    generation: int,
    *,
    cancel_event: threading.Event | None = None,
    on_complete: Callable[[SearchResult], None] | None = None,
) -> SearchResult:
    """Search literal `query` across `file_paths`, returning structured matches & coverage."""
    needle = query.strip()
    paths = list(file_paths)
    if not needle:
        res = SearchResult("", generation, {}, 0, len(paths), 0, 0, 0, False)
        if on_complete:
            on_complete(res)
        return res

    matches: dict[str, FileMatch] = {}
    searched = 0
    unsupported = 0
    denied = 0
    partial = 0
    cancelled = False

    for fpath in paths:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        hits, excerpts, status = _search_single_file(fpath, needle)
        if status == "denied":
            denied += 1
        elif status == "unsupported":
            unsupported += 1
        else:
            searched += 1
            if status == "partial":
                partial += 1
            if hits > 0:
                matches[norm_key(fpath)] = FileMatch(path=fpath, count=hits, excerpts=tuple(excerpts))

    res = SearchResult(
        query=needle,
        generation=generation,
        matches=matches,
        searched_files=searched,
        total_files=len(paths),
        unsupported=unsupported,
        denied=denied,
        partial=partial,
        cancelled=cancelled,
    )
    if on_complete is not None:
        on_complete(res)
    return res


def apply_match_counts(root: Entry | None, matches: dict[str, FileMatch]) -> int:
    """Propagate file match counts bottom-up onto `Entry.matches`; returns total hits."""
    if root is None:
        return 0

    def walk(node: Entry) -> int:
        if node.kind == "file":
            fm = matches.get(norm_key(node.path))
            node.matches = fm.count if fm is not None else 0
            return node.matches
        total = sum(walk(child) for child in node.children)
        node.matches = total
        return total

    return walk(root)
