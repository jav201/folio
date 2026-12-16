# Shared Interfaces, folio v2.4, increment 1

Pinned before E2 graph design and hardened after E3 design & security review (F-1..F-6).
Consumed by `inc-1` (`scanner.py`, `fs_watch.py`, `compare_folder.py`) and `inc-2` (`app.py`, `preview.py`, `fileops.py`, `widgets.py`).

## Constants in `src/folio/fs_safe.py`

```python
FILE_ATTRIBUTE_DIRECTORY: int = 0x00000010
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
def is_denied_error(exc: BaseException) -> bool: ...
def is_cloud_reparse_tag(tag: object) -> bool: ...
def is_link_reparse_stat(st: object) -> bool: ...
def is_unhydrated_cloud_stat(st: object) -> bool: ...
def is_safe_traversable_dir_stat(st: object) -> bool: ...
def strip_local_extended_prefix(native: str) -> str | None: ...
```

### Contract invariants (E3-hardened)

1. `is_denied_error(exc)`:
   - Returns `_classify_access_error(exc) == "denied"` (True for `PermissionError`, `errno` in `{EACCES, EPERM}`, or `winerror` in `{5, 65, 1314, 1326}`).
2. `is_cloud_reparse_tag(tag)`:
   - Returns `True` iff `isinstance(tag, int) and not isinstance(tag, bool)` and `0 < tag <= 0xFFFFFFFF` and (`tag == IO_REPARSE_TAG_ONEDRIVE` or `(tag & ~IO_REPARSE_TAG_CLOUD_MASK) == IO_REPARSE_TAG_CLOUD_BASE`).
   - Returns `False` for `0`, booleans, non-ints, negative values, `> 0xFFFFFFFF`, `IO_REPARSE_TAG_SYMLINK`, `IO_REPARSE_TAG_MOUNT_POINT`, `0x8000001B` (AppExecLink), and all other tags.
3. `is_link_reparse_stat(st)`:
   - Returns `False` if `st is None`.
   - Validates `st_mode` when present and not `None`: must be non-bool `int` in `0 <= mode <= 0xFFFFFFFF`; if malformed, returns `True` (fail closed without raising `OverflowError`). If `stat.S_ISLNK(mode)` is `True`, returns `True` (symlink mode always wins even if a cloud tag is present).
   - Validates `st_reparse_tag` when present and not `None` **before** any `!= 0` check: must be non-bool `int` in `0 <= tag <= 0xFFFFFFFF`; if malformed (e.g., `False`, `True`, `0.0`, negative, `> 0xFFFFFFFF`, string), returns `True` (fail closed).
   - Validates `st_file_attributes` when present and not `None` **before** any `!= 0` check or early cloud-tag return: must be non-bool `int` in `0 <= attrs <= 0xFFFFFFFF`; if malformed (e.g., `False`, `0.0`, `-0x0401`, `"corrupt"`), returns `True` (fail closed).
   - After all three fields validate cleanly:
     - If `tag != 0`: returns `False` iff `is_cloud_reparse_tag(tag)`, else `True`.
     - Otherwise (`tag == 0`): returns `bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)`.
4. `is_unhydrated_cloud_stat(st)`:
   - Returns `False` if `st is None` or `is_link_reparse_stat(st)` is `True`.
   - Reads `st_mode`: if present and not `None`, requires non-bool `int` in `0 <= mode <= 0xFFFFFFFF` (else `False`), and returns `False` if `stat.S_ISDIR(mode)`.
   - Reads `st_file_attributes`: requires non-bool `int` in `0 <= attrs <= 0xFFFFFFFF` (else `False`).
   - Returns `False` if `attrs & FILE_ATTRIBUTE_DIRECTORY` is set.
   - Returns `bool(attrs & (FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS))`.
5. `is_safe_traversable_dir_stat(st)`:
   - Returns `False` if `st is None`.
   - Reads `mode = getattr(st, "st_mode", None)`.
   - Requires `isinstance(mode, int) and not isinstance(mode, bool) and 0 <= mode <= 0xFFFFFFFF`.
   - Returns `stat.S_ISDIR(mode) and not is_link_reparse_stat(st)`.
6. `strip_local_extended_prefix(native)`:
   - Returns `plain = native[4:]` ONLY when ALL hold (else returns `None`):
     - `isinstance(native, str)` and `native.startswith("\\\\?\\")` and `not native.lower().startswith("\\\\?\\unc\\")`
     - `len(plain) >= 3 and plain[0].isascii() and plain[0].isalpha() and plain[1] == ":" and plain[2] == "\\"`
     - `"/" not in plain` and `"\x00" not in plain`
     - Let `rest = plain[3:]`:
       - If `rest == ""`: allowed (drive root `C:\`).
       - Otherwise: `"\\\\" not in rest` (no empty segments), and for every segment `seg` in `rest.rstrip("\\").split("\\")`:
         - `seg` is non-empty and `seg not in {".", ".."}`
         - `not seg.endswith((" ", "."))`
         - Base stem `seg.split(":", 1)[0].split(".", 1)[0].rstrip(" ").upper()` is NOT in `{"CON", "PRN", "AUX", "NUL", "COM1".."COM9", "LPT1".."LPT9"}`.
   - Callers (`safe_is_dir`, `safe_exists`, `safe_stat`, `probe_dir_access`, `scanner._open_scandir`, `fs_watch.capture_dir_snapshot`, `compare_folder`) retry at most once using `strip_local_extended_prefix(native)` ONLY on non-denied `OSError` (or `False` return in `safe_is_dir`/`safe_exists`), NEVER on `is_denied_error(exc)`, `RuntimeError`, or `ValueError`, and always close handles per attempt.
