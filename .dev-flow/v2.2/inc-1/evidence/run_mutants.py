"""Mutant runner for folio v2.2 inc-1 (based on dev-flow scripts/mutant_runner_template.py)."""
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
    "tests/test_v22_inc1_core.py",
    "-x",
    "-q",
]
TIMEOUT = 60
ANCHORS = [
    (
        "R-CMPF-001",
        "compare_folder.py",
        "    # Deterministic tie-broken sort (F-7)\n"
        "    rows.sort(\n"
        "        key=lambda r: (\n"
        "            r.rel_path.casefold(),\n"
        "            r.rel_path,\n"
        "            r.status,\n"
        "            r.left_path or \"\",\n"
        "            r.right_path or \"\",\n"
        "        )\n"
        "    )",
        "    # Deterministic tie-broken sort (F-7)\n"
        "    rows.sort(\n"
        "        key=lambda r: (\n"
        "            r.rel_path.casefold(),\n"
        "            r.rel_path,\n"
        "            r.status,\n"
        "            r.left_path or \"\",\n"
        "            r.right_path or \"\",\n"
        "        ),\n"
        "        reverse=True,\n"
        "    )",
    ),
    (
        "R-CMPF-002",
        "compare_folder.py",
        "    try:\n"
        "        st = os.stat(native)\n"
        "    except (PermissionError, OSError, RuntimeError, ValueError) as exc:\n"
        "        return (None, is_remote, _sanitize_error_text(exc))",
        "    try:\n"
        "        st = os.stat(native)\n"
        "    except ZeroDivisionError as exc:\n"
        "        return (None, is_remote, _sanitize_error_text(exc))",
    ),
    (
        "R-CMPF-003",
        "compare_folder.py",
        "    if (\n"
        "        options.mode == \"fast\"\n"
        "        and left.mtime is not None\n"
        "        and right.mtime is not None\n"
        "        and abs(left.mtime - right.mtime) <= options.mtime_tolerance_s\n"
        "    ):",
        "    if (\n"
        "        options.mode == \"NEVER_FAST\"\n"
        "        and left.mtime is not None\n"
        "        and right.mtime is not None\n"
        "        and abs(left.mtime - right.mtime) <= options.mtime_tolerance_s\n"
        "    ):",
    ),
    (
        "R-CMPF-004",
        "compare_folder.py",
        "            if tail_l != tail_r:\n"
        "                return (\n"
        "                    _row(\n"
        "                        \"diff_content\",\n"
        "                        \"edge-4K\",",
        "            if False and tail_l != tail_r:\n"
        "                return (\n"
        "                    _row(\n"
        "                        \"diff_content\",\n"
        "                        \"edge-4K\",",
    ),
    (
        "R-CMPF-005",
        "compare_folder.py",
        "            if chunk_l != chunk_r:\n"
        "                return (\n"
        "                    _row(\n"
        "                        \"diff_content\",\n"
        "                        \"chunk-64K\",",
        "            if False and chunk_l != chunk_r:\n"
        "                return (\n"
        "                    _row(\n"
        "                        \"diff_content\",\n"
        "                        \"chunk-64K\",",
    ),
    (
        "R-CMPF-006",
        "compare_folder.py",
        "    if left.size == 0:\n"
        "        return FolderCompareRow(",
        "    if left.size == -1:\n"
        "        return FolderCompareRow(",
    ),
    (
        "R-CMPF-007",
        "compare_folder.py",
        "            if is_link_entry and not options.follow_symlinks:",
        "            if False and is_link_entry and not options.follow_symlinks:",
    ),
    (
        "R-CMPF-008",
        "compare_folder.py",
        "    cleaned = _ANSI_OSC_RE.sub(\"\", raw)\n"
        "    cleaned = _ANSI_DCS_RE.sub(\"\", cleaned)\n"
        "    cleaned = _ANSI_CSI_RE.sub(\"\", cleaned)\n"
        "    cleaned = _ANSI_ESC_RE.sub(\"\", cleaned)",
        "    cleaned = raw",
    ),
    (
        "R-CMPF-009",
        "compare_folder.py",
        "            if _is_excluded(name, rel_path):\n"
        "                continue",
        "            if False and _is_excluded(name, rel_path):\n"
        "                continue",
    ),
    (
        "R-CMPF-010",
        "compare_folder.py",
        "        while remaining > 0:\n"
        "            if cancel_event is not None and cancel_event.is_set():\n"
        "                return (None, bytes_read, False)",
        "        while remaining > 0:\n"
        "            if False and cancel_event is not None and cancel_event.is_set():\n"
        "                return (None, bytes_read, False)",
    ),
    (
        "R-CMPF-011",
        "compare_folder.py",
        "        try:\n"
        "            on_progress(snap)\n"
        "        except Exception:\n"
        "            pass",
        "        try:\n"
        "            pass\n"
        "        except Exception:\n"
        "            pass",
    ),
    (
        "R-CMPF-012",
        "compare_folder.py",
        "    \"\"\"Iteratively walk one directory tree with os.scandir without opening file contents.\"\"\"\n"
        "    case_sensitive = (os.name != \"nt\") if options.case_sensitive is None else bool(options.case_sensitive)",
        "    \"\"\"Iteratively walk one directory tree with os.scandir without opening file contents.\"\"\"\n"
        "    case_sensitive = True",
    ),
    (
        "R-CMPF-013",
        "compare_folder.py",
        "        elif kind == \"diff\":\n"
        "            if row.status not in DIFF_STATUSES:\n"
        "                continue",
        "        elif kind == \"diff\":\n"
        "            if row.status != \"diff_content\":\n"
        "                continue",
    ),
    (
        "R-CMPF-014",
        "compare_folder.py",
        "            if b\"\\x00\" in head_l or b\"\\x00\" in head_r:\n"
        "                binary_hint = True",
        "            if b\"\\x00\" in head_l or b\"\\x00\" in head_r:\n"
        "                binary_hint = False",
    ),
    (
        "R-CMPF-015",
        "compare_folder.py",
        "    effective_workers = (\n"
        "        1\n"
        "        if (left_remote or right_remote)\n"
        "        else min(MAX_WORKERS_CAP, max(1, int(opts.max_workers)))\n"
        "    )",
        "    effective_workers = (\n"
        "        1\n"
        "        if False and (left_remote or right_remote)\n"
        "        else min(MAX_WORKERS_CAP, max(1, int(opts.max_workers)))\n"
        "    )",
    ),
    (
        "R-CMPF-016",
        "compare_folder.py",
        "    opt_err = _validate_options(opts)",
        "    opt_err = None",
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
