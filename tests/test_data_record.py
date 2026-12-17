"""A run's record of the data it read (`identity`: run.json's data entries, its area and its top level; the
checksums from the cache's index), offline: the merge of a layer's entries, the one exit that drops the key, the
coastline's and the area's inputs, local files, a resumed tiled search."""

import glob
import json
import os
import shutil

import numpy as np
import pytest
import rasterio as rio

import cache
import osm
import runs as rn
import search
import sources as src
from grid import make_grid

A, B, C = "a" * 64, "b" * 64, "c" * 64
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _walk(value, path=()):
    """Every (path, key) of the dicts in a JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield path, k
            yield from _walk(v, path + (k,))
    elif isinstance(value, list):
        for k, v in enumerate(value):
            yield from _walk(v, path + (k,))


def _identities(value) -> list:
    return [path for path, key in _walk(value) if key == rn.IDENTITY]


def _theme_tiles(cache_dir, theme, box, features):
    """Theme tiles of a WGS84 box with the features (GeoJSON dicts, put into every tile) and their index rows (as
    osm.fetch_tile records them, with their checksums)."""
    cache.check_layout(cache_dir)
    paths = []
    for lat, lon in osm.tiles(*box):
        path = osm.theme_path(cache_dir, theme, lat, lon)
        osm.write_tile(path, features)
        paths.append(path)
    cache.record_many(cache_dir, paths, url="https://overpass.example/api")
    return sorted(cache.relative(cache_dir, p) for p in paths)


def _merged(entries, monkeypatch):
    monkeypatch.setattr(src.mosaic, "used_data", entries)
    monkeypatch.setattr(src, "used_data", entries)
    return search._merged_data()


def test_merging_keeps_the_checksums_in_step(monkeypatch):
    """search._merged_data unites the paths of a layer's entries and keeps `identity.sha256` parallel to them: a
    path met with two different checksums gets null, also when a third entry knows one of them; a path null in one
    entry with `identity` (not known in that read: sources.mosaic.read_window) is null whatever another knows; an
    entry of before without `identity` takes no part (its paths alone: null); entries without paths and without
    `identity` merge as before."""
    first = {"layer": "T", "folder": "f", "files": 2, "paths": ["f/1", "f/2"], "identity": {"sha256": [A, None]}}
    second = {"layer": "T", "folder": "f", "files": 2, "paths": ["f/2", "f/3"], "identity": {"sha256": [B, C]}}
    third = {"layer": "T", "folder": "f", "files": 1, "paths": ["f/3"], "identity": {"sha256": [A]}}
    again = {"layer": "T", "folder": "f", "files": 1, "paths": ["f/3"], "identity": {"sha256": [C]}}
    (merged,) = _merged([first, second], monkeypatch)
    assert merged["paths"] == ["f/1", "f/2", "f/3"] and merged["files"] == 3
    assert merged["identity"] == {"sha256": [A, None, C]}  # f/2: null in the first read
    (merged,) = _merged([first, second, third, again], monkeypatch)
    assert merged["identity"] == {"sha256": [A, None, None]}  # f/3 met with C and A: changed in the run
    old = {"layer": "T", "folder": "f", "files": 1, "paths": ["f/0"]}
    (merged,) = _merged([old, second], monkeypatch)
    assert merged["paths"] == ["f/0", "f/2", "f/3"] and merged["identity"] == {"sha256": [None, B, C]}
    plain = [{"layer": "T", "folder": "f", "files": 1, "paths": ["f/0"]},
             {"layer": "T", "folder": "f", "files": 1, "paths": ["f/1"]}]
    assert _merged(plain, monkeypatch) == [{"layer": "T", "folder": "f", "files": 2, "paths": ["f/0", "f/1"]}]
    coast = {"layer": "OSM", "credit": {"data": "OSM"}, "identity": {"edition": "2026-10-23"}}
    assert _merged([coast, dict(coast)], monkeypatch) == [coast]
    assert first["identity"] == {"sha256": [A, None]}  # the record itself is never changed


def _two(first, second, paths=("f/1",), other=None):
    """Two entries of one key (a layer prepared twice in a run), with these checksums (None: no `identity`)."""
    return [{"layer": "T", "folder": "f", "files": len(p), "paths": list(p),
             **({} if sums is None else {"identity": {"sha256": sums}})}
            for p, sums in ((paths, first), (other or paths, second))]


@pytest.mark.parametrize("first, second, paths, other, expected", [
    ([None], [B], None, None, [None]),            # changed while the first read took it, whole in the second
    ([A], [None], None, None, [None]),            # whole in the first, changed while the second read took it
    ([A], [B], None, None, [None]),               # changed between the two reads
    (None, [A], None, None, [A]),                 # a record of before says nothing
    ([A], [A], None, None, [A]),                  # the same file read twice
    ([None], [None], None, None, [None]),         # adopted by hand: no checksum in the index
    ([A], [B], ("f/1",), ("f/2",), [A, B]),       # disjoint paths: each its own
], ids=["null-known", "known-null", "two-known", "before-known", "equal", "adopted", "disjoint"])
def test_merging_a_layer_prepared_twice(monkeypatch, first, second, paths, other, expected):
    """The merge of two entries of one key (a fallback's terrain for the terrain and then for the surface; one Layer
    shared by two sources): a path keeps a checksum only when every entry with `identity` gives the same known one."""
    (merged,) = _merged(_two(first, second, paths or ("f/1",), other), monkeypatch)
    assert merged["identity"] == {"sha256": expected}


def test_merging_two_entries_of_before(monkeypatch):
    """Two entries without `identity` (made before the data record) merge as they did: no `identity` key."""
    (merged,) = _merged(_two(None, None, ("f/1",), ("f/2",)), monkeypatch)
    assert "identity" not in merged and merged["paths"] == ["f/1", "f/2"]


def test_without_identity_drops_the_key_at_any_depth():
    """runs.without_identity: every key named `identity`, at any depth, and nothing else; the order of the other
    keys kept; public_meta and _listed go through it."""
    meta = {"id": "r", "area": {"type": "polygon", "geometry": {"type": "Point", "coordinates": [14.2, 36.0]}, "identity": {"paths": []}},
            "data": [{"layer": "L", "paths": ["a"], "identity": {"sha256": [A]}}, {"layer": "F", "file": "/x/f.tif",
                                                                                    "identity": {"size": 1}}],
            "params": {"slope_file": None, "area": None}, "store": {"lines": 1},
            "nested": [[{"identity": 1, "keep": {"identity": 2, "x": 3}}]], "identity": {"v": 1}}
    stripped = rn.without_identity(meta)
    assert not _identities(stripped) and _identities(meta)  # the record itself is never changed
    assert list(stripped) == [k for k in meta if k != "identity"] and stripped["nested"] == [[{"keep": {"x": 3}}]]
    assert stripped["data"] == [{"layer": "L", "paths": ["a"]}, {"layer": "F", "file": "/x/f.tif"}]
    assert not _identities(rn.public_meta(meta)) and not _identities(rn._listed({**meta, "center": {}}))
    assert rn.public_meta(meta)["data"] == [{"layer": "L"}, {"layer": "F", "file": "f.tif"}]
    assert rn.without_identity([1, "identity", None]) == [1, "identity", None]


def test_local_file_identity(tmp_path):
    """A local file's record (--elevation-file, --surface-file, --slope-file): its size and modification time,
    UTC to the second as run.json's `created` is written; None for a file that cannot be read."""
    path = tmp_path / "f.tif"
    path.write_bytes(b"x" * 123)
    os.utime(path, (1_790_000_000.7, 1_790_000_000.7))
    assert cache.file_identity(str(path)) == {"size": 123, "modified": "2026-09-21T14:13:20+00:00"}
    assert cache.file_identity(str(tmp_path / "gone.tif")) is None
    layer = src.FileLayer("Terrain", os.path.join(DATA, "zabi_kon_nmt.tif"))
    used = layer.used(None, str(tmp_path))
    assert list(used) == ["layer", "file", "identity"]
    assert used["identity"] == cache.file_identity(os.path.join(DATA, "zabi_kon_nmt.tif"))
    gone = tmp_path / "gone_later.tif"
    shutil.copy(os.path.join(DATA, "zabi_kon_nmt.tif"), gone)
    layer = src.FileLayer("Terrain", str(gone))
    os.remove(gone)  # a file that cannot be read when the run notes it: no `identity`, never a failed record
    assert layer.used(None, str(tmp_path)) == {"layer": "Terrain", "file": os.path.abspath(str(gone))}


