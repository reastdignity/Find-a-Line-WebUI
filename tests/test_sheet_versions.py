"""NewestPerSheet: which listing of a sheet is used, which cached files its pruning deletes, and which listed names
the cache takes. Offline: a stand-in listing and download inside the process, hosts under .invalid, a made-up place."""

import json
import os
import sys

import numpy as np
import pytest
import rasterio as rio
import requests
from pyproj import Transformer
from rasterio.transform import from_origin

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cache  # noqa: E402
import sources as src  # noqa: E402
from grid import Grid, make_grid  # noqa: E402
from sources import layer as layers  # noqa: E402
from sources.indexes import versions as vs  # noqa: E402
from sources.indexes.cached import CachedIndex, Listing  # noqa: E402
from sources.layer import Fetched  # noqa: E402
from sources.layers.indexed import IndexedTiles  # noqa: E402

CRS = "EPSG:2180"
LON, EDGE = 21.4, 51.0  # a made-up place on the edge between two 0.25 degree index tiles
SOUTH, NORTH = (EDGE - 0.25, 21.25), (EDGE, 21.25)  # the two tiles' south-west corners
_x, _y = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(LON, EDGE)
X, Y = round(_x), round(_y)
EXTENT = [X - 100, Y - 100, X + 100, Y + 100]  # a 200 m sheet reaching into both index tiles
GRID = Grid(left=X - 200.0, top=Y + 200.0, res=1.0, height=400, width=400, crs=CRS)
NAME = "1000_2000_Q-1-1"
GODLO = "Q-1-1"
# A grid on the corner of four index tiles (lon 21.25, lat 51.0), and a sheet reaching into all four
_cx, _cy = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(21.25, EDGE)
CX, CY = round(_cx), round(_cy)
CORNER_EXTENT = [CX - 100, CY - 100, CX + 100, CY + 100]
CORNER_GRID = Grid(left=CX - 200.0, top=CY + 200.0, res=1.0, height=400, width=400, crs=CRS)


def item(url, year=2020, godlo=GODLO, sha256=None, res=1.0, crs=CRS, extent=None):
    d = {"year": year, "godlo": godlo, "url": url, "crs": crs, "res": res, "extent": extent or EXTENT}
    if sha256 is not None:
        d["sha256"] = sha256
    return d


class StandIn(Listing):
    """An index: per tile the items items_of(lat) gives (lat: the tile's south-west corner); with by_tile,
    items_of(lat, lon)."""
    url = "https://index.invalid/wfs"

    def __init__(self, items_of, by_tile=False):
        self.items_of, self.by_tile, self.asked = items_of, by_tile, []

    def fetch(self, lat, lon):
        self.asked.append((lat, lon))
        return {"sheets": self.items_of(lat, lon) if self.by_tile else self.items_of(lat)}


class Sheets(IndexedTiles):
    """A sheet layer over the stand-in index, its download a 200 m sheet of 1 m pixels written in the process."""
    index_crs = CRS
    rewrites = False

    def __init__(self, listing, sizes=None):
        super().__init__("Stand-in sheets", listing.url, "sv", "sv/dem", 1.0, 1e5)
        self.index = CachedIndex(self.description, listing, vs.NewestPerSheet(self.folder, CRS, 1.0, sizes), "sv", "sv")
        self.downloads = 0

    def tile_url(self, tile):
        return None

    def download_tile(self, tile, path):
        self.downloads += 1
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with rio.open(path, "w", driver="GTiff", width=200, height=200, count=1, dtype="float32", crs=CRS,
                      transform=from_origin(EXTENT[0], EXTENT[3], 1.0, 1.0), nodata=float("nan")) as out:
            out.write(np.full((1, 200, 200), 300.0, np.float32))
        return Fetched(os.path.getsize(path), tile.url)


