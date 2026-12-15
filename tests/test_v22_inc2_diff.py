"""Independent diff-group test suite for folio v2.2 inc-2 (Fast File/Hex Diff Engine).

Covers R-CMPD-001 through R-CMPD-009 against the frozen contracts in
.dev-flow-v2.2/inc-2/interfaces.md, graph.md, and 03-rulings.md.

Imports of folio.compare_file are kept inside test function bodies so
`pytest --collect-only` always succeeds cleanly before the module exists on base.
"""
from __future__ import annotations

import dataclasses
import hashlib
import os
import shutil
import stat
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Shared test helpers (purely derived from frozen contracts)
# ---------------------------------------------------------------------------


def _write_bytes(path: Path, data: bytes) -> Path:
    """Create parent dirs and write exact raw bytes without newline translation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _strip_win_long_prefix(path: str) -> str:
    """Strip optional Windows \\\\?\\ extended-length prefix for portable mock matching."""
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _create_symlink(target: Path, link_path: Path) -> None:
    """Create a symlink, skipping only on Windows hosts without symlink privilege."""
    try:
        os.symlink(target, link_path)
    except OSError as exc:
        if os.name == "nt":
            pytest.skip(f"Windows symlink creation unavailable: {exc}")
        raise


def _assert_no_terminal_controls(text: str | None) -> None:
    """Verify error text is non-empty, <=200 chars, whitespace-collapsed, and control-free."""
    assert isinstance(text, str)
    assert 0 < len(text) <= 200
    assert "\x1b" not in text
    assert text == text.strip()
    assert "  " not in text
    for ch in text:
        code = ord(ch)
        assert not (0x00 <= code <= 0x1F), f"C0 control U+{code:04X} leaked in {text!r}"
        assert not (0x7F <= code <= 0x9F), f"C1/DEL control U+{code:04X} leaked in {text!r}"


def _assert_frozen_slotted_dataclass(obj: Any) -> None:
    """Verify a contract object is a frozen, slotted dataclass."""
    cls = type(obj)
    assert dataclasses.is_dataclass(cls)
    assert hasattr(cls, "__slots__")
    first_field = dataclasses.fields(cls)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, first_field, getattr(obj, first_field))


def _assert_valid_spans(text: str, spans: tuple[tuple[int, int], ...]) -> None:
    """Verify intraline spans are sorted, non-overlapping, non-empty half-open ranges."""
    assert isinstance(spans, tuple)
    prev_end = 0
    for item in spans:
        assert isinstance(item, tuple) and len(item) == 2
        start, end = item
        assert isinstance(start, int) and not isinstance(start, bool)
        assert isinstance(end, int) and not isinstance(end, bool)
        assert prev_end <= start < end <= len(text), f"invalid span {(start, end)} for len={len(text)}"
        prev_end = end


def _remove_spans(text: str, spans: tuple[tuple[int, int], ...]) -> str:
    """Return characters outside the given sorted non-overlapping half-open spans."""
    parts: list[str] = []
    cursor = 0
    for start, end in spans:
        parts.append(text[cursor:start])
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def _assert_diff_invariants(
    result: Any,
    expected_left_lines: list[str],
    expected_right_lines: list[str],
) -> None:
    """Verify line numbers, hunk ranges, counts, and exact line reconstruction."""
    reconstructed_left: list[str] = []
    reconstructed_right: list[str] = []
    next_left_no = 1
    next_right_no = 1

    for row in result.lines:
        assert row.kind in ("equal", "replace", "delete", "insert")
        if row.kind == "equal":
            assert row.hunk_id == 0
            assert row.left_lineno == next_left_no
            assert row.right_lineno == next_right_no
            reconstructed_left.append(row.left_text)
            reconstructed_right.append(row.right_text)
            next_left_no += 1
            next_right_no += 1
        elif row.kind == "replace":
            assert row.hunk_id >= 1
            assert row.left_lineno == next_left_no
            assert row.right_lineno == next_right_no
            reconstructed_left.append(row.left_text)
            reconstructed_right.append(row.right_text)
            next_left_no += 1
            next_right_no += 1
        elif row.kind == "delete":
            assert row.hunk_id >= 1
            assert row.left_lineno == next_left_no
            assert row.right_lineno is None
            assert row.right_text == ""
            reconstructed_left.append(row.left_text)
            next_left_no += 1
        else:  # insert
            assert row.hunk_id >= 1
            assert row.left_lineno is None
            assert row.left_text == ""
            assert row.right_lineno == next_right_no
            reconstructed_right.append(row.right_text)
            next_right_no += 1

    assert reconstructed_left == expected_left_lines
    assert reconstructed_right == expected_right_lines
    assert result.left_line_count == len(expected_left_lines)
    assert result.right_line_count == len(expected_right_lines)
    assert result.added_lines == sum(1 for r in result.lines if r.kind == "insert")
    assert result.deleted_lines == sum(1 for r in result.lines if r.kind == "delete")
    assert result.replaced_lines == sum(1 for r in result.lines if r.kind == "replace")

    prev_row_end = 0
    for idx, hunk in enumerate(result.hunks, start=1):
        assert hunk.hunk_id == idx
        assert prev_row_end <= hunk.row_start < hunk.row_end <= len(result.lines)
        prev_row_end = hunk.row_end
        hunk_rows = result.lines[hunk.row_start : hunk.row_end]
        assert all(r.hunk_id == idx and r.kind != "equal" for r in hunk_rows)
        left_nos = [r.left_lineno for r in hunk_rows if r.left_lineno is not None]
        right_nos = [r.right_lineno for r in hunk_rows if r.right_lineno is not None]
        assert hunk.left_end - hunk.left_start == len(left_nos)
        assert hunk.right_end - hunk.right_start == len(right_nos)
        if left_nos:
            assert hunk.left_start == left_nos[0] - 1
            assert hunk.left_end == left_nos[-1]
        if right_nos:
            assert hunk.right_start == right_nos[0] - 1
            assert hunk.right_end == right_nos[-1]

    # Verify no non-equal row exists outside result.hunks
    covered = set()
    for hunk in result.hunks:
        covered.update(range(hunk.row_start, hunk.row_end))
    for i, row in enumerate(result.lines):
        if row.kind != "equal":
            assert i in covered


def _run_with_timeout(fn: Any, *, timeout_s: float = 3.0) -> Any:
    """Run a callable on a daemon thread so blocking FIFO bugs fail fast instead of hanging."""
    holder: dict[str, Any] = {}

    def _target() -> None:
        try:
            holder["result"] = fn()
        except BaseException as exc:  # pragma: no cover - surfaced to caller
            holder["exc"] = exc

    t = threading.Thread(target=_target, daemon=True)
    t.start()
    t.join(timeout=timeout_s)
    assert not t.is_alive(), f"Call blocked for more than {timeout_s}s (non-blocking guard failed)"
    if "exc" in holder:
        raise holder["exc"]
    return holder["result"]


def _apply_patch_with_git(
    work_dir: Path,
    rel_filename: str,
    initial_bytes: bytes,
    patch_lines: tuple[str, ...],
    *,
    unidiff_zero: bool = False,
) -> bytes:
    """Apply a unified diff using real `git apply` in an isolated temp repo and return result bytes."""
    work_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=work_dir, check=True, capture_output=True)
    target = work_dir / rel_filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(initial_bytes)

    patch_bytes = ("\n".join(patch_lines) + "\n").encode("utf-8")
    base_cmd = ["git", "-c", "core.autocrlf=false", "apply"]
    if unidiff_zero:
        base_cmd.append("--unidiff-zero")

    chk = subprocess.run(
        [*base_cmd, "--check"],
        input=patch_bytes,
        cwd=work_dir,
        capture_output=True,
    )
    assert chk.returncode == 0, (
        f"git apply --check failed (rc={chk.returncode}):\n"
        f"stderr={chk.stderr.decode('utf-8', 'replace')}\n"
        f"patch=\n{patch_bytes.decode('utf-8', 'replace')}"
    )

    ap = subprocess.run(
        base_cmd,
        input=patch_bytes,
        cwd=work_dir,
        capture_output=True,
    )
    assert ap.returncode == 0, f"git apply failed (rc={ap.returncode}): {ap.stderr.decode('utf-8', 'replace')}"
    return target.read_bytes()


# ---------------------------------------------------------------------------
# R-CMPD-001: Anchor-split fast line diff, bounded matcher area, hunk indexing
# ---------------------------------------------------------------------------


def test_r_cmpd_001_multi_hunk_anchor_split_contracts_and_identical(tmp_path: Path) -> None:
    """T-401: two C files differing in 2 blocks produce 2 contiguous hunks and valid contracts."""
    from folio import compare_file as cf

    # Verify frozen constants and default FileDiffOptions contract
    assert cf.DEFAULT_MAX_TEXT_BYTES == 8 * 1024 * 1024
    assert cf.MAX_TEXT_BYTES_CAP == 64 * 1024 * 1024
    assert cf.DEFAULT_MAX_INTRALINE_CHARS == 4096
    assert cf.MAX_INTRALINE_CHARS_CAP == 65536
    assert cf.MAX_MATCHER_BLOCK_AREA == 250_000
    assert cf.MAX_INTRALINE_AREA == 65_536
    assert cf.DEFAULT_HEX_WINDOW_BYTES == 65536
    assert cf.MAX_HEX_WINDOW_BYTES == 1024 * 1024
    assert cf.HEX_ROW_BYTES == 16
    assert cf.DEFAULT_BINARY_SCAN_CHUNK == 65536
    assert cf.DEFAULT_UNIFIED_CONTEXT == 3
    assert cf.MAX_UNIFIED_CONTEXT == 100
    assert cf.VALID_HUNK_DIRECTIONS == frozenset({"left_to_right", "right_to_left"})
    assert cf.VALID_STEP_DIRECTIONS == frozenset({"next", "prev"})

    opts = cf.FileDiffOptions()
    _assert_frozen_slotted_dataclass(opts)
    assert opts.ignore_whitespace is False
    assert opts.ignore_case is False
    assert opts.ignore_eol is False
    assert opts.max_text_bytes == cf.DEFAULT_MAX_TEXT_BYTES
    assert opts.max_intraline_chars == cf.DEFAULT_MAX_INTRALINE_CHARS
    assert opts.context_lines == cf.DEFAULT_UNIFIED_CONTEXT
    assert opts.follow_symlinks is False

    left_lines = [
        "#include <stdint.h>",
        "#define TORQUE_LIM_410 410",
        "int compute_drive(int cmd) {",
        "    int clamped = cmd;",
        "    if (clamped > TORQUE_LIM_410) clamped = TORQUE_LIM_410;",
        "    return clamped;",
        "}",
    ]
    right_lines = [
        "#include <stdint.h>",
        "#define TORQUE_LIM_420 420",
        "int compute_drive(int cmd) {",
        "    int clamped = cmd;",
        "    if (clamped > TORQUE_LIM_420) clamped = TORQUE_LIM_420;",
        "    if (clamped < 0) clamped = 0;",
        "    return clamped;",
        "}",
    ]
    left_raw = ("\n".join(left_lines) + "\n").encode("utf-8")
    right_raw = ("\n".join(right_lines) + "\n").encode("utf-8")
    left_file = _write_bytes(tmp_path / "v41" / "drive.c", left_raw)
    right_file = _write_bytes(tmp_path / "v42" / "drive.c", right_raw)

    res = cf.compare_text_files(left_file, right_file)
    _assert_frozen_slotted_dataclass(res)
    _assert_frozen_slotted_dataclass(res.lines[0])
    _assert_frozen_slotted_dataclass(res.hunks[0])

    assert res.status == "ok"
    assert res.error is None
    assert len(res.hunks) == 2
    assert res.replaced_lines == 2
    assert res.added_lines == 1
    assert res.deleted_lines == 0
    assert res.left_size == len(left_raw)
    assert res.right_size == len(right_raw)
    assert res.bytes_read == len(left_raw) + len(right_raw)
    assert res.left_encoding == "utf-8"
    assert res.right_encoding == "utf-8"
    assert res.left_eol == "LF"
    assert res.right_eol == "LF"
    assert res.left_has_trailing_newline is True
    assert res.right_has_trailing_newline is True
    assert res.left_sha256 == hashlib.sha256(left_raw).hexdigest()
    assert res.right_sha256 == hashlib.sha256(right_raw).hexdigest()
    assert res.elapsed_s >= 0.0
    _assert_diff_invariants(res, left_lines, right_lines)

    # Identical files yield status="identical" and zero hunks
    same_right = _write_bytes(tmp_path / "v41_copy" / "drive.c", left_raw)
    same_res = cf.compare_text_files(left_file, same_right)
    assert same_res.status == "identical"
    assert same_res.hunks == ()
    assert same_res.added_lines == 0
    assert same_res.deleted_lines == 0
    assert same_res.replaced_lines == 0
    assert all(row.kind == "equal" and row.hunk_id == 0 for row in same_res.lines)
    _assert_diff_invariants(same_res, left_lines, left_lines)


def test_r_cmpd_001_equal_replace_insert_delete_and_unequal_pairing(tmp_path: Path) -> None:
    """All four row kinds plus unequal replace pairing (min replace + excess delete/insert) in one hunk."""
    from folio import compare_file as cf

    left_lines = [
        "ANCHOR_0",
        # Hunk 1: pure insert (0 -> 2)
        "ANCHOR_1",
        # Hunk 2: pure delete (2 -> 0)
        "del_a",
        "del_b",
        "ANCHOR_2",
        # Hunk 3: 1-to-1 replace
        "old_one",
        "ANCHOR_3",
        # Hunk 4: 3-to-1 unequal replace (1 replace + 2 delete)
        "u3_a",
        "u3_b",
        "u3_c",
        "ANCHOR_4",
        # Hunk 5: 1-to-3 unequal replace (1 replace + 2 insert)
        "u1_old",
        "ANCHOR_5",
    ]
    right_lines = [
        "ANCHOR_0",
        "ins_a",
        "ins_b",
        "ANCHOR_1",
        "ANCHOR_2",
        "new_one",
        "ANCHOR_3",
        "u3_new",
        "ANCHOR_4",
        "u1_a",
        "u1_b",
        "u1_c",
        "ANCHOR_5",
    ]
    left_file = _write_bytes(tmp_path / "l.txt", ("\n".join(left_lines) + "\n").encode("utf-8"))
    right_file = _write_bytes(tmp_path / "r.txt", ("\n".join(right_lines) + "\n").encode("utf-8"))

    res = cf.compare_text_files(left_file, right_file)
    assert res.status == "ok"
    assert len(res.hunks) == 5
    _assert_diff_invariants(res, left_lines, right_lines)

    # Verify exact row kinds per hunk (F-5 deterministic unequal-replace pairing)
    kinds_by_hunk = [
        [r.kind for r in res.lines[h.row_start : h.row_end]] for h in res.hunks
    ]
    assert kinds_by_hunk == [
        ["insert", "insert"],
        ["delete", "delete"],
        ["replace"],
        ["replace", "delete", "delete"],
        ["replace", "insert", "insert"],
    ]
    assert res.replaced_lines == 3
    assert res.deleted_lines == 4
    assert res.added_lines == 4


def test_r_cmpd_001_strict_eol_splitting_preserves_formfeed_and_latin1_nel(tmp_path: Path) -> None:
    """F-5: split strictly on CRLF/LF/CR — never split on form-feed, VT, NEL (0x85), U+2028, U+2029."""
    from folio import compare_file as cf

    # 1) UTF-8 with form-feed (\x0c), vertical tab (\x0b), U+2028, U+2029
    l_utf8_lines = [
        "page1\x0cpage2",
        "vtab\x0bold",
        "sep\u2028mid\u2029tail",
    ]
    r_utf8_lines = [
        "page1\x0cpage2",
        "vtab\x0bnew",
        "sep\u2028mid\u2029tail",
    ]
    l1 = _write_bytes(tmp_path / "ff_l.txt", ("\n".join(l_utf8_lines) + "\n").encode("utf-8"))
    r1 = _write_bytes(tmp_path / "ff_r.txt", ("\n".join(r_utf8_lines) + "\n").encode("utf-8"))
    res1 = cf.compare_text_files(l1, r1)
    assert res1.status == "ok"
    assert res1.left_line_count == 3
    assert res1.right_line_count == 3
    assert len(res1.hunks) == 1
    assert res1.lines[0].kind == "equal" and res1.lines[0].left_text == "page1\x0cpage2"
    assert res1.lines[1].kind == "replace" and res1.lines[1].left_text == "vtab\x0bold"
    assert res1.lines[2].kind == "equal" and res1.lines[2].left_text == "sep\u2028mid\u2029tail"
    _assert_diff_invariants(res1, l_utf8_lines, r_utf8_lines)

    # 2) latin-1 byte 0x85 (NEL) MUST NOT split a line
    l2 = _write_bytes(tmp_path / "nel_l.txt", b"alpha\x85beta\nold\n")
    r2 = _write_bytes(tmp_path / "nel_r.txt", b"alpha\x85beta\nnew\n")
    res2 = cf.compare_text_files(l2, r2)
    assert res2.status == "ok"
    assert res2.left_encoding == "latin-1"
    assert res2.right_encoding == "latin-1"
    assert res2.left_line_count == 2
    assert res2.right_line_count == 2
    assert res2.lines[0].left_text == "alpha\x85beta"
    assert res2.lines[0].kind == "equal"

    # 3) Classic CR, MIXED, single-unterminated NONE, and empty NONE
    l_cr = _write_bytes(tmp_path / "cr_l.txt", b"a\rb\rc\r")
    r_cr = _write_bytes(tmp_path / "cr_r.txt", b"a\rX\rc\r")
    res_cr = cf.compare_text_files(l_cr, r_cr)
    assert res_cr.left_eol == "CR"
    assert res_cr.right_eol == "CR"
    assert res_cr.left_line_count == 3
    assert res_cr.replaced_lines == 1

    l_mix = _write_bytes(tmp_path / "mix_l.txt", b"a\r\nb\nc\r\n")
    r_mix = _write_bytes(tmp_path / "mix_r.txt", b"a\r\nb\nc\r\n")
    res_mix = cf.compare_text_files(l_mix, r_mix)
    assert res_mix.status == "identical"
    assert res_mix.left_eol == "MIXED"

    l_unterm = _write_bytes(tmp_path / "unterm_l.txt", b"solo_old")
    r_unterm = _write_bytes(tmp_path / "unterm_r.txt", b"solo_new")
    res_unterm = cf.compare_text_files(l_unterm, r_unterm)
    assert res_unterm.left_eol == "NONE"
    assert res_unterm.left_has_trailing_newline is False
    assert res_unterm.right_has_trailing_newline is False
    assert res_unterm.left_line_count == 1

    l_empty = _write_bytes(tmp_path / "empty_l.txt", b"")
    r_empty = _write_bytes(tmp_path / "empty_r.txt", b"")
    res_empty = cf.compare_text_files(l_empty, r_empty)
    assert res_empty.status == "identical"
    assert res_empty.left_line_count == 0
    assert res_empty.right_line_count == 0
    assert res_empty.left_eol == "NONE"
    assert res_empty.left_has_trailing_newline is True
    assert res_empty.right_has_trailing_newline is True


def test_r_cmpd_001_repeating_2000_line_json_block_bounded_latency(tmp_path: Path) -> None:
    """F-1 / T-401: repeating 2,000-line JSON files with zero unique anchors finish in < 1.0s."""
    from folio import compare_file as cf

    # Zero unique anchors and 2000 * 2000 = 4,000,000 > MAX_MATCHER_BLOCK_AREA (250,000)
    left_lines = ['{"k": 1},' if i % 2 == 0 else '{"k": 2},' for i in range(2000)]
    right_lines = ['{"k": 1},' if i % 2 == 0 else '{"k": 3},' for i in range(2000)]
    left_file = _write_bytes(tmp_path / "rep_l.json", ("\n".join(left_lines) + "\n").encode("utf-8"))
    right_file = _write_bytes(tmp_path / "rep_r.json", ("\n".join(right_lines) + "\n").encode("utf-8"))

    t0 = time.perf_counter()
    res = cf.compare_text_files(left_file, right_file)
    elapsed = time.perf_counter() - t0

    assert elapsed < 1.0, f"Cubic stall detected: repeating 2000-line JSON diff took {elapsed:.3f}s"
    assert res.status == "ok"
    assert len(res.hunks) >= 1
    _assert_diff_invariants(res, left_lines, right_lines)

    # F-10a: Multi-block 20 x (500x500) repeating sections separated by unique headers must stay < 1.5s
    mb_left: list[str] = []
    mb_right: list[str] = []
    for sec in range(20):
        mb_left.append(f"// SECTION_{sec:02d}")
        mb_right.append(f"// SECTION_{sec:02d}")
        for j in range(500):
            mb_left.append("a" if j % 2 == 0 else "b")
            mb_right.append("a" if j % 2 == 0 else "c")
    mb_l = _write_bytes(tmp_path / "mb_l.txt", ("\n".join(mb_left) + "\n").encode("utf-8"))
    mb_r = _write_bytes(tmp_path / "mb_r.txt", ("\n".join(mb_right) + "\n").encode("utf-8"))
    t_mb = time.perf_counter()
    res_mb = cf.compare_text_files(mb_l, mb_r)
    dt_mb = time.perf_counter() - t_mb
    assert dt_mb < 1.5, f"Multi-block cumulative matcher stall (F-10): took {dt_mb:.3f}s"
    assert res_mb.status == "ok"
    _assert_diff_invariants(res_mb, mb_left, mb_right)

    # F-10b: Cascading unique anchors (k=3000) must stay bounded (< 0.8s, no O(N^2) anchor scan)
    k = 3000
    cas_left = [f"A_{i}" for i in range(k)] + [f"B_{i}" for i in range(k)]
    cas_right = [f"C_{i}" for i in range(k)] + [f"A_{i}" for i in range(k)]
    # Reverse one half of unique lines so cascading splits peel one anchor per level if uncapped:
    cas_left = ["ROOT"] + [f"U_{i}" for i in range(k)] + [f"U_{i}" for i in range(k - 1, -1, -1)] + ["END"]
    cas_right = ["ROOT"] + [f"U_{i}" for i in range(k - 1, -1, -1)] + [f"X_{i}" for i in range(k)] + ["END"]
    cas_l = _write_bytes(tmp_path / "cas_l.txt", ("\n".join(cas_left) + "\n").encode("utf-8"))
    cas_r = _write_bytes(tmp_path / "cas_r.txt", ("\n".join(cas_right) + "\n").encode("utf-8"))
    t_cas = time.perf_counter()
    res_cas = cf.compare_text_files(cas_l, cas_r)
    dt_cas = time.perf_counter() - t_cas
    assert dt_cas < 0.8, f"Cascading anchor O(N^2) stall (F-10): took {dt_cas:.3f}s"
    assert res_cas.status == "ok"
    _assert_diff_invariants(res_cas, cas_left, cas_right)


def test_r_cmpd_001_deep_unique_anchor_chain_and_swapped_lis_alignment(tmp_path: Path) -> None:
    """F-1: iterative anchor splitting handles >1,000 hunks and swapped unique anchors via LIS."""
    from folio import compare_file as cf

    # 1,500 alternating unique anchors and edits (exceeds Python default recursion limit 1000)
    left_lines: list[str] = []
    right_lines: list[str] = []
    for i in range(1500):
        left_lines.append(f"ANCHOR_{i:04d}")
        right_lines.append(f"ANCHOR_{i:04d}")
        left_lines.append(f"left_val_{i:04d}")
        right_lines.append(f"right_val_{i:04d}")
    left_lines.append("ANCHOR_END")
    right_lines.append("ANCHOR_END")

    l_deep = _write_bytes(tmp_path / "deep_l.txt", ("\n".join(left_lines) + "\n").encode("utf-8"))
    r_deep = _write_bytes(tmp_path / "deep_r.txt", ("\n".join(right_lines) + "\n").encode("utf-8"))
    res_deep = cf.compare_text_files(l_deep, r_deep)
    assert res_deep.status == "ok"
    assert len(res_deep.hunks) == 1500
    assert res_deep.replaced_lines == 1500
    _assert_diff_invariants(res_deep, left_lines, right_lines)

    # Swapped unique anchors: LIS of [U1, U2, U3] vs [U3, U1, U2] keeps U1 and U2 aligned as equal
    l_swap_lines = ["U1", "U2", "U3"]
    r_swap_lines = ["U3", "U1", "U2"]
    l_swap = _write_bytes(tmp_path / "swap_l.txt", ("\n".join(l_swap_lines) + "\n").encode("utf-8"))
    r_swap = _write_bytes(tmp_path / "swap_r.txt", ("\n".join(r_swap_lines) + "\n").encode("utf-8"))
    res_swap = cf.compare_text_files(l_swap, r_swap)
    assert res_swap.status == "ok"
    equal_texts = [r.left_text for r in res_swap.lines if r.kind == "equal"]
    assert equal_texts == ["U1", "U2"]
    _assert_diff_invariants(res_swap, l_swap_lines, r_swap_lines)


# ---------------------------------------------------------------------------
# R-CMPD-002: Whitespace, case, and line-ending comparison options
# ---------------------------------------------------------------------------


def test_r_cmpd_002_ignore_whitespace_body_only_and_eol_sensitivity(tmp_path: Path) -> None:
    """T-401 / F-5: ignore_whitespace normalizes horizontal [ \\t]+ on body, keeps EOL checks when ignore_eol=False."""
    from folio import compare_file as cf

    # Horizontal spaces/tabs normalized while raw display text is preserved
    l_ws = _write_bytes(tmp_path / "ws_l.c", b"  \tint   speed\t=\t42;  \nfoo bar\n")
    r_ws = _write_bytes(tmp_path / "ws_r.c", b"int speed = 42;\n\tfoo   bar\t\n")
    res = cf.compare_text_files(l_ws, r_ws, cf.FileDiffOptions(ignore_whitespace=True))
    assert res.status == "identical"
    assert res.hunks == ()
    assert res.lines[0].kind == "equal"
    assert res.lines[0].left_text == "  \tint   speed\t=\t42;  "
    assert res.lines[0].right_text == "int speed = 42;"
    assert res.lines[1].left_text == "foo bar"
    assert res.lines[1].right_text == "\tfoo   bar\t"

    # Collapsing [ \t]+ to single space still distinguishes "foo bar" from "foobar"
    l_tok = _write_bytes(tmp_path / "tok_l.txt", b"foo bar\n")
    r_tok = _write_bytes(tmp_path / "tok_r.txt", b"foobar\n")
    res_tok = cf.compare_text_files(l_tok, r_tok, cf.FileDiffOptions(ignore_whitespace=True))
    assert res_tok.status == "ok"
    assert res_tok.replaced_lines == 1

    # F-5 critical: ignore_whitespace=True with ignore_eol=False MUST still detect CRLF vs LF
    l_crlf = _write_bytes(tmp_path / "eol_l.txt", b"  a  b\r\n")
    r_lf = _write_bytes(tmp_path / "eol_r.txt", b"a b\n")
    res_eol_strict = cf.compare_text_files(
        l_crlf, r_lf, cf.FileDiffOptions(ignore_whitespace=True, ignore_eol=False)
    )
    assert res_eol_strict.status == "ok"
    assert len(res_eol_strict.hunks) == 1
    assert res_eol_strict.lines[0].kind == "replace"

    res_eol_ign = cf.compare_text_files(
        l_crlf, r_lf, cf.FileDiffOptions(ignore_whitespace=True, ignore_eol=True)
    )
    assert res_eol_ign.status == "identical"


def test_r_cmpd_002_ignore_case_casefold_preserves_raw_display_text(tmp_path: Path) -> None:
    """ignore_case uses casefold() and preserves original casing in left_text/right_text."""
    from folio import compare_file as cf

    l_case = _write_bytes(tmp_path / "case_l.txt", "Torque_Limit = 410\nStraße\n".encode("utf-8"))
    r_case = _write_bytes(tmp_path / "case_r.txt", "torque_limit = 410\nSTRASSE\n".encode("utf-8"))

    res = cf.compare_text_files(l_case, r_case, cf.FileDiffOptions(ignore_case=True))
    assert res.status == "identical"
    assert res.hunks == ()
    assert res.lines[0].kind == "equal"
    assert res.lines[0].left_text == "Torque_Limit = 410"
    assert res.lines[0].right_text == "torque_limit = 410"
    assert res.lines[1].kind == "equal"
    assert res.lines[1].left_text == "Straße"
    assert res.lines[1].right_text == "STRASSE"


def test_r_cmpd_002_ignore_eol_matches_crlf_lf_cr_and_preserves_eol_meta(tmp_path: Path) -> None:
    """ignore_eol classifies CRLF vs LF vs CR differences as equal while recording actual EOL kinds."""
    from folio import compare_file as cf

    l_crlf = _write_bytes(tmp_path / "crlf.txt", b"alpha\r\nbeta\r\n")
    r_lf = _write_bytes(tmp_path / "lf.txt", b"alpha\nbeta\n")
    r_cr = _write_bytes(tmp_path / "cr.txt", b"alpha\rbeta\r")

    res_lf = cf.compare_text_files(l_crlf, r_lf, cf.FileDiffOptions(ignore_eol=True))
    assert res_lf.status == "identical"
    assert res_lf.hunks == ()
    assert res_lf.left_eol == "CRLF"
    assert res_lf.right_eol == "LF"
    assert [r.left_text for r in res_lf.lines] == ["alpha", "beta"]

    res_cr = cf.compare_text_files(l_crlf, r_cr, cf.FileDiffOptions(ignore_eol=True))
    assert res_cr.status == "identical"
    assert res_cr.left_eol == "CRLF"
    assert res_cr.right_eol == "CR"


def test_r_cmpd_002_strict_defaults_catch_all_and_combined_flags_match(tmp_path: Path) -> None:
    """Strict defaults flag whitespace, case, and EOL diffs; enabling all three flags matches combined edits."""
    from folio import compare_file as cf

    # Whitespace diff caught under defaults
    a = _write_bytes(tmp_path / "s_ws_l.txt", b"  alpha\n")
    b = _write_bytes(tmp_path / "s_ws_r.txt", b"alpha\n")
    r_ws = cf.compare_text_files(a, b)
    assert r_ws.status == "ok" and r_ws.replaced_lines == 1

    # Case diff caught under defaults
    c = _write_bytes(tmp_path / "s_case_l.txt", b"Alpha\n")
    d = _write_bytes(tmp_path / "s_case_r.txt", b"alpha\n")
    r_case = cf.compare_text_files(c, d)
    assert r_case.status == "ok" and r_case.replaced_lines == 1

    # EOL diff caught under defaults
    e = _write_bytes(tmp_path / "s_eol_l.txt", b"alpha\r\n")
    f = _write_bytes(tmp_path / "s_eol_r.txt", b"alpha\n")
    r_eol = cf.compare_text_files(e, f)
    assert r_eol.status == "ok" and r_eol.replaced_lines == 1

    # Combined edits ignored when all 3 flags are True
    g = _write_bytes(tmp_path / "comb_l.txt", b"  \tHello\tWorld \r\n")
    h = _write_bytes(tmp_path / "comb_r.txt", b"hello world\n")
    r_comb = cf.compare_text_files(
        g,
        h,
        cf.FileDiffOptions(ignore_whitespace=True, ignore_case=True, ignore_eol=True),
    )
    assert r_comb.status == "identical"
    assert r_comb.lines[0].left_text == "  \tHello\tWorld "
    assert r_comb.lines[0].right_text == "hello world"


# ---------------------------------------------------------------------------
# R-CMPD-003: Viewport-lazy bounded intra-line character-span highlighting
# ---------------------------------------------------------------------------


def test_r_cmpd_003_single_token_replace_and_midline_insert_delete() -> None:
    """T-402 exact span (((12, 13),), ((12, 13),)) plus pure mid-line insertion and deletion."""
    from folio import compare_file as cf

    left = "TORQUE_LIM_410"
    right = "TORQUE_LIM_420"
    l_spans, r_spans = cf.compute_intraline_spans(left, right)
    assert (l_spans, r_spans) == (((12, 13),), ((12, 13),))
    assert left[l_spans[0][0] : l_spans[0][1]] == "1"
    assert right[r_spans[0][0] : r_spans[0][1]] == "2"

    # Pure mid-line insertion
    ins_l, ins_r = cf.compute_intraline_spans("abc_def", "abc_XYZ_def")
    _assert_valid_spans("abc_def", ins_l)
    _assert_valid_spans("abc_XYZ_def", ins_r)
    assert ins_l == ()
    assert len(ins_r) == 1
    assert _remove_spans("abc_XYZ_def", ins_r) == "abc_def"

    # Pure mid-line deletion
    del_l, del_r = cf.compute_intraline_spans("abc_XYZ_def", "abc_def")
    _assert_valid_spans("abc_XYZ_def", del_l)
    _assert_valid_spans("abc_def", del_r)
    assert len(del_l) == 1
    assert del_r == ()
    assert _remove_spans("abc_XYZ_def", del_l) == "abc_def"


def test_r_cmpd_003_multi_token_replace_sorted_non_overlapping_spans() -> None:
    """Multi-token edit emits sorted non-overlapping spans whose highlighted slices differ."""
    from folio import compare_file as cf

    left = "const int speed_min = 10; const int speed_max = 97;"
    right = "const int speed_min = 25; const int speed_max = 123;"
    l_spans, r_spans = cf.compute_intraline_spans(left, right)

    _assert_valid_spans(left, l_spans)
    _assert_valid_spans(right, r_spans)
    assert len(l_spans) >= 2
    assert len(r_spans) >= 2

    l_chunks = [left[s:e] for s, e in l_spans]
    r_chunks = [right[s:e] for s, e in r_spans]
    assert l_chunks != r_chunks
    assert "10" in "".join(l_chunks) and "97" in "".join(l_chunks)
    assert "25" in "".join(r_chunks) and "123" in "".join(r_chunks)
    assert _remove_spans(left, l_spans) == _remove_spans(right, r_spans)


def test_r_cmpd_003_identical_and_empty_strings_return_empty_spans() -> None:
    """Identical non-empty and empty string pairs return ((), ())."""
    from folio import compare_file as cf

    assert cf.compute_intraline_spans("identical line", "identical line") == ((), ())
    assert cf.compute_intraline_spans("", "") == ((), ())


def test_r_cmpd_003_over_cap_bool_and_invalid_max_chars_return_empty() -> None:
    """F-1 / F-9: inputs > max_chars, bool max_chars, <=0, and >MAX_INTRALINE_CHARS_CAP return ((), ())."""
    from folio import compare_file as cf

    # Over cap on left, right, and both
    assert cf.compute_intraline_spans("a" * 101, "b" * 10, max_chars=100) == ((), ())
    assert cf.compute_intraline_spans("a" * 10, "b" * 101, max_chars=100) == ((), ())
    assert cf.compute_intraline_spans("a" * 101, "b" * 101, max_chars=100) == ((), ())

    # Exact cap succeeds
    l_ok, r_ok = cf.compute_intraline_spans("a" * 100, "b" * 100, max_chars=100)
    assert l_ok == ((0, 100),) and r_ok == ((0, 100),)

    # bool and out-of-range max_chars rejected cleanly
    for bad_cap in (True, False, 0, -1, cf.MAX_INTRALINE_CHARS_CAP + 1):
        assert cf.compute_intraline_spans("abc", "axc", max_chars=bad_cap) == ((), ())


def test_r_cmpd_003_4096_char_pathological_line_bounded_latency_fallback() -> None:
    """F-1: 4,096-char pathological line finishes in < 0.5s with exact trimmed middle span."""
    from folio import compare_file as cf

    prefix = "PREFIX_0123456789___"
    suffix = "___9876543210_SUFFIX"
    # Distinct boundary chars X/Z and Y/W guarantee prefix/suffix trim stops at exact boundaries
    mid_len = 4096 - len(prefix) - len(suffix)
    assert mid_len * mid_len > cf.MAX_INTRALINE_AREA
    left = prefix + "X" + ("ab" * ((mid_len - 2) // 2)) + "Y" + suffix
    right = prefix + "Z" + ("ba" * ((mid_len - 2) // 2)) + "W" + suffix
    assert len(left) == 4096 and len(right) == 4096

    t0 = time.perf_counter()
    l_spans, r_spans = cf.compute_intraline_spans(left, right)
    elapsed = time.perf_counter() - t0

    assert elapsed < 0.5, f"Cubic stall detected: 4096-char intraline diff took {elapsed:.3f}s"
    _assert_valid_spans(left, l_spans)
    _assert_valid_spans(right, r_spans)
    assert l_spans == ((len(prefix), len(left) - len(suffix)),)
    assert r_spans == ((len(prefix), len(right) - len(suffix)),)


# ---------------------------------------------------------------------------
# R-CMPD-004: Safe text decoding, binary detection, and oversized-file cap
# ---------------------------------------------------------------------------


def test_r_cmpd_004_nul_byte_detected_as_binary_on_either_side(tmp_path: Path) -> None:
    """T-401: NUL bytes on left or right return status='binary' without text decoding."""
    from folio import compare_file as cf

    bin_file = _write_bytes(tmp_path / "fw.bin", b"\x7fELF\x00\x01\x02\x03")
    txt_file = _write_bytes(tmp_path / "notes.txt", b"plain ascii text\n")

    for l_path, r_path in ((bin_file, txt_file), (txt_file, bin_file)):
        res = cf.compare_text_files(l_path, r_path)
        assert res.status == "binary"
        assert res.lines == ()
        assert res.hunks == ()
        assert 0 < res.bytes_read <= bin_file.stat().st_size + txt_file.stat().st_size


def test_r_cmpd_004_oversized_file_rejected_before_read_zero_bytes(tmp_path: Path) -> None:
    """T-401: st_size > max_text_bytes returns status='oversized' without reading oversized file."""
    from folio import compare_file as cf

    big = _write_bytes(tmp_path / "big.txt", b"A" * 2000)
    small = _write_bytes(tmp_path / "small.txt", b"B" * 100)
    exact_l = _write_bytes(tmp_path / "exact_l.txt", b"C" * 1024)
    exact_r = _write_bytes(tmp_path / "exact_r.txt", b"D" * 1024)
    opts = cf.FileDiffOptions(max_text_bytes=1024)

    # Left exceeds cap -> rejected before reading any bytes
    res_l = cf.compare_text_files(big, small, opts)
    assert res_l.status == "oversized"
    assert res_l.bytes_read == 0
    assert res_l.lines == ()
    assert res_l.hunks == ()
    assert res_l.left_size == 2000

    # Right exceeds cap -> never reads the oversized right file
    res_r = cf.compare_text_files(small, big, opts)
    assert res_r.status == "oversized"
    assert res_r.bytes_read <= small.stat().st_size
    assert res_r.lines == ()
    assert res_r.hunks == ()
    assert res_r.right_size == 2000

    # Exact cap succeeds
    res_ok = cf.compare_text_files(exact_l, exact_r, opts)
    assert res_ok.status == "ok"
    assert res_ok.bytes_read == 2048


def test_r_cmpd_004_concurrent_growth_past_cap_bounded_oversized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-5: if file grows past max_text_bytes after fstat, read stops at max_text_bytes + 1."""
    from folio import compare_file as cf

    grown = _write_bytes(tmp_path / "grown.txt", b"X" * 500)
    other = _write_bytes(tmp_path / "other.txt", b"Y" * 50)
    real_fstat = os.fstat

    def _spoof_smaller_fstat(fd: int) -> os.stat_result:
        st = real_fstat(fd)
        if stat.S_ISREG(st.st_mode) and st.st_size == 500:
            vals = list(st)
            vals[stat.ST_SIZE] = 100  # below max_text_bytes=128
            return os.stat_result(vals)
        return st

    monkeypatch.setattr(os, "fstat", _spoof_smaller_fstat)

    res = cf.compare_text_files(grown, other, cf.FileDiffOptions(max_text_bytes=128))
    assert res.status == "oversized"
    assert res.lines == ()
    assert res.hunks == ()
    assert res.bytes_read <= 129


