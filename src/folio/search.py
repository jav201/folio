"""Streaming content and filename search engine (literal, regex, ext filters, rg fast-path, OOXML, PDF)."""
from __future__ import annotations

import base64
import collections
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from folio.fs_safe import (
    AccessState,
    PathHealthCache,
    is_valid_path_input,
    safe_is_dir,
    safe_resolve,
    to_native_path,
)
from folio.models import Entry, flatten_tree, norm_key, sort_children
from folio.preview import FilePreview

MAX_TEXT_BYTES = 16 * 1024 * 1024
MAX_BIN_BYTES = 8 * 1024 * 1024
MAX_OOXML_BYTES = 8 * 1024 * 1024
MAX_PDF_BYTES = 16 * 1024 * 1024
MAX_PDF_DECOMPRESSED_BYTES = 4 * 1024 * 1024
MAX_PDF_STREAMS = 256
MAX_RG_JSON_LINE_BYTES = 256 * 1024
MAX_MATCH_PREVIEW_BYTES = 4 * 1024 * 1024
MAX_REGEX_PATTERN_LEN = 512
MAX_EXCERPTS_PER_FILE = 8
MAX_LINE_SCAN_CHARS = 16_384
EXCERPT_LEN = 88

REGEX_CHEAT_FULL = r"^start · end$ · \d+ digits · .* any · a|b or · \. dot · [A-Z] set"
REGEX_CHEAT_COMPACT = r"^start end$ \d+ .* a|b \. [A-Z]"

_OOXML_EXTS = frozenset({".docx", ".xlsx", ".pptx"})
_PDF_EXTS = frozenset({".pdf"})
_BINARY_NON_TEXT_EXTS = frozenset({".bin", ".s19", ".hex", ".elf", ".dll", ".exe"})
_NON_TEXT_EXTS = _OOXML_EXTS | _PDF_EXTS | _BINARY_NON_TEXT_EXTS
_UNSUPPORTED_EXTS = frozenset({
    ".zip", ".7z", ".rar", ".gz", ".tar", ".png", ".jpg", ".jpeg", ".gif", ".mp4", ".mp3", ".wav",
})
_DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "$recycle.bin",
    "system volume information",
})
_POSIX_VIRTUAL_ROOTS: frozenset[str] = frozenset({"/proc", "/sys", "/dev", "/run"})
_WIN_SYSTEM_HIDDEN_CF: frozenset[str] = frozenset({
    "$recycle.bin",
    "system volume information",
    "pagefile.sys",
    "hiberfil.sys",
    "swapfile.sys",
    "ntuser.dat",
    "desktop.ini",
    "thumbs.db",
})

_XML_TAG_RE = re.compile(r"<[^>]+>")
_EXT_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_+~-]{0,15}$")
_INLINE_EXT_RE = re.compile(r"(?:^|(?<=\s))ext:([^\s]+)(?=$|\s)", re.IGNORECASE)
_INLINE_GLOB_EXT_RE = re.compile(r"(?:^|(?<=\s))\*\.([a-z0-9][a-z0-9_+~-]{0,15})(?=$|\s)", re.IGNORECASE)
_INLINE_EXT_CLEAN_RE = re.compile(r"(^|\s)ext:([^\s]+)(\s|$)", re.IGNORECASE)
_INLINE_GLOB_CLEAN_RE = re.compile(r"(^|\s)\*\.([a-z0-9][a-z0-9_+~-]{0,15})(\s|$)", re.IGNORECASE)
_PRINTABLE_ASCII_RUN_RE = re.compile(rb"[ -~]{2,}")
_UTF16LE_RUN_RE = re.compile(rb"(?:[ -~]\x00){2,}")

