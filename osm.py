"""
OpenStreetMap data kept in the cache (cache/osm, see cache.py).

- Themes: features of one kind on a fixed grid of 0.25° tiles, stored as GeoJSON
  (cache/osm/themes/<theme>/<tile>.geojson), so nearby searches share tiles and
  large areas are just more tiles:
    coastline  natural=coastline ways (the sea mask, coast.py)
    cliff      natural=cliff ways and climbing=crag features (search areas)
    landcover  woods and forests, bare rock and scree, as ways and multipolygon relations
               (tools/study_landcover.py; polygons() makes areas of them)
  A tile comes from the Overpass API, or from the downloaded Geofabrik extracts
  (osmextract.py) when they cover it whole; such tiles are rebuilt when the extracts
  are updated. landcover always comes from Overpass (osmextract.EXTRACT_THEMES: a
  country's land cover is about 100 times the other themes).
- Nominatim answers (cache/osm/nominatim.sqlite): place names and countries, so the
  same point is not asked twice; the areas of a name (search), the matches of the web app's
  place box (places) and of its two area pickers (areas: only areas, under a key prefix of
  places' table, asked again after AREAS_DAYS), and an object picked from them by its type and id (lookup,
  under a key prefix of search's table).
- Area specs (area_spec): "osm:<name>" is a name searched as typed; "osm:<type>/<id>" and
  "osm:<type>/<id>:<label>" name one object (a pick of the web app's pickers), its label only for people:
  area_text and area_name what people read of a spec, area_key what a search's key takes (the type and id alone).
A run records the tiles and answers its coastline and its area were built from (theme_files, stored_answer: their
checksums, in run.json's `identity`).

The public servers ask for moderation, and every process of the app (the CLI, the web
worker, its phase processes) shares them: Nominatim gets at most one request per second
through a rate limiter kept in cache/osm/nominatim-rate.sqlite (pyrate-limiter), Overpass
one query at a time through a lock file, cache/osm/overpass.lock (filelock), at most
OVERPASS_DAY_MAX queries per UTC day (cache/osm/overpass-day.sqlite) and a pause after the
server refuses one (429, 406).
"""

import contextlib
import hashlib
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

import requests
import shapely
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon, shape
from shapely.ops import polygonize, unary_union

import cache
import messages
import servicecounts

# The one Overpass server asked (FINDALINE_OVERPASS_URL replaces it, an operator's choice). No
# automatic fallback: maps.mail.ru, the second one tried until 2026-11, answered 504 to every query
# on 2026-11-01, and a server tried after another only doubles the load of a busy hour
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
OVERPASS_WAIT_S = 600  # how long a query waits for the one of another process (each query takes up to 120 s)
# Queries per UTC day per data folder, all processes together (FINDALINE_OVERPASS_DAY_MAX replaces it).
# The OSM wiki's Overpass page (https://wiki.openstreetmap.org/wiki/Overpass_API, 2026-11-01) asks
# regular use to stay below 100 queries a day, summed over all users of an application; 75, the user's choice
# (2026-11-01), stays below it with a margin. Cached theme tiles and tiles built from the extracts never count.
OVERPASS_DAY_MAX = 75
# How OverpassDayMax's text starts (tests/regression.py tells the cap, a search that did not ask, from an Overpass
# that did not answer by it: reword it here only)
DAY_MAX_TEXT = "the {limit} Overpass queries of today (UTC) are used up"
# After a 429 (too many requests) or a 406 (refused) the server is left alone at least this long
# (the wiki: wait before trying again), or as long as its Retry-After asks, up to OVERPASS_PAUSE_MAX_S
OVERPASS_PAUSE_S = 30
OVERPASS_PAUSE_MAX_S = 120
OVERPASS_REFUSED = (429, 406)
_sleep = time.sleep  # patched by the tests (call it through the module)
TILE_DEG = 0.25
# What each theme holds: (OSM type, key, value); the Overpass queries and the
# extracts (osmextract.py) use the same list
THEME_TAGS = {
    "coastline": [("way", "natural", "coastline")],
    "cliff": [("way", "natural", "cliff"), ("node", "climbing", "crag"), ("way", "climbing", "crag"),
              ("relation", "climbing", "crag")],
    # Land cover, the obstacle study's judge of what a surface model's pixel is (tools/study_landcover.py):
    # trees, and bare rock and scree (buildings come from ESA WorldCover there). From Overpass only, never
    # from the extracts (osmextract.EXTRACT_THEMES: 936 MB of Poland's, against 8.8 MB of the others)
    "landcover": [(kind, key, value) for key, value in (("natural", "wood"), ("landuse", "forest"),
                                                        ("natural", "bare_rock"), ("natural", "scree"))
                  for kind in ("way", "relation")],
}
THEMES = {name: "".join(f'{kind}["{key}"="{value}"]({{bbox}});' for kind, key, value in tags)
          for name, tags in THEME_TAGS.items()}


def tiles(west: float, south: float, east: float, north: float) -> List[Tuple[float, float]]:
    """South-west corners of the 0.25° tiles covering a WGS84 box, south to north and, within a
    row, west to east (both edges inclusive). A box with west > east crosses 180° (as rasterio's
    transform_bounds gives the box of a grid spanning it): the tiles of both sides, west..180°
    first, then -180°..east."""
    def steps(a, b):
        return range(math.floor(a / TILE_DEG), math.floor(b / TILE_DEG) + 1)
    lons = list(steps(west, east)) if west <= east else list(steps(west, 180 - TILE_DEG)) + list(steps(-180, east))
    return [(i * TILE_DEG, j * TILE_DEG) for i in steps(south, north) for j in lons]


