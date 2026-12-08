"""The country driver (country.py, docs/country-precompute/contract.md, section 3): a small country
of the Żabi Koń clip reprojected to EPSG:8353 (negative coordinates), offline. Its cube equals the
counts of one grid, whether counted at once, resumed or by two worker processes; a tile failing
once is retried, twice it is failed; a partial cube needs --partial."""

import glob
import json
import os
import sqlite3
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
DATA = os.path.join(REPO, "tests", "data")
CLIP = os.path.join(DATA, "zabi_kon_nmt.tif")
OFFLINE_ENV = {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
               "FINDALINE_PROGRESS": "text"}
SQUARE = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                              [19.7522, 50.1580], [19.7522, 50.1546]]]}
# Testland: the clip west of the tower's meridian (tests/test_border_study.py's BORDER_LON), so its lines from the
# tower to the rocks west of it cross the border; the clip's own data east of it are the partners (partner 7), and
# a strip west of it (the clip reprojected to EPSG:8353 reaches beyond the outline's west edge)
WEST = {"type": "Polygon", "coordinates": [[[19.7505, 50.1530], [19.7561, 50.1530], [19.7561, 50.1595],
                                            [19.7505, 50.1595], [19.7505, 50.1530]]]}
ID = "testland"


def _krovak_clip(folder) -> str:
    """The clip reprojected to EPSG:8353 (S-JTSK [JTSK03] / Krovak East North), 1 m."""
    import rasterio as rio
    from rasterio.warp import Resampling, calculate_default_transform, reproject
    out = os.path.join(folder, "clip_8353.tif")
    with rio.open(CLIP) as src:
        transform, width, height = calculate_default_transform(src.crs, "EPSG:8353", src.width, src.height,
                                                               *src.bounds, resolution=1.0)
        profile = src.profile.copy()
        profile.update(crs="EPSG:8353", transform=transform, width=width, height=height, nodata=np.nan,
                       dtype="float32")
        with rio.open(out, "w", **profile) as dst:
            reproject(rio.band(src, 1), rio.band(dst, 1), src_nodata=src.nodata, dst_nodata=np.nan,
                      resampling=Resampling.bilinear)
    return out


@pytest.fixture(scope="module", autouse=True)
def no_backoff():
    """No backoff pauses between the retries of sources.net._get: a country run asks GLO-30 for the relief
    (country._set_weights) through the dead proxy, fails as offline and keeps its tiles in their order; the
    same requests fail the same way with the same warning, only the pauses go (103 s of this file and
    test_band_study.py together, 2026-11-13). Module-scoped
    and autouse so the module fixtures (`full`) run under it too; no test here counts net's sleeps or times
    a retry (a test that does patches `_sleep` itself: its patch is undone to this one)."""
    from sources import net
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(net, "_sleep", lambda attempt: None)
        yield


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    """The offline environment (also of the worker processes) and the test country's config: bands S
    and M in the layer, C a control band of S's [60, 150)."""
    saved = {k: os.environ.get(k) for k in OFFLINE_ENV}
    os.environ.update(OFFLINE_ENV)
    base = tmp_path_factory.mktemp("country")
    area = base / "square.geojson"
    area.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": WEST}))
    config = {"id": ID, "name": "Testland", "source": "files", "area": str(area),
              "bands": [{"name": "S", "lengths": [30, 150], "resolution": 1.0, "model": "formula",
                         "slope_threshold": 45, "core_m": 200, "layer": True},
                        {"name": "M", "lengths": [150, 300], "resolution": 2.0, "model": "sag",
                         "slope_threshold": 45, "core_m": 400, "layer": True},
                        {"name": "C", "lengths": [60, 150], "resolution": 2.0, "model": "formula",
                         "slope_threshold": 45, "core_m": 400, "layer": False}],
              # the fall zone of 3 m (the default until 2026-11-14): the M band's lines across the border
              "tension": [[30, 2.5], [300, 6.0]], "rig": {"webbing_weight": 41.0, "stretch": 2.1, "fall_zone": 3.0},
              "options": {"nmpt": "off", "water": "off", "coastline": "copernicus", "fill_gaps": "off",
                          "elevation_file": _krovak_clip(str(base))}}
    yield {"base": base, "config": config}
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _data_dir(env, name: str) -> str:
    """A data folder with the test country's country.json (its config only)."""
    data = env["base"] / name
    folder = data / "countries" / ID
    folder.mkdir(parents=True)
    (folder / "country.json").write_text(json.dumps({"config": env["config"]}))
    return str(data)


def _country(*args) -> int:
    import country
    return country.main(list(args))


def _cube(data: str) -> dict:
    out = _cube_folder(os.path.join(data, "countries", ID, "cube"))
    assert len(out) == 8
    return out


def _manifest(data: str):
    db = sqlite3.connect(os.path.join(data, "countries", ID, "manifest.sqlite"))
    try:
        return db.execute("SELECT band, name, status, attempts, error FROM tiles ORDER BY rowid").fetchall()
    finally:
        db.close()


def _assert_same_cube(a: dict, b: dict):
    assert sorted(a) == sorted(b)
    for name in a:
        assert np.array_equal(a[name], b[name]), name


@pytest.fixture(scope="module")
def full(env):
    """A whole run in this process, and the counts of one grid per layer band (count_tile with
    core=None and a TileCounter over the band's whole grid, with the partner anchors beyond the
    outline as a border tile has them: the square lies inside the clip) built into a cube."""
    import dataclasses
    import country
    import countcube
    import search
    data = _data_dir(env, "full")
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--yes") == 0
    folder = os.path.join(data, "countries", ID)
    with open(os.path.join(folder, "country.json"), encoding="utf-8") as f:
        state = json.load(f)
    c = country.Country.from_config(state["config"])
    reference = os.path.join(env["base"], "reference")
    tiles = []
    for band in c.bands:
        if not band.layer:
            continue
        plan = dataclasses.replace(country.band_plan(c, band, folder, data), partners=float(band.lengths[1]))
        os.makedirs(plan.paths.work, exist_ok=True)
        counter = countcube.TileCounter(plan.grid, tuple(state["origin"]), None, band.lengths, False)
        search.count_tile(plan, search.prepare_data(plan), None, counter, country.tension_table(c, band, plan))
        path = os.path.join(reference, f"{band.name}.npz")
        os.makedirs(reference, exist_ok=True)
        countcube.save_tile(path, counter.result(), {})
        tiles.append(path)
    countcube.build(tiles, os.path.join(reference, "cube"), {"origin": state["origin"], "crs": state["crs"]})
    return {"data": data, "state": state, "reference": _cube_folder(os.path.join(reference, "cube"))}


def _cube_folder(folder: str) -> dict:
    """The arrays of a cube folder (those of the build folder its cube.json names), by file name."""
    import countcube
    arrays = countcube.arrays_folder(folder)
    return {name: np.load(os.path.join(arrays, name)) for name in os.listdir(arrays) if name.endswith(".npy")}


def test_cube_equals_one_grid(env, full):
    """The cube of the tiles equals the counts of one grid, in a CRS of negative coordinates, with
    at least 2 x 2 tiles, the lines across the border too; cube.json as the contract gives it."""
    import country
    import countcube
    data, state = full["data"], full["state"]
    assert state["crs"] == "EPSG:8353" and state["cube_version"] == countcube.VERSION
    # the origin in cells of the global lattice (cube v2): south-west of the outline by its longest line
    west, south = state["bounds_wgs84"][:2]
    assert all(isinstance(v, int) and v % 8 == 0 for v in state["origin"])
    assert 0 < west * 120 - state["origin"][0] < 8 + 2 and 0 < south * 120 - state["origin"][1] < 8 + 2
    rows = _manifest(data)
    assert sum(r[0] == "S" for r in rows) >= 4 and sum(r[0] == "M" for r in rows) >= 2
    assert all(r[2] == "done" for r in rows)
    assert all(r[1].startswith("E-") and "_N-" in r[1] for r in rows)
    cube = _cube(data)
    _assert_same_cube(cube, full["reference"])
    folder = os.path.join(data, "countries", ID)
    with open(os.path.join(folder, "cube", "cube.json"), encoding="utf-8") as f:
        info = json.load(f)
    assert info["totals"]["lines"] > 100 and info["totals"]["spots"] > 10
    assert info["partial"] is False and info["dsm"] is False and info["water"] is False and info["study"] is False
    assert info["config"] == state["hash"] and info["origin"] == state["origin"]
    # across the border (the file's own data beyond the outline, partner 7): owned lines (a partner east of the
    # outline) and the partner's (one west of it), no neighbour of an elevation file, the profile's sha256, the
    # notes on the borders
    border = info["totals"]["border"]
    assert border["lines"]["owned"] > 0 and border["lines"]["partner"] > 0 and border["spots"]["owned"] > 0
    assert border["lines"]["owned"] + border["lines"]["partner"] < info["totals"]["lines"]
    assert info["neighbours"] == [] and info["profile"] == country.Country.from_config(state["config"]).profile.sha256
    # an elevation file has no declared neighbour: a neighbours.geojson without features (nothing fetched), its
    # sha256 in cube.json and in every border tile's meta, every partner 7
    with open(os.path.join(folder, country.NEIGHBOURS_FILE), encoding="utf-8") as f:
        assert json.load(f)["features"] == []
    neighbours_sha = country._sha256_file(os.path.join(folder, country.NEIGHBOURS_FILE))
    assert info["neighbours_sha256"] == state["neighbours_sha256"] == neighbours_sha
    assert any(n.startswith("Lines across the border are counted too") for n in info["notes"])
    # the square lies in Poland, far from its borders: no hard border (Poland is its own, not a neighbour)
    assert not any(n.startswith("No data of the neighbours") for n in info["notes"])
    keys = countcube.unpack_keys(countcube.Cube(os.path.join(folder, "cube")).array("lines", 1)[:, :2])
    assert set(keys["partner"][keys["border"] > 0].tolist()) == {7} and not keys["partner"][keys["border"] == 0].any()
    assert [b["name"] for b in info["bands"]] == ["S", "M", "C"] and [b["layer"] for b in info["bands"]] == \
        [True, True, False]
    m = info["bands"][1]
    assert m["done"] == m["tiles"] and m["seconds"] > 0
    assert m["params"] == {"source": "files", "min_length": 150, "max_length": 300, "resolution": 2.0,
                           "model": "sag", "slope_threshold": 45, "nmpt": "off", "water": "off",
                           "coastline": "copernicus", "fill_gaps": "off", "pretension": 6.0, "stretch": 2.1,
                           "webbing_weight": 41.0, "fall_zone": 3.0}
    assert os.path.exists(os.path.join(folder, "cube", "area.geojson"))
    # every tile's meta: the config, the origin, the counts, the data used
    import countcube
    path = os.path.join(folder, "tiles", "S", rows[0][1] + ".npz")
    counts, meta = countcube.load_tile(path)
    assert meta["config"] == state["hash"] and meta["origin"] == state["origin"] and meta["band"] == "S"
    assert meta["profile"] == info["profile"] and meta["partners"] == 150.0  # a border tile of S (30-150 m)
    assert meta["neighbours_sha256"] == info["neighbours_sha256"]
    assert meta["lines"] == counts.lines and meta["spots"] == len(counts.spot_ids) and "dropped" in meta
    assert meta["seconds"]["count"] >= 0 and meta["threads"] >= 1 and meta["data"] and "peak_memory" in meta
    # its data entries as a run's, with the record of the data read (C2, "Keep them": a local file's size and time)
    import cache
    assert meta["data"] and all(list(e) == ["layer", "file", "identity"] for e in meta["data"])
    assert all(e["identity"] == cache.file_identity(e["file"]) for e in meta["data"])
    # its profile (`country profile`): seconds and CPU per stage, the counter, the memory, the file reads
    assert "finding anchors" in meta["stages"] and all(len(v) == 2 for v in meta["stages"].values())
    assert meta["memory"]["rss"] > 0 and meta["memory"]["private"] > 0 and meta["cpu_seconds"] > 0
    assert len(meta["sink"]) == 2 and meta["io"]["read"] >= 0 and meta["threads_max"] >= meta["threads"]


