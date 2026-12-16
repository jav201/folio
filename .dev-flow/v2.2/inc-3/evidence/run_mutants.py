"""Mutant runner for folio v2.2 inc-3 (based on dev-flow scripts/mutant_runner_template.py)."""
import os
import shutil
import subprocess
import sys
import tempfile

PACKAGE = "src/folio"
TEST_ARGV = [
    "/home/javiergranados/miniforge3/envs/deskenv/bin/python",
    "-m",
    "pytest",
    "tests/test_v22_inc3_ui.py",
    "tests/test_v22_inc3_export_ui.py",
    "-x",
    "-q",
]
TIMEOUT = 150
ANCHORS = [
    (
        "R-CMPU-001",
        "app.py",
        '        if resolution in {"folder", "file"}:',
        '        if False and resolution in {"folder", "file"}:',
    ),
    (
        "R-CMPU-002",
        "app.py",
        "    def action_compare(self) -> None:\n"
        "        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):\n"
        "            return",
        "    def action_compare(self) -> None:\n"
        "        if False and (isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input)):\n"
        "            return",
    ),
    (
        "R-CMPU-003",
        "compare_screen.py",
        "        if gen != self._folder_gen:\n            return",
        "        if False and gen != self._folder_gen:\n            return",
    ),
    (
        "R-CMPU-004",
        "compare_widgets.py",
        "    mtime_w = 12 if side_w >= WIDE_MTIME_SIDE_MIN else 0",
        "    mtime_w = 12",
    ),
    (
        "R-CMPU-005",
        "compare_screen.py",
        "    def action_set_filter(self, kind: str) -> None:\n"
        '        if isinstance(self.focused, Input) or self.active_view != "folder":\n'
        "            return",
        "    def action_set_filter(self, kind: str) -> None:\n"
        '        if False and (isinstance(self.focused, Input) or self.active_view != "folder"):\n'
        "            return",
    ),
    (
        "R-CMPU-006",
        "compare_screen.py",
        "    def action_toggle_unified(self) -> None:\n"
        '        if isinstance(self.focused, Input) or self.active_view != "file":\n'
        "            return",
        "    def action_toggle_unified(self) -> None:\n"
        "        return",
    ),
    (
        "R-CMPU-007",
        "compare_screen.py",
        '        if res.status in {"binary", "oversized"} and hex_res is not None:',
        '        if False and res.status in {"binary", "oversized"} and hex_res is not None:',
    ),
    (
        "R-CMPU-008",
        "compare_screen.py",
        "            target_row = file_view.step_active_hunk(direction)",
        "            target_row = None",
    ),
    (
        "R-CMPU-009",
        "compare_screen.py",
        "            self.app.push_screen(modal, self._on_sync_modal_done)",
        "            self._on_sync_modal_done(\n"
        "                execute_compare_row_copy(\n"
        "                    src_path,\n"
        "                    dest_parent,\n"
        '                    dest_root=self.right_root if direction == "left_to_right" else self.left_root,\n'
        '                    policy="overwrite",\n'
        "                    needs_mkdir=needs_mkdir,\n"
        "                )\n"
        "            )",
    ),
    (
        "R-CMPU-010",
        "compare_screen.py",
        "        self.app.push_screen(\n"
        "            hunk_modal,\n"
        "            lambda confirmed: self._on_hunk_confirm_done(confirmed, diff_snapshot, hunk_id, direction),\n"
        "        )",
        "        self._on_hunk_confirm_done(True, diff_snapshot, hunk_id, direction)",
    ),
    (
        "R-CMPU-011",
        "compare_screen.py",
        "            if self._folder_busy:\n"
        '                self._set_notice("Export unavailable while folder scan is running.")\n'
        "                return",
        "            if False and self._folder_busy:\n"
        '                self._set_notice("Export unavailable while folder scan is running.")\n'
        "                return",
    ),
    (
        "R-CMPU-012",
        "compare_screen.py",
        "        path_inp.value = update_export_path_extension(\n"
        "            path_inp.value,\n"
        "            fmt,\n"
        "            self._left_root,\n"
        "            self._right_root,\n"
        "            default_dir=self._default_dir,\n"
        "        )",
        "        path_inp.value = path_inp.value",
    ),
    (
        "R-CMPU-013",
        "compare_screen.py",
        "        if not result.ok:\n"
        "            self._set_controls_disabled(False)",
        "        if False and not result.ok:\n"
        "            self._set_controls_disabled(False)",
    ),
    (
        "R-CMPU-014",
        "app.py",
        "        def _on_compare_done(modified: bool | None) -> None:\n"
        "            if modified:\n"
        '                self.log_event("Compare finished with changes · rescanning")\n'
        "                self.action_rescan(force=True)",
        "        def _on_compare_done(modified: bool | None) -> None:\n"
        "            if False and modified:\n"
        '                self.log_event("Compare finished with changes · rescanning")\n'
        "                self.action_rescan(force=True)",
    ),
]


