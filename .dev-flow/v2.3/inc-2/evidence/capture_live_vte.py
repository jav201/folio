"""Capture real GNOME VTE truecolor PNGs of the live folio v2.3 Plugin UI Integration.

Renders real FolioApp wired with a realistic demo S19 Inspector plugin registered via
PluginRegistry across 4 live states at wide (150x44) and laptop (120x34) terminal sizes:
  1. workbench_dossier (150x44 & 120x34): QuickDock PLG status, Dossier PLUGIN preview + [I] Inspect chip, KeyLegendBar I Inspect
  2. plugin_modal (150x44): Full-screen ModalScreen launched via `I` / action_plugin_inspect
  3. explorer_dossier (150x44): Big-Screen Miller Explorer async plugin Dossier preview
  4. help_modal (120x34): HelpModal showing the live `I` plugin inspect shortcut in 2-column layout
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT_DIR = Path(__file__).resolve().parent / "captures"
PY_BIN = "/home/javiergranados/miniforge3/envs/deskenv/bin/python"


def _build_demo_workspace(base: Path) -> Path:
    proj = base / "EV_ECU_RELEASE_V42"
    (proj / "cal").mkdir(parents=True, exist_ok=True)
    (proj / "docs").mkdir(parents=True, exist_ok=True)
    (proj / "ecu_main_v42.s19").write_text(
        "S00F000045565F4543555F5634322E731A\n"
        "S31508000000504E3631323539395F56343200000000A1\n"
        "S31508000010494E565F544F525155455F4D41500000B2\n"
        "S315080400001A072000420001007F00AA5500000000C3\n"
        "S70508000000F2\n",
        encoding="utf-8",
    )
    (proj / "bootloader_v42.hex").write_text(":020000040800F2\n:00000001FF\n", encoding="utf-8")
    (proj / "cal" / "ecu_main_v42.s19").write_text(
        "S00F000045565F4543555F5634322E731A\n"
        "S31508000000504E3631323539395F56343200000000A1\n"
        "S31508000010494E565F544F525155455F4D41500000B2\n"
        "S315080400001A072000420001007F00AA5500000000C3\n"
        "S70508000000F2\n",
        encoding="utf-8",
    )
    (proj / "cal" / "torque_map.a2l").write_text("/* ASAP2 ECU V42 */\n", encoding="utf-8")
    (proj / "docs" / "release_notes.md").write_text("# EV ECU Release v4.2\n", encoding="utf-8")
    (proj / "README.md").write_text("EV ECU Firmware Package\n", encoding="utf-8")
    return proj


def _run_child_app(scene: str, ready_file: str) -> None:
    sys.path.insert(0, str(REPO / "src"))
    from typing import Any, Mapping
    from rich.text import Text
    from textual.app import ComposeResult
    from textual.binding import Binding
    from textual.containers import Vertical
    from textual.screen import ModalScreen
    from textual.widgets import Static

    from folio.app import FolioApp
    from folio.op_modals import HelpModal
    from folio.plugins import PluginRegistry, validate_plugin_object
    from folio.widgets import DossierInspector, FolioTree

    class _DemoS19Modal(ModalScreen[bool | None]):
        BINDINGS = [Binding("escape", "close", "Close")]
        DEFAULT_CSS = """
        _DemoS19Modal { align: center middle; background: rgba(0, 0, 0, 0.72); }
        #s19-modal-box { width: 88%; height: 82%; background: $panel; border: heavy $accent; padding: 1 2; }
        #s19-hdr { height: 2; color: $accent; text-style: bold; }
        #s19-body { height: 1fr; color: $ink; }
        #s19-ftr { height: 1; color: $dim; }
        """

        def __init__(self, target_path: Path, pal: Mapping[str, str]) -> None:
            super().__init__()
            self._target_path = target_path
            self._pal = pal

        def compose(self) -> ComposeResult:
            accent = self._pal.get("accent", "#FF8A3D")
            source = self._pal.get("source", "#63C7FF")
            ready = self._pal.get("ready", "#6BD98B")
            warn = self._pal.get("warn", "#E8B75C")
            dim = self._pal.get("dim", "#8A94A6")

            body = Text()
            body.append("FLASH HEATMAP  ", style=f"bold {accent}")
            body.append("0x0800_0000 ", style=source)
            body.append("█████████░░░░░░░░░◆░░░░░░░░░█████", style=accent)
            body.append(" 0x0804_FFFF\n\n", style=source)
            body.append("MULTI-LINE UNIFIED QUERY LIST  ", style=f"bold {source}")
            body.append("(a: A2L · h: hex · g: glob · r: regex · 0x addr · # note)\n", style=dim)
            body.append("  1  a:TORQUE_MAX_NM      → 0x0804_0004  value=420 Nm  [OK]\n", style=ready)
            body.append("  2  g:PN6??5*            → 0x0800_0000  \"PN612599_V42\" [HIT]\n", style=accent)
            body.append("  3  h:1A 07 20           → 0x0804_0000  1A 07 20 00 42 [HIT]\n", style=source)
            body.append("  4  0x0804_0000          → Nearby Region Card ±16B     [PIN]\n\n", style=warn)
            body.append("NEARBY REGION CARD  0x0804_0000 (±16 B)\n", style=f"bold {warn}")
            body.append("  08040000 │ 1A 07 20 00  42 00 01 00  7F 00 AA 55  00 00 00 00 │ .. .B.....U....\n", style=source)

            with Vertical(id="s19-modal-box"):
                yield Static(f"S19 INSPECTOR PLUGIN (folio.plugins API v1) · {self._target_path.name}", id="s19-hdr")
                yield Static(body, id="s19-body")
                yield Static("Esc Close · Launched via folio v2.3 plugin seam (read-only host palette verified)", id="s19-ftr")

        def action_close(self) -> None:
            self.dismiss(False)

    class _DemoS19Plugin:
        id = "s19"
        label = "S19 Inspector"
        api_version = 1
        extensions = (".s19", ".mot", ".hex")

        def matches(self, path: Path) -> bool:
            return path.suffix.lower() in {".s19", ".mot", ".hex"}

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Text:
            accent = pal.get("accent", "#FF8A3D")
            source = pal.get("source", "#63C7FF")
            ready = pal.get("ready", "#6BD98B")
            dim = pal.get("dim", "#8A94A6")
            bar_w = max(8, min(18, width - 28))
            t = Text()
            t.append("FORMAT   ", style=f"bold {dim}")
            t.append("Motorola S-Record (S3)\n", style=f"bold {source}")
            t.append("RECORDS  ", style=f"bold {dim}")
            t.append("5 rec · 48 B · CRC OK\n\n", style=ready)
            t.append("SEGMENTS\n", style=f"bold {accent}")
            t.append("  08000000..001F  ", style=source)
            t.append("█" * bar_w, style=accent)
            t.append("  32 B\n", style=ready)
            t.append("  08040000..000F  ", style=source)
            t.append("█" * max(4, bar_w // 2) + "░" * (bar_w - max(4, bar_w // 2)), style=source)
            t.append("  16 B\n\n", style=ready)
            t.append("TOP ASCII STRINGS\n", style=f"bold {dim}")
            t.append("  08000000  PN612599_V42\n", style=accent)
            t.append("  08000010  INV_TORQUE_MAP\n\n", style=source)
            t.append("HEAD SAMPLE\n", style=f"bold {dim}")
            t.append("  08000000  50 4E 36 31  PN61\n", style=dim)
            return t

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> ModalScreen[Any]:
            return _DemoS19Modal(path, pal)

    loaded, diag = validate_plugin_object(_DemoS19Plugin(), "s19_demo")
    assert loaded is not None and diag is None
    registry = PluginRegistry(plugins=(loaded,), diagnostics=(), disabled=False)

    tmp_root = Path(tempfile.mkdtemp(prefix="folio_vte_plg_"))
    proj = _build_demo_workspace(tmp_root)

    class _LiveCaptureApp(FolioApp):
        def on_mount(self) -> None:
            super().on_mount()
            self._cap_step = 0
            self.set_interval(0.1, self._cap_poll)

        def _cap_poll(self) -> None:
            if scene == "explorer_dossier":
                files = self.explorer_right_listing.files
                idx = next((i for i, f in enumerate(files) if getattr(f, "name", "") == "ecu_main_v42.s19"), -1)
                if idx >= 0 and self._cap_step == 0:
                    self._cap_step = 1
                    self.explorer_right_cursor = idx
                    self.query_one("#explorer-right").focus()
                elif self._cap_step == 1:
                    if not self.query_one("#explorer-right").has_focus:
                        self.query_one("#explorer-right").focus()
                        return
                    self.refresh_surfaces()
                    self._cap_step = 2
                elif self._cap_step == 2:
                    body_txt = self.query_one("#inspector-body", Static).render().plain
                    if "S19 Inspector" in body_txt and "PN612599_V42" in body_txt:
                        self._cap_step = 3
                        Path(ready_file).write_text("ready\n", encoding="utf-8")
                return

            if self.scan_running or self.root is None:
                return

            if scene == "help_modal":
                if self._cap_step == 0:
                    self._cap_step = 1
                    self.action_help()
                elif isinstance(self.screen, HelpModal):
                    self._cap_step = 2
                    Path(ready_file).write_text("ready\n", encoding="utf-8")
                return

            tree = self.query_one("#tree", FolioTree)
            idx = next((i for i, (e, _, _) in enumerate(tree.rows) if e.name == "ecu_main_v42.s19"), -1)
            if idx >= 0 and self._cap_step == 0:
                self._cap_step = 1
                tree._move(idx)
                self.refresh_surfaces()
            elif self._cap_step == 1:
                body_txt = self.query_one("#inspector-body", Static).render().plain
                if "S19 Inspector" in body_txt and "PN612599_V42" in body_txt:
                    if scene == "workbench_dossier":
                        self._cap_step = 2
                        Path(ready_file).write_text("ready\n", encoding="utf-8")
                    elif scene == "plugin_modal":
                        self._cap_step = 2
                        self.action_plugin_inspect()
            elif scene == "plugin_modal" and self._cap_step == 2:
                if isinstance(self.screen, _DemoS19Modal):
                    self._cap_step = 3
                    Path(ready_file).write_text("ready\n", encoding="utf-8")

    app = _LiveCaptureApp(
        initial_path=str(proj),
        bookmarks_path=tmp_root / "bookmarks.json",
        tools_path=tmp_root / "tools.json",
        explore=(scene == "explorer_dossier"),
        layout_mode="big" if scene == "explorer_dossier" else None,
        fs_watch_enabled=False,
        plugin_registry=registry,
    )
    try:
        app.run()
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def _capture_vte_all() -> None:
    os.environ["GDK_BACKEND"] = "x11"
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Vte", "2.91")
    gi.require_version("Pango", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango, Vte

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    jobs = (
        ("workbench_dossier", 150, 44),
        ("workbench_dossier", 120, 34),
        ("plugin_modal", 150, 44),
        ("explorer_dossier", 150, 44),
        ("help_modal", 120, 34),
    )

    for scene, cols, rows in jobs:
        out_png = OUT_DIR / f"live_{scene}_{cols}x{rows}.png"
        tmp_dir = Path(tempfile.mkdtemp(prefix="vte_live_plg_"))
        ready = tmp_dir / "ready"

        win = Gtk.Window(title=f"folio v2.3 {scene} {cols}x{rows}")
        win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        win.set_resizable(False)
        win.set_decorated(False)

        term = Vte.Terminal()
        term.set_font(Pango.FontDescription("DejaVu Sans Mono 10"))
        term.set_size(cols, rows)
        win.add(term)

        env = [f"{k}={v}" for k, v in os.environ.items() if k != "NO_COLOR"]
        env.extend([
            "TERM=xterm-256color",
            "COLORTERM=truecolor",
            "PYTHONUTF8=1",
            f"PYTHONPATH={REPO / 'src'}",
        ])
        argv = [PY_BIN, str(Path(__file__).resolve()), "--child", scene, "--ready-file", str(ready)]
        term.spawn_sync(Vte.PtyFlags.DEFAULT, str(REPO), argv, env, GLib.SpawnFlags.DEFAULT, None, None)
        win.show_all()

        state: dict[str, object] = {"done": False, "ready": False, "fb": 0}

        def _snap(_s=state, _t=term, _w=win, _p=out_png) -> bool:
            if _s["done"]:
                return False
            _s["done"] = True
            fb = int(_s["fb"] or 0)
            if fb:
                GLib.source_remove(fb)
                _s["fb"] = 0
            gdk_win = _t.get_window()
            if gdk_win is not None:
                alloc = _t.get_allocation()
                pb = Gdk.pixbuf_get_from_window(gdk_win, 0, 0, alloc.width, alloc.height)
                if pb is not None:
                    pb.savev(str(_p), "png", [], [])
                    print(f"CAPTURED {_p.name} ({alloc.width}x{alloc.height}) ready={_s['ready']}", flush=True)
            _w.destroy()
            Gtk.main_quit()
            return False

        def _poll(_s=state, _r=ready, _sn=_snap) -> bool:
            if _s["done"]:
                return False
            if _r.exists():
                _s["ready"] = True
                GLib.timeout_add(350, _sn)
                return False
            return True

        GLib.timeout_add(100, _poll)
        state["fb"] = GLib.timeout_add(7000, _snap)
        Gtk.main()
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", default="")
    ap.add_argument("--ready-file", default="")
    args = ap.parse_args()
    if args.child:
        _run_child_app(args.child, args.ready_file)
    else:
        _capture_vte_all()


if __name__ == "__main__":
    main()
