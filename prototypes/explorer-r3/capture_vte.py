"""Capture 9 real GNOME VTE truecolor PNGs for folio Round 3 Explorer options."""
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
_DEFAULT_PY = Path.home() / "miniforge3" / "envs" / "venv" / "bin" / "python"
PY_BIN = os.environ.get("FOLIO_PYTHON") or (str(_DEFAULT_PY) if _DEFAULT_PY.exists() else (shutil.which("python3") or "python3"))


def capture_one(option: str, scene: str, cols: int, rows: int, out_png: Path) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="vte_exp3_"))
    ready = tmp_dir / "ready"

    win = Gtk.Window(title=f"folio r3 opt{option} {scene}")
    win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
    win.set_resizable(False)
    win.set_decorated(False)

    term = Vte.Terminal()
    term.set_font(Pango.FontDescription("DejaVu Sans Mono 13"))
    term.set_size(cols, rows)
    bg, fg = Gdk.RGBA(), Gdk.RGBA()
    bg.parse("#0d0d0d")
    fg.parse("#f2f2f2")
    term.set_colors(fg, bg, [])
    win.add(term)
    win.show_all()

    env = [
        f"PATH={os.environ.get('PATH', '/usr/bin:/bin')}",
        f"HOME={os.environ.get('HOME', '/tmp')}",
        f"PYTHONPATH={REPO / 'src'}",
        "TERM=xterm-256color",
        "COLORTERM=truecolor",
        "PYTHONDONTWRITEBYTECODE=1",
    ]
    term.spawn_sync(
        Vte.PtyFlags.DEFAULT,
        str(REPO),
        [PY_BIN, str(HERE / "folio_explorer_proto.py"), "--option", option, "--scene", scene, "--ready-file", str(ready)],
        env,
        GLib.SpawnFlags.DEFAULT,
        None,
        None,
    )

    state = {"ticks": 0, "done": False}

    def _poll() -> bool:
        state["ticks"] += 1
        if ready.exists() or state["ticks"] > 90:
            if not state["done"]:
                state["done"] = True
                GLib.timeout_add(320, _snap)
            return False
        return True

    def _snap() -> bool:
        alloc = term.get_allocation()
        gwin = term.get_window()
        if gwin is not None:
            pb = Gdk.pixbuf_get_from_window(gwin, 0, 0, alloc.width, alloc.height)
            if pb is not None:
                pb.savev(str(out_png), "png", [], [])
                print(f"CAPTURED {out_png.name} ({pb.get_width()}x{pb.get_height()}) ready={ready.exists()}", flush=True)
        win.destroy()
        Gtk.main_quit()
        return False

    GLib.timeout_add(100, _poll)
    Gtk.main()
    shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    png_dir = HERE / "captures" / "png"
    jobs = [
        ("1", "browse", 120, 34, png_dir / "opt1__browse_120x34.png"),
        ("1", "finder", 120, 34, png_dir / "opt1__finder_120x34.png"),
        ("1", "browse", 80, 24, png_dir / "opt1__browse_80x24.png"),
        ("2", "browse", 120, 34, png_dir / "opt2__browse_120x34.png"),
        ("2", "finder", 120, 34, png_dir / "opt2__finder_120x34.png"),
        ("2", "browse", 80, 24, png_dir / "opt2__browse_80x24.png"),
        ("3", "browse", 120, 34, png_dir / "opt3__browse_120x34.png"),
        ("3", "finder", 120, 34, png_dir / "opt3__finder_120x34.png"),
        ("3", "browse", 80, 24, png_dir / "opt3__browse_80x24.png"),
    ]
    for opt, scene, cols, rows, path in jobs:
        capture_one(opt, scene, cols, rows, path)


if __name__ == "__main__":
    main()
