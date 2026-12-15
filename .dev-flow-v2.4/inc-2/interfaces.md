# Shared Interfaces, folio v2.4, increment 2

Pinned before E2 and hardened after E3 design & security review (F-1..F-8).
Consumes `fs_safe` contracts from `inc-1` (`is_link_reparse_stat`, `is_unhydrated_cloud_stat`, `is_safe_traversable_dir_stat`, `strip_local_extended_prefix`, `is_denied_error`, `safe_stat`, `is_valid_path_input`).

## `src/folio/preview.py`

- `FilePreview.kind`: adds `"cloud"` alongside `"text" | "binary" | "empty" | "link" | "encrypted" | "error"`.
- `CLOUD_ONLY_PREVIEW_NOTE = "Cloud-only file (OneDrive/SharePoint) · press e to open"`.
- `_read_zip_preview(source, archive_size, *, max_lines, max_line_len)`: accepts an already-open seekable binary file object (or path string for backward compatibility) and opens `zipfile.ZipFile(source, "r")` without reopening by path when a file handle is passed.
- `read_file_preview(path, ...)`:
  1. Returns `kind="link"` immediately if `is_link` is True.
  2. Rejects invalid path input via `is_valid_path_input` (`kind="error"`).
  3. Queries `lstat` on `native_path(raw_path)` with one-shot `strip_local_extended_prefix` retry on non-denied `OSError`; uses `is_denied_error(exc)` for `"Access denied: ..."` vs `"Unavailable: ..."`.
  4. Checks `is_link_reparse_stat(st)` (returns `kind="link"`) — removes unguarded `os.path.islink(raw_path)`.
  5. Checks `is_unhydrated_cloud_stat(st)` **BEFORE** `size == 0` -> returns `FilePreview(kind="cloud", encoding="Cloud", note=CLOUD_ONLY_PREVIEW_NOTE)` with zero `open()` calls.
  6. Checks `size == 0` -> `kind="empty"`.
  7. Opens hydrated regular file via `open_target` with one-shot `strip_local_extended_prefix` retry on non-denied `OSError` (only if `open_target == native`), using `is_denied_error(exc)` on errors.
  8. Inside the same `with open(...) as fh:` block, when `.zip` magic (`PK\x03\x04` or `PK\x05\x06`) matches, `fh.seek(0)` and call `_read_zip_preview(fh, size, ...)` (zero second path open, inherits guarded fallback, no TOCTOU).

## `src/folio/widgets.py`

- `DossierInspector._append_preview_body`: handles `preview.kind == "cloud"` cleanly using `pal["source"]` (non-alert informational tone, never `pal["alert"]`), keeping `error`/`encrypted` on `pal["alert"]`.

## `src/folio/fileops.py`

- `_is_safe_zip_member`: replaces `stat.S_ISLNK(cur_st.st_mode) or bool(getattr(cur_st, "st_reparse_tag", 0))` with `is_link_reparse_stat(cur_st)`.
- `plan_transfer` and `plan_zip`:
  - Replace destination `stat.S_ISLNK(dest_lstat.st_mode)` checks with `is_link_reparse_stat(dest_lstat)` (permits SharePoint cloud dirs, blocks symlinks, NTFS junctions, untagged `0x0400`).
  - Block non-symlink link-reparse sources (`is_link_reparse_stat(src_lstat) and not stat.S_ISLNK(src_lstat.st_mode)`) in pre-flight so `execute_transfer` / `execute_zip` never traverse into an NTFS junction target.
- `plan_extract` and `execute_extract`:
  - Replace destination `stat.S_ISLNK(dest_lstat.st_mode)` check with `is_link_reparse_stat(dest_lstat)`.
  - Apply guarded one-shot `strip_local_extended_prefix` fallback on non-denied `OSError` when querying `dest_lstat` (preserving `FileNotFoundError -> will_create` and `is_denied_error -> no retry`) and when opening `zipfile.ZipFile` for the archive.

## `src/folio/app.py`

- Constants:
  - `MAX_EXPANDED_ROOTS: int = 64`
  - `MAX_EXPANDED_PER_ROOT: int = 512`
