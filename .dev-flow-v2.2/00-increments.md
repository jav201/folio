# Increment plan

| Increment | Stories | Scope | Order | Shared interfaces |
|---|---|---|---|---|
| inc-1 | US-12 | Fast progressive folder comparison engine with parallel scandir walk, zero-byte metadata triage, 4 KB edge-byte pre-check, 64 KB short-circuit streaming content verify, symlink and remote safety, cancellation, and row filtering | 1 | `compare_folder.FolderCompareOptions`, `compare_folder.FolderCompareRow`, `compare_folder.FolderCompareResult`, and `compare_folder.compare_folders` contracts |
| inc-2 | US-13, US-15 | Anchor-split fast line diff engine with viewport-lazy intra-line highlights, whitespace/case/EOL options, bounded chunked Hex Diff for binary and oversized files, safe hunk copy, and atomic HTML, Markdown, CSV, and Unified Patch exporters | 2 | `compare_file.FileDiffResult`, `compare_file.HexDiffResult`, `compare_file.compute_intraline_spans`, and `compare_export.export_compare_report` contracts |
| inc-3 | US-14, US-15 | Interactive full-screen Compare Workbench TUI launchable via `C`, Dual Split, 2 marked items, or picker modal with filterable folder diff tree, side-by-side and unified file/hex diff viewer, hunk jump, reviewed Left-Right copy actions, and `E` Export modal | 3 | consumes `compare_folder`, `compare_file`, `compare_export`, and `fileops` safe transfer contracts |
