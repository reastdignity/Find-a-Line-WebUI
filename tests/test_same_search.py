"""The queue refuses a search equal to one of the same user that still waits or runs (jobs.Jobs.same_search, web's
`queue`): every field of the validated request compared, the name left out; for every user (limited, without limits,
an administrator, the local app's one user) whatever the server's limits; nothing stored, one coded text (409
same_search) in the audit log as a quota's refusal; accepted again once the first has ended. An OpenStreetMap job and a
stored request that cannot be read today are never compared."""

import json
import os
import sys
import threading

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import audit  # noqa: E402
import jobs as jb  # noqa: E402
import web  # noqa: E402

pytest.importorskip("httpx2")
from fastapi.testclient import TestClient  # noqa: E402
from test_public import LOCAL, POINT, TOKEN, account_settings, providers, settings  # noqa: E402,F401
from test_public_rates import job_site, read  # noqa: E402

SENTENCE = ("This search is already waiting or running. Wait until it ends, or change a setting to start "
            "another.")
SQUARE = {"type": "Polygon", "coordinates": [[[19.75, 50.15], [19.76, 50.15], [19.76, 50.16], [19.75, 50.16],
                                              [19.75, 50.15]]]}
OTHER_SQUARE = {"type": "Polygon", "coordinates": [[[19.77, 50.15], [19.78, 50.15], [19.78, 50.16], [19.77, 50.16],
                                                    [19.77, 50.15]]]}


def counts(jobs) -> tuple:
    """(job rows, event rows, usage rows) of the queue's database."""
    return tuple(read(jobs.path, f"SELECT COUNT(*) FROM {table}")[0] for table in ("jobs", "events", "usage"))


def is_refusal(answer) -> bool:
    detail = answer.json().get("detail")
    return answer.status_code == 409 and isinstance(detail, dict) and detail.get("code") == "same_search"


@pytest.fixture
def site(tmp_path, settings, account_settings, providers, monkeypatch):  # noqa: F811
    """The public site with room for several searches of a user at once (the quota of searches waiting or running
    must not answer first), the clients of a, b and an administrator."""
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch, jobs_active_max=10)
    yield site
    for client in site["people"].values():
        client.close()


