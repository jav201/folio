# folio revamp inc-5 graph

## Nodes

validate_regex
req: R-SRCH-001
in: str pattern; bool case_sensitive
out: tuple[Pattern? compiled, str error]
func: validates length cap (512) and compiles regular expression safely without raising re.error
module: src/folio/search.py
examples: (T-140) pattern `"[unclosed"` -> `(None, concise error string)` without raising; valid `"torque_\\d+"` -> `(compiled, "")`

parse_search_query
req: R-SRCH-001
in: str raw; str mode; bool regex_flag; str ext_override
out: SearchQuery
func: extracts normalized lowercase dotted extensions from ext: or *.ext tokens, unwraps /pattern/ regex syntax, merges ext_override, and validates regex via validate_regex
module: src/folio/search.py
examples: (T-141) `"ext:a2l,C torque_\\d+"` with `regex_flag=True` -> `extensions=(".a2l", ".c")`, `pattern="torque_\\d+"`, compiled regex

matches_extensions
req: R-SRCH-001, R-SRCH-002
in: str path_or_name; tuple[str, ...] extensions
out: bool
func: checks whether filename lowercase suffix belongs to normalized extension filter tuple
module: src/folio/search.py
examples: (T-142) `"map.A2L"` with `(".a2l", ".c")` -> `True`; `"notes.txt"` -> `False`

filter_tree_rows
req: R-SRCH-002
in: Entry? root; set[str] expanded; str sort_mode; SearchQuery query; bool content_active
out: list[tuple[Entry, int, int]]
func: filters Workbench tree entries by extension filter and literal or regex pattern or active content match counts while auto-expanding matching branches
module: src/folio/search.py
examples: (T-143) Workbench tree with `ext:a2l` and regex `^calib_\\d+` -> returns only matching `.a2l` files and ancestor folders; invalid regex -> `[]`

find_under_root
req: R-SRCH-002
in: str root; str query; int generation; tuple[str, ...] extensions; bool regex; Pattern? compiled_regex; str regex_error
out: FindFinished
func: performs recursive BFS filename search under Explorer root with extension filtering, regex matching, anti-hang budgets, and non-crashing invalid-regex exit
module: src/folio/explorer.py
examples: (T-144) `find_under_root` with `extensions=(".a2l",)` and `regex=True` -> returns only matching `.a2l` files; invalid regex -> `0` hits with `stop_reason="invalid_regex"`

search_files
req: R-SRCH-003
in: Iterable[str] file_paths; str query; int generation; Event? cancel_event; bool regex; tuple[str, ...] extensions
out: SearchResult
func: searches candidate files across text, binary ASCII/UTF-16LE, OOXML, and text-bearing PDFs with extension filtering, regex support, line/col excerpts, escape sanitization, and honest scanned-PDF unsupported accounting
module: src/folio/search.py
examples: (T-145) text + binary + OOXML + text PDF + scanned PDF -> finds matches with line/col spans, extracts text PDF, counts scanned PDF as unsupported

stream_content_search
req: R-SRCH-003
in: Iterable[str] file_paths; SearchQuery query; int generation; str root_dir; Event? cancel_event; Callable? on_event
out: SearchFinished
func: streams SearchProgress and terminal SearchFinished events with ContentHit records over candidate files honoring cancellation and extension/regex filters
module: src/folio/search.py
examples: (T-146) streaming search over 5 files with cancel_event -> emits SearchProgress then SearchFinished with `cancelled=True` when cancelled mid-scan

detect_rg_executable
req: R-SRCH-004
in: Callable? which
out: str?
func: locates ripgrep binary on PATH or returns None
module: src/folio/search.py
examples: (T-147) returns executable path when `rg` is present and `None` when absent

search_directory_content
req: R-SRCH-004
in: str root; SearchQuery query; int generation; Event? cancel_event; Callable? on_event; str? rg_path; bool use_rg
out: SearchFinished
func: executes text-first directory content search via argv-only ripgrep with `--` flag separation when available and falls back to pure-Python anti-hang binary/OOXML/PDF walker for absent rg, exit-2 regexes, or explicit non-text extension filters while skipping restricted/offline dirs
module: src/folio/search.py
examples: (T-148) pattern `"-e"` with `rg` runs with `["--", "-e"]` without flag injection; missing `rg` falls back to pure Python skipping chmod 000 dir

