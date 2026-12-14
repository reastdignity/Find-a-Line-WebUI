"""
Search parameters: one schema for the command line and (later) the web API and the
browser form. Every field carries its help text, its group and, where needed, CLI
details; the argparse options of findaline.py are generated from it.

- SearchParams: what a search computes and saves (validated as a whole).
- CliOptions: what only the command line has (data folder, prompts, matplotlib window).
Fields marked cli_only (file paths, the API key) must not come from the web; web_only
fields (a drawn geometry) are set by the web app's server, not by its form or the CLI.
"""

import argparse
import math
import os
import typing
import unicodedata
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator, model_validator
from pydantic_core import PydanticUndefined

import settings
import sources as src
from messages import UserError

GROUPS = {
    "centre": "where to search: a circle around --point (possibly several times), --lat/--lon or "
              "--northing/--easting, or an area (--area)",
    "data": "elevation data",
    "search": "search",
    "rigging": "clearance model (the sag estimator is also shown in the profile of the map)",
    "output": "data and output",
}
SOURCE_CHOICES = ["auto", "files"] + list(src.SOURCES)


def field(default, help: str, group: str, *, default_text: Optional[str] = None, **extra):
    """A field with its help text and group; default_text replaces the shown default."""
    meta = {"group": group, **extra}
    if default_text:
        meta["default_text"] = default_text
    if callable(default):
        return Field(default_factory=default, description=help, json_schema_extra=meta)
    return Field(default, description=help, json_schema_extra=meta)


MAX_NAME = 100  # characters of a run name
# characters of --within, and of an --area that is no file (osm:<name>, osm:<type>/<id>:<label>: the page shortens the
# label of a pick to fit, viewer/src/app/request.ts AREA_TEXT_MAX)
MAX_AREA_TEXT = 200
END_ZONE_MAX = 20  # metres of --end-zone
ANCHOR_LIFT_MAX = 3  # metres of --anchor-lift
# --same-line-square (samelines.py), when not 0: a square of one pixel joins nothing, and squares of 10 m
# already leave lines without a kept line within 8 m (docs/roadmap.md, the line volume study)
SAME_LINE_SQUARE_MIN, SAME_LINE_SQUARE_MAX = 2, 20
# --slope-threshold when none is given, resolved once the working grid is known (slope_default, search.plan_search):
# a pixel of 30 m averages a wall with the ground beside it, so few reach 45° (the slope study of 2026-11-23 found
# 20 % of the true spots at 45°, 26 % at 35°). The user's decision of 2026-12-02 (docs/roadmap.md): 35° on any grid
# of 30 m or coarser, whatever the source, 45° on every other. Spelled as the default of before was (with_slope):
# run.json and the hash of a tiled search on a finer grid stay as they were
SLOPE_DEFAULT, SLOPE_DEFAULT_COARSE = 45, 35
SLOPE_COARSE_RESOLUTION = 30  # metres: a working grid this coarse or coarser takes SLOPE_DEFAULT_COARSE


