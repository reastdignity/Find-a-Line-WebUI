"""Download code against fake services (no network)."""

import functools
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import rasterio as rio
import requests
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cache  # noqa: E402
import sources as src  # noqa: E402
from http_server import Answer  # noqa: E402
from tile_values import TILE_EPS, same_tile  # noqa: E402

EXTENT = (-1000.0, -1000.0, 1000.0, 63.4)  # the coverage ends 63.4 m above the bottom of tile 0_0


def height(x, y):
    """The value of the fake coverage at a point."""
    return x * 1000 + y


class FakeResponse:
    def __init__(self, content=b"", text=""):
        self.content, self.text = content, text
        self.headers = {"content-type": "image/tiff"}
        self.url = "https://wcs.example/ows"

    def raise_for_status(self):
        pass


def fake_get(url, params=None, **kwargs):
    """GetCoverage like Malta's WCS: 404 (None) when the box reaches beyond the coverage."""
    boxes = {}
    for key, value in params:
        if key == "SUBSET":
            axis, low, high = re.fullmatch(r"(\w+)\(([^,]+),([^)]+)\)", value).groups()
            boxes[axis] = (float(low), float(high))
    (left, right), (bottom, top) = boxes["E"], boxes["N"]
    if left < EXTENT[0] or bottom < EXTENT[1] or right > EXTENT[2] or top > EXTENT[3]:
        return None
    return FakeResponse(_geotiff((left, bottom, right, top)))


def _geotiff(box) -> bytes:
    """The fake coverage (height) over a box (left, bottom, right, top) as a GeoTIFF of 1 m pixels."""
    left, bottom, right, top = box
    width, rows = round(right - left), round(top - bottom)
    ys, xs = np.mgrid[0:rows, 0:width]
    band = height(left + xs + 0.5, top - ys - 0.5).astype(np.float32)
    with MemoryFile() as memfile:
        with memfile.open(driver="GTiff", width=width, height=rows, count=1, dtype="float32",
                          crs="EPSG:32633", transform=from_origin(left, top, 1, 1)) as dst:
            dst.write(band, 1)
        return memfile.read()


def _subset_box(query) -> tuple:
    """(left, bottom, right, top) of the SUBSET parameters of a GetCoverage query (pairs)."""
    boxes = {}
    for key, value in query:
        if key == "SUBSET":
            axis, low, high = re.fullmatch(r"(\w+)\(([^,]+),([^)]+)\)", value).groups()
            boxes[axis] = (float(low), float(high))
    return boxes["E"][0], boxes["N"][0], boxes["E"][1], boxes["N"][1]


def fake_describe(url, params=None, **kwargs):
    return FakeResponse(text=f'<gml:Envelope axisLabels="E N"><gml:lowerCorner>{EXTENT[0]} {EXTENT[1]}'
                             f'</gml:lowerCorner><gml:upperCorner>{EXTENT[2]} {EXTENT[3]}</gml:upperCorner>')


@pytest.fixture
def layer(monkeypatch):
    monkeypatch.setattr(src.net, "_get", fake_get)
    monkeypatch.setattr(requests, "get", fake_describe)
    return src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                        tile_px=100, fetch_res=1.0, axes=("E", "N"))


def test_tile_at_the_edge_of_the_coverage(layer, tmp_path):
    """A tile reaching beyond the coverage gets the data inside it, on its own pixel grid."""
    path = str(tmp_path / "0_0.tif")
    fetched = layer.download_tile((1.0, 0, 0), path)
    assert fetched.received > 0
    with rio.open(path) as tile:
        band = tile.read(1)
        assert tile.transform == from_origin(0, 100, 1, 1)
    inside = 63  # whole pixels below 63.4 m
    assert np.isnan(band[:100 - inside]).all()
    ys, xs = np.mgrid[100 - inside:100, 0:100]
    assert np.array_equal(band[100 - inside:], height(xs + 0.5, 100 - ys - 0.5).astype(np.float32))


def test_tile_outside_the_coverage(layer, tmp_path):
    path = str(tmp_path / "0_1.tif")
    assert layer.download_tile((1.0, 0, 1), path).received == 0  # recorded as missing
    assert not os.path.exists(path)


def test_error_outside_the_coverage(monkeypatch, tmp_path):
    """A service answering an error (the Environment Agency's HTTP 500), not a 404, for a request
    wholly outside its coverage: such a tile is missing, the next one outside is not asked at all;
    a tile partly outside is still requested (the server clips it); an error inside still fails."""
    asked = []

    def failing_outside(url, params=None, **kwargs):
        boxes = dict(re.fullmatch(r"(\w+)\(([^,]+),([^)]+)\)", v).group(1, 2) for k, v in params if k == "SUBSET")
        asked.append(boxes)
        left, bottom = float(boxes["E"]), float(boxes["N"])
        if left >= EXTENT[2] or bottom >= EXTENT[3]:
            raise RuntimeError("HTTP 500: Internal Server Error")  # what net._get raises after its retries
        top = min(bottom + 100, EXTENT[3])
        clipped = [(k, f"N({bottom:.3f},{top:.3f})" if v.startswith("N(") else v) for k, v in params]
        return fake_get(url, clipped)
    monkeypatch.setattr(src.net, "_get", failing_outside)
    monkeypatch.setattr(requests, "get", fake_describe)
    layer = src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                         tile_px=100, fetch_res=1.0, axes=("E", "N"))
    assert layer.download_tile((1.0, 0, 3), str(tmp_path / "a.tif")).received == 0   # wholly outside: missing
    assert len(asked) == 1
    assert layer.download_tile((1.0, 12, 0), str(tmp_path / "b.tif")).received == 0  # outside the known extent
    assert len(asked) == 1                                                          # nothing asked
    assert layer.download_tile((1.0, 0, 0), str(tmp_path / "c.tif")).received > 0   # partly outside
    assert len(asked) == 2
    with rio.open(tmp_path / "c.tif") as tile:
        assert np.isfinite(tile.read(1)[-1]).all() and np.isnan(tile.read(1)[0]).all()

    def failing(url, params=None, **kwargs):
        raise RuntimeError("HTTP 500: Internal Server Error")
    monkeypatch.setattr(src.net, "_get", failing)
    with pytest.raises(RuntimeError, match="Could not download"):
        layer.download_tile((1.0, -1, -1), str(tmp_path / "d.tif"))


EA_500 = b'{"message":"Internal server error","statusCode":500,"code":"internal_error"}'


def _wcs_service(server, path: str, fails, extent=(-1e6, -1e6, 1e6, 1e6)):
    """A WCS 2.0.1 on the local server at path: GetCoverage of any box as a GeoTIFF of the fake coverage, or
    the Environment Agency's HTTP 500 for a box `fails(box)`; DescribeCoverage with `extent`."""
    def answer(request):
        if dict(request.query).get("REQUEST") == "DescribeCoverage":
            body = (f'<gml:Envelope axisLabels="E N"><gml:lowerCorner>{extent[0]} {extent[1]}</gml:lowerCorner>'
                    f'<gml:upperCorner>{extent[2]} {extent[3]}</gml:upperCorner></gml:Envelope>')
            return Answer(200, body.encode(), {"Content-Type": "text/xml"})
        box = _subset_box(request.query)
        if fails(box):
            return Answer(500, EA_500, {"Content-Type": "application/json"})
        return Answer(200, _geotiff(box), {"Content-Type": "image/tiff"})
    server.route(path, answer)


def _wcs_layer(server, path: str, tile_px: int, **kwargs):
    return src.WcsTiles("Fake DTM", server.url(path), "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                        tile_px=tile_px, fetch_res=1.0, axes=("E", "N"), **kwargs)


def _asked_widths(server, path: str):
    """The width in pixels of every GetCoverage box asked of the service at path."""
    return [round(b[2] - b[0]) for b in (_subset_box(r.query) for r in server.requests(path)
                                        if dict(r.query).get("REQUEST") == "GetCoverage")]


def test_split_on_error(http_server, tmp_path, monkeypatch, capsys):
    """split_on_error (the Environment Agency's WCS answers HTTP 500 for a box not wholly covered by its
    granules, also for a 2 km tile of real land at the Welsh border): a tile answered 500 is asked again as a
    quadtree of pieces down to SPLIT_MIN_PX, composed on the tile's pixels, a piece failing at the floor left
    without data; a tile none of whose pieces answered is an error, never missing; a reader without the flag
    fails as before."""
    from sources.readers.wcsreader import SPLIT_MIN_PX
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    # Any box reaching the NE corner of 250 m fails: the tile, its NE quarter and the quarter's NE piece
    _wcs_service(http_server, "/corner", lambda box: box[2] > 750 and box[3] > 750)
    layer = _wcs_layer(http_server, "/corner", 1000, split_on_error=True)
    path = str(tmp_path / "split.tif")
    fetched = layer.download_tile((1.0, 0, 0), path)
    assert fetched.received > 0 and fetched.url == http_server.url("/corner")
    with rio.open(path) as tile:
        assert tile.transform == from_origin(0, 1000, 1, 1)
        band = tile.read(1)
    ys, xs = np.mgrid[0:1000, 0:1000]
    truth = height(xs + 0.5, 1000 - ys - 0.5).astype(np.float32)
    assert np.isnan(band[:250, 750:]).all()                      # the piece that failed at the floor
    valid = np.isfinite(band)
    assert valid.sum() == 1000 * 1000 - 250 * 250 and np.array_equal(band[valid], truth[valid])
    # The whole tile net.RETRIES times, then the four quarters and the four pieces of the failing quarter once each
    widths = _asked_widths(http_server, "/corner")
    r = src.net.RETRIES
    assert sorted(widths) == [250] * 4 + [500] * 4 + [1000] * r
    assert min(widths) == SPLIT_MIN_PX == 250
    out = capsys.readouterr().out
    assert "tile 0_0: asked in 7 pieces down to 250 px, 1 failed" in out  # 6 answered, 1 left without data

    # Every box fails (tile_px 500: the tile and its four pieces of 250 px): an error, nothing written
    _wcs_service(http_server, "/all", lambda box: True)
    layer = _wcs_layer(http_server, "/all", 500, split_on_error=True)
    path = str(tmp_path / "all.tif")
    with pytest.raises(RuntimeError, match=r"Could not download .*tile 0_0: its 4 pieces .*failed too: HTTP 500"):
        layer.download_tile((1.0, 0, 0), path)
    assert not os.path.exists(path)
    assert sorted(_asked_widths(http_server, "/all")) == [250] * 4 + [500] * r  # each piece once

    # Without the flag: the error as before, one box asked
    layer = _wcs_layer(http_server, "/corner", 1000)
    before = len(_asked_widths(http_server, "/corner"))
    with pytest.raises(RuntimeError, match=r"Could not download .*tile 0_0: HTTP 500"):
        layer.download_tile((1.0, 0, 0), str(tmp_path / "plain.tif"))
    assert _asked_widths(http_server, "/corner")[before:] == [1000] * r
    assert not os.path.exists(tmp_path / "plain.tif")


def test_split_pieces_asked_once(http_server, tmp_path, monkeypatch):
    """A 2 km tile wholly beyond the granules (every box answers 500): the whole tile keeps net._get's attempts
    with the backoff, then the 4 + 16 + 64 pieces of the quadtree are asked once each with no sleep between
    them (1 + 4 + 16 + 64 = 85 boxes, 84 + net.RETRIES requests), an error at the end, nothing written: about
    half a minute under the Environment Agency's rate instead of ten minutes with three attempts a piece."""
    sleeps = []
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: sleeps.append(attempt))
    _wcs_service(http_server, "/sea", lambda box: True)
    layer = _wcs_layer(http_server, "/sea", 2000, split_on_error=True)
    path = str(tmp_path / "sea.tif")
    with pytest.raises(RuntimeError, match=r"Could not download .*tile 0_0: its 64 pieces .*failed too: HTTP 500"):
        layer.download_tile((1.0, 0, 0), path)
    assert not os.path.exists(path)
    widths = _asked_widths(http_server, "/sea")
    r = src.net.RETRIES
    assert sorted(widths) == [250] * 64 + [500] * 16 + [1000] * 4 + [2000] * r
    assert len(widths) == 84 + r and len(sleeps) == r               # the backoff for the whole tile only
    assert widths[:r] == [2000] * r and widths[r:r + 4] == [1000] * 4  # the whole first, then the quadtree


