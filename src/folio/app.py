"""FolioApp — Variant B (Folio Rail) layout + Corgi palette wired to real local folders."""
from __future__ import annotations

import argparse
import ntpath
import os
import posixpath
import re
import stat
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from rich.cells import cell_len
from rich.text import Text
from textual.app import App, ComposeResult, SuspendNotSupported
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.events import AppFocus, Key, Resize
from textual.markup import escape as textual_escape
from textual.message import Message
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Button, Input, Static, TextArea

from folio.actions import (
    ActionError,
    copy_text_to_clipboard,
    format_paths_for_clipboard,
    open_file_in_os,
    open_terminal_in_folder,
    reveal_in_file_manager,
)
from folio.bash_runner import (
    BashBackend,
    BashRunner,
    BashRunResult,
    build_interactive_argv,
    detect_bash_backend,
    expand_bash_placeholders,
)
from folio.bookmarks import ARCHIVE_GROUP, DEFAULT_GROUP, BookmarkStorageError, BookmarkStore
from folio.explorer import (
    DEEP_MAX_DEPTH,
    DEEP_MAX_DIRS,
    DEEP_MAX_SECONDS,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_DIRS,
    DEFAULT_MAX_SECONDS,
    EXPLORER_FILE_SORTS,
    EXPLORER_FIND_SORTS,
    EXPLORER_FOLDER_SORTS,
    EXPLORER_SORT_LONG_LABELS,
    AnchorRoot,
    DirListing,
    FindEvent,
    FindFinished,
    FindHit,
    FindUpdate,
    FolderItem,
    find_under_root,
    list_directory_split,
    list_system_anchors,
    parent_directory,
    probe_folder_access_map,
    sort_find_hits,
)
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane, _clip_cells
from folio.fs_safe import (
    AccessState,
    PathHealthCache,
    is_denied_error,
    is_link_reparse_stat,
    is_network_path,
    is_safe_traversable_dir_stat,
    is_unhydrated_cloud_stat,
    is_valid_path_input,
    probe_dir_access,
    safe_is_dir,
    safe_resolve,
    safe_stat,
    strip_local_extended_prefix,
    to_native_path,
)
from folio.fs_watch import (
    DEFAULT_WATCH_MAX_ENTRIES,
    DEFAULT_WATCH_POLL_SECONDS,
    MAX_WATCH_SNAPSHOT_CACHE,
    MAX_WATCHED_DIRS,
    DirectoryWatchSnapshot,
    capture_many_snapshots,
    detect_changed_dirs,
    is_watchable_local_dir,
)
from folio.fileops import (
    ExtractOutcome,
    FileOpError,
    OperationOutcome,
    TrashOutcome,
    ZipOutcome,
    execute_transfer,
    plan_transfer,
    safe_create_file,
    safe_create_folder,
    safe_rename,
)
from folio.models import SORT_LABELS, SORT_MODES, Entry, MarkedQueue, classify_suffix, clip, fmt_bytes, norm_key
from folio.op_modals import (
    CommandOutputModal,
    FuzzyWorkspaceHubModal,
    HelpModal,
    NamePromptModal,
    OperationReviewModal,
    PathJumpModal,
    ToolLauncherModal,
    TrashConfirmModal,
    ZipCreateModal,
    ZipExtractModal,
)
from folio.places import (
    ClipboardPath,
    SmartPlace,
    _place_norm_key,
    detect_clipboard_path,
    discover_places,
    read_clipboard_text,
)
from folio.plugins import (
    MAX_PLUGIN_DIAG_LEN,
    MAX_PLUGIN_LABEL_LEN,
    MIN_DOSSIER_WIDTH,
    DossierPluginResult,
    LoadedPlugin,
    PluginDiagnostic,
    PluginRegistry,
    discover_plugins,
    safe_open_screen,
    safe_render_dossier,
    sanitize_plugin_text,
)
from folio.preview import (
    BIG_HEX_BYTES,
    BIG_MAX_HEAD_LINES,
    BIG_MAX_LINE_LEN,
    BIG_MAX_STRINGS,
    BIG_MAX_TAIL_LINES,
    BIG_MAX_ZIP_LINES,
    FilePreview,
    read_file_preview,
)
from folio.scanner import (
    DirectoryMetadata,
    EntryMetadata,
    MetadataScanner,
    ScanFinished,
    ScanUpdate,
    apply_directory_update,
    finalize_scan_tree,
)
from folio.search import (
    REGEX_CHEAT_COMPACT,
    REGEX_CHEAT_FULL,
    ContentHit,
    FileMatch,
    SearchFinished,
    SearchProgress,
    SearchQuery,
    SearchResult,
    StreamSearchEvent,
    apply_match_counts,
    build_match_centered_preview,
    filter_tree_rows,
    parse_search_query,
    search_directory_content,
    search_files,
)
from folio.themes import (
    ALL_PALETTE_NAMES,
    BAR_FORMS,
    PALETTE_ORDER,
    PALETTES,
    THEMES,
    next_language_key,
    next_polarity_key,
    parse_palette_key,
)
from folio.tools import (
    CommandRunResult,
    ToolError,
    ToolSpec,
    ToolTarget,
    build_adhoc_command_spec,
    build_tool_argv,
    ensure_tools_file,
    run_tool_capture,
    run_tool_detached,
)
from folio.widgets import (
    BashDrawer,
    CockpitConsole,
    DossierInspector,
    EventLog,
    FolioTree,
    KeyLegendBar,
    QuickDock,
    SecondaryFolderPane,
    TopBar,
    _single_line,
    middle_clip_path,
)

LAYOUT_MODES = ("auto", "big", "compact")
BIG_SCREEN_AUTO_WIDTH = 145
BIG_SCREEN_MIN_WIDTH = 130
COCKPIT_MIN_HEIGHT = 36
EXPLORER_PREVIEW_DEBOUNCE_S = 0.09
MAX_NAV_HISTORY = 64


class ScanMessage(Message):
    def __init__(self, update: ScanUpdate) -> None:
        super().__init__()
        self.update = update


class SearchDoneMessage(Message):
    def __init__(self, result: SearchResult) -> None:
        super().__init__()
        self.result = result


class CommandDoneMessage(Message):
    def __init__(self, result: CommandRunResult) -> None:
        super().__init__()
        self.result = result


class ExplorerFindMessage(Message):
    def __init__(self, event: FindEvent) -> None:
        super().__init__()
        self.event = event


class ExplorerPreviewMessage(Message):
    def __init__(
        self,
        generation: int,
        path: str,
        preview: FilePreview | None,
        listing: DirListing | None,
        plugin_dossier: DossierPluginResult | None = None,
        plugin_match: LoadedPlugin | None = None,
        plugin_diagnostics: tuple[PluginDiagnostic, ...] = (),
        plugin_cache_key: tuple[str, str, float | None, int | None, int, str] | None = None,
    ) -> None:
        super().__init__()
        self.generation = generation
        self.path = path
        self.preview = preview
        self.listing = listing
        self.plugin_dossier = plugin_dossier
        self.plugin_match = plugin_match
        self.plugin_diagnostics = plugin_diagnostics
        self.plugin_cache_key = plugin_cache_key


class ExplorerRightListingMessage(Message):
    def __init__(
        self,
        generation: int,
        target_path: str,
        listing: DirListing,
        preserve_file: str = "",
    ) -> None:
        super().__init__()
        self.generation = generation
        self.target_path = target_path
        self.listing = listing
        self.preserve_file = preserve_file


class ExplorerAccessProbeMessage(Message):
    def __init__(
        self,
        generation: int,
        dir_path: str,
        parent_dir: str | None,
        access_map: dict[str, AccessState],
    ) -> None:
        super().__init__()
        self.generation = generation
        self.dir_path = dir_path
        self.parent_dir = parent_dir
        self.access_map = access_map


class PinHealthMessage(Message):
    def __init__(self, generation: int, access_map: dict[str, AccessState]) -> None:
        super().__init__()
        self.generation = generation
        self.access_map = access_map


class PaneBAccessProbeMessage(Message):
    def __init__(
        self,
        generation: int,
        dir_path: str,
        access_map: dict[str, AccessState],
    ) -> None:
        super().__init__()
        self.generation = generation
        self.dir_path = dir_path
        self.access_map = access_map


# Textual's camel_to_snake turns "PaneBAccess..." into "on_pane_baccess_..."; pin exact handler name.
PaneBAccessProbeMessage.handler_name = "on_pane_b_access_probe_message"


class PlacesDiscoveredMessage(Message):
    def __init__(self, generation: int, places: tuple[SmartPlace, ...]) -> None:
        super().__init__()
        self.generation = generation
        self.places = places


PlacesDiscoveredMessage.handler_name = "on_places_discovered_message"


class ExplorerContentEventMessage(Message):
    def __init__(self, event: StreamSearchEvent) -> None:
        super().__init__()
        self.event = event


# Pin handler_name AFTER class definition (Message.__init_subclass__ overwrites class-body values).
ExplorerContentEventMessage.handler_name = "on_explorer_content_event_message"


class BashOutputMessage(Message):
    def __init__(self, generation: int, text: str) -> None:
        super().__init__()
        self.generation = generation
        self.text = text


BashOutputMessage.handler_name = "on_bash_output_message"


class BashFinishedMessage(Message):
    def __init__(self, result: BashRunResult) -> None:
        super().__init__()
        self.result = result


BashFinishedMessage.handler_name = "on_bash_finished_message"


class FsWatchChangeMessage(Message):
    def __init__(
        self,
        generation: int,
        reason: str,
        snapshots: dict[str, DirectoryWatchSnapshot],
        changed_dirs: tuple[str, ...],
    ) -> None:
        super().__init__()
        self.generation = generation
        self.reason = reason
        self.snapshots = snapshots
        self.changed_dirs = changed_dirs


FsWatchChangeMessage.handler_name = "on_fs_watch_change_message"


FileClipboardMode = Literal["COPY", "CUT"]


MAX_PLUGIN_DOSSIER_CACHE = 64


class PluginDossierMessage(Message):
    def __init__(
        self,
        generation: int,
        target_pane: str,
        path: str,
        modified: float | None,
        size: int | None,
        plugin_dossier: DossierPluginResult,
        plugin_match: LoadedPlugin,
        plugin_cache_key: tuple[str, str, float | None, int | None, int, str],
    ) -> None:
        super().__init__()
        self.generation = generation
        self.target_pane = target_pane
        self.path = path
        self.modified = modified
        self.size = size
        self.plugin_dossier = plugin_dossier
        self.plugin_match = plugin_match
        self.plugin_cache_key = plugin_cache_key


PluginDossierMessage.handler_name = "on_plugin_dossier_message"


class PasteFinishedMessage(Message):
    def __init__(
        self,
        verb: str,
        destination: str,
        outcome: OperationOutcome,
        clipboard_generation: int,
    ) -> None:
        super().__init__()
        self.verb = verb
        self.destination = destination
        self.outcome = outcome
        self.clipboard_generation = clipboard_generation


PasteFinishedMessage.handler_name = "on_paste_finished_message"


class _SearchFolioTree(FolioTree):
    """FolioTree subclass delegating Workbench filtering to Search 2.0 `filter_tree_rows`."""

    def rebuild(self, preserve: bool = True) -> None:
        app: FolioApp = self.app  # type: ignore[assignment]
        selected_uid = self.current_entry().uid if preserve and self.current_entry() is not None else None
        if app.content_search_active:
            parsed = parse_search_query(app.content_query, mode="content", regex_flag=app.search_regex_mode)
            self.rows = filter_tree_rows(
                app.root,
                app.expanded,
                app.sort_mode,
                parsed,
                content_active=True,
            )
        else:
            parsed = parse_search_query(app.filter_query, mode="name", regex_flag=app.search_regex_mode)
            self.rows = filter_tree_rows(
                app.root,
                app.expanded,
                app.sort_mode,
                parsed,
                content_active=False,
            )
        if not self.rows:
            self.cursor = 0
            self._offset = 0
        else:
            if selected_uid is not None:
                self.cursor = next(
                    (i for i, (entry, _, _) in enumerate(self.rows) if entry.uid == selected_uid),
                    min(self.cursor, len(self.rows) - 1),
                )
            else:
                self.cursor = min(self.cursor, len(self.rows) - 1)
        self.refresh()


def _safe_cwd() -> str:
    """Return current working directory without raising if cwd was removed or is inaccessible."""
    try:
        return os.getcwd()
    except OSError:
        return ""


def _safe_norm_key(path: str) -> str:
    """Return norm_key(path) safely without crashing on invalid paths or deleted cwd."""
    if not is_valid_path_input(path):
        return ""
    try:
        return norm_key(path)
    except (OSError, ValueError):
        return ""


MAX_EXPANDED_ROOTS: int = 64
MAX_EXPANDED_PER_ROOT: int = 512


def _looks_windows_path_key(path: str) -> bool:
    if path.startswith("\\\\"):
        return True
    return len(path) >= 2 and path[1] == ":" and path[0].isascii() and path[0].isalpha()


def _is_descendant_path_key(candidate_key: str, root_key: str) -> bool:
    """Return True iff `candidate_key` equals or is a boundary-safe descendant of `root_key`."""
    if not isinstance(candidate_key, str) or not isinstance(root_key, str):
        return False
    if not is_valid_path_input(candidate_key) or not is_valid_path_input(root_key):
        return False
    use_nt = (
        os.name == "nt"
        or _looks_windows_path_key(candidate_key)
        or _looks_windows_path_key(root_key)
    )
    try:
        if use_nt:
            r = ntpath.normpath(ntpath.normcase(root_key)).casefold()
            c = ntpath.normpath(ntpath.normcase(candidate_key)).casefold()
            r_drv, r_tail = ntpath.splitdrive(r)
            if r_drv.startswith("\\\\") and not r_tail:
                r = r_drv + "\\"
            c_drv, c_tail = ntpath.splitdrive(c)
            if c_drv.startswith("\\\\") and not c_tail:
                c = c_drv + "\\"
            return ntpath.commonpath((r, c)) == r
        r = os.path.normcase(posixpath.normpath(root_key))
        c = os.path.normcase(posixpath.normpath(candidate_key))
        return posixpath.commonpath((r, c)) == r
    except (ValueError, OSError):
        return False


def _cap_expanded_keys(root_key: str, keys: Iterable[str]) -> set[str]:
    """Keep `root_key` plus up to MAX_EXPANDED_PER_ROOT - 1 sorted valid descendant keys."""
    descendants = sorted(
        {
            k
            for k in keys
            if k != root_key and _is_descendant_path_key(k, root_key)
        }
    )
    limit = max(0, MAX_EXPANDED_PER_ROOT - 1)
    return {root_key} | set(descendants[:limit])


def _probe_local_regular_file(
    path: str,
    *,
    is_dir: bool = False,
    is_link: bool = False,
) -> Literal["ok", "empty", "dir", "link", "remote", "nonregular", "cloud"]:
    """Validate path before any plugin hook without stating remote paths or hydrating cloud files."""
    if not path or not is_valid_path_input(path):
        return "empty"
    if is_network_path(path):
        return "remote"
    if is_link:
        return "link"
    if is_dir:
        return "dir"
    st = safe_stat(path, follow_symlinks=False)
    if st is None:
        return "nonregular"
    if is_link_reparse_stat(st):
        return "link"
    mode = getattr(st, "st_mode", None)
    if not (isinstance(mode, int) and not isinstance(mode, bool) and 0 <= mode <= 0xFFFFFFFF):
        return "nonregular"
    if stat.S_ISDIR(mode):
        return "dir"
    if not stat.S_ISREG(mode):
        return "nonregular"
    if is_unhydrated_cloud_stat(st):
        return "cloud"
    return "ok"


def _paths_overlap(a: str, b: str) -> bool:
    """True if normalized paths `a` and `b` are equal or one is an ancestor of the other (boundary-safe)."""
    ka = _safe_norm_key(a)
    kb = _safe_norm_key(b)
    if not ka or not kb:
        return False
    try:
        common = os.path.commonpath((ka, kb))
    except (ValueError, OSError):
        return False
    return common == ka or common == kb


def _first_accessible_folder_index(folders: Sequence[FolderItem]) -> int:
    """Return index of first folder with access == 'ok', or -1 if none are accessible."""
    for idx, item in enumerate(folders):
        if item.access == "ok":
            return idx
    return -1


def _last_accessible_folder_index(folders: Sequence[FolderItem]) -> int:
    """Return index of last folder with access == 'ok', or -1 if none are accessible."""
    for idx in range(len(folders) - 1, -1, -1):
        if folders[idx].access == "ok":
            return idx
    return -1


def _step_accessible_folder_index(
    folders: Sequence[FolderItem],
    cur_idx: int,
    delta: int,
) -> int:
    """Step across folders by `delta`, skipping rows with `access != 'ok'`; returns -1 if all locked."""
    n = len(folders)
    if n == 0:
        return -1
    first_ok = _first_accessible_folder_index(folders)
    if first_ok < 0:
        return -1
    last_ok = _last_accessible_folder_index(folders)

    if delta == 0:
        if 0 <= cur_idx < n and folders[cur_idx].access == "ok":
            return cur_idx
        return first_ok

    if delta <= -n:
        return first_ok
    if delta >= n:
        return last_ok

    if cur_idx < 0:
        return first_ok if delta > 0 else last_ok

    if delta == 1:
        for i in range(cur_idx + 1, n):
            if folders[i].access == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and folders[cur_idx].access == "ok") else last_ok

    if delta == -1:
        for i in range(cur_idx - 1, -1, -1):
            if folders[i].access == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and folders[cur_idx].access == "ok") else first_ok

    target = max(0, min(cur_idx + delta, n - 1))
    if folders[target].access == "ok":
        return target
    if delta > 0:
        for i in range(target + 1, n):
            if folders[i].access == "ok":
                return i
        for i in range(target - 1, cur_idx, -1):
            if folders[i].access == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and folders[cur_idx].access == "ok") else last_ok
    for i in range(target - 1, -1, -1):
        if folders[i].access == "ok":
            return i
    for i in range(target + 1, cur_idx):
        if folders[i].access == "ok":
            return i
    return cur_idx if (0 <= cur_idx < n and folders[cur_idx].access == "ok") else first_ok


def _rail_label_for_path(path: str) -> str:
    """Derive a clean single-line folder label from a local or UNC path with zero FS I/O."""
    cleaned = _single_line(path)
    trimmed = cleaned.rstrip("\\/")
    if not trimmed:
        return cleaned
    tail = trimmed.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
    return tail or cleaned


def _step_accessible_places_index(
    items: Sequence[tuple[str, str, str, str, str, bool]],
    cur_idx: int,
    delta: int,
) -> int:
    """Step across Places rail rows by `delta`, skipping inaccessible rows with end clamping."""
    n = len(items)
    if n == 0:
        return -1
    first_ok = next((i for i, row in enumerate(items) if row[4] == "ok"), -1)
    if first_ok < 0:
        return -1
    last_ok = next((i for i in range(n - 1, -1, -1) if items[i][4] == "ok"), -1)

    if delta == 0:
        if 0 <= cur_idx < n and items[cur_idx][4] == "ok":
            return cur_idx
        return first_ok

    if delta <= -n:
        return first_ok
    if delta >= n:
        return last_ok

    if cur_idx < 0:
        return first_ok if delta > 0 else last_ok
    if cur_idx >= n:
        cur_idx = n

    if delta == 1:
        for i in range(cur_idx + 1, n):
            if items[i][4] == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and items[cur_idx][4] == "ok") else last_ok

    if delta == -1:
        for i in range(cur_idx - 1, -1, -1):
            if items[i][4] == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and items[cur_idx][4] == "ok") else first_ok

    target = max(0, min(cur_idx + delta, n - 1))
    if items[target][4] == "ok":
        return target
    if delta > 0:
        for i in range(target + 1, n):
            if items[i][4] == "ok":
                return i
        for i in range(target - 1, min(cur_idx, n - 1), -1):
            if items[i][4] == "ok":
                return i
        return cur_idx if (0 <= cur_idx < n and items[cur_idx][4] == "ok") else last_ok
    for i in range(target - 1, -1, -1):
        if items[i][4] == "ok":
            return i
    for i in range(target + 1, min(cur_idx, n)):
        if items[i][4] == "ok":
            return i
    return cur_idx if (0 <= cur_idx < n and items[cur_idx][4] == "ok") else first_ok


def _coerce_path_str(path: object) -> str:
    if isinstance(path, str):
        return path
    if isinstance(path, os.PathLike):
        fs = os.fspath(path)
        if isinstance(fs, str):
            return fs
    return ""


def _classify_compare_target(path: object) -> str | None:
    """Classify a live path as ``'folder'`` or ``'file'`` without following symlinks or link reparse points."""
    raw = _coerce_path_str(path)
    if not raw or not is_valid_path_input(raw):
        return None
    st = safe_stat(raw, follow_symlinks=False)
    if st is None or is_link_reparse_stat(st):
        return None
    mode = getattr(st, "st_mode", None)
    if not (isinstance(mode, int) and not isinstance(mode, bool) and 0 <= mode <= 0xFFFFFFFF):
        return None
    if stat.S_ISDIR(mode):
        return "folder"
    if stat.S_ISREG(mode):
        return "file"
    return None


def resolve_compare_targets(
    marked_paths: Sequence[str],
    *,
    dual_open: bool,
    pane_a_dir: str | None,
    pane_b_dir: str | None,
    active_dir: str | None,
) -> tuple[str, str, str]:
    """Resolve smart compare targets from two marked items, Dual Split panes, or picker fallback."""
    if len(marked_paths) == 2:
        p0 = _coerce_path_str(marked_paths[0])
        p1 = _coerce_path_str(marked_paths[1])
        k0 = _classify_compare_target(p0)
        k1 = _classify_compare_target(p1)
        if k0 == "folder" and k1 == "folder":
            return ("folder", p0, p1)
        if k0 == "file" and k1 == "file":
            return ("file", p0, p1)
        return ("mismatch", p0, p1)

    if dual_open:
        pa = _coerce_path_str(pane_a_dir)
        pb = _coerce_path_str(pane_b_dir)
        if _classify_compare_target(pa) == "folder" and _classify_compare_target(pb) == "folder":
            return ("folder", pa, pb)

    active_raw = _coerce_path_str(active_dir)
    active_clean = active_raw if _classify_compare_target(active_raw) == "folder" else ""
    return ("picker", active_clean, "")


class AddFolderModal(ModalScreen[str | None]):
    AUTO_FOCUS = "#folder-path"
    BINDINGS = [Binding("escape", "close", "Cancel")]

    def __init__(
        self,
        *,
        title: str = "OPEN LOCAL FOLDER",
        help_text: str = "Enter a local directory path to scan (read-only metadata).",
        initial: str = "",
        submit_label: str = "Open folder",
    ) -> None:
        super().__init__()
        self._title = title
        self._help_text = help_text
        self._initial = initial
        self._submit_label = submit_label

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(self._title, id="modal-title", markup=False)
            yield Static(self._help_text, id="modal-help", markup=False)
            yield Input(value=self._initial, placeholder="/path/to/folder or D:\\Projects\\...", id="folder-path")
            yield Static("", id="modal-error", markup=False)
            with Horizontal(id="modal-buttons"):
                yield Button(Text(self._submit_label), id="open-btn", variant="primary", compact=True)
                yield Button("esc  Cancel", id="cancel-btn", compact=True)

    def _submit(self) -> None:
        raw = self.query_one("#folder-path", Input).value.strip().strip('"').strip("'")
        err = self.query_one("#modal-error", Static)
        if not raw:
            err.update("Enter a folder path.")
            return
        if not safe_is_dir(raw):
            err.update(f"Folder not found or inaccessible: {raw}")
            return
        resolved = safe_resolve(raw)
        if not resolved:
            err.update(f"Invalid folder path: {raw}")
            return
        self.dismiss(resolved)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "folder-path":
            self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-btn":
            self._submit()
        else:
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class FolioCommands(Provider):
    def _items(self) -> list[tuple[str, str, object]]:
        app: FolioApp = self.screen.app  # type: ignore[assignment]
        plugin_items: list[tuple[str, str, object]] = []
        reg = app.plugin_registry
        if not reg.disabled and reg.plugins:
            path, is_dir, is_link, _mod, _sz = app._active_plugin_target()
            if _probe_local_regular_file(path, is_dir=is_dir, is_link=is_link) == "ok":
                matches, _ = reg.match_all_for_path(path)
                clean_base = sanitize_plugin_text(os.path.basename(path), max_len=80)
                for loaded in matches:
                    clean_lbl = sanitize_plugin_text(loaded.label, max_len=MAX_PLUGIN_LABEL_LEN)
                    clean_id = sanitize_plugin_text(loaded.id, max_len=MAX_PLUGIN_LABEL_LEN)
                    plugin_items.append(
                        (
                            f"Inspect with {clean_lbl} (I)",
                            f"Plugin {clean_id} · {clean_base}",
                            lambda pid=loaded.id: app.action_plugin_inspect(
                                plugin_id=pid,
                                allow_input_focus=True,
                            ),
                        )
                    )
        if reg.disabled:
            general_help = "Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)"
        elif reg.plugins:
            loaded_labels = ", ".join(
                sanitize_plugin_text(p.label, max_len=MAX_PLUGIN_LABEL_LEN)
                for p in reg.plugins
            )
            general_help = f"{len(reg.plugins)} plugin(s) loaded: {loaded_labels}"
        else:
            general_help = "No plugins installed (entry-point group: folio.plugins)"
        plugin_items.append(
            (
                "Inspect selected file with plugin (I)",
                general_help,
                lambda: app.action_plugin_inspect(allow_input_focus=True),
            )
        )
        return plugin_items + [
            ("Toggle Explorer / Miller Crawler (f)", f"Current mode: {app.view_mode.upper()}", app.action_toggle_explorer),
            ("Toggle Explorer Places rail (J)", f"Places rail: {'ON' if app.explorer_places_rail else 'OFF'}", app.action_toggle_explorer_places_rail),
            ("Jump to clipboard path (Alt+V)", "Jump active pane to path currently on clipboard", app.action_jump_clipboard_path),
            ("Restore dismissed Smart Places", f"{len(app.bookmarks.dismissed_places)} dismissed place(s)", app.action_restore_dismissed_places),
            ("Toggle Dual-Folder Split (S)", f"Stacked Pane A / Pane B ({'ON' if app.dual_open else 'OFF'})", app.action_toggle_dual_split),
            (
                "Toggle Full-Canvas Pane Zoom (Alt+Z)",
                f"Zoom focused pane to full canvas ({f'ON: {app.zoomed_pane}' if app.zoomed_pane else 'OFF'})",
                app.action_toggle_pane_zoom,
            ),
            ("Switch Active Dual Pane (\\ / Alt+↑↓)", f"Active pane: Pane {app.dual_active_pane}", app.action_switch_dual_pane),
            ("Compare folders or files (C)", "Open interactive Compare Workbench for folders, files, or Dual Split panes", app.action_compare),
            ("Cycle drives & root anchors (d)", "Jump across ~, drives, or mounts in Explorer", app.action_explorer_cycle_anchor),
            ("Toggle Explorer Finder scope (Alt+F)", f"Current scope: {app.explorer_find_scope.upper()}", app.action_explorer_toggle_find_scope),
            ("Toggle Explorer Finder Fast / Deep cap (Alt+D)", f"Current budget: {'DEEP' if app.explorer_find_deep else 'FAST'}", app.action_explorer_toggle_deep),
            ("Toggle hidden & ignored dirs (Alt+H)", f"Hidden visible: {'ON' if app.explorer_show_hidden else 'OFF'}", app.action_explorer_toggle_hidden),
            ("Reveal Finder hit in Miller crawler (g)", "Jump Miller columns to highlighted Finder result", app.action_explorer_reveal_hit),
            ("Sort Explorer folders (o on Folders)", f"Current folder sort: {EXPLORER_SORT_LONG_LABELS.get(app.explorer_folder_sort, 'NAME A-Z')}", app.explorer_cycle_folder_sort),
            ("Sort Explorer files (o on Files / Shift+O)", f"Current file sort: {EXPLORER_SORT_LONG_LABELS.get(app.explorer_file_sort, 'NAME A-Z')}", app.explorer_cycle_file_sort),
            ("Open local folder (a)", "Scan a folder into the workbench", app.action_add_folder),
            ("Jump to path / Smart Places (Ctrl+L)", "Fuzzy jump, clipboard path, Tab completion", app.action_path_jump),
            ("Navigate Back in active pane (Alt+Left)", "Step backward through pane history", app.action_nav_back),
            ("Navigate Forward in active pane (Alt+Right)", "Step forward through pane history", app.action_nav_forward),
            ("Go up to parent folder (Backspace / u)", "Navigate up one directory level (..)", app.action_parent_folder),
            ("Workspace Hub — all groups & frecency (Ctrl+O)", "Fuzzy search, archive/restore, filter #group", app.action_quick_jump),
            ("Switch active group ([ / ])", f"Current group: {app.active_group}", app.action_next_group),
            ("Assign folder to group (Ctrl+G)", "Organize current or selected folder into a named group", app.action_assign_group),
            ("Rename folder group", f"Rename group '{app.active_group}' across pins & destinations", app.action_rename_group),
            ("Delete folder group (migrate to General)", f"Delete '{app.active_group}' and keep all folders in General", app.action_delete_group),
            ("Pin / unpin folder (p)", f"Toggle folder in group '{app.active_group}' [1]-[9]", app.action_pin_toggle),
            ("Instant filename filter (/)", "Focus instant filename/path filter (supports ext: and regex)", app.action_focus_filter),
            ("Content search (Ctrl+F)", "Search inside files (Workbench: all formats; Explorer: rg text fast-path + ext:pdf/docx/bin)", app.action_content_search),
            ("Toggle Regex search mode (Alt+R)", f"Regular expression search ({'ON' if app.search_regex_mode else 'OFF'}) with live cheat strip", app.action_toggle_search_regex),
            ("Filter search by file extension (Alt+E)", "Insert or focus ext: token in unified search bar", app.action_focus_ext_filter),
            ("Next content match (F3 / n)", "Step Match-Centered Dossier to next match line", app.action_next_content_match),
            ("Previous content match (Shift+F3 / N)", "Step Match-Centered Dossier to previous match line", app.action_prev_content_match),
            ("Copy selected or marked path(s) (y)", "Write full paths to OS clipboard", app.action_copy_path),
            ("Open file with OS default app (e)", "Launch selected item via OS handler", app.action_open_os),
            ("Reveal in Explorer / file manager (x)", "Open folder or select file in OS FM", app.action_reveal_fm),
            ("Open terminal here (!)", "Spawn a terminal in the selected folder", app.action_open_shell),
            (
                "Toggle built-in Bash terminal drawer (` / Ctrl+T)",
                f"Drawer: {'OPEN' if app.bash_drawer_open else 'CLOSED'} · Backend: {app.bash_backend.label if app.bash_backend else 'NONE'}",
                app.action_toggle_bash_drawer,
            ),
            ("Open fullscreen interactive Bash (Alt+!)", "Suspend folio and drop into interactive Bash in active folder", app.action_open_fullscreen_bash),
            (
                "Toggle command shell Bash / PowerShell (Alt+B)",
                f"Colon command shell: {app.command_shell_pref.upper()}",
                app.action_toggle_command_shell,
            ),
            ("Stop running Bash command (Ctrl+C)", "Terminate active Bash drawer process group cleanly", app.action_bash_cancel),
            ("Copy Bash drawer output (Alt+Y)", "Copy plain scrollback output from Bash drawer to clipboard", app.action_bash_copy_output),
            ("Send to / Run tool or PowerShell script (s)", "Run tools.json entries or '> alias' on selection", app.action_send_to_tool),
            ("Run ad-hoc PowerShell command (:)", "Type any $PROFILE alias or inline {path}/{marked} command", app.action_adhoc_pwsh),
            (
                "Copy marked / selected (c / Ctrl+C)",
                "Stage items into live file clipboard for Copy (non-blocking)",
                lambda: app.action_copy_op(allow_input_focus=True),
            ),
            (
                "Cut marked / selected (m / Ctrl+X)",
                "Stage items into live file clipboard for Move / Cut (non-blocking)",
                lambda: app.action_cut_op(allow_input_focus=True),
            ),
            (
                "Paste clipboard into active folder (v / Ctrl+V)",
                (
                    f"Clipboard: {len(app._file_clipboard[1])} {app._file_clipboard[0]} item(s) · instant paste or review on conflict"
                    if app._file_clipboard is not None
                    else "Clipboard empty · stage with c / Ctrl+C or m / Ctrl+X first"
                ),
                lambda: app.action_paste_op(allow_input_focus=True),
            ),
            (
                "Clear file clipboard (Esc)",
                (
                    f"{len(app._file_clipboard[1])} {app._file_clipboard[0]} item(s) staged"
                    if app._file_clipboard is not None
                    else "File clipboard is currently empty"
                ),
                lambda: app.clear_file_clipboard(announce=True),
            ),
            ("Zip marked / Extract .zip (z)", "Bundle items into .zip or safely extract selected .zip", app.action_zip_op),
            ("Delete / Move to OS Trash (D / Del)", "Reversible OS Recycle Bin / Trash · confirm with f / y / Enter", app.action_trash_op),
            ("Rename selected item (R)", "Safely rename file or folder in place", app.action_rename_item),
            ("New file — exact literal extension (n)", "Create empty file using exact typed name/extension", app.action_new_file),
            ("New folder (N)", "Create a new subfolder in active location", lambda: app.action_new_folder(force_create=True)),
            ("Refresh / Rescan current folder (r / F5 / Ctrl+R)", "Refresh filesystem metadata & caches", lambda: app.action_rescan(force=True)),
            ("Cycle sort order (o)", f"Current: {SORT_LABELS.get(app.sort_mode, 'NAME A-Z')}", app.action_cycle_sort),
            ("Cycle bar style (b)", f"Current: {app.bar_form.upper()} (block/braille/line)", app.action_cycle_bars),
            ("Cycle palette / language (t)", f"Current: {PALETTES[app.palette_name].label}", app.action_cycle_palette),
            (
                "Cycle polarity: Dark / Light / HC AAA (Alt+T)",
                f"Current: {PALETTES[app.palette_name].polarity.upper()} ({PALETTES[app.palette_name].label})",
                app.action_cycle_polarity,
            ),
            ("Cycle Big-Screen layout mode (w)", f"Current: {app.layout_mode.upper()} (auto/big/compact)", app.action_cycle_layout_mode),
            ("Clear marked queue (X)", f"{app.marked.count} item(s) marked", app.action_clear_marks),
            ("Toggle Cockpit console / event log (l)", "Collapse/expand Cockpit console or event history", app.action_toggle_log),
            ("Keymap help (?)", "Show all keyboard shortcuts", app.action_help),
            ("Quit & cd to selected folder (Q)", "Exit folio and hand off selected directory to shell wrapper", app.action_quit_cd),
        ]

    async def discover(self) -> Hits:
        for title, help_text, cb in self._items():
            yield DiscoveryHit(
                Text(title),
                cb,
                text=title,
                help=textual_escape(help_text),
            )

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        match_style = getattr(matcher.match_style, "rich_style", matcher.match_style)
        fuzzy = getattr(matcher, "fuzzy_search", None)
        for title, help_text, cb in self._items():
            if fuzzy is not None:
                score, offsets = fuzzy.match(matcher.query, title)
            else:
                score = matcher.match(title)
                offsets = ()
            if score > 0:
                display = Text(title)
                for offset in offsets:
                    if 0 <= offset < len(title) and not title[offset].isspace():
                        display.stylize(match_style, offset, offset + 1)
                yield Hit(
                    score,
                    display,
                    cb,
                    text=title,
                    help=textual_escape(help_text),
                )


class FolioApp(App[None]):
    """Variant B (Folio Rail) layout + Corgi default palette over real local folders."""

    AUTO_FOCUS = "#tree"
    ENABLE_COMMAND_PALETTE = True
    COMMANDS = App.COMMANDS | {FolioCommands}

    CSS = """
    Screen { background: $ground; color: $ink; }
    ModalScreen { align: center middle; background: rgba(0, 0, 0, 0.75); }

    #top-bar { height: 1; background: $elevated; color: $ink; padding: 0 1; }
    #filter-row { height: 1; background: $panel; padding: 0 1; }
    #search-mode-pill { width: auto; height: 1; padding: 0; text-wrap: nowrap; text-overflow: clip; }
    #filter-input { width: 1fr; min-width: 18; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    Input > .input--placeholder { color: $dim; }
    Screen.hc-mode #dock, Screen.hc-mode #explorer-parent, Screen.hc-mode #explorer-center { border-right: heavy $border-control; }
    Screen.hc-mode #inspector { border-left: heavy $border-control; }
    Screen.hc-mode #dock:focus, Screen.hc-mode #explorer-parent:focus, Screen.hc-mode #explorer-center:focus { border-left: heavy $accent; }
    Screen.hc-mode #inspector:focus { border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; text-wrap: nowrap; text-overflow: clip; }
    #regex-cheat-strip { height: 1; background: $elevated; padding: 0 1; color: $dim; text-wrap: nowrap; text-overflow: clip; }

    #workspace { height: 1fr; }
    #dock { width: 25; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #center-stack { width: 1fr; height: 100%; }
    #tree { width: 100%; height: 1fr; background: $ground; padding: 0 1; }
    #tree:focus { border-left: heavy $accent; }
    #tree.dual-top { height: 52%; border-bottom: tall $accent; }
    #explorer-row { width: 100%; height: 1fr; }
    #explorer-row.dual-top { height: 52%; border-bottom: tall $accent; }
    #pane-b { width: 100%; height: 1fr; background: $ground; padding: 0 1; }
    #pane-b:focus { border-left: heavy $accent; }
    #inspector { width: 42%; height: 100%; background: $panel; border-left: tall $track; padding: 0 1; }
    #inspector.explorer-dossier { background: $panel; }
    #inspector:focus { border-left: heavy $accent; }
    #explorer-parent { width: 23%; height: 100%; background: $ground; border-right: tall $track; padding: 0 1; text-wrap: nowrap; text-overflow: clip; }
    #explorer-parent:focus { border-left: heavy $accent; }
    #explorer-center { width: 34%; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #explorer-center:focus { border-left: heavy $accent; }
    #explorer-right { width: 1fr; height: 100%; background: $ground; padding: 0 1; text-wrap: nowrap; text-overflow: clip; }
    #explorer-right:focus { border-left: heavy $accent; }

    #event-log { height: 1; background: $panel; padding: 0 1; }
    #event-latest { height: 1; }
    #event-history { display: none; height: 1fr; background: $ground; scrollbar-size: 1 1; }
    #event-history:focus { border-left: heavy $accent; }

    #cockpit-console { height: 7; background: $panel; border-top: tall $accent; }
    #cockpit-queue { width: 50%; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #cockpit-activity { width: 1fr; height: 100%; background: $panel; padding: 0 1; }

    #bash-drawer { height: 11; background: $panel; border-top: tall $accent; }
    #bash-header { height: 1; background: $elevated; padding: 0 1; text-wrap: nowrap; text-overflow: clip; }
    #bash-log { height: 1fr; background: $ground; padding: 0 1; }
    #bash-log:focus { border-left: heavy $accent; }
    #bash-prompt-row { height: 1; background: $elevated; }
    #bash-prompt-prefix { width: 2; height: 1; background: $elevated; color: $accent; text-style: bold; }
    #bash-input { width: 1fr; height: 1; border: none; background: $elevated; color: $ink; padding: 0 1 0 0; }
    #bash-input:focus { background: $selected; border-left: heavy $accent; }

    #key-legend { height: 1; background: $elevated; color: $ink; padding: 0 1; }

    #modal-box { width: 78; max-width: 92%; height: auto; max-height: 90%; padding: 1 2; background: $panel; border: heavy $accent; }
    #help-dialog { width: 100; max-width: 96%; height: 32; max-height: 96%; padding: 1 2; background: $panel; border: heavy $accent; }
    #help-subtitle { color: $dim; height: 1; margin-bottom: 1; }
    #help-scroll { height: 1fr; border-top: tall $track; border-bottom: tall $track; margin-bottom: 1; }
    #modal-title { text-style: bold; color: $accent; margin-bottom: 1; }
    #help-dialog #modal-title { margin-bottom: 0; height: 1; }
    #modal-help { color: $dim; margin-bottom: 1; }
    #modal-error { color: $alert; height: 1; margin-bottom: 1; }
    #folder-path, #name-input, #op-dest, #op-name, #hub-query { height: 1; border: none; padding: 0 1; background: $ground; color: $ink; }
    #folder-path, #name-input, #hub-query { margin-bottom: 1; }
    #folder-path:focus, #name-input:focus, #op-dest:focus, #op-name:focus, #hub-query:focus { background: $selected; border-left: heavy $accent; }
    #hub-dialog { width: 92; max-width: 96%; height: 24; max-height: 92%; padding: 1 2; background: $panel; border: heavy $accent; }
    #hub-chips { height: 1; margin-bottom: 1; }
    #hub-list { height: 1fr; margin-bottom: 1; background: $ground; border: tall $track; }
    #hub-list:focus { border: tall $accent; }
    #hub-list > .option-list--option-highlighted { background: $selected; text-style: bold; }
    #hub-list:focus > .option-list--option-highlighted { background: $selected; text-style: bold; }
    #op-dialog { width: 90; max-width: 96%; height: 26; max-height: 92%; padding: 1 2; background: $panel; border: heavy $accent; }
    #op-title { text-style: bold; color: $accent; height: 1; }
    #op-summary { color: $source; text-style: bold; height: 1; margin-bottom: 1; }
    #op-name-row, #op-dest-row { height: 1; margin-bottom: 1; }
    #op-name-lbl, #op-dest-lbl { width: 13; color: $dim; }
    #op-name, #op-dest { width: 1fr; }
    #op-pins-row { height: 1; margin-bottom: 1; }
    #op-pins-lbl { width: 13; color: $dim; }
    #op-pins-row Button { margin-right: 1; }
    #op-scroll { height: 1fr; border-top: tall $track; border-bottom: tall $track; margin-bottom: 1; }
    #op-buttons { height: 1; }
    #op-buttons Button { margin-right: 1; width: auto; min-width: 6; padding: 0 1; }
    #jump-dialog { width: 82%; max-width: 96; height: 22; max-height: 92%; background: $panel; border: heavy $accent; padding: 1 2; }
    #jump-dialog #modal-title { height: 1; margin-bottom: 1; }
    #jump-input { height: 1; border: none; padding: 0 1; background: $ground; color: $ink; margin: 0 0 1 0; }
    #jump-input:focus { background: $selected; border-left: heavy $accent; }
    #jump-clip-chip { height: 1; color: $accent; background: $elevated; padding: 0 1; margin: 0 0 1 0; }
    #jump-list { height: 1fr; min-height: 4; background: $ground; border: none; margin-bottom: 1; }
    #jump-list:focus { border-left: heavy $accent; }
    #jump-list > .option-list--option-highlighted { background: $selected; color: $accent; text-style: bold; }
    #jump-list:focus > .option-list--option-highlighted { background: $selected; color: $accent; text-style: bold; }
    #jump-error { height: auto; max-height: 2; color: $alert; }
    #help-body { padding: 0; }
    #modal-buttons { height: 1; }
    #modal-buttons Button { margin-right: 1; width: auto; min-width: 6; padding: 0 1; }
    #modal-buttons Button.-textual-compact, #op-buttons Button.-textual-compact { min-width: 6; padding: 0 1; }
    Button { border: none; background: $elevated; color: $ink; }
    Button.-primary { background: $track; color: $ink; }
    Button:focus, Button.-primary:focus { background: $accent; color: $ground; text-style: bold; }

    CompareScreen { align: center middle; background: $ground; }
    #cmp-root { width: 100%; height: 100%; background: $ground; }
    #cmp-header { height: 2; width: 100%; background: $elevated; }
    #cmp-filter-row { height: 1; width: 100%; background: $panel; padding: 0 1; }
    #cmp-filter-input { height: 1; width: 1fr; border: none; background: $ground; color: $ink; padding: 0 1; }
    #cmp-filter-input:focus { background: $selected; border-left: heavy $accent; }
    #cmp-folder-table, #cmp-file-view { width: 100%; height: 1fr; background: $ground; }
    #cmp-footer { height: 1; width: 100%; background: $elevated; color: $dim; padding: 0 1; }

    #cmp-picker-dialog, #cmp-export-dialog, #cmp-sync-dialog, #cmp-hunk-dialog {
        width: 84;
        max-width: 94%;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        background: $panel;
        border: heavy $accent;
    }
    #cmp-picker-dialog Horizontal, #cmp-export-dialog Horizontal, #cmp-sync-dialog Horizontal, #cmp-hunk-dialog Horizontal {
        height: auto;
    }
    #cmp-left-input, #cmp-right-input, #cmp-export-path {
        height: 1;
        border: none;
        padding: 0 1;
        background: $ground;
        color: $ink;
        margin-bottom: 1;
    }
    #cmp-left-input:focus, #cmp-right-input:focus, #cmp-export-path:focus {
        background: $selected;
        border-left: heavy $accent;
    }
    #cmp-picker-error, #cmp-export-error { color: $alert; min-height: 1; height: auto; max-height: 3; margin-bottom: 1; }
    #cmp-sync-summary { color: $source; text-style: bold; height: auto; margin-bottom: 1; }
    #cmp-sync-body, #cmp-hunk-body { height: auto; max-height: 16; margin-bottom: 1; }
    #cmp-picker-dialog Button, #cmp-export-dialog Button, #cmp-sync-dialog Button, #cmp-hunk-dialog Button {
        height: 1;
        width: auto;
        min-width: 6;
        padding: 0 1;
        margin-right: 1;
    }
    #cmp-picker-dialog Button.-textual-compact,
    #cmp-export-dialog Button.-textual-compact,
    #cmp-sync-dialog Button.-textual-compact,
    #cmp-hunk-dialog Button.-textual-compact {
        height: 1;
        width: auto;
        min-width: 6;
        padding: 0 1;
        margin-right: 1;
    }

    .hidden { display: none; }
    """

    BINDINGS = [
        Binding("f", "toggle_explorer", "Explore", show=False),
        Binding("J", "toggle_explorer_places_rail", "Places rail", show=False),
        Binding("alt+v", "jump_clipboard_path", "Clipboard jump", show=False),
        Binding("S", "toggle_dual_split", "Dual split", show=False),
        Binding("alt+z", "toggle_pane_zoom", "Zoom", show=False),
        Binding("C", "compare", "Compare", show=False),
        Binding("backslash", "switch_dual_pane", "Switch Pane A/B", show=False),
        Binding("alt+down", "focus_pane_b", "Focus Pane B", show=False),
        Binding("alt+up", "focus_pane_a", "Focus Pane A", show=False),
        Binding("d", "explorer_cycle_anchor", "Drives", show=False),
        Binding("alt+f", "explorer_toggle_find_scope", "Find scope", show=False),
        Binding("alt+d", "explorer_toggle_deep", "Deep find", show=False),
        Binding("alt+h", "explorer_toggle_hidden", "Hidden", show=False),
        Binding("slash", "focus_filter", "Filter"),
        Binding("ctrl+f", "content_search", "Search", show=False),
        Binding("alt+r", "toggle_search_regex", "Regex", show=False),
        Binding("alt+e", "focus_ext_filter", "Ext filter", show=False),
        Binding("f3", "next_content_match", "Next match", show=False),
        Binding("shift+f3", "prev_content_match", "Prev match", show=False),
        Binding("y", "copy_path", "Path"),
        Binding("p", "pin_toggle", "Pin"),
        Binding("e", "open_os", "Open", show=False),
        Binding("I", "plugin_inspect", "Inspect", show=False),
        Binding("x", "reveal_fm", "Folder", show=False),
        Binding("exclamation_mark", "open_shell", "Shell", show=False),
        Binding("grave_accent", "toggle_bash_drawer(False)", "Bash", show=False),
        Binding("ctrl+t", "toggle_bash_drawer(True)", "Bash Drawer", show=False),
        Binding("alt+b", "toggle_command_shell", "Shell Mode", show=False),
        Binding("alt+y", "bash_copy_output", "Copy Bash", show=False),
        Binding("alt+exclamation_mark,alt+!", "open_fullscreen_bash", "Full Bash", show=False),
        Binding("s", "send_to_tool", "Tools", show=False),
        Binding("colon", "adhoc_pwsh", "PS Cmd", show=False),
        Binding("c", "copy_op", "Copy", show=False),
        Binding("ctrl+c", "copy_op", "Copy", show=False),
        Binding("m", "cut_op", "Cut", show=False),
        Binding("ctrl+x", "cut_op", "Cut", show=False),
        Binding("v", "paste_op", "Paste", show=False),
        Binding("ctrl+v", "paste_op", "Paste", show=False),
        Binding("z", "zip_op", "Zip", show=False),
        Binding("D", "trash_op", "Trash", show=False),
        Binding("delete", "trash_op", "Delete / Trash", show=False),
        Binding("R", "rename_item", "Rename", show=False),
        Binding("n", "new_file", "New file", show=False),
        Binding("N", "new_folder", "New folder", show=False),
        Binding("a", "add_folder", "Add", show=False),
        Binding("ctrl+l", "path_jump", "Jump path", show=False),
        Binding("alt+left", "nav_back", "Back", show=False),
        Binding("alt+right", "nav_forward", "Forward", show=False),
        Binding("backspace", "parent_folder", "Up", show=False),
        Binding("ctrl+o", "quick_jump", "Hub", show=False),
        Binding("left_square_bracket", "prev_group", "Prev grp", show=False),
        Binding("right_square_bracket", "next_group", "Next grp", show=False),
        Binding("ctrl+g", "assign_group", "Group", show=False),
        Binding("r", "rescan", "Rescan", show=False),
        Binding("f5", "rescan", "Refresh", show=False),
        Binding("ctrl+r", "rescan", "Refresh", show=False),
        Binding("o", "cycle_sort", "Order", show=False),
        Binding("O", "cycle_other_explorer_sort", "Sort other pane", show=False),
        Binding("b", "cycle_bars", "Bars", show=False),
        Binding("t", "cycle_palette", "Theme", show=False),
        Binding("alt+t", "cycle_polarity", "Polarity", show=False),
        Binding("w", "cycle_layout_mode", "Layout", show=False),
        Binding("l", "toggle_log", "Log", show=False),
        Binding("X", "clear_marks", "Clear marks", show=False),
        Binding("question_mark", "help", "Keys", show=False),
        Binding("1", "jump_pin(1)", "Pin 1", show=False),
        Binding("2", "jump_pin(2)", "Pin 2", show=False),
        Binding("3", "jump_pin(3)", "Pin 3", show=False),
        Binding("4", "jump_pin(4)", "Pin 4", show=False),
        Binding("5", "jump_pin(5)", "Pin 5", show=False),
        Binding("6", "jump_pin(6)", "Pin 6", show=False),
        Binding("7", "jump_pin(7)", "Pin 7", show=False),
        Binding("8", "jump_pin(8)", "Pin 8", show=False),
        Binding("9", "jump_pin(9)", "Pin 9", show=False),
        Binding("escape", "escape_back", "Back", show=False),
        Binding("Q", "quit_cd", "Quit & cd", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        initial_path: str | Path | None = None,
        *,
        empty: bool = False,
        palette_name: str | None = None,
        bar_form: str | None = None,
        bookmarks_path: str | Path | None = None,
        tools_path: str | Path | None = None,
        ready_file: str = "",
        cd_file: str | Path | None = None,
        explore: bool = False,
        layout_mode: str | None = None,
        fs_watch_enabled: bool = True,
        no_plugins: bool = False,
        plugin_registry: PluginRegistry | None = None,
    ) -> None:
        super().__init__()
        if palette_name is not None and palette_name not in PALETTES:
            raise ValueError(f"Unknown palette: {palette_name}")
        if bar_form is not None and bar_form not in BAR_FORMS:
            raise ValueError(f"Unknown bar form: {bar_form}")
        if layout_mode is not None and layout_mode not in LAYOUT_MODES:
            raise ValueError(f"Unknown layout mode: {layout_mode}")

        self.bookmarks = BookmarkStore(storage_path=bookmarks_path)
        self.bookmarks.load()

        saved_pal = self.bookmarks.get_pref("palette", "corgi")
        saved_bar = self.bookmarks.get_pref("bar_form", "block")
        saved_sort = self.bookmarks.get_pref("sort_mode", "name_asc")
        saved_exp_fsort = self.bookmarks.get_pref("explorer_folder_sort", "name_asc")
        saved_exp_filesort = self.bookmarks.get_pref("explorer_file_sort", "name_asc")
        saved_pane_b_sort = self.bookmarks.get_pref("dual_pane_b_sort", "name_asc")
        saved_layout = self.bookmarks.get_pref("layout_mode", "auto")

        self.palette_name = palette_name if palette_name is not None else (saved_pal if saved_pal in PALETTES else "corgi")
        self.bar_form = bar_form if bar_form is not None else (saved_bar if saved_bar in BAR_FORMS else "block")
        self.layout_mode = layout_mode if layout_mode is not None else (saved_layout if saved_layout in LAYOUT_MODES else "auto")
        self.cockpit_console_open: bool = True
        self.last_tool_snippet: str = ""
        self.last_tool_ok: bool | None = None
        self.active_group = DEFAULT_GROUP
        self.marked = MarkedQueue()
        self.root: Entry | None = None
        self.nodes_by_key: dict[str, Entry] = {}
        self.parents_by_key: dict[str, str | None] = {}
        self.expanded: set[str] = set()
        self._expanded_by_root: dict[str, set[str]] = {}
        self.sort_mode = saved_sort if saved_sort in SORT_MODES else "name_asc"
        self.filter_query = ""
        self.search_input_mode = "name"  # "name" | "content"
        self.search_regex_mode = False
        self.content_search_active = False
        self.content_search_running = False
        self.content_query = ""
        self.content_matches: dict[str, FileMatch] = {}
        self.content_match_cursor: int = 0
        self._last_match_preview_key: str = ""
        self.search_generation = 0
        self._search_cancel: threading.Event | None = None
        self.narrow_show_inspector = False
        self.zoomed_pane: str | None = None
        self.log_open = False
        self.scan_generation = 0
        self.scan_running = False
        self.scan_dirs = 0
        self.scan_found = 0
        self.scan_issues = 0
        self.active_scanner: MetadataScanner | None = None
        self._preview_cache: dict[tuple[str, float | None, int | None, bool, int], FilePreview] = {}
        self._initial_path = str(initial_path) if initial_path else ""
        self._start_empty = empty
        self._ready_file = Path(ready_file) if ready_file else None
        self._cd_file = Path(cd_file) if cd_file else None
        self._tools_path = Path(tools_path) if tools_path else None

        # Option 3 Miller Explorer & Root Finder state
        self.health_cache = PathHealthCache()
        self.pin_health_generation: int = 0
        self._pin_health_cancel: threading.Event | None = None
        self.view_mode: str = "explorer" if explore else "workbench"
        self.explorer_anchors: tuple[AnchorRoot, ...] = list_system_anchors()
        self.explorer_dir: str = ""
        self.explorer_parent_dir: str | None = None
        self.explorer_parent_folders: tuple[FolderItem, ...] = ()
        self.explorer_center_listing: DirListing = DirListing(path="", folders=(), files=())
        self.explorer_right_listing: DirListing = DirListing(path="", folders=(), files=())
        self.explorer_folder_cursor: int = 0
        self.explorer_right_cursor: int = 0
        self.explorer_right_generation: int = 0
        self._explorer_right_cancel: threading.Event | None = None
        self.explorer_probe_generation: int = 0
        self._explorer_probe_cancel: threading.Event | None = None
        self.explorer_show_hidden: bool = False
        self.explorer_narrow_show_files: bool = False
        self.explorer_finder_active: bool = False
        self.explorer_find_root: str = ""
        self.explorer_find_root_folders: tuple[FolderItem, ...] = ()
        self.explorer_find_query: str = ""
        self.explorer_find_scope: str = "all"  # "all" | "folders"
        self.explorer_find_hits: tuple[FindHit, ...] = ()
        self.explorer_find_dirs: int = 0
        self.explorer_find_running: bool = False
        self.explorer_find_truncated: bool = False
        self.explorer_find_deep: bool = False
        self.explorer_find_stop_reason: str = ""
        self.explorer_find_skipped_mounts: int = 0
        self.explorer_find_last_seq: int = 0
        self.explorer_find_generation: int = 0
        self.explorer_folder_sort: str = saved_exp_fsort if saved_exp_fsort in EXPLORER_FOLDER_SORTS else "name_asc"
        self.explorer_file_sort: str = saved_exp_filesort if saved_exp_filesort in EXPLORER_FILE_SORTS else "name_asc"
        self.explorer_find_sort: str = "rank"
        self._explorer_find_cancel: threading.Event | None = None
        # Explorer inside-file content search state (inc-5)
        self.explorer_content_active: bool = False
        self.explorer_content_running: bool = False
        self.explorer_content_root: str = ""
        self.explorer_content_query: str = ""
        self.explorer_content_hits: tuple[ContentHit, ...] = ()
        self.explorer_content_dirs: int = 0
        self.explorer_content_searched: int = 0
        self.explorer_content_scanned_pdfs: int = 0
        self.explorer_content_engine: str = ""
        self.explorer_content_stop_reason: str = ""
        self.explorer_content_generation: int = 0
        self.explorer_content_last_seq: int = 0
        self._explorer_content_cancel: threading.Event | None = None
        self._explorer_preview_gen: int = 0
        self._explorer_preview_timer: Timer | None = None
        self._explorer_preview_in_flight: bool = False
        self._explorer_preview_inflight_target: tuple[str, float | None, int | None, int, str, bool] | None = None
        self._explorer_folder_cache: dict[str, DirListing] = {}
        self._explorer_last_focus_pane: str = "center"
        self._explorer_dossier_sig: tuple[object, ...] | None = None
        self.explorer_mark_anchor_center: int | None = None
        self.explorer_mark_anchor_right: int | None = None
        self.explorer_visual_pane: str = ""
        self.explorer_visual_anchor: int | None = None
        self._explorer_visual_span_paths: set[str] = set()
        self._explorer_visual_preexisting: set[str] = set()
        self._pending_workbench_select_path: str = ""

        # Option A Stacked Dual-Folder Split (Pane B) state
        self.dual_open: bool = False
        self.dual_active_pane: str = "A"  # "A" | "B"
        self.pane_b_dir: str = ""
        self.pane_b_listing: DirListing = DirListing(path="", folders=(), files=())
        self.pane_b_cursor: int = 0
        self.pane_b_sort: str = saved_pane_b_sort if saved_pane_b_sort in EXPLORER_FILE_SORTS else "name_asc"
        self.pane_b_mark_anchor: int | None = None
        self.pane_b_visual_anchor: int | None = None
        self._pane_b_visual_span_paths: set[str] = set()
        self._pane_b_visual_preexisting: set[str] = set()
        self._pane_b_folder_cache: dict[str, DirListing] = {}
        self.pane_b_probe_generation: int = 0
        self._pane_b_probe_cancel: threading.Event | None = None

        # Smart Places discovery & per-pane navigation history (inc-3)
        self.smart_places: tuple[SmartPlace, ...] = ()
        self.places_generation: int = 0
        self._places_cancel: threading.Event | None = None
        self._nav_back: dict[str, list[str]] = {"workbench": [], "pane_b": [], "explorer": []}
        self._nav_forward: dict[str, list[str]] = {"workbench": [], "pane_b": [], "explorer": []}
        self._nav_current: dict[str, str] = {}
        self._nav_replaying: bool = False

        # Explorer Places rail & inline clipboard jump state (inc-4)
        self.explorer_places_rail: bool = False
        self.explorer_places_cursor: int = 0
        self.clipboard_jump_path: ClipboardPath | None = None

        # Built-in Bash Terminal Drawer & shell preference state (inc-6)
        raw_shell = str(self.bookmarks.get_pref("command_shell", "bash") or "bash").strip().lower()
        self.command_shell_pref: str = raw_shell if raw_shell in {"bash", "powershell"} else "bash"
        self.bash_backend: BashBackend | None = detect_bash_backend()
        self.bash_runner: BashRunner = BashRunner()
        self.bash_drawer_open: bool = False
        self.bash_running: bool = False
        self.bash_generation: int = 0
        self.bash_last_exit: int | None = None
        self.bash_cwd: str = ""
        self._bash_prev_focus_id: str = ""

        # Local filesystem auto-detection watcher state (v2.1 inc-1)
        self.fs_watch_enabled: bool = bool(fs_watch_enabled)
        self._fs_watch_snapshots: dict[str, DirectoryWatchSnapshot] = {}
        self._fs_watch_generation: int = 0
        self._fs_watch_cancel: threading.Event | None = None
        self._fs_watch_in_flight: bool = False
        self._fs_watch_timer: Timer | None = None

        # External plugin seam state (v2.3 inc-2)
        self.no_plugins: bool = bool(no_plugins)
        self.plugin_registry: PluginRegistry = (
            plugin_registry
            if plugin_registry is not None
            else discover_plugins(cli_no_plugins=self.no_plugins)
        )
        self._active_plugin_match: LoadedPlugin | None = None
        self._active_plugin_match_memo: tuple[tuple[str, bool, bool], LoadedPlugin | None] | None = None
        self._plugin_dossier_cache: dict[
            tuple[str, str, float | None, int | None, int, str],
            DossierPluginResult,
        ] = {}
        self._plugin_dossier_gen: int = 0
        self._plugin_dossier_inflight_key: tuple[str, str, str, float | None, int | None, int, str] | None = None
        self._logged_plugin_diag_keys: set[tuple[str, str | None, str]] = set()

        # Live non-blocking file clipboard state (v2.4 inc-3)
        self._file_clipboard: tuple[FileClipboardMode, tuple[str, ...]] | None = None
        self._clipboard_generation: int = 0
        self._paste_in_flight: bool = False
        self._paste_cancel: threading.Event | None = None

        for th in THEMES:
            self.register_theme(th)
        self.theme = self.palette_name

    @property
    def pal(self) -> dict[str, str]:
        return PALETTES[self.palette_name].tokens

    @property
    def is_big_screen(self) -> bool:
        w = self.size.width or 0
        if self.layout_mode == "compact":
            return False
        if self.layout_mode == "big":
            return w >= BIG_SCREEN_MIN_WIDTH
        return w >= BIG_SCREEN_AUTO_WIDTH

    @property
    def is_cockpit_open(self) -> bool:
        h = self.size.height or 0
        return (
            (not self.dual_open)
            and (not self.bash_drawer_open)
            and self.is_big_screen
            and h >= COCKPIT_MIN_HEIGHT
            and self.cockpit_console_open
        )

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def compose(self) -> ComposeResult:
        yield TopBar(id="top-bar")
        with Horizontal(id="filter-row"):
            yield Static(id="search-mode-pill")
            yield Input(placeholder="/ filter files & folders · Esc clears", id="filter-input")
            yield Static(id="filter-badge")
        yield Static(id="regex-cheat-strip", classes="hidden")
        with Horizontal(id="workspace"):
            yield QuickDock(id="dock")
            with Vertical(id="center-stack"):
                yield _SearchFolioTree(id="tree")
                with Horizontal(id="explorer-row", classes="hidden"):
                    yield MillerParentPane(id="explorer-parent", classes="hidden")
                    yield MillerCurrentPane(id="explorer-center", classes="hidden")
                    yield ExplorerFilesFinderPane(id="explorer-right", classes="hidden")
                yield SecondaryFolderPane(id="pane-b", classes="hidden")
            yield DossierInspector(id="inspector")
        self.event_log = EventLog()
        yield self.event_log
        self.cockpit = CockpitConsole()
        yield self.cockpit
        self.bash_drawer = BashDrawer(id="bash-drawer", classes="hidden")
        yield self.bash_drawer
        yield KeyLegendBar(id="key-legend")

    def on_mount(self) -> None:
        self._sync_polarity_classes()
        self.bookmarks.load()
        groups = self.bookmarks.groups()
        saved_grp = self.bookmarks.get_pref("active_group", "")
        self.active_group = saved_grp if saved_grp in groups else groups[0]
        if self.bookmarks.storage_error:
            self.log_event(self.bookmarks.storage_error, severity="warning")

        if self.plugin_registry.disabled:
            self.log_event("Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)", severity="warning")
        elif self.plugin_registry.plugins:
            labels = ", ".join(
                sanitize_plugin_text(p.label, max_len=MAX_PLUGIN_LABEL_LEN)
                for p in self.plugin_registry.plugins
            )
            self.log_event(
                f"Plugins loaded ({len(self.plugin_registry.plugins)}): {labels}",
                severity="information",
            )
        for diag in self.plugin_registry.diagnostics:
            self._log_plugin_diagnostic(diag, dedupe=False)

        if self.view_mode == "explorer":
            seed = self._resolve_startup_folder() or _safe_cwd()
            if seed:
                self._seed_explorer_from_path(seed, prefer_parent=False)
            else:
                self.log_event("Startup directory unavailable · press a to add a folder", severity="error")
            self._refresh_clipboard_jump_path()
            self._sync_places_cursor(self.explorer_places_rail_items())
            self.refresh_surfaces()
            self.query_one("#explorer-center", MillerCurrentPane).focus()
        elif not self._start_empty:
            target = self._resolve_startup_folder()
            if target is not None:
                self.load_folder(target)
            else:
                self.log_event("No folder open · press a to add a folder")
        self._dispatch_pin_health_refresh()
        self._dispatch_places_refresh()
        self._dispatch_fs_watch_poll(reason="seed")
        if self.fs_watch_enabled:
            self._fs_watch_timer = self.set_interval(
                DEFAULT_WATCH_POLL_SECONDS,
                self._on_fs_watch_tick,
            )
        self.call_after_refresh(self._after_mount_ready)

    def _after_mount_ready(self) -> None:
        self.refresh_surfaces()
        if self.view_mode == "explorer":
            self.query_one("#explorer-center", MillerCurrentPane).focus()
        else:
            self.query_one("#tree", FolioTree).focus()
        if self._ready_file is not None and not self.scan_running:
            self._signal_ready()

    def _signal_ready(self) -> None:
        if self._ready_file is not None:
            self._ready_file.parent.mkdir(parents=True, exist_ok=True)
            self._ready_file.write_text("ready", encoding="utf-8")
            self._ready_file = None

    def _resolve_startup_folder(self) -> str | None:
        if self._initial_path:
            if safe_is_dir(self._initial_path):
                resolved = safe_resolve(self._initial_path)
                if resolved:
                    return resolved
            self.log_event(f"Startup folder unavailable: {self._initial_path}", severity="error")
        if self.bookmarks.last_root:
            if safe_is_dir(self.bookmarks.last_root):
                resolved_last = safe_resolve(self.bookmarks.last_root)
                if resolved_last:
                    return resolved_last
            self.log_event(f"Last folder unavailable: {self.bookmarks.last_root}", severity="error")
        cwd = _safe_cwd()
        return cwd if cwd else None

    def on_unmount(self) -> None:
        self._stop_fs_watch()
        self._cancel_explorer_preview()
        self._cancel_plugin_dossier_worker()
        self._cancel_explorer_nav_workers()
        self._cancel_pin_health_worker()
        self._cancel_places_worker()
        self._cancel_pane_b_probe_worker()
        if self.active_scanner is not None:
            self.active_scanner.cancel()
            self.active_scanner = None
        self.scan_generation += 1
        if self._search_cancel is not None:
            self._search_cancel.set()
        self.search_generation += 1
        if self._explorer_find_cancel is not None:
            self._explorer_find_cancel.set()
        self.explorer_find_generation += 1
        if self._explorer_content_cancel is not None:
            self._explorer_content_cancel.set()
        self.explorer_content_generation += 1
        self.bash_generation += 1
        self.bash_runner.cancel()
        if self._paste_cancel is not None:
            self._paste_cancel.set()
            self._paste_cancel = None

    def on_app_focus(self, _event: AppFocus) -> None:
        self._dispatch_fs_watch_poll(reason="focus")

    def _on_fs_watch_tick(self) -> None:
        self._dispatch_fs_watch_poll(reason="timer")

    def _cancel_fs_watch_worker(self) -> None:
        if self._fs_watch_cancel is not None:
            self._fs_watch_cancel.set()
        self._fs_watch_generation += 1
        self._fs_watch_in_flight = False

    def _stop_fs_watch(self) -> None:
        timer = self._fs_watch_timer
        self._fs_watch_timer = None
        if timer is not None:
            try:
                timer.stop()
            except Exception:
                pass
        self._cancel_fs_watch_worker()

    def _collect_watched_local_dirs(self, extra_paths: Sequence[str] = ()) -> tuple[str, ...]:
        candidates: list[str] = []
        for p in extra_paths:
            if p:
                candidates.append(p)
        if self.view_mode == "explorer":
            if self.explorer_dir:
                candidates.append(self.explorer_dir)
            if self.explorer_right_listing.path:
                candidates.append(self.explorer_right_listing.path)
            if self.dual_open and self.pane_b_dir:
                candidates.append(self.pane_b_dir)
            if self.explorer_parent_dir:
                candidates.append(self.explorer_parent_dir)
        else:
            if self.root is not None and self.root.path:
                candidates.append(self.root.path)
            if self.dual_open and self.pane_b_dir:
                candidates.append(self.pane_b_dir)
            for exp_key in sorted(self.expanded):
                node = self.nodes_by_key.get(exp_key)
                if node is not None and node.kind == "folder" and node.path:
                    candidates.append(node.path)

        result: list[str] = []
        seen: set[str] = set()
        for raw in candidates:
            if len(result) >= MAX_WATCHED_DIRS:
                break
            k = _safe_norm_key(raw)
            if not k or k in seen:
                continue
            if not is_watchable_local_dir(raw, health_cache=self.health_cache):
                continue
            seen.add(k)
            result.append(raw)
        return tuple(result)

    def _dispatch_fs_watch_poll(
        self,
        *,
        reason: str = "timer",
        force_paths: Sequence[str] = (),
    ) -> int:
        if not self.is_running:
            return 0
        if reason in {"timer", "focus"} and isinstance(self.screen, ModalScreen):
            return 0
        if reason == "timer":
            if not self.fs_watch_enabled:
                return 0
            if self._fs_watch_in_flight:
                return 0
            if self.view_mode != "explorer" and self.scan_running:
                return 0
        else:
            self._cancel_fs_watch_worker()

        watchable_force: list[str] = []
        seen_force: set[str] = set()
        for fp in force_paths:
            fk = _safe_norm_key(fp)
            if fk and fk not in seen_force and is_watchable_local_dir(fp, health_cache=self.health_cache):
                seen_force.add(fk)
                watchable_force.append(fp)

        dirs = self._collect_watched_local_dirs(extra_paths=watchable_force)
        if not dirs:
            return 0

        self._fs_watch_generation += 1
        gen = self._fs_watch_generation
        cancel_ev = threading.Event()
        self._fs_watch_cancel = cancel_ev
        self._fs_watch_in_flight = True
        prev_copy = dict(self._fs_watch_snapshots)
        hcache = self.health_cache
        force_keys = frozenset(seen_force)
        watched_keys = frozenset(_safe_norm_key(d) for d in dirs if _safe_norm_key(d))

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            curr = capture_many_snapshots(
                dirs,
                max_entries=DEFAULT_WATCH_MAX_ENTRIES,
                max_dirs=MAX_WATCHED_DIRS,
                health_cache=hcache,
                cancel_event=cancel_ev,
            )
            if cancel_ev.is_set():
                return
            if reason == "seed":
                changed_tuple: tuple[str, ...] = ()
            else:
                changed_map: dict[str, str] = {}
                for p in detect_changed_dirs(prev_copy, curr):
                    ck = _safe_norm_key(p)
                    if ck:
                        changed_map[ck] = p
                if reason == "bash":
                    for fk in force_keys:
                        if fk in curr and fk not in prev_copy and fk not in changed_map:
                            changed_map[fk] = curr[fk].path
                elif reason == "focus":
                    for wk in watched_keys:
                        if wk in curr and wk not in prev_copy and wk not in changed_map:
                            changed_map[wk] = curr[wk].path
                changed_tuple = tuple(sorted(changed_map.values()))
            try:
                self.post_message(FsWatchChangeMessage(gen, reason, curr, changed_tuple))
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name=f"folio-fswatch-{gen}", daemon=True).start()
        return gen

    def on_fs_watch_change_message(self, message: FsWatchChangeMessage) -> None:
        if message.generation != self._fs_watch_generation:
            return
        self._fs_watch_in_flight = False
        modal_open = self.is_running and isinstance(self.screen, ModalScreen)
        suppressed_keys = (
            {_safe_norm_key(d) for d in message.changed_dirs} - {""}
            if (modal_open and message.changed_dirs)
            else set()
        )
        if message.snapshots:
            for snap_k, snap_val in message.snapshots.items():
                # Never absorb changed directories into baseline while a modal suppresses UI sync (F-13)
                if snap_k in suppressed_keys:
                    continue
                self._fs_watch_snapshots[snap_k] = snap_val
            if len(self._fs_watch_snapshots) > MAX_WATCH_SNAPSHOT_CACHE:
                active_keys = {_safe_norm_key(p) for p in self._collect_watched_local_dirs()} - {""}
                for stale_key in list(self._fs_watch_snapshots.keys()):
                    if len(self._fs_watch_snapshots) <= MAX_WATCH_SNAPSHOT_CACHE:
                        break
                    if stale_key not in active_keys:
                        self._fs_watch_snapshots.pop(stale_key, None)
                while len(self._fs_watch_snapshots) > MAX_WATCH_SNAPSHOT_CACHE:
                    oldest_key = next(iter(self._fs_watch_snapshots))
                    self._fs_watch_snapshots.pop(oldest_key, None)
        if message.changed_dirs and not modal_open:
            self._apply_quiet_fs_changes(message.changed_dirs, reason=message.reason)

    def _scan_single_dir_metadata(self, path: str) -> DirectoryMetadata | None:
        """Fast bounded 1-level os.scandir snapshot as DirectoryMetadata without following symlinks (F-15)."""
        if not is_watchable_local_dir(path, health_cache=self.health_cache):
            return None
        target_st = safe_stat(path, follow_symlinks=False)
        if not is_safe_traversable_dir_stat(target_st):
            return None
        native = to_native_path(path)
        if not native:
            return None

        def _open_scandir(target: str):
            try:
                return os.scandir(target)
            except OSError as exc:
                if is_denied_error(exc):
                    raise
                plain = strip_local_extended_prefix(target)
                if not plain:
                    raise
                return os.scandir(plain)

        entries: list[EntryMetadata] = []
        child_dirs = 0
        direct_files = 0
        direct_bytes = 0
        entry_issues = 0
        buckets: Counter[str] = Counter()
        try:
            with _open_scandir(native) as iterator:
                for item in iterator:
                    if len(entries) >= DEFAULT_WATCH_MAX_ENTRIES:
                        return None
                    entry_path = os.path.join(path, item.name)
                    error: str | None = None
                    meta = None
                    is_link = False
                    is_dir = False
                    try:
                        is_link = bool(item.is_symlink())
                        if not is_link:
                            is_junction_fn = getattr(item, "is_junction", None)
                            if callable(is_junction_fn) and is_junction_fn():
                                is_link = True
                        is_dir = (not is_link) and bool(item.is_dir(follow_symlinks=False))
                    except OSError as exc:
                        if is_denied_error(exc):
                            error = f"Access denied: {exc}"
                        else:
                            error = f"Metadata unavailable: {exc}"
                        is_dir = False

                    if error is None:
                        try:
                            meta = item.stat(follow_symlinks=False)
                        except OSError as exc:
                            if is_denied_error(exc):
                                error = f"Access denied: {exc}"
                                is_dir = False
                            else:
                                meta = safe_stat(entry_path, follow_symlinks=False)
                                if meta is None:
                                    error = f"Metadata unavailable: {exc}"
                                    is_dir = False

                    if meta is not None:
                        reparse_link = is_link_reparse_stat(meta)
                        is_link = is_link or reparse_link
                        if is_dir:
                            if getattr(meta, "st_mode", None) is not None:
                                is_dir = (not is_link) and is_safe_traversable_dir_stat(meta)
                            else:
                                is_dir = not is_link
                    elif error is None:
                        error = "Metadata unavailable"
                        is_dir = False

                    if error:
                        entry_issues += 1

                    st_size = getattr(meta, "st_size", None) if meta is not None else None
                    st_mtime = getattr(meta, "st_mtime", None) if meta is not None else None
                    st_ctime = getattr(meta, "st_ctime", None) if meta is not None else None

                    if is_dir:
                        child_dirs += 1
                    else:
                        direct_files += 1
                        if st_size is not None:
                            direct_bytes += st_size
                        _, bucket = classify_suffix(item.name, is_dir=False, is_link=is_link)
                        buckets[bucket] += 1
                    entries.append(
                        EntryMetadata(
                            path=entry_path,
                            name=item.name,
                            is_dir=is_dir,
                            size=(0 if is_dir else st_size),
                            modified=st_mtime,
                            created=st_ctime,
                            error=error,
                            is_link=is_link,
                        )
                    )
        except (PermissionError, OSError, RuntimeError, ValueError):
            return None
        return DirectoryMetadata(
            path=path,
            entries=tuple(entries),
            direct_files=direct_files,
            direct_bytes=direct_bytes,
            direct_buckets=tuple(sorted(buckets.items())),
            discovered_directories=1 + child_dirs,
            scanned_directories=1,
            issues=entry_issues,
            scanned_at=time.time(),
        )

    def _apply_quiet_fs_changes(self, changed_dirs: Sequence[str], *, reason: str = "timer") -> bool:
        changed_by_key: dict[str, str] = {}
        for d in changed_dirs:
            k = _safe_norm_key(d)
            if k:
                changed_by_key[k] = d
        if not changed_by_key:
            return False

        try:
            prev_focused = self.focused
        except Exception:
            prev_focused = None

        updated = False

        if self.view_mode == "explorer":
            for k in changed_by_key:
                self._explorer_folder_cache.pop(k, None)
            self._explorer_dossier_sig = None

            pkeys = self._explorer_pinned_keys()
            exp_key = _safe_norm_key(self.explorer_dir) if self.explorer_dir else ""
            parent_key = _safe_norm_key(self.explorer_parent_dir) if self.explorer_parent_dir else ""
            right_key = _safe_norm_key(self.explorer_right_listing.path) if self.explorer_right_listing.path else ""

            cur_fl = self._explorer_highlighted_file()
            keep_file = cur_fl.path if cur_fl is not None else ""  # type: ignore[attr-defined]
            center_updated = False

            if exp_key and exp_key in changed_by_key and safe_is_dir(self.explorer_dir):
                prev_sub = self._explorer_highlighted_folder()
                keep_sub_key = _safe_norm_key(prev_sub.path) if prev_sub is not None else ""
                self.explorer_center_listing = list_directory_split(
                    self.explorer_dir,
                    show_hidden=self.explorer_show_hidden,
                    folder_sort=self.explorer_folder_sort,
                    file_sort=self.explorer_file_sort,
                    pinned_keys=pkeys,
                    health_cache=self.health_cache,
                )
                folders = self.explorer_center_listing.folders
                if not folders:
                    self.explorer_folder_cursor = 0
                else:
                    found_idx = -1
                    if keep_sub_key:
                        for idx, item in enumerate(folders):
                            if _safe_norm_key(item.path) == keep_sub_key and item.access == "ok":
                                found_idx = idx
                                break
                    if found_idx < 0:
                        found_idx = _first_accessible_folder_index(folders)
                    self.explorer_folder_cursor = found_idx
                center_updated = True
                updated = True

            if (
                parent_key
                and parent_key in changed_by_key
                and self.explorer_parent_dir
                and safe_is_dir(self.explorer_parent_dir)
            ):
                self.explorer_parent_folders = list_directory_split(
                    self.explorer_parent_dir,
                    show_hidden=self.explorer_show_hidden,
                    folder_sort=self.explorer_folder_sort,
                    pinned_keys=pkeys,
                    health_cache=self.health_cache,
                ).folders
                updated = True

            if not self.explorer_drawer_active:
                expected_right = self._explorer_expected_right_target()
                expected_right_key = _safe_norm_key(expected_right) if expected_right else ""
                if (
                    center_updated
                    or (right_key and right_key in changed_by_key)
                    or (expected_right_key and expected_right_key in changed_by_key)
                ):
                    if expected_right:
                        self._explorer_folder_cache.pop(expected_right_key, None)
                        if expected_right_key == exp_key and center_updated:
                            self.explorer_right_listing = self.explorer_center_listing
                            if keep_file and self.explorer_right_listing.files:
                                want = _safe_norm_key(keep_file)
                                self.explorer_right_cursor = next(
                                    (
                                        i
                                        for i, fl in enumerate(self.explorer_right_listing.files)
                                        if _safe_norm_key(fl.path) == want
                                    ),
                                    0,
                                )
                            else:
                                self.explorer_right_cursor = 0
                        self._explorer_dispatch_right_listing(expected_right, preserve_file=keep_file)
                    updated = True

        if self.view_mode != "explorer" and self.root is not None:
            root_key = _safe_norm_key(self.root.path)
            wb_updated = False
            for k, raw_dir in changed_by_key.items():
                node = self.root if k == root_key else self.nodes_by_key.get(k)
                if node is None or node.kind != "folder":
                    continue
                target_path = node.path or raw_dir
                meta = self._scan_single_dir_metadata(target_path)
                if meta is None:
                    continue
                stamp = datetime.fromtimestamp(meta.scanned_at).strftime("%H:%M:%S")
                apply_directory_update(
                    self.root,
                    self.nodes_by_key,
                    self.parents_by_key,
                    meta,
                    self.scan_generation,
                    stamp,
                )
                wb_updated = True
            if wb_updated:
                try:
                    self.query_one("#tree", FolioTree).rebuild(preserve=True)
                except Exception:
                    pass
                updated = True

        if self.dual_open and self.pane_b_dir:
            pb_key = _safe_norm_key(self.pane_b_dir)
            if pb_key and pb_key in changed_by_key:
                for k in changed_by_key:
                    self._pane_b_folder_cache.pop(k, None)
                cur_b = self._pane_b_selected_entry()
                keep_b = cur_b.path if cur_b is not None else ""
                self.pane_b_refresh(preserve_path=keep_b, refresh=False)
                updated = True

        if updated and self.is_running:
            self.refresh_surfaces()
            if prev_focused is not None and self.focused is not prev_focused:
                try:
                    if not prev_focused.has_class("hidden") and prev_focused.is_mounted:
                        prev_focused.focus()
                except Exception:
                    pass
        return updated

    def _cancel_pin_health_worker(self) -> None:
        if self._pin_health_cancel is not None:
            self._pin_health_cancel.set()
            self._pin_health_cancel = None
        self.pin_health_generation += 1

    def _dispatch_pin_health_refresh(self) -> int:
        if self._pin_health_cancel is not None:
            self._pin_health_cancel.set()
        self.pin_health_generation += 1
        gen = self.pin_health_generation
        cancel_ev = threading.Event()
        self._pin_health_cancel = cancel_ev

        paths: list[str] = []
        seen: set[str] = set()
        for bm in self.bookmarks.pins:
            key = _safe_norm_key(bm.path)
            if key and key not in seen:
                seen.add(key)
                paths.append(bm.path)
        for anc in self.explorer_anchors:
            key = _safe_norm_key(anc.path)
            if key and key not in seen:
                seen.add(key)
                paths.append(anc.path)

        probe_paths = tuple(paths)
        if not probe_paths or not self.is_running:
            return gen

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            access_map = probe_folder_access_map(
                probe_paths,
                health_cache=None,
                cancel_event=cancel_ev,
            )
            if cancel_ev.is_set():
                return
            self.post_message(PinHealthMessage(gen, access_map))

        self.run_worker(
            _worker,
            name=f"pin-health-{gen}",
            group="folio-pin-health",
            thread=True,
            exclusive=False,
        )
        return gen

    def on_pin_health_message(self, message: PinHealthMessage) -> None:
        if message.generation != self.pin_health_generation:
            return
        if not message.access_map:
            return
        for path, state in message.access_map.items():
            self.health_cache.set(path, state)
        if self.is_running:
            try:
                self.query_one("#dock", QuickDock).refresh()
            except Exception:
                pass
            if self.explorer_is_places_rail_active():
                self._sync_places_cursor(self.explorer_places_rail_items())
                try:
                    self.query_one("#explorer-parent", MillerParentPane).refresh()
                except Exception:
                    pass

    def _cancel_places_worker(self) -> None:
        if self._places_cancel is not None:
            self._places_cancel.set()
            self._places_cancel = None
        self.places_generation += 1

    def _build_health_snapshot(self) -> dict[str, AccessState]:
        """Collect cached access states on UI thread into a plain snapshot dict."""
        snapshot: dict[str, AccessState] = {}
        seen: set[str] = set()
        candidates: list[str] = []
        for bm in self.bookmarks.all_pins:
            candidates.append(bm.path)
        for rec in self.bookmarks.recents:
            candidates.append(rec.path)
        for anc in self.explorer_anchors:
            candidates.append(anc.path)
        for sp in self.smart_places:
            candidates.append(sp.path)
        for path in candidates:
            key = _place_norm_key(path)
            if not key or key in seen:
                continue
            seen.add(key)
            state = self.health_cache.get(path)
            if state is not None:
                snapshot[path] = state
        return snapshot

    def _dispatch_places_refresh(self) -> int:
        if self._places_cancel is not None:
            self._places_cancel.set()
        self.places_generation += 1
        gen = self.places_generation
        cancel_ev = threading.Event()
        self._places_cancel = cancel_ev

        if not self.is_running:
            return gen

        pinned_keys = frozenset(
            k for k in (_place_norm_key(b.path) for b in self.bookmarks.pins) if k
        )
        dismissed_keys = frozenset(self.bookmarks.dismissed_places)
        health_snapshot = MappingProxyType(self._build_health_snapshot())

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            places = discover_places(
                pinned_keys=pinned_keys,
                dismissed_keys=dismissed_keys,
                health_cache=health_snapshot,
                cancel_event=cancel_ev,
            )
            if cancel_ev.is_set():
                return
            self.post_message(PlacesDiscoveredMessage(gen, places))

        self.run_worker(
            _worker,
            name=f"places-discover-{gen}",
            group="folio-places",
            thread=True,
            exclusive=False,
        )
        return gen

    def on_places_discovered_message(self, message: PlacesDiscoveredMessage) -> None:
        if message.generation != self.places_generation:
            return
        filtered: list[SmartPlace] = []
        for place in message.places:
            if place.is_remote or is_network_path(place.path):
                cached = self._cached_health_state(place.path)
                if cached in {"denied", "offline"}:
                    continue
            filtered.append(place)
        self.smart_places = tuple(filtered)
        self._sync_places_cursor(self.explorer_places_rail_items())
        if self.is_running and not isinstance(self.screen, ModalScreen):
            try:
                self.refresh_surfaces()
            except Exception:
                pass

    def _active_nav_pane(self) -> str:
        """Unified active navigation pane precedence: pane_b -> explorer -> workbench."""
        if self._is_pane_b_active():
            return "pane_b"
        if self.view_mode == "explorer":
            return "explorer"
        return "workbench"

    def _current_dir_for_pane(self, pane: str) -> str:
        if pane == "pane_b":
            return self.pane_b_dir or ""
        if pane == "explorer":
            return self.explorer_dir or ""
        return self.root.path if self.root is not None else ""

    def _record_nav_visit(self, pane: str, path: str) -> None:
        """Record a directory visit in the bounded per-pane navigation stack."""
        if self._nav_replaying or pane not in self._nav_back:
            return
        if not is_valid_path_input(path):
            return
        new_key = _safe_norm_key(path)
        if not new_key:
            return
        prev = self._nav_current.get(pane, "")
        prev_key = _safe_norm_key(prev) if prev else ""
        if prev and prev_key and prev_key != new_key:
            stack = self._nav_back[pane]
            if not stack or _safe_norm_key(stack[-1]) != prev_key:
                stack.append(prev)
                if len(stack) > MAX_NAV_HISTORY:
                    del stack[:-MAX_NAV_HISTORY]
            self._nav_forward[pane].clear()
        self._nav_current[pane] = path

    def _step_nav_history(self, direction: str) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        pane = self._active_nav_pane()
        if direction == "back":
            src_stack = self._nav_back[pane]
            dst_stack = self._nav_forward[pane]
            label = "Back"
        else:
            src_stack = self._nav_forward[pane]
            dst_stack = self._nav_back[pane]
            label = "Forward"

        if not src_stack:
            self.log_event(f"No {label.lower()} history for {pane}")
            return

        target = src_stack.pop()
        if not is_valid_path_input(target):
            self.log_event(f"{label} folder invalid: {_single_line(str(target))}", severity="warning")
            return

        if is_network_path(target):
            cached = self.health_cache.get(target)
            if cached is None:
                trimmed = target.rstrip("\\/")
                if trimmed and trimmed != target:
                    cached = self.health_cache.get(trimmed)
            if cached in {"denied", "offline"}:
                self.log_event(f"{label} folder {cached}: {_single_line(target)}", severity="warning")
                return

        if not safe_is_dir(target):
            self.health_cache.set(target, "offline")
            self.log_event(f"{label} folder offline: {_single_line(target)}", severity="warning")
            return

        resolved = safe_resolve(target)
        if not resolved:
            self.health_cache.set(target, "offline")
            self.log_event(f"{label} folder offline: {_single_line(target)}", severity="warning")
            return

        access = probe_dir_access(resolved)
        if access != "ok":
            self.health_cache.set(target, access)
            self.health_cache.set(resolved, access)
            self.log_event(f"{label} folder {access}: {_single_line(resolved)}", severity="warning")
            return

        current = self._current_dir_for_pane(pane) or self._nav_current.get(pane, "")
        cur_key = _safe_norm_key(current) if current else ""
        res_key = _safe_norm_key(resolved)

        navigated = False
        self._nav_replaying = True
        try:
            if pane == "pane_b":
                navigated = bool(self.pane_b_load_dir(resolved))
                if navigated and self.is_running:
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
            elif pane == "explorer":
                self._clear_explorer_finder(refresh=False)
                self._clear_explorer_content(refresh=False)
                self.explorer_places_rail = False
                self._explorer_load_dir(resolved)
                navigated = _safe_norm_key(self.explorer_dir) == res_key
                if navigated and self.is_running:
                    self.query_one("#explorer-center", MillerCurrentPane).focus()
            else:
                self.load_folder(resolved)
                navigated = self.root is not None and _safe_norm_key(self.root.path) == res_key
                if navigated and self.is_running:
                    self.query_one("#tree", FolioTree).focus()
        finally:
            self._nav_replaying = False

        if navigated:
            if current and cur_key and cur_key != res_key:
                if not dst_stack or _safe_norm_key(dst_stack[-1]) != cur_key:
                    dst_stack.append(current)
                    if len(dst_stack) > MAX_NAV_HISTORY:
                        del dst_stack[:-MAX_NAV_HISTORY]
            self._nav_current[pane] = resolved
            self.log_event(f"{label}: {_single_line(resolved)}")

    def action_nav_back(self) -> None:
        self._step_nav_history("back")

    def action_nav_forward(self) -> None:
        self._step_nav_history("forward")

    def _read_clipboard_safe(self) -> str | None:
        """Testable seam returning bounded clipboard text or None without blocking."""
        try:
            return read_clipboard_text()
        except Exception:
            return None

    def _cached_health_state(self, path: str) -> AccessState | None:
        """Read cached AccessState for `path` with UNC trailing-slash fallback (zero FS I/O)."""
        if not is_valid_path_input(path):
            return None
        state = self.health_cache.get(path)
        if state is not None:
            return state
        if is_network_path(path):
            trimmed = path.rstrip("\\/")
            if trimmed and trimmed != path:
                return self.health_cache.get(trimmed)
        return None

    def _cache_inaccessible_path(
        self,
        path: str,
        state: AccessState,
        *,
        resolved: str = "",
    ) -> None:
        if is_valid_path_input(path):
            self.health_cache.set(path, state)
            if is_network_path(path):
                trimmed = path.rstrip("\\/")
                if trimmed and trimmed != path:
                    self.health_cache.set(trimmed, state)
        if resolved and is_valid_path_input(resolved) and resolved != path:
            self.health_cache.set(resolved, state)
            if is_network_path(resolved):
                trimmed_r = resolved.rstrip("\\/")
                if trimmed_r and trimmed_r != resolved:
                    self.health_cache.set(trimmed_r, state)

    def _validate_accessible_dir(self, path: str) -> tuple[str | None, str]:
        """Strictly validate directory accessibility: input -> cached health -> is_dir -> resolve -> probe."""
        if not is_valid_path_input(path):
            return None, "invalid"
        cached = self._cached_health_state(path)
        if cached in {"denied", "offline"}:
            return None, cached
        if not safe_is_dir(path):
            self._cache_inaccessible_path(path, "offline")
            return None, "offline"
        resolved = safe_resolve(path)
        if not resolved:
            self._cache_inaccessible_path(path, "offline")
            return None, "offline"
        access = probe_dir_access(resolved)
        if access != "ok":
            self._cache_inaccessible_path(path, access, resolved=resolved)
            return None, access
        return resolved, "ok"

    def _refresh_clipboard_jump_path(self) -> None:
        """Refresh cached Explorer clipboard jump target safely."""
        self.clipboard_jump_path = detect_clipboard_path(
            self._read_clipboard_safe(),
            health_cache=self.health_cache,
        )

    @property
    def explorer_drawer_active(self) -> bool:
        """Return True when Explorer right pane is showing either Filename Finder or Content Match Drawer."""
        return bool(self.explorer_finder_active or self.explorer_content_active)

    def explorer_is_places_rail_active(self) -> bool:
        """Return True when Explorer left rail shows Smart Places & Drives."""
        return (
            self.view_mode == "explorer"
            and not self.explorer_drawer_active
            and (self.explorer_places_rail or self.explorer_parent_dir is None)
        )

    def explorer_places_rail_items(self) -> list[tuple[str, str, str, str, str, bool]]:
        """Build ordered non-blocking Places rail rows: clipboard -> Smart Places -> drives."""
        items: list[tuple[str, str, str, str, str, bool]] = []

        def _access_for(path: str) -> AccessState:
            cached = self._cached_health_state(path)
            if cached in {"denied", "offline"}:
                return cached
            return "ok"

        clip = self.clipboard_jump_path
        if clip is not None and is_valid_path_input(clip.target_dir):
            c_path = clip.target_dir
            c_label = _rail_label_for_path(c_path)
            c_remote = bool(clip.is_remote or is_network_path(c_path))
            items.append(("clipboard", c_label, c_path, "[CLIPBOARD]", _access_for(c_path), c_remote))

        excluded_keys: set[str] = set()
        for bm in self.bookmarks.pins:
            pk = _place_norm_key(bm.path)
            if pk:
                excluded_keys.add(pk)
        for dp in self.bookmarks.dismissed_places:
            if dp:
                excluded_keys.add(dp)
                dk = _place_norm_key(dp)
                if dk:
                    excluded_keys.add(dk)

        seen_places: set[str] = set()
        for place in self.smart_places:
            if not is_valid_path_input(place.path):
                continue
            pk = _place_norm_key(place.path)
            if not pk or pk in excluded_keys or pk in seen_places:
                continue
            seen_places.add(pk)
            p_label = _single_line(place.label) or _rail_label_for_path(place.path)
            p_badge = _single_line(place.badge)
            p_remote = bool(place.is_remote or is_network_path(place.path))
            items.append(("place", p_label, place.path, p_badge, _access_for(place.path), p_remote))

        for anc in self.explorer_anchors:
            if not is_valid_path_input(anc.path):
                continue
            a_label = _single_line(anc.label) or _rail_label_for_path(anc.path)
            a_remote = bool(anc.is_remote or is_network_path(anc.path))
            items.append(("drive", a_label, anc.path, a_label, _access_for(anc.path), a_remote))

        return items

    def _sync_places_cursor(self, items: Sequence[tuple[str, str, str, str, str, bool]]) -> int:
        """Keep explorer_places_cursor on an accessible row, or -1 if none are accessible."""
        if 0 <= self.explorer_places_cursor < len(items) and items[self.explorer_places_cursor][4] == "ok":
            return self.explorer_places_cursor
        for idx, row in enumerate(items):
            if row[4] == "ok":
                self.explorer_places_cursor = idx
                return idx
        self.explorer_places_cursor = -1
        return -1

    def action_toggle_explorer_places_rail(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        if self.view_mode != "explorer" or self.explorer_drawer_active:
            return
        if self.explorer_parent_dir is None:
            if self.size.width < 96:
                if self.explorer_places_rail:
                    self.explorer_places_rail = False
                    if self.is_running:
                        self.refresh_surfaces()
                        self.query_one("#explorer-center", MillerCurrentPane).focus()
                    self.log_event("Places rail closed · returned to folders")
                    return
                self.explorer_places_rail = True
            self._refresh_clipboard_jump_path()
            self._sync_places_cursor(self.explorer_places_rail_items())
            if self.is_running:
                self.refresh_surfaces()
                self.query_one("#explorer-parent", MillerParentPane).focus()
            self.log_event("Already at filesystem root · showing Places rail")
            return
        if self.explorer_places_rail:
            self.explorer_places_rail = False
            if self.is_running:
                self.refresh_surfaces()
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            self.log_event("Places rail closed · showing parent folders")
            return
        self.explorer_places_rail = True
        self._refresh_clipboard_jump_path()
        self._sync_places_cursor(self.explorer_places_rail_items())
        if self.is_running:
            self.refresh_surfaces()
            self.query_one("#explorer-parent", MillerParentPane).focus()
        self.log_event("Places rail · ↑↓ select · ↵ jump · p pin · x hide · J close")

    def explorer_activate_places_rail_item(self) -> None:
        if not self.explorer_is_places_rail_active():
            return
        items = self.explorer_places_rail_items()
        if not items:
            self.explorer_places_cursor = -1
            return
        if 0 <= self.explorer_places_cursor < len(items):
            kind, label, path, _badge, access, _is_remote = items[self.explorer_places_cursor]
            if access != "ok":
                self._sync_places_cursor(items)
                self.log_event(f"Place {access}: {_single_line(label)}", severity="warning")
                if self.is_running:
                    try:
                        self.query_one("#explorer-parent", MillerParentPane).refresh()
                    except Exception:
                        pass
                return
        else:
            idx = self._sync_places_cursor(items)
            if idx < 0:
                self.log_event("All Places rail entries are restricted or offline", severity="warning")
                if self.is_running:
                    try:
                        self.query_one("#explorer-parent", MillerParentPane).refresh()
                    except Exception:
                        pass
                return
            kind, label, path, _badge, _access, _is_remote = items[idx]

        resolved, reason = self._validate_accessible_dir(path)
        if resolved is None:
            if kind == "clipboard":
                self.clipboard_jump_path = None
            self._sync_places_cursor(self.explorer_places_rail_items())
            self.log_event(f"Place {reason}: {_single_line(label or path)}", severity="warning")
            if self.is_running:
                self.refresh_surfaces()
            return
        self.explorer_places_rail = False
        self.explorer_jump_to_dir(resolved)
        if self.is_running:
            self.query_one("#explorer-center", MillerCurrentPane).focus()

    def explorer_pin_selected_place(self) -> None:
        if not self.explorer_is_places_rail_active():
            return
        items = self.explorer_places_rail_items()
        if not items:
            self.explorer_places_cursor = -1
            self.log_event("Highlight a Recommended Smart Place to pin it")
            return
        if not (0 <= self.explorer_places_cursor < len(items)) or items[self.explorer_places_cursor][4] != "ok":
            self._sync_places_cursor(items)
        if not (0 <= self.explorer_places_cursor < len(items)):
            self.log_event("Highlight a Recommended Smart Place to pin it")
            return
        kind, label, path, _badge, access, _is_remote = items[self.explorer_places_cursor]
        if kind != "place":
            self.log_event("Highlight a Recommended Smart Place to pin it")
            return
        if access != "ok":
            self.log_event(f"Cannot pin {access} place: {_single_line(label)}", severity="warning")
            return
        resolved, reason = self._validate_accessible_dir(path)
        if resolved is None:
            self._sync_places_cursor(self.explorer_places_rail_items())
            self.log_event(f"Cannot pin {reason} place: {_single_line(label or path)}", severity="warning")
            if self.is_running:
                self.refresh_surfaces()
            return
        grp = DEFAULT_GROUP if self.active_group == ARCHIVE_GROUP else self.active_group
        try:
            bm = self.bookmarks.pin(resolved, label=_single_line(label), group=grp)
        except (ValueError, Exception) as exc:
            self.log_event(_single_line(str(exc)), severity="warning")
            return
        self.active_group = bm.group
        pinned_keys = {k for k in (_place_norm_key(path), _place_norm_key(resolved)) if k}
        self.smart_places = tuple(
            sp for sp in self.smart_places if _place_norm_key(sp.path) not in pinned_keys
        )
        self._sync_places_cursor(self.explorer_places_rail_items())
        self._dispatch_pin_health_refresh()
        slot = len(self.bookmarks.pins_in_group(bm.group))
        self.log_event(f"Pinned [{slot}] {_single_line(bm.label)} in '{_single_line(bm.group)}'")
        if self.is_running:
            self.refresh_surfaces()

    def dismiss_smart_place(self, path: str) -> bool:
        """Persist permanent dismissal for a Smart Place, remove from memory, and refresh surfaces."""
        if not is_valid_path_input(path):
            return False
        try:
            dismissed = self.bookmarks.dismiss_place(path)
        except (BookmarkStorageError, OSError) as exc:
            self.log_event(_single_line(str(exc)), severity="warning")
            return False
        target_key = _place_norm_key(path)
        if target_key:
            self.smart_places = tuple(
                sp for sp in self.smart_places if _place_norm_key(sp.path) != target_key
            )
        self._sync_places_cursor(self.explorer_places_rail_items())
        clean_name = _rail_label_for_path(path)
        if dismissed:
            self.log_event(f"Hidden Smart Place: {clean_name} · restore via Ctrl+P")
        else:
            self.log_event(f"Smart Place already hidden: {clean_name}")
        if self.is_running:
            self.refresh_surfaces()
        return dismissed

    def explorer_dismiss_selected_place(self) -> None:
        if not self.explorer_is_places_rail_active():
            return
        items = self.explorer_places_rail_items()
        if not items:
            self.explorer_places_cursor = -1
            self.log_event("Highlight a Recommended Smart Place to hide it")
            return
        if not (0 <= self.explorer_places_cursor < len(items)) or items[self.explorer_places_cursor][4] != "ok":
            self._sync_places_cursor(items)
        if not (0 <= self.explorer_places_cursor < len(items)):
            self.log_event("Highlight a Recommended Smart Place to hide it")
            return
        kind, _label, path, _badge, _access, _is_remote = items[self.explorer_places_cursor]
        if kind != "place":
            self.log_event("Only Recommended Smart Places can be hidden")
            return
        self.dismiss_smart_place(path)

    def action_restore_dismissed_places(self) -> None:
        try:
            restored = self.bookmarks.restore_dismissed_places()
        except (BookmarkStorageError, OSError) as exc:
            self.log_event(_single_line(str(exc)), severity="warning")
            return
        if restored:
            self.log_event(f"Restored {restored} dismissed Smart Place(s) · refreshing…")
        else:
            self.log_event("No dismissed Smart Places to restore · refreshing…")
        self._dispatch_places_refresh()

    def action_jump_clipboard_path(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        had_clip = self.clipboard_jump_path is not None
        raw = self._read_clipboard_safe()
        if raw is not None:
            self.clipboard_jump_path = detect_clipboard_path(raw, health_cache=self.health_cache)
            if self.explorer_is_places_rail_active():
                if had_clip and self.clipboard_jump_path is None and self.explorer_places_cursor > 0:
                    self.explorer_places_cursor -= 1
                self._sync_places_cursor(self.explorer_places_rail_items())
        clip = self.clipboard_jump_path
        if clip is None:
            self.log_event("No valid folder path in clipboard", severity="warning")
            if self.is_running:
                self.refresh_surfaces()
            return
        resolved, reason = self._validate_accessible_dir(clip.target_dir)
        if resolved is None:
            self.clipboard_jump_path = None
            if self.explorer_is_places_rail_active():
                if self.explorer_places_cursor > 0:
                    self.explorer_places_cursor -= 1
                self._sync_places_cursor(self.explorer_places_rail_items())
            self.log_event(
                f"Clipboard folder {reason}: {_single_line(clip.target_dir)}",
                severity="warning",
            )
            if self.is_running:
                self.refresh_surfaces()
            return
        self._apply_path_jump_result(resolved)

    def _nonblocking_root_exists(self, path: str) -> bool:
        """Check root availability for Path Jump without synchronous remote SMB probing."""
        if not is_valid_path_input(path):
            return False
        cached = self.health_cache.get(path)
        if cached in {"denied", "offline"}:
            return False
        if is_network_path(path):
            trimmed = path.rstrip("\\/")
            if trimmed and trimmed != path:
                if self.health_cache.get(trimmed) in {"denied", "offline"}:
                    return False
            return True
        if cached == "ok":
            return True
        return safe_is_dir(path)

    def action_path_jump(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        roots = self.bookmarks.all_roots_by_frecency(exists_fn=self._nonblocking_root_exists)
        pinned = [r for r in roots if r.pinned and not r.archived]
        recents = [r for r in roots if not r.pinned and not r.archived]
        clip = detect_clipboard_path(self._read_clipboard_safe(), health_cache=self.health_cache)
        pane = self._active_nav_pane()
        cur_dir = self._current_dir_for_pane(pane) or _safe_cwd()
        self.push_screen(
            PathJumpModal(
                current_dir=cur_dir,
                smart_places=self.smart_places,
                pinned=pinned,
                recents=recents,
                clipboard_path=clip,
                health_cache=self.health_cache,
            ),
            self._apply_path_jump_result,
        )

    def _apply_path_jump_result(self, target: str | None) -> None:
        if not target:
            return
        pane = self._active_nav_pane()
        if pane == "pane_b":
            if self.pane_b_load_dir(target):
                if self.is_running:
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
                self.log_event(f"Pane B jump: {_single_line(target)}")
            return
        if pane == "explorer":
            self.explorer_jump_to_dir(target)
            if self.is_running:
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            return
        self.load_folder(target)
        if self.is_running:
            self.query_one("#tree", FolioTree).focus()

    def open_drive_anchor(self, path: str) -> None:
        if not is_valid_path_input(path):
            self.log_event("Drive path is invalid", severity="warning")
            return
        cached = self.health_cache.get(path)
        if cached in {"denied", "offline"}:
            self.log_event(f"Drive {cached}: {_single_line(path)}", severity="warning")
            return
        if not safe_is_dir(path):
            self.health_cache.set(path, "offline")
            self.log_event(f"Drive offline: {_single_line(path)}", severity="warning")
            if self.is_running:
                try:
                    self.query_one("#dock", QuickDock).refresh()
                except Exception:
                    pass
            return
        resolved = safe_resolve(path)
        if not resolved:
            self.health_cache.set(path, "offline")
            self.log_event(f"Drive offline: {_single_line(path)}", severity="warning")
            return
        access = probe_dir_access(resolved)
        if access != "ok":
            self.health_cache.set(path, access)
            self.health_cache.set(resolved, access)
            self.log_event(f"Drive {access}: {_single_line(path)}", severity="warning")
            if self.is_running:
                try:
                    self.query_one("#dock", QuickDock).refresh()
                except Exception:
                    pass
            return
        if self._is_pane_b_active():
            if self.pane_b_load_dir(resolved):
                if self.is_running:
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
                self.log_event(f"Pane B drive: {_single_line(resolved)}")
            return
        if self.view_mode == "explorer":
            self.explorer_jump_to_dir(resolved)
            return
        self.load_folder(resolved)
        if self.is_running:
            self.query_one("#tree", FolioTree).focus()

    def _is_bash_focused(self) -> bool:
        try:
            focused = self.focused
        except Exception:
            focused = None
        fid = getattr(focused, "id", "") if focused is not None else ""
        return fid in {"bash-drawer", "bash-input", "bash-log"}

    def _clipboard_shortcut_blocked(self, *, allow_input_focus: bool = False) -> bool:
        if len(self.screen_stack) > 1:
            return True
        if self.screen_stack and isinstance(self.screen, ModalScreen):
            return True
        if bool(getattr(self, "bash_running", False)) or self._is_bash_focused():
            return True
        if not allow_input_focus:
            try:
                focused = self.focused
            except Exception:
                focused = None
            if isinstance(focused, (Input, TextArea)):
                return True
            fid = getattr(focused, "id", "") if focused is not None else ""
            if fid == "dock":
                return True
            if fid == "explorer-parent" and self.explorer_is_places_rail_active():
                return True
        return False

    def on_key(self, event: Key) -> None:
        if len(self.screen_stack) == 1 and not isinstance(self.screen, ModalScreen):
            in_bash = self._is_bash_focused()
            if event.key == "ctrl+c" and (self.bash_running or (self.bash_drawer_open and in_bash)):
                event.prevent_default()
                event.stop()
                self.action_bash_cancel()
                return
            if self.bash_drawer_open:
                fid = getattr(self.focused, "id", "") if self.focused is not None else ""
                if fid == "bash-input" and event.key in {"up", "down"}:
                    event.prevent_default()
                    event.stop()
                    delta = -1 if event.key == "up" else 1
                    if hasattr(self, "bash_drawer"):
                        self.bash_drawer.step_history(delta, self.bookmarks.recent_commands)
                    return

        if (
            event.key == "tab"
            and self.view_mode == "explorer"
            and self.size.width < 96
            and not self.explorer_drawer_active
            and not self._is_pane_b_active()
            and not isinstance(self.screen, ModalScreen)
            and not isinstance(self.focused, Input)
        ):
            event.prevent_default()
            event.stop()
            if self.explorer_places_rail:
                self.explorer_places_rail = False
                self.explorer_narrow_show_files = False
            else:
                self.explorer_narrow_show_files = not self.explorer_narrow_show_files
            self.refresh_surfaces()
            target = "#explorer-right" if self.explorer_narrow_show_files else "#explorer-center"
            self.query_one(target).focus()

    def on_resize(self, _event: Resize) -> None:
        self.call_after_refresh(self.refresh_surfaces)

    def log_event(self, message: str, severity: str = "information") -> None:
        if hasattr(self, "event_log"):
            self.event_log.record(message, severity=severity)
        if hasattr(self, "cockpit") and self.is_cockpit_open:
            self.cockpit.refresh_cockpit()

    def _log_plugin_diagnostic(
        self,
        diag: PluginDiagnostic,
        context_key: str = "",
        dedupe: bool = False,
    ) -> None:
        who = sanitize_plugin_text(
            diag.plugin_id or diag.entry_point,
            max_len=MAX_PLUGIN_LABEL_LEN,
        ) or "plugin"
        msg = sanitize_plugin_text(diag.message, max_len=MAX_PLUGIN_DIAG_LEN)
        if dedupe:
            key: tuple[str, str | None, str] = (context_key, who, msg)
            if key in self._logged_plugin_diag_keys:
                return
            if len(self._logged_plugin_diag_keys) >= 256:
                self._logged_plugin_diag_keys.clear()
            self._logged_plugin_diag_keys.add(key)
        sev = diag.severity if diag.severity in {"warning", "error", "information"} else "warning"
        self.log_event(f"Plugin [{who}]: {msg}", severity=sev)

    def _active_plugin_target(self) -> tuple[str, bool, bool, float | None, int | None]:
        if self._is_pane_b_active():
            cur = self._pane_b_selected_entry()
            if cur is None:
                return ("", True, False, None, None)
            return (cur.path, cur.kind == "folder", bool(cur.is_link), cur.modified, cur.size)
        if self.view_mode == "explorer":
            _name, path, is_dir, size, modified, _filetype, is_link, _grp, _existing, _is_finder = (
                self._resolve_explorer_dossier_target()
            )
            if not path:
                return ("", True, False, None, None)
            return (path, bool(is_dir), bool(is_link), modified, size)
        try:
            cur = self.query_one("#tree", FolioTree).current_entry()
        except Exception:
            cur = None
        if cur is None:
            return ("", True, False, None, None)
        return (cur.path, cur.kind == "folder", bool(cur.is_link), cur.modified, cur.size)

    def _sync_active_plugin_match(self) -> LoadedPlugin | None:
        if self.plugin_registry.disabled or not self.plugin_registry.plugins:
            self._active_plugin_match = None
            self._active_plugin_match_memo = None
            return None
        path, is_dir, is_link, _mod, _sz = self._active_plugin_target()
        memo_key = (path, is_dir, is_link)
        if self._active_plugin_match_memo is not None and self._active_plugin_match_memo[0] == memo_key:
            self._active_plugin_match = self._active_plugin_match_memo[1]
            return self._active_plugin_match
        if _probe_local_regular_file(path, is_dir=is_dir, is_link=is_link) != "ok":
            matched: LoadedPlugin | None = None
        else:
            matched, match_diags = self.plugin_registry.match_for_path(path)
            for diag in match_diags:
                self._log_plugin_diagnostic(diag, context_key=f"match:{path}", dedupe=True)
        self._active_plugin_match = matched
        self._active_plugin_match_memo = (memo_key, matched)
        return matched

    def _dossier_plugin_width(self) -> int:
        if self.zoomed_pane == "inspector":
            return max(MIN_DOSSIER_WIDTH, max(40, (self.size.width or 120) - 4))
        try:
            insp = self.query_one("#inspector", DossierInspector)
            w = insp.size.width
            return max(MIN_DOSSIER_WIDTH, (w - 2) if w > 2 else 40)
        except Exception:
            return 40

    def _plugin_cache_get(
        self,
        ckey: tuple[str, str, float | None, int | None, int, str],
    ) -> DossierPluginResult | None:
        """UI-thread LRU lookup for rendered plugin dossier results."""
        cached = self._plugin_dossier_cache.get(ckey)
        if cached is not None and len(self._plugin_dossier_cache) > 1:
            self._plugin_dossier_cache.pop(ckey, None)
            self._plugin_dossier_cache[ckey] = cached
        return cached

    def _plugin_cache_put(
        self,
        ckey: tuple[str, str, float | None, int | None, int, str],
        res: DossierPluginResult,
    ) -> None:
        """UI-thread LRU insertion bounded to ``MAX_PLUGIN_DOSSIER_CACHE`` entries."""
        self._plugin_dossier_cache.pop(ckey, None)
        while len(self._plugin_dossier_cache) >= MAX_PLUGIN_DOSSIER_CACHE:
            oldest_key = next(iter(self._plugin_dossier_cache))
            self._plugin_dossier_cache.pop(oldest_key, None)
        self._plugin_dossier_cache[ckey] = res

    def _cancel_plugin_dossier_worker(self) -> None:
        self._plugin_dossier_gen += 1
        self._plugin_dossier_inflight_key = None

    def _request_async_plugin_dossier(
        self,
        target_pane: str,
        path: str,
        modified: float | None,
        size: int | None,
        *,
        is_link: bool = False,
        width: int = 40,
    ) -> tuple[DossierPluginResult | None, LoadedPlugin | None, bool]:
        """Resolve plugin dossier from LRU cache or dispatch non-blocking background worker.

        Returns ``(plugin_dossier, plugin_match, pending)``. All ``_plugin_dossier_cache``
        mutations stay strictly on the UI thread (F-3).
        """
        if self.plugin_registry.disabled or not self.plugin_registry.plugins:
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == target_pane:
                self._cancel_plugin_dossier_worker()
            return None, None, False
        if _probe_local_regular_file(path, is_dir=False, is_link=is_link) != "ok":
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == target_pane:
                self._cancel_plugin_dossier_worker()
            return None, None, False
        loaded, match_diags = self.plugin_registry.match_for_path(path)
        for diag in match_diags:
            self._log_plugin_diagnostic(diag, context_key=f"match:{path}", dedupe=True)
        if loaded is None:
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == target_pane:
                self._cancel_plugin_dossier_worker()
            return None, None, False

        clamped_w = max(MIN_DOSSIER_WIDTH, width)
        ckey: tuple[str, str, float | None, int | None, int, str] = (
            loaded.id,
            path,
            modified,
            size,
            clamped_w,
            self.palette_name,
        )
        cached = self._plugin_cache_get(ckey)
        if cached is not None:
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == target_pane:
                self._cancel_plugin_dossier_worker()
            return cached, loaded, False

        if not self.is_running:
            res, matched = self._plugin_dossier_for_path(
                path,
                modified,
                size,
                is_link=is_link,
                width=clamped_w,
            )
            return res, matched, False

        inflight_key = (target_pane, *ckey)
        if self._plugin_dossier_inflight_key == inflight_key:
            return None, loaded, True

        self._plugin_dossier_gen += 1
        gen = self._plugin_dossier_gen
        self._plugin_dossier_inflight_key = inflight_key
        pal_snapshot = dict(self.pal)

        def _render_worker() -> None:
            res = safe_render_dossier(loaded, path, clamped_w, pal_snapshot)
            self.post_message(
                PluginDossierMessage(
                    gen,
                    target_pane,
                    path,
                    modified,
                    size,
                    res,
                    loaded,
                    ckey,
                )
            )

        self.run_worker(
            _render_worker,
            name=f"plugin-dossier-{gen}",
            group="folio-plugin-dossier",
            thread=True,
            exclusive=False,
        )
        return None, loaded, True

    def on_plugin_dossier_message(self, message: PluginDossierMessage) -> None:
        if not self.is_running or not self.is_mounted:
            return
        if message.generation != self._plugin_dossier_gen:
            return
        self._plugin_dossier_inflight_key = None
        ckey = message.plugin_cache_key
        if len(ckey) >= 6 and ckey[5] != self.palette_name:
            return
        res = message.plugin_dossier
        loaded = message.plugin_match
        self._plugin_cache_put(ckey, res)
        if res.error is not None:
            self._log_plugin_diagnostic(res.error, context_key=f"dossier:{message.path}", dedupe=True)

        try:
            insp = self.query_one("#inspector", DossierInspector)
        except NoMatches:
            return

        if message.target_pane == "pane_b":
            if not self._is_pane_b_active():
                return
            cur_b = self._pane_b_selected_entry()
            if (
                cur_b is None
                or cur_b.kind != "file"
                or cur_b.state in {"denied", "offline"}
                or norm_key(cur_b.path) != norm_key(message.path)
            ):
                return
            grp = self._pinned_group_for_path(self.pane_b_dir)
            has_plugin_body = res.renderable is not None
            preview = None if has_plugin_body else self._preview_for(cur_b)
            insp.update_explorer_view(
                name=cur_b.name,
                path=cur_b.path,
                is_dir=False,
                size=cur_b.size,
                modified=cur_b.modified,
                filetype=cur_b.filetype,
                pinned_group=grp,
                preview=preview,
                pending=False,
                pane_badge="PANE B DOSSIER",
                plugin_dossier=res,
                plugin_match=loaded,
            )
            return

        if self.view_mode == "explorer" or self._is_pane_b_active():
            return
        cur = self.selected_entry()
        if (
            cur is None
            or cur.kind != "file"
            or cur.state in {"denied", "offline"}
            or norm_key(cur.path) != norm_key(message.path)
        ):
            return
        fmatch = self.content_matches.get(norm_key(cur.path)) if self.content_search_active else None
        if bool(self.content_search_active and fmatch is not None and fmatch.excerpts):
            return
        has_plugin_body = res.renderable is not None
        preview = None if has_plugin_body else self._preview_for(cur)
        insp.update_view(
            cur,
            preview,
            plugin_dossier=res,
            plugin_match=loaded,
            pending=False,
        )

    def _plugin_dossier_for_path(
        self,
        path: str,
        modified: float | None,
        size: int | None,
        is_link: bool = False,
        width: int = 40,
    ) -> tuple[DossierPluginResult | None, LoadedPlugin | None]:
        if self.plugin_registry.disabled or not self.plugin_registry.plugins:
            return None, None
        if _probe_local_regular_file(path, is_dir=False, is_link=is_link) != "ok":
            return None, None
        loaded, match_diags = self.plugin_registry.match_for_path(path)
        for diag in match_diags:
            self._log_plugin_diagnostic(diag, context_key=f"match:{path}", dedupe=True)
        if loaded is None:
            return None, None
        clamped_w = max(MIN_DOSSIER_WIDTH, width)
        ckey: tuple[str, str, float | None, int | None, int, str] = (
            loaded.id,
            path,
            modified,
            size,
            clamped_w,
            self.palette_name,
        )
        cached = self._plugin_cache_get(ckey)
        if cached is not None:
            return cached, loaded
        res = safe_render_dossier(loaded, path, clamped_w, self.pal)
        self._plugin_cache_put(ckey, res)
        if res.error is not None:
            self._log_plugin_diagnostic(res.error, context_key=f"dossier:{path}", dedupe=True)
        return res, loaded

    def _save_expanded_state(self) -> None:
        """Snapshot valid descendant expanded keys for the active root into LRU-bounded cache."""
        if self.root is None:
            return
        root_key = self.root.uid
        if not is_valid_path_input(root_key):
            return
        snapshot = _cap_expanded_keys(root_key, self.expanded)
        self._expanded_by_root.pop(root_key, None)
        self._expanded_by_root[root_key] = snapshot
        while len(self._expanded_by_root) > MAX_EXPANDED_ROOTS:
            oldest_key = next(iter(self._expanded_by_root))
            self._expanded_by_root.pop(oldest_key, None)

    def _restore_expanded_state(
        self,
        target_root_key: str,
        prev_root_key: str | None,
        prev_expanded: set[str],
    ) -> set[str]:
        """Restore expanded keys for `target_root_key` with LRU refresh and subtree continuity."""
        if not is_valid_path_input(target_root_key):
            return set()
        cached_raw = self._expanded_by_root.pop(target_root_key, None)
        if cached_raw is not None:
            self._expanded_by_root[target_root_key] = cached_raw
            cached: set[str] = set(cached_raw)
        else:
            cached = set()

        departing_child = bool(
            prev_root_key
            and prev_root_key != target_root_key
            and _is_descendant_path_key(prev_root_key, target_root_key)
            and not _is_descendant_path_key(target_root_key, prev_root_key)
        )
        if departing_child and prev_root_key is not None:
            cached = {k for k in cached if not _is_descendant_path_key(k, prev_root_key)}

        merged: set[str] = set(cached)
        for k in prev_expanded:
            if _is_descendant_path_key(k, target_root_key):
                merged.add(k)

        return _cap_expanded_keys(target_root_key, merged)

    def _prune_expanded_for_current_root(self) -> None:
        """Prune vanished/non-folder keys from `self.expanded` after a healthy scan and sync cache."""
        if self.root is None:
            return
        if self.root.state in {"denied", "offline"} or bool(self.root.issue):
            return
        root_key = self.root.uid
        if not is_valid_path_input(root_key):
            return
        kept: set[str] = {root_key}
        for key in self.expanded:
            if key == root_key:
                continue
            node = self.nodes_by_key.get(key)
            if node is not None and node.kind == "folder" and _is_descendant_path_key(key, root_key):
                kept.add(key)
        self.expanded = _cap_expanded_keys(root_key, kept)
        self._save_expanded_state()

    def load_folder(self, path: str | None) -> None:
        if not path:
            return
        if not safe_is_dir(path):
            self.log_event(f"Folder unavailable: {path}", severity="error")
            return
        resolved = safe_resolve(path)
        if not resolved:
            self.log_event(f"Folder unavailable: {path}", severity="error")
            return
        self._cancel_explorer_nav_workers()
        self._explorer_clear_visual()
        try:
            self.query_one("#tree", FolioTree).clear_visual_mode()
        except Exception:
            pass
        if self.view_mode == "explorer":
            self._cancel_explorer_find()
            self._clear_explorer_content(refresh=False, clear_input=False)
            self._cancel_explorer_preview()
            self.explorer_places_rail = False
            self.view_mode = "workbench"
        if self.active_scanner is not None:
            self.active_scanner.cancel()
        self.scan_generation += 1
        prev_root_key = self.root.uid if self.root is not None else None
        prev_expanded = set(self.expanded)
        self._save_expanded_state()

        key = norm_key(resolved)
        st = safe_stat(resolved, follow_symlinks=True)
        mtime = st.st_mtime if st is not None else None
        ctime = st.st_ctime if st is not None else None
        folder = Path(resolved)

        self.root = Entry(
            uid=key,
            name=folder.name or resolved,
            kind="folder",
            path=resolved,
            files=0,
            size=0,
            modified=mtime,
            created=ctime,
            filetype="Folder",
            state="partial",
        )
        self.nodes_by_key = {key: self.root}
        self.parents_by_key = {key: None}
        self.expanded = self._restore_expanded_state(key, prev_root_key, prev_expanded)
        self._record_nav_visit("workbench", resolved)
        self._clear_content_search(reset_sort=True)
        self.filter_query = ""
        self.search_input_mode = "name"
        inp = self.query_one("#filter-input", Input)
        with inp.prevent(Input.Changed):
            inp.value = ""
        inp.placeholder = "/ filter files & folders · Esc clears"
        self.narrow_show_inspector = False
        self.scan_running = True
        self.scan_dirs = 0
        self.scan_found = 1
        self.scan_issues = 0
        self._preview_cache.clear()
        self._cancel_plugin_dossier_worker()
        self._plugin_dossier_cache.clear()
        self._active_plugin_match_memo = None
        try:
            self.bookmarks.record_recent(resolved)
        except Exception as exc:
            self.log_event(str(exc), severity="warning")
        root_grp = self.bookmarks.group_for_path(resolved)
        if root_grp in self.bookmarks.groups():
            self.active_group = root_grp

        tree = self.query_one("#tree", FolioTree)
        tree.cursor = 0
        tree.rebuild(preserve=False)
        self.refresh_surfaces()
        self.log_event(f"Scanning {resolved} · read-only metadata")
        if hasattr(self, "event_log"):
            self.event_log.set_live_telemetry("SCAN", 0, _single_line(Path(resolved).name or resolved), sample=0.0)
        self._start_scanner(resolved)
        if self.is_running:
            self._dispatch_fs_watch_poll(reason="seed")

    def _start_scanner(self, resolved: str) -> None:
        scanner = MetadataScanner(resolved, self.scan_generation, lambda u: self.post_message(ScanMessage(u)))
        self.active_scanner = scanner
        self.run_worker(scanner.scan, name=f"scan-{self.scan_generation}", group="folio-scan", thread=True, exclusive=False)

    def on_scan_message(self, message: ScanMessage) -> None:
        update = message.update
        if not self.is_running or not self.is_mounted:
            return
        if update.generation != self.scan_generation or self.root is None:
            return
        try:
            tree = self.query_one("#tree", FolioTree)
        except NoMatches:
            return
        ev = update.event
        if isinstance(ev, DirectoryMetadata):
            stamp = datetime.fromtimestamp(ev.scanned_at).strftime("%H:%M:%S")
            apply_directory_update(self.root, self.nodes_by_key, self.parents_by_key, ev, self.scan_generation, stamp)
            self.scan_dirs = ev.scanned_directories
            self.scan_found = ev.discovered_directories
            self.scan_issues = ev.issues
            tree.rebuild(preserve=True)
            self.refresh_surfaces()
            if hasattr(self, "event_log"):
                issue_tail = f" · {self.scan_issues} issues" if self.scan_issues else ""
                self.event_log.set_live_telemetry(
                    "SCAN",
                    self.scan_dirs,
                    f"{self.scan_dirs}/{self.scan_found} dirs{issue_tail}",
                )
            return
        if isinstance(ev, ScanFinished):
            if not ev.cancelled:
                root_unhealthy = self.root.state in {"denied", "offline"} or bool(self.root.issue)
                finalize_scan_tree(self.nodes_by_key, self.scan_generation)
                if not root_unhealthy:
                    self._prune_expanded_for_current_root()
            self.scan_running = False
            self.active_scanner = None
            self.scan_dirs = ev.scanned_directories
            self.scan_found = ev.discovered_directories
            self.scan_issues = ev.issues
            if hasattr(self, "event_log"):
                self.event_log.clear_live_telemetry(label="SCAN")

            pending_want_key = ""
            if self._pending_workbench_select_path:
                pending_raw = self._pending_workbench_select_path
                self._pending_workbench_select_path = ""
                want_key = _safe_norm_key(pending_raw)
                root_key = self.root.uid
                if want_key and _is_descendant_path_key(want_key, root_key):
                    pending_want_key = want_key
                    pending_ancestors: list[str] = []
                    seen: set[str] = set()
                    anc = self.parents_by_key.get(want_key)
                    if anc is None and want_key in self.nodes_by_key and want_key != root_key:
                        cur = os.path.dirname(want_key)
                        while cur and cur not in seen and _is_descendant_path_key(cur, root_key):
                            seen.add(cur)
                            anc_node = self.nodes_by_key.get(cur)
                            if anc_node is not None and anc_node.kind == "folder":
                                pending_ancestors.append(cur)
                            if cur == root_key:
                                break
                            nxt = os.path.dirname(cur)
                            if nxt == cur:
                                break
                            cur = nxt
                    else:
                        while anc is not None and anc not in seen:
                            seen.add(anc)
                            anc_node = self.nodes_by_key.get(anc)
                            if (
                                anc_node is not None
                                and anc_node.kind == "folder"
                                and _is_descendant_path_key(anc, root_key)
                            ):
                                pending_ancestors.append(anc)
                            if anc == root_key:
                                break
                            anc = self.parents_by_key.get(anc)
                    if pending_ancestors:
                        added = False
                        for anc_key in pending_ancestors:
                            if anc_key not in self.expanded:
                                self.expanded.add(anc_key)
                                added = True
                        if added:
                            if len(self.expanded) > MAX_EXPANDED_PER_ROOT:
                                priority = {root_key} | set(pending_ancestors)
                                extras = sorted(
                                    k
                                    for k in self.expanded
                                    if k not in priority and _is_descendant_path_key(k, root_key)
                                )
                                keep_n = max(0, MAX_EXPANDED_PER_ROOT - len(priority))
                                if len(priority) > MAX_EXPANDED_PER_ROOT:
                                    keep_anc = sorted(k for k in priority if k != root_key)[: MAX_EXPANDED_PER_ROOT - 1]
                                    self.expanded = {root_key} | set(keep_anc)
                                else:
                                    self.expanded = priority | set(extras[:keep_n])
                            if (
                                not ev.cancelled
                                and self.root.state not in {"denied", "offline"}
                                and not self.root.issue
                            ):
                                self._save_expanded_state()

            tree.rebuild(preserve=True)
            if pending_want_key:
                for idx, (entry, _depth, _sib_max) in enumerate(tree.rows):
                    if _safe_norm_key(entry.path) == pending_want_key:
                        tree.cursor = idx
                        tree.refresh()
                        break
            self.refresh_surfaces()
            if not ev.cancelled:
                self.log_event(
                    f"Ready · {self.root.files or 0:,} files · {fmt_bytes(self.root.size)} · {ev.issues} issues",
                    severity="warning" if ev.issues else "information",
                )
            self._signal_ready()

    def prioritize_selection(self) -> None:
        if not self.scan_running or self.active_scanner is None or self.root is None:
            return
        cur = self.selected_entry()
        if cur is None:
            return
        target = cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        self.active_scanner.prioritize(target)

    def _pane_a_dir(self) -> str:
        if self.view_mode == "explorer":
            if self.explorer_content_active:
                chit = self._explorer_highlighted_content_hit()
                if chit is not None and chit.folder_path:
                    return chit.folder_path
                return self.explorer_content_root or self.explorer_dir or ""
            if self.explorer_finder_active:
                hit = self._explorer_highlighted_hit()
                if hit is not None and hit.folder_path:
                    return hit.folder_path
                return self.explorer_find_root or self.explorer_dir or ""
            return self.explorer_right_listing.path or self.explorer_dir or ""
        return self.root.path if self.root is not None else ""

    def _is_pane_b_active(self) -> bool:
        return self.dual_open and self.dual_active_pane == "B"

    def selected_entry(self) -> Entry | None:
        if self._is_pane_b_active():
            return self._pane_b_selected_entry()
        if self.view_mode == "explorer":
            return self._explorer_selected_entry()
        return self.query_one("#tree", FolioTree).current_entry()

    # --- Option A Stacked Dual-Folder Split (Pane B) Controller ---

    def _pane_b_entries(self) -> list[Entry]:
        entries: list[Entry] = [
            Entry(
                uid=_safe_norm_key(f.path),
                name=f.name,
                kind="folder",
                path=f.path,
                modified=f.modified,
                filetype="Folder",
                state="fresh" if f.access == "ok" else f.access,
                is_link=f.is_link,
            )
            for f in self.pane_b_listing.folders
        ]
        entries.extend(
            Entry(
                uid=_safe_norm_key(fl.path),
                name=fl.name,
                kind="file",
                path=fl.path,
                size=fl.size,
                modified=fl.modified,
                filetype="LINK" if fl.is_link else fl.ext,
                is_link=fl.is_link,
            )
            for fl in self.pane_b_listing.files
        )
        return entries

    def _pane_b_entry_is_accessible(self, entry: Entry) -> bool:
        return not (entry.kind == "folder" and entry.state in {"denied", "offline"})

    def _cancel_pane_b_probe_worker(self) -> None:
        if self._pane_b_probe_cancel is not None:
            self._pane_b_probe_cancel.set()
            self._pane_b_probe_cancel = None
        self.pane_b_probe_generation += 1

    def _dispatch_pane_b_access_probe(self, dir_path: str) -> int:
        if self._pane_b_probe_cancel is not None:
            self._pane_b_probe_cancel.set()
        self.pane_b_probe_generation += 1
        gen = self.pane_b_probe_generation
        cancel_ev = threading.Event()
        self._pane_b_probe_cancel = cancel_ev

        if not is_valid_path_input(dir_path):
            return gen
        probe_paths = tuple(f.path for f in self.pane_b_listing.folders if is_valid_path_input(f.path))
        if not probe_paths or not self.is_running:
            return gen

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            access_map = probe_folder_access_map(
                probe_paths,
                health_cache=None,
                cancel_event=cancel_ev,
            )
            if cancel_ev.is_set():
                return
            self.post_message(PaneBAccessProbeMessage(gen, dir_path, access_map))

        self.run_worker(
            _worker,
            name=f"pane-b-probe-{gen}",
            group="folio-pane-b-probe",
            thread=True,
            exclusive=False,
        )
        return gen

    def on_pane_b_access_probe_message(self, message: PaneBAccessProbeMessage) -> None:
        if message.generation != self.pane_b_probe_generation:
            return
        if not self.pane_b_dir or not message.dir_path:
            return
        if _safe_norm_key(message.dir_path) != _safe_norm_key(self.pane_b_dir):
            return
        if not message.access_map:
            return

        norm_map: dict[str, AccessState] = {}
        for path, state in message.access_map.items():
            self.health_cache.set(path, state)
            key = _safe_norm_key(path)
            if key:
                norm_map[key] = state

        changed = False
        new_folders: list[FolderItem] = []
        for item in self.pane_b_listing.folders:
            st = norm_map.get(_safe_norm_key(item.path))
            if st is not None and st != item.access:
                changed = True
                new_folders.append(
                    FolderItem(
                        name=item.name,
                        path=item.path,
                        modified=item.modified,
                        is_link=item.is_link,
                        is_hidden=item.is_hidden,
                        access=st,
                    )
                )
            else:
                new_folders.append(item)

        if changed:
            self.pane_b_listing = DirListing(
                path=self.pane_b_listing.path,
                folders=tuple(new_folders),
                files=self.pane_b_listing.files,
                error=self.pane_b_listing.error,
            )
            if self.is_running:
                try:
                    self.query_one("#pane-b", SecondaryFolderPane).refresh()
                except Exception:
                    pass
                if self._is_pane_b_active():
                    try:
                        self._refresh_pane_b_dossier(self.query_one("#inspector", DossierInspector))
                    except Exception:
                        pass

    def _pane_b_selected_entry(self) -> Entry | None:
        entries = self._pane_b_entries()
        if not entries:
            return None
        idx = max(0, min(self.pane_b_cursor, len(entries) - 1))
        return entries[idx]

    def _pane_b_clear_visual(self) -> None:
        self.pane_b_visual_anchor = None
        self._pane_b_visual_span_paths.clear()
        self._pane_b_visual_preexisting.clear()

    def _pane_b_apply_visual_span(self) -> None:
        if self.pane_b_visual_anchor is None:
            return
        entries = self._pane_b_entries()
        if not entries:
            return
        root_ref = self.pane_b_dir or _safe_cwd()
        lo = max(0, min(self.pane_b_visual_anchor, self.pane_b_cursor))
        hi = min(len(entries) - 1, max(self.pane_b_visual_anchor, self.pane_b_cursor))
        new_entries = [e for e in entries[lo : hi + 1] if self._pane_b_entry_is_accessible(e)]
        new_paths = {e.path for e in new_entries}
        drop_paths = [
            p for p in self._pane_b_visual_span_paths
            if p not in new_paths and _safe_norm_key(p) not in self._pane_b_visual_preexisting
        ]
        if drop_paths:
            self.marked.unmark_many(drop_paths)
        if new_entries:
            self.marked.mark_many(new_entries, root_ref)
        self._pane_b_visual_span_paths = new_paths

    def _seed_pane_b_path(self) -> str:
        pane_a = self._pane_a_dir()
        pane_a_key = norm_key(pane_a) if pane_a else ""
        if self.pane_b_dir and safe_is_dir(self.pane_b_dir):
            return self.pane_b_dir
        saved = self.bookmarks.get_pref("dual_pane_b_path", "")
        if saved and safe_is_dir(saved):
            resolved_saved = safe_resolve(saved)
            if resolved_saved and norm_key(resolved_saved) != pane_a_key:
                return resolved_saved
        for bm in self.bookmarks.pins_in_group(self.active_group):
            if safe_is_dir(bm.path) and norm_key(bm.path) != pane_a_key:
                return bm.path
        for bm in self.bookmarks.pins:
            if safe_is_dir(bm.path) and norm_key(bm.path) != pane_a_key:
                return bm.path
        try:
            cur_a = (
                self._explorer_selected_entry()
                if self.view_mode == "explorer"
                else self.query_one("#tree", FolioTree).current_entry()
            )
        except Exception:
            cur_a = None
        if cur_a is not None and cur_a.kind == "folder" and safe_is_dir(cur_a.path) and norm_key(cur_a.path) != pane_a_key:
            return cur_a.path
        if pane_a:
            pdir = parent_directory(pane_a)
            if pdir and safe_is_dir(pdir) and norm_key(pdir) != pane_a_key:
                return pdir
            if safe_is_dir(pane_a):
                return pane_a
        return _safe_cwd()

    def pane_b_load_dir(self, path: str, *, select_child: str = "", refresh: bool = True) -> bool:
        if not is_valid_path_input(path):
            self.log_event("Pane B folder unavailable: invalid path", severity="error")
            return False
        if not safe_is_dir(path):
            self.health_cache.set(path, "offline")
            self.log_event(f"Pane B folder unavailable: {_single_line(path)}", severity="error")
            return False
        resolved = safe_resolve(path)
        if not resolved:
            self.health_cache.set(path, "offline")
            self.log_event(f"Pane B folder unavailable: {_single_line(path)}", severity="error")
            return False
        access = probe_dir_access(resolved)
        if access != "ok":
            self.health_cache.set(path, access)
            self.health_cache.set(resolved, access)
            self.log_event(f"Pane B access {access}: {_single_line(resolved)}", severity="warning")
            return False
        self._pane_b_clear_visual()
        self.pane_b_mark_anchor = None
        self.pane_b_dir = resolved
        self._record_nav_visit("pane_b", resolved)
        self._pane_b_folder_cache.clear()
        self._save_pref("dual_pane_b_path", resolved)
        try:
            self.bookmarks.record_recent(resolved)
        except Exception:
            pass
        self.pane_b_listing = list_directory_split(
            resolved,
            show_hidden=self.explorer_show_hidden,
            sort_mode=self.pane_b_sort,
            pinned_keys=self._explorer_pinned_keys(),
            health_cache=self.health_cache,
        )
        entries = self._pane_b_entries()
        self.pane_b_cursor = 0
        if select_child and entries:
            want = _safe_norm_key(select_child)
            for idx, entry in enumerate(entries):
                if want and _safe_norm_key(entry.path) == want:
                    self.pane_b_cursor = idx
                    break
        try:
            if not select_child:
                self.query_one("#pane-b", SecondaryFolderPane)._offset = 0
        except Exception:
            pass
        self._dispatch_pane_b_access_probe(resolved)
        if refresh and self.is_running:
            self.refresh_surfaces()
        if self.is_running:
            self._dispatch_fs_watch_poll(reason="seed")
        return True

    def pane_b_refresh(self, *, preserve_path: str = "", refresh: bool = True) -> None:
        if not self.pane_b_dir:
            return
        if not safe_is_dir(self.pane_b_dir):
            pdir = parent_directory(self.pane_b_dir)
            if pdir and safe_is_dir(pdir):
                self.pane_b_load_dir(pdir, refresh=refresh)
            return
        keep = preserve_path
        if not keep:
            cur = self._pane_b_selected_entry()
            if cur is not None:
                keep = cur.path
        self._pane_b_folder_cache.clear()
        self.pane_b_listing = list_directory_split(
            self.pane_b_dir,
            show_hidden=self.explorer_show_hidden,
            sort_mode=self.pane_b_sort,
            pinned_keys=self._explorer_pinned_keys(),
            health_cache=self.health_cache,
        )
        entries = self._pane_b_entries()
        if not entries:
            self.pane_b_cursor = 0
        elif keep:
            want = _safe_norm_key(keep)
            found = next((i for i, e in enumerate(entries) if want and _safe_norm_key(e.path) == want), None)
            self.pane_b_cursor = found if found is not None else min(self.pane_b_cursor, len(entries) - 1)
        else:
            self.pane_b_cursor = min(self.pane_b_cursor, len(entries) - 1)
        self._dispatch_pane_b_access_probe(self.pane_b_dir)
        if refresh and self.is_running:
            self.refresh_surfaces()

    def pane_b_move(self, delta: int) -> None:
        total = len(self.pane_b_listing.folders) + len(self.pane_b_listing.files)
        if total <= 0:
            return
        new_idx = max(0, min(self.pane_b_cursor + delta, total - 1))
        if new_idx == self.pane_b_cursor:
            return
        self.pane_b_cursor = new_idx
        if self.pane_b_visual_anchor is not None:
            self._pane_b_apply_visual_span()
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_set_cursor(self, idx: int) -> None:
        total = len(self.pane_b_listing.folders) + len(self.pane_b_listing.files)
        if total <= 0:
            return
        self.pane_b_cursor = max(0, min(idx, total - 1))
        if self.pane_b_visual_anchor is not None:
            self._pane_b_apply_visual_span()
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_drill_in(self, *, inspect_files: bool = True) -> None:
        cur = self._pane_b_selected_entry()
        if cur is None:
            return
        if cur.kind == "folder":
            if cur.state in {"denied", "offline"}:
                self.log_event(f"Access {cur.state}: {_single_line(cur.name)}", severity="warning")
                return
            cached = self.health_cache.get(cur.path)
            if cached in {"denied", "offline"}:
                self.log_event(f"Access {cached}: {_single_line(cur.name)}", severity="warning")
                return
            self.pane_b_load_dir(cur.path)
            return
        if inspect_files or self.size.width >= 100:
            self.action_open_inspector()

    def pane_b_glide_up(self) -> None:
        if not self.pane_b_dir:
            return
        pdir = parent_directory(self.pane_b_dir)
        if pdir is None:
            self.log_event("Pane B is already at filesystem root")
            return
        prev = self.pane_b_dir
        self.pane_b_load_dir(pdir, select_child=prev)

    def pane_b_cycle_sort(self) -> None:
        idx = EXPLORER_FILE_SORTS.index(self.pane_b_sort) if self.pane_b_sort in EXPLORER_FILE_SORTS else -1
        self.pane_b_sort = EXPLORER_FILE_SORTS[(idx + 1) % len(EXPLORER_FILE_SORTS)]
        self._save_pref("dual_pane_b_sort", self.pane_b_sort)
        self.pane_b_refresh(refresh=True)
        self.log_event(f"Pane B order: {EXPLORER_SORT_LONG_LABELS[self.pane_b_sort]}")

    def pane_b_toggle_mark(self, *, advance: bool = True) -> None:
        entries = self._pane_b_entries()
        if not entries:
            return
        self._pane_b_clear_visual()
        cur = max(0, min(self.pane_b_cursor, len(entries) - 1))
        entry = entries[cur]
        if not self._pane_b_entry_is_accessible(entry):
            self.log_event(f"Access {entry.state}: cannot mark {_single_line(entry.name)}", severity="warning")
            return
        root_ref = self.pane_b_dir or _safe_cwd()
        now_marked = self.marked.toggle(entry, root_ref)
        self.pane_b_mark_anchor = cur
        if advance and cur < len(entries) - 1:
            self.pane_b_cursor = cur + 1
        verb = "Marked" if now_marked else "Unmarked"
        self.log_event(f"{verb} {_single_line(entry.name)} · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_range_step(self, delta: int) -> None:
        entries = self._pane_b_entries()
        if not entries:
            return
        self._pane_b_clear_visual()
        cur = max(0, min(self.pane_b_cursor, len(entries) - 1))
        nxt = max(0, min(cur + delta, len(entries) - 1))
        root_ref = self.pane_b_dir or _safe_cwd()
        candidates = [entries[cur]] if cur == nxt else [entries[cur], entries[nxt]]
        batch = [e for e in candidates if self._pane_b_entry_is_accessible(e)]
        if batch:
            self.marked.mark_many(batch, root_ref)
            self.log_event(f"Range selected · {self.marked.count} in queue")
        if self.pane_b_mark_anchor is None:
            self.pane_b_mark_anchor = cur
        self.pane_b_cursor = nxt
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_toggle_visual(self) -> None:
        entries = self._pane_b_entries()
        if not entries:
            return
        if self.pane_b_visual_anchor is not None:
            self._pane_b_clear_visual()
            self.log_event(f"Visual range locked · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return
        cur = max(0, min(self.pane_b_cursor, len(entries) - 1))
        if not self._pane_b_entry_is_accessible(entries[cur]):
            self.log_event(f"Access {entries[cur].state}: cannot mark {_single_line(entries[cur].name)}", severity="warning")
            return
        self.pane_b_visual_anchor = cur
        self.pane_b_mark_anchor = cur
        self._pane_b_visual_preexisting = {_safe_norm_key(it.path) for it in self.marked.items()} - {""}
        self._pane_b_visual_span_paths = set()
        self._pane_b_apply_visual_span()
        self.log_event("Visual range mode · ↑↓ sweep · V keep · Esc exit")
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_select_all(self) -> None:
        entries = self._pane_b_entries()
        if not entries:
            return
        selectable = [e for e in entries if self._pane_b_entry_is_accessible(e)]
        if not selectable:
            self.log_event("No accessible items to select in Pane B", severity="warning")
            return
        self._pane_b_clear_visual()
        root_ref = self.pane_b_dir or _safe_cwd()
        marked_now, count = self.marked.toggle_all(selectable, root_ref)
        verb = "Marked" if marked_now else "Unmarked"
        self.log_event(f"{verb} all {count} item(s) in Pane B · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def pane_b_click_select(
        self,
        idx: int,
        *,
        ctrl: bool = False,
        shift: bool = False,
        double: bool = False,
    ) -> None:
        entries = self._pane_b_entries()
        if not entries:
            return
        if idx < 0 or idx >= len(entries):
            return
        target_entry = entries[idx]
        if not self._pane_b_entry_is_accessible(target_entry):
            return
        self._pane_b_clear_visual()
        root_ref = self.pane_b_dir or _safe_cwd()
        if shift:
            anchor = self.pane_b_mark_anchor if self.pane_b_mark_anchor is not None else self.pane_b_cursor
            lo, hi = min(anchor, idx), max(anchor, idx)
            batch = [e for e in entries[lo : hi + 1] if self._pane_b_entry_is_accessible(e)]
            if batch:
                self.marked.mark_many(batch, root_ref)
            self.pane_b_cursor = idx
            self.log_event(f"Range marked {len(batch)} item(s) · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return
        self.pane_b_cursor = idx
        self.pane_b_mark_anchor = idx
        if ctrl:
            now_marked = self.marked.toggle(target_entry, root_ref)
            verb = "Marked" if now_marked else "Unmarked"
            self.log_event(f"{verb} {_single_line(target_entry.name)} · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return
        if double and target_entry.kind == "folder":
            self.pane_b_load_dir(target_entry.path)
            return
        if self.is_running:
            self.refresh_surfaces()

    def _refresh_pane_b_dossier(self, insp: DossierInspector) -> None:
        cur = self._pane_b_selected_entry()
        if cur is None:
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == "pane_b":
                self._cancel_plugin_dossier_worker()
            if not self.pane_b_dir:
                insp.update_explorer_view(
                    name="",
                    path="",
                    is_dir=True,
                    size=None,
                    modified=None,
                    filetype="Folder",
                    pane_badge="PANE B DOSSIER",
                )
                return
            p = Path(self.pane_b_dir)
            insp.update_explorer_view(
                name=p.name or self.pane_b_dir,
                path=self.pane_b_dir,
                is_dir=True,
                size=None,
                modified=None,
                filetype="Folder",
                pinned_group=self._pinned_group_for_path(self.pane_b_dir),
                listing=self.pane_b_listing,
                pane_badge="PANE B DOSSIER",
            )
            return
        grp = self._pinned_group_for_path(cur.path if cur.kind == "folder" else self.pane_b_dir)
        if cur.kind == "folder":
            if self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == "pane_b":
                self._cancel_plugin_dossier_worker()
            blocked_state = (
                cur.state
                if cur.state in {"denied", "offline"}
                else (self.health_cache.get(cur.path) or "")
            )
            if blocked_state in {"denied", "offline"}:
                err_msg = "Access denied" if blocked_state == "denied" else "Folder offline"
                blocked_listing = DirListing(path=cur.path, folders=(), files=(), error=err_msg)
                insp.update_explorer_view(
                    name=cur.name,
                    path=cur.path,
                    is_dir=True,
                    size=None,
                    modified=cur.modified,
                    filetype="Folder",
                    pinned_group=grp,
                    listing=blocked_listing,
                    pane_badge="PANE B DOSSIER",
                )
                return
            ckey = _safe_norm_key(cur.path)
            listing = self._pane_b_folder_cache.get(ckey) if ckey else None
            if listing is None:
                listing = list_directory_split(
                    cur.path,
                    show_hidden=self.explorer_show_hidden,
                    sort_mode=self.pane_b_sort,
                    pinned_keys=self._explorer_pinned_keys(),
                    health_cache=self.health_cache,
                )
                if len(self._pane_b_folder_cache) >= 32:
                    self._pane_b_folder_cache.clear()
                if ckey:
                    self._pane_b_folder_cache[ckey] = listing
            insp.update_explorer_view(
                name=cur.name,
                path=cur.path,
                is_dir=True,
                size=None,
                modified=cur.modified,
                filetype="Folder",
                pinned_group=grp,
                listing=listing,
                pane_badge="PANE B DOSSIER",
            )
            return
        plugin_dossier: DossierPluginResult | None = None
        plugin_match: LoadedPlugin | None = None
        plugin_pending = False
        if cur.state not in {"denied", "offline"}:
            plugin_dossier, plugin_match, plugin_pending = self._request_async_plugin_dossier(
                "pane_b",
                cur.path,
                cur.modified,
                cur.size,
                is_link=bool(cur.is_link),
                width=self._dossier_plugin_width(),
            )
        elif self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == "pane_b":
            self._cancel_plugin_dossier_worker()
        has_plugin_body = plugin_dossier is not None and plugin_dossier.renderable is not None
        preview = None if (has_plugin_body or plugin_pending) else self._preview_for(cur)
        insp.update_explorer_view(
            name=cur.name,
            path=cur.path,
            is_dir=False,
            size=cur.size,
            modified=cur.modified,
            filetype=cur.filetype,
            pinned_group=grp,
            preview=preview,
            pending=plugin_pending,
            pane_badge="PANE B DOSSIER",
            plugin_dossier=plugin_dossier,
            plugin_match=plugin_match,
        )

    def _focus_pane_a_widget(self) -> None:
        if self.view_mode == "explorer":
            if self.explorer_places_rail and self.size.width < 96:
                self.explorer_places_rail = False
                self.refresh_surfaces()
            target = "#explorer-right" if (self.explorer_drawer_active or self._explorer_last_focus_pane == "right") else "#explorer-center"
            self.query_one(target).focus()
        else:
            self.query_one("#tree", FolioTree).focus()

    def open_folder_in_active_pane(self, path: str) -> None:
        resolved, reason = self._validate_accessible_dir(path)
        if resolved is None:
            self.log_event(f"Folder {reason}: {_single_line(str(path))}", severity="warning")
            if self.is_running:
                self.refresh_surfaces()
            return
        pane = self._active_nav_pane()
        if pane == "pane_b":
            if self.pane_b_load_dir(resolved):
                if self.is_running:
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
                self.log_event(f"Pane B: {_single_line(resolved)}")
            return
        if pane == "explorer":
            self.explorer_jump_to_dir(resolved)
            return
        self.load_folder(resolved)
        if self.is_running:
            self.query_one("#tree", FolioTree).focus()

    def action_toggle_dual_split(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        if self.dual_open:
            self._pane_b_clear_visual()
            self._cancel_pane_b_probe_worker()
            self.dual_open = False
            self.dual_active_pane = "A"
            self.refresh_surfaces()
            self._focus_pane_a_widget()
            self.log_event("Dual-folder split OFF · single-pane layout restored")
            return
        seed = self._seed_pane_b_path()
        self.dual_open = True
        self.dual_active_pane = "A"
        self.pane_b_load_dir(seed, refresh=False)
        self.refresh_surfaces()
        self._focus_pane_a_widget()
        self.log_event(f"Dual-folder split ON · Pane B: {self.pane_b_dir} · \\ or Alt+↑↓ switches panes")

    def action_switch_dual_pane(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        if not self.dual_open:
            self.log_event("Dual split is off · press S to open Pane B")
            return
        if self.dual_active_pane == "A":
            self.action_focus_pane_b()
        else:
            self.action_focus_pane_a()

    def action_focus_pane_b(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input) or not self.dual_open:
            return
        self.dual_active_pane = "B"
        self.refresh_surfaces()
        self.query_one("#pane-b", SecondaryFolderPane).focus()

    def action_focus_pane_a(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input) or not self.dual_open:
            return
        self.dual_active_pane = "A"
        self.refresh_surfaces()
        self._focus_pane_a_widget()

    # --- Interactive Option A Compare Workbench (v2.2 inc-3) ---

    def action_compare(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        from folio.compare_screen import ComparePickerModal, CompareScreen

        pane_a_dir = (
            (self.explorer_dir or None)
            if self.view_mode == "explorer"
            else (self.root.path if self.root is not None else None)
        )
        pane_b_dir = self.pane_b_dir or None
        active_dir = pane_b_dir if (self._is_pane_b_active() and pane_b_dir) else pane_a_dir

        resolution, left_path, right_path = resolve_compare_targets(
            self.marked.sorted_paths(),
            dual_open=self.dual_open,
            pane_a_dir=pane_a_dir,
            pane_b_dir=pane_b_dir,
            active_dir=active_dir,
        )

        def _on_compare_done(modified: bool | None) -> None:
            if modified:
                self.log_event("Compare finished with changes · rescanning")
                self.action_rescan(force=True)

        if resolution in {"folder", "file"}:
            self.push_screen(
                CompareScreen(left_path, right_path, initial_kind=resolution),
                _on_compare_done,
            )
            return

        def _on_picker_done(picked: tuple[str, str, str, str] | None) -> None:
            if not picked:
                return
            l_path, r_path, kind, mode = picked
            self.push_screen(
                CompareScreen(l_path, r_path, initial_kind=kind, mode=mode),
                _on_compare_done,
            )

        initial_error = (
            "Selected marked items must both be folders or both be files."
            if resolution == "mismatch"
            else ""
        )
        self.push_screen(
            ComparePickerModal(
                initial_left=left_path,
                initial_right=right_path,
                initial_error=initial_error,
            ),
            _on_picker_done,
        )

    # --- Option 3 Miller Explorer & Root Finder Engine Wiring ---

    def _explorer_highlighted_folder(self) -> FolderItem | None:
        folders = self.explorer_center_listing.folders
        if not folders or self.explorer_folder_cursor < 0:
            return None
        if self.explorer_folder_cursor >= len(folders):
            return folders[-1]
        return folders[self.explorer_folder_cursor]

    def _explorer_highlighted_file(self) -> object | None:
        files = self.explorer_right_listing.files
        if not files:
            return None
        idx = max(0, min(self.explorer_right_cursor, len(files) - 1))
        return files[idx]

    def _explorer_highlighted_hit(self) -> FindHit | None:
        hits = self.explorer_find_hits
        if not hits:
            return None
        idx = max(0, min(self.explorer_right_cursor, len(hits) - 1))
        return hits[idx]

    def _explorer_highlighted_content_hit(self) -> ContentHit | None:
        hits = self.explorer_content_hits
        if not hits:
            return None
        idx = max(0, min(self.explorer_right_cursor, len(hits) - 1))
        return hits[idx]

    def _explorer_selected_entry(self) -> Entry | None:
        if self.explorer_content_active:
            chit = self._explorer_highlighted_content_hit()
            if chit is not None:
                return Entry(
                    uid=norm_key(chit.path),
                    name=chit.name,
                    kind="file",
                    path=chit.path,
                    size=chit.size,
                    filetype=Path(chit.name).suffix.lstrip(".").upper() or "File",
                )
        if self.explorer_finder_active:
            hit = self._explorer_highlighted_hit()
            if hit is not None:
                return Entry(
                    uid=norm_key(hit.path),
                    name=hit.name,
                    kind="folder" if hit.is_dir else "file",
                    path=hit.path,
                    size=hit.size,
                    filetype="Folder" if hit.is_dir else (Path(hit.name).suffix.lstrip(".").upper() or "File"),
                )
        try:
            right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
            insp_focused = self.query_one("#inspector", DossierInspector).has_focus
        except Exception:
            right_focused = False
            insp_focused = False
        right_selected = right_focused or (insp_focused and self._explorer_last_focus_pane == "right")
        if right_selected and not self.explorer_drawer_active:
            fl = self._explorer_highlighted_file()
            if fl is not None:
                return Entry(
                    uid=norm_key(fl.path),  # type: ignore[attr-defined]
                    name=fl.name,  # type: ignore[attr-defined]
                    kind="file",
                    path=fl.path,  # type: ignore[attr-defined]
                    size=fl.size,  # type: ignore[attr-defined]
                    modified=fl.modified,  # type: ignore[attr-defined]
                    filetype=fl.ext,  # type: ignore[attr-defined]
                    is_link=fl.is_link,  # type: ignore[attr-defined]
                )
        sub = self._explorer_highlighted_folder()
        if sub is not None and sub.access == "ok":
            return Entry(uid=norm_key(sub.path), name=sub.name, kind="folder", path=sub.path, filetype="Folder")
        if self.explorer_dir:
            p = Path(self.explorer_dir)
            return Entry(uid=norm_key(self.explorer_dir), name=p.name or self.explorer_dir, kind="folder", path=self.explorer_dir, filetype="Folder")
        return None

    def _seed_explorer_from_path(self, path: str, *, prefer_parent: bool = True) -> None:
        resolved = safe_resolve(path)
        if not resolved or not safe_is_dir(resolved):
            self.log_event(f"Explorer seed folder unavailable: {path}", severity="error")
            resolved = _safe_cwd()
            if not resolved or not safe_is_dir(resolved):
                return
        pdir = parent_directory(resolved) if prefer_parent else None
        if pdir is not None and safe_is_dir(pdir):
            self._explorer_load_dir(pdir, select_child=resolved, refresh=False)
        else:
            self._explorer_load_dir(resolved, select_child="", refresh=False)

    def _explorer_pinned_keys(self) -> frozenset[str]:
        return frozenset(norm_key(b.path) for b in self.bookmarks.pins)

    def _cancel_explorer_nav_workers(self) -> None:
        if self._explorer_right_cancel is not None:
            self._explorer_right_cancel.set()
            self._explorer_right_cancel = None
        self.explorer_right_generation += 1
        if self._explorer_probe_cancel is not None:
            self._explorer_probe_cancel.set()
            self._explorer_probe_cancel = None
        self.explorer_probe_generation += 1

    def _explorer_expected_right_target(self) -> str:
        sub = self._explorer_highlighted_folder()
        if sub is not None and sub.access == "ok":
            return sub.path
        return self.explorer_dir

    def _explorer_dispatch_right_listing(self, target_path: str, preserve_file: str = "") -> int:
        if self._explorer_right_cancel is not None:
            self._explorer_right_cancel.set()
        self.explorer_right_generation += 1
        gen = self.explorer_right_generation
        cancel_ev = threading.Event()
        self._explorer_right_cancel = cancel_ev
        if not target_path:
            self.explorer_right_listing = DirListing(path="", folders=(), files=())
            self.explorer_right_cursor = 0
            return gen

        cached = self._explorer_folder_cache.get(norm_key(target_path))
        if cached is not None:
            self.explorer_right_listing = cached
            self.explorer_right_cursor = 0
            if preserve_file and cached.files:
                want = norm_key(preserve_file)
                for idx, fl in enumerate(cached.files):
                    if norm_key(fl.path) == want:
                        self.explorer_right_cursor = idx
                        break

        show_hid = self.explorer_show_hidden
        fsort = self.explorer_folder_sort
        filesort = self.explorer_file_sort
        pkeys = self._explorer_pinned_keys()
        hcache = self.health_cache

        if not self.is_running:
            return gen

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            listing = list_directory_split(
                target_path,
                show_hidden=show_hid,
                folder_sort=fsort,
                file_sort=filesort,
                pinned_keys=pkeys,
                health_cache=hcache,
            )
            if cancel_ev.is_set():
                return
            self.post_message(ExplorerRightListingMessage(gen, target_path, listing, preserve_file))

        self.run_worker(
            _worker,
            name=f"explorer-right-{gen}",
            group="folio-explorer-right",
            thread=True,
            exclusive=False,
        )
        return gen

    def _explorer_dispatch_access_probe(
        self,
        dir_path: str,
        parent_dir: str | None,
        paths: Sequence[str],
    ) -> int:
        if self._explorer_probe_cancel is not None:
            self._explorer_probe_cancel.set()
        self.explorer_probe_generation += 1
        gen = self.explorer_probe_generation
        cancel_ev = threading.Event()
        self._explorer_probe_cancel = cancel_ev
        probe_paths = tuple(paths)
        if not probe_paths or not self.is_running:
            return gen

        hcache = self.health_cache

        def _worker() -> None:
            if cancel_ev.is_set():
                return
            access_map = probe_folder_access_map(
                probe_paths,
                health_cache=hcache,
                cancel_event=cancel_ev,
            )
            if cancel_ev.is_set():
                return
            self.post_message(ExplorerAccessProbeMessage(gen, dir_path, parent_dir, access_map))

        self.run_worker(
            _worker,
            name=f"explorer-probe-{gen}",
            group="folio-explorer-probe",
            thread=True,
            exclusive=False,
        )
        return gen

    def on_explorer_right_listing_message(self, message: ExplorerRightListingMessage) -> None:
        if self.view_mode != "explorer":
            return
        if message.generation != self.explorer_right_generation:
            return
        expected = self._explorer_expected_right_target()
        if not expected or not message.target_path:
            return
        if norm_key(message.target_path) != norm_key(expected):
            return
        self.explorer_right_listing = message.listing
        if not message.listing.error:
            if len(self._explorer_folder_cache) >= 32:
                self._explorer_folder_cache.clear()
            self._explorer_folder_cache[norm_key(message.target_path)] = message.listing
        self.explorer_right_cursor = 0
        if message.preserve_file and self.explorer_right_listing.files:
            want = norm_key(message.preserve_file)
            for idx, fl in enumerate(self.explorer_right_listing.files):
                if norm_key(fl.path) == want:
                    self.explorer_right_cursor = idx
                    break
        if self.is_running:
            self.refresh_surfaces()

    def on_explorer_access_probe_message(self, message: ExplorerAccessProbeMessage) -> None:
        if self.view_mode != "explorer":
            return
        if message.generation != self.explorer_probe_generation:
            return
        if not self.explorer_dir or not message.dir_path:
            return
        if norm_key(message.dir_path) != norm_key(self.explorer_dir):
            return
        if not message.access_map:
            return

        center_changed = False
        new_center_folders: list[FolderItem] = []
        for item in self.explorer_center_listing.folders:
            st = message.access_map.get(norm_key(item.path))
            if st is not None and st != item.access:
                center_changed = True
                new_center_folders.append(
                    FolderItem(
                        name=item.name,
                        path=item.path,
                        modified=item.modified,
                        is_link=item.is_link,
                        is_hidden=item.is_hidden,
                        access=st,
                    )
                )
            else:
                new_center_folders.append(item)

        if center_changed:
            self.explorer_center_listing = DirListing(
                path=self.explorer_center_listing.path,
                folders=tuple(new_center_folders),
                files=self.explorer_center_listing.files,
                error=self.explorer_center_listing.error,
            )

        parent_changed = False
        if (
            message.parent_dir
            and self.explorer_parent_dir
            and norm_key(message.parent_dir) == norm_key(self.explorer_parent_dir)
        ):
            new_parent_folders: list[FolderItem] = []
            for item in self.explorer_parent_folders:
                st = message.access_map.get(norm_key(item.path))
                if st is not None and st != item.access:
                    parent_changed = True
                    new_parent_folders.append(
                        FolderItem(
                            name=item.name,
                            path=item.path,
                            modified=item.modified,
                            is_link=item.is_link,
                            is_hidden=item.is_hidden,
                            access=st,
                        )
                    )
                else:
                    new_parent_folders.append(item)
            if parent_changed:
                self.explorer_parent_folders = tuple(new_parent_folders)

        folders = self.explorer_center_listing.folders
        old_cursor = self.explorer_folder_cursor
        cursor_shifted = False
        if folders:
            if old_cursor < 0:
                nxt = _first_accessible_folder_index(folders)
                if nxt != old_cursor:
                    self.explorer_folder_cursor = nxt
                    cursor_shifted = True
            elif old_cursor >= len(folders) or folders[old_cursor].access != "ok":
                nxt = -1
                for i in range(old_cursor + 1, len(folders)):
                    if folders[i].access == "ok":
                        nxt = i
                        break
                if nxt < 0:
                    nxt = _first_accessible_folder_index(folders)
                if nxt != old_cursor:
                    self.explorer_folder_cursor = nxt
                    cursor_shifted = True

        if cursor_shifted:
            self._explorer_clear_visual()
            self._explorer_sync_right_listing()

        if (center_changed or parent_changed or cursor_shifted) and self.is_running:
            self.refresh_surfaces()

    def _explorer_sync_right_listing(self, *, preserve_file: str = "") -> None:
        target = self._explorer_expected_right_target()
        self._explorer_dispatch_right_listing(target, preserve_file=preserve_file)

    def _explorer_load_dir(
        self,
        path: str,
        *,
        select_child: str = "",
        refresh: bool = True,
        preserve_file: str = "",
        seed_watch: bool = True,
    ) -> None:
        resolved = safe_resolve(path)
        if not resolved or not safe_is_dir(resolved):
            self.log_event(f"Explorer folder unavailable: {path}", severity="error")
            return
        self._explorer_clear_visual()
        self.explorer_mark_anchor_center = None
        self.explorer_mark_anchor_right = None
        self.explorer_dir = resolved
        self._record_nav_visit("explorer", resolved)
        self._explorer_last_focus_pane = "center"
        pkeys = self._explorer_pinned_keys()
        self.explorer_center_listing = list_directory_split(
            resolved,
            show_hidden=self.explorer_show_hidden,
            folder_sort=self.explorer_folder_sort,
            file_sort=self.explorer_file_sort,
            pinned_keys=pkeys,
            health_cache=self.health_cache,
        )
        pdir = parent_directory(resolved)
        self.explorer_parent_dir = pdir
        if pdir is not None:
            self.explorer_parent_folders = list_directory_split(
                pdir,
                show_hidden=self.explorer_show_hidden,
                folder_sort=self.explorer_folder_sort,
                pinned_keys=pkeys,
                health_cache=self.health_cache,
            ).folders
        else:
            self.explorer_parent_folders = ()

        folders = self.explorer_center_listing.folders
        selected_idx = -1
        if select_child and folders:
            want = norm_key(select_child)
            for idx, item in enumerate(folders):
                if norm_key(item.path) == want and item.access == "ok":
                    selected_idx = idx
                    break
        if selected_idx < 0 and folders:
            selected_idx = _first_accessible_folder_index(folders)
        self.explorer_folder_cursor = selected_idx if folders else 0
        self.explorer_narrow_show_files = False
        self._explorer_sync_right_listing(preserve_file=preserve_file)
        probe_paths = [f.path for f in folders] + [f.path for f in self.explorer_parent_folders]
        self._explorer_dispatch_access_probe(resolved, pdir, probe_paths)
        if refresh and self.is_running:
            self.refresh_surfaces()
        if seed_watch and self.is_running:
            self._dispatch_fs_watch_poll(reason="seed")

    def explorer_cycle_folder_sort(self) -> None:
        idx = EXPLORER_FOLDER_SORTS.index(self.explorer_folder_sort) if self.explorer_folder_sort in EXPLORER_FOLDER_SORTS else -1
        self.explorer_folder_sort = EXPLORER_FOLDER_SORTS[(idx + 1) % len(EXPLORER_FOLDER_SORTS)]
        self._save_pref("explorer_folder_sort", self.explorer_folder_sort)
        self._explorer_folder_cache.clear()
        if self.explorer_dir:
            sub = self._explorer_highlighted_folder()
            self._explorer_load_dir(self.explorer_dir, select_child=sub.path if sub else "")
        else:
            self.refresh_surfaces()
        self.log_event(f"Folder sort: {EXPLORER_SORT_LONG_LABELS[self.explorer_folder_sort]}")

    def explorer_cycle_file_sort(self) -> None:
        idx = EXPLORER_FILE_SORTS.index(self.explorer_file_sort) if self.explorer_file_sort in EXPLORER_FILE_SORTS else -1
        self.explorer_set_file_sort(EXPLORER_FILE_SORTS[(idx + 1) % len(EXPLORER_FILE_SORTS)])

    def explorer_set_file_sort(self, mode: str) -> None:
        if mode == "name_toggle":
            target = "name_desc" if self.explorer_file_sort == "name_asc" else "name_asc"
        elif mode in EXPLORER_FILE_SORTS:
            target = mode
        else:
            return
        self.explorer_file_sort = target
        self._save_pref("explorer_file_sort", self.explorer_file_sort)
        self._explorer_folder_cache.clear()
        cur_fl = self._explorer_highlighted_file()
        keep = cur_fl.path if cur_fl is not None else ""  # type: ignore[attr-defined]
        self._explorer_sync_right_listing(preserve_file=keep)
        self.refresh_surfaces()
        self.log_event(f"File sort: {EXPLORER_SORT_LONG_LABELS[self.explorer_file_sort]}")

    def explorer_cycle_find_sort(self) -> None:
        idx = EXPLORER_FIND_SORTS.index(self.explorer_find_sort) if self.explorer_find_sort in EXPLORER_FIND_SORTS else -1
        self.explorer_find_sort = EXPLORER_FIND_SORTS[(idx + 1) % len(EXPLORER_FIND_SORTS)]
        cur_hit = self._explorer_highlighted_hit()
        keep_path = cur_hit.path if cur_hit is not None else ""
        if self.explorer_find_hits:
            self.explorer_find_hits = sort_find_hits(self.explorer_find_hits, self.explorer_find_sort)
            if keep_path:
                want = norm_key(keep_path)
                for idx_h, h in enumerate(self.explorer_find_hits):
                    if norm_key(h.path) == want:
                        self.explorer_right_cursor = idx_h
                        break
        self.refresh_surfaces()
        self.log_event(f"Finder sort: {EXPLORER_SORT_LONG_LABELS[self.explorer_find_sort]}")

    def explorer_active_anchor_path(self) -> str:
        if not self.explorer_dir or not self.explorer_anchors:
            return ""
        cur_k = norm_key(self.explorer_dir)
        best = ""
        best_len = -1
        for anc in self.explorer_anchors:
            ak = norm_key(anc.path)
            if cur_k == ak or cur_k.startswith(ak.rstrip(os.sep) + os.sep):
                if len(ak) > best_len:
                    best = anc.path
                    best_len = len(ak)
        return best

    def explorer_move_center(self, delta: int) -> None:
        folders = self.explorer_center_listing.folders
        if not folders:
            return
        new_idx = _step_accessible_folder_index(folders, self.explorer_folder_cursor, delta)
        if new_idx == self.explorer_folder_cursor:
            return
        self.explorer_folder_cursor = new_idx
        self._explorer_sync_right_listing()
        if new_idx >= 0 and self.explorer_visual_pane == "center" and self.explorer_visual_anchor is not None:
            self._explorer_apply_visual_span("center")
        elif new_idx < 0:
            self._explorer_clear_visual()
        if self.is_running:
            self.refresh_surfaces()

    def explorer_set_center_cursor(self, idx: int) -> None:
        folders = self.explorer_center_listing.folders
        if not folders:
            return
        clamped = max(0, min(idx, len(folders) - 1))
        if folders[clamped].access != "ok":
            return
        self.explorer_folder_cursor = clamped
        self._explorer_sync_right_listing()
        if self.explorer_visual_pane == "center" and self.explorer_visual_anchor is not None:
            self._explorer_apply_visual_span("center")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_move_right(self, delta: int) -> None:
        if self.explorer_content_active:
            total = len(self.explorer_content_hits)
        elif self.explorer_finder_active:
            total = len(self.explorer_find_hits)
        else:
            total = len(self.explorer_right_listing.files)
        if total <= 0:
            return
        prev = self.explorer_right_cursor
        self.explorer_right_cursor = max(0, min(self.explorer_right_cursor + delta, total - 1))
        if self.explorer_content_active and self.explorer_right_cursor != prev:
            self.content_match_cursor = 0
        if self.explorer_visual_pane == "right" and self.explorer_visual_anchor is not None:
            self._explorer_apply_visual_span("right")
        self.refresh_surfaces()

    def explorer_set_right_cursor(self, idx: int) -> None:
        if self.explorer_content_active:
            total = len(self.explorer_content_hits)
        elif self.explorer_finder_active:
            total = len(self.explorer_find_hits)
        else:
            total = len(self.explorer_right_listing.files)
        if total <= 0:
            return
        prev = self.explorer_right_cursor
        self.explorer_right_cursor = max(0, min(idx, total - 1))
        if self.explorer_content_active and self.explorer_right_cursor != prev:
            self.content_match_cursor = 0
        self.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
        if self.explorer_visual_pane == "right" and self.explorer_visual_anchor is not None:
            self._explorer_apply_visual_span("right")
        self.refresh_surfaces()

    def explorer_move_parent(self, delta: int) -> None:
        if self.explorer_drawer_active:
            return
        if self.explorer_is_places_rail_active():
            items = self.explorer_places_rail_items()
            if not items:
                self.explorer_places_cursor = -1
                return
            nxt = _step_accessible_places_index(items, self.explorer_places_cursor, delta)
            self.explorer_places_cursor = nxt
            self._sync_places_cursor(items)
            if self.explorer_places_cursor < 0:
                self.log_event("All Places rail entries are restricted or offline", severity="warning")
            if self.is_running:
                try:
                    self.query_one("#explorer-parent", MillerParentPane).refresh()
                except Exception:
                    pass
            return
        siblings = self.explorer_parent_folders
        if not siblings:
            return
        cur_k = norm_key(self.explorer_dir)
        cur_idx = next((i for i, f in enumerate(siblings) if norm_key(f.path) == cur_k), -1)
        nxt = _step_accessible_folder_index(siblings, cur_idx, delta)
        if nxt >= 0 and nxt != cur_idx:
            self._explorer_load_dir(siblings[nxt].path)

    def explorer_select_parent_path(self, path: str) -> None:
        if not is_valid_path_input(path):
            return
        try:
            target_key = norm_key(path)
        except (OSError, ValueError):
            self.log_event(f"Folder unavailable: {path}", severity="error")
            return
        for sib in self.explorer_parent_folders:
            try:
                sib_key = norm_key(sib.path)
            except (OSError, ValueError):
                continue
            if sib_key == target_key and sib.access != "ok":
                self.log_event(f"Access {sib.access}: {sib.name}", severity="warning")
                return
        cached_state = self.health_cache.get(path)
        if cached_state is not None and cached_state != "ok":
            self.log_event(f"Access {cached_state}: {Path(path).name or path}", severity="warning")
            return
        if not safe_is_dir(path):
            self.log_event(f"Folder unavailable: {path}", severity="error")
            return
        if self.explorer_finder_active:
            self._clear_explorer_finder(refresh=False)
        if self.explorer_content_active:
            self._clear_explorer_content(refresh=False)
        self._explorer_load_dir(path)
        if self.is_running:
            self.query_one("#explorer-center", MillerCurrentPane).focus()

    def explorer_jump_to_dir(self, path: str) -> None:
        if not safe_is_dir(path):
            self.log_event(f"Root unavailable: {_single_line(path)}", severity="warning")
            return
        self.explorer_places_rail = False
        self._clear_explorer_finder(refresh=False)
        self._clear_explorer_content(refresh=False)
        self._explorer_load_dir(path)
        if self.is_running:
            self.query_one("#explorer-center", MillerCurrentPane).focus()
        self.log_event(f"Explorer root: {_single_line(path)}")

    def explorer_drill_in(self) -> None:
        sub = self._explorer_highlighted_folder()
        if sub is None:
            if self.explorer_right_listing.files and (
                not self.explorer_dir
                or not self.explorer_right_listing.path
                or norm_key(self.explorer_right_listing.path) == norm_key(self.explorer_dir)
            ):
                self.explorer_narrow_show_files = True
                if self.is_running:
                    self.refresh_surfaces()
                    self.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
            elif self.explorer_center_listing.folders and self.explorer_folder_cursor < 0:
                self.log_event("All subfolders here are restricted or offline", severity="warning")
            return
        if sub.access != "ok":
            self.log_event(f"Access {sub.access}: {sub.name}", severity="warning")
            return
        cached_state = self.health_cache.get(sub.path)
        if cached_state is not None and cached_state != "ok":
            self.log_event(f"Access {cached_state}: {sub.name}", severity="warning")
            return
        right_matches = bool(
            self.explorer_right_listing.path
            and norm_key(self.explorer_right_listing.path) == norm_key(sub.path)
        )
        if right_matches and self.explorer_right_listing.error:
            err_lower = self.explorer_right_listing.error.casefold()
            state: AccessState = "denied" if ("denied" in err_lower or "permission" in err_lower) else "offline"
            self.health_cache.set(sub.path, state)
            self.log_event(f"Access {state}: {sub.name} ({self.explorer_right_listing.error})", severity="warning")
            return
        if not safe_is_dir(sub.path):
            self.health_cache.set(sub.path, "offline")
            self.log_event(f"Folder unavailable: {sub.name}", severity="warning")
            return
        if right_matches and not self.explorer_right_listing.folders and self.explorer_right_listing.files:
            # Leaf folder with files: glide directly into the right Files pane
            self.explorer_narrow_show_files = True
            if self.is_running:
                self.refresh_surfaces()
                self.query_one("#explorer-right", ExplorerFilesFinderPane).focus()
            return
        self._explorer_load_dir(sub.path)
        if self.is_running:
            self.query_one("#explorer-center", MillerCurrentPane).focus()

    def explorer_glide_up(self) -> None:
        if self.explorer_finder_active:
            self._clear_explorer_finder(refresh=False)
        if self.explorer_content_active:
            self._clear_explorer_content(refresh=False)
        self.explorer_places_rail = False
        if not self.explorer_dir:
            return
        pdir = parent_directory(self.explorer_dir)
        if pdir is None:
            self.refresh_surfaces()
            self.query_one("#explorer-center", MillerCurrentPane).focus()
            self.log_event("Already at filesystem root · press d to switch drives/anchors")
            return
        prev = self.explorer_dir
        self._explorer_load_dir(pdir, select_child=prev)
        self.query_one("#explorer-center", MillerCurrentPane).focus()

    def explorer_focus_center(self) -> None:
        self.explorer_narrow_show_files = False
        self.refresh_surfaces()
        self.query_one("#explorer-center", MillerCurrentPane).focus()

    def _explorer_clear_visual(self) -> None:
        self.explorer_visual_pane = ""
        self.explorer_visual_anchor = None
        self._explorer_visual_span_paths.clear()
        self._explorer_visual_preexisting.clear()

    def _explorer_center_is_accessible(self, idx: int) -> bool:
        folders = self.explorer_center_listing.folders
        return 0 <= idx < len(folders) and folders[idx].access == "ok"

    def _explorer_entries_for_pane(self, pane: str) -> tuple[list[Entry], str]:
        if pane == "center" and not self.explorer_drawer_active:
            root_ref = self.explorer_dir or _safe_cwd()
            entries = [
                Entry(
                    uid=norm_key(f.path),
                    name=f.name,
                    kind="folder",
                    path=f.path,
                    modified=f.modified,
                    filetype="Folder",
                    is_link=f.is_link,
                )
                for f in self.explorer_center_listing.folders
            ]
            return entries, root_ref
        if self.explorer_content_active:
            root_ref = self.explorer_content_root or self.explorer_dir or _safe_cwd()
            entries = [
                Entry(
                    uid=norm_key(h.path),
                    name=h.name,
                    kind="file",
                    path=h.path,
                    size=h.size,
                    filetype=Path(h.name).suffix.lstrip(".").upper() or "File",
                )
                for h in self.explorer_content_hits
            ]
            return entries, root_ref
        if self.explorer_finder_active:
            root_ref = self.explorer_find_root or self.explorer_dir or _safe_cwd()
            entries = [
                Entry(
                    uid=norm_key(h.path),
                    name=h.name,
                    kind="folder" if h.is_dir else "file",
                    path=h.path,
                    size=h.size,
                    filetype="Folder" if h.is_dir else (Path(h.name).suffix.lstrip(".").upper() or "File"),
                )
                for h in self.explorer_find_hits
            ]
            return entries, root_ref
        root_ref = self.explorer_right_listing.path or self.explorer_dir or _safe_cwd()
        entries = [
            Entry(
                uid=norm_key(fl.path),
                name=fl.name,
                kind="file",
                path=fl.path,
                size=fl.size,
                modified=fl.modified,
                filetype=fl.ext,
                is_link=fl.is_link,
            )
            for fl in self.explorer_right_listing.files
        ]
        return entries, root_ref

    def _explorer_apply_visual_span(self, pane: str) -> None:
        if self.explorer_visual_anchor is None or self.explorer_visual_pane != pane:
            return
        entries, root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        cur = self.explorer_folder_cursor if pane == "center" else self.explorer_right_cursor
        if self.explorer_visual_anchor < 0 or cur < 0:
            return
        lo = max(0, min(self.explorer_visual_anchor, cur))
        hi = min(len(entries) - 1, max(self.explorer_visual_anchor, cur))
        if pane == "center" and not self.explorer_drawer_active:
            folders = self.explorer_center_listing.folders
            new_entries = [
                entries[i]
                for i in range(lo, hi + 1)
                if i < len(folders) and folders[i].access == "ok"
            ]
        else:
            new_entries = entries[lo : hi + 1]
        new_paths = {e.path for e in new_entries}
        drop_paths = [p for p in self._explorer_visual_span_paths if p not in new_paths and norm_key(p) not in self._explorer_visual_preexisting]
        if drop_paths:
            self.marked.unmark_many(drop_paths)
        if new_entries:
            self.marked.mark_many(new_entries, root_ref)
        self._explorer_visual_span_paths = new_paths

    def explorer_toggle_mark(self, *, pane: str = "", advance: bool = True) -> None:
        if not pane:
            if self.explorer_drawer_active:
                pane = "right"
            else:
                try:
                    pane = "right" if self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus else "center"
                except Exception:
                    pane = "center"
        entries, root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        self._explorer_clear_visual()
        if pane == "center" and not self.explorer_drawer_active:
            folders = self.explorer_center_listing.folders
            if self.explorer_folder_cursor < 0:
                self.log_event("Cannot mark restricted or offline folders", severity="warning")
                return
            cur = min(self.explorer_folder_cursor, len(entries) - 1)
            if cur >= len(folders) or folders[cur].access != "ok":
                item_name = folders[cur].name if cur < len(folders) else "folder"
                access_lbl = folders[cur].access if cur < len(folders) else "denied"
                self.log_event(f"Access {access_lbl}: cannot mark {item_name}", severity="warning")
                return
            entry = entries[cur]
            now_marked = self.marked.toggle(entry, root_ref)
            self.explorer_mark_anchor_center = cur
            if advance:
                nxt = _step_accessible_folder_index(folders, cur, 1)
                if nxt >= 0 and nxt != cur:
                    self.explorer_folder_cursor = nxt
                    self._explorer_sync_right_listing()
            verb = "Marked" if now_marked else "Unmarked"
            self.log_event(f"{verb} {entry.name} · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return

        cur = max(0, min(self.explorer_right_cursor, len(entries) - 1))
        entry = entries[cur]
        now_marked = self.marked.toggle(entry, root_ref)
        self.explorer_mark_anchor_right = cur
        if advance and cur < len(entries) - 1:
            self.explorer_right_cursor = cur + 1
            if self.explorer_content_active:
                self.content_match_cursor = 0
        verb = "Marked" if now_marked else "Unmarked"
        self.log_event(f"{verb} {entry.name} · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_range_step(self, pane: str, delta: int) -> None:
        entries, root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        self._explorer_clear_visual()
        if pane == "center" and not self.explorer_finder_active:
            folders = self.explorer_center_listing.folders
            if self.explorer_folder_cursor < 0:
                self.log_event("Cannot mark restricted or offline folders", severity="warning")
                return
            cur = min(self.explorer_folder_cursor, len(entries) - 1)
            if cur >= len(folders) or folders[cur].access != "ok":
                item_name = folders[cur].name if cur < len(folders) else "folder"
                access_lbl = folders[cur].access if cur < len(folders) else "denied"
                self.log_event(f"Access {access_lbl}: cannot mark {item_name}", severity="warning")
                return
            nxt = _step_accessible_folder_index(folders, cur, delta)
            if nxt < 0:
                return
            batch = [entries[cur]] if cur == nxt else [entries[cur], entries[nxt]]
            self.marked.mark_many(batch, root_ref)
            if self.explorer_mark_anchor_center is None or self.explorer_mark_anchor_center < 0:
                self.explorer_mark_anchor_center = cur
            self.explorer_folder_cursor = nxt
            self._explorer_sync_right_listing()
            self.log_event(f"Range selected · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return

        cur = max(0, min(self.explorer_right_cursor, len(entries) - 1))
        nxt = max(0, min(cur + delta, len(entries) - 1))
        batch = [entries[cur]] if cur == nxt else [entries[cur], entries[nxt]]
        self.marked.mark_many(batch, root_ref)
        if self.explorer_mark_anchor_right is None:
            self.explorer_mark_anchor_right = cur
        if self.explorer_content_active and nxt != self.explorer_right_cursor:
            self.content_match_cursor = 0
        self.explorer_right_cursor = nxt
        self.log_event(f"Range selected · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_toggle_visual(self, pane: str) -> None:
        entries, _root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        if self.explorer_visual_anchor is not None and self.explorer_visual_pane == pane:
            self._explorer_clear_visual()
            self.log_event(f"Visual range locked · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return
        if pane == "center" and not self.explorer_drawer_active:
            folders = self.explorer_center_listing.folders
            if self.explorer_folder_cursor < 0:
                self.log_event("Cannot start visual range: all folders restricted or offline", severity="warning")
                return
            cur = min(self.explorer_folder_cursor, len(entries) - 1)
            if cur >= len(folders) or folders[cur].access != "ok":
                item_name = folders[cur].name if cur < len(folders) else "folder"
                access_lbl = folders[cur].access if cur < len(folders) else "denied"
                self.log_event(f"Access {access_lbl}: cannot mark {item_name}", severity="warning")
                return
        else:
            cur = max(0, min(self.explorer_right_cursor, len(entries) - 1))
        self.explorer_visual_pane = pane
        self.explorer_visual_anchor = cur
        if pane == "center":
            self.explorer_mark_anchor_center = cur
        else:
            self.explorer_mark_anchor_right = cur
        self._explorer_visual_preexisting = {norm_key(it.path) for it in self.marked.items()}
        self._explorer_visual_span_paths = set()
        self._explorer_apply_visual_span(pane)
        self.log_event("Visual range mode · ↑↓ sweep · V keep · Esc exit")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_select_all(self, pane: str) -> None:
        entries, root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        if pane == "center" and not self.explorer_drawer_active:
            folders = self.explorer_center_listing.folders
            entries = [e for e, f in zip(entries, folders) if f.access == "ok"]
            if not entries:
                self.log_event("No accessible folders to select", severity="warning")
                return
        self._explorer_clear_visual()
        marked_now, count = self.marked.toggle_all(entries, root_ref)
        verb = "Marked" if marked_now else "Unmarked"
        self.log_event(f"{verb} all {count} item(s) · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_click_select(self, pane: str, idx: int, *, ctrl: bool = False, shift: bool = False) -> None:
        entries, root_ref = self._explorer_entries_for_pane(pane)
        if not entries:
            return
        if idx < 0 or idx >= len(entries):
            return
        is_center = pane == "center" and not self.explorer_drawer_active
        if is_center and not self._explorer_center_is_accessible(idx):
            return
        self._explorer_clear_visual()
        if self.is_running:
            widget = (
                self.query_one("#explorer-center", MillerCurrentPane)
                if pane == "center"
                else self.query_one("#explorer-right", ExplorerFilesFinderPane)
            )
            widget.focus()
        if shift:
            if is_center:
                raw_anchor = (
                    self.explorer_mark_anchor_center
                    if (self.explorer_mark_anchor_center is not None and self.explorer_mark_anchor_center >= 0)
                    else self.explorer_folder_cursor
                )
                anchor = raw_anchor if raw_anchor >= 0 else idx
                lo, hi = min(anchor, idx), max(anchor, idx)
                folders = self.explorer_center_listing.folders
                batch = [
                    entries[i]
                    for i in range(lo, hi + 1)
                    if i < len(folders) and folders[i].access == "ok"
                ]
                if batch:
                    self.marked.mark_many(batch, root_ref)
                self.explorer_folder_cursor = idx
                self._explorer_sync_right_listing()
            else:
                raw_anchor = (
                    self.explorer_mark_anchor_right
                    if (self.explorer_mark_anchor_right is not None and self.explorer_mark_anchor_right >= 0)
                    else self.explorer_right_cursor
                )
                anchor = raw_anchor if raw_anchor >= 0 else idx
                lo, hi = min(anchor, idx), max(anchor, idx)
                batch = entries[lo : hi + 1]
                self.marked.mark_many(batch, root_ref)
                if self.explorer_content_active and idx != self.explorer_right_cursor:
                    self.content_match_cursor = 0
                self.explorer_right_cursor = idx
            self.log_event(f"Range marked {len(batch)} item(s) · {self.marked.count} in queue")
            if self.is_running:
                self.refresh_surfaces()
            return
        if pane == "center":
            self.explorer_folder_cursor = idx
            self.explorer_mark_anchor_center = idx
            self._explorer_sync_right_listing()
        else:
            if self.explorer_content_active and idx != self.explorer_right_cursor:
                self.content_match_cursor = 0
            self.explorer_right_cursor = idx
            self.explorer_mark_anchor_right = idx
        if ctrl:
            now_marked = self.marked.toggle(entries[idx], root_ref)
            verb = "Marked" if now_marked else "Unmarked"
            self.log_event(f"{verb} {entries[idx].name} · {self.marked.count} in queue")
        if self.is_running:
            self.refresh_surfaces()

    def explorer_open_in_workbench(self) -> None:
        target_dir = ""
        select_file = ""
        if self.explorer_content_active:
            chit = self._explorer_highlighted_content_hit()
            if chit is not None:
                target_dir = chit.folder_path
                select_file = chit.path
            self._clear_explorer_content(refresh=False, clear_input=False)
        elif self.explorer_finder_active:
            hit = self._explorer_highlighted_hit()
            if hit is not None:
                target_dir = hit.folder_path
                if not hit.is_dir:
                    select_file = hit.path
        else:
            try:
                right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
                insp_focused = self.query_one("#inspector", DossierInspector).has_focus
            except Exception:
                right_focused = False
                insp_focused = False
            if right_focused or (insp_focused and self._explorer_last_focus_pane == "right"):
                fl = self._explorer_highlighted_file()
                if fl is not None:
                    target_dir = self.explorer_right_listing.path or self.explorer_dir
                    select_file = fl.path  # type: ignore[attr-defined]
            if not target_dir:
                sub = self._explorer_highlighted_folder()
                if sub is not None:
                    if sub.access != "ok":
                        self.log_event(f"Access {sub.access}: {sub.name}", severity="warning")
                        return
                    target_dir = sub.path
                else:
                    if self.explorer_center_listing.folders and self.explorer_folder_cursor < 0:
                        self.log_event("Cannot open restricted or offline folder in Workbench", severity="warning")
                        return
                    target_dir = self.explorer_dir

        if target_dir:
            cached_state = self.health_cache.get(target_dir)
            if cached_state is not None and cached_state != "ok":
                self.log_event(f"Access {cached_state}: {Path(target_dir).name or target_dir}", severity="warning")
                return
        if not target_dir or not safe_is_dir(target_dir):
            self.log_event("No valid folder selected to open", severity="warning")
            return
        self._cancel_explorer_find()
        self._cancel_explorer_nav_workers()
        self._cancel_explorer_preview()
        self.explorer_places_rail = False
        self._pending_workbench_select_path = select_file
        self.view_mode = "workbench"
        self.load_folder(target_dir)
        if self.is_running:
            self.query_one("#tree", FolioTree).focus()

    def _cancel_explorer_find(self) -> None:
        if self._explorer_find_cancel is not None:
            self._explorer_find_cancel.set()
            self._explorer_find_cancel = None
        self.explorer_find_generation += 1
        self.explorer_find_running = False
        if hasattr(self, "event_log"):
            self.event_log.clear_live_telemetry(label="FIND")

    def _clear_explorer_finder(self, *, refresh: bool = True, clear_input: bool = True) -> None:
        self._cancel_explorer_find()
        self._explorer_clear_visual()
        self.explorer_mark_anchor_right = None
        self.explorer_finder_active = False
        self.explorer_find_query = ""
        self.explorer_find_hits = ()
        self.explorer_find_dirs = 0
        self.explorer_find_truncated = False
        self.explorer_find_stop_reason = ""
        self.explorer_find_skipped_mounts = 0
        self.explorer_find_last_seq = 0
        self.explorer_right_cursor = 0
        if clear_input:
            try:
                inp = self.query_one("#filter-input", Input)
                with inp.prevent(Input.Changed):
                    inp.value = ""
            except Exception:
                pass
        if refresh:
            self.refresh_surfaces()

    def _cancel_explorer_content(self) -> None:
        if self._explorer_content_cancel is not None:
            self._explorer_content_cancel.set()
            self._explorer_content_cancel = None
        self.explorer_content_generation += 1
        self.explorer_content_running = False
        if hasattr(self, "event_log"):
            self.event_log.clear_live_telemetry(label="CONTENT")

    def _clear_explorer_content(self, *, refresh: bool = True, clear_input: bool = True) -> None:
        self._cancel_explorer_content()
        self._explorer_clear_visual()
        self.explorer_mark_anchor_right = None
        self.explorer_content_active = False
        self.explorer_content_query = ""
        self.explorer_content_hits = ()
        self.explorer_content_dirs = 0
        self.explorer_content_searched = 0
        self.explorer_content_scanned_pdfs = 0
        self.explorer_content_engine = ""
        self.explorer_content_stop_reason = ""
        self.explorer_content_last_seq = 0
        self.explorer_right_cursor = 0
        self.content_match_cursor = 0
        self._explorer_dossier_sig = None
        if clear_input:
            try:
                inp = self.query_one("#filter-input", Input)
                with inp.prevent(Input.Changed):
                    inp.value = ""
            except Exception:
                pass
        if refresh:
            self.refresh_surfaces()

    def _start_explorer_content_search(self, raw_query: str) -> None:
        needle = raw_query.strip()
        if not needle:
            self._clear_explorer_content(refresh=True)
            self.query_one("#explorer-center", MillerCurrentPane).focus()
            return
        parsed = parse_search_query(needle, mode="content", regex_flag=self.search_regex_mode)
        if parsed.is_regex and parsed.regex_error:
            self._cancel_explorer_content()
            self.explorer_content_query = needle
            self.explorer_content_hits = ()
            self.explorer_content_stop_reason = "invalid_regex"
            self.log_event(f"Invalid regex: {parsed.regex_error}", severity="warning")
            self.refresh_surfaces()
            return
        if not parsed.pattern:
            self.log_event("Enter a text or regex pattern to search inside files", severity="warning")
            self.refresh_surfaces()
            return
        root_dir = (
            self.explorer_content_root
            if (self.explorer_content_active and self.explorer_content_root)
            else (self.explorer_find_root if (self.explorer_finder_active and self.explorer_find_root) else self.explorer_dir)
        )
        if not root_dir or not safe_is_dir(root_dir):
            self.log_event("Select a valid root folder before running content search", severity="warning")
            return
        if self.explorer_finder_active:
            self._clear_explorer_finder(refresh=False, clear_input=False)
        self._cancel_explorer_content()
        self._explorer_clear_visual()
        self.explorer_mark_anchor_right = None
        gen = self.explorer_content_generation
        cancel_ev = threading.Event()
        self._explorer_content_cancel = cancel_ev
        self.explorer_content_root = root_dir
        if self.explorer_dir and norm_key(root_dir) == norm_key(self.explorer_dir):
            self.explorer_find_root_folders = self.explorer_center_listing.folders
        else:
            self.explorer_find_root_folders = list_directory_split(
                root_dir,
                show_hidden=self.explorer_show_hidden,
                health_cache=self.health_cache,
            ).folders
        self.explorer_content_query = needle
        self.explorer_places_rail = False
        self.explorer_content_active = True
        self.explorer_content_running = True
        self.explorer_content_hits = ()
        self.explorer_content_dirs = 0
        self.explorer_content_searched = 0
        self.explorer_content_scanned_pdfs = 0
        self.explorer_content_engine = ""
        self.explorer_content_stop_reason = ""
        self.explorer_content_last_seq = 0
        self.explorer_right_cursor = 0
        self.content_match_cursor = 0
        self._explorer_last_focus_pane = "right"
        self._explorer_dossier_sig = None
        self.refresh_surfaces()

        mode_lbl = "deep" if self.explorer_find_deep else "fast"
        self.log_event(f"Content search '{_single_line(needle)}' under {_single_line(root_dir)} ({mode_lbl})…")
        if hasattr(self, "event_log"):
            self.event_log.set_live_telemetry("CONTENT", 0, f"'{_single_line(needle)}' · {mode_lbl}", sample=0.0)
        show_hid = self.explorer_show_hidden
        max_depth = DEEP_MAX_DEPTH if self.explorer_find_deep else DEFAULT_MAX_DEPTH
        max_dirs = DEEP_MAX_DIRS if self.explorer_find_deep else DEFAULT_MAX_DIRS
        max_seconds = DEEP_MAX_SECONDS if self.explorer_find_deep else DEFAULT_MAX_SECONDS
        health_snap = MappingProxyType(self._build_health_snapshot())
        self.run_worker(
            lambda: search_directory_content(
                root_dir,
                parsed,
                gen,
                cancel_event=cancel_ev,
                on_event=lambda ev: self.post_message(ExplorerContentEventMessage(ev)),
                max_dirs=max_dirs,
                max_seconds=max_seconds,
                max_depth=max_depth,
                show_hidden=show_hid,
                stay_on_filesystem=True,
                health_cache=health_snap,
            ),
            name=f"explorer-content-{gen}",
            group="folio-explorer-content",
            thread=True,
            exclusive=False,
        )

    def on_explorer_content_event_message(self, message: ExplorerContentEventMessage) -> None:
        ev = message.event
        if ev.generation != self.explorer_content_generation or not self.explorer_content_active:
            return
        if ev.seq and ev.seq <= self.explorer_content_last_seq:
            return
        self.explorer_content_last_seq = ev.seq
        if isinstance(ev, SearchProgress):
            self.explorer_content_hits = ev.hits
            self.explorer_content_dirs = ev.dirs_scanned
            self.explorer_content_searched = ev.searched_files
            self.explorer_content_engine = ev.engine
            self._refresh_search_chrome(self.size.width or 120)
            self.query_one("#explorer-right", ExplorerFilesFinderPane).refresh()
            if hasattr(self, "event_log"):
                self.event_log.set_live_telemetry(
                    "CONTENT",
                    ev.searched_files,
                    f"{len(ev.hits)} hits · {ev.dirs_scanned} dirs · {ev.engine.upper()}",
                )
            if self.is_big_screen and self.explorer_content_hits and not self._is_pane_b_active():
                self._refresh_explorer_dossier()
            return
        if isinstance(ev, SearchFinished):
            self.explorer_content_running = False
            if hasattr(self, "event_log"):
                self.event_log.clear_live_telemetry(label="CONTENT")
            if ev.cancelled:
                self.refresh_surfaces()
                return
            self.explorer_content_hits = ev.hits
            self.explorer_content_dirs = ev.dirs_scanned
            self.explorer_content_searched = ev.searched_files
            self.explorer_content_scanned_pdfs = ev.scanned_pdfs
            self.explorer_content_engine = ev.engine
            self.explorer_content_stop_reason = ev.stop_reason
            self.explorer_right_cursor = max(0, min(self.explorer_right_cursor, max(0, len(ev.hits) - 1)))
            self.content_match_cursor = 0
            self._explorer_dossier_sig = None
            self.refresh_surfaces()
            total_hits = sum(h.count for h in ev.hits)
            notes: list[str] = [f"engine {ev.engine.upper()}"]
            if ev.scanned_pdfs:
                notes.append(f"{ev.scanned_pdfs} scanned PDF(s) skipped")
            if ev.stop_reason:
                notes.append(ev.stop_reason.replace("_", " "))
            if ev.denied:
                notes.append(f"{ev.denied} denied")
            if ev.stop_reason in {"dir_cap", "time_cap", "depth_cap"} and not self.explorer_find_deep:
                notes.append("Alt+D deep")
            self.log_event(
                f"Content '{_single_line(ev.query)}' · {total_hits} hit(s) in {len(ev.hits)} file(s) · {' · '.join(notes)}",
                severity="warning" if ev.stop_reason else "information",
            )

    def _start_explorer_find(self, query: str) -> None:
        needle = query.strip()
        if not needle:
            self._clear_explorer_finder(refresh=True)
            self.query_one("#explorer-center", MillerCurrentPane).focus()
            return
        parsed = parse_search_query(needle, mode="name", regex_flag=self.search_regex_mode)
        if parsed.is_regex and parsed.regex_error:
            self._cancel_explorer_find()
            self.explorer_find_query = needle
            self.explorer_find_hits = ()
            self.explorer_find_stop_reason = "invalid_regex"
            self.log_event(f"Invalid regex: {parsed.regex_error}", severity="warning")
            self.refresh_surfaces()
            return
        root_dir = self.explorer_find_root if (self.explorer_finder_active and self.explorer_find_root) else self.explorer_dir
        if not root_dir or not safe_is_dir(root_dir):
            self.log_event("Select a valid root folder before running Finder", severity="warning")
            return
        if self.explorer_content_active:
            self._clear_explorer_content(refresh=False, clear_input=False)
        self._cancel_explorer_find()
        self._explorer_clear_visual()
        self.explorer_mark_anchor_right = None
        gen = self.explorer_find_generation
        cancel_ev = threading.Event()
        self._explorer_find_cancel = cancel_ev
        self.explorer_find_root = root_dir
        if self.explorer_dir and norm_key(root_dir) == norm_key(self.explorer_dir):
            self.explorer_find_root_folders = self.explorer_center_listing.folders
        else:
            self.explorer_find_root_folders = list_directory_split(
                root_dir,
                show_hidden=self.explorer_show_hidden,
                health_cache=self.health_cache,
            ).folders
        self.explorer_find_query = needle
        self.explorer_places_rail = False
        self.explorer_finder_active = True
        self.explorer_find_running = True
        self.explorer_find_hits = ()
        self.explorer_find_dirs = 0
        self.explorer_find_truncated = False
        self.explorer_find_stop_reason = ""
        self.explorer_find_skipped_mounts = 0
        self.explorer_find_last_seq = 0
        self.explorer_right_cursor = 0
        self.refresh_surfaces()
        mode_lbl = "deep" if self.explorer_find_deep else "fast"
        self.log_event(f"Finding '{_single_line(needle)}' under {_single_line(root_dir)} ({self.explorer_find_scope} · {mode_lbl})…")
        if hasattr(self, "event_log"):
            self.event_log.set_live_telemetry("FIND", 0, f"'{_single_line(needle)}' · {mode_lbl}", sample=0.0)
        scope = self.explorer_find_scope
        show_hid = self.explorer_show_hidden
        max_depth = DEEP_MAX_DEPTH if self.explorer_find_deep else DEFAULT_MAX_DEPTH
        max_dirs = DEEP_MAX_DIRS if self.explorer_find_deep else DEFAULT_MAX_DIRS
        max_seconds = DEEP_MAX_SECONDS if self.explorer_find_deep else DEFAULT_MAX_SECONDS
        self.run_worker(
            lambda: find_under_root(
                root_dir,
                parsed.pattern,
                gen,
                scope=scope,
                show_hidden=show_hid,
                max_depth=max_depth,
                max_dirs=max_dirs,
                max_seconds=max_seconds,
                stay_on_filesystem=True,
                cancel_event=cancel_ev,
                on_update=lambda ev: self.post_message(ExplorerFindMessage(ev)),
                extensions=parsed.extensions,
                regex=parsed.is_regex,
                compiled_regex=parsed.compiled,
                regex_error=parsed.regex_error,
            ),
            name=f"explorer-find-{gen}",
            group="folio-explorer-find",
            thread=True,
            exclusive=False,
        )

    def on_explorer_find_message(self, message: ExplorerFindMessage) -> None:
        ev = message.event
        if ev.generation != self.explorer_find_generation or not self.explorer_finder_active:
            return
        if ev.seq and ev.seq < self.explorer_find_last_seq:
            return
        self.explorer_find_last_seq = ev.seq
        if isinstance(ev, FindUpdate):
            self.explorer_find_hits = sort_find_hits(ev.hits, self.explorer_find_sort) if self.explorer_find_sort != "rank" else ev.hits
            self.explorer_find_dirs = ev.dirs_scanned
            self.explorer_find_truncated = ev.truncated
            self.explorer_find_skipped_mounts = ev.skipped_mounts
            # Targeted lightweight refresh during live streaming (avoid full-workspace thrash).
            self._update_explorer_filter_badge(self.size.width < 96)
            self.query_one("#explorer-right", ExplorerFilesFinderPane).refresh()
            if hasattr(self, "event_log"):
                self.event_log.set_live_telemetry(
                    "FIND",
                    ev.dirs_scanned,
                    f"{len(ev.hits)} hits · {ev.dirs_scanned} dirs",
                )
            if self.is_big_screen and self.explorer_find_hits:
                self._refresh_explorer_dossier()
            return
        if isinstance(ev, FindFinished):
            self.explorer_find_running = False
            if hasattr(self, "event_log"):
                self.event_log.clear_live_telemetry(label="FIND")
            if ev.cancelled:
                self.refresh_surfaces()
                return
            self.explorer_find_hits = sort_find_hits(ev.hits, self.explorer_find_sort) if self.explorer_find_sort != "rank" else ev.hits
            self.explorer_find_dirs = ev.dirs_scanned
            self.explorer_find_truncated = ev.truncated
            self.explorer_find_stop_reason = ev.stop_reason
            self.explorer_find_skipped_mounts = ev.skipped_mounts
            self.explorer_right_cursor = max(0, min(self.explorer_right_cursor, max(0, len(ev.hits) - 1)))
            self.refresh_surfaces()
            notes: list[str] = []
            if ev.stop_reason:
                notes.append(ev.stop_reason.replace("_", " "))
            if ev.skipped_mounts:
                noun = "mount" if ev.skipped_mounts == 1 else "mounts"
                notes.append(f"{ev.skipped_mounts} {noun} skipped")
            if ev.skipped_errors:
                notes.append(f"{ev.skipped_errors} denied")
            if ev.stop_reason in {"dir_cap", "time_cap", "depth_cap"} and not self.explorer_find_deep:
                notes.append("Alt+D deep")
            tail = f" · {' · '.join(notes)}" if notes else ""
            self.log_event(
                f"Find '{ev.query}' · {len(ev.hits)} hit(s) across {ev.dirs_scanned} dirs{tail}",
                severity="warning" if ev.stop_reason else "information",
            )

    def action_toggle_explorer(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        inp = self.query_one("#filter-input", Input)
        if self.view_mode == "workbench":
            self._save_expanded_state()
            try:
                self.query_one("#tree", FolioTree).clear_visual_mode()
            except Exception:
                pass
            self._pane_b_clear_visual()
            self.dual_active_pane = "A"
            if not self.explorer_dir:
                seed = self.root.path if self.root is not None else _safe_cwd()
                if seed:
                    self._seed_explorer_from_path(seed, prefer_parent=True)
            elif self.root is not None and norm_key(self.root.path) != norm_key(self.explorer_dir):
                self._seed_explorer_from_path(self.root.path, prefer_parent=True)
            self.view_mode = "explorer"
            self._refresh_clipboard_jump_path()
            self._sync_places_cursor(self.explorer_places_rail_items())
            with inp.prevent(Input.Changed):
                if self.explorer_content_active:
                    inp.value = self.explorer_content_query
                elif self.explorer_finder_active:
                    inp.value = self.explorer_find_query
                else:
                    inp.value = self.explorer_content_query if self.search_input_mode == "content" else self.explorer_find_query
            self.refresh_surfaces()
            target = "#explorer-right" if self.explorer_drawer_active else "#explorer-center"
            self.query_one(target).focus()
            self.log_event(f"Explorer mode · Miller crawler at {self.explorer_dir}")
        else:
            self._cancel_explorer_find()
            self._clear_explorer_content(refresh=False, clear_input=False)
            self._cancel_explorer_nav_workers()
            self._cancel_explorer_preview()
            self._explorer_clear_visual()
            self._pane_b_clear_visual()
            self.explorer_places_rail = False
            self.dual_active_pane = "A"
            self.view_mode = "workbench"
            with inp.prevent(Input.Changed):
                inp.value = self.content_query if self.search_input_mode == "content" else self.filter_query
            inp.placeholder = "/ filter files & folders · Esc clears"
            if self.root is None and self.explorer_dir and safe_is_dir(self.explorer_dir):
                self.load_folder(self.explorer_dir)
            else:
                self.refresh_surfaces()
            self._dispatch_pin_health_refresh()
            self.query_one("#tree", FolioTree).focus()

    def action_explorer_cycle_anchor(self) -> None:
        if self.view_mode != "explorer" or isinstance(self.focused, Input):
            return
        self.explorer_anchors = list_system_anchors()
        if not self.explorer_anchors:
            return
        active = self.explorer_active_anchor_path()
        idx = next((i for i, a in enumerate(self.explorer_anchors) if active and norm_key(a.path) == norm_key(active)), -1)
        nxt = self.explorer_anchors[(idx + 1) % len(self.explorer_anchors)]
        self.explorer_jump_to_dir(nxt.path)

    def action_explorer_toggle_find_scope(self) -> None:
        if self.view_mode != "explorer":
            return
        self.explorer_find_scope = "folders" if self.explorer_find_scope == "all" else "all"
        lbl = "FOLDERS ONLY" if self.explorer_find_scope == "folders" else "FOLDERS+FILES"
        self.log_event(f"Finder scope: {lbl}")
        if self.explorer_finder_active and self.explorer_find_query:
            self._start_explorer_find(self.explorer_find_query)
        else:
            self.refresh_surfaces()

    def action_explorer_toggle_deep(self) -> None:
        if self.view_mode != "explorer":
            return
        self.explorer_find_deep = not self.explorer_find_deep
        lbl = f"DEEP (depth {DEEP_MAX_DEPTH} · {DEEP_MAX_DIRS:,} dirs)" if self.explorer_find_deep else f"FAST (depth {DEFAULT_MAX_DEPTH} · {DEFAULT_MAX_DIRS:,} dirs)"
        self.log_event(f"Finder budget: {lbl}")
        if self.explorer_content_active and self.explorer_content_query:
            self._start_explorer_content_search(self.explorer_content_query)
        elif self.explorer_finder_active and self.explorer_find_query:
            self._start_explorer_find(self.explorer_find_query)
        else:
            self.refresh_surfaces()

    def action_explorer_toggle_hidden(self) -> None:
        if self.view_mode != "explorer":
            return
        self.explorer_show_hidden = not self.explorer_show_hidden
        self._explorer_folder_cache.clear()
        self._explorer_dossier_sig = None
        state = "SHOWN" if self.explorer_show_hidden else "HIDDEN"
        self.log_event(f"Hidden & ignored folders: {state}")
        if self.explorer_dir:
            cur_sub = self._explorer_highlighted_folder()
            self._explorer_load_dir(self.explorer_dir, select_child=cur_sub.path if cur_sub else "", refresh=False)
        if self.explorer_content_active and self.explorer_content_query:
            self._start_explorer_content_search(self.explorer_content_query)
        elif self.explorer_finder_active and self.explorer_find_query:
            self._start_explorer_find(self.explorer_find_query)
        else:
            self.refresh_surfaces()

    def action_explorer_reveal_hit(self) -> None:
        if self.view_mode != "explorer" or not self.explorer_drawer_active:
            return
        if self.explorer_content_active:
            chit = self._explorer_highlighted_content_hit()
            if chit is None:
                return
            folder = chit.folder_path
            self._clear_explorer_content(refresh=False)
        else:
            hit = self._explorer_highlighted_hit()
            if hit is None:
                return
            folder = hit.folder_path
            self._clear_explorer_finder(refresh=False)
        pdir = parent_directory(folder)
        if pdir is not None:
            self._explorer_load_dir(pdir, select_child=folder, refresh=True)
        else:
            self._explorer_load_dir(folder, select_child="", refresh=True)
        self.query_one("#explorer-center", MillerCurrentPane).focus()
        self.log_event(f"Revealed {Path(folder).name or folder} in Miller crawler")

    def _preview_profile(self) -> tuple[bool, int]:
        zoomed_insp = self.zoomed_pane == "inspector"
        tall = self.is_big_screen or zoomed_insp
        if not tall:
            return False, 8
        try:
            insp_w = self.query_one("#inspector", DossierInspector).size.width
        except Exception:
            insp_w = 0
        if zoomed_insp:
            insp_w = max(insp_w, max(40, (self.size.width or 120) - 2))
        elif insp_w <= 0:
            insp_w = int((self.size.width or 145) * 0.40)
        return True, (16 if insp_w >= 76 else 8)

    def _preview_for_path(
        self,
        path: str,
        modified: float | None,
        size: int | None,
        *,
        is_link: bool = False,
    ) -> FilePreview:
        tall, hex_w = self._preview_profile()
        cache_key = (path, modified, size, tall, hex_w)
        cached = self._preview_cache.get(cache_key)
        if cached is not None:
            return cached
        if tall:
            preview = read_file_preview(
                path,
                is_link=is_link,
                max_head_lines=BIG_MAX_HEAD_LINES,
                max_tail_lines=BIG_MAX_TAIL_LINES,
                hex_bytes=BIG_HEX_BYTES,
                hex_width=hex_w,
                max_strings=BIG_MAX_STRINGS,
                max_zip_lines=BIG_MAX_ZIP_LINES,
                max_line_len=BIG_MAX_LINE_LEN,
            )
        else:
            preview = read_file_preview(path, is_link=is_link)
        if preview.kind != "cloud":
            if len(self._preview_cache) > 64:
                self._preview_cache.clear()
            self._preview_cache[cache_key] = preview
        return preview

    def _preview_for(self, entry: Entry | None) -> FilePreview | None:
        if entry is None or entry.kind != "file":
            return None
        if (
            self.view_mode == "workbench"
            and self.content_search_active
            and not self._is_pane_b_active()
        ):
            ek = norm_key(entry.path)
            if ek != self._last_match_preview_key:
                self._last_match_preview_key = ek
                self.content_match_cursor = 0
            fmatch = self.content_matches.get(ek)
            if fmatch is not None and fmatch.excerpts:
                idx = self.content_match_cursor % len(fmatch.excerpts)
                ex = fmatch.excerpts[idx]
                if ex.line_no > 0:
                    # Bypass _preview_cache so normal HEAD previews are never poisoned (F-5)
                    return build_match_centered_preview(
                        entry.path,
                        line_no=ex.line_no,
                        col_start=ex.col_start,
                        col_end=ex.col_end,
                        match_index=idx,
                        total_matches=len(fmatch.excerpts),
                        query_label=self.content_query,
                    )
        return self._preview_for_path(entry.path, entry.modified, entry.size, is_link=entry.is_link)

    def _cancel_explorer_preview(self) -> None:
        if self._explorer_preview_timer is not None:
            self._explorer_preview_timer.stop()
            self._explorer_preview_timer = None
        self._explorer_preview_in_flight = False
        self._explorer_preview_inflight_target = None
        self._explorer_preview_gen += 1
        self._explorer_dossier_sig = None

    def _pinned_group_for_path(self, path: str) -> str:
        if not path:
            return ""
        want = norm_key(path)
        for bm in self.bookmarks.pins:
            if norm_key(bm.path) == want:
                return bm.group
        return ""

    def _resolve_explorer_dossier_target(
        self,
    ) -> tuple[str, str, bool, int | None, float | None, str, bool, str, DirListing | None, bool]:
        """Resolve (name, path, is_dir, size, modified, filetype, is_link, pinned_grp, existing_listing, is_finder)."""
        if self.explorer_content_active:
            chit = self._explorer_highlighted_content_hit()
            if chit is None:
                return ("", "", True, None, None, "Folder", False, "", None, True)
            ftype = Path(chit.name).suffix.lstrip(".").upper() or "File"
            grp = self._pinned_group_for_path(chit.folder_path)
            return (chit.name, chit.path, False, chit.size, None, ftype, False, grp, None, True)
        if self.explorer_finder_active:
            hit = self._explorer_highlighted_hit()
            if hit is None:
                return ("", "", True, None, None, "Folder", False, "", None, True)
            ftype = "Folder" if hit.is_dir else (Path(hit.name).suffix.lstrip(".").upper() or "File")
            grp = self._pinned_group_for_path(hit.folder_path)
            existing = self._explorer_folder_cache.get(norm_key(hit.path)) if hit.is_dir else None
            return (hit.name, hit.path, hit.is_dir, hit.size, None, ftype, False, grp, existing, True)

        try:
            right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
            insp_focused = self.query_one("#inspector", DossierInspector).has_focus
        except Exception:
            right_focused = False
            insp_focused = False

        use_file = right_focused or (insp_focused and self._explorer_last_focus_pane == "right")
        if use_file:
            fl = self._explorer_highlighted_file()
            if fl is not None:
                grp = self._pinned_group_for_path(self.explorer_right_listing.path or self.explorer_dir)
                return (
                    fl.name,  # type: ignore[attr-defined]
                    fl.path,  # type: ignore[attr-defined]
                    False,
                    fl.size,  # type: ignore[attr-defined]
                    fl.modified,  # type: ignore[attr-defined]
                    "LINK" if fl.is_link else fl.ext,  # type: ignore[attr-defined]
                    fl.is_link,  # type: ignore[attr-defined]
                    grp,
                    None,
                    False,
                )

        sub = self._explorer_highlighted_folder()
        if sub is not None and sub.access == "ok":
            grp = self._pinned_group_for_path(sub.path)
            listing = (
                self.explorer_right_listing
                if self.explorer_right_listing.path and norm_key(self.explorer_right_listing.path) == norm_key(sub.path)
                else self._explorer_folder_cache.get(norm_key(sub.path))
            )
            return (sub.name, sub.path, True, None, sub.modified, "Folder", sub.is_link, grp, listing, False)

        if self.explorer_dir:
            p = Path(self.explorer_dir)
            grp = self._pinned_group_for_path(self.explorer_dir)
            listing = (
                self.explorer_right_listing
                if self.explorer_right_listing.path and norm_key(self.explorer_right_listing.path) == norm_key(self.explorer_dir)
                else self.explorer_center_listing
            )
            return (p.name or self.explorer_dir, self.explorer_dir, True, None, None, "Folder", False, grp, listing, False)

        return ("", "", True, None, None, "Folder", False, "", None, False)

    def _spawn_explorer_preview_worker(
        self,
        gen: int,
        path: str,
        is_dir: bool,
        modified: float | None,
        size: int | None,
        is_link: bool,
    ) -> None:
        self._explorer_preview_timer = None
        if (
            gen != self._explorer_preview_gen
            or self.view_mode != "explorer"
            or not self.is_big_screen
            or self._is_pane_b_active()
        ):
            return

        if is_dir:
            show_hid = self.explorer_show_hidden
            fsort = self.explorer_folder_sort
            filesort = self.explorer_file_sort
            pkeys = self._explorer_pinned_keys()
            self._explorer_preview_in_flight = True
            self._explorer_preview_inflight_target = (path, modified, size, 0, self.palette_name, True)

            def _read_dir() -> None:
                listing: DirListing | None = None
                try:
                    listing = list_directory_split(
                        path,
                        show_hidden=show_hid,
                        folder_sort=fsort,
                        file_sort=filesort,
                        pinned_keys=pkeys,
                        health_cache=self.health_cache,
                    )
                finally:
                    self.post_message(ExplorerPreviewMessage(gen, path, None, listing))

            self.run_worker(_read_dir, name=f"explorer-pv-{gen}", group="folio-explorer-preview", thread=True, exclusive=False)
            return

        tall, hex_w = self._preview_profile()
        pal_name = self.palette_name
        pal_snapshot = dict(self.pal)
        dossier_w = self._dossier_plugin_width()
        registry = self.plugin_registry
        self._explorer_preview_in_flight = True
        self._explorer_preview_inflight_target = (path, modified, size, dossier_w, pal_name, False)

        def _read_file() -> None:
            plugin_dossier: DossierPluginResult | None = None
            plugin_match: LoadedPlugin | None = None
            plugin_diags: list[PluginDiagnostic] = []
            plugin_cache_key: tuple[str, str, float | None, int | None, int, str] | None = None
            pv: FilePreview | None = None
            try:
                if (not registry.disabled) and registry.plugins:
                    if _probe_local_regular_file(path, is_dir=False, is_link=is_link) == "ok":
                        loaded, match_diags = registry.match_for_path(path)
                        if match_diags:
                            plugin_diags.extend(match_diags)
                        if loaded is not None:
                            plugin_match = loaded
                            clamped_w = max(MIN_DOSSIER_WIDTH, dossier_w)
                            plugin_cache_key = (
                                loaded.id,
                                path,
                                modified,
                                size,
                                clamped_w,
                                pal_name,
                            )
                            plugin_dossier = safe_render_dossier(
                                loaded,
                                path,
                                clamped_w,
                                pal_snapshot,
                            )

                if plugin_dossier is None or plugin_dossier.renderable is None:
                    if tall:
                        pv = read_file_preview(
                            path,
                            is_link=is_link,
                            max_head_lines=BIG_MAX_HEAD_LINES,
                            max_tail_lines=BIG_MAX_TAIL_LINES,
                            hex_bytes=BIG_HEX_BYTES,
                            hex_width=hex_w,
                            max_strings=BIG_MAX_STRINGS,
                            max_zip_lines=BIG_MAX_ZIP_LINES,
                            max_line_len=BIG_MAX_LINE_LEN,
                        )
                    else:
                        pv = read_file_preview(path, is_link=is_link)
                    if pv.kind != "cloud":
                        if len(self._preview_cache) > 64:
                            self._preview_cache.clear()
                        self._preview_cache[(path, modified, size, tall, hex_w)] = pv
            finally:
                self.post_message(
                    ExplorerPreviewMessage(
                        gen,
                        path,
                        pv,
                        None,
                        plugin_dossier=plugin_dossier,
                        plugin_match=plugin_match,
                        plugin_diagnostics=tuple(plugin_diags),
                        plugin_cache_key=plugin_cache_key,
                    )
                )

        self.run_worker(_read_file, name=f"explorer-pv-{gen}", group="folio-explorer-preview", thread=True, exclusive=False)

    def _refresh_explorer_dossier(self, *, force: bool = False) -> None:
        if self.view_mode != "explorer" or not self.is_big_screen or self._is_pane_b_active():
            return
        insp = self.query_one("#inspector", DossierInspector)
        name, path, is_dir, size, modified, filetype, is_link, grp, existing_listing, is_finder = (
            self._resolve_explorer_dossier_target()
        )
        tall, hex_w = self._preview_profile()
        dossier_w = self._dossier_plugin_width()
        active_content_hit = self._explorer_highlighted_content_hit() if self.explorer_content_active else None
        active_line_no = 0
        active_ex_idx = 0
        if active_content_hit is not None and active_content_hit.excerpts:
            active_ex_idx = self.content_match_cursor % len(active_content_hit.excerpts)
            active_line_no = active_content_hit.excerpts[active_ex_idx].line_no
        sig: tuple[object, ...] = (
            path,
            grp,
            is_dir,
            is_finder,
            hex_w,
            self.explorer_content_active,
            active_line_no,
            active_ex_idx,
            self.palette_name,
            dossier_w,
            self._clipboard_generation,
        )

        if not path:
            self._cancel_explorer_preview()
            insp.update_explorer_view(
                name="",
                path="",
                is_dir=True,
                size=None,
                modified=None,
                filetype="Folder",
                is_finder=is_finder,
            )
            return

        if self.explorer_content_active and active_content_hit is not None and not is_dir:
            if not force and sig == self._explorer_dossier_sig:
                return
            if self._explorer_preview_timer is not None:
                self._explorer_preview_timer.stop()
                self._explorer_preview_timer = None
            self._explorer_preview_in_flight = False
            self._explorer_preview_inflight_target = None
            self._explorer_preview_gen += 1
            self._explorer_dossier_sig = sig
            ex = active_content_hit.excerpts[active_ex_idx] if active_content_hit.excerpts else None
            # Bypass _preview_cache so normal HEAD previews stay unpoisoned (F-5)
            pv = build_match_centered_preview(
                path,
                line_no=ex.line_no if ex is not None else 0,
                col_start=ex.col_start if ex is not None else -1,
                col_end=ex.col_end if ex is not None else -1,
                match_index=active_ex_idx,
                total_matches=max(1, len(active_content_hit.excerpts)),
                query_label=self.explorer_content_query,
            )
            insp.update_explorer_view(
                name=name,
                path=path,
                is_dir=False,
                size=size,
                modified=modified,
                filetype=filetype,
                pinned_group=grp,
                preview=pv,
                pending=False,
                is_finder=True,
                pane_badge=f"MATCH DOSSIER · {active_content_hit.count} HIT(S)",
            )
            return

        if is_dir:
            if existing_listing is not None:
                if self._explorer_preview_timer is not None:
                    self._explorer_preview_timer.stop()
                    self._explorer_preview_timer = None
                self._explorer_preview_in_flight = False
                self._explorer_preview_inflight_target = None
                self._explorer_preview_gen += 1
                self._explorer_dossier_sig = sig
                insp.update_explorer_view(
                    name=name,
                    path=path,
                    is_dir=True,
                    size=None,
                    modified=modified,
                    filetype="Folder",
                    pinned_group=grp,
                    listing=existing_listing,
                    is_finder=is_finder,
                )
                return
            if (
                not force
                and sig == self._explorer_dossier_sig
                and (self._explorer_preview_timer is not None or self._explorer_preview_in_flight)
            ):
                return
            if self._explorer_preview_timer is not None:
                self._explorer_preview_timer.stop()
            self._explorer_preview_in_flight = False
            self._explorer_preview_inflight_target = None
            self._explorer_preview_gen += 1
            gen = self._explorer_preview_gen
            self._explorer_dossier_sig = sig
            insp.update_explorer_view(
                name=name,
                path=path,
                is_dir=True,
                size=None,
                modified=modified,
                filetype="Folder",
                pinned_group=grp,
                listing=None,
                is_finder=is_finder,
            )
            self._explorer_preview_timer = self.set_timer(
                EXPLORER_PREVIEW_DEBOUNCE_S,
                lambda g=gen, p=path: self._spawn_explorer_preview_worker(g, p, True, None, None, False),
            )
            return

        plugins_active = (not self.plugin_registry.disabled) and bool(self.plugin_registry.plugins)
        plugin_matched: LoadedPlugin | None = None
        cached_plugin: DossierPluginResult | None = None
        if plugins_active and _probe_local_regular_file(path, is_dir=False, is_link=is_link) == "ok":
            plugin_matched, match_diags = self.plugin_registry.match_for_path(path)
            for diag in match_diags:
                self._log_plugin_diagnostic(diag, context_key=f"match:{path}", dedupe=True)
            if plugin_matched is not None:
                p_ckey = (
                    plugin_matched.id,
                    path,
                    modified,
                    size,
                    max(MIN_DOSSIER_WIDTH, dossier_w),
                    self.palette_name,
                )
                cached_plugin = self._plugin_cache_get(p_ckey)
                if cached_plugin is not None and cached_plugin.renderable is not None:
                    if self._explorer_preview_timer is not None:
                        self._explorer_preview_timer.stop()
                        self._explorer_preview_timer = None
                    self._explorer_preview_in_flight = False
                    self._explorer_preview_inflight_target = None
                    self._explorer_preview_gen += 1
                    self._explorer_dossier_sig = sig
                    insp.update_explorer_view(
                        name=name,
                        path=path,
                        is_dir=False,
                        size=size,
                        modified=modified,
                        filetype=filetype,
                        pinned_group=grp,
                        preview=None,
                        pending=False,
                        is_finder=is_finder,
                        plugin_dossier=cached_plugin,
                        plugin_match=plugin_matched,
                    )
                    return

        if plugin_matched is None or cached_plugin is not None:
            cached = self._preview_cache.get((path, modified, size, tall, hex_w))
            if cached is not None:
                if self._explorer_preview_timer is not None:
                    self._explorer_preview_timer.stop()
                    self._explorer_preview_timer = None
                self._explorer_preview_in_flight = False
                self._explorer_preview_inflight_target = None
                self._explorer_preview_gen += 1
                self._explorer_dossier_sig = sig
                insp.update_explorer_view(
                    name=name,
                    path=path,
                    is_dir=False,
                    size=size,
                    modified=modified,
                    filetype=filetype,
                    pinned_group=grp,
                    preview=cached,
                    pending=False,
                    is_finder=is_finder,
                    plugin_dossier=cached_plugin,
                    plugin_match=plugin_matched,
                )
                return

        inflight_target = (path, modified, size, dossier_w, self.palette_name, False)
        if not force and (
            (
                sig == self._explorer_dossier_sig
                and (self._explorer_preview_timer is not None or self._explorer_preview_in_flight)
            )
            or (
                self._explorer_preview_in_flight
                and self._explorer_preview_inflight_target == inflight_target
            )
        ):
            self._explorer_dossier_sig = sig
            return
        if self._explorer_preview_timer is not None:
            self._explorer_preview_timer.stop()
        self._explorer_preview_in_flight = False
        self._explorer_preview_inflight_target = None
        self._explorer_preview_gen += 1
        gen = self._explorer_preview_gen
        self._explorer_dossier_sig = sig
        insp.update_explorer_view(
            name=name,
            path=path,
            is_dir=False,
            size=size,
            modified=modified,
            filetype=filetype,
            pinned_group=grp,
            preview=None,
            pending=True,
            is_finder=is_finder,
            plugin_match=plugin_matched,
        )
        self._explorer_preview_timer = self.set_timer(
            EXPLORER_PREVIEW_DEBOUNCE_S,
            lambda g=gen, p=path, m=modified, s=size, lk=is_link: self._spawn_explorer_preview_worker(
                g, p, False, m, s, lk
            ),
        )

    def on_explorer_preview_message(self, message: ExplorerPreviewMessage) -> None:
        if message.generation != self._explorer_preview_gen:
            return
        self._explorer_preview_in_flight = False
        self._explorer_preview_inflight_target = None
        if self.view_mode != "explorer" or not self.is_big_screen or self._is_pane_b_active():
            return
        if self.explorer_content_active and self._explorer_highlighted_content_hit() is not None:
            return
        if message.listing is not None:
            if len(self._explorer_folder_cache) >= 32:
                self._explorer_folder_cache.clear()
            self._explorer_folder_cache[norm_key(message.path)] = message.listing
        ckey = message.plugin_cache_key
        plugin_dossier = message.plugin_dossier
        plugin_match = message.plugin_match
        if ckey is not None and plugin_dossier is not None:
            if len(ckey) >= 6 and ckey[5] != self.palette_name:
                return
            self._plugin_cache_put(ckey, plugin_dossier)
        for diag in message.plugin_diagnostics:
            self._log_plugin_diagnostic(diag, context_key=f"match:{message.path}", dedupe=True)
        if plugin_dossier is not None and plugin_dossier.error is not None:
            self._log_plugin_diagnostic(
                plugin_dossier.error,
                context_key=f"dossier:{message.path}",
                dedupe=True,
            )
        name, path, is_dir, size, modified, filetype, _is_link, grp, _existing, is_finder = (
            self._resolve_explorer_dossier_target()
        )
        if not path or norm_key(path) != norm_key(message.path):
            return
        self.query_one("#inspector", DossierInspector).update_explorer_view(
            name=name,
            path=path,
            is_dir=is_dir,
            size=size,
            modified=modified,
            filetype=filetype,
            pinned_group=grp,
            listing=message.listing,
            preview=message.preview,
            pending=False,
            is_finder=is_finder,
            plugin_dossier=plugin_dossier,
            plugin_match=plugin_match,
        )

    def on_selection_changed(self) -> None:
        cur = self.selected_entry()
        ek = norm_key(cur.path) if cur is not None else ""
        if ek != self._last_match_preview_key:
            self._last_match_preview_key = ek
            self.content_match_cursor = 0
        self.prioritize_selection()
        self.refresh_surfaces()

    def _active_raw_search_text(self) -> str:
        try:
            inp = self.query_one("#filter-input", Input)
            if inp.has_focus:
                return inp.value
        except Exception:
            pass
        if self.view_mode == "explorer":
            return self.explorer_content_query if self.search_input_mode == "content" else self.explorer_find_query
        return self.content_query if self.search_input_mode == "content" else self.filter_query

    def _refresh_search_chrome(self, total_w: int) -> None:
        """Update unified Search 2.0 mode pill, width-capped badge, and conditional regex cheat strip."""
        pal = self.pal
        narrow = total_w < 96
        raw_text = self._active_raw_search_text()
        parsed = parse_search_query(
            raw_text,
            mode="content" if self.search_input_mode == "content" else "name",
            regex_flag=self.search_regex_mode,
        )

        # 1. Mode pill (<= 9 cells so #filter-input never collapses at 80x24)
        pill = Text(no_wrap=True, overflow="crop")
        if self.search_input_mode == "content":
            lbl = " CONT " if narrow else " CONTENT "
            pill.append(lbl, style=f"bold {pal['ground']} on {pal['accent']}")
        else:
            lbl = " NAME "
            pill.append(lbl, style=f"bold {pal['ground']} on {pal['source']}")
        self.query_one("#search-mode-pill", Static).update(pill)

        # 2. Width-capped right badge showing ext:, .* REGEX, and live hit summary
        max_badge_w = max(14, min(32, total_w - 30)) if narrow else max(28, min(62, total_w - 42))
        badge = Text(no_wrap=True, overflow="crop")
        if parsed.extensions:
            ext_str = ",".join(e.lstrip(".") for e in parsed.extensions[:3])
            if len(parsed.extensions) > 3:
                ext_str += "+"
            badge.append(f"ext:{ext_str}", style=f"bold {pal['ground']} on {pal['source']}")
            badge.append(" ")
        if self.search_regex_mode or parsed.is_regex:
            r_bg = pal["alert"] if parsed.regex_error else pal["accent"]
            badge.append(" .* ", style=f"bold {pal['ground']} on {r_bg}")
            badge.append(" ")

        if self.view_mode == "explorer":
            if self.explorer_content_running:
                eng = f"[{self.explorer_content_engine.upper()}] " if self.explorer_content_engine else ""
                badge.append(
                    f"{eng}{len(self.explorer_content_hits)}f searching…",
                    style=f"bold {pal['warn']}",
                )
            elif self.explorer_content_active:
                total_hits = sum(h.count for h in self.explorer_content_hits)
                eng = f"[{self.explorer_content_engine.upper()}] " if self.explorer_content_engine else ""
                badge.append(
                    f"{eng}{total_hits}h/{len(self.explorer_content_hits)}f",
                    style=f"bold {pal['accent']}",
                )
            elif self.explorer_find_running:
                badge.append(
                    f"FIND: {len(self.explorer_find_hits)} hits · {self.explorer_find_dirs}d…",
                    style=f"bold {pal['warn']}",
                )
            elif self.explorer_finder_active:
                badge.append(
                    f"FIND: {len(self.explorer_find_hits)} hits · Alt+F",
                    style=f"bold {pal['accent']}",
                )
            elif self.search_input_mode == "content":
                badge.append("Enter runs · Alt+R .* · Alt+E ext:" if not narrow else "↵ · Alt+R .*", style=str(pal["source"]))
            else:
                root_lbl = _single_line(
                    Path(self.explorer_find_root or self.explorer_dir).name
                    or (self.explorer_find_root or self.explorer_dir or "root")
                )
                badge.append(
                    f"ROOT:{clip(root_lbl, 12).rstrip()} · ^F Content · Alt+R .*" if not narrow else "^F Cont · Alt+R .*",
                    style=str(pal["dim"]),
                )
        else:
            if self.content_search_running:
                badge.append("CONTENT: searching…", style=f"bold {pal['warn']}")
            elif self.content_search_active and self.content_query:
                total_hits = sum(m.count for m in self.content_matches.values())
                badge.append(f"{total_hits}h ({len(self.content_matches)}f)", style=f"bold {pal['accent']}")
            elif self.search_input_mode == "content":
                badge.append("Enter runs · Alt+R .* · Alt+E ext:" if not narrow else "↵ · Alt+R .*", style=f"bold {pal['source']}")
            elif self.filter_query.strip():
                try:
                    n_rows = len(self.query_one("#tree", FolioTree).rows)
                except Exception:
                    n_rows = 0
                badge.append(f"FILTER: {n_rows} hits", style=f"bold {pal['accent']}")
            else:
                badge.append("^F Content · Alt+R .* · Alt+E ext:" if not narrow else "^F Cont · Alt+R .*", style=str(pal["dim"]))

        badge.truncate(max_badge_w, overflow="crop")
        self.query_one("#filter-badge", Static).update(badge)

        # 3. Conditional single-row Regex Quick-Cheat strip (ZERO height when regex OFF)
        strip = self.query_one("#regex-cheat-strip", Static)
        show_strip = bool(self.search_regex_mode)
        strip.set_class(not show_strip, "hidden")
        if show_strip:
            cheat = Text(no_wrap=True, overflow="crop")
            hints = REGEX_CHEAT_COMPACT if narrow else REGEX_CHEAT_FULL
            cheat.append("REGEX ", style=f"bold {pal['accent']}")
            if parsed.regex_error:
                err_clean = _single_line(parsed.regex_error)
                status_txt = f"INVALID: {err_clean}"
                hint_budget = max(0, total_w - 10 - len(status_txt) - 5)
                if hint_budget >= 16:
                    cheat.append(clip(hints, hint_budget).rstrip(), style=str(pal["dim"]))
                    cheat.append(" | ", style=str(pal["track"]))
                cheat.append(status_txt, style=f"bold {pal['alert']}")
            else:
                status_lbl = "VALID"
                hint_budget = max(8, total_w - 10 - len(status_lbl) - 5)
                cheat.append(clip(hints, hint_budget).rstrip(), style=str(pal["dim"]))
                cheat.append(" | ", style=str(pal["track"]))
                cheat.append(status_lbl, style=f"bold {pal['ready']}")
            cheat.truncate(max(12, total_w - 2), overflow="crop")
            strip.update(cheat)

    def _update_explorer_filter_badge(self, narrow_explorer: bool) -> None:
        self._refresh_search_chrome(80 if narrow_explorer else max(100, self.size.width or 120))

    def _render_top_bar(
        self,
        w: int,
        *,
        big: bool,
        cockpit_on: bool,
        narrow_explorer: bool,
    ) -> None:
        pal = self.pal
        top_bar = self.query_one("#top-bar", TopBar)
        live_tb_cw = (
            top_bar.content_size.width
            if (top_bar.outer_size.width == w and top_bar.content_size.width > 0)
            else (w - 2)
        )
        content_w = max(38, live_tb_cw)
        show_chips = w >= 96

        top = Text(no_wrap=True, overflow="crop")
        top.append("FOLIO ", style=f"bold {pal['accent']}")
        if self.view_mode == "explorer":
            top.append(" WORKBENCH ", style=f"{pal['dim']} on {pal['panel']}")
            top.append(" ")
            top.append(" f EXPLORER ", style=f"bold {pal['ground']} on {pal['accent']}")
        else:
            top.append(" WORKBENCH ", style=f"bold {pal['ground']} on {pal['accent']}")
            top.append(" ")
            top.append(" f EXPLORER ", style=f"{pal['dim']} on {pal['panel']}")
        if big:
            top.append(" ")
            top.append(" COCKPIT " if cockpit_on else " BIG ", style=f"bold {pal['ready']} on {pal['panel']}")
        elif w >= BIG_SCREEN_AUTO_WIDTH and self.layout_mode == "compact":
            top.append(" ")
            top.append(" COMPACT ", style=f"{pal['dim']} on {pal['panel']}")
        if self.dual_open:
            top.append(" ")
            top.append(" DUAL ", style=f"bold {pal['ground']} on {pal['ready']}")
        if self.zoomed_pane is not None:
            top.append(" ")
            top.append(" ZOOM ", style=f"bold {pal['ground']} on {pal['warn']}")

        clean_grp = _single_line(self.active_group)
        if self.view_mode == "explorer":
            if self._is_pane_b_active():
                cur_b = self._pane_b_selected_entry()
                raw_crumb = cur_b.path if cur_b is not None else (self.pane_b_dir or "No folder")
            else:
                sub = self._explorer_highlighted_folder()
                raw_crumb = sub.path if sub is not None else (self.explorer_dir or "No folder")
            right_full = (
                f"Grp: {clean_grp.upper()} · {self.marked.count} marked"
                if not narrow_explorer
                else _clip_cells(clean_grp, 8)
            )
            right_compact = f"{self.marked.count}m" if self.marked.count else ""
        else:
            cur = self.selected_entry()
            if self._is_pane_b_active():
                raw_crumb = cur.path if cur is not None else (self.pane_b_dir or "No folder open")
            else:
                raw_crumb = cur.path if cur is not None else (self.root.path if self.root is not None else "No folder open")
            size_str = fmt_bytes(self.root.size, self.root.state) if self.root is not None else "—"
            scan_chip = f" · scan {self.scan_dirs}/{self.scan_found}" if self.scan_running else ""
            right_full = f"{size_str} · {self.marked.count} marked{scan_chip}"
            right_compact = size_str

        crumb = _single_line(raw_crumb)
        dir_chip = " +Dir N "
        ref_chip = " ↻ r "
        chips_w = (cell_len(dir_chip) + 1 + cell_len(ref_chip)) if show_chips else 0

        prefix_w = cell_len(top.plain)
        avail_after_prefix = max(0, content_w - prefix_w)
        min_crumb_w = 10

        right_str = ""
        req_full = (3 + cell_len(right_full) + chips_w) if show_chips else (1 + cell_len(right_full))
        if right_full and avail_after_prefix >= min_crumb_w + req_full:
            right_str = right_full
        elif right_compact:
            req_compact = (3 + cell_len(right_compact) + chips_w) if show_chips else (1 + cell_len(right_compact))
            if avail_after_prefix >= min_crumb_w + req_compact:
                right_str = right_compact

        if show_chips and right_str:
            tail_w = cell_len(right_str) + 1 + chips_w
            min_gap = 2
        elif show_chips:
            tail_w = chips_w
            min_gap = 1
        elif right_str:
            tail_w = cell_len(right_str)
            min_gap = 1
        else:
            tail_w = 0
            min_gap = 0

        crumb_budget = max(0, content_w - prefix_w - tail_w - min_gap - 2)
        if crumb_budget >= 2:
            crumb_clipped = middle_clip_path(crumb, crumb_budget).rstrip()
            if crumb_clipped:
                top.append(f"  {crumb_clipped}", style=str(pal["ink"]))

        used_w = cell_len(top.plain)
        action_spans: list[tuple[int, int, str]] = []
        if show_chips:
            pad = content_w - used_w - tail_w
            if pad < min_gap and right_str:
                right_str = ""
                tail_w = chips_w
                min_gap = 1
                pad = content_w - used_w - tail_w
            if pad >= 1:
                top.append(" " * pad)
                if right_str:
                    top.append(right_str, style=str(pal["source"]))
                    top.append(" ")
                x0_dir = cell_len(top.plain)
                top.append(dir_chip, style=f"bold {pal['ground']} on {pal['accent']}")
                x1_dir = cell_len(top.plain)
                action_spans.append((x0_dir, x1_dir, "new_folder"))
                top.append(" ")
                x0_ref = cell_len(top.plain)
                top.append(ref_chip, style=f"bold {pal['accent']} on {pal['panel']}")
                x1_ref = cell_len(top.plain)
                action_spans.append((x0_ref, x1_ref, "refresh"))
        elif right_str:
            pad = content_w - used_w - cell_len(right_str)
            if pad >= 1:
                top.append(" " * pad)
                top.append(right_str, style=str(pal["source"]))

        top_bar.set_bar_content(top, action_spans)

    def _resolve_zoom_target(self) -> str | None:
        fid = getattr(self.focused, "id", "") if self.focused is not None else ""
        if fid in {"bash-drawer", "bash-input", "bash-log"} and self.bash_drawer_open:
            return "bash-drawer"
        if fid == "pane-b" and self.dual_open:
            return "pane-b"
        if fid == "inspector":
            if self.view_mode == "workbench" or self.is_big_screen:
                return "inspector"
        if self.view_mode == "explorer":
            if fid == "explorer-right":
                return "explorer-right"
            if fid == "explorer-center" and not self.explorer_drawer_active:
                return "explorer-center"
            return "explorer-right" if self.explorer_drawer_active else "explorer-center"
        if fid == "tree":
            return "tree"
        if self.narrow_show_inspector:
            return "inspector"
        return "tree"

    def _validate_zoomed_pane(self) -> None:
        zp = self.zoomed_pane
        if zp is None:
            return
        if zp == "bash-drawer" and not self.bash_drawer_open:
            self.zoomed_pane = None
        elif zp == "pane-b" and not self.dual_open:
            self.zoomed_pane = None
        elif zp == "tree" and self.view_mode != "workbench":
            self.zoomed_pane = None
        elif zp in {"explorer-right", "explorer-center"} and self.view_mode != "explorer":
            self.zoomed_pane = None
        elif zp == "explorer-center" and self.explorer_drawer_active:
            self.zoomed_pane = None
        elif zp == "inspector" and self.view_mode == "explorer" and not self.is_big_screen:
            self.zoomed_pane = None

    def _unzoom_pane(self, *, announce: bool = False) -> bool:
        if self.zoomed_pane is None:
            return False
        prev = self.zoomed_pane
        self.zoomed_pane = None
        if prev == "inspector":
            self._explorer_dossier_sig = None
        self.refresh_surfaces()
        if announce:
            self.log_event(f"Zoom OFF ({prev})")
        return True

    def action_toggle_pane_zoom(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.zoomed_pane is not None:
            self._unzoom_pane(announce=True)
            return
        target = self._resolve_zoom_target()
        if target is None:
            return
        self.zoomed_pane = target
        if target == "inspector":
            self._explorer_dossier_sig = None
        self.refresh_surfaces()
        try:
            if target == "bash-drawer":
                fid = getattr(self.focused, "id", "") if self.focused is not None else ""
                if fid not in {"bash-input", "bash-log"}:
                    self.query_one("#bash-input", Input).focus()
            else:
                self.query_one(f"#{target}").focus()
        except Exception:
            pass
        self.log_event(f"Zoom ON: {target} (Alt+Z or Esc restores)")

    def refresh_surfaces(self) -> None:
        w = max(40, self.size.width)
        pal = self.pal
        wide_split = w >= 100
        show_dock = w >= 106
        narrow_explorer = w < 96
        big = self.is_big_screen
        cockpit_on = self.is_cockpit_open
        self._validate_zoomed_pane()

        workspace = self.query_one("#workspace", Horizontal)
        workspace.set_class(False, "hidden")
        dock = self.query_one("#dock", QuickDock)
        center_stack = self.query_one("#center-stack", Vertical)
        explorer_row = self.query_one("#explorer-row", Horizontal)
        tree = self.query_one("#tree", FolioTree)
        pane_b = self.query_one("#pane-b", SecondaryFolderPane)
        insp = self.query_one("#inspector", DossierInspector)
        exp_parent = self.query_one("#explorer-parent", MillerParentPane)
        exp_center = self.query_one("#explorer-center", MillerCurrentPane)
        exp_right = self.query_one("#explorer-right", ExplorerFilesFinderPane)

        if self.view_mode == "explorer":
            dock.set_class(True, "hidden")
            center_stack.set_class(False, "hidden")
            tree.set_class(True, "hidden")
            tree.set_class(False, "dual-top")
            explorer_row.set_class(False, "hidden")
            explorer_row.set_class(self.dual_open, "dual-top")
            pane_b.set_class(not self.dual_open, "hidden")
            insp.set_class(not big, "hidden")
            insp.set_class(big, "explorer-dossier")
            if self.explorer_drawer_active:
                exp_parent.set_class(narrow_explorer, "hidden")
                exp_center.set_class(True, "hidden")
                exp_right.set_class(False, "hidden")
                if big:
                    exp_parent.styles.width = "22%" if self.explorer_content_active else "26%"
                    exp_right.styles.width = "1fr"
                    insp.styles.width = "38%" if self.explorer_content_active else "39%"
                else:
                    exp_parent.styles.width = "22%" if self.explorer_content_active else "26%"
                    exp_right.styles.width = "1fr"
            else:
                show_narrow_places = narrow_explorer and self.explorer_places_rail
                if show_narrow_places:
                    exp_parent.set_class(False, "hidden")
                    exp_center.set_class(True, "hidden")
                    exp_right.set_class(True, "hidden")
                    exp_parent.styles.width = "100%"
                else:
                    exp_parent.set_class(narrow_explorer, "hidden")
                    exp_center.set_class(narrow_explorer and self.explorer_narrow_show_files, "hidden")
                    exp_right.set_class(narrow_explorer and not self.explorer_narrow_show_files, "hidden")
                    if big:
                        if self.explorer_places_rail:
                            exp_parent.styles.width = "25%"
                            exp_center.styles.width = "28%" if w >= 180 else "27%"
                            exp_right.styles.width = "1fr"
                            insp.styles.width = "33%" if w >= 180 else "30%"
                        else:
                            exp_parent.styles.width = "21%" if w >= 180 else "19%"
                            exp_center.styles.width = "30%" if w >= 180 else "29%"
                            exp_right.styles.width = "1fr"
                            insp.styles.width = "34%" if w >= 180 else "32%"
                    else:
                        exp_parent.styles.width = None if narrow_explorer else "23%"
                        exp_center.styles.width = "100%" if narrow_explorer else "34%"
                        exp_right.styles.width = "1fr"
        else:
            explorer_row.set_class(True, "hidden")
            explorer_row.set_class(False, "dual-top")
            exp_parent.set_class(True, "hidden")
            exp_center.set_class(True, "hidden")
            exp_right.set_class(True, "hidden")
            insp.set_class(False, "explorer-dossier")
            dock.set_class(not show_dock, "hidden")
            dock.styles.width = 28 if big else 25
            if wide_split:
                center_stack.set_class(False, "hidden")
                tree.set_class(False, "hidden")
                tree.set_class(self.dual_open, "dual-top")
                pane_b.set_class(not self.dual_open, "hidden")
                insp.set_class(False, "hidden")
                insp.styles.width = "40%" if big else ("38%" if show_dock else "44%")
            else:
                center_stack.set_class(self.narrow_show_inspector, "hidden")
                tree.set_class(self.narrow_show_inspector, "hidden")
                tree.set_class(self.dual_open and not self.narrow_show_inspector, "dual-top")
                pane_b.set_class((not self.dual_open) or self.narrow_show_inspector, "hidden")
                insp.set_class(not self.narrow_show_inspector, "hidden")
                insp.styles.width = "100%"

        if cockpit_on:
            self.event_log.set_class(True, "hidden")
            self.cockpit.set_class(False, "hidden")
            self.cockpit.refresh_cockpit()
        else:
            self.cockpit.set_class(True, "hidden")
            self.event_log.set_class(False, "hidden")
            effective_log_open = self.log_open and (not self.bash_drawer_open)
            self.event_log.styles.height = 7 if effective_log_open else 1
            self.event_log.history.display = effective_log_open

        if hasattr(self, "bash_drawer"):
            self.bash_drawer.set_class(not self.bash_drawer_open, "hidden")
            if self.bash_drawer_open:
                h = self.size.height or 34
                drawer_h = 8 if h <= 26 else (11 if h <= 38 else 14)
                self.bash_drawer.styles.height = drawer_h
                self.bash_drawer.refresh_header(
                    self.bash_backend,
                    self.bash_cwd or self._active_bash_dir(),
                    running=self.bash_running,
                    last_exit=self.bash_last_exit,
                    shell_pref=self.command_shell_pref,
                )

        if self.zoomed_pane == "inspector":
            dock.set_class(True, "hidden")
            center_stack.set_class(True, "hidden")
            insp.set_class(False, "hidden")
            insp.styles.width = "100%"
        elif self.zoomed_pane == "tree":
            dock.set_class(True, "hidden")
            insp.set_class(True, "hidden")
            center_stack.set_class(False, "hidden")
            tree.set_class(False, "hidden")
            tree.set_class(False, "dual-top")
            pane_b.set_class(True, "hidden")
        elif self.zoomed_pane == "pane-b":
            dock.set_class(True, "hidden")
            insp.set_class(True, "hidden")
            center_stack.set_class(False, "hidden")
            tree.set_class(True, "hidden")
            tree.set_class(False, "dual-top")
            explorer_row.set_class(True, "hidden")
            explorer_row.set_class(False, "dual-top")
            pane_b.set_class(False, "hidden")
        elif self.zoomed_pane == "explorer-right":
            dock.set_class(True, "hidden")
            insp.set_class(True, "hidden")
            center_stack.set_class(False, "hidden")
            explorer_row.set_class(False, "hidden")
            explorer_row.set_class(False, "dual-top")
            pane_b.set_class(True, "hidden")
            exp_parent.set_class(True, "hidden")
            exp_center.set_class(True, "hidden")
            exp_right.set_class(False, "hidden")
            exp_right.styles.width = "100%"
        elif self.zoomed_pane == "explorer-center":
            dock.set_class(True, "hidden")
            insp.set_class(True, "hidden")
            center_stack.set_class(False, "hidden")
            explorer_row.set_class(False, "hidden")
            explorer_row.set_class(False, "dual-top")
            pane_b.set_class(True, "hidden")
            exp_parent.set_class(True, "hidden")
            exp_right.set_class(True, "hidden")
            exp_center.set_class(False, "hidden")
            exp_center.styles.width = "100%"
        elif self.zoomed_pane == "bash-drawer" and hasattr(self, "bash_drawer"):
            workspace.set_class(True, "hidden")
            self.bash_drawer.set_class(False, "hidden")
            self.bash_drawer.styles.height = "1fr"

        # Top mode + breadcrumb bar (Option A clickable chips at w >= 96)
        self._render_top_bar(w, big=big, cockpit_on=cockpit_on, narrow_explorer=narrow_explorer)

        if self.view_mode == "explorer":
            inp = self.query_one("#filter-input", Input)
            root_lbl = _single_line(
                Path(
                    (self.explorer_content_root if self.search_input_mode == "content" else self.explorer_find_root)
                    or self.explorer_dir
                ).name
                or (self.explorer_dir or "root")
            )
            if self.search_input_mode == "content":
                inp.placeholder = (
                    f"Ctrl+F content search under {root_lbl} (ext:a2l,c · Alt+R regex) · Enter runs"
                    if not narrow_explorer
                    else f"^F content in {clip(root_lbl, 12).rstrip()}…"
                )
            else:
                inp.placeholder = (
                    f"/ Find folders & files under {root_lbl}… · ext: · Enter runs"
                    if not narrow_explorer
                    else f"/ Find under {clip(root_lbl, 14).rstrip()}…"
                )

            self._refresh_search_chrome(w)

            exp_parent.refresh()
            exp_center.refresh()
            exp_right.refresh()
            if self.dual_open:
                pane_b.refresh()
            if big:
                if self._is_pane_b_active():
                    self._refresh_pane_b_dossier(insp)
                else:
                    if self._plugin_dossier_inflight_key is not None:
                        self._cancel_plugin_dossier_worker()
                    self._refresh_explorer_dossier()
            self.refresh_key_legend()
            return

        cur = self.selected_entry()

        # Unified Search 2.0 chrome (mode pill, width-capped badge, conditional regex cheat strip)
        self._refresh_search_chrome(w)

        dock.refresh()
        tree.refresh()
        if self.dual_open:
            pane_b.refresh()
        if self._is_pane_b_active():
            self._refresh_pane_b_dossier(insp)
        else:
            plugin_dossier: DossierPluginResult | None = None
            plugin_match: LoadedPlugin | None = None
            plugin_pending = False
            if cur is not None and cur.kind == "file" and cur.state not in {"denied", "offline"}:
                fmatch = self.content_matches.get(norm_key(cur.path)) if self.content_search_active else None
                has_match_excerpts = bool(self.content_search_active and fmatch is not None and fmatch.excerpts)
                if not has_match_excerpts:
                    plugin_dossier, plugin_match, plugin_pending = self._request_async_plugin_dossier(
                        "workbench",
                        cur.path,
                        cur.modified,
                        cur.size,
                        is_link=bool(cur.is_link),
                        width=self._dossier_plugin_width(),
                    )
                elif self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == "workbench":
                    self._cancel_plugin_dossier_worker()
            elif self._plugin_dossier_inflight_key is not None and self._plugin_dossier_inflight_key[0] == "workbench":
                self._cancel_plugin_dossier_worker()
            has_plugin_body = plugin_dossier is not None and plugin_dossier.renderable is not None
            preview = None if (has_plugin_body or plugin_pending) else self._preview_for(cur)
            insp.update_view(
                cur,
                preview,
                plugin_dossier=plugin_dossier,
                plugin_match=plugin_match,
                pending=plugin_pending,
            )
        self.refresh_key_legend()

    def refresh_key_legend(self) -> None:
        self._sync_active_plugin_match()
        try:
            self.query_one("#key-legend", KeyLegendBar).refresh()
        except Exception:
            pass

    def on_descendant_focus(self) -> None:
        if not self.is_running:
            return
        try:
            focused = self.focused
        except Exception:
            return
        fid = getattr(focused, "id", "") if focused is not None else ""
        if self.dual_open:
            if fid == "pane-b":
                if self.dual_active_pane != "B":
                    self.dual_active_pane = "B"
                    self.refresh_surfaces()
                    return
                try:
                    self.query_one("#pane-b", SecondaryFolderPane).refresh()
                except Exception:
                    pass
            elif fid in {"tree", "explorer-parent", "explorer-center", "explorer-right"}:
                if self.dual_active_pane != "A":
                    self.dual_active_pane = "A"
                    self.refresh_surfaces()
                    return
        if self.view_mode == "explorer":
            if fid == "explorer-right":
                self._explorer_last_focus_pane = "right"
            elif fid == "explorer-center":
                self._explorer_last_focus_pane = "center"
            elif fid == "explorer-parent":
                self._explorer_last_focus_pane = "parent"
            if self.is_big_screen and fid in {"explorer-parent", "explorer-center", "explorer-right"}:
                self._refresh_explorer_dossier()
            elif self.is_big_screen and fid == "inspector":
                try:
                    self.query_one("#explorer-right", ExplorerFilesFinderPane).refresh()
                except Exception:
                    return
        self.refresh_key_legend()

    def on_descendant_blur(self) -> None:
        self.refresh_key_legend()

    # --- Input & Actions ---

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "bash-input":
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.reset_history_nav()
            return
        if event.input.id != "filter-input":
            return
        if self.view_mode == "explorer":
            if self.search_input_mode == "content":
                self.explorer_content_query = event.value
            else:
                self.explorer_find_query = event.value
            self._refresh_search_chrome(self.size.width or 120)
            return
        if self.search_input_mode == "name":
            self.filter_query = event.value
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()
        else:
            self._refresh_search_chrome(self.size.width or 120)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "bash-input":
            raw_cmd = event.value
            with event.input.prevent(Input.Changed):
                event.input.value = ""
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.reset_history_nav()
            self.submit_bash_drawer_command(raw_cmd)
            return
        if event.input.id != "filter-input":
            return
        if self.view_mode == "explorer":
            if self.search_input_mode == "content":
                self._start_explorer_content_search(event.value)
                target = "#explorer-right" if (self.explorer_content_active and event.value.strip()) else "#explorer-center"
                self.query_one(target).focus()
                return
            self._start_explorer_find(event.value)
            target = "#explorer-right" if (self.explorer_finder_active and event.value.strip()) else "#explorer-center"
            self.query_one(target).focus()
            return
        if self.search_input_mode == "content":
            self._start_content_search(event.value)
        self.query_one("#tree", FolioTree).focus()

    def action_focus_filter(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        self.search_input_mode = "name"
        inp = self.query_one("#filter-input", Input)
        if self.view_mode == "explorer":
            with inp.prevent(Input.Changed):
                inp.value = self.explorer_find_query
            inp.focus()
            self.refresh_surfaces()
            return
        inp.placeholder = "/ filter files & folders (ext:a2l,c · Alt+R regex) · Esc clears"
        with inp.prevent(Input.Changed):
            inp.value = self.filter_query
        inp.focus()
        self.refresh_surfaces()

    def action_content_search(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.view_mode == "explorer":
            self.search_input_mode = "content"
            inp = self.query_one("#filter-input", Input)
            with inp.prevent(Input.Changed):
                inp.value = self.explorer_content_query
            inp.focus()
            self.refresh_surfaces()
            return
        if self.root is None:
            self.log_event("Open a folder before running content search", severity="warning")
            return
        self.search_input_mode = "content"
        inp = self.query_one("#filter-input", Input)
        inp.placeholder = "Ctrl+F content search (text/binary/OOXML/PDF · ext: · Alt+R regex) · Enter runs"
        with inp.prevent(Input.Changed):
            inp.value = self.content_query
        inp.focus()
        self.refresh_surfaces()

    def action_toggle_search_regex(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        self.search_regex_mode = not self.search_regex_mode
        if self.view_mode == "workbench" and self.search_input_mode == "name":
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        state = "ON" if self.search_regex_mode else "OFF"
        self.log_event(f"Regex search mode: {state}")

    def action_focus_ext_filter(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        inp = self.query_one("#filter-input", Input)
        cur_val = inp.value
        m_ext = re.search(r"(?:^|\s)(ext:[^\s]*)", cur_val, flags=re.IGNORECASE)
        if m_ext is not None:
            pos = m_ext.end(1)
            inp.focus()
            inp.cursor_position = pos
            self._refresh_search_chrome(self.size.width or 120)
            return
        new_val = f"ext: {cur_val}" if cur_val.strip() else "ext:"
        with inp.prevent(Input.Changed):
            inp.value = new_val
        if self.view_mode == "explorer":
            if self.search_input_mode == "content":
                self.explorer_content_query = new_val
            else:
                self.explorer_find_query = new_val
        elif self.search_input_mode == "name":
            self.filter_query = new_val
        inp.focus()
        inp.cursor_position = 4
        self._refresh_search_chrome(self.size.width or 120)

    def _has_active_content_matches_for_nav(self) -> bool:
        """True when active pane (non-modal, non-Input, non-Pane-B, non-Dock) has content matches to step."""
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return False
        if self._is_pane_b_active():
            return False
        if getattr(self.focused, "id", "") == "dock":
            return False
        if self.view_mode == "explorer":
            return bool(self.explorer_content_active and self.explorer_content_hits)
        return bool(self.content_search_active and self.content_matches)

    def _step_content_match(self, delta: int) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.view_mode == "explorer":
            if not self.explorer_content_active or not self.explorer_content_hits:
                self.log_event("No active Explorer content matches · press Ctrl+F to search")
                return
            hits = self.explorer_content_hits
            cur_i = max(0, min(self.explorer_right_cursor, len(hits) - 1))
            hit = hits[cur_i]
            n_ex = len(hit.excerpts)
            if n_ex > 1:
                nxt_ex = self.content_match_cursor + delta
                if 0 <= nxt_ex < n_ex:
                    self.content_match_cursor = nxt_ex
                else:
                    nxt_hit = (cur_i + (1 if delta > 0 else -1)) % len(hits)
                    self.explorer_right_cursor = nxt_hit
                    nxt_ex_len = len(hits[nxt_hit].excerpts)
                    self.content_match_cursor = 0 if delta > 0 else max(0, nxt_ex_len - 1)
            else:
                nxt_hit = (cur_i + (1 if delta > 0 else -1)) % len(hits)
                self.explorer_right_cursor = nxt_hit
                nxt_ex_len = len(hits[nxt_hit].excerpts)
                self.content_match_cursor = 0 if delta > 0 else max(0, nxt_ex_len - 1)
            self._explorer_dossier_sig = None
            self.refresh_surfaces()
            return

        if not self.content_search_active or not self.content_matches:
            self.log_event("No active content matches · press Ctrl+F to search")
            return
        tree = self.query_one("#tree", FolioTree)
        cur = tree.current_entry()
        matching_rows = [
            i for i, (entry, _, _) in enumerate(tree.rows)
            if entry.kind == "file" and norm_key(entry.path) in self.content_matches
        ]
        if not matching_rows:
            return
        cur_row_idx = min(tree.cursor, len(tree.rows) - 1) if tree.rows else -1
        if cur is None or cur.kind != "file" or norm_key(cur.path) not in self.content_matches:
            target_row = matching_rows[0] if delta > 0 else matching_rows[-1]
            tree.cursor = target_row
            self._last_match_preview_key = norm_key(tree.rows[target_row][0].path)
            self.content_match_cursor = 0
            self.refresh_surfaces()
            return
        fm = self.content_matches[norm_key(cur.path)]
        n_ex = len(fm.excerpts)
        nxt_ex = self.content_match_cursor + delta
        if n_ex > 1 and 0 <= nxt_ex < n_ex:
            self.content_match_cursor = nxt_ex
        else:
            pos_in_matches = matching_rows.index(cur_row_idx) if cur_row_idx in matching_rows else 0
            nxt_pos = (pos_in_matches + (1 if delta > 0 else -1)) % len(matching_rows)
            target_row = matching_rows[nxt_pos]
            tree.cursor = target_row
            target_key = norm_key(tree.rows[target_row][0].path)
            self._last_match_preview_key = target_key
            nxt_fm = self.content_matches.get(target_key)
            nxt_len = len(nxt_fm.excerpts) if nxt_fm is not None else 0
            self.content_match_cursor = 0 if delta > 0 else max(0, nxt_len - 1)
        self.refresh_surfaces()

    def action_next_content_match(self) -> None:
        self._step_content_match(1)

    def action_prev_content_match(self) -> None:
        self._step_content_match(-1)

    def _clear_content_search(self, *, reset_sort: bool = True) -> None:
        if self._search_cancel is not None:
            self._search_cancel.set()
            self._search_cancel = None
        self.search_generation += 1
        self.content_search_active = False
        self.content_search_running = False
        if hasattr(self, "event_log"):
            self.event_log.clear_live_telemetry(label="SEARCH")
        self.content_query = ""
        self.content_matches.clear()
        self.content_match_cursor = 0
        self._last_match_preview_key = ""
        apply_match_counts(self.root, {})
        if reset_sort and self.sort_mode == "matches_desc":
            self.sort_mode = "name_asc"

    def _start_content_search(self, query: str) -> None:
        needle = query.strip()
        if not needle:
            self._clear_content_search(reset_sort=True)
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()
            return
        if self.root is None:
            return
        parsed = parse_search_query(needle, mode="content", regex_flag=self.search_regex_mode)
        if parsed.is_regex and parsed.regex_error:
            self.log_event(f"Invalid regex: {parsed.regex_error}", severity="warning")
            self.refresh_surfaces()
            return
        if not parsed.pattern:
            self.log_event("Enter a text or regex pattern to search inside files", severity="warning")
            self.refresh_surfaces()
            return
        if self._search_cancel is not None:
            self._search_cancel.set()
        self.search_generation += 1
        gen = self.search_generation
        cancel_ev = threading.Event()
        self._search_cancel = cancel_ev
        self.content_query = needle
        self.content_search_active = True
        self.content_search_running = True
        self.content_match_cursor = 0
        self._last_match_preview_key = ""
        file_paths = [n.path for n in self.nodes_by_key.values() if n.kind == "file"]
        self.refresh_surfaces()
        self.log_event(f"Searching {len(file_paths):,} files for '{_single_line(needle)}'…")
        if hasattr(self, "event_log"):
            self.event_log.set_live_telemetry("SEARCH", len(file_paths), f"'{_single_line(needle)}'", sample=1.0)
        self.run_worker(
            lambda: search_files(
                file_paths,
                parsed,
                gen,
                cancel_event=cancel_ev,
                on_complete=lambda res: self.post_message(SearchDoneMessage(res)),
            ),
            name=f"search-{gen}",
            group="folio-search",
            thread=True,
            exclusive=False,
        )

    def on_search_done_message(self, message: SearchDoneMessage) -> None:
        res = message.result
        if res.generation != self.search_generation:
            return
        self.content_search_running = False
        if hasattr(self, "event_log"):
            self.event_log.clear_live_telemetry(label="SEARCH")
        if res.cancelled:
            self.refresh_surfaces()
            return
        if res.regex_error:
            self.log_event(f"Invalid regex: {res.regex_error}", severity="warning")
            self.refresh_surfaces()
            return
        self.content_matches = dict(res.matches)
        self.content_match_cursor = 0
        total_hits = apply_match_counts(self.root, self.content_matches)
        self.sort_mode = "matches_desc"
        self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        parts = [
            f"Content '{_single_line(res.query)}' · {total_hits} hit(s) in {len(res.matches)} file(s)",
            f"{res.searched_files}/{res.total_files} searched",
        ]
        if res.scanned_pdfs:
            parts.append(f"{res.scanned_pdfs} scanned PDF(s) skipped")
        if res.unsupported:
            parts.append(f"{res.unsupported} unsupported")
        if res.denied:
            parts.append(f"{res.denied} denied")
        if res.partial:
            parts.append(f"{res.partial} partial")
        sev = "warning" if (res.denied or res.partial) else "information"
        self.log_event(" · ".join(parts), severity=sev)

    def action_open_inspector(self) -> None:
        if self.size.width < 100:
            self.narrow_show_inspector = not self.narrow_show_inspector
            self.refresh_surfaces()
            if self.narrow_show_inspector:
                self.query_one("#inspector", DossierInspector).focus()
        else:
            self.query_one("#inspector", DossierInspector).focus()

    def action_escape_back(self) -> None:
        if len(self.screen_stack) > 1 or (self.screen_stack and isinstance(self.screen, ModalScreen)):
            return
        if self.zoomed_pane is not None:
            self._unzoom_pane(announce=True)
            return
        if self.bash_drawer_open:
            self._close_bash_drawer()
            return
        if self.dual_open and self.pane_b_visual_anchor is not None:
            self._pane_b_clear_visual()
            self.log_event(f"Exited visual mode · {self.marked.count} in queue")
            self.refresh_surfaces()
            return
        if self.view_mode == "explorer":
            if self.explorer_places_rail:
                self.explorer_places_rail = False
                self.refresh_surfaces()
                self.query_one("#explorer-center", MillerCurrentPane).focus()
                return
            if self.explorer_visual_anchor is not None:
                self._explorer_clear_visual()
                self.log_event(f"Exited visual mode · {self.marked.count} in queue")
                self.refresh_surfaces()
            elif self.query_one("#filter-input", Input).has_focus:
                if self._is_pane_b_active():
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
                else:
                    target = "#explorer-right" if self.explorer_drawer_active else "#explorer-center"
                    self.query_one(target).focus()
            elif self.query_one("#inspector", DossierInspector).has_focus:
                if self._is_pane_b_active():
                    self.query_one("#pane-b", SecondaryFolderPane).focus()
                else:
                    target = "#explorer-right" if (self.explorer_drawer_active or self._explorer_last_focus_pane == "right") else "#explorer-center"
                    self.query_one(target).focus()
            elif self.log_open:
                self.action_toggle_log()
            elif self.explorer_content_active:
                self._clear_explorer_content(refresh=True)
                self.search_input_mode = "name"
                self.refresh_surfaces()
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            elif self.explorer_finder_active:
                self._clear_explorer_finder(refresh=True)
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            elif self.explorer_narrow_show_files:
                self.explorer_focus_center()
            elif self.query_one("#explorer-parent", MillerParentPane).has_focus:
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            elif self._is_pane_b_active() and not self.query_one("#pane-b", SecondaryFolderPane).has_focus:
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            elif self._file_clipboard is not None:
                self.clear_file_clipboard(announce=True)
            elif self._is_pane_b_active():
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            else:
                self.query_one("#explorer-center", MillerCurrentPane).focus()
            return
        tree = self.query_one("#tree", FolioTree)
        if tree.visual_anchor is not None:
            tree.clear_visual_mode()
            self.log_event(f"Exited visual mode · {self.marked.count} in queue")
            self.refresh_surfaces()
        elif self.query_one("#filter-input", Input).has_focus:
            if self._is_pane_b_active():
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            else:
                self.query_one("#tree", FolioTree).focus()
        elif self.log_open:
            self.action_toggle_log()
        elif self.narrow_show_inspector:
            self.narrow_show_inspector = False
            self.refresh_surfaces()
            if self._is_pane_b_active():
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            else:
                self.query_one("#tree", FolioTree).focus()
        elif self.query_one("#inspector", DossierInspector).has_focus:
            if self._is_pane_b_active():
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            else:
                self.query_one("#tree", FolioTree).focus()
        elif self.query_one("#dock", QuickDock).has_focus:
            if self._is_pane_b_active():
                self.query_one("#pane-b", SecondaryFolderPane).focus()
            else:
                self.query_one("#tree", FolioTree).focus()
        elif self.filter_query or self.content_search_active or self.search_input_mode == "content":
            self._clear_content_search(reset_sort=True)
            self.filter_query = ""
            self.search_input_mode = "name"
            inp = self.query_one("#filter-input", Input)
            with inp.prevent(Input.Changed):
                inp.value = ""
            inp.placeholder = "/ filter files & folders · Esc clears"
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()
        elif self._is_pane_b_active() and not self.query_one("#pane-b", SecondaryFolderPane).has_focus:
            self.query_one("#pane-b", SecondaryFolderPane).focus()
        elif self._file_clipboard is not None:
            self.clear_file_clipboard(announce=True)
        elif self._is_pane_b_active():
            self.query_one("#pane-b", SecondaryFolderPane).focus()
        else:
            self.query_one("#tree", FolioTree).focus()

    def action_add_folder(self) -> None:
        def _on_pick(path: str | None) -> None:
            if not path:
                return
            if self._is_pane_b_active():
                self.pane_b_load_dir(path)
                self.query_one("#pane-b", SecondaryFolderPane).focus()
                self.log_event(f"Pane B: {path}")
            elif self.view_mode == "explorer":
                self.explorer_jump_to_dir(path)
            else:
                self.load_folder(path)

        self.push_screen(AddFolderModal(), _on_pick)

    def action_parent_folder(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self._is_pane_b_active():
            self.pane_b_glide_up()
            return
        if self.view_mode == "explorer":
            self.explorer_glide_up()
            return
        if self.root is None:
            self.log_event("Open a folder first · press a", severity="warning")
            return
        parent = Path(self.root.path).parent
        if norm_key(str(parent)) == norm_key(self.root.path):
            self.log_event("Already at filesystem root")
            return
        self.load_folder(str(parent))

    def switch_to_group(self, group_name: str) -> None:
        groups = self.bookmarks.groups()
        if group_name not in groups:
            return
        self.active_group = group_name
        self._save_pref("active_group", self.active_group)
        self.log_event(f"Group: {self.active_group} ({len(self.bookmarks.pins_in_group(self.active_group))} pinned)")
        self.refresh_surfaces()

    def action_quick_jump(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return

        def _on_pick(choice: str | None) -> None:
            if not choice:
                return
            if choice == "__add__":
                self.action_add_folder()
            elif choice.startswith("__relink__:"):
                self.action_relink_root(choice.split(":", 1)[1])
            elif choice.startswith("__rename_group__:"):
                self.action_rename_group(choice.split(":", 1)[1])
            else:
                self.open_folder_in_active_pane(choice)

        self.push_screen(FuzzyWorkspaceHubModal(), _on_pick)

    def action_relink_root(self, old_path: str) -> None:
        def _on_new_path(new_path: str | None) -> None:
            if not new_path:
                return
            try:
                summary = self.bookmarks.relink_path(old_path, new_path)
            except (ValueError, Exception) as exc:
                self.log_event(str(exc), severity="error")
            else:
                self.health_cache.invalidate(old_path)
                self.log_event(f"Relinked {Path(old_path).name} -> {summary.path}")
                self._dispatch_pin_health_refresh()
                self.load_folder(summary.path)

        self.push_screen(
            AddFolderModal(
                title="RELINK MOVED / OFFLINE FOLDER",
                help_text=f"Old path: {old_path}",
                initial=old_path,
                submit_label="Relink folder",
            ),
            _on_new_path,
        )

    def action_rename_group(self, group_name: str | None = None) -> None:
        src_grp = (group_name or self.active_group).strip()
        if src_grp.casefold() == ARCHIVE_GROUP.casefold():
            self.log_event(f"'{ARCHIVE_GROUP}' is reserved and cannot be renamed", severity="warning")
            return

        def _on_new_name(new_name: str | None) -> None:
            if not new_name:
                return
            try:
                count = self.bookmarks.rename_group(src_grp, new_name)
            except (ValueError, Exception) as exc:
                self.log_event(str(exc), severity="error")
            else:
                if self.active_group.casefold() == src_grp.casefold():
                    self.active_group = new_name
                    self._save_pref("active_group", self.active_group)
                self.log_event(f"Renamed group '{src_grp}' -> '{new_name}' ({count} item(s))")
                self.refresh_surfaces()

        self.push_screen(
            NamePromptModal(
                "RENAME FOLDER GROUP",
                f"Current group: {src_grp} (merges if target group exists)",
                initial=src_grp,
                submit_label="Rename",
            ),
            _on_new_name,
        )

    def action_delete_group(self, group_name: str | None = None) -> None:
        src_grp = (group_name or self.active_group).strip()
        if src_grp.casefold() in {DEFAULT_GROUP.casefold(), ARCHIVE_GROUP.casefold()}:
            self.log_event(f"'{src_grp}' is a built-in group and cannot be deleted", severity="warning")
            return
        try:
            migrated = self.bookmarks.delete_group(src_grp)
        except (ValueError, Exception) as exc:
            self.log_event(str(exc), severity="error")
        else:
            if self.active_group.casefold() == src_grp.casefold():
                self.active_group = DEFAULT_GROUP
                self._save_pref("active_group", self.active_group)
            self.log_event(f"Deleted group '{src_grp}' · migrated {migrated} item(s) to '{DEFAULT_GROUP}'")
            self.refresh_surfaces()

    def _save_pref(self, key: str, value: str) -> None:
        try:
            self.bookmarks.set_pref(key, value)
        except Exception:
            pass

    def _switch_group(self, delta: int) -> None:
        groups = self.bookmarks.groups()
        if len(groups) <= 1:
            self.log_event("Only one group so far · press Ctrl+G to assign a folder to a new group")
            return
        idx = groups.index(self.active_group) if self.active_group in groups else 0
        self.active_group = groups[(idx + delta) % len(groups)]
        self._save_pref("active_group", self.active_group)
        self.log_event(f"Group: {self.active_group} ({len(self.bookmarks.pins_in_group(self.active_group))} pinned)")
        self.refresh_surfaces()

    def action_prev_group(self) -> None:
        self._switch_group(-1)

    def action_next_group(self) -> None:
        self._switch_group(1)

    def _folder_target_for_group_or_pin(self) -> str:
        dock = self.query_one("#dock", QuickDock)
        if dock.has_focus:
            dock_path = dock.highlighted_path()
            if dock_path:
                return dock_path
        if self._is_pane_b_active():
            cur_b = self._pane_b_selected_entry()
            if cur_b is not None and cur_b.kind == "folder":
                return cur_b.path
            return self.pane_b_dir
        if self.view_mode == "explorer":
            if self.explorer_content_active:
                chit = self._explorer_highlighted_content_hit()
                if chit is not None:
                    return chit.folder_path
            if self.explorer_finder_active:
                hit = self._explorer_highlighted_hit()
                if hit is not None:
                    return hit.folder_path
            sub = self._explorer_highlighted_folder()
            if sub is not None and sub.access == "ok":
                return sub.path
            return self.explorer_dir
        cur = self.selected_entry()
        if cur is not None and cur.kind == "folder":
            return cur.path
        return self.root.path if self.root else ""

    def action_assign_group(self) -> None:
        target = self._folder_target_for_group_or_pin()
        if not target:
            self.log_event("Open a folder before assigning a group", severity="warning")
            return
        current_grp = self.bookmarks.group_for_path(target)
        existing_lbl = ", ".join(g for g in self.bookmarks.groups() if g != ARCHIVE_GROUP)

        def _on_group(group_name: str | None) -> None:
            if not group_name:
                return
            try:
                bm = self.bookmarks.assign_group(target, group_name)
            except (ValueError, Exception) as exc:
                self.log_event(str(exc), severity="error")
            else:
                self.active_group = bm.group
                self._save_pref("active_group", self.active_group)
                self.log_event(f"Assigned {bm.label} -> group '{bm.group}'")
                self._dispatch_pin_health_refresh()
                if self.view_mode == "explorer" and self.explorer_folder_sort == "pinned_first" and self.explorer_dir:
                    self._explorer_load_dir(self.explorer_dir, select_child=target)
                else:
                    self.refresh_surfaces()

        self.push_screen(
            NamePromptModal(
                "ASSIGN FOLDER GROUP",
                f"Folder: {Path(target).name} · Existing: {existing_lbl}",
                initial=current_grp if current_grp != ARCHIVE_GROUP else DEFAULT_GROUP,
                submit_label="Assign",
            ),
            _on_group,
        )

    def action_jump_pin(self, slot: int) -> None:
        bm = self.bookmarks.get_pin(slot, group=self.active_group)
        if bm is None:
            self.log_event(f"Slot [{slot}] in '{self.active_group}' is empty · press p to pin", severity="warning")
            return
        if not safe_is_dir(bm.path):
            self.log_event(f"Pinned folder offline: {bm.path} · Ctrl+O to archive or remove", severity="error")
            return
        if self._is_pane_b_active():
            self.pane_b_load_dir(bm.path)
            self.query_one("#pane-b", SecondaryFolderPane).focus()
            self.log_event(f"Pane B <- [{slot}] {bm.label}")
            return
        if self.view_mode == "explorer":
            self._clear_explorer_finder(refresh=False, clear_input=False)
            self._clear_explorer_content(refresh=False, clear_input=False)
            self.explorer_places_rail = False
            self.view_mode = "workbench"
        self.load_folder(bm.path)
        self.query_one("#tree", FolioTree).focus()

    def action_pin_toggle(self) -> None:
        target = self._folder_target_for_group_or_pin()
        if not target:
            self.log_event("Open a folder before pinning", severity="warning")
            return
        pin_grp = DEFAULT_GROUP if self.active_group == ARCHIVE_GROUP else self.active_group
        try:
            if self.bookmarks.is_pinned(target):
                self.bookmarks.unpin(target)
                self.log_event(f"Unpinned {Path(target).name}")
            else:
                bm = self.bookmarks.pin(target, group=pin_grp)
                self.active_group = bm.group
                slot = len(self.bookmarks.pins_in_group(bm.group))
                self.log_event(f"Pinned [{slot}] {bm.label} in '{bm.group}'")
        except (ValueError, Exception) as exc:
            self.log_event(str(exc), severity="error")
        self._dispatch_pin_health_refresh()
        if self.view_mode == "explorer" and self.explorer_folder_sort == "pinned_first" and self.explorer_dir:
            self._explorer_load_dir(self.explorer_dir, select_child=target)
        else:
            self.refresh_surfaces()

    def action_copy_path(self) -> None:
        paths = self.marked.sorted_paths()
        if not paths:
            cur = self.selected_entry()
            if cur is not None:
                paths = [cur.path]
        if not paths:
            self.log_event("Nothing selected to copy", severity="warning")
            return
        payload = format_paths_for_clipboard(paths)
        try:
            res = copy_text_to_clipboard(payload)
        except ActionError as exc:
            self.log_event(f"Path copy failed · {exc}", severity="error")
        else:
            noun = "path" if len(paths) == 1 else "paths"
            self.log_event(f"Copied {len(paths)} {noun} ({res.backend}) · no files changed")

    def action_open_os(self) -> None:
        cur = self.selected_entry()
        if cur is None:
            return
        try:
            res = open_file_in_os(cur.path)
        except ActionError as exc:
            self.log_event(str(exc), severity="error")
        else:
            self.log_event(res.message)

    def action_plugin_inspect(
        self,
        plugin_id: str | None = None,
        *,
        allow_input_focus: bool = False,
    ) -> None:
        if len(self.screen_stack) > 1:
            return
        if self.screen_stack:
            if isinstance(self.screen, ModalScreen):
                return
            if not allow_input_focus and isinstance(self.focused, Input):
                return

        if self.plugin_registry.disabled:
            self.log_event("Plugins disabled (--no-plugins / FOLIO_NO_PLUGINS)", severity="warning")
            return
        if not self.plugin_registry.plugins:
            self.log_event("No plugins installed (entry-point group: folio.plugins)", severity="information")
            return

        path, is_dir, is_link, _mod, _sz = self._active_plugin_target()
        status = _probe_local_regular_file(path, is_dir=is_dir, is_link=is_link)
        if status in {"empty", "dir"}:
            self.log_event("Select a local file to inspect with a plugin", severity="warning")
            return
        if status == "link":
            self.log_event("Plugin inspect skipped on symbolic link", severity="warning")
            return
        if status == "remote":
            self.log_event("Plugin inspect skipped on remote network path", severity="warning")
            return
        if status == "cloud":
            self.log_event(
                "Cloud-only file (OneDrive/SharePoint) · open it first (e) to download before plugin inspect",
                severity="information",
            )
            return
        if status == "nonregular":
            self.log_event("Plugin inspect skipped on non-regular or inaccessible file", severity="warning")
            return
        if status != "ok":
            self.log_event("Plugin inspect skipped on unavailable file", severity="warning")
            return

        if plugin_id is not None:
            loaded = self.plugin_registry.get(plugin_id)
            if loaded is None:
                clean_pid = sanitize_plugin_text(plugin_id, max_len=MAX_PLUGIN_LABEL_LEN)
                self.log_event(f"Plugin not found: {clean_pid}", severity="warning")
                return
        else:
            loaded, match_diags = self.plugin_registry.match_for_path(path)
            for diag in match_diags:
                self._log_plugin_diagnostic(diag, dedupe=False)
            if loaded is None:
                clean_base = sanitize_plugin_text(os.path.basename(path), max_len=80)
                self.log_event(f"No installed plugin handles {clean_base}", severity="information")
                return

        res = safe_open_screen(loaded, path, self.pal)
        if res.error is not None:
            self._log_plugin_diagnostic(res.error, dedupe=False)
            return
        if res.screen is None:
            return

        def _on_plugin_screen_done(result: object) -> None:
            try:
                modified = result is True or (
                    isinstance(result, Mapping) and result.get("modified") is True
                )
            except Exception:
                modified = False
            if modified:
                clean_lbl = sanitize_plugin_text(loaded.label, max_len=MAX_PLUGIN_LABEL_LEN)
                self.log_event(f"{clean_lbl} finished with changes · rescanning")
                self.action_rescan(force=True)

        try:
            self.push_screen(res.screen, _on_plugin_screen_done)
        except Exception as exc:
            detail = sanitize_plugin_text(exc, max_len=MAX_PLUGIN_DIAG_LEN)
            exc_type = type(exc).__name__
            raw_msg = f"push_screen() failed: {exc_type}: {detail}" if detail else f"push_screen() failed: {exc_type}"
            self._log_plugin_diagnostic(
                PluginDiagnostic(
                    entry_point=loaded.entry_point,
                    plugin_id=loaded.id,
                    severity="error",
                    message=sanitize_plugin_text(raw_msg, max_len=MAX_PLUGIN_DIAG_LEN),
                ),
                dedupe=False,
            )

    def action_reveal_fm(self) -> None:
        cur = self.selected_entry()
        if cur is None:
            return
        try:
            res = reveal_in_file_manager(cur.path)
        except ActionError as exc:
            self.log_event(str(exc), severity="error")
        else:
            self.log_event(res.message)

    def action_open_shell(self) -> None:
        cur = self.selected_entry()
        fallback = self.pane_b_dir if self._is_pane_b_active() else (self.root.path if self.root else "")
        target = cur.path if cur is not None else fallback
        if not target:
            return
        try:
            res = open_terminal_in_folder(target)
        except ActionError as exc:
            self.log_event(str(exc), severity="error")
        else:
            self.log_event(res.message)

    def action_adhoc_pwsh(self) -> None:
        self.action_send_to_tool(initial_query="> ")

    def action_send_to_tool(self, *, initial_query: str = "") -> None:
        cur = self.selected_entry()
        marked = tuple(self.marked.sorted_paths())
        if cur is not None:
            t_path = cur.path
            t_kind = cur.kind
            t_dir = cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        elif self._is_pane_b_active() and self.pane_b_dir:
            t_path = self.pane_b_dir
            t_kind = "folder"
            t_dir = self.pane_b_dir
        elif self.root is not None:
            t_path = self.root.path
            t_kind = "folder"
            t_dir = self.root.path
        elif marked:
            p0 = Path(marked[0])
            t_path = marked[0]
            t_kind = "folder" if safe_is_dir(marked[0]) else "file"
            t_dir = t_path if t_kind == "folder" else str(p0.parent)
        else:
            self.log_event("Open a folder or select an item before running a tool", severity="warning")
            return

        target = ToolTarget(path=t_path, kind=t_kind, directory=t_dir, marked=marked)

        def _on_pick(choice: ToolSpec | str | None) -> None:
            if choice is None:
                return
            if choice == "__edit_tools__":
                try:
                    tpath = ensure_tools_file(self._tools_path)
                except OSError as exc:
                    self.log_event(f"Could not create tools.json ({exc})", severity="error")
                    return
                try:
                    open_file_in_os(tpath)
                except ActionError:
                    self.log_event(f"Created tools config: {tpath}")
                else:
                    self.log_event(f"Opened tools config: {tpath}")
                return

            if choice.id == "__adhoc_pwsh__":
                try:
                    choice = build_adhoc_command_spec(
                        choice.command,
                        preferred_shell=self.command_shell_pref,
                        mode=choice.mode,
                        use_marked=bool(target.marked),
                        backend=self.bash_backend,
                    )
                except ToolError as exc:
                    self.log_event(str(exc), severity="error")
                    return

            try:
                argv, cwd = build_tool_argv(choice, target, bash_backend=self.bash_backend)
            except ToolError as exc:
                self.log_event(str(exc), severity="error")
                return

            if choice.id in {"__adhoc_pwsh__", "__adhoc_bash__"}:
                try:
                    self.bookmarks.record_command(choice.command)
                except Exception:
                    pass

            if choice.mode == "detached":
                try:
                    run_tool_detached(argv, cwd)
                except ToolError as exc:
                    self.log_event(str(exc), severity="error")
                else:
                    self.log_event(f"Launched {choice.label}")
                return

            if choice.mode == "interactive":
                self.log_event(f"Interactive tool: {choice.label}")
                try:
                    with self.suspend():
                        proc = subprocess.run(argv, cwd=cwd, check=False)
                except (SuspendNotSupported, OSError, ValueError) as exc:
                    self.log_event(f"{choice.label} failed · {exc}", severity="error")
                else:
                    sev = "information" if proc.returncode == 0 else "warning"
                    self.log_event(f"{choice.label} finished · exit {proc.returncode}", severity=sev)
                    self.action_rescan()
                return

            # capture mode: non-blocking background worker -> CommandOutputModal
            self.log_event(f"Running {choice.label}…")

            def _worker() -> None:
                res = run_tool_capture(choice.label, argv, cwd)
                self.post_message(CommandDoneMessage(res))

            self.run_worker(_worker, name="folio-tool", group="folio-tool", thread=True, exclusive=False)

        self.push_screen(
            ToolLauncherModal(target, tools_path=self._tools_path, initial_query=initial_query),
            _on_pick,
        )

    def on_command_done_message(self, message: CommandDoneMessage) -> None:
        res = message.result
        ok = not (res.error or res.timed_out or res.returncode != 0)
        sev = "information" if ok else "error"
        summary = res.error if res.error else f"exit {res.returncode}"
        first_line = ""
        for stream in (res.stdout, res.stderr):
            for raw in (stream or "").splitlines():
                stripped = raw.strip()
                if stripped:
                    first_line = stripped
                    break
            if first_line:
                break
        self.last_tool_ok = ok
        self.last_tool_snippet = (
            f"{res.tool_label} · {summary} · {first_line}" if first_line else f"{res.tool_label} · {summary}"
        )
        self.log_event(f"{res.tool_label} · {summary}", severity=sev)
        self.push_screen(CommandOutputModal(res))
        if ok and (self.root is not None or self.view_mode == "explorer"):
            self.action_rescan()

    def _is_active_workbench_root(self, entry: Entry) -> bool:
        if self._is_pane_b_active():
            return False
        return self.view_mode == "workbench" and self.root is not None and entry.uid == self.root.uid

    def _default_destination(self) -> str:
        if self.dual_open:
            if self.dual_active_pane == "A" and self.pane_b_dir and safe_is_dir(self.pane_b_dir):
                return self.pane_b_dir
            if self.dual_active_pane == "B":
                pane_a = self._pane_a_dir()
                if pane_a and safe_is_dir(pane_a):
                    return pane_a
        cur_root = norm_key(self.root.path) if self.root is not None else ""
        for rd in self.bookmarks.recent_destinations(group=self.active_group, limit=3):
            if safe_is_dir(rd.path) and norm_key(rd.path) != cur_root:
                return rd.path
        for bm in self.bookmarks.pins:
            if safe_is_dir(bm.path) and norm_key(bm.path) != cur_root:
                return bm.path
        cur = self.selected_entry()
        if cur is not None:
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        return self.root.path if self.root is not None else ""

    def _collect_transfer_sources(self) -> tuple[str, ...]:
        marked_paths = self.marked.sorted_paths()
        if marked_paths:
            seen: set[str] = set()
            deduped: list[str] = []
            for raw in marked_paths:
                if not is_valid_path_input(raw):
                    continue
                key = _safe_norm_key(raw)
                if not key or key in seen:
                    continue
                seen.add(key)
                deduped.append(raw)
            return tuple(deduped)

        if not self._is_pane_b_active() and self.view_mode == "explorer":
            if self.explorer_content_active:
                chit = self._explorer_highlighted_content_hit()
                if chit is not None and is_valid_path_input(chit.path):
                    return (chit.path,)
                return ()
            if self.explorer_finder_active:
                hit = self._explorer_highlighted_hit()
                if hit is not None and is_valid_path_input(hit.path):
                    return (hit.path,)
                return ()
            try:
                right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
                insp_focused = self.query_one("#inspector", DossierInspector).has_focus
            except Exception:
                right_focused = False
                insp_focused = False
            right_selected = right_focused or (insp_focused and self._explorer_last_focus_pane == "right")
            if right_selected:
                fl = self._explorer_highlighted_file()
                if fl is not None and is_valid_path_input(fl.path):  # type: ignore[attr-defined]
                    return (fl.path,)  # type: ignore[attr-defined]
                return ()
            sub = self._explorer_highlighted_folder()
            if sub is not None and sub.access != "ok":
                return ()
            if sub is not None and is_valid_path_input(sub.path):
                return (sub.path,)
            return ()

        cur = self.selected_entry()
        if (
            cur is not None
            and not self._is_active_workbench_root(cur)
            and cur.state not in {"denied", "offline"}
            and is_valid_path_input(cur.path)
        ):
            return (cur.path,)
        return ()

    def _active_paste_destination(self) -> str:
        if self._is_pane_b_active():
            return self.pane_b_dir or ""
        if self.view_mode == "explorer":
            if self.explorer_content_active:
                chit = self._explorer_highlighted_content_hit()
                if chit is not None and is_valid_path_input(chit.folder_path):
                    return chit.folder_path
                return self.explorer_content_root or self.explorer_dir or ""
            if self.explorer_finder_active:
                hit = self._explorer_highlighted_hit()
                if hit is not None and is_valid_path_input(hit.folder_path):
                    return hit.folder_path
                return self.explorer_find_root or self.explorer_dir or ""
            try:
                right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
                insp_focused = self.query_one("#inspector", DossierInspector).has_focus
            except Exception:
                right_focused = False
                insp_focused = False
            if right_focused or (insp_focused and self._explorer_last_focus_pane == "right"):
                return self.explorer_right_listing.path or self.explorer_dir or ""
            return self.explorer_dir or ""
        cur = self.selected_entry()
        if cur is not None and is_valid_path_input(cur.path):
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        return self.root.path if self.root is not None else ""

    def clear_file_clipboard(self, *, announce: bool = True) -> int:
        prev = self._file_clipboard
        count = len(prev[1]) if prev is not None else 0
        self._file_clipboard = None
        self._clipboard_generation += 1
        self._explorer_dossier_sig = None
        if announce and count > 0:
            self.log_event(f"Cleared clipboard ({count} item(s))")
        if self.is_running:
            self.refresh_surfaces()
        return count

    def _stage_file_clipboard(self, mode: FileClipboardMode) -> bool:
        sources = self._collect_transfer_sources()
        if not sources:
            verb_lbl = "copy" if mode == "COPY" else "cut"
            self.log_event(f"Select or mark items before {verb_lbl}", severity="warning")
            return False
        self._file_clipboard = (mode, sources)
        self._clipboard_generation += 1
        self._explorer_dossier_sig = None
        if len(sources) == 1:
            sample = _single_line(Path(sources[0]).name or sources[0])
            self.log_event(f"Clipboard {mode}: {sample} · press v / Ctrl+V to paste")
        else:
            self.log_event(f"Clipboard {mode}: {len(sources)} item(s) · press v / Ctrl+V to paste")
        if self.is_running:
            self.refresh_surfaces()
        return True

    def _apply_transfer_outcome(
        self,
        outcome: OperationOutcome,
        *,
        clipboard_generation: int | None = None,
    ) -> None:
        if outcome.verb == "MOVE":
            for src, _dst in outcome.succeeded:
                self.marked.discard(src)
            if (
                clipboard_generation is not None
                and self._file_clipboard is not None
                and self._file_clipboard[0] == "CUT"
                and clipboard_generation == self._clipboard_generation
            ):
                done_raw = {src for src, _dst in outcome.succeeded}
                done_keys = {_safe_norm_key(src) for src, _dst in outcome.succeeded} - {""}
                if done_raw or done_keys:
                    remaining = tuple(
                        p
                        for p in self._file_clipboard[1]
                        if p not in done_raw and _safe_norm_key(p) not in done_keys
                    )
                    if remaining:
                        self._file_clipboard = ("CUT", remaining)
                    else:
                        self._file_clipboard = None
                        self._clipboard_generation += 1
                    self._explorer_dossier_sig = None

        ok_n = len(outcome.succeeded)
        sk_n = len(outcome.skipped)
        fail_n = len(outcome.failed)
        if ok_n and outcome.destination_dir:
            try:
                self.bookmarks.record_destination(outcome.destination_dir, group=self.active_group)
            except Exception:
                pass
        sev = "error" if fail_n else ("warning" if (sk_n or outcome.cancelled) else "information")
        detail = f"{outcome.verb} finished · {ok_n} ok · {sk_n} skipped · {fail_n} failed"
        if outcome.cancelled:
            detail += " (cancelled)"
        elif fail_n:
            detail += f" ({_single_line(str(outcome.failed[0][1]))})"
        self.log_event(detail, severity=sev)
        if self.is_running:
            if ok_n:
                self.action_rescan()
            else:
                self.refresh_surfaces()

    def action_copy_op(self, *, allow_input_focus: bool = False) -> None:
        if self._clipboard_shortcut_blocked(allow_input_focus=allow_input_focus):
            return
        self._stage_file_clipboard("COPY")

    def action_cut_op(self, *, allow_input_focus: bool = False) -> None:
        if self._clipboard_shortcut_blocked(allow_input_focus=allow_input_focus):
            return
        self._stage_file_clipboard("CUT")

    def action_move_op(self, *, allow_input_focus: bool = False) -> None:
        self.action_cut_op(allow_input_focus=allow_input_focus)

    def action_paste_op(self, *, allow_input_focus: bool = False) -> None:
        if self._clipboard_shortcut_blocked(allow_input_focus=allow_input_focus):
            return
        if self._file_clipboard is None:
            self.log_event("File clipboard is empty · press c (Copy) or m (Cut) first", severity="warning")
            return
        if self._paste_in_flight:
            self.log_event("Paste already in progress · wait for it to finish", severity="warning")
            return

        mode, sources = self._file_clipboard
        if not sources:
            self.log_event("File clipboard is empty · press c (Copy) or m (Cut) first", severity="warning")
            return

        dest = self._active_paste_destination()
        transfer_verb = "MOVE" if mode == "CUT" else "COPY"
        clip_gen = self._clipboard_generation
        plan = plan_transfer(transfer_verb, list(sources), dest, policy="keep_both")

        needs_review = bool(
            plan.destination_error
            or plan.blocked_count > 0
            or plan.collision_count > 0
            or bool(plan.space_warning)
            or not plan.can_commit
        )
        if needs_review:
            def _on_done(outcome: OperationOutcome | None) -> None:
                if outcome is None:
                    self.log_event(f"{transfer_verb} cancelled · no files changed")
                    return
                self._apply_transfer_outcome(outcome, clipboard_generation=clip_gen)

            self.push_screen(
                OperationReviewModal(transfer_verb, list(sources), dest),
                _on_done,
            )
            return

        self._paste_in_flight = True
        cancel_ev = threading.Event()
        self._paste_cancel = cancel_ev
        dest_label = _single_line(Path(dest).name or dest)
        self.log_event(f"{transfer_verb} {len(plan.items)} item(s) → {dest_label}…")

        def _worker() -> None:
            try:
                outcome = execute_transfer(plan, cancel_event=cancel_ev)
            except Exception as exc:
                outcome = OperationOutcome(
                    verb=transfer_verb,
                    destination_dir=plan.destination_dir or dest,
                    succeeded=(),
                    skipped=(),
                    failed=((dest or (sources[0] if sources else ""), str(exc)),),
                    cancelled=cancel_ev.is_set(),
                )
            try:
                self.post_message(
                    PasteFinishedMessage(
                        transfer_verb,
                        plan.destination_dir or dest,
                        outcome,
                        clip_gen,
                    )
                )
            except RuntimeError:
                pass

        try:
            self.run_worker(
                _worker,
                thread=True,
                exclusive=False,
                name="clipboard-paste",
                group="folio-paste",
            )
        except Exception as exc:
            self._paste_in_flight = False
            self._paste_cancel = None
            self.log_event(
                f"{transfer_verb} failed to start · {_single_line(str(exc))}",
                severity="error",
            )

    def on_paste_finished_message(self, message: PasteFinishedMessage) -> None:
        self._paste_in_flight = False
        self._paste_cancel = None
        self._apply_transfer_outcome(
            message.outcome,
            clipboard_generation=message.clipboard_generation,
        )

    def action_zip_op(self) -> None:
        sources = self.marked.sorted_paths()
        cur = self.selected_entry()

        # Empty marked queue + selected .zip file -> safe extract modal
        if not sources and cur is not None and cur.kind == "file" and Path(cur.path).suffix.lower() == ".zip":
            if self.dual_open:
                opp = self._default_destination()
                default_extract = str(Path(opp) / Path(cur.path).stem) if opp else str(Path(cur.path).parent / Path(cur.path).stem)
            else:
                default_extract = str(Path(cur.path).parent / Path(cur.path).stem)

            def _on_extract(outcome: ExtractOutcome | None) -> None:
                if outcome is None:
                    self.log_event("Extract cancelled · no files written")
                    return
                ok_n = len(outcome.extracted)
                sk_n = len(outcome.skipped)
                fail_n = len(outcome.failed)
                sev = "error" if fail_n else ("warning" if (sk_n or outcome.cancelled) else "information")
                detail = f"EXTRACT finished · {ok_n} ok · {sk_n} skipped · {fail_n} failed"
                if outcome.cancelled:
                    detail += " (cancelled)"
                elif fail_n:
                    detail += f" ({outcome.failed[0][1]})"
                self.log_event(detail, severity=sev)
                if ok_n:
                    self.action_rescan()
                else:
                    self.refresh_surfaces()

            self.push_screen(ZipExtractModal(cur.path, default_extract), _on_extract)
            return

        if not sources and cur is not None:
            sources = [cur.path]
        if not sources:
            self.log_event("Select or mark items before zipping", severity="warning")
            return

        if len(sources) == 1:
            base_stem = Path(sources[0]).stem or Path(sources[0]).name or "archive"
        elif self._is_pane_b_active() and self.pane_b_dir:
            base_stem = (Path(self.pane_b_dir).name or "folio_pack") + "_pack"
        else:
            base_stem = (self.root.name if self.root is not None else "folio_pack") + "_pack"
        default_name = f"{base_stem}.zip"
        if self.dual_open:
            default_dest = self._default_destination()
        else:
            default_dest = (
                str(Path(cur.path).parent)
                if (cur is not None and cur.kind == "file")
                else (self.root.path if self.root is not None else self._default_destination())
            )

        def _on_zip(outcome: ZipOutcome | None) -> None:
            if outcome is None:
                self.log_event("Zip cancelled · no archive created")
                return
            if outcome.error:
                self.log_event(f"ZIP failed · {outcome.error}", severity="error")
                return
            if outcome.cancelled:
                self.log_event("ZIP cancelled · temp archive discarded", severity="warning")
                return
            if outcome.skipped:
                self.log_event(f"ZIP skipped · {Path(outcome.archive_path).name} already exists", severity="warning")
                return
            if outcome.destination_dir and (self.root is None or norm_key(outcome.destination_dir) != norm_key(self.root.path)):
                try:
                    self.bookmarks.record_destination(outcome.destination_dir, group=self.active_group)
                except Exception:
                    pass
            self.log_event(
                f"ZIP created · {Path(outcome.archive_path).name} ({outcome.files_added} file(s) · {fmt_bytes(outcome.compressed_bytes)})"
            )
            self.action_rescan()

        self.push_screen(ZipCreateModal(sources, default_name, default_dest), _on_zip)

    def action_trash_op(self) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        sources = self.marked.sorted_paths()
        if not sources:
            cur = self.selected_entry()
            if cur is not None and not self._is_active_workbench_root(cur):
                if (
                    not self._is_pane_b_active()
                    and self.view_mode == "explorer"
                    and not self.explorer_drawer_active
                    and self.explorer_dir
                    and norm_key(cur.path) == norm_key(self.explorer_dir)
                ):
                    self.log_event("Select a file or subfolder to delete (Tab -> Files pane)", severity="warning")
                    return
                sources = [cur.path]
        if not sources:
            self.log_event("Select a file/subfolder or mark items before deleting", severity="warning")
            return
        if self.view_mode == "workbench" and self.root is not None and not self._is_pane_b_active():
            root_key = norm_key(self.root.path)
            if any(norm_key(p) == root_key for p in sources):
                self.log_event("Refusing to trash the active workspace root directly", severity="error")
                return
        if self._is_pane_b_active() and self.pane_b_dir:
            b_key = norm_key(self.pane_b_dir)
            if any(norm_key(p) == b_key for p in sources):
                self.log_event("Refusing to trash Pane B's active directory directly", severity="error")
                return

        def _on_trash(outcome: TrashOutcome | None) -> None:
            if outcome is None:
                self.log_event("Trash cancelled · no files moved")
                return
            for p in outcome.trashed:
                self.marked.discard(p)
            ok_n = len(outcome.trashed)
            fail_n = len(outcome.failed)
            sev = "error" if fail_n else "information"
            detail = f"TRASH ({outcome.backend}) · {ok_n} moved · {fail_n} failed"
            if fail_n:
                detail += f" ({outcome.failed[0][1]})"
            self.log_event(detail, severity=sev)
            if ok_n:
                self.action_rescan()
            else:
                self.refresh_surfaces()

        self.push_screen(TrashConfirmModal(sources), _on_trash)

    def action_rename_item(self) -> None:
        cur = self.selected_entry()
        if cur is None or self._is_active_workbench_root(cur):
            self.log_event("Select a file or subfolder to rename", severity="warning")
            return

        def _on_name(new_name: str | None) -> None:
            if not new_name:
                return
            try:
                new_path = safe_rename(cur.path, new_name)
            except FileOpError as exc:
                self.log_event(str(exc), severity="error")
            else:
                if self.marked.contains(cur.path):
                    self.marked.discard(cur.path)
                self.log_event(f"Renamed {cur.name} -> {new_path.name}")
                if self._is_pane_b_active():
                    self.pane_b_refresh(preserve_path=str(new_path), refresh=False)
                self.action_rescan()

        self.push_screen(
            NamePromptModal("RENAME ITEM", f"Parent: {Path(cur.path).parent}", initial=cur.name, submit_label="Rename"),
            _on_name,
        )

    def _target_parent_for_create(self, *, kind: str) -> str | None:
        if self._is_pane_b_active():
            return self.pane_b_dir or None
        if self.view_mode == "explorer":
            if self.explorer_content_active:
                chit = self._explorer_highlighted_content_hit()
                if chit is not None:
                    return chit.folder_path
            if self.explorer_finder_active:
                hit = self._explorer_highlighted_hit()
                if hit is not None:
                    return hit.folder_path
                return self.explorer_find_root or self.explorer_dir or None
            if kind == "file":
                return self.explorer_right_listing.path or self.explorer_dir or None
            try:
                right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
            except Exception:
                right_focused = False
            if right_focused and self.explorer_right_listing.path:
                return self.explorer_right_listing.path
            return self.explorer_dir or None
        cur = self.selected_entry()
        if cur is not None:
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        if self.root is not None:
            return self.root.path
        return None

    def action_new_file(self) -> None:
        if self._has_active_content_matches_for_nav():
            self.action_next_content_match()
            return
        parent = self._target_parent_for_create(kind="file")
        if not parent:
            self.log_event("Open a folder first", severity="warning")
            return

        def _on_name(file_name: str | None) -> None:
            if not file_name:
                return
            try:
                created = safe_create_file(parent, file_name)
            except FileOpError as exc:
                self.log_event(str(exc), severity="error")
            else:
                self.log_event(f"Created file {created.name}")
                if self._is_pane_b_active():
                    self.pane_b_refresh(preserve_path=str(created), refresh=True)
                    pane_a = self._pane_a_dir()
                    if pane_a and norm_key(parent).startswith(norm_key(pane_a)):
                        self.action_rescan()
                elif self.view_mode == "explorer":
                    self._explorer_folder_cache.clear()
                    self._explorer_dossier_sig = None
                    if not self.explorer_drawer_active:
                        self._explorer_sync_right_listing(preserve_file=str(created))
                        if self.dual_open and self.pane_b_dir:
                            self.pane_b_refresh(refresh=False)
                        self.refresh_surfaces()
                    else:
                        self.action_rescan()
                else:
                    self.expanded.add(norm_key(parent))
                    self._pending_workbench_select_path = str(created)
                    self.action_rescan()

        self.push_screen(
            NamePromptModal(
                "NEW FILE (EXACT EXTENSION)",
                f"Create inside: {parent}\nExact literal filename & extension (never appends .txt).",
                initial="",
                submit_label="Create",
                placeholder="e.g. notes.md, script.ps1, .env, Makefile",
            ),
            _on_name,
        )

    def _insert_workbench_created_entry(self, parent_dir: str, created: Path) -> bool:
        if self.root is None:
            return False
        parent_key = _safe_norm_key(parent_dir)
        created_str = str(created)
        created_key = _safe_norm_key(created_str)
        if not parent_key or not created_key:
            return False
        root_key = _safe_norm_key(self.root.path)
        parent_node = self.root if parent_key == root_key else self.nodes_by_key.get(parent_key)
        if parent_node is None or parent_node.kind != "folder":
            return False

        st = safe_stat(created_str, follow_symlinks=False)
        existing = self.nodes_by_key.get(created_key)
        if existing is not None and existing.kind == "folder":
            entry = existing
            entry.name = created.name
            entry.path = created_str
            entry.filetype = "Folder"
            entry.state = "fresh"
            entry.has_complete = True
            if st is not None:
                entry.modified = st.st_mtime
                entry.created = st.st_ctime
        else:
            entry = Entry(
                uid=created_key,
                name=created.name,
                kind="folder",
                path=created_str,
                files=0,
                size=0,
                modified=st.st_mtime if st is not None else None,
                created=st.st_ctime if st is not None else None,
                filetype="Folder",
                state="fresh",
                has_complete=True,
                scan_generation=self.scan_generation,
            )

        self.nodes_by_key[created_key] = entry
        self.parents_by_key[created_key] = parent_node.uid
        if not any(_safe_norm_key(c.path) == created_key for c in parent_node.children):
            parent_node.children.append(entry)

        anc: str | None = parent_node.uid
        while anc is not None:
            self.expanded.add(anc)
            anc = self.parents_by_key.get(anc)

        self._pending_workbench_select_path = created_str
        try:
            tree = self.query_one("#tree", FolioTree)
        except Exception:
            return True
        prev_uid = tree.current_entry().uid if tree.current_entry() is not None else None
        tree.rebuild(preserve=False)
        found_idx = next(
            (
                i
                for i, (row_entry, _depth, _sib_max) in enumerate(tree.rows)
                if _safe_norm_key(row_entry.path) == created_key
            ),
            None,
        )
        if found_idx is not None:
            tree.cursor = found_idx
        else:
            if prev_uid is not None and tree.rows:
                tree.cursor = next(
                    (i for i, (row_entry, _depth, _sib_max) in enumerate(tree.rows) if row_entry.uid == prev_uid),
                    min(tree.cursor, len(tree.rows) - 1),
                )
            if self.filter_query.strip() or self.content_search_active:
                self.log_event(
                    f"Created folder {created.name} (hidden by active filter/search · Esc to view)",
                    severity="warning",
                )
        if self.is_running:
            self.refresh_surfaces()
        return True

    def action_new_folder(self, force_create: bool = False) -> None:
        if self.is_running and isinstance(self.screen, ModalScreen):
            return
        if (not force_create) and self._has_active_content_matches_for_nav():
            self.action_prev_content_match()
            return
        parent = self._target_parent_for_create(kind="folder")
        if not parent:
            self.log_event("Open a folder first", severity="warning")
            return

        def _on_name(folder_name: str | None) -> None:
            if not folder_name:
                return
            try:
                created = safe_create_folder(parent, folder_name)
            except FileOpError as exc:
                self.log_event(str(exc), severity="error")
                return
            self.log_event(f"Created folder {created.name}")
            if self._is_pane_b_active():
                self._pane_b_folder_cache.clear()
                self.pane_b_refresh(preserve_path=str(created), refresh=True)
                if self.view_mode == "explorer":
                    parent_key = _safe_norm_key(parent)
                    pane_a_keys = {
                        _safe_norm_key(p)
                        for p in (
                            self.explorer_dir,
                            self.explorer_parent_dir or "",
                            self.explorer_right_listing.path,
                        )
                        if p
                    } - {""}
                    if parent_key and parent_key in pane_a_keys:
                        self._explorer_folder_cache.clear()
                        self._explorer_dossier_sig = None
                        self._apply_quiet_fs_changes([parent], reason="create")
                elif self.root is not None and _paths_overlap(parent, self.root.path):
                    self._insert_workbench_created_entry(parent, created)
                    self.action_rescan(force=True)
            elif self.view_mode == "explorer":
                self._explorer_folder_cache.clear()
                self._explorer_dossier_sig = None
                if (
                    self.dual_open
                    and self.pane_b_dir
                    and _safe_norm_key(parent) == _safe_norm_key(self.pane_b_dir)
                ):
                    self._pane_b_folder_cache.clear()
                    self.pane_b_refresh(refresh=False)
                if not self.explorer_drawer_active:
                    self._explorer_load_dir(parent, select_child=str(created), refresh=True)
                    try:
                        self.query_one("#explorer-center", MillerCurrentPane).focus()
                    except Exception:
                        pass
                else:
                    self.action_rescan(force=True)
            else:
                inserted = self._insert_workbench_created_entry(parent, created)
                if not inserted:
                    self.expanded.add(_safe_norm_key(parent))
                    self._pending_workbench_select_path = str(created)
                self.action_rescan(force=True)

        self.push_screen(
            NamePromptModal(
                "NEW FOLDER",
                f"Create inside: {parent}",
                initial="",
                submit_label="Create",
                placeholder="Folder name",
            ),
            _on_name,
        )

    def action_clear_marks(self) -> None:
        self._explorer_clear_visual()
        self._pane_b_clear_visual()
        try:
            self.query_one("#tree", FolioTree).clear_visual_mode()
        except Exception:
            pass
        cleared = self.marked.clear()
        self.log_event(f"Cleared {cleared} marked item(s)")
        self.refresh_surfaces()

    def action_rescan(self, force: bool = True) -> None:
        self._cancel_fs_watch_worker()
        self._fs_watch_snapshots.clear()
        self.health_cache.invalidate()
        self._explorer_folder_cache.clear()
        self._pane_b_folder_cache.clear()
        self._preview_cache.clear()
        self._cancel_explorer_preview()
        self._cancel_plugin_dossier_worker()
        self._plugin_dossier_cache.clear()
        self._logged_plugin_diag_keys.clear()
        self._active_plugin_match_memo = None
        self._dispatch_pin_health_refresh()
        self._dispatch_places_refresh()
        self._refresh_clipboard_jump_path()
        if self.explorer_is_places_rail_active():
            self._sync_places_cursor(self.explorer_places_rail_items())
        if self.dual_open and self.pane_b_dir:
            self.pane_b_refresh(refresh=False)
        if self.view_mode == "explorer":
            if not self.explorer_dir:
                if self.dual_open:
                    self.refresh_surfaces()
                self._dispatch_fs_watch_poll(reason="seed")
                return
            prev_last_focus = self._explorer_last_focus_pane
            prev_right_idx = self.explorer_right_cursor
            cur_fl = self._explorer_highlighted_file()
            keep_file = cur_fl.path if cur_fl is not None else ""  # type: ignore[attr-defined]
            sub = self._explorer_highlighted_folder()
            self._explorer_load_dir(
                self.explorer_dir,
                select_child=sub.path if sub else "",
                refresh=False,
                preserve_file=keep_file,
                seed_watch=False,
            )
            self._explorer_last_focus_pane = prev_last_focus
            if not self.explorer_drawer_active and self.explorer_right_listing.files:
                if keep_file:
                    want = _safe_norm_key(keep_file)
                    found_fl = next(
                        (
                            i
                            for i, fl in enumerate(self.explorer_right_listing.files)
                            if _safe_norm_key(fl.path) == want
                        ),
                        None,
                    )
                    if found_fl is not None:
                        self.explorer_right_cursor = found_fl
                    else:
                        self.explorer_right_cursor = max(0, min(prev_right_idx, len(self.explorer_right_listing.files) - 1))
                else:
                    self.explorer_right_cursor = max(0, min(prev_right_idx, len(self.explorer_right_listing.files) - 1))
            self.refresh_surfaces()
            if self.explorer_content_active and self.explorer_content_query:
                self._start_explorer_content_search(self.explorer_content_query)
            elif self.explorer_finder_active and self.explorer_find_query:
                self._start_explorer_find(self.explorer_find_query)
            else:
                self.log_event(f"Refreshed {self.explorer_dir}")
            self._dispatch_fs_watch_poll(reason="seed")
            return
        if self.root is None:
            if self.dual_open:
                self.refresh_surfaces()
                self._dispatch_fs_watch_poll(reason="seed")
                return
            self.log_event("Open a folder before rescanning", severity="warning")
            return
        if self.scan_running:
            if not force:
                self.prioritize_selection()
                if self.dual_open:
                    self.refresh_surfaces()
                self.log_event("Scan running · prioritized current branch")
                self._dispatch_fs_watch_poll(reason="seed")
                return
            if self.active_scanner is not None:
                self.active_scanner.cancel()
            self.active_scanner = None
            self.scan_running = False
        self.scan_generation += 1
        self.scan_running = True
        self.scan_dirs = 0
        self.scan_found = 1
        self.scan_issues = 0
        for node in self.nodes_by_key.values():
            if node.kind == "folder":
                node.state = "stale" if node.has_complete else "partial"
                node.issue = ""
        self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        self.log_event("Rescanning folder · keeping previous totals until updated")
        if hasattr(self, "event_log"):
            self.event_log.set_live_telemetry("SCAN", 0, _single_line(Path(self.root.path).name or self.root.path), sample=0.0)
        self._start_scanner(self.root.path)
        self._dispatch_fs_watch_poll(reason="seed")

    def action_cycle_sort(self) -> None:
        if self._is_pane_b_active():
            self.pane_b_cycle_sort()
            return
        if self.view_mode == "explorer":
            if self.explorer_content_active:
                self.log_event("Content matches are ordered by discovery · press Esc to return to folder sort")
                return
            if self.explorer_finder_active:
                self.explorer_cycle_find_sort()
                return
            try:
                right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
                insp_focused = self.query_one("#inspector", DossierInspector).has_focus
            except Exception:
                right_focused = False
                insp_focused = False
            if right_focused or (insp_focused and self._explorer_last_focus_pane == "right"):
                self.explorer_cycle_file_sort()
            else:
                self.explorer_cycle_folder_sort()
            return
        idx = SORT_MODES.index(self.sort_mode) if self.sort_mode in SORT_MODES else -1
        self.sort_mode = SORT_MODES[(idx + 1) % len(SORT_MODES)]
        self._save_pref("sort_mode", self.sort_mode)
        self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        self.log_event(f"Order: {SORT_LABELS[self.sort_mode]}")

    def action_cycle_other_explorer_sort(self) -> None:
        if self.view_mode != "explorer":
            return
        if self.explorer_content_active:
            self.log_event("Content matches are ordered by discovery · press Esc to return to folder sort")
            return
        if self.explorer_finder_active:
            self.explorer_cycle_find_sort()
            return
        try:
            right_focused = self.query_one("#explorer-right", ExplorerFilesFinderPane).has_focus
        except Exception:
            right_focused = False
        if right_focused:
            self.explorer_cycle_folder_sort()
        else:
            self.explorer_cycle_file_sort()

    def action_cycle_bars(self) -> None:
        idx = BAR_FORMS.index(self.bar_form)
        self.bar_form = BAR_FORMS[(idx + 1) % len(BAR_FORMS)]
        self._save_pref("bar_form", self.bar_form)
        self.refresh_surfaces()
        self.log_event(f"Bar style: {self.bar_form.upper()}")

    def _sync_polarity_classes(self) -> None:
        _lang, mode = parse_palette_key(self.palette_name)
        try:
            self.screen.set_class(mode == "hc", "hc-mode")
        except Exception:
            pass

    def _apply_palette_selection(self, key: str, *, verb: str = "Palette") -> None:
        self.palette_name = key
        self._save_pref("palette", self.palette_name)
        self.theme = self.palette_name
        self._sync_polarity_classes()
        self.event_log.retheme()
        self._explorer_dossier_sig = None
        self.refresh_surfaces()
        p = PALETTES[self.palette_name]
        self.log_event(f"{verb}: {p.label} · {p.note}")

    def action_cycle_palette(self) -> None:
        self._apply_palette_selection(next_language_key(self.palette_name), verb="Palette")

    def action_cycle_polarity(self) -> None:
        self._apply_palette_selection(next_polarity_key(self.palette_name), verb="Polarity")

    def action_cycle_layout_mode(self) -> None:
        idx = LAYOUT_MODES.index(self.layout_mode)
        self.layout_mode = LAYOUT_MODES[(idx + 1) % len(LAYOUT_MODES)]
        self._save_pref("layout_mode", self.layout_mode)
        self.refresh_surfaces()
        w = self.size.width or 0
        if self.layout_mode == "big" and w < BIG_SCREEN_MIN_WIDTH:
            self.log_event(
                f"Layout: BIG saved (needs >={BIG_SCREEN_MIN_WIDTH} cols, currently {w})",
                severity="warning",
            )
        else:
            active_tag = "COCKPIT" if self.is_cockpit_open else ("BIG" if self.is_big_screen else "STANDARD")
            self.log_event(f"Layout mode: {self.layout_mode.upper()} (active: {active_tag})")

    # --- Built-in Bash Terminal Drawer & Shell Mode (inc-6) ---

    def _active_bash_dir(self) -> str:
        """Resolve active pane directory (never a highlighted child folder) for Bash drawer seeding."""
        if self._is_pane_b_active() and self.pane_b_dir:
            return self.pane_b_dir
        if self.view_mode == "explorer" and self.explorer_dir:
            return self.explorer_dir
        if self.root is not None and self.root.path:
            return self.root.path
        return _safe_cwd()

    def _is_widget_visible_focusable(self, widget_id: str) -> object | None:
        if not widget_id:
            return None
        try:
            widget = self.query_one(f"#{widget_id}")
        except Exception:
            return None
        if not getattr(widget, "can_focus", False):
            return None
        node = widget
        while node is not None and node is not self.screen:
            if hasattr(node, "has_class") and node.has_class("hidden"):
                return None
            if getattr(node, "display", True) is False:
                return None
            node = getattr(node, "parent", None)
        return widget

    def _restore_bash_prev_focus(self) -> None:
        prev = self._is_widget_visible_focusable(self._bash_prev_focus_id)
        if prev is not None:
            prev.focus()  # type: ignore[attr-defined]
            return
        if self._is_pane_b_active():
            self.query_one("#pane-b", SecondaryFolderPane).focus()
        elif self.view_mode == "explorer":
            target = "#explorer-right" if self.explorer_drawer_active else "#explorer-center"
            self.query_one(target).focus()
        else:
            self.query_one("#tree", FolioTree).focus()

    def _close_bash_drawer(self) -> None:
        self.bash_drawer_open = False
        self.refresh_surfaces()
        self._restore_bash_prev_focus()
        self.refresh_key_legend()

    def action_toggle_bash_drawer(self, allow_in_input: bool = True) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if not allow_in_input and isinstance(self.focused, Input):
            return
        if self.bash_drawer_open:
            self._close_bash_drawer()
            return
        fid = getattr(self.focused, "id", "") if self.focused is not None else ""
        if fid and fid not in {"bash-drawer", "bash-input", "bash-log"}:
            self._bash_prev_focus_id = fid
        active_dir = self._active_bash_dir()
        if active_dir:
            self.bash_cwd = active_dir
        self.bash_drawer_open = True
        self.refresh_surfaces()
        try:
            self.query_one("#bash-input", Input).focus()
        except Exception:
            pass
        self.refresh_key_legend()

    def submit_bash_drawer_command(self, raw_cmd: str) -> None:
        cleaned = raw_cmd.strip()
        if not cleaned:
            return
        if self.bash_backend is None:
            msg = "Bash not found on this host (install Git Bash or WSL, or press Alt+B for PowerShell mode)"
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.append_output(msg)
            self.log_event(msg, severity="warning")
            return

        cur = self.selected_entry()
        start_cwd = self.bash_cwd or self._active_bash_dir()
        sel_path = cur.path if cur is not None else start_cwd
        marked = tuple(self.marked.sorted_paths())
        try:
            expanded = expand_bash_placeholders(
                cleaned,
                path=sel_path,
                dir_path=start_cwd,
                marked=marked,
                backend_kind=self.bash_backend.kind,
            )
        except ValueError as exc:
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.append_output(f"[error] {exc}")
            self.log_event(str(exc), severity="error")
            return

        try:
            self.bookmarks.record_command(cleaned)
        except (BookmarkStorageError, OSError):
            pass

        if hasattr(self, "bash_drawer"):
            self.bash_drawer.append_output(f"$ {cleaned}", is_command_echo=True)

        if self.bash_running:
            self.bash_runner.cancel(up_to_generation=self.bash_generation)

        self.bash_generation += 1
        gen = self.bash_generation
        self.bash_cwd = start_cwd
        self.bash_running = True
        self.bash_last_exit = None
        backend = self.bash_backend

        if hasattr(self, "bash_drawer"):
            self.bash_drawer.refresh_header(
                backend,
                start_cwd,
                running=True,
                last_exit=None,
                shell_pref=self.command_shell_pref,
            )

        def _on_output(g: int, chunk: str) -> None:
            try:
                self.call_from_thread(self.post_message, BashOutputMessage(g, chunk))
            except RuntimeError:
                pass

        def _on_finish(result: BashRunResult) -> None:
            try:
                self.call_from_thread(self.post_message, BashFinishedMessage(result))
            except RuntimeError:
                pass

        def _worker() -> None:
            self.bash_runner.run_command(
                backend,
                expanded,
                start_cwd,
                gen,
                on_output=_on_output,
                on_finish=_on_finish,
            )

        threading.Thread(target=_worker, name=f"folio-bash-{gen}", daemon=True).start()

    def on_bash_output_message(self, message: BashOutputMessage) -> None:
        if message.generation != self.bash_generation:
            return
        if hasattr(self, "bash_drawer"):
            self.bash_drawer.append_output(message.text)

    def on_bash_finished_message(self, message: BashFinishedMessage) -> None:
        res = message.result
        if res.generation != self.bash_generation:
            return
        self.bash_running = False
        self.bash_last_exit = res.returncode
        if res.error:
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.append_output(f"[error] {res.error}")
            self.log_event(f"Bash error: {res.error}", severity="error")

        new_cwd = res.cwd or self.bash_cwd
        if new_cwd:
            self.bash_cwd = new_cwd

        try:
            had_bash_focus = getattr(self.focused, "id", "") == "bash-input"
        except Exception:
            had_bash_focus = False
        if (
            new_cwd
            and _safe_norm_key(new_cwd) != _safe_norm_key(res.start_cwd)
            and self.health_cache.get(new_cwd) not in {"denied", "offline"}
            and safe_is_dir(new_cwd)
        ):
            synced = False
            if self._is_pane_b_active():
                if _safe_norm_key(new_cwd) != _safe_norm_key(self.pane_b_dir):
                    self.pane_b_load_dir(new_cwd, refresh=True)
                    synced = True
            elif self.view_mode == "explorer":
                if _safe_norm_key(new_cwd) != _safe_norm_key(self.explorer_dir):
                    self._explorer_load_dir(new_cwd, refresh=True)
                    synced = True
            if synced and had_bash_focus:
                try:
                    self.query_one("#bash-input", Input).focus()
                except Exception:
                    pass

        if not res.cancelled:
            force_paths = [p for p in (res.start_cwd, new_cwd) if p]
            self._dispatch_fs_watch_poll(reason="bash", force_paths=force_paths)

        if hasattr(self, "bash_drawer"):
            self.bash_drawer.refresh_header(
                self.bash_backend,
                self.bash_cwd or self._active_bash_dir(),
                running=False,
                last_exit=self.bash_last_exit,
                shell_pref=self.command_shell_pref,
            )

    def action_bash_cancel(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.bash_running:
            gen = self.bash_generation
            self.bash_generation += 1
            self.bash_runner.cancel(up_to_generation=gen)
            self.bash_running = False
            self.bash_last_exit = 130
            if hasattr(self, "bash_drawer"):
                self.bash_drawer.append_output("^C [cancelled]")
                self.bash_drawer.refresh_header(
                    self.bash_backend,
                    self.bash_cwd or self._active_bash_dir(),
                    running=False,
                    last_exit=130,
                    shell_pref=self.command_shell_pref,
                )
            self.log_event("Bash command cancelled (^C)", severity="warning")
            return
        if self.bash_drawer_open and getattr(self.focused, "id", "") == "bash-input":
            try:
                inp = self.query_one("#bash-input", Input)
                with inp.prevent(Input.Changed):
                    inp.value = ""
                if hasattr(self, "bash_drawer"):
                    self.bash_drawer.reset_history_nav()
            except Exception:
                pass

    def action_bash_copy_output(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        text = self.bash_drawer.plain_output_text() if hasattr(self, "bash_drawer") else ""
        if not text.strip():
            self.log_event("Bash drawer has no output to copy", severity="warning")
            return
        try:
            copy_text_to_clipboard(text)
        except (ActionError, OSError) as exc:
            self.log_event(f"Could not copy Bash output ({exc})", severity="error")
            return
        self.log_event(f"Copied {len(text.splitlines())} Bash output line(s) to clipboard")

    def action_open_fullscreen_bash(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.bash_backend is None:
            self.log_event(
                "Bash not found on this host · install Git Bash or WSL for fullscreen Bash",
                severity="warning",
            )
            return
        cand = self.bash_cwd if (self.bash_drawer_open and self.bash_cwd) else self._active_bash_dir()
        launch_cwd = ""
        if cand and self.health_cache.get(cand) not in {"denied", "offline"} and safe_is_dir(cand):
            launch_cwd = cand
        else:
            fallback = _safe_cwd()
            if fallback and safe_is_dir(fallback):
                launch_cwd = fallback
        if not launch_cwd:
            self.log_event("Fullscreen Bash skipped · no accessible working directory", severity="warning")
            return
        try:
            argv = build_interactive_argv(self.bash_backend, cwd=launch_cwd)
        except ValueError as exc:
            self.log_event(str(exc), severity="error")
            return
        self.log_event(f"Launching fullscreen {self.bash_backend.label} in {launch_cwd}…")
        try:
            with self.suspend():
                proc = subprocess.run(argv, cwd=launch_cwd, check=False)
        except (SuspendNotSupported, OSError, ValueError) as exc:
            self.log_event(f"Fullscreen Bash unavailable ({exc})", severity="warning")
            return
        sev = "information" if proc.returncode == 0 else "warning"
        self.log_event(f"Fullscreen {self.bash_backend.label} exited · code {proc.returncode}", severity=sev)
        self.action_rescan()

    def action_toggle_command_shell(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        self.command_shell_pref = "powershell" if self.command_shell_pref == "bash" else "bash"
        try:
            self.bookmarks.set_pref("command_shell", self.command_shell_pref)
        except (BookmarkStorageError, OSError) as exc:
            self.log_event(
                f"Colon command shell: {self.command_shell_pref.upper()} (could not save: {exc})",
                severity="warning",
            )
        else:
            self.log_event(f"Colon command shell: {self.command_shell_pref.upper()}")
        self.refresh_surfaces()

    def action_toggle_log(self) -> None:
        if self.bash_drawer_open:
            self.log_event("Close Bash drawer (Esc / Ctrl+T) before toggling Cockpit / Event Log")
            return
        if (not self.dual_open) and self.is_big_screen and (self.size.height or 0) >= COCKPIT_MIN_HEIGHT:
            self.cockpit_console_open = not self.cockpit_console_open
            self.refresh_surfaces()
            state_msg = "Cockpit console expanded" if self.cockpit_console_open else "Cockpit console collapsed (l to restore)"
            self.log_event(state_msg)
            return
        self.log_open = not self.log_open
        self.refresh_surfaces()
        if self.log_open:
            self.event_log.history.focus()
        elif self._is_pane_b_active():
            self.query_one("#pane-b", SecondaryFolderPane).focus()
        elif self.view_mode == "explorer":
            target = "#explorer-right" if self.explorer_drawer_active else "#explorer-center"
            self.query_one(target).focus()
        else:
            self.query_one("#tree", FolioTree).focus()

    def action_help(self) -> None:
        self.push_screen(HelpModal())

    def target_directory_for_cd(self) -> str | None:
        """Resolve the folder path to hand off on Q (selected folder, file's parent, or root)."""
        cur = self.selected_entry()
        if cur is not None:
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        if self._is_pane_b_active() and self.pane_b_dir:
            return self.pane_b_dir
        if self.view_mode == "explorer" and self.explorer_dir:
            return self.explorer_dir
        return self.root.path if self.root is not None else None

    def action_quit_cd(self) -> None:
        target = self.target_directory_for_cd()
        if target and self._cd_file is not None:
            try:
                self._cd_file.parent.mkdir(parents=True, exist_ok=True)
                self._cd_file.write_text(target, encoding="utf-8")
            except OSError as exc:
                self.log_event(f"Could not write cd-file ({exc})", severity="error")
        self.exit(result=target)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="folio", description="Keyboard-first terminal file & folder workbench.")
    parser.add_argument("path", nargs="?", default="", help="Initial folder to open")
    parser.add_argument("--empty", action="store_true", help="Launch with no folder open")
    parser.add_argument("--explore", action="store_true", help="Launch directly in Miller Explorer mode")
    parser.add_argument("--palette", default=None, choices=ALL_PALETTE_NAMES, help="Override saved palette (language or language-mode)")
    parser.add_argument("--bars", default=None, choices=BAR_FORMS, help="Override saved bar style")
    parser.add_argument("--layout", default=None, choices=LAYOUT_MODES, help="Override Big-Screen layout mode")
    parser.add_argument("--no-plugins", action="store_true", help="Disable external folio.plugins discovery")
    parser.add_argument("--cd-file", default="", help="Write target directory on Q (Quit & cd) for shell wrappers")
    parser.add_argument("--ready-file", default="", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    result = FolioApp(
        initial_path=args.path or None,
        empty=args.empty,
        palette_name=args.palette,
        bar_form=args.bars,
        ready_file=args.ready_file,
        cd_file=args.cd_file or None,
        explore=args.explore,
        layout_mode=args.layout,
        no_plugins=args.no_plugins,
    ).run()
    if isinstance(result, str) and result and not args.cd_file:
        print(result)


if __name__ == "__main__":
    main()
