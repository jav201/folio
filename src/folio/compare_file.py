"""Fast pure-Python text & binary file diff engine with atomic single-hunk copy.

Zero UI/Textual/Rich imports: pure stdlib + ``folio.fs_safe`` +
``folio.compare_folder`` helpers only. Implements iterative unique-line
anchor-split diffing with bounded block-area fallback, lazy bounded intra-line
character spans, git-apply-compatible unified diff formatting, 64 KB windowed
binary Hex Diff and bounded offset search, and atomic descriptor-safe single-hunk
copy with full-file SHA-256 stale-edit verification.
"""
from __future__ import annotations

import bisect
from collections.abc import Sequence
from dataclasses import dataclass
import difflib
import errno
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
import time
from typing import BinaryIO

from folio.compare_folder import (
    _NonRegularFileError,
    _SYMLINK_ERRNOS,
    _is_reparse_point,
    _is_strict_int,
    _open_regular_file,
    _read_exact,
    _sanitize_error_text,
)
from folio.fs_safe import is_valid_path_input, to_native_path

DEFAULT_MAX_TEXT_BYTES: int = 8 * 1024 * 1024
MAX_TEXT_BYTES_CAP: int = 64 * 1024 * 1024
DEFAULT_MAX_INTRALINE_CHARS: int = 4096
MAX_INTRALINE_CHARS_CAP: int = 65536
MAX_MATCHER_BLOCK_AREA: int = 250_000
MAX_INTRALINE_AREA: int = 65_536
DEFAULT_HEX_WINDOW_BYTES: int = 65536
MAX_HEX_WINDOW_BYTES: int = 1024 * 1024
HEX_ROW_BYTES: int = 16
DEFAULT_BINARY_SCAN_CHUNK: int = 65536
DEFAULT_UNIFIED_CONTEXT: int = 3
MAX_UNIFIED_CONTEXT: int = 100

VALID_HUNK_DIRECTIONS: frozenset[str] = frozenset({"left_to_right", "right_to_left"})
VALID_STEP_DIRECTIONS: frozenset[str] = frozenset({"next", "prev"})

_TEXT_READ_CHUNK_BYTES: int = 65536
_STRICT_EOL_RE = re.compile(r"\r\n|\n|\r")
_HORIZ_WS_RE = re.compile(r"[ \t]+")
_ASCII_TRANS: bytes = bytes(b if 0x20 <= b <= 0x7E else ord(".") for b in range(256))

_GIT_QUOTE_MAP: dict[str, str] = {
    "\\": "\\\\",
    '"': '\\"',
    "\t": "\\t",
    "\b": "\\b",
    "\f": "\\f",
    "\v": "\\v",
    "\a": "\\a",
}

__all__ = [
    "DEFAULT_MAX_TEXT_BYTES",
    "MAX_TEXT_BYTES_CAP",
    "DEFAULT_MAX_INTRALINE_CHARS",
    "MAX_INTRALINE_CHARS_CAP",
    "MAX_MATCHER_BLOCK_AREA",
    "MAX_INTRALINE_AREA",
    "DEFAULT_HEX_WINDOW_BYTES",
    "MAX_HEX_WINDOW_BYTES",
    "HEX_ROW_BYTES",
    "DEFAULT_BINARY_SCAN_CHUNK",
    "DEFAULT_UNIFIED_CONTEXT",
    "MAX_UNIFIED_CONTEXT",
    "VALID_HUNK_DIRECTIONS",
    "VALID_STEP_DIRECTIONS",
    "FileDiffOptions",
    "FileDiffLine",
    "FileDiffHunk",
    "FileDiffResult",
    "HexDiffRow",
    "HexDiffResult",
    "HunkCopyResult",
    "compare_text_files",
    "compute_intraline_spans",
    "format_unified_diff",
    "step_hunk_index",
    "compare_binary_window",
    "find_next_binary_diff_offset",
    "apply_hunk_copy",
]


@dataclass(frozen=True, slots=True)
class FileDiffOptions:
    """Immutable configuration contract for text file diffing."""

    ignore_whitespace: bool = False
    ignore_case: bool = False
    ignore_eol: bool = False
    max_text_bytes: int = DEFAULT_MAX_TEXT_BYTES
    max_intraline_chars: int = DEFAULT_MAX_INTRALINE_CHARS
    context_lines: int = DEFAULT_UNIFIED_CONTEXT
    follow_symlinks: bool = False


@dataclass(frozen=True, slots=True)
class FileDiffLine:
    """Immutable side-by-side aligned diff row."""

    kind: str
    left_lineno: int | None
    right_lineno: int | None
    left_text: str
    right_text: str
    hunk_id: int


@dataclass(frozen=True, slots=True)
class FileDiffHunk:
    """Immutable 1-based contiguous hunk span over diff rows and raw lines."""

    hunk_id: int
    row_start: int
    row_end: int
    left_start: int
    left_end: int
    right_start: int
    right_end: int


@dataclass(frozen=True, slots=True)
class FileDiffResult:
    """Immutable outcome of a text file comparison."""

    left_path: str
    right_path: str
    status: str
    lines: tuple[FileDiffLine, ...]
    hunks: tuple[FileDiffHunk, ...]
    left_line_count: int
    right_line_count: int
    added_lines: int
    deleted_lines: int
    replaced_lines: int
    left_size: int | None
    right_size: int | None
    left_encoding: str
    right_encoding: str
    left_eol: str
    right_eol: str
    elapsed_s: float
    error: str | None = None
    bytes_read: int = 0
    context_lines: int = DEFAULT_UNIFIED_CONTEXT
    left_has_trailing_newline: bool = True
    right_has_trailing_newline: bool = True
    left_sha256: str = ""
    right_sha256: str = ""


@dataclass(frozen=True, slots=True)
class HexDiffRow:
    """Immutable 16-byte aligned binary hex diff row."""

    offset: int
    left_bytes: bytes
    right_bytes: bytes
    diff_mask: tuple[bool, ...]
    left_ascii: str
    right_ascii: str


@dataclass(frozen=True, slots=True)
class HexDiffResult:
    """Immutable outcome of a bounded windowed binary Hex Diff."""

    left_path: str
    right_path: str
    status: str
    offset: int
    window_bytes: int
    left_total_size: int
    right_total_size: int
    bytes_read: int
    changed_bytes: int
    rows: tuple[HexDiffRow, ...]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class HunkCopyResult:
    """Immutable outcome of an atomic single-hunk copy operation."""

    ok: bool
    direction: str
    hunk_id: int
    target_path: str
    bytes_written: int
    preserved_eol: str
    error: str | None = None


def _safe_path_str(path: object) -> str:
    return "" if path is None else str(path)


def _expand_file_path(path: object) -> tuple[str | None, str | None]:
    """Validate path input and expand user home without resolving symlinks."""
    if not isinstance(path, (str, Path)) or not is_valid_path_input(path):
        return (None, "Invalid file path: empty, whitespace-only, or contains NUL")
    raw = str(path)
    try:
        expanded = str(Path(raw).expanduser())
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return (None, _sanitize_error_text(exc) or "Failed to expand file path")
    if not is_valid_path_input(expanded):
        return (None, "Invalid expanded file path")
    return (expanded, None)


