"""Unit tests for folio.tools: Windows PowerShell alias quoting, ps1, argv, scoping, capture & detached."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from folio.tools import (
    MAX_CAPTURE_CHARS,
    ToolError,
    ToolSpec,
    ToolTarget,
    build_adhoc_pwsh_spec,
    build_tool_argv,
    ensure_tools_file,
    load_user_tools,
    matches_target,
    ps_single_quote,
    resolve_tools_for_target,
    run_tool_capture,
    run_tool_detached,
    save_user_tool,
)


def test_ps_single_quote_blocks_dollar_and_quote_injection():
    tricky = r"C:\Clients\O'Brien\$env:SECRET; $(calc).s19"
    quoted = ps_single_quote(tricky)
    assert quoted == r"'C:\Clients\O''Brien\$env:SECRET; $(calc).s19'"
    with pytest.raises(ToolError, match="NUL"):
        ps_single_quote("bad\0name")


def test_build_tool_argv_for_pwsh_alias_ps1_and_argv(tmp_path: Path):
    f1 = tmp_path / "O'Brien map.s19"
    f2 = tmp_path / "cal $v2.s19"
    f1.write_text("S0", encoding="utf-8")
    f2.write_text("S0", encoding="utf-8")
    target = ToolTarget(path=str(f1), kind="file", directory=str(tmp_path), marked=(str(f1), str(f2)))

    win_which = lambda name: r"C:\Program Files\PowerShell\7\pwsh.exe" if name == "pwsh.exe" else None

    # 1. pwsh_alias with $PROFILE loaded (default True) & {marked} expansion
    spec_alias = ToolSpec(
        id="my-s19",
        label="My S19 Parser",
        kind="pwsh_alias",
        mode="capture",
        command="parse-s19",
        args=("{marked}",),
        load_profile=True,
    )
    argv, cwd = build_tool_argv(spec_alias, target, platform_name="win32", which=win_which)
    assert argv[0].endswith("pwsh.exe")
    assert "-NoProfile" not in argv  # Must load user's PowerShell $PROFILE for aliases!
    assert argv[1:3] == ["-NoLogo", "-Command"]
    assert "parse-s19 " in argv[3]
    assert ps_single_quote(str(f1)) in argv[3]
    assert ps_single_quote(str(f2)) in argv[3]
    assert cwd == str(tmp_path)

    # 2. ps1 script defaults to -NoProfile + -ExecutionPolicy Bypass -File
    spec_ps1 = ToolSpec(
        id="pack-ps1",
        label="Pack Release",
        kind="ps1",
        mode="interactive",
        command=r"C:\Scripts\pack.ps1",
        args=("-Input", "{path}"),
        load_profile=False,
    )
    argv_ps1, _ = build_tool_argv(spec_ps1, target, platform_name="win32", which=win_which)
    assert "-NoProfile" in argv_ps1
    assert argv_ps1[-4:] == ["-File", r"C:\Scripts\pack.ps1", "-Input", str(f1)]

    # 3. Direct argv diff using {marked[0]} and {marked[1]}
    spec_diff = ToolSpec(
        id="diff",
        label="Diff",
        kind="argv",
        mode="detached",
        scope="marked",
        argv=("code", "--diff", "{marked[0]}", "{marked[1]}"),
    )
    argv_diff, _ = build_tool_argv(spec_diff, target)
    assert argv_diff == ["code", "--diff", str(f1), str(f2)]

    # 4. Ad-hoc interactive PowerShell alias appends pause prompt so terminal output stays readable
    adhoc = build_adhoc_pwsh_spec("my-alias", mode="interactive", use_marked=False)
    argv_adhoc, _ = build_tool_argv(adhoc, target, platform_name="win32", which=win_which)
    assert "-NoProfile" not in argv_adhoc
    assert "Read-Host" in argv_adhoc[-1]


def test_matches_target_filters_scope_and_extensions(tmp_path: Path):
    s19 = tmp_path / "ecu.s19"
    txt = tmp_path / "notes.txt"
    t_s19 = ToolTarget(path=str(s19), kind="file", directory=str(tmp_path))
    t_txt = ToolTarget(path=str(txt), kind="file", directory=str(tmp_path))
    t_dir = ToolTarget(path=str(tmp_path), kind="folder", directory=str(tmp_path))

    s19_tool = ToolSpec("s19", "S19", "argv", "interactive", scope="file", extensions=(".s19", ".hex"), argv=("s19_app", "{path}"))
    dir_tool = ToolSpec("dir", "Dir", "argv", "interactive", scope="folder", argv=("claude",))
    diff_tool = ToolSpec("diff", "Diff", "argv", "detached", scope="marked", argv=("code", "--diff", "{marked[0]}", "{marked[1]}"))

    assert matches_target(s19_tool, t_s19) is True
    assert matches_target(s19_tool, t_txt) is False
    assert matches_target(s19_tool, t_dir) is False
    assert matches_target(dir_tool, t_dir) is True
    assert matches_target(dir_tool, t_s19) is False
    assert matches_target(diff_tool, t_s19) is False
    assert matches_target(diff_tool, ToolTarget(str(s19), "file", str(tmp_path), marked=(str(s19), str(txt)))) is True


def test_tools_json_starter_load_and_corrupt_handling(tmp_path: Path):
    tfile = tmp_path / "tools.json"
    created = ensure_tools_file(tfile)
    assert created == tfile and tfile.exists()

    specs, err = load_user_tools(tfile)
    assert err == ""
    assert len(specs) >= 2
    assert any(s.kind == "pwsh_alias" and s.load_profile is True for s in specs)

    # Corrupt JSON reports an explicit error without crashing
    bad = tmp_path / "bad_tools.json"
    bad.write_text("{broken json", encoding="utf-8")
    bad_specs, bad_err = load_user_tools(bad)
    assert bad_specs == []
    assert "tools.json" in bad_err

    # Built-ins merge cleanly with user tools
    target = ToolTarget(path=str(tmp_path / "a.bin"), kind="file", directory=str(tmp_path))
    merged, _ = resolve_tools_for_target(target, tools_path=tfile, platform_name="win32", which=lambda n: n if n in {"code.cmd", "pwsh.exe"} else None)
    assert any(s.id == "builtin-vscode" for s in merged)


def test_run_tool_capture_and_detached_seams(tmp_path: Path):
    # Real cross-platform capture using current Python interpreter
    res = run_tool_capture("Echo", [sys.executable, "-c", "print('FOLIO_OK')"], str(tmp_path))
    assert res.returncode == 0
    assert "FOLIO_OK" in res.stdout
    assert res.error == ""

    # Oversized output is capped cleanly
    huge_res = run_tool_capture(
        "Huge",
        ["dummy"],
        str(tmp_path),
        run_cmd=lambda *a, **kw: SimpleNamespace(returncode=0, stdout="A" * (MAX_CAPTURE_CHARS + 500), stderr=""),
    )
    assert len(huge_res.stdout) < MAX_CAPTURE_CHARS + 80
    assert "truncated" in huge_res.stdout

    # Detached launch uses argv-list only (no shell=True) and OS-appropriate flags
    seen: list[tuple[list[str], dict[str, object]]] = []
    run_tool_detached(
        ["code", str(tmp_path)],
        str(tmp_path),
        platform_name="linux",
        popen_fn=lambda argv, **kw: seen.append((argv, kw)),
    )
    assert seen[0][0] == ["code", str(tmp_path)]
    assert seen[0][1]["start_new_session"] is True
    assert "shell" not in seen[0][1]


def test_adhoc_inline_placeholders_and_save_user_tool(tmp_path: Path):
    f1 = tmp_path / "O'Brien map.s19"
    f2 = tmp_path / "cal $v2.s19"
    f1.write_text("S0", encoding="utf-8")
    f2.write_text("S0", encoding="utf-8")
    target = ToolTarget(path=str(f1), kind="file", directory=str(tmp_path), marked=(str(f1), str(f2)))
    win_which = lambda name: r"C:\Program Files\PowerShell\7\pwsh.exe" if name == "pwsh.exe" else None

    # 1. Inline {path} expands in place WITHOUT appending a duplicate trailing path
    inline_spec = build_adhoc_pwsh_spec("Get-Content {path} -Tail 40", mode="capture")
    assert inline_spec.args == ()
    argv, _ = build_tool_argv(inline_spec, target, platform_name="win32", which=win_which)
    assert "-NoProfile" not in argv
    expected_expr = f"Get-Content {ps_single_quote(str(f1))} -Tail 40"
    assert argv[-1] == expected_expr

    # 2. Inline {dir} + {marked} expands all paths safely with single quotes
    marked_spec = build_adhoc_pwsh_spec("my-tool -Out {dir} {marked}", mode="capture", use_marked=True)
    argv_m, _ = build_tool_argv(marked_spec, target, platform_name="win32", which=win_which)
    assert argv_m[-1] == f"my-tool -Out {ps_single_quote(str(tmp_path))} {ps_single_quote(str(f1))} {ps_single_quote(str(f2))}"

    # 3. save_user_tool persists atomically and updates idempotently on repeat save
    tfile = tmp_path / "tools.json"
    save_user_tool(inline_spec, tools_path=tfile)
    save_user_tool(inline_spec, tools_path=tfile)
    loaded, err = load_user_tools(tfile)
    assert err == ""
    assert len(loaded) == 1
    assert loaded[0].command == "Get-Content {path} -Tail 40"
    assert loaded[0].args == ()

    # 4. Corrupt tools.json raises ToolError instead of clobbering
    bad = tmp_path / "bad.json"
    bad.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(ToolError, match="unreadable"):
        save_user_tool(inline_spec, tools_path=bad)
