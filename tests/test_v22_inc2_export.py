"""Independent export test suite for folio v2.2 inc-2 (Atomic Compare Exporters).

Covers R-CMPE-001 through R-CMPE-007 against the frozen interfaces in
.dev-flow-v2.2/inc-2/interfaces.md, graph in .dev-flow-v2.2/inc-2/graph.md,
and E3 rulings in .dev-flow-v2.2/inc-2/03-rulings.md.

Imports of folio.compare_export and folio.compare_file are kept inside test
function bodies so pytest --collect-only succeeds cleanly on base before
those modules exist.
"""
from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import errno
from html.parser import HTMLParser
import io
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from types import SimpleNamespace
from typing import Any

import pytest

from folio.compare_folder import (
    DIFF_STATUSES,
    FolderCompareOptions,
    FolderCompareResult,
    FolderCompareRow,
    compare_folders,
)


_EXPECTED_CSV_COLUMNS: tuple[str, ...] = (
    "rel_path",
    "status",
    "phase",
    "left_size",
    "right_size",
    "left_mtime",
    "right_mtime",
    "left_kind",
    "right_kind",
    "is_binary_hint",
    "error",
)

_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


# ---------------------------------------------------------------------------
# Shared test helpers (no product implementation assumptions)
# ---------------------------------------------------------------------------


def _write_bytes(path: Path, data: bytes, *, mtime: float | None = None) -> Path:
    """Create parent dirs, write exact bytes, and optionally pin mtime."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _write_text(path: Path, text: str, *, mtime: float | None = None) -> Path:
    """Create parent dirs, write UTF-8 text preserving exact newlines."""
    return _write_bytes(path, text.encode("utf-8"), mtime=mtime)


def _strip_win_long_prefix(path: str) -> str:
    """Normalize optional Windows extended-length prefix for portable mock matching."""
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _compute_counts(rows: tuple[FolderCompareRow, ...]) -> dict[str, int]:
    """Compute canonical 10-key counts dict matching folio.compare_folder."""
    counts = {
        "all": len(rows),
        "diff": 0,
        "diff_size": 0,
        "diff_content": 0,
        "type_mismatch": 0,
        "left_only": 0,
        "right_only": 0,
        "same": 0,
        "link": 0,
        "error": 0,
    }
    for row in rows:
        if row.status in counts:
            counts[row.status] += 1
        if row.status in DIFF_STATUSES:
            counts["diff"] += 1
    return counts


def _make_folder_result(
    rows: list[FolderCompareRow] | tuple[FolderCompareRow, ...],
    *,
    left_root: str = "/roots/left_dir",
    right_root: str = "/roots/right_dir",
    mode: str = "content",
    error: str | None = None,
) -> FolderCompareResult:
    """Construct a valid immutable FolderCompareResult for unit/exporter tests."""
    rows_tuple = tuple(rows)
    return FolderCompareResult(
        left_root=left_root,
        right_root=right_root,
        mode=mode,
        rows=rows_tuple,
        counts=_compute_counts(rows_tuple),
        bytes_read=0,
        zero_byte_skipped=0,
        elapsed_s=0.01,
        effective_workers=1,
        truncated=False,
        cancelled=False,
        error=error,
    )


def _make_eight_status_folder_result(tmp_path: Path) -> FolderCompareResult:
    """Build a FolderCompareResult covering all 8 canonical FolderCompareRow statuses."""
    left = tmp_path / "left_all8"
    right = tmp_path / "right_all8"
    left.mkdir(parents=True, exist_ok=True)
    right.mkdir(parents=True, exist_ok=True)

    same_l = _write_text(left / "same_tok.txt", "same line\n")
    same_r = _write_text(right / "same_tok.txt", "same line\n")
    dc_l = _write_text(left / "diff_content_tok.txt", "alpha_old\n")
    dc_r = _write_text(right / "diff_content_tok.txt", "alpha_new\n")
    ds_l = _write_text(left / "diff_size_tok.txt", "short\n")
    ds_r = _write_text(right / "diff_size_tok.txt", "much longer line\n")
    lo_l = _write_text(left / "left_only_tok.txt", "only on left\n")
    ro_r = _write_text(right / "right_only_tok.txt", "only on right\n")
    tm_l = _write_text(left / "type_clash_tok", "file on left\n")
    tm_r = right / "type_clash_tok"
    tm_r.mkdir(parents=True, exist_ok=True)

    rows = (
        FolderCompareRow(
            rel_path="diff_content_tok.txt",
            status="diff_content",
            phase="chunk-64K",
            left_path=str(dc_l),
            right_path=str(dc_r),
            left_size=dc_l.stat().st_size,
            right_size=dc_r.stat().st_size,
            left_mtime=1700000000.0,
            right_mtime=1700000010.0,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="diff_size_tok.txt",
            status="diff_size",
            phase="size-0B",
            left_path=str(ds_l),
            right_path=str(ds_r),
            left_size=ds_l.stat().st_size,
            right_size=ds_r.stat().st_size,
            left_mtime=1700000000.0,
            right_mtime=1700000020.0,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="error_tok.txt",
            status="error",
            phase="error",
            left_path=str(left / "error_tok.txt"),
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            left_kind=None,
            right_kind=None,
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error="Permission denied",
        ),
        FolderCompareRow(
            rel_path="left_only_tok.txt",
            status="left_only",
            phase="meta-0B",
            left_path=str(lo_l),
            right_path=None,
            left_size=lo_l.stat().st_size,
            right_size=None,
            left_mtime=1700000030.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="link_tok.lnk",
            status="link",
            phase="link",
            left_path=str(left / "link_tok.lnk"),
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            left_kind="link",
            right_kind=None,
            is_dir=False,
            is_link=True,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="right_only_tok.txt",
            status="right_only",
            phase="meta-0B",
            left_path=None,
            right_path=str(ro_r),
            left_size=None,
            right_size=ro_r.stat().st_size,
            left_mtime=None,
            right_mtime=1700000040.0,
            left_kind=None,
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="same_tok.txt",
            status="same",
            phase="chunk-64K",
            left_path=str(same_l),
            right_path=str(same_r),
            left_size=same_l.stat().st_size,
            right_size=same_r.stat().st_size,
            left_mtime=1700000000.0,
            right_mtime=1700000000.0,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="type_clash_tok",
            status="type_mismatch",
            phase="meta-0B",
            left_path=str(tm_l),
            right_path=str(tm_r),
            left_size=tm_l.stat().st_size,
            right_size=None,
            left_mtime=1700000000.0,
            right_mtime=1700000000.0,
            left_kind="file",
            right_kind="dir",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        ),
    )
    return _make_folder_result(rows, left_root=str(left), right_root=str(right))


class _HtmlAuditParser(HTMLParser):
    """Strict HTML parser collecting tags, attributes, and decoded visible text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str, str | None]] = []
        self._in_style = False
        self._visible_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        self.tags.append(low)
        if low == "style":
            self._in_style = True
        for name, val in attrs:
            self.attrs.append((low, name.lower(), val))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        self.tags.append(low)
        for name, val in attrs:
            self.attrs.append((low, name.lower(), val))

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if not self._in_style:
            self._visible_parts.append(data)

    @property
    def visible_text(self) -> str:
        return "".join(self._visible_parts)


def _audit_html_offline_safe(html_text: str, *, allow_double_slash: bool = False) -> _HtmlAuditParser:
    """Assert standalone HTML framing, zero script tags, and zero external URLs."""
    stripped = html_text.strip()
    assert stripped.lower().startswith("<!doctype html>")
    assert stripped.lower().endswith("</html>")
    assert re.search(r"<\s*script\b", html_text, re.I) is None
    assert "http://" not in html_text.lower()
    assert "https://" not in html_text.lower()
    if not allow_double_slash:
        assert "//" not in html_text
    assert re.search(r"(?:src|href|url)\s*[=(]\s*['\"]?//", html_text, re.I) is None

    parser = _HtmlAuditParser()
    parser.feed(html_text)
    parser.close()
    assert "script" not in parser.tags
    for tag, attr, val in parser.attrs:
        assert not attr.startswith("on"), f"Unexpected inline event handler {attr} on <{tag}>"
        if val is not None:
            vlow = val.strip().lower()
            assert not vlow.startswith(("http://", "https://", "//", "javascript:")), (
                f"External or script URL in <{tag} {attr}={val!r}>"
            )
    return parser