# CWE-150 terminal escape / control sequence strippers
_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)")
_ANSI_DCS_RE = re.compile(r"(?:\x1bP|\x90)[^\x1b\x9c]*(?:\x1b\\|\x9c|$)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_RE = re.compile(r"[\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")

# PDF minimal text stream patterns
_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\n?endstream", re.DOTALL)
_PDF_BT_ET_RE = re.compile(rb"BT\b(.*?)\bET", re.DOTALL)


# --- Data Contracts ---


@dataclass(frozen=True, slots=True)
class SearchQuery:
    """Normalized query for Workbench and Explorer filename or content search."""

    raw: str
    pattern: str
    mode: Literal["name", "content"]
    extensions: tuple[str, ...]
    is_regex: bool
    compiled: re.Pattern[str] | None
    regex_error: str
    case_sensitive: bool = False


@dataclass(frozen=True, slots=True)
class MatchExcerpt:
    location: str
    text: str
    line_no: int = 0
    col_start: int = -1
    col_end: int = -1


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
    scanned_pdfs: int = 0
    regex_error: str = ""


@dataclass(frozen=True, slots=True)
class ContentHit:
    """Single file content match entry streamed into Explorer Match Drawer."""

    path: str
    rel_path: str
    folder_path: str
    name: str
    size: int | None
    count: int
    excerpts: tuple[MatchExcerpt, ...]
    engine: str = "py"


@dataclass(frozen=True, slots=True)
class SearchProgress:
    generation: int
    seq: int
    query: str
    hits: tuple[ContentHit, ...]
    searched_files: int
    dirs_scanned: int
    engine: str = "py"


@dataclass(frozen=True, slots=True)
class SearchFinished:
    generation: int
    seq: int
    query: str
    hits: tuple[ContentHit, ...]
    searched_files: int
    dirs_scanned: int
    unsupported: int
    scanned_pdfs: int
    denied: int
    partial: int
    skipped_mounts: int
    stop_reason: str
    cancelled: bool
    engine: str = "py"


StreamSearchEvent = SearchProgress | SearchFinished


# --- Sanitization & Snippet Helpers ---


def _clean_text(text: str) -> str:
    """Strip ANSI/OSC/DCS/CSI escapes, C0/C1 controls, and collapse line breaks to spaces."""
    if not text:
        return ""
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_DCS_RE.sub("", cleaned)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    return cleaned


def _window_excerpt(raw_line: str, m_start: int, m_end: int, max_len: int = EXCERPT_LEN) -> tuple[str, int, int]:
    """Sanitize raw_line and return (snippet, col_start, col_end) with offsets relative to snippet."""
    n = len(raw_line)
    s0 = max(0, min(m_start, n))
    e0 = max(s0, min(m_end, n))
    pre = _clean_text(raw_line[:s0]).replace("\t", " ")
    mid = _clean_text(raw_line[s0:e0]).replace("\t", " ")
    post = _clean_text(raw_line[e0:]).replace("\t", " ")

    # Trim leading whitespace without shifting col offsets inaccurately
    full = pre + mid + post
    lead = len(full) - len(full.lstrip(" "))
    if lead > 0:
        full = full[lead:]
        c_start = max(0, len(pre) - lead)
        c_end = max(c_start, len(pre) + len(mid) - lead)
    else:
        c_start = len(pre)
        c_end = len(pre) + len(mid)
    full = full.rstrip(" ")
    c_start = min(c_start, len(full))
    c_end = min(c_end, len(full))

    if len(full) <= max_len:
        return full, c_start, c_end

    win_start = max(0, c_start - 24)
    # Leave room for optional leading/trailing ellipsis
    body_budget = max(8, max_len - 2)
    win_end = min(len(full), win_start + body_budget)
    if win_end - win_start < body_budget:
        win_start = max(0, win_end - body_budget)

    prefix = "…" if win_start > 0 else ""
    suffix = "…" if win_end < len(full) else ""
    snippet = f"{prefix}{full[win_start:win_end]}{suffix}"
    shift = len(prefix) - win_start
    rel_start = max(len(prefix), min(len(snippet) - len(suffix), c_start + shift))
    rel_end = max(rel_start, min(len(snippet) - len(suffix), c_end + shift))
    return snippet, rel_start, rel_end


# --- Query Parsing & Safe Regex Validation (R-SRCH-001) ---


def _is_repeating_quantifier_at(pattern: str, idx: int) -> tuple[bool, int]:
    """Return (is_repeating, next_idx) if pattern[idx] starts +, *, or {m,n} with upper > 1."""
    n = len(pattern)
    if idx >= n:
        return False, idx
    ch = pattern[idx]
    if ch in {"+", "*"}:
        nxt = idx + 1
        if nxt < n and pattern[nxt] in {"?", "+"}:
            nxt += 1
        return True, nxt
    if ch == "{":
        close = pattern.find("}", idx + 1)
        if close != -1:
            body = pattern[idx + 1 : close]
            parts = body.split(",")
            if len(parts) == 1 and parts[0].isdigit():
                rep = int(parts[0])
                nxt = close + 1
                if nxt < n and pattern[nxt] in {"?", "+"}:
                    nxt += 1
                return rep > 1, nxt
            if len(parts) == 2 and (parts[0] == "" or parts[0].isdigit()) and (parts[1] == "" or parts[1].isdigit()):
                upper = None if parts[1] == "" else int(parts[1])
                nxt = close + 1
                if nxt < n and pattern[nxt] in {"?", "+"}:
                    nxt += 1
                return (upper is None or upper > 1), nxt
    return False, idx


def _branch_first_charset(branch_tokens: list[str]) -> tuple[bool, set[str]]:
    """Return (is_wildcard, chars) approximating starting characters of a branch token sequence."""
    if not branch_tokens:
        return True, set()
    first = branch_tokens[0]
    if first in {".", "()"}:
        return True, set()
    if first == "\\d":
        return False, set("0123456789")
    if first == "\\s":
        return False, {" ", "\t", "\r", "\n"}
    if first == "\\w":
        return False, set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
    if first in {"\\D", "\\S", "\\W"}:
        return True, set()
    if first.startswith("\\") and len(first) == 2:
        return False, {first[1]}
    if first.startswith("[") and first.endswith("]"):
        body = first[1:-1]
        if not body or body.startswith("^"):
            return True, set()
        chars: set[str] = set()
        idx = 0
        m = len(body)
        while idx < m:
            if body[idx] == "\\" and idx + 1 < m:
                esc = body[idx : idx + 2]
                _, sub = _branch_first_charset([esc])
                chars.update(sub)
                idx += 2
                continue
            if idx + 2 < m and body[idx + 1] == "-":
                lo_c, hi_c = ord(body[idx]), ord(body[idx + 2])
                if lo_c <= hi_c and (hi_c - lo_c) <= 128:
                    for code in range(lo_c, hi_c + 1):
                        chars.add(chr(code))
                else:
                    return True, set()
                idx += 3
                continue
            chars.add(body[idx])
            idx += 1
        return False, chars
    return False, {first}


def _branches_may_overlap(b1: list[str], b2: list[str]) -> bool:
    """Conservatively check whether two alternation branches inside a repeated group can overlap."""
    if not b1 or not b2:
        return True
    s1 = "".join(b1)
    s2 = "".join(b2)
    if s1 == s2 or s1.startswith(s2) or s2.startswith(s1):
        return True
    w1, c1 = _branch_first_charset(b1)
    w2, c2 = _branch_first_charset(b2)
    if w1 or w2:
        return True
    # Case-insensitive fold because Folio defaults to re.IGNORECASE
    f1 = {ch.casefold() for ch in c1}
    f2 = {ch.casefold() for ch in c2}
    return bool(f1 & f2)


def _is_optional_or_zero_quantifier_at(pattern: str, idx: int) -> tuple[bool, int]:
    """Return (is_optional, next_idx) if pattern[idx] starts ? or {0,1}."""
    n = len(pattern)
    if idx >= n:
        return False, idx
    if pattern[idx] == "?":
        nxt = idx + 1
        if nxt < n and pattern[nxt] in {"?", "+"}:
            nxt += 1
        return True, nxt
    if pattern[idx] == "{":
        close = pattern.find("}", idx + 1)
        if close != -1:
            body = pattern[idx + 1 : close]
            if body in {"0,1", ",1"}:
                nxt = close + 1
                if nxt < n and pattern[nxt] in {"?", "+"}:
                    nxt += 1
                return True, nxt
    return False, idx


def _has_nested_quantifier(pattern: str) -> bool:
    """Static ReDoS guard rejecting nested/ambiguous quantifiers and adjacent unbounded repeats."""
    stack: list[dict[str, object]] = []
    i = 0
    n = len(pattern)
    consec_unbounded = 0
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            tok = pattern[i : min(n, i + 2)]
            if stack:
                branches = stack[-1]["branches"]
                assert isinstance(branches, list)
                branches[-1].append(tok)
            i += 2
            is_rep, nxt = _is_repeating_quantifier_at(pattern, i)
            if is_rep:
                if stack:
                    stack[-1]["has_quant"] = True
                if pattern[i] in {"+", "*"} or (pattern[i] == "{" and ",}" in pattern[i:nxt]):
                    consec_unbounded += 1
                    if consec_unbounded >= 3:
                        return True
                else:
                    consec_unbounded = 0
                i = nxt
            else:
                is_opt, nxt_opt = _is_optional_or_zero_quantifier_at(pattern, i)
                if is_opt:
                    if stack:
                        stack[-1]["has_opt"] = True
                    i = nxt_opt
                consec_unbounded = 0
            continue
        if ch == "[":
            j = i + 1
            if j < n and pattern[j] == "^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n:
                if pattern[j] == "\\":
                    j += 2
                    continue
                if pattern[j] == "]":
                    j += 1
                    break
                j += 1
            tok = pattern[i:j]
            if stack:
                branches = stack[-1]["branches"]
                assert isinstance(branches, list)
                branches[-1].append(tok)
            i = j
            is_rep, nxt = _is_repeating_quantifier_at(pattern, i)
            if is_rep:
                if stack:
                    stack[-1]["has_quant"] = True
                if pattern[i] in {"+", "*"} or (pattern[i] == "{" and ",}" in pattern[i:nxt]):
                    consec_unbounded += 1
                    if consec_unbounded >= 3:
                        return True
                else:
                    consec_unbounded = 0
                i = nxt
            else:
                is_opt, nxt_opt = _is_optional_or_zero_quantifier_at(pattern, i)
                if is_opt:
                    if stack:
                        stack[-1]["has_opt"] = True
                    i = nxt_opt
                consec_unbounded = 0
            continue
        if ch == "(":
            consec_unbounded = 0
            start_body = i + 1
            if start_body < n and pattern[start_body] == "?":
                start_body += 1
                if start_body < n and pattern[start_body] == "P" and start_body + 1 < n and pattern[start_body + 1] == "<":
                    end_name = pattern.find(">", start_body + 2)
                    if end_name != -1:
                        start_body = end_name + 1
                elif start_body < n and pattern[start_body] in {":", "=", "!", "<"}:
                    start_body += 1
                    if start_body < n and pattern[start_body - 1] == "<" and pattern[start_body] in {"=", "!"}:
                        start_body += 1
                else:
                    # Inline flags like (?i:...) or (?im-s:...)
                    flag_end = start_body
                    while flag_end < n and pattern[flag_end] in "aiLmsux-":
                        flag_end += 1
                    if flag_end < n and pattern[flag_end] == ":":
                        start_body = flag_end + 1
            stack.append({"has_quant": False, "has_opt": False, "branches": [[]]})
            i = start_body
            continue
        if ch == "|" and stack:
            consec_unbounded = 0
            branches = stack[-1]["branches"]
            assert isinstance(branches, list)
            branches.append([])
            i += 1
            continue
        if ch == ")" and stack:
            grp = stack.pop()
            has_inner_quant = bool(grp["has_quant"])
            has_inner_opt = bool(grp["has_opt"])
            branches = grp["branches"]
            assert isinstance(branches, list)
            is_rep, nxt = _is_repeating_quantifier_at(pattern, i + 1)
            if is_rep:
                if has_inner_quant or has_inner_opt:
                    return True
                if len(branches) >= 2:
                    for bi in range(len(branches)):
                        for bj in range(bi + 1, len(branches)):
                            if _branches_may_overlap(branches[bi], branches[bj]):
                                return True
            is_opt, nxt_opt = _is_optional_or_zero_quantifier_at(pattern, i + 1)
            if stack:
                if has_inner_quant or is_rep:
                    stack[-1]["has_quant"] = True
                if has_inner_opt or is_opt:
                    stack[-1]["has_opt"] = True
                parent_branches = stack[-1]["branches"]
                assert isinstance(parent_branches, list)
                parent_branches[-1].append("()")
            if is_rep:
                if pattern[i + 1] in {"+", "*"} or (pattern[i + 1] == "{" and ",}" in pattern[i + 1 : nxt]):
                    consec_unbounded += 1
                    if consec_unbounded >= 3:
                        return True
                else:
                    consec_unbounded = 0
                i = nxt
            elif is_opt:
                consec_unbounded = 0
                i = nxt_opt
            else:
                consec_unbounded = 0
                i += 1
            continue

        if stack:
            cur_branches = stack[-1]["branches"]
            assert isinstance(cur_branches, list)
            cur_branches[-1].append(ch)
        i += 1
        is_rep, nxt = _is_repeating_quantifier_at(pattern, i)
        if is_rep:
            if stack:
                stack[-1]["has_quant"] = True
            if pattern[i] in {"+", "*"} or (pattern[i] == "{" and ",}" in pattern[i:nxt]):
                consec_unbounded += 1
                if consec_unbounded >= 3:
                    return True
            else:
                consec_unbounded = 0
            i = nxt
        else:
            is_opt, nxt_opt = _is_optional_or_zero_quantifier_at(pattern, i)
            if is_opt:
                if stack:
                    stack[-1]["has_opt"] = True
                i = nxt_opt
            consec_unbounded = 0
    return False


def validate_regex(pattern: str, *, case_sensitive: bool = False) -> tuple[re.Pattern[str] | None, str]:
    """Validate and compile a regex safely without raising re.error or allowing obvious ReDoS."""
    if not pattern:
        return None, ""
    if len(pattern) > MAX_REGEX_PATTERN_LEN:
        return None, f"Pattern too long (max {MAX_REGEX_PATTERN_LEN} chars)"
    if _has_nested_quantifier(pattern):
        return None, "Nested quantifier rejected (ReDoS guard)"
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        return re.compile(pattern, flags), ""
    except re.error as exc:
        msg = _clean_text(str(exc)).strip() or "Invalid regular expression"
        return None, msg[:72]


def _normalize_ext_list(raw_tokens: Iterable[str]) -> tuple[str, ...]:
    """Normalize extension tokens via strict allowlist into sorted unique lowercase dotted tuples."""
    found: set[str] = set()
    for raw in raw_tokens:
        for piece in re.split(r"[,;\s]+", raw):
            tok = piece.strip().lstrip(".").lower()
            if tok and _EXT_TOKEN_RE.match(tok):
                found.add(f".{tok}")
    return tuple(sorted(found))


def parse_search_query(
    raw: str,
    *,
    mode: Literal["name", "content"] = "name",
    regex_flag: bool = False,
    ext_override: str = "",
) -> SearchQuery:
    """Parse ext:a2l,c / *.ext filters and /pattern/ regex syntax while preserving pattern whitespace."""
    raw_str = "" if raw is None else str(raw)
    ext_pieces: list[str] = []
    if ext_override:
        ext_pieces.append(ext_override)

    def _strip_token(pat_re: re.Pattern[str], text: str) -> str:
        cur = text
        while True:
            m = pat_re.search(cur)
            if m is None:
                return cur
            ext_pieces.append(m.group(2))
            lead_sp, trail_sp = m.group(1), m.group(3)
            # Collapse only the separator space owned by the removed token (preserves internal multi-spaces)
            repl = " " if (lead_sp and trail_sp) else ""
            cur = cur[: m.start()] + repl + cur[m.end() :]

    working = _strip_token(_INLINE_EXT_CLEAN_RE, raw_str)
    if not regex_flag:
        working = _strip_token(_INLINE_GLOB_CLEAN_RE, working)

    # Trim outer whitespace introduced by removing leading/trailing ext tokens while preserving internal spaces
    pattern = working.strip()
    is_regex = bool(regex_flag)

    if not is_regex and len(pattern) >= 3 and pattern.startswith("/") and pattern.endswith("/") and not pattern.startswith("//"):
        pattern = pattern[1:-1]
        is_regex = True

    extensions = _normalize_ext_list(ext_pieces)
    compiled: re.Pattern[str] | None = None
    regex_error = ""
    if is_regex and pattern:
        compiled, regex_error = validate_regex(pattern, case_sensitive=False)

    return SearchQuery(
        raw=raw_str,
        pattern=pattern,
        mode=mode,
        extensions=extensions,
        is_regex=is_regex,
        compiled=compiled,
        regex_error=regex_error,
        case_sensitive=False,
    )


def matches_extensions(path_or_name: str, extensions: tuple[str, ...]) -> bool:
    """Return True when extensions is empty or path_or_name's lowercase suffix is in extensions."""
    if not extensions:
        return True
    if not path_or_name:
        return False
    return Path(path_or_name).suffix.lower() in extensions


# --- Workbench Tree Filtering (R-SRCH-002) ---


def filter_tree_rows(
    root: Entry | None,
    expanded: set[str],
    sort_mode: str,
    query: SearchQuery,
    *,
    content_active: bool = False,
) -> list[tuple[Entry, int, int]]:
    """Filter Workbench tree rows by extension, literal/regex pattern, or active content match counts."""
    if root is None:
        return []

    if content_active:
        match_cache: dict[str, bool] = {}

        def _content_branch(node: Entry) -> bool:
            cached = match_cache.get(node.uid)
            if cached is not None:
                return cached
            if node.kind == "file":
                hit = node.matches > 0
            else:
                hit = any(_content_branch(c) for c in node.children)
            match_cache[node.uid] = hit
            return hit

        if not _content_branch(root):
            return []
        rows: list[tuple[Entry, int, int]] = []

        def _walk_content(node: Entry, depth: int, sib_max: int) -> None:
            if node is not root and not _content_branch(node):
                return
            rows.append((node, depth, sib_max))
            kids = [c for c in node.children if _content_branch(c)]
            ordered = sort_children(kids, sort_mode)
            kmax = max((c.size or 0 for c in ordered), default=1)
            for child in ordered:
                _walk_content(child, depth + 1, max(1, kmax))

        _walk_content(root, 0, max(1, root.size or 1))
        return rows

    if query.is_regex and query.regex_error:
        return []

    has_ext = bool(query.extensions)
    has_pat = bool(query.pattern)
    if not has_ext and not has_pat:
        return flatten_tree(root, expanded, sort_mode, "")

    pat_cf = query.pattern.casefold()
    compiled = query.compiled if query.is_regex else None

    def _name_matches(name: str) -> bool:
        if not has_pat:
            return True
        if compiled is not None:
            return compiled.search(name) is not None
        return pat_cf in name.casefold()

    branch_cache: dict[str, bool] = {}

    def _subtree_matches(node: Entry) -> bool:
        cached = branch_cache.get(node.uid)
        if cached is not None:
            return cached
        if node.kind == "file":
            hit = matches_extensions(node.name, query.extensions) and _name_matches(node.name)
        else:
            desc_hit = any(_subtree_matches(c) for c in node.children)
            hit = desc_hit if has_ext else (_name_matches(node.name) or desc_hit)
        branch_cache[node.uid] = hit
        return hit

    if not _subtree_matches(root):
        return []

    rows = []

    def _walk(node: Entry, depth: int, sib_max: int) -> None:
        if node is not root and not _subtree_matches(node):
            return
        rows.append((node, depth, sib_max))
        kids = [c for c in node.children if _subtree_matches(c)]
        ordered = sort_children(kids, sort_mode)
        kmax = max((c.size or 0 for c in ordered), default=1)
        for child in ordered:
            _walk(child, depth + 1, max(1, kmax))

    _walk(root, 0, max(1, root.size or 1))
    return rows


# --- Pattern Matching Primitives (Zero-Width Safe) ---


def _iter_text_matches(
    text: str,
    *,
    needle_cf: str,
    compiled: re.Pattern[str] | None,
) -> list[tuple[int, int]]:
    """Return list of (start, end) char spans matching text, guarded against zero-width loops."""
    if not text:
        return []
    spans: list[tuple[int, int]] = []
    if compiled is not None:
        zero_width_hits = 0
        pos = 0
        n = len(text)
        while pos <= n:
            m = compiled.search(text, pos)
            if m is None:
                break
            s, e = m.start(), m.end()
            if s == e:
                zero_width_hits += 1
                if zero_width_hits <= 1:
                    spans.append((s, e))
                break  # Cap <= 1 zero-width match per line
            spans.append((s, e))
            pos = e
        return spans

    if not needle_cf:
        return []
    low = text.casefold()
    step = max(1, len(needle_cf))
    idx = low.find(needle_cf)
    while idx != -1:
        spans.append((idx, idx + len(needle_cf)))
        idx = low.find(needle_cf, idx + step)
    return spans


# --- PDF & OOXML & Binary Scanners (R-SRCH-003, F-3, F-4) ---


def _unescape_pdf_literal(raw: bytes) -> str:
    """Decode PDF parenthesized string literal escapes safely."""
    out = bytearray()
    i = 0
    n = len(raw)
    while i < n:
        b = raw[i]
        if b == 0x5C and i + 1 < n:  # backslash
            nxt = raw[i + 1]
            if nxt == ord("n"):
                out.append(0x0A)
                i += 2
            elif nxt == ord("r"):
                out.append(0x0D)
                i += 2
            elif nxt == ord("t"):
                out.append(0x09)
                i += 2
            elif nxt in (ord("("), ord(")"), ord("\\")):
                out.append(nxt)
                i += 2
            elif ord("0") <= nxt <= ord("7"):
                oct_digits = raw[i + 1 : i + 4]
                m_oct = re.match(rb"[0-7]{1,3}", oct_digits)
                if m_oct:
                    out.append(int(m_oct.group(0), 8) & 0xFF)
                    i += 1 + len(m_oct.group(0))
                else:
                    i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(b)
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError:
        return out.decode("cp1252", errors="replace")


def _extract_pdf_bt_strings(content: bytes) -> list[str]:
    """Extract literal strings inside PDF BT..ET text blocks preceding Tj/TJ operators."""
    lines: list[str] = []
    for bt_match in _PDF_BT_ET_RE.finditer(content):
        block = bt_match.group(1)
        # Walk parenthesized string literals (...) respecting nested parens and escapes
        i = 0
        n = len(block)
        chunk_parts: list[str] = []
        while i < n:
            if block[i] == ord("("):
                depth = 1
                j = i + 1
                while j < n and depth > 0:
                    if block[j] == 0x5C and j + 1 < n:
                        j += 2
                        continue
                    if block[j] == ord("("):
                        depth += 1
                    elif block[j] == ord(")"):
                        depth -= 1
                    j += 1
                if depth == 0:
                    lit = block[i + 1 : j - 1]
                    # Confirm a Tj / TJ / ' / " text-showing operator follows within the block
                    tail = block[j : min(n, j + 48)]
                    if re.search(rb"\bT[jJ]\b|['\"]", tail) or b"]" in tail:
                        decoded = _unescape_pdf_literal(lit)
                        if decoded:
                            chunk_parts.append(decoded)
                i = j
            else:
                i += 1
        if chunk_parts:
            joined = "".join(chunk_parts).strip()
            if joined:
                lines.append(joined)
    return lines


def _extract_pdf_text_stdlib(data: bytes) -> tuple[str, str]:
    """Pure-stdlib bounded PDF text extractor with zlib decompression bomb protection."""
    if b"/Encrypt" in data:
        return "", "unsupported"

    extracted: list[str] = []
    extracted.extend(_extract_pdf_bt_strings(data))

    decompressed_total = 0
    stream_count = 0
    for sm in _PDF_STREAM_RE.finditer(data):
        stream_count += 1
        if stream_count > MAX_PDF_STREAMS or decompressed_total >= MAX_PDF_DECOMPRESSED_BYTES:
            break
        raw_stream = sm.group(1).strip(b"\r\n")
        if not raw_stream:
            continue
        remaining = MAX_PDF_DECOMPRESSED_BYTES - decompressed_total
        try:
            dobj = zlib.decompressobj()
            inflated = dobj.decompress(raw_stream, remaining)
        except zlib.error:
            continue
        decompressed_total += len(inflated)
        if b"BT" in inflated:
            extracted.extend(_extract_pdf_bt_strings(inflated))

    joined = "\n".join(extracted).strip()
    if joined:
        return joined, "ok"
    return "", "scanned"


def _extract_pdf_text(
    path: str,
    native_p: str,
    *,
    cancel_event: threading.Event | None = None,
) -> tuple[str, str]:
    """Extract text from a regular PDF via pdftotext (argv-only, --, watchdog) or stdlib fallback."""
    pdftotext_bin = shutil.which("pdftotext")
    if pdftotext_bin:
        abs_p = os.path.abspath(native_p)
        proc: subprocess.Popen[bytes] | None = None
        watchdog_done = threading.Event()
        aborted = threading.Event()
        try:
            proc = subprocess.Popen(
                [pdftotext_bin, "-q", "-enc", "UTF-8", "--", abs_p, "-"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                shell=False,
            )
            deadline = time.monotonic() + 4.0

            def _pdf_watchdog() -> None:
                while not watchdog_done.is_set():
                    if (cancel_event is not None and cancel_event.is_set()) or time.monotonic() >= deadline:
                        aborted.set()
                        try:
                            proc.terminate()
                        except OSError:
                            pass
                        watchdog_done.wait(timeout=0.2)
                        if proc.poll() is None:
                            try:
                                proc.kill()
                            except OSError:
                                pass
                        return
                    watchdog_done.wait(timeout=0.05)

            wd = threading.Thread(target=_pdf_watchdog, daemon=True)
            wd.start()

            chunks: list[bytes] = []
            total = 0
            hit_cap = False
            assert proc.stdout is not None
            try:
                while total < MAX_PDF_DECOMPRESSED_BYTES:
                    if aborted.is_set() or (cancel_event is not None and cancel_event.is_set()):
                        break
                    chunk = proc.stdout.read(min(65536, MAX_PDF_DECOMPRESSED_BYTES - total))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    total += len(chunk)
                else:
                    hit_cap = True
            finally:
                # Close stdout BEFORE waiting so pdftotext never deadlocks writing past 4 MiB cap (F-11)
                try:
                    proc.stdout.close()
                except OSError:
                    pass
                if hit_cap and proc.poll() is None:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                watchdog_done.set()
                try:
                    rc = proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                        rc = proc.wait(timeout=0.5)
                    except (OSError, subprocess.TimeoutExpired):
                        rc = -1
                wd.join(timeout=0.5)

            if aborted.is_set():
                return "", "unsupported"
            if hit_cap:
                text = b"".join(chunks).decode("utf-8", errors="replace").strip()
                return (text, "ok") if text else ("", "scanned")
            if rc == 0:
                text = b"".join(chunks).decode("utf-8", errors="replace").strip()
                if text:
                    return text, "ok"
                return "", "scanned"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            watchdog_done.set()
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=0.5)
                except (OSError, subprocess.TimeoutExpired):
                    pass

    try:
        with open(native_p, "rb") as fh:
            data = fh.read(MAX_PDF_BYTES)
    except PermissionError:
        return "", "denied"
    except OSError:
        return "", "unsupported"
    return _extract_pdf_text_stdlib(data)


def _search_ooxml(
    native_p: str,
    *,
    needle_cf: str,
    compiled: re.Pattern[str] | None,
) -> tuple[int, list[MatchExcerpt], str]:
    """Search OOXML `.docx`/`.xlsx`/`.pptx` XML text members with streaming decompression bomb cap."""
    total_hits = 0
    excerpts: list[MatchExcerpt] = []
    read_bytes = 0
    status = "ok"
    try:
        with zipfile.ZipFile(native_p, "r") as zf:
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
                if info.flag_bits & 0x1:
                    return 0, [], "unsupported"
                remaining = MAX_OOXML_BYTES - read_bytes
                if remaining <= 0:
                    status = "partial"
                    break
                with zf.open(info, "r") as member_fh:
                    raw = member_fh.read(remaining + 1)
                if len(raw) > remaining:
                    raw = raw[:remaining]
                    status = "partial"
                read_bytes += len(raw)
                plain = _XML_TAG_RE.sub(" ", raw.decode("utf-8", errors="replace"))
                spans = _iter_text_matches(plain, needle_cf=needle_cf, compiled=compiled)
                for s, e in spans:
                    total_hits += 1
                    if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                        snip, cs, ce = _window_excerpt(plain, s, e)
                        safe_loc = _clean_text(info.filename).strip() or "document.xml"
                        excerpts.append(MatchExcerpt(safe_loc, snip, line_no=0, col_start=cs, col_end=ce))
                if status == "partial":
                    break
    except PermissionError:
        return 0, [], "denied"
    except (OSError, zipfile.BadZipFile, RuntimeError):
        return 0, [], "unsupported"
    return total_hits, excerpts, status


def _search_binary(
    data: bytes,
    *,
    needle: str,
    compiled: re.Pattern[str] | None,
    truncated: bool,
) -> tuple[int, list[MatchExcerpt], str]:
    """Search raw binary bytes for ASCII and UTF-16LE matches (literal or regex over printable runs)."""
    total_hits = 0
    excerpts: list[MatchExcerpt] = []

    if compiled is not None:
        for run in _PRINTABLE_ASCII_RUN_RE.finditer(data):
            text = run.group(0).decode("ascii", errors="ignore")
            for s, e in _iter_text_matches(text, needle_cf="", compiled=compiled):
                total_hits += 1
                if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                    pos = run.start() + s
                    snip, cs, ce = _window_excerpt(text, s, e)
                    excerpts.append(MatchExcerpt(f"0x{pos:06X} ASCII", snip, line_no=0, col_start=cs, col_end=ce))
        for run in _UTF16LE_RUN_RE.finditer(data):
            text = run.group(0).decode("utf-16-le", errors="ignore")
            for s, e in _iter_text_matches(text, needle_cf="", compiled=compiled):
                total_hits += 1
                if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                    pos = run.start() + (s * 2)
                    snip, cs, ce = _window_excerpt(text, s, e)
                    excerpts.append(MatchExcerpt(f"0x{pos:06X} UTF-16LE", snip, line_no=0, col_start=cs, col_end=ce))
        return total_hits, excerpts, ("partial" if truncated else "ok")

    ascii_needle = needle.encode("ascii", errors="ignore").lower()
    if ascii_needle:
        low = data.lower()
        pos = low.find(ascii_needle)
        while pos != -1:
            total_hits += 1
            if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                w0 = max(0, pos - 12)
                w1 = min(len(data), pos + len(ascii_needle) + 28)
                win = data[w0:w1]
                readable = "".join(chr(b) if 32 <= b < 127 else "." for b in win)
                m0 = pos - w0
                m1 = m0 + len(ascii_needle)
                snip, cs, ce = _window_excerpt(readable, m0, m1)
                excerpts.append(MatchExcerpt(f"0x{pos:06X} ASCII", snip, line_no=0, col_start=cs, col_end=ce))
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
                w0 = max(0, pos - 16)
                w1 = min(len(data), m.end() + 32)
                # Keep UTF-16LE alignment even relative to m.start()
                if (pos - w0) % 2 != 0:
                    w0 += 1
                win = data[w0:w1]
                decoded = win.decode("utf-16-le", errors="ignore")
                readable = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in decoded)
                m0 = (pos - w0) // 2
                m1 = m0 + len(ascii_needle)
                snip, cs, ce = _window_excerpt(readable, m0, m1)
                excerpts.append(MatchExcerpt(f"0x{pos:06X} UTF-16LE", snip, line_no=0, col_start=cs, col_end=ce))

    return total_hits, excerpts, ("partial" if truncated else "ok")


def _search_single_file(
    path: str,
    *,
    needle: str,
    compiled: re.Pattern[str] | None,
    cancel_event: threading.Event | None = None,
) -> tuple[int, list[MatchExcerpt], str]:
    """Search one regular non-symlink file; returns (hit_count, excerpts, status).

    status in {'ok', 'partial', 'unsupported', 'scanned_pdf', 'denied'}.
    """
    if not is_valid_path_input(path):
        return 0, [], "unsupported"
    native_p = to_native_path(path)
    if not native_p:
        return 0, [], "unsupported"

    try:
        st = os.lstat(native_p)
    except PermissionError:
        return 0, [], "denied"
    except OSError:
        return 0, [], "unsupported"

    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return 0, [], "unsupported"

    ext = Path(path).suffix.lower()
    if ext in _UNSUPPORTED_EXTS:
        return 0, [], "unsupported"

    needle_cf = needle.casefold()
    if ext in _OOXML_EXTS:
        return _search_ooxml(native_p, needle_cf=needle_cf, compiled=compiled)

    if ext in _PDF_EXTS:
        pdf_text, pdf_status = _extract_pdf_text(path, native_p, cancel_event=cancel_event)
        if pdf_status == "denied":
            return 0, [], "denied"
        if pdf_status == "scanned":
            return 0, [], "scanned_pdf"
        if pdf_status != "ok":
            return 0, [], "unsupported"
        hits = 0
        excerpts: list[MatchExcerpt] = []
        for line_no, line in enumerate(pdf_text.splitlines(), start=1):
            if cancel_event is not None and cancel_event.is_set():
                break
            spans = _iter_text_matches(line[:MAX_LINE_SCAN_CHARS], needle_cf=needle_cf, compiled=compiled)
            for s, e in spans:
                hits += 1
                if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                    snip, cs, ce = _window_excerpt(line[:MAX_LINE_SCAN_CHARS], s, e)
                    excerpts.append(MatchExcerpt(f"PDF L{line_no:04d}", snip, line_no=0, col_start=cs, col_end=ce))
        return hits, excerpts, "ok"

    size = st.st_size
    if size == 0:
        return 0, [], "ok"

    try:
        with open(native_p, "rb") as fh:
            probe = fh.read(4096)
            is_bin = b"\x00" in probe or (
                len(probe) > 0 and sum(1 for b in probe if b < 9 or (13 < b < 32) or b == 127) / len(probe) > 0.25
            )
            if is_bin:
                rest = fh.read(max(0, MAX_BIN_BYTES - len(probe)))
                return _search_binary(probe + rest, needle=needle, compiled=compiled, truncated=size > MAX_BIN_BYTES)

            fh.seek(0)
            hits = 0
            excerpts = []
            read_total = 0
            partial = False
            line_no = 0
            while read_total < MAX_TEXT_BYTES:
                if cancel_event is not None and (line_no & 63) == 0 and cancel_event.is_set():
                    break
                remaining = MAX_TEXT_BYTES - read_total
                raw_line = fh.readline(min(MAX_LINE_SCAN_CHARS * 4 + 1, remaining + 1))
                if not raw_line:
                    break
                line_no += 1
                read_total += len(raw_line)
                if read_total > MAX_TEXT_BYTES:
                    raw_line = raw_line[: max(0, len(raw_line) - (read_total - MAX_TEXT_BYTES))]
                    partial = True
                # Drain tail of oversized single line in bounded chunks so line numbering stays accurate
                if not raw_line.endswith(b"\n") and not partial:
                    partial = True
                    while read_total < MAX_TEXT_BYTES:
                        skip_rem = MAX_TEXT_BYTES - read_total
                        extra = fh.readline(min(65536, skip_rem + 1))
                        if not extra:
                            break
                        read_total += len(extra)
                        if extra.endswith(b"\n"):
                            break
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError:
                    line = raw_line.decode("cp1252", errors="replace")
                if len(line) > MAX_LINE_SCAN_CHARS:
                    line = line[:MAX_LINE_SCAN_CHARS]
                    partial = True
                spans = _iter_text_matches(line, needle_cf=needle_cf, compiled=compiled)
                for s, e in spans:
                    hits += 1
                    if len(excerpts) < MAX_EXCERPTS_PER_FILE:
                        snip, cs, ce = _window_excerpt(line, s, e)
                        excerpts.append(MatchExcerpt(f"L{line_no:04d}", snip, line_no=line_no, col_start=cs, col_end=ce))
                if read_total >= MAX_TEXT_BYTES:
                    partial = True
                    break
            return hits, excerpts, ("partial" if partial else "ok")
    except PermissionError:
        return 0, [], "denied"
    except OSError:
        return 0, [], "unsupported"


def _coerce_content_query(
    query: str | SearchQuery,
    *,
    regex: bool = False,
    extensions: tuple[str, ...] = (),
) -> SearchQuery:
    if isinstance(query, SearchQuery):
        merged_ext = _normalize_ext_list((*query.extensions, *extensions)) if extensions else query.extensions
        if merged_ext != query.extensions:
            return SearchQuery(
                raw=query.raw,
                pattern=query.pattern,
                mode="content",
                extensions=merged_ext,
                is_regex=query.is_regex,
                compiled=query.compiled,
                regex_error=query.regex_error,
                case_sensitive=query.case_sensitive,
            )
        return query

    parsed = parse_search_query(query, mode="content", regex_flag=regex)
    if extensions:
        merged_ext = _normalize_ext_list((*parsed.extensions, *extensions))
        return SearchQuery(
            raw=parsed.raw,
            pattern=parsed.pattern,
            mode="content",
            extensions=merged_ext,
            is_regex=parsed.is_regex,
            compiled=parsed.compiled,
            regex_error=parsed.regex_error,
            case_sensitive=parsed.case_sensitive,
        )
    return parsed


def search_files(
    file_paths: Iterable[str],
    query: str | SearchQuery,
    generation: int,
    *,
    cancel_event: threading.Event | None = None,
    on_complete: Callable[[SearchResult], None] | None = None,
    regex: bool = False,
    extensions: tuple[str, ...] = (),
    on_progress: Callable[[SearchProgress], None] | None = None,
) -> SearchResult:
    """Search `query` across `file_paths`, returning structured matches and honest coverage stats."""
    parsed = _coerce_content_query(query, regex=regex, extensions=extensions)
    paths = [p for p in file_paths if matches_extensions(p, parsed.extensions)]
    if parsed.is_regex and parsed.regex_error:
        res = SearchResult(
            parsed.pattern,
            generation,
            {},
            0,
            len(paths),
            0,
            0,
            0,
            False,
            scanned_pdfs=0,
            regex_error=parsed.regex_error,
        )
        if on_complete:
            on_complete(res)
        return res
    if not parsed.pattern:
        res = SearchResult("", generation, {}, 0, len(paths), 0, 0, 0, False)
        if on_complete:
            on_complete(res)
        return res

    matches: dict[str, FileMatch] = {}
    hits_list: list[ContentHit] = []
    searched = 0
    unsupported = 0
    scanned_pdfs = 0
    denied = 0
    partial = 0
    cancelled = False
    seq = 0
    last_emit = time.monotonic()

    for fpath in paths:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        hits, excerpts, status = _search_single_file(
            fpath,
            needle=parsed.pattern,
            compiled=parsed.compiled if parsed.is_regex else None,
            cancel_event=cancel_event,
        )
        if status == "denied":
            denied += 1
        elif status == "scanned_pdf":
            unsupported += 1
            scanned_pdfs += 1
        elif status == "unsupported":
            unsupported += 1
        else:
            searched += 1
            if status == "partial":
                partial += 1
            if hits > 0:
                fm = FileMatch(path=fpath, count=hits, excerpts=tuple(excerpts))
                matches[norm_key(fpath)] = fm
                if on_progress is not None:
                    p_obj = Path(fpath)
                    try:
                        sz = os.lstat(to_native_path(fpath)).st_size
                    except OSError:
                        sz = None
                    hits_list.append(
                        ContentHit(
                            path=fpath,
                            rel_path=p_obj.name,
                            folder_path=str(p_obj.parent),
                            name=p_obj.name,
                            size=sz,
                            count=hits,
                            excerpts=tuple(excerpts),
                            engine="py",
                        )
                    )
                    now = time.monotonic()
                    if (now - last_emit) >= 0.08:
                        last_emit = now
                        seq += 1
                        on_progress(
                            SearchProgress(
                                generation=generation,
                                seq=seq,
                                query=parsed.pattern,
                                hits=tuple(hits_list),
                                searched_files=searched,
                                dirs_scanned=0,
                                engine="py",
                            )
                        )

    res = SearchResult(
        query=parsed.pattern,
        generation=generation,
        matches=matches,
        searched_files=searched,
        total_files=len(paths),
        unsupported=unsupported,
        denied=denied,
        partial=partial,
        cancelled=cancelled,
        scanned_pdfs=scanned_pdfs,
        regex_error="",
    )
    if on_complete is not None:
        on_complete(res)
    return res


def stream_content_search(
    file_paths: Iterable[str],
    query: SearchQuery,
    generation: int,
    *,
    root_dir: str = "",
    cancel_event: threading.Event | None = None,
    on_event: Callable[[StreamSearchEvent], None] | None = None,
    max_hits: int = 500,
    emit_interval_s: float = 0.08,
    clock: Callable[[], float] = time.monotonic,
) -> SearchFinished:
    """Stream SearchProgress and SearchFinished events with ContentHit entries over candidate files."""
    seq = 0

    def _finish(
        hits: list[ContentHit],
        searched: int,
        unsupported: int,
        scanned_pdfs: int,
        denied: int,
        partial: int,
        stop_reason: str = "",
        cancelled: bool = False,
    ) -> SearchFinished:
        nonlocal seq
        seq += 1
        ev = SearchFinished(
            generation=generation,
            seq=seq,
            query=query.pattern,
            hits=tuple(hits),
            searched_files=searched,
            dirs_scanned=0,
            unsupported=unsupported,
            scanned_pdfs=scanned_pdfs,
            denied=denied,
            partial=partial,
            skipped_mounts=0,
            stop_reason=stop_reason,
            cancelled=cancelled,
            engine="py",
        )
        if on_event is not None:
            on_event(ev)
        return ev

    if query.is_regex and query.regex_error:
        return _finish([], 0, 0, 0, 0, 0, stop_reason="invalid_regex")
    if not query.pattern or max_hits <= 0:
        return _finish([], 0, 0, 0, 0, 0)

    hits: list[ContentHit] = []
    searched = 0
    unsupported = 0
    scanned_pdfs = 0
    denied = 0
    partial = 0
    stop_reason = ""
    last_emit = clock()
    first_emitted = False

    for fpath in file_paths:
        if cancel_event is not None and cancel_event.is_set():
            return _finish(hits, searched, unsupported, scanned_pdfs, denied, partial, stop_reason=stop_reason, cancelled=True)
        if not matches_extensions(fpath, query.extensions):
            continue
        count, excerpts, status = _search_single_file(
            fpath,
            needle=query.pattern,
            compiled=query.compiled if query.is_regex else None,
            cancel_event=cancel_event,
        )
        if status == "denied":
            denied += 1
        elif status == "scanned_pdf":
            unsupported += 1
            scanned_pdfs += 1
        elif status == "unsupported":
            unsupported += 1
        else:
            searched += 1
            if status == "partial":
                partial += 1
            if count > 0:
                p_obj = Path(fpath)
                if root_dir:
                    try:
                        rel = os.path.relpath(fpath, root_dir).replace("\\", "/")
                    except ValueError:
                        rel = p_obj.name
                else:
                    rel = p_obj.name
                try:
                    sz = os.lstat(to_native_path(fpath)).st_size
                except OSError:
                    sz = None
                hits.append(
                    ContentHit(
                        path=fpath,
                        rel_path=rel,
                        folder_path=str(p_obj.parent),
                        name=p_obj.name,
                        size=sz,
                        count=count,
                        excerpts=tuple(excerpts),
                        engine="py",
                    )
                )
                if len(hits) >= max_hits:
                    stop_reason = "hit_cap"
                    break
                if on_event is not None:
                    now = clock()
                    if (not first_emitted) or (now - last_emit) >= emit_interval_s:
                        first_emitted = True
                        last_emit = now
                        seq += 1
                        on_event(
                            SearchProgress(
                                generation=generation,
                                seq=seq,
                                query=query.pattern,
                                hits=tuple(hits),
                                searched_files=searched,
                                dirs_scanned=0,
                                engine="py",
                            )
                        )

    return _finish(hits, searched, unsupported, scanned_pdfs, denied, partial, stop_reason=stop_reason)


# --- Ripgrep Fast-Path & Directory Content Search (R-SRCH-004, F-3, F-8) ---


def detect_rg_executable(which: Callable[[str], str | None] | None = None) -> str | None:
    """Return the ripgrep (`rg`) binary path on PATH, or None if absent."""
    fn = which if which is not None else shutil.which
    try:
        found = fn("rg")
        return found if found else None
    except OSError:
        return None


def _utf8_byte_offset_to_char(text: str, raw_bytes: bytes, byte_offset: int) -> int:
    """Convert a UTF-8 byte offset reported by `rg --json` into a Python character offset."""
    if byte_offset <= 0:
        return 0
    if byte_offset >= len(raw_bytes):
        return len(text)
    return len(raw_bytes[:byte_offset].decode("utf-8", errors="replace"))


def _read_health_state(
    health_cache: PathHealthCache | Mapping[str, AccessState] | None,
    path: str,
) -> AccessState | None:
    """Strictly read-only health cache lookup (never mutates off-thread)."""
    if health_cache is None or not path:
        return None
    if isinstance(health_cache, PathHealthCache):
        return health_cache.get(path)
    return health_cache.get(norm_key(path)) or health_cache.get(path)


def _run_rg_directory_search(
    rg_bin: str,
    root_abs: str,
    query: SearchQuery,
    generation: int,
    *,
    cancel_event: threading.Event | None,
    on_event: Callable[[StreamSearchEvent], None] | None,
    max_seconds: float,
    max_depth: int,
    max_hits: int,
    show_hidden: bool,
    stay_on_filesystem: bool,
    emit_interval_s: float,
    clock: Callable[[], float],
) -> SearchFinished | None:
    """Run hardened `rg --no-config --json` subprocess; returns None to trigger pure-Python fallback."""
    argv: list[str] = [
        rg_bin,
        "--no-config",
        "--json",
        "--no-heading",
        "--line-number",
        "--column",
        "--no-follow",
        "--no-messages",
        "--max-filesize",
        "16M",
        "--case-sensitive" if query.case_sensitive else "--ignore-case",
    ]
    if not query.is_regex:
        argv.append("-F")
    for ext in query.extensions:
        clean_ext = ext.lstrip(".")
        if _EXT_TOKEN_RE.match(clean_ext):
            argv.append(f"--iglob=*.{clean_ext}")
    if show_hidden:
        argv.extend(["--hidden", "--no-ignore"])
    else:
        for ig in sorted(_DEFAULT_IGNORED_DIRS):
            argv.append(f"--glob=!{ig}/**")
    if max_depth > 0:
        argv.extend(["--max-depth", str(max_depth)])
    if stay_on_filesystem and os.name != "nt":
        argv.append("--one-file-system")
    argv.extend(["--", query.pattern, root_abs])

    t_start = clock()
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
    except (OSError, ValueError):
        return None

    watchdog_done = threading.Event()
    timed_out = threading.Event()

    def _watchdog() -> None:
        while not watchdog_done.is_set():
            if cancel_event is not None and cancel_event.is_set():
                try:
                    proc.terminate()
                except OSError:
                    pass
                watchdog_done.wait(timeout=0.2)
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                return
            if max_seconds > 0 and (clock() - t_start) >= max_seconds:
                timed_out.set()
                try:
                    proc.terminate()
                except OSError:
                    pass
                watchdog_done.wait(timeout=0.2)
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                return
            watchdog_done.wait(timeout=0.04)

    wd = threading.Thread(target=_watchdog, daemon=True)
    wd.start()

    seq = 0
    last_emit = t_start
    first_emitted = False
    stop_reason = ""
    cancelled = False
    hits_by_key: dict[str, list[object]] = {}
    hit_order: list[str] = []
    searched_files = 0

    def _build_hits_tuple() -> tuple[ContentHit, ...]:
        out: list[ContentHit] = []
        for k in hit_order:
            fpath, rel, folder, name, sz, count, ex_list = hits_by_key[k]
            out.append(
                ContentHit(
                    path=str(fpath),
                    rel_path=str(rel),
                    folder_path=str(folder),
                    name=str(name),
                    size=sz if isinstance(sz, int) else None,
                    count=int(count),
                    excerpts=tuple(ex_list),  # type: ignore[arg-type]
                    engine="rg",
                )
            )
        return tuple(out)

    try:
        assert proc.stdout is not None
        while True:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            if timed_out.is_set() or (max_seconds > 0 and (clock() - t_start) >= max_seconds):
                stop_reason = "time_cap"
                break

            raw_line = proc.stdout.readline(MAX_RG_JSON_LINE_BYTES)
            if not raw_line:
                break
            # Drain remainder of oversized line safely without unbounded memory growth
            if not raw_line.endswith(b"\n"):
                while True:
                    extra = proc.stdout.readline(MAX_RG_JSON_LINE_BYTES)
                    if not extra or extra.endswith(b"\n"):
                        break
                continue

            try:
                obj = json.loads(raw_line.decode("utf-8", errors="replace"))
            except (ValueError, json.JSONDecodeError):
                continue

            ev_type = obj.get("type")
            data = obj.get("data") or {}
            if ev_type == "summary":
                stats = data.get("stats") or {}
                searched_files = max(searched_files, int(stats.get("searches", 0) or 0))
                continue
            if ev_type != "match":
                continue

            path_obj = data.get("path") or {}
            if "text" in path_obj:
                fpath = str(path_obj["text"])
            elif "bytes" in path_obj:
                try:
                    fpath = base64.b64decode(path_obj["bytes"]).decode("utf-8", errors="replace")
                except (ValueError, TypeError):
                    continue
            else:
                continue

            if not is_valid_path_input(fpath):
                continue
            if not matches_extensions(fpath, query.extensions):
                continue

            lines_obj = data.get("lines") or {}
            if "text" in lines_obj:
                line_text = str(lines_obj["text"])
                line_bytes = line_text.encode("utf-8", errors="replace")
                is_utf8 = True
            elif "bytes" in lines_obj:
                try:
                    line_bytes = base64.b64decode(lines_obj["bytes"])
                except (ValueError, TypeError):
                    continue
                line_text = line_bytes.decode("cp1252", errors="replace")
                is_utf8 = False
            else:
                continue

            line_no = int(data.get("line_number", 0) or 0)
            submatches = data.get("submatches") or []
            if not submatches:
                submatches = [{"start": 0, "end": 0}]

            k = norm_key(fpath)
            if k not in hits_by_key:
                if len(hit_order) >= max_hits:
                    stop_reason = "hit_cap"
                    break
                p_obj = Path(fpath)
                try:
                    rel = os.path.relpath(fpath, root_abs).replace("\\", "/")
                except ValueError:
                    rel = p_obj.name
                try:
                    sz: int | None = os.lstat(to_native_path(fpath)).st_size
                except OSError:
                    sz = None
                hits_by_key[k] = [fpath, rel, str(p_obj.parent), p_obj.name, sz, 0, []]
                hit_order.append(k)

            rec = hits_by_key[k]
            ex_list = rec[6]
            assert isinstance(ex_list, list)
            for sm in submatches:
                rec[5] = int(rec[5]) + 1
                if len(ex_list) < MAX_EXCERPTS_PER_FILE:
                    b_start = int(sm.get("start", 0) or 0)
                    b_end = int(sm.get("end", b_start) or b_start)
                    if is_utf8:
                        c_s = _utf8_byte_offset_to_char(line_text, line_bytes, b_start)
                        c_e = _utf8_byte_offset_to_char(line_text, line_bytes, b_end)
                    else:
                        c_s = max(0, min(b_start, len(line_text)))
                        c_e = max(c_s, min(b_end, len(line_text)))
                    snip, rel_s, rel_e = _window_excerpt(line_text[:MAX_LINE_SCAN_CHARS], c_s, c_e)
                    ex_list.append(MatchExcerpt(f"L{line_no:04d}", snip, line_no=line_no, col_start=rel_s, col_end=rel_e))

            if on_event is not None:
                now = clock()
                if (not first_emitted) or (now - last_emit) >= emit_interval_s:
                    first_emitted = True
                    last_emit = now
                    seq += 1
                    on_event(
                        SearchProgress(
                            generation=generation,
                            seq=seq,
                            query=query.pattern,
                            hits=_build_hits_tuple(),
                            searched_files=max(searched_files, len(hit_order)),
                            dirs_scanned=0,
                            engine="rg",
                        )
                    )
    finally:
        watchdog_done.set()
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=0.5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        wd.join(timeout=0.5)

    rc = proc.returncode
    # Exit code 2 means rg rejected regex/glob/flag (e.g. Python lookaround) -> transparent pure-Python fallback!
    if (not cancelled) and (not stop_reason) and rc == 2 and not hit_order:
        return None

    if timed_out.is_set() and not stop_reason:
        stop_reason = "time_cap"
    if cancel_event is not None and cancel_event.is_set():
        cancelled = True

    seq += 1
    ev = SearchFinished(
        generation=generation,
        seq=seq,
        query=query.pattern,
        hits=_build_hits_tuple(),
        searched_files=max(searched_files, len(hit_order)),
        dirs_scanned=0,
        unsupported=0,
        scanned_pdfs=0,
        denied=0,
        partial=0,
        skipped_mounts=0,
        stop_reason=stop_reason,
        cancelled=cancelled,
        engine="rg",
    )
    if on_event is not None:
        on_event(ev)
    return ev


def search_directory_content(
    root: str,
    query: SearchQuery,
    generation: int,
    *,
    cancel_event: threading.Event | None = None,
    on_event: Callable[[StreamSearchEvent], None] | None = None,
    rg_path: str | None = None,
    use_rg: bool = True,
    max_dirs: int = 800,
    max_seconds: float = 3.0,
    max_depth: int = 8,
    max_hits: int = 500,
    show_hidden: bool = False,
    stay_on_filesystem: bool = True,
    dev_for_path: Callable[[str], int | None] | None = None,
    health_cache: PathHealthCache | Mapping[str, AccessState] | None = None,
    emit_interval_s: float = 0.08,
    clock: Callable[[], float] = time.monotonic,
) -> SearchFinished:
    """Streaming directory content search using hardened `rg` fast-path with pure-Python anti-hang fallback."""
    seq = 0

    def _finish_py(
        hits: list[ContentHit],
        searched: int,
        dirs_scanned: int,
        unsupported: int,
        scanned_pdfs: int,
        denied: int,
        partial: int,
        skipped_mounts: int,
        stop_reason: str = "",
        cancelled: bool = False,
    ) -> SearchFinished:
        nonlocal seq
        seq += 1
        ev = SearchFinished(
            generation=generation,
            seq=seq,
            query=query.pattern,
            hits=tuple(hits),
            searched_files=searched,
            dirs_scanned=dirs_scanned,
            unsupported=unsupported,
            scanned_pdfs=scanned_pdfs,
            denied=denied,
            partial=partial,
            skipped_mounts=skipped_mounts,
            stop_reason=stop_reason,
            cancelled=cancelled,
            engine="py",
        )
        if on_event is not None:
            on_event(ev)
        return ev

    if query.is_regex and query.regex_error:
        return _finish_py([], 0, 0, 0, 0, 0, 0, 0, stop_reason="invalid_regex")
    if not query.pattern or max_hits <= 0:
        return _finish_py([], 0, 0, 0, 0, 0, 0, 0)
    if not is_valid_path_input(root):
        return _finish_py([], 0, 0, 0, 0, 1, 0, 0)

    root_abs = safe_resolve(root) or os.path.abspath(root)
    if not safe_is_dir(root_abs):
        return _finish_py([], 0, 0, 0, 0, 1, 0, 0)

    # Check if rg fast-path is eligible (text search, no custom dev_for_path hook, no non-text ext requested)
    wants_non_text = any(ext in _NON_TEXT_EXTS for ext in query.extensions)
    rg_bin = rg_path if rg_path is not None else (detect_rg_executable() if use_rg else None)
    if use_rg and rg_bin and dev_for_path is None and not wants_non_text:
        rg_res = _run_rg_directory_search(
            rg_bin,
            root_abs,
            query,
            generation,
            cancel_event=cancel_event,
            on_event=on_event,
            max_seconds=max_seconds,
            max_depth=max_depth,
            max_hits=max_hits,
            show_hidden=show_hidden,
            stay_on_filesystem=stay_on_filesystem,
            emit_interval_s=emit_interval_s,
            clock=clock,
        )
        if rg_res is not None:
            return rg_res

    # Pure-Python anti-hang streaming BFS walker
    def _get_dev(target_path: str, entry: os.DirEntry[str] | None = None) -> int | None:
        if dev_for_path is not None:
            return dev_for_path(target_path)
        try:
            if entry is not None:
                st = entry.stat(follow_symlinks=False)
            else:
                nat = to_native_path(target_path)
                if not nat:
                    return None
                st = os.stat(nat)
            return int(st.st_dev)
        except (PermissionError, OSError, RuntimeError, ValueError):
            return None

    root_dev = _get_dev(root_abs) if stay_on_filesystem else None
    t_start = clock()
    last_emit = t_start
    first_emitted = False
    is_posix = os.name != "nt"

    queue: collections.deque[tuple[str, str, int]] = collections.deque([(root_abs, "", 0)])
    hits: list[ContentHit] = []
    searched = 0
    dirs_scanned = 0
    unsupported = 0
    scanned_pdfs = 0
    denied = 0
    partial = 0
    skipped_mounts = 0
    stop_reason = ""
    hit_depth_cap = False

    while queue:
        if cancel_event is not None and cancel_event.is_set():
            return _finish_py(hits, searched, dirs_scanned, unsupported, scanned_pdfs, denied, partial, skipped_mounts, stop_reason=stop_reason, cancelled=True)
        if max_dirs > 0 and dirs_scanned >= max_dirs:
            stop_reason = "dir_cap"
            break
        if max_seconds > 0 and (clock() - t_start) >= max_seconds:
            stop_reason = "time_cap"
            break

        cur_dir, cur_rel, depth = queue.popleft()
        if _read_health_state(health_cache, cur_dir) in {"denied", "offline"}:
            denied += 1
            continue

        dirs_scanned += 1
        scan_dir = to_native_path(cur_dir)
        if not scan_dir:
            denied += 1
            continue

        try:
            with os.scandir(scan_dir) as it:
                for entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        return _finish_py(hits, searched, dirs_scanned, unsupported, scanned_pdfs, denied, partial, skipped_mounts, stop_reason=stop_reason, cancelled=True)
                    if max_seconds > 0 and (clock() - t_start) >= max_seconds:
                        stop_reason = "time_cap"
                        break

                    name = entry.name
                    name_cf = name.casefold()
                    if not show_hidden and (name.startswith(".") or name_cf in _WIN_SYSTEM_HIDDEN_CF):
                        continue

                    child_path = os.path.join(cur_dir, name)
                    child_rel = f"{cur_rel}/{name}" if cur_rel else name

                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except (OSError, RuntimeError, ValueError):
                        denied += 1
                        continue

                    if is_dir:
                        try:
                            jfn = getattr(entry, "is_junction", None)
                            is_link = entry.is_symlink() or (bool(jfn()) if callable(jfn) else False)
                        except (OSError, RuntimeError, ValueError):
                            denied += 1
                            continue
                        if is_link:
                            continue
                        if not show_hidden and (name_cf in _DEFAULT_IGNORED_DIRS or name_cf.endswith(".git")):
                            continue
                        if _read_health_state(health_cache, child_path) in {"denied", "offline"}:
                            denied += 1
                            continue
                        if is_posix and child_path in _POSIX_VIRTUAL_ROOTS:
                            skipped_mounts += 1
                            continue
                        if stay_on_filesystem and root_dev:
                            cdev = _get_dev(child_path, entry)
                            if cdev and cdev != root_dev:
                                skipped_mounts += 1
                                continue
                        if max_depth <= 0 or (depth + 1) < max_depth:
                            queue.append((child_path, child_rel, depth + 1))
                        else:
                            hit_depth_cap = True
                        continue

                    if not matches_extensions(name, query.extensions):
                        continue

                    count, excerpts, status = _search_single_file(
                        child_path,
                        needle=query.pattern,
                        compiled=query.compiled if query.is_regex else None,
                        cancel_event=cancel_event,
                    )
                    if status == "denied":
                        denied += 1
                    elif status == "scanned_pdf":
                        unsupported += 1
                        scanned_pdfs += 1
                    elif status == "unsupported":
                        unsupported += 1
                    else:
                        searched += 1
                        if status == "partial":
                            partial += 1
                        if count > 0:
                            try:
                                sz = entry.stat(follow_symlinks=False).st_size
                            except OSError:
                                sz = None
                            hits.append(
                                ContentHit(
                                    path=child_path,
                                    rel_path=child_rel,
                                    folder_path=cur_dir,
                                    name=name,
                                    size=sz,
                                    count=count,
                                    excerpts=tuple(excerpts),
                                    engine="py",
                                )
                            )
                            if len(hits) >= max_hits:
                                stop_reason = "hit_cap"
                                break
                            if on_event is not None:
                                now = clock()
                                if (not first_emitted) or (now - last_emit) >= emit_interval_s:
                                    first_emitted = True
                                    last_emit = now
                                    seq += 1
                                    on_event(
                                        SearchProgress(
                                            generation=generation,
                                            seq=seq,
                                            query=query.pattern,
                                            hits=tuple(hits),
                                            searched_files=searched,
                                            dirs_scanned=dirs_scanned,
                                            engine="py",
                                        )
                                    )
        except PermissionError:
            denied += 1
            continue
        except OSError:
            denied += 1
            continue

        if stop_reason:
            break

    if not stop_reason and hit_depth_cap:
        stop_reason = "depth_cap"

    return _finish_py(hits, searched, dirs_scanned, unsupported, scanned_pdfs, denied, partial, skipped_mounts, stop_reason=stop_reason)


# --- Match-Centered Live Dossier Preview (R-SRCH-005, F-4, F-5, F-9) ---


def build_match_centered_preview(
    path: str,
    *,
    line_no: int,
    col_start: int = -1,
    col_end: int = -1,
    match_index: int = 0,
    total_matches: int = 1,
    radius: int = 6,
    query_label: str = "",
) -> FilePreview:
    """Build a sanitized bounded context preview centered on `line_no` for DossierInspector."""
    tot = max(1, total_matches)
    idx_disp = max(0, min(match_index, tot - 1)) + 1
    clean_q = _clean_text(query_label).strip()[:40]
    q_tail = f" · {clean_q}" if clean_q else ""

    if not is_valid_path_input(path):
        return FilePreview(kind="error", encoding="MATCH", note="Invalid match path")
    native_p = to_native_path(path)
    if not native_p:
        return FilePreview(kind="error", encoding="MATCH", note="Invalid match path")

    try:
        st = os.lstat(native_p)
    except PermissionError:
        return FilePreview(kind="error", encoding="MATCH", note="Access denied reading match preview")
    except OSError:
        return FilePreview(kind="error", encoding="MATCH", note="Match file unavailable")

    if stat.S_ISLNK(st.st_mode):
        return FilePreview(kind="link", encoding="MATCH", note="Symlink not followed for match preview")
    if not stat.S_ISREG(st.st_mode):
        return FilePreview(kind="error", encoding="MATCH", note="Not a regular file")

    if line_no <= 0:
        hdr = f"MATCH {idx_disp}/{tot}{q_tail}"
        return FilePreview(
            kind="text",
            encoding="MATCH",
            head_lines=(hdr, "(Non-line match — see MATCH EVIDENCE or press e to open)"),
            tail_lines=(),
            note=f"Match {idx_disp}/{tot} · F3/n next · Shift+F3/N prev · e Open",
        )

    lo = max(1, line_no - max(0, radius))
    hi = line_no + max(0, radius)
    context: list[str] = [f"MATCH {idx_disp}/{tot} · L{line_no:04d}{q_tail}"]
    truncated = False

    try:
        with open(native_p, "rb") as fh:
            probe = fh.read(2048)
            is_bin = b"\x00" in probe or (
                len(probe) > 0 and sum(1 for b in probe if b < 9 or (13 < b < 32) or b == 127) / len(probe) > 0.25
            )
            if is_bin:
                return FilePreview(
                    kind="text",
                    encoding="MATCH",
                    head_lines=(context[0], "(Binary file match — press e to inspect externally)"),
                    tail_lines=(),
                    note=f"Match {idx_disp}/{tot} · F3/n next · Shift+F3/N prev · e Open",
                )
            fh.seek(0)
            read_total = 0
            found_target = False
            cur_no = 0
            while read_total < MAX_MATCH_PREVIEW_BYTES:
                remaining = MAX_MATCH_PREVIEW_BYTES - read_total
                raw_line = fh.readline(min(65536, remaining + 1))
                if not raw_line:
                    break
                cur_no += 1
                read_total += len(raw_line)
                line_capped = False
                if read_total > MAX_MATCH_PREVIEW_BYTES:
                    raw_line = raw_line[: max(0, len(raw_line) - (read_total - MAX_MATCH_PREVIEW_BYTES))]
                    truncated = True
                    line_capped = True
                if not raw_line.endswith(b"\n") and not line_capped:
                    # Drain rest of huge line in bounded chunks without allocating >64 KiB
                    while read_total < MAX_MATCH_PREVIEW_BYTES:
                        skip_rem = MAX_MATCH_PREVIEW_BYTES - read_total
                        extra = fh.readline(min(65536, skip_rem + 1))
                        if not extra:
                            break
                        read_total += len(extra)
                        if extra.endswith(b"\n"):
                            break
                    if read_total >= MAX_MATCH_PREVIEW_BYTES:
                        truncated = True
                if cur_no < lo:
                    continue
                if cur_no > hi:
                    break
                try:
                    decoded = raw_line.decode("utf-8")
                except UnicodeDecodeError:
                    decoded = raw_line.decode("cp1252", errors="replace")
                clean_ln = _clean_text(decoded).replace("\t", "  ")[:160]
                marker = "▸" if cur_no == line_no else " "
                if cur_no == line_no:
                    found_target = True
                context.append(f"{marker} L{cur_no:04d} │ {clean_ln}")
                if truncated:
                    break
            if not found_target and truncated:
                context.append(f"(Line L{line_no:04d} beyond 4 MiB preview cap — press e to open)")
    except PermissionError:
        return FilePreview(kind="error", encoding="MATCH", note="Access denied reading match preview")
    except OSError:
        return FilePreview(kind="error", encoding="MATCH", note="Could not read match preview")

    note = f"Match {idx_disp}/{tot} · L{line_no} · F3/n next · Shift+F3/N prev · e Open"
    return FilePreview(
        kind="text",
        encoding="MATCH",
        head_lines=tuple(context),
        tail_lines=(),
        note=note,
        truncated=truncated,
    )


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
