"""IGN Spain's heights of exactly 0 m are no data in `spain`'s terrain and surface (the user's decision of 2026-11-26):
MDT05 and MDS05 answer the sea and the land beyond their data (around Ceuta and Melilla, along the borders) with
0.000 and no nodata value. `spain_canarias` keeps them (its sea is 0 m in the data, R10). The catalogue's own layers,
their tiles through the reader's own path (a local WCS), the tiles cached before the rule (fetched again) and the
two sources' surface models apart in the cache."""

import hashlib
import os
import re
import sys

import numpy as np
import pytest
import rasterio as rio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cache  # noqa: E402
import sources as src  # noqa: E402
import update  # noqa: E402
from grid import make_grid  # noqa: E402
from sources.catalogue import spain  # noqa: E402
from http_server import Answer  # noqa: E402
from tile_values import TILE_EPS  # noqa: E402

SPAIN, CANARIAS = src.SOURCES["spain"], src.SOURCES["spain_canarias"]
TILE = (5.0, 50, 390)  # 500-510 km E, 3900-3910 km N (Melilla's tile)
LEFT, BOTTOM, SIZE = 500_000.0, 3_900_000.0, 10_000.0
MDS_PIXEL = 5.0045  # MDS05's own grid: the service answers on it, the reader resamples to 5 m


def test_the_catalogues_layers():
    """Only `spain`'s two layers take 0 as no data; its terrain's tiles of before are another processing, its
    surface model has a folder of its own; `spain_canarias`'s layers are as they were."""
    assert SPAIN.nmt.reader.zero_is_nodata and SPAIN.nmpt.reader.zero_is_nodata
    assert not CANARIAS.nmt.reader.zero_is_nodata and not CANARIAS.nmpt.reader.zero_is_nodata
    assert SPAIN.nmt.processing == spain.SPAIN_MDT_PROCESSING == 2
    assert CANARIAS.nmt.processing == CANARIAS.nmpt.processing == SPAIN.nmpt.processing == 1
    assert SPAIN.nmt.folder == CANARIAS.nmt.folder == "spain/mdt05/live"  # two tilings (CRS) in one folder
    assert CANARIAS.nmpt.folder == "spain/mds05/live" and SPAIN.nmpt.folder == spain.SPAIN_MDS_FOLDER
    assert spain.SPAIN_MDS_FOLDER == "spain/mds05-zeros-nodata/live" and SPAIN.nmpt.ttl_days == CANARIAS.nmpt.ttl_days
    # Both surface models are MDS05 on one tiling (EPSG:25830): the same tile is two files, one per rule
    assert SPAIN.nmpt.crs == CANARIAS.nmpt.crs == "EPSG:25830" and SPAIN.nmpt.coverage == CANARIAS.nmpt.coverage
    assert SPAIN.nmpt.tile_path("c", TILE) != CANARIAS.nmpt.tile_path("c", TILE)
    assert "exactly 0 m" in SPAIN.note and "exactly 0 m" in SPAIN.description and "Ceuta" in SPAIN.note
    assert "exactly 0 m" in SPAIN.listing.terrain and "exactly 0 m" in SPAIN.listing.surface
    canary = CANARIAS.note + CANARIAS.description + CANARIAS.listing.terrain + CANARIAS.listing.surface
    assert "exactly 0 m" not in canary


@pytest.mark.parametrize("which", ["spain", "spain_canarias"])
def test_each_path_has_one_layer(which, tmp_path):
    """`cache update` and `cache migrate` find a cached tile's layer by its path (update._check: the first live
    layer whose tile_of knows it; update.rewriting_layer): each source's surface tiles are known to its own layer
    only, so an update renews them under their own rule."""
    layer = src.SOURCES[which].nmpt
    path = cache.relative(str(tmp_path), layer.tile_path(str(tmp_path), TILE))
    knowing = [other for other in update._live_layers() if other.tile_of(path) is not None]
    assert knowing == [layer] and update.rewriting_layer(path) is layer


def _box(query) -> tuple:
    """(left, bottom, right, top) of a GetCoverage's SUBSET x(..) and y(..)."""
    found = {}
    for key, value in query:
        if key.upper() == "SUBSET":
            axis, low, high = re.fullmatch(r"(\w+)\(([-\d.]+),([-\d.]+)\)", value).groups()
            found[axis] = (float(low), float(high))
    (left, right), (bottom, top) = found["x"], found["y"]
    return left, bottom, right, top


