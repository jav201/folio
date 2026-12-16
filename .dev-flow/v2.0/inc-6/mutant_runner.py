"""Filled mutant runner for folio inc-6 (Built-in Bash Terminal Drawer).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-6/mutant_runner.py .dev-flow/inc-6/evidence/mutants.txt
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
        "raise SystemExit(pytest.main(['tests/test_inc6_core.py', 'tests/test_inc6_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-BASH-001",
        "bash_runner.py",
        "            if found and not _is_windows_stub_bash(found):",
        "            if found:",
    ),
    (
        "R-BASH-002",
        "bash_runner.py",
        "    out = _ANSI_STRING_SEQ_RE.sub(\"\", out)",
        "    out = out",
    ),
    (
        "R-BASH-003",
        "bash_runner.py",
        "            if safe_is_dir(cand):\n                resolved_cwd = cand",
        "            if False and safe_is_dir(cand):\n                resolved_cwd = cand",
    ),
    (
        "R-BASH-004",
        "tools.py",
        "    if pref == \"bash\":",
        "    if True:",
    ),
    (
        "R-BASH-005",
        "widgets.py",
        "        if delta < 0:\n            if not history:",
        "        if False and delta < 0:\n            if not history:",
    ),
    (
        "R-BASH-006",
        "app.py",
        "            and (not self.bash_drawer_open)",
        "            and True",
    ),
    (
        "R-BASH-007",
        "app.py",
        "            self.bash_runner.cancel(up_to_generation=gen)",
        "            pass",
    ),
    (
        "R-BASH-008",
        "app.py",
        "            with self.suspend():\n                proc = subprocess.run(argv, cwd=launch_cwd, check=False)",
        "            proc = subprocess.run(argv, cwd=launch_cwd, check=False)",
    ),
    (
        "R-BASH-009",
        "app.py",
        "            self.bookmarks.set_pref(\"command_shell\", self.command_shell_pref)",
        "            pass",
    ),
]


def validate(root):
    problems = []
    if not os.path.isdir(os.path.join(root, PACKAGE)):
        return [f"PACKAGE '{PACKAGE}' is not a folder under {root}"]
    if not ANCHORS:
        return ["ANCHORS is empty"]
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


def write(path, root, rerun):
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