def tile_name(lat: float, lon: float) -> str:
    return f"{'N' if lat >= 0 else 'S'}{abs(lat):05.2f}_{'E' if lon >= 0 else 'W'}{abs(lon):06.2f}"


def _geometry(element: Dict) -> Tuple[Optional[object], Optional[List[str]]]:
    """The geometry of an element of Overpass "out geom" and, for a relation, the roles of its member
    ways in the order of the MultiLineString's parts ("outer", "inner", "" or another role); (None,
    None) without a geometry."""
    if element["type"] == "node":
        return Point(element["lon"], element["lat"]), None
    if element["type"] == "way" and len(element.get("geometry", [])) > 1:
        return LineString([(p["lon"], p["lat"]) for p in element["geometry"]]), None
    if element["type"] == "relation":
        members = [m for m in element.get("members", []) if len(m.get("geometry") or []) > 1]
        if members:
            return (MultiLineString([[(p["lon"], p["lat"]) for p in m["geometry"]] for m in members]),
                    [m.get("role") or "" for m in members])
    return None, None


def feature(geometry, element_id: str, tags: Dict, roles: Optional[List[str]] = None) -> Dict:
    """A theme tile's GeoJSON feature; a relation's member roles in properties["roles"] (tiles
    written before the roles were kept have none: polygons() takes every part as outer)."""
    properties = {"id": element_id, "tags": tags}
    if roles is not None:
        properties["roles"] = roles
    return {"type": "Feature", "geometry": geometry.__geo_interface__, "properties": properties}


def _polygonal(geometry):
    """The polygonal part of a geometry made valid (shapely.make_valid), or None when none is left."""
    if not geometry.is_valid:
        geometry = shapely.make_valid(geometry)
    if isinstance(geometry, (Polygon, MultiPolygon)):
        return None if geometry.is_empty else geometry
    parts = [g for g in getattr(geometry, "geoms", ()) if isinstance(g, (Polygon, MultiPolygon)) and not g.is_empty]
    return unary_union(parts) if parts else None


def _rings(lines) -> List[Polygon]:
    """The closed rings the lines make (joined end to end), each filled: polygonize's faces without
    their holes, so a ring inside another stays a ring of its own."""
    if not lines:
        return []
    return [Polygon(face.exterior) for face in polygonize(unary_union(lines))]


def polygons(features: List[Dict]) -> List[Tuple[object, Dict]]:
    """The areas of a theme's features (theme()'s dicts) as (Polygon or MultiPolygon, tags), in WGS84.

    A closed way (first point == last point, at least 4 points) is a polygon; a relation is its outer
    rings less its inner rings (rings joined from the member ways; an outer ring inside an inner one,
    an island in a hole, stays), parts without a role counting as outer. Invalid geometry is made
    valid; open ways, points and relations without a closed outer ring are left out."""
    found = []
    for item in features:
        geometry = item["geometry"]
        if not hasattr(geometry, "geom_type"):
            geometry = shape(geometry)
        area = None
        if isinstance(geometry, LineString):
            coords = list(geometry.coords)
            if len(coords) >= 4 and coords[0] == coords[-1]:
                area = _polygonal(Polygon(coords))
        elif isinstance(geometry, MultiLineString):
            parts = list(geometry.geoms)
            roles = item.get("roles") or [""] * len(parts)
            outer = _rings([p for p, r in zip(parts, roles) if r != "inner"])
            inner = _rings([p for p, r in zip(parts, roles) if r == "inner"])
            if outer:
                area = unary_union(outer)
                if inner:
                    holes = unary_union(inner)
                    area = area.difference(holes)
                    for ring in outer:  # an island in a hole comes back, less the holes inside it
                        if ring.within(holes):
                            area = area.union(ring.difference(unary_union([h for h in inner if h.within(ring)])))
                area = _polygonal(area)
        if area is not None:
            found.append((area, item.get("tags", {})))
    return found


def theme_path(cache_dir: str, theme: str, lat: float, lon: float) -> str:
    return os.path.join(cache_dir, "osm", "themes", theme, f"{tile_name(lat, lon)}.geojson")


def theme_files(cache_dir: str, theme: str, west: float, south: float, east: float, north: float) -> List[str]:
    """The theme tiles theme() reads over a WGS84 box, relative to the cache with / and sorted (a run's record of
    the OSM data its coastline or its area was built from; their checksums: cache.stored_checksums)."""
    return sorted(cache.relative(cache_dir, theme_path(cache_dir, theme, lat, lon))
                  for lat, lon in tiles(west, south, east, north))


def write_tile(path: str, features: List[Dict]):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with cache.replacing(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f)


class OverpassDayMax(messages.Coded, requests.RequestException):
    """The daily cap of Overpass queries is reached (OVERPASS_DAY_MAX): the query was not sent. A
    requests error, so the callers that go on without Overpass (the coastline falls back to the
    Copernicus water mask) do so; a coded error for the page (messages.Coded)."""

    def __init__(self, cli: str, code: Optional[str] = None, **params):
        super().__init__(cli)
        self.code, self.params = code, params


def overpass_url() -> str:
    return os.environ.get("FINDALINE_OVERPASS_URL", "").strip() or OVERPASS_URL


def overpass_day_max() -> int:
    value = os.environ.get("FINDALINE_OVERPASS_DAY_MAX", "").strip()
    return int(value) if value else OVERPASS_DAY_MAX


