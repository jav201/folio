"""inc-1 mutant battery runner derived from dev-flow/scripts/mutant_runner_template.py."""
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
        "sys.exit(pytest.main(['tests/test_v24_inc1_cloud_reparse.py', '-q']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-CLD-001/1",
        "fs_safe.py",
        "(tag & ~IO_REPARSE_TAG_CLOUD_MASK) == IO_REPARSE_TAG_CLOUD_BASE",
        "tag == IO_REPARSE_TAG_CLOUD_BASE",
    ),
    (
        "R-CLD-001/2",
        "fs_safe.py",
        "tag == IO_REPARSE_TAG_ONEDRIVE",
        "tag in (IO_REPARSE_TAG_ONEDRIVE, IO_REPARSE_TAG_SYMLINK)",
    ),
    (
        "R-CLD-002/1",
        "fs_safe.py",
        "if tag != 0:\n        return not is_cloud_reparse_tag(tag)",
        "if tag != 0:\n        return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)",
    ),
    (
        "R-CLD-002/2",
        "fs_safe.py",
        "if not _is_uint32(raw_attrs):\n            return True",
        "if raw_attrs is None:\n            return True",
    ),
    (
        "R-CLD-003",
        "fs_safe.py",
        "return bool(attrs & _UNHYDRATED_CLOUD_ATTR_MASK)",
        "return bool(attrs & FILE_ATTRIBUTE_OFFLINE)",
    ),
    (
        "R-CLD-004",
        "fs_safe.py",
        "return stat.S_ISDIR(mode) and not is_link_reparse_stat(st)",
        "return stat.S_ISDIR(mode)",
    ),
    (
        "R-CLD-005/1",
        "fs_safe.py",
        "if base_stem in _WINDOWS_RESERVED_DEVICE_NAMES:\n            return None",
        "if False:\n            return None",
    ),
    (
        "R-CLD-005/2",
        "fs_safe.py",
        "        try:\n            _probe_once(plain)\n            return \"ok\"",
        "        try:\n            return _classify_access_error(exc)\n            return \"ok\"",
    ),
    (
        "R-CLD-006/1",
        "scanner.py",
        "reparse_link = is_link_reparse_stat(meta)",
        "reparse_link = bool(getattr(meta, 'st_file_attributes', 0) & 0x0400)",
    ),
    (
        "R-CLD-006/2",
        "scanner.py",
        "                                if meta is None:\n                                    error = f\"Metadata unavailable: {exc}\"\n                                    is_dir = False",
        "                                if meta is None:\n                                    error = f\"Metadata unavailable: {exc}\"",
    ),
    (
        "R-CLD-007",
        "scanner.py",
        "            return os.scandir(plain)",
        "            raise",
    ),
    (
        "R-CLD-008/1",
        "fs_watch.py",
        "def _is_reparse_point(st: object) -> bool:\n    return is_link_reparse_stat(st)",
        "def _is_reparse_point(st: object) -> bool:\n    return bool(int(getattr(st, 'st_file_attributes', 0) or 0) & _FILE_ATTRIBUTE_REPARSE_POINT)",
    ),
    (
        "R-CLD-008/2",
        "fs_watch.py",
        "                scandir_cm = os.scandir(plain)",
        "                raise",
    ),
    (
        "R-CLD-009/1",
        "compare_folder.py",
        "def _is_reparse_point(st: object) -> bool:\n    return is_link_reparse_stat(st)",
        "def _is_reparse_point(st: object) -> bool:\n    return bool(int(getattr(st, 'st_file_attributes', 0) or 0) & _FILE_ATTRIBUTE_REPARSE_POINT)",
    ),
    (
        "R-CLD-009/2",
        "compare_folder.py",
        "                scandir_cm = os.scandir(plain_dir)",
        "                raise",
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
