"""Independent core test suite for folio v2.4 inc-1 (cloud reparse and extended-length fallback).

Covers R-CLD-001 through R-CLD-009 against .dev-flow-v2.4/inc-1/01-requirements.md,
interfaces.md, and graph.md.

All folio imports (especially new fs_safe symbols) stay inside test bodies so pytest
collects every test cleanly on base commit 90eca4a without collection-time ImportError.
"""
from __future__ import annotations

import errno
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest


# ---------------------------------------------------------------------------
# Shared test fixtures / stand-ins (pure test scaffolding, no product imports)
# ---------------------------------------------------------------------------

_FILE_ATTRIBUTE_DIRECTORY = 0x00000010
_FILE_ATTRIBUTE_REPARSE_POINT = 0x00000400
_FILE_ATTRIBUTE_OFFLINE = 0x00001000
_FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x00040000
_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x00400000

_IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
_IO_REPARSE_TAG_SYMLINK = 0xA000000C
_IO_REPARSE_TAG_ONEDRIVE = 0x80000021
_IO_REPARSE_TAG_CLOUD_BASE = 0x9000001A
_IO_REPARSE_TAG_CLOUD_MASK = 0x0000F000
_IO_REPARSE_TAG_APPEXECLINK = 0x8000001B

_DENIED_WINERRORS = (5, 65, 1314, 1326)


class _WinOSError(OSError):
    """OSError carrying an explicit Windows winerror attribute on any platform."""

    def __init__(self, winerror: int, message: str = "Windows error") -> None:
        super().__init__(0, message)
        self.winerror = winerror


class _TrackedScandir:
    """Fake os.scandir iterator tracking handle closure and supporting mid-iteration errors."""

    def __init__(
        self,
        entries: list[Any] | None = None,
        *,
        enter_error: Exception | None = None,
        mid_iter_error: tuple[int, Exception] | None = None,
    ) -> None:
        self._entries = list(entries or [])
        self._idx = 0
        self._enter_error = enter_error
        self._mid_iter_error = mid_iter_error
        self.closed = False
        self.entered = False
        self.exited = False

    def __enter__(self) -> _TrackedScandir:
        self.entered = True
        if self._enter_error is not None:
            raise self._enter_error
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.exited = True
        self.closed = True
        return False

    def close(self) -> None:
        self.closed = True

    def __iter__(self) -> _TrackedScandir:
        return self

    def __next__(self) -> Any:
        if self._mid_iter_error is not None and self._idx == self._mid_iter_error[0]:
            raise self._mid_iter_error[1]
        if self._idx >= len(self._entries):
            raise StopIteration
        item = self._entries[self._idx]
        self._idx += 1
        return item


class _FakeDirEntry:
    """Minimal os.DirEntry stand-in enforcing follow_symlinks=False."""

    def __init__(
        self,
        name: str,
        path: str,
        *,
        is_dir: bool = False,
        is_file: bool = False,
        is_symlink: bool = False,
        stat_result: Any = None,
        stat_error: Exception | None = None,
        forbid_follow: bool = True,
    ) -> None:
        self.name = name
        self.path = path
        self._is_dir = is_dir
        self._is_file = is_file
        self._is_symlink = is_symlink
        self._stat_result = stat_result
        self._stat_error = stat_error
        self._forbid_follow = forbid_follow

    def __fspath__(self) -> str:
        return self.path

    def is_symlink(self) -> bool:
        return self._is_symlink

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        if self._forbid_follow:
            assert follow_symlinks is False, "is_dir must pass follow_symlinks=False"
        return self._is_dir

    def is_file(self, follow_symlinks: bool = True) -> bool:
        if self._forbid_follow:
            assert follow_symlinks is False, "is_file must pass follow_symlinks=False"
        return self._is_file

    def stat(self, follow_symlinks: bool = True) -> Any:
        if self._forbid_follow:
            assert follow_symlinks is False, "stat must pass follow_symlinks=False"
        if self._stat_error is not None:
            raise self._stat_error
        if self._stat_result is not None:
            return self._stat_result
        if self._is_symlink:
            mode = stat.S_IFLNK | 0o777
        elif self._is_dir:
            mode = stat.S_IFDIR | 0o755
        elif self._is_file:
            mode = stat.S_IFREG | 0o644
        else:
            mode = 0
        return _make_stat(mode=mode)


class _FakeJunctionEntry(_FakeDirEntry):
    """DirEntry stand-in exposing Python 3.12+ is_junction()."""

    def __init__(
        self,
        name: str,
        path: str,
        *,
        junction: bool = True,
        stat_result: Any = None,
        stat_error: Exception | None = None,
    ) -> None:
        super().__init__(
            name,
            path,
            is_dir=True,
            is_file=False,
            is_symlink=False,
            stat_result=stat_result,
            stat_error=stat_error,
        )
        self._junction = junction

    def is_junction(self) -> bool:
        return self._junction


class _CloudAnnotatingEntry:
    """Wrap a real os.DirEntry to inject Windows reparse attributes on selected paths."""

    def __init__(
        self,
        real_entry: os.DirEntry[str],
        overrides: dict[str, dict[str, Any]],
    ) -> None:
        self._real = real_entry
        self.name = real_entry.name
        self.path = real_entry.path
        self._override = overrides.get(os.path.normpath(_strip_win_prefix(real_entry.path)))

    def __fspath__(self) -> str:
        return self.path

    def is_symlink(self) -> bool:
        if self._override and "is_symlink" in self._override:
            return bool(self._override["is_symlink"])
        return self._real.is_symlink()

    def is_junction(self) -> bool:
        if self._override and "is_junction" in self._override:
            return bool(self._override["is_junction"])
        fn = getattr(self._real, "is_junction", None)
        return bool(fn()) if callable(fn) else False

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        if self._override and "is_dir" in self._override:
            return bool(self._override["is_dir"])
        return self._real.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, follow_symlinks: bool = True) -> bool:
        if self._override and "is_file" in self._override:
            return bool(self._override["is_file"])
        return self._real.is_file(follow_symlinks=follow_symlinks)

    def stat(self, follow_symlinks: bool = True) -> Any:
        real_st = self._real.stat(follow_symlinks=follow_symlinks)
        if not self._override:
            return real_st
        return SimpleNamespace(
            st_mode=self._override.get("st_mode", real_st.st_mode),
            st_size=self._override.get("st_size", real_st.st_size),
            st_mtime=self._override.get("st_mtime", real_st.st_mtime),
            st_ctime=self._override.get("st_ctime", real_st.st_ctime),
            st_mtime_ns=self._override.get("st_mtime_ns", real_st.st_mtime_ns),
            st_ino=real_st.st_ino,
            st_dev=real_st.st_dev,
            st_file_attributes=self._override.get("st_file_attributes", 0),
            st_reparse_tag=self._override.get("st_reparse_tag", 0),
        )


def _make_stat(
    *,
    mode: int = stat.S_IFREG | 0o644,
    size: int = 0,
    mtime: float = 1700000000.0,
    ctime: float = 1700000000.0,
    mtime_ns: int = 1700000000_000000000,
    attrs: int = 0,
    tag: int = 0,
) -> SimpleNamespace:
    return SimpleNamespace(
        st_mode=mode,
        st_size=size,
        st_mtime=mtime,
        st_ctime=ctime,
        st_mtime_ns=mtime_ns,
        st_ino=0,
        st_dev=0,
        st_file_attributes=attrs,
        st_reparse_tag=tag,
    )


def _strip_win_prefix(path: str) -> str:
    return path[4:] if path.startswith("\\\\?\\") else path


def _patch_native_mapping(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    fn: Callable[..., str],
) -> None:
    """Patch to_native_path (and native_path if present) on both fs_safe and target module."""
    from folio import fs_safe

    monkeypatch.setattr(fs_safe, "to_native_path", fn)
    if hasattr(module, "to_native_path"):
        monkeypatch.setattr(module, "to_native_path", fn)
    if hasattr(module, "native_path"):
        monkeypatch.setattr(module, "native_path", fn)


# ===========================================================================
# R-CLD-001: Cloud reparse tag allowlist classifier
# ===========================================================================


def test_r_cld_001_cloud_base_and_constants() -> None:
    """R-CLD-001: Base cloud reparse tag 0x9000001A returns True and constants match contract."""
    from folio import fs_safe

    assert fs_safe.FILE_ATTRIBUTE_DIRECTORY == _FILE_ATTRIBUTE_DIRECTORY
    assert fs_safe.FILE_ATTRIBUTE_REPARSE_POINT == _FILE_ATTRIBUTE_REPARSE_POINT
    assert fs_safe.FILE_ATTRIBUTE_OFFLINE == _FILE_ATTRIBUTE_OFFLINE
    assert fs_safe.FILE_ATTRIBUTE_RECALL_ON_OPEN == _FILE_ATTRIBUTE_RECALL_ON_OPEN
    assert fs_safe.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS == _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
    assert fs_safe.IO_REPARSE_TAG_MOUNT_POINT == _IO_REPARSE_TAG_MOUNT_POINT
    assert fs_safe.IO_REPARSE_TAG_SYMLINK == _IO_REPARSE_TAG_SYMLINK
    assert fs_safe.IO_REPARSE_TAG_ONEDRIVE == _IO_REPARSE_TAG_ONEDRIVE
    assert fs_safe.IO_REPARSE_TAG_CLOUD_BASE == _IO_REPARSE_TAG_CLOUD_BASE
    assert fs_safe.IO_REPARSE_TAG_CLOUD_MASK == _IO_REPARSE_TAG_CLOUD_MASK

    assert fs_safe.is_cloud_reparse_tag(fs_safe.IO_REPARSE_TAG_CLOUD_BASE) is True


def test_r_cld_001_all_sixteen_cloud_variants_allowed() -> None:
    """R-CLD-001: All 16 masked Cloud Files tags 0x9000001A..0x9000F01A return True."""
    from folio import fs_safe

    variants = [_IO_REPARSE_TAG_CLOUD_BASE | (n << 12) for n in range(16)]
    assert len(variants) == 16
    assert 0x9000601A in variants
    assert variants[0] == 0x9000001A
    assert variants[-1] == 0x9000F01A
    for tag in variants:
        assert fs_safe.is_cloud_reparse_tag(tag) is True, f"Expected True for {hex(tag)}"


def test_r_cld_001_onedrive_legacy_tag_allowed() -> None:
    """R-CLD-001: Legacy OneDrive reparse tag 0x80000021 returns True."""
    from folio import fs_safe

    assert fs_safe.is_cloud_reparse_tag(_IO_REPARSE_TAG_ONEDRIVE) is True


def test_r_cld_001_symlink_tag_rejected() -> None:
    """R-CLD-001: Symbolic link reparse tag 0xA000000C returns False."""
    from folio import fs_safe

    assert fs_safe.is_cloud_reparse_tag(_IO_REPARSE_TAG_SYMLINK) is False


def test_r_cld_001_mount_point_tag_rejected() -> None:
    """R-CLD-001: Mount point / NTFS junction reparse tag 0xA0000003 returns False."""
    from folio import fs_safe

    assert fs_safe.is_cloud_reparse_tag(_IO_REPARSE_TAG_MOUNT_POINT) is False


def test_r_cld_001_unknown_and_appexeclink_tags_rejected() -> None:
    """R-CLD-001: AppExecLink, near-miss cloud tags, zero, and unknown tags return False."""
    from folio import fs_safe

    rejected = [
        0,
        _IO_REPARSE_TAG_APPEXECLINK,
        0x9000001B,
        0x9000011A,
        0x9001001A,
        0x80000020,
        0x80000022,
        0xA000001A,
        0x80000017,  # IO_REPARSE_TAG_WOF
        0xFFFFFFFF,
    ]
    for tag in rejected:
        assert fs_safe.is_cloud_reparse_tag(tag) is False, f"Expected False for {hex(tag)}"


