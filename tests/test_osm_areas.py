"""The areas of a name for the web app's two pickers ("Named OSM area", "Limit to"; map-start's Part C), offline:
osm.areas (only matches with an outline, at most PLACES_MAX, no outline kept or sent, its own rows in the table
"places", the quota hook only before a request), the quick lane's dispatch (jobs.quick_place) and /api/place's
"areas" (a bool, the place rate and the access of today). The matches are made on the pattern of Gate 0's real
answers (local/map-start-2026-11-26/gate0: Gozo's island among points, Jura's namesakes)."""

import json
import os
import sqlite3
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

pytest.importorskip("httpx2")
from fastapi.testclient import TestClient  # noqa: E402

import web  # noqa: E402
from test_public import (TOKEN, URL, _clients, _hold_rate_clock, _public_app, account_settings,  # noqa: E402,F401
                         providers, settings)


def _match(name, osm_type, osm_id, kind, addresstype="", lat=46.8, lon=6.0, box=("46.0", "47.5", "5.0", "7.5")):
    """A Nominatim jsonv2 match with polygon_geojson: `kind` the outline's type (None: no geojson at all)."""
    found = {"display_name": name, "lat": str(lat), "lon": str(lon), "type": "administrative", "category": "boundary",
             "osm_type": osm_type, "osm_id": osm_id, "boundingbox": list(box)}
    if addresstype:
        found["addresstype"] = addresstype
    ring = [[lon, lat], [lon + .1, lat], [lon, lat + .1], [lon, lat]]
    if kind == "Point":
        found["geojson"] = {"type": "Point", "coordinates": [lon, lat]}
    elif kind == "LineString":
        found["geojson"] = {"type": "LineString", "coordinates": ring[:2]}
    elif kind == "Polygon":
        found["geojson"] = {"type": "Polygon", "coordinates": [ring]}
    elif kind == "MultiPolygon":
        found["geojson"] = {"type": "MultiPolygon", "coordinates": [[ring]]}
    return found


# "jura": Gate 0 listed 5 areas of 7 matches; here 7 areas among 9 matches (more than PLACES_MAX), points between
JURA = [_match("Jura, Bourgogne-Franche-Comté, France métropolitaine, France", "relation", 7460, "Polygon", "county"),
        _match("Jura, Grand Est", "node", 1, "Point", "hamlet"),
        _match("Jura, Schweiz/Suisse/Svizzera/Svizra", "relation", 1697, "MultiPolygon", "state"),
        _match("Jura Road", "way", 2, "LineString", "road"),
        _match("Jura, Argyll and Bute, Alba / Scotland, United Kingdom", "relation", 3427, "MultiPolygon", "island"),
        _match("Jura, Győr, Győr-Moson-Sopron, Nyugat-Dunántúl, Magyarország", "relation", 2156, "Polygon",
               "city"),
        _match("Jura souabe, Baden-Württemberg, Deutschland", "relation", 9001, "Polygon", "region"),
        _match("Jura bernois, Bern/Berne, Schweiz/Suisse/Svizzera/Svizra", "relation", 9002, "Polygon"),
        _match("Jura (sixth area)", "way", 9003, "Polygon", "protected_area")]
GOZO = [_match("Għawdex, Malta", "relation", 9353903, "Polygon", "island", lat=36.04, lon=14.24),
        _match("Gozo, Victoria", "node", 3, "Point", "suburb"), _match("Gozo bus stop", "node", 4, "Point", "highway"),
        _match("Gozo Channel", "way", 5, "LineString", "ferry"),
        {**_match("Gozo without outline", "node", 6, None), "geojson": None}]
FIELDS = {"name", "lat", "lon", "bbox", "type", "addresstype", "osm_type", "osm_id"}


def _fake_nominatim(monkeypatch, answers):
    """osm._ask answering from a dict by the "q" of a search; returns the list of parameters asked."""
    import osm
    asked = []

    def ask(url, params, timeout, cache_dir):
        assert url == osm.SEARCH_URL
        asked.append(dict(params))
        return answers.get(params.get("q"), [])
    monkeypatch.setattr(osm, "_ask", ask)
    return asked


