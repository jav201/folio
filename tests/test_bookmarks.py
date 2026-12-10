"""Unit tests for folio.bookmarks: atomic persistence, [1]-[9] slots, recents, corruption safety."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from folio.bookmarks import MAX_PINS, MAX_RECENTS, BookmarkStore, default_config_dir


def test_pin_unpin_and_reload_persists_atomically(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    d1 = tmp_path / "proj_alpha"
    d2 = tmp_path / "proj_beta"
    d1.mkdir()
    d2.mkdir()

    store = BookmarkStore(storage_path=store_file)
    bm1 = store.pin(str(d1), label="Alpha")
    bm2 = store.pin(str(d2))
    assert bm1.label == "Alpha"
    assert bm2.label == "proj_beta"
    assert store.get_pin(1) == bm1
    assert store.get_pin(2) == bm2
    assert store.get_pin(3) is None
    assert store.is_pinned(str(d1)) is True

    # Re-pinning updates label without duplicating slot
    store.pin(str(d1), label="Alpha v2")
    assert len(store.pins) == 2
    assert store.get_pin(1).label == "Alpha v2"

    # Fresh instance reloads persisted state from disk
    reloaded = BookmarkStore(storage_path=store_file)
    assert [b.label for b in reloaded.pins] == ["Alpha v2", "proj_beta"]

    # Unpin removes and persists
    assert reloaded.unpin(str(d1)) is True
    assert reloaded.unpin(str(d1)) is False
    assert [b.label for b in BookmarkStore(storage_path=store_file).pins] == ["proj_beta"]


def test_pin_enforces_nine_slot_cap(tmp_path: Path):
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    for i in range(MAX_PINS):
        folder = tmp_path / f"dir_{i}"
        folder.mkdir()
        store.pin(str(folder))
    extra = tmp_path / "dir_overflow"
    extra.mkdir()
    with pytest.raises(ValueError, match="Maximum of 9"):
        store.pin(str(extra))


def test_recents_deduplicate_cap_and_track_last_root(tmp_path: Path):
    ticks = iter([datetime(2026, 12, 9, 10, i, 0) for i in range(15)])
    store_file = tmp_path / "bookmarks.json"
    store = BookmarkStore(storage_path=store_file, clock=lambda: next(ticks))

    dirs = []
    for i in range(MAX_RECENTS + 2):
        d = tmp_path / f"root_{i}"
        d.mkdir()
        dirs.append(d)
        store.record_recent(str(d))

    assert len(store.recents) == MAX_RECENTS
    assert store.last_root == str(dirs[-1].resolve())
    assert store.recents[0].label == dirs[-1].name

    # Re-opening an older root moves it to front without duplicating
    store.record_recent(str(dirs[-3]))
    assert store.recents[0].label == dirs[-3].name
    assert len(store.recents) == MAX_RECENTS


def test_corrupt_json_does_not_crash_or_overwrite_on_load(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    corrupt_bytes = "{not valid json"
    store_file.write_text(corrupt_bytes, encoding="utf-8")

    store = BookmarkStore(storage_path=store_file)
    assert store.pins == ()
    assert store.recents == ()
    assert "unreadable" in store.storage_error.lower()
    # Original corrupt file stays untouched on disk until an explicit write
    assert store_file.read_text(encoding="utf-8") == corrupt_bytes


def test_folio_home_env_overrides_config_dir(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "custom_home"))
    assert default_config_dir() == tmp_path / "custom_home"
