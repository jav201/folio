"""Configurable external tool, script & Windows PowerShell alias launcher (`FOLIO_HOME/tools.json`)."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Callable, Sequence

from folio.bash_runner import (
    BashBackend,
    _PLACEHOLDER_RE as _BASH_PLACEHOLDER_RE,
    _looks_windows_path,
    build_bash_command_argv,
    detect_bash_backend,
    expand_bash_placeholders,
    to_wsl_path,
)
from folio.bookmarks import default_config_dir

TOOL_KINDS = ("argv", "pwsh_alias", "ps1", "bash")
_UNSET: object = object()
TOOL_MODES = ("detached", "capture", "interactive")
TOOL_SCOPES = ("any", "file", "folder", "marked")
MAX_CAPTURE_CHARS = 64 * 1024
_PLACEHOLDER_TOKENS = ("{path}", "{dir}", "{name}", "{stem}", "{marked}", "{marked[")


class ToolError(RuntimeError):
    """Raised when a configured tool cannot be resolved or launched safely."""


@dataclass(frozen=True, slots=True)
class ToolTarget:
    """Snapshot of the selected item, parent directory, and cross-folder marked queue."""

    path: str
    kind: str  # "file" | "folder"
    directory: str
    marked: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return Path(self.path).name or self.path

    @property
    def stem(self) -> str:
        return Path(self.path).stem or self.name

    @property
    def suffix(self) -> str:
        return Path(self.path).suffix.lower()

    @property
    def effective_items(self) -> tuple[str, ...]:
        return self.marked if self.marked else ((self.path,) if self.path else ())


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Definition of a built-in or user-configured tool, script, or PowerShell alias."""

    id: str
    label: str
    kind: str  # "argv" | "pwsh_alias" | "ps1"
    mode: str  # "detached" | "capture" | "interactive"
    scope: str = "any"  # "any" | "file" | "folder" | "marked"
    extensions: tuple[str, ...] = ()
    argv: tuple[str, ...] = ()
    command: str = ""
    args: tuple[str, ...] = ("{path}",)
    load_profile: bool = True
    pause_on_exit: bool = False
    builtin: bool = False
    description: str = ""


@dataclass(frozen=True, slots=True)
class CommandRunResult:
    """Captured output and exit status from running a tool in `capture` mode."""

    tool_label: str
    argv: tuple[str, ...]
    cwd: str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str = ""


def default_tools_path() -> Path:
    return default_config_dir() / "tools.json"


def ps_single_quote(value: str) -> str:
    """Escape a string as a PowerShell single-quoted literal (no $ or backtick expansion)."""
    if "\0" in value:
        raise ToolError("Argument cannot contain a NUL character")
    return "'" + value.replace("'", "''") + "'"


def detect_pwsh(
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
) -> str | None:
    """Locate PowerShell 7 (`pwsh`) first, falling back to Windows PowerShell (`powershell.exe`)."""
    plat = sys.platform if platform_name is None else platform_name
    which_fn = shutil.which if which is None else which
    candidates = ("pwsh.exe", "pwsh", "powershell.exe") if plat == "win32" else ("pwsh",)
    for name in candidates:
        found = which_fn(name)
        if found:
            return found
    return None


def _expand_token(token: str, target: ToolTarget) -> list[str]:
    """Expand placeholder tokens safely; `{marked}` expands into one argv item per path."""
    if token == "{marked}":
        items = target.effective_items
        if not items:
            raise ToolError("No files or folders selected or marked")
        return list(items)

    out = token
    if "{marked[" in out:
        items = target.effective_items
        for idx in range(len(items)):
            out = out.replace(f"{{marked[{idx}]}}", items[idx])
        if "{marked[" in out:
            raise ToolError("Not enough marked items for this tool")

    out = (
        out.replace("{path}", target.path)
        .replace("{dir}", target.directory)
        .replace("{name}", target.name)
        .replace("{stem}", target.stem)
    )
    if "\0" in out:
        raise ToolError("Expanded argument contains an invalid NUL character")
    return [out]