def test_failed_request_clipped_to_the_extent(http_server, tmp_path, monkeypatch):
    """A request that fails (not only a 404) for a box straddling the coverage extent's edge is asked again
    clipped to the extent, with any reader; with split_on_error the clipped box failing too is asked in
    pieces."""
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    # The extent ends at N 600; the service fails for a box reaching beyond it, as the Environment Agency's does
    _wcs_service(http_server, "/edge", lambda box: box[3] > 600, extent=(-1e6, -1e6, 1e6, 600))
    layer = _wcs_layer(http_server, "/edge", 1000)
    path = str(tmp_path / "edge.tif")
    assert layer.download_tile((1.0, 0, 0), path).received > 0
    with rio.open(path) as tile:
        assert tile.transform == from_origin(0, 1000, 1, 1)
        band = tile.read(1)
    assert np.isnan(band[:400]).all() and np.isfinite(band[400:]).all()
    ys, xs = np.mgrid[400:1000, 0:1000]
    assert np.array_equal(band[400:], height(xs + 0.5, 1000 - ys - 0.5).astype(np.float32))
    heights = [round(b[3] - b[1]) for b in (_subset_box(r.query) for r in http_server.requests("/edge")
                                           if dict(r.query).get("REQUEST") == "GetCoverage")]
    assert heights == [1000] * src.net.RETRIES + [600]

    # The clipped box fails too (the NE corner of the inner part): pieces of the inner part
    _wcs_service(http_server, "/inner", lambda box: box[3] > 600 or (box[2] > 750 and box[3] > 350),
                 extent=(-1e6, -1e6, 1e6, 600))
    layer = _wcs_layer(http_server, "/inner", 1000, split_on_error=True)
    path = str(tmp_path / "inner.tif")
    assert layer.download_tile((1.0, 0, 0), path).received > 0
    with rio.open(path) as tile:
        band = tile.read(1)
    assert np.isnan(band[:400]).all()
    # The inner box is 1000 x 600 px: halved once each way (300 px rows cannot be halved again), its NE piece
    # of 500 x 300 fails and is halved along its columns only, the 250 x 300 piece at the corner fails at the floor
    assert np.isnan(band[400:700, 750:]).all() and np.isfinite(band[700:]).all() and np.isfinite(band[400:, :750]).all()


def blended(x, y):
    """A coverage with data west of x = 150 m and around a hole, blended with zero next to its edges
    as South Tyrol's 2.5 m models are at the province's border; NaN where it has none."""
    value = (2000 + x + y / 1000).astype(np.float32)
    hole = (x - 60) ** 2 + (y + 120) ** 2 < 15 ** 2
    value[(x > 150) | hole] = np.nan
    near = ((x > 147) & (x <= 150)) | (((x - 60) ** 2 + (y + 120) ** 2 < 18 ** 2) & ~hole)
    value[near] *= 0.1
    return value


def fake_blended(url, params=None, **kwargs):
    """GetCoverage of any box of the blended coverage, on whole metres."""
    boxes = {}
    for key, value in params:
        if key == "SUBSET":
            axis, low, high = re.fullmatch(r"(\w+)\(([^,]+),([^)]+)\)", value).groups()
            boxes[axis] = (float(low), float(high))
    (left, right), (bottom, top) = boxes["E"], boxes["N"]
    width, rows = round(right - left), round(top - bottom)
    ys, xs = np.mgrid[0:rows, 0:width]
    band = blended(left + xs + 0.5, top - ys - 0.5)
    with MemoryFile() as memfile:
        with memfile.open(driver="GTiff", width=width, height=rows, count=1, dtype="float32",
                          crs="EPSG:32633", transform=from_origin(left, top, 1, 1)) as dst:
            dst.write(band, 1)
        return FakeResponse(memfile.read())


def _blended_layer(tile_px, edge_px):
    return src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                        tile_px=tile_px, fetch_res=1.0, axes=("E", "N"), edge_px=edge_px)


def test_edge_pixels_dropped(monkeypatch, tmp_path):
    """edge_px: the pixels next to no data (blended with zero) are dropped, the others kept; the
    tile is requested edge_px pixels larger on each side and has its folder of its own; without
    it, the request is the tile and the blended pixels stay."""
    asked = []

    def recording(url, params=None, **kwargs):
        asked.append([v for k, v in params if k == "SUBSET"])
        return fake_blended(url, params)
    monkeypatch.setattr(src.net, "_get", recording)
    ys, xs = np.mgrid[0:200, 0:200]
    truth = blended(xs + 0.5, -ys - 0.5)
    for edge_px in (0, 3):
        layer = _blended_layer(200, edge_px)
        path = str(tmp_path / f"e{edge_px}.tif")
        layer.download_tile((1.0, 0, -1), path)
        low, high = f"{-edge_px:.3f}", f"{200 + edge_px:.3f}"
        assert asked.pop() == [f"E({low},{high})", f"N({-200 - edge_px:.3f},{edge_px:.3f})"]
        with rio.open(path) as tile:
            assert tile.transform == from_origin(0, 0, 1, 1)
            band = tile.read(1)
        if not edge_px:
            assert same_tile(band, truth)  # the blended pixels as served
            assert layer.tile_path("c", (1.0, 0, -1)).replace(os.sep, "/") == \
                "c/fake/dtm/1/epsg32633-1m-200px-tif/0_-1.tif"
            continue
        assert layer.tile_path("c", (1.0, 0, -1)).replace(os.sep, "/") == \
            "c/fake/dtm/1/epsg32633-1m-200px-tif-e3/0_-1.tif"
        # Every pixel left is a true value, and every true value 3 pixels from no data is left
        assert np.nanmin(band) >= 2000 - 1
        far = ndimage_far(np.isfinite(truth), 3)
        assert np.array_equal(np.isfinite(band), far)
        assert same_tile(band[far], truth[far])


def ndimage_far(valid, n):
    """The pixels more than n pixels (3 x 3 neighbourhood) from no data."""
    from scipy import ndimage
    return ndimage.binary_erosion(valid, structure=np.ones((3, 3), bool), iterations=n, border_value=1)


def test_edge_pixels_not_at_tile_borders(monkeypatch, tmp_path):
    """A tile border inside the data is no edge: four tiles of 100 px give the pixels of one of 200 px."""
    monkeypatch.setattr(src.net, "_get", fake_blended)
    big = str(tmp_path / "big.tif")
    _blended_layer(200, 3).download_tile((1.0, 0, -1), big)
    with rio.open(big) as tile:
        whole = tile.read(1)
    small = _blended_layer(100, 3)
    for i, j in ((0, -1), (1, -1), (0, -2), (1, -2)):
        path = str(tmp_path / f"{i}_{j}.tif")
        small.download_tile((1.0, i, j), path)
        with rio.open(path) as tile:
            r0, c0 = (-1 - j) * 100, i * 100
            assert tile.transform == from_origin(c0, -r0, 1, 1)
            assert same_tile(tile.read(1), whole[r0:r0 + 100, c0:c0 + 100], 2 * TILE_EPS)  # tiles written apart


def test_wcs_tiles_of_a_tall_area():
    """The tiles of an area under a WCS tiling scan the whole box of the grid: an outline one tile wide and
    three tall lists all three (until 2026-11-08 the loop over the rows used half the grid's width as its
    reach, written for circles, so a tall area lost its top and bottom rows: Norway's mainland was missed
    entirely); a wide one as before; a circle's tiles stay those reaching into the circle."""
    import grid as gd
    from shapely.geometry import box
    layer = src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                         tile_px=100, fetch_res=1.0, axes=("E", "N"))
    tall = box(10, 10, 90, 290)
    grid = gd.make_grid(tall.bounds, 1.0, "EPSG:32633")
    grid.area_shape = tall
    assert layer.tiles(grid) == [(1.0, 0, 0), (1.0, 0, 1), (1.0, 0, 2)]
    wide = box(10, 10, 290, 90)
    grid = gd.make_grid(wide.bounds, 1.0, "EPSG:32633")
    grid.area_shape = wide
    assert layer.tiles(grid) == [(1.0, 0, 0), (1.0, 1, 0), (1.0, 2, 0)]
    circle = gd.make_grid((0, 0, 300, 300), 1.0, "EPSG:32633")  # the 9 tiles of the box and the 2 touching the
    assert layer.tiles(circle) == [(1.0, i, j) for i in range(4) for j in range(4)  # circle at the top and right
                                   if (i < 3 and j < 3) or (i, j) in ((1, 3), (3, 1))]
    # The memo: the same grid answers again, a copy; another grid anew
    first = layer.tiles(grid)
    first.append("changed")
    assert layer.tiles(grid) == [(1.0, 0, 0), (1.0, 1, 0), (1.0, 2, 0)]
    grid.area_shape = box(10, 10, 190, 90)
    assert layer.tiles(grid) == [(1.0, 0, 0), (1.0, 1, 0)]


