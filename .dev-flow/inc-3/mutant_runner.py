"""Filled mutant runner for folio inc-3 (copied from dev-flow scripts/mutant_runner_template.py).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-3/mutant_runner.py .dev-flow/inc-3/evidence/mutants.txt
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
        "raise SystemExit(pytest.main(['tests/test_inc3_core.py', 'tests/test_inc3_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-PL-001",
        "places.py",
        "    while queue:\n        if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds or visited >= max_dirs:\n            break",
        "    while False and queue:\n        if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds or visited >= max_dirs:\n            break",
    ),
    (
        "R-PL-002",
        "places.py",
        "    total = len(data)\n    if total < _LNK_HEADER_SIZE:\n        return None",
        "    total = len(data)\n    if False and total < _LNK_HEADER_SIZE:\n        return None",
    ),
    (
        "R-PL-003",
        "places.py",
        "    netloc = urllib.parse.unquote(parsed.netloc)\n    raw_path = urllib.parse.unquote(parsed.path)",
        "    netloc = parsed.netloc\n    raw_path = parsed.path",
    ),
    (
        "R-PL-004",
        "places.py",
        "        key = _place_norm_key(cand.path, platform_name=plat)\n        if not key or key in excluded:\n            continue",
        "        key = _place_norm_key(cand.path, platform_name=plat)\n        if not key:\n            continue",
    ),
    (
        "R-PL-005",
        "places.py",
        "    if \"\\x00\" in raw_text or len(raw_text) > 4096:\n        return None",
        "    if \"\\x00\" in raw_text:\n        return ClipboardPath(path=raw_text, target_dir=raw_text, is_file=False, is_remote=False)",
    ),
    (
        "R-BK-003",
        "bookmarks.py",
        "        self._dismissed_places = dismissed",
        "        self._dismissed_places = []",
    ),
    (
        "R-JMP-001",
        "op_modals.py",
        "    def action_tab_complete(self) -> None:\n        inp = self.query_one(\"#jump-input\", Input)",
        "    def action_tab_complete(self) -> None:\n        return\n        inp = self.query_one(\"#jump-input\", Input)",
    ),
    (
        "R-JMP-002",
        "op_modals.py",
        "        access = probe_dir_access(resolved)\n        if access != \"ok\":",
        "        access = probe_dir_access(resolved)\n        if False and access != \"ok\":",
    ),
    (
        "R-JMP-003",
        "app.py",
        "        pane = self._active_nav_pane()\n        if pane == \"pane_b\":",
        "        pane = self._active_nav_pane()\n        if False and pane == \"pane_b\":",
    ),
    (
        "R-NAV-001",
        "app.py",
        "        if self._nav_replaying or pane not in self._nav_back:\n            return",
        "        if pane not in self._nav_back:\n            return",
    ),
    (
        "R-PL-006",
        "app.py",
        "    def on_places_discovered_message(self, message: PlacesDiscoveredMessage) -> None:\n        if message.generation != self.places_generation:\n            return",
        "    def on_places_discovered_message(self, message: PlacesDiscoveredMessage) -> None:\n        if False:\n            return",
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
