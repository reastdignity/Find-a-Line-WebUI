"""The web application (web.py): what it refuses, and a job through the queue with
real worker processes (offline: local files, any request goes to a closed port)."""

import contextlib
import json
import math
import os
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "tests", "data")
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
from held_port import HeldPort  # noqa: E402  (a test server's port, held from its pick to the server's stop)
import start_view  # noqa: E402  (the pin of the place map's first view)
import today_page  # noqa: E402  (the pin of today's page)
import messages  # noqa: E402
from jobs import Jobs, Scheduler  # noqa: E402
from settings import Limits  # noqa: E402
import web  # noqa: E402

pytest.importorskip("httpx2")
from fastapi.testclient import TestClient  # noqa: E402
from browser_hosts import edge_offline  # noqa: E402

TOKEN = "test-token"
LOCAL = "http://127.0.0.1:8765"  # the local app's own host (it refuses TestClient's "testserver")


@pytest.fixture
def client(tmp_path):
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as c:
        yield c


def test_guards(client, tmp_path):
    assert client.get("/api/schema", headers={"host": "evil.example"}).status_code == 400  # DNS rebinding
    assert client.post("/api/jobs", json={"params": {}}).status_code == 403          # no token
    headers = {"x-findaline-token": TOKEN}
    foreign = {**headers, "origin": "https://evil.example"}
    assert client.post("/api/jobs", json={"params": {}}, headers=foreign).status_code == 403
    own = {**headers, "origin": f"http://127.0.0.1:{web.PORT}"}
    assert client.post("/api/jobs", json={"params": {"lat": 50, "lon": 19}}, headers=own).status_code == 200
    for params in ({"elevation_file": "x.tif"}, {"opentopo_key": "k"}, {"area": "C:/secret.geojson"}):
        response = client.post("/api/jobs", json={"params": params}, headers=headers)
        assert response.status_code == 400, params
    (tmp_path / "cache" / "poland").mkdir(parents=True)
    (tmp_path / "cache" / "poland" / "index.sqlite").write_text("x")
    assert client.get("/cache/poland/index.sqlite").status_code == 404               # only orthophoto tiles
    page = client.get("/")
    assert TOKEN in page.text and "script-src 'self'" in page.headers["content-security-policy"]
    assert 'href="/app/favicon.svg"' in page.text and client.get("/app/favicon.svg").status_code == 200


def test_values_checked(client, tmp_path):
    """Finite values in range, the choices of the form, and a title from the validated values."""
    headers = {"x-findaline-token": TOKEN}
    point = {"lat": 50.1, "lon": 19.7}
    for params in ({"lat": 91, "lon": 19.7}, {**point, "source": "files"}, {**point, "slope_threshold": 0},
                   {**point, "ortho_detail": -1}, {**point, "name": "x" * 101}, {**point, "name": "a\nb"},
                   {"area": "coast", "within": "36.1,14.2,36.0,14.3"}, {"area": "coast", "within": "nan,1,2,3"},
                   {"area": "osm:" + "A" * 197}, {"area": "coast", "within": "osm:" + "A" * 197},
                   {"area": "osm:Gozo\u0000"}, {"area": "coast", "within": "osm:Go\nzo"}):
        response = client.post("/api/jobs", json={"params": params}, headers=headers)
        assert response.status_code == 400, params
    for text in ('{"params": {"lat": NaN, "lon": 19.7}}', '{"params": {"lat": 50, "lon": 19.7, "radius": Infinity}}'):
        response = client.post("/api/jobs", content=text, headers={**headers, "content-type": "application/json"})
        assert response.status_code == 400, text
    response = client.post("/api/jobs", json={"params": {"lat": "50.1", "lon": "19.7", "radius": 100}},
                           headers=headers)
    assert response.status_code == 200, response.text
    assert Jobs(str(tmp_path)).get(response.json()["id"])["title"] == "50.10000, 19.70000 (r 100 m)"


def test_long_area_names(client):
    """--area osm:<name> and --within have at most 200 characters (review B, poc_long_area); a job's
    title at most MAX_TITLE."""
    import params as pm
    headers = {"x-findaline-token": TOKEN}
    name = "osm:" + "A" * 196
    response = client.post("/api/jobs", json={"params": {"area": name}}, headers=headers)
    assert response.status_code == 200, response.text
    titles = [j["title"] for j in client.get("/api/jobs").json()["jobs"]]
    assert len(titles[0]) == web.MAX_TITLE and titles[0].endswith("…")
    assert web.title(pm.SearchParams(area="osm:Gozo")) == "osm:Gozo"


def test_geometry_checked(client, tmp_path):
    """A drawn or uploaded area: RFC 7946 GeoJSON within limits, valid shapes, finite coordinates in range."""
    headers = {"x-findaline-token": TOKEN}
    square = [[[19.75, 50.15], [19.76, 50.15], [19.76, 50.16], [19.75, 50.16], [19.75, 50.15]]]
    nested = {"type": "Point", "coordinates": [19.75, 50.15]}
    for _ in range(12):
        nested = {"type": "GeometryCollection", "geometries": [nested]}
    for geometry in ({"type": "LineString", "coordinates": [[19.75 + i * 1e-7, 50.15] for i in range(100_001)]},
                     nested,
                     {"type": "Polygon", "coordinates": "x"},
                     {"type": "Circle", "coordinates": [19.75, 50.15]},
                     {"type": "Point", "coordinates": [190, 50.15]},
                     {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]},  # a bow tie
                     {"type": "FeatureCollection", "features": []}):
        response = client.post("/api/jobs", json={"params": {}, "geometry": geometry}, headers=headers)
        assert response.status_code == 400, (str(geometry)[:80], response.text)
    text = '{"params": {}, "geometry": {"type": "Point", "coordinates": [NaN, 50.15]}}'
    response = client.post("/api/jobs", content=text, headers={**headers, "content-type": "application/json"})
    assert response.status_code == 400
    response = client.post("/api/jobs", json={"params": {"lat": 50.1, "lon": 19.7},
                                              "geometry": {"type": "Polygon", "coordinates": square}}, headers=headers)
    assert response.status_code == 400  # a centre and an area
    response = client.post("/api/jobs", json={"params": {"buffer": 50}, "geometry": {
        "type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "x"},
                                                   "geometry": {"type": "Polygon", "coordinates": square}}]}},
        headers=headers)
    assert response.status_code == 200, response.text
    assert Jobs(str(tmp_path)).get(response.json()["id"])["title"] == "drawn area"
    assert not os.path.exists(tmp_path / "work" / "check")
    import params as pm
    assert "--geometry" not in pm.build_parser("").format_help()  # web only


def test_drawn_area_through_the_queue(tmp_path, monkeypatch):
    """A drawn geometry computed by the workers (in tiles) gives the lines of the same shapes as an
    --area file of the command line: a polygon as it is, a point grown by the buffer."""
    import subprocess
    _offline(monkeypatch)
    geometry = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[
            [19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580], [19.7522, 50.1580], [19.7522, 50.1546]]]}},
        {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [19.7545, 50.1590]}}]}
    common = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "max_length": 150, "buffer": 60,
              "water": "off", "fill_gaps": "off", "ortho": "never"}
    (tmp_path / "web").mkdir()
    jobs = Jobs(str(tmp_path / "web"))
    job = jobs.add({"params": {**common, "tile_size": 150}, "geometry": geometry}, "drawn")
    scheduler = Scheduler(jobs)
    scheduler.start()
    try:
        deadline = time.time() + 300
        while jobs.get(job)["status"] not in ("done", "failed") and time.time() < deadline:
            time.sleep(0.5)
    finally:
        scheduler.stop()
    result = jobs.get(job)
    assert result["status"] == "done", result["error"]
    folder = tmp_path / "web" / "runs" / result["run_id"]
    meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert meta["params"]["area"]["area"] == "drawn area" and meta["area"]["spec"]["area"] == "drawn area"
    assert not os.path.exists(jobs.folder(job))  # tile_core.json and the grids are gone with the job

    path = tmp_path / "drawn.geojson"
    path.write_text(json.dumps(geometry), encoding="utf-8")
    cli = subprocess.run(
        [sys.executable, "findaline.py", "--area", str(path), "--no-plot", "--yes", "--data-dir", str(tmp_path / "cli"),
         *[a for k, v in common.items() for a in ("--" + k.replace("_", "-"), str(v))]],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=600, env=dict(os.environ))
    assert cli.returncode == 0, cli.stdout + cli.stderr
    import clip_runs
    cli_run = next((tmp_path / "cli" / "runs").glob("*/run.json")).parent
    lines = clip_runs.export_text(folder)  # the runs' lines.csv before store wave 4
    assert len(lines.splitlines()) > 10 and lines == clip_runs.export_text(cli_run)


def test_jobs_database_migrated(tmp_path):
    """A jobs.sqlite from before the schema versions keeps its jobs and gets the newest version,
    its times (the local time of the process then) in UTC; a failing step leaves a database as it was."""
    import sqlite3
    from datetime import datetime, timezone

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    db.executescript("""
        CREATE TABLE jobs (id TEXT PRIMARY KEY, created TEXT, status TEXT, request TEXT, title TEXT,
                           run_id TEXT, error TEXT, finished TEXT);
        CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT, kind TEXT, data TEXT);
        INSERT INTO jobs VALUES ('old', '2026-10-01T10:00:00', 'done', '{}', 'Old job', 'run', NULL,
                                 '2026-10-01T11:00:00');
        INSERT INTO events (job, kind, data) VALUES
            ('old', 'status', '{"status": "queued", "title": "Old job", "created": "2026-10-01T10:00:00"}'),
            ('old', 'info', '"a message"');""")
    db.close()
    jobs = Jobs(str(tmp_path))
    utc = {t: datetime.fromisoformat(t).astimezone(timezone.utc).isoformat(timespec="seconds")
           for t in ("2026-10-01T10:00:00", "2026-10-01T11:00:00")}
    old = jobs.get("old")
    assert old["title"] == "Old job" and old["created"] == utc["2026-10-01T10:00:00"]
    assert old["finished"] == utc["2026-10-01T11:00:00"] and old["created"].endswith("+00:00")
    events = [e["data"] for e in jobs.events(0)]
    assert events == [{"status": "queued", "title": "Old job", "created": utc["2026-10-01T10:00:00"]}, "a message"]
    assert cache.utc_iso(old["created"]) == old["created"] and cache.utc_iso("soon") == "soon"
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS)
    db.close()
    Jobs(str(tmp_path))  # opened again: nothing to do

    db = sqlite3.connect(tmp_path / "other.sqlite")
    with pytest.raises(sqlite3.OperationalError):
        cache.migrate(db, ["CREATE TABLE a (x); CREATE TABLE b (y)", "CREATE TABLE c (z); CREATE TABLE a (x)"])
    assert db.execute("PRAGMA user_version").fetchone()[0] == 0
    assert db.execute("SELECT name FROM sqlite_master").fetchall() == []
    assert cache.migrate(db, ["CREATE TABLE a (x); CREATE TABLE b (y)", lambda d: d.execute("CREATE TABLE c (z)")]) == 2
    assert {r[0] for r in db.execute("SELECT name FROM sqlite_master")} == {"a", "b", "c"}
    db.close()


def test_claim_is_atomic(tmp_path):
    """Workers taking jobs at the same time (each with its own connection) never take one twice,
    and take them oldest first."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = Jobs(str(tmp_path))
    added = [jobs.add({"params": {}, "geometry": None}, f"job {i}") for i in range(30)]

    def take(_):
        mine = []
        while (job := Jobs(str(tmp_path)).claim("queued", "downloading")) is not None:
            mine.append(job["id"])
        return mine
    with ThreadPoolExecutor(6) as pool:
        taken = [job for mine in pool.map(take, range(6)) for job in mine]
    assert sorted(taken) == sorted(added) and len(set(taken)) == len(added)
    assert all(jobs.get(j)["status"] == "downloading" for j in added)
    first = jobs.add({"params": {}, "geometry": None}, "first")
    jobs.add({"params": {}, "geometry": None}, "second")
    assert jobs.claim("queued", "downloading")["id"] == first
    assert jobs.claim("ready", "computing") is None


def test_schema_has_no_file_fields(client):
    names = {f["name"] for f in client.get("/api/schema").json()["fields"]}
    assert {"lat", "radius", "model", "ortho"} <= names
    assert not names & {"elevation_file", "surface_file", "slope_file", "opentopo_key"}


def _offline(monkeypatch):
    for key, value in {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}.items():
        monkeypatch.setenv(key, value)


def test_a_job_whose_id_is_taken_gets_another(tmp_path, monkeypatch):
    """Two jobs added in one second that draw the same six digits: the second draws again (before 2026-11-23 its
    insert failed with "UNIQUE constraint failed: jobs.id"; the 150 jobs of the test below met it about once in
    1 500 runs)."""
    import jobs as jb
    jobs = Jobs(str(tmp_path))
    drawn = iter(["20261123-120000-aaaaaa", "20261123-120000-aaaaaa", "20261123-120000-aaaaaa",
                  "20261123-120000-bbbbbb"])
    monkeypatch.setattr(jb, "_new_id", lambda: next(drawn))
    first = jobs.add({"params": {}}, "first")
    second = jobs.add({"params": {}}, "second")
    assert (first, second) == ("20261123-120000-aaaaaa", "20261123-120000-bbbbbb")
    assert {job["id"]: job["title"] for job in jobs.all()} == {first: "first", second: "second"}
    assert next(drawn, None) is None  # an id is drawn only until one is free


def test_status_events_in_the_order_of_the_changes(tmp_path):
    """A status change and its event are one transaction: a job set "ready" by its download process
    while the scheduler claims it for computing never gets the events "computing" before "ready"
    (the page would show "ready" while the job computes; CI on Windows, 2026-10-31)."""
    import threading
    jobs = Jobs(str(tmp_path))
    ids = [jobs.add({"params": {}}, f"job {k}") for k in range(150)]
    for job_id in ids:
        jobs.set(job_id, "downloading", when=("queued",))
    readied = threading.Event()

    def claim():
        while True:
            # Done when a claim finds nothing although every job was set "ready" before it began: with
            # readied looked at after the claim, a job set "ready" while that claim ran (the thread
            # descheduled between the two) was left unclaimed
            readied_before = readied.is_set()
            if not jobs.claim("ready", "computing", "w") and readied_before:
                return

    claimer = threading.Thread(target=claim)
    claimer.start()
    for job_id in ids:
        jobs.set(job_id, "ready", when=("downloading",))
    readied.set()
    claimer.join(timeout=60)
    assert not claimer.is_alive()
    for job_id in ids:
        statuses = [e["data"]["status"] for e in jobs.events(0, job_id) if e["kind"] == "status"]
        assert statuses == ["queued", "downloading", "ready", "computing"], (job_id, statuses)


def test_job_through_the_queue(tmp_path, monkeypatch):
    """A job (added directly: local files are refused over the web) downloads, computes
    and saves a run in worker processes; a queued job can be cancelled."""
    _offline(monkeypatch)
    jobs = Jobs(str(tmp_path))
    params = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 150, "water": "off", "fill_gaps": "off", "name": "Clip", "ortho": "never"}
    job = jobs.add({"params": params, "geometry": None}, "clip")
    other = jobs.add({"params": params, "geometry": None}, "clip again")
    scheduler = Scheduler(jobs)
    assert jobs.request_cancel(other)
    scheduler.start()
    try:
        deadline = time.time() + 300
        while jobs.get(job)["status"] not in ("done", "failed") and time.time() < deadline:
            time.sleep(0.5)
    finally:
        scheduler.stop()
    result = jobs.get(job)
    assert result["status"] == "done", result["error"]
    assert os.path.exists(tmp_path / "runs" / result["run_id"] / "map.html")
    assert not os.path.exists(jobs.folder(job))
    assert jobs.get(other)["status"] == "cancelled"
    kinds = {e["kind"] for e in jobs.events(0, job)}
    assert {"status", "info", "progress"} <= kinds
    statuses = [e["data"]["status"] for e in jobs.events(0, job) if e["kind"] == "status"]
    assert statuses == ["queued", "downloading", "ready", "computing", "done"]
    # The worker stored the area of the search, its country (offline: sources.OFFLINE_BOXES) and the
    # start times of its phases (migration 13; metrics.py)
    assert result["area_km2"] == pytest.approx(math.pi * 0.15 ** 2) and result["country"] == "pl", result
    assert result["created"] <= result["downloading_at"] <= result["computing_at"] <= result["finished"], result
    assert jobs.area(None) == {"total_km2": result["area_km2"], "searches": 1,
                               "recent": [[result["finished"], result["area_km2"]]]}
    assert jobs.get(other)["area_km2"] is None and jobs.get(other)["downloading_at"] is None  # cancelled waiting
    steps = {e["data"]["step"].split(":")[0] for e in jobs.events(0, job) if e["kind"] == "progress"} - {""}
    assert steps == {f"Step {n}/5" for n in range(1, 6)}, steps
    stages = {e["data"]["stage"] for e in jobs.events(0, job) if e["kind"] == "progress"}
    assert {"checking lines", "coordinates", "saving results"} <= stages, stages  # "saving the map": gone with
    assert "saving the map" not in stages  # store wave 4 (map.html is one small file, written in "saving results"'s step)


def test_two_jobs_computing_at_once(tmp_path, monkeypatch):
    """With two compute slots two jobs compute at the same time in their own processes and both
    save their runs; the slot's memory budget reaches the search of each phase (run_phase)."""
    import search
    from settings import Limits
    _offline(monkeypatch)
    jobs = Jobs(str(tmp_path))
    params = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 150, "water": "off", "fill_gaps": "off", "ortho": "never"}
    added = [jobs.add({"params": {**params, "name": f"Clip {i}"}, "geometry": None}, f"clip {i}") for i in range(2)]
    scheduler = Scheduler(jobs, limits=Limits(compute_slots=2, download_slots=2))
    assert scheduler.memory and scheduler.memory > 2 ** 28
    # Computing is claimed only once both jobs are downloaded, so the scheduler starts both in
    # one round: on a fast runner the small clip could otherwise finish its computing before the
    # second job was downloaded (seen in CI)
    claim = jobs.claim

    def claim_together(waiting, status, worker_id=None):
        if waiting == "ready" and any(jobs.get(job)["status"] in ("queued", "downloading") for job in added):
            return None
        return claim(waiting, status, worker_id)
    monkeypatch.setattr(jobs, "claim", claim_together)
    scheduler.start()
    try:
        for job in added:
            _wait(jobs, job, ("done", "failed", "cancelled"), 300)
    finally:
        scheduler.stop()
    assert [jobs.get(job)["status"] for job in added] == ["done", "done"], [jobs.get(j)["error"] for j in added]
    seq = {(job, e["data"]["status"]): e["seq"] for job in added for e in jobs.events(0, job) if e["kind"] == "status"}
    assert seq[(added[1], "computing")] < seq[(added[0], "done")], seq  # the second computed beside the first

    # The budget given to a phase process is the search's Plan.memory (and sizes its tiles)
    seen = []

    def plan_search(params, paths, on_event, limits=None, memory=None, **kwargs):
        seen.append(memory)
        raise ValueError("planned")
    monkeypatch.setattr(search, "plan_search", plan_search)
    # run_phase in this process: what it changes here is put back after the test (its stdout goes to the
    # job's events, its progress listener writes events into this test's jobs.sqlite)
    import osm
    import progress
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    job = jobs.add({"params": params, "geometry": None}, "budget")
    jobs.set(job, "downloading")
    import jobs as jb
    jb.run_phase(str(tmp_path), job, "download", Limits(), False, 123456789)
    assert seen == [123456789] and jobs.get(job)["status"] == "failed"


def test_held_job_computes_as_alone(tmp_path, monkeypatch):
    """A job held by the worker's shared memory budget, once it runs, gets the same `memory` argument (its slot's
    share: its tiles and its refusals) as the same search computed without a budget, and its run the same CSV
    export, byte for byte (a clip search; the second of two that do not fit together waits ready with its note
    until the first is done)."""
    import hashlib
    import types

    import clip_runs
    import search
    from settings import Limits
    _offline(monkeypatch)
    monkeypatch.setattr(search, "available_memory", lambda: 16 * 2 ** 30)
    params = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 150, "water": "off", "fill_gaps": "off", "ortho": "never", "name": "Clip"}
    slots = Limits(compute_slots=2, download_slots=2)
    room = search.compute_room(slots)
    held_limits = slots.model_copy(update={"memory_fixed_gb": 0.6 * room / 1e9, "memory_pixel_bytes": 0})

    def run_all(folder, limits, count):
        """`count` jobs of the clip through a worker with `limits`; (jobs, ids, the compute processes' memory)."""
        jobs = _jobs_in(folder)
        added = [jobs.add({"params": params, "geometry": None}, f"clip {i}") for i in range(count)]
        scheduler = Scheduler(jobs, limits=limits)
        memory = []
        spawn = scheduler.context

        def process(target=None, daemon=None, args=()):
            if len(args) == 6 and args[2] == "compute":
                memory.append(args[5])
            return spawn.Process(target=target, daemon=daemon, args=args)
        monkeypatch.setattr(scheduler, "context", types.SimpleNamespace(Process=process))
        claim = jobs.claim

        def claim_together(waiting, status, worker_id=None, **budget):  # computing once all are downloaded
            if waiting == "ready" and any(jobs.get(job)["status"] in ("queued", "downloading") for job in added):
                return None
            return claim(waiting, status, worker_id, **budget)
        monkeypatch.setattr(jobs, "claim", claim_together)
        scheduler.start()
        try:
            for job in added:
                _wait(jobs, job, ("done", "failed", "cancelled"), 300)
        finally:
            scheduler.stop()
        assert [jobs.get(j)["status"] for j in added] == ["done"] * count, [jobs.get(j)["error"] for j in added]
        return jobs, added, memory

    def csv_sha256(folder, jobs, job):
        return hashlib.sha256(clip_runs.export_text(folder / "runs" / jobs.get(job)["run_id"])).hexdigest()
    jobs, (alone,), memory = run_all(tmp_path / "alone", slots, 1)
    expected = csv_sha256(tmp_path / "alone", jobs, alone)
    jobs, (first, second), held_memory = run_all(tmp_path / "held", held_limits, 2)
    assert memory == [search.slot_memory(slots)] and held_memory == memory * 2
    assert [csv_sha256(tmp_path / "held", jobs, job) for job in (first, second)] == [expected, expected]
    status = [(e["seq"], e["data"]) for e in jobs.events(0, second) if e["kind"] == "status"]
    assert {"status": "ready", "held": {"code": "memory_wait", "params": {}}} in [d for _, d in status], status
    done = next(e["seq"] for e in jobs.events(0, first) if e["kind"] == "status" and e["data"]["status"] == "done")
    assert next(s for s, d in status if d["status"] == "computing") > done  # it waited for the first
    # The box the download phase stored (run_phase: set_search) is the whole grid's pixels in millions, the plan's
    # grid with its margin (the clip's circle: 901 x 901 at 1 m)
    from params import SearchParams
    plan = search.plan_search(SearchParams(**params), search.Paths(str(tmp_path), str(tmp_path / "plan")),
                              lambda kind, text: None)
    expected = plan.grid.width * plan.grid.height / 1e6
    assert (plan.grid.width, plan.grid.height) == (901, 901)
    assert [jobs.get(job)["box_mpx"] for job in (first, second)] == [expected, expected]


class _Ended:
    """A worker process that has ended."""
    exitcode = 0

    def is_alive(self):
        return False

    def join(self):
        pass


def test_download_process_ending_late(tmp_path):
    """A download process that exits after its job has started computing does not fail the job;
    a compute process that ends without a word does."""
    jobs = Jobs(str(tmp_path))
    job = jobs.add({"params": {}, "geometry": None}, "job")
    jobs.set(job, "computing")
    from jobs import Running
    scheduler = Scheduler(jobs)
    scheduler.running["download"].append(Running(job, _Ended(), time.time()))
    scheduler.running["compute"].append(Running(job, type("Alive", (), {"is_alive": lambda self: True})(), time.time()))
    scheduler._check()
    assert jobs.get(job)["status"] == "computing" and not scheduler.running["download"]
    scheduler.running["compute"] = [Running(job, _Ended(), time.time())]
    scheduler._check()
    assert jobs.get(job)["status"] == "failed"


class _Phase:
    """A fake process of a phase: alive until it is ended or killed (kill_tree finds no such pid)."""
    started = []

    def __init__(self, target=None, daemon=None, args=()):
        self.args, self.alive, self.exitcode, self.pid = args, False, None, 2 ** 31 - 2

    def start(self):
        self.alive = True
        _Phase.started.append(self)

    def is_alive(self):
        return self.alive

    def join(self):
        self.alive = False


