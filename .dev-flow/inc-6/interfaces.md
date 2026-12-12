# Frozen Interfaces — inc-6 (Built-in Bash Terminal Drawer)

## Scope (4 source files max)
1. `src/folio/bash_runner.py` (NEW)
2. `src/folio/tools.py`
3. `src/folio/widgets.py`
4. `src/folio/app.py`

## Shared Data Contracts (`src/folio/bash_runner.py`)

```python
MAX_SCROLLBACK_LINES = 2000
MAX_LINE_BYTES = 16 * 1024

@dataclass(frozen=True, slots=True)
class BashBackend:
    kind: Literal["git-bash", "wsl", "posix-bash"]
    executable: str
    label: str  # "GIT BASH" | "WSL" | "BASH"

@dataclass(frozen=True, slots=True)
class BashRunResult:
    generation: int
    command: str
    returncode: int
    cwd: str
    cancelled: bool = False
    error: str = ""
```

## Module Contracts

### `src/folio/bash_runner.py` (NEW — pure stdlib + `folio.fs_safe`, zero UI imports)
- `detect_bash_backend(*, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, env: Mapping[str, str] | None = None, exists_fn: Callable[[str], bool] | None = None) -> BashBackend | None`
  - Windows (`platform_name == "win32"`):
    1. Priority 1 (`kind="git-bash"`, `label="GIT BASH"`): checks `%ProgramFiles%\Git\bin\bash.exe`, `%ProgramFiles%\Git\usr\bin\bash.exe`, `%ProgramFiles(x86)%\Git\bin\bash.exe`, `%LocalAppData%\Programs\Git\bin\bash.exe`, then `which("bash.exe")` / `which("bash")` ONLY when path does NOT match Windows System32/SysWOW64/WindowsApps WSL stubs.
    2. Priority 2 (`kind="wsl"`, `label="WSL"`): checks `which("wsl.exe")`, `%SystemRoot%\System32\wsl.exe`, `%SystemRoot%\System32\bash.exe`.
  - POSIX (`linux` / `darwin` / other): checks `which("bash")`, then `/bin/bash`, `/usr/bin/bash` via `exists_fn`; returns `BashBackend(kind="posix-bash", executable=..., label="BASH")`.
  - Returns `None` if unavailable; never raises.