def test_status_and_compare(env, full, capsys):
    """status shows the bands; compare writes compare.json of the control band against S's part."""
    data = full["data"]
    capsys.readouterr()
    assert _country("status", ID, "--data-dir", data) == 0
    out = capsys.readouterr().out
    assert "Testland" in out and "Cube built" in out
    assert _country("compare", ID, "--data-dir", data, "--control", "C", "--against", "S") == 0
    with open(os.path.join(data, "countries", ID, "compare.json"), encoding="utf-8") as f:
        result = json.load(f)
    assert result["lengths"] == [60, 150] and result["lines"]["control"] > 0 and result["lines"]["against"] > 0
    assert set(result["cells"]) == {"1", "4"} and result["seconds"]["control"] > 0
    capsys.readouterr()
    assert _country("profile", ID, "--data-dir", data) == 0
    out = capsys.readouterr().out
    assert "Band S:" in out and "finding anchors" in out and "memory of a tile" in out


def _keys_named(value, name: str) -> list:
    """The paths of every key `name` in a JSON value."""
    found, stack = [], [((), value)]
    while stack:
        path, item = stack.pop()
        if isinstance(item, dict):
            found += [path + (name,)] if name in item else []
            stack += [(path + (k,), v) for k, v in item.items()]
        elif isinstance(item, list):
            stack += [(path + (k,), v) for k, v in enumerate(item)]
    return found


def test_no_record_leaves_the_tiles(env, full, capsys, monkeypatch):
    """The tiles' records keep `identity` (C2), and nothing built from them carries it: _credits (the same credits
    as from the entries without it; the merge keeps a path's one checksum met in two tiles), cube.json,
    country.json, compare.json and every other JSON file of the country's folder but the tiles, the text of
    `country status`, `compare` and `profile`, and what the web app serves of a country (Countries.listing)."""
    import country
    import countcube
    import runs
    import search
    import sources as src
    import web
    data = full["data"]
    folder = os.path.join(data, "countries", ID)
    tiles = sorted(glob.glob(os.path.join(folder, "tiles", "*", "*.npz")))
    metas = [countcube.load_tile(p)[1] for p in tiles]
    assert all(_keys_named(m["data"], "identity") for m in metas)
    plain = [{**m, "data": runs.without_identity(m["data"])} for m in metas]
    assert country._credits(metas, "osm:Testland", 2026) == country._credits(plain, "osm:Testland", 2026)
    assert not _keys_named(country._credits(metas, "osm:Testland", 2026), "identity")
    a, b = "a" * 64, "b" * 64  # canned tiles of a cached layer: one path in two tiles, one checksum
    entries = [{"layer": "L", "folder": "f", "files": 2, "paths": ["f/1", "f/2"], "identity": {"sha256": [a, b]},
                "credit": {"data": "L"}},
               {"layer": "L", "folder": "f", "files": 1, "paths": ["f/2"], "identity": {"sha256": [b]},
                "credit": {"data": "L"}}]
    monkeypatch.setattr(src, "used_data", list(entries))
    monkeypatch.setattr(src.mosaic, "used_data", src.used_data)
    assert search._merged_data()[0]["identity"] == {"sha256": [a, b]}
    assert country._credits([{"data": entries[:1]}, {"data": entries[1:]}], "files", 2026) == [{"data": "L"}]
    capsys.readouterr()
    assert _country("status", ID, "--data-dir", data) == 0
    assert _country("compare", ID, "--data-dir", data, "--control", "C", "--against", "S") == 0
    assert _country("profile", ID, "--data-dir", data) == 0
    assert "identity" not in capsys.readouterr().out
    written = [p for p in glob.glob(os.path.join(folder, "**", "*.json"), recursive=True)]
    assert {os.path.basename(p) for p in written} >= {"cube.json", "country.json", "compare.json"}
    for path in written:
        with open(path, encoding="utf-8") as f:
            assert "identity" not in f.read(), path
    for path in glob.glob(os.path.join(folder, "**", "*.geojson"), recursive=True):
        with open(path, encoding="utf-8") as f:
            assert "identity" not in f.read(), path
    listing = web.Countries(data).listing()
    assert listing and not _keys_named(listing, "identity")


def test_resume(env, full):
    """--max-tiles 1, then the rest: the same cube."""
    data = _data_dir(env, "resume")
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S,M", "--max-tiles", "1",
                    "--yes") == 0
    rows = _manifest(data)
    assert [r[2] for r in rows].count("done") == 1
    assert not os.path.exists(os.path.join(data, "countries", ID, "cube", "cube.json"))
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S,M", "--yes") == 0
    _assert_same_cube(_cube(data), full["reference"])


def test_only_a_cubes_first_start_renews(env, monkeypatch):
    """The index is asked again (country._renew, sources/renewal.py) before the cube's first tile only: a run that
    resumes does not renew (one cube, one state of the data), --redo starts the cube anew and does; --max-tiles 0
    (nothing will be counted) does not."""
    import country
    calls = []
    monkeypatch.setattr(country, "_renew", lambda c, plans, folder, state, say: calls.append(sorted(plans)))
    data = _data_dir(env, "renewal")
    run = ["run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--yes"]
    assert _country(*run, "--max-tiles", "1") == 0
    assert calls == [["C", "M", "S"]]
    assert _country(*run, "--max-tiles", "1") == 0
    assert len(calls) == 1
    assert _country(*run, "--max-tiles", "0", "--redo") == 0
    assert len(calls) == 1
    assert _country(*run, "--max-tiles", "1", "--redo") == 0
    assert len(calls) == 2


def test_a_cube_renews_after_its_start_question(env, monkeypatch):
    """The user's answer of 2026-11-23 ("After "yes""): the renewal comes after the "Start?" question and before the
    prefetch; a "no" asks nothing and writes no index_renewed; the line next to the estimate says the index is asked
    again after the start; with --yes it renews where the question would have been answered."""
    import country
    from sources import renewal
    events = []
    monkeypatch.setattr(renewal, "renewing", lambda layers: [layer for layer in layers if layer is not None])
    monkeypatch.setattr(renewal, "renew", lambda layers, grid, cache_dir, say, asked: (
        events.append("renew"), renewal.Renewal(asked=1))[1])
    prefetch = country._prefetch
    monkeypatch.setattr(country, "_prefetch", lambda *a, **k: (events.append("prefetch"), prefetch(*a, **k))[1])
    data = _data_dir(env, "after-yes")
    folder = os.path.join(data, "countries", ID)
    answer = {"yes": False}

    def ask(question):
        with open(os.path.join(folder, "logs", "run.log"), encoding="utf-8") as f:
            said = f.read()
        events.append("question" if "after the start the index is asked again" in said else "question, no line")
        return answer["yes"]
    monkeypatch.setattr(country, "_ask", ask)
    run = ["run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--max-tiles", "1"]
    assert _country(*run) == 1
    assert events == ["question"]
    with open(os.path.join(folder, "country.json"), encoding="utf-8") as f:
        assert "index_renewed" not in json.load(f)
    answer["yes"] = True
    events.clear()
    assert _country(*run) == 0
    assert events[0] == "question" and events[-1] == "prefetch" and set(events[1:-1]) == {"renew"}
    with open(os.path.join(folder, "country.json"), encoding="utf-8") as f:
        assert json.load(f)["index_renewed"]["renewals"]
    events.clear()
    monkeypatch.setattr(country, "_ask", lambda question: events.append("asked") or True)
    assert _country(*run, "--yes", "--redo") == 0
    assert events[-1] == "prefetch" and set(events[:-1]) == {"renew"}


def test_a_lower_member_fails_a_tile_and_a_retry_counts_it(env, full, monkeypatch):
    """The user's "Fail, and add a retry" (spec-b2.md A4; the scope review's M2-3) through the tile's own path:
    TileWork.count sets Plan.lower_fails, search hands download_layers lower_not_read, and a stack's lower member
    that cannot be read (here a stand-in calling it, as _lower_phase does) raises LowerNotRead: every tile of the
    band fails twice, none done. --retry-failed declined at "Start?" leaves them pending with no attempt and is still
    no first start: the run that counts them renews nothing (the renewal asked once, at the first start), and the
    cube is the full run's."""
    import types
    import country
    import sources as src
    calls = []
    monkeypatch.setattr(country, "_renew", lambda c, plans, folder, state, say: calls.append(sorted(plans)))
    real = src.download_layers
    member = types.SimpleNamespace(description="Test OPR")

    def unreadable(*args, on_lower=None, **kwargs):
        if on_lower is not None:
            on_lower(member, ["its index answered HTTP 500 (simulated)"])
        return real(*args, on_lower=on_lower, **kwargs)
    monkeypatch.setattr(src, "download_layers", unreadable)
    data = _data_dir(env, "lower-fails")
    run = ["run", ID, "--data-dir", data, "--processes", "0", "--bands", "S,M"]
    assert _country(*run, "--yes") == 1
    rows = [r for r in _manifest(data) if r[0] in ("S", "M")]
    assert rows and all(r[2] == "failed" and r[3] == 2 and "Test OPR could not be read (" in r[4] for r in rows)
    monkeypatch.setattr(src, "download_layers", real)
    monkeypatch.setattr(country, "_ask", lambda question: False)
    assert _country(*run, "--retry-failed") == 1  # declined at "Start?"
    assert all(r[2] == "pending" and r[3] == 0 for r in _manifest(data) if r[0] in ("S", "M"))
    assert _country(*run, "--retry-failed", "--yes") == 0
    assert all(r[2] == "done" for r in _manifest(data) if r[0] in ("S", "M"))
    assert calls == [["C", "M", "S"]]
    _assert_same_cube(_cube(data), full["reference"])


def test_two_processes(env, full):
    """Two worker processes: the same cube, each with its log."""
    data = _data_dir(env, "two")
    assert _country("run", ID, "--data-dir", data, "--processes", "2", "--bands", "S,M", "--yes") == 0
    _assert_same_cube(_cube(data), full["reference"])
    logs = os.path.join(data, "countries", ID, "logs")
    assert {"run.log", "worker-0.log", "worker-1.log"} <= set(os.listdir(logs))
    timelines = [n for n in os.listdir(logs) if n.startswith("samples-") and n.endswith(".csv")]
    assert len(timelines) == 1
    with open(os.path.join(logs, timelines[0]), encoding="utf-8") as f:
        rows = f.read().splitlines()
    assert rows[0].startswith("time,seconds,machine_cpu_pct,") and len(rows) >= 3  # the start and the end
    db = sqlite3.connect(os.path.join(data, "countries", ID, "manifest.sqlite"))
    try:
        workers = {r[0] for r in db.execute("SELECT worker FROM tiles WHERE band IN ('S', 'M')")}
        control = {r[0] for r in db.execute("SELECT status FROM tiles WHERE band = 'C'")}
    finally:
        db.close()
    assert workers and workers <= {"slot-0", "slot-1"} and control == {"pending"}


def test_timeline_counts_the_process_tree(tmp_path):
    """The run's timeline counts each worker's process tree: on Windows a venv's python.exe only
    starts the interpreter as its child, so the worker's own process holds a few MB and no CPU."""
    import subprocess
    import time
    import psutil
    import country
    script = tmp_path / "busy.py"
    script.write_text("import subprocess, sys, time\n"
                      "if sys.argv[1:] == ['child']:\n"
                      "    held = b'x' * 300_000_000\n"
                      "    end = time.time() + 60\n"
                      "    while time.time() < end:\n"
                      "        pass\n"
                      "else:\n"
                      "    subprocess.run([sys.executable, __file__, 'child'])\n", encoding="utf-8")
    os.makedirs(tmp_path / "logs")
    m = country.Manifest(str(tmp_path))
    worker = subprocess.Popen([sys.executable, str(script)])
    try:
        deadline = time.monotonic() + 60
        while sum(p.memory_info().rss for p in psutil.Process(worker.pid).children(recursive=True)) < 3e8:
            assert time.monotonic() < deadline, "the child never held its 300 MB"
            time.sleep(0.2)
        samples = country._RunSamples(str(tmp_path))
        samples.sample([worker.pid], m)
        time.sleep(1)
        samples.sample([worker.pid], m)
        with open(samples.path, encoding="utf-8") as f:
            header, *rows = f.read().splitlines()
        last = dict(zip(header.split(","), rows[-1].split(",")))
        assert last["workers"] == "1" and float(last["workers_cores"]) > 0
        assert float(last["workers_rss_gib"]) >= 0.27 and float(last["workers_private_gib"]) >= 0.27
    finally:
        m.close()
        try:
            tree = psutil.Process(worker.pid)
            tree = [tree] + tree.children(recursive=True)
        except psutil.Error:
            tree = []
        for process in tree:
            try:
                process.kill()
            except psutil.Error:
                pass
        worker.wait(30)