def test_slots_of_the_worker(tmp_path, monkeypatch):
    """With Limits.compute_slots and download_slots the worker runs that many jobs of each phase
    at once (1 and 1 by default); cancelling one of two running jobs kills only its process, a
    phase over its time limit only its own, and each slot's process gets the slot's memory budget."""
    import jobs as jb
    import search
    from settings import Limits
    _Phase.started.clear()
    assert Limits().compute_slots == 1 and Limits().download_slots == 1 and Limits.load(True).compute_slots == 1
    monkeypatch.setenv("FINDALINE_LIMIT_COMPUTE_SLOTS", "3")
    assert Limits.load(True).compute_slots == 3
    monkeypatch.delenv("FINDALINE_LIMIT_COMPUTE_SLOTS")
    monkeypatch.setattr(search, "available_memory", lambda: 20 * 2 ** 30)
    jobs = Jobs(str(tmp_path))
    added = [jobs.add({"params": {}, "geometry": None}, f"job {i}") for i in range(5)]
    one = Scheduler(jobs)
    assert one.slots == {"download": 1, "compute": 1} and one.memory is None  # locally: as before

    scheduler = Scheduler(jobs, limits=Limits(compute_slots=2, download_slots=3, compute_seconds=60))
    assert scheduler.memory == search.slot_memory(scheduler.limits) == int(
        (20 * 2 ** 30 - search.MAX_MEASURED_PX ** 2 * search.PIXEL_BYTES - 3 * search.DOWNLOAD_PROCESS_BYTES) // 2)
    monkeypatch.setattr(scheduler, "context", type("Spawn", (), {"Process": _Phase})())
    scheduler._begin()
    try:
        scheduler._check()
        downloading = [r.job_id for r in scheduler.running["download"]]
        assert downloading == added[:3] and not scheduler.running["compute"]
        assert all(jobs.get(j)["status"] == "downloading" for j in downloading)
        assert all(p.args[2:] == ("download", scheduler.limits, False, scheduler.memory) for p in _Phase.started)
        for job in added[:3]:  # their downloads end
            jobs.set(job, "ready")
        for running in scheduler.running["download"]:
            running.process.alive = False
        scheduler._check()
        computing = [r.job_id for r in scheduler.running["compute"]]
        assert computing == added[:2] and [r.job_id for r in scheduler.running["download"]] == added[3:]
        assert jobs.get(added[2])["status"] == "ready"  # waits for a compute slot
        assert scheduler.running["compute"][0].process.args[2:] == ("compute", scheduler.limits, False,
                                                                    scheduler.memory)

        # Cancelling one of the two computing jobs: its process only, then the next one takes the slot
        first = scheduler.running["compute"][0].process
        assert jobs.request_cancel(added[0])
        scheduler._check()
        assert jobs.get(added[0])["status"] == "cancelled" and not first.alive
        assert [r.job_id for r in scheduler.running["compute"]] == [added[1], added[2]]
        assert all(r.process.alive for r in scheduler.running["compute"])

        # A phase over its time limit: only that one fails
        late = scheduler.running["compute"][0]
        scheduler.running["compute"][0] = late._replace(started=time.time() - 61)
        scheduler._check()
        assert jobs.get(added[1])["status"] == "failed" and jobs.get(added[1])["error"].startswith("time limit")
        assert jobs.get(added[2])["status"] == "computing" and not late.process.alive
        # A process that ended without a word fails its job only
        scheduler.running["download"][0].process.alive = False
        scheduler._check()
        assert jobs.get(added[3])["status"] == "failed" and jobs.get(added[4])["status"] == "downloading"
    finally:
        scheduler.stop()
    assert all(not p.alive for p in _Phase.started) and not any(scheduler.running.values())
    assert jobs.get(added[2])["status"] == "failed" and jobs.get(added[2])["error"] == jb.INTERRUPTED
    _Phase.started.clear()


def test_done_job_frees_its_compute_slot(tmp_path, monkeypatch):
    """A compute process whose job is done already (it downloads the orthophoto after "done",
    jobs.run_phase) holds no compute slot: the next job is claimed beside it. Its time limit still
    ends it, without failing the job; ended on its own, it fails nothing; stop() kills it like the
    others and the job stays done."""
    import jobs as jb
    _Phase.started.clear()
    jobs = Jobs(str(tmp_path))
    first, second, third = (jobs.add({"params": {}, "geometry": None}, f"job {i}") for i in range(3))
    for job in (first, second, third):
        jobs.set(job, "ready")
    scheduler = Scheduler(jobs, limits=Limits(compute_seconds=60))
    monkeypatch.setattr(scheduler, "context", type("Spawn", (), {"Process": _Phase})())
    scheduler._begin()
    try:
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [first]
        assert jobs.statuses([first, second, "none"]) == {first: "computing", second: "ready"}
        # The first job's process saved its run and set "done", then goes on with the orthophoto
        assert jobs.set(first, "done", when=("computing",), run_id="run-1", error=None)
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [first, second]
        lingering = scheduler.running["compute"][0]
        assert lingering.process.alive and jobs.get(third)["status"] == "ready"  # one slot, computing
        # Over the time limit: the lingering process is killed, the job stays done without an error
        scheduler.running["compute"][0] = lingering._replace(started=time.time() - 61)
        scheduler._check()
        assert not lingering.process.alive and [r.job_id for r in scheduler.running["compute"]] == [second]
        assert jobs.get(first)["status"] == "done" and jobs.get(first)["error"] is None
        statuses = [e["data"]["status"] for e in jobs.events(0, first) if e["kind"] == "status"]
        assert statuses == ["queued", "ready", "computing", "done"]
        # Ended on its own after "done": nothing written either, the slot goes to the next job
        assert jobs.set(second, "done", when=("computing",), run_id="run-2", error=None)
        scheduler.running["compute"][0].process.alive = False
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [third]
        assert jobs.get(second)["status"] == "done" and jobs.get(second)["error"] is None
        # stop() kills a lingering process too: its job stays done, a computing one is interrupted
        assert jobs.set(third, "done", when=("computing",), run_id="run-3", error=None)
        fourth = jobs.add({"params": {}, "geometry": None}, "job 4")
        jobs.set(fourth, "ready")
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [third, fourth]
    finally:
        scheduler.stop()
    assert all(not p.alive for p in _Phase.started) and not any(scheduler.running.values())
    assert jobs.get(third)["status"] == "done" and jobs.get(third)["error"] is None
    assert jobs.get(fourth)["status"] == "failed" and jobs.get(fourth)["error"] == jb.INTERRUPTED
    _Phase.started.clear()


def test_orthophoto_after_done_in_the_worker(tmp_path, monkeypatch, http_server, capsys):
    """The compute phase saves the run, writes its statistics and sets the job "done", then releases
    the lines and downloads the orthophoto for offline use: its messages and progress are events of
    the job after "done", its seconds go into job_steps, the tiles into the cache. An error of that
    step leaves the job done and its run as it is (a warning event, a line on stderr)."""
    import io
    import re
    import sqlite3

    from PIL import Image
    from http_server import Answer
    import jobs as jb
    import osm
    import progress
    import search
    import sources as src
    _offline(monkeypatch)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")  # the test server, not through the dead proxy
    # run_phase in this process: what it changes here is put back after the test
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    # The bars of a worker process (the module's defaults; a test that used progress.bars() in this
    # process left bars without a label, which StepClock does not know)
    monkeypatch.setattr(progress.progress, "download", progress._Bar("Download", 0, False))
    monkeypatch.setattr(progress.progress, "compute", progress._Bar("Compute", 1, False))
    out = io.BytesIO()
    Image.new("RGB", (256, 256), (90, 120, 80)).save(out, "JPEG")
    http_server.route("/tiles/", lambda request: Answer(200, out.getvalue(), {"Content-Type": "image/jpeg"}))
    service = src.OrthoService("Fake orthophoto", None, "", "fake/ortho/live", "Fake imagery, CC BY 4.0",
                               base_url=http_server.url("/tiles/{z}/{x}/{y}.jpg"), base_max_zoom=19)
    choose = src.choose_source

    def with_ortho(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        source.ortho = service
        return source, reason
    monkeypatch.setattr(src, "choose_source", with_ortho)
    jobs = Jobs(str(tmp_path))
    params = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "northing": 254608, "easting": 553966,
              "radius": 150, "water": "off", "fill_gaps": "off", "nmpt": "off", "ortho": "always", "ortho_detail": 2}

    def run(job):
        jobs.claim("queued", "downloading", "w1")
        jb.run_phase(str(tmp_path), job, "download")
        jobs.claim("ready", "computing", "w1")
        jb.run_phase(str(tmp_path), job, "compute")
        return jobs.get(job)
    job = jobs.add({"params": params, "geometry": None}, "with orthophoto")
    row = run(job)
    assert row["status"] == "done", row["error"]
    events = jobs.events(0, job)
    done = next(e["seq"] for e in events if e["kind"] == "status" and e["data"]["status"] == "done")
    said = [(e["seq"], e["data"]) for e in events if e["kind"] == "info" and "Orthophoto" in str(e["data"])]
    assert len(said) == 2 and all(seq > done for seq, _ in said), said
    found = re.match(r"Orthophoto for offline use: (\d+) tiles to download", said[0][1])
    assert found and int(found.group(1)) > 16, said
    n = int(found.group(1))
    assert said[1][1].startswith(f"Orthophoto for offline use: {n} of {n} tiles saved (")
    assert len(http_server.requests("/tiles/")) == n
    assert sum(len(f) for _, _, f in os.walk(tmp_path / "cache" / "fake" / "ortho" / "live" / "wm256")) == n
    assert any(e["seq"] > done and e["kind"] == "progress" and e["data"]["stage"] == "orthophoto tiles"
               for e in events)
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    steps = dict(db.execute("SELECT step, seconds FROM job_steps WHERE job_id = ?", (job,)).fetchall())
    db.close()
    assert steps.get("orthophoto", 0) > 0 and steps["5"] > 0, steps
    assert not os.path.exists(jobs.folder(job))
    import linestore  # the map's orthophoto entry: the store's head (data.js's before store wave 4)
    head = linestore.read(str(tmp_path / "runs" / row["run_id"]), profiles=False)[1]
    assert head["ortho"]["cache"] == "../../cache/fake/ortho/live/wm256"

    # The step failing: the job stays done with its run; a warning event and a line on stderr
    def broken(plan, spots, confirm=None):
        raise RuntimeError("the service is down")
    monkeypatch.setattr(search, "download_orthophoto", broken)
    second = jobs.add({"params": params, "geometry": None}, "broken orthophoto")
    row = run(second)
    assert row["status"] == "done" and row["error"] is None and row["run_id"], row
    warnings = [e["data"] for e in jobs.events(0, second) if e["kind"] == "warning"]
    assert warnings == ["The orthophoto could not be cached for offline use: the map loads it online"]
    assert f"orthophoto of job {second} not cached: RuntimeError: the service is down" in capsys.readouterr().err
    assert not os.path.exists(jobs.folder(second))


def test_fair_claiming(tmp_path):
    """The worker takes the oldest waiting job of the user with the fewest jobs running (in any
    phase, any worker); the local app's jobs (no user) count as one user's."""
    jobs = Jobs(str(tmp_path))
    a1, a2, a3 = (jobs.add({"params": {}, "geometry": None}, f"a{i}", user_id=1) for i in range(3))
    b1, b2 = (jobs.add({"params": {}, "geometry": None}, f"b{i}", user_id=2) for i in range(2))
    l1, l2 = (jobs.add({"params": {}, "geometry": None}, f"local{i}") for i in range(2))
    order = []
    while (job := jobs.claim("queued", "downloading")) is not None:
        order.append(job["id"])
    # a1 (all at 0, oldest), b1 (user 2 at 0), l1 (no user at 0), then a2, b2, l2 at 1 each, a3
    assert order == [a1, b1, l1, a2, b2, l2, a3]
    # A user's jobs computing count too, and a finished one does not
    c1, c2 = (jobs.add({"params": {}, "geometry": None}, f"c{i}", user_id=3) for i in range(2))
    d1 = jobs.add({"params": {}, "geometry": None}, "d1", user_id=4)
    for job in (a1, a2, a3, b1, b2, l1, l2):
        jobs.set(job, "done")
    jobs.set(c1, "computing")
    jobs.set(c2, "ready")
    jobs.set(d1, "ready")
    assert jobs.claim("ready", "computing")["id"] == d1  # user 3 has c1 computing
    assert jobs.claim("ready", "computing")["id"] == c2


# Jobs.claim's statement before the shared memory budget (2026-12-01), copied word for word: without a budget the
# claim must stay it
CLAIM_BEFORE = ("UPDATE jobs SET status = ?, worker_id = ?{started} WHERE id = (SELECT j.id FROM jobs j "
                "WHERE j.status = ? AND j.cancel_requested = 0 ORDER BY (SELECT COUNT(*) FROM jobs r "
                "WHERE r.status IN (?, ?) AND r.user_id IS j.user_id), j.created, j.rowid LIMIT 1) "
                "AND status = ? RETURNING *")


def _claim_before(jobs, waiting, status, worker_id=None):
    """Jobs.claim as it was before the budget (its statement CLAIM_BEFORE), for the comparison."""
    import cache
    import jobs as jb
    started = f", {jb.PHASE_TIME[status]} = ?" if status in jb.PHASE_TIME else ""
    with jobs._write() as db:
        rows = db.execute(CLAIM_BEFORE.format(started=started),
                          (status, worker_id, *((cache.now_iso(),) if started else ()), waiting, *jb.ACTIVE,
                           waiting)).fetchall()
    return dict(rows[0]) if rows else None


def _jobs_in(folder) -> Jobs:
    """The jobs of a data folder made for them."""
    os.makedirs(folder, exist_ok=True)
    return Jobs(str(folder))


def _made_up_queue(data_dir) -> Jobs:
    """A queue of 30 jobs of four users and the local app's, in both phases, some cancelled, some running."""
    import random
    jobs = _jobs_in(data_dir)
    draw = random.Random(20261201)
    with jobs._db() as db:  # the same rows in every folder: fixed ids, times and statuses
        for k in range(30):
            user = draw.choice([1, 2, 3, 4, None])
            status = draw.choice(["queued", "queued", "ready", "ready", "downloading", "computing", "done"])
            db.execute("INSERT INTO jobs (id, created, status, request, title, user_id, cancel_requested, worker_id, "
                       "box_mpx) VALUES (?, ?, ?, '{}', ?, ?, ?, ?, ?)",
                       (f"job-{k:02}", f"2026-12-01T10:{draw.randrange(60):02}:00+00:00", status, f"job {k}", user,
                        int(draw.random() < 0.1), "other" if status in ("downloading", "computing") else None,
                        draw.choice([1.0, 20.0, 60.0])))
    return jobs


def test_claim_without_budget_as_before(tmp_path):
    """Without a budget (one compute slot, or the two settings unset) the claim runs its statement of before, word
    for word, and claims the same jobs in the same order on a made-up queue, in both phases; a budget whose room
    holds everything claims that order too."""
    import jobs as jb
    seen = []

    class Recorded:  # a connection whose statements are recorded as the code wrote them
        def __init__(self, db):
            object.__setattr__(self, "db", db)

        def execute(self, sql, *args):
            seen.append(sql)
            return self.db.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self.db, name)

        def __setattr__(self, name, value):
            setattr(self.db, name, value)

        def __enter__(self):
            self.db.__enter__()
            return self

        def __exit__(self, *exc):
            return self.db.__exit__(*exc)

    jobs = _jobs_in(tmp_path / "trace")
    connect = jobs._db
    jobs._db = lambda: Recorded(connect())
    jobs.add({"params": {}}, "one")
    jobs.add({"params": {}}, "two")
    for waiting, status in (("queued", "downloading"), ("downloading", "ready"), ("ready", "computing")):
        seen.clear()  # one job through the three claims (the local app's worker claims computing as before too)
        assert jobs.claim(waiting, status, "w")
        started = f", {jb.PHASE_TIME[status]} = ?"
        assert [s for s in seen if s.startswith("UPDATE")] == [CLAIM_BEFORE.format(started=started)], seen

    budget = jb.Budget(room=1e15, fixed=1e9, per_pixel=125.0)
    for waiting, status in (("queued", "downloading"), ("ready", "computing")):
        orders = []
        for name, claim in (("before", lambda j: _claim_before(j, waiting, status, "w")),
                            ("now", lambda j: j.claim(waiting, status, "w")),
                            ("budget", lambda j: j.claim(waiting, status, "w", budget=budget))):
            if name == "budget" and status != "computing":
                continue
            jobs = _made_up_queue(tmp_path / f"{name}-{status}")
            order = []
            while (job := claim(jobs)) is not None:
                order.append((job["id"], job["status"], job["worker_id"]))
            orders.append(order)
        assert len(orders[0]) >= 5 and all(order == orders[0] for order in orders), orders


def _boxed(jobs, title, box_mpx, user_id=None):
    """A ready job whose download set its source, resolution and box (Jobs.set_search)."""
    job = jobs.add({"params": {}, "geometry": None}, title, user_id=user_id)
    jobs.set(job, "ready")
    jobs.set_search(job, "test", 1.0, box_mpx)
    return job


def test_memory_budget_claims(tmp_path):
    """With the worker's shared memory budget a ready job starts computing only when what it reserves (fixed +
    per pixel x its box) fits beside what this worker's computing jobs reserve, or when this worker computes none
    (a search alone always starts). The head of the queue is never overtaken: when it does not fit nothing is
    claimed. A job without a box (queued before migration 20) reserves the whole room; another worker's computing
    jobs (a worker of before a restart) hold no room. The order of the users stays."""
    import jobs as jb
    jobs = Jobs(str(tmp_path))
    budget = jb.Budget(room=10e9, fixed=1e9, per_pixel=100.0)  # 20 Mpx: 3 GB, 40 Mpx: 5 GB, 70 Mpx: 8 GB
    claim = lambda worker="w": jobs.claim("ready", "computing", worker, budget=budget)  # noqa: E731
    a = _boxed(jobs, "a", 20)
    b = _boxed(jobs, "b", 20)
    c = _boxed(jobs, "c", 40)
    small = _boxed(jobs, "small", 1)
    assert claim()["id"] == a and claim()["id"] == b  # 3 + 3 GB
    assert claim() is None  # c: 6 + 5 > 10 GB; the small one behind it does not overtake
    assert jobs.statuses([c, small]) == {c: "ready", small: "ready"}
    jobs.set(a, "done")
    assert claim()["id"] == c  # 3 + 5 GB
    assert claim()["id"] == small  # 3 + 5 + 1.1 GB
    for job in (b, c, small):
        jobs.set(job, "done")

    # A job alone starts whatever its size; then nothing fits beside it
    huge = _boxed(jobs, "huge", 1000)
    assert claim()["id"] == huge
    tiny = _boxed(jobs, "tiny", 0.1)
    assert claim() is None
    jobs.set(huge, "done")
    assert claim()["id"] == tiny
    jobs.set(tiny, "done")

    # No box (a job of before): the whole room, so it starts only alone and nothing starts beside it
    old = _boxed(jobs, "old", None)
    beside = _boxed(jobs, "beside", 1)
    running = _boxed(jobs, "running", 1)
    jobs.set(running, "computing")
    with jobs._db() as db:
        db.execute("UPDATE jobs SET worker_id = 'w' WHERE id = ?", (running,))
    assert claim() is None  # old: 1.1 GB computing + the room
    jobs.set(running, "done")
    assert claim()["id"] == old
    assert claim() is None  # beside: the room is taken
    # Another worker's computing jobs hold no room here: a worker started again with a new id claims as if alone
    assert claim("w-new")["id"] == beside
    jobs.set(old, "done")
    jobs.set(beside, "done")

    # Two workers never take one job, and a job a worker took is not taken again (the head moves on)
    first = _boxed(jobs, "first", 1)
    second = _boxed(jobs, "second", 1)
    assert claim("w1")["id"] == first and claim("w2")["id"] == second and claim("w3") is None
    for job in (first, second):
        jobs.set(job, "done")

    # The order of the users (the fewest running first, then the oldest) is the claim's of before
    x1, x2 = _boxed(jobs, "x1", 1, user_id=1), _boxed(jobs, "x2", 1, user_id=1)
    y1 = _boxed(jobs, "y1", 1, user_id=2)
    assert [claim()["id"] for _ in range(3)] == [x1, y1, x2]
    for job in (x1, x2, y1):
        jobs.set(job, "done")

    # That order with a held head: user 1 computes one job and its second does not fit; a later job of user 2
    # (no job running) ranks ahead of it, as for a free slot, and starts if it fits; the held one is the head
    # again once its owner's first job ends, and then nothing behind it starts first
    u1 = _boxed(jobs, "u1", 50, user_id=1)  # 6 GB
    assert claim()["id"] == u1
    u2 = _boxed(jobs, "u2", 50, user_id=1)  # 6 + 6 > 10 GB: held
    assert claim() is None
    v1 = _boxed(jobs, "v1", 10, user_id=2)  # later, 2 GB: ahead of u2 (user 2 runs none) and fits
    assert claim()["id"] == v1
    v2 = _boxed(jobs, "v2", 1, user_id=2)  # 1.1 GB; user 2 runs one now: behind u2 (the older), the held head
    assert claim() is None  # though v2 would fit beside u1 and v1 (6 + 2 + 1.1 GB)
    jobs.set(u1, "done")
    assert claim()["id"] == u2  # 2 + 6 GB
    assert claim()["id"] == v2  # 8 + 1.1 GB


def test_how_a_held_job_is_passed(tmp_path):
    """The order with a budget is the claim's, taken anew at every claim (the user's "As built" of 2026-12-01): a held
    job is passed only by a job that ranks ahead of it then. Passed: by another user's job while the held job's user
    has a search downloading (not only computing), and by a job added earlier that becomes ready later (as many active
    searches); not passed: by a newer job of a user with as many active searches, nor by a job added after it in the
    same second (the insert order decides). The jobs' times are set, so the cases do not depend on the clock."""
    import jobs as jb
    budget = jb.Budget(room=10e9, fixed=1e9, per_pixel=100.0)  # 50 Mpx: 6 GB (two do not fit), 1 Mpx: 1.1 GB

    def queue(name):
        jobs = _jobs_in(tmp_path / name)
        add(jobs, "big", 9, "10:00:00", "computing", 50)  # computing on this worker: the held one does not fit
        return jobs

    def add(jobs, title, user, created, status="ready", box=1.0):
        job = jobs.add({"params": {}, "geometry": None}, title, user_id=user)
        with jobs._db() as db:
            db.execute("UPDATE jobs SET created = ?, status = ?, box_mpx = ?, worker_id = ? WHERE id = ?",
                       (f"2026-12-01T{created}+00:00", status, box, "w" if status in jb.ACTIVE else None, job))
        return job

    def claimed(jobs):
        job = jobs.claim("ready", "computing", "w", budget=budget)
        return job and job["title"]

    # Passed by another user's newer job while the held job's user has a search downloading
    jobs = queue("downloading")
    held = add(jobs, "held", 1, "10:01:00", box=50)
    add(jobs, "newer", 2, "10:05:00")
    assert claimed(jobs) is None and jobs.hold("w", budget) == held  # as many active (0): the held one is the head
    add(jobs, "download", 1, "10:06:00", "downloading")  # its user starts another search
    assert claimed(jobs) == "newer"

    # Passed by a job added earlier that becomes ready later (its user then as active as the held one's)
    jobs = queue("earlier")
    held = add(jobs, "held", 2, "10:02:00", box=50)
    earlier = add(jobs, "earlier", 3, "10:01:00", "downloading")
    assert claimed(jobs) is None and jobs.hold("w", budget) == held
    jobs.set(earlier, "ready")
    assert claimed(jobs) == "earlier"

    # Not passed by a newer job of a user with as many active searches
    jobs = queue("newer")
    held = add(jobs, "held", 1, "10:01:00", box=50)
    add(jobs, "newer", 2, "10:05:00")
    add(jobs, "newer again", 1, "10:06:00")
    assert claimed(jobs) is None and jobs.hold("w", budget) == held and claimed(jobs) is None

    # Not passed by a job added after it in the same second (`created` has whole seconds: the insert order)
    jobs = queue("same-second")
    held = add(jobs, "held", 1, "10:01:00", box=50)
    add(jobs, "same second", 2, "10:01:00")
    assert claimed(jobs) is None and jobs.hold("w", budget) == held and claimed(jobs) is None


def test_held_job_note(tmp_path):
    """A head that does not fit is marked held (Jobs.hold): its status event "ready" carries the coded note and
    the listing shows it while the job is ready; it is marked once; the claim that starts it clears the mark in
    the same statement and its "computing" event says so; a mark left on a job that went on otherwise (cancelled)
    is no note. Nothing is marked when the head fits or when there is no head."""
    import jobs as jb
    jobs = Jobs(str(tmp_path), public=True)
    budget = jb.Budget(room=10e9, fixed=1e9, per_pixel=100.0)
    big = _boxed(jobs, "big", 70)  # 8 GB
    other = _boxed(jobs, "other", 30)  # 4 GB
    assert jobs.hold("w", budget) is None  # nothing computes: the head fits
    assert jobs.claim("ready", "computing", "w", budget=budget)["id"] == big
    assert jobs.claim("ready", "computing", "w", budget=budget) is None
    assert jobs.hold("w", budget) == other and jobs.hold("w", budget) is None  # once
    note = {"code": "memory_wait", "params": {}}
    listed = {j["id"]: j for j in jobs.all()}
    assert listed[other]["held"] == note and listed[big]["held"] is None and "held_at" not in listed[other]
    events = [e["data"] for e in jobs.events(0, other) if e["kind"] == "status"]
    assert events[-1] == {"status": "ready", "held": note}
    import messages
    assert messages.text("error.memory_wait") == \
        "Waiting for other searches to finish. It starts by itself."
    jobs.set(big, "done")
    assert jobs.claim("ready", "computing", "w", budget=budget)["id"] == other
    assert jobs.get(other)["held_at"] is None
    assert [e["data"] for e in jobs.events(0, other) if e["kind"] == "status"][-1] == {"status": "computing",
                                                                                         "held": None}
    assert {j["id"]: j["held"] for j in jobs.all()}[other] is None
    # A held job cancelled keeps its mark in the row, never as a note
    third = _boxed(jobs, "third", 70)
    assert jobs.hold("w", budget) == third  # other computes: 4 + 8 > 10 GB
    jobs.set(third, "cancelled")
    assert jobs.get(third)["held_at"] and {j["id"]: j["held"] for j in jobs.all()}[third] is None
    assert jobs.hold("w", budget) is None  # no head


def test_hold_writes_only_to_mark(tmp_path):
    """Jobs.hold, called every tick while a job computes and a slot is free, opens a write transaction only when it
    marks a head: none over 20 ticks with the head marked and an unmarked job behind it, none with the head alone
    marked, none with nothing waiting, none when the head fits; one when there is a head to mark."""
    import jobs as jb
    jobs = Jobs(str(tmp_path))
    traced = []
    connect = jobs._db

    def traced_db():
        db = connect()
        db.set_trace_callback(traced.append)
        return db
    jobs._db = traced_db
    writes = lambda: sum(1 for s in traced if s.strip().upper().startswith("BEGIN IMMEDIATE"))  # noqa: E731
    budget = jb.Budget(room=10e9, fixed=1e9, per_pixel=100.0)  # 50 Mpx: 6 GB, two do not fit

    def ticks(n=20):
        traced.clear()
        marked = [jobs.hold("w", budget) for _ in range(n)]
        return writes(), [m for m in marked if m]
    first = _boxed(jobs, "first", 50)
    assert ticks() == (0, [])  # nothing computes, the head fits
    assert jobs.claim("ready", "computing", "w", budget=budget)["id"] == first
    assert ticks() == (0, [])  # nothing waits
    head = _boxed(jobs, "head", 50)
    assert ticks(1) == (1, [head])  # one write: the mark
    assert ticks() == (0, [])  # the head marked alone
    _boxed(jobs, "behind", 50)
    assert ticks() == (0, [])  # the head marked, an unmarked job behind it (code review N1: 20 writes before)
    small = jobs.add({"params": {}, "geometry": None}, "small", user_id=7)  # another user's, ahead by the order
    jobs.set(small, "ready")
    jobs.set_search(small, "test", 1.0, 1)
    assert ticks() == (0, [])  # it is the head now and fits: the claim's to take, nothing to mark


