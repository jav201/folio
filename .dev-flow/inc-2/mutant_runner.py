"""Filled mutant runner for folio inc-2 (copied from dev-flow scripts/mutant_runner_template.py).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-2/mutant_runner.py .dev-flow/inc-2/evidence/mutants.txt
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
        "raise SystemExit(pytest.main(['tests/test_inc2_core.py', 'tests/test_inc2_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-BK-001",
        "bookmarks.py",
        "        try:\n            abs_new = str(cand.resolve())\n        except (PermissionError, OSError, RuntimeError, ValueError) as exc:",
        "        try:\n            abs_new = str(cand.resolve())\n        except (ValueError,) as exc:",
    ),
    (
        "R-BK-002",
        "bookmarks.py",
        "    def is_pinned(self, path: str) -> bool:\n        self.load()\n        key = _safe_norm_key(path)\n        if not key:",
        "    def is_pinned(self, path: str) -> bool:\n        self.load()\n        key = norm_key(path)\n        if not key:",
    ),
    (
        "R-FO-001",
        "fileops.py",
        "    try:\n        dest_resolved = dest_path.resolve()\n    except (PermissionError, OSError, RuntimeError, ValueError) as exc:\n        return OperationPlan(verb_u, str(dest_path), policy, (), 0, 0, 0, None, destination_error=f\"Destination folder cannot be resolved: {exc}\")",
        "    try:\n        dest_resolved = dest_path.resolve()\n    except (ValueError,) as exc:\n        return OperationPlan(verb_u, str(dest_path), policy, (), 0, 0, 0, None, destination_error=f\"Destination folder cannot be resolved: {exc}\")",
    ),
    (
        "R-FO-002",
        "fileops.py",
        "def safe_create_folder(parent_dir: str | Path, folder_name: str) -> Path:\n    \"\"\"Create a single new subfolder inside `parent_dir`, refusing path traversal or duplicates.\"\"\"\n    if not is_valid_path_input(parent_dir):\n        raise FileOpError(\"Parent folder path is empty or invalid.\")\n    parent = Path(parent_dir)\n    if not safe_is_dir(parent):",
        "def safe_create_folder(parent_dir: str | Path, folder_name: str) -> Path:\n    \"\"\"Create a single new subfolder inside `parent_dir`, refusing path traversal or duplicates.\"\"\"\n    if not is_valid_path_input(parent_dir):\n        raise FileOpError(\"Parent folder path is empty or invalid.\")\n    parent = Path(parent_dir)\n    if not parent.is_dir():",
    ),
    (
        "R-QD-001",
        "widgets.py",
        "                cached_state = app.health_cache.get(bm.path)\n                offline = cached_state in {\"denied\", \"offline\"}",
        "                offline = not os.path.isdir(bm.path)",
    ),
    (
        "R-QD-002",
        "widgets.py",
        "        anchors: tuple[AnchorRoot, ...] = tuple(getattr(app, \"explorer_anchors\", ()) or ())",
        "        anchors: tuple[AnchorRoot, ...] = ()",
    ),
    (
        "R-QD-003",
        "app.py",
        "    def on_pin_health_message(self, message: PinHealthMessage) -> None:\n        if message.generation != self.pin_health_generation:\n            return",
        "    def on_pin_health_message(self, message: PinHealthMessage) -> None:\n        if False:\n            return",
    ),
    (
        "R-WB-001",
        "widgets.py",
        "        q_active = bool(app.filter_query.strip()) or show_hits\n        meta_bg = f\"on {pal['panel']}\"",
        "        q_active = bool(app.filter_query.strip()) or show_hits\n        meta_bg = \"\"",
    ),
    (
        "R-WB-002",
        "widgets.py",
        "        if entry.kind == \"folder\" and entry.state in {\"denied\", \"offline\"}:\n            return False",
        "        if False and entry.kind == \"folder\" and entry.state in {\"denied\", \"offline\"}:\n            return False",
    ),
    (
        "R-PB-001",
        "widgets.py",
        "        end_idx = min(total, self._offset + visible)\n        meta_bg = f\"on {pal['panel']}\"",
        "        end_idx = min(total, self._offset + visible)\n        meta_bg = \"\"",
    ),
    (
        "R-PB-002",
        "widgets.py",
        "        if 0 <= row_idx < len(listing.folders) and listing.folders[row_idx].access != \"ok\":\n            return",
        "        if False and 0 <= row_idx < len(listing.folders) and listing.folders[row_idx].access != \"ok\":\n            return",
    ),
    (
        "R-PB-003",
        "app.py",
        "        selectable = [e for e in entries if self._pane_b_entry_is_accessible(e)]",
        "        selectable = list(entries)",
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
