# folio v2.2 inc-1 graph

## Nodes

FolderCompareOptions
req: R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-007, R-CMPF-009, R-CMPF-012, R-CMPF-015
in: str mode; int edge_bytes; int chunk_bytes; float mtime_tolerance_s; bool follow_symlinks; bool? case_sensitive; tuple[str,...] exclude_patterns; int max_depth; int max_entries; int max_workers; float progress_interval_s; bool include_dirs
out: FolderCompareOptions
func: immutable configuration contract holding compare mode, edge and chunk sizes, timestamp tolerance, symlink policy, case sensitivity, exclude globs, traversal caps, and worker concurrency bounds
module: src/folio/compare_folder.py
examples: (T-301) `FolderCompareOptions()` -> `mode="fast"`, `edge_bytes=4096`, `chunk_bytes=65536`, `follow_symlinks=False`, `max_workers=4`

FolderCompareRow
req: R-CMPF-001, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-012, R-CMPF-014
in: str rel_path; str status; str phase; str? left_path; str? right_path; int? left_size; int? right_size; float? left_mtime; float? right_mtime; bool is_dir; bool is_link; bool is_binary_hint; str? error
out: FolderCompareRow
func: immutable aligned comparison row carrying normalized forward-slash relative path, status, detection phase, per-side paths, sizes, timestamps, link/dir/binary flags, and sanitized error detail
module: src/folio/compare_folder.py
examples: (T-302) paired differing binary file -> `rel_path="fw/app.bin"`, `status="diff_content"`, `phase="edge-4K"`, `is_binary_hint=True`

FolderCompareProgress
req: R-CMPF-011
in: str phase; int discovered_entries; int verified_pairs; int total_pairs; int bytes_read; int zero_byte_skipped
out: FolderCompareProgress
func: immutable monotonic progress snapshot emitted during discovery, verification, and completion
module: src/folio/compare_folder.py
examples: (T-303) progress update mid-verify -> `phase="verify"`, `verified_pairs=5`, `total_pairs=10`, `bytes_read=16384`, `zero_byte_skipped=4`

FolderCompareResult
req: R-CMPF-001, R-CMPF-002, R-CMPF-009, R-CMPF-010, R-CMPF-011
in: str left_root; str right_root; str mode; tuple[FolderCompareRow,...] rows; dict[str,int] counts; int bytes_read; int zero_byte_skipped; float elapsed_s; int effective_workers; bool truncated; bool cancelled; str? error
out: FolderCompareResult
func: immutable comparison outcome carrying sorted rows, exact per-status counts, byte and skip telemetry, elapsed duration, worker count, truncation/cancellation flags, and top-level error
module: src/folio/compare_folder.py
examples: (T-304) invalid root -> `rows=()`, `bytes_read=0`, `error="Left root path is invalid"`

_sanitize_error_text
req: R-CMPF-008
in: BaseException|str exc
out: str
func: strips ANSI escape sequences and C0/C1 control characters from error strings, collapses whitespace, and caps length cleanly
module: src/folio/compare_folder.py
examples: (T-305) `PermissionError("denied \x1b[31mred\x1b[0m\r\nfoo")` -> `"denied red foo"`

_validate_root_dir
req: R-CMPF-002, R-CMPF-015
in: str|Path path; Callable? is_remote_fn
out: tuple[str?,bool,str?]
func: validates a comparison root against empty, whitespace, NUL, missing, non-directory, and permission-denied errors while classifying remote network shares without raising
module: src/folio/compare_folder.py
examples: (T-306) `""`, `"   "`, `"/tmp\x00a"`, missing dir, or file path -> `(None, False, "<reason>")`; accessible remote share -> `(root, True, None)`

_walk_tree_entries
req: R-CMPF-001, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-012
in: str root; FolderCompareOptions options; Event? cancel_event; Callable? on_discover
out: tuple[dict[str,_ScannedEntry],tuple[FolderCompareRow,...],bool,bool]
func: iteratively walks one directory tree with os.scandir without opening file contents, skips exclude globs, refuses symlink and NTFS reparse-point descent when disabled, isolates per-entry OS errors into sanitized error rows, enforces max_depth, max_entries, and cancel_event, and emits forward-slash relative paths keyed by case policy
module: src/folio/compare_folder.py
examples: (T-307) tree with symlinked parent loop, excluded `*.tmp`, and unreadable subdir -> loop not descended, `*.tmp` omitted, unreadable subdir emitted as `error` row, sibling files still collected

_compare_file_pair
req: R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-010, R-CMPF-014
in: str rel_path; _ScannedEntry left; _ScannedEntry right; FolderCompareOptions options; Event? cancel_event
out: tuple[FolderCompareRow,int,bool]
func: executes 3-tier progressive comparison on a paired file entry: symlink guard, Tier 0 zero-byte size/empty/mtime triage, Tier 1 4 KB head-and-tail edge probe with NUL binary hint, and Tier 2 bounded 64 KB short-circuit interior streaming with cancellation and error isolation
module: src/folio/compare_folder.py
examples: (T-308) differing size -> `("diff_size", "size-0B", bytes_read=0, zero_byte_skipped=True)`; equal-size 100 KB differing at tail -> `("diff_content", "edge-4K", bytes_read<=16384)`; equal-size 512 KB differing at offset 128 KB -> stops at differing chunk with `bytes_read < 400000` and `phase="chunk-64K"`

compare_folders
req: R-CMPF-001, R-CMPF-002, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-011, R-CMPF-012, R-CMPF-014, R-CMPF-015
in: str|Path left_root; str|Path right_root; FolderCompareOptions? options; Event? cancel_event; Callable? on_progress; Callable? is_remote_fn
out: FolderCompareResult
func: orchestrates root validation, remote single-worker concurrency cap, tree discovery, case-policy alignment, empty-dir and type-mismatch handling, Tier 0 triage, bounded-worker Tier 1/2 verification, throttled monotonic progress emission, deterministic sorting, and aggregate status telemetry
module: src/folio/compare_folder.py
examples: (T-309) local V41 vs V42 folders -> sorted `rows`, exact `counts`, `bytes_read=0` for unchanged fast-mode pairs, `effective_workers=1` when `is_remote_fn` returns `True`

filter_compare_rows
req: R-CMPF-013
in: Sequence[FolderCompareRow] rows; str kind; str query
out: tuple[FolderCompareRow,...]
func: filters comparison rows by status category (`all`, `diff`, `left_only`, `right_only`, `same`, `errors`) and optional case-insensitive relative-path substring without mutating input rows
module: src/folio/compare_folder.py
examples: (T-310) `filter_compare_rows(rows, kind="diff", query="ctrl")` -> returns only `diff_size`/`diff_content`/`type_mismatch` rows containing `"ctrl"` in original order
