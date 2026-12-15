"""Independent core test suite for inc-3 (Smart Places discovery & dismissed persistence).

Covers R-PL-001, R-PL-002, R-PL-003, R-PL-004, R-PL-005, and R-BK-003.
All filesystem, SQLite, shell history, clipboard, and bookmark operations stay
strictly inside pytest tmp_path and explicit isolated parameters; operator home,
OneDrive, VS Code, Quick Access, clipboard, and real history are never touched.
"""
from __future__ import annotations

import errno
import json
import os
import sqlite3
import struct
import subprocess
import threading
import time
import types
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from folio.bookmarks import BookmarkStore
from folio.fs_safe import PathHealthCache
from folio.models import norm_key

_LNK_CLSID = uuid.UUID("00021401-0000-0000-C000-000000000046").bytes_le


def _places() -> Any:
    """Lazy import of folio.places so R-BK-003 tests collect cleanly on base."""
    import folio.places as places_mod

    return places_mod


def _is_non_root() -> bool:
    return os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0


@contextmanager
def _deleted_cwd(path: Path):
    """Enter a deleted cwd on POSIX, or simulate ENOENT from os.getcwd() on Windows."""
    if os.name != "nt":
        path.mkdir(parents=True, exist_ok=True)
        orig_cwd = os.getcwd()
        try:
            os.chdir(path)
            path.rmdir()
            yield
        finally:
            os.chdir(orig_cwd)
    else:
        orig_getcwd = os.getcwd

        def _missing_cwd() -> str:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")

        os.getcwd = _missing_cwd  # type: ignore[assignment]
        try:
            yield
        finally:
            os.getcwd = orig_getcwd  # type: ignore[assignment]


def _spy_fs_probes(monkeypatch: pytest.MonkeyPatch, needle: str) -> list[tuple[str, str]]:
    """Record any os.stat / os.lstat / os.scandir call touching a path matching needle."""
    calls: list[tuple[str, str]] = []
    needle_low = needle.casefold()
    for fn_name in ("stat", "lstat", "scandir"):
        orig = getattr(os, fn_name)

        def _wrap(
            path: Any,
            *args: Any,
            _orig: Any = orig,
            _name: str = fn_name,
            **kwargs: Any,
        ) -> Any:
            if isinstance(path, (str, os.PathLike)):
                rendered = str(os.fspath(path))
                if needle_low in rendered.casefold():
                    calls.append((_name, rendered))
            return _orig(path, *args, **kwargs)

        monkeypatch.setattr(os, fn_name, _wrap)
    return calls


def _build_local_lnk(
    local_path: str,
    *,
    unicode_info: bool = False,
    include_idlist: bool = True,
    file_attrs: int = 0x10,
    extra_flags: int = 0,
    suffix: str = "",
) -> bytes:
    """Build a spec-compliant MS-SHLLINK (.lnk) payload targeting a local path."""
    link_flags = 0x02 | extra_flags  # HasLinkInfo
    idlist = b""
    if include_idlist:
        link_flags |= 0x01  # HasLinkTargetIDList
        id_payload = b"\x04\x00\xab\xcd\x00\x00"
        idlist = struct.pack("<H", len(id_payload)) + id_payload

    header = (
        struct.pack("<I", 0x4C)
        + _LNK_CLSID
        + struct.pack("<II", link_flags, file_attrs)
        + b"\x00" * 48
    )

    vol_id = struct.pack("<IIII", 17, 3, 0x12345678, 16) + b"\x00"
    if not unicode_info:
        hdr_size = 0x1C
        local_ansi = local_path.encode("cp1252") + b"\x00"
        suffix_ansi = suffix.encode("cp1252") + b"\x00"
        vol_off = hdr_size
        local_off = vol_off + len(vol_id)
        suffix_off = local_off + len(local_ansi)
        total = suffix_off + len(suffix_ansi)
        link_info = (
            struct.pack("<IIIIIII", total, hdr_size, 0x01, vol_off, local_off, 0, suffix_off)
            + vol_id
            + local_ansi
            + suffix_ansi
        )
    else:
        hdr_size = 0x24
        local_ansi = local_path.encode("ascii", "replace") + b"\x00"
        suffix_ansi = suffix.encode("ascii", "replace") + b"\x00"
        local_u16 = local_path.encode("utf-16-le") + b"\x00\x00"
        suffix_u16 = suffix.encode("utf-16-le") + b"\x00\x00"
        vol_off = hdr_size
        local_off = vol_off + len(vol_id)
        suffix_off = local_off + len(local_ansi)
        local_u16_off = suffix_off + len(suffix_ansi)
        suffix_u16_off = local_u16_off + len(local_u16)
        total = suffix_u16_off + len(suffix_u16)
        link_info = (
            struct.pack(
                "<IIIIIIIII",
                total,
                hdr_size,
                0x01,
                vol_off,
                local_off,
                0,
                suffix_off,
                local_u16_off,
                suffix_u16_off,
            )
            + vol_id
            + local_ansi
            + suffix_ansi
            + local_u16
            + suffix_u16
        )

    return header + idlist + link_info


def _build_unc_lnk(
    net_name: str,
    *,
    suffix: str = "",
    unicode_info: bool = False,
    file_attrs: int = 0x10,
    include_idlist: bool = False,
) -> bytes:
    """Build a spec-compliant MS-SHLLINK (.lnk) payload targeting a UNC share."""
    link_flags = 0x02  # HasLinkInfo
    idlist = b""
    if include_idlist:
        link_flags |= 0x01
        id_payload = b"\x04\x00\x01\x02\x00\x00"
        idlist = struct.pack("<H", len(id_payload)) + id_payload

    header = (
        struct.pack("<I", 0x4C)
        + _LNK_CLSID
        + struct.pack("<II", link_flags, file_attrs)
        + b"\x00" * 48
    )

    if not unicode_info:
        net_ansi = net_name.encode("cp1252") + b"\x00"
        cnrl_size = 0x14 + len(net_ansi)
        cnrl = struct.pack("<IIIII", cnrl_size, 0x02, 0x14, 0, 0x00020000) + net_ansi

        hdr_size = 0x1C
        cnrl_off = hdr_size
        suffix_ansi = suffix.encode("cp1252") + b"\x00"
        suffix_off = cnrl_off + len(cnrl)
        total = suffix_off + len(suffix_ansi)
        link_info = (
            struct.pack("<IIIIIII", total, hdr_size, 0x02, 0, 0, cnrl_off, suffix_off)
            + cnrl
            + suffix_ansi
        )
    else:
        net_ansi = net_name.encode("ascii", "replace") + b"\x00"
        net_u16 = net_name.encode("utf-16-le") + b"\x00\x00"
        net_off = 0x1C
        net_u16_off = net_off + len(net_ansi)
        cnrl_size = net_u16_off + len(net_u16)
        cnrl = (
            struct.pack("<IIIIIII", cnrl_size, 0x02, net_off, 0, 0x00020000, net_u16_off, 0)
            + net_ansi
            + net_u16
        )

        hdr_size = 0x24
        cnrl_off = hdr_size
        suffix_ansi = suffix.encode("ascii", "replace") + b"\x00"
        suffix_off = cnrl_off + len(cnrl)
        suffix_u16 = suffix.encode("utf-16-le") + b"\x00\x00"
        suffix_u16_off = suffix_off + len(suffix_ansi)
        total = suffix_u16_off + len(suffix_u16)
        link_info = (
            struct.pack(
                "<IIIIIIIII",
                total,
                hdr_size,
                0x02,
                0,
                0,
                cnrl_off,
                suffix_off,
                0,
                suffix_u16_off,
            )
            + cnrl
            + suffix_ansi
            + suffix_u16
        )

    return header + idlist + link_info


def _norm_unc_or_local(path: str) -> str:
    """Normalize UNC case/trailing slashes or local paths for set comparisons."""
    if path.startswith(("\\\\", "//")):
        return path.replace("/", "\\").rstrip("\\").casefold()
    return norm_key(path)


# ---------------------------------------------------------------------------
# R-PL-001: Known OS, cloud, and active Git repository discovery
# ---------------------------------------------------------------------------


