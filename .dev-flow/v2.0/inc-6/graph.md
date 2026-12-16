# folio revamp inc-6 graph

## Nodes

detect_bash_backend
req: R-BASH-001
in: str? platform_name; Callable? which; Mapping? env; Callable? exists_fn
out: BashBackend?
func: detects Git Bash ahead of WSL on Windows checking ProgramW6432 and skipping System32/SysWOW64/Sysnative/WindowsApps stubs and locates POSIX bash on Linux or macOS returning None when unavailable
module: src/folio/bash_runner.py
examples: (T-180) Windows host with Git Bash and System32 wsl.exe -> returns `BashBackend(kind="git-bash", label="GIT BASH")`; Linux host -> `kind="posix-bash"`

to_wsl_path
req: R-BASH-001
in: str win_path
out: str
func: translates Windows drive paths and extended-length prefixes to WSL /mnt mount paths rejecting UNC, device, drive-relative, non-drive, or NUL paths while preserving valid POSIX paths
module: src/folio/bash_runner.py
examples: (T-181) `r"C:\Users\dev\ecu"` -> `"/mnt/c/Users/dev/ecu"`; `r"\\?\D:\cal"` -> `"/mnt/d/cal"`; `r"\\server\share"` -> `""`

expand_bash_placeholders
req: R-BASH-002
in: str cmd; str path; str dir_path; Sequence[str] marked; str backend_kind
out: str
func: performs single-pass regex substitution for {path}, {dir}, {name}, {stem}, {marked}, and {marked[i]} using strict POSIX shlex.quote rejecting NUL bytes and malformed indices with PureWindowsPath name/stem support
module: src/folio/bash_runner.py
examples: (T-182) `echo {path}` with `"/tmp/dir_{dir}/O'Brien $(id).a2l"` -> single-pass single-quoted literal preventing re-substitution and command substitution; NUL or `{marked[-1]}` raises `ValueError`

sanitize_bash_ansi
req: R-BASH-002
in: str text
out: str
func: normalizes CR/LF, strips 7-bit and 8-bit OSC/DCS/SOS/PM/APC, 8-bit CSI, non-SGR CSI, charset/incomplete ESC, and C0/C1 controls while preserving only bounded 7-bit SGR color sequences and tabs/newlines
module: src/folio/bash_runner.py
examples: (T-183) `"\x1b]52;c;ZGF0YQ==\x07\x9b31mX\x1b(B\x1b[32mOK\x1b[0m\x1b[2J\x1b[3"` -> `"X\x1b[32mOK\x1b[0m"`

build_bash_command_argv
req: R-BASH-003, R-BASH-004
in: BashBackend backend; str command; str cwd
out: list[str]
func: builds explicit argv list for git-bash, wsl.exe (using --cd only for valid POSIX wsl_cwd and -- before bash), legacy bash.exe, or posix-bash without shell=True rejecting NUL bytes
module: src/folio/bash_runner.py
examples: (T-184) wsl.exe backend with `C:\proj` and `ls -la` -> `[wsl_exe, "--cd", "/mnt/c/proj", "--", "bash", "-c", "ls -la"]`; System32 `bash.exe` omits `--cd`

build_interactive_argv
req: R-BASH-003, R-BASH-008
in: BashBackend backend; str cwd
out: list[str]
func: builds interactive fullscreen Bash argv list for app.suspend handoff across git-bash, wsl.exe (validating --cd), legacy bash.exe (omitting --cd), and posix-bash
module: src/folio/bash_runner.py
examples: (T-185) posix-bash backend -> `[bash_exe, "-i"]`; wsl.exe backend with `C:\proj` -> `[wsl_exe, "--cd", "/mnt/c/proj"]`; UNC cwd omits `--cd`

BashRunner.run_command
req: R-BASH-003
in: BashRunner self; BashBackend backend; str command; str cwd; int generation; Callable? on_output; Callable? on_finish
out: BashRunResult
func: executes Bash command via argv Popen with EXIT-trap framed CWD sentinel, generation-safe cancellation checks, bounded binary UTF-8 streaming batched for UI responsiveness, spawn error handling, and unconditional local proc cleanup
module: src/folio/bash_runner.py
examples: (T-186) `"cd sub; exit 7"` -> tracks `cwd=".../sub"` and `returncode=7` via EXIT-trap sentinel; `OSError` spawn invokes `on_finish` with `returncode=-1`

