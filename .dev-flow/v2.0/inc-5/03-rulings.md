# Rulings — inc-5

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow/inc-5/01-requirements.md`, `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow/inc-5/01-requirements.md`, `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-4 | E3 | BLOCKER | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-5 | E3 | BLOCKER | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-6 | E3 | MAJOR | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-7 | E3 | MAJOR | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-8 | E3 | MAJOR | fixed | `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md` |
| F-9 | E3 | MINOR | fixed | `.dev-flow/inc-5/interfaces.md` |
| F-10 | E5 | BLOCKER | fixed | `src/folio/search.py`, `tests/test_inc5_core.py` |
| F-11 | E5 | BLOCKER | fixed | `src/folio/search.py`, `tests/test_inc5_core.py` |
| F-12 | E5 | MAJOR | fixed | `src/folio/search.py`, `tests/test_inc5_core.py` |
| F-13 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc5_ui.py` |
| F-14 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc5_ui.py` |
| F-15 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc5_ui.py` |
| F-16 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc5_ui.py` |
| F-17 | E5 | MAJOR | fixed | `src/folio/search.py`, `tests/test_inc5_core.py` |
| F-18 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc5_ui.py` |
| F-19 | E5 | MAJOR | fixed | `tests/test_inc5_ui.py` |
| F-20 | E5 | MINOR | fixed | `src/folio/explorer_widgets.py`, `tests/test_inc5_ui.py` |
| F-21 | E5 | MINOR | fixed | `src/folio/search.py`, `src/folio/app.py`, `tests/test_inc5_core.py` |
| F-22 | E5 | MINOR | fixed | `.dev-flow/inc-5/01-requirements.md`, `.dev-flow/inc-5/interfaces.md`, `.dev-flow/inc-5/graph.md`, `src/folio/app.py` |

## Notes

- **F-1 (BLOCKER, fixed):** Added `_SearchFolioTree(FolioTree)` subclass in `src/folio/app.py` overriding `rebuild()` to delegate to `filter_tree_rows` (preserving the 4-source-file budget and `query_one("#tree", FolioTree)` parity), and added missing caller contracts/nodes (`on_input_changed`, `on_input_submitted`, `action_focus_filter`, `_start_explorer_find`, `_start_content_search`).
- **F-2 (BLOCKER, fixed):** Defined complete mutual exclusion between `explorer_content_active` and `explorer_finder_active`, shared `explorer_drawer_active` across layout/focus/`Tab`/`Esc`/`MillerParentPane`/Dual-Split, and wired `_explorer_highlighted_content_hit` across cursor movement, click-select, marking, `g` reveal, `Enter` open, `Alt+D`/`Alt+H`/`r`, and `on_unmount`.
- **F-3 (BLOCKER, fixed):** Hardened `rg` subprocess with `--no-config`, `--no-follow`, `--no-messages`, `--max-filesize 16M`, strict ext regex allowlist + `--iglob=*.<ext>`, `--hidden --no-ignore` when `show_hidden`, `--max-depth` only when `>0`, `stderr=DEVNULL`, daemon cancellation/deadline watchdog, 256 KiB JSON line cap, UTF-8 byte-to-char offset + base64 `lines.bytes` decoding, fallback on exit code 2 / non-text extensions / `dev_for_path`, and `pdftotext --` flag separation + bounded stdout + timeout.
- **F-4 (BLOCKER, fixed):** Added static nested-quantifier ReDoS rejection in `validate_regex`, zero-width match infinite-loop guard, bounded `zlib.decompressobj().decompress(data, max_length=...)` + stream count caps for PDF, bounded `zf.open().read(remaining+1)` for OOXML, and `is_valid_path_input`/`lstat`/`not S_ISLNK`/`S_ISREG`/`to_native_path` across content search and `build_match_centered_preview`.
- **F-5 (BLOCKER, fixed):** Bypassed `_preview_cache` for match-centered previews (never writing match previews into cache), added `(explorer_content_active, active_line_no, content_match_cursor)` to `_explorer_dossier_sig`, guarded `_preview_for` against Pane B leakage, reset `content_match_cursor = 0` on path change, and jumped from folders to first matching file on `F3`/`n` in Workbench.
- **F-6 (MAJOR, fixed):** Pinned compact `#search-mode-pill`, `min-width: 18` on `#filter-input`, width-capped `#filter-badge`, hidden-by-default `#regex-cheat-strip`, CWE-150 sanitization of `str(re.error)`, snippet-relative `MatchExcerpt.col_start`/`col_end`, and strict `row.truncate(w, overflow="crop")` + CSS `text-wrap: nowrap` on `#explorer-right`.
- **F-7 (MAJOR, fixed):** Gated contextual `n`/`N` match stepping on `not ModalScreen`, `not Input`, `not _is_pane_b_active()`, `#dock` not focused, and `>= 1` active hit; pinned `priority=False` + `ModalScreen` guards on all Search 2.0 bindings; made `Alt+E` idempotent.
- **F-8 (MAJOR, fixed):** Preserved internal pattern whitespace during `ext:`/`*.ext` extraction, added `find_under_root` self-compile + basename check + non-dir ext hit guard, added backward-compatible `scanned_pdfs=0`/`regex_error=""` to `SearchResult`, added binary/OOXML regex support, pinned read-only `health_cache` off-thread, and pinned post-class `ExplorerContentEventMessage.handler_name` assignment.
- **F-9 (MINOR, fixed):** Documented extension-only `filter_tree_rows`, explicit match header inside `build_match_centered_preview`, and `_explorer_last_focus_pane = "right"` on Explorer content search start.
- **E2 Extraction Report:** Reviewed `.dev-flow/inc-5/extract/diff-report.md` (103 marks from `inc-1..4`, 236 calls, 0 parse failures, 85 notation-level findings). Zero semantic drift in prior increments.
- **F-10 (E5 BLOCKER, impl, fixed):** Sanitized `info.filename` with `_clean_text(...)` in `_search_ooxml` so crafted OOXML ZIP member names cannot inject raw ESC/OSC/CSI sequences into Workbench `DossierInspector` `MATCH EVIDENCE`.
- **F-11 (E5 BLOCKER, impl, fixed):** Added `cancel_event` and a daemon deadline/cancel watchdog escalating `terminate() -> kill()` to `_extract_pdf_text`, and closed `proc.stdout` before `wait()` when hitting `MAX_PDF_DECOMPRESSED_BYTES` so large PDFs return capped 4 MiB text cleanly instead of deadlocking or hanging past 4.0s.
- **F-12 (E5 MAJOR, impl, fixed):** Upgraded `_has_nested_quantifier` to preserve canonical `\x` and `[...]` tokens in alternation branches (eliminating false positives on `([a-z]|[0-9])+`, `(\d|_)+`, `(\w|\.)+`, `([A-Z]|-)+`, `(\s|;)+`), parse inline flag groups `(?i:...)`, detect optional-quantifier repetition `(a?){24}`, detect charset-overlapping alternations `(ax|[a-z]x)+`, and reject `>=3` consecutive unbounded repeats `a*a*a*`.
- **F-13 (E5 MAJOR, impl, fixed):** Cleared Explorer finder & content search (`_clear_explorer_finder` + `_clear_explorer_content`) inside `action_jump_pin` before switching `view_mode` so jumping to a pin never leaks a running worker or stale `explorer_content_active`.
- **F-14 (E5 MAJOR, impl, fixed):** Replaced remaining `explorer_finder_active` checks with `explorer_drawer_active` across Explorer marking/visual/selection/trash/create helpers and added explicit `explorer_content_active` guards in `action_cycle_sort`/`action_cycle_other_explorer_sort`.
- **F-15 (E5 MAJOR, impl, fixed):** Guarded `_refresh_explorer_dossier` and `on_explorer_content_event_message` with `not self._is_pane_b_active()` so streaming Explorer `SearchProgress` never overwrites Dual Split Pane B Dossier.
- **F-16 (E5 MAJOR, impl, fixed):** Changed `action_toggle_explorer` exit cleanup to call `_clear_explorer_content(refresh=False, clear_input=False)` so stale content hits from an earlier folder never resurface after `load_folder` + toggling back to Explorer.
- **F-17 (E5 MAJOR, impl, fixed):** Replaced unbounded `enumerate(fh)` line iteration in `_search_single_file` and `build_match_centered_preview` with bounded `fh.readline(...)` loops so single-line multi-megabyte minified files stay strictly within byte caps and still scan/preview their bounded line-1 prefix.
- **F-18 (E5 MAJOR, impl, fixed):** Reset `content_match_cursor = 0` when `explorer_right_cursor` changes in `explorer_toggle_mark`, `explorer_range_step`, and `explorer_click_select`.
- **F-19 (E5 MAJOR, impl, fixed):** Updated `_wait_for_wb_search` in `tests/test_inc5_ui.py` to poll `getattr(app, "content_search_running", False)` instead of non-existent `search_running`.
- **F-20 (E5 MINOR, impl, fixed):** Updated `_render_content_drawer` and `_append_excerpt_cell` in `src/folio/explorer_widgets.py` to clip and pad using `rich.cells.cell_len` so CJK wide characters keep the `panel`-shaded `HITS / SIZE` column visible inside viewport width.
- **F-21 (E5 MINOR, impl, fixed):** Collapsed single separator space when removing mid-string `ext:`/`*.ext` tokens, sanitized `root_lbl` via `_single_line(...)` in search chrome/placeholders, and updated `_run_rg_directory_search._watchdog` to wake immediately on `watchdog_done` and escalate `terminate() -> kill()`.
- **F-22 (E5 MINOR, design-gap, fixed):** Aligned `R-SRCH-004`, `interfaces.md`, `graph.md`, and `FolioCommands` description to state clearly that Explorer `rg` fast-path is text-first by default while explicit `ext:pdf`/`ext:docx`/`ext:bin` filters or Workbench `Ctrl+F` run the pure-Python binary/OOXML/PDF scanner.
- **E5 Mark Audit:** Re-checked all 49 test cases across `02-test-cases-core.md` and `02-test-cases-ui.md`, reclassifying 8 cases from `full` to `partial` (`R-SRCH-003/4`, `R-SRCH-005/10`, `R-SRCH-006/2`, `R-SRCH-008/2`, `R-SRCH-008/4`, `R-SRCH-009/4`, `R-SRCH-010/2`, `R-SRCH-010/3`) and adding `R-SRCH-001/6`, `R-SRCH-003/7`, `R-SRCH-008/7`, and `R-SRCH-009/5` regression cases for `F-10..F-21`.