def test_failing_tiles(env, full, monkeypatch, capsys):
    """A tile failing once is counted again; failing twice it is failed, status shows it, and build
    refuses the partial cube without --partial."""
    import search
    data = _data_dir(env, "failing")
    original = search.count_tile
    failures = {"left": 1, "core": None}

    def flaky(plan, tile_data, core, sink, sag_table=None):
        if failures["core"] is None:
            failures["core"] = core
        if core == failures["core"] and failures["left"]:
            failures["left"] -= 1
            raise RuntimeError("a test failure")
        return original(plan, tile_data, core, sink, sag_table)

    monkeypatch.setattr(search, "count_tile", flaky)
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--yes") == 0
    rows = [r for r in _manifest(data) if r[0] == "S"]
    assert all(r[2] == "done" for r in rows) and rows[0][3] == 2 and all(r[3] == 1 for r in rows[1:])

    data = _data_dir(env, "failed")
    failures.update(left=10, core=None)
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--yes") == 1
    rows = [r for r in _manifest(data) if r[0] == "S"]
    assert rows[0][2] == "failed" and rows[0][3] == 2 and "a test failure" in rows[0][4]
    assert all(r[2] == "done" for r in rows[1:])
    capsys.readouterr()
    assert _country("status", ID, "--data-dir", data) == 0
    out = capsys.readouterr().out
    assert "failed" in out and "a test failure" in out and rows[0][1] in out
    assert _country("build", ID, "--data-dir", data) == 1
    assert "--partial" in capsys.readouterr().out
    assert not os.path.exists(os.path.join(data, "countries", ID, "cube", "cube.json"))
    assert _country("build", ID, "--data-dir", data, "--partial") == 0
    with open(os.path.join(data, "countries", ID, "cube", "cube.json"), encoding="utf-8") as f:
        info = json.load(f)
    assert info["partial"] is True and any("Partial" in n for n in info["notes"])


def test_worker_count(monkeypatch):
    """The processes of a run from the measured memory of a count (WORKER_BASE plus
    COUNT_PIXEL_BYTES per pixel of the largest tile, COUNT_SURFACE_PIXEL_BYTES with a surface model), at
    most the physical cores, at least one; with a surface model every tile of Slovakia's two profiles of
    round 5 under its budget (the largest private peak of each band, its tiles' pixels: wave 19's A3)."""
    import country
    monkeypatch.setattr(country.psutil, "cpu_count", lambda logical=True: 24 if logical else 12)
    per = country.WORKER_BASE + country.COUNT_PIXEL_BYTES * 38_500_000
    assert country.worker_count(38_500_000, 10 * 2 ** 30) == (6, per)  # Slovakia's S tiles, 10 GiB free
    assert country.worker_count(38_500_000, 100 * 2 ** 30)[0] == 12
    assert country.worker_count(38_500_000, 2 ** 30)[0] == 1
    surface = country.WORKER_BASE + country.COUNT_SURFACE_PIXEL_BYTES * 38_500_000
    assert country.worker_count(38_500_000, 10 * 2 ** 30, surface=True) == (4, surface)
    measured = {"lead S": (38_489_616, 1_849_704_448), "lead M": (39_740_416, 1_551_441_920),
                "lead L1": (23_736_384, 1_486_688_256), "lead L2": (37_503_376, 1_434_279_936),
                "user S": (57_820_816, 3_130_118_144), "user M": (68_956_416, 2_413_436_928),
                "user L": (47_224_384, 1_368_125_440)}  # the pixels of the band's largest tile, its largest peak (B)
    for band, (px, peak) in measured.items():
        assert country.worker_count(px, 2 ** 40, surface=True)[1] > peak, band
    assert country.worker_count(57_820_816, 2 ** 40)[1] < 3_130_118_144  # 32 B/px left it over


def test_worker_env_keeps_blas_to_one_thread(monkeypatch):
    """A worker process runs numpy's BLAS on one thread (OpenBLAS commits buffers per thread at
    import: 0.76 GiB on 24 logical cores, never used by a count), whatever the caller's setting."""
    import country
    monkeypatch.setenv("OPENBLAS_NUM_THREADS", "24")
    env = country._worker_env()
    assert env["OPENBLAS_NUM_THREADS"] == "1" and env["MKL_NUM_THREADS"] == "1"
    assert env["FINDALINE_PROGRESS"] == "text" and env["PYTHONIOENCODING"] == "utf-8"


def test_worker_env_lets_openmp_threads_sleep(monkeypatch):
    """A worker's OpenMP threads wait passively after a parallel region (numba's spinning threads took
    cores from the other workers), unless the caller's environment says otherwise."""
    import country
    monkeypatch.delenv("OMP_WAIT_POLICY", raising=False)
    assert country._worker_env()["OMP_WAIT_POLICY"] == "PASSIVE"
    monkeypatch.setenv("OMP_WAIT_POLICY", "ACTIVE")
    assert country._worker_env()["OMP_WAIT_POLICY"] == "ACTIVE"


def test_worker_env_dumps_a_fatal_error(monkeypatch):
    """A worker that dies of a fatal error (a heap corruption, 0xC0000374) writes its Python stack into its
    log: faulthandler on, unless the caller's environment sets it."""
    import country
    monkeypatch.delenv("PYTHONFAULTHANDLER", raising=False)
    assert country._worker_env()["PYTHONFAULTHANDLER"] == "1"


def test_config_hash_follows_the_obstacle_rule(monkeypatch):
    """The hash of the configuration, its profile's sha256 and the outline's; with the surface model
    another obstacle rule gives another hash, so its tiles are counted again."""
    import hashlib
    import country
    import obstacles
    config = {"id": "x", "options": {"nmpt": "off"}}
    value = {"config": config, "profile": country.PROFILE.sha256, "area_sha256": "a"}
    assert country.config_hash(config, "a") == hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()
    marked = {"id": "x", "options": {"nmpt": "mark"}}
    first = country.config_hash(marked, "a")
    assert first != country.config_hash({"id": "x", "options": {"nmpt": "off"}}, "a")
    monkeypatch.setattr(obstacles, "RULE", {"radius": 3, "min_height": 1.0})
    assert country.config_hash(marked, "a") != first


def test_border_notes(tmp_path):
    """cube.json's notes on the borders: a country's name none of its neighbours (the page #layer writes a
    sentence per neighbour of "neighbours" itself) and list the borders no neighbour's source covers (the
    coverage map's outline of Slovakia: Hungary and Ukraine, never Slovakia itself) by the countries'
    English names, two joined by "and", more by commas and "and"; a source without countries (an elevation
    file) counts the country holding its outline as its own; a study area keeps its sentence."""
    import country
    with open(country.SHAPES, encoding="utf-8") as f:
        sk = next(ft for ft in json.load(f)["features"] if ft["properties"]["id"] == "sk")
    (tmp_path / "area.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": sk["geometry"]}))
    slovakia = country.Country(id="slovakia", name="Slovakia", source="slovakia", area="osm:Slovensko")
    notes = country._border_notes(slovakia, str(tmp_path))
    assert len(notes) == 2 and notes[0].startswith("Lines across the border are counted too: one anchor in Slovakia")
    assert not any(name in notes[0] for name in ("poland", "austria", "czechia", "Neighbours"))
    assert notes[1] == ("No data of the neighbours across the border with Hungary and Ukraine (no source here): "
                        "lines cross it only where Slovakia's own data reach beyond the border."), notes
    files = country.Country(id="testland", name="Testland", source="files", area="x")
    assert country._hard_borders(files, str(tmp_path)) == ["AT", "CZ", "HU", "PL", "UA"]
    assert country._names_text(["HU"]) == "Hungary"
    assert country._names_text(["UA", "AT", "HU"]) == "Austria, Hungary and Ukraine"
    assert country._names_text(["HU", "XX"]) == "Hungary and XX"  # a code without a name as it is
    # the odd names of tzdata's table replaced by the page's (Intl.DisplayNames): every one a code of the table
    assert country._names_text(["GB", "CZ", "TR"]) == "Czechia, Türkiye and United Kingdom"
    from importlib import resources
    table = resources.files("tzdata").joinpath("zoneinfo", "iso3166.tab").read_text(encoding="utf-8")
    codes = {line.split("\t")[0] for line in table.splitlines() if line and not line.startswith("#")}
    assert set(country.COUNTRY_NAMES) <= codes
    assert all(country._country_names()[code] == name for code, name in country.COUNTRY_NAMES.items())
    study = country.Country(id="sk-part", name="Part", source="slovakia", area="osm:Slovensko",
                            options={"within": "48.5,19,49,19.5"})
    assert country._border_notes(study, str(tmp_path)) == ["Only lines with both anchors inside Part are counted."]


def test_outline_within_a_box(tmp_path):
    """The option "within" clips the outline of the area spec to its box (S,W,N,E)."""
    import country
    from shapely.geometry import shape
    area = tmp_path / "square.geojson"
    area.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": SQUARE}))
    c = country.Country(id="boxed", name="Boxed", source="files", area=str(area), bands=(), tension=(),
                        options={"within": "50.1500,19.7500,50.1600,19.7556"})
    country._write_outline(c, str(tmp_path), str(tmp_path))
    with open(tmp_path / "area.geojson", encoding="utf-8") as f:
        bounds = shape(json.load(f)["geometry"]).bounds
    assert bounds == pytest.approx((19.7522, 50.1546, 19.7556, 50.1580))


def _box(west, south, east, north):
    return {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]]}


def _area(tmp_path, name, geometry, within=None):
    """An area set up in the data folder tmp_path: its country.json and area.geojson."""
    folder = tmp_path / "countries" / name
    folder.mkdir(parents=True)
    options = {"within": within} if within else {}
    (folder / "country.json").write_text(json.dumps({"config": {"id": name, "options": options}}))
    (folder / "area.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": geometry}))
    return folder


def _named(tmp_path, name, geometry, **options):
    import country
    path = tmp_path / f"{name}.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": geometry}))
    return country.Country(id=name, name=name.title(), source="files", area=str(path), bands=(), tension=(), options=options)


def _outline(folder):
    with open(folder / "area.geojson", encoding="utf-8") as f:
        return json.load(f)


def test_outline_less_the_countries_before(tmp_path):
    """A point of the map is one country's: an outline loses what the countries set up before it hold, and names them.
    A shared border cuts nothing (the file's geometry as the area spec's), a study area neither cuts nor is cut, and an
    area wholly inside a country is refused."""
    import country
    from shapely.geometry import shape
    _area(tmp_path, "first", _box(19.0, 49.0, 19.1, 49.1))
    _area(tmp_path, "part", _box(19.3, 49.0, 19.4, 49.1), within="49.0,19.3,49.1,19.4")  # a study area of "next"
    said = []

    def write(c):
        folder = tmp_path / "countries" / c.id
        folder.mkdir(exist_ok=True)
        country._write_outline(c, str(folder), str(tmp_path), said.append)
        return _outline(folder)

    over = write(_named(tmp_path, "next", _box(19.05, 49.0, 19.5, 49.1)))
    assert shape(over["geometry"]).equals(shape(_box(19.1, 49.0, 19.5, 49.1)))  # the study area left alone
    assert over["properties"]["less"] == ["first"] and len(said) == 1 and "belong to first" in said[0]
    said.clear()
    beside = _box(19.1, 49.1, 19.2, 49.2)  # touches "first" at a corner and "next" along a side
    alone = write(_named(tmp_path, "beside", beside))
    assert alone["geometry"]["coordinates"] == [[list(p) for p in beside["coordinates"][0]]] or \
        shape(alone["geometry"]).equals(shape(beside))
    assert "less" not in alone["properties"] and not said
    study = _named(tmp_path, "study", _box(19.0, 49.0, 19.1, 49.1), within="49.02,19.02,49.08,19.08")
    assert study.study and shape(write(study)["geometry"]).equals(shape(_box(19.02, 49.02, 19.08, 49.08)))
    with pytest.raises(country.CountryError, match="lies inside first"):
        write(_named(tmp_path, "inner", _box(19.01, 49.01, 19.02, 49.02)))


def test_outline_asked_whole(tmp_path, monkeypatch):
    """The layer's outline of an osm: area is never simplified (osm.search(whole=True)); a search's is, as before."""
    import country
    import osm
    asked = []

    def search(name, cache_dir, whole=False):
        asked.append((name, whole))
        return {"name": name, "geojson": _box(19.0, 49.0, 19.1, 49.1)}
    monkeypatch.setattr(osm, "search", search)
    folder = tmp_path / "countries" / "named"
    folder.mkdir(parents=True)
    c = country.Country(id="named", name="Named", source="files", area="osm:Named", bands=(), tension=())
    country._write_outline(c, str(folder), str(tmp_path))
    assert asked == [("Named", True)]
    import area as ar
    ar.from_spec("osm:Named", 0.0, None, str(tmp_path))
    assert asked[-1] == ("Named", False)


