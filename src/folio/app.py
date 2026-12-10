"""FolioApp — Variant B (Folio Rail) layout + Corgi palette wired to real local folders."""
from __future__ import annotations

import argparse
import os
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical
from textual.events import Resize
from textual.message import Message
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, Input, Static

from folio.actions import (
    ActionError,
    copy_text_to_clipboard,
    format_paths_for_clipboard,
    open_file_in_os,
    open_terminal_in_folder,
    reveal_in_file_manager,
)
from folio.bookmarks import ARCHIVE_GROUP, DEFAULT_GROUP, BookmarkStore
from folio.fileops import (
    ExtractOutcome,
    FileOpError,
    OperationOutcome,
    TrashOutcome,
    ZipOutcome,
    safe_create_folder,
    safe_rename,
)
from folio.models import SORT_LABELS, SORT_MODES, Entry, MarkedQueue, clip, fmt_bytes, norm_key
from folio.op_modals import (
    CommandOutputModal,
    FuzzyWorkspaceHubModal,
    HelpModal,
    NamePromptModal,
    OperationReviewModal,
    ToolLauncherModal,
    TrashConfirmModal,
    ZipCreateModal,
    ZipExtractModal,
)
from folio.preview import FilePreview, read_file_preview
from folio.scanner import (
    DirectoryMetadata,
    MetadataScanner,
    ScanFinished,
    ScanUpdate,
    apply_directory_update,
    finalize_scan_tree,
)
from folio.search import FileMatch, SearchResult, apply_match_counts, search_files
from folio.themes import BAR_FORMS, PALETTE_ORDER, PALETTES
from folio.tools import (
    CommandRunResult,
    ToolError,
    ToolSpec,
    ToolTarget,
    build_tool_argv,
    ensure_tools_file,
    run_tool_capture,
    run_tool_detached,
)
from folio.widgets import DossierInspector, EventLog, FolioTree, KeyLegendBar, QuickDock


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
            yield Static(self._title, id="modal-title")
            yield Static(self._help_text, id="modal-help")
            yield Input(value=self._initial, placeholder="/path/to/folder or D:\\Projects\\...", id="folder-path")
            yield Static("", id="modal-error")
            with Horizontal(id="modal-buttons"):
                yield Button(self._submit_label, id="open-btn", variant="primary", compact=True)
                yield Button("esc  Cancel", id="cancel-btn", compact=True)

    def _submit(self) -> None:
        raw = self.query_one("#folder-path", Input).value.strip().strip('"').strip("'")
        err = self.query_one("#modal-error", Static)
        if not raw:
            err.update("Enter a folder path.")
            return
        candidate = Path(raw).expanduser()
        if not candidate.exists() or not candidate.is_dir():
            err.update(f"Folder not found: {raw}")
            return
        self.dismiss(str(candidate.resolve()))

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
        return [
            ("Open local folder (a)", "Scan a folder into the workbench", app.action_add_folder),
            ("Go up to parent folder (Backspace / u)", "Navigate up one directory level (..)", app.action_parent_folder),
            ("Workspace Hub — all groups & frecency (Ctrl+O)", "Fuzzy search, archive/restore, filter #group", app.action_quick_jump),
            ("Switch active group ([ / ])", f"Current group: {app.active_group}", app.action_next_group),
            ("Assign folder to group (Ctrl+G)", "Organize current or selected folder into a named group", app.action_assign_group),
            ("Rename folder group", f"Rename group '{app.active_group}' across pins & destinations", app.action_rename_group),
            ("Delete folder group (migrate to General)", f"Delete '{app.active_group}' and keep all folders in General", app.action_delete_group),
            ("Pin / unpin folder (p)", f"Toggle folder in group '{app.active_group}' [1]-[9]", app.action_pin_toggle),
            ("Instant filename filter (/)", "Focus instant filename/path filter", app.action_focus_filter),
            ("Content search (Ctrl+F)", "Search text, binary ASCII/UTF-16LE, and OOXML files", app.action_content_search),
            ("Copy selected or marked path(s) (y)", "Write full paths to OS clipboard", app.action_copy_path),
            ("Open file with OS default app (e)", "Launch selected item via OS handler", app.action_open_os),
            ("Reveal in Explorer / file manager (x)", "Open folder or select file in OS FM", app.action_reveal_fm),
            ("Open terminal here (!)", "Spawn a terminal in the selected folder", app.action_open_shell),
            ("Send to / Run tool or PowerShell script (s)", "Run tools.json entries or '> alias' on selection", app.action_send_to_tool),
            ("Run ad-hoc PowerShell command (:)", "Type any $PROFILE alias or inline {path}/{marked} command", app.action_adhoc_pwsh),
            ("Copy marked / selected (c)", "Open pre-flight Copy review dialog", app.action_copy_op),
            ("Move marked / selected (m)", "Open pre-flight Move review dialog", app.action_move_op),
            ("Zip marked / Extract .zip (z)", "Bundle items into .zip or safely extract selected .zip", app.action_zip_op),
            ("Move to OS Trash / Recycle Bin (D)", "Reversible OS trash with pre-flight confirmation", app.action_trash_op),
            ("Rename selected item (R)", "Safely rename file or folder in place", app.action_rename_item),
            ("New folder (N)", "Create a new subfolder in active location", app.action_new_folder),
            ("Rescan current folder (r)", "Refresh filesystem metadata", app.action_rescan),
            ("Cycle sort order (o)", f"Current: {SORT_LABELS.get(app.sort_mode, 'NAME A-Z')}", app.action_cycle_sort),
            ("Cycle bar style (b)", f"Current: {app.bar_form.upper()} (block/braille/line)", app.action_cycle_bars),
            ("Cycle palette (t)", f"Current: {PALETTES[app.palette_name].label}", app.action_cycle_palette),
            ("Clear marked queue (X)", f"{app.marked.count} item(s) marked", app.action_clear_marks),
            ("Toggle event log (l)", "Expand or collapse bounded event history", app.action_toggle_log),
            ("Keymap help (?)", "Show all keyboard shortcuts", app.action_help),
            ("Quit & cd to selected folder (Q)", "Exit folio and hand off selected directory to shell wrapper", app.action_quit_cd),
        ]

    async def discover(self) -> Hits:
        for title, help_text, cb in self._items():
            yield DiscoveryHit(title, cb, help=help_text)

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for title, help_text, cb in self._items():
            score = matcher.match(title)
            if score > 0:
                yield Hit(score, matcher.highlight(title), cb, help=help_text)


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
    #filter-input { width: 1fr; height: 1; border: none; padding: 0 1; background: $panel; color: $ink; }
    #filter-input:focus { background: $selected; border-left: heavy $accent; }
    #filter-badge { width: auto; height: 1; padding: 0 1; color: $source; }

    #workspace { height: 1fr; }
    #dock { width: 25; height: 100%; background: $panel; border-right: tall $track; padding: 0 1; }
    #dock:focus { border-left: heavy $accent; }
    #tree { width: 1fr; height: 100%; background: $ground; padding: 0 1; }
    #tree:focus { border-left: heavy $accent; }
    #inspector { width: 42%; height: 100%; background: $panel; border-left: tall $track; padding: 0 1; }
    #inspector:focus { border-left: heavy $accent; }

    #event-log { height: 1; background: $panel; padding: 0 1; }
    #event-latest { height: 1; }
    #event-history { display: none; height: 1fr; background: $ground; scrollbar-size: 1 1; }
    #event-history:focus { border-left: heavy $accent; }

    #key-legend { height: 1; background: $elevated; color: $ink; padding: 0 1; }

    #modal-box { width: 78; max-width: 92%; height: auto; max-height: 90%; padding: 1 2; background: $panel; border: heavy $accent; }
    #help-dialog { width: 100; max-width: 96%; height: 29; max-height: 94%; padding: 1 2; background: $panel; border: heavy $accent; }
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
    #jump-list { height: 8; margin-bottom: 1; background: $ground; border: tall $track; }
    #jump-list:focus { border: tall $accent; }
    #help-body { padding: 0; }
    #modal-buttons { height: 1; }
    #modal-buttons Button { margin-right: 1; width: auto; min-width: 6; padding: 0 1; }
    #modal-buttons Button.-textual-compact, #op-buttons Button.-textual-compact { min-width: 6; padding: 0 1; }
    Button { border: none; background: $elevated; color: $ink; }
    Button.-primary { background: $track; color: $ink; }
    Button:focus, Button.-primary:focus { background: $accent; color: $ground; text-style: bold; }

    .hidden { display: none; }
    """

    BINDINGS = [
        Binding("slash", "focus_filter", "Filter"),
        Binding("ctrl+f", "content_search", "Search", show=False),
        Binding("y", "copy_path", "Path"),
        Binding("p", "pin_toggle", "Pin"),
        Binding("e", "open_os", "Open", show=False),
        Binding("x", "reveal_fm", "Folder", show=False),
        Binding("exclamation_mark", "open_shell", "Shell", show=False),
        Binding("s", "send_to_tool", "Tools", show=False),
        Binding("colon", "adhoc_pwsh", "PS Cmd", show=False),
        Binding("c", "copy_op", "Copy", show=False),
        Binding("m", "move_op", "Move", show=False),
        Binding("z", "zip_op", "Zip", show=False),
        Binding("D", "trash_op", "Trash", show=False),
        Binding("R", "rename_item", "Rename", show=False),
        Binding("N", "new_folder", "New folder", show=False),
        Binding("a", "add_folder", "Add", show=False),
        Binding("backspace", "parent_folder", "Up", show=False),
        Binding("ctrl+o", "quick_jump", "Hub", show=False),
        Binding("left_square_bracket", "prev_group", "Prev grp", show=False),
        Binding("right_square_bracket", "next_group", "Next grp", show=False),
        Binding("ctrl+g", "assign_group", "Group", show=False),
        Binding("r", "rescan", "Rescan", show=False),
        Binding("o", "cycle_sort", "Order", show=False),
        Binding("b", "cycle_bars", "Bars", show=False),
        Binding("t", "cycle_palette", "Theme", show=False),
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
    ) -> None:
        super().__init__()
        if palette_name is not None and palette_name not in PALETTES:
            raise ValueError(f"Unknown palette: {palette_name}")
        if bar_form is not None and bar_form not in BAR_FORMS:
            raise ValueError(f"Unknown bar form: {bar_form}")

        self.bookmarks = BookmarkStore(storage_path=bookmarks_path)
        self.bookmarks.load()

        saved_pal = self.bookmarks.get_pref("palette", "corgi")
        saved_bar = self.bookmarks.get_pref("bar_form", "block")
        saved_sort = self.bookmarks.get_pref("sort_mode", "name_asc")

        self.palette_name = palette_name if palette_name is not None else (saved_pal if saved_pal in PALETTES else "corgi")
        self.bar_form = bar_form if bar_form is not None else (saved_bar if saved_bar in BAR_FORMS else "block")
        self.active_group = DEFAULT_GROUP
        self.marked = MarkedQueue()
        self.root: Entry | None = None
        self.nodes_by_key: dict[str, Entry] = {}
        self.parents_by_key: dict[str, str | None] = {}
        self.expanded: set[str] = set()
        self.sort_mode = saved_sort if saved_sort in SORT_MODES else "name_asc"
        self.filter_query = ""
        self.search_input_mode = "name"  # "name" | "content"
        self.content_search_active = False
        self.content_search_running = False
        self.content_query = ""
        self.content_matches: dict[str, FileMatch] = {}
        self.search_generation = 0
        self._search_cancel: threading.Event | None = None
        self.narrow_show_inspector = False
        self.log_open = False
        self.scan_generation = 0
        self.scan_running = False
        self.scan_dirs = 0
        self.scan_found = 0
        self.scan_issues = 0
        self.active_scanner: MetadataScanner | None = None
        self._preview_cache: dict[tuple[str, float | None, int | None], FilePreview] = {}
        self._initial_path = str(initial_path) if initial_path else ""
        self._start_empty = empty
        self._ready_file = Path(ready_file) if ready_file else None
        self._cd_file = Path(cd_file) if cd_file else None
        self._tools_path = Path(tools_path) if tools_path else None

        for p in PALETTES.values():
            t = p.tokens
            self.register_theme(Theme(
                name=p.name,
                primary=t["accent"],
                secondary=t["source"],
                warning=t["warn"],
                error=t["alert"],
                success=t["ready"],
                accent=t["accent"],
                foreground=t["ink"],
                background=t["ground"],
                surface=t["panel"],
                panel=t["panel"],
                boost=t["selected"],
                dark=p.dark,
                variables=dict(t),
            ))
        self.theme = self.palette_name

    @property
    def pal(self) -> dict[str, str]:
        return PALETTES[self.palette_name].tokens

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return dict(PALETTES["corgi"].tokens)

    def compose(self) -> ComposeResult:
        yield Static(id="top-bar")
        with Horizontal(id="filter-row"):
            yield Input(placeholder="/ filter files & folders · Esc clears", id="filter-input")
            yield Static(id="filter-badge")
        with Horizontal(id="workspace"):
            yield QuickDock(id="dock")
            yield FolioTree(id="tree")
            yield DossierInspector(id="inspector")
        self.event_log = EventLog()
        yield self.event_log
        yield KeyLegendBar(id="key-legend")

    def on_mount(self) -> None:
        self.bookmarks.load()
        groups = self.bookmarks.groups()
        saved_grp = self.bookmarks.get_pref("active_group", "")
        self.active_group = saved_grp if saved_grp in groups else groups[0]
        if self.bookmarks.storage_error:
            self.log_event(self.bookmarks.storage_error, severity="warning")

        if not self._start_empty:
            target = self._resolve_startup_folder()
            if target is not None:
                self.load_folder(target)
            else:
                self.log_event("No folder open · press a to add a folder")
        self.call_after_refresh(self._after_mount_ready)

    def _after_mount_ready(self) -> None:
        self.refresh_surfaces()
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
            p = Path(self._initial_path).expanduser()
            if p.exists() and p.is_dir():
                return str(p.resolve())
            self.log_event(f"Startup folder not found: {self._initial_path}", severity="error")
        if self.bookmarks.last_root:
            last = Path(self.bookmarks.last_root)
            if last.exists() and last.is_dir():
                return str(last)
        return os.getcwd()

    def on_unmount(self) -> None:
        if self.active_scanner is not None:
            self.active_scanner.cancel()
        if self._search_cancel is not None:
            self._search_cancel.set()

    def on_resize(self, _event: Resize) -> None:
        self.call_after_refresh(self.refresh_surfaces)

    def log_event(self, message: str, severity: str = "information") -> None:
        self.event_log.record(message, severity=severity)

    def load_folder(self, path: str | None) -> None:
        if not path:
            return
        folder = Path(path).expanduser()
        if not folder.exists() or not folder.is_dir():
            self.log_event(f"Folder unavailable: {path}", severity="error")
            return
        resolved = str(folder.resolve())
        if self.active_scanner is not None:
            self.active_scanner.cancel()
        self.scan_generation += 1
        key = norm_key(resolved)
        try:
            st = folder.stat()
            mtime, ctime = st.st_mtime, st.st_ctime
        except OSError:
            mtime = ctime = None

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
        self.expanded = {key}
        self._clear_content_search(reset_sort=True)
        self.filter_query = ""
        self.search_input_mode = "name"
        self.query_one("#filter-input", Input).value = ""
        self.query_one("#filter-input", Input).placeholder = "/ filter files & folders · Esc clears"
        self.narrow_show_inspector = False
        self.scan_running = True
        self.scan_dirs = 0
        self.scan_found = 1
        self.scan_issues = 0
        self._preview_cache.clear()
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
        self._start_scanner(resolved)

    def _start_scanner(self, resolved: str) -> None:
        scanner = MetadataScanner(resolved, self.scan_generation, lambda u: self.post_message(ScanMessage(u)))
        self.active_scanner = scanner
        self.run_worker(scanner.scan, name=f"scan-{self.scan_generation}", group="folio-scan", thread=True, exclusive=False)

    def on_scan_message(self, message: ScanMessage) -> None:
        update = message.update
        if update.generation != self.scan_generation or self.root is None:
            return
        ev = update.event
        if isinstance(ev, DirectoryMetadata):
            stamp = datetime.fromtimestamp(ev.scanned_at).strftime("%H:%M:%S")
            apply_directory_update(self.root, self.nodes_by_key, self.parents_by_key, ev, self.scan_generation, stamp)
            self.scan_dirs = ev.scanned_directories
            self.scan_found = ev.discovered_directories
            self.scan_issues = ev.issues
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()
            return
        if isinstance(ev, ScanFinished):
            if not ev.cancelled:
                finalize_scan_tree(self.nodes_by_key, self.scan_generation)
            self.scan_running = False
            self.active_scanner = None
            self.scan_dirs = ev.scanned_directories
            self.scan_found = ev.discovered_directories
            self.scan_issues = ev.issues
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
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

    def selected_entry(self) -> Entry | None:
        return self.query_one("#tree", FolioTree).current_entry()

    def _preview_for(self, entry: Entry | None) -> FilePreview | None:
        if entry is None or entry.kind != "file":
            return None
        cache_key = (entry.path, entry.modified, entry.size)
        cached = self._preview_cache.get(cache_key)
        if cached is not None:
            return cached
        preview = read_file_preview(entry.path, is_link=entry.is_link)
        if len(self._preview_cache) > 64:
            self._preview_cache.clear()
        self._preview_cache[cache_key] = preview
        return preview

    def on_selection_changed(self) -> None:
        self.prioritize_selection()
        self.refresh_surfaces()

    def refresh_surfaces(self) -> None:
        w = self.size.width
        pal = self.pal
        wide_split = w >= 100
        show_dock = w >= 106

        dock = self.query_one("#dock", QuickDock)
        tree = self.query_one("#tree", FolioTree)
        insp = self.query_one("#inspector", DossierInspector)

        dock.set_class(not show_dock, "hidden")
        if wide_split:
            tree.set_class(False, "hidden")
            insp.set_class(False, "hidden")
            insp.styles.width = "38%" if show_dock else "44%"
        else:
            tree.set_class(self.narrow_show_inspector, "hidden")
            insp.set_class(not self.narrow_show_inspector, "hidden")
            insp.styles.width = "100%"

        self.event_log.styles.height = 7 if self.log_open else 1
        self.event_log.history.display = self.log_open

        cur = self.selected_entry()
        # Top breadcrumb bar
        top = Text(no_wrap=True, overflow="crop")
        top.append("FOLIO  ", style=f"bold {pal['accent']}")
        crumb = cur.path if cur is not None else (self.root.path if self.root is not None else "No folder open")
        size_str = fmt_bytes(self.root.size, self.root.state) if self.root is not None else "—"
        scan_chip = f" · scan {self.scan_dirs}/{self.scan_found}" if self.scan_running else ""
        right = f"  {size_str} · {self.marked.count} marked{scan_chip}"
        top.append(clip(crumb, max(10, w - len(right) - 9)).rstrip(), style=str(pal["ink"]))
        if len(top) + len(right) < w:
            top.append(" " * max(1, w - len(top) - len(right) - 2))
            top.append(right, style=str(pal["source"]))
        self.query_one("#top-bar", Static).update(top)

        # Filter / Search badge
        badge = Text()
        if self.content_search_running:
            badge.append("CONTENT: searching…", style=f"bold {pal['warn']}")
        elif self.content_search_active and self.content_query:
            total_hits = sum(m.count for m in self.content_matches.values())
            badge.append(f"CONTENT: {total_hits} hits ({len(self.content_matches)} files)", style=f"bold {pal['accent']}")
        elif self.search_input_mode == "content":
            badge.append("CONTENT MODE · Enter runs", style=f"bold {pal['source']}")
        elif self.filter_query.strip():
            badge.append(f"FILTER: {len(tree.rows)} hits", style=f"bold {pal['accent']}")
        else:
            badge.append("NAME FILTER · ^F Content", style=str(pal["dim"]))
        self.query_one("#filter-badge", Static).update(badge)

        dock.refresh()
        tree.refresh()
        insp.update_view(cur, self._preview_for(cur))
        self.refresh_key_legend()

    def refresh_key_legend(self) -> None:
        try:
            self.query_one("#key-legend", KeyLegendBar).refresh()
        except Exception:
            pass

    def on_descendant_focus(self) -> None:
        self.refresh_key_legend()

    def on_descendant_blur(self) -> None:
        self.refresh_key_legend()

    # --- Input & Actions ---

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "filter-input" and self.search_input_mode == "name":
            self.filter_query = event.value
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "filter-input":
            return
        if self.search_input_mode == "content":
            self._start_content_search(event.value)
        self.query_one("#tree", FolioTree).focus()

    def action_focus_filter(self) -> None:
        self.search_input_mode = "name"
        inp = self.query_one("#filter-input", Input)
        inp.placeholder = "/ filter files & folders · Esc clears"
        inp.value = self.filter_query
        inp.focus()
        self.refresh_surfaces()

    def action_content_search(self) -> None:
        if self.root is None:
            self.log_event("Open a folder before running content search", severity="warning")
            return
        self.search_input_mode = "content"
        inp = self.query_one("#filter-input", Input)
        inp.placeholder = "Ctrl+F content search (text/binary/OOXML) · Enter runs · Esc clears"
        inp.value = self.content_query
        inp.focus()
        self.refresh_surfaces()

    def _clear_content_search(self, *, reset_sort: bool = True) -> None:
        if self._search_cancel is not None:
            self._search_cancel.set()
            self._search_cancel = None
        self.search_generation += 1
        self.content_search_active = False
        self.content_search_running = False
        self.content_query = ""
        self.content_matches.clear()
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
        if self._search_cancel is not None:
            self._search_cancel.set()
        self.search_generation += 1
        gen = self.search_generation
        cancel_ev = threading.Event()
        self._search_cancel = cancel_ev
        self.content_query = needle
        self.content_search_active = True
        self.content_search_running = True
        file_paths = [n.path for n in self.nodes_by_key.values() if n.kind == "file"]
        self.refresh_surfaces()
        self.log_event(f"Searching {len(file_paths):,} files for '{needle}'…")
        self.run_worker(
            lambda: search_files(
                file_paths,
                needle,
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
        if res.cancelled:
            self.refresh_surfaces()
            return
        self.content_matches = dict(res.matches)
        total_hits = apply_match_counts(self.root, self.content_matches)
        self.sort_mode = "matches_desc"
        self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        parts = [
            f"Content '{res.query}' · {total_hits} hit(s) in {len(res.matches)} file(s)",
            f"{res.searched_files}/{res.total_files} searched",
        ]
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
        if isinstance(self.screen, ModalScreen):
            return
        if self.query_one("#filter-input", Input).has_focus:
            self.query_one("#tree", FolioTree).focus()
        elif self.log_open:
            self.action_toggle_log()
        elif self.narrow_show_inspector:
            self.narrow_show_inspector = False
            self.refresh_surfaces()
            self.query_one("#tree", FolioTree).focus()
        elif self.filter_query or self.content_search_active or self.search_input_mode == "content":
            self._clear_content_search(reset_sort=True)
            self.filter_query = ""
            self.search_input_mode = "name"
            inp = self.query_one("#filter-input", Input)
            inp.value = ""
            inp.placeholder = "/ filter files & folders · Esc clears"
            self.query_one("#tree", FolioTree).rebuild(preserve=True)
            self.refresh_surfaces()
        else:
            self.query_one("#tree", FolioTree).focus()

    def action_add_folder(self) -> None:
        self.push_screen(AddFolderModal(), self.load_folder)

    def action_parent_folder(self) -> None:
        if isinstance(self.focused, Input):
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
                self.load_folder(choice)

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
                self.log_event(f"Relinked {Path(old_path).name} -> {summary.path}")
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
        if not os.path.isdir(bm.path):
            self.log_event(f"Pinned folder offline: {bm.path} · Ctrl+O to archive or remove", severity="error")
            return
        self.load_folder(bm.path)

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
        target = cur.path if cur is not None else (self.root.path if self.root else "")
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
        elif self.root is not None:
            t_path = self.root.path
            t_kind = "folder"
            t_dir = self.root.path
        elif marked:
            p0 = Path(marked[0])
            t_path = marked[0]
            t_kind = "folder" if p0.is_dir() else "file"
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

            try:
                argv, cwd = build_tool_argv(choice, target)
            except ToolError as exc:
                self.log_event(str(exc), severity="error")
                return

            if choice.id.startswith("__adhoc_pwsh__"):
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
                except OSError as exc:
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
        sev = "error" if (res.error or res.timed_out or res.returncode != 0) else "information"
        summary = res.error if res.error else f"exit {res.returncode}"
        self.log_event(f"{res.tool_label} · {summary}", severity=sev)
        self.push_screen(CommandOutputModal(res))
        if not res.error and not res.timed_out and res.returncode == 0 and self.root is not None:
            self.action_rescan()

    def _default_destination(self) -> str:
        cur_root = norm_key(self.root.path) if self.root is not None else ""
        for rd in self.bookmarks.recent_destinations(group=self.active_group, limit=3):
            if os.path.isdir(rd.path) and norm_key(rd.path) != cur_root:
                return rd.path
        for bm in self.bookmarks.pins:
            if os.path.isdir(bm.path) and norm_key(bm.path) != cur_root:
                return bm.path
        cur = self.selected_entry()
        if cur is not None:
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        return self.root.path if self.root is not None else ""

    def _open_transfer_modal(self, verb: str) -> None:
        sources = self.marked.sorted_paths()
        if not sources:
            cur = self.selected_entry()
            if cur is not None and (self.root is None or cur.uid != self.root.uid):
                sources = [cur.path]
        if not sources:
            self.log_event(f"Select or mark items before {verb.lower()}", severity="warning")
            return

        def _on_done(outcome: OperationOutcome | None) -> None:
            if outcome is None:
                self.log_event(f"{verb} cancelled · no files changed")
                return
            if outcome.verb == "MOVE":
                for src, _dst in outcome.succeeded:
                    self.marked.discard(src)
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
            if fail_n:
                detail += f" ({outcome.failed[0][1]})"
            self.log_event(detail, severity=sev)
            if ok_n:
                self.action_rescan()
            else:
                self.refresh_surfaces()

        self.push_screen(OperationReviewModal(verb, sources, self._default_destination()), _on_done)

    def action_copy_op(self) -> None:
        self._open_transfer_modal("COPY")

    def action_move_op(self) -> None:
        self._open_transfer_modal("MOVE")

    def action_zip_op(self) -> None:
        sources = self.marked.sorted_paths()
        cur = self.selected_entry()

        # Empty marked queue + selected .zip file -> safe extract modal
        if not sources and cur is not None and cur.kind == "file" and Path(cur.path).suffix.lower() == ".zip":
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
        else:
            base_stem = (self.root.name if self.root is not None else "folio_pack") + "_pack"
        default_name = f"{base_stem}.zip"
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
        sources = self.marked.sorted_paths()
        if not sources:
            cur = self.selected_entry()
            if cur is not None and (self.root is None or cur.uid != self.root.uid):
                sources = [cur.path]
        if not sources:
            self.log_event("Select a file/subfolder or mark items before moving to Trash", severity="warning")
            return
        if self.root is not None:
            root_key = norm_key(self.root.path)
            if any(norm_key(p) == root_key for p in sources):
                self.log_event("Refusing to trash the active workspace root directly", severity="error")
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
        if cur is None or (self.root is not None and cur.uid == self.root.uid):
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
                self.action_rescan()

        self.push_screen(
            NamePromptModal("RENAME ITEM", f"Parent: {Path(cur.path).parent}", initial=cur.name, submit_label="Rename"),
            _on_name,
        )

    def action_new_folder(self) -> None:
        cur = self.selected_entry()
        if cur is not None:
            parent = cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
        elif self.root is not None:
            parent = self.root.path
        else:
            self.log_event("Open a folder first", severity="warning")
            return

        def _on_name(folder_name: str | None) -> None:
            if not folder_name:
                return
            try:
                created = safe_create_folder(parent, folder_name)
            except FileOpError as exc:
                self.log_event(str(exc), severity="error")
            else:
                self.expanded.add(norm_key(parent))
                self.log_event(f"Created folder {created.name}")
                self.action_rescan()

        self.push_screen(
            NamePromptModal("NEW FOLDER", f"Create inside: {parent}", initial="", submit_label="Create"),
            _on_name,
        )

    def action_clear_marks(self) -> None:
        cleared = self.marked.clear()
        self.log_event(f"Cleared {cleared} marked item(s)")
        self.refresh_surfaces()

    def action_rescan(self) -> None:
        if self.root is None:
            self.log_event("Open a folder before rescanning", severity="warning")
            return
        if self.scan_running:
            self.prioritize_selection()
            self.log_event("Scan running · prioritized current branch")
            return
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
        self._start_scanner(self.root.path)

    def action_cycle_sort(self) -> None:
        idx = SORT_MODES.index(self.sort_mode) if self.sort_mode in SORT_MODES else -1
        self.sort_mode = SORT_MODES[(idx + 1) % len(SORT_MODES)]
        self._save_pref("sort_mode", self.sort_mode)
        self.query_one("#tree", FolioTree).rebuild(preserve=True)
        self.refresh_surfaces()
        self.log_event(f"Order: {SORT_LABELS[self.sort_mode]}")

    def action_cycle_bars(self) -> None:
        idx = BAR_FORMS.index(self.bar_form)
        self.bar_form = BAR_FORMS[(idx + 1) % len(BAR_FORMS)]
        self._save_pref("bar_form", self.bar_form)
        self.refresh_surfaces()
        self.log_event(f"Bar style: {self.bar_form.upper()}")

    def action_cycle_palette(self) -> None:
        idx = PALETTE_ORDER.index(self.palette_name)
        self.palette_name = PALETTE_ORDER[(idx + 1) % len(PALETTE_ORDER)]
        self._save_pref("palette", self.palette_name)
        self.theme = self.palette_name
        self.event_log.retheme()
        self.refresh_surfaces()
        p = PALETTES[self.palette_name]
        self.log_event(f"Palette: {p.label} · {p.note}")

    def action_toggle_log(self) -> None:
        self.log_open = not self.log_open
        self.refresh_surfaces()
        if self.log_open:
            self.event_log.history.focus()
        else:
            self.query_one("#tree", FolioTree).focus()

    def action_help(self) -> None:
        self.push_screen(HelpModal())

    def target_directory_for_cd(self) -> str | None:
        """Resolve the folder path to hand off on Q (selected folder, file's parent, or root)."""
        cur = self.selected_entry()
        if cur is not None:
            return cur.path if cur.kind == "folder" else str(Path(cur.path).parent)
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


def main() -> None:
    parser = argparse.ArgumentParser(prog="folio", description="Keyboard-first terminal file & folder workbench.")
    parser.add_argument("path", nargs="?", default="", help="Initial folder to open")
    parser.add_argument("--empty", action="store_true", help="Launch with no folder open")
    parser.add_argument("--palette", default=None, choices=PALETTE_ORDER, help="Override saved palette")
    parser.add_argument("--bars", default=None, choices=BAR_FORMS, help="Override saved bar style")
    parser.add_argument("--cd-file", default="", help="Write target directory on Q (Quit & cd) for shell wrappers")
    parser.add_argument("--ready-file", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()
    result = FolioApp(
        initial_path=args.path or None,
        empty=args.empty,
        palette_name=args.palette,
        bar_form=args.bars,
        ready_file=args.ready_file,
        cd_file=args.cd_file or None,
    ).run()
    if isinstance(result, str) and result and not args.cd_file:
        print(result)


if __name__ == "__main__":
    main()
