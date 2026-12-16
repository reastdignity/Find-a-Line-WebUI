"""A tiled run in use, seen from the web app: two jobs of one request computing at once keep their own runs (the
real Jobs.admission and Jobs.claim, the compute phases stood in for by processes), and the public site serves
nothing of runs/_locks."""

import json
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cache  # noqa: E402
import jobs as jb  # noqa: E402
import search  # noqa: E402
from settings import PUBLIC, Limits  # noqa: E402
from test_public import (account_settings, clip_run, providers, run_people, settings, RUN_A)  # noqa: E402,F401
from test_run_hold import answer, children, held_elsewhere, let_go_under, opens_and_waits  # noqa: E402
from test_search_findings import AREA, _plan  # noqa: E402

SAVED = ("lines.arrow", "profiles.arrow", "map.html", "ATTRIBUTION.txt", "run.json")


def test_two_jobs_of_one_request_keep_their_own_runs(tmp_path, monkeypatch):
    """Two jobs of one user whose requests differ in their names only (one search: the same _search_hash), admitted
    by Jobs.admission and claimed into "computing" together by Jobs.claim with two compute slots and the shared
    memory budget (the public site's settings; the disk's free space stood in for). Each job's compute phase is a
    process that opens its run through search._open_run (no search, no host: the run's name is the request's).
    The first job's process holds its run; the second's gets a folder of its own. The first saves (a stand-in
    writing the files save_run writes, run.json last) and its job is done; then the second's save_run fails inside
    its try (a failure forced in its plan): the first run's files all stay and its job stays done."""
    limits = Limits(**{**PUBLIC, "compute_slots": 2, "download_slots": 2})
    jobs = jb.Jobs(str(tmp_path), public=True)
    real_usage = shutil.disk_usage
    monkeypatch.setattr(jb.shutil, "disk_usage", lambda path: real_usage(path)._replace(free=int(500e9)))
    names = {"First": None, "Second": None}
    for name in names:
        names[name] = jobs.add({"params": {**AREA, "name": name}}, "Gozo", user_id=7,
                               check=jobs.admission(7, limits, limited=True))
    for _ in names:
        assert jobs.claim("queued", "downloading", "w1")
    for job in names.values():
        jobs.set_search(job, "geoportal", 1.0, 100.0)
        jobs.set(job, "ready")
    budget = jb.Budget(search.compute_room(limits, total=20 * 1024 ** 3), *limits.reservation())
    assert all(jobs.claim("ready", "computing", "w1", budget=budget) for _ in names)
    assert {jobs.get(job)["status"] for job in names.values()} == {"computing"}
    hashes = {search._search_hash(_plan(jb.search_params(json.loads(jobs.get(job)["request"])), 7))
              for job in names.values()}
    assert len(hashes) == 1
    runs = str(tmp_path / "runs")
    os.makedirs(runs)
    try:
        with children() as start:
            first, first_conn = start(opens_and_waits, runs, {"name": "First"}, 7)
            first_run = answer(first_conn)
            assert held_elsewhere(runs, os.path.basename(first_run))
            second, second_conn = start(opens_and_waits, runs, {"name": "Second"}, 7)
            second_run = answer(second_conn)
            assert os.path.normcase(second_run) != os.path.normcase(first_run)
            first_conn.send("saved")
            assert answer(first_conn) == "saved"
            assert jobs.set(names["First"], "done", when=("computing",), run_id=os.path.basename(first_run))
            second_conn.send("fail save")
            assert answer(second_conn) == "run_not_saved"
            assert sorted(n for n in os.listdir(first_run) if n in SAVED) == sorted(SAVED)
            assert json.loads(open(os.path.join(first_run, "progress.json"), encoding="utf-8").read())["status"] \
                == "done"
            assert sorted(os.listdir(second_run)) == ["progress.json"]
            assert jobs.get(names["First"])["status"] == "done"
            for conn in (first_conn, second_conn):
                conn.send("end")
    finally:
        let_go_under(tmp_path)


def test_the_public_site_serves_nothing_of_the_lock_folder(run_people, tmp_path):
    """/runs/_locks/<file> answers 404 to everyone, the owner of the run and an administrator too."""
    folder = tmp_path / "runs" / cache.RUN_LOCKS
    folder.mkdir()
    (folder / f"{RUN_A}.lock").write_bytes(b"")
    for who in ("a", "admin", "anonymous"):
        client = run_people[who]
        for path in (f"/runs/{cache.RUN_LOCKS}/{RUN_A}.lock", f"/runs/{cache.RUN_LOCKS}/map.html",
                     f"/runs/{cache.RUN_LOCKS}/"):
            assert client.get(path).status_code == 404, (who, path)
