"""Which source a search uses (--source auto: the country of the centre)."""

import os
from typing import Dict, List, Optional, Tuple

import rasterio as rio
import requests

import messages
import osm

from .source import MIN_RESOLUTION, Source
from .layers.files import FileLayer
from .readers.tilebases import mirror_url
from .catalogue import HELD_SOURCES, SOURCES

# Rough boxes used when the country cannot be looked up (offline): the sources' own
# (Source.offline), in the order of SOURCES; the first box holding a point wins. A box of a
# region (gb-wls) gives its country here and the region to region_codes
OFFLINE_BOXES = [box for source in SOURCES.values() for box in source.offline]
# The zoom of Nominatim's reverse lookup whose answer names the regions of a point: 8 (county)
# gives ISO3166-2-lvl4 (GB-WLS, DE-NI) and, where there is one, lvl6 (IT-BZ: its lvl4 is IT-32),
# also in mountains, forests and on a coast; 5 (state) gives lvl4 only (tried 2026-11-01:
# tests/data/recorded/nominatim/)
REGION_ZOOM = 8
# The public site's worker (jobs.run_phase, run_quick set it): auto never chooses a source of HELD_SOURCES; a named
# one (the form offers them to administrators only: web.admin_sources) is used as anywhere
PUBLIC_SITE = False


def _country_of(code: str) -> str:
    """The country of an offline box's code: gb of gb-wls."""
    return code.split("-")[0]


def country_code(lat: float, lon: float, cache_dir: str) -> Optional[str]:
    """ISO country code of a point (OpenStreetMap), or a rough guess when offline."""
    try:
        code = osm.reverse(lat, lon, cache_dir, zoom=3).get("address", {}).get("country_code")
        if code:
            return code.lower()
    except (requests.RequestException, ValueError):
        pass
    for code, (s, n, w, e) in OFFLINE_BOXES:
        if s <= lat <= n and w <= lon <= e:
            return _country_of(code)
    return None


def region_codes(lat: float, lon: float, cache_dir: str, country: str) -> Tuple[str, ...]:
    """ISO 3166-2 codes (lower case) of the regions of a country holding a point (OpenStreetMap:
    every level Nominatim names, gb-wls; it-32 and it-bz), or a rough guess when offline: the
    first region box of the country holding it; () if none. Asked only where a source has regions."""
    try:
        address = osm.reverse(lat, lon, cache_dir, zoom=REGION_ZOOM).get("address", {})
        codes = tuple(value.lower() for key, value in sorted(address.items())
                      if key.startswith("ISO3166-2-lvl") and isinstance(value, str)
                      and value.lower().startswith(country + "-"))
        if codes:
            return codes
    except (requests.RequestException, ValueError):  # also a user's quota (jobs.QuotaExceeded)
        pass
    for code, (s, n, w, e) in OFFLINE_BOXES:
        if code != _country_of(code) and _country_of(code) == country and s <= lat <= n and w <= lon <= e:
            return (code,)
    return ()


class Reason(str):
    """choose_source's reason (a str, as every caller reads it) with what the search does beside it: `warning`, a
    messages.Note plan_search emits as kind "warning" (the form, a job, the command line), or None; `notes`, the
    coded notes stored with the run for its result ([{"code", "params"}]: search.Plan.source_notes, drawn from
    ui.result.<code>), or []."""
    warning: Optional[messages.Note] = None
    notes: List[Dict] = []

    def __new__(cls, text: str, warning: Optional[messages.Note] = None, notes: Optional[List[Dict]] = None):
        reason = super().__new__(cls, text)
        reason.warning, reason.notes = warning, list(notes or [])
        return reason


