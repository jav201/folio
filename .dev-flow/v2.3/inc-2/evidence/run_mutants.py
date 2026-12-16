"""Mutant runner for folio v2.3 inc-2 (based on dev-flow scripts/mutant_runner_template.py)."""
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
    "tests/test_v23_inc2_plugins_ui.py",
    "-x",
    "-q",
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-PLGU-001",
        "app.py",
        "            else discover_plugins(cli_no_plugins=self.no_plugins)",
        "            else PluginRegistry()",
    ),
    (
        "R-PLGU-002",
        "app.py",
        "        no_plugins=args.no_plugins,",
        "        no_plugins=False,",
    ),
    (
        "R-PLGU-003",
        "app.py",
        "    def _plugin_dossier_for_path(\n"
        "        self,\n"
        "        path: str,\n"
        "        modified: float | None,\n"
        "        size: int | None,\n"
        "        is_link: bool = False,\n"
        "        width: int = 40,\n"
        "    ) -> tuple[DossierPluginResult | None, LoadedPlugin | None]:\n"
        "        if self.plugin_registry.disabled or not self.plugin_registry.plugins:",
        "    def _plugin_dossier_for_path(\n"
        "        self,\n"
        "        path: str,\n"
        "        modified: float | None,\n"
        "        size: int | None,\n"
        "        is_link: bool = False,\n"
        "        width: int = 40,\n"
        "    ) -> tuple[DossierPluginResult | None, LoadedPlugin | None]:\n"
        "        if True:",
    ),
    (
        "R-PLGU-004",
        "app.py",
        '        if _probe_local_regular_file(path, is_dir=False, is_link=is_link) != "ok":\n'
        "            return None, None",
        "        if False:\n"
        "            return None, None",
    ),
    (
        "R-PLGU-005",
        "app.py",
        "        try:\n"
        "            self.push_screen(res.screen, _on_plugin_screen_done)\n"
        "        except Exception as exc:",
        "        try:\n"
        "            pass\n"
        "        except Exception as exc:",
    ),
    (
        "R-PLGU-006",
        "app.py",
        "        if len(self.screen_stack) > 1:\n"
        "            return\n"
        "        if self.screen_stack:\n"
        "            if isinstance(self.screen, ModalScreen):\n"
        "                return\n"
        "            if not allow_input_focus and isinstance(self.focused, Input):\n"
        "                return",
        "        pass",
    ),
    (
        "R-PLGU-007",
        "app.py",
        "        try:\n"
        "            self.push_screen(res.screen, _on_plugin_screen_done)\n"
        "        except Exception as exc:",
        "        try:\n"
        "            self.push_screen(res.screen, _on_plugin_screen_done)\n"
        "        except MemoryError as exc:",
    ),
    (
        "R-PLGU-008",
        "app.py",
        '            if _probe_local_regular_file(path, is_dir=is_dir, is_link=is_link) == "ok":',
        "            if False:",
    ),
    (
        "R-PLGU-009",
        "widgets.py",
        "            reg_plugins = tuple(getattr(reg, \"plugins\", ()) or ())\n"
        "            if reg_plugins:",
        "            reg_plugins = tuple(getattr(reg, \"plugins\", ()) or ())\n"
        "            if False:",
    ),
    (
        "R-PLGU-010",
        "op_modals.py",
        '            ("I", "Inspect file with loaded plugin", "plugin_inspect"),\n',
        "",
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
