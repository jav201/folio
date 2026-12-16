# folio v2.4 inc-1 graph

## Nodes

is_denied_error
req: R-CLD-005
in: BaseException exc
out: bool
func: returns True iff _classify_access_error(exc) == "denied" covering PermissionError, EACCES, EPERM, and Windows access-denied winerrors 5, 65, 1314, and 1326
module: src/folio/fs_safe.py
examples: (T-800) `OSError` with `winerror=1314` -> `True`; `OSError` with `winerror=87` -> `False`

is_cloud_reparse_tag
req: R-CLD-001
in: object tag
out: bool
func: returns True only when tag is a non-bool int in 1..0xFFFFFFFF matching IO_REPARSE_TAG_ONEDRIVE (0x80000021) or the masked Microsoft Cloud Files range (tag & ~IO_REPARSE_TAG_CLOUD_MASK) == IO_REPARSE_TAG_CLOUD_BASE (0x9000001A..0x9000F01A)
module: src/folio/fs_safe.py
examples: (T-801) `is_cloud_reparse_tag(0x9000601A)` -> `True`; `is_cloud_reparse_tag(0x80000021)` -> `True`; `is_cloud_reparse_tag(0xA000000C)` -> `False`; `is_cloud_reparse_tag(True)` -> `False`

is_link_reparse_stat
req: R-CLD-002
in: object st
out: bool
func: fail-closed link and reparse classifier that validates st_mode, st_reparse_tag, and st_file_attributes as non-bool 32-bit unsigned ints before checking values (preventing False/0.0/negative/corrupt bypasses and C _stat OverflowError), returns True on S_ISLNK, malformed field, non-cloud reparse tag, or untagged FILE_ATTRIBUTE_REPARSE_POINT, and returns False on valid explicit cloud reparse tags without S_ISLNK or plain stat
module: src/folio/fs_safe.py
examples: (T-802) `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x0410, st_reparse_tag=0x9000601A)` -> `False`; `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x0400)` -> `True`; `SimpleNamespace(st_mode=-1)` -> `True`; `SimpleNamespace(st_file_attributes=False)` -> `True`; `SimpleNamespace(st_reparse_tag=0x9000601A, st_file_attributes="corrupt")` -> `True`

is_unhydrated_cloud_stat
req: R-CLD-003
in: object st
out: bool
func: returns True only for non-None, non-link stat metadata whose validated 32-bit unsigned mode is non-directory and whose validated 32-bit unsigned file attributes lack FILE_ATTRIBUTE_DIRECTORY and carry FILE_ATTRIBUTE_OFFLINE, FILE_ATTRIBUTE_RECALL_ON_OPEN, or FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
module: src/folio/fs_safe.py
examples: (T-803) `SimpleNamespace(st_mode=0o100644, st_file_attributes=0x00400400, st_reparse_tag=0x9000601A)` -> `True`; `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x00400410, st_reparse_tag=0x9000601A)` -> `False`; `SimpleNamespace(st_mode=0o100644, st_file_attributes=-1)` -> `False`

is_safe_traversable_dir_stat
req: R-CLD-004
in: object st
out: bool
func: returns True only when st is non-None with validated 32-bit unsigned non-bool int S_ISDIR(st_mode) and is_link_reparse_stat(st) is False, returning False without raising on out-of-range modes
module: src/folio/fs_safe.py
examples: (T-804) cloud dir stat -> `True`; junction or untagged 0x0400 dir stat -> `False`; `SimpleNamespace(st_mode=-1)` -> `False`