class SearchParams(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)  # no NaN or Inf anywhere
    # Made by parse_cli: argparse gave every default as a value, which validated as a float (45.0, where a model
    # made without the field keeps the int 45); with_slope spells a resolved default the same way
    _from_cli: bool = PrivateAttr(False)

    # Search centre
    lat: Optional[float] = field(None, "latitude, WGS84 (e.g. 49.2320)", "centre")
    lon: Optional[float] = field(None, "longitude, WGS84 (e.g. 19.9817)", "centre")
    northing: Optional[float] = field(None, "PL-1992 (EPSG:2180) northing in metres; geoportal shows it as X",
                                      "centre")
    easting: Optional[float] = field(None, "PL-1992 (EPSG:2180) easting in metres; geoportal shows it as Y",
                                     "centre")
    area: Optional[str] = field(None, "search an area instead of a circle: 'coast' (within --buffer of the OSM "
                                      "coastline), 'cliffs' (within --buffer of OSM cliffs and crags), a GeoJSON/"
                                      "KML/GPX file (polygons as they are, points and lines grown by --buffer) or "
                                      "osm:<name> (a named OpenStreetMap area; osm:<type>/<id>, e.g. "
                                      "osm:relation/7118334, that one object); both anchors of a line lie inside, "
                                      "the webbing may leave it", "centre")
    geometry: Optional[dict] = field(None, "a drawn or uploaded area (GeoJSON, WGS84) instead of --area; set by "
                                           "the web app", "centre", web_only=True)
    buffer: float = field(100, "metres around the coastline, cliffs, points or lines of --area", "centre")
    within: Optional[str] = field(None, "where --area coast or cliffs applies: osm:<name> (or osm:<type>/<id>) "
                                        "takes the coastline or "
                                        "cliffs within --max-length of that area (islets off its coast, its sea "
                                        "side and cliff edges included); a box S,W,N,E in degrees clips the band",
                                  "centre")

    # Elevation data
    source: str = field("auto", "data source; 'auto' picks the national or regional source for the country "
                                "of the centre, or the Europe-wide model elsewhere (docs/data.md, Data sources)", "data",
                        choices=SOURCE_CHOICES)
    elevation_file: Optional[str] = field(None, "your own terrain model (GeoTIFF/ASC, e.g. NASADEM from "
                                                "OpenTopography); implies --source files", "data", cli_only=True)
    surface_file: Optional[str] = field(None, "your own surface model with trees/buildings, used with "
                                              "--elevation-file", "data", cli_only=True)
    water: Literal["fill", "off"] = field("fill", "'fill' gives the sea (0 m) and lakes (their shore level) "
                                                  "an elevation where the data has none, so lines over water "
                                                  "and the edges of sea cliffs are found; a cliff's face the terrain model lacks takes the "
                                                  "surface model's heights", "data")
    coastline: Literal["overpass", "world", "copernicus"] = field(
        "overpass", "where the sea is: OpenStreetMap coastline from the Overpass API (falls back to the "
                    "Copernicus mask with a warning), OpenStreetMap water polygons of the whole world (one "
                    "download of about 900 MB), or the Copernicus water body mask (30 m, less accurate)", "data")
    shore_buffer: float = field(20, "metres around the sea (from --coastline) where pixels without data are "
                                    "still taken as water, or as the cliff's face where the surface model has data", "data")
    fill_gaps: Literal["on", "off"] = field("on", "fill gaps in the data on land from other sources, in turn "
                                                  "(each source's are in docs/data.md, Data sources)", "data")
    opentopo_key: Optional[str] = field(settings.opentopography_key,
                                        "OpenTopography API key for --source nasadem", "data", cli_only=True,
                                        default_text="the OPENTOPOGRAPHY_API_KEY environment variable or "
                                                     "Docker secret")

    # Search
    radius: float = field(1000, "search radius around the centre in metres", "search")
    resolution: Optional[float] = field(None, "working resolution in metres (data is resampled to it), at "
                                              "least 1", "search",
                                        default_text="the resolution of the data, at least 1; see docs/data.md, Data "
                                                     "sources")
    min_length: float = field(30, "minimum line length in metres", "search")
    max_length: float = field(1000, "maximum line length in metres", "search")
    max_anchor_diff: float = field(5, "maximum height difference of the anchors in % of the line length",
                                   "search")
    max_anchor_diff_m: float = field(50, "maximum height difference of the anchors in metres", "search")
    slope_threshold: Optional[float] = field(None, "minimum terrain slope in degrees for a pixel to be an anchor",
                                             "search",
                                             default_text=f"{SLOPE_DEFAULT}, {SLOPE_DEFAULT_COARSE} on 30 m data: a "
                                                          f"working grid of {SLOPE_COARSE_RESOLUTION} m or coarser")
    min_elevation: Optional[float] = field(None, "keep only lines whose anchors both lie at least this many "
                                                 "metres above sea level (in the height system of the data "
                                                 "source)", "search")
    max_elevation: Optional[float] = field(None, "keep only lines whose anchors both lie at most this many "
                                                 "metres above sea level (in the height system of the data "
                                                 "source)", "search")
    slope_file: Optional[str] = field(None, "use your own slope raster (degrees, GeoTIFF/ASC) instead of "
                                            "computing slope from NMT", "search", cli_only=True)
    nmpt: Literal["mark", "reject", "off"] = field(
        "mark", "also check clearance over trees/buildings (NMPT): 'mark' shows such lines in orange, "
                "'reject' drops them, 'off' skips the check (and the NMPT download)", "search")
    high_above: float = field(20, "height of the webbing above the terrain in metres from which a part of a "
                                  "line counts as high (the share of each line saved as high_pct)", "search")
    min_height: Optional[float] = field(None, "keep only lines whose webbing gets at least this many metres "
                                              "above the terrain somewhere (webbing of --model: with the sag "
                                              "estimator under the athlete)", "search")
    min_mean_height: Optional[float] = field(None, "keep only lines whose webbing is on average at least this "
                                                   "many metres above the terrain", "search")
    min_high_share: Optional[float] = field(None, "keep only lines that are at least --high-above metres above "
                                                  "the terrain over at least this % of their length", "search")
    max_wall_angle: Optional[float] = field(None, "keep only lines that leave both anchors at most this many "
                                                  "degrees from the downslope direction there (0: straight out "
                                                  "over the drop, 90: along the wall)", "search")
    min_prominence: Optional[float] = field(None, "keep only lines with at least one anchor this many metres "
                                                  "prominent (its height above the level at which the rock it "
                                                  "stands on joins terrain wider than --prominence-span)", "search")
    min_prominence_both: Optional[float] = field(None, "the same for both anchors of each line", "search")
    prominence_span: float = field(300, "width in metres from which terrain no longer counts as the anchor's "
                                        "own rock (for the prominence)", "search")
    min_drop: Optional[float] = field(None, "keep only lines whose anchors are both at least this many metres "
                                            "above the lowest terrain within --drop-radius", "search")
    drop_radius: float = field(50, "metres around an anchor in which its drop is measured", "search")
    access: bool = field(False, "mark whether an athlete can walk to each anchor: easy access (on foot), "
                                "cannot tell, or hard access (from the terrain alone: no paths, fences, "
                                "private land or trees; no line is filtered out)", "search")
    threads: Optional[int] = field(None, "number of threads for the line search (default: CPU count - 1, "
                                         "at most a container's CPU quota)",
                                   "search")
    tile_size: Optional[float] = field(None, "large areas are computed in square tiles of this size in metres "
                                             "(plus an overlap of --max-length); default: from the free memory",
                                       "search")
    same_line_square: float = field(0, "the square rule: of all valid lines between the same two anchor squares "
                                       "keep only one (the one that needs the least rigging, then the highest "
                                       "mean height above the terrain), which knows how many found lines it "
                                       "stands for; the squares' side in metres, on data coarser than 1 m in "
                                       "pixels (5: 5 m squares at 1 m, 10 m at 2 m); 2 to 20, 0: off, every "
                                       "line is kept", "search")

    # Clearance model
    model: Literal["formula", "sag"] = field("formula", "'formula': maximum elevation formula (docs/how-it-works.md); "
                                                        "'sag': sag estimator below the webbing plus --fall-zone",
                                             "rigging")
    pretension: float = field(2.5, "pretension in kN", "rigging")
    stretch: float = field(5, "webbing stretch at 10 kN in %", "rigging")
    webbing_weight: float = field(70, "webbing weight in g/m", "rigging")
    athlete_mass: float = field(80, "athlete mass in kg", "rigging")
    fall_zone: float = field(6, "height below the sagged webbing that must stay free (leash fall), m", "rigging")
    end_zone: float = field(0, "no-fall zone at both ends, m: within this distance of each anchor (at most a "
                               "quarter of the line's length) the terrain need only stay below the loaded "
                               "webbing, not the leash fall space below it; 0 to 20, 0: off (finds many more "
                               "lines and takes longer)", "rigging")
    anchor_lift: float = field(0, "height of an A-frame at both anchors, m: the webbing starts this much above "
                                  "each anchor; 0 to 3, 0: none (finds many more lines and takes longer)", "rigging")

    # Output of the run
    update: Optional[Literal["stale", "all"]] = field(
        None, "check the cached data of the search area before the search: 'stale' checks what is older than "
              "its interval (see `findaline.py cache status`), 'all' checks everything that can change "
              "(versioned releases never do)", "data")
    group_distance: Optional[float] = field(None, "group similar lines: both anchors within this many metres "
                                                  "(also the initial setting of the interactive map); default: "
                                                  "20, or twice the resolution if that is more", "output")
    group_by: Literal["clearance", "longest", "height"] = field(
        "clearance", "line shown for each group: largest clearance, longest, or highest above the terrain "
                     "(height_max)", "output")
    name: Optional[str] = field(None, "name of the run (default: place name from OpenStreetMap)", "output")
    no_html: bool = field(False, "do not save the interactive map page (the lines are saved all the same: "
                                 "findaline.py export)", "output")
    ortho: Literal["auto", "always", "never"] = field(
        "auto", "orthophoto tiles for offline use of the map: 'auto' asks when they would take longer than "
                "30 min (--yes downloads), 'always', or 'never' (the map loads them online)", "output")
    ortho_detail: Optional[int] = field(None, "detailed orthophoto (up to zoom 21) only around this many best "
                                              "groups; the others load it online", "output",
                                        default_text="50 for --area, all for a circle; swisstopo (fair use) and "
                                                     "Iceland (a slow service): 20")

    @property
    def nmpt_mode(self) -> Optional[str]:
        """"mark", "reject", or None when the NMPT is not used."""
        return None if self.nmpt == "off" else self.nmpt

    @field_validator("geometry")
    @classmethod
    def check_geometry(cls, value):
        if value is not None:
            from area import check_geometry
            check_geometry(value)
        return value

    @model_validator(mode="after")
    def check(self):
        # UserError: the command line's text (option names) and the web page's (messages.py, "error.<code>")
        wgs84 = self.lat is not None or self.lon is not None
        pl1992 = self.northing is not None or self.easting is not None
        if self.area is not None and self.geometry is not None:
            raise UserError("give either --area or a drawn geometry, not both", "area_and_geometry")
        if self.area is not None or self.geometry is not None:
            if wgs84 or pl1992:
                raise UserError("give either --area or a search centre, not both", "area_and_centre")
        elif wgs84 == pl1992:
            raise UserError("give the search centre as either --lat/--lon or --northing/--easting", "no_centre")
        if wgs84 and (self.lat is None or self.lon is None):
            raise UserError("both --lat and --lon are required", "lat_lon_both")
        if wgs84 and not (-90 <= self.lat <= 90 and -180 <= self.lon <= 180):
            raise UserError("--lat is -90 to 90 and --lon -180 to 180 degrees", "lat_lon_range")
        if pl1992 and (self.northing is None or self.easting is None):
            raise UserError("both --northing and --easting are required", "northing_easting_both")
        if self.source not in SOURCE_CHOICES:
            raise UserError(f"unknown --source {self.source}", "unknown_source", source=self.source)
        if self.resolution is not None and self.resolution < src.MIN_RESOLUTION:
            raise UserError(f"--resolution must be at least {src.MIN_RESOLUTION:g} m", "resolution_min",
                            min=src.MIN_RESOLUTION)
        for path in (self.elevation_file, self.surface_file):  # command line only (cli_only fields)
            if path and not os.path.exists(path):
                raise ValueError(f"file not found: {path}")
        if self.surface_file and not self.elevation_file:
            raise ValueError("--surface-file needs --elevation-file")
        if not 0 < self.min_length < self.max_length:
            raise UserError("--min-length must be positive and smaller than --max-length", "length_range")
        if self.radius <= 0:
            raise UserError("--radius must be positive", "positive", field="radius")
        if self.buffer <= 0:
            raise UserError("--buffer must be positive", "positive", field="buffer")
        if self.high_above < 0:
            raise UserError("--high-above cannot be negative", "not_negative", field="high_above")
        if self.min_high_share is not None and not 0 <= self.min_high_share <= 100:
            raise UserError("--min-high-share is a share of the length: 0 to 100", "high_share_range")
        if self.max_wall_angle is not None and not 0 <= self.max_wall_angle <= 180:
            raise UserError("--max-wall-angle is 0 to 180 degrees", "wall_angle_range")
        for name in ("prominence_span", "drop_radius"):
            if getattr(self, name) <= 0:
                raise UserError("--prominence-span and --drop-radius must be positive", "positive", field=name)
        if self.tile_size is not None and self.tile_size < 100:
            raise UserError("--tile-size must be at least 100 m", "tile_size_min", min=100)
        if self.same_line_square != 0 and not SAME_LINE_SQUARE_MIN <= self.same_line_square <= SAME_LINE_SQUARE_MAX:
            raise UserError(f"--same-line-square is 0 (off) or {SAME_LINE_SQUARE_MIN:g} to "
                            f"{SAME_LINE_SQUARE_MAX:g}", "same_line_square_range",
                            min=SAME_LINE_SQUARE_MIN, max=SAME_LINE_SQUARE_MAX)
        for name, value in (("area", self.area), ("within", self.within)):
            if value is not None and any(unicodedata.category(c) == "Cc" for c in value):
                raise UserError(f"--{name}: no control characters", "control_characters", field=name)
        if (self.within and len(self.within) > MAX_AREA_TEXT) or (
                self.area and self.area.startswith("osm:") and len(self.area) > MAX_AREA_TEXT):
            raise UserError(f"--area osm:<name> and --within: at most {MAX_AREA_TEXT} characters", "area_text_long",
                            n=MAX_AREA_TEXT)
        if self.within and self.area is None and self.geometry is None:
            raise UserError("--within limits --area; give --area too", "within_needs_area")
        if self.within and not self.within.startswith("osm:"):
            from area import box_bounds
            box_bounds(self.within)  # a box S,W,N,E in range
        if self.slope_threshold is not None and not 0 < self.slope_threshold <= 90:
            raise UserError("--slope-threshold is more than 0 and at most 90 degrees", "slope_range")
        if (self.min_elevation is not None and self.max_elevation is not None
                and self.min_elevation > self.max_elevation):
            raise UserError("--min-elevation cannot be above --max-elevation", "elevation_range")
        if self.ortho_detail is not None and self.ortho_detail < 0:
            raise UserError("--ortho-detail cannot be negative", "not_negative", field="ortho_detail")
        if self.name is not None and (len(self.name) > MAX_NAME
                                      or any(unicodedata.category(c) == "Cc" for c in self.name)):
            raise UserError(f"--name: at most {MAX_NAME} characters, no control characters", "name_long", n=MAX_NAME)
        if self.shore_buffer < 0:
            raise UserError("--shore-buffer cannot be negative", "not_negative", field="shore_buffer")
        if self.group_distance is not None and self.group_distance <= 0:
            raise UserError("--group-distance must be positive (use --all-lines to list every line)", "positive",
                            field="group_distance")
        if self.slope_file and not os.path.exists(self.slope_file):
            raise ValueError(f"slope file not found: {self.slope_file}")
        for name in ("max_anchor_diff", "max_anchor_diff_m"):
            if getattr(self, name) < 0:
                raise UserError("--max-anchor-diff and --max-anchor-diff-m cannot be negative", "not_negative",
                                field=name)
        _check_rigging({name: getattr(self, name) for name in RIG_FIELDS})
        return self


