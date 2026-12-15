# Validation, v2.1 increment 1

## Verdict

PASS — all 16 active requirements across 4 source files passed unit, Pilot UI, regression, real UI SVG captures, independent Stage E3 design/security review, independent Stage E5 code/security review, and mechanical mutation testing.

## Runs

Base RED transcripts: `evidence/red-ui.txt` (27/35 UI tests RED on base before implementation; new `fs_watch.py` core tests skipped RED per rule 5) and `evidence/red-e5-fixes.txt` (7/7 E5 fix tests RED before applying `F-11` through `F-17` fixes).

GREEN increment suite (162 passed, 0 skipped across `test_v21_inc1_core.py`, `test_v21_inc1_ui.py`, `test_app_pilot.py`, `test_bigscreen.py`, `test_explorer_ui.py`, `test_dualfolder.py`, `test_journeys.py`, `test_inc4_ui.py`, and `test_inc6_ui.py`): `evidence/green.txt`.

Real Textual SVG UI captures showing Option A clickable `+Dir N` and refresh chips in `#top-bar`, `N +Dir` and `r Refr` in `KeyLegendBar`, compact empty-folder discoverability hints in Explorer, and immediate Workbench folder insertion: `evidence/capture-explorer.svg`, `evidence/capture-explorer-empty.svg`, and `evidence/capture-workbench.svg`.

Mutant battery transcripts (pass 1 exposed `R-REF-005` test isolation and `R-WATCH-002` outer catch; pass 2 and post-E5-fix pass 3 killed 16/16): `evidence/mutants-pass1.txt`, `evidence/mutants-pass2.txt`, and `evidence/mutants.txt`.

## Mutant score

16/16 killed across all 16 active requirements in `evidence/mutants.txt` (0 survived, 0 timeouts, 0 anchor misses).

## Review verdicts

PASS — independent Stage E3 design/security review raised 10 findings (`F-1` through `F-10`, 3 BLOCKER, 5 MAJOR, 2 MINOR), all ruled fixed in `interfaces.md`, `graph.md`, and `03-rulings.md` before E4; independent Stage E5 code/security review raised 9 findings (`F-11` through `F-19`, 1 BLOCKER, 5 MAJOR, 3 MINOR) and audited all 57 initial test-case marks (reclassifying 13 `full` marks to `partial` and adding 7 E5 regression cases for 64 total cases), with all BLOCKER/MAJOR findings plus `F-17` and `F-19` fixed test-first and `F-18` (MINOR) deferred to the backlog.

## Not run

Native Windows 11 host execution of Win32 `GetDriveTypeW`, real NTFS junctions (`FILE_ATTRIBUTE_REPARSE_POINT`), extended-length paths, live unreachable SMB/NFS mounts, and multi-minute soak polling were not run because the validation host is Linux (`Pop!_OS`); Windows branching, NTFS reparse-point guards, and Linux `/proc/mounts` remote exclusions were verified with unit tests and injected stubs.