- Pure helpers:
  - `_is_descendant_path_key(candidate_key: str, root_key: str) -> bool`:
    - Validates `isinstance(x, str) and is_valid_path_input(x)` for both inputs.
    - Detects Windows-style paths (when `os.name == "nt"` or either input has drive letter `X:` or leading `\\`), normalizing via `ntpath` (casefolded/normcase + normpath, normalizing bare UNC share roots `\\server\share` -> `\\server\share\` when `splitdrive` tail is empty) or POSIX `os.path.normcase(os.path.normpath(...))` (never calling `os.path.abspath` so cross-drive mock tests work deterministically on Linux and Windows).
    - Compares `commonpath((r, c)) == r`, catching `(ValueError, OSError)` -> `False`.
  - `_probe_local_regular_file(path, *, is_dir=False, is_link=False) -> Literal["ok", "empty", "dir", "link", "remote", "nonregular", "cloud"]`:
    - Uses `safe_stat(path, follow_symlinks=False)` (inheriting guarded extended-length fallback, never stating remote paths).
    - Checks `is_link_reparse_stat(st)` -> `"link"`, validates non-bool uint32 `st_mode` -> `"nonregular"`, checks `S_ISDIR` -> `"dir"`, checks `not S_ISREG` -> `"nonregular"`, checks `is_unhydrated_cloud_stat(st)` -> `"cloud"`, else `"ok"`.
  - `_classify_compare_target(path) -> str | None`: uses `safe_stat` + `is_link_reparse_stat(st)` instead of raw `0x0400`.
- `FolioApp` attributes & methods:
  - `self._expanded_by_root: dict[str, set[str]]` (LRU-ordered, capped at `MAX_EXPANDED_ROOTS`, each set capped at `MAX_EXPANDED_PER_ROOT` reserving 1 slot for `root_key`: `{root_key} | set(sorted(k for k in valid if k != root_key)[:MAX_EXPANDED_PER_ROOT - 1])`).
  - `_save_expanded_state(self) -> None`: filters keys via `_is_descendant_path_key(k, root_key)`, applies reserved-root 512 cap, refreshes LRU order, evicts oldest past 64 roots.
  - `_restore_expanded_state(self, target_root_key: str, prev_root_key: str | None, prev_expanded: set[str]) -> set[str]`:
    - Refreshes LRU recency for `target_root_key` if cached.
    - Computes `departing_child = bool(prev_root_key and prev_root_key != target_root_key and _is_descendant_path_key(prev_root_key, target_root_key))`.
    - Starts from cached keys for `target_root_key`; if `departing_child`, excludes stale cached keys inside `prev_root_key`'s subtree (`_is_descendant_path_key(k, prev_root_key)`) so explicit child collapses override stale parent cache while sibling subtrees stay restored.
    - Merges boundary-safe descendants from `prev_expanded` (`_is_descendant_path_key(k, target_root_key)`).
    - Applies reserved-root 512-key cap (`target_root_key` always present).
  - `_prune_expanded_for_current_root(self) -> None`: prunes non-folder/vanished keys keeping `self.root.uid` and syncs `_expanded_by_root`; skipped if `self.root` is None or `self.root.state in {"denied", "offline"}` or `bool(self.root.issue)`.
  - `_scan_single_dir_metadata(self, path: str)`: uses `is_safe_traversable_dir_stat(target_st)` (replacing raw `0x0400`), guarded one-shot `strip_local_extended_prefix` scandir open fallback, `is_denied_error`, `is_link_reparse_stat`, one-shot `safe_stat` entry retry, fail-closed on unrecovered stat, safe `getattr(meta, "st_size", None)`.
  - `action_plugin_inspect(self)`: handles `status == "cloud"` with a calm informational log and fails closed on any `status != "ok"` (0 plugin calls).
  - `_preview_for_path` & `_spawn_explorer_preview_worker`: skip storing `preview.kind == "cloud"` in `_preview_cache`.
  - `load_folder`: saves departing expanded state and restores via `_restore_expanded_state`.
  - `on_scan_message`: on `ScanFinished`, finalizes and prunes (if accessible & not cancelled), expands valid in-root ancestors of `_pending_workbench_select_path` with a `seen` cycle guard BEFORE `tree.rebuild(preserve=True)`, then selects `want_key` via `_safe_norm_key` and clears `_pending_workbench_select_path`.
  - `action_toggle_explorer`: saves Workbench expanded state via `_save_expanded_state()` when entering Explorer.
