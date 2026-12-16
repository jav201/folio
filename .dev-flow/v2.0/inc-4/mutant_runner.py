"""Filled mutant runner for folio inc-4 (copied from dev-flow scripts/mutant_runner_template.py).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-4/mutant_runner.py .dev-flow/inc-4/evidence/mutants.txt
"""
import os
import shutil
import subprocess
import sys
import tempfile

PACKAGE = "src/folio"
TEST_ARGV = [
    "/home/javiergranados/miniforge3/envs/deskenv/bin/python",
    "-c",
    (
        "import sys, pytest; "
        "sys.path.insert(0, 'src'); "
        "raise SystemExit(pytest.main(['tests/test_inc4_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-RAIL-001",
        "explorer_widgets.py",
        "        # 3. RECOMMENDED Smart Places section\n        if place_entries and places_avail >= 2 and line_y < h:",
        "        # 3. RECOMMENDED Smart Places section\n        if False and place_entries and places_avail >= 2 and line_y < h:",
    ),
    (
        "R-RAIL-002",
        "explorer_widgets.py",
        "            for line_y, _item_idx, clicked_kind, clicked_path, access in self._row_kinds:\n                if line_y == event.y:\n                    if access != \"ok\":\n                        return\n                    target_key = _safe_norm_key(clicked_path)\n                    live_items = app.explorer_places_rail_items()\n                    live_idx = -1\n                    for idx, it in enumerate(live_items):\n                        if it[0] == clicked_kind and _safe_norm_key(it[2]) == target_key:\n                            if it[4] != \"ok\":\n                                return",
        "            for line_y, _item_idx, clicked_kind, clicked_path, access in self._row_kinds:\n                if line_y == event.y:\n                    target_key = _safe_norm_key(clicked_path)\n                    live_items = app.explorer_places_rail_items()\n                    live_idx = -1\n                    for idx, it in enumerate(live_items):\n                        if it[0] == clicked_kind and _safe_norm_key(it[2]) == target_key:\n                            if False and it[4] != \"ok\":\n                                return",
    ),
    (
        "R-RAIL-003",
        "app.py",
        "        try:\n            bm = self.bookmarks.pin(resolved, label=_single_line(label), group=grp)",
        "        try:\n            bm = self.bookmarks.pins[0] if self.bookmarks.pins else self.bookmarks.pin(resolved, label=_single_line(label), group=grp)",
    ),
    (
        "R-RAIL-004",
        "app.py",
        "        try:\n            dismissed = self.bookmarks.dismiss_place(path)",
        "        try:\n            dismissed = True",
    ),
    (
        "R-CLIP-001",
        "explorer_widgets.py",
        "        if clip_entries and line_y < h:",
        "        if False and clip_entries and line_y < h:",
    ),
    (
        "R-LEG-001",
        "widgets.py",
        "        places_rail_focused = (\n            fid == \"explorer-parent\"\n            and not getattr(app, \"explorer_finder_active\", False)\n            and bool(places_rail_fn() if callable(places_rail_fn) else False)\n        )",
        "        places_rail_focused = False",
    ),
    (
        "R-HUB-001",
        "op_modals.py",
        "        include_places = (q in {\"\", \"#all\", \"#\", \"#auto\"}) or (\n            not q.startswith(\"#\") and q not in {\"offline\", \"archived\"}\n        )",
        "        include_places = False",
    ),
    (
        "R-HUB-002",
        "op_modals.py",
        "        if entry[0] != \"root\":\n            app.log_event(\"Smart Places cannot be archived · press Alt+X to hide instead\")\n            return",
        "        if False and entry[0] != \"root\":\n            app.log_event(\"Smart Places cannot be archived · press Alt+X to hide instead\")\n            return",
    ),
]


def validate(root):
    """-> one line per broken anchor or missing package."""
    problems = []
    if not os.path.isdir(os.path.join(root, PACKAGE)):
        return [f"PACKAGE '{PACKAGE}' is not a folder under {root}"]
    if not ANCHORS:
        return ["ANCHORS is empty: add one (name, file, old, new) per requirement"]
    seen = set()
    for name, rel, old, new in ANCHORS:
        if name in seen:
            problems.append(f"{name}: duplicate mutant name")
        seen.add(name)
        path = os.path.join(root, PACKAGE, rel)
        if not os.path.isfile(path):
            problems.append(f"{name}: {os.path.join(PACKAGE, rel)} does not exist")
            continue
        text = open(path, encoding="utf-8").read()
        count = text.count(old)
        if count != 1:
            problems.append(f"{name}: old text appears {count} time(s) in {rel} (need 1)")
        if old == new:
            problems.append(f"{name}: old and new are identical")
    return problems


def scratch_run(root, edit=None):
    """Copy root into a fresh tempdir, apply edit(work) if given, run TEST_ARGV -> (returncode, last_line)."""
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "work")
        shutil.copytree(
            root,
            work,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "prototypes", ".pytest_cache", "captures", "docs"),
        )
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
    """-> the reason the test command is not green on the unmutated copy, or ''."""
    try:
        code, last = scratch_run(root)
    except subprocess.TimeoutExpired:
        return f"no verdict within {TIMEOUT} s"
    except OSError as e:
        return f"the test command cannot start: {e.strerror}"
    return f"exit {code}: {last}" if code else ""


def run_one(root, anchor):
    """-> (verdict, detail) of one mutant, run in a scratch copy of root."""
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
    """-> one line per name of ANCHORS that the existing transcript has no verdict line for."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return [
        f"{a[0]}: the transcript does not hold that name; a changed battery is run whole into a new transcript"
        for a in ANCHORS
        if not any(x.startswith(f"{a[0]}: ") for x in text.split("\n"))
    ]


def write(path, root, rerun):
    """Run every anchor; write the blocks (with the header on a first run) to path, appending on a re-run."""
    lines = [] if rerun else [f"mutant-run: {len(ANCHORS)} mutant(s)"]
    for anchor in ANCHORS:
        verdict, detail = run_one(root, anchor)
        print(f"{anchor[0]}: {verdict} ({detail})", flush=True)
        lines += [f"{anchor[0]}: {verdict}", f"    {detail}", ""]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a" if rerun else "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return 0


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: mutant_runner.py <batch>/<inc>/evidence/mutants.txt", file=sys.stderr)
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
    return write(args[0], os.getcwd(), rerun)


if __name__ == "__main__":
    sys.exit(main())
