"""inc-2 mutant battery runner derived from dev-flow/scripts/mutant_runner_template.py."""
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
        "sys.exit(pytest.main(['tests/test_v24_inc2_expanded_and_cloud_ops.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-EXP-001/1",
        "preview.py",
        "    if is_unhydrated_cloud_stat(st):\n        return FilePreview(kind=\"cloud\", encoding=\"Cloud\", note=CLOUD_ONLY_PREVIEW_NOTE)",
        "    if False:\n        return FilePreview(kind=\"cloud\", encoding=\"Cloud\", note=CLOUD_ONLY_PREVIEW_NOTE)",
    ),
    (
        "R-EXP-001/2",
        "app.py",
        "        if preview.kind != \"cloud\":\n            if len(self._preview_cache) > 64:\n                self._preview_cache.clear()\n            self._preview_cache[cache_key] = preview",
        "        if True:\n            if len(self._preview_cache) > 64:\n                self._preview_cache.clear()\n            self._preview_cache[cache_key] = preview",
    ),
    (
        "R-EXP-002",
        "widgets.py",
        "            elif preview.kind == \"cloud\":\n                tone = str(pal[\"source\"])",
        "            elif preview.kind == \"cloud\":\n                tone = str(pal[\"alert\"])",
    ),
    (
        "R-EXP-003/1",
        "fileops.py",
        "            if cur_st is not None and is_link_reparse_stat(cur_st):",
        "            if cur_st is not None and (stat.S_ISLNK(cur_st.st_mode) or bool(getattr(cur_st, 'st_reparse_tag', 0))):",
    ),
    (
        "R-EXP-003/2",
        "fileops.py",
        "        if is_link_reparse_stat(src_lstat) and not is_symlink:\n            blocked += 1",
        "        if False:\n            blocked += 1",
    ),
    (
        "R-EXP-004/1",
        "app.py",
        "    if is_unhydrated_cloud_stat(st):\n        return \"cloud\"",
        "    if is_unhydrated_cloud_stat(st):\n        return \"ok\"",
    ),
    (
        "R-EXP-004/2",
        "app.py",
        "    if st is None or is_link_reparse_stat(st):\n        return None",
        "    if st is None or bool(getattr(st, 'st_file_attributes', 0) & 0x0400):\n        return None",
    ),
    (
        "R-EXP-005/1",
        "app.py",
        "        self.expanded = self._restore_expanded_state(key, prev_root_key, prev_expanded)",
        "        self.expanded = {key}",
    ),
    (
        "R-EXP-005/2",
        "app.py",
        "    limit = max(0, MAX_EXPANDED_PER_ROOT - 1)\n    return {root_key} | set(descendants[:limit])",
        "    return set(descendants[:MAX_EXPANDED_PER_ROOT])",
    ),
    (
        "R-EXP-005/3",
        "app.py",
        "    limit = max(0, MAX_EXPANDED_PER_ROOT - 1)\n    return {root_key} | set(descendants[:limit])",
        "    return {root_key} | set(descendants[:MAX_EXPANDED_PER_ROOT])",
    ),
    (
        "R-EXP-006/1",
        "app.py",
        "        if departing_child and prev_root_key is not None:\n            cached = {k for k in cached if not _is_descendant_path_key(k, prev_root_key)}",
        "        if prev_root_key is not None:\n            cached = {k for k in cached if not _is_descendant_path_key(k, prev_root_key)}",
    ),
    (
        "R-EXP-006/2",
        "app.py",
        "        if departing_child and prev_root_key is not None:\n            cached = {k for k in cached if not _is_descendant_path_key(k, prev_root_key)}",
        "        if False:\n            cached = {k for k in cached if not _is_descendant_path_key(k, prev_root_key)}",
    ),
    (
        "R-EXP-007/1",
        "app.py",
        "        if self.view_mode == \"workbench\":\n            self._save_expanded_state()",
        "        if self.view_mode == \"workbench\":\n            self.expanded.clear()",
    ),
    (
        "R-EXP-007/2",
        "app.py",
        "            tree.rebuild(preserve=True)\n            if pending_want_key:",
        "            if pending_want_key:",
    ),
    (
        "R-EXP-008/1",
        "app.py",
        "                if not root_unhealthy:\n                    self._prune_expanded_for_current_root()",
        "                if True:\n                    self._prune_expanded_for_current_root()",
    ),
    (
        "R-EXP-008/2",
        "app.py",
        "                if not root_unhealthy:\n                    self._prune_expanded_for_current_root()",
        "                if False:\n                    self._prune_expanded_for_current_root()",
    ),
    (
        "R-EXP-009",
        "app.py",
        "        return posixpath.commonpath((r, c)) == r",
        "        return c.startswith(r)",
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
