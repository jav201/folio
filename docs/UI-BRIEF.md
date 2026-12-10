# folio — `/tui-design` Written Brief & State Inventory

## 1. Written Design Brief

```text
SUBJECT   folio — keyboard-first terminal file & folder workbench for quick access,
          inspection, and safe actions across heterogeneous project folders.
JOB       In the first 10 seconds: jump to a pinned/recent project folder, locate a
          file or subfolder via instant `/` filename filter (or optional content search),
          preview its head/tail/hex or metadata, and execute a 1-key action (copy path,
          open in OS/editor/terminal, or stage safe copy/move/rename).
POSTURE   Operated workbench — continuous keyboard-driven use at 120x34–160x44
          reference windows, degrading honestly to 80x24 narrow terminals.
GAP       Baseline archive-survey spends 41%–58% of vertical height on chrome/empty
          context panels, disables 6/6 core actions on real folders, lacks persisted
          bookmarks and instant filename filtering, and hides primary keys from Footer.
DEPTH     Backends to wire incrementally after UI verdict:
          - Async MetadataScanner (existing, symlink-safe, branch-prioritized)
          - Persisted bookmarks/projects JSON store + opt-in viewer history (existing)
          - Cross-platform clipboard (Win32 primary + Linux wl-copy/xclip/OSC 52)
          - OS quick-open seam (os.startfile / explorer / xdg-open / $EDITOR / shell)
          - Streaming head/tail + hex file previewer + optional content search
          - Reviewed safe file mutations (copy/move/rename/mkdir + collision policy)
FIXED     Windows-first (Win32 clipboard, \\?\ long paths, narrow 1-cell WT glyphs);
          Linux secondary; Textual 8.2.8 + Rich 15.0.0; C-17 markup=False safety;
          non-destructive defaults (KEEP BOTH on collision, zero silent overwrites);
          single bounded EventLog (no stacked toasts).
LATITUDE  Break the mould on layout & chrome economy while retaining proven palette
          disciplines (Corgi, Darkside, Ledger) and density bars.
LANGUAGE  Three competing visual languages & structures tested in Round 1:
          - Variant A (Station Bench): Corgi (graphite + orange, dark), braille bars
          - Variant B (Folio Rail): Darkside (black + blue-action, dark), eighth-block bars
          - Variant C (Ledger Twin-Deck): Ledger (warm paper + navy, light), hairline bars
```

## 2. Unasked-For Proposals (High-Leverage Improvements)

1. **Instant `/` filename filter vs. `Ctrl+F` deep content search:** Never block `/` on content indexing. Typing `/` should immediately filter visible names/paths on any real folder, while deeper content search is an explicit opt-in lens.
2. **Multi-folder Marked Staging Queue (Variant B) / Dual-Pane Target (Variant C):** Eliminates typing long Windows destination paths during copy/move operations.
3. **1-key OS Handoff Triad (`e` Open file · `x` Open folder in Explorer/FM · `!` Open shell here):** Bridges the gap between terminal navigation and external Windows/Linux tools.

*(Scope-shrink drop order if needed: drop viewer-usage sparklines first, then optional deep Office/PDF indexing; keep bookmarks, instant filter, preview, clipboard, OS handoff, and safe copy/move.)*

## 3. State Inventory (Mandatory Before Implementation)

| Surface | States | Designed in Round 1 Prototype? |
|---|---|---|
| **Root / Bookmarks** | `populated`, `empty (no folder)`, `scanning (partial)`, `offline/missing root` | `populated`, `scanning` shown; `empty`/`offline` unvalidated until Inc 2 |
| **Tree / File List** | `browsing`, `filtered (matches)`, `filtered (0 hits)`, `marked (N items)`, `denied/error entry` | `browsing`, `filtered`, `marked`, `denied` covered |
| **Inspector / Preview** | `folder profile`, `text head+tail`, `binary hex+strings`, `unreadable/encrypted`, `narrow modal/toggle` | `folder`, `binary hex`, `text head+tail`, `narrow` covered |
| **Operations** | `review modal (clean)`, `review modal (collision KEEP BOTH)`, `executing progress`, `partial failure` | `review modal (collision)` covered; `executing`/`partial` deferred to Inc 5 |
| **Event Log** | `1-row collapsed latest`, `expanded history (l)`, `warning/error severity` | `collapsed latest` covered |

## 4. Round 1 Coverage Envelope

Every variant (`A`, `B`, `C`) is captured at pinned sizes **`120×34`** (reference workbench) and **`80×24`** (narrow ceiling) across **4 scenes**:

1. `browse` — Typical populated project folder (`EV_MOTOR_2026`), cursor on `calibration/`, showing bookmarks, density bars, and inspector / target deck.
2. `file_preview` — Cursor on `firmware/image.bin` (binary hex preview) and/or `calibration/calibration.a2l` (source preview) with quick-action affordances visible.
3. `filter` — Instant `/` filter active (`torque`) narrowing tree rows live with match count and badge.
4. `operation` — Safe Copy/Move pre-flight modal over 3 marked files with 1 collision (`KEEP BOTH`).

Coordinates not captured here (`empty` first-run, `scanning` mid-flight, `settings`, `expanded log`) are marked **unvalidated** and will be verified in their owning increments.

## 5. Round 1 Operator Verdict (2026-12-09)

- **Selected recombination:** **Variant B (`Folio Rail`) layout** + **Variant A (`Corgi`) color palette**.
- **Commitments locked for implementation:**
  - Layout: 1-row full-path breadcrumb + 1-row instant `/` filter bar; persistent 22-col left Quick-Access Dock (`PINNED FOLDERS [1]–[9]`, `RECENT ROOTS`, cross-folder `MARKED QUEUE`, auto-hides `<106` cols); adaptive non-wrapping center file table; right Live Dossier Inspector with 2×3 quick-action chips + streaming head/tail/hex preview; 1-row bounded `l LOG` + crisp `Footer`.
  - Palette: **Corgi** dark default (`#0D0D0D` ground, `#1A1A1A` panel, `#FF8A3D` functional orange accent, `#5CB8E4` data/source), with Darkside and Ledger switchable via `t`.
  - Density bars: `block` (`█▉▊░`) default from Variant B, cycleable (`block` / `braille` / `line`) via `b`.

