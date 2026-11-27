"""The reader's rule for USGS's OPR DEMs (sources/readers/windows.py compose_opr, opr_method): each file brought onto
1 m blocks by its own header's pixel (copied on the block's pixels, averaged below 0.75 m, cubic from 0.75 to
1.001 m, skipped above), its heights times its survey's factor, the tiles of one survey joined before the warp, and a
block equal to the same file warped whole (made-up files, no network)."""

import os
import sys

import numpy as np
import pytest
import rasterio as rio
from affine import Affine
from pyproj import Transformer
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sources.layer import VALID_MIN  # noqa: E402
from sources.readers import windows  # noqa: E402

ZONE = "EPSG:26913"
BLOCK = 200  # metres (and pixels) of the test's blocks: the reader takes any block; the layer's are 1000
X0, Y0 = 500000.0, 4400000.0  # a corner of the test's blocks in the zone


def terrain(x, y):
    """Smooth hills with a steep side, in metres, at zone coordinates."""
    return (1500 + 40 * np.sin(x / 37.0) * np.cos(y / 23.0) + 0.3 * (x - X0)
            + 25 * np.tanh((x - X0 - BLOCK - 2.0) / 1.5)).astype(np.float32)  # a step just east of block (0, 0)


def make_file(path, crs, left, top, res, width, height, unit=1.0, nodata=-999999.0, fill=None):
    """A tiled GeoTIFF in crs whose pixels hold the terrain at their centres (in zone metres, divided by unit: a
    file in feet); fill(band, x, y) may change the band."""
    t = from_origin(left, top, res, res)
    cols, rows = np.meshgrid(np.arange(width) + 0.5, np.arange(height) + 0.5)
    xs, ys = t @ (cols, rows)
    if crs != ZONE:
        xs, ys = Transformer.from_crs(crs, ZONE, always_xy=True).transform(xs, ys)
    band = terrain(xs, ys) / np.float32(unit)
    if fill is not None:
        fill(band, xs, ys)
    band = np.where(np.isnan(band), nodata, band).astype(np.float32)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rio.open(path, "w", driver="GTiff", width=width, height=height, count=1, dtype="float32", crs=crs,
                  nodata=nodata, transform=t, tiled=True, blockxsize=64, blockysize=64) as dst:
        dst.write(band, 1)
    return path


def block_grid(i, j):
    return from_origin(X0 + i * BLOCK, Y0 + (j + 1) * BLOCK, 1.0, 1.0), (BLOCK, BLOCK)


def compose(paths, transform, shape, rules, years=None):
    files = [(os.path.basename(p)[:-4], p, (years or {}).get(p, 2020)) for p in paths]
    return windows.compose_opr(files, ZONE, transform, shape, "Test OPR", lambda url: rules.get(url))


def whole_warp(paths, transform, shape, method, factor=1.0):
    """The reference: every file's whole array (joined on their lattice, the first winning) warped onto the block
    by rasterio.warp.reproject with GDAL's defaults (the same CRS kept when the files are in the zone's)."""
    arrays = []
    for p in paths:
        with rio.open(p) as src:
            a = src.read(1, masked=True).astype(np.float32).filled(np.nan)
            arrays.append((a, src.transform, src.crs))
    t0, crs = arrays[0][1], arrays[0][2]
    offs = [(round((t.f - t0.f) / t0.e), round((t.c - t0.c) / t0.a)) for _, t, _ in arrays]
    r1, c1 = min(r for r, _ in offs), min(c for _, c in offs)
    r2 = max(r + a.shape[0] for (r, _), (a, _, _) in zip(offs, arrays))
    c2 = max(c + a.shape[1] for (_, c), (a, _, _) in zip(offs, arrays))
    joined = np.full((r2 - r1, c2 - c1), np.nan, np.float32)
    for (r, c), (a, _, _) in zip(offs, arrays):
        view = joined[r - r1:r - r1 + a.shape[0], c - c1:c - c1 + a.shape[1]]
        view[np.isnan(view)] = a[np.isnan(view)]
    joined[joined < VALID_MIN] = np.nan
    joined *= np.float32(factor)
    out = np.full(shape, np.nan, np.float32)
    same = windows._same_crs(crs, ZONE)
    reproject(joined, out, src_transform=t0 @ Affine.translation(c1, r1), src_crs=crs, dst_transform=transform,
              dst_crs=crs if same else ZONE, src_nodata=np.nan, dst_nodata=np.nan,
              resampling=getattr(Resampling, method), num_threads=1)
    return out