def test_r_cmpd_004_symlink_blocked_by_default_and_allowed_when_enabled(tmp_path: Path) -> None:
    """Symlink returns status='link' with bytes_read==0 by default, and compares when follow_symlinks=True."""
    from folio import compare_file as cf

    target = _write_bytes(tmp_path / "real_target.txt", b"target line\n")
    other = _write_bytes(tmp_path / "other.txt", b"other line\n")
    link = tmp_path / "sym.txt"
    _create_symlink(target, link)

    for l_path, r_path in ((link, other), (other, link)):
        res_blocked = cf.compare_text_files(l_path, r_path)
        assert res_blocked.status == "link"
        assert res_blocked.bytes_read == 0
        assert res_blocked.lines == ()
        assert res_blocked.hunks == ()

    res_allowed = cf.compare_text_files(link, other, cf.FileDiffOptions(follow_symlinks=True))
    assert res_allowed.status == "ok"
    assert res_allowed.replaced_lines == 1


def test_r_cmpd_004_posix_fifo_and_directory_rejected_non_blocking_error(tmp_path: Path) -> None:
    """Non-regular files (real POSIX FIFO and directory) fail fast with status='error' and zero bytes."""
    from folio import compare_file as cf

    normal = _write_bytes(tmp_path / "normal.txt", b"hello\n")
    subdir = tmp_path / "a_dir"
    subdir.mkdir()

    # Directory rejected on either side
    for l_path, r_path in ((subdir, normal), (normal, subdir)):
        res_dir = cf.compare_text_files(l_path, r_path)
        assert res_dir.status == "error"
        assert res_dir.bytes_read == 0
        assert res_dir.lines == ()
        _assert_no_terminal_controls(res_dir.error)

    # Real POSIX named pipe (FIFO) with zero writers must NOT block
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe.fifo"
        os.mkfifo(fifo)
        for l_path, r_path in ((fifo, normal), (normal, fifo)):
            res_fifo = _run_with_timeout(lambda lp=l_path, rp=r_path: cf.compare_text_files(lp, rp))
            assert res_fifo.status == "error"
            assert res_fifo.bytes_read == 0
            assert res_fifo.lines == ()
            _assert_no_terminal_controls(res_fifo.error)


