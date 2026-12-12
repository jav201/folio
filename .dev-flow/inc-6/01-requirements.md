# Requirements, folio revamp, increment 6

## User stories

**US-8.** As an engineer who knows Bash better than PowerShell on Windows and Linux, I want a built-in slide-up Bash terminal drawer right inside `folio` that detects Git Bash, WSL, or Linux Bash automatically, stays synced with my current folder, streams ANSI output, supports command history and `{path}`/`{dir}`/`{marked}` placeholders, and hands off to fullscreen Bash when needed, so that I run familiar Unix commands without leaving the file workbench.

**US-9.** As a keyboard-first operator, I want `folio`'s colon command bar and custom tool specifications to run via Bash by default on hosts with Bash installed while allowing one-key switching to PowerShell and graceful PowerShell fallback on hosts without Bash, so that everyday commands work smoothly across Windows and Linux.

## Requirements

### R-BASH-001 Cross-platform Bash backend detection and WSL path translation

- **Story:** US-8
- **Statement:** When Bash backend detection runs on Windows or POSIX hosts, the system shall prefer Git Bash over WSL on Windows, avoid System32 WSL stubs for Git Bash detection, locate POSIX Bash on Linux or macOS, and translate Windows drive paths to WSL mount paths.
- **Pass threshold:** 5/5 backend detection and WSL path translation invariants
- **Negative control:** a mutant that selects the System32 WSL stub ahead of Git Bash on Windows or fails to translate drive letters to `/mnt` paths

### R-BASH-002 Safe POSIX placeholder expansion and SGR-preserving ANSI sanitization

- **Story:** US-8
- **Statement:** When Bash command placeholders are expanded or terminal output chunks are sanitized, the system shall quote every substituted path with POSIX single-quoting rejecting NUL characters and strip dangerous OSC, DCS, and control escapes and preserve SGR color sequences.
- **Pass threshold:** 4/4 quoting and ANSI sanitization invariants
- **Negative control:** a mutant that substitutes unquoted paths allowing command substitution or leaks OSC 52 clipboard escape sequences

### R-BASH-003 Streaming Bash runner with synced cwd tracking, cancellation, and interactive handoff

- **Story:** US-8
- **Statement:** When a Bash command executes through the built-in runner, the system shall launch the detected backend via argument list without a shell wrapper, stream combined output chunks, track working directory changes via a sentinel marker, cap scrollback lines, and terminate the child process group on cancel or shutdown.
- **Pass threshold:** 5/5 streaming runner, cwd tracking, and process cleanup invariants
- **Negative control:** a mutant that drops sentinel working directory updates or leaves a child process alive after cancellation

### R-BASH-004 Bash-first tools integration and PowerShell fallback

- **Story:** US-9
- **Statement:** When an ad-hoc command or bash-kind tool specification builds an execution argument list, the system shall execute via the detected Bash backend by default on hosts with Bash available and fall back cleanly to PowerShell on hosts without Bash or with PowerShell selected.
- **Pass threshold:** 4/4 Bash-first tool and PowerShell fallback invariants
- **Negative control:** a mutant that ignores preferred PowerShell mode or fails to fall back to PowerShell when no Bash backend is detected

### R-BASH-005 Option A full-width slide-up BashDrawer widget with history and header

- **Story:** US-8
- **Statement:** While the built-in Bash drawer is open, the system shall render a full-width bottom drawer displaying the active backend badge, synced working directory, running or idle status, bounded SGR-sanitized output log, and a prompt input supporting Up and Down command history navigation.
- **Pass threshold:** 4/4 Bash drawer rendering and history invariants
- **Negative control:** a mutant that breaks Up and Down command history navigation or fails to display the active backend badge in the Bash drawer header

### R-BASH-006 Drawer toggle lifecycle, Cockpit console tucking, and KeyLegendBar hints

- **Story:** US-8
- **Statement:** When the operator toggles the built-in Bash drawer or closes it with Escape, the system shall keep the drawer hidden by default at zero height, tuck Cockpit console cleanly during drawer open state, restore Cockpit console and previous pane focus on close, and render single-line Bash drawer key hints within viewport width.
- **Pass threshold:** 4/4 drawer toggle, Cockpit tuck, and key legend invariants
- **Negative control:** a mutant that leaves the Bash drawer visible on initial startup or fails to tuck Cockpit console when the drawer opens

