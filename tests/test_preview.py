"""Unit tests for folio.preview: bounded head/tail text, binary hex, encrypted PDF, symlink safety."""
from __future__ import annotations

import zipfile
from pathlib import Path

from folio.preview import HEAD_BYTES, read_file_preview


def test_text_preview_reads_head_and_tail_bounded(tmp_path: Path):
    big = tmp_path / "telemetry.log"
    lines = [f"row-{i:05d} torque_nm=242.5 stator_c=71.2\n" for i in range(1200)]
    big.write_text("".join(lines), encoding="utf-8")
    assert big.stat().st_size > HEAD_BYTES

    pv = read_file_preview(big)
    assert pv.kind == "text"
    assert pv.encoding == "UTF-8"
    assert pv.truncated is True
    assert "row-00000" in pv.head_lines[0]
    assert any("row-01199" in ln for ln in pv.tail_lines)


def test_binary_preview_renders_hex_and_strings(tmp_path: Path):
    bin_file = tmp_path / "ecu_image.bin"
    bin_file.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00TORQUE_CAL_V4\x00\x00\x00BOOTLOADER_OK\x00")

    pv = read_file_preview(bin_file)
    assert pv.kind == "binary"
    assert pv.hex_lines[0].startswith("000000  4D 5A 90 00")
    assert "TORQUE_CAL_V4" in pv.strings
    assert "BOOTLOADER_OK" in pv.strings


def test_encrypted_pdf_empty_and_symlink_report_honestly(tmp_path: Path):
    enc = tmp_path / "locked.pdf"
    enc.write_bytes(b"%PDF-1.7\n1 0 obj << /Encrypt 2 0 R >>\n%%EOF\n")
    assert read_file_preview(enc).kind == "encrypted"

    empty = tmp_path / "blank.txt"
    empty.write_bytes(b"")
    assert read_file_preview(empty).kind == "empty"

    secret = tmp_path / "secret.txt"
    secret.write_text("top secret", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(secret)
    pv = read_file_preview(link)
    assert pv.kind == "link"
    assert "not followed" in pv.note.lower()

    missing = read_file_preview(tmp_path / "missing.txt")
    assert missing.kind == "error"


def test_zip_preview_lists_manifest_and_flags_corrupt_zip(tmp_path: Path):
    arc = tmp_path / "deliverable.zip"
    with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("calibration/torque_map.a2l", "TORQUE_MAX = 420\n" * 20)
        zf.writestr("readme.md", "# Release\n")

    pv = read_file_preview(arc)
    assert pv.kind == "text"
    assert pv.encoding == "ZIP"
    assert any("calibration/torque_map.a2l" in ln for ln in pv.head_lines)
    assert "z Extract" in pv.note

    bad = tmp_path / "corrupt.zip"
    bad.write_bytes(b"PK\x03\x04corrupt_not_valid_zip_payload")
    pv_bad = read_file_preview(bad)
    assert pv_bad.kind == "error"
    assert "ZIP" in pv_bad.note


def test_bigscreen_preview_parameters_expand_text_hex_and_zip_safely(tmp_path: Path):
    txt = tmp_path / "long_cal.a2l"
    txt.write_text("".join(f"line-{i:03d} {'X' * 140}\n" for i in range(60)), encoding="utf-8")
    pv_txt = read_file_preview(
        txt,
        max_head_lines=32,
        max_tail_lines=8,
        max_line_len=160,
    )
    assert pv_txt.kind == "text"
    assert len(pv_txt.head_lines) == 32
    assert len(pv_txt.tail_lines) == 8
    assert "line-031" in pv_txt.head_lines[-1]
    assert "line-059" in pv_txt.tail_lines[-1]
    # 160-char line budget preserves more than default 120 chars
    assert len(pv_txt.head_lines[0]) > 130

    raw = bytes([i % 256 for i in range(300)]) + b"\x00" + b"\x00".join(
        f"TOKEN_{idx:02d}".encode("ascii") for idx in range(15)
    )
    bin_f = tmp_path / "wide.bin"
    bin_f.write_bytes(raw)
    pv_bin = read_file_preview(bin_f, hex_bytes=256, hex_width=16, max_strings=12)
    assert pv_bin.kind == "binary"
    assert len(pv_bin.hex_lines) == 16  # 256 / 16
    assert pv_bin.hex_lines[0].startswith("000000  00 01 02 03 04 05 06 07  08 09 0A 0B 0C 0D 0E 0F")
    assert pv_bin.hex_lines[1].startswith("000010  ")
    assert len(pv_bin.strings) == 12

    arc = tmp_path / "many.zip"
    with zipfile.ZipFile(arc, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i in range(30):
            zf.writestr(f"part_{i:02d}.txt", f"payload {i}\n")
    pv_zip = read_file_preview(arc, max_zip_lines=24)
    assert pv_zip.kind == "text"
    assert pv_zip.encoding == "ZIP"
    assert len(pv_zip.head_lines) == 24
    assert pv_zip.truncated is True
    assert any("+6 more" in ln for ln in pv_zip.tail_lines)
