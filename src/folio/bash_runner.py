"""Cross-platform Bash backend detection, safe POSIX quoting, ANSI sanitization, and streaming runner."""
from __future__ import annotations

import codecs
from collections import deque
from dataclasses import dataclass
import os
from pathlib import PurePosixPath, PureWindowsPath
import re
import secrets
import shlex
import signal
import subprocess
import sys
import threading
import time
from typing import Callable, Literal, Mapping, Sequence
import shutil

from folio.fs_safe import safe_is_dir

MAX_SCROLLBACK_LINES = 2000
MAX_LINE_BYTES = 16 * 1024
MAX_OUTPUT_LINES_PER_RUN = 10_000
OUTPUT_BATCH_LINES = 64
OUTPUT_BATCH_INTERVAL_S = 0.04

_WIN_STUB_MARKERS = ("\\system32\\", "\\syswow64\\", "\\sysnative\\", "\\windowsapps\\")
_WIN_DRIVE_RE = re.compile(r"^(?:\\\\\?\\)?([A-Za-z]):(?:[\\/](.*))?$")
_WSL_MNT_RE = re.compile(r"^/mnt/([A-Za-z])(?:/(.*))?\Z")
_MSYS_DRIVE_RE = re.compile(r"^/([A-Za-z])(?:/(.*))?\Z")
_PLACEHOLDER_RE = re.compile(r"\{(?:path|dir|name|stem|marked|marked\[([^\]]*)\])\}")

# Multi-stage CWE-150 ANSI sanitization regexes (linear-time, no catastrophic backtracking)
_ANSI_STRING_SEQ_RE = re.compile(
    r"(?:\x1b[\]PX^_]|[\x90\x98\x9d\x9e\x9f])"
    r"[^\x07\x1b\x9c]*(?:\x1b(?!\\)[^\x07\x1b\x9c]*)*"
    r"(?:\x07|\x1b\\|\x9c|$)"
)
_ESC_OR_CSI_RE = re.compile(
    r"(?P<csi>(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~])"
    r"|(?P<inc_csi>(?:\x1b\[|\x9b)[0-?]*[ -/]*(?![@-~]))"
    r"|(?P<esc_seq>\x1b[ -/]*[0-~])"
    r"|(?P<esc_lone>\x1b)"
)
_SAFE_SGR_RE = re.compile(r"^\x1b\[[0-9;:]{0,64}m$")
_CTRL_STRIP_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1a\x1c-\x1f\x7f-\x9f]")


@dataclass(frozen=True, slots=True)
class BashBackend:
    """Detected Bash executable and backend kind."""

    kind: Literal["git-bash", "wsl", "posix-bash"]
    executable: str
    label: str  # "GIT BASH" | "WSL" | "BASH"


@dataclass(frozen=True, slots=True)
class BashRunResult:
    """Final outcome of a single BashRunner command invocation."""

    generation: int
    command: str
    returncode: int
    cwd: str
    start_cwd: str = ""
    cancelled: bool = False
    error: str = ""


def _env_get(env_map: Mapping[str, str], key: str) -> str:
    val = env_map.get(key)
    if val:
        return val
    low = key.casefold()
    for k, v in env_map.items():
        if k.casefold() == low and v:
            return v
    return ""


def _is_windows_stub_bash(path: str) -> bool:
    norm = path.replace("/", "\\").casefold()
    return any(marker in norm for marker in _WIN_STUB_MARKERS)


def _safe_exists(exists_fn: Callable[[str], bool], candidate: str) -> bool:
    if not candidate:
        return False
    try:
        return bool(exists_fn(candidate))
    except OSError:
        return False


def _is_wsl_exe(executable: str) -> bool:
    base = executable.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return base in {"wsl.exe", "wsl"}


