# folio v2.4 inc-1 graph

## Nodes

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
func: fail-closed link and reparse classifier returning True on S_ISLNK mode, non-cloud or malformed non-zero st_reparse_tag, or FILE_ATTRIBUTE_REPARSE_POINT without an explicit cloud tag; returning False on explicit cloud reparse tag without S_ISLNK or on plain non-reparse stat
module: src/folio/fs_safe.py
examples: (T-802) `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x0410, st_reparse_tag=0x9000601A)` -> `False`; `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x0400)` -> `True`; `SimpleNamespace(st_mode=0o120777, st_file_attributes=0x0400, st_reparse_tag=0x9000601A)` -> `True`

is_unhydrated_cloud_stat
req: R-CLD-003
in: object st
out: bool
func: returns True only for non-None, non-link, non-directory stat metadata carrying FILE_ATTRIBUTE_OFFLINE, FILE_ATTRIBUTE_RECALL_ON_OPEN, or FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
module: src/folio/fs_safe.py
examples: (T-803) `SimpleNamespace(st_mode=0o100644, st_file_attributes=0x00400400, st_reparse_tag=0x9000601A)` -> `True`; `SimpleNamespace(st_mode=0o040755, st_file_attributes=0x00400410, st_reparse_tag=0x9000601A)` -> `False`

is_safe_traversable_dir_stat
req: R-CLD-004
in: object st
out: bool
func: returns True only when st is non-None with non-bool int S_ISDIR(st_mode) and is_link_reparse_stat(st) is False
module: src/folio/fs_safe.py
examples: (T-804) cloud dir stat -> `True`; junction or untagged 0x0400 dir stat -> `False`; regular file stat -> `False`

_strip_local_extended_prefix
req: R-CLD-005
in: str native
out: str?
func: strips Windows `\\?\` prefix only for local drive-letter paths (`\\?\C:\...`) and returns None for `\\?\UNC\...`, `\\.\...`, POSIX paths, or short malformed strings
module: src/folio/fs_safe.py
examples: (T-805) `_strip_local_extended_prefix("\\\\?\\C:\\Users\\a\\SP")` -> `"C:\\Users\\a\\SP"`; `_strip_local_extended_prefix("\\\\?\\UNC\\srv\\sh")` -> `None`

safe_is_dir
req: R-CLD-005
in: str|Path path
out: bool
func: checks directory existence via to_native_path and retries once with _strip_local_extended_prefix(native) when the extended-length local drive check returns False or raises a non-permission OSError
module: src/folio/fs_safe.py
examples: (T-806) `Path("\\\\?\\C:\\SP").is_dir()` returns False while `Path("C:\\SP").is_dir()` returns True -> `True`

safe_exists
req: R-CLD-005
in: str|Path path
out: bool
func: checks path existence via to_native_path and retries once with _strip_local_extended_prefix(native) when the extended-length local drive check returns False or raises a non-permission OSError
module: src/folio/fs_safe.py
examples: (T-807) `Path("\\\\?\\C:\\SP\\f.txt").exists()` returns False while `Path("C:\\SP\\f.txt").exists()` returns True -> `True`

safe_stat
req: R-CLD-005
in: str|Path path; bool follow_symlinks
out: os.stat_result?
func: queries lstat or stat via to_native_path and retries once with _strip_local_extended_prefix(native) on non-permission OSError while preserving None on PermissionError
module: src/folio/fs_safe.py
examples: (T-808) `os.lstat("\\\\?\\C:\\SP")` raises OSError(EINVAL) while `os.lstat("C:\\SP")` returns stat -> returns stat; `PermissionError` -> `None` without retry

probe_dir_access
req: R-CLD-005
in: str|Path path; Callable? scandir_fn
out: AccessState
func: probes directory readability via to_native_path and retries once with _strip_local_extended_prefix(native) when scandir fails with non-permission OSError, never retrying denied errors or altering UNC paths
module: src/folio/fs_safe.py
examples: (T-809) `scandir("\\\\?\\C:\\SP")` raises OSError(87) and `scandir("C:\\SP")` succeeds -> `"ok"`; `PermissionError` -> `"denied"` with 1 call

MetadataScanner._read_directory
req: R-CLD-006, R-CLD-007
in: str path; int discovered; int scanned; int issues
out: tuple[DirectoryMetadata,list[str]]
func: opens directory via native_path with one-shot unprefixed local drive fallback on non-permission OSError, checks symlink and junction before stat, classifies cloud reparse dirs via is_link_reparse_stat as normal traversable folders, preserves confirmed non-link dirs on non-permission per-entry stat OSError, and keeps symlinks, junctions, and untagged reparse points as non-traversed links
module: src/folio/scanner.py
examples: (T-810) child dir with `st_file_attributes=0x0410, st_reparse_tag=0x9000601A` -> `is_dir=True, is_link=False` and queued in `child_dirs`; child dir with `st_file_attributes=0x0400` and no tag -> `is_dir=False, is_link=True`

_is_reparse_point
req: R-CLD-008
in: object st
out: bool
func: delegates reparse-point link classification for directory watch root and child entries to fs_safe.is_link_reparse_stat so cloud-synced folders are watchable while symlinks, junctions, and untagged reparse points stay blocked
module: src/folio/fs_watch.py
examples: (T-811) cloud-tagged dir stat -> `False` (watchable root and child kind `"d"`); untagged 0x0400 dir stat -> `True` (empty snapshot and child kind `"l"`)

_is_reparse_point
req: R-CLD-009
in: object st
out: bool
func: delegates reparse-point link classification for folder and file comparison engines to fs_safe.is_link_reparse_stat so cloud-synced directories and files compare normally while symlinks, junctions, and untagged reparse points remain recorded as links
module: src/folio/compare_folder.py
examples: (T-812) cloud-tagged dir and file stat -> `False` (descended and compared); junction tag 0xA0000003 or untagged 0x0400 -> `True` (recorded as `"link"`)
