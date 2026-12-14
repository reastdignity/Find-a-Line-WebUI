"""A picked area suggestion resolved by its OpenStreetMap id (the user's choice of 2026-12-13, "The object's OSM id"):
the area spec osm:<type>/<id>[:<label>] (osm.area_spec, on the table of cases tests/osm_area_specs.json that the
page's reader takes too: tests/test_viewer.py), osm.lookup (Nominatim's /lookup through osm._ask, cached under a key of
its own, a failure asked again after FAILED_DAYS), area.region resolving an object by its id and never by its label
(the Malta case: the country and the island share the full name "Malta"), the names a run shows (the lookup's, never
the label's: the run's name, its area text, its description) and the job's title (the label, before the lookup); a
request without a pick as before (its hash, its plan's record, its texts). Nominatim is off in the tests: osm._ask is
served from the fixtures below."""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import shapely

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import area as ar  # noqa: E402
import messages  # noqa: E402
import osm  # noqa: E402
import params as pm  # noqa: E402

TABLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "osm_area_specs.json")
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SPECS = json.load(open(TABLE, encoding="utf-8"))["cases"]


def _match(name, osm_type, osm_id, box, kind="Polygon"):
    """A Nominatim jsonv2 match with polygon_geojson: an outline of the box (W, S, E, N), or a point."""
    w, s, e, n = box
    geojson = ({"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]} if kind == "Polygon"
               else {"type": "Point", "coordinates": [w, s]})
    return {"display_name": name, "osm_type": osm_type, "osm_id": osm_id, "lat": str((s + n) / 2),
            "lon": str((w + e) / 2), "boundingbox": [str(s), str(n), str(w), str(e)], "type": "administrative",
            "geojson": geojson}


# The Malta case (the public site, 2026-12-13): the country (relation 365307, its box with the territorial waters) and
# the island (relation 7118334) both have the full name "Malta"; the name's search finds the country first
COUNTRY = _match("Malta", "relation", 365307, (13.9, 35.6, 14.75, 36.2))
ISLAND = _match("Malta", "relation", 7118334, (14.18, 35.79, 14.58, 35.99))
GOZO = _match("Għawdex, Malta", "relation", 9353903, (14.18, 36.0, 14.35, 36.09))
OBJECTS = {"R365307": COUNTRY, "R7118334": ISLAND, "R9353903": GOZO,
           "N5": _match("Malta bus stop", "node", 5, (14.5, 35.9, 14.5, 35.9), "Point")}


def _nominatim(monkeypatch, names=None, objects=None):
    """osm._ask answering a search by its "q" (names) and a lookup by its osm_ids (objects); returns what was asked:
    ("search", q) and ("lookup", osm_ids, the request's other parameters)."""
    names = {"Malta": [COUNTRY, ISLAND], "Gozo": [GOZO]} if names is None else names
    objects = OBJECTS if objects is None else objects
    asked = []

    def ask(url, params, timeout, cache_dir):
        if url == osm.LOOKUP_URL:
            asked.append(("lookup", params["osm_ids"], {k: v for k, v in params.items() if k != "osm_ids"}))
            return [objects[i] for i in params["osm_ids"].split(",") if i in objects]
        assert url == osm.SEARCH_URL
        asked.append(("search", params["q"]))
        return names.get(params["q"], [])
    monkeypatch.setattr(osm, "_ask", ask)
    return asked


def _read(spec):
    """An AreaSpec as the table writes it."""
    if spec is None:
        return None
    if spec.osm_id is None:
        return {"name": spec.name}
    return {"osm_type": spec.osm_type, "osm_id": spec.osm_id, "label": spec.label}


def test_area_specs_table():
    """osm.area_spec reads every case of the table the page's reader takes too: a name (stripped), an object only
    for a whole "<type>/<id>[:<label>]" (node, way, relation; no leading zero, at most 15 digits), its label stripped
    and None when empty, anything without "osm:" None."""
    assert len(SPECS) >= 30
    for text, expected in SPECS:
        assert _read(osm.area_spec(text)) == expected, text
    assert osm.area_spec(None) is None


def test_area_text_shows_a_name():
    """What people read of a spec: an object as "osm:<name>" (the lookup's name, else its label, else its type and
    id), everything else as it is, byte for byte."""
    for text in ("osm:Gozo", "osm: Gozo ", "coast", "36.0,14.15,36.1,14.35", "area.geojson", "osm:relation/07"):
        assert osm.area_text(text) == text and osm.area_text(text, "Elsewhere") == text
    assert osm.area_text("osm:relation/7118334:Malta") == "osm:Malta"
    assert osm.area_text("osm:relation/7118334:Kraków", "Malta") == "osm:Malta"
    assert osm.area_text("osm:relation/7118334") == "osm:relation/7118334"
    assert osm.area_text("osm:way/42:") == "osm:way/42"
    # the name alone (a run's name, a refusal's): a name's text as given after "osm:", an object's as area_text's
    assert osm.area_name("osm: Gozo ") == " Gozo " and osm.area_name("osm:relation/7118334:Malta") == "Malta"
    assert osm.area_name("osm:relation/7118334:Kraków", "Malta") == "Malta"
    assert osm.area_name("osm:relation/7118334") == "relation/7118334"
    for text in ("coast", "36.0,14.15,36.1,14.35", "area.geojson", ""):
        assert osm.area_name(text) == text  # not an "osm:" spec: as it is


def test_lookup_asks_the_object_once(tmp_path, monkeypatch):
    """osm.lookup: one request to Nominatim's /lookup (osm_ids R7118334, jsonv2, the outline), the object as Nominatim
    answers it, stored in the table "search" under "\\tlookup:R7118334" (a whole outline "\\tlookup:whole:R7118334"),
    then read from there."""
    cache_dir = str(tmp_path)
    asked = _nominatim(monkeypatch)
    assert osm.lookup("relation", 7118334, cache_dir) == ISLAND
    assert osm.lookup("relation", 7118334, cache_dir) == ISLAND
    assert asked == [("lookup", "R7118334", {"format": "jsonv2", "polygon_geojson": 1})]
    assert osm.lookup("relation", 7118334, cache_dir, whole=True) == ISLAND and len(asked) == 2
    assert osm.lookup("way", 7118334, cache_dir) == {} and asked[-1][1] == "W7118334"
    assert osm.lookup("node", 5, cache_dir) == {} and asked[-1][1] == "N5"  # a point: no area
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        rows = dict(db.execute("SELECT query, answer FROM search").fetchall())
    finally:
        db.close()
    assert set(rows) == {"\tlookup:R7118334", "\tlookup:whole:R7118334", "\tlookup:W7118334", "\tlookup:N5"}
    assert json.loads(rows["\tlookup:R7118334"]) == ISLAND and rows["\tlookup:N5"] == "{}"
    assert osm.lookup_key("relation", 7118334) == "\tlookup:R7118334" == osm.LOOKUP_KEY + "R7118334"


def test_lookup_takes_only_the_object_asked(tmp_path, monkeypatch):
    """An answer that is not the object asked (another type or id), not a list, or without an outline is no answer:
    {} (never a guess); an empty list (an id not there) too. A failure is asked again after FAILED_DAYS."""
    cache_dir = str(tmp_path)
    asked = _nominatim(monkeypatch, objects={"R1": ISLAND, "R2": {**ISLAND, "osm_type": "way", "osm_id": 2},
                                             "R3": {**ISLAND, "osm_id": 3, "geojson": None}})
    assert osm.lookup("relation", 1, cache_dir) == {}  # Nominatim's answer is relation 7118334, not 1
    assert osm.lookup("relation", 2, cache_dir) == {}  # a way
    assert osm.lookup("relation", 3, cache_dir) == {}  # the object, without an outline
    assert osm.lookup("relation", 9, cache_dir) == {}  # not there: []
    n = len(asked)
    _nominatim(monkeypatch, objects={"R9": {**ISLAND, "osm_id": 9}})
    assert osm.lookup("relation", 9, cache_dir) == {}  # a failure of today: from the cache
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        with db:  # stored longer ago than FAILED_DAYS
            db.execute("UPDATE search SET fetched_at = '2020-01-01T00:00:00+00:00' WHERE query = ?",
                       (osm.lookup_key("relation", 9),))
    finally:
        db.close()
    again = _nominatim(monkeypatch, objects={"R9": {**ISLAND, "osm_id": 9}})
    assert osm.lookup("relation", 9, cache_dir)["osm_id"] == 9 and len(again) == 1 and n == 4


def test_lookup_takes_the_id_as_a_number_or_its_text(tmp_path, monkeypatch):
    """The object asked is the one of its type whose osm_id is the id asked as a number (Nominatim's jsonv2 answer of
    2026-12-14) or as the text of that number; true, another number or another text is not it."""
    cache_dir = str(tmp_path)
    _nominatim(monkeypatch, objects={"R1": {**ISLAND, "osm_id": 1}, "R2": {**ISLAND, "osm_id": "2"},
                                     "R3": {**ISLAND, "osm_id": True}, "R4": {**ISLAND, "osm_id": "04"},
                                     "R5": {**ISLAND, "osm_id": 5.0}})
    assert osm.lookup("relation", 1, cache_dir)["osm_id"] == 1
    assert osm.lookup("relation", 2, cache_dir)["osm_id"] == "2"
    assert osm.lookup("relation", 5, cache_dir)["osm_id"] == 5.0  # the number 5
    assert osm.lookup("relation", 3, cache_dir) == {} and osm.lookup("relation", 4, cache_dir) == {}


@pytest.mark.parametrize("answer", [{"error": "x"}, "no", None])
def test_lookup_answer_that_is_no_list_stores_nothing(tmp_path, monkeypatch, answer):
    """An answer that is no list is an error of the request (requests.RequestException: the area fails as when
    Nominatim does not answer) and stores nothing: the next search asks again."""
    import requests
    cache_dir = str(tmp_path)
    monkeypatch.setattr(osm, "_ask", lambda *a: answer)
    with pytest.raises(requests.RequestException, match="answered no list"):
        osm.lookup("relation", 7118334, cache_dir)
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        assert db.execute("SELECT COUNT(*) FROM search").fetchone() == (0,)
    finally:
        db.close()
    asked = _nominatim(monkeypatch)
    assert osm.lookup("relation", 7118334, cache_dir) == ISLAND and len(asked) == 1


def test_picker_lists_are_asked_again_after_areas_days(tmp_path, monkeypatch):
    """A name's list of areas (osm.areas) is used for AREAS_DAYS and then asked again (an object OpenStreetMap no
    longer has leaves it); a list of today is not asked again; the place box's own rows (osm.places) never expire."""
    cache_dir = str(tmp_path)
    island_match = {**ISLAND, "addresstype": "island"}
    asked = _nominatim(monkeypatch, names={"malta island": [island_match], "malta": [COUNTRY]})
    assert [m["osm_id"] for m in osm.areas("Malta island", cache_dir)] == [7118334]
    assert osm.places("Malta", cache_dir)[0]["name"] == "Malta"
    assert osm.areas("malta island", cache_dir) and len(asked) == 2  # today's: from the cache
    old = (datetime.now(timezone.utc) - timedelta(days=osm.AREAS_DAYS + 1)).isoformat(timespec="seconds")
    young = (datetime.now(timezone.utc) - timedelta(days=osm.AREAS_DAYS - 1)).isoformat(timespec="seconds")
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        with db:
            db.execute("UPDATE places SET fetched_at = ?", (young,))
    finally:
        db.close()
    assert osm.areas("Malta island", cache_dir) and len(asked) == 2
    db = sqlite3.connect(os.path.join(cache_dir, "osm", "nominatim.sqlite"))
    try:
        with db:
            db.execute("UPDATE places SET fetched_at = ?", (old,))
    finally:
        db.close()
    assert osm.places("Malta", cache_dir) and len(asked) == 2  # the place box's row: kept
    gone = _nominatim(monkeypatch, names={"malta island": []})  # the island no longer listed
    assert osm.areas("Malta island", cache_dir) == [] and len(gone) == 1
    assert osm.AREAS_DAYS == 30


@pytest.mark.parametrize("fetched_at", ["2026-11-01", "2026-11-01T10:00:00", "yesterday"])
def test_a_lasting_answer_is_served_whatever_its_time_says(tmp_path, monkeypatch, fetched_at):
    """A stored answer that found something is served as main served it, whatever its fetched_at holds (a date, a
    time without an offset, no time): a search's row, a lookup's row, the place box's row and a reverse lookup's; the
    time is read only for a failure and for the pickers' lists (AREAS_DAYS), where a time without an offset counts as
    UTC and one that is no time as too old, so the list is asked again."""
    cache_dir = str(tmp_path)
    rows = {"search": {"Malta": COUNTRY, osm.lookup_key("relation", 7118334): ISLAND},
            "places": {"malta": {"places": [{"name": "Malta", "lat": 35.9, "lon": 14.4, "bbox": None, "type": "x"}]},
                       osm.AREAS_KEY + "malta": {"places": [{"name": "Malta", "osm_type": "relation", "osm_id": 1}]}},
            "reverse": {json.dumps({"lat": 35.9, "lon": 14.4, "format": "jsonv2"}, sort_keys=True): {"name": "M"}}}
    db = osm._nominatim_db(cache_dir)
    try:
        with db:
            for table, answers in rows.items():
                for key, answer in answers.items():
                    db.execute(f"INSERT INTO {table} VALUES (?, ?, ?)", (key, json.dumps(answer), fetched_at))
    finally:
        db.close()
    asked = _nominatim(monkeypatch, names={"malta": []})
    assert osm.search("Malta", cache_dir) == COUNTRY
    assert osm.lookup("relation", 7118334, cache_dir) == ISLAND
    assert osm.places("Malta", cache_dir)[0]["name"] == "Malta"
    assert osm.reverse(35.9, 14.4, cache_dir) == {"name": "M"}
    assert asked == []
    assert osm.areas("Malta", cache_dir) == [] and asked == [("search", "malta")]  # older than AREAS_DAYS, or unknown


def test_lookup_goes_through_the_quota_and_the_turn(tmp_path, monkeypatch):
    """osm.lookup asks through osm._ask: the user's quota hook (BEFORE_REQUEST) and the shared turn come before the
    request with the app's headers, once; a cached object asks neither; a quota over its limit refuses before."""
    calls = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [ISLAND]

    def get(url, headers, timeout, params):
        calls.append(("get", url, params["osm_ids"], headers == osm.cache.http_headers()))
        return Response()
    monkeypatch.setattr(osm.servicecounts, "get", get)
    monkeypatch.setattr(osm, "_nominatim_turn", lambda cache_dir: calls.append(("turn",)))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", lambda: calls.append(("quota",)))
    assert osm.lookup("relation", 7118334, str(tmp_path)) == ISLAND
    assert osm.lookup("relation", 7118334, str(tmp_path)) == ISLAND
    assert calls == [("quota",), ("turn",), ("get", osm.LOOKUP_URL, "R7118334", True)]

    def over():
        raise ValueError("over the quota")
    monkeypatch.setattr(osm, "BEFORE_REQUEST", over)
    with pytest.raises(ValueError):
        osm.lookup("relation", 365307, str(tmp_path))
    assert len(calls) == 3


def test_lookup_stored_simplified_above_the_limit(tmp_path, monkeypatch):
    """An object's outline above MAX_ANSWER_BYTES is stored simplified, as a search's (the first answer and the cached
    one the same); a whole one as it is, on its own row."""
    import math
    ring = [[14.2 + 0.2 * math.cos(k / 500 * math.tau), 35.9 + 0.1 * math.sin(k / 500 * math.tau)] for k in range(500)]
    big = {**ISLAND, "geojson": {"type": "Polygon", "coordinates": [ring + [ring[0]]]}}
    _nominatim(monkeypatch, objects={"R7118334": big})
    monkeypatch.setattr(osm, "MAX_ANSWER_BYTES", len(json.dumps(big)) // 2)
    first = osm.lookup("relation", 7118334, str(tmp_path))
    assert len(json.dumps(first)) <= osm.MAX_ANSWER_BYTES and first == osm.lookup("relation", 7118334, str(tmp_path))
    assert osm.lookup("relation", 7118334, str(tmp_path), whole=True) == big


def test_no_name_reads_a_lookup_row(tmp_path, monkeypatch):
    """A name never spells a lookup's key: area_spec strips the name (no leading tab), an --area or --within with a
    control character (a tab) is refused, and a whole search's key starts with "whole:"."""
    asked = _nominatim(monkeypatch, names={"lookup:R7118334": []})
    assert osm.lookup("relation", 7118334, str(tmp_path)) == ISLAND
    spec = osm.area_spec("osm:\tlookup:R7118334")
    assert spec.name == "lookup:R7118334" and osm.search_key(spec.name) != osm.lookup_key("relation", 7118334)
    assert osm.search(spec.name, str(tmp_path)) == {} and asked[-1] == ("search", "lookup:R7118334")
    assert not osm.search_key(spec.name, True).startswith(osm.LOOKUP_KEY)
    for field in ("area", "within"):
        with pytest.raises(ValueError, match=f"--{field}: no control characters"):
            pm.SearchParams(**{"area": "coast", "within": "osm:x", field: "osm:a\tlookup:R7118334"})


def test_malta_picks_resolve_to_themselves(tmp_path, monkeypatch):
    """The user's case: the country and the island of Malta share the full name "Malta". The typed name is searched as
    typed (the first match: the country, as before); each pick is its own object by its id, whatever the label; with
    the site's region limit (2 500 km²) the country is refused by its name, the island passes."""
    cache_dir = str(tmp_path)
    asked = _nominatim(monkeypatch)
    typed = ar.region("osm:Malta", cache_dir)
    island = ar.region("osm:relation/7118334:Malta", cache_dir)
    country = ar.region("osm:relation/365307:Malta", cache_dir)
    assert typed.bounds == country.bounds == (13.9, 35.6, 14.75, 36.2)
    assert island.bounds == (14.18, 35.79, 14.58, 35.99)
    assert ar.size_km2(shapely.box(*island.bounds)) < 2500 < ar.size_km2(shapely.box(*country.bounds))
    assert ar.region("osm:relation/7118334:Kraków", cache_dir).bounds == island.bounds  # the label never resolves
    assert ar.region("osm:relation/7118334", cache_dir).bounds == island.bounds
    assert asked == [("search", "Malta"), ("lookup", "R7118334", {"format": "jsonv2", "polygon_geojson": 1}),
                     ("lookup", "R365307", {"format": "jsonv2", "polygon_geojson": 1})]
    assert ar.region("osm:relation/7118334:Malta", cache_dir, max_km2=2500).bounds == island.bounds
    with pytest.raises(messages.UserError) as raised:
        ar.region("osm:relation/365307:Malta", cache_dir, max_km2=2500)
    error = raised.value
    assert (error.code, error.params["name"], error.params["max"]) == ("region_too_large", "Malta", 2500)
    assert str(error).startswith("osm:Malta: its bounding box covers ")
    assert messages.text("error.region_too_large", **error.params).startswith("Malta is too large: its box is ")
    with pytest.raises(messages.UserError) as typed_raised:  # a typed name as before: its name, its text
        ar.region("osm:Malta", cache_dir, max_km2=2500)
    assert typed_raised.value.params["name"] == "Malta" and str(typed_raised.value).startswith("osm:Malta: its ")


def test_the_lookups_name_not_the_label(tmp_path, monkeypatch):
    """An object's name is its lookup's display_name, kept by the area (Inputs.names -> Polygon.names) by its spec;
    the label is never taken as a name, and a name form keeps none. The record of the answers used (identity) names
    the lookup's row."""
    cache_dir = str(tmp_path)
    _nominatim(monkeypatch)
    inputs = ar.Inputs()
    ar.region("osm:relation/7118334:Kraków", cache_dir, inputs=inputs)
    ar.region("osm:Gozo", cache_dir, inputs=inputs)
    assert inputs.names == {"osm:relation/7118334:Kraków": "Malta"}
    record = inputs.identity(cache_dir)["nominatim"]
    assert [(a["table"], a["query"]) for a in record] == [("search", "\tlookup:R7118334"), ("search", "Gozo")]
    assert all(a["sha256"] for a in record)
    clipped = ar.from_spec("osm:relation/7118334:Island", 0.0, "osm:relation/365307:Country", cache_dir)
    assert clipped.names == {"osm:relation/7118334:Island": "Malta", "osm:relation/365307:Country": "Malta"}
    assert [a["query"] for a in clipped.describe()["identity"]["nominatim"]] == ["\tlookup:R365307",
                                                                                   "\tlookup:R7118334"]
    drawn = {"type": "Polygon", "coordinates": [[[14.3, 35.85], [14.4, 35.85], [14.4, 35.9], [14.3, 35.85]]]}
    within = ar.from_geometry(drawn, 0.0, "osm:relation/7118334:Malta", cache_dir)
    assert within.names == {"osm:relation/7118334:Malta": "Malta"}
    named = ar.from_spec("osm:Gozo", 0.0, None, cache_dir)
    assert named.names == {} and ar.from_geometry(drawn, 0.0, None, cache_dir).names == {}


def test_an_object_without_an_area_is_refused(tmp_path, monkeypatch):
    """An object Nominatim does not have, or one without an outline (a node), is refused with its own code and the
    pick's name (its label, else its type and id): error.osm_object_not_found."""
    cache_dir = str(tmp_path)
    _nominatim(monkeypatch)
    for spec, name in (("osm:relation/42:Malta", "Malta"), ("osm:node/5:Malta bus stop", "Malta bus stop"),
                       ("osm:relation/42", "relation/42")):
        with pytest.raises(messages.UserError) as raised:
            ar.region(spec, cache_dir)
        assert (raised.value.code, raised.value.params) == ("osm_object_not_found", {"name": name}), spec
        assert str(raised.value) == {  # the command line's words: the label once, when there is one
            "osm:relation/42:Malta": "OpenStreetMap has no area for relation/42 (Malta). Check the type and the id, "
                                     "or name the area instead: osm:<name>.",
            "osm:node/5:Malta bus stop": "OpenStreetMap has no area for node/5 (Malta bus stop). Check the type and "
                                         "the id, or name the area instead: osm:<name>.",
            "osm:relation/42": "OpenStreetMap has no area for relation/42. Check the type and the id, or name the area "
                               "instead: osm:<name>."}[spec]
    assert messages.text("error.osm_object_not_found", name="Malta") == \
        "OpenStreetMap has no area for Malta. Pick another area from the list, or type another name."


def _plan(params, names=None, owner=None):
    """The parts of a Plan the run's texts and the search's key read (search._search_key, _run_name, _run_params)."""
    import sag
    area = ar.Polygon(ar.region("36.0,14.15,36.1,14.35", ""))
    area.names = dict(names or {})
    return SimpleNamespace(params=pm.with_slope(params, 2.0), source=SimpleNamespace(id="malta"), resolution=2.0,
                           owner=owner, area=area, nmpt=None, obstacles=None, group_distance=20.0,
                           rigging=sag.Rigging(), end_zone=0, lift=0, square=0, access_on=False, paths=None)


# The hashes of main 5f512b8d (before this build) of three requests without a pick, as the worker reads a web request
# (jobs.search_params; source malta, resolution 2 m, owner None and 7): they must not move
BEFORE = {"osm:Malta": ("e4d5b7a8ae978a31", "c5a592b4c759a2ed"),
          "coast within osm:Gozo": ("a7770664378b4de7", "29ccdeb3600b82c2"),
          "drawn within osm:Malta": ("3a86134cf7d3c264", "436eee4265001387")}
REQUESTS = {"osm:Malta": {"area": "osm:Malta"}, "coast within osm:Gozo": {"area": "coast", "within": "osm:Gozo"},
            "drawn within osm:Malta": {"within": "osm:Malta"}}
DRAWN = {"type": "Polygon", "coordinates": [[[14.3, 35.85], [14.4, 35.85], [14.4, 35.9], [14.3, 35.85]]]}


def _web(values):
    import jobs
    request = {"params": values, **({"geometry": DRAWN} if "area" not in values else {})}
    return jobs.search_params(json.loads(json.dumps(request)))


@pytest.mark.parametrize("owner", [None, 7])
def test_hashes_of_requests_without_a_pick_stay(owner):
    """A request without a pick hashes as before (a tiled search of before resumes; the 2 % sample keeps its seed);
    the country's and the island's picks have keys of their own, apart from each other and from the name's."""
    import search
    column = 0 if owner is None else 1
    for name, values in REQUESTS.items():
        assert search._search_hash(_plan(_web(values), owner=owner)) == BEFORE[name][column], name
    keys = {spec: search._search_hash(_plan(_web({"area": spec}), owner=owner))
            for spec in ("osm:Malta", "osm:relation/365307:Malta", "osm:relation/7118334:Malta")}
    assert len(set(keys.values())) == 3, keys
    within = {spec: search._search_hash(_plan(_web({"area": "coast", "within": spec}), owner=owner))
              for spec in ("osm:Malta", "osm:relation/365307:Malta", "osm:relation/7118334:Malta")}
    assert len(set(within.values())) == 3, within


@pytest.mark.parametrize("owner", [None, 7])
def test_one_object_has_one_key(owner):
    """The search's key takes a picked object by its type and id alone (osm.area_key): the island's pick under any label
    (the page's, another one, a cut one, none) has one key, as Limit to and as a drawn area's limit; the country's is
    another; a name's key is the name's (no key of a request without a pick changes: the pins above)."""
    import search
    labels = ("osm:relation/7118334:Malta", "osm:relation/7118334:Malta island", "osm:relation/7118334:Mal…",
              "osm:relation/7118334", "osm: relation/7118334:Malta ")
    for make in (lambda s: {"area": s}, lambda s: {"area": "coast", "within": s}, lambda s: {"within": s}):
        island = {search._search_hash(_plan(_web(make(spec)), owner=owner)) for spec in labels}
        country = search._search_hash(_plan(_web(make("osm:relation/365307:Malta")), owner=owner))
        named = search._search_hash(_plan(_web(make("osm:Malta")), owner=owner))
        assert len(island) == 1 and country not in island and named not in island | {country}, (island, country)
    key = search._search_key(_plan(_web({"area": "coast", "within": "osm:relation/7118334:Malta"}), owner=owner))
    assert (key["params"]["area"], key["params"]["within"]) == ("coast", "osm:relation/7118334")
    assert osm.area_key("osm:relation/7118334:Malta") == "osm:relation/7118334"
    for text in ("osm:Malta", "osm: Gozo ", "coast", "36.0,14.15,36.1,14.35", "area.geojson", None):
        assert osm.area_key(text) == text


def test_the_runs_texts_show_names(tmp_path, monkeypatch):
    """The run's name, its area text and its description show an object by its lookup's name (never its id, never
    the request's label); run.json's params keep the spec as asked and the names by field only for an object. A
    request without a pick: its texts byte for byte as before, no "names"."""
    import runs
    import search
    island = _plan(pm.SearchParams(area="osm:relation/7118334:Kraków"), {"osm:relation/7118334:Kraków": "Malta"})
    assert search._run_name(island) == "Malta"
    assert search._area_text(island.params, island.area.names) == "osm:Malta"
    coast = _plan(pm.SearchParams(area="coast", within="osm:relation/9353903:Gozo"),
                  {"osm:relation/9353903:Gozo": "Għawdex, Malta"})
    assert search._run_name(coast) == "coast ±100 m within osm:Għawdex, Malta"
    params = search._run_params(coast)
    assert params["area"] == {"area": "coast", "buffer": coast.params.buffer, "within": "osm:relation/9353903:Gozo",
                              "names": {"within": "Għawdex, Malta"}}
    meta = {"params": {**params, "slope_threshold": 45}}
    assert runs.params_summary(meta).startswith("area coast ±100 m within osm:Għawdex, Malta, 2 m grid")
    named = search._run_params(island)["area"]
    assert named["names"] == {"area": "Malta"} and named["area"] == "osm:relation/7118334:Kraków"
    assert runs.params_summary({"params": {**search._run_params(island), "slope_threshold": 45}}).startswith(
        "area osm:Malta, 2 m grid")
    # without a pick: as before
    gozo = _plan(pm.SearchParams(area="coast", within="osm:Gozo"))
    assert search._run_name(gozo) == "coast ±100 m within osm:Gozo"
    assert search._run_params(gozo)["area"] == {"area": "coast", "buffer": gozo.params.buffer, "within": "osm:Gozo"}
    assert runs.params_summary({"params": {**search._run_params(gozo), "slope_threshold": 45}}).startswith(
        "area coast ±100 m within osm:Gozo, 2 m grid")
    assert search._run_name(_plan(pm.SearchParams(area="osm: Gozo "))) == " Gozo "
    # a run.json of before (no "names") and an object's run.json shown with a missing name: its label, else its id
    old = {"params": {"area": {"area": "osm:Gozo", "buffer": 100, "within": None}, "resolution": 1, "nmpt": "off",
                      "slope_threshold": 45, "min_length": 30, "max_length": 300}}
    assert runs.params_summary(old) == "area osm:Gozo, 1 m grid, slope ≥45°, 30–300 m, NMPT off"
    bare = {"params": {**old["params"], "area": {"area": "osm:relation/7118334", "buffer": 100, "within": None}}}
    assert runs.params_summary(bare).startswith("area osm:relation/7118334, 1 m grid")


def test_what_leaves_a_run_of_a_pick():
    """What leaves a run of a picked object (the export's lines.geojson: runs.public_meta; runs.js: runs._listed): its
    name and description by the lookup's name; its params keep the request's spec as asked (the object's type and id,
    with the label the page sent: the record of what was searched, which a name could not give back, since "osm:Malta"
    is the country) beside the lookup's name by field. A request without a pick: no "names" anywhere."""
    import runs
    import search
    picked = "osm:relation/7118334:Malta island"
    plan = _plan(pm.SearchParams(area=picked), {picked: "Malta"})
    plan.area.spec = {"area": plan.params.area, "buffer": plan.params.buffer, "within": None}
    meta = {"id": "2026-12-14_000000_Malta_0000000000000000", "name": search._run_name(plan), "created": "2026-12-14",
            "area": plan.area.describe(), "params": search._run_params(plan)}
    meta["description"] = runs.params_summary(meta)
    for shown in (runs.public_meta(meta), runs._listed(meta)):
        assert shown["name"] == "Malta" and shown["description"].startswith("area osm:Malta, 2 m grid"), shown
        assert shown["params"]["area"] == {"area": "osm:relation/7118334:Malta island", "buffer": plan.params.buffer,
                                           "within": None, "names": {"area": "Malta"}}
    assert runs.public_meta(meta)["area"]["spec"]["area"] == "osm:relation/7118334:Malta island"
    assert "area" not in runs._listed(meta)  # runs.js lists no area block
    named = _plan(pm.SearchParams(area="osm:Gozo"))
    assert "names" not in json.dumps(search._run_params(named))


def test_a_planned_search_of_a_pick_is_named_by_its_lookup(tmp_path, monkeypatch):
    """From a request to the run's name through search.plan_search (offline: the Żabi Koń clip as the elevation file,
    no outside host): a pick whose label is not its name ("Kraków") plans its object's outline, the plan's text shows
    the lookup's name, and the run is named by it."""
    for key, value in {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}.items():
        monkeypatch.setenv(key, value)
    import search
    square = (19.7522, 50.1546, 19.7590, 50.1580)  # W, S, E, N: inside the clip
    asked = _nominatim(monkeypatch, names={}, objects={"W77": _match("Żabi Koń, Gaj", "way", 77, square)})
    events = []
    params = pm.SearchParams(elevation_file=os.path.join(DATA, "zabi_kon_nmt.tif"), area="osm:way/77:Kraków",
                             max_length=150, water="off", fill_gaps="off", no_html=True)
    plan = search.plan_search(params, search.Paths(str(tmp_path), str(tmp_path / "work")),
                              lambda kind, text: events.append(text))
    assert plan.area.names == {"osm:way/77:Kraków": "Żabi Koń, Gaj"}
    assert plan.area.geometry.bounds == pytest.approx(square)
    assert search._run_name(plan) == "Żabi Koń, Gaj"
    assert any(str(text).startswith("Area: osm:Żabi Koń, Gaj, ") for text in events), events
    assert [a[:2] for a in asked] == [("lookup", "W77")]


def test_the_jobs_title_shows_the_label():
    """A job's title (the queue's, before the worker's lookup) shows a pick by its label, never its id; one without
    a label by its type and id (a request made by hand); everything else as before."""
    import web
    assert web.title(pm.SearchParams(area="osm:relation/7118334:Malta")) == "osm:Malta"
    assert web.title(pm.SearchParams(area="osm:relation/7118334")) == "osm:relation/7118334"
    assert web.title(pm.SearchParams(area="osm:Gozo")) == "osm:Gozo"
    assert web.title(pm.SearchParams(area="coast", within="osm:relation/1:Gozo")) == "coast"
    assert web.title(pm.SearchParams(area="osm:relation/7118334:Malta", name="Mine")) == "Mine"


def test_requests_with_a_pick_validate():
    """The id form validates where a name does (the named area, Limit to, a drawn area's limit) on the public site:
    no box check for Limit to, MAX_AREA_TEXT on the whole text (a label the page did not shorten is refused); a drawn
    area within a pick needs a service (jobs.request_area: None)."""
    import jobs
    import web
    from settings import Limits
    limits = Limits.load(public=True)
    for params in ({"area": "osm:relation/7118334:Malta"}, {"area": "cliffs", "within": "osm:relation/7118334:Malta"},
                   {"area": "coast", "within": "osm:way/42"}):
        checked = web.check_request({"params": params}, limits)["params"]
        assert {k: checked.get(k) for k in params} == params
    long = "osm:relation/7118334:" + "M" * (pm.MAX_AREA_TEXT - len("osm:relation/7118334:") + 1)
    for params in ({"area": long}, {"area": "cliffs", "within": long}):
        with pytest.raises(ValueError, match=f"at most {pm.MAX_AREA_TEXT} characters"):
            web.check_request({"params": params}, limits)
    assert web.check_request({"params": {"area": long[:-1]}}, limits)["params"]["area"] == long[:-1]
    assert jobs.request_area({"params": {"within": "osm:relation/7118334:Malta"}, "geometry": DRAWN}) is None
