# Validation, folio v2.2, increment 3

## Verdict

PASS

## Runs

Increment 3 Option A Classic Modal Compare TUI suites green (72 passed, 0 skipped in 57.38s) in `evidence/green.txt`. RED-on-base proof for existing `FolioApp` and `KeyLegendBar` behaviors recorded against base commit `88e24d6` in `evidence/red.txt` (2 failed on assertions, zero import errors). Test-first RED reproduction for E5 findings (`F-9`, `F-10`, `F-12`, `F-13`) recorded in `evidence/e5-red.txt` (4 failed). Real GNOME VTE truecolor terminal captures of the live `FolioApp` Option A Compare TUI at wide desktop (`150x44`) and laptop (`120x34`) sizes were generated via `evidence/capture_live_vte.py` and visually inspected with zero overflow or layout defects: `evidence/captures/live_folder_compare_150x44.png`, `evidence/captures/live_folder_compare_120x34.png`, `evidence/captures/live_file_diff_150x44.png`, `evidence/captures/live_file_diff_120x34.png`, `evidence/captures/live_hex_diff_150x44.png`, `evidence/captures/live_hex_diff_120x34.png`, `evidence/captures/live_export_modal_150x44.png`, and `evidence/captures/live_export_modal_120x34.png`.

## Mutant score

14/14 killed in `evidence/mutants.txt` across all 14 active requirements (`R-CMPU-001` through `R-CMPU-014`), executed via the committed mechanical runner `evidence/run_mutants.py` (pass 1 recorded 11/14 killed and 3 survivors `R-CMPU-002`, `R-CMPU-005`, `R-CMPU-011`; test strengthening appended `KILLED` verdicts for all 3 survivors; post-E5 edits appended fresh `KILLED` verdicts for `R-CMPU-007`, `R-CMPU-009`, `R-CMPU-010`, and `R-CMPU-013`).

## Review verdicts

PASS, no open BLOCKER, MAJOR, or MINOR findings. E3 design, UX, and security review (`F-1` through `F-7`: 2 BLOCKER, 4 MAJOR, 1 MINOR) resolved in requirements, graph, and frozen interfaces. E5 code, UX, and security review (`F-8` through `F-13`: 1 BLOCKER, 3 MAJOR, 2 MINOR — Windows CI test portability for NTFS control chars, reserved DOS device names, symlinks, and chmod; Hex Diff `PgDn` backward-jump fix from non-64KB offsets; `Esc` guard during `_hunk_busy`; live `CommandPalette` and manual `h` Hex hunk-copy refusal test upgrades closing all 3 overstated `full` marks across 72 audited cases; read-only nested-symlink pre-walk in `_copy_dir_no_symlinks`; and `CompareExportModal.action_cancel` `_exporting` guard) resolved test-first with zero public interface changes.

## Not run

Native Windows NTFS and macOS APFS execution were not run locally on this Linux host; Windows reserved DOS device names, NTFS control-character restrictions, privilege-gated symlinks, and `\\?\` / reparse-point guards were hardened for `windows-latest` CI via platform-aware mocks and guards. Real OS clipboard binary writes (`wl-copy`/`xclip`/`xsel`/`pbcopy`) were isolated/mocked in tests to protect the operator's real clipboard. Full multi-increment sequential regression runs are executed at Batch END.