def _split_md_row(line: str) -> list[str]:
    """Split a Markdown pipe-table row on unescaped pipes (handling escaped backslashes)."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    # Strip trailing unescaped pipe
    bs = 0
    for ch in reversed(body[:-1]):
        if ch == "\\":
            bs += 1
        else:
            break
    if body.endswith("|") and (bs % 2 == 0):
        body = body[:-1]

    cells: list[str] = []
    buf: list[str] = []
    backslashes = 0
    for ch in body:
        if ch == "|" and (backslashes % 2 == 0):
            cells.append("".join(buf).strip())
            buf = []
            backslashes = 0
        else:
            buf.append(ch)
            backslashes = backslashes + 1 if ch == "\\" else 0
    cells.append("".join(buf).strip())
    return cells


def _extract_md_tables(md_text: str) -> list[list[str]]:
    """Extract contiguous Markdown pipe-table blocks outside fenced code blocks."""
    tables: list[list[str]] = []
    cur: list[str] = []
    in_fence_len = 0
    for line in md_text.splitlines():
        if in_fence_len:
            m_close = re.match(r"^(`{3,})\s*$", line)
            if m_close and len(m_close.group(1)) >= in_fence_len:
                in_fence_len = 0
            continue
        m_open = re.match(r"^(`{3,})", line)
        if m_open:
            if cur:
                tables.append(cur)
                cur = []
            in_fence_len = len(m_open.group(1))
            continue
        if line.lstrip().startswith("|"):
            cur.append(line)
        else:
            if cur:
                tables.append(cur)
                cur = []
    if cur:
        tables.append(cur)
    return tables


def _assert_rejected_export(
    res: Any,
    ce_mod: Any,
    out_dir: Path,
    *,
    expected_entries: set[str] | None = None,
) -> None:
    """Verify structured export rejection with zero writes and no stray temp files."""
    assert isinstance(res, ce_mod.ExportResult)
    assert res.ok is False
    assert res.bytes_written == 0
    assert res.rows_exported == 0
    assert res.inline_diffs_embedded == 0
    assert res.inline_diffs_skipped == 0
    assert isinstance(res.error, str) and len(res.error.strip()) > 0
    actual_entries = {p.name for p in out_dir.iterdir()} if out_dir.exists() else set()
    want = set() if expected_entries is None else expected_entries
    assert actual_entries == want


# ---------------------------------------------------------------------------
# R-CMPE-001: Self-contained XSS-safe HTML Side-by-Side compare report
# ---------------------------------------------------------------------------


def test_r_cmpe_001_offline_html_zero_cdn_zero_script_and_summary_counts(tmp_path: Path) -> None:
    """R-CMPE-001/1: Standalone offline HTML, zero external URLs/scripts, counts, frozen contracts."""
    from folio import compare_export as ce

    # Frozen constants and immutable dataclass contracts
    assert ce.VALID_EXPORT_FORMATS == frozenset({"html", "markdown", "csv", "unified_diff"})
    assert ce.VALID_EXPORT_SCOPES == frozenset({"diff_only", "all"})
    assert ce.FORMAT_EXTENSIONS == {
        "html": ".html",
        "markdown": ".md",
        "csv": ".csv",
        "unified_diff": ".diff",
    }
    assert ce.DEFAULT_MAX_INLINE_FILE_BYTES == 1024 * 1024
    assert ce.DEFAULT_MAX_TOTAL_INLINE_BYTES == 8 * 1024 * 1024
    assert ce.MAX_INLINE_BUDGET_CAP == 64 * 1024 * 1024
    assert ce.CSV_COLUMNS == _EXPECTED_CSV_COLUMNS

    opts = ce.ExportOptions()
    assert opts.fmt == "html"
    assert opts.scope == "diff_only"
    assert opts.include_inline_diffs is True
    with pytest.raises(dataclasses.FrozenInstanceError):
        opts.fmt = "csv"  # type: ignore[misc]

    # Distinct per-status counts: same=7, diff_content=2, diff_size=3 (diff=5), left_only=4, right_only=6 -> all=22
    left = tmp_path / "left_tree"
    right = tmp_path / "right_tree"
    for i in range(7):
        _write_text(left / f"same_{i}.txt", f"equal {i}\n")
        _write_text(right / f"same_{i}.txt", f"equal {i}\n")
    for i in range(2):
        _write_text(left / f"dc_{i}.txt", f"old_{i}\n")
        _write_text(right / f"dc_{i}.txt", f"new_{i}\n")
    for i in range(3):
        _write_text(left / f"ds_{i}.txt", f"a{i}\n")
        _write_text(right / f"ds_{i}.txt", f"longer_content_{i}\n")
    for i in range(4):
        _write_text(left / f"lo_{i}.txt", f"left_only_{i}\n")
    for i in range(6):
        _write_text(right / f"ro_{i}.txt", f"right_only_{i}\n")

    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))
    assert folder_res.error is None
    assert folder_res.counts["all"] == 22
    assert folder_res.counts["same"] == 7
    assert folder_res.counts["diff"] == 5
    assert folder_res.counts["left_only"] == 4
    assert folder_res.counts["right_only"] == 6

    html_text, rows_exported, embedded, skipped = ce.render_compare_html(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    assert rows_exported == 22
    assert embedded == 0
    assert skipped == 0

    parser = _audit_html_offline_safe(html_text)
    visible = parser.visible_text
    assert str(folder_res.counts["all"]) in visible
    assert str(folder_res.counts["same"]) in visible
    assert str(folder_res.counts["left_only"]) in visible
    assert str(folder_res.counts["right_only"]) in visible
    assert (
        str(folder_res.counts["diff"]) in visible
        or (
            str(folder_res.counts["diff_content"]) in visible
            and str(folder_res.counts["diff_size"]) in visible
        )
    )

    out_path = tmp_path / "out_report.html"
    exp = ce.export_compare_report(
        out_path,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    assert exp.ok is True
    assert exp.bytes_written == len(html_text.encode("utf-8"))
    with pytest.raises(dataclasses.FrozenInstanceError):
        exp.ok = False  # type: ignore[misc]


def test_r_cmpe_001_scope_diff_only_includes_all_non_same_and_all_includes_same(
    tmp_path: Path,
) -> None:
    """R-CMPE-001/2: scope='diff_only' keeps all 7 non-same statuses (F-6) and omits 'same'."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    non_same_tokens = [
        "diff_content_tok.txt",
        "diff_size_tok.txt",
        "type_clash_tok",
        "left_only_tok.txt",
        "right_only_tok.txt",
        "link_tok.lnk",
        "error_tok.txt",
    ]

    html_diff, rows_diff, _, _ = ce.render_compare_html(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=False),
    )
    assert rows_diff == 7
    for tok in non_same_tokens:
        assert tok in html_diff
    assert "same_tok.txt" not in html_diff

    html_all, rows_all, _, _ = ce.render_compare_html(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    assert rows_all == 8
    for tok in non_same_tokens + ["same_tok.txt"]:
        assert tok in html_all


def test_r_cmpe_001_optional_inline_diffs_embedded_and_disabled_without_symlink_leak(
    tmp_path: Path,
) -> None:
    """R-CMPE-001/3: include_inline_diffs embeds changed text diffs, skips symlinks, and disables cleanly."""
    from folio import compare_export as ce

    left = tmp_path / "left_in"
    right = tmp_path / "right_in"
    outside = _write_text(tmp_path / "secret.txt", "SYMLINK_SECRET_DO_NOT_EMBED\n")
    _write_text(left / "alpha.txt", "OLD_DIFF_MARKER_111\nshared line\n")
    _write_text(right / "alpha.txt", "NEW_DIFF_MARKER_222\nshared line\n")
    try:
        os.symlink(outside, left / "link_secret.txt")
        os.symlink(outside, right / "link_secret.txt")
    except (OSError, NotImplementedError):
        pass

    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content", follow_symlinks=False))
    assert folder_res.error is None

    html_on, _, embedded_on, _ = ce.render_compare_html(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=True),
    )
    _audit_html_offline_safe(html_on)
    assert embedded_on == 1
    visible_on = re.sub(r"<[^>]+>", "", html_on)
    assert "OLD_DIFF_MARKER_111" in visible_on
    assert "NEW_DIFF_MARKER_222" in visible_on
    assert "SYMLINK_SECRET_DO_NOT_EMBED" not in visible_on

    html_off, _, embedded_off, _ = ce.render_compare_html(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=False),
    )
    assert embedded_off == 0
    visible_off = re.sub(r"<[^>]+>", "", html_off)
    assert "alpha.txt" in visible_off
    assert "OLD_DIFF_MARKER_111" not in visible_off
    assert "NEW_DIFF_MARKER_222" not in visible_off