def test_r_cld_001_bool_and_non_int_rejected() -> None:
    """R-CLD-001: Booleans and non-integer inputs return False."""
    from folio import fs_safe

    for bad in (True, False, None, "0x9000601A", float(0x9000601A), b"\x1a\x00\x00\x90", object()):
        assert fs_safe.is_cloud_reparse_tag(bad) is False, f"Expected False for {bad!r}"


def test_r_cld_001_negative_zero_and_overflow_rejected() -> None:
    """R-CLD-001: Zero, negative integers, and >32-bit unsigned integers return False."""
    from folio import fs_safe

    # -0x6FFFFFE6 shares lower 32 bits with 0x9000001A in two's complement
    out_of_range = [
        0,
        -1,
        -0x6FFFFFE6,
        -0x9000601A,
        0x1_0000_0000,
        0x1_9000_001A,
        0x1_9000_601A,
        0x1_8000_0021,
        0xFFFF_FFFF_FFFF,
    ]
    for tag in out_of_range:
        assert fs_safe.is_cloud_reparse_tag(tag) is False, f"Expected False for {tag:#x}"


# ===========================================================================
# R-CLD-002: Fail-closed link versus cloud stat classification
# ===========================================================================


def test_r_cld_002_symlink_mode_is_link() -> None:
    """R-CLD-002: Symbolic link st_mode classifies as a link."""
    from folio import fs_safe

    st = _make_stat(mode=stat.S_IFLNK | 0o777, attrs=0, tag=0)
    assert fs_safe.is_link_reparse_stat(st) is True


def test_r_cld_002_symlink_mode_with_cloud_tag_still_link() -> None:
    """R-CLD-002: S_ISLNK mode overrides valid cloud and OneDrive reparse tags."""
    from folio import fs_safe

    for tag in (0x9000601A, _IO_REPARSE_TAG_CLOUD_BASE, _IO_REPARSE_TAG_ONEDRIVE):
        st = _make_stat(
            mode=stat.S_IFLNK | 0o777,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_safe.is_link_reparse_stat(st) is True


def test_r_cld_002_cloud_dir_reparse_is_not_link() -> None:
    """R-CLD-002: Valid cloud reparse directory stat classifies as non-link for all 16 variants."""
    from folio import fs_safe

    for n in range(16):
        tag = _IO_REPARSE_TAG_CLOUD_BASE | (n << 12)
        st = _make_stat(
            mode=stat.S_IFDIR | 0o755,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_safe.is_link_reparse_stat(st) is False, f"Expected non-link for {hex(tag)}"


def test_r_cld_002_onedrive_tag_is_not_link() -> None:
    """R-CLD-002: Valid legacy OneDrive reparse directory stat classifies as non-link."""
    from folio import fs_safe

    st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=_IO_REPARSE_TAG_ONEDRIVE,
    )
    assert fs_safe.is_link_reparse_stat(st) is False


def test_r_cld_002_junction_symlink_and_unknown_reparse_tags_are_link() -> None:
    """R-CLD-002: Junction, symlink, and AppExecLink tags classify as link even without 0x0400 attr."""
    from folio import fs_safe

    for tag in (_IO_REPARSE_TAG_MOUNT_POINT, _IO_REPARSE_TAG_SYMLINK, _IO_REPARSE_TAG_APPEXECLINK):
        for attrs in (_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY, 0):
            st = _make_stat(mode=stat.S_IFDIR | 0o755, attrs=attrs, tag=tag)
            assert fs_safe.is_link_reparse_stat(st) is True


def test_r_cld_002_untagged_reparse_attr_is_link() -> None:
    """R-CLD-002: Reparse-point attribute without a valid cloud tag classifies as link."""
    from folio import fs_safe

    cases = [
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            st_reparse_tag=0,
        ),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT,
            st_reparse_tag=None,
        ),
    ]
    for st in cases:
        assert fs_safe.is_link_reparse_stat(st) is True


def test_r_cld_002_false_true_and_zero_float_fail_closed() -> None:
    """R-CLD-002: False, True, and 0.0 in mode, tag, or attributes fail closed as link."""
    from folio import fs_safe

    malformed_cases = [
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=False, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=True, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0.0, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0, st_reparse_tag=False),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0, st_reparse_tag=True),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0, st_reparse_tag=0.0),
        SimpleNamespace(st_mode=False, st_file_attributes=0, st_reparse_tag=0),
        SimpleNamespace(st_mode=True, st_file_attributes=0, st_reparse_tag=0),
        SimpleNamespace(st_mode=0.0, st_file_attributes=0, st_reparse_tag=0),
    ]
    for st in malformed_cases:
        assert fs_safe.is_link_reparse_stat(st) is True, f"Failed to fail-closed on {st!r}"


def test_r_cld_002_negative_and_overflow_fields_fail_closed_no_crash() -> None:
    """R-CLD-002: Negative or >32-bit unsigned stat fields fail closed without OverflowError."""
    from folio import fs_safe

    cases = [
        SimpleNamespace(st_mode=-1),
        SimpleNamespace(st_mode=0x1_0000_0000),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=-0x0401, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=-1, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0x1_0000_0000, st_reparse_tag=0),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0, st_reparse_tag=-1),
        SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0, st_reparse_tag=0x1_9000_601A),
    ]
    for st in cases:
        assert fs_safe.is_link_reparse_stat(st) is True, f"Expected fail-closed True on {st!r}"


def test_r_cld_002_corrupt_attr_with_cloud_tag_fails_closed() -> None:
    """R-CLD-002: Valid cloud tag does NOT bypass validation of corrupt attributes or mode."""
    from folio import fs_safe

    cases = [
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_reparse_tag=0x9000601A,
            st_file_attributes="corrupt",
        ),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_reparse_tag=0x9000601A,
            st_file_attributes=False,
        ),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_reparse_tag=0x9000601A,
            st_file_attributes=-0x0401,
        ),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_reparse_tag=0x9000601A,
            st_file_attributes=0x1_0000_0410,
        ),
        SimpleNamespace(
            st_mode="bad-mode",
            st_reparse_tag=0x9000601A,
            st_file_attributes=0x0410,
        ),
    ]
    for st in cases:
        assert fs_safe.is_link_reparse_stat(st) is True, f"Expected fail-closed True on {st!r}"


def test_r_cld_002_plain_stat_and_none_not_link(tmp_path: Path) -> None:
    """R-CLD-002: None, plain stat objects, and real local directory lstat return False."""
    from folio import fs_safe

    assert fs_safe.is_link_reparse_stat(None) is False
    assert fs_safe.is_link_reparse_stat(SimpleNamespace(st_mode=stat.S_IFDIR | 0o755)) is False
    assert fs_safe.is_link_reparse_stat(_make_stat(mode=stat.S_IFREG | 0o644, attrs=0x20, tag=0)) is False
    assert fs_safe.is_link_reparse_stat(os.lstat(tmp_path)) is False


# ===========================================================================
# R-CLD-003: Unhydrated cloud placeholder file detection
# ===========================================================================


def test_r_cld_003_offline_file_is_unhydrated() -> None:
    """R-CLD-003: Regular file carrying FILE_ATTRIBUTE_OFFLINE returns True."""
    from folio import fs_safe

    plain_offline = _make_stat(mode=stat.S_IFREG | 0o644, attrs=_FILE_ATTRIBUTE_OFFLINE, tag=0)
    cloud_offline = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_OFFLINE | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(plain_offline) is True
    assert fs_safe.is_unhydrated_cloud_stat(cloud_offline) is True


def test_r_cld_003_recall_on_open_file_is_unhydrated() -> None:
    """R-CLD-003: Regular file carrying FILE_ATTRIBUTE_RECALL_ON_OPEN returns True."""
    from folio import fs_safe

    st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_OPEN | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(st) is True


def test_r_cld_003_recall_on_data_access_file_is_unhydrated() -> None:
    """R-CLD-003: Regular file carrying FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS returns True."""
    from folio import fs_safe

    st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(st) is True


def test_r_cld_003_cloud_directory_mode_is_false() -> None:
    """R-CLD-003: Cloud directories with S_IFDIR mode return False even with recall/offline flags."""
    from folio import fs_safe

    dir_with_attr = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    dir_without_attr = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_OFFLINE | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(dir_with_attr) is False
    assert fs_safe.is_unhydrated_cloud_stat(dir_without_attr) is False


def test_r_cld_003_directory_attr_flag_is_false() -> None:
    """R-CLD-003: FILE_ATTRIBUTE_DIRECTORY flag forces False even if st_mode is 0 or absent."""
    from folio import fs_safe

    zero_mode_dir_attr = SimpleNamespace(
        st_mode=0,
        st_file_attributes=_FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        st_reparse_tag=0x9000601A,
    )
    no_mode_dir_attr = SimpleNamespace(
        st_file_attributes=_FILE_ATTRIBUTE_DIRECTORY | _FILE_ATTRIBUTE_OFFLINE,
        st_reparse_tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(zero_mode_dir_attr) is False
    assert fs_safe.is_unhydrated_cloud_stat(no_mode_dir_attr) is False


def test_r_cld_003_symlink_junction_and_untagged_reparse_false() -> None:
    """R-CLD-003: Link entries carrying offline or recall flags return False."""
    from folio import fs_safe

    symlink_st = _make_stat(
        mode=stat.S_IFLNK | 0o777,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    junction_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=_IO_REPARSE_TAG_MOUNT_POINT,
    )
    untagged_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | _FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0,
    )
    assert fs_safe.is_unhydrated_cloud_stat(symlink_st) is False
    assert fs_safe.is_unhydrated_cloud_stat(junction_st) is False
    assert fs_safe.is_unhydrated_cloud_stat(untagged_st) is False


def test_r_cld_003_negative_malformed_and_missing_attrs_false() -> None:
    """R-CLD-003: Negative, malformed, missing file attributes, and None return False safely."""
    from folio import fs_safe

    cases = [
        None,
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=None),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=-1),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=-0x00400000),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=True),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=0x1_0040_0000),
        SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes="0x400000"),
    ]
    for st in cases:
        assert fs_safe.is_unhydrated_cloud_stat(st) is False, f"Expected False for {st!r}"


def test_r_cld_003_overflow_and_malformed_mode_false_no_crash() -> None:
    """R-CLD-003: Out-of-range or malformed st_mode returns False without raising OverflowError."""
    from folio import fs_safe

    for bad_mode in (-1, 0x1_0000_0000, True, False, "bad"):
        st = SimpleNamespace(
            st_mode=bad_mode,
            st_file_attributes=_FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
            st_reparse_tag=0x9000601A,
        )
        assert fs_safe.is_unhydrated_cloud_stat(st) is False


def test_r_cld_003_hydrated_local_and_pinned_cloud_file_false(tmp_path: Path) -> None:
    """R-CLD-003: Hydrated local regular files and pinned cloud files return False."""
    from folio import fs_safe

    local_file = tmp_path / "hydrated.txt"
    local_file.write_bytes(b"hydrated content")

    hydrated_local = _make_stat(mode=stat.S_IFREG | 0o644, attrs=0x20, tag=0)
    pinned_cloud = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | 0x20,
        tag=0x9000601A,
    )
    assert fs_safe.is_unhydrated_cloud_stat(hydrated_local) is False
    assert fs_safe.is_unhydrated_cloud_stat(pinned_cloud) is False
    assert fs_safe.is_unhydrated_cloud_stat(os.lstat(local_file)) is False


# ===========================================================================
# R-CLD-004: Safe traversable directory stat predicate
# ===========================================================================


def test_r_cld_004_plain_dir_is_traversable(tmp_path: Path) -> None:
    """R-CLD-004: Plain directory stat and real local directory lstat return True."""
    from folio import fs_safe

    assert fs_safe.is_safe_traversable_dir_stat(_make_stat(mode=stat.S_IFDIR | 0o755)) is True
    assert fs_safe.is_safe_traversable_dir_stat(os.lstat(tmp_path)) is True