def test_top_level_identity(tmp_path):
    """run.json's top-level `identity`: the record's version and the running GDAL, PROJ (GDAL's) and rasterio
    versions; the slope file's size and time with --slope-file; "mixed" only when the run says so."""
    from types import SimpleNamespace
    slope = tmp_path / "slope.tif"
    slope.write_bytes(b"s" * 7)
    plan = SimpleNamespace(params=SimpleNamespace(slope_file=None))
    versions = {"v": 1, "gdal": rio.__gdal_version__, "proj": rio.__proj_version__, "rasterio": rio.__version__}
    assert search._run_identity(plan, {}) == versions and all(isinstance(v, str) for v in list(versions.values())[1:])
    plan.params.slope_file = str(slope)
    assert search._run_identity(plan, {"mixed": True}) == {**versions, "slope_file": cache.file_identity(str(slope)),
                                                            "mixed": True}
    plan.params.slope_file = str(tmp_path / "gone.tif")
    assert search._run_identity(plan, {"mixed": False}) == versions
    kept = {"size": 1, "modified": "2026-11-01T00:00:00+00:00"}  # a resume with no tile left: the kept record's
    assert search._run_identity(plan, {"slope_file": kept}) == {**versions, "slope_file": kept}
    plan.params.slope_file = str(slope)
    assert search._run_identity(plan, {"slope_file": None}) == versions


