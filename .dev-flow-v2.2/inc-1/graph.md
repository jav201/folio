# folio v2.2 inc-1 graph

## Nodes

FolderCompareOptions
req: R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-007, R-CMPF-009, R-CMPF-012, R-CMPF-015, R-CMPF-016
in: str mode; int edge_bytes; int chunk_bytes; float mtime_tolerance_s; bool follow_symlinks; bool? case_sensitive; tuple[str,...] exclude_patterns; int max_depth; int max_entries; int max_workers; float progress_interval_s
out: FolderCompareOptions
func: immutable configuration contract holding compare mode, bounded edge and chunk sizes, timestamp tolerance, symlink policy, case sensitivity, exclude globs, traversal caps, and worker concurrency bounds
module: src/folio/compare_folder.py
examples: (T-301) `FolderCompareOptions()` -> `mode="fast"`, `edge_bytes=4096`, `chunk_bytes=65536`, `follow_symlinks=False`, `max_workers=4`

FolderCompareRow
req: R-CMPF-001, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-012, R-CMPF-014
in: str rel_path; str status; str phase; str? left_path; str? right_path; int? left_size; int? right_size; float? left_mtime; float? right_mtime; str? left_kind; str? right_kind; bool is_dir; bool is_link; bool is_binary_hint; str? error
out: FolderCompareRow
func: immutable aligned comparison row carrying forward-slash relative path, status, detection phase, per-side paths, sizes, timestamps, per-side entry kinds, link/dir/binary flags, and sanitized error detail
module: src/folio/compare_folder.py
examples: (T-302) paired differing binary file -> `rel_path="fw/app.bin"`, `status="diff_content"`, `phase="edge-4K"`, `left_kind="file"`, `right_kind="file"`, `is_binary_hint=True`

FolderCompareProgress
req: R-CMPF-011
in: str phase; int discovered_entries; int verified_pairs; int total_pairs; int bytes_read; int zero_byte_skipped
out: FolderCompareProgress
func: immutable monotonic progress snapshot emitted on the orchestrator thread during discovery, verification, and completion with 0 <= zero_byte_skipped <= verified_pairs <= total_pairs
module: src/folio/compare_folder.py
examples: (T-303) progress update mid-verify -> `phase="verify"`, `verified_pairs=5`, `total_pairs=10`, `bytes_read=16384`, `zero_byte_skipped=4`

FolderCompareResult
req: R-CMPF-001, R-CMPF-002, R-CMPF-009, R-CMPF-010, R-CMPF-011, R-CMPF-016
in: str left_root; str right_root; str mode; tuple[FolderCompareRow,...] rows; dict[str,int] counts; int bytes_read; int zero_byte_skipped; float elapsed_s; int effective_workers; bool truncated; bool cancelled; str? error
out: FolderCompareResult
func: immutable comparison outcome carrying deterministically sorted rows, exact per-status counts, byte and skip telemetry, elapsed duration, effective worker count, truncation/cancellation flags, and top-level error
module: src/folio/compare_folder.py
examples: (T-304) invalid root or invalid option -> `rows=()`, `bytes_read=0`, `error="<reason>"`

_sanitize_error_text
req: R-CMPF-008
in: BaseException|str exc
out: str
func: strips OSC, DCS, CSI, 2-byte ESC sequences, and C0/C1 control characters from error strings, collapses whitespace, and caps length at 200 chars
module: src/folio/compare_folder.py
examples: (T-305) `PermissionError("denied \x1b[31mred\x1b[0m\x1b]0;t\x07\r\nfoo")` -> `"denied red foo"`

_validate_options
req: R-CMPF-016
in: FolderCompareOptions options
out: str?
func: validates compare mode, chunk_bytes (1..16 MiB), edge_bytes (0..16 MiB), max_depth (>=0), max_entries (>=1), max_workers (>=1), and finite non-negative time tolerances, returning a sanitized error string on violation or None when valid
module: src/folio/compare_folder.py
examples: (T-311) `FolderCompareOptions(chunk_bytes=0)` or `mode="bogus"` or `mtime_tolerance_s=float("nan")` -> non-empty error string; defaults -> `None`

