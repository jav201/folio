# folio v2.4 inc-2 graph

## Nodes

_read_zip_preview
req: R-EXP-001
in: str|BinaryIO source; int archive_size; int max_lines; int max_line_len
out: FilePreview
func: reads ZIP archive manifest preview directly from an already-opened seekable file handle (or path fallback) without reopening the path on disk, inheriting extended-length fallback and eliminating TOCTOU
module: src/folio/preview.py
examples: (T-819) already-open BinaryIO ZIP handle -> `FilePreview(kind="text", encoding="ZIP", ...)` with 0 extra path opens

read_file_preview
req: R-EXP-001
in: str|Path path; bool is_link; int max_head_lines; int max_tail_lines; int hex_bytes; int hex_width; int max_strings; int max_zip_lines; int max_line_len
out: FilePreview
func: rejects links and invalid paths cleanly, queries lstat via native_path with guarded one-shot strip_local_extended_prefix fallback on non-denied OSError (classifying denied winerrors via is_denied_error without retry), checks is_link_reparse_stat (no raw os.path.islink), checks is_unhydrated_cloud_stat before size == 0 to return non-hydrating FilePreview(kind="cloud", encoding="Cloud", note=CLOUD_ONLY_PREVIEW_NOTE) with zero open() calls, opens hydrated files with one-shot fallback, and passes the open handle directly to _read_zip_preview for ZIP files
module: src/folio/preview.py
examples: (T-820) 0-byte or non-empty unhydrated cloud file (`FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS`) -> `FilePreview(kind="cloud", encoding="Cloud", note="Cloud-only file (OneDrive/SharePoint) · press e to open")` with 0 open calls; hydrated cloud text or ZIP file -> `kind="text"` with 1 open call

DossierInspector._append_preview_body
req: R-EXP-002
in: Text out; FilePreview? preview; int w; dict[str,str] pal; bool big
out: None
func: renders FilePreview(kind="cloud") using calm non-alert informational palette styling (pal["source"]) while preserving alert styling for error and encrypted previews
module: src/folio/widgets.py
examples: (T-821) `FilePreview(kind="cloud", encoding="Cloud", note="Cloud-only file (OneDrive/SharePoint) · press e to open")` -> rendered with `pal["source"]` style and not `pal["alert"]`

_is_safe_zip_member
req: R-EXP-003
in: Path dest_resolved; str member_name; bool is_dir
out: tuple[bool,Path]
func: validates zip member containment allowing existing segments carrying Microsoft cloud reparse tags via fs_safe.is_link_reparse_stat while still rejecting symlinks, NTFS junctions, untagged reparse points, malformed stat entries, and path traversal
module: src/folio/fileops.py
examples: (T-822) existing subdir with `st_reparse_tag=0x9000601A` -> `(True, candidate)`; existing subdir with `st_reparse_tag=0xA0000003` or untagged `0x0400` -> `(False, dest_resolved)`

plan_transfer
req: R-EXP-003
in: str verb; Sequence[str] sources; str destination_dir; str policy
out: OperationPlan
func: validates copy or move destinations via is_link_reparse_stat (allowing cloud-tagged folders and refusing symlinks, NTFS junctions, and untagged reparse points) and blocks non-symlink link-reparse sources (NTFS junctions and untagged reparse points) in pre-flight so execute_transfer never traverses junction targets
module: src/folio/fileops.py
examples: (T-822a) cloud-tagged destination and source -> planned without block; NTFS junction destination or source -> blocked in pre-flight

plan_zip
req: R-EXP-003
in: Sequence[str] sources; str destination_dir; str archive_name; str policy
out: ZipPlan
func: validates zip output destinations via is_link_reparse_stat and blocks non-symlink link-reparse sources (NTFS junctions and untagged reparse points) so execute_zip never traverses junction targets while allowing Microsoft cloud folders
module: src/folio/fileops.py
examples: (T-822b) cloud-tagged destination and source -> planned; NTFS junction destination or source -> blocked in pre-flight