def test_r_cmpd_004_missing_and_unreadable_file_sanitized_error_zero_bytes(tmp_path: Path) -> None:
    """Missing files and real chmod 0o000 unreadable files return sanitized status='error' with 0 bytes."""
    from folio import compare_file as cf

    present = _write_bytes(tmp_path / "present.txt", b"ok\n")
    missing = tmp_path / "does_not_exist.txt"

    for l_path, r_path in ((missing, present), (present, missing)):
        res = cf.compare_text_files(l_path, r_path)
        assert res.status == "error"
        assert res.bytes_read == 0
        assert res.lines == ()
        _assert_no_terminal_controls(res.error)

    if os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0:
        locked = _write_bytes(tmp_path / "locked.txt", b"secret\n")
        os.chmod(locked, 0o000)
        try:
            res_locked = cf.compare_text_files(locked, present)
            assert res_locked.status == "error"
            assert res_locked.bytes_read == 0
            assert res_locked.lines == ()
            _assert_no_terminal_controls(res_locked.error)
        finally:
            os.chmod(locked, 0o644)


def test_r_cmpd_004_mocked_os_error_ansi_osc_payload_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OS errors containing ANSI CSI/OSC escapes and control chars are sanitized before returning."""
    from folio import compare_file as cf

    target = _write_bytes(tmp_path / "denied.txt", b"abc\n")
    other = _write_bytes(tmp_path / "other.txt", b"def\n")
    target_norm = os.path.normcase(os.path.abspath(str(target)))
    real_open = os.open

    def _boom_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        p_norm = os.path.normcase(os.path.abspath(_strip_win_long_prefix(os.fsdecode(path))))
        if p_norm == target_norm:
            raise PermissionError("\x1b[31mDenied\x1b]0;pwn\x07\r\n   forbidden\x9b2J")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", _boom_open)

    res = cf.compare_text_files(target, other)
    assert res.status == "error"
    assert res.bytes_read == 0
    assert res.lines == ()
    _assert_no_terminal_controls(res.error)
    assert "Denied" in (res.error or "")


def test_r_cmpd_004_utf8_sig_bom_utf8_and_latin1_fallback_keeps_bom_bytes(tmp_path: Path) -> None:
    """F-5: utf-8-sig strips BOM only on valid UTF-8; latin-1 fallback preserves leading BOM bytes."""
    from folio import compare_file as cf

    bom_valid = _write_bytes(tmp_path / "bom_ok.txt", b"\xef\xbb\xbfhello\n")
    plain_utf8 = _write_bytes(tmp_path / "plain.txt", "hello é\n".encode("utf-8"))
    latin1_only = _write_bytes(tmp_path / "lat.txt", b"caf\xe9\n")
    bom_invalid_utf8 = _write_bytes(tmp_path / "bom_bad.txt", b"\xef\xbb\xbfbad\xff\n")

    res1 = cf.compare_text_files(bom_valid, plain_utf8)
    assert res1.status == "ok"
    assert res1.left_encoding == "utf-8-sig"
    assert res1.right_encoding == "utf-8"
    assert res1.lines[0].left_text == "hello"
    assert res1.lines[0].right_text == "hello é"

    res2 = cf.compare_text_files(latin1_only, bom_invalid_utf8)
    assert res2.status == "ok"
    assert res2.left_encoding == "latin-1"
    assert res2.right_encoding == "latin-1"
    assert res2.lines[0].left_text == "café"
    # BOM bytes \xef\xbb\xbf MUST NOT be stripped when UTF-8 decoding failed and fell back to latin-1
    assert res2.lines[0].right_text == "\xef\xbb\xbfbad\xff"


# ---------------------------------------------------------------------------
# R-CMPD-005: Bounded 64 KB windowed binary Hex Diff
# ---------------------------------------------------------------------------


def test_r_cmpd_005_256kb_window_offset_alignment_mask_and_read_cap(tmp_path: Path) -> None:
    """T-405: 256 KB binary window at unaligned 0x1005 aligns to 0x1000, caps reads, marks exact bytes."""
    from folio import compare_file as cf

    size = 256 * 1024
    left_buf = bytearray(b"\x55" * size)
    right_buf = bytearray(b"\x55" * size)
    right_buf[0x1008] = 0xAA
    right_buf[0x101F] = 0xBB

    left_file = _write_bytes(tmp_path / "fw_a.bin", bytes(left_buf))
    right_file = _write_bytes(tmp_path / "fw_b.bin", bytes(right_buf))

    res = cf.compare_binary_window(left_file, right_file, offset=0x1005, window_bytes=64)
    _assert_frozen_slotted_dataclass(res)
    _assert_frozen_slotted_dataclass(res.rows[0])

    assert res.status == "ok"
    assert res.error is None
    assert res.offset == 0x1000
    assert res.window_bytes == 64
    assert res.left_total_size == size
    assert res.right_total_size == size
    assert res.bytes_read <= 2 * 64
    assert res.bytes_read == 128
    assert res.changed_bytes == 2
    assert len(res.rows) == 4
    assert [r.offset for r in res.rows] == [0x1000, 0x1010, 0x1020, 0x1030]

    # Row 0: only byte index 8 differs
    assert res.rows[0].diff_mask == tuple(i == 8 for i in range(16))
    # Row 1: only byte index 15 differs
    assert res.rows[1].diff_mask == tuple(i == 15 for i in range(16))
    # Rows 2 and 3: identical
    assert res.rows[2].diff_mask == (False,) * 16
    assert res.rows[3].diff_mask == (False,) * 16


def test_r_cmpd_005_ascii_projection_printable_and_non_printable_bounds(tmp_path: Path) -> None:
    """ASCII projection keeps printable 0x20..0x7E verbatim and maps all other bytes to '.'."""
    from folio import compare_file as cf

    left_raw = bytes([0x00, 0x09, 0x0A, 0x1F, 0x20, 0x21, 0x41, 0x5A, 0x61, 0x7A, 0x7E, 0x7F, 0x80, 0xC0, 0xFE, 0xFF])
    right_raw = bytes([0x01, 0x09, 0x0A, 0x1F, 0x20, 0x30, 0x42, 0x5A, 0x61, 0x7A, 0x7E, 0x7F, 0x81, 0xC0, 0xFE, 0xFF])

    l_file = _write_bytes(tmp_path / "asc_l.bin", left_raw)
    r_file = _write_bytes(tmp_path / "asc_r.bin", right_raw)

    res = cf.compare_binary_window(l_file, r_file, offset=0, window_bytes=16)
    assert res.status == "ok"
    assert len(res.rows) == 1
    row = res.rows[0]

    expected_l_ascii = "".join(chr(b) if 0x20 <= b <= 0x7E else "." for b in left_raw)
    expected_r_ascii = "".join(chr(b) if 0x20 <= b <= 0x7E else "." for b in right_raw)
    expected_mask = tuple(a != b for a, b in zip(left_raw, right_raw))

    assert row.left_bytes == left_raw
    assert row.right_bytes == right_raw
    assert row.left_ascii == expected_l_ascii
    assert row.right_ascii == expected_r_ascii
    assert row.diff_mask == expected_mask
    assert res.changed_bytes == sum(expected_mask)


def test_r_cmpd_005_different_length_eof_padding_and_exact_diff_mask(tmp_path: Path) -> None:
    """F-8: unequal-length EOF rows have len(diff_mask) == max(len(left), len(right)) with True tail."""
    from folio import compare_file as cf

    # Right longer than left (20 vs 26 bytes)
    l_short = _write_bytes(tmp_path / "short.bin", b"A" * 20)
    r_long = _write_bytes(tmp_path / "long.bin", b"A" * 20 + b"BCDEFG")

    res1 = cf.compare_binary_window(l_short, r_long, offset=0, window_bytes=64)
    assert res1.status == "ok"
    assert res1.left_total_size == 20
    assert res1.right_total_size == 26
    assert res1.bytes_read == 46
    assert res1.changed_bytes == 6
    assert len(res1.rows) == 2
    assert res1.rows[0].diff_mask == (False,) * 16
    assert res1.rows[1].left_bytes == b"AAAA"
    assert res1.rows[1].right_bytes == b"AAAABCDEFG"
    assert len(res1.rows[1].diff_mask) == 10
    assert res1.rows[1].diff_mask == (False,) * 4 + (True,) * 6
    assert res1.rows[1].left_ascii == "AAAA"
    assert res1.rows[1].right_ascii == "AAAABCDEFG"

    # Left longer than right spanning full extra row + partial final row (35 vs 10 bytes)
    l_big = _write_bytes(tmp_path / "big_l.bin", b"Z" * 35)
    r_tiny = _write_bytes(tmp_path / "tiny_r.bin", b"Z" * 10)
    res2 = cf.compare_binary_window(l_big, r_tiny, offset=0, window_bytes=64)
    assert res2.status == "ok"
    assert res2.changed_bytes == 25
    assert len(res2.rows) == 3
    assert res2.rows[0].diff_mask == (False,) * 10 + (True,) * 6
    assert res2.rows[1].left_bytes == b"Z" * 16 and res2.rows[1].right_bytes == b""
    assert res2.rows[1].diff_mask == (True,) * 16
    assert res2.rows[2].left_bytes == b"ZZZ" and res2.rows[2].right_bytes == b""
    assert res2.rows[2].diff_mask == (True,) * 3


def test_r_cmpd_005_identical_window_past_eof_and_empty_files(tmp_path: Path) -> None:
    """T-405 / F-8: identical window, offset >= max_size, and 0-byte pairs yield status='identical_window'."""
    from folio import compare_file as cf

    size = 128 * 1024
    buf_l = bytearray(b"\x11" * size)
    buf_r = bytearray(b"\x11" * size)
    buf_r[0x18000] = 0x22  # outside the queried window [0x1000, 0x1040)

    l_file = _write_bytes(tmp_path / "id_l.bin", bytes(buf_l))
    r_file = _write_bytes(tmp_path / "id_r.bin", bytes(buf_r))

    # Matching window inside differing files
    res_win = cf.compare_binary_window(l_file, r_file, offset=0x1000, window_bytes=64)
    assert res_win.status == "identical_window"
    assert res_win.changed_bytes == 0
    assert len(res_win.rows) == 4
    assert all(row.diff_mask == (False,) * 16 for row in res_win.rows)

    # Past EOF (offset >= max_size)
    res_eof = cf.compare_binary_window(l_file, r_file, offset=size + 0x100, window_bytes=64)
    assert res_eof.status == "identical_window"
    assert res_eof.rows == ()
    assert res_eof.changed_bytes == 0
    assert res_eof.bytes_read == 0
    assert res_eof.offset == size + 0x100

    # Both empty files
    e_l = _write_bytes(tmp_path / "e_l.bin", b"")
    e_r = _write_bytes(tmp_path / "e_r.bin", b"")
    res_empty = cf.compare_binary_window(e_l, e_r, offset=0, window_bytes=64)
    assert res_empty.status == "identical_window"
    assert res_empty.rows == ()
    assert res_empty.changed_bytes == 0
    assert res_empty.bytes_read == 0


def test_r_cmpd_005_default_64kb_ceiling_symlink_refusal_and_special_file(tmp_path: Path) -> None:
    """Default 64 KB window caps bytes_read <= 2*64KB; symlinks return 'link'; FIFO/missing return 'error'."""
    from folio import compare_file as cf

    big_l = _write_bytes(tmp_path / "b_l.bin", b"\x00" * (256 * 1024))
    big_r = _write_bytes(tmp_path / "b_r.bin", b"\x00" * (256 * 1024))
    res_cap = cf.compare_binary_window(big_l, big_r)
    assert res_cap.status == "identical_window"
    assert res_cap.bytes_read <= 2 * cf.DEFAULT_HEX_WINDOW_BYTES
    assert res_cap.bytes_read == 2 * cf.DEFAULT_HEX_WINDOW_BYTES

    # Symlink refusal
    sym = tmp_path / "sym.bin"
    _create_symlink(big_l, sym)
    res_link = cf.compare_binary_window(sym, big_r, offset=0, window_bytes=64)
    assert res_link.status == "link"
    assert res_link.bytes_read == 0
    assert res_link.rows == ()

    res_follow = cf.compare_binary_window(sym, big_r, offset=0, window_bytes=64, follow_symlinks=True)
    assert res_follow.status == "identical_window"

    # Missing file
    res_miss = cf.compare_binary_window(tmp_path / "nope.bin", big_r, offset=0, window_bytes=64)
    assert res_miss.status == "error"
    assert res_miss.bytes_read == 0
    assert res_miss.rows == ()
    _assert_no_terminal_controls(res_miss.error)

    # POSIX FIFO non-blocking refusal
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "hex.fifo"
        os.mkfifo(fifo)
        res_fifo = _run_with_timeout(
            lambda: cf.compare_binary_window(fifo, big_r, offset=0, window_bytes=64)
        )
        assert res_fifo.status == "error"
        assert res_fifo.bytes_read == 0
        assert res_fifo.rows == ()
        _assert_no_terminal_controls(res_fifo.error)


# ---------------------------------------------------------------------------
# R-CMPD-006: Next and previous differing binary offset search
# ---------------------------------------------------------------------------


def test_r_cmpd_006_forward_inclusive_search_across_chunks(tmp_path: Path) -> None:
    """T-406: forward search is inclusive over [start_offset, max_size) across multi-chunk boundaries."""
    from folio import compare_file as cf

    size = 200 * 1024
    buf_l = bytearray(b"\x33" * size)
    buf_r = bytearray(b"\x33" * size)
    buf_r[0x20005] = 0x77
    buf_r[0x2801A] = 0x88

    l_file = _write_bytes(tmp_path / "fwd_l.bin", bytes(buf_l))
    r_file = _write_bytes(tmp_path / "fwd_r.bin", bytes(buf_r))

    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=0, direction="next") == 0x20000
    # Inclusive at exact diff byte 0x20005
    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=0x20005, direction="next") == 0x20000
    # One byte past first diff advances to second diff
    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=0x20006, direction="next") == 0x28010
    # Past last diff returns None
    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=0x2801B, direction="next") is None

    # Small custom chunk_bytes verifies chunk-boundary seams (0x1FFF / 0x2000)
    b1 = bytearray(b"\x00" * 16384)
    b2 = bytearray(b"\x00" * 16384)
    b2[0x1FFF] = 0x01
    b2[0x2000] = 0x02
    f1 = _write_bytes(tmp_path / "seam_l.bin", bytes(b1))
    f2 = _write_bytes(tmp_path / "seam_r.bin", bytes(b2))
    assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0, direction="next", chunk_bytes=4096) == 0x1FF0
    assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0x2000, direction="next", chunk_bytes=4096) == 0x2000


def test_r_cmpd_006_backward_strictly_exclusive_search_no_self_loop(tmp_path: Path) -> None:
    """T-406 / F-8: backward scan is strictly exclusive over [0, min(start_offset, max_size)), never self-looping."""
    from folio import compare_file as cf

    size = 200 * 1024
    # Single-diff T-406 fixture
    buf_l = bytearray(b"\x44" * size)
    buf_r = bytearray(b"\x44" * size)
    buf_r[0x20005] = 0x99
    l_single = _write_bytes(tmp_path / "s_l.bin", bytes(buf_l))
    r_single = _write_bytes(tmp_path / "s_r.bin", bytes(buf_r))

    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0x30000, direction="prev") == 0x20000
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0x20006, direction="prev") == 0x20000
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0x20005, direction="prev") is None
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0x20000, direction="prev") is None
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0, direction="prev") is None
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=0x20010, direction="next") is None
    # Past-EOF start_offset clamps to max_size and finds the last diff
    assert cf.find_next_binary_diff_offset(l_single, r_single, start_offset=size + 0x5000, direction="prev") == 0x20000

    # Two-diff fixture proves backward steps cleanly from second diff to first diff without self-loop
    buf_r[0x05003] = 0xAA
    r_two = _write_bytes(tmp_path / "two_r.bin", bytes(buf_r))
    assert cf.find_next_binary_diff_offset(l_single, r_two, start_offset=0x30000, direction="prev") == 0x20000
    assert cf.find_next_binary_diff_offset(l_single, r_two, start_offset=0x20000, direction="prev") == 0x05000
    assert cf.find_next_binary_diff_offset(l_single, r_two, start_offset=0x05000, direction="prev") is None


def test_r_cmpd_006_unequal_length_tail_diff_forward_and_backward(tmp_path: Path) -> None:
    """F-8: tail bytes in [min_size, max_size) count as differing in both forward and backward scans."""
    from folio import compare_file as cf

    # Large multi-chunk unequal pair (70,000 vs 70,050 bytes)
    l_70k = _write_bytes(tmp_path / "tail_l.bin", b"\x12" * 70000)
    r_70k = _write_bytes(tmp_path / "tail_r.bin", b"\x12" * 70050)

    assert cf.find_next_binary_diff_offset(l_70k, r_70k, start_offset=0, direction="next") == (70000 // 16) * 16
    assert cf.find_next_binary_diff_offset(l_70k, r_70k, start_offset=70010, direction="next") == (70010 // 16) * 16
    assert cf.find_next_binary_diff_offset(l_70k, r_70k, start_offset=70050, direction="next") is None
    assert cf.find_next_binary_diff_offset(l_70k, r_70k, start_offset=70050, direction="prev") == (70049 // 16) * 16
    assert cf.find_next_binary_diff_offset(l_70k, r_70k, start_offset=70000, direction="prev") is None

    # Unaligned min_size (100 vs 105 bytes)
    l_un = _write_bytes(tmp_path / "un_l.bin", b"\xAB" * 100)
    r_un = _write_bytes(tmp_path / "un_r.bin", b"\xAB" * 105)
    assert cf.find_next_binary_diff_offset(l_un, r_un, start_offset=0, direction="next") == 96
    assert cf.find_next_binary_diff_offset(l_un, r_un, start_offset=105, direction="prev") == 96
    assert cf.find_next_binary_diff_offset(l_un, r_un, start_offset=100, direction="prev") is None


def test_r_cmpd_006_identical_streams_empty_files_and_symlink_return_none(tmp_path: Path) -> None:
    """Identical streams, empty files, identical remaining tail, and refused symlinks return None."""
    from folio import compare_file as cf

    data = bytes(i % 251 for i in range(140 * 1024))
    l_id = _write_bytes(tmp_path / "id_l.bin", data)
    r_id = _write_bytes(tmp_path / "id_r.bin", data)
    assert cf.find_next_binary_diff_offset(l_id, r_id, start_offset=0, direction="next") is None
    assert cf.find_next_binary_diff_offset(l_id, r_id, start_offset=len(data), direction="prev") is None

    # Early diff only at 0x0010 -> forward from 0x0020 returns None
    early = bytearray(data)
    early[0x0010] ^= 0xFF
    r_early = _write_bytes(tmp_path / "early_r.bin", bytes(early))
    assert cf.find_next_binary_diff_offset(l_id, r_early, start_offset=0x0020, direction="next") is None

    # Empty files
    e1 = _write_bytes(tmp_path / "e1.bin", b"")
    e2 = _write_bytes(tmp_path / "e2.bin", b"")
    assert cf.find_next_binary_diff_offset(e1, e2, start_offset=0, direction="next") is None
    assert cf.find_next_binary_diff_offset(e1, e2, start_offset=0, direction="prev") is None

    # Symlink with follow_symlinks=False returns None cleanly
    sym = tmp_path / "sym.bin"
    _create_symlink(r_early, sym)
    assert cf.find_next_binary_diff_offset(l_id, sym, start_offset=0, direction="next", follow_symlinks=False) is None


def test_r_cmpd_006_precancelled_event_returns_none_immediately(tmp_path: Path) -> None:
    """Pre-set cancel_event returns None even when byte 0 differs."""
    from folio import compare_file as cf

    l_file = _write_bytes(tmp_path / "c_l.bin", b"\x01" * 4096)
    r_file = _write_bytes(tmp_path / "c_r.bin", b"\x02" * 4096)
    ev = threading.Event()
    ev.set()

    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=0, direction="next", cancel_event=ev) is None
    assert cf.find_next_binary_diff_offset(l_file, r_file, start_offset=4096, direction="prev", cancel_event=ev) is None


def test_r_cmpd_006_mid_scan_cancel_stops_early_and_returns_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Setting cancel_event mid-scan aborts promptly before scanning the remaining stream."""
    from folio import compare_file as cf

    size = 256 * 1024
    buf_l = bytearray(b"\x22" * size)
    buf_r = bytearray(b"\x22" * size)
    buf_r[size - 1] = 0x99  # diff at very end so scan must traverse many 4 KB chunks

    l_file = _write_bytes(tmp_path / "mc_l.bin", bytes(buf_l))
    r_file = _write_bytes(tmp_path / "mc_r.bin", bytes(buf_r))

    ev = threading.Event()
    read_calls = 0
    real_os_read = os.read
    real_fdopen = os.fdopen

    def _spy_os_read(fd: int, n: int) -> bytes:
        nonlocal read_calls
        read_calls += 1
        if read_calls >= 4:
            ev.set()
        return real_os_read(fd, n)

    class _CancelStreamProxy:
        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def read(self, n: int = -1) -> bytes:
            nonlocal read_calls
            read_calls += 1
            if read_calls >= 4:
                ev.set()
            return self._inner.read(n)

        def seek(self, *args: Any, **kwargs: Any) -> int:
            return self._inner.seek(*args, **kwargs)

        def tell(self) -> int:
            return self._inner.tell()

        def close(self) -> None:
            self._inner.close()

        def __enter__(self) -> "_CancelStreamProxy":
            self._inner.__enter__()
            return self

        def __exit__(self, *exc: Any) -> Any:
            return self._inner.__exit__(*exc)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._inner, name)

    def _spy_fdopen(fd: int, *args: Any, **kwargs: Any) -> Any:
        return _CancelStreamProxy(real_fdopen(fd, *args, **kwargs))

    monkeypatch.setattr(os, "read", _spy_os_read)
    monkeypatch.setattr(os, "fdopen", _spy_fdopen)

    found = cf.find_next_binary_diff_offset(
        l_file, r_file, start_offset=0, direction="next", chunk_bytes=4096, cancel_event=ev
    )
    assert found is None
    assert ev.is_set()
    # Full scan of 256 KB x 2 files at 4 KB chunks would need ~128 reads; cancel must stop far earlier
    assert 4 <= read_calls <= 20