def test_r_cld_004_cloud_reparse_dir_is_traversable() -> None:
    """R-CLD-004: Cloud-tagged and OneDrive-tagged reparse directories return True."""
    from folio import fs_safe

    for tag in (_IO_REPARSE_TAG_CLOUD_BASE, 0x9000601A, 0x9000F01A, _IO_REPARSE_TAG_ONEDRIVE):
        st = _make_stat(
            mode=stat.S_IFDIR | 0o755,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_safe.is_safe_traversable_dir_stat(st) is True


def test_r_cld_004_regular_file_and_none_not_traversable(tmp_path: Path) -> None:
    """R-CLD-004: Regular files, cloud regular files, None, and missing mode return False."""
    from folio import fs_safe

    f = tmp_path / "regular.txt"
    f.write_text("hi", encoding="utf-8")

    cloud_file = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    assert fs_safe.is_safe_traversable_dir_stat(None) is False
    assert fs_safe.is_safe_traversable_dir_stat(SimpleNamespace()) is False
    assert fs_safe.is_safe_traversable_dir_stat(_make_stat(mode=stat.S_IFREG | 0o644)) is False
    assert fs_safe.is_safe_traversable_dir_stat(cloud_file) is False
    assert fs_safe.is_safe_traversable_dir_stat(os.lstat(f)) is False


def test_r_cld_004_overflow_and_malformed_mode_false_no_crash() -> None:
    """R-CLD-004: Negative, >32-bit, boolean, string, and None modes return False safely."""
    from folio import fs_safe

    for bad_mode in (-1, 0x1_0000_0000, True, False, "dir", None):
        assert fs_safe.is_safe_traversable_dir_stat(SimpleNamespace(st_mode=bad_mode)) is False


def test_r_cld_004_symlink_dir_not_traversable() -> None:
    """R-CLD-004: Symlink modes (even with cloud tag) and symlink reparse tag return False."""
    from folio import fs_safe

    plain_sym = _make_stat(mode=stat.S_IFLNK | 0o777)
    cloud_sym = _make_stat(
        mode=stat.S_IFLNK | 0o777,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    tag_sym = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=_IO_REPARSE_TAG_SYMLINK,
    )
    assert fs_safe.is_safe_traversable_dir_stat(plain_sym) is False
    assert fs_safe.is_safe_traversable_dir_stat(cloud_sym) is False
    assert fs_safe.is_safe_traversable_dir_stat(tag_sym) is False


def test_r_cld_004_junction_dir_not_traversable() -> None:
    """R-CLD-004: NTFS junction and AppExecLink reparse directories return False."""
    from folio import fs_safe

    for tag in (_IO_REPARSE_TAG_MOUNT_POINT, _IO_REPARSE_TAG_APPEXECLINK):
        st = _make_stat(
            mode=stat.S_IFDIR | 0o755,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_safe.is_safe_traversable_dir_stat(st) is False


def test_r_cld_004_untagged_reparse_dir_not_traversable() -> None:
    """R-CLD-004: Untagged reparse-point directories fail closed returning False."""
    from folio import fs_safe

    st_zero = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0,
    )
    st_missing = SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o755,
        st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
    )
    assert fs_safe.is_safe_traversable_dir_stat(st_zero) is False
    assert fs_safe.is_safe_traversable_dir_stat(st_missing) is False


# ===========================================================================
# R-CLD-005: Guarded Windows extended-length prefix fallback on access checks
# ===========================================================================


def test_r_cld_005_probe_dir_access_fallback_ok_and_handle_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-005: probe_dir_access retries unprefixed local path and closes handles per attempt."""
    from folio import fs_safe

    ext_path = r"\\?\C:\Users\a\SP"
    plain_path = r"C:\Users\a\SP"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)

    # Subcase 1: scandir raises non-denied OSError on extended prefix, succeeds on plain path
    calls_1: list[str] = []
    ok_handle_1 = _TrackedScandir()

    def _scandir_1(target: str) -> Any:
        calls_1.append(target)
        if target == ext_path:
            raise _WinOSError(87, "The parameter is incorrect")
        if target == plain_path:
            return ok_handle_1
        raise AssertionError(f"Unexpected path {target!r}")

    assert fs_safe.probe_dir_access(plain_path, scandir_fn=_scandir_1) == "ok"
    assert calls_1 == [ext_path, plain_path]
    assert ok_handle_1.closed is True

    # Subcase 2 (F-4): attempt 1 returns handle whose __enter__ raises non-denied OSError;
    # attempt 1 handle MUST be closed via per-attempt cleanup before/after attempt 2 succeeds.
    calls_2: list[str] = []
    failing_handle = _TrackedScandir(enter_error=_WinOSError(87, "enter failed"))
    ok_handle_2 = _TrackedScandir()

    def _scandir_2(target: str) -> Any:
        calls_2.append(target)
        if target == ext_path:
            return failing_handle
        if target == plain_path:
            assert failing_handle.closed is True, "Attempt 1 handle leaked before retry"
            return ok_handle_2
        raise AssertionError(f"Unexpected path {target!r}")

    assert fs_safe.probe_dir_access(plain_path, scandir_fn=_scandir_2) == "ok"
    assert calls_2 == [ext_path, plain_path]
    assert failing_handle.closed is True
    assert ok_handle_2.closed is True

    # Subcase 3: both attempts fail with non-denied OSError -> "offline"
    calls_3: list[str] = []

    def _scandir_both_fail(target: str) -> Any:
        calls_3.append(target)
        raise _WinOSError(87, "still failing")

    assert fs_safe.probe_dir_access(plain_path, scandir_fn=_scandir_both_fail) == "offline"
    assert calls_3 == [ext_path, plain_path]


def test_r_cld_005_safe_is_dir_fallback_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: safe_is_dir retries unprefixed local path on False or non-denied OSError."""
    from folio import fs_safe

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)
    orig_is_dir = Path.is_dir

    # Subcase 1: extended prefix returns False, unprefixed returns True
    calls_false: list[str] = []

    def _fake_is_dir_false(self: Path) -> bool:
        s = str(self)
        if s in (ext_path, plain_path):
            calls_false.append(s)
            return s == plain_path
        return orig_is_dir(self)

    monkeypatch.setattr(Path, "is_dir", _fake_is_dir_false)
    assert fs_safe.safe_is_dir(plain_path) is True
    assert calls_false == [ext_path, plain_path]

    # Subcase 2: extended prefix raises non-denied OSError, unprefixed returns True
    calls_err: list[str] = []

    def _fake_is_dir_err(self: Path) -> bool:
        s = str(self)
        if s in (ext_path, plain_path):
            calls_err.append(s)
            if s == ext_path:
                raise _WinOSError(87, "invalid parameter")
            return True
        return orig_is_dir(self)

    monkeypatch.setattr(Path, "is_dir", _fake_is_dir_err)
    assert fs_safe.safe_is_dir(plain_path) is True
    assert calls_err == [ext_path, plain_path]


def test_r_cld_005_safe_exists_fallback_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: safe_exists retries unprefixed local path on False or non-denied OSError."""
    from folio import fs_safe

    ext_path = r"\\?\C:\SP\f.txt"
    plain_path = r"C:\SP\f.txt"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)
    orig_exists = Path.exists

    # Subcase 1: extended prefix returns False, unprefixed returns True
    calls_false: list[str] = []

    def _fake_exists_false(self: Path) -> bool:
        s = str(self)
        if s in (ext_path, plain_path):
            calls_false.append(s)
            return s == plain_path
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", _fake_exists_false)
    assert fs_safe.safe_exists(plain_path) is True
    assert calls_false == [ext_path, plain_path]

    # Subcase 2: extended prefix raises non-denied OSError, unprefixed returns True
    calls_err: list[str] = []

    def _fake_exists_err(self: Path) -> bool:
        s = str(self)
        if s in (ext_path, plain_path):
            calls_err.append(s)
            if s == ext_path:
                raise OSError(errno.EINVAL, "einval")
            return True
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", _fake_exists_err)
    assert fs_safe.safe_exists(plain_path) is True
    assert calls_err == [ext_path, plain_path]


def test_r_cld_005_safe_stat_fallback_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: safe_stat retries unprefixed local path for both lstat and stat on non-denied OSError."""
    from folio import fs_safe

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    expected_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)

    real_lstat = os.lstat
    real_stat = os.stat
    lstat_calls: list[str] = []
    stat_calls: list[str] = []

    def _fake_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_path, plain_path):
            lstat_calls.append(s)
            if s == ext_path:
                raise OSError(errno.EINVAL, "invalid argument")
            return expected_st
        return real_lstat(target, *args, **kwargs)

    def _fake_stat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_path, plain_path):
            stat_calls.append(s)
            if s == ext_path:
                raise _WinOSError(87, "invalid parameter")
            return expected_st
        return real_stat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    monkeypatch.setattr(os, "stat", _fake_stat)

    assert fs_safe.safe_stat(plain_path, follow_symlinks=False) is expected_st
    assert lstat_calls == [ext_path, plain_path]

    assert fs_safe.safe_stat(plain_path, follow_symlinks=True) is expected_st
    assert stat_calls == [ext_path, plain_path]


def test_r_cld_005_denied_winerrors_and_permission_error_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-005: is_denied_error identifies denied errors and no access helper retries them."""
    from folio import fs_safe

    denied_errors: list[BaseException] = [
        PermissionError("access denied"),
        OSError(errno.EACCES, "eacces"),
        OSError(errno.EPERM, "eperm"),
        *[_WinOSError(code, f"winerror {code}") for code in _DENIED_WINERRORS],
    ]
    for exc in denied_errors:
        assert fs_safe.is_denied_error(exc) is True, f"Expected denied for {exc!r}"

    non_denied_errors: list[BaseException] = [
        _WinOSError(87, "invalid param"),
        OSError(errno.ENOENT, "no such file"),
        OSError(errno.EINVAL, "einval"),
        RuntimeError("runtime"),
        ValueError("value"),
    ]
    for exc in non_denied_errors:
        assert fs_safe.is_denied_error(exc) is False, f"Expected non-denied for {exc!r}"

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)

    orig_is_dir = Path.is_dir
    orig_exists = Path.exists
    real_lstat = os.lstat

    for exc in denied_errors:
        probe_calls: list[str] = []

        def _probe(target: str, _exc: BaseException = exc) -> Any:
            probe_calls.append(target)
            raise _exc

        assert fs_safe.probe_dir_access(plain_path, scandir_fn=_probe) == "denied"
        assert probe_calls == [ext_path], f"probe_dir_access retried denied {exc!r}"

        isdir_calls: list[str] = []

        def _fake_is_dir(self: Path, _exc: BaseException = exc) -> bool:
            s = str(self)
            if s in (ext_path, plain_path):
                isdir_calls.append(s)
                raise _exc
            return orig_is_dir(self)

        monkeypatch.setattr(Path, "is_dir", _fake_is_dir)
        assert fs_safe.safe_is_dir(plain_path) is False
        assert isdir_calls == [ext_path], f"safe_is_dir retried denied {exc!r}"

        exists_calls: list[str] = []

        def _fake_exists(self: Path, _exc: BaseException = exc) -> bool:
            s = str(self)
            if s in (ext_path, plain_path):
                exists_calls.append(s)
                raise _exc
            return orig_exists(self)

        monkeypatch.setattr(Path, "exists", _fake_exists)
        assert fs_safe.safe_exists(plain_path) is False
        assert exists_calls == [ext_path], f"safe_exists retried denied {exc!r}"

        stat_calls: list[str] = []

        def _fake_lstat(target: Any, *args: Any, _exc: BaseException = exc, **kwargs: Any) -> Any:
            s = os.fspath(target)
            if s in (ext_path, plain_path):
                stat_calls.append(s)
                raise _exc
            return real_lstat(target, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _fake_lstat)
        assert fs_safe.safe_stat(plain_path, follow_symlinks=False) is None
        assert stat_calls == [ext_path], f"safe_stat retried denied {exc!r}"


def test_r_cld_005_runtime_and_value_error_no_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: RuntimeError and ValueError never trigger a fallback retry in any access helper."""
    from folio import fs_safe

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: ext_path)

    orig_is_dir = Path.is_dir
    orig_exists = Path.exists
    real_lstat = os.lstat

    for exc in (RuntimeError("unexpected runtime"), ValueError("bad value")):
        probe_calls: list[str] = []

        def _probe(target: str, _exc: Exception = exc) -> Any:
            probe_calls.append(target)
            raise _exc

        assert fs_safe.probe_dir_access(plain_path, scandir_fn=_probe) == "offline"
        assert probe_calls == [ext_path]

        isdir_calls: list[str] = []

        def _fake_is_dir(self: Path, _exc: Exception = exc) -> bool:
            s = str(self)
            if s in (ext_path, plain_path):
                isdir_calls.append(s)
                raise _exc
            return orig_is_dir(self)

        monkeypatch.setattr(Path, "is_dir", _fake_is_dir)
        assert fs_safe.safe_is_dir(plain_path) is False
        assert isdir_calls == [ext_path]

        exists_calls: list[str] = []

        def _fake_exists(self: Path, _exc: Exception = exc) -> bool:
            s = str(self)
            if s in (ext_path, plain_path):
                exists_calls.append(s)
                raise _exc
            return orig_exists(self)

        monkeypatch.setattr(Path, "exists", _fake_exists)
        assert fs_safe.safe_exists(plain_path) is False
        assert exists_calls == [ext_path]

        stat_calls: list[str] = []

        def _fake_lstat(target: Any, *args: Any, _exc: Exception = exc, **kwargs: Any) -> Any:
            s = os.fspath(target)
            if s in (ext_path, plain_path):
                stat_calls.append(s)
                raise _exc
            return real_lstat(target, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _fake_lstat)
        assert fs_safe.safe_stat(plain_path, follow_symlinks=False) is None
        assert stat_calls == [ext_path]