def test_overlaps_said(tmp_path):
    """`country run` says which other areas an outline overlaps: a warning for two countries (only outlines set up
    before the partition can), a plain line for a study area, nothing for a shared border or an area without
    country.json."""
    import country
    first = _area(tmp_path, "first", _box(19.0, 49.0, 19.1, 49.1))
    _area(tmp_path, "over", _box(19.05, 49.0, 19.2, 49.1))
    _area(tmp_path, "part", _box(19.02, 49.02, 19.04, 49.04), within="49.02,19.02,49.04,19.04")
    _area(tmp_path, "beside", _box(19.2, 49.0, 19.3, 49.1))
    stray = tmp_path / "countries" / "stray"
    stray.mkdir()
    (stray / "area.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": _box(19.0, 49.0, 19.1, 49.1)}))
    said = []
    c = country.Country(id="first", name="First", source="files", area="x", bands=(), tension=())
    country._say_overlaps(c, str(first), str(tmp_path), said.append)
    assert len(said) == 2, said
    assert said[0].startswith("WARNING: first and over overlap by") and "twice" in said[0]
    assert said[1].startswith("first and part overlap by") and "study area" in said[1]


def _tile(name, core):
    import types
    return types.SimpleNamespace(name=name, core=core)


def test_heaviest_tiles_first(tmp_path):
    """A manifest of schema v1 gets the column of the weights; a run claims the tiles under the
    most lines of the tiles done already first (_weights: the cores that overlap, not those that
    only touch), the others after them in their order; _weights counts the tiles under no done
    tile (whose work is unknown)."""
    import cache
    import country
    db = sqlite3.connect(tmp_path / "manifest.sqlite")
    cache.migrate(db, country.MIGRATIONS[:1])
    db.execute("INSERT INTO tiles (band, name, core) VALUES ('A', 'a1', '[0, 0, 10, 10]')")
    db.commit()
    db.close()
    m = country.Manifest(str(tmp_path))
    try:
        assert "weight" in [r[1] for r in m.db.execute("PRAGMA table_info(tiles)")]
        m.add_tiles("B", [_tile("b2", (20, 0, 40, 20)), _tile("b1", (0, 0, 20, 20)), _tile("b3", (0, 20, 20, 40))])
        # nothing done yet: every tile unknown
        assert country._weights(m, ["B"]) == ({("B", "b2"): 0.0, ("B", "b1"): 0.0, ("B", "b3"): 0.0}, 3)
        m.add_tiles("A", [_tile("a2", (10, 0, 20, 10)), _tile("a3", (0, 10, 10, 20))])
        m.db.execute("UPDATE tiles SET status = 'done', lines = CASE name WHEN 'a1' THEN 5 WHEN 'a2' THEN 100 "
                     "ELSE 0 END WHERE band = 'A'")
        weights, unknown = country._weights(m, ["B"])
        assert weights == {("B", "b2"): 0.0, ("B", "b1"): 105.0, ("B", "b3"): 0.0}
        assert unknown == 2  # b2 and b3 only touch a2 and a3; b1 lies under a1 and a2 (and a3 of 0 lines)
        m.set_weights(weights)
        m.set_run(["B"], None, 2)
        assert [m.claim("w", 24)[1] for _ in range(3)] == ["b1", "b2", "b3"] and m.claim("w", 24) is None
    finally:
        m.close()


def _relief_country(tmp_path):
    """A manifest of two bands in UTM 34N over a synthetic GLO-30 tile (N48E019, a 50° slope in its
    eastern quarter, from 19.75°), the outline the tile's middle (19.2-19.9°, 48.2-48.8°), and the
    plans _set_weights reads (one band's: the outline, the CRS, the cache)."""
    import math
    import types
    from pyproj import Transformer
    from shapely.geometry import box
    import country
    from test_relief import cached_tile
    cache_dir = str(tmp_path / "cache")
    cached_tile(cache_dir, 48, 19, slope_from=0.75)
    xs, ys = Transformer.from_crs("EPSG:4326", "EPSG:32634", always_xy=True).transform(19.75, 48.5)
    x0, y0 = math.floor((xs - 1500) / 20000) * 20000, math.floor(ys / 20000) * 20000 + 10000
    # B: 20 km cores, the eastern one holding the slope (from about x0 + 8 km); C: 10 km cores, the
    # eastern two on it (c-east 2 km of it, c-far 9 km)
    m = country.Manifest(str(tmp_path))
    m.add_tiles("B", [_tile("west", (x0 - 40000, y0 - 10000, x0 - 20000, y0 + 10000)),
                      _tile("middle", (x0 - 20000, y0 - 10000, x0, y0 + 10000)),
                      _tile("east", (x0, y0 - 10000, x0 + 20000, y0 + 10000))])
    m.add_tiles("C", [_tile("c-w2", (x0 - 30000, y0, x0 - 20000, y0 + 10000)),
                      _tile("c-west", (x0 - 10000, y0, x0, y0 + 10000)),
                      _tile("c-east", (x0, y0, x0 + 10000, y0 + 10000)),
                      _tile("c-far", (x0 + 10000, y0, x0 + 20000, y0 + 10000))])
    plan = types.SimpleNamespace(area=types.SimpleNamespace(geometry=box(19.2, 48.2, 19.9, 48.8)), crs="EPSG:32634",
                                 paths=types.SimpleNamespace(cache=cache_dir))
    return m, {"B": plan, "C": plan}


def test_relief_weights_of_a_first_run(tmp_path):
    """With no tile done, every pending tile of the run's bands is weighed by the km² of slopes of
    45° or more at 30 m in its core (RELIEF_LINES times its power RELIEF_EXPONENT): the core holding
    the slope first, the flat ones 0 (in their order after it); the heavy tiles follow (HEAVY_SHARE
    of the largest weight)."""
    import country
    m, plans = _relief_country(tmp_path)
    said = []
    try:
        weights, tiles = country._relief_weights(m, ["B", "C"], plans["B"].area.geometry, "EPSG:32634",
                                                 plans["B"].paths.cache)
        assert tiles == 1  # N48E019
        assert weights[("B", "west")] == weights[("B", "middle")] == weights[("C", "c-west")] == 0
        assert weights[("B", "east")] > weights[("C", "c-far")] > weights[("C", "c-east")] > 0
        # the slope from 19.75° to the outline's 19.9°: about 11 km wide, 20 km of it in B's core
        km2 = (weights[("B", "east")] / country.RELIEF_LINES) ** (1 / country.RELIEF_EXPONENT)
        assert 150 < km2 < 300
        country._set_weights(m, ["B", "C"], plans, said.append)
        assert "by the relief" in said[-1] and "no tile is done yet" in said[-1]
        m.set_run(["B", "C"], None, 7)
        claims = [m.claim("w", 24) for _ in range(7)]
        assert [c[1] for c in claims] == ["east", "c-far", "c-east", "west", "middle", "c-w2", "c-west"]
        # c-far's km² about 0.4 of east's: 0.22 of its weight; c-east's about 0.1: 0.02, light
        assert [c[4] for c in claims] == [True, True, False, False, False, False, False]
    finally:
        m.close()


def test_relief_weights_only_for_unknown_tiles(tmp_path, monkeypatch):
    """The relief stands in when a pending tile lies under no done tile (then for every pending
    tile: one scale); when every pending tile lies under done tiles, their lines (a real 0 too), and
    the relief is not read. A failure of the relief leaves the tiles in their order."""
    import country
    import relief
    m, plans = _relief_country(tmp_path)
    said = []
    try:
        m.db.execute("UPDATE tiles SET status = 'done', lines = 7 WHERE name = 'c-east'")
        country._set_weights(m, ["B"], plans, said.append)  # B's west and middle under no done tile
        assert "by the relief" in said[-1] and "2 lie under no done tile" in said[-1]
        relief_east = m.db.execute("SELECT weight FROM tiles WHERE name = 'east'").fetchone()[0]
        assert relief_east > 1e6
        m.db.execute("UPDATE tiles SET status = 'done', lines = 0 WHERE name IN ('c-w2', 'c-west', 'c-far')")

        def no_relief(*args, **kwargs):
            raise AssertionError("the relief was read")

        monkeypatch.setattr(relief, "steep_blocks", no_relief)
        country._set_weights(m, ["B"], plans, said.append)  # every B tile under a done C tile
        assert said[-1].startswith("The heaviest tiles first: 1 of 3")
        assert dict(m.db.execute("SELECT name, weight FROM tiles WHERE band = 'B'").fetchall()) == {
            "west": 0.0, "middle": 0.0, "east": 7.0}  # west and middle under C tiles of 0 lines: a real 0
        m.db.execute("UPDATE tiles SET status = 'pending', weight = NULL")

        def failing(*args, **kwargs):
            raise RuntimeError("no network")

        monkeypatch.setattr(relief, "steep_blocks", failing)
        country._set_weights(m, ["B", "C"], plans, said.append)
        assert said[-1].startswith("WARNING: the tiles' weights from the relief failed (no network)")
        assert {w for (w,) in m.db.execute("SELECT weight FROM tiles")} == {None}
    finally:
        m.close()


def test_threads_follow_the_busy_workers(tmp_path, monkeypatch):
    """A tile claimed while every worker is busy gets the cores they share; as the others end, its
    count takes theirs (_Rethreading sets numba's threads between the parts, at most every
    RETHREAD_SECONDS); the parts reach the counter unchanged."""
    import numba
    import country
    m = country.Manifest(str(tmp_path))
    try:
        m.add_tiles("B", [_tile(f"b{k}", (k, 0, k + 1, 1)) for k in range(6)])
        m.set_run(["B"], None, 4)
        assert m.claim("w", 24)[3] == 6  # 4 workers busy
        m.db.execute("UPDATE tiles SET status = 'done' WHERE status = 'pending'")
        assert m.threads(24) == 24  # the last tile alone
    finally:
        m.close()
    clock, calls, parts = [0.0], [], []
    monkeypatch.setattr(numba, "set_num_threads", calls.append)
    most = numba.config.NUMBA_NUM_THREADS
    sink = country._Rethreading(parts.append, lambda: most, 1, clock=lambda: clock[0])
    sink("part 1")
    assert parts == ["part 1"] and calls == []
    clock[0] = country.RETHREAD_SECONDS
    sink("part 2")
    assert parts == ["part 1", "part 2"] and calls == ([most] if most > 1 else []) and sink.most == most


def test_stage_clock():
    """_StageClock sums the wall and CPU seconds per stage of the bars, "other" between them; the
    updates of a stage and the states of the steps do not move it."""
    import country
    t, c = [0.0], [0.0]
    clock = country._StageClock(clock=lambda: t[0], cpu=lambda: c[0])

    def at(seconds, cpu, state):
        t[0], c[0] = seconds, cpu
        clock(state)

    at(1, 1, {"bar": "Compute", "stage": "stitching terrain", "done": False})
    at(3, 2, {"bar": "Compute", "stage": "stitching terrain", "done": False})  # an update
    at(4, 3, {"bar": "Compute", "stage": "stitching terrain", "done": True})
    at(5, 3.5, {"bar": "", "stage": "", "done": True, "step": "Step 3/3: evaluating anchor pairs"})
    at(6, 4, {"bar": "Compute", "stage": "anchor pairs", "done": False})
    at(10, 20, {"bar": "Compute", "stage": "anchor pairs", "done": True})
    t[0], c[0] = 11, 21
    assert clock.result() == {"other": [4.0, 3.0], "stitching terrain": [3.0, 2.0], "anchor pairs": [4.0, 16.0]}