# ---------------------------------------------------------------------------
# R-CMPD-007: Git-compatible unified diff hunk generation and hunk navigation
# ---------------------------------------------------------------------------


def test_r_cmpd_007_unified_diff_context_merge_c_quoting_and_git_apply(tmp_path: Path) -> None:
    """F-4: honors FileDiffOptions.context_lines, merges overlapping hunks, C-quotes labels, applies via git."""
    from folio import compare_file as cf

    left_lines = [f"line_{i:02d}" for i in range(1, 16)]
    right_lines = list(left_lines)
    right_lines[2] = "line_03_EDIT"  # 1-based line 3
    right_lines[6] = "line_07_EDIT"  # 1-based line 7 (3 unchanged lines between 3 and 7)

    left_raw = ("\n".join(left_lines) + "\n").encode("utf-8")
    right_raw = ("\n".join(right_lines) + "\n").encode("utf-8")
    l_file = _write_bytes(tmp_path / "u_l.txt", left_raw)
    r_file = _write_bytes(tmp_path / "u_r.txt", right_raw)

    # context_lines=1 via FileDiffOptions -> gap of 3 lines > 2*1 -> 2 separate @@ hunks
    res_ctx1 = cf.compare_text_files(l_file, r_file, cf.FileDiffOptions(context_lines=1))
    assert res_ctx1.context_lines == 1
    patch_split = cf.format_unified_diff(res_ctx1, left_label="a/sample.txt", right_label="b/sample.txt")
    hunk_headers_split = [ln for ln in patch_split if ln.startswith("@@ ")]
    assert len(hunk_headers_split) == 2

    # context_lines=2 override -> gap of 3 lines <= 2*2 -> merged into 1 single @@ hunk
    patch_merged = cf.format_unified_diff(
        res_ctx1, context_lines=2, left_label="a/sample.txt", right_label="b/sample.txt"
    )
    hunk_headers_merged = [ln for ln in patch_merged if ln.startswith("@@ ")]
    assert len(hunk_headers_merged) == 1

    # Verify both split and merged patches with real `git apply`
    if shutil.which("git"):
        out_split = _apply_patch_with_git(tmp_path / "git_split", "sample.txt", left_raw, patch_split)
        assert out_split == right_raw
        out_merged = _apply_patch_with_git(tmp_path / "git_merged", "sample.txt", left_raw, patch_merged)
        assert out_merged == right_raw

    # C-quoting special labels with \t, ", \, and stripping \r/\n/\x00
    patch_quoted = cf.format_unified_diff(
        res_ctx1,
        left_label='a/dir\t"q"\\x\r\n\x00.txt',
        right_label='b/dir\t"q"\\x\r\n\x00.txt',
    )
    assert patch_quoted[0].startswith('--- "') and patch_quoted[0].endswith('"')
    assert patch_quoted[1].startswith('+++ "') and patch_quoted[1].endswith('"')
    for hdr in patch_quoted[:2]:
        assert "\t" not in hdr
        assert "\r" not in hdr
        assert "\n" not in hdr
        assert "\x00" not in hdr
        assert "\\t" in hdr
        assert '\\"' in hdr
        assert "\\\\" in hdr

    # Real git apply against a tab-containing filename on POSIX
    if os.name != "nt" and shutil.which("git"):
        patch_tab = cf.format_unified_diff(
            res_ctx1,
            left_label="a/has\ttab.txt",
            right_label="b/has\ttab.txt",
        )
        assert patch_tab[0] == '--- "a/has\\ttab.txt"'
        assert patch_tab[1] == '+++ "b/has\\ttab.txt"'
        out_tab = _apply_patch_with_git(tmp_path / "git_tab", "has\ttab.txt", left_raw, patch_tab)
        assert out_tab == right_raw


