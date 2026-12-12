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
