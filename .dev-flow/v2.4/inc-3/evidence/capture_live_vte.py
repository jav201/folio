"""Capture real GNOME VTE truecolor PNGs of live folio v2.4 UX (Clipboard, Expanded State, Help).

Renders real FolioApp across 4 live states at wide (150x44) and laptop (120x34) terminal sizes:
  1. clipboard_copy (150x44): Expanded folders + 2 items staged COPY (CLIP: 2 COPY + Dossier strip)
  2. clipboard_cut (120x34): Laptop width, 1 item staged CUT (CLIP: 1 CUT warn badge + Dossier strip)
  3. help_modal (150x44): Complete 2-column ? HelpModal covering 100% of live bindings
  4. help_modal (120x34): Laptop width ? HelpModal verifying balanced columns and scroll hint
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
    proj = base / "SharePoint_ECU_Workspace"
    (proj / "calibrations" / "v42").mkdir(parents=True, exist_ok=True)
    (proj / "docs").mkdir(parents=True, exist_ok=True)
    (proj / "release").mkdir(parents=True, exist_ok=True)
    (proj / "calibrations" / "v42" / "torque_map.a2l").write_text(
        "/* ASAP2 ECU V42 */\n/begin PROJECT EV_ECU \"v4.2\" /end PROJECT\n",
        encoding="utf-8",
    )
    (proj / "calibrations" / "v42" / "ecu_main_v42.s19").write_text(
        "S00F000045565F4543555F5634322E731A\nS70508000000F2\n",
        encoding="utf-8",
    )
    (proj / "docs" / "release_notes.md").write_text(
        "# SharePoint ECU Release v4.2\n\n- Cloud On-Demand folder verified\n- Clipboard Copy/Cut/Paste ready\n",
        encoding="utf-8",
    )
    (proj / "docs" / "checklist.txt").write_text(
        "1. Verify SharePoint mirror\n2. Stage release files\n3. Paste into release/\n",
        encoding="utf-8",
    )
    (proj / "README.md").write_text(
        "# SharePoint ECU Workspace\n\nLive verification fixture for folio v2.4.\n",
        encoding="utf-8",
    )
    return proj


def _run_child_app(scene: str, ready_file: str) -> None:
    sys.path.insert(0, str(REPO / "src"))
    from textual.widgets import Static

    from folio.app import FolioApp
    from folio.op_modals import HelpModal
    from folio.widgets import FolioTree, KeyLegendBar

    tmp_root = Path(tempfile.mkdtemp(prefix="folio_vte_v24_"))
    proj = _build_demo_workspace(tmp_root)

    class _LiveCaptureApp(FolioApp):
        def on_mount(self) -> None:
            super().on_mount()
            self._cap_step = 0
            self.set_interval(0.1, self._cap_poll)

        def _cap_poll(self) -> None:
            if self.scan_running or self.root is None:
                return

            if scene == "help_modal":
                if self._cap_step == 0:
                    self._cap_step = 1
                    self.action_help()
                elif isinstance(self.screen, HelpModal) and self._cap_step == 1:
                    self._cap_step = 2
                    Path(ready_file).write_text("ready\n", encoding="utf-8")
                return

            tree = self.query_one("#tree", FolioTree)
            if self._cap_step == 0:
                # Expand calibrations and docs so the tree demonstrates preserved expanded state
                for e in list(self.root.children):
                    if e.kind == "folder" and e.name in ("calibrations", "docs"):
                        self.expanded.add(e.uid)
                        for sub in e.children:
                            if sub.kind == "folder" and sub.name == "v42":
                                self.expanded.add(sub.uid)
                self._save_expanded_state()
                tree.rebuild()
                self._cap_step = 1
                return

            if self._cap_step == 1:
                if scene == "clipboard_copy":
                    targets = [
                        e for e, _, _ in tree.rows
                        if e.name in ("release_notes.md", "checklist.txt")
                    ]
                    if len(targets) < 2:
                        return
                    for t in targets:
                        self.marked.add(t, self.root.path)
                    # Focus release_notes.md for clean dossier preview
                    idx = next((i for i, (e, _, _) in enumerate(tree.rows) if e.name == "release_notes.md"), 0)
                    tree._move(idx)
                    self.action_copy_op()
                elif scene == "clipboard_cut":
                    idx = next((i for i, (e, _, _) in enumerate(tree.rows) if e.name == "README.md"), 0)
                    tree._move(idx)
                    self.action_move_op()
                self.refresh_surfaces()
                self._cap_step = 2
                return

            if self._cap_step == 2:
                legend_txt = self.query_one("#key-legend", KeyLegendBar).render().plain
                body_txt = self.query_one("#inspector-body", Static).render().plain
                expected_badge = "CLIP: 2 COPY" if scene == "clipboard_copy" else "CLIP: 1 CUT"
                expected_strip = "Paste (2 COPY)" if scene == "clipboard_copy" else "Paste (1 CUT)"
                if expected_badge in legend_txt and expected_strip in body_txt:
                    self._cap_step = 3
                    Path(ready_file).write_text("ready\n", encoding="utf-8")

    app = _LiveCaptureApp(
        initial_path=str(proj),
        bookmarks_path=tmp_root / "bookmarks.json",
        tools_path=tmp_root / "tools.json",
        fs_watch_enabled=False,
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
        ("clipboard_copy", 150, 44),
        ("clipboard_cut", 120, 34),
        ("help_modal", 150, 44),
        ("help_modal", 120, 34),
    )

    for scene, cols, rows in jobs:
        out_png = OUT_DIR / f"live_{scene}_{cols}x{rows}.png"
        tmp_dir = Path(tempfile.mkdtemp(prefix="vte_live_v24_"))
        ready = tmp_dir / "ready"

        win = Gtk.Window(title=f"folio v2.4 {scene} {cols}x{rows}")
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
        state["fb"] = GLib.timeout_add(8000, _snap)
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
