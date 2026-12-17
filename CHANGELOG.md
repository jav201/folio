# Changelog

All notable changes to `folio` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] - Folio v2.5 TUI Revamp

### Added
- **5×3 Adaptive Theme Roster (`t` / `Alt+T`, `src/folio/themes.py`):** Upgraded `Corgi`, `Darkside`, and `Ledger` to full Dark / Light / High-Contrast AAA (`≥ 7.0:1`) triads and added `Workbench (Slate)` and `Blueprint` (`15` literal `Theme(...)` definitions with Carbon 3-layer nesting and `--palette` CLI support).
- **Dossier Visual Intelligence (`src/folio/preview.py`, `src/folio/widgets.py`):** Added 100% stacked `FORMAT PROFILE` composition bar with double-coded categorical `%` rows, bounded 30-day `ACTIVITY` sparkline, and zero-extra-I/O binary byte-class (`TXT`/`BIN`/`NUL`) + Shannon entropy (`H=…/8`) bar above hex previews.
- **Full-Canvas Pane Zoom (`Alt+Z`, `src/folio/app.py`, `src/folio/compare_screen.py`):** Zoom focused Workbench/Explorer/Dual/Bash/Compare panes to full canvas with high-contrast `ZOOM` indicator and `Esc`-first unzoom (preserving `z` for Zip/Extract); zooming `#inspector` unlocks Tier-L 16-byte wide hex dumps even on `120×34` terminals.
- **Live Scan/Search Telemetry Strip (`src/folio/widgets.py`, `src/folio/app.py`):** Event-driven bounded `deque(maxlen=12)` `● LIVE` sparkline strip on `EventLog` during active folder scans, content searches, and Explorer root finds (zero timers, narrow 1-cell glyphs).
- **Compare Visual Analytics (`src/folio/compare_widgets.py`, `src/folio/compare_screen.py`):** Added 1-row double-coded Diff Composition Bar in `CompareHeaderBar` and diverging size-delta indicators (`+N B ▲` / `-N B ▼`) in `CompareFolderTable` rows and telemetry footer.
- **Segment-Aware Middle Path Truncation & 3-Part Recovery Cards (`src/folio/widgets.py`, `src/folio/explorer_widgets.py`, `src/folio/app.py`):** Added `middle_clip_path()` across TopBar and pane headers and structured 3-part empty/0-hit recovery cards with 1-key actions.

### Fixed
- **Static & Runtime TUI Audit Compliance (`tui_lint --strict` & `tui_audit --strict`):** Replaced dynamic theme registration with literal `Theme(...)` objects, fixed Ledger Light input placeholder contrast (`Input > .input--placeholder`), fixed `render_bar()` braille unlit track (`"⣀"`) and microbar/empty floors, and added focus rails on `CompareScreen` (`#cmp-folder-table`, `#cmp-file-view`, `#cmp-filter-input`) and `TrashConfirmModal` (`#op-scroll`).
- **Destructive & Form Control Hierarchy (`src/folio/op_modals.py`, `src/folio/compare_screen.py`, `src/folio/widgets.py`):** Upgraded `TrashConfirmModal` confirmation CTA to destructive `variant="error"` with crimson Tier-1 `Screen.CSS` framing and `[D]` alert keycap in `DossierInspector`; unified `CompareExportModal` `Format`/`Scope` radio markers (`●`/`○`) and replaced loud `$warn` unchecked `Inline` checkbox styling with calm neutral `$ink on $elevated`.

## [2.2.1] - 2026-12-15

### Added
- **In-App Keymap & Docs Sync:** Updated `HelpModal` (`?`) with `C` (Compare folders/files & export), `r / F5` (Refresh folder with auto-detect), and `` ` / ^T `` (Bash terminal drawer), and synced `README.md` with 3 live GNOME VTE Compare screenshots (`docs/assets/compare-*.png`), terminology, architecture map, and keymap entries.

### Fixed
- **App Shutdown `ScanMessage` Guard (`src/folio/app.py`):** Bumped scanner/search/bash generations in `on_unmount()` and guarded `on_scan_message()` against unmounted `#tree` DOM teardown (`NoMatches`), preventing crashes when quitting while a folder scan is in flight.
- **Startup Smart Places `[GIT]` Budget (`src/folio/places.py`):** Widened background `discover_places()` default budget (`0.8s` → `2.0s`, Step-1 known/repo cap `0.4s` → `1.5s` / `75%`) so transient startup CPU/GIL pauses no longer drop `[GIT]` repositories during initial mount.
- **Cross-Platform CI Test Stability:** Hardened Smart Places discovery polling in `tests/test_inc4_ui.py` and awaited nested `CompareScreen` child mounts in `_open_compare_via_picker` (`tests/test_v22_inc3_ui.py`, `tests/test_v22_inc3_export_ui.py`).

