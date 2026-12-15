"""Mutant runner for folio v2.3 inc-1 (based on dev-flow scripts/mutant_runner_template.py)."""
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
    "tests/test_v23_inc1_plugins.py",
    "-x",
    "-q",
]
TIMEOUT = 60
ANCHORS = [
    (
        "R-PLG-001",
        "plugins.py",
        "PLUGIN_API_VERSION: int = 1",
        "PLUGIN_API_VERSION: int = 2",
    ),
    (
        "R-PLG-002",
        "plugins.py",
        "    return raw.strip().casefold() in _TRUTHY_DISABLE_VALUES",
        "    return False",
    ),
    (
        "R-PLG-003",
        "plugins.py",
        "        if isinstance(loaded_obj, type):\n"
        "            try:\n"
        "                candidate = loaded_obj()",
        "        if False:\n"
        "            try:\n"
        "                candidate = loaded_obj()",
    ),
    (
        "R-PLG-004",
        "plugins.py",
        "    if type(raw_api) is not int or raw_api != PLUGIN_API_VERSION:",
        "    if raw_api != PLUGIN_API_VERSION:",
    ),
    (
        "R-PLG-005",
        "plugins.py",
        '    out = _ANSI_STRING_SEQ_RE.sub("", text)',
        "    out = text",
    ),
    (
        "R-PLG-006",
        "plugins.py",
        "    if not allow_remote and is_network_path(raw_str):",
        "    if False and is_network_path(raw_str):",
    ),
    (
        "R-PLG-007",
        "plugins.py",
        "            if not isinstance(matched, bool):\n"
        "                diagnostics.append(\n"
        "                    PluginDiagnostic(\n"
        "                        entry_point=loaded.entry_point,\n"
        "                        plugin_id=loaded.id,\n"
        "                        severity=\"warning\",\n"
        "                        message=sanitize_plugin_text(\n"
        "                            f\"matches() returned non-bool {type(matched).__name__}\",\n"
        "                            max_len=MAX_PLUGIN_DIAG_LEN,\n"
        "                        ),\n"
        "                    )\n"
        "                )\n"
        "                continue\n"
        "            if matched is True:\n"
        "                return loaded, tuple(diagnostics)",
        "            if bool(matched):\n"
        "                return loaded, tuple(diagnostics)",
    ),
    (
        "R-PLG-008",
        "plugins.py",
        "    readonly_pal = _freeze_palette(pal)\n\n"
        "    try:\n"
        "        res = loaded.plugin.render_dossier(path_obj, clamped_width, readonly_pal)",
        "    readonly_pal = pal\n\n"
        "    try:\n"
        "        res = loaded.plugin.render_dossier(path_obj, clamped_width, readonly_pal)",
    ),
    (
        "R-PLG-009",
        "plugins.py",
        'def _sanitize_style(style: Style | None) -> Style | None:\n'
        '    """Rebuild Rich Style keeping only allowlisted visual SGR attributes; drop link and meta."""\n'
        '    if style is None or not isinstance(style, Style):\n'
        '        return None',
        'def _sanitize_style(style: Style | None) -> Style | None:\n'
        '    """Rebuild Rich Style keeping only allowlisted visual SGR attributes; drop link and meta."""\n'
        '    return style',
    ),
    (
        "R-PLG-010",
        "plugins.py",
        "    if not isinstance(res, Screen):",
        "    if False:",
    ),
    (
        "R-PLG-011",
        "plugins.py",
        "    try:\n"
        "        res = loaded.plugin.open_screen(path_obj, readonly_pal)\n"
        "    except Exception as exc:",
        "    try:\n"
        "        res = loaded.plugin.open_screen(path_obj, readonly_pal)\n"
        "    except MemoryError as exc:",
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
        shutil.copytree(
            root,
            work,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "prototypes"),
        )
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