def _overpass_db(cache_dir: str) -> sqlite3.Connection:
    """cache/osm/overpass-day.sqlite: the queries of each UTC day and the pause after a refusal
    (written under _overpass_turn's lock only; a new file of the limits, like nominatim-rate.sqlite)."""
    path = os.path.join(cache_dir, "osm", "overpass-day.sqlite")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS days (day TEXT PRIMARY KEY, queries INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS pause (id INTEGER PRIMARY KEY CHECK (id = 1), until REAL NOT NULL)")
    return db


def overpass_queries_today(cache_dir: str) -> int:
    """The Overpass queries sent today (UTC) from this data folder."""
    db = _overpass_db(cache_dir)
    try:
        row = db.execute("SELECT queries FROM days WHERE day = ?",
                         (datetime.now(timezone.utc).date().isoformat(),)).fetchone()
    finally:
        db.close()
    return row[0] if row else 0


def _count_query(cache_dir: str):
    """Count one Overpass query of today, or raise OverpassDayMax when today's are used up; waits
    first for the end of a pause the server asked for."""
    limit = overpass_day_max()
    day = datetime.now(timezone.utc).date().isoformat()
    db = _overpass_db(cache_dir)
    try:
        row = db.execute("SELECT until FROM pause WHERE id = 1").fetchone()
        if row and row[0] > time.time():
            _sleep(min(row[0] - time.time(), OVERPASS_PAUSE_MAX_S))
        with db:
            db.execute("DELETE FROM days WHERE day < ?", (day,))
            row = db.execute("SELECT queries FROM days WHERE day = ?", (day,)).fetchone()
            if (row[0] if row else 0) >= limit:
                raise OverpassDayMax(f"{DAY_MAX_TEXT.format(limit=limit)} "
                                     "(FINDALINE_OVERPASS_DAY_MAX): try again tomorrow, or download the "
                                     "OpenStreetMap extract of the country (findaline.py osm download)",
                                     "overpass_day_max", max=limit)
            db.execute("INSERT INTO days (day, queries) VALUES (?, 1) "
                       "ON CONFLICT(day) DO UPDATE SET queries = queries + 1", (day,))
    finally:
        db.close()


def _pause(cache_dir: str, response):
    """Leave the server alone after it refused a query: at least OVERPASS_PAUSE_S, all processes."""
    try:
        seconds = float(response.headers.get("Retry-After", 0))
    except ValueError:
        seconds = 0
    seconds = min(max(seconds, OVERPASS_PAUSE_S), OVERPASS_PAUSE_MAX_S)
    db = _overpass_db(cache_dir)
    try:
        with db:
            db.execute("INSERT OR REPLACE INTO pause (id, until) VALUES (1, ?)", (time.time() + seconds,))
    finally:
        db.close()


@contextlib.contextmanager
def _overpass_turn(cache_dir: str):
    """One Overpass query at a time across all processes of this data folder."""
    from filelock import FileLock, Timeout
    path = os.path.join(cache_dir, "osm", "overpass.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lock = FileLock(path)
    try:
        lock.acquire(timeout=OVERPASS_WAIT_S)
    except Timeout:
        raise requests.Timeout(f"Overpass is busy with the queries of another search (waited {OVERPASS_WAIT_S // 60} "
                               "min); try again later, or download the OpenStreetMap extract of the country "
                               "(findaline.py osm download)") from None
    try:
        yield
    finally:
        lock.release()


def fetch_tile(theme: str, lat: float, lon: float, cache_dir: str):
    """Build one theme tile: from the extracts when they cover it, else from Overpass."""
    import osmextract
    if osmextract.build_tile(cache_dir, theme, lat, lon):
        return
    path = theme_path(cache_dir, theme, lat, lon)
    bbox = f"{lat},{lon},{lat + TILE_DEG},{lon + TILE_DEG}"
    query = f"[out:json][timeout:90];({THEMES[theme].format(bbox=bbox)});out geom;"
    with _overpass_turn(cache_dir):
        for attempt in range(2):  # once more after a refusal and its pause
            _count_query(cache_dir)
            response = servicecounts.get(overpass_url(), params={"data": query}, headers=cache.http_headers(),
                                         timeout=120)
            if response.status_code not in OVERPASS_REFUSED:
                break
            _pause(cache_dir, response)
        response.raise_for_status()
    features = []
    for element in response.json().get("elements", []):
        geometry, roles = _geometry(element)
        if geometry is not None:
            features.append(feature(geometry, f"{element['type']}/{element['id']}", element.get("tags", {}), roles))
    write_tile(path, features)
    cache.record(cache_dir, path, url=response.url.split("?")[0])


# Geofabrik's regions for what its index does not name: it gives ISO 3166-1 codes to countries
# ("iso3166-1:alpha2", "iso3166-2" for a few territories) but none to the regions of a country.
# By the codes of Source.regions and Source.countries (Åland lies within Geofabrik's Finland, Berlin within its
# "Brandenburg (mit Berlin)") ...
GEOFABRIK_OF_CODE = {"gb-eng": "england", "gb-wls": "wales", "de-he": "hessen", "de-mv": "mecklenburg-vorpommern",
                     "de-st": "sachsen-anhalt", "de-ni": "niedersachsen", "it-bz": "nord-est", "ax": "finland",
                     "de-sn": "sachsen", "de-bw": "baden-wuerttemberg",
                     "de-by": "bayern", "de-rp": "rheinland-pfalz",
                     "gb-sct": "scotland", "de-nw": "nordrhein-westfalen", "it-tn": "nord-est",
                     "au-tas": "tasmania", "au-qld": "queensland",
                     "de-bb": "brandenburg", "de-be": "brandenburg", "de-sh": "schleswig-holstein", "de-sl": "saarland",
                     # Geofabrik's Norway holds Svalbard and Jan Mayen (its outline reaches 81° N and 11.4° W)
                     "no-21": "norway", "no-22": "norway",
                     # Geofabrik's Italy holds San Marino and the Vatican; its "isole" Sicily and Sardinia
                     "sm": "italy", "va": "italy", "it-88": "isole",
                     # Valle d'Aosta lies in Geofabrik's "nord-ovest"; Madeira in its "portugal" (its outline
                     # reaches 29.7 N, 15-17 W: Madeira and the Selvagens; checked 2026-11-15)
                     "it-23": "nord-ovest", "pt-30": "portugal",
                     # Tuscany lies in Geofabrik's "centro" (with Umbria, Marche and Lazio)
                     "it-52": "centro",
                     # Northern Ireland lies in Geofabrik's "united-kingdom" (about 2 GB) and in the much smaller
                     # "ireland-and-northern-ireland" (checked in Geofabrik's index, 2026-11-15)
                     "gb-nir": "ireland-and-northern-ireland",
                     # Hamburg: Geofabrik's "hamburg" (europe/germany/hamburg, checked 2026-11-15)
                     "de-hh": "hamburg",
                     # Bremen and Bremerhaven: Geofabrik's "bremen" (europe/germany/bremen, checked 2026-11-15)
                     "de-hb": "bremen",
                     # Tokyo (with the Izu islands) lies in Geofabrik's "kanto" (500 MB), Shizuoka in its "chubu"
                     # (495 MB); Japan whole is 2.4 GB; the index names no ISO 3166-2 code for them (checked
                     # 2026-11-15); Yamanashi in "chubu" too (its chubu.poly holds Mizugaki, Kofu, Fuji's north
                     # side and Nanbu, checked 2026-11-26); Kanagawa in "kanto" (its kanto.poly holds Yugawara
                     # Makuiwa, Yokohama, Tanzawa and Hakone, checked 2026-11-27); Miyagi in "tohoku" (its
                     # tohoku.poly holds Banji-iwa, Sendai and Shiroishi, checked 2026-11-27); Mie in "kansai" (its kansai.poly
                     # holds Gozaisho, Tsu, Iga and Owase, chubu.poly none of them, checked 2026-11-27); Yamagata in
                     # "tohoku" (its tohoku.poly holds Tsuruoka, Sakata and Gassan), Nagano in "chubu" (Ina, Iida,
                     # Komagatake; checked 2026-11-28); Hiroshima and Okayama in "chugoku" (its chugoku.poly holds
                     # Hiroshima, Kure, Okayama and Tsuyama), Ishikawa in "chubu" (Wajima, Sosogi, Anamizu; checked
                     # 2026-11-28); Niigata in "chubu" (its chubu.poly holds Nagaoka, Kashiwazaki, Ojiya, Tochio and
                     # Teradomari's port, tohoku.poly none of them; checked 2026-11-28), Toyama in "chubu" (Takaoka,
                     # Himi, Oyabe, Toyama; checked 2026-11-28); Tokushima in "shikoku" (its shikoku.poly holds Iya,
                     # Kamiyama, Kito, Kaiyo, Mugi, Minami, Anan and Tokushima city, kansai.poly none of them; checked
                     # 2026-11-28)
                     "jp-13": "kanto", "jp-22": "chubu", "jp-19": "chubu", "jp-14": "kanto", "jp-04": "tohoku",
                     "jp-24": "kansai", "jp-06": "tohoku", "jp-20": "chubu", "jp-34": "chugoku", "jp-33": "chugoku",
                     "jp-17": "chubu", "jp-15": "chubu", "jp-16": "chubu", "jp-36": "shikoku",
                     # Hong Kong (the region cn-hk of Nominatim's "cn"): Geofabrik's "hong-kong" (asia/china/hong-kong,
                     # 38 MB; China whole is 1.6 GB; checked 2026-11-16)
                     "cn-hk": "hong-kong",
                     # Wallonia: Geofabrik's "belgium" (700 MB), which has no regions (checked 2026-11-23)
                     "be-wal": "belgium"}
# ... and by source, for a source covering a part of its country that Geofabrik keeps apart
GEOFABRIK_OF_SOURCE = {"spain_canarias": ("canary-islands",),
                       # France's overseas territories (checked in Geofabrik's index, 2026-11-15): its "france"
                       # holds none of them. Guadeloupe, Martinique and French Guiana have their own extracts;
                       # Saint-Barthelemy and Saint-Martin lie only in "central-america" (too large to keep for
                       # two small islands: their theme tiles come from Overpass); Saint-Pierre-et-Miquelon lies
                       # in Geofabrik's "canada", which the catalogue takes for Canada anyway
                       "france_guadeloupe": ("guadeloupe",), "france_martinique": ("martinique",),
                       "france_guiana": ("guyane",), "france_spm": ("canada",),
                       # The city of Rio de Janeiro: Geofabrik's "sudeste" of Brazil, not the whole country (checked
                       # in Geofabrik's index, 2026-11-15)
                       "rio_de_janeiro": ("sudeste",),
                       # La Réunion: Geofabrik's "reunion" (europe/france/reunion, without an ISO code in its index;
                       # checked 2026-11-15)
                       "france_reunion": ("reunion",),
                       # Mayotte: Geofabrik's "mayotte" (europe/france/mayotte, checked 2026-11-15)
                       "france_mayotte": ("mayotte",)}


def catalogue_extracts(cache_dir: str) -> Tuple[List[str], List[str]]:
    """The Geofabrik extracts covering the countries and regions of the catalogue's sources
    (sources.SOURCES: a source's regions, else its countries), from Geofabrik's index
    (osmextract._index): (region ids in the order of SOURCES, codes without a region). The VPS
    downloads them (deploy/vps.sh, osm_data), so the public site rarely needs Overpass."""
    import osmextract
    import sources
    regions = osmextract._index(cache_dir)
    by_code: Dict[str, str] = {}
    for rid, feature in regions.items():
        properties = feature["properties"]
        for code in properties.get("iso3166-1:alpha2", []) + properties.get("iso3166-2", []):
            by_code.setdefault(code.lower(), rid)
    found, missing = [], []
    for source in sources.SOURCES.values():
        wanted = GEOFABRIK_OF_SOURCE.get(source.id)
        if wanted is None:
            codes = source.regions or source.countries
            wanted = [GEOFABRIK_OF_CODE.get(code) or by_code.get(code) or code for code in codes]
        for rid in wanted:
            if rid not in regions:
                missing.append(rid)
            elif rid not in found:
                found.append(rid)
    return found, sorted(set(missing))


def from_extract(row: Optional[Dict]) -> bool:
    """Whether an index row is a theme tile built from extracts (updated with them)."""
    return bool(row and (row.get("url") or "").startswith("geofabrik:"))


def theme(name: str, west: float, south: float, east: float, north: float, cache_dir: str,
          update: Optional[str] = None) -> List[Dict]:
    """Features of a theme over a WGS84 box (each once, with "geometry" as a shapely shape).

    Missing tiles (and with update, stale ones from Overpass) are built; requests
    errors are passed on.
    """
    found: Dict[str, Dict] = {}
    for lat, lon in tiles(west, south, east, north):
        path = theme_path(cache_dir, name, lat, lon)
        row = cache.info(cache_dir, path)
        if cache.due(cache_dir, path, update=None if from_extract(row) else update,
                     ttl=cache.TTL_DAYS["osm-theme"]):
            fetch_tile(name, lat, lon, cache_dir)
        with open(path, encoding="utf-8") as f:
            for feature in json.load(f)["features"]:
                found.setdefault(feature["properties"]["id"],
                                 {**feature["properties"], "geometry": shape(feature["geometry"])})
    return list(found.values())


SEARCH_URL = "https://nominatim.openstreetmap.org/search"
LOOKUP_URL = "https://nominatim.openstreetmap.org/lookup"  # objects by their type and id (lookup)
FAILED_DAYS = 30  # a search without a match (or a reverse lookup without an answer) is asked again after it
# Answers larger than this (an outline of a country) are stored with their outline simplified
MAX_ANSWER_BYTES = 5_000_000
WHOLE_KEY = "whole:"  # the rows of search(whole=True), never simplified
WHOLE_TIMEOUT = 120   # seconds of such a request (the largest countries' outlines are tens of MB)
# Nominatim's usage policy allows one request per second; the limiter admits one per 1.1 s,
# a margin for the way from the permit to the server
NOMINATIM_INTERVAL_MS = 1100
NOMINATIM_WAIT_S = 300  # how long a request waits for its turn
_limiters: Dict[str, object] = {}  # pyrate_limiter.Limiter per data folder, made once per process
_limiters_lock = threading.Lock()  # threads of a process make one Limiter per data folder
# Called before every request to Nominatim (not for cached answers); the web worker sets it per job
# or quick task to count the requests of its user (jobs.nominatim_quota), None elsewhere
BEFORE_REQUEST: Optional[Callable[[], None]] = None
# The schema of nominatim.sqlite, one step per version (cache.migrate; never change a released step).
# Version 1 is the schema the database had before it had versions, so an old one keeps its rows.
MIGRATIONS = [
    """CREATE TABLE IF NOT EXISTS search (query TEXT PRIMARY KEY, answer TEXT, fetched_at TEXT);
    CREATE TABLE IF NOT EXISTS reverse (query TEXT PRIMARY KEY, answer TEXT, fetched_at TEXT);""",
    # 2: the places of a name (places(): the web app's place box), apart from the areas of `search`
    "CREATE TABLE IF NOT EXISTS places (query TEXT PRIMARY KEY, answer TEXT, fetched_at TEXT);",
]
PLACES_MAX = 5  # matches of a name the place box lists


def _nominatim_db(cache_dir: str) -> sqlite3.Connection:
    path = os.path.join(cache_dir, "osm", "nominatim.sqlite")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    cache.migrate(db, MIGRATIONS)
    return db


def _failed(answer: Dict) -> bool:
    """Whether a stored answer found nothing: no match for a name, an error for a point."""
    return not answer or "error" in answer


def _cached(cache_dir: str, table: str, key: str, max_days: Optional[int] = None) -> Optional[Dict]:
    """The stored answer to a query; None if there is none, it is a failure older than FAILED_DAYS, or (max_days) any
    answer older than that.

    A row without a time (none is known, but the column allows it) counts as a lasting answer. The time is read only
    for a failure (as before max_days) and with max_days, so a lasting answer is served whatever its time says; with
    max_days a time without an offset counts as UTC and one that is no time as too old (asked again).
    """
    db = _nominatim_db(cache_dir)
    try:
        row = db.execute(f"SELECT answer, fetched_at FROM {table} WHERE query = ?", (key,)).fetchone()
    finally:
        db.close()
    if not row:
        return None
    answer = json.loads(row[0])
    if _failed(answer) and row[1]:
        if datetime.now(timezone.utc) - datetime.fromisoformat(row[1]) > timedelta(days=FAILED_DAYS):
            return None
    elif max_days is not None and row[1] and _older(row[1], max_days):
        return None
    return answer


def _older(fetched_at: str, days: int) -> bool:
    """Whether a row's fetched_at lies more than `days` ago: a time without an offset as UTC, a text that is no time
    as older (its age is not known)."""
    try:
        when = datetime.fromisoformat(fetched_at)
    except ValueError:
        return True
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - when > timedelta(days=days)


def _fit(answer: Dict) -> Optional[str]:
    """The answer as JSON of at most MAX_ANSWER_BYTES: its outline simplified (from about a metre,
    doubling the tolerance) until it fits; None if it cannot (then it is not stored)."""
    text = json.dumps(answer)
    tolerance = 1e-5  # degrees
    while len(text.encode("utf-8")) > MAX_ANSWER_BYTES:
        if not isinstance(answer.get("geojson"), dict) or tolerance > 0.1:
            return None
        outline = shape(answer["geojson"]).simplify(tolerance, preserve_topology=True)
        text = json.dumps({**answer, "geojson": outline.__geo_interface__})
        tolerance *= 2
    return text


def _store(cache_dir: str, table: str, key: str, answer: Dict, whole: bool = False) -> Dict:
    """Store an answer; returns it as stored (a simplified outline, see _fit, unless whole), so
    that the first search and the later ones from the cache see the same."""
    text = json.dumps(answer) if whole else _fit(answer)
    if text is None:
        return answer
    db = _nominatim_db(cache_dir)
    try:
        with db:
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?, ?, ?)", (key, text, cache.now_iso()))
    finally:
        db.close()
    return json.loads(text)


def _nominatim_turn(cache_dir: str):
    """Wait until this process may send a request to Nominatim (all processes of the data folder
    share one limit: a pyrate-limiter SQLite bucket, its writes serialised by a file lock)."""
    path = os.path.join(cache_dir, "osm", "nominatim-rate.sqlite")
    with _limiters_lock:
        limiter = _limiters.get(path)
        if limiter is None:
            from pyrate_limiter import Limiter, Rate, SQLiteBucket
            os.makedirs(os.path.dirname(path), exist_ok=True)
            bucket = SQLiteBucket.init_from_file([Rate(1, NOMINATIM_INTERVAL_MS)], table="nominatim",
                                                 db_path=path, use_file_lock=True)
            limiter = _limiters[path] = Limiter(bucket)
    # Asked with no wait (timeout 0), polled: pyrate-limiter's own wait (4.5.1) stamps the permit
    # with the time it planned to wake at, not the time it woke, so after an oversleep (Windows'
    # timer, ~15 ms) the next permit came early; a permit asked now is stamped with the bucket's
    # clock now. (blocking=False fails with a file lock: the limiter passes False to
    # FileLock.acquire as its timeout.) A timeout of 0 also gives up while another process holds
    # the bucket's file lock: the next poll asks again. As sources.net.rate_turn.
    interval = NOMINATIM_INTERVAL_MS / 1000
    deadline = time.monotonic() + NOMINATIM_WAIT_S
    while not limiter.try_acquire("nominatim", timeout=0):
        if time.monotonic() > deadline:
            raise requests.Timeout(f"Nominatim is busy with the requests of other searches (waited "
                                   f"{NOMINATIM_WAIT_S // 60} min); try again later")
        time.sleep(interval * (0.1 + 0.2 * random.random()))  # waiters spread; late, never early


def _ask(url: str, params: Dict, timeout: int, cache_dir: str):
    """One request to Nominatim, in its turn (_nominatim_turn); its JSON. BEFORE_REQUEST, when set,
    is called first (it raises to refuse the request: a user's quota)."""
    if BEFORE_REQUEST is not None:
        BEFORE_REQUEST()
    _nominatim_turn(cache_dir)
    response = servicecounts.get(url, headers=cache.http_headers(), timeout=timeout, params=params)
    response.raise_for_status()
    return response.json()


def search_key(name: str, whole: bool = False) -> str:
    """The stored key (the query of nominatim.sqlite's table "search") of search(name, whole)."""
    return f"{WHOLE_KEY}{name}" if whole else name


# An area spec of OpenStreetMap: "osm:<name>", a name searched as typed (search: its first match with an area), or one
# object by its type and id, "osm:<type>/<id>" or "osm:<type>/<id>:<label>" (a pick of the web app's two pickers: the
# list's osm_type and osm_id), resolved by the id alone (lookup); the label is the name the pick showed, for people
# (the form's field, a job's title before the lookup), never resolved. The page's twin: viewer/src/app/request.ts
# areaSpec, both read tests/osm_area_specs.json. The id has no leading zero and at most 15 digits, so one object has one
# spelling and the page's number holds it exactly (a longer one is a name).
OSM_TYPES = {"node": "N", "way": "W", "relation": "R"}  # an object's type and its letter in Nominatim's osm_ids
_OBJECT = re.compile(r"(node|way|relation)/([1-9][0-9]{0,14})(?::(.*))?", re.DOTALL)


class AreaSpec(NamedTuple):
    """An "osm:" area spec read (area_spec): a name, or an object's type, id and label."""
    name: Optional[str]      # osm:<name>: the name, stripped; None for an object
    osm_type: Optional[str]  # an object's "node", "way" or "relation"
    osm_id: Optional[int]
    label: Optional[str]     # an object's label, stripped; None without one


def area_spec(text) -> Optional[AreaSpec]:
    """The "osm:" area spec of a text (an --area, a --within, a request's area or within), None for another text: the
    part after "osm:" stripped, an object when it is a whole "<type>/<id>" or "<type>/<id>:<label>", else a name. The
    one reader of the spec on the server (the page's: request.ts areaSpec)."""
    if not isinstance(text, str) or not text.startswith("osm:"):
        return None
    rest = text[4:].strip()
    found = _OBJECT.fullmatch(rest)
    if found is None:
        return AreaSpec(rest, None, None, None)
    return AreaSpec(None, found[1], int(found[2]), (found[3] or "").strip() or None)


def area_name(text: str, name: Optional[str] = None) -> str:
    """The name people read of an "osm:" spec: an object's `name` (its lookup's), else its label, else "<type>/<id>";
    a name's text after "osm:" as given (a run's name of before); any other text as it is."""
    spec = area_spec(text)
    if spec is None:
        return text
    if spec.osm_id is None:
        return text[4:]
    return name or spec.label or f"{spec.osm_type}/{spec.osm_id}"


def area_key(text):
    """An area spec as a search's key takes it (search._search_key): an object by its type and id alone,
    "osm:relation/7118334" whatever its label (the page's cut, a language, a renamed object), so one object has one
    key; any other text (a name, coast, a box, a file, None) as it is, so no key of a request without a pick changes."""
    spec = area_spec(text)
    if spec is None or spec.osm_id is None:
        return text
    return f"osm:{spec.osm_type}/{spec.osm_id}"


def area_text(text, name: Optional[str] = None):
    """An area spec as people read it: an object's "osm:<type>/<id>[:<label>]" as "osm:<name>" (area_name: `name`, the
    object's name from its lookup, else its label, else "<type>/<id>"); any other text (osm:<name>, coast, a box, a
    file) as it is."""
    spec = area_spec(text)
    if spec is None or spec.osm_id is None:
        return text
    return "osm:" + area_name(text, name)


def stored_answer(cache_dir: str, table: str, key: str) -> Dict:
    """A run's record of a stored Nominatim answer it used: {"table", "query", "sha256"}, the checksum of the stored
    answer's text as the row holds it (UTF-8), None when the row is gone (an answer too large to store) or there is
    no database (nothing made for the record)."""
    row = None
    if os.path.isfile(os.path.join(cache_dir, "osm", "nominatim.sqlite")):
        db = _nominatim_db(cache_dir)
        try:
            row = db.execute(f"SELECT answer FROM {table} WHERE query = ?", (key,)).fetchone()
        finally:
            db.close()
    sha256 = hashlib.sha256(row[0].encode("utf-8")).hexdigest() if row and row[0] is not None else None
    return {"table": table, "query": key, "sha256": sha256}


AREA_TYPES = ("Polygon", "MultiPolygon")  # an outline that makes a search area (a peak or a bus stop is a point)
# The rows of areas() in the table "places", apart from places()' own: a prefix that starts with a tab, which a key of
# places() never holds (_folded strips the name and makes every run of whitespace one space), so no name typed into the
# place box ("areas:gozo") reads or writes an areas row. (WHOLE_KEY, "whole:" in the table "search", has no such guard.)
AREAS_KEY = "\tareas:"
AREAS_LIMIT = 10       # matches areas() asks for: most of a name's matches are points, which it leaves out
# Days a name's list of areas is used before it is asked again: a pick sends the object's id, which OpenStreetMap can
# delete or replace, and a list kept for ever would offer it for ever (FAILED_DAYS' 30, a name of its own)
AREAS_DAYS = 30
# The outline's tolerance (degrees) of areas()' request: only its type is read, so a coarse one keeps the answer
# small (Gate 0 of map-start, 2026-11-26: a country 3-7 KB, Jura's 7 matches 20.6 KB; a small park stays a Polygon)
AREAS_TOLERANCE = 0.05


def has_area(match: Dict) -> bool:
    """Whether a Nominatim match has an outline that makes a search area: the test of search(), lookup() and
    areas()."""
    return (match.get("geojson") or {}).get("type") in AREA_TYPES


def search(name: str, cache_dir: str, whole: bool = False) -> Dict:
    """The best Nominatim match for a name, with its outline ("geojson"); {} if none. Cached.
    whole: an outline above MAX_ANSWER_BYTES as it is, on a row of its own (a country of the highline
    layer: two neighbours simplified apart would no longer share their border)."""
    key = search_key(name, whole)
    answer = _cached(cache_dir, "search", key)
    if answer is not None:
        return answer
    found = _ask(SEARCH_URL, {"q": name, "format": "jsonv2", "polygon_geojson": 1, "limit": 5},
                 WHOLE_TIMEOUT if whole else 30, cache_dir)
    answer = next((r for r in found if has_area(r)), {})  # the first match with an area
    return _store(cache_dir, "search", key, answer, whole)


# The rows of lookup() in the table "search": a prefix that starts with a tab, which no key of search() starts with (its
# names come stripped from area_spec, and control characters are refused in an --area and a --within; a whole
# search's key starts with WHOLE_KEY), so no name reads or writes a lookup's row
LOOKUP_KEY = "\tlookup:"


def lookup_key(osm_type: str, osm_id: int, whole: bool = False) -> str:
    """The stored key of lookup(osm_type, osm_id, whole): LOOKUP_KEY, WHOLE_KEY for a whole outline, and the object as
    Nominatim's osm_ids takes it ("\\tlookup:R7118334")."""
    return f"{LOOKUP_KEY}{WHOLE_KEY if whole else ''}{OSM_TYPES[osm_type]}{int(osm_id)}"


def lookup(osm_type: str, osm_id: int, cache_dir: str, whole: bool = False) -> Dict:
    """One OpenStreetMap object by its type ("node", "way", "relation") and id, with its outline ("geojson"), as
    search() answers a name: Nominatim's /lookup (osm_ids=R7118334, one request through _ask; its answer of
    2026-12-14 for the island of Malta: a list of one object, osm_type "relation", osm_id 7118334 a number). {} when
    the list holds no such object (Nominatim's docs do not state what an id that is not there answers, read
    2026-12-13) or no area for it (has_area: a node, a line): stored as a failure and asked again after FAILED_DAYS.
    The object is the one whose osm_type is the type asked and whose osm_id is the id asked, as a number or as the
    text of that number; never another one: no guess from a name. An answer that is no list raises
    (requests.RequestException) and stores nothing, as search() stores nothing when its answer cannot be read. Cached
    in the table "search" under lookup_key; an outline above MAX_ANSWER_BYTES stored simplified unless whole, as
    search()'s."""
    key = lookup_key(osm_type, osm_id, whole)
    answer = _cached(cache_dir, "search", key)
    if answer is not None:
        return answer
    found = _ask(LOOKUP_URL, {"osm_ids": f"{OSM_TYPES[osm_type]}{int(osm_id)}", "format": "jsonv2",
                              "polygon_geojson": 1}, WHOLE_TIMEOUT if whole else 30, cache_dir)
    if not isinstance(found, list):
        raise requests.RequestException(f"Nominatim's lookup of {osm_type} {int(osm_id)} answered no list of objects")
    asked = int(osm_id)

    def the_object(r) -> bool:
        given = r.get("osm_id")
        same_id = (given == asked and not isinstance(given, bool)) or given == str(asked)
        return r.get("osm_type") == osm_type and same_id and has_area(r)
    answer = next((r for r in found if isinstance(r, dict) and the_object(r)), {})
    return _store(cache_dir, "search", key, answer, whole)


def _folded(name: str) -> str:
    """A name as places() and areas() ask and store it: stripped, inner spaces made one, case folded."""
    return " ".join(name.split()).casefold()


def _box(match: Dict) -> Optional[List[float]]:
    """A Nominatim match's box as [S, W, N, E]; None without one (Nominatim's is [S, N, W, E] as strings)."""
    return [float(match["boundingbox"][i]) for i in (0, 2, 1, 3)] if match.get("boundingbox") else None


def places(name: str, cache_dir: str) -> List[Dict]:
    """The Nominatim matches of a name to move a map to (the web app's place box, no outlines): at
    most PLACES_MAX of {"name", "lat", "lon", "bbox": [S, W, N, E], "type"}; [] if none. Cached per
    name (stripped, case folded), apart from search()'s areas."""
    key = _folded(name)
    answer = _cached(cache_dir, "places", key)
    if answer is None:
        found = _ask(SEARCH_URL, {"q": key, "format": "jsonv2", "limit": PLACES_MAX}, 30, cache_dir)
        matches = [{"name": r.get("display_name", ""), "lat": float(r["lat"]), "lon": float(r["lon"]),
                    "bbox": _box(r), "type": r.get("type") or r.get("category") or ""}
                   for r in found if "lat" in r and "lon" in r]
        answer = _store(cache_dir, "places", key, {"places": matches[:PLACES_MAX]} if matches else {})
    return answer.get("places", [])


def areas(name: str, cache_dir: str) -> List[Dict]:
    """The Nominatim matches of a name that are areas (has_area, the test of search()), for the web app's two
    pickers ("Named OSM area", "Limit to"): at most PLACES_MAX of {"name": display_name, "lat", "lon", "bbox":
    [S, W, N, E], "type", "addresstype", "osm_type", "osm_id"}; [] if none. The outline is asked (coarse,
    AREAS_TOLERANCE) only for its type, never kept or sent. Cached in the table "places" under AREAS_KEY and the
    folded name (as places()); nothing found is stored and asked again after FAILED_DAYS, a list asked again after
    AREAS_DAYS (an object OpenStreetMap no longer has leaves the list; places()' own rows never expire: they only
    move a map). No language is sent: the
    names are the local ones, as search() and lookup() give them. A pick sends its match's type and id beside its name
    ("osm:relation/7118334:Malta", area_spec): the worker looks up that object (lookup), never the name again (two
    areas can share a full name: the country of Malta and its island)."""
    key = AREAS_KEY + _folded(name)
    answer = _cached(cache_dir, "places", key, AREAS_DAYS)
    if answer is None:
        found = _ask(SEARCH_URL, {"q": _folded(name), "format": "jsonv2", "polygon_geojson": 1,
                                  "polygon_threshold": AREAS_TOLERANCE, "limit": AREAS_LIMIT}, 30, cache_dir)
        matches = [{"name": r.get("display_name", ""), "lat": float(r["lat"]), "lon": float(r["lon"]),
                    "bbox": _box(r), "type": r.get("type") or r.get("category") or "",
                    "addresstype": r.get("addresstype") or "", "osm_type": r.get("osm_type") or "",
                    "osm_id": r.get("osm_id")}
                   for r in found if has_area(r) and "lat" in r and "lon" in r]
        answer = _store(cache_dir, "places", key, {"places": matches[:PLACES_MAX]} if matches else {})
    return answer.get("places", [])


def reverse(lat: float, lon: float, cache_dir: str, **params) -> Dict:
    """Nominatim reverse geocoding, cached per point (to 1e-5°) and parameters."""
    query = {"lat": round(lat, 5), "lon": round(lon, 5), "format": "jsonv2", **params}
    key = json.dumps(query, sort_keys=True)
    answer = _cached(cache_dir, "reverse", key)
    if answer is not None:
        return answer
    return _store(cache_dir, "reverse", key, _ask(NOMINATIM_URL, query, 15, cache_dir))
