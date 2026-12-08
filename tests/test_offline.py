"""Searches on local files only, no network (any request goes to a closed port).

- A synthetic canyon: two plateaus 40 m above a 50 m wide floor, with a block of
  "trees" taller than the plateaus in its northern third.
- A 600 x 600 m clip of Żabi Koń (tests/data, see make_fixture.py) with known results.
"""

import collections
import dataclasses
import glob
import json
import os
import re
import subprocess
import sys

import numpy as np
import pytest
import rasterio as rio
from rasterio.transform import from_origin

import clip_runs

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "tests", "data")
OFFLINE_ENV = {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
               "FINDALINE_PROGRESS": "text"}


def run_search(tmp_path, *args) -> tuple:
    """Run findaline.py offline; return (output, rows of the run's CSV export: its lines.csv before store wave 4)."""
    env = {**os.environ, **OFFLINE_ENV}
    result = subprocess.run(
        [sys.executable, "findaline.py", *args, "--water", "off", "--fill-gaps", "off", "--no-plot", "--yes",
         "--data-dir", str(tmp_path)],
        cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    runs = glob.glob(str(tmp_path / "runs" / "*" / "run.json"))
    assert len(runs) == 1, runs
    return result.stdout, clip_runs.export_rows(os.path.dirname(runs[0]))


def _store_lines(folder) -> list:
    """The lines of a run's store as data.js held them before store wave 4: each a dict of its anchors (lat1, lon1,
    lat2, lon2: the store's int32 of 1e-7 degree, the doubles of data.js's 7-decimal text), its A-frame heights (the
    2-decimal values data.js printed) when the run has them, and its profile as data.js's JSON (None without)."""
    import helpers
    import linestore
    lines, _ = linestore.read(str(folder))
    encoder = json.JSONEncoder(separators=(",", ":"))
    c = lines.columns
    found = []
    for k in range(len(c["length"])):
        profile = lines.profiles.get(k)
        found.append({"anchors": (*c["anchor1"][k].tolist(), *c["anchor2"][k].tolist()),
                      "ends": tuple(c[name][k].item() for name in ("lift_needed", "lift_no_zone") if name in c),
                      "profile": None if profile is None else json.loads(encoder.encode(helpers.profile_dict(profile)))})
    return found


def _head(folder) -> dict:
    """The head of a run's store (data.js's head before store wave 4, with the result view's keys)."""
    import linestore
    return linestore.read(str(folder), profiles=False)[1]


def write_raster(path, band, left, top):
    with rio.open(path, "w", driver="GTiff", width=band.shape[1], height=band.shape[0], count=1,
                  dtype="float32", crs="EPSG:2180", transform=from_origin(left, top, 1, 1)) as dst:
        dst.write(band.astype(np.float32), 1)


def test_synthetic_canyon(tmp_path):
    left, top, size = 500000, 300000, 300
    terrain = np.full((size, size), 240.0)
    terrain[:, 120:170] = 200.0                 # canyon floor, columns 120-169
    surface = terrain.copy()
    surface[:100, 120:170] = 245.0              # trees above the plateaus in the north
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)

    output, rows = run_search(tmp_path, "--elevation-file", str(tmp_path / "nmt.tif"),
                              "--surface-file", str(tmp_path / "nmpt.tif"),
                              "--northing", str(top - size / 2), "--easting", str(left + size / 2),
                              "--radius", "140", "--resolution", "1", "--min-length", "20", "--max-length", "200")
    assert rows, output
    for row in rows:
        east = sorted([float(row["anchor1_easting"]), float(row["anchor2_easting"])])
        assert east[0] - left < 120 and east[1] - left >= 170, row   # one anchor on each rim
        assert float(row["length_m"]) >= 50, row
        assert float(row["clearance_m"]) >= 25, row                   # 40 m deep, minus fall zone and sag
    shortest = min(float(r["length_m"]) for r in rows)
    assert shortest == pytest.approx(51, abs=0.5)                     # pixel centres 119.5 and 170.5
    north = [r for r in rows if max(float(r["anchor1_northing"]), float(r["anchor2_northing"])) > top - 90]
    south = [r for r in rows if max(float(r["anchor1_northing"]), float(r["anchor2_northing"])) < top - 110]
    assert north and all(r["over_trees_buildings"] == "True" for r in north)
    assert south and all(r["over_trees_buildings"] == "False" for r in south)


def test_rock_rims_are_no_obstacles(tmp_path):
    """The canyon with its walls inside pixels 120 and 169, its surface model made as the services
    make theirs (the highest point of each pixel): the rim stands in the first pixel of every line,
    which no longer marks a line (obstacles.py), while the trees on the floor of the northern rows
    still do. run.json records the rule; a profile computed again uses its run's rule, for a run
    from before it the surface model as it is."""
    import search
    left, top, size = 500000, 300000, 300
    ground = lambda x: np.where((x >= 120.35) & (x < 169.65), 200.0, 240.0)  # noqa: E731
    terrain = np.tile(ground(np.arange(size) + 0.5), (size, 1))
    surface = np.tile(ground((np.arange(size * 10) + 0.5) / 10).reshape(size, 10).max(axis=1), (size, 1))
    assert surface[0, 120] - terrain[0, 120] == 40 and surface[0, 169] - terrain[0, 169] == 40
    surface[:100, 125:165] = 245.0  # trees on the floor in the north, away from the walls
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)

    output, rows = run_search(tmp_path, "--elevation-file", str(tmp_path / "nmt.tif"),
                              "--surface-file", str(tmp_path / "nmpt.tif"),
                              "--northing", str(top - size / 2), "--easting", str(left + size / 2),
                              "--radius", "140", "--resolution", "1", "--min-length", "20", "--max-length", "200")
    # Both anchors in the north: the line crosses the trees (a steep line from row 89 may pass below them)
    north = [r for r in rows if min(float(r["anchor1_northing"]), float(r["anchor2_northing"])) > top - 60]
    south = [r for r in rows if max(float(r["anchor1_northing"]), float(r["anchor2_northing"])) < top - 110]
    assert north and all(r["over_trees_buildings"] == "True" for r in north)
    assert south and all(r["over_trees_buildings"] == "False" for r in south)

    meta = json.load(open(glob.glob(str(tmp_path / "runs" / "*" / "run.json"))[0], encoding="utf-8"))
    assert meta["params"]["obstacles"] == {"radius": 2, "min_height": 1.0}
    line = next(r for r in south if r["anchor1_northing"] == r["anchor2_northing"])  # its first pixel 1 m out
    anchors = [(float(line[f"anchor{k}_lat"]), float(line[f"anchor{k}_lon"])) for k in (1, 2)]
    for rule, expected in ((meta["params"]["obstacles"], float(line["clearance_nmpt_m"])), (None, -6.15)):
        meta["params"]["obstacles"] = rule
        paths = search.Paths(str(tmp_path), str(tmp_path / f"profile-work-{rule is None}"))
        os.makedirs(paths.work, exist_ok=True)
        profile = search.profile_of_line(meta, paths, *anchors)
        assert profile["min_nmpt"][1] == pytest.approx(expected, abs=0.01), rule


# Known results of the Żabi Koń clip (update together with a deliberate change)
ZABI_KON = {"anchors": 11609, "open": 620, "checked": 11313, "lines": 1301, "spots": 43}


def test_zabi_kon_clip(tmp_path):
    output, rows = run_search(tmp_path, "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
                              "--surface-file", os.path.join(DATA, "zabi_kon_nmpt.tif"),
                              "--northing", "254608", "--easting", "553966", "--radius", "290")
    found = {
        "anchors": int(re.search(r"Found (\d+) potential anchors", output).group(1)),
        "open": int(re.search(r"Anchors with an open direction: (\d+)", output).group(1)),
        "checked": int(re.search(r"Checked pixel by pixel: (\d+)", output).group(1)),
        "lines": len(rows),
        "spots": sum(r["representative"] == "True" for r in rows),
    }
    assert found == ZABI_KON, output
    assert "[Download]" not in output  # nothing fetched (and requests would fail anyway)
    # Local files: no credits of ours, ATTRIBUTION.txt says to credit the files' own sources
    folder = os.path.dirname(glob.glob(str(tmp_path / "runs" / "*" / "run.json"))[0])
    read = lambda name: (tmp_path / "runs" / os.path.basename(folder) / name).read_text(encoding="utf-8")  # noqa: E731
    assert json.loads(read("run.json"))["attribution"] == []
    assert "zabi_kon_nmt.tif" in read("ATTRIBUTION.txt") and "as their own licences require" in read("ATTRIBUTION.txt")
    assert _head(folder)["attribution"] == []


def _lines(rows):
    return {tuple(sorted([(r["anchor1_easting"], r["anchor1_northing"]), (r["anchor2_easting"], r["anchor2_northing"])]))
            for r in rows}


def test_height_limits_filter_the_lines(tmp_path):
    """--min-height/--min-mean-height/--min-high-share keep exactly the lines of the search
    without them that reach the limits, with the same values (groups may differ)."""
    common = ["--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"), "--northing", "254608",
              "--easting", "553966", "--radius", "290", "--high-above", "15"]
    _, everything = run_search(tmp_path / "all", *common)
    output, high = run_search(tmp_path / "high", *common, "--min-height", "30.3", "--min-mean-height", "20.3",
                              "--min-high-share", "60.3")
    line_values = lambda r: {k: v for k, v in r.items() if k not in ("group", "representative", "group_size")}
    expected = [line_values(r) for r in everything if float(r["height_max_m"]) >= 30.3
                and float(r["height_mean_m"]) >= 20.3 and float(r["high_pct"]) >= 60.3]
    assert 0 < len(expected) < len(everything) / 2
    key = lambda r: (r["anchor1_easting"], r["anchor1_northing"], r["anchor2_easting"], r["anchor2_northing"])
    assert sorted(map(line_values, high), key=key) == sorted(expected, key=key)
    left_out = int(re.search(r"Left out by the line limits \(.*\): (\d+)", output).group(1))
    assert left_out == len(everything) - len(high)
    # The wall angle: pairs are dropped before their pixels are checked, with the same result
    # (lines.csv rounds angles to 0.1°: lines within 0.05° of the limit may go either way)
    _, straight = run_search(tmp_path / "straight", *common, "--max-wall-angle", "40")
    angle = lambda r: max(float(r["anchor1_wall_angle"]), float(r["anchor2_wall_angle"]))
    clear = lambda rows: sorted((line_values(r) for r in rows if abs(angle(r) - 40) > 0.05), key=key)
    expected = [r for r in everything if angle(r) <= 40]
    assert 0 < len(expected) < len(everything)
    assert clear(straight) == clear(expected) and all(angle(r) <= 40.05 for r in straight)
    # Prominence and drop: anchors are left out before the pairs (one prominent anchor is enough
    # for --min-prominence, both must reach --min-prominence-both and --min-drop)
    _, standing = run_search(tmp_path / "standing", *common, "--min-prominence", "3.03", "--min-drop", "35.03")
    value = lambda r, k: float(r[k]) if r[k] else float("nan")
    expected = [line_values(r) for r in everything
                if max(value(r, "anchor1_prominence_m"), value(r, "anchor2_prominence_m")) >= 3.03
                and min(value(r, "anchor1_drop_m"), value(r, "anchor2_drop_m")) >= 35.03]
    assert 0 < len(expected) < len(everything) / 2
    assert sorted(map(line_values, standing), key=key) == sorted(expected, key=key)
    _, both = run_search(tmp_path / "both", *common, "--min-prominence-both", "0.53")
    expected = [line_values(r) for r in everything
                if min(value(r, "anchor1_prominence_m"), value(r, "anchor2_prominence_m")) >= 0.53]
    assert 0 < len(expected) < len(everything)
    assert sorted(map(line_values, both), key=key) == sorted(expected, key=key)


def _search_here(tmp_path, monkeypatch, **values) -> tuple:
    """A search in this process (offline, the lines not saved): (plan.funnel, the lines'
    LineTable with its unrounded columns, the printed texts)."""
    for key, v in OFFLINE_ENV.items():
        monkeypatch.setenv(key, v)
    import search
    from params import SearchParams
    texts = []
    params = SearchParams(water="off", fill_gaps="off", **values)
    plan = search.plan_search(params, search.Paths(str(tmp_path), str(tmp_path / "work")),
                              lambda kind, text: texts.append(text))
    lines, _ = search.search_lines(plan)
    return plan.funnel, lines.results, texts


def _sorted_columns(table) -> dict:
    """The value columns of a LineTable (and the anchors' coordinates), the lines in the order of
    their anchors' coordinates."""
    from helpers import LINE_VALUES
    c = table.columns
    order = np.lexsort((c["a2_xy"][:, 1], c["a2_xy"][:, 0], c["a1_xy"][:, 1], c["a1_xy"][:, 0]))
    return {name: c[name][order] for name in (*LINE_VALUES, "a1_xy", "a2_xy")}


def test_elevation_band_filters_the_lines(tmp_path, monkeypatch):
    """--min-elevation/--max-elevation keep exactly the lines of the search without them whose
    anchors both lie in the band (compared in float32, the grid's type), with the same values;
    the band leaves the anchors out before the pairs (the funnel's "anchors_kept")."""
    import search
    common = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 290, "high_above": 15}
    funnel, everything, _ = _search_here(tmp_path / "all", monkeypatch, **common)
    same = lambda a, b: a.keys() == b.keys() and all(  # noqa: E731
        np.array_equal(a[k], b[k], equal_nan=True) for k in a)
    for lo, hi in ((330.333, None), (None, 340.333), (325.333, 345.333)):
        band, table, texts = _search_here(tmp_path / f"{lo}-{hi}", monkeypatch, **common,
                                          min_elevation=lo, max_elevation=hi)
        c = everything.columns
        inside = np.ones(len(everything), dtype=bool)
        for z in (c["elev_a1"], c["elev_a2"]):
            if lo is not None:
                inside &= z >= float(np.float32(lo))
            if hi is not None:
                inside &= z <= float(np.float32(hi))
        assert 0 < inside.sum() < len(everything)
        assert same(_sorted_columns(table), _sorted_columns(everything.take(np.flatnonzero(inside))))
        assert band["anchors"] == funnel["anchors"] == ZABI_KON["anchors"]
        assert band["anchors_kept"] < funnel["anchors_kept"]
        # no prominence or drop limits here: the anchors within the band are those kept
        assert f"Anchors within the elevation limits: {band['anchors_kept']}" in texts
        assert any(t.startswith("Anchor elevation: ") for t in texts)
    # A band holding every anchor changes nothing, not even the order of the lines
    wide, table, texts = _search_here(tmp_path / "wide", monkeypatch, **common, min_elevation=100,
                                      max_elevation=1000)
    assert wide == funnel and same(table.columns, everything.columns)
    assert not any(t.startswith("Anchors within") for t in texts)
    # No anchor in the band: its own error, not "not enough steep terrain"
    with pytest.raises(search.SearchError) as error:
        _search_here(tmp_path / "none", monkeypatch, **common, min_elevation=1000)
    assert error.value.code == "no_anchors_in_elevation_range"


def test_elevation_band_in_tiles(tmp_path):
    """An area with an elevation band gives the same lines in tiles as in one grid."""
    square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                  [19.7522, 50.1580], [19.7522, 50.1546]]]}
    path = tmp_path / "square.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    common = ["--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"), "--area", str(path),
              "--max-length", "150", "--min-elevation", "325.333", "--max-elevation", "345.333"]
    one_out, one = run_search(tmp_path / "one", *common)
    tiled_out, tiled = run_search(tmp_path / "tiled", *common, "--tile-size", "150")
    assert "one grid" in one_out and "tiles)" in tiled_out
    assert "Anchor elevation: 325.333–345.333 m a.s.l." in one_out and "Anchors within the elevation limits" in one_out
    assert one and one == tiled  # every column, the order of the anchors too
    assert len(glob.glob(str(tmp_path / "tiled" / "runs" / "*" / "tiles" / "*.pkl.gz"))) > 1
    assert all(325.33 <= float(r[f"anchor{k}_elev_m"]) <= 345.34 for r in one for k in (1, 2))