def slope_default(resolution: float) -> int:
    """The slope threshold of a search that gives none, on a working grid of `resolution` metres."""
    return SLOPE_DEFAULT_COARSE if resolution >= SLOPE_COARSE_RESOLUTION else SLOPE_DEFAULT


def with_slope(params: SearchParams, resolution: float) -> SearchParams:
    """`params` with its slope threshold resolved on a working grid of `resolution` metres: a given one
    as it is (also 45 on a 30 m grid), else slope_default (search.plan_search: every reader after it sees
    a number), a float when the command line made `params` (45.0, as its argparse default validated before;
    elsewhere the int 45 of the field's default before): the hash of a tiled search and run.json keep their
    bytes."""
    if params.slope_threshold is not None:
        return params
    value = slope_default(resolution)
    return params.model_copy(update={"slope_threshold": float(value) if params._from_cli else value})


# The values of a rig (the web app's saved rigs, jobs.Jobs.rigs): the sag model's rigging, in the order of the
# form; kN, %, g/m, kg, m, m, m
RIG_FIELDS = ("pretension", "stretch", "webbing_weight", "athlete_mass", "fall_zone", "end_zone", "anchor_lift")


def _check_rigging(values: dict):
    """The bounds of the rigging values (SearchParams.check, check_rig): UserError with their codes."""
    for name in ("pretension", "stretch", "webbing_weight", "athlete_mass", "fall_zone"):
        value = values[name]
        if value < 0 or (value == 0 and name in ("pretension", "stretch")):
            raise UserError("rigging values must be positive", "positive" if value <= 0 and name in (
                "pretension", "stretch") else "not_negative", field=name)
    if not 0 <= values["end_zone"] <= END_ZONE_MAX:
        raise UserError(f"--end-zone is 0 to {END_ZONE_MAX:g} m", "end_zone_range", max=END_ZONE_MAX)
    if not 0 <= values["anchor_lift"] <= ANCHOR_LIFT_MAX:
        raise UserError(f"--anchor-lift is 0 to {ANCHOR_LIFT_MAX:g} m", "anchor_lift_range", max=ANCHOR_LIFT_MAX)