def choose_source(name: str, lat: float, lon: float, cache_dir: str, elevation_file: Optional[str] = None,
                  surface_file: Optional[str] = None, reach: bool = False,
                  shape=None) -> Tuple[Source, str]:
    """The source to use and why. reach: also ask whether the servers of a source answer now
    (source_unreachable: the project's data server), a request; only the first planning of a search, an
    estimate (and a country run's main process, itself) do: docs/mirror-hosting/spec.md C.3. A source that does
    not answer is then unavailable: auto takes the next source of the place, a named one is an error.
    shape (a shapely geometry in lon/lat): the search's own circle or area (plan_search's area.shape_wgs84()), which
    a source with data_in_extent asks instead of 2 km around the centre (wave B-3); None: 2 km, as before."""
    if elevation_file or name == "files":
        if not elevation_file:
            raise ValueError("--source files needs --elevation-file")
        # File names only: the description goes into the run's files (runs.js, lines.geojson, ATTRIBUTION.txt)
        source = Source(id="files", name="local files", description=f"local files: {os.path.basename(elevation_file)}"
                        + (f", {os.path.basename(surface_file)}" if surface_file else ""),
                        nmt=FileLayer("Terrain file", elevation_file),
                        nmpt=FileLayer("Surface file", surface_file) if surface_file else None)
        with rio.open(elevation_file) as src:
            if src.crs is not None and src.crs.is_projected and src.crs.linear_units in ("metre", "meter"):
                source.crs = src.crs.to_string()
                # The grid is in the file's CRS: put its edges on the file's pixel edges
                source.grid_origin = (src.transform.c % abs(src.res[0]), src.transform.f % abs(src.res[1]))
        native = source.nmt.native_res
        source.default_resolution = float(round(native)) if native >= 5 else max(MIN_RESOLUTION, round(native, 1))
        return source, "--elevation-file given"
    mirror_url()  # FINDALINE_MIRROR_URL neither an address nor off: refused at every search's start (ValueError)
    if name != "auto":
        why = _cannot_use(SOURCES[name], reach)
        if why:
            raise ValueError(why)
        return SOURCES[name], f"--source {name}"
    code = country_code(lat, lon, cache_dir)
    found = [s for s in SOURCES.values() if code and code in s.countries and s.covers(lat, lon)]
    # A second lookup only for a country with regional sources: nothing changes for the others
    regions = region_codes(lat, lon, cache_dir, code) if any(s.regions for s in found) else ()
    # A region's source wins over its country's (sorted is stable: otherwise the order of SOURCES)
    found = sorted((s for s in found if not s.regions or set(s.regions) & set(regions)), key=lambda s: not s.regions)
    if found:
        source = found[0]
        where = next((r for r in regions if r in source.regions), code).upper()
        why = _held(source) or _cannot_use(source, reach)
        if why:  # e.g. our own Slovak tiles without a copy set up: the next source of the place (Valle d'Aosta's
            # without its mirror: TINITALY, the country's), else europe
            after = next((s for s in found[1:] if not _held(s) and not _cannot_use(s, reach)), SOURCES["europe"])
            return after, f"the centre is in {where}, but {why}"
        if source.instead_without_data:
            # a source with data_in_extent (alaska) asks the search's own circle or area, every other one 2 km
            # around the centre
            within = shape if source.data_in_extent else None
            near, part = _near(source, lat, lon, cache_dir, within)
            if near is False:
                where_not = "near it" if within is None else "in the search's area"
                return (SOURCES[source.instead_without_data],
                        f"the centre is in {where}, but {source.id} has no terrain data {where_not}")
            if near is None and part:  # a survey near the place cannot be measured today (wave B-3)
                # the measurement's short cause, once, on the reason line (the command line, a job's log)
                cause = f" ({part.cause})" if getattr(part, "cause", None) else ""
                survey = str(part)
                cached_near = getattr(source.nmt, "cached_near", None)  # a stack's: the cache's folders, no request
                # "Cached lidar keeps lidar": the measure is this call's (within: the search's own circle or area,
                # the user's answer of 2026-12-02; without it 2 km around the centre), the one place it is chosen
                if cached_near and (cached_near(lat, lon, cache_dir) if within is None else
                                    cached_near(lat, lon, cache_dir, shape=within)):
                    # the result's note only (the user's answer 3 of 2026-12-02; no text for the form or a warning)
                    return source, Reason(f"the centre is in {where}; {source.id}'s lidar survey {survey} could not be "
                                          f"read today{cause}, so the lidar blocks already in the cache are used",
                                          notes=[{"code": "lidar_survey_not_read_cached", "params": {"survey": survey}}])
                # none cached in the search's area (or within 2 km): the radar model, with the user's warning for the form, a job and the
                # command line (Reason.warning: plan_search shows it)
                return (SOURCES[source.instead_without_data],
                        Reason(f"the centre is in {where}, but {source.id}'s lidar survey {survey} could not be read "
                               f"today{cause}",
                               messages.Note(messages.text("error.lidar_survey_not_read", survey=survey),
                                             "lidar_survey_not_read", survey=survey),
                               notes=[{"code": "lidar_survey_not_read", "params": {"survey": survey}}]))
            if near is None and source.stop_when_not_known:  # the user's "Stop with a message"
                raise messages.UserError.web(source.stop_when_not_known)
        return source, f"the centre is in {where}"
    return SOURCES["europe"], f"no national source for {code.upper() if code else 'this place'}"


def _near(source: Source, lat: float, lon: float, cache_dir: str,
          shape=None) -> Tuple[Optional[bool], Optional[str]]:
    """Whether the source's terrain has data near a point, or with shape reaching into the search's area (None: not
    known) and, for a source that stops when it is not known (stop_when_not_known), beside a None the part its layer
    could not read today (has_data_near_why: a stack's); every other source asks has_data_near as before, and keeps
    itself on None."""
    why = getattr(source.nmt, "has_data_near_why", None) if source.stop_when_not_known else None
    if why:
        return why(lat, lon, cache_dir) if shape is None else why(lat, lon, cache_dir, shape=shape)
    near = (source.nmt.has_data_near(lat, lon, cache_dir) if shape is None else
            source.nmt.has_data_near(lat, lon, cache_dir, shape=shape))
    return near, None


def source_unavailable(source: Source) -> Optional[str]:
    """Why a source cannot be used here, or None."""
    for layer in (source.nmt, source.nmpt):
        why = layer.unavailable() if layer else None
        if why:
            return why
    return None


def source_unreachable(source: Source) -> Optional[str]:
    """Why the servers of a source do not answer now (its layers' reach: the project's data server's start
    check), or None. A request: asked only where a caller passes reach=True (choose_source) and by a country
    run's main process and the probe."""
    for layer in (source.nmt, source.nmpt):
        why = layer.reach() if layer else None
        if why:
            return why
    return None


def _held(source: Source) -> Optional[str]:
    """Why auto does not choose a source on the public site (HELD_SOURCES), or None."""
    return f"{source.id} is not offered on this site yet" if PUBLIC_SITE and source.id in HELD_SOURCES else None


def _cannot_use(source: Source, reach: bool) -> Optional[str]:
    """source_unavailable, then with reach source_unreachable."""
    return source_unavailable(source) or (source_unreachable(source) if reach else None)