# Custom transverse Mercator CRSs whose grid is turned against zone 13 (convergence about the longitude offset
# times sin(latitude) at 39.7° N)
TURNED = {0: ZONE,
          2: "+proj=tmerc +lat_0=39 +lon_0=-108.1 +k=1 +x_0=500000 +y_0=0 +ellps=GRS80 +towgs84=0,0,0 +units=m +no_defs",
          10: "+proj=tmerc +lat_0=39 +lon_0=-89.4 +k=1 +x_0=500000 +y_0=0 +ellps=GRS80 +towgs84=0,0,0 +units=m "
              "+no_defs"}


def _file_over(tmp_path, name, crs, res, margin=120.0, unit=1.0, split=None):
    """A file (or two tiles of one survey, split at a column) in crs covering the 2 x 2 test blocks and margin m
    around them, its origin off the zone's lattice."""
    corners = np.array([(X0 - margin, Y0 - margin), (X0 + 2 * BLOCK + margin, Y0 - margin),
                        (X0 - margin, Y0 + 2 * BLOCK + margin), (X0 + 2 * BLOCK + margin, Y0 + 2 * BLOCK + margin)])
    if crs != ZONE:
        xs, ys = Transformer.from_crs(ZONE, crs, always_xy=True).transform(corners[:, 0], corners[:, 1])
    else:
        xs, ys = corners[:, 0], corners[:, 1]
    left = np.floor(xs.min() / res) * res + 0.37 * res
    top = np.ceil(ys.max() / res) * res + 0.21 * res
    width, height = int((xs.max() - left) / res) + 2, int((top - ys.min()) / res) + 2
    if split is None:
        return [make_file(str(tmp_path / f"{name}.tif"), crs, left, top, res, width, height, unit)]
    return [make_file(str(tmp_path / f"{name}_a.tif"), crs, left, top, res, split, height, unit),
            make_file(str(tmp_path / f"{name}_b.tif"), crs, left + split * res, top, res, width - split, height, unit)]


def test_methods_by_the_files_own_pixel(tmp_path, capsys):
    """On the block's pixels: copied, bit for bit; 0.5 m in the block's CRS and in another CRS: averaged; 0.762 m and
    0.9144 m in a State Plane CRS in feet and 1.0 m shifted by part of a pixel: cubic; 1.2 m and a geographic CRS:
    skipped and named."""
    transform, shape = block_grid(0, 0)
    on = make_file(str(tmp_path / "on.tif"), ZONE, X0 - 10, Y0 + BLOCK + 10, 1.0, 220, 220)
    with rio.open(on) as src:
        assert windows.opr_method(src, ZONE, transform) == ("copy", "")
        expected = src.read(1, window=rio.windows.Window(10, 10, BLOCK, BLOCK))
    block, tags = compose([on], transform, shape, {on: (1.0, "copy", "s")})
    assert np.array_equal(block, expected) and tags == {"sources": "on", "years": "2020"}

    cases = [("half_zone", ZONE, 0.5, "average"), ("half_2011", "EPSG:6342", 0.5, "average"),  # NAD83(2011) / UTM 13N
             ("half_other", "EPSG:32613", 0.5, "average"),
             ("sp_2_5ft", "EPSG:2232", 2.5, "cubic"),      # NAD83 / Colorado Central (ftUS): 0.762 m
             ("sp_3ft", "EPSG:2256", 3.0, "cubic"),        # NAD83 / Montana (ft): 0.9144 m
             ("shifted", ZONE, 1.0, "cubic")]
    for name, crs, res, method in cases:
        paths = _file_over(tmp_path, name, crs, res)
        with rio.open(paths[0]) as src:
            assert windows.opr_method(src, ZONE, transform)[0] == method, name
        block, tags = compose(paths, transform, shape, {paths[0]: (1.0, method, "s")})
        reference = whole_warp(paths, transform, shape, method)
        assert np.isfinite(block).all() and tags["sources"] == name, name
        assert np.nanmax(np.abs(block - reference)) < 2e-3, name
    # bilinear, as _read_window reads a 0.5 m file of the block's CRS, is not what the rule gives
    paths = _file_over(tmp_path, "half_zone", ZONE, 0.5)
    block, _ = compose(paths, transform, shape, {paths[0]: (1.0, "average", "s")})
    assert np.nanmax(np.abs(block - whole_warp(paths, transform, shape, "bilinear"))) > 0.002

    coarse = _file_over(tmp_path, "coarse", ZONE, 1.2)
    geo = make_file(str(tmp_path / "geo.tif"), "EPSG:4269", -105.01, 39.75, 1e-5, 300, 300)
    for path, why in ((coarse[0], "its pixel is 1.200 m (coarser than 1.001 m)"), (geo, "it has no projected CRS")):
        block, tags = compose([path], transform, shape, {path: (1.0, "cubic", "s")})
        assert tags is None and np.isnan(block).all()
        assert f"{os.path.basename(path)[:-4]} left out: {why}" in capsys.readouterr().out
    # a file whose header takes another method than its survey's record (the block's key holds that one)
    paths = _file_over(tmp_path, "sp_3ft", "EPSG:2256", 3.0)
    block, tags = compose(paths, transform, shape, {paths[0]: (1.0, "average", "s")})
    assert tags is None and "its header takes cubic, its survey's record average" in capsys.readouterr().out
    with pytest.raises(RuntimeError, match="no survey record"):
        compose(paths, transform, shape, {})