def test_tiles_from_an_origin(monkeypatch, tmp_path):
    """A coverage whose pixel edges are at 0.5 m: its tiles start there, are requested on its
    own pixels and cached in a folder of their own; without an origin, as before."""
    import grid as gd
    monkeypatch.setattr(src.net, "_get", fake_get)
    monkeypatch.setattr(requests, "get", fake_describe)
    kwargs = dict(tile_px=100, fetch_res=1.0, axes=("E", "N"))
    plain = src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                         **kwargs)
    moved = src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                         origin=(0.5, 0.5), **kwargs)
    assert plain.tile_path("c", (1.0, -1, -1)).replace(os.sep, "/") == "c/fake/dtm/1/epsg32633-1m-100px-tif/-1_-1.tif"
    path = moved.tile_path("c", (1.0, -1, -1)).replace(os.sep, "/")
    assert path == "c/fake/dtm/1/epsg32633-1m-100px-tif-o0.5_0.5/-1_-1.tif"
    assert moved.tile_of(path[2:]) == (1.0, -1, -1) and plain.tile_of(path[2:]) is None
    # A grid from 0.1 to 0.4 m: in tile 0 of the plain tiling, in tile -1 of the moved one (it ends at 0.5)
    grid = gd.make_grid((0.1, 0.1, 0.4, 0.4), 0.1, "EPSG:32633")
    assert plain.tiles(grid) == [(1.0, 0, 0)]
    assert moved.tiles(grid) == [(1.0, -1, -1)]
    assert moved.index.edges((1.0, -1, -1)) == (-99.5, -99.5, 0.5, 0.5)
    out = str(tmp_path / "t.tif")
    assert moved.download_tile((1.0, 0, -1), out).received > 0
    with rio.open(out) as tile:
        assert tile.transform == from_origin(0.5, 0.5, 1, 1)
        ys, xs = np.mgrid[0:100, 0:100]
        assert np.array_equal(tile.read(1), height(0.5 + xs + 0.5, 0.5 - ys - 0.5).astype(np.float32))


def test_more_getcoverage_parameters(monkeypatch, tmp_path):
    """A layer's own GetCoverage parameters (GeoServer's compression) go with every request."""
    asked = []

    def recording(url, params=None, **kwargs):
        asked.append(list(params))
        return fake_get(url, params, **kwargs)
    monkeypatch.setattr(src.net, "_get", recording)
    layer = src.WcsTiles("Fake DTM", "https://wcs.example/ows", "dtm", "EPSG:32633", "fake/dtm/1", native_res=1.0,
                         tile_px=100, fetch_res=1.0, axes=("E", "N"), params=(("GEOTIFF:COMPRESSION", "DEFLATE"),))
    assert layer.download_tile((1.0, 0, -1), str(tmp_path / "t.tif")).received > 0
    assert asked and asked[0][-1] == ("GEOTIFF:COMPRESSION", "DEFLATE")


UGKK_CRS = ('COMPD_CS["S-JTSK [JTSK03] / Krovak East North + Baltic 1957 height",'
            'LOCAL_CS["S-JTSK [JTSK03] / Krovak East North",UNIT["metre",1,AUTHORITY["EPSG","9001"]],'
            'AXIS["Easting",EAST],AXIS["Northing",NORTH],AUTHORITY["EPSG","8353"]],'
            'VERT_CS["Baltic 1957 height",VERT_DATUM["Baltic 1957",2005,AUTHORITY["EPSG","1202"]],'
            'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Gravity-related height",UP],AUTHORITY["EPSG","8357"]]]')


def _synthetic_zip(tmp_path):
    """A 1 m raster in S-JTSK with centimetre heights and a hole, zipped like ÚGKK's: its CRS is
    named only, as in the national TIFFs (no projection, so the tiles must get EPSG:8353)."""
    import zipfile
    rng = np.random.default_rng(3)
    left, top, width, height = -594413.0, -1132310.0, 5000, 3000   # pixel edges on whole metres
    band = (300 + rng.random((height, width)) * 50).round(2).astype(np.float32)
    band[:, :700] = -9999.0                                       # no data on the west
    tif = tmp_path / "t.tif"
    with rio.open(tif, "w", driver="GTiff", width=width, height=height, count=1, dtype="float32", crs=UGKK_CRS,
                  transform=from_origin(left, top, 1, 1), nodata=-9999.0, tiled=True, blockxsize=128,
                  blockysize=128, compress="lzw") as dst:
        dst.write(band, 1)
    work = tmp_path / "work"
    work.mkdir()
    with zipfile.ZipFile(work / "test.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tif, "t.tif")
    return work, band, left, top


def _cut(tmp_path, monkeypatch, extract=False):
    """The synthetic raster cut by tools/sk_tiles.py into a mirror folder (<mirror>/slovakia/test/1m),
    from the ZIP or from the TIFF extracted beside it."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import sk_tiles
    work, band, left, top = _synthetic_zip(tmp_path)
    monkeypatch.setitem(sk_tiles.PRODUCTS, "test", {"zip": "https://example.org/test.zip", "member": "t.tif",
                                                   "title": "test"})
    mirror = tmp_path / "mirror"
    if extract:
        assert sk_tiles.extract("test", str(work)) == sk_tiles.extracted("test", str(work))
    sk_tiles.cut("test", str(work), str(mirror / "slovakia"))
    assert (mirror / "slovakia" / "README.md").exists()   # the dataset card goes with the tiles
    return mirror, mirror / "slovakia" / "test" / "1m", band, left, top


def _expected(band, grid, left, top):
    c0, r0 = round(grid.left - left), round(top - grid.top)
    expected = band[r0:r0 + grid.height, c0:c0 + grid.width].astype(np.float64)
    expected[expected == -9999.0] = np.nan
    return expected


def test_slovak_tiles_cut_and_downloaded(tmp_path, monkeypatch):
    """tools/sk_tiles.py cuts a zipped raster into 2 km tiles; GridTiles brings them back onto a grid."""
    import grid as gd
    _, root, band, left, top = _cut(tmp_path, monkeypatch)
    with open(root / "index.json", encoding="utf-8") as f:
        index = json.load(f)
    written = {k: v for k, v in index["tiles"].items() if v}
    assert written and None in index["tiles"].values()    # tiles in the hole on the west have no data
    for key, sha in written.items():
        assert hashlib.sha256((root / src.grid_tile_name(*map(int, key.split("_")))).read_bytes()).hexdigest() == sha

    def fake_server(url, params=None, **kwargs):
        if url.startswith("https://down.example"):
            raise RuntimeError("HTTP 503")                   # the first server is down: the next is asked
        path = root / url.split("/test/1m/", 1)[1]
        return FakeResponse(path.read_bytes()) if path.exists() else None
    monkeypatch.setattr(src.net, "_get", fake_server)
    layer = src.GridTiles("Test DSM", ["https://down.example/test/1m", "https://hf.example/test/1m"],
                          "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6)
    grid = gd.make_grid((left + 500, top - 2800, left + 4600, top - 100), 1.0, "EPSG:8353")
    cache_dir = str(tmp_path / "cache")
    layer.download(grid, cache_dir, None, "test")
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    expected = _expected(band, grid, left, top)
    both = np.isfinite(expected)
    assert np.array_equal(np.isfinite(mosaic), both)                   # no data stays no data
    assert np.nanmax(np.abs(mosaic[both] - expected[both])) <= 0.005    # LERC: within 5 mm
    # A tile outside the data is recorded as missing, not fetched again
    outside = (1.0, math.floor(left / 2000) - 5, math.floor(top / 2000))
    assert layer.download_tile(outside, str(tmp_path / "x.tif")).received == 0


def test_slovak_tiles_from_the_local_mirror(tmp_path, monkeypatch):
    """Before the upload GridTiles copies the tiles from the folder made by tools/sk_tiles.py."""
    import grid as gd
    import cache
    mirror, root, band, left, top = _cut(tmp_path, monkeypatch, extract=True)
    monkeypatch.setattr(src.net, "_get", lambda *a, **k: pytest.fail("no network with a mirror"))
    layer = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m")
    monkeypatch.delenv(src.MIRROR_ENV, raising=False)
    assert "set FINDALINE_MIRROR" in layer.unavailable()
    monkeypatch.setenv(src.MIRROR_ENV, str(tmp_path / "elsewhere"))
    assert "does not exist" in layer.unavailable()
    monkeypatch.setenv(src.MIRROR_ENV, str(mirror))
    assert layer.unavailable() is None

    grid = gd.make_grid((left + 500, top - 2800, left + 4600, top - 100), 1.0, "EPSG:8353")
    cache_dir = str(tmp_path / "cache")
    layer.download(grid, cache_dir, None, "test")
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    expected = _expected(band, grid, left, top)
    both = np.isfinite(expected)
    assert np.array_equal(np.isfinite(mosaic), both)
    assert np.nanmax(np.abs(mosaic[both] - expected[both])) <= 0.005
    assert {cache.state(cache_dir, layer.tile_path(cache_dir, t)) for t in layer.tiles(grid)} == {"ok"}
    with open(root / "index.json", encoding="utf-8") as f:
        index = json.load(f)["tiles"]
    # A tile without data (null in the index) is outside the data, recorded as missing
    empty = (1.0, *map(int, next(k for k, v in index.items() if v is None).split("_")))
    assert layer.download_tile(empty, str(tmp_path / "empty.tif")).received == 0
    assert not (tmp_path / "empty.tif").exists()

    # A tile beyond the index's extent is outside the data as a null one (test_slovak_tiles_beyond_the_index); a
    # damaged file is refused
    beyond = (1.0, math.floor(left / 2000), math.floor(top / 2000) + 3)
    assert f"{beyond[1]}_{beyond[2]}" not in index
    assert layer.download_tile(beyond, str(tmp_path / "beyond.tif")).received == 0
    assert not (tmp_path / "beyond.tif").exists()
    key = next(k for k, v in index.items() if v)
    tile = tuple(map(int, key.split("_")))
    with open(root / src.grid_tile_name(*tile), "ab") as f:
        f.write(b"x")
    with pytest.raises(RuntimeError, match="sha256"):
        layer.download_tile((1.0, *tile), str(tmp_path / "damaged.tif"))


def test_slovak_tiles_beyond_the_index(tmp_path, monkeypatch):
    """A grid reaching beyond the extent of a mirror's index.json (the rectangle of its keys: tools/sk_tiles.py lists
    every tile of the raster's extent) gets those tiles as missing, as the tiles the index lists as null, without a
    request to the URLs after the mirror: the layer's download goes on (a country layer's border footprint reaches
    such tiles). A tile not in the index while the index says "partial" (sk_tiles still cutting), or in a hole
    inside the rectangle, is not cut yet: looked for further, an error without another base."""
    import grid as gd
    import cache
    mirror, root, band, left, top = _cut(tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(src.net, "_get", lambda url, *a, **k: asked.append(url))
    monkeypatch.setenv(src.MIRROR_ENV, str(mirror))
    layer = src.GridTiles("Test DSM", ["https://hf.example/test/1m"], "EPSG:8353", "slovakia/test/1m", 2000, 1.0,
                          6e6, mirror="slovakia/test/1m")
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    assert "partial" not in index  # the cut is complete
    keys = [tuple(map(int, k.split("_"))) for k in index["tiles"]]
    i0, j0 = min(i for i, _ in keys), min(j for _, j in keys)
    i1, j1 = max(i for i, _ in keys), max(j for _, j in keys)
    assert len(keys) == (i1 - i0 + 1) * (j1 - j0 + 1)  # every tile of the extent, null where no data
    # 1 km west of the raster (its western tiles null) and 4 km north of it (beyond the index)
    grid = gd.make_grid((left - 1000, top - 2800, left + 4600, top + 4100), 1.0, "EPSG:8353")
    cache_dir = str(tmp_path / "cache")
    tiles = layer.tiles(grid)
    beyond = [t for t in tiles if not (i0 <= t[1] <= i1 and j0 <= t[2] <= j1)]
    null = [t for t in tiles if index["tiles"].get(f"{t[1]}_{t[2]}", "x") is None]
    data = [t for t in tiles if index["tiles"].get(f"{t[1]}_{t[2]}")]
    assert beyond and null and data and len(beyond) + len(null) + len(data) == len(tiles)
    assert layer.estimate(grid, cache_dir, None) == (len(tiles), len(tiles), len(tiles) * 6e6 / 1e6)
    layer.download(grid, cache_dir, None, "test")
    states = {t: cache.state(cache_dir, layer.tile_path(cache_dir, t)) for t in tiles}
    assert {states[t] for t in beyond} == {states[t] for t in null} == {"missing"}
    assert {states[t] for t in data} == {"ok"}
    assert layer.estimate(grid, cache_dir, None) == (len(tiles), 0, 0.0)
    assert not asked  # nothing beyond the mirror asked from the URLs
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    assert np.isfinite(mosaic).any() and not np.isfinite(mosaic[:4000]).any()  # the 4 km north: no data

    # Not cut yet: every tile it does not list while the index says "partial", a hole inside the rectangle
    alone = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m")
    (root / "index.json").write_text(json.dumps({**index, "partial": True}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="not in .* yet"):
        alone.download_tile(beyond[0], str(tmp_path / "later.tif"))
    hole = data[0]
    tiles_left = {k: v for k, v in index["tiles"].items() if k != f"{hole[1]}_{hole[2]}"}
    (root / "index.json").write_text(json.dumps({**index, "tiles": tiles_left}), encoding="utf-8")
    alone = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m")
    with pytest.raises(RuntimeError, match="not in .* yet"):
        alone.download_tile(hole, str(tmp_path / "hole.tif"))
    assert alone.download_tile(beyond[0], str(tmp_path / "beyond.tif")).received == 0
    assert not asked


def test_slovak_tiles_partial_while_cut(tmp_path, monkeypatch):
    """tools/sk_tiles.py's index.json says "partial" while rows of the raster's extent are still to be cut (a cut
    stopped after its first row), not once the cut is complete; average likewise for its tiles."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
    import sk_tiles
    work, band, left, top = _synthetic_zip(tmp_path)
    monkeypatch.setitem(sk_tiles.PRODUCTS, "test", {"zip": "https://example.org/test.zip", "member": "t.tif",
                                                   "title": "test"})
    out = tmp_path / "mirror" / "slovakia"
    sk_tiles.cut("test", str(work), str(out), rows_limit=1)
    index_path = out / "test" / "1m" / "index.json"
    assert json.loads(index_path.read_text(encoding="utf-8"))["partial"] is True
    sk_tiles.cut("test", str(work), str(out))
    assert "partial" not in json.loads(index_path.read_text(encoding="utf-8"))
    sk_tiles.average("test", str(out), factors=(2,))
    assert "partial" not in json.loads((out / "test" / "2m" / "index.json").read_text(encoding="utf-8"))


