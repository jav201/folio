# Requirements, folio revamp, increment 5

## User stories

**US-6.** As an engineer searching across code, logs, calibration files, and documents, I want to filter by file extension and use regular expressions with live syntax feedback for both filenames and inside-file content, so that I pinpoint exact matches without memorizing regex syntax or crashing on typos.

**US-7.** As a user working in Explorer or Workbench, I want to search inside file contents from both views with streaming shaded match results, fast `ripgrep` acceleration on hosts with it installed, honest PDF text extraction, and match-centered Dossier previews, so that I jump straight to the matching line.

## Requirements

### R-SRCH-001 Search query parsing, extension filters, and non-crashing regex validation

- **Story:** US-6
- **Statement:** When a search query string is parsed with mode, regex flag, or extension override inputs, the system shall extract normalized lowercase dotted extension filters and core pattern text and validate regular expressions into a compiled pattern or concise error hint without raising exceptions.
- **Pass threshold:** 5/5 query parsing and regex validation invariants
- **Negative control:** a mutant that strips extension filters or raises an unhandled regex error on malformed syntax

### R-SRCH-002 Extension and regex matching for Workbench and Explorer filename search

- **Story:** US-6
- **Statement:** When Workbench name filtering or Explorer recursive filename search runs with extension filters or regular expressions, the system shall return only entries matching both the active extension filter set and the literal or regular expression pattern without crashing on invalid syntax.
- **Pass threshold:** 4/4 filename filter and finder invariants
- **Negative control:** a mutant that ignores extension filters during filename matching and returns mismatched file extensions

### R-SRCH-003 Streaming content search across text, binary, OOXML, and PDF files

- **Story:** US-7
- **Statement:** When inside-file content search scans candidate files, the system shall stream matched lines with line numbers, column spans, and sanitized snippets across text, binary, OOXML, and text-bearing PDF files and honor extension filters, regular expressions, cancellation, and scanned-PDF unsupported accounting.
- **Pass threshold:** 5/5 content search engine invariants
- **Negative control:** a mutant that skips regex matching or fails to honor cancellation and scanned-PDF accounting

### R-SRCH-004 Ripgrep fast-path directory content search with flag-injection separation and Python fallback

- **Story:** US-7
- **Statement:** When directory content search executes under a root folder, the system shall invoke `ripgrep` via argument list with `--` flag separation on hosts with `ripgrep` available for text search and fall back to the pure-Python streaming scanner for absent `ripgrep`, unsupported regex syntax, or explicit non-text extension filters (`ext:pdf`, `ext:docx`, `ext:bin`) and enforce budgets and restricted-folder skipping.
- **Pass threshold:** 4/4 directory search and security invariants
- **Negative control:** a mutant that omits `--` before hyphen-prefixed patterns or skips pure-Python fallback

### R-SRCH-005 Match-centered Dossier preview builder and next or previous match stepping

- **Story:** US-7
- **Statement:** When a content match hit is inspected or stepped with next or previous match actions, the system shall construct a sanitized context preview centered on the active match line and advance cleanly across match excerpts without index errors.
- **Pass threshold:** 4/4 centered preview and stepping invariants
- **Negative control:** a mutant that returns a static head-only preview instead of centering lines around the matched line number

### R-SRCH-006 Unified top Search 2.0 bar across Workbench and Explorer

- **Story:** US-6
- **Statement:** While the application is running in Workbench or Explorer, the system shall display a unified top search bar with active `CONTENT` or `NAME` mode indicator, `Alt+R` regex toggle, `Alt+E` extension filter entry, live match summary badge, and modal input guards.
- **Pass threshold:** 4/4 unified search bar behaviors
- **Negative control:** a mutant that disables `Ctrl+F` content mode inside Explorer or drops `Alt+R` regex toggle state

### R-SRCH-007 Conditional single-row Regex Quick-Cheat strip with live syntax status

- **Story:** US-6
- **Statement:** While regular expression search mode is active, the system shall reveal a single-row regex cheat strip displaying common token hints and live `VALID` or red syntax error status and hide the strip at zero vertical chrome cost with regular expression mode off.
- **Pass threshold:** 3/3 regex cheat strip behaviors
- **Negative control:** a mutant that leaves the regex cheat strip hidden during active regex mode or omits the error status for invalid syntax

### R-SRCH-008 Asynchronous generation-guarded Explorer content search

- **Story:** US-7
- **Statement:** When inside-file content search is submitted in Explorer, the system shall execute bounded asynchronous directory content scanning under the Explorer search root, honor `Alt+D` fast or deep caps, and discard results from superseded or cancelled generations.
- **Pass threshold:** 4/4 async Explorer content search behaviors
- **Negative control:** a mutant that accepts stale-generation content search messages into the active Explorer match list

