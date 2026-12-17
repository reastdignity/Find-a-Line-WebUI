"""The parts of the layers (sources/indexes, sources/readers, sources/composed.py) and the local HTTP
server they are tested against (tests/http_server.py)."""

import json
import os
import sys
import threading
import time
from urllib.parse import urlencode, urlsplit

import numpy as np
import pytest
import rasterio as rio
import requests
from rasterio.windows import Window

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cache  # noqa: E402
import sources as src  # noqa: E402
from grid import Grid  # noqa: E402
from http_server import key_of  # noqa: E402
from sources.indexes.cached import IndexUnavailable  # noqa: E402
from sources.indexes.listings import CAPABILITIES_DAYS, ows_exception  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CLIP = os.path.join(HERE, "data", "zabi_kon_nmt.tif")


# The local server

def test_server_ranges(http_server):
    body = bytes(range(256)) * 4
    http_server.add("/f.bin", body)
    http_server.add("/q?b=2&a=1", b"query", "text/plain")
    url, headers = http_server.url("/f.bin"), cache.http_headers()
    whole = requests.get(url, headers=headers)
    assert whole.status_code == 200 and whole.content == body and whole.headers["Accept-Ranges"] == "bytes"
    one = requests.get(url, headers={**headers, "Range": "bytes=10-19"})
    assert one.status_code == 206 and one.content == body[10:20]
    assert one.headers["Content-Range"] == f"bytes 10-19/{len(body)}"
    tail = requests.get(url, headers={"Range": "bytes=-5"})
    assert tail.status_code == 206 and tail.content == body[-5:]
    several = requests.get(url, headers={"Range": "bytes=0-3, 100-103"})
    assert several.status_code == 206 and several.headers["Content-Type"].startswith("multipart/byteranges")
    assert body[0:4] in several.content and body[100:104] in several.content
    assert b"Content-Range: bytes 100-103/1024" in several.content
    beyond = requests.get(url, headers={"Range": "bytes=5000-"})
    assert beyond.status_code == 416 and beyond.headers["Content-Range"] == "bytes */1024"
    head = requests.head(url)
    assert head.status_code == 200 and head.headers["Content-Length"] == "1024" and not head.content
    assert requests.get(http_server.url("/q"), params={"a": "1", "b": "2"}).text == "query"
    assert http_server.requests("/f.bin")[0].user_agent == headers["User-Agent"]
    assert not http_server.stray()
    assert requests.get(http_server.url("/nothing")).status_code == 404
    assert [r.path for r in http_server.stray()] == ["/nothing"]


def test_server_windows_through_gdal(http_server):
    """GDAL's /vsicurl/ reads a window of a file on the server as a local read gives it, with
    our User-Agent."""
    http_server.add_folder("/files", os.path.dirname(CLIP))
    window = Window(30, 40, 50, 60)
    with rio.open(CLIP) as local:
        expected = local.read(1, window=window)
    with src.net._gdal_http(), rio.open(src.net._remote(http_server.url("/files/zabi_kon_nmt.tif"))) as remote:
        assert np.array_equal(remote.read(1, window=window), expected, equal_nan=True)
    asked = http_server.requests("/files/zabi_kon_nmt.tif")
    assert asked and all(r.user_agent == cache.http_headers()["User-Agent"] for r in asked)
    assert any("range" in r.headers for r in asked)
    assert not http_server.stray()


# Recorded answers of the index services (tools/record_answers.py)

RECORDED = os.path.join(HERE, "data", "recorded")
CASES = sorted(os.path.relpath(folder, RECORDED).replace(os.sep, "/")
               for folder, _, files in os.walk(RECORDED) if "answers.json" in files)


def _recorded(case):
    with open(os.path.join(RECORDED, case, "answers.json"), encoding="utf-8") as f:
        return json.load(f)


# A case of one request per sheet (INEGI: no 0.25° tile, "sheets" in its case) has its own test (tests/test_mexico.py),
# so has the list of USGS's unlisted 1 m files ("projects" in its case: tests/test_usa_unlisted.py)
ANSWER_CASES = [case for case in CASES if "raises" not in _recorded(case)
                and not {"sheets", "projects"} & set(_recorded(case)["case"])]
ERROR_CASES = [case for case in CASES if "raises" in _recorded(case)]


def _catalogue_layer(recorded):
    """The catalogue's layer a recorded case names: a stack's first member (usa's terrain since wave B-2: the 1 m
    DEM, as tools/record_answers.py records it)."""
    return src.members_of(getattr(src.SOURCES[recorded["case"]["source"]], recorded["case"]["layer"]))[0]


def _on_server(layer, server, years=None):
    """A layer as the catalogue's, but asking its index on the local server (a WFS sheet
    index: these year layers instead of those of its capabilities, if given)."""
    path = urlsplit(layer.index_url).path
    if isinstance(layer, src.SheetTiles):
        layer = src.SheetTiles(layer.description, server.url(path), layer.prefix, layer.folder, layer.native_res,
                               layer.min_res)
        if years:
            layer.index.listing._years = list(years)
        return layer
    if isinstance(layer, src.StacTiles):
        api = path[:path.index("/collections/")]
        return src.StacTiles(layer.description, server.url(api), layer.prefix, layer.folder, layer.crs,
                             layer.sizes, layer.tile_m, layer.asset, layer.item)
    if isinstance(layer, src.TnmBlocks):
        return type(layer)(layer.description, layer.dataset, layer.prefix, layer.folder, layer.native_res,
                           layer.block_m, layer.bytes_per_tile(), api=server.url(path))
    if isinstance(layer, src.WfsFeatureTiles):
        return src.WfsFeatureTiles(layer.description, server.url(path), layer.typename, layer.link, layer.name,
                                   layer.prefix, layer.folder, layer.crs, layer.native_res, layer.year)
    if isinstance(layer, src.CartotecaTiles):  # its WFS (the map in the query) on the server
        url = layer.index_url
        return src.CartotecaTiles(layer.description, server.url(path) + url[url.index("?"):], layer.typename,
                                  layer.kind, layer.prefix, layer.folder, layer.urls_folder, layer.credits,
                                  layer.labels)
    if isinstance(layer, src.LidarBcBlocks):  # its FeatureServer and its bucket both on the server
        return src.LidarBcBlocks(layer.description, server.url(path), layer.layers,
                                 server.url(urlsplit(layer.bucket).path), layer.prefix, layer.folder)
    raise AssertionError(f"no recorded case for {type(layer).__name__}")