def _clock(monkeypatch):
    """cache.now_iso stood in by a clock the test moves (the time an answer is recorded as asked): [day, hour] of
    January 2026, UTC."""
    now = [1, 0]
    monkeypatch.setattr(cache, "now_iso", lambda ago=0: f"2026-01-{now[0]:02d}T{now[1]:02d}:00:00+00:00")
    return now


# The pruning


def _write(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x")


def test_prune_keeps_the_file_of_every_given_sheet(tmp_path):
    """Listings of one file that differ in their URL, checksum or format are one cached file: the file of a sheet
    among the given ones stays whatever other listings of it say, and on a system that compares names without
    case (os.path.normcase) so does a listing whose name differs in case only."""
    cache_dir = str(tmp_path / "cache")
    policy = vs.NewestPerSheet("sv/dem", CRS, 1.0)
    kept = vs.Sheet(2020, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0)
    listed = {kept, vs.Sheet(2020, NAME, GODLO, f"https://b.invalid/dem/{NAME}.asc", CRS, 1.0),
              vs.Sheet(2020, NAME, GODLO, f"https://a.invalid/dem/{NAME}.xyz", CRS, 1.0),
              vs.Sheet(2020, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0, "ab" * 32)}
    if os.path.normcase("A") == "a":
        listed.add(vs.Sheet(2020, NAME.lower(), GODLO, f"https://a.invalid/dem/{NAME.lower()}.asc", CRS, 1.0))
    policy._versions[GODLO] = listed
    _write(policy.path(cache_dir, kept))
    assert policy.prune(cache_dir, [kept]) == 0
    assert os.path.exists(policy.path(cache_dir, kept))


def test_prune_deletes_each_other_survey_once(tmp_path):
    """The files of the other surveys of a cached sheet are deleted, each once and counted once, also when one
    survey is listed twice with differing listings; the given sheet's file stays."""
    cache_dir = str(tmp_path / "cache")
    policy = vs.NewestPerSheet("sv/dem", CRS, 1.0)
    kept = vs.Sheet(2022, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0)
    older = [vs.Sheet(2020, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0),
             vs.Sheet(2020, NAME, GODLO, f"https://b.invalid/dem/{NAME}.asc", CRS, 1.0),
             vs.Sheet(2021, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0)]
    policy._versions[GODLO] = {kept, *older}
    for sheet in (kept, *older):
        _write(policy.path(cache_dir, sheet))
    assert policy.prune(cache_dir, [kept]) == 2
    assert sorted(os.listdir(os.path.join(cache_dir, "sv", "dem"))) == [f"2022_{NAME}.tif"]


def test_prune_keeps_a_given_sheets_file_listed_under_another_godlo(tmp_path):
    """A given sheet's file stays when another godlo's listed versions also hold its path."""
    cache_dir = str(tmp_path / "cache")
    policy = vs.NewestPerSheet("sv/dem", CRS, 1.0)
    first = vs.Sheet(2020, NAME, GODLO, f"https://a.invalid/dem/{NAME}.asc", CRS, 1.0)
    second = vs.Sheet(2022, "7_8_Q-2", "Q-2", "https://a.invalid/dem/7_8_Q-2.asc", CRS, 1.0)
    policy._versions[GODLO] = {first}
    policy._versions["Q-2"] = {second, vs.Sheet(2020, NAME, "Q-2", f"https://b.invalid/dem/{NAME}.asc", CRS, 1.0)}
    for sheet in (first, second):
        _write(policy.path(cache_dir, sheet))
    assert policy.prune(cache_dir, [first, second]) == 0
    assert sorted(os.listdir(os.path.join(cache_dir, "sv", "dem"))) == [f"2020_{NAME}.tif", "2022_7_8_Q-2.tif"]


@pytest.mark.skipif(os.path.normcase("A") != "a", reason="names that differ in case only are one file only where "
                                                         "the system compares names without case")
@pytest.mark.parametrize("upper_first", [False, True])
def test_prune_forgets_every_spelling_of_a_deleted_file(tmp_path, upper_first):
    """Another survey listed under two names that differ in case only is one file: deleted and counted once, and the
    rows of both spellings are gone, whichever spelling the listed versions hold first."""
    cache_dir = str(tmp_path / "cache")
    policy = vs.NewestPerSheet("sv/dem", CRS, 1.0)
    kept = vs.Sheet(2022, "5_6_C", "C-1", "https://a.invalid/dem/5_6_C.asc", CRS, 1.0)
    upper = vs.Sheet(2020, "5_6_C", "C-1", "https://a.invalid/dem/5_6_C.asc", CRS, 1.0)
    lower = vs.Sheet(2020, "5_6_c", "C-1", "https://a.invalid/dem/5_6_c.asc", CRS, 1.0)
    policy._versions["C-1"] = [kept, upper, lower] if upper_first else [kept, lower, upper]
    for sheet in (kept, upper):
        _write(policy.path(cache_dir, sheet))
        cache.record(cache_dir, policy.path(cache_dir, sheet), url=sheet.url)
    assert policy.prune(cache_dir, [kept]) == 1
    assert os.listdir(os.path.join(cache_dir, "sv", "dem")) == ["2022_5_6_C.tif"]
    assert [row["path"] for row in cache.rows(cache_dir, "sv")] == ["sv/dem/2022_5_6_C.tif"]


@pytest.mark.parametrize("listing_from", [1, 10 ** 9])
def test_prune_asks_the_file_system_as_without_doubles(tmp_path, monkeypatch, listing_from):
    """A prune over a folder whose sheets are listed twice (differing URLs) asks the file system the same
    questions (os.scandir, os.path.exists) and deletes the same files as a prune over the same folder whose
    sheets are listed once: whether existing() lists the folder or asks file by file."""
    monkeypatch.setattr(vs, "LISTING_FROM", listing_from)
    cache_dir = str(tmp_path / "cache")
    rng = np.random.default_rng(5)
    single, double = vs.NewestPerSheet("sv/dem", CRS, 1.0), vs.NewestPerSheet("sv/dem", CRS, 1.0)
    tiles = []
    for g in range(40):
        years = sorted(int(y) for y in rng.choice(np.arange(2018, 2026), int(rng.integers(1, 4)), replace=False))
        sheets = [vs.Sheet(y, f"{y}0_{g}_Q-{g}", f"Q-{g}", f"https://a.invalid/{y}/{g}.asc", CRS, 1.0) for y in years]
        single._versions[f"Q-{g}"] = set(sheets)
        double._versions[f"Q-{g}"] = set(sheets) | {vs.Sheet(s.year, s.name, s.godlo, s.url.replace("a.", "b."),
                                                             CRS, 1.0) for s in sheets}
        tiles.append(sheets[-1])
        for s in sheets:
            if rng.random() < 0.7:
                _write(single.path(cache_dir, s))
    deleted = []
    monkeypatch.setattr(vs.cache, "forget", lambda c, paths: deleted.append(sorted(paths)))
    asked = []
    scandir, exists = os.scandir, os.path.exists
    monkeypatch.setattr(vs.os, "scandir", lambda p: asked.append(("scandir", p)) or scandir(p))
    monkeypatch.setattr(vs.os.path, "exists", lambda p: asked.append(("exists", p)) or exists(p))
    counts = []
    for policy in (single, double):
        asked.clear()
        n = policy.prune(cache_dir, tiles)
        counts.append((n, sorted(asked)))
    monkeypatch.setattr(vs.os, "scandir", scandir)
    monkeypatch.setattr(vs.os.path, "exists", exists)
    assert counts[0] == counts[1] and deleted[0] == deleted[1] and counts[0][0] > 5


# Which listing is used


def _index(listing, cache_dir, sizes=None):
    layer = Sheets(listing, sizes)
    layer._use(cache_dir)
    return layer


def test_a_tie_between_two_answers_takes_the_answer_asked_on_the_later_day(tmp_path, monkeypatch):
    """Two tiles' answers listing one file at two URLs: the listing of the answer asked on the later day (UTC, its
    row's checked_at) is used, whichever tile the grid meets first; answers asked on one day, also hours apart,
    count as asked together: the URL that sorts first."""
    cache_dir = str(tmp_path / "cache")
    now = _clock(monkeypatch)
    listing = StandIn(lambda lat: [item(f"https://{'south' if lat < EDGE else 'north'}.invalid/dem/{NAME}.asc")])
    assert [s.url for s in _index(listing, cache_dir).tiles(GRID)] == [f"https://north.invalid/dem/{NAME}.asc"]
    # (day, hour) of the ask, the tile asked, the host whose listing is used then
    for day, hour, tile, host in ((1, 9, SOUTH, "north"), (2, 0, SOUTH, "south"), (3, 0, NORTH, "north"),
                                  (3, 20, SOUTH, "north"), (4, 23, SOUTH, "south"), (5, 1, NORTH, "north")):
        now[:] = [day, hour]
        _index(listing, cache_dir).index.ask_again(cache_dir, *tile)
        assert [s.url for s in _index(listing, cache_dir).tiles(GRID)] == [f"https://{host}.invalid/dem/{NAME}.asc"]
    assert sorted(set(listing.asked)) == [SOUTH, NORTH]


def test_a_tie_over_four_answers_takes_the_latest_day(tmp_path, monkeypatch):
    """Four tiles' answers (a grid on the corner of four index tiles), each listing one file at its own URL: the
    listing of the answer asked on the latest day; of answers asked on that day, the URL that sorts first."""
    cache_dir = str(tmp_path / "cache")
    now = _clock(monkeypatch)
    tiles = [(EDGE - 0.25, 21.0), (EDGE - 0.25, 21.25), (EDGE, 21.0), (EDGE, 21.25)]
    host = dict(zip(tiles, "dbca"))  # the hosts' order is not the tiles'
    listing = StandIn(lambda lat, lon: [item(f"https://{host[(lat, lon)]}.invalid/dem/{NAME}.asc",
                                             extent=CORNER_EXTENT)], by_tile=True)

    def used():
        return [s.url.split(".")[0][len("https://"):] for s in _index(listing, cache_dir).tiles(CORNER_GRID)]
    assert used() == ["a"] and sorted(set(listing.asked)) == tiles
    for day, asked, wins in ((2, "c", "c"), (3, "d", "d"), (3, "b", "b"), (3, "c", "b"), (4, "d", "d"), (5, "a", "a")):
        now[:] = [day, 12]
        _index(listing, cache_dir).index.ask_again(cache_dir, *next(t for t, h in host.items() if h == asked))
        assert used() == [wins]


@pytest.mark.parametrize("at_once", [1, 3])
def test_tiles_asked_together_take_the_first_url(tmp_path, at_once):
    """Tiles asked one after another or several at once, on the real clock, each listing one file at its own URL:
    asked on one day, the URL that sorts first is used, whatever order the answers came in."""
    tiles = [(EDGE - 0.25, 21.0), (EDGE - 0.25, 21.25), (EDGE, 21.0), (EDGE, 21.25)]
    host = dict(zip(tiles, "cadb"))
    listing = StandIn(lambda lat, lon: [item(f"https://{host[(lat, lon)]}.invalid/dem/{NAME}.asc",
                                             extent=CORNER_EXTENT)], by_tile=True)
    listing.tiles_at_once = at_once
    sheets = _index(listing, str(tmp_path / "cache")).tiles(CORNER_GRID)
    assert [s.url for s in sheets] == [f"https://a.invalid/dem/{NAME}.asc"]
    assert sorted(listing.asked) == tiles


def test_two_answers_listing_both_formats_take_the_first_url(tmp_path, monkeypatch):
    """Two tiles' answers each listing a sheet as name.asc and name.xyz, asked on different days in either order:
    the answer asked last lists both, so the URL that sorts first (.asc) is used either way."""
    cache_dir = str(tmp_path / "cache")
    now = _clock(monkeypatch)
    urls = [f"https://same.invalid/dem/{NAME}.asc", f"https://same.invalid/dem/{NAME}.xyz"]
    listing = StandIn(lambda lat: [item(u) for u in (urls[::-1] if lat < EDGE else urls)])
    assert [s.url for s in _index(listing, cache_dir).tiles(GRID)] == [urls[0]]
    for tile in (NORTH, SOUTH, NORTH):
        now[0] += 1
        _index(listing, cache_dir).index.ask_again(cache_dir, *tile)
        assert [s.url for s in _index(listing, cache_dir).tiles(GRID)] == [urls[0]]


def test_answer_times_are_read_only_on_a_tie(tmp_path, monkeypatch):
    """A query reads no answer's row when no two listings tie, and on ties each answer's row at most once."""
    cache_dir = str(tmp_path / "cache")
    _clock(monkeypatch)
    read = []
    info = cache.info
    monkeypatch.setattr(vs.cache, "info", lambda c, p, *a, **k: read.append(p) or info(c, p, *a, **k))
    same = StandIn(lambda lat: [item(f"https://a.invalid/dem/{NAME}.asc"),
                                item(f"https://a.invalid/dem/2_3_R-{lat}.asc", godlo=f"R-{lat}")])
    assert len(_index(same, cache_dir).tiles(GRID)) == 3 and read == []
    host = lambda lat: "south" if lat < EDGE else "north"  # noqa: E731
    tied = StandIn(lambda lat: [item(f"https://{host(lat)}.invalid/dem/{g}_{NAME}.asc", godlo=f"{GODLO}-{g}")
                                for g in range(3)])
    assert len(_index(tied, str(tmp_path / "tied")).tiles(GRID)) == 3
    assert len(read) == 2 and len(set(read)) == 2


@pytest.mark.parametrize("reverse", [False, True])
def test_one_answer_listing_two_formats_takes_the_first_url(tmp_path, reverse):
    """One answer listing a sheet as name.asc and name.xyz: the URL that sorts first (.asc), in either order of the
    answer."""
    urls = [f"https://same.invalid/dem/{NAME}.asc", f"https://same.invalid/dem/{NAME}.xyz"]
    if reverse:
        urls = urls[::-1]
    one = StandIn(lambda lat: [item(u) for u in urls])
    assert [s.url for s in _index(one, str(tmp_path / "one")).tiles(GRID)] == [f"https://same.invalid/dem/{NAME}.asc"]


def test_two_tiles_on_one_day_take_the_first_url_either_way(tmp_path, monkeypatch):
    """Two tiles' answers recorded on one day, each listing one of two URLs of a file: the URL that sorts first,
    whichever tile lists it."""
    _clock(monkeypatch)
    urls = [f"https://same.invalid/dem/{NAME}.asc", f"https://same.invalid/dem/{NAME}.xyz"]
    for k, order in enumerate((urls, urls[::-1])):
        listing = StandIn(lambda lat, order=order: [item(order[0] if lat < EDGE else order[1])])
        assert [s.url for s in _index(listing, str(tmp_path / f"c{k}")).tiles(GRID)] == [urls[0]]


def test_a_tie_of_one_url_goes_by_the_checksum(tmp_path):
    """Listings of one URL that differ in the checksum (tiles with resolutions of their own): the one without a
    checksum first, then the checksum's order; never the answer's order."""
    url = "https://data.invalid/tiles/q_2020_7-8_1.tif"
    for k, shas in enumerate(([None, "bb" * 32, "aa" * 32], ["bb" * 32, "aa" * 32, None], ["bb" * 32, "aa" * 32])):
        listing = StandIn(lambda lat, shas=shas: [item(url, godlo="7-8", sha256=s) for s in shas])
        sheets = _index(listing, str(tmp_path / f"c{k}"), sizes={1.0: 1e5}).tiles(GRID)
        assert [s.sha256 for s in sheets] == [None if None in shas else "aa" * 32]


@pytest.mark.parametrize("reverse", [False, True])
def test_a_tie_of_one_url_and_checksum_goes_by_the_crs_then_the_resolution(tmp_path, reverse):
    """Listings of one URL and checksum that differ in the CRS: the CRS that sorts first; of one CRS too, the finer
    resolution first. In either order of the answer."""
    url = f"https://same.invalid/dem/{NAME}.asc"
    cases = (([item(url, crs="EPSG:2180"), item(url, crs="EPSG:2176")], ("EPSG:2176", 1.0)),
             ([item(url, res=1.0), item(url, res=0.5)], (CRS, 0.5)))
    for k, (listed, wanted) in enumerate(cases):
        listed = listed[::-1] if reverse else listed
        sheets = _index(StandIn(lambda lat, listed=listed: listed), str(tmp_path / f"c{k}")).tiles(GRID)
        assert [(s.crs, s.res) for s in sheets] == [wanted]


def test_an_answer_without_a_row_counts_as_asked_first(tmp_path):
    """Read from the cached answers alone (listed_cached), an answer without a row in the cache's index counts as
    asked before one that has a row: the listing of the answer with the row is used, though its URL sorts later."""
    cache_dir = str(tmp_path / "cache")
    layer = _index(StandIn(lambda lat: []), cache_dir)
    for (lat, lon), host in ((SOUTH, "a"), (NORTH, "b")):
        path = layer.index_path(cache_dir, lat, lon)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"sheets": [item(f"https://{host}.invalid/dem/{NAME}.asc")]}, f)
    cache.record(cache_dir, layer.index_path(cache_dir, *NORTH), url=StandIn.url)
    sheets, unread = layer.listed_cached(GRID, cache_dir)
    assert unread == [] and [s.url for s in sheets] == [f"https://b.invalid/dem/{NAME}.asc"]


