"""
Settings and limits of the web app, from environment variables (pydantic-settings).

- Limits: each field is read from FINDALINE_LIMIT_<NAME> (e.g. FINDALINE_LIMIT_COMPUTE_SECONDS=7200).
  Nothing set means no limit: the local app (start.bat, `findaline.py web`) runs as before.
  The public site (Limits.load(public=True)) starts from the values of PUBLIC instead (time
  limits too), each overridable the same way (`none`: no limit). The fields: time limits of the worker
  (jobs.Scheduler) and its slots (jobs computed and downloaded at once; 1 and 1 unless set, also
  on the public site), how long its housekeeping keeps old events, and limits on the values
  of a request (check_request, also the min/max of the form: web.schema), the cost of a
  search, the quotas and request rates of a user, and the safeguards of the server. Users
  without limits and administrators (accounts.User.limited) get None instead of a Limits
  for the request values, the search, the quotas and the rates; the safeguards (queue_max,
  free_disk_gb_min) and the time limits of the worker apply to everyone.
- PublicSettings: what the public site needs (`findaline.py web --public`, `worker --public`):
  FINDALINE_PUBLIC_URL, FINDALINE_TRUSTED_PROXY, FINDALINE_CONTACT, also read from Docker
  secrets (/run/secrets/findaline_<name>) when that folder exists.
- AccountSettings: the sign-in of the public site (`web --public` only; accounts.py):
  FINDALINE_SESSION_SECRET, FINDALINE_GITHUB_CLIENT_ID / _SECRET, FINDALINE_GOOGLE_CLIENT_ID /
  _SECRET, FINDALINE_MICROSOFT_CLIENT_ID / _SECRET, FINDALINE_ADMINS, FINDALINE_SIGNUP, FINDALINE_ACCOUNTS_DIR; secrets from the same
  Docker secrets folder (file names as the variables, in any case). A provider without its
  client id and secret is not offered.
- ServiceKeys: keys, tokens and accounts of data services (OPENTOPOGRAPHY_API_KEY,
  DATAFORDELER_API_KEY, ...), from the environment or a Docker secret of the same name, read when
  needed (service_key); params.SearchParams.opentopo_key defaults to the OpenTopography key. A
  layer naming keys it needs is unavailable without them (sources.Layer.keys); redact masks their
  values in messages.
- WebKeys: keys the web process hands to the browser (ESRI_API_KEY: the satellite map of ArcGIS
  Location Platform, restricted to the site's address by its referrer), from the environment or a
  Docker secret of the same name given to the web service only (web_key); none: no such layer.
- ViewSettings: the 3D view of a line (FINDALINE_3D_RING: its coarse ring of terrain from
  FINDALINE_3D_RING_URL, off by default), from the environment only, read once by web.create_app.
"""

import ipaddress
import os
from typing import Dict, List, Literal, Optional, Tuple
from urllib.parse import quote, quote_plus, urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

import messages
from messages import UserError

