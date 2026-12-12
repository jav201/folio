"""Core unit & integration tests for inc-6 (Built-in Bash Terminal Drawer engine & tools).

Covers requirements:
- R-BASH-001: Cross-platform Bash backend detection and WSL path translation
- R-BASH-002: Single-pass POSIX placeholder expansion and SGR-preserving ANSI sanitization
- R-BASH-003: Streaming Bash runner with EXIT-trap cwd tracking, process-group cancellation, and interactive handoff
- R-BASH-004: Bash-first tools integration and PowerShell fallback
"""
from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest


def _norm_win(path: str) -> str:
    return path.replace("/", "\\").casefold()


def _make_win_exists(existing: set[str]):
    normalized = {_norm_win(p) for p in existing}

    def _exists(candidate: str) -> bool:
        return _norm_win(candidate) in normalized

    return _exists


# ---------------------------------------------------------------------------
# R-BASH-001: Backend detection & WSL path translation
# ---------------------------------------------------------------------------


def test_detect_bash_backend_windows_prefers_git_bash_over_wsl():
    """R-BASH-001/1: Git Bash takes priority over WSL across install dirs and non-stub PATH."""
    from folio.bash_runner import detect_bash_backend

    win_which_wsl = lambda name: r"C:\Windows\System32\wsl.exe" if name == "wsl.exe" else None

    # 1. %ProgramFiles%\Git\bin\bash.exe beats wsl.exe
    pf_bash = r"C:\Program Files\Git\bin\bash.exe"
    env_pf = {
        "ProgramFiles": r"C:\Program Files",
        "SystemRoot": r"C:\Windows",
    }
    res = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env=env_pf,
        exists_fn=_make_win_exists({pf_bash, r"C:\Windows\System32\wsl.exe"}),
    )
    assert res is not None
    assert res.kind == "git-bash"
    assert res.label == "GIT BASH"
    assert _norm_win(res.executable) == _norm_win(pf_bash)

    # 2. %ProgramFiles%\Git\usr\bin\bash.exe fallback
    pf_usr_bash = r"C:\Program Files\Git\usr\bin\bash.exe"
    res_usr = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env=env_pf,
        exists_fn=_make_win_exists({pf_usr_bash}),
    )
    assert res_usr is not None
    assert res_usr.kind == "git-bash"
    assert res_usr.label == "GIT BASH"
    assert _norm_win(res_usr.executable) == _norm_win(pf_usr_bash)

    # 3. %ProgramW6432% checked (e.g., WoW64 process where ProgramFiles points to x86)
    w64_bash = r"C:\Program Files\Git\bin\bash.exe"
    env_wow64 = {
        "ProgramFiles": r"C:\Program Files (x86)",
        "ProgramW6432": r"C:\Program Files",
        "ProgramFiles(x86)": r"C:\Program Files (x86)",
        "SystemRoot": r"C:\Windows",
    }
    res_w64 = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env=env_wow64,
        exists_fn=_make_win_exists({w64_bash}),
    )
    assert res_w64 is not None
    assert res_w64.kind == "git-bash"
    assert res_w64.label == "GIT BASH"
    assert _norm_win(res_w64.executable) == _norm_win(w64_bash)

    # 4. %ProgramW6432%\Git\usr\bin\bash.exe
    w64_usr_bash = r"C:\Program Files\Git\usr\bin\bash.exe"
    res_w64_usr = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env=env_wow64,
        exists_fn=_make_win_exists({w64_usr_bash}),
    )
    assert res_w64_usr is not None
    assert res_w64_usr.kind == "git-bash"
    assert _norm_win(res_w64_usr.executable) == _norm_win(w64_usr_bash)

    # 5. %ProgramFiles(x86)%\Git\bin\bash.exe
    x86_bash = r"C:\Program Files (x86)\Git\bin\bash.exe"
    res_x86 = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env={"ProgramFiles(x86)": r"C:\Program Files (x86)", "SystemRoot": r"C:\Windows"},
        exists_fn=_make_win_exists({x86_bash}),
    )
    assert res_x86 is not None
    assert res_x86.kind == "git-bash"
    assert res_x86.label == "GIT BASH"
    assert _norm_win(res_x86.executable) == _norm_win(x86_bash)

    # 6. %LocalAppData%\Programs\Git\bin\bash.exe
    local_bash = r"C:\Users\dev\AppData\Local\Programs\Git\bin\bash.exe"
    res_local = detect_bash_backend(
        platform_name="win32",
        which=win_which_wsl,
        env={"LocalAppData": r"C:\Users\dev\AppData\Local", "SystemRoot": r"C:\Windows"},
        exists_fn=_make_win_exists({local_bash}),
    )
    assert res_local is not None
    assert res_local.kind == "git-bash"
    assert res_local.label == "GIT BASH"
    assert _norm_win(res_local.executable) == _norm_win(local_bash)

    # 7. Non-stub bash.exe on PATH beats wsl.exe
    portable_bash = r"D:\Tools\PortableGit\bin\bash.exe"

    def which_portable(name: str) -> str | None:
        if name == "bash.exe":
            return portable_bash
        if name == "wsl.exe":
            return r"C:\Windows\System32\wsl.exe"
        return None

    res_path = detect_bash_backend(
        platform_name="win32",
        which=which_portable,
        env={"SystemRoot": r"C:\Windows"},
        exists_fn=lambda _: False,
    )
    assert res_path is not None
    assert res_path.kind == "git-bash"
    assert res_path.label == "GIT BASH"
    assert res_path.executable == portable_bash


def test_detect_bash_backend_windows_rejects_stubs_and_falls_back_to_wsl_or_none():
    """R-BASH-001/2: Windows stub directories are rejected for Git Bash; falls back to WSL or None."""
    from folio.bash_runner import detect_bash_backend

    stubs = [
        r"C:\Windows\System32\bash.exe",
        r"C:\WINDOWS\SysWOW64\bash.exe",
        r"C:\Windows\Sysnative\bash.exe",
        r"C:\Users\dev\AppData\Local\Microsoft\WindowsApps\bash.exe",
        r"C:/Windows/system32/bash.exe",
    ]
    base_env = {"SystemRoot": r"C:\Windows"}

    for stub in stubs:
        res_stub = detect_bash_backend(
            platform_name="win32",
            which=lambda name, s=stub: s if name in {"bash.exe", "bash"} else None,
            env=base_env,
            exists_fn=lambda _: False,
        )
        assert res_stub is None, f"Stub path {stub!r} must never be accepted as Git Bash"

    # When only System32 stub + wsl.exe exist, selects wsl.exe as WSL
    res_wsl_which = detect_bash_backend(
        platform_name="win32",
        which=lambda name: {
            "bash.exe": r"C:\Windows\System32\bash.exe",
            "wsl.exe": r"C:\Windows\System32\wsl.exe",
        }.get(name),
        env=base_env,
        exists_fn=lambda _: False,
    )
    assert res_wsl_which is not None
    assert res_wsl_which.kind == "wsl"
    assert res_wsl_which.label == "WSL"
    assert _norm_win(res_wsl_which.executable) == _norm_win(r"C:\Windows\System32\wsl.exe")

    # Fallback via %SystemRoot%\System32\wsl.exe when not on PATH
    res_wsl_env = detect_bash_backend(
        platform_name="win32",
        which=lambda _: None,
        env=base_env,
        exists_fn=_make_win_exists({r"C:\Windows\System32\wsl.exe"}),
    )
    assert res_wsl_env is not None
    assert res_wsl_env.kind == "wsl"
    assert res_wsl_env.label == "WSL"
    assert _norm_win(res_wsl_env.executable) == _norm_win(r"C:\Windows\System32\wsl.exe")

    # Legacy %SystemRoot%\System32\bash.exe fallback when wsl.exe is absent
    res_legacy_wsl = detect_bash_backend(
        platform_name="win32",
        which=lambda _: None,
        env=base_env,
        exists_fn=_make_win_exists({r"C:\Windows\System32\bash.exe"}),
    )
    assert res_legacy_wsl is not None
    assert res_legacy_wsl.kind == "wsl"
    assert res_legacy_wsl.label == "WSL"
    assert _norm_win(res_legacy_wsl.executable) == _norm_win(r"C:\Windows\System32\bash.exe")

    # Neither Git Bash nor WSL present -> None without raising
    assert (
        detect_bash_backend(
            platform_name="win32",
            which=lambda _: None,
            env={},
            exists_fn=lambda _: False,
        )
        is None
    )