def _validate_diff_options(options: object) -> str | None:
    """Validate FileDiffOptions bounds using strict-int and bool checks."""
    if not isinstance(options, FileDiffOptions):
        return "Invalid options: expected FileDiffOptions"
    if not isinstance(options.ignore_whitespace, bool):
        return "Invalid ignore_whitespace: expected bool"
    if not isinstance(options.ignore_case, bool):
        return "Invalid ignore_case: expected bool"
    if not isinstance(options.ignore_eol, bool):
        return "Invalid ignore_eol: expected bool"
    if not isinstance(options.follow_symlinks, bool):
        return "Invalid follow_symlinks: expected bool"
    if not _is_strict_int(options.max_text_bytes) or not (
        1 <= options.max_text_bytes <= MAX_TEXT_BYTES_CAP
    ):
        return _sanitize_error_text(
            f"Invalid max_text_bytes: {options.max_text_bytes!r}; "
            f"expected integer in 1..{MAX_TEXT_BYTES_CAP}"
        )
    if not _is_strict_int(options.max_intraline_chars) or not (
        1 <= options.max_intraline_chars <= MAX_INTRALINE_CHARS_CAP
    ):
        return _sanitize_error_text(
            f"Invalid max_intraline_chars: {options.max_intraline_chars!r}; "
            f"expected integer in 1..{MAX_INTRALINE_CHARS_CAP}"
        )
    if not _is_strict_int(options.context_lines) or not (
        0 <= options.context_lines <= MAX_UNIFIED_CONTEXT
    ):
        return _sanitize_error_text(
            f"Invalid context_lines: {options.context_lines!r}; "
            f"expected integer in 0..{MAX_UNIFIED_CONTEXT}"
        )
    return None


def _read_bounded_text_bytes(
    fh: BinaryIO,
    max_text_bytes: int,
) -> tuple[str, bytes, int]:
    """Read up to max_text_bytes + 1 bytes in bounded chunks with early NUL detection.

    Returns ``(state, data, bytes_read)`` where ``state`` is ``"ok"``,
    ``"oversized"``, or ``"binary"``.
    """
    chunks: list[bytes] = []
    read_total = 0
    limit = max_text_bytes + 1
    while read_total < limit:
        to_read = min(_TEXT_READ_CHUNK_BYTES, limit - read_total)
        part = _read_exact(fh, to_read)
        if not part:
            break
        read_total += len(part)
        if read_total > max_text_bytes:
            return ("oversized", b"", read_total)
        if b"\x00" in part:
            return ("binary", b"", read_total)
        chunks.append(part)
    if not chunks:
        return ("ok", b"", read_total)
    raw = chunks[0] if len(chunks) == 1 else b"".join(chunks)
    return ("ok", raw, read_total)


