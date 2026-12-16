# folio v2.2 inc-2 graph

## Nodes

compare_text_files
req: R-CMPD-001, R-CMPD-002, R-CMPD-004, R-CMPD-009
in: str|Path left_path; str|Path right_path; FileDiffOptions? options
out: FileDiffResult result
func: validates options and paths, opens regular files descriptor-safely under max_text_bytes recording bytes_read and raw SHA-256 digests, rejects NUL binaries, oversized files, links, and special files, splits strictly on CRLF/LF/CR, normalizes line bodies by whitespace/case/EOL options, aligns lines via iterative unique-line anchor splitting with bounded block-area fallback, and returns deterministically paired FileDiffLine rows and 1-based FileDiffHunk spans
module: src/folio/compare_file.py
examples: (T-401) two C files differing in 2 blocks -> `status="ok"`, `len(hunks)==2`; repeating 2000-line block finishes in `< 0.5s`; `ignore_whitespace=True` on indent edit -> `status="identical"`; NUL bytes -> `status="binary"`; size > `max_text_bytes` -> `status="oversized"`

compute_intraline_spans
req: R-CMPD-003
in: str left_text; str right_text; int max_chars
out: tuple[tuple[tuple[int,int],...],tuple[tuple[int,int],...]] spans
func: lazily trims common prefix and suffix and computes bounded non-overlapping character highlight spans with area-cap O(L) fallback, returning empty tuples for identical strings or inputs exceeding max_chars
module: src/folio/compare_file.py
examples: (T-402) `"TORQUE_LIM_410"` vs `"TORQUE_LIM_420"` -> `(((12, 13),), ((12, 13),))`; identical strings, bool `max_chars`, or length > `max_chars` -> `((), ())`

format_unified_diff
req: R-CMPD-007
in: FileDiffResult result; int? context_lines; str? left_label; str? right_label
out: tuple[str,...] lines
func: formats git-apply-compatible unified diff headers with C-quoted special paths, merged context windows, accurate zero-count hunk arithmetic, and missing-trailing-newline markers, returning empty tuple on identical or non-ok results
module: src/folio/compare_file.py
examples: (T-403) pure insertion between lines 1 and 2 with `context_lines=0` -> header `@@ -1,0 +2,1 @@`; unterminated final line -> includes `\ No newline at end of file`; identical result -> `()`

step_hunk_index
req: R-CMPD-007
in: Sequence[FileDiffHunk] hunks; int current_row; str direction; bool wrap
out: int? target_row
func: validates strict-int current_row and direction, returns smallest row_start > current_row for next or largest row_start < current_row for prev with optional wraparound, and returns None on empty hunks or invalid inputs
module: src/folio/compare_file.py
examples: (T-404) hunks at rows `(2, 10)` from `current_row=2`, `direction="next"` -> `10`; empty hunks or `current_row=True` -> `None`

compare_binary_window
req: R-CMPD-005, R-CMPD-009
in: str|Path left_path; str|Path right_path; int offset; int window_bytes; bool follow_symlinks
out: HexDiffResult result
func: validates strict-int bounds and paths, opens both files descriptor-safely with guaranteed FD cleanup, aligns offset to 16 bytes, reads at most window_bytes per file, and emits 16-byte HexDiffRow tuples with diff masks, safe ASCII projections, total sizes, changed byte count, and ok or identical_window status
module: src/folio/compare_file.py
examples: (T-405) two 256 KB bins differing at `0x1008` with `offset=0x1000`, `window_bytes=64` -> `status="ok"`, `bytes_read <= 128`, `rows[0].diff_mask[8] is True`; identical window -> `status="identical_window"`; negative offset or bool `window_bytes` -> `status="error"`, `bytes_read=0`

find_next_binary_diff_offset
req: R-CMPD-006, R-CMPD-009
in: str|Path left_path; str|Path right_path; int start_offset; str direction; int chunk_bytes; bool follow_symlinks; Event? cancel_event
out: int? offset
func: scans binary files sequentially forward inclusively or backward strictly exclusively in bounded 64 KB chunks including unequal-length tail bytes and honoring cancel_event, returning the 16-byte aligned differing offset or None
module: src/folio/compare_file.py
examples: (T-406) 200 KB bins differing at `0x20005` -> forward from `0` returns `0x20000`, backward from `0x30000` returns `0x20000`, backward from `0x20000` returns `None`, forward from `0x20010` returns `None`