def test_migration_20_box_and_held(tmp_path):
    """Migration 20 adds jobs.box_mpx and jobs.held_at; the jobs of before, in every status, keep their rows with both
    NULL (a ready one reserves the whole room of a budget: test_memory_budget_claims); opening it again changes
    nothing; an empty folder gets the whole schema with both columns; the download phase's set_search stores the box
    beside the source and the resolution."""
    import sqlite3

    import cache
    import jobs as jb
    statuses = ("queued", "downloading", "ready", "computing", "done", "failed", "cancelled")
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:19])
    for status in statuses:
        db.execute("INSERT INTO jobs (id, created, status, request, title) VALUES (?, '', ?, '{}', 'x')",
                   (status if status != "ready" else "before", status))
    db.commit()
    db.close()

    def version_and_rows():
        db = sqlite3.connect(tmp_path / "jobs.sqlite")
        try:
            return (db.execute("PRAGMA user_version").fetchone()[0],
                    db.execute("SELECT id, status, box_mpx, held_at FROM jobs ORDER BY id").fetchall())
        finally:
            db.close()
    jobs = jb.Jobs(str(tmp_path))
    version, rows = version_and_rows()
    assert version == len(jb.MIGRATIONS) >= 20 and len(rows) == len(statuses)
    assert all(box is None and held is None for _, _, box, held in rows), rows
    assert {status for _, status, _, _ in rows} == set(statuses)
    jb.Jobs(str(tmp_path))  # opened again (a second start): nothing changes
    assert version_and_rows() == (version, rows)
    empty = tmp_path / "empty"
    empty.mkdir()
    jb.Jobs(str(empty))
    db = sqlite3.connect(empty / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS)
    assert {"box_mpx", "held_at"} <= {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
    db.close()
    row = jobs.get("before")
    assert row["status"] == "ready" and row["box_mpx"] is None and row["held_at"] is None
    jobs.set_search("before", "poland", 1.0, 58.25)
    row = jobs.get("before")
    assert (row["source"], row["resolution"], row["box_mpx"]) == ("poland", 1.0, 58.25)
    jobs.set_search("before", "poland", 1.0)  # a caller without the box (tests, tools): NULL
    assert jobs.get("before")["box_mpx"] is None


def test_worker_with_a_memory_budget(tmp_path, monkeypatch):
    """The Scheduler with a budget: its slots' share (`memory`, what each phase's process gets) is the one of the
    same limits without the budget, both taken from one reading of the memory; the room is what slot_memory
    divides. Two reservations that fit start together, a third waits ready with the note until one ends, and
    then starts. A worker started again (a new id) beside the computing jobs of the one before claims as if alone.
    The budget is published for the metrics at the start, and its file goes with a worker without one."""
    import json

    import jobs as jb
    import search
    _Phase.started.clear()
    gib = 2 ** 30
    readings = []

    def available():
        readings.append(1)
        return 20 * gib
    monkeypatch.setattr(search, "available_memory", available)
    limits = Limits(compute_slots=3, download_slots=1, memory_fixed_gb=1, memory_pixel_bytes=125)
    plain = Scheduler(_jobs_in(tmp_path / "plain"), limits=Limits(compute_slots=3, download_slots=1))
    assert plain.budget is None and plain.memory == search.slot_memory(plain.limits)
    jobs = Jobs(str(tmp_path))
    scheduler = Scheduler(jobs, limits=limits)
    readings.clear()
    assert scheduler.memory == plain.memory and scheduler.budget is not None and len(readings) == 1
    assert scheduler.memory == search.slot_memory(limits)
    room = search.compute_room(limits)
    assert scheduler.budget == jb.Budget(room, 1e9, 125.0) and scheduler.memory == room // 3
    box = (0.4 * room - 1e9) / 125 / 1e6  # each reserves 40 % of the room: two fit, three do not
    a, b, c = (_boxed(jobs, name, box) for name in "abc")
    monkeypatch.setattr(scheduler, "context", type("Spawn", (), {"Process": _Phase})())
    scheduler._begin()
    try:
        published = json.loads((tmp_path / "work" / jb.BUDGET_FILE).read_text())
        assert published == {"worker_id": scheduler.worker_id, "room": room, "fixed": 1e9, "per_pixel": 125.0}
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [a, b]
        assert all(p.args[2:] == ("compute", limits, False, plain.memory) for p in _Phase.started)
        assert jobs.get(c)["status"] == "ready" and {j["id"]: j["held"] for j in jobs.all()}[c] == {
            "code": "memory_wait", "params": {}}
        scheduler._check()  # held: no second note
        assert sum(1 for e in jobs.events(0, c) if e["kind"] == "status" and e["data"].get("held")) == 1
        # One ends: the held job starts, its note goes
        jobs.set(a, "done", when=("computing",), run_id="run-a", error=None)
        scheduler._check()
        assert [r.job_id for r in scheduler.running["compute"]] == [a, b, c]  # a's process lingers (orthophoto)
        assert jobs.get(c)["status"] == "computing" and {j["id"]: j["held"] for j in jobs.all()}[c] is None
    finally:
        scheduler.stop()
    _Phase.started.clear()

    # A worker started again: the jobs of the one before still "computing" (until its lease expires) hold no room
    jobs = _jobs_in(tmp_path / "restart")
    jobs.register("w-before")  # its lease has not expired yet
    for name in ("x", "y"):
        _boxed(jobs, name, box)
        jobs.claim("ready", "computing", "w-before")
    waiting = _boxed(jobs, "waiting", box)
    again = Scheduler(jobs, limits=limits)
    monkeypatch.setattr(again, "context", type("Spawn", (), {"Process": _Phase})())
    again._begin()
    try:
        again._check()
        assert [r.job_id for r in again.running["compute"]] == [waiting]
    finally:
        again.stop()
    _Phase.started.clear()
    # A worker without a budget removes the file of one with a budget
    assert (tmp_path / "work" / jb.BUDGET_FILE).exists()
    Scheduler(Jobs(str(tmp_path)), limits=Limits())._publish_budget()
    assert not (tmp_path / "work" / jb.BUDGET_FILE).exists()


def test_worker_leases(tmp_path):
    """Only jobs of workers whose lease expired (or of no worker) count as interrupted; a web
    server starting and stopping its own worker leaves the jobs of another worker alone;
    cancelling a running job goes through its worker, unless that worker is gone."""
    import jobs as jb
    jobs = Jobs(str(tmp_path))
    ids = {name: jobs.add({"params": {}, "geometry": None}, name) for name in ("alive", "expired", "old")}
    jobs.register("w-alive")
    jobs.register("w-expired")
    with jobs._db() as db:
        db.execute("UPDATE workers SET expires = ? WHERE id = 'w-expired'", (time.time() - 1,))
        for name, worker in (("alive", "w-alive"), ("expired", "w-expired"), ("old", None)):
            db.execute("UPDATE jobs SET status = 'computing', worker_id = ? WHERE id = ?", (worker, ids[name]))
    assert not jobs.heartbeat("w-expired") and jobs.heartbeat("w-alive")
    assert sorted(jobs.interrupted()) == sorted([ids["expired"], ids["old"]])
    assert jobs.get(ids["expired"])["error"] == jb.INTERRUPTED and jobs.get(ids["old"])["status"] == "failed"
    assert jobs.get(ids["alive"])["status"] == "computing"

    app = web.create_app(str(tmp_path), token=TOKEN)  # its own worker in a thread
    with TestClient(app, base_url=LOCAL) as client:
        assert client.get("/api/jobs").json()["worker"]
        assert app.state.scheduler.worker_id in {r["id"] for r in jobs._db().execute("SELECT id FROM workers")}
        assert client.delete(f"/api/jobs/{ids['alive']}", headers={"x-findaline-token": TOKEN}).status_code == 200
    assert jobs.get(ids["alive"])["status"] == "computing" and jobs.get(ids["alive"])["cancel_requested"] == 1
    assert app.state.scheduler.worker_id not in {r["id"] for r in jobs._db().execute("SELECT id FROM workers")}
    jobs.unregister("w-alive")
    assert not jobs.worker_alive()
    other = jobs.add({"params": {}, "geometry": None}, "other")
    jobs.claim("queued", "downloading", "w-alive")
    assert jobs.request_cancel(other) and jobs.get(other)["status"] == "cancelled"  # its worker is gone
    assert not jobs.request_cancel(other)


@contextlib.contextmanager
def _black_hole():
    """A proxy that accepts connections and never answers (a request through it hangs until its timeout)."""
    import socket
    import threading
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(16)
    held = []

    def accept():
        with contextlib.suppress(OSError):
            while True:
                held.append(server.accept()[0])
    threading.Thread(target=accept, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.getsockname()[1]}"
    finally:
        server.close()
        for connection in held:
            connection.close()


def _wait(jobs, job_id, statuses, seconds=60):
    deadline = time.time() + seconds
    while jobs.get(job_id)["status"] not in statuses and time.time() < deadline:
        time.sleep(0.2)
    return jobs.get(job_id)


def _lanes(pid: int) -> list:
    """The processes a worker process started (multiprocessing spawn: phases and the quick lane),
    without the processes these started."""
    import psutil
    spawned = {}
    for process in psutil.Process(pid).children(recursive=True):
        with contextlib.suppress(psutil.Error):
            if "spawn_main" in " ".join(process.cmdline()):
                spawned[process.pid] = process
    return [p for p in spawned.values() if p.ppid() not in spawned]


def test_worker_process(tmp_path, monkeypatch):
    """`findaline.py worker` as its own process: a restart of the web server (with its own worker)
    leaves its running job alone, cancelling kills the job's processes, and stopping the worker
    (Ctrl+Break here, SIGTERM on Linux) kills them too and marks the job interrupted."""
    import signal
    import subprocess

    import psutil
    with _black_hole() as proxy:
        env = dict(os.environ, HTTP_PROXY=proxy, HTTPS_PROXY=proxy, NO_PROXY="",
                   FINDALINE_WARM_UP="0")  # its lanes only (the warm-up: test_public.py)
        jobs = Jobs(str(tmp_path))
        hanging = {"params": {"area": "osm:Nowhere at all"}, "geometry": None}  # Nominatim never answers
        job = jobs.add(hanging, "hanging")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        worker = subprocess.Popen([sys.executable, "findaline.py", "worker", "--data-dir", str(tmp_path)], cwd=REPO,
                                  env=env, creationflags=flags, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8")
        try:
            assert _wait(jobs, job, ("downloading",))["status"] == "downloading"
            external = jobs.get(job)["worker_id"]
            for _ in range(2):  # the web server restarted, with its own worker
                with TestClient(web.create_app(str(tmp_path), token=TOKEN), base_url=LOCAL) as client:
                    assert client.get("/api/jobs").json()["worker"]
            assert jobs.get(job)["status"] == "downloading" and jobs.get(job)["worker_id"] == external
            deadline = time.time() + 60
            while len(_lanes(worker.pid)) < 2 and time.time() < deadline:  # the download and the quick lane
                time.sleep(0.2)
            before = _lanes(worker.pid)
            assert len(before) == 2

            with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
                assert client.delete(f"/api/jobs/{job}", headers={"x-findaline-token": TOKEN}).status_code == 200
            assert _wait(jobs, job, ("cancelled", "failed"), 30)["status"] == "cancelled"
            assert not os.path.exists(jobs.folder(job))  # work/jobs/<job>/download removed
            after = {p.pid for p in _lanes(worker.pid)}
            gone = [p for p in before if p.pid not in after]
            assert len(gone) == 1 and not (gone[0].is_running() and gone[0].status() != psutil.STATUS_ZOMBIE)

            second = jobs.add(hanging, "second")
            assert _wait(jobs, second, ("downloading",))["status"] == "downloading"
            if os.name == "nt":
                worker.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                worker.terminate()
            worker.wait(60)
            assert jobs.get(second)["status"] == "failed", jobs.get(second)
            assert not jobs.worker_alive()
        finally:
            if worker.poll() is None:
                worker.kill()
            output = worker.communicate()[0]
    assert "worker" in output, output


def test_stale_temporary_files(tmp_path):
    """The worker's housekeeping deletes temporary files of downloads not written to for a day."""
    folder = tmp_path / "cache" / "poland" / "nmt"
    folder.mkdir(parents=True)
    old, new, kept = folder / "a.tif.x1y2.part", folder / "b.tif.123-456.part", folder / "c.tif"
    for path in (old, new, kept):
        path.write_text("x")
    for path in (old, kept):
        os.utime(path, (time.time() - 2 * 86400,) * 2)
    Scheduler(Jobs(str(tmp_path))).housekeeping()
    assert not old.exists() and new.exists() and kept.exists()


def test_opening_a_database_tried_again_after_a_truncate_error(tmp_path, monkeypatch):
    """cache.wal, each connection's first statement on jobs.sqlite, accounts.sqlite, audit.sqlite and a country's
    manifest, is tried again after SQLite's SQLITE_IOERR_TRUNCATE, which Windows gives for a moment after a process
    that used the database was killed (test_quick_lane below met it at its lane's kill, in 5 of 46 runs); any other
    error, and that one after the last try, is raised with the connection closed."""
    import sqlite3

    import cache

    class Connection:
        def __init__(self, *codes):
            self.codes, self.asked, self.closed = list(codes), 0, False

        def execute(self, sql):
            assert sql == "PRAGMA journal_mode=WAL"
            self.asked += 1
            if self.codes:
                error = sqlite3.OperationalError("disk I/O error")
                error.sqlite_errorcode = self.codes.pop(0)
                raise error

        def close(self):
            self.closed = True

    monkeypatch.setattr(cache, "WAL_PAUSES", (0.0, 0.001, 0.002))
    truncate = sqlite3.SQLITE_IOERR_TRUNCATE
    twice = Connection(truncate, truncate)
    cache.wal(twice)
    assert (twice.asked, twice.closed) == (3, False)  # twice refused, then opened
    always = Connection(*[truncate] * 9)
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        cache.wal(always)
    assert (always.asked, always.closed) == (4, True)  # once and after each of the three pauses
    for code in (sqlite3.SQLITE_IOERR_READ, sqlite3.SQLITE_BUSY, None):
        other = Connection(code)
        with pytest.raises(sqlite3.OperationalError):
            cache.wal(other)
        assert (other.asked, other.closed) == (1, True), code  # not that error: raised at once
    # Every connection of the queue is opened through it
    opened = []
    monkeypatch.setattr(cache, "wal", lambda db: opened.append(db))
    jobs = Jobs(str(tmp_path))
    jobs.add({"params": {}}, "one")
    assert len(opened) >= 2 and all(isinstance(db, sqlite3.Connection) for db in opened)


def test_the_cache_index_waits_out_a_truncate_error(tmp_path, monkeypatch):
    """The cache's index (cache._connect) waits for a database another connection is switching to WAL; the same
    wait takes the truncate error of the test above (a search's or a quick task's process killed while it used the
    index), and any other error is raised at once."""
    import sqlite3

    import cache

    class Connection(sqlite3.Connection):
        refused = []

        def execute(self, sql, *args):
            if sql.startswith("PRAGMA journal_mode") and Connection.refused:
                error = sqlite3.OperationalError("disk I/O error")
                error.sqlite_errorcode = Connection.refused.pop(0)
                raise error
            return super().execute(sql, *args)

    class Sqlite:
        """sqlite3 as cache.py sees it, its connections of the class above: only cache's own openings meet the
        errors (a `connect` replaced in sqlite3 itself is every thread's of the process)."""

        def __getattr__(self, name):
            return getattr(sqlite3, name)

        @staticmethod
        def connect(*args, **more):
            return sqlite3.connect(*args, factory=Connection, **more)

    monkeypatch.setattr(cache, "sqlite3", Sqlite())
    Connection.refused = [sqlite3.SQLITE_IOERR_TRUNCATE] * 3
    db = cache._connect(str(tmp_path), "top")  # refused three times, then opened
    assert Connection.refused == [] and db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    db.close()
    Connection.refused = [sqlite3.SQLITE_IOERR_READ, sqlite3.SQLITE_IOERR_TRUNCATE]
    with pytest.raises(sqlite3.OperationalError):
        cache._connect(str(tmp_path), "top")
    assert Connection.refused == [sqlite3.SQLITE_IOERR_TRUNCATE]  # another error: not waited for


def test_no_module_switches_a_database_to_wal_on_its_own():
    """A database goes into WAL mode through cache.wal (the test above); the pragma is written out only there, in
    the cache index's own wait (cache._connect) and in tools/test_lock.py, which imports nothing of the checkout
    and has the same retry inline. A new module that writes it out would open its database without the retry.
    The repository's modules are the .py files git tracks (a data folder's files and a session's scripts are none
    of them); the tests are left out: they hold the pragma's text themselves."""
    import subprocess

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        tracked = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], cwd=repo, capture_output=True,
                                 encoding="utf-8", check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    found = set()
    for name in filter(None, tracked.split("\0")):
        path = os.path.join(repo, name)
        if not name.startswith("tests/") and os.path.isfile(path):  # a file removed and not yet committed: none
            with open(path, encoding="utf-8") as f:
                if "journal_mode=WAL" in f.read():
                    found.add(name)
    assert found == {"cache.py", "tools/test_lock.py"}


def test_quick_lane(tmp_path, monkeypatch):
    """Estimates are answered by the worker's quick lane: without a worker the server says so; a
    task over the time limit gets its process killed, and a new one takes its place."""
    headers = {"x-findaline-token": TOKEN}
    hanging = {"params": {"area": "coast", "within": "osm:Nowhere at all"}}  # Nominatim never answers
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        response = client.post("/api/estimate", json=hanging, headers=headers)
        assert response.status_code == 503 and response.json()["detail"]["code"] == "no_worker_local"
    with _black_hole() as proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY"):
            monkeypatch.setenv(key, proxy)  # the processes of the worker inherit it
        monkeypatch.setenv("NO_PROXY", "")
        scheduler = Scheduler(Jobs(str(tmp_path)), limits=Limits(quick_seconds=3))
        scheduler.start()
        try:
            with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
                while scheduler.quick is None:
                    time.sleep(0.1)
                first = scheduler.quick.pid
                started = time.time()
                response = client.post("/api/estimate", json=hanging, headers=headers)
                assert response.status_code == 504 and "time limit" in response.text, response.text
                assert time.time() - started < 25  # the requests would wait 30 s for Nominatim
                response = client.post("/api/estimate", json={"params": {"lat": 95, "lon": 19.7}}, headers=headers)
                assert response.status_code == 400 and response.json()["detail"] == {
                    "message": messages.text("error.lat_lon_range"), "code": "lat_lon_range", "params": {}},                     response.text
                # The server refused that one itself; the scheduler starts the new lane on its own tick
                while (lane := scheduler.quick) is None or lane.pid == first:
                    assert time.time() - started < 30, "no new quick lane"
                    time.sleep(0.1)
                assert lane.is_alive()
        finally:
            scheduler.stop()
    assert Jobs(str(tmp_path))._db().execute("SELECT COUNT(*) FROM quick").fetchone()[0] == 0


def test_quick_lane_users_first(tmp_path):
    """The quick lane (the user's D5, "Users first"): a waiting task of a user is claimed before every waiting task
    of a share link's visitor (user_id NULL on the public site), then by id; quick_ahead counts in that order
    (every running task, the users' waiting before it, a link's the users' and the links' before it); a link has
    no one-waiting rule; locally (every task NULL) the order is by id as before."""
    from jobs import QuotaExceeded
    jobs = Jobs(str(tmp_path))
    link_1 = jobs.quick_add("profile", {"run": "r"}, None, one_waiting=True)
    link_2 = jobs.quick_add("patch", {"run": "r"}, None, one_waiting=True)  # no rule for a link
    user_1 = jobs.quick_add("profile", {"run": "s"}, 7, one_waiting=True)
    user_2 = jobs.quick_add("profile", {"run": "s"}, 8, one_waiting=True)
    with pytest.raises(QuotaExceeded):
        jobs.quick_add("profile", {"run": "s"}, 7, one_waiting=True)  # the users' rule stays
    assert [jobs.quick_ahead(t) for t in (user_1, user_2, link_1, link_2)] == [0, 1, 2, 3]
    assert jobs.quick_claim("w")["id"] == user_1
    assert [jobs.quick_ahead(t) for t in (user_2, link_1, link_2)] == [1, 2, 3]  # the running one counts
    user_3 = jobs.quick_add("estimate", {}, 9, one_waiting=True)  # a user who comes later still goes first
    assert jobs.quick_ahead(user_3) == 2 and jobs.quick_ahead(link_1) == 3
    claimed = []
    while (task := jobs.quick_claim("w")) is not None:
        claimed.append(task["id"])
    assert claimed == [user_2, user_3, link_1, link_2]
    (tmp_path / "local").mkdir()
    local = Jobs(str(tmp_path / "local"))
    tasks = [local.quick_add("estimate", {}) for _ in range(3)]
    assert [local.quick_ahead(t) for t in tasks] == [0, 1, 2]
    assert [local.quick_claim("w")["id"] for _ in tasks] == tasks


def test_quick_lane_idle_and_prompt(tmp_path, monkeypatch):
    """The idle quick lane only reads (no write transaction while nothing waits), and a task that
    arrives is answered within a few of its looks."""
    import subprocess
    import threading

    import jobs as jb
    jobs = Jobs(str(tmp_path))
    writes = []
    original = jb.Jobs._write

    def counted(self):
        writes.append(threading.current_thread().name)
        return original(self)
    monkeypatch.setattr(jb.Jobs, "_write", counted)
    monkeypatch.setitem(jb.QUICK, "noop", lambda data_dir, request, limits: {"ok": request["n"]})
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])  # the lane's "worker"
    lane = threading.Thread(target=jb.run_quick, args=(str(tmp_path), "w1", parent.pid), name="lane", daemon=True)
    try:
        lane.start()
        # A first task, not timed: its answer says the lane has imported search and looks at its table (a
        # fixed wait of 1.5 s stood for that, and the import took longer on a CI runner: the first timed
        # task then waited for it, red on Linux 2026-12-03)
        ready = jobs.quick_add("noop", {"n": -1})
        started = time.monotonic()
        while jobs.quick_take(ready) is None:
            assert time.monotonic() - started < 120
            time.sleep(0.05)
        writes.clear()
        time.sleep(1.5)  # 30 idle looks at the table
        assert "lane" not in writes
        for n in range(5):
            started = time.monotonic()
            task = jobs.quick_add("noop", {"n": n})
            while (answer := jobs.quick_take(task)) is None:
                assert time.monotonic() - started < 2
                time.sleep(0.01)
            assert answer == {"code": 200, "body": {"ok": n}} and time.monotonic() - started < 0.5
        assert writes.count("lane") == 5  # the claim of each task, nothing between
    finally:
        parent.kill()
        parent.wait()
        lane.join(10)
    assert not lane.is_alive()


def test_quick_lane_output_in_utf8(tmp_path):
    """The quick lane writes its stdout in UTF-8 whatever a redirected stdout's code page (a "spawn"
    process makes its own streams: fill_water's "sea 0.31 km²" broke every 3D view and profile of a
    run with water filling in a local app started with its output in a pipe, 2026-11-04), and an
    encoding error is an internal error (500), never the request's (400). PYTHONIOENCODING=cp1250:
    Windows' stdout in a pipe, on every OS."""
    import subprocess
    code = f"""
import json, subprocess, sys
sys.path.insert(0, {REPO!r})
import jobs as jb
jobs = jb.Jobs({str(tmp_path)!r})
jb.QUICK["bar"] = lambda data_dir, request, limits: print(
    "[Compute] filling sea and lakes: 3/3 (100%), part levels - done in 0s, sea 0.31 km², lakes 0.00 km²") or {{"ok": 1}}
def failing(data_dir, request, limits):
    raise UnicodeEncodeError("charmap", "km²", 2, 3, "character maps to <undefined>")
jb.QUICK["failing"] = failing
tasks = [jobs.quick_add("bar", {{}}), jobs.quick_add("failing", {{}})]
gone = subprocess.Popen([sys.executable, "-c", "pass"])  # the lane's worker: the lane ends after the tasks
gone.wait()
jb.run_quick({str(tmp_path)!r}, "w1", gone.pid)
print(json.dumps([jobs.quick_take(task) for task in tasks]))
"""
    env = {**os.environ, "PYTHONIOENCODING": "cp1250"}
    env.pop("PYTHONUTF8", None)
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=120, env=env)
    out, err = result.stdout.decode("utf-8"), result.stderr.decode("utf-8", "replace")
    assert result.returncode == 0, out + err
    assert "sea 0.31 km², lakes 0.00 km²" in out, out + err
    bar, failing = json.loads(out.strip().splitlines()[-1])
    assert bar == {"code": 200, "body": {"ok": 1}}, bar
    assert failing["code"] == 500 and failing["body"].startswith("internal error: UnicodeEncodeError"), failing
    assert "internal error, ref quick-" in err, err


def test_quick_wait_ends(tmp_path, monkeypatch):
    """The server waits for the quick lane at most the lane's time limit per task ahead and its own
    (plus QUICK_SLACK), and not after the client went away; either way it deletes its waiting task.
    A running task stays for the lane's own time limit (review B, poc_quick_wait)."""
    import requests
    monkeypatch.setattr(web, "QUICK_SLACK", 0.5)
    jobs = Jobs(str(tmp_path))
    jobs.register("busy-worker")  # a worker is alive, its quick lane never answers here
    headers = {"x-findaline-token": TOKEN}
    point = {"params": {"lat": 50.1, "lon": 19.7}}
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False, limits=Limits(quick_seconds=0.5))
    with TestClient(app, base_url=LOCAL) as client:
        ahead = jobs.quick_add("estimate", {})  # one task ahead: 2 x 0.5 + 0.5 s
        jobs.quick_claim("busy-worker")
        started = time.time()
        response = client.post("/api/estimate", json=point, headers=headers)
        assert response.status_code == 504 and "1.5 s" in response.text, response.text
        assert time.time() - started < 5
    assert [r[0] for r in jobs._db().execute("SELECT id FROM quick")] == [ahead]  # the running one stays
    jobs.quick_forget(ahead)
    assert [r[0] for r in jobs._db().execute("SELECT id FROM quick")] == [ahead]
    with _server(tmp_path) as port:  # the local app: no time limit, but the client goes away
        jobs.heartbeat("busy-worker")
        with pytest.raises(requests.Timeout):
            requests.post(f"http://127.0.0.1:{port}/api/estimate", json=point, headers=headers, timeout=1.5)
        deadline = time.time() + 10
        while jobs._db().execute("SELECT COUNT(*) FROM quick WHERE status = 'waiting'").fetchone()[0] \
                and time.time() < deadline:
            time.sleep(0.2)
        assert jobs._db().execute("SELECT COUNT(*) FROM quick WHERE status = 'waiting'").fetchone()[0] == 0


def test_job_events_capped(client, tmp_path):
    """/api/jobs/<id>/events gives the newest JOB_EVENTS_MAX messages and the last progress, not every
    event of a long job."""
    import jobs as jb
    jobs = client.app.state.jobs
    job = jobs.add({"params": {}, "geometry": None}, "long")
    for i in range(jb.JOB_EVENTS_MAX + 50):
        jobs.event(job, "info", f"line {i}")
        jobs.event(job, "progress", {"done": i})
    answer = client.get(f"/api/jobs/{job}/events").json()
    kinds = [e["kind"] for e in answer["events"]]
    assert kinds.count("progress") == 1 and kinds.count("info") == jb.JOB_EVENTS_MAX  # the oldest (status) left out
    assert answer["events"][-1]["data"] == {"done": jb.JOB_EVENTS_MAX + 49}  # the last progress
    assert answer["events"][-2]["data"] == f"line {jb.JOB_EVENTS_MAX + 49}" and answer["omitted"] == 51
    seqs = [e["seq"] for e in answer["events"]]
    assert seqs == sorted(seqs)


def test_time_limits(tmp_path, monkeypatch):
    """Limits come from FINDALINE_LIMIT_* (none by default); a phase over its limit gets its processes
    killed and its folder removed, and its job fails with "time limit"."""
    import pydantic
    assert Limits().download_seconds is None
    monkeypatch.setenv("FINDALINE_LIMIT_COMPUTE_SECONDS", "7200")
    assert Limits().compute_seconds == 7200 and Limits().phase_seconds("compute") == 7200
    monkeypatch.setenv("FINDALINE_LIMIT_QUICK_SECONDS", "-1")
    with pytest.raises(pydantic.ValidationError):
        Limits()
    monkeypatch.delenv("FINDALINE_LIMIT_QUICK_SECONDS")
    with _black_hole() as proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY"):
            monkeypatch.setenv(key, proxy)  # the processes of the worker inherit it
        monkeypatch.setenv("NO_PROXY", "")
        jobs = Jobs(str(tmp_path))
        job = jobs.add({"params": {"area": "osm:Nowhere at all"}, "geometry": None}, "hanging")
        scheduler = Scheduler(jobs, limits=Limits(download_seconds=3))
        scheduler.start()
        try:
            result = _wait(jobs, job, ("failed", "done", "cancelled"), 25)  # Nominatim would wait 30 s
        finally:
            scheduler.stop()
    assert result["status"] == "failed" and result["error"].startswith("time limit"), result
    assert not os.path.exists(jobs.folder(job))


def test_time_limit_of_osm_jobs(tmp_path, monkeypatch):
    """A job of an OSM extract has its own time limit (Limits.osm_seconds), not the download phase's."""
    with _black_hole() as proxy:
        for key in ("HTTP_PROXY", "HTTPS_PROXY"):
            monkeypatch.setenv(key, proxy)  # the Geofabrik index never comes
        monkeypatch.setenv("NO_PROXY", "")
        jobs = Jobs(str(tmp_path))
        job = jobs.add({"osm": {"action": "download", "region": "malta"}}, "OSM download: malta")
        scheduler = Scheduler(jobs, limits=Limits(download_seconds=1, osm_seconds=6))
        scheduler.start()
        try:
            assert _wait(jobs, job, ("downloading",))["status"] == "downloading"
            time.sleep(3)  # over the download phase's limit
            assert jobs.get(job)["status"] == "downloading"
            result = _wait(jobs, job, ("failed", "done", "cancelled"), 25)
        finally:
            scheduler.stop()
    assert result["status"] == "failed" and result["error"] == "time limit: the OSM extract job was stopped after 6 s"


def test_housekeeping(tmp_path):
    """Events of jobs finished long ago, answers nobody took, the work folders of ended jobs after a
    week and leftovers of estimates and profiles after a day are deleted; everything else stays."""
    jobs = Jobs(str(tmp_path))
    old, recent, running = (jobs.add({"params": {}, "geometry": None}, name) for name in ("old", "recent", "running"))
    jobs.set(old, "done")
    jobs.set(recent, "failed", error="x")
    jobs.set(running, "computing")
    with jobs._db() as db:
        db.execute("UPDATE jobs SET finished = '2020-01-01T00:00:00' WHERE id = ?", (old,))
    taken = jobs.quick_add("estimate", {})
    with jobs._db() as db:
        db.execute("UPDATE quick SET status = 'done', created = ? WHERE id = ?", (time.time() - 7200, taken))
    fresh = jobs.quick_add("estimate", {})
    awaited, orphan = jobs.quick_add("estimate", {}), jobs.quick_add("estimate", {})  # waiting 2 h and 2 days
    with jobs._db() as db:
        db.execute("UPDATE quick SET created = ? WHERE id = ?", (time.time() - 7200, awaited))
        db.execute("UPDATE quick SET created = ? WHERE id = ?", (time.time() - 2 * 86400, orphan))
    week_ago = time.time() - 8 * 86400
    folders = {name: tmp_path / "work" / kind / name for kind, name in (
        ("jobs", old), ("jobs", running), ("jobs", "unknown"), ("estimates", "a"), ("profiles", "b"))}
    for folder in folders.values():
        folder.mkdir(parents=True)
        os.utime(folder, (week_ago, week_ago))
    (tmp_path / "work" / "estimates" / "new").mkdir()
    Scheduler(jobs).housekeeping()
    assert jobs.events(0, old) == [] and jobs.events(0, recent) and jobs.events(0, running)
    assert jobs.get(old)["status"] == "done"  # the job stays
    remaining = {r[0] for r in jobs._db().execute("SELECT id FROM quick")}
    assert remaining == {fresh, awaited}  # a task someone may still wait for stays
    assert [n for n, f in folders.items() if f.exists()] == [running]
    assert (tmp_path / "work" / "estimates" / "new").exists()


def _clip_run(tmp_path, monkeypatch, *extra) -> str:
    """A run of the Żabi Koń clip (sag model) in the data folder tmp_path; its id."""
    import subprocess
    _offline(monkeypatch)
    runs = tmp_path / "runs"
    before = set(os.listdir(runs)) if runs.exists() else set()
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--surface-file", os.path.join(DATA, "zabi_kon_nmpt.tif"), "--northing", "254608", "--easting", "553966",
         "--radius", "150", "--model", "sag", "--water", "off", "--fill-gaps", "off", "--no-plot", "--yes",
         "--ortho", "never", "--data-dir", str(tmp_path), *extra],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=600, env=dict(os.environ))
    assert result.returncode == 0, result.stdout + result.stderr
    return next(d for d in set(os.listdir(runs)) - before if os.path.isfile(runs / d / "run.json"))


def _lines_of(tmp_path, run_id):
    """The rows of a run's lines as its data.js held them before store wave 4, made from its store
    (tests/old_scripts.py): row[:4] the anchors, [8] the length, [-1] the profile."""
    import old_scripts
    return old_scripts.data_js(tmp_path / "runs" / run_id)["lines"]


