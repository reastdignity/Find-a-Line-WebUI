"""A tiled run is taken up only by a search that would cut the same tiles: beside the search's hash, a run's
progress.json keeps the grid, the tiles' cores, a checksum of the area's outline (search._cut_of), the obstacle rule
and the results version (search.RESULTS_VERSION, with the digest of the regression set's pinned values noted beside
it). A search whose plan differs in any of them leaves the run alone and opens a run of its own; a run of before
without them is not taken up (tests/test_search_findings.py).

Offline, on the tests' clip (tests/data/zabi_kon_nmt.tif) with tiles of 150 m; the only process started is one
`spawn` child that plans a search (ended in a `finally`, tests/test_run_hold.py's `children`)."""

import collections
import glob
import hashlib
import json
import math
import os
import shutil
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import area as ar  # noqa: E402
import obstacles  # noqa: E402
import search  # noqa: E402
from params import SearchParams  # noqa: E402
from test_offline import OFFLINE_ENV  # noqa: E402
from test_run_hold import answer, children, let_go_under  # noqa: E402

DATA = os.path.join(REPO, "tests", "data")
REGRESSION = os.path.join(REPO, "tests", "regression.json")
W, S, E, N = 19.7522, 50.1546, 19.7590, 50.1580  # the clip's square (tests/test_offline.py's _resume_scene)
SQUARE = (W, S, E, N)
DX, DY = E - W, N - S
HOLE_M = 120  # the side of the hole cut where most lines start
CUT_KEYS = ("grid", "cores", "outline", "obstacles", "results")


@pytest.fixture
def offline(monkeypatch, tmp_path):
    for key, value in OFFLINE_ENV.items():
        monkeypatch.setenv(key, value)
    yield
    let_go_under(tmp_path)  # the runs this process still holds (a search_lines without save_run keeps its run)


def _write(path, box, hole=None):
    """An area file: a WGS84 box (west, south, east, north), with a hole (another box) when given."""
    def ring(b):
        w, s, e, n = b
        return [[w, s], [e, s], [e, n], [w, n], [w, s]]
    rings = [ring(box)] + ([ring(hole)[::-1]] if hole else [])
    path.write_text(json.dumps({"type": "Feature", "properties": {},
                                "geometry": {"type": "Polygon", "coordinates": rings}}))
    return str(path)


def _params(area_path, **values):
    return SearchParams(**{"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "area": area_path,
                           "max_length": 150, "tile_size": 150, "water": "off", "fill_gaps": "off", "no_html": True,
                           **values})


def _paths(folder):
    paths = search.Paths(str(folder), os.path.join(str(folder), "work"))
    os.makedirs(paths.work, exist_ok=True)
    return paths


def _planned(params, folder, said=None, **planning):
    plan = search.plan_search(params, _paths(folder), lambda kind, text: said.append(text) if said is not None else None,
                              **planning)
    assert plan.tiles
    return plan


def _stored(values):
    return json.loads(json.dumps(values))


def _state(folder):
    with open(os.path.join(folder, "progress.json"), encoding="utf-8") as f:
        return json.load(f)


def _bytes(folder):
    with open(os.path.join(folder, "progress.json"), "rb") as f:
        return f.read()


def _runs(folder):
    runs = os.path.join(str(folder), "runs")
    return sorted(n for n in os.listdir(runs) if not n.startswith(("_", "."))) if os.path.isdir(runs) else []


def _session(params, folder, said=None):
    """A new session of the search in the data folder, not saved: (its lines, None when it found none; its run's
    folder)."""
    before = set(_runs(folder))
    plan = _planned(params, folder, said)
    try:
        lines, run = search.search_lines(plan)
    except search.SearchError as error:
        assert error.code == "no_lines"
        (new,) = set(_runs(folder)) - before or [None]
        return None, new and os.path.join(str(folder), "runs", new)
    return lines, run["path"]