### R-BASH-007 Live Bash drawer command streaming, Ctrl+C cancellation, Alt+Y copy, and unmount cleanup

- **Story:** US-8
- **Statement:** When the operator submits a command in the Bash drawer, requests cancellation with Ctrl+C, copies output with Alt+Y, or unmounts the application, the system shall stream output asynchronously with generation guards, sync working directory updates, stop the active process group without quitting the application, copy plain output text, and terminate running child processes on unmount.
- **Pass threshold:** 5/5 live drawer execution, cancel, copy, and unmount invariants
- **Negative control:** a mutant that skips stopping the active Bash runner on Ctrl+C or skips process termination on unmount

### R-BASH-008 Fullscreen interactive Bash handoff via suspend

- **Story:** US-8
- **Statement:** When the operator invokes fullscreen interactive Bash handoff outside modal screens, the system shall launch the detected Bash backend interactively inside a suspended terminal context in the active directory and refresh workspace state on exit or log an honest warning without crashing on hosts lacking Bash.
- **Pass threshold:** 3/3 fullscreen interactive handoff invariants
- **Negative control:** a mutant that fails to suspend the application before launching fullscreen interactive Bash or crashes on missing Bash

### R-BASH-009 Alt+B shell preference persistence, Bash-first colon command routing, and palette registration

- **Story:** US-9
- **Statement:** When the operator toggles command shell preference with Alt+B or runs an ad-hoc command via the colon command bar, the system shall persist the chosen shell preference in bookmarks, route colon commands through Bash by default with PowerShell fallback, and register Bash drawer and shell toggle actions in the command palette.
- **Pass threshold:** 4/4 shell preference, colon routing, and palette registration invariants
- **Negative control:** a mutant that fails to persist the Alt+B command shell preference in bookmarks or ignores Bash-first routing for colon commands

## Slice

| Function | File | Requirements |
|---|---|---|
| detect_bash_backend | src/folio/bash_runner.py | R-BASH-001 |
| to_wsl_path | src/folio/bash_runner.py | R-BASH-001 |
| expand_bash_placeholders | src/folio/bash_runner.py | R-BASH-002 |
| sanitize_bash_ansi | src/folio/bash_runner.py | R-BASH-002 |
| build_bash_command_argv | src/folio/bash_runner.py | R-BASH-003, R-BASH-004 |
| build_interactive_argv | src/folio/bash_runner.py | R-BASH-003, R-BASH-008 |
| BashRunner.run_command | src/folio/bash_runner.py | R-BASH-003 |
| BashRunner.cancel | src/folio/bash_runner.py | R-BASH-003 |
| build_adhoc_bash_spec | src/folio/tools.py | R-BASH-004 |
| build_adhoc_command_spec | src/folio/tools.py | R-BASH-004, R-BASH-009 |
| build_tool_argv | src/folio/tools.py | R-BASH-004 |
| BashDrawer.compose | src/folio/widgets.py | R-BASH-005 |
| BashDrawer.refresh_header | src/folio/widgets.py | R-BASH-005 |
| BashDrawer.append_output | src/folio/widgets.py | R-BASH-005, R-BASH-007 |
| BashDrawer.step_history | src/folio/widgets.py | R-BASH-005 |
| KeyLegendBar.render | src/folio/widgets.py | R-BASH-006 |
| FolioApp.compose | src/folio/app.py | R-BASH-006 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-BASH-006 |
| FolioApp.action_toggle_bash_drawer | src/folio/app.py | R-BASH-006 |
| FolioApp.submit_bash_drawer_command | src/folio/app.py | R-BASH-007 |
| FolioApp.on_bash_output_message | src/folio/app.py | R-BASH-007 |
| FolioApp.on_bash_finished_message | src/folio/app.py | R-BASH-007 |
| FolioApp.action_bash_cancel | src/folio/app.py | R-BASH-007 |
| FolioApp.action_bash_copy_output | src/folio/app.py | R-BASH-007 |
| FolioApp.action_open_fullscreen_bash | src/folio/app.py | R-BASH-008 |
| FolioApp.action_toggle_command_shell | src/folio/app.py | R-BASH-009 |
| FolioApp.action_send_to_tool | src/folio/app.py | R-BASH-009 |
| FolioApp.action_escape_back | src/folio/app.py | R-BASH-006 |
| FolioApp.on_unmount | src/folio/app.py | R-BASH-007 |
| FolioCommands._items | src/folio/app.py | R-BASH-009 |