def test_profile_on_demand(tmp_path, monkeypatch):
    """A profile computed again from the cache equals the one the search saved."""
    # the fall zone of 3 m (the default until 2026-11-14): the first line, whose short piece the envelope's
    # table gives within 5 cm of the solver's own
    run_id = _clip_run(tmp_path, monkeypatch, "--fall-zone", "3")
    rows = _lines_of(tmp_path, run_id)
    app = web.create_app(str(tmp_path), token=TOKEN)  # profiles come from the worker's quick lane
    with TestClient(app, base_url=LOCAL) as client:
        for row in rows[:3]:
            line = ",".join(str(v) for v in row[:4])
            assert client.get(f"/api/profile?run={run_id}&line={line}").status_code == 403  # header needed
            response = client.get(f"/api/profile?run={run_id}&line={line}", headers={"x-findaline-profile": "1"})
            assert response.status_code == 200, response.text
            assert response.json() == row[-1]  # the smaller grid samples the same pixels
        assert client.get("/api/profile?run=..&line=1,2,3,4", headers={"x-findaline-profile": "1"}).status_code == 404

        # Two points measured on the map: a line shorter than --min-length gets the sag of its own span
        import numpy as np
        import sag
        lat1, lon1, lat2, lon2 = rows[0][:4]
        f = 15 / rows[0][8]
        line = f"{lat1},{lon1},{lat1 + (lat2 - lat1) * f},{lon1 + (lon2 - lon1) * f}"
        p = client.get(f"/api/profile?run={run_id}&line={line}", headers={"x-findaline-profile": "1"}).json()
        d, z = np.array(p["d"]), np.array(p["z"], dtype=float)
        assert 13 < d[-1] < 17
        rig = sag.Rigging(**json.loads((tmp_path / "runs" / run_id / "run.json").read_text("utf-8"))["params"]["rigging"])
        fractions, envelope = sag.envelope(d[-1], z[0] - z[-1], rig)
        limit = z[0] + (z[-1] - z[0]) * d / d[-1] - np.interp(d / d[-1], fractions, envelope) - rig.fall_zone
        assert p["min"][1] == pytest.approx(np.min((limit - z)[1:-1]), abs=0.05)  # between the anchors
        for far in (f"{lat1},{lon1},{lat1 + 0.1},{lon1}", f"{lat1},{lon1},{lat1},{lon1 + 0.000001}"):
            response = client.get(f"/api/profile?run={run_id}&line={far}", headers={"x-findaline-profile": "1"})
            assert response.status_code == 400 and ("km apart" in response.text or "too close" in response.text)


def test_osm_jobs(client, tmp_path):
    import json
    (tmp_path / "cache" / "osm").mkdir(parents=True, exist_ok=True)
    box = {"type": "Polygon", "coordinates": [[[14, 35.7], [14.7, 35.7], [14.7, 36.1], [14, 36.1], [14, 35.7]]]}
    (tmp_path / "cache" / "osm" / "geofabrik-index.json").write_text(json.dumps({"features": [
        {"properties": {"id": "europe", "name": "Europe"}, "geometry": box},
        {"properties": {"id": "malta", "name": "Malta", "parent": "europe"}, "geometry": box}]}))
    headers = {"x-findaline-token": TOKEN}
    response = client.post("/api/osm", json={"action": "download", "region": "europe"}, headers=headers)
    assert response.status_code == 400 and "continent" in response.text
    assert client.post("/api/osm", json={"action": "download", "region": "atlantis"}, headers=headers).status_code == 400
    assert client.post("/api/osm", json={"action": "update", "region": "malta"}, headers=headers).status_code == 400
    assert client.post("/api/osm", json={"action": "delete", "region": "malta"}, headers=headers).status_code == 400
    response = client.post("/api/osm", json={"action": "download", "region": "malta"}, headers=headers)
    assert response.status_code == 200
    jobs = Jobs(str(tmp_path))
    assert jobs.get(response.json()["id"])["title"] == "OSM download: malta"
    again = client.post("/api/osm", json={"action": "download", "region": "malta"}, headers=headers)
    assert again.status_code == 409  # already waiting
    jobs.set(response.json()["id"], "downloading")
    assert client.post("/api/osm", json={"action": "download", "region": "malta"}, headers=headers).status_code == 409
    jobs.set(response.json()["id"], "done")
    assert client.post("/api/osm", json={"action": "download", "region": "malta"}, headers=headers).status_code == 200


def test_run_again_and_edit(client, tmp_path):
    jobs = Jobs(str(tmp_path))
    request = {"params": {"name": "Cliff", "radius": 300}, "geometry": {"type": "Point", "coordinates": [14.2, 36.0]}}
    job = jobs.add(request, "Cliff")
    headers = {"x-findaline-token": TOKEN}
    assert client.post(f"/api/jobs/{job}/again", headers=headers).status_code == 409   # still queued
    assert client.post(f"/api/jobs/{job}/again").status_code == 403                    # no token
    jobs.set(job, "failed", error="interrupted")
    again = client.post(f"/api/jobs/{job}/again", headers=headers).json()["id"]
    assert client.post(f"/api/jobs/{again}/again", headers=headers).status_code == 409  # the copy waits
    jobs.set(again, "done")
    twice = client.post(f"/api/jobs/{again}/again", headers=headers).json()["id"]
    assert jobs.get(again)["title"] == jobs.get(twice)["title"] == "Cliff (again)"
    assert json.loads(jobs.get(twice)["request"]) == request
    detail = client.get(f"/api/jobs/{job}").json()
    assert detail["request"] == request and detail["status"] == "failed"
    assert client.get("/api/jobs/nothing").status_code == 404
    osm_job = jobs.add({"osm": {"action": "download", "region": "malta"}}, "OSM download: malta")
    jobs.set(osm_job, "done")
    copy = client.post(f"/api/jobs/{osm_job}/again", headers=headers).json()["id"]
    assert json.loads(jobs.get(copy)["request"]) == {"osm": {"action": "download", "region": "malta"}}


def test_remove_a_cancelled_search_locally(client, tmp_path):
    """The local app: a cancelled search (cancelled while waiting, and while running through its worker) is
    removed from the list with POST /api/jobs/<id>/remove (with the page's token); the local user's list, an
    administrator's, keeps it marked (removed_at), so the page leaves its card out. A failed or waiting search is
    refused with a code of the catalogue; a second removal answers ok; the job's row stays."""
    import messages
    jobs = Jobs(str(tmp_path))
    request = {"params": {"name": "Cliff", "radius": 300}, "geometry": {"type": "Point", "coordinates": [14.2, 36.0]}}
    headers = {"x-findaline-token": TOKEN}
    waiting, running, failed = (jobs.add(request, name) for name in ("Waiting", "Running", "Failed"))
    assert client.post(f"/api/jobs/{waiting}/remove", headers=headers).status_code == 409  # still waiting
    assert client.delete(f"/api/jobs/{waiting}", headers=headers).status_code == 200      # cancelled at once
    jobs.set(running, "computing")
    jobs.set(running, "cancelled", when=("computing",))  # as the worker does after cancel_requested
    jobs.set(failed, "failed", error="interrupted")
    refused = client.post(f"/api/jobs/{failed}/remove", headers=headers)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "job_not_cancelled"
    assert refused.json()["detail"]["message"] == messages.text("error.job_not_cancelled")
    assert client.post(f"/api/jobs/{waiting}/remove").status_code == 403  # no token
    for job in (waiting, running):
        assert client.post(f"/api/jobs/{job}/remove", headers=headers).json() == {"ok": True}
        assert client.post(f"/api/jobs/{job}/remove", headers=headers).json() == {"ok": True}  # again: harmless
    listed = {j["id"]: j for j in client.get("/api/jobs").json()["jobs"]}
    assert listed[waiting]["removed_at"] and listed[running]["removed_at"] and not listed[failed]["removed_at"]
    assert {jobs.get(j)["status"] for j in (waiting, running)} == {"cancelled"}  # the rows stay as they were
    assert client.post("/api/jobs/nothing/remove", headers=headers).status_code == 404


def test_run_deleted_by_hand_locally(client, tmp_path):
    """The local app has no run deletion: a run is deleted in the runs folder. Its finished job is then listed with
    run_gone (the page shows no card for it) at every listing after, not only once; the run put back, it is listed
    as before. Nothing is stored for it."""
    import shutil
    jobs = Jobs(str(tmp_path))
    job = jobs.add({"params": {"radius": 300}, "geometry": None}, "Saved")
    run = tmp_path / "runs" / "2026-11-17_100000_Saved_0000000000000001"
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}")
    jobs.set(job, "done", run_id=run.name)
    gone = lambda: {j["id"]: j["run_gone"] for j in client.get("/api/jobs").json()["jobs"]}[job]  # noqa: E731
    assert gone() is False
    shutil.move(run, tmp_path / "aside")  # deleted by hand (or moved away)
    assert gone() is True and gone() is True and jobs.get(job)["removed_at"] is None
    shutil.move(tmp_path / "aside", run)
    assert gone() is False


def test_sag_requests_keep_their_fall_zone(tmp_path):
    """jobs.sqlite of version 16 gets migration 17: a sag request without a fall zone (the form leaves out a
    value equal to the default) gets the 3 m it was made with, before the default became 6 m (2026-11-14), so
    "search again" and a waiting job search it as before; a sag request with its own value, a formula request,
    an OSM extract and a request that is no JSON stay byte for byte."""
    import sqlite3

    import cache
    import jobs as jb
    import params as pm
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:16])
    point = {"lat": 50.1, "lon": 19.7, "radius": 300}
    texts = {"sag": json.dumps({"params": {**point, "model": "sag"}, "geometry": None}),
             "sag 4": json.dumps({"params": {**point, "model": "sag", "fall_zone": 4}, "geometry": None}),
             "formula": json.dumps({"params": point, "geometry": None}),
             "extract": json.dumps({"osm": {"action": "download", "region": "malta"}}),
             "broken": "{not json"}
    for name, text in texts.items():
        db.execute("INSERT INTO jobs (id, created, status, request, title) VALUES (?, '2026-10-01T10:00:00+00:00', "
                   "'done', ?, ?)", (name, text, name))
    db.commit()
    db.close()
    jobs = Jobs(str(tmp_path))
    stored = {name: jobs.get(name)["request"] for name in texts}
    assert json.loads(stored["sag"]) == {"params": {**point, "model": "sag", "fall_zone": 3}, "geometry": None}
    assert all(stored[name] == texts[name] for name in ("sag 4", "formula", "extract", "broken"))
    assert pm.SearchParams(**point).fall_zone == 6
    assert jb.search_params(json.loads(stored["sag"])).fall_zone == 3
    assert jb.search_params(json.loads(stored["sag 4"])).fall_zone == 4
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 17
    jb._sag_fall_zone(db)  # the step once more: nothing changes
    assert dict(db.execute("SELECT id, request FROM jobs")) == stored
    db.close()
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        again = client.post("/api/jobs/sag/again", headers={"x-findaline-token": TOKEN}).json()["id"]
    assert jb.search_params(json.loads(jobs.get(again)["request"])).fall_zone == 3


EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

@contextlib.contextmanager
def _server(data_dir, start_scheduler: bool = False):
    """The app on a real server (uvicorn in a thread) over the data folder; yields its port. The port is held from
    its pick to the server's stop, and a server that does not start fails with its reason (tools/held_port.py)."""
    with HeldPort() as held:
        port = held.port
        app = web.create_app(str(data_dir), token=TOKEN, port=port, start_scheduler=start_scheduler)
        with held.serve(app):
            yield port


@pytest.fixture
def held():
    """A port held for the whole test (tools/held_port.py): `held.port` is known before the app is made,
    `held.start(app)` serves the app there, and the port is given back at the test's end in every path."""
    with HeldPort() as port:
        yield port


def test_web_on_a_free_port(tmp_path):
    """`findaline.py web --port 0`: the app binds a free port itself, makes its local origins with that port and
    names it in its first line once bound; the page answers there, and a change from that origin with the page's
    token is accepted (an origin of another port is not). An app that ends before its line fails the test at once, with
    its exit code and output (held_port.ChildLines). Stopped with its process tree."""
    import re
    import subprocess

    import requests

    from held_port import ChildLines
    process = subprocess.Popen(
        [sys.executable, "findaline.py", "web", "--port", "0", "--no-browser", "--no-worker", "--data-dir",
         str(tmp_path)], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    lines = ChildLines(process)
    session = requests.Session()
    session.trust_env = False  # no proxy for this computer's own port
    try:
        line = lines.line(0, wait=120)  # the app's first line, after the bind
        named = re.fullmatch(r"Find-a-Line is running at http://127\.0\.0\.1:(\d+)/ \(close this window or press "
                             r"Ctrl\+C to stop it\)", line.strip())
        assert named and int(named.group(1)) != 0, line
        site = f"http://127.0.0.1:{named.group(1)}"
        deadline = time.monotonic() + 120
        while True:  # bound at once, listening once the app has started
            try:
                home = session.get(site + "/", timeout=5)
                break
            except requests.ConnectionError:
                assert process.poll() is None and time.monotonic() < deadline, \
                    f"the app did not answer (exit code {process.poll()}): {lines.lines[-20:]}"
                time.sleep(0.2)
        assert home.status_code == 200
        token = re.search(r'<meta name="findaline-token" content="([^"]+)">', home.text).group(1)
        change = {"x-findaline-token": token, "content-type": "application/json"}
        added = session.post(site + "/api/favourites/folders", data='{"name": "Tatras"}',
                             headers={**change, "origin": site})
        assert added.status_code == 200, added.text
        foreign = session.post(site + "/api/favourites/folders", data='{"name": "Tatras"}',
                               headers={**change, "origin": "http://127.0.0.1:9"})
        assert foreign.status_code == 403 and foreign.json() == {"detail": "foreign or missing Origin"}
    finally:
        lines.stop()


def test_web_on_a_given_port_as_before(tmp_path, monkeypatch, capsys):
    """`findaline.py web --port N` and the default port, as before `--port 0`: nothing is bound beforehand,
    uvicorn.run binds N itself, the first line names N and the app's origins hold N (a change from that origin
    passes the Origin check and is refused for its missing token only)."""
    import uvicorn
    from fastapi.testclient import TestClient
    served = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: served.append((app, kw)))
    monkeypatch.setattr(web, "free_socket", lambda host: pytest.fail("a port bound before uvicorn.run"))
    for args, port in ((["--port", "8799"], 8799), ([], web.PORT)):
        assert web.main(["--data-dir", str(tmp_path), "--no-browser", "--no-worker", *args]) == 0
        (app, kw), = served
        served.clear()
        assert (kw["host"], kw["port"]) == ("127.0.0.1", port)
        assert capsys.readouterr().out == (f"Find-a-Line is running at http://127.0.0.1:{port}/ (close this window "
                                           f"or press Ctrl+C to stop it)\n")
        with TestClient(app, base_url=f"http://127.0.0.1:{port}") as client:
            for origin, detail in ((f"http://127.0.0.1:{port}", "missing or wrong token"),
                                   ("http://127.0.0.1:9", "foreign or missing Origin")):
                refused = client.post("/api/favourites/folders", json={"name": "Tatras"}, headers={"origin": origin})
                assert refused.status_code == 403 and refused.json() == {"detail": detail}


def test_event_stream(tmp_path, monkeypatch):
    """/api/events sends the events after Last-Event-ID (or `since`) with their ids, and keep-alive
    comments while nothing happens."""
    import http.client
    monkeypatch.setattr(web, "PING", 1)
    jobs = Jobs(str(tmp_path))
    jobs.add({"params": {}, "geometry": None}, "first")
    seen = jobs.last_seq()
    second = jobs.add({"params": {}, "geometry": None}, "second")
    with _server(tmp_path) as port:
        for headers, url in (({"Last-Event-ID": str(seen)}, "/api/events"), ({}, f"/api/events?since={seen}")):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            connection.request("GET", url, headers=headers)
            response = connection.getresponse()
            assert response.status == 200 and response.getheader("content-type").startswith("text/event-stream")
            # Up to a keep-alive and the worker's line, which follows the events the stream catches up with;
            # up to the first keep-alive alone was too short on a busy machine (written on its own timer, a
            # ping came before the events: test_public.py's test_event_stream_per_user)
            lines, started = [], time.time()
            while not (any(line.startswith(":") for line in lines) and any('"kind": "worker"' in line for line in lines)) \
                    and time.time() - started < 15:
                lines.append(response.fp.readline().decode("utf-8").rstrip("\r\n"))
            connection.close()
            data = [json.loads(line[5:]) for line in lines if line.startswith("data:")]
            assert {"kind": "worker", "data": {"alive": False}} in data, lines  # sent without an id
            data = [e for e in data if "seq" in e]
            assert [(e["job"], e["data"]["title"]) for e in data] == [(second, "second")], lines
            assert f"id: {data[0]['seq']}" in lines and data[0]["seq"] > seen
            assert any(line.startswith(":") for line in lines), lines  # the keep-alive


def _edge_page(tmp_path, page: str, start_scheduler: bool = False, size: str = "", profile: str = "edge") -> str:
    """The DOM of a page of the app (a path on a real server over tmp_path) after headless Edge ran its scripts
    (`size`: the window's "width,height"; Edge's headless window is at least about 500 px wide)."""
    import subprocess
    with _server(tmp_path, start_scheduler) as port:
        return subprocess.run(
            [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / profile}", "--no-first-run",
             *edge_offline(), *([f"--window-size={size}"] if size else []),
             "--virtual-time-budget=60000", "--dump-dom", f"http://127.0.0.1:{port}/{page}"],
            capture_output=True, text=True, encoding="utf-8", timeout=180).stdout


# The intros of the app (ui/Intro.tsx) put away, so that no dialog covers a test's page
INTROS_SEEN = """
try { for (const name of ["search", "result"]) localStorage.setItem("findaline.intro." + name, "seen"); } catch (e) {}
"""

# Loaded first on a test page: records every violation of the Content-Security-Policy and
# writes them into <pre id="csp"> after 30 s (virtual time); the intros put away (INTROS_SEEN); the place map's
# first view pinned to Żabi Koń at zoom 13 (tools/start_view.py: before the remembered view its only start)
CSP_STUB = INTROS_SEEN + start_view.SCRIPT + """
window.CSP_VIOLATIONS = [];
document.addEventListener("securitypolicyviolation", (e) => CSP_VIOLATIONS.push(
  e.violatedDirective + " " + e.blockedURI + " " + (e.sample || "")));
setTimeout(() => {
  const out = document.createElement("pre");
  out.id = "csp";
  out.textContent = JSON.stringify(CSP_VIOLATIONS);
  document.body.appendChild(out);
}, 30000);
"""


def _violations(dom: str) -> list:
    import re
    found = re.search(r'<pre id="csp">(.*?)</pre>', dom, re.S)
    assert found, dom[-2000:]
    return json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<")
                      .replace("&gt;", ">"))


# Before the app: no event stream (headless Edge would wait for it), a fixed estimate
APP_STUBS = CSP_STUB + """
window.EventSource = class { constructor() {} close() {} };
const realFetch = window.fetch;
window.fetch = (url, init) => String(url).startsWith("/api/estimate")
  ? Promise.resolve(new Response(JSON.stringify({source: "test", resolution: 1, km2: 1, tiles: 1, download_mb: 0,
      work_gb: 0, reasons: [], messages: [], area: null}), {headers: {"content-type": "application/json"}}))
  : realFetch(url, init);
"""

APP_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  const box = (w, s, e, n) => ({type: "Feature", properties: {},
    geometry: {type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}});
  const shapes = {type: "FeatureCollection", features: [box(19.70, 50.10, 19.71, 50.11),
    box(19.705, 50.105, 19.715, 50.115), box(19.80, 50.10, 19.81, 50.11)]};  // two overlap
  const say = (what) => { out.textContent += what + " | "; };
  const areas = () => (document.querySelector(".s-areas") || {}).textContent || "none";
  const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
  const wait = (ok, then, tries = 100) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 100)
                                                    : say("timeout");
  wait(() => window.FINDALINE_PLACE && button("Area"), () => {
    button("Area").click();
    setTimeout(() => {
      const place = window.FINDALINE_PLACE;
      place.loadDrawn(shapes);
      wait(() => areas() !== "none", () => {
        say(areas());
        button("Clear the place").click();
        wait(() => areas() === "none", () => {
          say(areas() + ", drawn " + (place.drawnAreas() ? "yes" : "no"));
          place.loadDrawn(shapes);
          wait(() => button("Start search") && !button("Start search").disabled, () => {
            button("Start search").click();
            wait(() => !location.hash.startsWith("#new"), () => say("started: " + location.hash));
          });
        });
      });
    }, 200);
  });
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_app_counts_and_clears_areas(tmp_path):
    """The new search counts separate drawn areas (overlapping shapes are one), "Clear the place"
    removes them, and a search starts with all the shapes drawn again."""
    import re
    import urllib.request
    folder = tmp_path / "runs" / "apptest"
    folder.mkdir(parents=True)
    (folder / "stubs.js").write_text(APP_STUBS, encoding="utf-8")
    (folder / "test.js").write_text(APP_SCRIPT, encoding="utf-8")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text
    (folder / "index.html").write_text(page.replace(
        '<script src="/app/app.js"></script>',
        '<script src="stubs.js"></script><script src="/app/app.js"></script><script src="test.js"></script>'),
        encoding="utf-8")
    dom = _edge_page(tmp_path, "runs/apptest/index.html#new")
    text = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1)
    drawn, cleared, started = text.split(" | ")[:3]
    assert drawn.startswith("2 separate areas (3 shapes"), text
    assert cleared == "none, drawn no", text
    assert started.startswith("started: "), text
    assert _violations(dom) == []  # style-src 'self': no inline styles in the app
    jobs = Jobs(str(tmp_path))
    queued = jobs.all()
    assert len(queued) == 1
    assert len(json.loads(jobs.get(queued[0]["id"])["request"])["geometry"]["features"]) == 3


AREA_FILES = {
    "crag.kml": """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<Placemark><name>Crag</name><Polygon><outerBoundaryIs><LinearRing><coordinates>
19.7522,50.1546,0 19.7590,50.1546,0 19.7590,50.1580,0 19.7522,50.1580,0 19.7522,50.1546,0
</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
<Placemark><name>Rock</name><Point><coordinates>19.7545,50.1590,0</coordinates></Point></Placemark>
</Document></kml>""",
    "walk.gpx": """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1"><trk><name>Walk</name><trkseg>
<trkpt lat="50.1550" lon="19.7530"><time>2026-10-27T10:00:00Z</time></trkpt>
<trkpt lat="50.1560" lon="19.7550"><time>2026-10-27T10:05:00Z</time></trkpt>
<trkpt lat="50.1570" lon="19.7560"><time>2026-10-27T10:10:00Z</time></trkpt>
</trkseg></trk></gpx>""",
}

FILES_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  const say = (what) => { out.textContent += what + " | "; };
  const button = (text) => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
  const where = () => (document.querySelector(".s-where") || {}).textContent || "";
  const help = (name) => { const at = where().indexOf(name + ": "); return at < 0 ? "" : where().slice(at).split(" shapes")[0] + " shapes"; };
  const wait = (ok, then, tries = 100) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 100)
                                                    : say("timeout: " + where());
  const load = (name, then) => {
    const input = document.querySelector("input.s-file");
    const files = new DataTransfer();
    files.items.add(new File([FILES[name]], name));
    input.files = files.files;
    input.dispatchEvent(new Event("change", {bubbles: true}));
    wait(() => help(name), () => { say(help(name)); then(); });
  };
  wait(() => window.FINDALINE_PLACE && button("File"), () => {
    button("File").click();
    setTimeout(() => load("crag.kml", () => load("walk.gpx", () => {
      wait(() => button("Start search") && !button("Start search").disabled, () => {
        button("Start search").click();
        wait(() => !location.hash.startsWith("#new"), () => say("started"));
      });
    })), 200);
  });
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_app_reads_area_files(tmp_path):
    """KML and GPX files are read in the browser (togeojson); the server takes the shapes as the
    geometry of the job (there is no upload endpoint any more)."""
    import re
    folder = tmp_path / "runs" / "apptest"
    folder.mkdir(parents=True)
    (folder / "stubs.js").write_text(APP_STUBS, encoding="utf-8")
    (folder / "test.js").write_text("const FILES = " + json.dumps(AREA_FILES) + ";\n" + FILES_SCRIPT, encoding="utf-8")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text
        assert client.post("/api/area-file", headers={"x-findaline-token": TOKEN}).status_code in (404, 405)
    (folder / "index.html").write_text(page.replace(
        '<script src="/app/app.js"></script>',
        '<script src="stubs.js"></script><script src="/app/app.js"></script><script src="test.js"></script>'),
        encoding="utf-8")
    dom = _edge_page(tmp_path, "runs/apptest/index.html#new")
    text = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1)
    assert text.count(" | ") >= 3, text
    kml, gpx, started = text.split(" | ")[:3]
    assert kml.startswith("crag.kml: 2 shapes"), text
    assert gpx.startswith("walk.gpx: 1 shapes"), text
    assert started == "started", text
    queued = Jobs(str(tmp_path)).all()
    assert len(queued) == 1 and queued[0]["title"] == "drawn area"
    geometry = json.loads(Jobs(str(tmp_path)).get(queued[0]["id"])["request"])["geometry"]
    assert [f["geometry"]["type"] for f in geometry["features"]] == ["LineString"]
    assert geometry["features"][0]["geometry"]["coordinates"][0][:2] == [19.753, 50.155]


XSS_NAME = "<img src=x onerror=window.XSS=1>"

# Between data.js and the viewer: credits as a run records them, one with markup in its texts
CREDITS_HEAD = {
    "attribution": [
        {"data": "FABDEM V1-2", "attribution": "FABDEM V1-2 © University of Bristol", "licence": "CC BY-NC-SA 4.0",
         "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/", "notice": ""},
        {"data": "Bad", "attribution": "<img src=x onerror=window.XSS=1>", "licence": "<b>x</b>",
         "url": "javascript:window.XSS=2", "notice": ""}],
    "ortho": {"name": "Ortho test", "url": None, "layer": "", "cache": None,
              "attribution": "<img src=x onerror=window.XSS=3> © Test", "attribution_url": "https://example.invalid/terms",
              "base": {"url": "https://example.invalid/{z}/{x}/{y}.jpg", "max_zoom": 18}}}

# The steps of a test of a run's map.html (the result view of the app, result/view/ResultColumns): each step
# runs when its page shows what it waits for; the result (or where it stopped) goes into <pre id="result">
MAP_HELPERS = """
const out = document.createElement("pre");
out.id = "result";
const result = {};
const done = () => { out.textContent = JSON.stringify(result); document.body.appendChild(out); };
let step = "";
const show = () => { result.at = step; done(); };  // what was seen so far, should the page's time run out
window.addEventListener("error", (e) => { result.error = e.message; show(); });
window.addEventListener("unhandledrejection", (e) => { result.error = String(e.reason); show(); });
const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
const text = (s) => ($(s) || {}).textContent || "";
const button = (label) => $$("button").find((b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label);
const rows = () => $$(".c-col-list .r-rows > .r-spot > .r-row");
const model = () => window.FINDALINE_RESULT && window.FINDALINE_RESULT.model;
const later = (then, ms = 300) => setTimeout(then, ms);
const wait = (ok, then, tries = 150) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 200)
                                                  : (result.timeout = step, done());
const run = (steps) => {
  const names = Object.keys(steps);
  const go = (k) => { if (k >= names.length) { step = "end"; return show(); } step = names[k]; show(); steps[step](() => go(k + 1)); };
  go(0);
};
const backs = () => $$(".c-back").map((b) => b.getAttribute("aria-label") || b.textContent.trim());
const credits = () => {
  const control = $(".leaflet-control-attribution");
  return {text: control.textContent, links: $$(".leaflet-control-attribution a").map((a) => a.getAttribute("href")),
          imgs: control.querySelectorAll("img").length};
};
"""

