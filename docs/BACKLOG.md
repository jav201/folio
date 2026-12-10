# folio — Product Backlog & Evolution Roadmap

Canonical backlog for `folio` (`jav201/folio`). Kept lean, ordered by value, and guarded by the `/tui-design` screen-economy and ease-of-use constraints (`docs/UI-BRIEF.md`).

---

## Active Delivery Track (Finish v1 Daily Driver)

- [x] **Inc 0–1:** Private repo `jav201/folio` + Round 1 `/tui-design` 3-variant real VTE prototype & decision board (`Variant B Folio Rail layout + Variant A Corgi palette` selected).
- [x] **Inc 2:** Headless core (`models.py`, `bookmarks.py`, `scanner.py`, `actions.py`) + 20 unit tests (`6e0ef8f`).
- [x] **Inc 3:** Variant B (`Folio Rail`) + `Corgi` TUI shell (`themes.py`, `preview.py`, `widgets.py`, `app.py`) + `folio` CLI entry point + Pilot / `tui_lint` / `tui_audit` + real VTE verification (`87f2ea6`).
- [x] **Inc 4:** Pre-flight safe file operations: Copy (`c`), Move (`m`), Rename (`R`), New Folder (`N`) with destination picker, `KEEP BOTH` collision policy, self-copy guard, and partial-failure reporting (`c62a2d5`).
- [x] **Inc 5:** Optional background `Ctrl+F` content search (text/source/S19/HEX, binary ASCII/UTF-16LE strings, stdlib OOXML `.docx`/`.xlsx`/`.pptx`) + match excerpts + updated `README.md`. *(Legacy root `prototype.py` files retained until operator approves deletion.)*

---

## Backlog — Evolution with Long-Term Use & Folder Grouping

> **Operator note (2026-12-09):** The screen-economy work is solid, but we have not yet worked through how `folio` evolves after weeks/months of real daily use — including grouping folders cleanly without losing ease of use.

### BL-01 · Lightweight Folder Grouping / Collections (Zero-Ceremony Default)
- **Problem:** A flat `[1]–[9]` pinned list works for 4 folders, but breaks down once an operator tracks 15–40 folders across work, consulting clients, personal repos, and archives.
- **Ideas to evaluate (prototype-first via `/tui-design`):**
  - Optional named groups/workspaces (e.g. `Work`, `Clients`, `Repos`, `Archive`) persisted in `bookmarks.json` (schema v2, backward-compatible with v1).
  - **Zero-ceremony rule:** Starts completely flat until the user creates a group; grouping is opt-in, never required on first run.
  - Fast switching: collapsible group headers in the left Quick-Access Dock OR a 1-key group switcher (`[` `]` / `G`) so `[1]–[9]` slot keys stay 1-key fast inside the active group.
  - Support pinning a folder into a group with one key (`p`), plus moving/renaming groups cleanly.

### BL-02 · How the Workspace Evolves Over Months of Use (Decay, Archiving & Hygiene)
- **Problem:** Over time, recents churn, projects finish, drives disconnect, and folders get moved or renamed — turning a fast launcher into a stale list.
- **Capabilities to design:**
  - **Stale / offline root handling:** Detect missing or disconnected roots (`offline` badge in dock) without deleting the bookmark; offer 1-key **Relink** or **Remove**.
  - **Active vs. Archived projects:** One-key **Archive** for completed projects (hides them from the active dock while keeping them searchable via `Ctrl+O`).
  - **Frecency-ranked `Ctrl+O` Fuzzy Switcher:** Once total folders exceed `[1]–[9]`, a fast fuzzy modal across *all* groups, archived roots, and frequent subfolders keeps any jump under 2 seconds.
  - **Usage-informed surfacing (opt-in):** Reuse/evolve `usage.py` (opt-in local store) so frequently visited folders/files can surface in a compact "Frequent" section without cluttering the tree.

### BL-03 · Repeating Action Workflows (Recent Destinations & Folder Pairs)
- **Problem:** File management in real life repeats the same flows (e.g. `incoming/` → `releases/2026/`, `Downloads/` → `client-X/docs/`).
- **Capabilities to design:**
  - **Recent Destinations memory:** Remember the last N copy/move target folders (globally and per active group) as 1-key picks inside `OperationReviewModal`.
  - **Optional Quick Target Pair (`p` / target slot):** Let a group or bookmark define a default target folder (borrowing the best half of Variant C's zero-typing transfer flow without giving up Variant B's inspector!).

### BL-04 · Engineering & Platform Carry-Overs
- **Real Windows host smoke test:** Verify Win32 `CF_UNICODETEXT` clipboard, `explorer.exe /select`, `wt.exe -d`, and Windows Terminal glyph rendering on a real Windows box once Inc 3–4 land.
- **Module size hygiene:** Consider splitting `apply_directory_update` out of `src/folio/scanner.py` (currently 350 lines) if scanner grows further.
- **Legacy cleanup:** Once Inc 3–5 replace all capabilities of `/path/to/user/kimi/archive-survey` (`prototype.py`), confirm retiring `prototype.py` and the old `kimi/archive-survey` folder.

---

## Design Guardrail for All Backlog Items

Every item in `BL-01`..`BL-03` must preserve the core ease-of-use contract before shipping:
1. **No chrome tax regression:** Keep vertical overhead `≤20%` at `120×34` and `80×24`.
2. **10-second flow intact:** Open `folio` → jump/filter → preview/act must remain 1–3 keystrokes with zero mandatory setup.
3. **Prototype before wiring UI:** Run a quick `/tui-design` capture check before adding new dock modes or modals.