def check_rig(values) -> dict:
    """The seven values of a saved rig (RIG_FIELDS: all of them, nothing else, finite numbers) with
    SearchParams' bounds and codes; returns them as floats. ValueError for another shape, UserError for a
    value out of bounds (the same code SearchParams gives it)."""
    if not isinstance(values, dict) or set(values) != set(RIG_FIELDS):
        raise ValueError(f"values: an object of {', '.join(RIG_FIELDS)}")
    found = {}
    for name in RIG_FIELDS:
        value = values[name]
        try:
            number = None if isinstance(value, bool) or not isinstance(value, (int, float)) else float(value)
        except OverflowError:  # an integer beyond a float's range
            number = None
        if number is None or not math.isfinite(number):
            raise ValueError(f"values: {name} is a number")
        found[name] = number
    _check_rigging(found)
    return found


# --- What the web form shows (web.schema): the fields by topic (the form's "More settings") and the goals
# (presets). Their labels, units, hints and titles are in the message catalogue
# (locales/en.json: field.<name>.label|unit|help, topic.<id>, preset.<id>, goal.<id>.text; messages.py) ---

# topic -> fields in the form's order; "where" is the place part of the form, not "More settings"
TOPICS = {
    "where": ["lat", "lon", "northing", "easting", "radius", "area", "buffer", "within", "name"],
    "height": ["nmpt", "high_above", "min_height", "min_mean_height", "min_high_share"],
    "anchors": ["slope_threshold", "min_elevation", "max_elevation", "min_prominence", "min_prominence_both",
                "prominence_span", "min_drop", "drop_radius", "access"],
    "lines": ["min_length", "max_length", "max_anchor_diff_m", "max_anchor_diff", "max_wall_angle",
              "same_line_square"],
    "data": ["source", "resolution", "water", "coastline", "shore_buffer", "fill_gaps", "update"],
    "rigging": ["model", "pretension", "stretch", "webbing_weight", "athlete_mass", "fall_zone", "end_zone",
                "anchor_lift"],
    "output": ["group_distance", "group_by", "no_html", "ortho", "ortho_detail"],
    "computing": ["threads", "tile_size"],
}
TOPIC_OF = {name: topic for topic, names in TOPICS.items() for name in names}

