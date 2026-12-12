"""Independent core test suite for inc-1 (fs_safe and explorer hardening).

Covers R-NET-001..R-NET-008, R-NET-010, and R-EXP-001..R-EXP-004.
Imports of folio.fs_safe and new folio.explorer symbols are kept inside test
bodies so pytest collection succeeds on base and existing explorer behaviours
can be demonstrated RED directly.
"""
from __future__ import annotations

import errno
import importlib
import os
import stat
import threading
from pathlib import Path
from typing import Any

import pytest


class _WinOSError(OSError):
    """OSError carrying an explicit Windows winerror attribute on any OS."""

    def __init__(self, winerror: int, message: str = "Windows error") -> None:
        super().__init__(0, message)
        self.winerror = winerror


class _TrackedScandir:
    """Fake scandir iterator tracking handle close via context manager or close()."""

    def __init__(
        self,
        entries: list[Any] | None = None,
        *,
        next_error: Exception | None = None,
    ) -> None:
        self._entries = list(entries or [])
        self._idx = 0
        self._next_error = next_error
        self.closed = False
        self.next_called = False

    def __enter__(self) -> _TrackedScandir:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    def __iter__(self) -> _TrackedScandir:
        return self

    def __next__(self) -> Any:
        self.next_called = True
        if self._next_error is not None:
            raise self._next_error
        if self._idx >= len(self._entries):
            raise StopIteration
        item = self._entries[self._idx]
        self._idx += 1
        return item

    def close(self) -> None:
        self.closed = True


