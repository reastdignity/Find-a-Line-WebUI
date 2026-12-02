"""Wave B-3: alaska on usa's stack, and --source auto when USGS's index cannot say whether lidar is near
(sources/choose.py: Source.stop_when_not_known; layers/stack.py and layers/tnm.py: has_data_near_why). The user's
answers (the task's inputs, section 57): 2 "Stop with a message" when an answer was not fetched, 5 the sentence, 6
"Go on without that survey" when a survey near the place cannot be measured today.

The catalogue's own stack is used, its 1 m member's listing made up (empty: USGS publishes no 1 m DEM in Alaska, or
failing) and OPR's index, WESM, the survey's files and the 1/3 arc-second DEM on the local test server
(tests/test_opr.py's Place, a place in NAD83 / UTM 13N); alaska's bbox is moved over it for --source auto, the
country is "us". No test asks an outside host."""

import csv
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pyproj import Transformer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cache  # noqa: E402
import messages  # noqa: E402
import sources as src  # noqa: E402
from http_server import Answer, only_local_hosts  # noqa: E402
from sources.indexes.cached import IndexUnavailable, Listing  # noqa: E402
from sources.layers import oprsurveys as ops  # noqa: E402
from test_opr import X0, Y0, ZONE, Place, wesm_row  # noqa: E402

# The user's sentence (section 57, answer 5), word for word
SENTENCE = "USGS's index did not answer, so it is not known whether this place has lidar data. Try again later."
WORKUNIT = "W_AK"


@pytest.fixture(autouse=True)
def _only_the_test_server():
    with only_local_hosts() as asked:
        yield
    assert not asked, f"the test asked outside hosts: {sorted(set(asked))}"


class OneMeter(Listing):
    """The 1 m DEM's index: no file (Alaska today), or failing (TNM's 504); its answers counted."""
    url = "https://local.example/dem1m"

    def __init__(self):
        self.fail, self.calls = False, 0

    def fetch(self, lat, lon):
        self.calls += 1
        if self.fail:
            raise IndexUnavailable("TNM API: 504 Server Error: Gateway Time-out (test)")
        return {"sheets": []}


def _setup(http_server, tmp_path, monkeypatch, alaska=True):
    monkeypatch.setattr(src.net, "_sleep", lambda attempt: None)
    place = Place(http_server, tmp_path, monkeypatch)
    place.wesm = [wesm_row(WORKUNIT, project="AK_2023", end="2023/06/01")]
    url = place.add_file(WORKUNIT, "a0", ZONE, X0 - 5, Y0 + 2005, 0.5, 4010, project="AK_2023")
    stack = src.SOURCES["alaska"].nmt
    one_m, opr = stack.members
    listing = OneMeter()
    monkeypatch.setattr(one_m.index, "listing", listing)
    monkeypatch.setattr(opr.index.listing, "url", place.server.url("/api/v1/products"))
    for layer in (one_m, opr):  # the catalogue's objects keep listings per grid for the process, not per cache
        monkeypatch.setattr(layer.index, "_listed", {})
    if alaska:  # --source auto takes alaska at the test's place; else usa (the place lies in the conterminous USA)
        monkeypatch.setattr(src.SOURCES["alaska"], "bbox", (-90.0, 90.0, -180.0, 180.0))
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "us")
    lon, lat = Transformer.from_crs(ZONE, "EPSG:4326", always_xy=True).transform(X0 + 1000, Y0 + 1000)
    data = tmp_path / "data"
    cache.check_layout(str(data / "cache"))  # a new cache, marked (LAYOUT) as a search marks it
    return SimpleNamespace(place=place, listing=listing, lat=lat, lon=lon, data=str(data), cache=str(data / "cache"),
                           stack=stack, one_m=one_m, opr=opr, file="/" + url.split("/", 3)[3])


@pytest.fixture
def ak(http_server, tmp_path, monkeypatch):
    return _setup(http_server, tmp_path, monkeypatch)


@pytest.fixture
def conus(http_server, tmp_path, monkeypatch):
    return _setup(http_server, tmp_path, monkeypatch, alaska=False)


def _tiffs(cache_dir):
    return [os.path.join(d, f) for d, _, files in os.walk(cache_dir) for f in files if f.endswith(".tif")]


def _choose(p, name="auto"):
    return src.choose_source(name, p.lat, p.lon, p.cache)


def _refused(p):
    with pytest.raises(messages.UserError) as refused:
        _choose(p)
    return refused.value


# The failures, each as the code meets it (a route of the test server, or the call that raises)

def _fail(kind, p, monkeypatch):
    if kind == "1m":
        p.listing.fail = True
    elif kind == "opr":
        p.place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(504, b"Gateway Time-out", {})))
    elif kind == "wesm":
        p.place.server.routes.insert(0, ("/wesm.csv", lambda request: Answer(503, b"down", {})))
    elif kind == "wesm-lock":  # ensure_wesm's own text when the lock is not got (WESM_LOCK_WAIT_S)
        def locked(cache_dir, top=ops.OPR_TOP):
            raise IndexUnavailable("another process is fetching USGS's table of surveys (WESM)")
        monkeypatch.setattr(ops, "ensure_wesm", locked)
    else:  # what WESM's fetch or read raises besides IndexUnavailable: the lock file, the cache index, the table
        error = {"wesm-oserror": PermissionError("lock file"), "wesm-sqlite": sqlite3.OperationalError("locked"),
                 "wesm-csv": csv.Error("line contains NUL")}[kind]

        def broken(*args, **kwargs):
            raise error
        monkeypatch.setattr(ops, "table", broken)


# The request errors versions.has_data_near turns into None (IndexUnavailable is a requests.RequestException): the stop
FAILURES = ["1m", "opr", "wesm", "wesm-lock"]
# Local faults (no request error): they raise as before, for alaska as for usa (the planner's decision, fix round 1)
LOCAL_FAULTS = {"wesm-oserror": PermissionError, "wesm-sqlite": sqlite3.OperationalError, "wesm-csv": csv.Error}


# A8 point 1

def test_alaska_and_usa_share_the_stack_and_choose_by_it(monkeypatch, tmp_path):
    """alaska and usa hold the one stack; at an Alaskan place the 1 m DEM saying False and OPR True keep alaska, both
    False take alaska_ifsar with today's reason. No request (the members' answers patched)."""
    assert src.SOURCES["alaska"].nmt is src.SOURCES["usa"].nmt
    assert isinstance(src.SOURCES["alaska"].nmt, src.Stack)
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "us")
    answers = {}
    monkeypatch.setattr(src.USGS_1M, "has_data_near", lambda lat, lon, cache_dir: answers["1m"])
    monkeypatch.setattr(src.catalogue.usa.USGS_OPR, "has_data_near", lambda lat, lon, cache_dir: answers["opr"])
    answers.update({"1m": False, "opr": True})
    assert src.choose_source("auto", 58.3093, -134.389, str(tmp_path)) == (src.SOURCES["alaska"], "the centre is in US")
    answers.update({"1m": False, "opr": False})
    source, reason = src.choose_source("auto", 58.3093, -134.389, str(tmp_path))
    assert source.id == "alaska_ifsar" and reason == "the centre is in US, but alaska has no terrain data near it"
    answers.update({"1m": True, "opr": "never asked"})  # the day USGS publishes a 1 m DEM in Alaska: it wins
    assert src.choose_source("auto", 58.3093, -134.389, str(tmp_path))[0].id == "alaska"


def test_the_stop_is_alaskas_own_text():
    """The stop's code is a field of the source (alaska only), its text the user's sentence in the catalogue, word
    for word, with no reading of its own for the public site; choose.py names no provider."""
    stops = {sid: s.stop_when_not_known for sid, s in src.SOURCES.items() if s.stop_when_not_known}
    assert stops == {"alaska": "lidar_not_known"}
    texts = messages.catalogue()
    assert texts["error.lidar_not_known"] == SENTENCE and "error.lidar_not_known_public" not in texts
    for code in stops.values():
        assert f"error.{code}" in texts
    assert src.SOURCES["alaska"].instead_without_data == "alaska_ifsar"
    with open(src.choose.__file__, encoding="utf-8") as f:
        code = f.read()
    assert "USGS" not in code  # the sentences are the catalogue's (locales/en.json)


# A8 point 2: an answer not fetched stops the search, a later search runs

@pytest.mark.parametrize("kind", FAILURES)
def test_an_answer_not_fetched_stops_auto(ak, monkeypatch, kind):
    """The 1 m DEM's answer, OPR's, WESM (not fetched, or its lock not got) not had, each a request error that
    versions.has_data_near turns into None: --source auto stops with the user's sentence (the code lidar_not_known, the same text on the page),
    before any data is downloaded; plan_search turns it into a SearchError of that code; with the index answering
    again the same place takes alaska (OPR's survey within 2 km)."""
    with monkeypatch.context() as failing:
        _fail(kind, ak, failing)
        refused = _refused(ak)
        assert str(refused) == SENTENCE and refused.code == "lidar_not_known" and refused.params == {}
        assert refused.detail() == {"message": SENTENCE, "code": "lidar_not_known", "params": {}}
        assert refused.detail(public=True)["message"] == SENTENCE
        import search
        paths = search.Paths(ak.data, os.path.join(ak.data, "work"))
        with pytest.raises(search.SearchError) as stopped:
            search.plan_search(search.SearchParams(lat=ak.lat, lon=ak.lon, radius=200), paths, lambda kind, text: None,
                               reach=True)
        assert str(stopped.value) == SENTENCE and stopped.value.code == "lidar_not_known"
        assert stopped.value.web_text() == SENTENCE
        assert not _tiffs(ak.cache)  # nothing downloaded
        assert not [r for r in ak.place.server.log if "/OPR/" in r.path]  # no file of the survey read
    if kind in ("opr", "wesm"):
        ak.place.server.routes.pop(0)
    ak.listing.fail = False
    assert _choose(ak) == (src.SOURCES["alaska"], "the centre is in US")


def test_a_place_whose_answers_are_cached_asks_nothing(ak, monkeypatch):
    """The user's "cached places not affected": once the place's answers (the 1 m DEM's, OPR's, WESM, the survey's
    record) are cached, the index failing changes nothing: alaska, no request, no stop."""
    assert _choose(ak) == (src.SOURCES["alaska"], "the centre is in US")
    asked, calls = len(ak.place.server.log), ak.listing.calls
    for kind in ("1m", "opr", "wesm"):
        _fail(kind, ak, monkeypatch)
    assert _choose(ak) == (src.SOURCES["alaska"], "the centre is in US")
    assert len(ak.place.server.log) == asked and ak.listing.calls == calls


@pytest.mark.parametrize("kind", sorted(LOCAL_FAULTS))
@pytest.mark.parametrize("where", ["ak", "conus"])
def test_a_local_fault_raises_as_before(http_server, tmp_path, monkeypatch, kind, where):
    """A fault of this machine while the table of surveys is read (the lock file, the cache index, the table) is no
    "not known": it raises the same exception from the source choice for alaska (auto) and for usa, as before the
    wave; never the user's sentence."""
    p = _setup(http_server, tmp_path, monkeypatch, alaska=where == "ak")
    _fail(kind, p, monkeypatch)
    with pytest.raises(LOCAL_FAULTS[kind]):
        _choose(p)


# Fix round 2, item 1: a fault of this machine inside a survey's record (its lock, its write) raises, never names the survey

def _record_fault(kind, monkeypatch):
    """The record's write failing for a full disk, its lock denied, or its lock not got in time (the code review's three
    cases of round 2: what oprsurveys.survey_record meets besides a failed measurement)."""
    import contextlib
    if kind == "write":
        real = ops._write_json

        def write(path, value):
            if path.endswith(".json") and not path.endswith(".failed.json"):
                raise OSError(28, "No space left on device (test)")
            return real(path, value)
        monkeypatch.setattr(ops, "_write_json", write)
        return OSError
    error = (PermissionError(13, "lock file denied (test)") if kind == "lock-denied" else
             RuntimeError("the lock was not got in time (test)"))

    @contextlib.contextmanager
    def lock(cache_dir, path, *args, **kwargs):
        if "opr-surveys" in path:
            raise error
        yield
    monkeypatch.setattr(ops.net, "tile_lock", lock)
    return type(error)


@pytest.mark.parametrize("kind", ["write", "lock-denied", "lock-timeout"])
def test_a_local_fault_in_a_surveys_record_raises(http_server, tmp_path, monkeypatch, capsys, kind):
    """The record cannot be written or its lock not got: alaska's auto raises that error (as every local fault), with no
    note and no sentence; usa keeps its source as before (the reader's answer fails, SurveyNotRead, unchanged)."""
    p = _setup(http_server, tmp_path, monkeypatch, alaska=True)
    raised = _record_fault(kind, monkeypatch)
    with pytest.raises(raised, match="test"):
        _choose(p)
    monkeypatch.setattr(src.SOURCES["alaska"], "bbox", src.catalogue.usa.ALASKA_BOX)  # the place is usa's again
    assert src.SOURCES["usa"].nmt.has_data_near(p.lat, p.lon, p.cache) is None
    assert _choose(p) == (src.SOURCES["usa"], "the centre is in US")
    assert "test" not in capsys.readouterr().err


# Fix round 1 part 2: "Cached lidar keeps lidar" (the user's answer 1 of section 59) and the warning (answer 2)

SURVEY_WARNING = ("USGS's lidar survey W_AK could not be read today, so this search uses the 5 m radar model. Try "
                  "again tomorrow for lidar.")
# The reason lines carry the failed measurement's short cause in brackets after "today" (fix round 2)
KEPT_HEAD = "the centre is in US; alaska's lidar survey W_AK could not be read today"
KEPT_TAIL = ", so the lidar blocks already in the cache are used"
NAMED = "the centre is in US, but alaska's lidar survey W_AK could not be read today"
FAILED = "the survey's files could not be read (test)"  # make_record's failure in these tests
REMEMBERED = " (its measurement failed at "  # the remembered failure's cause begins so


def _named(reason, cause=None) -> bool:
    """The radar model's reason naming the survey, with a cause (that one, when given)."""
    return reason == f"{NAMED} ({cause})" if cause else reason.startswith(NAMED + " (") and reason.endswith(")")


def _kept(reason) -> bool:
    """The reason of a place kept on its cached lidar, naming the survey and a cause."""
    return reason.startswith(KEPT_HEAD + " (") and reason.endswith(KEPT_TAIL)


def _cache_blocks_then_fail(p, monkeypatch, bounds):
    """Cache the OPR blocks of a grid (the survey read), then the failing day: the survey's record gone (as a RULE change
    or a changed WESM row makes it measured again) and its measurement failing."""
    from grid import make_grid
    p.opr.download(make_grid(bounds, 1.0, ZONE), p.cache, None, "usa_opr")
    os.remove(ops.record_path(p.cache, WORKUNIT))

    def failing(*args, **kwargs):
        raise RuntimeError("the survey's files could not be read (test)")
    monkeypatch.setattr(ops, "make_record", failing)


def _at(x, y):
    lon, lat = Transformer.from_crs(ZONE, "EPSG:4326", always_xy=True).transform(x, y)
    return lat, lon


def test_cached_lidar_within_2_km_keeps_alaska(ak, monkeypatch):
    """A survey near the place cannot be measured today and an OPR block lies cached within 2 km: auto keeps alaska and
    reads it (the reason says so and names the survey; no warning); farther than 2 km: alaska_ifsar with the warning
    (blocks of 1 km: the cached block (500, 4400) spans X0..X0+1000, Y0..Y0+1000)."""
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))
    assert sorted((b.i, b.j) for b in ak.opr.cached_where(
        __import__("grid").make_grid((X0, Y0, X0 + 2000, Y0 + 2000), 1.0, ZONE), None, ak.cache)) == [(500, 4400)]
    assert ak.stack.cached_near(*_at(X0 + 500, Y0 + 2900), ak.cache)  # 1.9 km north of the block
    for (x, y), expected in (((X0 + 500, Y0 + 500), "alaska"), ((X0 + 500, Y0 + 2900), "alaska"),
                             ((X0 + 500, Y0 + 3200), "alaska_ifsar"), ((X0 - 2600, Y0 + 500), "alaska_ifsar")):
        source, reason = src.choose_source("auto", *_at(x, y), ak.cache)
        assert source.id == expected, (x - X0, y - Y0)
        if expected == "alaska":
            assert _kept(reason) and getattr(reason, "warning", None) is None and reason.notes == KEPT_NOTES, reason
        else:
            assert _named(reason) and reason.warning.web_text() == SURVEY_WARNING and reason.notes == NOTES, reason


def test_no_cached_lidar_gives_the_radar_model_and_the_warning(ak, monkeypatch):
    """No block cached (as built): alaska_ifsar, the reason naming the survey and the user's warning, a coded note
    (lidar_survey_not_read, the survey as its parameter) whose text is the same on the command line and the page."""
    def failing(*args, **kwargs):
        raise RuntimeError("the survey's files could not be read (test)")
    monkeypatch.setattr(ops, "make_record", failing)
    source, reason = _choose(ak)
    assert source.id == "alaska_ifsar" and _named(reason, FAILED) and not ak.stack.cached_near(ak.lat, ak.lon, ak.cache)
    note = reason.warning
    assert str(note) == SURVEY_WARNING and note.code == "lidar_survey_not_read" and note.params == {"survey": WORKUNIT}
    assert note.web_text() == note.web_text(public=True) == SURVEY_WARNING
    assert messages.catalogue()["error.lidar_survey_not_read"].replace("{{survey}}", WORKUNIT) == SURVEY_WARNING
    assert "error.lidar_survey_not_read_public" not in messages.catalogue()


@pytest.mark.parametrize("kind", ["1m"])
def test_usa_and_the_stop_do_not_change_with_cached_blocks(ak, monkeypatch, kind):
    """With OPR blocks cached: the 1 m DEM's answer not fetched still stops alaska (the cache does not answer for the index; OPR's answer is cached here), and
    usa keeps its source with its plain reason and no warning, as before."""
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))
    _fail(kind, ak, monkeypatch)
    assert str(_refused(ak)) == SENTENCE
    monkeypatch.setattr(src.SOURCES["alaska"], "bbox", src.catalogue.usa.ALASKA_BOX)  # the place is usa's again
    source, reason = _choose(ak)
    assert (source.id, reason, getattr(reason, "warning", None)) == ("usa", "the centre is in US", None)


def _offline_fill(monkeypatch, tmp_path, canyon: bool = False):
    """Stand-ins for what a search over the test's place would read from outside hosts: alaska_ifsar's terrain (made
    up, complete, 30 m above the truth so its share is told apart; canyon: a plateau of 300 m with a trench 60 m wide
    along X0 + 1000, so a search on it finds lines and saves a run), the 1/3 arc-second DEM's (the hills) and the water
    body mask (a file: all land)."""
    import numpy as np
    import rasterio as rio
    from rasterio.transform import from_origin
    from test_stack import LocalBlocks, LocalReader

    class Canyon(LocalReader):
        def _values(self, request):
            h, w = request.shape
            cols = np.arange(w) + 0.5
            xs = (request.transform @ (cols, np.full(w, 0.5)))[0]
            row = np.where(np.abs(xs - (X0 + 1000)) < 30, 0.0, 300.0).astype(np.float32)
            return np.repeat(row[None, :], h, axis=0)
    items = [{"name": f"f_{i}_{j}", "url": f"local://full/{i}_{j}", "crs": ZONE,
              "extent": [i * 1000, j * 1000, (i + 1) * 1000, (j + 1) * 1000], "year": 2012, "published": "2012-01-01"}
             for i in range(496, 506) for j in range(4396, 4406)]
    monkeypatch.setattr(src.SOURCES["alaska_ifsar"], "nmt", LocalBlocks(items, name="ifsar-fake", offset=30.0,
                                                                       reader=Canyon if canyon else LocalReader))
    monkeypatch.setattr(src.SOURCES["usgs10m"], "nmt", LocalBlocks(items, name="13-fake", offset=30.0))
    path = str(tmp_path / "wbm.tif")
    with rio.open(path, "w", driver="GTiff", width=1000, height=1000, count=1, dtype="uint8", crs=ZONE,
                  transform=from_origin(X0 - 4000, Y0 + 6000, 10, 10)) as dst:
        dst.write(np.zeros((1000, 1000), np.uint8), 1)

    class WaterFile(src.FileLayer):
        def tiles(self, grid):
            return []

        def files(self, grid, cache_dir):
            return [self.path]
    mask = WaterFile("Water body mask file", path)
    monkeypatch.setattr(src, "WATER_MASK", mask)
    monkeypatch.setattr(src.filling, "WATER_MASK", mask)


def _search_lines(p, lat, lon, radius, capsys):
    """findaline.py's search (the command line's path) at a point, --source auto: its printed lines and its end."""
    import findaline
    import params as pm
    import search
    try:
        findaline.main(pm.SearchParams(lat=lat, lon=lon, radius=radius, water="off", nmpt="off", ortho="never",
                                       slope_threshold=10, min_length=20, name="Test place"),  # no place lookup
                       pm.CliOptions(yes=True, no_plot=True), search.Paths(p.data, os.path.join(p.data, "work")))
        end = None
    except SystemExit as e:
        end = e.code
    return capsys.readouterr().out, end


def test_a_search_on_its_cached_blocks_on_a_failing_day(ak, monkeypatch, tmp_path, capsys):
    """The confirmation of part 2 as a test: one OPR block of four cached, the survey failing: auto keeps alaska, the
    estimate, the download and the mosaic run; the cached block gives a quarter of the land, the radar model the rest;
    no request for a block (none to the survey's files); no new warning (the coarser terrain's warning says it)."""
    _offline_fill(monkeypatch, tmp_path)
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))
    before = len([r for r in ak.place.server.log if "/OPR/" in r.path])
    out, end = _search_lines(ak, *_at(X0 + 1000, Y0 + 1000), 900, capsys)
    assert len([r for r in ak.place.server.log if "/OPR/" in r.path]) == before
    assert f"Data: USGS 3DEP (lidar, Alaska) ({KEPT_HEAD} ({FAILED}){KEPT_TAIL})" in out
    assert "Elevation data: 25.00% of the search area from USGS 3DEP (lidar source DEMs, OPR)" in out
    assert ("Terrain of the search area's land: 25.0% USGS 3DEP (lidar source DEMs, OPR), 75.0% USGS 3DEP (Alaska "
            "IfSAR 5 m)") in out
    assert "75% of the land in the search area has no USGS 3DEP (lidar, Alaska)" in out
    assert "could not be read today, so this search uses" not in out
    assert end is None or "No lines" in str(end) or "No line" in str(end), end


def test_the_warning_on_the_command_line_and_in_the_estimate(ak, monkeypatch, tmp_path, capsys):
    """No block cached, the survey failing: the command line prints the reason line and the user's warning; the form's
    estimate (the quick lane's answer, local and public) holds it as kind "warning" with its code and survey."""
    import jobs as jb
    _offline_fill(monkeypatch, tmp_path)

    def failing(*args, **kwargs):
        raise RuntimeError("the survey's files could not be read (test)")
    monkeypatch.setattr(ops, "make_record", failing)
    out, _ = _search_lines(ak, ak.lat, ak.lon, 200, capsys)
    assert f"Data: USGS 3DEP (Alaska IfSAR 5 m) ({NAMED} ({FAILED}))" in out and f"WARNING: {SURVEY_WARNING}" in out
    for public in (False, True):
        monkeypatch.setattr(jb, "PUBLIC_TEXTS", public)
        answer = jb.quick_estimate(ak.data, _request(ak))
        assert answer["source"] == "USGS 3DEP (Alaska IfSAR 5 m)"
        assert ["warning", SURVEY_WARNING, {"code": "lidar_survey_not_read", "params": {"survey": WORKUNIT}}] \
            in answer["messages"], answer["messages"]


# A8 point 2b: a survey that cannot be measured today: no stop, the radar model, the survey named

def test_a_survey_not_measured_today_goes_on_without_it(ak, monkeypatch, capsys):
    """Its measurement fails (its file's connection closed): on the first day, again the same day (remembered, not
    measured again) and on the second day auto takes alaska_ifsar and the reason names the survey; after the third
    failed day the survey is skipped for 28 days and the place takes alaska_ifsar with today's reason."""
    clock = [datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(ops, "_now_utc", lambda: clock[0])
    ak.place.server.fault(ak.file, "close", when=lambda n, r: True, plain=True)
    for day in (1, 2):
        source, reason = _choose(ak)
        assert source.id == "alaska_ifsar" and _named(reason) and REMEMBERED not in reason, reason
        asked = len(ak.place.server.requests(ak.file))
        source, reason = _choose(ak)  # the same day: remembered, not measured again
        assert source.id == "alaska_ifsar" and _named(reason) and REMEMBERED in reason, reason
        assert len(ak.place.server.requests(ak.file)) == asked
        clock[0] += timedelta(days=1, minutes=1)
    source, reason = _choose(ak)  # the third failed day: skipped for 28 days, simply not there
    assert (source.id, reason) == ("alaska_ifsar", "the centre is in US, but alaska has no terrain data near it")
    assert not ops.readable(ops.read_record(ops.record_path(ak.cache, WORKUNIT)))
    clock[0] += timedelta(days=1)
    assert _choose(ak)[0].id == "alaska_ifsar"  # within the 28 days: as any survey not read
    assert not _tiffs(ak.cache)


def test_a_survey_not_reached_offline_goes_on_without_it(ak, monkeypatch):
    """This machine offline at a survey's measurement (MeasurementNotReached, WESM's host not reached either: remembered
    for the day, not counted) is a survey not read today too: alaska_ifsar, the survey named (the scope review's N2)."""
    def unreached(*args, **kwargs):
        raise ops.MeasurementNotReached("no request of the measurement got an answer (test)")
    monkeypatch.setattr(ops, "make_record", unreached)
    monkeypatch.setattr(ops, "_wesm_host_reached", lambda: False)
    source, reason = _choose(ak)
    assert source.id == "alaska_ifsar" and _named(reason, "no request of the measurement got an answer (test)")
    failed = ops.record_path(ak.cache, WORKUNIT)[:-len(".json")] + ".failed.json"
    with open(failed, encoding="utf-8") as f:
        assert json.load(f)["count"] == 0  # remembered, not counted
    source, reason = _choose(ak)
    assert source.id == "alaska_ifsar" and _named(reason) and REMEMBERED in reason, reason


def test_the_note_of_a_survey_never_names_another_failure(ak):
    """has_data_near_why names a survey only when this call's None came from it: a note left by an earlier call is
    cleared, so OPR's answer failing afterwards stops the search."""
    ak.opr.index.not_read.workunit = "W_OLD"
    ak.place.server.routes.insert(0, ("/api/v1/products", lambda request: Answer(504, b"Gateway Time-out", {})))
    assert ak.stack.has_data_near_why(ak.lat, ak.lon, ak.cache) == (None, None)
    assert str(_refused(ak)) == SENTENCE


@pytest.mark.parametrize("one, two", [(a, b) for a in (True, False, None) for b in (True, False, None)])
def test_has_data_near_why_answers_as_has_data_near(monkeypatch, tmp_path, one, two):
    """The stack's has_data_near_why gives has_data_near's answer for every pair of its members' answers, and names
    nothing beside a True or a False."""
    stack = src.SOURCES["alaska"].nmt
    monkeypatch.setattr(src.USGS_1M, "has_data_near", lambda lat, lon, cache_dir: one)
    monkeypatch.setattr(src.catalogue.usa.USGS_OPR, "has_data_near", lambda lat, lon, cache_dir: two)
    near = stack.has_data_near(58.3, -134.4, str(tmp_path))
    assert stack.has_data_near_why(58.3, -134.4, str(tmp_path)) == (near, None)


# A8 points 3 and 4: usa keeps its source; a source named by hand never asks

@pytest.mark.parametrize("kind", ["1m", "opr", "wesm", "wesm-lock", "survey"])
def test_usa_keeps_its_source_when_not_known(conus, monkeypatch, kind):
    """usa (no stop_when_not_known) keeps its source whenever its stack's answer is None, as before: an answer not
    fetched and a survey not measured today alike."""
    assert src.SOURCES["usa"].stop_when_not_known is None and src.SOURCES["usa"].nmt is src.SOURCES["alaska"].nmt
    if kind == "survey":
        conus.place.server.fault(conus.file, "close", when=lambda n, r: True, plain=True)
    else:
        _fail(kind, conus, monkeypatch)
    assert src.SOURCES["usa"].nmt.has_data_near(conus.lat, conus.lon, conus.cache) is None
    assert _choose(conus) == (src.SOURCES["usa"], "the centre is in US")


@pytest.mark.parametrize("kind", ["1m", "opr"])
def test_alaska_named_by_hand_never_asks(ak, monkeypatch, kind):
    """--source alaska given by hand: no question to the index, no stop."""
    _fail(kind, ak, monkeypatch)
    assert _choose(ak, "alaska") == (src.SOURCES["alaska"], "--source alaska")
    assert ak.listing.calls == 0 and not [r for r in ak.place.server.log if r.path == "/api/v1/products"]


# Where the user reads the sentence: the command line, the form's estimate (the quick lane), a job's failure

def test_the_sentence_on_the_command_line(ak, capsys):
    """findaline.py's search ends with the sentence alone (sys.exit), nothing downloaded."""
    import findaline
    import params as pm
    import search
    ak.listing.fail = True
    with pytest.raises(SystemExit) as stopped:
        findaline.main(pm.SearchParams(lat=ak.lat, lon=ak.lon, radius=200), pm.CliOptions(yes=True, no_plot=True),
                       search.Paths(ak.data, os.path.join(ak.data, "work")))
    assert str(stopped.value.code) == SENTENCE
    assert not _tiffs(ak.cache)


def _in_process(monkeypatch):
    """run_phase in the test's process: what it changes here is put back after the test (test_mirror_client's)."""
    import osm
    import progress
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)


def _request(p):
    return {"params": {"source": "auto", "lat": p.lat, "lon": p.lon, "radius": 200, "water": "off", "fill_gaps": "off",
                       "nmpt": "off", "ortho": "never"}, "geometry": None}


@pytest.mark.parametrize("public", [False, True])
def test_the_quick_lane_answers_the_sentence(ak, monkeypatch, public):
    """jobs.run_quick's own error branch (the lane's process, served in the test's process until its worker is gone):
    the form's estimate gets the user's sentence with its code, on the local and the public site alike (the scope
    review's N3)."""
    import psutil
    import jobs as jb
    import servicecounts
    for name in ("PUBLIC_TEXTS", "SLOT_MEMORY", "LANE_LIMITS"):
        monkeypatch.setattr(jb, name, getattr(jb, name))
    monkeypatch.setattr(src.choose, "PUBLIC_SITE", src.choose.PUBLIC_SITE)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(psutil, "pid_exists", lambda pid: False)  # its worker gone: the lane ends after the task
    ak.listing.fail = True
    jobs = jb.Jobs(ak.data, public=public)
    task = jobs.quick_add("estimate", _request(ak))
    try:
        jb.run_quick(ak.data, "w1", 1, None, public=public)
    finally:
        servicecounts.disable()
    assert jobs.quick_take(task) == {"code": 400, "body": {"message": SENTENCE, "code": "lidar_not_known",
                                                           "params": {}}}
    assert not _tiffs(ak.cache)


def test_the_terrain_line_and_the_warning_name_alaskas_parts(tmp_path):
    """The user's preview (section 57, answer 3): a run of alaska that OPR gives 53.6 % of the land and the radar model
    the rest reads "53.6% USGS 3DEP (lidar source DEMs, OPR), 46.4% USGS 3DEP (Alaska IfSAR 5 m)" and warns "46% of
    the land in the search area has no USGS 3DEP (lidar, Alaska) or USGS 3DEP (lidar source DEMs, OPR) data; its
    heights come from USGS 3DEP (Alaska IfSAR 5 m), which is coarser." (search._terrain_sources over made-up masks:
    the 1 m DEM nothing, OPR rows 0-535 of 1000, the fallback the rest; the catalogue's own sources)."""
    import numpy as np
    import search
    from grid import make_grid
    nmt = tmp_path / "nmt.npy"
    np.save(nmt, np.full((1000, 1000), 50.0, np.float32))
    member = np.zeros((1000, 1000), bool)
    member[:536] = True
    np.save(src.mosaic.member_mask_path(str(nmt), 1), member)
    filled = ~member
    np.save(tmp_path / "f.npy", filled)
    events = []
    plan = SimpleNamespace(source=src.SOURCES["alaska"], grid=make_grid((X0, Y0, X0 + 1000, Y0 + 1000), 1.0, ZONE),
                           emit=lambda kind, text: events.append((kind, text)))
    search._terrain_sources(plan, str(nmt), np.ones((1000, 1000), bool), None, [], [str(tmp_path / "f.npy")],
                            [(src.SOURCES["alaska_ifsar"], int(filled.sum()))], None, None, None)
    assert ("info", "Terrain of the search area's land: 53.6% USGS 3DEP (lidar source DEMs, OPR), 46.4% USGS 3DEP "
                    "(Alaska IfSAR 5 m)") in events
    warnings = [str(text).split("\n")[0] for kind, text in events if kind == "warning"]
    assert warnings == ["46% of the land in the search area has no USGS 3DEP (lidar, Alaska) or USGS 3DEP (lidar "
                        "source DEMs, OPR) data; its heights come from USGS 3DEP (Alaska IfSAR 5 m), which is coarser."]


@pytest.mark.parametrize("public", [False, True])
def test_the_sentence_in_the_estimate_and_a_jobs_failure(ak, monkeypatch, public):
    """The form's estimate (jobs.quick_estimate in the quick lane, answered as its coded detail) and a job's download
    phase (jobs.run_phase: the job failed with the sentence and its code) show the user's sentence, the public site's
    as the local app's; nothing downloaded."""
    import jobs as jb
    import search
    _in_process(monkeypatch)
    ak.listing.fail = True
    with pytest.raises(search.SearchError) as stopped:
        jb.quick_estimate(ak.data, _request(ak))
    coded = messages.user_error(stopped.value)
    assert coded.detail(public=public) == {"message": SENTENCE, "code": "lidar_not_known", "params": {}}
    jobs = jb.Jobs(ak.data, public=public)
    job = jobs.add(_request(ak), "stop")
    jobs.claim("queued", "downloading", "w1")
    jb.run_phase(ak.data, job, "download", None, public)
    row = jobs.get(job)
    assert (row["status"], row["error"]) == ("failed", SENTENCE)
    assert json.loads(row["error_info"]) == {"code": "lidar_not_known", "params": {}}
    assert not _tiffs(ak.cache)


# Fix round 1 part 3: the warning stored with the run (run.json's and the head's "source_notes") and shown on the result

NOTES = [{"code": "lidar_survey_not_read", "params": {"survey": WORKUNIT}}]
KEPT_NOTES = [{"code": "lidar_survey_not_read_cached", "params": {"survey": WORKUNIT}}]  # the kept case's (fix round 2)


def _run_folder(p):
    runs = [os.path.join(p.data, "runs", name) for name in os.listdir(os.path.join(p.data, "runs"))
            if os.path.isfile(os.path.join(p.data, "runs", name, "run.json"))]
    assert len(runs) == 1, runs
    with open(os.path.join(runs[0], "run.json"), encoding="utf-8") as f:
        return runs[0], json.load(f)


def _failing_measurement(monkeypatch):
    def failing(*args, **kwargs):
        raise RuntimeError("the survey's files could not be read (test)")
    monkeypatch.setattr(ops, "make_record", failing)


def test_the_note_is_stored_with_the_run(ak, monkeypatch, tmp_path, capsys):
    """A search that switched to the radar model for a survey not read today stores the note with the run: run.json's
    and the store's head "source_notes" ([{code, params}]), kept in what leaves the machine (runs.public_meta, the
    record's without_identity: a share link's and a demo's visitor read the store's head whole)."""
    import linestore
    import runs as rn
    _offline_fill(monkeypatch, tmp_path, canyon=True)
    _failing_measurement(monkeypatch)
    out, end = _search_lines(ak, *_at(X0 + 1000, Y0 + 1000), 200, capsys)
    assert end is None, end
    assert f"Data: USGS 3DEP (Alaska IfSAR 5 m) ({NAMED} ({FAILED}))" in out and f"WARNING: {SURVEY_WARNING}" in out
    path, meta = _run_folder(ak)
    assert meta["source"]["id"] == "alaska_ifsar" and meta["source_notes"] == NOTES
    _, head = linestore.read(path, profiles=False)
    assert head["source_notes"] == NOTES
    assert rn.public_meta(meta)["source_notes"] == NOTES and rn.without_identity(head)["source_notes"] == NOTES


def test_no_note_without_a_switch(ak, monkeypatch, tmp_path, capsys):
    """A run the source choice gave no note (alaska_ifsar named by hand, the same terrain) has no key in run.json nor in
    its head, as every run saved before; map_head of such a run (an older one) writes none."""
    import linestore
    import mapping
    _offline_fill(monkeypatch, tmp_path, canyon=True)
    import findaline
    import params as pm
    import search
    findaline.main(pm.SearchParams(lat=_at(X0 + 1000, Y0 + 1000)[0], lon=_at(X0 + 1000, Y0 + 1000)[1], radius=200,
                                   source="alaska_ifsar", water="off", nmpt="off", ortho="never", name="Test place"),
                   pm.CliOptions(yes=True, no_plot=True), search.Paths(ak.data, os.path.join(ak.data, "work")))
    path, meta = _run_folder(ak)
    assert "source_notes" not in meta and "source_notes" not in linestore.read(path, profiles=False)[1]
    area = SimpleNamespace(center=(ak.lat, ak.lon), shape_wgs84=lambda: __import__("shapely.geometry").geometry.Point(
        ak.lon, ak.lat))
    assert "source_notes" not in mapping.map_head(area, os.path.join(path, "map.html"),
                                                  {k: meta[k] for k in ("id", "name", "created")}, meta["center"]["crs"])


@pytest.mark.parametrize("public", [False, True])
def test_a_jobs_run_keeps_the_note_of_its_download_phase(ak, monkeypatch, tmp_path, public):
    """A web job: the download phase chooses the source (and makes the note), the compute phase takes the source by name
    and the note from the job folder (source_notes.json, as tile_core.json): the run stores it, local and public."""
    import jobs as jb
    _offline_fill(monkeypatch, tmp_path, canyon=True)
    _failing_measurement(monkeypatch)
    _in_process(monkeypatch)
    request = _request(ak)
    request["params"].update(lat=_at(X0 + 1000, Y0 + 1000)[0], lon=_at(X0 + 1000, Y0 + 1000)[1], fill_gaps="on",
                             name="Test place")  # no place lookup
    jobs = jb.Jobs(ak.data, public=public)
    job = jobs.add(request, "note")
    jobs.claim("queued", "downloading", "w1")
    jb.run_phase(ak.data, job, "download", None, public)
    assert os.path.exists(os.path.join(jobs.folder(job), "source_notes.json"))
    jobs.claim("ready", "computing", "w1")
    jb.run_phase(ak.data, job, "compute", None, public)
    row = jobs.get(job)
    assert (row["status"], row["source"]) == ("done", "alaska_ifsar"), row["error"]
    _, meta = _run_folder(ak)
    assert meta["source_notes"] == NOTES
    warnings = [e["data"] for e in jobs.events(0, job_id=job) if e.get("kind") == "warning"]
    assert SURVEY_WARNING in warnings


# Fix round 2, part 2: the kept case's note (the user's answer 3 of section 60), stored for the result only

def test_the_kept_cases_note_is_stored_with_the_run(ak, monkeypatch, tmp_path, capsys):
    """A search that kept alaska on its cached lidar while a survey could not be read stores the note
    lidar_survey_not_read_cached (run.json, the store's head), and prints no warning of it (its reason line says it)."""
    import linestore
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))
    _offline_fill(monkeypatch, tmp_path, canyon=True)  # the uncached squares from the radar model: its trench's lines
    out, end = _search_lines(ak, *_at(X0 + 1050, Y0 + 1100), 150, capsys)  # the circle reaches into the block
    assert end is None, end
    assert f"Data: USGS 3DEP (lidar, Alaska) ({KEPT_HEAD} (" in out and "WARNING: USGS's lidar survey" not in out
    path, meta = _run_folder(ak)
    assert meta["source"]["id"] == "alaska" and meta["source_notes"] == KEPT_NOTES
    assert linestore.read(path, profiles=False)[1]["source_notes"] == KEPT_NOTES


def test_a_jobs_run_keeps_the_kept_cases_note(ak, monkeypatch, tmp_path):
    """A web job of the kept case: the download phase's note reaches the compute phase and the run (source_notes.json)."""
    import jobs as jb
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))
    _offline_fill(monkeypatch, tmp_path, canyon=True)
    _in_process(monkeypatch)
    request = _request(ak)
    request["params"].update(lat=_at(X0 + 1050, Y0 + 1100)[0], lon=_at(X0 + 1050, Y0 + 1100)[1], radius=150,
                             fill_gaps="on", name="Test place")
    jobs = jb.Jobs(ak.data)
    job = jobs.add(request, "kept")
    jobs.claim("queued", "downloading", "w1")
    jb.run_phase(ak.data, job, "download", None, False)
    jobs.claim("ready", "computing", "w1")
    jb.run_phase(ak.data, job, "compute", None, False)
    row = jobs.get(job)
    assert (row["status"], row["source"]) == ("done", "alaska"), row["error"]
    _, meta = _run_folder(ak)
    assert meta["source_notes"] == KEPT_NOTES
    assert not [e for e in jobs.events(0, job_id=job) if e.get("kind") == "warning" and "could not be read" in str(e)]


# The result's two sentences, letter for letter (the user's answers 2 and 3 of section 60, the kept one reworded in
# section 61's answer 2; the form's is SURVEY_WARNING)
RESULT_SWITCHED = ("USGS's lidar survey W_AK could not be read on the day of this search, so it ran on the 5 m radar "
                   "model (IfSAR). A later search may get lidar.")
RESULT_KEPT = ("USGS's lidar survey W_AK could not be read on the day of this search. The search used the lidar already "
               "in the cache; the rest of the area comes from the 5 m radar model (IfSAR).")


def test_the_result_sentences_letter_for_letter():
    words = messages.catalogue()
    assert words["ui.result.lidar_survey_not_read"].replace("{{survey}}", WORKUNIT) == RESULT_SWITCHED
    assert words["ui.result.lidar_survey_not_read_cached"].replace("{{survey}}", WORKUNIT) == RESULT_KEPT




# Fix rounds 3 and 4: auto in Alaska asks the search's own circle or area (the user's answer 1 of section 61, its
# shape: plan_search's area.shape_wgs84()): a lidar file's box reaching into it keeps alaska, else alaska_ifsar; no
# shape: 2 km, as before. The survey file a0 spans X0-5..X0+2000, Y0..Y0+2005 (NAD83 / UTM 13N).

PLAIN = "the centre is in US, but alaska has no terrain data near it"  # 2 km (no shape; every other source's form)
PLAIN_AREA = "the centre is in US, but alaska has no terrain data in the search's area"


def _circle(x, y, radius):
    import area as ar
    return ar.Circle(*_at(x, y), radius).shape_wgs84()


def _polygon(points):
    from shapely.geometry import Polygon
    return Polygon([tuple(reversed(_at(X0 + x, Y0 + y))) for x, y in points])


def test_a_circle_no_file_reaches_takes_the_radar_model(ak):
    """1 km east of the survey file, radius 400: no file's box reaches into the circle: alaska_ifsar with the plain
    reason of the search's area (no warning, no note); without the shape (every other caller) 2 km keeps alaska."""
    lat, lon = _at(X0 + 3000, Y0 + 1000)
    source, reason = src.choose_source("auto", lat, lon, ak.cache, shape=_circle(X0 + 3000, Y0 + 1000, 400))
    assert (source.id, reason, getattr(reason, "warning", None), getattr(reason, "notes", [])) == \
        ("alaska_ifsar", PLAIN_AREA, None, [])
    source, reason = src.choose_source("auto", lat, lon, ak.cache)
    assert (source.id, reason) == ("alaska", "the centre is in US")


def test_a_circle_a_files_box_reaches_into_keeps_alaska(ak):
    """The same centre, radius 1100: the circle reaches 100 m into the file's box: alaska."""
    source, reason = src.choose_source("auto", *_at(X0 + 3000, Y0 + 1000), ak.cache,
                                       shape=_circle(X0 + 3000, Y0 + 1000, 1100))
    assert (source.id, reason) == ("alaska", "the centre is in US")


def test_a_circles_box_corner_is_not_the_circle(ak):
    """North-east of the file's corner (X0+2000, Y0+2005), radius 400, the centre 350 m out on each axis: the
    circle's box reaches 50 m into the file's box, the circle (495 m from the corner) does not: alaska_ifsar."""
    x, y = X0 + 2350, Y0 + 2355
    source, reason = src.choose_source("auto", *_at(x, y), ak.cache, shape=_circle(x, y, 400))
    assert (source.id, reason) == ("alaska_ifsar", PLAIN_AREA)


# An L of two arms 200 m wide, outside the file (x >= 2400 or y >= 2400) though its box (x 1500..2600, y 1000..2600)
# reaches 500 m into it; moved 500 m west its upright arm (x 1900..2100) reaches 100 m into it
L_SHAPE = [(2400, 1000), (2600, 1000), (2600, 2600), (1500, 2600), (1500, 2400), (2400, 2400), (2400, 1000)]


@pytest.mark.parametrize("shift, expected", [(0, "alaska_ifsar"), (-500, "alaska")])
def test_an_area_by_its_shape(ak, shift, expected):
    """plan_search passes the area's shape, not its box: an L whose box reaches into the file and whose shape does
    not takes alaska_ifsar with the plain reason; an L whose shape reaches into it keeps alaska."""
    import params as pm
    import search
    coordinates = [[list(reversed(_at(X0 + x + shift, Y0 + y))) for x, y in L_SHAPE]]
    events = []
    plan = search.plan_search(pm.SearchParams(geometry={"type": "Polygon", "coordinates": coordinates}, water="off",
                                              nmpt="off", ortho="never", name="Test place"),
                              search.Paths(ak.data, os.path.join(ak.data, "work")),
                              lambda kind, text: events.append(str(text)))
    assert plan.source.id == expected, events
    if expected == "alaska_ifsar":
        assert any(PLAIN_AREA in e for e in events), events


def test_the_one_rule_touching_does_not_count():
    """versions.SearchShape.reached_by, the rule of a file's extent and a cached block's square: an overlap with an
    area counts; a box sharing only an edge or a corner with the shape does not, nor one in the shape's bounds that
    misses the shape (a circle's corner)."""
    from shapely.geometry import Point, box
    from sources.indexes.versions import SearchShape
    square = SearchShape(box(0.0, 0.0, 1.0, 1.0))
    assert square.reached_by("EPSG:4326", 0.5, 0.5, 2.0, 2.0)
    assert not square.reached_by("EPSG:4326", 1.0, 0.0, 2.0, 1.0)  # an edge in common
    assert not square.reached_by("EPSG:4326", 1.0, 1.0, 2.0, 2.0)  # a corner in common
    assert not square.reached_by("EPSG:4326", 1.5, 0.0, 2.0, 1.0)  # apart
    disc = SearchShape(Point(0.0, 0.0).buffer(1.0, 64))
    assert not disc.reached_by("EPSG:4326", 0.8, 0.8, 0.95, 0.95)  # in the bounds, outside the circle
    assert disc.reached_by("EPSG:4326", 0.6, 0.6, 0.95, 0.95)


def test_both_paths_ask_the_one_rule(ak, monkeypatch):
    """The listed files (has_data_near) and the cached blocks (cached_near) are both measured by reached_by: with it
    saying no, neither finds data where both do without the shape."""
    from sources.indexes.versions import SearchShape
    from grid import make_grid
    ak.opr.download(make_grid((X0 + 100, Y0 + 100, X0 + 900, Y0 + 900), 1.0, ZONE), ak.cache, None, "usa_opr")
    shape, (lat, lon) = _circle(X0 + 500, Y0 + 500, 400), _at(X0 + 500, Y0 + 500)
    assert ak.stack.has_data_near(lat, lon, ak.cache, shape=shape) and ak.stack.cached_near(lat, lon, ak.cache,
                                                                                            shape=shape)
    asked = []
    monkeypatch.setattr(SearchShape, "reached_by", lambda self, crs, *box: asked.append(crs) or False)
    assert ak.stack.has_data_near(lat, lon, ak.cache, shape=shape) is False
    assert ak.stack.cached_near(lat, lon, ak.cache, shape=shape) is False
    assert len(asked) >= 2 and set(asked) == {ZONE}, asked
    assert ak.stack.has_data_near(lat, lon, ak.cache) and ak.stack.cached_near(lat, lon, ak.cache)  # 2 km: as before


def _spy_tiles(monkeypatch):
    from sources.indexes.versions import ComposedBlocks
    asked = []
    real = ComposedBlocks._items_of

    def spy(index, cache_dir, tiles, update=None):
        asked.append(list(tiles))
        return real(index, cache_dir, tiles, update)
    monkeypatch.setattr(ComposedBlocks, "_items_of", staticmethod(spy))
    return asked


def test_a_two_part_area_asks_only_the_tiles_under_its_parts(ak, monkeypatch):
    """Two small squares two index tiles apart (one tile between them, under neither): each member asks the two
    tiles under the parts, sorted, not the third of their box."""
    import osm
    from shapely.geometry import MultiPolygon, box
    asked = _spy_tiles(monkeypatch)
    lat0 = math.floor(ak.lat / osm.TILE_DEG) * osm.TILE_DEG
    lon0 = math.floor(ak.lon / osm.TILE_DEG) * osm.TILE_DEG
    parts = MultiPolygon([box(lon0 + 0.1, lat0 + 0.1, lon0 + 0.11, lat0 + 0.11),
                          box(lon0 + 0.6, lat0 + 0.1, lon0 + 0.61, lat0 + 0.11)])
    ak.stack.has_data_near(ak.lat, ak.lon, ak.cache, shape=parts)
    under = [(lat0, lon0), (lat0, lon0 + 0.5)]
    assert len(osm.tiles(*parts.bounds)) == 3 and asked == [under, under], asked  # the 1 m DEM's, then OPR's


def test_a_shape_over_a_tile_edge_asks_both_tiles(ak, monkeypatch):
    """A shape across an index tile's edge asks the tiles on both sides (OPR's grown by its 5 m reach: no more)."""
    import osm
    from shapely.geometry import box
    asked = _spy_tiles(monkeypatch)
    edge = round(ak.lon / osm.TILE_DEG) * osm.TILE_DEG
    shape = box(edge - 0.01, ak.lat - 0.004, edge + 0.01, ak.lat + 0.004)
    ak.stack.has_data_near(ak.lat, edge, ak.cache, shape=shape)
    tiles = sorted(osm.tiles(*shape.bounds))
    assert len(tiles) == 2 and asked == [tiles, tiles], asked


def test_the_kept_case_by_the_shape(ak, monkeypatch):
    """A failing day: a block cached 1.9 km from the centre, outside the circle, does not keep alaska (the radar
    model, the warning and the note), nor one whose square only the circle's box reaches; one the circle reaches
    into does (the kept note). Without the shape: 2 km (section 59), in one call in choose.py."""
    _cache_blocks_then_fail(ak, monkeypatch, (X0 + 100, Y0 + 100, X0 + 900, Y0 + 900))  # block X0..+1000, Y0..+1000
    for x, y in ((X0 + 500, Y0 + 2900), (X0 + 1350, Y0 + 1350)):
        lat, lon = _at(x, y)
        source, reason = src.choose_source("auto", lat, lon, ak.cache, shape=_circle(x, y, 400))
        assert source.id == "alaska_ifsar" and _named(reason) and reason.warning.web_text() == SURVEY_WARNING, (x, y)
        assert reason.notes == NOTES and not ak.stack.cached_near(lat, lon, ak.cache, shape=_circle(x, y, 400))
    source, reason = src.choose_source("auto", *_at(X0 + 500, Y0 + 2900), ak.cache)  # no shape: 2 km keeps it
    assert source.id == "alaska" and _kept(reason) and reason.notes == KEPT_NOTES
    source, reason = src.choose_source("auto", *_at(X0 + 500, Y0 + 1300), ak.cache,
                                       shape=_circle(X0 + 500, Y0 + 1300, 400))
    assert source.id == "alaska" and _kept(reason) and reason.notes == KEPT_NOTES, reason


def test_the_stop_by_the_shape(ak):
    """An answer of the tiles under the shape not fetched still stops, with the user's sentence."""
    ak.listing.fail = True
    with pytest.raises(messages.UserError) as refused:
        src.choose_source("auto", *_at(X0 + 3000, Y0 + 1000), ak.cache, shape=_circle(X0 + 3000, Y0 + 1000, 400))
    assert str(refused.value) == SENTENCE


@pytest.mark.parametrize("source_id, region", [("usa", None), ("northern_ireland", "gb-nir"), ("mexico", None)])
def test_other_sources_keep_the_2_km_rule(monkeypatch, tmp_path, source_id, region):
    """Every other source with instead_without_data asks has_data_near near the centre (its own 2 km) as before, the
    shape not passed, and keeps its reason: their choice does not change. No request (the layer stands in)."""
    from shapely.geometry import box
    source = src.SOURCES[source_id]
    assert not source.data_in_extent and src.SOURCES["alaska"].data_in_extent
    calls, layer = [], source.nmt

    class Near:
        def has_data_near(self, lat, lon, cache_dir):  # no shape argument: a call with one fails
            calls.append((lat, lon))
            return False

        def __getattr__(self, name):
            return getattr(layer, name)
    monkeypatch.setattr(source, "nmt", Near())
    monkeypatch.setattr(source, "stop_when_not_known", None)
    monkeypatch.setattr(source, "bbox", (-90.0, 90.0, -180.0, 180.0))
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: source.countries[0])
    monkeypatch.setattr(src.choose, "region_codes", lambda lat, lon, cache_dir, code: (region,) if region else ())
    monkeypatch.setattr(src.choose, "_held", lambda s: None)
    monkeypatch.setattr(src.choose, "_cannot_use", lambda s, reach: None)
    for name, other in src.SOURCES.items():  # the source first of its country's
        if name != source_id and source.countries[0] in other.countries:
            monkeypatch.setattr(other, "bbox", (0.0, 0.0, 0.0, 0.0))
    chosen, reason = src.choose_source("auto", 10.0, 20.0, str(tmp_path), shape=box(19.9, 9.9, 20.1, 10.1))
    assert chosen.id == source.instead_without_data and calls == [(10.0, 20.0)], (chosen.id, reason)
    assert reason.endswith(f"but {source_id} has no terrain data near it"), reason


def test_without_a_shape_the_answers_are_as_before(ak, monkeypatch):
    """has_data_near without a shape: the 2 km rule (the stack, as every caller but plan_search asks), the shape's
    measure never asked."""
    from sources.indexes.versions import ComposedBlocks

    def never(*args, **kwargs):
        raise AssertionError("the shape's measure asked without a shape")
    monkeypatch.setattr(ComposedBlocks, "_data_under", never)
    for (x, y), near in (((X0 + 1000, Y0 + 1000), True), ((X0 + 3900, Y0 + 1000), True),
                         ((X0 + 4100, Y0 + 1000), False), ((X0 + 1000, Y0 - 1900), True), ((X0 + 1000, Y0 - 2100), False)):
        assert ak.stack.has_data_near(*_at(x, y), ak.cache) is near, (x - X0, y - Y0)
        assert ak.stack.has_data_near_why(*_at(x, y), ak.cache) == (near, None)