# The fields a goal sets (the Basic form's GOAL_FIELDS, viewer/src/search/basic.ts): one it leaves out
# gets its default, so values "fit a goal" when all of them equal it
PRESET_FIELDS = ("min_length", "max_length", "max_anchor_diff_m", "max_anchor_diff", "nmpt", "high_above",
                 "min_height", "min_mean_height", "min_high_share", "max_wall_angle", "min_drop")
GOAL_FIELDS = PRESET_FIELDS
# The goals of the form ("What are you looking for?" in Basic, "Lines to look for" in Advanced; titles
# preset.<id>, texts goal.<id>.text): id -> values; "custom" sets nothing (the values stay as they are: the
# defaults, or those of the search being edited). Basic adds the rig in use, the sag model and the square
# rule of 5; "Sea cliffs" also switches Where to the coast (the page's rule). docs/line-volume/spec-search.md 1.2
PRESETS = {
    "best": {"min_length": 30, "max_length": 300, "max_anchor_diff_m": 10},
    "long": {"min_length": 100, "max_length": 600, "max_anchor_diff_m": 30, "min_height": 30, "min_high_share": 50},
    "first": {"min_length": 15, "max_length": 60, "max_anchor_diff_m": 3, "nmpt": "reject"},
    "sea": {"min_length": 30, "max_length": 300, "min_drop": 30},  # no wall-angle limit (spec-search 5.4, U-2 a)
    "everything": {},
    "custom": None,
}