def test_slovak_tiles_averaged(tmp_path, monkeypatch):
    """tools/sk_tiles.py average writes the 1 m tiles at 2 m and 5 m (the block mean of the valid 1 m
    pixels, Download(average=)'s rule, byte for byte) next to them, losslessly in ZSTD with the floating point
    predictor (sk_tiles.AVERAGED_PROFILE); GridTiles reads them for a grid of exactly that resolution, giving
    the mosaic of the 1 m tiles averaged by GDAL (byte for byte at 2 m), the 1 m tiles for any other grid and
    where the averaged folder is not there."""
    import grid as gd
    import sk_tiles
    from sources.readers.download import Download, _block_means
    from sources.layer import _write_tile
    from sources.readers import download as download_module
    from sources.layers.gridtiles import renamed
    mirror, root, band, left, top = _cut(tmp_path, monkeypatch)
    sk_tiles.average("test", str(mirror / "slovakia"), (2, 5))
    with open(root / "index.json", encoding="utf-8") as f:
        fine = json.load(f)["tiles"]
    for factor in (2, 5):
        folder = root.parent / f"{factor}m"
        with open(folder / "index.json", encoding="utf-8") as f:
            index = json.load(f)
        assert index["resolution"] == factor and index["tiles"].keys() == fine.keys()
        assert index["encoding"] == sk_tiles.averaged_encoding(factor) and "ZSTD" in index["encoding"]
        assert {k for k, v in index["tiles"].items() if v is None} == {k for k, v in fine.items() if v is None}
        for key, sha in index["tiles"].items():
            if sha is None:
                continue
            i, j = map(int, key.split("_"))
            path = folder / src.grid_tile_name(i, j)
            assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
            # Download(average=)'s rewrite of the 1 m tile: the same values, nodata and georeference
            reference = tmp_path / f"ref_{factor}_{key}.tif"
            with monkeypatch.context() as lossless:  # the cache's writer is LERC now: the lossless profile of the mirror
                lossless.setattr(download_module, "_write_tile", functools.partial(_write_tile, max_z_error=None))
                Download("test", lambda t: "", lambda t: "t", average=factor)._rewrite(
                    str(root / src.grid_tile_name(i, j)), str(reference), "test")
            with rio.open(path) as a, rio.open(reference) as b:
                assert a.transform == b.transform and a.crs == b.crs and a.shape == b.shape == (2000 // factor,) * 2
                assert np.array_equal(a.read(1).view(np.uint32), b.read(1).view(np.uint32))  # lossless
                # the mirror's profile: ZSTD, the floating point predictor, 256 px tiles, NaN for no data
                assert a.tags(ns="IMAGE_STRUCTURE") == {"COMPRESSION": "ZSTD", "INTERLEAVE": "BAND", "PREDICTOR": "3"}
                assert a.block_shapes == [(256, 256)] and np.isnan(a.nodata) and a.overviews(1) == []
                assert b.tags(ns="IMAGE_STRUCTURE")["COMPRESSION"] == "DEFLATE"
    # Run again: nothing to do (resumable), the indexes as they were
    before = (root.parent / "2m" / "index.json").read_bytes()
    sk_tiles.average("test", str(mirror / "slovakia"), (2, 5))
    assert (root.parent / "2m" / "index.json").read_bytes() == before

    monkeypatch.setattr(src.net, "_get", lambda *a, **k: pytest.fail("no network with a mirror"))
    monkeypatch.setenv(src.MIRROR_ENV, str(mirror))
    layer = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m",
                          averaged=(2, 5))
    plain = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m")
    cache_dir = str(tmp_path / "cache")
    bounds = (left + 500, top - 2800, left + 4600, top - 100)
    # Their estimate: each resolution's tiles at their own size (averaged_bytes), the native size without one
    sized = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m",
                          averaged=(2, 5), averaged_bytes=(2e6, 4e5))
    for res, size in ((1.0, 6e6), (2.0, 2e6), (5.0, 4e5)):
        tiles, todo, mb = sized.estimate(gd.make_grid(bounds, res, "EPSG:8353"), str(tmp_path / "empty"), None)
        assert tiles == todo > 0 and mb == pytest.approx(todo * size / 1e6)
        assert layer.estimate(gd.make_grid(bounds, res, "EPSG:8353"), str(tmp_path / "empty"), None)[2] ==             pytest.approx(todo * 6e6 / 1e6)
    with pytest.raises(ValueError, match="averaged_bytes"):
        src.GridTiles("x", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, averaged=(2, 5), averaged_bytes=(1e6,))
    for res in (2.0, 5.0):
        grid = gd.make_grid(bounds, res, "EPSG:8353")
        assert layer.resolution(res) == res
        tiles = layer.tiles(grid)
        assert tiles and all(t[0] == res for t in tiles) and [t[1:] for t in tiles] == [t[1:] for t in plain.tiles(grid)]
        assert f"slovakia/test/{res:g}m/" in layer.tile_path(cache_dir, tiles[0]).replace(os.sep, "/")
        layer.download(grid, cache_dir, None, "test")
        coarse = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / f"c{res:g}.npy"), "test")
        plain.download(grid, cache_dir, None, "test")
        today = src.build_mosaic(plain.files(grid, cache_dir), grid, str(tmp_path / f"t{res:g}.npy"), "test")
        assert np.array_equal(np.isnan(coarse), np.isnan(today))
        if res == 2.0:  # measured on Slovakia's tiles: equal at 2 m, one float32 ULP apart in 7 ppm of the pixels at 5 m
            assert np.array_equal(np.asarray(coarse).view(np.uint32), np.asarray(today).view(np.uint32))
        else:
            assert np.allclose(coarse, today, equal_nan=True, atol=1e-3)
        # The rule itself: the mean of the valid 1 m pixels (as the 1 m tiles hold them: LERC's 5 mm) of each block
        fine = src.build_mosaic(plain.files(grid, cache_dir), gd.make_grid(grid.bounds, 1.0, "EPSG:8353"),
                                str(tmp_path / f"f{res:g}.npy"), "test")
        expected = _block_means(np.asarray(fine, dtype=np.float64), round(res)).astype(np.float32)
        assert np.array_equal(np.asarray(coarse).view(np.uint32), expected.view(np.uint32))
    # Any other resolution reads the 1 m tiles, as does a resolution the mirror lacks
    assert layer.resolution(3.0) == 1.0 and layer.tiles(gd.make_grid(bounds, 3.0, "EPSG:8353"))[0][0] == 1.0
    assert layer.resolution(1.0) == 1.0
    # A grid of another CRS (a neighbour's) reads the 1 m tiles also at 2 m and 5 m: the averaged ones would be
    # reprojected bilinearly on top
    from rasterio.warp import transform_bounds
    other = transform_bounds("EPSG:8353", "EPSG:2180", *bounds)
    for res in (2.0, 5.0):
        assert layer.resolution(res, "EPSG:2180") == 1.0 and layer.resolution(res, "EPSG:8353") == res
        foreign = layer.tiles(gd.make_grid(other, res, "EPSG:2180"))
        assert foreign and all(t[0] == 1.0 for t in foreign)
    import shutil
    shutil.rmtree(root.parent / "5m")
    assert layer.resolution(5.0) == 1.0 and layer.resolution(2.0) == 2.0
    # The names of the folders: the 1 m name replaced once, between separators
    assert renamed("slovakia/dmr5/5.0/epsg8353-1m-2km", 1.0, 5.0) == "slovakia/dmr5/5.0/epsg8353-5m-2km"
    assert renamed("https://hf.example/dmr5/1m", 1.0, 2.0) == "https://hf.example/dmr5/2m"
    with pytest.raises(ValueError, match="exactly once"):
        renamed("fake/grid", 1.0, 2.0)
    with pytest.raises(ValueError, match="exactly once"):
        renamed("a/1m/b/1m", 1.0, 2.0)
    with pytest.raises(ValueError, match="integer factors"):
        src.GridTiles("x", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, averaged=(1.5,))