# A map served by the app (with its worker: profiles and measuring)
MAP_SCRIPT = MAP_HELPERS + """
const saved = () => fetch("/api/runs/" + encodeURIComponent(model().runId) + "/favourites").then((r) => r.json());
const until = (count, then, tries = 30) => saved().then((body) => body.lines.length === count || !tries
  ? then(body) : later(() => until(count, then, tries - 1)));
run({
  linked(next) { wait(() => model() && $(".r-note"), () => {
    // the map was opened with #line= of a line hidden by the filters: the note clears them and opens it
    result.back = backs();
    result.credits = credits();
    result.creditsFolded = {button: getComputedStyle($(".u-credits-toggle")).display,
                            credits: getComputedStyle($(".u-credits")).display};
    result.note = text(".r-note");
    button("clear filters").click();
    wait(() => rows().length, () => {
      result.linked = model().selected ? model().lineLink(model().selected.line) : null;
      result.hashKept = decodeURIComponent(location.hash);
      result.spots = model().shown.spots;
      result.summary = text(".r-summary-count");
      next();
    });
  }); },
  layers(next) {
    // the base layers (no Esri), the orthophoto's attribution as a link to its terms
    const label = (name) => $$(".leaflet-control-layers-base label").find((l) => l.textContent.trim() === name);
    result.layers = $$(".leaflet-control-layers-base label").map((l) => l.textContent.trim());
    label("Ortho test").querySelector("input").click();
    later(() => {
      result.orthoCredits = credits();
      label("OpenTopoMap").querySelector("input").click();
      next();
    });
  },
  select(next) {
    // the linked line is selected: until the page is drawn again, the details are still its own
    rows()[0].click();
    wait(() => rows()[0].getAttribute("aria-selected") === "true" && $(".c-col-details .r-dtitle")
                && $(".r-card .fal-profile-title"), () => {
      result.profile = text(".r-card .fal-profile-title");
      result.hash = decodeURIComponent(location.hash) === "#line=" + model().lineLink(model().selected.line);
      // the profile's card over the bottom of the map, 12 px from its edges, the attribution above it (once the
      // card's new size was observed)
      const card = () => $(".r-card").getBoundingClientRect();
      const above = () => $(".leaflet-bottom.leaflet-right").getBoundingClientRect().bottom <= card().top + 1;
      const settled = (tries) => above() || !tries ? record() : later(() => settled(tries - 1), 200);
      const record = () => {
        const col = $(".c-col-map").getBoundingClientRect(), box = card();
        result.card = {insets: [box.left - col.left, col.right - box.right, col.bottom - box.bottom].map(Math.round),
                       inDetails: !!$(".c-col-details .r-dock"), attributionAbove: above()};
        // while the card is shown the data credits fold behind their button, as on a phone
        result.creditsWithCard = {button: getComputedStyle($(".u-credits-toggle")).display,
                                  credits: getComputedStyle($(".u-credits")).display};
        next();
      };
      settled(25);
    });
  },
  favourite(next) {
    result.favouritesOn = model().favouritesOn;
    $(".c-col-details .r-fav").click();
    wait(() => $(".r-pop .r-folder"), () => { $(".r-pop .r-folder").click(); until(1, (body) => {
      result.favourite = body.lines[0] === model().lineLink(model().selected.line);
      next();
    }); });
  },
  downloads(next) {
    result.download = !!button("Download");  // a run's map.html has no token: no Download (RunActions mayExport)
    next();
  },
  compare(next) {
    button("Compare").click();
    wait(() => $(".r-other input"), () => {
      result.others = $$(".r-other").map((o) => o.textContent);
      $(".r-other input").click();
      wait(() => model().others.size === 1, () => {
        result.otherLines = [...model().others.values()][0].count;
        result.xss = window.XSS || null;
        result.imgs = $$(".r-others img").length;
        button("Compare").click();
        next();
      });
    });
  },
  measure(next) {
    const map = window.FINDALINE_MAP, l = model().lineAt(0);
    button("Measure").click();
    map.fire("click", {latlng: {lat: l.lat1, lng: l.lon1}});
    map.fire("click", {latlng: {lat: l.lat2, lng: l.lon2}});
    wait(() => text(".r-card .fal-profile-title").startsWith("Measured"), () => {
      result.measured = text(".r-card .fal-profile-title");
      result.measuredFacts = text(".r-card .r-facts");  // the card's bar: the verdict first
      result.expectedLength = l.len.toFixed(0);
      model().select(null);  // nothing selected while measuring: the details say what to do
      later(() => {
        result.measuringHint = [text(".c-col-details .c-pick"), text(".r-card .fal-profile-title").startsWith("Measured")];
        next();
      });
    });
  },
});
"""


def store_with(folder, head: dict | None = None, first: dict | None = None):
    """The run's lines.arrow with the keys `head` set in its head and the first line's values `first` ({the store's
    column: the value}, scaled by the column's decimals) set: what a test once changed in data.js before the page read
    it. run.json's block "store" is kept (the page checks no digest)."""
    import pyarrow as pa
    import linestore
    path = str(folder / linestore.LINES_FILE)
    with pa.OSFile(path, "rb") as f:
        table = pa.ipc.open_file(f).read_all()
    meta = json.loads(table.schema.metadata[linestore.META_KEY])
    meta["head"].update(head or {})
    for name, value in (first or {}).items():
        k = table.schema.get_field_index(name)
        field = table.schema.field(k)
        decimals = (field.metadata or {}).get(b"decimals")
        values = table.column(k).to_pylist()
        values[0] = round(value * 10 ** int(decimals)) if decimals else value
        try:
            array = pa.array(values, type=field.type)
        except (OverflowError, pa.ArrowInvalid):  # beyond the column's narrow integers: int32, as the store widens
            field = field.with_type(pa.int32())
            array = pa.array(values, type=field.type)
        table = table.set_column(k, field, array)
    linestore._write_file(path, table.replace_schema_metadata(
        {linestore.META_KEY: json.dumps(meta, ensure_ascii=False).encode("utf-8")}))


def _map_page(folder, name: str, script: str, before_data: str = "", head: dict | None = None,
              first: dict | None = None) -> str:
    """A copy of the run's map.html with test scripts (`before_data` first in its head, `script` at the end; today's
    page pinned before them: tools/today_page.py); its file name. The page reads the run's store over http; `head`
    and `first` change the store first (store_with)."""
    if head or first:
        store_with(folder, head, first)
    page = (folder / "map.html").read_text(encoding="utf-8")
    assert "<style" not in page and " style=" not in page and 'src="data.js"' not in page
    for suffix, content in (("before", today_page.SCRIPT + before_data), ("test", script)):
        (folder / f"{name}_{suffix}.js").write_text(content, encoding="utf-8")
    (folder / f"{name}.html").write_text(
        page.replace("<head>", f'<head><script src="{name}_before.js"></script>')
            .replace("</body>", f'<script src="{name}_test.js"></script></body>'), encoding="utf-8")
    return f"{name}.html"


def _result_in(dom: str) -> dict:
    import html
    import re
    found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert found, dom[-3000:]
    return json.loads(html.unescape(found.group(1)))


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_run_map(tmp_path, monkeypatch):
    """A run's map.html served by the app shows the app's result view (C's columns): the way back to the app, the
    credits of its data as text (no markup, http(s) links only, ATTRIBUTION.txt), #line= of a line hidden by the
    filters named and opened, a row selects its line (the details' column, the profile in its card over the bottom
    of the map with the attribution above it and the data credits folded behind their button, the hash), a favourite kept by the server, no
    Download (a map.html has no token), another run (named like an HTML tag) compared, measuring; no CSP violations. On a desktop the
    data credits are not folded while no card is shown; without ESRI_API_KEY no satellite layer."""
    monkeypatch.delenv("ESRI_API_KEY", raising=False)
    monkeypatch.setattr("settings.SECRETS_DIR", str(tmp_path / "no-secrets"))
    run_id = _clip_run(tmp_path, monkeypatch)
    other = _clip_run(tmp_path, monkeypatch, "--name", XSS_NAME, "--easting", "554066")  # lines of its own
    row = _lines_of(tmp_path, run_id)[3]
    folder = tmp_path / "runs" / run_id
    assert (folder / "ATTRIBUTION.txt").exists()
    filters = 'localStorage.setItem("findaline.filters", \'{"lenMin": 100000}\');'
    page = _map_page(folder, "map_test", MAP_SCRIPT, before_data=CSP_STUB + filters, head=CREDITS_HEAD)
    line = ",".join(str(v) for v in row[:4])
    dom = _edge_page(tmp_path, f"runs/{run_id}/{page}#line={line}", start_scheduler=True, size="1280,800")
    r = _result_in(dom)
    assert "timeout" not in r and r["at"] == "end", r
    assert r["summary"].startswith(f"{r['spots']} spots") and r["back"] == ["Find-a-Line"], r
    assert "Data: FABDEM V1-2 © University of Bristol (CC BY-NC-SA 4.0)" in r["credits"]["text"], r
    assert "<img src=x onerror=window.XSS=1> (<b>x</b>)" in r["credits"]["text"], r
    links = r["credits"]["links"]
    assert "https://creativecommons.org/licenses/by-nc-sa/4.0/" in links and "ATTRIBUTION.txt" in links, r
    assert not any(link.startswith("javascript") for link in links if link) and r["credits"]["imgs"] == 0, r
    assert "resampled and combined onto a working grid (changed)" in r["credits"]["text"], r
    assert {"https://www.openstreetmap.org/copyright", "https://www.openstreetmap.org/fixthemap"} <= set(links), r
    assert r["layers"] == ["OpenTopoMap", "OpenStreetMap", "Ortho test"], r
    assert r["creditsFolded"] == {"button": "none", "credits": "inline"}, r
    assert "<img src=x onerror=window.XSS=3> © Test" in r["orthoCredits"]["text"], r
    assert "https://example.invalid/terms" in r["orthoCredits"]["links"] and r["orthoCredits"]["imgs"] == 0, r
    assert r["note"].startswith("The line of the link is hidden by the filters"), r
    assert r["linked"] == line and r["hashKept"] == "#line=" + line, r
    assert r["profile"].startswith("Profile: ") and r["hash"], r
    assert r["card"] == {"insets": [12, 12, 12], "inDetails": False, "attributionAbove": True}, r
    assert r["creditsWithCard"]["button"] != "none" and r["creditsWithCard"]["credits"] == "none", r
    assert r["favouritesOn"] and r["favourite"], r
    assert r["download"] is False, r
    assert len(r["others"]) == 1 and XSS_NAME in r["others"][0], r
    assert r["otherLines"] > 0 and r["xss"] is None and r["imgs"] == 0, r
    assert r["measured"].startswith(f"Measured: {r['expectedLength']} m"), r
    import re
    assert re.match(r"(does not fit|fits over terrain only|fits); min\. clearance: ", r["measuredFacts"]), r
    assert r["measuringHint"] == ["Select a line on the map or in the list.", True], r
    assert _violations(dom) == []
    # no runs/index.html since store wave 4 (the app lists the runs); runs.js lists both, the name as JSON
    assert not (tmp_path / "runs" / "index.html").exists()
    # nor its stylesheet since store wave 4's item 5 (runs/index.html went with deploy 1)
    assert not os.path.exists(tmp_path / "runs" / "_viewer" / "index.css")
    listed = (tmp_path / "runs" / "runs.js").read_text(encoding="utf-8")
    assert other in listed and json.dumps(XSS_NAME, ensure_ascii=False) in listed


# A map on a phone's width with the satellite map's key: the data credits folded behind their button, the tile
# credits in sight, the Esri layer with the key in its tiles' address and Esri's credit
PHONE_CREDITS_SCRIPT = MAP_HELPERS + """
const shown = (e) => !!e && getComputedStyle(e).display !== "none";
const visibleLinks = () => $$(".leaflet-control-attribution a").filter((a) => a.offsetParent !== null)
  .map((a) => a.getAttribute("href"));
const toggle = () => $(".u-credits-toggle");
const label = (name) => $$(".leaflet-control-layers-base label").find((l) => l.textContent.trim() === name);
run({
  folded(next) { wait(() => model() && toggle(), () => {
    result.layers = $$(".leaflet-control-layers-base label").map((l) => l.textContent.trim());
    result.folded = {expanded: toggle().getAttribute("aria-expanded"), button: shown(toggle()), label: toggle().textContent,
                     credits: shown($(".u-credits")), links: visibleLinks()};
    toggle().click();
    wait(() => toggle().getAttribute("aria-expanded") === "true", () => {
      result.open = {credits: shown($(".u-credits")), links: visibleLinks(),
                     focused: document.activeElement === toggle()};
      next();
    });
  }); },
  esri(next) {
    label("Esri World Imagery").querySelector("input").click();
    later(() => {
      result.tiles = $$(".leaflet-tile").map((t) => t.src).filter((s) => s.includes("arcgis")).slice(0, 1);
      result.esri = credits();
      result.esriLinks = visibleLinks();
      toggle().click();
      wait(() => toggle().getAttribute("aria-expanded") === "false", () => {
        result.refolded = {credits: shown($(".u-credits")), links: visibleLinks(), text: credits().text};
        next();
      });
    }, 1000);
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_run_map_on_a_phone_with_the_satellite_key(tmp_path, monkeypatch):
    """A run's map at a phone's width with ESRI_API_KEY set: the data credits, the processed note and the notices
    folded behind a "Data credits" button (aria-expanded, the focus kept on it), the tile credits (OSM's with
    its fixthemap link, Esri's "Powered by Esri") always in sight; the layer "Esri World Imagery" asks
    ibasemaps-api.arcgis.com with the key; no CSP violations."""
    key = "AAPTfake-esri-key_0123456789"
    monkeypatch.setenv("ESRI_API_KEY", key)
    run_id = _clip_run(tmp_path, monkeypatch)
    folder = tmp_path / "runs" / run_id
    page = _map_page(folder, "phone_test", PHONE_CREDITS_SCRIPT, before_data=CSP_STUB, head=CREDITS_HEAD)
    dom = _edge_page(tmp_path, f"runs/{run_id}/{page}", size="500,900")
    r = _result_in(dom)
    assert "timeout" not in r and r.get("at") == "end", r
    assert r["layers"] == ["OpenTopoMap", "OpenStreetMap", "Esri World Imagery", "Ortho test"], r
    folded = r["folded"]
    assert folded["button"] and folded["expanded"] == "false" and folded["label"] == "Data credits", r
    assert not folded["credits"] and "ATTRIBUTION.txt" not in folded["links"], r
    osm = {"https://www.openstreetmap.org/copyright", "https://www.openstreetmap.org/fixthemap"}
    assert osm <= set(folded["links"]), r
    assert r["open"]["credits"] and r["open"]["focused"] and "ATTRIBUTION.txt" in r["open"]["links"], r
    assert r["tiles"] and r["tiles"][0].startswith(
        "https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile/"), r
    assert r["tiles"][0].endswith("?token=" + key), r
    assert "Powered by Esri" in r["esri"]["text"] and "https://www.esri.com" in r["esriLinks"], r
    assert "Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community" in r["esri"]["text"], r
    assert r["esri"]["imgs"] == 0, r
    assert not r["refolded"]["credits"] and "https://www.esri.com" in r["refolded"]["links"], r
    assert _violations(dom) == []
    for top, _, names in os.walk(tmp_path / "runs"):  # the key in no file of the run or the runs' list
        for name in names:
            with open(os.path.join(top, name), "rb") as f:
                assert key.encode() not in f.read(), name


# On a map.html as written (the viewer loads the run's store itself): the loading's texts the page showed, then the
# run's lines and how the store was read (the User Timing measures of result/load.ts), or the error it showed
LOAD_SCRIPT = MAP_HELPERS + """
const seen = [];
const note = () => {
  const label = text(".c-loading .u-progress");
  if (label && seen[seen.length - 1] !== label) seen.push(label);
  result.seen = seen;  // also in a timeout's result
  result.errors = [text(".c-result-wait .c-error")].filter(Boolean);
  result.asked = performance.getEntriesByType("resource").map((e) => new URL(e.name).pathname.split("/").pop())
    .filter((f) => /\\.arrow$|^data\\.js$|^lines\\.js$/.test(f));
};
new MutationObserver(note).observe(document.body, {childList: true, subtree: true, characterData: true});
note();
step = "loading";
wait(() => (model() && rows().length > 0) || result.errors.length, () => {
  step = "end";
  note();
  result.lines = model() ? model().count : null;
  result.measures = performance.getEntriesByType("measure").filter((m) => m.name.startsWith("fal:run:"))
    .map((m) => [m.name, m.detail]);
  show();
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_run_map_loads_its_store(tmp_path, monkeypatch):
    """A run's map.html as written loads its store itself (store wave 4's item 5: no data.js): its two files fetched
    with their bytes counted, the loading's phases shown, every line; a run without a store (its files gone) shows
    ui.result.store_failed's words and asks for no data.js or lines.js; no CSP violations."""
    import shutil
    import linestore
    run_id = _clip_run(tmp_path, monkeypatch)
    folder = tmp_path / "runs" / run_id
    rows = json.loads((folder / "run.json").read_text(encoding="utf-8"))["store"]["lines"]
    missing = tmp_path / "runs" / (run_id + "-missing")  # not in runs.js: its store asked for directly (STORE_PROBE)
    shutil.copytree(folder, missing)
    for name in linestore.FILES:
        (missing / name).unlink()
    for where in (folder, missing):
        page = (where / "map.html").read_text(encoding="utf-8")
        assert 'src="data.js"' not in page
        (where / "load_stub.js").write_text(today_page.SCRIPT + CSP_STUB, encoding="utf-8")
        (where / "load_test.js").write_text(LOAD_SCRIPT, encoding="utf-8")
        (where / "load.html").write_text(page.replace("<head>", '<head><script src="load_stub.js"></script>')
                                         .replace("</body>", '<script src="load_test.js"></script></body>'), encoding="utf-8")

    dom = _edge_page(tmp_path, f"runs/{run_id}/load.html", size="1280,800")
    r = _result_in(dom)
    assert r.get("at") == "end" and r["lines"] == rows and r["errors"] == [], r
    assert any(label.startswith("Downloading the run… ") and " of " in label for label in r["seen"]), r
    assert "Reading the lines…" in r["seen"] and "Grouping the lines…" in r["seen"], r
    found = {name: detail for name, detail in r["measures"]}
    sizes = sum((folder / name).stat().st_size for name in linestore.FILES)
    assert found["fal:run:download"] == {"bytes": sizes, "store": True} and "fal:run:script" not in found, r
    assert sorted(r["asked"]) == ["lines.arrow", "profiles.arrow"], r
    assert _violations(dom) == []

    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        words = json.load(f)["ui.result.store_failed"]
    dom = _edge_page(tmp_path, f"runs/{missing.name}/load.html", size="1280,800", profile="edge-missing")
    r = _result_in(dom)
    assert r.get("at") == "end" and r["lines"] is None and r["errors"] == [words], r
    assert sorted(r["asked"]) == ["lines.arrow", "profiles.arrow"], r  # the probe's two 404s, nothing else
    assert _violations(dom) == []


FAVOURITES_TAB_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  const result = {};
  const rows = () => [...document.querySelectorAll(".c-fav[data-line]")];
  const wait = (ok, then, tries = 100) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 100)
                                                    : (out.textContent = "timeout " + JSON.stringify(result));
  wait(() => rows().length, () => {
    result.cards = rows().length;
    const select = document.querySelector(".c-trip-sort select");
    select.value = "len";
    select.dispatchEvent(new Event("change", {bubbles: true}));
    setTimeout(() => {
      result.lengths = rows().map((c) => parseFloat(c.querySelector(".c-fav-open b").textContent));
      result.link = rows()[0].querySelector(".c-fav-open").getAttribute("href");
      rows()[0].querySelector(".c-fav-star").click();
      wait(() => rows().length === result.cards - 1, () => {
        result.after = rows().length;
        out.textContent = JSON.stringify(result);
      });
    }, 300);
  });
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_favourites_page_of_the_app(tmp_path, monkeypatch):
    """The app's Favourites page lists the favourite lines the server keeps, sorted, with a link to the
    line in the app, and removes one."""
    import re
    run_id = _clip_run(tmp_path, monkeypatch)
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    rows = _lines_of(tmp_path, run_id)
    with TestClient(app, base_url=LOCAL) as client:
        for k, row in enumerate((rows[0], rows[-1])):
            data = {"len": 999.0 if k else row[8], "clr": 1.0, "clrN": None, "e1": 1.0, "e2": 2.0, "over": False,
                    "water": 0.0, "filled": 0.0, "hmax": None, "hmean": None, "highPct": None, "angle1": None,
                    "angle2": None, "prom1": None, "prom2": None, "drop1": None, "drop2": None}
            line = ",".join(str(v) for v in row[:4])
            assert client.post(f"/api/runs/{run_id}/favourites", json={"line": line, "favourite": True, "data": data},
                               headers={"x-findaline-token": TOKEN}).status_code == 200
        page = client.get("/").text
    tab = tmp_path / "runs" / "apptest"
    tab.mkdir()
    (tab / "stubs.js").write_text(APP_STUBS, encoding="utf-8")
    (tab / "test.js").write_text(FAVOURITES_TAB_SCRIPT, encoding="utf-8")
    (tab / "index.html").write_text(page.replace(
        '<script src="/app/app.js"></script>',
        '<script src="stubs.js"></script><script src="/app/app.js"></script><script src="test.js"></script>'),
        encoding="utf-8")
    dom = _edge_page(tmp_path, "runs/apptest/index.html#favourites")
    result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1).replace("&quot;", '"'))
    assert result["cards"] == 2, result
    assert result["lengths"][0] == 999 and result["lengths"] == sorted(result["lengths"], reverse=True), result
    assert result["link"].replace("&amp;", "&") == f"#run={run_id}&line=" + line.replace(",", "%2C"), result
    assert result["after"] == 1 and _violations(dom) == []