@pytest.mark.parametrize("reverse", [False, True])
def test_update_tile_chooses_by_the_same_rule(tmp_path, reverse):
    """update_tile chooses among one answer's listings of a file by the same rule: the URL that sorts first; the
    cached file is that listing's path, so nothing is to download."""
    cache_dir = str(tmp_path / "cache")
    urls = [f"https://same.invalid/dem/{NAME}.asc", f"https://same.invalid/dem/{NAME}.xyz"]
    if reverse:
        urls = urls[::-1]
    layer = _index(StandIn(lambda lat: [item(u) for u in urls]), cache_dir)
    _write(layer.tile_path(cache_dir, vs.Sheet(2020, NAME, GODLO, urls[0], CRS, 1.0)))
    todo, keep = layer.index.update_tile(cache_dir, *SOUTH)
    assert todo == [] and [s.url for s in keep] == [f"https://same.invalid/dem/{NAME}.asc"]


# Listed names


BAD = ["a\\b", "c:d", "e\x01f", "g\x7fh", "i\nj"]


def test_listed_names_the_cache_cannot_hold_are_left_out(tmp_path, capsys):
    """A listed sheet whose file name is empty or holds a slash, a backslash, a colon or a control character is left
    out of query and update_tile with one printed line per query: another survey of its godlo with a usable name is
    used, and it never enters the listed versions."""
    cache_dir = str(tmp_path / "cache")
    good = item(f"https://n.invalid/dem/{NAME}.asc")
    other = item("https://n.invalid/dem/5_6_P-2.asc", godlo="P-2")
    bad = [item(f"https://n.invalid/dem/{name}.asc", year=2022) for name in BAD[:1]] + \
          [item(f"https://n.invalid/dem/{name}.asc", year=2022, godlo=f"B-{k}") for k, name in enumerate(BAD[1:])] + \
          [item("https://n.invalid/dem/", year=2022, godlo="B-empty")]
    layer = _index(StandIn(lambda lat: [good, other, *bad]), cache_dir)
    sheets = layer.tiles(GRID)
    assert sorted(s.name for s in sheets) == sorted([NAME, "5_6_P-2"])
    out = capsys.readouterr().out
    assert out.count("left out") == 1
    assert "Stand-in sheets: 6 listed sheets left out (their file names cannot be used in the cache)" in out
    versions = layer.index.versions
    assert sorted(s.name for v in versions._versions.values() for s in v) == sorted([NAME, "5_6_P-2"])
    _write(layer.tile_path(cache_dir, sheets[0]))
    todo, keep = layer.index.update_tile(cache_dir, *SOUTH)
    assert todo == [] and sorted(s.name for s in keep) == sorted([NAME, "5_6_P-2"])
    assert capsys.readouterr().out.count("left out") == 1


