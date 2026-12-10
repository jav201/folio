"""Unit tests for folio.preview: bounded head/tail text, binary hex, encrypted PDF, symlink safety."""
from __future__ import annotations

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
