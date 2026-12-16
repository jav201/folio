# Requirements, folio v2.2, increment 1

## User stories

**US-12.** As an engineer comparing two large project or release folders without WinMerge or Beyond Compare installed, I want a fast progressive pure-Python folder comparison engine that skips unchanged files at zero byte-read cost, probes same-size edges before short-circuit streaming, protects against symlinks, loops, special files, remote shares, and oversized trees, supports live progress and cancellation, and filters rows deterministically, so that folder diffs finish rapidly and never hang or exhaust memory.

## Requirements

### R-CMPF-001 Recursive directory discovery and deterministic alignment

- **Story:** US-12
- **Statement:** When two accessible directories are compared, the system shall walk both directory trees without opening file contents during discovery, align entries by normalized relative path with per-side entry kind metadata, classify one-sided entries as `left_only` or `right_only`, classify file-versus-directory pairs as `type_mismatch` and prune descendants strictly under the mismatched directory boundary, and return rows sorted deterministically by relative path and tie-breakers.
- **Pass threshold:** 6/6 alignment, one-sided file and empty-dir, type-mismatch boundary pruning, nested-path, and deterministic-sort cases
- **Negative control:** a mutant that reverses deterministic relative-path sorting or misclassifies `type_mismatch` or prunes sibling prefix paths

### R-CMPF-002 Hostile, missing, and non-directory root rejection

- **Story:** US-12
- **Statement:** If either comparison root path is empty, whitespace-only, contains a NUL character, fails home-directory expansion, does not exist, is not a directory, or raises a permission or operating-system error during root validation, then the system shall return a structured error result with zero file bytes read and without raising an unhandled exception.
- **Pass threshold:** 7/7 empty, whitespace, NUL, bad-tilde, missing, file-as-root, and permission-denied root cases
- **Negative control:** a mutant that allows invalid, unexpandable, or missing root paths to raise an unhandled exception instead of returning a structured error result

### R-CMPF-003 Tier 0 zero-byte metadata triage

- **Story:** US-12
- **Statement:** When paired regular files are evaluated during metadata triage, the system shall classify differing file sizes as `diff_size` with zero bytes read, classify equal-size pairs in `size_only` mode as `same` with zero bytes read, and classify equal-size pairs whose modification timestamps match within the configured timestamp tolerance in `fast` mode as `same` with zero bytes read.
- **Pass threshold:** 4/4 size-mismatch, size-only equal, fast-mode mtime-match, and fast-mode mtime-mismatch cases
- **Negative control:** a mutant that opens and reads file contents for size-mismatched pairs or for matching size-and-mtime pairs in `fast` mode

### R-CMPF-004 Tier 1 bounded 4 KB head-and-tail edge probe

- **Story:** US-12
- **Statement:** When paired equal-size files require content verification and each file is larger than twice the configured edge-probe window, the system shall compare the head window and tail window bytes before full streaming, classify mismatching pairs as `diff_content` at the `edge-4K` phase, and read at most twice the edge window per file on edge mismatch.
- **Pass threshold:** 3/3 head-difference, tail-difference, and byte-read-ceiling cases
- **Negative control:** a mutant that skips the tail edge probe or reads the entire file even when the first or last 4096 bytes differ

### R-CMPF-005 Tier 2 bounded 64 KB short-circuit streaming and live-size TOCTOU safety

- **Story:** US-12
- **Statement:** When paired equal-size files pass Tier 1 edge probing or fit within twice the edge-probe window, the system shall verify regular-file descriptors and live file sizes before and after bounded 64 KB chunk streaming without loading full files into memory, stop immediately on the first differing chunk to classify `diff_content` at the `chunk-64K` phase, classify concurrent size drift as `diff_size`, and classify verified matching streams as `same`.
- **Pass threshold:** 5/5 interior-diff short-circuit, matching-content, small-file content, concurrent size-drift, and byte-ceiling cases
- **Negative control:** a mutant that continues reading remaining chunks after finding a differing chunk or misclassifies an interior-byte difference or concurrent file growth as `same`

### R-CMPF-006 Zero-byte empty file pair fast-path

