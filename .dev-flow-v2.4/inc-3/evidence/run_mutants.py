"""inc-3 mutant battery runner derived from dev-flow/scripts/mutant_runner_template.py."""
import os
import shutil
import subprocess
import sys
import tempfile

PACKAGE = "src/folio"
PY = "/home/javiergranados/miniforge3/envs/deskenv/bin/python"
TEST_ARGV = [
    PY,
    "-c",
    (
        "import os, sys, pytest; "
        "src_dir = os.path.abspath('src'); "
        "sys.path.insert(0, src_dir); "
        "import folio; "
        "assert os.path.abspath(folio.__file__).startswith(src_dir), folio.__file__; "
        "sys.exit(pytest.main(['tests/test_v24_inc3_clipboard_and_help.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-CLP-001/1",
        "app.py",
        "        self._file_clipboard = (mode, sources)\n        self._clipboard_generation += 1",
        "        self.push_screen(OperationReviewModal('MOVE' if mode == 'CUT' else 'COPY', list(sources), self._default_destination()))",
    ),
    (
        "R-CLP-001/2",
        "app.py",
        "                if sub is not None and sub.access != \"ok\":\n                    return ()",
        "                if False and sub is not None and sub.access != \"ok\":\n                    return ()",
    ),
    (
        "R-CLP-002/1",
        "app.py",
        "            if isinstance(focused, (Input, TextArea)):\n                return True",
        "            if False and isinstance(focused, (Input, TextArea)):\n                return True",
    ),
    (
        "R-CLP-002/2",
        "app.py",
        "        if bool(getattr(self, \"bash_running\", False)) or self._is_bash_focused():\n            return True",
        "        if False:\n            return True",
    ),
    (
        "R-CLP-003/1",
        "app.py",
        "    def _active_paste_destination(self) -> str:\n        if self._is_pane_b_active():\n            return self.pane_b_dir or \"\"",
        "    def _active_paste_destination(self) -> str:\n        if False:\n            return self.pane_b_dir or \"\"",
    ),
    (
        "R-CLP-003/2",
        "app.py",
        "        if cur is not None and is_valid_path_input(cur.path):\n            return cur.path if cur.kind == \"folder\" else str(Path(cur.path).parent)",
        "        if cur is not None:\n            return cur.path if cur.kind == \"folder\" else str(Path(cur.path).parent)",
    ),
    (
        "R-CLP-004/1",
        "app.py",
        "        if needs_review:",
        "        if True:",
    ),
    (
        "R-CLP-004/2",
        "app.py",
        "                and self._file_clipboard[0] == \"CUT\"\n                and clipboard_generation == self._clipboard_generation",
        "                and self._file_clipboard[0] == \"CUT\"",
    ),
    (
        "R-CLP-004/3",
        "app.py",
        "    def on_paste_finished_message(self, message: PasteFinishedMessage) -> None:\n        self._paste_in_flight = False",
        "    def on_paste_finished_message(self, message: PasteFinishedMessage) -> None:\n        pass",
    ),
    (
        "R-CLP-005/1",
        "app.py",
        "            or plan.collision_count > 0\n            or bool(plan.space_warning)",
        "            or False\n            or bool(plan.space_warning)",
    ),
    (
        "R-CLP-005/2",
        "app.py",
        "            or plan.collision_count > 0\n            or bool(plan.space_warning)",
        "            or plan.collision_count > 0\n            or False",
    ),
    (
        "R-CLP-006/1",
        "widgets.py",
        "        if fid != \"filter-input\" and file_clip is not None:",
        "        if False and fid != \"filter-input\" and file_clip is not None:",
    ),
    (
        "R-CLP-006/2",
        "app.py",
        "        self._file_clipboard = None\n        self._clipboard_generation += 1\n        self._explorer_dossier_sig = None\n        if announce and count > 0:",
        "        self._clipboard_generation += 1\n        self._explorer_dossier_sig = None\n        if announce and count > 0:",
    ),
    (
        "R-CLP-007",
        "widgets.py",
        "        Binding(\"V\", \"toggle_visual\", \"Visual range\", show=False),\n        Binding(\"ctrl+a\", \"select_all\", \"Select all\", show=False),",
        "        Binding(\"v\", \"toggle_visual\", \"Visual range\", show=False),\n        Binding(\"ctrl+a\", \"select_all\", \"Select all\", show=False),",
    ),
    (
        "R-HLP-001",
        "op_modals.py",
        "            (\"Alt+R\", \"Toggle regex search mode\", \"toggle_search_regex\"),\n",
        "",
    ),
    (
        "R-HLP-002/1",
        "op_modals.py",
        "        if act not in documented:\n            undocumented.add(act)",
        "        if False and act not in documented:\n            undocumented.add(act)",
    ),
    (
        "R-HLP-002/2",
        "op_modals.py",
        "        if not target or target not in primary_actions:\n            phantom.add(alias)\n            continue",
        "        if False:\n            phantom.add(alias)\n            continue",
    ),
]


def validate(root):
    bad = []
    for name, rel, old, _ in ANCHORS:
        path = os.path.join(root, PACKAGE, rel)
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        if text.count(old) != 1:
            bad.append(f"{name}: {rel} does not hold the anchor exactly once (count={text.count(old)})")
    return bad


def scratch_run(root, edit=None):
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "tree")
        shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
        if edit:
            edit(work)
        run = subprocess.run(
            TEST_ARGV,
            cwd=work,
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


def write(path, root, rerun, only=None):
    selected = [a for a in ANCHORS if only is None or a[0] in only]
    lines = [] if rerun else [f"mutant-run: {len(ANCHORS)} mutant(s)"]
    for anchor in selected:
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
    only = None
    if len(args) >= 3 and args[1] == "--only":
        only = set(args[2:])
        args = [args[0]]
    if len(args) != 1:
        print("usage: run_mutants.py <batch>/<inc>/evidence/mutants.txt [--only <name>...]", file=sys.stderr)
        return 2
    rerun = os.path.isfile(args[0]) and os.path.getsize(args[0]) > 0
    if only is not None and not rerun:
        print("--only requires an existing transcript for rerun append", file=sys.stderr)
        return 2
    bad = validate(os.getcwd()) + (unknown_names(args[0]) if rerun else [])
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 2
    why = baseline(os.getcwd())
    if why:
        print(f"the tests do not pass on the unmutated copy: fix the test command ({why})", file=sys.stderr)
        return 2
    return write(args[0], os.getcwd(), rerun, only=only)


if __name__ == "__main__":
    sys.exit(main())
