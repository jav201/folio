# folio v2.2 inc-2 graph

## Nodes

compare_text_files
req: R-CMPD-001, R-CMPD-002, R-CMPD-004, R-CMPD-009
in: str|Path left_path; str|Path right_path; FileDiffOptions? options
out: FileDiffResult result
func: validates options and paths, opens regular files descriptor-safely under max_text_bytes, rejects NUL binaries, oversized files, links, and special files without unbounded reads, normalizes keys by whitespace/case/EOL options, aligns lines with unique-line anchor splitting and bounded block diffs, and returns side-by-side FileDiffLine rows and contiguous 1-based FileDiffHunk spans
module: src/folio/compare_file.py
examples: (T-401) two C files differing in 2 separated blocks -> `status="ok"`, `len(hunks)==2`, exact added/deleted/replaced counts; `ignore_whitespace=True` on indentation-only edit -> `status="identical"`; NUL bytes -> `status="binary"`; size > `max_text_bytes` -> `status="oversized"`

compute_intraline_spans
req: R-CMPD-003
in: str left_text; str right_text; int max_chars
out: tuple[tuple[tuple[int,int],...],tuple[tuple[int,int],...]] spans
func: lazily computes non-overlapping character highlight span tuples for a replaced line pair and returns empty tuples for identical strings or strings exceeding max_chars
module: src/folio/compare_file.py
examples: (T-402) `"TORQUE_LIM_410"` vs `"TORQUE_LIM_420"` -> `(((11, 13),), ((11, 13),))`; identical strings or length > `max_chars` -> `((), ())`

format_unified_diff
req: R-CMPD-007
in: FileDiffResult result; int? context_lines; str? left_label; str? right_label
out: tuple[str,...] lines
func: formats standard unified diff headers and @@ context hunks from a FileDiffResult with CR/LF-sanitized header labels and returns empty tuple on identical or non-ok results
module: src/folio/compare_file.py
examples: (T-403) 1-hunk FileDiffResult -> lines start with `"--- "` / `"+++ "` and contain `"@@ -"` hunk header; identical result -> `()`

step_hunk_index
req: R-CMPD-007
in: Sequence[FileDiffHunk] hunks; int current_row; str direction; bool wrap
out: int? target_row
func: computes next or previous hunk start row from current_row with optional wraparound and returns None safely on empty hunks or invalid direction
module: src/folio/compare_file.py
examples: (T-404) hunks at rows `(2, 10)` from `current_row=2`, `direction="next"` -> `10`; empty hunks -> `None`

compare_binary_window
req: R-CMPD-005, R-CMPD-009
in: str|Path left_path; str|Path right_path; int offset; int window_bytes; bool follow_symlinks
out: HexDiffResult result
func: opens both files descriptor-safely, aligns offset to 16 bytes, reads at most window_bytes per file, and emits 16-byte HexDiffRow tuples with per-byte diff masks, safe ASCII projections, total sizes, and changed byte count
module: src/folio/compare_file.py
examples: (T-405) two 256 KB firmware bins differing at offset `0x1008` with `offset=0x1000`, `window_bytes=64` -> `bytes_read <= 128`, `changed_bytes >= 1`, `rows[0].diff_mask[8] is True`; negative offset or `window_bytes=0` -> `status="error"`, `bytes_read=0`

find_next_binary_diff_offset
req: R-CMPD-006, R-CMPD-009
in: str|Path left_path; str|Path right_path; int start_offset; str direction; int chunk_bytes; bool follow_symlinks; Event? cancel_event
out: int? offset
func: scans binary files sequentially forward or backward in bounded 64 KB chunks honoring cancel_event and returns the 16-byte aligned offset of the next or previous differing byte or None when identical
module: src/folio/compare_file.py
examples: (T-406) 200 KB binaries differing at `0x20005` -> forward from `0` returns `0x20000`, backward from `0x30000` returns `0x20000`, forward from `0x20010` returns `None`

apply_hunk_copy
req: R-CMPD-008
in: FileDiffResult diff_result; int hunk_id; str direction
out: HunkCopyResult result
func: validates hunk_id and direction, refuses symlink destinations and stale external edits, splices only the selected hunk preserving destination dominant LF or CRLF line endings, and writes atomically via sibling temp file and os.replace
module: src/folio/compare_file.py
examples: (T-407) applying hunk 1 `"left_to_right"` on a 2-hunk CRLF file updates only hunk 1 preserving CRLF; symlink destination or `hunk_id=99` -> `ok=False`, destination untouched

suggest_export_filename
req: R-CMPE-006
in: str left_root; str right_root; str fmt; str? timestamp
out: str filename
func: generates a sanitized deterministic export filename from left and right root basenames, timestamp, and canonical format extension without path traversal or control characters
module: src/folio/compare_export.py
examples: (T-408) `suggest_export_filename("/rel/EV_V41", "/rel/EV_V42", "html", timestamp="20261214")` -> `"compare_EV_V41_vs_EV_V42_20261214.html"`

render_compare_html
req: R-CMPE-001, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders a 100% offline standalone HTML Side-by-Side compare report with zero external URLs, full HTML entity escaping across all filenames, errors, and file contents, scope filtering, and per-file and total inline diff byte budgets
module: src/folio/compare_export.py
examples: (T-409) folder result containing `<script>alert(1)</script>.txt` -> HTML contains `&lt;script&gt;`, zero raw `<script>`, and zero `http(s)://` URLs

render_compare_markdown
req: R-CMPE-002, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders a structured Markdown compare report with root metadata, status summary table, pipe-escaped scoped row table, and budget-capped fenced unified diff blocks
module: src/folio/compare_export.py
examples: (T-410) folder result with `a|b.c` -> Markdown table escapes pipe (`a\|b.c`) and honors `scope="diff_only"`

render_compare_csv
req: R-CMPE-003, R-CMPE-006
in: FolderCompareResult folder_result; ExportOptions? options
out: tuple[str,int] rendered
func: renders RFC-4180 UTF-8 CSV rows with canonical columns and neutralizes spreadsheet formula-injection triggers (`=`, `+`, `-`, `@`, tab, CR) on string cells by prefixing a single quote
module: src/folio/compare_export.py
examples: (T-411) row `rel_path="=CMD|'/C calc'!A0"` -> CSV cell begins with `"'=CMD"` while numeric `left_size=42` stays `"42"`

render_compare_unified_diff
req: R-CMPE-004, R-CMPE-006
in: FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: tuple[str,int,int,int] rendered
func: renders git-apply-compatible unified patch text with CR/LF-sanitized `--- a/` and `+++ b/` headers, valid @@ hunks for text diffs within inline byte budgets, and safe skip notices for binary or oversized files
module: src/folio/compare_export.py
examples: (T-412) changed text file + binary `.bin` file -> emits `--- a/src/app.c` / `+++ b/src/app.c` / `@@` hunks and a non-crashing binary skip comment for `.bin`

export_compare_report
req: R-CMPE-001, R-CMPE-002, R-CMPE-003, R-CMPE-004, R-CMPE-005, R-CMPE-006, R-CMPE-007
in: str|Path output_path; FolderCompareResult? folder_result; FileDiffResult? file_result; ExportOptions? options
out: ExportResult result
func: validates export options, source presence, and destination path, refuses symlinks and directories without writing, renders the selected format, and commits atomically via sibling temporary file and os.replace with guaranteed temp cleanup on error
module: src/folio/compare_export.py
examples: (T-413) valid `fmt="html"` destination -> `ok=True`, `bytes_written > 0`, file exists; symlink destination or `fmt="bogus"` -> `ok=False`, `bytes_written=0`, target untouched