SECRETS_DIR = "/run/secrets"  # Docker secrets
# The limits of the public site (--public) unless FINDALINE_LIMIT_<NAME> says otherwise
PUBLIC = {
    "download_seconds": 3600, "compute_seconds": 7200, "osm_seconds": 7200, "quick_seconds": 120,
    # the shared memory budget of the compute slots (jobs.Scheduler, with more than one slot): sized from the
    # worker's memory measured on the public site's server and in the worker's container shape on the development
    # PC (docs/performance.md, "The worker's shared memory budget"); the user's choice of 2026-12-13 (1.0 GB and
    # 125 B from 2026-12-01)
    "memory_fixed_gb": 3.0, "memory_pixel_bytes": 45,
    # max_length_max: lines to 3000 m, for circles and areas alike (docs/performance.md, "The public site's
    # `max_length_max`": in a tiled area the tiles' overlap grows with it), the user's choice of 2026-12-14 (2000
    # before)
    "buffer_max": 500, "max_length_max": 3000, "prominence_span_max": 1000, "drop_radius_max": 1000,
    "slope_threshold_min": 30, "group_distance_min_res": 2, "ortho_detail_max": 50,
    "end_zone_max": 5, "anchor_lift_max": 2,
    # the downloads are the site's to decide: the data source, water and gaps, the orthophoto, the cache
    "not_allowed": ["update", "threads", "tile_size", "source", "water", "shore_buffer", "fill_gaps", "coastline",
                    "ortho", "ortho_detail"],
    "radius_max": 3500, "resolution_max": 30,
    # area_km2_max: a compact area of 200 km² at 1 m is a compute slot's search (docs/performance.md, "The public
    # site's `area_km2_max`"); a circle stays one grid of at most grid_mpx_max, so radius_max stays; the user's
    # choice of 2026-12-14 (100 from 2026-11-30)
    "region_km2_max": 2500, "area_km2_max": 200, "bbox_km_max": 75, "grid_mpx_max": 64, "tiles_max": 300,
    # box_mpx_max: step 1 of a tiled search holds and writes the whole box; the island of Malta's coast at 1 m, a box
    # of 532 Mpx, ran to its end on the development PC at a search's share of two compute slots (docs/performance.md,
    # "The public site's `box_mpx_max`"), the user's choice of 2026-12-14 (500 from 2026-12-09, 190 from 2026-12-01)
    "box_mpx_max": 550,
    # steep ground at 1 m holds 4 to 9 million anchors in one tile, which 3 million refused at any size; a tile of
    # 4.3 million ran with 3.3 GB of its own memory (docs/performance.md, "The public site's `anchors_max`"), the
    # user's choice of 2026-11-29
    "anchors_max": 6_000_000,
    # lines_max: the memory a kept line takes (search.LINE_BYTES, 1 000 B since 2026-12-09), a search of 2.81
    # million kept lines in the worker's shape and a phone that opens 3 million (docs/performance.md, "The public
    # site's `lines_max`"), the user's choice of 2026-12-09 (1.5 million before)
    "lines_max": 3_000_000, "download_mb_max": 3000, "ortho_minutes": 10,
    # the daily quotas raised on 2026-11-30 (the user's choice): no count of searches a day (job_rate still
    # applies), 2500 Mpx (was 250), 50000 MB (was 10000), 200 Nominatim requests (was 50)
    "jobs_active_max": 2, "mpx_day_max": 2500, "runs_gb_max": 5, "nominatim_day_max": 200,
    "download_mb_day_max": 50000,
    "estimate_rate": "20/minute;300/hour", "profile_rate": "30/minute;500/hour", "job_rate": "10/minute;60/hour",
    "place_rate": "10/minute;100/hour", "report_rate": "3/minute;20/day", "time_zone_rate": "5/minute;20/day",
    "patch_rate": "10/minute;120/hour", "reach_rate": "12/minute;200/hour", "export_rate": "4/minute;30/hour",
    # the highline layer's requests: above what a person sends (browsing 38-57 a minute, brisk panning or clicking
    # bars up to 182: docs/performance.md, "The layer's requests per user"), the user's choice of 2026-11-29
    "layer_rate": "240/minute;3000/hour",
    # the two favourites lists together (the user's choice of 2026-12-16)
    "favourites_rate": "60/minute;600/hour",
    # the changes of favourites, folders, rigs, share links and run names, one budget (the user's choice of 2026-12-16)
    "edit_rate": "120/minute;1200/hour",
    # a share link's, all its visitors together: a user's values (the user's choice of 2026-11-26)
    "link_profile_rate": "30/minute;500/hour", "link_patch_rate": "10/minute;120/hour",
    "link_reach_rate": "12/minute;200/hour",
    "queue_max": 50,
    # free_disk_gb_min: the upper bound of a search's work folder (search.estimate_search) at box_mpx_max is under 30
    # GB for every source (up to 29.4 GB at 550 Mpx; 26.8 at 500); the guard compares the free space, not the folder a
    # search will write (docs/performance.md, "The public site's `box_mpx_max`"), the user's choice of 2026-12-09 (20
    # before)
    "free_disk_gb_min": 30,
}
# Limits on request values: field of Limits -> (parameter of SearchParams, "min" or "max")
BOUNDS = {"buffer_max": ("buffer", "max"), "max_length_max": ("max_length", "max"),
          "prominence_span_max": ("prominence_span", "max"), "drop_radius_max": ("drop_radius", "max"),
          "slope_threshold_min": ("slope_threshold", "min"), "ortho_detail_max": ("ortho_detail", "max"),
          "radius_max": ("radius", "max"), "resolution_max": ("resolution", "max"),
          "end_zone_max": ("end_zone", "max"), "anchor_lift_max": ("anchor_lift", "max")}


