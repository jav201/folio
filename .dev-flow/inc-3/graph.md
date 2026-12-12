# folio revamp inc-3 graph

## Nodes

discover_known_and_repo_places
req: R-PL-001
in: object? home = None; object? env = None; int max_depth = 2; int max_dirs = 200; float max_seconds = 0.4; (Callable) ->float clock = time.monotonic; object? cancel_event = None
out: list[SmartPlace] places
func: discovers accessible Known OS, cloud-sync, and depth-bounded active Git repo directories under home without traversing beyond max_depth or raising on chmod 000 dirs
module: src/folio/places.py
examples: (T-83) home with OneDrive and Github/demo/.git plus depth-3 repo -> returns OneDrive `[1D]` and demo `[GIT]`, omits depth-3 repo

parse_lnk_target
req: R-PL-002
in: bytes data
out: str? target
func: parses MS-SHLLINK binary header and LinkInfo structures with strict bounds checks using pure stdlib and returns local or UNC target path or None on corrupt bytes
module: src/folio/places.py
examples: (T-84) synthetic valid local `.lnk` bytes -> returns target directory string
examples: (T-85) truncated 12-byte `.lnk` payload -> returns `None` without raising

discover_quick_access_places
req: R-PL-002
in: object? recent_dir = None; object? gtk_bookmarks_path = None; str? platform_name = None; int max_files = 60; object? cancel_event = None
out: list[SmartPlace] places
func: harvests Windows Quick Access `.lnk` targets and Linux GTK bookmarks file URIs into SmartPlace records with `[QA]` badge ignoring corrupt or non-directory targets
module: src/folio/places.py
examples: (T-86) GTK bookmarks file with valid folder URI and malformed line -> returns 1 `[QA]` SmartPlace without raising

discover_vscode_places
req: R-PL-003
in: object? vscode_dir = None; object? env = None; object? home = None; str? platform_name = None; object? cancel_event = None
out: list[SmartPlace] places
func: reads VS Code storage.json and state.vscdb in strict read-only sqlite mode, percent-decodes file URIs into paths, and returns `[VS]` SmartPlace records without modifying files
module: src/folio/places.py
examples: (T-87) storage.json with `file:///tmp/my%20repo` -> returns SmartPlace with decoded path `/tmp/my repo` and badge `[VS]`

discover_shell_history_places
req: R-PL-003
in: list[object]? history_files = None; object? home = None; object? env = None; int max_lines = 1000; object? cancel_event = None
out: list[SmartPlace] places
func: parses PowerShell, Bash, and Zsh history text read-only for cd/Set-Location/pushd/z folder targets without executing shell commands
module: src/folio/places.py
examples: (T-88) PowerShell `Set-Location "C:\Work"` and Zsh `: 1700000:0;cd /tmp/proj` -> extracts targets with badge `[CD]`

discover_places
req: R-PL-004
in: object? home = None; object? env = None; str? platform_name = None; object? recent_dir = None; object? gtk_bookmarks_path = None; object? vscode_dir = None; list[object]? history_files = None; object pinned_keys = frozenset(); object dismissed_keys = frozenset(); object? health_cache = None; int max_places = 20; float max_seconds = 0.8; (Callable) ->float clock = time.monotonic; object? cancel_event = None
out: list[SmartPlace] places
func: combines discovery sources, deduplicates by normalized path, boosts multi-source matches, excludes pinned and dismissed keys, strips escapes from labels, and never synchronously probes uncached remote UNC shares
module: src/folio/places.py
examples: (T-89) candidate present in both VS Code and Git repos outranks single-source candidate and dismissed path is excluded
examples: (T-90) uncached remote UNC share candidate -> kept as `is_remote=True` with zero synchronous `os.scandir` or `stat` calls

detect_clipboard_path
req: R-PL-005
in: str? raw_text; object? health_cache = None
out: ClipboardPath? detected
func: strips quotes, rejects NUL or invalid or multi-line prose, resolves local files to parent directory after verifying accessibility, and returns ClipboardPath or None
module: src/folio/places.py
examples: (T-91) quoted existing file path `'"/tmp/dir/a.txt"'` -> `ClipboardPath` with `target_dir="/tmp/dir"` and `is_file=True`
examples: (T-92) NUL string `"bad\x00path"` -> returns `None`

complete_path_prefix
req: R-PL-005
in: str prefix; str base_dir = ""; object? health_cache = None; int limit = 30
out: list[str] matches
func: returns bounded sorted accessible directory completions matching typed path prefix without crashing on NUL, missing, or chmod 000 parents
module: src/folio/places.py
examples: (T-93) prefix `"/tmp/demo/al"` with `alpha` and `alpine` dirs -> returns sorted paths for `alpha` and `alpine`

BookmarkStore.dismiss_place
req: R-BK-003
in: BookmarkStore self; str path
out: bool dismissed
func: normalizes path via _safe_norm_key, persists dismissed Smart Place key in schema v2 storage capped at 200 entries, and returns False on empty or NUL input
module: src/folio/bookmarks.py
examples: (T-94) valid path dismissed and reloaded from disk -> `is_dismissed(path)` is `True`

