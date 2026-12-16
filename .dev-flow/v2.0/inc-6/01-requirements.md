# Requirements, folio revamp, increment 6

## User stories

**US-8.** As an engineer who knows Bash better than PowerShell on Windows and Linux, I want a built-in slide-up Bash terminal drawer right inside `folio` that detects Git Bash, WSL, or Linux Bash automatically, stays synced with my current folder, streams ANSI output, supports command history and `{path}`/`{dir}`/`{marked}` placeholders, and hands off to fullscreen Bash when needed, so that I run familiar Unix commands without leaving the file workbench.

**US-9.** As a keyboard-first operator, I want `folio`'s colon command bar and custom tool specifications to run via Bash by default on hosts with Bash installed while allowing one-key switching to PowerShell and graceful PowerShell fallback on hosts without Bash, so that everyday commands work smoothly across Windows and Linux.

## Requirements

### R-BASH-001 Cross-platform Bash backend detection and WSL path translation

- **Story:** US-8
- **Statement:** When Bash backend detection runs on Windows or POSIX hosts, the system shall prefer Git Bash over WSL on Windows, exclude System32, SysWOW64, Sysnative, and WindowsApps stubs from Git Bash detection, locate POSIX Bash on Linux or macOS, translate Windows drive paths to WSL mount paths rejecting UNC, device, or relative paths, and map single-letter `/mnt` mounts back to Windows drive roots.
- **Pass threshold:** 5/5 backend detection and WSL path translation invariants
- **Negative control:** a mutant that selects the System32 WSL stub ahead of Git Bash on Windows or fails to translate drive letters to `/mnt` paths

### R-BASH-002 Single-pass POSIX placeholder expansion and SGR-preserving ANSI sanitization

- **Story:** US-8
- **Statement:** When Bash command placeholders are expanded or terminal output chunks are sanitized, the system shall perform single-pass placeholder substitution with POSIX single-quoting rejecting NUL characters and malformed indices, strip 7-bit and 8-bit OSC, DCS, SOS, PM, APC, charset, incomplete ESC, non-SGR CSI, and control escapes, and preserve only bounded 7-bit SGR color sequences.
- **Pass threshold:** 4/4 quoting and ANSI sanitization invariants
- **Negative control:** a mutant that substitutes placeholders without POSIX quoting or leaks OSC 52 or 8-bit CSI escape sequences

### R-BASH-003 Streaming Bash runner with EXIT-trap cwd tracking, process-group cancellation, and interactive handoff

- **Story:** US-8
- **Statement:** When a Bash command executes through the built-in runner, the system shall launch the detected backend via argument list without a shell wrapper, stream bounded binary output chunks batched for UI responsiveness, track working directory changes via an EXIT-trap framed sentinel marker, cap scrollback lines, handle spawn failures cleanly, and terminate the child process tree on cancel or shutdown.
- **Pass threshold:** 5/5 streaming runner, cwd tracking, and process cleanup invariants
- **Negative control:** a mutant that drops EXIT-trap sentinel working directory updates or leaves a child process alive after cancellation

### R-BASH-004 Bash-first tools integration and PowerShell fallback

- **Story:** US-9
- **Statement:** When an ad-hoc command or bash-kind tool specification builds an execution argument list, the system shall execute via the detected Bash backend by default on hosts with Bash available expanding command placeholders, trailing args, and interactive exit pause cleanly, and fall back to PowerShell on hosts without Bash or with PowerShell selected.
- **Pass threshold:** 4/4 Bash-first tool and PowerShell fallback invariants
- **Negative control:** a mutant that ignores preferred PowerShell mode or fails to fall back to PowerShell when no Bash backend is detected

### R-BASH-005 Option A full-width slide-up BashDrawer widget with MRU history and header

- **Story:** US-8
- **Statement:** While the built-in Bash drawer is open, the system shall render a full-width bottom drawer displaying the active backend badge, sanitized synced working directory, running or idle status, a wrap-enabled markup-disabled SGR-sanitized output log, and a prompt input supporting newest-first Up and Down command history navigation with draft restoration.
- **Pass threshold:** 4/4 Bash drawer rendering and history invariants
- **Negative control:** a mutant that breaks Up and Down command history navigation or fails to display the active backend badge in the Bash drawer header

### R-BASH-006 Drawer toggle lifecycle, Cockpit and EventLog tucking, and KeyLegendBar hints

- **Story:** US-8
- **Statement:** When the operator toggles the built-in Bash drawer via backtick outside inputs or Ctrl+T anywhere or closes it with Escape, the system shall keep the drawer hidden by default at zero height, tuck Cockpit console and expanded EventLog cleanly during drawer open state, guard log toggle during open state, restore Cockpit console and valid previous pane focus on close, and render single-line Bash drawer key hints taking precedence over visual and marked overrides within viewport width.
- **Pass threshold:** 5/5 drawer toggle, Cockpit tuck, and key legend invariants
- **Negative control:** a mutant that leaves the Bash drawer visible on initial startup or fails to tuck Cockpit console during drawer open state

### R-BASH-007 Live Bash drawer submission, streaming, Ctrl+C cancellation, Alt+Y copy, and unmount cleanup

- **Story:** US-8
- **Statement:** When the operator submits a command in the Bash drawer input, requests cancellation with Ctrl+C, copies output with Alt+Y outside modal screens, or unmounts the application, the system shall route input submission to asynchronous streaming with generation guards, sync active Pane B or Explorer only on real working directory changes to healthy folders, stop the active process group or clear idle input without quitting the application, copy plain output text safely, and terminate running child processes on unmount.
- **Pass threshold:** 5/5 live drawer execution, cancel, copy, and unmount invariants
- **Negative control:** a mutant that skips stopping the active Bash runner on Ctrl+C or skips process termination on unmount

### R-BASH-008 Fullscreen interactive Bash handoff via suspend

- **Story:** US-8
- **Statement:** When the operator invokes fullscreen interactive Bash handoff outside modal screens, the system shall verify a healthy working directory, launch the detected Bash backend interactively inside a suspended terminal context, refresh workspace state on exit, and log an honest warning without crashing on missing Bash or unsupported suspend environments.
- **Pass threshold:** 3/3 fullscreen interactive handoff invariants
- **Negative control:** a mutant that fails to suspend the application before launching fullscreen interactive Bash or crashes on missing Bash

### R-BASH-009 Alt+B shell preference persistence, Bash-first colon command routing, and palette registration

- **Story:** US-9
- **Statement:** When the application starts, the operator toggles command shell preference with Alt+B, or an ad-hoc command runs via the colon command bar, the system shall restore and persist the chosen shell preference in bookmarks, route colon commands through Bash by default with PowerShell fallback recording command history for both shells, and register Bash drawer, fullscreen handoff, and shell toggle actions in the command palette.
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
| FolioApp.is_cockpit_open | src/folio/app.py | R-BASH-006 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-BASH-006 |
| FolioApp.action_toggle_log | src/folio/app.py | R-BASH-006 |
| FolioApp.action_toggle_bash_drawer | src/folio/app.py | R-BASH-006 |
| FolioApp.on_input_submitted | src/folio/app.py | R-BASH-007 |
| FolioApp.on_key | src/folio/app.py | R-BASH-007 |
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
