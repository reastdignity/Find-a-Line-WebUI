"""
The local web application: `python findaline.py web` starts it on 127.0.0.1 and
opens the browser.

- The page (viewer/src/app) picks a point or draws an area, fills in the parameters
  (the form comes from params.SearchParams), shows the estimate and queues the search.
- Jobs wait in a queue (jobs.py; jobs.sqlite in the data folder). The worker (jobs.Scheduler,
  in this process unless --no-worker, else `findaline.py worker`) runs each job in its own
  process, in two phases: downloading its data (search.download_data) and computing
  (the search itself). One job computes at a time unless FINDALINE_LIMIT_COMPUTE_SLOTS
  says more (each then with its share of the memory); the next job may download its data
  meanwhile. Jobs can be cancelled.
- OpenStreetMap extracts (osmextract.py) are downloaded and updated as jobs too, so the
  coastline and cliffs of a region need no Overpass.
- Messages and progress of the jobs are stored as events and sent to the page as
  Server-Sent Events. Results are ordinary runs: the page opens runs/<id>/map.html.

Security (docs/roadmap.md, "Security"): the server listens on 127.0.0.1 only, but any
website the user visits could send requests to it, so it accepts only its own Host
names (TrustedHostMiddleware), and a request that changes something only from its own
Origin and with the session token of the page (a header a foreign website cannot set).
File paths never come from the web: the cli_only fields are refused, and a drawn area or
an area file (read in the browser) is a GeoJSON geometry checked without GDAL
(SearchParams.geometry, area.check_geometry), never written to a file. Every answer
carries the headers of SECURITY_HEADERS.

The public mode (`--public`, settings.PublicSettings) serves the site behind a reverse
proxy: only the host of FINDALINE_PUBLIC_URL, an Origin required for changes, X-Forwarded-*
trusted from FINDALINE_TRUSTED_PROXY only, no worker in this process. Users sign in with
GitHub, Google or Microsoft (accounts.py, settings.AccountSettings); the token a change needs is then
the CSRF token of the user's session, and sign-in requests are limited per IP address
(the `limits` library, in memory). A share link (/s/<token>/) opens one run's map and its 3D view for anyone
with the link; their computed requests (/api/profile, /api/patch, /api/reach) carry the token in the header
X-Findaline-Share (SHARE_HEADER, never in a URL) and use the link's rates (LinkVisitor, run_or_link). A demo
run's visitors (not signed in, or not approved) compute on it as a share link's visitors do, without the header.
"""

import asyncio
import collections
import contextlib
import html
import json
import math
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
import traceback
import webbrowser
from typing import Callable, ClassVar, Dict, List, Optional, Tuple

import pydantic
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

import accounts as ac
import cache
import messages
from audit import KEEP_DAYS as AUDIT_DAYS, Audit
import jobs as jb
import osm
import params as pm
from jobs import EVENTS_LIMIT, TICK, Jobs, QuotaExceeded, Scheduler, search_params, warm_up_wanted
from runs import HOME_SCREEN_HEAD
from settings import AccountSettings, Limits, PublicSettings, ViewSettings, web_key

PORT = 8765
METRICS_PORT = 8766  # the Prometheus metrics of `web --public` (metrics.py)
PING = 15           # seconds between the keep-alive comments of the event stream
SEND_TIMEOUT = 30   # seconds a client may take to accept a message of the event stream
QUICK_POLL = 0.1    # seconds between looks for the answer of an estimate or a profile
# How long the server waits for an answer of the quick lane: the lane's time limit for each task ahead
# and this one, plus QUICK_SLACK, at most QUICK_WAIT_MAX; without a time limit (locally) QUICK_WAIT_LOCAL
QUICK_SLACK = 30
QUICK_WAIT_MAX = 600
QUICK_WAIT_LOCAL = 3600
# The worker does not run: the public site's page names no commands, the local app's says how to start it
NO_WORKER = messages.UserError("the worker is not running (findaline.py worker, or findaline.py web without "
                               "--no-worker)", "no_worker_local")
NO_WORKER_PUBLIC = messages.UserError.web("no_worker")
NO_WORKER_LINK = messages.UserError.web("no_worker_link")  # a share link's visitor: no queue of searches to wait in
APP_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer", "dist")
THIRD_PARTY_LICENCES = "THIRD-PARTY-LICENSES.txt"  # the bundled libraries' licences in APP_DIST (viewer/build.mjs)
# The fonts of APP_DIST (viewer/src/ui/fonts.css): Python on Windows knows no type for them (text/plain otherwise)
mimetypes.add_type("font/woff2", ".woff2")
# A run's store (lines.arrow, profiles.arrow): linestore.MEDIA_TYPE (the web process never imports linestore)
mimetypes.add_type("application/vnd.apache.arrow.file", ".arrow")
# The site's manifest for a phone's home screen (APP_DIST/manifest.webmanifest, viewer/build.mjs): its registered type,
# whatever the system's own table says (Windows takes types from its registry)
mimetypes.add_type("application/manifest+json", ".webmanifest")
LOCAL_HOSTS = ["127.0.0.1", "localhost"]  # tests use them too (TestClient's base_url)
GRACEFUL_SECONDS = 5    # open event streams are closed this long after a stop
KEEP_ALIVE_SECONDS = 5  # an idle connection is closed after it
# Headers of every answer, in both modes. The viewer and the app need no inline scripts or
# styles. The Referer carries the origin only, to other sites and to our own (strict-origin): the
# tile servers' policies ask for one, and no path leaves the page, not even to us (a share page's
# own requests, its favicon or cached tiles, would carry /s/<token>/ into the logs).
CSP_DIRECTIVES = {"default-src": ("'self'",), "script-src": ("'self'",), "style-src": ("'self'",),
                  "img-src": ("'self'", "data:", "https:"), "connect-src": ("'self'",), "base-uri": ("'none'",),
                  "form-action": ("'self'",), "frame-ancestors": ("'none'",)}


def content_security_policy(extra: Optional[Dict[str, Tuple[str, ...]]] = None) -> str:
    """The Content-Security-Policy of CSP_DIRECTIVES with the sources of `extra` added to its
    directives (a page that needs more than the others: PAGE_CSP)."""
    extra = extra or {}
    return "; ".join(f"{name} {' '.join(values + tuple(v for v in extra.get(name, ()) if v not in values))}"
                     for name, values in CSP_DIRECTIVES.items())


# The browser's features no page uses (Permissions-Policy), unless a page allows them (PAGE_PERMISSIONS)
POLICY_FEATURES = ("accelerometer", "camera", "geolocation", "gyroscope", "magnetometer", "microphone", "payment",
                   "usb")


def permissions_policy(allowed: Tuple[str, ...] = ()) -> str:
    """The Permissions-Policy of POLICY_FEATURES: each one off but those of `allowed`, which this origin's
    pages may use (self)."""
    return ", ".join(f"{name}=({'self' if name in allowed else ''})" for name in POLICY_FEATURES)


SECURITY_HEADERS = {
    "Content-Security-Policy": content_security_policy(),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": permissions_policy(),
}
# The pages whose Permissions-Policy differs from SECURITY_HEADERS' (the guard chooses it by the path): the 3D
# view turns its walker's gaze with the phone's motion (DeviceOrientationEvent: viewer/src/view3d/views.ts); the
# readings stay in the page
PAGE_PERMISSIONS = {"/view3d": permissions_policy(("accelerometer", "gyroscope", "magnetometer"))}
# The 3D view's page has two addresses: /view3d (users, a demo run's visitors) and /s/<token>/view3d (a share
# link's visitors); the guard gives both the headers of "/view3d" in PAGE_PERMISSIONS and PAGE_CSP, and
# cache_control no-store
VIEW3D_PATH = "/view3d"
SHARE_VIEW3D = re.compile(r"/s/[^/]+/view3d")


def view3d_page(path: str) -> bool:
    """Whether a request's path is the 3D view's page: /view3d, or a share link's /s/<token>/view3d."""
    return path == VIEW3D_PATH or SHARE_VIEW3D.fullmatch(path) is not None


# The pages whose Content-Security-Policy differs from SECURITY_HEADERS' (the guard chooses it by the
# path): the ring-off default; create_app builds its own from settings.ViewSettings (page_csp)
PAGE_CSP = {"/view3d": content_security_policy()}
# The satellite imagery of ArcGIS Location Platform, as the 3D view's ring asks it (viewer/src/layers.ts esriTileUrl)
ESRI_TILES_ORIGIN = "https://ibasemaps-api.arcgis.com"


def ortho_origins() -> Tuple[str, ...]:
    """The origins of every orthophoto service of the catalogue (OrthoService.url and .base_url of
    sources.SOURCES), sorted: the 3D view's ring loads their imagery itself."""
    from urllib.parse import urlsplit

    import sources as src
    origins = set()
    for source in src.SOURCES.values():
        for url in (source.ortho.url, source.ortho.base_url) if source.ortho is not None else ():
            if url:
                parts = urlsplit(url)
                origins.add(f"{parts.scheme}://{parts.netloc.lower()}")
    return tuple(sorted(origins))


def page_csp(view: ViewSettings) -> Dict[str, str]:
    """PAGE_CSP for the 3D view's settings: with its ring off as every page's; with it on, connect-src adds
    the ring's tile server, Esri's imagery and the catalogue's orthophoto services (the ring's textures)."""
    if not view.ring:
        return dict(PAGE_CSP)
    return {"/view3d": content_security_policy(
        {"connect-src": (view.ring_origin, ESRI_TILES_ORIGIN) + ortho_origins()})}


def schema(limits: Optional[Limits] = None, hidden_sources=()) -> List[Dict]:
    """The fields of SearchParams the page may set (cli_only and web_only fields are left out),
    with their label, unit, hint (help) and the labels of their choices from the message catalogue,
    with the bounds of `limits` (min/max, and min_factor: --group-distance's smallest multiple of
    the grid size; fields and choices they do not allow are left out) and
    without the sources of `hidden_sources` (admin_sources() for all but administrators)."""
    import typing

    import sources as src
    fields = []
    for name, info in pm.SearchParams.model_fields.items():
        extra = info.json_schema_extra or {}
        if extra.get("cli_only") or extra.get("web_only") or (limits and not limits.allows(name)):
            continue
        kind, choices = info.annotation, None
        if typing.get_origin(kind) is typing.Union:
            kind = next(a for a in typing.get_args(kind) if a is not type(None))
        if typing.get_origin(kind) is typing.Literal:
            choices, kind = list(typing.get_args(kind)), "choice"
        elif name == "source":
            choices, kind = [c for c in pm.SOURCE_CHOICES[:1] + pm.SOURCE_CHOICES[2:]  # no local files
                             if c not in hidden_sources], "choice"
        else:
            kind = {float: "number", int: "integer", bool: "boolean", str: "text"}.get(kind, "text")
        if choices and limits:
            choices = [c for c in choices if limits.allows(name, c)]
        default = None if info.default_factory else info.default
        low, high = limits.bounds(name, src.MIN_RESOLUTION) if limits else (None, None)
        # The page says the bounds in the hint (hint.bounds.*): from min/max, for --group-distance
        # from its factor of the grid size (min is that factor at the finest resolution)
        factor = limits.group_distance_min_res if limits and name == "group_distance" else None
        text = messages.text(f"field.{name}.help")
        label, unit = messages.text(f"field.{name}.label"), messages.text(f"field.{name}.unit")
        names = {c: src.SOURCES[c].name if name == "source" and c != "auto" else messages.text(f"choice.{name}.{c}")
                 for c in choices or []} or None
        fields.append({"name": name, "type": kind, "choices": choices, "default": default,
                       "help": text, "group": extra.get("group"), "min": low, "max": high, "min_factor": factor,
                       "optional": not info.is_required() and default is None,
                       "label": label, "unit": unit, "topic": pm.TOPIC_OF.get(name), "choice_labels": names})
    return fields


def presets(limits: Optional[Limits] = None) -> List[Dict]:
    """The goals (presets) of params.PRESETS for the form: each with its values for every field of
    PRESET_FIELDS (None: "custom", the values stay as they are) and whether it is available under
    `limits`. The goal is judged by what the Basic form sends (viewer/src/search/basic.ts
    basicRequestValues: every goal field with a value, defaults included, but a field the site does not allow,
    which the schema leaves out): a value outside a user's bounds, a choice the site does not allow (also the
    default's: "nmpt=mark"), or a field it does not allow set to another value than its default makes the goal
    unavailable (with the reason); clamping it would give another kind of lines under the same name."""
    import sources as src
    answer = []
    for preset in pm.PRESETS:
        values = pm.preset_values(preset)
        problems = []
        for name, value in (values or {}).items():
            if not limits or value is None:  # no value: not sent
                continue
            if not limits.allows(name):  # left out of the schema: sent only if the goal needs another value
                if value != pm.SearchParams.model_fields[name].default:
                    problems.append(messages.UserError.web("not_allowed", field=name))
            elif isinstance(value, str) and not limits.allows(name, value):
                problems.append(messages.UserError.web("not_allowed_value", field=name,
                                                       value=messages.text(f"choice.{name}.{value}")))
            elif isinstance(value, (int, float)):
                problems += limits.outside(name, value, src.MIN_RESOLUTION)
        answer.append({"id": preset, "label": messages.text(f"preset.{preset}"), "values": values,
                       "available": not problems,
                       "reason": " ".join(p.web_text() for p in problems) or None})
    return answer


def rig_within(values: Dict, limits: Optional[Limits] = None):
    """A saved rig's values (params.check_rig's) within a user's bounds of the search (None: none): a rig beyond
    them would be refused in every Basic search, so it is refused when it is saved, with the search's own codes and
    words (Limits.outside: "at_most", "at_least")."""
    import sources as src
    for name, value in values.items():
        problems = limits.outside(name, value, src.MIN_RESOLUTION) if limits else []
        if problems:
            raise problems[0]


def check_request(request: Dict, limits: Optional[Limits] = None, hidden_sources=()) -> Dict:
    """Refuse what the web must not set, values over `limits` (None: no limits) and the sources of
    `hidden_sources`; returns the request with known keys only."""
    return checked_request(request, limits, hidden_sources)[0]


def checked_request(request: Dict, limits: Optional[Limits] = None, hidden_sources=()) -> Tuple[Dict, pm.SearchParams]:
    """check_request, and the validated parameters: the bounds of `limits` are checked on the values
    pydantic read (a number spelled "5_e3" is 5000 there), a value it cannot read is refused."""
    import sources as src
    E = messages.UserError
    params = request.get("params")
    if not isinstance(params, dict):
        raise E("params missing", "invalid_request")
    if limits:
        limits.check_request(params)
    fields = {f["name"]: f for f in schema(limits, hidden_sources)}
    unknown = set(params) - set(fields)
    if unknown:
        raise E(f"not allowed: {', '.join(sorted(unknown))}", "unknown_fields", names=", ".join(sorted(unknown)))
    for name, value in params.items():  # e.g. no local files as the source
        choices = fields[name]["choices"]
        if choices and value is not None and value not in choices:
            raise E(f"{name}: one of {', '.join(map(str, choices))}", "not_a_choice", field=name)
    area = params.get("area")
    if area is not None and area not in ("coast", "cliffs") and not str(area).startswith("osm:"):
        raise E("area: coast, cliffs, osm:<name> or a drawn/uploaded geometry", "bad_area")
    geometry = request.get("geometry")
    if geometry is not None and (not isinstance(geometry, dict) or "type" not in geometry):
        raise E("geometry: GeoJSON expected", "geometry_not_geojson")
    if geometry is not None and area is not None:
        raise E("either area or geometry", "area_and_geometry")
    request = {"params": params, "geometry": geometry}
    p = search_params(request)  # ValueError (pydantic's) for a value it cannot read
    if limits:
        limits.check_params(p, min_resolution=src.MIN_RESOLUTION)
    return request, p


def error_detail(error: BaseException):
    """The detail of an error answer: {"message": the web text, "code", "params"} of a coded error
    (messages.UserError, also inside pydantic's ValidationError: never its dump), else its text."""
    coded = messages.user_error(error)
    if coded is not None:
        return coded.detail()
    return str(error)


def profile_problem(folder: str, points: List[float], admin: bool = False,
                    patch: bool = False) -> Optional[messages.UserError]:
    """Why a profile of a run may not be computed on the public site (None: it may): both points in
    the box of the run's area grown by its --max-length, and at most --max-length apart (1% and
    2 m of slack for the projection). A run from a source of admin_sources() (a demo run any user may
    open) only for administrators: its profile may download a tile with the server's key, or read a source held
    off the site (sources.HELD_SOURCES). `patch`:
    the same bounds for the terrain of the 3D view (/api/patch), with its codes (a line longer than
    the run's --max-length, or of a run without a box, is no line of the run: patch_line)."""
    import runs as rn
    try:
        meta = rn.read_meta(os.path.join(folder, "run.json"))  # waits out Windows' moment after a replacement
        max_length = float(meta["params"]["max_length"])
        box = rn._bbox(meta)
        source = meta.get("source", {}).get("id")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        box = None
    E = messages.UserError
    if box is None:
        return E("this run has no profiles", "patch_line" if patch else "no_profiles")
    if source in admin_sources() and not admin:
        return E(f"profiles of runs from {source} are computed for administrators only",
                 "patch_admin_only" if patch else "profile_admin_only", source=source)
    lat1, lon1, lat2, lon2 = points
    west, south, east, north = box
    dlat = max_length / 111320
    dlon = dlat / max(math.cos(math.radians((south + north) / 2)), 0.01)
    if not all(south - dlat <= lat <= north + dlat and west - dlon <= lon <= east + dlon
               for lat, lon in ((lat1, lon1), (lat2, lon2))):
        return E("the points must lie in the run's area (with a margin of its --max-length)",
                 "patch_outside" if patch else "profile_outside")
    mean = math.radians((lat1 + lat2) / 2)
    length = 6371008.8 * math.hypot(math.radians(lat2 - lat1), math.radians(lon2 - lon1) * math.cos(mean))
    if length > max_length * 1.01 + 2:
        return E(f"the points are {length:.0f} m apart, at most {max_length:g} m (the run's --max-length)",
                 "patch_line" if patch else "profile_too_long", m=round(length), max=max_length)
    return None


# A favourite line: its anchors as the run's store holds them (data.js's 7 decimals before) and the map joins them
# (viewer/src/keys.ts lineCoords: JavaScript's numbers, so 1e-7 may be spelled so)
_NUMBER = r"-?\d{1,3}(?:\.\d{1,15})?(?:e-\d{1,2})?"
LINE_KEY = re.compile(rf"{_NUMBER}(?:,{_NUMBER}){{3}}")


class FavouriteLine(pydantic.BaseModel):
    """The values of a favourite line as the map sends them (the fields of viewer/src/types.ts Line
    without its anchors, grid coordinates and profile; null: not known), kept for the list of all of
    a user's favourites (one's own data, shown to oneself only)."""
    model_config = pydantic.ConfigDict(extra="forbid")
    len: pydantic.FiniteFloat
    clr: pydantic.FiniteFloat
    clrN: Optional[pydantic.FiniteFloat]
    e1: pydantic.FiniteFloat
    e2: pydantic.FiniteFloat
    over: pydantic.StrictBool
    water: pydantic.FiniteFloat
    filled: pydantic.FiniteFloat
    hmax: Optional[pydantic.FiniteFloat]
    hmean: Optional[pydantic.FiniteFloat]
    highPct: Optional[pydantic.FiniteFloat]
    angle1: Optional[pydantic.FiniteFloat]
    angle2: Optional[pydantic.FiniteFloat]
    prom1: Optional[pydantic.FiniteFloat]
    prom2: Optional[pydantic.FiniteFloat]
    drop1: Optional[pydantic.FiniteFloat]
    drop2: Optional[pydantic.FiniteFloat]
    # the A-frame heights of a line of a run with an end zone or A-frames (helpers.END_VALUES); optional,
    # stored only when given (OPTIONAL: checked_favourite drops them when null)
    lift_needed: Optional[pydantic.FiniteFloat] = None
    lift_no_zone: Optional[pydantic.FiniteFloat] = None
    # the access mark at each anchor of a line of a run made with --access (runs.ACCESS: 0 hard access, 1 cannot
    # tell, 2 can walk); optional as the A-frame heights
    access1: Optional[pydantic.conint(strict=True, ge=0, le=2)] = None
    access2: Optional[pydantic.conint(strict=True, ge=0, le=2)] = None

    OPTIONAL: ClassVar[Tuple[str, ...]] = ("lift_needed", "lift_no_zone", "access1", "access2")


def checked_line(line) -> str:
    """A line of a run as its map knows it ("lat1,lon1,lat2,lon2"); ValueError for anything else."""
    if not isinstance(line, str) or len(line) > 100 or not LINE_KEY.fullmatch(line):
        raise ValueError("line: lat1,lon1,lat2,lon2")
    lat1, lon1, lat2, lon2 = (float(v) for v in line.split(","))
    if not (abs(lat1) <= 90 and abs(lat2) <= 90 and abs(lon1) <= 180 and abs(lon2) <= 180):
        raise ValueError("line: lat1,lon1,lat2,lon2")
    return line