def test_area_in_tiles(tmp_path):
    """An area computed in tiles gives exactly the lines of one grid."""
    square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                  [19.7522, 50.1580], [19.7522, 50.1546]]]}
    path = tmp_path / "square.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    common = ["--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"), "--area", str(path),
              "--max-length", "150"]
    one_out, one = run_search(tmp_path / "one", *common)
    tiled_out, tiled = run_search(tmp_path / "tiled", *common, "--tile-size", "150")
    assert "one grid" in one_out and "tiles)" in tiled_out
    assert one and _lines(one) == _lines(tiled)
    assert one == tiled  # every column, the order of the anchors too (their pixels depend on it)
    tile_files = glob.glob(str(tmp_path / "tiled" / "runs" / "*" / "tiles" / "*.pkl.gz"))
    assert len(tile_files) > 1
    # a tiled run's files since store wave 4: the store, map.html, ATTRIBUTION.txt, run.json and its work state, no
    # text file (data.js, lines.js, lines.csv, lines.geojson)
    tiled_folder = os.path.dirname(os.path.dirname(tile_files[0]))
    saved = set(os.listdir(tiled_folder))
    assert {"lines.arrow", "profiles.arrow", "map.html", "ATTRIBUTION.txt", "run.json", "tiles"} <= saved, saved
    assert not {"data.js", "lines.js", "lines.csv", "lines.geojson"} & saved, saved
    assert json.load(open(os.path.join(tiled_folder, "progress.json"), encoding="utf-8"))["status"] == "done"
    # The terrain of the area (hypsometry.py) from the tiles' cores: exactly that of one grid
    assert sorted(f.replace(".table.pkl.gz", "") for f in tile_files) == sorted(
        f.replace(".terrain.npz", "") for f in glob.glob(str(tmp_path / "tiled" / "runs" / "*" / "tiles" / "*.npz")))
    terrain = _terrain(tmp_path / "one")
    assert terrain["run.json"] is not None and _terrain(tmp_path / "tiled") == terrain
    # the prominence and drop of the anchors too, so their limits give one grid's lines as well
    limits = ["--min-prominence", "2", "--min-drop", "30"]
    _, one_limited = run_search(tmp_path / "one-limited", *common, *limits)
    _, tiled_limited = run_search(tmp_path / "tiled-limited", *common, "--tile-size", "150", *limits)
    assert one_limited and one_limited == tiled_limited and len(one_limited) < len(one)
    # The map of an area keeps the profiles of the lines shown for the groups, no others
    for name, rows in (("one", one), ("tiled", tiled)):
        folder = os.path.dirname(glob.glob(str(tmp_path / name / "runs" / "*" / "run.json"))[0])
        with_profile = {tuple(round(v, 7) for v in line["anchors"]) for line in _store_lines(folder) if line["profile"]}
        reps = {tuple(float(r[k]) for k in ("anchor1_lat", "anchor1_lon", "anchor2_lat", "anchor2_lon"))
                for r in rows if r["representative"] == "True"}
        assert with_profile == reps, name


ENDS = ["--end-zone", "5", "--anchor-lift", "2"]


def test_end_zone_and_lift(tmp_path):
    """--end-zone and --anchor-lift: the lines of the search without them and more, the same anchors; the
    rule printed, recorded in run.json (params, description) and in the store's head, the
    saved profiles carrying "zone" and "lift"; a profile computed again (search.profile_of_line) applies the
    run's rule and equals the saved one. Without them none of it is there."""
    import search
    common = ["--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
              "--surface-file", os.path.join(DATA, "zabi_kon_nmpt.tif"),
              "--northing", "254608", "--easting", "553966", "--radius", "290", "--ortho", "never"]
    plain_out, plain = run_search(tmp_path / "plain", *common)
    ends_out, ends = run_search(tmp_path / "ends", *common, *ENDS)
    anchors = lambda out: int(re.search(r"Found (\d+) potential anchors", out).group(1))  # noqa: E731
    assert anchors(plain_out) == anchors(ends_out) == ZABI_KON["anchors"] and len(plain) == ZABI_KON["lines"]
    assert _lines(plain) < _lines(ends)  # a strict superset
    assert "Ends: no-fall zone 5 m, A-frames 2 m" in ends_out and "Ends:" not in plain_out
    folders = {name: os.path.dirname(glob.glob(str(tmp_path / name / "runs" / "*" / "run.json"))[0])
               for name in ("plain", "ends")}
    metas = {name: json.load(open(os.path.join(folder, "run.json"), encoding="utf-8")) for name, folder in folders.items()}
    assert (metas["ends"]["params"]["end_zone"], metas["ends"]["params"]["anchor_lift"]) == (5, 2)
    assert "end_zone" not in metas["plain"]["params"] and "anchor_lift" not in metas["plain"]["params"]
    assert metas["ends"]["description"].endswith(", no-fall zone 5 m at the ends, A-frames 2 m")
    ends_keys = {"end_zone": 5, "lift": 2, "ends": ["lift_needed", "lift_no_zone"]}
    for name, keys in (("plain", {}), ("ends", ends_keys)):
        head = _head(folders[name])
        assert {k: head[k] for k in ("end_zone", "lift", "ends") if k in head} == keys, name
        assert {len(line["ends"]) for line in _store_lines(folders[name])} == {len(keys.get("ends", []))}, name
    # The A-frame heights each line needs, with the run's zone and without one: in the store and both exports of
    # the run with the options (after clearance_nmpt_m), in none of the other's
    assert "lift_needed_m" not in plain[0] and "lift_no_zone_m" not in plain[0]
    header = clip_runs.export_text(folders["ends"]).decode("utf-8-sig").split("\r\n", 1)[0].split(",")
    at = header.index("clearance_nmpt_m")
    assert header[at + 1:at + 3] == ["lift_needed_m", "lift_no_zone_m"]
    features = json.loads(clip_runs.export_text(folders["ends"], "geojson"))["features"]
    plain_features = json.loads(clip_runs.export_text(folders["plain"], "geojson"))["features"]
    assert "lift_needed_m" not in plain_features[0]["properties"]
    key = lambda values: tuple(round(float(v), 7) for v in values)  # noqa: E731
    lifts = {key(r[k] for k in ("anchor1_lat", "anchor1_lon", "anchor2_lat", "anchor2_lon")):
             (float(r["lift_needed_m"]), float(r["lift_no_zone_m"])) for r in ends}
    assert len(lifts) == len(ends) == len(features)
    assert lifts == {key((f["properties"]["anchor1_lat"], f["properties"]["anchor1_lon"], f["properties"]["anchor2_lat"],
                          f["properties"]["anchor2_lon"])): (f["properties"]["lift_needed_m"],
                                                             f["properties"]["lift_no_zone_m"]) for f in features}
    assert lifts == {key(line["anchors"]): line["ends"] for line in _store_lines(folders["ends"])}
    # with A-frames of 2 m the rule's clearance is 2 less the height needed (exactly so before rounding), and
    # the lines of the search without the options need none; some lines need the zone (more than 2 m without it)
    anchors_of = lambda r: key(r[k] for k in ("anchor1_lat", "anchor1_lon", "anchor2_lat", "anchor2_lon"))  # noqa: E731
    standing = set(map(anchors_of, plain))
    consistent = lambda needed, value: (abs(value - (2 - needed)) <= 0.011 if needed > 0  # noqa: E731
                                        else value >= 2 - 0.006)
    for r in ends:
        needed, no_zone, clearance = float(r["lift_needed_m"]), float(r["lift_no_zone_m"]), float(r["clearance_m"])
        assert 0 <= needed <= 2 and no_zone >= needed and consistent(needed, clearance), r
        if anchors_of(r) in standing:
            assert needed == no_zone == 0, r
    assert any(no_zone > 2 for _, no_zone in lifts.values()) and any(needed > 0 for needed, _ in lifts.values())
    for line in _store_lines(folders["ends"]):  # and the profiles' smallest value
        if line["profile"]:
            assert consistent(line["ends"][0], line["profile"]["min"][1]), line["anchors"]
    # the profiles the map keeps (of the spots' lines here: those of every line would be too many), as data.js's
    # rows were: the anchors, then the profile last
    lines = [[*line["anchors"], line["profile"]] for line in _store_lines(folders["ends"]) if line["profile"]]
    assert lines
    assert all("zone" not in line["profile"] for line in _store_lines(folders["plain"]) if line["profile"])
    for line in lines:
        assert line[-1]["lift"] == 2 and 0 < line[-1]["zone"] <= 5, line[-1]
    # Profiles computed again: those of lines only the rule finds, and others, equal the saved ones
    found_plain = {tuple(round(float(r[k]), 7) for k in ("anchor1_lat", "anchor1_lon", "anchor2_lat", "anchor2_lon"))
                   for r in plain}
    only = [line for line in lines if tuple(line[:4]) not in found_plain]
    assert only
    paths = search.Paths(str(tmp_path / "ends"), str(tmp_path / "profile-work"))
    os.makedirs(paths.work)
    for line in only[:3] + [line for line in lines if tuple(line[:4]) in found_plain][:2]:
        profile = search.profile_of_line(metas["ends"], paths, tuple(line[0:2]), tuple(line[2:4]))
        assert json.loads(json.dumps(profile)) == line[-1], line[:4]
        assert profile["min"][1] > 0  # the rule's decision value: valid
    # The same lines computed again without the rule: those only the rule finds are not valid
    del metas["ends"]["params"]["end_zone"], metas["ends"]["params"]["anchor_lift"]
    for line in only[:3]:
        profile = search.profile_of_line(metas["ends"], paths, tuple(line[0:2]), tuple(line[2:4]))
        assert "zone" not in profile and profile["min"][1] <= 0, line[:4]


def test_end_zone_in_tiles(tmp_path):
    """An area with an end zone and A-frames gives the same lines in tiles as in one grid."""
    square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                  [19.7522, 50.1580], [19.7522, 50.1546]]]}
    path = tmp_path / "square.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    common = ["--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"), "--area", str(path),
              "--max-length", "150", *ENDS]
    one_out, one = run_search(tmp_path / "one", *common)
    tiled_out, tiled = run_search(tmp_path / "tiled", *common, "--tile-size", "150")
    assert "one grid" in one_out and "tiles)" in tiled_out
    # Every column of every line in the same order, its group and representative too: with the rule the clearance
    # of many lines is set at the first step from an anchor, so parallel lines tie exactly (clearance and length),
    # and search._fixed_order breaks such ties by the anchors' pixels, as tiles and one grid share them
    assert one and one == tiled and "lift_needed_m" in one[0]
    ties = collections.Counter((r["clearance_m"], r["length_m"]) for r in one)
    assert max(ties.values()) > 1  # the case the order is fixed for
    folders = {run: os.path.dirname(glob.glob(str(tmp_path / run / "runs" / "*" / "run.json"))[0])
               for run in ("one", "tiled")}
    texts = [clip_runs.export_text(folders[run], "geojson").decode("utf-8") for run in ("one", "tiled")]
    assert texts[0][:texts[0].index('"findaline"')] == texts[1][:texts[1].index('"findaline"')]
    # the store too, row by row and column by column (data.js and lines.js from their lines on before wave 4)
    tables = [_store_table(folders[run]) for run in ("one", "tiled")]
    assert tables[0].equals(tables[1])
    assert len(glob.glob(str(tmp_path / "tiled" / "runs" / "*" / "tiles" / "*.pkl.gz"))) > 1
    # the profiles of the groups' lines in the map, those at tile edges too (profile_of_line), carry the rule
    profiles = {}
    for name in ("one", "tiled"):
        profiles[name] = {line["anchors"]: line["profile"] for line in _store_lines(folders[name]) if line["profile"]}
        assert profiles[name] and all(p["lift"] == 2 for p in profiles[name].values())
    assert profiles["one"] == profiles["tiled"]


def _store_table(folder):
    """lines.arrow of a run without its schema's metadata (the head names the run)."""
    import pyarrow as pa
    with pa.OSFile(os.path.join(folder, "lines.arrow"), "rb") as f:
        return pa.ipc.open_file(f).read_all().replace_schema_metadata(None)


def test_search_hash_without_the_ends():
    """_search_hash at --end-zone 0 and --anchor-lift 0 is the hash of before (computed with the code before
    the two fields, abc807e), so an unfinished tiled search resumes; with either set it differs."""
    import types
    import search
    from params import SearchParams, with_slope

    def hash_of(owner=None, **values):
        params = SearchParams(lat=50.1559508, lon=19.7562722, radius=300, max_length=150, **values)
        params = with_slope(params, 1.0)  # the slope threshold as plan_search resolves it on the 1 m grid
        return search._search_hash(types.SimpleNamespace(params=params, source=types.SimpleNamespace(id="geoportal"),
                                                         resolution=1.0, owner=owner))
    assert hash_of() == hash_of(end_zone=0, anchor_lift=0) == "e8dc08d333d941ab"
    assert hash_of(owner=7) == "0129d3c3e76f7a68"
    assert len({hash_of(), hash_of(end_zone=5), hash_of(anchor_lift=2), hash_of(end_zone=5, anchor_lift=2)}) == 4


def _terrain(data_dir) -> dict:
    """The terrain of the one run in data_dir as run.json and the store's head have it (equal; before store wave 4
    data.js and lines.js too)."""
    folder = glob.glob(str(data_dir / "runs" / "*" / "run.json"))[0].rsplit(os.sep, 1)[0]
    found = {"run.json": json.loads(open(os.path.join(folder, "run.json"), encoding="utf-8").read())["terrain"],
             "store": _head(folder)["terrain"]}
    assert found["run.json"] == found["store"]
    return found


def test_terrain_of_the_clip(tmp_path):
    """The Żabi Koń clip's terrain: 101 quantiles in order, the land of the circle, every anchor
    between the lowest and the highest bin; printed after step 5, saved after the summary."""
    output, rows = run_search(tmp_path, "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
                              "--northing", "254608", "--easting", "553966", "--radius", "290")
    terrain = _terrain(tmp_path)["run.json"]
    q = terrain["quantiles"]
    assert len(q) == 101 and q == sorted(q) and q[0] < terrain["mean"] < q[100]
    assert terrain["km2"] == pytest.approx(np.pi * 0.29 ** 2, rel=0.01)  # all land with data
    heights = [float(r[f"anchor{k}_elev_m"]) for r in rows for k in (1, 2)]
    assert rows and q[0] <= min(heights) and max(heights) < q[100] + 0.1
    line = f"Terrain of the search area: {q[0]:.0f}–{q[100]:.0f} m, mean {terrain['mean']:.0f} m, "            f"median {q[50]:.0f} m ({terrain['km2']:.2f} km² of land with data)"
    assert line in output.splitlines(), output
    meta = json.load(open(glob.glob(str(tmp_path / "runs" / "*" / "run.json"))[0], encoding="utf-8"))
    assert list(meta).index("terrain") == list(meta).index("summary") + 1
    runs_js = (tmp_path / "runs" / "runs.js").read_text(encoding="utf-8")
    assert '"terrain"' not in runs_js and '"summary"' in runs_js


def test_terrain_of_a_resumed_area(tmp_path, monkeypatch):
    """A tiled area resumed finds its tiles' terrain files and gives the same terrain; a tile
    finished without one (saved before the statistics) leaves the run's terrain unknown."""
    for key, v in OFFLINE_ENV.items():
        monkeypatch.setenv(key, v)
    import search
    from params import SearchParams
    square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                  [19.7522, 50.1580], [19.7522, 50.1546]]]}
    path = tmp_path / "square.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    params = SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), area=str(path), max_length=150,
                          tile_size=150, water="off", fill_gaps="off", no_html=True)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))

    def terrain():
        plan = search.plan_search(params, paths, lambda kind, text: None)
        assert plan.tiles
        return search.search_lines(plan)[0].terrain

    first = terrain()  # the run stays unfinished (no save_run): the next call resumes it
    assert first is not None and terrain() == first
    files = sorted(glob.glob(str(tmp_path / "runs" / "*" / "tiles" / "*.terrain.npz")))
    assert len(files) > 1
    os.remove(files[0])
    assert terrain() is None