def test_areas_lists_only_areas(tmp_path, monkeypatch):
    """osm.areas: only the matches with a Polygon or a MultiPolygon, in Nominatim's order, cut to PLACES_MAX after the
    filter; each with its full name, centre, box as [S, W, N, E], type, addresstype (Nominatim's, as it comes; "" when
    not given), OSM type and id, never an outline. The request: the folded name, an outline at the coarse tolerance
    (only its type is read), up to AREAS_LIMIT matches, no language (the local names, as the worker's search)."""
    import osm
    asked = _fake_nominatim(monkeypatch, {"jura": JURA, "gozo": GOZO})
    listed = osm.areas("  JURA ", str(tmp_path))
    assert [m["osm_id"] for m in listed] == [7460, 1697, 3427, 2156, 9001] == \
        [r["osm_id"] for r in JURA if r["geojson"]["type"] in ("Polygon", "MultiPolygon")][:osm.PLACES_MAX]
    assert all(set(m) == FIELDS for m in listed), listed
    assert listed[0] == {"name": "Jura, Bourgogne-Franche-Comté, France métropolitaine, France", "lat": 46.8,
                         "lon": 6.0, "bbox": [46.0, 5.0, 47.5, 7.5], "type": "administrative", "addresstype": "county",
                         "osm_type": "relation", "osm_id": 7460}
    assert asked == [{"q": "jura", "format": "jsonv2", "polygon_geojson": 1, "polygon_threshold": 0.05, "limit": 10}]
    assert not any("geojson" in json.dumps(m) or "coordinates" in json.dumps(m) for m in listed)
    gozo = osm.areas("Gozo", str(tmp_path))  # one island among points, a line and a match without any outline
    assert [(m["name"], m["addresstype"]) for m in gozo] == [("Għawdex, Malta", "island")]
    again = osm.areas("jura", str(tmp_path))  # cached: the same answer
    assert again == listed and len(asked) == 2
    _fake_nominatim(monkeypatch, {"bern": [JURA[7]]})
    assert osm.areas("Bern", str(tmp_path))[0]["addresstype"] == ""  # not given: left empty, never made up


def test_areas_and_search_share_the_test_of_an_area(tmp_path, monkeypatch):
    """The pickers list what the worker's search can take: osm.search's first match with an area is the first match
    osm.areas lists for the same rows (osm.has_area, one test), a match without any outline (geojson null) left out
    by both."""
    import osm
    rows = [GOZO[4], GOZO[1], GOZO[3], *JURA[2:3], JURA[0]]
    _fake_nominatim(monkeypatch, {"x": rows, "X": rows})
    listed = osm.areas("x", str(tmp_path))
    found = osm.search("X", str(tmp_path))
    assert [m["osm_id"] for m in listed] == [1697, 7460]
    assert (found["osm_type"], found["osm_id"]) == (listed[0]["osm_type"], listed[0]["osm_id"])
    assert [osm.has_area(r) for r in rows] == [False, False, False, True, True]


def test_areas_have_their_own_rows(tmp_path, monkeypatch):
    """osm.areas' answers are rows of the table "places" under AREAS_KEY and the folded name, apart from
    osm.places' rows of the same name (each asks Nominatim once) and from osm.search's table; a cached answer asks
    nothing; a name without areas is stored as {} and asked again after FAILED_DAYS."""
    import osm
    cache_dir = str(tmp_path)
    asked = _fake_nominatim(monkeypatch, {"jura": JURA, "nowhere": GOZO[1:2]})
    places = osm.places("Jura", cache_dir)
    listed = osm.areas("Jura", cache_dir)
    assert len(places) == osm.PLACES_MAX and "osm_id" not in places[0] and listed[0]["osm_id"] == 7460
    assert osm.areas("jura", cache_dir) == listed and osm.places("JURA", cache_dir) == places
    assert [a.get("polygon_geojson") for a in asked] == [None, 1]  # one request each, then the cache
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        rows = dict(db.execute("SELECT query, answer FROM places").fetchall())
        assert set(rows) == {"jura", osm.AREAS_KEY + "jura"} and osm.AREAS_KEY == "\tareas:"
        assert json.loads(rows[osm.AREAS_KEY + "jura"]) == {"places": listed}
        assert db.execute("SELECT COUNT(*) FROM search").fetchone() == (0,)
    finally:
        db.close()
    assert osm.areas("Nowhere", cache_dir) == [] and osm.areas("nowhere", cache_dir) == [] and len(asked) == 3
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        nowhere = osm.AREAS_KEY + "nowhere"
        assert db.execute("SELECT answer FROM places WHERE query = ?", (nowhere,)).fetchone() == ("{}",)
        with db:  # stored longer ago than FAILED_DAYS
            db.execute("UPDATE places SET fetched_at = '2020-01-01T00:00:00+00:00' WHERE query = ?", (nowhere,))
    finally:
        db.close()
    assert osm.areas("nowhere", cache_dir) == [] and len(asked) == 4