def test_r_pl_001_discovers_known_os_cloud_and_depth_bounded_git_repos(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home"
    home.mkdir()

    # Known OS folders
    docs = home / "Documents"
    downloads = home / "Downloads"
    desktop = home / "Desktop"
    for d in (docs, downloads, desktop):
        d.mkdir()

    # Cloud folders (env case-insensitive + under home)
    od_env = tmp_path / "OneDrivePersonal"
    od_comm = tmp_path / "OneDriveWork"
    dropbox = home / "Dropbox"
    for d in (od_env, od_comm, dropbox):
        d.mkdir()

    # Dev root with depth-1 repo, depth-1 worktree (.git file), depth-2 repo,
    # depth-3 repo (must be omitted), .git-pruned child, and node_modules child.
    gh = home / "Github"
    repo_old = gh / "demo"
    (repo_old / ".git").mkdir(parents=True)
    # Nested repo inside repo_old must be pruned on finding .git
    (repo_old / "nested_child" / ".git").mkdir(parents=True)

    repo_wt = gh / "wt_demo"
    repo_wt.mkdir(parents=True)
    (repo_wt / ".git").write_text("gitdir: ../real_git_dir\n", encoding="utf-8")

    repo_d2 = gh / "org" / "depth2_repo"
    (repo_d2 / ".git").mkdir(parents=True)

    repo_d3 = gh / "org" / "sub" / "depth3_too_deep"
    (repo_d3 / ".git").mkdir(parents=True)

    nm_repo = gh / "node_modules" / "ignored_pkg"
    (nm_repo / ".git").mkdir(parents=True)

    # Set distinct mtimes so freshness ordering is observable (wt_demo newer than demo)
    now = time.time()
    older = now - 86400 * 30
    os.utime(repo_old, (older, older))
    os.utime(repo_old / ".git", (older, older))
    os.utime(repo_wt, (now, now))
    os.utime(repo_wt / ".git", (now, now))

    env = {
        "onedrive": str(od_env),
        "ONEDRIVECOMMERCIAL": str(od_comm),
    }
    found = places.discover_known_and_repo_places(home=home, env=env)
    assert isinstance(found, list)
    assert all(isinstance(p, places.SmartPlace) for p in found)

    # Verify SmartPlace is frozen (immutability contract)
    with pytest.raises((AttributeError, TypeError)):
        found[0].label = "mutated"  # type: ignore[misc]

    by_key = {norm_key(p.path): p for p in found}

    # Known OS folders -> [OS]
    for os_dir in (docs, downloads, desktop):
        rec = by_key.get(norm_key(str(os_dir)))
        assert rec is not None, f"Missing OS folder {os_dir}"
        assert rec.source == "known"
        assert rec.badge == "[OS]"
        assert rec.is_remote is False

    # Cloud folders -> [1D]
    for cloud_dir in (od_env, od_comm, dropbox):
        rec = by_key.get(norm_key(str(cloud_dir)))
        assert rec is not None, f"Missing cloud folder {cloud_dir}"
        assert rec.source == "known"
        assert rec.badge == "[1D]"
        assert rec.is_remote is False

    # Active Git repos at depth 1 (dir + worktree file) and depth 2 -> [GIT]
    for expected_repo in (repo_old, repo_wt, repo_d2):
        rec = by_key.get(norm_key(str(expected_repo)))
        assert rec is not None, f"Missing active Git repo {expected_repo}"
        assert rec.source == "repo"
        assert rec.badge == "[GIT]"
        assert rec.is_remote is False

    # Depth 3, .git-pruned nested child, and node_modules repo MUST be omitted
    assert norm_key(str(repo_d3)) not in by_key
    assert norm_key(str(repo_old / "nested_child")) not in by_key
    assert norm_key(str(nm_repo)) not in by_key

    # Freshness: newer worktree repo strictly precedes 30-day-old repo
    git_places = [p for p in found if p.source == "repo"]
    idx_wt = next(i for i, p in enumerate(git_places) if norm_key(p.path) == norm_key(str(repo_wt)))
    idx_old = next(i for i, p in enumerate(git_places) if norm_key(p.path) == norm_key(str(repo_old)))
    assert idx_wt < idx_old
    assert git_places[idx_wt].score >= git_places[idx_old].score


def test_r_pl_001_skips_chmod_000_and_symlink_loops_without_raising(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home_locked"
    home.mkdir()

    docs = home / "Documents"
    docs.mkdir()
    locked_os = home / "Desktop"
    locked_os.mkdir()

    gh = home / "Github"
    good_repo = gh / "healthy_repo"
    (good_repo / ".git").mkdir(parents=True)

    locked_org = gh / "locked_org"
    (locked_org / "hidden_repo" / ".git").mkdir(parents=True)

    # Real symlink loop inside Github + directory symlink pointing to outside repo
    outside_repo = tmp_path / "outside_secret_repo"
    (outside_repo / ".git").mkdir(parents=True)
    loop_a = gh / "loop_a"
    loop_b = gh / "loop_b"
    os.symlink(loop_b, loop_a)
    os.symlink(loop_a, loop_b)
    sym_repo = gh / "sym_outside"
    os.symlink(outside_repo, sym_repo)

    if _is_non_root():
        os.chmod(locked_os, 0o000)
        os.chmod(locked_org, 0o000)
    try:
        found = places.discover_known_and_repo_places(home=home, env={})
    finally:
        if _is_non_root():
            os.chmod(locked_os, 0o755)
            os.chmod(locked_org, 0o755)

    keys = {norm_key(p.path) for p in found}
    assert norm_key(str(docs)) in keys
    assert norm_key(str(good_repo)) in keys
    # Symlinks are never followed (follow_symlinks=False)
    assert norm_key(str(outside_repo)) not in keys
    assert norm_key(str(sym_repo)) not in keys
    if _is_non_root():
        assert norm_key(str(locked_os)) not in keys
        assert norm_key(str(locked_org / "hidden_repo")) not in keys


def test_r_pl_001_respects_max_dirs_and_cancel_event(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home_bounds"
    gh = home / "Github"
    for i in range(15):
        (gh / f"repo_{i:02d}" / ".git").mkdir(parents=True)

    # max_dirs cap limits scanned repo count strictly below total
    capped = places.discover_known_and_repo_places(home=home, env={}, max_dirs=4)
    repo_capped = [p for p in capped if p.source == "repo"]
    assert 0 < len(repo_capped) <= 4

    # Pre-set cancel_event prevents scanning repos cleanly
    ev = threading.Event()
    ev.set()
    cancelled = places.discover_known_and_repo_places(home=home, env={}, cancel_event=ev)
    assert [p for p in cancelled if p.source == "repo"] == []


def test_r_pl_001_respects_max_seconds_clock_and_skips_remote_cloud_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    home = tmp_path / "home_clock"
    gh = home / "Github"
    for i in range(20):
        (gh / f"r_{i:02d}" / ".git").mkdir(parents=True)

    # Synthetic clock immediately exceeds max_seconds after first call
    ticks = iter([0.0, 0.0, 5.0, 10.0, 15.0, 20.0])

    def _fake_clock() -> float:
        return next(ticks, 99.0)

    timed_out = places.discover_known_and_repo_places(
        home=home,
        env={},
        max_seconds=0.05,
        clock=_fake_clock,
    )
    assert len([p for p in timed_out if p.source == "repo"]) < 20

    # Remote UNC cloud env must NEVER trigger synchronous os.stat / os.scandir
    probed = _spy_fs_probes(monkeypatch, "deadcloudnas")
    places.discover_known_and_repo_places(
        home=tmp_path / "empty_home",
        env={"OneDrive": r"\\deadcloudnas\share\OneDrive"},
        platform_name="win32",
    )
    assert probed == []

    # Default discover_places budget tolerates a transient 0.45s startup GIL/VM pause without dropping [GIT] repos
    stall_home = tmp_path / "home_stall"
    (stall_home / "OneDrive").mkdir(parents=True)
    (stall_home / "Github" / "ecu_app" / ".git").mkdir(parents=True)
    stall_ticks = iter([0.0, 0.0, 0.0, 0.45])
    stalled = places.discover_places(
        home=stall_home,
        env={},
        clock=lambda: next(stall_ticks, 0.45),
    )
    stalled_badges = {p.badge for p in stalled}
    assert {"[1D]", "[GIT]"}.issubset(stalled_badges), f"Expected [1D] and [GIT] after 0.45s pause, got {stalled_badges!r}"


# ---------------------------------------------------------------------------
# R-PL-002: Windows Quick Access ShellLink and Linux GTK bookmark parsing
# ---------------------------------------------------------------------------


def test_r_pl_002_parse_lnk_target_valid_local_unicode_and_unc() -> None:
    places = _places()

    # T-84: Local ANSI with LinkTargetIDList
    local_ansi_path = r"C:\Work\Alpha"
    ansi_bytes = _build_local_lnk(local_ansi_path, unicode_info=False, include_idlist=True)
    assert places.parse_lnk_target(ansi_bytes) == local_ansi_path

    # T-84: Local UTF-16LE containing U+0100 ('A\u0100B' -> 41 00 00 01 in UTF-16LE!)
    # Naive .find(b"\x00\x00") hits odd offset and truncates before U+0100!
    unicode_path = "C:\\Work\\A\u0100B\\Repo"
    assert b"\x41\x00\x00\x01" in unicode_path.encode("utf-16-le")
    u16_bytes = _build_local_lnk(unicode_path, unicode_info=True, include_idlist=True)
    assert places.parse_lnk_target(u16_bytes) == unicode_path

    # T-84: UNC CommonNetworkRelativeLink (ANSI with and without suffix)
    unc_ansi = _build_unc_lnk(r"\\nas01\share", suffix=r"team\docs", unicode_info=False)
    assert places.parse_lnk_target(unc_ansi) == r"\\nas01\share\team\docs"

    unc_no_suffix = _build_unc_lnk(r"\\nas01\rootshare", suffix="", unicode_info=False)
    assert places.parse_lnk_target(unc_no_suffix) == r"\\nas01\rootshare"

    # T-84: UNC CommonNetworkRelativeLink Unicode (NetNameOffset > 0x14 + U+0100)
    unc_u16 = _build_unc_lnk(
        "\\\\nas01\\A\u0100share",
        suffix="sub\u0100dir",
        unicode_info=True,
        include_idlist=True,
    )
    assert places.parse_lnk_target(unc_u16) == "\\\\nas01\\A\u0100share\\sub\u0100dir"


def test_r_pl_002_parse_lnk_target_rejects_truncated_corrupt_and_force_no_link_info() -> None:
    places = _places()

    # T-85 & negative control: truncated 12-byte payload returns None without raising
    assert places.parse_lnk_target(b"\x4c\x00\x00\x00" + b"\x00" * 8) is None
    assert places.parse_lnk_target(b"") is None

    # Wrong HeaderSize (0x4B instead of 0x4C)
    bad_hdr = struct.pack("<I", 0x4B) + _LNK_CLSID + b"\x00" * 100
    assert places.parse_lnk_target(bad_hdr) is None

    # Wrong LinkCLSID
    bad_clsid = struct.pack("<I", 0x4C) + b"\xff" * 16 + b"\x00" * 100
    assert places.parse_lnk_target(bad_clsid) is None

    # ForceNoLinkInfo (0x100) set MUST be rejected even if LinkInfo bytes follow
    force_no = _build_local_lnk(r"C:\Work\Ignored", extra_flags=0x100)
    assert places.parse_lnk_target(force_no) is None

    # Missing HasLinkInfo (LinkFlags == 0)
    no_info = struct.pack("<I", 0x4C) + _LNK_CLSID + struct.pack("<II", 0x00, 0x10) + b"\x00" * 80
    assert places.parse_lnk_target(no_info) is None

    # Out-of-bounds LocalBasePathOffset past EOF
    oob_hdr = (
        struct.pack("<I", 0x4C)
        + _LNK_CLSID
        + struct.pack("<II", 0x02, 0x10)
        + b"\x00" * 48
    )
    oob_info = struct.pack("<IIIIIII", 28, 28, 0x01, 28, 99999, 0, 99999)
    assert places.parse_lnk_target(oob_hdr + oob_info) is None

    # Out-of-bounds LinkTargetIDList size past EOF
    oob_idlist = (
        struct.pack("<I", 0x4C)
        + _LNK_CLSID
        + struct.pack("<II", 0x03, 0x10)
        + b"\x00" * 48
        + struct.pack("<H", 50000)
        + b"\x00" * 10
    )
    assert places.parse_lnk_target(oob_idlist) is None

    # Random corrupt garbage
    assert places.parse_lnk_target(b"\xde\xad\xbe\xef" * 30) is None


def test_r_pl_002_discover_quick_access_local_lnk_filtering_and_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    places = _places()
    recent = tmp_path / "Recent"
    recent.mkdir()

    valid_dir = tmp_path / "qa_dir"
    valid_dir.mkdir()
    regular_file = tmp_path / "qa_note.txt"
    regular_file.write_text("not a dir", encoding="utf-8")
    missing_dir = tmp_path / "qa_missing"
    locked_dir = tmp_path / "qa_locked"
    locked_dir.mkdir()

    (recent / "valid_dir.lnk").write_bytes(_build_local_lnk(str(valid_dir), unicode_info=True))
    (recent / "regular_file.lnk").write_bytes(
        _build_local_lnk(str(regular_file), unicode_info=True, file_attrs=0x20)
    )
    (recent / "regular_file_zero_attrs.lnk").write_bytes(
        _build_local_lnk(str(regular_file), unicode_info=True, file_attrs=0x00)
    )
    (recent / "missing_dir.lnk").write_bytes(_build_local_lnk(str(missing_dir), unicode_info=True))
    (recent / "locked_dir.lnk").write_bytes(_build_local_lnk(str(locked_dir), unicode_info=True))
    (recent / "truncated.lnk").write_bytes(b"\x4c\x00\x00\x00\x01\x02")
    # Oversized > 256 KiB .lnk file must not crash or hang
    (recent / "huge.lnk").write_bytes(b"\x00" * (300 * 1024))

    if _is_non_root():
        os.chmod(locked_dir, 0o000)
    else:
        locked_key = norm_key(str(locked_dir))
        orig_scandir = os.scandir

        def _deny_locked(target: Any = "."):
            raw = str(os.fspath(target))
            stripped = ("\\\\" + raw[8:]) if raw.startswith("\\\\?\\UNC\\") else (raw[4:] if raw.startswith("\\\\?\\") else raw)
            if norm_key(stripped) == locked_key:
                raise PermissionError(errno.EACCES, "Permission denied", raw)
            return orig_scandir(target)

        monkeypatch.setattr(os, "scandir", _deny_locked)
    try:
        found = places.discover_quick_access_places(recent_dir=recent, platform_name="win32")
    finally:
        if _is_non_root():
            os.chmod(locked_dir, 0o755)

    keys = {norm_key(p.path) for p in found}
    assert keys == {norm_key(str(valid_dir))}
    assert found[0].source == "quick_access"
    assert found[0].badge == "[QA]"
    assert found[0].is_remote is False

    # max_files bound & cancel_event
    many_recent = tmp_path / "RecentMany"
    many_recent.mkdir()
    for i in range(8):
        d = tmp_path / f"qa_many_{i}"
        d.mkdir()
        p = many_recent / f"d_{i}.lnk"
        p.write_bytes(_build_local_lnk(str(d), unicode_info=True))

    capped = places.discover_quick_access_places(
        recent_dir=many_recent, platform_name="win32", max_files=3
    )
    assert len(capped) <= 3

    ev = threading.Event()
    ev.set()
    assert (
        places.discover_quick_access_places(
            recent_dir=many_recent, platform_name="win32", cancel_event=ev
        )
        == []
    )


def test_r_pl_002_discover_quick_access_remote_lnk_attrs_without_probing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    recent = tmp_path / "RecentRemote"
    recent.mkdir()

    # Remote UNC directory (FILE_ATTRIBUTE_DIRECTORY = 0x10) -> kept as is_remote=True
    (recent / "share_dir.lnk").write_bytes(
        _build_unc_lnk(r"\\qanas\share", suffix="projects", unicode_info=True, file_attrs=0x10)
    )
    # Remote UNC regular file (FILE_ATTRIBUTE_ARCHIVE = 0x20, 0x10 clear) -> skipped!
    (recent / "share_file.lnk").write_bytes(
        _build_unc_lnk(r"\\qanas\share", suffix="report.pdf", unicode_info=True, file_attrs=0x20)
    )

    probed = _spy_fs_probes(monkeypatch, "qanas")
    found = places.discover_quick_access_places(recent_dir=recent, platform_name="win32")

    assert probed == []
    assert len(found) == 1
    assert found[0].path == r"\\qanas\share\projects"
    assert found[0].is_remote is True
    assert found[0].source == "quick_access"
    assert found[0].badge == "[QA]"


def test_r_pl_002_discover_quick_access_gtk_bookmarks_labels_and_netloc(tmp_path: Path) -> None:
    places = _places()
    work_dir = tmp_path / "my docs"
    work_dir.mkdir()
    local_host_dir = tmp_path / "localhost_dir"
    local_host_dir.mkdir()
    hijack_dir = tmp_path / "hijack_check"
    hijack_dir.mkdir()
    regular_file = tmp_path / "file_target.txt"
    regular_file.write_text("file", encoding="utf-8")

    bookmarks = tmp_path / "bookmarks"
    local_host_uri = local_host_dir.as_uri().replace("file:///", "file://localhost/", 1)
    hijack_uri = hijack_dir.as_uri().replace("file:///", "file://remotehost/", 1)
    bookmarks.write_text(
        "\n".join(
            [
                f"{work_dir.as_uri()} My Work Docs",
                local_host_uri,
                f"{regular_file.as_uri()} Should Skip File",
                f"{hijack_uri} Remote Host Must Not Collapse",
                "http://example.com/not-a-file",
                "not even a uri",
                "file:///bad%00dir Bad Nul",
                "",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # T-86: GTK bookmarks with labeled folder URI and malformed lines -> valid [QA] dirs only
    found = places.discover_quick_access_places(
        gtk_bookmarks_path=bookmarks, platform_name="linux"
    )
    assert all(p.source == "quick_access" and p.badge == "[QA]" for p in found)

    local_places = [p for p in found if not p.is_remote]
    local_keys = {norm_key(p.path) for p in local_places}
    assert norm_key(str(work_dir)) in local_keys
    assert norm_key(str(local_host_dir)) in local_keys
    # Non-directory file skipped
    assert norm_key(str(regular_file)) not in local_keys
    # Non-localhost netloc MUST NEVER collapse to local hijack_dir
    assert norm_key(str(hijack_dir)) not in local_keys

    labeled = next(p for p in local_places if norm_key(p.path) == norm_key(str(work_dir)))
    assert labeled.label == "My Work Docs"


# ---------------------------------------------------------------------------
# R-PL-003: VS Code workspace and shell history discovery
# ---------------------------------------------------------------------------


def test_r_pl_003_discover_vscode_storage_json_decoding_and_workspace_parent(tmp_path: Path) -> None:
    places = _places()
    vscode_dir = tmp_path / "CodeUser"
    vscode_dir.mkdir()

    # T-87 & negative control: percent-encoded folder URI + workspaces3 + .code-workspace parent
    spaced_repo = tmp_path / "my repo"
    spaced_repo.mkdir()
    ws3_dir = tmp_path / "ws3_folder"
    ws3_dir.mkdir()
    ws_parent = tmp_path / "ws_parent"
    ws_parent.mkdir()
    ws_file = ws_parent / "project.code-workspace"
    ws_file.write_text('{"folders": []}', encoding="utf-8")

    storage = vscode_dir / "storage.json"
    storage_payload = json.dumps(
        {
            "openedPathsList": {
                "workspaces3": [ws3_dir.as_uri()],
                "entries": [
                    {"folderUri": spaced_repo.as_uri()},
                    {"workspace": {"id": "abc", "configPath": ws_file.as_uri()}},
                    {"folderUri": "vscode-remote://ssh-remote+box/home/dev/remote_proj"},
                    {"folderUri": "file:///bad%00path"},
                    {"folderUri": "not-a-valid-uri"},
                ],
            }
        }
    )
    storage.write_text(storage_payload, encoding="utf-8")
    before_bytes = storage.read_bytes()

    found = places.discover_vscode_places(vscode_dir=vscode_dir, platform_name="linux")
    assert all(p.source == "vscode" and p.badge == "[VS]" for p in found)

    keys = {norm_key(p.path) for p in found}
    assert norm_key(str(spaced_repo)) in keys
    assert norm_key(str(ws3_dir)) in keys
    assert norm_key(str(ws_parent)) in keys
    assert not any("remote_proj" in p.path for p in found)
    assert storage.read_bytes() == before_bytes

    # Corrupt storage.json must not raise
    bad_dir = tmp_path / "CodeCorrupt"
    bad_dir.mkdir()
    (bad_dir / "storage.json").write_text("{corrupt json", encoding="utf-8")
    assert places.discover_vscode_places(vscode_dir=bad_dir, platform_name="linux") == []


def test_r_pl_003_discover_vscode_wal_state_vscdb_zero_sidecars(tmp_path: Path) -> None:
    places = _places()
    vscode_dir = tmp_path / "CodeWAL"
    gs_dir = vscode_dir / "globalStorage"
    gs_dir.mkdir(parents=True)

    target_dir = tmp_path / "wal repo"
    target_dir.mkdir()

    db_path = gs_dir / "state.vscdb"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
        conn.execute(
            "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
            (
                "history.recentlyOpenedPathsList",
                json.dumps({"entries": [{"folderUri": target_dir.as_uri()}]}),
            ),
        )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    # Confirm DB is genuinely in WAL mode (header bytes 18..19 == 0x02, 0x02) with no sidecars
    before_bytes = db_path.read_bytes()
    before_mtime_ns = db_path.stat().st_mtime_ns
    assert before_bytes[18:20] == b"\x02\x02"
    assert not (gs_dir / "state.vscdb-wal").exists()
    assert not (gs_dir / "state.vscdb-shm").exists()

    # T-87: Read WAL state.vscdb in writable dir -> ZERO -wal/-shm sidecars created
    found = places.discover_vscode_places(vscode_dir=vscode_dir, platform_name="linux")
    assert any(
        norm_key(p.path) == norm_key(str(target_dir)) and p.badge == "[VS]" and p.source == "vscode"
        for p in found
    )
    assert not (gs_dir / "state.vscdb-wal").exists()
    assert not (gs_dir / "state.vscdb-shm").exists()
    assert db_path.read_bytes() == before_bytes
    assert db_path.stat().st_mtime_ns == before_mtime_ns

    # E3 F-4 proof: even inside a read-only chmod 0o555 directory, immutable=1 succeeds cleanly
    if _is_non_root():
        os.chmod(gs_dir, 0o555)
        try:
            found_ro = places.discover_vscode_places(vscode_dir=vscode_dir, platform_name="linux")
        finally:
            os.chmod(gs_dir, 0o755)
        assert any(norm_key(p.path) == norm_key(str(target_dir)) for p in found_ro)
        assert not (gs_dir / "state.vscdb-wal").exists()
        assert not (gs_dir / "state.vscdb-shm").exists()


def test_r_pl_003_discover_vscode_win32_drive_and_unc_uris(tmp_path: Path) -> None:
    places = _places()
    vscode_dir = tmp_path / "CodeWin"
    vscode_dir.mkdir()
    storage = vscode_dir / "storage.json"
    storage.write_text(
        json.dumps(
            {
                "openedPathsList": {
                    "entries": [
                        {"folderUri": "file:///c%3A/Work/My%20App"},
                        {"folderUri": "file://nas/share/team%20docs"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    found = places.discover_vscode_places(vscode_dir=vscode_dir, platform_name="win32")
    paths = [p.path for p in found]

    # %3A Windows drive decoding + %20 space decoding
    assert any(
        p.path.replace("/", "\\").casefold() == r"c:\work\my app" and p.is_remote is False
        for p in found
    ), f"Expected decoded Windows drive path in {paths}"

    # UNC URI preserved as \\nas\share\team docs with is_remote=True, NEVER local /share/team docs
    unc_matches = [p for p in found if p.is_remote]
    assert any(
        p.path.replace("/", "\\").casefold() == r"\\nas\share\team docs" for p in unc_matches
    ), f"Expected remote UNC place in {found}"
    assert not any(
        (not p.is_remote) and p.path.startswith("/share/") for p in found
    )


def test_r_pl_003_discover_shell_history_parsers_tail_and_injection_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    fake_home = tmp_path / "hist_home"
    home_sub = fake_home / "projects" / "app"
    home_sub.mkdir(parents=True)

    bash_proj = tmp_path / "bash_proj"
    bash_spaced = tmp_path / "bash dir"
    bash_phys = tmp_path / "bash_phys"
    pushd_dir = tmp_path / "pushd_dir"
    z_dir = tmp_path / "z_dir"
    zsh_proj = tmp_path / "zsh_proj"
    zsh_spaced = tmp_path / "zsh space"
    for d in (bash_proj, bash_spaced, bash_phys, pushd_dir, z_dir, zsh_proj, zsh_spaced):
        d.mkdir()

    sentinel = tmp_path / "pwned_sentinel"

    # Guard against any subprocess execution during history parsing
    def _forbid_exec(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("discover_shell_history_places must never execute shell commands")

    monkeypatch.setattr(subprocess, "run", _forbid_exec)
    monkeypatch.setattr(subprocess, "Popen", _forbid_exec)

    # PowerShell history (testing unquoted backslash preservation + Set-Location flags)
    ps_hist = tmp_path / "ConsoleHost_history.txt"
    ps_hist.write_text(
        "\n".join(
            [
                'Set-Location "C:\\Work\\My Proj"',
                "Set-Location -Path 'C:\\Users\\Dev\\Repo'",
                'Set-Location -LiteralPath "C:\\Data\\ECU"',
                r"cd C:\Work\UnquotedProj",
                r"sl C:\Tools\Bin",
                r"cd %USERPROFILE%\bad_env",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    # Distinct existing dirs for injection lines so metacharacter rejection cannot be masked
    inj_semi = tmp_path / "inj_semi"
    inj_and = tmp_path / "inj_and"
    inj_pipe = tmp_path / "inj_pipe"
    inj_redir = tmp_path / "inj_redir"
    inj_in = tmp_path / "inj_in"
    for d in (inj_semi, inj_and, inj_pipe, inj_redir, inj_in):
        d.mkdir()

    # Bash history (including relative paths, injection payloads, and bad UTF-8 bytes)
    bash_hist = tmp_path / ".bash_history"
    bash_lines = [
        f"cd {bash_proj}",
        f'cd -- "{bash_spaced}"',
        f"cd -P {bash_phys}",
        f"pushd {pushd_dir}",
        f"z {z_dir}",
        "cd ~/projects/app",
        "cd relative_folder",
        "cd ..",
        "cd -",
        "cd",
        f"cd $(touch {sentinel})",
        "cd `whoami`",
        f"cd {inj_semi};rm -rf /",
        f"cd {inj_and} && ls",
        f"cd {inj_pipe} | cat",
        f"cd {inj_redir} > /dev/null",
        f"cd {inj_in} < /dev/null",
        "cd $HOME/injected",
        "echo /tmp/not_a_cd",
    ]
    bash_raw = (
        ("\n".join(bash_lines) + "\n").encode("utf-8")
        + f"cd {tmp_path}/inj_nul\x00tail\n".encode("utf-8")
        + b"cd /tmp/bad\xff\xfeutf8\n"
    )
    bash_hist.write_bytes(bash_raw)

    # Zsh extended history
    zsh_hist = tmp_path / ".zsh_history"
    zsh_hist.write_text(
        "\n".join(
            [
                f": 1700000100:0;cd {zsh_proj}",
                f': 1700000200:0;pushd "{zsh_spaced}"',
                ": 1700000300:0;cd $(id)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    ps_before = ps_hist.read_bytes()
    bash_before = bash_hist.read_bytes()
    zsh_before = zsh_hist.read_bytes()

    found = places.discover_shell_history_places(
        history_files=[ps_hist, bash_hist, zsh_hist],
        home=fake_home,
        env={},
        platform_name="linux",
    )
    assert all(p.source == "shell_history" and p.badge == "[CD]" for p in found)
    assert not sentinel.exists()

    # Source files untouched
    assert ps_hist.read_bytes() == ps_before
    assert bash_hist.read_bytes() == bash_before
    assert zsh_hist.read_bytes() == zsh_before

    raw_paths = [p.path for p in found]
    norm_paths = {_norm_unc_or_local(p.path) for p in found}

    # T-88: PowerShell targets preserve Windows backslashes (no shlex posix stripping!)
    ps_expected = {
        r"c:\work\my proj",
        r"c:\users\dev\repo",
        r"c:\data\ecu",
        r"c:\work\unquotedproj",
        r"c:\tools\bin",
    }
    raw_low = {p.casefold() for p in raw_paths}
    for exp in ps_expected:
        assert exp in raw_low, f"Missing PowerShell target {exp!r} in {raw_paths}"

    # Bash & Zsh targets + tilde expansion against fake_home
    for expected_dir in (bash_proj, bash_spaced, bash_phys, pushd_dir, z_dir, home_sub, zsh_proj, zsh_spaced):
        assert norm_key(str(expected_dir)) in norm_paths, f"Missing {expected_dir} in {raw_paths}"

    # Relative targets and metacharacter injections MUST be rejected
    for bad_frag in (
        "relative_folder",
        "whoami",
        "rm -rf",
        "inj_semi",
        "inj_and",
        "inj_pipe",
        "inj_redir",
        "inj_in",
        "inj_nul",
        "injected",
        "bad_env",
        "not_a_cd",
        "$(id)",
    ):
        assert not any(bad_frag in p for p in raw_paths), f"Unexpected {bad_frag!r} in {raw_paths}"

    # Bounded tail read: old target beyond max_lines is dropped while newest target is kept
    tail_hist = tmp_path / "tail_history"
    old_dir = tmp_path / "very_old_dir"
    new_dir = tmp_path / "brand_new_dir"
    old_dir.mkdir()
    new_dir.mkdir()
    filler = "\n".join(f"echo line_{i}" for i in range(40))
    tail_hist.write_text(f"cd {old_dir}\n{filler}\ncd {new_dir}\n", encoding="utf-8")

    tail_found = places.discover_shell_history_places(
        history_files=[tail_hist],
        home=fake_home,
        env={},
        max_lines=10,
    )
    tail_keys = {norm_key(p.path) for p in tail_found}
    assert norm_key(str(new_dir)) in tail_keys
    assert norm_key(str(old_dir)) not in tail_keys


# ---------------------------------------------------------------------------
# R-PL-004: Ranked deduplication, dismissal filtering, and remote safety
# ---------------------------------------------------------------------------


def test_r_pl_004_discover_places_dedup_multi_source_boost_and_local_filter(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home_rank"
    gh = home / "Github"
    multi_repo = gh / "multi_repo"
    single_repo = gh / "single_repo"
    (multi_repo / ".git").mkdir(parents=True)
    (single_repo / ".git").mkdir(parents=True)

    vscode_only = tmp_path / "vscode_only"
    vscode_only.mkdir()
    missing_dir = tmp_path / "gone_dir"
    locked_dir = tmp_path / "locked_local"
    locked_dir.mkdir()

    # Keep single_repo slightly fresher than multi_repo so multi-source boost must overcome recency
    now = time.time()
    os.utime(multi_repo, (now - 100, now - 100))
    os.utime(single_repo, (now, now))

    vscode_dir = tmp_path / "vscode_rank"
    vscode_dir.mkdir()
    (vscode_dir / "storage.json").write_text(
        json.dumps(
            {
                "openedPathsList": {
                    "entries": [
                        {"folderUri": multi_repo.as_uri()},
                        {"folderUri": vscode_only.as_uri()},
                        {"folderUri": missing_dir.as_uri()},
                        {"folderUri": locked_dir.as_uri()},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    empty_recent = tmp_path / "empty_recent"
    empty_recent.mkdir()

    if _is_non_root():
        os.chmod(locked_dir, 0o000)
    try:
        result = places.discover_places(
            home=home,
            env={},
            platform_name="linux",
            recent_dir=empty_recent,
            gtk_bookmarks_path=tmp_path / "no_gtk",
            vscode_dir=vscode_dir,
            history_files=[],
        )
    finally:
        if _is_non_root():
            os.chmod(locked_dir, 0o755)

    # Must return immutable tuple[SmartPlace, ...]
    assert isinstance(result, tuple)
    assert all(isinstance(p, places.SmartPlace) for p in result)

    # T-89: multi_repo appears ONCE (deduplicated) and outranks single-source candidates
    multi_matches = [p for p in result if norm_key(p.path) == norm_key(str(multi_repo))]
    assert len(multi_matches) == 1
    single_matches = [p for p in result if norm_key(p.path) == norm_key(str(single_repo))]
    assert len(single_matches) == 1
    vs_matches = [p for p in result if norm_key(p.path) == norm_key(str(vscode_only))]
    assert len(vs_matches) == 1

    idx_multi = result.index(multi_matches[0])
    idx_single = result.index(single_matches[0])
    idx_vs = result.index(vs_matches[0])
    assert multi_matches[0].score > single_matches[0].score
    assert multi_matches[0].score > vs_matches[0].score
    assert idx_multi < idx_single
    assert idx_multi < idx_vs

    # Local missing and chmod 0o000 dirs are filtered out
    keys = {norm_key(p.path) for p in result}
    assert norm_key(str(missing_dir)) not in keys
    if _is_non_root():
        assert norm_key(str(locked_dir)) not in keys

    # max_places cap is enforced
    capped = places.discover_places(
        home=home,
        env={},
        platform_name="linux",
        recent_dir=empty_recent,
        gtk_bookmarks_path=tmp_path / "no_gtk",
        vscode_dir=vscode_dir,
        history_files=[],
        max_places=2,
    )
    assert isinstance(capped, tuple)
    assert len(capped) == 2


def test_r_pl_004_discover_places_excludes_pinned_and_dismissed_keys(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home_excl"
    pinned_dir = home / "Documents"
    dismissed_dir = home / "Downloads"
    kept_dir = home / "Desktop"
    for d in (pinned_dir, dismissed_dir, kept_dir):
        d.mkdir(parents=True)

    common_kwargs = dict(
        home=home,
        env={},
        platform_name="linux",
        recent_dir=tmp_path / "no_recent",
        gtk_bookmarks_path=tmp_path / "no_gtk",
        vscode_dir=tmp_path / "no_vscode",
        history_files=[],
    )

    # Positive control: all 3 appear when nothing is pinned or dismissed
    baseline = places.discover_places(**common_kwargs)
    base_keys = {norm_key(p.path) for p in baseline}
    assert {norm_key(str(pinned_dir)), norm_key(str(dismissed_dir)), norm_key(str(kept_dir))} <= base_keys

    # T-89 & negative control: pinned_keys and dismissed_keys are excluded
    filtered = places.discover_places(
        **common_kwargs,
        pinned_keys=frozenset({norm_key(str(pinned_dir))}),
        dismissed_keys=frozenset({norm_key(str(dismissed_dir))}),
    )
    filt_keys = {norm_key(p.path) for p in filtered}
    assert norm_key(str(pinned_dir)) not in filt_keys
    assert norm_key(str(dismissed_dir)) not in filt_keys
    assert norm_key(str(kept_dir)) in filt_keys


def test_r_pl_004_discover_places_sanitizes_control_escapes_in_labels(tmp_path: Path) -> None:
    places = _places()
    home = tmp_path / "home_ansi"
    gh = home / "Github"
    # Real POSIX dir name containing ANSI CSI escape and embedded newline (NTFS forbids ESC/LF in filenames)
    evil_repo = gh / ("bad\x1b[31m\nrepo" if os.name != "nt" else "clean_repo")
    (evil_repo / ".git").mkdir(parents=True)

    gtk_target = tmp_path / "gtk_clean_dir"
    gtk_target.mkdir()
    gtk_file = tmp_path / "gtk_bookmarks"
    gtk_file.write_text(
        f"{gtk_target.as_uri()} \x1b]52;c;ZGF0YQ==\x07\x1b[31mRedLabel\x1b[0m\x07\n",
        encoding="utf-8",
    )

    result = places.discover_places(
        home=home,
        env={},
        platform_name="linux",
        recent_dir=tmp_path / "no_recent",
        gtk_bookmarks_path=gtk_file,
        vscode_dir=tmp_path / "no_vscode",
        history_files=[],
    )
    assert len(result) >= 2
    for place in result:
        assert "\x1b" not in place.label
        assert "\x07" not in place.label
        assert "\n" not in place.label
        assert "\r" not in place.label
        assert "[31m" not in place.label
        assert "52;c;" not in place.label
        assert not any(ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F for ch in place.label)
        assert place.label.strip() != ""


def test_r_pl_004_discover_places_remote_unc_safety_and_health_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    vscode_dir = tmp_path / "vscode_unc"
    vscode_dir.mkdir()
    recent_dir = tmp_path / "recent_unc"
    recent_dir.mkdir()

    unc_uncached = r"\\nas\share\uncached"
    unc_ok = r"\\nas\share\healthy"
    unc_offline = r"\\nas\share\offline"
    unc_denied = r"\\nas\share\denied"
    unc_dedup = r"\\nas\share\proj"

    (vscode_dir / "storage.json").write_text(
        json.dumps(
            {
                "openedPathsList": {
                    "entries": [
                        {"folderUri": "file://nas/share/uncached"},
                        {"folderUri": "file://nas/share/healthy"},
                        {"folderUri": "file://nas/share/offline"},
                        {"folderUri": "file://nas/share/denied"},
                        {"folderUri": "file://nas/share/proj"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    # Mixed-case + trailing slash variant in Quick Access .lnk to verify UNC deduplication
    (recent_dir / "proj_upper.lnk").write_bytes(
        _build_unc_lnk(r"\\NAS\Share", suffix="Proj\\", unicode_info=True, file_attrs=0x10)
    )

    probed = _spy_fs_probes(monkeypatch, "nas")

    # T-90: Immutable Mapping snapshot (off-thread worker contract)
    snapshot = types.MappingProxyType(
        {
            unc_ok: "ok",
            unc_offline: "offline",
            unc_denied: "denied",
        }
    )
    res_map = places.discover_places(
        home=tmp_path / "empty_home",
        env={},
        platform_name="win32",
        recent_dir=recent_dir,
        gtk_bookmarks_path=tmp_path / "no_gtk",
        vscode_dir=vscode_dir,
        history_files=[],
        health_cache=snapshot,
    )
    assert probed == []
    assert isinstance(res_map, tuple)

    norm_list = [_norm_unc_or_local(p.path) for p in res_map]
    assert _norm_unc_or_local(unc_uncached) in norm_list
    assert _norm_unc_or_local(unc_ok) in norm_list
    assert _norm_unc_or_local(unc_offline) not in norm_list
    assert _norm_unc_or_local(unc_denied) not in norm_list
    # Case + trailing-slash UNC variants deduplicated into a single entry
    assert norm_list.count(_norm_unc_or_local(unc_dedup)) == 1
    assert all(p.is_remote is True for p in res_map)

    # Also verify PathHealthCache (UI-thread contract) drops offline/denied with zero probes
    cache = PathHealthCache()
    cache.set(unc_ok, "ok")
    cache.set(unc_offline, "offline")
    cache.set(unc_denied, "denied")
    res_cache = places.discover_places(
        home=tmp_path / "empty_home",
        env={},
        platform_name="win32",
        recent_dir=recent_dir,
        gtk_bookmarks_path=tmp_path / "no_gtk",
        vscode_dir=vscode_dir,
        history_files=[],
        health_cache=cache,
    )
    assert probed == []
    cache_norms = {_norm_unc_or_local(p.path) for p in res_cache}
    assert _norm_unc_or_local(unc_uncached) in cache_norms
    assert _norm_unc_or_local(unc_ok) in cache_norms
    assert _norm_unc_or_local(unc_offline) not in cache_norms
    assert _norm_unc_or_local(unc_denied) not in cache_norms


# ---------------------------------------------------------------------------
# R-PL-005: Clipboard path detection and Tab directory prefix completion
# ---------------------------------------------------------------------------


def test_r_pl_005_read_clipboard_text_headless_bounds_and_errors() -> None:
    places = _places()

    # T-107: Linux with neither DISPLAY nor WAYLAND_DISPLAY -> None immediately, 0 subprocess calls
    called_which: list[str] = []
    called_run: list[Any] = []

    def _spy_which(name: str) -> str | None:
        called_which.append(name)
        return f"/usr/bin/{name}"

    def _spy_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        called_run.append(cmd)
        raise AssertionError("Should never execute subprocess without DISPLAY/WAYLAND_DISPLAY")

    t0 = time.monotonic()
    res_headless = places.read_clipboard_text(
        platform_name="linux",
        env={},
        which=_spy_which,
        run_cmd=_spy_run,
    )
    elapsed = time.monotonic() - t0
    assert res_headless is None
    assert called_run == []
    assert elapsed < 0.05

    # Linux Wayland prefers wl-paste and enforces max_bytes cap
    invoked_cmds: list[list[str]] = []

    def _ok_run(cmd: Any, *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        cmd_list = [str(c) for c in cmd]
        invoked_cmds.append(cmd_list)
        want_text = bool(kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding"))
        payload = "A" * 200
        return subprocess.CompletedProcess(
            args=cmd_list,
            returncode=0,
            stdout=payload if want_text else payload.encode("utf-8"),
            stderr="" if want_text else b"",
        )

    res_wl = places.read_clipboard_text(
        platform_name="linux",
        env={"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"},
        which=lambda name: f"/usr/bin/{name}",
        run_cmd=_ok_run,
        max_bytes=16,
    )
    assert res_wl is not None
    assert len(res_wl.encode("utf-8")) <= 16
    assert any("wl-paste" in tok for tok in invoked_cmds[-1])

    # Linux X11 without WAYLAND_DISPLAY uses xclip/xsel (never wl-paste)
    res_x11 = places.read_clipboard_text(
        platform_name="linux",
        env={"DISPLAY": ":0"},
        which=lambda name: f"/usr/bin/{name}" if name in {"wl-paste", "xclip"} else None,
        run_cmd=_ok_run,
    )
    assert res_x11 is not None
    assert any("xclip" in tok for tok in invoked_cmds[-1])

    # macOS uses pbpaste
    res_mac = places.read_clipboard_text(
        platform_name="darwin",
        env={},
        which=lambda name: f"/usr/bin/{name}" if name == "pbpaste" else None,
        run_cmd=_ok_run,
    )
    assert res_mac is not None
    assert any("pbpaste" in tok for tok in invoked_cmds[-1])

    # Windows uses injected win32_reader and enforces max_bytes cap (including split multi-byte UTF-8 bytes!)
    res_win = places.read_clipboard_text(
        platform_name="win32",
        env={},
        win32_reader=lambda *a, **kw: "B" * 200,
        max_bytes=24,
    )
    assert res_win is not None
    assert len(res_win.encode("utf-8")) <= 24

    # F-13 regression: multi-byte UTF-8 bytes split across max_bytes must never expand > max_bytes
    res_split = places.read_clipboard_text(
        platform_name="linux",
        env={"DISPLAY": ":0"},
        which=lambda name: f"/usr/bin/{name}" if name == "xclip" else None,
        run_cmd=lambda cmd, *a, **kw: subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=b"aaa\xc3\xa9", stderr=b""
        ),
        max_bytes=4,
    )
    assert res_split is not None
    assert len(res_split.encode("utf-8")) <= 4

    # F-12 regressions: file:///c%3Aevil rejected, cd ~//etc keeps home_dir, CNRL offset < 0x18 rejected
    assert places._decode_file_uri("file:///c%3Aevil", platform_name="win32") is None
    hist_home = PurePosixPath("/tmp/f12_home_check")
    f12_parsed = places._parse_shell_cd_target("cd ~//etc", home_dir=hist_home, platform_name="linux")
    assert f12_parsed is not None and f12_parsed[0].startswith(str(hist_home))

    # Timeout, OSError, non-zero exit, missing binary, and win32 error all return None cleanly
    def _timeout_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd, 0.15)

    def _oserr_run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        raise OSError("clipboard failed")

    def _fail_run(cmd: Any, *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        want_text = bool(kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding"))
        return subprocess.CompletedProcess(
            args=cmd, returncode=1, stdout="" if want_text else b"", stderr="" if want_text else b""
        )

    assert (
        places.read_clipboard_text(
            platform_name="linux",
            env={"DISPLAY": ":0"},
            which=lambda name: f"/usr/bin/{name}",
            run_cmd=_timeout_run,
        )
        is None
    )
    assert (
        places.read_clipboard_text(
            platform_name="linux",
            env={"DISPLAY": ":0"},
            which=lambda name: f"/usr/bin/{name}",
            run_cmd=_oserr_run,
        )
        is None
    )
    assert (
        places.read_clipboard_text(
            platform_name="linux",
            env={"DISPLAY": ":0"},
            which=lambda name: f"/usr/bin/{name}",
            run_cmd=_fail_run,
        )
        is None
    )
    assert (
        places.read_clipboard_text(
            platform_name="linux",
            env={"DISPLAY": ":0"},
            which=lambda _: None,
            run_cmd=_spy_run,
        )
        is None
    )

    def _boom_win32(*a: Any, **kw: Any) -> str:
        raise OSError("OpenClipboard denied")

    assert places.read_clipboard_text(platform_name="win32", win32_reader=_boom_win32) is None


def test_r_pl_005_detect_clipboard_path_local_files_quotes_and_rejections(tmp_path: Path) -> None:
    places = _places()
    target_dir = tmp_path / "clip dir"
    target_dir.mkdir()
    target_file = target_dir / "a.txt"
    target_file.write_text("hello", encoding="utf-8")

    # T-91: quoted existing regular file resolves to parent dir with is_file=True
    det_file = places.detect_clipboard_path(f'  "{target_file}"  ')
    assert isinstance(det_file, places.ClipboardPath)
    assert det_file.is_file is True
    assert det_file.is_remote is False
    assert norm_key(det_file.target_dir) == norm_key(str(target_dir))

    # Single-quoted existing directory resolves with is_file=False
    det_dir = places.detect_clipboard_path(f"'{target_dir}'")
    assert isinstance(det_dir, places.ClipboardPath)
    assert det_dir.is_file is False
    assert det_dir.is_remote is False
    assert norm_key(det_dir.target_dir) == norm_key(str(target_dir))

    # T-92 & negative control: None, empty, whitespace, NUL, multi-line, >512 chars, missing -> None
    rejections = (
        None,
        "",
        "   \t  ",
        '""',
        "''",
        "bad\x00path",
        f"{target_dir}\x00extra",
        f"{target_dir}\nsecond line",
        f"{target_dir}\r\nsecond line",
        str(target_dir) + "/" + ("x" * 600),
        str(tmp_path / "nonexistent_clip_target"),
        "just some ordinary prose copied from a browser",
    )
    for raw in rejections:
        assert places.detect_clipboard_path(raw) is None, f"Should reject {raw!r}"

    # Real chmod 0o000 directory -> rejected cleanly as None
    if _is_non_root():
        locked = tmp_path / "clip_locked"
        locked.mkdir()
        os.chmod(locked, 0o000)
        try:
            assert places.detect_clipboard_path(str(locked)) is None
        finally:
            os.chmod(locked, 0o755)


def test_r_pl_005_detect_clipboard_path_remote_unc_without_probing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    places = _places()
    unc = r"\\clipnas\share\folder"
    probed = _spy_fs_probes(monkeypatch, "clipnas")

    # Uncached remote UNC returns ClipboardPath(is_remote=True, is_file=False) with zero probing
    det = places.detect_clipboard_path(f'"{unc}"', platform_name="win32")
    assert probed == []
    assert isinstance(det, places.ClipboardPath)
    assert det.is_remote is True
    assert det.is_file is False
    assert det.target_dir == unc

    # Cached offline or denied (Mapping snapshot or PathHealthCache) -> None with zero probing
    assert (
        places.detect_clipboard_path(
            unc,
            health_cache=types.MappingProxyType({unc: "offline"}),
            platform_name="win32",
        )
        is None
    )
    cache = PathHealthCache()
    cache.set(unc, "denied")
    assert places.detect_clipboard_path(unc, health_cache=cache, platform_name="win32") is None
    assert probed == []


def test_r_pl_005_complete_path_prefix_local_trailing_slash_tilde_and_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    demo = tmp_path / "demo"
    demo.mkdir()
    demo_sibling = tmp_path / "demo_sibling"
    demo_sibling.mkdir()

    alpha = demo / "alpha"
    alpine = demo / "alpine"
    beta = demo / "beta"
    for d in (alpha, alpine, beta):
        d.mkdir()
    # Regular file matching "al" prefix MUST NOT appear in directory completions
    (demo / "almanac.txt").write_text("file", encoding="utf-8")

    # T-93: partial prefix "/tmp/demo/al" and case-insensitive "/tmp/demo/AL"
    matches_al = places.complete_path_prefix(f"{demo}/al")
    assert [norm_key(p) for p in matches_al] == [norm_key(str(alpha)), norm_key(str(alpine))]

    matches_upper = places.complete_path_prefix(f"{demo}/AL")
    assert [norm_key(p) for p in matches_upper] == [norm_key(str(alpha)), norm_key(str(alpine))]

    # T-93 & E3 F-7: trailing slash "/tmp/demo/" lists children of demo, NOT siblings in tmp_path
    matches_slash = places.complete_path_prefix(f"{demo}/")
    slash_keys = [norm_key(p) for p in matches_slash]
    assert slash_keys == [norm_key(str(alpha)), norm_key(str(alpine)), norm_key(str(beta))]
    assert norm_key(str(demo_sibling)) not in slash_keys

    # Isolated "~/" expansion lists children of fake_home, NEVER touching operator real home
    fake_home = tmp_path / "fake_home"
    fake_home_sibling = tmp_path / "fake_home_sibling"
    (fake_home / "code").mkdir(parents=True)
    (fake_home / "docs").mkdir(parents=True)
    fake_home_sibling.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))

    tilde_matches = places.complete_path_prefix("~/")
    tilde_keys = [norm_key(p) for p in tilde_matches]
    assert tilde_keys == [norm_key(str(fake_home / "code")), norm_key(str(fake_home / "docs"))]
    assert norm_key(str(fake_home_sibling)) not in tilde_keys

    # Relative prefix against base_dir
    rel_matches = places.complete_path_prefix("al", base_dir=str(demo))
    assert [norm_key(p) for p in rel_matches] == [norm_key(str(alpha)), norm_key(str(alpine))]

    # Limit cap
    many = tmp_path / "many_dirs"
    many.mkdir()
    for i in range(10):
        (many / f"d_{i:02d}").mkdir()
    limited = places.complete_path_prefix(f"{many}/", limit=3)
    assert len(limited) == 3

    # Invalid / empty / NUL / missing parent -> [] without raising
    for bad in ("", "   ", "bad\x00/a", f"{tmp_path}/does_not_exist/a"):
        assert places.complete_path_prefix(bad) == []

    # Real chmod 0o000 parent -> [] without raising
    if _is_non_root():
        locked_parent = tmp_path / "locked_comp_parent"
        (locked_parent / "inner").mkdir(parents=True)
        os.chmod(locked_parent, 0o000)
        try:
            assert places.complete_path_prefix(f"{locked_parent}/") == []
            assert places.complete_path_prefix(f"{locked_parent}/in") == []
        finally:
            os.chmod(locked_parent, 0o755)


def test_r_pl_005_complete_path_prefix_skips_cached_bad_and_uncached_remote_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = _places()
    parent = tmp_path / "comp_health"
    ok_dir = parent / "ok_dir"
    denied_dir = parent / "denied_dir"
    offline_dir = parent / "offline_dir"
    for d in (ok_dir, denied_dir, offline_dir):
        d.mkdir(parents=True)

    # PathHealthCache excludes cached denied/offline children
    cache = PathHealthCache()
    cache.set(str(denied_dir), "denied")
    cache.set(str(offline_dir), "offline")
    res_cache = places.complete_path_prefix(f"{parent}/", health_cache=cache)
    assert [norm_key(p) for p in res_cache] == [norm_key(str(ok_dir))]

    # Immutable Mapping snapshot excludes cached denied/offline children
    snap = types.MappingProxyType({str(denied_dir): "denied", str(offline_dir): "offline"})
    res_snap = places.complete_path_prefix(f"{parent}/", health_cache=snap)
    assert [norm_key(p) for p in res_snap] == [norm_key(str(ok_dir))]

    # T-93 & E3 F-3: uncached remote UNC parent returns [] with ZERO os.scandir/os.stat probes
    probed = _spy_fs_probes(monkeypatch, "deadserver")
    assert places.complete_path_prefix(r"\\deadserver\share\a", platform_name="win32") == []
    assert (
        places.complete_path_prefix(
            r"\\deadserver\share\\",
            health_cache=PathHealthCache(),
            platform_name="win32",
        )
        == []
    )
    assert probed == []


# ---------------------------------------------------------------------------
# R-BK-003: Dismissed Smart Places persistence in bookmark store
# ---------------------------------------------------------------------------


def test_r_bk_003_dismiss_place_persists_deduplicates_and_defensive_copy(tmp_path: Path) -> None:
    store_file = tmp_path / "bookmarks.json"
    d1 = tmp_path / "place_alpha"
    d2 = tmp_path / "place_beta"
    d1.mkdir()
    d2.mkdir()

    store = BookmarkStore(storage_path=store_file)

    # T-94: dismiss valid path -> True; duplicate (including trailing slash) -> False
    assert store.dismiss_place(str(d1)) is True
    assert store.is_dismissed(str(d1)) is True
    assert store.is_dismissed(f"{d1}/") is True
    assert store.dismiss_place(str(d1)) is False
    assert store.dismiss_place(f"{d1}/") is False

    # UNC trailing-slash normalization deduplication
    assert store.dismiss_place(r"\\nas\share\docs") is True
    assert store.dismiss_place(r"\\nas\share\docs\\") is False
    assert store.is_dismissed(r"\\nas\share\docs\\") is True

    assert store.dismiss_place(str(d2)) is True
    assert len(store.dismissed_places) == 3

    # Defensive copy: external mutation of dismissed_places MUST NOT mutate store state
    copy_view = store.dismissed_places
    assert isinstance(copy_view, list)
    copy_view.append("injected_external_entry")
    copy_view.clear()
    assert len(store.dismissed_places) == 3
    assert store.is_dismissed(str(d1)) is True
    assert store.is_dismissed("injected_external_entry") is False

    # Negative control: survives reload from disk in schema v2 storage
    reloaded = BookmarkStore(storage_path=store_file)
    assert reloaded.storage_error == ""
    assert reloaded.is_dismissed(str(d1)) is True
    assert reloaded.is_dismissed(str(d2)) is True
    assert reloaded.is_dismissed(r"\\nas\share\docs") is True
    saved_json = json.loads(store_file.read_text(encoding="utf-8"))
    assert saved_json["version"] == 2
    assert isinstance(saved_json["dismissed_places"], list)
    assert len(saved_json["dismissed_places"]) == 3


def test_r_bk_003_dismiss_place_evicts_oldest_at_200_cap(tmp_path: Path) -> None:
    store_file = tmp_path / "bookmarks.json"
    store = BookmarkStore(storage_path=store_file)

    paths = [str(tmp_path / f"dismissed_{i:03d}") for i in range(201)]
    for p in paths:
        assert store.dismiss_place(p) is True

    # T-94 & E3 F-8: cap at 200 with newest-kept eviction (201st kept, 1st evicted!)
    assert len(store.dismissed_places) == 200
    assert store.is_dismissed(paths[200]) is True
    assert store.is_dismissed(paths[1]) is True
    assert store.is_dismissed(paths[0]) is False

    # Persists evicted state across reload
    reloaded = BookmarkStore(storage_path=store_file)
    assert len(reloaded.dismissed_places) == 200
    assert reloaded.is_dismissed(paths[200]) is True
    assert reloaded.is_dismissed(paths[0]) is False


def test_r_bk_003_dismiss_and_is_dismissed_guard_empty_nul_and_deleted_cwd(tmp_path: Path) -> None:
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    cwd_dir = tmp_path / "dismissed_cwd"
    cwd_dir.mkdir()
    assert store.dismiss_place(str(cwd_dir)) is True
    assert store.is_dismissed(str(tmp_path / "never_dismissed")) is False

    # T-95: chdir into dismissed dir so unguarded norm_key("") == cwd -> would wrongly return True!
    orig_cwd = os.getcwd()
    try:
        os.chdir(cwd_dir)
        for bad in ("", "   ", "\t\n", "bad\x00path", f"{cwd_dir}\x00suffix"):
            assert store.is_dismissed(bad) is False
            assert store.dismiss_place(bad) is False
    finally:
        os.chdir(orig_cwd)

    # T-95: deleted cwd with relative path returns False without raising FileNotFoundError (POSIX only; Windows locks active cwd)
    if os.name != "nt":
        ephemeral = tmp_path / "ephemeral_dismiss_cwd"
        with _deleted_cwd(ephemeral):
            assert store.is_dismissed("rel_path") is False
            assert store.is_dismissed("") is False
            assert store.is_dismissed("bad\x00path") is False
            assert store.dismiss_place("rel_path") is False
            assert store.dismiss_place("") is False
            assert store.dismiss_place("bad\x00path") is False


def test_r_bk_003_v2_backward_compat_and_restore_dismissed_places(tmp_path: Path) -> None:
    # 1. Backward-compatible load of existing v2 file WITHOUT "dismissed_places" key
    legacy_file = tmp_path / "v2_legacy.json"
    pinned_dir = tmp_path / "existing_pin"
    pinned_dir.mkdir()
    legacy_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(pinned_dir),
                "pins": [{"label": "KeepPin", "path": str(pinned_dir), "group": "Work"}],
                "recents": [],
                "destinations": [],
                "preferences": {"palette": "corgi"},
                "recent_commands": [],
            }
        ),
        encoding="utf-8",
    )

    store = BookmarkStore(storage_path=legacy_file)
    assert store.storage_error == ""
    assert store.dismissed_places == []
    assert store.is_pinned(str(pinned_dir)) is True

    # T-96: dismiss 2 places -> restore returns 2 and persists empty list across reload
    p1 = tmp_path / "drop_one"
    p2 = tmp_path / "drop_two"
    p1.mkdir()
    p2.mkdir()
    assert store.dismiss_place(str(p1)) is True
    assert store.dismiss_place(str(p2)) is True
    assert len(store.dismissed_places) == 2

    restored = store.restore_dismissed_places()
    assert restored == 2
    assert store.dismissed_places == []
    assert store.is_dismissed(str(p1)) is False
    assert store.is_dismissed(str(p2)) is False
    assert store.restore_dismissed_places() == 0

    reloaded = BookmarkStore(storage_path=legacy_file)
    assert reloaded.dismissed_places == []
    assert reloaded.is_dismissed(str(p1)) is False
    assert reloaded.is_pinned(str(pinned_dir)) is True

    # 2. Sanitizes corrupt / duplicate / NUL entries in loaded "dismissed_places"
    dirty_file = tmp_path / "v2_dirty.json"
    dirty_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(pinned_dir),
                "pins": [],
                "recents": [],
                "destinations": [],
                "dismissed_places": ["", "   ", "bad\x00entry", 42, None, str(p1), str(p1), str(p2)],
            }
        ),
        encoding="utf-8",
    )
    sanitized = BookmarkStore(storage_path=dirty_file)
    assert sanitized.storage_error == ""
    assert len(sanitized.dismissed_places) == 2
    assert sanitized.is_dismissed(str(p1)) is True
    assert sanitized.is_dismissed(str(p2)) is True