def _resume_scene(tmp_path, monkeypatch, scene: str):
    """The SearchParams of a tiled search on the tests' own data, its inputs (area, rasters) shared by every data
    folder of the test: "clip" the clip of Żabi Koń without water or gaps; "water" the scene of
    test_area_in_tiles_with_water_and_gaps (the sea, a lake, gaps a fallback fills, a surface model) with --access."""
    from params import SearchParams
    for key, v in OFFLINE_ENV.items():
        monkeypatch.setenv(key, v)
    if scene == "clip":
        square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                      [19.7522, 50.1580], [19.7522, 50.1546]]]}
        path = tmp_path / "square.geojson"
        path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
        # groups of 80 m: one joins lines of two tiles and needs its profile at the tile edge (profile_of_line, which
        # finds the terrain file in the record of the data used)
        return SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), area=str(path), max_length=150,
                            tile_size=150, group_distance=80, water="off", fill_gaps="off", no_html=True)
    import sources as src
    from scipy import ndimage
    with rio.open(os.path.join(DATA, "zabi_kon_nmt.tif")) as s:
        terrain, left, top = s.read(1), s.bounds.left, s.bounds.top
    with rio.open(os.path.join(DATA, "zabi_kon_nmpt.tif")) as s:
        surface = s.read(1)
    fallback = (ndimage.uniform_filter(terrain, 5) + 1.5).astype(np.float32)
    size = terrain.shape[0]
    terrain[:, :80] = surface[:, :80] = np.nan  # the sea in the west, without data
    terrain[200:260, 300:360] = surface[200:260, 300:360] = np.nan  # a lake
    terrain[400:430, 150:190] = surface[400:430, 150:190] = np.nan  # gaps on land
    surface[100:140, 400:440] = np.nan  # a gap of the surface model only
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)
    water = np.zeros((size, size), np.uint8)
    water[:, :85] = src.OCEAN
    water[195:265, 295:365] = src.LAKE
    _water_and_fallback(tmp_path, monkeypatch, water, fallback, left, top)
    mask = src.WATER_MASK  # credited as the real one is: the run's credits come from step 1's record
    plain = mask.used
    monkeypatch.setattr(mask, "used", lambda grid, cache_dir: {**plain(grid, cache_dir),
                                                               "credit": src.WATER_MASK_CREDIT.as_dict()})
    area = _square(tmp_path / "square.geojson", left + 40, top - size + 60, left + size - 60, top - 40)
    return SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"), area=area,
                        max_length=150, water="fill", fill_gaps="on", coastline="copernicus", ortho="never",
                        tile_size=150, access=True, no_html=True)


class _StepCount:
    """search_lines' step 1 (prepare_data with strips) and the profiles at tile edges (profile_of_line), counted."""

    def __init__(self, monkeypatch):
        import search
        self.steps = self.profiles = 0
        prepare, profile = search.prepare_data, search.profile_of_line

        def counted_prepare(plan, *args, **kwargs):
            self.steps += bool(kwargs.get("strips"))
            return prepare(plan, *args, **kwargs)

        def counted_profile(*args, **kwargs):
            self.profiles += 1
            return profile(*args, **kwargs)
        monkeypatch.setattr(search, "prepare_data", counted_prepare)
        monkeypatch.setattr(search, "profile_of_line", counted_profile)


def _tiled_search(params, folder, save: bool = True):
    """search_lines of the tiled search in the data folder `folder` (planned again: a new session), its run saved
    (the run's folder returned) or not (the run's folder of the tiles returned)."""
    import search
    paths = search.Paths(str(folder), str(folder / "work"))
    os.makedirs(paths.work, exist_ok=True)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    assert plan.tiles
    lines, run = search.search_lines(plan)
    return search.save_run(plan, lines, run).run["path"] if save else run["path"]


def _same_run(one: str, resumed: str):
    """A run saved by a resumed search is the run of the same search saved in one go: run.json key by key but its id
    and its time (the run's own) and the store's sha256 (of its head, which holds the two), ATTRIBUTION.txt, the
    store's head (what the map reads) but the same two, the CSV export, the profiles."""
    read = lambda folder, name: open(os.path.join(folder, name), encoding="utf-8").read()  # noqa: E731
    metas = [json.loads(read(folder, "run.json")) for folder in (one, resumed)]
    assert metas[0]["data"]  # step 1's record of the data used
    stores = [{k: v for k, v in meta.pop("store").items() if k != "sha256"} for meta in metas]
    assert {k for k in set(metas[0]) | set(metas[1]) if metas[0].get(k) != metas[1].get(k)} <= {"id", "created"}
    assert stores[0] == stores[1]
    attributions = [read(folder, "ATTRIBUTION.txt") for folder in (one, resumed)]
    assert all(meta["created"] in text for meta, text in zip(metas, attributions))  # the run's time
    assert attributions[0].replace(metas[0]["created"], "") == attributions[1].replace(metas[1]["created"], "")
    heads = [_head(folder) for folder in (one, resumed)]
    for head in heads:
        del head["run"]["id"], head["run"]["created"]
    assert heads[0] == heads[1]
    assert clip_runs.export_text(one) == clip_runs.export_text(resumed)
    assert _store_lines(one) == _store_lines(resumed)
    return metas[0]


@pytest.mark.parametrize("scene, ending", [("clip", "stopped"), ("water", "save failed")])
def test_resumed_area_keeps_step_one(tmp_path, monkeypatch, scene, ending):
    """A tiled search that computed every tile and was not saved (stopped, or its save failed) and is then resumed
    saves the run of the same search saved in one go (_same_run): its record of the data used and their credits too,
    read back from the run's folder (search.USED_FILE) without step 1, with the shore and the terrain's origins."""
    import runs as rn
    import search
    params = _resume_scene(tmp_path, monkeypatch, scene)
    one = _tiled_search(params, tmp_path / "one")
    if ending == "stopped":
        _tiled_search(params, tmp_path / "resumed", save=False)
    else:
        real = rn.save_results
        monkeypatch.setattr(rn, "save_results", lambda *args, **kwargs: (_ for _ in ()).throw(OSError(28, "disk full")))
        with pytest.raises(search.SearchError) as error:
            _tiled_search(params, tmp_path / "resumed")
        assert error.value.code == "run_not_saved"
        monkeypatch.setattr(rn, "save_results", real)
    count = _StepCount(monkeypatch)
    meta = _same_run(one, _tiled_search(params, tmp_path / "resumed"))
    assert count.steps == 0  # every tile done: the record comes from the run's folder
    assert count.profiles == (scene == "clip")  # a profile at a tile edge, which reads the record (the terrain file)
    if scene == "water":  # what step 1 gives this scene: the shore, the fallback's share, the water mask's credit
        assert meta["shore"] and meta["terrain_sources"]["fallback_share"] > 0 and meta["attribution"]
        assert [entry["layer"] for entry in meta["data"]][-1] == "Fallback terrain"


@pytest.mark.parametrize("state", ["missing", "cut short"])
def test_resumed_area_of_before(tmp_path, monkeypatch, state):
    """A run begun before its record of the data used was kept (no search.USED_FILE), or whose file was cut short,
    resumed with every tile done: step 1 runs once more for its record, and the run is that of one go."""
    import search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    one = _tiled_search(params, tmp_path / "one")
    folder = _tiled_search(params, tmp_path / "resumed", save=False)
    used = os.path.join(folder, search.USED_FILE)
    assert json.load(open(used, encoding="utf-8"))
    if state == "missing":
        os.remove(used)
    else:
        open(used, "w", encoding="utf-8").write('[{"layer": "Terr')
    count = _StepCount(monkeypatch)
    _same_run(one, _tiled_search(params, tmp_path / "resumed"))
    assert count.steps == 1


def test_resumed_area_with_tiles_left(tmp_path, monkeypatch):
    """A resumed search with a tile left runs step 1 again, and its record of the data used is that session's: the
    file of before (search.USED_FILE) is written again."""
    import search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    one = _tiled_search(params, tmp_path / "one")
    folder = _tiled_search(params, tmp_path / "resumed", save=False)
    used = os.path.join(folder, search.USED_FILE)
    record = json.load(open(used, encoding="utf-8"))
    open(used, "w", encoding="utf-8").write('[{"layer": "stale"}]')
    os.remove(sorted(glob.glob(os.path.join(folder, "tiles", search.TILE_FILE.format("*"))))[-1])
    count = _StepCount(monkeypatch)
    _same_run(one, _tiled_search(params, tmp_path / "resumed"))
    assert count.steps == 1 and json.load(open(used, encoding="utf-8")) == record


def test_state_files_not_served():
    """A tiled search's state files in its run's folder (the shore, the terrain's origins, the record of the data
    used: cache file names) are none of the files the public site serves of a run (web.RUN_FILES)."""
    import search
    import web
    assert not {search.SHORE_FILE, search.ORIGINS_FILE, search.USED_FILE} & set(web.RUN_FILES)


def test_two_points(tmp_path):
    """Two --point searches in one call: one run each, with its own name and data record."""
    env = {**os.environ, **OFFLINE_ENV}
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--point", "50.15624,19.75569,West", "--point", "50.15600,19.75630,East", "--radius", "100",
         "--water", "off", "--fill-gaps", "off", "--no-plot", "--yes", "--data-dir", str(tmp_path)],
        cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    runs = sorted(glob.glob(str(tmp_path / "runs" / "*" / "run.json")))
    assert len(runs) == 2, result.stdout
    metas = [json.load(open(path, encoding="utf-8")) for path in runs]
    assert {m["name"] for m in metas} == {"West", "East"}
    assert all(len(m["data"]) == 1 for m in metas)  # each run records only its own data
    assert not os.listdir(tmp_path / "work")       # both work folders deleted


def test_year_of_the_run_in_credits(tmp_path, monkeypatch):
    """A credit, orthophoto or note naming sources.YEAR gets the year of the run (LGLN's
    "© GeoBasis-DE/LGLN <year>"): in run.json, ATTRIBUTION.txt, the GeoJSON export and the store's head;
    a credit without it is recorded as it is. The run's time is patched to another year."""
    from datetime import datetime as real_datetime
    import search
    import sources as src
    from params import SearchParams

    class Later(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime(2031, 3, 4, 12, 0, 0)
    monkeypatch.setattr(search, "datetime", Later)
    dated = src.Credit("Dated data", f"© Someone {src.YEAR}, changed", "CC BY 4.0", notice=f"Got {src.YEAR}.")
    plain = src.FABDEM_CREDIT
    events = []
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    params = SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), water="off", fill_gaps="off",
                          ortho="never", nmpt="off", northing=254608, easting=553966, radius=120)
    for name, value in OFFLINE_ENV.items():
        monkeypatch.setenv(name, value)
    choose = src.choose_source

    def with_ortho_and_note(*args, **kwargs):  # the local files' source with LGLN's orthophoto and a note
        source, reason = choose(*args, **kwargs)
        source.ortho, source.note = src.SOURCES["lower_saxony"].ortho, f"Data © Someone {src.YEAR}."
        return source, reason
    monkeypatch.setattr(src, "choose_source", with_ortho_and_note)
    plan = search.plan_search(params, paths, lambda kind, text: events.append(text))
    data = search.prepare_data(plan)
    lines = search.find_lines(plan, data)
    used = [{"layer": "Dated", "credit": dated.as_dict()}, {"layer": "Plain", "credit": plain.as_dict()}]
    monkeypatch.setattr(search, "_merged_data", lambda: used)
    result = search.save_run(plan, lines)
    folder = result.run["path"]
    assert os.path.basename(folder).startswith("2031")
    read = lambda name: open(os.path.join(folder, name), encoding="utf-8").read()  # noqa: E731
    meta = json.loads(read("run.json"))
    assert meta["attribution"] == [{**dated.as_dict(), "attribution": "© Someone 2031, changed", "notice": "Got 2031."},
                                   plain.as_dict()]
    assert [d["credit"] for d in meta["data"]] == meta["attribution"]
    text = read("ATTRIBUTION.txt")
    assert "Notice: © Someone 2031, changed" in text and "Got 2031." in text and src.YEAR not in text
    assert f"Notice: {plain.attribution}" in text
    geojson = json.loads(clip_runs.export_text(folder, "geojson"))["findaline"]
    assert geojson["attribution"] == meta["attribution"]
    js = _head(folder)
    assert js["attribution"] == meta["attribution"]
    assert js["ortho"]["attribution"] == "LGLN (2031), CC BY 4.0"
    assert src.SOURCES["lower_saxony"].ortho.attribution == f"LGLN ({src.YEAR}), CC BY 4.0"  # the catalogue unchanged
    # the console's note names the year of a run made now
    assert "Note: Data © Someone 2031." in "\n".join(events)


def _water_and_fallback(tmp_path, monkeypatch, water: np.ndarray, fallback: np.ndarray, left: float, top: float):
    """Offline: the Copernicus water body mask from the uint8 raster `water` (OCEAN, LAKE) and a
    fallback source with the terrain `fallback`, both on EPSG:2180 at 1 m from (left, top), for the
    source of local files (the fallback fills its gaps on land)."""
    import sources as src
    write_raster(tmp_path / "fallback.tif", fallback, left, top)
    with rio.open(tmp_path / "wbm.tif", "w", driver="GTiff", width=water.shape[1], height=water.shape[0], count=1,
                  dtype="uint8", crs="EPSG:2180", transform=from_origin(left, top, 1, 1)) as dst:
        dst.write(water, 1)

    class _WaterFile(src.FileLayer):  # the water body mask from a file: no tiles of the cache
        def tiles(self, grid):
            return []

        def files(self, grid, cache_dir):
            return [self.path]

    mask = _WaterFile("Water body mask file", str(tmp_path / "wbm.tif"))
    monkeypatch.setattr(src, "WATER_MASK", mask)
    monkeypatch.setattr(src.filling, "WATER_MASK", mask)
    credit = src.Credit("fallback", "© fallback", "CC BY 4.0", "https://example.org")
    monkeypatch.setitem(src.SOURCES, "test_fallback", src.Source(
        id="test_fallback", name="test fallback", description="fallback",
        nmt=src.FileLayer("Fallback terrain", str(tmp_path / "fallback.tif")), credits=(credit,)))
    choose = src.choose_source

    def with_fallback(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        source.fallback = "test_fallback"
        return source, reason
    monkeypatch.setattr(src, "choose_source", with_fallback)
    for name, value in OFFLINE_ENV.items():
        monkeypatch.setenv(name, value)


def _square(path, left: float, bottom: float, right: float, top: float):
    """A square of EPSG:2180 bounds as a GeoJSON area file (WGS84)."""
    from rasterio.warp import transform_bounds
    west, south, east, north = transform_bounds("EPSG:2180", "EPSG:4326", left, bottom, right, top)
    square = {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north],
                                                  [west, south]]]}
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    return str(path)


def _array_header(path: str) -> tuple:
    """A .npy file's array shape and bytes (its size less its header), read from its header without a view of it
    (the file is closed on return)."""
    with open(path, "rb") as f:
        version = np.lib.format.read_magic(f)
        shape, _, _ = (np.lib.format.read_array_header_1_0 if version == (1, 0)
                       else np.lib.format.read_array_header_2_0)(f)
        return shape, os.path.getsize(path) - f.tell()


def _array_bytes(path: str) -> int:
    """The bytes of a .npy file's array (its size less its header), read without a view of it."""
    return _array_header(path)[1]


