"""Mutant runner for folio v2.2 inc-2 (based on dev-flow scripts/mutant_runner_template.py)."""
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
    "tests/test_v22_inc2_diff.py",
    "tests/test_v22_inc2_export.py",
    "-x",
    "-q",
]
TIMEOUT = 60
ANCHORS = [
    (
        "R-CMPD-001",
        "compare_file.py",
        "        hunk_id += 1",
        "        hunk_id = 0",
    ),
    (
        "R-CMPD-002",
        "compare_file.py",
        "    if options.ignore_whitespace:",
        "    if False and options.ignore_whitespace:",
    ),
    (
        "R-CMPD-003",
        "compare_file.py",
        "def compute_intraline_spans(\n"
        "    left_text: str,\n"
        "    right_text: str,\n"
        "    *,\n"
        "    max_chars: int = DEFAULT_MAX_INTRALINE_CHARS,\n"
        ") -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:",
        "def compute_intraline_spans(\n"
        "    left_text: str,\n"
        "    right_text: str,\n"
        "    *,\n"
        "    max_chars: int = DEFAULT_MAX_INTRALINE_CHARS,\n"
        ") -> tuple[tuple[tuple[int, int], ...], tuple[tuple[int, int], ...]]:\n"
        "    return ((), ())",
    ),
    (
        "R-CMPD-004",
        "compare_file.py",
        "        if left_size > opts.max_text_bytes or right_size > opts.max_text_bytes:",
        "        if False and (left_size > opts.max_text_bytes or right_size > opts.max_text_bytes):",
    ),
    (
        "R-CMPD-005",
        "compare_file.py",
        "        mask = tuple(\n"
        "            (i >= len_lb or i >= len_rb or lb[i] != rb[i]) for i in range(row_len)\n"
        "        )",
        "        mask = tuple(False for _ in range(row_len))",
    ),
    (
        "R-CMPD-006",
        "compare_file.py",
        "        # direction == \"prev\": strictly exclusive [0, min(start_offset, max_size))\n"
        "        limit = min(start_offset, max_size)",
        "        # direction == \"prev\": strictly exclusive [0, min(start_offset, max_size))\n"
        "        return 0\n"
        "        limit = min(start_offset, max_size)",
    ),
    (
        "R-CMPD-007",
        "compare_file.py",
        "        out.append(f\"@@ -{l_start},{l_count} +{r_start},{r_count} @@\")",
        "        out.append(\"@@ MALFORMED @@\")",
    ),
    (
        "R-CMPD-008",
        "compare_file.py",
        "        if actual_sha256 != expected_sha256:",
        "        if False and actual_sha256 != expected_sha256:",
    ),
    (
        "R-CMPD-009",
        "compare_file.py",
        "    if not _is_strict_int(options.max_text_bytes) or not (\n"
        "        1 <= options.max_text_bytes <= MAX_TEXT_BYTES_CAP\n"
        "    ):",
        "    if False and (not _is_strict_int(options.max_text_bytes) or not (\n"
        "        1 <= options.max_text_bytes <= MAX_TEXT_BYTES_CAP\n"
        "    )):",
    ),
    (
        "R-CMPE-001",
        "compare_export.py",
        "            f\"<td><code>{html.escape(row.rel_path, quote=True)}</code></td>\"",
        "            f\"<td><code>{row.rel_path}</code></td>\"",
    ),
    (
        "R-CMPE-002",
        "compare_export.py",
        "    s = s.replace(\"|\", \"\\\\|\")",
        "    s = s",
    ),
    (
        "R-CMPE-003",
        "compare_export.py",
        "    s = str(value)\n"
        "    if s.startswith(_CSV_FORMULA_PREFIXES):\n"
        "        return \"'\" + s",
        "    s = str(value)\n"
        "    return s\n"
        "    if s.startswith(_CSV_FORMULA_PREFIXES):\n"
        "        return \"'\" + s",
    ),
    (
        "R-CMPE-004",
        "compare_export.py",
        "            if len(udiff) >= 2 and udiff[0].startswith(\"--- \") and udiff[1].startswith(\"+++ \"):\n"
        "                block = \"\\n\".join((git_hdr, *udiff)) + \"\\n\"",
        "            if len(udiff) >= 2 and udiff[0].startswith(\"--- \") and udiff[1].startswith(\"+++ \"):\n"
        "                block = \"\\n\".join(udiff[2:]) + \"\\n\"",
    ),
    (
        "R-CMPE-005",
        "compare_export.py",
        "    if stat.S_ISLNK(lst.st_mode) or _is_reparse_point(lst):",
        "    if False and (stat.S_ISLNK(lst.st_mode) or _is_reparse_point(lst)):",
    ),
    (
        "R-CMPE-006",
        "compare_export.py",
        "    return tuple(row for row in folder_result.rows if row.status != \"same\")",
        "    return tuple(folder_result.rows)",
    ),
    (
        "R-CMPE-007",
        "compare_export.py",
        "    if not isinstance(options.fmt, str) or options.fmt not in VALID_EXPORT_FORMATS:",
        "    if False and (not isinstance(options.fmt, str) or options.fmt not in VALID_EXPORT_FORMATS):",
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
        shutil.copytree(root, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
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


def write(path, root, rerun):
    lines = [] if rerun else [f"mutant-run: {len(ANCHORS)} mutant(s)"]
    for anchor in ANCHORS:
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
    if len(args) != 1:
        print("usage: run_mutants.py <batch>/<inc>/evidence/mutants.txt", file=sys.stderr)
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