def test_tile_names_of_a_layer_with_resolutions_are_checked_alike(tmp_path, capsys):
    """With sizes a sheet's file name is the item's godlo: a godlo holding a slash or a backslash, or empty, is left
    out alike, by query and by update_tile."""
    cache_dir = str(tmp_path / "cache")
    url = "https://data.invalid/tiles/q.tif"
    listing = StandIn(lambda lat: [item(url, godlo="7-8"), item(url, godlo="7/9"), item(url, godlo=""),
                                   item(url, godlo="7\\10")])
    layer = _index(listing, cache_dir, sizes={1.0: 1e5})
    sheets = layer.tiles(GRID)
    assert [s.name for s in sheets] == ["7-8"]
    assert "Stand-in sheets: 3 listed sheets left out" in capsys.readouterr().out
    _write(layer.tile_path(cache_dir, sheets[0]))
    todo, keep = layer.index.update_tile(cache_dir, *SOUTH)
    assert todo == [] and [s.name for s in keep] == ["7-8"]
    assert capsys.readouterr().out.count("3 listed sheets left out") == 1
    assert sorted(s.name for v in layer.index.versions._versions.values() for s in v) == ["7-8"]


def test_wfs_features_with_unusable_names_are_left_out(tmp_path, monkeypatch, capsys):
    """Through a WFS feature layer's tiles(): a feature whose link's file name holds a backslash is left out, the
    feature beside it kept."""
    cache_dir = str(tmp_path / "cache")
    crs = "EPSG:25832"

    def feature(link, name, x0):
        return {"type": "Feature", "properties": {"link": link, "name": name},
                "geometry": {"type": "Polygon", "coordinates": [[[x0, 5300000], [x0 + 1000, 5300000],
                                                                 [x0 + 1000, 5301000], [x0, 5301000], [x0, 5300000]]]}}
    features = {"type": "FeatureCollection", "numberMatched": 2, "numberReturned": 2, "features": [
        feature("https://wfs.invalid/files/2010/a\\b.asc", "t-1", 600000),
        feature("https://wfs.invalid/files/2010/t-2.asc", "t-2", 600000)]}

    class Session:
        def get(self, url, **kwargs):
            r = requests.models.Response()
            r.status_code, r._content, r.url = 200, json.dumps(features).encode(), url
            r.headers["content-type"] = "application/json"
            return r
    monkeypatch.setattr(src.net, "session", lambda url=None: Session())
    layer = src.WfsFeatureTiles("Stand-in tiles", "https://wfs.invalid/wfs", "lidar:tiles", "link", "name",
                                "svwfs", "svwfs/lidar", crs, 1.0, 2010)
    layer._use(cache_dir)
    sheets = layer.tiles(make_grid((600100, 5300100, 600200, 5300200), 1.0, crs))
    assert [s.name for s in sheets] == ["t-2"]
    assert "Stand-in tiles: 1 listed sheet left out (its file name cannot be used in the cache)" in capsys.readouterr().out


