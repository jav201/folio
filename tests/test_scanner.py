"""Unit tests for folio.scanner: real metadata scan, symlink safety, cancellation, rollups."""
from __future__ import annotations

import os
from pathlib import Path

from folio.models import Entry, norm_key
from folio.scanner import (
    DirectoryMetadata,
    MetadataScanner,
    ScanFinished,
    ScanUpdate,
    apply_directory_update,
    finalize_scan_tree,
    native_path,
)


def test_native_path_adds_windows_extended_prefix():
    assert native_path("/tmp/demo", is_windows=False) == "/tmp/demo"
    win_local = native_path(r"C:\Projects\demo", is_windows=True)
    assert win_local.startswith("\\\\?\\")
    assert native_path(r"\\?\C:\Projects\demo", is_windows=True) == r"\\?\C:\Projects\demo"


def test_scanner_enumerates_tree_buckets_and_never_follows_symlinks(tmp_path: Path):
    proj = tmp_path / "proj"
    sub = proj / "sub"
    outside = tmp_path / "outside_secret"
    sub.mkdir(parents=True)
    outside.mkdir()
    (proj / "cal.a2l").write_bytes(b"x" * 120)
    (sub / "fw.s19").write_bytes(b"y" * 300)
    (outside / "do_not_scan.txt").write_bytes(b"z" * 999)

    link = proj / "escape_link"
    link.symlink_to(outside, target_is_directory=True)

    updates: list[ScanUpdate] = []
    scanner = MetadataScanner(proj, generation=1, on_update=updates.append)
    scanner.scan()

    dir_events = [u.event for u in updates if isinstance(u.event, DirectoryMetadata)]
    fin_events = [u.event for u in updates if isinstance(u.event, ScanFinished)]
    assert len(fin_events) == 1
    assert fin_events[0].cancelled is False
    # Only proj and proj/sub scanned — outside_secret was NOT followed
    scanned_paths = {os.path.abspath(e.path) for e in dir_events}
    assert scanned_paths == {str(proj.resolve()), str(sub.resolve())}

    root = Entry(uid=norm_key(str(proj)), name="proj", kind="folder", path=str(proj), state="partial")
    nodes = {root.uid: root}
    parents: dict[str, str | None] = {root.uid: None}
    for ev in dir_events:
        apply_directory_update(root, nodes, parents, ev, generation=1, scanned_label="12:00:00")
    finalize_scan_tree(nodes, generation=1)

    # 1 file in proj + 1 symlink entry (counted as non-dir leaf) + 1 file in sub
    assert root.state == "fresh"
    assert root.files == 3
    assert root.bucket_totals["A2L / Source"] == 1
    assert root.bucket_totals["BIN / HEX / S19"] == 1
    assert root.bucket_totals["Other"] == 1  # the unfollowed symlink


def test_scanner_cancellation_stops_cleanly(tmp_path: Path):
    proj = tmp_path / "cancel_proj"
    for i in range(5):
        (proj / f"d{i}").mkdir(parents=True)
        (proj / f"d{i}" / "f.txt").write_text("hi", encoding="utf-8")

    updates: list[ScanUpdate] = []
    scanner = MetadataScanner(proj, generation=2, on_update=updates.append)

    def on_update(u: ScanUpdate) -> None:
        updates.append(u)
        if isinstance(u.event, DirectoryMetadata):
            scanner.cancel()

    scanner.on_update = on_update
    scanner.scan()

    fin = [u.event for u in updates if isinstance(u.event, ScanFinished)]
    assert len(fin) == 1
    assert fin[0].cancelled is True
    assert fin[0].scanned_directories < 6