def test_coastline_identity(tmp_path, monkeypatch):
    """The coastline's record: the world file's edition (its folder's name); the OSM coastline tiles of the grid's
    box (with coast.MARGIN_DEG) with their stored checksums, exactly the tiles the sea mask read (an offline sea
    mask on a canned cache of coastline tiles and their index rows); nothing for the Copernicus mask or no sea."""
    import coast
    from shapely.geometry import LineString, mapping
    cache_dir = str(tmp_path / "cache")
    grid = make_grid((500000, 300000, 502000, 302000), 10.0, "EPSG:2180")
    west, south, east, north = coast._grid_bbox_wgs84(grid)
    middle = (west + east) / 2
    line = {"type": "Feature", "properties": {"id": "w1", "natural": "coastline"},
            "geometry": mapping(LineString([(middle, south - 0.1), (middle, north + 0.1)]))}
    written = _theme_tiles(cache_dir, "coastline", (west - 0.3, south - 0.3, east + 0.3, north + 0.3), [line])
    read = []
    path_of = osm.theme_path
    monkeypatch.setattr(osm, "theme_path", lambda *args: read.append(path_of(*args)) or read[-1])
    monkeypatch.setattr(osm, "fetch_tile", lambda *args: pytest.fail("a tile was asked"))
    copernicus = np.zeros((grid.height, grid.width), bool)
    copernicus[:, :80] = True
    sea, source, warning = coast.sea_mask(grid, cache_dir, "overpass", copernicus)
    assert source == coast.SOURCE_OVERPASS and warning is None and sea.any() and not sea.all()
    monkeypatch.setattr(osm, "theme_path", path_of)
    identity = coast.identity(grid, cache_dir, source)
    assert identity["paths"] == sorted({cache.relative(cache_dir, p) for p in read}) and set(identity["paths"]) < \
        set(written)
    assert identity["sha256"] == [cache.info(cache_dir, os.path.join(cache_dir, p))["sha256"] for p in identity["paths"]]
    assert all(len(s) == 64 for s in identity["sha256"])
    assert all(p.startswith("osm/themes/coastline/") for p in identity["paths"])
    for source in (coast.SOURCE_FALLBACK, coast.SOURCE_COPERNICUS, coast.SOURCE_NO_SEA, coast.SOURCE_NO_COAST):
        assert coast.identity(grid, cache_dir, source) is None
    assert coast.identity(grid, cache_dir, coast.SOURCE_WORLD) is None  # no world file
    folder = os.path.join(cache_dir, "osm", "water-polygons", "2026-10-23", "water-polygons-split-4326")
    os.makedirs(folder)
    open(os.path.join(folder, "water_polygons.shp"), "wb").close()
    assert coast.identity(grid, cache_dir, coast.SOURCE_WORLD) == {"edition": "2026-10-23"}


def _nominatim(monkeypatch, outlines):
    """osm._ask answering searches by name with their outlines (WGS84 boxes); returns the names asked."""
    asked = []

    def ask(url, params, timeout, cache_dir):
        asked.append(params.get("q"))
        box = outlines.get(params.get("q"))
        if box is None:
            return []
        w, s, e, n = box
        return [{"geojson": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}}]
    monkeypatch.setattr(osm, "_ask", ask)
    return asked


def test_area_identity(tmp_path, monkeypatch):
    """An area built from OSM carries what it was built from in run.json's `area` block: the theme tiles osm.theme
    read (sorted, with their stored checksums) and each stored Nominatim answer used ({"table", "query", "sha256"
    of the stored answer's text}, sorted by table and query); a circle, a file and a drawn area without an OSM name
    get none; each area object its own (one built on another cache carries that cache's record)."""
    import area as ar
    cache_dir = str(tmp_path / "cache")
    island = (14.20, 36.00, 14.30, 36.05)
    _nominatim(monkeypatch, {"Isle": island, "Bay": (14.22, 36.01, 14.24, 36.02)})
    coast_line = {"type": "Feature", "properties": {"id": "w1", "natural": "coastline"},
                  "geometry": {"type": "LineString", "coordinates": [[14.19, 36.0], [14.25, 36.06], [14.31, 36.0]]}}
    tiles = _theme_tiles(cache_dir, "coastline", (13.9, 35.7, 14.6, 36.4), [coast_line])
    read = []
    path_of = osm.theme_path
    monkeypatch.setattr(osm, "theme_path", lambda *args: read.append(path_of(*args)) or read[-1])
    monkeypatch.setattr(osm, "fetch_tile", lambda *args: pytest.fail("a tile was asked"))
    area = ar.from_spec("coast", 50.0, "osm:Isle", cache_dir, 300.0)
    monkeypatch.setattr(osm, "theme_path", path_of)
    described = area.describe()
    assert list(described) == ["type", "spec", "geometry", "identity"]
    identity = described["identity"]
    assert list(identity) == ["paths", "sha256", "nominatim"]
    assert identity["paths"] == sorted({cache.relative(cache_dir, p) for p in read}) and set(identity["paths"]) <= \
        set(tiles)
    assert identity["sha256"] == [cache.info(cache_dir, os.path.join(cache_dir, p))["sha256"] for p in identity["paths"]]
    import sqlite3
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    stored = db.execute("SELECT answer FROM search WHERE query = 'Isle'").fetchone()[0]
    db.close()
    import hashlib
    isle = {"table": "search", "query": "Isle", "sha256": hashlib.sha256(stored.encode("utf-8")).hexdigest()}
    assert identity["nominatim"] == [isle]
    # a box as --within: the tiles of the box, no answer
    boxed = ar.from_spec("coast", 50.0, "36.0,14.2,36.05,14.3", cache_dir).describe()["identity"]
    assert boxed["paths"] == osm.theme_files(cache_dir, "coastline", 14.2, 36.0, 14.3, 36.05) and \
        boxed["nominatim"] == []
    # a name, clipped by another name: two answers in order, no tiles
    named = ar.from_spec("osm:Isle", 0.0, "osm:Bay", cache_dir).describe()["identity"]
    assert named["paths"] == named["sha256"] == [] and [a["query"] for a in named["nominatim"]] == ["Bay", "Isle"]
    # a drawn area within a name: its answer; drawn alone, a file and a circle: none
    drawn = {"type": "Polygon", "coordinates": [[[14.22, 36.01], [14.23, 36.01], [14.23, 36.015], [14.22, 36.01]]]}
    assert ar.from_geometry(drawn, 0.0, "osm:Isle", cache_dir).describe()["identity"]["nominatim"] == [isle]
    assert "identity" not in ar.from_geometry(drawn, 0.0, None, cache_dir).describe()
    path = tmp_path / "area.geojson"
    path.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": drawn}))
    assert "identity" not in ar.from_spec(str(path), 0.0, None, cache_dir).describe()
    assert "identity" not in ar.Circle(36.0, 14.2, 100.0).describe()
    # the country layer's outline (whole=True): the key of its own row, "whole:<name>"
    whole = ar.from_spec("osm:Isle", 0.0, None, cache_dir, whole=True).describe()["identity"]["nominatim"]
    assert [(a["table"], a["query"]) for a in whole] == [("search", "whole:Isle")] and whole[0]["sha256"]
    # another cache, the same name: that cache's own answer; the first area keeps its own
    other = str(tmp_path / "other")
    _nominatim(monkeypatch, {"Isle": (14.20, 36.00, 14.30, 36.06)})
    elsewhere = ar.from_spec("osm:Isle", 0.0, None, other).describe()["identity"]["nominatim"]
    assert elsewhere[0]["sha256"] != isle["sha256"] and area.describe()["identity"]["nominatim"] == [isle]
    assert osm.stored_answer(cache_dir, "search", "Nowhere") == {"table": "search", "query": "Nowhere",
                                                                  "sha256": None}
    assert osm.stored_answer(str(tmp_path / "none"), "search", "Isle")["sha256"] is None
    assert not (tmp_path / "none").exists()  # the record makes no database