# Reports which interface the app page rendered (and, in the gallery, that the sheet's handle moves it)
UI_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  setTimeout(() => {
    const found = ["fa-tabs", "fa-try", "u-gallery", "u-app-c", "u-bnav", "u-sheet"]
      .filter((name) => document.querySelector("." + name));
    const sheet = document.querySelector(".u-sheet");
    const kept = localStorage.getItem("findaline-ui");
    let snaps = "";
    if (sheet) {
      const before = sheet.className;
      sheet.querySelector(".u-sheet-handle").click();  // a keyboard-like click moves it one state
      snaps = before + " -> ";
      setTimeout(() => { out.textContent = JSON.stringify({found, kept, snaps: snaps + sheet.className}); }, 300);
    } else out.textContent = JSON.stringify({found, kept, snaps});
  }, 2000);
})();
"""


# Before the app (the interface switch): what a browser remembered, by the page's ?seed= (each page has its own
# profile, so nothing is left from another), e.g. "b" or "d" of the interfaces that were removed
SEED_STUB = """
(function () {
  const seed = new URLSearchParams(location.search).get("seed");
  if (seed) localStorage.setItem("findaline-ui", seed);
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_interface_switch(tmp_path):
    """?ui= picks what the app shows: C without it, the gallery of the components (kit), each without CSP
    violations; the choice is remembered (localStorage). The removed interfaces (the old app, B and D), asked for
    or remembered, give C."""
    import html
    import re
    folder = tmp_path / "runs" / "uitest"
    folder.mkdir(parents=True)
    (folder / "stubs.js").write_text(APP_STUBS + SEED_STUB, encoding="utf-8")
    (folder / "test.js").write_text(UI_SCRIPT, encoding="utf-8")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text
    (folder / "index.html").write_text(page.replace(
        '<script src="/app/app.js"></script>',
        '<script src="stubs.js"></script><script src="/app/app.js"></script><script src="test.js"></script>'),
        encoding="utf-8")

    pages = iter(range(100))

    def shown(query):
        dom = _edge_page(tmp_path, "runs/uitest/index.html" + query, profile=f"edge-{next(pages)}")
        assert _violations(dom) == [], query  # style-src 'self': no inline styles
        return json.loads(html.unescape(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1)))

    default = shown("")
    assert "u-app-c" in default["found"] and default["kept"] is None, default
    old = shown("?ui=old")["found"]  # the old app is gone: the default instead
    assert "u-app-c" in old and "fa-tabs" not in old, old
    for gone in ("b", "d"):
        asked = shown(f"?ui={gone}")  # asked for: C, nothing remembered
        assert "u-app-c" in asked["found"] and asked["kept"] is None, (gone, asked)
        kept = shown(f"?seed={gone}")  # remembered from before: C
        assert "u-app-c" in kept["found"] and kept["kept"] == gone, (gone, kept)
    kit = shown("?ui=kit")
    assert {"u-gallery", "u-bnav", "u-sheet"} <= set(kit["found"]), kit
    assert "u-half" in kit["snaps"].split(" -> ")[0] and "u-full" in kit["snaps"].split(" -> ")[1], kit
    assert "u-gallery" in shown("?seed=kit")["found"]  # a remembered kit page
    chosen = shown("?ui=c")
    assert "u-app-c" in chosen["found"] and chosen["kept"] == "c", chosen



def test_old_app_is_gone():
    """The old app (its tabs, form and panels, classes fa-*) is not in the bundle any more, and ?ui=old is not a
    choice (a browser that remembered it gets C, the default)."""
    root = os.path.join(os.path.dirname(__file__), "..", "viewer")
    with open(os.path.join(root, "dist", "app.js"), encoding="utf-8") as f:
        bundle = f.read()
    assert "fa-tabs" not in bundle and "fa-panel-body" not in bundle
    with open(os.path.join(root, "src", "ui", "choice.ts"), encoding="utf-8") as f:
        assert '"old"' not in f.read()

# The results UI's demo page (?ui=kit-result&run=<id>): before the app, the clipboard records what it gets
RESULTS_STUBS = APP_STUBS + """
window.COPIED = [];
Object.defineProperty(navigator, "clipboard", {value: {writeText: (text) => { COPIED.push(text); return Promise.resolve(); }}});
"""

RESULTS_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  const result = {};
  const done = () => { out.textContent = JSON.stringify(result); document.body.appendChild(out); };
  const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  const text = (s) => ($(s) || {}).textContent || "";
  const button = (label) => $$("button").find((b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label);
  const rows = () => $$(".r-rows > .r-spot > .r-row");
  const later = (then, ms = 300) => setTimeout(then, ms);
  const run = new URLSearchParams(location.search).get("run");
  const saved = () => fetch("/api/runs/" + encodeURIComponent(run) + "/favourites").then((r) => r.json());
  const until = (count, then, tries = 30) => saved().then((body) => body.lines.length === count || !tries
    ? then(body) : later(() => until(count, then, tries - 1)));
  let step = "";
  const wait = (ok, then, tries = 150) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 200)
                                                    : (result.timeout = step + ": " + text(".r-tip") + " | "
                                                       + text(".r-dock .fal-profile-title"), done());
  const steps = {
    loaded(next) { wait(() => rows().length && window.FINDALINE_RESULT, () => {
      const model = window.FINDALINE_RESULT.model;
      result.wide = innerWidth >= 768 && !!$(".r-panel") && !$(".u-sheet");
      result.summary = text(".r-summary-count");
      result.spots = model.shown.spots;
      result.rows = rows().length;
      result.more = !!$(".r-showmore");
      result.legend = $$(".r-legend span").map((s) => s.textContent);
      next();
    }); },
    select(next) {
      rows()[0].click();
      wait(() => $(".r-details .r-dtitle") && $(".r-dock .fal-profile-title"), () => {
        const model = window.FINDALINE_RESULT.model, l = model.selected.line;
        result.title = text(".r-details .r-dtitle");
        result.expected = l.len.toFixed(0) + " m · " + l.clr.toFixed(1) + " m clear";
        result.eyebrow = text(".r-details .r-eyebrow");
        result.profile = text(".r-dock .fal-profile-title");
        result.selectedRow = rows()[0].getAttribute("aria-selected");
        next();
      });
    },
    touch(next) {
      const rect = $(".r-dock .fal-hover"), box = rect.getBoundingClientRect();
      rect.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true, pointerType: "touch", pointerId: 7,
        clientX: box.left + box.width / 2, clientY: box.top + box.height / 2}));
      later(() => { result.readout = text(".r-dock .fal-profile-readout"); next(); });
    },
    step(next) {
      button("Next spot").click();
      later(() => {
        result.stepped = text(".r-details .r-eyebrow");
        result.position = window.FINDALINE_RESULT.model.position;
        next();
      });
    },
    keyboard(next) {
      rows()[3].dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
      later(() => { result.keyboard = window.FINDALINE_RESULT.model.position; next(); });
    },
    filter(next) {
      const model = window.FINDALINE_RESULT.model, before = model.shown.spots;
      button("Clearance").click();
      wait(() => $(".r-editor input[type=number]"), () => {
        const input = $(".r-editor input[type=number]");
        input.value = "1";
        input.dispatchEvent(new Event("change", {bubbles: true}));
        later(() => {
          result.filtered = [before, model.shown.spots, text(".r-summary-count"),
                             $$(".u-chip.u-on").map((c) => c.textContent.trim())];
          button("Remove the clearance filter").click();
          later(() => { result.cleared = model.shown.spots; next(); });
        });
      });
    },
    favourite(next) {
      const model = window.FINDALINE_RESULT.model;
      if (!model.selected) rows()[0].click();  // the filter may have hidden the selected line
      result.favouritesOn = model.favouritesOn;
      $(".r-details .r-fav").click();  // its folders: the top level
      later(() => { $(".r-pop .r-folder").click(); until(1, (body) => {
        result.favourites = body.lines.length;
        result.favLine = body.lines[0] === model.lineLink(model.selected.line);
        result.stars = $$(".r-star.r-on").length;
        result.favButton = text(".r-details .r-fav");
        $(".r-details .r-fav").click();
        later(() => { $(".r-pop .r-unfav").click(); until(0, (after) => { result.unmarked = after.lines.length; next(); }); });
      }); });
    },
    copy(next) {
      const model = window.FINDALINE_RESULT.model;
      $(".r-details .r-copy").click();
      later(() => {
        result.copied = COPIED[0] || "";
        result.coords = model.lineLink(model.selected.line);
        result.copyButton = text(".r-details .r-copy");
        next();
      });
    },
    downloads(next) {
      button("Download").click();
      later(() => {
        const links = $$(".r-downloads a").map((a) => a.getAttribute("href"));
        // a run read from its store: two rows that ask for an export (RunActions Export), no links
        result.exportRows = $$(".r-downloads button.u-btn").map((b) => b.textContent.trim());
        Promise.all(links.map((href) => fetch(href).then((r) => r.status))).then((statuses) => {
          result.downloads = links.map((href, k) => href + " " + statuses[k]);
          next();
        });
      });
    },
    linked(next) {
      const model = window.FINDALINE_RESULT.model, target = model.rows[5].group.members.slice(-1)[0];
      location.hash = "#line=" + encodeURIComponent(model.lineLink(target));
      later(() => { result.linked = !!model.selected && model.selected.line === target; next(); }, 500);
    },
    measure(next) {
      const map = window.FINDALINE_MAP, l = window.FINDALINE_RESULT.model.lineAt(0);
      button("Measure").click();
      map.fire("click", {latlng: {lat: l.lat1, lng: l.lon1}});
      map.fire("click", {latlng: {lat: l.lat2, lng: l.lon2}});
      wait(() => text(".r-dock .fal-profile-title").startsWith("Measured"), () => {
        result.measured = text(".r-dock .fal-profile-title");
        result.expectedLength = l.len.toFixed(0);
        next();
      });
    },
  };
  // Where the steps got to is written at each step, and an error or a rejected promise of a step is recorded:
  // a chain of steps that broke off would otherwise leave no result at all (CI on Windows, 2026-11-02)
  window.addEventListener("error", (e) => { result.error = step + ": " + e.message; done(); });
  window.addEventListener("unhandledrejection", (e) => { result.error = step + ": " + e.reason; done(); });
  const names = Object.keys(steps);
  const go = (k) => {
    step = result.at = k >= names.length ? "end" : names[k];
    done();
    if (k < names.length) steps[step](() => go(k + 1));
  };
  go(0);
})();
"""

PHONE_SCRIPT = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  const wait = (ok, then, tries = 150) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 200) : then();
  // Measured once the sheet's profile is done (its chart, or an error), not when the line's details first
  // show: ProfileDock takes even a saved profile in an effect, which Preact runs after the next frame (or
  // 35 ms of the page's time without one), so for that while the dock still says "Computing..."
  const dock = () => document.querySelector(".u-sheet .r-dock");
  wait(() => document.querySelector(".r-details .r-dtitle") && dock() && !dock().querySelector("[aria-busy]"), () => {
    out.textContent = JSON.stringify({width: innerWidth, sheet: !!document.querySelector(".u-sheet"),
      panel: !!document.querySelector(".r-panel"),
      head: (document.querySelector(".u-sheet-head .r-eyebrow") || {}).textContent || "",
      profile: !!document.querySelector(".u-sheet .r-dock .fal-profile-title"),
      wider: document.documentElement.scrollWidth > innerWidth});
    document.body.appendChild(out);
  });
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_results_ui(tmp_path, monkeypatch):
    """The results UI of the new interfaces (result/view) on its demo page, ?ui=kit-result&run=<id>: the summary
    and the list, a row selects its line (details, profile; a touch on the profile reads a point), the next
    spot, Enter on a row, a filter chip changes the counts and is removed, a favourite kept by the server,
    the copied link holds the line, Download offers the two files, #line= opens a line, measuring shows its profile;
    below 768 px a sheet instead of the panel; no CSP violations."""
    import html
    import re
    import urllib.parse
    run_id = _clip_run(tmp_path, monkeypatch)
    folder = tmp_path / "runs" / "kittest"
    folder.mkdir(parents=True)
    (folder / "stubs.js").write_text(RESULTS_STUBS, encoding="utf-8")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text

    def page_with(script: str, name: str):
        (folder / f"{name}.js").write_text(script, encoding="utf-8")
        (folder / f"{name}.html").write_text(page.replace(
            '<script src="/app/app.js"></script>',
            f'<script src="stubs.js"></script><script src="/app/app.js"></script><script src="{name}.js"></script>'),
            encoding="utf-8")

    def result_of(dom):
        found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
        assert found, dom[-3000:]
        return json.loads(html.unescape(found.group(1)))

    query = "?ui=kit-result&run=" + urllib.parse.quote(run_id)
    page_with(RESULTS_SCRIPT, "desk")
    dom = _edge_page(tmp_path, f"runs/kittest/desk.html{query}", start_scheduler=True, size="1280,800")
    r = result_of(dom)
    assert "timeout" not in r and r["at"] == "end", json.dumps(r)
    assert r["wide"] and r["rows"] == min(100, r["spots"]) and r["more"] == (r["spots"] > 100), r
    assert r["summary"].startswith(f"{r['spots']} spots"), r
    assert r["legend"][0] == "Clear", r
    assert r["title"] == r["expected"] and r["eyebrow"].startswith(f"Spot 1 of {r['spots']}"), r
    assert r["profile"].startswith("Profile: ") and r["selectedRow"] == "true", r
    assert " m from A1" in r["readout"], r
    assert r["stepped"].startswith(f"Spot 2 of {r['spots']}") and r["position"] == 1 and r["keyboard"] == 3, r
    before, after, summary, chips = r["filtered"]
    assert after < before and summary.startswith(f"{after} spots") and "Clearance ≥ 1.0 m" in chips, r
    assert r["cleared"] == before, r
    assert r["favouritesOn"] and r["favourites"] == 1 and r["favLine"] and r["stars"] == 1, r
    assert r["favButton"] == "Favourite" and r["unmarked"] == 0, r
    assert r["copied"].endswith("&line=" + urllib.parse.quote(r["coords"], safe="")), r
    assert r["copyButton"] == "Link copied", r
    # the run has a store and the page its token: Download's rows ask the worker for the file, no kept file is linked
    # (tests/test_shell_c_download.py presses them; a run without a store keeps its two links there)
    assert r["downloads"] == [] and r["exportRows"] == ["CSV table, every line", "GeoJSON for GIS and map apps"], r
    assert r["linked"], r
    assert r["measured"].startswith(f"Measured: {r['expectedLength']} m"), r
    assert _violations(dom) == []

    # A phone: Edge's headless window is at least about 500 px wide, below the 768 px of a desktop
    page_with(PHONE_SCRIPT, "phone")
    row = _lines_of(tmp_path, run_id)[0]
    link = "#line=" + urllib.parse.quote(",".join(str(v) for v in row[:4]))
    dom = _edge_page(tmp_path, f"runs/kittest/phone.html{query}{link}", size="500,900", profile="edge-phone")
    r = result_of(dom)
    assert r["width"] < 768 and r["sheet"] and not r["panel"], r
    assert r["head"].startswith("Spot ") and r["profile"] and not r["wider"], r
    assert _violations(dom) == []


def test_schema_has_labels_topics_and_presets(client):
    """The form's metadata: each field's label, unit and topic, the topics' titles and the presets
    (their values validate as a request of the web)."""
    schema = client.get("/api/schema").json()
    assert all(f["label"] and f["topic"] in schema["topics"] for f in schema["fields"])
    assert schema["topics"]["lines"] == "Lines" and "groups" not in schema  # only the old form had them
    presets = {p["id"]: p for p in schema["presets"]}
    assert [p["label"] for p in schema["presets"]] == ["The best lines here", "Long and exposed", "First highline",
                                                       "Sea cliffs", "Everything", "Custom"]
    for preset in presets.values():
        if preset["values"]:
            web.check_request({"params": {"lat": 50.1, "lon": 19.7, **preset["values"]}})



# What every Basic request carries explicitly with the starting rig (spec-search 1.2), and the goal's eleven fields
# (those with a value) of "The best lines here" and "First highline"
BASIC_RIG = {"model": "sag", "pretension": 2.5, "stretch": 5, "webbing_weight": 70, "athlete_mass": 80, "fall_zone": 6,
             "end_zone": 5, "anchor_lift": 0, "same_line_square": 5, "access": True}
BEST = {"min_length": 30, "max_length": 300, "max_anchor_diff_m": 10, "max_anchor_diff": 5, "nmpt": "mark", "high_above": 20}
FIRST = {**BEST, "min_length": 15, "max_length": 60, "max_anchor_diff_m": 3, "nmpt": "reject"}

# The search panel's demo page (?ui=kit-search): no event stream; the estimates are answered here and
# recorded (their bodies), RATE_LIMITED of them answered with 429 first, SLOW_FIRST delays the first one. (The
# answers of this file stand for a server of before 2026-12-02: `reasons`, no `at_least` or `disk_shown`; today's
# keys are pinned by test_public.py::test_estimate_answer_for_the_form and used by test_form_warnings.py.)
SEARCH_STUBS = CSP_STUB + """
window.EventSource = class { constructor() {} close() {} };
window.ESTIMATES = [];
window.RATE_LIMITED = 0;
window.SLOW_FIRST = 0;
const realFetch = window.fetch;
window.fetch = (url, init) => {
  if (!String(url).startsWith("/api/estimate")) return realFetch(url, init);
  const n = ESTIMATES.push(JSON.parse(init.body));
  const json = (body, status) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
  if (RATE_LIMITED > 0) {
    RATE_LIMITED--;
    return Promise.resolve(json({detail: "too many estimates: try again in a minute"}, 429));
  }
  const answer = json({source: "test-" + n, resolution: 1, km2: null, tiles: 1, download_mb: 3, work_gb: 0,
                       reasons: [], messages: [], area: null}, 200);
  return new Promise((resolve) => setTimeout(() => resolve(answer), n === 1 && SLOW_FIRST ? SLOW_FIRST : 50));
};
"""

# Helpers of the search panel's tests (before each script)
SEARCH_HELPERS = """
const out = document.createElement("pre");
out.id = "result";
document.body.appendChild(out);
const found = {};
const say = (key, value) => { found[key] = value; out.textContent = JSON.stringify(found); };
const $ = (selector) => document.querySelector(selector);
const text = (selector) => ($(selector) || {}).textContent || "";
const button = (label) => [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === label);
const wait = (ok, then, tries = 150) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 100)
                                                  : say("timeout", status() + " | " + text(".s-panel").slice(0, 200));
// the bar: the estimate's state (data-estimate), its line, else the receipt (or the problem that replaces it)
const status = () => text(".s-bar-line") || text(".s-receipt");
const ready = () => ($(".s-bar") || {dataset: {}}).dataset.estimate === "ready";
const stats = () => [...document.querySelectorAll(".s-bar .s-stat")].map((s) => s.textContent).join(" ");
const fieldValue = (label) => [...document.querySelectorAll(".u-field-lab")].find((l) => l.textContent.startsWith(label))
  ?.querySelector("b")?.textContent;
const setRange = (input, value) => { input.value = String(value); input.dispatchEvent(new Event("input", {bubbles: true})); };
"""

SEARCH_SCRIPT = SEARCH_HELPERS + """
wait(() => window.FINDALINE_PLACE && $(".s-panel"), () => {
  const map = window.FINDALINE_PLACE.map;
  say("initial", {estimate: status(), preset: text(".s-card.u-on b"), radius: fieldValue("Search radius"),
                  tab: text(".s-tabs [aria-selected=true]")});
  map.fire("click", {latlng: {lat: 50.1559508, lng: 19.7562722}});
  setTimeout(() => setRange($(".s-where input[type=range]"), 150), 100);
  wait(() => ready(), () => {
    say("point", {centre: text(".s-point"), radius: fieldValue("Search radius"), calls: ESTIMATES.length,
                  stats: stats(), body: ESTIMATES[ESTIMATES.length - 1]});
    $(".s-card[data-goal=first]").click();
    setTimeout(() => {
      say("preset", {on: text(".s-card.u-on b"), receipt: text(".s-receipt")});
      wait(() => ESTIMATES.length === 2 && ready(), () => {
        say("again", {source: stats(), body: ESTIMATES[1].params});
        button("Start search").click();
        wait(() => $(".s-started") && $(".s-job"), () => {
          say("started", {id: $(".s-started").dataset.started, job: $(".s-job").dataset.job, card: text(".s-job"),
                          meters: [...document.querySelectorAll(".s-meter")].map((m) => m.dataset.usage),
                          usage: text(".s-meters")});
        });
      });
    }, 100);
  });
});
"""


def _search_page(tmp_path, script: str, stubs: str = SEARCH_STUBS, folder_name: str = "searchtest") -> str:
    """A copy of the app's page in runs/<folder_name>/ with the stubs before and the script after the app."""
    folder = tmp_path / "runs" / folder_name
    folder.mkdir(parents=True)
    (folder / "stubs.js").write_text(stubs, encoding="utf-8")
    (folder / "test.js").write_text(script, encoding="utf-8")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text
    (folder / "index.html").write_text(page.replace(
        '<script src="/app/app.js"></script>',
        '<script src="stubs.js"></script><script src="/app/app.js"></script><script src="test.js"></script>'),
        encoding="utf-8")
    return f"runs/{folder_name}/index.html"


def _result_of(dom: str) -> dict:
    import html
    import re
    found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert found, dom[-3000:]
    return json.loads(html.unescape(found.group(1)))


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel(tmp_path):
    """The search panel (?ui=kit-search): it opens Basic with "The best lines here", the starting rig and a radius
    of 500 m; a click on the map sets the centre, the estimate comes by itself once the changes stop (one request
    for the click and the radius) with Basic's request (the model, the rig and the square rule explicit), a goal's
    card changes it (and asks again), Start search queues the job that useJobs lists; the usage meters show; no
    CSP violations."""
    page = _search_page(tmp_path, SEARCH_SCRIPT)
    dom = _edge_page(tmp_path, page + "?ui=kit-search&theme=light", size="1280,900")
    r = _result_of(dom)
    assert "timeout" not in r, r
    assert r["initial"] == {"estimate": messages.text("error.no_centre"), "preset": "The best lines here",
                            "radius": "500 m", "tab": "Basic"}, r
    point = r["point"]
    assert "50.15595, 19.75627" in point["centre"] and point["radius"] == "150 m", point
    assert point["calls"] == 1, point  # debounced: the click and the radius are one estimate
    assert point["body"] == {"params": {**BEST, **BASIC_RIG, "lat": 50.1559508, "lon": 19.7562722, "radius": 150},
                             "geometry": None}, point
    assert "0.07 km²" in point["stats"] and "test-1" in point["stats"], point  # π × 150² for a circle
    assert r["preset"]["on"] == "First highline", r
    assert r["preset"]["receipt"].startswith("15–60 m · anchors within 3 m of height · clear of trees · Rig: sag"), r
    assert r["again"]["body"] == {**FIRST, **BASIC_RIG, "lat": 50.1559508, "lon": 19.7562722, "radius": 150}, r
    started = r["started"]
    assert started["id"] == started["job"] and "waiting" in started["card"], started
    assert started["meters"] == ["runs_gb", "jobs_day", "jobs_active"], started  # locally: no km² counted
    assert "No daily limits" in started["usage"] and "Searches today: 1" in started["usage"], started
    queued = Jobs(str(tmp_path)).get(started["id"])
    assert json.loads(queued["request"])["params"] == r["again"]["body"]
    assert _violations(dom) == []


RATE_SCRIPT = SEARCH_HELPERS + """
window.SLOW_FIRST = 1500;
wait(() => window.FINDALINE_PLACE && $(".s-panel"), () => {
  const map = window.FINDALINE_PLACE.map;
  map.fire("click", {latlng: {lat: 50.1559508, lng: 19.7562722}});
  // A change while the first estimate is in flight: its (slow) answer is dropped
  wait(() => ESTIMATES.length === 1, () => {
    setRange($(".s-where input[type=range]"), 200);
    wait(() => ESTIMATES.length === 2 && ready(), () => {
      setTimeout(() => {
        say("dropped", {stats: stats(), calls: ESTIMATES.length});
        // Too many estimates: paused, asked again once after RETRY_MS, never more
        window.RATE_LIMITED = 5;
        setRange($(".s-where input[type=range]"), 250);
        wait(() => status().startsWith("Estimate paused"), () => {
          say("paused", {line: status(), calls: ESTIMATES.length, start: !button("Start search").disabled});
          setTimeout(() => say("later", {line: status(), calls: ESTIMATES.length,
                                         again: !!button("Try again")}), 26000);
        });
      }, 2000);
    });
  });
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_estimate_rate(tmp_path):
    """The live estimate drops the answer to a request made before the last change; refused by the rate
    (429) it says so, keeps Start enabled, asks again once after RETRY_MS and then waits for the user."""
    page = _search_page(tmp_path, RATE_SCRIPT)
    r = _result_of(_edge_page(tmp_path, page + "?ui=kit-search", size="1280,900"))
    assert "timeout" not in r, r
    assert "test-2" in r["dropped"]["stats"] and r["dropped"]["calls"] == 2, r  # the first answer came later
    assert r["paused"]["calls"] == 3 and r["paused"]["start"], r
    assert "Trying again" in r["paused"]["line"], r
    assert r["later"]["calls"] == 4 and r["later"]["line"].startswith("Estimate paused") and r["later"]["again"], r


AREA_SCRIPT = SEARCH_HELPERS + """
const box = (w, s, e, n) => ({type: "Feature", properties: {},
  geometry: {type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}});
const shapes = {type: "FeatureCollection", features: [box(19.750, 50.154, 19.756, 50.157),
  box(19.753, 50.155, 19.759, 50.158), box(19.770, 50.150, 19.772, 50.152)]};  // two overlap