build_match_centered_preview
req: R-SRCH-005
in: str path; int line_no; int col_start; int col_end; int match_index; int total_matches; int radius
out: FilePreview
func: builds a sanitized bounded text preview centered around line_no with line numbers and active hit marker for DossierInspector
module: src/folio/search.py
examples: (T-149) line 40 in 100-line file with ANSI escape -> returns lines 34..46 with `▸ L0040 │` marker and zero leaked escapes

ExplorerFilesFinderPane._render_content_drawer
req: R-SRCH-009
in: ExplorerFilesFinderPane self; FolioApp app; int w; int h
out: Text
func: renders Explorer streaming content match drawer with elevated column header band, highlighted sanitized match snippets, and panel-shaded hits/size metadata column
module: src/folio/explorer_widgets.py
examples: (T-150) active `explorer_content_hits` -> renders elevated header, sanitized excerpt with highlighted span, and `on $panel` metadata column within `w` cells

ExplorerFilesFinderPane.render
req: R-SRCH-009
in: ExplorerFilesFinderPane self
out: Text
func: dispatches to _render_content_drawer when explorer_content_active is True, otherwise renders filename Finder or direct files table
module: src/folio/explorer_widgets.py
examples: (T-151) `explorer_content_active=True` -> renders `CONTENT MATCHES` drawer instead of filename Finder

FolioApp.compose
req: R-SRCH-006, R-SRCH-007
in: FolioApp self
out: ComposeResult
func: composes unified top #filter-row (#search-mode-pill, #filter-input, #filter-badge), _SearchFolioTree as #tree, and conditional single-row #regex-cheat-strip (hidden by default)
module: src/folio/app.py
examples: (T-152) initial mount -> `#search-mode-pill` visible and `#regex-cheat-strip` has class `hidden` (0 chrome rows)

_SearchFolioTree.rebuild
req: R-SRCH-002
in: _SearchFolioTree self; bool preserve
out: None
func: parses active Workbench filter query via parse_search_query and delegates to filter_tree_rows preserving cursor and auto-expanding matching branches
module: src/folio/app.py
examples: (T-166) typing `ext:a2l` or regex in Workbench #filter-input -> `_SearchFolioTree.rebuild` narrows rows via `filter_tree_rows`

FolioApp.refresh_surfaces
req: R-SRCH-006, R-SRCH-007
in: FolioApp self
out: None
func: updates #search-mode-pill, width-capped #filter-badge, conditional #regex-cheat-strip live VALID or sanitized error status, and explorer_drawer_active narrow/wide layout visibility
module: src/folio/app.py
examples: (T-153) `search_regex_mode=True` with invalid `[abc` -> `#regex-cheat-strip` unhidden with sanitized red syntax error; toggled off -> `hidden`

FolioApp.on_input_changed
req: R-SRCH-002, R-SRCH-006, R-SRCH-007
in: FolioApp self; Input.Changed event
out: None
func: updates live regex cheat strip validation across all modes, tracks explorer_content_query separately from explorer_find_query, and rebuilds Workbench tree live in name mode
module: src/folio/app.py
examples: (T-167) typing invalid `[` in Explorer or Workbench with regex ON -> `#regex-cheat-strip` updates live to red syntax error

FolioApp.on_input_submitted
req: R-SRCH-002, R-SRCH-006, R-SRCH-008
in: FolioApp self; Input.Submitted event
out: None
func: dispatches Explorer content search when search_input_mode is content, Explorer filename finder when name, or Workbench content search
module: src/folio/app.py
examples: (T-168) pressing Enter in #filter-input during Explorer content mode -> invokes `_start_explorer_content_search` and focuses `#explorer-right`

FolioApp.action_focus_filter
req: R-SRCH-006
in: FolioApp self
out: None
func: guards ModalScreen, sets search_input_mode to name in both Explorer and Workbench, syncs #filter-input value, and focuses #filter-input
module: src/folio/app.py
examples: (T-169) pressing `/` from Explorer after Ctrl+F -> switches `search_input_mode` back to `name` and focuses `#filter-input`

