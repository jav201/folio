# folio v2.4 inc-2 graph

## Nodes

read_file_preview
req: R-EXP-001
in: str|Path path; bool is_link; int max_head_lines; int max_tail_lines; int hex_bytes; int hex_width; int max_strings; int max_zip_lines; int max_line_len
out: FilePreview
func: rejects links and invalid paths cleanly, queries lstat via native_path with guarded one-shot strip_local_extended_prefix fallback on non-denied OSError, checks is_link_reparse_stat before opening, returns non-hydrating FilePreview(kind="cloud", encoding="Cloud", note=CLOUD_ONLY_PREVIEW_NOTE) with zero open() calls on is_unhydrated_cloud_stat, and previews hydrated local or cloud-tagged files with one-shot open fallback
module: src/folio/preview.py
examples: (T-820) unhydrated cloud file (`FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS`) -> `FilePreview(kind="cloud", encoding="Cloud", note="Cloud-only file (OneDrive/SharePoint) · press e to open")` with 0 open calls; hydrated cloud text file -> `kind="text"`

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

_probe_local_regular_file
req: R-EXP-004
in: str path; bool is_dir; bool is_link
out: Literal["ok","empty","dir","link","remote","nonregular"]
func: probes local regular file target via safe_stat (with guarded extended-length fallback) returning "link" on is_link_reparse_stat (blocking junctions and untagged reparse files while allowing hydrated cloud files) without stating remote network paths
module: src/folio/app.py
examples: (T-823) hydrated cloud file (`0x9000601A`, S_IFREG) -> `"ok"`; junction or untagged 0x0400 file -> `"link"`

_classify_compare_target
req: R-EXP-004
in: object path
out: str?
func: classifies live compare target via safe_stat and fs_safe.is_link_reparse_stat returning "folder" or "file" for Microsoft cloud reparse entries and None for symlinks, NTFS junctions, and untagged reparse points
module: src/folio/app.py
examples: (T-824) cloud-tagged dir (`0x9000601A`) -> `"folder"`; cloud-tagged file -> `"file"`; untagged 0x0400 dir -> `None`

FolioApp._fast_scan_single_dir
req: R-EXP-004
in: str path
out: DirectoryMetadata?
func: refreshes a single directory with guarded one-shot strip_local_extended_prefix scandir fallback, is_denied_error handling, is_link_reparse_stat and is_safe_traversable_dir_stat classification, one-shot safe_stat entry recovery, and fail-closed refusal on unrecovered stat errors
module: src/folio/app.py
examples: (T-825) cloud-tagged subdir (`0x9000601A`) -> emitted `is_dir=True, is_link=False`; untagged 0x0400 subdir -> `is_dir=False, is_link=True`; unrecovered stat error -> `is_dir=False` with issue counted

_is_descendant_path_key
req: R-EXP-006, R-EXP-009
in: str candidate_key; str root_key
out: bool
func: checks boundary-safe path containment using os.path.commonpath((root_key, candidate_key)) == root_key after validating non-empty non-NUL strings, returning False on sibling prefix lookalikes or cross-drive ValueError
module: src/folio/app.py
examples: (T-826) `_is_descendant_path_key("/a/b/c", "/a/b")` -> `True`; `_is_descendant_path_key("/a/b2", "/a/b")` -> `False`; `_is_descendant_path_key("D:\\x", "C:\\y")` -> `False`

FolioApp._save_expanded_state
req: R-EXP-005, R-EXP-007
in: None
out: None
func: snapshots self.expanded for the active self.root.uid into LRU-bounded self._expanded_by_root (max 64 roots, max 512 deterministic keys per root always retaining self.root.uid)
module: src/folio/app.py
examples: (T-827) root A has expanded `{A, A/sub1}` -> `_expanded_by_root[A]` stores `{A, A/sub1}` and evicts oldest root past 64

FolioApp._restore_expanded_state
req: R-EXP-005, R-EXP-006, R-EXP-009
in: str target_root_key; str? prev_root_key; set[str] prev_expanded
out: set[str]
func: computes restored expanded set for target_root_key by merging target_root_key, cached keys for target_root_key (excluding keys inside prev_root_key's subtree so explicit collapses in a child root override stale parent cache), and boundary-safe descendants from prev_expanded, capped at 512 keys
module: src/folio/app.py
examples: (T-828) return A->B->A restores `{A, A/sub1}`; step down A->A/sub1 keeps `{A/sub1, A/sub1/deep}`; collapse A/sub1/deep in child then step up to A keeps A/sub1/deep collapsed while restoring sibling A/sub2

FolioApp._prune_expanded_for_current_root
req: R-EXP-008
in: None
out: None
func: prunes keys from self.expanded that are no longer existing folder nodes in self.nodes_by_key (always retaining self.root.uid) and syncs self._expanded_by_root
module: src/folio/app.py
examples: (T-829) deleted folder key removed from `self.expanded` after ScanFinished while existing expanded folders and `self.root.uid` remain

FolioApp.load_folder
req: R-EXP-005, R-EXP-006, R-EXP-007
in: str? path
out: None
func: saves departing root's expanded state via _save_expanded_state before replacing self.root and restores target root's expanded state via _restore_expanded_state instead of resetting to `{key}`
module: src/folio/app.py
examples: (T-830) expand A/sub, `load_folder(B)`, `load_folder(A)` -> `A/sub` remains in `self.expanded` and visible in tree

FolioApp.on_scan_message
req: R-EXP-007, R-EXP-008
in: ScanMessage message
out: None
func: preserves self.expanded across mid-scan DirectoryMetadata updates, expands ancestor folders of _pending_workbench_select_path on ScanFinished, and calls _prune_expanded_for_current_root only on non-cancelled ScanFinished
module: src/folio/app.py
examples: (T-831) mid-scan DirectoryMetadata never prunes saved child keys; non-cancelled ScanFinished prunes vanished keys and expands ancestors of pending select target; cancelled ScanFinished preserves keys

FolioApp.action_toggle_view_mode
req: R-EXP-007
in: None
out: None
func: saves current Workbench expanded state via _save_expanded_state when switching to Explorer and preserves expanded state across Workbench -> Explorer -> Workbench toggles
module: src/folio/app.py
examples: (T-832) expand A/sub in Workbench, toggle Explorer, toggle Workbench -> `A/sub` stays in `self.expanded`
