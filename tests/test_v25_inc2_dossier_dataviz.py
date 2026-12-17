"""FL-2 tests: Dossier visual intelligence (stacked composition, recency spark, binary entropy)."""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from folio.app import FolioApp
from folio.preview import ByteProfile, compute_byte_profile, read_file_preview
from folio.themes import (
    PALETTES,
    render_byte_profile_bar,
    render_recency_spark,
    render_stacked_composition,
    resolve_dossier_tier,
)


def test_dossier_tier_thresholds() -> None:
    assert resolve_dossier_tier(28, 34) == "S"
    assert resolve_dossier_tier(44, 16) == "S"
    assert resolve_dossier_tier(44, 30) == "M"
    assert resolve_dossier_tier(60, 34) == "L"


def test_stacked_composition_obeys_dataviz_laws_1_3_4() -> None:
    pal = PALETTES["corgi"].tokens

    # Law 4: empty / zero draws inked track `·`
    empty = render_stacked_composition([], 20, pal).plain
    assert empty == "·" * 20
    zero = render_stacked_composition([("A", 0), ("B", 0)], 20, pal).plain
    assert zero == "·" * 20

    # Law 1 + Law 3: distinct greyscale glyphs & tiny slice still gets >= 1 cell
    bar = render_stacked_composition([("A2L", 10_000), ("BIN", 1), ("CSV", 2_000)], 24, pal).plain
    assert len(bar) == 24
    assert "█" in bar and "▓" in bar and "▒" in bar


def test_recency_spark_states_window_and_tracks_older_files() -> None:
    pal = PALETTES["corgi"].tokens
    now = 1_750_000_000.0
    mtimes = [
        now - 1 * 86400,
        now - 1 * 86400,
        now - 10 * 86400,
        now - 90 * 86400,  # older than 30d window
    ]
    sp = render_recency_spark(mtimes, 14, pal, now=now, window_days=30).plain
    assert "3/30d" in sp
    assert "(+1 old)" in sp
    assert "·" in sp  # Law 4 inked quiet days
    assert any(ch in sp for ch in "▁▂▃▄▅▆▇█")


def test_compute_byte_profile_and_read_file_preview(tmp_path: Path) -> None:
    # Empty -> None
    assert compute_byte_profile(b"") is None

    # All NULs -> ZERO/PAD, entropy 0.0
    p_zero = compute_byte_profile(b"\x00" * 256)
    assert isinstance(p_zero, ByteProfile)
    assert p_zero.verdict == "ZERO/PAD"
    assert p_zero.entropy == 0.0
    assert p_zero.nul_pct == 100.0

    # Uniform 0..255 bytes -> entropy 8.0 -> PACKED/ENC
    high_ent = bytes(range(256)) * 4
    p_enc = compute_byte_profile(high_ent)
    assert p_enc is not None
    assert p_enc.entropy >= 7.9
    assert p_enc.verdict == "PACKED/ENC"

    # File preview wires ByteProfile on binary files and omits it on text files
    bin_file = tmp_path / "ecu_pack.bin"
    bin_file.write_bytes(high_ent)
    prev_bin = read_file_preview(bin_file)
    assert prev_bin.kind == "binary"
    assert prev_bin.byte_profile is not None
    assert prev_bin.byte_profile.verdict == "PACKED/ENC"

    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("calibration ok\n", encoding="utf-8")
    prev_txt = read_file_preview(txt_file)
    assert prev_txt.kind == "text"
    assert prev_txt.byte_profile is None

    # Tier S compact vs Tier M full bar rendering
    pal = PALETTES["ledger"].tokens
    s_bar = render_byte_profile_bar(10.0, 20.0, 70.0, 7.65, "PACKED/ENC", 26, pal, tier="S").plain
    m_bar = render_byte_profile_bar(10.0, 20.0, 70.0, 7.65, "PACKED/ENC", 48, pal, tier="M").plain
    assert "H=7.65/8" in s_bar and "PACKED/ENC" in s_bar
    assert "█" in m_bar and "▓" in m_bar and "░" in m_bar


@pytest.mark.asyncio
async def test_pilot_dossier_renders_stacked_profile_activity_and_binary_entropy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folio_home = tmp_path / "_isolated_folio_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("FOLIO_HOME", str(folio_home))

    ws = tmp_path / "ev_project"
    ws.mkdir()
    (ws / "torque.a2l").write_text("/* a2l */\n", encoding="utf-8")
    (ws / "dyno.csv").write_text("rpm,nm\n1000,120\n", encoding="utf-8")
    fw = ws / "image.bin"
    fw.write_bytes(bytes(range(256)) * 2)

    # Set one file older than 30 days so (+1 old) is exercised too
    old_ts = time.time() - 60 * 86400
    os.utime(ws / "dyno.csv", (old_ts, old_ts))

    bm = folio_home / "bookmarks.json"
    app = FolioApp(initial_path=ws, bookmarks_path=bm, fs_watch_enabled=False, no_plugins=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        for _ in range(20):
            await pilot.pause(0.05)
            if not app.scan_running:
                break

        # Folder Dossier: FORMAT PROFILE + stacked bar + % share + ACTIVITY sparkline
        insp_body = app.query_one("#inspector-body").render()
        plain = insp_body.plain if hasattr(insp_body, "plain") else str(insp_body)
        assert "FORMAT PROFILE" in plain
        assert "█" in plain and "▓" in plain and "▒" in plain
        assert "%" in plain
        assert "ACTIVITY" in plain
        assert "/30d" in plain

        # Move cursor down to `image.bin` and confirm binary entropy bar renders
        for _ in range(5):
            await pilot.press("down")
            await pilot.pause(0.08)
            sel = app.selected_entry()
            if sel is not None and sel.name == "image.bin":
                break
        await pilot.pause(0.15)
        bin_body = app.query_one("#inspector-body").render()
        bin_plain = bin_body.plain if hasattr(bin_body, "plain") else str(bin_body)
        assert "BINARY HEX + STRINGS PREVIEW" in bin_plain
        assert "H=8.00/8" in bin_plain
        assert "PACKED/ENC" in bin_plain
        assert "TXT" in bin_plain and "BIN" in bin_plain and "NUL" in bin_plain
