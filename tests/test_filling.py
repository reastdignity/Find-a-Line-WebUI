"""The shore faces the terrain model lacks, filled from the surface model before the sea
(sources.filling.fill_shore_from_surface): what is reached from the terrain's data edge, what
stays for fill_water, and the masks the two steps leave."""

import os
from concurrent.futures import Future

import numpy as np
import pytest

from grid import Grid
from sources import filling


def _grid(shape):
    return Grid(left=0.0, top=float(shape[0]), res=1.0, height=shape[0], width=shape[1], crs="EPSG:32633")


def _scene():
    """A plateau of 140 m whose cliff face has no terrain data on its lower part, the sea below:
    rows 0-5 terrain data (140 m, then the upper face 136 → 55 m), rows 6-13 no terrain data, where
    the surface model holds the face (48 → 5 m) and then the sea surface at 1.0 m with holes (NaN).
    The sea zone (the mapped coastline grown by the buffer) covers rows 4 and below."""
    h, w = 20, 12
    terrain = np.full((h, w), np.nan, np.float32)
    terrain[:3] = 140.0
    terrain[3] = 136.0
    terrain[4] = 92.0
    terrain[5] = 55.0
    surface = np.full((h, w), 1.0, np.float32)
    surface[:6] = terrain[:6] + 0.5
    face = [48.0, 45.0, 41.0, 33.0, 13.0, 11.0, 6.0, 5.0]
    for k, v in enumerate(face):
        surface[6 + k] = v
    surface[16, ::3] = np.nan  # holes in the surface model's sea
    surface[17, 1::4] = np.nan
    zone = np.zeros((h, w), bool)
    zone[4:] = True
    return terrain, surface, zone


def _run(tmp_path, terrain, surface, zone, sea_value=None):
    t = tmp_path / "nmt.npy"
    s = tmp_path / "nmpt.npy"
    np.save(t, terrain)
    np.save(s, surface)
    out, n = filling.fill_shore_from_surface(str(t), str(s), _grid(terrain.shape), zone, str(tmp_path / "face.npy"),
                                             sea_value=sea_value)
    face = np.load(out)
    water = np.load(filling.fill_water(str(t), str(s), _grid(terrain.shape), np.zeros(terrain.shape, np.uint8), zone,
                                       str(tmp_path / "water.npy"), sea_value=sea_value))
    return np.load(t), np.load(s), face, water, n


def test_face_from_the_surface_model_then_the_sea(tmp_path):
    terrain, surface, zone = _scene()
    before = surface.copy()
    z, s, face, water, n = _run(tmp_path, terrain, surface, zone)
    # The face: the surface model's heights, filled data, not water
    assert n == 8 * 12
    assert face[6:14].all() and not face[:6].any() and not face[14:].any()
    assert np.array_equal(z[6:14], surface[6:14])
    assert not water[6:14].any()
    # The sea below: 0 m and water, its holes in the surface model too; the surface model unchanged but for them
    assert (z[14:] == 0).all() and water[14:].all()
    assert np.array_equal(np.isnan(before), np.isnan(np.where(s == 0, np.nan, s)) & np.isnan(before))
    assert (s[14:][np.isfinite(before[14:])] == 1.0).all() and (s[np.isnan(before)] == 0).all()
    # The terrain's own data untouched
    assert np.array_equal(z[:6], terrain[:6])


def test_only_what_descends_from_the_data_edge(tmp_path):
    """A boulder standing above the face next to it, a ship at a quay and a platform with no terrain
    data in reach stay for the sea: not reached downwards from the terrain's data edge."""
    terrain, surface, zone = _scene()
    surface[9, 4] = 53.0  # a boulder above the 33 m of its row, between 41 m above and 13 m below
    surface[9, 5] = 36.0  # just above the 33 m next to it: within FACE_TOLERANCE of the 41 m above
    # A quay of 3 m with terrain data in the sea zone and a ship of 25 m next to it
    terrain[15, 9:12] = 3.0
    surface[15, 9:12] = 3.0
    surface[16:19, 9:12] = 25.0
    # A platform of 8 m out in the sea, no terrain data anywhere near
    surface[18:20, 0:3] = 8.0
    z, s, face, water, n = _run(tmp_path, terrain, surface, zone)
    assert not face[9, 4] and z[9, 4] == 0 and water[9, 4]
    assert face[9, 5] and z[9, 5] == 36.0
    assert not face[16:19, 9:12].any() and (z[16:19, 9:12] == 0).all() and water[16:19, 9:12].all()
    assert not face[18:20, 0:3].any() and (z[18:20, 0:3] == 0).all()
    assert z[15, 9] == 3.0 and not face[15, 9]  # the quay's own data
    assert n == 8 * 12 - 1


def test_face_only_in_the_sea_zone(tmp_path):
    """Outside the zone the gaps are the fallback's (fill_gaps, which runs before): nothing here."""
    terrain, surface, zone = _scene()
    zone[:8] = False  # the zone starts lower: rows 6 and 7 of the face are outside it
    z, s, face, water, n = _run(tmp_path, terrain, surface, zone)
    assert np.isnan(z[6:8]).all() and not face[6:8].any()
    # Rows 8 and below are reached from nothing: no terrain data next to them
    assert not face.any() and n == 0
    assert (z[8:] == 0).all()


def test_sea_surface_by_the_sources_constant(tmp_path):
    """A source whose models hold the sea at a constant (Source.sea_fill): that is the sea surface."""
    terrain, surface, zone = _scene()
    surface[14:] = np.where(np.isnan(surface[14:]), np.nan, 1.3)
    z, s, face, water, n = _run(tmp_path, terrain, surface, zone, sea_value=1.3)
    assert n == 8 * 12 and (z[14:] == 0).all()
    terrain, surface, zone = _scene_with(surface_sea=1.3)
    sea_px = int(np.isfinite(surface[14:]).sum())
    z2, s2, face2, water2, n2 = _run(tmp_path, terrain, surface, zone)
    # Without the constant, 1.3 m is a face of its own: reached from the 5 m above it
    assert n2 == 8 * 12 + sea_px and (z2[14:][face2[14:]] == np.float32(1.3)).all()


def _scene_with(surface_sea):
    terrain, surface, zone = _scene()
    surface[14:] = np.where(np.isnan(surface[14:]), np.nan, surface_sea)
    return terrain, surface, zone