def test_slovak_averaged_tiles_over_http(tmp_path, monkeypatch):
    """Over HTTP the tiles of a resolution come from the base's folder of that name (.../2m)."""
    import grid as gd
    import sk_tiles
    from sources.readers.download import _block_means
    mirror, root, band, left, top = _cut(tmp_path, monkeypatch)
    sk_tiles.average("test", str(mirror / "slovakia"), (2,))
    asked = []

    def fake_server(url, params=None, **kwargs):
        asked.append(url)
        path = mirror / "slovakia" / url.split("https://hf.example/", 1)[1]
        return FakeResponse(path.read_bytes()) if path.exists() else None
    monkeypatch.setattr(src.net, "_get", fake_server)
    monkeypatch.delenv(src.MIRROR_ENV, raising=False)
    layer = src.GridTiles("Test DSM", ["https://hf.example/test/1m"], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6,
                          averaged=(2, 5))
    grid = gd.make_grid((left + 500, top - 2800, left + 4600, top - 100), 2.0, "EPSG:8353")
    cache_dir = str(tmp_path / "cache")
    layer.download(grid, cache_dir, None, "test")
    assert asked and all(url.startswith("https://hf.example/test/2m/") for url in asked)
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    expected = _expected(band, grid, left, top)  # the synthetic 1 m values: the means within LERC's 5 mm
    blocks = _expected(band, gd.make_grid(grid.bounds, 1.0, "EPSG:8353"), left, top)
    expected = _block_means(blocks, 2)
    both = np.isfinite(expected)
    assert np.array_equal(np.isfinite(mosaic), both) and np.nanmax(np.abs(mosaic[both] - expected[both])) <= 0.005
    assert layer.tile_url((5.0, 0, 0)) == "https://hf.example/test/5m"


def test_slovak_averaged_tiles_recompressed(tmp_path, monkeypatch):
    """tools/sk_tiles.py recompress writes averaged tiles made before (deflate, until 2026-11-08) in ZSTD: the same
    bits, the very bytes average writes now, the mirror's index.json and dataset card and a cache's index rows
    made to match the new files (the rows' times kept); a second run skips them all; a tile that would differ, a
    LERC tile and a tile that cannot be replaced are listed and left as they were, with no .part behind."""
    import shutil
    import grid as gd
    import sk_tiles
    from sources.layer import _write_tile

    def tifs(folder):
        return sorted(p for p in folder.rglob("*.tif"))

    def values(path):
        with rio.open(path) as f:
            return f.read(1).view(np.uint32).copy(), f.transform, f.crs

    def deflate(path, band, crs, transform):  # the averaged tiles as written until 2026-11-08
        _write_tile(path, band, crs, transform, max_z_error=None)

    def rows():
        db = sqlite3.connect(os.path.join(cache_dir, "slovakia", "index.sqlite"))
        try:
            return {r[0]: r[1:] for r in db.execute("SELECT path, fetched_at, checked_at, last_used_at, url, status, "
                                                    "processing FROM files")}
        finally:
            db.close()

    mirror, root, band, left, top = _cut(tmp_path, monkeypatch)
    fresh = tmp_path / "fresh" / "slovakia"  # what average writes now
    shutil.copytree(root, fresh / "test" / "1m")
    sk_tiles.average("test", str(fresh), (2, 5))
    with monkeypatch.context() as old:  # the mirror as made on 2026-11-04
        old.setattr(sk_tiles, "_write_averaged", deflate)
        sk_tiles.average("test", str(mirror / "slovakia"), (2, 5))
    for factor in (2, 5):  # and its indexes' text of then
        index = json.loads((root.parent / f"{factor}m" / "index.json").read_text(encoding="utf-8"))
        index["encoding"] = (f"GeoTIFF float32 deflate: the mean of the valid 1 m pixels of each {factor} x {factor} "
                             "block (sources.readers.download._block_means)")
        (root.parent / f"{factor}m" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    (mirror / "slovakia" / "README.md").write_text("the card of before", encoding="utf-8")
    # the cache's copies of the deflate tiles, made by GridTiles as a search makes them
    monkeypatch.setattr(src.net, "_get", lambda *a, **k: pytest.fail("no network with a mirror"))
    monkeypatch.setenv(src.MIRROR_ENV, str(mirror))
    layer = src.GridTiles("Test DSM", [], "EPSG:8353", "slovakia/test/1m", 2000, 1.0, 6e6, mirror="slovakia/test/1m",
                          averaged=(2, 5))
    cache_dir = str(tmp_path / "data" / "cache")
    cache.check_layout(cache_dir)
    bounds = (left + 500, top - 2800, left + 4600, top - 100)
    for res in (2.0, 5.0):
        layer.download(gd.make_grid(bounds, res, "EPSG:8353"), cache_dir, None, "test")
    cached = {f: tmp_path / "data" / "cache" / "slovakia" / "test" / f"{f}m" for f in (2, 5)}
    rows_before = rows()
    assert len(tifs(cached[2])) > 1 and len(tifs(cached[5])) > 1

    for factor in (2, 5):
        folder = root.parent / f"{factor}m"
        old_index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        paths = tifs(folder)
        bits = {p: values(p) for p in paths}
        assert paths and not any(sk_tiles.is_zstd(p) for p in paths)
        result = sk_tiles.recompress(str(folder), threads=2)
        assert [result[k] for k in ("files", "rewritten", "skipped", "failed")] == [len(paths), len(paths), 0, 0]
        index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
        new = json.loads((fresh / "test" / f"{factor}m" / "index.json").read_text(encoding="utf-8"))
        assert index["tiles"] == new["tiles"]  # every tile the very bytes average writes now
        assert index["encoding"] == new["encoding"] == sk_tiles.averaged_encoding(factor) != old_index["encoding"]
        assert {k: v for k, v in index.items() if k not in ("tiles", "encoding")} == \
            {k: v for k, v in old_index.items() if k not in ("tiles", "encoding")}
        for p in paths:
            assert sk_tiles.is_zstd(p) and values(p)[1:] == bits[p][1:]
            assert np.array_equal(values(p)[0], bits[p][0])  # lossless
            assert hashlib.sha256(p.read_bytes()).hexdigest() == index["tiles"][p.stem]
        before = (folder / "index.json").read_bytes()
        again = sk_tiles.recompress(str(folder), threads=2)
        assert [again[k] for k in ("rewritten", "skipped", "corrected")] == [0, len(paths), 0]
        assert (folder / "index.json").read_bytes() == before
    assert (mirror / "slovakia" / "README.md").read_text(encoding="utf-8") == sk_tiles.CARD

    # The cache's copies: the same bytes as the mirror's now, the rows' sha256 those of the new files, nothing else
    for factor in (2, 5):
        paths = tifs(cached[factor])
        result = sk_tiles.recompress(str(cached[factor]), threads=2)
        assert [result[k] for k in ("rewritten", "failed")] == [len(paths), 0]
        index = json.loads((root.parent / f"{factor}m" / "index.json").read_text(encoding="utf-8"))
        for p in paths:
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            assert sha == index["tiles"][p.stem] == cache.info(cache_dir, str(p))["sha256"]
    assert rows() == rows_before
    for res in (2.0, 5.0):  # cached: nothing to copy again (a copy checks the mirror's sha256)
        assert layer.missing(gd.make_grid(bounds, res, "EPSG:8353"), cache_dir, None) == []
    assert not list(tmp_path.rglob("*.part"))

    # A LERC tile, a tile that would differ and one that cannot be replaced: listed and left
    odd = tmp_path / "odd"
    with pytest.raises(ValueError, match="not an averaged folder"):  # the mirror's 1 m folder: refused whole
        sk_tiles.recompress(str(fresh / "test" / "1m"))
    shutil.copytree(fresh / "test" / "1m", odd / "lerc", ignore=shutil.ignore_patterns("index.json"))  # the 1 m tiles
    shutil.copytree(cached[5], odd / "zstd")
    with monkeypatch.context() as old:
        old.setattr(sk_tiles, "_write_averaged", deflate)
        sk_tiles.average("test", str(fresh), (4,))
    shutil.copytree(fresh / "test" / "4m", odd / "deflate")
    shas = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tifs(odd)}
    result = sk_tiles.recompress(str(odd / "lerc"), threads=2)
    assert result["failed"] == len(tifs(odd / "lerc")) and all("LERC" in e for e in result["failures"].values())
    with monkeypatch.context() as broken:
        broken.setattr(sk_tiles, "_same_tile", lambda a, b, band: False)
        result = sk_tiles.recompress(str(odd / "deflate"), threads=2)
        assert result["failed"] == len(tifs(odd / "deflate")) and all("differs" in e for e in result["failures"].values())
        assert sk_tiles.recompress(str(odd / "zstd"), threads=2)["skipped"] == len(tifs(odd / "zstd"))
    with monkeypatch.context() as held:
        held.setattr(sk_tiles, "REPLACE_SECONDS", 0.1)
        held.setattr(sk_tiles.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "open")))
        assert sk_tiles.recompress(str(odd / "deflate"), threads=2)["failed"] == len(tifs(odd / "deflate"))
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tifs(odd)} == shas
    assert not list(tmp_path.rglob("*.part"))



def test_slovakia_chosen_only_with_its_tiles(tmp_path, monkeypatch):
    """--source auto picks Slovakia only when a copy of the tiles is set up, else the Europe-wide model."""
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "sk")
    monkeypatch.delenv(src.MIRROR_ENV, raising=False)
    source, reason = src.choose_source("auto", 49.17, 18.58, str(tmp_path))
    assert source.id == "europe" and "FINDALINE_MIRROR" in reason
    with pytest.raises(ValueError, match="FINDALINE_MIRROR"):
        src.choose_source("slovakia", 49.17, 18.58, str(tmp_path))
    for product in ("dmr5", "dmp1"):
        (tmp_path / "mirror" / "slovakia" / product / "1m").mkdir(parents=True)
    monkeypatch.setenv(src.MIRROR_ENV, str(tmp_path / "mirror"))
    source, reason = src.choose_source("auto", 49.17, 18.58, str(tmp_path))
    assert source.id == "slovakia" and source.default_resolution == 1.0 and source.crs == "EPSG:8353"

def _stac_tile(east, north, res, year, tile_m=100):
    """A COG of one STAC tile like swisstopo's: float32, -9999 as nodata, heights telling the year apart."""
    size = round(tile_m / res)
    band = np.full((size, size), 1000 + year % 100, np.float32)
    band[0, 0] = -9999.0
    with MemoryFile() as memfile:
        with memfile.open(driver="GTiff", width=size, height=size, count=1, dtype="float32", crs="EPSG:2056",
                          nodata=-9999.0, transform=from_origin(east * tile_m, (north + 1) * tile_m, res, res)) as dst:
            dst.write(band, 1)
        return memfile.read()


