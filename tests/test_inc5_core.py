"""Independent Stage E4 core tests for Unified Search 2.0 (inc-5).

Covers R-SRCH-001, R-SRCH-002, R-SRCH-003, R-SRCH-004, and R-SRCH-005.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import zipfile
import zlib
from pathlib import Path
from types import MappingProxyType

import pytest

from folio.explorer import FindFinished, find_under_root
from folio.fs_safe import PathHealthCache
from folio.models import Entry, norm_key
from folio.preview import FilePreview
from folio.search import search_files


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _has_control_or_escape(text: str) -> bool:
    """Return True if `text` contains any C0, DEL, or C1 control/escape byte."""
    return any(ord(ch) < 32 or ord(ch) == 127 or 0x80 <= ord(ch) <= 0x9F for ch in text)


def _make_docx(path: Path, body_text: str, *, compression: int = zipfile.ZIP_STORED) -> None:
    xml = f"<w:document><w:body><w:p><w:r><w:t>{body_text}</w:t></w:r></w:p></w:body></w:document>"
    with zipfile.ZipFile(path, "w", compression=compression) as zf:
        zf.writestr("word/document.xml", xml)


def _build_minimal_pdf(content_bytes: bytes, *, compress: bool = False) -> bytes:
    """Build a spec-valid single-page PDF readable by both pdftotext and stdlib BT..ET parsers."""
    if compress:
        stream_data = zlib.compress(content_bytes)
        stream_dict = f"<< /Length {len(stream_data)} /Filter /FlateDecode >>".encode("ascii")
    else:
        stream_data = content_bytes
        stream_dict = f"<< /Length {len(stream_data)} >>".encode("ascii")

    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n" + stream_dict + b"\nstream\n" + stream_data + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _build_encrypted_pdf_stub() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length 28 >>\nstream\nBT (TORQUE_ENCRYPTED) Tj ET\nendstream\nendobj\n"
        b"5 0 obj\n<< /Filter /Standard /V 1 /R 2 /O (0123456789abcdef0123456789abcdef) "
        b"/U (0123456789abcdef0123456789abcdef) /P -4 >>\nendobj\n"
        b"trailer\n<< /Size 6 /Root 1 0 R /Encrypt 5 0 R >>\n%%EOF\n"
    )


def _make_workbench_tree() -> tuple[Entry, dict[str, Entry]]:
    f_cal1 = Entry(uid=norm_key("/proj/calib/calib_01.a2l"), name="calib_01.a2l", kind="file", path="/proj/calib/calib_01.a2l")
    f_cal2 = Entry(uid=norm_key("/proj/calib/calib_02.A2L"), name="calib_02.A2L", kind="file", path="/proj/calib/calib_02.A2L")
    f_other = Entry(uid=norm_key("/proj/calib/other.a2l"), name="other.a2l", kind="file", path="/proj/calib/other.a2l")
    f_notes = Entry(uid=norm_key("/proj/calib/notes.txt"), name="notes.txt", kind="file", path="/proj/calib/notes.txt")
    d_calib = Entry(
        uid=norm_key("/proj/calib"),
        name="calib",
        kind="folder",
        path="/proj/calib",
        children=[f_cal1, f_cal2, f_other, f_notes],
    )

    f_c = Entry(uid=norm_key("/proj/src/torque.c"), name="torque.c", kind="file", path="/proj/src/torque.c")
    f_md = Entry(uid=norm_key("/proj/src/readme.md"), name="readme.md", kind="file", path="/proj/src/readme.md")
    d_src = Entry(
        uid=norm_key("/proj/src"),
        name="src",
        kind="folder",
        path="/proj/src",
        children=[f_c, f_md],
    )

    f_log = Entry(uid=norm_key("/proj/empty_branch/ignored.log"), name="ignored.log", kind="file", path="/proj/empty_branch/ignored.log")
    d_empty = Entry(
        uid=norm_key("/proj/empty_branch"),
        name="empty_branch",
        kind="folder",
        path="/proj/empty_branch",
        children=[f_log],
    )

    root = Entry(
        uid=norm_key("/proj"),
        name="proj",
        kind="folder",
        path="/proj",
        children=[d_calib, d_src, d_empty],
    )
    by_name = {
        "root": root,
        "calib": d_calib,
        "src": d_src,
        "empty_branch": d_empty,
        "calib_01.a2l": f_cal1,
        "calib_02.A2L": f_cal2,
        "other.a2l": f_other,
        "notes.txt": f_notes,
        "torque.c": f_c,
        "readme.md": f_md,
        "ignored.log": f_log,
    }
    return root, by_name


# ---------------------------------------------------------------------------
# Query parsing, regex validation, and extension matching
# ---------------------------------------------------------------------------


def test_parse_search_query_extensions_globs_override_and_spaces():
    from folio.search import SearchQuery, parse_search_query

    q_ext = parse_search_query(r"ext:a2l,C torque_\d+", mode="content", regex_flag=True)
    assert isinstance(q_ext, SearchQuery)
    assert q_ext.mode == "content"
    assert q_ext.extensions == (".a2l", ".c")
    assert q_ext.pattern == r"torque_\d+"
    assert q_ext.is_regex is True
    assert q_ext.compiled is not None
    assert q_ext.regex_error == ""

    # Case-insensitive EXT: prefix and semicolon separator + deduplication + sorting
    q_semi = parse_search_query("EXT:H;c,A2L;c", mode="name")
    assert q_semi.extensions == (".a2l", ".c", ".h")
    assert q_semi.pattern == ""

    # Standalone *.s19 glob extraction when regex_flag=False, ignored as glob when regex_flag=True
    q_glob = parse_search_query("*.s19 torque", mode="name", regex_flag=False)
    assert q_glob.extensions == (".s19",)
    assert q_glob.pattern == "torque"
    assert q_glob.is_regex is False

    q_glob_regex = parse_search_query(r"foo.*\.s19", mode="name", regex_flag=True)
    assert q_glob_regex.extensions == ()
    assert q_glob_regex.is_regex is True
    assert q_glob_regex.compiled is not None

    q_star_regex = parse_search_query("*.s19", mode="name", regex_flag=True)
    assert q_star_regex.extensions == ()
    assert q_star_regex.is_regex is True

    # ext_override merges through the same normalizer
    q_ov = parse_search_query("ext:a2l torque", ext_override="C;h,a2l")
    assert q_ov.extensions == (".a2l", ".c", ".h")
    assert q_ov.pattern == "torque"

    # Boundary-preserving extraction keeps internal multi-space pattern verbatim
    q_spaces = parse_search_query("ext:a2l ASAP2  1", mode="content")
    assert q_spaces.extensions == (".a2l",)
    assert q_spaces.pattern == "ASAP2  1"

    q_spaces_glob = parse_search_query("ASAP2  1 *.s19", mode="content")
    assert q_spaces_glob.extensions == (".s19",)
    assert q_spaces_glob.pattern == "ASAP2  1"


def test_parse_search_query_slash_regex_and_metachar_rejection():
    from folio.search import parse_search_query

    # /pattern/ unwraps to regex when regex_flag=False
    q_slash = parse_search_query(r"ext:a2l /calib_\d+/", mode="content", regex_flag=False)
    assert q_slash.extensions == (".a2l",)
    assert q_slash.is_regex is True
    assert q_slash.pattern == r"calib_\d+"
    assert q_slash.compiled is not None
    assert q_slash.compiled.search("CALIB_42") is not None
    assert q_slash.regex_error == ""

    # "//" is NOT unwrapped as empty regex
    q_double_slash = parse_search_query("//", mode="content", regex_flag=False)
    assert q_double_slash.is_regex is False
    assert q_double_slash.pattern == "//"

    # When regex_flag=True, slashes are literal regex chars (not unwrapped)
    q_already_regex = parse_search_query("/abc/", mode="content", regex_flag=True)
    assert q_already_regex.is_regex is True
    assert q_already_regex.pattern == "/abc/"
    assert q_already_regex.compiled is not None

    # Glob metacharacters and path separators rejected in ext: and ext_override
    q_bad = parse_search_query(r"ext:a2l,{c,h},[a-z],!bad,*foo,a/b,a\b torque")
    assert q_bad.extensions == (".a2l",)
    for ext in q_bad.extensions:
        assert not any(ch in ext for ch in "{}[]!*/\\")

    q_bad_only = parse_search_query(r"ext:{c,h},[a-z],!bad,*foo,a/b,a\b torque")
    assert q_bad_only.extensions == ()

    q_bad_override = parse_search_query("torque", ext_override=r"{c,h},[a-z],!bad,*foo,a/b,a\b,py")
    assert q_bad_override.extensions == (".py",)
    assert q_bad_override.pattern == "torque"

    # Malformed /regex/ never raises and sanitizes CWE-150 escapes
    q_err = parse_search_query("/[a-\x1b]c/", mode="content")
    assert q_err.is_regex is True
    assert q_err.compiled is None
    assert q_err.regex_error != ""
    assert not _has_control_or_escape(q_err.regex_error)


def test_validate_regex_valid_case_sensitivity_and_length_cap():
    from folio.search import MAX_REGEX_PATTERN_LEN, validate_regex

    assert MAX_REGEX_PATTERN_LEN == 512

    # Empty pattern -> (None, "")
    pat_empty, err_empty = validate_regex("")
    assert pat_empty is None
    assert err_empty == ""

    # Default case-insensitive compilation
    pat_ci, err_ci = validate_regex(r"torque_\d+")
    assert pat_ci is not None
    assert err_ci == ""
    assert pat_ci.search("TORQUE_240") is not None

    # Explicit case_sensitive=True
    pat_cs, err_cs = validate_regex(r"torque_\d+", case_sensitive=True)
    assert pat_cs is not None
    assert err_cs == ""
    assert pat_cs.search("TORQUE_240") is None
    assert pat_cs.search("torque_240") is not None

    # Boundary: exactly 512 chars compiles; 513 chars is rejected cleanly
    pat_512, err_512 = validate_regex("a" * 512)
    assert pat_512 is not None
    assert err_512 == ""

    pat_513, err_513 = validate_regex("a" * 513)
    assert pat_513 is None
    assert err_513 != ""
    assert "512" in err_513 or "long" in err_513.lower()


def test_validate_regex_redos_nested_quantifier_and_cwe150_sanitization():
    from folio.search import validate_regex

    # Static ReDoS guard rejects nested ambiguous quantifiers cleanly
    for evil in ("(a+)+$", "(a+)+", "(.*)*", "([a-z]+)*", "(a|aa)+"):
        pat, err = validate_regex(evil)
        assert pat is None, f"ReDoS pattern {evil!r} should be rejected"
        assert err != "", f"ReDoS pattern {evil!r} should report an error"

    # Malformed syntax with raw ESC in character range must not raise or leak CWE-150 bytes
    pat_esc, err_esc = validate_regex("[a-\x1b]c")
    assert pat_esc is None
    assert err_esc != ""
    assert len(err_esc) <= 72
    assert "\x1b" not in err_esc
    assert not _has_control_or_escape(err_esc)

    # Unclosed character set never raises
    pat_unclosed, err_unclosed = validate_regex("[unclosed")
    assert pat_unclosed is None
    assert err_unclosed != ""
    assert not _has_control_or_escape(err_unclosed)


def test_matches_extensions_empty_case_insensitive_and_mismatch():
    from folio.search import matches_extensions

    assert matches_extensions("anything.xyz", ()) is True
    assert matches_extensions("Makefile", ()) is True
    assert matches_extensions("map.A2L", (".a2l", ".c")) is True
    assert matches_extensions("/dir/sub/ecu.C", (".a2l", ".c")) is True
    assert matches_extensions("notes.txt", (".a2l", ".c")) is False
    assert matches_extensions("a2l", (".a2l",)) is False


# ---------------------------------------------------------------------------
# Workbench tree filtering & Explorer recursive filename search
# ---------------------------------------------------------------------------


def test_filter_tree_rows_ext_only_literal_regex_and_invalid_regex():
    from folio.search import filter_tree_rows, parse_search_query

    root, _ = _make_workbench_tree()
    collapsed = {root.uid}  # Subfolders collapsed -> filter must auto-expand matching branches

    # Extension-only filter (empty pattern + non-empty extensions)
    q_ext_only = parse_search_query("ext:a2l")
    rows_ext = filter_tree_rows(root, collapsed, "name_asc", q_ext_only)
    assert all(isinstance(r, tuple) and len(r) == 3 and isinstance(r[0], Entry) for r in rows_ext)
    names_ext = {r[0].name for r in rows_ext}
    assert {"proj", "calib", "calib_01.a2l", "calib_02.A2L", "other.a2l"} <= names_ext
    assert "notes.txt" not in names_ext
    assert "torque.c" not in names_ext
    assert "src" not in names_ext
    assert "empty_branch" not in names_ext

    # Extension + literal filter
    q_ext_lit = parse_search_query("ext:a2l 02")
    names_lit = {r[0].name for r in filter_tree_rows(root, collapsed, "name_asc", q_ext_lit)}
    assert names_lit == {"proj", "calib", "calib_02.A2L"}

    # Extension + regex filter
    q_ext_re = parse_search_query(r"ext:a2l ^calib_\d+", regex_flag=True)
    names_re = {r[0].name for r in filter_tree_rows(root, collapsed, "name_asc", q_ext_re)}
    assert names_re == {"proj", "calib", "calib_01.a2l", "calib_02.A2L"}
    assert "other.a2l" not in names_re

    # Invalid regex returns empty list without raising
    q_bad = parse_search_query("[unclosed", regex_flag=True)
    assert filter_tree_rows(root, collapsed, "name_asc", q_bad) == []

    # None root returns empty list
    assert filter_tree_rows(None, set(), "name_asc", q_ext_only) == []


def test_filter_tree_rows_content_active_and_empty_query_delegation():
    from folio.search import filter_tree_rows, parse_search_query

    root, nodes = _make_workbench_tree()
    collapsed = {root.uid}

    # Empty query without content_active delegates to flatten_tree (collapsed children stay hidden)
    q_empty = parse_search_query("")
    names_default = {r[0].name for r in filter_tree_rows(root, collapsed, "name_asc", q_empty, content_active=False)}
    assert {"proj", "calib", "src", "empty_branch"} == names_default
    assert "torque.c" not in names_default

    # content_active=True shows ONLY files with node.matches > 0 and their ancestor folders
    nodes["torque.c"].matches = 4
    nodes["src"].matches = 4
    nodes["root"].matches = 4
    rows_content = filter_tree_rows(root, collapsed, "name_asc", q_empty, content_active=True)
    names_content = {r[0].name for r in rows_content}
    assert names_content == {"proj", "src", "torque.c"}
    assert "readme.md" not in names_content
    assert "calib" not in names_content
    assert "empty_branch" not in names_content


def test_find_under_root_extension_filter_excludes_mismatched_files_and_ext_named_dirs(tmp_path: Path):
    (tmp_path / "calib").mkdir()
    (tmp_path / "calib" / "map_01.a2l").write_text("a", encoding="utf-8")
    (tmp_path / "calib" / "map_02.A2L").write_text("b", encoding="utf-8")
    (tmp_path / "calib" / "map_notes.txt").write_text("c", encoding="utf-8")
    # Directory whose name ends with .a2l must be traversed, NOT emitted as an extension hit!
    (tmp_path / "backup.a2l").mkdir()
    (tmp_path / "backup.a2l" / "inner_map.a2l").write_text("d", encoding="utf-8")
    (tmp_path / "backup.a2l" / "readme.md").write_text("e", encoding="utf-8")

    # Extension-only query (empty pattern)
    res_ext = find_under_root(tmp_path, "", generation=1, extensions=(".a2l",))
    assert isinstance(res_ext, FindFinished)
    assert res_ext.stop_reason == ""
    rels = {h.rel_path for h in res_ext.hits}
    assert rels == {"calib/map_01.a2l", "calib/map_02.A2L", "backup.a2l/inner_map.a2l"}
    assert all(not h.is_dir for h in res_ext.hits)
    assert "backup.a2l" not in rels
    assert "calib/map_notes.txt" not in rels
    assert "backup.a2l/readme.md" not in rels

    # Extension + literal query
    res_lit = find_under_root(tmp_path, "map", generation=2, extensions=(".a2l",))
    assert {h.rel_path for h in res_lit.hits} == {"calib/map_01.a2l", "calib/map_02.A2L", "backup.a2l/inner_map.a2l"}


def test_find_under_root_regex_self_compile_basename_guard_and_invalid_regex(tmp_path: Path):
    tdir = tmp_path / "torque_dir"
    tdir.mkdir()
    (tdir / "torque_calib.a2l").write_text("1", encoding="utf-8")
    (tdir / "calib_01.a2l").write_text("2", encoding="utf-8")
    (tdir / "readme.md").write_text("3", encoding="utf-8")
    (tdir / "utils.py").write_text("4", encoding="utf-8")
    (tmp_path / "other.txt").write_text("5", encoding="utf-8")

    # regex=True with compiled_regex=None must self-compile cleanly
    res_self = find_under_root(
        tmp_path,
        r"^calib_\d+\.a2l$",
        generation=10,
        regex=True,
        compiled_regex=None,
    )
    assert res_self.stop_reason == ""
    assert [h.rel_path for h in res_self.hits] == ["torque_dir/calib_01.a2l"]

    # Basename participation check: ancestor folder matching `torque` must NOT spam unrelated children
    res_base = find_under_root(tmp_path, r"torque", generation=11, regex=True)
    rels_base = {h.rel_path for h in res_base.hits}
    assert "torque_dir" in rels_base
    assert "torque_dir/torque_calib.a2l" in rels_base
    assert "torque_dir/readme.md" not in rels_base
    assert "torque_dir/utils.py" not in rels_base

    # Path-spanning regex matching into the basename DOES match that file without spamming siblings
    res_span = find_under_root(tmp_path, r"torque_dir/calib_\d+", generation=12, regex=True)
    assert [h.rel_path for h in res_span.hits] == ["torque_dir/calib_01.a2l"]

    # Invalid regex (self-compiled syntax error, ReDoS guard, and pre-supplied regex_error)
    res_bad = find_under_root(tmp_path, "[unclosed", generation=13, regex=True)
    assert res_bad.hits == ()
    assert res_bad.stop_reason == "invalid_regex"

    res_redos = find_under_root(tmp_path, "(a+)+$", generation=14, regex=True)
    assert res_redos.hits == ()
    assert res_redos.stop_reason == "invalid_regex"

    res_pre_err = find_under_root(
        tmp_path,
        "[unclosed",
        generation=15,
        regex=True,
        compiled_regex=None,
        regex_error="unterminated character set",
    )
    assert res_pre_err.hits == ()
    assert res_pre_err.stop_reason == "invalid_regex"


# ---------------------------------------------------------------------------
# Streaming content search across text, binary, OOXML, and PDF
# ---------------------------------------------------------------------------


def test_search_files_text_literal_regex_line_no_and_snippet_relative_cols(tmp_path: Path):
    from folio.search import parse_search_query

    long_prefix = "prefix_" + ("x" * 75) + " "
    long_suffix = " " + ("y" * 75) + "_end"
    txt = tmp_path / "calib.a2l"
    txt.write_text(
        "HEADER\n"
        "short TORQUE_240 value\n"
        f"{long_prefix}TORQUE_995{long_suffix}\n"
        "FOOTER\n",
        encoding="utf-8",
    )

    # Literal search
    res_lit = search_files([str(txt)], "torque_240", generation=1)
    assert res_lit.cancelled is False
    assert res_lit.regex_error == ""
    fm_lit = res_lit.matches[norm_key(str(txt))]
    assert fm_lit.count == 1
    ex_lit = fm_lit.excerpts[0]
    assert ex_lit.line_no == 2
    assert ex_lit.location == "L0002"
    assert 0 <= ex_lit.col_start < ex_lit.col_end <= len(ex_lit.text)
    assert ex_lit.text[ex_lit.col_start : ex_lit.col_end].lower() == "torque_240"

    # Regex search across both short line and windowed >150-char line
    q_re = parse_search_query(r"torque_\d+", mode="content", regex_flag=True)
    res_re = search_files([str(txt)], q_re, generation=2)
    fm_re = res_re.matches[norm_key(str(txt))]
    assert fm_re.count == 2
    assert [e.line_no for e in fm_re.excerpts] == [2, 3]
    for ex, expected in zip(fm_re.excerpts, ("torque_240", "torque_995")):
        assert 0 <= ex.col_start < ex.col_end <= len(ex.text)
        assert ex.text[ex.col_start : ex.col_end].lower() == expected

    # Invalid regex does not raise and sets regex_error
    res_bad = search_files([str(txt)], "[unclosed", generation=3, regex=True)
    assert res_bad.matches == {}
    assert res_bad.searched_files == 0
    assert res_bad.regex_error != ""


def test_search_files_extension_skip_before_open_symlink_and_zero_width_guard(tmp_path: Path):
    keep = tmp_path / "keep.a2l"
    keep.write_text("line1\ntorque_ok\nline3\nline4\nline5\n", encoding="utf-8")
    skip_txt = tmp_path / "skip.txt"
    skip_txt.write_text("torque_should_skip\n", encoding="utf-8")
    corrupt_docx = tmp_path / "corrupt.docx"
    corrupt_docx.write_bytes(b"not a zip archive")
    missing_txt = tmp_path / "does_not_exist.txt"

    # Non-matching extensions must be skipped BEFORE lstat/open (0 unsupported, 0 denied)
    res_ext = search_files(
        [str(keep), str(skip_txt), str(corrupt_docx), str(missing_txt)],
        "torque",
        generation=1,
        extensions=(".a2l",),
    )
    assert res_ext.searched_files == 1
    assert res_ext.unsupported == 0
    assert res_ext.denied == 0
    assert list(res_ext.matches.keys()) == [norm_key(str(keep))]

    # Symlink matching extension is NOT followed and is counted as unsupported
    link = tmp_path / "link.a2l"
    link.symlink_to(keep)
    res_link = search_files([str(link)], "torque", generation=2, extensions=(".a2l",))
    assert res_link.matches == {}
    assert res_link.unsupported == 1
    assert res_link.searched_files == 0

    # Zero-width regexes `^` and `.*` must terminate cleanly without infinite loop
    res_anchor = search_files([str(keep)], "^", generation=3, regex=True)
    assert res_anchor.cancelled is False
    assert norm_key(str(keep)) in res_anchor.matches
    assert 1 <= res_anchor.matches[norm_key(str(keep))].count <= 5

    res_star = search_files([str(keep)], ".*", generation=4, regex=True)
    assert res_star.cancelled is False
    assert norm_key(str(keep)) in res_star.matches
    assert 1 <= res_star.matches[norm_key(str(keep))].count <= 10


def test_search_files_binary_ascii_utf16le_and_ooxml_regex_with_zip_bomb_cap(tmp_path: Path):
    binf = tmp_path / "ecu.bin"
    binf.write_bytes(
        b"\x00\x01\x02"
        + b"CAL_TORQUE_420"
        + b"\x00\x00\x00\x00"
        + "CAL_TORQUE_900".encode("utf-16-le")
        + b"\x00\x00"
    )

    docx = tmp_path / "spec.docx"
    _make_docx(docx, "Verified peak TORQUE_888 Nm on dyno run 4")

    # Literal binary + OOXML
    res_lit = search_files([str(binf), str(docx)], "torque_", generation=1)
    bin_lit = res_lit.matches[norm_key(str(binf))]
    assert bin_lit.count >= 2
    assert any("ASCII" in e.location for e in bin_lit.excerpts)
    assert any("UTF-16LE" in e.location for e in bin_lit.excerpts)

    # Regex binary (both ASCII and UTF-16LE) + OOXML
    res_re = search_files([str(binf), str(docx)], r"TORQUE_\d{3}", generation=2, regex=True)
    bin_re = res_re.matches[norm_key(str(binf))]
    assert bin_re.count >= 2
    bin_texts = " ".join(e.text for e in bin_re.excerpts)
    assert "420" in bin_texts
    assert "900" in bin_texts

    doc_re = res_re.matches[norm_key(str(docx))]
    assert doc_re.count == 1
    assert doc_re.excerpts[0].location == "word/document.xml"
    assert "TORQUE_888" in doc_re.excerpts[0].text

    # OOXML zip-bomb cap: >8 MiB deflated XML (~10 KiB on disk) must be bounded and marked partial
    bomb_docx = tmp_path / "bomb.docx"
    big_xml = b"<w:t>" + (b"A" * (9 * 1024 * 1024)) + b" TORQUE_BEYOND_CAP</w:t>"
    with zipfile.ZipFile(bomb_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", big_xml)
    assert bomb_docx.stat().st_size < 100_000  # Compressed bomb stays tiny on disk

    res_bomb = search_files([str(bomb_docx)], "TORQUE_BEYOND_CAP", generation=3)
    assert norm_key(str(bomb_docx)) not in res_bomb.matches
    assert res_bomb.partial == 1


def test_search_files_pdf_text_flatedecode_and_scanned_pdf_accounting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import folio.search as search_mod

    plain_pdf = tmp_path / "plain.pdf"
    plain_pdf.write_bytes(_build_minimal_pdf(b"BT /F1 12 Tf 72 720 Td (TORQUE_MAX 240) Tj ET\n", compress=False))

    flate_pdf = tmp_path / "flate.pdf"
    flate_pdf.write_bytes(
        _build_minimal_pdf(b"BT /F1 12 Tf 72 720 Td (FLATEDECODE_TORQUE_99) Tj ET\n", compress=True)
    )

    scanned_pdf = tmp_path / "scanned.pdf"
    scanned_pdf.write_bytes(_build_minimal_pdf(b"q 100 0 0 100 0 0 cm Q\n", compress=False))

    encrypted_pdf = tmp_path / "encrypted.pdf"
    encrypted_pdf.write_bytes(_build_encrypted_pdf_stub())

    # Pass 1: host environment (uses pdftotext when available)
    res_host = search_files(
        [str(plain_pdf), str(flate_pdf), str(scanned_pdf)],
        r"TORQUE_(MAX|99)",
        generation=1,
        regex=True,
    )
    assert norm_key(str(plain_pdf)) in res_host.matches
    assert norm_key(str(flate_pdf)) in res_host.matches
    assert norm_key(str(scanned_pdf)) not in res_host.matches
    assert res_host.scanned_pdfs == 1
    assert res_host.unsupported == 1

    res_enc_host = search_files([str(encrypted_pdf)], "TORQUE_ENCRYPTED", generation=2)
    assert res_enc_host.matches == {}
    assert res_enc_host.unsupported == 1

    # Pass 2: force stdlib BT..ET + FlateDecode fallback (no pdftotext on PATH)
    monkeypatch.setattr(shutil, "which", lambda *_a, **_kw: None)
    if hasattr(search_mod, "which"):
        monkeypatch.setattr(search_mod, "which", lambda *_a, **_kw: None)

    res_stdlib = search_files(
        [str(plain_pdf), str(flate_pdf), str(scanned_pdf)],
        "TORQUE",
        generation=3,
    )
    assert norm_key(str(plain_pdf)) in res_stdlib.matches
    assert norm_key(str(flate_pdf)) in res_stdlib.matches
    assert norm_key(str(scanned_pdf)) not in res_stdlib.matches
    assert res_stdlib.scanned_pdfs == 1
    assert res_stdlib.unsupported == 1

    res_enc_stdlib = search_files([str(encrypted_pdf)], "TORQUE_ENCRYPTED", generation=4)
    assert res_enc_stdlib.matches == {}
    assert res_enc_stdlib.unsupported == 1


def test_search_files_cwe150_sanitizes_excerpts_preserving_highlight_span(tmp_path: Path):
    evil = tmp_path / "escapes.log"
    evil.write_text(
        "ok\n"
        "\x1b]0;owned_title\x07\x1b[31mPREFIX \x07TORQUE_ALERT\x9b0m\x1b[0m suffix\n",
        encoding="utf-8",
    )

    res = search_files([str(evil)], "TORQUE_ALERT", generation=1)
    fm = res.matches[norm_key(str(evil))]
    assert fm.count == 1
    ex = fm.excerpts[0]
    assert ex.line_no == 2
    assert not _has_control_or_escape(ex.text)
    assert "\x1b" not in ex.text
    assert "\x07" not in ex.text
    assert "\x9b" not in ex.text
    assert 0 <= ex.col_start < ex.col_end <= len(ex.text)
    assert ex.text[ex.col_start : ex.col_end] == "TORQUE_ALERT"


def test_stream_content_search_progress_cancel_hit_cap_and_invalid_regex(tmp_path: Path):
    from folio.search import (
        ContentHit,
        SearchFinished,
        SearchProgress,
        parse_search_query,
        stream_content_search,
    )

    files: list[str] = []
    for idx in range(10):
        f = tmp_path / f"item_{idx:02d}.txt"
        f.write_text(f"row {idx}\nTORQUE_VAL_{idx}\n", encoding="utf-8")
        files.append(str(f))
    scanned = tmp_path / "scan.pdf"
    scanned.write_bytes(_build_minimal_pdf(b"q 10 0 0 10 0 0 cm Q\n", compress=False))

    q_valid = parse_search_query(r"TORQUE_VAL_\d+", mode="content", regex_flag=True)

    # Mid-scan cancellation triggered inside on_event on first SearchProgress
    cancel_ev = threading.Event()
    events: list[SearchProgress | SearchFinished] = []

    def _on_ev(ev: SearchProgress | SearchFinished) -> None:
        events.append(ev)
        if isinstance(ev, SearchProgress):
            cancel_ev.set()

    fin_cancel = stream_content_search(
        files,
        q_valid,
        generation=7,
        root_dir=str(tmp_path),
        cancel_event=cancel_ev,
        on_event=_on_ev,
        emit_interval_s=0.0,
    )
    assert isinstance(fin_cancel, SearchFinished)
    assert fin_cancel.cancelled is True
    assert fin_cancel.generation == 7
    assert fin_cancel.searched_files < len(files)
    assert isinstance(events[-1], SearchFinished)
    assert any(isinstance(e, SearchProgress) for e in events[:-1])
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)

    # Hit cap enforcement and ContentHit shape
    fin_cap = stream_content_search(
        files,
        q_valid,
        generation=8,
        root_dir=str(tmp_path),
        max_hits=3,
        emit_interval_s=0.0,
    )
    assert fin_cap.cancelled is False
    assert len(fin_cap.hits) == 3
    assert fin_cap.stop_reason == "hit_cap"
    assert all(isinstance(h, ContentHit) for h in fin_cap.hits)

    # Scanned PDF accounting in streaming API
    fin_pdf = stream_content_search([str(scanned)], parse_search_query("TORQUE", mode="content"), generation=9)
    assert fin_pdf.hits == ()
    assert fin_pdf.scanned_pdfs == 1
    assert fin_pdf.unsupported == 1

    # Invalid regex returns immediately with stop_reason="invalid_regex"
    q_bad = parse_search_query("[unclosed", mode="content", regex_flag=True)
    fin_bad = stream_content_search(files, q_bad, generation=10)
    assert fin_bad.hits == ()
    assert fin_bad.stop_reason == "invalid_regex"


# ---------------------------------------------------------------------------
# Ripgrep fast-path directory content search & pure-Python fallback
# ---------------------------------------------------------------------------


def test_detect_rg_executable_present_and_absent():
    from folio.search import detect_rg_executable

    assert detect_rg_executable(which=lambda name: "/usr/bin/rg" if name == "rg" else None) == "/usr/bin/rg"
    assert detect_rg_executable(which=lambda _name: None) is None

    detected = detect_rg_executable()
    assert detected is None or (isinstance(detected, str) and Path(detected).exists())


def test_search_directory_content_rg_argv_hardening_and_hyphen_pattern(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from folio.search import detect_rg_executable, parse_search_query, search_directory_content

    rg_bin = detect_rg_executable()
    if rg_bin is None:
        pytest.skip("ripgrep (rg) is not installed on PATH")

    (tmp_path / "flags.a2l").write_text("cmd -e torque_flag\n", encoding="utf-8")
    (tmp_path / "ignored.txt").write_text("cmd -e should_skip_by_ext\n", encoding="utf-8")

    captured: list[tuple[list[str], dict]] = []
    real_popen = subprocess.Popen

    def _spy_popen(cmd, *args, **kwargs):
        captured.append((list(cmd), dict(kwargs)))
        return real_popen(cmd, *args, **kwargs)

    import folio.search as search_mod

    monkeypatch.setattr(subprocess, "Popen", _spy_popen)
    if hasattr(search_mod, "Popen"):
        monkeypatch.setattr(search_mod, "Popen", _spy_popen)

    q_hyphen = parse_search_query("ext:a2l -e", mode="content", regex_flag=False)
    res = search_directory_content(tmp_path, q_hyphen, generation=1, rg_path=rg_bin, use_rg=True)

    assert len(captured) == 1
    argv, kwargs = captured[0]
    assert kwargs.get("shell", False) is False
    assert "--no-config" in argv
    assert "--no-follow" in argv
    assert "--" in argv
    sep_idx = argv.index("--")
    assert argv[sep_idx + 1] == "-e"
    assert any(arg == "--iglob=*.a2l" for arg in argv[:sep_idx])

    assert res.engine == "rg"
    assert res.cancelled is False
    assert len(res.hits) == 1
    assert res.hits[0].name == "flags.a2l"
    ex = res.hits[0].excerpts[0]
    assert ex.line_no == 1
    assert ex.text[ex.col_start : ex.col_end] == "-e"


def test_search_directory_content_rg_utf8_char_offsets_and_cp1252_bytes_fallback(tmp_path: Path):
    from folio.search import detect_rg_executable, parse_search_query, search_directory_content

    rg_bin = detect_rg_executable()
    if rg_bin is None:
        pytest.skip("ripgrep (rg) is not installed on PATH")

    # Multibyte UTF-8: 'é' is 2 UTF-8 bytes but 1 Python char; byte offset != char offset
    utf8_file = tmp_path / "utf8_notes.txt"
    utf8_file.write_text("café résumé torque_val\n", encoding="utf-8")

    # Non-UTF-8 CP1252 line forces ripgrep JSON to emit base64 `lines.bytes`
    cp1252_file = tmp_path / "legacy_cp1252.txt"
    cp1252_file.write_bytes(b"caf\xe9 torque_cp1252\n")

    q = parse_search_query("torque", mode="content", regex_flag=False)
    res = search_directory_content(tmp_path, q, generation=2, rg_path=rg_bin, use_rg=True)
    assert res.engine == "rg"
    by_name = {h.name: h for h in res.hits}
    assert set(by_name.keys()) == {"utf8_notes.txt", "legacy_cp1252.txt"}

    ex_utf8 = by_name["utf8_notes.txt"].excerpts[0]
    assert ex_utf8.line_no == 1
    assert 0 <= ex_utf8.col_start < ex_utf8.col_end <= len(ex_utf8.text)
    assert ex_utf8.text[ex_utf8.col_start : ex_utf8.col_end].lower() == "torque"

    ex_cp = by_name["legacy_cp1252.txt"].excerpts[0]
    assert ex_cp.line_no == 1
    assert 0 <= ex_cp.col_start < ex_cp.col_end <= len(ex_cp.text)
    assert ex_cp.text[ex_cp.col_start : ex_cp.col_end].lower() == "torque"


def test_search_directory_content_rg_lookaround_exit2_and_nontext_ext_fallback_to_python(tmp_path: Path):
    from folio.search import detect_rg_executable, parse_search_query, search_directory_content

    rg_bin = detect_rg_executable()
    if rg_bin is None:
        pytest.skip("ripgrep (rg) is not installed on PATH")

    (tmp_path / "bench.txt").write_text("torque_max 240\ntorque_min 100\n", encoding="utf-8")
    _make_docx(tmp_path / "manual.docx", "Dyno torque_max envelope")

    # Lookaround `(?=a)b` causes rg exit code 2 -> transparent fallback to pure Python with 0 crashes
    q_unsat = parse_search_query("(?=a)b", mode="content", regex_flag=True)
    res_unsat = search_directory_content(tmp_path, q_unsat, generation=3, rg_path=rg_bin, use_rg=True)
    assert res_unsat.engine == "py"
    assert res_unsat.hits == ()
    assert res_unsat.cancelled is False

    # Lookaround `torque(?=_max)` causes rg exit code 2 -> pure Python finds exact matches in txt + docx
    q_lookahead = parse_search_query("torque(?=_max)", mode="content", regex_flag=True)
    res_lookahead = search_directory_content(tmp_path, q_lookahead, generation=4, rg_path=rg_bin, use_rg=True)
    assert res_lookahead.engine == "py"
    hits_by_name = {h.name: h for h in res_lookahead.hits}
    assert set(hits_by_name) == {"bench.txt", "manual.docx"}
    assert hits_by_name["bench.txt"].count == 1
    assert hits_by_name["bench.txt"].excerpts[0].line_no == 1

    # Non-text extension (.docx) bypasses rg and uses pure-Python OOXML scanner
    q_docx = parse_search_query("ext:docx torque_max", mode="content")
    res_docx = search_directory_content(tmp_path, q_docx, generation=5, rg_path=rg_bin, use_rg=True)
    assert res_docx.engine == "py"
    assert [h.name for h in res_docx.hits] == ["manual.docx"]


def test_search_directory_content_rg_cancellation_and_invalid_regex(tmp_path: Path):
    from folio.search import (
        SearchProgress,
        detect_rg_executable,
        parse_search_query,
        search_directory_content,
    )

    rg_bin = detect_rg_executable()
    if rg_bin is None:
        pytest.skip("ripgrep (rg) is not installed on PATH")

    for i in range(40):
        (tmp_path / f"f_{i:02d}.txt").write_text(f"torque_line_{i}\n", encoding="utf-8")

    q = parse_search_query("torque_line", mode="content")

    # Pre-cancelled event stops immediately
    pre_cancel = threading.Event()
    pre_cancel.set()
    res_pre = search_directory_content(
        tmp_path, q, generation=6, cancel_event=pre_cancel, rg_path=rg_bin, use_rg=True
    )
    assert res_pre.cancelled is True
    assert res_pre.hits == ()

    # Mid-stream cancellation on first SearchProgress with deterministic advancing clock
    mid_cancel = threading.Event()
    seen_progress = 0
    now = [0.0]

    def _step_clock() -> float:
        now[0] += 0.25
        return now[0]

    def _on_event(ev) -> None:
        nonlocal seen_progress
        if isinstance(ev, SearchProgress):
            seen_progress += 1
            mid_cancel.set()

    res_mid = search_directory_content(
        tmp_path,
        q,
        generation=7,
        cancel_event=mid_cancel,
        on_event=_on_event,
        rg_path=rg_bin,
        use_rg=True,
        max_seconds=60.0,
        clock=_step_clock,
    )
    assert seen_progress >= 1
    assert res_mid.cancelled is True

    # Invalid regex returns immediately with stop_reason="invalid_regex"
    q_bad = parse_search_query("[unclosed", mode="content", regex_flag=True)
    res_bad = search_directory_content(tmp_path, q_bad, generation=8, rg_path=rg_bin, use_rg=True)
    assert res_bad.hits == ()
    assert res_bad.stop_reason == "invalid_regex"


def test_search_directory_content_python_fallback_denied_health_cache_mounts_and_budgets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from folio.search import parse_search_query, search_directory_content

    ok_dir = tmp_path / "ok_dir"
    ok_dir.mkdir()
    (ok_dir / "good.txt").write_text("torque_found\n", encoding="utf-8")

    offline_dir = tmp_path / "offline_dir"
    offline_dir.mkdir()
    (offline_dir / "offline_secret.txt").write_text("torque_found\n", encoding="utf-8")

    remote_dir = tmp_path / "remote_mount"
    remote_dir.mkdir()
    (remote_dir / "remote_secret.txt").write_text("torque_found\n", encoding="utf-8")

    q = parse_search_query("torque_found", mode="content")

    import folio.search as search_mod

    # 1. Pure-Python fallback when rg_path=None and rg absent on PATH + immutable health_cache
    monkeypatch.setattr(shutil, "which", lambda *_a, **_kw: None)
    if hasattr(search_mod, "which"):
        monkeypatch.setattr(search_mod, "which", lambda *_a, **_kw: None)
    ro_cache = MappingProxyType({norm_key(str(offline_dir)): "offline"})

    res_no_rg = search_directory_content(
        tmp_path,
        q,
        generation=1,
        rg_path=None,
        use_rg=True,
        health_cache=ro_cache,
    )
    assert res_no_rg.engine == "py"
    no_rg_names = {h.name for h in res_no_rg.hits}
    assert "good.txt" in no_rg_names
    assert "offline_secret.txt" not in no_rg_names

    # 1b. dev_for_path forces pure-Python mount-boundary walker and skips cross-device dir
    res_mount = search_directory_content(
        tmp_path,
        q,
        generation=11,
        use_rg=True,
        health_cache=ro_cache,
        dev_for_path=lambda p: 999 if p == str(remote_dir) else 100,
        stay_on_filesystem=True,
    )
    assert res_mount.engine == "py"
    mount_names = {h.name for h in res_mount.hits}
    assert "good.txt" in mount_names
    assert "offline_secret.txt" not in mount_names
    assert "remote_secret.txt" not in mount_names
    assert res_mount.skipped_mounts == 1

    # 2. PathHealthCache must be treated strictly read-only off-thread
    hc = PathHealthCache()
    hc.set(offline_dir, "offline")

    def _forbid_mutation(*_a, **_kw):
        raise AssertionError("search_directory_content must not mutate health_cache")

    monkeypatch.setattr(hc, "set", _forbid_mutation)
    monkeypatch.setattr(hc, "get_or_probe", _forbid_mutation)
    res_hc = search_directory_content(
        tmp_path, q, generation=2, use_rg=False, health_cache=hc
    )
    assert "offline_secret.txt" not in {h.name for h in res_hc.hits}
    assert "good.txt" in {h.name for h in res_hc.hits}

    # 3. chmod 000 denied directory skipped cleanly (guarded if running as uid 0)
    if os.name != "nt" and os.geteuid() != 0:
        denied_dir = tmp_path / "denied_dir"
        denied_dir.mkdir()
        (denied_dir / "denied_secret.txt").write_text("torque_found\n", encoding="utf-8")
        os.chmod(denied_dir, 0o000)
        try:
            res_denied = search_directory_content(tmp_path, q, generation=3, use_rg=False)
            assert res_denied.engine == "py"
            assert res_denied.denied >= 1
            assert "denied_secret.txt" not in {h.name for h in res_denied.hits}
            assert "good.txt" in {h.name for h in res_denied.hits}
        finally:
            os.chmod(denied_dir, 0o700)

    # 4. Budget caps: max_dirs, max_seconds (deterministic clock), and max_hits
    budget_root = tmp_path / "budgets"
    budget_root.mkdir()
    for i in range(40):
        d = budget_root / f"d_{i:02d}"
        d.mkdir()
        (d / f"hit_{i:02d}.txt").write_text("torque_budget\n", encoding="utf-8")

    q_b = parse_search_query("torque_budget", mode="content")

    res_dir_cap = search_directory_content(budget_root, q_b, generation=4, use_rg=False, max_dirs=3)
    assert res_dir_cap.dirs_scanned <= 3
    assert res_dir_cap.stop_reason == "dir_cap"

    ticks = iter([0.0, 0.0, 5.0])
    res_time_cap = search_directory_content(
        budget_root,
        parse_search_query("zzz_no_match", mode="content"),
        generation=5,
        use_rg=False,
        max_seconds=1.0,
        clock=lambda: next(ticks, 5.0),
    )
    assert res_time_cap.stop_reason == "time_cap"

    res_hit_cap = search_directory_content(budget_root, q_b, generation=6, use_rg=False, max_hits=2)
    assert len(res_hit_cap.hits) == 2
    assert res_hit_cap.stop_reason == "hit_cap"


# ---------------------------------------------------------------------------
# Match-centered Dossier preview builder
# ---------------------------------------------------------------------------


def test_build_match_centered_preview_centers_around_line_with_marker_and_clamps_edges(tmp_path: Path):
    from folio.search import build_match_centered_preview

    f = tmp_path / "hundred.a2l"
    f.write_text("\n".join(f"line {n:03d} torque_data" for n in range(1, 101)) + "\n", encoding="utf-8")

    prev = build_match_centered_preview(
        str(f),
        line_no=40,
        col_start=9,
        col_end=15,
        match_index=1,
        total_matches=4,
        radius=6,
        query_label="torque",
    )
    assert isinstance(prev, FilePreview)
    assert prev.kind == "text"
    assert prev.head_lines[0].startswith("MATCH 2/4")
    assert "L0040" in prev.head_lines[0]

    body = "\n".join(prev.head_lines)
    assert "▸ L0040 │" in body
    assert "line 040 torque_data" in body
    for n in range(34, 47):
        assert f"L{n:04d}" in body
    # Strictly centered — must NOT dump head/tail outside [34..46]
    assert "line 001 torque_data" not in body
    assert "line 033 torque_data" not in body
    assert "line 047 torque_data" not in body
    assert "line 100 torque_data" not in body
    assert "Match 2/4" in prev.note
    assert "L40" in prev.note

    # Clamps cleanly near start (line 2) and end (line 99)
    prev_start = build_match_centered_preview(str(f), line_no=2, radius=6)
    body_start = "\n".join(prev_start.head_lines)
    assert "▸ L0002 │" in body_start
    assert "L0001" in body_start
    assert "L0008" in body_start
    assert "L0000" not in body_start

    prev_end = build_match_centered_preview(str(f), line_no=99, radius=6)
    body_end = "\n".join(prev_end.head_lines)
    assert "▸ L0099 │" in body_end
    assert "L0093" in body_end
    assert "L0100" in body_end


def test_build_match_centered_preview_strips_cwe150_escapes_and_caps_line_length(tmp_path: Path):
    from folio.search import build_match_centered_preview

    f = tmp_path / "evil.log"
    lines = [f"normal line {i}" for i in range(1, 50)]
    lines[38] = "\x1b]0;bad_title\x07before context"
    lines[39] = "\x1b[31mTORQUE_HIT\x1b[0m \x07\x9b1m" + ("Z" * 300)
    lines[40] = "after\x08context"
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")

    prev = build_match_centered_preview(
        str(f),
        line_no=40,
        match_index=0,
        total_matches=1,
        radius=3,
        query_label="\x1b[31mtorque\x1b[0m",
    )
    for item in (*prev.head_lines, *prev.tail_lines, prev.note):
        assert not _has_control_or_escape(item)
        assert "\x1b" not in item
        assert "\x07" not in item
        assert "\x9b" not in item

    active_rows = [row for row in prev.head_lines if "▸ L0040 │" in row]
    assert len(active_rows) == 1
    assert "TORQUE_HIT" in active_rows[0]
    assert len(active_rows[0]) <= 185  # Prefix + 160-char text cap


def test_build_match_centered_preview_handles_symlink_missing_invalid_and_denied_paths(tmp_path: Path):
    from folio.search import build_match_centered_preview

    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET_SHOULD_NOT_LEAK\n", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(secret)

    # Symlink rejected without leaking target content
    prev_link = build_match_centered_preview(str(link), line_no=1)
    assert isinstance(prev_link, FilePreview)
    assert "SECRET_SHOULD_NOT_LEAK" not in "\n".join(prev_link.head_lines)

    # Missing file returns safe FilePreview without raising
    prev_missing = build_match_centered_preview(str(tmp_path / "missing.txt"), line_no=1)
    assert isinstance(prev_missing, FilePreview)

    # Invalid path (embedded NUL) returns safe FilePreview without raising
    prev_invalid = build_match_centered_preview(f"{tmp_path}/bad\x00path.txt", line_no=1)
    assert isinstance(prev_invalid, FilePreview)

    # Permission denied (guarded if uid 0)
    if os.name != "nt" and os.geteuid() != 0:
        denied = tmp_path / "denied.txt"
        denied.write_text("SECRET_DENIED_CONTENT\n", encoding="utf-8")
        os.chmod(denied, 0o000)
        try:
            prev_denied = build_match_centered_preview(str(denied), line_no=1)
            assert isinstance(prev_denied, FilePreview)
            assert "SECRET_DENIED_CONTENT" not in "\n".join(prev_denied.head_lines)
        finally:
            os.chmod(denied, 0o600)


def test_build_match_centered_preview_safe_non_dumping_fallback_for_non_line_and_binary(tmp_path: Path):
    from folio.search import build_match_centered_preview

    txt = tmp_path / "doc.txt"
    txt.write_text("RAW_LINE_SHOULD_NOT_DUMP\nSECOND_LINE\n", encoding="utf-8")

    # Non-line match (line_no <= 0) returns safe non-dumping MATCH preview
    prev_zero = build_match_centered_preview(
        str(txt), line_no=0, match_index=0, total_matches=3, query_label="torque"
    )
    assert isinstance(prev_zero, FilePreview)
    assert prev_zero.kind == "text"
    assert prev_zero.encoding == "MATCH"
    assert prev_zero.tail_lines == ()
    assert "MATCH 1/3" in prev_zero.head_lines[0]
    assert "RAW_LINE_SHOULD_NOT_DUMP" not in "\n".join(prev_zero.head_lines)

    # Binary file even with line_no=1 must NOT dump raw binary bytes
    binf = tmp_path / "fw.bin"
    binf.write_bytes(b"\x00\x01\x02BINARY_SECRET_PAYLOAD\x00\xff\xfe\x00")
    prev_bin = build_match_centered_preview(
        str(binf), line_no=1, match_index=0, total_matches=2, query_label="torque"
    )
    assert isinstance(prev_bin, FilePreview)
    assert prev_bin.kind == "text"
    assert prev_bin.encoding == "MATCH"
    assert prev_bin.tail_lines == ()
    joined_bin = "\n".join(prev_bin.head_lines)
    assert "BINARY_SECRET_PAYLOAD" not in joined_bin
    assert "\x00" not in joined_bin


def test_e5_f12_f21_redos_benign_bypasses_and_midstring_ext_spaces():
    """E5 regression for F-12 (benign alternations + ReDoS bypasses) and F-21 (mid-string ext)."""
    from folio.search import parse_search_query, validate_regex

    # Benign disjoint quantified alternations must compile cleanly
    for benign in (r"([a-z]|[0-9])+", r"(\d|_)+", r"(\w|\.)+", r"([A-Z]|-)+", r"(\s|;)+"):
        pat, err = validate_regex(benign)
        assert pat is not None, f"Benign regex falsely rejected: {benign!r} -> {err!r}"
        assert err == ""

    # Exponential / polynomial ReDoS bypass patterns must be rejected cleanly
    for evil in (r"(?i:a|aa)+$", r"(ax|[a-z]x)+$", r"(a?){24}a{24}", r"a*a*a*a*a*b"):
        pat, err = validate_regex(evil)
        assert pat is None, f"ReDoS pattern bypassed guard: {evil!r}"
        assert err != ""

    # Mid-string ext: collapses only the removed token's separator space
    q = parse_search_query("foo ext:c bar", mode="content")
    assert q.extensions == (".c",)
    assert q.pattern == "foo bar"


def test_e5_f10_f11_f17_ooxml_location_escape_pdftotext_cap_and_bounded_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """E5 regression for F-10 (OOXML location CWE-150), F-11 (pdftotext 4MiB cap), F-17 (bounded line read)."""
    import io
    import sys
    import time
    import folio.search as search_mod
    from folio.search import build_match_centered_preview, search_files

    # F-10: Crafted OOXML ZIP member name with OSC/CSI escapes must be sanitized in MatchExcerpt.location
    evil_docx = tmp_path / "crafted.docx"
    with zipfile.ZipFile(evil_docx, "w") as zf:
        zf.writestr(
            "word/\x1b]52;c;ZHVtbXk=\x07\x1b[31mpwn.xml",
            "<w:document><w:body><w:t>TORQUE_SAFE_HIT</w:t></w:body></w:document>",
        )
    res_ox = search_files([str(evil_docx)], "TORQUE_SAFE_HIT", generation=1)
    assert len(res_ox.matches) == 1
    fm = next(iter(res_ox.matches.values()))
    assert "\x1b" not in fm.excerpts[0].location
    assert "\x07" not in fm.excerpts[0].location

    # F-11: pdftotext outputting >4 MiB must NOT deadlock or drop text (returns capped 'ok' quickly)
    fake_pdf = tmp_path / "huge.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%%EOF")
    helper = tmp_path / "fake_pdftotext.py"
    helper.write_text(
        "import sys\n"
        "chunk = b'TORQUE_PDF_BIG ' * 4096\n"
        "for _ in range(90):\n"
        "    try:\n"
        "        sys.stdout.buffer.write(chunk)\n"
        "        sys.stdout.buffer.flush()\n"
        "    except BrokenPipeError:\n"
        "        break\n",
        encoding="utf-8",
    )
    real_popen = subprocess.Popen

    def _fake_popen(argv, *args, **kwargs):
        if argv and argv[0] == "/fake/pdftotext":
            return real_popen([sys.executable, str(helper)], *args, **kwargs)
        return real_popen(argv, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda name: "/fake/pdftotext" if name == "pdftotext" else None)
    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    t0 = time.monotonic()
    txt, st = search_mod._extract_pdf_text(str(fake_pdf), str(fake_pdf))
    elapsed = time.monotonic() - t0
    assert st == "ok"
    assert "TORQUE_PDF_BIG" in txt
    assert elapsed < 3.0, f"F-11 pipe deadlock detected: elapsed={elapsed:.2f}s"

    # F-17: 5 MiB single-line file (no newline) scans line-1 bounded prefix and stays bounded in preview
    big_single = tmp_path / "minified.js"
    big_single.write_bytes(b"TORQUE_START_TOKEN " + b"x" * (5 * 1024 * 1024))
    res_big = search_files([str(big_single)], "TORQUE_START_TOKEN", generation=2)
    assert norm_key(str(big_single)) in res_big.matches
    assert res_big.partial == 1
    pv = build_match_centered_preview(str(big_single), line_no=1, query_label="TORQUE_START_TOKEN")
    assert pv.kind == "text"
    assert any("TORQUE_START_TOKEN" in ln for ln in pv.head_lines)