class _PrefixedEntry:
    """DirEntry proxy whose .path carries a Windows extended-length prefix."""

    def __init__(self, real_entry: os.DirEntry[str], prefix: str) -> None:
        self._real = real_entry
        self.name = real_entry.name
        self.path = prefix + real_entry.path

    def __fspath__(self) -> str:
        return self.path

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._real.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return self._real.is_file(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._real.is_symlink()

    def is_junction(self) -> bool:
        if hasattr(self._real, "is_junction"):
            return self._real.is_junction()
        return False

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return self._real.stat(follow_symlinks=follow_symlinks)

    def inode(self) -> int:
        return self._real.inode()


class _PrefixedScandir:
    """Wraps os.scandir iterator to yield _PrefixedEntry items."""

    def __init__(self, real_it: Any, prefix: str) -> None:
        self._real_it = real_it
        self._prefix = prefix

    def __enter__(self) -> _PrefixedScandir:
        self._real_it.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return self._real_it.__exit__(exc_type, exc, tb)

    def __iter__(self) -> _PrefixedScandir:
        return self

    def __next__(self) -> _PrefixedEntry:
        return _PrefixedEntry(next(self._real_it), self._prefix)

    def close(self) -> None:
        self._real_it.close()


class _JunctionEntry:
    """Synthetic Windows NTFS junction entry (is_symlink=False, is_junction=True, is_dir=True)."""

    def __init__(self, name: str, path: str, stat_target: Path) -> None:
        self.name = name
        self.path = path
        self._stat_target = stat_target

    def __fspath__(self) -> str:
        return self.path

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return True

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return False

    def is_symlink(self) -> bool:
        return False

    def is_junction(self) -> bool:
        return True

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return os.lstat(self._stat_target)

    def inode(self) -> int:
        return os.lstat(self._stat_target).st_ino


def _patch_stat_for_target(
    monkeypatch: pytest.MonkeyPatch,
    match_substr: str,
    exc: Exception,
    *,
    include_lstat: bool = False,
) -> None:
    """Raise exc from os.stat (and optionally os.lstat) only for paths matching match_substr."""
    real_stat = os.stat
    real_lstat = os.lstat

    def _stat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if isinstance(p, (str, os.PathLike)) and match_substr in str(os.fspath(p)):
            raise exc
        return real_stat(p, *args, **kwargs)

    monkeypatch.setattr(os, "stat", _stat)
    if include_lstat:
        def _lstat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
            if isinstance(p, (str, os.PathLike)) and match_substr in str(os.fspath(p)):
                raise exc
            return real_lstat(p, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _lstat)


def _patch_native_scan_env(
    monkeypatch: pytest.MonkeyPatch,
    base_dir: Path,
    prefix: str = "\\\\?\\",
) -> list[str]:
    """Simulate Windows extended-length scanning on POSIX while recording scan targets."""
    import folio.explorer as explorer

    base_str = str(base_dir)
    seen_scans: list[str] = []
    real_scandir = os.scandir
    real_stat = os.stat
    real_lstat = os.lstat

    def _fake_to_native(path: str | Path, *, is_windows: bool | None = None) -> str:
        raw = str(path)
        if not raw or not raw.strip() or "\x00" in raw:
            return ""
        if raw.startswith(prefix):
            return raw
        if raw.startswith(base_str):
            return prefix + raw
        return raw

    def _strip(p: Any) -> Any:
        if isinstance(p, (str, os.PathLike)):
            s = os.fspath(p)
            if isinstance(s, str) and s.startswith(prefix):
                return s[len(prefix):]
        return p

    def _fake_stat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        return real_stat(_strip(p), *args, **kwargs)

    def _fake_lstat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        return real_lstat(_strip(p), *args, **kwargs)

    def _fake_scandir(p: Any = ".") -> _PrefixedScandir:
        raw = os.fspath(p)
        seen_scans.append(str(raw))
        real_p = _strip(raw)
        return _PrefixedScandir(real_scandir(real_p), prefix)

    try:
        fs_safe = importlib.import_module("folio.fs_safe")
        if hasattr(fs_safe, "to_native_path"):
            monkeypatch.setattr(fs_safe, "to_native_path", _fake_to_native)
    except ImportError:
        pass

    if hasattr(explorer, "to_native_path"):
        monkeypatch.setattr(explorer, "to_native_path", _fake_to_native)

    monkeypatch.setattr(os, "stat", _fake_stat)
    monkeypatch.setattr(os, "lstat", _fake_lstat)
    monkeypatch.setattr(os, "scandir", _fake_scandir)
    return seen_scans


def _is_non_root() -> bool:
    return os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0


# ---------------------------------------------------------------------------
# R-NET-001: Safe directory check (safe_is_dir)
# ---------------------------------------------------------------------------


def test_r_net_001_empty_and_whitespace_return_false_with_real_dir_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import is_valid_path_input, safe_is_dir

    monkeypatch.chdir(tmp_path)
    real_dir = tmp_path / "real_folder"
    real_dir.mkdir()
    spaced_dir = tmp_path / " spaced dir "
    spaced_dir.mkdir()
    regular_file = tmp_path / "sample.txt"
    regular_file.write_text("data", encoding="utf-8")

    # T-3: empty and whitespace must return False even when cwd is a real dir
    assert safe_is_dir("") is False
    assert safe_is_dir("   ") is False
    assert safe_is_dir("\t\n ") is False
    assert is_valid_path_input("") is False
    assert is_valid_path_input("   ") is False

    # Non-vacuous positive and file controls (including valid spaced dir name)
    assert safe_is_dir(real_dir) is True
    assert safe_is_dir(str(real_dir)) is True
    assert safe_is_dir(spaced_dir) is True
    assert safe_is_dir(regular_file) is False
    assert safe_is_dir(tmp_path / "missing_dir") is False


def test_r_net_001_nul_character_returns_false(tmp_path: Path) -> None:
    from folio.fs_safe import is_valid_path_input, safe_is_dir

    # T-4: embedded NUL returns False without raising ValueError
    assert is_valid_path_input("bad\x00path") is False
    assert safe_is_dir("bad\x00path") is False
    assert safe_is_dir(f"{tmp_path}\x00") is False


def test_r_net_001_permission_error_returns_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_is_dir

    # Real kernel EACCES when non-root
    if _is_non_root():
        locked = tmp_path / "locked_parent"
        child = locked / "inner_dir"
        child.mkdir(parents=True)
        os.chmod(locked, 0o000)
        try:
            assert safe_is_dir(child) is False
        finally:
            os.chmod(locked, 0o700)

    # Fault-injected PermissionError (directly kills negative control mutant)
    _patch_stat_for_target(
        monkeypatch, str(tmp_path), PermissionError(errno.EACCES, "Access denied")
    )
    assert safe_is_dir(tmp_path) is False


def test_r_net_001_os_error_returns_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_is_dir

    _patch_stat_for_target(
        monkeypatch, str(tmp_path), OSError(errno.EIO, "Disconnected network share")
    )
    assert safe_is_dir(tmp_path) is False


def test_r_net_001_runtime_and_value_error_return_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_is_dir

    # Symlink loop
    a = tmp_path / "loop_a"
    b = tmp_path / "loop_b"
    os.symlink(b, a)
    os.symlink(a, b)
    assert safe_is_dir(a) is False

    # Non-existent user tilde expansion (raises RuntimeError in Path.expanduser)
    assert safe_is_dir("~nonexistent_user_folio_99999") is False

    # Fault-injected RuntimeError and ValueError
    with monkeypatch.context() as mp:
        _patch_stat_for_target(mp, str(tmp_path), RuntimeError("home resolution failed"))
        assert safe_is_dir(tmp_path) is False

    with monkeypatch.context() as mp:
        _patch_stat_for_target(mp, str(tmp_path), ValueError("invalid path value"))
        assert safe_is_dir(tmp_path) is False


# ---------------------------------------------------------------------------
# R-NET-002: Safe existence check (safe_exists)
# ---------------------------------------------------------------------------


def test_r_net_002_empty_and_whitespace_return_false_with_real_path_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_exists

    monkeypatch.chdir(tmp_path)
    real_dir = tmp_path / "dir_a"
    real_dir.mkdir()
    real_file = tmp_path / "file_a.txt"
    real_file.write_text("ok", encoding="utf-8")

    # T-5: empty and whitespace return False
    assert safe_exists("") is False
    assert safe_exists("   ") is False
    assert safe_exists("\t\n") is False

    # Non-vacuous positive and missing controls
    assert safe_exists(real_dir) is True
    assert safe_exists(real_file) is True
    assert safe_exists(tmp_path / "does_not_exist") is False


def test_r_net_002_nul_character_returns_false(tmp_path: Path) -> None:
    from folio.fs_safe import safe_exists

    assert safe_exists("bad\x00path") is False
    assert safe_exists(f"{tmp_path}\x00file") is False


def test_r_net_002_permission_error_returns_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_exists

    if _is_non_root():
        locked = tmp_path / "locked_parent"
        child = locked / "secret.txt"
        locked.mkdir()
        child.write_text("secret", encoding="utf-8")
        os.chmod(locked, 0o000)
        try:
            assert safe_exists(child) is False
        finally:
            os.chmod(locked, 0o700)

    # T-6: path raising PermissionError returns False
    _patch_stat_for_target(
        monkeypatch, "denied/share", PermissionError(errno.EACCES, "denied/share")
    )
    assert safe_exists("denied/share") is False


def test_r_net_002_os_error_returns_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_exists

    # Directly kills negative control mutant letting OSError propagate
    _patch_stat_for_target(
        monkeypatch, str(tmp_path), OSError(errno.EIO, "Share unreachable")
    )
    assert safe_exists(tmp_path) is False


def test_r_net_002_runtime_and_value_error_return_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_exists

    assert safe_exists("~nonexistent_user_folio_99999") is False

    with monkeypatch.context() as mp:
        _patch_stat_for_target(mp, str(tmp_path), RuntimeError("runtime failure"))
        assert safe_exists(tmp_path) is False

    with monkeypatch.context() as mp:
        _patch_stat_for_target(mp, str(tmp_path), ValueError("value failure"))
        assert safe_exists(tmp_path) is False


# ---------------------------------------------------------------------------
# R-NET-003: Safe path resolution (safe_resolve)
# ---------------------------------------------------------------------------


def test_r_net_003_symlink_loop_runtime_error_returns_fallback(tmp_path: Path) -> None:
    from folio.fs_safe import safe_resolve

    # Positive control: normal path with parent segment resolves cleanly
    sub = tmp_path / "sub"
    sub.mkdir()
    assert safe_resolve(str(sub / ".." / "sub")) == str(sub.resolve())

    # Real symlink loop triggers genuine RuntimeError in Path.resolve()
    # Directly kills negative control mutant that re-raises symlink-loop RuntimeError
    a = tmp_path / "sym_a"
    b = tmp_path / "sym_b"
    os.symlink(b, a)
    os.symlink(a, b)

    resolved = safe_resolve(a)
    assert resolved == os.path.abspath(str(a))
    assert os.path.isabs(resolved)


def test_r_net_003_permission_os_and_nonexistent_user_return_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_resolve

    # Non-existent user tilde expansion never raises
    tilde_res = safe_resolve("~nonexistent_user_folio_99999")
    assert isinstance(tilde_res, str)
    assert tilde_res == "" or os.path.isabs(tilde_res)

    target = str(tmp_path / "restricted" / ".." / "restricted")
    expected_abs = os.path.abspath(target)
    real_resolve = Path.resolve

    # T-8: RuntimeError, PermissionError, and OSError from resolve() fall back cleanly
    for exc in (
        RuntimeError("symlink loop"),
        PermissionError(errno.EACCES, "denied"),
        OSError(errno.EIO, "share offline"),
    ):
        def _boom(self: Path, _exc: Exception = exc, **kwargs: Any) -> Path:
            if str(tmp_path) in str(self):
                raise _exc
            return real_resolve(self, **kwargs)

        with monkeypatch.context() as mp:
            mp.setattr(Path, "resolve", _boom)
            result = safe_resolve(target)
            assert result == expected_abs
            assert ".." not in Path(result).parts


def test_r_net_003_value_error_and_abspath_failure_never_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_resolve

    target = str(tmp_path / "value_case")
    expected_abs = os.path.abspath(target)
    real_resolve = Path.resolve
    real_abspath = os.path.abspath

    def _raise_val(self: Path, **kwargs: Any) -> Path:
        if str(tmp_path) in str(self):
            raise ValueError("bad path")
        return real_resolve(self, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "resolve", _raise_val)
        assert safe_resolve(target) == expected_abs

        # Secondary failure inside os.path.abspath still never raises
        def _raise_abspath(p: Any) -> str:
            if isinstance(p, (str, os.PathLike)) and str(tmp_path) in str(os.fspath(p)):
                raise OSError(errno.ENOENT, "cwd deleted")
            return real_abspath(p)

        mp.setattr(os.path, "abspath", _raise_abspath)
        fallback = safe_resolve(target)
        assert fallback in (target, "")


# ---------------------------------------------------------------------------
# R-NET-004: Safe hostile path rejection on resolution (safe_resolve)
# ---------------------------------------------------------------------------


def test_r_net_004_empty_string_returns_empty_not_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_resolve

    monkeypatch.chdir(tmp_path)
    res = safe_resolve("")
    # Directly kills negative control mutant that resolves "" to cwd
    assert res == ""
    assert res != os.getcwd()


def test_r_net_004_whitespace_only_returns_empty_and_preserves_valid_spaced_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_resolve

    monkeypatch.chdir(tmp_path)
    # T-7: whitespace-only inputs return ""
    assert safe_resolve("   ") == ""
    assert safe_resolve("\t\n  ") == ""

    # Valid POSIX directory with leading/trailing spaces is NOT stripped or rejected
    spaced = tmp_path / " spaced_name "
    spaced.mkdir()
    assert safe_resolve(str(spaced)) == str(spaced.resolve())


def test_r_net_004_nul_character_returns_empty(tmp_path: Path) -> None:
    from folio.fs_safe import safe_resolve

    assert safe_resolve("\x00") == ""
    assert safe_resolve("foo\x00bar") == ""
    assert safe_resolve(f"{tmp_path}\x00extra") == ""


# ---------------------------------------------------------------------------
# R-NET-005: Safe metadata stat (safe_stat)
# ---------------------------------------------------------------------------


def test_r_net_005_empty_and_whitespace_return_none_with_real_stat_and_symlink_control(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_stat

    monkeypatch.chdir(tmp_path)
    # T-9: empty and whitespace return None
    assert safe_stat("") is None
    assert safe_stat("   ") is None
    assert safe_stat("\t\n") is None

    # Positive controls: real file and symlink follow_symlinks=False vs True
    payload = b"folio-stat-payload"
    target = tmp_path / "data.bin"
    target.write_bytes(payload)
    link = tmp_path / "data_link"
    link.symlink_to(target)

    st_file = safe_stat(target)
    assert isinstance(st_file, os.stat_result)
    assert st_file.st_size == len(payload)

    st_link_nofollow = safe_stat(link, follow_symlinks=False)
    assert st_link_nofollow is not None
    assert stat.S_ISLNK(st_link_nofollow.st_mode)

    st_link_follow = safe_stat(link, follow_symlinks=True)
    assert st_link_follow is not None
    assert stat.S_ISREG(st_link_follow.st_mode)
    assert st_link_follow.st_size == len(payload)


def test_r_net_005_nul_character_returns_none(tmp_path: Path) -> None:
    from folio.fs_safe import safe_stat

    assert safe_stat("bad\x00file") is None
    assert safe_stat(f"{tmp_path}\x00x", follow_symlinks=True) is None


def test_r_net_005_permission_error_returns_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_stat

    if _is_non_root():
        locked = tmp_path / "locked_parent"
        child = locked / "secret.bin"
        locked.mkdir()
        child.write_bytes(b"123")
        os.chmod(locked, 0o000)
        try:
            assert safe_stat(child) is None
            assert safe_stat(child, follow_symlinks=True) is None
        finally:
            os.chmod(locked, 0o700)

    _patch_stat_for_target(
        monkeypatch,
        str(tmp_path),
        PermissionError(errno.EACCES, "denied"),
        include_lstat=True,
    )
    assert safe_stat(tmp_path) is None
    assert safe_stat(tmp_path, follow_symlinks=True) is None


def test_r_net_005_os_error_and_missing_return_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_stat

    # Missing file and broken symlink (follow_symlinks=True -> None, False -> symlink stat)
    assert safe_stat(tmp_path / "missing") is None
    broken = tmp_path / "broken_link"
    broken.symlink_to(tmp_path / "nowhere")
    assert safe_stat(broken, follow_symlinks=False) is not None
    assert safe_stat(broken, follow_symlinks=True) is None

    # T-10: OSError from stat/lstat returns None (kills negative control mutant)
    _patch_stat_for_target(
        monkeypatch,
        "Z:/offline",
        OSError(errno.EIO, "Z:/offline"),
        include_lstat=True,
    )
    assert safe_stat("Z:/offline") is None
    assert safe_stat("Z:/offline", follow_symlinks=True) is None


def test_r_net_005_runtime_and_value_error_return_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import safe_stat

    assert safe_stat("~nonexistent_user_folio_99999") is None

    with monkeypatch.context() as mp:
        _patch_stat_for_target(
            mp, str(tmp_path), RuntimeError("runtime stat failure"), include_lstat=True
        )
        assert safe_stat(tmp_path) is None

    with monkeypatch.context() as mp:
        _patch_stat_for_target(
            mp, str(tmp_path), ValueError("value stat failure"), include_lstat=True
        )
        assert safe_stat(tmp_path, follow_symlinks=True) is None


# ---------------------------------------------------------------------------
# R-NET-006: Remote network path classification (is_network_path)
# ---------------------------------------------------------------------------


def test_r_net_006_unc_paths_classified_as_remote() -> None:
    from folio.fs_safe import is_network_path

    # T-11: UNC paths in backslash, forward-slash, and extended UNC forms
    assert is_network_path(r"\\server\share\proj") is True
    assert is_network_path("//server/share/proj") is True
    assert is_network_path(r"\\?\UNC\server\share\proj") is True
    assert is_network_path(r"\\?\unc\server\share") is True


def test_r_net_006_windows_remote_drive_classified_as_remote_and_handles_probe_errors() -> None:
    from folio.fs_safe import DRIVE_REMOTE, is_network_path

    queried: list[str] = []

    def _drive_type(root: str) -> int:
        queried.append(root)
        return DRIVE_REMOTE if root.upper().startswith("Z:") else 3

    # T-14: Windows remote drive paths (backslash, forward slash, extended prefix)
    assert is_network_path(r"Z:\Work", platform_name="nt", drive_type_fn=_drive_type) is True
    assert is_network_path("z:/work/sub", platform_name="nt", drive_type_fn=_drive_type) is True
    assert is_network_path(r"\\?\Z:\Work", platform_name="nt", drive_type_fn=_drive_type) is True
    assert queried == ["Z:\\", "Z:\\", "Z:\\"]

    # Raising drive_type_fn must be caught and return False
    def _boom(_root: str) -> int:
        raise OSError("GetDriveTypeW failed")

    assert is_network_path(r"Z:\Work", platform_name="nt", drive_type_fn=_boom) is False


def test_r_net_006_local_windows_drive_and_posix_drive_string_classified_non_remote() -> None:
    from folio.fs_safe import DRIVE_REMOTE, is_network_path

    called: list[str] = []

    def _local_drive(root: str) -> int:
        called.append(root)
        return 3  # DRIVE_FIXED

    assert is_network_path(r"C:\Users\dev", platform_name="nt", drive_type_fn=_local_drive) is False
    assert called == ["C:\\"]

    # On POSIX, drive-letter-looking paths do not trigger Windows remote classification
    def _always_remote(_root: str) -> int:
        return DRIVE_REMOTE

    assert is_network_path("Z:/Work", platform_name="posix", drive_type_fn=_always_remote) is False


def test_r_net_006_local_extended_device_paths_classified_non_remote() -> None:
    from folio.fs_safe import is_network_path

    # T-12: Directly kills negative control mutant classifying \\?\C:\... or \\.\... as UNC/remote
    assert is_network_path(r"\\?\C:\Users\dev", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    assert is_network_path(r"\\.\C:\Users\dev", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    assert is_network_path(r"\\.\PhysicalDrive0", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    # F-12: Forward-slash extended/device prefixes and empty UNC body must not classify as remote
    assert is_network_path("//?/C:/Users/dev", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    assert is_network_path("//./C:/Users/dev", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    assert is_network_path("//./PhysicalDrive0", platform_name="nt", drive_type_fn=lambda _r: 3) is False
    assert is_network_path("//?/UNC/server/share", platform_name="nt") is True
    assert is_network_path(r"\\?\UNC\\", platform_name="nt") is False
    assert is_network_path("//?/UNC/", platform_name="nt") is False


def test_r_net_006_posix_and_triple_slash_paths_classified_non_remote() -> None:
    from folio.fs_safe import is_network_path

    # T-13: Directly kills negative control mutant classifying ///tmp/local as remote
    assert is_network_path("/tmp/local", platform_name="posix") is False
    assert is_network_path("///tmp/local", platform_name="posix") is False
    assert is_network_path("///", platform_name="posix") is False
    assert is_network_path("//", platform_name="posix") is False
    assert is_network_path(r"\\", platform_name="nt") is False


def test_r_net_006_invalid_hostile_paths_classified_non_remote() -> None:
    from folio.fs_safe import is_network_path

    assert is_network_path("") is False
    assert is_network_path("   ") is False
    assert is_network_path("\\\\server\\share\x00bad") is False


# ---------------------------------------------------------------------------
# R-NET-007: Directory accessibility probe (probe_dir_access)
# ---------------------------------------------------------------------------


def test_r_net_007_readable_dir_returns_ok_and_closes_scan_handle(tmp_path: Path) -> None:
    from folio.fs_safe import probe_dir_access

    # Real readable directory
    assert probe_dir_access(tmp_path) == "ok"

    # T-15: instrumented scan iterator must be closed promptly
    handle = _TrackedScandir()
    seen: list[str] = []

    def _scandir(p: str) -> _TrackedScandir:
        seen.append(p)
        return handle

    assert probe_dir_access(tmp_path, scandir_fn=_scandir) == "ok"
    assert len(seen) == 1
    assert handle.closed is True


def test_r_net_007_permission_errno_and_smb_winerrors_return_denied(tmp_path: Path) -> None:
    from folio.fs_safe import _DENIED_WINERRORS, probe_dir_access

    # Real kernel EACCES on chmod 0o000 directory when non-root
    if _is_non_root():
        locked = tmp_path / "locked_dir"
        locked.mkdir()
        os.chmod(locked, 0o000)
        try:
            assert probe_dir_access(locked) == "denied"
        finally:
            os.chmod(locked, 0o700)

    # T-16: PermissionError, EACCES, EPERM -> "denied" (directly kills negative control)
    for exc in (
        PermissionError(errno.EACCES, "Access denied"),
        OSError(errno.EACCES, "EACCES"),
        OSError(errno.EPERM, "EPERM"),
    ):
        def _raise_exc(_p: str, _exc: Exception = exc) -> Any:
            raise _exc

        assert probe_dir_access(tmp_path, scandir_fn=_raise_exc) == "denied"

    # Windows SMB access-denied winerror codes {5, 65, 1314, 1326} -> "denied"
    assert {5, 65, 1314, 1326}.issubset(set(_DENIED_WINERRORS))
    for code in (5, 65, 1314, 1326):
        def _raise_win(_p: str, _code: int = code) -> Any:
            raise _WinOSError(_code, f"WinError {_code}")

        assert probe_dir_access(tmp_path, scandir_fn=_raise_win) == "denied"


def test_r_net_007_missing_invalid_and_unreachable_return_offline(tmp_path: Path) -> None:
    from folio.fs_safe import probe_dir_access

    # T-17: missing, empty, whitespace, NUL -> "offline"
    assert probe_dir_access(tmp_path / "missing_folder") == "offline"
    assert probe_dir_access("") == "offline"
    assert probe_dir_access("   ") == "offline"
    assert probe_dir_access("bad\x00dir") == "offline"

    # Non-denied errors (including WinError 53 ERROR_BAD_NETPATH) -> "offline"
    for exc in (
        FileNotFoundError(errno.ENOENT, "not found"),
        NotADirectoryError(errno.ENOTDIR, "not a dir"),
        OSError(errno.EIO, "i/o error"),
        _WinOSError(53, "network path not found"),
        RuntimeError("runtime error"),
        ValueError("value error"),
    ):
        def _raise_exc(_p: str, _exc: Exception = exc) -> Any:
            raise _exc

        assert probe_dir_access(tmp_path, scandir_fn=_raise_exc) == "offline"


def test_r_net_007_scan_handle_closed_even_when_iteration_fails(tmp_path: Path) -> None:
    from folio.fs_safe import probe_dir_access

    # Context-manager __enter__ failure must still classify as offline and close handle
    class _EnterBoom:
        def __init__(self) -> None:
            self.closed = False

        def __enter__(self):
            raise OSError(errno.EIO, "stale SMB handle on enter")

        def __exit__(self, *args: object) -> bool:
            self.closed = True
            return False

        def close(self) -> None:
            self.closed = True

    class _CloseOnly:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    boom = _EnterBoom()
    assert probe_dir_access(tmp_path, scandir_fn=lambda _p: boom) == "offline"
    assert boom.closed is True

    close_only = _CloseOnly()
    assert probe_dir_access(tmp_path, scandir_fn=lambda _p: close_only) == "ok"
    assert close_only.closed is True


# ---------------------------------------------------------------------------
# R-NET-008: Cached path health lookup (PathHealthCache)
# ---------------------------------------------------------------------------


def test_r_net_008_ttl_cache_hit_expiry_and_invalidation(tmp_path: Path) -> None:
    from folio.fs_safe import PathHealthCache

    now = [100.0]
    cache = PathHealthCache(ttl_seconds=30.0, clock=lambda: now[0])
    target = str(tmp_path / "share_folder")
    other = str(tmp_path / "other_folder")
    responses = iter(["ok", "denied", "offline"])
    calls: list[str] = []

    def _probe(p: str) -> str:
        calls.append(p)
        return next(responses)

    # T-18: first call probes; second call within 30s returns cached value without re-probing
    assert cache.get_or_probe(target, probe_fn=_probe) == "ok"
    assert len(calls) == 1

    now[0] = 129.9
    assert cache.get(target) == "ok"
    assert cache.get_or_probe(target, probe_fn=_probe) == "ok"
    assert len(calls) == 1

    # Past TTL window: cache misses and re-probes
    now[0] = 130.1
    assert cache.get(target) is None
    assert cache.get_or_probe(target, probe_fn=_probe) == "denied"
    assert len(calls) == 2

    # Targeted invalidation clears only target, keeping other intact
    cache.set(other, "ok")
    cache.invalidate(target)
    assert cache.get(target) is None
    assert cache.get(other) == "ok"

    # Global invalidation (None) clears all entries
    cache.invalidate(None)
    assert cache.get(other) is None


def test_r_net_008_invalid_paths_do_not_poison_cwd_or_other_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.fs_safe import PathHealthCache

    monkeypatch.chdir(tmp_path)
    cwd = os.getcwd()

    # T-19: fresh cache remains empty when probed/set with hostile paths
    fresh = PathHealthCache(ttl_seconds=30.0)
    fresh_calls: list[str] = []

    def _spy(p: str) -> str:
        fresh_calls.append(p)
        return "ok"

    for bad in ("", "   ", "bad\x00path"):
        assert fresh.get(bad) is None
        assert fresh.get_or_probe(bad, probe_fn=_spy) == "offline"
        fresh.set(bad, "denied")
        assert fresh.get(bad) is None

    assert fresh_calls == []
    assert fresh.get(cwd) is None
    assert len(fresh._entries) == 0

    # Directly kills negative control mutant that maps "" onto norm_key(cwd)
    seeded = PathHealthCache(ttl_seconds=30.0)
    seeded.set(cwd, "ok")
    for bad in ("", "   ", "bad\x00path"):
        assert seeded.get_or_probe(bad, probe_fn=_spy) == "offline"
        seeded.set(bad, "denied")
        seeded.invalidate(bad)
    assert seeded.get(cwd) == "ok"
    assert fresh_calls == []


def test_r_net_008_max_entries_eviction_and_lock_not_held_during_probe_io(
    tmp_path: Path,
) -> None:
    from folio.fs_safe import PathHealthCache

    # Oldest-entry eviction when full with live entries
    now = [10.0]
    cache = PathHealthCache(ttl_seconds=30.0, clock=lambda: now[0], max_entries=3)
    paths = [str(tmp_path / f"dir_{i}") for i in range(4)]
    states = ["ok", "denied", "offline", "ok"]
    for idx, (p, st) in enumerate(zip(paths, states)):
        now[0] = 10.0 + idx
        cache.set(p, st)

    assert cache.get(paths[0]) is None
    assert cache.get(paths[1]) == "denied"
    assert cache.get(paths[2]) == "offline"
    assert cache.get(paths[3]) == "ok"
    assert len(cache._entries) <= 3

    # Expired-first eviction before evicting live entries
    now2 = [0.0]
    c2 = PathHealthCache(ttl_seconds=30.0, clock=lambda: now2[0], max_entries=2)
    c2.set(paths[0], "ok")
    now2[0] = 20.0
    c2.set(paths[1], "denied")
    now2[0] = 35.0  # paths[0] expired (age 35 > 30), paths[1] fresh (age 15 < 30)
    c2.set(paths[2], "offline")
    assert c2.get(paths[0]) is None
    assert c2.get(paths[1]) == "denied"
    assert c2.get(paths[2]) == "offline"

    # Lock-not-held-during-I/O concurrency invariant:
    # Thread B's get/set must complete while Thread A is blocked inside probe_fn
    conc_cache = PathHealthCache(ttl_seconds=30.0)
    slow_path = str(tmp_path / "slow_share")
    fast_path = str(tmp_path / "fast_local")
    entered = threading.Event()
    release = threading.Event()
    b_done = threading.Event()
    result_a: list[str] = []
    result_b: list[str | None] = []

    def _slow_probe(_p: str) -> str:
        entered.set()
        release.wait(timeout=5.0)
        return "offline"

    def _worker_a() -> None:
        result_a.append(conc_cache.get_or_probe(slow_path, probe_fn=_slow_probe))

    def _worker_b() -> None:
        conc_cache.set(fast_path, "ok")
        result_b.append(conc_cache.get(fast_path))
        b_done.set()

    ta = threading.Thread(target=_worker_a, daemon=True)
    tb = threading.Thread(target=_worker_b, daemon=True)
    ta.start()
    try:
        assert entered.wait(timeout=5.0), "slow probe never started"
        tb.start()
        assert b_done.wait(timeout=2.0), "PathHealthCache held _lock across probe_fn I/O"
    finally:
        release.set()
        ta.join(timeout=5.0)
        tb.join(timeout=5.0)

    assert result_b == ["ok"]
    assert result_a == ["offline"]
    assert conc_cache.get(slow_path) == "offline"


# ---------------------------------------------------------------------------
# R-NET-010: Normalized extended-length path conversion (to_native_path)
# ---------------------------------------------------------------------------


def test_r_net_010_forward_and_backslash_unc_normalized_with_unc_prefix() -> None:
    from folio.fs_safe import to_native_path

    # T-1: forward-slash UNC path (directly kills negative control mutant)
    assert to_native_path("//server/share/a/../b", is_windows=True) == r"\\?\UNC\server\share\b"
    # Backslash UNC path with parent segment
    assert to_native_path(r"\\server\share\dir\..\file.txt", is_windows=True) == r"\\?\UNC\server\share\file.txt"


def test_r_net_010_windows_drive_and_already_prefixed_paths_normalized() -> None:
    from folio.fs_safe import to_native_path

    # Standard Windows drive path with forward slashes and parent segment
    assert to_native_path("C:/Users/dev/../work/sub", is_windows=True) == r"\\?\C:\Users\work\sub"

    # Already extended-prefixed drive and UNC paths normalize without double prefix
    drive_prefixed = to_native_path(r"\\?\C:\Users\dev\..\work", is_windows=True)
    assert drive_prefixed == r"\\?\C:\Users\work"
    assert not drive_prefixed.startswith(r"\\?\\\?\\")

    unc_prefixed = to_native_path(r"\\?\UNC\server\share\a\..\b", is_windows=True)
    assert unc_prefixed == r"\\?\UNC\server\share\b"


def test_r_net_010_invalid_empty_whitespace_and_nul_return_empty() -> None:
    from folio.fs_safe import to_native_path

    # T-2: empty, whitespace, and NUL inputs return "" on both Windows and non-Windows
    for bad in ("", "   ", "\t\n", "C:/bad\x00path", "/tmp/bad\x00file"):
        assert to_native_path(bad, is_windows=True) == ""
        assert to_native_path(bad, is_windows=False) == ""


def test_r_net_010_non_windows_passthrough_preserves_valid_paths(tmp_path: Path) -> None:
    from folio.fs_safe import to_native_path

    assert to_native_path("/tmp/demo/file.txt", is_windows=False) == "/tmp/demo/file.txt"
    assert to_native_path(" /tmp/spaced ", is_windows=False) == " /tmp/spaced "
    assert to_native_path(tmp_path, is_windows=False) == str(tmp_path)


# ---------------------------------------------------------------------------
# R-EXP-001: Remote drive anchor tagging (list_system_anchors)
# ---------------------------------------------------------------------------


def test_r_exp_001_windows_remote_drive_tagged_remote_and_local_home_non_remote() -> None:
    from folio.explorer import list_system_anchors

    # T-20: Windows mask for C (2), D (3), Z (25) with Z remote (4) and C/D local (3)
    mask = (1 << 2) | (1 << 3) | (1 << 25)
    anchors = list_system_anchors(
        platform_name="nt",
        home=Path(r"C:\Users\operator"),
        drive_mask=mask,
        drive_type_fn=lambda d: 4 if d.upper().startswith("Z:") else 3,
    )
    by_label = {a.label: a for a in anchors}
    assert set(by_label) == {"~", "C:", "D:", "Z:"}
    # Directly kills negative control mutant setting is_remote=False on all drives
    assert by_label["Z:"].is_remote is True
    assert by_label["C:"].is_remote is False
    assert by_label["D:"].is_remote is False
    assert by_label["~"].is_remote is False


def test_r_exp_001_drive_type_fn_error_tolerated_without_raising() -> None:
    from folio.explorer import list_system_anchors

    # Bits: C (2), Y (24), Z (25)
    mask = (1 << 2) | (1 << 24) | (1 << 25)

    def _flaky_drive_type(drive_root: str) -> int:
        if drive_root.upper().startswith("Y:"):
            raise OSError("GetDriveTypeW failed for Y:")
        return 4 if drive_root.upper().startswith("Z:") else 3

    anchors = list_system_anchors(
        platform_name="nt",
        home=Path(r"C:\Users\operator"),
        drive_mask=mask,
        drive_type_fn=_flaky_drive_type,
    )
    by_label = {a.label: a for a in anchors}
    assert by_label["C:"].is_remote is False
    assert by_label["Y:"].is_remote is False
    assert by_label["Z:"].is_remote is True


def test_r_exp_001_home_lookup_error_tolerated_on_windows_and_posix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from folio.explorer import list_system_anchors

    def _raise_runtime() -> Path:
        raise RuntimeError("Could not determine home directory")

    with monkeypatch.context() as mp:
        mp.setattr(Path, "home", staticmethod(_raise_runtime))
        posix_anchors = list_system_anchors(
            platform_name="posix",
            home=None,
            posix_mount_roots=(),
        )
        assert [(a.label, a.kind, a.is_remote) for a in posix_anchors] == [("/", "root", False)]

    def _raise_os() -> Path:
        raise OSError("passwd database unreadable")

    with monkeypatch.context() as mp:
        mp.setattr(Path, "home", staticmethod(_raise_os))
        win_anchors = list_system_anchors(
            platform_name="nt",
            home=None,
            drive_mask=(1 << 2) | (1 << 25),
            drive_type_fn=lambda d: 4 if d.upper().startswith("Z:") else 3,
        )
        by_label = {a.label: a for a in win_anchors}
        assert "~" not in by_label
        assert by_label["C:"].is_remote is False
        assert by_label["Z:"].is_remote is True


# ---------------------------------------------------------------------------
# R-EXP-002: Extended-length Explorer directory listing (list_directory_split)
# ---------------------------------------------------------------------------


def test_r_exp_002_scans_via_native_path_and_never_leaks_extended_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split

    base_root = tmp_path.resolve()
    target = base_root / "workspace"
    (target / "alpha").mkdir(parents=True)
    (target / "notes.txt").write_text("hello", encoding="utf-8")

    prefix = "\\\\?\\"
    seen_scans = _patch_native_scan_env(monkeypatch, base_root, prefix=prefix)

    listing = list_directory_split(target)
    assert listing.error == ""
    assert any(s.startswith(prefix) for s in seen_scans), f"expected extended scan target, got {seen_scans}"
    assert [f.name for f in listing.folders] == ["alpha"]
    assert [f.name for f in listing.files] == ["notes.txt"]

    # Directly kills negative control mutant leaking \\?\ from entry.path
    assert not listing.folders[0].path.startswith(prefix)
    assert listing.folders[0].path == os.path.join(str(target), "alpha")
    assert not listing.files[0].path.startswith(prefix)
    assert listing.files[0].path == os.path.join(str(target), "notes.txt")


def test_r_exp_002_excludes_ntfs_junctions_from_traversable_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split

    target = tmp_path / "ntfs_root"
    real_sub = target / "real_sub"
    real_sub.mkdir(parents=True)
    sym_link = target / "sym_link"
    sym_link.symlink_to(real_sub)

    real_scandir = os.scandir

    class _MixedScandir:
        def __init__(self, p: Any) -> None:
            self._real_it = real_scandir(p)
            self._items: list[Any] = []

        def __enter__(self) -> _MixedScandir:
            with self._real_it as it:
                self._items = list(it)
            self._items.append(
                _JunctionEntry("win_junction", os.path.join(str(target), "win_junction"), real_sub)
            )
            return self

        def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
            return False

        def __iter__(self) -> Any:
            return iter(self._items)

    monkeypatch.setattr(os, "scandir", _MixedScandir)

    listing = list_directory_split(target)
    assert listing.error == ""
    assert [f.name for f in listing.folders] == ["real_sub"]
    assert "win_junction" not in [f.name for f in listing.folders]
    assert "sym_link" not in [f.name for f in listing.folders]
    assert any(f.name == "win_junction" and f.is_link for f in listing.files)
    assert any(f.name == "sym_link" and f.is_link for f in listing.files)


def test_r_exp_002_invalid_paths_return_error_listing_without_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split

    (tmp_path / "cwd_sentinel").mkdir()
    monkeypatch.chdir(tmp_path)

    # T-21: empty, whitespace, and NUL paths return error listing and never list cwd
    for bad in ("", "   ", "\t\n", "bad\x00path"):
        listing = list_directory_split(bad)
        assert listing.path == ""
        assert listing.folders == ()
        assert listing.files == ()
        assert listing.error != ""


def test_r_exp_002_inaccessible_directory_returns_error_listing_without_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split

    if _is_non_root():
        locked = tmp_path / "no_read_dir"
        locked.mkdir()
        os.chmod(locked, 0o000)
        try:
            listing = list_directory_split(locked)
            assert listing.folders == ()
            assert listing.files == ()
            assert listing.error != ""
        finally:
            os.chmod(locked, 0o700)

    real_scandir = os.scandir
    for exc in (
        PermissionError(errno.EACCES, "denied"),
        OSError(errno.EIO, "share disconnected"),
    ):
        def _boom(p: Any = ".", _exc: Exception = exc) -> Any:
            if str(tmp_path) in str(os.fspath(p)):
                raise _exc
            return real_scandir(p)

        with monkeypatch.context() as mp:
            mp.setattr(os, "scandir", _boom)
            listing = list_directory_split(tmp_path)
            assert listing.folders == ()
            assert listing.files == ()
            assert listing.error != ""


# ---------------------------------------------------------------------------
# R-EXP-003: Child folder accessibility annotation
# ---------------------------------------------------------------------------


def test_r_exp_003_probe_access_annotates_ok_denied_and_offline_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split

    # T-22: real filesystem check when non-root (ok + chmod 0o000 denied)
    if _is_non_root():
        real_root = tmp_path / "real_tree"
        (real_root / "ok_child").mkdir(parents=True)
        locked_child = real_root / "locked_child"
        locked_child.mkdir()
        os.chmod(locked_child, 0o000)
        try:
            real_listing = list_directory_split(real_root, probe_access=True)
            assert real_listing.error == ""
            access_by_name = {f.name: f.access for f in real_listing.folders}
            assert access_by_name == {"locked_child": "denied", "ok_child": "ok"}
            for item in real_listing.folders:
                assert item.path == os.path.join(str(real_root), item.name)
        finally:
            os.chmod(locked_child, 0o700)

    # All 3 access states (ok, denied, offline) verified deterministically
    # Directly kills negative control mutant leaving every child folder fixed at "ok"
    tree = tmp_path / "three_states"
    (tree / "ok_dir").mkdir(parents=True)
    (tree / "denied_dir").mkdir()
    (tree / "offline_dir").mkdir()

    real_scandir = os.scandir

    def _scandir_states(p: Any = ".") -> Any:
        name = os.path.basename(os.fspath(p).rstrip("/\\"))
        if name == "denied_dir":
            raise PermissionError(errno.EACCES, "denied")
        if name == "offline_dir":
            raise OSError(errno.EIO, "offline")
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", _scandir_states)

    listing = list_directory_split(tree, probe_access=True)
    assert listing.error == ""
    assert {f.name: f.access for f in listing.folders} == {
        "denied_dir": "denied",
        "offline_dir": "offline",
        "ok_dir": "ok",
    }


def test_r_exp_003_warm_health_cache_hydrates_without_probing_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import list_directory_split
    from folio.fs_safe import PathHealthCache

    tree = tmp_path / "warm_tree"
    d_ok = tree / "a_ok"
    d_denied = tree / "b_denied"
    d_offline = tree / "c_offline"
    d_uncached = tree / "d_uncached"
    for d in (d_ok, d_denied, d_offline, d_uncached):
        d.mkdir(parents=True)

    cache = PathHealthCache(ttl_seconds=60.0)
    cache.set(str(d_ok), "ok")
    cache.set(str(d_denied), "denied")
    cache.set(str(d_offline), "offline")

    scanned_targets: list[str] = []
    real_scandir = os.scandir

    def _spy_scandir(p: Any = ".") -> Any:
        scanned_targets.append(str(os.fspath(p)))
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", _spy_scandir)

    listing = list_directory_split(tree, probe_access=False, health_cache=cache)
    assert listing.error == ""
    assert {f.name: f.access for f in listing.folders} == {
        "a_ok": "ok",
        "b_denied": "denied",
        "c_offline": "offline",
        "d_uncached": "ok",
    }
    # Only the listed directory itself was scanned; children were hydrated O(1) from cache
    assert len(scanned_targets) == 1


def test_r_exp_003_probe_folder_access_map_maps_valid_skips_invalid_and_cancels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import probe_folder_access_map
    from folio.fs_safe import PathHealthCache
    from folio.models import norm_key

    monkeypatch.chdir(tmp_path)
    p_ok = str(tmp_path / "ok_folder")
    p_denied = str(tmp_path / "denied_folder")
    p_offline = str(tmp_path / "offline_folder")
    Path(p_ok).mkdir()
    Path(p_denied).mkdir()

    cache = PathHealthCache(ttl_seconds=60.0)
    probed: list[str] = []

    def _custom_probe(p: str) -> str:
        probed.append(p)
        if p == p_ok:
            return "ok"
        if p == p_denied:
            return "denied"
        return "offline"

    # T-23: valid ok/denied/offline mapped; empty/whitespace/NUL skipped without touching cwd
    result = probe_folder_access_map(
        [p_ok, p_denied, p_offline, "", "   ", "bad\x00path"],
        health_cache=cache,
        probe_fn=_custom_probe,
    )
    assert result == {
        norm_key(p_ok): "ok",
        norm_key(p_denied): "denied",
        norm_key(p_offline): "offline",
    }
    assert norm_key("") not in result
    assert cache.get(str(tmp_path)) is None
    assert probed == [p_ok, p_denied, p_offline]

    # Cooperative cancellation stops probing remaining paths
    cancel = threading.Event()
    cancel_probed: list[str] = []

    def _cancelling_probe(p: str) -> str:
        cancel_probed.append(p)
        cancel.set()
        return "ok"

    partial_map = probe_folder_access_map(
        [p_ok, p_denied, p_offline],
        cancel_event=cancel,
        probe_fn=_cancelling_probe,
    )
    assert cancel_probed == [p_ok]
    assert partial_map == {norm_key(p_ok): "ok"}

    # Default probe_fn uses real probe_dir_access (ok + missing offline + real 0o000 denied)
    if _is_non_root():
        os.chmod(p_denied, 0o000)
        try:
            real_map = probe_folder_access_map([p_ok, p_denied, p_offline])
            assert real_map == {
                norm_key(p_ok): "ok",
                norm_key(p_denied): "denied",
                norm_key(p_offline): "offline",
            }
        finally:
            os.chmod(p_denied, 0o700)


# ---------------------------------------------------------------------------
# R-EXP-004: Extended-length Root Finder traversal (find_under_root)
# ---------------------------------------------------------------------------


def test_r_exp_004_scans_via_native_path_and_emits_clean_hit_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import find_under_root

    base_root = tmp_path.resolve()
    proj = base_root / "proj"
    sub = proj / "nested"
    sub.mkdir(parents=True)
    target_file = sub / "signal_map.a2l"
    target_file.write_text("calib", encoding="utf-8")

    prefix = "\\\\?\\"
    seen_scans = _patch_native_scan_env(monkeypatch, base_root, prefix=prefix)

    res = find_under_root(proj, "signal_map", generation=1)
    assert res.cancelled is False
    assert res.skipped_errors == 0
    # Directly kills negative control mutant omitting to_native_path in Root Finder
    assert len(seen_scans) >= 2
    assert all(s.startswith(prefix) for s in seen_scans), f"non-extended scan targets: {seen_scans}"

    assert len(res.hits) == 1
    hit = res.hits[0]
    assert not hit.path.startswith(prefix)
    assert not hit.folder_path.startswith(prefix)
    assert hit.path == os.path.join(str(sub), "signal_map.a2l")
    assert hit.folder_path == str(sub)
    assert hit.rel_path == "nested/signal_map.a2l"


def test_r_exp_004_invalid_roots_return_skipped_error_without_scanning_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import find_under_root

    (tmp_path / "cwd_match.txt").write_text("should not be scanned", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    # T-25: empty, whitespace, and NUL roots report skipped_errors=1 and empty hits
    for bad_root in ("", "   ", "\t\n", "bad\x00root"):
        res = find_under_root(bad_root, "cwd_match", generation=2)
        assert res.hits == ()
        assert res.skipped_errors == 1
        assert res.cancelled is False


def test_r_exp_004_unreadable_subdir_counted_as_skipped_error_without_aborting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from folio.explorer import find_under_root

    tree = tmp_path / "search_root"
    good = tree / "readable_sub"
    bad = tree / "locked_sub"
    good.mkdir(parents=True)
    bad.mkdir()
    (good / "needle.csv").write_text("ok", encoding="utf-8")

    # T-24: real chmod 0o000 unreadable subdir when non-root
    if _is_non_root():
        os.chmod(bad, 0o000)
        try:
            res = find_under_root(tree, "needle", generation=3)
            assert res.cancelled is False
            assert res.skipped_errors == 1
            assert [h.rel_path for h in res.hits] == ["readable_sub/needle.csv"]
        finally:
            os.chmod(bad, 0o700)

    # Fault-injected unreadable subdir (works under any uid)
    real_scandir = os.scandir

    def _scandir_with_denied(p: Any = ".") -> Any:
        if os.path.basename(os.fspath(p).rstrip("/\\")) == "locked_sub":
            raise PermissionError(errno.EACCES, "locked_sub denied")
        return real_scandir(p)

    with monkeypatch.context() as mp:
        mp.setattr(os, "scandir", _scandir_with_denied)
        res_fault = find_under_root(tree, "needle", generation=4)
        assert res_fault.cancelled is False
        assert res_fault.skipped_errors == 1
        assert [h.rel_path for h in res_fault.hits] == ["readable_sub/needle.csv"]

    # Root itself failing os.stat with PermissionError or RuntimeError returns safely via safe_is_dir
    for exc in (
        PermissionError(errno.EACCES, "root denied"),
        RuntimeError("root stat runtime failure"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, str(tree), exc)
            res_root_err = find_under_root(tree, "needle", generation=5)
            assert res_root_err.hits == ()
            assert res_root_err.skipped_errors == 1
            assert res_root_err.cancelled is False