def _heights(x, y):
    """The fake service's answer at (x, y): land with millimetres west of 505 km, 0.000 east of it (the sea or the
    land beyond the data), a strip of land at exactly 0 m (504-504.5 km), a hole without data (NaN) in the south-west
    and a negative height (-0.36 m) beside the zeros."""
    z = np.where(x < 505_000, np.round(20.0 + (x - LEFT) / 50.0 + (y - BOTTOM) / 700.0, 3), 0.0)
    z = np.where((x >= 504_000) & (x < 504_500), 0.0, z)
    z = np.where((x >= 505_000) & (x < 505_100), -0.36, z)
    return np.where((x < 501_000) & (y < 3_901_000), np.nan, z).astype(np.float32)


def _service(pixel_of):
    def handle(request):
        query = request.query
        assert dict((k.upper(), v) for k, v in query)["REQUEST"] == "GetCoverage"
        left, bottom, right, top = _box(query)
        pixel = pixel_of(dict(query)["COVERAGEID"])
        width, rows = round((right - left) / pixel), round((top - bottom) / pixel)
        ys, xs = np.mgrid[0:rows, 0:width]
        band = _heights(left + (xs + 0.5) * pixel, top - (ys + 0.5) * pixel)
        with MemoryFile() as memfile:
            with memfile.open(driver="GTiff", width=width, height=rows, count=1, dtype="float32",
                              crs="EPSG:25830", transform=from_origin(left, top, pixel, pixel), nodata=np.nan) as dst:
                dst.write(band, 1)
            return Answer(200, memfile.read(), {"Content-Type": "image/tiff"})
    return handle


def _fetched(layer, cache_dir) -> np.ndarray:
    assert layer._download_and_record(TILE, cache_dir) > 0
    with rio.open(layer.tile_path(cache_dir, TILE)) as f:
        return f.read(1)


def _expected() -> np.ndarray:
    ys, xs = np.mgrid[0:2000, 0:2000]
    return _heights(LEFT + (xs + 0.5) * 5.0, BOTTOM + SIZE - (ys + 0.5) * 5.0)


@pytest.mark.parametrize("kind", ["nmt", "nmpt"])
def test_zeros_become_no_data(kind, http_server, monkeypatch, tmp_path):
    """A tile of `spain` (each layer: the terrain on its own 5 m pixels, the surface model on MDS05's 5.0045 m,
    resampled by the reader) holds no data where the service answered exactly 0, and the heights elsewhere, the
    negative ones and those of land at a few millimetres too; NaN stays NaN. The same answer through
    `spain_canarias`'s layer keeps its zeros. The row has the layer's processing; fetched again, the same bytes."""
    http_server.route("/wcs", _service(lambda coverage: MDS_PIXEL if coverage == "mds05" else 5.0))
    cache_dir = str(tmp_path / "cache")
    layers = {"spain": getattr(SPAIN, kind), "spain_canarias": getattr(CANARIAS, kind)}
    for layer in layers.values():
        monkeypatch.setattr(layer.reader, "service_url", http_server.url("/wcs"))
        monkeypatch.setattr(layer.reader, "_extent", (0.0, 0.0, 1e7, 1e7))
    tile = layers["spain"]
    if kind == "nmt":  # the Canaries' terrain is another coverage on another CRS: only the surface model is shared
        layers.pop("spain_canarias")
    band, expected = _fetched(tile, cache_dir), _expected()
    if kind == "nmpt":  # nearest from 5.0045 m pixels: the values the service gave, each at its nearest pixel
        expected = _resampled(expected)
    zero = expected == 0.0
    assert zero.any() and np.isnan(band[zero]).all()
    real = np.isfinite(expected) & ~zero
    assert np.abs(band[real] - expected[real]).max() <= TILE_EPS
    assert np.isnan(band[np.isnan(expected)]).all()
    assert (band[real] < 0).any()  # -0.36 m is a height
    row = cache.info(cache_dir, tile.tile_path(cache_dir, TILE))
    assert row["status"] == "ok" and row["processing"] == tile.processing
    first = hashlib.sha256(open(tile.tile_path(cache_dir, TILE), "rb").read()).hexdigest()
    _fetched(tile, cache_dir)
    assert hashlib.sha256(open(tile.tile_path(cache_dir, TILE), "rb").read()).hexdigest() == first
    if "spain_canarias" in layers:
        kept = _fetched(layers["spain_canarias"], cache_dir)
        assert np.abs(kept[zero]).max() <= TILE_EPS and np.isfinite(kept[zero]).all()


