"""Unit tests for folio.models: tree flattening, filtering, sorting, rollups, marked queue."""
from __future__ import annotations

from folio.models import (
    Entry,
    MarkedQueue,
    classify_suffix,
    flatten_tree,
    fmt_bytes,
    fmt_count,
    format_profile,
    recompute_folder_rollups,
)


def _sample_tree() -> Entry:
    a2l = Entry(uid="a2l", name="torque_map.a2l", kind="file", path="/proj/cal/torque_map.a2l", files=1, size=5000, modified=200.0)
    csv = Entry(uid="csv", name="baseline.csv", kind="file", path="/proj/cal/baseline.csv", files=1, size=1000, modified=100.0)
    cal = Entry(
        uid="cal", name="calibration", kind="folder", path="/proj/cal",
        files=2, size=6000, direct_files=2, direct_bytes=6000, modified=200.0,
        direct_buckets={"A2L / Source": 1, "CSV / Data": 1},
        bucket_totals={"A2L / Source": 1, "CSV / Data": 1},
        children=[a2l, csv],
    )
    binf = Entry(uid="bin", name="firmware.s19", kind="file", path="/proj/fw/firmware.s19", files=1, size=32000, modified=300.0)
    fw = Entry(
        uid="fw", name="firmware", kind="folder", path="/proj/fw",
        files=1, size=32000, direct_files=1, direct_bytes=32000, modified=300.0,
        direct_buckets={"BIN / HEX / S19": 1},
        bucket_totals={"BIN / HEX / S19": 1},
        children=[binf],
    )
    return Entry(
        uid="root", name="proj", kind="folder", path="/proj",
        files=3, size=38000, children=[fw, cal],
    )


def test_classify_suffix_distinguishes_domain_categories():
    assert classify_suffix("boot.s19", is_dir=False) == ("S19", "BIN / HEX / S19")
    assert classify_suffix("map.a2l", is_dir=False) == ("A2L", "A2L / Source")
    assert classify_suffix("spec.pdf", is_dir=False) == ("PDF", "Office / PDF")
    assert classify_suffix("dyno.csv", is_dir=False) == ("CSV", "CSV / Data")
    assert classify_suffix("notes", is_dir=False) == ("File", "Other")
    assert classify_suffix("sub", is_dir=True) == ("Folder", "Folder")
    assert classify_suffix("shortcut", is_dir=True, is_link=True) == ("Link · not followed", "Other")


def test_flatten_tree_respects_expanded_and_sort_modes():
    root = _sample_tree()
    collapsed = flatten_tree(root, expanded={"root"}, sort_mode="name_asc")
    assert [e.name for e, _, _ in collapsed] == ["proj", "calibration", "firmware"]

    by_size = flatten_tree(root, expanded={"root", "cal", "fw"}, sort_mode="size_desc")
    assert [e.name for e, _, _ in by_size] == [
        "proj", "firmware", "firmware.s19", "calibration", "torque_map.a2l", "baseline.csv",
    ]

    by_name_desc = flatten_tree(root, expanded={"root"}, sort_mode="name_desc")
    assert [e.name for e, _, _ in by_name_desc] == ["proj", "firmware", "calibration"]


def test_flatten_tree_instant_filter_auto_expands_matching_branches():
    root = _sample_tree()
    # Collapsed at root only, yet filter 'torque' must surface nested torque_map.a2l
    filtered = flatten_tree(root, expanded=set(), sort_mode="name_asc", filter_query="TORQUE")
    assert [e.name for e, _, _ in filtered] == ["proj", "calibration", "torque_map.a2l"]

    # Non-matching query returns empty list (never fabricates rows)
    assert flatten_tree(root, expanded={"root"}, filter_query="nonexistent_xyz") == []


def test_recompute_folder_rollups_and_format_profile():
    root = _sample_tree()
    for node in (root.children[0], root.children[1], root):
        node.scan_generation = 1
        node.state = "fresh"
        recompute_folder_rollups(node, current_generation=1)
    assert root.files == 3
    assert root.size == 38000
    assert root.state == "fresh"
    prof = dict(format_profile(root))
    assert prof == {"A2L / Source": 1, "BIN / HEX / S19": 1, "CSV / Data": 1}

    # Partial child propagates partial state upward
    root.children[0].state = "partial"
    recompute_folder_rollups(root, current_generation=1)
    assert root.state == "partial"


def test_marked_queue_tracks_items_across_multiple_roots_deterministically():
    q = MarkedQueue()
    e1 = Entry(uid="1", name="b.txt", kind="file", path="/root_b/b.txt", size=200)
    e2 = Entry(uid="2", name="a.txt", kind="file", path="/root_a/a.txt", size=100)

    assert q.toggle(e1, "/root_b") is True
    assert q.toggle(e2, "/root_a") is True
    assert q.count == 2
    assert q.total_bytes() == 300
    assert q.sorted_paths() == ["/root_a/a.txt", "/root_b/b.txt"]
    assert q.contains("/root_a/a.txt") is True

    # Toggle off removes cleanly
    assert q.toggle(e2, "/root_a") is False
    assert q.count == 1
    assert q.clear() == 1
    assert q.count == 0


def test_formatters_reflect_fresh_partial_and_stale_states():
    assert fmt_bytes(1024 * 1024, "fresh") == "1.0 MB"
    assert fmt_bytes(1024 * 1024, "partial") == "1.0 MB+"
    assert fmt_bytes(1024 * 1024, "stale") == "~1.0 MB"
    assert fmt_bytes(None) == "—"
    assert fmt_count(1200, "partial") == "1,200+"
