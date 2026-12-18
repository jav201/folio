<p align="center">
  <img src="docs/assets/folio-logo.gif" width="152" alt="folio animated pixel-art logo — a running amber folder wearing glasses" />
</p>

<h1 align="center">folio</h1>

<p align="center">
  <strong>The terminal file manager that never hangs on network drives — browse, search, compare, and script from one window.</strong>
</p>

<p align="center">
  <sub>Windows-first (Git Bash, PowerShell, SharePoint/SMB safe, Recycle Bin) with full Linux support · Zero external diff tools · Zero telemetry</sub>
</p>

<p align="center">
  <a href="https://github.com/jav201/folio/actions/workflows/ci.yml"><img src="https://github.com/jav201/folio/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3776ab?style=flat" alt="Python 3.12+" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ff8a2b?style=flat" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux-6ec6f5?style=flat" alt="Windows and Linux" />
  <a href="docs/FOLIO-QUICK-GUIDE.pdf"><img src="https://img.shields.io/badge/Quick%20Guide-PDF-e06d1f?style=flat" alt="Quick Guide PDF" /></a>
</p>

<p align="center">
  <img src="docs/assets/folio-hero.gif" width="880" alt="folio Hero animation — replacing frozen Windows Explorer, WinMerge, and scattered terminals with one fast Corgi terminal workbench" />
</p>

---

## Why `folio`?