plan_extract
req: R-EXP-003
in: str archive_path; str destination_dir; str policy
out: ExtractPlan
func: validates extraction destination via is_link_reparse_stat (permitting cloud folders and refusing junctions/symlinks/untagged reparse points) with guarded one-shot strip_local_extended_prefix fallback on non-denied OSError for destination lstat and archive open
module: src/folio/fileops.py
examples: (T-822c) cloud-tagged destination with extended-prefix lstat fallback -> valid ExtractPlan; NTFS junction destination -> destination_error set

execute_extract
req: R-EXP-003
in: ExtractPlan plan; Callable? progress; Event? cancel
out: ExtractOutcome
func: opens archive with guarded one-shot strip_local_extended_prefix fallback on non-denied OSError and extracts only members passing cloud-safe _is_safe_zip_member validation
module: src/folio/fileops.py
examples: (T-822d) archive extracted into cloud-tagged destination after extended-prefix open fallback -> ok count matches safe members

_probe_local_regular_file
req: R-EXP-004
in: str path; bool is_dir; bool is_link
out: Literal["ok","empty","dir","link","remote","nonregular","cloud"]
func: probes local regular file target via safe_stat (with guarded extended-length fallback) returning "link" on is_link_reparse_stat, "nonregular" on invalid mode or non-regular file, "cloud" on is_unhydrated_cloud_stat (blocking auto-hydration across all 6 plugin call sites), and "ok" for hydrated local or cloud-tagged regular files without stating remote paths
module: src/folio/app.py
examples: (T-823) hydrated cloud file (`0x9000601A`, S_IFREG) -> `"ok"`; unhydrated cloud file (`FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS`) -> `"cloud"`; junction or untagged 0x0400 file -> `"link"`

_classify_compare_target
req: R-EXP-004
in: object path
out: str?
func: classifies live compare target via safe_stat and fs_safe.is_link_reparse_stat returning "folder" or "file" for Microsoft cloud reparse entries and None for symlinks, NTFS junctions, and untagged reparse points
module: src/folio/app.py
examples: (T-824) cloud-tagged dir (`0x9000601A`) -> `"folder"`; cloud-tagged file -> `"file"`; untagged 0x0400 dir -> `None`

FolioApp._scan_single_dir_metadata
req: R-EXP-004
in: str path
out: DirectoryMetadata?
func: refreshes a single directory checking target_st with is_safe_traversable_dir_stat, opening scandir with guarded one-shot strip_local_extended_prefix fallback, using is_denied_error, is_link_reparse_stat, and is_safe_traversable_dir_stat on entries with one-shot safe_stat recovery and fail-closed refusal on unrecovered stat errors
module: src/folio/app.py
examples: (T-825) cloud-tagged target and child dir (`0x9000601A`) -> emitted `is_dir=True, is_link=False`; untagged 0x0400 subdir -> `is_dir=False, is_link=True`; unrecovered stat error -> `is_dir=False` with issue counted

FolioApp.action_plugin_inspect
req: R-EXP-004
in: str? plugin_id; bool from_palette
out: None
func: handles _probe_local_regular_file status == "cloud" with a calm informational notice and zero plugin calls, and fails closed on any status != "ok" without invoking plugin screen openers
module: src/folio/app.py
examples: (T-825a) unhydrated cloud `.s19` file -> logs calm cloud-only notice, 0 plugin calls, no screen pushed

FolioApp._preview_for_path
req: R-EXP-001
in: str path; bool is_link; float? modified; int? size; bool tall; int hex_w
out: FilePreview
func: returns FilePreview via read_file_preview and skips storing preview.kind == "cloud" in _preview_cache so newly hydrated files refresh immediately on subsequent hover
module: src/folio/app.py
examples: (T-825b) cloud placeholder preview -> returned without inserting into `_preview_cache`; text preview -> cached normally

FolioApp._spawn_explorer_preview_worker
req: R-EXP-001
in: str path; bool is_link; float? modified; int? size; int width; int hex_w
out: None
func: runs Explorer background preview without storing preview.kind == "cloud" in _preview_cache and skips plugin Dossier calls when _probe_local_regular_file returns "cloud"
module: src/folio/app.py
examples: (T-825c) Explorer hover on unhydrated cloud `.s19` -> returns cloud preview with 0 plugin calls and 0 `_preview_cache` writes