def _stopped(params, folder):
    """The search computed tile by tile and stopped before its last tile was saved (its last tile file removed):
    the run's folder."""
    _, run = _session(params, folder)
    tiles = glob.glob(os.path.join(run, "tiles", search.TILE_FILE.format("*")))
    os.remove(max(tiles, key=lambda p: int(os.path.basename(p).split(".")[0])))
    return run


def _anchors(lines):
    """The lines by their anchors, each counted."""
    if lines is None:
        return collections.Counter()
    c = lines.results.columns
    return collections.Counter(tuple(a1 + a2) for a1, a2 in zip(c["anchor1"].tolist(), c["anchor2"].tolist()))


_FRESH = {}  # (box, hole) -> the anchors of a search of that area in an empty data folder


def _fresh(tmp_path, box, hole=None):
    if (box, hole) not in _FRESH:
        folder = tmp_path / f"fresh{len(_FRESH)}"
        lines, _ = _session(_params(_write(tmp_path / f"fresh{len(_FRESH)}.geojson", box, hole)), folder)
        _FRESH[box, hole] = _anchors(lines)
    return _FRESH[box, hole]


def _hole(tmp_path):
    """A box of HOLE_M inside the square where most lines of the square start (their first anchor)."""
    _fresh(tmp_path, SQUARE)
    starts = [key[:2] for key, n in _FRESH[SQUARE, None].items() for _ in range(n)]
    dlat = HOLE_M / 111_200
    dlon = HOLE_M / (111_320 * math.cos(math.radians((S + N) / 2)))
    best, hole = -1, None
    for lat, lon in sorted(set(starts)):
        box = (lon - dlon / 2, lat - dlat / 2, lon + dlon / 2, lat + dlat / 2)
        if box[0] <= W or box[2] >= E or box[1] <= S or box[3] >= N:
            continue
        inside = sum(box[0] <= o <= box[2] and box[1] <= a <= box[3] for a, o in starts)
        if inside > best:
            best, hole = inside, box
    assert best > len(starts) / 2  # most lines start there
    return hole


# --- C1: what a run keeps ---------------------------------------------------------------------------------------------

def test_a_run_keeps_what_its_tiles_were_cut_from(tmp_path, offline):
    """progress.json of a tiled run holds, beside the hash, the grid (bounds, width, height, resolution, CRS), the
    tiles' cores in their order, the checksum of the area's outline on the grid's CRS (the shape the tiles' masks are
    burned from), the obstacle rule (none without a surface model) and the results version; the "done" mark of the
    saved run keeps them."""
    from test_offline import _tiled_search
    params = _params(_write(tmp_path / "area.geojson", SQUARE))
    plan = _planned(params, tmp_path / "plan")
    grid = plan.grid
    expected = {"grid": {"bounds": list(grid.bounds), "width": grid.width, "height": grid.height, "res": grid.res,
                         "crs": grid.crs},
                "cores": [list(core) for core, _ in plan.tiles],
                "outline": ar.outline_checksum(ar.project(plan.area.geometry, "EPSG:4326", plan.crs)),
                "obstacles": None, "results": search.RESULTS_VERSION}
    run = search._open_run(plan)
    assert {k: _state(run["path"]).get(k) for k in expected} == _stored(expected)
    search._release_run(run, saved=False)
    saved = _tiled_search(params, tmp_path / "plan")
    assert os.path.normcase(saved) == os.path.normcase(run["path"])
    state = _state(saved)
    assert state["status"] == "done" and {k: state[k] for k in expected} == _stored(expected)


# --- C2: a run is taken up only when today's search cuts the same -------------------------------------------------------

