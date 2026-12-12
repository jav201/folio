# Rulings — inc-4

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow/inc-4/01-requirements.md`, `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-4 | E3 | BLOCKER | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-5 | E3 | MAJOR | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-6 | E3 | MAJOR | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-7 | E3 | MAJOR | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-8 | E3 | MAJOR | fixed | `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md` |
| F-9 | E3 | MINOR | fixed | `.dev-flow/inc-4/01-requirements.md`, `.dev-flow/inc-4/graph.md` |
| F-10 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc4_ui.py` |
| F-11 | E5 | MAJOR | fixed | `src/folio/explorer_widgets.py`, `tests/test_inc4_ui.py` |
| F-12 | E5 | MAJOR | fixed | `src/folio/app.py`, `.dev-flow/inc-4/interfaces.md`, `.dev-flow/inc-4/graph.md`, `tests/test_inc4_ui.py` |
| F-13 | E5 | MAJOR | fixed | `src/folio/app.py`, `tests/test_inc4_ui.py` |
| F-14 | E5 | MINOR | fixed | `src/folio/app.py`, `tests/test_inc4_ui.py` |
| F-15 | E5 | MAJOR | fixed | `tests/test_inc4_ui.py` |
| F-16 | E5 | MINOR | fixed | `src/folio/op_modals.py`, `tests/test_inc4_ui.py` |
| F-17 | E5 | MAJOR | fixed | `src/folio/explorer_widgets.py`, `src/folio/app.py`, `tests/test_inc4_ui.py` |

## Notes

- **F-1 (BLOCKER, fixed):** Unified `FuzzyWorkspaceHubModal` row selection through `_highlighted_entry()` backed by `_visible_entries` (fixing `_highlighted_path()` & `Enter` on `#auto` Smart Places), added `action_rename_group` guard to `R-HUB-002`, and hardened `FolioApp.open_folder_in_active_pane` to validate strictly (`is_valid_path_input -> _cached_health_state -> safe_is_dir -> safe_resolve -> probe_dir_access`) and route via `_active_nav_pane()` (`pane_b -> explorer -> workbench`).
- **F-2 (BLOCKER, fixed):** Specified narrow `<96` col `refresh_surfaces()` showing `#explorer-parent` at `width: 100%` when `explorer_places_rail` is `True`, closing cleanly on `J` toggle-off, `Esc` (`action_escape_back`), `explorer_jump_to_dir`, narrow `Tab`, and exiting Explorer, restoring focus to `#explorer-center`.
- **F-3 (BLOCKER, fixed):** Specified deterministic height budgeting in `MillerParentPane.render()` reserving `DRIVES & MOUNTS` rows alongside `★ RECOMMENDED (AUTO)` and `[CLIPBOARD]` with independent `_window_slice` and `line_y < h` clamping (preserving `test_inc1_ui.py:594-606`).
- **F-4 (BLOCKER, fixed):** Specified a real width-aware `_pack_chips(pairs, max_w)` packer in `KeyLegendBar`, prioritized Explorer chips fitting `content_w` at `80x24`/`104x24`/`120x34`, and exempted focused Places Rail `#explorer-parent` from the `marked_n > 0` override.
- **F-5 (MAJOR, fixed):** Added shared `_sync_places_cursor(items)` helper, pinned clamping (not wrapping) for `explorer_move_parent` including `Home`/`End`, and clarified root `J` behavior + legend label.
- **F-6 (MAJOR, fixed):** Added shared `_cached_health_state(path)` with UNC trailing-slash fallback, in-memory pinned/dismissed filtering in `explorer_places_rail_items()`, strict validation order across pin/activate/clipboard/Hub, and `ARCHIVE_GROUP -> DEFAULT_GROUP` + `_dispatch_pin_health_refresh()` parity in `explorer_pin_selected_place()`.
- **F-7 (MAJOR, fixed):** Scoped `_refresh_clipboard_jump_path()` to Explorer entry, `J` toggle ON, `action_rescan`, and `on_mount` ONLY when `view_mode == "explorer"` (avoiding desktop clipboard leaks on Workbench startup), pinned clean `action_jump_clipboard_path` recompute/clear semantics, and aligned `Alt+V` description.
- **F-8 (MAJOR, fixed):** Mandated `_single_line` + `Rich.Text` across all Hub & Places Rail fields, deduplicated `Alt+G` cycle against `"Auto"` group collision, locked `#modal-buttons` at 5 buttons for `80x24` safety, and filtered `dismissed_places` in Hub `_rebuild()`.
- **F-9 (MINOR, fixed):** Added missing slice functions/nodes/entities (`action_activate_row`, `_highlighted_path`, `action_rename_group`, `refresh_surfaces`, `action_escape_back`, `dismiss_smart_place`, `open_folder_in_active_pane`, `[Data: FolioApp.clipboard_jump_path]`) and restricted `KEYMAP_SECTIONS` to `FolioApp` actions.
- **E2 Extraction Report:** Reviewed `.dev-flow/inc-4/extract/diff-report.md` (82 marks from `inc-1..3`, 180 real calls, 0 parse failures, 84 notation-level findings). Zero semantic drift or rework needed in prior increments.
- **F-10 (E5 MAJOR, impl, fixed):** Clamped `cur_idx >= n` to `n` (and upper bounds in fallback loops) in `_step_accessible_places_index` so stepping `Up` after the rail shrinks can never raise `IndexError`.
- **F-11 (E5 MAJOR, impl, fixed):** Resolved `MillerParentPane.on_click` against live `app.explorer_places_rail_items()` by `(kind, norm_key(path))` instead of stale integer `item_idx`, silently ignoring vanished or newly inaccessible rows.
- **F-12 (E5 MAJOR, design-gap, fixed):** Reset `explorer_places_rail = False` in `_step_nav_history` (Explorer branch), `explorer_glide_up`, and narrow `< 96` `_focus_pane_a_widget` (`S`/`\` dual split) so keyboard focus never lands on a hidden `#explorer-center`; updated `.dev-flow/inc-4/interfaces.md` and `graph.md`.
- **F-13 (E5 MAJOR, impl, fixed):** Wrapped `bookmarks.dismiss_place` and `bookmarks.restore_dismissed_places` in `try/except (BookmarkStorageError, OSError)` with sanitized warning logs so unwritable bookmark storage never crashes the TUI.
- **F-14 (E5 MINOR, impl, fixed):** Synced `explorer_places_cursor` via `_sync_places_cursor` when `action_jump_clipboard_path` or `action_rescan` clears/recomputes `clipboard_jump_path`, and defensively synced before `explorer_pin_selected_place` / `explorer_dismiss_selected_place`.
- **F-15 (E5 MAJOR, impl, fixed):** Placed ANSI/OSC 52/newline escape payloads into rendered `ClipboardPath.target_dir` in `R-CLIP-001/1` and into a pinned user group name in `R-HUB-001/2` so both sanitization checks exercise real rendered fields.
- **F-16 (E5 MINOR, impl, fixed):** Skipped `g.casefold() in {"all", "auto"}` in `FuzzyWorkspaceHubModal._rebuild` `#hub-chips` so a user group named `"Auto"` does not render a duplicate `#Auto` chip beside `#auto`.
- **F-17 (E5 MAJOR, impl, fixed — caught by live GNOME VTE 150x44 capture):** Removed the `max(16, content_size.width)` floor in `MillerParentPane.render()`, enforced strict `row.truncate(w, overflow="crop")` on every rail row plus `text-wrap: nowrap; text-overflow: clip;` on `#explorer-parent`, and widened `#explorer-parent` to `25%` on `big` screens while Places rail is open so `150x44` renders clean single-line Smart Places with zero row wrapping or click `line_y` drift.
- **E5 Full/Partial Mark Audit:** Re-checked all 29 cases in `.dev-flow/inc-4/02-test-cases-ui.md` and changed 4 marks from `full` to `partial` (`R-RAIL-003/1`, `R-RAIL-004/1`, `R-RAIL-004/4`, `R-LEG-001/1`) plus added `R-RAIL-002/5` covering `F-10..F-17` and drive-row activation.
