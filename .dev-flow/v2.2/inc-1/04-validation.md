# Validation, folio v2.2, increment 1

## Verdict

PASS

## Runs

Increment 1 core suite green (61 passed, 0 skipped) in `evidence/green.txt`. Test-first RED reproduction for E5 findings (`F-11`, `F-13`, `F-14`, `F-15`, `F-17`) recorded in `evidence/e5-red.txt`. Full repository regression check verified by E5 reviewer (567 passed, 0 skipped on Linux) prior to E5 fixes, and increment suite re-verified green after all E5 fixes (`evidence/green.txt`).

## Mutant score

16/16 killed in `evidence/mutants.txt` (pass 1 prior to Tier 0 deduplication preserved in `evidence/mutants-pass1.txt`; pass 2 prior to E5 fixes preserved in `evidence/mutants-pass2.txt`; mechanical runner committed in `evidence/run_mutants.py`).

## Review verdicts

PASS, no open BLOCKER, MAJOR, or MINOR findings. E3 design and security review (`F-1` through `F-10`: 3 BLOCKER, 5 MAJOR, 2 MINOR) resolved in requirements, graph, and frozen interfaces. E5 code and security review (`F-11` through `F-17`: 0 BLOCKER, 4 MAJOR, 3 MINOR) resolved test-first with zero public interface changes; all 61 `full` and `partial` case marks audited in `02-test-cases-core.md`.

## Not run

Native Windows NTFS and macOS APFS execution, live remote SMB or NFS mount I/O, and multi-gigabyte soak tests were not run on this Linux host; cross-platform paths, NTFS reparse points, and Linux remote mounts were verified via platform-aware unit tests and probes. UI captures are not applicable because increment 1 is a pure-stdlib core engine with zero UI changes.
