# Increment plan

| Increment | Stories | Scope | Order | Shared interfaces |
|---|---|---|---|---|
| inc-1 | US-1, US-2 | Zero-crash filesystem core, remote network drive detection, async Explorer listings, grayed-out auto-skipped restricted folders in Explorer, and shaded column-space delimitation across Explorer panes | 1 | `fs_safe` health API and `FolderItem.access` contract |
| inc-2 | US-2, US-3 | Compact Drives strip at bottom of QuickDock, non-blocking QuickDock pin health cache, Workbench and Dual Pane B restricted-folder guards with shaded column-space delimitation, and SMB-safe bookmarks and file operations | 2 | `fs_safe.PathHealthCache` shared across bookmarks, widgets, and fileops |
| inc-3 | US-4, US-5 | Automatic Smart Places discovery (Windows Quick Access, OneDrive, Known folders, VS Code, shell history, active repos, clipboard path), live `Ctrl+L` path jump with Tab completion, and `Alt+Left/Right` navigation history | 3 | `places.SmartPlace` record and dismissed-places persistence in bookmarks |
| inc-4 | US-4, US-5 | Option A Smart Places Explorer left rail integration with one-key pin graduation, permanent dismissal, and Clipboard path jump chip | 4 | consumes `places.discover_places` and bookmarks preferences |
| inc-5 | US-6, US-7 | Option A Unified Search 2.0 across Workbench and Explorer with extension filters, regex mode with live validation and conditional cheat strip, streaming shaded match drawer, `rg` fast-path, PDF fallback, and match-centered Dossier preview | 5 | `search.SearchQuery` and `search.StreamSearchEvent` contracts |
| inc-6 | US-8, US-9 | Option A full-width slide-up Bottom Bash Drawer (Git Bash, WSL, Linux bash), synced working directory, streaming ANSI output, command history, placeholder expansion, fullscreen suspend handoff, and Bash-first command bar | 6 | `bash_runner.BashBackend` and shell preference in bookmarks |
