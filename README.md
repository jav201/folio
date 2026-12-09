# folio

Keyboard-first terminal file & folder workbench for quick access, inspection, and safe actions.

**Status:** Private repo · baseline imported from `archive-survey` · `/tui-design` layout & economy redesign in progress.

## Target Scope

- **Platform:** Windows-first (Win32 clipboard, `\\?\` paths, Windows Terminal glyph discipline), with full Linux/POSIX secondary support.
- **Core workflows:**
  - Persisted quick-access bookmarks & multi-project roots
  - Instant `/` filename/path filtering + optional content search
  - Live file & folder inspection (metadata, format profile, streaming head/tail text & hex preview)
  - Fast actions: 1-key copy path(s) (selected or marked), open in OS / editor / terminal, and pre-reviewed safe copy / move / rename / new folder with collision handling.

## Quick Run (Baseline Prototype)

```bash
python prototype.py --project /path/to/folder
```

## Prototype UI Redesign Round

See `prototypes/ui-redesign/` for the competing `/tui-design` layout variants, real VTE terminal captures, and the interactive HTML decision board.