def _expand_tokens(tokens: Sequence[str], target: ToolTarget) -> list[str]:
    result: list[str] = []
    for tok in tokens:
        result.extend(_expand_token(tok, target))
    return result


def matches_target(spec: ToolSpec, target: ToolTarget) -> bool:
    """Return True if `spec` applies to the current selection and marked queue."""
    if spec.scope == "file" and target.kind != "file":
        return False
    if spec.scope == "folder" and target.kind != "folder":
        return False
    if spec.scope == "marked" and len(target.marked) == 0:
        return False
    if "{marked[1]}" in " ".join(spec.argv) or "{marked[1]}" in " ".join(spec.args):
        if len(target.marked) < 2:
            return False
    if spec.extensions:
        if target.kind != "file":
            return False
        if target.suffix not in spec.extensions:
            return False
    return True


def _has_placeholders(text: str) -> bool:
    return any(tok in text for tok in _PLACEHOLDER_TOKENS)


def _expand_pwsh_command_inline(command: str, target: ToolTarget) -> str:
    """Substitute `{path}`, `{dir}`, `{name}`, `{stem}`, `{marked}` inline using single-quoted PS literals."""
    if "\0" in command:
        raise ToolError("PowerShell command cannot contain a NUL character")
    out = command
    if "{marked}" in out:
        items = target.effective_items
        if not items:
            raise ToolError("No files or folders selected or marked")
        out = out.replace("{marked}", " ".join(ps_single_quote(p) for p in items))
    if "{marked[" in out:
        items = target.effective_items
        for idx in range(len(items)):
            out = out.replace(f"{{marked[{idx}]}}", ps_single_quote(items[idx]))
        if "{marked[" in out:
            raise ToolError("Not enough marked items for this command")
    if "{path}" in out:
        out = out.replace("{path}", ps_single_quote(target.path))
    if "{dir}" in out:
        out = out.replace("{dir}", ps_single_quote(target.directory))
    if "{name}" in out:
        out = out.replace("{name}", ps_single_quote(target.name))
    if "{stem}" in out:
        out = out.replace("{stem}", ps_single_quote(target.stem))
    return out


