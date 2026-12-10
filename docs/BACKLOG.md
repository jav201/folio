# folio — Product Backlog & Evolution Roadmap

Canonical backlog for `folio` (`jav201/folio`). Kept lean, ordered by value, and guarded by the `/tui-design` screen-economy and ease-of-use constraints (`docs/UI-BRIEF.md`).

---

## Active Delivery Track (Finish v1 Daily Driver)

- [x] **Inc 0–1:** Private repo `jav201/folio` + Round 1 `/tui-design` 3-variant real VTE prototype & decision board (`Variant B Folio Rail layout + Variant A Corgi palette` selected).
- [x] **Inc 2:** Headless core (`models.py`, `bookmarks.py`, `scanner.py`, `actions.py`) + 20 unit tests (`6e0ef8f`).
- [x] **Inc 3:** Variant B (`Folio Rail`) + `Corgi` TUI shell (`themes.py`, `preview.py`, `widgets.py`, `app.py`) + `folio` CLI entry point + Pilot / `tui_lint` / `tui_audit` + real VTE verification (`87f2ea6`).
- [x] **Inc 4:** Pre-flight safe file operations: Copy (`c`), Move (`m`), Rename (`R`), New Folder (`N`) with destination picker, `KEEP BOTH` collision policy, self-copy guard, and partial-failure reporting (`c62a2d5`).
- [x] **Inc 5:** Optional background `Ctrl+F` content search (text/source/S19/HEX, binary ASCII/UTF-16LE strings, stdlib OOXML `.docx`/`.xlsx`/`.pptx`) + match excerpts + updated `README.md`. *(Legacy root `prototype.py` files retained until operator approves deletion.)*
- [x] **Inc 6:** Round 2 **Option 1** implementation (`BL-01` + `BL-02` + `BL-03`): schema v2 backward-compatible `BookmarkStore` with named groups (`[`/`]`, `Ctrl+G`), 9 pins per group, offline `!` badges, `Archive` group, frecency-ranked `Ctrl+O` `FuzzyWorkspaceHubModal` (`#group` filter + `Alt+A` archive/restore), and remembered recent Copy/Move destinations (`Alt+1..3`).
- [x] **Inc 7:** Shell `cd` handoff (`Q` / `--cd-file` + PowerShell & bash/zsh `ff` wrappers), persisted UI preferences (`palette`, `bar_form`, `sort_mode`, `active_group`), and non-blocking Copy/Move background worker with live progress & cooperative `Esc` cancel (`BL-03b`).
- [x] **Inc 8:** Zip workflow (`z` create `.zip` atomically + Zip-Slip-safe extract), `.zip` manifest preview in Dossier, and reversible OS Trash (`D` -> Windows Recycle Bin `FOF_ALLOWUNDO` / Linux `gio` / XDG Trash).
- [x] **Inc 9:** Configurable **"Send To / Run Tool & PowerShell Scripts"** (`s`, `FOLIO_HOME/tools.json`): first-class Windows PowerShell `$PROFILE` alias/function runner (`pwsh_alias` with single-quoted literal escaping), `.ps1` scripts, direct `argv` tools, auto-detected built-ins, ad-hoc `> my-alias` mode (`Alt+M` capture/interactive), and `CommandOutputModal` (`Alt+Y` copy output).
- [x] **Inc 10:** First-class **Ad-Hoc PowerShell Command Bar (`:`)**: direct `:` entry into `> ` mode, inline `{path}`/`{dir}`/`{name}`/`{stem}`/`{marked}` single-quoted placeholder expansion (without duplicating args), persisted MRU ad-hoc command history (last 12), and 1-key `Alt+S` promotion directly into `FOLIO_HOME/tools.json`.
- [x] **Inc 11:** Full `/tui-design` usability & visual remediation pass: color-coded responsive 2-col/1-col scrollable `HelpModal` (`?`), interactive keyboard+mouse `QuickDock` with always-visible group/folder cues, `Backspace`/`u` parent-folder (`..`) navigation, context-aware width-tiered `KeyLegendBar`, C-17 Rich `Text` option fix in `ToolLauncherModal`/`FuzzyWorkspaceHubModal`, live `↑`/`↓` + highlight in modal inputs, and 12-frame real GNOME VTE verification.
- [x] **Inc 12 (`BL-01b`):** Group management (`rename_group`, `delete_group` migrating safely back to `General`) and interactive `Alt+L` **Relink** for offline (`!`) or moved roots inside `Ctrl+O` Workspace Hub (`Alt+R` rename group, `Ctrl+P` Command Palette entries).
- [x] **Inc 13 (`v1.0.0` Release):** Retired the 6 legacy root baseline scripts from `jav201/folio` (leaving `legacy baseline` untouched), bumped package to `v1.0.0`, installed editable `folio` CLI in `venv`, added Windows PowerShell smoke-test checklist to `README.md`, merged to `main`, and tagged `v1.0.0`.
- [x] **Stage 0 & Inc 14–15 (`v1.1.0` Option 3 Miller Explorer & Root Finder):** Round 3 `/tui-design` 3-variant real VTE prototype (`Option 3 Miller Crawler` selected), pure-Python lazy O(1)-directory crawler & Windows/POSIX anchor engine (`explorer.py`), and production 3-column Miller Explorer + wide `74%` streaming Root Finder (`explorer_widgets.py`, `f` toggle, `--explore` CLI flag).
- [x] **Inc 16 (Finder Efficiency & Anti-Hang):** Same-filesystem guard (`st_dev` skips FUSE/remote & POSIX virtual mounts), Fast vs. Deep (`Alt+D`) safety budgets with honest `stop_reason`, time-throttled streaming (`≤8 msg/s`) + targeted refresh, zero-`relpath` hot loop, basename-participation relevance filter, and expanded build/cache/bare-git ignore set (`~` 4.05 s FUSE hang → 326 ms).
- [x] **Inc 17 (Independent Explorer Sorting):** Pane-aware `o` / `Shift+O` and clickable header sort switchers for Folders (`A-Z` / `Z-A` / `REC↓` / `★PIN`), Files (`A-Z` / `Z-A` / `REC↓` / `SIZE↓` / `TYPE`), and Finder hits (`RANK` / `A-Z` / `SIZE↓`), persisted independently in `bookmarks.json`.
- [x] **Inc 18 (`v1.1.0` Release):** Bumped `pyproject.toml` to `1.1.0`, updated `README.md` and `docs/BACKLOG.md`, reinstalled editable `folio-1.1.0`, verified `79/79` pytest + strict `tui_lint` / `tui_audit`, merged `feat/v1.1-explorer` → `main`, tagged `v1.1.0`, and pushed to `origin`.

