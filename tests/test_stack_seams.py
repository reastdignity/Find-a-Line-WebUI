"""tools/stack_seams.py (gate B-2a): the squares a stack's lower member fills and one seam's numbers, on made-up
members (tests/test_stack.py's local blocks: no request)."""

import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import sources as src  # noqa: E402
import stack_seams  # noqa: E402
from grid import make_grid  # noqa: E402
from sources.layers import stack as st  # noqa: E402
from test_opr import X0, Y0, ZONE  # noqa: E402
from test_stack import GRID, UPPER, LocalBlocks, _complete, _holes  # noqa: E402


def _made(tmp_path):
    upper = LocalBlocks(_holes(), name="seam-up")
    lower = LocalBlocks(_complete(), name="seam-low", offset=0.0)
    stack = st.Stack(upper, lower)
    grid = make_grid(GRID, 1.0, ZONE)
    cache_dir = str(tmp_path / "cache")
    src.download_layers([(stack, "terrain")], grid, cache_dir)
    return stack, grid, cache_dir


def test_the_squares_by_kind(tmp_path):
    """Each square the first member leaves: its kind, beside first-member data, the pixels it wrote, its MB."""
    stack, grid, cache_dir = _made(tmp_path)
    rows = stack_seams.squares(stack, grid, cache_dir, slopes=False)
    found = {(r["i"], r["j"]): (r["kind"], r["beside_first"], r["wrote_px"]) for r in rows}
    assert found == {(501, 4400): ("partly empty block", True, 10_000),
                     (500, 4401): ("missing block", True, 1_000_000),
                     (501, 4401): ("no first-member block", True, 1_000_000)}
    assert all(r["mb"] > 0 and r["slope"] is None for r in rows)


def test_one_seam(tmp_path):
    """At the partly empty block: the lower member minus the first (the made-up first is 100 m higher), the seam
    along its empty strip and the step across it, steep pixels and a run's anchors within 3 pixels, a picture."""
    stack, grid, cache_dir = _made(tmp_path)
    lines = tmp_path / "lines.csv"
    with open(lines, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["anchor1_easting", "anchor1_northing", "anchor2_easting", "anchor2_northing"])
        w.writerow([X0 + 1500.5, Y0 + 989.5, X0 + 1500.5, Y0 + 500.5])  # one anchor at the seam, one far
        w.writerow([X0 + 1500.5, Y0 + 300.5, X0 + 1600.5, Y0 + 300.5])
    out = stack_seams.seam(stack, ZONE, 501, 4400, cache_dir, margin=50, lines=str(lines),
                           png=str(tmp_path / "seam.png"))
    assert abs(out["diff_median"] + UPPER) < 0.02 and abs(out["diff_p5"] + UPPER) < 0.02  # the tiles' 5 mm
    assert out["filled_px"] > 0 and out["seam_px"] > 0 and abs(out["step_median"] - UPPER) < 2
    assert out["inner_step_median"] < 2 and out["anchors_within_3"] == {"anchors": 1, "lines": 1}
    assert os.path.getsize(tmp_path / "seam.png") > 10_000
    assert np.isfinite(out["step_p95"])


def _snapshot(cache_dir):
    """Every file of the data folder with its size and mtime, and each index's tables."""
    import sqlite3
    from urllib.request import pathname2url
    files, tables = {}, {}
    for folder, _, names in os.walk(cache_dir):
        for name in names:
            path = os.path.join(folder, name)
            files[path] = (os.path.getsize(path), os.stat(path).st_mtime_ns)
    for path in files:
        if path.endswith("index.sqlite"):
            db = sqlite3.connect(f"file:{pathname2url(path)}?mode=ro&immutable=1", uri=True)
            tables[path] = sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master"))
            db.close()
    return files, tables


def test_it_asks_no_index_and_writes_nothing(tmp_path, monkeypatch):
    """The code review's C5: squares and seam ask no index and write nothing into the data folder (its files' sizes and
    times and every index's tables unchanged); a square under a first-member answer that is not cached is left out
    and named; --fetch-slope downloads into --out only, and needs it."""
    import pytest
    stack, grid, cache_dir = _made(tmp_path)
    upper = stack.members[0]
    upper.index._listed.clear()
    before = _snapshot(cache_dir)
    calls = upper.listing.calls
    rows = stack_seams.squares(stack, grid, cache_dir, slopes=False)
    stack_seams.seam(stack, ZONE, 501, 4400, cache_dir, margin=50)
    assert upper.listing.calls == calls and _snapshot(cache_dir) == before
    assert len(rows) == 3 and all(r["kind"] != "answer not cached" for r in rows)
    answers = os.path.join(cache_dir, "usa", "sheet-index", "seam-up")
    for name in os.listdir(answers):  # the first member's answer not cached
        os.remove(os.path.join(answers, name))
    before = _snapshot(cache_dir)
    rows = stack_seams.squares(stack, grid, cache_dir, slopes=False)
    assert upper.listing.calls == calls and _snapshot(cache_dir) == before
    assert sorted((r["i"], r["j"]) for r in rows) == [(500, 4401), (501, 4400), (501, 4401)]  # the lower blocks cached
    assert all(r["kind"] == "answer not cached" for r in rows)
    fetched = []
    monkeypatch.setattr(src.SOURCES["usgs10m"].nmt, "download", lambda g, cache, update, label: fetched.append(cache))
    out = str(tmp_path / "slopes")
    stack_seams._mean_slope(cache_dir, ZONE, (X0, Y0, X0 + 1000, Y0 + 1000), out)
    assert fetched == [out] and _snapshot(cache_dir) == before
    with pytest.raises(SystemExit):
        stack_seams.main(["squares", "--lat", "40", "--lon", "-105", "--fetch-slope", "--data-dir", str(tmp_path)])
