"""Unit tests for headless lazy folder/file explorer and cancellable BFS Root Finder."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from folio.explorer import (
    FindFinished,
    FindUpdate,
    find_under_root,
    list_directory_split,
    list_system_anchors,
    parent_directory,
)


def _make_sample_tree(root: Path) -> None:
    (root / "Clients" / "Acme_Auto" / "torque_bench").mkdir(parents=True)
    (root / "Clients" / "Acme_Auto" / "torque_bench" / "torque_sweep.a2l").write_bytes(b"A" * 512)
    (root / "EV_MOTOR_2026" / "calibration").mkdir(parents=True)
    (root / "EV_MOTOR_2026" / "calibration" / "torque_map.a2l").write_bytes(b"B" * 2048)
    (root / "EV_MOTOR_2026" / "calibration" / "ecu_v4.s19").write_bytes(b"S" * 4096)
    (root / "EV_MOTOR_2026" / "firmware").mkdir(parents=True)
    (root / "EV_MOTOR_2026" / "firmware" / "boot.s19").write_bytes(b"F" * 128)
    (root / ".git" / "objects").mkdir(parents=True)
    (root / ".git" / "objects" / "torque_obj").write_text("hidden git", encoding="utf-8")
    (root / "node_modules" / "torque_pkg").mkdir(parents=True)
    (root / "node_modules" / "torque_pkg" / "index.js").write_text("pkg", encoding="utf-8")
    (root / ".secret_dir").mkdir()
    (root / ".env").write_text("SECRET=1", encoding="utf-8")
    (root / "readme.md").write_text("hello", encoding="utf-8")


def test_list_system_anchors_windows_bitmask_decodes_drives_without_disk_probe():
    # Bits: C (2), D (3), Z (25)
    mask = (1 << 2) | (1 << 3) | (1 << 25)
    anchors = list_system_anchors(
        platform_name="nt",
        home=Path(r"C:\Users\operator"),
        drive_mask=mask,
    )
    assert [(a.label, a.path, a.kind) for a in anchors] == [
        ("~", r"C:\Users\operator", "home"),
        ("C:", "C:\\", "drive"),
        ("D:", "D:\\", "drive"),
        ("Z:", "Z:\\", "drive"),
    ]


def test_list_system_anchors_posix_includes_nonempty_mounts_and_skips_empty(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    nonempty_mnt = tmp_path / "mnt"
    (nonempty_mnt / "usb").mkdir(parents=True)
    empty_vol = tmp_path / "Volumes"
    empty_vol.mkdir()

    anchors = list_system_anchors(
        platform_name="posix",
        home=home,
        posix_mount_roots=(nonempty_mnt, empty_vol),
    )
    assert [(a.label, a.kind) for a in anchors] == [
        ("~", "home"),
        ("/", "root"),
        ("mnt", "mount"),
    ]
    assert anchors[2].path == str(nonempty_mnt)


def test_parent_directory_walks_up_and_stops_at_root(tmp_path: Path):
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    assert parent_directory(nested) == str(tmp_path / "a")
    assert parent_directory("/") is None


def test_list_directory_split_is_lazy_one_level_and_honors_hidden_and_sort(tmp_path: Path):
    _make_sample_tree(tmp_path)
    # Create explicit mtime/size differences in calibration
    cal = tmp_path / "EV_MOTOR_2026" / "calibration"
    small = cal / "aaa_small.csv"
    small.write_bytes(b"1" * 10)
    os.utime(small, (1_700_000_500, 1_700_000_500))
    os.utime(cal / "torque_map.a2l", (1_700_000_100, 1_700_000_100))
    os.utime(cal / "ecu_v4.s19", (1_700_000_200, 1_700_000_200))

    # Root listing hides dotfiles & .git by default, does NOT recurse into nested files
    root_listing = list_directory_split(tmp_path, show_hidden=False)
    assert root_listing.error == ""
    assert [f.name for f in root_listing.folders] == ["Clients", "EV_MOTOR_2026", "node_modules"]
    assert [f.name for f in root_listing.files] == ["readme.md"]

    # show_hidden=True reveals .git, .secret_dir, and .env
    root_all = list_directory_split(tmp_path, show_hidden=True)
    assert ".git" in [f.name for f in root_all.folders]
    assert ".secret_dir" in [f.name for f in root_all.folders]
    assert ".env" in [f.name for f in root_all.files]

    # Sort modes & extension labels on files
    by_size = list_directory_split(cal, sort_mode="size_desc")
    assert [f.name for f in by_size.files] == ["ecu_v4.s19", "torque_map.a2l", "aaa_small.csv"]
    assert [f.ext for f in by_size.files] == ["S19", "A2L", "CSV"]

    by_recent = list_directory_split(cal, sort_mode="modified_desc")
    assert by_recent.files[0].name == "aaa_small.csv"

    by_desc = list_directory_split(tmp_path, sort_mode="name_desc")
    assert [f.name for f in by_desc.folders] == ["node_modules", "EV_MOTOR_2026", "Clients"]


def test_list_directory_split_handles_missing_and_symlink_cycles_safely(tmp_path: Path):
    missing = list_directory_split(tmp_path / "does_not_exist")
    assert missing.folders == ()
    assert missing.files == ()
    assert missing.error != ""

    sub = tmp_path / "real_dir"
    sub.mkdir()
    link = tmp_path / "loop_link"
    link.symlink_to(tmp_path)

    listing = list_directory_split(tmp_path)
    assert [f.name for f in listing.folders] == ["real_dir"]
    assert any(f.name == "loop_link" and f.is_link and f.size is None for f in listing.files)


def test_find_under_root_multitoken_scope_ignored_dirs_and_ranking(tmp_path: Path):
    _make_sample_tree(tmp_path)

    # Multi-token spanning directory + filename; .git and node_modules skipped by default
    res = find_under_root(tmp_path, "torque", generation=1, scope="all", show_hidden=False)
    assert not res.cancelled
    assert not res.truncated
    rels = [h.rel_path for h in res.hits]
    assert "Clients/Acme_Auto/torque_bench" in rels
    assert "Clients/Acme_Auto/torque_bench/torque_sweep.a2l" in rels
    assert "EV_MOTOR_2026/calibration/torque_map.a2l" in rels
    assert not any(".git" in r or "node_modules" in r for r in rels)
    # Basename folder match ranks ahead of files on equal rank
    assert res.hits[0].is_dir is True
    assert res.hits[0].name == "torque_bench"
    # folder_path points to the folder itself for dirs and parent dir for files
    file_hit = next(h for h in res.hits if h.name == "torque_map.a2l")
    assert file_hit.folder_path == str(tmp_path / "EV_MOTOR_2026" / "calibration")

    # Multi-token spanning parent folder and child name
    scoped = find_under_root(tmp_path, "acme sweep", generation=2, scope="all")
    assert [h.rel_path for h in scoped.hits] == ["Clients/Acme_Auto/torque_bench/torque_sweep.a2l"]

    # Folders-only scope excludes files
    dirs_only = find_under_root(tmp_path, "torque", generation=3, scope="folders")
    assert len(dirs_only.hits) == 1
    assert dirs_only.hits[0].is_dir is True
    assert dirs_only.hits[0].rel_path == "Clients/Acme_Auto/torque_bench"

    # show_hidden=True includes .git and node_modules
    with_hidden = find_under_root(tmp_path, "torque", generation=4, scope="all", show_hidden=True)
    hidden_rels = [h.rel_path for h in with_hidden.hits]
    assert any(".git/" in r for r in hidden_rels)
    assert any("node_modules/" in r for r in hidden_rels)


def test_find_under_root_cancellation_truncation_streaming_and_symlink_loop(tmp_path: Path):
    for i in range(15):
        d = tmp_path / f"batch_{i:02d}"
        d.mkdir()
        (d / f"report_{i:02d}.csv").write_text("data", encoding="utf-8")
    # Add cyclic symlink back to root — must NOT cause infinite BFS!
    (tmp_path / "batch_00" / "cycle_back").symlink_to(tmp_path)

    # Streaming batches + truncation cap
    events: list[FindUpdate | FindFinished] = []
    capped = find_under_root(
        tmp_path,
        "report",
        generation=7,
        max_hits=6,
        batch_dirs=2,
        batch_hits=2,
        on_update=events.append,
    )
    assert capped.truncated is True
    assert capped.cancelled is False
    assert len(capped.hits) == 6
    assert isinstance(events[-1], FindFinished)
    assert any(isinstance(ev, FindUpdate) for ev in events[:-1])

    # Mid-stream cooperative cancellation
    cancel_ev = threading.Event()
    seen_updates = 0

    def _cancel_after_first(ev: FindUpdate | FindFinished) -> None:
        nonlocal seen_updates
        if isinstance(ev, FindUpdate):
            seen_updates += 1
            cancel_ev.set()

    cancelled = find_under_root(
        tmp_path,
        "report",
        generation=8,
        batch_dirs=1,
        batch_hits=1,
        cancel_event=cancel_ev,
        on_update=_cancel_after_first,
    )
    assert seen_updates >= 1
    assert cancelled.cancelled is True
    assert cancelled.generation == 8