- **Story:** US-12
- **Statement:** When both files in a paired regular-file entry have a size of zero bytes, the system shall classify the pair as `same` at the `meta-0B` phase with zero bytes read and without opening either file.
- **Pass threshold:** 2/2 fast-mode and content-mode zero-byte pair cases
- **Negative control:** a mutant that opens empty zero-byte files for chunk streaming instead of short-circuiting at Tier 0

### R-CMPF-007 Symbolic link, NTFS reparse-point, and special-file safety

- **Story:** US-12
- **Statement:** If directory discovery or file opening encounters a symbolic link or NTFS reparse point with link-following disabled or encounters a non-regular special file such as a named pipe, socket, or device node, then the system shall record links as `link` without descending into link targets or opening link file targets, prune descendants beneath a paired directory-versus-link entry, and isolate non-regular special files as sanitized `error` rows without blocking.
- **Pass threshold:** 5/5 symlinked directory loop, one-sided and paired symlink, link-versus-dir pruning, NTFS reparse-point, and non-blocking special-file cases
- **Negative control:** a mutant that descends into symbolic-link directories, opens symlink targets without no-follow protection, or opens a FIFO special file as a regular file

### R-CMPF-008 Per-entry permission and operating-system error isolation

- **Story:** US-12
- **Statement:** If scanning a subdirectory or opening a paired file raises a permission error or operating-system error, then the system shall record a side-attributed `error` row carrying a sanitized message stripped of ANSI escape sequences and control characters, suppress duplicate empty-directory rows for that errored directory, and continue comparing all remaining accessible entries.
- **Pass threshold:** 4/4 unreadable subdirectory, unreadable file pair, side-path attribution, and control-character error sanitization cases
- **Negative control:** a mutant that aborts the entire folder comparison or leaks raw ANSI or terminal control characters when an entry raises a permission error

### R-CMPF-009 Depth, entry-count, and exclude-pattern bounds

- **Story:** US-12
- **Statement:** If directory traversal reaches the configured maximum recursion depth on a subdirectory or reaches the per-tree maximum entry cap or encounters an entry matching a configured exclude pattern, then the system shall prune and omit excluded entries, stop traversal at the cap including error rows in the entry count, and mark the comparison result truncated for any triggered depth or entry cap.
- **Pass threshold:** 5/5 exclude-pattern directory pruning, case-aware exclude matching, max-depth truncation, max-entries truncation, and uncapped non-truncated cases
- **Negative control:** a mutant that ignores exclude patterns or fails to set the truncated flag when the maximum entry or depth cap is hit

### R-CMPF-010 Cooperative cancellation during walk and byte verification

- **Story:** US-12
- **Statement:** When the cancellation signal is triggered before or during directory traversal or chunked byte comparison, the system shall stop pending work promptly, omit unverified cancelled file pairs rather than misclassifying them as equal or errored, mark the comparison result cancelled, and return partial rows and telemetry without raising an exception.
- **Pass threshold:** 3/3 pre-cancelled, mid-walk cancelled, and mid-stream cancelled omission cases
- **Negative control:** a mutant that ignores the cancellation event during chunked file verification or emits cancelled pairs as `same`

### R-CMPF-011 Serialized progress callbacks and aggregate efficiency telemetry

- **Story:** US-12
- **Statement:** When a progress callback is supplied for folder comparison, the system shall deliver serialized monotonic progress snapshots on the orchestrator thread reporting discovered entries, verified pairs, bytes read, and zero-byte skipped counts, isolate callback exceptions without leaking worker threads, and finalize exact per-status totals and non-negative elapsed seconds in the returned result.
- **Pass threshold:** 5/5 callback delivery, monotonicity, callback-exception safety, status-count reconciliation, and zero-byte skip accounting cases
- **Negative control:** a mutant that never invokes the progress callback or miscounts status totals and zero-byte skipped pairs

### R-CMPF-012 Case-sensitivity pairing, collision determinism, and forward-slash normalization

- **Story:** US-12
- **Statement:** When directories are compared under case-insensitive or case-sensitive mode, the system shall align entries using case-folded keys under case-insensitive mode using left-side display casing, resolve same-side case-folded collisions deterministically by keeping the lexicographically smallest exact path and emitting a sanitized `error` row for the colliding entry, align by exact keys under case-sensitive mode, and join path segments with forward slashes without rewriting literal filename characters.
- **Pass threshold:** 4/4 case-insensitive pairing, same-side collision determinism, case-sensitive separation, and forward-slash segment joining cases
- **Negative control:** a mutant that hardcodes case-sensitive alignment or silently overwrites same-side case-folded colliding entries