def test_compound_crs_files(tmp_path):
    """Files whose header names a compound CRS (21 of gate 0's 30 headers: a horizontal CRS and NAVD88 height): the
    pixel counts in the horizontal CRS's unit, so metres horizontally with heights in feet is 0.5 m (average), State
    Plane in US survey feet with heights in feet is 0.762 m (cubic), and NAD83 / UTM + NAVD88 on the lattice is a
    copy of the zone's own pixels."""
    transform, shape = block_grid(0, 0)
    cases = [("utm_ft", "EPSG:26913+6360", 0.5, "average"),   # NAD83 / UTM 13N + NAVD88 height (ftUS)
             ("sp_ft", "EPSG:2232+6360", 2.5, "cubic")]       # Colorado Central (ftUS) + NAVD88 height (ftUS)
    for name, crs, res, method in cases:
        paths = _file_over(tmp_path, name, rio.crs.CRS.from_user_input(crs).to_wkt(), res)
        with rio.open(paths[0]) as src:
            assert src.crs.is_projected and src.crs.to_wkt().startswith(("COMPD_CS", "COMPOUNDCRS")), name
            assert windows.opr_method(src, ZONE, transform) == (method, ""), name
        block, _ = compose(paths, transform, shape, {paths[0]: (1.0, method, "s")})
        assert np.isfinite(block).all() and np.abs(block - whole_warp(paths, transform, shape, method)).max() < 2e-3
    on = make_file(str(tmp_path / "on_compound.tif"), rio.crs.CRS.from_user_input("EPSG:26913+5703").to_wkt(),
                   X0 - 10, Y0 + BLOCK + 10, 1.0, 220, 220)
    with rio.open(on) as src:
        assert windows.opr_method(src, ZONE, transform) == ("copy", "")


@pytest.mark.parametrize("turn", [0, 2, 10])
def test_block_equals_the_whole_warp(tmp_path, turn):
    """Four neighbouring blocks made by the reader from a 0.762 m file turned 0, 2 and 10 degrees against the zone
    equal the same file warped whole (cubic, GDAL's defaults) onto each block: inside and across their edges."""
    paths = _file_over(tmp_path, f"turned{turn}", TURNED[turn], 0.762)
    with rio.open(paths[0]) as src:
        assert windows.opr_method(src, ZONE, block_grid(0, 0)[0])[0] == "cubic"
    rules = {paths[0]: (1.0, "cubic", "s")}
    mosaic = np.full((2 * BLOCK, 2 * BLOCK), np.nan, np.float32)
    reference = np.full_like(mosaic, np.nan)
    for i in (0, 1):
        for j in (0, 1):
            transform, shape = block_grid(i, j)
            block, _ = compose(paths, transform, shape, rules)
            rows, cols = slice((1 - j) * BLOCK, (2 - j) * BLOCK), slice(i * BLOCK, (i + 1) * BLOCK)
            mosaic[rows, cols] = block
            reference[rows, cols] = whole_warp(paths, transform, shape, "cubic")
    assert np.isfinite(mosaic).all()
    assert np.abs(mosaic - reference).max() < 2e-3