def test_recorded_cases_exist():
    assert CASES == ["arcgis/lidarbc-dem", "bucket1m/usgs-1m", "inegi/mexico-dtm", "stac/lgln-dgm1", "stac/swisstopo-swissalti3d", "tnm/dem1m",
                     "tnm/ifsar5m", "tnm/opr", "wfs/geoportal-error", "wfs/geoportal-nmt", "wfs/sardinia-dtm",
                     "wfs/tuscany-lidar"]
    assert ERROR_CASES == ["wfs/geoportal-error"]


@pytest.mark.parametrize("case", ANSWER_CASES)
def test_recorded_index_answers(case, http_server, tmp_path, monkeypatch):
    """The recorded answers of a service give the index JSON of the code that recorded them,
    byte for byte, with the same requests and nothing else asked. The OPR layer's answer is read as cached here
    (OprIndex.read_items: its surveys' table and records are not this test's: they asked the real WESM and survey
    files until fix round 3; tests/test_opr.py test_recorded_answer_with_wesm reads this answer with them)."""
    folder = os.path.join(RECORDED, case)
    recorded = _recorded(case)
    http_server.add_cassette(folder)
    lat, lon = recorded["case"]["lat"], recorded["case"]["lon"]
    layer = _on_server(_catalogue_layer(recorded), http_server)
    from sources.layers.tnm import OprBlocks
    if isinstance(layer, OprBlocks):
        monkeypatch.setattr(layer.index, "read_items", lambda cache_dir, items: items)
    cache_dir = str(tmp_path / "cache")
    assert layer.update_index_tile(cache_dir, lat, lon) == (0, 0, 0)  # nothing cached: nothing downloaded
    with open(layer.index_path(cache_dir, lat, lon), "rb") as f:
        written = f.read()
    with open(os.path.join(folder, "expected.json"), "rb") as f:
        expected = f.read()
    # The host of the addresses in the index answer (an index on one host listing files on another: LidarBC)
    host = next(h for h in recorded["hosts"] if h.encode() in expected or len(recorded["hosts"]) == 1)
    assert written.replace(http_server.base.encode(), host.encode()) == expected
    assert not http_server.stray()
    asked = [key_of(r.method, r.path + "?" + urlencode(r.query)) for r in http_server.log]
    expected = [key_of(a["method"], urlsplit(a["url"])._replace(scheme="", netloc="").geturl())
                for a in recorded["answers"]]
    if case.startswith("wfs/"):  # the capabilities first, then the year layers at once, in any order
        assert asked[0] == expected[0] and sorted(asked) == sorted(expected)
    else:
        assert asked == expected
    assert {r.user_agent for r in http_server.log} == {cache.http_headers()["User-Agent"]}


def test_recorded_lgln_newest_per_tile(http_server, tmp_path):
    """LGLN's items (ids dgm1_32_<E>_<N>_1_ni_<year>, one asset without gsd or checksum): every
    1 km tile of the recorded answer has two surveys, and the newest of each is used."""
    folder = os.path.join(RECORDED, "stac", "lgln-dgm1")
    http_server.add_cassette(folder)
    layer = _on_server(src.SOURCES["lower_saxony"].nmt, http_server)
    cache_dir = str(tmp_path / "cache")
    layer.update_index_tile(cache_dir, 52.75, 11.5)
    with open(os.path.join(folder, "expected.json"), encoding="utf-8") as f:
        listed = json.load(f)["sheets"]
    assert len(listed) == 30 and {s["res"] for s in listed} == {1.0} and {s["sha256"] for s in listed} == {None}
    surveys = {}
    for s in listed:
        surveys.setdefault(s["godlo"], set()).add(s["year"])
    import grid as gd
    # A grid over the listed tiles within the recorded 0.25° tile (the sheets reach beyond it)
    grid = gd.make_grid((668500, 5868500, 671500, 5875200), 10.0, "EPSG:25832")
    layer._use(cache_dir, None)
    tiles = layer.tiles(grid)
    surveys = {g: y for g, y in surveys.items()
               if any(s["godlo"] == g and s["extent"][0] < 671500 and s["extent"][2] > 668500
                      and s["extent"][1] < 5875200 and s["extent"][3] > 5868500 for s in listed)}
    assert len(tiles) == len(surveys) == 7
    assert {t.godlo: t.year for t in tiles} == {f"{g}/1m": max(y) for g, y in surveys.items()}
    assert all(len(y) == 2 for y in surveys.values())
    assert all(os.path.basename(layer.tile_path(cache_dir, t)) == f"{t.year}_{t.name}.tif" for t in tiles)
    assert not http_server.stray()


def test_ows_exception():
    with open(os.path.join(RECORDED, "wfs", "geoportal-error", "001.xml"), "rb") as f:
        assert "TYPENAME 'SkorowidzNMT1900' doesn't exist" in ows_exception(f.read())
    assert ows_exception(b"<?xml version='1.0'?>\n<!-- old -->\n<ServiceExceptionReport version='1.2.0'>"
                         b"<ServiceException code='x'> busy </ServiceException></ServiceExceptionReport>") == "busy"
    assert ows_exception(b"<ows:ExceptionReport xmlns:ows='o'/>") == "an exception report"
    for answer in ("wfs/geoportal-nmt/001.xml", "wfs/geoportal-nmt/003.xml"):  # capabilities, features
        with open(os.path.join(RECORDED, answer), "rb") as f:
            assert ows_exception(f.read()) is None
    assert ows_exception(b"") is None and ows_exception(b"<html>busy</html>") is None