def test_record_differs():
    """Two sessions' records differ (C6's mark) when an entry is in one only, an entry's files differ, a file both
    name has two known checksums, or the coastline's edition or tiles or a local file's size or time differ; a
    checksum not known (null) never marks, nor does a record of before without files or `identity`."""
    layer = {"layer": "T", "folder": "f", "files": 2, "paths": ["f/1", "f/2"], "identity": {"sha256": [A, B]}}
    world = {"layer": "OSM world", "identity": {"edition": "2026-10-23"}}
    tiles = {"layer": "OSM tiles", "identity": {"paths": ["osm/t/1"], "sha256": [A]}}
    local = {"layer": "F", "file": "/x/f.tif", "identity": {"size": 5, "modified": "2026-11-24T10:00:00+00:00"}}
    record = [layer, world, tiles, local]
    def differs(before, now):
        return search._record_differs({"data": before}, {"data": now})
    assert not differs(record, json.loads(json.dumps(record)))
    assert differs(record, [{**layer, "identity": {"sha256": [A, C]}}, world, tiles, local])
    assert not differs(record, [{**layer, "identity": {"sha256": [None, B]}}, world, tiles, local])
    assert not differs([{**layer, "identity": {"sha256": [None, None]}}], [layer])
    assert differs(record, [{**layer, "paths": ["f/1", "f/3"]}, world, tiles, local])
    assert differs(record, [layer, {**world, "identity": {"edition": "2026-11-01"}}, tiles, local])
    assert differs(record, [layer, world, {**tiles, "identity": {"paths": ["osm/t/1"], "sha256": [B]}}, local])
    assert differs(record, [layer, world, {**tiles, "identity": {"paths": ["osm/t/2"], "sha256": [A]}}, local])
    assert not differs(record, [layer, world, {**tiles, "identity": {"paths": ["osm/t/1"], "sha256": [None]}}, local])
    assert differs(record, [layer, world, tiles, {**local, "identity": {"size": 6, "modified": local["identity"]
                                                                          ["modified"]}}])
    assert not differs(record, [layer, world, tiles, {"layer": "F", "file": "/x/f.tif"}])
    assert differs(record, [layer, tiles, local])  # the world file, then the Copernicus mask
    assert not differs([{"layer": "stale"}], record)  # nothing known of before
    old = [{k: v for k, v in e.items() if k != "identity"} for e in record]  # a list of before: paths, no checksums
    assert not differs(old, record) and differs(old, [{**layer, "paths": ["f/1"]}, world, tiles, local])
    # every entry of one key: a fallback fills the terrain, then the surface (two entries of one layer)
    surface = {**layer, "paths": ["f/3"], "identity": {"sha256": [C]}}
    assert differs([layer, surface], [layer, {**surface, "identity": {"sha256": [A]}}])
    assert differs([layer, surface], [{**layer, "identity": {"sha256": [A, C]}}, surface])  # the first of the two
    assert not differs([layer, surface], [layer, surface]) and differs([layer, surface], [layer])
    # the search area's inputs and the slope file, kept beside the data (a null or an absent one never marks)
    area = {"paths": ["osm/t/1", "osm/t/2"], "sha256": [A, B],
            "nominatim": [{"table": "search", "query": "Isle", "sha256": C}]}
    slope = {"size": 7, "modified": "2026-11-24T10:00:00+00:00"}
    kept = {"data": record, "mixed": False, "area": area, "slope_file": slope}

    def now(**changes):
        return {**kept, **changes}
    assert not search._record_differs(kept, now())
    assert search._record_differs(kept, now(area={**area, "sha256": [A, C]}))
    assert search._record_differs(kept, now(area={**area, "paths": ["osm/t/1"], "sha256": [A]}))
    assert search._record_differs(kept, now(area={**area, "nominatim": [{**area["nominatim"][0], "sha256": A}]}))
    assert not search._record_differs(kept, now(area={**area, "nominatim": [{**area["nominatim"][0], "sha256": None}],
                                                      "sha256": [None, B]}))
    assert search._record_differs(kept, now(slope_file={**slope, "size": 8}))
    assert not search._record_differs(kept, now(slope_file=None, area=None))
    assert not search._record_differs({"data": record, "mixed": False}, now(area={**area, "sha256": [C, C]}))
    # a record before whose data name no file: the area and the slope file are compared all the same
    bare = {"data": [{"layer": "stale"}], "mixed": False, "area": area, "slope_file": slope}
    assert search._record_differs(bare, now(area={**area, "sha256": [A, C]}))
    assert search._record_differs(bare, now(slope_file={**slope, "modified": "2026-11-25T10:00:00+00:00"}))
    assert not search._record_differs(bare, {**bare, "data": record})


