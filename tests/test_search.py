"""Unit tests for folio.search: text, binary ASCII/UTF-16LE, OOXML, unsupported & cancel."""
from __future__ import annotations

import threading
import zipfile
from pathlib import Path

from folio.models import Entry, norm_key
from folio.search import apply_match_counts, search_files


def _make_docx(path: Path, body_text: str) -> None:
    xml = f'<w:document><w:body><w:p><w:r><w:t>{body_text}</w:t></w:r></w:p></w:body></w:document>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


def test_search_finds_text_binary_ascii_utf16le_and_ooxml_matches(tmp_path: Path):
    txt = tmp_path / "map.a2l"
    txt.write_text("HEADER\nTORQUE_LIMIT_MAX 240\nEND\n", encoding="utf-8")

    binf = tmp_path / "ecu.bin"
    binf.write_bytes(b"\x00\x01" + b"torque_ascii" + b"\x00\x00" + "Torque_Wide".encode("utf-16-le") + b"\x00\x00")

    docx = tmp_path / "review.docx"
    _make_docx(docx, "Verified peak torque envelope on dyno run 4")

    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.7\ntorque\n%%EOF")

    res = search_files([str(txt), str(binf), str(docx), str(pdf)], "torque", generation=1)
    assert res.cancelled is False
    assert res.searched_files == 3
    assert res.unsupported == 1  # PDF honestly counted as unsupported

    assert norm_key(str(txt)) in res.matches
    assert res.matches[norm_key(str(txt))].excerpts[0].location == "L0002"

    bin_hit = res.matches[norm_key(str(binf))]
    assert bin_hit.count == 2
    locs = {e.location.split()[-1] for e in bin_hit.excerpts}
    assert locs == {"ASCII", "UTF-16LE"}

    doc_hit = res.matches[norm_key(str(docx))]
    assert doc_hit.count == 1
    assert doc_hit.excerpts[0].location == "word/document.xml"


def test_search_handles_corrupt_ooxml_symlinks_and_cancellation(tmp_path: Path):
    bad_docx = tmp_path / "corrupt.docx"
    bad_docx.write_bytes(b"not a zip file")

    real = tmp_path / "real.txt"
    real.write_text("torque match\n", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(real)

    res = search_files([str(bad_docx), str(link), str(real)], "torque", generation=2)
    assert res.unsupported == 2  # corrupt docx + symlink not followed
    assert res.searched_files == 1
    assert len(res.matches) == 1

    ev = threading.Event()
    ev.set()
    cancelled = search_files([str(real)], "torque", generation=3, cancel_event=ev)
    assert cancelled.cancelled is True
    assert cancelled.searched_files == 0


def test_apply_match_counts_rolls_up_folder_totals():
    f1 = Entry(uid=norm_key("/p/sub/a.txt"), name="a.txt", kind="file", path="/p/sub/a.txt")
    f2 = Entry(uid=norm_key("/p/sub/b.txt"), name="b.txt", kind="file", path="/p/sub/b.txt")
    sub = Entry(uid=norm_key("/p/sub"), name="sub", kind="folder", path="/p/sub", children=[f1, f2])
    root = Entry(uid=norm_key("/p"), name="p", kind="folder", path="/p", children=[sub])

    from folio.search import FileMatch

    total = apply_match_counts(
        root,
        {
            norm_key("/p/sub/a.txt"): FileMatch("/p/sub/a.txt", 3, ()),
            norm_key("/p/sub/b.txt"): FileMatch("/p/sub/b.txt", 2, ()),
        },
    )
    assert total == 5
    assert f1.matches == 3
    assert sub.matches == 5
    assert root.matches == 5