@pytest.mark.parametrize("case", ERROR_CASES)
def test_recorded_error_answers(case, http_server, tmp_path, capsys):
    """A recorded exception report of a WFS sheet index caches nothing, whether the service
    answers it with an error status (as geoportal does) or with HTTP 200; with an older
    cached answer of the tile, the search goes on without the index."""
    recorded = _recorded(case)
    http_server.add_cassette(os.path.join(RECORDED, case))
    lat, lon = recorded["case"]["lat"], recorded["case"]["lon"]
    catalogue = _catalogue_layer(recorded)
    cache_dir = str(tmp_path / "cache")

    layer = _on_server(catalogue, http_server, recorded["case"]["years"])
    with pytest.raises(requests.RequestException) as raised:
        layer.update_index_tile(cache_dir, lat, lon)
    assert type(raised.value).__name__ == recorded["raises"]
    path = layer.index_path(cache_dir, lat, lon)
    assert not os.path.exists(path)

    # The same report with HTTP 200
    entry, = recorded["answers"]
    with open(os.path.join(RECORDED, case, entry["body"]), "rb") as f:
        report = f.read()
    url = urlsplit(entry["url"])._replace(scheme="", netloc="").geturl()
    http_server.add(url, report, entry["content_type"])
    layer = _on_server(catalogue, http_server, recorded["case"]["years"])
    with pytest.raises(IndexUnavailable, match="doesn't exist"):
        layer.update_index_tile(cache_dir, lat, lon)
    assert not os.path.exists(path)

    # An older answer of the tile stays; the search uses the cached files
    os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"layers": [], "sheets": []}, f)
    cache.record(cache_dir, path, url=layer.index.listing.url)
    layer = _on_server(catalogue, http_server, recorded["case"]["years"])
    grid = Grid(left=475500.0, top=778500.0, res=5.0, height=100, width=100, crs="EPSG:2180")  # in the tile
    assert layer.to_download(grid, cache_dir, "all") == ([], None)
    assert "index not available (IndexUnavailable); using the cached files" in capsys.readouterr().out
    with open(path, encoding="utf-8") as f:
        assert json.load(f) == {"layers": [], "sheets": []}
    assert not http_server.stray()
    assert {r.user_agent for r in http_server.log} == {cache.http_headers()["User-Agent"]}


def _slow_cassettes(server, *cases):
    """The recorded answers of the cases, each GetFeature answered the later the older its year
    layer (so the years finish in the reverse order of their requests); the most requests the
    server had at once is `peak[0]`."""
    for case in cases:
        server.add_cassette(os.path.join(RECORDED, case))
    recorded, server.answers = dict(server.answers), {}
    lock, active, peak = threading.Lock(), [0], [0]

    def slow(request):
        typename = dict(request.query).get("TYPENAMES", "")
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        try:
            time.sleep(0.04 * (2027 - int(typename[-4:])) if typename else 0)
            return recorded.get(("GET", request.path, tuple(sorted(request.query))))
        finally:
            with lock:
                active[0] -= 1
    server.route("/", slow)
    return peak


def _asked(server, request):
    return [dict(r.query).get("TYPENAMES") for r in server.log if dict(r.query).get("REQUEST") == request]


def test_wfs_year_layers_at_once(http_server, tmp_path, monkeypatch):
    """The GetFeature requests of a tile's year layers go several at once, no more than the slots
    of their host (net.host_slot), and the later years answering first change nothing: the cached
    answer is the recorded case's expected.json, byte for byte; every year layer asked once."""
    folder = os.path.join(RECORDED, "wfs", "geoportal-nmt")
    recorded = _recorded("wfs/geoportal-nmt")
    peak = _slow_cassettes(http_server, "wfs/geoportal-nmt")
    monkeypatch.setitem(src.net.HOST_SLOTS_OF, "127.0.0.1", 2)
    layer = _on_server(src.SOURCES["geoportal"].nmt, http_server)
    assert layer.index.listing.threads == 4
    cache_dir = str(tmp_path / "cache")
    lat, lon = recorded["case"]["lat"], recorded["case"]["lon"]
    assert layer.update_index_tile(cache_dir, lat, lon) == (0, 0, 0)
    with open(layer.index_path(cache_dir, lat, lon), "rb") as f, open(os.path.join(folder, "expected.json"), "rb") as e:
        assert f.read().replace(http_server.base.encode(), b"https://mapy.geoportal.gov.pl") == e.read()
    years = [f"gugik:SkorowidzNMT{y}" for y in range(2018, 2027)]
    assert sorted(_asked(http_server, "GetFeature")) == years and len(_asked(http_server, "GetCapabilities")) == 1
    assert peak[0] == 2  # at once, within the host's slots
    assert not http_server.stray()


def test_wfs_capabilities_on_disk(http_server, tmp_path, capsys):
    """The year layers are kept next to the tile answers, so a new process (a new listing) asks
    only the features; with the update "all" (cache update) it asks the capabilities again, once;
    a GetFeature failing on layers from the file (a layer renamed) asks them again too."""
    recorded = _recorded("wfs/geoportal-nmt")
    _slow_cassettes(http_server, "wfs/geoportal-nmt", "wfs/geoportal-error")
    catalogue = src.SOURCES["geoportal"].nmt
    cache_dir = str(tmp_path / "cache")
    lat, lon = recorded["case"]["lat"], recorded["case"]["lon"]
    grid = Grid(left=475500.0, top=778500.0, res=5.0, height=100, width=100, crs="EPSG:2180")  # in the tile
    layer = _on_server(catalogue, http_server)
    layer.update_index_tile(cache_dir, lat, lon)
    path = layer.index_path(cache_dir, lat, lon)
    with open(path, "rb") as f:
        expected = f.read()
    kept = os.path.join(cache_dir, "poland", "sheet-index", "SkorowidzNMT.capabilities.json")
    with open(kept, encoding="utf-8") as f:
        capabilities = json.load(f)
    assert capabilities["layers"] == json.loads(expected)["layers"] and len(capabilities["layers"]) == 9
    assert capabilities["url"] == layer.index.listing.url
    assert "capabilities" not in json.dumps(cache.rows(cache_dir, "poland"))  # no row: cache status and update skip it

    def again(update=None, first=None):
        """The tile asked by a new listing (a new process), its answer and row deleted first."""
        cache.forget(cache_dir, [path])
        http_server.log.clear()
        new = _on_server(catalogue, http_server)
        if first:
            with open(kept, "w", encoding="utf-8") as f:
                json.dump({**capabilities, "layers": first}, f)
        new._use(cache_dir, update)
        assert new.tiles(grid) is not None  # None: the index not available
        with open(path, "rb") as f:
            assert f.read() == expected
        return new
    again()
    assert len(_asked(http_server, "GetCapabilities")) == 0 and len(_asked(http_server, "GetFeature")) == 9
    new = again("all")
    assert len(_asked(http_server, "GetCapabilities")) == 1 and len(_asked(http_server, "GetFeature")) == 9
    http_server.log.clear()
    new.update_index_tile(cache_dir, lat, lon)  # the same process: the layers it asked for stand
    assert len(_asked(http_server, "GetCapabilities")) == 0
    again(first=["gugik:SkorowidzNMT1900"])  # renamed since: HTTP 400, the capabilities again
    assert _asked(http_server, "GetFeature").count("gugik:SkorowidzNMT1900") == 1
    assert len(_asked(http_server, "GetCapabilities")) == 1 and len(_asked(http_server, "GetFeature")) == 10
    with open(kept, encoding="utf-8") as f:
        assert json.load(f)["layers"] == capabilities["layers"]
    # Older than CAPABILITIES_DAYS: asked again
    with open(kept, "w", encoding="utf-8") as f:
        json.dump({**capabilities, "asked_at": cache.now_iso(ago=(CAPABILITIES_DAYS + 1) * 86400)}, f)
    again()
    assert len(_asked(http_server, "GetCapabilities")) == 1
    assert "index not available" not in capsys.readouterr().out
    assert not http_server.stray()