def test_r_cmpd_007_zero_count_insert_and_delete_arithmetic_git_apply(tmp_path: Path) -> None:
    """T-403 / F-4: zero-count insert/delete headers use preceding line number and pass git apply."""
    from folio import compare_file as cf

    has_git = bool(shutil.which("git"))
    cases = [
        ("mid_insert", b"a\nb\n", b"a\nX\nb\n", "@@ -1,0 +2,1 @@"),
        ("top_insert", b"a\nb\n", b"X\nY\na\nb\n", "@@ -0,0 +1,2 @@"),
        ("pure_delete", b"a\nX\nb\n", b"a\nb\n", "@@ -2,1 +1,0 @@"),
        ("empty_to_text", b"", b"first\n", "@@ -0,0 +1,1 @@"),
        ("text_to_empty", b"first\n", b"", "@@ -1,1 +0,0 @@"),
    ]
    for name, left_raw, right_raw, expected_header in cases:
        l_path = _write_bytes(tmp_path / f"{name}_l.txt", left_raw)
        r_path = _write_bytes(tmp_path / f"{name}_r.txt", right_raw)
        diff_res = cf.compare_text_files(l_path, r_path)
        patch = cf.format_unified_diff(
            diff_res,
            context_lines=0,
            left_label="a/target.txt",
            right_label="b/target.txt",
        )
        assert expected_header in patch, f"{name}: expected {expected_header!r} in {patch!r}"
        if has_git:
            patched = _apply_patch_with_git(
                tmp_path / f"git_{name}",
                "target.txt",
                left_raw,
                patch,
                unidiff_zero=True,
            )
            assert patched == right_raw, f"{name}: git apply produced {patched!r} != {right_raw!r}"


