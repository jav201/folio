"""Mutant runner for folio v2.1 inc-1 (based on dev-flow scripts/mutant_runner_template.py)."""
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
    "tests/test_v21_inc1_core.py",
    "tests/test_v21_inc1_ui.py",
    "-x",
    "-q",
]
TIMEOUT = 120
ANCHORS = [
    (
        "R-WATCH-001",
        "fs_watch.py",
        "            entries=tuple(collected),\n            truncated=truncated,",
        "            entries=(),\n            truncated=truncated,",
    ),
    (
        "R-WATCH-002",
        "fs_watch.py",
        "        except (PermissionError, OSError, RuntimeError, ValueError) as exc:\n"
        "            if health_cache is not None and isinstance(exc, (PermissionError, OSError)):\n"
        "                try:\n"
        "                    health_cache.set(raw, _classify_access_error(exc))\n"
        "                except Exception:\n"
        "                    pass\n"
        "            return _empty_snapshot(raw)\n"
        "\n"
        "        collected.sort()\n"
        "        return DirectoryWatchSnapshot(\n"
        "            path=raw,\n"
        "            exists=True,\n"
        "            mtime_ns=int(st.st_mtime_ns),\n"
        "            entry_count=len(collected),\n"
        "            entries=tuple(collected),\n"
        "            truncated=truncated,\n"
        "        )\n"
        "    except Exception:\n"
        "        return _empty_snapshot(str(path) if is_valid_path_input(path) else \"\")",
        "        except ZeroDivisionError:\n"
        "            return _empty_snapshot(raw)\n"
        "\n"
        "        collected.sort()\n"
        "        return DirectoryWatchSnapshot(\n"
        "            path=raw,\n"
        "            exists=True,\n"
        "            mtime_ns=int(st.st_mtime_ns),\n"
        "            entry_count=len(collected),\n"
        "            entries=tuple(collected),\n"
        "            truncated=truncated,\n"
        "        )\n"
        "    except ZeroDivisionError:\n"
        "        return _empty_snapshot(str(path) if is_valid_path_input(path) else \"\")",
    ),
    (
        "R-WATCH-003",
        "fs_watch.py",
        "        if not is_watchable_local_dir(path, health_cache=health_cache, is_remote_fn=is_remote_fn):\n            return _empty_snapshot(raw)",
        "        if False:\n            return _empty_snapshot(raw)",
    ),
    (
        "R-WATCH-004",
        "fs_watch.py",
        "                    if len(collected) >= cap:\n                        truncated = True\n                        break",
        "                    if False:\n                        truncated = True\n                        break",
    ),
    (
        "R-WATCH-005",
        "fs_watch.py",
        "    return tuple(sorted(changed))",
        "    return ()",
    ),
    (
        "R-DIR-001",
        "app.py",
        "                    self._explorer_load_dir(parent, select_child=str(created), refresh=True)",
        "                    self._explorer_load_dir(self.explorer_dir, select_child=str(created), refresh=True)",
    ),
    (
        "R-DIR-002",
        "app.py",
        "                inserted = self._insert_workbench_created_entry(parent, created)",
        "                inserted = False",
    ),
    (
        "R-DIR-003",
        "app.py",
        "                self._pane_b_folder_cache.clear()\n                self.pane_b_refresh(preserve_path=str(created), refresh=True)",
        "                self._pane_b_folder_cache.clear()\n                self.pane_b_refresh(preserve_path=\"\", refresh=False)",
    ),
    (
        "R-DIR-004",
        "app.py",
        "        if (not force_create) and self._has_active_content_matches_for_nav():",
        "        if self._has_active_content_matches_for_nav():",
    ),
    (
        "R-DIR-005",
        "app.py",
        "            except FileOpError as exc:\n                self.log_event(str(exc), severity=\"error\")\n                return",
        "            except FileOpError as exc:\n                return",
    ),
    (
        "R-REF-001",
        "app.py",
        "            if not force:\n                self.prioritize_selection()",
        "            if True:\n                self.prioritize_selection()",
    ),
    (
        "R-REF-002",
        "widgets.py",
        "                if act == \"new_folder\":\n                    app.action_new_folder(force_create=True)\n                elif act == \"refresh\":\n                    app.action_rescan(force=True)",
        "                if False:\n                    app.action_new_folder(force_create=True)",
    ),
    (
        "R-REF-003",
        "explorer_widgets.py",
        "            out.append(\"\\n  r / F5\", style=f\"bold {pal['accent']}\")\n            out.append(_clip_cells(\" Refresh\", max(0, w - 8)) + \"\\n\", style=str(pal[\"dim\"]))",
        "            out.append(\"\\n\", style=str(pal[\"dim\"]))",
    ),
    (
        "R-REF-004",
        "app.py",
        "        if message.changed_dirs and (not self.is_running or not isinstance(self.screen, ModalScreen)):\n            self._apply_quiet_fs_changes(message.changed_dirs, reason=message.reason)",
        "        if False:\n            self._apply_quiet_fs_changes(message.changed_dirs, reason=message.reason)",
    ),
    (
        "R-REF-005",
        "app.py",
        "        if not res.cancelled:\n            force_paths = [p for p in (res.start_cwd, new_cwd) if p]\n            self._dispatch_fs_watch_poll(reason=\"bash\", force_paths=force_paths)",
        "        if False:\n            force_paths = [p for p in (res.start_cwd, new_cwd) if p]\n            self._dispatch_fs_watch_poll(reason=\"bash\", force_paths=force_paths)",
    ),
    (
        "R-REF-006",
        "app.py",
        "        if timer is not None:\n            try:\n                timer.stop()",
        "        if timer is not None:\n            try:\n                pass",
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
