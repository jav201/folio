# folio revamp inc-6 graph

## Nodes

detect_bash_backend
req: R-BASH-001
in: str? platform_name; Callable? which; Mapping? env; Callable? exists_fn
out: BashBackend?
func: detects Git Bash ahead of WSL on Windows skipping System32 stubs and locates POSIX bash on Linux or macOS returning None when unavailable
module: src/folio/bash_runner.py
examples: (T-180) Windows host with Git Bash and System32 wsl.exe -> returns `BashBackend(kind="git-bash", label="GIT BASH")`; Linux host -> `kind="posix-bash"`

to_wsl_path
req: R-BASH-001
in: str win_path
out: str
func: translates Windows drive paths and extended-length prefixes to WSL /mnt mount paths preserving POSIX paths and rejecting NUL
module: src/folio/bash_runner.py
examples: (T-181) `r"C:\Users\dev\ecu"` -> `"/mnt/c/Users/dev/ecu"`; `r"\\?\D:\cal"` -> `"/mnt/d/cal"`

expand_bash_placeholders
req: R-BASH-002
in: str cmd; str path; str dir_path; Sequence[str] marked; str backend_kind
out: str
func: substitutes {path}, {dir}, {name}, {stem}, {marked}, and {marked[i]} using strict POSIX shlex.quote rejecting NUL bytes and translating WSL paths when needed
module: src/folio/bash_runner.py
examples: (T-182) `echo {path}` with `"O'Brien $(id).a2l"` -> single-quoted literal preventing command substitution; NUL byte raises `ValueError`

sanitize_bash_ansi
req: R-BASH-002
in: str text
out: str
func: strips OSC, DCS, APC, non-SGR CSI, standalone ESC, and C0/C1 controls while preserving valid SGR color sequences and tabs/newlines
module: src/folio/bash_runner.py
examples: (T-183) `"\x1b]52;c;ZGF0YQ==\x07\x1b[32mOK\x1b[0m\x1b[2J"` -> `"\x1b[32mOK\x1b[0m"`

build_bash_command_argv
req: R-BASH-003, R-BASH-004
in: BashBackend backend; str command; str cwd
out: list[str]
func: builds explicit argv list for git-bash, wsl, or posix-bash without shell=True rejecting NUL bytes
module: src/folio/bash_runner.py
examples: (T-184) WSL backend with `C:\proj` and `ls -la` -> `[wsl_exe, "--cd", "/mnt/c/proj", "bash", "-c", "ls -la"]`

build_interactive_argv
req: R-BASH-003, R-BASH-008
in: BashBackend backend; str cwd
out: list[str]
func: builds interactive fullscreen Bash argv list for app.suspend handoff across git-bash, wsl, and posix-bash
module: src/folio/bash_runner.py
examples: (T-185) posix-bash backend -> `[bash_exe, "-i"]`; wsl.exe backend with `C:\proj` -> `[wsl_exe, "--cd", "/mnt/c/proj"]`

BashRunner.run_command
req: R-BASH-003
in: BashRunner self; BashBackend backend; str command; str cwd; int generation; Callable? on_output; Callable? on_finish
out: BashRunResult
func: executes Bash command via argv Popen with random CWD sentinel tracking, bounded line streaming, ANSI sanitization, scrollback cap, and unconditional cleanup
module: src/folio/bash_runner.py
examples: (T-186) `"cd sub && pwd"` -> streams sanitized output and returns `BashRunResult(returncode=0, cwd=".../sub")`

BashRunner.cancel
req: R-BASH-003
in: BashRunner self
out: bool
func: terminates active Bash child process group escalating SIGTERM to SIGKILL cleanly without leaving orphan processes
module: src/folio/bash_runner.py
examples: (T-187) long-running `"sleep 30"` cancelled mid-flight -> returns `True`, process exits quickly, `BashRunResult(cancelled=True)`

build_adhoc_bash_spec
req: R-BASH-004
in: str command_text; str mode; bool use_marked
out: ToolSpec
func: constructs an ad-hoc bash-kind ToolSpec for colon command execution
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
func: builds explicit argv list and cwd for argv, pwsh_alias, ps1, and bash tool specs using safe POSIX placeholder quoting for bash kind
module: src/folio/tools.py
examples: (T-190) `kind="bash"` spec with tricky filename -> POSIX-quoted argv list without shell=True

BashDrawer.compose
req: R-BASH-005
in: BashDrawer self
out: ComposeResult
func: composes #bash-header, bounded markup-disabled #bash-log RichLog, and #bash-prompt-row with #bash-input
module: src/folio/widgets.py
examples: (T-191) mounted BashDrawer contains `#bash-header`, `#bash-log` (`markup=False`), and `#bash-input`

BashDrawer.refresh_header
req: R-BASH-005
in: BashDrawer self; BashBackend? backend; str cwd; bool running; int? last_exit; str shell_pref
out: None
func: renders single-line elevated BashDrawer header showing backend badge, sanitized cwd, status pill, and quick shortcut hints
module: src/folio/widgets.py
examples: (T-192) running state with posix-bash -> header renders `BASH`, sanitized `cwd`, and `RUNNING` pill within width

BashDrawer.append_output
req: R-BASH-005, R-BASH-007
in: BashDrawer self; str line; bool is_command_echo
out: None
func: writes SGR-sanitized ANSI Rich.Text into #bash-log without markup parsing and appends plain text into bounded scrollback deque
module: src/folio/widgets.py
examples: (T-193) ANSI green + OSC 52 + `[bold red]` line -> strips OSC 52, preserves green SGR, renders `[bold red]` literally

