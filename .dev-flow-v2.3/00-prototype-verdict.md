# folio v2.3 Plugin Seam & S19 Inspector — Locked Round 8 Prototype Verdict

- **Base Decision:** Option A (Classic Workbench Inspector modal)
- **Dossier Preview Style:** Option A (compact) — Segments + occupancy bars + Top ASCII + Head sample + `[I Inspect]` chip
- **ASCII & HEX Search Surface:** Option B — Top Flash Heatmap + Master Hit Table + Live Hit Lens + Multi-Line Unified Query List
- **Nearby Address List Workflow:** Option A — Stacked Nearby Region Cards (all target/resolved addresses visible at once, `±N` bytes)
- **Entrypoint & Export:** `I` key + Dossier `[I Inspect]` chip + Command Palette (no export yet)
- **Plugin Seam Scope:** `folio.plugins` seam in `folio` (`v2.3` Phase 1) + S19 plugin registered inside `s19_app` (`Phase 2`)

## Locked Multi-Line Unified Query Notation (Design 1 — Phase 2 `s19_app` Plugin)

Every non-empty line is one independent rule `[prefix:]pattern [# optional label]`; blank lines and `# full-line comments` are ignored. Inline 1-row cheat strip + `?` notation guide mandatory during search.

- Plain ASCII (default or `txt:` / `t:`): literal substring across decoded bytes (use `t:` when literal text starts with a reserved prefix or contains `#`).
- ASCII Glob (`glob:` / `g:`): `?` single printable char, `*` bounded run inside printable ASCII.
- ASCII Regex (`re:` / `r:`, case-sensitive `re!:` / `r!:`): ReDoS-guarded regex over decoded ASCII runs.
- Hex Bytes (`hex:` / `h:`): spaces ignored, `??` byte wildcards across decoded contiguous bytes (crossing S-record boundaries).
- Memory Address (`addr:` or `0x` / `0X`, underscores allowed): pins address on Flash Heatmap and creates a Stacked Nearby Region Card (`OK` / `GAP` / `OVERLAP`).
- A2L Label (`a2l:` / `a:`, supports `*`/`?` glob): resolves variable(s) in attached `.a2l` (`parse_a2l_file` + `a2l_cache`), reads decoded bytes, and creates a Stacked Nearby Region Card labeled with the symbol.