# Through the download path: download_layers -> downloaded (prune) -> files


def _searches(cache_dir, items_of, sizes=None, searches=2):
    """Per search, with new layer objects on the same cache: (downloads, sheets listed, files the mosaic gets)."""
    out = []
    for _ in range(searches):
        layer = Sheets(StandIn(items_of), sizes)
        layers.download_layers([(layer, "terrain")], GRID, cache_dir)
        out.append((layer.downloads, len(layer.tiles(GRID)), len(layer.files(GRID, cache_dir))))
    return out


def test_a_sheet_listed_at_two_urls_is_downloaded_once_and_kept(tmp_path, capsys):
    """Two tiles' answers listing one sheet at two URLs (one file name). The first search starts from a cache without
    the sheet's file or row: it downloads the sheet once and keeps it; the next downloads nothing."""
    out = _searches(str(tmp_path / "cache"),
                    lambda lat: [item(f"https://{'south' if lat < EDGE else 'north'}.invalid/dem/{NAME}.asc")])
    assert out == [(1, 1, 1), (0, 1, 1)]
    assert "older surveys replaced" not in capsys.readouterr().out


def test_a_tile_listed_with_two_checksums_is_downloaded_once_and_kept(tmp_path, capsys):
    """With sizes: two tiles' answers giving one tile two checksums."""
    out = _searches(str(tmp_path / "cache"),
                    lambda lat: [item("https://data.invalid/tiles/q_2020_7-8_1.tif", godlo="7-8",
                                      sha256=("aa" if lat < EDGE else "bb") * 32)], sizes={1.0: 1e5})
    assert out == [(1, 1, 1), (0, 1, 1)]
    assert "older surveys replaced" not in capsys.readouterr().out