def test_index_tiles_at_once(tmp_path):
    """The 0.25° tiles of a grid are asked several at once when the listing says so
    (NewestPerSheet.query: tiles_at_once), the first tiles answering last, and merged in the
    order of the tiles as one after another: of equal surveys asked on one day, the listing whose URL sorts first is
    used."""
    import osm
    from rasterio.warp import transform_bounds
    from sources.indexes.cached import CachedIndex, Listing
    from sources.indexes.versions import NewestPerSheet
    grid = Grid(left=500000.0, top=700000.0, res=100.0, height=500, width=500, crs="EPSG:2180")
    order = osm.tiles(*transform_bounds(grid.crs, "EPSG:4326", *grid.bounds))
    asked, lock, active, peak = [], threading.Lock(), [0], [0]

    class Tiles(Listing):
        tiles_at_once = 3

        def fetch(self, lat, lon):
            with lock:
                asked.append((lat, lon))
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.02 * (len(order) - order.index((lat, lon))))
            with lock:
                active[0] -= 1
            return {"sheets": [{"year": 2020, "godlo": "A", "url": f"https://x.example/{lat}_{lon}/A.asc",
                                "crs": "EPSG:2180", "res": 1.0, "extent": [400000, 600000, 600000, 800000]}]}
    index = CachedIndex("test", Tiles(), NewestPerSheet("t/sheets", "EPSG:2180", 1.0), "t", "t")
    index.use(str(tmp_path / "cache"), None)
    sheets = index.tiles(grid)
    assert len(order) > 6 and sorted(asked) == sorted(order) and peak[0] == 3
    assert [s.url for s in sheets] == [min(f"https://x.example/{lat}_{lon}/A.asc" for lat, lon in order)]


def test_tied_sheets_in_one_order(tmp_path):
    """NewestPerSheet's order is total: two overlapping sheets of equal year and equal first two numbers come in the
    same order whatever order the answer lists them in (the name decides), and so do two versions of one godło; a
    name of fewer numbers sorts as before (its missing numbers below any)."""
    from sources.indexes.cached import CachedIndex, Listing
    from sources.indexes.versions import NewestPerSheet, Sheet, _sheet_order
    grid = Grid(left=500000.0, top=700000.0, res=100.0, height=20, width=20, crs="EPSG:2180")

    def item(name, godlo):
        return {"year": 2020, "godlo": godlo, "url": f"https://x.example/{name}.asc", "crs": "EPSG:2180",
                "res": 1.0, "extent": [499000, 697000, 503000, 701000]}

    listed = [item("7_5_B", "B"), item("7_5_A", "A"), item("7_5_C1", "C"), item("7_5_C2", "C")]
    orders = []
    for k, items in enumerate((listed, listed[::-1])):
        class Answer(Listing):
            def fetch(self, lat, lon, items=items):
                return {"sheets": items}
        index = CachedIndex("test", Answer(), NewestPerSheet("t/sheets", "EPSG:2180", 1.0), f"p{k}", "t")
        index.use(str(tmp_path / "cache"), None)
        orders.append([s.name for s in index.tiles(grid)])
    assert orders[0] == orders[1] == ["7_5_C2", "7_5_B", "7_5_A"]
    sheet = lambda name: Sheet(2020, name, name, "", "", 1.0)  # noqa: E731
    assert _sheet_order(sheet("x")) < _sheet_order(sheet("x7")) < _sheet_order(sheet("x7_0")) < _sheet_order(sheet("x8"))


def _area_grid(parts, crs="EPSG:2180", res=100.0, margin=2000.0):
    """A grid over shapely parts (in crs) with their union as its outline."""
    from shapely.ops import unary_union
    outline = unary_union(parts)
    left, bottom, right, top = outline.bounds
    left, bottom, right, top = left - margin, bottom - margin, right + margin, top + margin
    grid = Grid(left=left, top=top, res=res, height=int(round((top - bottom) / res)),
                width=int(round((right - left) / res)), crs=crs)
    grid.area_shape = outline
    return grid


def _box_tiles(grid):
    import osm
    from rasterio.warp import transform_bounds
    return osm.tiles(*transform_bounds(grid.crs, "EPSG:4326", *grid.bounds))