def test_r_cmpd_007_missing_trailing_newline_marker_git_apply(tmp_path: Path) -> None:
    """T-403 / F-4: emits '\\ No newline at end of file' at exact affected side and passes git apply."""
    from folio import compare_file as cf

    marker = "\\ No newline at end of file"
    has_git = bool(shutil.which("git"))

    # A) Left missing trailing newline, right has trailing newline
    la, ra = b"line1\nlast_old", b"line1\nlast_new\n"
    res_a = cf.compare_text_files(_write_bytes(tmp_path / "a_l.txt", la), _write_bytes(tmp_path / "a_r.txt", ra))
    assert res_a.left_has_trailing_newline is False
    assert res_a.right_has_trailing_newline is True
    patch_a = cf.format_unified_diff(res_a, left_label="a/f.txt", right_label="b/f.txt")
    idx_old = patch_a.index("-last_old")
    assert patch_a[idx_old + 1] == marker
    assert patch_a.count(marker) == 1
    if has_git:
        assert _apply_patch_with_git(tmp_path / "git_a", "f.txt", la, patch_a) == ra

    # B) Left has trailing newline, right missing trailing newline
    lb, rb = b"line1\nlast_old\n", b"line1\nlast_new"
    res_b = cf.compare_text_files(_write_bytes(tmp_path / "b_l.txt", lb), _write_bytes(tmp_path / "b_r.txt", rb))
    assert res_b.left_has_trailing_newline is True
    assert res_b.right_has_trailing_newline is False
    patch_b = cf.format_unified_diff(res_b, left_label="a/f.txt", right_label="b/f.txt")
    idx_new = patch_b.index("+last_new")
    assert patch_b[idx_new + 1] == marker
    assert patch_b.count(marker) == 1
    if has_git:
        assert _apply_patch_with_git(tmp_path / "git_b", "f.txt", lb, patch_b) == rb

    # C) Both missing trailing newline with unchanged final context line
    lc, rc = b"line1\nlast_same", b"line1_mod\nlast_same"
    res_c = cf.compare_text_files(_write_bytes(tmp_path / "c_l.txt", lc), _write_bytes(tmp_path / "c_r.txt", rc))
    assert res_c.left_has_trailing_newline is False
    assert res_c.right_has_trailing_newline is False
    patch_c = cf.format_unified_diff(res_c, left_label="a/f.txt", right_label="b/f.txt")
    assert marker in patch_c
    if has_git:
        assert _apply_patch_with_git(tmp_path / "git_c", "f.txt", lc, patch_c) == rc


def test_r_cmpd_007_identical_non_ok_and_invalid_context_return_empty(tmp_path: Path) -> None:
    """T-403: identical, binary/error results, and invalid context_lines return ()."""
    from folio import compare_file as cf

    f1 = _write_bytes(tmp_path / "f1.txt", b"same\n")
    f2 = _write_bytes(tmp_path / "f2.txt", b"same\n")
    f3 = _write_bytes(tmp_path / "f3.txt", b"diff\n")
    fbin = _write_bytes(tmp_path / "f.bin", b"\x00bin")

    res_same = cf.compare_text_files(f1, f2)
    assert cf.format_unified_diff(res_same) == ()

    res_bin = cf.compare_text_files(fbin, f1)
    assert cf.format_unified_diff(res_bin) == ()

    res_ok = cf.compare_text_files(f1, f3)
    assert res_ok.status == "ok"
    for bad_ctx in (-1, cf.MAX_UNIFIED_CONTEXT + 1, True, False):
        assert cf.format_unified_diff(res_ok, context_lines=bad_ctx) == ()