def test_r_cld_005_strip_prefix_valid_and_rejects_drive_relative_dotdot_slash_nul(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-005: strip_local_extended_prefix accepts normalized rooted drives and rejects hostile shapes."""
    from folio import fs_safe

    # Valid normalized local drive paths
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\Users\a\SP") == r"C:\Users\a\SP"
    assert fs_safe.strip_local_extended_prefix("\\\\?\\C:\\") == "C:\\"
    assert fs_safe.strip_local_extended_prefix(r"\\?\d:\SharePoint\Docs\file.txt") == r"d:\SharePoint\Docs\file.txt"

    # Hostile / non-normalized paths MUST return None
    rejected = [
        r"\\?\C:foo",
        r"\\?\C:",
        r"\\?\1:\foo",
        "\\\\?\\É:\\foo",
        r"\\?\C:\dir\.\foo",
        r"\\?\C:\dir\..\foo",
        r"\\?\C:\..",
        r"\\?\C:\.",
        r"\\?\C:\dir/sub",
        "\\\\?\\C:\\dir\\a\x00b",
        r"\\?\C:\dir\\sub",
        r"C:\Users\a\SP",
        r"\\.\C:\Users\a\SP",
        r"\\?\Volume{01234567-89ab-cdef-0123-456789abcdef}\foo",
        "",
        None,
        123,
    ]
    for bad in rejected:
        assert fs_safe.strip_local_extended_prefix(bad) is None, f"Expected None for {bad!r}"

    # Verify probe_dir_access does NOT retry a dot-dot path
    dotdot = r"\\?\C:\dir\..\foo"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: dotdot)
    calls: list[str] = []

    def _scandir(target: str) -> Any:
        calls.append(target)
        raise _WinOSError(87, "invalid")

    assert fs_safe.probe_dir_access(dotdot, scandir_fn=_scandir) == "offline"
    assert calls == [dotdot]


def test_r_cld_005_reserved_device_names_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: Reserved Windows device names are never stripped and never retried."""
    from folio import fs_safe

    reserved_bases = [
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *[f"COM{i}" for i in range(1, 10)],
        *[f"LPT{i}" for i in range(1, 10)],
    ]
    for name in reserved_bases:
        assert fs_safe.strip_local_extended_prefix(f"\\\\?\\C:\\dir\\{name}") is None
        assert fs_safe.strip_local_extended_prefix(f"\\\\?\\C:\\dir\\{name.lower()}") is None
        assert fs_safe.strip_local_extended_prefix(f"\\\\?\\C:\\dir\\{name}.txt") is None
        assert fs_safe.strip_local_extended_prefix(f"\\\\?\\C:\\dir\\{name}:stream") is None
        assert fs_safe.strip_local_extended_prefix(f"\\\\?\\C:\\{name}\\sub") is None

    # Space before extension/colon on reserved stem (e.g. "CON .txt")
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\dir\CON .txt") is None
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\dir\COM1.txt:ads") is None

    # Legitimate names merely sharing a prefix remain allowed
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\dir\CONSOLE\report.txt") == r"C:\dir\CONSOLE\report.txt"
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\dir\COM10\file.txt") == r"C:\dir\COM10\file.txt"
    assert fs_safe.strip_local_extended_prefix(r"\\?\C:\dir\NULLABLE.py") == r"C:\dir\NULLABLE.py"

    # End-to-end no-retry in safe_exists and probe_dir_access (T-807)
    nul_path = r"\\?\C:\dir\NUL"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: nul_path)
    orig_exists = Path.exists
    exists_calls: list[str] = []

    def _fake_exists(self: Path) -> bool:
        s = str(self)
        if s in (nul_path, r"C:\dir\NUL"):
            exists_calls.append(s)
            return False
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", _fake_exists)
    assert fs_safe.safe_exists(nul_path) is False
    assert exists_calls == [nul_path]

    probe_calls: list[str] = []

    def _scandir(target: str) -> Any:
        probe_calls.append(target)
        raise _WinOSError(87, "invalid")

    assert fs_safe.probe_dir_access(nul_path, scandir_fn=_scandir) == "offline"
    assert probe_calls == [nul_path]


def test_r_cld_005_trailing_space_and_dot_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: Segments with trailing spaces or dots are rejected and never retried."""
    from folio import fs_safe

    rejected = [
        r"\\?\C:\dir\sub ",
        r"\\?\C:\dir\sub.",
        r"\\?\C:\dir \sub",
        r"\\?\C:\dir.\sub",
        r"\\?\C:\dir\file.txt ",
        r"\\?\C:\dir\file.txt.",
        r"\\?\C:\dir\   ",
    ]
    for bad in rejected:
        assert fs_safe.strip_local_extended_prefix(bad) is None, f"Expected None for {bad!r}"

    trailing_space = r"\\?\C:\dir\sub "
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: trailing_space)
    calls: list[str] = []

    def _scandir(target: str) -> Any:
        calls.append(target)
        raise _WinOSError(87, "invalid")

    assert fs_safe.probe_dir_access(trailing_space, scandir_fn=_scandir) == "offline"
    assert calls == [trailing_space]


def test_r_cld_005_unc_path_never_stripped_or_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-005: Extended UNC paths return None from strip and never retry in any access helper."""
    from folio import fs_safe

    for unc in (
        r"\\?\UNC\srv\share",
        r"\\?\unc\srv\share\dir",
        r"\\?\UNC\C:\foo",
        r"\\srv\share",
    ):
        assert fs_safe.strip_local_extended_prefix(unc) is None

    unc_path = r"\\?\UNC\srv\share"
    monkeypatch.setattr(fs_safe, "to_native_path", lambda p, **kw: unc_path)

    probe_calls: list[str] = []

    def _scandir(target: str) -> Any:
        probe_calls.append(target)
        raise _WinOSError(87, "invalid")

    assert fs_safe.probe_dir_access(unc_path, scandir_fn=_scandir) == "offline"
    assert probe_calls == [unc_path]

    orig_is_dir = Path.is_dir
    isdir_calls: list[str] = []

    def _fake_is_dir(self: Path) -> bool:
        s = str(self)
        if s == unc_path or "srv\\share" in s.lower():
            isdir_calls.append(s)
            return False
        return orig_is_dir(self)

    monkeypatch.setattr(Path, "is_dir", _fake_is_dir)
    assert fs_safe.safe_is_dir(unc_path) is False
    assert [c.rstrip("\\") for c in isdir_calls] == [unc_path]

    orig_exists = Path.exists
    exists_calls: list[str] = []

    def _fake_exists(self: Path) -> bool:
        s = str(self)
        if s == unc_path or "srv\\share" in s.lower():
            exists_calls.append(s)
            return False
        return orig_exists(self)

    monkeypatch.setattr(Path, "exists", _fake_exists)
    assert fs_safe.safe_exists(unc_path) is False
    assert [c.rstrip("\\") for c in exists_calls] == [unc_path]

    real_lstat = os.lstat
    stat_calls: list[str] = []

    def _fake_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = os.fspath(target)
        if s == unc_path or "srv\\share" in s.lower():
            stat_calls.append(s)
            raise _WinOSError(87, "invalid")
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    assert fs_safe.safe_stat(unc_path, follow_symlinks=False) is None
    assert stat_calls == [unc_path]


# ===========================================================================
# R-CLD-006: Directory scan cloud folder traversal and fail-closed verification
# ===========================================================================


def test_r_cld_006_cloud_reparse_folder_traversed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Cloud reparse child dir is emitted as normal folder and descended by MetadataScanner."""
    from folio import scanner

    root = str(tmp_path / "sharepoint_root")
    sub_path = os.path.join(root, "Projects")
    nested_path = os.path.join(sub_path, "brief.docx")

    cloud_dir_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    nested_file_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        size=2048,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        tag=0x9000601A,
    )

    entries_by_dir = {
        root: [_FakeDirEntry("Projects", sub_path, is_dir=True, stat_result=cloud_dir_st)],
        sub_path: [_FakeDirEntry("brief.docx", nested_path, is_file=True, stat_result=nested_file_st)],
    }

    def _fake_scandir(target: str) -> _TrackedScandir:
        key = _strip_win_prefix(target)
        if key in entries_by_dir:
            return _TrackedScandir(entries_by_dir[key])
        raise FileNotFoundError(target)

    monkeypatch.setattr(os, "scandir", _fake_scandir)

    updates: list[Any] = []
    sc = scanner.MetadataScanner(root, generation=1, on_update=updates.append)
    sc.scan()

    dir_events = [u.event for u in updates if isinstance(u.event, scanner.DirectoryMetadata)]
    finished_events = [u.event for u in updates if isinstance(u.event, scanner.ScanFinished)]

    assert len(dir_events) == 2
    root_ev = next(ev for ev in dir_events if ev.path == root)
    sub_ev = next(ev for ev in dir_events if ev.path == sub_path)

    assert len(root_ev.entries) == 1
    assert root_ev.entries[0].name == "Projects"
    assert root_ev.entries[0].is_dir is True
    assert root_ev.entries[0].is_link is False
    assert root_ev.entries[0].error is None

    assert len(sub_ev.entries) == 1
    assert sub_ev.entries[0].name == "brief.docx"
    assert sub_ev.entries[0].is_dir is False
    assert sub_ev.entries[0].is_link is False
    assert sub_ev.entries[0].size == 2048

    assert len(finished_events) == 1
    assert finished_events[0].discovered_directories == 2
    assert finished_events[0].scanned_directories == 2
    assert finished_events[0].issues == 0


def test_r_cld_006_onedrive_reparse_folder_traversed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Legacy OneDrive reparse child dir (0x80000021) is emitted as folder and queued."""
    from folio import scanner

    root = str(tmp_path / "onedrive_root")
    sub_path = os.path.join(root, "Synced")
    onedrive_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=_IO_REPARSE_TAG_ONEDRIVE,
    )

    monkeypatch.setattr(
        os,
        "scandir",
        lambda target: _TrackedScandir(
            [_FakeDirEntry("Synced", sub_path, is_dir=True, stat_result=onedrive_st)]
        ),
    )

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    assert len(result.entries) == 1
    assert result.entries[0].is_dir is True
    assert result.entries[0].is_link is False
    assert result.entries[0].error is None
    assert child_dirs == [sub_path]
    assert result.issues == 0