def test_r_cmpe_001_xss_script_and_style_escaping_across_paths_errors_and_content(
    tmp_path: Path,
) -> None:
    """R-CMPE-001/4: T-409 escapes XSS payloads in filenames, roots, errors, and file contents."""
    from folio import compare_export as ce

    # Part A: hostile metadata, filenames, row error, and folder-level error (synthetic for Windows CI safety)
    hostile_rows = (
        FolderCompareRow(
            rel_path="<script>alert(1)</script>.txt",
            status="left_only",
            phase="meta-0B",
            left_path="/roots/l/<script>alert(1)</script>.txt",
            right_path=None,
            left_size=12,
            right_size=None,
            left_mtime=1700000000.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
            error=None,
        ),
        FolderCompareRow(
            rel_path='</style><img src=x onerror=alert(2)> & "q" \'s\'.txt',
            status="error",
            phase="error",
            left_path="/roots/l/bad.txt",
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            error='<script>err_xss()</script> & </style><img src=x onerror=boom()>',
        ),
    )
    hostile_folder = _make_folder_result(
        hostile_rows,
        left_root='/roots/<script>alert("L")</script>',
        right_root='/roots/</style><img src=x onerror=alert("R")>',
    )
    html_meta, rows_exported, _, _ = ce.render_compare_html(
        folder_result=hostile_folder,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    assert rows_exported == 2
    parser_meta = _audit_html_offline_safe(html_meta)
    assert "img" not in parser_meta.tags
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_meta
    assert "&lt;/style&gt;&lt;img" in html_meta
    assert "&lt;script&gt;err_xss()&lt;/script&gt;" in html_meta

    # FolderCompareResult with top-level error containing XSS payload
    err_folder = _make_folder_result((), error="<script>folder_err_xss()</script>")
    html_err, _, _, _ = ce.render_compare_html(
        folder_result=err_folder,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    _audit_html_offline_safe(html_err)
    assert "&lt;script&gt;folder_err_xss()&lt;/script&gt;" in html_err

    # Part B: real disk files whose contents contain hostile XSS HTML/script payloads
    left = tmp_path / "xss_l"
    right = tmp_path / "xss_r"
    _write_text(
        left / "payload.txt",
        "<script>alert('left_xss')</script>\n</style><img src=x onerror=alert(3)>\n\"dq\" & 'sq'\n",
    )
    _write_text(
        right / "payload.txt",
        "<script>alert('right_xss')</script>\n</style><img src=y onerror=alert(4)>\n\"dq2\" & 'sq2'\n",
    )
    real_folder = compare_folders(left, right, FolderCompareOptions(mode="content"))
    html_content, _, embedded, _ = ce.render_compare_html(
        folder_result=real_folder,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=True),
    )
    assert embedded == 1
    parser_content = _audit_html_offline_safe(html_content)
    assert "img" not in parser_content.tags
    assert "&lt;script&gt;" in html_content
    assert "&lt;/style&gt;&lt;img" in html_content


def test_r_cmpe_001_intraline_spans_sliced_before_html_entity_escaping(tmp_path: Path) -> None:
    """R-CMPE-001/5: F-9 slices raw intra-line spans BEFORE html.escape so entities never break."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    left_line = 'a < b & c "old"'
    right_line = 'a > b & c "new"'
    left_dir = tmp_path / "f9_l"
    right_dir = tmp_path / "f9_r"
    l_file = _write_text(left_dir / "expr.txt", left_line + "\n")
    r_file = _write_text(right_dir / "expr.txt", right_line + "\n")

    diff_res = cf.compare_text_files(l_file, r_file)
    assert diff_res.status == "ok"

    folder_res = compare_folders(left_dir, right_dir, FolderCompareOptions(mode="content"))
    assert folder_res.error is None

    for html_text in (
        ce.render_compare_html(
            file_result=diff_res,
            options=ce.ExportOptions(fmt="html", include_inline_diffs=True),
        )[0],
        ce.render_compare_html(
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=True),
        )[0],
    ):
        parser = _audit_html_offline_safe(html_text)
        # No HTML entity split across an inline highlight tag (e.g., <mark>&</mark>lt;)
        assert re.search(r"&[A-Za-z0-9#]*<[^>]+>[A-Za-z0-9#]*;", html_text) is None
        assert "&lt;" in html_text
        assert "&gt;" in html_text
        assert "&amp;" in html_text
        # Inline highlight markup wraps the changed characters after slicing raw text
        assert re.search(
            r"<(?:mark|span|ins|del)\b[^>]*>[^<]*&lt;[^<]*</(?:mark|span|ins|del)>",
            html_text,
        ) is not None
        assert re.search(
            r"<(?:mark|span|ins|del)\b[^>]*>[^<]*&gt;[^<]*</(?:mark|span|ins|del)>",
            html_text,
        ) is not None
        # Decoded visible text reconstructs exact raw lines (broken entities would leave literal '&lt;')
        assert left_line in parser.visible_text
        assert right_line in parser.visible_text


def test_r_cmpe_001_single_file_diff_ok_and_non_ok_statuses_render_cleanly(tmp_path: Path) -> None:
    """R-CMPE-001/6: Single FileDiffResult HTML export handles ok, identical, binary, oversized, link, error."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    ok_l = _write_text(tmp_path / "ok_l.txt", "SINGLE_OLD_VAL\ncommon\n")
    ok_r = _write_text(tmp_path / "ok_r.txt", "SINGLE_NEW_VAL\ncommon\n")
    ok_res = cf.compare_text_files(ok_l, ok_r)
    assert ok_res.status == "ok"

    eq_l = _write_text(tmp_path / "eq_l.txt", "same\n")
    eq_r = _write_text(tmp_path / "eq_r.txt", "same\n")
    eq_res = cf.compare_text_files(eq_l, eq_r)
    assert eq_res.status == "identical"

    bin_l = _write_bytes(tmp_path / "bin_l.bin", b"\x00\x01\x02\x03")
    bin_r = _write_bytes(tmp_path / "bin_r.bin", b"\x00\xff\x02\x03")
    bin_res = cf.compare_text_files(bin_l, bin_r)
    assert bin_res.status == "binary"

    big_l = _write_text(tmp_path / "big_l.txt", "x" * 128 + "\n")
    big_r = _write_text(tmp_path / "big_r.txt", "y" * 128 + "\n")
    big_res = cf.compare_text_files(big_l, big_r, cf.FileDiffOptions(max_text_bytes=32))
    assert big_res.status == "oversized"

    link_res = cf.FileDiffResult(
        left_path=str(tmp_path / "l.lnk"),
        right_path=str(tmp_path / "r.txt"),
        status="link",
        lines=(),
        hunks=(),
        left_line_count=0,
        right_line_count=0,
        added_lines=0,
        deleted_lines=0,
        replaced_lines=0,
        left_size=None,
        right_size=10,
        left_encoding="",
        right_encoding="",
        left_eol="NONE",
        right_eol="NONE",
        elapsed_s=0.0,
        error="Symbolic link blocked",
    )
    err_res = cf.FileDiffResult(
        left_path=str(tmp_path / "missing.txt"),
        right_path=str(tmp_path / "r.txt"),
        status="error",
        lines=(),
        hunks=(),
        left_line_count=0,
        right_line_count=0,
        added_lines=0,
        deleted_lines=0,
        replaced_lines=0,
        left_size=None,
        right_size=None,
        left_encoding="",
        right_encoding="",
        left_eol="NONE",
        right_eol="NONE",
        elapsed_s=0.0,
        error="<script>bad_file_err()</script>",
    )

    html_ok, _, _, _ = ce.render_compare_html(
        file_result=ok_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=True),
    )
    _audit_html_offline_safe(html_ok)
    visible_ok = re.sub(r"<[^>]+>", "", html_ok)
    assert "SINGLE_OLD_VAL" in visible_ok
    assert "SINGLE_NEW_VAL" in visible_ok

    for label, res_obj in (
        ("identical", eq_res),
        ("binary", bin_res),
        ("oversized", big_res),
        ("link", link_res),
        ("error", err_res),
    ):
        html_out, _, _, _ = ce.render_compare_html(
            file_result=res_obj,
            options=ce.ExportOptions(fmt="html", include_inline_diffs=True),
        )
        _audit_html_offline_safe(html_out)
        assert "\x00" not in html_out
        assert label in html_out.lower()
        if label == "error":
            assert "&lt;script&gt;bad_file_err()&lt;/script&gt;" in html_out


# ---------------------------------------------------------------------------
# R-CMPE-002: Markdown compare report generation
# ---------------------------------------------------------------------------


def test_r_cmpe_002_header_metadata_newline_sanitization_and_status_summary() -> None:
    """R-CMPE-002/1: Strips CR/LF heading injection from root metadata and emits status summary."""
    from folio import compare_export as ce

    rows = [
        FolderCompareRow(
            rel_path=f"same_{i}.txt",
            status="same",
            phase="meta-0B",
            left_path=f"/l/same_{i}.txt",
            right_path=f"/r/same_{i}.txt",
            left_size=10,
            right_size=10,
            left_mtime=1700000000.0,
            right_mtime=1700000000.0,
            left_kind="file",
            right_kind="file",
        )
        for i in range(6)
    ] + [
        FolderCompareRow(
            rel_path=f"lo_{i}.txt",
            status="left_only",
            phase="meta-0B",
            left_path=f"/l/lo_{i}.txt",
            right_path=None,
            left_size=20,
            right_size=None,
            left_mtime=1700000000.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
        )
        for i in range(4)
    ] + [
        FolderCompareRow(
            rel_path=f"ro_{i}.txt",
            status="right_only",
            phase="meta-0B",
            left_path=None,
            right_path=f"/r/ro_{i}.txt",
            left_size=None,
            right_size=30,
            left_mtime=None,
            right_mtime=1700000000.0,
            left_kind=None,
            right_kind="file",
        )
        for i in range(5)
    ]

    folder_res = _make_folder_result(
        rows,
        left_root="/roots/left\n## INJECTED_HEADING_L",
        right_root="/roots/right\r\n# INJECTED_HEADING_R",
    )
    md_text, rows_exported, embedded, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="all", include_inline_diffs=False),
    )
    assert rows_exported == 15
    assert embedded == 0

    lines = md_text.splitlines()
    for line in lines:
        assert not line.lstrip().startswith("## INJECTED_HEADING_L")
        assert not line.lstrip().startswith("# INJECTED_HEADING_R")

    tables = _extract_md_tables(md_text)
    assert len(tables) >= 2  # status summary table + rows table
    assert str(folder_res.counts["all"]) in md_text
    assert str(folder_res.counts["same"]) in md_text
    assert str(folder_res.counts["left_only"]) in md_text
    assert str(folder_res.counts["right_only"]) in md_text


def test_r_cmpe_002_table_cell_pipe_html_backslash_backtick_and_newline_escaping() -> None:
    """R-CMPE-002/2: T-410 escapes pipe, HTML tags, backslash, backticks, and newlines in table cells."""
    from folio import compare_export as ce

    rows = (
        FolderCompareRow(
            rel_path="a|<b>.c",
            status="diff_content",
            phase="chunk-64K",
            left_path="/l/f1",
            right_path="/r/f1",
            left_size=10,
            right_size=10,
            left_mtime=1700000000.0,
            right_mtime=1700000005.0,
            left_kind="file",
            right_kind="file",
        ),
        FolderCompareRow(
            rel_path="dir\\sub|pipe.txt",
            status="left_only",
            phase="meta-0B",
            left_path="/l/f2",
            right_path=None,
            left_size=12,
            right_size=None,
            left_mtime=1700000000.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
        ),
        FolderCompareRow(
            rel_path="tick`name<img src=x>.py",
            status="right_only",
            phase="meta-0B",
            left_path=None,
            right_path="/r/f3",
            left_size=None,
            right_size=14,
            left_mtime=None,
            right_mtime=1700000000.0,
            left_kind=None,
            right_kind="file",
        ),
        FolderCompareRow(
            rel_path="line1\nline2|err.txt",
            status="error",
            phase="error",
            left_path="/l/f4",
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            error="err|<b>\nsecond_err_line",
        ),
        FolderCompareRow(
            rel_path="plain_clean.txt",
            status="diff_size",
            phase="size-0B",
            left_path="/l/f5",
            right_path="/r/f5",
            left_size=5,
            right_size=9,
            left_mtime=1700000000.0,
            right_mtime=1700000000.0,
            left_kind="file",
            right_kind="file",
        ),
    )
    folder_res = _make_folder_result(rows)
    md_text, rows_exported, _, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="diff_only", include_inline_diffs=False),
    )
    assert rows_exported == 5

    # Raw HTML tags must not appear unescaped
    assert re.search(r"(?<!\\)<(?:b|img)\b", md_text, re.I) is None

    tables = _extract_md_tables(md_text)
    rows_table = next((t for t in tables if any("plain_clean.txt" in ln for ln in t)), None)
    assert rows_table is not None, "Markdown rows table missing"
    assert len(rows_table) >= 2 + 5  # header + delimiter + 5 data rows

    header_cols = len(_split_md_row(rows_table[0]))
    data_lines = rows_table[2:]
    assert len(data_lines) == 5
    for data_line in data_lines:
        assert len(_split_md_row(data_line)) == header_cols, (
            f"Unescaped pipe broke column count in row: {data_line!r}"
        )

    joined_table = "\n".join(data_lines)
    assert "plain_clean.txt" in joined_table
    assert "pipe.txt" in joined_table
    assert "tick" in joined_table
    assert "second_err_line" in joined_table

    pipe_html_row = next(ln for ln in data_lines if ".c" in ln)
    assert "\\|" in pipe_html_row or "&#124;" in pipe_html_row
    assert "&lt;" in pipe_html_row or "\\<" in pipe_html_row


