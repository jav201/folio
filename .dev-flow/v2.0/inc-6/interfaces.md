# Frozen Interfaces — inc-6 (Built-in Bash Terminal Drawer)

## Scope (4 source files max)
1. `src/folio/bash_runner.py` (NEW)
2. `src/folio/tools.py`
3. `src/folio/widgets.py`
4. `src/folio/app.py`

> **4-file scope note (`F-11`):** `src/folio/op_modals.py` is intentionally untouched in `inc-6` to stay within the 4-source-file increment cap. Accordingly, `FolioApp.action_adhoc_pwsh` remains defined for `KEYMAP_SECTIONS` compatibility (`op_modals.py:127`), `ToolLauncherModal` retains its existing `[PS CAPT]` badge / `Alt+S` save behavior, and all Bash actions (`Toggle Bash Drawer`, `Fullscreen Bash`, `Toggle Bash/PowerShell Mode`, `Stop Bash Command`, `Copy Bash Output`) are exposed via `Ctrl+P` Command Palette (`FolioCommands._items`) as the portable fallback on legacy VT/XTerm terminals (such as GNOME VTE) that translate `Alt+B`/`Alt+!` differently from Windows Terminal / Kitty protocol.

## Shared Data Contracts (`src/folio/bash_runner.py`)

```python
MAX_SCROLLBACK_LINES = 2000
MAX_LINE_BYTES = 16 * 1024
MAX_OUTPUT_LINES_PER_RUN = 10_000
OUTPUT_BATCH_LINES = 64
OUTPUT_BATCH_INTERVAL_S = 0.04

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
    start_cwd: str = ""
    cancelled: bool = False
    error: str = ""
```

## Module Contracts