## [2.2.0] - 2026-12-15

### Added
- **Fast, Memory-Bounded, Exportable Compare Tool (`C` / Command Palette `Compare…` — Option A Classic Modal):**
  - **Progressive Folder Compare Engine (`src/folio/compare_folder.py`):** Single-pass `os.scandir` recursive walker with symlink-loop prevention, case-collision detection, type/symlink mismatch classification, `ignore_patterns`, `include_hidden`, `max_entries` cap, cooperative cancellation, and 3 speed/precision modes — `fast` (size + mtime), `quick_hash` (prefix + suffix + length BLAKE2b), and `exact` (chunked `64 KiB` streaming BLAKE2b).
  - **Fast File & Binary Hex Diff Engine (`src/folio/compare_file.py`):** Bounded text diff (`64 MiB` cap) using Patience anchors + Myers/LCS hunk diff with CRLF normalization, ignore-whitespace, inline character spans, binary NUL detection, and constant-memory windowed `64 KiB` `seek`-based Hex diff for large/binary files.
  - **Interactive Option A Compare TUI (`src/folio/compare_widgets.py`, `src/folio/compare_screen.py`):**
    - Auto-resolves 2 marked items or dual-pane roots, or opens `ComparePickerModal`.
    - Symmetric **Left | Status | Right** folder table with responsive columns, status filters (`a`/`d`/`m`/`l`/`r`/`s`), live search (`/`), mode cycle (`M`), swap (`x`), refresh (`r`), and safe row sync (`>`/`<` via `CompareSyncModal` blocking symlink target overwrites and destination escapes).
    - Full-width **Side-by-Side Text & Hex Diff** view with `H` Hex toggle, hunk jump (`]`/`[`), `PgUp`/`PgDn` `64 KiB` hex paging, inline highlights, and confirmed hunk copy (`>`/`<` via `HunkCopyConfirmModal`, safely disabled in Hex/read-only mode).
    - `C Cmp` cue added to `KeyLegendBar`.
  - **Atomic 4-Format Compare Exporter (`E`, `Ctrl+E`, TopBar `[E Export]` chip — `src/folio/compare_export.py`):** Centered `CompareExportModal` writing atomically via `tempfile` + `fsync` + `os.replace` (plus clipboard copy) in **HTML Side-by-Side** (100% offline, CSP + escaped + inline CSS), **Markdown**, **CSV** (formula-injection hardened), and **Unified `.diff`**.
- **Create-Dir Visibility, Refresh Chrome & Local FS Auto-Detection (`v2.1`):**
  - Immediate tree visibility when creating directories from the current folder (`N` / TopBar `[+Dir N]` chip), plus manual Refresh (`r`, `F5`, TopBar `[↻ r]` chip).
  - Non-blocking `LocalFsPoller` local filesystem auto-detection with bounded interval and safe path normalization.
- **Folio v2 Workbench Revamp (`v2.0`, bundled into `2.2.0` release):**
  - Network-safe filesystem core, locked Explorer folders, shaded columns, QuickDock Drives strip, and async pin / Pane-B probes.
  - Smart Places engine with dismissed persistence, `Ctrl+L` Path Jump, `Alt+←/→` navigation history, Explorer Places rail, 1-key pin/dismiss, Clipboard chip, and Workspace Hub `#auto`.
  - **Unified Search 2.0:** Extension filters, regex mode with cheat strip, `rg` fast-path, PDF text search, shaded Match Drawer, and Match-Centered Dossier.
  - **Built-in Bash Terminal Drawer** integrated directly into the workbench, plus 4-page Folio Quick Reference Guide PDF.

