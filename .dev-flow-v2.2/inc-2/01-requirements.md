# Requirements, folio v2.2, increment 2

## User stories

**US-13.** As an engineer inspecting changed text or binary files in folio without WinMerge or Beyond Compare, I want a fast anchor-split line diff engine with whitespace, case, and line-ending controls, lazy viewport-only intra-line character highlights, bounded 64 KB windowed binary Hex Diff for firmware and large files, and safe atomic single-hunk copy, so that large source files and multi-megabyte binaries open instantaneously without UI freezes or out-of-memory errors.

**US-15.** As an engineer sharing or archiving comparison results with teammates or auditors, I want to export any folder comparison or file diff on demand to self-contained HTML Side-by-Side, Markdown, CSV, or Unified `.diff` files written atomically with XSS, CSV formula-injection, and symlink-overwrite protections, so that compare evidence is portable, accurate, and safe to open anywhere.

## Requirements

### R-CMPD-001 Anchor-split fast line diff and hunk indexing

- **Story:** US-13
- **Statement:** When two text files are compared, the system shall align lines by splitting around unique matching anchor lines before computing fine-grained block differences, emit side-by-side aligned rows (`equal`, `replace`, `delete`, `insert`) with 1-based line numbers and contiguous 1-based hunk indices, and report exact added, deleted, and replaced line counts.
- **Pass threshold:** 5/5 equal, replace, insert, delete, and multi-hunk anchor-split cases
- **Negative control:** a mutant that collapses all hunks into hunk zero or misclassifies replaced lines as equal

### R-CMPD-002 Whitespace, case, and line-ending comparison options

- **Story:** US-13
- **Statement:** When text file comparison runs with ignore-whitespace, ignore-case, or ignore-EOL options enabled, the system shall normalize comparison keys according to the active flags so lines differing only in ignored whitespace, letter casing, or CRLF-versus-LF endings classify as `equal` and preserve original raw line text for display.
- **Pass threshold:** 4/4 ignore-whitespace, ignore-case, ignore-EOL, and strict-default cases
- **Negative control:** a mutant that ignores the whitespace, case, or line-ending normalization flags during line comparison

### R-CMPD-003 Viewport-lazy intra-line character-span highlighting

- **Story:** US-13
- **Statement:** When intra-line highlight spans are requested for a replaced line pair, the system shall compute bounded non-overlapping character highlight spans for the left and right strings lazily on demand and return empty span tuples for identical strings or lines exceeding the configured character cap without stalling.
- **Pass threshold:** 4/4 single-token replace, multi-token replace, identical strings, and over-cap safety cases
- **Negative control:** a mutant that returns empty highlight spans for every replaced line pair

### R-CMPD-004 Safe text decoding, binary detection, and oversized-file cap

- **Story:** US-13
- **Statement:** If a file compared in text mode contains NUL bytes, exceeds the configured text-diff byte ceiling, is a non-regular special file, is a symbolic link with link-following disabled, or fails to open, then the system shall reject full text loading without exceeding the memory cap and return a structured result indicating binary, oversized, link, or sanitized error status.
- **Pass threshold:** 5/5 NUL-binary, oversized-cap, symlink-blocked, special-file, and missing-or-denied error cases
- **Negative control:** a mutant that loads oversized or NUL-containing binary files completely into text-diff memory instead of returning a bounded rejection status

### R-CMPD-005 Bounded 64 KB windowed binary Hex Diff

- **Story:** US-13
- **Statement:** When two files are compared in binary hex mode at a requested byte offset and window size, the system shall read strictly at most the configured window size per file from disk using descriptor-safe regular-file opens, emit 16-byte rows with per-byte difference flags and printable ASCII projections, and report exact total file sizes and changed byte count within the window.
- **Pass threshold:** 5/5 offset alignment, changed-byte mask, ASCII projection, different-length EOF padding, and byte-read ceiling cases
- **Negative control:** a mutant that reads past the requested window size or marks differing hex bytes as unchanged

### R-CMPD-006 Next and previous differing binary offset search

- **Story:** US-13
- **Statement:** When a caller searches forward or backward from a byte offset for a differing window in two binary files, the system shall scan sequentially in bounded 64 KB chunks without loading full files into RAM, return the 16-byte aligned offset of the first differing byte found or `None` for identical remaining streams, and honor cooperative cancellation.
- **Pass threshold:** 4/4 forward hit, backward hit, identical-tail none, and cancellation cases
- **Negative control:** a mutant that always returns offset zero or ignores backward search direction

