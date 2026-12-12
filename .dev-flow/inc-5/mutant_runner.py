"""Filled mutant runner for folio inc-5 (Unified Search 2.0).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-5/mutant_runner.py .dev-flow/inc-5/evidence/mutants.txt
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
        "raise SystemExit(pytest.main(['tests/test_inc5_core.py', 'tests/test_inc5_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-SRCH-001",
        "search.py",
        "    extensions = _normalize_ext_list(ext_pieces)",
        "    extensions = ()",
    ),
    (
        "R-SRCH-002",
        "explorer.py",
        "                    if norm_exts:\n                        if real_dir or not matches_extensions(name, norm_exts):\n                            continue",
        "                    if False and norm_exts:\n                        if real_dir or not matches_extensions(name, norm_exts):\n                            continue",
    ),
    (
        "R-SRCH-003",
        "search.py",
        "    if ext in _PDF_EXTS:\n        pdf_text, pdf_status = _extract_pdf_text(path, native_p, cancel_event=cancel_event)",
        "    if False and ext in _PDF_EXTS:\n        pdf_text, pdf_status = _extract_pdf_text(path, native_p, cancel_event=cancel_event)",
    ),
    (
        "R-SRCH-004",
        "search.py",
        "    argv.extend([\"--\", query.pattern, root_abs])",
        "    argv.extend([query.pattern, root_abs])",
    ),
    (
        "R-SRCH-005",
        "search.py",
        "                if cur_no < lo:\n                    continue",
        "                if False and cur_no < lo:\n                    continue",
    ),
    (
        "R-SRCH-006",
        "app.py",
        "        if self.search_input_mode == \"content\":\n            lbl = \" CONT \" if narrow else \" CONTENT \"",
        "        if False and self.search_input_mode == \"content\":\n            lbl = \" CONT \" if narrow else \" CONTENT \"",
    ),
    (
        "R-SRCH-007",
        "app.py",
        "        show_strip = bool(self.search_regex_mode)",
        "        show_strip = False",
    ),
    (
        "R-SRCH-008",
        "app.py",
        "        if ev.generation != self.explorer_content_generation or not self.explorer_content_active:\n            return",
        "        if False and (ev.generation != self.explorer_content_generation or not self.explorer_content_active):\n            return",
    ),
    (
        "R-SRCH-009",
        "explorer_widgets.py",
        "        hdr_bg = f\"on {pal['elevated']}\"\n        hdr1 = Text(no_wrap=True, overflow=\"crop\")",
        "        hdr_bg = \"\"\n        hdr1 = Text(no_wrap=True, overflow=\"crop\")",
    ),
    (
        "R-SRCH-010",
        "app.py",
        "        if self._has_active_content_matches_for_nav():\n            self.action_next_content_match()",
        "        if False and self._has_active_content_matches_for_nav():\n            self.action_next_content_match()",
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
