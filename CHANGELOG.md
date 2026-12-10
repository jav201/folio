# Changelog

All notable changes to `folio` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-10

### Added
- **Option 3 Miller Explorer (`f` / `--explore`):** 3-column lazy `O(1)`-directory browser (`Parent` | `Current Folders` | `Live Files`) with zero indentation drift, horizontal `←`/`→` glide (leaf folders hand off directly to Files), Windows `kernel32.GetLogicalDrives()` & POSIX root/mount chips (`d`), inline `★ Group` badges, and direct `p` / `Ctrl+G` / `[` / `]` pinning.
- **Wide `74%` Anti-Hang Root Finder (`/`):** Anchors on the current root folder (`26%` left) and streams matches across a wide `74%` drawer with:
  - Same-filesystem boundary (`st_dev`) skipping remote FUSE mounts and POSIX virtual mounts (`/proc`, `/sys`, `/dev`, `/run`) while still matching mount points by name.
  - Fast vs. Deep (`Alt+D`) safety budgets (`max_depth`, `max_dirs`, `max_seconds`, `max_hits`) with honest `stop_reason` reporting.
  - Time-throttled streaming updates (`≤ 8/s`) with immediate first-hit flush and targeted right-pane refresh so `Esc` cancels instantaneously.
  - Zero-`relpath` hot loop, basename-participation relevance filter, and expanded build/cache/bare-git ignore list (`Alt+H` overrides).
  - `Alt+F` scope toggle (`FOLDERS+FILES` vs. `FOLDERS ONLY`) and `g` reveal hit directly in Miller columns.
- **Independent Explorer Sort Switchers (`o` / `Shift+O` / Clickable Headers):** Separate persisted sort modes for Folders (`A-Z`, `Z-A`, `REC↓`, `★PIN`), Files (`A-Z`, `Z-A`, `REC↓`, `SIZE↓`, `TYPE` with clickable column headers), and Finder hits (`RANK`, `A-Z`, `SIZE↓`), plus `o Sort` in Explorer's `KeyLegendBar`.
- **Open-Source Release Assets:** MIT `LICENSE`, pixel-art running-folder mascot logo, real terminal screenshots, STE100-disciplined `README.md`, Windows + Linux GitHub Actions CI, `SECURITY.md`, and `CONTRIBUTING.md`.

## [1.0.0] - 2026-12-10

### Added
- **Folio Rail Workbench (`Corgi`, `Darkside`, and `Ledger` palettes):** 3-pane layout (`QuickDock` | `FolioTree` | `DossierInspector`) keeping vertical chrome overhead at `11.8%` (`120×34`) and `16.7%` (`80×24`).
- **Grouped Quick-Access & Frecency Workspace Hub (`[`/`]`, `1`–`9`, `Ctrl+G`, `Ctrl+O`):** Schema v2 atomic JSON bookmarks, 9 pins per named group, offline (`!`) badges with `Alt+L` Relink, group rename/delete, Archive/Restore, and remembered Copy/Move destinations (`Alt+1`–`Alt+3`).
- **Instant Filter (`/`) & Background Content Search (`Ctrl+F`):** Searches text/source/S19/HEX, binary ASCII & UTF-16LE strings, and stdlib OOXML (`.docx`, `.xlsx`, `.pptx`) with inline match excerpts.
- **Safe Pre-Flight File Ops:** Non-blocking Copy (`c`) & Move (`m`) with `KEEP BOTH` default and `Esc` cancel, atomic `.zip` create + Zip-Slip-guarded extract (`z`), reversible OS Trash (`D` — Win32 Recycle Bin / Linux `gio` / XDG Trash), Rename (`R`), and New Folder (`N`).
- **Windows PowerShell Tools (`s` / `:`):** Configurable `FOLIO_HOME/tools.json` launcher and direct `:` ad-hoc `$PROFILE` command bar with single-quoted literal escaping, inline `{path}`/`{dir}`/`{name}`/`{stem}`/`{marked}` placeholders, MRU history, `CommandOutputModal` (`Alt+Y` copy), and `Alt+S` save.
- **Shell `cd` Handoff (`Q` / `--cd-file`):** PowerShell and Bash/Zsh `ff` wrappers.
