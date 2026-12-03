"""The default slope threshold by the working grid (the user's decision of 2026-12-02, docs/roadmap.md): not set
by default, resolved by search.plan_search once the resolution is known (params.with_slope): 45° on a grid finer
than 30 m, 35° on one of 30 m or coarser, whatever the source; a threshold given always holds (also 45 on a 30 m
grid: the command line, a request's JSON, a run's own value for its profiles and patches). Every reader after the
plan sees the number: the limits, the printed line, step 2, the advice, run.json, the hash of a tiled search,
which on a finer grid stays as it was. The form shows the field unset (the kit's "default"), its help says both
values."""

import gc
import hashlib
import json
import os
import sys

import numpy as np
import pytest
import rasterio as rio
from rasterio.transform import from_origin

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import jobs as jb  # noqa: E402
import messages  # noqa: E402
import params as pm  # noqa: E402
import search  # noqa: E402
import web  # noqa: E402
from settings import Limits  # noqa: E402
from test_offline import OFFLINE_ENV  # noqa: E402

LEFT, TOP, SIZE, PIXEL = 500000.0, 300000.0, 40, 30.0  # a made-up valley on a 30 m grid, EPSG:2180
WALL = np.tan(np.radians(40)) * PIXEL  # metres a 40° wall drops from one 30 m pixel to the next


@pytest.fixture(scope="module")
def offline():
    with pytest.MonkeyPatch.context() as patch:
        for key, value in OFFLINE_ENV.items():
            patch.setenv(key, value)
        yield


def valley(tmp_path) -> str:
    """A raster of 30 m pixels: a valley whose walls are 40° steep (no pixel at 45°), its floor 4 pixels wide."""
    column = np.full(SIZE, 300.0)
    column[14:18] = 300.0 - WALL * np.arange(1, 5)
    column[18:22] = 300.0 - WALL * 4
    column[22:26] = 300.0 - WALL * np.arange(4, 0, -1)
    z = np.tile(column, (SIZE, 1)) + 0.01 * np.arange(SIZE)[:, None]
    path = str(tmp_path / "valley.tif")
    with rio.open(path, "w", driver="GTiff", width=SIZE, height=SIZE, count=1, dtype="float32", crs="EPSG:2180",
                  transform=from_origin(LEFT, TOP, PIXEL, PIXEL)) as dst:
        dst.write(z.astype(np.float32), 1)
    return path


def _plan(tmp_path, events=None, limits=None, **values) -> search.Plan:
    params = pm.SearchParams(**{**dict(elevation_file=valley(tmp_path), northing=TOP - SIZE * PIXEL / 2,
                                       easting=LEFT + SIZE * PIXEL / 2, radius=450, nmpt="off", water="off",
                                       fill_gaps="off", min_length=60, max_length=400, ortho="never",
                                       name="valley"), **values})
    paths = search.Paths(str(tmp_path / "data"), str(tmp_path / "data" / "work"))
    os.makedirs(paths.work, exist_ok=True)
    emit = (lambda kind, text: events.append(text)) if events is not None else (lambda kind, text: None)
    return search.plan_search(params, paths, emit, limits=limits)


def test_the_default_by_the_grid():
    """45° below 30 m, 35° at 30 m and coarser; the field itself unset, its bound unchanged."""
    assert pm.SearchParams.model_fields["slope_threshold"].default is None
    assert pm.SearchParams(lat=50, lon=19).slope_threshold is None
    assert [pm.slope_default(r) for r in (1, 2, 10, 29.9, 30, 30.5, 90)] == [45, 45, 45, 45, 35, 35, 35]
    for bad in (0, -5, 91):
        with pytest.raises(ValueError):
            pm.SearchParams(lat=50, lon=19, slope_threshold=bad)