BookmarkStore.is_dismissed
req: R-BK-003
in: BookmarkStore self; str path
out: bool dismissed
func: checks normalized dismissed place membership safely returning False on empty, NUL, or deleted-cwd paths without raising
module: src/folio/bookmarks.py
examples: (T-95) path `"bad\x00path"` or `""` -> returns `False`

BookmarkStore.restore_dismissed_places
req: R-BK-003
in: BookmarkStore self
out: int restored
func: clears all persisted dismissed Smart Place keys, saves atomically, and returns count of restored entries
module: src/folio/bookmarks.py
examples: (T-96) store with 2 dismissed paths -> returns `2` and `dismissed_places` is empty after reload

PathJumpModal._rebuild_options
req: R-JMP-001
in: PathJumpModal self
out: None
func: populates OptionList with sanitized clipboard chip, fuzzy-filtered Smart Places, pinned and recent roots, and directory prefix completions
module: src/folio/op_modals.py
examples: (T-97) query `"ecu"` filters list to matching Smart Place and strips ANSI escapes from labels

PathJumpModal.action_tab_complete
req: R-JMP-001
in: PathJumpModal self
out: None
func: runs complete_path_prefix on current input value and fills longest common directory prefix or exact match into jump input
module: src/folio/op_modals.py
examples: (T-98) input `"/tmp/demo/alp"` + Tab -> completes to `"/tmp/demo/alpha"`

PathJumpModal.action_jump_clipboard
req: R-JMP-001
in: PathJumpModal self
out: None
func: submits detected clipboard target_dir immediately when clipboard_path is available
module: src/folio/op_modals.py
examples: (T-99) modal with clipboard_path pointing to valid dir + Alt+V -> dismisses with `clipboard_path.target_dir`

PathJumpModal._submit_path
req: R-JMP-002
in: PathJumpModal self; str raw
out: None
func: validates submitted path via is_valid_path_input, safe_is_dir, and probe_dir_access, keeping modal open with inline error on empty, NUL, missing, or chmod 000 targets
module: src/folio/op_modals.py
examples: (T-100) submitting `""`, `"bad\x00path"`, or chmod 000 dir -> modal stays open with non-empty `#jump-error`

FolioApp.action_path_jump
req: R-JMP-003
in: FolioApp self
out: None
func: opens PathJumpModal with current pane directory, smart_places, bookmarks, and detected clipboard path, routing confirmed target to active pane
module: src/folio/app.py
examples: (T-101) active Dual Pane B confirms Path Jump target -> updates `pane_b_dir` and leaves Workbench `root` unchanged

FolioApp.action_nav_back
req: R-NAV-001
in: FolioApp self
out: None
func: pops previous folder from active pane back stack, validates readability via safe_is_dir and probe_dir_access, navigates under replay guard without duplicating history, and warns if offline
module: src/folio/app.py
modify: [Data: FolioApp._nav_back] (replace); [Data: FolioApp._nav_forward] (replace)
examples: (T-102) visit A then B then Alt+Left -> returns to A with B on forward stack and zero duplicate back entries

FolioApp.action_nav_forward
req: R-NAV-001
in: FolioApp self
out: None
func: pops next folder from active pane forward stack, validates readability, navigates under replay guard, and warns without crashing if offline
module: src/folio/app.py
modify: [Data: FolioApp._nav_back] (replace); [Data: FolioApp._nav_forward] (replace)
examples: (T-103) after Alt+Left from B to A, press Alt+Right -> returns to B cleanly

FolioApp._dispatch_places_refresh
req: R-PL-006
in: FolioApp self
out: int generation
func: increments places_generation, cancels prior discovery worker, and runs discover_places off-thread without mutating shared health_cache
module: src/folio/app.py
modify: [Data: FolioApp.places_generation] (replace)
examples: (T-104) second dispatch increments places_generation from `1` to `2` and cancels generation `1`

FolioApp.on_places_discovered_message
req: R-PL-006
in: FolioApp self; PlacesDiscoveredMessage message
out: None
func: discards stale generations and updates smart_places only when message.generation matches places_generation
module: src/folio/app.py
modify: [Data: FolioApp.smart_places] (replace)
examples: (T-105) stale generation `1` while active is `2` -> `smart_places` unchanged
examples: (T-106) matching generation `2` -> `smart_places` updated to `message.places`

## Entities

[Data: FolioApp._nav_back]
in: dict[str, list[str]]
desc: bounded per-pane back navigation stacks keyed by workbench, pane_b, and explorer

[Data: FolioApp._nav_forward]
in: dict[str, list[str]]
desc: bounded per-pane forward navigation stacks keyed by workbench, pane_b, and explorer

[Data: FolioApp.places_generation]
in: int
desc: monotonically increasing generation counter cancelling stale Smart Places discovery workers

[Data: FolioApp.smart_places]
in: tuple[SmartPlace, ...]
desc: cached tuple of ranked automatic Smart Places discovered asynchronously