FolioApp._start_explorer_find
req: R-SRCH-002
in: FolioApp self; str query
out: None
func: clears active Explorer content search, parses query via parse_search_query, and passes extensions and regex state into find_under_root worker
module: src/folio/app.py
examples: (T-170) submitting `ext:a2l ^calib` in Explorer name mode -> clears `explorer_content_active` and runs `find_under_root` with extension and regex filters

FolioApp._start_content_search
req: R-SRCH-003, R-SRCH-006
in: FolioApp self; str query
out: None
func: parses Workbench content query via parse_search_query, rejects invalid regex with warning without crashing, and runs search_files worker with extensions and regex flag
module: src/folio/app.py
examples: (T-171) submitting `ext:c torque_\d+` in Workbench content mode -> searches only `.c` files with compiled regex and updates tree match counts

FolioApp.action_content_search
req: R-SRCH-006, R-SRCH-008
in: FolioApp self
out: None
func: activates CONTENT mode and focuses #filter-input in both Workbench and Explorer (guarded against modals)
module: src/folio/app.py
examples: (T-154) press `Ctrl+F` in Explorer -> `search_input_mode == "content"` and `#filter-input` focused with content placeholder

FolioApp.action_toggle_search_regex
req: R-SRCH-006, R-SRCH-007
in: FolioApp self
out: None
func: toggles search_regex_mode (guarded against modals), updates live cheat strip validation, and re-applies Workbench name filter when active
module: src/folio/app.py
modify: [Data: FolioApp.search_regex_mode] (replace)
examples: (T-155) press `Alt+R` -> toggles `search_regex_mode` and reveals/hides `#regex-cheat-strip`; ignored while ModalScreen is open

FolioApp.action_focus_ext_filter
req: R-SRCH-006
in: FolioApp self
out: None
func: focuses #filter-input (guarded against modals) and inserts `ext:` prefix cleanly for quick extension filtering
module: src/folio/app.py
examples: (T-156) press `Alt+E` -> focuses `#filter-input` containing `ext:` token; ignored while ModalScreen is open

FolioApp._start_explorer_content_search
req: R-SRCH-008
in: FolioApp self; str raw_query
out: None
func: parses query, cancels prior Explorer content worker, increments explorer_content_generation, and runs search_directory_content on a background thread honoring Alt+D budgets
module: src/folio/app.py
modify: [Data: FolioApp.explorer_content_hits] (replace)
examples: (T-157) submit `"ext:a2l torque"` in Explorer content mode -> spawns generation-guarded worker streaming ContentHits

FolioApp.on_explorer_content_event_message
req: R-SRCH-008
in: FolioApp self; ExplorerContentEventMessage message
out: None
func: discards stale generation or out-of-order seq events, updates explorer_content_hits and status metadata, clamps cursor, and refreshes Explorer drawer and Dossier
module: src/folio/app.py
modify: [Data: FolioApp.explorer_content_hits] (replace); [Data: FolioApp.explorer_content_last_seq] (replace)
examples: (T-158) stale generation 1 message arriving after generation 2 started -> ignored with zero overwrite of generation 2 hits

FolioApp.action_escape_back
req: R-SRCH-006, R-SRCH-008
in: FolioApp self
out: None
func: clears active Explorer content search or filename finder on Esc, cancelling workers and returning focus to #explorer-center
module: src/folio/app.py
modify: [Data: FolioApp.explorer_content_active] (replace)
examples: (T-172) press `Esc` with Explorer content drawer active -> cancels worker, sets `explorer_content_active=False`, focuses `#explorer-center`

FolioApp.action_explorer_reveal_hit
req: R-SRCH-008, R-SRCH-009
in: FolioApp self
out: None
func: reveals the parent folder of the highlighted Explorer content hit or filename hit, clears the drawer, and selects the item
module: src/folio/app.py
examples: (T-173) press `g` on Explorer content hit -> clears content drawer and loads hit folder in Explorer

FolioApp.explorer_open_in_workbench
req: R-SRCH-008, R-SRCH-009
in: FolioApp self
out: None
func: opens the folder of the highlighted Explorer content hit, filename hit, or active folder in Workbench while cancelling background Explorer content workers
module: src/folio/app.py
examples: (T-174) press `Enter` on Explorer content hit -> cancels Explorer content worker and opens folder in Workbench