def test_tiles_of_one_survey_joined(tmp_path):
    """A block across the edge between two tiles of one survey equals the whole survey warped at once; warped tile
    by tile (each alone, the first filling), the kernel would lose the other tile's pixels at the edge."""
    paths = _file_over(tmp_path, "two", "EPSG:2232", 2.5, split=380)
    rules = {p: (1.0, "cubic", "s") for p in paths}
    sources = []
    for i in (1, 0):  # the split lies in block (0, 0), about 170 m from its west edge
        transform, shape = block_grid(i, 0)
        block, tags = compose(paths, transform, shape, rules)
        reference = whole_warp(paths, transform, shape, "cubic")
        assert np.isfinite(block).all() and np.abs(block - reference).max() < 2e-3
        sources.append(tags["sources"])
    assert sources == ["two_b", "two_a,two_b"]
    alone = np.full(shape, np.nan, np.float32)
    for p in paths:
        values = whole_warp([p], transform, shape, "cubic")
        alone[np.isnan(alone)] = values[np.isnan(alone)]
    assert np.nanmax(np.abs(alone - reference)) > 0.01
    # two surveys are never joined: the newer fills, the older only the rest
    rules = {paths[0]: (1.0, "cubic", "new"), paths[1]: (1.0, "cubic", "old")}
    block, _ = compose(paths, transform, shape, rules)
    assert np.nanmax(np.abs(block - reference)) > 0.01


def test_a_tile_ending_just_outside_the_block(tmp_path):
    """A tile that ends within the margin outside the block still gives the kernel its pixels: the block equals the
    whole survey's warp at that edge (cubic's kernel, widened for a 0.762 m file, reaches about 1.5 m beyond the
    block's edge, with weight only within about 0.6 m). A file of 0.762 m in the zone's CRS, so its columns run
    along the block's edge."""
    paths = _file_over(tmp_path, "edge", ZONE, 0.762)
    with rio.open(paths[0]) as src:
        # the first column wholly beyond the east edge of block (0, 0), at least 0.1 m beyond it
        split = int(np.ceil((X0 + BLOCK + 0.1 - src.transform.c) / src.transform.a))
        assert 0.1 <= src.transform.c + split * src.transform.a - (X0 + BLOCK) < 0.9
    paths = _file_over(tmp_path, "edge", ZONE, 0.762, split=split)
    transform, shape = block_grid(0, 0)
    rules = {p: (1.0, "cubic", "s") for p in paths}
    with_both, _ = compose(paths, transform, shape, rules)
    reference = whole_warp(paths, transform, shape, "cubic")
    assert np.abs(with_both - reference).max() < 2e-3
    without, _ = compose(paths[:1], transform, shape, rules)
    assert np.nanmax(np.abs(without - reference)) > 0.01 or np.isnan(without).any()


def test_factor_after_the_floor(tmp_path):
    """A file in feet gives heights in metres (times its survey's factor); the floor (VALID_MIN, -500) acts on the
    file's own unit, before the factor: -600 ft is no data, -400 ft is -121.92 m."""
    transform, shape = block_grid(0, 0)

    def low(band, xs, ys):
        band[:, :40] = -600.0
        band[:, 40:80] = -400.0
    path = make_file(str(tmp_path / "feet.tif"), ZONE, X0 - 10, Y0 + BLOCK + 10, 1.0, 220, 220, unit=0.3048,
                     fill=low)
    block, _ = compose([path], transform, shape, {path: (0.3048, "copy", "s")})
    assert np.isnan(block[:, :30]).all()
    assert np.allclose(block[:, 31:70], -400 * 0.3048)
    expected = terrain(*from_origin(X0, Y0 + BLOCK, 1, 1) @ np.meshgrid(np.arange(BLOCK) + 0.5,
                                                                         np.arange(BLOCK) + 0.5))
    assert np.allclose(block[:, 80:], expected[:, 80:], atol=1e-3)
    # cubic from a file in feet: the factor before the warp, as the reference has it
    paths = _file_over(tmp_path, "sp_feet", "EPSG:2232", 2.5, unit=1200 / 3937)
    block, _ = compose(paths, transform, shape, {paths[0]: (1200 / 3937, "cubic", "s")})
    assert np.abs(block - whole_warp(paths, transform, shape, "cubic", 1200 / 3937)).max() < 2e-3
    assert np.abs(block - expected).max() < 1.0  # metres again, near the terrain