BashDrawer.step_history
req: R-BASH-005
in: BashDrawer self; int delta; Sequence[str] history
out: None
func: steps Up and Down through persisted command history stashing and restoring unsent draft input
module: src/folio/widgets.py
examples: (T-194) draft `"ec"` -> Up loads last command, Down restores `"ec"`

KeyLegendBar.render
req: R-BASH-006
in: KeyLegendBar self
out: Text
func: renders single-line packed BashDrawer key hints (Run, Hist, Stop, Copy, Full, Close) within content_size.width when BashDrawer is focused
module: src/folio/widgets.py
examples: (T-195) focused `#bash-input` at 80x24 and 120x34 -> single-line legend with `Run`, `Stop`, `Full`, `Close` within `content_size.width`

FolioApp.compose
req: R-BASH-006
in: FolioApp self
out: ComposeResult
func: mounts BashDrawer as #bash-drawer hidden by default (zero startup chrome height) above KeyLegendBar
module: src/folio/app.py
examples: (T-196) initial mount -> `#bash-drawer` has class `hidden` (height 0)

FolioApp.refresh_surfaces
req: R-BASH-006
in: FolioApp self
out: None
func: tucks CockpitConsole while bash_drawer_open is True, unhides #bash-drawer with responsive height, syncs drawer header, and restores CockpitConsole on close
module: src/folio/app.py
examples: (T-197) opening BashDrawer on 150x44 big screen -> `#cockpit-console` hidden and `#bash-drawer` visible; closing restores `#cockpit-console`

FolioApp.action_toggle_bash_drawer
req: R-BASH-006
in: FolioApp self
out: None
func: guards ModalScreen, toggles bash_drawer_open, syncs bash_cwd from active pane, focuses #bash-input on open, and restores previous focus on close
module: src/folio/app.py
modify: [Data: FolioApp.bash_drawer_open] (replace); [Data: FolioApp.bash_cwd] (replace)
examples: (T-198) press `` ` `` or `Ctrl+T` -> opens `#bash-drawer`, syncs `bash_cwd`, focuses `#bash-input`; `Ctrl+T` closes and restores focus

FolioApp.submit_bash_drawer_command
req: R-BASH-007
in: FolioApp self; str raw_cmd
out: None
func: validates backend, expands placeholders safely, records command history, bumps bash_generation, and spawns streaming BashRunner worker thread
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
func: discards stale-generation finished results, updates bash_running and last_exit, syncs updated cwd into drawer and Explorer, and refreshes header
module: src/folio/app.py
modify: [Data: FolioApp.bash_running] (replace); [Data: FolioApp.bash_cwd] (replace)
examples: (T-201) finished `cd sub` result -> updates `bash_cwd` and syncs Explorer directory without stealing `#bash-input` focus

FolioApp.action_bash_cancel
req: R-BASH-007
in: FolioApp self
out: None
func: cancels running BashRunner process group cleanly without quitting FolioApp and logs cancellation notice
module: src/folio/app.py
examples: (T-202) press `Ctrl+C` while `"sleep 20"` runs in BashDrawer -> kills child process and keeps `FolioApp` running

FolioApp.action_bash_copy_output
req: R-BASH-007
in: FolioApp self
out: None
func: copies plain scrollback output from BashDrawer to OS clipboard without crashing when clipboard is empty or unavailable
module: src/folio/app.py
examples: (T-203) press `Alt+Y` after command output -> copies plain text to clipboard and logs confirmation

FolioApp.action_open_fullscreen_bash
req: R-BASH-008
in: FolioApp self
out: None
func: guards ModalScreen, suspends Textual app to launch interactive Bash in active cwd, rescans on exit, or logs warning when Bash is absent
module: src/folio/app.py
examples: (T-204) press `Alt+!` -> enters `self.suspend()`, runs `build_interactive_argv` in active cwd, and rescans; missing Bash logs warning without crashing

FolioApp.action_toggle_command_shell
req: R-BASH-009
in: FolioApp self
out: None
func: guards ModalScreen, toggles command_shell_pref between bash and powershell, persists preference in bookmarks catching storage errors, and refreshes header
module: src/folio/app.py
modify: [Data: FolioApp.command_shell_pref] (replace)
examples: (T-205) press `Alt+B` -> toggles `"bash"` to `"powershell"` and persists `bookmarks.get_pref("command_shell") == "powershell"`

FolioApp.action_send_to_tool
req: R-BASH-009
in: FolioApp self; str initial_query
out: None
func: upgrades ad-hoc colon command choice through build_adhoc_command_spec honoring command_shell_pref with automatic PowerShell fallback
module: src/folio/app.py
examples: (T-206) ad-hoc `:` command with `command_shell_pref="bash"` and Bash present -> executes via `kind="bash"`; `"powershell"` runs `kind="pwsh_alias"`

FolioApp.action_escape_back
req: R-BASH-006
in: FolioApp self
out: None
func: closes BashDrawer cleanly on Escape restoring Cockpit console and previous pane focus
module: src/folio/app.py
modify: [Data: FolioApp.bash_drawer_open] (replace)
examples: (T-207) press `Esc` while BashDrawer is open -> sets `bash_drawer_open=False` and restores previous focus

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