---

## Backlog — Remaining Carry-Overs & Future Enhancements

> **Round 2 verdict (2026-12-09):** Selected **Option 1** (`[`/`]` Group Switcher in Dock + `Ctrl+O` Frecency Workspace Hub + Remembered Recent Destinations). Core `BL-01`, `BL-02`, and `BL-03` shipped in **Inc 6**; remaining follow-ups below:

### BL-01b · Group Management Polish *(Shipped in Inc 12)*
- Rename or delete a group cleanly (migrating members safely back to `General`) and interactive `Alt+L` **Relink** inside `Ctrl+O` Hub for offline (`!`) roots.

### BL-02b · Usage-Informed File Surfacing (Opt-In)
- Optionally wire `usage.py` (opt-in local viewer-open history) if per-file open sparklines are ever needed alongside folder frecency.

### BL-03b · Async Progress for Multi-GB Transfers *(Shipped in Inc 7)*
- Copy/Move runs on a background worker thread with live progress status + cooperative `Esc` cancel (including mid-directory copy).

### BL-05 · Configurable "Send To / Run Tool & Scripts" *(Shipped in Inc 9)*
- Live via `s` (`FOLIO_HOME/tools.json` + ad-hoc `> alias` PowerShell `$PROFILE` runner + `detached`/`capture`/`interactive` modes).

### BL-04 · Engineering & Platform Carry-Overs
- **Real Windows host smoke test:** Run the 2-minute Windows PowerShell checklist in `README.md` on a real Windows box (`CF_UNICODETEXT` clipboard, Recycle Bin, `explorer.exe /select`, `wt.exe -d`, `ff` wrapper, `:` `$PROFILE` aliases).
- **Module size hygiene:** Consider splitting `apply_directory_update` out of `src/folio/scanner.py` if scanner grows further.
- **Legacy cleanup:** Retired the 6 legacy root baseline scripts in `jav201/folio` (`v1.0.0`); original `legacy baseline` folder left untouched on disk.

---

## Design Guardrail for All Backlog Items

Every item in `BL-01`..`BL-03` must preserve the core ease-of-use contract before shipping:
1. **No chrome tax regression:** Keep vertical overhead `≤20%` at `120×34` and `80×24`.
2. **10-second flow intact:** Open `folio` → jump/filter → preview/act must remain 1–3 keystrokes with zero mandatory setup.
3. **Prototype before wiring UI:** Run a quick `/tui-design` capture check before adding new dock modes or modals.