### R-CMPD-007 Unified diff hunk generation and hunk navigation

- **Story:** US-13
- **Statement:** When unified diff lines or hunk-jump targets are requested from a file diff result, the system shall generate standard unified context hunks with `@@` headers and step between hunk start rows without index errors on zero-hunk files.
- **Pass threshold:** 4/4 unified hunk headers, context lines, next-and-prev hunk stepping, and zero-hunk safety cases
- **Negative control:** a mutant that emits malformed unified hunk headers or raises an index error on zero-hunk navigation

### R-CMPD-008 Atomic single-hunk copy with symlink and line-ending preservation

- **Story:** US-13
- **Statement:** When a caller applies a single indexed hunk from left to right or right to left, the system shall splice only that hunk into the destination lines preserving the destination file's dominant line ending (`LF` or `CRLF`), write via an atomic temporary file and replace, refuse symbolic-link destinations, and reject out-of-range hunk indices without modifying either file.
- **Pass threshold:** 5/5 L-to-R splice, R-to-L splice, CRLF preservation, symlink refusal, and invalid-hunk refusal cases
- **Negative control:** a mutant that overwrites a symbolic-link target or corrupts lines outside the selected hunk during hunk copy

### R-CMPD-009 Invalid diff option and hostile path rejection

- **Story:** US-13
- **Statement:** If file diff or hex diff receives invalid numeric bounds (non-positive window or max-bytes, negative offset, negative context lines) or empty, whitespace-only, or NUL-containing paths, then the system shall return a structured error result with zero bytes read and without raising an unhandled exception.
- **Pass threshold:** 5/5 hostile paths, negative offset, zero window, oversized window cap, and negative context cases
- **Negative control:** a mutant that accepts negative offsets or non-positive window sizes without returning a structured error result

### R-CMPE-001 Self-contained XSS-safe HTML Side-by-Side compare report

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `html`, the system shall generate a standalone offline HTML document containing zero external resource URLs, summary counts, filtered comparison rows, optional bounded inline file diffs, and full HTML entity escaping across all filenames, paths, error messages, and file contents.
- **Pass threshold:** 5/5 offline zero-CDN check, summary counts, scope filtering, optional inline diff, and XSS script-tag escaping cases
- **Negative control:** a mutant that emits unescaped script tags from hostile filenames or file lines into HTML output

### R-CMPE-002 Markdown compare report generation

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `markdown`, the system shall generate a structured Markdown report with root header metadata, status summary table, escaped pipe-safe row table honoring the selected scope filter, and optional fenced unified diff blocks for changed text files.
- **Pass threshold:** 4/4 header metadata, status summary, pipe-character escaping in filenames, and optional inline diff block cases
- **Negative control:** a mutant that fails to escape pipe characters in filenames or omits rows from the Markdown table

### R-CMPE-003 RFC-4180 CSV export with spreadsheet formula-injection neutralization

- **Story:** US-15
- **Statement:** When a folder comparison is exported as `csv`, the system shall write UTF-8 RFC-4180 CSV rows carrying canonical columns (`rel_path`, `status`, `phase`, `left_size`, `right_size`, `left_mtime`, `right_mtime`, `left_kind`, `right_kind`, `is_binary_hint`, `error`) and neutralize spreadsheet formula triggers (`=`, `+`, `-`, `@`, tab, CR) on string cells by prefixing a single quote.
- **Pass threshold:** 5/5 header schema, round-trip CSV parsing, formula-trigger neutralization, scope filtering, and clean-cell preservation cases
- **Negative control:** a mutant that writes raw formula-prefixed filenames into CSV cells without formula-injection neutralization

### R-CMPE-004 Git-apply-compatible Unified patch export

- **Story:** US-15
- **Statement:** When a folder comparison or file diff is exported as `unified_diff`, the system shall generate standard unified patch headers (`--- a/<rel_path>` and `+++ b/<rel_path>`) with valid `@@` hunks for changed text files, emit header notices skipping binary or oversized files without crashing, and strip CR and LF injection characters from header paths.
- **Pass threshold:** 4/4 multi-file unified patch format, single-file diff patch, binary-file skip notice, and newline-in-filename sanitization cases
- **Negative control:** a mutant that omits unified patch file headers or crashes on binary files during unified patch export

### R-CMPE-005 Atomic temp-file write and symlink-overwrite refusal