def test_independent_of_the_shore_buffer_and_the_surface(tmp_path):
    """No zone: nothing is a candidate; a surface model without data on the face: nothing filled."""
    terrain, surface, zone = _scene()
    z, s, face, water, n = _run(tmp_path, terrain.copy(), surface.copy(), np.zeros_like(zone))
    assert n == 0 and not face.any() and np.isnan(z[6:]).all()
    surface[6:14] = np.nan
    z, s, face, water, n = _run(tmp_path, terrain.copy(), surface, zone)
    assert n == 0 and (z[6:] == 0).all() and water[6:].all()


def test_tolerance_bounds_each_step(tmp_path):
    """Each pixel at most FACE_TOLERANCE above the neighbour it is reached from: a face that rises
    more than that from the data edge is not a face."""
    terrain, surface, zone = _scene()
    surface[6] = 55.0 + filling.FACE_TOLERANCE + 0.1
    z, s, face, water, n = _run(tmp_path, terrain, surface, zone)
    assert n == 0
    surface[6] = 55.0 + filling.FACE_TOLERANCE
    z, s, face, water, n = _run(tmp_path, *_scene()[:1], surface, zone)
    assert n == 8 * 12


@pytest.mark.parametrize("shape, rows", [((50, 70), None), ((7, 300), None), ((50, 70), 16), ((50, 70), 7)])
def test_on_a_band_of_any_shape(tmp_path, shape, rows):
    """The candidates' indices and their neighbours across rows, found at once or in strips of rows
    (step 1 in strips: the mask memory-mapped): the same as a dense pass."""
    rng = np.random.default_rng(shape[0])
    terrain = np.full(shape, np.nan, np.float32)
    terrain[: shape[0] // 3] = 30.0
    surface = rng.uniform(0.0, 40.0, shape).astype(np.float32)
    surface[: shape[0] // 3] = 30.5
    zone = np.ones(shape, bool)
    t = tmp_path / "t.npy"
    s = tmp_path / "s.npy"
    np.save(t, terrain)
    np.save(s, surface)
    out, n = filling.fill_shore_from_surface(str(t), str(s), _grid(shape), zone, str(tmp_path / "f.npy"), rows=rows)
    face = np.load(out)
    filled = np.load(t)
    assert np.array_equal(np.isfinite(filled), np.isfinite(terrain) | face)
    assert np.array_equal(filled[face], surface[face])
    # The dense reference: grow the accepted set with a 3 x 3 maximum of the accepted heights
    from scipy import ndimage
    cand = np.isnan(terrain) & (surface > filling.SEA_LEVEL_TOLERANCE)
    heights = np.where(np.isfinite(terrain), terrain, -np.inf)
    accepted = np.zeros(shape, bool)
    while True:
        best = ndimage.maximum_filter(np.where(accepted | np.isfinite(terrain), heights, -np.inf), 3, mode="constant",
                                      cval=-np.inf)
        new = cand & ~accepted & (surface <= best + filling.FACE_TOLERANCE)
        if not new.any():
            break
        accepted |= new
        heights = np.where(new, surface, heights)
    assert np.array_equal(face, accepted)
    assert n == int(accepted.sum())


def _shore_scene():
    """_scene after the face fill and fill_water, plus a cliff of a source without a surface model: rows
    0-5 terrain data, the face of rows 6-13 from the surface model (columns 0-5 only: columns 6-11 of
    those rows have no surface data, so the sea fill stands in for the face there), the sea below."""
    terrain, surface, zone = _scene()
    surface[6:14, 6:] = np.nan  # no surface data on the right half of the face
    return terrain, surface, zone


def _after_filling(tmp_path, terrain, surface, zone):
    t, s = tmp_path / "nmt.npy", tmp_path / "nmpt.npy"
    np.save(t, terrain)
    np.save(s, surface)
    face, n = filling.fill_shore_from_surface(str(t), str(s), _grid(terrain.shape), zone, str(tmp_path / "face.npy"))
    water = filling.fill_water(str(t), str(s), _grid(terrain.shape), np.zeros(terrain.shape, np.uint8), zone,
                               str(tmp_path / "water.npy"))
    return t, water, face


def test_shore_kinds(tmp_path):
    """SHORE_SURFACE on the face from the surface model, SHORE_SEA on the sea fill next to terrain standing
    SHORE_RIM_MIN or more above it (the fill stands in for the cliff's foot), nothing on a low shore."""
    terrain, surface, zone = _shore_scene()
    t, water, face = _after_filling(tmp_path, terrain, surface, zone)
    z, wet, f = np.load(t), np.load(water), np.load(face)
    kinds = filling.shore_rows(z, wet, f, 0, z.shape[0])
    assert kinds.dtype == np.uint8 and kinds.shape == z.shape
    assert (kinds[6:14, :6] == filling.SHORE_SURFACE).all()  # the face from the surface model
    # The sea fill below the terrain's last row (55 m) where the face is missing: the row right under it;
    # the column along the face's side is none (a face's foot is as good as the data get)
    assert (kinds[6, 6:] == filling.SHORE_SEA).all() and (kinds[7:14, 6:] == 0).all()
    # Below the face: the face ends at 5 m, not more than SHORE_RIM_MIN: no rim there
    assert (kinds[14:] == 0).all()
    assert (kinds[:6] == 0).all()  # terrain with data is never the shore
    # A lake with data stands at its level: the rim is the difference, not the height
    z2 = z.copy()
    z2[6, 6:] = 300.0  # a lake's level (water with data)
    z2[5, 6:] = 305.0  # its shore 5 m up: not more than the rim: no rim; 306 m: a rim
    kinds2 = filling.shore_rows(z2, wet, f, 0, z.shape[0])
    assert (kinds2[6, 6:] == 0).all()
    z2[5, 6:] = 306.0
    assert (filling.shore_rows(z2, wet, f, 0, z.shape[0])[6, 6:] == filling.SHORE_SEA).all()
    # Strips of rows read their neighbours: the same as the whole grid
    strips = np.concatenate([filling.shore_rows(z, wet, f, r0, r1) for r0, r1, _, _ in filling.strips(z.shape[0], 3)])
    assert np.array_equal(strips, kinds)
    # Without the face mask the face's pixels are the terrain's own: its side stands next to the fill
    bare = filling.shore_rows(z, wet, None, 0, z.shape[0])
    assert not (bare == filling.SHORE_SURFACE).any() and (bare[7:13, 6] == filling.SHORE_SEA).all()


def test_shore_segments(tmp_path, monkeypatch):
    """The segments of a run: the bands of each kind, their outlines in WGS84, pixels and metres, the
    totals; the same found at once or in strips; short bands left out of the list at the default."""
    terrain, surface, zone = _shore_scene()
    t, water, face = _after_filling(tmp_path, terrain, surface, zone)
    grid = _grid(terrain.shape)
    short = filling.shore_segments(str(t), str(water), str(face), grid)
    assert short["segments"] == []  # the bands of 8 and 6 m are under SHORE_MIN_M: listed nowhere, counted in the totals
    assert short["totals"] == {"surface_m": 0, "sea_m": 0, "surface_px": 48, "sea_px": 6}
    monkeypatch.setattr(filling, "SHORE_MIN_M", 0)
    shore = filling.shore_segments(str(t), str(water), str(face), grid)
    assert shore["rim_min"] == filling.SHORE_RIM_MIN
    kinds = sorted(s["kind"] for s in shore["segments"])
    assert kinds == ["sea", "surface"]
    surface_seg = next(s for s in shore["segments"] if s["kind"] == "surface")
    sea_seg = next(s for s in shore["segments"] if s["kind"] == "sea")
    # The bands: the 8 x 6 block of the face grown 2 px each way (12 x 10 pixels, the longer side 12 less the
    # growth 4 = 8 m); the L of the sea (a bar of 6 and one of 8 pixels) grown the same way
    assert surface_seg["px"] == 12 * 8 and surface_seg["m"] == 8  # the band clipped at the grid's left edge
    assert sea_seg["px"] == 5 * 8 and sea_seg["m"] == 4  # the bar of 6 grown to 5 x 8 (clipped at the right): 8 - 4
    assert shore["totals"] == {"surface_m": 8, "sea_m": 4, "surface_px": 48, "sea_px": 6}
    # The rings are closed, in lon/lat (EPSG:32633 near 0, 0: the false easting's lon/lat)
    ring = surface_seg["ring"]
    assert ring[0] == ring[-1] and len(ring) >= 5
    from pyproj import Transformer
    lon, lat = Transformer.from_crs("EPSG:32633", "EPSG:4326", always_xy=True).transform(0.0, 16.0)  # the band's corner
    assert any(abs(p[0] - round(lon, 6)) < 1e-5 and abs(p[1] - round(lat, 6)) < 1e-5 for p in ring)
    assert shore["segments"][0]["m"] >= shore["segments"][1]["m"]  # the longest first
    in_strips = filling.shore_segments(str(t), str(water), str(face), grid, rows=3)
    assert in_strips == shore
    # No shore at all: empty segments and zero totals
    flat = np.full(terrain.shape, 10.0, np.float32)
    np.save(tmp_path / "flat.npy", flat)
    np.save(tmp_path / "dry.npy", np.zeros(terrain.shape, bool))
    none = filling.shore_segments(str(tmp_path / "flat.npy"), str(tmp_path / "dry.npy"), None, grid)
    assert none["segments"] == [] and none["totals"] == {"surface_m": 0, "sea_m": 0, "surface_px": 0, "sea_px": 0}


def _water_tile(path, values, west, north, nodata=None):
    """A water body mask raster of `values` (uint8) in WGS84 at one arc-second, as Copernicus', from
    its north-west corner (west, north)."""
    import rasterio as rio
    from rasterio.transform import from_origin
    with rio.open(path, "w", driver="GTiff", width=values.shape[1], height=values.shape[0], count=1, dtype="uint8",
                  crs="EPSG:4326", transform=from_origin(west, north, 1 / 3600, 1 / 3600), nodata=nodata) as dst:
        dst.write(values, 1)
    return str(path)


def test_constant_water_mask_as_built(tmp_path, monkeypatch):
    """A lone water body mask tile holding one category all around the grid (constant_category) gives the
    mosaic build_mosaic gives, without its reprojection (_constant_mosaic), at any strip height: dry land,
    a river everywhere, a lake beyond the windows the reprojection reads; anything else is built: a lake or
    a nodata pixel under the grid, a tile ending within CONSTANT_MARGIN of the grid, two tiles.
    water_body_mask takes the constant one, with the same bar (tests/test_offline.py runs it through
    prepare_data)."""
    from rasterio.warp import transform_bounds
    from sources.mosaic import build_mosaic
    grid = Grid(left=400017.0, top=5450003.0, res=1.0, height=700, width=900, crs="EPSG:32634")
    west, south, east, north = transform_bounds(grid.crs, "EPSG:4326", *grid.bounds)
    pad = 40 / 3600  # 40 of the tile's pixels around the grid's box
    shape = (int(round((north - south + 2 * pad) * 3600)) + 1, int(round((east - west + 2 * pad) * 3600)) + 1)
    origin = (west - pad, north + pad)
    col = lambda lon: int((lon - origin[0]) * 3600)  # noqa: E731
    row = lambda lat: int((origin[1] - lat) * 3600)  # noqa: E731

    def built(files, name, rows):
        return np.array(build_mosaic(files, grid, str(tmp_path / f"{name}.npy"), "water mask", categorical=True,
                                     rows=rows))

    dry = np.zeros(shape, np.uint8)
    river = np.full(shape, 3, np.uint8)
    far_lake = dry.copy()
    far_lake[row(north) - 12, col(west) - 12] = filling.LAKE  # 12 pixels beyond the grid's box: outside every window read
    for name, values in (("dry", dry), ("river", river), ("far_lake", far_lake)):
        path = _water_tile(tmp_path / f"{name}.tif", values, *origin)
        value = filling.constant_category([path], grid)
        assert value == values[shape[0] // 2, shape[1] // 2], name
        for rows in (None, 64, 1000):
            reference = built([path], f"{name}-built", rows)
            mosaic = np.array(filling._constant_mosaic(str(tmp_path / f"{name}-constant.npy"), grid, value, 1,
                                                       "water mask", rows))
            assert mosaic.dtype == reference.dtype and np.array_equal(mosaic, reference), (name, rows)
            assert (reference == value).all()
    near_lake = dry.copy()
    near_lake[(row(north) + row(south)) // 2, (col(west) + col(east)) // 2] = filling.LAKE
    nodata = dry.copy()
    nodata[row(north) + 5, col(west) + 5] = 255
    short = dry[:, :col(east) + 2]  # the tile ends 2 of its pixels beyond the grid's box
    cases = {"lake under the grid": [_water_tile(tmp_path / "near.tif", near_lake, *origin)],
             "nodata": [_water_tile(tmp_path / "nodata.tif", nodata, *origin, nodata=255)],
             "edge": [_water_tile(tmp_path / "short.tif", short, *origin)],
             "two tiles": [str(tmp_path / "dry.tif"), str(tmp_path / "river.tif")]}
    for name, files in cases.items():
        assert filling.constant_category(files, grid) is None, name
    assert not (built(cases["lake under the grid"], "near-built", None) == 0).all()  # a lake to fill: no constant
    path = str(tmp_path / "dry.tif")  # water_body_mask over one file, no tiles of the cache
    monkeypatch.setattr(filling.WATER_MASK, "files", lambda g, cache_dir: [path])
    monkeypatch.setattr(filling.WATER_MASK, "tiles", lambda g: [])
    monkeypatch.setattr(filling.WATER_MASK, "used", lambda g, cache_dir: {"layer": "water"})
    bars = []
    listener = lambda state: bars.append((state.get("stage"), state.get("done"))) if state.get("bar") else None  # noqa: E731
    filling.progress.subscribe(listener)  # the bars' object filling holds (tests load progress again)
    try:
        for rows in (None, 64):
            wbm = filling.water_body_mask(grid, str(tmp_path), str(tmp_path / "wbm.npy"), download=False, rows=rows)
            assert np.array_equal(wbm, built([path], "wbm-built", rows)) and wbm.dtype == np.uint8
            del wbm
    finally:
        filling.progress.unsubscribe(listener)
    assert ("stitching water mask", True) in bars


def _origins_scene(tmp_path):
    """A 40 x 40 grid of 10 m pixels after the gap filling: terrain (100 m) in rows 0-29, the sea without
    data below; the area all but columns 0-1; a lake with data (rows 22-23, columns 30-33, 50 m); the
    neighbour's pixels rows 0-4, columns 0-19; the first fallback rows 10-19 (less the second's) and two
    pixels in row 25, the second fallback rows 15-19, columns 20-39. The fallbacks' masks as
    fill_gaps_chain leaves them: the first all the fallbacks' pixels, the second its own."""
    h = w = 40
    z = np.full((h, w), np.nan, np.float32)
    z[:30] = 100.0
    z[22:24, 30:34] = 50.0
    wbm = np.zeros((h, w), np.uint8)
    wbm[22:24, 30:34] = filling.LAKE
    zone = np.zeros((h, w), bool)
    zone[28:] = True
    area = np.ones((h, w), bool)
    area[:, :2] = False
    joined = np.zeros((h, w), bool)
    joined[:5, :20] = True
    union = np.zeros((h, w), bool)
    union[10:20] = True
    union[25, 5:7] = True
    second = np.zeros((h, w), bool)
    second[15:20, 20:] = True
    paths = {}
    for name, a in (("nmt", z), ("joined", joined), ("filled", union), ("filled1", second)):
        paths[name] = str(tmp_path / f"{name}.npy")
        np.save(paths[name], a)
    grid = Grid(left=500000.0, top=5500000.0, res=10.0, height=h, width=w, crs="EPSG:32633")
    return paths, grid, area, wbm, zone


def test_terrain_origins(tmp_path):
    """The land of the area by origin (the source's own, the neighbours', each fallback's), the water with
    data left out; the fallbacks' regions outlined, a small one counted but not listed; strips as one."""
    paths, grid, area, wbm, zone = _origins_scene(tmp_path)
    origins = filling.terrain_origins(paths["nmt"], area, grid, ("Own 1 m", 1.0), paths["joined"], ["Next door"],
                                      [paths["filled"], paths["filled1"]], [("Coarse 5 m", 5.0), ("Coarser 10 m", 10.0)],
                                      wbm=wbm, sea_zone=zone)
    # Land: rows 0-29 x columns 2-39 (1140 px) less the lake's 8; neighbour 5 x 18; the first fallback an L of
    # 190 + 90 px and 2 more in row 25; the second 5 x 20
    land, neighbour, first, second = 1132, 90, 282, 100
    own = land - neighbour - first - second
    assert origins["land_km2"] == round(land * 100 / 1e6, 4)
    assert origins["fallback_share"] == round((first + second) / land, 4)
    assert origins["layers"] == [
        {"role": "source", "name": "Own 1 m", "resolution": 1.0, "share": round(own / land, 4)},
        {"role": "neighbour", "name": "Next door", "resolution": None, "share": round(neighbour / land, 4)},
        {"role": "fallback", "name": "Coarse 5 m", "resolution": 5.0, "share": round(first / land, 4)},
        {"role": "fallback", "name": "Coarser 10 m", "resolution": 10.0, "share": round(second / land, 4)}]
    # The L of the first fallback (28 000 m²) and the second's block (10 000 m²), the largest first; the two
    # pixels of row 25 (200 m², under FALLBACK_MIN_M2) only in the totals
    assert [(r["layer"], r["km2"]) for r in origins["regions"]] == [(2, 0.028), (3, 0.01)]
    assert origins["totals"] == {"fallback_km2": round((first + second) * 100 / 1e6, 4), "listed_km2": 0.038}
    ring = origins["regions"][1]["rings"][0]
    assert ring[0] == ring[-1] and len(origins["regions"][1]["rings"]) == 1
    from pyproj import Transformer
    lon, lat = Transformer.from_crs("EPSG:32633", "EPSG:4326", always_xy=True).transform(500200.0, 5499850.0)
    assert [round(lon, 6), round(lat, 6)] in ring  # the second's block: its corner at column 20, row 15
    assert filling.terrain_origins(paths["nmt"], area, grid, ("Own 1 m", 1.0), paths["joined"], ["Next door"],
                                   [paths["filled"], paths["filled1"]], [("Coarse 5 m", 5.0), ("Coarser 10 m", 10.0)],
                                   wbm=wbm, sea_zone=zone, rows=7) == origins


def test_terrain_origins_holes_and_cap(tmp_path, monkeypatch):
    """A region's holes of the source's own data: a large one kept as a ring, a small one dropped; at most
    FALLBACK_REGIONS_MAX regions; no neighbour: no neighbour entry."""
    h = w = 40
    z = np.full((h, w), 100.0, np.float32)
    union = np.zeros((h, w), bool)
    union[2:30, 2:30] = True
    union[8:18, 8:18] = False  # a hole of 100 px (10 000 m²): kept
    union[24:26, 24:26] = False  # a hole of 4 px (400 m²): dropped
    union[34:38, 2:8] = True  # a second region of 24 px (2400 m²): under FALLBACK_MIN_M2
    union[34:38, 20:30] = True  # a third of 40 px (4000 m²)
    np.save(tmp_path / "nmt.npy", z)
    np.save(tmp_path / "filled.npy", union)
    grid = Grid(left=500000.0, top=5500000.0, res=10.0, height=h, width=w, crs="EPSG:32633")
    area = np.ones((h, w), bool)
    run = lambda: filling.terrain_origins(str(tmp_path / "nmt.npy"), area, grid, ("Own", 1.0), None, [],  # noqa: E731
                                          [str(tmp_path / "filled.npy")], [("Coarse", 10.0)])
    origins = run()
    assert [layer["role"] for layer in origins["layers"]] == ["source", "fallback"]
    assert [len(r["rings"]) for r in origins["regions"]] == [2, 1]  # the outline and its large hole; the third
    assert origins["regions"][0]["km2"] == round((28 * 28 - 100 - 4) * 100 / 1e6, 4)
    monkeypatch.setattr(filling, "FALLBACK_REGIONS_MAX", 1)
    capped = run()
    assert len(capped["regions"]) == 1 and capped["totals"]["fallback_km2"] == origins["totals"]["fallback_km2"]


# Step 1's strips side by side (filling.imap_strips and the passes that take `threads`): every pass gives at 3
# threads the arrays, masks, counts and outlines of one thread, on grids of several strips, and each test sees
# through a spy on imap_strips that its passes ran on the threads asked for (a `threads` dropped on the way gives
# equal arrays without a pool)


def _passes(monkeypatch):
    """A spy on filling.imap_strips: the list of (the strip function's qualified name, threads, parts) of each call."""
    calls = []
    real = filling.imap_strips

    def spy(fn, parts, threads=1):
        parts = list(parts)
        calls.append((fn.__qualname__, threads, len(parts)))
        return real(fn, parts, threads)

    monkeypatch.setattr(filling, "imap_strips", spy)
    return calls


def _threaded(calls, *names):
    """Every pass of a run asked for 3 threads ran on 3 threads, and each named pass at least once, over more than
    one strip each time."""
    assert calls and all(t == 3 for _, t, _ in calls), calls
    for name in names:
        runs = [n for q, _, n in calls if q == name]
        assert runs and all(n > 1 for n in runs), (name, runs, sorted({q for q, _, _ in calls}))


def _bits(a):
    return np.asarray(a).view(np.uint32)


def test_strips_come_back_in_order(monkeypatch):
    """imap_strips yields fn's results in the parts' order whatever finishes first, on threads named strip; at one
    thread (or one part) it is the plain loop without a pool; at most threads + 1 parts are submitted before the
    first is taken; a worker's error is raised in the caller, the lowest failing part's, and the parts not started
    are not computed."""
    import threading
    import time

    def slow_first(k):  # the earlier parts finish last
        time.sleep(0.002 * (12 - k))
        return k, threading.current_thread().name

    got = list(filling.imap_strips(slow_first, range(12), 3))
    assert [k for k, _ in got] == list(range(12))
    assert all(name.startswith("strip") for _, name in got)
    with monkeypatch.context() as m:
        m.setattr(filling, "ThreadPoolExecutor", lambda *a, **k: pytest.fail("a pool at one thread"))
        assert [k for k, _ in filling.imap_strips(slow_first, range(5), 1)] == list(range(5))
        assert [k for k, _ in filling.imap_strips(slow_first, [3], 4)] == [3]
        assert list(filling.imap_strips(slow_first, [], 4)) == []
        assert [name for _, name in filling.imap_strips(slow_first, range(3))] == [threading.current_thread().name] * 3
    started = []

    def quick(k):
        started.append(k)
        return k

    parts = filling.imap_strips(quick, range(20), 2)
    assert next(parts) == 0
    time.sleep(0.2)  # the workers are idle by now: only the window was submitted
    assert len(started) <= 3
    assert list(parts) == list(range(1, 20))

    def failing(k):
        started.append(k)
        if k in (4, 9):
            raise ValueError(f"part {k}")
        return k

    started.clear()
    with pytest.raises(ValueError, match="part 4$"):
        list(filling.imap_strips(failing, range(40), 3))
    assert len(started) < 40  # the pass stopped: the parts after the window never started


class _LazyFuture(Future):
    """A future whose part runs only when its result is asked, or when its pool ends (if not cancelled)."""

    def __init__(self, fn, part):
        super().__init__()
        self.fn, self.part = fn, part

    def run(self):
        if self.set_running_or_notify_cancel():
            try:
                self.set_result(self.fn(self.part))
            except BaseException as e:  # noqa: BLE001  (handed to the caller as a pool would)
                self.set_exception(e)

    def result(self, timeout=None):
        if not self.done():
            self.run()
        return super().result(timeout)


class _LazyPool:
    """A stand-in for ThreadPoolExecutor without threads: every part submitted and not cancelled runs at the
    latest when the pool ends (as shutdown(wait=True) runs the queued ones), so a missing cancel shows."""

    def __init__(self, *args, **kwargs):
        self.futures = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        for future in self.futures:
            if not future.done():
                future.run()

    def submit(self, fn, part):
        self.futures.append(_LazyFuture(fn, part))
        return self.futures[-1]


def test_strips_not_started_are_cancelled(monkeypatch):
    """The parts submitted and not started when a part fails, or when the consumer stops, are cancelled: none of
    them is computed after it (with threads, the queued ones; a pool without threads makes it certain)."""
    monkeypatch.setattr(filling, "ThreadPoolExecutor", _LazyPool)
    done = []

    def part(k):
        done.append(k)
        if k == 0:
            raise ValueError("part 0")
        return k

    with pytest.raises(ValueError, match="part 0$"):
        list(filling.imap_strips(part, range(10), 3))
    assert done == [0]  # 1, 2 and 3 were submitted
    done.clear()
    parts = filling.imap_strips(part, range(1, 11), 3)
    assert next(parts) == 1
    parts.close()
    assert done == [1]


def test_near_rows_the_same_on_threads(monkeypatch):
    """near_rows in strips of 4 rows (a halo of 3) at 3 threads: near() of the whole grid, as at one thread."""
    calls = _passes(monkeypatch)
    rng = np.random.default_rng(3)
    masks = (rng.random((61, 40)) < 0.02, np.zeros((61, 40), bool))
    for threads in (1, 3):
        calls.clear()
        for mask in masks:
            out = np.zeros(mask.shape, bool)
            got = filling.near_rows(lambda r0, r1: mask[r0:r1], 3.0, 1.0, out, 4, threads=threads)
            assert np.array_equal(got, filling.near(mask, 3.0, 1.0)), threads
    _threaded(calls, "near_rows.<locals>.strip")


def _gaps_case(seed=1):
    """A terrain with gaps (one at the corner, one across strips) and a filling source with gaps of its own and a
    misaligned patch (test_units' _gap_fill_case, smaller)."""
    from scipy import ndimage
    rng = np.random.default_rng(seed)
    shape = (90, 70)
    y, x = np.mgrid[:shape[0], :shape[1]]
    terrain = (300 + 40 * np.sin(x / 17) * np.cos(y / 23) + 25 * (x > 40) + rng.normal(0, 0.3, shape)).astype(np.float32)
    terrain[40:44, :] += np.linspace(0, 90, shape[1], dtype=np.float32)  # a cliff band: steep pixels
    gaps = ndimage.binary_dilation(rng.random(shape) < 0.003, iterations=3) | (rng.random(shape) < 0.01)
    gaps[:5, :9] = True
    gaps[20:50, 30:34] = True  # across many strips
    other = (terrain + 1.7 + rng.normal(0, 0.4, shape)).astype(np.float32)
    other[rng.random(shape) < 0.03] = np.nan
    other[60:70, 50:60] += 20
    return terrain, gaps, other


def _saved(tmp_path, name, array):
    np.save(tmp_path / name, array)
    return np.load(tmp_path / name, mmap_mode="r+")


def test_fill_the_same_on_threads(tmp_path, monkeypatch):
    """_fill in strips of 5 rows at 3 threads: the float32 bits and count of one thread and of the whole grid, with
    the filling source on the whole grid and on a window of it; the histogram's passes and the last collection
    of the selection over several rounds (small bins); its temporary mask gone without a collection."""
    monkeypatch.setattr(filling, "SELECT_BINS", 4)
    monkeypatch.setattr(filling, "SELECT_COLLECT", 50)
    calls = _passes(monkeypatch)
    terrain, gaps, other = _gaps_case()
    start = np.where(gaps, np.nan, terrain).astype(np.float32)
    window = (slice(10, 80), slice(5, 66))
    for name, src_other, win in (("whole", other, None), ("window", np.ascontiguousarray(other[window]), window)):
        reference = _saved(tmp_path, f"reference_{name}.npy", start)  # the whole grid at once
        on_grid = other if win is None else np.full(other.shape, np.nan, np.float32)
        if win is not None:
            on_grid[win] = other[win]
        count = filling._fill(reference, on_grid, gaps, 1.0, "test")
        gaps_mm, other_mm = _saved(tmp_path, f"gaps_{name}.npy", gaps), _saved(tmp_path, f"other_{name}.npy", src_other)
        for threads in (1, 3):
            calls.clear()
            grid = _saved(tmp_path, f"{name}_{threads}.npy", start)
            got = filling._fill(grid, other_mm, gaps_mm, 1.0, "test", rows=5, window=win, work=str(tmp_path),
                                threads=threads)
            assert got == count and np.array_equal(_bits(grid), _bits(reference)), (name, threads)
            assert not (tmp_path / "both.npy").exists()
            del grid
        _threaded(calls, "_fill_rows.<locals>.slopes", "_StripChunks.counts.<locals>.part",
                  "_StripChunks.collect.<locals>.part", "_fill_rows.<locals>.rings", "_fill_rows.<locals>.fill")
        del gaps_mm, other_mm


def _water_case():
    """The sea without data, a shore given by the data, lakes without data (one across strips), one measured, gaps
    on land and the surface alone without data (test_units' test_fill_water_rows_as_before)."""
    rng = np.random.default_rng(3)
    h, w = 90, 160  # 2 m pixels: the lakes' shore buffer reaches 23 px
    z = (rng.random((h, w)) * 30 + 2).astype(np.float32)
    z[:, :12] = np.nan
    z[:, 12:15] = rng.choice([0.2, 0.9, 1.1, 1.3, 4.0], (h, 3)).astype(np.float32)
    z[5:12, 30:40] = np.nan
    z[40:70, 20:25] = np.nan
    z[80:88, 50:60] = np.nan
    z[60:62, 120:122] = np.nan
    wbm = np.zeros((h, w), np.uint8)
    wbm[:, :13] = filling.OCEAN
    for r, c in ((slice(4, 13), slice(29, 41)), (slice(39, 71), slice(19, 26)), (slice(79, 89), slice(49, 61)),
                 (slice(20, 24), slice(50, 55))):
        wbm[r, c] = filling.LAKE
    wbm[:, 150:] = 0
    zone = np.zeros((h, w), bool)
    zone[:, :18] = True
    surface = (z + 2).astype(np.float32)
    surface[:, :12] = np.nan
    surface[30:33, 100:102] = np.nan
    return z, surface, wbm, zone, Grid(500000.0, 300000.0, 2.0, h, w, "EPSG:2180")


def test_fill_water_the_same_on_threads(tmp_path, monkeypatch):
    """fill_water in strips of 7 rows at 3 threads: the terrain's and the surface's bits, the water and the bare
    masks of one thread (lakes across strips, dry strips left out), its lake mask gone without a collection."""
    calls = _passes(monkeypatch)
    z, surface, wbm, zone, grid = _water_case()
    wbm_mm, zone_mm = _saved(tmp_path, "wbm.npy", wbm), _saved(tmp_path, "zone.npy", zone)
    results = {}
    for threads in (1, 3):
        calls.clear()
        work = tmp_path / f"t{threads}"
        work.mkdir()
        np.save(work / "nmt.npy", z)
        np.save(work / "nmpt.npy", surface)
        water = filling.fill_water(str(work / "nmt.npy"), str(work / "nmpt.npy"), grid, wbm_mm, zone_mm,
                                   str(work / "water.npy"), sea_value=1.3, rows=7, bare_path=str(work / "bare.npy"),
                                   threads=threads)
        assert not (work / "lake.npy").exists()
        results[threads] = [np.load(work / n) for n in ("nmt.npy", "nmpt.npy")] + [np.load(water),
                                                                                 np.load(work / "bare.npy")]
    for a, b in zip(results[1], results[3]):
        assert a.dtype == b.dtype and np.array_equal(a.view(np.uint8), b.view(np.uint8))
    assert results[1][2].any() and results[1][3].any()
    _threaded(calls, "_fill_water_rows.<locals>.sea_strip", "_fill_water_rows.<locals>.data_strip")


def _tif(path, grid, band):
    import rasterio as rio
    from rasterio.transform import from_origin
    with rio.open(path, "w", driver="GTiff", width=band.shape[1], height=band.shape[0], count=1, dtype="float32",
                  crs=grid.crs, nodata=-9999.0, transform=from_origin(grid.left, grid.top, grid.res, grid.res)) as dst:
        dst.write(np.where(np.isnan(band), -9999.0, band).astype(np.float32), 1)
    return str(path)


def _local_source(tmp_path, grid, sid, terrain, surface=None):
    """A source of local files (a fallback or a neighbour) with this terrain and surface model."""
    import sources as src
    credit = src.Credit(f"{sid} data", f"© {sid}", "CC BY 4.0", "https://example.org")
    nmt = src.FileLayer(f"{sid} terrain", _tif(tmp_path / f"{sid}_t.tif", grid, terrain))
    nmpt = None if surface is None else src.FileLayer(f"{sid} surface", _tif(tmp_path / f"{sid}_s.tif", grid, surface))
    return src.Source(id=sid, name=f"{sid} name", description=sid, nmt=nmt, nmpt=nmpt, credits=(credit,),
                      offline=(("pl", (49.0, 52.0, 18.0, 20.0)),))


@pytest.fixture
def gaps_scene(tmp_path):
    """A grid of 100 x 100 px of 10 m: terrain at 100 m and a surface at 105 m with gaps of both, of the terrain
    alone (across strips) and of the surface alone; its 30 western columns without data (across a border)."""
    import grid as gd
    import sources as src
    grid = gd.make_grid((500000, 300000, 501000, 301000), 10, "EPSG:2180")
    y, x = np.mgrid[:grid.height, :grid.width]
    terrain = (100.0 + 3 * np.sin(x / 7) + 2 * np.cos(y / 5)).astype(np.float32)
    surface = terrain + 5.0
    terrain[:, :30] = surface[:, :30] = np.nan
    terrain[35:45, 40:50] = surface[35:45, 40:50] = np.nan
    terrain[20:70, 60:64] = np.nan
    surface[75:85, 50:80] = np.nan
    np.save(tmp_path / "nmt.npy", terrain)
    np.save(tmp_path / "nmpt.npy", surface)
    src.mosaic.used_data.clear()
    yield grid, tmp_path
    src.mosaic.used_data.clear()


def _gap_run(tmp_path, name, fill, threads):
    """fill(nmt, nmpt, work, threads) over copies of the scene's grids in their own folder; (every .npy left there
    as bytes, its result, the layers credited)."""
    import sources as src
    work = tmp_path / name
    work.mkdir()
    np.save(work / "nmt.npy", np.load(tmp_path / "nmt.npy"))
    np.save(work / "nmpt.npy", np.load(tmp_path / "nmpt.npy"))
    src.mosaic.used_data.clear()
    result = fill(str(work / "nmt.npy"), str(work / "nmpt.npy"), work, threads)
    grids = {p.name: np.load(p).tobytes() for p in sorted(work.glob("*.npy"))}
    return grids, result, [entry["layer"] for entry in src.mosaic.used_data]


def test_fill_gaps_chain_the_same_on_threads(gaps_scene, monkeypatch):
    """Two fallbacks in strips of 7 rows at 3 threads, each fallback's mosaics removed after its pair
    (remove_mosaics): the grids, the masks, the counts and the credits of one thread, and no mosaic, gap mask or
    both.npy left in the folder without a collection (every pass joined its threads before a removal)."""
    import sources as src
    grid, tmp = gaps_scene
    size = (grid.height, grid.width)
    first_terrain, first_surface = np.full(size, 130.0, np.float32), np.full(size, 140.0, np.float32)
    first_terrain[35:45, 40:50] = first_surface[35:45, 40:50] = np.nan  # left to the second fallback
    first = _local_source(tmp, grid, "first", first_terrain, first_surface)
    second = _local_source(tmp, grid, "second", np.full(size, 120.0, np.float32))
    calls = _passes(monkeypatch)

    def chain(nmt, nmpt, work, threads):
        steps = []
        _, counts = src.fill_gaps_chain(nmt, nmpt, grid, [first, second], str(tmp / "cache"), str(work / "filled.npy"),
                                        rows=7, steps=steps, remove_mosaics=True, threads=threads)
        return [(s.id, n) for s, n in counts], [os.path.basename(p) for p in steps]

    one = _gap_run(tmp, "one", chain, 1)
    calls.clear()
    three = _gap_run(tmp, "three", chain, 3)
    _threaded(calls, "_gaps_rows.<locals>.strip", "_fill_rows.<locals>.slopes", "_StripChunks.counts.<locals>.part",
              "_fill_rows.<locals>.rings", "_fill_rows.<locals>.fill", "_fill_gaps_rows.<locals>.strip")
    assert one == three
    assert sorted(one[0]) == ["filled.npy", "filled1.npy", "nmpt.npy", "nmt.npy"]  # no mosaic, gap mask, both.npy
    assert one[1][0][0][0] == "first" and one[1][0][0][1] > 0 and one[1][0][1][0] == "second" and one[1][0][1][1] > 0


def test_gap_chain_and_neighbours_as_the_whole_grid(gaps_scene, monkeypatch):
    """fill_gaps_chain (two fallbacks) and fill_from_neighbours (a neighbour across the western border) in strips
    of 7 rows (15 strips) at 1, 2, 4 and 7 threads: the terrain's and the surface's bits, the masks and the counts
    of the whole grid at once (rows None), so a halo one row short or strips overlapping by a row, which give the
    same wrong answer at every thread count, would show; every strip pass of the gap filling at that many threads."""
    import sources as src
    grid, tmp = gaps_scene
    size = (grid.height, grid.width)
    first_terrain, first_surface = np.full(size, 130.0, np.float32), np.full(size, 140.0, np.float32)
    first_terrain[35:45, 40:50] = first_surface[35:45, 40:50] = np.nan
    first = _local_source(tmp, grid, "first", first_terrain, first_surface)
    second = _local_source(tmp, grid, "second", np.full(size, 120.0, np.float32))
    west, west_surface = np.full(size, np.nan, np.float32), np.full(size, np.nan, np.float32)
    west[:, :30], west_surface[:, :30] = 120.0, 126.0
    beside = _local_source(tmp, grid, "beside", west, west_surface)
    calls = _passes(monkeypatch)
    kept = ("nmt.npy", "nmpt.npy", "filled.npy", "filled1.npy", "joined.npy", "joined0.npy")

    def both(nmt, nmpt, work, rows, threads):
        joined, near = filling.fill_from_neighbours(nmt, nmpt, grid, [beside], str(tmp / "cache"),
                                                    str(work / "joined.npy"), rows=rows, threads=threads)
        _, counts = src.fill_gaps_chain(nmt, nmpt, grid, [first, second], str(tmp / "cache"), str(work / "filled.npy"),
                                        rows=rows, threads=threads)
        return [(s.id, n) for s, n in near + counts]

    results = {}
    for rows, threads in ((None, 1), (7, 1), (7, 2), (7, 4), (7, 7)):
        calls.clear()
        grids, counts, layers = _gap_run(tmp, f"r{rows}t{threads}", lambda a, b, w, t: both(a, b, w, rows, t), threads)
        results[rows, threads] = ({name: grids[name] for name in kept if name in grids}, counts, layers)
        if threads > 1:
            asked = {t for _, t, _ in calls}
            assert asked == {threads}, calls
            for name in ("_gaps_rows.<locals>.strip", "_fill_rows.<locals>.slopes", "_fill_rows.<locals>.fill",
                         "_fill_rows.<locals>.rings", "_fill_gaps_rows.<locals>.strip"):
                assert [n for q, _, n in calls if q == name] and all(n > 1 for q, _, n in calls if q == name), name
    whole = results[None, 1]
    assert sorted(whole[0]) == sorted(kept) and all(n > 0 for _, n in whole[1]), whole[1]
    for key, got in results.items():
        assert got == whole, key


def test_fill_from_neighbours_the_same_on_threads(gaps_scene, monkeypatch):
    """Two neighbours in strips of 7 rows at 3 threads, the first failing inside its surface's fill (a strip's
    read of its mosaic raises on a worker): the grids, masks and counts of one thread, and with remove_mosaics no
    neighbour's grid left once the error is handled, the failed one's too (no thread holds a view of it)."""
    import sources as src
    grid, tmp = gaps_scene
    size = (grid.height, grid.width)
    west, west_surface = np.full(size, np.nan, np.float32), np.full(size, np.nan, np.float32)
    west[:, :30], west_surface[:, :30] = 120.0, 126.0
    broken = _local_source(tmp, grid, "broken", west, west_surface)
    after = _local_source(tmp, grid, "after", west + 1.0, west_surface + 2.0)
    real_fill, real_window = filling._fill_rows, filling._window_rows
    failed = []

    def failing_fill(target, other, gaps, res, label, *args, **kwargs):
        if "(broken name): surface" not in label:
            return real_fill(target, other, gaps, res, label, *args, **kwargs)
        reads = []

        def window_rows(*window_args):  # a read of the mosaic after the first fails (in the slopes: nothing written)
            reads.append(1)
            if len(reads) > 1:
                failed.append(__import__("threading").current_thread().name)
                raise RuntimeError("fill failed midway")
            return real_window(*window_args)
        with monkeypatch.context() as m:
            m.setattr(filling, "_window_rows", window_rows)
            return real_fill(target, other, gaps, res, label, *args, **kwargs)

    monkeypatch.setattr(filling, "_fill_rows", failing_fill)
    calls = _passes(monkeypatch)

    def neighbours(nmt, nmpt, work, threads):
        joined, counts = filling.fill_from_neighbours(nmt, nmpt, grid, [broken, after], str(tmp / "cache"),
                                                      str(work / "joined.npy"), rows=7, remove_mosaics=True,
                                                      threads=threads)
        return joined and os.path.basename(joined), [(s.id, n) for s, n in counts]

    one = _gap_run(tmp, "one", neighbours, 1)
    calls.clear()
    failed.clear()
    three = _gap_run(tmp, "three", neighbours, 3)
    _threaded(calls, "_gaps_rows.<locals>.strip", "_fill_rows.<locals>.slopes", "_fill_rows.<locals>.fill")
    assert failed and all(name.startswith("strip") for name in failed)  # at 3 threads the error came from a worker
    assert one == three
    assert one[1] == (None, [("after", 0)])  # broken failed after its terrain, after filled the surface only
    assert not [n for n in one[0] if n.startswith("border") and n.endswith(("_nmt.npy", "_nmpt.npy"))]


RUNS = ((None, 1), (7, 1), (7, 2), (7, 4), (7, 7))  # (rows, threads): the whole grid, then strips at 1-7 threads


def test_shore_and_origins_the_same_on_threads(tmp_path, monkeypatch):
    """shore_segments, terrain_origins and fill_shore_from_surface in strips of 3 to 7 rows at 1, 2, 4 and 7
    threads: the same segments, totals, layers, regions, counts and masks as on the whole grid at once (a halo one
    row short or strips overlapping by a row would differ from it at every thread count), the outlines joined in
    the strips' order in this thread."""
    calls = _passes(monkeypatch)
    terrain, surface, zone = _shore_scene()
    t, water, face = _after_filling(tmp_path, terrain, surface, zone)
    grid = _grid(terrain.shape)
    monkeypatch.setattr(filling, "SHORE_MIN_M", 0)
    shore = [filling.shore_segments(str(t), str(water), str(face), grid, rows=rows and 3, threads=k)
             for rows, k in RUNS]
    assert all(one == shore[0] for one in shore) and len(shore[0]["segments"]) == 2
    (tmp_path / "origins").mkdir()
    paths, ogrid, area, wbm, ozone = _origins_scene(tmp_path / "origins")
    origins = [filling.terrain_origins(paths["nmt"], area, ogrid, ("Own 1 m", 1.0), paths["joined"], ["Next door"],
                                       [paths["filled"], paths["filled1"]], [("Coarse 5 m", 5.0), ("Coarser 10 m", 10.0)],
                                       wbm=wbm, sea_zone=ozone, rows=rows, threads=k) for rows, k in RUNS]
    assert all(one == origins[0] for one in origins) and len(origins[0]["regions"]) == 2
    shape = (50, 70)  # test_on_a_band_of_any_shape's band: candidates in every strip
    rng = np.random.default_rng(shape[0])
    band = np.full(shape, np.nan, np.float32)
    band[: shape[0] // 3] = 30.0
    heights = rng.uniform(0.0, 40.0, shape).astype(np.float32)
    heights[: shape[0] // 3] = 30.5
    faces = []
    for k, (rows, threads) in enumerate(RUNS):
        np.save(tmp_path / f"band{k}.npy", band)
        np.save(tmp_path / f"heights{k}.npy", heights)
        out, n = filling.fill_shore_from_surface(str(tmp_path / f"band{k}.npy"), str(tmp_path / f"heights{k}.npy"),
                                                 _grid(shape), np.ones(shape, bool), str(tmp_path / f"face{k}.npy"),
                                                 rows=rows, threads=threads)
        faces.append((np.load(out), n, _bits(np.load(tmp_path / f"band{k}.npy"))))
    assert faces[0][1] > 0
    for got in faces[1:]:
        assert np.array_equal(got[0], faces[0][0]) and got[1] == faces[0][1] and np.array_equal(got[2], faces[0][2])
    threaded = [c for c in calls if c[1] != 1]
    assert {t for _, t, _ in threaded} == {2, 4, 7}, threaded
    for name in ("shore_segments.<locals>.strip", "terrain_origins.<locals>.strip", "fill_shore_from_surface.<locals>.strip"):
        assert [n for q, _, n in threaded if q == name] and all(n > 1 for q, _, n in threaded if q == name), name