class FakeStac:
    """A STAC API with items <product>_<year>_<E>-<N> holding GeoTIFFs at 0.5 and 2 m (and an XYZ zip),
    on the local HTTP server: the items endpoint at /stac/collections/test/items, the files at /files/."""

    def __init__(self, server, items):
        self.server, self.items, self.files, self.asked = server, items, {}, []
        for year, east, north in items:
            self._add(year, east, north)
        server.route("/stac/collections/test/items", self.page)
        server.route("/files/", self.download)

    def url(self, year, east, north, res):
        return self.server.url(f"/files/t_{year}_{east}-{north}_{res:g}.tif")

    def _add(self, year, east, north):
        for res in (0.5, 2.0):
            self.files[self.url(year, east, north, res)] = _stac_tile(east, north, res, year)

    def item(self, year, east, north):
        assets = {}
        for res in (0.5, 2.0):
            url = self.url(year, east, north, res)
            sha = hashlib.sha256(self.files[url]).hexdigest()
            assets[url] = {"href": url, "gsd": res, "file:checksum": "1220" + sha,
                           "type": "image/tiff; application=geotiff; profile=cloud-optimized"}
            assets[url[:-4] + ".xyz.zip"] = {"href": url[:-4] + ".xyz.zip", "gsd": res,
                                             "type": "application/x.ascii-xyz+zip"}
        return {"id": f"test_{year}_{east}-{north}", "assets": assets}

    def page(self, request):
        """The items endpoint in pages of two (bbox ignored: every item is near)."""
        start = int(dict(request.query).get("page", 0))
        self.asked.append(start)
        page = [self.item(*i) for i in self.items[start:start + 2]]
        links = [{"rel": "next", "href": self.server.url(f"/stac/collections/test/items?page={start + 2}")}] \
            if start + 2 < len(self.items) else []
        return Answer(body=json.dumps({"features": page, "links": links}).encode(),
                      headers={"Content-Type": "application/geo+json"})

    def download(self, request):
        data = self.files.get(self.server.url(request.path))
        return Answer(body=data, headers={"Content-Type": "image/tiff"}) if data is not None else None


def test_stac_tiles(tmp_path, monkeypatch, http_server):
    """StacTiles: newest survey per tile, the resolution for the grid, checksums, updates
    replacing older surveys, the cached tiles when the index cannot be reached."""
    import grid as gd
    import osm
    stac = FakeStac(http_server, [(2019, 26000, 12000), (2025, 26000, 12000), (2019, 26001, 12000)])
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    make = lambda api: src.StacTiles("Test", api, "test", "ch/test", "EPSG:2056",  # noqa: E731
                                     sizes={0.5: 1e5, 2.0: 1e4}, tile_m=100)
    layer, cache_dir = make(http_server.url("/stac")), str(tmp_path / "cache")
    coarse = gd.make_grid((2600010, 1200010, 2600190, 1200090), 2.0, "EPSG:2056")
    fine = gd.make_grid((2600010, 1200010, 2600190, 1200090), 1.0, "EPSG:2056")

    assert layer.estimate(coarse, cache_dir, None) == (2, 2, 0.02)
    assert stac.asked == [0, 2]                                    # both pages of the index
    layer.download(coarse, cache_dir, None, "test")
    folder = tmp_path / "cache" / "ch" / "test"
    assert sorted(os.listdir(folder / "2m")) == ["2019_26001-12000.tif", "2025_26000-12000.tif"]
    mosaic = src.build_mosaic(layer.files(coarse, cache_dir), coarse, str(tmp_path / "m.npy"), "test")
    assert np.nanmax(mosaic[:, :45]) == 1025 and np.nanmin(mosaic[:, 45:]) == 1019  # newest year per tile
    assert np.isnan(mosaic).sum() == 0                             # the corner nodata lies outside the grid
    layer.download(fine, cache_dir, None, "test")                  # a 1 m grid takes the 0.5 m files
    assert sorted(os.listdir(folder / "0.5m")) == ["2019_26001-12000.tif", "2025_26000-12000.tif"]
    assert layer.used(coarse, cache_dir)["survey_years"] == [2019, 2025]

    # A newer survey: the update downloads it for both resolutions and deletes the older files
    stac.items.append((2026, 26001, 12000))
    stac._add(2026, 26001, 12000)
    west, south, east, north = transform_bounds("EPSG:2056", "EPSG:4326", *coarse.bounds)
    (lat, lon), = osm.tiles(west, south, east, north)
    assert layer.update_index_tile(cache_dir, lat, lon)[0::2] == (2, 2)
    assert sorted(os.listdir(folder / "2m")) == ["2025_26000-12000.tif", "2026_26001-12000.tif"]

    # A file that does not match its checksum is not kept
    broken = stac.url(2025, 26000, 12000, 2.0)
    stac.files[broken] = b"broken"
    with pytest.raises(RuntimeError, match="checksum"):
        sheet = layer.index.versions.sheet({"year": 2025, "godlo": "26000-12000", "res": 2.0, "crs": "EPSG:2056",
                                            "url": broken, "sha256": "0" * 64})
        layer.download_tile(sheet, str(tmp_path / "x.tif"))
    assert not os.path.exists(tmp_path / "x.tif")
    assert not http_server.stray()
    assert {r.user_agent for r in http_server.log} == {cache.http_headers()["User-Agent"]}

    # Offline (nothing listens there), with the index due for a check: the cached files of the
    # grid's resolution
    offline = make("http://127.0.0.1:9")
    assert offline.missing(coarse, cache_dir, "all") == []
    assert sorted(os.path.basename(p) for p in offline.files(coarse, cache_dir)) == \
        ["2025_26000-12000.tif", "2026_26001-12000.tif"]
    assert os.path.dirname(offline.files(fine, cache_dir)[0]).endswith("0.5m")


def test_orthophoto_of_tiles_only(monkeypatch):
    """A service without a WMS (SWISSIMAGE): its own tiles, enlarged above its last zoom; the
    requests carry the common User-Agent (cache.http_headers)."""
    import cache
    import orthophoto
    from PIL import Image
    service = src.OrthoService("Fake", None, "", "fake/ortho/live", "test",
                               base_url="https://base/{z}/{x}/{y}.jpg", base_max_zoom=20)
    asked, sent = [], []

    def get(url, params, timeout, headers=None):
        asked.append(url)
        sent.append(headers)
        out = io.BytesIO()
        Image.fromarray(np.full((256, 256, 3), 120, np.uint8)).save(out, "JPEG")
        response = FakeResponse(out.getvalue())
        response.status_code, response.headers = 200, {"content-type": "image/jpeg"}
        return response
    monkeypatch.setattr(orthophoto, "_session", lambda: SimpleNamespace(get=get))  # the thread's session
    monkeypatch.setenv("FINDALINE_CONTACT", "admin@example.org")
    orthophoto.tile_content(service, 20, 10, 11)
    orthophoto.tile_content(service, 21, 21, 22)
    assert asked == ["https://base/20/10/11.jpg", "https://base/20/10/11.jpg"]
    assert sent == [cache.http_headers()] * 2 and "contact: admin@example.org" in sent[0]["User-Agent"]


def _image(fmt, color, covered):
    """A 256 px tile: color where covered (columns), white (JPEG) or transparent (PNG) elsewhere."""
    from PIL import Image
    tile = np.zeros((256, 256, 4), np.uint8)
    tile[:, :] = (255, 255, 255, 0 if fmt == "PNG" else 255)
    tile[:, covered] = (*color, 255)
    out = io.BytesIO()
    Image.fromarray(tile if fmt == "PNG" else tile[:, :, :3]).save(out, fmt)
    return out.getvalue()


def test_orthophoto_falls_back_to_the_base_tiles(tmp_path, monkeypatch):
    """Where the WMS has no imagery (white), the cached tile comes from the base tiles."""
    import orthophoto
    from PIL import Image
    service = src.OrthoService("Fake", "https://high/wms", "top", "fake/ortho/live", "test",
                               base_url="https://base/{z}/{x}/{y}.jpg", base_max_zoom=16)
    tiles = {"full": (16, 1, 1), "none": (16, 2, 1), "edge": (16, 3, 1), "deep": (18, 4 * 5 + 1, 4 * 1 + 2)}
    covered = {"full": slice(0, 256), "none": slice(0, 0), "edge": slice(0, 128), "deep": slice(0, 0)}
    by_bbox = {orthophoto._wms_bbox(*t): name for name, t in tiles.items()}
    asked = []

    def get(url, params, timeout, headers=None):
        if params is None:  # a base tile: left half dark, right half light green
            z, x, y = (int(v) for v in url[len("https://base/"):-len(".jpg")].split("/"))
            asked.append(("base", z, x, y))
            tile = np.zeros((256, 256, 3), np.uint8)
            tile[:, :128], tile[:, 128:] = (20, 90, 20), (60, 220, 60)
            out = io.BytesIO()
            Image.fromarray(tile).save(out, "JPEG")
            content, kind = out.getvalue(), "jpeg"
        else:
            name, kind = by_bbox[params["BBOX"]], "png" if params["FORMAT"] == "image/png" else "jpeg"
            asked.append((name, kind))
            content = _image(kind.upper(), (200, 40, 40), covered[name])
        response = FakeResponse(content)
        response.status_code, response.headers = 200, {"content-type": f"image/{kind}"}
        return response
    monkeypatch.setattr(orthophoto, "_session", lambda: SimpleNamespace(get=get))  # the thread's session

    def colour(name):
        path = str(tmp_path / f"{name}.jpg")
        orthophoto._download_tile(service, *tiles[name], path)
        return np.asarray(Image.open(path).convert("RGB")).astype(int)

    full, none, edge, deep = colour("full"), colour("none"), colour("edge"), colour("deep")
    assert abs(full - (200, 40, 40)).max() < 10                 # the WMS has imagery: its tile
    assert ("base", 16, 1, 1) not in asked
    assert abs(none[:, :120] - (20, 90, 20)).max() < 10         # none: the base's tile, never white
    assert abs(none[:, 136:] - (60, 220, 60)).max() < 10
    assert abs(edge[:, :120] - (200, 40, 40)).max() < 10        # the edge of its coverage:
    assert abs(edge[:, 136:] - (60, 220, 60)).max() < 10        # the WMS over the base
    assert ("edge", "png") in asked
    # deeper than the base goes: a quarter of its tile at zoom 16 (x 21 = 4 * 5 + 1: the
    # second quarter from the left, all of it in the dark half), enlarged
    assert ("base", 16, 5, 1) in asked and abs(deep[:, :200] - (20, 90, 20)).max() < 10
    # without a base the tile is kept as the WMS sent it
    plain = src.OrthoService("Fake", "https://high/wms", "top", "fake/ortho/live", "test")
    assert orthophoto.tile_content(plain, *tiles["none"]) == _image("JPEG", (200, 40, 40), slice(0, 0))


# The USA (USGS 3DEP): blocks of big remote files, here local files at a coarse resolution

