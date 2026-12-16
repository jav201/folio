"""Capture real GNOME VTE truecolor PNGs of the live folio v2.2 Option A Compare TUI.

Renders the real FolioApp + CompareScreen + CompareExportModal over realistic
engineering release folders (EV_MOTOR_V41 vs EV_MOTOR_V42) at wide desktop
(150x44) and laptop (120x34) sizes across 4 live states:
  1. folder_compare  (symmetric Left | Status | Right table; wide MODIFIED vs narrow tucked)
  2. file_diff       (Option A full-width Side-by-Side intra-line diff)
  3. hex_diff        (64 KB Binary Hex Diff — spaced 150x44 vs compact+ASCII 120x34)
  4. export_modal    (Option A centered Export Report modal)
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


def _build_demo_workspace(base: Path) -> tuple[Path, Path]:
    left = base / "EV_MOTOR_V41"
    right = base / "EV_MOTOR_V42"
    for d in (
        left / "src",
        left / "cal",
        left / "fw",
        left / "docs",
        right / "src",
        right / "cal",
        right / "fw",
        right / "docs",
    ):
        d.mkdir(parents=True, exist_ok=True)

    c_left = "\n".join(
        [
            "static int32_t clamp_phase_torque(const InvState *st, int32_t req_nm) {",
            "    const int32_t temp_c = st->igbt_temp_c;",
            "    int32_t max_nm = TORQUE_LIM_410;  /* peak 410 Nm */",
            "    if (temp_c >= 115) {",
            "        max_nm = (max_nm * 70) / 100;",
            "    }",
            "    if (req_nm > max_nm) {",
            "        return max_nm;",
            "    }",
            "    /* legacy v41 deadband workaround */",
            "    if (req_nm > -2 && req_nm < 2) { return 0; }",
            "    return (req_nm < -max_nm) ? -max_nm : req_nm;",
            "}",
            "",
            "uint16_t get_fw_cal_crc16(void) { return 0xA41C; }",
        ]
    ) + "\n"
    c_right = "\n".join(
        [
            "static int32_t clamp_phase_torque(const InvState *st, int32_t req_nm) {",
            "    const int32_t temp_c = st->igbt_temp_c;",
            "    int32_t max_nm = TORQUE_LIM_420;  /* peak 420 Nm */",
            "    if (temp_c >= 110 && st->coolant_flow_lpm < 6) {",
            "        max_nm = (max_nm * 65) / 100;  /* early derate */",
            "    }",
            "    if (st->dc_bus_mv < DC_UNDERVOLT_MV) {",
            "        return safe_ramp_down(st, req_nm, RAMP_FAST_MS);",
            "    }",
            "    if (req_nm > max_nm) {",
            "        return max_nm;",
            "    }",
            "    return (req_nm < -max_nm) ? -max_nm : req_nm;",
            "}",
            "",
            "uint16_t get_fw_cal_crc16(void) { return 0xB92F; }",
        ]
    ) + "\n"
    (left / "src" / "inverter_ctrl.c").write_text(c_left, encoding="utf-8")
    (right / "src" / "inverter_ctrl.c").write_text(c_right, encoding="utf-8")

    (left / "cal" / "torque_map.a2l").write_text("TORQUE_MAX 410\nTEMP_DERATE 115\n", encoding="utf-8")
    (right / "cal" / "torque_map.a2l").write_text("TORQUE_MAX 420\nTEMP_DERATE 110\nFLOW_MIN 6\n", encoding="utf-8")

    fw_l = bytearray(b"S3\x15\x00\x00\x10\x00EV41\x00\x01\x9a\x00K" * 16)
    fw_r = bytearray(fw_l)
    fw_r[10] = ord("2")
    fw_r[13] = 0xA4
    fw_r[15] = 0x40
    fw_r[32 + 10] = ord("2")
    fw_r[48 + 7] = 0x02
    (left / "fw" / "inverter_fw.bin").write_bytes(bytes(fw_l))
    (right / "fw" / "inverter_fw.bin").write_bytes(bytes(fw_r))
    os.utime(left / "fw" / "inverter_fw.bin", (1734000000, 1734000000))
    os.utime(right / "fw" / "inverter_fw.bin", (1734200000, 1734200000))

    (left / "docs" / "legacy_cal.md").write_text("# Legacy v41 calibration\n", encoding="utf-8")
    (right / "docs" / "release_notes_v42.md").write_text("# Release Notes v42\n", encoding="utf-8")
    (left / "src" / "pwm_driver.c").write_text("void pwm_init(void) {}\n", encoding="utf-8")
    (right / "src" / "pwm_driver.c").write_text("void pwm_init(void) {}\n", encoding="utf-8")
    (left / "README.md").write_text("EV Motor Release\n", encoding="utf-8")
    (right / "README.md").write_text("EV Motor Release\n", encoding="utf-8")
    return left, right


def _run_child_app(scene: str, ready_file: str) -> None:
    sys.path.insert(0, str(REPO / "src"))
    from folio.app import FolioApp
    from folio.compare_screen import CompareExportModal, CompareScreen
    from folio.compare_widgets import CompareFileDiffView, CompareFolderTable

    tmp_root = Path(tempfile.mkdtemp(prefix="folio_vte_cmp_"))
    left, right = _build_demo_workspace(tmp_root)

    class _LiveCaptureApp(FolioApp):
        def on_mount(self) -> None:
            super().on_mount()
            if scene == "file_diff":
                scr = CompareScreen(
                    str(left / "src" / "inverter_ctrl.c"),
                    str(right / "src" / "inverter_ctrl.c"),
                    initial_kind="file",
                )
            elif scene == "hex_diff":
                scr = CompareScreen(
                    str(left / "fw" / "inverter_fw.bin"),
                    str(right / "fw" / "inverter_fw.bin"),
                    initial_kind="file",
                )
            else:
                scr = CompareScreen(str(left), str(right), initial_kind="folder", mode="content")
            self.push_screen(scr)
            self._cap_screen = scr
            self._cap_export_pushed = False
            self.set_interval(0.1, self._cap_poll)

        def _cap_poll(self) -> None:
            scr = self._cap_screen
            if scene == "folder_compare":
                tbl = scr.query_one("#cmp-folder-table", CompareFolderTable)
                if not scr._folder_busy and len(tbl.rows) >= 5:
                    Path(ready_file).write_text("ready\n", encoding="utf-8")
            elif scene == "export_modal":
                tbl = scr.query_one("#cmp-folder-table", CompareFolderTable)
                if not scr._folder_busy and len(tbl.rows) >= 5 and not self._cap_export_pushed:
                    self._cap_export_pushed = True
                    scr.action_open_export()
                elif isinstance(self.screen, CompareExportModal):
                    Path(ready_file).write_text("ready\n", encoding="utf-8")
            elif scene == "file_diff":
                fv = scr.query_one("#cmp-file-view", CompareFileDiffView)
                if not scr._file_busy and fv.diff_result is not None and fv.view_mode == "split":
                    Path(ready_file).write_text("ready\n", encoding="utf-8")
            elif scene == "hex_diff":
                fv = scr.query_one("#cmp-file-view", CompareFileDiffView)
                if not scr._file_busy and fv.hex_result is not None and fv.view_mode == "hex":
                    Path(ready_file).write_text("ready\n", encoding="utf-8")

    app = _LiveCaptureApp(
        initial_path=str(tmp_root),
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
    scenes = ("folder_compare", "file_diff", "hex_diff", "export_modal")
    sizes = ((150, 44), (120, 34))

    for scene in scenes:
        for cols, rows in sizes:
            out_png = OUT_DIR / f"live_{scene}_{cols}x{rows}.png"
            tmp_dir = Path(tempfile.mkdtemp(prefix="vte_live_cmp_"))
            ready = tmp_dir / "ready"

            win = Gtk.Window(title=f"folio v2.2 {scene} {cols}x{rows}")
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