- `to_wsl_path(win_path: str) -> str`
  - Returns `""` for empty/whitespace/NUL paths.
  - Strips `\\?\` extended prefix; translates `C:\foo\bar` or `c:/foo/bar` -> `/mnt/c/foo/bar` (`C:` -> `/mnt/c`).
  - Passes existing POSIX `/...` paths through unchanged.
- `from_wsl_path(wsl_path: str) -> str`
  - Translates `/mnt/<drive>/rest` -> `<DRIVE>:\rest` for syncing WSL `pwd` back to Windows paths; returns original path otherwise.
- `expand_bash_placeholders(cmd: str, *, path: str = "", dir_path: str = "", marked: Sequence[str] = (), backend_kind: str = "posix-bash") -> str`
  - Rejects NUL (`\x00`) in `cmd` or any path with `ValueError`.
  - Translates substituted Windows drive paths with `to_wsl_path` when `backend_kind == "wsl"`.
  - Quotes every substituted path via `shlex.quote(...)` (single-quoted POSIX literal preventing `$()`, backticks, `;`, `|`, and spaces from executing).
  - Expands `{marked}`, `{marked[i]}`, `{path}`, `{dir}`, `{name}`, `{stem}`; raises `ValueError` if `{marked}` is empty or `{marked[i]}` is out of bounds.
- `sanitize_bash_ansi(text: str) -> str`
  - Strips OSC (`\x1b]`/`\x9d`), DCS (`\x1bP`/`\x90`), APC/PM/SOS (`\x1b_`/`\x1b^`/`\x1bX`), non-SGR CSI (any CSI whose final byte is not `m`), standalone ESC sequences, and C0/C1 control chars EXCEPT `\t`, `\n`, and valid SGR `\x1b\[[0-9;:]*m`.
  - Normalizes `\r\n` to `\n` and removes bare `\r` cleanly.
- `build_bash_command_argv(backend: BashBackend, command: str, cwd: str = "") -> list[str]`
  - Rejects NUL in `command` or `cwd` with `ValueError`.
  - For `wsl`: `[backend.executable, "--cd", to_wsl_path(cwd), "bash", "-c", command]` (omitting `--cd` if `cwd` empty/invalid; for `System32\bash.exe` uses `[backend.executable, "-c", command]`).
  - For `git-bash` / `posix-bash`: `[backend.executable, "-c", command]`.
- `build_interactive_argv(backend: BashBackend, cwd: str = "") -> list[str]`
  - For `wsl` (`wsl.exe`): `[backend.executable, "--cd", to_wsl_path(cwd)]` (or `[backend.executable]` if no cwd).
  - For `git-bash` / `posix-bash`: `[backend.executable, "-i"]`.
- `BashRunner`:
  - Thread-safe streaming subprocess runner holding at most one active `Popen` plus a bounded `collections.deque(maxlen=MAX_SCROLLBACK_LINES)` of sanitized plain lines (`plain_history_text() -> str`).
  - `run_command(backend: BashBackend, command: str, cwd: str, generation: int, *, on_output: Callable[[int, str], None] | None = None, on_finish: Callable[[BashRunResult], None] | None = None) -> BashRunResult`:
    - Wraps command with a per-invocation random sentinel (`__FOLIO_CWD_<hex16>__`) printing `pwd` after preserving exit code (`__folio_ec=$?; printf '\n%s:%s\n' ... "$(pwd)"; exit $__folio_ec`).
    - Launches via `subprocess.Popen(argv, cwd=..., stdin=DEVNULL, stdout=PIPE, stderr=STDOUT, shell=False, start_new_session=(os.name != "nt"), creationflags=CREATE_NEW_PROCESS_GROUP if win32 else 0)`.
    - Streams bounded line reads (`readline(MAX_LINE_BYTES)`), strips sentinel line, extracts updated `cwd` (mapping `from_wsl_path` when WSL + Windows original cwd), validates `safe_is_dir`, sanitizes output via `sanitize_bash_ansi`, appends plain text to bounded scrollback deque, emits `on_output(generation, sanitized_line)`.
    - Always terminates/reaps process and closes `stdout` in `finally`.
  - `cancel() -> bool`:
    - Thread-safe; sends `SIGTERM` to process group (`os.killpg` on POSIX, `proc.terminate()` on Windows) escalating to `SIGKILL`/`proc.kill()` if still alive after 0.25s; returns `True` if a running process was signaled.

### `src/folio/tools.py`
- `TOOL_KINDS = ("argv", "pwsh_alias", "ps1", "bash")`.
- `build_adhoc_bash_spec(command_text: str, *, mode: str = "capture", use_marked: bool = False) -> ToolSpec`
  - Returns `ToolSpec(id="__adhoc_bash__", label=f"Bash: {cleaned}", kind="bash", mode=..., command=cleaned, args=...)`.
- `build_adhoc_command_spec(command_text: str, *, preferred_shell: str = "bash", mode: str = "capture", use_marked: bool = False, backend: BashBackend | None = None, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, exists_fn: Callable[[str], bool] | None = None) -> ToolSpec`
  - Returns `build_adhoc_bash_spec(...)` when `preferred_shell == "bash"` and a `BashBackend` is available; otherwise falls back cleanly to `build_adhoc_pwsh_spec(...)`.
- `build_tool_argv(spec: ToolSpec, target: ToolTarget, *, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, bash_backend: BashBackend | None = None) -> tuple[list[str], str]`
  - Extends existing implementation for `spec.kind == "bash"` using `detect_bash_backend` (or explicit `bash_backend`), `expand_bash_placeholders`, and `build_bash_command_argv`; raises `ToolError` on missing Bash or NUL/invalid command; preserves 100% existing `argv`/`pwsh_alias`/`ps1` behavior.

### `src/folio/widgets.py` (`BashDrawer` & `KeyLegendBar`)
- `BashDrawer(Vertical)`:
  - Mounted in `FolioApp.compose()` as `id="bash-drawer"`, `classes="hidden"` by default (0 vertical chrome cost when closed).
  - Contains `#bash-header` (`Static`), `#bash-log` (`RichLog(max_lines=2000, highlight=False, markup=False, auto_scroll=True)`), and `#bash-prompt-row` (`Horizontal` with `#bash-prompt-prefix` `Static("$ ")` and `#bash-input` `Input`).
  - `refresh_header(backend: BashBackend | None, cwd: str, *, running: bool = False, last_exit: int | None = None, shell_pref: str = "bash") -> None`:
    - Renders single-line `elevated` header with backend badge (`GIT BASH`/`WSL`/`BASH`/`NO BASH`), sanitized `tail_clip(cwd)`, status pill (`RUNNING` / `READY` / `EXIT N`), and compact control hints (`^C Stop · Alt+Y Copy · Alt+! Full · Esc Close`).
  - `append_output(line: str, *, is_command_echo: bool = False) -> None`:
    - Writes SGR-sanitized `Text.from_ansi(sanitize_bash_ansi(line))` (zero markup parsing, CWE-150 safe!) into `#bash-log`, storing plain text in bounded scrollback buffer (`maxlen=2000`) for `Alt+Y` copy.
  - `step_history(delta: int, history: Sequence[str]) -> None`:
    - Navigates command history (`delta=-1` older on Up, `delta=+1` newer on Down), stashing unsent draft text before stepping and restoring draft when stepping past the newest history entry!
  - `plain_output_text() -> str`: returns bounded plain scrollback lines joined by `"\n"`.
- `KeyLegendBar.render()`:
  - When `getattr(app, "bash_drawer_open", False)` and focus is inside `#bash-drawer` (`fid in {"bash-drawer", "bash-input", "bash-log"}`), packs Bash Drawer hints (`↵ Run`, `↑↓ Hist`, `^C Stop`, `Alt+Y Copy`, `Alt+! Full`, `Esc Close`) strictly within `content_w` (exempt from `marked_n > 0` override).

### `src/folio/app.py` (`FolioApp` & `FolioCommands`)
- `BashOutputMessage` (`handler_name = "on_bash_output_message"`) and `BashFinishedMessage` (`handler_name = "on_bash_finished_message"`), both pinned **after** class definition!
- `FolioApp.is_cockpit_open`: returns `False` when `self.bash_drawer_open` is `True` (tucks `CockpitConsole` while `BashDrawer` is open and restores it when closed!).
- Bindings (`priority=False`, guarded against `ModalScreen`):
  - `grave_accent` -> `action_toggle_bash_drawer` (guarded against focused `Input` so typing backtick inside `#filter-input` or `#bash-input` stays literal!).
  - `ctrl+t` -> `action_toggle_bash_drawer` (toggles drawer open/closed even when `#bash-input` is focused!).
  - `alt+b` -> `action_toggle_command_shell` (toggles `command_shell_pref` between `"bash"` and `"powershell"` and persists via `bookmarks.set_pref("command_shell", ...)` catching `(BookmarkStorageError, OSError)`!).
  - `alt+y` -> `action_bash_copy_output` (copies drawer output text to OS clipboard via `copy_text_to_clipboard`!).
  - `alt+exclamation_mark,alt+!` -> `action_open_fullscreen_bash` (suspends app via `with self.suspend():` and launches `build_interactive_argv`, rescanning on exit, or logs honest warning if Bash is missing!).
- `on_key`:
  - Intercepts `ctrl+c` when `self.bash_drawer_open` and focus is inside `#bash-drawer` (or `self.bash_running`) -> calls `action_bash_cancel()`, `event.prevent_default()`, `event.stop()` (never quits app!).
  - Intercepts `up` / `down` when `#bash-input` is focused -> calls `drawer.step_history(-1 / +1, self.bookmarks.recent_commands)`, `event.prevent_default()`, `event.stop()`.
- `submit_bash_drawer_command(raw_cmd: str)`:
  - Strips empty input; checks `self.bash_backend` (logs warning if None); expands placeholders against active selection/marked queue via `expand_bash_placeholders`; records raw command in `bookmarks.record_command` (catching storage errors); cancels any previous active command; increments `bash_generation`; spawns worker thread running `bash_runner.run_command(...)` posting `BashOutputMessage` & `BashFinishedMessage`.
- `on_bash_output_message` / `on_bash_finished_message`:
  - Discard stale `message.generation != self.bash_generation`.
  - On finish: update `bash_running = False`, `bash_last_exit`, sync `bash_cwd` (and if in Explorer and valid `new_cwd` differs from `explorer_dir`, sync Explorer folder cleanly via `_explorer_load_dir` without stealing `#bash-input` focus!).
- `action_send_to_tool`:
  - Upgrades `__adhoc_pwsh__` choice to `build_adhoc_command_spec(choice.command, preferred_shell=self.command_shell_pref, mode=choice.mode, use_marked=bool(target.marked), backend=self.bash_backend)` before calling `build_tool_argv`.
- `action_escape_back`: closes `BashDrawer` cleanly if open (restoring `_bash_prev_focus_id` and Cockpit console).
- `on_unmount`: calls `self.bash_runner.cancel()` unconditionally.
- `FolioCommands._items`: registers Toggle Bash Drawer (`` ` `` / `Ctrl+T`), Fullscreen Bash (`Alt+!`), Toggle Bash/PowerShell mode (`Alt+B`), Stop Bash Command (`Ctrl+C`), and Copy Bash Output (`Alt+Y`).