def test_a_run_not_taken_up_changes_nothing_of_the_plan(tmp_path, offline, monkeypatch):
    """A run of the same search kept with another tile size and cut from something else (here: another results
    version) is left alone: its progress.json as it was, no hold kept, and the plan keeps its own tile size and
    tiles. The same run cut as today's search would cut it at that size is taken up, and only then does the plan
    take its tile size and its tiles."""
    path = _write(tmp_path / "area.geojson", SQUARE)
    folder = tmp_path / "data"
    version = search.RESULTS_VERSION
    monkeypatch.setattr(search, "RESULTS_VERSION", version + 1)
    other = search._open_run(_planned(_params(path, tile_size=300), folder))
    search._release_run(other, saved=False)
    monkeypatch.setattr(search, "RESULTS_VERSION", version)
    state = _bytes(other["path"])
    plan = _planned(_params(path), folder)
    tiles = plan.tiles
    run = search._open_run(plan)
    assert run["path"] != other["path"] and _bytes(other["path"]) == state
    assert search._lock_key(os.path.join(str(folder), "runs"), other["id"]) not in search._held_runs
    assert plan.tile_core == 150 and plan.tiles is tiles
    search._release_run(run, saved=False)
    shutil.rmtree(run["path"])
    wide = _planned(_params(path, tile_size=300), folder)
    kept = search._open_run(wide)
    search._release_run(kept, saved=False)
    plan = _planned(_params(path), folder)
    assert search._open_run(plan)["path"] == kept["path"]
    assert plan.tile_core == 300 and [c for c, _ in plan.tiles] == [c for c, _ in wide.tiles]


VARIANTS = {  # the area file of the stopped run -> the area file of the next search (boxes, or "hole")
    "grown to the west": ((W + 0.3 * DX, S, E, N), SQUARE),
    "grown to the south": ((W, S + 0.2 * DY, E, N), SQUARE),
    "shrunk from the south": (SQUARE, (W, S + 0.2 * DY, E, N)),
    "grown from the north-west corner": ((W, S + 0.45 * DY, W + 0.55 * DX, N), SQUARE),
    "grown from the south-east corner": ((W + 0.45 * DX, S, E, S + 0.55 * DY), SQUARE),
    "grown both ways": ((W + 0.3 * DX, S + 0.2 * DY, E, N), SQUARE),
    "a hole where most lines start": ("hole", SQUARE),
}


@pytest.mark.parametrize("change", list(VARIANTS))
def test_a_changed_area_file_gives_the_lines_of_its_own_area(change, tmp_path, offline):
    """The area file changed between a search stopped before its last tile and the next search of the same
    request (the same path, the same options): the next search gives exactly the lines of a search of the new area
    in an empty data folder, and leaves the stopped run's folder as it was."""
    before, after = VARIANTS[change]
    path = tmp_path / "area.geojson"
    _write(path, *((SQUARE, _hole(tmp_path)) if before == "hole" else (before,)))
    folder = tmp_path / "data"
    first = _stopped(_params(str(path)), folder)
    state, tiles = _bytes(first), sorted(os.listdir(os.path.join(first, "tiles")))
    _write(path, after)
    lines, run = _session(_params(str(path)), folder)
    assert _anchors(lines) == _fresh(tmp_path, after)
    assert os.path.normcase(run) != os.path.normcase(first)
    assert _bytes(first) == state and sorted(os.listdir(os.path.join(first, "tiles"))) == tiles


def test_an_unchanged_area_file_resumes_its_run(tmp_path, offline, monkeypatch):
    """The control of the test above: with the area file unchanged the stopped run is taken up, its finished tiles
    loaded and only its last tile computed, and its lines are those of a search in an empty data folder."""
    path = _write(tmp_path / "area.geojson", SQUARE)
    folder = tmp_path / "data"
    first = _stopped(_params(path), folder)
    computed = []
    real = search._lines
    monkeypatch.setattr(search, "_lines", lambda *args, **kwargs: computed.append(1) or real(*args, **kwargs))
    said = []
    lines, run = _session(_params(path), folder, said)
    assert run == first and len(computed) == 1
    assert any(text.startswith(f"Resuming run {os.path.basename(first)}") for text in said)
    monkeypatch.setattr(search, "_lines", real)
    assert _anchors(lines) == _fresh(tmp_path, SQUARE)