@pytest.mark.parametrize("first", ["places", "areas"])
def test_place_box_text_never_reaches_the_areas_rows(tmp_path, monkeypatch, first):
    """A name typed into "Go to a place" that spells the areas' prefix ("areas:gozo") neither writes the row of the
    pickers' areas of "Gozo" (before them: they still ask Nominatim for "gozo" and list the island) nor reads it (after
    them: it asks Nominatim for its own text). The prefix starts with a tab, which a folded name never holds."""
    import osm
    cache_dir = str(tmp_path)
    asked = _fake_nominatim(monkeypatch, {"gozo": GOZO, "areas:gozo": []})
    if first == "places":
        assert osm.places("areas:gozo", cache_dir) == []
        assert [m["osm_id"] for m in osm.areas("Gozo", cache_dir)] == [9353903]
    else:
        assert [m["osm_id"] for m in osm.areas("Gozo", cache_dir)] == [9353903]
        assert osm.places("areas:gozo", cache_dir) == []
    assert sorted(a["q"] for a in asked) == ["areas:gozo", "gozo"], asked
    assert [m["osm_id"] for m in osm.areas("gozo", cache_dir)] == [9353903] and len(asked) == 2


def test_cli_text_of_a_name_without_an_area(tmp_path, monkeypatch):
    """A search of a name with no area (area.region, the worker's and the command line's) says it as the page does (the
    user's T16, error.osm_not_found): "by the name", the name given."""
    import area
    import messages
    _fake_nominatim(monkeypatch, {})
    with pytest.raises(messages.UserError) as raised:
        area.region("osm:Nowhere Land", str(tmp_path))
    assert str(raised.value) == "OpenStreetMap has no area by the name Nowhere Land. Check the name or use another one."
    assert (raised.value.code, raised.value.params) == ("osm_not_found", {"name": "Nowhere Land"})
    assert str(raised.value) == messages.text("error.osm_not_found", name="Nowhere Land")


def test_areas_quota_only_for_a_request(tmp_path, monkeypatch):
    """osm.areas goes through osm._ask: the user's quota hook (BEFORE_REQUEST) and the shared turn come before the
    request, once for a new name, never for a cached one; the HTTP layer gets the request's parameters."""
    import osm
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return GOZO

    def get(url, headers, timeout, params):
        calls.append(("get", params["q"], params["polygon_geojson"]))
        return Response()
    monkeypatch.setattr(osm.servicecounts, "get", get)
    monkeypatch.setattr(osm, "_nominatim_turn", lambda cache_dir: calls.append(("turn",)))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", lambda: calls.append(("quota",)))
    assert osm.areas("Gozo", str(tmp_path))[0]["osm_id"] == 9353903
    assert osm.areas("gozo ", str(tmp_path))[0]["osm_id"] == 9353903
    assert calls == [("quota",), ("turn",), ("get", "gozo", 1)]

    def over():
        raise ValueError("over the quota")
    monkeypatch.setattr(osm, "BEFORE_REQUEST", over)
    assert osm.areas("Gozo", str(tmp_path))  # cached: no hook
    with pytest.raises(ValueError):
        osm.areas("Comino", str(tmp_path))
    assert len(calls) == 3