### Fixed
- **Cross-Platform & Windows CI Hardening:** Added Git Bash MSYS2 path translation (`pwd -W`), guarded `.zip` extraction against symlink/reparse loops, hardened Windows `\\?\` extended-prefix handling in tests, enforced CRLF-safe diff/export behavior, and fixed `CompareExportModal` retry focus and symlink-safe directory copy pre-walks.

## [1.3.0] - 2026-12-11

### Added
- **Option A Stacked Dual-Folder Split (`S`, `\`, `Alt+↑/↓`):**
  - Open two folders simultaneously in one terminal window — **Pane A** (`52%` top, Workbench Tree or Miller Explorer) stacked above **Pane B** (`48%` bottom, fast lazy 1-level `SecondaryFolderPane`) with `QuickDock` (`[A]`/`[B]` pin badges) on the left and the shared `Live Dossier` (`PANE B DOSSIER`) on the right.
  - Auto-tucks `CockpitConsole` on tall wide screens while split is open and restores it cleanly when `S` closes split.
  - Bidirectional auto-targeting: `c` Copy, `m` Move, and `z` Zip/Extract automatically pre-fill the opposite pane's directory (including Explorer's visible right-hand folder or Root Finder hit folder) and refresh both panes live on completion.
  - Active-pane routing for `1`–`9` pins, `QuickDock`, `Ctrl+O` Hub, `a` Open Folder, `n`/`N` Create, `o` Sort, `p` Pin, `Ctrl+G` Group, `Backspace` Up, and `Q` Quit & `cd`, with persisted `dual_pane_b_path` and `dual_pane_b_sort`.
- **Ergonomic Adjacent-Key Safe Delete (`D` / `Delete` → `f` / `Enter`):**
  - Bound the physical `Delete` key alongside `D` across Workbench, Explorer, Root Finder, and Dual Pane B (guarded inside `Input` fields and refusing to trash active workspace/pane roots).
  - Upgraded `TrashConfirmModal` to confirm with an adjacent non-repeating key (`D → f`, `Delete → Enter`, `y`, or legacy `Alt+D`) while `D`/`Delete`/`Space` do nothing and `Esc`/`n` cancel immediately.
- **Unified 5-Way Multi-Select & Exact-Extension New File (`n`):**
  - `Space` (mark + advance), `Shift+↑/↓` (range mark), `v` (Visual Range mode), `Ctrl+A` (select/deselect all visible), and `Ctrl`/`Shift+Click` across Workbench, Explorer Folders, Explorer Files, Root Finder hits, and Dual Pane B, plus contextual batch `KeyLegendBar`.
  - Atomic `n` New File (`O_CREAT | O_EXCL`) preserving exact literal filenames and extensions (never appends `.txt`).

### Fixed
- **Pre-Windows Hardening:** Disabled Rich markup parsing (`markup=False` / `Text(...)`) on all dynamic modal text and buttons (preventing `MarkupError` on bracketed paths/names like `[2026]` or `[/bad]`), fixed `Backspace` focus trap during active Root Finder, and blocked Windows-reserved NTFS device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`), illegal NTFS chars (`<>:"|?*`), control characters, and trailing dots in file/folder creation and rename.

## [1.2.0] - 2026-12-10

### Added
- **Big-Screen Cockpit Mode (`w` / `--layout auto|big|compact`):** Automatically activates on wide 1440p terminals (`≥ 145` columns in `AUTO`, `≥ 130` columns in `BIG`; persisted in `bookmarks.json`) while keeping `80×24` and `120×34` terminals unchanged.
- **Docked 7-Row Split `CockpitConsole` (`l` toggle):** Replaces the 1-line event strip on tall wide screens (`height ≥ 36`) with a live split bottom console:
  - Left 50%: **Marked Queue Staging** showing staged cross-folder items, total byte count, and quick `c/m/z/s · X Clear` hints.
  - Right 50%: **Activity & Last Tool Output** streaming timestamped events alongside the latest PowerShell/tool `OK`/`ERR` badge and first output line.
  - Press `l` to collapse or expand the Cockpit Console on demand (reclaiming 7 vertical preview rows whenever desired).
- **4-Pane Explorer & 3-Pane Root Finder Live Dossier:**
  - Explorer expands to `Parent │ Folders │ Files │ Live Dossier`, showing instant `0 ms` shallow folder summaries when navigating folders and debounced (`90 ms`), non-blocking live file previews when browsing files.
  - Root Finder expands to `Root │ Finder Hits │ Live Hit Dossier`, previewing highlighted search results live.
  - Press `→` from Files or Finder Hits to focus and scroll the Live Dossier while keeping the active file locked as the action target; press `Esc` to return cleanly.
- **Workbench `ultra` Columns & Tall/Wide Preview Engine:**
  - `FolioTree` adds an `ultra` tier (`inner width ≥ 84`) with 14-cell `SCALE` proportional bars and a dedicated `FILES` count column alongside `TYPE`, `SIZE`, and `MODIFIED`.
  - `QuickDock` widens to `28` columns; `DossierInspector` expands to 32 head + 8 tail text lines, 16-byte classic hex dumps (with 8-byte midpoint gap when Dossier inner width `≥ 76`), 12 multi-line wrapped strings, and 24-entry `.zip` manifests.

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