class Limits(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FINDALINE_LIMIT_", extra="ignore", env_parse_none_str="none")

    download_seconds: Optional[float] = Field(
        None, gt=0, description="time limit of the download phase of a job (its processes are killed, the "
                                "job fails with \"time limit\")")
    compute_seconds: Optional[float] = Field(
        None, gt=0, description="time limit of the computing phase of a job")
    osm_seconds: Optional[float] = Field(
        None, gt=0, description="time limit of a job that downloads or updates an OpenStreetMap extract (not "
                                "the download phase's)")
    quick_seconds: Optional[float] = Field(
        None, gt=0, description="time limit of an estimate or a profile (the quick lane's process is killed "
                                "and started again)")
    keep_events_days: Optional[float] = Field(
        90, gt=0, description="days the events (messages, progress) of a finished job are kept; the job "
                              "itself stays in the queue")
    # The worker's slots (jobs.Scheduler), for everyone: 1 and 1 also on the public site unless set
    compute_slots: int = Field(
        1, ge=1, description="jobs the worker computes at once; with more than one, each search gets an equal "
                             "share of the memory free at the worker's start (search.slot_memory) for its tiles "
                             "and lines, instead of the memory free when it starts")
    download_slots: int = Field(1, ge=1, description="jobs the worker downloads the data of at once")
    # The shared memory budget of the compute slots (jobs.Scheduler, Jobs.claim): with more than one compute slot
    # and both set, a computing search starts only when what it reserves fits beside what the searches this
    # worker computes reserve, within the memory the slots share (search.compute_room); a search alone always starts
    memory_fixed_gb: Optional[float] = Field(
        None, ge=0, description="memory a computing search reserves whatever its size, GB (with memory_pixel_bytes "
                                "and more than one compute slot; the public site's value is measured)")
    memory_pixel_bytes: Optional[float] = Field(
        None, ge=0, description="memory a computing search reserves per pixel of its whole grid (an area's bounding "
                                "box with its margin), bytes (with memory_fixed_gb and more than one compute slot; "
                                "the public site's value is measured)")

    # Values of a request (web.check_request; the form gets them as min/max)
    buffer_max: Optional[float] = Field(None, gt=0, description="largest --buffer, m")
    max_length_max: Optional[float] = Field(None, gt=0, description="largest --max-length, m")
    prominence_span_max: Optional[float] = Field(None, gt=0, description="largest --prominence-span, m")
    drop_radius_max: Optional[float] = Field(None, gt=0, description="largest --drop-radius, m")
    slope_threshold_min: Optional[float] = Field(None, ge=0, description="smallest --slope-threshold, degrees")
    group_distance_min_res: Optional[float] = Field(
        None, ge=0, description="smallest --group-distance, in multiples of the resolution")
    ortho_detail_max: Optional[int] = Field(None, ge=0, description="largest --ortho-detail")
    radius_max: Optional[float] = Field(None, gt=0, description="largest --radius, m")
    resolution_max: Optional[float] = Field(
        None, gt=0, description="largest --resolution, m (also the data's own, when none is given)")
    end_zone_max: Optional[float] = Field(None, ge=0, description="largest --end-zone (the no-fall zone at the ends), m")
    anchor_lift_max: Optional[float] = Field(None, ge=0, description="largest --anchor-lift (the A-frames' height), m")
    not_allowed: List[str] = Field(
        default_factory=list, description="parameters the web may not set (\"threads\"), or values of them "
                                          "(\"ortho=always\"); a JSON list")

    # The cost of a search (search.plan_search, check_estimate, _lines; refused before the work)
    region_km2_max: Optional[float] = Field(
        None, gt=0, description="largest bounding box of a --within box or of a named OSM area (osm:<name>, "
                                "from Nominatim), km²; checked before OSM is asked for coastline or cliffs in it")
    area_km2_max: Optional[float] = Field(
        None, gt=0, description="largest search area (--area, drawn, or a circle: π × --radius²), km²")
    bbox_km_max: Optional[float] = Field(
        None, gt=0, description="longest side of the bounding box (WGS84) of a search, km: of its area, and of its "
                                "grid with the margin; checked before any service is asked for data in it (sheet "
                                "indexes and Overpass are asked per 0.25° tile of the box)")
    grid_mpx_max: Optional[float] = Field(
        None, gt=0, description="most pixels of a grid (a circle) or of a tile of an area with its overlap, millions "
                                "(about 50 bytes of memory each); tiles are made smaller to fit")
    tiles_max: Optional[int] = Field(None, gt=0, description="most tiles over the bounding box of an area")
    box_mpx_max: Optional[float] = Field(
        None, gt=0, description="most pixels of the whole grid of an area's search with its margin, millions: the "
                                "area's bounding box at the search's resolution, empty parts too (step 1 of a tiled "
                                "search holds and writes that grid); checked before the tiles")
    anchors_max: Optional[int] = Field(None, gt=0, description="most anchors of a grid or a tile")
    lines_max: Optional[int] = Field(None, gt=0, description="most lines of a search (all its tiles)")
    lines_early_stop: bool = Field(
        True, description="stop checking the pairs found as soon as the valid lines so far exceed lines_max or no "
                          "longer fit into the memory (the search is refused anyway), after an estimate of the "
                          "lines from a sample before the pairs refused those far over them; false: neither, "
                          "refused after all of them are checked, with their exact number")
    download_mb_max: Optional[float] = Field(None, gt=0, description="largest download of a search, MB (its estimate)")
    ortho_minutes: Optional[float] = Field(
        None, ge=0, description="orthophoto tiles of a run that would take longer to download than this many "
                                "minutes are not cached: the map loads them online (--ortho auto)")

    # Quotas of a user (web.py, jobs.py); users without limits and administrators have none
    jobs_active_max: Optional[int] = Field(None, gt=0, description="searches of a user waiting or running at once")
    jobs_day_max: Optional[int] = Field(None, gt=0, description="searches a user may start in 24 hours")
    mpx_day_max: Optional[float] = Field(
        None, gt=0, description="millions of pixels of the search areas of a user in 24 hours: km² / resolution², "
                                "so 1 km² at 1 m is 1, at 5 m 0.04 (what a search's computing costs follows its pixels; "
                                "counted by the worker, which knows the area of osm: and coast/cliffs searches and the "
                                "resolution; circles count too)")
    km2_day_max: Optional[float] = Field(
        None, gt=0, description="km² of the search areas of a user in 24 hours, whatever their resolution (counted by "
                                "the worker, which knows the area of osm: and coast/cliffs searches; circles count too)")
    download_mb_day_max: Optional[float] = Field(
        None, gt=0, description="MB a user's searches may download in 24 hours: the estimate of each search (the "
                                "tiles not cached yet), counted when its download starts")
    runs_gb_max: Optional[float] = Field(
        None, gt=0, description="GB of a user's saved runs; no new search above it (runs can be deleted in Runs)")
    nominatim_day_max: Optional[int] = Field(
        None, gt=0, description="requests to Nominatim not answered from its cache (osm:<name> areas, run names, "
                                "countries, place lookups) of a user's searches, estimates, profiles and lookups in 24 hours")
    estimate_rate: Optional[str] = Field(
        None, description="estimates a user may ask for, in the notation of the limits library "
                          "(\"20/minute;300/hour\")")
    profile_rate: Optional[str] = Field(None, description="profiles a user may ask for, the same notation")
    patch_rate: Optional[str] = Field(None, description="terrain patches of the 3D view a user may ask for, the "
                                                         "same notation")
    reach_rate: Optional[str] = Field(None, description="reaches of an anchor in the 3D view (where the other anchor "
                                                         "may stand) a user may ask for, the same notation")
    place_rate: Optional[str] = Field(None, description="place lookups (the place box) a user may ask for, the "
                                                         "same notation")
    export_rate: Optional[str] = Field(None, description="downloads of a run's lines as CSV or GeoJSON (each made "
                                                          "for its download) a user may ask for, the same notation")
    report_rate: Optional[str] = Field(None, description="problem reports a user may send, the same notation")
    time_zone_rate: Optional[str] = Field(
        None, description="time zones a user's app may send (the country of the account), the same notation")
    job_rate: Optional[str] = Field(
        None, description="requests to start a search a user may send (refused ones too), the same notation")
    layer_rate: Optional[str] = Field(
        None, description="requests of the highline layer (its cells, charts, outlines and the search of a cell) a "
                          "user may send, the same notation")
    favourites_rate: Optional[str] = Field(
        None, description="requests for a user's favourite lines (the list of all of them and a run's) a user may "
                          "send, the same notation")
    edit_rate: Optional[str] = Field(
        None, description="changes a user may send: favourites marked, unmarked or moved, folders made, changed or "
                          "deleted, rigs saved, changed or deleted, share links made or revoked, runs renamed; one "
                          "budget for all of them, the same notation")
    # A share link's rates: every visitor of the link together, whoever is signed in (web.LinkVisitor)
    link_profile_rate: Optional[str] = Field(
        None, description="profiles (and measured lines) the visitors of one share link may ask for together, the "
                          "same notation")
    link_patch_rate: Optional[str] = Field(
        None, description="terrain patches of the 3D view (and its trees) the visitors of one share link may ask for "
                          "together, the same notation")
    link_reach_rate: Optional[str] = Field(
        None, description="reaches of an anchor in the 3D view the visitors of one share link may ask for together, "
                          "the same notation")
    # Safeguards of the server, for everyone (also users without limits and administrators)
    queue_max: Optional[int] = Field(None, gt=0, description="searches waiting or running on the site at once")
    free_disk_gb_min: Optional[float] = Field(
        None, ge=0, description="no new searches while the disk of the data folder has less free space, GB; "
                                "checked again before a search downloads and before it computes")

    @field_validator("estimate_rate", "profile_rate", "patch_rate", "reach_rate", "place_rate", "export_rate",
                     "report_rate", "time_zone_rate", "job_rate", "layer_rate", "favourites_rate", "edit_rate",
                     "link_profile_rate", "link_patch_rate", "link_reach_rate")
    @classmethod
    def check_rate(cls, value: Optional[str]) -> Optional[str]:
        if value is not None:
            from limits import parse_many
            parse_many(value)  # ValueError if it is not "N/unit;..."
        return value

    @classmethod
    def load(cls, public: bool = False) -> "Limits":
        """The limits from FINDALINE_LIMIT_*; for the public site those not set there are PUBLIC's."""
        env = cls()
        return cls(**{**(PUBLIC if public else {}), **env.model_dump(include=env.model_fields_set)})

    def phase_seconds(self, phase: str, osm: bool = False) -> Optional[float]:
        """The time limit of a phase of a job ("download" or "compute"); osm: of a job of an OSM extract."""
        if osm:
            return self.osm_seconds
        return {"download": self.download_seconds, "compute": self.compute_seconds}[phase]

    def reservation(self) -> Optional[Tuple[float, float]]:
        """What a computing search reserves of the compute slots' shared memory: (bytes whatever its size, bytes
        per pixel of its whole grid); None, no shared budget (today's claim): one compute slot, or either value
        unset."""
        if self.compute_slots <= 1 or self.memory_fixed_gb is None or self.memory_pixel_bytes is None:
            return None
        return self.memory_fixed_gb * 1e9, float(self.memory_pixel_bytes)

    def allows(self, name: str, value=None) -> bool:
        """Whether the web may set a parameter (to a value)."""
        return name not in self.not_allowed and (value is None or f"{name}={value}" not in self.not_allowed)

    def bounds(self, name: str, resolution: float = 1.0) -> Tuple[Optional[float], Optional[float]]:
        """(smallest, largest) value of a parameter (None: no limit); --group-distance at the given
        resolution (the finest one when it is not known yet)."""
        low = high = None
        for field, (param, side) in BOUNDS.items():
            value = getattr(self, field)
            if param == name and value is not None:
                low, high = (value, high) if side == "min" else (low, value)
        if name == "group_distance" and self.group_distance_min_res is not None:
            low = self.group_distance_min_res * resolution
        return low, high

    def check_request(self, params: Dict):
        """Refuse the fields and values of a request the web may not set (ValueError naming each),
        before the parameters are validated: the names, and the values as the request spells them
        (a choice is one exact text). The bounds are checked on the validated values (check_params)."""
        problems = []
        for name, value in params.items():
            if value is not None and not self.allows(name, value):
                problems.append(_not_allowed(self, name, value))
        _refuse(problems)

    def check_params(self, p, resolution: Optional[float] = None, allowed: bool = True,
                     min_resolution: float = 1.0):
        """Refuse validated parameters (params.SearchParams) over the limits (ValueError naming each):
        the bounds of BOUNDS on the values pydantic read (so no spelling of a number skips them) and,
        with `allowed`, the fields and values the web may not set (the worker checks the bounds only:
        it sets some of those fields itself). `resolution`: the search's (by default the request's,
        or the finest, min_resolution), for --resolution and --group-distance."""
        problems = []
        if allowed:
            for name in type(p).model_fields:
                value = getattr(p, name)
                if name in p.model_fields_set and value is not None and not self.allows(name, value):
                    problems.append(_not_allowed(self, name, value))
        resolution = resolution if resolution is not None else p.resolution
        res = max(resolution, min_resolution) if resolution is not None else min_resolution
        for name in dict.fromkeys(param for param, _ in BOUNDS.values()) | {"group_distance": None}:
            value = resolution if name == "resolution" else getattr(p, name)
            if value is None:
                continue
            problems += self.outside(name, value, res)
        _refuse(problems)

    def outside(self, name: str, value: float, resolution: float = 1.0) -> List[UserError]:
        """The bounds of a parameter that `value` breaks (UserError "name: at least/at most X on this site",
        codes "at_least", "at_most" with the bound and its unit)."""
        low, high = self.bounds(name, resolution)
        problems = []
        if low is not None and value < low:
            problems.append(UserError(f"{name}: at least {low:g} on this site", "at_least", field=name,
                                      min=messages.quantity(name, low)))
        if high is not None and value > high:
            problems.append(UserError(f"{name}: at most {high:g} on this site", "at_most", field=name,
                                      max=messages.quantity(name, high)))
        return problems


def _not_allowed(limits: "Limits", name: str, value) -> UserError:
    """A field (or one value of it) the web may not set."""
    if not limits.allows(name):
        return UserError(f"{name}: not allowed on this site", "not_allowed", field=name)
    return UserError(f"{name}={value}: not allowed on this site", "not_allowed_value", field=name,
                     value=messages.text(f"choice.{name}.{value}") if f"choice.{name}.{value}" in
                     messages.catalogue() else str(value))


def _refuse(problems: List[UserError]):
    """Raise the problems as one UserError: the command line's text names each, the web's the first
    (its code and parameters)."""
    if problems:
        first = problems[0]
        raise UserError("; ".join(map(str, problems)), first.code, **first.params)


class PublicSettings(BaseSettings):
    """The settings of the public site; `--public` refuses to start without them."""
    model_config = SettingsConfigDict(env_prefix="FINDALINE_", extra="ignore")

    public_url: str = Field(description="address of the site, https://... (http:// only on localhost, for tests); "
                                        "also sent in the User-Agent of the worker's requests")
    trusted_proxy: str = Field(description="address of the reverse proxy (nginx) whose X-Forwarded-* headers "
                                           "are trusted: IP addresses or networks, comma-separated")
    contact: str = Field(description="e-mail or URL of the operator, sent in the User-Agent of the requests to "
                                     "Nominatim, Overpass and the data services")
    concurrency: int = Field(400, gt=0, description="connections and requests the server handles at once (open "
                                                    "event streams count); more are answered with 503")

    @field_validator("public_url")
    @classmethod
    def check_url(cls, value: str) -> str:
        parts = urlsplit(value)
        local = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")
        if not parts.hostname or (parts.scheme != "https" and not local):
            raise ValueError("https://<host> expected (http:// only on localhost, for tests)")
        if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
            raise ValueError("the address of the site only: https://<host>[:port]")
        return f"{parts.scheme}://{parts.netloc.lower()}"

    @field_validator("trusted_proxy")
    @classmethod
    def check_proxy(cls, value: str) -> str:
        items = [item.strip() for item in value.split(",") if item.strip()]
        if not items:
            raise ValueError("the address of the reverse proxy is needed")
        for item in items:
            ipaddress.ip_network(item, strict=False)  # no "*": not every client may set X-Forwarded-For
        return ",".join(items)

    @field_validator("contact")
    @classmethod
    def check_contact(cls, value: str) -> str:
        value = value.strip()
        if not value or not all(" " <= c <= "~" for c in value):
            raise ValueError("printable ASCII expected (it goes into a header)")
        return value

    @property
    def origin(self) -> str:
        """scheme://host[:port] of the site, what browsers send as Origin."""
        return self.public_url

    @property
    def host(self) -> str:
        """The host name of the site (the Host header without the port)."""
        return urlsplit(self.public_url).hostname

    @classmethod
    def load(cls, secrets_dir: str = SECRETS_DIR) -> "PublicSettings":
        """From the environment and, when the folder exists, Docker secrets (no warning without
        it); SystemExit naming what is missing or wrong (`--public` does not start then)."""
        from pydantic import ValidationError
        try:
            return cls(_secrets_dir=secrets_dir if os.path.isdir(secrets_dir) else None)
        except ValidationError as e:
            raise SystemExit("--public needs these settings (environment or Docker secrets):\n"
                             + describe_error(e, "FINDALINE_"))


PROVIDERS = ("github", "google", "microsoft")  # the sign-in providers (accounts.CLIENTS)


class AccountSettings(BaseSettings):
    """The sign-in of the public site (`findaline.py web --public`); the worker does not need them."""
    model_config = SettingsConfigDict(env_prefix="FINDALINE_", extra="ignore")

    session_secret: SecretStr = Field(
        description="random secret (at least 32 characters) signing the short-lived cookie of a sign-in in "
                    "progress (OAuth state, nonce and PKCE verifier)")
    github_client_id: Optional[str] = Field(None, description="client id of the GitHub OAuth app")
    github_client_secret: Optional[SecretStr] = Field(None, description="client secret of the GitHub OAuth app")
    google_client_id: Optional[str] = Field(None, description="client id of the Google OAuth client")
    google_client_secret: Optional[SecretStr] = Field(None, description="client secret of the Google OAuth client")
    microsoft_client_id: Optional[str] = Field(
        None, description="application (client) id of the Microsoft Entra app (personal accounts)")
    microsoft_client_secret: Optional[SecretStr] = Field(
        None, description="client secret of the Microsoft Entra app")
    admins: str = Field("", description="administrators as <provider>:<id>, comma-separated (github:12345 with "
                                        "the numeric GitHub user id, google:<sub>, microsoft:<sub>); the first one "
                                        "owns the runs "
                                        "from before the public mode")
    accounts_dir: Optional[str] = Field(
        None, description="folder of accounts.sqlite (default: the data folder); only the web process opens it, so "
                          "it may live outside the volume the worker writes")
    signup: Literal["approval", "open", "closed"] = Field(
        "approval", description="new accounts: approval (they wait for an administrator), open (approved at "
                                "once) or closed (only the administrators can sign in)")
    layer: Literal["users", "admins"] = Field(
        "users", description="who may open the highline layer: users (every approved user) or admins (the "
                             "administrators only)")

    @field_validator("session_secret")
    @classmethod
    def check_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value().strip()
        if len(secret) < 32:
            raise ValueError("at least 32 random characters (python -c \"import secrets; "
                             "print(secrets.token_urlsafe(32))\")")
        return SecretStr(secret)

    @field_validator("admins")
    @classmethod
    def check_admins(cls, value: str) -> str:
        items = [item.strip() for item in value.split(",") if item.strip()]
        for item in items:
            provider, _, subject = item.partition(":")
            if provider not in PROVIDERS or not subject:
                raise ValueError(f"{item!r}: <provider>:<id> expected, the provider one of {', '.join(PROVIDERS)}")
        return ",".join(items)

    @property
    def admin_ids(self) -> List[Tuple[str, str]]:
        """The administrators as (provider, id), in the order given."""
        return [tuple(item.split(":", 1)) for item in self.admins.split(",") if item]

    def client(self, provider: str) -> Optional[Tuple[str, str]]:
        """(client id, client secret) of a provider; None when it is not configured (not offered)."""
        client_id, secret = getattr(self, f"{provider}_client_id"), getattr(self, f"{provider}_client_secret")
        if not client_id or not client_id.strip() or not secret or not secret.get_secret_value().strip():
            return None
        return client_id.strip(), secret.get_secret_value().strip()

    @property
    def providers(self) -> List[str]:
        """The providers offered (those with a client id and secret)."""
        return [p for p in PROVIDERS if self.client(p)]

    @classmethod
    def load(cls, secrets_dir: str = SECRETS_DIR) -> "AccountSettings":
        """Like PublicSettings.load; also refuses to start without any provider."""
        from pydantic import ValidationError
        try:
            settings = cls(_secrets_dir=secrets_dir if os.path.isdir(secrets_dir) else None)
        except ValidationError as e:
            raise SystemExit("--public needs these settings (environment or Docker secrets):\n"
                             + describe_error(e, "FINDALINE_"))
        if not settings.providers:
            raise SystemExit("--public needs a sign-in provider: " + ", or ".join(
                f"FINDALINE_{p.upper()}_CLIENT_ID and FINDALINE_{p.upper()}_CLIENT_SECRET" for p in PROVIDERS))
        return settings


class ServiceKeys(BaseSettings):
    """Keys, tokens and accounts of data services: from the environment (the field's name in upper
    case, e.g. DATAFORDELER_API_KEY) or a Docker secret of the same name in lower case
    (/run/secrets/datafordeler_api_key; compose gives them to the worker only). The environment
    wins over the secret, as for the other settings; an empty value means none. Read when a layer
    needs one (service_key), never kept: the web process imports the catalogue too and holds none."""
    model_config = SettingsConfigDict(extra="ignore")

    opentopography_api_key: Optional[SecretStr] = Field(
        None, description="OpenTopography API key for --source nasadem (OPENTOPOGRAPHY_API_KEY)")
    datafordeler_api_key: Optional[SecretStr] = Field(
        None, description="Datafordeler API key for --source denmark (DATAFORDELER_API_KEY)")
    lantmateriet_user: Optional[SecretStr] = Field(
        None, description="Lantmäteriet account for --source sweden (LANTMATERIET_USER)")
    lantmateriet_password: Optional[SecretStr] = Field(
        None, description="Lantmäteriet account's password for --source sweden (LANTMATERIET_PASSWORD)")
    nls_api_key: Optional[SecretStr] = Field(
        None, description="NLS (Maanmittauslaitos) API key for Finland's orthophoto (NLS_API_KEY)")

    @classmethod
    def load(cls, secrets_dir: Optional[str] = None) -> "ServiceKeys":
        secrets_dir = secrets_dir or SECRETS_DIR
        return cls(_secrets_dir=secrets_dir if os.path.isdir(secrets_dir) else None)


SECRET_MASK = "***"
_handed_out: set = set()  # the values service_key gave in this process, for redact; never written anywhere


class WebKeys(BaseSettings):
    """Keys the web process puts into the page (window.FINDALINE_APP of runs.js, the app page's meta), for
    services the browser asks itself: from the environment (the field's name in upper case) or a Docker
    secret of the same name in lower case, which compose gives to the web service only. Such a key is no
    secret to the browser (its service restricts it to the site's address by the Referer), but it is
    never written to a file: not into a run, the viewer's bundle or a log. An empty value means none."""
    model_config = SettingsConfigDict(extra="ignore")

    esri_api_key: Optional[SecretStr] = Field(
        None, description="ArcGIS Location Platform API key of the satellite map, Esri World Imagery (ESRI_API_KEY)")

    @classmethod
    def load(cls, secrets_dir: Optional[str] = None) -> "WebKeys":
        secrets_dir = secrets_dir or SECRETS_DIR
        return cls(_secrets_dir=secrets_dir if os.path.isdir(secrets_dir) else None)


class ViewSettings(BaseSettings):
    """The 3D view of a line (/view3d): its coarse ring of terrain around the patch, which the browser
    loads itself from a tile server of Terrarium-encoded elevation in Web Mercator. Off by default: the
    ring's server is someone else's (Mapterhorn), asked only once its maintainer agrees. From the
    environment only (FINDALINE_3D_RING, FINDALINE_3D_RING_URL), read once by web.create_app."""
    model_config = SettingsConfigDict(env_prefix="FINDALINE_3D_", extra="ignore")

    ring: bool = Field(False, description="the 3D view shows the terrain around its patch, from ring_url "
                                          "(FINDALINE_3D_RING: on/off)")
    ring_url: str = Field("https://tiles.mapterhorn.com/{z}/{x}/{y}.webp",
                          description="the ring's tile URL template with {z}, {x} and {y} (https; http only to "
                                      "127.0.0.1 or localhost)")

    @field_validator("ring_url")
    @classmethod
    def check_ring_url(cls, value: str) -> str:
        value = value.strip()
        parts = urlsplit(value)
        local = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")
        if not parts.hostname or (parts.scheme != "https" and not local) or parts.username or parts.password:
            raise ValueError("https://<host>/... expected (http:// only to 127.0.0.1 or localhost)")
        if not all(f"{{{name}}}" in value for name in "zxy"):
            raise ValueError("the template needs {z}, {x} and {y}")
        if not all(" " < c <= "~" and c not in "\"'<>\\`" for c in value):
            raise ValueError("a URL expected: printable ASCII without spaces, quotes or <>")
        return value

    @property
    def ring_origin(self) -> str:
        """scheme://host[:port] of the ring's tiles (what the 3D page's connect-src allows)."""
        parts = urlsplit(self.ring_url)
        return f"{parts.scheme}://{parts.netloc.lower()}"

    @classmethod
    def load(cls) -> "ViewSettings":
        """From the environment; SystemExit naming what is wrong (the app does not start then)."""
        from pydantic import ValidationError
        try:
            return cls()
        except ValidationError as e:
            raise SystemExit("the settings of the 3D view (FINDALINE_3D_RING, FINDALINE_3D_RING_URL) are wrong:\n"
                             + "\n".join(f"  FINDALINE_3D_{str(error['loc'][0]).upper()}: {error['msg']}"
                                         for error in e.errors()))


def _read_key(keys, name: str, secrets_dir: Optional[str]) -> Optional[str]:
    """A key of the settings class `keys` (its field name), read now; None when not set or empty."""
    if name not in keys.model_fields:
        raise KeyError(f"no such key: {name}")
    key = getattr(keys.load(secrets_dir), name)
    return (key.get_secret_value().strip() or None) if key else None


def web_key(name: str, secrets_dir: Optional[str] = None) -> Optional[str]:
    """A key of WebKeys (its field name) from the environment or its Docker secret, read now; None when
    not set or empty. KeyError for a name that is no field."""
    return _read_key(WebKeys, name, secrets_dir)


def service_key(name: str, secrets_dir: Optional[str] = None) -> Optional[str]:
    """A key of ServiceKeys (its field name) from the environment or its Docker secret, read now;
    None when not set or empty. KeyError for a name that is no field."""
    value = _read_key(ServiceKeys, name, secrets_dir)
    if value:
        _handed_out.add(value)
    return value


def key_setting(name: str) -> str:
    """Where a key is set, for messages: the environment variable and the Docker secret."""
    return f"{name.upper()} (or the Docker secret {name})"


def missing_keys(names) -> Optional[str]:
    """What is missing of the keys names (field names of ServiceKeys), or None when all are set."""
    missing = [n for n in names if not service_key(n)]
    if not missing:
        return None
    return "not set: " + ", ".join(key_setting(n) for n in missing)


def opentopography_key(secrets_dir: Optional[str] = None) -> Optional[str]:
    """The OpenTopography API key (environment or Docker secret); None when not set or empty."""
    return service_key("opentopography_api_key", secrets_dir)


def redact(text: str) -> str:
    """text with the values of the service keys (those set now, and those service_key gave in this
    process) replaced by SECRET_MASK, also URL-encoded: for every message that could name a request
    with a key in its query (requests' errors, a server echoing it), so a key never reaches an
    error, the cache's index, a job's events or a log. Values shorter than 4 characters are left
    alone (they would mask ordinary text and protect nothing)."""
    if not text:
        return text
    values = set(_handed_out)
    try:
        keys = ServiceKeys.load()
        values |= {v.get_secret_value().strip() for v in (getattr(keys, n) for n in ServiceKeys.model_fields) if v}
    except Exception:  # a broken secret file must not hide the message itself
        pass
    for value in sorted((v for v in values if len(v) >= 4), key=len, reverse=True):
        for form in {value, quote(value, safe=""), quote_plus(value)}:
            text = text.replace(form, SECRET_MASK)
    return text


def describe_error(error, prefix: str) -> str:
    """The missing or wrong settings of a pydantic ValidationError, one per line."""
    lines = []
    for e in error.errors():
        name = prefix + "_".join(map(str, e["loc"])).upper()
        lines.append(f"{name}: {'missing' if e['type'] == 'missing' else e['msg']}")
    return "\n".join(lines)
