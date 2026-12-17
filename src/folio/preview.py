"""Bounded, streaming read-only file previewer (text head/tail + binary hex/strings)."""
from __future__ import annotations

import math
import os
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from folio.fs_safe import (
    is_denied_error,
    is_link_reparse_stat,
    is_unhydrated_cloud_stat,
    is_valid_path_input,
    strip_local_extended_prefix,
)
from folio.models import fmt_bytes
from folio.scanner import native_path

CLOUD_ONLY_PREVIEW_NOTE = "Cloud-only file (OneDrive/SharePoint) · press e to open"

HEAD_BYTES = 16 * 1024
BIG_HEAD_BYTES = 32 * 1024
TAIL_BYTES = 8 * 1024
HEX_BYTES = 128
BIG_HEX_BYTES = 256
MAX_HEAD_LINES = 10
BIG_MAX_HEAD_LINES = 32
MAX_TAIL_LINES = 6
BIG_MAX_TAIL_LINES = 8
MAX_LINE_LEN = 120
BIG_MAX_LINE_LEN = 160
BIG_MAX_STRINGS = 12
BIG_MAX_ZIP_LINES = 24
_PRINTABLE_ASCII_RE = re.compile(rb"[ -~]{4,40}")


@dataclass(frozen=True, slots=True)
class ByteProfile:
    """Zero-extra-I/O byte-class & Shannon entropy summary of a binary sample."""

    sample_bytes: int
    printable_pct: float
    nul_pct: float
    high_pct: float
    entropy: float
    verdict: str  # "ZERO/PAD" | "PACKED/ENC" | "TEXT-LIKE" | "STRUCTURED" | "BINARY"


def compute_byte_profile(sample: bytes) -> ByteProfile | None:
    """Compute printable/NUL/binary composition and Shannon entropy (0..8 bits/byte)."""
    n = len(sample)
    if n == 0:
        return None
    counts = Counter(sample)
    nul_n = counts.get(0, 0)
    printable_n = sum(
        c for b, c in counts.items() if (32 <= b < 127) or b in (9, 10, 13)
    )
    high_n = max(0, n - nul_n - printable_n)

    entropy = 0.0
    for c in counts.values():
        p = c / n
        entropy -= p * math.log2(p)
    entropy = max(0.0, min(8.0, round(entropy, 2)))

    printable_pct = round(printable_n / n * 100.0, 1)
    nul_pct = round(nul_n / n * 100.0, 1)
    high_pct = round(high_n / n * 100.0, 1)

    if nul_pct >= 60.0:
        verdict = "ZERO/PAD"
    elif entropy >= 7.2:
        verdict = "PACKED/ENC"
    elif printable_pct >= 70.0:
        verdict = "TEXT-LIKE"
    elif entropy < 4.5:
        verdict = "STRUCTURED"
    else:
        verdict = "BINARY"

    return ByteProfile(
        sample_bytes=n,
        printable_pct=printable_pct,
        nul_pct=nul_pct,
        high_pct=high_pct,
        entropy=entropy,
        verdict=verdict,
    )


@dataclass(frozen=True, slots=True)
class FilePreview:
    kind: str  # "text" | "binary" | "empty" | "cloud" | "encrypted" | "link" | "error"
    encoding: str
    head_lines: tuple[str, ...] = ()
    tail_lines: tuple[str, ...] = ()
    hex_lines: tuple[str, ...] = ()
    strings: tuple[str, ...] = ()
    note: str = ""
    truncated: bool = False
    byte_profile: ByteProfile | None = None


def _is_binary_sample(sample: bytes) -> bool:
    if not sample:
        return False
    if b"\x00" in sample:
        return True
    non_text = sum(1 for b in sample if b < 9 or (13 < b < 32) or b == 127)
    return (non_text / len(sample)) > 0.25


def _format_hex_lines(data: bytes, base_offset: int = 0, width: int = 8) -> tuple[str, ...]:
    lines: list[str] = []
    step = max(8, width)
    for off in range(0, len(data), step):
        chunk = data[off : off + step]
        if step == 16:
            left = " ".join(f"{b:02X}" for b in chunk[:8]).ljust(23)
            right = " ".join(f"{b:02X}" for b in chunk[8:16]).ljust(23)
            hex_part = f"{left}  {right}"
        else:
            hex_part = " ".join(f"{b:02X}" for b in chunk).ljust(step * 3 - 1)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{base_offset + off:06X}  {hex_part}  {ascii_part}")
    return tuple(lines)


