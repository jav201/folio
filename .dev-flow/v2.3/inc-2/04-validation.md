# Validation, folio v2.3, increment 2

## Verdict

PASS

## Runs

Increment 2 UI plugin integration suite green (53 passed, 0 skipped) in `evidence/green.txt`, preceded by authentic base-commit RED verification (53 failed on `ff142af`) in `evidence/red.txt`. Test-first RED reproduction for E5 findings (`F-8` scrollbar chip-span alignment and off-chip click guard; `F-9` Explorer matcher diagnostic deduplication) recorded in `evidence/e5-red.txt`, followed by surgical fixes and green verification in `evidence/green.txt`. Five real GNOME VTE truecolor captures rendered and visually inspected cleanly via `evidence/capture_live_vte.py`: `evidence/captures/live_workbench_dossier_150x44.png`, `evidence/captures/live_workbench_dossier_120x34.png`, `evidence/captures/live_plugin_modal_150x44.png`, `evidence/captures/live_explorer_dossier_150x44.png`, and `evidence/captures/live_help_modal_120x34.png`. E5 reviewer also verified 231 passed across core, UI plugin, pilot, v2.1 UI, and inc-6 UI suites.

## Mutant score

10/10 killed in `evidence/mutants.txt` (pass 1 and post-E5 re-run appended; mechanical runner committed in `evidence/run_mutants.py`).

## Review verdicts

PASS, no open BLOCKER, MAJOR, or MINOR findings. Independent E3 design and security review (`F-1` through `F-7`: 2 BLOCKER, 4 MAJOR, 1 MINOR, all `design-gap`) resolved across `01-requirements.md`, `graph.md`, and `interfaces.md`. Independent E5 code and security review (`F-8` MAJOR `impl`, `F-9` MINOR `impl`) resolved test-first with zero public interface changes; all 53 `full` case marks audited and strengthened in `02-test-cases-ui.md`.

## Not run

Native Windows `os.name == "nt"` Win32 `DRIVE_REMOTE` / NTFS junction execution and live external Phase 2 `s19_app` wheel installation under `folio.plugins` were not run on this Linux host (UNC zero-stat and local `lstat` symlink/FIFO guards were verified via live tests and probes). Full repository-wide regression across all legacy test modules is scheduled next at Batch END.
