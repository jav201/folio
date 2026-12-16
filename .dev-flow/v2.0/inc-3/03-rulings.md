# Rulings — inc-3

| Id | Stage | Severity | Ruling | Where |
|---|---|---|---|---|
| F-1 | E3 | BLOCKER | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-2 | E3 | BLOCKER | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-3 | E3 | BLOCKER | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-4 | E3 | BLOCKER | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-5 | E3 | MAJOR | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-6 | E3 | MAJOR | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-7 | E3 | MAJOR | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-8 | E3 | MAJOR | fixed | `.dev-flow/inc-3/01-requirements.md`, `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-9 | E3 | MINOR | fixed | `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md` |
| F-10 | E5 | MAJOR | fixed | `src/folio/op_modals.py`, `.dev-flow/inc-3/interfaces.md`, `.dev-flow/inc-3/graph.md`, `tests/test_inc3_ui.py` |
| F-11 | E5 | MAJOR | fixed | `.dev-flow/inc-3/02-test-cases-core.md`, `.dev-flow/inc-3/02-test-cases-ui.md`, `tests/test_inc3_core.py` |
| F-12 | E5 | MINOR | fixed | `src/folio/places.py`, `tests/test_inc3_core.py` |
| F-13 | E5 | MINOR | fixed | `src/folio/places.py`, `tests/test_inc3_core.py` |

## Notes

- **F-1 (BLOCKER, fixed):** Unified active-pane precedence via `_active_nav_pane()` strictly as `pane_b -> explorer -> workbench` across `action_path_jump`, `_apply_path_jump_result`, `action_nav_back`, and `action_nav_forward` (matching `selected_entry` and `open_drive_anchor`), clearing `explorer_finder_active` on Explorer history replay.
- **F-2 (BLOCKER, fixed):** Specified normalized deduplication + index-based `Option(..., id=str(idx))` backed by `_visible_paths` (preventing `DuplicateID` crash), deterministic `_list_navigated` + `Enter` submission precedence, priority `Tab` completion keeping `#jump-input` focused, responsive CSS in `FolioApp.CSS`, and `_single_line` + `markup=False`/`Text` sanitization.
- **F-3 (BLOCKER, fixed):** Replaced sync `exists_fn` in `action_path_jump` with non-blocking `health_cache` lookup, added uncached remote-parent guard in `complete_path_prefix`, passed an immutable `Mapping[str, AccessState]` snapshot into off-thread `discover_places` + UI-thread re-filtering in `on_places_discovered_message`, and bounded `read_clipboard_text` (`timeout=0.15`, `max_bytes=4096`, 0ms headless Linux exit).
- **F-4 (BLOCKER, fixed):** Removed non-immutable SQLite `?mode=ro` fallback so WAL `state.vscdb` is opened strictly via `f"{db_path.resolve().as_uri()}?mode=ro&immutable=1"` with zero `-wal`/`-shm` creation; pinned `%3A` Windows drive decoding, UNC `file://server/share` preservation, and `.code-workspace` parent resolution.
- **F-5 (MAJOR, fixed):** Finalized Quick Access to skip non-directory targets (including remote `.lnk` via `FileAttributes & 0x10`), pinned MS-SHLLINK `LinkFlags`, `256 KiB` cap, and 2-byte aligned UTF-16LE NUL scanning, and pinned GTK bookmark `split(" ", 1)` custom-label + `netloc` handling.
- **F-6 (MAJOR, fixed):** Added `ModalScreen` / focused `Input` guards to `action_nav_back`/`action_nav_forward` and `ModalScreen` guard to `action_path_jump`, and pinned exact history refusal semantics (validate before pushing current to opposite stack, pop only dead entry on refusal, explicitly update `_nav_current[pane]` under replay guard).
- **F-7 (MAJOR, fixed):** Mapped `"win32" -> "nt"` for `is_network_path`, pinned trailing-separator awareness in `complete_path_prefix`, banned `shlex(posix=True)` on Windows shell history, required bounded tail reads + absolute-only targets, and pinned repo depth 0 = each dev root with `follow_symlinks=False` and `.git` pruning.
- **F-8 (MAJOR, fixed):** Aligned `discover_places` return type to `tuple[SmartPlace, ...]` in `graph.md`, pinned newest-kept 200-entry eviction and defensive copy in `BookmarkStore`, scoped `_dispatch_places_refresh` triggers to inc-3 (`on_mount`, `action_rescan`, `is_running` guard), and added `read_clipboard_text` to Slice and `graph.md`.
- **F-9 (MINOR, fixed):** Added `ctrl+l`, `alt+left`, `alt+right` registration in `FolioCommands` & `KEYMAP_SECTIONS` and trailing-slash UNC normalization in `_place_norm_key`.
- **E2 Extraction Report:** Reviewed `.dev-flow/inc-3/extract/diff-report.md` (61 marks from `inc-1`+`inc-2`, 119 real calls, 0 parse failures, 54 notation-level findings). Zero semantic drift or rework needed in prior increments.
- **F-10 (E5 MAJOR, design-gap, fixed):** Updated `interfaces.md`, `graph.md`, and `PathJumpModal.on_input_submitted` (`src/folio/op_modals.py`) so non-absolute existence probes check strictly against `Path(self.current_dir) / cleaned_probe` (skipping uncached remote `current_dir`) and never against process CWD; added regression assertions in `tests/test_inc3_ui.py`.
- **F-11 (E5 MAJOR, impl, fixed):** Updated the 3 flagged test cases (`R-PL-002/3`, `R-JMP-003/4`, `R-NAV-001/2`) from `full` to `partial` per Role Card #4 audit (`29` `full` / `17` `partial` across 46 cases) and tightened `tests/test_inc3_core.py:650` to assert exact GTK custom label equality.
- **F-12 (E5 MINOR, impl, fixed):** Fixed CNRL `net_name_offset_u >= 0x18`, stripped leading slashes on `cd ~//...` expansion so `home_dir` is never discarded, and rejected non-absolute Windows drive URIs like `file:///c%3Aevil`.
- **F-13 (E5 MINOR, impl, fixed):** Changed truncated `bytes` decoding in `_cap_clipboard_text` to `errors="ignore"` matching the `str` branch so encoded output never exceeds `max_bytes`.