def _usgs_file(path, crs, left, top, res, band, nodata=-999999.0):
    """A tiled GeoTIFF like a 3DEP file (nodata -999999); NaN in band becomes nodata."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rio.open(path, "w", driver="GTiff", width=band.shape[1], height=band.shape[0], count=1, dtype="float32",
                  crs=crs, nodata=nodata, transform=from_origin(left, top, res, res), tiled=True,
                  blockxsize=16, blockysize=16) as dst:
        dst.write(np.where(np.isnan(band), nodata, band).astype(np.float32), 1)


class FakeTnm:
    """The TNM Access API: the products of a dataset, in pages of the `max` asked (the box is ignored:
    every product is near)."""

    def __init__(self):
        self.products, self.asked, self.offline = [], [], False

    def add(self, path, crs, extent, published="2024-01-01"):
        """A product whose file is at path; extent (in crs) gives its box."""
        west, south, east, north = transform_bounds(crs, "EPSG:4326", *extent)
        self.products.append({"downloadURL": path, "publicationDate": published,
                              "boundingBox": {"minX": west, "minY": south, "maxX": east, "maxY": north}})

    def get(self, url, params=None, **kwargs):
        if self.offline:
            raise requests.ConnectionError("offline")
        offset, size = params["offset"], int(params["max"])
        self.asked.append((params["datasets"], offset))
        response = FakeResponse()
        response.json = lambda: {"total": len(self.products), "items": self.products[offset:offset + size]}
        return response


RES = 50.0  # metres: a 10 km tile of the 1 m DEM is 200 + 12 pixels here


def _tile_1m(tnm, folder, project, value, zone=13, x=47, y=443, columns=slice(None), name=None, crs=None,
             published="2024-01-01"):
    """A 10 km tile of the 1 m DEM (6 pixels of overlap around) with data in the given columns."""
    band = np.full((212, 212), np.nan, np.float32)
    band[:, columns] = value
    name = name or f"USGS_1M_{zone}_x{x}y{y}_{project}.tif"
    path = (folder / "Projects" / project / "TIFF" / name).as_posix()
    _usgs_file(path, crs or f"EPSG:{26900 + zone}", x * 10000 - 6 * RES, y * 10000 + 6 * RES, RES, band)
    tnm.add(path, f"EPSG:{26900 + zone}", (x * 10000, (y - 1) * 10000, (x + 1) * 10000, y * 10000), published)
    return path


def test_usgs_1m_blocks(tmp_path, monkeypatch, capsys):
    """The 1 m DEM: blocks composed newest project first (a newer project covering part of a
    tile, older ones filling the rest and read only while needed), files listed but missing or
    in another CRS skipped, old names without a zone, a new project read in by an update with
    the older blocks deleted, the cached blocks when the index cannot be reached."""
    import cache
    import grid as gd
    import osm
    tnm, files = FakeTnm(), tmp_path / "files"
    monkeypatch.setattr(requests, "get", tnm.get)
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    monkeypatch.setattr(src.indexes.listings, "TNM_PAGE", 2)                     # pages of two products
    _tile_1m(tnm, files, "CO_West_2020_B20", 1020, columns=slice(0, 106))     # the western half (E < 475 000)
    _tile_1m(tnm, files, "CO_Full_2013", 1013)
    _tile_1m(tnm, files, "CO_Older_2010", 1010, name="USGS_one_meter_x47y443_CO_Older_2010.tif")  # no zone
    tnm.add((files / "Projects" / "CO_Gone_2024" / "TIFF" / "USGS_1M_13_x47y443_CO_Gone_2024.tif").as_posix(),
            "EPSG:26913", (470000, 4420000, 480000, 4430000))                 # listed, but not there
    _tile_1m(tnm, files, "CO_Wrong_2023", 1023, crs="EPSG:26912")              # not in its zone's CRS
    make = lambda: src.Usgs1mBlocks("Test 1 m", "Test DEM", "test1m", "usa/test1m", native_res=RES,  # noqa: E731
                                    block_m=1000, bytes_per_tile=1e4)
    layer, cache_dir = make(), str(tmp_path / "cache")
    grid = gd.make_grid((474100, 4424100, 475900, 4425900), RES, "EPSG:26913")

    assert layer.estimate(grid, cache_dir, None) == (4, 4, 0.04)                # 2 x 2 blocks of 1 km
    assert tnm.asked == [("Test DEM", 0), ("Test DEM", 2), ("Test DEM", 4)]   # three pages of the index
    block = layer.tiles(grid)[0]
    assert (block.crs, block.year) == ("EPSG:26913", 2024)
    assert [n for n, _, _ in block.files] == ["USGS_1M_13_x47y443_CO_Gone_2024", "USGS_1M_13_x47y443_CO_Wrong_2023",
                                              "USGS_1M_13_x47y443_CO_West_2020_B20",
                                              "USGS_1M_13_x47y443_CO_Full_2013", "USGS_one_meter_x47y443_CO_Older_2010"]
    layer.download(grid, cache_dir, None, "test")
    assert "CO_Wrong_2023 is in EPSG:26912, not EPSG:26913; not used" in capsys.readouterr().out
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    assert np.isnan(mosaic).sum() == 0
    assert (mosaic[:, :18] == 1020).all() and (mosaic[:, 18:] == 1013).all()  # the 2020 half, then 2013
    used = layer.used(grid, cache_dir)
    assert used["source_files"] == ["USGS_1M_13_x47y443_CO_Full_2013", "USGS_1M_13_x47y443_CO_West_2020_B20"]
    assert used["survey_years"] == [2013, 2020]                                # 2010 was never needed
    folder = tmp_path / "cache" / "usa" / "test1m" / "epsg26913" / "47_442"
    names = sorted(os.listdir(folder))
    assert len(names) == 4 and all(re.fullmatch(r"2024_47[45]_442[45]_[0-9a-f]{8}\.tif", n) for n in names)

    # A new project over the tile: an update reads the blocks again and deletes the old ones
    _tile_1m(tnm, files, "CO_New_2025", 1025, published="2026-01-01")
    west, south, east, north = transform_bounds("EPSG:26913", "EPSG:4326", *grid.bounds)
    results = [layer.update_index_tile(cache_dir, lat, lon) for lat, lon in osm.tiles(west, south, east, north)]
    assert sum(r[0] for r in results) == 4 and sum(r[2] for r in results) == 4
    assert len(os.listdir(folder)) == 4 and all(n.startswith("2025_") for n in os.listdir(folder))
    mosaic = src.build_mosaic(make().files(grid, cache_dir), grid, str(tmp_path / "m2.npy"), "test")
    assert (mosaic == 1025).all()

    # Offline and without the index answers: the cached blocks
    tnm.offline = True
    cache.forget(cache_dir, [str(p) for p in (tmp_path / "cache" / "usa" / "sheet-index").rglob("*.json")])
    offline = make()
    assert offline.estimate(grid, cache_dir, None) == (4, 0, 0.0)
    mosaic = src.build_mosaic(offline.files(grid, cache_dir), grid, str(tmp_path / "m3.npy"), "test")
    assert (mosaic == 1025).all()
    assert offline.has_data_near(37.0, -105.0, cache_dir) is None


def test_usgs_1m_zone_of_old_names():
    """A tile named without its zone gets the zone in which its extent lands on its box."""
    extent = [470000, 4420000, 480000, 4430000]
    west, south, east, north = transform_bounds("EPSG:26913", "EPSG:4326", *extent)
    assert src._utm_zone_of({"minX": west, "minY": south, "maxX": east, "maxY": north}, extent) == 13
    # near the edge of a zone the tile of the next zone is told apart by its box
    extent = [760000, 4420000, 770000, 4430000]
    west, south, east, north = transform_bounds("EPSG:26912", "EPSG:4326", *extent)
    assert int(((west + east) / 2 + 180) // 6) + 1 == 13 and \
        src._utm_zone_of({"minX": west, "minY": south, "maxX": east, "maxY": north}, extent) == 12
    assert src._survey_year("https://x/1m/Projects/UT_WestEast_B22/TIFF/a.tif", "2024-10-30") == 2022
    assert src._survey_year("https://x/1m/Projects/CA_YosemiteNP_2019_D19/TIFF/a.tif", "2021") == 2019
    assert src._survey_year("https://x/1m/Projects/Some_Project/TIFF/a.tif", "2021-06-30") == 2021


ALBERS_GRS80 = "+proj=aea +lat_0=50 +lon_0=-154 +lat_1=55 +lat_2=65 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs"


def test_ifsar_blocks(tmp_path, monkeypatch):
    """Alaska's IfSAR: cells of varying extent in Alaska Albers named by their ellipsoid only
    (as USGS's files are), composed into blocks on a fixed grid of EPSG:3338."""
    import grid as gd
    tnm, files = FakeTnm(), tmp_path / "files"
    monkeypatch.setattr(requests, "get", tnm.get)
    for name, left, value in (("a", 1100000, 300), ("b", 1107500, 400)):  # meet inside a 5 km block
        path = (files / "Projects" / "AK_IFSAR_2012" / f"Cell_{name}_2012" / "TIFF" / f"USGS_AK5M_{name}.tif")
        _usgs_file(path.as_posix(), rio.crs.CRS.from_proj4(ALBERS_GRS80), left, 1200000, RES,
                   np.full((100, 150), value, np.float32))
        path = path.as_posix()
        tnm.add(path, "EPSG:3338", (left, 1195000, left + 7500, 1200000))
    layer = src.IfsarBlocks("Test IfSAR", "Test IfSAR DEM", "testifsar", "usa/testifsar", native_res=RES,
                            block_m=5000, bytes_per_tile=1e4)
    cache_dir = str(tmp_path / "cache")
    grid = gd.make_grid((1101000, 1196000, 1114000, 1199000), RES, "EPSG:3338")
    assert layer.estimate(grid, cache_dir, None)[:2] == (3, 3)
    assert [(b.i, b.j) for b in layer.tiles(grid)] == [(220, 239), (221, 239), (222, 239)]
    layer.download(grid, cache_dir, None, "test")
    mosaic = src.build_mosaic(layer.files(grid, cache_dir), grid, str(tmp_path / "m.npy"), "test")
    assert np.isnan(mosaic).sum() == 0
    columns = (1107500 - grid.left) / RES
    assert (mosaic[:, :int(columns)] == 300).all() and (mosaic[:, int(columns):] == 400).all()
    assert src._same_crs(rio.crs.CRS.from_proj4(ALBERS_GRS80), "EPSG:3338")
    assert not src._same_crs("EPSG:26912", "EPSG:26913")


def test_degree_blocks(tmp_path):
    """The 1/3″ DEM: blocks of 0.1° read from 1° files at fixed URLs (6 pixels of overlap
    around), exactly on their pixels; a tile the service does not have is missing."""
    import cache
    import grid as gd
    px = 100  # per degree (3DEP: 10 800)
    band = np.add.outer(np.arange(112) * 10.0, np.arange(112)).astype(np.float32)  # telling every pixel apart
    _usgs_file(str(tmp_path / "files" / "n38w120.tif"), "EPSG:4269", -120 - 6 / px, 38 + 6 / px, 1 / px, band)
    layer = src.DegreeBlocks("Test 1/3", "usa/test13/live", lambda name: str(tmp_path / "files" / f"{name}.tif"),
                             "EPSG:4269", px_per_degree=px, native_res=1000)
    cache_dir = str(tmp_path / "cache")
    x, y = rio.warp.transform("EPSG:4326", "EPSG:26911", [-119.55], [37.95])
    grid = gd.make_grid((x[0] - 2000, y[0] - 2000, x[0] + 2000, y[0] + 9000), 100, "EPSG:26911")
    tiles = layer.tiles(grid)
    assert (-1196, 379) in tiles and (-1196, 380) in tiles                     # 38.0° N is in the next file
    layer.download(grid, cache_dir, None, "test")
    path = layer.tile_path(cache_dir, (-1196, 379))
    with rio.open(path) as block:                                              # 37.9-38.0° N, 119.6-119.5° W
        assert block.crs.to_epsg() == 4269 and block.shape == (10, 10)
        assert (block.read(1) == band[6:16, 46:56]).all()
    assert cache.state(cache_dir, layer.tile_path(cache_dir, (-1196, 380))) == "missing"   # no n39w120
    relative = cache.relative(cache_dir, path)
    assert layer.tile_of(relative) == (-1196, 379) and layer.tile_of(relative.replace("n38", "n39")) is None
    assert layer.bounds_wgs84((-1196, 379)) == pytest.approx((-119.6, 37.9, -119.5, 38.0))
    assert layer.ttl_days == cache.TTL_DAYS["live"]


def test_usa_chosen_by_country_and_data(tmp_path, monkeypatch):
    """--source auto: the USA (also Puerto Rico) takes the 1 m DEM where it has 1 m data near the
    centre, else the 1/3″ DEM (the Oregon cove of docs/tasks-usa.md); Alaska too, else its IfSAR;
    the working CRS is NAD83 / UTM."""
    import grid as gd
    codes = {}
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: codes[(lat, lon)])
    codes.update({(37.73, -119.64): "us", (18.2, -66.5): "pr", (58.3, -134.4): "us", (61.2, -149.9): "us",
                  (44.77, -124.07): "us"})
    near = {(58.3, -134.4): False, (61.2, -149.9): True, (37.73, -119.64): True, (18.2, -66.5): True,
            (44.77, -124.07): False}
    monkeypatch.setattr(src.USGS_1M, "has_data_near", lambda lat, lon, cache_dir: near[(lat, lon)])
    # usa's terrain is a stack since wave B-2: OPR is asked where the 1 m DEM says no (no OPR at these points here;
    # an OPR-only place: tests/test_stack.py); alaska's terrain is the same stack since wave B-3
    monkeypatch.setattr(src.catalogue.usa.USGS_OPR, "has_data_near", lambda lat, lon, cache_dir: False)
    assert src.choose_source("auto", 37.73, -119.64, str(tmp_path))[0].id == "usa"
    assert src.choose_source("auto", 18.2, -66.5, str(tmp_path))[0].id == "usa"
    source, reason = src.choose_source("auto", 58.3, -134.4, str(tmp_path))
    assert source.id == "alaska_ifsar" and "no terrain data near it" in reason and source.default_resolution == 5
    assert src.choose_source("auto", 61.2, -149.9, str(tmp_path))[0].id == "alaska"
    source, reason = src.choose_source("auto", 44.77, -124.07, str(tmp_path))
    assert source.id == "usgs10m" and "usa has no terrain data near it" in reason and source.default_resolution == 10
    near[(44.77, -124.07)] = None  # the index not known (offline): the 1 m DEM as before
    assert src.choose_source("auto", 44.77, -124.07, str(tmp_path))[0].id == "usa"
    assert src.SOURCES["alaska"].fallbacks == ["alaska_ifsar", "usgs10m"]
    assert src.SOURCES["usa"].working_crs(37.73, -119.64) == "EPSG:26911"
    assert src.SOURCES["europe"].working_crs(37.73, -119.64) == "EPSG:32611"
    assert gd.nad83_utm_crs(58.3, -134.4) == "EPSG:26908" and gd.nad83_utm_crs(13.4, 144.8) == "EPSG:32655"