### `src/folio/bash_runner.py` (NEW — pure stdlib + `folio.fs_safe`, zero UI imports)
- `detect_bash_backend(*, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, env: Mapping[str, str] | None = None, exists_fn: Callable[[str], bool] | None = None) -> BashBackend | None`
  - Windows (`platform_name == "win32"`):
    1. Priority 1 (`kind="git-bash"`, `label="GIT BASH"`): checks `%ProgramFiles%\Git\bin\bash.exe`, `%ProgramFiles%\Git\usr\bin\bash.exe`, `%ProgramW6432%\Git\bin\bash.exe`, `%ProgramW6432%\Git\usr\bin\bash.exe`, `%ProgramFiles(x86)%\Git\bin\bash.exe`, `%LocalAppData%\Programs\Git\bin\bash.exe`, then `which("bash.exe")` / `which("bash")` ONLY when the normalized/casefolded path does NOT match Windows stub directories (`\system32\`, `\syswow64\`, `\sysnative\`, `\windowsapps\`).
    2. Priority 2 (`kind="wsl"`, `label="WSL"`): checks `which("wsl.exe")`, `%SystemRoot%\System32\wsl.exe`, `%SystemRoot%\System32\bash.exe`.
  - POSIX (`linux` / `darwin` / other): checks `which("bash")`, then `/bin/bash`, `/usr/bin/bash` via `exists_fn`; returns `BashBackend(kind="posix-bash", executable=..., label="BASH")`.
  - Returns `None` if unavailable; never raises.
- `to_wsl_path(win_path: str) -> str`
  - Returns `""` for empty, whitespace-only, NUL-containing, UNC (`\\server\share`, `\\?\UNC\...`), device (`\\.\...`), drive-relative (`C:foo`), or non-drive relative paths (`F-6`).
  - Matches `^(?:\\\\\?\\)?([A-Za-z]):(?:[\\/](.*))?$` -> `/mnt/<drive_lower>/<posix_rest>` (with `C:` / `C:\` -> `/mnt/c`).
  - Preserves existing absolute POSIX paths starting with `/` (rejecting NUL/CR/LF).
- `from_wsl_path(wsl_path: str) -> str`
  - Matches `^/mnt/([A-Za-z])(?:/(.*))?$` strictly (so `/mnt/cdrom/x` is NOT mangled); maps `/mnt/c` and `/mnt/c/` -> `C:\`, and `/mnt/c/a/b` -> `C:\a\b`; returns original path otherwise (`F-6`).
- `expand_bash_placeholders(cmd: str, *, path: str = "", dir_path: str = "", marked: Sequence[str] = (), backend_kind: str = "posix-bash") -> str`
  - Up front rejects NUL (`\x00`) across `cmd`, `path`, `dir_path`, and every element of `marked` with `ValueError`.
  - Uses **single-pass regex substitution** (`re.sub(r"\{(?:path|dir|name|stem|marked|marked\[([^\]]*)\])\}", repl, cmd)`) so substituted path values containing `{dir}` or `{path}` are NEVER re-scanned (`F-1`, CWE-78).
  - Derives `{name}` and `{stem}` via `PureWindowsPath` when `backend_kind in {"git-bash", "wsl"}` or when `path` looks like a Windows drive/UNC/backslash path, else `PurePosixPath`.
  - Translates substituted Windows drive paths with `to_wsl_path` when `backend_kind == "wsl"` (falling back to original path only if `to_wsl_path` is empty, e.g. POSIX path).
  - Quotes every substituted value via `shlex.quote(...)`.
  - For `{marked}`: raises `ValueError` if `marked` is empty; joins quoted items with `" "`.
  - For `{marked[raw_idx]}`: requires strictly ASCII non-negative digits (`raw_idx.isascii() and raw_idx.isdigit()`) within `0 <= idx < len(marked)`, raising `ValueError` otherwise.
- `sanitize_bash_ansi(text: str) -> str` (`F-5`, CWE-150)
  - Exact multi-stage order:
    1. Normalize `\r\n` -> `\n` and strip bare `\r`.
    2. Strip all 7-bit & 8-bit string sequences: OSC (`\x1b]`/`\x9d`), DCS (`\x1bP`/`\x90`), SOS (`\x1bX`/`\x98`), PM (`\x1b^`/`\x9e`), APC (`\x1b_`/`\x9f`) terminated by `\x07`, `\x1b\\`, `\x9c`, or end-of-string.
    3. Filter CSI sequences (`(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]`): preserve ONLY 7-bit SGR matching `^\x1b\[[0-9;:]{0,64}m$`; strip all other CSI (including 8-bit `\x9b...m`, overlong SGR, cursor/clear/erase CSI).
    4. Strip remaining complete/incomplete ESC sequences: trailing incomplete CSI (`\x1b\[[0-?]*[ -/]*$`), 3-byte charset/intermediate ESC (`\x1b[ -/]+[0-~]`), 2-byte ESC (`\x1b[@-_a-~]`), and any lone `\x1b`.
    5. Strip remaining C0/C1 controls `[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]` (preserving only `\t`, `\n`, and allowlisted 7-bit SGR).
- `build_bash_command_argv(backend: BashBackend, command: str, cwd: str = "") -> list[str]`
  - Rejects NUL (`\x00`) in `command` or `cwd` with `ValueError`.
  - For `wsl`: checks if executable basename is `wsl.exe` / `wsl` (NOT legacy `bash.exe`):
    - If `wsl.exe` and `wsl_cwd := to_wsl_path(cwd)` starts with `"/"` and contains no `\r`/`\n`/`\x00`: `[backend.executable, "--cd", wsl_cwd, "--", "bash", "-c", command]`; else `[backend.executable, "--", "bash", "-c", command]`.
    - For legacy `System32\bash.exe`: `[backend.executable, "-c", command]`.
  - For `git-bash` / `posix-bash`: `[backend.executable, "-c", command]`.
- `build_interactive_argv(backend: BashBackend, cwd: str = "") -> list[str]`
  - Rejects NUL (`\x00`) in `cwd` with `ValueError`.
  - For `wsl`: if executable basename is `wsl.exe` / `wsl` and valid `wsl_cwd := to_wsl_path(cwd)` starts with `"/"` (no `\r`/`\n`/`\x00`), returns `[backend.executable, "--cd", wsl_cwd]`; else `[backend.executable]` (no `--cd` for legacy `bash.exe`!).
  - For `git-bash` / `posix-bash`: `[backend.executable, "-i"]`.
- `BashRunner`:
  - Thread-safe streaming subprocess runner holding `_lock`, `_proc`, `_active_gen`, `_cancel_before_gen`, and bounded `collections.deque(maxlen=MAX_SCROLLBACK_LINES)` of sanitized plain lines (`plain_history_text() -> str`).
  - `run_command(backend: BashBackend, command: str, cwd: str, generation: int, *, on_output: Callable[[int, str], None] | None = None, on_finish: Callable[[BashRunResult], None] | None = None) -> BashRunResult`:
    - Wraps command using an `EXIT`-trap sentinel with `builtin printf`, `"$PWD"`, and start+end framing (`F-2`):
      ```bash
      __folio_emit_cwd() { local __ec=$?; builtin printf '\n%s:%s:%s\n' '<SENTINEL>' "$PWD" '<SENTINEL>'; exit $__ec; }
      trap __folio_emit_cwd EXIT
      <command>
      ```
    - Under `_lock`, refuses to spawn if `generation <= _cancel_before_gen` (returning `cancelled=True` and invoking `on_finish`).
    - Launches via `subprocess.Popen(argv, cwd=launch_cwd, stdin=DEVNULL, stdout=PIPE, stderr=STDOUT, shell=False, start_new_session=(os.name != "nt"), creationflags=CREATE_NEW_PROCESS_GROUP if win32 else 0)` (binary stdout, `text=False`). Catches `(OSError, ValueError)` -> returns `BashRunResult(..., returncode=-1, error=str(exc))` and always invokes `on_finish(result)` (`F-3`).
    - Re-checks `_cancel_before_gen` right after storing `self._proc = proc` under `_lock`; if cancelled concurrently, immediately terminates `proc`.
    - Streams binary `stdout` via `readline(MAX_LINE_BYTES)` with incremental UTF-8 decoder (`codecs.getincrementaldecoder("utf-8")("replace")`); when a line hits `MAX_LINE_BYTES` without `\n`, drains/discards remaining bytes until `\n`/EOF and appends a truncation note (`… [line truncated]`).
    - Parses exact framed sentinel `<SENTINEL>:<pwd>:<SENTINEL>` (stripping sentinel even if glued after output without trailing newline, suppressing the single synthetic blank newline emitted before the sentinel, retaining previous `cwd` if sentinel absent/multiline or `not safe_is_dir(resolved)`). Maps WSL `/mnt/<drive>/...` back via `from_wsl_path` when `backend.kind == "wsl"` and original `cwd` was a Windows drive path.
    - Sanitizes output via `sanitize_bash_ansi`, appends plain text to bounded scrollback deque, enforces `MAX_OUTPUT_LINES_PER_RUN` cap (emitting truncation warning once), and batches `on_output(generation, chunk)` callbacks (~40 ms or 64 lines per emit) so `yes`/`seq 100000` never starves `Ctrl+C` (`F-3`).
    - In `finally`: closes `proc.stdout`, terminates/reaps local `proc` if still running, and clears `self._proc = None` ONLY when `self._proc is proc` under `_lock`. Always invokes `on_finish(result)`.
  - `cancel(*, up_to_generation: int | None = None) -> bool`:
    - Thread-safe; records `_cancel_before_gen = max(_cancel_before_gen, up_to_generation or _active_gen)` and snapshots `proc = self._proc` under `_lock`.
    - Releases `_lock` BEFORE terminating:
      - On `win32`: runs `taskkill /F /T /PID <pid>` (argv-list, `stdin/stdout/stderr=DEVNULL`, `timeout=2`), falling back to `proc.terminate()` -> `proc.wait(0.25)` -> `proc.kill()`.
      - On POSIX: `os.killpg(os.getpgid(proc.pid), SIGTERM)` -> `proc.wait(timeout=0.25)` -> `os.killpg(..., SIGKILL)` (falling back to `proc.terminate()`/`proc.kill()` on `ProcessLookupError`/`PermissionError`).
    - Returns `True` if a live process was signaled.

### `src/folio/tools.py`
- `TOOL_KINDS = ("argv", "pwsh_alias", "ps1", "bash")`.
- `build_adhoc_bash_spec(command_text: str, *, mode: str = "capture", use_marked: bool = False) -> ToolSpec`
  - Returns `ToolSpec(id="__adhoc_bash__", label=f"Bash: {cleaned}", kind="bash", mode=..., command=cleaned, args=() if inline else (("{marked}",) if use_marked else ("{path}",)), load_profile=False, pause_on_exit=(mode == "interactive"), ...)`.
- `build_adhoc_command_spec(command_text: str, *, preferred_shell: str = "bash", mode: str = "capture", use_marked: bool = False, backend: BashBackend | None = None, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, exists_fn: Callable[[str], bool] | None = None) -> ToolSpec`
  - Resolves backend (using passed `backend` if provided, else `detect_bash_backend(platform_name=platform_name, which=which, exists_fn=exists_fn)`).
  - Returns `build_adhoc_bash_spec(...)` when `preferred_shell == "bash"` and a `BashBackend` is available; otherwise falls back cleanly to `build_adhoc_pwsh_spec(...)`.
- `build_tool_argv(spec: ToolSpec, target: ToolTarget, *, platform_name: str | None = None, which: Callable[[str], str | None] | None = None, bash_backend: BashBackend | None = None) -> tuple[list[str], str]`
  - Extends existing implementation for `spec.kind == "bash"` (`F-7`):
    - Resolves `backend = bash_backend if bash_backend is not None else detect_bash_backend(platform_name=platform_name, which=which)`; raises `ToolError` if None.
    - Rejects empty/NUL `spec.command`.
    - Expands `spec.command` via `expand_bash_placeholders(..., path=target.path, dir_path=target.directory, marked=target.effective_items, backend_kind=backend.kind)` (catching `ValueError` -> `ToolError`).
    - For non-empty `spec.args`: performs single-pass POSIX/WSL placeholder expansion (`_expand_bash_tool_args`) so paths containing `{dir}`/`{path}` are never double-expanded and composite WSL args like `--file={path}` translate cleanly, quoting each arg via `shlex.quote`.
    - If `spec.mode == "interactive" and spec.pause_on_exit`: appends `\nprintf '\nPress Enter to return to folio...'; read -r _` (newline-separated so trailing `;` or `# comment` never breaks syntax).
    - Builds argv via `build_bash_command_argv(backend, bash_expr, cwd=cwd)` (catching `ValueError` -> `ToolError`).
  - Preserves 100% existing `argv`/`pwsh_alias`/`ps1` behavior.

### `src/folio/widgets.py` (`BashDrawer` & `KeyLegendBar`)
- `BashDrawer(Vertical)`:
  - Mounted in `FolioApp.compose()` as `id="bash-drawer"`, `classes="hidden"` by default (0 vertical chrome cost when closed).
  - `compose()` yields:
    - `Static("", id="bash-header", markup=False)`
    - `RichLog(id="bash-log", max_lines=MAX_SCROLLBACK_LINES, min_width=20, wrap=True, highlight=False, markup=False, auto_scroll=True)` (`F-9`: `min_width=20, wrap=True` prevents horizontal scrollbar at `80x24`!).
    - `Horizontal(Static("$ ", id="bash-prompt-prefix", markup=False), Input(placeholder="bash command ({path} {dir} {marked}) · ↑↓ history · Esc close", id="bash-input"), id="bash-prompt-row")`.
  - `refresh_header(backend: BashBackend | None, cwd: str, *, running: bool = False, last_exit: int | None = None, shell_pref: str = "bash") -> None`:
    - Renders single-line `elevated` header via `Rich.Text(no_wrap=True, overflow="crop")` with backend badge (`GIT BASH`/`WSL`/`BASH`/`NO BASH`), shell-pref chip (`:BASH`/`:PS`), sanitized `tail_clip(cwd)`, status pill (`RUNNING` / `READY` / `EXIT N`), and compact control hints.
  - `append_output(text_chunk: str, *, is_command_echo: bool = False) -> None`:
    - Splits lines (handling batched multi-line chunks), sanitizes each line via `sanitize_bash_ansi`, writes `Text.from_ansi(sanitized)` (zero markup parsing, CWE-150 safe!) into `#bash-log`, and appends `.plain` text into bounded scrollback `deque(maxlen=MAX_SCROLLBACK_LINES)`.
  - `step_history(delta: int, history: Sequence[str]) -> None` (`F-8`, MRU newest-first):
    - Holds `_history_index: int = -1` (draft mode) and `_history_draft: str = ""`.
    - `delta < 0` (Up / older): if `not history`: return; if `_history_index == -1`: stash current `#bash-input` value into `_history_draft` and set `_history_index = 0` (`history[0]` = most recent); else `_history_index = min(len(history) - 1, _history_index + 1)`.
    - `delta > 0` (Down / newer): if `_history_index == -1`: return; if `_history_index == 0`: set `_history_index = -1` and restore `_history_draft`; else `_history_index -= 1`.
    - Sets `inp.value` inside `with inp.prevent(Input.Changed):` and moves `inp.cursor_position = len(inp.value)`.
    - `reset_history_nav()` resets `_history_index = -1` and `_history_draft = ""` (called on submit and on manual `#bash-input` edits via `on_input_changed`).
  - `plain_output_text() -> str`: returns bounded plain scrollback lines joined by `"\n"`.
- `KeyLegendBar.render()` (`F-9`):
  - Checks `bash_focused = bool(getattr(app, "bash_drawer_open", False)) and fid in {"bash-drawer", "bash-input", "bash-log"}` **BEFORE** both `visual_active` and `marked_n > 0` blocks!
  - When `bash_focused`, packs Bash Drawer hints (`↵ Run`, `↑↓ Hist`, `^C Stop`, `Alt+Y Copy`, `Alt+! Full`, `Esc Close`) strictly within `content_w` (single-line, zero overflow at `80x24` and `120x34`).

### `src/folio/app.py` (`FolioApp` & `FolioCommands`)
- CSS rules (`F-9`):
  - `#bash-drawer { height: 11; background: $panel; border-top: tall $accent; }`
  - `#bash-header { height: 1; background: $elevated; padding: 0 1; text-wrap: nowrap; }`
  - `#bash-log { height: 1fr; background: $ground; padding: 0 1; }`
  - `#bash-log:focus { border-left: heavy $accent; }`
  - `#bash-prompt-row { height: 1; background: $elevated; }`
  - `#bash-prompt-prefix { width: 2; height: 1; background: $elevated; color: $accent; text-style: bold; }`
  - `#bash-input { width: 1fr; height: 1; border: none; background: $elevated; padding: 0 1 0 0; }`
  - `#bash-input:focus { background: $selected; border-left: heavy $accent; }`
- Messages:
  - `BashOutputMessage(Message)` with `BashOutputMessage.handler_name = "on_bash_output_message"` set **after** class definition.
  - `BashFinishedMessage(Message)` with `BashFinishedMessage.handler_name = "on_bash_finished_message"` set **after** class definition.
- Startup init (`F-7`, `F-10`):
  - `self.bash_backend = detect_bash_backend()`
  - `self.bash_runner = BashRunner()`
  - `self.bash_drawer_open = False`, `self.bash_running = False`, `self.bash_generation = 0`, `self.bash_last_exit: int | None = None`, `self.bash_cwd = ""`, `self._bash_prev_focus_id = ""`
  - `raw_shell = str(self.bookmarks.get_pref("command_shell", "bash") or "bash").strip().lower()`
  - `self.command_shell_pref = raw_shell if raw_shell in {"bash", "powershell"} else "bash"`
- `is_cockpit_open` (`F-4`, `F-9`):
  - Returns `False` whenever `self.bash_drawer_open` is `True` (tucking `CockpitConsole` cleanly and restoring it on close).
- `refresh_surfaces()` (`F-9`):
  - Responsive `#bash-drawer` height: `8` when `h <= 26`, `11` when `27 <= h <= 38`, `14` when `h >= 39`.
  - While `self.bash_drawer_open` is `True`, tucks `#event-log` to height `1` (`#event-history` hidden) and hides `#cockpit-console`; restores `#event-log` / `#cockpit-console` height when `bash_drawer_open` becomes `False`.
  - Refreshes `#bash-drawer` header (`backend`, `bash_cwd`, `running`, `last_exit`, `command_shell_pref`).
- `action_toggle_log()` (`F-4`, `F-9`):
  - When `self.bash_drawer_open` is `True`, logs a hint or no-ops without toggling tucked `cockpit_console_open` / `log_open`.
- Bindings (`priority=False`, guarded against `ModalScreen` — `F-4`, `F-10`, `F-11`):
  - `Binding("grave_accent", "toggle_bash_drawer(False)", "Bash", show=False)` — literal backtick stays intact inside focused `Input`!
  - `Binding("ctrl+t", "toggle_bash_drawer(True)", "Bash Drawer", show=False)` — toggles drawer open/closed even while `#bash-input` is focused!
  - `Binding("alt+b", "toggle_command_shell", "Shell Mode", show=False)`
  - `Binding("alt+y", "bash_copy_output", "Copy Bash", show=False)`
  - `Binding("alt+exclamation_mark,alt+!", "open_fullscreen_bash", "Full Bash", show=False)`
- `action_toggle_bash_drawer(self, allow_in_input: bool = True) -> None`:
  - Guards `if isinstance(self.screen, ModalScreen): return`.
  - If `not allow_in_input and isinstance(self.focused, Input): return`.
  - Opening: saves `_bash_prev_focus_id`, seeds `bash_cwd` from active pane directory (`pane_b_dir` if Pane B active, `explorer_dir` if Explorer, `root.path` if Workbench, fallback `_safe_cwd()`), sets `bash_drawer_open = True`, calls `refresh_surfaces()`, focuses `#bash-input`.
  - Closing: sets `bash_drawer_open = False`, calls `refresh_surfaces()`, restores `_bash_prev_focus_id` ONLY if mounted and not hidden (`not widget.has_class("hidden")`), else falls back to active pane (`#pane-b` / `#explorer-center` / `#tree`).
- `on_input_submitted(self, event: Input.Submitted) -> None` (`F-4`):
  - When `event.input.id == "bash-input"`: grabs `raw = event.value`, clears `event.input.value = ""` inside `prevent(Input.Changed)`, resets `drawer.reset_history_nav()`, calls `self.submit_bash_drawer_command(raw)` and returns! (Preserves `#filter-input` branch completely.)
- `on_key(self, event: Key) -> None` (`F-4`, `F-10`):
  - Guards `if isinstance(self.screen, ModalScreen):` before any BashDrawer key handling.
  - When `self.bash_drawer_open`:
    - `ctrl+c` when focused inside `#bash-drawer` (`fid in {"bash-drawer", "bash-input", "bash-log"}`) or `self.bash_running`: calls `action_bash_cancel()`, `event.prevent_default()`, `event.stop()`.
    - `up` / `down` when `fid == "bash-input"`: calls `drawer.step_history(-1 / +1, self.bookmarks.recent_commands)`, `event.prevent_default()`, `event.stop()`.
- `submit_bash_drawer_command(self, raw_cmd: str) -> None`:
  - Strips empty input; checks `self.bash_backend` (logs warning & writes notice to drawer if None).
  - Expands placeholders via `expand_bash_placeholders` (catching `ValueError` -> log error & return).
  - Records raw command in `self.bookmarks.record_command(cleaned)` catching `(BookmarkStorageError, OSError)`.
  - Echoes `$ <cleaned>` into drawer, cancels previous runner generation, bumps `self.bash_generation += 1`, sets `self.bash_running = True`, records `start_cwd = self.bash_cwd or self._active_bash_dir()`, refreshes header, spawns daemon worker thread running `self.bash_runner.run_command(...)` posting `BashOutputMessage` & `BashFinishedMessage` via `call_from_thread`.
- `on_bash_output_message` / `on_bash_finished_message`:
  - Discard stale `message.generation != self.bash_generation`.
  - On finish: sets `self.bash_running = False`, `self.bash_last_exit = result.returncode`. If `result.error`, appends error line to drawer and logs error. Updates `self.bash_cwd = result.cwd or self.bash_cwd`. When `_safe_norm_key(new_cwd) != _safe_norm_key(result.start_cwd)` and `safe_is_dir(new_cwd)` and `self.health_cache.get(new_cwd) not in {"denied", "offline"}`: syncs `pane_b_load_dir(new_cwd)` if `self._is_pane_b_active()` (when different from `pane_b_dir`), else syncs `_explorer_load_dir(new_cwd)` if `self.view_mode == "explorer"` (when different from `explorer_dir`) — preserving `#bash-input` focus!
- `action_bash_cancel(self) -> None`:
  - Guards `if isinstance(self.screen, ModalScreen): return`.
  - If `self.bash_running`: bumps `self.bash_generation` / cancels `self.bash_runner.cancel(up_to_generation=self.bash_generation)`, sets `self.bash_running = False`, appends `^C [cancelled]` to drawer, logs warning, refreshes header. Never quits `FolioApp`!
  - If idle and `#bash-input` focused: clears `#bash-input` value cleanly without quitting `FolioApp` (`F-10`).
- `action_bash_copy_output(self) -> None`:
  - Guards `if isinstance(self.screen, ModalScreen): return` (`F-10`).
  - Copies `drawer.plain_output_text()` via `copy_text_to_clipboard` catching `(ActionError, OSError)` cleanly; logs warning if output is empty or clipboard unavailable.
- `action_open_fullscreen_bash(self) -> None`:
  - Guards `if isinstance(self.screen, ModalScreen): return`.
  - Checks `self.bash_backend` (logs honest warning if missing).
  - Resolves healthy `cwd` from `self.bash_cwd` when `self.bash_drawer_open` is `True`, else from `self._active_bash_dir()` (validated via `safe_is_dir`, skipping cached offline/denied paths, falling back to `_safe_cwd()` or logging warning before `suspend()`).
  - Calls `with self.suspend(): subprocess.run(argv, cwd=launch_cwd, check=False)`, catching `(SuspendNotSupported, OSError, ValueError)` cleanly and logging honest warning without crashing (`F-6`). Rescans on clean return.
- `action_toggle_command_shell(self) -> None`:
  - Guards `if isinstance(self.screen, ModalScreen): return`.
  - Toggles `self.command_shell_pref` between `"bash"` and `"powershell"`, persists via `self.bookmarks.set_pref("command_shell", self.command_shell_pref)` catching `(BookmarkStorageError, OSError)`, refreshes surfaces, logs confirmation.
- `action_send_to_tool`:
  - Upgrades `choice.id == "__adhoc_pwsh__"` through `build_adhoc_command_spec(choice.command, preferred_shell=self.command_shell_pref, mode=choice.mode, use_marked=bool(target.marked), backend=self.bash_backend)`.
  - Passes `bash_backend=self.bash_backend` to `build_tool_argv(...)`.
  - Records command history when `choice.id in {"__adhoc_pwsh__", "__adhoc_bash__"}` (`F-7`).
- `action_escape_back`:
  - Right after `ModalScreen` guard, checks `if self.bash_drawer_open:` and closes `BashDrawer` cleanly (restoring Cockpit console and validated previous focus).
- `on_unmount`:
  - Calls `self.bash_runner.cancel()` unconditionally alongside existing worker cancel hooks.
- `FolioCommands._items`:
  - Registers Toggle Bash Drawer (`` ` `` / `Ctrl+T`), Fullscreen Bash (`Alt+!`), Toggle Bash/PowerShell mode (`Alt+B`), Stop Bash Command (`Ctrl+C`), and Copy Bash Output (`Alt+Y`).