def test_r_cmpe_002_scope_diff_only_versus_all_filtering(tmp_path: Path) -> None:
    """R-CMPE-002/3: Markdown honors scope='diff_only' (all non-same) versus scope='all'."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    non_same_tokens = [
        "diff_content_tok.txt",
        "diff_size_tok.txt",
        "type_clash_tok",
        "left_only_tok.txt",
        "right_only_tok.txt",
        "link_tok.lnk",
        "error_tok.txt",
    ]

    md_diff, rows_diff, _, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="diff_only", include_inline_diffs=False),
    )
    assert rows_diff == 7
    for tok in non_same_tokens:
        assert tok in md_diff
    assert "same_tok.txt" not in md_diff

    md_all, rows_all, _, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="all", include_inline_diffs=False),
    )
    assert rows_all == 8
    for tok in non_same_tokens + ["same_tok.txt"]:
        assert tok in md_all


def test_r_cmpe_002_dynamic_backtick_fences_and_disabled_inline_diffs(tmp_path: Path) -> None:
    """R-CMPE-002/4: F-9 uses dynamic fence longer than payload backticks; False omits diff blocks."""
    from folio import compare_export as ce

    left = tmp_path / "md_l"
    right = tmp_path / "md_r"
    _write_text(
        left / "notes.md",
        "intro\n```python\nx = 1\n```\n````\nold_inner_val\n````\n",
    )
    _write_text(
        right / "notes.md",
        "intro\n```python\nx = 2\n```\n````\nnew_inner_val\n````\n",
    )
    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))
    assert folder_res.error is None

    md_on, _, embedded_on, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="diff_only", include_inline_diffs=True),
    )
    assert embedded_on == 1

    # Walk CommonMark backtick fences to prove triple and quadruple backticks stay INSIDE the fence
    open_len = 0
    fence_lengths_seen: list[int] = []
    seen_triple_inside = False
    seen_quad_inside = False
    seen_diff_change_inside = False
    for line in md_on.splitlines():
        if open_len:
            m_close = re.match(r"^(`{3,})\s*$", line)
            if m_close and len(m_close.group(1)) >= open_len:
                open_len = 0
                continue
            if "```python" in line:
                seen_triple_inside = True
            if "````" in line:
                seen_quad_inside = True
            if "old_inner_val" in line or "new_inner_val" in line:
                seen_diff_change_inside = True
        else:
            m_open = re.match(r"^(`{3,})", line)
            if m_open:
                open_len = len(m_open.group(1))
                fence_lengths_seen.append(open_len)

    assert open_len == 0, "Markdown fence was left unclosed"
    assert any(n >= 5 for n in fence_lengths_seen), (
        f"Expected fence length >= 5 for 4-backtick payload, saw {fence_lengths_seen}"
    )
    assert seen_triple_inside is True
    assert seen_quad_inside is True
    assert seen_diff_change_inside is True

    md_off, _, embedded_off, _ = ce.render_compare_markdown(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="markdown", scope="diff_only", include_inline_diffs=False),
    )
    assert embedded_off == 0
    assert "old_inner_val" not in md_off
    assert "new_inner_val" not in md_off


def test_r_cmpe_002_single_file_diff_and_folder_error_notice_render_cleanly(
    tmp_path: Path,
) -> None:
    """R-CMPE-002/5: Single FileDiffResult (ok/identical/binary/error) and FolderCompareResult(error=...)."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    ok_l = _write_text(tmp_path / "md_ok_l.txt", "MD_OLD_TOKEN\n")
    ok_r = _write_text(tmp_path / "md_ok_r.txt", "MD_NEW_TOKEN\n")
    ok_res = cf.compare_text_files(ok_l, ok_r)

    eq_l = _write_text(tmp_path / "md_eq_l.txt", "same\n")
    eq_r = _write_text(tmp_path / "md_eq_r.txt", "same\n")
    eq_res = cf.compare_text_files(eq_l, eq_r)

    bin_l = _write_bytes(tmp_path / "md_b_l.bin", b"\x00\x01\x02")
    bin_r = _write_bytes(tmp_path / "md_b_r.bin", b"\x00\x09\x02")
    bin_res = cf.compare_text_files(bin_l, bin_r)

    err_res = cf.compare_text_files(tmp_path / "missing_l.txt", ok_r)
    assert err_res.status == "error"

    md_ok, _, _, _ = ce.render_compare_markdown(
        file_result=ok_res,
        options=ce.ExportOptions(fmt="markdown", include_inline_diffs=True),
    )
    assert "MD_OLD_TOKEN" in md_ok
    assert "MD_NEW_TOKEN" in md_ok

    for label, obj in (("identical", eq_res), ("binary", bin_res), ("error", err_res)):
        md_out, _, _, _ = ce.render_compare_markdown(
            file_result=obj,
            options=ce.ExportOptions(fmt="markdown", include_inline_diffs=True),
        )
        assert "\x00" not in md_out
        assert label in md_out.lower()

    err_folder = _make_folder_result((), error="Folder failure\n# INJECTED_ERR_H1")
    md_ferr, _, _, _ = ce.render_compare_markdown(
        folder_result=err_folder,
        options=ce.ExportOptions(fmt="markdown", scope="all", include_inline_diffs=False),
    )
    assert "Folder failure" in md_ferr
    assert all(not ln.lstrip().startswith("# INJECTED_ERR_H1") for ln in md_ferr.splitlines())


# ---------------------------------------------------------------------------
# R-CMPE-003: RFC-4180 CSV export with spreadsheet formula-injection neutralization
# ---------------------------------------------------------------------------


def test_r_cmpe_003_canonical_eleven_column_header_and_rfc4180_round_trip() -> None:
    """R-CMPE-003/1: Exact 11 CSV_COLUMNS header, CRLF RFC-4180, clean csv.reader round-trip."""
    from folio import compare_export as ce

    assert ce.CSV_COLUMNS == _EXPECTED_CSV_COLUMNS

    rows = (
        FolderCompareRow(
            rel_path="report,2026.csv",
            status="diff_content",
            phase="chunk-64K",
            left_path="/l/1",
            right_path="/r/1",
            left_size=100,
            right_size=100,
            left_mtime=1700000000.0,
            right_mtime=1700000010.0,
            left_kind="file",
            right_kind="file",
        ),
        FolderCompareRow(
            rel_path='quote"name".txt',
            status="left_only",
            phase="meta-0B",
            left_path="/l/2",
            right_path=None,
            left_size=55,
            right_size=None,
            left_mtime=1700000020.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
        ),
        FolderCompareRow(
            rel_path="sub/plain.py",
            status="same",
            phase="meta-0B",
            left_path="/l/3",
            right_path="/r/3",
            left_size=12,
            right_size=12,
            left_mtime=1700000000.0,
            right_mtime=1700000000.0,
            left_kind="file",
            right_kind="file",
        ),
    )
    folder_res = _make_folder_result(rows)
    csv_text, rows_exported = ce.render_compare_csv(
        folder_res,
        options=ce.ExportOptions(fmt="csv", scope="all"),
    )
    assert "\r\n" in csv_text
    assert rows_exported == 3

    parsed = list(csv.reader(io.StringIO(csv_text, newline="")))
    assert tuple(parsed[0]) == _EXPECTED_CSV_COLUMNS
    assert len(parsed) == 4
    assert all(len(r) == 11 for r in parsed)
    assert [r[0] for r in parsed[1:]] == ["report,2026.csv", 'quote"name".txt', "sub/plain.py"]


def test_r_cmpe_003_cwe1236_formula_and_leading_whitespace_neutralization_on_string_cells() -> None:
    """R-CMPE-003/2: T-411 neutralizes =,+,-,@,tab,CR,LF and leading-whitespace triggers across string cells."""
    from folio import compare_export as ce

    formula_rel_paths = [
        "=CMD|'/C calc'!A0",
        "+1+1",
        "-2+3",
        "@SUM(A1)",
        "\t=1",
        "\r=1",
        "\n=1",
        '  =HYPERLINK("http://evil","click")',
        " \t+cmd",
        "   -2+3",
    ]
    rows: list[FolderCompareRow] = [
        FolderCompareRow(
            rel_path=rp,
            status="left_only",
            phase="meta-0B",
            left_path=f"/l/{idx}",
            right_path=None,
            left_size=42,
            right_size=None,
            left_mtime=1700000000.0,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
            error=None,
        )
        for idx, rp in enumerate(formula_rel_paths)
    ]

    # Also test formula neutralization in error, left_kind, right_kind, and phase string columns
    rows.append(
        FolderCompareRow(
            rel_path="error_formula_1.txt",
            status="error",
            phase="\tphase",
            left_path="/l/e1",
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            left_kind="+evil_left",
            right_kind="-evil_right",
            error="=1+2",
        )
    )
    rows.append(
        FolderCompareRow(
            rel_path="error_formula_2.txt",
            status="error",
            phase="error",
            left_path="/l/e2",
            right_path=None,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            left_kind="file",
            right_kind=None,
            error="  @SUM(A1:A9)",
        )
    )

    folder_res = _make_folder_result(rows)
    csv_text, rows_exported = ce.render_compare_csv(
        folder_res,
        options=ce.ExportOptions(fmt="csv", scope="all"),
    )
    assert rows_exported == len(rows)

    parsed = list(csv.reader(io.StringIO(csv_text, newline="")))
    header = parsed[0]
    idx_map = {col: i for i, col in enumerate(header)}
    data_rows = parsed[1:]
    assert len(data_rows) == len(rows)

    for raw_rp, csv_row in zip(formula_rel_paths, data_rows[: len(formula_rel_paths)]):
        assert csv_row[idx_map["rel_path"]] == "'" + raw_rp
        # Numeric left_size stays unprefixed
        assert csv_row[idx_map["left_size"]] == "42"

    err_row_1 = data_rows[len(formula_rel_paths)]
    assert err_row_1[idx_map["rel_path"]] == "error_formula_1.txt"
    assert err_row_1[idx_map["phase"]] == "'\tphase"
    assert err_row_1[idx_map["left_kind"]] == "'+evil_left"
    assert err_row_1[idx_map["right_kind"]] == "'-evil_right"
    assert err_row_1[idx_map["error"]] == "'=1+2"

    err_row_2 = data_rows[len(formula_rel_paths) + 1]
    assert err_row_2[idx_map["error"]] == "'  @SUM(A1:A9)"


