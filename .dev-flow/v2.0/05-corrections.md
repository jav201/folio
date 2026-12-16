# Batch Corrections & Extraction Rulings — folio v2 revamp

No failures.

## Full Suite Sequential Run

All 26 test files across the repository ran sequentially in 3 chunks (`evidence/full-suite.txt`) with **442 passed, 0 failed, 0 skipped** (`folio.__file__ = /home/javiergranados/Github/folio/src/folio/__init__.py`):

- Chunk 1 — Legacy core & units (9 files): **64 passed** in 0.12s
- Chunk 2 — Legacy UI & journeys (6 files): **49 passed** in 60.90s
- Chunk 3 — Revamp `inc-1..inc-6` suites (11 files): **329 passed** in 127.87s

No corrective passes were required at batch end.

## Batch-Wide Code-Wire Layered Extraction Ruling

Layered extraction across all 6 increment graphs (`inc-1` through `inc-6`, oldest-first) into `.dev-flow/extract/extract.json` and `.dev-flow/extract/diff-report.md`:

- **Marks found:** 161 (`0` graph nodes without code)
- **Graph nodes parsed:** 161 (`13` nodes superseded cleanly by later increments via `--layered`)
- **Real calls between marked nodes:** 363
- **Parse failures:** 0
- **Findings (`207` total: `205` notation drift, `2` info):** Reviewed and ruled **accepted** — all 205 drift entries are benign graph-shorthand vs Python type/signature notation differences (`Callable?` vs `Callable[[...], ...] | None`, `str` vs `str | Path | None`, keyword-only defaults, and extra optional DI parameters added for testability); zero unmapped nodes, zero missing functions, and zero behavioral mismatches exist.