def test_r_cld_006_stat_error_recovered_by_safe_stat_cloud_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Non-denied item.stat() OSError recovers via one-shot safe_stat before classifying."""
    from folio import scanner

    root = str(tmp_path / "recover_root")
    cloud_sub = os.path.join(root, "RecoveredCloud")
    untagged_sub = os.path.join(root, "RecoveredUntagged")

    cloud_dir_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    untagged_dir_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0,
    )

    entries = [
        _FakeDirEntry(
            "RecoveredCloud",
            cloud_sub,
            is_dir=True,
            stat_error=_WinOSError(87, "DirEntry stat failed"),
        ),
        _FakeDirEntry(
            "RecoveredUntagged",
            untagged_sub,
            is_dir=True,
            stat_error=OSError(errno.EINVAL, "DirEntry stat failed"),
        ),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    real_lstat = os.lstat
    lstat_calls: list[str] = []

    def _fake_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = _strip_win_prefix(os.fspath(target))
        if s == cloud_sub:
            lstat_calls.append(s)
            return cloud_dir_st
        if s == untagged_sub:
            lstat_calls.append(s)
            return untagged_dir_st
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _fake_lstat)

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    by_name = {e.name: e for e in result.entries}
    assert by_name["RecoveredCloud"].is_dir is True
    assert by_name["RecoveredCloud"].is_link is False
    assert by_name["RecoveredCloud"].error is None

    assert by_name["RecoveredUntagged"].is_dir is False
    assert by_name["RecoveredUntagged"].is_link is True
    assert by_name["RecoveredUntagged"].error is None

    assert child_dirs == [cloud_sub]
    assert result.issues == 0
    assert lstat_calls == [cloud_sub, untagged_sub]


def test_r_cld_006_unrecovered_stat_error_fails_closed_not_traversed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Unverified child dir whose item.stat and safe_stat both fail fails closed."""
    from folio import scanner

    root = str(tmp_path / "unverified_root")
    sub_path = os.path.join(root, "MysteryDir")

    entry_obj = _FakeDirEntry(
        "MysteryDir",
        sub_path,
        is_dir=True,
        stat_error=_WinOSError(87, "stat unavailable"),
    )
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir([entry_obj]))

    real_lstat = os.lstat
    lstat_calls: list[str] = []

    def _fake_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = _strip_win_prefix(os.fspath(target))
        if s == sub_path:
            lstat_calls.append(s)
            raise _WinOSError(87, "safe_stat also failed")
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _fake_lstat)

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    assert len(result.entries) == 1
    meta = result.entries[0]
    assert meta.is_dir is False
    assert meta.error is not None
    assert child_dirs == []
    assert result.issues == 1
    expected_lstat_calls = [sub_path, sub_path] if os.name == "nt" else [sub_path]
    assert lstat_calls == expected_lstat_calls


def test_r_cld_006_confirmed_link_preserved_on_stat_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Confirmed symlink or junction preserves is_link=True when stat fails."""
    from folio import scanner

    root = str(tmp_path / "confirmed_links")
    sym_path = os.path.join(root, "BrokenSym")
    junc_path = os.path.join(root, "BrokenJunction")

    entries = [
        _FakeDirEntry(
            "BrokenSym",
            sym_path,
            is_dir=False,
            is_symlink=True,
            stat_error=OSError(errno.EIO, "io failure"),
        ),
        _FakeJunctionEntry(
            "BrokenJunction",
            junc_path,
            junction=True,
            stat_error=PermissionError("access denied"),
        ),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    real_lstat = os.lstat

    def _fake_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = _strip_win_prefix(os.fspath(target))
        if s in (sym_path, junc_path):
            raise OSError(errno.EIO, "still failing")
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _fake_lstat)

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    by_name = {e.name: e for e in result.entries}
    for name in ("BrokenSym", "BrokenJunction"):
        assert by_name[name].is_link is True, f"{name} lost confirmed is_link=True on error"
        assert by_name[name].is_dir is False
        assert by_name[name].error is not None

    assert child_dirs == []
    assert result.issues == 2


def test_r_cld_006_denied_winerror_entry_marked_denied_no_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Per-entry denied winerrors are marked access-denied without safe_stat retry."""
    from folio import scanner

    root = str(tmp_path / "denied_entries")
    p1 = os.path.join(root, "PrivDir")
    p2 = os.path.join(root, "AclDir")

    entries = [
        _FakeDirEntry("PrivDir", p1, is_dir=True, stat_error=_WinOSError(1314, "privilege not held")),
        _FakeDirEntry("AclDir", p2, is_dir=True, stat_error=_WinOSError(5, "access denied")),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    real_lstat = os.lstat
    lstat_calls: list[str] = []

    def _spy_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        s = _strip_win_prefix(os.fspath(target))
        if s in (p1, p2):
            lstat_calls.append(s)
            raise AssertionError(f"safe_stat must not retry denied error for {s}")
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _spy_lstat)

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    assert len(result.entries) == 2
    for meta in result.entries:
        assert meta.is_dir is False
        assert meta.error is not None
        assert "denied" in meta.error.lower(), f"Expected denied error text, got {meta.error!r}"
    assert child_dirs == []
    assert result.issues == 2
    assert lstat_calls == []