def preset_values(preset: str) -> Optional[dict]:
    """The values of a goal for every field of PRESET_FIELDS (defaults for those it leaves out);
    None for "custom"."""
    values = PRESETS[preset]
    if values is None:
        return None
    return {name: values.get(name, SearchParams.model_fields[name].default) for name in PRESET_FIELDS}


class CliOptions(BaseModel):
    point: Optional[List[str]] = field(None, "LAT,LON[,NAME]: search around this point (WGS84), with an "
                                             "optional name for the run; repeat for several points, each "
                                             "searched with the same options and saved as its own run",
                                       "centre")
    data_dir: Optional[str] = field(None, "folder holding cache/ (downloaded data), runs/ (saved runs) and "
                                          "work/ (working grids)", "output",
                                    default_text="FINDALINE_DATA, else the folder of the script")
    all_lines: bool = field(False, "list every line instead of one line per group", "output")
    no_plot: bool = field(False, "do not open the matplotlib map", "output")
    yes: bool = field(False, "do not ask for confirmation before long runs", "output", flags=["-y"])


def _argument(name: str, info) -> tuple:
    """argparse flags and keyword arguments for one field."""
    extra = info.json_schema_extra or {}
    flags = extra.get("flags", []) + ["--" + name.replace("_", "-")]
    kwargs = {"dest": name, "help": (info.description or "").replace("%", "%%")}
    kind = info.annotation
    if typing.get_origin(kind) is typing.Union:  # Optional[X]
        kind = next(a for a in typing.get_args(kind) if a is not type(None))
    default = info.default if info.default is not PydanticUndefined else None
    if kind is bool:
        kwargs.update(action="store_true")
        return flags, kwargs
    if typing.get_origin(kind) is list:  # repeatable option
        kwargs.update(action="append", type=typing.get_args(kind)[0], metavar=name.upper())
        return flags, kwargs
    if typing.get_origin(kind) is Literal:
        kwargs["choices"] = list(typing.get_args(kind))
    elif "choices" in extra:
        kwargs["choices"] = extra["choices"]
    else:
        kwargs["type"] = kind
    if "default_text" in extra:
        kwargs["help"] += f" (default: {extra['default_text']})"
        kwargs["default"] = argparse.SUPPRESS  # not given: the model's default applies
    else:
        kwargs["default"] = default
    return flags, kwargs