def _expand_bash_tool_args(
    args: Sequence[str],
    target: ToolTarget,
    backend_kind: str,
) -> list[str]:
    """Single-pass POSIX-quoted expansion for `kind='bash'` trailing `spec.args` (WSL-aware)."""
    items = target.effective_items
    if "\0" in target.path or "\0" in target.directory or any("\0" in p for p in items):
        raise ToolError("Bash tool path cannot contain a NUL character")

    if not target.path:
        name_val, stem_val = "", ""
    elif backend_kind in {"git-bash", "wsl"} or _looks_windows_path(target.path):
        wp = PureWindowsPath(target.path)
        name_val = wp.name or target.path
        stem_val = wp.stem or name_val
    else:
        pp = PurePosixPath(target.path)
        name_val = pp.name or target.path
        stem_val = pp.stem or name_val

    def _prep(value: str) -> str:
        if backend_kind == "wsl" and value:
            translated = to_wsl_path(value)
            if translated:
                return translated
        return value

    def _replace_raw(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok == "{path}":
            return _prep(target.path)
        if tok == "{dir}":
            return _prep(target.directory)
        if tok == "{name}":
            return name_val
        if tok == "{stem}":
            return stem_val
        if tok == "{marked}":
            if not items:
                raise ToolError("No files or folders selected or marked")
            return " ".join(_prep(p) for p in items)
        raw_idx = match.group(1)
        if raw_idx is None or not raw_idx.isascii() or not raw_idx.isdigit():
            raise ToolError(f"Invalid marked index placeholder: {tok}")
        idx = int(raw_idx)
        if idx < 0 or idx >= len(items):
            raise ToolError(f"Not enough marked items for this tool ({tok})")
        return _prep(items[idx])

    quoted: list[str] = []
    for arg in args:
        if "\0" in arg:
            raise ToolError("Bash tool argument cannot contain a NUL character")
        if arg == "{marked}":
            if not items:
                raise ToolError("No files or folders selected or marked")
            quoted.extend(shlex.quote(_prep(p)) for p in items)
        else:
            expanded = _BASH_PLACEHOLDER_RE.sub(_replace_raw, arg)
            if "\0" in expanded:
                raise ToolError("Expanded argument contains an invalid NUL character")
            quoted.append(shlex.quote(expanded))
    return quoted


def build_tool_argv(
    spec: ToolSpec,
    target: ToolTarget,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
    bash_backend: BashBackend | None | object = _UNSET,
) -> tuple[list[str], str]:
    """Build an argv-list command and working directory for `spec` (never shell=True)."""
    if spec.kind not in TOOL_KINDS:
        raise ToolError(f"Unsupported tool kind: {spec.kind}")
    cwd = target.directory if target.directory and os.path.isdir(target.directory) else os.getcwd()

    if spec.kind == "argv":
        if not spec.argv:
            raise ToolError(f"Tool '{spec.label}' has an empty argv list")
        expanded = _expand_tokens(spec.argv, target)
        expanded[0] = os.path.expandvars(os.path.expanduser(expanded[0]))
        return (expanded, cwd)

    if spec.kind == "bash":
        if bash_backend is _UNSET or (bash_backend is None and (platform_name is not None or which is not None)):
            backend = detect_bash_backend(platform_name=platform_name, which=which)
        else:
            backend = bash_backend if isinstance(bash_backend, BashBackend) else None
        if backend is None:
            raise ToolError("Bash (Git Bash / WSL / bash) not found on this host")
        raw_cmd = spec.command.strip()
        if not raw_cmd or "\0" in raw_cmd:
            raise ToolError(f"Tool '{spec.label}' has an empty Bash command")
        try:
            cmd_part = expand_bash_placeholders(
                raw_cmd,
                path=target.path,
                dir_path=target.directory,
                marked=target.effective_items,
                backend_kind=backend.kind,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        quoted_parts = _expand_bash_tool_args(spec.args, target, backend.kind) if spec.args else []
        bash_expr = f"{cmd_part} {' '.join(quoted_parts)}".strip()
        if spec.mode == "interactive" and spec.pause_on_exit:
            bash_expr += "\n__folio_ec=$?; printf '\\nPress Enter to return to folio...'; read -r _ || true; exit $__folio_ec"
        try:
            argv = build_bash_command_argv(backend, bash_expr, cwd=cwd)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return (argv, cwd)

    pwsh = detect_pwsh(platform_name=platform_name, which=which)
    if not pwsh:
        raise ToolError("PowerShell (pwsh / powershell.exe) not found on PATH")

    if spec.kind == "ps1":
        raw_script = spec.command.strip()
        if not raw_script or "\0" in raw_script:
            raise ToolError(f"Tool '{spec.label}' is missing a valid .ps1 script path")
        script_path = os.path.expandvars(os.path.expanduser(raw_script))
        expanded_args = _expand_tokens(spec.args, target)
        argv = [pwsh, "-NoLogo"]
        if not spec.load_profile:
            argv.append("-NoProfile")
        argv.extend(["-ExecutionPolicy", "Bypass", "-File", script_path, *expanded_args])
        return (argv, cwd)

    # kind == "pwsh_alias": runs a PowerShell $PROFILE alias, function, or pipeline safely
    raw_cmd = spec.command.strip()
    if not raw_cmd or "\0" in raw_cmd:
        raise ToolError(f"Tool '{spec.label}' has an empty PowerShell command")
    cmd_part = _expand_pwsh_command_inline(raw_cmd, target) if _has_placeholders(raw_cmd) else raw_cmd
    expanded_args = _expand_tokens(spec.args, target) if spec.args else []
    quoted_args = " ".join(ps_single_quote(a) for a in expanded_args)
    ps_expr = f"{cmd_part} {quoted_args}".strip()
    if spec.mode == "interactive" and spec.pause_on_exit:
        ps_expr += "; Write-Host ''; Read-Host 'Press Enter to return to folio'"
    argv = [pwsh, "-NoLogo"]
    if not spec.load_profile:
        argv.append("-NoProfile")
    argv.extend(["-Command", ps_expr])
    return (argv, cwd)


def build_adhoc_bash_spec(command_text: str, *, mode: str = "capture", use_marked: bool = False) -> ToolSpec:
    """Create an on-the-fly ToolSpec for running a Bash command or pipeline safely."""
    cleaned = command_text.strip()
    if not cleaned:
        raise ToolError("Enter a Bash command")
    if "\0" in cleaned:
        raise ToolError("Bash command cannot contain a NUL character")
    inline = _has_placeholders(cleaned)
    return ToolSpec(
        id="__adhoc_bash__",
        label=f"Bash: {cleaned}",
        kind="bash",
        mode=mode if mode in {"capture", "interactive"} else "capture",
        scope="any",
        command=cleaned,
        args=() if inline else (("{marked}",) if use_marked else ("{path}",)),
        load_profile=False,
        pause_on_exit=(mode == "interactive"),
        description="Inline placeholders expanded" if inline else "Ad-hoc Bash command",
    )


def build_adhoc_command_spec(
    command_text: str,
    *,
    preferred_shell: str = "bash",
    mode: str = "capture",
    use_marked: bool = False,
    backend: BashBackend | None | object = _UNSET,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
    exists_fn: Callable[[str], bool] | None = None,
) -> ToolSpec:
    """Select Bash ToolSpec by default when Bash is available, falling back cleanly to PowerShell."""
    pref = (preferred_shell or "bash").strip().lower()
    if pref == "bash":
        if backend is _UNSET or (
            backend is None and (platform_name is not None or which is not None or exists_fn is not None)
        ):
            resolved = detect_bash_backend(platform_name=platform_name, which=which, exists_fn=exists_fn)
        else:
            resolved = backend if isinstance(backend, BashBackend) else None
        if resolved is not None:
            return build_adhoc_bash_spec(command_text, mode=mode, use_marked=use_marked)
    return build_adhoc_pwsh_spec(command_text, mode=mode, use_marked=use_marked)


def build_adhoc_pwsh_spec(command_text: str, *, mode: str = "capture", use_marked: bool = False) -> ToolSpec:
    """Create an on-the-fly ToolSpec for running any `$PROFILE` PowerShell alias, function, or pipeline."""
    cleaned = command_text.strip()
    if not cleaned:
        raise ToolError("Enter a PowerShell alias or command")
    inline = _has_placeholders(cleaned)
    return ToolSpec(
        id="__adhoc_pwsh__",
        label=f"PowerShell: {cleaned}",
        kind="pwsh_alias",
        mode=mode if mode in {"capture", "interactive"} else "capture",
        scope="any",
        command=cleaned,
        args=() if inline else (("{marked}",) if use_marked else ("{path}",)),
        load_profile=True,
        pause_on_exit=(mode == "interactive"),
        description="Inline placeholders expanded" if inline else "Ad-hoc PowerShell command with $PROFILE loaded",
    )


def builtin_tools(
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
) -> list[ToolSpec]:
    """Return sensible auto-detected built-in tools present on the local machine."""
    plat = sys.platform if platform_name is None else platform_name
    which_fn = shutil.which if which is None else which
    tools: list[ToolSpec] = []

    code_bin = which_fn("code.cmd") or which_fn("code") if plat == "win32" else which_fn("code")
    if code_bin:
        tools.append(
            ToolSpec(
                id="builtin-vscode",
                label="Open in VS Code",
                kind="argv",
                mode="detached",
                scope="any",
                argv=(code_bin, "{path}"),
                builtin=True,
                description="Open selected file or folder in VS Code",
            )
        )
        tools.append(
            ToolSpec(
                id="builtin-vscode-diff",
                label="Diff 2 marked files in VS Code",
                kind="argv",
                mode="detached",
                scope="marked",
                argv=(code_bin, "--diff", "{marked[0]}", "{marked[1]}"),
                builtin=True,
                description="Compare the first 2 marked files side by side",
            )
        )

    s19_bin = which_fn("s19_app") or which_fn("s19_app.exe")
    if s19_bin:
        tools.append(
            ToolSpec(
                id="builtin-s19",
                label="Inspect firmware in s19_app",
                kind="argv",
                mode="interactive",
                scope="file",
                extensions=(".s19", ".mot", ".srec", ".hex", ".ihex", ".bin"),
                argv=(s19_bin, "{path}"),
                builtin=True,
                description="Open firmware image inside s19_app",
            )
        )

    for cli_name, lbl in (("agy", "Launch Antigravity (agy) here"), ("claude", "Launch Claude Code here")):
        found = which_fn(cli_name)
        if found:
            tools.append(
                ToolSpec(
                    id=f"builtin-{cli_name}",
                    label=lbl,
                    kind="argv",
                    mode="interactive",
                    scope="folder",
                    argv=(found,),
                    builtin=True,
                    description=f"Run interactive {cli_name} session in this folder",
                )
            )

    pwsh = detect_pwsh(platform_name=plat, which=which_fn)
    if pwsh:
        tools.append(
            ToolSpec(
                id="builtin-pwsh-hash",
                label="SHA-256 Hash (PowerShell)",
                kind="pwsh_alias",
                mode="capture",
                scope="file",
                command="Get-FileHash -Algorithm SHA256",
                args=("{path}",),
                load_profile=False,
                builtin=True,
                description="Compute SHA-256 checksum via PowerShell",
            )
        )
        tools.append(
            ToolSpec(
                id="builtin-pwsh-shell",
                label="Interactive PowerShell ($PROFILE)",
                kind="argv",
                mode="interactive",
                scope="folder",
                argv=(pwsh, "-NoLogo"),
                builtin=True,
                description="Suspend folio and drop into PowerShell in this folder",
            )
        )
    else:
        sha_bin = which_fn("sha256sum") or which_fn("shasum")
        if sha_bin:
            argv = (sha_bin, "{path}") if "sha256sum" in sha_bin else (sha_bin, "-a", "256", "{path}")
            tools.append(
                ToolSpec(
                    id="builtin-sha256",
                    label="SHA-256 Checksum",
                    kind="argv",
                    mode="capture",
                    scope="file",
                    argv=argv,
                    builtin=True,
                    description="Compute SHA-256 hash of selected file",
                )
            )

    return tools


STARTER_TOOLS_PAYLOAD = {
    "version": 1,
    "notes": (
        "Add your PowerShell aliases, .ps1 scripts, or CLI tools below. "
        "Kinds: 'pwsh_alias' (loads $PROFILE by default), 'ps1' (script file), 'argv' (direct executable). "
        "Modes: 'capture' (output dialog), 'interactive' (suspends folio), 'detached' (GUI). "
        "Tokens: {path}, {dir}, {name}, {stem}, {marked}, {marked[0]}, {marked[1]}."
    ),
    "tools": [
        {
            "id": "ps-sha256",
            "label": "SHA-256 Hash (PowerShell)",
            "kind": "pwsh_alias",
            "mode": "capture",
            "scope": "file",
            "command": "Get-FileHash -Algorithm SHA256",
            "args": ["{path}"],
            "load_profile": False,
            "description": "Compute SHA-256 hash for the selected file",
        },
        {
            "id": "ps-alias-example",
            "label": "Example: My PowerShell Alias (edit me)",
            "kind": "pwsh_alias",
            "mode": "capture",
            "scope": "any",
            "command": "Get-Item",
            "args": ["{marked}"],
            "load_profile": True,
            "description": "Replace 'Get-Item' with any alias or function from your PowerShell $PROFILE",
        },
        {
            "id": "ps-script-example",
            "label": "Example: Folder Report (.ps1 / PowerShell)",
            "kind": "pwsh_alias",
            "mode": "capture",
            "scope": "folder",
            "command": "Get-ChildItem -File | Sort-Object Length -Descending | Select-Object -First 15 Name, Length",
            "args": [],
            "load_profile": False,
            "description": "Show top 15 largest files in selected folder",
        },
    ],
}


def ensure_tools_file(tools_path: str | Path | None = None) -> Path:
    """Create starter `tools.json` if absent and return its path."""
    path = Path(tools_path) if tools_path else default_tools_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(STARTER_TOOLS_PAYLOAD, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def save_user_tool(spec: ToolSpec, tools_path: str | Path | None = None) -> Path:
    """Atomically save or update a user ToolSpec inside `tools.json` (used by Alt+S promote)."""
    path = Path(tools_path) if tools_path else default_tools_path()
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ToolError(f"Cannot update unreadable tools.json ({exc})") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("tools"), list):
            raise ToolError("Cannot update tools.json: missing 'tools' list")
    else:
        payload = {"version": 1, "notes": STARTER_TOOLS_PAYLOAD["notes"], "tools": []}

    raw_slug = re.sub(r"[^a-z0-9]+", "-", (spec.command or spec.label).casefold()).strip("-")[:32]
    tool_id = f"saved-{raw_slug or 'cmd'}"
    entry: dict[str, object] = {
        "id": tool_id,
        "label": spec.label,
        "kind": spec.kind,
        "mode": spec.mode,
        "scope": spec.scope,
        "command": spec.command,
        "args": list(spec.args),
        "load_profile": spec.load_profile,
        "pause_on_exit": spec.pause_on_exit,
        "description": spec.description or "Saved from ad-hoc PowerShell runner",
    }
    if spec.kind == "argv":
        entry["argv"] = list(spec.argv)
    if spec.extensions:
        entry["extensions"] = list(spec.extensions)

    tools_list: list[dict[str, object]] = payload["tools"]
    replaced = False
    for idx, existing in enumerate(tools_list):
        if isinstance(existing, dict) and existing.get("id") == tool_id:
            tools_list[idx] = entry
            replaced = True
            break
    if not replaced:
        tools_list.insert(0, entry)

    tmp_path: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix="tools-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    except OSError as exc:
        raise ToolError(f"Could not save tools.json ({exc})") from exc
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    return path


def load_user_tools(tools_path: str | Path | None = None) -> tuple[list[ToolSpec], str]:
    """Load user-defined tools from `tools.json`, returning `(specs, error_message)`."""
    path = Path(tools_path) if tools_path else default_tools_path()
    if not path.exists():
        return ([], "")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return ([], f"Could not read tools.json ({exc})")
    if not isinstance(raw, dict) or not isinstance(raw.get("tools"), list):
        return ([], "tools.json must contain a 'tools' list")

    specs: list[ToolSpec] = []
    for idx, item in enumerate(raw["tools"]):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "")).strip()
        kind = str(item.get("kind", "argv")).strip().lower()
        mode = str(item.get("mode", "capture")).strip().lower()
        scope = str(item.get("scope", "any")).strip().lower()
        if not label or kind not in TOOL_KINDS:
            continue
        if mode not in TOOL_MODES:
            mode = "capture"
        if scope not in TOOL_SCOPES:
            scope = "any"
        raw_exts = item.get("extensions", [])
        exts = tuple(
            (e.lower() if e.startswith(".") else f".{e.lower()}")
            for e in raw_exts
            if isinstance(e, str) and e.strip()
        ) if isinstance(raw_exts, list) else ()
        raw_argv = item.get("argv", [])
        argv = tuple(str(a) for a in raw_argv) if isinstance(raw_argv, list) else ()
        raw_args = item.get("args", ["{path}"])
        args = tuple(str(a) for a in raw_args) if isinstance(raw_args, list) else ("{path}",)
        default_profile = kind == "pwsh_alias"
        load_profile = bool(item.get("load_profile", default_profile))
        pause_on_exit = bool(item.get("pause_on_exit", False))
        specs.append(
            ToolSpec(
                id=str(item.get("id", f"user-{idx}")).strip() or f"user-{idx}",
                label=label,
                kind=kind,
                mode=mode,
                scope=scope,
                extensions=exts,
                argv=argv,
                command=str(item.get("command", "")).strip(),
                args=args,
                load_profile=load_profile,
                pause_on_exit=pause_on_exit,
                builtin=False,
                description=str(item.get("description", "")).strip(),
            )
        )
    return (specs, "")