def test_r_cmpd_007_step_hunk_index_next_prev_mid_hunk_and_wrap() -> None:
    """T-404 / F-9: step_hunk_index navigates next/prev across hunks, mid-hunk rows, and wrap modes."""
    from folio import compare_file as cf

    # T-404 committed example: hunks at rows (2, 10)
    hunks_t404 = (
        cf.FileDiffHunk(hunk_id=1, row_start=2, row_end=4, left_start=2, left_end=4, right_start=2, right_end=4),
        cf.FileDiffHunk(hunk_id=2, row_start=10, row_end=12, left_start=10, left_end=12, right_start=10, right_end=12),
    )
    assert cf.step_hunk_index(hunks_t404, 2, "next") == 10

    # Three hunks at row starts (2, 10, 20)
    hunks = (
        *hunks_t404,
        cf.FileDiffHunk(hunk_id=3, row_start=20, row_end=23, left_start=20, left_end=23, right_start=20, right_end=23),
    )
    # Forward stepping + wrap
    assert cf.step_hunk_index(hunks, -1, "next", wrap=False) == 2
    assert cf.step_hunk_index(hunks, 2, "next", wrap=False) == 10
    assert cf.step_hunk_index(hunks, 3, "next", wrap=False) == 10  # mid-hunk 1 -> hunk 2
    assert cf.step_hunk_index(hunks, 10, "next", wrap=False) == 20
    assert cf.step_hunk_index(hunks, 20, "next", wrap=False) is None
    assert cf.step_hunk_index(hunks, 20, "next", wrap=True) == 2

    # Backward stepping + wrap
    assert cf.step_hunk_index(hunks, 25, "prev", wrap=False) == 20
    assert cf.step_hunk_index(hunks, 20, "prev", wrap=False) == 10
    assert cf.step_hunk_index(hunks, 11, "prev", wrap=False) == 10  # mid-hunk 2 -> row_start 10 (< 11)
    assert cf.step_hunk_index(hunks, 10, "prev", wrap=False) == 2
    assert cf.step_hunk_index(hunks, 2, "prev", wrap=False) is None
    assert cf.step_hunk_index(hunks, 2, "prev", wrap=True) == 20
    assert cf.step_hunk_index(hunks, 0, "prev", wrap=True) == 20
    assert cf.step_hunk_index(hunks, 0, "prev", wrap=False) is None


def test_r_cmpd_007_step_hunk_index_zero_hunks_bool_and_invalid_direction() -> None:
    """T-404 / F-9: empty hunks, bool current_row, and bad direction return None without IndexError."""
    from folio import compare_file as cf

    assert cf.step_hunk_index((), 0, "next", wrap=True) is None
    assert cf.step_hunk_index((), 0, "prev", wrap=True) is None
    assert cf.step_hunk_index((), 5, "next", wrap=False) is None

    hunks = (
        cf.FileDiffHunk(hunk_id=1, row_start=2, row_end=3, left_start=2, left_end=3, right_start=2, right_end=3),
    )
    assert cf.step_hunk_index(hunks, True, "next") is None
    assert cf.step_hunk_index(hunks, False, "next") is None
    assert cf.step_hunk_index(hunks, 0, "sideways") is None
    assert cf.step_hunk_index(hunks, 0, "") is None
    assert cf.step_hunk_index(hunks, 0, "NEXT") is None


# ---------------------------------------------------------------------------
# R-CMPD-008: Atomic single-hunk copy with digest guard, permissions, EOL
# ---------------------------------------------------------------------------


def test_r_cmpd_008_left_to_right_single_hunk_splice_preserves_rest(tmp_path: Path) -> None:
    """L->R apply_hunk_copy splices only hunk 1, keeps hunk 2 and source intact, leaves zero temp files."""
    from folio import compare_file as cf

    left_raw = b"hdr\nh1_left\nmid_a\nmid_b\nh2_left\ntail\n"
    right_raw = b"hdr\nh1_right\nmid_a\nmid_b\nh2_right\ntail\n"
    l_path = _write_bytes(tmp_path / "l" / "cfg.txt", left_raw)
    r_path = _write_bytes(tmp_path / "r" / "cfg.txt", right_raw)

    diff_res = cf.compare_text_files(l_path, r_path)
    assert diff_res.status == "ok" and len(diff_res.hunks) == 2

    copy_res = cf.apply_hunk_copy(diff_res, 1, "left_to_right")
    _assert_frozen_slotted_dataclass(copy_res)

    expected_right = b"hdr\nh1_left\nmid_a\nmid_b\nh2_right\ntail\n"
    assert copy_res.ok is True
    assert copy_res.direction == "left_to_right"
    assert copy_res.hunk_id == 1
    assert copy_res.preserved_eol == "LF"
    assert copy_res.bytes_written == len(expected_right)
    assert copy_res.error is None
    assert r_path.read_bytes() == expected_right
    assert l_path.read_bytes() == left_raw
    # Zero lingering temp files in destination directory
    assert [p.name for p in r_path.parent.iterdir()] == ["cfg.txt"]

    # Re-diff now has exactly 1 remaining hunk (hunk 2)
    re_diff = cf.compare_text_files(l_path, r_path)
    assert re_diff.status == "ok"
    assert len(re_diff.hunks) == 1


def test_r_cmpd_008_right_to_left_single_hunk_splice_preserves_rest(tmp_path: Path) -> None:
    """R->L apply_hunk_copy splices only hunk 2 into left, keeping hunk 1 and right intact."""
    from folio import compare_file as cf

    left_raw = b"hdr\nh1_left\nmid\nh2_left\ntail\n"
    right_raw = b"hdr\nh1_right\nmid\nh2_right\ntail\n"
    l_path = _write_bytes(tmp_path / "l" / "cfg.txt", left_raw)
    r_path = _write_bytes(tmp_path / "r" / "cfg.txt", right_raw)

    diff_res = cf.compare_text_files(l_path, r_path)
    assert len(diff_res.hunks) == 2

    copy_res = cf.apply_hunk_copy(diff_res, 2, "right_to_left")
    expected_left = b"hdr\nh1_left\nmid\nh2_right\ntail\n"
    assert copy_res.ok is True
    assert copy_res.direction == "right_to_left"
    assert copy_res.hunk_id == 2
    assert copy_res.bytes_written == len(expected_left)
    assert copy_res.error is None
    assert l_path.read_bytes() == expected_left
    assert r_path.read_bytes() == right_raw

    re_diff = cf.compare_text_files(l_path, r_path)
    assert re_diff.status == "ok"
    assert len(re_diff.hunks) == 1


def test_r_cmpd_008_bom_crlf_mixed_eol_mode_eof_seam_and_delete_all(tmp_path: Path) -> None:
    """T-407 / F-2: preserves UTF-8 BOM, CRLF, untouched mixed EOLs, 0o755 mode, EOF seam, and delete-all b''."""
    from folio import compare_file as cf

    # A) UTF-8 BOM + CRLF + POSIX 0o755 mode preserved
    l_bom = _write_bytes(tmp_path / "bom_l.sh", b"h1_new\nmid\nh2_new\n")
    r_bom = _write_bytes(tmp_path / "bom_r.sh", b"\xef\xbb\xbfh1_old\r\nmid\r\nh2_old\r\n")
    if os.name != "nt":
        os.chmod(r_bom, 0o755)
    diff_bom = cf.compare_text_files(l_bom, r_bom, cf.FileDiffOptions(ignore_eol=True))
    assert diff_bom.status == "ok" and len(diff_bom.hunks) == 2
    res_bom = cf.apply_hunk_copy(diff_bom, 1, "left_to_right")
    assert res_bom.ok is True
    assert res_bom.preserved_eol == "CRLF"
    assert r_bom.read_bytes() == b"\xef\xbb\xbfh1_new\r\nmid\r\nh2_old\r\n"
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(r_bom).st_mode) == 0o755

    # B) Untouched mixed EOL line remains verbatim LF while spliced line uses dominant CRLF
    l_mix = _write_bytes(tmp_path / "mix_l.txt", b"h1_new\nuntouched_lf\nuntouched_crlf\nh2_old\n")
    r_mix = _write_bytes(tmp_path / "mix_r.txt", b"h1_old\r\nuntouched_lf\nuntouched_crlf\r\nh2_old\r\n")
    diff_mix = cf.compare_text_files(l_mix, r_mix, cf.FileDiffOptions(ignore_eol=True))
    assert diff_mix.status == "ok" and len(diff_mix.hunks) == 1
    res_mix = cf.apply_hunk_copy(diff_mix, 1, "left_to_right")
    assert res_mix.ok is True
    assert res_mix.preserved_eol == "CRLF"
    assert r_mix.read_bytes() == b"h1_new\r\nuntouched_lf\nuntouched_crlf\r\nh2_old\r\n"

    # C) EOF unterminated-line seam: inserting after unterminated last line inserts dominant EOL first
    l_eof = _write_bytes(tmp_path / "eof_l.txt", b"line1\nline2\nline3\n")
    r_eof = _write_bytes(tmp_path / "eof_r.txt", b"line1\nline2")
    diff_eof = cf.compare_text_files(l_eof, r_eof, cf.FileDiffOptions(ignore_eol=True))
    assert diff_eof.status == "ok" and len(diff_eof.hunks) == 1
    res_eof = cf.apply_hunk_copy(diff_eof, 1, "left_to_right")
    assert res_eof.ok is True
    eof_after = r_eof.read_bytes()
    assert b"line2line3" not in eof_after
    assert b"line2\nline3" in eof_after
    assert eof_after.decode("utf-8").rstrip("\n").split("\n") == ["line1", "line2", "line3"]

    # D) Deleting all lines emits empty b""
    l_empty = _write_bytes(tmp_path / "del_l.txt", b"")
    r_full = _write_bytes(tmp_path / "del_r.txt", b"only1\nonly2\n")
    diff_del = cf.compare_text_files(l_empty, r_full)
    assert diff_del.status == "ok" and len(diff_del.hunks) == 1
    res_del = cf.apply_hunk_copy(diff_del, 1, "left_to_right")
    assert res_del.ok is True
    assert res_del.bytes_written == 0
    assert r_full.read_bytes() == b""


def test_r_cmpd_008_stale_edit_sha256_refusal_on_pure_insert_and_replace(tmp_path: Path) -> None:
    """T-407 / F-2: full-file SHA-256 guard refuses stale external edits even on pure-insertion hunks."""
    from folio import compare_file as cf

    # A) Pure-insertion hunk (right_start == right_end): kills naive slice-only check [] == []
    l_ins = _write_bytes(tmp_path / "ins_l.txt", b"line1\ninserted\nline2\n")
    r_ins = _write_bytes(tmp_path / "ins_r.txt", b"line1\nline2\n")
    diff_ins = cf.compare_text_files(l_ins, r_ins)
    assert diff_ins.status == "ok" and len(diff_ins.hunks) == 1
    assert diff_ins.hunks[0].right_start == diff_ins.hunks[0].right_end

    # External edit before apply_hunk_copy
    external_content = b"EXTERNAL_PREPEND\nline1\nline2\n"
    r_ins.write_bytes(external_content)

    res_ins = cf.apply_hunk_copy(diff_ins, 1, "left_to_right")
    assert res_ins.ok is False
    assert res_ins.bytes_written == 0
    _assert_no_terminal_controls(res_ins.error)
    assert r_ins.read_bytes() == external_content

    # B) Replace hunk with external edit on an unrelated line
    l_rep = _write_bytes(tmp_path / "rep_l.txt", b"a\nnew\nc\n")
    r_rep = _write_bytes(tmp_path / "rep_r.txt", b"a\nold\nc\n")
    diff_rep = cf.compare_text_files(l_rep, r_rep)
    stale_content = b"a\nold\nCHANGED_EXTERNALLY\n"
    r_rep.write_bytes(stale_content)

    res_rep = cf.apply_hunk_copy(diff_rep, 1, "left_to_right")
    assert res_rep.ok is False
    assert res_rep.bytes_written == 0
    _assert_no_terminal_controls(res_rep.error)
    assert r_rep.read_bytes() == stale_content