class _FolderWatch:
    """The grids (*.npy) of a work folder listed with their arrays' bytes (no view opened) each time
    filling.remove_grid is called, before it removes: every grid step 1 made is seen (one never removed is listed at
    the end), and the folder's size just before each removal (its largest is just before one, or at the end); the
    shape of each grid of the folder that is removed, read from its header just before (shapes, by name)."""

    def __init__(self, monkeypatch, folder):
        import sources as src
        self.folder, self.listings, self.shapes = str(folder), [], {}
        remove = src.filling.remove_grid

        def watched(path):
            self.listings.append(self.listing())
            if os.path.dirname(os.path.abspath(path)) == os.path.abspath(self.folder) and os.path.exists(path):
                self.shapes[os.path.basename(path)] = _array_header(path)[0]
            return remove(path)
        monkeypatch.setattr(src.filling, "remove_grid", watched)

    def listing(self) -> dict:
        return {os.path.basename(p): _array_bytes(p) for p in glob.glob(os.path.join(glob.escape(self.folder), "*.npy"))}

    def ever(self) -> dict:
        found = {}
        for listing in self.listings + [self.listing()]:
            found.update(listing)
        return found

    def largest(self) -> int:
        return max(sum(listing.values()) for listing in self.listings + [self.listing()])


def test_work_estimate_counts_the_grids_written(tmp_path, monkeypatch):
    """estimate_search's working grids (search.work_bytes) are what step 1 writes into the work folder:
    terrain and surface, the obstacles, the water body mask, the water, a fallback's terrain and surface
    and its filled pixels, each the size of the grid (a sea and gaps on land that the fallback fills).
    A tiled area: the area's grids (and the area mask, among step 1's temporaries: AREA_TEMP_BYTES)
    plus one tile's copies of them (search.tile_bytes), the largest tile's; step 1 writes the same grids, of which
    four kinds leave during it (search.OWN_GRIDS; their shapes read before their removal), so the folder after step 1
    holds less and at its largest no more than the estimate's area grids."""
    import search
    import sources as src
    from params import SearchParams
    left, top, size = 500000, 300000, 240
    terrain = np.full((size, size), 240.0)
    terrain[:, 100:140] = 200.0
    terrain[:, 200:] = np.nan  # the sea (the water body mask's ocean) without data
    terrain[30:50, 30:60] = np.nan  # a gap on land: the fallback's
    surface = terrain + 3.0
    surface[150:170, 60:80] = np.nan  # a gap of the surface model only
    surface[:, 200:212] = np.linspace(199.0, 188.0, 12)  # the shore face: the surface model only, down from the edge
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)
    water = np.zeros((size, size), np.uint8)
    water[:, 205:] = src.OCEAN
    water[100:110, 20:30] = src.LAKE
    _water_and_fallback(tmp_path, monkeypatch, water, np.full((size, size), 238.0), left, top)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                          water="fill", fill_gaps="on", coastline="copernicus", ortho="never",
                          northing=top - size / 2, easting=left + size / 2, radius=110, resolution=1)
    plan = search.plan_search(params, paths, lambda kind, text: None)
    assert plan.obstacles and plan.nmpt and plan.source.fallbacks == ["test_fallback"]
    data = search.prepare_data(plan)
    assert data.filled is not None and data.filled.any() and data.water.any()
    # The uncertain shore: the face from the surface model (columns 200-211 of every row) and the sea fill
    # at its foot, which the face ends 188 m above
    assert data.shore and {s["kind"] for s in data.shore["segments"]} == {"sea", "surface"}
    assert data.shore["totals"]["surface_px"] == 240 * 12 and 0 < data.shore["totals"]["sea_px"] < 100
    assert data.shore_kinds is None

    def written_in(folder, shape):
        found = {}
        for path in glob.glob(os.path.join(folder, "*.npy")):
            grid = np.load(path, mmap_mode="r")
            assert grid.shape == shape, path
            found[os.path.basename(path)] = grid.nbytes
            del grid
        return found

    written = written_in(str(tmp_path / "work"), (plan.grid.height, plan.grid.width))
    assert not glob.glob(str(tmp_path / "work" / "*" / "*.npy"))
    del data
    assert sorted(written) == ["covered.npy", "filled.npy", "gap_nmpt.npy", "gap_nmt.npy", "nmpt.npy", "nmt.npy",
                               "obstacles.npy", "water.npy", "wbm.npy"]
    pixels = plan.grid.height * plan.grid.width
    assert sum(written.values()) == search.work_bytes(plan) * pixels == 24 * pixels
    assert search.estimate_search(plan).work_gb == 24 * pixels / 1e9
    # A tiled area: step 1 once on the whole grid in strips, then a tile's contiguous copies
    area = _square(tmp_path / "square.geojson", left + 30, top - size + 30, left + size - 30, top - 30)
    tiled = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                         water="fill", fill_gaps="on", coastline="copernicus", ortho="never", area=area,
                         tile_size=100, resolution=1)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work-tiled"))
    plan = search.plan_search(tiled, paths, lambda kind, text: None)
    assert plan.tiles and len(plan.tiles) == 4
    watch = _FolderWatch(monkeypatch, paths.work)
    data = search.prepare_data(plan, strips=True)
    assert data.filled.any() and data.water.any() and len(data.tile_terrain) == 4 and data.mask.any()
    assert data.shore and data.shore["totals"]["surface_px"] > 0  # the area's, found strip by strip
    # Step 1 wrote the grids work_bytes counts (each seen in the folder before its removal), and four kinds left
    # during it (the fallback's grids, the water body mask, the surface model the obstacles stand in for)
    pixels = plan.grid.height * plan.grid.width
    grids = {name: size for name, size in watch.ever().items() if name in [
        "covered.npy", "filled.npy", "gap_nmpt.npy", "gap_nmt.npy", "mask.npy", "nmpt.npy", "nmt.npy",
        "obstacles.npy", "water.npy", "wbm.npy"]}
    assert len(grids) == 10
    assert sum(grids.values()) == (search.work_bytes(plan) + 1) * pixels  # the mask among AREA_TEMP_BYTES
    assert 1 < search.AREA_TEMP_BYTES
    written = written_in(paths.work, (plan.grid.height, plan.grid.width))
    assert sorted(written) == ["covered.npy", "filled.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"]
    assert sum(written.values()) == (search.work_bytes(plan) + 1 - 13) * pixels  # 4 + 4 + 4 + 1 B a pixel left
    # the four kinds that left, each the grid's shape, read from its header just before its removal
    removed = ["gap_nmpt.npy", "gap_nmt.npy", "nmpt.npy", "wbm.npy"]
    assert {name: watch.shapes.get(name) for name in removed} == {
        name: (plan.grid.height, plan.grid.width) for name in removed}
    # what the folder held at its largest during step 1 stays within the estimate's area grids
    assert watch.largest() <= (search.work_bytes(plan) + search.AREA_TEMP_BYTES) * pixels
    largest = max((t for _, t in plan.tiles), key=lambda t: t.width * t.height)
    os.makedirs(os.path.join(paths.work, "tile0"))
    tile = search._tile_data(data, plan.grid, largest, os.path.join(paths.work, "tile0"), data.tile_terrain[0])
    copies = written_in(os.path.join(paths.work, "tile0"), (largest.height, largest.width))
    assert sorted(copies) == ["covered.npy", "filled.npy", "nmt.npy", "surface.npy", "water.npy"]
    tile_pixels = largest.height * largest.width
    assert sum(copies.values()) == search.tile_bytes(plan) * tile_pixels == 11 * tile_pixels
    assert tile.mask.shape == (largest.height, largest.width) and tile.terrain is data.tile_terrain[0]
    assert search.estimate_search(plan).work_gb == (28 * pixels + 11 * tile_pixels) / 1e9  # the area's, a tile's
    del tile, data


def _step1_scene(tmp_path, monkeypatch, case: str):
    """The plan of a tiled area (4 tiles of 1 m) with a sea and a lake filled, a gap on land the fallback fills, a gap
    of the surface model alone, a shore face and the obstacle rule (case "all"); "no obstacles": the source without
    the obstacle rule (Data.surface is nmpt.npy); "two fallbacks": a second fallback fills what the first leaves;
    "neighbour": a neighbour fills a gap at the area's edge first; "two neighbours": a second neighbour fills what the
    first leaves of it; "no water": --water off, the gaps still filled (the water body mask only for the sea zone and
    the statistics)."""
    import search
    import sources as src
    from params import SearchParams
    left, top, size = 500000, 300000, 240
    terrain = np.full((size, size), 240.0)
    terrain[:, 100:140] = 200.0
    terrain[:, 200:] = np.nan  # the sea (the water body mask's ocean) without data
    terrain[60:80, 60:90] = np.nan  # a gap on land: the fallback's
    surface = terrain + 3.0
    surface[150:170, 60:80] = np.nan  # a gap of the surface model only
    surface[:, 200:212] = np.linspace(199.0, 188.0, 12)  # the shore face: the surface model only
    fallback = np.full((size, size), 238.0)
    if case == "two fallbacks":
        fallback[60:70, 60:90] = np.nan  # left to the second
    if case in ("neighbour", "two neighbours"):
        terrain[0:80, 120:190] = surface[0:80, 120:190] = np.nan  # across the area's northern edge
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)
    water = np.zeros((size, size), np.uint8)
    water[:, 205:] = src.OCEAN
    water[100:110, 20:30] = src.LAKE
    _water_and_fallback(tmp_path, monkeypatch, water, fallback, left, top)
    credit = src.Credit("more", "© more", "CC BY 4.0", "https://example.org")
    box = (("pl", (49.0, 52.0, 18.0, 20.0)),)
    write_raster(tmp_path / "second.tif", np.full((size, size), 236.0), left, top)
    monkeypatch.setitem(src.SOURCES, "test_second", src.Source(
        id="test_second", name="test second", description="second",
        nmt=src.FileLayer("Second terrain", str(tmp_path / "second.tif")), credits=(credit,)))
    near = np.full((size, size), np.nan)
    near[0:90, 110:200] = 241.0
    second = near + 1.0  # the second neighbour (two neighbours): it fills what the first leaves
    if case == "two neighbours":  # the first fills rows 70-80 of the gap; rows 30-70 (2800 m²) are left
        near[0:70, 110:200] = np.nan
    write_raster(tmp_path / "near.tif", near, left, top)
    write_raster(tmp_path / "near_s.tif", near + 4.0, left, top)
    write_raster(tmp_path / "near2.tif", second, left, top)
    write_raster(tmp_path / "near2_s.tif", second + 4.0, left, top)
    monkeypatch.setitem(src.SOURCES, "test_near2", src.Source(
        id="test_near2", name="test near two", description="near two", offline=box, credits=(credit,),
        nmt=src.FileLayer("Near two terrain", str(tmp_path / "near2.tif")),
        nmpt=src.FileLayer("Near two surface", str(tmp_path / "near2_s.tif"))))
    monkeypatch.setitem(src.SOURCES, "test_near", src.Source(
        id="test_near", name="test near", description="near", offline=box, credits=(credit,),
        nmt=src.FileLayer("Near terrain", str(tmp_path / "near.tif")),
        nmpt=src.FileLayer("Near surface", str(tmp_path / "near_s.tif"))))
    choose = src.choose_source  # _water_and_fallback's: the fallback set

    def chosen(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        if case == "no obstacles":
            source.obstacles = False
        if case == "two fallbacks":
            source.more_fallbacks = ("test_second",)
        if case == "neighbour":
            source.neighbours = ("test_near",)
        if case == "two neighbours":
            source.neighbours = ("test_near", "test_near2")
        return source, reason
    monkeypatch.setattr(src, "choose_source", chosen)
    area = _square(tmp_path / "square.geojson", left + 30, top - size + 30, left + size - 30, top - 30)
    params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                          water="off" if case == "no water" else "fill", fill_gaps="on", coastline="copernicus",
                          ortho="never", area=area, tile_size=100, resolution=1)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    plan = search.plan_search(params, paths, lambda kind, text: None)
    assert plan.tiles and len(plan.tiles) == 4
    assert bool(plan.obstacles) == (case != "no obstacles")
    return plan


STEP1_LEFT = {  # what the area's work folder holds after step 1: the grids a tile or the access mark reads
    "all": ["covered.npy", "filled.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"],
    "no obstacles": ["covered.npy", "filled.npy", "mask.npy", "nmpt.npy", "nmt.npy", "water.npy"],
    # the numbered masks go after their last reader (search.OWN_GRIDS): filled1.npy (the second fallback's pixels)
    # after the terrain sources, joined0.npy and joined1.npy (each neighbour's) after the neighbours' filling
    "two fallbacks": ["covered.npy", "filled.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"],
    "neighbour": ["covered.npy", "filled.npy", "joined.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"],
    "two neighbours": ["covered.npy", "filled.npy", "joined.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"],
    "no water": ["filled.npy", "mask.npy", "nmt.npy", "obstacles.npy"],
}


@pytest.mark.parametrize("threads", [1, 3])
@pytest.mark.parametrize("case", list(STEP1_LEFT))
def test_a_tiled_step_1_leaves_only_what_later_steps_read(tmp_path, monkeypatch, caplog, case, threads):
    """After the area's step 1 of a tiled search (prepare_data in strips with plan.tiles) the work folder holds none
    of step 1's own grids (search.OWN_GRIDS: a fallback's or neighbour's grids, the water body mask, the surface model
    where the obstacles' surface stands in for it), each removed after its last reader and none left for the
    fall-back at the end (it names what it finds: a view left open on Windows would show here), and every array of
    Data reads to its last row (a grid removed too early would fail here). Also with step 1's strips (16 rows: 15 of
    them) side by side on 3 threads: every removal comes after the pass that read the grid returned, its pool
    joined, without a collection. Every grid of Data and the terrain sources are those of the same step 1 that keeps
    its grids (a plan without tiles in strips: nothing removed), byte for byte: the numbered masks (filled1.npy,
    joined0.npy, joined1.npy) were made and read before they went."""
    import logging
    import search
    import sources as src
    caplog.set_level(logging.INFO, logger="search")
    plan = _step1_scene(tmp_path, monkeypatch, case)
    monkeypatch.setattr(src.filling, "STRIP_PX", 16 * 240)
    watch = _FolderWatch(monkeypatch, plan.paths.work)
    data = search.prepare_data(plan, strips=True, threads=threads)
    made = set(watch.ever())
    assert {"wbm.npy", "gap_nmt.npy", "nmpt.npy"} <= made  # made, then removed (nmpt.npy kept without the rule)
    assert ({"gap1_nmt.npy", "gap1_nmpt.npy"} <= made) == (case == "two fallbacks")
    assert ({"border0_nmt.npy", "border0_nmpt.npy"} <= made) == (case in ("neighbour", "two neighbours"))
    assert ("filled1.npy" in made) == (case == "two fallbacks")
    assert ({"joined0.npy"} <= made) == (case in ("neighbour", "two neighbours"))
    assert ("joined1.npy" in made) == (case == "two neighbours")
    assert sorted(watch.listing()) == STEP1_LEFT[case]
    assert not [r for r in caplog.records if "found at the end" in r.getMessage()]
    assert not search._remove_own_grids(plan.paths.work, surface_replaced=bool(plan.obstacles))
    for field in dataclasses.fields(data):
        array = getattr(data, field.name)
        if isinstance(array, np.ndarray):
            assert np.asarray(array[-1]).shape[0] == plan.grid.width, field.name
    assert data.filled.any() and (data.joined is not None) == (case in ("neighbour", "two neighbours"))
    if data.joined is not None:
        assert data.joined.any()
    work = tmp_path / "kept"
    os.makedirs(work)
    kept = search.prepare_data(dataclasses.replace(plan, tiles=None, paths=search.Paths(str(tmp_path), str(work))),
                               strips=True)
    for field in dataclasses.fields(data):
        array, other = getattr(data, field.name), getattr(kept, field.name)
        if isinstance(array, np.ndarray) or isinstance(other, np.ndarray):
            assert np.asarray(array).tobytes() == np.asarray(other).tobytes(), field.name
    assert data.terrain_sources == kept.terrain_sources and data.shore == kept.shore
    if case == "two fallbacks":
        assert [layer["role"] for layer in data.terrain_sources["layers"]].count("fallback") == 2
    if case == "two neighbours":
        assert sorted(os.path.basename(p) for p in glob.glob(str(work / "joined*.npy"))) == [
            "joined.npy", "joined0.npy", "joined1.npy"]  # both neighbours filled
    del data, kept