# --- C5: the outline's checksum ---------------------------------------------------------------------------------------

def plans_the_cut(conn, data, area_path):
    """In a child: plans the search of the area file in its own data folder and sends what its tiles are cut from."""
    os.environ.update(OFFLINE_ENV)
    plan = _planned(_params(area_path), data)
    conn.send(_stored(search._cut_of(plan, plan.tiles)))


def test_the_outlines_checksum_is_the_same_in_two_processes(tmp_path, offline):
    """The same request planned in two processes gives the same record of what its tiles are cut from, the
    outline's checksum with it; a hole in the area inside its unchanged box keeps the grid and the cores and changes
    the checksum."""
    path = _write(tmp_path / "area.geojson", SQUARE)
    with children() as start:
        process, conn = start(plans_the_cut, str(tmp_path / "child"), path)
        theirs = answer(conn)
        process.join(60)
    plan = _planned(_params(path), tmp_path / "parent")
    ours = _stored(search._cut_of(plan, plan.tiles))
    assert theirs == ours and len(ours["outline"]) == 64
    hole = (W + 0.4 * DX, S + 0.4 * DY, W + 0.5 * DX, S + 0.5 * DY)
    plan = _planned(_params(_write(tmp_path / "holed.geojson", SQUARE, hole)), tmp_path / "parent")
    holed = _stored(search._cut_of(plan, plan.tiles))
    assert holed["grid"] == ours["grid"] and holed["cores"] == ours["cores"] and holed["outline"] != ours["outline"]


def test_an_osm_areas_outline(tmp_path, monkeypatch):
    """An area built from OpenStreetMap data (cliffs within a box, the theme tiles canned): planned twice in one
    process, the same checksum, the one its run keeps; after the cliff moved in the theme tiles the outline's
    checksum differs and the search opens a run of its own, the run before left as it was."""
    import cache
    import osm
    from test_data_record import _cliffs_run
    params, folder, cache_dir, kept = _cliffs_run(tmp_path, monkeypatch)
    try:
        data = tmp_path / "data"
        cuts = []
        for _ in range(2):
            plan = _planned(params, data)
            cuts.append(_stored(search._cut_of(plan, plan.tiles)))
        assert cuts[0] == cuts[1] == {k: _state(folder)[k] for k in CUT_KEYS}
        state = _bytes(folder)
        for relative in kept["area"]["paths"]:
            tile = os.path.join(cache_dir, *relative.split("/"))
            with open(tile, encoding="utf-8") as f:
                (feature,) = json.load(f)["features"]
            moved = [[lon + 0.0006, lat] for lon, lat in feature["geometry"]["coordinates"]]
            osm.write_tile(tile, [{**feature, "geometry": {**feature["geometry"], "coordinates": moved}}])
            cache.record(cache_dir, tile, "ok", "https://overpass.example/api")
        plan = _planned(params, data)
        assert _stored(search._cut_of(plan, plan.tiles))["outline"] != cuts[0]["outline"]
        run = search._open_run(plan)
        assert os.path.normcase(run["path"]) != os.path.normcase(folder) and _bytes(folder) == state
    finally:
        let_go_under(tmp_path)


# --- C7: another obstacle rule or results version -------------------------------------------------------------------