def test_heavy_tiles_take_the_spare_cores(tmp_path):
    """A heavy tile (its weight at least HEAVY_SHARE of the run's largest) shares the cores left
    after LIGHT_CORES per light tile running with the other heavy ones; a light tile keeps at most
    LIGHT_THREADS while a heavy one runs, and the share of before when none does (the first band
    of a country has no weights: every tile light, the rule of before)."""
    import country
    m = country.Manifest(str(tmp_path))
    try:
        m.add_tiles("B", [_tile(f"b{k}", (k, 0, k + 1, 1)) for k in range(8)])
        m.set_run(["B"], None, 4)
        assert m.claim("w", 24)[3:] == (6, False)  # no weights: 24 // 4, as before
        m.db.execute("UPDATE tiles SET status = 'pending', worker = NULL")
        m.set_weights({("B", "b0"): 1000.0, ("B", "b1"): 60.0, ("B", "b2"): 40.0, ("B", "b3"): 1.0})
        band, name, _, threads, heavy = m.claim("w0", 24)
        assert (name, heavy, threads) == ("b0", True, 24)  # the heaviest first, alone: every core
        assert m.claim("w1", 24)[1:] == ("b1", (1, 0, 2, 1), 12, True)  # (24 - 0) // 2 heavy running
        assert m.claim("w2", 24)[1:] == ("b2", (2, 0, 3, 1), 3, False)  # 40 < 5 % of 1000: light, 3 at most
        assert m.claim("w3", 24)[1:] == ("b3", (3, 0, 4, 1), 3, False)
        assert m.threads(24, heavy=True) == 11  # (24 - 1 * 2 light) // 2 heavy
        assert m.threads(24, heavy=False) == 3
        m.db.execute("UPDATE tiles SET status = 'done' WHERE name IN ('b1', 'b2')")
        assert m.threads(24, heavy=True) == 23  # one heavy and one light left running
        m.db.execute("UPDATE tiles SET status = 'done' WHERE name != 'b0'")
        assert m.threads(24, heavy=True) == 24
    finally:
        m.close()


def test_light_tiles_leave_the_heavy_ones_their_cores(tmp_path):
    """A light tile counts as one logical core (LIGHT_CORES; its worker used 1.2-1.4 on average):
    Slovakia's M2 band at 12 workers on 12 physical / 24 logical cores, its three heavy tiles beside
    nine light ones, gives them 5 threads each (2 when a light tile counted two), 7 each for two
    beside ten, while a light tile keeps 2 (24 // 12 workers); at 8 workers 6 and 9; on 6 workers
    of 12 logical cores (the 5650G) one heavy tile beside five light ones takes 7."""
    import country
    m = country.Manifest(str(tmp_path))
    try:
        m.add_tiles("B", [_tile(f"b{k:03d}", (k, 0, k + 1, 1)) for k in range(100)])
        m.set_weights({("B", "b000"): 600.0, ("B", "b001"): 440.0, ("B", "b002"): 290.0})

        def running(heavy: int, light: int, processes: int):
            m.db.execute("UPDATE tiles SET status = 'pending', worker = NULL")
            m.db.execute("UPDATE tiles SET status = 'running' WHERE name IN "
                         f"(SELECT name FROM tiles ORDER BY name LIMIT {heavy})")
            m.db.execute(f"UPDATE tiles SET status = 'running' WHERE name IN "
                         f"(SELECT name FROM tiles ORDER BY name LIMIT {light} OFFSET 3)")
            m.set_run(["B"], None, processes)

        running(3, 9, 12)
        assert (m.threads(24, heavy=True), m.threads(24)) == (5, 2)  # (24 - 9) // 3
        running(2, 10, 12)
        assert (m.threads(24, heavy=True), m.threads(24)) == (7, 2)  # (24 - 10) // 2
        running(3, 5, 8)
        assert (m.threads(24, heavy=True), m.threads(24)) == (6, 3)
        running(2, 6, 8)
        assert m.threads(24, heavy=True) == 9
        running(1, 5, 6)
        assert (m.threads(12, heavy=True), m.threads(12)) == (7, 2)
        running(1, 11, 12)  # the light part's last tiles beside the heaviest one
        assert m.threads(24, heavy=True) == 13
    finally:
        m.close()


def test_no_neighbours_for_a_tile_inside_the_outline():
    """A tile's grid inside the country's outline holds no border: the plan's border flag is off
    (search.prepare_data asks no neighbour); a tile reaching the outline keeps it."""
    import country
    import grid as gd
    from shapely.geometry import box
    g = gd.make_grid((1000, 1000, 2000, 2000), 10, "EPSG:2180")
    assert country._at_border(g)  # no outline known: a border is possible
    g.area_shape = box(0, 0, 5000, 5000)
    assert not country._at_border(g)
    g.area_shape = box(1500, 0, 5000, 5000)
    assert country._at_border(g)


def test_tiles_with_their_grids_held(env, full, tmp_path, monkeypatch):
    """Tiles whose grids stay open until they are deleted (sources.mosaic.HELD_GRIDS, as `country worker`
    sets it): no grid flushed, none left held and no work folder after a tile, and the counts of the run
    that flushed them, step 1's values read back through other mappings of the same files; flush_grid
    does flush by default (the app)."""
    import countcube
    import sources.mosaic
    flushed = []
    real = np.memmap.flush
    monkeypatch.setattr(np.memmap, "flush", lambda self: (flushed.append(self.filename), real(self))[1])
    grid = np.lib.format.open_memmap(str(tmp_path / "a.npy"), mode="w+", dtype=np.uint8, shape=(2, 2))
    sources.mosaic.flush_grid(grid)
    assert flushed
    flushed.clear()
    held = []
    monkeypatch.setattr(sources.mosaic, "HELD_GRIDS", held)
    sources.mosaic.flush_grid(grid)
    assert not flushed and held == [grid]
    held.clear()
    del grid
    seen = []
    import country
    clear = country.TileWork._remove_grids

    def remove_grids(work, path):
        seen.append(len(held))
        clear(work, path)
        assert not held and not os.path.exists(path)

    monkeypatch.setattr(country.TileWork, "_remove_grids", remove_grids)
    data = _data_dir(env, "unflushed")
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--yes") == 0
    assert not flushed and any(seen)
    tiles = os.path.join(data, "countries", ID, "tiles", "S")
    names = os.listdir(tiles)
    assert len(names) >= 4 and sorted(names) == sorted(os.listdir(os.path.join(full["data"], "countries", ID, "tiles", "S")))
    for name in names:
        counted, _ = countcube.load_tile(os.path.join(tiles, name))
        saved, _ = countcube.load_tile(os.path.join(full["data"], "countries", ID, "tiles", "S", name))
        assert counted.lines == saved.lines
        for a, b in ((saved.line_keys, counted.line_keys), (saved.line_counts, counted.line_counts),
                     (saved.spot_ids, counted.spot_ids), (saved.spot_records, counted.spot_records)):
            assert np.array_equal(a, b), name


