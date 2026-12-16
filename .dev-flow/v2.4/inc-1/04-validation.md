# Validation, folio v2.4, increment 1

## Verdict

PASS

## Runs

Independent blind RED baseline (`61 failed, 10 passed` across 71 cases on base `90eca4a` with 0 import errors) in `evidence/red.txt`; GREEN increment plus regression suite (`299 passed in 1.08s` across `test_v24_inc1_cloud_reparse.py`, `test_scanner.py`, `test_inc1_core.py`, `test_v21_inc1_core.py`, `test_v22_inc1_core.py`, `test_v22_inc2_diff.py`, and `test_v22_inc2_export.py`) in `evidence/green.txt`; mutant battery runner in `evidence/run_mutants.py` and transcript in `evidence/mutants.txt`.

## Mutant score

15/15 killed (`0` survivors, `0` timeouts across all 9 active requirements `R-CLD-001`..`R-CLD-009`).

## Review verdicts

PASS — E3 design and security review surfaced 6 findings (`2` BLOCKER, `3` MAJOR, `1` MINOR), all fixed before E4; E5 independent code and security review surfaced 0 BLOCKER, 0 MAJOR, and 2 MINOR findings (`F-8` fixed in `02-test-cases-core.md`, `F-7` deferred to backlog; full 956-test suite verified passing).

## Not run

Live Windows 10/11 NTFS Cloud Files (`cldflt.sys`) OneDrive/SharePoint kernel integration was not run because the host is Linux; Windows cloud reparse tags, NTFS junctions, denied winerrors, and extended-length prefix fallback paths were verified via cross-platform stat/scandir test doubles and honest `partial` case markings.