apply_hunk_copy
req: R-CMPD-008
in: FileDiffResult diff_result; int hunk_id; str direction
out: HunkCopyResult result
func: validates strict-int hunk_id and direction, opens destination descriptor-safely refusing symlinks and stale external edits via full-file SHA-256 verification, splices only the selected hunk preserving untouched lines, encoding, BOM, permissions, and destination dominant EOL, and commits atomically via sibling temp file and os.replace
module: src/folio/compare_file.py
examples: (T-407) applying hunk 1 `"left_to_right"` on a 2-hunk CRLF UTF-8-BOM file updates only hunk 1 preserving BOM, CRLF, and permissions; stale edit on pure-insert hunk or symlink destination or `hunk_id=True` -> `ok=False`, destination untouched

suggest_export_filename
req: R-CMPE-006
in: str left_root; str right_root; str fmt; str? timestamp
out: str filename
func: generates a sanitized deterministic export filename splitting left and right basenames across `/` and `\`, sanitizing roots and caller timestamp against traversal, control chars, and Windows device names, with empty-slug fallbacks and canonical format extension
module: src/folio/compare_export.py
examples: (T-408) `suggest_export_filename("/rel/EV_V41", "/rel/EV_V42", "html", timestamp="20261214")` -> `"compare_EV_V41_vs_EV_V42_20261214.html"`; `timestamp="../../evil"` sanitized cleanly without `/` or `..`

render_compare_html
req: R-CMPE-001, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders a 100% offline standalone HTML Side-by-Side compare report with zero external URLs and zero script tags, slicing intra-line highlights before HTML entity escaping, applying diff_only as non-same rows, handling non-ok file diffs cleanly, and enforcing per-file and total rendered UTF-8 inline byte budgets
module: src/folio/compare_export.py
examples: (T-409) folder result containing `<script>alert(1)</script>.txt` -> HTML contains `&lt;script&gt;`, zero raw `<script>`, and zero `http(s)://` URLs

render_compare_markdown
req: R-CMPE-002, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders a structured Markdown compare report with newline-sanitized headers, pipe-and-HTML-escaped scoped row table, and budget-capped dynamically-fenced unified diff blocks
module: src/folio/compare_export.py
examples: (T-410) folder result with `a|<b>.c` -> Markdown table escapes pipe and angle brackets and honors `scope="diff_only"` (`status != "same"`)

render_compare_csv
req: R-CMPE-003, R-CMPE-006
in: FolderCompareResult folder_result; ExportOptions? options
out: tuple[str,int] rendered
func: renders RFC-4180 UTF-8 CSV rows with canonical columns applying diff_only (`status != "same"`) and neutralizing spreadsheet formula triggers (`=`, `+`, `-`, `@`, tab, CR, LF, including after leading whitespace) on all string cells
module: src/folio/compare_export.py
examples: (T-411) row `rel_path=" =CMD|'/C calc'!A0"` -> CSV cell begins with `"' =CMD"` while numeric `left_size=42` stays `"42"`

render_compare_unified_diff
req: R-CMPE-004, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders git-apply-compatible unified patch text with C-quoted special paths, `/dev/null` headers for one-sided text files, valid @@ hunks within rendered UTF-8 inline byte budgets, and safe skip comments for binary, oversized, or non-inline entries
module: src/folio/compare_export.py
examples: (T-412) changed text file + right-only text file + binary `.bin` -> emits valid `git apply` hunks including `--- /dev/null` and a non-crashing skip comment for `.bin`

export_compare_report
req: R-CMPE-001, R-CMPE-002, R-CMPE-003, R-CMPE-004, R-CMPE-005, R-CMPE-006, R-CMPE-007
in: str|Path output_path; FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: ExportResult result
func: validates export options, nested diff options, single-source presence, and destination path without pre-resolving symlinks, refuses trailing separators, symlinks, reparse points, directories, special files, and Windows reserved device names, renders the selected format, and commits atomically via closed sibling temp file and os.replace with guaranteed temp cleanup
module: src/folio/compare_export.py
examples: (T-413) valid `fmt="html"` destination (including bare `"report.html"`) -> `ok=True`, `bytes_written > 0`; symlink, FIFO, dual-source, or `fmt="bogus"` -> `ok=False`, `bytes_written=0`, target untouched