def test_another_rule_or_results_version_is_another_run(tmp_path, offline, monkeypatch):
    """A search with a surface model records the obstacle rule; after obstacles.RULE changed, and after the results
    version changed (each apart), the search opens a run of its own and leaves the other untouched; unchanged, it
    takes its run up."""
    params = _params(_write(tmp_path / "area.geojson", SQUARE), surface_file=os.path.join(DATA, "zabi_kon_nmpt.tif"))
    folder = tmp_path / "data"
    plan = _planned(params, folder)
    assert plan.obstacles == obstacles.RULE and plan.obstacles is not None
    run = search._open_run(plan)
    assert _state(run["path"])["obstacles"] == _stored(obstacles.RULE)
    state = _bytes(run["path"])
    rule = dict(obstacles.RULE)
    monkeypatch.setattr(obstacles, "RULE", {**rule, "min_height": rule["min_height"] + 1})
    other = search._open_run(_planned(params, folder))
    assert other["path"] != run["path"] and _bytes(run["path"]) == state
    monkeypatch.setattr(obstacles, "RULE", rule)
    monkeypatch.setattr(search, "RESULTS_VERSION", search.RESULTS_VERSION + 1)
    third = search._open_run(_planned(params, folder))
    assert third["path"] not in (run["path"], other["path"]) and _bytes(run["path"]) == state
    monkeypatch.setattr(search, "RESULTS_VERSION", search.RESULTS_VERSION - 1)
    assert search._open_run(_planned(params, folder))["path"] == run["path"] and _bytes(run["path"]) == state


# --- C8: the results version ----------------------------------------------------------------------------------------

PINNED = ("csv_sha256", "anchors", "open", "checked", "lines", "spots")  # of each entry's "expected"; absent: null


def results_digest(path: str = REGRESSION) -> str:
    """The digest of the results tests/regression.json pins: for every entry, its id sorted as text, the values of
    PINNED of its "expected" in that order (null where an entry has none), as compact JSON; the first 16 hex digits
    of its sha256. Seconds and notes (rewritten by an update) are not part of it."""
    with open(path, encoding="utf-8") as f:
        tests = json.load(f)
    values = [[test_id, [(tests[test_id].get("expected") or {}).get(name) for name in PINNED]]
              for test_id in sorted(tests)]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()[:16]


def test_the_results_version_follows_the_pinned_results():
    """search.RESULTS_DIGEST is the digest of the results the regression set pins: a re-baseline that changes one
    changes the digest, and then search.RESULTS_VERSION is raised by one with the new digest noted beside it."""
    digest = results_digest()
    assert digest == search.RESULTS_DIGEST, (
        f"tests/regression.json pins other results than search.RESULTS_DIGEST was noted for (digest {digest}): raise "
        f"search.RESULTS_VERSION (now {search.RESULTS_VERSION}) by one and note {digest} in search.RESULTS_DIGEST; an "
        f"unfinished tiled run is not taken up across a results version (docs/regression-tests.md)")


def test_the_digest_reads_only_the_pinned_results(tmp_path):
    """Seconds and notes do not move the digest; a pinned checksum or count does, and so does a new entry."""
    with open(REGRESSION, encoding="utf-8") as f:
        tests = json.load(f)
    first = sorted(tests)[0]
    copy = tmp_path / "regression.json"

    def digest(changed):
        copy.write_text(json.dumps(changed), encoding="utf-8")
        return results_digest(str(copy))
    same = json.loads(json.dumps(tests))
    same[first] = {**same[first], "seconds": 999.9, "notes": "another note"}
    assert digest(same) == results_digest()
    for name, value in (("csv_sha256", "0" * 64), ("lines", -1)):
        changed = json.loads(json.dumps(tests))
        changed[first]["expected"][name] = value
        assert digest(changed) != results_digest()
    assert digest({**tests, "R9999": {"expected": {"lines": 1}}}) != results_digest()


# --- F5: a kept tile size larger than the plan's own ----------------------------------------------------------------

BIG = (W - 2 * DX, S - 2 * DY, E + 2 * DX, N + 2 * DY)  # five squares a side: tiles of 500 m and more (no step 1 runs)


def _kept_run(path, folder, tile_size):
    """A run of the search opened with this tile size (no limits, no budget) and let go: its folder."""
    run = search._open_run(_planned(_params(path, tile_size=tile_size), folder))
    search._release_run(run, saved=False)
    return run["path"]