def test_a_given_threshold_holds():
    """with_slope keeps every given value, 45 on a 30 m grid too; a default takes the spelling of before: the int 45
    of a model made without the field (a web request), 45.0 of the command line (its argparse default validated)."""
    for value in (45, 45.0, 30, 60.5):
        p = pm.with_slope(pm.SearchParams(lat=50, lon=19, slope_threshold=value), 30.0)
        assert p.slope_threshold == value
    web_request = pm.with_slope(pm.SearchParams(lat=50, lon=19), 2.0)
    assert web_request.slope_threshold == 45 and type(web_request.slope_threshold) is int
    assert json.dumps(web_request.model_dump()["slope_threshold"]) == "45"
    [cli], _ = pm.parse_cli(["--lat", "50", "--lon", "19"])
    assert cli.slope_threshold is None
    assert json.dumps(pm.with_slope(cli, 2.0).slope_threshold) == "45.0"
    assert pm.with_slope(cli, 30.0).slope_threshold == 35.0
    [given], _ = pm.parse_cli(["--lat", "50", "--lon", "19", "--slope-threshold", "45"])
    assert pm.with_slope(given, 30.0).slope_threshold == 45.0
    points, _ = pm.parse_cli(["--point", "50,19", "--point", "50.1,19.1"])
    assert all(p._from_cli and p.slope_threshold is None for p in points)
    # a request's JSON (the form, "Search again" of a job: its stored request) and a saved run's own value (profiles,
    # 3D patches: search._run_values of its run.json, also one made before this change with 45)
    assert pm.with_slope(jb.search_params({"params": {"lat": 50, "lon": 19, "slope_threshold": 45}}), 30).slope_threshold == 45
    assert pm.with_slope(jb.search_params({"params": {"lat": 50, "lon": 19}}), 30).slope_threshold == 35
    meta = {"params": {"resolution": 30.0, "min_length": 30, "max_length": 300, "max_anchor_diff": 5,
                       "max_anchor_diff_m": 50, "slope_threshold": 45, "water": "fill", "coastline": "overpass",
                       "shore_buffer": 20, "fill_gaps": "on", "model": "formula", "nmpt": None,
                       "rigging": {"pretension": 2.5, "stretch": 5, "webbing_weight": 70, "athlete_mass": 80,
                                   "fall_zone": 6}},
            "source": {"id": "europe"}}
    old_run = pm.SearchParams(lat=50, lon=19, **search._run_values(meta))
    assert pm.with_slope(old_run, 30.0).slope_threshold == 45


def test_hash_on_a_finer_grid_as_before():
    """The hash a tiled search resumes by (and the 2 % sample's seed) of a search without a threshold on a 2 m grid is
    the hash of before (pinned: tests/test_search_findings.py's, computed on the code of before), from a request and
    from the command line; on a 30 m grid the threshold is 35 and the hash another (an unfinished tiled 30 m search
    of before starts again)."""
    from types import SimpleNamespace
    plan = lambda p, res: SimpleNamespace(params=pm.with_slope(p, res), source=SimpleNamespace(id="geoportal"),
                                          resolution=res, owner=None)
    web_request = pm.SearchParams(area="coast", within="osm:Gozo")
    [command_line], _ = pm.parse_cli(["--area", "coast", "--within", "osm:Gozo"])
    assert search._search_hash(plan(web_request, 2.0)) == "c2815824f4b9a796"
    assert search._search_hash(plan(command_line, 2.0)) == "31c28f8c91eecd44"
    assert search._search_hash(plan(web_request, 30.0)) != search._search_hash(plan(web_request, 2.0))


def test_the_plan_resolves_it(tmp_path, offline):
    """plan_search on the data's own 30 m grid (an elevation file of 30 m pixels, as the 30 m sources) and a 30 m grid
    over finer data, against a 10 m grid: the plan's params, the printed line, run.json's params and the advice."""
    events = []
    on_30 = _plan(tmp_path, events)  # the file's own resolution: 30 m
    assert on_30.resolution == 30 and on_30.params.slope_threshold == 35
    assert "Slope threshold: 35 degrees" in events
    assert search._run_params(on_30)["slope_threshold"] == 35
    assert messages.line_advice(on_30.params)[-1] == {"key": "slope", "value": 45}
    on_10 = _plan(tmp_path, resolution=10)
    assert on_10.params.slope_threshold == 45 and search._run_params(on_10)["slope_threshold"] == 45
    coarse = _plan(tmp_path, resolution=60)
    assert coarse.params.slope_threshold == 35
    given = _plan(tmp_path, slope_threshold=45)
    assert given.params.slope_threshold == 45 and search._run_params(given)["slope_threshold"] == 45


