"""Capture 12 real GNOME VTE truecolor PNGs for folio Round 5 Dual-Folder (3 options x 2 scenes x 2 sizes)."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

os.environ["GDK_BACKEND"] = "x11"

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PY_BIN = os.environ.get("FOLIO_PYTHON") or shutil.which("python3") or "python3"


def capture_one(option: str, scene: str, cols: int, rows: int, out_png: Path) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="vte_dual5_"))
    ready = tmp_dir / "ready"

    win = Gtk.Window(title=f"folio r5 opt{option} {scene} {cols}x{rows}")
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
        f"PYTHONPATH={REPO / 'src'}",
    ])
    argv = [
        PY_BIN,
        str(HERE / "folio_dualfolder_proto.py"),
        "--option",
        option,
        "--scene",
        scene,
        "--ready-file",
        str(ready),
    ]
    term.spawn_sync(
        Vte.PtyFlags.DEFAULT,
        str(REPO),
        argv,
        env,
        GLib.SpawnFlags.DEFAULT,
        None,
        None,
    )
    win.show_all()
    state: dict[str, object] = {"done": False, "ready": False, "fallback_id": 0}

    def _snap() -> bool:
        if state["done"]:
            return False
        state["done"] = True
        fb = int(state["fallback_id"] or 0)
        if fb:
            GLib.source_remove(fb)
            state["fallback_id"] = 0
        gdk_win = term.get_window()
        if gdk_win is not None:
            alloc = term.get_allocation()
            pb = Gdk.pixbuf_get_from_window(gdk_win, 0, 0, alloc.width, alloc.height)
            if pb is not None:
                pb.savev(str(out_png), "png", [], [])
                print(f"CAPTURED {out_png.name} ({alloc.width}x{alloc.height}) ready={state['ready']}")
        win.destroy()
        Gtk.main_quit()
        return False

    def _poll() -> bool:
        if state["done"]:
            return False
        if ready.exists():
            state["ready"] = True
            GLib.timeout_add(300, _snap)
            return False
        return True

    GLib.timeout_add(100, _poll)
    state["fallback_id"] = GLib.timeout_add(6500, _snap)
    Gtk.main()
    shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    png_dir = HERE / "captures" / "png"
    plan = [
        ("A", "workbench", 200, 52),
        ("A", "workbench", 150, 44),
        ("A", "explorer", 200, 52),
        ("A", "explorer", 150, 44),
        ("B", "workbench", 200, 52),
        ("B", "workbench", 150, 44),
        ("B", "explorer", 200, 52),
        ("B", "explorer", 150, 44),
        ("C", "workbench", 200, 52),
        ("C", "workbench", 150, 44),
        ("C", "explorer", 200, 52),
        ("C", "explorer", 150, 44),
    ]
    for opt, scene, cols, rows in plan:
        capture_one(opt, scene, cols, rows, png_dir / f"opt{opt}__{scene}_{cols}x{rows}.png")


if __name__ == "__main__":
    main()