def test_quick_lane_dispatch(tmp_path, monkeypatch):
    """jobs.quick_place: {"q", "areas": true} goes to osm.areas, anything else to osm.places, as before; both answer
    {"places": [...]} with the cache of the data folder."""
    import jobs
    import osm
    seen = []
    monkeypatch.setattr(osm, "areas", lambda q, cache_dir: seen.append(("areas", q, cache_dir)) or ["an area"])
    monkeypatch.setattr(osm, "places", lambda q, cache_dir: seen.append(("places", q, cache_dir)) or ["a place"])
    cache_dir = os.path.join(str(tmp_path), "cache")
    assert jobs.quick_place(str(tmp_path), {"q": "Gozo", "areas": True}) == {"places": ["an area"]}
    assert jobs.quick_place(str(tmp_path), {"q": "Gozo"}) == {"places": ["a place"]}
    assert jobs.quick_place(str(tmp_path), {"q": "Gozo", "areas": False}) == {"places": ["a place"]}
    assert seen == [("areas", "Gozo", cache_dir), ("places", "Gozo", cache_dir), ("places", "Gozo", cache_dir)]
    assert jobs.QUICK["place"] is jobs.quick_place


def _lane(app):
    """A worker's quick lane in a thread answering every place task with the request it got; stop() ends it."""
    jobs = app.state.jobs
    jobs.register("areas-lane")
    stop = threading.Event()

    def serve():
        while not stop.is_set():
            task = jobs.quick_claim("areas-lane")
            if task is None:
                time.sleep(0.02)
                continue
            jobs.quick_answer(task["id"], 200, {"places": [], "got": json.loads(task["request"])})
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return lambda: (stop.set(), thread.join(5))


def test_place_endpoint_areas(tmp_path, settings, account_settings, providers, monkeypatch):
    """/api/place's "areas": true asks the quick lane for {"q", "areas": true}; false or absent keeps today's task
    {"q"}; any other value (a string, a number, null, a list) is a 400 that spends no rate; a visitor gets 401 as
    before; the place rate counts the area lookups as the place lookups, a user without limits has none."""
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"place_rate": "3/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    with TestClient(app, base_url=URL) as visitor:
        headers = {"x-findaline-token": TOKEN, "origin": URL}
        assert visitor.post("/api/place", json={"q": "Gozo", "areas": True}, headers=headers).status_code == 401
    people = _clients(app, tmp_path, account_settings, ("a", "unlimited"))
    a = people["a"]
    stop = _lane(app)
    try:
        for wrong in ("true", 1, 0, None, [], {}):
            answer = a.post("/api/place", json={"q": "Gozo", "areas": wrong})
            assert answer.status_code == 400 and answer.json()["detail"] == "areas: true or false", (wrong, answer.text)
        assert a.post("/api/place", json={"q": "", "areas": True}).status_code == 400
        got = [a.post("/api/place", json=body).json()["got"]
               for body in ({"q": " Gozo ", "areas": True}, {"q": "Gozo", "areas": False}, {"q": "Gozo"})]
        assert got == [{"q": "Gozo", "areas": True}, {"q": "Gozo"}, {"q": "Gozo"}]
        assert a.post("/api/place", json={"q": "Gozo", "areas": True}).status_code == 429  # the fourth of 3/minute
        assert {people["unlimited"].post("/api/place", json={"q": "Gozo", "areas": True}).status_code
                for _ in range(5)} == {200}
    finally:
        stop()
        for client in people.values():
            client.close()


def test_picked_full_names_make_valid_requests():
    """A full name as a pick shows it (Nominatim's display_name with its commas, as Gate 0's longest, Park Jordana's
    119 characters; a pick sends it as the label of its object, tests/test_pick_osm_id.py, and a name typed again is
    sent as typed): osm:<display_name> is a valid request on the public site as the named area and as Limit to's name;
    a box stays a box."""
    from settings import Limits
    full = ("Park im. dr. Henryka Jordana, Półwsie Zwierzynieckie, Zwierzyniec, Kraków, województwo małopolskie, "
            "31-118, Polska")
    assert len(full) >= 100
    limits = Limits.load(public=True)
    named = web.check_request({"params": {"area": "osm:" + full}}, limits)
    assert named["params"]["area"] == "osm:" + full
    limited = web.check_request({"params": {"area": "cliffs", "within": "osm:" + full}}, limits)
    assert limited["params"]["within"] == "osm:" + full
    boxed = web.check_request({"params": {"area": "cliffs", "within": "36.0,14.15,36.1,14.35"}}, limits)
    assert boxed["params"]["within"] == "36.0,14.15,36.1,14.35"
    assert len("osm:" + full) <= 200 and web.PLACE_CHARS_MAX >= len(full)  # the field's text is looked up again