def test_r_cmpe_003_clean_cells_numeric_sizes_utc_mtimes_and_binary_hint_preserved() -> None:
    """R-CMPE-003/3: Clean strings, numeric sizes, UTC ISO-8601 mtimes, and boolean hints preserved."""
    from folio import compare_export as ce

    ts_1 = 1700000000.0
    ts_2 = 0.0
    ts_3 = 1700000060.0
    exp_ts_1 = dt.datetime.fromtimestamp(ts_1, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_ts_2 = dt.datetime.fromtimestamp(ts_2, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    exp_ts_3 = dt.datetime.fromtimestamp(ts_3, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    rows = (
        FolderCompareRow(
            rel_path="src/main.py",
            status="diff_size",
            phase="size-0B",
            left_path="/l/src/main.py",
            right_path="/r/src/main.py",
            left_size=42,
            right_size=0,
            left_mtime=ts_1,
            right_mtime=ts_2,
            left_kind="file",
            right_kind="file",
            is_binary_hint=False,
            error=None,
        ),
        FolderCompareRow(
            rel_path="fw/blob.bin",
            status="right_only",
            phase="meta-0B",
            left_path=None,
            right_path="/r/fw/blob.bin",
            left_size=None,
            right_size=1024,
            left_mtime=None,
            right_mtime=ts_3,
            left_kind=None,
            right_kind="file",
            is_binary_hint=True,
            error="Read failed",
        ),
    )
    folder_res = _make_folder_result(rows)
    csv_text, rows_exported = ce.render_compare_csv(
        folder_res,
        options=ce.ExportOptions(fmt="csv", scope="all"),
    )
    assert rows_exported == 2

    parsed = list(csv.reader(io.StringIO(csv_text, newline="")))
    r0, r1 = parsed[1], parsed[2]
    assert r0 == [
        "src/main.py",
        "diff_size",
        "size-0B",
        "42",
        "0",
        exp_ts_1,
        exp_ts_2,
        "file",
        "file",
        "false",
        "",
    ]
    assert r1 == [
        "fw/blob.bin",
        "right_only",
        "meta-0B",
        "",
        "1024",
        "",
        exp_ts_3,
        "",
        "file",
        "true",
        "Read failed",
    ]


def test_r_cmpe_003_scope_diff_only_includes_all_non_same_versus_all(tmp_path: Path) -> None:
    """R-CMPE-003/4: CSV honors scope='diff_only' (all 7 non-same rows) versus scope='all'."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)

    csv_diff, n_diff = ce.render_compare_csv(
        folder_res,
        options=ce.ExportOptions(fmt="csv", scope="diff_only"),
    )
    parsed_diff = list(csv.reader(io.StringIO(csv_diff, newline="")))
    assert n_diff == 7
    assert len(parsed_diff) == 8
    rel_paths_diff = {r[0] for r in parsed_diff[1:]}
    assert "same_tok.txt" not in rel_paths_diff
    assert rel_paths_diff == {
        "diff_content_tok.txt",
        "diff_size_tok.txt",
        "type_clash_tok",
        "left_only_tok.txt",
        "right_only_tok.txt",
        "link_tok.lnk",
        "error_tok.txt",
    }

    csv_all, n_all = ce.render_compare_csv(
        folder_res,
        options=ce.ExportOptions(fmt="csv", scope="all"),
    )
    parsed_all = list(csv.reader(io.StringIO(csv_all, newline="")))
    assert n_all == 8
    assert len(parsed_all) == 9
    assert "same_tok.txt" in {r[0] for r in parsed_all[1:]}


def test_r_cmpe_003_export_compare_report_csv_writes_exact_utf8_bytes(tmp_path: Path) -> None:
    """R-CMPE-003/5: End-to-end export_compare_report(fmt='csv') writes exact UTF-8 CSV bytes."""
    from folio import compare_export as ce

    left = tmp_path / "csv_l"
    right = tmp_path / "csv_r"
    _write_text(left / "a.txt", "hello\n")
    _write_text(right / "a.txt", "world\n")
    _write_text(left / "only_l.txt", "left\n")
    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))

    opts = ce.ExportOptions(fmt="csv", scope="all")
    expected_text, expected_rows = ce.render_compare_csv(folder_res, options=opts)

    out_csv = tmp_path / "out.csv"
    exp = ce.export_compare_report(out_csv, folder_result=folder_res, options=opts)
    assert exp.ok is True
    assert exp.fmt == "csv"
    assert exp.rows_exported == expected_rows == 2
    assert exp.inline_diffs_embedded == 0
    assert exp.inline_diffs_skipped == 0
    written = out_csv.read_bytes()
    assert written == expected_text.encode("utf-8")
    assert exp.bytes_written == len(written)


# ---------------------------------------------------------------------------
# R-CMPE-004: Git-apply-compatible Unified patch export
# ---------------------------------------------------------------------------


def test_r_cmpe_004_multifile_and_one_sided_dev_null_patch_applies_with_git_apply(
    tmp_path: Path,
) -> None:
    """R-CMPE-004/1: T-412 multi-file + one-sided /dev/null + no-EOL patch applies via real git apply."""
    from folio import compare_export as ce

    left = tmp_path / "patch_left"
    right = tmp_path / "patch_right"

    _write_text(left / "same.txt", "unchanged 1\nunchanged 2\n")
    _write_text(right / "same.txt", "unchanged 1\nunchanged 2\n")

    left_lines = [f"line {i}\n" for i in range(1, 13)]
    right_lines = list(left_lines)
    right_lines[1] = "line 2 edited\n"
    right_lines[10] = "line 11 edited\n"
    _write_text(left / "changed.txt", "".join(left_lines))
    _write_text(right / "changed.txt", "".join(right_lines))

    # Missing trailing newline on both sides (F-4)
    _write_text(left / "no_eol.txt", "head\nold_tail_no_nl")
    _write_text(right / "no_eol.txt", "head\nnew_tail_no_nl")

    # One-sided files (left_only -> +++ /dev/null, right_only -> --- /dev/null)
    _write_text(left / "sub" / "removed.txt", "delete me 1\ndelete me 2\n")
    _write_text(right / "sub" / "added.txt", "add me 1\nadd me 2\n")

    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))
    assert folder_res.error is None

    patch_path = tmp_path / "changes.diff"
    exp = ce.export_compare_report(
        patch_path,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="unified_diff", scope="diff_only", include_inline_diffs=True),
    )
    assert exp.ok is True
    assert exp.fmt == "unified_diff"
    assert exp.inline_diffs_embedded == 4
    assert exp.inline_diffs_skipped == 0

    patch_text = patch_path.read_text(encoding="utf-8")
    assert "--- a/changed.txt" in patch_text
    assert "+++ b/changed.txt" in patch_text
    assert "--- a/sub/removed.txt" in patch_text
    assert "+++ /dev/null" in patch_text
    assert "--- /dev/null" in patch_text
    assert "+++ b/sub/added.txt" in patch_text
    assert "\\ No newline at end of file" in patch_text
    assert "same.txt" not in patch_text

    # Apply patch with real git apply on a fresh copy of left/ (F-11: autocrlf=false + git guard)
    if shutil.which("git") is not None:
        work = tmp_path / "work_copy"
        shutil.copytree(left, work)

        chk = subprocess.run(
            ["git", "-c", "core.autocrlf=false", "apply", "--check", str(patch_path)],
            cwd=str(work),
            capture_output=True,
            text=True,
            check=False,
        )
        assert chk.returncode == 0, f"git apply --check failed:\n{chk.stderr}\nPATCH:\n{patch_text}"

        apl = subprocess.run(
            ["git", "-c", "core.autocrlf=false", "apply", str(patch_path)],
            cwd=str(work),
            capture_output=True,
            text=True,
            check=False,
        )
        assert apl.returncode == 0, f"git apply failed:\n{apl.stderr}\nPATCH:\n{patch_text}"

        assert (work / "same.txt").read_bytes() == (right / "same.txt").read_bytes()
        assert (work / "changed.txt").read_bytes() == (right / "changed.txt").read_bytes()
        assert (work / "no_eol.txt").read_bytes() == (right / "no_eol.txt").read_bytes()
        assert not (work / "sub" / "removed.txt").exists()
        assert (work / "sub" / "added.txt").read_bytes() == (right / "sub" / "added.txt").read_bytes()


def test_r_cmpe_004_single_file_diff_patch_and_non_ok_notices(tmp_path: Path) -> None:
    """R-CMPE-004/2: Single FileDiffResult unified diff applies via git apply; binary/identical safe."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    left = tmp_path / "sf_l"
    right = tmp_path / "sf_r"
    l_file = _write_text(left / "module.py", "def f():\n    return 1\n")
    r_file = _write_text(right / "module.py", "def f():\n    return 2\n")
    diff_res = cf.compare_text_files(l_file, r_file)
    assert diff_res.status == "ok"

    patch_path = tmp_path / "single.diff"
    exp = ce.export_compare_report(
        patch_path,
        file_result=diff_res,
        options=ce.ExportOptions(fmt="unified_diff", include_inline_diffs=True),
    )
    assert exp.ok is True
    patch_text = patch_path.read_text(encoding="utf-8")
    assert "--- " in patch_text
    assert "+++ " in patch_text
    assert "@@ " in patch_text

    if shutil.which("git") is not None:
        work = tmp_path / "sf_work"
        shutil.copytree(left, work)
        apl = subprocess.run(
            ["git", "-c", "core.autocrlf=false", "apply", str(patch_path)],
            cwd=str(work),
            capture_output=True,
            text=True,
            check=False,
        )
        assert apl.returncode == 0, f"git apply single-file patch failed:\n{apl.stderr}\n{patch_text}"
        assert (work / "module.py").read_bytes() == r_file.read_bytes()

    # Non-ok / identical FileDiffResult emits non-crashing comment notice
    eq_res = cf.compare_text_files(l_file, l_file)
    bin_l = _write_bytes(tmp_path / "b1.bin", b"\x00\x01\x02")
    bin_r = _write_bytes(tmp_path / "b2.bin", b"\x00\x09\x02")
    bin_res = cf.compare_text_files(bin_l, bin_r)

    for res_obj in (eq_res, bin_res):
        text_out, _, embedded, _ = ce.render_compare_unified_diff(
            file_result=res_obj,
            options=ce.ExportOptions(fmt="unified_diff", include_inline_diffs=True),
        )
        assert embedded == 0
        assert "@@ " not in text_out
        assert "\x00" not in text_out
        assert any(ln.startswith("#") for ln in text_out.splitlines())


def test_r_cmpe_004_binary_oversized_and_dir_skip_comments_without_crashing(
    tmp_path: Path,
) -> None:
    """R-CMPE-004/3: T-412 skips binary, oversized, and directory rows with # Skipped: comments."""
    from folio import compare_export as ce

    left = tmp_path / "skip_l"
    right = tmp_path / "skip_r"
    _write_text(left / "good.txt", "old text\n")
    _write_text(right / "good.txt", "new text\n")
    _write_bytes(left / "firmware.bin", b"\x00\x01\x02\x03\x04")
    _write_bytes(right / "firmware.bin", b"\x00\xff\x02\x03\x04")
    _write_text(left / "oversized.txt", "A" * 200 + "\n")
    _write_text(right / "oversized.txt", "B" * 200 + "\n")
    (right / "empty_only_dir").mkdir(parents=True, exist_ok=True)

    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))
    assert folder_res.error is None

    patch_text, _, embedded, skipped = ce.render_compare_unified_diff(
        folder_result=folder_res,
        options=ce.ExportOptions(
            fmt="unified_diff",
            scope="diff_only",
            include_inline_diffs=True,
            max_inline_file_bytes=64,
        ),
    )
    assert "\x00" not in patch_text
    assert embedded == 1
    assert skipped >= 2
    assert "--- a/good.txt" in patch_text
    assert "+++ b/good.txt" in patch_text

    comment_lines = [ln for ln in patch_text.splitlines() if ln.startswith("#")]
    assert any("firmware.bin" in ln and "skip" in ln.lower() for ln in comment_lines)
    assert any("oversized.txt" in ln and "skip" in ln.lower() for ln in comment_lines)


def test_r_cmpe_004_hostile_header_paths_strip_cr_lf_nul_and_c_quote_tabs(
    tmp_path: Path,
) -> None:
    """R-CMPE-004/4: F-4 strips CR/LF/NUL from header paths and C-quotes TAB paths."""
    from folio import compare_export as ce

    f1_l = _write_text(tmp_path / "h1_l.txt", "old1\n")
    f1_r = _write_text(tmp_path / "h1_r.txt", "new1\n")
    f2_l = _write_text(tmp_path / "h2_l.txt", "old2\n")
    f2_r = _write_text(tmp_path / "h2_r.txt", "new2\n")

    rows = (
        FolderCompareRow(
            rel_path="evil\r\n+++ b/pwned\x00.txt",
            status="diff_content",
            phase="chunk-64K",
            left_path=str(f1_l),
            right_path=str(f1_r),
            left_size=f1_l.stat().st_size,
            right_size=f1_r.stat().st_size,
            left_mtime=1700000000.0,
            right_mtime=1700000001.0,
            left_kind="file",
            right_kind="file",
        ),
        FolderCompareRow(
            rel_path="dir/with\ttab.txt",
            status="diff_content",
            phase="chunk-64K",
            left_path=str(f2_l),
            right_path=str(f2_r),
            left_size=f2_l.stat().st_size,
            right_size=f2_r.stat().st_size,
            left_mtime=1700000000.0,
            right_mtime=1700000001.0,
            left_kind="file",
            right_kind="file",
        ),
        FolderCompareRow(
            rel_path="dir/ctrl\x1bname.txt",
            status="right_only",
            phase="meta-0B",
            left_path=None,
            right_path=str(f2_r),
            left_size=None,
            right_size=f2_r.stat().st_size,
            left_mtime=None,
            right_mtime=1700000001.0,
            left_kind=None,
            right_kind="file",
        ),
    )
    folder_res = _make_folder_result(rows)
    patch_text, _, embedded, _ = ce.render_compare_unified_diff(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="unified_diff", scope="diff_only", include_inline_diffs=True),
    )
    assert embedded == 3
    assert "\x00" not in patch_text
    assert "\x1b" not in patch_text  # F-12: C0/ESC bytes C-quoted cleanly in diff --git and +++ headers

    lines = patch_text.splitlines()
    for line in lines:
        assert not line.startswith("+++ b/pwned")
        assert not line.startswith("--- a/pwned")

    tab_headers = [ln for ln in lines if "tab.txt" in ln and ln.startswith(("--- ", "+++ "))]
    assert len(tab_headers) == 2
    for hdr in tab_headers:
        assert "\t" not in hdr
        assert "\\t" in hdr
        assert hdr.startswith(('--- "', '+++ "'))


