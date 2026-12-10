# folio

Keyboard-first terminal file & folder workbench for quick access, inspection, and safe actions.

Built with [Textual](https://textual.textualize.io/) (8.2.8) and [Rich](https://rich.readthedocs.io/) (15.0.0) using the **Folio Rail** layout + **Corgi** default palette (`Darkside` and `Ledger` switchable live via `t`). Designed **Windows-first** (Win32 `CF_UNICODETEXT` clipboard, `\\?\` extended paths, `explorer.exe /select`, `wt.exe -d`, Windows Terminal 1-cell glyph discipline) with full **Linux / POSIX** secondary support (`wl-copy`/`xclip`/`xsel`, `xdg-open`, `$TERMINAL`/`cosmic-term`).

## What It Does

- **Option 3 Miller Explorer & Root Finder (`f` toggle or `folio --explore`):**
  - 3-column lazy Miller folder crawler (`Parent` │ `Current Folders` with drive/root chips `~`/`C:`/`D:`/`/` via `d` │ `Live Files` table) with zero indentation drift at any depth, `←`/`→` horizontal glide (leaf folders hand off straight to Files), inline `★ Group` badges, and direct `p` / `Ctrl+G` / `[` / `]` pinning & grouping.
  - **Cancellable Wide `74%` Root Finder (`/`):** Anchors on the current root folder (`26%` left) and streams matches across a wide `74%` results drawer with `Alt+F` (`FOLDERS+FILES` ↔ `FOLDERS ONLY`), `Alt+D` (`FAST` vs. `DEEP` safety budget), `Alt+H` (hidden/ignored dirs), same-filesystem mount protection (never hangs on FUSE/remote mounts like `gdrive` or `/proc`), `g` reveal in Miller, and `Enter` open in Workbench.
  - **Independent Pane-Aware Sorting (`o` / `Shift+O` / Clickable Headers):** Separate persisted sort modes for Folders (`A-Z` / `Z-A` / `REC↓` / `★PIN`), Files (`A-Z` / `Z-A` / `REC↓` / `SIZE↓` / `TYPE` with clickable `NAME`/`TYPE`/`SIZE`/`MODIFIED` headers), and Finder hits (`RANK` / `A-Z` / `SIZE↓`).
- **Grouped Quick-Access Dock (`[` / `]`, `1`–`9`, `p`, `Ctrl+G`, `Ctrl+O`):** Interactive keyboard + mouse Dock with opt-in named folder groups (`◀ WORK (1/2) ▶`, flat `"General"` by default), independent `[1]–[9]` slots per group, red `!` offline badges with **`Alt+L` Relink**, group rename (`Alt+R` / `Ctrl+P`) & safe delete-to-General (`Ctrl+P`), a frecency-ranked **`Ctrl+O` Workspace Hub** (`#group` filter + `Alt+A` Archive/Restore), and a cross-folder **Marked Queue** that persists while you switch roots.
- **Instant Filter (`/`) + Background Content Search (`Ctrl+F`):**
  - `/` filters file and folder names immediately as you type (auto-expanding matching branches).
  - `Ctrl+F` runs a bounded, non-blocking streaming literal search across text/source/S19/HEX, binary ASCII & UTF-16LE strings, and stdlib OOXML (`.docx`/`.xlsx`/`.pptx`) — surfacing match evidence excerpts inline and reporting unsupported/denied files honestly.
- **Live Dossier Inspector:** Balanced 2×3 quick-action chips, per-folder format profile bars (`block` / `braille` / `line` via `b`), and bounded streaming previews (16 KiB head + 8 KiB tail for text, hex + printable strings for binaries, **`.zip` archive manifest inspection**, honest encrypted PDF / symlink detection).
- **1-Key Quick Actions & Safe Reviewed File Ops:**
  - `y` copy selected or all marked paths to clipboard · `e` open file with OS handler · `x` reveal in Explorer / file manager · `!` open terminal in folder · `s` **Send To / Run Tool & PowerShell Scripts** (`FOLIO_HOME/tools.json` + ad-hoc `> my-alias` with `$PROFILE` loaded) · `Q` quit & `cd` current shell into selected folder.
  - `c` Copy / `m` Move open a non-blocking pre-flight review modal with live destination input, **remembered recent destinations per group (`Alt+1..3`)**, disk free-space check, self-containment guard, live progress + `Esc` cancel, and explicit collision policy (**`KEEP BOTH`** default — zero silent overwrites).
  - `z` **Zip / Extract** bundles marked or selected items atomically into a `.zip` (with `KEEP BOTH` + remembered targets), or safely extracts a selected `.zip` with **Zip Slip path-traversal protection** and live progress.
  - `D` **Safe OS Trash** moves selected/marked items to the Windows Recycle Bin (`FOF_ALLOWUNDO`) or Linux Trash (`gio` / XDG) behind confirmation — never permanent `rm`.
  - `R` Rename and `N` New Folder validate names and refuse sibling overwrites.
- **Persistent Preferences & Tight Screen Economy:** Remembers your palette, bar style, sort order, and active group automatically across launches while keeping `11.8%` overhead at `120×34` (`30` workspace rows) and `16.7%` at `80×24` (`20` workspace rows), enforced by `pytest` + `/tui-design` static/runtime gates.

## Install & Run

Requires Python 3.12+.

```bash
pip install -e .
folio [optional/path/to/folder]
folio --explore [optional/path/to/folder]   # Launch directly in Miller Explorer mode
```

Or run directly from source:

```bash
PYTHONPATH=src python -m folio.app /path/to/folder
```

### Shell `cd` Integration (`ff` wrapper)

Press **`Q`** inside `folio` to quit and `cd` your current shell directly into the selected folder (or parent folder of the selected file).

**PowerShell (`$PROFILE`):**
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

**Bash / Zsh (`~/.bashrc` or `~/.zshrc`):**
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

### Custom Tools & Ad-Hoc Windows PowerShell Commands (`s` / `:` / `tools.json`)

- Press **`:`** to open the **Ad-Hoc PowerShell Command Bar** (`> `) with your `$PROFILE` loaded, MRU command history (last 12 commands), inline `{path}` / `{dir}` / `{name}` / `{stem}` / `{marked}` single-quoted placeholders, `Alt+M` (`CAPTURE` vs `INTERACTIVE`), and **`Alt+S`** to promote any ad-hoc command straight into `tools.json`:
  - Bare alias: `: my-s19-tool` → automatically appends single-quoted selected/marked path(s).
  - Inline pipeline: `: Get-Content {path} -Tail 40` or `: my-script -Out {dir} {marked}`.
- Press **`s`** on any file, folder, or marked queue to pick from auto-detected tools (`VS Code`, `s19_app`, `agy`, `claude`, `PowerShell`) and your saved `FOLIO_HOME/tools.json` entries (`Alt+E` creates and opens a starter file).

Example `%LOCALAPPDATA%\folio\tools.json`:
```json
{
  "version": 1,
  "tools": [
    {
      "id": "my-s19-parser",
      "label": "Run my-s19 alias (PowerShell $PROFILE)",
      "kind": "pwsh_alias",
      "mode": "capture",
      "scope": "file",
      "extensions": [".s19", ".hex"],
      "command": "my-s19",
      "args": ["{marked}"],
      "load_profile": true
    },
    {
      "id": "pack-release",
      "label": "Run release script (.ps1)",
      "kind": "ps1",
      "mode": "interactive",
      "scope": "folder",
      "command": "~/scripts/pack-release.ps1",
      "args": ["{path}"]
    }
  ]
}
```

## Keymap

| Key | Action |
|---|---|
| `f` · `d` · `Alt+F` · `Alt+D` · `Alt+H` · `g` | Toggle Workbench/Explorer · Cycle drives/roots · Finder scope · Fast/Deep cap · Hidden/ignored · Reveal Finder hit |
| `↑/↓` or `j/k` · `←/→` · `g/G` · `Bksp` / `u` | Move cursor · Collapse/Expand or Miller glide · Top/Bottom · Parent folder (`..`) |
| `[` / `]` · `1`–`9` · `p` · `Ctrl+G` · `Ctrl+O` · `a` | Switch group · Jump to group pin · Pin/Unpin · Assign group · Workspace Hub · Open folder |
| `/` · `Ctrl+F` · `Esc` | Instant filter (Workbench) / Root Finder (Explorer) · Content search · Clear / Back |
| `Space` · `X` | Mark/unmark item in cross-folder queue · Clear queue |
| `y` · `e` · `x` · `!` · `s` · `:` | Copy path(s) · Open · Explorer/FM · Shell · Tools · Ad-hoc PowerShell cmd |
| `c` · `m` · `z` · `D` · `R` · `N` | Copy · Move · Zip / Extract `.zip` · OS Trash · Rename · New folder |
| `o` / `O` · `b` · `t` · `r` · `l` | Sort focused / other pane (Explorer) or tree · Bar style · Palette · Rescan · Event log |
| `Ctrl+P` · `?` · `Q` · `q` | Command palette · Full keymap · Quit & `cd` here · Quit |

## Architecture (`src/folio/`)

- `models.py` — `Entry` tree model, instant filter, sibling sort, suffix rollups, `MarkedQueue`
- `bookmarks.py` — Atomic JSON store for pinned folders & recent roots (`%LOCALAPPDATA%\folio\bookmarks.json` / `~/.config/folio/bookmarks.json`, `FOLIO_HOME` override)
- `scanner.py` — Symlink/reparse-safe threaded `MetadataScanner` with branch priority
- `actions.py` — Cross-platform clipboard & argv-list-only OS handoff seams
- `preview.py` — Streaming bounded text head/tail & binary hex/strings previewer
- `fileops.py` & `op_modals.py` — Pre-flight Copy/Move/Zip/Extract/Trash/Rename/Mkdir planner, executor, and modals
- `tools.py` — Windows PowerShell-first external tool, `.ps1` script & `$PROFILE` alias runner (`FOLIO_HOME/tools.json`)
- `search.py` — Background streaming literal search (text, binary ASCII/UTF-16LE, stdlib OOXML)
- `explorer.py` & `explorer_widgets.py` — Lazy O(1)-directory Miller crawler, Windows/POSIX drive anchors, anti-hang BFS Root Finder, and Option 3 Miller widgets
- `themes.py`, `widgets.py`, `app.py` — Corgi/Darkside/Ledger palettes, Folio Rail widgets, and `FolioApp`

## Testing & Verification

```bash
env -u NO_COLOR pytest -v
```

### Windows PowerShell Smoke-Test Checklist (`v1.1.0`)

After cloning on Windows (`git clone https://github.com/jav201/folio.git && cd folio && pip install -e .`):

1. **CLI & Shell `cd` (`ff`):** Add the PowerShell `ff` function above to `$PROFILE`, run `ff`, step up with `Backspace`, enter a subfolder, press `Q` → confirm your shell lands in that folder.
2. **Miller Explorer & Root Finder (`f` / `--explore`):** Press `f` → press `d` to cycle `~`, `C:\`, `D:\` (instant via `GetLogicalDrives()` bitmask) → glide with `←`/`→`, press `o` / `Shift+O` to sort folders (`★PIN`/`REC↓`) and files (`SIZE↓`/`TYPE`) independently → press `/` to search under a root (`Alt+F` folders-only, `Alt+D` deep, `g` reveal, `p` pin, `Enter` open in Workbench).
3. **Win32 Clipboard & OS Handoff:** Select a file → press `y` (paste into Notepad to verify UTF-16 clipboard), `x` (opens Explorer with file selected), `!` (opens Windows Terminal in folder).
4. **Interactive Dock & Groups:** Press `p` + `Ctrl+G` to create a second group, `Shift+Tab` into Dock (`↑↓`/`Enter`/`←→`), `Ctrl+O` Hub (`Alt+A` Archive, `Alt+L` Relink, `Alt+R` Rename group).
5. **Safe Ops & Recycle Bin:** Mark 2 files with `Space` → `z` create `.zip` → clear (`X`) → preview `.zip` manifest → `z` extract → press `D` on a scratch file and confirm it lands in the **Windows Recycle Bin**.
6. **Ad-Hoc PowerShell (`:`):** Press `:` → type `Get-FileHash {path} -Algorithm SHA256` or one of your `$PROFILE` aliases → verify output in `CommandOutputModal` (`Alt+Y` copies output, `Alt+S` saves into `%LOCALAPPDATA%\folio\tools.json`).

See [docs/BACKLOG.md](docs/BACKLOG.md) for delivery history and post-v1 ideas.