_is_descendant_path_key
req: R-EXP-006, R-EXP-009
in: str candidate_key; str root_key
out: bool
func: validates non-empty non-whitespace non-NUL strings, normalizes separators, casing, trailing slashes, and bare Windows UNC share roots without abspath, and checks boundary-safe commonpath containment returning False on sibling prefix lookalikes or cross-drive ValueError
module: src/folio/app.py
examples: (T-826) `_is_descendant_path_key("/a/b/c", "/a/b/")` -> `True`; `_is_descendant_path_key("/a/b2", "/a/b")` -> `False`; `_is_descendant_path_key("C:\\Proj\\Sub", "c:\\proj")` -> `True`; `_is_descendant_path_key("D:\\x", "C:\\y")` -> `False`; `_is_descendant_path_key("   ", "   ")` -> `False`; `_is_descendant_path_key("\\\\srv\\sh\\sub", "\\\\srv\\sh")` -> `True`

FolioApp._save_expanded_state
req: R-EXP-005, R-EXP-007
in: None
out: None
func: snapshots only valid descendant keys of self.expanded for active self.root.uid into LRU-bounded self._expanded_by_root (max 64 roots, max 512 deterministic keys reserving 1 slot for self.root.uid)
module: src/folio/app.py
examples: (T-827) root A with 600 keys -> `_expanded_by_root[A]` holds exactly 512 keys including A and evicts oldest root past 64

FolioApp._restore_expanded_state
req: R-EXP-005, R-EXP-006, R-EXP-009
in: str target_root_key; str? prev_root_key; set[str] prev_expanded
out: set[str]
func: refreshes LRU recency for target_root_key, starts from cached keys excluding prev_root_key's subtree only when departing a strict descendant child (prev_root_key != target_root_key and _is_descendant_path_key(prev_root_key, target_root_key)), merges boundary-safe descendants from prev_expanded, and applies the reserved-root 512-key cap
module: src/folio/app.py
examples: (T-828) return A->B->A restores `{A, A/sub1}`; step down A->A/sub1 preserves A/sub1's own cached `{A/sub1/deep1}` AND merges A's expanded descendants; collapse A/sub1/deep1 in child then step up to A keeps deep1 collapsed while restoring sibling A/sub2

FolioApp._prune_expanded_for_current_root
req: R-EXP-008
in: None
out: None
func: prunes keys from self.expanded that are no longer existing folder nodes in self.nodes_by_key (always retaining self.root.uid) and syncs self._expanded_by_root; skips pruning when self.root is None, denied, offline, or has an active issue
module: src/folio/app.py
examples: (T-829) deleted folder key removed on clean ScanFinished while offline root preserves saved cache untouched

FolioApp.load_folder
req: R-EXP-005, R-EXP-006, R-EXP-007
in: str? path
out: None
func: captures departing root uid and expanded copy, saves departing root via _save_expanded_state before replacing self.root, and restores target root expanded set via _restore_expanded_state instead of resetting to `{key}`
module: src/folio/app.py
examples: (T-830) expand A/sub, `load_folder(B)`, `load_folder(A)` -> `A/sub` remains in `self.expanded` and visible in tree

FolioApp.on_scan_message
req: R-EXP-007, R-EXP-008
in: ScanMessage message
out: None
func: preserves self.expanded across mid-scan DirectoryMetadata updates; on ScanFinished finalizes and prunes via _prune_expanded_for_current_root only when not cancelled and root is healthy, expands existing in-root ancestor folder keys of valid _pending_workbench_select_path with cycle protection BEFORE calling tree.rebuild(preserve=True), selects want_key via _safe_norm_key, and clears _pending_workbench_select_path
module: src/folio/app.py
examples: (T-831) pending select inside collapsed subdir expands in-root ancestors before rebuild and moves tree.cursor to that row; NUL or out-of-root pending select ignored; cancelled ScanFinished never prunes

FolioApp.action_toggle_explorer
req: R-EXP-007
in: None
out: None
func: saves current Workbench expanded state via _save_expanded_state when entering Explorer and preserves expanded state across Workbench -> Explorer -> Workbench toggles
module: src/folio/app.py
examples: (T-832) expand A/sub in Workbench, toggle Explorer (`f`), toggle Workbench (`f`) -> `A/sub` stays in `self.expanded`