def checked_folder(value, name: str = "folder") -> Optional[int]:
    """A folder of favourites given by its id, or None (the top level); ValueError for anything else."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 2 ** 62:
        raise ValueError(f"{name}: a folder's id or null")
    return value


def checked_folder_name(value) -> str:
    """A folder's name: 1 to jobs.FOLDER_NAME_MAX characters (stripped), no control characters."""
    import jobs as jb
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > jb.FOLDER_NAME_MAX \
            or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in value):
        raise ValueError(f"name: 1 to {jb.FOLDER_NAME_MAX} characters")
    return value.strip()


REPORT_AGENT_MAX = 300  # characters of a report's User-Agent
REPORT_UIS = ("c",)  # the interface a report may name (an old page's "b" or "d" is left out)
VIEWPORT = re.compile(r"\d{1,5}x\d{1,5}")


def checked_report(body) -> Tuple[str, str, Dict]:
    """(category, text, context) of a problem report; ValueError for anything else. The text: 1 to
    jobs.REPORT_TEXT_MAX characters, no control characters but line breaks and tabs; the context's
    values that are not as expected are left out (a report is not refused for them)."""
    import jobs as jb
    if not isinstance(body, dict) or body.get("category") not in jb.REPORT_CATEGORIES:
        raise ValueError("category: " + ", ".join(jb.REPORT_CATEGORIES))
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > jb.REPORT_TEXT_MAX \
            or any((ord(c) < 32 and c not in "\n\r\t") or 127 <= ord(c) < 160 for c in text):
        raise ValueError(f"text: 1 to {jb.REPORT_TEXT_MAX} characters")
    given = body.get("context") if isinstance(body.get("context"), dict) else {}
    context: Dict = {}
    page = given.get("page")
    if isinstance(page, str) and len(page) <= 300 and not any(ord(c) < 32 for c in page):
        context["page"] = page
    if given.get("ui") in REPORT_UIS:
        context["ui"] = given["ui"]
    run = given.get("run")
    if isinstance(run, str) and SAFE_PART.fullmatch(run) and len(run) <= 200:
        context["run"] = run
        try:
            context["line"] = checked_line(given.get("line"))
        except ValueError:
            pass
    if isinstance(given.get("viewport"), str) and VIEWPORT.fullmatch(given["viewport"]):
        context["viewport"] = given["viewport"]
    return body["category"], text.strip(), context


def checked_favourite(body) -> Tuple[str, Optional[Dict]]:
    """(line, its values; None: unmark it) of a request {"line": "lat1,lon1,lat2,lon2", "favourite":
    true|false, "data": FavouriteLine (when true)}; ValueError for anything else."""
    if not isinstance(body, dict) or not isinstance(body.get("favourite"), bool):
        raise ValueError("favourite: true or false")
    line = checked_line(body.get("line"))
    if not body["favourite"]:
        return line, None
    try:
        values = FavouriteLine.model_validate(body.get("data")).model_dump()
        for name in FavouriteLine.OPTIONAL:  # kept only when given: a favourite of before has the same values
            if values[name] is None:
                del values[name]
        return line, values
    except pydantic.ValidationError:
        raise ValueError("data: the values of the line") from None


MAX_TITLE = 120  # characters of a job's title (the queue lists them, each event of the job repeats none)


def title(p: pm.SearchParams) -> str:
    """The title of a job in the queue, from its validated parameters (at most MAX_TITLE characters). An OSM object
    picked by its type and id shows as "osm:<label>", the name its pick showed (osm.area_text: the worker has not
    looked it up yet), never as its id; one without a label (a request made by hand) as "osm:<type>/<id>"."""
    circle = p.geometry is None and p.area is None
    if p.geometry is not None:
        where = "drawn area"
    elif p.area:
        where = osm.area_text(p.area)
    elif p.lat is not None:
        where = f"{p.lat:.5f}, {p.lon:.5f}"
    else:
        where = f"N {p.northing:.0f}, E {p.easting:.0f}"
    text = (p.name or where) + (f" (r {p.radius:g} m)" if circle else "")
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1] + "…"


# The routes anyone may request in the public mode (signing in and out, the page, which shows a
# sign-in page with the demo runs to visitors, the 3D view's page, a demo run's visitor's too, its assets, the
# list of runs of the maps, which gives a visitor the demo runs only, the privacy and about pages, the coverage
# map); every other route depends on current_user, require_admin or run_access (tests/test_public.py checks it)
PUBLIC_ROUTES = {"/", "/view3d", "/login/{provider}", "/auth/{provider}", "/logout", "/app", "/runs/index.html",
                 "/runs/runs.js", "/s/runs.js", "/s/index.html", "/cache/{path:path}", "/privacy", "/about",
                 "/coverage"}
SESSION_SWEEP = 6 * 3600  # seconds between deletions of expired sessions (the web process, public site)
SHARE_BYTES = 32  # the random part of a share link
# Sources for administrators only on the public site: nasadem needs the server's OpenTopography key, which
# OpenTopography gives one user for their own use (malta2012 is CC BY 4.0 like malta: open to everyone); usa_opr
# (USGS's lidar source DEMs, every survey measured on first sight: the user's D6, "Not on the public site")
ADMIN_SOURCES = ("nasadem", "usa_opr")


def admin_sources() -> tuple:
    """The sources for administrators only on the public site: ADMIN_SOURCES and the sources held off the site until
    the user's word (sources.HELD_SOURCES: Japan's, the user's choice of 2026-11-28, which the worker's auto never
    chooses there)."""
    import sources as src
    return ADMIN_SOURCES + src.HELD_SOURCES
SSE_PER_USER = 3  # open event streams of one user (the public mode)
SESSION_CHECK = 30  # seconds between checks of the session inside an open event stream (the public mode)
# A refusal by a rate or a quota is one row of the audit log per user and kind in this many seconds;
# the others are counted, and the next row says how many there were ("repeated")
REFUSAL_WINDOW = 600
PLACE_CHARS_MAX = 200  # of a name the place box looks up
OSM_INDEX_JOB = {"osm": {"action": "index"}}  # the worker's job that fetches Geofabrik's index (web.osm_index)
RATE_NAMES = {"estimate": "estimates", "profile": "profiles", "patch": "3D views", "reach": "reach calculations",
              "place": "place lookups", "export": "downloads",
              # Limits.<kind>_rate
              "report": "problem reports", "time_zone": "time zones sent", "job": "searches started",
              "layer": "requests of the highline layer", "favourites": "requests for favourites",
              "edit": "changes",
              # a share link's (Limits.link_<kind>_rate; LinkVisitor)
              "link_profile": "profiles on this link", "link_patch": "3D views on this link",
              "link_reach": "reach calculations on this link"}
# A share link's visitor asks the computed routes with the link's token in this header, never in a URL
# (run_or_link); a present header decides, whoever is signed in
SHARE_HEADER = "x-findaline-share"
QUICK_CALLERS = ("user", "link")  # who waited for the quick lane (metrics.py: the label `caller`)


class LinkVisitor:
    """The caller of a computed route (/api/profile, /api/patch, /api/reach) with a valid share link's header, or
    a demo run's visitor (not signed in, pending, blocked) on that run without it (run_or_link): not a user (no id:
    no quotas of one, no one-waiting rule of the quick lane, whose tasks of a link have user_id NULL and wait behind
    users'), not an administrator (profile_problem refuses admin_sources()), limited: the link's rates
    (Limits.link_<kind>_rate) and texts, keyed on its run, so every visitor of a link and of the run as a demo
    shares them (one budget per run) and renewing the link does not reset them. Its fields are those of
    accounts.User the endpoints read."""
    id = None
    admin = False
    limited = True
    approved = False

    def __init__(self, run: str):
        self.run = run
        self.rate_key = f"link:{run}"

    def __repr__(self) -> str:
        return f"LinkVisitor({self.run!r})"


def rate_key_of(caller) -> str:
    """The key of a caller's rates and refusals: a user's id, a link's `link:<run id>` (never the token)."""
    return caller.rate_key if isinstance(caller, LinkVisitor) else str(caller.id)


# The Retry-After of a user's quick_waiting 429 (their other quick task waits; a page asks one at a time): short, so
# a page that waits as long as it says loses no time, and long enough to stay far from fail2ban's 100 refusals
QUICK_WAITING_RETRY = 5
TIME_ZONE_CHARS_MAX = 100  # of an IANA time zone's name (the longest are about 30)
EVERYONE_SECONDS = 300     # the sign-in page's total of everyone's searched area is counted again after it
QUICK_RESULTS = ("ok", "no_worker", "busy", "gone")  # how a wait for the quick lane ended (metrics.py)
HTTP_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")  # others count as "other"
EVENT_STREAM = "/api/events"  # its time is that of the open page: left out of the time per route


class RouteCounts:
    """The requests of the web process per route template, method and status class, and their time
    (until the answer's headers) per route, since the start (docs/monitoring.md F12; read by
    metrics.py from another thread). Templates only: no path, user or address."""

    def __init__(self):
        self.lock = threading.Lock()
        self.requests: Dict[Tuple[str, str, str], int] = {}
        self.seconds: Dict[str, List[float]] = {}  # route -> [count, sum]

    def add(self, route: str, method: str, status: int, seconds: float):
        method = method if method in HTTP_METHODS else "other"
        key = (route, method, f"{min(max(status // 100, 1), 5)}xx")
        with self.lock:
            self.requests[key] = self.requests.get(key, 0) + 1
            if route != EVENT_STREAM:
                found = self.seconds.setdefault(route, [0, 0.0])
                found[0] += 1
                found[1] += seconds

    def snapshot(self) -> Tuple[Dict[Tuple[str, str, str], int], Dict[str, Tuple[int, float]]]:
        with self.lock:
            return dict(self.requests), {route: (n, total) for route, (n, total) in self.seconds.items()}


def route_template(app, scope) -> str:
    """The template of the route a request matched (`/api/runs/{run}/favourites`; a mount's
    `/runs/{path}`), "unmatched" without one. FastAPI's routes leave themselves in the scope, a
    mount its app (the endpoint; it changed the scope's root path, so it cannot be matched again);
    a request answered before the routing (a refusal of the guard) is matched here as the router
    would."""
    from starlette.routing import Match, Mount
    route = scope.get("route")
    if route is None and "endpoint" in scope:
        route = next((r for r in app.router.routes if isinstance(r, Mount) and r.app is scope["endpoint"]), None)
    elif route is None:
        for candidate in app.router.routes:
            try:
                match, _ = candidate.matches(scope)
            except Exception:
                continue
            if match == Match.FULL:
                route = candidate
                break
    path = getattr(route, "path", None)
    if not path:
        return "unmatched"
    return f"{path}/{{path}}" if isinstance(route, Mount) else path
WELCOME_COOKIE = "__Host-findaline-welcome"  # set by a sign-in for 10 minutes: the page shows the beta notice
WELCOME_SECONDS = 600
# The files of a run the public site serves (what mapping.save_map, runs.save_results and the store,
# linestore.write, write, without run.json: its parameters and data files are the owner's); never
# progress.json, tiles or other files. Since store wave 4's item 5 no data.js, lines.js or kept text file (old runs
# are removed by `findaline.py runs remove-old`; an export lives in work/exports/)
RUN_FILES = ("map.html", "ATTRIBUTION.txt", "lines.arrow", "profiles.arrow")
VIEWER = "_viewer"  # mapping.VIEWER_FOLDER: the viewer bundle, the same for everyone
# A run's store carries its size before compression: nginx gzips it on the fly and drops Content-Length, and the
# page's progress bar counts the bytes it reads (viewer/src/download.ts SIZE_HEADER)
SIZE_HEADER = "X-Findaline-Bytes"
SIZED_FILES = ("lines.arrow", "profiles.arrow")
# A run id, a share token (token_urlsafe: may start with - or _), a file name: no leading dot (no ".."), no "/"
SAFE_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,199}")
# An export waiting for its download (jobs.quick_export): <token>.<extension>, the token of jobs.EXPORT_TOKEN_BYTES
# (token_urlsafe of 16 bytes: always 22 characters, so <run id>-<token> of one run is never that of another)
EXPORT_NAME = re.compile(f"[A-Za-z0-9_-]{{{math.ceil(jb.EXPORT_TOKEN_BYTES * 4 / 3)}}}\\.("
                         + "|".join(jb.EXPORT_EXTENSIONS.values()) + ")")
EXPORT_MEDIA = {"csv": "text/csv; charset=utf-8", "geojson": "application/geo+json"}  # by extension (nginx gzips both)
SENDING = ".sending"  # an export's name while it is sent (taken by one request: a second one finds nothing)
FILE_NAME_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')  # characters no file name of Windows takes
PLAIN_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*=;]')  # and in the ASCII `filename`, the header's separators