def detect_bash_backend(
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
    env: Mapping[str, str] | None = None,
    exists_fn: Callable[[str], bool] | None = None,
) -> BashBackend | None:
    """Detect Git Bash -> WSL on Windows or POSIX bash on Linux/macOS; return None if absent."""
    plat = sys.platform if platform_name is None else platform_name
    which_fn = shutil.which if which is None else which
    env_map = os.environ if env is None else env
    exists = os.path.isfile if exists_fn is None else exists_fn

    if plat == "win32":
        git_candidates: list[str] = []
        seen: set[str] = set()

        def _add_candidate(base: str, rel: str) -> None:
            if not base:
                return
            full = base.rstrip("\\/") + "\\" + rel
            key = full.replace("/", "\\").casefold()
            if key not in seen:
                seen.add(key)
                git_candidates.append(full)

        for env_key in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            root = _env_get(env_map, env_key)
            _add_candidate(root, r"Git\bin\bash.exe")
            _add_candidate(root, r"Git\usr\bin\bash.exe")
        local_app = _env_get(env_map, "LocalAppData")
        _add_candidate(local_app, r"Programs\Git\bin\bash.exe")
        _add_candidate(local_app, r"Programs\Git\usr\bin\bash.exe")

        for cand in git_candidates:
            if _safe_exists(exists, cand):
                return BashBackend(kind="git-bash", executable=cand, label="GIT BASH")

        for name in ("bash.exe", "bash"):
            try:
                found = which_fn(name)
            except OSError:
                found = None
            if found and not _is_windows_stub_bash(found):
                return BashBackend(kind="git-bash", executable=found, label="GIT BASH")

        try:
            wsl_which = which_fn("wsl.exe")
        except OSError:
            wsl_which = None
        if wsl_which:
            return BashBackend(kind="wsl", executable=wsl_which, label="WSL")

        sys_root = _env_get(env_map, "SystemRoot") or _env_get(env_map, "WINDIR") or r"C:\Windows"
        for rel in (r"System32\wsl.exe", r"System32\bash.exe"):
            cand = sys_root.rstrip("\\/") + "\\" + rel
            if _safe_exists(exists, cand):
                return BashBackend(kind="wsl", executable=cand, label="WSL")
        return None

    try:
        posix_found = which_fn("bash")
    except OSError:
        posix_found = None
    if posix_found:
        return BashBackend(kind="posix-bash", executable=posix_found, label="BASH")

    for cand in ("/bin/bash", "/usr/bin/bash"):
        if _safe_exists(exists, cand):
            return BashBackend(kind="posix-bash", executable=cand, label="BASH")
    return None


def to_wsl_path(win_path: str) -> str:
    """Translate Windows drive paths (and \\\\?\\ prefix) to /mnt/<drive>/...; reject UNC/device/relative/NUL."""
    if not win_path or not win_path.strip():
        return ""
    if "\x00" in win_path or "\r" in win_path or "\n" in win_path:
        return ""
    if win_path.startswith("//"):
        return ""
    if win_path.startswith("/"):
        return win_path
    m = _WIN_DRIVE_RE.match(win_path)
    if not m:
        return ""
    drive = m.group(1).lower()
    rest = m.group(2)
    if not rest:
        return f"/mnt/{drive}"
    posix_rest = "/".join(part for part in rest.replace("\\", "/").split("/") if part)
    if not posix_rest:
        return f"/mnt/{drive}"
    return f"/mnt/{drive}/{posix_rest}"


def from_wsl_path(wsl_path: str) -> str:
    """Translate single-letter /mnt/<drive>/... paths back to <DRIVE>:\\...; leave other paths untouched."""
    if not wsl_path or "\x00" in wsl_path or "\r" in wsl_path or "\n" in wsl_path:
        return wsl_path
    m = _WSL_MNT_RE.match(wsl_path)
    if not m:
        return wsl_path
    drive = m.group(1).upper()
    rest = (m.group(2) or "").strip("/")
    if not rest:
        return f"{drive}:\\"
    win_rest = "\\".join(part for part in rest.split("/") if part)
    return f"{drive}:\\{win_rest}" if win_rest else f"{drive}:\\"


def from_msys_path(msys_path: str) -> str:
    """Translate Git Bash / MSYS2 `/<drive>/...` paths back to `<DRIVE>:\\...`; leave regular POSIX paths untouched."""
    if not msys_path or "\x00" in msys_path or "\r" in msys_path or "\n" in msys_path:
        return msys_path
    m = _MSYS_DRIVE_RE.match(msys_path)
    if not m:
        return msys_path
    drive = m.group(1).upper()
    rest = (m.group(2) or "").strip("/")
    if not rest:
        return f"{drive}:\\"
    win_rest = "\\".join(part for part in rest.split("/") if part)
    return f"{drive}:\\{win_rest}" if win_rest else f"{drive}:\\"


def _looks_windows_path(value: str) -> bool:
    return bool(_WIN_DRIVE_RE.match(value)) or value.startswith("\\\\") or ("\\" in value)


