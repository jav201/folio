# Validation, increment 1

## Verdict

PASS — all 21 active requirements across 4 source files passed unit, Pilot UI, static TUI lint, runtime TUI audit, real GNOME VTE visual captures, independent E3 design/security review, independent E5 code/security review, and mechanical mutation testing.

## Runs

Base RED transcripts: `evidence/red-core.txt` (10/11 base-applicable core tests RED), `evidence/red-ui.txt` (42/42 UI Pilot tests RED), and `evidence/red-e5-fixes.txt` (3/3 E5 finding regressions RED prior to fixes).

GREEN increment suite (113 passed, 0 skipped): `evidence/green.txt`.

Mechanical TUI law guards (`tui_lint --strict` 16/16 files 0 errors, `tui_audit --strict` 80x24 and 120x34 7/7 rules 0 errors): `evidence/tui-gates.txt`.

Real GNOME VTE truecolor captures of live Explorer with grayed-out locked folders, 4-pane alternating surface elevation, and shaded metadata columns: `evidence/vte_inc1_150x44.png` and `evidence/vte_inc1_120x34.png`.

Mutant battery transcripts (pass 1 exposed 3 survivors, pass 2 and pass 3 killed 21/21): `evidence/mutants-pass1.txt`, `evidence/mutants-pass2.txt`, and `evidence/mutants.txt`.

## Mutant score

21/21 killed across all 21 active requirements in `evidence/mutants.txt` (0 survived, 0 timeouts, 0 anchor misses).

## Review verdicts

PASS — independent Stage E3 design/security review found 9 findings (`F-1` through `F-9`, 5 BLOCKER, 3 MAJOR, 1 MINOR), all ruled fixed before E4; independent Stage E5 code/security review found 5 findings (`F-10` through `F-14`, 3 MAJOR, 2 MINOR) and audited all 84 test-case full/partial marks, all fixed test-first and closed with 0 open findings.

## Not run

Native Windows 11 host execution of Win32 `GetDriveTypeW`, `GetLogicalDrives`, live >260-char `\\?\` paths, real NTFS junctions, and live corporate SMB/UNC share disconnects were not run because the validation host is Linux; all Windows paths and SMB winerror codes were exercised via injected platform stubs and remain queued for the Windows host smoke-test checklist.