def test_a_sheet_listed_in_two_formats_is_downloaded_once_and_kept(tmp_path, capsys):
    """One answer listing a sheet as name.asc and name.xyz."""
    out = _searches(str(tmp_path / "cache"), lambda lat: [item(f"https://same.invalid/dem/{NAME}.asc"),
                                                          item(f"https://same.invalid/dem/{NAME}.xyz")])
    assert out == [(1, 1, 1), (0, 1, 1)]
    assert "older surveys replaced" not in capsys.readouterr().out


def test_a_sheet_listed_alike_is_downloaded_once_and_kept(tmp_path):
    """Two tiles' answers listing a sheet alike."""
    out = _searches(str(tmp_path / "cache"), lambda lat: [item(f"https://same.invalid/dem/{NAME}.asc")])
    assert out == [(1, 1, 1), (0, 1, 1)]


def test_update_keeps_a_sheet_listed_at_two_urls_and_replaces_an_older_survey(tmp_path):
    """`cache update` over each of the two tiles whose answers list a cached sheet at two URLs: the file stays and
    nothing is deleted; a newer survey listed then is downloaded and replaces the cached one (deleted: 1)."""
    cache_dir = str(tmp_path / "cache")
    newer = [False]

    def items_of(lat):
        listed = [item(f"https://{'south' if lat < EDGE else 'north'}.invalid/dem/{NAME}.asc")]
        if newer[0] and lat >= EDGE:
            listed.append(item(f"https://north.invalid/dem/3000_4000_{GODLO}.asc", year=2023))
        return listed
    assert _searches(cache_dir, items_of, searches=1) == [(1, 1, 1)]
    layer = Sheets(StandIn(items_of))
    cached = os.path.join(cache_dir, "sv", "dem", f"2020_{NAME}.tif")
    for tile in (SOUTH, NORTH, SOUTH):
        new, _, deleted = layer.update_index_tile(cache_dir, *tile)
        assert (new, deleted) == (0, 0) and os.path.exists(cached)
    newer[0] = True
    new, _, deleted = layer.update_index_tile(cache_dir, *NORTH)
    assert (new, deleted) == (1, 1) and layer.downloads == 1 and not os.path.exists(cached)
    assert os.listdir(os.path.join(cache_dir, "sv", "dem")) == [f"2023_3000_4000_{GODLO}.tif"]