@pytest.fixture
def local(tmp_path):
    """The local app's client (its one user, LOCAL, has no id) and its queue."""
    (tmp_path / "local").mkdir()
    app = web.create_app(str(tmp_path / "local"), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        client.headers["x-findaline-token"] = TOKEN
        yield client, app.state.jobs


# --- What is equal ---

def test_an_equal_search_is_refused_while_the_first_waits(site):
    """A second request equal to a waiting search of the same user is refused with the coded text (409
    same_search, no params) and stores nothing: no job, no event, no quota row."""
    a, jobs = site["people"]["a"], site["jobs"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    before = counts(jobs)
    answer = a.post("/api/jobs", json={"params": POINT})
    assert is_refusal(answer), answer.text
    assert answer.json()["detail"] == {"message": SENTENCE, "code": "same_search", "params": {}}
    assert counts(jobs) == before


def test_two_spellings_of_one_value_are_one_search(site):
    """The parameters are compared as the search reads them: a number sent as a text, or with a decimal point,
    is the same value; a setting left at its default equals the default given."""
    a = site["people"]["a"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    for params in ({"lat": "50.1", "lon": "19.7", "radius": "100"}, {**POINT, "radius": 100.0}):
        answer = a.post("/api/jobs", json={"params": params})
        assert is_refusal(answer), (params, answer.text)


def test_a_default_given_is_the_same_search(site):
    """A setting given at its default value equals the same setting left out."""
    import params as pm
    a = site["people"]["a"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    default = pm.SearchParams(**POINT).max_length
    answer = a.post("/api/jobs", json={"params": {**POINT, "max_length": default}})
    assert is_refusal(answer), answer.text


def test_a_name_alone_does_not_make_another_search(site):
    """The run's name is left out of the comparison: two requests that differ only in their names are one search,
    and the second is refused."""
    a = site["people"]["a"]
    assert a.post("/api/jobs", json={"params": {**POINT, "name": "First"}}).status_code == 200
    answer = a.post("/api/jobs", json={"params": {**POINT, "name": "Second"}})
    assert is_refusal(answer), answer.text
    assert is_refusal(a.post("/api/jobs", json={"params": POINT}))


def test_a_changed_setting_is_another_search(site):
    """A request that differs in any setting but the name is another search, and is queued."""
    a, jobs = site["people"]["a"], site["jobs"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    for params in ({**POINT, "radius": 101}, {**POINT, "lat": 50.2}, {**POINT, "slope_threshold": 50}):
        answer = a.post("/api/jobs", json={"params": params})
        assert answer.status_code == 200, (params, answer.text)
    assert len(jobs.all(a.user_id)) == 4


def test_a_drawn_area_is_compared_too(site):
    """A drawn or uploaded area is part of the request: the same geometry with the same settings is refused,
    another geometry or another setting is queued."""
    a = site["people"]["a"]
    assert a.post("/api/jobs", json={"params": {}, "geometry": SQUARE}).status_code == 200
    answer = a.post("/api/jobs", json={"params": {}, "geometry": SQUARE})
    assert is_refusal(answer), answer.text
    assert a.post("/api/jobs", json={"params": {}, "geometry": OTHER_SQUARE}).status_code == 200
    assert a.post("/api/jobs", json={"params": {"buffer": 50}, "geometry": SQUARE}).status_code == 200


def test_a_stored_search_of_the_same_area_is_not_checked_as_an_area_again(site, monkeypatch):
    """A drawn area's validation (area.check_geometry) runs no more often for a start while several searches of the
    same area wait than for a start with none: the stored rows' geometry equals the new request's, validated already.
    An equal start is refused, one with another setting queued."""
    import area
    a, b = site["people"]["a"], site["people"]["b"]
    calls = []
    real = area.check_geometry
    monkeypatch.setattr(area, "check_geometry", lambda value: calls.append(1) or real(value))
    assert b.post("/api/jobs", json={"params": {"buffer": 50}, "geometry": SQUARE}).status_code == 200
    alone = len(calls)  # a start with no live search of its user
    assert alone >= 1
    for buffer in (60, 70, 80):
        assert a.post("/api/jobs", json={"params": {"buffer": buffer}, "geometry": SQUARE}).status_code == 200
    calls.clear()
    answer = a.post("/api/jobs", json={"params": {"buffer": 70}, "geometry": SQUARE})
    assert is_refusal(answer), answer.text
    assert len(calls) <= alone, calls
    calls.clear()
    assert a.post("/api/jobs", json={"params": {"buffer": 90}, "geometry": SQUARE}).status_code == 200
    assert len(calls) <= alone, calls


def test_equal_requests_at_once_queue_one(tmp_path):
    """The check runs in the insert's write transaction: eight equal requests at once of one user queue exactly
    one, with no limits at all; the local app's jobs (no user) likewise."""
    jobs = jb.Jobs(str(tmp_path))
    request = {"params": dict(POINT), "geometry": None}
    for user_id in (7, None):
        start, added, refused = threading.Barrier(8), [], []

        def one():
            start.wait()
            try:
                added.append(jobs.add(request, "at once", user_id, check=jobs.same_search(user_id, request)))
            except jb.QuotaExceeded as e:
                refused.append((e.status, e.code))
        threads = [threading.Thread(target=one) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(added) == 1 and refused == [(409, "same_search")] * 7, (user_id, added, refused)


# --- Whom it checks ---

def test_every_kind_of_user_is_checked(site, tmp_path, account_settings):  # noqa: F811
    """A limited user, a user without limits and an administrator are each refused an equal second search."""
    from test_public import _clients
    people = site["people"]
    people.update(_clients(site["app"], tmp_path, account_settings, ("unlimited",)))
    for who in ("a", "unlimited", "admin"):
        client = people[who]
        assert client.post("/api/jobs", json={"params": POINT}).status_code == 200, who
        answer = client.post("/api/jobs", json={"params": POINT})
        assert is_refusal(answer), (who, answer.text)


def test_one_users_search_never_refuses_anothers(site):
    """The same request of another user is queued: each user's searches are compared among themselves."""
    a, b = site["people"]["a"], site["people"]["b"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    assert b.post("/api/jobs", json={"params": POINT}).status_code == 200
    assert is_refusal(b.post("/api/jobs", json={"params": POINT}))


def test_the_local_app_checks_its_one_user(local, tmp_path):
    """The local app (no limits, its one user without an id) refuses an equal second search with the same text as
    the public site; a job of a user id in its queue is not one of its own."""
    client, jobs = local
    jobs.add({"params": dict(POINT), "geometry": None}, "someone's", 7)
    assert client.post("/api/jobs", json={"params": POINT}).status_code == 200
    answer = client.post("/api/jobs", json={"params": POINT})
    assert is_refusal(answer), answer.text
    assert answer.json()["detail"]["message"] == SENTENCE
    assert len(jobs.all(None)) == 2


# --- Only while the first is alive ---

@pytest.mark.parametrize("end", ["done", "failed", "cancelled"])
def test_the_same_search_is_accepted_once_the_first_has_ended(site, end):
    """Once the first search is done, failed or cancelled, the same request is queued again."""
    a, jobs = site["people"]["a"], site["jobs"]
    first = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    assert is_refusal(a.post("/api/jobs", json={"params": POINT}))
    jobs.set(first, end)
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200


@pytest.mark.parametrize("status", ["ready", "downloading", "computing"])
def test_a_search_that_downloads_or_computes_counts(site, status):
    """A search ready to compute, downloading or computing counts as one that waits."""
    a, jobs = site["people"]["a"], site["jobs"]
    first = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    jobs.set(first, status)
    assert is_refusal(a.post("/api/jobs", json={"params": POINT}))


def test_a_search_asked_to_cancel_counts_until_it_has_ended(site):
    """A computing search whose cancel was asked (its worker alive) still counts; once cancelled it does not."""
    a, jobs = site["people"]["a"], site["jobs"]
    jobs.register("w1")
    first = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    assert jobs.claim("queued", "computing", "w1")["id"] == first
    assert a.delete(f"/api/jobs/{first}").status_code == 200
    assert jobs.get(first)["status"] == "computing"
    assert is_refusal(a.post("/api/jobs", json={"params": POINT}))
    jobs.set(first, "cancelled")
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200


def test_run_again_is_checked_as_a_new_search(site):
    """"Run again" of a finished search is queued as today; while an equal search waits it is refused the same way,
    and a removed search no longer counts."""
    a, jobs = site["people"]["a"], site["jobs"]
    done = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    jobs.set(done, "done")
    again = a.post(f"/api/jobs/{done}/again")
    assert again.status_code == 200, again.text
    before = counts(jobs)
    answer = a.post(f"/api/jobs/{done}/again")
    assert is_refusal(answer), answer.text
    assert counts(jobs) == before
    assert a.delete(f"/api/jobs/{again.json()['id']}").status_code == 200  # cancelled at once: it waited
    assert jobs.remove(again.json()["id"])
    assert a.post(f"/api/jobs/{done}/again").status_code == 200


# --- Not for other jobs ---

def test_openstreetmap_jobs_are_not_compared(tmp_path):
    """An OpenStreetMap job ("osm" in its request) is never refused by the check, and a waiting one is no match."""
    jobs = jb.Jobs(str(tmp_path))
    request = {"osm": {"action": "extract", "region": "europe/malta"}}
    for _ in range(2):
        jobs.add(request, "OSM", 7, check=jobs.same_search(7, request))
    jobs.add(web.OSM_INDEX_JOB, "OSM index", 7, check=jobs.same_search(7, web.OSM_INDEX_JOB))
    search = {"params": dict(POINT), "geometry": None}
    jobs.add(search, "search", 7, check=jobs.same_search(7, search))
    assert len(jobs.all(7)) == 4


def test_a_stored_request_that_cannot_be_read_today_is_no_match(site):
    """A waiting job whose stored request cannot be validated today (an unknown field, a value out of range, no
    params) is no match and never makes the check fail."""
    a, jobs = site["people"]["a"], site["jobs"]
    for stored in ({"params": {**POINT, "retired_field": 1}, "geometry": None},
                   {"params": {**POINT, "slope_threshold": "steep"}, "geometry": None},
                   {"params": "x"}, {"geometry": None}, ["not", "a", "request"]):
        jobs.add(stored, "of before", a.user_id)
    answer = a.post("/api/jobs", json={"params": POINT})
    assert answer.status_code == 200, answer.text
    assert is_refusal(a.post("/api/jobs", json={"params": POINT}))


def test_a_stored_search_without_a_request_is_no_match(site):
    """A waiting job of the user whose stored request is no text (SQL NULL) is no match: a start is queued, not
    answered with an error."""
    import sqlite3
    a, jobs = site["people"]["a"], site["jobs"]
    db = sqlite3.connect(jobs.path)
    try:
        with db:
            db.execute("INSERT INTO jobs (id, created, status, request, title, user_id, unlimited) "
                       "VALUES ('20261201-000000-000001', '2026-12-01T00:00:00', 'queued', NULL, 'no request', ?, 0)",
                       (a.user_id,))
    finally:
        db.close()
    answer = a.post("/api/jobs", json={"params": POINT})
    assert answer.status_code == 200, answer.text


# --- Where the check runs ---

def test_the_start_checks_in_the_inserts_own_transaction(site, monkeypatch):
    """The web's start hands the check to Jobs.add, which runs it in the insert's write transaction. Forced: a stand-in
    around Jobs.add stores an equal waiting search of the same user inside that transaction, just before the check
    given to add runs. Had the start checked on a connection of its own before the insert, that check would have
    found nothing and the start would be stored; it is refused, and the transaction (the stand-in's row too) rolled
    back. A second start without the stand-in is stored: exactly one of the two."""
    import cache
    a, jobs = site["people"]["a"], site["jobs"]
    real = jobs.add

    def add(request, title, user_id=None, check=None, unlimited=False):
        def an_equal_search_first(db):
            db.execute("INSERT INTO jobs (id, created, status, request, title, user_id, unlimited) "
                       "VALUES ('20261201-000000-000002', ?, 'queued', ?, 'stored meanwhile', ?, 0)",
                       (cache.now_iso(), json.dumps(request), user_id))
            if check is not None:
                check(db)
        return real(request, title, user_id, check=an_equal_search_first, unlimited=unlimited)
    monkeypatch.setattr(jobs, "add", add)
    answer = a.post("/api/jobs", json={"params": POINT})
    assert is_refusal(answer), answer.text
    assert counts(jobs)[0] == 0
    monkeypatch.setattr(jobs, "add", real)
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    assert counts(jobs)[0] == 1


# --- The refusal ---

def test_the_refusal_is_in_the_audit_log_as_a_quotas(site, tmp_path):
    """The refusal is one audit row "refused" as a quota's: its reason and status only, no field of the request."""
    a = site["people"]["a"]
    assert a.post("/api/jobs", json={"params": {**POINT, "name": "My place"}}).status_code == 200
    assert is_refusal(a.post("/api/jobs", json={"params": {**POINT, "name": "My place"}}))
    [row] = [e for e in audit.Audit(str(tmp_path)).entries(a.user_id) if e["action"] == "refused"]
    assert set(row["detail"]) == {"reason", "status"} and row["detail"]["status"] == 409
    assert row["target"] is None
    text = json.dumps(row["detail"])
    assert "My place" not in text and "50.1" not in text and "19.7" not in text


def test_a_refused_start_counts_against_the_start_rate(tmp_path, settings, account_settings, providers,  # noqa: F811
                                                        monkeypatch):
    """The rate of started searches is counted before the queue is reached, so an equal start that is refused counts
    as one start (as a start refused by a quota does)."""
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch, jobs_active_max=10,
                    job_rate="3/minute")
    a = site["people"]["a"]
    try:
        assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
        assert is_refusal(a.post("/api/jobs", json={"params": POINT}))
        assert a.post("/api/jobs", json={"params": {**POINT, "radius": 101}}).status_code == 200
        answer = a.post("/api/jobs", json={"params": {**POINT, "radius": 102}})
        assert answer.status_code == 429 and answer.json()["detail"]["code"] == "rate_job", answer.text
    finally:
        for client in site["people"].values():
            client.close()
