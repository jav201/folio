"""Atomic compare report exporters (HTML, Markdown, CSV, and Unified Diff).

Zero UI/Textual/Rich imports: pure stdlib + ``folio.fs_safe`` +
``folio.compare_folder`` + ``folio.compare_file`` only.

Provides offline XSS-safe HTML side-by-side reports, escaped Markdown reports
with dynamically sized code fences, RFC-4180 CSV exports with CWE-1236 formula
neutralization, ``git apply``-compatible unified patch generation, deterministic
sanitized export naming, and atomic symlink-refusing file writes.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import errno
import html
import io
import os
from pathlib import Path
import re
import stat
import tempfile

from folio import compare_file
from folio.compare_file import (
    MAX_INTRALINE_CHARS_CAP,
    MAX_TEXT_BYTES_CAP,
    MAX_UNIFIED_CONTEXT,
    FileDiffOptions,
    FileDiffResult,
)
from folio.compare_folder import (
    DIFF_STATUSES,
    FolderCompareResult,
    FolderCompareRow,
    _NonRegularFileError,
    _SYMLINK_ERRNOS,
    _is_reparse_point,
    _is_strict_int,
    _open_regular_file,
    _read_exact,
    _sanitize_error_text,
)
from folio.fs_safe import is_valid_path_input, to_native_path

VALID_EXPORT_FORMATS: frozenset[str] = frozenset({"html", "markdown", "csv", "unified_diff"})
VALID_EXPORT_SCOPES: frozenset[str] = frozenset({"diff_only", "all"})
FORMAT_EXTENSIONS: dict[str, str] = {
    "html": ".html",
    "markdown": ".md",
    "csv": ".csv",
    "unified_diff": ".diff",
}
DEFAULT_MAX_INLINE_FILE_BYTES: int = 1024 * 1024
DEFAULT_MAX_TOTAL_INLINE_BYTES: int = 8 * 1024 * 1024
MAX_INLINE_BUDGET_CAP: int = 64 * 1024 * 1024
CSV_COLUMNS: tuple[str, ...] = (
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

_WINDOWS_RESERVED_DEVICES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_CSV_FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r", "\n")
_STRICT_EOL_RE = re.compile(r"\r\n|\n|\r")
_PATH_SPLIT_RE = re.compile(r"[/\\]+")
_SLUG_DISALLOWED_RE = re.compile(r"[^A-Za-z0-9._-]+")
_TS_DISALLOWED_RE = re.compile(r"[^A-Za-z0-9_-]+")
_UNDERSCORE_RUN_RE = re.compile(r"_+")
_BACKTICK_RUN_RE = re.compile(r"`+")
_WRITE_CHUNK_BYTES: int = 65536

_COUNT_KEYS: tuple[str, ...] = (
    "all",
    "diff",
    "diff_size",
    "diff_content",
    "type_mismatch",
    "left_only",
    "right_only",
    "same",
    "link",
    "error",
)

__all__ = [
    "VALID_EXPORT_FORMATS",
    "VALID_EXPORT_SCOPES",
    "FORMAT_EXTENSIONS",
    "DEFAULT_MAX_INLINE_FILE_BYTES",
    "DEFAULT_MAX_TOTAL_INLINE_BYTES",
    "MAX_INLINE_BUDGET_CAP",
    "CSV_COLUMNS",
    "ExportOptions",
    "ExportResult",
    "suggest_export_filename",
    "render_compare_html",
    "render_compare_markdown",
    "render_compare_csv",
    "render_compare_unified_diff",
    "export_compare_report",
]


@dataclass(frozen=True, slots=True)
class ExportOptions:
    """Immutable configuration contract for compare report export."""

    fmt: str = "html"
    scope: str = "diff_only"
    include_inline_diffs: bool = True
    max_inline_file_bytes: int = DEFAULT_MAX_INLINE_FILE_BYTES
    max_total_inline_bytes: int = DEFAULT_MAX_TOTAL_INLINE_BYTES
    diff_options: FileDiffOptions | None = None


@dataclass(frozen=True, slots=True)
class ExportResult:
    """Immutable outcome of an atomic compare report export."""

    ok: bool
    fmt: str
    output_path: str
    bytes_written: int
    rows_exported: int
    inline_diffs_embedded: int
    inline_diffs_skipped: int
    error: str | None = None


def _is_windows_reserved_device_name(name: str) -> bool:
    """Return True when basename matches a Windows reserved device name."""
    if not name:
        return False
    base = name.rstrip(" .")
    if not base:
        return False
    stem = base.split(":", 1)[0].split(".", 1)[0].rstrip(" ").upper()
    return stem in _WINDOWS_RESERVED_DEVICES


def _sanitize_root_slug(root: str | Path | None, fallback: str) -> str:
    """Extract and sanitize the final path segment into a safe filename slug."""
    raw = "" if root is None else str(root).strip()
    if not raw:
        return fallback
    if raw.lower().startswith("\\\\?\\unc\\"):
        raw = raw[8:]
    elif raw.startswith(("\\\\?\\", "\\\\.\\")):
        raw = raw[4:]
    if len(raw) >= 2 and raw[0].isascii() and raw[0].isalpha() and raw[1] == ":":
        raw = raw[2:]
    parts = [seg for seg in _PATH_SPLIT_RE.split(raw) if seg]
    if not parts:
        return fallback
    slug = _SLUG_DISALLOWED_RE.sub("_", parts[-1])
    while ".." in slug:
        slug = slug.replace("..", "_")
    slug = _UNDERSCORE_RUN_RE.sub("_", slug).strip("._")
    slug = slug[:32].strip("._")
    if not slug or _is_windows_reserved_device_name(slug):
        return fallback
    return slug


def _sanitize_timestamp(timestamp: str | None) -> str:
    """Sanitize a caller timestamp to [A-Za-z0-9_-] or fall back to UTC timestamp."""
    if timestamp is not None:
        raw = str(timestamp)
        cleaned = _TS_DISALLOWED_RE.sub("_", raw)
        cleaned = _UNDERSCORE_RUN_RE.sub("_", cleaned).strip("_")
        cleaned = cleaned[:32].strip("_")
        if cleaned:
            return cleaned
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def suggest_export_filename(
    left_root: str,
    right_root: str,
    fmt: str = "html",
    *,
    timestamp: str | None = None,
) -> str:
    """Build a sanitized deterministic default export filename without traversal."""
    left_slug = _sanitize_root_slug(left_root, "left")
    right_slug = _sanitize_root_slug(right_root, "right")
    ts = _sanitize_timestamp(timestamp)
    ext = FORMAT_EXTENSIONS.get(fmt, ".txt") if isinstance(fmt, str) else ".txt"
    return f"compare_{left_slug}_vs_{right_slug}_{ts}{ext}"


def _validate_diff_options(diff_options: FileDiffOptions) -> str | None:
    """Validate nested FileDiffOptions strictly; return error string or None."""
    if not isinstance(diff_options, FileDiffOptions):
        return "Invalid diff_options: expected FileDiffOptions or None"
    if not isinstance(diff_options.ignore_whitespace, bool):
        return "Invalid diff_options.ignore_whitespace: expected bool"
    if not isinstance(diff_options.ignore_case, bool):
        return "Invalid diff_options.ignore_case: expected bool"
    if not isinstance(diff_options.ignore_eol, bool):
        return "Invalid diff_options.ignore_eol: expected bool"
    if not isinstance(diff_options.follow_symlinks, bool):
        return "Invalid diff_options.follow_symlinks: expected bool"
    if not _is_strict_int(diff_options.max_text_bytes) or not (
        1 <= diff_options.max_text_bytes <= MAX_TEXT_BYTES_CAP
    ):
        return _sanitize_error_text(
            f"Invalid diff_options.max_text_bytes: {diff_options.max_text_bytes!r}; "
            f"expected integer in 1..{MAX_TEXT_BYTES_CAP}"
        )
    if not _is_strict_int(diff_options.max_intraline_chars) or not (
        1 <= diff_options.max_intraline_chars <= MAX_INTRALINE_CHARS_CAP
    ):
        return _sanitize_error_text(
            f"Invalid diff_options.max_intraline_chars: {diff_options.max_intraline_chars!r}; "
            f"expected integer in 1..{MAX_INTRALINE_CHARS_CAP}"
        )
    if not _is_strict_int(diff_options.context_lines) or not (
        0 <= diff_options.context_lines <= MAX_UNIFIED_CONTEXT
    ):
        return _sanitize_error_text(
            f"Invalid diff_options.context_lines: {diff_options.context_lines!r}; "
            f"expected integer in 0..{MAX_UNIFIED_CONTEXT}"
        )
    return None


def _validate_export_options(options: ExportOptions) -> str | None:
    """Validate ExportOptions strictly; return sanitized error string or None."""
    if not isinstance(options, ExportOptions):
        return "Invalid options: expected ExportOptions"
    if not isinstance(options.fmt, str) or options.fmt not in VALID_EXPORT_FORMATS:
        return _sanitize_error_text(
            f"Invalid export format: {options.fmt!r}; expected one of {sorted(VALID_EXPORT_FORMATS)}"
        )
    if not isinstance(options.scope, str) or options.scope not in VALID_EXPORT_SCOPES:
        return _sanitize_error_text(
            f"Invalid export scope: {options.scope!r}; expected one of {sorted(VALID_EXPORT_SCOPES)}"
        )
    if not isinstance(options.include_inline_diffs, bool):
        return "Invalid include_inline_diffs: expected bool"
    if not _is_strict_int(options.max_inline_file_bytes) or not (
        0 <= options.max_inline_file_bytes <= MAX_INLINE_BUDGET_CAP
    ):
        return _sanitize_error_text(
            f"Invalid max_inline_file_bytes: {options.max_inline_file_bytes!r}; "
            f"expected integer in 0..{MAX_INLINE_BUDGET_CAP}"
        )
    if not _is_strict_int(options.max_total_inline_bytes) or not (
        0 <= options.max_total_inline_bytes <= MAX_INLINE_BUDGET_CAP
    ):
        return _sanitize_error_text(
            f"Invalid max_total_inline_bytes: {options.max_total_inline_bytes!r}; "
            f"expected integer in 0..{MAX_INLINE_BUDGET_CAP}"
        )
    if options.diff_options is not None:
        return _validate_diff_options(options.diff_options)
    return None


def _validate_export_source(
    *,
    folder_result: FolderCompareResult | None,
    file_result: FileDiffResult | None,
    require_folder: bool = False,
) -> str | None:
    """Ensure exactly one valid compare source is supplied."""
    if folder_result is None and file_result is None:
        return "Missing export source: provide either folder_result or file_result"
    if folder_result is not None and file_result is not None:
        return "Ambiguous export source: provide folder_result or file_result, not both"
    if folder_result is not None and not isinstance(folder_result, FolderCompareResult):
        return "Invalid folder_result: expected FolderCompareResult"
    if file_result is not None and not isinstance(file_result, FileDiffResult):
        return "Invalid file_result: expected FileDiffResult"
    if require_folder and folder_result is None:
        return "CSV export requires folder_result"
    return None


def _resolve_options_and_source(
    *,
    folder_result: FolderCompareResult | None,
    file_result: FileDiffResult | None,
    options: ExportOptions | None,
    require_folder: bool = False,
) -> ExportOptions:
    """Validate render inputs and raise ValueError on contract violations."""
    opts = ExportOptions() if options is None else options
    opt_err = _validate_export_options(opts)
    if opt_err is not None:
        raise ValueError(opt_err)
    src_err = _validate_export_source(
        folder_result=folder_result,
        file_result=file_result,
        require_folder=require_folder,
    )
    if src_err is not None:
        raise ValueError(src_err)
    return opts


def _select_folder_rows(
    folder_result: FolderCompareResult,
    scope: str,
) -> tuple[FolderCompareRow, ...]:
    """Select folder rows matching the requested scope (diff_only selects status != 'same')."""
    if scope == "all":
        return tuple(folder_result.rows)
    return tuple(row for row in folder_result.rows if row.status != "same")


def _folder_summary_counts(folder_result: FolderCompareResult) -> dict[str, int]:
    """Return canonical summary counts, computing from rows if result.counts is empty."""
    if folder_result.counts:
        return {k: int(folder_result.counts.get(k, 0)) for k in _COUNT_KEYS}
    counts = {k: 0 for k in _COUNT_KEYS}
    counts["all"] = len(folder_result.rows)
    for row in folder_result.rows:
        if row.status in counts:
            counts[row.status] += 1
        if row.status in DIFF_STATUSES:
            counts["diff"] += 1
    return counts


def _format_utc_iso8601(ts: float | None) -> str:
    """Format a POSIX timestamp as UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ) or empty string."""
    if ts is None or isinstance(ts, bool):
        return ""
    try:
        dt = datetime.fromtimestamp(float(ts), tz=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OSError, OverflowError, ValueError, TypeError):
        return ""


def _build_inline_diff_options(options: ExportOptions) -> tuple[FileDiffOptions | None, int]:
    """Return (inline FileDiffOptions or None if per-file cap is 0, effective_max_bytes)."""
    base = options.diff_options if options.diff_options is not None else FileDiffOptions()
    effective_max = min(base.max_text_bytes, options.max_inline_file_bytes)
    if effective_max <= 0:
        return (None, 0)
    return (
        FileDiffOptions(
            ignore_whitespace=base.ignore_whitespace,
            ignore_case=base.ignore_case,
            ignore_eol=base.ignore_eol,
            max_text_bytes=effective_max,
            max_intraline_chars=base.max_intraline_chars,
            context_lines=base.context_lines,
            follow_symlinks=False,
        ),
        effective_max,
    )


def _decode_text_bytes(raw: bytes) -> str:
    """Decode UTF-8 strictly (UTF-8 BOM stripped only when UTF-8 succeeds), fallback latin-1."""
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("latin-1")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _split_lines_strict(text: str) -> tuple[list[str], bool]:
    """Split text strictly on CRLF, LF, or CR without splitting on form-feed or NEL."""
    if not text:
        return ([], True)
    lines: list[str] = []
    pos = 0
    n = len(text)
    has_trailing_nl = False
    for match in _STRICT_EOL_RE.finditer(text):
        lines.append(text[pos : match.start()])
        pos = match.end()
        if pos == n:
            has_trailing_nl = True
    if pos < n:
        lines.append(text[pos:])
        has_trailing_nl = False
    return (lines, has_trailing_nl)


def _read_regular_file_bounded(path: str, max_bytes: int) -> tuple[bytes | None, str | None]:
    """Open and read a regular file descriptor-safely under max_bytes; return (bytes, skip_reason)."""
    if not is_valid_path_input(path):
        return (None, "invalid path")
    if max_bytes <= 0:
        return (None, "exceeds per-file inline byte budget")
    fh = None
    try:
        fh, st = _open_regular_file(path, follow_symlinks=False)
        if st.st_size > max_bytes:
            return (None, "oversized")
        raw = _read_exact(fh, max_bytes + 1)
        if len(raw) > max_bytes:
            return (None, "oversized")
        if b"\x00" in raw:
            return (None, "binary")
        return (raw, None)
    except _NonRegularFileError:
        return (None, "special file")
    except OSError as exc:
        if exc.errno in _SYMLINK_ERRNOS:
            return (None, "symlink")
        return (None, _sanitize_error_text(exc) or "read error")
    finally:
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass


def _render_html_highlighted_line(
    text: str,
    spans: tuple[tuple[int, int], ...],
    mark_class: str,
) -> str:
    """Slice raw intra-line spans BEFORE HTML escaping so entities are never split."""
    if not spans:
        return html.escape(text, quote=True)
    parts: list[str] = []
    cursor = 0
    n = len(text)
    for start, end in spans:
        s = max(cursor, min(start, n))
        e = max(s, min(end, n))
        if s > cursor:
            parts.append(html.escape(text[cursor:s], quote=True))
        if e > s:
            parts.append(
                f'<mark class="{mark_class}">{html.escape(text[s:e], quote=True)}</mark>'
            )
        cursor = e
    if cursor < n:
        parts.append(html.escape(text[cursor:], quote=True))
    return "".join(parts)


def _render_html_file_diff_table(
    file_result: FileDiffResult,
    *,
    max_intraline_chars: int,
) -> str:
    """Render a side-by-side HTML table for an ok FileDiffResult."""
    rows_html: list[str] = [
        '<table class="diff-table"><thead><tr>'
        '<th class="ln">L#</th><th>Left</th>'
        '<th class="ln">R#</th><th>Right</th>'
        "</tr></thead><tbody>"
    ]
    for line in file_result.lines:
        kind = line.kind if line.kind in {"equal", "replace", "delete", "insert"} else "equal"
        l_no = "" if line.left_lineno is None else str(line.left_lineno)
        r_no = "" if line.right_lineno is None else str(line.right_lineno)
        if kind == "replace":
            left_spans, right_spans = compare_file.compute_intraline_spans(
                line.left_text,
                line.right_text,
                max_chars=max_intraline_chars,
            )
            l_html = _render_html_highlighted_line(line.left_text, left_spans, "hl-del")
            r_html = _render_html_highlighted_line(line.right_text, right_spans, "hl-ins")
        else:
            l_html = html.escape(line.left_text, quote=True)
            r_html = html.escape(line.right_text, quote=True)
        rows_html.append(
            f'<tr class="diff-{kind}">'
            f'<td class="ln">{l_no}</td><td class="code"><pre>{l_html}</pre></td>'
            f'<td class="ln">{r_no}</td><td class="code"><pre>{r_html}</pre></td>'
            "</tr>"
        )
    rows_html.append("</tbody></table>")
    return "".join(rows_html)


_HTML_CSS: str = """
:root {
  --bg: #0f1419;
  --panel: #161d26;
  --border: #2a3441;
  --text: #e6edf3;
  --muted: #8b949e;
  --del-bg: #3b1c22;
  --del-hl: #7c2633;
  --ins-bg: #173322;
  --ins-hl: #23663c;
  --rep-bg: #2e2617;
  --err-bg: #3d1c1c;
  --skip-bg: #1f2937;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 24px;
  background: var(--bg);
  color: var(--text);
  font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  line-height: 1.45;
}
h1, h2, h3 { margin: 0 0 12px 0; font-weight: 600; }
h1 { font-size: 1.4rem; }
h2 { font-size: 1.1rem; margin-top: 24px; }
h3 { font-size: 0.98rem; margin-top: 16px; }
.meta {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 12px 16px;
  margin-bottom: 16px;
  font-size: 0.9rem;
}
.meta dt { color: var(--muted); font-weight: 600; display: inline; }
.meta dd { margin: 0 16px 0 6px; display: inline; word-break: break-all; }
.summary { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
.badge {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 4px 10px;
  font-size: 0.85rem;
}
.notice {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 10px 14px;
  margin: 10px 0;
  font-size: 0.9rem;
}
.notice-error { background: var(--err-bg); border-color: #8b3a3a; }
.notice-skip { background: var(--skip-bg); color: var(--muted); }
.notice-info { background: var(--panel); }
table {
  width: 100%;
  border-collapse: collapse;
  background: var(--panel);
  border: 1px solid var(--border);
  font-size: 0.85rem;
}
th, td {
  border: 1px solid var(--border);
  padding: 5px 8px;
  text-align: left;
  vertical-align: top;
}
th { background: #1c2530; color: var(--muted); font-weight: 600; }
td.num, td.ln {
  text-align: right;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--muted);
  white-space: nowrap;
  width: 1%;
}
td.code { width: 49%; }
td.code pre {
  margin: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  white-space: pre-wrap;
  word-break: break-word;
}
tr.diff-delete td.code:first-of-type { background: var(--del-bg); }
tr.diff-insert td.code:last-of-type { background: var(--ins-bg); }
tr.diff-replace td.code { background: var(--rep-bg); }
mark.hl-del { background: var(--del-hl); color: var(--text); border-radius: 2px; padding: 0 1px; }
mark.hl-ins { background: var(--ins-hl); color: var(--text); border-radius: 2px; padding: 0 1px; }
section.inline-diff { margin-top: 18px; }
""".strip()


def _wrap_html_document(title: str, body: str) -> str:
    """Wrap body content in a standalone offline HTML5 document with zero scripts or external URLs."""
    esc_title = html.escape(title, quote=True)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc_title}</title>\n"
        f"<style>\n{_HTML_CSS}\n</style>\n"
        "</head>\n"
        f"<body>\n{body}\n</body>\n"
        "</html>\n"
    )


def render_compare_html(
    *,
    folder_result: FolderCompareResult | None = None,
    file_result: FileDiffResult | None = None,
    options: ExportOptions | None = None,
) -> tuple[str, int, int, int]:
    """Render a standalone offline XSS-safe HTML side-by-side compare report."""
    opts = _resolve_options_and_source(
        folder_result=folder_result,
        file_result=file_result,
        options=options,
    )
    inline_diff_opts, effective_max_bytes = _build_inline_diff_options(opts)
    base_diff = opts.diff_options if opts.diff_options is not None else FileDiffOptions()
    max_intraline_chars = base_diff.max_intraline_chars

    if file_result is not None:
        return _render_html_single_file(
            file_result,
            opts=opts,
            max_intraline_chars=max_intraline_chars,
        )

    assert folder_result is not None
    selected_rows = _select_folder_rows(folder_result, opts.scope)
    counts = _folder_summary_counts(folder_result)
    parts: list[str] = ["<h1>Folder Comparison Report</h1>"]

    meta_items = [
        ("Left", folder_result.left_root),
        ("Right", folder_result.right_root),
        ("Mode", folder_result.mode),
        ("Scope", opts.scope),
        ("Elapsed", f"{folder_result.elapsed_s:.3f}s"),
        ("Bytes Read", str(folder_result.bytes_read)),
    ]
    if folder_result.truncated:
        meta_items.append(("Truncated", "true"))
    if folder_result.cancelled:
        meta_items.append(("Cancelled", "true"))
    meta_html = "".join(
        f"<dt>{html.escape(k, quote=True)}:</dt><dd>{html.escape(v, quote=True)}</dd>"
        for k, v in meta_items
    )
    parts.append(f'<dl class="meta">{meta_html}</dl>')

    if folder_result.error:
        parts.append(
            f'<div class="notice notice-error"><strong>Error:</strong> '
            f"{html.escape(folder_result.error, quote=True)}</div>"
        )

    badges = [
        f'<span class="badge">all: {counts["all"]}</span>',
        f'<span class="badge">diff: {counts["diff"]}</span>',
        f'<span class="badge">diff_size: {counts["diff_size"]}</span>',
        f'<span class="badge">diff_content: {counts["diff_content"]}</span>',
        f'<span class="badge">type_mismatch: {counts["type_mismatch"]}</span>',
        f'<span class="badge">left_only: {counts["left_only"]}</span>',
        f'<span class="badge">right_only: {counts["right_only"]}</span>',
        f'<span class="badge">same: {counts["same"]}</span>',
        f'<span class="badge">link: {counts["link"]}</span>',
        f'<span class="badge">error: {counts["error"]}</span>',
        f'<span class="badge">exported: {len(selected_rows)}</span>',
    ]
    parts.append(f'<div class="summary">{"".join(badges)}</div>')

    parts.append("<h2>Comparison Entries</h2>")
    parts.append(
        "<table><thead><tr>"
        "<th>Path</th><th>Status</th><th>Phase</th>"
        "<th>Left Size</th><th>Right Size</th>"
        "<th>Left Modified (UTC)</th><th>Right Modified (UTC)</th>"
        "<th>Error</th>"
        "</tr></thead><tbody>"
    )
    for row in selected_rows:
        l_sz = "" if row.left_size is None else str(row.left_size)
        r_sz = "" if row.right_size is None else str(row.right_size)
        l_mt = _format_utc_iso8601(row.left_mtime)
        r_mt = _format_utc_iso8601(row.right_mtime)
        err_txt = "" if not row.error else html.escape(row.error, quote=True)
        parts.append(
            "<tr>"
            f"<td><code>{html.escape(row.rel_path, quote=True)}</code></td>"
            f"<td>{html.escape(row.status, quote=True)}</td>"
            f"<td>{html.escape(row.phase, quote=True)}</td>"
            f'<td class="num">{html.escape(l_sz, quote=True)}</td>'
            f'<td class="num">{html.escape(r_sz, quote=True)}</td>'
            f"<td>{html.escape(l_mt, quote=True)}</td>"
            f"<td>{html.escape(r_mt, quote=True)}</td>"
            f"<td>{err_txt}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")

    embedded = 0
    skipped = 0
    used_inline_bytes = 0
    budget_exhausted = opts.max_total_inline_bytes == 0

    if opts.include_inline_diffs:
        changed_rows = [
            row for row in selected_rows if row.status in {"diff_size", "diff_content"}
        ]
        if changed_rows:
            parts.append("<h2>Inline File Diffs</h2>")
        for row in changed_rows:
            esc_rel = html.escape(row.rel_path, quote=True)
            skip_reason: str | None = None
            if row.is_dir:
                skip_reason = "directory"
            elif row.is_link:
                skip_reason = "symlink"
            elif row.is_binary_hint:
                skip_reason = "binary"
            elif not row.left_path or not row.right_path:
                skip_reason = "missing path"
            elif inline_diff_opts is None or effective_max_bytes <= 0:
                skip_reason = "exceeds per-file inline byte budget"
            elif (row.left_size is not None and row.left_size > effective_max_bytes) or (
                row.right_size is not None and row.right_size > effective_max_bytes
            ):
                skip_reason = "oversized"
            elif budget_exhausted or used_inline_bytes >= opts.max_total_inline_bytes:
                budget_exhausted = True
                skip_reason = "total inline byte budget exceeded"

            if skip_reason is not None:
                skipped += 1
                parts.append(
                    f'<div class="notice notice-skip">Skipped <code>{esc_rel}</code> '
                    f"({html.escape(skip_reason, quote=True)})</div>"
                )
                continue

            assert inline_diff_opts is not None
            assert row.left_path is not None and row.right_path is not None
            fres = compare_file.compare_text_files(
                row.left_path,
                row.right_path,
                inline_diff_opts,
            )
            if fres.status != "ok":
                skipped += 1
                detail = fres.status if not fres.error else f"{fres.status}: {fres.error}"
                parts.append(
                    f'<div class="notice notice-skip">Skipped <code>{esc_rel}</code> '
                    f"({html.escape(detail, quote=True)})</div>"
                )
                continue

            section_html = (
                '<section class="inline-diff">'
                f"<h3><code>{esc_rel}</code> "
                f"(+{fres.added_lines} / -{fres.deleted_lines} / ~{fres.replaced_lines}, "
                f"{len(fres.hunks)} hunks)</h3>"
                f"{_render_html_file_diff_table(fres, max_intraline_chars=max_intraline_chars)}"
                "</section>"
            )
            block_bytes = len(section_html.encode("utf-8"))
            if used_inline_bytes + block_bytes > opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                parts.append(
                    f'<div class="notice notice-skip">Skipped <code>{esc_rel}</code> '
                    "(total inline byte budget exceeded)</div>"
                )
                continue

            used_inline_bytes += block_bytes
            embedded += 1
            parts.append(section_html)

    doc = _wrap_html_document("Folio Folder Comparison Report", "\n".join(parts))
    return (doc, len(selected_rows), embedded, skipped)


def _render_html_single_file(
    file_result: FileDiffResult,
    *,
    opts: ExportOptions,
    max_intraline_chars: int,
) -> tuple[str, int, int, int]:
    """Render a standalone offline HTML report for a single FileDiffResult."""
    parts: list[str] = ["<h1>File Comparison Report</h1>"]
    meta_items = [
        ("Left", file_result.left_path),
        ("Right", file_result.right_path),
        ("Status", file_result.status),
        ("Left Lines", str(file_result.left_line_count)),
        ("Right Lines", str(file_result.right_line_count)),
        ("Added", str(file_result.added_lines)),
        ("Deleted", str(file_result.deleted_lines)),
        ("Replaced", str(file_result.replaced_lines)),
        ("Hunks", str(len(file_result.hunks))),
        ("Left Encoding", file_result.left_encoding or "n/a"),
        ("Right Encoding", file_result.right_encoding or "n/a"),
        ("Left EOL", file_result.left_eol or "n/a"),
        ("Right EOL", file_result.right_eol or "n/a"),
    ]
    meta_html = "".join(
        f"<dt>{html.escape(k, quote=True)}:</dt><dd>{html.escape(v, quote=True)}</dd>"
        for k, v in meta_items
    )
    parts.append(f'<dl class="meta">{meta_html}</dl>')

    if file_result.error:
        parts.append(
            f'<div class="notice notice-error"><strong>Error:</strong> '
            f"{html.escape(file_result.error, quote=True)}</div>"
        )

    embedded = 0
    skipped = 0
    if file_result.status == "ok":
        if opts.include_inline_diffs:
            parts.append(
                _render_html_file_diff_table(
                    file_result,
                    max_intraline_chars=max_intraline_chars,
                )
            )
            embedded = 1
        else:
            parts.append('<div class="notice notice-info">Inline diff body omitted by options.</div>')
    elif file_result.status == "identical":
        parts.append('<div class="notice notice-info">Files are identical (0 hunks).</div>')
    else:
        skipped = 1
        detail = file_result.status
        if file_result.error:
            detail = f"{detail}: {file_result.error}"
        parts.append(
            '<div class="notice notice-skip">File diff not available '
            f"({html.escape(detail, quote=True)}).</div>"
        )

    doc = _wrap_html_document("Folio File Comparison Report", "\n".join(parts))
    return (doc, len(file_result.lines), embedded, skipped)


def _sanitize_md_inline(text: str) -> str:
    """Strip CR/LF/NUL and escape HTML angle brackets for single-line Markdown metadata."""
    cleaned = text.replace("\x00", "")
    cleaned = cleaned.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    cleaned = cleaned.replace("<", "&lt;").replace(">", "&gt;")
    return cleaned


def _escape_md_table_cell(text: str) -> str:
    """Escape backslashes, pipes, backticks, angle brackets, and newlines in Markdown table cells."""
    s = text.replace("\x00", "")
    s = s.replace("\\", "\\\\")
    s = s.replace("|", "\\|")
    s = s.replace("`", "\\`")
    s = s.replace("<", "&lt;").replace(">", "&gt;")
    s = s.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return s


def _markdown_code_fence(content: str) -> str:
    """Return a backtick fence strictly longer than any backtick run in content."""
    max_run = max((len(m.group(0)) for m in _BACKTICK_RUN_RE.finditer(content)), default=0)
    return "`" * max(3, max_run + 1)


def _markdown_inline_code(text: str) -> str:
    """Wrap sanitized single-line text in an inline Markdown code span safe against backticks."""
    safe = _sanitize_md_inline(text)
    max_run = max((len(m.group(0)) for m in _BACKTICK_RUN_RE.finditer(safe)), default=0)
    delim = "`" * (max_run + 1)
    pad = " " if (safe.startswith("`") or safe.endswith("`")) else ""
    return f"{delim}{pad}{safe}{pad}{delim}"


def render_compare_markdown(
    *,
    folder_result: FolderCompareResult | None = None,
    file_result: FileDiffResult | None = None,
    options: ExportOptions | None = None,
) -> tuple[str, int, int, int]:
    """Render a structured Markdown compare report with escaped tables and dynamic fences."""
    opts = _resolve_options_and_source(
        folder_result=folder_result,
        file_result=file_result,
        options=options,
    )
    inline_diff_opts, effective_max_bytes = _build_inline_diff_options(opts)

    if file_result is not None:
        return _render_markdown_single_file(file_result, opts=opts)

    assert folder_result is not None
    selected_rows = _select_folder_rows(folder_result, opts.scope)
    counts = _folder_summary_counts(folder_result)

    lines: list[str] = [
        "# Folder Comparison Report",
        "",
        f"- **Left:** {_sanitize_md_inline(folder_result.left_root)}",
        f"- **Right:** {_sanitize_md_inline(folder_result.right_root)}",
        f"- **Mode:** {_sanitize_md_inline(folder_result.mode)}",
        f"- **Scope:** {_sanitize_md_inline(opts.scope)}",
        f"- **Elapsed:** {folder_result.elapsed_s:.3f}s",
        f"- **Bytes Read:** {folder_result.bytes_read}",
    ]
    if folder_result.truncated:
        lines.append("- **Truncated:** true")
    if folder_result.cancelled:
        lines.append("- **Cancelled:** true")
    if folder_result.error:
        lines.append(f"- **Error:** {_sanitize_md_inline(folder_result.error)}")

    lines.extend(
        [
            "",
            "## Summary",
            "",
            "| Metric | Count |",
            "| --- | ---: |",
            f"| all | {counts['all']} |",
            f"| diff | {counts['diff']} |",
            f"| diff_size | {counts['diff_size']} |",
            f"| diff_content | {counts['diff_content']} |",
            f"| type_mismatch | {counts['type_mismatch']} |",
            f"| left_only | {counts['left_only']} |",
            f"| right_only | {counts['right_only']} |",
            f"| same | {counts['same']} |",
            f"| link | {counts['link']} |",
            f"| error | {counts['error']} |",
            f"| exported | {len(selected_rows)} |",
            "",
            "## Entries",
            "",
            "| Path | Status | Phase | Left Size | Right Size | Left Modified (UTC) | Right Modified (UTC) | Error |",
            "| --- | --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )

    for row in selected_rows:
        l_sz = "" if row.left_size is None else str(row.left_size)
        r_sz = "" if row.right_size is None else str(row.right_size)
        l_mt = _format_utc_iso8601(row.left_mtime)
        r_mt = _format_utc_iso8601(row.right_mtime)
        err_cell = _escape_md_table_cell(row.error) if row.error else ""
        lines.append(
            f"| {_escape_md_table_cell(row.rel_path)} "
            f"| {_escape_md_table_cell(row.status)} "
            f"| {_escape_md_table_cell(row.phase)} "
            f"| {l_sz} "
            f"| {r_sz} "
            f"| {l_mt} "
            f"| {r_mt} "
            f"| {err_cell} |"
        )

    embedded = 0
    skipped = 0
    used_inline_bytes = 0
    budget_exhausted = opts.max_total_inline_bytes == 0

    if opts.include_inline_diffs:
        changed_rows = [
            row for row in selected_rows if row.status in {"diff_size", "diff_content"}
        ]
        if changed_rows:
            lines.extend(["", "## Inline Diffs", ""])
        for row in changed_rows:
            safe_rel = _sanitize_md_inline(row.rel_path)
            code_rel = _markdown_inline_code(row.rel_path)
            skip_reason: str | None = None
            if row.is_dir:
                skip_reason = "directory"
            elif row.is_link:
                skip_reason = "symlink"
            elif row.is_binary_hint:
                skip_reason = "binary"
            elif not row.left_path or not row.right_path:
                skip_reason = "missing path"
            elif inline_diff_opts is None or effective_max_bytes <= 0:
                skip_reason = "exceeds per-file inline byte budget"
            elif (row.left_size is not None and row.left_size > effective_max_bytes) or (
                row.right_size is not None and row.right_size > effective_max_bytes
            ):
                skip_reason = "oversized"
            elif budget_exhausted or used_inline_bytes >= opts.max_total_inline_bytes:
                budget_exhausted = True
                skip_reason = "total inline byte budget exceeded"

            if skip_reason is not None:
                skipped += 1
                lines.append(f"- Skipped {code_rel} ({_sanitize_md_inline(skip_reason)})")
                continue

            assert inline_diff_opts is not None
            assert row.left_path is not None and row.right_path is not None
            fres = compare_file.compare_text_files(
                row.left_path,
                row.right_path,
                inline_diff_opts,
            )
            if fres.status != "ok":
                skipped += 1
                detail = fres.status if not fres.error else f"{fres.status}: {fres.error}"
                lines.append(f"- Skipped {code_rel} ({_sanitize_md_inline(detail)})")
                continue

            clean_rel = row.rel_path.replace("\r", "").replace("\n", "").replace("\x00", "")
            udiff = compare_file.format_unified_diff(
                fres,
                context_lines=inline_diff_opts.context_lines,
                left_label=f"a/{clean_rel}",
                right_label=f"b/{clean_rel}",
            )
            if not udiff:
                skipped += 1
                lines.append(f"- Skipped {code_rel} (no diff hunks)")
                continue

            diff_body = "\n".join(udiff)
            fence = _markdown_code_fence(diff_body)
            block = f"### {safe_rel}\n\n{fence}diff\n{diff_body}\n{fence}\n"
            block_bytes = len(block.encode("utf-8"))
            if used_inline_bytes + block_bytes > opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                lines.append(f"- Skipped {code_rel} (total inline byte budget exceeded)")
                continue

            used_inline_bytes += block_bytes
            embedded += 1
            lines.append(block)

    content = "\n".join(lines).rstrip("\n") + "\n"
    return (content, len(selected_rows), embedded, skipped)


def _render_markdown_single_file(
    file_result: FileDiffResult,
    *,
    opts: ExportOptions,
) -> tuple[str, int, int, int]:
    """Render a structured Markdown report for a single FileDiffResult."""
    lines: list[str] = [
        "# File Comparison Report",
        "",
        f"- **Left:** {_sanitize_md_inline(file_result.left_path)}",
        f"- **Right:** {_sanitize_md_inline(file_result.right_path)}",
        f"- **Status:** {_sanitize_md_inline(file_result.status)}",
        f"- **Lines:** left={file_result.left_line_count}, right={file_result.right_line_count}",
        f"- **Changes:** +{file_result.added_lines} / -{file_result.deleted_lines} / ~{file_result.replaced_lines}",
        f"- **Hunks:** {len(file_result.hunks)}",
    ]
    if file_result.error:
        lines.append(f"- **Error:** {_sanitize_md_inline(file_result.error)}")

    embedded = 0
    skipped = 0
    if file_result.status == "ok":
        if opts.include_inline_diffs:
            ctx = opts.diff_options.context_lines if opts.diff_options is not None else None
            udiff = compare_file.format_unified_diff(file_result, context_lines=ctx)
            if udiff:
                diff_body = "\n".join(udiff)
                fence = _markdown_code_fence(diff_body)
                lines.extend(["", "## Unified Diff", "", f"{fence}diff", diff_body, fence])
                embedded = 1
            else:
                lines.extend(["", "No diff hunks to display."])
        else:
            lines.extend(["", "Inline diff omitted by options."])
    elif file_result.status == "identical":
        lines.extend(["", "Files are identical (0 hunks)."])
    else:
        skipped = 1
        detail = file_result.status if not file_result.error else f"{file_result.status}: {file_result.error}"
        lines.extend(["", f"Diff unavailable ({_sanitize_md_inline(detail)})."])

    content = "\n".join(lines) + "\n"
    return (content, len(file_result.lines), embedded, skipped)


def _neutralize_csv_cell(value: str | None) -> str:
    """Neutralize CWE-1236 spreadsheet formula triggers on string cells."""
    if not value:
        return ""
    s = str(value)
    if s.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + s
    stripped = s.lstrip()
    if stripped and stripped.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + s
    leading = s[: len(s) - len(stripped)]
    if any(ch in "\t\r\n" for ch in leading):
        return "'" + s
    return s


def render_compare_csv(
    folder_result: FolderCompareResult,
    *,
    options: ExportOptions | None = None,
) -> tuple[str, int]:
    """Render RFC-4180 UTF-8 CSV rows with CWE-1236 formula neutralization."""
    opts = _resolve_options_and_source(
        folder_result=folder_result,
        file_result=None,
        options=options,
        require_folder=True,
    )
    selected_rows = _select_folder_rows(folder_result, opts.scope)

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, dialect="excel", lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in selected_rows:
        writer.writerow(
            (
                _neutralize_csv_cell(row.rel_path),
                _neutralize_csv_cell(row.status),
                _neutralize_csv_cell(row.phase),
                "" if row.left_size is None else str(row.left_size),
                "" if row.right_size is None else str(row.right_size),
                _format_utc_iso8601(row.left_mtime),
                _format_utc_iso8601(row.right_mtime),
                _neutralize_csv_cell(row.left_kind),
                _neutralize_csv_cell(row.right_kind),
                "true" if row.is_binary_hint else "false",
                _neutralize_csv_cell(row.error),
            )
        )
    return (buf.getvalue(), len(selected_rows))


def _sanitize_patch_comment_text(text: str) -> str:
    """Strip line breaks, NUL, and control escapes for single-line '#' patch comments."""
    cleaned = text.replace("\x00", "").replace("\r", " ").replace("\n", " ")
    return _sanitize_error_text(cleaned)


def _format_git_diff_label(prefix: str, rel_path: str) -> str:
    """Format a git-apply-compatible a/<rel> or b/<rel> header label with full C0/DEL C-quoting (F-12)."""
    clean_rel = rel_path.replace("\r", "").replace("\n", "").replace("\x00", "")
    return compare_file._format_git_header_label(f"{prefix}{clean_rel}", fallback=f"{prefix}file")


def _build_one_sided_patch_block(
    rel_path: str,
    side: str,
    raw_bytes: bytes,
) -> str:
    """Build a git-apply-compatible unified patch block for a left_only or right_only text file."""
    text = _decode_text_bytes(raw_bytes)
    lines, has_trailing_nl = _split_lines_strict(text)
    a_lbl = _format_git_diff_label("a/", rel_path)
    b_lbl = _format_git_diff_label("b/", rel_path)

    if side == "right_only":
        patch_lines = [
            f"diff --git {a_lbl} {b_lbl}",
            "new file mode 100644",
        ]
        if lines:
            patch_lines.extend(
                [
                    "--- /dev/null",
                    f"+++ {b_lbl}",
                    f"@@ -0,0 +1,{len(lines)} @@",
                    *(f"+{ln}" for ln in lines),
                ]
            )
            if not has_trailing_nl:
                patch_lines.append("\\ No newline at end of file")
    else:
        patch_lines = [
            f"diff --git {a_lbl} {b_lbl}",
            "deleted file mode 100644",
        ]
        if lines:
            patch_lines.extend(
                [
                    f"--- {a_lbl}",
                    "+++ /dev/null",
                    f"@@ -1,{len(lines)} +0,0 @@",
                    *(f"-{ln}" for ln in lines),
                ]
            )
            if not has_trailing_nl:
                patch_lines.append("\\ No newline at end of file")
    return "\n".join(patch_lines) + "\n"


def render_compare_unified_diff(
    *,
    folder_result: FolderCompareResult | None = None,
    file_result: FileDiffResult | None = None,
    options: ExportOptions | None = None,
) -> tuple[str, int, int, int]:
    """Render git-apply-compatible unified diff patch text with safe skip notices."""
    opts = _resolve_options_and_source(
        folder_result=folder_result,
        file_result=file_result,
        options=options,
    )
    inline_diff_opts, effective_max_bytes = _build_inline_diff_options(opts)

    if file_result is not None:
        return _render_unified_single_file(file_result, opts=opts)

    assert folder_result is not None
    selected_rows = _select_folder_rows(folder_result, opts.scope)
    counts = _folder_summary_counts(folder_result)

    chunks: list[str] = [
        "# Folio Compare Unified Patch\n",
        f"# Left: {_sanitize_patch_comment_text(folder_result.left_root)}\n",
        f"# Right: {_sanitize_patch_comment_text(folder_result.right_root)}\n",
        (
            f"# Mode: {_sanitize_patch_comment_text(folder_result.mode)} | "
            f"Scope: {opts.scope} | Exported rows: {len(selected_rows)} | "
            f"Diff: {counts['diff']} | Left-only: {counts['left_only']} | "
            f"Right-only: {counts['right_only']}\n"
        ),
    ]
    if folder_result.error:
        chunks.append(f"# Error: {_sanitize_patch_comment_text(folder_result.error)}\n")

    if not opts.include_inline_diffs:
        chunks.append("# Inline diffs disabled (header summary only)\n")
        return ("".join(chunks), len(selected_rows), 0, 0)

    embedded = 0
    skipped = 0
    used_inline_bytes = 0
    budget_exhausted = opts.max_total_inline_bytes == 0

    for row in selected_rows:
        if row.status == "same":
            continue
        safe_rel = _sanitize_patch_comment_text(row.rel_path)

        if row.is_dir:
            skipped += 1
            chunks.append(f"# Skipped: {safe_rel} (directory)\n")
            continue
        if row.is_link or row.status == "link":
            skipped += 1
            chunks.append(f"# Skipped: {safe_rel} (symlink)\n")
            continue
        if row.status == "type_mismatch":
            skipped += 1
            chunks.append(f"# Skipped: {safe_rel} (type_mismatch)\n")
            continue
        if row.status == "error":
            skipped += 1
            reason = (
                f"error: {_sanitize_patch_comment_text(row.error)}"
                if row.error
                else "error"
            )
            chunks.append(f"# Skipped: {safe_rel} ({reason})\n")
            continue
        if row.is_binary_hint:
            skipped += 1
            chunks.append(f"# Skipped: {safe_rel} (binary)\n")
            continue

        if row.status in {"diff_size", "diff_content"}:
            if not row.left_path or not row.right_path:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (missing path)\n")
                continue
            if inline_diff_opts is None or effective_max_bytes <= 0:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (exceeds per-file inline byte budget)\n")
                continue
            if (row.left_size is not None and row.left_size > effective_max_bytes) or (
                row.right_size is not None and row.right_size > effective_max_bytes
            ):
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (oversized)\n")
                continue
            if budget_exhausted or used_inline_bytes >= opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (total inline byte budget exceeded)\n")
                continue

            fres = compare_file.compare_text_files(
                row.left_path,
                row.right_path,
                inline_diff_opts,
            )
            if fres.status != "ok":
                skipped += 1
                reason = (
                    fres.status
                    if not fres.error
                    else f"{fres.status}: {_sanitize_patch_comment_text(fres.error)}"
                )
                chunks.append(f"# Skipped: {safe_rel} ({reason})\n")
                continue

            clean_rel = row.rel_path.replace("\r", "").replace("\n", "").replace("\x00", "")
            udiff = compare_file.format_unified_diff(
                fres,
                context_lines=inline_diff_opts.context_lines,
                left_label=f"a/{clean_rel}",
                right_label=f"b/{clean_rel}",
            )
            if not udiff:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (no diff hunks)\n")
                continue

            a_lbl = _format_git_diff_label("a/", row.rel_path)
            b_lbl = _format_git_diff_label("b/", row.rel_path)
            git_hdr = f"diff --git {a_lbl} {b_lbl}"
            if len(udiff) >= 2 and udiff[0].startswith("--- ") and udiff[1].startswith("+++ "):
                block = "\n".join((git_hdr, *udiff)) + "\n"
            else:
                block = "\n".join((git_hdr, f"--- {a_lbl}", f"+++ {b_lbl}", *udiff)) + "\n"

            block_bytes = len(block.encode("utf-8"))
            if used_inline_bytes + block_bytes > opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (total inline byte budget exceeded)\n")
                continue

            used_inline_bytes += block_bytes
            embedded += 1
            chunks.append(block)
            continue

        if row.status in {"left_only", "right_only"}:
            side_path = row.left_path if row.status == "left_only" else row.right_path
            side_size = row.left_size if row.status == "left_only" else row.right_size
            if not side_path:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (missing path)\n")
                continue
            if effective_max_bytes <= 0:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (exceeds per-file inline byte budget)\n")
                continue
            if side_size is not None and side_size > effective_max_bytes:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (oversized)\n")
                continue
            if budget_exhausted or used_inline_bytes >= opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (total inline byte budget exceeded)\n")
                continue

            raw_bytes, read_skip = _read_regular_file_bounded(side_path, effective_max_bytes)
            if read_skip is not None or raw_bytes is None:
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} ({_sanitize_patch_comment_text(read_skip or 'read error')})\n")
                continue

            block = _build_one_sided_patch_block(row.rel_path, row.status, raw_bytes)
            block_bytes = len(block.encode("utf-8"))
            if used_inline_bytes + block_bytes > opts.max_total_inline_bytes:
                budget_exhausted = True
                skipped += 1
                chunks.append(f"# Skipped: {safe_rel} (total inline byte budget exceeded)\n")
                continue

            used_inline_bytes += block_bytes
            embedded += 1
            chunks.append(block)
            continue

        skipped += 1
        chunks.append(f"# Skipped: {safe_rel} ({_sanitize_patch_comment_text(row.status)})\n")

    return ("".join(chunks), len(selected_rows), embedded, skipped)


def _render_unified_single_file(
    file_result: FileDiffResult,
    *,
    opts: ExportOptions,
) -> tuple[str, int, int, int]:
    """Render unified diff output for a single FileDiffResult."""
    l_lbl = _sanitize_patch_comment_text(file_result.left_path)
    r_lbl = _sanitize_patch_comment_text(file_result.right_path)

    if not opts.include_inline_diffs:
        header = (
            "# Folio Compare Unified Patch\n"
            f"# Left: {l_lbl}\n"
            f"# Right: {r_lbl}\n"
            f"# Status: {_sanitize_patch_comment_text(file_result.status)}\n"
            "# Inline diffs disabled (header summary only)\n"
        )
        return (header, len(file_result.lines), 0, 0)

    if file_result.status == "ok":
        ctx = opts.diff_options.context_lines if opts.diff_options is not None else None
        udiff = compare_file.format_unified_diff(file_result, context_lines=ctx)
        if udiff:
            return ("\n".join(udiff) + "\n", len(file_result.lines), 1, 0)
        return (f"# No diff hunks: {l_lbl} vs {r_lbl}\n", len(file_result.lines), 0, 0)

    if file_result.status == "identical":
        return (f"# Files are identical: {l_lbl} vs {r_lbl}\n", len(file_result.lines), 0, 0)

    reason = _sanitize_patch_comment_text(file_result.status)
    if file_result.error:
        reason = f"{reason}: {_sanitize_patch_comment_text(file_result.error)}"
    return (f"# Skipped: {l_lbl} vs {r_lbl} ({reason})\n", len(file_result.lines), 0, 1)


def _check_destination_lstat(native_dst: str) -> str | None:
    """Inspect destination via os.lstat without following symlinks; return refusal reason or None."""
    try:
        lst = os.lstat(native_dst)
    except FileNotFoundError:
        return None
    except (PermissionError, OSError, ValueError) as exc:
        return _sanitize_error_text(exc) or "Unable to inspect output path"
    if stat.S_ISLNK(lst.st_mode) or _is_reparse_point(lst):
        return "Refusing to overwrite symbolic link or reparse point"
    if stat.S_ISDIR(lst.st_mode):
        return "Refusing to overwrite directory"
    if not stat.S_ISREG(lst.st_mode):
        return "Refusing to overwrite non-regular special file"
    return None


def _prepare_output_destination(
    output_path: str | Path,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Validate output_path without pre-resolving symlinks; return (abs_dst, native_dst, native_parent, err)."""
    if not isinstance(output_path, (str, Path)):
        return (None, None, None, "Invalid output path: expected str or Path")
    if not is_valid_path_input(output_path):
        return (None, None, None, "Invalid output path: empty, whitespace-only, or contains NUL")

    raw = str(output_path)
    if raw.endswith(("/", "\\")):
        return (
            None,
            None,
            None,
            "Invalid output path: destination must be a file path, not a directory",
        )

    try:
        expanded = str(Path(raw).expanduser())
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return (None, None, None, _sanitize_error_text(exc) or "Failed to expand output path")

    if not is_valid_path_input(expanded):
        return (None, None, None, "Invalid expanded output path")
    if expanded.endswith(("/", "\\")):
        return (
            None,
            None,
            None,
            "Invalid output path: destination must be a file path, not a directory",
        )

    raw_parts = re.split(r"[/\\]", expanded)
    raw_leaf = raw_parts[-1] if raw_parts else ""
    if raw_leaf in {"", ".", ".."}:
        return (None, None, None, "Invalid output path: destination cannot be '.', '..', or empty")

    drive_stripped_leaf = (
        raw_leaf[2:]
        if (len(raw_leaf) >= 2 and raw_leaf[0].isascii() and raw_leaf[0].isalpha() and raw_leaf[1] == ":")
        else raw_leaf
    )
    if _is_windows_reserved_device_name(raw_leaf) or _is_windows_reserved_device_name(
        drive_stripped_leaf
    ):
        return (None, None, None, "Refusing output path: Windows reserved device name")

    try:
        abs_dst = os.path.abspath(expanded)
    except (OSError, ValueError) as exc:
        return (None, None, None, _sanitize_error_text(exc) or "Failed to normalize output path")

    basename = os.path.basename(abs_dst)
    if not basename or basename in {".", ".."}:
        return (None, None, None, "Invalid output path: destination must specify a filename")
    if _is_windows_reserved_device_name(basename):
        return (abs_dst, None, None, "Refusing output path: Windows reserved device name")

    parent = os.path.dirname(abs_dst)
    native_dst = to_native_path(abs_dst)
    native_parent = to_native_path(parent)
    if not parent or not native_dst or not native_parent:
        return (abs_dst, None, None, "Invalid output path or parent directory")

    lstat_err = _check_destination_lstat(native_dst)
    if lstat_err is not None:
        return (abs_dst, None, None, lstat_err)

    try:
        parent_st = os.stat(native_parent)
    except (PermissionError, OSError, ValueError) as exc:
        return (
            abs_dst,
            None,
            None,
            _sanitize_error_text(exc) or "Output parent directory is inaccessible",
        )
    if not stat.S_ISDIR(parent_st.st_mode):
        return (abs_dst, None, None, "Output parent path is not a directory")

    return (abs_dst, native_dst, native_parent, None)


def export_compare_report(
    output_path: str | Path,
    *,
    folder_result: FolderCompareResult | None = None,
    file_result: FileDiffResult | None = None,
    options: ExportOptions | None = None,
) -> ExportResult:
    """Validate options and destination, render report, and commit atomically."""
    raw_out = "" if output_path is None else str(output_path)
    opts = ExportOptions() if options is None else options
    fmt_str = (
        opts.fmt
        if isinstance(opts, ExportOptions) and isinstance(opts.fmt, str)
        else ""
    )

    def _fail(out_str: str, err: str) -> ExportResult:
        return ExportResult(
            ok=False,
            fmt=fmt_str,
            output_path=out_str,
            bytes_written=0,
            rows_exported=0,
            inline_diffs_embedded=0,
            inline_diffs_skipped=0,
            error=_sanitize_error_text(err),
        )

    opt_err = _validate_export_options(opts)
    if opt_err is not None:
        return _fail(raw_out, opt_err)

    src_err = _validate_export_source(
        folder_result=folder_result,
        file_result=file_result,
        require_folder=(opts.fmt == "csv"),
    )
    if src_err is not None:
        return _fail(raw_out, src_err)

    abs_dst, native_dst, native_parent, dst_err = _prepare_output_destination(output_path)
    if dst_err is not None or abs_dst is None or native_dst is None or native_parent is None:
        return _fail(abs_dst if abs_dst is not None else raw_out, dst_err or "Invalid output path")

    try:
        if opts.fmt == "html":
            content, rows_exported, embedded, skipped = render_compare_html(
                folder_result=folder_result,
                file_result=file_result,
                options=opts,
            )
        elif opts.fmt == "markdown":
            content, rows_exported, embedded, skipped = render_compare_markdown(
                folder_result=folder_result,
                file_result=file_result,
                options=opts,
            )
        elif opts.fmt == "csv":
            assert folder_result is not None
            content, rows_exported = render_compare_csv(folder_result, options=opts)
            embedded = 0
            skipped = 0
        else:
            content, rows_exported, embedded, skipped = render_compare_unified_diff(
                folder_result=folder_result,
                file_result=file_result,
                options=opts,
            )
        payload = content.encode("utf-8")
    except (PermissionError, OSError, RuntimeError, ValueError, UnicodeError) as exc:
        return _fail(abs_dst, _sanitize_error_text(exc) or "Failed to render compare report")

    tmp_path: str | None = None
    tmp_fd: int | None = None
    try:
        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".folio-export-",
            suffix=".tmp",
            dir=native_parent,
        )
        try:
            written = 0
            total = len(payload)
            while written < total:
                chunk = payload[written : written + _WRITE_CHUNK_BYTES]
                n = os.write(tmp_fd, chunk)
                if n <= 0:
                    raise OSError(errno.EIO, "Short write while exporting compare report")
                written += n
            os.fsync(tmp_fd)
        finally:
            fd_to_close = tmp_fd
            tmp_fd = None
            if fd_to_close is not None:
                os.close(fd_to_close)

        pre_replace_err = _check_destination_lstat(native_dst)
        if pre_replace_err is not None:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                tmp_path = None
            return _fail(abs_dst, pre_replace_err)

        os.replace(tmp_path, native_dst)
        tmp_path = None
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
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
        return _fail(abs_dst, _sanitize_error_text(exc) or "Failed to write export report")
    except BaseException:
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
        raise

    return ExportResult(
        ok=True,
        fmt=opts.fmt,
        output_path=abs_dst,
        bytes_written=len(payload),
        rows_exported=rows_exported,
        inline_diffs_embedded=embedded,
        inline_diffs_skipped=skipped,
        error=None,
    )