def build_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    groups = {key: parser.add_argument_group(title) for key, title in GROUPS.items()}
    for model in (SearchParams, CliOptions):
        for name, info in model.model_fields.items():
            if info.json_schema_extra.get("web_only"):
                continue
            flags, kwargs = _argument(name, info)
            groups[info.json_schema_extra["group"]].add_argument(*flags, **kwargs)
    return parser


def _point(text: str) -> dict:
    """{"lat", "lon"[, "name"]} from "LAT,LON[,NAME]"."""
    parts = [p.strip() for p in text.split(",", 2)]
    try:
        point = {"lat": float(parts[0]), "lon": float(parts[1])}
    except (ValueError, IndexError):
        raise ValueError(f"--point {text!r}: expected LAT,LON or LAT,LON,NAME")
    if len(parts) == 3 and parts[2]:
        point["name"] = parts[2]
    return point


def _cli_params(values: dict) -> SearchParams:
    """SearchParams of the command line's values, marked as such (SearchParams._from_cli)."""
    params = SearchParams(**values)
    params._from_cli = True
    return params


def parse_cli(argv=None, description: str = "") -> tuple:
    """([SearchParams, one per point], CliOptions) from the command line; errors end in parser.error."""
    parser = build_parser(description)
    values = vars(parser.parse_args(argv))
    given = lambda model: {k: v for k, v in values.items() if k in model.model_fields and v is not None}
    try:
        options = CliOptions(**given(CliOptions))
        common = given(SearchParams)
        if not options.point:
            return [_cli_params(common)], options
        if any(k in common for k in ("lat", "lon", "northing", "easting", "area")):
            raise ValueError("give the search centre as either --point or --lat/--lon or --northing/--easting, "
                             "or an --area")
        if "name" in common and len(options.point) > 1:
            raise ValueError("--name is for a single point; give each point its name: --point LAT,LON,NAME")
        return [_cli_params({**common, **_point(text)}) for text in options.point], options
    except ValidationError as e:
        error = e.errors()[0]
        parser.error(str(error.get("ctx", {}).get("error") or error["msg"]))
    except ValueError as e:
        parser.error(str(e))