def test_the_fall_back_says_what_happened_to_a_grid_it_finds(tmp_path, caplog):
    """search._remove_own_grids at the end of a tiled step 1: an own grid still in the work folder is removed and the
    log says so after the attempt; one whose view is still held stays on Windows (filling.remove_grid swallows the
    error) and the log says it is left for the folder's removal. On Linux a file under an open view is removed (the
    view stays valid), so there both say "removed". Grids that are not step 1's own stay untouched."""
    import logging
    import search
    caplog.set_level(logging.INFO, logger="search")
    for name in ("gap_nmt.npy", "border0_nmpt.npy", "wbm.npy", "nmpt.npy", "nmt.npy", "filled1.npy", "joined0.npy"):
        np.save(tmp_path / name, np.zeros((4, 4), np.float32))
    held = np.load(tmp_path / "border0_nmpt.npy", mmap_mode="r")
    found = search._remove_own_grids(str(tmp_path), surface_replaced=True)
    assert found == ["border0_nmpt.npy", "filled1.npy", "gap_nmt.npy", "joined0.npy", "nmpt.npy", "wbm.npy"]
    lines = {r.getMessage().split(":")[1].split()[0]: r.getMessage() for r in caplog.records
             if "found at the end" in r.getMessage()}
    assert sorted(lines) == found
    stays = sys.platform == "win32"
    assert (tmp_path / "border0_nmpt.npy").exists() == stays
    assert lines["border0_nmpt.npy"].endswith("still held, left for the folder's removal" if stays else "removed")
    for name in ("gap_nmt.npy", "nmpt.npy", "wbm.npy", "filled1.npy", "joined0.npy"):
        assert not (tmp_path / name).exists() and lines[name].endswith(": removed"), name
    assert (tmp_path / "nmt.npy").exists()
    del held
    assert search._remove_own_grids(str(tmp_path), surface_replaced=False) == (["border0_nmpt.npy"] if stays else [])
    assert not (tmp_path / "border0_nmpt.npy").exists()


def test_one_grid_and_a_country_tile_keep_their_files(tmp_path, monkeypatch):
    """prepare_data without strips (one grid) and with strips for a plan without tiles (a country tile, a profile)
    keep step 1's grids in the folder as before: the fallback's, the water body mask, the surface model."""
    import search
    plan = _step1_scene(tmp_path, monkeypatch, "all")
    every = ["covered.npy", "filled.npy", "gap_nmpt.npy", "gap_nmt.npy", "nmpt.npy", "nmt.npy", "obstacles.npy",
             "water.npy", "wbm.npy"]
    for name, strips in (("one", False), ("country", True)):
        work = tmp_path / name
        os.makedirs(work)
        single = dataclasses.replace(plan, tiles=None, paths=search.Paths(str(tmp_path), str(work)))
        data = search.prepare_data(single, strips=strips)
        found = sorted(os.path.basename(p) for p in glob.glob(str(work / "*.npy")))
        assert found == (sorted(every + ["mask.npy"]) if strips else every), name
        del data


def test_a_resumed_tiled_search_builds_step_1_again(tmp_path, monkeypatch):
    """A tiled search stopped after its first tile and started again builds step 1 anew (nothing reads a grid an
    earlier step 1 removed) and saves the run of one unbroken search (_same_run), with the sea, a lake, gaps a
    fallback fills, a surface model and the access mark (_resume_scene's "water")."""
    import search
    params = _resume_scene(tmp_path, monkeypatch, "water")
    one = _tiled_search(params, tmp_path / "one")
    tile_data, calls = search._tile_data, []

    class Stopped(Exception):
        pass

    def stopping(*args, **kwargs):  # the second tile never starts
        calls.append(1)
        if len(calls) > 1:
            raise Stopped()
        return tile_data(*args, **kwargs)
    monkeypatch.setattr(search, "_tile_data", stopping)
    with pytest.raises(Stopped):
        _tiled_search(params, tmp_path / "resumed")
    monkeypatch.setattr(search, "_tile_data", tile_data)
    assert glob.glob(str(tmp_path / "resumed" / "runs" / "*" / "tiles" / "*"))  # the first tile is kept
    count = _StepCount(monkeypatch)
    _same_run(one, _tiled_search(params, tmp_path / "resumed"))
    assert count.steps == 1


MOSAICS = ("gap*_nmt.npy", "gap*_nmpt.npy", "border*_nmt.npy", "border*_nmpt.npy")  # the gap filling's input grids


def _grid_tif(path, grid, band):
    """A float32 GeoTIFF of band on the grid (NaN as nodata), for a local file layer."""
    with rio.open(path, "w", driver="GTiff", width=band.shape[1], height=band.shape[0], count=1, dtype="float32",
                  crs=grid.crs, nodata=-9999.0, transform=from_origin(grid.left, grid.top, grid.res, grid.res)) as dst:
        dst.write(np.where(np.isnan(band), -9999.0, band).astype(np.float32), 1)
    return str(path)


def _mosaics_in(folder) -> list:
    return sorted(os.path.basename(p) for pattern in MOSAICS for p in glob.glob(os.path.join(glob.escape(str(folder)),
                                                                                             pattern)))


def _gap_fill_run(monkeypatch, tmp, name, fill, rows, remove_mosaics):
    """fill(nmt, nmpt, work, rows, remove_mosaics) over copies of the scene's nmt.npy and nmpt.npy in their own work
    folder; (the grids and masks it leaves as bytes, its result, the layers credited, the mosaics listed after,
    {mosaic built: the mosaics in the folder when its build started})."""
    import sources as src
    work = tmp / name
    os.makedirs(work)
    nmt, nmpt = str(work / "nmt.npy"), str(work / "nmpt.npy")
    np.save(nmt, np.load(tmp / "nmt.npy"))
    np.save(nmpt, np.load(tmp / "nmpt.npy"))
    src.mosaic.used_data.clear()
    seen = {}
    prepare = src.filling.prepare_layer

    def watched(layer, grid, cache_dir, out_path, *args, **kwargs):
        seen[os.path.basename(out_path)] = _mosaics_in(work)
        return prepare(layer, grid, cache_dir, out_path, *args, **kwargs)
    monkeypatch.setattr(src.filling, "prepare_layer", watched)
    result = fill(nmt, nmpt, str(work), rows, remove_mosaics)
    monkeypatch.setattr(src.filling, "prepare_layer", prepare)
    credited = [entry["layer"] for entry in src.mosaic.used_data]
    grids = {os.path.basename(p): np.load(p).tobytes() for p in sorted(glob.glob(str(work / "*.npy")))
             if os.path.basename(p) not in _mosaics_in(work)}
    return grids, result, credited, _mosaics_in(work), seen


@pytest.fixture
def gap_scene(tmp_path):
    """A grid of 100 x 100 px of 10 m: terrain at 100 m and a surface at 105 m with gaps of both, of the terrain
    alone and of the surface alone; its 30 western columns without data (across a border)."""
    import grid as gd
    import sources as src
    grid = gd.make_grid((500000, 300000, 501000, 301000), 10, "EPSG:2180")
    terrain = np.full((grid.height, grid.width), 100.0, np.float32)
    surface = terrain + 5.0
    terrain[:, :30] = surface[:, :30] = np.nan
    terrain[35:45, 40:50] = surface[35:45, 40:50] = np.nan  # a gap of both (no fallback but the second has data)
    terrain[60:70, 60:70] = np.nan                            # a gap of the terrain
    surface[75:85, 50:80] = np.nan                            # a gap of the surface
    np.save(tmp_path / "nmt.npy", terrain)
    np.save(tmp_path / "nmpt.npy", surface)
    src.mosaic.used_data.clear()
    yield grid, tmp_path
    src.mosaic.used_data.clear()


def _file_source(tmp, grid, sid, terrain, surface=None, layer=None):
    """A source of local files with this terrain (and surface model), credited as the cached layers are."""
    import sources as src

    class _Credited(src.FileLayer):
        def used(self, grid, cache_dir):
            return {**super().used(grid, cache_dir), "credit": credit.as_dict()}
    credit = src.Credit(f"{sid} data", f"© {sid}", "CC BY 4.0", "https://example.org")
    kind = layer or _Credited
    nmt = kind(f"{sid} terrain", _grid_tif(tmp / f"{sid}_t.tif", grid, terrain))
    nmpt = None if surface is None else _Credited(f"{sid} surface", _grid_tif(tmp / f"{sid}_s.tif", grid, surface))
    return src.Source(id=sid, name=f"{sid} name", description=sid, nmt=nmt, nmpt=nmpt, credits=(credit,),
                      offline=(("pl", (49.0, 52.0, 18.0, 20.0)),))


@pytest.mark.parametrize("rows", [17, None])
def test_fallbacks_remove_their_grids_on_the_callers_word(gap_scene, monkeypatch, rows):
    """fill_gaps_chain in strips with remove_mosaics removes each fallback's grids (gap_*, and gap1_* of a second
    fallback) as soon as its pair is filled, before the next pair's mosaic is built, and leaves every grid, mask,
    count and credit as without it, byte for byte; without strips the flag changes nothing (no caller sets it)."""
    import sources as src
    grid, tmp = gap_scene
    size = (grid.height, grid.width)
    first_terrain, first_surface = np.full(size, 130.0, np.float32), np.full(size, 140.0, np.float32)
    first_terrain[35:45, 40:50] = first_surface[35:45, 40:50] = np.nan  # left to the second fallback
    first = _file_source(tmp, grid, "first", first_terrain, first_surface)
    second = _file_source(tmp, grid, "second", np.full(size, 120.0, np.float32))  # its terrain fills the surface too

    def chain(nmt, nmpt, work, rows, remove_mosaics):
        steps = []
        _, counts = src.fill_gaps_chain(nmt, nmpt, grid, [first, second], str(tmp / "cache"),
                                        os.path.join(work, "filled.npy"), rows=rows, steps=steps,
                                        remove_mosaics=remove_mosaics)
        return [(s.id, n) for s, n in counts], [os.path.basename(p) for p in steps]
    kept = _gap_fill_run(monkeypatch, tmp, "kept", chain, rows, False)
    gone = _gap_fill_run(monkeypatch, tmp, "gone", chain, rows, True)
    every = ["gap1_nmpt.npy", "gap1_nmt.npy", "gap_nmpt.npy", "gap_nmt.npy"]
    assert kept[3] == every  # without the flag: as today
    assert kept[1][0][0][1] > 0 and kept[1][0][1][1] > 0 and kept[1][1] == ["filled.npy", "filled1.npy"]
    assert gone[0] == kept[0] and gone[1] == kept[1] and gone[2] == kept[2]  # grids, masks, counts, credits
    assert sorted(gone[0]) == ["filled.npy", "filled1.npy", "nmpt.npy", "nmt.npy"]
    if rows is None:
        assert gone[3] == every
        return
    assert gone[3] == []
    # each removed before the next mosaic: nothing of the fallbacks' lies in the folder when one is built
    assert sorted(gone[4]) == every and all(found == [] for found in gone[4].values())
    assert kept[4]["gap1_nmpt.npy"] == ["gap1_nmt.npy", "gap_nmpt.npy", "gap_nmt.npy"]


@pytest.mark.parametrize("rows", [17, None])
def test_neighbours_remove_their_grids_on_the_callers_word(gap_scene, monkeypatch, rows):
    """fill_from_neighbours in strips with remove_mosaics removes each neighbour's grids (border<n>_*) once its pair
    is filled, and the grid of one whose fill failed after its mosaic was written once the last neighbour is done;
    every grid, mask, count and credit as without it, byte for byte. Without strips the flag changes nothing."""
    import sources as src
    grid, tmp = gap_scene
    size = (grid.height, grid.width)

    class _Broken(src.FileLayer):  # its mosaic is written, then its record fails (a fill failed midway)
        def used_entries(self, grid, cache_dir, wrote=None):
            raise RuntimeError("record lost")
    west = np.full(size, np.nan, np.float32)
    west[:, :30] = 120.0
    broken = _file_source(tmp, grid, "broken", west, layer=_Broken)
    near_terrain, near_surface = np.full(size, np.nan, np.float32), np.full(size, np.nan, np.float32)
    near_terrain[:, 15:30], near_surface[:, 15:30] = 110.0, 116.0
    near = _file_source(tmp, grid, "near", near_terrain, near_surface)
    far = _file_source(tmp, grid, "far", west.copy())

    def neighbours(nmt, nmpt, work, rows, remove_mosaics):
        joined, counts = src.filling.fill_from_neighbours(nmt, nmpt, grid, [broken, near, far], str(tmp / "cache"),
                                                          os.path.join(work, "joined.npy"), rows=rows,
                                                          remove_mosaics=remove_mosaics)
        return os.path.basename(joined), [(s.id, n) for s, n in counts]
    kept = _gap_fill_run(monkeypatch, tmp, "kept", neighbours, rows, False)
    gone = _gap_fill_run(monkeypatch, tmp, "gone", neighbours, rows, True)
    assert kept[3] == ["border0_nmt.npy", "border1_nmpt.npy", "border1_nmt.npy", "border2_nmt.npy"]
    assert kept[1][1][0][1] > 0 and kept[1][1][1][1] > 0 and [s for s, _ in kept[1][1]] == ["near", "far"]
    assert gone[0] == kept[0] and gone[1] == kept[1] and gone[2] == kept[2]
    if rows is None:  # no caller sets the flag without strips: every grid stays, as today
        assert gone[3] == kept[3] and gone[4] == kept[4]
        return
    assert gone[3] == []
    # near's grids gone before far's mosaic; the broken one's stayed until the end
    assert gone[4]["border2_nmt.npy"] == ["border0_nmt.npy"]
    assert kept[4]["border2_nmt.npy"] == ["border0_nmt.npy", "border1_nmpt.npy", "border1_nmt.npy"]