def expand_bash_placeholders(
    cmd: str,
    *,
    path: str = "",
    dir_path: str = "",
    marked: Sequence[str] = (),
    backend_kind: str = "posix-bash",
) -> str:
    """Single-pass POSIX-quoted expansion of {path}, {dir}, {name}, {stem}, {marked}, and {marked[i]}."""
    if "\x00" in cmd or "\x00" in path or "\x00" in dir_path:
        raise ValueError("Bash command or path cannot contain a NUL character")
    for item in marked:
        if "\x00" in item:
            raise ValueError("Marked path cannot contain a NUL character")

    if not path:
        name_val, stem_val = "", ""
    elif backend_kind in {"git-bash", "wsl"} or _looks_windows_path(path):
        wp = PureWindowsPath(path)
        name_val = wp.name or path
        stem_val = wp.stem or name_val
    else:
        pp = PurePosixPath(path)
        name_val = pp.name or path
        stem_val = pp.stem or name_val

    def _prep(value: str) -> str:
        if backend_kind == "wsl" and value:
            translated = to_wsl_path(value)
            if translated:
                return translated
        return value

    def _replace(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok == "{path}":
            return shlex.quote(_prep(path))
        if tok == "{dir}":
            return shlex.quote(_prep(dir_path))
        if tok == "{name}":
            return shlex.quote(name_val)
        if tok == "{stem}":
            return shlex.quote(stem_val)
        if tok == "{marked}":
            if not marked:
                raise ValueError("No marked items available for {marked}")
            return " ".join(shlex.quote(_prep(item)) for item in marked)
        raw_idx = match.group(1)
        if raw_idx is None or not raw_idx.isascii() or not raw_idx.isdigit():
            raise ValueError(f"Invalid marked index placeholder: {tok}")
        idx = int(raw_idx)
        if idx < 0 or idx >= len(marked):
            raise ValueError(f"Marked index out of bounds: {tok}")
        return shlex.quote(_prep(marked[idx]))

    return _PLACEHOLDER_RE.sub(_replace, cmd)


def sanitize_bash_ansi(text: str) -> str:
    """Strip OSC/DCS/SOS/PM/APC, 8-bit CSI, non-SGR CSI, charset/incomplete ESC, and C0/C1 controls; keep bounded 7-bit SGR."""
    if not text:
        return ""
    out = text.replace("\r\n", "\n").replace("\r", "")
    out = _ANSI_STRING_SEQ_RE.sub("", out)

    def _filter_esc(match: re.Match[str]) -> str:
        csi = match.group("csi")
        if csi is not None and _SAFE_SGR_RE.match(csi):
            return csi
        return ""

    out = _ESC_OR_CSI_RE.sub(_filter_esc, out)
    out = _CTRL_STRIP_RE.sub("", out)
    return out


def build_bash_command_argv(backend: BashBackend, command: str, cwd: str = "") -> list[str]:
    """Build explicit argv list for git-bash, wsl, or posix-bash (never shell=True)."""
    if "\x00" in command or "\x00" in cwd:
        raise ValueError("Bash command or working directory cannot contain a NUL character")
    if backend.kind == "wsl":
        if _is_wsl_exe(backend.executable):
            wsl_cwd = to_wsl_path(cwd) if cwd else ""
            if wsl_cwd.startswith("/") and "\r" not in wsl_cwd and "\n" not in wsl_cwd and "\x00" not in wsl_cwd:
                return [backend.executable, "--cd", wsl_cwd, "--", "bash", "-c", command]
            return [backend.executable, "--", "bash", "-c", command]
        return [backend.executable, "-c", command]
    return [backend.executable, "-c", command]


def build_interactive_argv(backend: BashBackend, cwd: str = "") -> list[str]:
    """Build explicit argv list for fullscreen interactive Bash handoff via app.suspend()."""
    if "\x00" in cwd:
        raise ValueError("Working directory cannot contain a NUL character")
    if backend.kind == "wsl":
        if _is_wsl_exe(backend.executable):
            wsl_cwd = to_wsl_path(cwd) if cwd else ""
            if wsl_cwd.startswith("/") and "\r" not in wsl_cwd and "\n" not in wsl_cwd and "\x00" not in wsl_cwd:
                return [backend.executable, "--cd", wsl_cwd]
        return [backend.executable]
    return [backend.executable, "-i"]


def _terminate_process_tree(proc: subprocess.Popen[bytes]) -> bool:
    """Terminate a child process and its descendants cleanly across POSIX and Windows."""
    if proc.poll() is not None:
        return False
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=2.0,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.25)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass
        return True

    # POSIX: signal entire process group created via start_new_session=True
    pgid: int | None = None
    try:
        pgid = os.getpgid(proc.pid)
    except (ProcessLookupError, PermissionError, OSError):
        pgid = None

    if pgid is not None:
        try:
            os.killpg(pgid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.terminate()
            except OSError:
                pass
    else:
        try:
            proc.terminate()
        except OSError:
            pass

    deadline = time.monotonic() + 0.25
    try:
        proc.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        pass

    # If the parent shell exited quickly on SIGTERM, check whether any descendant
    # in the process group trapped/ignored SIGTERM and is still holding stdout open.
    group_alive = False
    if pgid is not None:
        while True:
            try:
                os.killpg(pgid, 0)
            except ProcessLookupError:
                group_alive = False
                break
            except PermissionError:
                group_alive = False
                break
            except OSError:
                group_alive = False
                break
            group_alive = True
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            time.sleep(min(0.02, rem))

    if proc.poll() is None or group_alive:
        if pgid is not None:
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass
    return True


def _strip_sgr_plain(sanitized: str) -> str:
    return _ESC_OR_CSI_RE.sub("", sanitized)


class BashRunner:
    """Thread-safe streaming Bash subprocess runner with EXIT-trap CWD tracking and process-group cancel."""

    def __init__(self, *, max_scrollback: int = MAX_SCROLLBACK_LINES) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._active_gen: int = 0
        self._cancel_before_gen: int = 0
        self._scrollback: deque[str] = deque(maxlen=max(1, max_scrollback))

    def plain_history_text(self) -> str:
        with self._lock:
            return "\n".join(self._scrollback)

    def clear_scrollback(self) -> None:
        with self._lock:
            self._scrollback.clear()

    def run_command(
        self,
        backend: BashBackend,
        command: str,
        cwd: str,
        generation: int,
        *,
        on_output: Callable[[int, str], None] | None = None,
        on_finish: Callable[[BashRunResult], None] | None = None,
    ) -> BashRunResult:
        """Execute `command` via argv-list Popen, streaming sanitized output and tracking cwd via EXIT trap."""
        start_cwd = cwd or ""
        cancelled_early: BashRunResult | None = None
        with self._lock:
            if generation <= self._cancel_before_gen:
                cancelled_early = BashRunResult(
                    generation=generation,
                    command=command,
                    returncode=-1,
                    cwd=start_cwd,
                    start_cwd=start_cwd,
                    cancelled=True,
                )
            else:
                self._active_gen = max(self._active_gen, generation)
        if cancelled_early is not None:
            if on_finish is not None:
                on_finish(cancelled_early)
            return cancelled_early

        sentinel = f"__FOLIO_CWD_{secrets.token_hex(8)}__"
        sentinel_re = re.compile(re.escape(sentinel) + r":([^\r\n]*):" + re.escape(sentinel))
        if backend.kind == "git-bash":
            pwd_expr = '__p="$(builtin pwd -W 2>/dev/null || builtin printf \'%s\' "$PWD")"'
        else:
            pwd_expr = '__p="$PWD"'
        wrapped = (
            f"__folio_emit_cwd() {{ local __ec=$?; local __p; {pwd_expr}; "
            f"case \"$__p\" in *$'\\n'*|*$'\\r'*) ;; *) "
            f"builtin printf '\\n%s:%s:%s\\n' '{sentinel}' \"$__p\" '{sentinel}';; esac; exit $__ec; }}\n"
            f"trap __folio_emit_cwd EXIT\n"
            f"{command}\n"
        )

        try:
            argv = build_bash_command_argv(backend, wrapped, cwd=start_cwd)
        except ValueError as exc:
            res = BashRunResult(
                generation=generation,
                command=command,
                returncode=-1,
                cwd=start_cwd,
                start_cwd=start_cwd,
                error=str(exc),
            )
            if on_finish is not None:
                on_finish(res)
            return res

        popen_kwargs: dict[str, object] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "shell": False,
        }
        if backend.kind == "wsl":
            if start_cwd and safe_is_dir(start_cwd):
                popen_kwargs["cwd"] = start_cwd
        elif start_cwd:
            popen_kwargs["cwd"] = start_cwd

        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True

        proc: subprocess.Popen[bytes] | None = None
        captured_pwd: str | None = None
        cancelled = False
        error_msg = ""
        returncode = -1
        batch: list[str] = []
        last_flush = time.monotonic()
        emitted_lines = 0
        cap_notified = False
        pending_blank = False

        def _flush_batch(*, force: bool = False) -> None:
            nonlocal last_flush
            if not batch:
                return
            now = time.monotonic()
            if force or len(batch) >= OUTPUT_BATCH_LINES or (now - last_flush) >= OUTPUT_BATCH_INTERVAL_S:
                chunk = "\n".join(batch)
                batch.clear()
                last_flush = now
                if on_output is not None:
                    on_output(generation, chunk)

        def _emit_line(raw_line: str) -> None:
            nonlocal emitted_lines, cap_notified
            if emitted_lines >= MAX_OUTPUT_LINES_PER_RUN:
                if not cap_notified:
                    cap_notified = True
                    note = f"… [output truncated: cap reached at {MAX_OUTPUT_LINES_PER_RUN} lines]"
                    with self._lock:
                        self._scrollback.append(note)
                    batch.append(note)
                    _flush_batch(force=True)
                return
            sanitized = sanitize_bash_ansi(raw_line)
            plain = _strip_sgr_plain(sanitized)
            with self._lock:
                self._scrollback.append(plain)
            emitted_lines += 1
            batch.append(sanitized)
            _flush_batch(force=False)

        def _handle_decoded_line(text_line: str) -> None:
            nonlocal captured_pwd, pending_blank
            m = sentinel_re.search(text_line)
            if m is not None:
                captured_pwd = m.group(1)
                prefix = text_line[: m.start()]
                pending_blank = False
                if prefix:
                    _emit_line(prefix)
                return
            if pending_blank:
                _emit_line("")
                pending_blank = False
            if text_line == "":
                pending_blank = True
            else:
                _emit_line(text_line)

        try:
            proc = subprocess.Popen(argv, **popen_kwargs)  # type: ignore[arg-type]
            with self._lock:
                if generation <= self._cancel_before_gen:
                    cancelled = True
                else:
                    self._proc = proc
            if cancelled:
                _terminate_process_tree(proc)
            else:
                stdout_pipe = proc.stdout
                if stdout_pipe is not None:
                    decoder = codecs.getincrementaldecoder("utf-8")("replace")
                    while True:
                        raw = stdout_pipe.readline(MAX_LINE_BYTES)
                        if not raw:
                            tail = decoder.decode(b"", final=True)
                            if tail:
                                _handle_decoded_line(tail.rstrip("\r\n"))
                            break
                        truncated = False
                        if len(raw) >= MAX_LINE_BYTES and not raw.endswith(b"\n"):
                            truncated = True
                            while True:
                                extra = stdout_pipe.readline(MAX_LINE_BYTES)
                                if not extra or extra.endswith(b"\n"):
                                    break
                        decoded = decoder.decode(raw, final=False)
                        if truncated:
                            decoded += decoder.decode(b"", final=True)
                            decoder.reset()
                            decoded = decoded.rstrip("\r\n") + " … [line truncated]"
                        else:
                            decoded = decoded.rstrip("\r\n")
                        _handle_decoded_line(decoded)
                if pending_blank and captured_pwd is None:
                    _emit_line("")
                    pending_blank = False
                _flush_batch(force=True)
                returncode = proc.wait()
        except (OSError, ValueError) as exc:
            error_msg = str(exc)
            returncode = -1
        finally:
            if proc is not None:
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
                if proc.poll() is None:
                    _terminate_process_tree(proc)
                else:
                    try:
                        proc.wait(timeout=0.5)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            with self._lock:
                if self._proc is proc:
                    self._proc = None
                if generation <= self._cancel_before_gen:
                    cancelled = True

        resolved_cwd = start_cwd
        if captured_pwd:
            cand = captured_pwd
            if backend.kind == "wsl" and (_looks_windows_path(start_cwd) or os.name == "nt"):
                cand = from_wsl_path(cand)
            elif backend.kind == "git-bash" and (_looks_windows_path(start_cwd) or os.name == "nt"):
                cand = os.path.normpath(from_msys_path(cand))
            if safe_is_dir(cand):
                resolved_cwd = cand

        res = BashRunResult(
            generation=generation,
            command=command,
            returncode=returncode,
            cwd=resolved_cwd,
            start_cwd=start_cwd,
            cancelled=cancelled,
            error=error_msg,
        )
        if on_finish is not None:
            on_finish(res)
        return res

    def cancel(self, *, up_to_generation: int | None = None) -> bool:
        """Cancel the active Bash process group cleanly (never blocking under lock)."""
        with self._lock:
            target_gen = self._active_gen if up_to_generation is None else max(up_to_generation, self._active_gen)
            self._cancel_before_gen = max(self._cancel_before_gen, target_gen)
            proc = self._proc
        if proc is None:
            return False
        return _terminate_process_tree(proc)