def content_disposition(name: str, fallback: str) -> str:
    """Content-Disposition of a download named `name` (a run's name and the extension): the name as
    UTF-8 (RFC 6266's filename*) and an ASCII form of it for older clients (letters without their
    accents, the rest left out; the file name `fallback` when no name is left before the extension),
    without the characters a file name cannot hold or a quoted string would end at."""
    import unicodedata
    from urllib.parse import quote
    name = FILE_NAME_UNSAFE.sub("_", name).strip()
    # NFKD makes fullwidth forms of refused characters (＂ ＼ ／ ：) plain ones: refused again after it, with the
    # header's own separators (= ;), which a client that reads only `filename` might take for parameters
    plain = PLAIN_UNSAFE.sub("_", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii"))
    plain = plain.strip()
    if plain.startswith("."):
        plain = fallback
    if name.startswith("."):
        name = fallback
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


class SentOnce(FileResponse):
    """A file sent once and then deleted (an export, jobs.quick_export): after the whole answer and also
    when the client breaks off (the sending is cancelled: the file is closed first, so Windows deletes it
    too). Always the whole file: a Range request gets it whole, not a part that would delete the rest."""

    async def __call__(self, scope, receive, send):
        scope = {**scope, "headers": [(k, v) for k, v in scope.get("headers", []) if k.lower() != b"range"]}
        try:
            await super().__call__(scope, receive, send)
        finally:
            with contextlib.suppress(OSError):  # left over: jobs.remove_old_exports deletes it later
                os.remove(self.path)


class RunFiles(StaticFiles):
    """The run folders of the public site, with access control (never a plain StaticFiles):
    <first>/<file> serves a file of RUN_FILES of the run `resolve(request, first)` gives (None:
    404, whether the run exists or not), _viewer/<asset> anyone, from the code's viewer/dist (not
    runs/_viewer, which the worker writes: it cannot change the viewer of everyone). Starlette's
    StaticFiles does the rest: the path within the folder (symbolic links out of it are refused),
    ETag, Range."""

    def __init__(self, directory: str, resolve: Callable):
        super().__init__(directory=directory)
        self.resolve = resolve  # (request, first part of the path) -> the run's id, or None
        self.viewer = StaticFiles(directory=APP_DIST)

    async def get_response(self, path: str, scope):
        from starlette.concurrency import run_in_threadpool
        from starlette.requests import Request
        root = scope.get("root_path", "")
        route = scope["path"][len(root):] if scope["path"].startswith(root) else scope["path"]
        parts = route.split("/")[1:]  # "/<first>/<file>": an empty part ("//") is no path of ours
        if not route.startswith("/") or len(parts) != 2 or not all(SAFE_PART.fullmatch(part) or part == VIEWER for part in parts):
            raise StarletteHTTPException(404)
        first, name = parts
        if first == VIEWER:
            return await self.viewer.get_response(name, scope)
        if name not in RUN_FILES:
            raise StarletteHTTPException(404)
        first = await run_in_threadpool(self.resolve, Request(scope), first)
        if first is None:
            raise StarletteHTTPException(404)
        response = await super().get_response(os.path.join(first, name), scope)
        stat = getattr(response, "stat_result", None)  # a FileResponse's (not a 304's)
        if name in SIZED_FILES and stat is not None:
            response.headers[SIZE_HEADER] = str(stat.st_size)
        return response


COUNTRY_CELLS_MAX = 20000  # cells of an explicit level over a view of the highline layer (auto: countcube's 4000)
COUNTRY_DECIMALS = 6       # of the cells' corners (about 0.1 m)
COUNTRY_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class Countries:
    """The highline layers of the data folder: the cubes under <data>/countries/<id>/cube/ (countcube.py,
    built by `findaline.py country build`), each read once per version of its cube.json (the folder and
    its mtime), so a new build is seen at the next request; its arrays memory-mapped (countcube.Cube).
    When a newer build replaces a cube, the old Cube is closed, and once no computation holds a map of
    it the old build's files are removed (countcube.remove_stale, also at a folder's first cube in this
    process); what another process still maps stays for the next build or move. Only countcube is
    imported (numpy, pyproj, shapely): never country, search or numba. Its methods block (files,
    numpy): call them in a thread."""

    def __init__(self, data_dir: str):
        self.root = os.path.join(data_dir, "countries")
        self._cubes: Dict[str, Tuple[int, object]] = {}
        self._retired: Dict[str, List[object]] = {}  # per cube folder: the closed Cubes of builds before
        self._due: set = set()                       # cube folders whose stale builds are to be removed (_tidy)
        self._lock = threading.Lock()

    def cube(self, country: str):
        """The cube of a country, or None when it has none (or no such country, or one that cannot be read)."""
        import countcube as cc
        if not COUNTRY_ID.fullmatch(country):
            return None
        folder = os.path.join(self.root, country, "cube")
        try:
            mtime = os.stat(os.path.join(folder, "cube.json")).st_mtime_ns
        except OSError:
            return None
        with self._lock:
            found = self._cubes.get(folder)
            cube = found[1] if found and found[0] == mtime else None
        if cube is None:
            try:
                cube = cc.Cube(folder)
            except (OSError, ValueError, KeyError, TypeError):  # half written, another version
                return None
            with self._lock:
                found = self._cubes.get(folder)
                if found and found[0] == mtime:
                    cube = found[1]  # another thread read it first (this one has mapped nothing)
                else:
                    if found:
                        found[1].close()
                        self._retired.setdefault(folder, []).append(found[1])
                    self._cubes[folder] = (mtime, cube)
                    self._due.add(folder)
        self._tidy(folder)
        return cube

    def _tidy(self, folder: str) -> None:
        """countcube.remove_stale of a cube folder once due (a newer build read, or the folder's first) and no
        computation of this process holds a map of its closed Cubes any more: in the caller's thread (cube() runs
        in the thread pool, never in the event loop), once per move; never raises (what stays goes at the next
        build or move), logs nothing."""
        import countcube as cc
        with self._lock:
            if folder not in self._due or any(old.mapped() for old in self._retired.get(folder, ())):
                return
            self._due.discard(folder)
            self._retired.pop(folder, None)
        try:
            cc.remove_stale(folder)
        except Exception:  # noqa: BLE001 - a cube folder's tidying never fails a request
            pass

    def listing(self) -> List[Dict]:
        """cube.json of every country with a cube, without "config", "origin" and "arrays" (the build folder's
        name: how the cube is stored, the same answer for a cube built before the build folders), by id."""
        try:
            names = sorted(os.listdir(self.root))
        except OSError:
            return []
        out = []
        for name in names:
            cube = self.cube(name)
            if cube is not None:
                out.append({k: v for k, v in cube.info.items() if k not in ("config", "origin", "arrays")})
        return out

    def replaced(self, cube) -> Tuple[int, ...]:
        """The partners (indices 1-6 of cube.json's neighbours) whose own cube is shown with this one: built
        in this data folder, readable, no study area, of the same profile (cube.json's "profile", None for
        both before R7). Under border=all their own lines take the place of this cube's partner lines
        (docs/country-precompute/contract.md, "The borders")."""
        out = []
        own = cube.info.get("id")
        for k, neighbour in enumerate(cube.info.get("neighbours") or [], 1):
            if k > 6 or not isinstance(neighbour, str) or neighbour == own:
                continue
            other = self.cube(neighbour)
            if other is not None and not other.info.get("study") and other.info.get("profile") == cube.info.get("profile"):
                out.append(k)
        return tuple(out)

    @staticmethod
    def _view(cube, query, replaced: Tuple[int, ...] = ()) -> Tuple[str, int, Optional[tuple], object]:
        """What a query of the layer asks: (mode, level, box, filters) from its mode, bbox, level (auto:
        countcube's Cube.auto_level; an explicit level over COUNTRY_CELLS_MAX cells in view refused) and
        the filters of countcube.Filters.parse (border=all|own, all by default) with the partners `replaced`
        (Countries.replaced); ValueError with a plain message for a value it cannot take."""
        import dataclasses
        import countcube as cc
        filters = cc.Filters.parse(query)
        if replaced:
            filters = dataclasses.replace(filters, replaced=tuple(replaced))
        mode = query.get("mode") or "lines"
        if mode not in ("lines", "spots"):
            raise ValueError("mode must be lines or spots")
        text = query.get("bbox") or ""
        if text:
            try:
                west, south, east, north = (float(v) for v in text.split(","))
            except ValueError:
                raise ValueError("bbox must be west,south,east,north in degrees") from None
        else:  # the cube's bounds grown by the layer's reach: the partner lines' cells beyond the outline too
            west, south, east, north = cube.info["bounds_wgs84"]
            reach = (cube.reach_m() or 0.0) / 110_000.0  # degrees of latitude, a little more than the metres
            wide = reach / max(math.cos(math.radians(min(max(abs(south), abs(north)), 89.0))), 0.01)
            west, south, east, north = west - wide, south - reach, east + wide, north + reach
        box = cube.box(west, south, east, north)
        text = query.get("level") or "auto"
        if text == "auto":
            level = cube.auto_level(box)
        else:
            try:
                level = int(text)
            except ValueError:
                level = None
            if level not in cube.levels:
                raise ValueError(f"level must be auto or one of {', '.join(map(str, cube.levels))}")
            if cube.cell_count(level, box) > COUNTRY_CELLS_MAX:
                raise ValueError("too many cells: zoom in or choose a coarser level")
        return mode, level, box, filters

    @staticmethod
    def _cell_deg(cube, level: int) -> float:
        """The side of a level's cell in degrees (cube v2's lattice of cell_deg, 30″)."""
        return level * float(cube.info["cell_deg"])

    def cells(self, cube, query, check=None) -> Dict:
        """The answer of /api/countries/<id>/cells for its query (_view): the level and its cell size, the
        rows of the cells passing the filters, [i, j, count, lat, lon of SW, SE, NE, NW, side], a row per
        cell and side (countcube's Cube.cells(sides=True): side 0 the country's own lines, 1-7 the partner
        index of its partner lines, so a cell the border cuts may give two rows), the total and the
        largest count of a row; `cut` the parts to draw and divide by: "i,j" a side-0 row's part inside
        the outline (Cube.cut), "i,j,out" a partner row's part beyond it within the layer's reach
        (Cube.cut_outside); a row without its key is its whole cell. `check` is called between the
        chunks of rows (it raises to stop the work: LayerSlots)."""
        import numpy as np
        mode, level, box, filters = Countries._view(cube, query, self.replaced(cube))
        i, j, side, count = cube.cells(mode, level, box, filters, sides=True, check=check)
        corners = np.round(cube.corners(level, i, j), COUNTRY_DECIMALS).reshape(len(i), 8).tolist()
        cut = cube.cut(level)
        cells = list(zip(i.tolist(), j.tolist(), side.tolist()))
        outside = cube.cut_outside(level, {(a, b) for a, b, s in cells if s}) if side.any() else {}
        shapes = {}
        for a, b, s in cells:
            if not s and (a, b) in cut:
                shapes[f"{a},{b}"] = cut[a, b]
            elif s and (a, b) in outside:
                shapes[f"{a},{b},out"] = outside[a, b]
        return {"level": level, "cell_deg": Countries._cell_deg(cube, level),
                "total": int(count.sum()), "max": int(count.max()) if len(count) else 0,
                "cells": [[a, b, int(c), *xy, s] for (a, b, s), c, xy in zip(cells, count, corners)],
                "cut": shapes}

    def histogram(self, cube, query, check=None) -> Dict:
        """The answer of /api/countries/<id>/histogram for the query of /cells: countcube's Cube.histogram
        of the view (the counts per bin of each dimension, each under every filter but its own, with
        "totals" of both modes and the lines' "border" split: interior, owned, partner) with the level and
        its cell size as /cells gives them. With a bbox only the cells reaching it, by their corners as
        /cells rounds them (Cube.reaching): the cells the page counts as in view. `check` as cells'."""
        mode, level, box, filters = Countries._view(cube, query, self.replaced(cube))
        text = query.get("bbox") or ""
        view = tuple(float(v) for v in text.split(",")) if text else None  # checked by _view
        return {"level": level, "cell_deg": Countries._cell_deg(cube, level),
                **cube.histogram(mode, level, box, filters, view=view, decimals=COUNTRY_DECIMALS, summary=True,
                                 check=check)}

    @staticmethod
    def outline(cube) -> Dict:
        """The answer of /api/countries/<id>/outline: the country's outline simplified for a map
        (countcube's Cube.outline_simplified), with its tolerance and the original's km²."""
        return cube.outline_simplified()

    @staticmethod
    def request(cube, query) -> Dict:
        """The search of one cell (countcube.cell_request) from the query's band, level, i and j."""
        import countcube as cc
        try:
            level, i, j = (int(query.get(name) or "") for name in ("level", "i", "j"))
        except ValueError:
            raise ValueError("level, i and j must be whole numbers") from None
        return cc.cell_request(cube, query.get("band") or "", level, i, j)


COUNTRY_SLOTS = 2             # the highline layer's computations (cells, histograms) at once in the web process
COUNTRY_WAIT_MAX = 30.0       # seconds a request of the layer waits for a slot (then 503)
COUNTRY_SECONDS_MAX = 120.0   # seconds one computation may take, checked between its chunks of rows (then 504)
COUNTRY_POLL = 0.05           # seconds between two looks at the slots


class LayerStopped(Exception):
    """A computation of the layer stopped between two chunks of rows: its client went away ("gone"), or its
    time ran out ("time")."""


class LayerSlots:
    """The bound on the highline layer's work in the web process. The page asks /cells and /histogram on every
    move and aborts them at the next, but a thread of run_in_threadpool runs to its end (four quick zoom steps
    held four histograms at once: docs/performance.md, "The explorer's speed"). So: at most `slots`
    computations at once, the others wait without a thread (COUNTRY_WAIT_MAX at most: 503); each stops between
    two chunks of rows (countcube.CHUNK_ROWS, the `check` it is given) when its client goes away (a task
    awaiting http.disconnect: Request.is_disconnected never sees it behind the guard middleware) or after
    COUNTRY_SECONDS_MAX (504), so an abandoned request costs a chunk more at most. Every user alike."""

    def __init__(self, slots: Optional[int] = None):
        self.slots, self.running = COUNTRY_SLOTS if slots is None else slots, 0

    async def run(self, client, work: Callable, *args):
        """work(*args, check) in a thread within the bounds; its answer."""
        import functools

        import anyio
        from fastapi import HTTPException
        gone = asyncio.ensure_future(_disconnect(client.receive))
        stop = threading.Event()
        gone.add_done_callback(lambda _: stop.set())
        try:
            started = time.monotonic()
            while self.running >= self.slots:  # the event loop's thread alone counts: no lock
                if gone.done():
                    raise HTTPException(503, "the client went away")  # nobody reads it
                if time.monotonic() - started > COUNTRY_WAIT_MAX:
                    raise HTTPException(503, f"the layer is busy: no answer within {COUNTRY_WAIT_MAX:g} s, try again")
                await asyncio.sleep(COUNTRY_POLL)
            self.running += 1
            deadline = time.monotonic() + COUNTRY_SECONDS_MAX

            def check():
                if stop.is_set():
                    raise LayerStopped("gone")
                if time.monotonic() > deadline:
                    raise LayerStopped("time")
            try:
                # abandon_on_cancel: a request cancelled while its thread computes returns at once (run_in_threadpool's
                # anyio.to_thread.run_sync without it holds a cancel of an anyio scope, as Starlette's middleware task
                # group's, until the thread ends: the thread ran all its chunks), so the `finally` below stops it
                return await anyio.to_thread.run_sync(functools.partial(work, *args, check), abandon_on_cancel=True)
            except LayerStopped as e:
                if str(e) == "gone":
                    raise HTTPException(503, "the client went away")
                raise HTTPException(504, f"no answer within {COUNTRY_SECONDS_MAX:g} s: zoom in, or try again later")
            finally:
                self.running -= 1
        finally:
            # the thread of a request cancelled while it computes (abandoned above, not awaited) stops at its next
            # chunk; a client gone has set `stop` already, through `gone`'s callback
            stop.set()
            gone.cancel()


# The favourites lists (GET /api/favourites, GET /api/runs/<run>/favourites): at most this many answers are built at
# once in the web process, both routes together; a further request waits its turn (first come, first served) at most
# FAVOURITES_WAIT seconds, then 503 with Retry-After FAVOURITES_RETRY
FAVOURITES_AT_ONCE = 2
FAVOURITES_WAIT = 10.0
FAVOURITES_RETRY = 5
FAVOURITES_BUSY = messages.UserError.web("favourites_busy")


class _GivenUp(Exception):
    """A build whose request gave up before its thread started it: nothing is built."""


class FavouriteListSlots:
    """The bound on the favourites lists built at once in the web process (FAVOURITES_AT_ONCE, the two routes share
    it). A request takes a slot, or waits for one on the event loop without a thread (in order of arrival) until
    its deadline (`wait`, FAVOURITES_WAIT unless given; then 503 favourites_busy, Retry-After) or until its client goes away (a task awaiting
    http.disconnect, as the quick lane's wait: Request.is_disconnected never sees it behind the guard middleware).
    Its build runs in a pool thread; the slot is given back when that build has ended, by the thread itself, also when
    the request was given up meanwhile (the thread works on), so the bound counts every build that runs; a request
    given up before its thread started gives it back at once and its build does not run. A freed slot goes straight
    to the first waiting request. The counts are guarded by a lock, and a waiter is woken on its own event loop
    (call_soon_threadsafe), so a slot may be given back from any thread."""

    def __init__(self, slots: Optional[int] = None, wait: Optional[float] = None):
        self.slots = FAVOURITES_AT_ONCE if slots is None else slots
        self.wait = FAVOURITES_WAIT if wait is None else wait  # a request's deadline, read when it starts to wait
        self.lock = threading.Lock()
        self.busy = 0
        self.queue: "collections.deque[list]" = collections.deque()  # [future, its loop, granted]

    @property
    def running(self) -> int:
        """Slots taken (builds running, or handed to a request that starts its build)."""
        return self.busy

    @property
    def waiting(self) -> int:
        """Requests waiting for a slot."""
        return len(self.queue)

    def _give_back(self):
        """A slot is free: to the first waiting request, else back to the pool (any thread)."""
        with self.lock:
            while self.queue:
                waiter = self.queue.popleft()
                waiter[2] = True
                try:
                    waiter[1].call_soon_threadsafe(_wake, waiter[0])
                    return
                except RuntimeError:  # its event loop closed: no one waits there any more
                    waiter[2] = False
            self.busy -= 1

    async def _take(self, client):
        """A slot for this request: at once if one is free and nobody waits, else after waiting its turn."""
        from fastapi import HTTPException
        loop = asyncio.get_running_loop()
        deadline = self.wait
        with self.lock:
            if self.busy < self.slots and not self.queue:
                self.busy += 1
                return
            waiter = [loop.create_future(), loop, False]
            self.queue.append(waiter)
        gone = asyncio.ensure_future(_disconnect(client.receive))
        outcome = "cancelled"
        try:
            done, _ = await asyncio.wait({waiter[0], gone}, timeout=deadline,
                                         return_when=asyncio.FIRST_COMPLETED)
            outcome = "slot" if waiter[0] in done else "gone" if gone in done else "time"
        finally:
            gone.cancel()
            with self.lock:
                granted = waiter[2]
                if not granted:
                    self.queue.remove(waiter)
            if granted and outcome != "slot":
                if outcome == "time":  # handed over at the deadline: taken all the same
                    outcome = "slot"
                else:
                    self._give_back()  # given up or gone after the hand-over: passed on
        if outcome == "gone":
            raise HTTPException(503, "the client went away")  # nobody reads it
        if outcome == "time":
            raise HTTPException(503, FAVOURITES_BUSY.detail(), headers={"Retry-After": str(FAVOURITES_RETRY)})

    async def run(self, client, build: Callable):
        """build() in a pool thread within the bound; its answer."""
        import anyio
        await self._take(client)
        gate = threading.Lock()
        state = {"started": False, "returned": False}

        def give_back_once():
            with gate:
                if state["returned"]:
                    return
                state["returned"] = True
            self._give_back()

        def work():
            with gate:
                if state["returned"]:
                    raise _GivenUp()
                state["started"] = True
            try:
                return build()
            finally:
                give_back_once()
        try:
            return await anyio.to_thread.run_sync(work)
        finally:
            with gate:
                started = state["started"]
            if not started:
                give_back_once()


def _wake(future):
    if not future.done():
        future.set_result(None)


def _json(value) -> str:
    """A value as JSON text, as the app's answers write it (Starlette's JSONResponse: compact, not ASCII-only)."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def create_app(data_dir: str, token: Optional[str] = None, port: int = PORT, start_scheduler: bool = True,
               public: Optional[PublicSettings] = None, limits: Optional[Limits] = None,
               accounts: Optional[AccountSettings] = None, oauth_transport=None, warm_up: bool = False,
               view: Optional[ViewSettings] = None, lan_origins: Tuple[str, ...] = ()):
    """The FastAPI application (tests create it without the scheduler); with `public`, the public
    mode, which never runs the worker in this process and needs `accounts` (the sign-in;
    `oauth_transport`: an httpx2 transport to the providers, for tests). `limits` of the request
    values: by default from FINDALINE_LIMIT_* (and the public site's defaults in the public mode);
    `view`, the 3D view's settings: by default from FINDALINE_3D_* (settings.ViewSettings).
    `lan_origins` (the local app only; tools/lan_app.py, a phone's test on the LAN): origins such as
    "https://192.0.2.5:8443" whose host names the local app admits too and whose changes it takes, beside its
    own; nothing else changes (no sign-in: the app's token is in its page). The command line never sets them
    (`--host` off the loopback still needs `--public`)."""
    from urllib.parse import urlsplit
    from fastapi import Depends, FastAPI, HTTPException, Query, Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
    from sse_starlette import EventSourceResponse
    from limits import parse_many, storage, strategies
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    import runs as rn

    if public and accounts is None:
        raise ValueError("the public mode needs the account settings")
    if public and lan_origins:
        raise ValueError("lan_origins are for the local app only")
    lan_hosts = []
    for origin in lan_origins:  # scheme://host[:port] and nothing more, as a browser sends it
        parts = urlsplit(origin)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.path or parts.query \
                or parts.fragment or parts.username or origin != f"{parts.scheme}://{parts.netloc}" \
                or "*" in origin:  # a wildcard host would admit any Host (TrustedHostMiddleware)
            raise ValueError(f"not an origin: {origin!r}")
        lan_hosts.append(parts.hostname)
    token = token or secrets.token_urlsafe(24)
    limits = limits if limits is not None else Limits.load(public is not None)
    start_scheduler = start_scheduler and public is None
    jobs = Jobs(data_dir)
    scheduler = Scheduler(jobs, limits=limits, warm_up=warm_up)  # warm_up: numba's (jobs.warm_up_wanted)
    users = ac.Accounts(data_dir, accounts) if public else None
    audit = Audit(data_dir) if public else None  # the local app keeps no audit log
    for approved in (users.approved_at_start if users else []):  # FINDALINE_SIGNUP=open approved them (accounts.py):
        # logged at once, before anything else of the start can fail and leave them unlogged
        audit.log("user_status", None, str(approved), {"status": "approved", "was": "pending", "signup": "open"})
    # waits for the quick lane by result and caller (QUICK_CALLERS), since the start
    quick_answers = {(result, caller): 0 for result in QUICK_RESULTS for caller in QUICK_CALLERS}
    quick_lock = threading.Lock()
    route_counts = RouteCounts()  # requests per route, since the start (metrics.py)
    # The keys the page gets (settings.WebKeys), read at the start: the satellite map of ArcGIS Location
    # Platform. Into the page only (page_keys: runs.js, the app page's meta), never into a file or a log.
    esri_key = web_key("esri_api_key")
    page_keys = {"esri_key": esri_key} if esri_key else {}
    # The 3D view's ring of terrain (settings.ViewSettings), read once: its page's meta and CSP, the texts
    view = view if view is not None else ViewSettings.load()
    ring_meta = html.escape(view.ring_url) if view.ring else "off"
    csp_of_page = page_csp(view)

    def quick_ended(result: str, caller):
        with quick_lock:
            quick_answers[(result, "link" if isinstance(caller, LinkVisitor) else "user")] += 1

    def record(action: str, user: Optional[ac.User] = None, target=None, detail: Optional[Dict] = None):
        """An event of the audit log (the public site only; audit.py). It writes to a database: from
        an async endpoint call it in the thread pool."""
        if audit is not None:
            audit.log(action, user.id if user else None, None if target is None else str(target), detail)

    refusals: Dict[tuple, list] = {}  # (rate_key_of, kind) -> [start of its window, refusals not recorded]
    refusals_lock = threading.Lock()

    def refused(user, kind: str, reason: str, status: int):
        """A refusal by a rate, a quota or a safeguard in the audit log: the first of a user (a share link's
        visitor: of its link) and kind in REFUSAL_WINDOW seconds; the others only counted, their number goes
        with the next row. A link's row has no user and the run as its target, never the token."""
        if audit is None:
            return
        now = time.monotonic()
        who = (rate_key_of(user), kind)
        with refusals_lock:
            seen = refusals.get(who)
            if seen is not None and now - seen[0] < REFUSAL_WINDOW:
                seen[1] += 1
                return
            refusals[who] = [now, 0]
            if len(refusals) > 10000:  # forget the windows that ended (their counts are lost)
                for key in [k for k, (start, _) in refusals.items() if now - start >= REFUSAL_WINDOW]:
                    del refusals[key]
        record("refused", user, user.run if isinstance(user, LinkVisitor) else None,
               {"reason": reason, "status": status, **({"repeated": seen[1]} if seen and seen[1] else {})})

    @contextlib.asynccontextmanager
    async def lifespan(_):
        if start_scheduler:
            scheduler.start()
        sweep = None
        if public:
            async def forget_sessions():  # expired and idle sessions (the worker cleans the rest up)
                while True:
                    await run_in_threadpool(users.forget_sessions)
                    await asyncio.sleep(SESSION_SWEEP)
            sweep = asyncio.create_task(forget_sessions())
        yield
        if sweep:
            sweep.cancel()
        hub.stop()
        scheduler.stop()

    app = FastAPI(title="Find-a-Line", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.jobs, app.state.scheduler, app.state.token, app.state.limits = jobs, scheduler, token, limits
    app.state.accounts, app.state.account_settings = users, accounts
    app.state.quick_answers = quick_answers  # read by the metrics (metrics.py)
    app.state.route_counts = route_counts
    if public:
        hosts, origins = [public.host], {public.origin}
    else:
        hosts, origins = LOCAL_HOSTS, {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        if lan_origins:  # a new list: LOCAL_HOSTS stays as it is
            hosts, origins = list(dict.fromkeys(hosts + lan_hosts)), origins | set(lan_origins)
    cache_dir = os.path.join(data_dir, "cache")
    runs_dir = os.path.join(data_dir, "runs")
    os.makedirs(runs_dir, exist_ok=True)

    def signed_in(request: Request) -> Optional[tuple]:
        """(user, CSRF token) of the request's session in the public mode (looked up once per request)."""
        if not public:
            return None
        if not hasattr(request.state, "signed_in"):
            request.state.signed_in = users.session(request.cookies.get(ac.SESSION_COOKIE))
        return request.state.signed_in

    def csrf_ok(request: Request, given: Optional[str]) -> bool:
        """Whether a token sent with a change is the page's: the session's (public) or the app's (local)."""
        expected = (signed_in(request) or (None, None))[1] if public else token
        # compare_digest takes ASCII text only: anything else is not our token (and no error)
        return bool(expected) and given is not None and given.isascii() and secrets.compare_digest(given, expected)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Anything that changes state only from our own page (CSRF): its Origin (required in the
        # public mode; locally a client without one, e.g. curl, is no browser) and its token
        # (/logout takes it from its form too: the sign-in page has no script)
        started = time.monotonic()
        changes = request.method not in ("GET", "HEAD")
        origin = request.headers.get("origin")
        path = request.url.path
        if changes and (public or origin is not None) and origin not in origins:
            response = JSONResponse({"detail": "foreign or missing Origin"}, status_code=403)
        elif changes and path != "/logout" and public and not signed_in(request):
            response = JSONResponse({"detail": "sign-in required"}, status_code=401)  # no session, no token
        elif changes and path != "/logout" and not csrf_ok(request, request.headers.get("x-findaline-token")):
            response = JSONResponse({"detail": "missing or wrong token"}, status_code=403)
        else:
            try:
                response = await call_next(request)
            except Exception:  # answered 500 by Starlette's error handler outside the guard
                route_counts.add(route_template(app, request.scope), request.method, 500, time.monotonic() - started)
                raise
        response.headers.update(SECURITY_HEADERS)
        page = VIEW3D_PATH if view3d_page(path) else path  # the 3D page's two addresses alike
        if page in csp_of_page:
            response.headers["Content-Security-Policy"] = csp_of_page[page]
        if page in PAGE_PERMISSIONS:
            response.headers["Permissions-Policy"] = PAGE_PERMISSIONS[page]
        response.headers["Cache-Control"] = cache_control(request, path)
        route_counts.add(route_template(app, request.scope), request.method, response.status_code,
                         time.monotonic() - started)
        return response

    def cache_control(request: Request, path: str) -> str:
        """Answers with a user's data are not stored: the API, the list of runs, the 3D view's page (a share
        link's too) and the page with its token (locally always; on the public site when signed in). The files of
        runs and share links are private (no shared cache) and revalidated. The rest (the app, the viewer, the public
        pages) is revalidated too: the viewer and the app change with the code, run data with every
        run (a browser must not keep an old viewer.js next to a new data.js)."""
        if path.startswith("/api/") or path == "/runs/runs.js" or view3d_page(path) or (
                path == "/" and (not public or getattr(request.state, "signed_in", None))):
            return "no-store"
        if path.startswith(("/runs/", "/s/")) and not path.startswith((f"/runs/{VIEWER}/", f"/s/{VIEWER}/")) \
                and path != "/s/runs.js":
            return "private, no-cache"
        return "no-cache"

    if public:
        from starlette.middleware.sessions import SessionMiddleware

        # A sign-in in progress (Authlib's state, nonce and PKCE verifier): a signed cookie of ten minutes
        app.add_middleware(SessionMiddleware, secret_key=accounts.session_secret.get_secret_value(),
                           session_cookie=ac.OAUTH_COOKIE, max_age=ac.OAUTH_SECONDS, path="/", same_site="lax",
                           https_only=True)
        oauth = ac.oauth_clients(accounts, oauth_transport)
        # A sliding window counter: its keys expire (MemoryStorage keeps every key of a moving window)
        login_limiter = strategies.SlidingWindowCounterRateLimiter(storage.MemoryStorage())
        login_rates = parse_many(ac.LOGIN_RATE)
        app.state.limiters = {"login": login_limiter}

    # Only our own host names (DNS rebinding; behind the proxy the public host), before the guard
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)

    def client_of(request: Request, provider: str):
        """Authlib's client of a provider, after the limit of sign-in requests per IP address."""
        client = oauth.create_client(provider) if public and provider in accounts.providers else None
        if client is None:
            raise HTTPException(404, "no such sign-in")
        address = client_key(request.client.host if request.client else "?")
        if not all([login_limiter.hit(rate, "login", address) for rate in login_rates]):
            raise HTTPException(429, "too many sign-in attempts: try again later")
        return client

    layer_open = not public or accounts.layer == "users"  # the highline layer for every approved user (layer_user)

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request):
        if not public:
            return APP_HTML.format(token=token, user=html.escape(json.dumps({"local": True})), contact="",
                                   keys=key_meta(esri_key))
        found = signed_in(request)
        if found and found[0].approved:
            # `layer`: whether the account menu offers the highline layer (layer_user lets its user in)
            user = {**found[0].public(), "layer": layer_open or found[0].admin}
            return APP_HTML.format(token=found[1], user=html.escape(json.dumps(user)),
                                   contact=html.escape(public.contact), keys=key_meta(esri_key))
        return signin_page(accounts.providers, *(found or (None, None)), demos=runs_of(None), total=everyone(),
                           signup=accounts.signup)

    @app.get("/coverage", response_class=HTMLResponse)
    def coverage():
        """The coverage map (viewer/src/coverage/page): where the data is detailed, for everyone, in both
        modes; its data is in the bundle and its outlines next to it (/app/coverage-shapes.json)."""
        return COVERAGE_HTML.format(site="public" if public else "local")

    @app.get("/view3d", response_class=HTMLResponse)
    def view3d(request: Request):
        """The 3D view of a line (its run and line in the hash, viewer/src/view3d), for everyone: an approved
        user's meta is theirs (user.public()); a visitor's (not signed in, pending, blocked) {"visitor": true}, the
        page's visitor mode for a demo run (computed as a share link's visitor, run_or_link), which goes to the
        sign-in page when the run is none (its patch answers 401 or 403)."""
        if not public:
            return VIEW3D_HTML.format(user=html.escape(json.dumps({"local": True})), keys=key_meta(esri_key),
                                      ring=ring_meta)
        found = visitor(request)
        meta = found.public() if found is not None else {"visitor": True}
        return VIEW3D_HTML.format(user=html.escape(json.dumps(meta)), keys=key_meta(esri_key), ring=ring_meta)

    everyone_cache = {"at": -math.inf, "total": (0.0, 0)}

    def everyone() -> Tuple[float, int]:
        """(km², searches) of everyone's finished searches, counted again after EVERYONE_SECONDS."""
        if time.monotonic() - everyone_cache["at"] > EVERYONE_SECONDS:
            everyone_cache.update(at=time.monotonic(), total=jobs.area_of_everyone())
        return everyone_cache["total"]

    @app.get("/login/{provider}")
    async def login(request: Request, provider: str, next: str = "/"):
        """Start signing in: to the provider, which sends the browser back to /auth/<provider>."""
        client = client_of(request, provider)
        request.session.clear()
        request.session["next"] = ac.local_path(next)
        return await client.authorize_redirect(request, f"{public.public_url}/auth/{provider}")

    @app.get("/auth/{provider}")
    async def auth(request: Request, provider: str):
        """The provider's answer: a new session of the user (a new account waits for approval)."""
        import httpx2
        from authlib.integrations.starlette_client import OAuthError
        from joserfc.errors import JoseError
        client = client_of(request, provider)
        try:
            # Checks the state against the cookie of this browser (login CSRF), sends the PKCE verifier,
            # and for Google checks the ID token
            oauth_token = await client.authorize_access_token(request)
            subject, name = await ac.identity(client, provider, oauth_token)
            new = not await run_in_threadpool(users.known, provider, subject)
            user = await run_in_threadpool(users.sign_in, provider, subject, name)
            await run_in_threadpool(record, "sign_up" if new else "sign_in", user, None,
                                    {"provider": provider, "status": user.status})
        except ac.SignupClosed:
            await run_in_threadpool(record, "sign_up_refused", None, None, {"provider": provider})
            return HTMLResponse(signin_page(accounts.providers, note=messages.text("page.signin.closed")), 403)
        except (OAuthError, JoseError, ValueError, KeyError, httpx2.HTTPError) as e:  # the ID token's checks: JoseError
            request.session.clear()
            return HTMLResponse(signin_page(accounts.providers, signup=accounts.signup,
                                            note=messages.text("page.signin.failed", error=type(e).__name__)), 400)
        next_path = ac.local_path(request.session.get("next"))
        request.session.clear()
        await run_in_threadpool(users.end_session, request.cookies.get(ac.SESSION_COOKIE))
        session, _ = await run_in_threadpool(users.new_session, user.id)  # a new id at every sign-in
        response = RedirectResponse(next_path, 303)
        response.set_cookie(ac.SESSION_COOKIE, session, max_age=ac.SESSION_DAYS * 86400, path="/", secure=True,
                            httponly=True, samesite="lax")
        # A mark for the page, which reads and deletes it (so not HttpOnly): the beta notice after a sign-in
        response.set_cookie(WELCOME_COOKIE, "1", max_age=WELCOME_SECONDS, path="/", secure=True, httponly=False,
                            samesite="lax")
        return response

    @app.post("/logout")
    async def logout(request: Request):
        """Sign out (a POST with the CSRF token, as the header or the `csrf` field of the form)."""
        from urllib.parse import parse_qs
        if not public:
            raise HTTPException(404)
        given = request.headers.get("x-findaline-token")
        if given is None and int(request.headers.get("content-length") or 0) <= 4096:
            given = (parse_qs((await request.body())[:4096].decode("utf-8", "replace")).get("csrf") or [None])[0]
        found = signed_in(request)
        if found and not csrf_ok(request, given):
            raise HTTPException(403, "missing or wrong token")
        if found:
            await run_in_threadpool(record, "sign_out", found[0])
        await run_in_threadpool(users.end_session, request.cookies.get(ac.SESSION_COOKIE))
        response = RedirectResponse("/", 303)
        response.delete_cookie(ac.SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return response

    # --- Who may do what: dependencies of the routes (never checks inside an endpoint) ---

    def current_user(request: Request) -> ac.User:
        """The signed-in, approved user (401 / 403 otherwise); locally the one local user."""
        if not public:
            return ac.LOCAL
        found = signed_in(request)
        if not found:
            raise HTTPException(401, "sign-in required")
        if not found[0].approved:
            raise HTTPException(403, "your account is not approved")
        return found[0]

    def require_admin(user: ac.User = Depends(current_user)) -> ac.User:
        if not user.admin:
            raise HTTPException(403, "administrators only")
        return user

    def visible_job(job_id: str, user: ac.User = Depends(current_user)) -> Dict:
        """A job its user may see and cancel: their own; an administrator's: every job (404 otherwise,
        so other users' jobs are not even known to exist)."""
        job = jobs.get(job_id)
        if not job or not (user.admin or job["user_id"] == user.id):
            raise HTTPException(404, "no such job")
        return job

    def own_job(job_id: str, user: ac.User = Depends(current_user)) -> Dict:
        """A job its user may edit or queue again: their own (an administrator's: also those from
        before the accounts)."""
        job = jobs.get(job_id)
        if not job or not owns(user, job):
            raise HTTPException(404, "no such job")
        return job

    def may_open(user: Optional[ac.User], run_id: str, rows: Optional[Dict[str, Dict]] = None) -> bool:
        """Whether a user (None: a visitor not signed in, or not approved) may open a run: on the
        public site its owner (an administrator: every run with an owner's row), and anyone a demo
        run; locally every saved run. `rows`: the runs' rows read already (run_id -> row of the table
        `runs`; the favourites list reads them in one query), else the run's row is read here."""
        if not SAFE_PART.fullmatch(run_id) or not os.path.isfile(os.path.join(runs_dir, run_id, "run.json")):
            return False
        if not public:
            return True
        row = jobs.run(run_id) if rows is None else rows.get(run_id)
        return row is not None and (row["visibility"] == "demo"
                                    or (user is not None and user.approved and (row["user_id"] == user.id or user.admin)))

    def run_access(run: str, user: ac.User = Depends(current_user)) -> str:
        """A run its user may open (404 otherwise, also for runs of others)."""
        if not may_open(user, run):
            raise HTTPException(404, "no such run")
        return run

    def admin_run(run: str, user: ac.User = Depends(require_admin)) -> str:
        """A run of the public site with an owner's row, for an administrator's action (the demo flag)."""
        if not public or jobs.run(run) is None or not may_open(user, run):
            raise HTTPException(404, "no such run")
        return run

    def visitor(request: Request) -> Optional[ac.User]:
        """The approved user of a request, or None (not signed in, pending, blocked): for what anyone
        may see, demo runs (public routes, and a demo run's visitor of run_or_link)."""
        found = signed_in(request)
        return found[0] if found and found[0].approved else None

    def own_run(run: str = Depends(run_access), user: ac.User = Depends(current_user)) -> str:
        """A run its user owns (sharing it): run_access, and the owner only."""
        if public and (jobs.run(run) or {}).get("user_id") != user.id:
            raise HTTPException(404, "no such run")
        return run

    def run_of_session(request: Request, run_id: str) -> Optional[str]:
        """RunFiles of /runs: the run, if the request's user (or anyone: a demo run) may open it."""
        return run_id if may_open(visitor(request), run_id) else None

    def run_of_link(request: Request, share: str) -> Optional[str]:
        """RunFiles of /s: the run of a share link, found by the sha256 of its token (so the lookup
        tells nothing about the token itself); none once its owner is blocked."""
        run_id = jobs.shared_run(ac.digest(share)) if len(share) <= 100 else None
        row = jobs.run(run_id) if run_id else None
        owner = users.user(row["user_id"]) if row and row["user_id"] is not None else None
        if owner is None or owner.status == "blocked" or not os.path.isdir(os.path.join(runs_dir, run_id)):
            return None
        return run_id

    def user_unless_link(request: Request) -> object:
        """run_or_link's caller before its run is read: None with the header X-Findaline-Share; else the signed-in,
        approved user; else, on the public site, a demo run's visitor (not signed in, pending, blocked: may_open's
        None, the query's `run` a demo run) as a LinkVisitor of that run (the user's D1, D2 of 2026-11-30); else
        current_user's 401, 403 as before, also for a request without `run` (never a hint that a run exists)."""
        if request.headers.get(SHARE_HEADER) is not None:
            return None
        run = request.query_params.get("run")
        if public and visitor(request) is None and run is not None and may_open(None, run):
            return LinkVisitor(run)
        return current_user(request)

    def run_or_link(request: Request, run: str, user: object = Depends(user_unless_link)) -> Tuple[str, object]:
        """The run and the caller of a computed route (/api/profile, /api/patch, /api/reach): with the header
        X-Findaline-Share (SHARE_HEADER) present, whoever is signed in, a share link's visitor (LinkVisitor) when
        its token is the link of the query's `run` (run_of_link), else 404 as for another user's run; without
        it, a demo run's visitor (LinkVisitor, user_unless_link: the link's rates and texts, the run's one budget),
        else run_access and current_user as before (401, 403, then 404). Only routes that decided a link's
        visitor may call them take this (.claude/rules/web-app.md)."""
        if isinstance(user, LinkVisitor):  # a demo run's visitor: the run user_unless_link found a demo
            return user.run, user
        if user is None:
            if not public or run_of_link(request, request.headers[SHARE_HEADER]) != run:  # locally no share links
                raise HTTPException(404, "no such run")
            return run, LinkVisitor(run)
        return run_access(run, user), user

    def link_run(request: Request, share: str) -> str:
        """The run of a share link's page outside RunFiles (/s/<token>/view3d): 404 for a dead link."""
        run_id = run_of_link(request, share)
        if run_id is None:
            raise HTTPException(404, "no such run")
        return run_id

    if public:
        # Runs from before the public mode (no row, or no owner) belong to the first administrator,
        # as private runs; nothing is deleted. Made before anyone signs in, so the id stays.
        jobs.adopt_runs(runs_dir, users.first_admin())  # (the viewer comes from the code: RunFiles)

    streams: Dict[Optional[int], int] = {}  # open event streams per user
    hub = app.state.hub = EventHub(jobs)  # the one poller of the event streams

    # --- The tiers of the accounts: limits of the site for users, none for users without limits
    # and administrators; the safeguards of the server (Jobs.admission) for everyone ---

    def unlimited(user: ac.User) -> bool:
        """Whether a user of the public site is without limits (locally FINDALINE_LIMIT_* apply as before)."""
        return public is not None and not user.limited

    def user_limits(user: ac.User) -> Optional[Limits]:
        """The limits of a user's requests, searches, quotas and rates (None: without limits)."""
        return None if unlimited(user) else limits

    no_worker = (NO_WORKER_PUBLIC if public else NO_WORKER).detail()
    no_worker_link = NO_WORKER_LINK.detail()  # the text of a share link's visitor (the user's T2 of 2026-11-26)

    def hidden_sources(user: ac.User) -> tuple:
        return admin_sources() if public and not user.admin else ()

    rates = {}  # kind -> the parsed rates of Limits.<kind>_rate (requests of a user)
    rate_limiter = strategies.SlidingWindowCounterRateLimiter(storage.MemoryStorage())
    app.state.limiters = {**getattr(app.state, "limiters", {}), "rate": rate_limiter}
    if public:
        for kind in RATE_NAMES:
            if getattr(limits, f"{kind}_rate"):
                rates[kind] = parse_many(getattr(limits, f"{kind}_rate"))

    def within_rate(kind: str, user):
        """429 when a limited user asks for more estimates, profiles or searches than Limits allows (the
        limits library, in the memory of this process); a share link's or a demo run's visitor (LinkVisitor:
        profile, patch, reach) against the link's rates (Limits.link_<kind>_rate, keyed on its run: one budget).
        The 429 carries Retry-After: the seconds until the rates it ran out of let one more through."""
        link = isinstance(user, LinkVisitor)
        rate = f"link_{kind}" if link else kind
        if not user.limited or rate not in rates:
            return
        key = rate_key_of(user)
        hits = [rate_limiter.hit(r, rate, key) for r in rates[rate]]  # every rate counts the request
        if all(hits):
            return
        refused(user, f"{rate} rate", f"{rate} rate", 429)
        seconds = retry_after([r for r, ok in zip(rates[rate], hits) if not ok], rate, key)
        headers = {"Retry-After": str(seconds)}
        if link:  # the wait in the text too: whole minutes, rounded up (the user's T1 of 2026-11-26)
            wait = messages.text("ui.common.minutes", n=max(1, math.ceil(seconds / 60)))
            raise HTTPException(429, messages.UserError(
                f"too many {RATE_NAMES[rate]}: try again in {wait}",
                "rate_link_profile" if kind == "profile" else "rate_link_patch" if kind == "patch" else
                "rate_link_reach", wait=wait).detail(), headers=headers)
        raise HTTPException(429, messages.UserError(f"too many {RATE_NAMES[kind]}: try again in a minute",
                                                    f"rate_{kind}").detail(), headers=headers)

    def retry_after(spent, rate: str, key: str) -> int:
        """Whole seconds (at least 1) until every rate of `spent` lets one more request through: past its window
        stats' reset time (the sliding window counter's next free slot; at that instant the count is still
        the old one, so the whole second after it), at most its window; a rate of 0 (an operator's "closed",
        which never lets one through) its window."""
        now = strategies.time.time()  # the clock its reset times come from
        return max(int(item.get_expiry()) if item.amount == 0 else
                   min(int(item.get_expiry()),
                       math.floor(max(0.0, rate_limiter.get_window_stats(item, rate, key).reset_time - now)) + 1)
                   for item in spent)

    def admitted(user: ac.User):
        """The quotas and safeguards of a new job, before its request is validated (a drawn geometry
        costs time); queue() checks them again in the insert's transaction."""
        try:
            jobs.precheck(jobs.admission(user.id, limits, user.limited))
        except QuotaExceeded as e:
            refused(user, "quota", str(e), e.status)
            raise HTTPException(e.status, error_detail(e))

    def edit_user(user: ac.User = Depends(current_user)) -> ac.User:
        """current_user, counted against the rate of changes (Limits.edit_rate, 429 rate_edit): one budget for the
        routes that change a user's favourites, folders, rigs, share links and run names. Each of them names it as
        its first dependency, before run_access or own_run, so a refused request reads nothing of the route."""
        within_rate("edit", user)
        return user

    def blocked_now(user) -> bool:
        """Whether the user of a request that has just stored a job or a quick task is blocked by now: their status
        read once more after the insert (the public site; never locally, for an administrator, whom other_user
        never blocks, or for a share link's visitor). A block commits the status (users.set_status) before
        admin_set_user reads the jobs to cancel and deletes the waiting quick tasks: a job or task stored before that
        read is cancelled or deleted there, and one stored after it is followed by this read, which sees the block."""
        if not public or not isinstance(user, ac.User) or user.admin:
            return False
        now = users.user(user.id)
        return now is not None and now.status == "blocked"

    def queue(request: Dict, title: str, user: ac.User, again: Optional[str] = None,
              params: Optional[pm.SearchParams] = None) -> str:
        """Add a job after the quotas and safeguards (Jobs.admission) and the check that refuses a search equal to
        one of the user's that still waits or runs (Jobs.same_search, for every user; `params`: the request's
        validated parameters), both in the insert's transaction; a job stored for a user blocked meanwhile is
        cancelled at once and the request refused as current_user refuses one (403)."""
        admission = jobs.admission(user.id, limits, user.limited)
        same = jobs.same_search(user.id, request, params)

        def check(db):
            admission(db)
            same(db)
        try:
            job_id = jobs.add(request, title, user.id, check=check, unlimited=unlimited(user))
        except QuotaExceeded as e:
            refused(user, "quota", str(e), e.status)
            raise HTTPException(e.status, error_detail(e))
        record("job_add", user, job_id, {"title": title, **({"again": again} if again else {})})
        if blocked_now(user):
            if jobs.request_cancel(job_id):  # else the block's own route cancelled it (its user_status row)
                record("job_cancel", user, job_id, {"reason": "blocked"})
            raise HTTPException(403, "your account is not approved")
        return job_id

    @app.get("/api/schema")
    def get_schema(user: ac.User = Depends(current_user)):
        return {"fields": schema(user_limits(user), hidden_sources(user)),
                "topics": {topic: messages.text(f"topic.{topic}") for topic in pm.TOPICS},
                "presets": presets(user_limits(user))}

    @app.get("/api/usage")
    def get_usage(user: ac.User = Depends(current_user)):
        """What the user used in the last 24 hours and holds now, with the quotas that apply (None:
        none; for users without limits, administrators and the local app, whose one user has no id:
        Jobs.admission and Jobs.use count no quotas for it), and the limits of one search
        (`search`: its area, a circle's radius, the longest line, the side of its bounding box and the
        millions of cells of an area's box; None each the same way). Read-only: nothing is recorded."""
        quotas = limits if user.id is not None and user.limited else None
        answer = jobs.usage(user.id, quotas)
        of = (lambda name: getattr(quotas, name)) if quotas is not None else (lambda name: None)
        answer["search"] = {"area_km2": of("area_km2_max"), "radius_m": of("radius_max"),
                            "max_length_m": of("max_length_max"), "bbox_km": of("bbox_km_max"),
                            "box_mpx": of("box_mpx_max")}
        # The area the user's finished searches covered (jobs.Jobs.area), for every user; the country of
        # the account's time zone (none locally)
        answer["area"] = jobs.area(user.id)
        answer["country"] = users.country(user.id) if public and user.id is not None else None
        return answer

    @app.post("/api/me/time-zone")
    def set_time_zone(body: Dict, user: ac.User = Depends(current_user)):
        """The browser's IANA time zone ({"time_zone": "Europe/Warsaw"}), sent by the app after a sign-in:
        its country (accounts.country_of_zone) is stored with the account when it differs, and only
        then recorded. An unknown zone, or one of no country, stores nothing; locally nothing either.
        Answers {"country": code or null}."""
        zone = body.get("time_zone") if isinstance(body, dict) else None
        if not isinstance(zone, str) or not zone or len(zone) > TIME_ZONE_CHARS_MAX:
            raise HTTPException(400, f"time_zone: an IANA time zone name of at most {TIME_ZONE_CHARS_MAX} characters")
        if not public:
            return {"country": None}
        within_rate("time_zone", user)
        country = ac.country_of_zone(zone)
        if country is not None and users.set_country(user.id, country):
            record("country", user, user.id, {"country": country})
        return {"country": country}

    def parse(body: Dict, user: ac.User) -> Tuple[Dict, pm.SearchParams]:
        """The checked request and its validated parameters (400 otherwise); in a thread (a drawn
        geometry takes a moment to validate)."""
        try:
            return checked_request(body, user_limits(user), hidden_sources(user))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))

    async def quick(kind: str, request: Dict, user, client: Request):
        """The answer of the worker's quick lane (jobs.QUICK) to a task: added to the table `quick`
        and awaited without holding a thread, so the server does no search work itself. On the
        public site a user has one waiting task at most (429); a share link's or a demo run's visitor
        (LinkVisitor) none, its task has no user and waits behind users' (jobs.quick_claim). The wait ends
        (504) after the lane's time limit for each task ahead and this one (QUICK_WAIT_MAX at most), or when
        the client goes away; the task is deleted then, unless the lane works on it already. A task stored for a user
        blocked meanwhile (blocked_now) is deleted the same way and the request refused (403)."""
        if not await run_in_threadpool(jobs.worker_alive):
            quick_ended("no_worker", user)
            raise HTTPException(503, no_worker_link if isinstance(user, LinkVisitor) else no_worker)
        try:
            task = await run_in_threadpool(jobs.quick_add, kind, request, user.id, unlimited(user), public is not None)
        except QuotaExceeded as e:  # quick_waiting: the user's other task ends in seconds, not a rate's window
            raise HTTPException(e.status, error_detail(e), headers={"Retry-After": str(QUICK_WAITING_RETRY)}
                                if e.code == "quick_waiting" else None)
        gone = None
        try:
            if await run_in_threadpool(blocked_now, user):  # blocked meanwhile: refused, the task removed below
                await run_in_threadpool(record, "refused", user, None, {"reason": "blocked", "status": 403})
                raise HTTPException(403, "your account is not approved")
            if limits.quick_seconds:
                ahead = await run_in_threadpool(jobs.quick_ahead, task)
                wait = min(QUICK_WAIT_MAX, limits.quick_seconds * (ahead + 1) + QUICK_SLACK)
            else:
                wait = QUICK_WAIT_LOCAL
            started = looked = time.monotonic()
            # Request.is_disconnected never sees the disconnect behind the guard (a BaseHTTPMiddleware
            # cancels its receive): a task waits for that message instead
            gone = asyncio.ensure_future(_disconnect(client.receive))
            while (answer := await run_in_threadpool(jobs.quick_take, task)) is None:
                await asyncio.sleep(QUICK_POLL)
                if gone.done():
                    quick_ended("gone", user)
                    raise HTTPException(503, "the client went away")  # nobody reads it
                if time.monotonic() - started > wait:
                    quick_ended("busy", user)
                    raise HTTPException(504, messages.UserError(
                        f"no answer within {wait:g} s: the worker is busy, try again later", "busy",
                        seconds=round(wait, 1)).detail())
                if time.monotonic() - looked > 5:
                    looked = time.monotonic()
                    if not await run_in_threadpool(jobs.worker_alive):
                        quick_ended("no_worker", user)
                        raise HTTPException(503, no_worker_link if isinstance(user, LinkVisitor) else no_worker)
        except BaseException:  # also a cancelled request (the server stops): nobody waits for the task
            jobs.quick_forget(task)
            raise
        finally:
            if gone is not None:
                gone.cancel()
        quick_ended("ok", user)  # answered by the lane (an error of the request too)
        if answer["code"] != 200:
            raise HTTPException(answer["code"], answer["body"])
        return answer["body"]

    @app.post("/api/estimate")
    async def estimate(body: Dict, client: Request, user: ac.User = Depends(current_user)):
        """The estimate of a search request: the rate first (an invalid request counts too), then the request."""
        await run_in_threadpool(within_rate, "estimate", user)
        request, _ = await run_in_threadpool(parse, body, user)
        return await quick("estimate", request, user, client)

    @app.post("/api/place")
    async def place(body: Dict, client: Request, user: ac.User = Depends(current_user)):
        """The places of a name ({"q"}) for the place box, or with "areas": true only the areas of a name for the
        two area pickers (osm.areas): Nominatim through the quick lane (the worker's network, the shared rate and
        the user's quota of uncached requests)."""
        q = body.get("q") if isinstance(body, dict) else None
        if not isinstance(q, str) or not q.strip() or len(q) > PLACE_CHARS_MAX:
            raise HTTPException(400, messages.UserError(f"a place name of 1 to {PLACE_CHARS_MAX} characters",
                                                        "place_name", n=PLACE_CHARS_MAX).detail())
        areas = body.get("areas", False)
        if not isinstance(areas, bool):
            raise HTTPException(400, "areas: true or false")
        await run_in_threadpool(within_rate, "place", user)
        return await quick("place", {"q": q.strip(), "areas": True} if areas else {"q": q.strip()}, user, client)

    @app.post("/api/jobs")
    async def add_job(body: Dict, user: ac.User = Depends(current_user)):
        """Queue a search: the rate of the user's requests and the quotas first, then the request."""
        await run_in_threadpool(within_rate, "job", user)
        await run_in_threadpool(admitted, user)
        request, params = await run_in_threadpool(parse, body, user)
        return {"id": await run_in_threadpool(queue, request, title(params), user, None, params)}

    def seen_by(user: ac.User) -> Optional[int]:
        """The user whose jobs a user sees (None: everyone's, for an administrator)."""
        return None if user.admin else user.id

    def owns(user: ac.User, job: Dict) -> bool:
        """own_job's rule: the user's own job (an administrator's: also those from before the accounts)."""
        return job["user_id"] == user.id or (user.admin and job["user_id"] is None)

    @app.get("/api/jobs")
    def list_jobs(user: ac.User = Depends(current_user)):
        """The jobs a user sees, each with `own` (edit, run again, remove: own_job's rule, as /api/runs's `own`)."""
        return {"jobs": [{**job, "own": owns(user, job)} for job in jobs.all(seen_by(user))],
                "seq": jobs.last_seq(seen_by(user)), "worker": jobs.worker_alive()}

    @app.get("/api/jobs/{job_id}")
    def get_job(job: Dict = Depends(own_job)):
        """A job with its request (parameters and drawn or uploaded area), for "edit"."""
        return {**{k: job[k] for k in ("id", "created", "status", "title", "run_id", "error")},
                "error_info": json.loads(job["error_info"]) if job.get("error_info") else None,
                "request": json.loads(job["request"])}

    def starting_user(user: ac.User = Depends(current_user)) -> ac.User:
        """current_user, counted against the rate of started searches (Limits.job_rate, 429 rate_job), as a new
        search (add_job) counts: "run again" names it first, before own_job reads the job."""
        within_rate("job", user)
        return user

    @app.post("/api/jobs/{job_id}/again")
    def run_again(user: ac.User = Depends(starting_user), job: Dict = Depends(own_job)):
        """Queue a finished job again with the same request (a tiled area resumes where it stopped; one on a grid of
        30 m or coarser stored before 2026-12-03 without a slope threshold runs at the new default, 35°, and, tiled,
        starts anew: the user's choice of 2026-12-03, no migration). In add_job's order: the rate of started searches
        (starting_user), the quotas and safeguards (admitted), then the stored request is validated."""
        if job["status"] not in ("done", "failed", "cancelled"):
            raise HTTPException(409, "the job is still waiting or running")
        admitted(user)
        title = re.sub(r"( \(again\))+$", "", job["title"]) + " (again)"
        request = json.loads(job["request"])
        params = None
        if "osm" not in request:
            _, params = parse(request, user)  # the limits (or the user's) may have changed since
        return {"id": queue(request, title, user, again=job["id"], params=params)}

    @app.get("/api/jobs/{job_id}/events")
    def job_events(job: Dict = Depends(visible_job)):
        """The history of a job: its newest JOB_EVENTS_MAX messages and its last progress."""
        return jobs.job_events(job["id"])

    @app.delete("/api/jobs/{job_id}")
    def cancel(job: Dict = Depends(visible_job), user: ac.User = Depends(current_user)):
        """A waiting job is cancelled at once, a running one by its worker (which kills its processes)."""
        if not jobs.request_cancel(job["id"]):
            raise HTTPException(409, "the job is not waiting or running")
        record("job_cancel", user, job["id"], {"owner": job["user_id"]} if job["user_id"] != user.id else None)
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/remove")
    def remove_job(job: Dict = Depends(own_job), user: ac.User = Depends(current_user)):
        """Remove a cancelled job from its owner's list (the card goes; nothing else exists to delete). Not
        DELETE /api/jobs/<id>, which cancels. A job removed before answers ok again; the audit log gets the
        removal once (of two at once, the one whose write removed it)."""
        if not job["removed_at"]:
            if job["status"] != "cancelled":
                raise HTTPException(409, messages.UserError("only a cancelled search can be removed",
                                                            "job_not_cancelled").detail())
            if jobs.remove(job["id"]):
                record("job_remove", user, job["id"])
        return {"ok": True}

    @app.get("/api/events")
    async def events(request: Request, since: int = 0, user: ac.User = Depends(current_user)):
        """The events of the user's jobs (an administrator's: of all) after `since`, as Server-Sent Events;
        at most SSE_PER_USER streams per user on the public site."""
        from starlette.background import BackgroundTask
        # A reconnecting EventSource sends the last id it got (digits only: "²" is a digit to isdigit())
        last = request.headers.get("last-event-id", "")
        start = max(since, int(last) if last.isascii() and last.isdecimal() else 0)
        released = []

        def release():  # from the generator's end and from the response's background task: once
            if public and not released:
                released.append(True)
                streams[user.id] -= 1
                if not streams[user.id]:
                    del streams[user.id]
        if public:  # checked and counted with no await in between, so streams opened at once count
            if streams.get(user.id, 0) >= SSE_PER_USER:
                raise HTTPException(429, f"at most {SSE_PER_USER} open pages per user")
            streams[user.id] = streams.get(user.id, 0) + 1
        whose = seen_by(user)
        cookie = request.cookies.get(ac.SESSION_COOKIE)

        def catch_up(seq: int, until: int):
            return jobs.events(seq, user_id=whose, until=until)

        def still_signed_in() -> bool:
            found = users.session(cookie)
            return found is not None and found[0].approved and found[0].id == user.id

        async def stream():
            # sse-starlette ends the generator when the client goes away (or the server stops); the
            # public site ends it when the session ends (signed out, revoked, blocked). The events
            # come from the process's one poller (EventHub); the stream itself reads only those
            # from its start to where the hub stood when it subscribed
            seq, checked, queue = start, time.monotonic(), None
            try:
                queue, until, alive = await hub.subscribe(whose)
                while seq < until:
                    found = await run_in_threadpool(catch_up, seq, until)
                    for event in found:
                        seq = event["seq"]
                        yield {"id": str(seq), "data": json.dumps(event)}
                    if len(found) < EVENTS_LIMIT:
                        break
                worker = alive  # whether a worker runs: no id, it is not a stored event
                yield {"data": json.dumps({"kind": "worker", "data": {"alive": alive}})}
                while True:
                    wait = None
                    if public:
                        if time.monotonic() - checked > SESSION_CHECK:
                            checked = time.monotonic()
                            if not await run_in_threadpool(still_signed_in):
                                return
                        wait = max(0.0, SESSION_CHECK - (time.monotonic() - checked)) + 0.01
                    try:
                        found, alive = await asyncio.wait_for(queue.get(), wait)
                    except TimeoutError:
                        continue
                    for event in found:
                        if event["seq"] > seq:  # not after a Last-Event-ID beyond the hub's position
                            seq = event["seq"]
                            yield {"id": str(seq), "data": json.dumps(event)}
                    if alive != worker:
                        worker = alive
                        yield {"data": json.dumps({"kind": "worker", "data": {"alive": alive}})}
            finally:
                if queue is not None:
                    hub.unsubscribe(queue)
                release()
        # A comment every PING seconds keeps proxies from closing a quiet stream and finds dead
        # connections; a client that takes no data for SEND_TIMEOUT seconds is dropped
        return EventSourceResponse(stream(), ping=PING, send_timeout=SEND_TIMEOUT, background=BackgroundTask(release))

    def runs_of(user: Optional[ac.User]) -> List[Dict]:
        """The runs a user's lists show: on the public site their own (an administrator's too) and the
        demo runs (a visitor: those only); locally all."""
        if not public:
            return rn.list_runs(runs_dir)
        return rn.list_runs(runs_dir, (jobs.runs_of(user.id) if user else set()) | jobs.demo_runs())

    def store_bytes(run: Dict) -> Optional[int]:
        """A run's size as stored for Home's card: run.json's store.bytes (lines.arrow and profiles.arrow as
        written, linestore.write; the number the page's loading line counts up to), None without a store block."""
        store = run.get("store")
        size = store.get("bytes") if isinstance(store, dict) else None
        return size if isinstance(size, int) and not isinstance(size, bool) else None

    @app.get("/api/runs")
    def list_runs(user: ac.User = Depends(current_user)):
        """The user's runs and the demo runs (locally all), each with its size as stored ("bytes")."""
        shared = jobs.shared_runs(user.id) if public else set()
        mine = jobs.runs_of(user.id) if public else None
        demo = jobs.demo_runs() if public else set()
        return {"public": bool(public),  # whether runs can be shared (by a link)
                "runs": [{k: r.get(k) for k in ("id", "name", "created", "summary", "has_map")}
                         | {"description": rn.params_summary(r), "shared": r["id"] in shared,
                            "own": mine is None or r["id"] in mine, "demo": r["id"] in demo,
                            "bytes": store_bytes(r)}
                         for r in runs_of(user)]}

    @app.post("/api/runs/{run}/demo")
    def set_demo(body: Dict, run: str = Depends(admin_run), user: ac.User = Depends(require_admin)):
        """Mark a run as a demo (its map for everyone, also without signing in) or private again:
        {"demo": true|false}; administrators only."""
        if not isinstance(body.get("demo"), bool):
            raise HTTPException(400, "demo: true or false")
        jobs.set_visibility(run, "demo" if body["demo"] else "private")
        record("run_demo", user, run, {"demo": body["demo"]})
        return {"ok": True}

    @app.post("/api/runs/{run}/share")
    def share_run(user: ac.User = Depends(edit_user), run: str = Depends(own_run)):
        """A share link of an own run (the map for anyone who has the link); a new one replaces the old.
        Only its sha256 is kept, so the link is shown this once."""
        if not public:
            raise HTTPException(404, "share links are for the public site")
        renewed = (jobs.run(run) or {}).get("share_hash") is not None
        token = secrets.token_urlsafe(SHARE_BYTES)
        jobs.set_share(run, ac.digest(token))
        record("share_renew" if renewed else "share_create", user, run)
        return {"url": f"{public.public_url}/s/{token}/map.html"}

    @app.delete("/api/runs/{run}")
    def delete_run(run: str = Depends(own_run), user: ac.User = Depends(current_user)):
        """Delete an own run (its folder and row) on the public site; it no longer counts in the quota."""
        if not public:
            raise HTTPException(404, "runs are deleted in the runs folder")
        try:
            left = jobs.delete_run(run, runs_dir)
        except OSError:
            raise HTTPException(409, "the run is in use: try again in a moment")
        if left:  # the run is deleted; its renamed folder waits for the worker's housekeeping (the run id only)
            print(f"run_delete: the folder of run {run} could not be deleted yet; the worker's housekeeping "
                  f"deletes it", file=sys.stderr)
        record("run_delete", user, run)
        return {"ok": True}

    @app.post("/api/runs/{run}")
    def rename_run(body: Dict, user: ac.User = Depends(edit_user), run: str = Depends(own_run)):
        """Rename an own run on the public site ({"name"}: runs.run_name's rule): run.json's name, ATTRIBUTION.txt's
        first line and map.html's title (runs.rename_run); its id, folder, store, share link and favourites stay.
        The audit event never holds the name. Answers the name as stored."""
        if not public:
            raise HTTPException(404, "runs are renamed on the public site")
        try:
            name = rn.run_name(body.get("name") if isinstance(body, dict) else None)
            rn.rename_run(runs_dir, run, name)
        except KeyError:
            raise HTTPException(404, "no such run")
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        except OSError:
            raise HTTPException(409, "the run is in use: try again in a moment")
        record("run_rename", user, run)
        return {"ok": True, "name": name}

    @app.delete("/api/runs/{run}/share")
    def unshare_run(user: ac.User = Depends(edit_user), run: str = Depends(own_run)):
        """Revoke the share link of an own run."""
        jobs.set_share(run, None)
        record("share_revoke", user, run)
        return {"ok": True}

    # --- Exports: a run's lines.csv or lines.geojson made from its store for each download, none kept
    # (docs/line-volume/spec-store.md 1.4, store U4): the worker's quick lane writes it, this process sends it
    # once and deletes it. Who may: run_access (the owner, an administrator, a signed-in visitor of a demo run;
    # not a share link's visitor, who has no session; store U9) ---

    exports_dir = jb.exports_folder(data_dir)

    def has_store(run_id: str) -> bool:
        """Whether a run has a store to export from (run.json's block "store": linestore.write wrote it). Read
        through runs.read_meta (it may wait, so off the event loop: run_in_threadpool)."""
        return bool(rn.read_meta(os.path.join(runs_dir, run_id, "run.json")).get("store"))

    @app.post("/api/runs/{run}/export")
    async def export_run(body: Dict, client: Request, run: str = Depends(run_access),
                         user: ac.User = Depends(current_user)):
        """Make a run's lines as text for one download: {"format": "csv"|"geojson"} -> {"url": the address
        that sends it once} (jobs.quick_export in the quick lane, waited for as an estimate is: 503 without
        a worker, 504 when the wait runs out, 429 while the user's other quick task waits). A run without a
        store: 409 export_failed (the page downloads such a run's own text files instead)."""
        fmt = body.get("format") if isinstance(body, dict) else None
        if fmt not in jb.EXPORT_EXTENSIONS:
            raise HTTPException(400, "format: csv or geojson")
        if not await run_in_threadpool(has_store, run):
            raise HTTPException(409, messages.UserError(f"the run {run} has no store to export from",
                                                        "export_failed").detail(public=bool(public)))
        await run_in_threadpool(within_rate, "export", user)  # Limits.export_rate (429 rate_export)
        answer = await quick("export", {"run": run, "format": fmt}, user, client)
        if not isinstance(answer, dict) or not EXPORT_NAME.fullmatch(str(answer.get("name"))):
            raise HTTPException(500, "the worker gave no export")
        await run_in_threadpool(record, "run_export", user, run, {"format": fmt})  # an export made
        return {"url": f"/api/runs/{run}/export/{answer['name']}"}

    def take_export(run_id: str, name: str) -> Optional[Tuple[str, str, os.stat_result]]:
        """(the export's file, renamed for its one download, so a second request finds nothing; the name of
        its download: run.json's name of the run, else its id, and the extension; the file's stat), or None:
        no such export, or it cannot be taken (a rename refused on Windows while a scanner holds the file).
        A file older than jobs.EXPORT_KEEP_SECONDS is deleted and never sent (the privacy page's "for one hour
        at most", also while no worker sweeps). The name is read first; the taken file's mtime is set to now,
        so no clean-up deletes it while it is sent (remove_old_exports goes by mtime); a refused mtime (Windows)
        sends it all the same."""
        path = os.path.join(exports_dir, f"{run_id}-{name}")
        try:
            made = os.stat(path)
        except OSError:
            return None
        if not os.path.isfile(path):
            return None
        if time.time() - made.st_mtime > jb.EXPORT_KEEP_SECONDS:  # older than the hour: never sent
            with contextlib.suppress(OSError):
                os.remove(path)
            return None
        try:
            title = rn.read_meta(os.path.join(runs_dir, run_id, "run.json")).get("name")  # may wait: off the loop
        except (OSError, ValueError):  # the run deleted or being rewritten: its id names the file
            title = None
        stem = title.strip() if isinstance(title, str) and title.strip() else run_id
        taken = f"{path}.{secrets.token_hex(4)}{SENDING}"
        try:
            os.replace(path, taken)
        except OSError:  # gone meanwhile (another request took it), or held by another process
            return None
        try:
            os.utime(taken)
        except FileNotFoundError:  # deleted between the rename and now
            return None
        except OSError:  # refused (Windows: a scanner): the file is sent all the same
            pass
        try:
            return taken, f"{stem}.{name.rpartition('.')[2]}", os.stat(taken)
        except OSError:  # deleted between the rename and now
            with contextlib.suppress(OSError):
                os.remove(taken)
            return None

    @app.get("/api/runs/{run}/export/{name}")
    async def download_export(name: str, run: str = Depends(run_access), user: ac.User = Depends(current_user)):
        """An export of this run (POST /api/runs/<run>/export's address) sent once as an attachment and
        deleted (SentOnce: also when the client breaks off); 404 for any other name, another run's export,
        one sent already or deleted after jobs.EXPORT_KEEP_SECONDS. Never a path out of the exports' folder:
        the name is a token and an extension (EXPORT_NAME), the run one run_access let through."""
        found = EXPORT_NAME.fullmatch(name)
        if not found:
            raise HTTPException(404, "no such export")
        taken = await run_in_threadpool(take_export, run, name)
        if taken is None:
            raise HTTPException(404, "no such export")
        path, title, stat = taken
        return SentOnce(path, media_type=EXPORT_MEDIA[found.group(1)], stat_result=stat,
                        headers={"Content-Disposition": content_disposition(title, f"{run}.{found.group(1)}")})

    # --- Favourite lines: marked on a run's map, listed in the app ---

    # The two lists share one rate (Limits.favourites_rate), checked before anything of them is read, and one bound
    # on the answers built at once (FavouriteListSlots: their wait holds no thread)
    favourite_lists = app.state.favourite_lists = FavouriteListSlots()

    def favourites_user(user: ac.User = Depends(current_user)) -> ac.User:
        """current_user, counted against the rate of the favourites lists (429 rate_favourites)."""
        within_rate("favourites", user)
        return user

    @app.get("/api/runs/{run}/favourites")
    async def run_favourites(request: Request, user: ac.User = Depends(favourites_user),
                             run: str = Depends(run_access)):  # in this order: the rate before run_access reads
        """The user's favourite lines of a run (lat1,lon1,lat2,lon2), and the token the map's changes need:
        a map is a static page without one (an answer in JSON, which only a page of this site can read).
        The lines' values are not read."""
        def build() -> JSONResponse:
            marked, folders = jobs.favourite_lines(user.id, run)
            return JSONResponse({"lines": [line for line, _ in marked], "in": {line: f for line, f in marked},
                                 "folders": folders, "token": signed_in(request)[1] if public else token})
        return await favourite_lists.run(request, build)

    @app.post("/api/runs/{run}/favourites")
    def set_favourite(body: Dict, user: ac.User = Depends(edit_user), run: str = Depends(run_access)):
        """Mark a line of a run as a favourite or unmark it: {"line": "lat1,lon1,lat2,lon2", "favourite":
        true|false, "data": its values (FavouriteLine) when true, "folder": the user's folder (null or none:
        the top level)}; at most jobs.FAVOURITES_MAX per user."""
        try:
            line, data = checked_favourite(body)
            folder = checked_folder(body.get("folder"))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        try:
            jobs.set_favourite(user.id, run, line, data, folder)
        except KeyError:
            raise HTTPException(404, "no such folder")
        except QuotaExceeded as e:
            refused(user, "favourites", str(e), e.status)
            raise HTTPException(e.status, error_detail(e))
        record("favourite", user, run, {"line": line, "favourite": data is not None,
                                        **({"folder": folder} if data is not None and folder else {})})
        return {"ok": True}

    @app.post("/api/runs/{run}/favourites/folder")
    def move_favourite(body: Dict, user: ac.User = Depends(edit_user), run: str = Depends(run_access)):
        """Move a favourite line of a run into a folder of the user: {"line", "folder": id or null}."""
        try:
            line = checked_line(body.get("line") if isinstance(body, dict) else None)
            folder = checked_folder(body.get("folder"))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        try:
            jobs.move_favourite(user.id, run, line, folder)
        except KeyError:
            raise HTTPException(404, "no such favourite or folder")
        record("favourite", user, run, {"line": line, "folder": folder})
        return {"ok": True}

    @app.post("/api/favourites/folders")
    def add_folder(body: Dict, user: ac.User = Depends(edit_user)):
        """A new folder of favourites: {"name", "parent": id or null (the top level)}; its id."""
        try:
            name = checked_folder_name(body.get("name") if isinstance(body, dict) else None)
            parent = checked_folder(body.get("parent"), "parent")
            folder = jobs.add_folder(user.id, name, parent)
        except KeyError:
            raise HTTPException(404, "no such folder")
        except QuotaExceeded as e:  # a ValueError too
            refused(user, "folders", str(e), e.status)
            raise HTTPException(e.status, error_detail(e))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        record("favourite_folder", user, str(folder), {"do": "add", "parent": parent})
        return {"id": folder}

    @app.post("/api/favourites/folders/{folder}")
    def change_folder(folder: int, body: Dict, user: ac.User = Depends(edit_user)):
        """Rename a folder ({"name"}) and/or move it ({"parent": id or null, the top level})."""
        if not isinstance(body, dict) or not ({"name", "parent"} & body.keys()):
            raise HTTPException(400, "name and/or parent")
        try:
            name = checked_folder_name(body["name"]) if "name" in body else None
            parent = checked_folder(body.get("parent"), "parent")
            jobs.change_folder(user.id, folder, name, parent, move="parent" in body)
        except KeyError:
            raise HTTPException(404, "no such folder")
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        record("favourite_folder", user, str(folder), {"do": "change", **({"rename": True} if name else {}),
                                                       **({"parent": parent} if "parent" in body else {})})
        return {"ok": True}

    @app.delete("/api/favourites/folders/{folder}")
    def delete_folder(folder: int, user: ac.User = Depends(edit_user)):
        """Delete a folder with the folders and favourite lines in it; how many of each went."""
        try:
            gone = jobs.delete_folder(user.id, folder)
        except KeyError:
            raise HTTPException(404, "no such folder")
        record("favourite_folder", user, str(folder), {"do": "delete", **gone})
        return gone

    # --- Saved rigs: the Basic search form's "Rigged as" (a user's own; the audit log has no name or value) ---

    @app.get("/api/rigs")
    def list_rigs(user: ac.User = Depends(current_user)):
        """The user's rigs by id ({"id", "name", "values": params.RIG_FIELDS}) and how many one may keep."""
        return {"rigs": jobs.rigs(user.id), "max": jb.RIGS_MAX}

    @app.post("/api/rigs")
    def add_rig(body: Dict, user: ac.User = Depends(edit_user)):
        """A new rig: {"name", "values": the seven of params.RIG_FIELDS, within the user's bounds of the search};
        its id. At most jobs.RIGS_MAX (409 "rigs_max"); a name the user has (compared casefolded) is 400
        "rig_name_taken"."""
        try:
            if not isinstance(body, dict):
                raise ValueError("name and values")
            name = jb.rig_name(body.get("name"))
            values = pm.check_rig(body.get("values"))
            rig_within(values, user_limits(user))
            rig = jobs.add_rig(user.id, name, values)
        except QuotaExceeded as e:  # a ValueError too
            refused(user, "rigs", str(e), e.status)
            raise HTTPException(e.status, error_detail(e))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        record("rig", user, str(rig), {"do": "add"})
        return {"id": rig}

    @app.post("/api/rigs/{rig}")
    def change_rig(rig: int, body: Dict, user: ac.User = Depends(edit_user)):
        """Rename an own rig ({"name"}) and/or change its values ({"values": all seven}, within the user's bounds of
        the search); a rig that is not the user's (or gone) is 404 "rig_missing"."""
        if not isinstance(body, dict) or not ({"name", "values"} & body.keys()):
            raise HTTPException(400, "name and/or values")
        try:
            name = jb.rig_name(body["name"]) if "name" in body else None
            values = pm.check_rig(body["values"]) if "values" in body else None
            if values is not None:
                rig_within(values, user_limits(user))
            jobs.change_rig(user.id, rig, name, values)
        except KeyError:
            raise HTTPException(404, error_detail(messages.UserError.web("rig_missing")))
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        record("rig", user, str(rig), {"do": "change"})
        return {"ok": True}

    @app.delete("/api/rigs/{rig}")
    def delete_rig(rig: int, user: ac.User = Depends(edit_user)):
        """Delete an own rig (404 "rig_missing" for one not the user's, or gone)."""
        try:
            jobs.delete_rig(user.id, rig)
        except KeyError:
            raise HTTPException(404, error_detail(messages.UserError.web("rig_missing")))
        record("rig", user, str(rig), {"do": "delete"})
        return {"ok": True}

    @app.post("/api/reports")
    def add_report(body: Dict, request: Request, user: ac.User = Depends(current_user)):
        """A problem report of the user (the app's "Report a problem"): {"category", "text", "context":
        {"page", "ui", "run", "line", "viewport"}} (ui: "c", the interface; the removed "b" or "d" of a page
        cached from before is left out); the browser's User-Agent is added. A run the user may not open is
        left out."""
        within_rate("report", user)
        try:
            category, text, context = checked_report(body)
        except ValueError as e:
            raise HTTPException(400, error_detail(e))
        if context.get("run") and not may_open(user, context["run"]):
            context.pop("run")
            context.pop("line", None)
        context["user_agent"] = (request.headers.get("user-agent") or "")[:REPORT_AGENT_MAX]
        report = jobs.add_report(user.id, category, text, context)
        record("report", user, report, {"do": "add", "category": category})
        return {"id": report}

    @app.get("/api/favourites")
    async def all_favourites(request: Request, user: ac.User = Depends(favourites_user)):
        """The user's favourite lines in every run they may still open (a run that is no longer a demo
        drops out), with the run's name and date, newest first, and the user's folders. Whether a run may
        be opened is asked once per run (may_open with the runs' rows of one query); each favourite's stored
        values go into the answer as their stored text, never parsed (a row whose text is no JSON a browser
        reads is left out: jobs.readable_text tells which)."""
        def build() -> Response:
            rows, run_rows, folders = jobs.favourites_stored(user.id)
            allowed = [i for i in dict.fromkeys(r[0] for r in rows) if may_open(user, i, run_rows)]
            meta = {r["id"]: r for r in rn.list_runs(runs_dir, allowed)}  # keyed by the id inside each run.json
            head, tail = {}, {}  # per run may_open admits: the text of a favourite before its line, after its folder
            for run_id in allowed:
                if run_id in meta:
                    head[run_id] = '{"run_id":' + _json(run_id) + ',"line":'
                    tail[run_id] = (',"run_name":' + _json(meta[run_id].get("name", run_id)) + ',"run_created":'
                                    + _json(meta[run_id].get("created", "")) + "}")
            body = ('{"favourites":[' + ",".join(
                head[run_id] + _json(line) + ',"data":' + data + ',"created":' + _json(created) + ',"folder_id":'
                + _json(folder_id) + tail[run_id] for run_id, line, data, created, folder_id, readable in rows
                if run_id in head and readable)  # a text the page cannot read: left out
                + '],"folders":' + _json(folders) + "}")
            return Response(body.encode("utf-8"), media_type="application/json")
        return await favourite_lists.run(request, build)

    # --- The admin tab (the public site; every route Depends(require_admin)) ---

    def admin_only():
        if not public:
            raise HTTPException(404, "the admin tab is for the public site")

    def other_user(user_id: int, admin: ac.User = Depends(require_admin)) -> ac.User:
        """A user an administrator may change: not an administrator (FINDALINE_ADMINS decides those)."""
        admin_only()
        target = users.user(user_id)
        if target is None:
            raise HTTPException(404, "no such user")
        if target.admin:
            raise HTTPException(400, "administrators are set by FINDALINE_ADMINS")
        return target

    @app.get("/api/admin/status")
    def admin_status(user: ac.User = Depends(require_admin)):
        """The workers, the free disk of the data folder and the queue."""
        admin_only()
        import shutil
        waiting = jobs.waiting_or_running()
        return {"workers": jobs.workers(), "free_gb": round(shutil.disk_usage(data_dir).free / 1e9, 1),
                "free_gb_min": limits.free_disk_gb_min, "queue": len(waiting), "queue_max": limits.queue_max}

    @app.get("/api/admin/users")
    def admin_users(user: ac.User = Depends(require_admin)):
        admin_only()
        return {"users": users.listing()}

    @app.post("/api/admin/users/{user_id}")
    def admin_set_user(body: Dict, target: ac.User = Depends(other_user), admin: ac.User = Depends(require_admin)):
        """Approve, block or unblock a user ({"status": "approved"|"blocked"}; blocking ends its sessions,
        cancels its waiting and running jobs and deletes its waiting estimates and profiles) or lift its
        limits ({"unlimited": true|false})."""
        if body.get("status") in ("approved", "blocked"):
            users.set_status(target.id, body["status"])
            detail = {"status": body["status"], "was": target.status}
            if body["status"] == "blocked":
                detail["cancelled"] = [job["id"] for job in jobs.waiting_or_running()
                                       if job["user_id"] == target.id and jobs.request_cancel(job["id"])]
                detail["quick_deleted"] = jobs.quick_forget_user(target.id)
            record("user_status", admin, target.id, detail)
        elif isinstance(body.get("unlimited"), bool):
            users.set_unlimited(target.id, body["unlimited"])
            record("user_unlimited", admin, target.id, {"unlimited": body["unlimited"]})
        else:
            raise HTTPException(400, "status (approved, blocked) or unlimited (true, false)")
        return {"ok": True}

    @app.post("/api/admin/users/{user_id}/revoke")
    def admin_revoke(target: ac.User = Depends(other_user), admin: ac.User = Depends(require_admin)):
        """End every session of a user (they sign in again)."""
        users.revoke(target.id)
        record("user_revoke", admin, target.id)
        return {"ok": True}

    @app.get("/api/admin/runs")
    def admin_runs(user: ac.User = Depends(require_admin)):
        """Every run with its owner and visibility (the demo flag: POST /api/runs/<id>/demo)."""
        admin_only()
        meta = {r["id"]: r for r in rn.list_runs(runs_dir)}
        return {"runs": [{**row, "shared": bool(row["shared"]), "name": meta[row["run_id"]].get("name"),
                          "has_map": meta[row["run_id"]]["has_map"]}
                         for row in jobs.all_runs() if row["run_id"] in meta]}

    @app.get("/api/admin/reports")
    def admin_reports(user: ac.User = Depends(require_admin)):
        """The users' problem reports, newest first, with the user's name and the run's name."""
        admin_only()
        names = {u["id"]: u["name"] for u in users.listing()}
        found = jobs.reports()
        meta = {r["id"]: r for r in rn.list_runs(runs_dir, {f["context"].get("run") for f in found} - {None})}
        return {"reports": [{**f, "user_name": names.get(f["user_id"]),
                             "run_name": meta[f["context"]["run"]].get("name") if f["context"].get("run") in meta
                             else None} for f in found]}

    @app.post("/api/admin/reports/{report}")
    def admin_report_status(report: int, body: Dict, user: ac.User = Depends(require_admin)):
        """Mark a report open or done: {"status": "open"|"done"}."""
        admin_only()
        try:
            jobs.set_report_status(report, body.get("status") if isinstance(body, dict) else None)
        except KeyError:
            raise HTTPException(404, "no such report")
        except ValueError:
            raise HTTPException(400, "status: open or done")
        record("report", user, report, {"do": "status", "status": body["status"]})
        return {"ok": True}

    @app.delete("/api/admin/reports/{report}")
    def admin_report_delete(report: int, user: ac.User = Depends(require_admin)):
        admin_only()
        try:
            jobs.delete_report(report)
        except KeyError:
            raise HTTPException(404, "no such report")
        record("report", user, report, {"do": "delete"})
        return {"ok": True}

    def osm_index(user: ac.User) -> Dict[str, Dict]:
        """The Geofabrik regions of the cached index (osmextract.cached_index: this process never requests it). While
        it is not there: one job of the worker fetches it (OSM_INDEX_JOB, queued unless one waits or runs: a failed
        fetch is queued again at the next look) and the answer is 503 osm_index_missing (the OSM tab shows its text;
        the administrator looks again)."""
        import osmextract
        regions = osmextract.cached_index(cache_dir)
        if regions is not None:
            return regions
        if not any(json.loads(j["request"]) == OSM_INDEX_JOB for j in jobs.waiting_or_running()):
            queue(OSM_INDEX_JOB, "OSM index: Geofabrik regions", user)
        raise HTTPException(503, messages.UserError(
            "the list of Geofabrik regions is not fetched yet: it is in the worker's queue, look again when it is done",
            "osm_index_missing").detail())

    @app.get("/api/osm")
    async def osm_regions(lat: float, lon: float, user: ac.User = Depends(require_admin)):
        """The Geofabrik regions at a point (of the cached index: osm_index) and the downloaded extracts."""
        import osmextract

        def work():
            return {"regions": osmextract.regions_at(cache_dir, lat, lon, osm_index(user)),
                    "extracts": osmextract.downloaded(cache_dir)}
        try:
            return await run_in_threadpool(work)
        except HTTPException:
            raise
        except Exception as e:  # the cached index could not be read
            raise HTTPException(502, f"Geofabrik index: {cache.clean_error(e)}")

    @app.post("/api/osm")
    async def osm_job(body: Dict, user: ac.User = Depends(require_admin)):
        """Queue the download or the update of an extract: {"action": "download"|"update", "region": id}; a download
        needs the cached index (osm_index); the worker refuses a continent too (jobs.run_phase)."""
        import osmextract
        action, region = body.get("action"), str(body.get("region", ""))
        if action == "download":
            regions = await run_in_threadpool(osm_index, user)
            if region not in regions:
                raise HTTPException(400, "unknown Geofabrik region")
            if not osmextract.offered(regions[region]):
                raise HTTPException(400, "a continent: choose a country or a smaller region")
        elif action == "update":
            if region not in dict(osmextract.extracts(cache_dir)):
                raise HTTPException(400, "no such extract downloaded")
        else:
            raise HTTPException(400, "action: download or update")
        if any(json.loads(j["request"]).get("osm", {}).get("region") == region for j in jobs.waiting_or_running()):
            raise HTTPException(409, f"{region} is already waiting or being downloaded in the queue")
        request = {"osm": {"action": action, "region": region}}
        return {"id": await run_in_threadpool(queue, request, f"OSM {action}: {region}", user)}

    # --- The highline layer of a country (countcube.py; locally, and on the public site every approved user, or
    # the administrators only with FINDALINE_LAYER=admins) ---

    def layer_user(user: ac.User = Depends(current_user)) -> ac.User:
        """Who may ask the layer: the signed-in, approved user (current_user), an administrator when the site keeps
        the layer for them (AccountSettings.layer "admins": 403); a user with limits within Limits.layer_rate (429)."""
        if public and not layer_open and not user.admin:
            raise HTTPException(403, "administrators only")
        within_rate("layer", user)
        return user

    countries = Countries(data_dir)
    layer = app.state.layer = LayerSlots()  # the bound on the layer's work in flight

    async def country_cube(country: str):
        cube = await run_in_threadpool(countries.cube, country)
        if cube is None:
            raise HTTPException(404, "no such country, or its layer is not built")
        return cube

    async def layer_answer(country: str, request: Request, work: Callable):
        """work's answer (Countries.cells or .histogram) on the country's cube within the layer's slots. A cube built
        again while the request computed, whose old build lost an array the request had not mapped yet (removed by
        the builder, or its Cube closed here: countcube.CubeChanged), answers from the new build, once; 503 with
        Retry-After when no newer build is there (yet)."""
        import countcube as cc
        cube = await country_cube(country)
        for attempt in range(2):
            try:
                return await layer.run(request, work, cube, request.query_params)
            except ValueError as e:
                raise HTTPException(400, str(e))
            except cc.CubeChanged:
                newer = await country_cube(country)
                if attempt or newer is cube:
                    raise HTTPException(503, "the layer was built again while it answered: try again",
                                        headers={"Retry-After": "1"})
                cube = newer

    @app.get("/api/countries")
    async def country_list(user: ac.User = Depends(layer_user)):
        """The countries with a highline layer: their cube.json without "config", "origin" and "arrays"."""
        return {"countries": await run_in_threadpool(countries.listing)}

    @app.get("/api/countries/{country}/cells")
    async def country_cells(country: str, request: Request, user: ac.User = Depends(layer_user)):
        """The cells of the layer in view passing the filters (Countries.cells), with their corners."""
        return await layer_answer(country, request, countries.cells)

    @app.get("/api/countries/{country}/histogram")
    async def country_histogram(country: str, request: Request, user: ac.User = Depends(layer_user)):
        """The counts of the layer in view per bin of each filter dimension (Countries.histogram)."""
        return await layer_answer(country, request, countries.histogram)

    @app.get("/api/countries/{country}/outline")
    async def country_outline(country: str, user: ac.User = Depends(layer_user)):
        """The country's outline simplified for the map (Countries.outline)."""
        cube = await country_cube(country)
        try:
            return await run_in_threadpool(Countries.outline, cube)
        except OSError:  # a cube folder without its area.geojson
            raise HTTPException(404, "no outline")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/countries/{country}/request")
    async def country_request(country: str, request: Request, user: ac.User = Depends(layer_user)):
        """The search of one cell of a layer band (a SearchRequest for the app's form)."""
        cube = await country_cube(country)
        try:
            return await run_in_threadpool(Countries.request, cube, request.query_params)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/profile")
    async def line_profile(request: Request, line: str, access: tuple = Depends(run_or_link)):
        """The profile of a line of a saved run, computed from the cached data (search.profile_of_line,
        in the worker's quick lane). On the public site both points lie in the run's box with a margin
        of its --max-length, at most --max-length apart.

        A GET that costs computing time: it needs the X-Findaline-Profile header, which a
        foreign website cannot send without a CORS preflight this server does not allow. A share link's
        visitor asks it with the link's header (run_or_link) and the link's rate.
        """
        run, user = access
        if not request.headers.get("x-findaline-profile"):
            raise HTTPException(403, "header X-Findaline-Profile missing")
        try:
            points = [float(v) for v in line.split(",")]
        except ValueError:
            points = []
        if len(points) != 4 or not all(math.isfinite(v) for v in points):
            raise HTTPException(400, "line: lat1,lon1,lat2,lon2")
        if public:
            problem = await run_in_threadpool(profile_problem, os.path.join(runs_dir, run), points, user.admin)
            if problem:
                raise HTTPException(400, problem.detail())
        await run_in_threadpool(within_rate, "profile", user)
        return await quick("profile", {"run": run, "line": points}, user, request)  # one at a time in the quick lane

    def line_points(line: str) -> List[float]:
        """The four numbers of a 3D view request's `line` (400 patch_line otherwise)."""
        try:
            points = [float(v) for v in line.split(",")]
        except ValueError:
            points = []
        if len(points) != 4 or not all(math.isfinite(v) for v in points):
            raise HTTPException(400, messages.UserError("line: lat1,lon1,lat2,lon2", "patch_line").detail())
        return points

    @app.get("/api/patch")
    async def line_patch(request: Request, line: str, step: int = 1, part: Optional[str] = None,
                         access: tuple = Depends(run_or_link)):
        """The terrain of the 3D view around a line of a saved run (search.patch_of_line, in the worker's
        quick lane; docs/3d-view-contract.md): uint32 little-endian N, N bytes of the meta as UTF-8
        JSON, the deflated heights. The checks of /api/profile with the patch's codes; the header
        X-Findaline-Patch as its X-Findaline-Profile. part=canopy: the trees and buildings of the same
        patch (search.canopy_of_line) in the same framing, with the same checks and rate. A share link's
        visitor as for /api/profile."""
        run, user = access
        if not request.headers.get("x-findaline-patch"):
            raise HTTPException(403, "header X-Findaline-Patch missing")
        points = line_points(line)
        if step not in (1, 2):
            raise HTTPException(400, "step: 1 or 2")
        if part not in (None, "canopy"):
            raise HTTPException(400, "part: canopy")
        if public:
            problem = await run_in_threadpool(profile_problem, os.path.join(runs_dir, run), points, user.admin, True)
            if problem:
                raise HTTPException(400, problem.detail())
        await run_in_threadpool(within_rate, "patch", user)
        task = {"run": run, "line": points, "step": step}
        answer = await quick("patch", {**task, "part": part} if part else task, user, request)
        return Response(patch_body(answer), media_type="application/octet-stream")

    @app.get("/api/reach")
    async def line_reach(request: Request, line: str, anchor: str, which: Optional[int] = Query(None, alias="as"),
                         step: int = 1, access: tuple = Depends(run_or_link)):
        """Where the other anchor of a line of a saved run may stand when the point `anchor` (lat,lon) is
        fixed as its end `as` (1 or 2): search.reach_of_anchor in the worker's quick lane, framed as
        /api/patch (docs/3d-view-contract.md, "/api/reach"). `line` and `step` name the patch as the
        page asked it. The checks of /api/patch, the anchor's too; the header X-Findaline-Reach. A share
        link's visitor as for /api/profile."""
        run, user = access
        if not request.headers.get("x-findaline-reach"):
            raise HTTPException(403, "header X-Findaline-Reach missing")
        points = line_points(line)
        if step not in (1, 2):
            raise HTTPException(400, "step: 1 or 2")
        if which not in (1, 2):
            raise HTTPException(400, "as: 1 or 2")
        try:
            fixed = [float(v) for v in anchor.split(",")]
        except ValueError:
            fixed = []
        if len(fixed) != 2 or not all(math.isfinite(v) for v in fixed):
            raise HTTPException(400, messages.UserError("anchor: lat,lon", "reach_anchor").detail())
        if public:
            for ends in (points, fixed * 2):  # the line, then the point as a line of no length
                problem = await run_in_threadpool(profile_problem, os.path.join(runs_dir, run), ends, user.admin, True)
                if problem:
                    raise HTTPException(400, problem.detail())
        await run_in_threadpool(within_rate, "reach", user)
        answer = await quick("reach", {"run": run, "line": points, "anchor": fixed, "as": which}, user, request)
        return Response(patch_body(answer, "mask"), media_type="application/octet-stream")

    if public:
        @app.get("/runs/runs.js")
        def runs_js(request: Request):
            """The list of runs of the maps (their "Other runs"): the user's own and the demo runs (a
            visitor not signed in or not approved: the demo runs), and the flags of the map (FINDALINE_APP):
            profiles and measuring for everyone (a visitor's of a demo run computed as a share link's visitor's,
            run_or_link), favourite lines for signed-in, approved users only, the 3D view's button (view3d: every
            map of the public site, /view3d), with the page's keys (page_keys)."""
            user = visitor(request)
            listed = [rn._listed(r) for r in runs_of(user)]
            flags = {"profiles": True, "favourites": user is not None, "view3d": True, **page_keys}
            return Response(f"window.FINDALINE_RUNS = {json.dumps(listed, ensure_ascii=False)};\n"
                            f"window.FINDALINE_APP = {json.dumps(flags)};\n", media_type="text/javascript")

        @app.get("/runs/index.html")
        def runs_index():
            return RedirectResponse("/", 303)  # the app lists the runs

        # Share links: /s/<token>/map.html and its files, /s/<token>/view3d; the map's ../runs.js and ../_viewer/
        # land here
        @app.get("/s/runs.js")
        def share_runs_js():
            """No list of runs (FINDALINE_RUNS stays undefined: the map shows its own run only); profiles and
            measuring computed with the link's header and rates (run_or_link), no favourites; the page's keys
            (page_keys)."""
            flags = {"profiles": True, "favourites": False, **page_keys}
            return Response(f"window.FINDALINE_APP = {json.dumps(flags)};\n", media_type="text/javascript")

        @app.get("/s/index.html")
        def share_index():
            return RedirectResponse("/", 303)

        @app.get("/s/{share}/view3d", response_class=HTMLResponse)
        def share_view3d(run: str = Depends(link_run)):
            """The 3D view of a line of a share link's run (its run and line in the hash, as on /view3d): the
            user meta {"link": true} (no session, no CSRF token; the page sends the link's header), the keys and
            the ring as /view3d; 404 for a dead link. Before the mount of /s, which would take the path."""
            return VIEW3D_HTML.format(user=html.escape(json.dumps({"link": True})), keys=key_meta(esri_key),
                                      ring=ring_meta)

        @app.get("/privacy", response_class=HTMLResponse)
        def privacy():
            """What the site stores, why and for how long (no script)."""
            return privacy_page(public.contact, limits.keep_events_days, ring=view.ring)

        @app.get("/about", response_class=HTMLResponse)
        def about():
            """What the site is, and the data it uses with their licences and notices (no script)."""
            return about_page(public.contact, esri=esri_key is not None, ring=view.ring)

        app.mount("/s", RunFiles(runs_dir, run_of_link), name="shared")
    elif esri_key:
        @app.get("/runs/runs.js")
        def local_runs_js():
            """The runs folder's runs.js (runs.write_index) with the page's keys after it: a map from this
            server gets the satellite map, one opened from disk does not (the file holds no key)."""
            try:
                with open(os.path.join(runs_dir, "runs.js"), encoding="utf-8") as f:
                    listed = f.read()
            except FileNotFoundError:
                listed = ""
            return Response(listed + f"window.FINDALINE_APP = {json.dumps(page_keys)};\n",
                            media_type="text/javascript")

    app.mount("/app", StaticFiles(directory=APP_DIST), name="app")
    # Locally the runs folder as before; on the public site only the files of RUN_FILES of one's own runs
    app.mount("/runs", RunFiles(runs_dir, run_of_session) if public else StaticFiles(directory=runs_dir),
              name="runs")

    # Cached orthophoto tiles only (maps reach them as ../../cache/<folder>/wm256/..., also from share
    # links: /s/<token>/map.html). Open to anyone: copies of the tiles of public services, no user data
    @app.get("/cache/{path:path}")
    def ortho_tile(path: str):
        from fastapi.responses import FileResponse
        parts = path.split("/")
        full = os.path.normpath(os.path.join(cache_dir, *parts))
        if ("wm256" not in parts or not path.endswith(".jpg") or ".." in parts
                or not full.startswith(os.path.normpath(cache_dir) + os.sep) or not os.path.isfile(full)):
            raise HTTPException(404)
        return FileResponse(full, media_type="image/jpeg")

    return app


APP_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="findaline-token" content="{token}">
<meta name="findaline-user" content="{user}">
<meta name="findaline-contact" content="{contact}">{keys}
<title>Find-a-Line</title>
<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="/app/app.css">
</head><body><div id="app"></div>
<script src="/app/app.js"></script>
</body></html>
"""


# The coverage map's page: a shell for its bundle (coverage.js and .css: English or Polish, the theme of the
# app, preferences in the browser's localStorage only); data-site="public" adds the links of the public site
COVERAGE_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Data coverage · Find-a-Line</title>
<meta name="description" content="Where Find-a-Line has detailed elevation data for finding highlines.">
<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="/app/coverage.css">
</head><body class="cov-body"><div id="coverage" data-site="{site}"></div>
<noscript><p>The coverage map needs JavaScript.</p></noscript>
<script src="/app/coverage.js"></script>
</body></html>
"""


# The 3D view of a line (viewer/src/view3d): no token, the page only GETs; findaline-3d-ring is "off" or the
# tile URL template of the coarse ring of terrain around the patch, HTML-escaped (settings.ViewSettings)
VIEW3D_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="findaline-user" content="{user}">{keys}
<meta name="findaline-3d-ring" content="{ring}">
<title>Find-a-Line 3D</title>
<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="/app/view3d.css">
</head><body><div id="view3d" class="ui"></div>
<script src="/app/view3d.js"></script>
</body></html>
"""


def patch_body(answer: Dict, key: str = "heights") -> bytes:
    """The answer of /api/patch from the quick lane's {"meta", "heights"} (base64url without padding):
    uint32 little-endian N | N bytes of UTF-8 JSON meta | the deflated heights | the deflated kinds of
    the uncertain shore (meta "shore_bytes" of them, when the run fills the water), after checking
    their sha256 against the meta's (500 patch_damaged otherwise). The same for the trees of its
    canopy part and, with key "mask", for /api/reach's values (no shore)."""
    import base64
    import hashlib
    import struct
    try:
        meta, text = answer["meta"], answer[key]
        body = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        shore_bytes = int(meta.get("shore_bytes", 0))
        heights, shore = body[:len(body) - shore_bytes], body[len(body) - shore_bytes:]
        intact = hashlib.sha256(heights).hexdigest() == meta["sha256"] and (
            not shore_bytes or hashlib.sha256(shore).hexdigest() == meta.get("shore_sha256"))
        heights = body
    except (KeyError, TypeError, ValueError):
        intact = False
    if not intact:
        raise StarletteHTTPException(500, messages.UserError("the terrain of the 3D view arrived damaged",
                                                             "patch_damaged").detail())
    head = json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return struct.pack("<I", len(head)) + head + heights


def key_meta(esri_key: Optional[str]) -> str:
    """The app page's keys (settings.WebKeys) for its own maps, which load no runs.js before they draw
    (layers.ts esriKey): a meta element, or nothing without a key."""
    return f'\n<meta name="findaline-esri-key" content="{html.escape(esri_key)}">' if esri_key else ""


# The logo, the file the app's Logo bundles (viewer/src/ui/logo/logo.svg, copied to dist/ by the build; its
# colours are classes of ui.css), and the providers' marks of the sign-in buttons
with open(os.path.join(APP_DIST, "logo.svg"), encoding="utf-8") as _logo:
    LOGO_SVG = _logo.read().strip()
PROVIDER_SVG = {
    "github": '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 '
              '7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 '
              '0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 '
              '.27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 '
              '3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9'
              '.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 '
              '3.58-8 8-8Z"/></svg>',
    "google": '<svg viewBox="0 0 48 48" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 '
              '3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 '
              '9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 '
              '5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 '
              '28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 '
              '2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 '
              '1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>',
    "microsoft": '<svg viewBox="0 0 21 21" aria-hidden="true"><path fill="#f25022" d="M1 1h9v9H1z"/>'
                 '<path fill="#7fba00" d="M11 1h9v9h-9z"/><path fill="#00a4ef" d="M1 11h9v9H1z"/>'
                 '<path fill="#ffb900" d="M11 11h9v9h-9z"/></svg>',
}
def page_text(key: str, **params) -> str:
    """A text of the message catalogue (messages.text) for a server-rendered page, as HTML: the text's own &, < and >
    escaped (its quotes and apostrophes written as they are, as the pages always wrote them), then its parameters put
    in as given: markup (a link, a bold name) or values the caller escaped. `count` picks a plural form."""
    plain = {k: v for k, v in params.items() if k != "count"}
    form = messages.text(key, **({"count": params["count"]} if "count" in params else {}))
    return messages.render({key: html.escape(form, quote=False)}, key, **plain)


# The pages' footer (sign-in, privacy, about): built once, so the privacy page (its words the user's to approve, its
# code untouched) shows the same bytes as before its links' words moved into the catalogue
PAGE_FOOTER = ('<footer class="p-footer"><a href="/">Find-a-Line</a>'
               f'<a href="/coverage">{page_text("page.footer.coverage")}</a>'
               f'<a href="/privacy">{page_text("ui.app.privacy")}</a>'
               f'<a href="/about">{page_text("page.about.title")}</a></footer>')
# The sign-in, privacy and about pages of the public site: server-rendered, no script, no inline styles;
# the kit's look (viewer/src/ui/pages.css, in /app/app.css), the theme of the system; their texts from the catalogue
# (page.*), but the privacy page's
SIGNIN_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Find-a-Line</title>
<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="/app/app.css">
</head><body class="ui p-body"><main class="p-page p-signin">
<header class="p-brand"><h1 class="u-logo">{logo}<span class="u-sr">Find-a-Line</span></h1>
<p class="p-lead">{lead}</p>{total}
<p class="u-small"><a href="/coverage">{coverage}</a></p></header>
{body}
{footer}
</main></body></html>
"""

PAGE_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Find-a-Line</title>
<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="/app/app.css">
</head><body class="ui p-body"><main class="p-page p-doc">
<header class="p-brand"><a class="u-logo" href="/">{logo}<span class="u-sr">Find-a-Line</span></a></header>
<article class="p-card p-prose"><h1 class="u-h u-xl">{title}</h1>
{body}
</article>
{footer}
</main></body></html>
"""


def privacy_page(contact: str, keep_events_days: Optional[float], ring: bool = False) -> str:
    """What the public site stores, why and for how long (facts of accounts.py, jobs.py, audit.py);
    `ring`: the 3D view loads the terrain around its patch from Mapterhorn (settings.ViewSettings)."""
    import jobs as jb
    e = html.escape
    events = f"after {keep_events_days:g} days" if keep_events_days else "never automatically"
    items = [
        ("Your account", "The sign-in provider (GitHub, Google or Microsoft), its user id for you and your display name there, "
         "whether an administrator approved or blocked the account or lifted its limits, when it was made and when "
         "you last signed in, and the country of your browser's time zone (only the country, e.g. PL), for "
         "statistics of where users come from; shown in your account menu. No e-mail address, no password. Why: to "
         "sign you in and to give you your searches. Kept as long as the account exists."),
        ("Sessions", f"A random token in a cookie (__Host-findaline); the site stores only its SHA-256 hash, with a "
         f"token against cross-site requests and when it was made and last used. A session ends when you sign out, "
         f"after {ac.SESSION_DAYS} days, or after {ac.IDLE_DAYS} days without a visit, and is then deleted. "
         f"Signing in uses a second, signed cookie for at most {ac.OAUTH_SECONDS // 60} minutes, and leaves a third "
         f"one ({WELCOME_COOKIE}, no data) for at most {WELCOME_SECONDS // 60} minutes, which only tells the page to "
         f"show its notice once."),
        ("Searches", f"What you search (the place, the drawn or loaded area, the options), its area in km², its "
         f"outline and the country it lies in, its title and status (with the reason when it failed), and its "
         f"messages and progress. "
         f"Why: to run the search and show it to you. The messages are deleted {events} after the search ended; the "
         f"search itself is kept: in your list until you remove it (a cancelled search) or delete its run, then "
         f"marked removed with the time. A removed search still counts toward your searches of the day, the area "
         f"searched and the site's statistics, and administrators can still see it. Your totals of searched area are "
         f"counted from these."),
        ("Runs", "The results of your searches (lines, maps, parameters, the place's name from OpenStreetMap or the "
         "name you give) and their size. Kept until you delete them in Runs. A share link is stored as a SHA-256 hash only; it can be "
         "renewed or revoked. A file made for a download is kept on the server until it is fetched, for one hour "
         "at most."),
        ("Favourite lines", f"The lines you mark as favourites on a map: the run, the line's anchors and its values "
         f"(length, clearances, heights, angles, prominence), when you marked it and its folder; at most "
         f"{jb.FAVOURITES_MAX}. Why: to list them for you. Kept until you unmark them, delete their folder or the "
         f"run is deleted."),
        ("Folders of favourites", f"The names you give them, which folder each is in and when you made it; at most "
         f"{jb.FOLDERS_MAX}. Kept until you delete them (with what is in them)."),
        ("Rigs", f"The rigs you save for your searches: the name you give each and its values (no-fall zone, A-frame "
         f"height, leash fall space, pretension, webbing stretch and weight, athlete mass); at most {jb.RIGS_MAX}. "
         f"Why: to fill your searches with them. Kept until you delete them."),
        ("Problem reports", "What you write in Report a problem, its kind and when you sent it, with the page, the "
         "run and line it was sent from, the size of the window and your browser's identification (its User-Agent: "
         "browser, version, system). Why: to find and fix what goes wrong. Read by the administrators; kept until "
         "an administrator deletes it (ask the contact below to have yours deleted)."),
        ("Quotas", f"How many km² your searches covered (counted as pixels at their resolution), how many MB they "
         f"downloaded and how many uncached Nominatim requests they made, with the time; deleted after {2 * jb.DAY / 86400:g} days. Request rates are counted in memory only."),
        ("Audit log", f"Sign-ins and sign-ups, approvals and blocks, searches started, cancelled and removed, "
         f"share links made, renewed and revoked, runs renamed (not their names) and deleted, exports of a run's "
         f"lines made (CSV or GeoJSON: the "
         f"format, not the content), the demo flag, favourite lines marked, unmarked and moved, "
         f"folders of favourites made, changed and deleted (not their names), rigs saved, changed and deleted (not "
         f"their names or values), changes of your account's country, problem reports sent (not their "
         f"text), other "
         f"administrators' actions and refusals by a "
         f"limit: the time, the action, the user id and what it concerned. Why: to find abuse and mistakes. "
         f"Deleted after {AUDIT_DAYS} days."),
        ("Server logs", "Messages of the application and errors of the web server, without IP addresses; they may "
         "name the place of a search. Why: to find faults. Deleted after 30 days; Docker's own copy is overwritten "
         "once it reaches 50 MB."),
        ("IP addresses", "The application stores none. The reverse proxy in front of it may log requests with "
         "their addresses to protect the site (its operator's configuration); sign-in requests are counted per "
         "address in memory only."),
        # The project's data server (deploy/mirror; docs/mirror-hosting/spec.md, section 7: the user's approved text,
        # word for word; its log's privacy text is docs/data.md's and the server's landing page's)
        ("Elevation data from the project's data server", "The elevation data of some regions come from a data "
         "server run by the project. This site's server asks it for them; your browser and your address never "
         "reach it."),
    ]
    facts = [
        "Administrators can see every search and open every run, also private ones (to run the site and to "
        "help).",
        "A demo run, marked by an administrator, is open to everyone. The cached orthophoto tiles (copies of "
        "public services' images, no user data) are open to everyone.",
        "Searches ask public services from the server: Nominatim and Overpass (OpenStreetMap) and the services "
        "of the elevation data, with the places of the search, not who you are. Maps in your browser and the 3D "
        "view of a line load background tiles and imagery (OpenStreetMap, OpenTopoMap, Esri, orthophoto services) "
        "directly: those services see your IP address. The 3D view's terrain comes from this site; it is computed "
        "for the view and not stored.",
    ] + ([
        "When the 3D view shows the terrain around its patch, your browser loads it from Mapterhorn "
        "(tiles.mapterhorn.com), which logs each request with its IP address, referrer and browser for up to 30 "
        "days.",
    ] if ring else []) + [
        "No third-party analytics, no advertising, no tracking cookies. The operator keeps statistics of the site's "
        "operation without personal data (counts, sums and times, e.g. km² searched per day or users per country, or "
        "the number of searches per area of about 25 km) without a time limit.",
    ]
    body = ["<p>What this site stores about you, why, and for how long.</p><dl class='p-facts'>"]
    body += [f"<dt>{e(name)}</dt><dd>{e(text)}</dd>" for name, text in items]
    body.append("</dl><ul>" + "".join(f"<li>{e(text)}</li>" for text in facts) + "</ul>")
    body.append(f"<p>Questions, or to have your account and data deleted: {e(contact)}.</p>")
    return PAGE_HTML.format(title="Privacy", body="\n".join(body), logo=LOGO_SVG, footer=PAGE_FOOTER)


# The satellite map of ArcGIS Location Platform (with the operator's key: settings.WebKeys), its
# attribution as the map shows it (viewer/src/layers.ts ESRI_SOURCE) and the sentence of its terms
ESRI_TERMS_URL = "https://www.esri.com/content/dam/esrisites/en-us/media/legal/platform/platform-legal.pdf"
ESRI_SOURCE = "Source: Esri, Vantor, Earthstar Geographics, and the GIS User Community"


def esri_terms() -> str:
    """The sentence of the about page on the satellite map (approved wording: page.about.esri_terms), its link
    escaped."""
    e = html.escape
    link = f"<a href='{e(ESRI_TERMS_URL)}'>{e(ESRI_TERMS_URL)}</a>"
    return f"<p>{page_text('page.about.esri_terms', link=link)}</p>"


# The terrain around the 3D view's patch (settings.ViewSettings.ring): Mapterhorn's attribution page
MAPTERHORN_ATTRIBUTION = "https://mapterhorn.com/attribution"


def about_page(contact: str, esri: bool = False, ring: bool = False) -> str:
    """What the site is, and the credits and licences of its data (sources.SOURCES, plus OpenStreetMap);
    `esri`: the satellite map is offered (a key is set), with its attribution and terms; `ring`: the 3D
    view shows the terrain around its patch from Mapterhorn (settings.ViewSettings), with its credit."""
    import sources as src
    e = html.escape

    def link(text: str, url: str) -> str:
        return f"<a href='{e(url)}'>{e(text)}</a>" if url.startswith("https://") else e(text)
    credits = {}
    for source in src.SOURCES.values():
        # a stack's members each with its own credit (usa: the 1 m DEM's and OPR's)
        for credit in source.credits + tuple(member.credit for layer in (source.nmt, source.nmpt) if layer is not None
                                             for member in src.members_of(layer) if member.credit is not None):
            credits.setdefault(credit.data, credit)
    credits.setdefault(src.WATER_MASK_CREDIT.data, src.WATER_MASK_CREDIT)
    t = page_text
    # a year of the run (sources.YEAR) reads as such: no run here
    rows = [f"<li><b>{e(c.data)}</b>: {e(src.dated(c.attribution, src.YEAR_TEXT))}. "
            f"{t('page.about.licence', licence=link(c.licence, c.url))}"
            + (f" <span class='u-small'>{e(src.dated(c.notice, src.YEAR_TEXT))}</span>" if c.notice else "") + "</li>"
            for c in credits.values()]
    # an orthophoto's attribution is a link where its terms ask for one (OrthoService.attribution_url)
    orthos = {s.ortho.name: link(src.dated(s.ortho.attribution, src.YEAR_TEXT), s.ortho.attribution_url or "")
              for s in src.SOURCES.values() if s.ortho is not None}
    contributors = f"<a href='https://www.openstreetmap.org/copyright'>{t('page.about.osm_contributors')}</a>"
    fixthemap = f"<a href='{e(src.credit.OSM_FIXTHEMAP)}'>openstreetmap.org/fixthemap</a>"
    mapterhorn = f"<a href='{e(MAPTERHORN_ATTRIBUTION)}'>mapterhorn.com/attribution</a>"
    licences = f"<a href='/app/{THIRD_PARTY_LICENCES}'>{THIRD_PARTY_LICENCES}</a>"
    coverage = f"<a href='/coverage'>{t('page.about.coverage_link')}</a>"
    body = [
        f"<p>{t('page.about.lead')}</p>",
        f"<h2>{t('page.about.elevation')}</h2><p>{t('page.about.coverage', link=coverage)}</p><ul>"
        + "".join(rows) + "</ul>",
        f"<p>{e(src.credit.PROCESSED_NOTE)}</p>",
        f"<p>{t('page.about.ring', link=mapterhorn)}</p>" if ring else "",
        f"<h2>OpenStreetMap</h2><p>{t('page.about.osm', contributors=contributors, fixthemap=fixthemap)}</p>",
        f"<h2>{t('page.about.orthos')}</h2><ul>"
        + "".join(f"<li>{e(name)}: {attribution}</li>" for name, attribution in orthos.items())
        + f"<li>{t('page.about.osm_tiles')}</li><li>OpenTopoMap: © OpenTopoMap (CC-BY-SA)</li>"
        + (f"<li>Esri World Imagery: <a href='https://www.esri.com'>Powered by Esri</a>. {e(ESRI_SOURCE)}</li>"
           if esri else "") + "</ul>",
        esri_terms() if esri else "",
        f"<p>{t('page.about.fabdem')}</p>",
        f"<h2>{t('page.about.software')}</h2><p>{t('page.about.libraries', link=licences)}</p>",
        f"<p>{t('page.about.contact', contact=e(contact))}</p>",
    ]
    return PAGE_HTML.format(title=t("page.about.title"), body="\n".join(body), logo=LOGO_SVG, footer=PAGE_FOOTER)


# The kit's drawn arrow after "Open map" (viewer/src/ui/icons.tsx ICONS.next, its class u-ic: ui.css): static markup
# without a style attribute, which the pages' CSP (style-src 'self') allows
NEXT_ICON = '<svg class="u-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>'


def demo_list(demos: List[Dict]) -> str:
    """The demo runs of the anonymous page: links to their maps (read-only)."""
    import runs as rn
    from urllib.parse import quote
    e = html.escape
    if not demos:
        return ""

    def counted(key: str, n) -> str:
        # a summary's count (an int, as search.save_run writes it) picks the plural form; a number written as text
        # counts as that number, a null as none; any other value keeps the "other" form with the value as it is,
        # never the bare key
        try:
            n = n if isinstance(n, (int, float)) and not isinstance(n, bool) else float(0 if n is None else n)
        except (TypeError, ValueError):
            return page_text(f"{key}_other", count=n)
        return page_text(key, count=n)

    items = []
    for run in demos:
        summary = run.get("summary") or {}
        spots, lines = summary.get("spots", 0), summary.get("lines", 0)
        counts = f"{counted('page.examples.spots', spots)} · {counted('page.examples.lines', lines)}"
        inner = (f"<b>{e(run.get('name') or run['id'])}</b><span class='u-small'>{counts}</span>"
                 f"<span class='u-small'>{e(rn.params_summary(run))}</span>")
        items.append(f"<li><a class='p-ex' href='/runs/{e(quote(run['id'], safe=''))}/map.html'>{inner}"
                     f"<span class='p-open'>{page_text('page.examples.open')}{NEXT_ICON}</span></a></li>"
                     if run.get("has_map") else f"<li><div class='p-ex'>{inner}</div></li>")
    return (f"<section class='p-examples'><h2 class='u-h'>{page_text('page.examples.title')}</h2><ul class='p-cards'>"
            + "".join(items) + "</ul></section>")


def thousands(value: float) -> str:
    """A whole number with commas between its thousands (48,300), as the app writes numbers."""
    return f"{round(value):,}"


def area_total(total: Optional[Tuple[float, int]]) -> str:
    """The sign-in page's line of everyone's searched area ("48,300 km² searched in 1,234 searches"), or
    nothing before the first finished search."""
    km2, searches = total or (0.0, 0)
    if not searches:
        return ""
    words = page_text("page.signin.total", count=searches, km2=thousands(km2), searches=thousands(searches))
    return f"<p class='u-small'>{words}</p>"


def signin_page(providers: List[str], user=None, csrf: Optional[str] = None, note: str = "",
                demos: Optional[List[Dict]] = None, total: Optional[Tuple[float, int]] = None,
                signup: str = "approval") -> str:
    """The page of the public site for a visitor not signed in, or whose account is not approved
    (pending or blocked): sign-in links, or the account's state and signing out; the demo runs
    (their maps, read-only); `total`: (km², searches) of everyone (area_total); `signup`
    (FINDALINE_SIGNUP) picks the note under the sign-in links: with `open` it does not say a new
    account waits for an administrator. No script, and nothing that changes state but signing out."""
    e, t = html.escape, page_text
    card = [f"<p class='p-error' role='alert'>{e(note)}</p>"] if note else []
    if user is None:
        card.append(f"<h2 class='u-h'>{t('page.signin.title')}</h2><div class='p-providers'>" + "".join(
            f"<a class='p-provider p-{p}' href='/login/{p}'>{PROVIDER_SVG.get(p, '')}"
            f"{t('page.signin.with', provider=ac.NAMES[p])}</a>" for p in providers) + "</div>")
        note_key = "page.signin.note_open" if signup == "open" else "page.signin.note"
        card.append(f"<p class='u-small'>{t(note_key)}</p>")
    else:
        state = "page.signin.pending" if user.status == "pending" else "page.signin.blocked"
        card.append(f"<p>{t(state, name=f'<b>{e(user.name)}</b>', provider=e(ac.NAMES.get(user.provider, user.provider)))}"
                    "</p>")
        card.append(f"<form method='post' action='/logout'><input type='hidden' name='csrf' value='{e(csrf or '')}'>"
                    f"<button class='u-btn' type='submit'>{t('ui.app.sign_out')}</button></form>")
    parts = ["<section class='p-card'>" + "\n".join(card) + "</section>", demo_list(demos or [])]
    return SIGNIN_HTML.format(body="\n".join(parts), logo=LOGO_SVG, footer=PAGE_FOOTER, total=area_total(total),
                              lead=t("page.signin.lead"), coverage=t("page.signin.coverage"))


class EventHub:
    """The one poller of the events of a web process: while at least one event stream is open, a
    task reads the new events of all jobs with their owners (Jobs.owned_events) and whether a worker
    runs (Jobs.worker_alive) once every TICK, and hands each stream the events its user may see
    (`whose`: a user's id, None for everyone's) and the liveness when it changes, so hundreds of open
    pages cost two queries per TICK, not two each. A stream catches up by itself from its start to
    the position the hub had when it subscribed (Jobs.events(until=)); everything after comes from
    the hub, so nothing is missed or sent twice. The task stops with the last stream (or `stop`)."""

    def __init__(self, jobs: Jobs):
        self.jobs = jobs
        self.listeners: Dict[asyncio.Queue, Optional[int]] = {}
        self.seq: Optional[int] = None   # the last event handed out
        self.alive: Optional[bool] = None
        self.task: Optional[asyncio.Task] = None
        self.ready: Optional[asyncio.Event] = None
        self.polls = 0  # reads of the events (tests, measurements)

    async def subscribe(self, whose: Optional[int]) -> Tuple[asyncio.Queue, int, bool]:
        """A queue of (events, alive) for a stream of `whose`, the position from which the hub hands
        out events (the stream catches up to it by itself) and the current liveness."""
        queue: asyncio.Queue = asyncio.Queue()
        self.listeners[queue] = whose
        if self.task is None:
            self.seq, self.alive, self.ready = None, None, asyncio.Event()
            self.task = asyncio.create_task(self._run())
        try:
            await self.ready.wait()
        except BaseException:
            self.unsubscribe(queue)
            raise
        return queue, self.seq, self.alive

    def unsubscribe(self, queue: asyncio.Queue):
        self.listeners.pop(queue, None)
        if not self.listeners:
            self.stop()

    def stop(self):
        """Stop the poller (the last stream closed, or the server stops)."""
        task, self.task = self.task, None
        if task is not None:
            task.cancel()

    def _start(self) -> Tuple[int, bool]:
        return self.jobs.last_seq(), self.jobs.worker_alive()

    def _look(self, seq: int) -> Tuple[List[Tuple[Optional[int], Dict]], bool]:
        found: List[Tuple[Optional[int], Dict]] = []
        while True:  # all of them, in reads of EVENTS_LIMIT
            batch = self.jobs.owned_events(seq)
            found += batch
            if len(batch) < EVENTS_LIMIT:
                return found, self.jobs.worker_alive()
            seq = batch[-1][1]["seq"]

    def _hand_out(self, found: List[Tuple[Optional[int], Dict]], alive: bool):
        """No await in here: a stream subscribed before gets all of it, one subscribed after none."""
        if found:
            self.seq = found[-1][1]["seq"]
        changed, self.alive = alive != self.alive, alive
        by_owner: Dict[Optional[int], List[Dict]] = {}
        for owner, event in found:
            by_owner.setdefault(owner, []).append(event)
        everything = [event for _, event in found]
        for queue, whose in self.listeners.items():
            mine = everything if whose is None else by_owner.get(whose, [])
            if mine or changed:
                queue.put_nowait((mine, alive))

    async def _run(self):
        from fastapi.concurrency import run_in_threadpool
        me = asyncio.current_task()
        try:
            while self.seq is None and self.task is me:
                try:
                    self.seq, self.alive = await run_in_threadpool(self._start)
                except Exception:  # the database busy for a moment: the streams wait
                    print("event poller:", traceback.format_exc(), file=sys.stderr)
                    await asyncio.sleep(TICK)
            self.ready.set()
            while self.task is me:
                await asyncio.sleep(TICK)
                try:
                    found, alive = await run_in_threadpool(self._look, self.seq)
                except Exception:
                    print("event poller:", traceback.format_exc(), file=sys.stderr)
                    continue
                self.polls += 1
                if self.task is me:
                    self._hand_out(found, alive)
        finally:
            if self.task is me:
                self.task = None


async def _disconnect(receive):
    """Wait until the client of a request goes away (its body, if any, is read already)."""
    while (await receive())["type"] != "http.disconnect":
        pass


def client_key(address: str) -> str:
    """The key of a client's address for the rates of sign-ins: an IPv6 address by its /64 (one
    connection usually has a whole /64), anything else as it is."""
    import ipaddress
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:
        return str(ip.ipv4_mapped) if ip.ipv4_mapped else str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def is_loopback(host: str) -> bool:
    import ipaddress
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: List[str], open_path: str = "/") -> int:
    """`findaline.py web`; open_path: the page the browser opens (`findaline.py view`: a run's result,
    "/#run=<id>")."""
    import argparse
    parser = argparse.ArgumentParser(prog="findaline.py web", description="Find-a-Line in the browser.")
    parser.add_argument("--port", type=int, default=PORT,
                        help=f"port (default {PORT}; 0: a free port the app binds itself and names in its first "
                             f"line; --metrics-port 0 still means no metrics)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to listen on (default 127.0.0.1); other than a loopback address only "
                             "with --public")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--data-dir", help="data folder (default: FINDALINE_DATA or the folder of the scripts)")
    parser.add_argument("--no-worker", action="store_true",
                        help="do not run the worker in this process; `findaline.py worker` runs the searches")
    parser.add_argument("--public", action="store_true",
                        help="the public site behind a reverse proxy: needs FINDALINE_PUBLIC_URL, "
                             "FINDALINE_TRUSTED_PROXY, FINDALINE_CONTACT, FINDALINE_SESSION_SECRET and a sign-in "
                             "provider (FINDALINE_GITHUB_CLIENT_ID/_SECRET, FINDALINE_GOOGLE_CLIENT_ID/_SECRET, "
                             "FINDALINE_MICROSOFT_CLIENT_ID/_SECRET); implies --no-worker and --no-browser "
                             "(the worker runs as `findaline.py worker --public`)")
    parser.add_argument("--metrics-port", type=int,
                        help=f"port of the Prometheus metrics (metrics.py; aggregates only), served by a thread of "
                             f"this process: with --public on all addresses of the container, default "
                             f"{METRICS_PORT} (0: none); locally on 127.0.0.1, none unless given")
    args = parser.parse_args(argv)
    if not args.public and not is_loopback(args.host):
        parser.error("--host other than a loopback address needs --public (the local app has no sign-in)")
    import uvicorn
    public = PublicSettings.load() if args.public else None
    accounts = AccountSettings.load() if args.public else None
    data = cache.data_dir(args.data_dir)
    cache.check_layout(os.path.join(data, "cache"))
    port, sock = args.port, None
    if port == 0:  # a free port, bound here and held to the server's stop: known before the app, printed after the bind
        sock = free_socket(args.host)
        port = sock.getsockname()[1]
    app = create_app(data, port=port, start_scheduler=not args.no_worker, public=public, accounts=accounts,
                     warm_up=warm_up_wanted())
    metrics_port = args.metrics_port if args.metrics_port is not None else (METRICS_PORT if public else 0)
    if metrics_port:
        import metrics
        # In the container on every address (compose publishes it on the host's loopback only, never
        # behind nginx); locally on the loopback
        metrics.serve(metrics_port, "0.0.0.0" if public else "127.0.0.1", data, app.state.limits,
                      accounts_dir=(accounts.accounts_dir or data) if accounts else None,
                      quick_answers=app.state.quick_answers, routes=app.state.route_counts,
                      event_streams=lambda: len(app.state.hub.listeners))
        print(f"Metrics on port {metrics_port} (/metrics)")
    server = {"host": args.host, "port": port, "log_level": "warning", "server_header": False,
              "timeout_graceful_shutdown": GRACEFUL_SECONDS, "timeout_keep_alive": KEEP_ALIVE_SECONDS}
    if public:
        # The client's address and scheme from the X-Forwarded-* headers of the proxy only; a cap
        # on connections (each open page holds one for its event stream)
        server.update(proxy_headers=True, forwarded_allow_ips=public.trusted_proxy,
                      limit_concurrency=public.concurrency)
        print(f"Find-a-Line (public) serves {public.public_url} on {args.host}:{port}; the worker runs "
              f"separately (findaline.py worker --public)", flush=True)
    else:
        server["proxy_headers"] = False  # no proxy in front of the local app
        url = f"http://127.0.0.1:{port}{open_path}"
        print(f"Find-a-Line is running at {url} (close this window or press Ctrl+C to stop it)", flush=True)
        if not args.no_browser:
            threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    if sock is None:
        uvicorn.run(app, **server)
        return 0
    served = uvicorn.Server(uvicorn.Config(app, **server))
    try:  # as uvicorn.run, on the socket bound above
        served.run(sockets=[sock])
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
    if not served.started:
        sys.exit(3)  # uvicorn's STARTUP_FAILURE, as uvicorn.run ends then
    return 0


def free_socket(host: str):
    """A socket bound to a free port of `host` (port 0) and not yet listening, for `web --port 0`: uvicorn serves it
    (`sockets=`), so the port is held from its pick to the server's stop; on Windows exclusive (no other bind of the
    port, SO_REUSEADDR or not). tools/held_port.py's `bound_socket` is the tests' copy."""
    import socket
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, 0))
    except BaseException:
        sock.close()
        raise
    return sock