| Everyday friction | What `folio` does instead |
|---|---|
| **Windows Explorer freezes** on offline SMB shares or SharePoint mirrors | Non-blocking access probe + TTL health cache dims unreachable folders (`OFFLINE`) and skips them at `0 ms` |
| **Can't install WinMerge or Beyond Compare** on locked-down machines | Built-in progressive Folder Compare (`fast` / `quick_hash` / `exact`), Side-by-Side text + `64 KiB` windowed Hex diff, and atomic offline **HTML / MD / CSV / `.diff`** export (`C`, `E`) |
| **Window-hopping** between Explorer, `rg`, PowerShell, and Git Bash | Slide-up **Bash Terminal Drawer** (`` ` `` / `Ctrl+T`) synced to your active folder, **Dual-Folder Split** (`S`), and **Unified Search 2.0** (`/` · `Ctrl+F` · `ext:` · regex) |
| **Clunky copy prompts** and trees that collapse on every folder switch | Instant clipboard staging (`c` / `m` / `v` or `Ctrl+C`/`X`/`V`), 5-way multi-select, persistent folder expansion, and local filesystem auto-refresh |
| **Blind previews** on domain-specific engineering files | Zero-config **`folio.plugins`** entry-point seam — highlight a file for rich Dossier previews and press `I` to launch full plugin screens (e.g. [`folio-a2l`](https://github.com/jav201/folio-a2l)) |
| **Cramped terminals or wasted 1440p monitors** | Automatic **Big-Screen Cockpit Mode** (`≥ 145` cols), `Alt+Z` pane zoom, and **15 built-in palettes** (5 theme languages × Dark / Light / High-Contrast) |

> **Safety invariants:** `folio` never overwrites files silently, never executes permanent `rm` (always reversible OS Recycle Bin / Trash behind confirmation), never interpolates filenames into a shell, and makes **zero network calls**.

---

## Walkthrough

<p align="center">
  <img src="docs/assets/folio-walkthrough.gif" width="880" alt="folio 5-act living-screencast walkthrough — Zero-Hang Miller Explorer, Unified Search 2.0, Compare and HTML Export, Dual Split with Synced Bash Drawer, and Plugins with Corgi to Light Ledger theme switch" />
</p>

1. **Zero-Hang Miller Explorer (`f` · `J` · `Ctrl+L`)** — Lazy `O(1)` directory crawling across drives (`d`), Smart Places (pins, Quick Access, OneDrive, Git repos, clipboard path), and instant auto-skip over offline SMB/SharePoint locks.
2. **Unified Search 2.0 (`/` · `Ctrl+F` · `Alt+E` · `Alt+R` · `F3`)** — Filter names or search inside text, code, `.pdf`, `.docx`/`.xlsx`/`.pptx`, and binary strings with `ripgrep` streaming, ReDoS-guarded regex, and Match-Centered Dossier excerpts.
3. **Fast Compare & 4-Format Export (`C` · `H` · `E`)** — Compare folders, source files, and huge binaries in constant memory, sync rows or hunks safely (`>`/`<`), and export standalone offline HTML, Markdown, CSV, or Unified `.diff` reports.
4. **Dual-Folder Split & Synced Bash Drawer (`S` · `` ` `` · `c` / `v`)** — Keep Pane A and Pane B open together with instant clipboard copy/cut/paste, or slide up Git Bash / WSL / native Bash synced directly to your current folder.
5. **Plugins & 15 Themes (`I` · `t` · `Alt+T` · `Alt+Z`)** — Extend `folio` cleanly with standalone plugins (like [`folio-a2l`](https://github.com/jav201/folio-a2l) for ASAP2 `.a2l` + `.s19`/`.hex` calibration dumps) and switch live between Corgi, Darkside, Ledger, Workbench, and Blueprint across Dark, Light, and High-Contrast polarities.

<details>
<summary>Static high-resolution screenshots (Workbench, Explorer, 1440p Cockpit, Search 2.0, Compare, Bash Drawer)</summary>

<br>

- **Workbench (`QuickDock` · `FolioTree` · `Dossier`):** ![Workbench](docs/assets/workbench.png)
- **3-Column Miller Explorer:** ![Explorer](docs/assets/explorer-miller.png)
- **Big-Screen 1440p Cockpit Mode (`w` · `l`):** ![Cockpit](docs/assets/cockpit-1440p.png)
- **Dual-Folder Split (`S` · `\`):** ![Dual Split](docs/assets/dual-folder-split.png)
- **Unified Search 2.0 (`/` · `Ctrl+F`):** ![Search 2.0](docs/assets/search-v2.png)
- **Slide-Up Bash Terminal Drawer (`` ` `` · `Ctrl+T`):** ![Bash Drawer](docs/assets/bash-drawer.png)
- **Folder Compare (`C`), Side-by-Side / Hex Diff (`H`), and Export Modal (`E`):**
  ![Compare Folder](docs/assets/compare-folder.png)
  ![Compare Diff](docs/assets/compare-file-diff.png)
  ![Compare Export](docs/assets/compare-export-modal.png)
- **Smart Places, Path Jump (`Ctrl+L`), and Root Finder (`/`):**
  ![Path Jump](docs/assets/path-jump.png)
  ![Places Rail](docs/assets/places-rail.png)
  ![Root Finder](docs/assets/root-finder.png)

</details>

---

## Quick Start

**Requirements:** Python `3.12+` · Windows 10/11 or Linux · any truecolor terminal (`Windows Terminal`, `GNOME Terminal`, `Alacritty`, `WezTerm`, `Kitty`; recommended `≥ 120×34`, `≥ 145×36` for auto-Cockpit).

### Install

```bash
# Directly from GitHub
pip install "git+https://github.com/jav201/folio.git"
```

Or from a local checkout / downloaded ZIP:

```bash
git clone https://github.com/jav201/folio.git
cd folio
pip install -e .
```

### Launch

```bash
folio                       # Open last folder (or cwd) in Workbench
folio /path/to/project      # Open a specific folder in Workbench
folio --explore             # Launch directly in 3-column Miller Explorer
folio --explore D:\Projects # Launch Miller Explorer at a specific root
folio --layout compact      # Override Big-Screen auto-activation (auto | big | compact)
```

### First-Minute Flow

1. Press `f` to toggle **Workbench** ↔ **Explorer**, or `Ctrl+L` to fuzzy-jump via **Smart Places** (`Alt+V` jumps straight to a copied path).
2. Press `/` to filter filenames or `Ctrl+F` to search inside files (`ext:c,a2l`, `Alt+R` regex, `F3` next match).
3. Copy or cut with `c` / `m` (or `Ctrl+C` / `Ctrl+X`), navigate anywhere (or open Dual Split with `S`), and paste with `v` (`Ctrl+V`).
4. Mark two folders or files with `Space` and press `C` to open **Compare** (`H` toggles Hex diff, `E` exports HTML/MD/CSV/`.diff`).
5. Press `` ` `` or `Ctrl+T` for the synced **Bash Drawer** (`Alt+B` toggles `:` between Bash and PowerShell `$PROFILE`).
6. Press `t` / `Alt+T` to switch themes & polarity, `Alt+Z` to zoom the active pane, `?` for full Help, or `Ctrl+P` for the Command Palette.

---

## Plugins (`folio.plugins`)

`folio` discovers installed plugins automatically via Python's standard `folio.plugins` entry-point group — zero config edits, zero startup overhead on non-matching files, and full fault isolation.

- **[`folio-a2l`](https://github.com/jav201/folio-a2l)** — Standalone ASAP2 (`.a2l`) analyzer & Motorola S-record / Intel HEX (`.s19`, `.hex`) calibration pairing plugin with Braille Spatial Atlas Dossier previews, full interactive TUI inspector (`I`), and offline HTML/MD/CSV/JSON report exports:

```bash
pip install "git+https://github.com/jav201/folio-a2l.git"
```

---

## Shell `cd` Integration (`Q` and `ff`)

Press **`Q`** to exit `folio` and `cd` your active shell into the highlighted folder. Add `ff` to your profile:

<details>
<summary>PowerShell (<code>$PROFILE</code>) and Bash / Zsh (<code>~/.bashrc</code> · <code>~/.zshrc</code>) wrappers</summary>

#### PowerShell (`$PROFILE`)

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

#### Bash / Zsh (`~/.bashrc` or `~/.zshrc`)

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

</details>

---

## Reference

> **Printable Desk Guide:** Open or download the 4-page quick reference directly in GitHub: **[docs/FOLIO-QUICK-GUIDE.pdf](docs/FOLIO-QUICK-GUIDE.pdf)**.

<details>
<summary>Complete Keymap Reference (<code>?</code> inside <code>folio</code>)</summary>

| Category | Key | Action |
|---|---|---|
| **Modes & Layout** | `f` · `S` · `\` / `Alt+↑↓` · `Alt+Z` | Workbench ↔ Explorer · Dual-Folder Split · Switch Pane A/B · Zoom active pane |
| **Smart Places** | `Ctrl+L` · `J` · `Alt+V` · `Ctrl+O` | Path Jump modal · Explorer Places rail · Jump to clipboard path · Workspace Hub |
| **History & Drives** | `Alt+←` / `Alt+→` · `Bksp` · `d` | Per-pane Back / Forward · Parent folder · Cycle drives (`~`, `C:`, `D:`, `/`) |
| **Explorer Glide** | `←` / `→` (`h` / `l`) · `Enter` | Parent / drill into folder · Open in Workbench |
| **Search 2.0** | `/` · `Ctrl+F` · `Alt+E` · `Alt+R` · `F3` / `Shift+F3` | Name filter / Root Finder · Content search · `ext:` filter · Regex · Next / Prev hit |
| **Root Finder** | `Alt+F` · `Alt+D` · `Alt+H` · `g` | Scope (`All`/`Dirs`) · `Fast`/`Deep` · Hidden · Reveal hit in Miller |
| **Clipboard & Ops** | `c`/`Ctrl+C` · `m`/`Ctrl+X` · `v`/`Ctrl+V` · `z` | Copy · Cut · Paste · Zip / Extract (Zip Slip safe) |
| **File & Dir Ops** | `D`/`Del` · `R` · `n` · `N` · `r`/`F5`/`Ctrl+R` | Trash (`f`/`↵` confirm) · Rename · New file · New folder · Manual refresh |
| **Multi-Select** | `Space` · `Shift+↑↓` · `v` · `Ctrl+A` · `X` | Mark+next · Range select · Visual range · Select all · Clear queue |
| **Compare Tool** | `C` · `H` · `E`/`Ctrl+E` · `M` · `]`/`[` · `>`/`<` | Open Compare · Toggle Hex diff · Export report · Cycle hash mode · Hunks · Safe sync |
| **Bash & Tools** | `` ` `` / `Ctrl+T` · `:` · `Alt+B` · `Alt+Y` · `Alt+!` · `s` | Bash Drawer · Ad-hoc command · Toggle Bash ↔ PowerShell · Copy output · Full Bash · Saved tools |
| **Quick Actions** | `y` · `e` · `x` · `!` · `I` | Copy path(s) · Open OS app · Reveal in FM · External shell · Plugin Inspector |
| **Groups & Sort** | `[` / `]` · `1`–`9` · `p` · `Ctrl+G` · `o` / `O` | Switch group · Jump pin · Pin/unpin · Assign group · Sort focused / opposite pane |
| **Appearance** | `t` · `Alt+T` · `b` · `w` · `l` | Cycle theme (5 languages) · Polarity (`Dark`/`Light`/`HC`) · Bar style · Cockpit · Console/Log |
| **System** | `Ctrl+P` · `?` · `Esc` · `Q` · `q` | Command Palette · Complete Keymap Help · Back/Close · Quit & `cd` · Quit |

</details>

<details>
<summary>Configuration, State (<code>FOLIO_HOME</code>) &amp; Custom Tools (<code>tools.json</code>)</summary>

`folio` stores atomic JSON state in `%LOCALAPPDATA%\folio\` (Windows) or `$XDG_CONFIG_HOME/folio/` (Linux; override with `FOLIO_HOME`):

- **`bookmarks.json`:** Grouped `[1]`–`[9]` pins, recent roots, frecency counts, archive/relink state, MRU command history, and UI preferences (`palette`, `layout_mode`, `sort_mode`, `command_shell`, Dual Pane B path/sort).
- **`tools.json`:** Reusable Bash (`kind: "bash"`), PowerShell alias (`"pwsh_alias"`), `.ps1` script (`"ps1"`), or external binary (`"argv"`) tools launched with `s` (`Alt+E` opens the file). Supported safe single-pass placeholders: `{path}`, `{dir}`, `{name}`, `{stem}`, `{marked}`, `{marked[0]}`, `{marked[1]}`.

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
    }
  ]
}
```

</details>

<details>
<summary>Architecture (<code>src/folio/</code> — 25 modules)</summary>

```text
src/folio/
├── models.py            # Entry tree model, persistent expansion, instant filter, MarkedQueue
├── fs_safe.py           # Non-blocking access probing, TTL PathHealthCache, SharePoint/UNC/reparse guards
├── fs_watch.py          # Non-blocking local filesystem change auto-detection poller
├── places.py            # Zero-config Smart Places discovery (Quick Access, OneDrive, Git, clipboard)
├── bookmarks.py         # Atomic schema v2 JSON persistence for groups, hub, relink & preferences
├── scanner.py           # Symlink/reparse-safe background MetadataScanner with branch priority
├── explorer.py          # Lazy O(1)-dir Miller crawler, drive anchors & anti-hang BFS Root Finder
├── explorer_widgets.py  # MillerParentPane (Places rail), MillerCurrentPane & ExplorerFilesFinderPane
├── preview.py           # Bounded text head/tail, binary hex/strings & .zip manifest previewer
├── plugins.py           # Fault-isolated folio.plugins v1 entry-point loader & preview/screen seam
├── search.py            # Unified Search 2.0 (ext:, ReDoS-safe regex, rg fast-path, PDF/OOXML/hex)
├── compare_folder.py    # Fast progressive folder compare (os.scandir, fast/quick_hash/exact BLAKE2b)
├── compare_file.py      # Bounded Patience+Myers text diff & constant-memory 64 KiB windowed hex diff
├── compare_export.py    # Atomic 4-format compare exporters (offline HTML, Markdown, CSV, Unified .diff)
├── compare_widgets.py   # CompareHeaderBar, CompareFolderTable & CompareFileDiffView widgets
├── compare_screen.py    # CompareScreen, ComparePickerModal, CompareExportModal & safe sync modals
├── bash_runner.py       # Git Bash/WSL/POSIX detection, POSIX quoting, CWE-150 ANSI filter & EXIT-trap cwd sync
├── actions.py           # Cross-platform clipboard & argv-list-only OS handoff seams
├── fileops.py           # Clipboard staging & Copy/Move/Zip/Extract/Trash/Rename/Mkdir planner & worker
├── tools.py             # Bash-first & Windows PowerShell $PROFILE alias, .ps1 & CLI tool runner
├── themes.py            # 5×3 theme engine (Corgi, Darkside, Ledger, Workbench, Blueprint × Dark/Light/HC)
├── widgets.py           # QuickDock, FolioTree, SecondaryFolderPane, DossierInspector, CockpitConsole, BashDrawer
├── op_modals.py         # PathJumpModal, Review modals, Workspace Hub, Tool Launcher, Output Viewer & HelpModal
└── app.py               # FolioApp controller, keybindings, Command Palette & CLI entry point
```

</details>

---

## Development & Testing

```bash
pip install -e ".[dev]"
pytest -v   # 1,098 unit & Textual Pilot tests across 43 files
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [SECURITY.md](SECURITY.md).

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 jav201.