def _resampled(expected: np.ndarray) -> np.ndarray:
    """The fake's answer on MDS05's pixels, taken by nearest onto the tile's 5 m pixels (as WcsReader._band does)."""
    from rasterio.warp import Resampling, reproject
    width = round(SIZE / MDS_PIXEL)
    ys, xs = np.mgrid[0:width, 0:width]
    native = _heights(LEFT + (xs + 0.5) * MDS_PIXEL, BOTTOM + SIZE - (ys + 0.5) * MDS_PIXEL)
    out = np.full(expected.shape, np.nan, np.float32)
    reproject(native, out, src_transform=from_origin(LEFT, BOTTOM + SIZE, MDS_PIXEL, MDS_PIXEL), src_crs="EPSG:25830",
              dst_transform=from_origin(LEFT, BOTTOM + SIZE, 5.0, 5.0), dst_crs="EPSG:25830", src_nodata=np.nan,
              dst_nodata=np.nan, resampling=Resampling.nearest)
    return out


def test_an_all_zero_tile_is_all_no_data(http_server, monkeypatch, tmp_path):
    """A tile the service answers with 0.000 only (Fnideq's, beyond Ceuta's block) is a file without a pixel of data:
    the gap filling takes all of it."""
    def handle(request):
        left, bottom, right, top = _box(request.query)
        with MemoryFile() as memfile:
            with memfile.open(driver="GTiff", width=2000, height=2000, count=1, dtype="float32", crs="EPSG:25830",
                              transform=from_origin(left, top, 5.0, 5.0)) as dst:
                dst.write(np.zeros((2000, 2000), np.float32), 1)
            return Answer(200, memfile.read(), {"Content-Type": "image/tiff"})
    http_server.route("/wcs", handle)
    monkeypatch.setattr(SPAIN.nmt.reader, "service_url", http_server.url("/wcs"))
    monkeypatch.setattr(SPAIN.nmt.reader, "_extent", (0.0, 0.0, 1e7, 1e7))
    assert np.isnan(_fetched(SPAIN.nmt, str(tmp_path / "cache"))).all()


def _tile(cache_dir: str, layer, processing: int, status: str = "ok") -> str:
    path = layer.tile_path(cache_dir, TILE)
    if status == "ok":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        src.layer._write_tile(path, np.zeros((4, 4), np.float32), layer.crs, from_origin(LEFT, BOTTOM + 20, 5, 5))
    cache.record(cache_dir, path, status, processing=processing)
    return path


def test_tiles_of_before_are_fetched_again(tmp_path):
    """A terrain tile `spain` cached before the rule (processing 1, its zeros as heights) is due again, one fetched
    with it (processing 2) is not; `spain_canarias`'s tiles of processing 1 stay cached. `spain`'s surface tiles of
    before are in `spain_canarias`'s folder, never `spain`'s: its own folder starts empty."""
    cache_dir = str(tmp_path)
    before = _tile(cache_dir, SPAIN.nmt, 1)
    canary = _tile(cache_dir, CANARIAS.nmpt, 1)  # the shared surface tile's file of before
    assert cache.due(cache_dir, before, SPAIN.nmt.processing)
    assert not cache.due(cache_dir, canary, CANARIAS.nmpt.processing)
    assert cache.due(cache_dir, SPAIN.nmpt.tile_path(cache_dir, TILE), SPAIN.nmpt.processing)
    after = _tile(cache_dir, SPAIN.nmt, 2)
    assert after == before and not cache.due(cache_dir, after, SPAIN.nmt.processing)
    gone = _tile(cache_dir, SPAIN.nmt, 1, "missing")  # a "missing" answer of before is asked again too
    assert cache.due(cache_dir, gone, SPAIN.nmt.processing)


def test_tiles_without_data_counted_at_the_layers_processing(tmp_path, capsys):
    """prepare_layer's "N of M tiles without data" counts the tiles the service had none for at the layer's own
    processing (a layer of processing 2, `spain`'s terrain, was never counted: a row of another processing answers
    None), the line the regression set compares (empty_tiles)."""
    cache_dir = str(tmp_path / "cache")
    grid = make_grid((LEFT + 100, BOTTOM + 100, LEFT + 600, BOTTOM + 600), 5.0, "EPSG:25830")
    _tile(cache_dir, SPAIN.nmt, SPAIN.nmt.processing, "missing")
    out = np.load(src.mosaic.prepare_layer(SPAIN.nmt, grid, cache_dir, str(tmp_path / "nmt.npy"), "terrain",
                                           download=False))
    assert np.isnan(out).all()
    assert "MDT05 (terrain) Spain: 1 of 1 tiles without data" in capsys.readouterr().out