def test_surface_model_with_its_grids_held(env, tmp_path, monkeypatch):
    """Tiles with a surface model, which Slovakia's bands have not: its mosaic and the obstacle surface
    of search.prepare_data held as `country worker` holds them, the counts of the run that flushes
    them."""
    import countcube
    import rasterio as rio
    import country
    import sources.mosaic
    with rio.open(env["config"]["options"]["elevation_file"]) as src:
        profile, z = src.profile, src.read(1)
    height, width = z.shape
    z[height // 3:height // 2, width // 3:width // 2] += 15.0  # a wood
    surface = str(tmp_path / "surface.tif")
    with rio.open(surface, "w", **profile) as dst:
        dst.write(z, 1)
    config = {**env["config"], "options": {**env["config"]["options"], "nmpt": "mark", "surface_file": surface}}
    held_names = set()
    clear = country.TileWork._remove_grids

    def remove_grids(work, path):
        held_names.update(os.path.basename(view.filename) for view in sources.mosaic.HELD_GRIDS or [])
        clear(work, path)

    monkeypatch.setattr(country.TileWork, "_remove_grids", remove_grids)

    def tiles(name, held):
        monkeypatch.setattr(sources.mosaic, "HELD_GRIDS", held)
        folder = tmp_path / name / "countries" / ID
        folder.mkdir(parents=True)
        (folder / "country.json").write_text(json.dumps({"config": config}))
        assert _country("run", ID, "--data-dir", str(tmp_path / name), "--processes", "0", "--bands", "S", "--yes") == 0
        return {n: countcube.load_tile(str(folder / "tiles" / "S" / n))[0] for n in os.listdir(folder / "tiles" / "S")}

    flushed, held = tiles("flushed", None), tiles("held", [])
    assert {"nmt.npy", "nmpt.npy", "obstacles.npy"} <= held_names
    assert sorted(flushed) == sorted(held) and sum(t.lines for t in held.values()) > 0
    for name, counted in held.items():
        saved = flushed[name]
        assert counted.lines == saved.lines
        for a, b in ((saved.line_keys, counted.line_keys), (saved.line_counts, counted.line_counts),
                     (saved.spot_ids, counted.spot_ids), (saved.spot_records, counted.spot_records)):
            assert np.array_equal(a, b), name


def test_tile_inside_the_outline_has_a_full_mask(tmp_path):
    """A tile whose grid lies inside the country's outline (country._at_border False, Plan.border)
    gets the mask the burn gives, without burning it: every pixel set."""
    import area as ar
    import country
    import search
    from grid import Grid
    from shapely.geometry import box
    crs = "EPSG:32634"
    grid = Grid(crs=crs, left=500_000.0, top=5_000_200.0, width=300, height=200, res=1.0)
    inside = box(20.9, 45.1, 21.1, 45.25)
    outline = ar.project(inside, "EPSG:4326", crs)
    assert outline.contains(box(*grid.bounds))
    grid.area_shape = outline
    assert not country._at_border(grid)
    burned = search._area_mask_rows(ar.Polygon(inside), grid, str(tmp_path / "burned.npy"), 64)
    full = search._area_mask_rows(ar.Polygon(inside), grid, str(tmp_path / "full.npy"), 64, full=True)
    assert full.dtype == burned.dtype and full.shape == burned.shape and type(full) is type(burned)
    assert full.all() and np.array_equal(full, burned)


def test_worker_keeps_the_grids_from_the_disk(monkeypatch, tmp_path):
    """`country worker`: the grids held, and what the first tile left alive frozen, once, after its
    cleanup (TileWork.loop(freeze=True)); not without freeze."""
    import country
    import sources.mosaic
    monkeypatch.setattr(sources.mosaic, "HELD_GRIDS", None)
    events = []

    class Work(country.TileWork):
        def __init__(self):
            self.cores, self.worker = 1, "slot-0"

        def count(self, band, name, core, threads, threads_now=None):
            return {"seconds": {"prepare": 0.0, "count": 0.0}, "lines": 0, "spots": 0}

        def cleanup(self, band, name):
            events.append(name)

    class Claims:
        def __init__(self, names):
            self.names = iter(names)

        def claim(self, worker, cores):
            name = next(self.names, None)
            return None if name is None else ("S", name, (0, 0, 1, 1), 1, False)

        def done(self, *args):
            pass

    monkeypatch.setattr(country.gc, "freeze", lambda: events.append("freeze"))
    assert Work().loop(Claims(["a", "b", "c"]), freeze=True) == 3
    assert events == ["a", "freeze", "b", "c"]
    events.clear()
    assert Work().loop(Claims(["a", "b"])) == 2
    assert events == ["a", "b"]
    seen = {}

    class Stop:
        def __init__(self, *args):
            pass

        def loop(self, manifest, run_gone=None, freeze=False):
            seen.update(held=sources.mosaic.HELD_GRIDS, freeze=freeze)
            return 0

    class NoManifest:
        def __init__(self, folder):
            pass

        def close(self):
            pass

    monkeypatch.setattr(country, "TileWork", Stop)
    monkeypatch.setattr(country, "Manifest", NoManifest)
    assert country.worker(ID, str(tmp_path), 0) == 0
    assert seen == {"held": [], "freeze": True}


def test_tile_in_strips_as_plain(env, full):
    """A tile counted with step 1 in strips (country.TileWork.count: prepare_data(strips=True) on
    the tile's own grid) gives the counts of the plain path and the same grids, both read back
    memory-mapped and read-only (the kernels' argument types of warmup.SEARCHES); the run's tile
    file holds those counts."""
    import country
    import countcube
    import dataclasses
    import search
    data, state = full["data"], full["state"]
    folder = os.path.join(data, "countries", ID)
    c = country.Country.from_config(state["config"])
    band = c.band("S")
    plan = country.band_plan(c, band, folder, data)
    db = sqlite3.connect(os.path.join(folder, "manifest.sqlite"))
    try:
        name, core = db.execute("SELECT name, core FROM tiles WHERE band = 'S' AND lines > 0 ORDER BY lines DESC").fetchone()
    finally:
        db.close()
    core = tuple(json.loads(core))
    results, grids = {}, {}
    for mode in ("plain", "strips"):
        work = os.path.join(data, "work", f"strips-test-{mode}")
        os.makedirs(work, exist_ok=True)
        tile_plan = country.tile_plan(c, plan, core, search.Paths(data, work))
        grid = tile_plan.grid
        assert tile_plan.border and tile_plan.partners == 150.0
        tile = search.prepare_data(tile_plan, statistics=False, strips=mode == "strips")
        for field in ("elevation", "surface", "water", "filled", "slope", "joined", "covered", "partner"):
            array = getattr(tile, field)
            if array is not None:
                assert isinstance(array, np.memmap) and not array.flags.writeable, (mode, field)
        grids[mode] = {f: None if getattr(tile, f) is None else np.array(getattr(tile, f))
                       for f in ("elevation", "surface", "water", "filled", "slope", "joined", "covered", "mask",
                                 "partner")}
        counter = countcube.TileCounter(grid, tuple(state["origin"]), core, band.lengths, False)
        search.count_tile(tile_plan, tile, core, counter, country.tension_table(c, band, plan))
        results[mode] = counter.result()
        del tile
    for f, plain in grids["plain"].items():
        strips = grids["strips"][f]
        assert (plain is None) == (strips is None), f
        if plain is not None:
            assert np.array_equal(plain, strips, equal_nan=plain.dtype.kind == "f"), f
    plain, strips = results["plain"], results["strips"]
    assert plain.lines > 0
    for f in dataclasses.fields(plain):
        a, b = getattr(plain, f.name), getattr(strips, f.name)
        assert np.array_equal(a, b) if isinstance(a, np.ndarray) else a == b, f.name
    saved, meta = countcube.load_tile(os.path.join(folder, "tiles", "S", name + ".npz"))
    assert saved.lines == plain.lines and np.array_equal(saved.line_keys, plain.line_keys)
    assert np.array_equal(saved.line_counts, plain.line_counts) and np.array_equal(saved.spot_ids, plain.spot_ids)
    assert np.array_equal(saved.spot_records, plain.spot_records)


def test_a_country_tile_counts_on_one_thread(env, full, monkeypatch):
    """A country tile's step 1 (country.TileWork.count: prepare_data(strips=True), whose Data count_tile reads) runs
    at one thread (docs/search-limits/spec.md 5.6: only a tiled search's area takes step 1's strips side by side):
    `country run` of band S in this process with the pools of step 1's strips and of the obstacles' blocks failing,
    and strips and blocks of 8 rows so that any pass handed threads above 1 would open one, counts every tile as the
    module's run did."""
    import countcube
    import obstacles
    import sources as src

    class NoPool:
        def __init__(self, *args, **kwargs):
            raise AssertionError("a pool of step 1's strips was opened")
    monkeypatch.setattr(src.filling, "ThreadPoolExecutor", NoPool)
    monkeypatch.setattr(obstacles, "ThreadPoolExecutor", NoPool)
    monkeypatch.setattr(src.filling, "STRIP_PX", 8 * 240)
    monkeypatch.setattr(obstacles, "BLOCK_ROWS", 8)
    data = _data_dir(env, "one-thread")
    assert _country("run", ID, "--data-dir", data, "--processes", "0", "--bands", "S", "--yes") == 0
    assert all(status == "done" for band, _, status, _, _ in _manifest(data) if band == "S"), _manifest(data)
    tiles = os.path.join(data, "countries", ID, "tiles", "S")
    names = os.listdir(tiles)
    assert len(names) >= 4 and sorted(names) == sorted(os.listdir(os.path.join(full["data"], "countries", ID, "tiles", "S")))
    for name in names:
        counted, _ = countcube.load_tile(os.path.join(tiles, name))
        saved, _ = countcube.load_tile(os.path.join(full["data"], "countries", ID, "tiles", "S", name))
        assert counted.lines == saved.lines and np.array_equal(counted.line_keys, saved.line_keys), name
        assert np.array_equal(counted.line_counts, saved.line_counts), name


def test_neighbour_cubes():
    """NEIGHBOUR_CUBES names a cube for every source the catalogue declares as a neighbour (no source
    declares more than six: the partner indices 1-6), a country of COUNTRIES its own id; a source's
    cube.json neighbours in the order of Source.neighbours; none for an elevation file."""
    import country
    import sources as src
    named = {n for s in src.SOURCES.values() for n in (s.neighbours or ())}
    assert named == set(country.NEIGHBOUR_CUBES)
    assert max(len(s.neighbours or ()) for s in src.SOURCES.values()) <= 6
    assert all(country.ID_PATTERN.match(cube) for cube in country.NEIGHBOUR_CUBES.values())
    for c in country.COUNTRIES.values():
        assert country.NEIGHBOUR_CUBES.get(c.source, c.id) == c.id
    assert country.neighbour_cubes("slovakia") == ["poland", "austria", "czechia"]
    assert country.neighbour_cubes("files") == []


def test_territory_specs():
    """Every cube a source's neighbour names has the outline it would be cut by (country.territory_specs: the map
    areas of its sources, sources.AREA_NAMES), each spec once; a country of COUNTRIES is cut by its own area, so
    its territory as a neighbour is the outline its own cube has."""
    import country
    for cube in set(country.NEIGHBOUR_CUBES.values()):
        specs = country.territory_specs(cube)
        assert specs and all(s.startswith("osm:") for s in specs) and len(set(specs)) == len(specs), cube
    assert country.territory_specs("poland") == ["osm:Polska"] and country.territory_specs("czechia") == ["osm:Česko"]
    assert country.territory_specs("austria") == ["osm:Österreich"]
    assert country.territory_specs("brandenburg") == ["osm:Brandenburg, Deutschland", "osm:Berlin"]
    assert country.territory_specs("alaska") == ["osm:Alaska"]  # alaska_ifsar, the same cube, has no areas
    assert country.territory_specs("nowhere") == []
    for c in country.COUNTRIES.values():
        assert country.territory_specs(country.NEIGHBOUR_CUBES.get(c.source, c.id)) == [c.area]


def test_territory_reach_holds_the_zone_corner(tmp_path):
    """neighbours.geojson keeps the territories farther from the outline than any partner pixel of a band can lie:
    a tile's partner zone is near()'s square, so the pixel diagonally off the outline's corner lies sqrt(2) times
    the band's longest line away, beyond L itself, and within territory_reach."""
    import shapely
    from shapely.geometry import box
    import country
    import grid as gd
    import sources.filling as filling
    from country import Band
    band = Band("X", (300, 1000), 2.0, "sag", 60, 10000, True)
    g = gd.make_grid((0.0, 0.0, 4000.0, 4000.0), band.resolution, "EPSG:2180")
    outline = box(1000.0, 1000.0, 2000.0, 2000.0)
    r, c = np.mgrid[:g.height, :g.width]
    x, y = g.pixel_to_xy(r, c)
    mask = shapely.contains_xy(outline, x, y)
    zone = filling.partner_zone(mask, band.lengths[1], band.resolution)
    far = shapely.distance(outline, shapely.points(x[zone], y[zone])).max()
    assert band.lengths[1] < far <= country.territory_reach([band]) - country.TERRITORY_MARGIN_M
    corner = (x[zone] < 1000.0) & (y[zone] < 1000.0)
    assert np.isclose(far, shapely.distance(outline, shapely.points(x[zone][corner], y[zone][corner])).max())
    assert country.territory_reach([band, Band("Y", (30, 300), 1.0, "sag", 60, 5000, True)]) == \
        country.territory_reach([band])


def _outlines(boxes):
    """A stand-in for country._neighbour_outline: the box (west, south, east, north) of each spec, nothing fetched."""
    from shapely.geometry import box

    def outline_of(spec, cache_dir):
        if spec not in boxes:
            raise RuntimeError(f"Nominatim did not answer for {spec}")
        return box(*boxes[spec])
    return outline_of


# Slovakia's neighbours (Source.neighbours: geoportal, austria, czechia) around Testland's outline (WEST): Poland
# east of it (the clip's own data there, the lines' far anchors, 19.7562-19.7575 E, 50.1553-50.1561 N) and north of
# 50.1559, Austria east of it and south of 50.1600 (larger: Poland where both hold a pixel), Czechia far away
NEAR_BOXES = {"osm:Polska": (19.7561, 50.1559, 19.7570, 50.20), "osm:Österreich": (19.7561, 50.10, 19.7570, 50.1600),
              "osm:Česko": (15.0, 49.0, 15.1, 49.1)}


def _slovak_testland(env, name: str) -> tuple:
    """A data folder of Testland counted with Slovakia's source as its own (so with Slovakia's three declared
    neighbours; its tiles read the clip, an elevation file)."""
    config = {**env["config"], "source": "slovakia"}
    data = env["base"] / name
    folder = data / "countries" / ID
    folder.mkdir(parents=True)
    (folder / "country.json").write_text(json.dumps({"config": config}))
    return str(data), str(folder)


def test_neighbours_file_written_and_kept(env, tmp_path, monkeypatch):
    """write_neighbours without network (the outlines given): a feature per declared neighbour in their order with
    its index, source, cube, specs and km², the territory clipped within the reach of the outline (null where none
    lies), its vertices inside that reach as fetched; ensure_neighbours keeps a file that fits (nothing fetched) and
    writes again one of another reach; a failed fetch stops with the neighbour named, before any file is written."""
    import shutil
    import shapely
    import country
    folder = tmp_path / "countries" / ID
    folder.mkdir(parents=True)
    shutil.copyfile(env["config"]["area"], folder / "area.geojson")
    land = country.Country.from_config({**env["config"], "source": "slovakia"})
    reach = country.territory_reach(land.bands)
    fetched = []
    outline_of = _outlines(NEAR_BOXES)
    monkeypatch.setattr(country, "_neighbour_outline", lambda spec, cache_dir: (fetched.append(spec),
                                                                               outline_of(spec, cache_dir))[1])
    sha = country.ensure_neighbours(land, str(folder), str(tmp_path / "cache"), "EPSG:8353", lambda text: None)
    assert fetched == ["osm:Polska", "osm:Österreich", "osm:Česko"]
    with open(folder / country.NEIGHBOURS_FILE, encoding="utf-8") as f:
        collection = json.load(f)
    assert sha == country._sha256_file(str(folder / country.NEIGHBOURS_FILE))
    assert (collection["country"], collection["source"], collection["crs"], collection["reach_m"]) == \
        (ID, "slovakia", "EPSG:8353", reach)
    props = [f["properties"] for f in collection["features"]]
    assert [(p["index"], p["source"], p["cube"], p["areas"]) for p in props] == [
        (1, "geoportal", "poland", ["osm:Polska"]), (2, "austria", "austria", ["osm:Österreich"]),
        (3, "czechia", "czechia", ["osm:Česko"])]
    assert props[0]["km2"] < props[1]["km2"] and 0.2 < props[0]["km2"] < 0.5  # on the ellipsoid, the whole box
    assert collection["features"][2]["geometry"] is None  # Czechia lies beyond the reach
    poland = shapely.geometry.shape(collection["features"][0]["geometry"])
    whole = shapely.geometry.box(*NEAR_BOXES["osm:Polska"])
    assert poland.within(whole.buffer(1e-12)) and poland.bounds[3] < NEAR_BOXES["osm:Polska"][3]  # cut at the reach
    assert {(19.7561, 50.1559), (19.757, 50.1559)} <= set(map(tuple, shapely.get_coordinates(poland)))
    sha, territories = country.load_territories(str(folder), "EPSG:8353")
    assert [(t.index, t.shape is None) for t in territories] == [(1, False), (2, False), (3, True)]
    # a file that fits is kept, nothing asked; another reach (or source, CRS, neighbours) is written again
    fetched.clear()
    assert country.ensure_neighbours(land, str(folder), "", "EPSG:8353", lambda text: None) == sha
    assert fetched == []
    collection["reach_m"] = reach - 1.0
    with open(folder / country.NEIGHBOURS_FILE, "w", encoding="utf-8") as f:
        json.dump(collection, f)
    assert country.ensure_neighbours(land, str(folder), "", "EPSG:8353", lambda text: None) == sha
    assert fetched == ["osm:Polska", "osm:Österreich", "osm:Česko"]
    # an outline that cannot be fetched: the neighbour named, nothing written (never 7 everywhere by accident)
    os.remove(folder / country.NEIGHBOURS_FILE)
    monkeypatch.setattr(country, "_neighbour_outline", _outlines({"osm:Polska": NEAR_BOXES["osm:Polska"]}))
    with pytest.raises(country.CountryError, match="BEV.*Österreich.*partner 2.*Nominatim did not answer"):
        country.ensure_neighbours(land, str(folder), "", "EPSG:8353", lambda text: None)
    assert not os.path.exists(folder / country.NEIGHBOURS_FILE)
    # a study area: no file, nothing asked
    study = country.Country.from_config({**land.config(),
                                         "options": {**land.options, "within": "50.15,19.75,50.16,19.76"}})
    assert country.ensure_neighbours(study, str(folder), "", "EPSG:8353", lambda text: None) is None
    assert not os.path.exists(folder / country.NEIGHBOURS_FILE)


def test_run_stops_when_an_outline_cannot_be_fetched(env, monkeypatch, capsys):
    """`run` stops with the neighbour named when one territory cannot be fetched, before the prefetch and any tile."""
    import country
    data, folder = _slovak_testland(env, "no-outline")
    monkeypatch.setattr(country, "_neighbour_outline", _outlines({}))
    capsys.readouterr()
    assert country.run(ID, data, processes=0, yes=True) == 1
    out = capsys.readouterr().out
    assert "The outline of geoportal.gov.pl (osm:Polska, the territory of partner 1) could not be fetched" in out
    assert not os.path.exists(os.path.join(folder, "tiles"))
    assert not os.path.exists(os.path.join(folder, "manifest.sqlite"))


def _metas(folder: str) -> dict:
    import country
    return {(band, name[:-4]): country._tile_meta(os.path.join(folder, "tiles", band, name))
            for band in sorted(os.listdir(os.path.join(folder, "tiles")))
            for name in sorted(os.listdir(os.path.join(folder, "tiles", band)))}


def _statuses(data: str) -> dict:
    return {(band, name): status for band, name, status, _, _ in _manifest(data)}


def _with_interior(monkeypatch, env, data: str, folder: str):
    """country._at_border with the S tiles of the westernmost grids counted as inside the outline (Testland is too
    small for an interior tile; the predicate of tile_plan's Plan.border and of the re-count alike)."""
    import shutil
    import country
    import search
    shutil.copyfile(env["config"]["area"], os.path.join(folder, "area.geojson"))
    land = country.Country.from_config({**env["config"], "source": "slovakia"})
    s = land.band("S")
    west = min(t.grid.left for t in search.fixed_tiles(country.band_plan(land, s, folder, data), s.core_m))
    real = country._at_border

    def at_border(grid, outline=None):
        return real(grid, outline) and not (grid.res == s.resolution and grid.left == west)
    monkeypatch.setattr(country, "_at_border", at_border)


def test_border_tiles_counted_by_territory(env, monkeypatch, capsys):
    """A run of Testland with Slovakia's neighbours: neighbours.geojson written once (outlines given), every border
    tile's meta and cube.json carry its sha256, the lines across the border the partners of the territories (1, 2
    and 7: Poland, Austria, neither) and cube.json their cube ids. Then the re-count: a changed file sends the border
    tiles back to pending and not those inside (decided from their grids, as Plan.border); tile files of before the
    territories (no such key at all) the same; once counted, a second run sends none back; build refuses a border
    tile of another file."""
    import countcube
    import country
    monkeypatch.setattr(country, "_neighbour_outline", _outlines(NEAR_BOXES))
    data, folder = _slovak_testland(env, "territories")
    _with_interior(monkeypatch, env, data, folder)
    assert country.run(ID, data, processes=0, bands=["S", "M"], yes=True) == 0
    sha = country._sha256_file(os.path.join(folder, country.NEIGHBOURS_FILE))
    with open(os.path.join(folder, "country.json"), encoding="utf-8") as f:
        assert json.load(f)["neighbours_sha256"] == sha
    with open(os.path.join(folder, "cube", "cube.json"), encoding="utf-8") as f:
        info = json.load(f)
    assert info["neighbours"] == ["poland", "austria", "czechia"] and info["neighbours_sha256"] == sha
    keys = countcube.unpack_keys(countcube.Cube(os.path.join(folder, "cube")).array("lines", 1)[:, :2])
    assert set(keys["partner"][keys["border"] > 0].tolist()) == {1, 2, 7}
    metas = _metas(folder)
    inside = {k for k, m in metas.items() if m["partners"] is None}
    border = set(metas) - inside
    assert inside and border and all(k[0] == "S" for k in inside)
    assert all(metas[k]["neighbours_sha256"] == sha for k in border)
    assert all(metas[k]["neighbours_sha256"] is None for k in inside)

    def rerun_without_counting():
        capsys.readouterr()
        assert country.run(ID, data, processes=0, bands=["S", "M"], max_tiles=0, yes=True) == 0
        return capsys.readouterr().out

    # counted, nothing changed: none goes back
    out = rerun_without_counting()
    assert "pending again" not in out and set(_statuses(data).values()) <= {"done", "pending"}
    assert all(s == "done" for (band, _), s in _statuses(data).items() if band in ("S", "M"))
    # the file changed (a larger reach still fits it, nothing fetched): the border tiles go back, not those inside
    path = os.path.join(folder, country.NEIGHBOURS_FILE)
    with open(path, encoding="utf-8") as f:
        collection = json.load(f)
    collection["reach_m"] += 1.0
    with open(path, "w", encoding="utf-8") as f:
        json.dump(collection, f)
    monkeypatch.setattr(country, "_neighbour_outline", _outlines({}))  # a fetch would fail
    capsys.readouterr()
    assert country.build(ID, data) == 1
    assert "other territories of the neighbours" in capsys.readouterr().out
    out = rerun_without_counting()
    assert "border tiles counted with other territories" in out
    statuses = _statuses(data)
    assert {k for k, s in statuses.items() if s == "pending" and k[0] in ("S", "M")} == border
    assert all(statuses[k] == "done" for k in inside)
    assert country.run(ID, data, processes=0, bands=["S", "M"], yes=True) == 0
    assert "pending again" not in rerun_without_counting()
    new = country._sha256_file(path)
    assert all(m["neighbours_sha256"] == (new if k in border else None) for k, m in _metas(folder).items())
    # tile files counted before the territories (the lead profile's of round 5: no key at all): the border tiles
    # go back by their grids, those inside stay
    for (band, name), meta in _metas(folder).items():
        tile = os.path.join(folder, "tiles", band, f"{name}.npz")
        counts, _ = countcube.load_tile(tile)
        countcube.save_tile(tile, counts, {k: v for k, v in meta.items() if k != "neighbours_sha256"})
    rerun_without_counting()
    statuses = _statuses(data)
    assert {k for k, s in statuses.items() if s == "pending" and k[0] in ("S", "M")} == border
    assert all(statuses[k] == "done" for k in inside)


def test_study_area_tiles_stay_counted(env, tmp_path, capsys):
    """A study area has no neighbours.geojson and no partners: every tile's sha256 is None, so a second run sends
    none back."""
    import country
    data = tmp_path / "data"
    folder = data / "countries" / ID
    folder.mkdir(parents=True)
    config = {**env["config"], "options": {**env["config"]["options"], "within": "50.1530,19.7505,50.1595,19.7561"}}
    (folder / "country.json").write_text(json.dumps({"config": config}))
    assert country.run(ID, str(data), processes=0, bands=["M"], yes=True) == 0
    assert not os.path.exists(folder / country.NEIGHBOURS_FILE)
    assert all(m["neighbours_sha256"] is None and m["partners"] is None for m in _metas(str(folder)).values())
    capsys.readouterr()
    assert country.run(ID, str(data), processes=0, bands=["M"], max_tiles=0, yes=True) == 0
    assert "pending again" not in capsys.readouterr().out
    assert all(s == "done" for (band, _), s in _statuses(str(data)).items() if band == "M")


def test_profile_of_a_country_and_of_a_study_area():
    """A country without bands of its own has the profile's (PROFILE: its bands, T(L) and rig); a study
    area (or a test) may override them, which gives another profile sha256 and config hash; config()
    and from_config keep either; the profile's sha256 is that of its JSON."""
    import hashlib
    import country
    plain = country.Country(id="land", name="Land", source="slovakia", area="osm:Land")
    assert plain.bands == country.PROFILE.bands and plain.tension == country.PROFILE.tension
    assert plain.rig == country.PROFILE.rig and plain.profile.sha256 == country.PROFILE.sha256
    assert country.COUNTRIES["slovakia"].profile.sha256 == country.PROFILE.sha256
    config = {"id": "land", "name": "Land", "source": "slovakia", "area": "osm:Land", "options": {}}
    assert country.Country.from_config(config) == plain and country.Country.from_config(plain.config()) == plain
    text = json.dumps(country.PROFILE.config(), sort_keys=True).encode("utf-8")
    assert country.PROFILE.sha256 == hashlib.sha256(text).hexdigest()
    bands = [{"name": "S", "lengths": [30, 150], "resolution": 1.0, "model": "formula", "slope_threshold": 45,
              "core_m": 200, "layer": True}]
    study = country.Country.from_config({**config, "id": "box", "bands": bands, "tension": [[30, 2.5]],
                                         "options": {"within": "49.0,19.0,49.1,19.1"}})
    assert study.study and [b.name for b in study.bands] == ["S"] and study.tension == ((30, 2.5),)
    assert study.rig == country.PROFILE.rig  # the profile's where it has none
    assert study.profile.sha256 != country.PROFILE.sha256
    assert country.Country.from_config(study.config()) == study
    assert country.config_hash(study.config(), "a") != country.config_hash({**study.config(), "bands": []}, "a")


def test_build_refuses_a_tile_of_another_profile(env, full, tmp_path, capsys):
    """build refuses a tile counted with another profile of the layer (its meta's "profile"), as it
    refuses another configuration or origin."""
    import shutil
    import countcube
    data = str(tmp_path / "data")
    shutil.copytree(os.path.join(full["data"], "countries"), os.path.join(data, "countries"))
    folder = os.path.join(data, "countries", ID, "tiles", "S")
    name = sorted(os.listdir(folder))[0]
    counts, meta = countcube.load_tile(os.path.join(folder, name))
    countcube.save_tile(os.path.join(folder, name), counts, {**meta, "profile": "another"})
    capsys.readouterr()
    assert _country("build", ID, "--data-dir", data) == 1
    assert "another profile" in capsys.readouterr().out


# The prefetch of the neighbours' windows (country.neighbour_boxes, _neighbour_layers, _prefetch)

NEIGHBOUR_CRS = "EPSG:2180"


def _box_wgs84(left, bottom, right, top):
    """(south, north, west, east) of a box of NEIGHBOUR_CRS, as Source.offline holds them."""
    from rasterio.warp import transform_bounds
    west, south, east, north = transform_bounds(NEIGHBOUR_CRS, "EPSG:4326", left, bottom, right, top)
    return south, north, west, east


def _tiled(folder):
    """A neighbour's layer of 250 m tiles (indexes/tilings.MetricTiling)."""
    import sources as src
    from sources.indexes.tilings import MetricTiling

    class Tiled(src.composed.ComposedLayer):
        description, native_res, _bytes = f"tiled {folder}", 10.0, 0

        def __init__(self):
            self.folder = folder
            self.index, self.reader = MetricTiling(NEIGHBOUR_CRS, folder, 250.0), src.composed.Reader()
    return Tiled()


def _neighbour_country(monkeypatch):
    """A country (an outline with its north-eastern corner cut off) whose source has four neighbours: "east" and
    "north" with rough boxes over their side of the border (east with a surface model), "far" with a box far
    away, "any" without boxes (it may fill any border gap); a band's plan of 10 m and 300 m lines, its tiles of
    1 km on the band's grid."""
    from types import SimpleNamespace
    import grid as gd
    import search
    import sources as src
    from shapely.geometry import Polygon
    credit = src.Credit("data", "© test", "CC BY 4.0", "https://example.org")

    def source(sid, offline, surface=False, **kwargs):
        made = src.Source(id=sid, name=f"{sid} name", description=sid, nmt=_tiled(f"test/{sid}"),
                          nmpt=_tiled(f"test/{sid}-dsm") if surface else None, credits=(credit,),
                          offline=offline, **kwargs)
        monkeypatch.setitem(src.SOURCES, sid, made)
        return made
    source("east", (("xe", _box_wgs84(503500, 299000, 506000, 305000)),), surface=True)
    source("north", (("xn", _box_wgs84(499000, 303500, 506000, 305000)),))
    source("far", (("xf", (40.0, 41.0, 0.0, 1.0)),))
    source("any", ())
    own = source("own", (), neighbours=("east", "north", "far", "any"))
    outline = Polygon([(500000, 300000), (504000, 300000), (504000, 302500), (502500, 304000), (500000, 304000)])
    res, max_length = 10.0, 300.0
    grid = gd.make_grid((499600, 299600, 504400, 304400), res, NEIGHBOUR_CRS)
    grid.area_shape = outline
    plan = SimpleNamespace(resolution=res, crs=NEIGHBOUR_CRS, grid=grid, source=own, nmpt=None,
                           params=SimpleNamespace(max_length=max_length, water="off", fill_gaps="on"),
                           layers=[own.nmt], paths=SimpleNamespace(cache="unused"))
    overlap = max_length + 50 + 2 * res
    tiles = [search.FixedTile(f"E{i}_N{j}", core, search.tile_grid(grid, core, overlap, res, (0.0, 0.0)))
             for j in range(303000, 299999, -1000) for i in range(500000, 504000, 1000)
             for core in [(i, j, i + 1000, j + 1000)]]
    return plan, outline, tiles


def test_prefetch_holds_every_neighbour_window(monkeypatch, tmp_path):
    """The boxes of the prefetch (neighbour_boxes) hold every window a border tile's step 1 asks a neighbour to fill
    (sources.filling.neighbour_window of its border gaps on its footprint, as TileWork's plan has it: the source's
    own data cover the outline, reach a little beyond it in the south-west, and leave a hole inside it), and the
    tiles of the neighbour's layer over each window's sub-grid are among those of the prefetch's grid for it
    (_neighbour_layers, the neighbour's surface model too where the bands have one); a neighbour whose boxes reach
    no border gap gets no box and is not asked; _prefetch hands them to sources.download_layers with the source's
    own layers, in one call per resolution."""
    import copy
    import shapely
    import country
    import sources as src
    from shapely.geometry import box
    plan, outline, tiles = _neighbour_country(monkeypatch)
    reach = country.partner_reach(plan)
    data_shape = outline.union(outline.buffer(80).intersection(box(500000, 299000, 502000, 301000))).difference(
        box(501400, 301400, 501600, 301600))
    boxes = {n: dict(found) for n, found in
             country.neighbour_boxes(plan, tiles, country.reach_shape(outline, plan.grid, reach)).items()}
    assert set(boxes) == {"east", "north", "far", "any"} and boxes["far"] == {}
    plan.nmpt = "mark"
    layers = country._neighbour_layers({"S": plan}, {"S": tiles})
    grids = {id(layer): grid for layer, _, grid in layers}
    assert [(label, layer.folder) for layer, label, _ in layers] == [
        ("gap fill (east name)", "test/east"), ("gap fill (east name)", "test/east-dsm"),
        ("gap fill (north name)", "test/north"), ("gap fill (any name)", "test/any")]
    windows = {n: 0 for n in boxes}
    for tile in tiles:
        if not country._at_border(tile.grid):
            assert all(tile.name not in found for found in boxes.values())
            continue
        g = copy.copy(tile.grid)
        g.area_shape = country.reach_shape(outline, g, reach)  # as country.tile_plan gives a border tile
        cols, rows = np.meshgrid(np.arange(g.width), np.arange(g.height))
        inside = shapely.contains_xy(data_shape, g.left + (cols + 0.5) * g.res, g.top - (rows + 0.5) * g.res)
        path = str(tmp_path / f"{tile.name}.npy")
        np.save(path, np.where(inside, 100.0, np.nan).astype(np.float32))
        gaps = src.filling.border_gaps(path, None, g)
        for n in boxes:
            neighbour = src.SOURCES[n]
            window = src.filling.neighbour_window(neighbour, g, gaps)
            if window is None:
                continue
            windows[n] += 1
            r, c = window
            left, top = g.left + c.start * g.res, g.top - r.start * g.res
            right, bottom = g.left + c.stop * g.res, g.top - r.stop * g.res
            b_left, b_bottom, b_right, b_top = boxes[n][tile.name]
            eps = 1e-6
            assert b_left - eps <= left and b_bottom - eps <= bottom and right <= b_right + eps and top <= b_top + eps
            sub = src.filling._subgrid(g, window)
            for layer in (neighbour.nmt, neighbour.nmpt):
                if layer is not None:
                    assert set(layer.tiles(sub)) <= set(layer.tiles(grids[id(layer)])), (n, tile.name)
    assert windows["far"] == 0 and min(windows["east"], windows["north"], windows["any"]) >= 2
    # One call of download_layers per resolution: the source's own layers over the footprint, the neighbours'
    # over their grids, the blocks of big files in squares of PREFETCH_GROUP_M
    calls = []
    monkeypatch.setattr(src, "download_layers", lambda layers, grid, cache_dir, update, group_m=None: calls.append(
        (layers, grid, group_m)))
    said = []
    country._prefetch({"S": plan}, said.append, across=True, tiles={"S": tiles})
    [(passed, grid, group_m)] = calls
    assert group_m == country.PREFETCH_GROUP_M
    assert passed[:2] == [(plan.source.nmt, "terrain"), (src.WATER_MASK, "water mask")]
    assert [(layer.folder, label) for layer, label, _ in passed[2:]] == [
        (layer.folder, label) for layer, label, _ in layers]
    assert grid.area_shape.equals(country.reach_shape(outline, plan.grid, reach))
    assert said == ["Prefetch at 10 m: terrain, water mask, gap fill (east name), gap fill (north name), "
                    "gap fill (any name)"]
    calls.clear()
    country._prefetch({"S": plan}, said.append, across=False, tiles={"S": tiles})  # a study area: its own only
    assert [entry[1] for entry in calls[0][0]] == ["terrain", "water mask"]


def test_slovakia_counted_with_the_recount_options():
    """Slovakia's options for the recount (the user's decisions of 2026-11-07/08): the surface model marking the
    lines over trees and buildings, the no-fall zone of 5 m and A-frames of 2 m; every band's search takes them
    (form_params), and the configuration's hash follows them (the tiles of the pilot are counted again)."""
    import country
    slovakia = country.COUNTRIES["slovakia"]
    assert slovakia.options == {"nmpt": "mark", "water": "fill", "coastline": "copernicus", "fill_gaps": "on",
                                "end_zone": 5, "anchor_lift": 2}
    assert not slovakia.study and slovakia.bands == country.PROFILE.bands
    for band in slovakia.bands:
        params = country.form_params(slovakia, band)
        assert (params["nmpt"], params["end_zone"], params["anchor_lift"]) == ("mark", 5, 2)
    pilot = {**slovakia.config(), "options": {"nmpt": "off", "water": "fill", "coastline": "copernicus",
                                              "fill_gaps": "on"}}
    assert country.config_hash(slovakia.config(), "a") != country.config_hash(pilot, "a")


# The sha256 of the outline (area.geojson) Slovakia's two profiles were counted with in round 5 (C:\fal-data\lead and
# C:\fal-data\user, 2026-11-10/11), and the config hash the tiles of the profile chosen on 2026-11-12 carry
LEAD_AREA_SHA256 = "548f7c2a2a7f3e16aa9e8ee20003d69a4352d66c918ec2b3a7efd440b117a92e"
LEAD_CONFIG_HASH = "ff82cd754b961fc44ee99b6bb386924ad519501a40759936d84714265c9d1503"


def test_profile_is_the_chosen_one():
    """PROFILE is the profile the user chose on 2026-11-12: S 30-300 m at 1 m, M 300-1000 m at 2 m, L1 1-2 km at 3 m
    and L2 2-5 km at 5 m, all sag and in the layer, no control band; Slovakia's configuration with it has the config
    hash of the tiles counted with that profile (so they are used as they are: a change of the profile, of
    Slovakia's options or of obstacles.RULE fails here and counts the country again)."""
    import country
    assert [(b.name, b.lengths, b.resolution, b.model, b.slope_threshold, b.core_m, b.layer)
            for b in country.PROFILE.bands] == [("S", (30, 300), 1.0, "sag", 60, 5000, True),
                                                ("M", (300, 1000), 2.0, "sag", 60, 10000, True),
                                                ("L1", (1000, 2000), 3.0, "sag", 55, 10000, True),
                                                ("L2", (2000, 5000), 5.0, "sag", 45, 20000, True)]
    assert country.PROFILE.tension == ((300, 2.5), (1500, 6.0), (5000, 15.0))
    assert country.PROFILE.rig == {"webbing_weight": 41.0, "stretch": 2.1}
    assert country.config_hash(country.COUNTRIES["slovakia"].config(), LEAD_AREA_SHA256) == LEAD_CONFIG_HASH


def test_compare_without_a_control_band(env, full, tmp_path, capsys):
    """compare of a country whose bands are all in the layer (the profile's since 2026-11-12): a plain message,
    exit code 1, no compare.json; a control band given or found takes the layer band holding its lengths."""
    import shutil
    import country
    data = str(tmp_path / "data")
    folder = os.path.join(data, "countries", ID)
    shutil.copytree(os.path.join(full["data"], "countries", ID), folder)
    path = os.path.join(folder, "country.json")
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    state["config"]["bands"] = [b for b in state["config"]["bands"] if b["layer"]]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    if os.path.exists(os.path.join(folder, "compare.json")):  # test_status_and_compare's
        os.remove(os.path.join(folder, "compare.json"))
    capsys.readouterr()
    assert _country("compare", ID, "--data-dir", data) == 1
    assert "has no control band" in capsys.readouterr().out
    assert not os.path.exists(os.path.join(folder, "compare.json"))
    c = country.Country.from_config(env["config"])
    assert [b.name for b in country._compared_bands(c, None, None)] == ["C", "S"]
    assert [b.name for b in country._compared_bands(c, "C", "M")] == ["C", "M"]
    with pytest.raises(country.CountryError, match="holds the lengths"):
        country._compared_bands(c, "M", None)  # a layer band given as the control: no other layer band holds it


def test_end_zone_reaches_the_pair_search(env, tmp_path, monkeypatch):
    """A country's end_zone and anchor_lift go from country.json through the band's plan into its tiles' line
    search (search._pair_search: find_valid_lines with the zone's buckets), as Slovakia's recount takes them."""
    import shutil
    import country
    import linesearch
    import search
    config = {**env["config"], "options": {**env["config"]["options"], "end_zone": 5, "anchor_lift": 2}}
    data = str(tmp_path / "data")
    folder = os.path.join(data, "countries", ID)
    os.makedirs(folder)
    shutil.copyfile(config["area"], os.path.join(folder, "area.geojson"))
    c = country.Country.from_config(config)
    band = c.band("S")
    plan = country.band_plan(c, band, folder, data)
    assert (plan.end_zone, plan.lift) == (5.0, 2.0)
    os.makedirs(plan.paths.work, exist_ok=True)
    seen = {}

    def find_valid_lines(*args, **kwargs):
        seen.update(kwargs)
        return None
    monkeypatch.setattr(linesearch, "find_valid_lines", find_valid_lines)
    search.count_tile(plan, search.prepare_data(plan, statistics=False, shore="none"), None, lambda part: None,
                      country.tension_table(c, band, plan))
    assert (seen["end_zone"], seen["lift"], seen["zones"]) == (5.0, 2.0, (0.0, 5.0))


def test_disk_check_counts_the_prefetch(env, monkeypatch, capsys):
    """_run's free-disk check counts what the prefetch would download into the cache (prefetch_bytes: the layers'
    estimate on the grids the prefetch fetches) besides the work folders: a layer with more still to download than
    the disk has free is refused before any download, the message naming both parts; a cached one passes (the run
    goes on to the prefetch)."""
    import re
    from types import SimpleNamespace
    import country
    import sources as src

    class Reached(Exception):
        pass

    def prefetch(*args, **kwargs):
        raise Reached
    monkeypatch.setattr(country, "_prefetch", prefetch)
    free = 2 << 30
    monkeypatch.setattr(country.shutil, "disk_usage", lambda path: SimpleNamespace(total=10 * free, used=9 * free,
                                                                                   free=free))
    data = _data_dir(env, "disk-check")
    with monkeypatch.context() as m:  # the elevation file as a layer of 5 GB not cached yet
        m.setattr(src.FileLayer, "missing", lambda self, grid, cache_dir, update: self.tiles(grid))
        m.setattr(src.FileLayer, "bytes_per_tile", lambda self: 5e9)
        capsys.readouterr()
        assert country.run(ID, data, processes=0, yes=True) == 1
    out = capsys.readouterr().out
    assert "The prefetch downloads about 4.7 GiB into the cache" in out
    assert "Not enough free disk" in out
    assert re.search(r"the work folders need about [\d.]+ GiB and the prefetch about 4\.7 GiB in the cache", out)
    with pytest.raises(Reached):  # cached: nothing to download, the work folders fit
        country.run(ID, data, processes=0, yes=True)
    assert "The prefetch downloads about 0.0 GiB" in capsys.readouterr().out
