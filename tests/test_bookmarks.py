"""Unit tests for folio.bookmarks: atomic persistence, [1]-[9] slots, recents, corruption safety."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from folio.bookmarks import (
    ARCHIVE_GROUP,
    DEFAULT_GROUP,
    MAX_COMMAND_HISTORY,
    MAX_PINS_PER_GROUP,
    MAX_RECENTS,
    BookmarkStore,
    default_config_dir,
)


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


def test_pin_enforces_nine_slot_cap_per_group(tmp_path: Path):
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    for i in range(MAX_PINS_PER_GROUP):
        folder = tmp_path / f"dir_{i}"
        folder.mkdir()
        store.pin(str(folder), group="Work")
    extra = tmp_path / "dir_overflow"
    extra.mkdir()
    with pytest.raises(ValueError, match="Maximum of 9"):
        store.pin(str(extra), group="Work")

    # Different group has its own independent 9-slot capacity
    bm_client = store.pin(str(extra), group="Clients")
    assert bm_client.group == "Clients"
    assert store.get_pin(1, group="Clients") == bm_client


def test_recents_deduplicate_cap_and_track_last_root(tmp_path: Path):
    base = datetime(2026, 12, 9, 10, 0, 0)
    ticks = iter([base + timedelta(minutes=i) for i in range(MAX_RECENTS + 10)])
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


def test_v1_schema_migrates_cleanly_to_v2(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    d1 = tmp_path / "legacy_proj"
    d1.mkdir()
    store_file.write_text(
        json.dumps({
            "version": 1,
            "last_root": str(d1),
            "pins": [{"label": "Legacy", "path": str(d1)}],
            "recents": [{"label": "Legacy", "path": str(d1), "last_opened": "2026-12-09T10:00:00"}],
        }),
        encoding="utf-8",
    )

    store = BookmarkStore(storage_path=store_file)
    assert store.storage_error == ""
    assert store.groups() == (DEFAULT_GROUP,)
    assert store.get_pin(1, group=DEFAULT_GROUP).label == "Legacy"

    # Writing a new destination upgrades the persisted file to v2 without losing v1 data
    dst = tmp_path / "releases"
    dst.mkdir()
    store.record_destination(str(dst), group=DEFAULT_GROUP)
    saved = json.loads(store_file.read_text(encoding="utf-8"))
    assert saved["version"] == 2
    assert saved["pins"][0]["label"] == "Legacy"
    assert saved["destinations"][0]["label"] == "releases"


def test_archive_frecency_offline_and_recent_destinations(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    work_a = tmp_path / "work_a"
    client_b = tmp_path / "client_b"
    gone = tmp_path / "offline_drive"
    dest_w = tmp_path / "dest_work"
    dest_c = tmp_path / "dest_client"
    for p in (work_a, client_b, dest_w, dest_c):
        p.mkdir()

    store = BookmarkStore(storage_path=store_file)
    store.pin(str(work_a), group="Work")
    store.pin(str(client_b), group="Clients")
    store.pin(str(gone), group="Work")  # does not exist -> offline

    store.record_recent(str(client_b))
    store.record_recent(str(client_b))
    store.record_recent(str(work_a))

    # Archive work_a -> Archive group appears and active pins exclude it
    assert store.toggle_archive(str(work_a)) is True
    assert ARCHIVE_GROUP in store.groups()
    assert store.is_pinned(str(work_a)) is False
    assert len(store.pins_in_group(ARCHIVE_GROUP)) == 1

    # Frecency ranks active roots above archived and flags offline roots honestly
    summaries = store.all_roots_by_frecency()
    assert summaries[0].label == "client_b"
    assert summaries[-1].archived is True
    offline_rec = next(s for s in summaries if s.label == "offline_drive")
    assert offline_rec.offline is True

    # Recent destinations prioritize the active group
    store.record_destination(str(dest_w), group="Work")
    store.record_destination(str(dest_w), group="Work")
    store.record_destination(str(dest_c), group="Clients")
    assert store.recent_destinations(group="Clients", limit=2)[0].label == "dest_client"
    assert store.recent_destinations(group="Work", limit=2)[0].label == "dest_work"


def test_preferences_persist_and_survive_reload(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    store = BookmarkStore(storage_path=store_file)
    assert store.get_pref("palette", "corgi") == "corgi"

    store.set_pref("palette", "darkside")
    store.set_pref("bar_form", "braille")
    store.set_pref("sort_mode", "size_desc")
    store.set_pref("active_group", "Work")

    reloaded = BookmarkStore(storage_path=store_file)
    assert reloaded.get_pref("palette") == "darkside"
    assert reloaded.get_pref("bar_form") == "braille"
    assert reloaded.get_pref("sort_mode") == "size_desc"
    assert reloaded.get_pref("active_group") == "Work"
    assert reloaded.preferences == {
        "palette": "darkside",
        "bar_form": "braille",
        "sort_mode": "size_desc",
        "active_group": "Work",
    }


def test_recent_commands_persist_deduplicate_and_cap(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    store = BookmarkStore(storage_path=store_file)
    for i in range(MAX_COMMAND_HISTORY + 3):
        store.record_command(f"> my-cmd-{i}")

    assert len(store.recent_commands) == MAX_COMMAND_HISTORY
    assert store.recent_commands[0] == f"my-cmd-{MAX_COMMAND_HISTORY + 2}"

    # Re-running an older command moves it to MRU front without duplicating
    store.record_command("my-cmd-5")
    assert store.recent_commands[0] == "my-cmd-5"
    assert len(store.recent_commands) == MAX_COMMAND_HISTORY

    reloaded = BookmarkStore(storage_path=store_file)
    assert reloaded.recent_commands == store.recent_commands


def test_rename_delete_group_and_relink_offline_root(tmp_path: Path):
    store_file = tmp_path / "bookmarks.json"
    work_a = tmp_path / "work_a"
    moved_dir = tmp_path / "work_a_relocated"
    offline_old = tmp_path / "missing_drive_d"
    dest_dir = tmp_path / "dest"
    for d in (work_a, moved_dir, dest_dir):
        d.mkdir()

    store = BookmarkStore(storage_path=store_file)
    store.pin(str(work_a), group="Work")
    store.pin(str(offline_old), label="DynoDrive", group="Work")
    store.record_recent(str(work_a))
    store.record_destination(str(dest_dir), group="Work")
    store.set_pref("active_group", "Work")

    # 1. Rename group 'Work' -> 'ECU' updates pins, recents, destinations, and saved pref
    updated = store.rename_group("Work", "ECU")
    assert updated >= 3
    assert "ECU" in store.groups()
    assert "Work" not in store.groups()
    assert store.get_pref("active_group") == "ECU"
    assert store.recent_destinations(group="ECU", limit=1)[0].label == "dest"

    # Rejects renaming reserved Archive group
    with pytest.raises(ValueError, match="reserved"):
        store.rename_group("ECU", ARCHIVE_GROUP)

    # 2. Relink offline_old -> moved_dir preserves group ('ECU') and custom label ('DynoDrive')
    summary = store.relink_path(str(offline_old), str(moved_dir))
    assert summary.offline is False
    assert summary.group == "ECU"
    assert summary.label == "DynoDrive"
    assert Path(summary.path).resolve() == moved_dir.resolve()
    assert any(Path(b.path).resolve() == moved_dir.resolve() for b in store.pins_in_group("ECU"))

    # 3. Delete group 'ECU' safely migrates all pins back to 'General' (zero lost folders)
    with pytest.raises(ValueError, match="built-in"):
        store.delete_group(DEFAULT_GROUP)
    migrated = store.delete_group("ECU")
    assert migrated >= 2
    assert "ECU" not in store.groups()
    assert len(store.pins_in_group(DEFAULT_GROUP)) == 2
    assert store.get_pref("active_group") == DEFAULT_GROUP