def test_r_cmpe_004_include_inline_diffs_false_emits_summary_comments_only(
    tmp_path: Path,
) -> None:
    """R-CMPE-004/5: F-4 include_inline_diffs=False emits summary comments only and zero hunks."""
    from folio import compare_export as ce

    left = tmp_path / "ni_l"
    right = tmp_path / "ni_r"
    _write_text(left / "one.txt", "a\n")
    _write_text(right / "one.txt", "b\n")
    _write_text(left / "two.txt", "c\n")
    _write_text(right / "two.txt", "d\n")
    folder_res = compare_folders(left, right, FolderCompareOptions(mode="content"))

    patch_text, rows_exported, embedded, _ = ce.render_compare_unified_diff(
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="unified_diff", scope="diff_only", include_inline_diffs=False),
    )
    assert rows_exported == 2
    assert embedded == 0
    assert "@@ " not in patch_text
    assert any(ln.startswith("#") for ln in patch_text.splitlines())


# ---------------------------------------------------------------------------
# R-CMPE-005: Atomic temp-file write and symlink/special/device-name refusal
# ---------------------------------------------------------------------------


def test_r_cmpe_005_atomic_write_success_overwrite_and_bare_relative_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPE-005/1: T-413 atomic write, overwrite, clean output_path, and bare relative filename (F-3)."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "atomic_out"
    out_dir.mkdir()
    dst = out_dir / "report.html"

    # 1. Fresh write
    res1 = ce.export_compare_report(
        dst,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=False),
    )
    assert res1.ok is True
    assert res1.error is None
    assert res1.output_path == str(dst)
    assert not res1.output_path.startswith("\\\\?\\")
    raw1 = dst.read_bytes()
    assert res1.bytes_written == len(raw1) > 0
    assert list(out_dir.iterdir()) == [dst]

    # 2. Atomic overwrite of existing regular file
    dst.write_bytes(b"OLD_SENTINEL_TO_REPLACE")
    res2 = ce.export_compare_report(
        dst,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="all", include_inline_diffs=False),
    )
    assert res2.ok is True
    raw2 = dst.read_bytes()
    assert b"OLD_SENTINEL_TO_REPLACE" not in raw2
    assert res2.bytes_written == len(raw2) > 0
    assert list(out_dir.iterdir()) == [dst]

    # 3. Bare relative filename ("report.html") via cwd (F-3 hazard #2)
    rel_dir = tmp_path / "bare_rel_cwd"
    rel_dir.mkdir()
    monkeypatch.chdir(rel_dir)
    res3 = ce.export_compare_report(
        "report.html",
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", scope="diff_only", include_inline_diffs=False),
    )
    assert res3.ok is True
    expected_abs = str(rel_dir / "report.html")
    assert res3.output_path == expected_abs
    assert not res3.output_path.startswith("\\\\?\\")
    assert (rel_dir / "report.html").is_file()
    assert res3.bytes_written == len((rel_dir / "report.html").read_bytes()) > 0
    assert list(rel_dir.iterdir()) == [rel_dir / "report.html"]


