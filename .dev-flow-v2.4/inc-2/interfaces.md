# Shared Interfaces, folio v2.4, increment 2

Consumes `fs_safe` contracts from `inc-1` (`is_link_reparse_stat`, `is_unhydrated_cloud_stat`, `is_safe_traversable_dir_stat`, `strip_local_extended_prefix`, `is_denied_error`, `safe_stat`, `is_valid_path_input`).

## `src/folio/preview.py`

- `FilePreview.kind`: adds `"cloud"` alongside `"text" | "binary" | "empty" | "link" | "encrypted" | "error"`.
- `CLOUD_ONLY_PREVIEW_NOTE = "Cloud-only file (OneDrive/SharePoint) · press e to open"`.
- `read_file_preview(path, ...)`:
  1. Returns `kind="link"` immediately if `is_link` is True.
  2. Rejects invalid path input via `is_valid_path_input` (`kind="error"`).
  3. Queries `lstat` on `native_path(raw_path)` with one-shot `strip_local_extended_prefix` retry on non-denied `OSError`; uses `is_denied_error` for `"Access denied: ..."` vs `"Unavailable: ..."`.
  4. Checks `is_link_reparse_stat(st)` (returns `kind="link"`).
  5. Checks `is_unhydrated_cloud_stat(st)` BEFORE any `open()` call -> returns `FilePreview(kind="cloud", encoding="Cloud", note=CLOUD_ONLY_PREVIEW_NOTE)` with zero file opens.
  6. Opens hydrated regular files via `open_target` with one-shot `strip_local_extended_prefix` retry on non-denied `OSError` (only if `open_target == native`).

## `src/folio/widgets.py`

- `DossierInspector._append_preview_body`: handles `preview.kind == "cloud"` cleanly using `pal["source"]` (non-alert informational tone, never `pal["alert"]`).

## `src/folio/fileops.py`

- `_is_safe_zip_member`: replaces `stat.S_ISLNK(cur_st.st_mode) or bool(getattr(cur_st, "st_reparse_tag", 0))` with `is_link_reparse_stat(cur_st)`.

## `src/folio/app.py`

- Constants:
  - `MAX_EXPANDED_ROOTS: int = 64`
  - `MAX_EXPANDED_PER_ROOT: int = 512`
- Pure helper:
  - `_is_descendant_path_key(candidate_key: str, root_key: str) -> bool`: returns `True` iff both keys are valid non-empty non-NUL strings and `os.path.commonpath((root_key, candidate_key)) == root_key` (catching `ValueError`/`OSError` -> `False`).
- `FolioApp` attributes & methods:
  - `self._expanded_by_root: dict[str, set[str]]` (LRU-ordered, capped at `MAX_EXPANDED_ROOTS`, each set capped at `MAX_EXPANDED_PER_ROOT` sorted keys keeping the root key).
  - `_save_expanded_state(self) -> None`
  - `_restore_expanded_state(self, target_root_key: str, prev_root_key: str | None, prev_expanded: set[str]) -> set[str]`
  - `_prune_expanded_for_current_root(self) -> None`
- Cloud-safe helpers in `src/folio/app.py`:
  - `_probe_local_regular_file`: uses `safe_stat` (with guarded extended-length fallback) and checks `is_link_reparse_stat(st)` -> `"link"`. Also prevents plugin Dossier auto-hydration on unhydrated cloud placeholders (`_get_plugin_dossier_for_file` / Explorer preview worker skip plugin render if `is_unhydrated_cloud_stat` is True).
  - `_classify_compare_target`: uses `is_link_reparse_stat(st)` instead of raw `0x0400` bitmask.
  - `FolioApp._fast_scan_single_dir`: uses one-shot `strip_local_extended_prefix` open fallback, `is_denied_error`, `is_link_reparse_stat`, `is_safe_traversable_dir_stat`, one-shot `safe_stat` entry retry, and fail-closed on unrecovered stat.