def _extract_strings(sample: bytes, limit: int = 6) -> tuple[str, ...]:
    found: list[str] = []
    seen: set[str] = set()
    for match in _PRINTABLE_ASCII_RE.finditer(sample):
        word = match.group(0).decode("ascii", errors="ignore").strip()
        if len(word) >= 4 and word not in seen:
            seen.add(word)
            found.append(word)
            if len(found) >= limit:
                break
    return tuple(found)


def _decode_text(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "CP1252 (fallback)"


def _clean_lines(text: str, max_line_len: int = MAX_LINE_LEN) -> list[str]:
    cleaned: list[str] = []
    for line in text.splitlines():
        safe = line.replace("\t", "  ")
        cleaned.append(safe[:max_line_len])
    return cleaned


def _read_zip_preview(
    source: str | BinaryIO,
    archive_size: int,
    *,
    max_lines: int = MAX_HEAD_LINES,
    max_line_len: int = MAX_LINE_LEN,
) -> FilePreview:
    """Summarize a .zip archive manifest safely without extracting anything."""
    try:
        if isinstance(source, (str, os.PathLike)):
            zip_target = native_path(str(source))
            try:
                with zipfile.ZipFile(zip_target, "r") as zf:
                    infos = [i for i in zf.infolist() if not i.is_dir()]
            except OSError as exc:
                if is_denied_error(exc):
                    raise
                plain = strip_local_extended_prefix(zip_target)
                if not plain:
                    raise
                with zipfile.ZipFile(plain, "r") as zf:
                    infos = [i for i in zf.infolist() if not i.is_dir()]
        else:
            with zipfile.ZipFile(source, "r") as zf:
                infos = [i for i in zf.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile) as exc:
        return FilePreview(kind="error", encoding="ZIP", note=f"Unreadable ZIP archive: {exc}")

    if not infos:
        return FilePreview(
            kind="text",
            encoding="ZIP",
            head_lines=("(empty ZIP archive · 0 files)",),
            note=f"ZIP archive · 0 files · {fmt_bytes(archive_size)} · z Extract",
        )

    total_uncomp = sum(i.file_size for i in infos)
    enc_count = sum(1 for i in infos if i.flag_bits & 0x1)
    lines: list[str] = []
    for info in infos[:max_lines]:
        tag = "[ENC] " if (info.flag_bits & 0x1) else ""
        sz = fmt_bytes(info.file_size)
        name = info.filename[: max(12, max_line_len - 16)]
        lines.append(f"{sz:>9}  {tag}{name}")

    tail: list[str] = []
    extra = len(infos) - max_lines
    if extra > 0:
        tail.append(f"  ·  +{extra:,} more file(s) inside archive")
    if enc_count:
        tail.append(f"  !  {enc_count:,} encrypted member(s) (password required)")

    ratio = int(round((1.0 - (archive_size / total_uncomp)) * 100)) if total_uncomp > 0 else 0
    note = (
        f"ZIP · {len(infos):,} file(s) · {fmt_bytes(archive_size)} -> "
        f"{fmt_bytes(total_uncomp)} ({ratio}% saved) · z Extract"
    )
    return FilePreview(
        kind="text",
        encoding="ZIP",
        head_lines=tuple(lines),
        tail_lines=tuple(tail),
        note=note,
        truncated=extra > 0,
    )


def read_file_preview(
    path: str | Path,
    *,
    is_link: bool = False,
    max_head_lines: int = MAX_HEAD_LINES,
    max_tail_lines: int = MAX_TAIL_LINES,
    hex_bytes: int = HEX_BYTES,
    hex_width: int = 8,
    max_strings: int = 6,
    max_zip_lines: int = MAX_HEAD_LINES,
    max_line_len: int = MAX_LINE_LEN,
) -> FilePreview:
    """Read a bounded head/tail or binary hex preview without loading full files into RAM."""
    if is_link:
        return FilePreview(kind="link", encoding="—", note="Symbolic link / reparse point · not followed")

    if not is_valid_path_input(path):
        return FilePreview(kind="error", encoding="—", note="Unavailable: invalid file path")

    raw_path = str(path)
    native = native_path(raw_path)
    open_target = native
    try:
        st = os.lstat(native)
    except ValueError as exc:
        return FilePreview(kind="error", encoding="—", note=f"Unavailable: {exc}")
    except OSError as exc:
        if is_denied_error(exc):
            return FilePreview(kind="error", encoding="—", note=f"Access denied: {exc}")
        plain = strip_local_extended_prefix(native)
        if not plain:
            return FilePreview(kind="error", encoding="—", note=f"Unavailable: {exc}")
        try:
            st = os.lstat(plain)
            open_target = plain
        except ValueError as retry_exc:
            return FilePreview(kind="error", encoding="—", note=f"Unavailable: {retry_exc}")
        except OSError as retry_exc:
            if is_denied_error(retry_exc):
                return FilePreview(kind="error", encoding="—", note=f"Access denied: {retry_exc}")
            return FilePreview(kind="error", encoding="—", note=f"Unavailable: {retry_exc}")

    if is_link_reparse_stat(st):
        return FilePreview(kind="link", encoding="—", note="Symbolic link / reparse point · not followed")

    if is_unhydrated_cloud_stat(st):
        return FilePreview(kind="cloud", encoding="Cloud", note=CLOUD_ONLY_PREVIEW_NOTE)

    size = st.st_size
    if size == 0:
        return FilePreview(kind="empty", encoding="UTF-8", note="Empty file (0 bytes)")

    read_head_bytes = BIG_HEAD_BYTES if max_head_lines > MAX_HEAD_LINES else HEAD_BYTES

    def _open_preview_handle(target: str) -> BinaryIO:
        try:
            return open(target, "rb")
        except OSError as exc:
            if is_denied_error(exc) or target != native:
                raise
            plain = strip_local_extended_prefix(native)
            if not plain:
                raise
            return open(plain, "rb")

    try:
        with _open_preview_handle(open_target) as fh:
            head_raw = fh.read(read_head_bytes)
            tail_raw = b""
            truncated = size > read_head_bytes
            if truncated:
                seek_pos = max(0, size - TAIL_BYTES)
                fh.seek(seek_pos)
                tail_raw = fh.read(TAIL_BYTES)

            # Honest encrypted PDF check
            if head_raw.startswith(b"%PDF-") and (b"/Encrypt" in head_raw or b"/Encrypt" in tail_raw):
                return FilePreview(
                    kind="encrypted",
                    encoding="PDF",
                    note="Encrypted PDF · password required (content not decoded)",
                )

            # ZIP archive manifest preview (reuses open handle; zero second path open)
            if Path(raw_path).suffix.lower() == ".zip" and (
                head_raw.startswith(b"PK\x03\x04") or head_raw.startswith(b"PK\x05\x06")
            ):
                fh.seek(0)
                return _read_zip_preview(
                    fh,
                    size,
                    max_lines=max_zip_lines,
                    max_line_len=max_line_len,
                )
    except OSError as exc:
        if is_denied_error(exc):
            return FilePreview(kind="error", encoding="—", note=f"Access denied: {exc}")
        return FilePreview(kind="error", encoding="—", note=f"Read failed: {exc}")

    probe = head_raw[:4096]
    if _is_binary_sample(probe):
        hex_cap = max(16, min(hex_bytes, len(head_raw)))
        hex_lines = _format_hex_lines(head_raw[:hex_cap], base_offset=0, width=hex_width)
        strings = _extract_strings(head_raw[:8192], limit=max_strings)
        return FilePreview(
            kind="binary",
            encoding="Binary",
            hex_lines=hex_lines,
            strings=strings,
            note=f"Bounded hex dump (first {min(size, hex_cap)} of {size:,} B)",
            truncated=size > hex_cap,
            byte_profile=compute_byte_profile(head_raw),
        )

    head_text, enc = _decode_text(head_raw)
    head_lines_all = _clean_lines(head_text, max_line_len=max_line_len)
    numbered_head = tuple(
        f"{idx + 1:>4}  {line}" for idx, line in enumerate(head_lines_all[:max_head_lines])
    )

    tail_lines: tuple[str, ...] = ()
    if truncated and tail_raw:
        tail_text, _ = _decode_text(tail_raw)
        t_all = _clean_lines(tail_text, max_line_len=max_line_len)
        # Drop first partial line if we sought mid-line
        if len(t_all) > 1:
            t_all = t_all[1:]
        tail_lines = tuple(f"  ·   {line}" for line in t_all[-max_tail_lines:])
    elif len(head_lines_all) > max_head_lines:
        remaining = head_lines_all[max_head_lines:]
        tail_slice = remaining[-max_tail_lines:]
        start_no = len(head_lines_all) - len(tail_slice) + 1
        tail_lines = tuple(
            f"{start_no + idx:>4}  {line}" for idx, line in enumerate(tail_slice)
        )

    note = f"{enc} · {size:,} B" + (" · bounded head/tail" if truncated else "")
    return FilePreview(
        kind="text",
        encoding=enc,
        head_lines=numbered_head,
        tail_lines=tail_lines,
        note=note,
        truncated=truncated,
    )