def test_neighbour_failing_inside_its_fill_leaves_no_grid(gap_scene, monkeypatch):
    """A neighbour whose fill fails inside _fill_rows (a RuntimeError after the first strip of its surface pair, the
    views of its mosaic, of both.npy and of its gap mask open in the failure's frames) loses its grids at the end of
    fill_from_neighbours all the same (its views closed once the error is handled), and the next neighbour fills as
    without the flag, byte for byte. Its temporaries both.npy and border0_surface_gaps.npy were left by such a failure
    before this change too and stay (they are not among the gap filling's grids): the listing names what is left."""
    import sources as src
    grid, tmp = gap_scene
    size = (grid.height, grid.width)
    west, west_surface = np.full(size, np.nan, np.float32), np.full(size, np.nan, np.float32)
    west[:, :30], west_surface[:, :30] = 120.0, 126.0
    broken = _file_source(tmp, grid, "broken", west, west_surface)
    after = _file_source(tmp, grid, "after", west + 1.0, west_surface + 2.0)
    real_fill, real_window = src.filling._fill_rows, src.filling._window_rows

    def failing_fill(target, other, gaps, res, label, *args, **kwargs):
        if "(broken name): surface" not in label:
            return real_fill(target, other, gaps, res, label, *args, **kwargs)
        calls = []

        def window_rows(*window_args):  # the second strip's read of the mosaic fails
            calls.append(1)
            if len(calls) > 1:
                raise RuntimeError("fill failed midway")
            return real_window(*window_args)
        monkeypatch.setattr(src.filling, "_window_rows", window_rows)
        try:
            return real_fill(target, other, gaps, res, label, *args, **kwargs)
        finally:
            monkeypatch.setattr(src.filling, "_window_rows", real_window)
    monkeypatch.setattr(src.filling, "_fill_rows", failing_fill)

    def neighbours(nmt, nmpt, work, rows, remove_mosaics):
        joined, counts = src.filling.fill_from_neighbours(nmt, nmpt, grid, [broken, after], str(tmp / "cache"),
                                                          os.path.join(work, "joined.npy"), rows=rows,
                                                          remove_mosaics=remove_mosaics)
        return joined and os.path.basename(joined), [(s.id, n) for s, n in counts]
    kept = _gap_fill_run(monkeypatch, tmp, "kept", neighbours, 17, False)
    gone = _gap_fill_run(monkeypatch, tmp, "gone", neighbours, 17, True)
    assert kept[1][1] == [("after", 0)]  # broken failed (its terrain filled before), after filled the surface
    assert np.isfinite(np.frombuffer(kept[0]["nmpt.npy"], np.float32).reshape(size)[50, :30]).all()
    assert kept[3] == ["border0_nmpt.npy", "border0_nmt.npy", "border1_nmpt.npy", "border1_nmt.npy"]  # as today
    assert gone[0] == kept[0] and gone[1] == kept[1] and gone[2] == kept[2]
    assert gone[3] == []  # the failed one's surface grid too, whose views the failure held
    # What else the failure leaves, with the flag or without: its surface pair's gap mask (both.npy, also left by
    # it, is made again and removed by the next neighbour's fill), and the neighbours' step masks joined<n>.npy
    left = sorted(os.path.basename(p) for p in glob.glob(str(tmp / "gone" / "*.npy")))
    assert left == ["border0_surface_gaps.npy", "joined0.npy", "joined1.npy", "nmpt.npy", "nmt.npy"]


def _old_fill_water_rows(elevation_path, surface_path, grid, wbm, sea_zone, out_path, sea_value, rows, bare_path,
                         threads=1):
    """sources.filling._fill_water_rows before the dry strips were left out (main d466347): the reference (one
    thread: threads, which fill_water always passes, is ignored)."""
    import math
    from scipy import ndimage
    from sources import filling as f

    elevation = np.load(elevation_path, mmap_mode="r+")
    surface = np.load(surface_path, mmap_mode="r+") if surface_path else None
    shape = elevation.shape
    f.progress.compute.start("filling sea and lakes", 3, unit="step")
    f.progress.compute.update(0, part="sea")
    water = f.new_mask(out_path, shape)
    lake_path = os.path.join(os.path.dirname(out_path), "lake.npy")
    lake = f.new_mask(lake_path, shape)
    n = max(1, math.ceil(f.SHORE_BUFFER / grid.res))
    size = 2 * n + 1
    sea_px = 0
    any_lake = False
    for r0, r1, h0, h1 in f.strips(shape[0], rows, n):
        empty = np.isnan(elevation[r0:r1])
        sea_fill = empty & np.asarray(sea_zone[r0:r1], dtype=bool)
        shore = np.asarray(wbm[h0:h1]) == f.LAKE
        if shore.any():
            shore = ndimage.maximum_filter1d(shore, size, axis=0, mode="constant", cval=0)[r0 - h0:r1 - h0]
            shore = ndimage.maximum_filter1d(shore, size, axis=1, mode="constant", cval=0)
            here = empty & shore & ~sea_fill
            if here.any():
                lake[r0:r1] = here
                any_lake = True
        del empty, shore
        if sea_fill.any():
            block = elevation[r0:r1]
            block[sea_fill] = 0.0
            if surface is not None:
                sblock = surface[r0:r1]
                sblock[sea_fill & np.isnan(sblock)] = 0.0
            water[r0:r1] = sea_fill
            sea_px += int(sea_fill.sum())
    f.progress.compute.update(1, part="lakes")
    if any_lake:
        labels = np.zeros(shape, np.int32)
        ndimage.label(lake, structure=np.ones((3, 3)), output=labels)
    del lake
    f.remove_grid(lake_path)
    f.progress.compute.update(1, part="levels")
    lake_px = 0
    for index, region in enumerate(ndimage.find_objects(labels) if any_lake else (), 1):
        if region is None:
            continue
        box_rows = slice(max(region[0].start - 1, 0), region[0].stop + 1)
        cols = slice(max(region[1].start - 1, 0), region[1].stop + 1)
        area = labels[box_rows, cols] == index
        empty = np.isnan(elevation[box_rows, cols]) | np.asarray(water[box_rows, cols])
        shore = ndimage.binary_dilation(area) & ~empty
        heights = elevation[box_rows, cols][shore]
        heights = heights[np.isfinite(heights)]
        if heights.size == 0:
            continue
        level = float(np.median(heights))
        block = elevation[box_rows, cols]
        block[area] = level
        if surface is not None:
            sblock = surface[box_rows, cols]
            sblock[area & np.isnan(sblock)] = level
        water[box_rows, cols] |= area
        lake_px += int(area.sum())
    labels = None
    bare = f.new_mask(bare_path, shape) if bare_path else None
    for r0, r1, _, _ in f.strips(shape[0], rows):
        if bare is not None:
            bare[r0:r1] = water[r0:r1]
        with_data = f.water_with_data(np.asarray(elevation[r0:r1]), wbm[r0:r1], sea_zone[r0:r1], sea_value)
        if with_data.any():
            water[r0:r1] |= with_data
    f.flush_grid(elevation)
    if surface is not None:
        f.flush_grid(surface)
    f.flush_grid(water)
    if bare is not None:
        f.flush_grid(bare)
    del water, bare
    f.progress.compute.update(1)
    km2 = lambda px: px * grid.res ** 2 / 1e6  # noqa: E731
    f.progress.compute.finish(f"sea {km2(sea_px):.2f} km², lakes {km2(lake_px):.2f} km²")
    return out_path


@pytest.mark.parametrize("scene", ["dry", "lake"])
def test_dry_tile_in_strips_as_before(tmp_path, monkeypatch, scene):
    """Step 1 in strips (prepare_data(strips=True), as country.TileWork counts a tile) gives what it gave
    before a lone water body mask tile of one category was left unreprojected (filling.constant_category)
    and the dry strips were left out of fill_water (the reference _old_fill_water_rows): every grid of
    Data, every file left in the work folder, the printed lines and the bars. "dry": no water and no gap,
    the water body mask a tile of 0 in WGS84 (both early-outs taken); "lake": a lake measured and one
    without data, a gap on land that a fallback fills (the mask is built, the strips far from the lakes
    are dry)."""
    import search
    import sources as src
    from params import SearchParams
    from rasterio.warp import transform_bounds
    from scipy import ndimage
    with rio.open(os.path.join(DATA, "zabi_kon_nmt.tif")) as s:
        terrain, left, top = s.read(1), s.bounds.left, s.bounds.top
    size = terrain.shape[0]
    fallback = (ndimage.uniform_filter(terrain, 5) + 1.5).astype(np.float32)
    if scene == "lake":
        terrain[330:360, 300:340] = np.nan  # a lake without data
        terrain[100:110, 150:170] = np.nan  # a gap on land: the fallback's
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "fallback.tif", fallback, left, top)
    west, south, east, north = transform_bounds("EPSG:2180", "EPSG:4326", left, top - size, left + size, top)
    pad = 40 / 3600  # the tile reaches 40 of its pixels beyond the clip
    origin = (west - pad, north + pad)
    shape = (int((north - south + 2 * pad) * 3600) + 1, int((east - west + 2 * pad) * 3600) + 1)
    water = np.zeros(shape, np.uint8)
    if scene == "lake":
        from pyproj import Transformer
        to_wgs84 = Transformer.from_crs("EPSG:2180", "EPSG:4326", always_xy=True)
        for (x, y), half in (((left + 320, top - 345), 1), ((left + 100, top - 450), 0)):  # without data, measured
            lon, lat = to_wgs84.transform(x, y)
            r, c = int((origin[1] - lat) * 3600), int((lon - origin[0]) * 3600)
            water[r - half:r + half + 1, c - half:c + half + 1] = src.LAKE
    with rio.open(tmp_path / "wbm.tif", "w", driver="GTiff", width=shape[1], height=shape[0], count=1, dtype="uint8",
                  crs="EPSG:4326", transform=from_origin(*origin, 1 / 3600, 1 / 3600)) as dst:
        dst.write(water, 1)

    class _WaterFile(src.FileLayer):  # the water body mask from a file: no tiles of the cache
        def tiles(self, grid):
            return []

        def files(self, grid, cache_dir):
            return [self.path]

    mask = _WaterFile("Water body mask file", str(tmp_path / "wbm.tif"))
    monkeypatch.setattr(src, "WATER_MASK", mask)
    monkeypatch.setattr(src.filling, "WATER_MASK", mask)
    monkeypatch.setitem(src.SOURCES, "test_fallback", src.Source(
        id="test_fallback", name="test fallback", description="fallback",
        nmt=src.FileLayer("Fallback terrain", str(tmp_path / "fallback.tif")),
        credits=(src.Credit("fallback", "© fallback", "CC BY 4.0", "https://example.org"),)))
    choose = src.choose_source

    def with_fallback(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        source.fallback = "test_fallback"
        return source, reason
    monkeypatch.setattr(src, "choose_source", with_fallback)
    for name, value in OFFLINE_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(src.filling, "STRIP_PX", 16 * 600)  # strips of 16 rows
    built = []
    build_mosaic = src.filling.build_mosaic
    monkeypatch.setattr(src.filling, "build_mosaic", lambda files, grid, out, label, **kw: built.append(label) or
                        build_mosaic(files, grid, out, label, **kw))
    params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), water="fill", fill_gaps="on",
                          coastline="copernicus", ortho="never", nmpt="off", northing=top - size / 2,
                          easting=left + size / 2, radius=260, resolution=1, prominence_span=20, drop_radius=20)
    fields = ("elevation", "surface", "water", "filled", "slope", "joined", "mask", "covered", "shore_kinds")

    def step1(mode):
        events, bars = [], []
        listener = lambda state: bars.append(dict(state)) if state.get("bar") else None  # noqa: E731
        work = tmp_path / mode / "work"
        os.makedirs(work)
        plan = search.plan_search(params, search.Paths(str(tmp_path / mode), str(work)),
                                  lambda kind, text: events.append((kind, str(text))))
        built.clear()
        search.progress.subscribe(listener)  # the bars' object search holds
        try:
            data = search.prepare_data(plan, statistics=False, shore="none", strips=True)
        finally:
            search.progress.unsubscribe(listener)
        grids = {f: None if getattr(data, f) is None else np.array(getattr(data, f)) for f in fields}
        assert data.terrain is None and data.tile_terrain is None and data.shore is None
        del data
        files = {}
        for path in sorted(glob.glob(str(work / "*"))):
            files[os.path.basename(path)] = np.load(path) if path.endswith(".npy") else open(path, "rb").read()
        return {"grids": grids, "files": files, "events": events, "bars": bars, "built": list(built)}

    now = step1("now")
    with monkeypatch.context() as m:
        m.setattr(src.filling, "constant_category", lambda files, grid: None)
        m.setattr(src.filling, "_fill_water_rows", _old_fill_water_rows)
        before = step1("before")
    for f in fields:
        a, b = now["grids"][f], before["grids"][f]
        assert (a is None) == (b is None), f
        if a is not None:
            assert a.dtype == b.dtype and np.array_equal(a, b, equal_nan=a.dtype.kind == "f"), f
    assert sorted(now["files"]) == sorted(before["files"])
    for name, a in now["files"].items():
        b = before["files"][name]
        assert np.array_equal(a, b, equal_nan=a.dtype.kind == "f") if isinstance(a, np.ndarray) else a == b, name
    assert now["events"] == before["events"] and now["bars"] == before["bars"]
    assert "water mask" in before["built"] and ("water mask" in now["built"]) == (scene == "lake")
    water, filled = now["grids"]["water"], now["grids"]["filled"]
    if scene == "dry":
        assert not water.any() and not filled.any() and not np.isnan(now["grids"]["elevation"]).any()
        assert not now["files"]["wbm.npy"].any()
    else:
        assert water.any() and filled.any() and not water[:150].any()  # the strips far from the lakes stay dry


def test_area_in_tiles_with_water_and_gaps(tmp_path, monkeypatch):
    """An area computed in tiles gives exactly the lines of one grid also with the sea and a lake
    filled and gaps on land filled from a fallback: step 1 runs once on the whole grid (the lake
    levels, the gap offsets and the border gaps are the area's), each tile takes its window."""
    import search
    import sources as src
    from params import SearchParams
    with rio.open(os.path.join(DATA, "zabi_kon_nmt.tif")) as s:
        terrain, left, top = s.read(1), s.bounds.left, s.bounds.top
    with rio.open(os.path.join(DATA, "zabi_kon_nmpt.tif")) as s:
        surface = s.read(1)
    from scipy import ndimage
    fallback = (ndimage.uniform_filter(terrain, 5) + 1.5).astype(np.float32)
    size = terrain.shape[0]
    terrain[:, :80] = surface[:, :80] = np.nan  # the sea in the west, without data
    terrain[200:260, 300:360] = surface[200:260, 300:360] = np.nan  # a lake
    terrain[400:430, 150:190] = surface[400:430, 150:190] = np.nan  # gaps on land
    terrain[290:310, 240:260] = surface[290:310, 240:260] = np.nan
    surface[100:140, 400:440] = np.nan  # a gap of the surface model only
    write_raster(tmp_path / "nmt.tif", terrain, left, top)
    write_raster(tmp_path / "nmpt.tif", surface, left, top)
    water = np.zeros((size, size), np.uint8)
    water[:, :85] = src.OCEAN
    water[195:265, 295:365] = src.LAKE
    _water_and_fallback(tmp_path, monkeypatch, water, fallback, left, top)
    area = _square(tmp_path / "square.geojson", left + 40, top - size + 60, left + size - 60, top - 40)
    runs = {}
    for name, tile_size in (("one", None), ("tiled", 150)):
        params = SearchParams(elevation_file=str(tmp_path / "nmt.tif"), surface_file=str(tmp_path / "nmpt.tif"),
                              area=area, max_length=150, water="fill", fill_gaps="on", coastline="copernicus",
                              ortho="never", tile_size=tile_size)
        paths = search.Paths(str(tmp_path / name), str(tmp_path / name / "work"))
        os.makedirs(paths.work)
        plan = search.plan_search(params, paths, lambda kind, text: None)
        assert bool(plan.tiles) == (tile_size is not None)
        lines, run = search.search_lines(plan)
        assert (lines.results.columns["water_m"] > 0).any() and (lines.results.columns["filled_m"] > 0).any()
        result = search.save_run(plan, lines, run)
        runs[name] = result.run["path"]
        if plan.tiles:
            assert not glob.glob(os.path.join(paths.work, "*.npy"))  # the area's grids are gone after the tiles
    read = lambda name, file: open(os.path.join(runs[name], file), "rb").read()  # noqa: E731
    assert clip_runs.export_text(runs["one"]) == clip_runs.export_text(runs["tiled"])
    # The store's rows come in the table's order (the tiles' one after another for a tiled run): the
    # same rows, and the profiles of the same lines (one of a group joining two tiles computed
    # again on its own grid may differ a little: not here); data.js and lines.js before store wave 4
    import linestore
    rows = {}
    for name in ("one", "tiled"):
        table = _store_table(runs[name]).drop_columns([n for n, _ in linestore.VIEW])  # the view's: by row index
        rows[name] = sorted(json.dumps(row) for row in table.to_pylist())
    assert rows["one"] == rows["tiled"]
    profiles = [sorted(json.dumps([line["anchors"], line["profile"]]) for line in _store_lines(runs[name]))
                for name in ("one", "tiled")]
    assert profiles[0] == profiles[1]
    one, tiled = (json.loads(read(name, "run.json")) for name in ("one", "tiled"))
    assert one["terrain"] == tiled["terrain"] and one["summary"]["lines"] == tiled["summary"]["lines"]
    assert len(glob.glob(os.path.join(runs["tiled"], "tiles", "*.table.pkl.gz"))) > 1
    # Where the land's terrain came from: the same counted once on the whole grid in strips; the two gaps
    # filled from the fallback, a small share (no warning), in the store's head too
    origins = one["terrain_sources"]
    assert origins == tiled["terrain_sources"] and 0 < origins["fallback_share"] < search.FALLBACK_WARN_SHARE
    assert [layer["role"] for layer in origins["layers"]] == ["source", "fallback"]
    assert _head(runs["tiled"])["terrain_sources"] == origins


