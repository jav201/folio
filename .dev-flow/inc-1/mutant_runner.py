"""Filled mutant runner for folio inc-1 (copied from dev-flow scripts/mutant_runner_template.py).

Run:
  /home/javiergranados/miniforge3/envs/deskenv/bin/python .dev-flow/inc-1/mutant_runner.py .dev-flow/inc-1/evidence/mutants.txt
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
        "raise SystemExit(pytest.main(['tests/test_inc1_core.py', 'tests/test_inc1_ui.py', '-q', '-x']))"
    ),
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-NET-001",
        "fs_safe.py",
        "        return Path(native).is_dir()\n    except (PermissionError, OSError, RuntimeError, ValueError):\n        return False",
        "        return Path(native).is_dir()\n    except (RuntimeError, ValueError):\n        return False",
    ),
    (
        "R-NET-002",
        "fs_safe.py",
        "        return Path(native).exists()\n    except (PermissionError, OSError, RuntimeError, ValueError):\n        return False",
        "        return Path(native).exists()\n    except (RuntimeError, ValueError):\n        return False",
    ),
    (
        "R-NET-003",
        "fs_safe.py",
        "        return str(Path(expanded).resolve())\n    except (PermissionError, OSError, RuntimeError, ValueError):",
        "        return str(Path(expanded).resolve())\n    except (PermissionError, OSError, ValueError):",
    ),
    (
        "R-NET-004",
        "fs_safe.py",
        "def safe_resolve(path: str | Path) -> str:\n    \"\"\"Resolve path safely without raising.\n\n    Returns an empty string on empty, whitespace-only, or NUL input. On\n    resolution errors, falls back to ``os.path.abspath`` (or the expanded input\n    string if ``abspath`` itself fails).\n    \"\"\"\n    if not is_valid_path_input(path):\n        return \"\"",
        "def safe_resolve(path: str | Path) -> str:\n    \"\"\"Resolve path safely without raising.\n\n    Returns an empty string on empty, whitespace-only, or NUL input. On\n    resolution errors, falls back to ``os.path.abspath`` (or the expanded input\n    string if ``abspath`` itself fails).\n    \"\"\"\n    if path is None:\n        return \"\"",
    ),
    (
        "R-NET-005",
        "fs_safe.py",
        "        return os.stat(native) if follow_symlinks else os.lstat(native)\n    except (PermissionError, OSError, RuntimeError, ValueError):\n        return None",
        "        return os.stat(native) if follow_symlinks else os.lstat(native)\n    except (RuntimeError, ValueError):\n        return None",
    ),
    (
        "R-NET-006",
        "fs_safe.py",
        "    if not had_device_prefix and (stripped.startswith(\"\\\\\\\\\") or stripped.startswith(\"//\")):\n        if len(stripped) > 2 and stripped[2] not in (\"\\\\\", \"/\"):\n            return True",
        "    if raw.startswith(\"\\\\\\\\\") or raw.startswith(\"//\"):\n        return True",
    ),
    (
        "R-NET-007",
        "fs_safe.py",
        "    if isinstance(exc, PermissionError):\n        return \"denied\"",
        "    if isinstance(exc, PermissionError):\n        return \"ok\"",
    ),
    (
        "R-NET-008",
        "fs_safe.py",
        "    def set(self, path: str | Path, state: AccessState) -> AccessState:\n        \"\"\"Store access state for path, evicting expired then oldest entries if full.\"\"\"\n        if not is_valid_path_input(path):\n            return \"offline\"",
        "    def set(self, path: str | Path, state: AccessState) -> AccessState:\n        \"\"\"Store access state for path, evicting expired then oldest entries if full.\"\"\"\n        if path is None:\n            return \"offline\"",
    ),
    (
        "R-NET-009",
        "app.py",
        "    def load_folder(self, path: str | None) -> None:\n        if not path:\n            return\n        if not safe_is_dir(path):",
        "    def load_folder(self, path: str | None) -> None:\n        if not path:\n            return\n        if not Path(path).is_dir():",
    ),
    (
        "R-NET-010",
        "fs_safe.py",
        "    if win_raw.startswith(\"\\\\\\\\\") and len(win_raw) > 2 and win_raw[2] != \"\\\\\":\n        normed = ntpath.normpath(win_raw)\n        return \"\\\\\\\\?\\\\UNC\\\\\" + normed.lstrip(\"\\\\\")",
        "    if win_raw.startswith(\"\\\\\\\\\") and len(win_raw) > 2 and win_raw[2] != \"\\\\\":\n        normed = ntpath.normpath(win_raw)\n        return \"\\\\\\\\?\\\\\" + normed",
    ),
    (
        "R-EXP-001",
        "explorer.py",
        "                _add(f\"{letter}:\", drive_root, \"drive\", is_remote=remote)",
        "                _add(f\"{letter}:\", drive_root, \"drive\", is_remote=False)",
    ),
    (
        "R-EXP-002",
        "explorer.py",
        "                child_path = os.path.join(target, entry.name)",
        "                child_path = entry.path",
    ),
    (
        "R-EXP-003",
        "explorer.py",
        "                    if probe_access:\n                        if health_cache is not None:",
        "                    if False and probe_access:\n                        if health_cache is not None:",
    ),
    (
        "R-EXP-004",
        "explorer.py",
        "        scan_dir = to_native_path(cur_dir)",
        "        scan_dir = cur_dir",
    ),
    (
        "R-EXP-005",
        "explorer_widgets.py",
        "            self._row_indices.append((line_y, idx))\n            if f.access != \"ok\":\n                lock_tag = \" LOCKED\" if f.access == \"denied\" else \" OFFLINE\"",
        "            self._row_indices.append((line_y, idx))\n            if f.access != \"ok\":\n                lock_tag = \"\"",
    ),
    (
        "R-EXP-006",
        "explorer_widgets.py",
        "        for line_y, path, access in self._row_paths:\n            if line_y == event.y:\n                if access != \"ok\":\n                    return\n                app.explorer_select_parent_path(path)",
        "        for line_y, path, access in self._row_paths:\n            if line_y == event.y:\n                app.explorer_select_parent_path(path)",
    ),
    (
        "R-EXP-007",
        "explorer_widgets.py",
        "        for line_y, idx in self._row_indices:\n            if line_y == event.y:\n                if idx < 0 or idx >= len(folders) or folders[idx].access != \"ok\":\n                    return",
        "        for line_y, idx in self._row_indices:\n            if line_y == event.y:\n                if idx < 0 or idx >= len(folders):\n                    return",
    ),
    (
        "R-EXP-008",
        "explorer_widgets.py",
        "        soft_active = (not focused) and insp_focused and getattr(app, \"_explorer_last_focus_pane\", \"\") == \"right\"\n        meta_bg = f\"on {pal['panel']}\"",
        "        soft_active = (not focused) and insp_focused and getattr(app, \"_explorer_last_focus_pane\", \"\") == \"right\"\n        meta_bg = \"\"",
    ),
    (
        "R-EXP-009",
        "app.py",
        "    def _explorer_highlighted_folder(self) -> FolderItem | None:\n        folders = self.explorer_center_listing.folders\n        if not folders or self.explorer_folder_cursor < 0:\n            return None",
        "    def _explorer_highlighted_folder(self) -> FolderItem | None:\n        folders = self.explorer_center_listing.folders\n        if not folders:\n            return None\n        if self.explorer_folder_cursor < 0:\n            return folders[0]",
    ),
    (
        "R-EXP-010",
        "app.py",
        "            entries = [e for e, f in zip(entries, folders) if f.access == \"ok\"]",
        "            entries = list(entries)",
    ),
    (
        "R-EXP-011",
        "app.py",
        "    def on_explorer_right_listing_message(self, message: ExplorerRightListingMessage) -> None:\n        if self.view_mode != \"explorer\":\n            return\n        if message.generation != self.explorer_right_generation:\n            return",
        "    def on_explorer_right_listing_message(self, message: ExplorerRightListingMessage) -> None:\n        if self.view_mode != \"explorer\":\n            return\n        if False and message.generation != self.explorer_right_generation:\n            return",
    ),
]


def validate(root):
    """-> the anchors that are not exactly once in their file."""
    bad = []
    for name, rel, old, _ in ANCHORS:
        path = os.path.join(root, PACKAGE, rel)
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        if text.count(old) != 1:
            bad.append(f"{name}: {rel} does not hold the anchor exactly once")
    return bad


def scratch_run(root, edit=None):
    """-> (exit code, last output line) of the test command in a scratch copy of root, after edit(work) if given."""
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "tree")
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