def test_index_tiles_of_a_grid():
    """index_tiles: a circle's grid gets the tiles of its box exactly as before; an area of two parts far
    apart only the tiles under the parts (none between them), in osm.tiles' order; a tile whose edge lies
    just outside the outline is kept by the margin; two parts on both sides of 180° list tiles on both."""
    import osm
    from shapely.geometry import box

    from area import project
    from sources.indexes.cached import INDEX_MARGIN_DEG, index_tiles
    circle = Grid(left=500000.0, top=700000.0, res=100.0, height=500, width=500, crs="EPSG:2180")
    assert index_tiles(circle) == _box_tiles(circle) and len(_box_tiles(circle)) > 6
    # Two squares of 3 km, 220 km apart in both directions, in Poland's CS92 (a box of 112 tiles)
    west_part, east_part = box(300000, 500000, 303000, 503000), box(520000, 700000, 523000, 703000)
    grid = _area_grid([west_part, east_part])
    tiles = index_tiles(grid)
    whole = _box_tiles(grid)
    assert len(whole) > 100 and 2 <= len(tiles) <= 8 and set(tiles) < set(whole)
    assert tiles == sorted(tiles) and tiles == [t for t in whole if t in set(tiles)]
    for part in (west_part, east_part):
        w, s, e, n = project(part, "EPSG:2180", "EPSG:4326").bounds
        assert set(osm.tiles(w, s, e, n)) <= set(tiles)
    # The margin: an outline ending 0.005° short of a tile's edge still lists that tile; 0.02° short does not
    lon_edge, lat = 19.0, 52.0
    for gap, kept in ((0.005, True), (0.02, False)):
        shape = project(box(lon_edge - 0.1, lat - 0.1, lon_edge - gap, lat + 0.1), "EPSG:4326", "EPSG:2180")
        found = index_tiles(_area_grid([shape], margin=5000.0))
        assert ((lat - 0.25, lon_edge) in found and (lat, lon_edge) in found) is kept
        assert (lat, lon_edge - 0.25) in found
    assert 0 < INDEX_MARGIN_DEG < osm.TILE_DEG
    # Across 180°: the outline's parts at 179.9° E and 179.9° W, in UTM zone 60 (EPSG:32660)
    far_west = project(box(179.85, 60.0, 179.95, 60.1), "EPSG:4326", "EPSG:32660")
    far_east = project(box(-179.95, 60.0, -179.85, 60.1), "EPSG:4326", "EPSG:32660")
    both = index_tiles(_area_grid([far_west, far_east], crs="EPSG:32660", margin=5000.0))
    assert {lon for _, lon in both} == {179.75, -180.0} and {lat for lat, _ in both} == {59.75, 60.0}


def test_index_tiles_within_the_grids_box(tmp_path):
    """A grid smaller than its outline (a tile of the country layer carries the whole country's) asks the
    tiles of its own box only: inside the outline every tile of the box, as before 2026-11-08 (osm.tiles of
    the box); across the outline's edge those of the box under it (the margin kept), in osm.tiles' order;
    outside the outline none; and a versions policy asks exactly those and finds the box's files."""
    import osm
    from rasterio.warp import transform_bounds
    from shapely.geometry import box

    from area import project
    from sources.indexes.cached import INDEX_MARGIN_DEG, CachedIndex, index_tiles
    from sources.indexes.versions import NewestPerSheet
    # Two parts in Poland's CS92: a square of 150 km and one of 3 km, 220 km away
    big, small = box(300000, 400000, 450000, 550000), box(670000, 700000, 673000, 703000)

    def tile_grid(left, bottom, side):
        grid = Grid(left=left, top=bottom + side, res=100.0, height=int(side / 100), width=int(side / 100),
                    crs="EPSG:2180")
        grid.area_shape = big.union(small)
        return grid
    inside, across, outside = (tile_grid(360000, 460000, 30000), tile_grid(435000, 470000, 40000),
                               tile_grid(560000, 600000, 30000))
    assert index_tiles(inside) == _box_tiles(inside) and len(_box_tiles(inside)) >= 4
    shape = project(across.area_shape, "EPSG:2180", "EPSG:4326")
    m = INDEX_MARGIN_DEG
    expected = [(lat, lon) for lat, lon in _box_tiles(across)
                if shape.intersects(box(lon - m, lat - m, lon + osm.TILE_DEG + m, lat + osm.TILE_DEG + m))]
    found = index_tiles(across)
    assert found == expected and 0 < len(found) < len(_box_tiles(across))
    assert index_tiles(outside) == []
    # NewestPerSheet asks those tiles only, and keeps the sheets over the grid's box under the outline

    def extent(lat, lon):
        left, bottom, right, top = transform_bounds("EPSG:4326", "EPSG:2180", lon, lat, lon + 0.25, lat + 0.25)
        return [left, bottom, right, top]
    for k, grid in enumerate((inside, across, outside)):
        listing, asked = _counting(lambda lat, lon: [
            {"year": 2020, "godlo": f"{lat}_{lon}", "url": f"https://x.example/{lat}_{lon}/A.asc",
             "crs": "EPSG:2180", "res": 1.0, "extent": extent(lat, lon)}])
        index = CachedIndex("test", listing, NewestPerSheet("t/sheets", "EPSG:2180", 1.0), "n", "t")
        index.use(str(tmp_path / f"cache{k}"), None)
        sheets = index.tiles(grid)
        assert asked == index_tiles(grid) and (len(sheets) > 0) is (grid is not outside)


def _counting(items_of):
    """A Listing counting the tiles asked, answering items_of(lat, lon)."""
    from sources.indexes.cached import Listing
    asked = []

    class Tiles(Listing):
        def fetch(self, lat, lon):
            asked.append((lat, lon))
            return {"sheets": items_of(lat, lon)}
    return Tiles(), asked