def _fake_orthophoto(http_server, monkeypatch, folder: str = "fake/ortho/live"):
    """A service of tiles only (like SWISSIMAGE) on the test server, answering every tile with one
    JPEG, attached to the source of the local files; its requests are http_server.requests("/tiles/")."""
    import io

    from PIL import Image
    from http_server import Answer
    import sources as src
    out = io.BytesIO()
    Image.new("RGB", (256, 256), (120, 140, 90)).save(out, "JPEG")
    http_server.route("/tiles/", lambda request: Answer(200, out.getvalue(), {"Content-Type": "image/jpeg"}))
    service = src.OrthoService("Fake orthophoto", None, "", folder, "Fake imagery, CC BY 4.0",
                               base_url=http_server.url("/tiles/{z}/{x}/{y}.jpg"), base_max_zoom=19)
    choose = src.choose_source

    def with_ortho(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        source.ortho = service
        return source, reason
    monkeypatch.setattr(src, "choose_source", with_ortho)
    return service


def test_orthophoto_after_the_run(tmp_path, monkeypatch, http_server):
    """The orthophoto for offline use is a step after the run: save_run writes the run and the map
    without a request (the map names the cache folder and loads a tile online until it is there),
    orthophoto_lines picks one line per group by the detail rules, download_orthophoto fetches the
    tiles not cached yet into the cache and its index and leaves the run's files as they were;
    --ortho auto asks over CONFIRM_MINUTES, --ortho never and --no-html get nothing."""
    import dataclasses

    import area as ar
    import cache
    import orthophoto as ortho
    import search
    from params import SearchParams
    for name, value in OFFLINE_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")  # the test server, not through the dead proxy
    service = _fake_orthophoto(http_server, monkeypatch)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    values = dict(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), water="off", fill_gaps="off", nmpt="off",
                  northing=254608, easting=553966, radius=150)
    events = []
    plan = search.plan_search(SearchParams(ortho="always", **values), paths, lambda kind, text: events.append(text))
    lines = search.find_lines(plan, search.prepare_data(plan))
    result = search.save_run(plan, lines)
    assert not http_server.log  # nothing fetched for the run and its map
    folder = result.run["path"]
    read = lambda name: open(os.path.join(folder, name), "rb").read()  # noqa: E731
    files = {name: read(name) for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name))}
    data = _head(folder)
    assert data["ortho"]["cache"] == "../../cache/fake/ortho/live/wm256" and data["ortho"]["base"]["max_zoom"] == 19

    # One line per group, the best groups first: a circle every group, --ortho-detail or the
    # service's detail that many, an area without either ORTHO_DETAIL
    reps = lines.spot_groups.rep.tolist()
    spots = search.orthophoto_lines(plan, lines)
    assert len(spots) == len(reps) > 3
    assert spots[0] == {k: lines.results.row(reps[0])[k] for k in ("anchor1", "anchor2")}
    with_params = lambda **u: dataclasses.replace(plan, params=plan.params.model_copy(update=u))  # noqa: E731
    with_service = lambda **u: dataclasses.replace(  # noqa: E731
        plan, source=dataclasses.replace(plan.source, ortho=dataclasses.replace(service, **u)))
    assert search.orthophoto_lines(with_params(ortho_detail=2), lines) == spots[:2]
    assert search.orthophoto_lines(with_service(detail=3), lines) == spots[:3]
    assert search.orthophoto_lines(dataclasses.replace(with_service(detail=3), params=plan.params.model_copy(
        update={"ortho_detail": 1})), lines) == spots[:1]  # the option over the service
    monkeypatch.setattr(search, "ORTHO_DETAIL", 2)
    area = dataclasses.replace(plan, area=ar.Polygon(plan.area.shape_wgs84()))
    assert search.orthophoto_lines(area, lines) == spots[:2]

    # The download: the tiles of the overview and of the strips, not cached yet, into the cache
    tiles_folder = ortho.cache_folder(paths.cache, service)
    wanted = ortho.tiles_to_cache(spots, plan.area, 19)
    assert len(wanted) > 16 and all(z <= 19 for z, _, _ in wanted)
    assert search.download_orthophoto(plan, spots) == len(wanted) == len(http_server.requests("/tiles/"))
    assert all(os.path.exists(ortho.tile_path(tiles_folder, *t)) for t in wanted)
    assert cache.state(paths.cache, ortho.tile_path(tiles_folder, *sorted(wanted)[0])) == "ok"
    assert {name: read(name) for name in files} == files  # the run's files as they were
    said = [e for e in events if "Orthophoto" in e]
    assert said[0].startswith(f"Orthophoto for offline use: {len(wanted)} tiles to download (~")
    assert said[1].startswith(f"Orthophoto for offline use: {len(wanted)} of {len(wanted)} tiles saved (")
    assert search.download_orthophoto(plan, spots) == 0  # all cached now
    assert len(http_server.requests("/tiles/")) == len(wanted) and events[-1].startswith("Orthophoto for offline use: 0 tiles")

    # --ortho auto over CONFIRM_MINUTES asks; no means none, yes downloads (into another folder here)
    monkeypatch.setattr(search, "CONFIRM_MINUTES", 0)
    auto = dataclasses.replace(with_service(folder="fake/ortho2/live"), params=plan.params.model_copy(update={"ortho": "auto"}))
    asked = []

    def no(kind, text):
        asked.append(kind)
        return False
    assert search.download_orthophoto(auto, spots, no) == 0 and asked == ["ortho"]
    assert len(http_server.requests("/tiles/")) == len(wanted)
    assert search.download_orthophoto(auto, spots, lambda kind, text: True) == len(wanted)
    assert len(http_server.requests("/tiles/")) == 2 * len(wanted)
    # Nothing with --ortho never or --no-html: no message either
    events.clear()
    assert search.download_orthophoto(with_params(ortho="never"), spots) == 0
    assert search.download_orthophoto(with_params(no_html=True), spots) == 0
    assert not events and len(http_server.requests("/tiles/")) == 2 * len(wanted)


def test_orthophoto_tiles_per_strip():
    """tiles_to_cache tests each strip within its own bounding box (the union's box holds mostly
    empty tiles when the lines are spread out): exactly the tiles of the union of the strips, as
    the code of before 2026-11-02 found them (kept here as the reference), whatever the overlap."""
    import math
    import random

    from shapely.geometry import LineString, box
    from shapely.ops import unary_union
    from shapely.prepared import prep
    import area as ar
    import orthophoto as ortho

    def reference_tiles_in(area, zooms):
        tiles = set()
        prepared = prep(area)
        minx, miny, maxx, maxy = area.bounds
        for z in zooms:
            size = ortho._tile_size(z)
            for x in range(math.floor((minx + ortho._EARTH) / size), math.floor((maxx + ortho._EARTH) / size) + 1):
                for y in range(math.floor((ortho._EARTH - maxy) / size), math.floor((ortho._EARTH - miny) / size) + 1):
                    left, top = x * size - ortho._EARTH, ortho._EARTH - y * size
                    if prepared.intersects(box(left, top - size, left + size, top)):
                        tiles.add((z, x, y))
        return tiles

    def reference(lines, area, max_zoom):
        scale = 1 / math.cos(math.radians(area.center[0]))
        tiles = reference_tiles_in(area.shape_mercator(), ortho.OVERVIEW_ZOOMS)
        strips = [LineString([ortho._to_mercator.transform(line["anchor1"][1], line["anchor1"][0]),
                              ortho._to_mercator.transform(line["anchor2"][1], line["anchor2"][0])]
                             ).buffer(ortho.BUFFER_M * scale) for line in lines]
        if strips:
            tiles |= reference_tiles_in(unary_union(strips), range(ortho.DETAIL_ZOOMS[0], max_zoom + 1))
        return tiles

    lat, lon = 50.1559508, 19.7562722
    rnd = random.Random(7)

    def strips(n, spread):
        found = []
        for _ in range(n):
            a1 = (lat + rnd.uniform(-spread, spread) / 111000, lon + rnd.uniform(-spread, spread) / 71000)
            length, angle = rnd.uniform(30, 600), rnd.uniform(0, 2 * math.pi)
            found.append({"anchor1": a1, "anchor2": (a1[0] + length * math.sin(angle) / 111000,
                                                      a1[1] + length * math.cos(angle) / 71000)})
        return found
    circle = ar.Circle(lat, lon, 300)
    for lines, max_zoom in ((strips(5, 300), 21), (strips(30, 150), 21), (strips(3, 100), 19), ([], 21)):
        expected = reference(lines, circle, max_zoom)
        assert ortho.tiles_to_cache(lines, circle, max_zoom) == expected
        assert max(z for z, _, _ in expected) == (max_zoom if lines else 16)


def _funnel(tmp_path, monkeypatch, **values) -> dict:
    """search.Plan.funnel of a search in this process (offline, the lines not saved)."""
    for key, v in OFFLINE_ENV.items():
        monkeypatch.setenv(key, v)
    import search
    from params import SearchParams
    params = SearchParams(water="off", fill_gaps="off", **values)
    plan = search.plan_search(params, search.Paths(str(tmp_path), str(tmp_path / "work")), lambda kind, text: None)
    lines, _ = search.search_lines(plan)
    return {**plan.funnel, "found_lines": len(lines.results)}


def test_funnel_of_the_line_search(tmp_path, monkeypatch):
    """The counts of the line search (search.Plan.funnel, F19's job_funnel) are those printed for the
    Żabi Koń clip; a tiled area sums its tiles and gives the lines of one grid."""
    import jobs as jb
    funnel = _funnel(tmp_path / "clip", monkeypatch, elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"),
                     surface_file=os.path.join(DATA, "zabi_kon_nmpt.tif"), northing=254608, easting=553966,
                     radius=290)
    assert set(funnel) - {"found_lines"} == set(jb.FUNNEL_STEPS) - {"estimate"}  # the command line never samples
    assert {k: funnel[k] for k in ("grids", "anchors", "open", "checked", "lines")} == {
        "grids": 1, "anchors": ZABI_KON["anchors"], "open": ZABI_KON["open"], "checked": ZABI_KON["checked"],
        "lines": ZABI_KON["lines"]}
    assert funnel["lines"] == funnel["valid"] == funnel["found_lines"] and funnel["left_out"] == 0
    assert funnel["anchors"] >= funnel["anchors_kept"] >= funnel["open"] >= funnel["todo"]
    assert funnel["candidates"] >= funnel["checked"] >= funnel["found"] >= funnel["valid"]
    square = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                                  [19.7522, 50.1580], [19.7522, 50.1546]]]}
    path = tmp_path / "square.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": square}))
    area = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "area": str(path), "max_length": 150}
    one = _funnel(tmp_path / "one", monkeypatch, **area)
    tiled = _funnel(tmp_path / "tiled", monkeypatch, **area, tile_size=150)
    assert one["grids"] == 1 and tiled["grids"] > 1
    assert one["lines"] == tiled["lines"] == one["found_lines"] == tiled["found_lines"] > 0
    assert tiled["valid"] >= tiled["lines"]  # the tiles' overlaps find some lines twice


def test_run_of_a_circle_keeps_every_profile(tmp_path, monkeypatch):
    """search.save_run on the Żabi Koń clip (a circle: every line's profile kept, store U6), without and with the
    access mark: the run's files are the store's, map.html, ATTRIBUTION.txt and run.json; profiles.arrow has a
    profile of every line; the access mark's two columns are in the store and the CSV export with the option only.
    (Before store wave 4 the children of saving.py wrote the text files: their test went with them.)"""
    import dataclasses
    from datetime import datetime

    import linestore
    import search
    from params import SearchParams
    for name, value in OFFLINE_ENV.items():
        monkeypatch.setenv(name, value)
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    for access in (False, True):
        values = dict(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"),
                      surface_file=os.path.join(DATA, "zabi_kon_nmpt.tif"), water="off", fill_gaps="off",
                      northing=254608, easting=553966, radius=290, access=access)
        plan = search.plan_search(SearchParams(**values), paths, lambda kind, text: None)
        plan = dataclasses.replace(plan, index_runs=False)
        lines = search.find_lines(plan, search.prepare_data(plan))
        assert len(lines.results) == ZABI_KON["lines"] and len(lines.results.profiles) == ZABI_KON["lines"]
        folder = tmp_path / "runs" / f"clip-{access}"
        folder.mkdir(parents=True)
        result = search.save_run(plan, lines, {"id": "r", "path": str(folder), "created": datetime(2026, 11, 3, 12),
                                               "name": "clip"})
        assert result.map_path == str(folder / "map.html")
        assert set(os.listdir(folder)) == {"map.html", "run.json", "ATTRIBUTION.txt", "lines.arrow", "profiles.arrow"}
        stored, _ = linestore.read(str(folder))
        assert len(stored.profiles) == ZABI_KON["lines"]  # a circle: every line with its profile
        assert ("access1" in stored.columns) == access
        assert (b",access1,access2\r\n" in clip_runs.export_text(folder)[:1000]) == access


def test_terrain_fallback_warning(monkeypatch):
    """The warning terrain_fallback from FALLBACK_WARN_SHARE of the land filled from fallbacks, never below;
    nothing counted when nothing was filled."""
    from types import SimpleNamespace
    import search
    import sources as src
    from messages import Note
    shares = {"share": 0.0}

    def origins(*args, **kwargs):
        share = shares["share"]
        return {"land_km2": 1.0, "fallback_share": share, "regions": [], "totals": {},
                "layers": [{"role": "source", "name": "Fine 1 m", "resolution": 1.0, "share": 1 - share},
                           {"role": "fallback", "name": "Coarse 10 m", "resolution": 10.0, "share": share}]}
    monkeypatch.setattr(src.filling, "terrain_origins", origins)
    source = SimpleNamespace(name="Fine 1 m", nmt=SimpleNamespace(native_res=1.0), sea_fill=None)
    fallback = SimpleNamespace(name="Coarse 10 m", nmt=SimpleNamespace(native_res=10.0))
    for share, warned in ((0.0999, False), (0.10, True), (1.0, True)):
        events = []
        plan = SimpleNamespace(source=source, grid=None, emit=lambda kind, text: events.append((kind, text)))
        shares["share"] = share
        search._terrain_sources(plan, "nmt.npy", None, None, [], ["filled.npy"], [(fallback, 5)], None, None, None)
        notes = [text for kind, text in events if kind == "warning"]
        assert bool(notes) == warned, share
        if warned:
            assert isinstance(notes[0], Note) and notes[0].code == "terrain_fallback"
            assert notes[0].params == {"percent": round(100 * share), "source": "Fine 1 m", "fallback": "Coarse 10 m"}
        assert any(kind == "info" and text.startswith("Terrain of the search area's land: ") for kind, text in events)
    events = []
    plan = SimpleNamespace(source=source, grid=None, emit=lambda kind, text: events.append((kind, text)))
    assert search._terrain_sources(plan, "nmt.npy", None, None, [], ["filled.npy"], [(fallback, 0)],
                                   None, None, None) is None and not events


# Step 1's strips side by side on threads (docs/search-limits/spec.md 5.6): a tiled search's area only