def _decode_text_bytes(raw: bytes) -> tuple[str, str]:
    """Decode UTF-8 strictly (utf-8-sig only on valid UTF-8 with BOM), else latin-1."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return (raw[3:].decode("utf-8"), "utf-8-sig")
        except UnicodeDecodeError:
            return (raw.decode("latin-1"), "latin-1")
    try:
        return (raw.decode("utf-8"), "utf-8")
    except UnicodeDecodeError:
        return (raw.decode("latin-1"), "latin-1")


def _split_lines_strict(text: str) -> tuple[list[tuple[str, str]], str, bool]:
    """Split text strictly on CRLF, LF, or CR without splitting Unicode/VT/FF chars."""
    if not text:
        return ([], "NONE", True)

    parts: list[tuple[str, str]] = []
    has_crlf = False
    has_lf = False
    has_cr = False
    pos = 0
    n = len(text)
    for match in _STRICT_EOL_RE.finditer(text):
        start, end = match.span()
        eol = match.group(0)
        parts.append((text[pos:start], eol))
        if eol == "\r\n":
            has_crlf = True
        elif eol == "\n":
            has_lf = True
        else:
            has_cr = True
        pos = end

    if pos < n:
        parts.append((text[pos:], ""))
        has_trailing_newline = False
    else:
        has_trailing_newline = True

    eol_kinds = int(has_crlf) + int(has_lf) + int(has_cr)
    if eol_kinds == 0:
        eol_label = "NONE"
    elif eol_kinds > 1:
        eol_label = "MIXED"
    elif has_crlf:
        eol_label = "CRLF"
    elif has_lf:
        eol_label = "LF"
    else:
        eol_label = "CR"

    return (parts, eol_label, has_trailing_newline)


def _normalize_line_key(body: str, eol: str, options: FileDiffOptions) -> str:
    """Normalize line body before attaching EOL so whitespace rules never cross EOL."""
    key = body
    if options.ignore_whitespace:
        key = _HORIZ_WS_RE.sub(" ", key.strip(" \t"))
    if options.ignore_case:
        key = key.casefold()
    if not options.ignore_eol:
        key = key + eol
    return key


def _find_unique_lis_anchors(
    left_keys: Sequence[str],
    right_keys: Sequence[str],
    l1: int,
    l2: int,
    r1: int,
    r2: int,
) -> list[tuple[int, int]]:
    """Find Longest Increasing Subsequence of unique matching line pairs in O(N + K log K)."""
    left_pos: dict[str, int] = {}
    for idx in range(l1, l2):
        key = left_keys[idx]
        left_pos[key] = -1 if key in left_pos else idx

    right_pos: dict[str, int] = {}
    for idx in range(r1, r2):
        key = right_keys[idx]
        right_pos[key] = -1 if key in right_pos else idx

    anchors_raw: list[tuple[int, int]] = []
    for key, li in left_pos.items():
        if li != -1:
            ri = right_pos.get(key, -1)
            if ri != -1:
                anchors_raw.append((li, ri))

    if not anchors_raw:
        return []

    tails_ri: list[int] = []
    tails_idx: list[int] = []
    prev_idx: list[int] = [-1] * len(anchors_raw)

    for a_i, (_, ri) in enumerate(anchors_raw):
        pos = bisect.bisect_left(tails_ri, ri)
        if pos == len(tails_ri):
            tails_ri.append(ri)
            tails_idx.append(a_i)
        else:
            tails_ri[pos] = ri
            tails_idx[pos] = a_i
        if pos > 0:
            prev_idx[a_i] = tails_idx[pos - 1]

    lis_anchors: list[tuple[int, int]] = []
    cur = tails_idx[-1]
    while cur != -1:
        lis_anchors.append(anchors_raw[cur])
        cur = prev_idx[cur]
    lis_anchors.reverse()
    return lis_anchors


def _align_line_keys(
    left_keys: Sequence[str],
    right_keys: Sequence[str],
) -> list[tuple[str, int, int, int, int]]:
    """Iteratively align line keys via bounded unique-line anchor split with cumulative area guard (F-1, F-10)."""
    raw_ops: list[tuple[str, int, int, int, int]] = []
    # Stack items: (is_emit, tag, l1, l2, r1, r2, depth)
    stack: list[tuple[bool, str, int, int, int, int, int]] = [
        (False, "", 0, len(left_keys), 0, len(right_keys), 0)
    ]
    max_cum_matcher_area = MAX_MATCHER_BLOCK_AREA * 2
    cum_matcher_area = 0
    max_anchor_work = max(8192, 16 * (len(left_keys) + len(right_keys)))
    cum_anchor_work = 0
    max_anchor_depth = 64

    while stack:
        is_emit, tag, l1, l2, r1, r2, depth = stack.pop()
        if is_emit:
            if l1 < l2 or r1 < r2:
                raw_ops.append((tag, l1, l2, r1, r2))
            continue

        if l1 == l2 and r1 == r2:
            continue
        if l1 == l2:
            raw_ops.append(("insert", l1, l2, r1, r2))
            continue
        if r1 == r2:
            raw_ops.append(("delete", l1, l2, r1, r2))
            continue

        # Trim common prefix and suffix in O(N)
        prefix = 0
        max_pre = min(l2 - l1, r2 - r1)
        while prefix < max_pre and left_keys[l1 + prefix] == right_keys[r1 + prefix]:
            prefix += 1
        l1_mid = l1 + prefix
        r1_mid = r1 + prefix

        suffix = 0
        max_suf = min(l2 - l1_mid, r2 - r1_mid)
        while (
            suffix < max_suf
            and left_keys[l2 - 1 - suffix] == right_keys[r2 - 1 - suffix]
        ):
            suffix += 1
        l2_mid = l2 - suffix
        r2_mid = r2 - suffix

        pieces: list[tuple[bool, str, int, int, int, int, int]] = []
        if prefix > 0:
            pieces.append((True, "equal", l1, l1_mid, r1, r1_mid, depth))

        len_a = l2_mid - l1_mid
        len_b = r2_mid - r1_mid

        if len_a == 0 and len_b > 0:
            pieces.append((True, "insert", l1_mid, l2_mid, r1_mid, r2_mid, depth))
        elif len_b == 0 and len_a > 0:
            pieces.append((True, "delete", l1_mid, l2_mid, r1_mid, r2_mid, depth))
        elif len_a > 0 and len_b > 0:
            anchors: list[tuple[int, int]] = []
            if depth < max_anchor_depth and cum_anchor_work + len_a + len_b <= max_anchor_work:
                cum_anchor_work += len_a + len_b
                anchors = _find_unique_lis_anchors(
                    left_keys, right_keys, l1_mid, l2_mid, r1_mid, r2_mid
                )
            if anchors:
                cur_l = l1_mid
                cur_r = r1_mid
                nxt_depth = depth + 1
                for al, ar in anchors:
                    if cur_l < al or cur_r < ar:
                        pieces.append((False, "", cur_l, al, cur_r, ar, nxt_depth))
                    pieces.append((True, "equal", al, al + 1, ar, ar + 1, nxt_depth))
                    cur_l = al + 1
                    cur_r = ar + 1
                if cur_l < l2_mid or cur_r < r2_mid:
                    pieces.append((False, "", cur_l, l2_mid, cur_r, r2_mid, nxt_depth))
            else:
                block_area = len_a * len_b
                if (
                    block_area <= MAX_MATCHER_BLOCK_AREA
                    and cum_matcher_area + block_area <= max_cum_matcher_area
                ):
                    cum_matcher_area += block_area
                    matcher = difflib.SequenceMatcher(
                        None,
                        left_keys[l1_mid:l2_mid],
                        right_keys[r1_mid:r2_mid],
                        autojunk=False,
                    )
                    for m_tag, i1, i2, j1, j2 in matcher.get_opcodes():
                        pieces.append(
                            (
                                True,
                                m_tag,
                                l1_mid + i1,
                                l1_mid + i2,
                                r1_mid + j1,
                                r1_mid + j2,
                                depth,
                            )
                        )
                else:
                    pieces.append((True, "replace", l1_mid, l2_mid, r1_mid, r2_mid, depth))

        if suffix > 0:
            pieces.append((True, "equal", l2_mid, l2, r2_mid, r2, depth))

        for item in reversed(pieces):
            stack.append(item)

    # Coalesce adjacent equal ops and adjacent non-equal ops into maximal blocks
    merged: list[tuple[str, int, int, int, int]] = []
    for op_tag, ol1, ol2, or1, or2 in raw_ops:
        norm_tag = "equal" if op_tag == "equal" else "change"
        if merged and merged[-1][0] == norm_tag:
            prev_tag, pl1, _, pr1, _ = merged[-1]
            merged[-1] = (prev_tag, pl1, ol2, pr1, or2)
        else:
            merged.append((norm_tag, ol1, ol2, or1, or2))
    return merged


def _empty_file_diff_result(
    left_path: str,
    right_path: str,
    status: str,
    elapsed_s: float,
    *,
    left_size: int | None = None,
    right_size: int | None = None,
    bytes_read: int = 0,
    context_lines: int = DEFAULT_UNIFIED_CONTEXT,
    error: str | None = None,
) -> FileDiffResult:
    return FileDiffResult(
        left_path=left_path,
        right_path=right_path,
        status=status,
        lines=(),
        hunks=(),
        left_line_count=0,
        right_line_count=0,
        added_lines=0,
        deleted_lines=0,
        replaced_lines=0,
        left_size=left_size,
        right_size=right_size,
        left_encoding="",
        right_encoding="",
        left_eol="NONE",
        right_eol="NONE",
        elapsed_s=max(0.0, elapsed_s),
        error=error,
        bytes_read=bytes_read,
        context_lines=context_lines,
        left_has_trailing_newline=True,
        right_has_trailing_newline=True,
        left_sha256="",
        right_sha256="",
    )


def compare_text_files(
    left_path: str | Path,
    right_path: str | Path,
    options: FileDiffOptions | None = None,
) -> FileDiffResult:
    """Compare two text files safely with iterative anchor-split line alignment."""
    t0 = time.perf_counter()
    raw_left = _safe_path_str(left_path)
    raw_right = _safe_path_str(right_path)

    opts = FileDiffOptions() if options is None else options
    opt_err = _validate_diff_options(opts)
    if opt_err is not None:
        return _empty_file_diff_result(
            raw_left,
            raw_right,
            "error",
            time.perf_counter() - t0,
            error=opt_err,
        )

    exp_left, left_err = _expand_file_path(left_path)
    if left_err is not None or exp_left is None:
        return _empty_file_diff_result(
            raw_left,
            raw_right,
            "error",
            time.perf_counter() - t0,
            context_lines=opts.context_lines,
            error=left_err or "Invalid left path",
        )

    exp_right, right_err = _expand_file_path(right_path)
    if right_err is not None or exp_right is None:
        return _empty_file_diff_result(
            exp_left,
            raw_right,
            "error",
            time.perf_counter() - t0,
            context_lines=opts.context_lines,
            error=right_err or "Invalid right path",
        )

    fh_l: BinaryIO | None = None
    fh_r: BinaryIO | None = None
    left_size: int | None = None
    right_size: int | None = None
    bytes_read = 0
    try:
        try:
            fh_l, st_l = _open_regular_file(exp_left, follow_symlinks=opts.follow_symlinks)
            left_size = int(st_l.st_size)
        except OSError as exc:
            if exc.errno in _SYMLINK_ERRNOS:
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "link",
                    time.perf_counter() - t0,
                    context_lines=opts.context_lines,
                )
            return _empty_file_diff_result(
                exp_left,
                exp_right,
                "error",
                time.perf_counter() - t0,
                context_lines=opts.context_lines,
                error=_sanitize_error_text(exc),
            )

        try:
            fh_r, st_r = _open_regular_file(exp_right, follow_symlinks=opts.follow_symlinks)
            right_size = int(st_r.st_size)
        except OSError as exc:
            if exc.errno in _SYMLINK_ERRNOS:
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "link",
                    time.perf_counter() - t0,
                    left_size=left_size,
                    context_lines=opts.context_lines,
                )
            return _empty_file_diff_result(
                exp_left,
                exp_right,
                "error",
                time.perf_counter() - t0,
                left_size=left_size,
                context_lines=opts.context_lines,
                error=_sanitize_error_text(exc),
            )

        # Reject oversized files BEFORE reading any bytes from disk
        if left_size > opts.max_text_bytes or right_size > opts.max_text_bytes:
            return _empty_file_diff_result(
                exp_left,
                exp_right,
                "oversized",
                time.perf_counter() - t0,
                left_size=left_size,
                right_size=right_size,
                bytes_read=0,
                context_lines=opts.context_lines,
            )

        try:
            l_state, raw_l, l_read = _read_bounded_text_bytes(fh_l, opts.max_text_bytes)
            bytes_read += l_read
            if l_state == "oversized":
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "oversized",
                    time.perf_counter() - t0,
                    left_size=max(left_size, l_read),
                    right_size=right_size,
                    bytes_read=bytes_read,
                    context_lines=opts.context_lines,
                )
            if l_state == "binary":
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "binary",
                    time.perf_counter() - t0,
                    left_size=left_size,
                    right_size=right_size,
                    bytes_read=bytes_read,
                    context_lines=opts.context_lines,
                )

            r_state, raw_r, r_read = _read_bounded_text_bytes(fh_r, opts.max_text_bytes)
            bytes_read += r_read
            if r_state == "oversized":
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "oversized",
                    time.perf_counter() - t0,
                    left_size=len(raw_l),
                    right_size=max(right_size, r_read),
                    bytes_read=bytes_read,
                    context_lines=opts.context_lines,
                )
            if r_state == "binary":
                return _empty_file_diff_result(
                    exp_left,
                    exp_right,
                    "binary",
                    time.perf_counter() - t0,
                    left_size=len(raw_l),
                    right_size=right_size,
                    bytes_read=bytes_read,
                    context_lines=opts.context_lines,
                )
        except OSError as exc:
            return _empty_file_diff_result(
                exp_left,
                exp_right,
                "error",
                time.perf_counter() - t0,
                left_size=left_size,
                right_size=right_size,
                bytes_read=bytes_read,
                context_lines=opts.context_lines,
                error=_sanitize_error_text(exc),
            )
    finally:
        if fh_l is not None:
            try:
                fh_l.close()
            except OSError:
                pass
        if fh_r is not None:
            try:
                fh_r.close()
            except OSError:
                pass

    left_sha256 = hashlib.sha256(raw_l).hexdigest()
    right_sha256 = hashlib.sha256(raw_r).hexdigest()

    left_text, left_encoding = _decode_text_bytes(raw_l)
    right_text, right_encoding = _decode_text_bytes(raw_r)

    left_parts, left_eol, left_has_trailing_nl = _split_lines_strict(left_text)
    right_parts, right_eol, right_has_trailing_nl = _split_lines_strict(right_text)

    left_keys = [_normalize_line_key(body, eol, opts) for body, eol in left_parts]
    right_keys = [_normalize_line_key(body, eol, opts) for body, eol in right_parts]

    blocks = _align_line_keys(left_keys, right_keys)

    diff_lines: list[FileDiffLine] = []
    hunks: list[FileDiffHunk] = []
    added_lines = 0
    deleted_lines = 0
    replaced_lines = 0
    hunk_id = 0

    for block_tag, l1, l2, r1, r2 in blocks:
        if block_tag == "equal":
            for k in range(l2 - l1):
                li = l1 + k
                ri = r1 + k
                diff_lines.append(
                    FileDiffLine(
                        kind="equal",
                        left_lineno=li + 1,
                        right_lineno=ri + 1,
                        left_text=left_parts[li][0],
                        right_text=right_parts[ri][0],
                        hunk_id=0,
                    )
                )
            continue

        hunk_id += 1
        row_start = len(diff_lines)
        left_n = l2 - l1
        right_n = r2 - r1
        paired = min(left_n, right_n)

        for k in range(paired):
            li = l1 + k
            ri = r1 + k
            diff_lines.append(
                FileDiffLine(
                    kind="replace",
                    left_lineno=li + 1,
                    right_lineno=ri + 1,
                    left_text=left_parts[li][0],
                    right_text=right_parts[ri][0],
                    hunk_id=hunk_id,
                )
            )
        replaced_lines += paired

        for k in range(paired, left_n):
            li = l1 + k
            diff_lines.append(
                FileDiffLine(
                    kind="delete",
                    left_lineno=li + 1,
                    right_lineno=None,
                    left_text=left_parts[li][0],
                    right_text="",
                    hunk_id=hunk_id,
                )
            )
        deleted_lines += left_n - paired

        for k in range(paired, right_n):
            ri = r1 + k
            diff_lines.append(
                FileDiffLine(
                    kind="insert",
                    left_lineno=None,
                    right_lineno=ri + 1,
                    left_text="",
                    right_text=right_parts[ri][0],
                    hunk_id=hunk_id,
                )
            )
        added_lines += right_n - paired

        row_end = len(diff_lines)
        hunks.append(
            FileDiffHunk(
                hunk_id=hunk_id,
                row_start=row_start,
                row_end=row_end,
                left_start=l1,
                left_end=l2,
                right_start=r1,
                right_end=r2,
            )
        )

    status = "identical" if not hunks else "ok"
    return FileDiffResult(
        left_path=exp_left,
        right_path=exp_right,
        status=status,
        lines=tuple(diff_lines),
        hunks=tuple(hunks),
        left_line_count=len(left_parts),
        right_line_count=len(right_parts),
        added_lines=added_lines,
        deleted_lines=deleted_lines,
        replaced_lines=replaced_lines,
        left_size=len(raw_l),
        right_size=len(raw_r),
        left_encoding=left_encoding,
        right_encoding=right_encoding,
        left_eol=left_eol,
        right_eol=right_eol,
        elapsed_s=max(0.0, time.perf_counter() - t0),
        error=None,
        bytes_read=bytes_read,
        context_lines=opts.context_lines,
        left_has_trailing_newline=left_has_trailing_nl,
        right_has_trailing_newline=right_has_trailing_nl,
        left_sha256=left_sha256,
        right_sha256=right_sha256,
    )


def compute_intraline_spans(
    left_text: str,
    right_text: str,
    *,
    max_chars: int = DEFAULT_MAX_INTRALINE_CHARS,
) -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:
    """Compute bounded non-overlapping intra-line character highlight spans lazily."""
    if not isinstance(left_text, str) or not isinstance(right_text, str):
        return ((), ())
    if not _is_strict_int(max_chars) or not (1 <= max_chars <= MAX_INTRALINE_CHARS_CAP):
        return ((), ())
    if left_text == right_text:
        return ((), ())

    len_l = len(left_text)
    len_r = len(right_text)
    if len_l > max_chars or len_r > max_chars:
        return ((), ())

    # Trim common prefix and suffix in O(L)
    min_len = min(len_l, len_r)
    prefix = 0
    while prefix < min_len and left_text[prefix] == right_text[prefix]:
        prefix += 1

    suffix = 0
    max_suf = min(len_l - prefix, len_r - prefix)
    while (
        suffix < max_suf
        and left_text[len_l - 1 - suffix] == right_text[len_r - 1 - suffix]
    ):
        suffix += 1

    mid_l_end = len_l - suffix
    mid_r_end = len_r - suffix
    mid_l = left_text[prefix:mid_l_end]
    mid_r = right_text[prefix:mid_r_end]

    if not mid_l and not mid_r:
        return ((), ())
    if not mid_l:
        return ((), ((prefix, mid_r_end),))
    if not mid_r:
        return (((prefix, mid_l_end),), ())

    if len(mid_l) * len(mid_r) > MAX_INTRALINE_AREA:
        return (((prefix, mid_l_end),), ((prefix, mid_r_end),))

    matcher = difflib.SequenceMatcher(None, mid_l, mid_r, autojunk=False)
    left_spans: list[tuple[int, int]] = []
    right_spans: list[tuple[int, int]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if i1 < i2:
            s = prefix + i1
            e = prefix + i2
            if left_spans and left_spans[-1][1] == s:
                left_spans[-1] = (left_spans[-1][0], e)
            else:
                left_spans.append((s, e))
        if j1 < j2:
            s = prefix + j1
            e = prefix + j2
            if right_spans and right_spans[-1][1] == s:
                right_spans[-1] = (right_spans[-1][0], e)
            else:
                right_spans.append((s, e))

    return (tuple(left_spans), tuple(right_spans))


def _extract_basename(raw_path: str, fallback: str) -> str:
    cleaned = raw_path.replace("\r", "").replace("\n", "").replace("\x00", "")
    parts = [seg for seg in re.split(r"[/\\]+", cleaned) if seg]
    return parts[-1] if parts else fallback


def _format_git_header_label(label: str, fallback: str) -> str:
    """Sanitize CR/LF/NUL and git C-quote header paths with special chars."""
    cleaned = label.replace("\r", "").replace("\n", "").replace("\x00", "")
    if not cleaned:
        cleaned = fallback
    if cleaned == "/dev/null":
        return "/dev/null"
    needs_quote = any(
        ch in ('\t', '"', "\\") or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned
    )
    if not needs_quote:
        return cleaned
    out: list[str] = ['"']
    for ch in cleaned:
        mapped = _GIT_QUOTE_MAP.get(ch)
        if mapped is not None:
            out.append(mapped)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\{ord(ch):03o}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def format_unified_diff(
    result: FileDiffResult,
    *,
    context_lines: int | None = None,
    left_label: str | None = None,
    right_label: str | None = None,
) -> tuple[str, ...]:
    """Format git-apply-compatible unified diff lines with merged context windows."""
    if not isinstance(result, FileDiffResult):
        return ()
    if result.status != "ok" or not result.hunks:
        return ()

    ctx = result.context_lines if context_lines is None else context_lines
    if not _is_strict_int(ctx) or not (0 <= ctx <= MAX_UNIFIED_CONTEXT):
        return ()

    if left_label is None:
        raw_l_label = f"a/{_extract_basename(result.left_path, 'left')}"
    else:
        raw_l_label = str(left_label)

    if right_label is None:
        raw_r_label = f"b/{_extract_basename(result.right_path, 'right')}"
    else:
        raw_r_label = str(right_label)

    hdr_left = _format_git_header_label(raw_l_label, "a/left")
    hdr_right = _format_git_header_label(raw_r_label, "b/right")

    # Group adjacent hunks whose context windows overlap or touch
    groups: list[list[FileDiffHunk]] = []
    for hunk in result.hunks:
        if not groups:
            groups.append([hunk])
        else:
            prev = groups[-1][-1]
            if hunk.row_start - prev.row_end <= 2 * ctx:
                groups[-1].append(hunk)
            else:
                groups.append([hunk])

    left_last = result.left_line_count
    right_last = result.right_line_count
    left_no_nl = (not result.left_has_trailing_newline) and (left_last > 0)
    right_no_nl = (not result.right_has_trailing_newline) and (right_last > 0)
    total_rows = len(result.lines)

    out: list[str] = [f"--- {hdr_left}", f"+++ {hdr_right}"]

    for grp in groups:
        first_hunk = grp[0]
        last_hunk = grp[-1]
        win_start = max(0, first_hunk.row_start - ctx)
        win_end = min(total_rows, last_hunk.row_end + ctx)
        win_rows = result.lines[win_start:win_end]

        l_count = 0
        r_count = 0
        l_first: int | None = None
        r_first: int | None = None
        for row in win_rows:
            if row.left_lineno is not None:
                if l_first is None:
                    l_first = row.left_lineno
                l_count += 1
            if row.right_lineno is not None:
                if r_first is None:
                    r_first = row.right_lineno
                r_count += 1

        l_start = l_first if (l_count > 0 and l_first is not None) else first_hunk.left_start
        r_start = r_first if (r_count > 0 and r_first is not None) else first_hunk.right_start

        out.append(f"@@ -{l_start},{l_count} +{r_start},{r_count} @@")

        # Emit equal context lines and grouped (- before +) change runs
        idx = 0
        n_win = len(win_rows)
        while idx < n_win:
            row = win_rows[idx]
            if row.kind == "equal":
                is_l_eof_no_nl = left_no_nl and row.left_lineno == left_last
                is_r_eof_no_nl = right_no_nl and row.right_lineno == right_last
                if is_l_eof_no_nl and is_r_eof_no_nl:
                    out.append(f" {row.left_text}")
                    out.append("\\ No newline at end of file")
                elif is_l_eof_no_nl != is_r_eof_no_nl:
                    # Handle trailing-newline-only mismatch when ignore_eol=True
                    out.append(f"-{row.left_text}")
                    if is_l_eof_no_nl:
                        out.append("\\ No newline at end of file")
                    out.append(f"+{row.right_text}")
                    if is_r_eof_no_nl:
                        out.append("\\ No newline at end of file")
                else:
                    out.append(f" {row.left_text}")
                idx += 1
                continue

            del_rows: list[FileDiffLine] = []
            add_rows: list[FileDiffLine] = []
            while idx < n_win and win_rows[idx].kind != "equal":
                cur = win_rows[idx]
                if cur.left_lineno is not None:
                    del_rows.append(cur)
                if cur.right_lineno is not None:
                    add_rows.append(cur)
                idx += 1

            for d_row in del_rows:
                out.append(f"-{d_row.left_text}")
                if left_no_nl and d_row.left_lineno == left_last:
                    out.append("\\ No newline at end of file")

            for a_row in add_rows:
                out.append(f"+{a_row.right_text}")
                if right_no_nl and a_row.right_lineno == right_last:
                    out.append("\\ No newline at end of file")

    return tuple(out)


def step_hunk_index(
    hunks: Sequence[FileDiffHunk],
    current_row: int,
    direction: str = "next",
    *,
    wrap: bool = True,
) -> int | None:
    """Return the next or previous hunk start row relative to current_row."""
    if not _is_strict_int(current_row):
        return None
    if not isinstance(direction, str) or direction not in VALID_STEP_DIRECTIONS:
        return None
    if not hunks:
        return None

    starts = sorted(h.row_start for h in hunks)
    if direction == "next":
        pos = bisect.bisect_right(starts, current_row)
        if pos < len(starts):
            return starts[pos]
        return starts[0] if wrap else None

    pos = bisect.bisect_left(starts, current_row) - 1
    if pos >= 0:
        return starts[pos]
    return starts[-1] if wrap else None


def compare_binary_window(
    left_path: str | Path,
    right_path: str | Path,
    *,
    offset: int = 0,
    window_bytes: int = DEFAULT_HEX_WINDOW_BYTES,
    follow_symlinks: bool = False,
) -> HexDiffResult:
    """Compare a bounded aligned byte window from two files as 16-byte hex rows."""
    raw_left = _safe_path_str(left_path)
    raw_right = _safe_path_str(right_path)

    if not _is_strict_int(offset) or offset < 0:
        return HexDiffResult(
            left_path=raw_left,
            right_path=raw_right,
            status="error",
            offset=0,
            window_bytes=0,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error=_sanitize_error_text(f"Invalid offset: {offset!r}; expected integer >= 0"),
        )

    aligned_offset = (offset // HEX_ROW_BYTES) * HEX_ROW_BYTES

    if not _is_strict_int(window_bytes) or not (1 <= window_bytes <= MAX_HEX_WINDOW_BYTES):
        return HexDiffResult(
            left_path=raw_left,
            right_path=raw_right,
            status="error",
            offset=aligned_offset,
            window_bytes=0,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error=_sanitize_error_text(
                f"Invalid window_bytes: {window_bytes!r}; "
                f"expected integer in 1..{MAX_HEX_WINDOW_BYTES}"
            ),
        )

    if not isinstance(follow_symlinks, bool):
        return HexDiffResult(
            left_path=raw_left,
            right_path=raw_right,
            status="error",
            offset=aligned_offset,
            window_bytes=window_bytes,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error="Invalid follow_symlinks: expected bool",
        )

    exp_left, left_err = _expand_file_path(left_path)
    if left_err is not None or exp_left is None:
        return HexDiffResult(
            left_path=raw_left,
            right_path=raw_right,
            status="error",
            offset=aligned_offset,
            window_bytes=window_bytes,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error=left_err or "Invalid left path",
        )

    exp_right, right_err = _expand_file_path(right_path)
    if right_err is not None or exp_right is None:
        return HexDiffResult(
            left_path=exp_left,
            right_path=raw_right,
            status="error",
            offset=aligned_offset,
            window_bytes=window_bytes,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error=right_err or "Invalid right path",
        )

    fh_l: BinaryIO | None = None
    fh_r: BinaryIO | None = None
    try:
        fh_l, st_l = _open_regular_file(exp_left, follow_symlinks=follow_symlinks)
        fh_r, st_r = _open_regular_file(exp_right, follow_symlinks=follow_symlinks)
        left_total_size = int(st_l.st_size)
        right_total_size = int(st_r.st_size)

        if aligned_offset < left_total_size:
            fh_l.seek(aligned_offset)
            left_buf = _read_exact(fh_l, window_bytes)
        else:
            left_buf = b""

        if aligned_offset < right_total_size:
            fh_r.seek(aligned_offset)
            right_buf = _read_exact(fh_r, window_bytes)
        else:
            right_buf = b""
    except OSError as exc:
        if exc.errno in _SYMLINK_ERRNOS:
            return HexDiffResult(
                left_path=exp_left,
                right_path=exp_right,
                status="link",
                offset=aligned_offset,
                window_bytes=window_bytes,
                left_total_size=0,
                right_total_size=0,
                bytes_read=0,
                changed_bytes=0,
                rows=(),
                error=None,
            )
        return HexDiffResult(
            left_path=exp_left,
            right_path=exp_right,
            status="error",
            offset=aligned_offset,
            window_bytes=window_bytes,
            left_total_size=0,
            right_total_size=0,
            bytes_read=0,
            changed_bytes=0,
            rows=(),
            error=_sanitize_error_text(exc),
        )
    finally:
        if fh_l is not None:
            try:
                fh_l.close()
            except OSError:
                pass
        if fh_r is not None:
            try:
                fh_r.close()
            except OSError:
                pass

    bytes_read = len(left_buf) + len(right_buf)
    max_buf = max(len(left_buf), len(right_buf))
    rows: list[HexDiffRow] = []
    changed_bytes = 0

    for pos in range(0, max_buf, HEX_ROW_BYTES):
        lb = left_buf[pos : pos + HEX_ROW_BYTES]
        rb = right_buf[pos : pos + HEX_ROW_BYTES]
        len_lb = len(lb)
        len_rb = len(rb)
        row_len = max(len_lb, len_rb)
        mask = tuple(
            (i >= len_lb or i >= len_rb or lb[i] != rb[i]) for i in range(row_len)
        )
        changed_bytes += sum(mask)
        rows.append(
            HexDiffRow(
                offset=aligned_offset + pos,
                left_bytes=lb,
                right_bytes=rb,
                diff_mask=mask,
                left_ascii=lb.translate(_ASCII_TRANS).decode("ascii"),
                right_ascii=rb.translate(_ASCII_TRANS).decode("ascii"),
            )
        )

    status = "ok" if changed_bytes > 0 else "identical_window"
    return HexDiffResult(
        left_path=exp_left,
        right_path=exp_right,
        status=status,
        offset=aligned_offset,
        window_bytes=window_bytes,
        left_total_size=left_total_size,
        right_total_size=right_total_size,
        bytes_read=bytes_read,
        changed_bytes=changed_bytes,
        rows=tuple(rows),
        error=None,
    )


def find_next_binary_diff_offset(
    left_path: str | Path,
    right_path: str | Path,
    *,
    start_offset: int = 0,
    direction: str = "next",
    chunk_bytes: int = DEFAULT_BINARY_SCAN_CHUNK,
    follow_symlinks: bool = False,
    cancel_event: threading.Event | None = None,
) -> int | None:
    """Scan sequentially for next (inclusive) or prev (exclusive) differing offset."""
    if not _is_strict_int(start_offset) or start_offset < 0:
        return None
    if not isinstance(direction, str) or direction not in VALID_STEP_DIRECTIONS:
        return None
    if not _is_strict_int(chunk_bytes) or not (1 <= chunk_bytes <= MAX_HEX_WINDOW_BYTES):
        return None
    if not isinstance(follow_symlinks, bool):
        return None
    if cancel_event is not None and cancel_event.is_set():
        return None

    exp_left, left_err = _expand_file_path(left_path)
    if left_err is not None or exp_left is None:
        return None
    exp_right, right_err = _expand_file_path(right_path)
    if right_err is not None or exp_right is None:
        return None

    fh_l: BinaryIO | None = None
    fh_r: BinaryIO | None = None
    try:
        fh_l, st_l = _open_regular_file(exp_left, follow_symlinks=follow_symlinks)
        fh_r, st_r = _open_regular_file(exp_right, follow_symlinks=follow_symlinks)
        left_size = int(st_l.st_size)
        right_size = int(st_r.st_size)
        min_size = min(left_size, right_size)
        max_size = max(left_size, right_size)

        if direction == "next":
            if start_offset >= max_size:
                return None
            if start_offset >= min_size:
                if cancel_event is not None and cancel_event.is_set():
                    return None
                return (start_offset // HEX_ROW_BYTES) * HEX_ROW_BYTES

            fh_l.seek(start_offset)
            fh_r.seek(start_offset)
            pos = start_offset
            while pos < min_size:
                if cancel_event is not None and cancel_event.is_set():
                    return None
                to_read = min(chunk_bytes, min_size - pos)
                bl = _read_exact(fh_l, to_read)
                br = _read_exact(fh_r, to_read)
                if bl != br:
                    common = min(len(bl), len(br))
                    for i in range(common):
                        if bl[i] != br[i]:
                            return ((pos + i) // HEX_ROW_BYTES) * HEX_ROW_BYTES
                    return ((pos + common) // HEX_ROW_BYTES) * HEX_ROW_BYTES
                if not bl:
                    break
                pos += len(bl)

            if min_size < max_size:
                if cancel_event is not None and cancel_event.is_set():
                    return None
                return (min_size // HEX_ROW_BYTES) * HEX_ROW_BYTES
            return None

        # direction == "prev": strictly exclusive [0, min(start_offset, max_size))
        limit = min(start_offset, max_size)
        if limit <= 0:
            return None
        if limit > min_size:
            if cancel_event is not None and cancel_event.is_set():
                return None
            return ((limit - 1) // HEX_ROW_BYTES) * HEX_ROW_BYTES

        end = limit
        while end > 0:
            if cancel_event is not None and cancel_event.is_set():
                return None
            start = max(0, end - chunk_bytes)
            to_read = end - start
            fh_l.seek(start)
            fh_r.seek(start)
            bl = _read_exact(fh_l, to_read)
            br = _read_exact(fh_r, to_read)
            if bl != br:
                if len(bl) != len(br):
                    return ((start + max(len(bl), len(br)) - 1) // HEX_ROW_BYTES) * HEX_ROW_BYTES
                for i in range(len(bl) - 1, -1, -1):
                    if bl[i] != br[i]:
                        return ((start + i) // HEX_ROW_BYTES) * HEX_ROW_BYTES
            end = start
        return None
    except OSError:
        return None
    finally:
        if fh_l is not None:
            try:
                fh_l.close()
            except OSError:
                pass
        if fh_r is not None:
            try:
                fh_r.close()
            except OSError:
                pass


def _resolve_dominant_eol(
    dst_parts: Sequence[tuple[str, str]],
    dst_eol: str,
    source_eol: str,
) -> tuple[str, str]:
    """Resolve destination dominant EOL label ('LF'|'CRLF') and string ('\\n'|'\\r\\n')."""
    if dst_eol == "CRLF":
        return ("CRLF", "\r\n")
    if dst_eol == "LF":
        return ("LF", "\n")
    if dst_eol == "MIXED":
        crlf_n = sum(1 for _, e in dst_parts if e == "\r\n")
        lf_n = sum(1 for _, e in dst_parts if e == "\n")
        if crlf_n > lf_n:
            return ("CRLF", "\r\n")
        return ("LF", "\n")
    if dst_eol == "NONE":
        if source_eol == "CRLF":
            return ("CRLF", "\r\n")
        return ("LF", "\n")
    return ("LF", "\n")


def apply_hunk_copy(
    diff_result: FileDiffResult,
    hunk_id: int,
    direction: str,
) -> HunkCopyResult:
    """Atomically splice one indexed hunk into destination preserving integrity and EOL."""
    dir_label = direction if isinstance(direction, str) else ""
    safe_hid = hunk_id if _is_strict_int(hunk_id) else 0

    if not isinstance(diff_result, FileDiffResult):
        return HunkCopyResult(
            ok=False,
            direction=dir_label,
            hunk_id=safe_hid,
            target_path="",
            bytes_written=0,
            preserved_eol="LF",
            error="Invalid diff_result: expected FileDiffResult",
        )

    if not isinstance(direction, str) or direction not in VALID_HUNK_DIRECTIONS:
        return HunkCopyResult(
            ok=False,
            direction=dir_label,
            hunk_id=safe_hid,
            target_path="",
            bytes_written=0,
            preserved_eol="LF",
            error=_sanitize_error_text(
                f"Invalid direction: {direction!r}; expected one of {sorted(VALID_HUNK_DIRECTIONS)}"
            ),
        )

    dst_raw = (
        diff_result.right_path if direction == "left_to_right" else diff_result.left_path
    )

    if diff_result.status != "ok":
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=safe_hid,
            target_path=_safe_path_str(dst_raw),
            bytes_written=0,
            preserved_eol="LF",
            error=_sanitize_error_text(
                f"Cannot apply hunk copy when diff status is {diff_result.status!r}"
            ),
        )

    if not _is_strict_int(hunk_id) or hunk_id < 1 or hunk_id > len(diff_result.hunks):
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=safe_hid,
            target_path=_safe_path_str(dst_raw),
            bytes_written=0,
            preserved_eol="LF",
            error=_sanitize_error_text(
                f"Invalid hunk_id: {hunk_id!r}; expected integer in 1..{len(diff_result.hunks)}"
            ),
        )

    target_hunk: FileDiffHunk | None = None
    if diff_result.hunks[hunk_id - 1].hunk_id == hunk_id:
        target_hunk = diff_result.hunks[hunk_id - 1]
    else:
        for candidate in diff_result.hunks:
            if candidate.hunk_id == hunk_id:
                target_hunk = candidate
                break
    if target_hunk is None:
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=_safe_path_str(dst_raw),
            bytes_written=0,
            preserved_eol="LF",
            error=f"Hunk {hunk_id} not found",
        )

    if not (0 <= target_hunk.row_start <= target_hunk.row_end <= len(diff_result.lines)):
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=_safe_path_str(dst_raw),
            bytes_written=0,
            preserved_eol="LF",
            error="Hunk row bounds out of range for diff lines",
        )

    exp_dst, dst_err = _expand_file_path(dst_raw)
    if dst_err is not None or exp_dst is None:
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=_safe_path_str(dst_raw),
            bytes_written=0,
            preserved_eol="LF",
            error=dst_err or "Invalid destination path",
        )

    abs_dst = os.path.abspath(exp_dst)
    fh_dst: BinaryIO | None = None
    try:
        fh_dst, st_dst = _open_regular_file(abs_dst, follow_symlinks=False)
        dst_mode = stat.S_IMODE(st_dst.st_mode)
        if int(st_dst.st_size) > MAX_TEXT_BYTES_CAP:
            return HunkCopyResult(
                ok=False,
                direction=direction,
                hunk_id=hunk_id,
                target_path=abs_dst,
                bytes_written=0,
                preserved_eol="LF",
                error="Destination file exceeds maximum text size cap",
            )
        raw_dst = _read_exact(fh_dst, MAX_TEXT_BYTES_CAP + 1)
    except OSError as exc:
        msg = (
            "Refused symbolic link destination"
            if exc.errno in _SYMLINK_ERRNOS
            else _sanitize_error_text(exc)
        )
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=abs_dst,
            bytes_written=0,
            preserved_eol="LF",
            error=msg,
        )
    finally:
        if fh_dst is not None:
            try:
                fh_dst.close()
            except OSError:
                pass

    if len(raw_dst) > MAX_TEXT_BYTES_CAP:
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=abs_dst,
            bytes_written=0,
            preserved_eol="LF",
            error="Destination file grew past maximum text size cap",
        )

    if b"\x00" in raw_dst:
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=abs_dst,
            bytes_written=0,
            preserved_eol="LF",
            error="Destination file contains NUL bytes (binary)",
        )

    if direction == "left_to_right":
        expected_sha256 = diff_result.right_sha256
        source_eol = diff_result.left_eol
        src_has_trailing_nl = diff_result.left_has_trailing_newline
        dest_start = target_hunk.right_start
        dest_end = target_hunk.right_end
        hunk_rows = diff_result.lines[target_hunk.row_start : target_hunk.row_end]
        src_lines = [r.left_text for r in hunk_rows if r.left_lineno is not None]
        expected_dest_bodies = [
            r.right_text for r in diff_result.lines if r.right_lineno is not None
        ]
    else:
        expected_sha256 = diff_result.left_sha256
        source_eol = diff_result.right_eol
        src_has_trailing_nl = diff_result.right_has_trailing_newline
        dest_start = target_hunk.left_start
        dest_end = target_hunk.left_end
        hunk_rows = diff_result.lines[target_hunk.row_start : target_hunk.row_end]
        src_lines = [r.right_text for r in hunk_rows if r.right_lineno is not None]
        expected_dest_bodies = [
            r.left_text for r in diff_result.lines if r.left_lineno is not None
        ]

    dst_text, dst_encoding = _decode_text_bytes(raw_dst)
    dst_parts, dst_eol_detected, _ = _split_lines_strict(dst_text)
    preserved_eol, splice_eol = _resolve_dominant_eol(
        dst_parts, dst_eol_detected, source_eol
    )

    if expected_sha256:
        actual_sha256 = hashlib.sha256(raw_dst).hexdigest()
        if actual_sha256 != expected_sha256:
            return HunkCopyResult(
                ok=False,
                direction=direction,
                hunk_id=hunk_id,
                target_path=abs_dst,
                bytes_written=0,
                preserved_eol=preserved_eol,
                error="Destination file modified externally since diff (stale SHA-256)",
            )
    else:
        actual_bodies = [body for body, _ in dst_parts]
        if actual_bodies != expected_dest_bodies:
            return HunkCopyResult(
                ok=False,
                direction=direction,
                hunk_id=hunk_id,
                target_path=abs_dst,
                bytes_written=0,
                preserved_eol=preserved_eol,
                error="Destination file modified externally since diff (stale content)",
            )

    if not (0 <= dest_start <= dest_end <= len(dst_parts)):
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=abs_dst,
            bytes_written=0,
            preserved_eol=preserved_eol,
            error="Hunk line bounds out of range for destination file",
        )

    prefix_parts = list(dst_parts[:dest_start])
    suffix_parts = list(dst_parts[dest_end:])

    if not src_lines:
        new_parts = prefix_parts + suffix_parts
    elif suffix_parts:
        spliced = [(line, splice_eol) for line in src_lines]
        new_parts = prefix_parts + spliced + suffix_parts
    else:
        if prefix_parts and prefix_parts[-1][1] == "":
            prefix_parts[-1] = (prefix_parts[-1][0], splice_eol)
        last_eol = splice_eol if src_has_trailing_nl else ""
        spliced = [
            (line, splice_eol if idx < len(src_lines) - 1 else last_eol)
            for idx, line in enumerate(src_lines)
        ]
        new_parts = prefix_parts + spliced

    if not new_parts:
        out_bytes = b""
    else:
        new_text = "".join(body + eol for body, eol in new_parts)
        try:
            out_bytes = new_text.encode(dst_encoding)
        except UnicodeEncodeError as exc:
            return HunkCopyResult(
                ok=False,
                direction=direction,
                hunk_id=hunk_id,
                target_path=abs_dst,
                bytes_written=0,
                preserved_eol=preserved_eol,
                error=_sanitize_error_text(exc),
            )

    parent_dir = os.path.dirname(abs_dst)
    native_parent = to_native_path(parent_dir)
    native_dst = to_native_path(abs_dst)

    tmp_fd: int | None = None
    tmp_path: str | None = None
    try:
        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".folio_hunk_",
            suffix=".tmp",
            dir=native_parent,
        )
        view = memoryview(out_bytes)
        written = 0
        while written < len(view):
            n = os.write(tmp_fd, view[written:])
            if n <= 0:
                raise OSError(errno.EIO, "Short write to temporary file")
            written += n

        if os.name != "nt":
            try:
                os.chmod(tmp_fd, dst_mode)
            except OSError:
                pass

        os.close(tmp_fd)
        tmp_fd = None

        pre_st = os.lstat(native_dst)
        if stat.S_ISLNK(pre_st.st_mode) or _is_reparse_point(pre_st):
            raise OSError(errno.ELOOP, "Refused symbolic link destination")
        if not stat.S_ISREG(pre_st.st_mode):
            raise _NonRegularFileError("Destination is no longer a regular file")

        os.replace(tmp_path, native_dst)
        tmp_path = None
    except OSError as exc:
        msg = (
            "Refused symbolic link destination"
            if exc.errno in _SYMLINK_ERRNOS
            else _sanitize_error_text(exc)
        )
        return HunkCopyResult(
            ok=False,
            direction=direction,
            hunk_id=hunk_id,
            target_path=abs_dst,
            bytes_written=0,
            preserved_eol=preserved_eol,
            error=msg,
        )
    finally:
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    return HunkCopyResult(
        ok=True,
        direction=direction,
        hunk_id=hunk_id,
        target_path=abs_dst,
        bytes_written=len(out_bytes),
        preserved_eol=preserved_eol,
        error=None,
    )
