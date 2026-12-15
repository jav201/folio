<p align="center">
  <img src="docs/assets/folio-logo.png" width="168" alt="folio pixel-art logo — a running amber folder wearing glasses" />
</p>

<h1 align="center">folio</h1>

<p align="center">
  <strong>Keyboard-first terminal file and folder workbench for fast navigation, inspection, and safe actions.</strong>
</p>

<p align="center">
  <a href="https://github.com/jav201/folio/actions/workflows/ci.yml"><img src="https://github.com/jav201/folio/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3776ab?style=flat" alt="Python 3.12+" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ff8a2b?style=flat" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-6ec6f5?style=flat" alt="Windows and Linux" />
  <a href="docs/FOLIO-QUICK-GUIDE.pdf"><img src="https://img.shields.io/badge/Quick%20Guide-PDF-e06d1f?style=flat" alt="Quick Guide PDF" /></a>
</p>

> **Quick Reference PDF:** Open or download the 4-page printable desk guide directly in GitHub: **[docs/FOLIO-QUICK-GUIDE.pdf](docs/FOLIO-QUICK-GUIDE.pdf)** (covers Smart Places, safe network drives, Unified Search 2.0, built-in Bash Drawer, and master keymap).

---

`folio` is a terminal user interface (TUI) built with [Textual](https://textual.textualize.io/) and [Rich](https://rich.readthedocs.io/). It combines two synchronized modes in one lightweight terminal window:

1. **Workbench Mode** — inspect a project folder with proportional size bars, grouped bookmarks, live file previews, content search, and pre-flight file operations.
2. **Explorer Mode** — crawl drives and nested folders lazily with a 3-column Miller browser, sort folders and files independently, pin folders into groups, and search under any root folder with an anti-hang Root Finder.

`folio` targets **Windows first** (Git Bash & WSL auto-detection, Win32 UTF-16 clipboard, Win32 Recycle Bin, `\\?\` extended paths, safe SMB/UNC network probing, Windows Quick Access / OneDrive discovery, `explorer.exe /select`, `wt.exe -d`, PowerShell `$PROFILE` aliases, and 1-cell Windows Terminal glyphs) with full **Linux / POSIX** support (native `bash`, `wl-copy`/`xclip`/`xsel`, `gio`/XDG Trash, `xdg-open`, `$TERMINAL`).

> **Writing convention:** Procedures in this document follow **ASD-STE100** structural rules (active voice, short imperative steps, one term per concept) while retaining standard CLI and software technical terms (`toggle`, `pin`, `fuzzy`, `symlink`, `CLI`, `TUI`, `PowerShell`).

---

## Screenshots

### Workbench Mode (`QuickDock` · `FolioTree` · `Dossier`)

![folio Workbench Mode showing QuickDock groups, proportional folder size bars, and live Dossier format profile](docs/assets/workbench.png)

### Explorer Mode (3-Column Miller Crawler & Independent Sorting)

![folio Explorer Mode showing Parent siblings, Current Folders sorted Pinned-First, and Live Files sorted Size-Descending](docs/assets/explorer-miller.png)

### Wide `74%` Root Finder Drawer (`/`)

![folio Root Finder anchored on Projects with a wide 74% streaming results drawer](docs/assets/root-finder.png)

### Big-Screen 1440p Cockpit Mode (`w` · `l`)

![folio Big-Screen 1440p Cockpit Mode showing 4-pane Miller Explorer with Tall Live Dossier and docked Marked Queue and Activity Console](docs/assets/cockpit-1440p.png)

### Dual-Folder Split Mode (`S` · `\` · `Alt+↑/↓`)

![folio Stacked Dual-Folder Split showing Pane A active over Pane B target with marked items, live Dossier preview, and Copy->B auto-targeting](docs/assets/dual-folder-split.png)

### Smart Places & Path Jump (`Ctrl+L` · `J` · `Alt+V`)

![folio Path Jump Modal showing fuzzy Smart Places, pins, clipboard path chip, and Tab completion](docs/assets/path-jump.png)

![folio Explorer Places Rail showing Smart Places recommendations, Drives, and single-line Miller columns](docs/assets/places-rail.png)

### Unified Search 2.0 (`/` · `Ctrl+F` · `Alt+R` · `Alt+E` · `F3`)

![folio Unified Search 2.0 showing CONTENT bar with ext: and regex pills, Regex Quick-Cheat strip, shaded RG Match Drawer, and Match-Centered Dossier](docs/assets/search-v2.png)

### Built-in Slide-Up Bash Terminal Drawer (`` ` `` · `Ctrl+T` · `Alt+!` · `Alt+B`)

![folio Slide-Up Bottom Bash Terminal Drawer showing BASH and :BASH badges, synced cwd, truecolor ANSI streaming, tucked Cockpit, and Bash KeyLegendBar](docs/assets/bash-drawer.png)

### Fast, Memory-Bounded, Exportable Compare Tool (`C` · `E` · `Ctrl+E`)

![folio Compare Tool showing symmetric Left | Status | Right folder comparison table, status filters, mode cycling, and [E Export] chip](docs/assets/compare-folder.png)

![folio Side-by-Side File & Hex Diff showing inline character diff highlights, hunk navigation, and Hex toggle](docs/assets/compare-file-diff.png)

![folio Centered Export Report Modal supporting offline HTML Side-by-Side, Markdown, CSV, Unified .diff, and clipboard copy](docs/assets/compare-export-modal.png)

---

## Core Terminology

`folio` uses one consistent term for each interface component:

| Term | Meaning |
|---|---|
| **Workbench** | The default 3-pane workspace (`QuickDock` + recursive `FolioTree` + `Dossier`) for deep inspection and file actions. |
| **Explorer** | The 3-column Miller browser (`Parent` + `Current Folders` + `Live Files`) for lazy disk traversal and folder curation. Press `f` to toggle. |
| **QuickDock** | The left rail in Workbench that holds `[1]`–`[9]` pinned folders for the active group, other groups, recent roots, the `Marked Queue`, and a compact bottom **Drives** strip. |
| **Smart Places** | Zero-config recommended folders discovered automatically (pins, Windows Quick Access, OneDrive, Git repos, frecency folders, and valid clipboard paths) surfaced in `Ctrl+L` Path Jump, `J` Explorer Places rail, and `Ctrl+O` Workspace Hub. |
| **Dossier** | The right pane in Workbench (and right column on wide-screen Explorer) that shows quick-action chips, format-profile bars, `.zip` manifests, bounded file previews, and Match-Centered Search 2.0 excerpts. |
| **Marked Queue** | A cross-folder staging list of items marked with `Space`. Marked items stay queued when you switch folders or modes. |
| **Root Finder & Match Drawer** | The unified search bar (`/` for filenames, `Ctrl+F` for inside-file content) supporting `ext:` extension tokens and `Alt+R` regex mode with a shaded streaming results drawer in Explorer. |
| **Bash Drawer** | The Option A full-width slide-up bottom terminal drawer (`` ` `` / `Ctrl+T`) backed by Git Bash → WSL → Linux Bash, synced to your active folder with ANSI streaming, `↑↓` history, and safe POSIX `{path}`/`{dir}`/`{marked}` placeholders. |
| **Group** | A named collection of up to 9 pinned folders (`[1]`–`[9]`). All folders start in `General` until you create or assign a group with `Ctrl+G`. |
| **Cockpit Mode** | The wide-screen (`≥ 145` cols) layout that opens a 4-pane Explorer with `Live Dossier`, a 3-pane Root Finder, `ultra` Workbench columns, and a docked 7-row `CockpitConsole` (toggle `w` / collapse `l`). |
| **Dual-Folder Split** | The stacked top/bottom split (`S`) that keeps two folders open at once (**Pane A** on top, **Pane B** on bottom) with bidirectional Copy/Move/Zip auto-targeting (`\` or `Alt+↑/↓` switches panes). |
| **Compare Tool** | The full-screen **Option A Classic Modal** folder/file/hex comparison screen (`C` or Command Palette `Compare…`) with progressive folder scanning (`fast` / `quick_hash` / `exact`), bounded text & `64 KiB` windowed hex diffs, safe row/hunk sync (`>`/`<`), and atomic 4-format report export (`E` / `Ctrl+E` / `[E Export]`). |
| **Auto-Detect & Refresh** | Non-blocking local filesystem change detection (`fs_watch.py`) paired with manual refresh (`r`, `F5`, or TopBar `[↻ r]`) and TopBar `[+Dir N]` quick folder creation with immediate tree visibility. |

---

## Requirements

- **Python:** 3.12 or newer.
- **Operating System:** Windows 10/11 (PowerShell 7 `pwsh` or Windows PowerShell 5.1) or Linux (Wayland / X11).
- **Terminal:** Any truecolor terminal (`Windows Terminal`, `GNOME Terminal`, `Alacritty`, `WezTerm`, `Kitty`). Recommended minimum size: `80×24` (`120×34` for full 3-pane layout; `≥ 145×36` for automatic Big-Screen Cockpit Mode).

---

## Quick Start

### 1. Install `folio`

Run these commands in your terminal:

```bash
git clone https://github.com/jav201/folio.git
cd folio
pip install -e .
```

### 2. Launch `folio`

Choose one startup mode:

```bash
folio                           # Open the last folder (or current directory) in Workbench
folio /path/to/project          # Open a specific folder in Workbench
folio --explore                 # Launch directly in Miller Explorer mode
folio --explore D:\Projects     # Launch Miller Explorer at a specific root
folio --layout compact          # Override Big-Screen auto-activation (auto | big | compact)
```

### 3. Essential First-Minute Flow

1. Press `f` to toggle between **Workbench** and **Explorer**.
2. Press `Ctrl+L` to fuzzy-jump via **Smart Places** (or press `Alt+V` to jump directly to a path on your clipboard).
3. In **Explorer**, press `J` to toggle the **Places Rail**, press `d` to cycle drives (`~`, `C:`, `D:`, `/`), and glide with `↑`/`↓`/`←`/`→` (inaccessible/locked folders dim gray and skip automatically).
4. Press `p` to pin the highlighted folder into the active group, or `Ctrl+G` to assign it to a named group.
5. Press `/` to filter filenames or `Ctrl+F` to search inside files (combine `ext:a2l,c` and `Alt+R` regex); press `F3` to cycle matches, `g` to reveal a hit in Miller, or `Enter` to open it in **Workbench**.
6. Press `` ` `` or `Ctrl+T` to open the built-in **Bash Terminal Drawer** synced to your current folder (`Ctrl+C` cancels a command, `Alt+!` opens fullscreen Bash, `Esc` closes).
7. Mark two folders or files with `Space` (or open Dual Split with `S`) and press `C` to launch the **Compare Tool**; press `E` or `Ctrl+E` inside Compare to export a standalone HTML, Markdown, CSV, or `.diff` report.
8. Press `N` (or click `[+Dir N]`) to create a folder inside the current directory with immediate visibility, or press `r` / `F5` (or click `[↻ r]`) to refresh on demand alongside automatic local change detection.
9. Press `?` for the color-coded **Keymap Reference** or `Ctrl+P` for the **Command Palette**.

---

## Key Capabilities

### Safe Network Drives & Restricted Folder Protection

- **Non-Blocking Access Probing (`fs_safe.py`):** Checks directory accessibility asynchronously with a TTL `PathHealthCache` so slow or unreachable SMB/UNC shares (`\\server\share`) and reparse points never hang or crash `folio`.
- **Dimmed & Unselectable Locked Folders:** Restricted or offline folders render in contrast-safe dimmed gray (`LOCKED` / `OFFLINE`) and are automatically skipped during arrow navigation, drill-in, and activation.
- **Visual Delimitation ("No Soup of Letters"):** Dense tabular panes (`FolioTree`, Explorer Files, Finder/Match Drawer, and Dual Pane B) pair `elevated` column headers with `panel`-shaded metadata columns so filenames and metadata never visually blur together.
- **Drives Strip & Offline Pin Recovery:** `QuickDock` docks a compact bottom **Drives** strip tagging network roots (`NET`) and offline paths (`!`). Open **Workspace Hub** (`Ctrl+O`) to archive or relink moved/offline pins cleanly while preserving group membership.

### Smart Places, Path Jump (`Ctrl+L`) & Navigation History

- **Zero-Config Smart Places (`places.py`):** Discovers pins, Windows Quick Access / OneDrive folders, nearby Git repositories, frecency roots, and valid clipboard paths asynchronously without touching offline network paths.
- **Path Jump Modal (`Ctrl+L`):** Fuzzy-filter Smart Places, click or select the auto-detected `[CLIPBOARD]` chip, or press `Tab` for live filesystem path completion.
- **Explorer Places Rail (`J`) & Clipboard Jump (`Alt+V`):** Toggle the left Explorer column into a live Smart Places + Drives rail (`Enter` jump, `p` promote to pin, `x` dismiss — restorable via `Ctrl+P`), or press `Alt+V` anywhere to jump straight to a copied path.
- **Per-Pane History (`Alt+←` / `Alt+→`):** Step backward and forward independently in Workbench, Explorer, and Dual Pane B.

### Unified Search 2.0 (`/` · `Ctrl+F` · `Alt+R` · `Alt+E` · `F3`)

- **One Unified Bar for Name & Content:** Press `/` for **`NAME`** mode (instant Workbench tree filtering or Explorer Root Finder) or `Ctrl+F` for **`CONTENT`** mode (inside-file text search in Workbench and Explorer).
- **Extension Filters (`Alt+E` / `ext:`):** Scope any name or content search with `ext:a2l,c`, `ext:py,md`, `ext:pdf`, or `ext:docx` (works in both Workbench and Explorer).
- **Regex Mode (`Alt+R`) & Live Quick-Cheat Strip:** Toggle regex matching (`.*` pill) with a static nested-quantifier ReDoS safety guard and a conditional 1-row cheat strip displaying live `VALID` or syntax error feedback.
- **`ripgrep` Fast-Path + Bounded Document/Binary Fallback:** Explorer content search streams via `rg` (with `--no-config --no-follow --max-filesize 16M`) into a shaded `[RG]` Match Drawer and automatically uses bounded Python / `pdftotext` extraction for text fallback, `.pdf`, `.docx`/`.xlsx`/`.pptx` OOXML, and binary strings (`ext:pdf`, `ext:docx`, `ext:bin`).
- **Match-Centered Dossier (`F3` / `Shift+F3` / `n` / `N`):** Previews jump straight to the matching line with highlighted spans; cycle through hits without losing context.

### Explorer Mode & Anti-Hang Root Finder

- **Lazy `O(1)`-Directory Crawling:** Reads one directory level on demand via `os.scandir()` without following symlinks. Navigating large drives (`C:\`, `~`) stays instantaneous.
- **Windows & POSIX Root Anchors (`d`):** Decodes Windows drive letters via `kernel32.GetLogicalDrives()` without probing unmounted media. On Linux/macOS, exposes `~`, `/`, and non-empty `/mnt` or `/Volumes` mounts.
- **Independent Pane-Aware Sorting (`o` / `Shift+O` / Mouse Click):**
  - **Folders:** `NAME A-Z`, `NAME Z-A`, `RECENT ↓`, and `PINNED ★ FIRST` (floats pinned folders to the top).
  - **Files:** `NAME A-Z`, `NAME Z-A`, `RECENT ↓`, `SIZE ↓`, and `TYPE A-Z`. Click `NAME`, `TYPE`, `SIZE`, or `MODIFIED` headers to sort immediately.
  - **Finder Hits:** `RANK` (relevance), `NAME A-Z`, and `SIZE ↓`.
  - Press `o` to sort the focused pane, or `Shift+O` to sort the opposite pane without moving focus. Both folder and file sort modes persist across sessions.
- **Anti-Hang Root Finder (`/`):**
  - **Same-Filesystem Guard:** Records `st_dev` and refuses to cross into remote FUSE mounts (such as Google Drive / rclone) or POSIX virtual filesystems (`/proc`, `/sys`, `/dev`, `/run`). The mount directory itself remains searchable, and skipped mounts are reported honestly.
  - **Fast vs. Deep Budgets (`Alt+D`):** Defaults to Fast mode (`depth ≤ 8`, `15,000` dirs, `4.0 s` cap, `500` hits) for sub-second responses. Press `Alt+D` to widen caps to Deep mode (`depth ≤ 24`, `100,000` dirs, `20.0 s`).
  - **Scope & Hidden Toggles:** Press `Alt+F` to switch between `FOLDERS+FILES` and `FOLDERS ONLY`. Press `Alt+H` to include dotfiles and ignored build/cache directories (`.git`, `node_modules`, `CMakeFiles`, `site-packages`, `__pycache__`, `.venv`, bare `*.git`).
  - **Throttled Streaming:** Flushes the first hit immediately and caps intermediate redraws (`≤ 8/s`) so `Esc` cancels at any time without UI freeze.

### Workbench Mode, Groups & Workspace Hub

- **Grouped Bookmarks (`[` / `]`, `1`–`9`, `p`, `Ctrl+G`):** Keep up to 9 quick-jump pins per named group. Switch groups with `[` and `]` or interact directly with `QuickDock` via keyboard (`Shift+Tab`, `↑`/`↓`, `Enter`, `←`/`→`) or mouse click.
- **Frecency Workspace Hub (`Ctrl+O`):** Fuzzy-search across all pinned, recent, and archived folders. Filter by `#group`, `offline`, or `archived`. Press `Alt+A` to archive/restore, `Alt+L` to relink moved or offline (`!`) folders, `Alt+R` to rename a group, or `Alt+G` to change a folder's group.
- **Unified Filter (`/`) & Background Content Search (`Ctrl+F`):**
  - `/` filters file and folder names in real time (with `ext:` extension tokens and `Alt+R` regex mode) and auto-expands matching branches.
  - `Ctrl+F` searches text/source/S19/HEX files, binary ASCII & UTF-16LE strings, `.pdf` text, and stdlib OOXML documents (`.docx`, `.xlsx`, `.pptx`) in a background thread, surfacing Match-Centered Dossier excerpts inline (`F3` / `Shift+F3`).
- **Live Dossier Previews:** Bounded streaming head/tail text previews (16 KiB head + 8 KiB tail; expanded to 32 KiB / 32+ lines and 16-byte classic hex dumps in Big-Screen Cockpit Mode), binary hex + printable strings sample, `.zip` archive manifest listing, and honest status indicators for symlinks and encrypted PDFs.

### Big-Screen 1440p Cockpit Mode (`w` / `l`)

On wide terminals (`≥ 145` columns, covering both half-1440p and full-1440p monitors), `folio` activates **Cockpit Mode** automatically while leaving `80×24` and `120×34` layouts unchanged:

- **4-Pane Miller Explorer & 3-Pane Root Finder:** Adds a rightmost `Live Dossier` column to Explorer (`Parent │ Folders │ Files │ Live Dossier`) and Root Finder (`Root │ Finder Hits │ Live Hit Dossier`). Highlighted folders render an instant `0 ms` shallow summary; uncached files debounce (`90 ms`) on a background thread so rapid `↑`/`↓` scrolling never stalls. Press `→` from Files or Finder Hits to scroll the Dossier while keeping the file locked as the action target; press `Esc` to return.
- **Workbench `ultra` Columns & Wide Hex:** Widens `QuickDock` to `28` columns, expands `FolioTree` to 14-cell `SCALE` bars plus a `FILES` count column (`inner width ≥ 84`), and switches binary previews to classic 16-byte wide hex dumps (`inner width ≥ 76`) with multi-line wrapped strings and 24-entry `.zip` manifests.
- **Docked `CockpitConsole` (`l`):** On terminals `≥ 36` rows tall, replaces the 1-line event strip with a 7-row split console showing the live **Marked Queue Staging** table on the left and **Activity & Last Tool Output** (recent events plus the latest PowerShell/tool `OK`/`ERR` status) on the right. Press `l` to collapse or expand the console on demand.
- **Manual Override (`w` / `--layout`):** Press `w` to cycle `AUTO → BIG → COMPACT` (persisted in `bookmarks.json`). `BIG` activates from `130` columns upward and safely guards narrower terminals.

### Dual-Folder Split Mode (`S` · `\` · `Alt+↑/↓`)

Work across two folders simultaneously inside a single `folio` window without launching multiple instances:

- **Stacked Top / Bottom Layout (`S`):** Splits the center workspace into **Pane A** (`52%` top — Workbench Tree or Miller Explorer) and **Pane B** (`48%` bottom — fast lazy 1-level folder view) while keeping `QuickDock` on the left and the shared `Live Dossier` on the right. On tall wide screens, `CockpitConsole` auto-tucks while Dual Split is open and restores automatically when you press `S` again.
- **Direct Pane Switching (`\` / `Alt+↑` / `Alt+↓` / Mouse Click):** Jump focus directly between Pane A and Pane B. Color-coded banners (`PANE A · ACTIVE` vs. `PANE B · → TARGET`), `[A]` / `[B]` pin tags in `QuickDock`, and the shared `Live Dossier` (`PANE B DOSSIER`) update immediately.
- **Bidirectional Auto-Targeting & Live Dual Refresh:** When Dual Split is active, `c` Copy, `m` Move, and `z` Zip/Extract automatically pre-fill the **opposite pane's folder** as the destination (including the visible right-hand folder in Explorer mode) and refresh **both** panes when the operation completes.
- **Full Active-Pane Routing:** `[1]`–`[9]` pins, `QuickDock`, `Ctrl+O` Workspace Hub, `a` Open Folder, `n` New File, `N` New Folder, `o` Sort, `p` Pin, `Ctrl+G` Group, `Backspace` Up, `Q` Quit & `cd`, and all 5 multi-select methods operate on whichever pane is active. Pane B's folder (`dual_pane_b_path`) and sort (`dual_pane_b_sort`) persist in `bookmarks.json`.

### Fast, Memory-Bounded, Exportable Compare Tool (`C` · `E` · `Ctrl+E`)

Compare folders, text files, and large binary files directly inside `folio` with zero external diff tools (WinMerge / Beyond Compare alternative):

- **Fast Launch (`C` / Command Palette `Compare…`):** Auto-resolves 2 marked items (or active Dual Split Pane A/B roots), or opens `ComparePickerModal` to select any two folders or files.
- **Progressive Folder Compare (`compare_folder.py`):** Single-pass `os.scandir` recursive walker with symlink-loop prevention, case-collision detection, type/symlink mismatch classification, `ignore_patterns`, `include_hidden`, `max_entries` cap, cooperative cancellation, and 3 comparison modes cycled with `M`:
  - **`fast`:** Size + modification timestamp comparison.
  - **`quick_hash`:** Prefix + suffix + length BLAKE2b digest.
  - **`exact`:** Chunked `64 KiB` streaming BLAKE2b digest.
- **Symmetric Folder Table & Safe Row Sync:** Filter rows live by status (`a` All · `d` Diff · `m` Modified · `l` Left-only · `r` Right-only · `s` Same), search paths with `/`, swap sides with `x`, refresh with `r`, press `Enter` on a file row to open its diff, or copy a row (`>` Left→Right / `<` Right→Left) behind `CompareSyncModal` (blocking symlink target overwrites and destination escapes).
- **Side-by-Side Text & Windowed Hex Diff (`compare_file.py`):**
  - Bounded text diff (`64 MiB` cap) using Patience anchors + Myers/LCS hunk diff with CRLF normalization, ignore-whitespace, inline character spans, binary NUL detection, hunk navigation (`]`/`[`), and confirmed hunk copy (`>`/`<`).
  - Press `H` for constant-memory windowed `64 KiB` `seek`-based **Hex Diff** (`PgUp`/`PgDn` paging; hunk copy safely disabled in Hex/read-only mode).
- **Atomic 4-Format Report Export (`E`, `Ctrl+E`, TopBar `[E Export]` — `compare_export.py`):** Opens the centered `CompareExportModal` to write atomically (`tempfile` + `fsync` + `os.replace`) or copy to clipboard in **HTML Side-by-Side** (100% offline, CSP + escaped + inline CSS), **Markdown**, **CSV** (formula-injection hardened), and **Unified `.diff`**.

### Create-Dir Visibility, Manual Refresh (`r` / `F5`) & Local FS Auto-Detection

- **Immediate New-Folder Visibility (`N` / TopBar `[+Dir N]`):** Creating a directory inside the current folder inserts and reveals it immediately in the active tree without restarting `folio`.
- **Manual Refresh (`r` / `F5` / TopBar `[↻ r]`):** Forces a non-blocking rescan of the active pane at any time.
- **Local Filesystem Auto-Detection (`fs_watch.py`):** Polls local directories on a bounded non-blocking interval and refreshes automatically when files or folders change externally (skipping slow/offline network shares safely).

### Safe Reviewed File Operations

> **Safety invariants:** `folio` never overwrites existing files silently, never executes permanent `rm`, and never invokes shell interpolation on filenames.

- **Multi-Select Across Every Pane (`Space`, `Shift+↑↓`, `v`, `Ctrl+A`, `Ctrl/Shift+Click`):** Mark multiple files and folders across Workbench, Explorer Folders, Explorer Files, Root Finder hits, and Dual Pane B. `Space` toggles and advances down 1 row, `Shift+↑`/`↓` extends a range, `v` opens live Visual Range mode, `Ctrl+A` selects or deselects all visible items, and `Ctrl+Click`/`Shift+Click` support mouse multi-selection. Whenever items are marked, `KeyLegendBar` switches to a contextual batch-action bar (`c` Copy · `m` Move · `z` Zip · `D` Trash · `y` Paths · `s` Tool · `X` Clear).
- **Copy (`c`) & Move (`m`):** Opens a pre-flight review modal with disk free-space check, self-containment guard, remembered recent destinations per group (`Alt+1`–`Alt+3`), explicit collision policy (**`KEEP BOTH`** default, `SKIP`, or `OVERWRITE`), and a non-blocking worker with live progress and `Esc` cancel.
- **Zip & Extract (`z`):** Bundles marked or selected items atomically into a `.zip` archive, or extracts a selected `.zip` with **Zip Slip path-traversal protection**.
- **Reversible OS Trash (`D` / `Delete` → `f` / `Enter`):** Moves selected or marked items to the **Windows Recycle Bin** (`SHFileOperationW` with `FOF_ALLOWUNDO`) or **Linux Trash** (`gio trash` with XDG Trash fallback) behind a confirmation dialog. Confirm quickly with an adjacent different key (**`D` → `f`**, **`Delete` → `Enter`**, or **`y`** / **`Alt+D`**); pressing `D`, `Delete`, or `Space` again does nothing, and `Esc` or `n` cancels immediately.
- **Rename (`R`), New File (`n`), & New Folder (`N`):** Validates names against Windows-reserved device names and illegal NTFS characters, refuses sibling overwrites, and creates new files atomically (`O_CREAT | O_EXCL`) with the **exact literal filename and extension** you enter (never appends `.txt`).

---

## Built-in Bash Terminal Drawer, Colon Bar & Custom Tools (`` ` `` / `Ctrl+T` / `:` / `s`)

`folio` gives you a built-in Bash terminal and Bash-first command bar across Windows and Linux, with one-key PowerShell `$PROFILE` switching and full external tool support (zero shell-injection risk via single-pass POSIX/PowerShell single-quoted literal escaping).

### Slide-Up Bash Terminal Drawer (`` ` `` or `Ctrl+T`)

- **Cross-Platform Backend Detection (`bash_runner.py`):** On Windows, automatically prefers **Git Bash** (`ProgramFiles\Git\bin\bash.exe`, skipping System32/WindowsApps stubs) ahead of **WSL** (`wsl.exe --cd`), and uses native `bash` on Linux/macOS.
- **Hidden by Default, Zero Idle Chrome:** Press `` ` `` (outside inputs) or `Ctrl+T` (anywhere, including while typing) to slide up the responsive full-width drawer. CockpitConsole and expanded EventLog tuck cleanly while the drawer is open and restore automatically on `Esc` or `Ctrl+T`.
- **Synced Working Directory:** Seeds from your active pane directory and tracks `cd` via an `EXIT`-trap framed sentinel (`cd sub` automatically syncs Explorer or active Dual Pane B without stealing prompt focus).
- **Safe Placeholders, ANSI Streaming & Process Safety:**
  - Supports single-pass POSIX-quoted `{path}`, `{dir}`, `{name}`, `{stem}`, `{marked}`, `{marked[i]}` (WSL-path aware on WSL backends).
  - Streams SGR-sanitized truecolor ANSI output (stripping OSC 52, DCS, 8-bit CSI, and control escapes; `markup=False`) with bounded scrollback and batched UI updates.
  - Press `↑`/`↓` to browse persisted MRU command history (preserving unsent drafts), `Ctrl+C` to terminate the active process group cleanly (`taskkill /F /T` on Windows, `killpg` `SIGTERM→SIGKILL` on POSIX — never quits `folio`), `Alt+Y` to copy plain output, and `Alt+!` to suspend `folio` into fullscreen interactive Bash.

### Run an Ad-Hoc Command (`:`) & Switch Bash ↔ PowerShell (`Alt+B`)

1. Select a file, folder, or mark multiple items with `Space`.
2. Press `:` to open the ad-hoc command bar (`> `).
3. **Bash by default (`:BASH`):** When Bash is installed on the host, ad-hoc colon commands execute through Bash automatically (falling back cleanly to PowerShell on hosts without Bash).
4. Press **`Alt+B`** (or invoke **`Toggle command shell Bash / PowerShell`** via `Ctrl+P`) to switch persistently between **Bash** and **PowerShell (`$PROFILE`)** (`command_shell` in `bookmarks.json`).
5. Type a bare command/alias (`cat`, `my-s19-tool`) or inline placeholders (`grep -n RPM {path}`, `Get-FileHash {path} -Algorithm SHA256`).
6. Press `Alt+M` to toggle **`CAPTURE`** (view output in `CommandOutputModal`, copy with `Alt+Y`) vs. **`INTERACTIVE`** (suspend `folio` and run in the terminal), or `Alt+S` to save to `tools.json`.

Supported placeholders: `{path}`, `{dir}`, `{name}`, `{stem}`, `{marked}`, `{marked[0]}`, `{marked[1]}`.

### Save Reusable Tools (`s` and `tools.json`)

1. Press `s` to open the Tool Launcher modal.
2. Press `Alt+E` to create and open `%LOCALAPPDATA%\folio\tools.json` (or `~/.config/folio/tools.json` on Linux).
3. Add entries using `kind`: `"bash"`, `"pwsh_alias"`, `"ps1"`, or `"argv"`, and `mode`: `"capture"`, `"interactive"`, or `"detached"`.

```json
{
  "version": 1,
  "tools": [
    {
      "id": "ps-sha256",
      "label": "SHA-256 Hash (PowerShell)",
      "kind": "pwsh_alias",
      "mode": "capture",
      "scope": "file",
      "command": "Get-FileHash -Algorithm SHA256",
      "args": ["{path}"],
      "load_profile": false
    },
    {
      "id": "pack-release",
      "label": "Run Release Script (.ps1)",
      "kind": "ps1",
      "mode": "interactive",
      "scope": "folder",
      "command": "~/scripts/pack-release.ps1",
      "args": ["{path}"]
    }
  ]
}
```

---

## Shell `cd` Integration (`Q` and `ff`)

Press **`Q`** to exit `folio` and change your current shell directory to the selected folder (or parent folder of the selected file). Add the `ff` wrapper to your shell profile:

### PowerShell (`$PROFILE`)

```powershell
function ff {
    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        folio @args --cd-file $tmp
        $target = (Get-Content -Raw $tmp -ErrorAction SilentlyContinue)
        if ($target) { $target = $target.Trim() }
        if ($target -and (Test-Path -LiteralPath $target -PathType Container)) {
            Set-Location -LiteralPath $target
        }
    } finally {
        Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
    }
}
```

### Bash / Zsh (`~/.bashrc` or `~/.zshrc`)

```bash
ff() {
    local tmp target
    tmp="$(mktemp -t folio-cd.XXXXXX)"
    folio "$@" --cd-file "$tmp"
    target="$(cat "$tmp" 2>/dev/null || true)"
    rm -f "$tmp"
    if [ -n "$target" ] && [ -d "$target" ]; then
        cd "$target" || return
    fi
}
```

---

## Keymap Reference

| Category | Key | Action |
|---|---|---|
| **Modes** | `f` | Toggle **Workbench** and **Explorer** |
| **Smart Places** | `Ctrl+L` · `J` · `Alt+V` | Path Jump modal · Toggle Explorer Places rail · Jump to clipboard path |
| **History** | `Alt+←` / `Alt+→` · `Bksp` / `u` | Per-pane navigation Back / Forward · Go up to parent folder |
| **Dual Split** | `S` · `\` / `Alt+↑↓` | Toggle stacked Dual-Folder split · Switch active Pane A / Pane B |
| **Explorer** | `d` | Cycle drives and root anchors (`~`, `C:`, `D:`, `/`) |
| **Explorer** | `←` / `→` (`h` / `l`) | Glide up to parent / drill into folder (or into Files on a leaf) |
| **Explorer** | `Enter` | Open highlighted folder (or file's parent) in **Workbench** |
| **Search 2.0** | `/` · `Ctrl+F` · `Esc` | Unified Name filter / Root Finder · Inside-file Content search · Clear |
| **Search 2.0** | `Alt+R` · `Alt+E` · `F3` / `Shift+F3` | Toggle Regex mode + cheat strip · Insert `ext:` filter · Next / Prev match |
| **Root Finder** | `Alt+F` · `Alt+D` · `Alt+H` · `g` | Scope (`All`/`Dirs`) · `Fast`/`Deep` · Hidden · Reveal hit in Miller |
| **Bash Drawer** | `` ` `` · `Ctrl+T` · `Ctrl+C` | Toggle Bash Drawer · Cancel running Bash command (never quits app) |
| **Bash & Shell** | `Alt+Y` · `Alt+!` · `Alt+B` | Copy Bash output · Fullscreen interactive Bash · Toggle `:` Bash ↔ PowerShell |
| **Sorting** | `o` / `Shift+O` | Cycle sort for focused pane / opposite pane (Explorer) or tree |
| **Groups** | `[` / `]` · `1`–`9` · `p` · `Ctrl+G` | Switch group · Jump to pin · Pin/unpin · Assign group |
| **Navigation** | `Ctrl+O` · `a` · `Tab` | Workspace Hub (Smart Places & relink) · Open path · Cycle panes |
| **Quick Actions** | `y` · `e` · `x` · `!` · `s` · `:` | Copy path(s) · Open OS app · Reveal in FM · External shell · Tools · Ad-hoc cmd |
| **Multi-Select** | `Space` · `Shift+↑↓` · `v` · `Ctrl+A` · `X` | Mark+next · Range select · Visual mode · Select all · Clear queue (`Ctrl`/`Shift+Click` supported) |
| **Compare Tool** | `C` · `E` / `Ctrl+E` · `H` | Open Compare (folder/file/hex) · Export report (HTML/MD/CSV/Diff) · Toggle Hex diff |
| **Compare Nav** | `M` · `a`/`d`/`m`/`l`/`r`/`s` · `]`/`[` · `>`/`<` | Cycle `fast`/`quick_hash`/`exact` · Filter status · Next/Prev hunk · Copy row/hunk |
| **File Ops** | `c` · `m` · `z` · `D` / `Del` · `R` · `n` · `N` | Copy · Move · Zip/Extract · Trash (`f` / `↵` confirm) · Rename · New file (exact ext) · New folder (`[+Dir N]`) |
| **Appearance** | `t` · `b` · `w` · `l` · `r` / `F5` | Cycle palette (`Corgi`/`Darkside`/`Ledger`) · Bar style · Layout mode · Cockpit/Log · Refresh (`[↻ r]`) |
| **System** | `Ctrl+P` · `?` · `Q` · `q` | Command palette (portable fallback for Alt chords) · Keymap help · Quit & `cd` · Quit |

---

## Configuration & State (`FOLIO_HOME`)

`folio` stores local state as atomic JSON files (temp file + replace) in:

- **Windows:** `%LOCALAPPDATA%\folio\`
- **Linux / macOS:** `$XDG_CONFIG_HOME/folio/` (defaults to `~/.config/folio/`)
- **Override:** Set the `FOLIO_HOME` environment variable to isolate or relocate config files.

| File | Contents |
|---|---|
| `bookmarks.json` | Schema v2 store: grouped `[1]`–`[9]` pins, recent roots, frecency counts, dismissed Smart Places, archive state, recent Copy/Move destinations, MRU command history, and UI preferences (`palette`, `bar_form`, `sort_mode`, `active_group`, `explorer_folder_sort`, `explorer_file_sort`, `layout_mode`, `dual_pane_b_path`, `dual_pane_b_sort`, `command_shell`). |
| `tools.json` | Optional user-defined Bash commands (`kind: "bash"`), PowerShell aliases, `.ps1` scripts, and external CLI/GUI tools. |

`folio` makes **zero network calls** and collects **zero telemetry**.

---

## Architecture (`src/folio/`)

```text
src/folio/
├── models.py            # Entry tree model, instant filter, sibling sort, MarkedQueue
├── fs_safe.py           # Non-blocking access probing, TTL PathHealthCache & UNC/reparse guards
├── fs_watch.py          # Non-blocking local filesystem change auto-detection poller
├── places.py            # Zero-config Smart Places discovery (Quick Access, OneDrive, Git, clipboard)
├── bookmarks.py         # Atomic schema v2 JSON persistence for groups, hub, relink & preferences
├── scanner.py           # Symlink/reparse-safe background MetadataScanner with branch priority
├── explorer.py          # Lazy O(1)-dir Miller crawler, drive anchors & anti-hang BFS Root Finder
├── explorer_widgets.py  # MillerParentPane (with Places rail), MillerCurrentPane & ExplorerFilesFinderPane (with [RG] Match Drawer)
├── preview.py           # Bounded text head/tail, binary hex/strings & .zip manifest previewer
├── search.py            # Unified Search 2.0 (ext:, ReDoS-safe regex, rg fast-path, PDF/OOXML/hex & Match-Centered previews)
├── compare_folder.py    # Fast progressive folder compare engine (os.scandir, fast/quick_hash/exact BLAKE2b)
├── compare_file.py      # Bounded Patience+Myers text diff & windowed 64 KiB binary hex diff engine
├── compare_export.py    # Atomic 4-format compare exporters (offline HTML, Markdown, CSV, Unified .diff)
├── compare_widgets.py   # CompareHeaderBar ([E Export]), CompareFolderTable & CompareFileDiffView widgets
├── compare_screen.py    # Option A CompareScreen, ComparePickerModal, CompareExportModal & safe row/hunk sync modals
├── bash_runner.py       # Git Bash/WSL/POSIX detection, single-pass POSIX quoting, CWE-150 ANSI filter & EXIT-trap streaming runner
├── actions.py           # Cross-platform clipboard & argv-list-only OS handoff seams
├── fileops.py           # Pre-flight Copy/Move/Zip/Extract/Trash/Rename/Mkdir planner & worker
├── tools.py             # Bash-first & Windows PowerShell $PROFILE alias, .ps1 script & CLI tool runner
├── themes.py            # Corgi (default), Darkside, and Ledger semantic palettes & bar styles
├── widgets.py           # QuickDock (with Drives strip), FolioTree, SecondaryFolderPane, DossierInspector, CockpitConsole, BashDrawer, EventLog & KeyLegendBar
├── op_modals.py         # PathJumpModal, Review modals, Workspace Hub, Tool Launcher, Output Viewer & HelpModal
└── app.py               # FolioApp controller, keybindings, Command Palette & CLI entry point
```

---

## Development & Testing

Install development dependencies and run the full test suite (729 unit and Textual Pilot integration tests across 33 files):

```bash
pip install -e ".[dev]"
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [SECURITY.md](SECURITY.md) for contribution guidelines, release history, and security reporting.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 jav201.