### R-SRCH-009 Shaded streaming Match Drawer in Explorer results pane

- **Story:** US-7
- **Statement:** While Explorer content search results are displayed, the system shall render a streaming match drawer with full-width elevated headers, highlighted match snippets, and panel-shaded metadata columns with zero raw terminal escapes or Rich markup injection.
- **Pass threshold:** 4/4 match drawer rendering and safety invariants
- **Negative control:** a mutant that omits panel-shaded metadata delimitation or leaks raw ANSI escape sequences in match drawer rows

### R-SRCH-010 Search 2.0 command palette registration and contextual match navigation

- **Story:** US-7
- **Statement:** While Search 2.0 actions or active content matches are present, the system shall register regex toggle, extension filter, and next or previous match actions in the command palette and bindings and preserve `n` new-file and `N` new-folder behavior outside active content matches.
- **Pass threshold:** 3/3 command registration and contextual key invariants
- **Negative control:** a mutant that breaks `n` new-file creation outside active content search or omits Search 2.0 commands from the palette

## Slice

| Function | File | Requirements |
|---|---|---|
| parse_search_query | src/folio/search.py | R-SRCH-001 |
| validate_regex | src/folio/search.py | R-SRCH-001 |
| matches_extensions | src/folio/search.py | R-SRCH-001, R-SRCH-002 |
| filter_tree_rows | src/folio/search.py | R-SRCH-002 |
| search_files | src/folio/search.py | R-SRCH-003 |
| stream_content_search | src/folio/search.py | R-SRCH-003 |
| detect_rg_executable | src/folio/search.py | R-SRCH-004 |
| search_directory_content | src/folio/search.py | R-SRCH-004 |
| build_match_centered_preview | src/folio/search.py | R-SRCH-005 |
| find_under_root | src/folio/explorer.py | R-SRCH-002 |
| ExplorerFilesFinderPane._render_content_drawer | src/folio/explorer_widgets.py | R-SRCH-009 |
| ExplorerFilesFinderPane.render | src/folio/explorer_widgets.py | R-SRCH-009 |
| FolioApp.compose | src/folio/app.py | R-SRCH-006, R-SRCH-007 |
| _SearchFolioTree.rebuild | src/folio/app.py | R-SRCH-002 |
| FolioApp.refresh_surfaces | src/folio/app.py | R-SRCH-006, R-SRCH-007 |
| FolioApp.on_input_changed | src/folio/app.py | R-SRCH-002, R-SRCH-006, R-SRCH-007 |
| FolioApp.on_input_submitted | src/folio/app.py | R-SRCH-002, R-SRCH-006, R-SRCH-008 |
| FolioApp.action_focus_filter | src/folio/app.py | R-SRCH-006 |
| FolioApp.action_content_search | src/folio/app.py | R-SRCH-006, R-SRCH-008 |
| FolioApp.action_toggle_search_regex | src/folio/app.py | R-SRCH-006, R-SRCH-007 |
| FolioApp.action_focus_ext_filter | src/folio/app.py | R-SRCH-006 |
| FolioApp._start_explorer_find | src/folio/app.py | R-SRCH-002 |
| FolioApp._start_content_search | src/folio/app.py | R-SRCH-003, R-SRCH-006 |
| FolioApp._start_explorer_content_search | src/folio/app.py | R-SRCH-008 |
| FolioApp.on_explorer_content_event_message | src/folio/app.py | R-SRCH-008 |
| FolioApp.action_escape_back | src/folio/app.py | R-SRCH-006, R-SRCH-008 |
| FolioApp.action_explorer_reveal_hit | src/folio/app.py | R-SRCH-008, R-SRCH-009 |
| FolioApp.explorer_open_in_workbench | src/folio/app.py | R-SRCH-008, R-SRCH-009 |
| FolioApp.on_unmount | src/folio/app.py | R-SRCH-008 |
| FolioApp.action_next_content_match | src/folio/app.py | R-SRCH-005, R-SRCH-010 |
| FolioApp.action_prev_content_match | src/folio/app.py | R-SRCH-005, R-SRCH-010 |
| FolioApp._preview_for | src/folio/app.py | R-SRCH-005 |
| FolioApp._refresh_explorer_dossier | src/folio/app.py | R-SRCH-005 |
| FolioApp.action_new_file | src/folio/app.py | R-SRCH-010 |
| FolioApp.action_new_folder | src/folio/app.py | R-SRCH-010 |
| FolioCommands._items | src/folio/app.py | R-SRCH-010 |
