"""Unit tests for headless lazy folder/file explorer and cancellable BFS Root Finder."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from folio.explorer import (
    FindFinished,
    FindHit,
    FindUpdate,
    find_under_root,
    list_directory_split,
    list_system_anchors,
    parent_directory,
    sort_find_hits,
)
from folio.models import norm_key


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


def test_find_under_root_stays_on_filesystem_and_reports_skipped_mounts(tmp_path: Path):
    (tmp_path / "local_proj").mkdir()
    (tmp_path / "local_proj" / "gdrive_notes.md").write_text("local", encoding="utf-8")
    (tmp_path / "gdrive" / "deep_remote").mkdir(parents=True)
    (tmp_path / "gdrive" / "deep_remote" / "remote_secret.md").write_text("remote", encoding="utf-8")

    gdrive_path = str(tmp_path / "gdrive")

    def _fake_dev(p: str) -> int:
        return 999 if p == gdrive_path else 100

    res = find_under_root(
        tmp_path,
        "gdrive",
        generation=10,
        stay_on_filesystem=True,
        dev_for_path=_fake_dev,
    )
    rels = [h.rel_path for h in res.hits]
    assert "gdrive" in rels  # Mount point itself is still discoverable
    assert "local_proj/gdrive_notes.md" in rels
    assert not any("deep_remote" in r for r in rels)
    assert res.skipped_mounts == 1

    # Searching for file inside remote mount does NOT descend into it
    miss = find_under_root(
        tmp_path,
        "remote_secret",
        generation=11,
        stay_on_filesystem=True,
        dev_for_path=_fake_dev,
    )
    assert miss.hits == ()
    assert miss.skipped_mounts == 1


def test_find_under_root_ignores_zero_st_dev_from_windows_direntry_stat(tmp_path: Path):
    """On Windows, os.stat(root).st_dev is non-zero while DirEntry.stat().st_dev is 0."""
    (tmp_path / "EV_MOTOR" / "calibration").mkdir(parents=True)
    (tmp_path / "EV_MOTOR" / "calibration" / "torque_map.a2l").write_bytes(b"A" * 64)
    root_str = str(tmp_path)

    def _win_like_dev(p: str) -> int:
        return 2847192341 if p == root_str else 0

    res = find_under_root(
        tmp_path,
        "torque",
        generation=18,
        stay_on_filesystem=True,
        dev_for_path=_win_like_dev,
    )
    assert [h.rel_path for h in res.hits] == ["EV_MOTOR/calibration/torque_map.a2l"]
    assert res.skipped_mounts == 0


def test_find_under_root_enforces_depth_dir_and_time_caps_with_honest_stop_reason(tmp_path: Path):
    # Deep 5-level chain: l1/l2/l3/l4/deep_target.txt
    deep = tmp_path / "l1" / "l2" / "l3" / "l4"
    deep.mkdir(parents=True)
    (deep / "deep_target.txt").write_text("found", encoding="utf-8")
    (tmp_path / "l1" / "shallow_target.txt").write_text("found", encoding="utf-8")

    # Depth cap = 2 reaches l1 (depth 1) and l1/shallow_target.txt (depth 2), stops before l2's children
    depth_res = find_under_root(tmp_path, "target", generation=12, max_depth=2)
    assert [h.rel_path for h in depth_res.hits] == ["l1/shallow_target.txt"]
    assert depth_res.stop_reason == "depth_cap"
    assert depth_res.truncated is True

    # Deeper cap finds both
    full_res = find_under_root(tmp_path, "target", generation=13, max_depth=8)
    assert {h.rel_path for h in full_res.hits} == {"l1/shallow_target.txt", "l1/l2/l3/l4/deep_target.txt"}
    assert full_res.stop_reason == ""
    assert full_res.truncated is False

    # Dir cap
    for i in range(10):
        (tmp_path / f"dir_{i:02d}").mkdir()
    dir_res = find_under_root(tmp_path, "zzz_none", generation=14, max_dirs=3)
    assert dir_res.dirs_scanned == 3
    assert dir_res.stop_reason == "dir_cap"
    assert dir_res.truncated is True

    # Time cap via deterministic monotonic clock (0.0 -> 5.0 after first check)
    for i in range(40):
        (tmp_path / f"tdir_{i:02d}").mkdir()
    ticks = iter([0.0, 0.0, 5.0, 5.0, 5.0])
    time_res = find_under_root(
        tmp_path,
        "zzz_none",
        generation=15,
        max_seconds=1.0,
        clock=lambda: next(ticks, 5.0),
    )
    assert time_res.stop_reason == "time_cap"
    assert time_res.truncated is True


def test_find_under_root_name_participation_blocks_descendant_spam_and_skips_build_noise(tmp_path: Path):
    proj = tmp_path / "s19_app"
    proj.mkdir()
    (proj / "README.md").write_text("unrelated basename", encoding="utf-8")
    (proj / "utils.py").write_text("unrelated basename", encoding="utf-8")
    (proj / "s19_app_cli.py").write_text("matches basename", encoding="utf-8")
    (tmp_path / "CMakeFiles" / "s19_app_build").mkdir(parents=True)
    (tmp_path / "courses.git" / "objects").mkdir(parents=True)
    (tmp_path / "courses.git" / "objects" / "s19_app_blob").write_text("bare git", encoding="utf-8")
    (tmp_path / "site-packages" / "s19_app_wheel").mkdir(parents=True)

    res = find_under_root(tmp_path, "s19_app", generation=16, show_hidden=False)
    rels = [h.rel_path for h in res.hits]
    assert "s19_app" in rels
    assert "s19_app/s19_app_cli.py" in rels
    # Unrelated children inside matched ancestor folder must NOT spam results
    assert "s19_app/README.md" not in rels
    assert "s19_app/utils.py" not in rels
    # Heavy build/package/bare-git noise skipped by default
    assert not any("CMakeFiles" in r or "courses.git" in r or "site-packages" in r for r in rels)


def test_find_under_root_time_throttled_emits_flush_first_hit_and_cap_update_rate(tmp_path: Path):
    for i in range(25):
        d = tmp_path / f"sub_{i:02d}"
        d.mkdir()
        (d / f"hit_{i:02d}.csv").write_text("x", encoding="utf-8")

    now = [0.0]

    def _fast_clock() -> float:
        now[0] += 0.005  # 5ms per call -> 25 dirs ~ 0.125s total
        return now[0]

    events: list[FindUpdate | FindFinished] = []
    res = find_under_root(
        tmp_path,
        "hit_",
        generation=17,
        emit_interval_s=0.12,
        on_update=events.append,
        clock=_fast_clock,
    )
    updates = [ev for ev in events if isinstance(ev, FindUpdate)]
    assert len(res.hits) == 25
    # First hit flushes immediately, then throttled — never 25 unthrottled redraws!
    assert 1 <= len(updates) <= 4
    seqs = [ev.seq for ev in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


def test_list_directory_split_independent_folder_and_file_sorts_and_find_hit_sorting(tmp_path: Path):
    d_old = tmp_path / "alpha_old"
    d_mid = tmp_path / "middle_pin"
    d_new = tmp_path / "zeta_new"
    for d in (d_old, d_mid, d_new):
        d.mkdir()
    os.utime(d_old, (1_700_000_100, 1_700_000_100))
    os.utime(d_mid, (1_700_000_200, 1_700_000_200))
    os.utime(d_new, (1_700_000_500, 1_700_000_500))

    (tmp_path / "z_small.a2l").write_bytes(b"A" * 10)
    (tmp_path / "a_big.s19").write_bytes(b"S" * 500)
    (tmp_path / "m_mid.csv").write_bytes(b"C" * 100)

    # Folder RECENT ↓ + File TYPE A-Z simultaneously
    res_rec = list_directory_split(tmp_path, folder_sort="modified_desc", file_sort="type_asc")
    assert [f.name for f in res_rec.folders] == ["zeta_new", "middle_pin", "alpha_old"]
    assert res_rec.folders[0].modified is not None and res_rec.folders[0].modified > (res_rec.folders[2].modified or 0)
    assert [f.name for f in res_rec.files] == ["z_small.a2l", "m_mid.csv", "a_big.s19"]

    # Folder PINNED ★ FIRST + File SIZE ↓ simultaneously
    pinned = frozenset({norm_key(str(d_mid))})
    res_pin = list_directory_split(tmp_path, folder_sort="pinned_first", file_sort="size_desc", pinned_keys=pinned)
    assert [f.name for f in res_pin.folders] == ["middle_pin", "alpha_old", "zeta_new"]
    assert [f.name for f in res_pin.files] == ["a_big.s19", "m_mid.csv", "z_small.a2l"]

    # Finder hit sorting: rank vs name_asc vs size_desc
    hits = (
        FindHit(path="/p/z.s19", rel_path="sub/z.s19", name="z.s19", is_dir=False, size=5000, folder_path="/p", match_rank=1),
        FindHit(path="/p/a.csv", rel_path="a.csv", name="a.csv", is_dir=False, size=100, folder_path="/p", match_rank=0),
        FindHit(path="/p/bench", rel_path="bench", name="bench", is_dir=True, size=None, folder_path="/p/bench", match_rank=0),
    )
    assert [h.name for h in sort_find_hits(hits, "rank")] == ["bench", "a.csv", "z.s19"]
    assert [h.name for h in sort_find_hits(hits, "name_asc")] == ["bench", "a.csv", "z.s19"]
    assert [h.name for h in sort_find_hits(hits, "size_desc")] == ["z.s19", "a.csv", "bench"]
