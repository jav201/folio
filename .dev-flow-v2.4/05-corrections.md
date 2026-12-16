# Batch End Corrections, folio v2.4

## Full-suite regression finding

- **Failure (1 of 1076 tests):** `tests/test_v22_inc3_ui.py::test_two_marked_key_legend_cmp_cue_zero_overflow` asserted the pre-v2.4 marked-queue legend label `"Move"` on lines 2384 and 2394, whereas `v2.4` `inc-3` (`R-CLP-006` / `R-CLP-007`) intentionally renamed the `m` chip from `"Move"` to `"Cut"` across `KeyLegendBar`, `DossierInspector`, `HelpModal`, and `CockpitConsole`.
- **Root cause:** Legacy UI test expectation drift (0 production source defects).
- **Correction:** Updated `tests/test_v22_inc3_ui.py` lines 2384 and 2394 to assert `("Copy", "Cut", "Zip")` and `("C", "Cmp", "Copy", "Cut", "Zip")`.
- **Verification:** Re-ran `tests/test_v22_inc3_ui.py::test_two_marked_key_legend_cmp_cue_zero_overflow` (`1 passed in 1.33s`) and full repository suite (`1076 passed, 0 failed`, recorded in `.dev-flow-v2.4/full-suite.txt`).