BashRunner.cancel
req: R-BASH-003
in: BashRunner self; int? up_to_generation
out: bool
func: records cancellation generation under lock and terminates active Bash process tree outside lock via taskkill /F /T on Windows or killpg SIGTERM->SIGKILL on POSIX without leaving orphan processes
module: src/folio/bash_runner.py
examples: (T-187) long-running `"sleep 30"` cancelled mid-flight -> returns `True`, process group exits quickly, `BashRunResult(cancelled=True)`

build_adhoc_bash_spec
req: R-BASH-004
in: str command_text; str mode; bool use_marked
out: ToolSpec
func: constructs an ad-hoc bash-kind ToolSpec for colon command execution with interactive pause support
module: src/folio/tools.py
examples: (T-188) `"grep -n foo {path}"` -> `ToolSpec(id="__adhoc_bash__", kind="bash", ...)`

build_adhoc_command_spec
req: R-BASH-004, R-BASH-009
in: str command_text; str preferred_shell; str mode; bool use_marked; BashBackend? backend
out: ToolSpec
func: selects Bash ToolSpec by default when preferred_shell is bash and backend is available and falls back to PowerShell otherwise
module: src/folio/tools.py
examples: (T-189) `preferred_shell="bash"` with backend -> `kind="bash"`; `preferred_shell="powershell"` or missing backend -> `kind="pwsh_alias"`

build_tool_argv
req: R-BASH-004
in: ToolSpec spec; ToolTarget target; str? platform_name; Callable? which; BashBackend? bash_backend
out: tuple[list[str], str]
func: builds explicit argv list and cwd for argv, pwsh_alias, ps1, and bash tool specs expanding command placeholders, trailing spec.args with POSIX/WSL quoting, and interactive pause_on_exit
module: src/folio/tools.py
examples: (T-190) `kind="bash"` spec with tricky filename and `args=("{path}",)` -> POSIX-quoted argv list without shell=True

BashDrawer.compose
req: R-BASH-005
in: BashDrawer self
out: ComposeResult
func: composes markup-disabled #bash-header, wrap-enabled min_width=20 #bash-log RichLog, and #bash-prompt-row with markup-disabled prefix and #bash-input
module: src/folio/widgets.py
examples: (T-191) mounted BashDrawer contains `#bash-header` (`markup=False`), `#bash-log` (`markup=False`, `wrap=True`, `min_width=20`), and `#bash-input`

BashDrawer.refresh_header
req: R-BASH-005
in: BashDrawer self; BashBackend? backend; str cwd; bool running; int? last_exit; str shell_pref
out: None
func: renders single-line elevated BashDrawer header showing backend badge, shell preference pill, sanitized cwd, status pill, and quick shortcut hints
module: src/folio/widgets.py
examples: (T-192) running state with posix-bash -> header renders `BASH`, sanitized `cwd`, and `RUNNING` pill within width

BashDrawer.append_output
req: R-BASH-005, R-BASH-007
in: BashDrawer self; str text_chunk; bool is_command_echo
out: None
func: writes SGR-sanitized ANSI Rich.Text lines into #bash-log without markup parsing and appends plain text into bounded scrollback deque
module: src/folio/widgets.py
examples: (T-193) ANSI green + OSC 52 + 8-bit CSI + `[bold red]` line -> strips dangerous escapes, preserves green SGR, renders `[bold red]` literally

BashDrawer.step_history
req: R-BASH-005
in: BashDrawer self; int delta; Sequence[str] history
out: None
func: navigates MRU newest-first command history on Up (delta=-1, index 0..N-1) and Down (delta=+1, back to -1) stashing and restoring unsent draft input under prevent(Input.Changed)
module: src/folio/widgets.py
examples: (T-194) MRU `["cmd2", "cmd1"]` with draft `"ec"` -> Up loads `"cmd2"`, Up loads `"cmd1"`, Down loads `"cmd2"`, Down restores `"ec"`

KeyLegendBar.render
req: R-BASH-006
in: KeyLegendBar self
out: Text
func: checks focused BashDrawer before visual_active and marked_n overrides and renders single-line packed BashDrawer key hints within content_size.width
module: src/folio/widgets.py
examples: (T-195) focused `#bash-input` (even with marked items) at 80x24 and 120x34 -> single-line legend with `Run`, `Stop`, `Full`, `Close` within `content_size.width`