const load = (name, then) => {
  const input = $("input[type=file]");
  const files = new DataTransfer();
  files.items.add(new File([FILES[name]], name));
  input.files = files.files;
  input.dispatchEvent(new Event("change", {bubbles: true}));
  wait(() => text(".s-where").includes(name + ":"), then);
};
const last = () => ESTIMATES[ESTIMATES.length - 1] || {params: {}};
wait(() => window.FINDALINE_PLACE && $(".s-panel"), () => {
  const place = window.FINDALINE_PLACE;
  button("Area").click();
  setTimeout(() => {
    say("draw", {tools: !!$(".leaflet-pm-toolbar"), buffer: fieldValue("Band width")});
    place.loadDrawn(shapes);
    wait(() => text(".s-areas") && ready(), () => {
      say("area", {areas: text(".s-areas"), features: last().geometry.features.length, buffer: last().params.buffer});
      button("Named OSM area").click();
      setTimeout(() => {
        const input = $(".s-where input[type=text]");
        input.value = "Gozo";
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.dispatchEvent(new FocusEvent("blur"));  // the name reaches the request once its field is left (D12)
        wait(() => last().params.area === "osm:Gozo", () => {
          say("osm", last());
          button("Along cliffs").click();
          setTimeout(() => {
            say("cliffs", {line: status(), tools: !!$(".leaflet-pm-toolbar")});
            button("Use the map view").click();
            wait(() => last().params.area === "cliffs", () => {
              say("within", last().params);
              button("File").click();
              setTimeout(() => load("crag.kml", () => {
                say("file", {help: text(".s-where"), areas: text(".s-areas")});
                wait(() => last().geometry && ready(), () => {
                  button("Start search").click();
                  wait(() => $(".s-started"), () => say("started", $(".s-started").dataset.started));
                });
              }), 200);
            });
          }, 200);
        });
      }, 200);
    });
  }, 200);
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_modes(tmp_path):
    """The modes of the panel: Area (drawn with Geoman's tools, counted as separate
    areas, the buffer shown; or a named OSM area), Along cliffs (the limit from the map view) and File (a
    KML read in the browser, started as a job)."""
    page = _search_page(tmp_path, "const FILES = " + json.dumps(AREA_FILES) + ";\n" + AREA_SCRIPT)
    dom = _edge_page(tmp_path, page + "?ui=kit-search", size="1280,900")
    r = _result_of(dom)
    assert "timeout" not in r, r
    assert r["draw"] == {"tools": True, "buffer": "100 m"}, r
    assert r["area"]["areas"].startswith("2 separate areas (3 shapes") and r["area"]["features"] == 3, r
    assert r["area"]["buffer"] == 100, r
    basic = {**BEST, **BASIC_RIG}  # Basic's "The best lines here"
    assert r["osm"] == {"params": {**basic, "buffer": 100, "area": "osm:Gozo"}, "geometry": None}, r
    assert r["cliffs"]["line"] == messages.text("error.within_missing") and not r["cliffs"]["tools"], r
    within = r["within"]
    assert within["area"] == "cliffs" and len(within["within"].split(",")) == 4, within  # S,W,N,E of the view
    assert "crag.kml: 2 shapes" in r["file"]["help"], r
    queued = Jobs(str(tmp_path)).get(r["started"])
    geometry = json.loads(queued["request"])["geometry"]
    assert [f["geometry"]["type"] for f in geometry["features"]] == ["Polygon", "Point"]
    assert _violations(dom) == []


PHONE_SEARCH_SCRIPT = SEARCH_HELPERS + """
wait(() => window.FINDALINE_PLACE && $(".s-panel"), () => {
  window.FINDALINE_PLACE.map.fire("click", {latlng: {lat: 50.1559508, lng: 19.7562722}});
  wait(() => ready(), () => {
    const start = button("Start search").getBoundingClientRect(), map = $(".s-kit-map").getBoundingClientRect();
    const form = $(".s-c-form").getBoundingClientRect();
    say("phone", {width: innerWidth, scroll: document.documentElement.scrollWidth, sheet: !!$(".u-sheet"),
                  mapOnTop: map.bottom <= form.top + 1 && form.width === innerWidth, jobs: !!$(".s-c-form .s-form-jobs"),
                  modes: [...document.querySelectorAll(".s-where .u-seg button")].map((b) => b.textContent),
                  start: start.bottom <= innerHeight && start.top >= 0});
  });
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_on_a_phone(tmp_path):
    """Below 768 px the map is on top and the form, with the user's searches, scrolls under it (no sheet)
    with short mode names, the page does not scroll sideways and Start search stays in view (in the bar at
    the bottom)."""
    page = _search_page(tmp_path, PHONE_SEARCH_SCRIPT)
    dom = _edge_page(tmp_path, page + "?ui=kit-search", size="500,900")
    r = _result_of(dom)["phone"]
    assert r["width"] < 768 and r["scroll"] <= r["width"], r
    assert not r["sheet"] and r["mapOnTop"] and r["jobs"], r
    assert r["modes"][:2] == ["Point", "Area"] and r["modes"][2:4] == ["Cliffs", "File"] and r["start"], r
    assert _violations(dom) == []


# A click on the place map the moment the search panel is in the page: a MutationObserver loaded before the app fires
# it at the map's centre of that moment (as a real click turns its pixel into a place then), with no wait, poll or
# timer, and notes where it landed and whether the drawing tools were on the map. The panel takes it from its first
# render, its map already in the form's mode and on an edit's first view (useSearch's three layout effects). Before,
# the click was lost (the handler came after the first frame); with the handler alone it set a centre that an edit's
# view then left, or a marker over Area
FIRST_CLICK = """
window.FIRST_CLICK = null;
new MutationObserver((records, observer) => {
  const place = window.FINDALINE_PLACE;
  if (!place || !document.querySelector(".s-panel")) return;
  observer.disconnect();
  const c = place.map.getCenter();
  window.FIRST_CLICK = {at: [c.lat, c.lng], tools: !!document.querySelector(".leaflet-pm-toolbar")};
  place.map.fire("click", {latlng: {lat: c.lat, lng: c.lng}});
}).observe(document, {childList: true, subtree: true});
"""

FIRST_CLICK_SCRIPT = SEARCH_HELPERS + """
const look = () => {
  const s = window.FINDALINE_SEARCH, map = window.FINDALINE_PLACE.map, c = map.getCenter();
  return {mode: s.mode, point: s.point, centre: text(".s-point"), line: status(),
          markers: document.querySelectorAll(".leaflet-marker-icon").length,
          view: [c.lat, c.lng, map.getZoom()], inView: s.point ? map.getBounds().contains(s.point) : null,
          calls: ESTIMATES.length, last: ESTIMATES[ESTIMATES.length - 1] || null};
};
wait(() => window.FIRST_CLICK && ready(), () => {
  say("click", window.FIRST_CLICK);
  say("after", look());
  if (window.FINDALINE_SEARCH.mode === "point") return;
  button("Point").click();
  // Point's form settles: with a centre, its estimate; without one, the line that asks for it
  wait(() => window.FINDALINE_SEARCH.mode === "point" && (window.FINDALINE_SEARCH.point ? ready() : !!status()),
       () => say("asPoint", look()));
});
"""


def _first_click(tmp_path, address: str) -> dict:
    page = _search_page(tmp_path, FIRST_CLICK_SCRIPT, stubs=SEARCH_STUBS + FIRST_CLICK, folder_name="firstclick")
    r = _result_of(_edge_page(tmp_path, page + address, size="1280,900"))
    assert "timeout" not in r, r
    return r


def _near(a, b) -> bool:
    """Two places within 0.001° (the edit's job lies about 1° from the map's first view)."""
    return abs(a[0] - b[0]) < 0.001 and abs(a[1] - b[1]) < 0.001


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_first_click(tmp_path):
    """A click on the map the moment the panel appears (?ui=kit-search, Point) sets the centre: its marker in view
    and one estimate, at the click."""
    r = _first_click(tmp_path, "?ui=kit-search")
    at, after = r["click"]["at"], r["after"]
    assert _near(at, (50.1559508, 19.7562722)) and after["view"][2] == 13, r  # the first view the stubs pin
    assert after["mode"] == "point" and after["point"] == at and after["markers"] == 1 and after["inView"], r
    assert f"{at[0]:.5f}, {at[1]:.5f}" in after["centre"], r
    assert after["calls"] == 1 and [after["last"]["params"]["lat"], after["last"]["params"]["lon"]] == at, r


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_first_click_editing_a_point(tmp_path):
    """"Edit & run again" of a point job about 100 km from the map's first view: the map is on the job's view when
    the form appears, so a click at that moment sets the centre there, its marker in view and the estimate at the
    click (not a centre the map then leaves for the job's)."""
    job = Jobs(str(tmp_path)).add({"params": {"lat": 49.25, "lon": 19.95, "radius": 300, "max_length": 300,
                                              "max_anchor_diff_m": 10, "model": "sag", "end_zone": 5},
                                   "geometry": None}, "point", None)
    r = _first_click(tmp_path, f"?ui=c#new&edit={job}")
    at, after = r["click"]["at"], r["after"]
    assert _near(at, (49.25, 19.95)), r  # the job's view at the click
    assert _near(after["view"], (49.25, 19.95)) and after["view"][2] == 14, r
    assert after["mode"] == "point" and after["point"] == at and after["markers"] == 1 and after["inView"], r
    assert after["calls"] == 1 and [after["last"]["params"]["lat"], after["last"]["params"]["lon"]] == at, r


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_search_panel_first_click_editing_an_area(tmp_path):
    """"Edit & run again" of a drawn area: the form opens in Area with the drawing tools already on the map, so a
    click the moment it appears sets no centre and draws no marker (the estimate is the area's); "Point" then asks
    for a centre."""
    box = {"type": "Polygon", "coordinates": [[[19.750, 50.154], [19.756, 50.154], [19.756, 50.157], [19.750, 50.157],
                                               [19.750, 50.154]]]}
    job = Jobs(str(tmp_path)).add({"params": {"max_length": 300, "max_anchor_diff_m": 10, "model": "sag", "end_zone": 5},
                                   "geometry": {"type": "FeatureCollection", "features": [
                                       {"type": "Feature", "properties": {}, "geometry": box}]}}, "drawn", None)
    r = _first_click(tmp_path, f"?ui=c#new&edit={job}")
    assert r["click"]["tools"], r  # the map in Area's mode when the panel first shows
    after = r["after"]
    assert after["mode"] == "area" and after["point"] is None and after["markers"] == 0, r
    last = after["last"]
    assert after["calls"] == 1 and "lat" not in last["params"], r
    assert [f["geometry"] for f in last["geometry"]["features"]] == [box], r
    as_point = r["asPoint"]
    assert as_point["mode"] == "point" and as_point["point"] is None and as_point["markers"] == 0, r
    assert as_point["line"] == messages.text("error.no_centre"), r


# The map's height before the form (the first time the place map is in the page without the panel, and after) and the
# zoom at the moment the panel appears, in the commit that drew it with its bar and made an edit's fit
FIT_SEEN = """
window.FIT_SEEN = {};
new MutationObserver((records, observer) => {
  const place = window.FINDALINE_PLACE;
  if (!place) return;
  if (!document.querySelector(".s-panel")) { FIT_SEEN.before = place.map.getContainer().clientHeight; return; }
  observer.disconnect();
  FIT_SEEN.atPanel = place.map.getZoom();
}).observe(document, {childList: true, subtree: true});
"""

FIT_SCRIPT = SEARCH_HELPERS + """
wait(() => window.FIT_SEEN.atPanel !== undefined && ready(), () => {
  const place = window.FINDALINE_PLACE, map = place.map, box = map.getContainer();
  const drawn = place.drawn.getLayers().length ? place.drawn.getBounds() : null;
  const [s, w, n, e] = drawn ? [drawn.getSouth(), drawn.getWest(), drawn.getNorth(), drawn.getEast()] : FIT_BOX;
  // where the area is drawn in the map's box (from Leaflet's pixel origin, not from the size it holds)
  const nw = map.latLngToContainerPoint([n, w]), se = map.latLngToContainerPoint([s, e]);
  say("fit", {before: FIT_SEEN.before, shown: box.clientHeight, width: box.clientWidth, atPanel: FIT_SEEN.atPanel,
              zoom: map.getZoom(), px15: map.project([s, w], 15).y - map.project([n, e], 15).y,
              top: nw.y, bottom: se.y, left: nw.x, right: se.x});
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
@pytest.mark.parametrize("kind", ["drawn", "box"])
def test_search_panel_editing_an_area_fits_the_shown_map(tmp_path, kind):
    """"Edit & run again" on a desktop fits the search's area to the map as shown, the form's bar under it: a drawn
    area about 668 px tall at zoom 15 (fitted as drawn), or a box limit of Along cliffs about 618 px tall (fitted with
    24 px around it), each taller than the map shown and not than the map before the form came, opens at zoom 14 whole
    in view, the box with its 24 px (fitted with the size the map had before the bar, each opened at 15, its top and
    bottom cut or the box's room lost). The area lies far from the map's first view, so the fit is not animated and
    stands when the panel appears."""
    s, w, n, e = (49.25, 19.95, 49.2687, 19.9505) if kind == "drawn" else (49.25, 19.95, 49.2673, 19.9505)
    params = {"max_length": 300, "max_anchor_diff_m": 10, "model": "sag", "end_zone": 5}
    if kind == "drawn":
        ring = [[w, s], [e, s], [e, n], [w, n], [w, s]]
        request = {"params": params, "geometry": {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}]}}
    else:
        request = {"params": {**params, "area": "cliffs", "within": f"{s},{w},{n},{e}"}, "geometry": None}
    job = Jobs(str(tmp_path)).add(request, kind, None)
    page = _search_page(tmp_path, FIT_SCRIPT, stubs=SEARCH_STUBS + FIT_SEEN + f"window.FIT_BOX = {[s, w, n, e]};\n",
                        folder_name="fitarea")
    r = _result_of(_edge_page(tmp_path, page + f"?ui=c#new&edit={job}", size="1280,900"))
    assert "timeout" not in r, r
    fit = r["fit"]
    room = 0 if kind == "drawn" else 24  # placeMoves' fitPadding on a desktop
    # The case: the bar took height from the map, and the area at 15 fits the map of before but not the one shown
    assert fit["shown"] < fit["px15"] + 2 * room <= fit["before"], fit
    assert fit["zoom"] == 14, fit  # one zoom out: the area at 14 is half as tall
    assert room <= fit["top"] < fit["bottom"] <= fit["shown"] - room, fit
    assert 0 <= fit["left"] < fit["right"] <= fit["width"], fit


def _playwright() -> bool:
    import importlib.util
    return importlib.util.find_spec("playwright") is not None


STARTING_RIG = {k: v for k, v in BASIC_RIG.items() if k not in ("model", "same_line_square", "access")}
POINT_JS = "window.FINDALINE_PLACE.map.fire('click', {latlng: {lat: 50.1559508, lng: 19.7562722}})"
WAIT = 30000  # ms: the deadline of every wait for the page (an event, never a fixed pause)
# A button by its whole text (a text= selector matches a sentence that holds the words first), in the open dialog
BUTTON = "button:text-is(\"%s\")"
IN_DIALOG = "dialog[open] button:text-is(\"%s\")"


def _basic_page(tmp_path, port, browser, hash_="#new", **context):
    """The app's new search (C) over the server of tmp_path in Playwright's Edge: the event stream stubbed and the
    estimates answered (SEARCH_STUBS), the intros put away; waits for the form."""
    page = browser.new_page(**context)
    page.goto(f"http://127.0.0.1:{port}/runs/basictest/index.html?ui=c{hash_}")
    page.wait_for_selector(".s-panel .s-tabs", timeout=WAIT)
    return page


def _ready(page):
    """Wait until the bar's estimate is ready (data-estimate, EstimateBar)."""
    page.wait_for_function("() => document.querySelector('.s-bar')?.dataset.estimate === 'ready'", timeout=WAIT)


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_basic_form_rigs_tabs_and_edit(tmp_path):
    """The Basic search form (spec-search 1.2, 1.7) in Playwright's Edge, every wait an event with a deadline: a
    first visit opens Basic with the starting rig; "Yes, save it"; Esc closes the rig's window unsaved and the focus
    goes back; rename and change; "Save as a new rig" with a taken name, then a free one; choosing a rig (kept per
    browser); deleting one with its question; Start sends Basic's request with the rig in use; "Edit & run again"
    of that job opens Basic, of a job made before the form Advanced; the dialog of going back to Basic (Stay,
    Reset); the receipt opens its field in Advanced; a dot, its badge and "reset"; "Save into"; ten rigs."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    jobs = Jobs(str(tmp_path))
    old = jobs.add({"params": {"lat": 50.1559508, "lon": 19.7562722, "radius": 300, "max_length": 300,
                               "max_anchor_diff_m": 10, "model": "sag", "end_zone": 5}, "geometry": None}, "old", None)
    names = lambda: [(r["name"], r["values"]) for r in jobs.rigs(None)]  # noqa: E731
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _basic_page(tmp_path, port, browser, viewport={"width": 1280, "height": 900})
            # A first visit: Basic, "The best lines here", the starting rig, 500 m
            r["first"] = page.evaluate("""() => [document.querySelector('.s-tabs [aria-selected=true]').textContent,
                document.querySelector('.s-card.u-on b').textContent, document.querySelector('.s-rig-state').textContent,
                !!document.querySelector('.s-rig-box'), document.querySelector('.s-where .u-field-lab b').textContent]""")
            page.click(BUTTON % 'Yes, save it')
            page.wait_for_selector(".s-rig-pick", timeout=WAIT)
            r["saved"] = (names(), page.text_content(".s-rig-pick"), page.evaluate("localStorage.getItem('findaline.rig')"),
                          str(jobs.rigs(None)[0]["id"]))
            # Esc closes the window unsaved, the focus back on "Change"
            page.click(".s-rig-change")
            page.wait_for_selector("dialog[open] .s-rig-form", timeout=WAIT)
            r["edit_title"] = page.text_content("dialog[open] h2")
            page.fill("dialog[open] input[type=text]", "Gone")
            page.keyboard.press("Escape")
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.activeElement?.classList.contains('s-rig-change')", timeout=WAIT)
            r["escaped"] = (names()[0][0], page.evaluate("document.activeElement.className"))
            # A press outside the window (on its backdrop) closes it too; a press on its padding does not
            page.click(".s-rig-change")
            page.wait_for_selector("dialog[open] .s-rig-form", timeout=WAIT)
            box = page.locator("dialog[open]").bounding_box()
            page.mouse.click(box["x"] + 3, box["y"] + 3)  # the window's own corner: stays
            r["inside"] = page.locator("dialog[open]").count()
            page.mouse.click(box["x"] - 8, box["y"] + 20)  # the backdrop beside it
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            # Rename and change a value
            page.click(".s-rig-change")
            page.fill("dialog[open] input[type=text]", "Light")
            page.fill("dialog[open] [data-rig-field=end_zone]", "3")
            page.click("dialog[open] button[type=submit]")
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.querySelector('.s-rig-pick')?.textContent.startsWith('Light')",
                                   timeout=WAIT)
            r["renamed"] = (names(), page.text_content(".s-rig .s-rig-sum"))
            # A copy: the taken name refused in the page's words, then a free one; it is in use
            page.click(".s-rig-change")
            page.click(IN_DIALOG % 'Save as a new rig')
            page.wait_for_selector("dialog[open] .s-rig-problem", timeout=WAIT)
            r["taken"] = page.text_content("dialog[open] .s-rig-problem")
            page.fill("dialog[open] input[type=text]", "Heavy")
            page.fill("dialog[open] [data-rig-field=anchor_lift]", "2")
            page.click(IN_DIALOG % 'Save as a new rig')
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.querySelector('.s-rig-pick')?.textContent.startsWith('Heavy')",
                                   timeout=WAIT)
            heavy = jobs.rigs(None)[1]["id"]
            r["copied"] = ([n for n, _ in names()], page.text_content(".s-rig-state"),
                           page.evaluate("localStorage.getItem('findaline.rig')"), str(heavy))
            # Choose "Light" from the list
            light = jobs.rigs(None)[0]["id"]
            page.click(".s-rig-pick")
            page.click(f".s-rig-item[data-rig='{light}']")
            page.wait_for_function("() => document.querySelector('.s-rig-pick')?.textContent.startsWith('Light')",
                                   timeout=WAIT)
            r["chosen"] = page.evaluate("localStorage.getItem('findaline.rig')")
            # Delete it: the question, "No, keep it", then "Yes, delete it"; the first rig takes its place
            page.click(".s-rig-change")
            page.click(IN_DIALOG % 'Delete this rig')
            r["ask"] = page.text_content("dialog[open] .s-rig-foot .s-note")
            page.click(IN_DIALOG % 'No, keep it')
            page.click(IN_DIALOG % 'Delete this rig')
            page.click(IN_DIALOG % 'Yes, delete it')
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.querySelector('.s-rig-pick')?.textContent.startsWith('Heavy')",
                                   timeout=WAIT)
            r["deleted"] = [n for n, _ in names()]
            # Start: Basic's request with the rig in use
            page.evaluate(POINT_JS)
            _ready(page)
            r["receipt"] = page.text_content(".s-receipt")
            # "Very heavy" (sag, the zone, A-frames) without the "Lighter" hint (gone: the user's 2026-11-15 "2. ok c")
            r["size"] = page.evaluate("() => [document.querySelector('.s-bar .sz').textContent, "
                                      "document.querySelector('.s-bar').textContent.includes('Lighter')]")
            page.click(".s-start")
            page.wait_for_function("() => location.hash === '#home'", timeout=WAIT)
            started = [j for j in jobs.all() if j["id"] != old][0]["id"]
            r["request"] = json.loads(jobs.get(started)["request"])["params"]
            # "Edit & run again": the Basic job opens Basic, the old one Advanced
            page.close()
            page = _basic_page(tmp_path, port, browser, f"#new&edit={started}", viewport={"width": 1280, "height": 900})
            r["edit_basic"] = page.evaluate("() => [window.FINDALINE_SEARCH.tab, window.FINDALINE_SEARCH.goal]")
            page.close()
            page = _basic_page(tmp_path, port, browser, f"#new&edit={old}", viewport={"width": 1280, "height": 900})
            r["edit_old"] = page.evaluate("() => [window.FINDALINE_SEARCH.tab, document.querySelector('.s-from').textContent]")
            # Back to Basic: the dialog, "Stay in Advanced" focused; again, "Reset them to Basic's values"
            page.click(".s-tabs [data-tab=basic]")
            page.wait_for_selector("dialog[open] .n-actions", timeout=WAIT)
            page.wait_for_function("() => document.activeElement?.closest('dialog[open] .n-actions')", timeout=WAIT)
            r["dialog"] = page.evaluate("""() => [document.querySelector('dialog[open] h2').textContent,
                [...document.querySelectorAll('dialog[open] li')].map((li) => li.textContent),
                document.querySelector('dialog[open] .s-note').textContent, document.activeElement.textContent]""")
            page.click(IN_DIALOG % 'Stay in Advanced')
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.activeElement?.dataset.tab === 'advanced'", timeout=WAIT)
            r["stayed"] = page.evaluate("() => [window.FINDALINE_SEARCH.tab, document.activeElement.dataset.tab]")
            page.click(".s-tabs [data-tab=basic]")
            page.click(IN_DIALOG % "Reset them to Basic's values")
            page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'basic'", timeout=WAIT)
            # The receipt opens its field in Advanced, filled from Basic: nothing differs
            page.evaluate(POINT_JS)
            page.click(".s-receipt button[data-field=max_anchor_diff_m]")
            page.wait_for_function("() => document.activeElement?.closest('[data-field=max_anchor_diff_m]')",
                                   timeout=WAIT)
            r["opened"] = page.evaluate("() => [window.FINDALINE_SEARCH.tab, document.querySelector('.s-from').textContent]")
            # A dot: More settings, Clearance model, pretension; its badge, the note; "reset"; then "Save into"
            page.click(".s-more-head")
            page.click(".s-topic[data-topic=rigging] > summary")
            field = page.locator(".s-setting[data-field=pretension] input")
            field.fill("3")
            field.dispatch_event("change")
            page.wait_for_selector(".s-setting[data-field=pretension] .s-changed", timeout=WAIT)
            r["dot"] = page.evaluate("""() => [document.querySelector('.s-topic[data-topic=rigging] .u-badge')?.textContent,
                document.querySelector('.s-from').textContent, !document.querySelector('.s-rig-save button').disabled]""")
            page.click(".s-setting[data-field=pretension] .s-reset")
            page.wait_for_selector(".s-setting[data-field=pretension] .s-changed", state="detached", timeout=WAIT)
            r["reset"] = page.evaluate("() => [document.querySelector('.s-from').textContent, "
                                       "document.querySelector('.s-rig-save button').disabled]")
            field = page.locator(".s-setting[data-field=pretension] input")
            field.fill("4")
            field.dispatch_event("change")
            page.click(BUTTON % 'Save into “Heavy”')
            page.wait_for_function("() => document.querySelector('.s-rig-save .u-small')?.textContent.startsWith('Saved into')",
                                   timeout=WAIT)
            r["saved_into"] = (page.text_content(".s-rig-save .u-small"), jobs.rigs(None)[0]["values"]["pretension"],
                               page.evaluate("() => document.querySelector('.s-setting[data-field=pretension] .s-changed')"))
            page.close()
            # Ten rigs: "Add a rig" disabled with its sentence, Advanced's "Save as a new rig" too
            for k in range(9):
                jobs.add_rig(None, f"Spare {k}", STARTING_RIG)
            page = _basic_page(tmp_path, port, browser, viewport={"width": 1280, "height": 900})
            page.click(".s-rig-pick")
            r["ten"] = page.evaluate("""() => [document.querySelector('.s-rig-state').textContent,
                document.querySelector('.s-rig-add').disabled, document.querySelector('.s-rig-add').textContent,
                document.querySelectorAll('.s-rig-item:not(.s-rig-add)').length]""")
            # The receipt's rig opens Advanced with More settings and Clearance model open, its field focused
            page.evaluate(POINT_JS)
            page.click(".s-receipt button[data-field=end_zone]")
            page.wait_for_function("() => document.activeElement?.closest('[data-field=end_zone]')", timeout=WAIT)
            r["rig_part"] = page.evaluate("() => [window.FINDALINE_SEARCH.tab, "
                                          "!!document.querySelector('.s-topic[data-topic=rigging][open]')]")
            r["ten_new"] = page.evaluate("() => [...document.querySelectorAll('.s-rig-save button')].map((b) => [b.textContent, b.disabled])")
            r["csp"] = page.evaluate("() => window.CSP_VIOLATIONS")
        finally:
            browser.close()
    assert r["first"] == ["Basic", "The best lines here", "not set yet", True, "500 m"], r
    assert r["saved"][0] == [("My rig", STARTING_RIG)] and r["saved"][1].startswith("My rig"), r
    assert r["saved"][2] == r["saved"][3], r  # the new rig is in use, kept in this browser
    assert r["edit_title"] == "Change a rig" and r["escaped"] == ("My rig", "u-btn s-rig-change"), r
    assert r["inside"] == 1, r
    assert r["renamed"] == ([("Light", {**STARTING_RIG, "end_zone": 3})], "sag, no-fall zone 3 m, no A-frames"), r
    assert r["taken"] == "Give the copy a new name: “Light” is taken.", r
    assert r["copied"] == (["Light", "Heavy"], "2 rigs", r["copied"][3], r["copied"][3]), r
    assert r["chosen"] == str(light), r
    assert r["ask"] == "Delete “Light”?" and r["deleted"] == ["Heavy"], r
    assert r["receipt"] == ("30–300 m · anchors within 10 m of height · trees marked · Heavy: sag, no-fall zone 3 m, "
                            "A-frames 2 m · access marked, no line filtered out"), r
    assert r["size"] == ["Very heavy", False], r
    heavy_values = {**STARTING_RIG, "end_zone": 3, "anchor_lift": 2}
    assert r["request"] == {**BEST, "model": "sag", **heavy_values, "same_line_square": 5, "access": True,
                            "lat": 50.1559508, "lon": 19.7562722, "radius": 500}, r
    assert r["edit_basic"] == ["basic", "best"], r
    assert r["edit_old"][0] == "advanced", r
    # not filled from Basic: no "Filled from Basic" (the dots still compare with Basic's values)
    # (the job of before the form has no square rule, and no access mark, which Basic has on)
    assert r["edit_old"][1] == "4 values differ from Basic's: they have a dot. “reset” puts Basic's value back.", r
    title, items, note, focused = r["dialog"]
    assert title == "Basic cannot show 4 of your settings" and focused == "Stay in Advanced", r
    assert sorted(items) == ["A-frame height 0 m", "Mark anchors you can walk to: no", "No-fall zone at the ends 5 m",
                             "One line per pair of anchor squares: off"], r
    assert note == ("Stay in Advanced to keep them. Or reset them to Basic's values: The best lines here; Heavy: sag, "
                    "no-fall zone 3 m, A-frames 2 m."), r
    assert r["stayed"] == ["advanced", "advanced"], r
    assert r["opened"] == ["advanced", "Filled from Basic: The best lines here, Heavy. Nothing differs from Basic yet. "
                                       "A value you change gets a dot."], r
    assert r["dot"][0] == "1" and "1 value differs from Basic's: it has a dot." in r["dot"][1] and r["dot"][2], r
    assert "Nothing differs from Basic yet." in r["reset"][0] and r["reset"][1] is True, r
    assert r["saved_into"] == ("Saved into “Heavy”. Every Basic search uses it now.", 4.0, None), r
    assert r["ten"] == ["10 rigs, the most you can keep", True,
                        "You have 10 rigs: the most you can keep. Delete one to add another.", 10], r
    assert r["rig_part"] == ["advanced", True] and r["ten_new"][-1] == ["Save as a new rig", True], r
    assert r["csp"] == [], r


QUEUE_FULL = {"detail": {"message": "The queue is full (50 searches). Try again later.", "code": "queue_full",
                         "params": {"n": 50}}}
PHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3, "is_mobile": True, "has_touch": True}
DESKTOP = {"viewport": {"width": 1280, "height": 900}}
SHOWN_JS = "(sel) => { const e = document.querySelector(sel); return e ? [e.textContent.trim(), e.getClientRects().length > 0] : null; }"


HTML_EN = '<!doctype html>\n<html lang="en">'  # a page's first two lines


def test_pages_say_their_language(tmp_path):
    """Every page the app writes or serves names its language, English (report defect 11: the app, the 3D view, a
    run's own map, the runs' list and the latest-run redirect had no lang): the templates and the app's page as
    served. runs.py writes no page since store wave 4 (no runs/index.html, no latest-run redirect: runs.js only)."""
    import mapping
    for name in ("APP_HTML", "COVERAGE_HTML", "VIEW3D_HTML", "SIGNIN_HTML", "PAGE_HTML"):
        assert getattr(web, name).startswith(HTML_EN), name
    assert mapping.MAP_HTML.startswith(HTML_EN)
    import runs
    folder = tmp_path / "runs"
    folder.mkdir()
    runs.write_index(str(folder))
    assert sorted(os.listdir(folder)) in (["runs.js"], ["_runs.lock", "runs.js"])
    assert not hasattr(runs, "write_latest_redirect")
    app = web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        assert '<html lang="en">' in client.get("/").text


def test_example_card_open_map_arrow():
    """The sign-in page's example card says "Open map" with the kit's drawn arrow (web.NEXT_ICON, a copy of
    viewer/src/ui/icons.tsx ICONS.next), not the character "›" (R9; step 3c, group D); the arrow is static markup
    without a style attribute (the pages' CSP: style-src 'self'). Its markup is what the kit's Icon draws (icons.tsx:
    the class u-ic, which gives the stroke and no fill, the viewBox, aria-hidden, the path of ICONS.next), 16 px in
    pages.css; tests/test_shell_c.py::test_admin_block_asks_and_checkbox_apart compares the drawn arrow with the kit's."""
    import re
    with open(os.path.join(REPO, "viewer", "src", "ui", "icons.tsx"), encoding="utf-8") as f:
        icons = f.read()
    path = re.search(r"\n  next: '([^']*)',", icons).group(1)
    assert 'class={`u-ic${' in icons and 'viewBox="0 0 24 24"' in icons and 'aria-hidden={title ? undefined : "true"}' in icons
    assert web.NEXT_ICON == f'<svg class="u-ic" viewBox="0 0 24 24" aria-hidden="true">{path}</svg>'
    with open(os.path.join(REPO, "viewer", "src", "ui", "pages.css"), encoding="utf-8") as f:
        assert ".ui .p-open .u-ic { width: 16px; height: 16px; }" in f.read()
    run = {"id": "r1", "name": "A run", "summary": {"spots": 1, "lines": 2}, "has_map": True,
           "params": {"nmpt": None, "radius": 300, "resolution": 1, "slope_threshold": 60, "min_length": 20,
                      "max_length": 200}}
    html = web.demo_list([run])
    assert f"<span class='p-open'>Open map{web.NEXT_ICON}</span>" in html
    assert "›" not in html and "style=" not in html


# The controls whose own font rule loses to the base rule `.ui button, .ui input, ...` (ui.css): their computed font
# with the base rule weakened to :where(.ui) in the CSSOM differs from the font the page shows
SHRUNK_JS = """() => {
  const controls = [...document.querySelectorAll('button, input, select, textarea')].filter((e) => e.getClientRects().length);
  const font = (e) => { const s = getComputedStyle(e); return [s.fontSize, s.fontWeight, s.fontFamily].join(' '); };
  const before = controls.map(font);
  let found = null;
  for (const sheet of document.styleSheets) {
    const rules = sheet.cssRules;
    for (let i = 0; i < rules.length && !found; i++) {
      if ((rules[i].selectorText || '').replace(/\\s+/g, ' ') === '.ui button, .ui input, .ui select, .ui textarea') {
        found = [sheet, i, rules[i].cssText];
        sheet.deleteRule(i);
        sheet.insertRule(found[2].replace(/^[^{]+/, ':where(.ui) button, :where(.ui) input, :where(.ui) select, :where(.ui) textarea '), i);
      }
    }
    if (found) break;
  }
  const after = controls.map(font);
  if (found) { found[0].deleteRule(found[1]); found[0].insertRule(found[2], found[1]); }
  return {rule: !!found, shrunk: controls.map((e, i) => [e.className, before[i], after[i]]).filter(([, b, a]) => b !== a)};
}"""
# The boxes of the place map's scale and attribution: the scale is clear of the credits where they share a strip
CORNERS_JS = """() => {
  const map = document.querySelector('.n-map .leaflet-container') || document.querySelector('.leaflet-container');
  const box = (sel) => { const r = map.querySelector(sel).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  return {scale: box('.leaflet-control-scale'), attribution: box('.leaflet-control-attribution')};
}"""
# Settled: the scale right above the credits where they run under its corner, else clear of them
CORNERS_CLEAR = ("() => { const m = document.querySelector('.leaflet-container'); "
                 "const s = m.querySelector('.leaflet-control-scale').getBoundingClientRect(), "
                 "a = m.querySelector('.leaflet-control-attribution').getBoundingClientRect(); "
                 "const under = a.left < s.right && s.left < a.right; "
                 "return a.height > 0 && (under ? a.top - s.bottom >= 0 && a.top - s.bottom <= 10 "
                 ": true); }")  # side by side: apart by themselves
# The search map's scale line set to a width (px) or, with null, wide enough to reach under the credits by 40 px:
# as a zoom changes it, with nothing else resizing; then [the scale's corner's style.bottom, the credits under the
# scale, the gap between them]
SCALE_WIDTH = """(px) => { const m = document.querySelector('.leaflet-container');
  const a = m.querySelector('.leaflet-control-attribution').getBoundingClientRect(), r = m.getBoundingClientRect();
  m.querySelector('.leaflet-control-scale-line').style.width = (px === null ? Math.round(a.left - r.left + 40) : px) + 'px'; }"""
SCALE_STATE = """() => { const m = document.querySelector('.leaflet-container');
  const s = m.querySelector('.leaflet-control-scale').getBoundingClientRect(),
    a = m.querySelector('.leaflet-control-attribution').getBoundingClientRect();
  return [m.querySelector('.leaflet-bottom.leaflet-left').style.bottom, a.left < s.right && s.left < a.right,
          Math.round(a.top - s.bottom)]; }"""
CLEAR_BY_SCRIPT = ("() => [...document.querySelectorAll('.s-where button')]"
                   ".find((b) => b.textContent.trim() === 'Clear the place').click()")  # a click of detail 0
PLACE_ZOOM = "(by) => window.FINDALINE_PLACE.map.setZoom(window.FINDALINE_PLACE.map.getZoom() + by, {animate: false})"
# Where the focus is after "Clear the place": [the place box's text field, a text field at all, the chosen mode, the
# page's body, the button still shown]
FOCUS_JS = """() => { const a = document.activeElement; return [a.matches('.s-placebox input'),
  a.matches('input[type=text], input[type=search], textarea'), a.matches('.s-where [role=radio][aria-checked=true]'),
  a === document.body, [...document.querySelectorAll('.s-where button')].some((b) => b.textContent.trim() === 'Clear the place')]; }"""
# (the last item: the font of the "Data coverage" button, null where there is none: on a phone since step 3c, whose
# coverage is a row of the layers' box (PlaceMap.ts' phone arrangement, the user's pick A2 of 2026-11-19; the row's
# words: tests/test_shell_c_search_page.py))
WHERE_JS = """() => [document.querySelector('.s-point')?.textContent.trim(), document.querySelector('.s-placebox input').placeholder,
  [...document.querySelectorAll('.s-where button')].some((b) => b.textContent.trim() === 'Clear the place'),
  document.querySelector('.s-bar').textContent, document.querySelector('.n-coverage-btn') && getComputedStyle(document.querySelector('.n-coverage-btn')).fontSize]"""


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_search_form_words_and_corners_by_device(tmp_path):
    """The search form on a desktop and on a phone (touch) in Playwright's Edge (report defects 2, 7 and 10): the
    texts name a click and the Enter key on the desktop, a tap and no key on the phone; "Clear the place" shows only
    with a place set (a centre, an OSM area's name), and after it is clicked the focus stays in the block: with a
    mouse or the keyboard on the place box, on a touch screen on the chosen mode however it was pressed (a tap, a key,
    a click of detail 0 as a screen reader's: no text field, no on-screen keyboard); on the desktop the scale is
    raised once its line (as a zoom widens it) reaches under the credits and back once clear; the place map's scale right above its credits on the phone, where the two lines of credits
    run under the scale's corner, also after a zoom out and in (the scale's width changes); the "Data coverage" button
    at its own 13 px on the desktop (the phone has none since step 3c: WHERE_JS), and no control whose own font rule
    loses to the base rule."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            for kind, context in (("desktop", DESKTOP), ("phone", PHONE)):
                page = _basic_page(tmp_path, port, browser, **context)
                page.wait_for_function("() => /OpenTopoMap/.test(document.querySelector('.leaflet-control-attribution')"
                                       "?.textContent)", timeout=WAIT)
                r[f"{kind}_touch"] = page.evaluate("() => matchMedia('(pointer: coarse)').matches")
                r[f"{kind}_empty"] = page.evaluate(WHERE_JS)
                page.wait_for_function(CORNERS_CLEAR, timeout=WAIT)  # the observer's frame after the credits came
                r[f"{kind}_corners"] = page.evaluate(CORNERS_JS)
                for name, by in (("out", -3), ("in", 3)):
                    page.evaluate(PLACE_ZOOM, by)
                    page.wait_for_function(CORNERS_CLEAR, timeout=WAIT)
                    r[f"{kind}_zoom_{name}"] = page.evaluate(CORNERS_JS)
                if kind == "desktop":  # one line of credits at the right, clear of the scale
                    r["scale_clear"] = page.evaluate(SCALE_STATE)
                    page.evaluate(SCALE_WIDTH, None)  # the scale reaches under the credits: raised above them
                    page.wait_for_function("() => document.querySelector('.leaflet-bottom.leaflet-left').style.bottom",
                                           timeout=WAIT)
                    r["scale_wide"] = page.evaluate(SCALE_STATE)
                    page.evaluate(SCALE_WIDTH, 60)  # clear again: back in its place
                    page.wait_for_function("() => !document.querySelector('.leaflet-bottom.leaflet-left').style.bottom",
                                           timeout=WAIT)
                    r["scale_back"] = page.evaluate(SCALE_STATE)
                r[f"{kind}_shrunk"] = page.evaluate(SHRUNK_JS)
                page.evaluate(POINT_JS)
                page.wait_for_selector(".s-point .u-ic", timeout=WAIT)
                r[f"{kind}_point"] = page.evaluate(WHERE_JS)
                # a mouse click on the desktop, a tap on the phone
                (page.click if kind == "desktop" else page.tap)(BUTTON % "Clear the place")
                page.wait_for_selector(".s-point .u-ic", state="detached", timeout=WAIT)
                r[f"{kind}_cleared"] = page.evaluate(FOCUS_JS)
                # by keyboard (no pointer: the event's detail 0)
                page.evaluate(POINT_JS)
                page.wait_for_selector(".s-point .u-ic", timeout=WAIT)
                page.focus(BUTTON % "Clear the place")
                page.keyboard.press("Enter")
                page.wait_for_selector(".s-point .u-ic", state="detached", timeout=WAIT)
                r[f"{kind}_keyboard"] = page.evaluate(FOCUS_JS)
                # a click of detail 0 from a script (as a screen reader's activation comes in Chromium)
                page.evaluate(POINT_JS)
                page.wait_for_selector(".s-point .u-ic", timeout=WAIT)
                page.evaluate(CLEAR_BY_SCRIPT)
                page.wait_for_selector(".s-point .u-ic", state="detached", timeout=WAIT)
                r[f"{kind}_script"] = page.evaluate(FOCUS_JS)
                # an OSM area's name is a place too
                page.click(".s-where [role=radio]:text-is('Area')")
                page.click(".s-where [role=radio]:text-is('Named OSM area')")
                r[f"{kind}_area_empty"] = page.evaluate(FOCUS_JS)[4]
                page.fill(".s-where .s-namebox input", "Gozo")
                page.wait_for_selector(BUTTON % "Clear the place", timeout=WAIT)
                page.focus(BUTTON % "Clear the place")
                page.keyboard.press("Enter")
                page.wait_for_selector(BUTTON % "Clear the place", state="detached", timeout=WAIT)
                r[f"{kind}_area"] = [page.input_value(".s-where .s-namebox input"), page.evaluate(FOCUS_JS)]
                page.close()
        finally:
            browser.close()
    assert r["desktop_touch"] is False and r["phone_touch"] is True, r
    hint, placeholder, clear, bar, size = r["desktop_empty"]
    assert (hint, placeholder, clear) == ("Click the map to set the centre of the search.", "Go to a place (Enter)", False)
    assert "Select the centre of the search: click the map." in bar and size == "13px", r
    hint, placeholder, clear, bar, size = r["phone_empty"]
    assert (hint, placeholder, clear) == ("Tap the map to set the centre of the search.", "Go to a place", False)
    # no "Data coverage" button on a phone since step 3c (its row in the layers' box; was: the button at 13px)
    assert "Select the centre of the search: tap the map." in bar and size is None, r
    assert r["desktop_point"][0].endswith("click elsewhere to move it") and r["desktop_point"][2] is True, r
    assert r["phone_point"][0].endswith("tap elsewhere to move it") and r["phone_point"][2] is True, r
    # [place box, a text field, the chosen mode, body, button shown]
    assert r["desktop_cleared"] == [True, True, False, False, False], r  # a mouse: the place box
    assert r["phone_cleared"] == [False, False, True, False, False], r  # a tap: the mode, no text field
    # where the pointer is fine the place box; on a touch screen the mode whatever the click's detail
    assert r["desktop_keyboard"] == r["desktop_script"] == [True, True, False, False, False], r
    assert r["phone_keyboard"] == r["phone_script"] == [False, False, True, False, False], r
    assert r["desktop_area_empty"] is False and r["desktop_area"] == ["", [True, True, False, False, False]], r
    assert r["phone_area_empty"] is False and r["phone_area"] == ["", [False, False, True, False, False]], r
    # the scale's corner observed (its width follows the zoom): raised right above the credits once it reaches under
    # them, back in its place once clear of them again
    assert r["scale_clear"][:2] == ["", False] and r["scale_back"][:2] == ["", False], r
    bottom, under, gap = r["scale_wide"]
    assert bottom.endswith("px") and under and 0 <= gap <= 10, r
    # the phone's credits run under the scale's corner (else the check would hold by itself), and the scale is clear
    scale, attribution = r["phone_corners"]["scale"], r["phone_corners"]["attribution"]
    assert attribution[0] < scale[2] and attribution[3] - attribution[1] > 0, r
    assert 0 <= attribution[1] - scale[3] <= 10, r  # right above the credits, not elsewhere on the map
    for name in ("out", "in"):  # and after each zoom
        found = r[f"phone_zoom_{name}"]
        assert found["attribution"][0] < found["scale"][2] and 0 <= found["attribution"][1] - found["scale"][3] <= 10, r
    for kind in ("desktop", "phone"):
        assert r[f"{kind}_shrunk"]["rule"] and r[f"{kind}_shrunk"]["shrunk"] == [], r


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_basic_form_paths(tmp_path):
    """More of the Basic form in Playwright's Edge (each wait an event with a deadline): a refused start shows its
    error on a desktop and in the folded compact bar of a phone; a text selection let go over the backdrop leaves
    the rig's window open; /api/rigs failing still opens Basic with the starting rig and says so; Advanced's goal
    cards (their fields, Basic's goal, back to Basic silently, Custom); "Sea cliffs" moves Where to the coast and
    another goal brings the area and its band back, a mode chosen by hand stays; "Save as my rig" and "Save as a new
    rig" from Advanced; the place box keeps its text across a tab switch; the tabs' keys."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    jobs = Jobs(str(tmp_path))
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            # A refused start (409, a quota): its error shows, also in the folded compact bar of a phone
            for kind, context in (("desktop", DESKTOP), ("phone", PHONE)):
                page = _basic_page(tmp_path, port, browser, **context)
                page.route("**/api/jobs", lambda route: route.fulfill(status=409, content_type="application/json",
                                                                      body=json.dumps(QUEUE_FULL))
                           if route.request.method == "POST" else route.continue_())
                page.evaluate(POINT_JS)
                _ready(page)
                page.click(".s-start")
                page.wait_for_selector(".s-bar-error", timeout=WAIT)
                r[f"refused_{kind}"] = page.evaluate(SHOWN_JS, ".s-bar-error")
                page.close()
            # A selection of the name's text let go over the backdrop: the window stays, with its draft
            page = _basic_page(tmp_path, port, browser, **DESKTOP)
            page.click(".s-rig-change0")
            page.wait_for_selector("dialog[open] .s-rig-form", timeout=WAIT)
            name = page.locator("dialog[open] input[type=text]")
            name.fill("A draft name")
            box, dialog = name.bounding_box(), page.locator("dialog[open]").bounding_box()
            y = box["y"] + box["height"] / 2
            page.mouse.move(box["x"] + box["width"] - 4, y)
            page.mouse.down()
            page.mouse.move(dialog["x"] - 30, y, steps=6)
            page.mouse.up()  # its click (on the dialog) is handled before the next call reads the page
            r["selected"] = [page.locator("dialog[open]").count(), name.input_value()]
            page.keyboard.press("Escape")
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            # The place box keeps its text across a tab switch; the tabs' keys (←/→ move the focus, Enter chooses)
            place = page.locator(".s-placebox input")
            place.fill("Gozo")
            page.focus(".s-tabs [data-tab=basic]")
            page.keyboard.press("ArrowRight")
            r["arrow"] = page.evaluate("() => [document.activeElement.dataset.tab, window.FINDALINE_SEARCH.tab, "
                                       "document.activeElement.getAttribute('aria-controls') === "
                                       "document.querySelector('[role=tabpanel]').id]")
            page.keyboard.press("Enter")
            page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'advanced'", timeout=WAIT)
            r["place"] = page.locator(".s-placebox input").input_value()
            r["tabindex"] = page.evaluate("() => [...document.querySelectorAll('[role=tab]')].map((t) => t.tabIndex)")
            # Advanced's goal cards: their fields, Basic's goal; back to Basic silently; Custom keeps the values
            page.click(".s-pane .s-card[data-goal=long]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.goal === 'long'", timeout=WAIT)
            r["long"] = page.evaluate("""() => [document.querySelector('.s-pane .s-card.u-on b').textContent,
                document.querySelector('[data-field=min_length] .u-field-lab b').textContent.trim(),
                window.FINDALINE_SEARCH.values.min_height, window.FINDALINE_SEARCH.values.min_high_share]""")
            page.click(".s-pane .s-card[data-goal=custom]")
            page.wait_for_function("() => document.querySelector('.s-pane .s-card.u-on')?.dataset.goal === 'custom'",
                                   timeout=WAIT)
            r["custom"] = page.evaluate("() => window.FINDALINE_SEARCH.values.min_length")
            page.click(".s-tabs [data-tab=basic]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'basic'", timeout=WAIT)
            r["back"] = page.evaluate("() => [document.querySelector('.s-card.u-on').dataset.goal, "
                                      "document.querySelectorAll('dialog[open]').length]")
            # "Sea cliffs": the area and its band come back with another goal; a mode chosen by hand stays
            page.click(".s-where [role=radio]:has-text('Area')")
            band = page.locator(".s-where input[type=range]")
            band.evaluate("(e) => { e.value = '250'; e.dispatchEvent(new Event('input', {bubbles: true})); }")
            page.wait_for_function("() => window.FINDALINE_SEARCH.buffer === 250", timeout=WAIT)
            page.click(".s-card[data-goal=sea]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'cliffs'", timeout=WAIT)
            r["sea"] = page.evaluate("""() => [window.FINDALINE_SEARCH.coastKind, window.FINDALINE_SEARCH.buffer,
                document.querySelector('.s-sea-hint').textContent]""")
            page.click(".s-card[data-goal=best]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'area'", timeout=WAIT)
            r["seaBack"] = page.evaluate("() => [window.FINDALINE_SEARCH.buffer, window.FINDALINE_SEARCH.seaBefore]")
            page.click(".s-card[data-goal=sea]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'cliffs'", timeout=WAIT)
            page.click(".s-where [role=radio]:has-text('Point')")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'point'", timeout=WAIT)
            r["byHand"] = page.text_content(".s-sea-hint")
            page.click(".s-card[data-goal=best]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.goal === 'best'", timeout=WAIT)
            r["stays"] = page.evaluate("() => window.FINDALINE_SEARCH.mode")
            # "Save as my rig" from Advanced (no rig yet): the window filled with Advanced's rigging, then a new one
            page.click(".s-tabs [data-tab=advanced]")
            page.click(".s-more-head")
            page.click(".s-topic[data-topic=rigging] > summary")
            field = page.locator(".s-setting[data-field=pretension] input")
            field.fill("3")
            field.dispatch_event("change")
            page.click(BUTTON % "Save as my rig")
            page.wait_for_selector("dialog[open] .s-rig-form", timeout=WAIT)
            r["mine"] = [page.text_content("dialog[open] h2"),
                         page.locator("dialog[open] [data-rig-field=pretension]").input_value(),
                         page.locator("dialog[open] input[type=text]").input_value()]
            page.click("dialog[open] button[type=submit]")
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            page.wait_for_function("() => document.activeElement?.textContent === 'Save as a new rig'", timeout=WAIT)
            r["saved"] = [(x["name"], x["values"]["pretension"]) for x in jobs.rigs(None)]
            page.click(BUTTON % "Save as a new rig")
            page.wait_for_selector("dialog[open] .s-rig-form", timeout=WAIT)
            r["new"] = [page.text_content("dialog[open] h2"), page.locator("dialog[open] input[type=text]").input_value()]
            page.click("dialog[open] button[type=submit]")
            page.wait_for_selector("dialog[open]", state="detached", timeout=WAIT)
            r["two"] = [x["name"] for x in jobs.rigs(None)]
            page.close()
            # /api/rigs failing: Basic opens with the starting rig and says the rigs could not be loaded
            page = browser.new_page(**DESKTOP)
            page.route("**/api/rigs", lambda route: route.fulfill(status=500, content_type="application/json",
                                                                  body=json.dumps({"detail": "the database is locked"})))
            page.goto(f"http://127.0.0.1:{port}/runs/basictest/index.html?ui=c#new")
            page.wait_for_selector(".s-panel .s-rig-error", timeout=WAIT)
            r["failed"] = page.evaluate("() => [!!document.querySelector('.s-rig-box'), "
                                        "document.querySelector('.s-rig-error').textContent, window.FINDALINE_SEARCH.tab]")
            r["csp"] = page.evaluate("() => window.CSP_VIOLATIONS")
            page.close()
        finally:
            browser.close()
    words = "The queue is full (50 searches). Try again later."
    assert r["refused_desktop"] == [words, True] and r["refused_phone"] == [words, True], r
    assert r["selected"] == [1, "A draft name"], r
    assert r["arrow"] == ["advanced", "basic", True] and r["place"] == "Gozo" and r["tabindex"] == [-1, 0], r
    assert r["long"] == ["Long and exposed", "100 – 600 m", 30, 50] and r["custom"] == 100, r
    assert r["back"] == ["long", 0], r  # the values fit "Long and exposed" and the rig: back silently
    assert r["sea"] == ["coast", 100, "Sea cliffs searches along the coast. Say where, under Where. Another goal "
                                      "brings your place back."], r
    assert r["seaBack"] == [250, None], r
    assert r["byHand"] == "Sea cliffs is made for the coast: under Where choose Along cliffs, then Coast." and \
        r["stays"] == "point", r
    assert r["mine"] == ["My rig", "3", "My rig"] and r["saved"] == [("My rig", 3.0)], r
    assert r["new"] == ["A new rig", "Rig 2"] and r["two"] == ["My rig", "Rig 2"], r
    assert r["failed"] == [True, "Your saved rigs could not be loaded: the database is locked", "basic"], r
    assert r["csp"] == [], r


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_basic_form_sea_cliffs_fills_the_limit(tmp_path):
    """"Sea cliffs" on a fresh form (the user's decision of 2026-11-15, "3 b"): Where goes to Along cliffs → Coast with
    the map view as its limit, so the estimate comes and Start is enabled, the request names the coast within that
    view; another goal brings the point back with its empty limit."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _basic_page(tmp_path, port, browser, **DESKTOP)
            # the view is read once the bar's row is laid out and the map has taken its size (read before, the view
            # was 72 px taller than the map the goal's click then saw: 1 run in 20 on a loaded machine, 2026-12-02)
            page.wait_for_function("""() => { const m = window.FINDALINE_PLACE?.map, bar = document.querySelector('.s-bar');
                return !!m && !!bar && bar.getBoundingClientRect().height > 0 && m.getSize().y === m.getContainer().clientHeight; }""",
                                   timeout=WAIT)
            r["view"] = page.evaluate("() => window.FINDALINE_PLACE.viewBox()")
            page.click(".s-card[data-goal=sea]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'cliffs'", timeout=WAIT)
            r["limit"] = page.locator(".s-within input").input_value()
            _ready(page)
            r["sea"] = page.evaluate("""() => [window.FINDALINE_SEARCH.coastKind, window.FINDALINE_SEARCH.buffer,
                !document.querySelector('.s-start').disabled, ESTIMATES[ESTIMATES.length - 1].params]""")
            page.click(".s-card[data-goal=best]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.mode === 'point'", timeout=WAIT)
            r["back"] = page.evaluate("() => [window.FINDALINE_SEARCH.within, window.FINDALINE_SEARCH.buffer, "
                                      "window.FINDALINE_SEARCH.seaBefore]")
        finally:
            browser.close()
    assert r["limit"] == r["view"] and len(r["view"].split(",")) == 4, r
    coast, band, start, params = r["sea"]
    assert (coast, band, start) == ("coast", 100, True), r
    assert params["area"] == "coast" and params["within"] == r["view"] and params["buffer"] == 100, r
    assert r["back"] == ["", 100, None], r  # the band a point search had (100, the default) and no limit


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_basic_form_save_into_a_rig_deleted_elsewhere(tmp_path):
    """Advanced's "Save into" of a rig deleted on another device: refused, the page says so in the catalogue's
    words and keeps saying it after the list reloads; the rig that now stands in (the first) is never written,
    "Save into" stays off until the user chooses a rig in Basic, then saves into the chosen one."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    jobs = Jobs(str(tmp_path))
    heavy = jobs.add_rig(None, "Heavy", {**STARTING_RIG, "anchor_lift": 2})
    spare = jobs.add_rig(None, "Spare", STARTING_RIG)
    note = ".s-rig-save .u-small"
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _basic_page(tmp_path, port, browser, **DESKTOP)  # "Heavy", the first rig, in use
            page.click(".s-tabs [data-tab=advanced]")
            page.click(".s-more-head")
            page.click(".s-topic[data-topic=rigging] > summary")
            field = page.locator(".s-setting[data-field=pretension] input")
            field.fill("3")
            field.dispatch_event("change")
            jobs.delete_rig(None, heavy)  # on another device
            page.click(BUTTON % "Save into “Heavy”")
            # the list reloads (the refusal): "Spare" stands in, and the refusal's words stay
            page.wait_for_function("() => [...document.querySelectorAll('.s-rig-save button')]"
                                   ".some((b) => b.textContent === 'Save into “Spare”')", timeout=WAIT)
            r["refused"] = page.evaluate(f"""() => [document.querySelector({json.dumps(note)}).textContent,
                [...document.querySelectorAll('.s-rig-save button')].map((b) => [b.textContent, b.disabled])]""")
            r["spare"] = jobs.rigs(None)[0]["values"]["pretension"]
            # The user chooses "Spare" in Basic (the values back to Basic's first), then saves into it from Advanced
            page.click(".s-tabs [data-tab=basic]")
            page.click(IN_DIALOG % "Reset them to Basic's values")
            page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'basic'", timeout=WAIT)
            page.click(".s-rig-pick")
            page.click(f".s-rig-item[data-rig='{spare}']")
            page.click(".s-tabs [data-tab=advanced]")
            page.click(".s-more-head")
            page.click(".s-topic[data-topic=rigging] > summary")
            field = page.locator(".s-setting[data-field=pretension] input")
            field.fill("4")
            field.dispatch_event("change")
            page.click(BUTTON % "Save into “Spare”")
            page.wait_for_function(f"() => document.querySelector({json.dumps(note)})?.textContent.startsWith('Saved into')",
                                   timeout=WAIT)
            r["chosen"] = [page.text_content(note), jobs.rigs(None)[0]["values"]["pretension"]]
        finally:
            browser.close()
    assert r["refused"] == ["This rig no longer exists.", [["Save into “Spare”", True], ["Save as a new rig", False]]], r
    assert r["spare"] == 2.5, r  # the rig that stood in was not written
    assert r["chosen"] == ["Saved into “Spare”. Every Basic search uses it now.", 4.0], r


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_basic_form_on_a_phone(tmp_path):
    """On a phone of 390 × 844 px (touch, pixel ratio 3) the form keeps at least 396 px between the map and the
    compact bar (spec-search 1.8: the accepted mock-up's 396 px); the bar's one line "<goal> · <lengths> · <rig>"
    unfolds the receipt and the source; the page does not scroll sideways."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _basic_page(tmp_path, port, browser, viewport={"width": 390, "height": 844}, device_scale_factor=3,
                               is_mobile=True, has_touch=True)
            page.evaluate(POINT_JS)
            _ready(page)
            r = page.evaluate("""() => ({form: document.querySelector('.c-form').getBoundingClientRect().height,
                bar: document.querySelector('.c-bar').getBoundingClientRect().height,
                line: document.querySelector('.s-sum').textContent, receipt: getComputedStyle(document.querySelector('.s-receipt')).display,
                mark: [document.querySelector('.s-sum svg.s-sum-mark path').getAttribute('d'),
                       getComputedStyle(document.querySelector('.s-sum-mark')).transform,
                       document.querySelector('.s-sum-mark').getBoundingClientRect().width,
                       document.querySelector('.s-sum').getAttribute('aria-expanded')],
                lefts: ['.s-sum', '.s-sum .u-grow', '.s-size', '.s-stat-area'].map((s) => Math.round(document.querySelector(s).getBoundingClientRect().left)),
                scroll: document.documentElement.scrollWidth, width: innerWidth})""")
            page.click(".s-sum")
            page.wait_for_function("() => getComputedStyle(document.querySelector('.s-receipt')).display !== 'none'",
                                   timeout=WAIT)
            r["open"] = page.evaluate("() => [document.querySelector('.s-receipt').innerText, "
                                      "document.querySelector('.s-stat-source')?.textContent, "
                                      "getComputedStyle(document.querySelector('.s-sum-mark')).transform, "
                                      "document.querySelector('.s-sum').getAttribute('aria-expanded')]")
        finally:
            browser.close()
    assert r["form"] >= 396 and r["bar"] < 110, r
    assert r["line"] == "The best lines here · 30–300 m · Rig" and r["receipt"] == "none", r  # no "▴" or "▾" in it
    # its fold mark is the side panels' chevron (icons.tsx "next", 14 px), turned: up while the receipt is folded (it
    # opens above the line), down when it is unfolded
    assert r["mark"] == ["M9 5l7 7-7 7", "matrix(0, -1, 1, 0, 0, 0)", 14, "false"], r
    assert r["open"][2:] == ["matrix(0, 1, -1, 0, 0, 0)", "true"], r
    # the row under the line (the size word, then the area) starts at the line's left edge
    assert r["lefts"][0] == r["lefts"][1] == r["lefts"][2] < r["lefts"][3], r
    assert r["scroll"] <= r["width"], r
    # no "trees marked" on a phone, and "access marked" without its desktop tail
    assert r["open"][0] == "30–300 m · anchors within 10 m of height · Rig: sag, no-fall zone 5 m, no A-frames · access marked", r
    assert r["open"][1] == "test-1" + "1 m grid", r


def test_access_mark_off_on_the_command_line():
    """The access mark's two defaults (the user's U-8 a): off for the command line and in the schema the form is
    built from (a request without the field marks nothing), on in the web form, which sends it
    (viewer/src/search/basic.ts basicValues: tests/test_viewer.py::test_basic_requests_of_every_goal_and_rig, and
    test_access_mark_in_the_form below in a browser)."""
    import params as pm
    assert pm.SearchParams.model_fields["access"].default is False
    assert pm.SearchParams(lat=50.1, lon=19.7).access is False
    assert pm.parse_cli(["--lat", "50.1", "--lon", "19.7"])[0][0].access is False
    assert pm.parse_cli(["--lat", "50.1", "--lon", "19.7", "--access"])[0][0].access is True
    field = {f["name"]: f for f in web.schema()}["access"]
    assert (field["default"], field["type"], field["topic"]) == (False, "boolean", "anchors")
    # a request of before (no "access"), or one the form sent with the mark off: nothing is marked
    assert web.checked_request({"params": {"lat": 50.1, "lon": 19.7}})[1].access is False
    assert web.checked_request({"params": {"lat": 50.1, "lon": 19.7, "access": True}})[1].access is True


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_access_mark_in_the_form(tmp_path):
    """The access mark in the web form (the accepted mock-up, step 1d-P): Basic's row "Reaching the anchors" with
    its note and the "?" that opens the help in place (the key of the three states); the receipt ends with "access
    marked, no line filtered out" and opens the field in Advanced; Advanced, filled from Basic, has the field
    "Mark anchors you can walk to" ticked without a dot, its "?" opens the same help; unticked it gets the dot, the receipt loses its part and the request no longer carries
    the field; "reset" ticks it again. No CSP violations."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _basic_page(tmp_path, port, browser, viewport={"width": 1280, "height": 900})
            page.evaluate(POINT_JS)
            _ready(page)
            r["row"] = page.evaluate("""() => { const row = document.querySelector('.s-access');
                return [row.querySelector('.u-field-name').firstChild.textContent, row.querySelector('.s-note').textContent,
                        row.querySelector('.ac-hint').getAttribute('aria-label'), row.querySelector('.ac-hint').getAttribute('aria-expanded'),
                        !!row.querySelector('.ac-help'),
                        row.compareDocumentPosition(document.querySelector('.s-rig')) & Node.DOCUMENT_POSITION_FOLLOWING]; }""")
            page.click(".s-access .ac-hint")
            page.wait_for_selector(".s-access .ac-help", timeout=WAIT)
            r["help"] = page.evaluate("""() => { const help = document.querySelector('.s-access .ac-help');
                return [[...help.querySelectorAll('.ac-key-row')].map((k) => [k.querySelector('svg').getAttribute('class'), k.querySelector('b').textContent]),
                        help.querySelector('p').textContent, document.querySelector('.s-access .ac-hint').getAttribute('aria-expanded'),
                        help.id === document.querySelector('.s-access .ac-hint').getAttribute('aria-controls')]; }""")
            page.keyboard.press("Escape")  # the focus is on the "?": Esc closes its help
            page.wait_for_selector(".s-access .ac-help", state="detached", timeout=WAIT)
            r["receipt"] = page.evaluate("""() => [document.querySelector('.s-receipt').textContent,
                window.FINDALINE_SEARCH.request.params.access, window.FINDALINE_SEARCH.values.access]""")
            # the receipt's part opens the field in Advanced: ticked, no dot
            page.click(".s-receipt button[data-field=access]")
            page.wait_for_function("() => document.activeElement?.closest('[data-field=access]')", timeout=WAIT)
            field = """() => { const box = document.querySelector('.s-pane [data-field=access]');
                return [window.FINDALINE_SEARCH.tab, box.querySelector('input').checked, box.classList.contains('s-is-changed'),
                        document.querySelector('.s-from').textContent.includes('Nothing differs from Basic yet.'),
                        box.closest('[data-topic]').dataset.topic, document.querySelector('.s-receipt').textContent.includes('access marked'),
                        window.FINDALINE_SEARCH.request.params.access ?? null]; }"""
            r["advanced"] = page.evaluate(field)
            # Advanced's field: the mock-up's label, and its "?" opens the same help in place (no bubble of its own)
            page.click(".s-pane [data-field=access] .ac-hint")
            page.wait_for_selector(".s-pane [data-field=access] .ac-help", timeout=WAIT)
            r["field"] = page.evaluate("""() => { const box = document.querySelector('.s-pane [data-field=access]');
                return [box.querySelector('label').textContent, box.querySelector('.ac-hint').getAttribute('aria-label'),
                        box.querySelectorAll('.ac-help .ac-key-row').length, box.querySelector('.ac-help p').textContent,
                        box.querySelectorAll('.u-hint-wrap').length]; }""")
            page.click(".s-pane [data-field=access] .ac-hint")
            page.wait_for_selector(".s-pane [data-field=access] .ac-help", state="detached", timeout=WAIT)
            page.click(".s-pane [data-field=access] input")
            page.wait_for_function("() => document.querySelector('.s-pane [data-field=access].s-is-changed')", timeout=WAIT)
            r["unticked"] = page.evaluate(field)
            page.click(".s-pane [data-field=access] .s-reset")
            page.wait_for_function("() => !document.querySelector('.s-pane [data-field=access].s-is-changed')", timeout=WAIT)
            r["reset"] = page.evaluate(field)
            r["csp"] = page.evaluate("() => window.CSP_VIOLATIONS")
        finally:
            browser.close()
    assert r["row"] == ["Reaching the anchors", "The result marks anchors you can walk to. No line is filtered out.",
                        "About reaching the anchors", "false", False, 4], r
    keys, text, expanded, controls = r["help"]
    assert keys == [["ac ac-2", "easy access:"], ["ac ac-1", "cannot tell:"], ["ac ac-0", "hard access:"]], r
    assert text.startswith("The site judges from the terrain if you can walk to an anchor") and expanded == "true", r
    assert controls is True, r
    assert r["receipt"][0].endswith("Rig: sag, no-fall zone 5 m, no A-frames · access marked, no line filtered out"), r
    assert r["receipt"][1:] == [True, True], r
    assert r["advanced"] == ["advanced", True, False, True, "anchors", True, True], r
    assert r["field"] == ["Mark anchors you can walk to", "About Mark anchors you can walk to", 3, text, 0], r
    assert r["unticked"] == ["advanced", False, True, False, "anchors", False, None], r
    assert r["reset"] == r["advanced"], r
    assert r["csp"] == [], r
