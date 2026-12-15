# Batch Corrections, folio v2.2

No failures.

Full repository sequential suite (`tests/`): 728 passed, 0 failed, 0 skipped in 268.54s (`evidence/full-suite.txt`).
Batch Code-Wire extraction (`extract/diff-report.md`): 39/39 callable graph nodes marked across `inc-1`, `inc-2`, and `inc-3` (`parse_failures=0`, 57 real cross-module calls mapped); the 4 unmarked nodes are immutable dataclass definitions in `inc-1/graph.md` (`FolderCompareOptions`, `FolderCompareRow`, `FolderCompareProgress`, `FolderCompareResult`), and all 108 signature-notation drift entries are benign Code-Wire shorthand (keyword defaults, `self`, shorthand `out:` return types, bare container annotations) with zero semantic or contract drift.
