# Validation, increment 5

## Verdict

PASS — all 10 active requirements across 4 source files passed unit, Pilot UI, static TUI lint, runtime TUI audit, real GNOME VTE truecolor visual captures, independent E3 design/security review, independent E5 code/security review, and mechanical mutation testing.

## Runs

Base RED transcripts: `evidence/red-core.txt` (25/25 core tests RED before implementation) and `evidence/red-ui.txt` (26/26 Pilot UI tests RED before implementation).

GREEN increment suite (90 passed, 0 skipped across `test_inc5_core.py`, `test_inc5_ui.py`, `test_search.py`, `test_explorer.py`, `test_explorer_ui.py`, and `test_app_pilot.py`): `evidence/green.txt`.

Mechanical TUI law guards (`tui_lint --strict` 17/17 files 0 errors, `tui_audit --strict` 80x24 and 120x34 7/7 rules 0 errors): `evidence/tui-gates.txt`.

Real GNOME VTE truecolor captures of live Search 2.0 in Explorer (unified `CONTENT` bar with `ext:a2l,c` and `.*` pills, conditional 1-row `REGEX` Quick-Cheat strip showing `VALID`, `[RG]` shaded Match Drawer with `elevated` header, highlighted match spans, and `panel`-shaded metadata column, plus `MATCH DOSSIER` centered on `L0039`): `evidence/vte_inc5_search_150x44.png` and `evidence/vte_inc5_search_120x34.png`.

Mutant battery transcript (post-E5-fix final pass killing 10/10): `evidence/mutants.txt`.

## Mutant score

10/10 killed across all 10 active requirements in `evidence/mutants.txt` (0 survived, 0 timeouts, 0 anchor misses).

## Review verdicts

PASS — independent Stage E3 design/security review found 9 findings (`F-1` through `F-9`, 5 BLOCKER, 3 MAJOR, 1 MINOR), all ruled fixed before E4; independent Stage E5 code/security review found 13 findings (`F-10` through `F-22`, 2 BLOCKER, 8 MAJOR, 3 MINOR, including `F-22` design-gap aligning `R-SRCH-004`, `interfaces.md`, `graph.md`, and `FolioCommands`) and audited all 49 original test-case marks (reclassifying 8 `full` marks to `partial` and adding 4 E5 regression cases for a total of 53 cases), all fixed test-first and closed with 0 open findings.

## Not run

Native Windows 11 host execution of `rg.exe` (without POSIX `--one-file-system`), Win32 `pdftotext.exe` termination, NTFS junctions, and extended-length `\\?\` UNC share latency was not run because the validation host is Linux (`Pop!_OS`); Windows argv branching, extension allowlisting, and pure-Python fallback behavior were verified on Linux with real `rg` and `pdftotext` plus injected stubs and remain queued for the Windows host smoke-test checklist.