def test_versions_ask_the_index_tiles_of_the_outline(tmp_path):
    """NewestPerSheet, ComposedBlocks and ShaPerTile ask the index exactly index_tiles(grid): the tiles under
    an area's outline, not those of its whole box (the USA's box: 680 152 tiles, 99.9 % without its land);
    a file over the outline is found, one between the parts is not."""
    from rasterio.warp import transform_bounds
    from shapely.geometry import box

    from sources.indexes.cached import CachedIndex, index_tiles
    from sources.indexes.metalink import ShaPerTile
    from sources.indexes.versions import ComposedBlocks, NewestPerSheet
    west_part, east_part = box(300000, 500000, 303000, 503000), box(520000, 700000, 523000, 703000)
    grid = _area_grid([west_part, east_part])
    wanted, whole = index_tiles(grid), _box_tiles(grid)
    assert len(wanted) < len(whole) / 10
    between = box(410000, 600000, 413000, 603000)  # a file between the parts, in a tile not asked

    def extent(lat, lon):
        left, bottom, right, top = transform_bounds("EPSG:4326", "EPSG:2180", lon, lat, lon + 0.25, lat + 0.25)
        return [left, bottom, right, top]
    cache_dir = str(tmp_path / "cache")
    # NewestPerSheet: one sheet per tile over the tile's box
    listing, asked = _counting(lambda lat, lon: [
        {"year": 2020, "godlo": f"{lat}_{lon}", "url": f"https://x.example/{lat}_{lon}/A.asc", "crs": "EPSG:2180",
         "res": 1.0, "extent": extent(lat, lon)}])
    index = CachedIndex("test", listing, NewestPerSheet("t/sheets", "EPSG:2180", 1.0), "n", "t")
    index.use(cache_dir, None)
    sheets = index.tiles(grid)
    assert asked == wanted and 2 <= len(sheets) <= len(wanted)
    # ComposedBlocks: a file per tile, and the file between the parts listed in every tile
    listing, asked = _counting(lambda lat, lon: [
        {"name": f"f{lat}_{lon}", "url": f"https://x.example/{lat}_{lon}.tif", "crs": "EPSG:2180",
         "extent": extent(lat, lon), "year": 2020, "published": "2021"},
        {"name": "between", "url": "https://x.example/between.tif", "crs": "EPSG:2180",
         "extent": list(between.bounds), "year": 2020, "published": "2021"}])
    index = CachedIndex("test", listing, ComposedBlocks("t/blocks", 1000, 1.0), "c", "t")
    index.use(cache_dir, None)
    blocks = index.tiles(grid)
    assert asked == wanted and blocks and not any("between" in f[0] for b in blocks for f in b.files)
    assert all(any(f[0].startswith("f") for f in b.files) for b in blocks)
    # ShaPerTile: 1 km tiles named by their km, one per index tile at its south-west corner
    listing, asked = _counting(lambda lat, lon: [
        {"godlo": f"{int(extent(lat, lon)[0] // 1000)}_{int(extent(lat, lon)[1] // 1000)}", "year": 2021,
         "url": f"https://x.example/{lat}_{lon}.tif", "extent": extent(lat, lon), "sha256": "ab" * 32}])
    index = CachedIndex("test", listing, ShaPerTile("t/sha", "EPSG:2180"), "s", "t")
    index.use(cache_dir, None)
    tiles = index.tiles(grid)
    assert asked == wanted and tiles


def test_index_not_available_names_the_error(tmp_path, capsys):
    """The line printed when an index cannot be asked ends with the error's text (cache.clean_error: no query
    strings): an area download retries pass after pass and needs it; the wording before stays."""
    from sources.indexes.cached import CachedIndex, Listing
    from sources.indexes.versions import NewestPerSheet

    class Down(Listing):
        def fetch(self, lat, lon):
            raise IndexUnavailable("HTTP 503 for url: https://x.example/wfs?key=secret&bbox=1")
    index = CachedIndex("Fake sheets", Down(), NewestPerSheet("t/sheets", "EPSG:2180", 1.0), "d", "t")
    index.use(str(tmp_path / "cache"), None)
    grid = Grid(left=500000.0, top=700000.0, res=100.0, height=500, width=500, crs="EPSG:2180")
    assert index.tiles(grid) is None
    out = capsys.readouterr().out
    assert out == ("Fake sheets: index not available (IndexUnavailable); using the cached files "
                   "(HTTP 503 for url: https://x.example/wfs?...)\n")


def test_estimate_lists_the_layers_at_once():
    """search.estimate_search asks the layers' indexes at the same time (each would wait for the
    other at the barrier), the lines in the order of the layers."""
    import types

    import search
    barrier = threading.Barrier(2, timeout=10)

    class Layer:
        def __init__(self, name, n):
            self.description, self.n = name, n

        def estimate(self, grid, cache_dir, update):
            barrier.wait()
            return self.n, self.n, self.n * 10.0
    lines = []
    plan = types.SimpleNamespace(
        params=types.SimpleNamespace(update=None, water="off", coastline="osm", slope_file=None, fill_gaps="off",
                                     access=False),
        nmpt="mark", obstacles=None, access_on=False,
        emit=lambda kind, text: lines.append(text), layers=[Layer("terrain", 2), Layer("surface", 3)],
        grid=Grid(left=0.0, top=1000.0, res=10.0, height=100, width=100, crs="EPSG:2180"),
        paths=types.SimpleNamespace(cache="unused", work="unused"), tiles=None, area=None,
        source=types.SimpleNamespace(name="test"))
    estimate = search.estimate_search(plan)
    assert lines == ["terrain: 2 tiles, 2 to download (~20 MB)", "surface: 3 tiles, 3 to download (~30 MB)"]
    assert estimate.download_mb == 50.0
    assert estimate.work_gb == 100 * 100 * 8 / 1e9  # nmt.npy and nmpt.npy (search.work_bytes)


# The composed layer, with fake parts

class FakeIndex(src.composed.Index):
    """Tiles 0..n-1 of a fake grid; tile 2 is where the service has no data."""

    def __init__(self, n):
        self.n = n

    def tiles(self, grid):
        return list(range(self.n))

    def path(self, cache_dir, tile):
        return os.path.join(cache_dir, "fake", "layer", f"{tile}.bin")

    def request(self, tile):
        return {"tile": tile, "url": f"https://fake.example/{tile}.bin"}

    def tile_of(self, path):
        name = path.removeprefix("fake/layer/")
        return int(name[:-4]) if name != path and name.endswith(".bin") else None

    def bounds_wgs84(self, tile):
        return tile, 0, tile + 1, 1