def validate(root):
    bad = []
    for name, rel, old, new in ANCHORS:
        path = os.path.join(root, PACKAGE, rel)
        if not os.path.isfile(path):
            bad.append(f"{name}: missing {path}")
            continue
        text = open(path, encoding="utf-8").read()
        count = text.count(old)
        if count != 1:
            bad.append(f"{name}: anchor matched {count} times in {rel} (must match exactly 1)")
    return bad


def scratch_run(root, edit=None):
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "tree")
        shutil.copytree(
            root,
            work,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "prototypes"),
        )
        if edit:
            edit(work)
        env = os.environ.copy()
        env["PYTHONPATH"] = os.path.join(work, "src")
        run = subprocess.run(
            TEST_ARGV,
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT,
        )
    last = (run.stdout + run.stderr).strip().splitlines()[-1:] or ["no output"]
    return run.returncode, last[0]


def baseline(root):
    try:
        code, last = scratch_run(root)
    except subprocess.TimeoutExpired:
        return f"no verdict within {TIMEOUT} s"
    except OSError as e:
        return f"the test command cannot start: {e.strerror}"
    return f"exit {code}: {last}" if code else ""


def run_one(root, anchor):
    name, rel, old, new = anchor

    def mutate(work):
        path = os.path.join(work, PACKAGE, rel)
        text = open(path, encoding="utf-8").read()
        open(path, "w", encoding="utf-8", newline="\n").write(text.replace(old, new, 1))

    try:
        code, last = scratch_run(root, mutate)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", f"no verdict within {TIMEOUT} s"
    return ("KILLED" if code else "SURVIVED"), last


def unknown_names(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return [
        f"{a[0]}: the transcript does not hold that name; a changed battery is run whole into a new transcript"
        for a in ANCHORS
        if not any(x.startswith(f"{a[0]}: ") for x in text.split("\n"))
    ]


def write(path, root, rerun, selected=None):
    targets = [a for a in ANCHORS if selected is None or a[0] in selected]
    lines = [] if rerun else [f"mutant-run: {len(ANCHORS)} mutant(s)"]
    for anchor in targets:
        verdict, detail = run_one(root, anchor)
        lines += [f"{anchor[0]}: {verdict}", f"    {detail}", ""]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a" if rerun else "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    selected = None
    if "--only" in args:
        idx = args.index("--only")
        selected = set(args[idx + 1 :])
        args = args[:idx]
    if len(args) != 1:
        print("usage: run_mutants.py <batch>/<inc>/evidence/mutants.txt [--only ID ...]", file=sys.stderr)
        return 2
    rerun = os.path.isfile(args[0]) and os.path.getsize(args[0]) > 0
    bad = validate(os.getcwd()) + (unknown_names(args[0]) if rerun else [])
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 2
    why = baseline(os.getcwd())
    if why:
        print(f"the tests do not pass on the unmutated copy: fix the test command ({why})", file=sys.stderr)
        return 2
    return write(args[0], os.getcwd(), rerun, selected=selected)


if __name__ == "__main__":
    sys.exit(main())