def test_r_cmpd_008_symlink_destination_refusal_leaves_target_untouched(tmp_path: Path) -> None:
    """T-407 / F-2: symlink destination (pre-existing or TOCTOU-swapped) is refused with target intact."""
    from folio import compare_file as cf

    secret = _write_bytes(tmp_path / "secret.txt", b"DO_NOT_OVERWRITE\n")
    left = _write_bytes(tmp_path / "left.txt", b"ATTACKER_DATA\n")

    # Case 1: Diff computed with follow_symlinks=True pointing right_path at symlink
    right_sym = tmp_path / "right_link.txt"
    _create_symlink(secret, right_sym)
    diff_sym = cf.compare_text_files(left, right_sym, cf.FileDiffOptions(follow_symlinks=True))
    assert diff_sym.status == "ok" and len(diff_sym.hunks) == 1

    res_sym = cf.apply_hunk_copy(diff_sym, 1, "left_to_right")
    assert res_sym.ok is False
    assert res_sym.bytes_written == 0
    _assert_no_terminal_controls(res_sym.error)
    assert right_sym.is_symlink()
    assert secret.read_bytes() == b"DO_NOT_OVERWRITE\n"

    # Case 2: TOCTOU swap — regular file replaced with symlink after compare_text_files
    right_reg = _write_bytes(tmp_path / "right_reg.txt", b"DO_NOT_OVERWRITE\n")
    diff_toctou = cf.compare_text_files(left, right_reg)
    assert diff_toctou.status == "ok" and len(diff_toctou.hunks) == 1
    right_reg.unlink()
    _create_symlink(secret, right_reg)

    res_toctou = cf.apply_hunk_copy(diff_toctou, 1, "left_to_right")
    assert res_toctou.ok is False
    assert res_toctou.bytes_written == 0
    _assert_no_terminal_controls(res_toctou.error)
    assert right_reg.is_symlink()
    assert secret.read_bytes() == b"DO_NOT_OVERWRITE\n"


def test_r_cmpd_008_invalid_hunk_bool_direction_non_ok_and_encode_error(tmp_path: Path) -> None:
    """T-407 / F-2: invalid/bool hunk_id, bad direction, non-ok diff, and latin-1 encode errors fail cleanly."""
    from folio import compare_file as cf

    l_raw = b"alpha\n"
    r_raw = b"beta\n"
    l_path = _write_bytes(tmp_path / "inv_l.txt", l_raw)
    r_path = _write_bytes(tmp_path / "inv_r.txt", r_raw)
    diff_ok = cf.compare_text_files(l_path, r_path)
    assert diff_ok.status == "ok" and len(diff_ok.hunks) == 1

    # Invalid hunk IDs (including bool True/False)
    for bad_id in (0, -1, 2, True, False):
        res = cf.apply_hunk_copy(diff_ok, bad_id, "left_to_right")
        assert res.ok is False
        assert res.bytes_written == 0
        _assert_no_terminal_controls(res.error)
        assert l_path.read_bytes() == l_raw
        assert r_path.read_bytes() == r_raw

    # Invalid directions
    for bad_dir in ("both", "", "LEFT_TO_RIGHT"):
        res = cf.apply_hunk_copy(diff_ok, 1, bad_dir)
        assert res.ok is False
        assert res.bytes_written == 0
        _assert_no_terminal_controls(res.error)

    # Non-ok diff (identical)
    r_same = _write_bytes(tmp_path / "same_r.txt", l_raw)
    diff_same = cf.compare_text_files(l_path, r_same)
    res_same = cf.apply_hunk_copy(diff_same, 1, "left_to_right")
    assert res_same.ok is False
    assert res_same.bytes_written == 0
    _assert_no_terminal_controls(res_same.error)

    # Unencodable UTF-8 source into latin-1 destination -> returns ok=False without raising UnicodeEncodeError
    l_uni = _write_bytes(tmp_path / "uni_l.txt", "alpha Ω 🚀\n".encode("utf-8"))
    r_lat_raw = b"caf\xe9\n"
    r_lat = _write_bytes(tmp_path / "lat_r.txt", r_lat_raw)
    diff_enc = cf.compare_text_files(l_uni, r_lat)
    assert diff_enc.status == "ok" and diff_enc.right_encoding == "latin-1"

    res_enc = cf.apply_hunk_copy(diff_enc, 1, "left_to_right")
    assert res_enc.ok is False
    assert res_enc.bytes_written == 0
    _assert_no_terminal_controls(res_enc.error)
    assert r_lat.read_bytes() == r_lat_raw


def test_r_cmpd_008_atomic_replace_failure_cleans_temp_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-2: atomic os.replace failure cleans up sibling temp file, sanitizes error, keeps destination intact."""
    from folio import compare_file as cf

    dst_dir = tmp_path / "dst"
    l_path = _write_bytes(tmp_path / "src" / "f.txt", b"new_line\n")
    r_path = _write_bytes(dst_dir / "f.txt", b"old_line\n")
    diff_res = cf.compare_text_files(l_path, r_path)
    assert diff_res.status == "ok"

    def _boom_replace(src: Any, dst: Any) -> None:
        raise OSError("\x1b[31mdisk full\x07\r\n   atomic failed")

    monkeypatch.setattr(os, "replace", _boom_replace)

    res = cf.apply_hunk_copy(diff_res, 1, "left_to_right")
    assert res.ok is False
    assert res.bytes_written == 0
    _assert_no_terminal_controls(res.error)
    assert r_path.read_bytes() == b"old_line\n"
    assert [p.name for p in dst_dir.iterdir()] == ["f.txt"]


# ---------------------------------------------------------------------------
# R-CMPD-009: Invalid diff option and hostile path rejection
# ---------------------------------------------------------------------------


def test_r_cmpd_009_hostile_empty_whitespace_and_nul_paths_rejected(tmp_path: Path) -> None:
    """Empty, whitespace-only, and NUL-containing paths return structured error with 0 bytes read."""
    from folio import compare_file as cf

    valid = _write_bytes(tmp_path / "valid.txt", b"ok\n")
    bad_paths = ("", "   ", "\t\n ", f"{tmp_path}/bad\x00file.txt")

    for bad in bad_paths:
        for lp, rp in ((bad, valid), (valid, bad)):
            res_t = cf.compare_text_files(lp, rp)
            assert res_t.status == "error"
            assert res_t.bytes_read == 0
            assert res_t.lines == ()
            assert res_t.hunks == ()
            _assert_no_terminal_controls(res_t.error)

            res_h = cf.compare_binary_window(lp, rp, offset=0, window_bytes=64)
            assert res_h.status == "error"
            assert res_h.bytes_read == 0
            assert res_h.rows == ()
            _assert_no_terminal_controls(res_h.error)

            assert cf.find_next_binary_diff_offset(lp, rp, start_offset=0, direction="next") is None


def test_r_cmpd_009_negative_and_bool_offsets_and_invalid_scan_args(tmp_path: Path) -> None:
    """T-405 / F-8: negative and bool offsets fail cleanly with 0 bytes read; bad scan args return None."""
    from folio import compare_file as cf

    f1 = _write_bytes(tmp_path / "a.bin", b"\x01" * 64)
    f2 = _write_bytes(tmp_path / "b.bin", b"\x02" * 64)

    for bad_offset in (-1, -16, True, False):
        res = cf.compare_binary_window(f1, f2, offset=bad_offset, window_bytes=64)
        assert res.status == "error"
        assert res.bytes_read == 0
        assert res.rows == ()
        _assert_no_terminal_controls(res.error)

        assert cf.find_next_binary_diff_offset(f1, f2, start_offset=bad_offset, direction="next") is None

    # Invalid direction and non-bool follow_symlinks on binary scan
    assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0, direction="up") is None
    assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0, direction="") is None
    assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0, direction="next", follow_symlinks=1) is None  # type: ignore[arg-type]


def test_r_cmpd_009_zero_negative_and_bool_window_chunk_and_text_caps(tmp_path: Path) -> None:
    """T-405 / F-8: zero, negative, and bool window/chunk/text/intraline caps and non-bool flags fail cleanly."""
    from folio import compare_file as cf

    f1 = _write_bytes(tmp_path / "a.txt", b"hello\n")
    f2 = _write_bytes(tmp_path / "b.txt", b"world\n")

    for bad_size in (0, -1, -64, True, False):
        res_h = cf.compare_binary_window(f1, f2, offset=0, window_bytes=bad_size)
        assert res_h.status == "error"
        assert res_h.bytes_read == 0
        assert res_h.rows == ()
        _assert_no_terminal_controls(res_h.error)

        assert cf.find_next_binary_diff_offset(f1, f2, start_offset=0, chunk_bytes=bad_size) is None

        res_t1 = cf.compare_text_files(f1, f2, cf.FileDiffOptions(max_text_bytes=bad_size))
        assert res_t1.status == "error"
        assert res_t1.bytes_read == 0
        assert res_t1.lines == ()
        _assert_no_terminal_controls(res_t1.error)

        res_t2 = cf.compare_text_files(f1, f2, cf.FileDiffOptions(max_intraline_chars=bad_size))
        assert res_t2.status == "error"
        assert res_t2.bytes_read == 0
        assert res_t2.lines == ()
        _assert_no_terminal_controls(res_t2.error)

    # Non-bool flags rejected cleanly
    res_h_flag = cf.compare_binary_window(f1, f2, offset=0, window_bytes=64, follow_symlinks=1)  # type: ignore[arg-type]
    assert res_h_flag.status == "error" and res_h_flag.bytes_read == 0

    for kwargs in (
        {"ignore_whitespace": 1},
        {"ignore_case": 1},
        {"ignore_eol": 1},
        {"follow_symlinks": 1},
    ):
        res_tf = cf.compare_text_files(f1, f2, cf.FileDiffOptions(**kwargs))  # type: ignore[arg-type]
        assert res_tf.status == "error"
        assert res_tf.bytes_read == 0
        _assert_no_terminal_controls(res_tf.error)


def test_r_cmpd_009_oversized_window_chunk_text_and_intraline_caps(tmp_path: Path) -> None:
    """Bounds exceeding hard ceilings return structured error with 0 bytes read (or None for scan)."""
    from folio import compare_file as cf

    f1 = _write_bytes(tmp_path / "a.txt", b"alpha\n")
    f2 = _write_bytes(tmp_path / "b.txt", b"beta\n")

    res_h = cf.compare_binary_window(f1, f2, offset=0, window_bytes=cf.MAX_HEX_WINDOW_BYTES + 1)
    assert res_h.status == "error"
    assert res_h.bytes_read == 0
    assert res_h.rows == ()
    _assert_no_terminal_controls(res_h.error)

    assert (
        cf.find_next_binary_diff_offset(f1, f2, start_offset=0, chunk_bytes=cf.MAX_HEX_WINDOW_BYTES + 1)
        is None
    )

    res_t1 = cf.compare_text_files(f1, f2, cf.FileDiffOptions(max_text_bytes=cf.MAX_TEXT_BYTES_CAP + 1))
    assert res_t1.status == "error"
    assert res_t1.bytes_read == 0
    _assert_no_terminal_controls(res_t1.error)

    res_t2 = cf.compare_text_files(
        f1, f2, cf.FileDiffOptions(max_intraline_chars=cf.MAX_INTRALINE_CHARS_CAP + 1)
    )
    assert res_t2.status == "error"
    assert res_t2.bytes_read == 0
    _assert_no_terminal_controls(res_t2.error)


def test_r_cmpd_009_negative_bool_and_oversized_context_lines_rejected(tmp_path: Path) -> None:
    """Negative, bool, and >MAX_UNIFIED_CONTEXT context_lines fail cleanly; 0 and MAX_UNIFIED_CONTEXT succeed."""
    from folio import compare_file as cf

    f1 = _write_bytes(tmp_path / "a.txt", b"alpha\n")
    f2 = _write_bytes(tmp_path / "b.txt", b"beta\n")

    for bad_ctx in (-1, -10, cf.MAX_UNIFIED_CONTEXT + 1, True, False):
        res = cf.compare_text_files(f1, f2, cf.FileDiffOptions(context_lines=bad_ctx))
        assert res.status == "error"
        assert res.bytes_read == 0
        assert res.lines == ()
        assert res.hunks == ()
        _assert_no_terminal_controls(res.error)

    # Valid boundary values succeed
    res_zero = cf.compare_text_files(f1, f2, cf.FileDiffOptions(context_lines=0))
    assert res_zero.status == "ok" and res_zero.context_lines == 0

    res_max = cf.compare_text_files(f1, f2, cf.FileDiffOptions(context_lines=cf.MAX_UNIFIED_CONTEXT))
    assert res_max.status == "ok" and res_max.context_lines == cf.MAX_UNIFIED_CONTEXT