### R-CMPF-013 Deterministic row filtering and substring query projection

- **Story:** US-12
- **Statement:** When folder comparison rows are filtered by canonical status category (`all`, `diff`, `left_only`, `right_only`, `same`, `link`, `error`) and an optional case-insensitive relative-path substring query, the system shall return a new tuple containing only matching rows in their original order without mutating the source rows and return an empty tuple for unrecognized filter categories.
- **Pass threshold:** 8/8 category filter modes, unrecognized category, substring query, combined filter, and non-mutation cases
- **Negative control:** a mutant that drops `diff_size` or `type_mismatch` rows from the `diff` category filter or ignores the substring query

### R-CMPF-014 Binary hint classification during byte verification

- **Story:** US-12
- **Statement:** When paired files are probed during Tier 1 or Tier 2 byte reads, the system shall flag a file pair as binary-hinted upon observing a NUL byte in the initial sampled bytes without issuing extra disk reads.
- **Pass threshold:** 2/2 binary NUL-byte detection and clean UTF-8 text non-binary detection cases
- **Negative control:** a mutant that fails to set the binary hint on NUL-containing files during byte verification

### R-CMPF-015 Remote-share single-worker concurrency cap

- **Story:** US-12
- **Statement:** If either comparison root is classified as a remote network share including device-UNC, padded-UNC, Linux remote mounts, symlinked remote ancestors, or a failing remote-detection probe, then the system shall cap file-verification worker concurrency to a single worker for that run.
- **Pass threshold:** 4/4 UNC and device-UNC remote cap, Linux remote-mount cap, failing-probe fail-closed cap, and local-root multi-worker cases
- **Negative control:** a mutant that spawns multiple concurrent file-verification workers against a remote network share or device-UNC path

### R-CMPF-016 Invalid compare option bounds rejection

- **Story:** US-12
- **Statement:** If folder comparison receives an unknown compare mode, non-positive or oversized chunk size, negative or oversized edge window, negative max depth, non-positive max entries, non-positive max workers, or negative or non-finite time tolerances, then the system shall return a structured error result with zero bytes read and without raising an unhandled exception.
- **Pass threshold:** 6/6 invalid mode, zero and negative chunk size, negative edge size, invalid depth or entries cap, invalid workers, and NaN or negative tolerance cases
- **Negative control:** a mutant that accepts `chunk_bytes=0` or an invalid compare mode without returning a structured error result

## Slice

| Function | File | Requirements |
|---|---|---|
| `FolderCompareOptions` | `src/folio/compare_folder.py` | R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-007, R-CMPF-009, R-CMPF-012, R-CMPF-015, R-CMPF-016 |
| `FolderCompareRow` | `src/folio/compare_folder.py` | R-CMPF-001, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-012, R-CMPF-014 |
| `FolderCompareProgress` | `src/folio/compare_folder.py` | R-CMPF-011 |
| `FolderCompareResult` | `src/folio/compare_folder.py` | R-CMPF-001, R-CMPF-002, R-CMPF-009, R-CMPF-010, R-CMPF-011, R-CMPF-016 |
| `_sanitize_error_text` | `src/folio/compare_folder.py` | R-CMPF-008 |
| `_validate_options` | `src/folio/compare_folder.py` | R-CMPF-016 |
| `_validate_root_dir` | `src/folio/compare_folder.py` | R-CMPF-002, R-CMPF-015 |
| `_walk_tree_entries` | `src/folio/compare_folder.py` | R-CMPF-001, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-012 |
| `_compare_file_pair` | `src/folio/compare_folder.py` | R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-010, R-CMPF-014 |
| `compare_folders` | `src/folio/compare_folder.py` | R-CMPF-001, R-CMPF-002, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-011, R-CMPF-012, R-CMPF-014, R-CMPF-015, R-CMPF-016 |
| `filter_compare_rows` | `src/folio/compare_folder.py` | R-CMPF-013 |
