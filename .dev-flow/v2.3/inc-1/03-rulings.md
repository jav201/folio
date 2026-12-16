# Rulings, increment 1

All 8 Stage E3 design & security findings (`F-1`..`F-8`, 2 BLOCKER, 5 MAJOR, 1 MINOR) from independent reviewer (`cb4590b9`) were ruled `fixed` and reflected in `01-requirements.md`, `graph.md`, and `interfaces.md` before Stage E4. All 4 Stage E5 code & security findings (`F-9`..`F-12`, 1 BLOCKER, 2 MAJOR, 1 MINOR, all `impl`) from independent reviewer (`891a789b`) were reproduced RED (`evidence/e5-red.txt`) and resolved test-first without changing frozen interfaces.

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `01-requirements.md` R-PLG-009, `interfaces.md` Invariant 10, `graph.md` safe_render_dossier |
| F-2 | E3 | BLOCKER | fixed | `01-requirements.md` R-PLG-003/R-PLG-004, `interfaces.md` Invariant 5, `graph.md` discover_plugins |
| F-3 | E3 | MAJOR | fixed | `01-requirements.md` R-PLG-001/R-PLG-004, `interfaces.md` Invariant 6, `graph.md` validate_plugin_object |
| F-4 | E3 | MAJOR | fixed | `01-requirements.md` R-PLG-007/R-PLG-008/R-PLG-009, `interfaces.md` Invariants 8/9/10, `graph.md` safe_render_dossier |
| F-5 | E3 | MAJOR | fixed | `01-requirements.md` R-PLG-003/R-PLG-005, `interfaces.md` Invariant 4, `graph.md` discover_plugins |
| F-6 | E3 | MAJOR | fixed | `01-requirements.md` R-PLG-001/R-PLG-005, `interfaces.md` Invariant 6, `graph.md` sanitize_plugin_text |
| F-7 | E3 | MAJOR | fixed | `01-requirements.md` R-PLG-006/R-PLG-008/R-PLG-011, `interfaces.md` Invariants 2/6/7/9, `graph.md` safe_open_screen |
| F-8 | E3 | MINOR | fixed | `01-requirements.md` R-PLG-005/R-PLG-011, `interfaces.md` Invariants 1/7, `graph.md` discover_plugins |
| F-9 | E5 | BLOCKER | fixed | `src/folio/plugins.py` `_sanitize_color` and `_sanitize_style` |
| F-10 | E5 | MAJOR | fixed | `src/folio/plugins.py` `_is_type`, `_is_instance`, `_safe_type_name` across all plugin boundaries |
| F-11 | E5 | MAJOR | fixed | `src/folio/plugins.py` `_materialize_rich_dossier` (`height=line_cap`, `_environ={}`, pre-split terminated ANSI strip) |
| F-12 | E5 | MINOR | fixed | `tests/test_v23_inc1_plugins.py` and `.dev-flow-v2.3/inc-1/02-test-cases-core.md` (all 8 coverage gaps closed) |