def test_the_spelling_through_the_plan(tmp_path, offline):
    """A resolved default is spelled through plan_search as the default of before: a float from the command line
    (45.0, its argparse default validated), the int from a request (45, the field's default kept as written), on a
    finer grid and at 30 m; run.json's JSON spells it so too. A given value keeps the spelling it was given in."""
    path = valley(tmp_path)
    paths = search.Paths(str(tmp_path / "data"), str(tmp_path / "data" / "work"))
    os.makedirs(paths.work, exist_ok=True)
    where = {"northing": TOP - SIZE * PIXEL / 2, "easting": LEFT + SIZE * PIXEL / 2, "radius": 450}
    common = {**where, "elevation_file": path, "nmpt": "off", "water": "off", "fill_gaps": "off", "ortho": "never",
              "name": "valley"}
    found = {}
    for res, value in ((10.0, 45), (30.0, 35)):
        argv = [a for k, v in {**common, "resolution": res}.items() for a in ("--" + k.replace("_", "-"), str(v))]
        [cli], _ = pm.parse_cli(argv)
        request = jb.search_params({"params": {**common, "resolution": res}})
        for kind, params in (("cli", cli), ("web", request)):
            plan = search.plan_search(params, paths, lambda kind, text: None)
            found[kind, res] = (plan.params.slope_threshold, type(plan.params.slope_threshold),
                                json.dumps(search._run_params(plan)["slope_threshold"]))
    assert found == {("cli", 10.0): (45, float, "45.0"), ("web", 10.0): (45, int, "45"),
                     ("cli", 30.0): (35, float, "35.0"), ("web", 30.0): (35, int, "35")}
    given = jb.search_params({"params": {**common, "resolution": 30.0, "slope_threshold": 45}})
    plan = search.plan_search(given, paths, lambda kind, text: None)
    assert json.dumps(plan.params.slope_threshold) == "45.0"  # a request's 45, validated as a float, as before


def test_a_cells_search_keeps_its_bytes(tmp_path, offline):
    """"Search a cell" of the highline layer (countcube.cell_request): a band's threshold equal to the default of its
    own grid is left out of the request, so what the form queues from it (request.ts fromRequest: a value equal to the
    schema's default is dropped; draw mode adds the buffer) plans as before 2026-12-02, when the form dropped the 45 of
    the field's default; a band's own threshold (60, 55) stays. Pinned: the sha256 of run.json's params of each band
    of country.PROFILE, computed on main 2b785542 with the same request and made-up data
    (local/opr-usa-2026-11-22/slope-30m/worker/cellhash.py); the hash of a tiled search was equal there too."""
    from types import SimpleNamespace

    import shapely

    import countcube as cc
    import country
    lat, lon, cell = 50.1559508, 19.7562722, 1 / 120
    s, w = lat - cell / 2, lon - cell / 2
    corners = np.array([[[s, w], [s, w + cell], [s + cell, w + cell], [s + cell, w]]])
    home = SimpleNamespace(source="europe", options={}, tension=country.PROFILE.tension, rig=country.PROFILE.rig)
    schema = {f["name"]: f for f in web.schema()}
    path = str(tmp_path / "dem.tif")
    with rio.open(path, "w", driver="GTiff", width=800, height=800, count=1, dtype="float32", crs="EPSG:2180",
                  transform=from_origin(546000, 266000, 50, 50)) as dst:
        dst.write(np.full((800, 800), 300.0, dtype=np.float32), 1)
    paths = search.Paths(str(tmp_path / "data"), str(tmp_path / "data" / "work"))
    os.makedirs(paths.work, exist_ok=True)
    pinned = {"S": "01f21654b03d8a09", "M": "9241afac9a27abbb", "L1": "1ece7c7a51e3a56e", "L2": "69ff1fe8b76310a4"}
    for band in country.PROFILE.bands:
        params = country.form_params(home, band)
        cube = SimpleNamespace(info={"bands": [{"name": band.name, "layer": True, "lengths": list(band.lengths),
                                                "params": params}]},
                               levels=[1], corners=lambda level, i, j: corners,
                               outline=lambda: shapely.box(lon - 1, lat - 1, lon + 1, lat + 1))
        request = cc.cell_request(cube, band.name, 1, 0, 0)
        assert request["params"].get("slope_threshold") == (None if band.slope_threshold == 45 else
                                                            band.slope_threshold), band
        sent = {k: v for k, v in request["params"].items() if k in schema and k not in (
            "lat", "lon", "northing", "easting", "area", "buffer", "within", "radius", "name")
                and v != schema[k]["default"]}
        sent.update(buffer=100, elevation_file=path, nmpt="off", water="off", fill_gaps="off", ortho="never")
        plan = search.plan_search(jb.search_params(json.loads(json.dumps({"params": sent,
                                                                          "geometry": request["geometry"]}))),
                                  paths, lambda kind, text: None)
        run = json.dumps(search._run_params(plan), sort_keys=True)
        assert hashlib.sha256(run.encode()).hexdigest()[:16] == pinned[band.name], band.name
    # the rule at 30 m: a band of 30 m with 35 leaves it out, one with 45 keeps its 45
    for value, kept in ((35, None), (45, 45)):
        params = {"max_length": 300, "resolution": 30.0, "slope_threshold": value}
        cube = SimpleNamespace(info={"bands": [{"name": "C", "layer": True, "lengths": [30, 300], "params": params}]},
                               levels=[1], corners=lambda level, i, j: corners,
                               outline=lambda: shapely.box(lon - 1, lat - 1, lon + 1, lat + 1))
        assert cc.cell_request(cube, "C", 1, 0, 0)["params"].get("slope_threshold") == kept