FolioApp.compose
req: R-BASH-006
in: FolioApp self
out: ComposeResult
func: mounts BashDrawer as #bash-drawer hidden by default (zero startup chrome height) above KeyLegendBar
module: src/folio/app.py
examples: (T-196) initial mount -> `#bash-drawer` has class `hidden` (height 0)

FolioApp.is_cockpit_open
req: R-BASH-006
in: FolioApp self
out: bool
func: returns False whenever bash_drawer_open is True so CockpitConsole tucks while BashDrawer is open and restores on close
module: src/folio/app.py
examples: (T-210) Big Screen with `cockpit_console_open=True` and `bash_drawer_open=True` -> `is_cockpit_open` returns `False`

FolioApp.refresh_surfaces
req: R-BASH-006
in: FolioApp self
out: None
func: tucks CockpitConsole and expanded EventLog while bash_drawer_open is True, unhides #bash-drawer with responsive height (8/11/14), syncs drawer header, and restores surfaces on close
module: src/folio/app.py
examples: (T-197) opening BashDrawer on 150x44 and 80x24 (with EventLog open) -> `#cockpit-console` hidden, `#event-log` tucked to height 1, `#bash-drawer` visible; closing restores prior state

FolioApp.action_toggle_log
req: R-BASH-006
in: FolioApp self
out: None
func: guards log/cockpit toggle while bash_drawer_open is True so pressing l does not mutate tucked Cockpit or expand EventLog over BashDrawer
module: src/folio/app.py
examples: (T-211) press `l` while BashDrawer is open -> `cockpit_console_open` and `log_open` remain unchanged

FolioApp.action_toggle_bash_drawer
req: R-BASH-006
in: FolioApp self; bool allow_in_input
out: None
func: guards ModalScreen and optional Input focus (backtick passes allow_in_input=False, Ctrl+T passes True), toggles bash_drawer_open, seeds bash_cwd from active pane dir, focuses #bash-input on open, and restores validated visible focus on close
module: src/folio/app.py
modify: [Data: FolioApp.bash_drawer_open] (replace); [Data: FolioApp.bash_cwd] (replace)
examples: (T-198) press `` ` `` inside `#filter-input` -> stays literal; press `Ctrl+T` -> opens `#bash-drawer` focusing `#bash-input`; `Ctrl+T` closes and restores valid visible focus

FolioApp.on_input_submitted
req: R-BASH-007
in: FolioApp self; Input.Submitted event
out: None
func: routes #bash-input submission by clearing input under prevent(Input.Changed), resetting history navigation, and invoking submit_bash_drawer_command while preserving #filter-input handling
module: src/folio/app.py
examples: (T-212) press Enter in `#bash-input` with `"echo ok"` -> clears input and executes `"echo ok"` via `submit_bash_drawer_command`

FolioApp.on_key
req: R-BASH-007
in: FolioApp self; Key event
out: None
func: guards ModalScreen and routes Ctrl+C (to action_bash_cancel) and Up/Down (to BashDrawer.step_history) when BashDrawer is open
module: src/folio/app.py
examples: (T-213) press `Ctrl+C` or `Up`/`Down` while `#bash-input` is focused -> intercepts cleanly without quitting app or moving background pane cursor

FolioApp.submit_bash_drawer_command
req: R-BASH-007
in: FolioApp self; str raw_cmd
out: None
func: validates backend, expands placeholders safely, records command history, bumps bash_generation, records start_cwd, and spawns streaming BashRunner worker thread
module: src/folio/app.py
modify: [Data: FolioApp.bash_generation] (replace); [Data: FolioApp.bash_running] (replace)
examples: (T-199) submit `"echo hello && cd sub"` in `#bash-input` -> streams `"hello"` into `#bash-log` and syncs `bash_cwd` to `sub`

FolioApp.on_bash_output_message
req: R-BASH-007
in: FolioApp self; BashOutputMessage message
out: None
func: discards stale-generation output chunks and appends active chunk to BashDrawer log
module: src/folio/app.py
examples: (T-200) stale generation 1 output arriving after generation 2 started -> ignored cleanly

FolioApp.on_bash_finished_message
req: R-BASH-007
in: FolioApp self; BashFinishedMessage message
out: None
func: discards stale-generation finished results, updates bash_running and last_exit, syncs bash_cwd, and loads active Pane B or Explorer directory only when cwd actually changed from start_cwd to a healthy directory preserving #bash-input focus
module: src/folio/app.py
modify: [Data: FolioApp.bash_running] (replace); [Data: FolioApp.bash_cwd] (replace)
examples: (T-201) finished `cd sub` result -> updates `bash_cwd` and syncs active Pane B or Explorer without stealing focus; plain `echo hi` leaves panes unchanged

