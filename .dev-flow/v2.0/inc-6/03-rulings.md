# Rulings — inc-6

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-4 | E3 | BLOCKER | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-5 | E3 | MAJOR | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-6 | E3 | MAJOR | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-7 | E3 | MAJOR | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-8 | E3 | MAJOR | fixed | `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-9 | E3 | MAJOR | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-10 | E3 | MAJOR | fixed | `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-11 | E3 | MINOR | fixed | `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md` |
| F-12 | E5 | MAJOR | fixed | `src/folio/tools.py`, `tests/test_inc6_core.py` |
| F-13 | E5 | MAJOR | fixed | `src/folio/bash_runner.py`, `tests/test_inc6_core.py` |
| F-14 | E5 | MAJOR | fixed | `src/folio/bash_runner.py`, `tests/test_inc6_core.py` |
| F-15 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc6_ui.py` |
| F-16 | E5 | MAJOR | fixed | `src/folio/tools.py`, `tests/test_inc6_core.py` |
| F-17 | E5 | MINOR | fixed | `.dev-flow/inc-6/01-requirements.md`, `.dev-flow/inc-6/interfaces.md`, `.dev-flow/inc-6/graph.md`, `src/folio/app.py`, `tests/test_inc6_ui.py` |
| F-18 | E5 | MINOR | fixed | `src/folio/widgets.py`, `tests/test_inc6_ui.py` |
| F-19 | E5 | MINOR | fixed | `src/folio/bash_runner.py`, `tests/test_inc6_core.py` |

## Notes

- **F-1 (BLOCKER, fixed):** Pinned single-pass regex substitution in `expand_bash_placeholders` so substituted path values containing `{dir}`/`{path}` are never re-scanned (preventing CWE-78 single-quote breakout), up-front NUL rejection across all inputs, strict ASCII non-negative integer parsing for `{marked[i]}`, and `PureWindowsPath` name/stem extraction on Windows paths.
- **F-2 (BLOCKER, fixed):** Replaced trailing `; printf ...` CWD wrapper with an `EXIT`-trap wrapper using `builtin printf` and `"$PWD"` with start+end framing (`<SENTINEL>:<pwd>:<SENTINEL>`), suppressing the single synthetic newline before the sentinel so `exit 0`, `exit N`, `set -e`, shadowed `printf`, and newline paths all behave reliably.
- **F-3 (BLOCKER, fixed):** Pinned `taskkill /F /T /PID <pid>` Windows process-tree teardown and POSIX `os.killpg` escalation outside `_lock`, generation-safe `_active_gen`/`_cancel_before_gen` tracking and local `proc` reaping (`self._proc is proc`), binary stdout `readline(MAX_LINE_BYTES)` with incremental UTF-8 decoder + excess-line drain + 40 ms / 64-line output batching + per-run line cap, and `Popen` `OSError`/`ValueError` handling always invoking `on_finish`.
- **F-4 (BLOCKER, fixed):** Added explicit Slice, Interface, and Graph nodes for `FolioApp.on_input_submitted`, `FolioApp.on_key`, `FolioApp.is_cockpit_open`, and `FolioApp.action_toggle_log`; parameterized `action_toggle_bash_drawer(self, allow_in_input: bool = True)` so `grave_accent` passes `False` (staying literal inside `Input`) while `ctrl+t` passes `True` (toggling open/closed from `#bash-input`).
- **F-5 (MAJOR, fixed):** Hardened `sanitize_bash_ansi` to strip 8-bit CSI (`\x9b`), 8-bit string sequences (`\x98`/`\x9d`/`\x9e`/`\x9f`/`\x90`), 3-byte charset ESC (`\x1b(B`), trailing incomplete ESC/CSI, and remaining C0/C1 controls while preserving only bounded 7-bit SGR (`^\x1b\[[0-9;:]{0,64}m$`).
- **F-6 (MAJOR, fixed):** Tightened `to_wsl_path` to reject UNC/device/drive-relative/non-drive paths (`""`), `from_wsl_path` to require single-letter `/mnt/<drive>` mapping `/mnt/c` to `C:\` without mangling `/mnt/cdrom`, `build_bash_command_argv`/`build_interactive_argv` to pass `--cd <wsl_cwd>` only for `wsl.exe` (with `--` before `bash`) and omit `--cd` for legacy `System32\bash.exe`, `detect_bash_backend` to check `%ProgramW6432%` and exclude `\system32\`/`\syswow64\`/`\sysnative\`/`\windowsapps\`, and `action_open_fullscreen_bash` to validate `cwd` via `safe_is_dir` and catch `(SuspendNotSupported, OSError, ValueError)`.
- **F-7 (MAJOR, fixed):** Pinned command history recording for both `__adhoc_pwsh__` and `__adhoc_bash__` in `action_send_to_tool`, passing `bash_backend=self.bash_backend` into `build_tool_argv`, full `spec.args` (WSL-aware POSIX quoting) and interactive `pause_on_exit` support for `kind="bash"` in `build_tool_argv`, and startup restoration of `self.command_shell_pref` from `bookmarks.get_pref("command_shell", "bash")`.
- **F-8 (MAJOR, fixed):** Pinned the exact MRU newest-first history state machine on `BashDrawer` (`_history_index=-1` draft, Up `delta=-1` stepping `0..len-1`, Down `delta=+1` stepping back to `-1` restoring draft, guarded with `inp.prevent(Input.Changed)`).
- **F-9 (MAJOR, fixed):** Pinned responsive `#bash-drawer` height (`8`/`11`/`14`), `#event-log` tucking to height `1` while `bash_drawer_open`, `action_toggle_log` guard, `RichLog(..., min_width=20, wrap=True, markup=False)`, `KeyLegendBar.render()` checking BashDrawer focus before both `visual_active` and `marked_n > 0`, and `tui_lint`-clean CSS (`#bash-input { height: 1; border: none; }`, `#bash-input:focus`, `#bash-log:focus`, `markup=False` on `Static`s).
- **F-10 (MAJOR, fixed):** Seeded `bash_cwd` from active pane dir, stored `start_cwd` per run so Explorer only syncs on real directory changes to healthy folders, added `ModalScreen` guards on all Bash actions and `on_key` Bash branches, placed `bash_drawer_open` first in `action_escape_back`, validated `_bash_prev_focus_id` is mounted and visible on close, caught `(ActionError, OSError)` in `action_bash_copy_output`, and cleared `#bash-input` on idle `Ctrl+C`.
- **F-11 (MINOR, fixed):** Documented the legacy VT/XTerm `Alt+B`/`Alt+!` fallback via `Ctrl+P` Command Palette (`FolioCommands._items`) and the 4-file-budget scope note preserving `action_adhoc_pwsh` and leaving `op_modals.py` untouched.
- **F-12 (MAJOR, fixed):** Replaced `_expand_tokens` for `kind="bash"` `spec.args` in `src/folio/tools.py` with single-pass `_expand_bash_tool_args` so paths containing `{dir}`/`{path}` are never double-expanded and composite WSL args like `--file={path}` translate cleanly.
- **F-13 (MAJOR, fixed):** Moved pre-spawn cancelled-generation `on_finish(res)` callback invocation outside `self._lock` in `BashRunner.run_command` to prevent re-entrant lock deadlocks.
- **F-14 (MAJOR, fixed):** Updated POSIX `_terminate_process_tree` to probe remaining process-group liveness via `os.killpg(pgid, 0)` even after parent shell exit and escalate to `SIGKILL` for descendants trapping `SIGTERM`.
- **F-15 (MAJOR, fixed):** Updated `FolioApp.action_open_fullscreen_bash` to use `self.bash_cwd` only when `self.bash_drawer_open` is `True`, falling back to `self._active_bash_dir()` when closed so `Alt+!` never launches in a stale folder.
- **F-16 (MAJOR, fixed):** Separated interactive `pause_on_exit` in `build_tool_argv` (`kind="bash"`) with `\n` instead of `; ` so commands ending with `;` or `# comment` execute cleanly.
- **F-17 (MINOR, design-gap, fixed):** Updated `01-requirements.md`, `interfaces.md`, `graph.md`, and `FolioApp.on_bash_finished_message` so `cd` in BashDrawer syncs active Dual Split Pane B (`pane_b_load_dir`) rather than overwriting Explorer Pane A.
- **F-18 (MINOR, fixed):** Guarded `BashDrawer.step_history(+1, history)` against empty or shortened history sequences before indexing to prevent `IndexError`.
- **F-19 (MINOR, fixed):** Anchored `_WSL_MNT_RE` with `\Z` and rejected `\r`/`\n`/`\x00` in `from_wsl_path`, rejected forward-slash UNC `//server/share` in `to_wsl_path`, and skipped sentinel printing in `__folio_emit_cwd` when `$PWD` contains newline/CR characters.