def test_gaps_filled_in_turn(tmp_path):
    """A chain of fallbacks: the second fills only what the first left, the mask holds both."""
    import grid as gd
    grid = gd.make_grid((500000, 300000, 500100, 300100), 10, "EPSG:2180")
    elevation = np.full((grid.height, grid.width), 100.0, np.float32)
    elevation[:, :4] = np.nan                                                  # a gap of 4 columns
    path = str(tmp_path / "nmt.npy")
    np.save(path, elevation)
    sources = []
    for name, value, columns in (("first", 110.0, slice(0, 2)), ("second", 120.0, slice(None))):
        band = np.full((grid.height, grid.width), np.nan, np.float32)
        band[:, columns] = value
        band[:, 4:] = 100.0                                                    # where both meet the data
        file = str(tmp_path / f"{name}.tif")
        _usgs_file(file, "EPSG:2180", grid.left, grid.top, 10, band)
        sources.append(src.Source(id=name, name=name, description=name, nmt=src.FileLayer(name, file)))
    out, counts = src.fill_gaps_chain(path, None, grid, sources, str(tmp_path / "cache"), str(tmp_path / "filled.npy"))
    filled = np.load(out)
    assert [(s.id, n) for s, n in counts] == [("first", 2 * grid.height), ("second", 2 * grid.height)]
    assert filled[:, :4].all() and not filled[:, 4:].any()
    result = np.load(path)
    assert (result[:, :2] == 110).all() and (result[:, 2:4] == 120).all()


class _Tiles(src.Layer):
    """A layer of numbered tiles whose download is a function of the test."""

    def __init__(self, name, tiles, fetch, host="tiles.example"):
        self.description, self.folder, self._tiles, self.fetch, self.host = name, f"fake/{name}", tiles, fetch, host

    def tiles(self, grid):
        return self._tiles

    def tile_path(self, cache_dir, tile):
        return os.path.join(cache_dir, self.folder, f"{tile}.tif")

    def tile_url(self, tile):
        return f"https://{self.host}/{tile}"

    def download_tile(self, tile, path):
        self.fetch(tile)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x")
        return src.Fetched(1, self.tile_url(tile))


def test_layers_downloaded_in_one_pool(tmp_path, monkeypatch, capsys):
    """A slow tile of the terrain does not hold the surface: both layers share one pool."""
    import threading
    monkeypatch.setattr(src.layer, "DOWNLOAD_THREADS", 3)
    surface_done = threading.Semaphore(0)

    def slow(tile):  # waits for every tile of the other layer (it would time out one layer after another)
        for _ in range(3):
            assert surface_done.acquire(timeout=20), "the surface waited for the terrain"
    terrain = _Tiles("terrain", [0, 1], lambda t: slow(t) if t == 0 else None)
    surface = _Tiles("surface", [0, 1, 2], lambda t: surface_done.release())
    cache_dir = str(tmp_path / "cache")
    os.makedirs(os.path.dirname(terrain.tile_path(cache_dir, 1)))
    open(terrain.tile_path(cache_dir, 1), "wb").close()           # cached (adopted by the index)
    src.download_layers([(terrain, "terrain"), (surface, "surface")], None, cache_dir)
    import cache
    out = capsys.readouterr().out
    assert "terrain: 2 tiles (1 cached, 1 to download)" in out and "surface: 3 tiles (0 cached, 3 to download)" in out
    assert all(not cache.due(cache_dir, layer.tile_path(cache_dir, t)) for layer in (terrain, surface)
               for t in layer.tiles(None))


_CHILD = r'''
import os, sys, threading, time, uuid
sys.path.insert(0, sys.argv[1])
import sources as src
cache_dir, log, mode = sys.argv[2], sys.argv[3], sys.argv[4]
open(os.path.join(log, f"ready-{os.getpid()}"), "w").close()
while len([n for n in os.listdir(log) if n.startswith("ready-")]) < 2:
    time.sleep(0.02)

def note(folder, text):
    """A line of the log as a file of its own: appends of two processes to one file may be lost (Windows)."""
    with open(os.path.join(log, folder, uuid.uuid4().hex), "w") as f:
        f.write(text)

def busy():
    """While here: a file of its own in log/busy, the count of all of them noted."""
    mine = os.path.join(log, "busy", f"{os.getpid()}-{threading.get_ident()}")
    open(mine, "w").close()
    note("counts", str(len(os.listdir(os.path.join(log, "busy")))))
    time.sleep(0.15)
    os.remove(mine)

class Tiles(src.Layer):
    description, folder = "Shared", "fake/shared"
    def tiles(self, grid): return list(range(6))
    def tile_path(self, cache_dir, tile): return os.path.join(cache_dir, self.folder, f"{tile}.tif")
    def tile_url(self, tile): return f"https://shared.example/{tile}"
    def download_tile(self, tile, path):
        note("fetched", str(tile))
        time.sleep(0.3)
        with open(path + ".part", "wb") as f:
            f.write(b"x")
        os.replace(path + ".part", path)
        return src.Fetched(1, self.tile_url(tile))

if mode == "hosts":
    src.HOST_SLOTS_OF["slots.example"] = 2
    def worker():
        for _ in range(3):
            with src.host_slot(cache_dir, "https://slots.example/x"):
                busy()
    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads: t.start()
    for t in threads: t.join()
else:
    os.makedirs(os.path.join(cache_dir, "fake", "shared"), exist_ok=True)
    Tiles().download(None, cache_dir, None, "shared")
'''


def _two_processes(tmp_path, mode):
    import subprocess
    script, log = tmp_path / "child.py", tmp_path / "log"
    script.write_text(_CHILD, encoding="utf-8")
    for folder in ("busy", "counts", "fetched"):
        (log / folder).mkdir(parents=True, exist_ok=True)
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    children = [subprocess.Popen([sys.executable, str(script), repo, str(tmp_path / "cache"), str(log), mode])
                for _ in range(2)]
    assert [c.wait(timeout=120) for c in children] == [0, 0]
    return log


def test_host_slots_across_threads_and_processes(tmp_path):
    """At most HOST_SLOTS_OF[host] downloads from one host at once, over the threads of two processes."""
    log = _two_processes(tmp_path, "hosts")
    counts = [int(f.read_text()) for f in (log / "counts").iterdir()]
    assert len(counts) == 18 and max(counts) == 2          # two at once: the limit, and used
    assert len(os.listdir(tmp_path / "cache" / "locks" / "hosts")) <= 2


def test_tile_downloaded_once_by_two_processes(tmp_path):
    """Two searches over the same tiles: each tile is downloaded once, the other process waits and skips it."""
    import cache
    log = _two_processes(tmp_path, "tiles")
    fetched = [f.read_text() for f in (log / "fetched").iterdir()]
    assert sorted(fetched) == [str(t) for t in range(6)]
    cache_dir = str(tmp_path / "cache")
    assert {cache.state(cache_dir, os.path.join(cache_dir, "fake", "shared", f"{t}.tif")) for t in range(6)} == {"ok"}


def test_new_index_opened_by_many_threads(tmp_path):
    """Threads (or searches) opening a new index.sqlite at once all get it in WAL mode, none "locked"."""
    import threading
    import cache
    for n in range(20):  # the old code failed in about one round of ten
        cache_dir, errors = str(tmp_path / f"cache{n}"), []
        start = threading.Barrier(12)

        def look(i):
            start.wait()
            try:
                cache.state(cache_dir, os.path.join(cache_dir, "fresh", f"{i}.tif"))
            except Exception as e:  # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=look, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors
