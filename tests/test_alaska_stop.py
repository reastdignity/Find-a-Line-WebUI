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
    assert "USGS" not in code and "lidar" not in code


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


# A8 point 2b: a survey that cannot be measured today: no stop, the radar model, the survey named

def test_a_survey_not_measured_today_goes_on_without_it(ak, monkeypatch, capsys):
    """Its measurement fails (its file's connection closed): on the first day, again the same day (remembered, not
    measured again) and on the second day auto takes alaska_ifsar and the reason names the survey; after the third
    failed day the survey is skipped for 28 days and the place takes alaska_ifsar with today's reason."""
    clock = [datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)]
    monkeypatch.setattr(ops, "_now_utc", lambda: clock[0])
    ak.place.server.fault(ak.file, "close", when=lambda n, r: True, plain=True)
    named = f"the centre is in US, but alaska's lidar survey {WORKUNIT} could not be read today"
    for day in (1, 2):
        assert _choose(ak) == (src.SOURCES["alaska_ifsar"], named)
        asked = len(ak.place.server.requests(ak.file))
        assert _choose(ak) == (src.SOURCES["alaska_ifsar"], named)  # the same day: remembered, not measured again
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
    named = f"the centre is in US, but alaska's lidar survey {WORKUNIT} could not be read today"
    assert _choose(ak) == (src.SOURCES["alaska_ifsar"], named)
    failed = ops.record_path(ak.cache, WORKUNIT)[:-len(".json")] + ".failed.json"
    with open(failed, encoding="utf-8") as f:
        assert json.load(f)["count"] == 0  # remembered, not counted
    assert _choose(ak) == (src.SOURCES["alaska_ifsar"], named)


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