strip_local_extended_prefix
req: R-CLD-005
in: str native
out: str?
func: strips Windows `\\?\` prefix only for strictly normalized rooted local drive paths (`\\?\C:\...`) containing no forward slashes, NULs, double backslashes, dot or dot-dot segments, trailing spaces or dots, or Windows reserved device names (CON, PRN, AUX, NUL, COM1..9, LPT1..9), returning None for UNC, drive-relative, device, or hostile paths
module: src/folio/fs_safe.py
examples: (T-805) `strip_local_extended_prefix("\\\\?\\C:\\Users\\a\\SP")` -> `"C:\\Users\\a\\SP"`; `strip_local_extended_prefix("\\\\?\\C:foo")` -> `None`; `strip_local_extended_prefix("\\\\?\\C:\\dir\\NUL")` -> `None`; `strip_local_extended_prefix("\\\\?\\C:\\dir\\sub ")` -> `None`; `strip_local_extended_prefix("\\\\?\\UNC\\srv\\sh")` -> `None`

safe_is_dir
req: R-CLD-005
in: str|Path path
out: bool
func: checks directory existence via to_native_path and retries once with strip_local_extended_prefix(native) only on False or non-denied OSError, never retrying is_denied_error, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-806) `Path("\\\\?\\C:\\SP").is_dir()` returns False while `Path("C:\\SP").is_dir()` returns True -> `True`; denied winerror -> `False` with 1 attempt

safe_exists
req: R-CLD-005
in: str|Path path
out: bool
func: checks path existence via to_native_path and retries once with strip_local_extended_prefix(native) only on False or non-denied OSError, never retrying is_denied_error, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-807) `Path("\\\\?\\C:\\SP\\f.txt").exists()` returns False while `Path("C:\\SP\\f.txt").exists()` returns True -> `True`; `Path("\\\\?\\C:\\dir\\NUL").exists()` -> `False` with no retry

safe_stat
req: R-CLD-005
in: str|Path path; bool follow_symlinks
out: os.stat_result?
func: queries lstat or stat via to_native_path and retries once with strip_local_extended_prefix(native) only on non-denied OSError, returning None without retry on is_denied_error, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-808) `os.lstat("\\\\?\\C:\\SP")` raises OSError(EINVAL) while `os.lstat("C:\\SP")` returns stat -> returns stat; `OSError(winerror=1314)` -> `None` with 1 attempt

probe_dir_access
req: R-CLD-005
in: str|Path path; Callable? scandir_fn
out: AccessState
func: probes directory readability via per-attempt handle-closing helper on to_native_path and retries once with strip_local_extended_prefix(native) only on non-denied OSError, never retrying is_denied_error, RuntimeError, or ValueError
module: src/folio/fs_safe.py
examples: (T-809) `scandir("\\\\?\\C:\\SP")` raises OSError(87) and `scandir("C:\\SP")` succeeds -> `"ok"`; `OSError(winerror=65)` -> `"denied"` with 1 call

MetadataScanner._open_scandir
req: R-CLD-007
in: str path
out: os.ScandirIterator
func: opens os.scandir on native_path(path) and retries opening once with strip_local_extended_prefix(native) only on non-denied OSError before yielding the iterator so child iteration never duplicates
module: src/folio/scanner.py
examples: (T-810) `os.scandir("\\\\?\\C:\\SP")` raises OSError(87) and `os.scandir("C:\\SP")` succeeds -> returns iterator; `OSError(winerror=5)` raises without retry

MetadataScanner._read_directory
req: R-CLD-006, R-CLD-007
in: str path; int discovered; int scanned; int issues
out: tuple[DirectoryMetadata,list[str]]
func: opens directory via _open_scandir (classifying denied open errors via is_denied_error as denied and other OSError as offline), checks symlink and junction before stat, retries non-denied per-entry stat OSError once via safe_stat, classifies cloud reparse dirs via is_link_reparse_stat as normal traversable folders, refuses to descend when stat metadata remains unavailable (fail closed), preserves confirmed is_link on stat error, and counts all entry errors in entry_issues
module: src/folio/scanner.py
examples: (T-811) child dir with `st_file_attributes=0x0410, st_reparse_tag=0x9000601A` -> `is_dir=True, is_link=False` queued in `child_dirs`; child dir whose `item.stat()` raises non-denied OSError and `safe_stat()` returns cloud stat -> `is_dir=True, is_link=False` queued; child dir whose `item.stat()` and `safe_stat()` both fail -> `is_dir=False`, NOT queued, `entry_issues += 1`

_is_reparse_point
req: R-CLD-008
in: object st
out: bool
func: delegates reparse-point link classification for directory watch root and child entries to fs_safe.is_link_reparse_stat so cloud-synced folders are watchable while symlinks, junctions, and untagged reparse points stay blocked
module: src/folio/fs_watch.py
examples: (T-812) cloud-tagged dir stat -> `False` (watchable root and child kind `"d"`); untagged 0x0400 dir stat -> `True` (empty snapshot and child kind `"l"`)

capture_dir_snapshot
req: R-CLD-008
in: str|Path path; int max_entries; PathHealthCache? health_cache; Callable? is_remote_fn
out: DirectoryWatchSnapshot
func: snapshots local watchable directories allowing cloud-tagged reparse roots via _is_reparse_point and retrying os.scandir open once via strip_local_extended_prefix(native) on non-denied OSError before setting health_cache to offline
module: src/folio/fs_watch.py
examples: (T-813) cloud root whose `os.scandir("\\\\?\\C:\\SP")` fails with OSError(87) and `os.scandir("C:\\SP")` succeeds -> valid snapshot and health_cache NOT poisoned offline

_is_reparse_point
req: R-CLD-009
in: object st
out: bool
func: delegates reparse-point link classification for folder and file comparison engines to fs_safe.is_link_reparse_stat so cloud-synced directories and files compare normally while symlinks, junctions, and untagged reparse points remain recorded as links
module: src/folio/compare_folder.py
examples: (T-814) cloud-tagged dir and file stat -> `False` (descended and compared); junction tag 0xA0000003 or untagged 0x0400 -> `True` (recorded as `"link"`)

_validate_root_dir
req: R-CLD-009
in: str|Path raw_root; str side_label
out: tuple[str?,str?]
func: validates comparison root directory with one-shot strip_local_extended_prefix fallback on non-denied os.stat OSError
module: src/folio/compare_folder.py
examples: (T-815) root `"C:\\SP"` where `os.stat("\\\\?\\C:\\SP")` fails with OSError(87) and `os.stat("C:\\SP")` succeeds -> returns validated root

_walk_tree_entries
req: R-CLD-009
in: str root; str side; FolderCompareOptions options; Event? cancel_event; Callable? on_discover
out: tuple[dict[str,_ScannedEntry],tuple[FolderCompareRow,...],set[str],bool,bool]
func: walks directory tree descending into cloud-tagged reparse dirs while recording symlinks, junctions, and untagged reparse points as links, retrying os.scandir open once via strip_local_extended_prefix on non-denied OSError
module: src/folio/compare_folder.py
examples: (T-816) folder with cloud-tagged subdir and untagged reparse dir -> descends into cloud subdir and records untagged reparse as `"link"`

_open_regular_file
req: R-CLD-009
in: str path; bool follow_symlinks
out: tuple[int,os.stat_result]
func: opens regular file safely without following symlinks or non-cloud reparse points, allowing cloud-tagged regular files via _is_reparse_point and retrying lstat/open once via strip_local_extended_prefix on non-denied OSError
module: src/folio/compare_folder.py
examples: (T-817) cloud-tagged regular file -> opens safely and compares bytes; symlink or untagged reparse file -> raises OSError