def _left_alone(plan, kept, state):
    """_open_run of the plan opens a run of its own, leaves the kept run as it was and keeps the plan's tile size; the
    new run is let go and removed."""
    size, tiles = plan.tile_core, plan.tiles
    run = search._open_run(plan)
    assert os.path.normcase(run["path"]) != os.path.normcase(kept) and _bytes(kept) == state
    assert plan.tile_core == size and plan.tiles is tiles
    search._release_run(run, saved=False)
    shutil.rmtree(run["path"])


def test_a_kept_tile_size_over_the_limits_is_not_taken_up(tmp_path, offline, monkeypatch):
    """With limits, a kept tile size larger than the plan's own that _check_tiles refuses for today's grid (a tile
    over grid_mpx_max with its overlap) is not taken up: the search opens a run of its own. A larger kept size within
    the limits is taken up, also when little memory is free now (the memory free is not what decides)."""
    from settings import Limits
    path = _write(tmp_path / "area.geojson", BIG)
    folder = tmp_path / "data"
    plan = _planned(_params(path, tile_size=500), folder)
    side = lambda core: (core + 2 * search._overlap(plan.params, plan.resolution)) / plan.resolution  # noqa: E731
    limits = Limits(grid_mpx_max=(side(1000) ** 2 + side(1500) ** 2) / 2 / 1e6)  # tiles of 1000 m fit, 1500 m not
    wide = _kept_run(path, folder, 1500)
    _left_alone(_planned(_params(path, tile_size=500), folder, limits=limits), wide, _bytes(wide))
    shutil.rmtree(wide)
    fitting = _kept_run(path, folder, 1000)
    monkeypatch.setattr(search, "available_memory", lambda: 10 ** 6)
    plan = _planned(_params(path, tile_size=500), folder, limits=limits)
    assert search._open_run(plan)["path"] == fitting and plan.tile_core == 1000


def test_a_kept_tile_size_over_the_slots_budget_is_not_taken_up(tmp_path, offline, monkeypatch):
    """A search on a compute slot's budget (plan_search's `memory`, as the worker's compute phase gets it, with the
    tile size of its download phase): a kept tile size over what tile_core_size allows for that budget is not taken
    up, whatever the memory free now; one within it is."""
    path = _write(tmp_path / "area.geojson", BIG)
    folder = tmp_path / "data"
    plan = _planned(_params(path, tile_size=500), folder)
    res, overlap = plan.resolution, search._overlap(plan.params, plan.resolution)
    side_px = (1250 + 2 * overlap) / res  # a budget whose tiles are 1000 m (tile_core_size: steps of 500 m)
    budget = int(side_px ** 2 * search.memory_needed(1, 0) / search.TILE_MEMORY_SHARE) + 1
    sized = plan.params.model_copy(update={"tile_size": None})
    assert search.tile_core_size(sized, res, None, budget) == 1000
    wide = _kept_run(path, folder, 1500)
    monkeypatch.setattr(search, "available_memory", lambda: 10 ** 13)
    _left_alone(_planned(_params(path, tile_size=500), folder, memory=budget), wide, _bytes(wide))
    shutil.rmtree(wide)
    fitting = _kept_run(path, folder, 1000)
    monkeypatch.setattr(search, "available_memory", lambda: 10 ** 6)
    plan = _planned(_params(path, tile_size=500), folder, memory=budget)
    assert search._open_run(plan)["path"] == fitting and plan.tile_core == 1000


def test_a_kept_tile_size_without_limits_or_budget_is_taken_up(tmp_path, offline, monkeypatch):
    """Without limits and without a budget (the command line) a larger kept tile size is taken up as before, with
    little memory free too."""
    path = _write(tmp_path / "area.geojson", BIG)
    folder = tmp_path / "data"
    wide = _kept_run(path, folder, 1500)
    monkeypatch.setattr(search, "available_memory", lambda: 10 ** 6)
    plan = _planned(_params(path, tile_size=500), folder)
    assert search._open_run(plan)["path"] == wide and plan.tile_core == 1500
