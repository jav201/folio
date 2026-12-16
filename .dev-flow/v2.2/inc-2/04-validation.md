# Validation, folio v2.2, increment 2

## Verdict

PASS

## Runs

Increment 2 file-diff and atomic-export suites green (89 passed, 0 skipped in 0.82s) in `evidence/green.txt`, and re-verified under simulated Windows Git CRLF conversion (`GIT_CONFIG_PARAMETERS="'core.autocrlf=true'"`: 89 passed, 0 skipped in 0.80s). Test-first RED reproduction for E5 findings (`F-10`, `F-12`) recorded in `evidence/e5-red.txt` (3 failed, 86 passed in 5.95s). Adversarial latency probes confirmed `20 x (500 x 500)` shared-token alternating blocks dropped from 5.722s to 0.584s and `k=6000` cascading anchors dropped from 5.515s to 0.053s. Full-repository sequential regression check passed cleanly after fixing cross-suite module reload (`F-13`): 656 passed, 0 skipped in 218.62s.

## Mutant score

16/16 killed in `evidence/mutants.txt` across all 16 active requirements (`R-CMPD-001` through `R-CMPD-009` and `R-CMPE-001` through `R-CMPE-007`), executed fresh on the final post-E5 implementation via the committed mechanical runner `evidence/run_mutants.py`. Earlier pass logs are preserved in `evidence/mutants-pass1.txt` (13/16 prior to targeting primary guards), `evidence/mutants-pass2.txt` (15/16 prior to targeting `apply_hunk_copy` primary SHA-256 stale-edit guard), and `evidence/mutants-pass3.txt` (16/16 pre-E5 baseline).

## Review verdicts

PASS, no open BLOCKER, MAJOR, or MINOR findings. E3 design and security review (`F-1` through `F-9`: 3 BLOCKER, 5 MAJOR, 1 MINOR) resolved in requirements, graph, and frozen interfaces. E5 code and security review (`F-10` through `F-13`: 0 BLOCKER, 3 MAJOR, 1 MINOR — cumulative matcher/anchor budget DoS hardening, Windows `git apply` `core.autocrlf=false` + `git` availability guards, C0/DEL C-quoting parity and `output_path` type check, and cross-suite `importlib.reload` fix in `tests/test_v22_inc1_core.py`) resolved with zero public interface changes; all 89 `full` and `partial` case marks audited exact across `02-test-cases-diff.md` (51) and `02-test-cases-export.md` (38).

## Not run

Native Windows NTFS and macOS APFS execution were not run on this Linux host; Windows reserved device names (`CON`, `NUL`, `COM1`..`LPT9`), NTFS reparse-point refusal, `\\?\` extended path handling, and Git for Windows `core.autocrlf=true` behavior were verified via platform-aware unit tests, mocks, and `GIT_CONFIG_PARAMETERS` overrides. UI captures are not applicable because increment 2 is a pure-stdlib file-diff and atomic-export engine with zero UI changes.