def test_r_cld_006_junction_and_symlink_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Symlinks, Python 3.12 junctions, and NTFS mount-point tags stay blocked."""
    from folio import scanner

    root = str(tmp_path / "blocked_links")
    sym_path = os.path.join(root, "SymLink")
    junc_method_path = os.path.join(root, "JuncMethod")
    junc_tag_path = os.path.join(root, "JuncTag")

    entries = [
        _FakeDirEntry("SymLink", sym_path, is_dir=True, is_symlink=True),
        _FakeJunctionEntry("JuncMethod", junc_method_path, junction=True),
        _FakeDirEntry(
            "JuncTag",
            junc_tag_path,
            is_dir=True,
            stat_result=_make_stat(
                mode=stat.S_IFDIR | 0o755,
                attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
                tag=_IO_REPARSE_TAG_MOUNT_POINT,
            ),
        ),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    assert len(result.entries) == 3
    for meta in result.entries:
        assert meta.is_link is True, f"Expected is_link=True for {meta.name}"
        assert meta.is_dir is False, f"Expected is_dir=False for {meta.name}"
    assert child_dirs == []


def test_r_cld_006_untagged_and_non_cloud_reparse_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-006: Untagged reparse-point dirs and AppExecLink dirs remain blocked as links."""
    from folio import scanner

    root = str(tmp_path / "untagged_blocked")
    untagged_path = os.path.join(root, "UntaggedReparse")
    appexec_path = os.path.join(root, "AppExecDir")

    entries = [
        _FakeDirEntry(
            "UntaggedReparse",
            untagged_path,
            is_dir=True,
            stat_result=_make_stat(
                mode=stat.S_IFDIR | 0o755,
                attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
                tag=0,
            ),
        ),
        _FakeDirEntry(
            "AppExecDir",
            appexec_path,
            is_dir=True,
            stat_result=_make_stat(
                mode=stat.S_IFDIR | 0o755,
                attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
                tag=_IO_REPARSE_TAG_APPEXECLINK,
            ),
        ),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    sc = scanner.MetadataScanner(root, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(root, discovered=1, scanned=0, issues=0)

    assert len(result.entries) == 2
    for meta in result.entries:
        assert meta.is_link is True
        assert meta.is_dir is False
    assert child_dirs == []


# ===========================================================================
# R-CLD-007: Directory scan extended-length local drive open fallback
# ===========================================================================


def test_r_cld_007_extended_prefix_open_recovers_no_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-007: _open_scandir retries unprefixed local path on open error without duplicating entries."""
    from folio import scanner

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    _patch_native_mapping(monkeypatch, scanner, lambda p, **kw: ext_path if str(p) == plain_path else str(p))

    file_st = _make_stat(mode=stat.S_IFREG | 0o644, size=128)
    cloud_dir_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )

    def _make_entries() -> list[_FakeDirEntry]:
        return [
            _FakeDirEntry("alpha.txt", os.path.join(plain_path, "alpha.txt"), is_file=True, stat_result=file_st),
            _FakeDirEntry("sub", os.path.join(plain_path, "sub"), is_dir=True, stat_result=cloud_dir_st),
        ]

    # Subcase 1: direct _open_scandir contract
    direct_calls: list[str] = []
    direct_handle = _TrackedScandir(_make_entries())

    def _scandir_open_fallback(target: str) -> _TrackedScandir:
        direct_calls.append(target)
        if target == ext_path:
            raise _WinOSError(87, "invalid parameter")
        if target == plain_path:
            return direct_handle
        raise AssertionError(f"Unexpected scandir target {target!r}")

    monkeypatch.setattr(os, "scandir", _scandir_open_fallback)
    sc = scanner.MetadataScanner(plain_path, generation=1, on_update=lambda _: None)
    with sc._open_scandir(plain_path) as it:
        names = [item.name for item in it]
    assert names == ["alpha.txt", "sub"]
    assert direct_calls == [ext_path, plain_path]
    assert direct_handle.closed is True

    # Subcase 2: _read_directory recovers cleanly with exact entry count (no duplicates)
    read_calls: list[str] = []

    def _scandir_read_fallback(target: str) -> _TrackedScandir:
        read_calls.append(target)
        if target == ext_path:
            raise _WinOSError(87, "invalid parameter")
        if target == plain_path:
            return _TrackedScandir(_make_entries())
        raise AssertionError(f"Unexpected scandir target {target!r}")

    monkeypatch.setattr(os, "scandir", _scandir_read_fallback)
    result, child_dirs = sc._read_directory(plain_path, discovered=1, scanned=0, issues=0)
    assert result.error is None
    assert result.error_state == "fresh"
    assert [e.name for e in result.entries] == ["alpha.txt", "sub"]
    assert len(child_dirs) == 1
    assert read_calls == [ext_path, plain_path]

    # Subcase 3: mid-iteration OSError after successful open MUST NOT re-open or duplicate
    mid_calls: list[str] = []

    def _scandir_mid_fail(target: str) -> _TrackedScandir:
        mid_calls.append(target)
        return _TrackedScandir(
            _make_entries(),
            mid_iter_error=(1, OSError(errno.EIO, "stream dropped mid-iteration")),
        )

    monkeypatch.setattr(os, "scandir", _scandir_mid_fail)
    mid_res, mid_children = sc._read_directory(plain_path, discovered=1, scanned=0, issues=0)
    assert mid_calls == [ext_path]
    assert mid_res.error_state == "offline"
    assert mid_res.issues == 1
    assert mid_children == []


def test_r_cld_007_denied_winerror_stays_denied_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-007: Denied winerrors on directory open stay denied with 1 attempt and no retry."""
    from folio import scanner

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    _patch_native_mapping(monkeypatch, scanner, lambda p, **kw: ext_path)

    sc = scanner.MetadataScanner(plain_path, generation=1, on_update=lambda _: None)

    for code in _DENIED_WINERRORS:
        calls: list[str] = []

        def _scandir_denied(target: str, _code: int = code) -> Any:
            calls.append(target)
            raise _WinOSError(_code, f"denied {code}")

        monkeypatch.setattr(os, "scandir", _scandir_denied)
        result, child_dirs = sc._read_directory(plain_path, discovered=1, scanned=0, issues=0)
        assert result.error_state == "denied", f"Expected denied for winerror={code}"
        assert result.issues == 1
        assert child_dirs == []
        assert calls == [ext_path], f"Unexpected retry on denied winerror={code}"


def test_r_cld_007_permission_error_stays_denied_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-007: PermissionError on directory open stays denied with 1 attempt and no retry."""
    from folio import scanner

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    _patch_native_mapping(monkeypatch, scanner, lambda p, **kw: ext_path)

    calls: list[str] = []

    def _scandir_perm(target: str) -> Any:
        calls.append(target)
        raise PermissionError("Access is denied")

    monkeypatch.setattr(os, "scandir", _scandir_perm)
    sc = scanner.MetadataScanner(plain_path, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(plain_path, discovered=1, scanned=0, issues=0)

    assert result.error_state == "denied"
    assert result.issues == 1
    assert child_dirs == []
    assert calls == [ext_path]


def test_r_cld_007_both_open_failures_stay_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-007: Dual open failures stay offline after 2 calls; guarded UNC/reserved paths fail in 1."""
    from folio import scanner

    ext_path = r"\\?\C:\SP"
    plain_path = r"C:\SP"
    _patch_native_mapping(monkeypatch, scanner, lambda p, **kw: ext_path)

    calls: list[str] = []

    def _scandir_both_fail(target: str) -> Any:
        calls.append(target)
        if target == ext_path:
            raise _WinOSError(87, "invalid param")
        raise OSError(errno.ENOENT, "missing")

    monkeypatch.setattr(os, "scandir", _scandir_both_fail)
    sc = scanner.MetadataScanner(plain_path, generation=1, on_update=lambda _: None)
    result, child_dirs = sc._read_directory(plain_path, discovered=1, scanned=0, issues=0)

    assert result.error_state == "offline"
    assert result.issues == 1
    assert child_dirs == []
    assert calls == [ext_path, plain_path]

    # Guarded paths (UNC and reserved device name) MUST NOT retry
    for guarded in (r"\\?\UNC\srv\share", r"\\?\C:\dir\NUL"):
        _patch_native_mapping(monkeypatch, scanner, lambda p, _g=guarded, **kw: _g)
        g_calls: list[str] = []

        def _scandir_g(target: str, _c: list[str] = g_calls) -> Any:
            _c.append(target)
            raise _WinOSError(87, "invalid")

        monkeypatch.setattr(os, "scandir", _scandir_g)
        res_g, _ = sc._read_directory(guarded, discovered=1, scanned=0, issues=0)
        assert res_g.error_state == "offline"
        assert g_calls == [guarded]


# ===========================================================================
# R-CLD-008: Background directory watcher cloud folder support and fallback
# ===========================================================================


def test_r_cld_008_cloud_root_snapshotted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Cloud-tagged and OneDrive-tagged root dirs capture valid snapshots."""
    from folio import fs_watch

    root = str(tmp_path / "sp_watch_root")
    for tag in (0x9000601A, _IO_REPARSE_TAG_ONEDRIVE):
        root_st = _make_stat(
            mode=stat.S_IFDIR | 0o755,
            mtime_ns=987654321,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_watch._is_reparse_point(root_st) is False

        real_lstat = os.lstat

        def _fake_lstat(target: Any, *args: Any, _st: Any = root_st, **kwargs: Any) -> Any:
            if _strip_win_prefix(os.fspath(target)) == root:
                return _st
            return real_lstat(target, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _fake_lstat)
        monkeypatch.setattr(
            os,
            "scandir",
            lambda target: _TrackedScandir(
                [_FakeDirEntry("doc.txt", os.path.join(root, "doc.txt"), is_file=True)]
            ),
        )

        snap = fs_watch.capture_dir_snapshot(root, is_remote_fn=lambda _: False)
        assert snap.exists is True
        assert snap.mtime_ns == 987654321
        assert snap.entry_count == 1
        assert snap.entries == (("doc.txt", "f"),)


def test_r_cld_008_cloud_child_classified_as_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Direct child dirs with cloud or OneDrive reparse tags classify as 'd'."""
    from folio import fs_watch

    root = str(tmp_path / "watch_children")
    root_st = _make_stat(mode=stat.S_IFDIR | 0o755, mtime_ns=555)
    cloud_child_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    onedrive_child_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=_IO_REPARSE_TAG_ONEDRIVE,
    )

    real_lstat = os.lstat
    monkeypatch.setattr(
        os,
        "lstat",
        lambda target, *a, **kw: root_st
        if _strip_win_prefix(os.fspath(target)) == root
        else real_lstat(target, *a, **kw),
    )
    monkeypatch.setattr(
        os,
        "scandir",
        lambda target: _TrackedScandir(
            [
                _FakeDirEntry(
                    "CloudSub",
                    os.path.join(root, "CloudSub"),
                    is_dir=True,
                    stat_result=cloud_child_st,
                ),
                _FakeDirEntry(
                    "OneDriveSub",
                    os.path.join(root, "OneDriveSub"),
                    is_dir=True,
                    stat_result=onedrive_child_st,
                ),
            ]
        ),
    )

    snap = fs_watch.capture_dir_snapshot(root, is_remote_fn=lambda _: False)
    assert snap.exists is True
    assert snap.entries == (("CloudSub", "d"), ("OneDriveSub", "d"))


def test_r_cld_008_open_fallback_avoids_offline_poison(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-008: capture_dir_snapshot retries unprefixed local path before caching offline."""
    from folio import fs_safe, fs_watch

    ext_path = r"\\?\C:\Users\op\SP"
    plain_path = r"C:\Users\op\SP"
    _patch_native_mapping(monkeypatch, fs_watch, lambda p, **kw: ext_path)

    root_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        mtime_ns=424242,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    real_lstat = os.lstat
    monkeypatch.setattr(
        os,
        "lstat",
        lambda target, *a, **kw: root_st
        if os.fspath(target) in (ext_path, plain_path)
        else real_lstat(target, *a, **kw),
    )

    # Subcase 1: fallback recovers and health_cache is NOT poisoned offline
    cache = fs_safe.PathHealthCache(ttl_seconds=60.0)
    calls: list[str] = []

    def _scandir_recover(target: str) -> _TrackedScandir:
        calls.append(target)
        if target == ext_path:
            raise _WinOSError(87, "invalid parameter")
        if target == plain_path:
            return _TrackedScandir(
                [_FakeDirEntry("file.txt", os.path.join(plain_path, "file.txt"), is_file=True)]
            )
        raise AssertionError(f"Unexpected scandir target {target!r}")

    monkeypatch.setattr(os, "scandir", _scandir_recover)
    snap = fs_watch.capture_dir_snapshot(
        plain_path, health_cache=cache, is_remote_fn=lambda _: False
    )
    assert snap.exists is True
    assert snap.entries == (("file.txt", "f"),)
    assert cache.get(plain_path) is None, "health_cache was poisoned offline despite fallback success"
    assert calls == [ext_path, plain_path]

    # Subcase 2: both fail -> caches "offline" after 2 attempts
    cache_fail = fs_safe.PathHealthCache(ttl_seconds=60.0)
    fail_calls: list[str] = []

    def _scandir_both_fail(target: str) -> Any:
        fail_calls.append(target)
        raise _WinOSError(87, "offline")

    monkeypatch.setattr(os, "scandir", _scandir_both_fail)
    snap_fail = fs_watch.capture_dir_snapshot(
        plain_path, health_cache=cache_fail, is_remote_fn=lambda _: False
    )
    assert snap_fail.exists is False
    assert cache_fail.get(plain_path) == "offline"
    assert fail_calls == [ext_path, plain_path]

    # Subcase 3: RuntimeError / ValueError -> NO retry
    for exc in (RuntimeError("runtime"), ValueError("value")):
        err_calls: list[str] = []

        def _scandir_non_os(target: str, _exc: Exception = exc, _c: list[str] = err_calls) -> Any:
            _c.append(target)
            raise _exc

        monkeypatch.setattr(os, "scandir", _scandir_non_os)
        snap_err = fs_watch.capture_dir_snapshot(plain_path, is_remote_fn=lambda _: False)
        assert snap_err.exists is False
        assert err_calls == [ext_path]


def test_r_cld_008_denied_winerror_caches_denied_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-008: Denied winerrors on scandir cache 'denied' with 1 attempt and no retry."""
    from folio import fs_safe, fs_watch

    ext_path = r"\\?\C:\Users\op\SP"
    plain_path = r"C:\Users\op\SP"
    _patch_native_mapping(monkeypatch, fs_watch, lambda p, **kw: ext_path)

    root_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        mtime_ns=777,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )
    real_lstat = os.lstat
    monkeypatch.setattr(
        os,
        "lstat",
        lambda target, *a, **kw: root_st
        if os.fspath(target) in (ext_path, plain_path)
        else real_lstat(target, *a, **kw),
    )

    for code in _DENIED_WINERRORS:
        cache = fs_safe.PathHealthCache(ttl_seconds=60.0)
        calls: list[str] = []

        def _scandir_denied(target: str, _code: int = code, _c: list[str] = calls) -> Any:
            _c.append(target)
            raise _WinOSError(_code, f"denied {code}")

        monkeypatch.setattr(os, "scandir", _scandir_denied)
        snap = fs_watch.capture_dir_snapshot(
            plain_path, health_cache=cache, is_remote_fn=lambda _: False
        )
        assert snap.exists is False
        assert cache.get(plain_path) == "denied"
        assert calls == [ext_path], f"Unexpected retry on denied winerror={code}"


def test_r_cld_008_junction_root_returns_empty_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Junction or symlink-tagged root returns empty snapshot with 0 scandir calls."""
    from folio import fs_watch

    root = str(tmp_path / "junc_root")
    scandir_calls: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda target: scandir_calls.append(target))

    real_lstat = os.lstat
    for tag in (_IO_REPARSE_TAG_MOUNT_POINT, _IO_REPARSE_TAG_SYMLINK):
        st = _make_stat(
            mode=stat.S_IFDIR | 0o755,
            mtime_ns=123,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=tag,
        )
        assert fs_watch._is_reparse_point(st) is True
        monkeypatch.setattr(
            os,
            "lstat",
            lambda target, *a, _st=st, **kw: _st
            if _strip_win_prefix(os.fspath(target)) == root
            else real_lstat(target, *a, **kw),
        )
        snap = fs_watch.capture_dir_snapshot(root, is_remote_fn=lambda _: False)
        assert snap.exists is False
        assert snap.entries == ()
        assert scandir_calls == []


def test_r_cld_008_untagged_reparse_root_returns_empty_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Untagged reparse-point root returns empty snapshot with 0 scandir calls."""
    from folio import fs_watch

    root = str(tmp_path / "untagged_root")
    scandir_calls: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda target: scandir_calls.append(target))

    real_lstat = os.lstat
    for st in (
        _make_stat(
            mode=stat.S_IFDIR | 0o755,
            mtime_ns=123,
            attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            tag=0,
        ),
        SimpleNamespace(
            st_mode=stat.S_IFDIR | 0o755,
            st_mtime_ns=123,
            st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        ),
    ):
        assert fs_watch._is_reparse_point(st) is True
        monkeypatch.setattr(
            os,
            "lstat",
            lambda target, *a, _st=st, **kw: _st
            if _strip_win_prefix(os.fspath(target)) == root
            else real_lstat(target, *a, **kw),
        )
        snap = fs_watch.capture_dir_snapshot(root, is_remote_fn=lambda _: False)
        assert snap.exists is False
        assert snap.entries == ()
        assert scandir_calls == []