FolioApp.action_bash_cancel
req: R-BASH-007
in: FolioApp self
out: None
func: guards ModalScreen, cancels running BashRunner process group or clears idle #bash-input without quitting FolioApp, and logs cancellation notice
module: src/folio/app.py
examples: (T-202) press `Ctrl+C` while `"sleep 20"` runs -> kills child process keeping app alive; `Ctrl+C` when idle clears `#bash-input`

FolioApp.action_bash_copy_output
req: R-BASH-007
in: FolioApp self
out: None
func: guards ModalScreen and copies plain scrollback output from BashDrawer to OS clipboard catching ActionError and OSError cleanly
module: src/folio/app.py
examples: (T-203) press `Alt+Y` after command output -> copies plain text to clipboard and logs confirmation without crashing on clipboard failure

FolioApp.action_open_fullscreen_bash
req: R-BASH-008
in: FolioApp self
out: None
func: guards ModalScreen, validates healthy cwd via safe_is_dir, suspends Textual app to launch interactive Bash catching SuspendNotSupported/OSError/ValueError, rescans on exit, or logs warning when Bash is absent
module: src/folio/app.py
examples: (T-204) press `Alt+!` -> enters `self.suspend()`, runs `build_interactive_argv` in active cwd, and rescans; `SuspendNotSupported` or missing Bash logs warning without crashing

FolioApp.action_toggle_command_shell
req: R-BASH-009
in: FolioApp self
out: None
func: guards ModalScreen, toggles command_shell_pref between bash and powershell, persists preference in bookmarks catching storage errors, and refreshes header
module: src/folio/app.py
modify: [Data: FolioApp.command_shell_pref] (replace)
examples: (T-205) press `Alt+B` -> toggles `"bash"` to `"powershell"` and persists `bookmarks.get_pref("command_shell") == "powershell"` (restored on next startup)

FolioApp.action_send_to_tool
req: R-BASH-009
in: FolioApp self; str initial_query
out: None
func: upgrades ad-hoc colon command choice through build_adhoc_command_spec honoring command_shell_pref with PowerShell fallback, passes bash_backend to build_tool_argv, and records command history for both __adhoc_pwsh__ and __adhoc_bash__
module: src/folio/app.py
examples: (T-206) ad-hoc `:` command with `command_shell_pref="bash"` and Bash present -> executes via `kind="bash"` and records command history; `"powershell"` runs `kind="pwsh_alias"`

FolioApp.action_escape_back
req: R-BASH-006
in: FolioApp self
out: None
func: checks bash_drawer_open first after ModalScreen guard and closes BashDrawer cleanly restoring Cockpit console and validated visible focus
module: src/folio/app.py
modify: [Data: FolioApp.bash_drawer_open] (replace)
examples: (T-207) press `Esc` while BashDrawer is open -> sets `bash_drawer_open=False` and restores valid visible focus

FolioApp.on_unmount
req: R-BASH-007
in: FolioApp self
out: None
func: invokes bash_runner.cancel alongside existing worker cancel hooks so no Bash subprocess leaks after shutdown
module: src/folio/app.py
examples: (T-208) unmount while Bash command runs -> signals `bash_runner.cancel()` and terminates child process group

FolioCommands._items
req: R-BASH-009
in: FolioCommands self
out: list[tuple[str, str, Callable]]
func: registers Bash Drawer toggle, Fullscreen Bash, Toggle Bash/PowerShell mode, Stop Bash command, and Copy Bash output in Command Palette
module: src/folio/app.py
examples: (T-209) `_items()` includes Bash Drawer, Fullscreen Bash (`Alt+!`), and Shell Mode (`Alt+B`) commands

## Entities

[Data: FolioApp.bash_drawer_open]
in: bool
desc: whether the Option A full-width slide-up Bottom Bash Drawer is currently open

[Data: FolioApp.bash_running]
in: bool
desc: whether a BashRunner command is currently executing inside the Bash Drawer

[Data: FolioApp.bash_generation]
in: int
desc: monotonic generation counter discarding stale BashOutputMessage and BashFinishedMessage events

[Data: FolioApp.bash_cwd]
in: str
desc: active synced working directory of the built-in Bash Drawer

[Data: FolioApp.command_shell_pref]
in: str
desc: persisted operator preference ("bash" or "powershell") for ad-hoc colon commands