def test_search_again_takes_the_new_default(tmp_path, offline):
    """"Search again" (POST /api/jobs/<id>/again) queues the stored request as it is (no migration, the user's
    choice of 2026-12-03): one stored without a threshold plans at 35° on a 30 m grid, as a new search; one holding 45
    keeps it (a value given holds)."""
    from fastapi.testclient import TestClient
    jobs = jb.Jobs(str(tmp_path))
    where = {"northing": TOP - SIZE * PIXEL / 2, "easting": LEFT + SIZE * PIXEL / 2, "radius": 450, "resolution": 30}
    stored = {"none": {"params": dict(where), "geometry": None},
              "45": {"params": {**where, "slope_threshold": 45}, "geometry": None}}
    ids = {}
    for name, request in stored.items():
        ids[name] = jobs.add(request, name)
        jobs.set(ids[name], "done")
    token = "t" * 32
    with TestClient(web.create_app(str(tmp_path), token=token, start_scheduler=False),
                    base_url="http://127.0.0.1:8765") as client:
        again = {name: client.post(f"/api/jobs/{job}/again", headers={"x-findaline-token": token}).json()["id"]
                 for name, job in ids.items()}
    path = valley(tmp_path)
    paths = search.Paths(str(tmp_path / "data"), str(tmp_path / "data" / "work"))
    os.makedirs(paths.work, exist_ok=True)
    found = {}
    for name, job in again.items():
        request = json.loads(jobs.get(job)["request"])
        assert request == stored[name]
        request["params"].update(elevation_file=path, nmpt="off", water="off", fill_gaps="off", ortho="never")
        found[name] = search.plan_search(jb.search_params(request), paths, lambda kind, text: None).params.slope_threshold
    assert found == {"none": 35, "45": 45}


def test_the_limit_checks_the_resolved_value(tmp_path, offline):
    """The public site's smallest threshold (Limits.slope_threshold_min) is checked on the resolved value: an unset
    one passes the request's check and is then the grid's default."""
    limits = Limits(slope_threshold_min=40)
    limits.check_params(pm.SearchParams(lat=50, lon=19))  # unset: nothing to check yet
    with pytest.raises(search.SearchError) as refused:
        _plan(tmp_path, limits=limits)  # 35 on the 30 m grid
    assert refused.value.code == "at_least"
    assert _plan(tmp_path, limits=limits, resolution=10).params.slope_threshold == 45
    assert _plan(tmp_path, limits=Limits(slope_threshold_min=30)).params.slope_threshold == 35


def test_step_two_takes_the_resolved_value(tmp_path, offline):
    """Step 2 finds the anchors of the valley's 40° walls with the 30 m grid's default and none with 45 given."""
    events = []
    plan = _plan(tmp_path, events)
    data = search.prepare_data(plan, statistics=False, shore="none")
    try:
        anchors = search._anchors(plan, data)
        assert "Slope threshold: 35 degrees" in events
        assert len(anchors.anchors) > 10
        given = _plan(tmp_path, slope_threshold=45)
        with pytest.raises(search.SearchError) as refused:
            search._anchors(given, data)
        assert refused.value.code == "no_steep_terrain"
    finally:
        del data
        gc.collect()


def test_the_form_and_the_help():
    """The form's field is unset (the kit's "default" placeholder, as every unset field), its help ends with both
    values; the command line's help says them too."""
    field = {f["name"]: f for f in web.schema()}["slope_threshold"]
    assert field["default"] is None and field["optional"] is True and field["type"] == "number"
    assert field["help"].endswith(" Default 45°, 35° on 30 m data.")  # the user's sentence (2026-12-02), as written
    assert (pm.SLOPE_DEFAULT, pm.SLOPE_DEFAULT_COARSE, pm.SLOPE_COARSE_RESOLUTION) == (45, 35, 30)
    text = pm.build_parser("").format_help()
    assert "(default: 45, 35 on 30 m data: a working grid of 30 m or coarser)" in " ".join(text.split())