_validate_root_dir
req: R-CMPF-002, R-CMPF-015
in: str|Path path; Callable? is_remote_fn
out: tuple[str?,bool,str?]
func: validates a comparison root against empty, whitespace, NUL, unexpandable tilde, missing, non-directory, and permission-denied errors while classifying UNC, device-UNC, padded-UNC, Linux remote mounts, symlinked remote ancestors, and failing remote probes fail-closed as remote without raising
module: src/folio/compare_folder.py
examples: (T-306) `""`, `"   "`, `"/tmp\x00a"`, `"~no_such_user_zz999"`, missing dir, or file -> `(None, False, "<reason>")`; device-UNC or remote mount -> `(root, True, None)`

_walk_tree_entries
req: R-CMPF-001, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-012
in: str root; str side; FolderCompareOptions options; Event? cancel_event; Callable? on_discover
out: tuple[dict[str,_ScannedEntry],tuple[FolderCompareRow,...],set[str],bool,bool]
func: iteratively walks one directory tree with os.scandir without opening file contents, joins segments with "/", prunes case-aware exclude globs, records symlinks and NTFS reparse points without descending when disabled, seeds root inode or canonical path cycle guard when link-following is enabled, isolates special files and OS errors into side-attributed sanitized error rows counted toward per-tree max_entries, resolves same-side case-insensitive collisions deterministically, tracks errored dir keys, and honors max_depth and cancel_event
module: src/folio/compare_folder.py
examples: (T-307) tree with symlink loop, FIFO special file, excluded `*.tmp`, colliding `A.txt`/`a.txt`, and unreadable subdir -> loop not descended, FIFO and unreadable subdir and colliding `a.txt` emitted as side-attributed `error` rows, `*.tmp` pruned

_compare_file_pair
req: R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-010, R-CMPF-014
in: str rel_path; _ScannedEntry left; _ScannedEntry right; FolderCompareOptions options; Event? cancel_event
out: tuple[FolderCompareRow?,int,bool]
func: executes 3-tier progressive comparison on a paired regular-file entry: symlink guard, Tier 0 zero-byte size/empty/mtime triage, descriptor-safe O_NOFOLLOW/O_NONBLOCK open with fstat S_ISREG and live size verification, Tier 1 4 KB head-and-tail edge probe with NUL binary hint, and Tier 2 bounded 64 KB short-circuit interior streaming with post-read size stability check, returning None row on mid-stream cancellation and isolating OS errors
module: src/folio/compare_folder.py
examples: (T-308) differing size -> `("diff_size", "size-0B", bytes_read=0, zero_byte_skipped=True)`; 100 KB differing at tail -> `("diff_content", "edge-4K", bytes_read<=16384)`; concurrent growth -> `("diff_size", "size-0B")`; mid-stream cancel -> `(None, bytes_read, False)`

compare_folders
req: R-CMPF-001, R-CMPF-002, R-CMPF-003, R-CMPF-004, R-CMPF-005, R-CMPF-006, R-CMPF-007, R-CMPF-008, R-CMPF-009, R-CMPF-010, R-CMPF-011, R-CMPF-012, R-CMPF-014, R-CMPF-015, R-CMPF-016
in: str|Path left_root; str|Path right_root; FolderCompareOptions? options; Event? cancel_event; Callable? on_progress; Callable? is_remote_fn
out: FolderCompareResult
func: orchestrates option and root validation, remote single-worker cap (capped at MAX_WORKERS_CAP locally), tree discovery, case-policy alignment with left-side display casing, exact segment-boundary type_mismatch and link-vs-dir pruning, empty-dir suppression on errored dirs, Tier 0 triage, bounded-window concurrent Tier 1/2 verification with cancel_futures shutdown, orchestrator-serialized exception-safe progress emission, deterministic tie-broken sorting, and exact aggregate telemetry
module: src/folio/compare_folder.py
examples: (T-309) local V41 vs V42 folders -> sorted `rows`, exact `counts`, `bytes_read=0` for unchanged fast-mode pairs, `effective_workers=1` when `is_remote_fn` returns `True` or raises

filter_compare_rows
req: R-CMPF-013
in: Sequence[FolderCompareRow] rows; str kind; str query
out: tuple[FolderCompareRow,...]
func: filters comparison rows by canonical status category (`all`, `diff`, `left_only`, `right_only`, `same`, `link`, `error`, returning empty tuple for unrecognized kind) and optional case-insensitive relative-path substring without mutating input rows
module: src/folio/compare_folder.py
examples: (T-310) `filter_compare_rows(rows, kind="diff", query="ctrl")` -> returns only `diff_size`/`diff_content`/`type_mismatch` rows containing `"ctrl"` in original order; `kind="bogus"` -> `()`