- **Story:** US-15
- **Statement:** When writing any exported compare report to a destination path, the system shall refuse empty, NUL-containing, directory, or symbolic-link destination paths without modifying the target, write full UTF-8 bytes to a sibling temporary file with clean error cleanup, and commit via atomic replace returning exact written byte count and resolved path.
- **Pass threshold:** 5/5 atomic write success, symlink refusal, directory refusal, hostile path refusal, and temp-file cleanup on write error cases
- **Negative control:** a mutant that overwrites a symbolic-link target or writes directly to the destination file without atomic replace

### R-CMPE-006 Scope selection, inline-diff byte budget, and deterministic default export naming

- **Story:** US-15
- **Statement:** When exporting a folder comparison with scope `diff_only` or `all` and optional inline diffs, the system shall export only rows matching the selected scope, cap embedded inline diffs at the configured per-file and total byte budgets, and produce a sanitized deterministic default filename matching the chosen export format extension.
- **Pass threshold:** 4/4 diff-only versus all scope, total inline budget cap, default filename sanitization, and format extension mapping cases
- **Negative control:** a mutant that ignores `diff_only` scope or embeds inline diffs past the configured total inline byte budget

### R-CMPE-007 Invalid export format, scope, and budget rejection

- **Story:** US-15
- **Statement:** If export is invoked with an unknown format, unknown scope, invalid inline budget, or missing source compare result, then the system shall return a structured error outcome without creating or modifying any file on disk and without raising an unhandled exception.
- **Pass threshold:** 4/4 unknown format, unknown scope, negative budget, and zero disk writes on rejection cases
- **Negative control:** a mutant that accepts an unknown export format or raises an unhandled exception instead of returning a structured error outcome

## Slice

| Function | File | Requirements |
|---|---|---|
| `FileDiffOptions` | `src/folio/compare_file.py` | R-CMPD-001, R-CMPD-002, R-CMPD-003, R-CMPD-004, R-CMPD-007, R-CMPD-009 |
| `FileDiffLine` | `src/folio/compare_file.py` | R-CMPD-001, R-CMPD-002 |
| `FileDiffHunk` | `src/folio/compare_file.py` | R-CMPD-001, R-CMPD-007, R-CMPD-008 |
| `FileDiffResult` | `src/folio/compare_file.py` | R-CMPD-001, R-CMPD-002, R-CMPD-004, R-CMPD-009 |
| `HexDiffRow` | `src/folio/compare_file.py` | R-CMPD-005 |
| `HexDiffResult` | `src/folio/compare_file.py` | R-CMPD-005, R-CMPD-009 |
| `HunkCopyResult` | `src/folio/compare_file.py` | R-CMPD-008 |
| `compare_text_files` | `src/folio/compare_file.py` | R-CMPD-001, R-CMPD-002, R-CMPD-004, R-CMPD-009 |
| `compute_intraline_spans` | `src/folio/compare_file.py` | R-CMPD-003 |
| `format_unified_diff` | `src/folio/compare_file.py` | R-CMPD-007 |
| `step_hunk_index` | `src/folio/compare_file.py` | R-CMPD-007 |
| `compare_binary_window` | `src/folio/compare_file.py` | R-CMPD-005, R-CMPD-009 |
| `find_next_binary_diff_offset` | `src/folio/compare_file.py` | R-CMPD-006, R-CMPD-009 |
| `apply_hunk_copy` | `src/folio/compare_file.py` | R-CMPD-008 |
| `ExportOptions` | `src/folio/compare_export.py` | R-CMPE-001, R-CMPE-002, R-CMPE-003, R-CMPE-004, R-CMPE-006, R-CMPE-007 |
| `ExportResult` | `src/folio/compare_export.py` | R-CMPE-005, R-CMPE-007 |
| `suggest_export_filename` | `src/folio/compare_export.py` | R-CMPE-006 |
| `render_compare_html` | `src/folio/compare_export.py` | R-CMPE-001, R-CMPE-006 |
| `render_compare_markdown` | `src/folio/compare_export.py` | R-CMPE-002, R-CMPE-006 |
| `render_compare_csv` | `src/folio/compare_export.py` | R-CMPE-003, R-CMPE-006 |
| `render_compare_unified_diff` | `src/folio/compare_export.py` | R-CMPE-004, R-CMPE-006 |
| `export_compare_report` | `src/folio/compare_export.py` | R-CMPE-001, R-CMPE-002, R-CMPE-003, R-CMPE-004, R-CMPE-005, R-CMPE-006, R-CMPE-007 |