class FakeReader(src.composed.Reader):
    def __init__(self):
        self.fetched = []

    def fetch(self, request, path):
        self.fetched.append(request["tile"])
        if request["tile"] == 2:
            return src.Fetched(0, request["url"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x" * 10)
        return src.Fetched(10, request["url"])

    def url(self, request):
        return request["url"]

    def unavailable(self):
        return "not here" if not self.fetched else None


class FakeLayer(src.composed.ComposedLayer):
    description, folder, native_res, _bytes = "Fake", "fake/layer", 1.0, 1e6

    def __init__(self, n):
        self.index, self.reader = FakeIndex(n), FakeReader()


def test_composed_layer(tmp_path, capsys):
    """A composed layer is a Layer made of its index and its reader: tiles, paths, estimates,
    the download of every layer with its locks and the cache's records."""
    layer, cache_dir = FakeLayer(4), str(tmp_path)
    assert layer.tiles(None) == [0, 1, 2, 3]
    assert layer.tile_path(cache_dir, 1) == os.path.join(cache_dir, "fake", "layer", "1.bin")
    assert layer.tile_of("fake/layer/3.bin") == 3 and layer.tile_of("other/3.bin") is None
    assert layer.tile_url(1) == "https://fake.example/1.bin" and layer.bounds_wgs84(1) == (1, 0, 2, 1)
    assert layer.has_data_near(0, 0, cache_dir) is None and layer.unavailable() == "not here"
    assert layer.estimate(None, cache_dir, None) == (4, 4, 4.0)
    src.download_layers([(layer, "fake")], None, cache_dir)
    assert sorted(layer.reader.fetched) == [0, 1, 2, 3] and layer.unavailable() is None
    assert "Fake: 4 tiles (0 cached, 4 to download)" in capsys.readouterr().out
    assert [cache.state(cache_dir, layer.tile_path(cache_dir, t)) for t in range(4)] == ["ok", "ok", "missing", "ok"]
    assert layer.estimate(None, cache_dir, None) == (4, 0, 0.0)
    assert layer.used(None, cache_dir)["paths"] == ["fake/layer/0.bin", "fake/layer/1.bin", "fake/layer/3.bin"]
    layer.reader.fetched.clear()
    src.download_layers([(layer, "fake")], None, cache_dir)
    assert layer.reader.fetched == []  # all cached or missing


def _statements(monkeypatch):
    """The SQL statements run on the cache's index connections from now on (cache._connect traced)."""
    run, connect = [], cache._connect

    def traced(cache_dir, top):
        db = connect(cache_dir, top)
        db.set_trace_callback(run.append)
        return db
    monkeypatch.setattr(cache, "_connect", traced)
    return run


def test_used_records_the_stored_checksums(tmp_path, monkeypatch):
    """Layer.used gives its entry `identity`: the index's stored sha256 of each file, parallel to `paths`, None for a
    file the index holds no checksum for (adopted by hand); read in the lookup cache.touch makes for the fetch
    times, so noting a layer's files runs the same statements as touch alone, one SELECT per file."""
    layer, cache_dir = FakeLayer(4), str(tmp_path)
    src.download_layers([(layer, "fake")], None, cache_dir)
    adopted = layer.tile_path(cache_dir, 1)
    with open(adopted, "ab") as f:  # replaced by hand: its row loses the checksum
        f.write(b"!")
    db = cache._connect(cache_dir, "fake")
    with db:
        db.execute("UPDATE files SET sha256 = NULL WHERE path = ?", ("layer/1.bin",))
    db.close()
    used = layer.used(None, cache_dir)
    assert used["paths"] == ["fake/layer/0.bin", "fake/layer/1.bin", "fake/layer/3.bin"]
    expected = [cache.info(cache_dir, layer.tile_path(cache_dir, t))["sha256"] for t in (0, 3)]
    assert used["identity"] == {"sha256": [expected[0], None, expected[1]]} and all(len(s) == 64 for s in expected)
    assert list(used)[-1] == "identity" and set(used) == {"layer", "folder", "files", "fetched", "paths", "identity"}
    files = layer.files(None, cache_dir)
    run = _statements(monkeypatch)
    cache.touch(cache_dir, files)
    alone, run[:] = list(run), []
    layer.used(None, cache_dir)
    assert len(run) == len(alone) and sum(s.startswith("SELECT") for s in run) == len(files) == 3
    assert cache.stored_checksums(cache_dir, used["paths"] + ["fake/layer/9.bin", "nothing/here.tif"]) == \
        [expected[0], None, expected[1], None, None]
    assert not os.path.exists(os.path.join(cache_dir, "nothing"))  # read only: no index made for a folder


class GridLayer(FakeLayer):
    """A fake layer whose tiles are those of its grid: the tiles 0..grid-1, in a folder of its own; it records the
    grids it was asked about."""

    def __init__(self, name):
        super().__init__(0)
        self.folder, self.asked, self.done = f"fake/{name}", [], []
        self.index.tiles = lambda grid: self.asked.append(grid) or list(range(grid))
        self.index.path = lambda cache_dir, tile: os.path.join(cache_dir, "fake", name, f"{tile}.bin")

    def downloaded(self, grid, cache_dir):
        self.done.append(grid)


def test_download_layers_with_a_grid_per_layer(tmp_path, capsys):
    """An entry (layer, label, grid) downloads that layer over its own grid in the same pool (the country
    prefetch's neighbours); the others over the call's grid; a layer named twice keeps its first grid."""
    own, other = GridLayer("own"), GridLayer("other")
    src.download_layers([(own, "terrain"), (other, "gap fill (other)", 2), (other, "surface", 5)], 3, str(tmp_path))
    assert sorted(own.reader.fetched) == [0, 1, 2] and sorted(other.reader.fetched) == [0, 1]
    assert set(own.asked) == {3} and set(other.asked) == {2}
    assert (own.done, other.done) == ([3], [2, 2])  # Layer.downloaded once per entry, as before
    out = capsys.readouterr().out
    assert "Fake: 3 tiles (0 cached, 3 to download)" in out and "Fake: 2 tiles (0 cached, 2 to download)" in out


def test_composed_prune_lists_a_folder_once(tmp_path, monkeypatch):
    """ComposedBlocks.prune deletes exactly the files the per-block code of before deleted (os.path.exists of
    every block's file, then a listing of its folder for each cached block), in the same order, whether
    existing() lists the folders or asks file by file; and each folder is listed once for the others, however
    many of its blocks are cached."""
    from sources.indexes import versions as vs

    def old_prune(policy, cache_dir, tiles):  # the code of before (main a86b86e8), without the deletion
        older = []
        for block in tiles:
            if os.path.exists(policy.path(cache_dir, block)):
                folder = os.path.dirname(policy.path(cache_dir, block))
                found = [os.path.join(folder, n) for n in os.listdir(folder)] if os.path.isdir(folder) else []
                older += [p for p in found if (b := policy._block_of(p)) is not None
                          and (b.i, b.j) == (block.i, block.j) and b.key != block.key]
        return older

    for listing_from in (1, 10 ** 9):
        monkeypatch.setattr(vs, "LISTING_FROM", listing_from)
        rng = np.random.default_rng(5)
        cache_dir = str(tmp_path / f"cache{listing_from}")
        policy = vs.ComposedBlocks("t/blocks", 1000, 1.0)
        tiles = []
        for i in range(395, 425):          # four folders across i // 10
            for j in range(4400, 4405):
                keys = [f"{k:08x}" for k in rng.integers(0, 16 ** 8, int(rng.integers(1, 4)))]
                versions = [vs.Block("EPSG:26912", i, j, 1000, 2015 + n, key) for n, key in enumerate(keys)]
                tiles.append(versions[-1])
                for block in versions:
                    if rng.random() < 0.6:
                        path = policy.path(cache_dir, block)
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        open(path, "wb").close()
        tiles.append(vs.Block("EPSG:26911", 700, 4400, 1000, 2020, "0000aaaa"))   # a folder that is not there
        stray = os.path.join(os.path.dirname(policy.path(cache_dir, tiles[0])), "notes.txt")
        open(stray, "wb").close()          # not a block's file: never an "other"
        expected = old_prune(policy, cache_dir, tiles)
        deleted, listed, scanned = [], [], []
        monkeypatch.setattr(vs.cache, "forget", lambda c, paths: deleted.extend(paths))
        listdir, scandir = os.listdir, os.scandir
        monkeypatch.setattr(vs.os, "listdir", lambda p: listed.append(p) or listdir(p))
        monkeypatch.setattr(vs.os, "scandir", lambda p: scanned.append(p) or scandir(p))
        assert policy.prune(cache_dir, tiles) == len(expected) and deleted == expected and len(expected) > 20
        monkeypatch.setattr(vs.os, "listdir", listdir)
        monkeypatch.setattr(vs.os, "scandir", scandir)
        asked = {os.path.dirname(policy.path(cache_dir, b)) for b in tiles}
        cached = {os.path.dirname(policy.path(cache_dir, b)) for b in tiles
                  if os.path.exists(policy.path(cache_dir, b))}
        assert len(asked) == 5 and len(cached) == 4
        if listing_from == 1:   # existing() lists every folder asked about, and that listing serves the others
            assert sorted(scanned) == sorted(asked) and listed == []
        else:                   # file by file: each folder with a cached block listed once, not once a block
            assert scanned == [] and sorted(listed) == sorted(cached)
        assert os.path.exists(stray)
    # a caller without the memo (none in the code today) lists as before
    block = next(b for b in tiles if os.path.exists(policy.path(cache_dir, b)))
    assert policy._others(cache_dir, block) == policy._others(cache_dir, block, {})


def test_prune_asks_a_folder_once(tmp_path, monkeypatch):
    """NewestPerSheet.prune deletes exactly the files of the other surveys the per-file code of before
    deleted (os.path.exists of every cached sheet and then of its other surveys), whether existing()
    lists the folder or asks file by file, and existing() answers as os.path.exists: a missing folder,
    a folder where a file is asked about, a name ending in a dot, and on Windows a name in other case."""
    from sources.indexes import versions as vs

    def old_prune(policy, cache_dir, tiles):  # the code of before (main d466347), without the deletion
        older = []
        for sheet in tiles:
            if os.path.exists(policy.path(cache_dir, sheet)):
                older += [policy.path(cache_dir, v) for v in policy._versions.get(sheet.godlo, ())
                          if v != sheet and os.path.exists(policy.path(cache_dir, v))]
        return older

    for listing_from in (1, 10 ** 9):
        monkeypatch.setattr(vs, "LISTING_FROM", listing_from)
        rng = np.random.default_rng(3)
        cache_dir = str(tmp_path / f"cache{listing_from}")
        policy = vs.NewestPerSheet("pl/nmt", "EPSG:2180", 1.0)
        os.makedirs(os.path.join(cache_dir, "pl", "nmt"))
        tiles = []
        for g in range(150):
            years = sorted(int(y) for y in rng.choice(np.arange(2018, 2027), int(rng.integers(1, 5)), replace=False))
            sheets = [vs.Sheet(y, f"{y}0_{g}_S-{g}", f"S-{g}", "", "EPSG:2180", 1.0) for y in years]
            policy._versions[f"S-{g}"] = set(sheets)
            tiles.append(sheets[-1])
            for s in sheets:
                if rng.random() < 0.6:
                    with open(policy.path(cache_dir, s), "wb") as f:
                        f.write(b"x")
        ghost = next(s for s in tiles if not os.path.exists(policy.path(cache_dir, s)))
        os.makedirs(policy.path(cache_dir, ghost))  # a folder where a sheet's file would be
        expected = old_prune(policy, cache_dir, tiles)
        before = sorted(os.listdir(os.path.join(cache_dir, "pl", "nmt")))
        deleted, listed = [], []
        monkeypatch.setattr(vs.cache, "forget", lambda c, paths: deleted.extend(paths))
        scandir = os.scandir
        monkeypatch.setattr(vs.os, "scandir", lambda p: listed.append(p) or scandir(p))
        assert policy.prune(cache_dir, tiles) == len(expected) and deleted == expected and len(expected) > 20
        monkeypatch.setattr(vs.os, "scandir", scandir)
        assert len(listed) == (1 if listing_from == 1 else 0)  # one listing for both questions, or none
        assert sorted(os.listdir(os.path.join(cache_dir, "pl", "nmt"))) == before

        folder = os.path.join(cache_dir, "pl", "nmt")
        names = sorted(os.listdir(folder))
        asked = [os.path.join(folder, n) for n in names[:40]] + [os.path.join(folder, "none.tif"),
                 os.path.join(folder, names[0] + "."), os.path.join(cache_dir, "missing", "a.tif"),
                 os.path.join(folder, names[1].upper())]
        assert vs.existing(asked, listing_from) == [os.path.exists(p) for p in asked]
        assert vs.existing(asked, 1) == vs.existing(asked, 10 ** 9)
        kept = {}
        assert vs.existing(asked, 1, kept) == vs.existing(asked, 1, kept) == vs.existing(asked, 10 ** 9)