def test_r_cld_008_untagged_reparse_junction_and_symlink_children_are_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Untagged reparse, junction, and symlink child dirs classify as 'l'."""
    from folio import fs_watch

    root = str(tmp_path / "link_children")
    root_st = _make_stat(mode=stat.S_IFDIR | 0o755, mtime_ns=555)
    real_lstat = os.lstat
    monkeypatch.setattr(
        os,
        "lstat",
        lambda target, *a, **kw: root_st
        if _strip_win_prefix(os.fspath(target)) == root
        else real_lstat(target, *a, **kw),
    )

    entries = [
        _FakeDirEntry(
            "a_untagged",
            os.path.join(root, "a_untagged"),
            is_dir=True,
            stat_result=_make_stat(
                mode=stat.S_IFDIR | 0o755,
                attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
                tag=0,
            ),
        ),
        _FakeDirEntry(
            "b_junc_tag",
            os.path.join(root, "b_junc_tag"),
            is_dir=True,
            stat_result=_make_stat(
                mode=stat.S_IFDIR | 0o755,
                attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
                tag=_IO_REPARSE_TAG_MOUNT_POINT,
            ),
        ),
        _FakeJunctionEntry("c_junc_method", os.path.join(root, "c_junc_method"), junction=True),
        _FakeDirEntry("d_sym", os.path.join(root, "d_sym"), is_dir=True, is_symlink=True),
    ]
    monkeypatch.setattr(os, "scandir", lambda target: _TrackedScandir(entries))

    snap = fs_watch.capture_dir_snapshot(root, is_remote_fn=lambda _: False)
    assert snap.exists is True
    assert snap.entries == (
        ("a_untagged", "l"),
        ("b_junc_tag", "l"),
        ("c_junc_method", "l"),
        ("d_sym", "l"),
    )


def test_r_cld_008_real_posix_direntry_no_stat_regression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-008: Real POSIX os.DirEntry child directories skip de.stat() and _is_reparse_point()."""
    from folio import fs_watch

    work = tmp_path / "posix_watch"
    work.mkdir()
    for name in ("sub_a", "sub_b", "sub_c"):
        (work / name).mkdir()
    (work / "note.txt").write_text("hello", encoding="utf-8")

    real_reparse = fs_watch._is_reparse_point
    reparse_calls: list[Any] = []

    def _spy_reparse(st: Any) -> bool:
        reparse_calls.append(st)
        return real_reparse(st)

    monkeypatch.setattr(fs_watch, "_is_reparse_point", _spy_reparse)

    real_lstat = os.lstat
    lstat_calls: list[str] = []

    def _spy_lstat(target: Any, *args: Any, **kwargs: Any) -> Any:
        lstat_calls.append(os.fspath(target))
        return real_lstat(target, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", _spy_lstat)

    snap = fs_watch.capture_dir_snapshot(work, is_remote_fn=lambda _: False)
    assert snap.exists is True
    assert snap.entries == (
        ("note.txt", "f"),
        ("sub_a", "d"),
        ("sub_b", "d"),
        ("sub_c", "d"),
    )
    if os.name != "nt":
        # Only root stat is queried; none of the 3 real POSIX child DirEntry dirs call stat/reparse.
        assert len(lstat_calls) == 1
        assert len(reparse_calls) == 1


# ===========================================================================
# R-CLD-009: Folder and file comparison cloud support and extended fallback
# ===========================================================================


def test_r_cld_009_cloud_dir_descended_and_compared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: Folder comparison descends into cloud-tagged subdir and compares nested files."""
    from folio import compare_folder

    left = tmp_path / "left"
    right = tmp_path / "right"
    (left / "sp_sub").mkdir(parents=True)
    (right / "sp_sub").mkdir(parents=True)

    (left / "sp_sub" / "diff.txt").write_bytes(b"cloud-left-bytes")
    (right / "sp_sub" / "diff.txt").write_bytes(b"cloud-right-data")
    (left / "sp_sub" / "same.txt").write_bytes(b"identical-bytes!")
    (right / "sp_sub" / "same.txt").write_bytes(b"identical-bytes!")

    overrides = {
        os.path.normpath(str(left / "sp_sub")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            "st_reparse_tag": 0x9000601A,
        },
        os.path.normpath(str(right / "sp_sub")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            "st_reparse_tag": _IO_REPARSE_TAG_ONEDRIVE,
        },
    }

    real_scandir = os.scandir

    def _annotating_scandir(target: Any) -> _TrackedScandir:
        with real_scandir(target) as it:
            wrapped = [_CloudAnnotatingEntry(de, overrides) for de in it]
        return _TrackedScandir(wrapped)

    monkeypatch.setattr(os, "scandir", _annotating_scandir)

    opts = compare_folder.FolderCompareOptions(
        mode="content", follow_symlinks=False, max_workers=1
    )
    result = compare_folder.compare_folders(left, right, options=opts, is_remote_fn=lambda _: False)

    assert result.error is None
    by_rel = {r.rel_path: r for r in result.rows}
    assert "sp_sub/diff.txt" in by_rel
    assert by_rel["sp_sub/diff.txt"].status == "diff_content"
    assert by_rel["sp_sub/diff.txt"].is_link is False
    assert "sp_sub/same.txt" in by_rel
    assert by_rel["sp_sub/same.txt"].status == "same"
    assert by_rel["sp_sub/same.txt"].is_link is False
    assert result.counts["link"] == 0


def test_r_cld_009_cloud_regular_file_compared_and_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: Cloud-tagged regular files compare normally and open safely on Windows branch."""
    from folio import compare_folder

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    payload_same = b"synced-document-v1"
    payload_l = b"version-alpha-0001"
    payload_r = b"version-bravo-0002"
    (left / "same.bin").write_bytes(payload_same)
    (right / "same.bin").write_bytes(payload_same)
    (left / "delta.bin").write_bytes(payload_l)
    (right / "delta.bin").write_bytes(payload_r)

    overrides = {
        os.path.normpath(str(left / "same.bin")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
            "st_reparse_tag": 0x9000601A,
        },
        os.path.normpath(str(right / "same.bin")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT,
            "st_reparse_tag": _IO_REPARSE_TAG_ONEDRIVE,
        },
        os.path.normpath(str(left / "delta.bin")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_OFFLINE,
            "st_reparse_tag": 0x9000601A,
        },
        os.path.normpath(str(right / "delta.bin")): {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT,
            "st_reparse_tag": 0x9000601A,
        },
    }

    real_scandir = os.scandir

    def _annotating_scandir(target: Any) -> _TrackedScandir:
        with real_scandir(target) as it:
            wrapped = [_CloudAnnotatingEntry(de, overrides) for de in it]
        return _TrackedScandir(wrapped)

    monkeypatch.setattr(os, "scandir", _annotating_scandir)

    opts = compare_folder.FolderCompareOptions(
        mode="content", follow_symlinks=False, max_workers=1
    )
    result = compare_folder.compare_folders(left, right, options=opts, is_remote_fn=lambda _: False)

    assert result.error is None
    by_rel = {r.rel_path: r for r in result.rows}
    assert by_rel["same.bin"].status == "same"
    assert by_rel["same.bin"].is_link is False
    assert by_rel["delta.bin"].status == "diff_content"
    assert by_rel["delta.bin"].is_link is False
    assert result.counts["link"] == 0

    # Also exercise Windows branch of _open_regular_file directly for cloud-tagged regular file
    target_file = left / "same.bin"
    cloud_file_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        size=len(payload_same),
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        tag=0x9000601A,
    )
    real_lstat = os.lstat
    _patch_native_mapping(monkeypatch, compare_folder, lambda p, **kw: str(p))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: cloud_file_st
        if os.fspath(p) == str(target_file)
        else real_lstat(p, *a, **kw),
    )

    fh, st = compare_folder._open_regular_file(str(target_file), follow_symlinks=False)
    with fh:
        assert fh.read() == payload_same
    assert stat.S_ISREG(st.st_mode)