def resolve_tools_for_target(
    target: ToolTarget,
    *,
    tools_path: str | Path | None = None,
    platform_name: str | None = None,
    which: Callable[[str], str | None] | None = None,
) -> tuple[list[ToolSpec], str]:
    """Combine user tools (first) and auto-detected built-ins filtered to `target`."""
    user_specs, err = load_user_tools(tools_path=tools_path)
    builtins = builtin_tools(platform_name=platform_name, which=which)
    combined: list[ToolSpec] = []
    seen_ids: set[str] = set()
    for spec in [*user_specs, *builtins]:
        if spec.id in seen_ids:
            continue
        if matches_target(spec, target):
            seen_ids.add(spec.id)
            combined.append(spec)
    return (combined, err)


def run_tool_detached(
    argv: Sequence[str],
    cwd: str,
    *,
    platform_name: str | None = None,
    popen_fn: Callable[..., object] = subprocess.Popen,
) -> None:
    """Spawn a GUI or detached tool without blocking folio (argv-list only)."""
    plat = sys.platform if platform_name is None else platform_name
    kwargs: dict[str, object] = {
        "cwd": cwd,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if plat == "win32":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        popen_fn(list(argv), **kwargs)
    except OSError as exc:
        raise ToolError(f"Could not launch {argv[0]}: {exc}") from exc


def run_tool_capture(
    tool_label: str,
    argv: Sequence[str],
    cwd: str,
    *,
    timeout: float = 120.0,
    run_cmd: Callable[..., object] = subprocess.run,
) -> CommandRunResult:
    """Run a tool/script and capture bounded stdout/stderr + exit status."""
    argv_t = tuple(argv)
    try:
        proc = run_cmd(
            list(argv_t),
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        return CommandRunResult(
            tool_label=tool_label,
            argv=argv_t,
            cwd=cwd,
            returncode=-1,
            stdout=out[:MAX_CAPTURE_CHARS],
            stderr=err[:MAX_CAPTURE_CHARS],
            timed_out=True,
            error=f"Command timed out after {int(timeout)}s",
        )
    except OSError as exc:
        return CommandRunResult(
            tool_label=tool_label,
            argv=argv_t,
            cwd=cwd,
            returncode=-1,
            stdout="",
            stderr="",
            error=str(exc),
        )

    stdout = str(getattr(proc, "stdout", "") or "")
    stderr = str(getattr(proc, "stderr", "") or "")
    if len(stdout) > MAX_CAPTURE_CHARS:
        stdout = stdout[:MAX_CAPTURE_CHARS] + "\n… [output truncated at 64 KiB]"
    if len(stderr) > MAX_CAPTURE_CHARS:
        stderr = stderr[:MAX_CAPTURE_CHARS] + "\n… [stderr truncated at 64 KiB]"
    return CommandRunResult(
        tool_label=tool_label,
        argv=argv_t,
        cwd=cwd,
        returncode=int(getattr(proc, "returncode", 0)),
        stdout=stdout,
        stderr=stderr,
    )