STRIP_PASSES = (  # the strip passes of the water scene's step 1 (sources.filling, search._share_rows)
    "near_rows.<locals>.strip", "_fill_water_rows.<locals>.sea_strip", "_fill_water_rows.<locals>.data_strip",
    "_gaps_rows.<locals>.strip", "_fill_gaps_rows.<locals>.strip", "_fill_rows.<locals>.slopes",
    "_fill_rows.<locals>.rings", "_fill_rows.<locals>.fill", "_StripChunks.counts.<locals>.part",
    "fill_shore_from_surface.<locals>.strip", "shore_segments.<locals>.strip", "terrain_origins.<locals>.strip",
    "_share_rows.<locals>.<lambda>")


class _StripSpy:
    """filling.imap_strips and obstacles' blocks watched: every pass's (name, threads, strips) and the names of the
    threads the obstacles' blocks ran on."""

    def __init__(self, monkeypatch):
        import threading
        import obstacles
        import sources as src
        self.calls, self.blocks, lock = [], set(), threading.Lock()
        real, block = src.filling.imap_strips, obstacles._block

        def spy(fn, parts, threads=1):
            parts = list(parts)
            self.calls.append((fn.__qualname__, threads, len(parts)))
            return real(fn, parts, threads)

        def watched(*args):
            with lock:
                self.blocks.add(threading.current_thread().name)
            return block(*args)
        monkeypatch.setattr(src.filling, "imap_strips", spy)
        monkeypatch.setattr(obstacles, "_block", watched)

    def passes(self) -> dict:
        """{pass: (threads asked, most strips)}."""
        found = {}
        for name, threads, n in self.calls:
            asked, most = found.get(name, (set(), 0))
            found[name] = (asked | {threads}, max(most, n))
        return found


def _work_files(folder) -> dict:
    """Every file of a work folder (not its tiles' folders): name -> sha256."""
    import hashlib
    out = {}
    for path in sorted(glob.glob(os.path.join(glob.escape(str(folder)), "*"))):
        if os.path.isfile(path):
            with open(path, "rb") as f:
                out[os.path.basename(path)] = hashlib.sha256(f.read()).hexdigest()
    return out


@pytest.mark.parametrize("threads", [1, 2, 4, 7])
def test_a_tiled_search_of_several_strips_at_any_threads(tmp_path, monkeypatch, threads):
    """A tiled search whose step 1 runs in many strips (strips of 16 rows: about 38 of them), with the sea, a lake,
    gaps a fallback fills, a surface model, its shore faces and the access mark (_resume_scene's "water"), at 1, 2,
    4 and 7 threads (--threads, which search_lines hands to prepare_data through strip_threads): every file the work
    folder holds after step 1 and the CSV export are those of the search at one thread, byte for byte; every strip
    pass ran at that many threads over many strips (at 1: the plain loop) and the obstacles' blocks on their pool."""
    import obstacles
    import search
    import sources as src
    params = _resume_scene(tmp_path, monkeypatch, "water")
    monkeypatch.setattr(src.filling, "STRIP_PX", 16 * 600)  # strips of 16 rows
    monkeypatch.setattr(obstacles, "BLOCK_ROWS", 40)
    after_step1, prepare = {}, search.prepare_data

    def watched(plan, *args, **kwargs):
        data = prepare(plan, *args, **kwargs)
        if kwargs.get("strips"):
            after_step1[kwargs.get("threads")] = _work_files(plan.paths.work)
        return data
    monkeypatch.setattr(search, "prepare_data", watched)
    exports = {}
    for n in sorted({1, threads}):
        spy = _StripSpy(monkeypatch)
        run = _tiled_search(params.model_copy(update={"threads": n}), tmp_path / f"t{n}")
        exports[n] = clip_runs.export_text(run)
        passes = spy.passes()
        assert set(STRIP_PASSES) <= set(passes), sorted(set(STRIP_PASSES) - set(passes))
        assert all(asked == {n} for asked, _ in passes.values()), passes
        assert all(passes[name][1] > 20 for name in STRIP_PASSES if "data_strip" not in name), passes
        assert spy.blocks and all(name.startswith(obstacles.BLOCK_THREAD) == (n > 1) for name in spy.blocks), spy.blocks
    assert after_step1[threads] == after_step1[1]
    assert {"filled.npy", "mask.npy", "nmt.npy", "obstacles.npy", "water.npy"} <= set(after_step1[1])
    assert exports[threads] == exports[1] and exports[1].count(b"\n") > 20


def test_a_country_tile_and_one_grid_stay_on_one_thread(tmp_path, monkeypatch):
    """Only the area of a tiled search takes threads: one grid (search_lines of a plan without tiles, whatever
    --threads says), a plan without tiles in strips (a country tile, a profile, the warm-up's searches) and
    prepare_data asked for 7 threads on either open no pool, the filling's or the obstacles' (both fail here);
    the tiled search's area does (the stand-in pool's failure reaches the caller)."""
    import obstacles
    import search
    import sources as src

    class NoPool:
        def __init__(self, *args, **kwargs):
            raise AssertionError("a pool of step 1's strips was opened")
    monkeypatch.setattr(src.filling, "ThreadPoolExecutor", NoPool)
    monkeypatch.setattr(obstacles, "ThreadPoolExecutor", NoPool)
    plan = _step1_scene(tmp_path, monkeypatch, "neighbour")
    monkeypatch.setattr(src.filling, "STRIP_PX", 16 * 240)  # strips of 16 rows: 15 of them
    monkeypatch.setattr(obstacles, "BLOCK_ROWS", 40)
    for name, strips in (("one", False), ("country", True)):
        work = tmp_path / name
        os.makedirs(work)
        single = dataclasses.replace(plan, tiles=None, paths=search.Paths(str(tmp_path), str(work)))
        data = search.prepare_data(single, strips=strips, threads=7)
        assert data.filled.any() and data.joined.any() and data.water.any()
        del data
    params = plan.params.model_copy(update={"threads": 7, "tile_size": None, "area": None,
                                            "northing": 300000 - 120, "easting": 500000 + 120, "radius": 90})
    paths = search.Paths(str(tmp_path / "grid"), str(tmp_path / "grid" / "work"))
    os.makedirs(paths.work)
    one = search.plan_search(params, paths, lambda kind, text: None)
    assert not one.tiles
    lines, _ = search.search_lines(one)
    del lines
    with pytest.raises(AssertionError, match="a pool of step 1's strips was opened"):
        search.prepare_data(plan, strips=True, threads=2)


def _no_strip_pools(monkeypatch):
    """The pools of step 1's strips (sources.filling's) and of the obstacles' blocks fail when opened; strips of 8 rows
    of 240 px and blocks of 8 rows, so that any pass handed threads above 1 would open one."""
    import obstacles
    import sources as src

    class NoPool:
        def __init__(self, *args, **kwargs):
            raise AssertionError("a pool of step 1's strips was opened")
    monkeypatch.setattr(src.filling, "ThreadPoolExecutor", NoPool)
    monkeypatch.setattr(obstacles, "ThreadPoolExecutor", NoPool)
    monkeypatch.setattr(src.filling, "STRIP_PX", 8 * 240)
    monkeypatch.setattr(obstacles, "BLOCK_ROWS", 8)


def test_the_partner_zone_stays_on_one_thread(tmp_path, monkeypatch):
    """partner_zone (the partner mark of a tiled search's area and of a country tile) runs its near_rows at one
    thread, also inside a threaded step 1: with the strips' pool failing it gives near() less the outline, in
    strips of 1, 7 and 30 rows."""
    import sources as src
    _no_strip_pools(monkeypatch)
    mask = np.zeros((90, 70), bool)
    mask[20:60, 15:50] = True
    expected = src.near(mask, 12.0, 2.0) & ~mask
    assert expected.any()
    for rows in (1, 7, 30):
        out = np.lib.format.open_memmap(str(tmp_path / f"zone{rows}.npy"), mode="w+", dtype=bool, shape=mask.shape)
        got = src.filling.partner_zone(mask, 12.0, 2.0, out, rows)
        assert got is out and np.array_equal(np.asarray(got), expected), rows
        del got, out


def test_the_warm_up_stays_on_one_thread(tmp_path, monkeypatch):
    """warmup.run (the worker's warm-up: its searches' step 1, with a surface model and so the obstacles' blocks)
    opens no pool of step 1's strips or of the obstacles' blocks (both fail here), with strips and blocks of 8 rows."""
    import warmup
    _no_strip_pools(monkeypatch)
    warmup.run(str(tmp_path / "warm"))


def test_only_the_area_of_a_tiled_search_asks_for_threads():
    """Every call of prepare_data in the repository's modules (search.py: one grid, the area, profile_of_line, the 3D
    view's patch, canopy and reach; country.py: a country tile, whose Data count_tile reads; warmup.py: the warm-up's
    searches; and every other module and tool) passes no threads but search_lines' call for the area of a tiled
    search, so each of them runs step 1 at one thread whatever prepare_data's gate (the test above) would allow."""
    import ast
    asking, calls = [], 0
    for path in sorted(glob.glob(os.path.join(REPO, "*.py")) + glob.glob(os.path.join(REPO, "tools", "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) == "prepare_data":
                calls += 1
                if any(k.arg == "threads" for k in node.keywords) or len(node.args) > 5:
                    owner = [f.name for f in functions if f.lineno <= node.lineno <= f.end_lineno][-1]
                    asking.append((os.path.basename(path), owner, ast.unparse(node)))
    assert calls >= 8, calls
    assert asking == [("search.py", "search_lines",
                       "prepare_data(plan, strips=True, threads=strip_threads(plan.params))")], asking
    # near_rows: only prepare_data's two calls (the sea zone) hand it threads; partner_zone's call none
    near, asking = 0, []
    for path in sorted(glob.glob(os.path.join(REPO, "*.py")) + glob.glob(os.path.join(REPO, "sources", "*.py"))
                       + glob.glob(os.path.join(REPO, "tools", "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", None)) == "near_rows":
                near += 1
                owner = [f.name for f in functions if f.lineno <= node.lineno <= f.end_lineno][-1]
                if any(k.arg == "threads" for k in node.keywords) or len(node.args) > 5:
                    asking.append((os.path.basename(path), owner))
    assert near >= 3, near
    assert asking == [("search.py", "prepare_data"), ("search.py", "prepare_data")], asking


STRIP_GUARD_KERNEL = "linesearch._covered_pixels"  # a kernel of test_same_lines.KERNELS, started on a strip thread


def test_a_tiled_step_1_of_several_strips_under_the_kernel_guard(tmp_path, monkeypatch):
    """B3's guard (tests/test_same_lines.py: every kernel of KERNELS refuses a thread that is not the search's) over
    a whole tiled search whose step 1 runs in many strips at 3 threads: no breach, the strip passes and the
    obstacles' blocks ran on their pools, and the search's kernels ran (on its own thread). The guard has teeth
    for a strip thread: a kernel started inside a strip's function is refused, named by filling.STRIP_THREAD."""
    import importlib
    import threading
    import obstacles
    import search
    import sources as src
    import test_same_lines as guard
    breaches, own, wrapped = [], threading.current_thread(), {}
    for name in guard.KERNELS:
        module_name, _, attribute = name.partition(".")
        module = importlib.import_module(module_name)
        wrapped[name] = guard._NotBehind(name, getattr(module, attribute), breaches, own)
        monkeypatch.setattr(module, attribute, wrapped[name])
    params = _resume_scene(tmp_path, monkeypatch, "water").model_copy(update={"threads": 3})
    monkeypatch.setattr(src.filling, "STRIP_PX", 16 * 600)
    monkeypatch.setattr(obstacles, "BLOCK_ROWS", 40)
    spy = _StripSpy(monkeypatch)
    _tiled_search(params, tmp_path / "guarded")
    assert breaches == [], breaches
    passes = spy.passes()
    assert set(STRIP_PASSES) <= set(passes) and all(asked == {3} for asked, _ in passes.values()), passes
    assert spy.blocks and all(name.startswith(obstacles.BLOCK_THREAD) for name in spy.blocks), spy.blocks
    for name in ("linesearch._pairs", "linesearch._evaluate", "terrain._window", "access._walk"):
        assert wrapped[name].calls or wrapped[name].pool_calls, name
    module_name, _, attribute = STRIP_GUARD_KERNEL.partition(".")
    kernel = getattr(importlib.import_module(module_name), attribute)
    with pytest.raises(AssertionError, match=f"{STRIP_GUARD_KERNEL} was called on the thread '{src.filling.STRIP_THREAD}_"):
        list(src.filling.imap_strips(lambda part: kernel(), range(4), 3))
    assert breaches and breaches[0] == (STRIP_GUARD_KERNEL, breaches[0][1])
    assert breaches[0][1].startswith(src.filling.STRIP_THREAD + "_"), breaches


WORKQUEUE_STRIPS = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
from pathlib import Path
from _pytest.monkeypatch import MonkeyPatch
import numba
import obstacles, search
import sources as src
import test_offline as t
mp = MonkeyPatch()
params = t._resume_scene(Path(sys.argv[2]), mp, "water").model_copy(update={"threads": int(sys.argv[3])})
src.filling.STRIP_PX = 16 * 600
obstacles.BLOCK_ROWS = 40
spy = t._StripSpy(mp)
run = t._tiled_search(params, Path(sys.argv[2]) / "run")
passes = spy.passes()
assert numba.threading_layer() == "workqueue", numba.threading_layer()
assert set(t.STRIP_PASSES) <= set(passes), sorted(passes)
assert all(asked == {int(sys.argv[3])} for asked, _ in passes.values()), passes
with open(os.path.join(sys.argv[2], "lines.csv"), "wb") as f:
    f.write(t.clip_runs.export_text(run))
print("ok workqueue", numba.get_num_threads(), len(spy.calls), sorted(spy.blocks)[:1])
"""


def test_a_tiled_search_of_many_strips_under_workqueue(tmp_path):
    """The strip threads start no numba kernel with a parallel region (under numba's workqueue layer, the layer of
    the repository's image, a second thread entering one ends the process; it does not raise): a whole tiled
    search whose step 1 runs in about 38 strips at 7 threads (the access mark's blocks and the pair search after
    it), in a process of its own with that layer forced and 7 numba threads: exit code 0, the layer really
    workqueue, every strip pass at 7 threads, and the CSV export that of the same search at one thread on the
    default layer, byte for byte."""
    env = {**os.environ, **OFFLINE_ENV, "NUMBA_THREADING_LAYER": "workqueue", "NUMBA_NUM_THREADS": "7",
           "PYTHONIOENCODING": "utf-8"}
    (tmp_path / "wq").mkdir()
    result = subprocess.run([sys.executable, "-c", WORKQUEUE_STRIPS, REPO, str(tmp_path / "wq"), "7"],
                            cwd=os.path.join(REPO, "tests"), capture_output=True, text=True, encoding="utf-8",
                            timeout=900, env=env)
    assert result.returncode == 0 and "ok workqueue 7" in result.stdout, (result.returncode, result.stdout[-2000:],
                                                                           result.stderr[-4000:])
    env = {**os.environ, **OFFLINE_ENV, "PYTHONIOENCODING": "utf-8"}
    env.pop("NUMBA_THREADING_LAYER", None)
    (tmp_path / "one").mkdir()
    script = WORKQUEUE_STRIPS.replace('assert numba.threading_layer() == "workqueue", numba.threading_layer()\n', "")
    result = subprocess.run([sys.executable, "-c", script, REPO, str(tmp_path / "one"), "1"],
                            cwd=os.path.join(REPO, "tests"), capture_output=True, text=True, encoding="utf-8",
                            timeout=900, env=env)
    assert result.returncode == 0, (result.stdout[-2000:], result.stderr[-4000:])
    csv = [(tmp_path / name / "lines.csv").read_bytes() for name in ("wq", "one")]
    assert csv[0] == csv[1] and csv[0].count(b"\n") > 20