def test_r_cmpe_005_refuses_regular_and_dangling_symlinks_without_modifying_target(
    tmp_path: Path,
) -> None:
    """R-CMPE-005/2: T-413 refuses regular and dangling symlinks without resolving or touching target (F-3)."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "sym_out"
    out_dir.mkdir()

    target = _write_bytes(tmp_path / "real_target.html", b"TARGET_SENTINEL_DO_NOT_TOUCH")
    reg_link = out_dir / "link_to_target.html"
    missing_target = tmp_path / "nonexistent_target.html"
    dangling_link = out_dir / "dangling_link.html"

    try:
        os.symlink(target, reg_link)
        os.symlink(missing_target, dangling_link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlink creation unavailable on this platform: {exc}")

    # Regular symlink destination must be refused without touching target
    res_reg = ce.export_compare_report(
        reg_link,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_reg.ok is False
    assert res_reg.bytes_written == 0
    assert res_reg.error
    assert target.read_bytes() == b"TARGET_SENTINEL_DO_NOT_TOUCH"
    assert reg_link.is_symlink()

    # Dangling symlink destination must also be refused without creating missing_target
    res_dang = ce.export_compare_report(
        dangling_link,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_dang.ok is False
    assert res_dang.bytes_written == 0
    assert res_dang.error
    assert not missing_target.exists()
    assert dangling_link.is_symlink()
    assert {p.name for p in out_dir.iterdir()} == {reg_link.name, dangling_link.name}


def test_r_cmpe_005_refuses_existing_directory_trailing_separators_and_missing_parent(
    tmp_path: Path,
) -> None:
    """R-CMPE-005/3: Refuses existing dir, trailing '/' or '\\' paths, and missing parent dir (F-3)."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "dir_checks"
    out_dir.mkdir()
    existing_sub = out_dir / "existing_sub"
    existing_sub.mkdir()

    # 1. Existing directory
    res_dir = ce.export_compare_report(
        existing_sub,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_dir.ok is False
    assert res_dir.bytes_written == 0
    assert res_dir.error
    assert existing_sub.is_dir()

    # 2. Non-existent path ending with trailing '/'
    res_fwd = ce.export_compare_report(
        f"{out_dir}/new_dir_intent/",
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_fwd.ok is False
    assert res_fwd.bytes_written == 0
    assert res_fwd.error
    assert not (out_dir / "new_dir_intent").exists()

    # 3. Non-existent path ending with trailing '\'
    res_bwd = ce.export_compare_report(
        f"{out_dir}\\new_dir_bwd\\",
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_bwd.ok is False
    assert res_bwd.bytes_written == 0
    assert res_bwd.error
    assert not (out_dir / "new_dir_bwd").exists()

    # 4. Missing parent directory
    res_parent = ce.export_compare_report(
        out_dir / "missing_parent" / "report.html",
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_parent.ok is False
    assert res_parent.bytes_written == 0
    assert res_parent.error
    assert not (out_dir / "missing_parent").exists()
    assert list(out_dir.iterdir()) == [existing_sub]


def test_r_cmpe_005_refuses_posix_fifo_special_file_without_blocking(tmp_path: Path) -> None:
    """R-CMPE-005/4: T-413 refuses real POSIX os.mkfifo special file immediately without blocking."""
    from folio import compare_export as ce

    if not hasattr(os, "mkfifo"):
        pytest.skip("os.mkfifo is not available on this platform")

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "fifo_out"
    out_dir.mkdir()
    fifo_path = out_dir / "export.fifo"
    os.mkfifo(fifo_path)

    res = ce.export_compare_report(
        fifo_path,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res.ok is False
    assert res.bytes_written == 0
    assert res.error
    assert stat.S_ISFIFO(os.lstat(fifo_path).st_mode)
    assert list(out_dir.iterdir()) == [fifo_path]


def test_r_cmpe_005_refuses_empty_whitespace_nul_and_windows_reserved_device_names(
    tmp_path: Path,
) -> None:
    """R-CMPE-005/5: Refuses empty, whitespace, NUL, and Windows reserved device names."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "bad_paths"
    out_dir.mkdir()

    bad_targets: list[Any] = [
        "",
        "   ",
        "\t\n ",
        123,  # F-12: non-str/Path output_path must be rejected cleanly
        f"{out_dir}/bad\x00.html",
        out_dir / "CON",
        out_dir / "NUL",
        out_dir / "PRN",
        out_dir / "AUX.html",
        out_dir / "COM1.csv",
        out_dir / "lpt9.diff",
    ]
    for target in bad_targets:
        res = ce.export_compare_report(
            target,
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
        )
        _assert_rejected_export(res, ce, out_dir)


def test_r_cmpe_005_atomic_replace_cleanup_reparse_point_and_expanduser_error_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPE-005/6: Verifies sibling os.replace, temp cleanup on error, reparse refusal, expanduser safety."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)

    # A. Pass-through os.replace spy proves atomic sibling temp file + replace
    spy_dir = tmp_path / "spy_atomic"
    spy_dir.mkdir()
    spy_dst = spy_dir / "ok.html"
    real_replace = os.replace
    replace_calls: list[tuple[str, str]] = []

    def _spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        replace_calls.append((os.fspath(src), os.fspath(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _spy_replace)
    res_spy = ce.export_compare_report(
        spy_dst,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_spy.ok is True
    assert len(replace_calls) == 1
    src_path, dst_path = replace_calls[0]
    norm_src = _strip_win_long_prefix(src_path)
    norm_dst = _strip_win_long_prefix(dst_path)
    assert norm_src != norm_dst
    assert os.path.dirname(norm_src) == os.path.dirname(norm_dst)

    # B. Failing os.replace cleans up sibling temp file and preserves original destination bytes
    fail_dir = tmp_path / "fail_replace"
    fail_dir.mkdir()
    fail_dst = _write_bytes(fail_dir / "keep.html", b"ORIGINAL_BYTES_INTACT")
    failed_temps: list[str] = []

    def _fail_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        failed_temps.append(os.fspath(src))
        raise OSError(errno.EACCES, "simulated replace failure")

    monkeypatch.setattr(os, "replace", _fail_replace)
    res_fail = ce.export_compare_report(
        fail_dst,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_fail.ok is False
    assert res_fail.bytes_written == 0
    assert res_fail.error
    assert len(failed_temps) == 1
    assert not os.path.exists(failed_temps[0])
    assert fail_dst.read_bytes() == b"ORIGINAL_BYTES_INTACT"
    assert list(fail_dir.iterdir()) == [fail_dst]
    monkeypatch.setattr(os, "replace", real_replace)

    # C. Mocked NTFS reparse point (0x0400) refused before writing
    rp_dir = tmp_path / "reparse_out"
    rp_dir.mkdir()
    rp_dst = rp_dir / "reparse.html"
    real_lstat = os.lstat

    def _mock_lstat(path: str | os.PathLike[str], *args: Any, **kwargs: Any) -> Any:
        if os.path.normpath(_strip_win_long_prefix(os.fspath(path))) == os.path.normpath(str(rp_dst)):
            return SimpleNamespace(
                st_mode=stat.S_IFREG | 0o644,
                st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT,
            )
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _mock_lstat)
    res_rp = ce.export_compare_report(
        rp_dst,
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    _assert_rejected_export(res_rp, ce, rp_dir)
    monkeypatch.setattr(os, "lstat", real_lstat)

    # D. Path.expanduser raising RuntimeError returns structured error without exception
    def _boom_expanduser(self: Path) -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "expanduser", _boom_expanduser)
    res_tilde = ce.export_compare_report(
        "~/report.html",
        folder_result=folder_res,
        options=ce.ExportOptions(fmt="html", include_inline_diffs=False),
    )
    assert res_tilde.ok is False
    assert res_tilde.bytes_written == 0
    assert res_tilde.error


# ---------------------------------------------------------------------------
# R-CMPE-006: Scope selection, inline-diff byte budget, sanitized naming
# ---------------------------------------------------------------------------


def test_r_cmpe_006_scope_diff_only_versus_all_consistent_across_all_four_formats(
    tmp_path: Path,
) -> None:
    """R-CMPE-006/1: scope='diff_only' vs 'all' consistent across html, markdown, csv, unified_diff."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "scope_out"
    out_dir.mkdir()

    for fmt, ext in ce.FORMAT_EXTENSIONS.items():
        dst_diff = out_dir / f"diff_{fmt}{ext}"
        res_diff = ce.export_compare_report(
            dst_diff,
            folder_result=folder_res,
            options=ce.ExportOptions(fmt=fmt, scope="diff_only", include_inline_diffs=False),
        )
        assert res_diff.ok is True
        assert res_diff.rows_exported == 7
        text_diff = dst_diff.read_text(encoding="utf-8")
        assert "same_tok.txt" not in text_diff
        if fmt != "unified_diff":
            for tok in (
                "diff_content_tok.txt",
                "diff_size_tok.txt",
                "type_clash_tok",
                "left_only_tok.txt",
                "right_only_tok.txt",
                "link_tok.lnk",
                "error_tok.txt",
            ):
                assert tok in text_diff

        dst_all = out_dir / f"all_{fmt}{ext}"
        res_all = ce.export_compare_report(
            dst_all,
            folder_result=folder_res,
            options=ce.ExportOptions(fmt=fmt, scope="all", include_inline_diffs=False),
        )
        assert res_all.ok is True
        assert res_all.rows_exported == 8
        text_all = dst_all.read_text(encoding="utf-8")
        if fmt != "unified_diff":
            assert "same_tok.txt" in text_all


def test_r_cmpe_006_per_file_and_total_utf8_inline_byte_budget_caps_embedding(
    tmp_path: Path,
) -> None:
    """R-CMPE-006/2: Total UTF-8 inline budget, zero budget, per-file cap, and nested max_text_bytes."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    # 1. Total rendered UTF-8 inline budget across 5 changed text files
    left = tmp_path / "bud_l"
    right = tmp_path / "bud_r"
    for i in range(5):
        body_l = "".join(f"file{i}_left_line_{j:02d}_payload_abcdefghij\n" for j in range(20))
        body_r = "".join(f"file{i}_right_line_{j:02d}_payload_klmnopqrst\n" for j in range(20))
        _write_text(left / f"f{i}.txt", body_l)
        _write_text(right / f"f{i}.txt", body_r)

    folder_5 = compare_folders(left, right, FolderCompareOptions(mode="content"))
    assert folder_5.error is None
    assert len(folder_5.rows) == 5

    # Single-file folder used to dynamically measure per-file rendered inline UTF-8 size
    single_l = tmp_path / "one_l"
    single_r = tmp_path / "one_r"
    _write_text(single_l / "f0.txt", (left / "f0.txt").read_text(encoding="utf-8"))
    _write_text(single_r / "f0.txt", (right / "f0.txt").read_text(encoding="utf-8"))
    folder_1 = compare_folders(single_l, single_r, FolderCompareOptions(mode="content"))

    renderers = {
        "html": ce.render_compare_html,
        "markdown": ce.render_compare_markdown,
        "unified_diff": ce.render_compare_unified_diff,
    }
    for fmt, fn in renderers.items():
        # Full default budget embeds all 5 files
        _, _, emb_full, skip_full = fn(
            folder_result=folder_5,
            options=ce.ExportOptions(fmt=fmt, scope="diff_only", include_inline_diffs=True),
        )
        assert emb_full == 5
        assert skip_full == 0

        # Zero total budget embeds 0 and skips all 5
        _, _, emb_zero, skip_zero = fn(
            folder_result=folder_5,
            options=ce.ExportOptions(
                fmt=fmt,
                scope="diff_only",
                include_inline_diffs=True,
                max_total_inline_bytes=0,
            ),
        )
        assert emb_zero == 0
        assert skip_zero == 5

        # Dynamically calibrated budget fits ~1-2 files and skips the rest
        t1_on, _, e1, _ = fn(
            folder_result=folder_1,
            options=ce.ExportOptions(fmt=fmt, scope="diff_only", include_inline_diffs=True),
        )
        t1_off, _, _, _ = fn(
            folder_result=folder_1,
            options=ce.ExportOptions(fmt=fmt, scope="diff_only", include_inline_diffs=False),
        )
        assert e1 == 1
        one_file_delta = max(64, len(t1_on.encode("utf-8")) - len(t1_off.encode("utf-8")))
        budget = int(one_file_delta * 2.2)

        _, _, emb_cap, skip_cap = fn(
            folder_result=folder_5,
            options=ce.ExportOptions(
                fmt=fmt,
                scope="diff_only",
                include_inline_diffs=True,
                max_total_inline_bytes=budget,
            ),
        )
        assert 1 <= emb_cap < 5, f"{fmt}: expected partial embedding under budget={budget}, got {emb_cap}"
        assert skip_cap >= 1
        assert emb_cap + skip_cap == 5

    # 2. Per-file cap (max_inline_file_bytes) and nested diff_options.max_text_bytes ceiling
    pf_l = tmp_path / "pf_l"
    pf_r = tmp_path / "pf_r"
    _write_text(pf_l / "small.txt", "small old\n")
    _write_text(pf_r / "small.txt", "small new\n")
    _write_text(pf_l / "large.txt", "L" * 300 + "\n")
    _write_text(pf_r / "large.txt", "R" * 300 + "\n")
    pf_res = compare_folders(pf_l, pf_r, FolderCompareOptions(mode="content"))

    _, _, emb_pf, skip_pf = ce.render_compare_html(
        folder_result=pf_res,
        options=ce.ExportOptions(
            fmt="html",
            scope="diff_only",
            include_inline_diffs=True,
            max_inline_file_bytes=80,
        ),
    )
    assert emb_pf == 1
    assert skip_pf == 1

    _, _, emb_nested, skip_nested = ce.render_compare_html(
        folder_result=pf_res,
        options=ce.ExportOptions(
            fmt="html",
            scope="diff_only",
            include_inline_diffs=True,
            max_inline_file_bytes=10_000,
            diff_options=cf.FileDiffOptions(max_text_bytes=80),
        ),
    )
    assert emb_nested == 1
    assert skip_nested == 1


def test_r_cmpe_006_suggest_export_filename_deterministic_splits_slashes_and_sanitizes_timestamp() -> None:
    """R-CMPE-006/3: T-408 deterministic naming, / and \\ splitting, traversal and timestamp sanitization (F-7)."""
    from folio import compare_export as ce

    # Exact T-408 example from graph.md
    assert (
        ce.suggest_export_filename("/rel/EV_V41", "/rel/EV_V42", "html", timestamp="20261214")
        == "compare_EV_V41_vs_EV_V42_20261214.html"
    )

    # Cross-platform splitting across both \ and / with trailing slashes
    assert (
        ce.suggest_export_filename(
            "C:\\Projects\\EV_V41\\",
            "/mnt/share/EV_V42/",
            "markdown",
            timestamp="20261214_103000",
        )
        == "compare_EV_V41_vs_EV_V42_20261214_103000.md"
    )

    # Hostile traversal and control chars in roots AND caller-supplied timestamp (F-7)
    hostile = ce.suggest_export_filename(
        "../../etc/..evil\r\n",
        "C:\\a\\..\\..\\bad;name",
        "html",
        timestamp="../../evil\r\n\x00;rm",
    )
    assert "/" not in hostile
    assert "\\" not in hostile
    assert ".." not in hostile
    assert "\r" not in hostile
    assert "\n" not in hostile
    assert "\x00" not in hostile
    assert ";" not in hostile
    assert re.fullmatch(r"[A-Za-z0-9._-]+", hostile) is not None
    assert hostile.startswith("compare_")
    assert hostile.endswith(".html")

    # Empty-after-sanitization timestamp and timestamp=None both fall back to UTC YYYYMMDD_HHMMSS
    for ts_arg in (None, "../../../\r\n"):
        auto_name = ce.suggest_export_filename("/rel/left_a", "/rel/right_b", "html", timestamp=ts_arg)
        assert re.fullmatch(r"compare_left_a_vs_right_b_\d{8}_\d{6}\.html", auto_name) is not None

    # 32-char cap on left slug, right slug, and timestamp
    capped = ce.suggest_export_filename(
        "/" + "A" * 100,
        "/" + "B" * 100,
        "html",
        timestamp="9" * 100,
    )
    assert "A" * 33 not in capped
    assert "B" * 33 not in capped
    assert "9" * 33 not in capped
    assert len(capped) <= len("compare_") + 32 + len("_vs_") + 32 + len("_") + 32 + len(".html")


def test_r_cmpe_006_suggest_export_filename_empty_root_and_device_name_fallbacks() -> None:
    """R-CMPE-006/4: F-7 falls back to 'left'/'right' on empty/root/dot-only paths and reserved device names."""
    from folio import compare_export as ce

    for left_in, right_in in (
        ("/", "C:\\"),
        ("", "..."),
        ("../../..", "..\\..\\.."),
        ("/tmp/CON", "C:\\dir\\NUL"),
        ("/x/aux", "/y/COM1"),
        ("/x/lpt9", "/y/PRN"),
    ):
        name = ce.suggest_export_filename(left_in, right_in, "html", timestamp="20261214")
        assert name == "compare_left_vs_right_20261214.html", (
            f"Unexpected fallback for ({left_in!r}, {right_in!r}): {name!r}"
        )


def test_r_cmpe_006_suggest_export_filename_format_extensions_and_unknown_fallback() -> None:
    """R-CMPE-006/5: Maps all 4 canonical formats to extensions and unknown formats to '.txt'."""
    from folio import compare_export as ce

    for fmt, ext in ce.FORMAT_EXTENSIONS.items():
        name = ce.suggest_export_filename("/a/L", "/b/R", fmt, timestamp="20261214")
        assert name == f"compare_L_vs_R_20261214{ext}"

    for unknown_fmt in ("bogus", "", "pdf", "HTML"):
        name = ce.suggest_export_filename("/a/L", "/b/R", unknown_fmt, timestamp="20261214")
        assert name == "compare_L_vs_R_20261214.txt"


# ---------------------------------------------------------------------------
# R-CMPE-007: Invalid export format, scope, dual-source, and budget rejection
# ---------------------------------------------------------------------------


def test_r_cmpe_007_rejects_unknown_export_format_with_zero_disk_writes(tmp_path: Path) -> None:
    """R-CMPE-007/1: T-413 unknown export format returns ExportResult(ok=False) with zero disk writes."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "rej_fmt"
    out_dir.mkdir()

    for bad_fmt in ("bogus", "", "HTML", "xml", 123):
        res = ce.export_compare_report(
            out_dir / "should_not_exist.out",
            folder_result=folder_res,
            options=ce.ExportOptions(fmt=bad_fmt),  # type: ignore[arg-type]
        )
        _assert_rejected_export(res, ce, out_dir)


def test_r_cmpe_007_rejects_unknown_scope_and_non_bool_include_inline_diffs(
    tmp_path: Path,
) -> None:
    """R-CMPE-007/2: Unknown scope and non-bool include_inline_diffs rejected with zero disk writes."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "rej_scope"
    out_dir.mkdir()

    for bad_scope in ("bogus", "", "DIFF_ONLY", "same", None):
        res = ce.export_compare_report(
            out_dir / "bad_scope.html",
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", scope=bad_scope),  # type: ignore[arg-type]
        )
        _assert_rejected_export(res, ce, out_dir)

    for bad_inline in (1, 0, "yes", None):
        res = ce.export_compare_report(
            out_dir / "bad_inline.html",
            folder_result=folder_res,
            options=ce.ExportOptions(
                fmt="html",
                include_inline_diffs=bad_inline,  # type: ignore[arg-type]
            ),
        )
        _assert_rejected_export(res, ce, out_dir)


def test_r_cmpe_007_rejects_negative_oversized_and_bool_inline_budgets(tmp_path: Path) -> None:
    """R-CMPE-007/3: Negative, oversized (> MAX_INLINE_BUDGET_CAP), bool, and non-int budgets rejected."""
    from folio import compare_export as ce

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "rej_budget"
    out_dir.mkdir()

    invalid_budgets: list[Any] = [-1, -100, ce.MAX_INLINE_BUDGET_CAP + 1, True, False, 1.5, "100"]
    for bad_val in invalid_budgets:
        res_file = ce.export_compare_report(
            out_dir / "bad_file_budget.html",
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", max_inline_file_bytes=bad_val),
        )
        _assert_rejected_export(res_file, ce, out_dir)

        res_total = ce.export_compare_report(
            out_dir / "bad_total_budget.html",
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", max_total_inline_bytes=bad_val),
        )
        _assert_rejected_export(res_total, ce, out_dir)


def test_r_cmpe_007_rejects_invalid_nested_diff_options_and_bad_options_type(
    tmp_path: Path,
) -> None:
    """R-CMPE-007/4: Invalid nested FileDiffOptions and non-ExportOptions rejected with zero writes."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    folder_res = _make_eight_status_folder_result(tmp_path)
    out_dir = tmp_path / "rej_nested"
    out_dir.mkdir()

    bad_diff_opts: list[Any] = [
        cf.FileDiffOptions(max_text_bytes=0),
        cf.FileDiffOptions(max_text_bytes=-10),
        cf.FileDiffOptions(max_text_bytes=True),
        cf.FileDiffOptions(context_lines=-1),
        cf.FileDiffOptions(context_lines=cf.MAX_UNIFIED_CONTEXT + 1),
        cf.FileDiffOptions(max_intraline_chars=0),
        "not_a_diff_options",
    ]
    for bad_do in bad_diff_opts:
        res = ce.export_compare_report(
            out_dir / "bad_diff_opts.html",
            folder_result=folder_res,
            options=ce.ExportOptions(fmt="html", diff_options=bad_do),
        )
        _assert_rejected_export(res, ce, out_dir)

    for bad_opts in ("not_export_options", 42, {"fmt": "html"}):
        res = ce.export_compare_report(
            out_dir / "bad_opts.html",
            folder_result=folder_res,
            options=bad_opts,  # type: ignore[arg-type]
        )
        _assert_rejected_export(res, ce, out_dir)


def test_r_cmpe_007_rejects_missing_source_dual_source_and_csv_with_file_result(
    tmp_path: Path,
) -> None:
    """R-CMPE-007/5: T-413 missing source, dual source (F-6), and csv with file_result only rejected."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    folder_res = _make_eight_status_folder_result(tmp_path)
    f_l = _write_text(tmp_path / "src_l.txt", "a\n")
    f_r = _write_text(tmp_path / "src_r.txt", "b\n")
    file_res = cf.compare_text_files(f_l, f_r)

    out_dir = tmp_path / "rej_src"
    out_dir.mkdir()

    # 1. Missing source (both None)
    res_none = ce.export_compare_report(
        out_dir / "none.html",
        folder_result=None,
        file_result=None,
        options=ce.ExportOptions(fmt="html"),
    )
    _assert_rejected_export(res_none, ce, out_dir)

    # 2. Dual source (both provided simultaneously) across all formats
    for fmt, ext in ce.FORMAT_EXTENSIONS.items():
        res_dual = ce.export_compare_report(
            out_dir / f"dual_{fmt}{ext}",
            folder_result=folder_res,
            file_result=file_res,
            options=ce.ExportOptions(fmt=fmt),
        )
        _assert_rejected_export(res_dual, ce, out_dir)

    # 3. fmt="csv" with file_result only (CSV requires FolderCompareResult)
    res_csv_file = ce.export_compare_report(
        out_dir / "file_only.csv",
        folder_result=None,
        file_result=file_res,
        options=ce.ExportOptions(fmt="csv"),
    )
    _assert_rejected_export(res_csv_file, ce, out_dir)


def test_r_cmpe_007_rejected_exports_never_modify_existing_file_or_leave_temp_files(
    tmp_path: Path,
) -> None:
    """R-CMPE-007/6: Rejected exports targeting an existing file leave bytes untouched and zero temps."""
    from folio import compare_export as ce
    from folio import compare_file as cf

    folder_res = _make_eight_status_folder_result(tmp_path)
    f_l = _write_text(tmp_path / "ex_l.txt", "old\n")
    f_r = _write_text(tmp_path / "ex_r.txt", "new\n")
    file_res = cf.compare_text_files(f_l, f_r)

    out_dir = tmp_path / "existing_guard"
    out_dir.mkdir()
    sentinel = b"EXISTING_REPORT_MUST_STAY_UNTOUCHED"
    existing = _write_bytes(out_dir / "existing.html", sentinel)

    rejected_calls = [
        dict(folder_result=folder_res, file_result=None, options=ce.ExportOptions(fmt="bogus")),
        dict(folder_result=folder_res, file_result=file_res, options=ce.ExportOptions(fmt="html")),
        dict(folder_result=None, file_result=None, options=ce.ExportOptions(fmt="html")),
        dict(
            folder_result=folder_res,
            file_result=None,
            options=ce.ExportOptions(fmt="html", max_total_inline_bytes=-5),
        ),
        dict(folder_result=None, file_result=file_res, options=ce.ExportOptions(fmt="csv")),
    ]
    for kwargs in rejected_calls:
        res = ce.export_compare_report(existing, **kwargs)
        _assert_rejected_export(res, ce, out_dir, expected_entries={existing.name})
        assert existing.read_bytes() == sentinel