def _pid_is_live(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _force_kill_pid(pid: int | None) -> None:
    if pid is None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _sleeper_cmd(pid_file: Path, seconds: int = 30) -> str:
    if os.name == "nt":
        py_exe = sys.executable.replace("\\", "/")
        pf = str(pid_file).replace("\\", "/")
        script = f"import os,pathlib,time;pathlib.Path({pf!r}).write_text(str(os.getpid()),encoding='utf-8');time.sleep({seconds})"
        return f"{shlex.quote(py_exe)} -c {shlex.quote(script)}"
    pid_tmp = pid_file.with_suffix(pid_file.suffix + ".tmp")
    return (
        f"sleep {seconds} & p=$!; "
        f"printf '%s\\n' \"$p\" > {shlex.quote(str(pid_tmp))}; "
        f"mv {shlex.quote(str(pid_tmp))} {shlex.quote(str(pid_file))}; "
        f"wait"
    )


def test_detect_bash_backend_posix_host_fallback_and_absent():
    """R-BASH-001/3: Real host detection, macOS lookup, /bin & /usr/bin fallback, and None."""
    from folio.bash_runner import BashBackend, detect_bash_backend

    # Real local host detection (zero mocks)
    real_backend = detect_bash_backend()
    assert real_backend is not None
    assert os.path.isfile(real_backend.executable)
    if sys.platform == "win32":
        assert real_backend.kind in {"git-bash", "wsl"}
        assert real_backend.label in {"GIT BASH", "WSL"}
        assert os.path.basename(real_backend.executable).casefold() in {"bash.exe", "wsl.exe"}
    else:
        assert real_backend.kind == "posix-bash"
        assert real_backend.label == "BASH"
        assert os.path.basename(real_backend.executable) == "bash"

    # macOS Homebrew bash via which
    mac_backend = detect_bash_backend(
        platform_name="darwin",
        which=lambda name: "/opt/homebrew/bin/bash" if name == "bash" else None,
        exists_fn=lambda _: False,
    )
    assert mac_backend == BashBackend(kind="posix-bash", executable="/opt/homebrew/bin/bash", label="BASH")

    # Fallback to /bin/bash and /usr/bin/bash when PATH lacks bash
    bin_backend = detect_bash_backend(
        platform_name="linux",
        which=lambda _: None,
        exists_fn=lambda p: p == "/bin/bash",
    )
    assert bin_backend == BashBackend(kind="posix-bash", executable="/bin/bash", label="BASH")

    usr_bin_backend = detect_bash_backend(
        platform_name="linux",
        which=lambda _: None,
        exists_fn=lambda p: p == "/usr/bin/bash",
    )
    assert usr_bin_backend == BashBackend(kind="posix-bash", executable="/usr/bin/bash", label="BASH")

    # Absent on POSIX -> None
    assert (
        detect_bash_backend(
            platform_name="linux",
            which=lambda _: None,
            exists_fn=lambda _: False,
        )
        is None
    )


def test_to_wsl_path_drives_extended_posix_and_invalid_rejections():
    """R-BASH-001/4: to_wsl_path translates drive/extended paths, preserves POSIX, rejects invalid inputs."""
    from folio.bash_runner import to_wsl_path

    # T-181 examples and drive roots
    assert to_wsl_path(r"C:\Users\dev\ecu") == "/mnt/c/Users/dev/ecu"
    assert to_wsl_path(r"\\?\D:\cal") == "/mnt/d/cal"
    assert to_wsl_path(r"\\?\c:\sub\file.a2l") == "/mnt/c/sub/file.a2l"
    assert to_wsl_path("C:") == "/mnt/c"
    assert to_wsl_path("C:\\") == "/mnt/c"
    assert to_wsl_path("\\\\?\\E:\\") == "/mnt/e"
    assert to_wsl_path("d:/Project Dir/ECU v2") == "/mnt/d/Project Dir/ECU v2"

    # Existing absolute POSIX paths preserved
    assert to_wsl_path("/home/dev/folio") == "/home/dev/folio"
    assert to_wsl_path("/") == "/"

    # UNC, extended UNC, device, drive-relative, relative, empty, and NUL/CR/LF rejected -> ""
    rejected = [
        "",
        "   ",
        r"\\server\share",
        r"\\server\share\dir\file.s19",
        r"\\?\UNC\server\share\dir",
        r"\\.\PhysicalDrive0",
        r"\\.\COM3",
        r"C:foo",
        r"C:foo\bar",
        r"relative\path\file.txt",
        "sub/dir",
        "plain_file.txt",
        "/tmp/bad\x00path",
        "/tmp/bad\npath",
        "/tmp/bad\rpath",
        "C:\\bad\x00dir",
    ]
    for sample in rejected:
        assert to_wsl_path(sample) == "", f"Expected empty string for invalid path {sample!r}"


def test_from_wsl_path_single_letter_mnt_and_non_drive_passthrough():
    """R-BASH-001/5: from_wsl_path converts /mnt/<drive> back to Windows paths without mangling other mounts."""
    from folio.bash_runner import from_wsl_path

    assert from_wsl_path("/mnt/c") == "C:\\"
    assert from_wsl_path("/mnt/c/") == "C:\\"
    assert from_wsl_path("/mnt/c/a/b") == r"C:\a\b"
    assert from_wsl_path("/mnt/D/My Folder/file.s19") == r"D:\My Folder\file.s19"
    assert from_wsl_path("/mnt/z/root") == r"Z:\root"

    # Non-drive mounts & ordinary POSIX paths left untouched
    assert from_wsl_path("/mnt/cdrom/x") == "/mnt/cdrom/x"
    assert from_wsl_path("/mnt/c_drive/x") == "/mnt/c_drive/x"
    assert from_wsl_path("/mnt/1/x") == "/mnt/1/x"
    assert from_wsl_path("/mnt/") == "/mnt/"
    assert from_wsl_path("/home/dev/proj") == "/home/dev/proj"
    assert from_wsl_path("") == ""


# ---------------------------------------------------------------------------
# R-BASH-002: Single-pass POSIX placeholder expansion & ANSI sanitization
# ---------------------------------------------------------------------------


def test_expand_bash_placeholders_single_pass_cwe78_and_real_bash_quoting():
    """R-BASH-002/1: Single-pass substitution prevents CWE-78 re-substitution and quotes metacharacters for real Bash."""
    from folio.bash_runner import detect_bash_backend, expand_bash_placeholders

    # CWE-78 re-substitution attack: {dir} inside path MUST NOT be expanded on a second pass
    evil_path = "/tmp/dir_{dir}/file.txt"
    evil_dir = "/tmp/a; echo PWNED #"
    expanded = expand_bash_placeholders("printf '%s' {path}", path=evil_path, dir_path=evil_dir)
    assert expanded == f"printf '%s' {shlex.quote(evil_path)}"
    assert "PWNED" not in expanded
    assert "{dir}" in expanded

    # Reverse direction: {path} and {marked} inside dir_path MUST NOT be re-expanded
    reverse_dir = "/tmp/d_{path}_{marked}"
    reverse_path = "/tmp/p; echo PWNED"
    expanded_rev = expand_bash_placeholders(
        "echo {dir} {path}",
        path=reverse_path,
        dir_path=reverse_dir,
        marked=("/tmp/m",),
    )
    assert expanded_rev == f"echo {shlex.quote(reverse_dir)} {shlex.quote(reverse_path)}"

    # T-182 tricky metacharacters executed under real local Bash -> prints exact literal path
    tricky_path = "/tmp/dir_{dir}/O'Brien $(id) `uname` $HOME; echo PWNED.a2l"
    cmd = expand_bash_placeholders("printf '%s' {path}", path=tricky_path, dir_path=evil_dir)
    assert cmd == f"printf '%s' {shlex.quote(tricky_path)}"

    backend = detect_bash_backend()
    assert backend is not None
    proc = subprocess.run(
        [backend.executable, "-c", cmd],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout == tricky_path


def test_expand_bash_placeholders_all_tokens_windows_names_and_wsl_paths():
    """R-BASH-002/2: Expands all placeholders, extracts PureWindowsPath name/stem, and translates WSL paths."""
    from folio.bash_runner import expand_bash_placeholders

    # 1. POSIX full token set
    p_file = "/tmp/work dir/O'Brien cal.v2.s19"
    p_dir = "/tmp/work dir"
    m0 = "/tmp/work dir/a 1.s19"
    m1 = "/tmp/work dir/b'2.s19"
    out_posix = expand_bash_placeholders(
        "tool {path} {dir} {name} {stem} {marked[0]} {marked[1]} -- {marked}",
        path=p_file,
        dir_path=p_dir,
        marked=(m0, m1),
        backend_kind="posix-bash",
    )
    expected_posix = (
        f"tool {shlex.quote(p_file)} {shlex.quote(p_dir)} "
        f"{shlex.quote(Path(p_file).name)} {shlex.quote(Path(p_file).stem)} "
        f"{shlex.quote(m0)} {shlex.quote(m1)} -- {shlex.quote(m0)} {shlex.quote(m1)}"
    )
    assert out_posix == expected_posix

    # 2. PureWindowsPath {name} and {stem} on Windows paths (git-bash keeps Windows path)
    win_file = r"C:\Clients\O'Brien\ecu_cal.v2.s19"
    win_dir = r"C:\Clients\O'Brien"
    out_git = expand_bash_placeholders(
        "echo {name} {stem} {path}",
        path=win_file,
        dir_path=win_dir,
        backend_kind="git-bash",
    )
    assert out_git == (
        f"echo {shlex.quote('ecu_cal.v2.s19')} {shlex.quote('ecu_cal.v2')} {shlex.quote(win_file)}"
    )

    # Windows-style path even under posix-bash still derives basename/stem via PureWindowsPath
    out_win_on_posix = expand_bash_placeholders(
        "echo {name} {stem}",
        path=r"D:\Proj\sub\calibration.a2l",
        backend_kind="posix-bash",
    )
    assert out_win_on_posix == f"echo {shlex.quote('calibration.a2l')} {shlex.quote('calibration')}"

    # 3. WSL backend translates Windows drive paths to /mnt/<drive>/...
    out_wsl = expand_bash_placeholders(
        "cmd {path} {dir} {name} {stem} {marked[1]} {marked}",
        path=r"C:\Users\dev\O'Brien.a2l",
        dir_path=r"C:\Users\dev",
        marked=(r"C:\Users\dev\a 1.s19", r"D:\cal\b.s19"),
        backend_kind="wsl",
    )
    assert out_wsl == (
        f"cmd {shlex.quote('/mnt/c/Users/dev/O\'Brien.a2l')} "
        f"{shlex.quote('/mnt/c/Users/dev')} "
        f"{shlex.quote('O\'Brien.a2l')} {shlex.quote('O\'Brien')} "
        f"{shlex.quote('/mnt/d/cal/b.s19')} "
        f"{shlex.quote('/mnt/c/Users/dev/a 1.s19')} {shlex.quote('/mnt/d/cal/b.s19')}"
    )

    # POSIX path under WSL backend stays intact
    out_wsl_posix = expand_bash_placeholders(
        "cat {path}",
        path="/home/dev/notes.txt",
        backend_kind="wsl",
    )
    assert out_wsl_posix == f"cat {shlex.quote('/home/dev/notes.txt')}"

    # Unknown brace expressions (such as awk blocks) stay untouched
    out_awk = expand_bash_placeholders(
        "awk '{print $1}' {path} {other}",
        path="/tmp/data.txt",
    )
    assert out_awk == f"awk '{{print $1}}' {shlex.quote('/tmp/data.txt')} {{other}}"


def test_expand_bash_placeholders_rejects_nul_empty_marked_and_bad_indices():
    """R-BASH-002/3: Up-front NUL rejection across all inputs and strict {marked} / {marked[i]} validation."""
    from folio.bash_runner import expand_bash_placeholders

    # Up-front NUL rejection even when the tainted parameter is not referenced in cmd
    with pytest.raises(ValueError):
        expand_bash_placeholders("echo a\x00b")
    with pytest.raises(ValueError):
        expand_bash_placeholders("echo ok", path="/tmp/a\x00b")
    with pytest.raises(ValueError):
        expand_bash_placeholders("echo ok", dir_path="/tmp/a\x00b")
    with pytest.raises(ValueError):
        expand_bash_placeholders("echo ok", marked=("/tmp/ok", "/tmp/bad\x00item"))

    # Empty {marked}
    with pytest.raises(ValueError):
        expand_bash_placeholders("rm {marked}", marked=())

    # Malformed & out-of-range {marked[...]} indices
    bad_cmds = [
        "echo {marked[-1]}",
        "echo {marked[abc]}",
        "echo {marked[]}",
        "echo {marked[+0]}",
        "echo {marked[ 0 ]}",
        "echo {marked[\u0660]}",  # non-ASCII Arabic-Indic digit 0
        "echo {marked[\u00b2]}",  # superscript 2
        "echo {marked[9]}",
    ]
    for bad_cmd in bad_cmds:
        with pytest.raises(ValueError, match=r".+"):
            expand_bash_placeholders(bad_cmd, marked=("/tmp/a", "/tmp/b"))

    with pytest.raises(ValueError):
        expand_bash_placeholders("echo {marked[0]}", marked=())


def test_sanitize_bash_ansi_strips_dangerous_escapes_and_preserves_bounded_sgr():
    """R-BASH-002/4: Strips 7-bit/8-bit OSC/DCS/SOS/PM/APC, 8-bit & non-SGR CSI, ESC, C0/C1; keeps bounded SGR."""
    from folio.bash_runner import sanitize_bash_ansi

    # Exact T-183 graph example
    t183 = "\x1b]52;c;ZGF0YQ==\x07\x9b31mX\x1b(B\x1b[32mOK\x1b[0m\x1b[2J\x1b[3"
    assert sanitize_bash_ansi(t183) == "X\x1b[32mOK\x1b[0m"

    # CR/LF normalization & bare CR stripping
    assert sanitize_bash_ansi("a\r\nb\rc\n") == "a\nbc\n"

    # 7-bit & 8-bit string sequences: OSC, DCS, SOS, PM, APC (BEL, ST, 8-bit ST, unterminated)
    string_payload = (
        "\x1b]0;EvilTitle\x07A"
        "\x1b]8;;https://evil.invalid\x1b\\B\x1b]8;;\x1b\\"
        "\x9d52;c;ZGF0YQ==\x9cC"
        "\x1bP+q544e\x1b\\D\x90dcs8\x9cE"
        "\x1bXsos7\x1b\\F\x98sos8\x9cG"
        "\x1b^pm7\x1b\\H\x9epm8\x9cI"
        "\x1b_apc7\x1b\\J\x9fapc8\x9cK"
        "\x1b]52;c;unterminated_tail"
    )
    assert sanitize_bash_ansi(string_payload) == "ABCDEFGHIJK"

    # Valid bounded 7-bit SGR sequences preserved (including colon-separated RGB & 64-byte boundary)
    sgr_ok = "\x1b[m\x1b[0m\x1b[1;32mhi\x1b[38;5;208m!\x1b[38:2:10:20:30m"
    assert sanitize_bash_ansi(sgr_ok) == sgr_ok
    boundary_64 = "\x1b[" + ("0" * 64) + "m"
    assert sanitize_bash_ansi(boundary_64 + "Z") == boundary_64 + "Z"

    # Overlong SGR (>64 bytes of params) stripped
    overlong_65 = "\x1b[" + ("0" * 65) + "m"
    overlong_semi = "\x1b[" + ("1;" * 33) + "0m"
    assert sanitize_bash_ansi(overlong_65 + "A" + overlong_semi + "B") == "AB"

    # 8-bit CSI & non-SGR 7-bit CSI stripped
    assert sanitize_bash_ansi("\x9b31mRED\x9b0m") == "RED"
    assert sanitize_bash_ansi("\x1b[2J\x1b[H\x1b[10;20H\x1b[?25l\x1b[6nCLEAN") == "CLEAN"

    # 3-byte charset ESC, 2-byte ESC, trailing incomplete CSI/ESC, lone ESC
    assert sanitize_bash_ansi("\x1b(B\x1b)0\x1bM\x1b7\x1b8\x1bcOK\x1b[32") == "OK"
    assert sanitize_bash_ansi("DONE\x1b[1;3") == "DONE"
    assert sanitize_bash_ansi("END\x1b") == "END"

    # Preserves \t and \n while stripping C0/C1 control characters
    assert sanitize_bash_ansi("c1\tc2\nline2") == "c1\tc2\nline2"
    assert sanitize_bash_ansi("a\x00\x07\x08\x0b\x0c\x1f\x7f\x80\x85b") == "ab"


# ---------------------------------------------------------------------------
# R-BASH-003: Argv builders & streaming BashRunner
# ---------------------------------------------------------------------------


def test_build_bash_command_and_interactive_argv_variants_and_nul_rejection():
    """R-BASH-003/1: Command and interactive argv builders handle all backends, --cd rules, and NUL."""
    from folio.bash_runner import (
        BashBackend,
        build_bash_command_argv,
        build_interactive_argv,
    )

    posix = BashBackend("posix-bash", "/usr/bin/bash", "BASH")
    git_bash = BashBackend("git-bash", r"C:\Program Files\Git\bin\bash.exe", "GIT BASH")
    wsl_exe = BashBackend("wsl", r"C:\Windows\System32\wsl.exe", "WSL")
    legacy_wsl = BashBackend("wsl", r"C:\Windows\System32\bash.exe", "WSL")

    # build_bash_command_argv
    assert build_bash_command_argv(posix, "ls -la", "/tmp") == ["/usr/bin/bash", "-c", "ls -la"]
    assert build_bash_command_argv(git_bash, "ls -la", r"C:\proj") == [
        r"C:\Program Files\Git\bin\bash.exe",
        "-c",
        "ls -la",
    ]
    assert build_bash_command_argv(wsl_exe, "ls -la", r"C:\proj") == [
        r"C:\Windows\System32\wsl.exe",
        "--cd",
        "/mnt/c/proj",
        "--",
        "bash",
        "-c",
        "ls -la",
    ]
    assert build_bash_command_argv(wsl_exe, "ls -la", "/home/dev") == [
        r"C:\Windows\System32\wsl.exe",
        "--cd",
        "/home/dev",
        "--",
        "bash",
        "-c",
        "ls -la",
    ]
    # UNC or empty cwd omits --cd for wsl.exe
    assert build_bash_command_argv(wsl_exe, "ls -la", r"\\server\share") == [
        r"C:\Windows\System32\wsl.exe",
        "--",
        "bash",
        "-c",
        "ls -la",
    ]
    assert build_bash_command_argv(wsl_exe, "ls -la", "") == [
        r"C:\Windows\System32\wsl.exe",
        "--",
        "bash",
        "-c",
        "ls -la",
    ]
    # Legacy System32\bash.exe omits --cd and runs -c directly
    assert build_bash_command_argv(legacy_wsl, "ls -la", r"C:\proj") == [
        r"C:\Windows\System32\bash.exe",
        "-c",
        "ls -la",
    ]

    # build_interactive_argv
    assert build_interactive_argv(posix, "/tmp") == ["/usr/bin/bash", "-i"]
    assert build_interactive_argv(git_bash, r"C:\proj") == [r"C:\Program Files\Git\bin\bash.exe", "-i"]
    assert build_interactive_argv(wsl_exe, r"C:\proj") == [
        r"C:\Windows\System32\wsl.exe",
        "--cd",
        "/mnt/c/proj",
    ]
    assert build_interactive_argv(wsl_exe, r"\\server\share") == [r"C:\Windows\System32\wsl.exe"]
    assert build_interactive_argv(wsl_exe, "") == [r"C:\Windows\System32\wsl.exe"]
    assert build_interactive_argv(legacy_wsl, r"C:\proj") == [r"C:\Windows\System32\bash.exe"]

    # NUL rejection
    with pytest.raises(ValueError):
        build_bash_command_argv(posix, "echo a\x00b", "/tmp")
    with pytest.raises(ValueError):
        build_bash_command_argv(posix, "echo ok", "/tmp/bad\x00cwd")
    with pytest.raises(ValueError):
        build_interactive_argv(posix, "/tmp/bad\x00cwd")
    with pytest.raises(ValueError):
        build_interactive_argv(wsl_exe, "C:\\bad\x00cwd")


def test_bash_runner_exit_trap_cwd_tracking_shadowed_printf_and_no_trailing_newline(tmp_path: Path):
    """R-BASH-003/2: EXIT-trap CWD tracking works across cd, exit 0/7, set -e, shadowed printf, and no-newline output."""
    from folio.bash_runner import BashRunner, detect_bash_backend

    backend = detect_bash_backend()
    assert backend is not None
    sub = tmp_path / "sub"
    sub.mkdir()
    spaced = tmp_path / "dir with spaces"
    spaced.mkdir()

    # 1. echo hello && cd sub
    r1 = BashRunner()
    out1: list[tuple[int, str]] = []
    fin1: list[object] = []
    res1 = r1.run_command(
        backend,
        "echo hello && cd sub",
        str(tmp_path),
        generation=1,
        on_output=lambda g, c: out1.append((g, c)),
        on_finish=fin1.append,
    )
    assert res1.generation == 1
    assert res1.returncode == 0
    assert res1.cancelled is False
    assert res1.error == ""
    assert Path(res1.cwd).resolve() == sub.resolve()
    assert Path(res1.start_cwd).resolve() == tmp_path.resolve()
    assert fin1 == [res1]
    assert r1.plain_history_text().splitlines() == ["hello"]
    assert all(g == 1 for g, _ in out1)
    assert "__folio" not in r1.plain_history_text().lower()

    # 2. Explicit exit 0 still tracks cd via EXIT trap
    res2 = BashRunner().run_command(backend, "cd sub; exit 0", str(tmp_path), generation=2)
    assert res2.returncode == 0
    assert Path(res2.cwd).resolve() == sub.resolve()

    # 3. T-186: Explicit exit 7 preserves returncode 7 AND updates cwd
    res3 = BashRunner().run_command(backend, "cd sub; exit 7", str(tmp_path), generation=3)
    assert res3.returncode == 7
    assert Path(res3.cwd).resolve() == sub.resolve()

    # 4. set -e failure after cd still tracks cwd and reports non-zero exit
    res4 = BashRunner().run_command(backend, "set -e; cd sub; false", str(tmp_path), generation=4)
    assert res4.returncode != 0
    assert Path(res4.cwd).resolve() == sub.resolve()

    # 5. Shadowed printf() function bypassed via builtin printf
    r5 = BashRunner()
    res5 = r5.run_command(
        backend,
        "printf() { echo FAKE; }; cd sub; echo real_ok",
        str(tmp_path),
        generation=5,
    )
    assert res5.returncode == 0
    assert Path(res5.cwd).resolve() == sub.resolve()
    hist5 = r5.plain_history_text()
    assert "real_ok" in hist5
    assert "FAKE" not in hist5

    # 6. Output without trailing newline: sentinel stripped & no spurious trailing blank line
    r6 = BashRunner()
    res6 = r6.run_command(backend, "printf 'no_trailing_nl'", str(tmp_path), generation=6)
    assert res6.returncode == 0
    assert Path(res6.cwd).resolve() == tmp_path.resolve()
    assert r6.plain_history_text().splitlines() == ["no_trailing_nl"]

    # 7. Directory with spaces tracked cleanly
    res7 = BashRunner().run_command(backend, "cd 'dir with spaces'", str(tmp_path), generation=7)
    assert res7.returncode == 0
    assert Path(res7.cwd).resolve() == spaced.resolve()


def test_bash_runner_streaming_batching_scrollback_cap_truncation_and_ansi(tmp_path: Path):
    """R-BASH-003/3: Batches high-throughput output, enforces scrollback/run/line caps, and sanitizes ANSI."""
    from folio.bash_runner import (
        MAX_LINE_BYTES,
        MAX_OUTPUT_LINES_PER_RUN,
        MAX_SCROLLBACK_LINES,
        BashRunner,
        detect_bash_backend,
    )

    backend = detect_bash_backend()
    assert backend is not None

    # 1. Batching + MAX_SCROLLBACK_LINES cap on seq 2500
    total_seq = MAX_SCROLLBACK_LINES + 500
    r_seq = BashRunner()
    chunks: list[tuple[int, str]] = []
    res_seq = r_seq.run_command(
        backend,
        f"seq 1 {total_seq}",
        str(tmp_path),
        generation=10,
        on_output=lambda g, c: chunks.append((g, c)),
    )
    assert res_seq.returncode == 0
    assert len(chunks) > 0
    assert len(chunks) < total_seq // 2, f"Expected batched callbacks, got {len(chunks)} for {total_seq} lines"
    assert all(g == 10 for g, _ in chunks)

    streamed_lines = [ln for _, c in chunks for ln in c.splitlines()]
    assert streamed_lines[0] == "1"
    assert streamed_lines[-1] == str(total_seq)

    hist_lines = r_seq.plain_history_text().splitlines()
    assert len(hist_lines) == MAX_SCROLLBACK_LINES
    assert hist_lines[-1] == str(total_seq)
    assert hist_lines[0] == str(total_seq - MAX_SCROLLBACK_LINES + 1)

    # 2. Per-run MAX_OUTPUT_LINES_PER_RUN cap emits truncation notice
    over_run = MAX_OUTPUT_LINES_PER_RUN + 600
    r_cap = BashRunner()
    cap_chunks: list[str] = []
    res_cap = r_cap.run_command(
        backend,
        f"seq 1 {over_run}",
        str(tmp_path),
        generation=11,
        on_output=lambda _g, c: cap_chunks.append(c),
    )
    assert res_cap.cancelled is False
    emitted_cap_lines = [ln for c in cap_chunks for ln in c.splitlines()]
    assert len(emitted_cap_lines) <= MAX_OUTPUT_LINES_PER_RUN + 10
    assert "truncat" in "\n".join(emitted_cap_lines).lower()

    # 3. Overlong line (> MAX_LINE_BYTES) truncation + OSC 52 strip + SGR preservation
    r_ansi = BashRunner()
    ansi_chunks: list[str] = []
    long_len = MAX_LINE_BYTES + 2048
    cmd_long_and_ansi = (
        f"head -c {long_len} /dev/zero | tr '\\0' 'A'; echo; "
        "printf '\\033]52;c;ZGF0YQ==\\007\\033[32mSAFE_GREEN\\033[0m\\n'"
    )
    res_ansi = r_ansi.run_command(
        backend,
        cmd_long_and_ansi,
        str(tmp_path),
        generation=12,
        on_output=lambda _g, c: ansi_chunks.append(c),
    )
    assert res_ansi.returncode == 0
    ansi_lines = [ln for c in ansi_chunks for ln in c.splitlines()]
    long_lines = [ln for ln in ansi_lines if "AAAA" in ln]
    assert len(long_lines) == 1
    assert "truncated" in long_lines[0].lower()
    assert len(long_lines[0]) < long_len
    joined_callbacks = "\n".join(ansi_lines)
    assert "\x1b[32mSAFE_GREEN\x1b[0m" in joined_callbacks
    assert "ZGF0YQ==" not in joined_callbacks
    assert "\x1b]52" not in joined_callbacks

    plain_hist = r_ansi.plain_history_text()
    assert "SAFE_GREEN" in plain_hist
    assert "\x1b[" not in plain_hist
    assert "ZGF0YQ==" not in plain_hist


def test_bash_runner_spawn_oserror_and_pre_spawn_generation_cancel(tmp_path: Path):
    """R-BASH-003/4: Spawn OSError returns returncode=-1 & invokes on_finish; cancelled generations skip spawn."""
    from folio.bash_runner import BashBackend, BashRunner, detect_bash_backend

    # 1. Missing executable -> OSError handled cleanly, on_finish always called
    bad_backend = BashBackend("posix-bash", str(tmp_path / "nonexistent_bash_exe"), "BASH")
    finished: list[object] = []
    res = BashRunner().run_command(
        bad_backend,
        "echo hi",
        str(tmp_path),
        generation=1,
        on_finish=finished.append,
    )
    assert res.generation == 1
    assert res.returncode == -1
    assert res.cancelled is False
    assert res.error != ""
    assert finished == [res]

    # 2. Pre-spawn generation cancellation refuses to launch older/equal generation
    real_backend = detect_bash_backend()
    assert real_backend is not None
    runner = BashRunner()
    assert runner.cancel(up_to_generation=5) is False

    marker = tmp_path / "must_not_be_created"
    fin_cancel: list[object] = []
    res_cancel = runner.run_command(
        real_backend,
        f"touch {shlex.quote(str(marker))}",
        str(tmp_path),
        generation=5,
        on_finish=fin_cancel.append,
    )
    assert res_cancel.cancelled is True
    assert fin_cancel == [res_cancel]
    assert not marker.exists()

    # Subsequent newer generation executes normally
    res_next = runner.run_command(real_backend, "echo resumed", str(tmp_path), generation=6)
    assert res_next.returncode == 0
    assert res_next.cancelled is False
    assert "resumed" in runner.plain_history_text()


def test_bash_runner_cancel_kills_live_sleep_process_group_without_orphans(tmp_path: Path):
    """R-BASH-003/5: cancel() terminates live sleep 30 process group quickly leaving zero orphans."""
    from folio.bash_runner import BashRunner, detect_bash_backend

    backend = detect_bash_backend()
    assert backend is not None
    runner = BashRunner()

    pid_file = tmp_path / "child.pid"
    cmd = _sleeper_cmd(pid_file, seconds=30)

    finished: list[object] = []
    returned: list[object] = []

    def _worker() -> None:
        res = runner.run_command(
            backend,
            cmd,
            str(tmp_path),
            generation=1,
            on_finish=finished.append,
        )
        returned.append(res)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    child_pid: int | None = None
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not (pid_file.exists() and pid_file.read_text(encoding="utf-8").strip().isdigit()):
            time.sleep(0.02)
        assert pid_file.exists(), "Child sleep process did not record its PID within 5s"
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        # Confirm child process is genuinely alive before cancelling
        assert _pid_is_live(child_pid) is True

        t0 = time.monotonic()
        signaled = runner.cancel()
        assert signaled is True

        thread.join(timeout=5.0)
        elapsed = time.monotonic() - t0
        assert not thread.is_alive(), "BashRunner.run_command did not exit promptly after cancel()"
        assert elapsed < 4.0
        assert len(returned) == 1
        assert len(finished) == 1
        assert returned[0].cancelled is True
        assert finished[0] == returned[0]

        # Confirm child sleep process in the process group was killed (no orphan left alive)
        reap_deadline = time.monotonic() + 2.5
        child_gone = False
        while time.monotonic() < reap_deadline:
            if not _pid_is_live(child_pid):
                child_gone = True
                break
            time.sleep(0.02)
        assert child_gone, f"Orphan child sleep process {child_pid} survived BashRunner.cancel()"
    finally:
        _force_kill_pid(child_pid)


# ---------------------------------------------------------------------------
# R-BASH-004: Bash-first tools integration & PowerShell fallback
# ---------------------------------------------------------------------------


def test_tools_bash_kind_loading_argv_expansion_real_capture_and_pause(tmp_path: Path):
    """R-BASH-004/1: TOOL_KINDS supports bash, tools.json loads kind=bash, and build_tool_argv runs real Bash."""
    from folio.tools import (
        TOOL_KINDS,
        ToolError,
        ToolSpec,
        ToolTarget,
        build_tool_argv,
        load_user_tools,
        run_tool_capture,
    )

    assert "bash" in TOOL_KINDS

    # Load kind="bash" spec from tools.json
    tools_file = tmp_path / "tools.json"
    tools_file.write_text(
        json.dumps(
            {
                "version": 1,
                "tools": [
                    {
                        "id": "bash-wc",
                        "label": "Line Count (Bash)",
                        "kind": "bash",
                        "mode": "capture",
                        "scope": "file",
                        "command": "wc -l",
                        "args": ["{path}"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded, err = load_user_tools(tools_file)
    assert err == ""
    assert len(loaded) == 1
    assert loaded[0].kind == "bash"
    assert loaded[0].load_profile is False

    f1 = tmp_path / "O'Brien $(id).txt"
    f2 = tmp_path / "second file.txt"
    f1.write_text("alpha\nbeta\n", encoding="utf-8")
    f2.write_text("gamma\n", encoding="utf-8")
    target = ToolTarget(path=str(f1), kind="file", directory=str(tmp_path), marked=(str(f1), str(f2)))

    # 1. Inline placeholder expansion executed end-to-end with real Linux Bash
    spec_inline = ToolSpec(
        id="bash-inline",
        label="Inline Print",
        kind="bash",
        mode="capture",
        command="printf '%s::%s' {path} {dir}",
        args=(),
    )
    argv_in, cwd_in = build_tool_argv(spec_inline, target)
    assert os.path.basename(argv_in[0]).casefold() in {"bash", "bash.exe", "wsl.exe"}
    assert argv_in[1] == "-c"
    assert cwd_in == str(tmp_path)
    res_in = run_tool_capture("Inline Print", argv_in, cwd_in)
    assert res_in.returncode == 0
    assert res_in.stdout == f"{f1}::{tmp_path}"

    # 2. Trailing spec.args expansion with POSIX quoting executed end-to-end
    spec_args = ToolSpec(
        id="bash-args",
        label="Print Marked",
        kind="bash",
        mode="capture",
        command="printf '%s\\n'",
        args=("{marked}",),
    )
    argv_args, cwd_args = build_tool_argv(spec_args, target)
    res_args = run_tool_capture("Print Marked", argv_args, cwd_args)
    assert res_args.returncode == 0
    assert res_args.stdout.splitlines() == [str(f1), str(f2)]

    # 3. Interactive mode with pause_on_exit appends Bash Enter prompt
    spec_pause = ToolSpec(
        id="bash-pause",
        label="Interactive Bash",
        kind="bash",
        mode="interactive",
        command="ls -la",
        args=(),
        pause_on_exit=True,
    )
    argv_pause, _ = build_tool_argv(spec_pause, target)
    assert "Press Enter to return to folio" in argv_pause[-1]
    assert "read -r _" in argv_pause[-1]

    # 4. Empty command, NUL byte, or invalid placeholder raises ToolError
    for bad_spec in (
        ToolSpec("bad-empty", "Empty", "bash", "capture", command="   ", args=()),
        ToolSpec("bad-nul", "NUL", "bash", "capture", command="echo a\x00b", args=()),
        ToolSpec("bad-idx", "BadIdx", "bash", "capture", command="echo {marked[9]}", args=()),
    ):
        with pytest.raises(ToolError) as exc_info:
            build_tool_argv(bad_spec, target)
        assert "unsupported" not in str(exc_info.value).lower()


def test_build_adhoc_bash_and_command_spec_bash_first_and_pwsh_fallback():
    """R-BASH-004/2: Ad-hoc command specs prefer Bash when available and fall back cleanly to PowerShell."""
    from folio.tools import ToolError, build_adhoc_bash_spec, build_adhoc_command_spec

    # build_adhoc_bash_spec variants (T-188)
    inline = build_adhoc_bash_spec("grep -n foo {path}", mode="capture")
    assert inline.id == "__adhoc_bash__"
    assert inline.kind == "bash"
    assert inline.mode == "capture"
    assert inline.command == "grep -n foo {path}"
    assert inline.args == ()
    assert inline.load_profile is False
    assert inline.pause_on_exit is False

    default_path = build_adhoc_bash_spec("wc -l", mode="capture", use_marked=False)
    assert default_path.args == ("{path}",)

    marked_spec = build_adhoc_bash_spec("wc -l", mode="interactive", use_marked=True)
    assert marked_spec.args == ("{marked}",)
    assert marked_spec.mode == "interactive"
    assert marked_spec.pause_on_exit is True

    with pytest.raises(ToolError):
        build_adhoc_bash_spec("   ")

    # build_adhoc_command_spec (T-189)
    # 1. Real Linux host default -> Bash
    auto_spec = build_adhoc_command_spec("ls -la", preferred_shell="bash", mode="capture")
    assert auto_spec.kind == "bash"
    assert auto_spec.id == "__adhoc_bash__"

    # 2. Operator prefers PowerShell -> pwsh_alias even when Bash exists
    pwsh_pref = build_adhoc_command_spec("Get-ChildItem", preferred_shell="powershell", mode="capture")
    assert pwsh_pref.kind == "pwsh_alias"
    assert pwsh_pref.id == "__adhoc_pwsh__"

    # 3. Bash unavailable -> automatic PowerShell fallback
    fallback = build_adhoc_command_spec(
        "Get-Item",
        preferred_shell="bash",
        mode="capture",
        platform_name="linux",
        which=lambda _: None,
        exists_fn=lambda _: False,
    )
    assert fallback.kind == "pwsh_alias"
    assert fallback.id == "__adhoc_pwsh__"

    # 4. Explicit backend parameter honored for bash and overridden by powershell preference
    from folio.bash_runner import BashBackend

    git_backend = BashBackend("git-bash", r"C:\Program Files\Git\bin\bash.exe", "GIT BASH")
    explicit_bash = build_adhoc_command_spec("ls -la", preferred_shell="bash", backend=git_backend)
    assert explicit_bash.kind == "bash"
    explicit_ps = build_adhoc_command_spec("ls -la", preferred_shell="powershell", backend=git_backend)
    assert explicit_ps.kind == "pwsh_alias"


def test_build_tool_argv_bash_wsl_quoting_and_missing_backend_error(monkeypatch: pytest.MonkeyPatch):
    """R-BASH-004/3: WSL bash_backend translates Windows paths in inline & trailing args; missing Bash raises ToolError."""
    from folio.bash_runner import BashBackend, to_wsl_path
    from folio.tools import ToolError, ToolSpec, ToolTarget, build_tool_argv

    wsl_backend = BashBackend("wsl", r"C:\Windows\System32\wsl.exe", "WSL")
    target = ToolTarget(
        path=r"C:\Proj\O'Brien.s19",
        kind="file",
        directory=r"C:\Proj",
        marked=(r"C:\Proj\O'Brien.s19", r"D:\Cal\v2.a2l"),
    )

    # Trailing spec.args with both a flag (-n) and {marked} Windows drive paths
    spec_args = ToolSpec(
        id="wsl-wc",
        label="WSL WC",
        kind="bash",
        mode="capture",
        command="wc",
        args=("-n", "{marked}"),
    )
    argv, returned_cwd = build_tool_argv(spec_args, target, bash_backend=wsl_backend)
    assert argv[0] == r"C:\Windows\System32\wsl.exe"
    assert argv[-4:-1] == ["--", "bash", "-c"]
    expected_wsl_cwd = to_wsl_path(returned_cwd)
    if expected_wsl_cwd.startswith("/"):
        assert argv[1:3] == ["--cd", expected_wsl_cwd]
    bash_expr = argv[-1]
    assert bash_expr == (
        f"wc -n {shlex.quote('/mnt/c/Proj/O\'Brien.s19')} {shlex.quote('/mnt/d/Cal/v2.a2l')}"
    )

    # Inline {dir} and {path} translated to /mnt/... for WSL
    spec_inline = ToolSpec(
        id="wsl-inline",
        label="WSL Inline",
        kind="bash",
        mode="capture",
        command="ls -la {dir} {path}",
        args=(),
    )
    argv_in, _ = build_tool_argv(spec_inline, target, bash_backend=wsl_backend)
    assert argv_in[-1] == (
        f"ls -la {shlex.quote('/mnt/c/Proj')} {shlex.quote('/mnt/c/Proj/O\'Brien.s19')}"
    )

    # Missing Bash backend raises ToolError
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LocalAppData", "SystemRoot", "WINDIR"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(os.path, "isfile", lambda _p: False)
    with pytest.raises(ToolError) as exc_info:
        build_tool_argv(spec_inline, target, platform_name="win32", which=lambda _: None)
    assert "unsupported" not in str(exc_info.value).lower()


def test_build_tool_argv_preserves_argv_pwsh_alias_and_ps1_with_bash_backend_kwarg(tmp_path: Path):
    """R-BASH-004/4: Existing argv, pwsh_alias, ps1, and unsupported-kind behavior stays intact."""
    from folio.tools import (
        ToolError,
        ToolSpec,
        ToolTarget,
        build_adhoc_pwsh_spec,
        build_tool_argv,
        ps_single_quote,
    )

    f1 = tmp_path / "O'Brien map.s19"
    f2 = tmp_path / "cal $v2.s19"
    f1.write_text("S0", encoding="utf-8")
    f2.write_text("S0", encoding="utf-8")
    target = ToolTarget(path=str(f1), kind="file", directory=str(tmp_path), marked=(str(f1), str(f2)))
    win_which = lambda name: r"C:\Program Files\PowerShell\7\pwsh.exe" if name == "pwsh.exe" else None

    # 1. Direct argv preserved
    spec_argv = ToolSpec("diff", "Diff", "argv", "detached", scope="marked", argv=("code", "--diff", "{marked[0]}", "{marked[1]}"))
    argv_res, cwd = build_tool_argv(spec_argv, target, bash_backend=None)
    assert argv_res == ["code", "--diff", str(f1), str(f2)]
    assert cwd == str(tmp_path)

    # 2. pwsh_alias with $PROFILE and interactive pause preserved
    adhoc_ps = build_adhoc_pwsh_spec("parse-s19", mode="interactive", use_marked=True)
    argv_ps, _ = build_tool_argv(adhoc_ps, target, platform_name="win32", which=win_which, bash_backend=None)
    assert argv_ps[0].endswith("pwsh.exe")
    assert "-NoProfile" not in argv_ps
    assert argv_ps[1:3] == ["-NoLogo", "-Command"]
    assert ps_single_quote(str(f1)) in argv_ps[3]
    assert ps_single_quote(str(f2)) in argv_ps[3]
    assert "Read-Host" in argv_ps[3]

    # 3. ps1 script preserved
    spec_ps1 = ToolSpec("pack", "Pack", "ps1", "capture", command=r"C:\Scripts\pack.ps1", args=("-In", "{path}"), load_profile=False)
    argv_ps1, _ = build_tool_argv(spec_ps1, target, platform_name="win32", which=win_which, bash_backend=None)
    assert "-NoProfile" in argv_ps1
    assert argv_ps1[-4:] == ["-File", r"C:\Scripts\pack.ps1", "-In", str(f1)]

    # 4. Unsupported kind still raises ToolError
    with pytest.raises(ToolError, match="Unsupported tool kind"):
        build_tool_argv(ToolSpec("bad", "Bad", "fish", "capture", command="ls"), target, bash_backend=None)


def test_build_tool_argv_bash_args_single_pass_wsl_composite_and_pause_newline(tmp_path: Path):
    """F-12 & F-16: Single-pass Bash spec.args avoids double expansion, translates composite WSL args, and separates interactive pause with newline."""
    from folio.bash_runner import BashBackend, detect_bash_backend
    from folio.tools import ToolSpec, ToolTarget, build_adhoc_bash_spec, build_tool_argv, run_tool_capture

    # F-12: path containing literal `{dir}` must not be re-expanded in spec.args
    tricky_dir = tmp_path / "dir_{dir}"
    tricky_dir.mkdir()
    note = tricky_dir / "note.txt"
    note.write_text("SAFE_CONTENT\n", encoding="utf-8")
    target = ToolTarget(path=str(note), kind="file", directory=str(tricky_dir), marked=(str(note),))
    backend = detect_bash_backend()
    assert backend is not None

    spec_cat = build_adhoc_bash_spec("cat", mode="capture")
    argv_cat, cwd_cat = build_tool_argv(spec_cat, target, bash_backend=backend)
    res_cat = run_tool_capture(spec_cat.label, argv_cat, cwd_cat)
    assert res_cat.returncode == 0
    assert res_cat.stdout == "SAFE_CONTENT\n"

    # F-12: composite WSL arg `--file={path}` translates Windows drive path cleanly (and quotes spaces)
    wsl_backend = BashBackend(kind="wsl", executable=r"C:\Windows\System32\wsl.exe", label="WSL")
    win_target = ToolTarget(
        path=r"C:\Users\dev\my file.txt",
        kind="file",
        directory=r"C:\Users\dev",
        marked=(r"C:\Users\dev\my file.txt",),
    )
    spec_wsl = ToolSpec("wsl-tool", "WSL Tool", "bash", "capture", command="tool", args=("--file={path}", "--name={name}"))
    argv_wsl, _ = build_tool_argv(spec_wsl, win_target, bash_backend=wsl_backend)
    assert "'--file=/mnt/c/Users/dev/my file.txt'" in argv_wsl[-1]
    assert "'--name=my file.txt'" in argv_wsl[-1]

    # F-16: interactive pause_on_exit works with trailing `;` and `# comment`
    for cmd_str in ("echo ok;", "echo ok # trailing comment"):
        spec_int = ToolSpec("pause-test", "Pause", "bash", "interactive", command=cmd_str, args=(), pause_on_exit=True)
        argv_int, cwd_int = build_tool_argv(spec_int, target, bash_backend=backend)
        res_int = run_tool_capture(spec_int.label, argv_int, cwd_int)
        assert res_int.returncode == 0
        assert "ok" in res_int.stdout
        assert "Press Enter to return to folio" in res_int.stdout


def test_bash_runner_prespawn_on_finish_no_deadlock_sigterm_trapped_child_and_path_hygiene(tmp_path: Path):
    """F-13, F-14, F-19: Pre-spawn on_finish releases lock, SIGTERM-trapped child is killed, and path/sentinel edge cases hold."""
    from folio.bash_runner import BashRunner, detect_bash_backend, from_msys_path, from_wsl_path, to_wsl_path

    backend = detect_bash_backend()
    assert backend is not None

    # F-19 & Windows Git Bash MSYS2 path translation
    assert to_wsl_path("//server/share") == ""
    assert from_wsl_path("/mnt/c\n") == "/mnt/c\n"
    assert from_wsl_path("/mnt/c/foo\n") == "/mnt/c/foo\n"
    assert from_msys_path("/c/Users/dev/sub") == r"C:\Users\dev\sub"
    assert from_msys_path("/c") == "C:\\"
    assert from_msys_path("/c/") == "C:\\"
    assert from_msys_path("/tmp/sub") == "/tmp/sub"
    assert from_msys_path("/c/sub\n") == "/c/sub\n"

    # F-19: multiline directory name does not leak sentinel text (POSIX only; NTFS forbids LF in filenames)
    if os.name != "nt":
        nl_dir = tmp_path / "dir_a\ndir_b"
        nl_dir.mkdir()
        r_nl = BashRunner()
        nl_chunks: list[str] = []
        res_nl = r_nl.run_command(
            backend,
            f"cd {shlex.quote(str(nl_dir))} && echo inside",
            str(tmp_path),
            generation=1,
            on_output=lambda _g, c: nl_chunks.append(c),
        )
        assert res_nl.returncode == 0
        assert res_nl.cwd == str(tmp_path)
        assert "__FOLIO_CWD_" not in "\n".join(nl_chunks)
        assert "__FOLIO_CWD_" not in r_nl.plain_history_text()

    # F-13: on_finish calling plain_history_text() on pre-spawn cancelled gen never deadlocks
    r_lock = BashRunner()
    r_lock.cancel(up_to_generation=5)
    lock_done = threading.Event()

    def _reentrant_finish(res):
        assert res.cancelled is True
        _ = r_lock.plain_history_text()
        lock_done.set()

    t_lock = threading.Thread(
        target=lambda: r_lock.run_command(backend, "echo nope", str(tmp_path), generation=5, on_finish=_reentrant_finish),
        daemon=True,
    )
    t_lock.start()
    assert lock_done.wait(timeout=2.0), "Pre-spawn on_finish deadlocked on BashRunner._lock"
    t_lock.join(timeout=2.0)
    assert not t_lock.is_alive()

    # F-14: descendant trapping SIGTERM (POSIX) or grandchild sleeper (Windows) is killed cleanly without pipe hang
    r_trap = BashRunner()
    pid_file = tmp_path / "trapped.pid"
    trap_done = threading.Event()
    trap_res: list[object] = []
    trap_cmd = (
        _sleeper_cmd(pid_file, seconds=15)
        if os.name == "nt"
        else f"(trap '' TERM; sleep 15 & echo $! > {shlex.quote(str(pid_file))}; wait)"
    )

    def _run_trapped():
        res = r_trap.run_command(
            backend,
            trap_cmd,
            str(tmp_path),
            generation=1,
        )
        trap_res.append(res)
        trap_done.set()

    t_trap = threading.Thread(target=_run_trapped, daemon=True)
    t_trap.start()
    child_pid: int | None = None
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not (pid_file.exists() and pid_file.read_text(encoding="utf-8").strip().isdigit()):
            time.sleep(0.03)
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        assert r_trap.cancel() is True
        assert trap_done.wait(timeout=4.0), "SIGKILL/taskkill escalation failed on descendant"
        t_trap.join(timeout=1.0)
        reap_deadline = time.monotonic() + 2.0
        alive = True
        while time.monotonic() < reap_deadline:
            if not _pid_is_live(child_pid):
                alive = False
                break
            time.sleep(0.03)
        assert not alive, f"Trapped grandchild PID {child_pid} survived BashRunner.cancel()"
    finally:
        _force_kill_pid(child_pid)
