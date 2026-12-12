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

`folio` targets **Windows first** (Win32 UTF-16 clipboard, Win32 Recycle Bin, `\\?\` extended paths, `explorer.exe /select`, `wt.exe -d`, Windows PowerShell `$PROFILE` aliases, and 1-cell Windows Terminal glyphs) with full **Linux / POSIX** support (`wl-copy`/`xclip`/`xsel`, `gio`/XDG Trash, `xdg-open`, `$TERMINAL`).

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

---

## Core Terminology

`folio` uses one consistent term for each interface component:

| Term | Meaning |
|---|---|
| **Workbench** | The default 3-pane workspace (`QuickDock` + recursive `FolioTree` + `Dossier`) for deep inspection and file actions. |
| **Explorer** | The 3-column Miller browser (`Parent` + `Current Folders` + `Live Files`) for lazy disk traversal and folder curation. Press `f` to toggle. |
| **QuickDock** | The left rail in Workbench that holds `[1]`–`[9]` pinned folders for the active group, other groups, recent roots, and the `Marked Queue`. |
| **Dossier** | The right pane in Workbench that shows quick-action chips, format-profile bars, `.zip` manifests, and bounded file previews. |
| **Marked Queue** | A cross-folder staging list of items marked with `Space`. Marked items stay queued when you switch folders or modes. |
| **Root Finder** | The cancellable breadth-first search bar (`/`) inside Explorer that searches under the current root folder. |
| **Group** | A named collection of up to 9 pinned folders (`[1]`–`[9]`). All folders start in `General` until you create or assign a group with `Ctrl+G`. |
| **Cockpit Mode** | The wide-screen (`≥ 145` cols) layout that opens a 4-pane Explorer with `Live Dossier`, a 3-pane Root Finder, `ultra` Workbench columns, and a docked 7-row `CockpitConsole` (toggle `w` / collapse `l`). |
| **Dual-Folder Split** | The stacked top/bottom split (`S`) that keeps two folders open at once (**Pane A** on top, **Pane B** on bottom) with bidirectional Copy/Move/Zip auto-targeting (`\` or `Alt+↑/↓` switches panes). |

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
2. In **Explorer**, press `d` to cycle drives or root anchors (`~`, `C:`, `D:`, `/`).
3. Press `↑`/`↓` to highlight a folder and inspect its files immediately in the right pane.
4. Press `→` to drill into a folder (or enter the right Files pane on a leaf folder) and `←` to step back up.
5. Press `p` to pin the highlighted folder into the active group, or `Ctrl+G` to assign it to a named group.
6. Press `/` to search under the current root folder, then press `g` to reveal a hit in Miller or `Enter` to open it in **Workbench**.
7. Press `?` at any time to open the color-coded **Keymap Reference**.

---

## Key Capabilities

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
- **Instant Filter (`/`) & Background Content Search (`Ctrl+F`):**
  - `/` filters file and folder names in real time and auto-expands matching branches.
  - `Ctrl+F` searches text/source/S19/HEX files, binary ASCII & UTF-16LE strings, and stdlib OOXML documents (`.docx`, `.xlsx`, `.pptx`) in a background thread, surfacing match excerpts inline.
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

### Safe Reviewed File Operations

> **Safety invariants:** `folio` never overwrites existing files silently, never executes permanent `rm`, and never invokes shell interpolation on filenames.

- **Multi-Select Across Every Pane (`Space`, `Shift+↑↓`, `v`, `Ctrl+A`, `Ctrl/Shift+Click`):** Mark multiple files and folders across Workbench, Explorer Folders, Explorer Files, Root Finder hits, and Dual Pane B. `Space` toggles and advances down 1 row, `Shift+↑`/`↓` extends a range, `v` opens live Visual Range mode, `Ctrl+A` selects or deselects all visible items, and `Ctrl+Click`/`Shift+Click` support mouse multi-selection. Whenever items are marked, `KeyLegendBar` switches to a contextual batch-action bar (`c` Copy · `m` Move · `z` Zip · `D` Trash · `y` Paths · `s` Tool · `X` Clear).
- **Copy (`c`) & Move (`m`):** Opens a pre-flight review modal with disk free-space check, self-containment guard, remembered recent destinations per group (`Alt+1`–`Alt+3`), explicit collision policy (**`KEEP BOTH`** default, `SKIP`, or `OVERWRITE`), and a non-blocking worker with live progress and `Esc` cancel.
- **Zip & Extract (`z`):** Bundles marked or selected items atomically into a `.zip` archive, or extracts a selected `.zip` with **Zip Slip path-traversal protection**.
- **Reversible OS Trash (`D` / `Delete` → `f` / `Enter`):** Moves selected or marked items to the **Windows Recycle Bin** (`SHFileOperationW` with `FOF_ALLOWUNDO`) or **Linux Trash** (`gio trash` with XDG Trash fallback) behind a confirmation dialog. Confirm quickly with an adjacent different key (**`D` → `f`**, **`Delete` → `Enter`**, or **`y`** / **`Alt+D`**); pressing `D`, `Delete`, or `Space` again does nothing, and `Esc` or `n` cancels immediately.
- **Rename (`R`), New File (`n`), & New Folder (`N`):** Validates names against Windows-reserved device names and illegal NTFS characters, refuses sibling overwrites, and creates new files atomically (`O_CREAT | O_EXCL`) with the **exact literal filename and extension** you enter (never appends `.txt`).

---

## Custom Tools & Windows PowerShell Integration (`s` / `:`)

`folio` integrates directly with Windows PowerShell scripts, `$PROFILE` aliases, and external CLI/GUI tools without shell-injection risk (all PowerShell path arguments use single-quoted literal escaping).

### Run an Ad-Hoc PowerShell Command (`:`)

1. Select a file, folder, or mark multiple items with `Space`.
2. Press `:` to open the ad-hoc PowerShell bar (`> `).
3. Type a `$PROFILE` alias or inline command:
   - Bare alias: `my-s19-tool` (automatically appends single-quoted selected or marked paths).
   - Inline placeholders: `Get-FileHash {path} -Algorithm SHA256` or `my-script -Out {dir} {marked}`.
4. Press `Alt+M` to toggle **`CAPTURE`** (view output in `CommandOutputModal`, copy with `Alt+Y`) vs. **`INTERACTIVE`** (suspend `folio` and run in the terminal).
5. Press `Alt+S` to promote any command from the 12-item MRU history into `tools.json`.

Supported placeholders: `{path}`, `{dir}`, `{name}`, `{stem}`, `{marked}`, `{marked[0]}`, `{marked[1]}`.

### Save Reusable Tools (`s` and `tools.json`)

1. Press `s` to open the Tool Launcher modal.
2. Press `Alt+E` to create and open `%LOCALAPPDATA%\folio\tools.json` (or `~/.config/folio/tools.json` on Linux).
3. Add entries using `kind`: `"pwsh_alias"`, `"ps1"`, or `"argv"`, and `mode`: `"capture"`, `"interactive"`, or `"detached"`.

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
| **Dual Split** | `S` · `\` / `Alt+↑↓` | Toggle stacked Dual-Folder split · Switch active Pane A / Pane B |
| **Explorer** | `d` | Cycle drives and root anchors (`~`, `C:`, `D:`, `/`) |
| **Explorer** | `←` / `→` (`h` / `l`) | Glide up to parent / drill into folder (or into Files on a leaf) |
| **Explorer** | `Enter` | Open highlighted folder (or file's parent) in **Workbench** |
| **Root Finder** | `/` · `Esc` | Start Root Finder under current root · Clear Finder |
| **Root Finder** | `Alt+F` · `Alt+D` · `Alt+H` | Toggle scope (`All`/`Dirs`) · Toggle `Fast`/`Deep` · Toggle hidden |
| **Root Finder** | `g` | Reveal highlighted Finder hit in Miller columns |
| **Sorting** | `o` / `Shift+O` | Cycle sort for focused pane / opposite pane (Explorer) or tree |
| **Groups** | `[` / `]` · `1`–`9` · `p` · `Ctrl+G` | Switch group · Jump to pin · Pin/unpin · Assign group |
| **Navigation** | `Ctrl+O` · `a` · `Bksp` / `u` · `Tab` | Workspace Hub · Open path · Parent folder · Cycle panes |
| **Search** | `/` · `Ctrl+F` | Instant filename filter (Workbench) · Content search |
| **Quick Actions** | `y` · `e` · `x` · `!` · `s` · `:` | Copy path(s) · Open OS app · Reveal in FM · Terminal · Tools · PS cmd |
| **Multi-Select** | `Space` · `Shift+↑↓` · `v` · `Ctrl+A` · `X` | Mark+next · Range select · Visual mode · Select all · Clear queue (`Ctrl`/`Shift+Click` supported) |
| **File Ops** | `c` · `m` · `z` · `D` / `Del` · `R` · `n` · `N` | Copy · Move · Zip/Extract · Trash (`f` / `↵` confirm) · Rename · New file (exact ext) · New folder |
| **Appearance** | `t` · `b` · `w` · `l` · `r` | Cycle palette (`Corgi`/`Darkside`/`Ledger`) · Bar style · Layout mode · Cockpit/Log · Rescan |
| **System** | `Ctrl+P` · `?` · `Q` · `q` | Command palette · Keymap help · Quit & `cd` · Quit |

---

## Configuration & State (`FOLIO_HOME`)

`folio` stores local state as atomic JSON files (temp file + replace) in:

- **Windows:** `%LOCALAPPDATA%\folio\`
- **Linux / macOS:** `$XDG_CONFIG_HOME/folio/` (defaults to `~/.config/folio/`)
- **Override:** Set the `FOLIO_HOME` environment variable to isolate or relocate config files.

| File | Contents |
|---|---|
| `bookmarks.json` | Schema v2 store: grouped `[1]`–`[9]` pins, recent roots, frecency counts, archive state, recent Copy/Move destinations, MRU PowerShell history, and UI preferences (`palette`, `bar_form`, `sort_mode`, `active_group`, `explorer_folder_sort`, `explorer_file_sort`, `layout_mode`, `dual_pane_b_path`, `dual_pane_b_sort`). |
| `tools.json` | Optional user-defined PowerShell aliases, `.ps1` scripts, and external CLI/GUI tools. |

`folio` makes **zero network calls** and collects **zero telemetry**.

---

## Architecture (`src/folio/`)

```text
src/folio/
├── models.py            # Entry tree model, instant filter, sibling sort, MarkedQueue
├── bookmarks.py         # Atomic schema v2 JSON persistence for groups, hub & preferences
├── scanner.py           # Symlink/reparse-safe background MetadataScanner with branch priority
├── explorer.py          # Lazy O(1)-dir Miller crawler, drive anchors & anti-hang BFS Root Finder
├── explorer_widgets.py  # Option 3 MillerParentPane, MillerCurrentPane & ExplorerFilesFinderPane
├── preview.py           # Bounded text head/tail, binary hex/strings & .zip manifest previewer
├── search.py            # Background streaming content search (text, binary ASCII/UTF-16LE, OOXML)
├── actions.py           # Cross-platform clipboard & argv-list-only OS handoff seams
├── fileops.py           # Pre-flight Copy/Move/Zip/Extract/Trash/Rename/Mkdir planner & worker
├── tools.py             # Windows PowerShell $PROFILE alias, .ps1 script & CLI tool runner
├── themes.py            # Corgi (default), Darkside, and Ledger semantic palettes & bar styles
├── widgets.py           # QuickDock, FolioTree, SecondaryFolderPane, DossierInspector, CockpitConsole, EventLog & KeyLegendBar
├── op_modals.py         # Review modals, Workspace Hub, Tool Launcher, Output Viewer & HelpModal
└── app.py               # FolioApp controller, keybindings, Command Palette & CLI entry point
```

---

## Development & Testing

Install development dependencies and run the full test suite (113 unit and Textual Pilot integration tests):

```bash
pip install -e ".[dev]"
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [SECURITY.md](SECURITY.md) for contribution guidelines, release history, and security reporting.

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 jav201.