FolioApp.on_unmount
req: R-SRCH-008
in: FolioApp self
out: None
func: signals _explorer_content_cancel alongside other worker cancel events so rg and Python search workers terminate cleanly on app shutdown
module: src/folio/app.py
examples: (T-175) unmount app while Explorer content search is running -> `_explorer_content_cancel.is_set()` becomes `True`

FolioApp.action_next_content_match
req: R-SRCH-005, R-SRCH-010
in: FolioApp self
out: None
func: advances content_match_cursor to the next excerpt (or next hit in Explorer content drawer) and updates Match-Centered Dossier preview
module: src/folio/app.py
modify: [Data: FolioApp.content_match_cursor] (replace)
examples: (T-159) press `F3` or `n` during active multi-match content search -> increments `content_match_cursor` and re-centers Dossier on next line

FolioApp.action_prev_content_match
req: R-SRCH-005, R-SRCH-010
in: FolioApp self
out: None
func: retreats content_match_cursor to the previous excerpt (or previous hit in Explorer content drawer) and updates Match-Centered Dossier preview
module: src/folio/app.py
modify: [Data: FolioApp.content_match_cursor] (replace)
examples: (T-160) press `Shift+F3` or `N` during active multi-match content search -> steps `content_match_cursor` backward cleanly

FolioApp._preview_for
req: R-SRCH-005
in: FolioApp self; Entry? entry
out: FilePreview?
func: returns build_match_centered_preview centered on active excerpt when Workbench content search has a line match for entry, otherwise delegates to bounded preview cache
module: src/folio/app.py
examples: (T-161) Workbench file with content hit on L0042 -> `_preview_for` returns centered preview around line 42

FolioApp._refresh_explorer_dossier
req: R-SRCH-005
in: FolioApp self
out: None
func: feeds build_match_centered_preview centered on active excerpt into DossierInspector when Explorer content search hit is selected
module: src/folio/app.py
examples: (T-162) Explorer ContentHit with hit on L0042 -> Dossier renders centered preview around L0042 with match counter

FolioApp.action_new_file
req: R-SRCH-010
in: FolioApp self
out: None
func: delegates to action_next_content_match when content matches are active and unfocused from Input/Modal, otherwise opens New File modal as before
module: src/folio/app.py
examples: (T-163) press `n` with no active content search -> opens NamePromptModal for new file; press `n` with active content matches -> steps match cursor

FolioApp.action_new_folder
req: R-SRCH-010
in: FolioApp self
out: None
func: delegates to action_prev_content_match when content matches are active and unfocused from Input/Modal, otherwise opens New Folder modal as before
module: src/folio/app.py
examples: (T-164) press `N` with no active content search -> opens NamePromptModal for new folder; press `N` with active content matches -> steps match cursor backward

FolioCommands._items
req: R-SRCH-010
in: FolioCommands self
out: list[tuple[str, str, Callable]]
func: registers Search 2.0 actions (regex toggle, extension filter, next/prev match) in Command Palette
module: src/folio/app.py
examples: (T-165) `_items()` includes `Alt+R`, `Alt+E`, `F3`, and `Shift+F3` Search 2.0 entries

## Entities

[Data: FolioApp.search_regex_mode]
in: bool
desc: whether Search 2.0 regular expression mode is active, controlling #regex-cheat-strip visibility and regex query compilation

[Data: FolioApp.explorer_content_hits]
in: tuple[ContentHit, ...]
desc: streamed content match hits rendered in ExplorerFilesFinderPane Match Drawer, guarded by explorer_content_generation and explorer_content_last_seq

[Data: FolioApp.explorer_content_active]
in: bool
desc: whether Explorer right pane is currently displaying streaming inside-file content matches (mutually exclusive with explorer_finder_active)

[Data: FolioApp.explorer_content_generation]
in: int
desc: monotonic generation counter discarding stale Explorer content search progress and finished events

[Data: FolioApp.explorer_content_last_seq]
in: int
desc: highest applied sequence number for the active Explorer content search generation

[Data: FolioApp.content_match_cursor]
in: int
desc: 0-based active excerpt index inside the selected match hit for Match-Centered Dossier n/N and F3 stepping
