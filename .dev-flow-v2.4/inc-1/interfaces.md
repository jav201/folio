# Shared Interfaces, folio v2.4, increment 1

Pinned before E2 graph design. Consumed by `inc-1` (`scanner.py`, `fs_watch.py`, `compare_folder.py`) and `inc-2` (`app.py`, `preview.py`, `fileops.py`, `widgets.py`).

## Constants in `src/folio/fs_safe.py`

```python
FILE_ATTRIBUTE_REPARSE_POINT: int = 0x00000400
FILE_ATTRIBUTE_OFFLINE: int = 0x00001000
FILE_ATTRIBUTE_RECALL_ON_OPEN: int = 0x00040000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS: int = 0x00400000

IO_REPARSE_TAG_MOUNT_POINT: int = 0xA0000003
IO_REPARSE_TAG_SYMLINK: int = 0xA000000C
IO_REPARSE_TAG_ONEDRIVE: int = 0x80000021
IO_REPARSE_TAG_CLOUD_BASE: int = 0x9000001A
IO_REPARSE_TAG_CLOUD_MASK: int = 0x0000F000
```

## Functions in `src/folio/fs_safe.py`

```python
def is_cloud_reparse_tag(tag: object) -> bool: ...
def is_link_reparse_stat(st: object) -> bool: ...
def is_unhydrated_cloud_stat(st: object) -> bool: ...
def is_safe_traversable_dir_stat(st: object) -> bool: ...
def _strip_local_extended_prefix(native: str) -> str | None: ...
```

### Contract invariants

1. `is_cloud_reparse_tag(tag)`:
   - Returns `True` iff `isinstance(tag, int) and not isinstance(tag, bool)` and `0 < tag <= 0xFFFFFFFF` and (`tag == IO_REPARSE_TAG_ONEDRIVE` or `(tag & ~IO_REPARSE_TAG_CLOUD_MASK) == IO_REPARSE_TAG_CLOUD_BASE`).
   - Returns `False` for `0`, booleans, non-ints, negative values, `> 0xFFFFFFFF`, `IO_REPARSE_TAG_SYMLINK`, `IO_REPARSE_TAG_MOUNT_POINT`, `0x8000001B` (AppExecLink), and all other tags.
2. `is_link_reparse_stat(st)`:
   - Returns `False` if `st is None`.
   - Returns `True` if `st_mode` is a valid non-bool int and `stat.S_ISLNK(st_mode)` is True (symlink mode always wins even if a cloud tag is also attached).
   - Inspects `raw_tag = getattr(st, "st_reparse_tag", 0)`:
     - If `raw_tag is not None and raw_tag != 0`:
       - If `isinstance(raw_tag, int) and not isinstance(raw_tag, bool)`: returns `False` iff `is_cloud_reparse_tag(raw_tag)`, else `True`.
       - Otherwise (malformed tag such as `True` or string): returns `True` (fail closed).
   - Inspects `raw_attrs = getattr(st, "st_file_attributes", 0)`:
     - If `raw_attrs is not None and raw_attrs != 0`:
       - If `isinstance(raw_attrs, int) and not isinstance(raw_attrs, bool)`: returns `bool(raw_attrs & FILE_ATTRIBUTE_REPARSE_POINT)`.
       - Otherwise (malformed attr): returns `True` (fail closed).
   - Returns `False`.
3. `is_unhydrated_cloud_stat(st)`:
   - Returns `False` if `st is None`.
   - Returns `False` if `is_link_reparse_stat(st)` is True.
   - Returns `False` if `st_mode` is a valid non-bool int and `stat.S_ISDIR(st_mode)` is True.
   - Reads `raw_attrs = getattr(st, "st_file_attributes", 0)`.
   - Returns `True` iff `isinstance(raw_attrs, int) and not isinstance(raw_attrs, bool)` and `bool(raw_attrs & (FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS))`.
4. `is_safe_traversable_dir_stat(st)`:
   - Returns `False` if `st is None`.
   - Reads `mode = getattr(st, "st_mode", 0)`.
   - Returns `isinstance(mode, int) and not isinstance(mode, bool) and stat.S_ISDIR(mode) and not is_link_reparse_stat(st)`.
5. `_strip_local_extended_prefix(native)`:
   - Returns `plain = native[4:]` iff `native.startswith("\\\\?\\")` and `not native.lower().startswith("\\\\?\\unc\\")` and `len(plain) >= 3` and `plain[0].isascii() and plain[0].isalpha() and plain[1] == ":"`, else `None`.
   - Never alters UNC paths (`\\?\UNC\...`), device paths (`\\.\...`), or POSIX paths.
   - Callers (`safe_is_dir`, `safe_exists`, `safe_stat`, `probe_dir_access`, `scanner._read_directory`) NEVER retry on `PermissionError` (or access-denied errno/winerror).