def test_r_cld_009_extended_root_and_dir_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-CLD-009: _validate_root_dir and _walk_tree_entries retry unprefixed local path on non-denied OSError."""
    from folio import compare_folder

    ext_root = r"\\?\C:\SP\Left"
    plain_root = r"C:\SP\Left"
    _patch_native_mapping(
        monkeypatch,
        compare_folder,
        lambda p, **kw: ext_root if str(p) == plain_root else str(p),
    )

    # Part 1: _validate_root_dir retries os.stat on non-denied OSError
    real_stat = os.stat
    stat_calls: list[str] = []
    dir_st = _make_stat(
        mode=stat.S_IFDIR | 0o755,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
        tag=0x9000601A,
    )

    def _fake_stat_recover(target: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_root, plain_root):
            stat_calls.append(s)
            if s == ext_root:
                raise _WinOSError(87, "invalid parameter")
            return dir_st
        return real_stat(target, *a, **kw)

    monkeypatch.setattr(os, "stat", _fake_stat_recover)
    resolved, is_remote, err = compare_folder._validate_root_dir(
        plain_root, is_remote_fn=lambda _: False
    )
    assert resolved is not None
    assert is_remote is False
    assert err is None
    assert stat_calls == [ext_root, plain_root]

    # Part 1b: _validate_root_dir does NOT retry denied winerror
    denied_stat_calls: list[str] = []

    def _fake_stat_denied(target: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_root, plain_root):
            denied_stat_calls.append(s)
            raise _WinOSError(1314, "privilege not held")
        return real_stat(target, *a, **kw)

    monkeypatch.setattr(os, "stat", _fake_stat_denied)
    resolved_d, _, err_d = compare_folder._validate_root_dir(
        plain_root, is_remote_fn=lambda _: False
    )
    assert resolved_d is None
    assert err_d is not None
    assert denied_stat_calls == [ext_root]

    # Part 2: _walk_tree_entries retries os.scandir open on non-denied OSError
    walk_calls: list[str] = []
    file_st = _make_stat(mode=stat.S_IFREG | 0o644, size=42)

    def _fake_scandir_recover(target: str) -> _TrackedScandir:
        walk_calls.append(target)
        if target == ext_root:
            raise _WinOSError(87, "invalid parameter")
        if target == plain_root:
            return _TrackedScandir(
                [_FakeDirEntry("doc.txt", os.path.join(plain_root, "doc.txt"), is_file=True, stat_result=file_st)]
            )
        raise AssertionError(f"Unexpected scandir target {target!r}")

    monkeypatch.setattr(os, "scandir", _fake_scandir_recover)
    opts = compare_folder.FolderCompareOptions(follow_symlinks=False, case_sensitive=True)
    entries, error_rows, errored_dirs, trunc, cancelled = compare_folder._walk_tree_entries(
        plain_root, "left", opts
    )
    assert "doc.txt" in entries
    assert len(entries) == 1
    assert error_rows == ()
    assert errored_dirs == set()
    assert trunc is False
    assert cancelled is False
    assert walk_calls == [ext_root, plain_root]

    # Part 2b: _walk_tree_entries does NOT retry denied winerror
    denied_walk_calls: list[str] = []

    def _fake_scandir_denied(target: str) -> Any:
        denied_walk_calls.append(target)
        raise _WinOSError(5, "access denied")

    monkeypatch.setattr(os, "scandir", _fake_scandir_denied)
    entries_d, error_rows_d, _, _, _ = compare_folder._walk_tree_entries(plain_root, "left", opts)
    assert entries_d == {}
    assert len(error_rows_d) == 1
    assert denied_walk_calls == [ext_root]


def test_r_cld_009_extended_file_open_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: _open_regular_file retries lstat and open once on unprefixed local path, never on denied."""
    from folio import compare_folder

    backing = tmp_path / "doc.txt"
    payload = b"sharepoint-cloud-file-content-99"
    backing.write_bytes(payload)

    ext_file = r"\\?\C:\SP\doc.txt"
    plain_file = r"C:\SP\doc.txt"
    cloud_file_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        size=len(payload),
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        tag=0x9000601A,
    )

    real_lstat = os.lstat
    real_open = os.open

    _patch_native_mapping(
        monkeypatch,
        compare_folder,
        lambda p, **kw: ext_file if str(p) == plain_file else str(p),
    )
    monkeypatch.setattr(os, "name", "nt")

    # Subcase A: os.lstat fails on extended prefix, succeeds on stripped path
    lstat_calls_a: list[str] = []
    open_calls_a: list[str] = []

    def _lstat_a(target: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            lstat_calls_a.append(s)
            if s == ext_file:
                raise _WinOSError(87, "invalid param on lstat")
            return cloud_file_st
        return real_lstat(target, *a, **kw)

    def _open_a(target: Any, flags: int, *a: Any, **kw: Any) -> int:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            open_calls_a.append(s)
            if s == ext_file:
                raise _WinOSError(87, "invalid param on open")
            return real_open(str(backing), flags)
        return real_open(target, flags, *a, **kw)

    monkeypatch.setattr(os, "lstat", _lstat_a)
    monkeypatch.setattr(os, "open", _open_a)

    fh_a, st_a = compare_folder._open_regular_file(plain_file, follow_symlinks=False)
    with fh_a:
        assert fh_a.read() == payload
    assert stat.S_ISREG(st_a.st_mode)
    assert lstat_calls_a == [ext_file, plain_file]
    assert plain_file in open_calls_a

    # Subcase B: os.lstat succeeds on extended prefix, os.open fails on extended prefix and retries stripped
    lstat_calls_b: list[str] = []
    open_calls_b: list[str] = []

    def _lstat_b(target: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            lstat_calls_b.append(s)
            return cloud_file_st
        return real_lstat(target, *a, **kw)

    def _open_b(target: Any, flags: int, *a: Any, **kw: Any) -> int:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            open_calls_b.append(s)
            if s == ext_file:
                raise _WinOSError(87, "invalid param on open")
            return real_open(str(backing), flags)
        return real_open(target, flags, *a, **kw)

    monkeypatch.setattr(os, "lstat", _lstat_b)
    monkeypatch.setattr(os, "open", _open_b)

    fh_b, st_b = compare_folder._open_regular_file(plain_file, follow_symlinks=False)
    with fh_b:
        assert fh_b.read() == payload
    assert stat.S_ISREG(st_b.st_mode)
    assert lstat_calls_b == [ext_file]
    assert open_calls_b == [ext_file, plain_file]

    # Subcase C: denied winerror on lstat does NOT retry and never calls os.open
    lstat_calls_c: list[str] = []
    open_calls_c: list[str] = []

    def _lstat_denied(target: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            lstat_calls_c.append(s)
            raise _WinOSError(1314, "privilege not held")
        return real_lstat(target, *a, **kw)

    def _open_spy(target: Any, flags: int, *a: Any, **kw: Any) -> int:
        open_calls_c.append(os.fspath(target))
        raise AssertionError("os.open must not run after denied lstat")

    monkeypatch.setattr(os, "lstat", _lstat_denied)
    monkeypatch.setattr(os, "open", _open_spy)

    with pytest.raises(OSError):
        compare_folder._open_regular_file(plain_file, follow_symlinks=False)
    assert lstat_calls_c == [ext_file]
    assert open_calls_c == []

    # Subcase D: denied winerror on os.open does NOT retry
    open_calls_d: list[str] = []
    monkeypatch.setattr(os, "lstat", _lstat_b)

    def _open_denied(target: Any, flags: int, *a: Any, **kw: Any) -> int:
        s = os.fspath(target)
        if s in (ext_file, plain_file):
            open_calls_d.append(s)
            raise _WinOSError(5, "access denied")
        return real_open(target, flags, *a, **kw)

    monkeypatch.setattr(os, "open", _open_denied)
    with pytest.raises(OSError):
        compare_folder._open_regular_file(plain_file, follow_symlinks=False)
    assert open_calls_d == [ext_file]


def test_r_cld_009_junction_recorded_as_link_not_descended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: NTFS junctions are recorded as links, never descended, and rejected by _open_regular_file."""
    from folio import compare_folder

    left = tmp_path / "left"
    right = tmp_path / "right"
    (left / "junc_tag" / "secret.txt").parent.mkdir(parents=True)
    (left / "junc_tag" / "secret.txt").write_bytes(b"must-not-descend")
    (left / "junc_method" / "secret2.txt").parent.mkdir(parents=True)
    (left / "junc_method" / "secret2.txt").write_bytes(b"must-not-descend-2")
    right.mkdir()

    junc_tag_norm = os.path.normpath(str(left / "junc_tag"))
    junc_method_norm = os.path.normpath(str(left / "junc_method"))
    overrides = {
        junc_tag_norm: {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            "st_reparse_tag": _IO_REPARSE_TAG_MOUNT_POINT,
        },
        junc_method_norm: {
            "is_junction": True,
        },
    }

    real_scandir = os.scandir
    scanned_paths: list[str] = []

    def _spy_scandir(target: Any) -> _TrackedScandir:
        norm_t = os.path.normpath(_strip_win_prefix(os.fspath(target)))
        scanned_paths.append(norm_t)
        with real_scandir(target) as it:
            wrapped = [_CloudAnnotatingEntry(de, overrides) for de in it]
        return _TrackedScandir(wrapped)

    monkeypatch.setattr(os, "scandir", _spy_scandir)

    opts = compare_folder.FolderCompareOptions(follow_symlinks=False, max_workers=1)
    result = compare_folder.compare_folders(left, right, options=opts, is_remote_fn=lambda _: False)

    assert result.error is None
    by_rel = {r.rel_path: r for r in result.rows}
    assert by_rel["junc_tag"].status == "link"
    assert by_rel["junc_tag"].is_link is True
    assert by_rel["junc_method"].status == "link"
    assert by_rel["junc_method"].is_link is True
    assert "junc_tag/secret.txt" not in by_rel
    assert "junc_method/secret2.txt" not in by_rel
    assert junc_tag_norm not in scanned_paths
    assert junc_method_norm not in scanned_paths

    # _open_regular_file rejects junction-tagged entry with 0 os.open calls
    junc_file = tmp_path / "junc_file"
    junc_file.write_bytes(b"x")
    junc_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT,
        tag=_IO_REPARSE_TAG_MOUNT_POINT,
    )
    real_lstat = os.lstat
    open_calls: list[str] = []
    _patch_native_mapping(monkeypatch, compare_folder, lambda p, **kw: str(p))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: junc_st if os.fspath(p) == str(junc_file) else real_lstat(p, *a, **kw),
    )
    monkeypatch.setattr(os, "open", lambda p, *a, **kw: open_calls.append(os.fspath(p)))

    with pytest.raises(OSError):
        compare_folder._open_regular_file(str(junc_file), follow_symlinks=False)
    assert open_calls == []


def test_r_cld_009_symlink_recorded_as_link_not_descended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: Real symlinks and symlinks carrying cloud tags are recorded as links and blocked."""
    from folio import compare_folder

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_bytes(b"outside-secret")

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    os.symlink(outside, left / "sym_dir")
    os.symlink(outside / "secret.txt", left / "sym_file")

    opts = compare_folder.FolderCompareOptions(follow_symlinks=False, max_workers=1)
    result = compare_folder.compare_folders(left, right, options=opts, is_remote_fn=lambda _: False)

    assert result.error is None
    by_rel = {r.rel_path: r for r in result.rows}
    assert by_rel["sym_dir"].status == "link"
    assert by_rel["sym_dir"].is_link is True
    assert by_rel["sym_file"].status == "link"
    assert by_rel["sym_file"].is_link is True
    assert "sym_dir/secret.txt" not in by_rel

    # _open_regular_file rejects symlink mode even when paired with a valid cloud reparse tag
    sym_cloud_st = _make_stat(
        mode=stat.S_IFLNK | 0o777,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0x9000601A,
    )
    dummy = tmp_path / "sym_cloud"
    dummy.write_bytes(b"y")
    real_lstat = os.lstat
    open_calls: list[str] = []
    _patch_native_mapping(monkeypatch, compare_folder, lambda p, **kw: str(p))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: sym_cloud_st if os.fspath(p) == str(dummy) else real_lstat(p, *a, **kw),
    )
    monkeypatch.setattr(os, "open", lambda p, *a, **kw: open_calls.append(os.fspath(p)))

    with pytest.raises(OSError):
        compare_folder._open_regular_file(str(dummy), follow_symlinks=False)
    assert open_calls == []


def test_r_cld_009_untagged_reparse_recorded_as_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CLD-009: Untagged reparse points and AppExecLink entries stay recorded as links and blocked."""
    from folio import compare_folder

    left = tmp_path / "left"
    right = tmp_path / "right"
    (left / "untagged_dir").mkdir(parents=True)
    (left / "untagged_dir" / "inside.txt").write_bytes(b"do-not-read")
    (left / "untagged_file.bin").write_bytes(b"raw")
    (left / "appexec_dir").mkdir(parents=True)
    (left / "appexec_dir" / "inside2.txt").write_bytes(b"do-not-read-2")
    right.mkdir()

    untagged_dir_norm = os.path.normpath(str(left / "untagged_dir"))
    untagged_file_norm = os.path.normpath(str(left / "untagged_file.bin"))
    appexec_dir_norm = os.path.normpath(str(left / "appexec_dir"))

    overrides = {
        untagged_dir_norm: {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            "st_reparse_tag": 0,
        },
        untagged_file_norm: {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT,
            "st_reparse_tag": 0,
        },
        appexec_dir_norm: {
            "st_file_attributes": _FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY,
            "st_reparse_tag": _IO_REPARSE_TAG_APPEXECLINK,
        },
    }

    real_scandir = os.scandir
    scanned_paths: list[str] = []

    def _spy_scandir(target: Any) -> _TrackedScandir:
        norm_t = os.path.normpath(_strip_win_prefix(os.fspath(target)))
        scanned_paths.append(norm_t)
        with real_scandir(target) as it:
            wrapped = [_CloudAnnotatingEntry(de, overrides) for de in it]
        return _TrackedScandir(wrapped)

    monkeypatch.setattr(os, "scandir", _spy_scandir)

    opts = compare_folder.FolderCompareOptions(follow_symlinks=False, max_workers=1)
    result = compare_folder.compare_folders(left, right, options=opts, is_remote_fn=lambda _: False)

    assert result.error is None
    by_rel = {r.rel_path: r for r in result.rows}
    assert by_rel["untagged_dir"].status == "link"
    assert by_rel["untagged_dir"].is_link is True
    assert by_rel["untagged_file.bin"].status == "link"
    assert by_rel["untagged_file.bin"].is_link is True
    assert by_rel["appexec_dir"].status == "link"
    assert by_rel["appexec_dir"].is_link is True
    assert "untagged_dir/inside.txt" not in by_rel
    assert "appexec_dir/inside2.txt" not in by_rel
    assert untagged_dir_norm not in scanned_paths
    assert appexec_dir_norm not in scanned_paths

    # _open_regular_file rejects untagged 0x0400 file with 0 os.open calls
    untagged_st = _make_stat(
        mode=stat.S_IFREG | 0o644,
        attrs=_FILE_ATTRIBUTE_REPARSE_POINT,
        tag=0,
    )
    real_lstat = os.lstat
    open_calls: list[str] = []
    _patch_native_mapping(monkeypatch, compare_folder, lambda p, **kw: str(p))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: untagged_st
        if os.fspath(p) == str(left / "untagged_file.bin")
        else real_lstat(p, *a, **kw),
    )
    monkeypatch.setattr(os, "open", lambda p, *a, **kw: open_calls.append(os.fspath(p)))

    with pytest.raises(OSError):
        compare_folder._open_regular_file(str(left / "untagged_file.bin"), follow_symlinks=False)
    assert open_calls == []