def _resume(tmp_path, monkeypatch):
    """The tests' tiled clip search (test_offline's) on a copy of its elevation file, and its first session stopped
    with every tile done (not saved): (params, the run's folder, the copy)."""
    from test_offline import _resume_scene, _tiled_search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    copy = tmp_path / "nmt.tif"
    shutil.copy(params.elevation_file, copy)
    params = params.model_copy(update={"elevation_file": str(copy)})
    folder = _tiled_search(params, tmp_path / "data", save=False)
    return params, folder, copy


def _again(params, tmp_path, folder, tile, save: bool):
    """Resume the search, with its last tile removed first (tile True: one tile left), every tile ("all") or none."""
    from test_offline import _tiled_search
    done = sorted(glob.glob(os.path.join(folder, "tiles", search.TILE_FILE.format("*"))))
    for path in done if tile == "all" else done[-1:] if tile else []:
        os.remove(path)
    return _tiled_search(params, tmp_path / "data", save=save)


def _kept(folder):
    with open(os.path.join(folder, search.USED_FILE), encoding="utf-8") as f:
        return json.load(f)


def test_resumed_on_the_same_data(tmp_path, monkeypatch):
    """A tiled search resumed with a tile left on unchanged data: its state file is {"data", "mixed": false} with the
    record's `identity` (the elevation file's size and time), and its run.json has no mark."""
    params, folder, copy = _resume(tmp_path, monkeypatch)
    kept = _kept(folder)
    assert kept == {"data": kept["data"], "mixed": False, "area": None, "slope_file": None}  # a file's area, no slope
    assert kept["data"][0]["identity"] == cache.file_identity(str(copy))
    run = _again(params, tmp_path, folder, tile=True, save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert "mixed" not in meta["identity"] and meta["data"][0]["identity"] == cache.file_identity(str(copy))


def test_resumed_on_other_data_is_marked(tmp_path, monkeypatch):
    """A tiled search resumed with a tile left after the data it read changed (the elevation file's time) is
    marked "mixed" in run.json's identity; the mark stays through every later session, with tiles left and without;
    a resume with no tile left takes the stored record and makes no mark of its own."""
    params, folder, copy = _resume(tmp_path, monkeypatch)
    os.utime(copy, (os.stat(copy).st_atime, os.stat(copy).st_mtime + 3600))
    _again(params, tmp_path, folder, tile=True, save=False)
    assert _kept(folder)["mixed"] is True
    _again(params, tmp_path, folder, tile=True, save=False)  # the same data as the session before: still marked
    assert _kept(folder)["mixed"] is True
    run = _again(params, tmp_path, folder, tile=False, save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert meta["identity"]["mixed"] is True


def test_resumed_with_no_tile_left_makes_no_mark(tmp_path, monkeypatch):
    """Resumed with no tile left after the data changed: the stored record, no mark (no step 1 read anything); a
    state file of before (a list) is read as its entries, not marked."""
    params, folder, copy = _resume(tmp_path, monkeypatch)
    before = _kept(folder)["data"]
    os.utime(copy, (os.stat(copy).st_atime, os.stat(copy).st_mtime + 3600))
    run = _again(params, tmp_path, folder, tile=False, save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert "mixed" not in meta["identity"] and meta["data"][0]["identity"] == before[0]["identity"]
    (tmp_path / "list").mkdir()
    params, folder, copy = _resume(tmp_path / "list", monkeypatch)
    old = rn.without_identity(_kept(folder)["data"])  # as a run begun before wrote it: a list, no record
    with open(os.path.join(folder, search.USED_FILE), "w", encoding="utf-8") as f:
        json.dump(old, f)
    assert search._read_used(os.path.join(folder, search.USED_FILE)) == {"data": old, "mixed": False}
    os.utime(copy, (os.stat(copy).st_atime, os.stat(copy).st_mtime + 3600))
    run = _again(params, tmp_path / "list", folder, tile=True, save=True)
    assert "mixed" not in json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))["identity"]


def test_resumed_without_a_tile_of_the_session_before(tmp_path, monkeypatch):
    """A session that stopped before its first tile was done leaves its record and no tile: the next session, on
    other data, computes every line on its own data and is not marked; its record replaces the one kept."""
    params, folder, copy = _resume(tmp_path, monkeypatch)
    os.utime(copy, (os.stat(copy).st_atime, os.stat(copy).st_mtime + 3600))
    run = _again(params, tmp_path, folder, tile="all", save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert "mixed" not in meta["identity"] and meta["data"][0]["identity"] == cache.file_identity(str(copy))
    assert _kept(folder)["mixed"] is False and _kept(folder)["data"][0]["identity"] == cache.file_identity(str(copy))


def _reading(monkeypatch):
    """step 1 (search.prepare_data) also reads a dataset of the session's own, reading[0]: a stand-in entry in the
    record of the data used, with its credit (as a fallback or a water mask that one session reads and another does
    not); None: none. Returns the list to set the name in."""
    real, reading = search.prepare_data, [None]

    def prepare(plan, *args, **kwargs):
        data = real(plan, *args, **kwargs)
        if reading[0]:
            name = reading[0]
            src.used_data.append({"layer": f"Stand-in {name}", "credit": {
                "data": f"Dataset {name}", "attribution": f"© {name}", "licence": "CC BY 4.0", "url": "", "notice": ""}})
        return data
    monkeypatch.setattr(search, "prepare_data", prepare)
    return reading


def _sessions(tmp_path, monkeypatch, names):
    """The clip's tiled search in sessions that each read their own stand-in dataset beside the terrain file (one per
    name), each but the last stopped with its last tile not saved, the last one saved: (the run's folder, the run's
    folder of the same search saved in one go)."""
    from test_offline import _resume_scene, _tiled_search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    one = _tiled_search(params, tmp_path / "one")
    reading = _reading(monkeypatch)
    for k, name in enumerate(names):
        reading[0] = name
        last = k == len(names) - 1
        folder = _tiled_search(params, tmp_path / "data", save=last)
        if not last:
            done = sorted(glob.glob(os.path.join(folder, "tiles", search.TILE_FILE.format("*"))),
                          key=lambda p: int(os.path.basename(p).split(".")[0]))
            os.remove(done[-1])
    return folder, one


@pytest.mark.parametrize("names", [("A", "B"), ("A", "B", "C")], ids=["two sessions", "three sessions"])
def test_a_resumed_run_names_every_sessions_data(tmp_path, monkeypatch, names):
    """Sessions of a tiled search that read different datasets, each leaving tiles for the next: the kept record
    (search.USED_FILE) holds the entries of every session, and the saved run names the datasets of all of them in
    run.json's `data` and `attribution`, ATTRIBUTION.txt and the store's head (each once, the latest session's
    first); it is marked "mixed"; its lines and their profiles (one at a tile edge, which finds the terrain file in
    that record) are those of the same search saved in one go."""
    from test_offline import _StepCount, _store_lines, _head
    import clip_runs
    count = _StepCount(monkeypatch)
    folder, one = _sessions(tmp_path, monkeypatch, names)
    assert count.profiles == len(names) + 1  # every session's (the search of one go's too) at the tile edge
    layers = [f"Stand-in {name}" for name in reversed(names)]
    assert [e["layer"] for e in _kept(folder)["data"]] == ["Terrain file"] + layers
    meta = json.load(open(os.path.join(folder, "run.json"), encoding="utf-8"))
    assert [e["layer"] for e in meta["data"]] == ["Terrain file"] + layers
    assert [c["data"] for c in meta["attribution"]] == [f"Dataset {name}" for name in reversed(names)]
    attribution = open(os.path.join(folder, "ATTRIBUTION.txt"), encoding="utf-8").read()
    head = json.dumps(_head(folder), ensure_ascii=False)
    assert all(f"Dataset {name}" in attribution and f"Dataset {name}" in head for name in names)
    assert meta["identity"]["mixed"] is True
    assert clip_runs.export_text(folder) == clip_runs.export_text(one)
    assert _store_lines(folder) == _store_lines(one)


def test_a_file_changed_between_sessions_in_the_record(tmp_path, monkeypatch):
    """The elevation file changed between two sessions, a tile left: the kept record holds the file's entry of each
    session, this session's first; run.json names the file once, with this session's size and time (a local file's
    entries of one layer keep the first one's record: search._merged_data), and the run is marked "mixed". (A path
    of a cache layer read with two different checksums gets none: test_merging_a_layer_prepared_twice.)"""
    params, folder, copy = _resume(tmp_path, monkeypatch)
    (first,) = _kept(folder)["data"]
    os.utime(copy, (os.stat(copy).st_atime, os.stat(copy).st_mtime + 3600))
    run = _again(params, tmp_path, folder, tile=True, save=True)
    assert _kept(folder)["data"] == [{**first, "identity": cache.file_identity(str(copy))}, first]
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert meta["data"] == [{**first, "identity": cache.file_identity(str(copy))}]
    assert meta["identity"]["mixed"] is True


def test_a_profile_finds_its_terrain_in_two_sessions_record():
    """search._run_values (what profile_of_line and patch_of_line plan with) reads the terrain and surface files of
    the run's `data`: a record that names the entries of two sessions of a search of local files gives the files of
    that search (the same paths: they are part of the search's hash)."""
    terrain = {"layer": "Terrain file", "file": "/x/nmt.tif", "identity": {"size": 1, "modified": "t1"}}
    surface = {"layer": "Surface file", "file": "/x/nmpt.tif", "identity": {"size": 2, "modified": "t1"}}
    later = [{**terrain, "identity": {"size": 1, "modified": "t2"}}, {"layer": "Stand-in B"}, surface]
    params = {"resolution": 1.0, "min_length": 10, "max_length": 150, "max_anchor_diff": 10, "max_anchor_diff_m": 5,
              "slope_threshold": 45, "water": "off", "coastline": "auto", "shore_buffer": 0, "fill_gaps": "off",
              "model": "formula", "rigging": {}, "nmpt": "mark"}
    for data in ([terrain, surface], [terrain, surface] + later):
        values = search._run_values({"params": params, "source": {"id": "files"}, "data": data})
        assert (values["elevation_file"], values["surface_file"]) == ("/x/nmt.tif", "/x/nmpt.tif")


def _cliffs_run(tmp_path, monkeypatch):
    """A tiled search of an area by cliffs within a box (its theme tiles canned, with their index rows), its first
    session stopped with every tile done: (params, the run's folder, the cache, the kept record)."""
    from test_offline import _resume_scene, _tiled_search
    params = _resume_scene(tmp_path, monkeypatch, "clip")
    with rio.open(params.elevation_file) as s:
        left, bottom, right, top = s.bounds
    from rasterio.warp import transform
    lons, lats = transform("EPSG:2180", "EPSG:4326", [left + 150, right - 150], [top - 300, bottom + 300])
    cliff = {"type": "Feature", "properties": {"id": "w1", "natural": "cliff"},
             "geometry": {"type": "LineString", "coordinates": [[lons[0], lats[0]], [lons[1], lats[1]]]}}
    within = f"{min(lats) - 0.002},{min(lons) - 0.002},{max(lats) + 0.002},{max(lons) + 0.002}"
    cache_dir = str(tmp_path / "data" / "cache")
    tiles = _theme_tiles(cache_dir, "cliff", (min(lons) - 0.3, min(lats) - 0.3, max(lons) + 0.3, max(lats) + 0.3),
                         [cliff])
    monkeypatch.setattr(osm, "fetch_tile", lambda *args: pytest.fail("a tile was asked"))
    params = params.model_copy(update={"area": "cliffs", "within": within, "buffer": 60.0})
    folder = _tiled_search(params, tmp_path / "data", save=False)
    kept = _kept(folder)
    assert kept["area"]["paths"] and set(kept["area"]["paths"]) <= set(tiles) and kept["area"]["nominatim"] == []
    return params, folder, cache_dir, kept


def _rename(path):
    """A theme tile written again with its cliff renamed: another checksum, the same outline."""
    with open(path, encoding="utf-8") as f:
        (feature,) = json.load(f)["features"]
    osm.write_tile(path, [{**feature, "properties": {**feature["properties"], "name": "renamed"}}])


def test_resumed_after_the_areas_inputs_changed_is_marked(tmp_path, monkeypatch):
    """A tiled search of an area by cliffs within a box (its theme tiles canned, with their index rows) keeps the
    area's `identity` in its state file; a theme tile replaced between two sessions (another checksum, the same
    outline) marks the run "mixed"; unchanged, it is not marked."""
    params, folder, cache_dir, kept = _cliffs_run(tmp_path, monkeypatch)
    _again(params, tmp_path, folder, tile=True, save=False)
    assert _kept(folder)["mixed"] is False  # the same inputs
    path = os.path.join(cache_dir, *kept["area"]["paths"][0].split("/"))
    _rename(path)
    cache.record(cache_dir, path, "ok", "https://overpass.example/api")
    run = _again(params, tmp_path, folder, tile=True, save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert meta["identity"]["mixed"] is True and meta["area"]["identity"]["sha256"][0] != kept["area"]["sha256"][0]


def test_resumed_with_no_tile_left_names_the_kept_area(tmp_path, monkeypatch):
    """Every tile done, a theme tile of the area replaced, resumed with no tile left: run.json names what the lines
    were made on, the kept record's area `identity` (its checksum), not this session's; nothing is marked."""
    params, folder, cache_dir, kept = _cliffs_run(tmp_path, monkeypatch)
    path = os.path.join(cache_dir, *kept["area"]["paths"][0].split("/"))
    _rename(path)
    cache.record(cache_dir, path, "ok", "https://overpass.example/api")
    assert cache.info(cache_dir, path)["sha256"] != kept["area"]["sha256"][0]
    run = _again(params, tmp_path, folder, tile=False, save=True)
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    assert meta["area"]["identity"] == kept["area"] and "mixed" not in meta["identity"]


def test_session_record_holds_the_area_and_the_slope_file(tmp_path):
    """The state file's record of a session: the data, the mark, the area's `identity` and the slope file's size
    and time (None without)."""
    from types import SimpleNamespace
    slope = tmp_path / "slope.tif"
    slope.write_bytes(b"s" * 9)
    area = SimpleNamespace(identity={"paths": [], "sha256": [], "nominatim": []})
    plan = SimpleNamespace(params=SimpleNamespace(slope_file=str(slope)), area=area)
    record = search._session_record(plan, True)
    assert record == {"data": src.used_data, "mixed": True, "area": area.identity,
                      "slope_file": cache.file_identity(str(slope))}
    plan = SimpleNamespace(params=SimpleNamespace(slope_file=None), area=SimpleNamespace())
    assert search._session_record(plan, False)["area"] is None and search._session_record(plan, False)[
        "slope_file"] is None


def test_coastline_tiles_in_a_run(tmp_path, monkeypatch):
    """A search whose sea comes from OSM coastline tiles (a canned cache: the tiles and their index rows, no world
    file) records them in its coastline's data entry, the tiles of its step-1 grid's box with their checksums; the
    water mask file and the elevation files their size and time."""
    from rasterio.warp import transform
    from test_offline import _resume_scene, _tiled_search
    params = _resume_scene(tmp_path, monkeypatch, "water").model_copy(update={"coastline": "overpass"})
    with rio.open(params.elevation_file) as s:
        left, top, bottom = s.bounds.left, s.bounds.top, s.bounds.bottom
    lons, lats = transform("EPSG:2180", "EPSG:4326", [left + 82.5] * 2, [top + 500, bottom - 500])
    line = {"type": "Feature", "properties": {"id": "w1", "natural": "coastline"},
            "geometry": {"type": "LineString", "coordinates": [[lons[0], lats[0]], [lons[1], lats[1]]]}}
    lon, lat = lons[0], (lats[0] + lats[1]) / 2
    _theme_tiles(str(tmp_path / "data" / "cache"), "coastline", (lon - 0.4, lat - 0.4, lon + 0.4, lat + 0.4), [line])
    monkeypatch.setattr(osm, "fetch_tile", lambda *args: pytest.fail("a tile was asked"))
    run = _tiled_search(params, tmp_path / "data")
    meta = json.load(open(os.path.join(run, "run.json"), encoding="utf-8"))
    (entry,) = [e for e in meta["data"] if e["layer"] == "OpenStreetMap coastline (Overpass or extracts)"]
    assert list(entry) == ["layer", "credit", "identity"] and list(entry["identity"]) == ["paths", "sha256"]
    cache_dir = str(tmp_path / "data" / "cache")
    assert entry["identity"]["paths"] and all(p.startswith("osm/themes/coastline/") for p in entry["identity"]["paths"])
    assert entry["identity"]["sha256"] == cache.stored_checksums(cache_dir, entry["identity"]["paths"])
    assert all(len(s) == 64 for s in entry["identity"]["sha256"])
    files = {e["layer"]: e for e in meta["data"] if "file" in e}
    assert files and all(e["identity"] == cache.file_identity(e["file"]) for e in files.values())


def test_what_leaves_a_run_holds_no_record(tmp_path):
    """An offline search of the clip (local files, a map): run.json holds the record (`identity` in its data entry
    and at its top level, its keys and order those of before plus `identity`), and nothing that leaves the run
    holds a key named `identity`: the export's lines.geojson ("findaline") and CSV, the rows of runs.js, the
    store's head and the store file's bytes, map.html."""
    import subprocess
    import sys
    import linestore
    from test_offline import OFFLINE_ENV, REPO
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--lat", "50.15624", "--lon", "19.75569", "--radius", "150", "--water", "off", "--fill-gaps", "off",
         "--no-plot", "--yes", "--data-dir", str(tmp_path)],
        cwd=REPO, env={**os.environ, **OFFLINE_ENV}, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert result.returncode == 0, result.stdout + result.stderr
    (run,) = glob.glob(str(tmp_path / "runs" / "*" / "run.json"))
    folder = os.path.dirname(run)
    meta = json.load(open(run, encoding="utf-8"))
    assert list(meta) == ["id", "name", "created", "center", "area", "source", "data", "params", "summary", "terrain",
                          "shore", "terrain_sources", "description", "attribution", "store", "identity"]
    assert [list(e) for e in meta["data"]] == [["layer", "file", "identity"]]
    assert list(meta["area"]) == ["type", "lat", "lon", "radius"]
    assert list(meta["identity"]) == ["v", "gdal", "proj", "rasterio"]
    assert _identities(meta) == [("data", 0), ()]
    for fmt in ("geojson", "csv"):
        out = tmp_path / f"export.{fmt}"
        linestore.export(folder, fmt, str(out))
        text = out.read_text(encoding="utf-8")
        assert "identity" not in text
    exported = json.loads((tmp_path / "export.geojson").read_text(encoding="utf-8"))["findaline"]
    assert exported["data"] == [{"layer": meta["data"][0]["layer"], "file": "zabi_kon_nmt.tif"}]
    index = (tmp_path / "runs" / "runs.js").read_text(encoding="utf-8")
    assert meta["id"] in index and "identity" not in index
    rows = json.loads(index[index.index("["):index.rindex("]") + 1])
    assert rows and not _identities(rows)
    head = linestore.read(folder, profiles=False)[1]
    assert head and not _identities(head)
    for name in ("lines.arrow", "profiles.arrow", "map.html", "ATTRIBUTION.txt"):
        if os.path.exists(os.path.join(folder, name)):
            assert b"identity" not in open(os.path.join(folder, name), "rb").read(), name
    assert os.path.exists(os.path.join(folder, "map.html"))
