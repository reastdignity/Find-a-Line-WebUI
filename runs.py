"""
Saving every run (map, results, parameters) so earlier runs can be browsed.

Layout:
    runs/<id>/lines.arrow     its lines, a row per line (linestore.py, the run's store)
    runs/<id>/profiles.arrow  the saved profiles, a row per profile (the store)
    runs/<id>/map.html        interactive map (the viewer, see mapping.save_map; not with --no-html)
    runs/<id>/run.json        parameters and summary, with the block "store"; written last
    runs/<id>/ATTRIBUTION.txt  licences and notices of the data used (run.json "attribution")
A run's lines.csv and lines.geojson are made from its store on request (`findaline.py export`, a
download in the app: linestore.export through save_results), never kept in the run folder. Runs saved
before store wave 4 (2026-11-17) also hold data.js, lines.js, lines.csv and lines.geojson (and
earlier ones no store): `findaline.py runs remove-old` lists and removes them (old_runs).
The id of a run is <date>_<time>_<place>_<random>: unique and not guessable (older runs
have no random part and keep their ids).
    runs/runs.js                       list of all runs, loaded by every map and the local app
    runs/_viewer/                      the viewer bundle shared by every map
runs.js is rewritten after every run (write_index).
"""

import contextlib
import html
import json
import math
import os
import re
import secrets
import time
import unicodedata
from datetime import datetime
from typing import Dict, Iterable, List, Optional

import numpy as np
import requests
from anyascii import anyascii

import cache
import osm

MAX_FEATURE_DEG = 0.2  # about 20 km; larger natural features are not used in run names


def _reverse(lat: float, lon: float, cache_dir: str, **params) -> Dict:
    return osm.reverse(lat, lon, cache_dir, **{"accept-language": "pl"}, **params)


def _nearest_feature(lat: float, lon: float, cache_dir: str) -> Optional[str]:
    """Name of the nearest natural feature: rock, peak, valley, river...

    Very large features (a peninsula, a sea strait) say nothing about the spot
    and are skipped.
    """
    data = _reverse(lat, lon, cache_dir, zoom=18, layer="natural")
    try:
        south, north, west, east = map(float, data.get("boundingbox", []))
        if north - south > MAX_FEATURE_DEG or (east - west) * math.cos(math.radians(lat)) > MAX_FEATURE_DEG:
            return None
    except ValueError:
        pass
    return data.get("name") or None


def _locality(lat: float, lon: float, cache_dir: str) -> Optional[str]:
    """Hamlet, village or town at the point."""
    data = _reverse(lat, lon, cache_dir, zoom=14)
    if data.get("category") in ("place", "boundary") and data.get("name"):
        return data["name"]
    address = data.get("address", {})
    return next((address[k] for k in ("hamlet", "village", "town", "city", "municipality")
                 if k in address), None)


def place_name(lat: float, lon: float, cache_dir: str) -> Optional[str]:
    """Name of the place from OpenStreetMap, e.g. "Żabi Koń, Gaj Kobylański".

    The nearest named natural feature plus the locality; None if offline.
    """
    parts = []
    for lookup in (_nearest_feature, _locality):
        try:
            parts.append(lookup(lat, lon, cache_dir))
        except (requests.RequestException, ValueError, KeyError):
            pass
    parts = list(dict.fromkeys(p for p in parts if p))  # drop empty and duplicates
    return ", ".join(parts) or None


def _slug(text: str) -> str:
    """A run's name as a folder name: ASCII by anyascii (ħ -> h, ø -> o, ß -> ss, Γαύδος -> Gaydos, where
    the Unicode decomposition of before dropped the letters), the rest as dashes, at most 40 characters."""
    return re.sub(r"[^A-Za-z0-9]+", "-", anyascii(text)).strip("-")[:40] or "run"


def new_run(runs_dir: str, name: str, created: datetime) -> Dict:
    """Create the folder for a run and return its id and path.

    The random part (64 bits) makes the id unique, also between searches started in the
    same second, and not guessable: whoever has a run's address was given it.
    """
    run_id = f"{created:%Y-%m-%d_%H%M%S}_{_slug(name)}_{secrets.token_hex(8)}"
    path = os.path.join(runs_dir, run_id)
    os.makedirs(path, exist_ok=False)  # never two searches in one folder
    return {"id": run_id, "path": path}


def folder_bytes(path: str) -> int:
    """The size of a run's folder on disk (its files, also those of its tiles)."""
    total = 0
    for folder, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(folder, name))
            except OSError:
                pass
    return total


def without_paths(meta: Dict) -> Dict:
    """run.json without the paths of the computer that made it: local files (--elevation-file and
    --surface-file, --slope-file, an --area file) by their names only, also in the description of
    the source of a run from before this rule. run.json keeps the paths (profiles read the files)."""
    meta = dict(meta)
    if isinstance(meta.get("data"), list):
        meta["data"] = [{**entry, "file": os.path.basename(entry["file"])} if entry.get("file") else entry
                        for entry in meta["data"]]
    source = meta.get("source")
    if isinstance(source, dict) and source.get("id") == "files" and meta.get("data"):
        names = [entry["file"] for entry in meta["data"] if entry.get("file")]
        meta["source"] = {**source, "description": "local files: " + ", ".join(names)}
    params = meta.get("params")
    if isinstance(params, dict):
        params = dict(params)
        if params.get("slope_file"):
            params["slope_file"] = os.path.basename(params["slope_file"])
        area = params.get("area")
        if isinstance(area, dict) and _is_file(area.get("area")):
            params["area"] = {**area, "area": os.path.basename(area["area"])}
        meta["params"] = params
    return meta


def _is_file(area) -> bool:
    """Whether an --area is a file (not coast, cliffs, osm:<name> or a drawn area)."""
    return isinstance(area, str) and area not in ("coast", "cliffs", "drawn area") and not area.startswith("osm:")


IDENTITY = "identity"  # run.json's record of the data a run read (its data entries, its area, its top level)


def without_identity(value):
    """A copy of a run's record (any JSON value) without every key named IDENTITY at any depth: the one exit of the
    record of the data read (checksums, editions, files' times and sizes, library versions), which never leaves the
    machine: public_meta (lines.geojson, the export), _listed (runs.js, the public site's too), the country
    layer's credits (country._credits: a tile's record keeps it). Everything else as it was, in its order."""
    if isinstance(value, dict):
        return {k: without_identity(v) for k, v in value.items() if k != IDENTITY}
    if isinstance(value, list):
        return [without_identity(v) for v in value]
    return value


def public_meta(meta: Dict) -> Dict:
    """The part of run.json that goes into lines.geojson, a file meant to be passed on:
    without the list of cache files each data layer used, the record of the data read (without_identity) and
    server paths."""
    meta = without_paths(without_identity(meta))
    if "data" not in meta:
        return meta
    return {**meta, "data": [{k: v for k, v in entry.items() if k != "paths"} for entry in meta["data"]]}


FIELDS = ["group", "representative", "group_size", "length_m", "clearance_m",
          "clearance_nmpt_m", "over_trees_buildings", "water_m", "filled_m",
          "height_max_m", "height_mean_m", "high_pct",
          "anchor1_lat", "anchor1_lon", "anchor1_elev_m", "anchor1_northing", "anchor1_easting",
          "anchor1_wall_angle", "anchor1_prominence_m", "anchor1_drop_m",
          "anchor2_lat", "anchor2_lon", "anchor2_elev_m", "anchor2_northing", "anchor2_easting",
          "anchor2_wall_angle", "anchor2_prominence_m", "anchor2_drop_m"]


# The A-frame heights of a run with --end-zone or --anchor-lift (helpers.END_VALUES, in that order), after
# clearance_nmpt_m; a run without the options has none of them (the FIELDS of before)
END_FIELDS = ["lift_needed_m", "lift_no_zone_m"]
END_COLUMNS = ("lift_needed", "lift_no_zone")  # helpers.END_VALUES (runs is imported without helpers)
# The found lines each line stands for, of a run made with --same-line-square (the square rule: samelines.COLUMN;
# runs is imported without samelines): the last column of lines.csv, the last property of a feature of
# lines.geojson and, in data.js and lines.js, the last value before the profile (their heads' "ends" names it);
# a run without the option has none of them (the FIELDS and the rows of before)
STANDS_FOR = "stands_for"
# The access mark of a run made with --access (access.py: 0 hard access, 1 cannot tell, 2 can walk) at anchor 1
# and anchor 2: after the anchors' columns of lines.csv and the properties of a feature of lines.geojson, before
# STANDS_FOR; in data.js and lines.js values before the profile (their heads' "ends" names them, after the A-frame
# heights and before STANDS_FOR); a run without the option has none of them (the FIELDS and the rows of before)
ACCESS = ["access1", "access2"]


def fields_of(lines) -> List[str]:
    """The columns of lines.csv (and properties of lines.geojson) of lines (a helpers.LineTable):
    FIELDS, with END_FIELDS after clearance_nmpt_m when the lines have the A-frame heights, ACCESS
    after the anchors' columns when they have the access mark and STANDS_FOR at the end when they have
    the count of the square rule."""
    fields = _with_ends(FIELDS) if END_COLUMNS[0] in lines.columns else FIELDS
    if ACCESS[0] in lines.columns:
        fields = fields + ACCESS
    return fields + [STANDS_FOR] if STANDS_FOR in lines.columns else fields


def _with_ends(fields: List[str]) -> List[str]:
    at = fields.index("clearance_nmpt_m") + 1
    return fields[:at] + END_FIELDS + fields[at:]


def rounded(value: float, digits: int):
    """round(), with None (an empty cell) for NaN."""
    return None if value != value else round(value, digits)


def round_floats(values: np.ndarray, digits: int) -> np.ndarray:
    """round(v, digits) of every value (as float64) exactly as Python's round() gives it, which
    rounds the exact binary value correctly (2.675 -> 2.67) where np.round(2.675, 2) gives 2.68.

    rint(x * 10**digits) / 10**digits is that value whenever x * 10**digits, rounded once, is
    more than an ulp away from a half: the integer is then the right one, and dividing it by
    the exact power of ten is correctly rounded like the conversion of round()'s decimal. The
    others (halves, NaN, infinities, values beyond 2**52 that round() leaves as they are) go
    through round() itself."""
    assert 0 <= digits <= 22  # 10**digits exact
    x = np.asarray(values, dtype=np.float64)
    scale = 10.0 ** digits
    with np.errstate(over="ignore", invalid="ignore"):
        p = x * scale
        y = np.rint(p) / scale
        size = np.abs(p)
        sure = (size < 2.0 ** 52) & (np.abs(np.abs(p - np.trunc(p)) - 0.5) > 2 * np.spacing(size))
    other = np.flatnonzero(~sure)
    if len(other):
        y[other] = [round(v, digits) for v in x[other].tolist()]
    return y


_JSON = json.JSONEncoder(ensure_ascii=False)
_SPECIAL_CSV = {"nan": "nan", "inf": "inf", "-inf": "-inf"}
_SPECIAL_JSON = {"nan": "NaN", "inf": "Infinity", "-inf": "-Infinity"}


def column_texts(values: np.ndarray, digits: Optional[int] = None, empty_nan: bool = False) -> tuple:
    """The texts of a column's values in lines.csv (as csv.writer writes them) and in JSON (as
    json.JSONEncoder does): (csv texts, JSON texts), the same list when they agree. digits: as
    round(v, digits) (rounded() with empty_nan: NaN is an empty cell and null)."""
    kind = values.dtype.kind
    if kind == "b" and digits is None:
        flags = values.tolist()
        return ["True" if v else "False" for v in flags], ["true" if v else "false" for v in flags]
    if kind in "iu":
        texts = list(map(str, values.tolist()))  # round() leaves integers as they are
        return texts, texts
    if kind != "f":  # anything else value by value, as before (round(True, 1) is 1)
        items = values.tolist()
        if digits is not None:
            items = [rounded(v, digits) if empty_nan else round(v, digits) for v in items]
        return (["" if v is None else repr(v) if isinstance(v, float) else str(v) for v in items],
                [_JSON.encode(v) for v in items])
    floats = round_floats(values, digits) if digits is not None else values.astype(np.float64, copy=False)
    texts = list(map(float.__repr__, floats.tolist()))
    special = np.flatnonzero(~np.isfinite(floats)).tolist()
    if not special:
        return texts, texts
    as_csv, as_json = texts, texts.copy()
    for k in special:
        if empty_nan and texts[k] == "nan":
            as_csv[k], as_json[k] = "", "null"
        else:
            as_csv[k], as_json[k] = _SPECIAL_CSV[texts[k]], _SPECIAL_JSON[texts[k]]
    return as_csv, as_json


def _group_of(groups, lo: int, hi: int) -> tuple:
    """The positions lo..hi of groups.members and the group of each."""
    at = np.arange(lo, hi, dtype=np.int64)
    return at, np.searchsorted(groups.start, at, "right") - 1


def rep_positions(groups) -> np.ndarray:
    """Where each group's representative stands in groups.members (mapping.Groups), its group's start
    when it is not among the members; read LINES_CHUNK members at a time (8 bytes per group, none
    per line). A representative found twice in its group is an error: row_order moves one only."""
    starts = groups.start[:-1].astype(np.int64)
    at, seen = starts.copy(), np.zeros(len(starts), dtype=bool)
    n = len(groups.members)
    for lo in range(0, n, LINES_CHUNK):
        position, group = _group_of(groups, lo, min(n, lo + LINES_CHUNK))
        hit = np.flatnonzero(groups.members[lo:lo + LINES_CHUNK] == groups.rep[group])
        group, position = group[hit], position[hit]
        if seen[group].any() or len(np.unique(group)) < len(group):
            raise ValueError("a representative is twice among the members of its group")
        seen[group] = True
        at[group] = position
    return at


def row_order(groups, lo: int, hi: int, at: np.ndarray) -> tuple:
    """The rows lo..hi of lines.csv: (line, its group's number, whether it represents the group, the
    group's size), group by group, each representative first and then the other members in their
    order (mapping.Groups; at: its rep_positions). The rows of a stable sort of each group on "not
    the representative", computed for these rows only."""
    position, group = _group_of(groups, lo, hi)
    start, rep_at = groups.start[group], at[group]
    # The representative to the group's first row, the members before it one row further
    source = np.where(position == start, rep_at, np.where(position <= rep_at, position - 1, position))
    lines = groups.members[source]
    return lines, group + 1, lines == groups.rep[group], groups.start[group + 1] - start


def feature_template(fields: List[str]) -> str:
    """A feature of lines.geojson as json.dumps(..., ensure_ascii=False) writes it, its values as %s."""
    return ('{"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[%s, %s], [%s, %s]]}, '
            '"properties": {' + ", ".join(f"{json.dumps(name)}: %s" for name in fields) + "}}")


_TEMPLATES: Dict[tuple, str] = {}  # feature_template of the lists of fields met (fields_of: at most eight)


def _rows(lines, order: np.ndarray, number: np.ndarray, is_rep: np.ndarray, size: np.ndarray,
          csv: bool = True, geojson: bool = True) -> tuple:
    """The text of rows of lines.csv and of their features in lines.geojson (joined by ", ") of
    lines (a helpers.LineTable): a part of row_order. The same text as csv.writer and json.dumps
    of the rows as dicts of Python values (round() of each), built column by column; "" for a
    file not wanted (csv, geojson: the texts of the values are made for both anyway)."""
    c = lines.columns
    pick = lambda name, k=None: c[name][order] if k is None else c[name][order, k]
    ends = END_COLUMNS[0] in c
    columns = [  # (csv, JSON) texts in the order of FIELDS (fields_of: with END_FIELDS)
        column_texts(number), column_texts(is_rep), column_texts(size),
        column_texts(pick("length"), 1), column_texts(pick("clearance"), 2),
        column_texts(pick("clearance_nmpt"), 2, empty_nan=True),
        *([column_texts(pick(name), 2) for name in END_COLUMNS] if ends else []),  # rounded as the clearances
        column_texts(pick("over_obstacles")),
        column_texts(pick("water_m")), column_texts(pick("filled_m")),
        column_texts(pick("height_max"), 2), column_texts(pick("height_mean"), 2),
        column_texts(pick("high_pct"), 1)]
    count = [column_texts(pick(STANDS_FOR))] if STANDS_FOR in c else []  # after the anchors' columns
    for a, xy, elev, angle, prom, drop in (("anchor1", "a1_xy", "elev_a1", "angle1", "prom1", "drop1"),
                                           ("anchor2", "a2_xy", "elev_a2", "angle2", "prom2", "drop2")):
        columns += [column_texts(pick(a, 0), 7), column_texts(pick(a, 1), 7), column_texts(pick(elev), 2),
                    column_texts(pick(xy, 1), 2), column_texts(pick(xy, 0), 2), column_texts(pick(angle), 1),
                    column_texts(pick(prom), 1, empty_nan=True), column_texts(pick(drop), 1, empty_nan=True)]
    if ACCESS[0] in c:  # the access mark: after the anchors' columns, before the count
        columns += [column_texts(pick(name)) for name in ACCESS]
    columns += count
    if not len(order):
        return "", ""
    table = "\r\n".join(map(",".join, zip(*(t for t, _ in columns)))) + "\r\n" if csv else ""
    if not geojson:
        return table, ""
    values = [j for _, j in columns]
    fields = fields_of(lines)
    lat1, lon1, lat2, lon2 = (values[fields.index(name)] for name in
                              ("anchor1_lat", "anchor1_lon", "anchor2_lat", "anchor2_lon"))
    template = _TEMPLATES.get(tuple(fields)) or _TEMPLATES.setdefault(tuple(fields), feature_template(fields))
    features = ", ".join(template % row for row in zip(lon1, lat1, lon2, lat2, *values))
    return table, features


LINES_CHUNK = 1_000  # lines written between two progress updates (their texts, ~4.5 KB a line, are held)


def attribution_text(meta: Dict) -> str:
    """ATTRIBUTION.txt of a run: the licence and the notice of every dataset it used, then that the
    results are made from changed data (sources.credit.PROCESSED_NOTE)."""
    lines = [f"Find-a-Line run \"{meta.get('name', '')}\" ({meta.get('created', '')})", "",
             "Data used for this run, its licence and the notice it must be shown with:", ""]
    credits = meta.get("attribution") or []
    for credit in credits:
        lines.append(credit["data"])
        lines.append(f"  Notice: {credit['attribution']}")
        lines.append(f"  Licence: {credit['licence']}" + (f" ({credit['url']})" if credit.get("url") else ""))
        if credit.get("notice"):
            lines.append(f"  {credit['notice']}")
        lines.append("")
    source = meta.get("source") or {}
    if source.get("id") == "files":
        lines += [source.get("description", "local files"), "  Credit these as their own licences require.", ""]
    elif not credits:
        lines += ["Not recorded for this run.", ""]
    if credits or source.get("id") == "files":
        from sources.credit import PROCESSED_NOTE  # here: the web process imports runs, not sources
        lines += [PROCESSED_NOTE, ""]
    return "\n".join(lines)


RESULT_FILES = ("lines.csv", "lines.geojson", "ATTRIBUTION.txt", "run.json")  # what save_results writes

VIEWER_FOLDER = "_viewer"  # in runs/: the viewer bundle shared by every map (mapping.install_viewer)
# A run's map: over http(s) the viewer loads the run's store itself (viewer/src/map/main.tsx, result/load.ts). From
# disk (file://) it loads nothing: the disk notice (the element DISK_NOTICE) names the run and the command that opens
# it through the app (docs/line-volume/spec-store.md 1.2), and shows without the viewer too. It stands after the
# viewer's script, so that over http the viewer, run first, hides it before it is parsed: no frame shows it there.
# Maps written before store wave 4 have no notice: from disk the viewer builds the same one (its main.tsx diskNotice:
# no run is read from disk since store wave 4's item 5). Here, not in mapping: the web process rewrites a renamed
# run's map.html (rename_run) and never imports mapping (numpy, pyproj, rasterio); mapping keeps the names.
DISK_NOTICE = "disk-notice"  # viewer/src/map/main.tsx NOTICE
# The page's ground, light and dark (viewer/src/ui/tokens.css --bg; the manifest's one colour is the light one:
# viewer/build.mjs): an installed app's status bar and a phone browser's bars take it (theme-color, by the system's
# theme; a page that shows the theme chosen in the app puts that theme's ground into both lines: viewer/src/ui/bars.ts),
# so the bar stays a strip of its own in the page's ground and nothing of the page moves (no viewport-fit).
GROUND_LIGHT, GROUND_DARK = "#f2f5f5", "#121a1b"
# Every page's head, the site on a phone's home screen ("Add to home screen"): the manifest and the iPhone's icon
# (viewer/dist, served at /app/ to anyone: viewer/build.mjs, tools/home_screen_icons.py) and the page's ground. Here
# for MAP_HTML and web.py's pages alike. From the server's root: a map.html opened from disk finds none of them (the
# browser leaves them out; the page does not need them).
HOME_SCREEN_HEAD = (
    '<link rel="manifest" href="/app/manifest.webmanifest">\n'
    '<link rel="apple-touch-icon" href="/app/apple-touch-icon.png">\n'
    f'<meta name="theme-color" content="{GROUND_LIGHT}" media="(prefers-color-scheme: light)">\n'
    f'<meta name="theme-color" content="{GROUND_DARK}" media="(prefers-color-scheme: dark)">')
MAP_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} - Find-a-Line</title>
""" + HOME_SCREEN_HEAD + """
<link rel="stylesheet" href="../{viewer}/viewer.css">
</head><body><div id="map"></div>
<script src="../runs.js"></script>
<script src="../{viewer}/viewer.js"></script>
<main id="{notice_id}" class="ui fal-disk" data-run="{run}"><div class="fal-disk-box">
<h1 class="fal-disk-name">{title}</h1>
<p class="fal-disk-text">{notice}</p>
<pre class="fal-disk-command"><code>findaline.py view {run}</code></pre>
</div></main>
</body></html>
"""


def map_page(run: Dict) -> str:
    """The text of a run's map.html (MAP_HTML): its name, its id in the disk notice's command and the notice's
    sentence from the message catalogue (locales/en.json `ui.map.disk_notice`), each escaped for HTML."""
    import messages  # the catalogue (json only)
    return MAP_HTML.format(title=html.escape(run["name"]), viewer=VIEWER_FOLDER, notice_id=DISK_NOTICE,
                           run=html.escape(str(run["id"])), notice=html.escape(messages.text("ui.map.disk_notice")))


JOINERS = ("\u200c", "\u200d")  # ZWNJ, ZWJ: format characters a name may hold (run_name)
HIDDEN_CATEGORIES = ("Z", "M", "C")  # first letters of the categories no visible character of a name has


def run_name(value) -> str:
    """A run's name as a rename stores it (rename_run; the public site's POST /api/runs/<id>): in Unicode's composed
    form (NFC: a composed and a decomposed spelling are one name), its runs of whitespace collapsed to one space,
    stripped; 1 to params.MAX_NAME characters, at least one of them visible (not of HIDDEN_CATEGORIES: not a
    space, a mark or a format character, so a name of joiners or combining marks only is refused as an empty one;
    a letter or symbol that draws nothing, U+3164 or U+2800, passes: a known limit). Refused (UserError "run_name";
    the error never holds the name): no string, or a string holding a character of a Unicode category starting with "C"
    (control, format: the bidi and zero-width marks, surrogates, private use, unassigned) or "Zl"/"Zp", but for the
    two joiners of real names (JOINERS: ZWNJ in Persian and Indic words, ZWJ in joined emoji), checked before the
    whitespace is collapsed (as jobs.rig_name does), so a tab or a line break is refused, not turned into a space."""
    from messages import UserError
    from params import MAX_NAME
    if isinstance(value, str) and not any(c not in JOINERS and (unicodedata.category(c)[0] == "C"
                                                                or unicodedata.category(c) in ("Zl", "Zp"))
                                          for c in value):
        name = " ".join(unicodedata.normalize("NFC", value).split())
        if 0 < len(name) <= MAX_NAME and any(unicodedata.category(c)[0] not in HIDDEN_CATEGORIES for c in name):
            return name
    raise UserError(f"a run's name: 1 to {MAX_NAME} characters, no control or invisible characters", "run_name",
                    max=MAX_NAME)


def _attribution_head(name: str, created: str) -> str:
    """The first line of a run's ATTRIBUTION.txt (attribution_text's)."""
    return f"Find-a-Line run \"{name}\" ({created})"


def rename_run(runs_dir: str, run_id: str, name: str) -> Dict:
    """Rename a saved run (the public site's POST /api/runs/<id>; `name` checked by run_name), under
    cache.runs_lock(runs_dir), taken once. Each file is replaced whole or not at all (cache.replacing), in this order:
    ATTRIBUTION.txt (only its first line, and only when it is the line attribution_text wrote for the old name: any
    other file is left as it is; every other byte stays), map.html (only when the run has one: map_page with the new
    name, its <title> and the disk notice's heading), run.json last (only its "name"; every other key, its value and
    the order stay). Not touched: the run's id and folder, its store (lines.arrow, profiles.arrow: their head keeps
    the name of the saving), progress.json, tiles/, the jobs.sqlite row, the job, runs.js (the public worker writes
    none). If a step fails, run.json still holds the old name, so every list shows the old name, while
    ATTRIBUTION.txt and map.html may already hold the new one: a second rename to the same name repairs it (a
    rename to yet another name rewrites map.html but leaves an ATTRIBUTION.txt whose first line no longer names
    run.json's name as it is). run.json is read through read_meta, as a listing reads it: on Windows a run.json just
    moved to its name is refused for a moment, and the read is tried again after each of READ_PAUSES (up to 1.58 s,
    under the runs lock). Raises KeyError, with no file written, for a run without a readable run.json (or one
    without a string name or an id), OSError when a file cannot be replaced now (on Windows a file held open by
    another process; also filelock.Timeout: the lock not had in time) or run.json is still refused after the last
    pause (PermissionError, no file written). Returns the new run.json."""
    folder = os.path.join(runs_dir, run_id)
    meta_path = os.path.join(folder, "run.json")
    with cache.runs_lock(runs_dir):
        try:
            meta = read_meta(meta_path)
        except (FileNotFoundError, NotADirectoryError, ValueError):  # no run (a missing or unreadable run.json)
            raise KeyError(run_id) from None
        # everything the files need, checked before any is written: a string name, the id map_page reads
        if not isinstance(meta, dict) or not isinstance(meta.get("name"), str) or meta.get("id") is None:
            raise KeyError(run_id)
        old, created = meta["name"], meta.get("created", "")
        attribution = os.path.join(folder, "ATTRIBUTION.txt")
        try:
            with open(attribution, "rb") as f:
                text = f.read()
        except FileNotFoundError:
            text = None
        if text is not None:
            first, newline, rest = text.partition(b"\n")
            ending = b"\r" if first.endswith(b"\r") else b""
            if first[:len(first) - len(ending)] == _attribution_head(old, created).encode("utf-8"):
                with cache.replacing(attribution) as f:
                    f.write(_attribution_head(name, created).encode("utf-8") + ending + newline + rest)
        page = os.path.join(folder, "map.html")
        if os.path.isfile(page):
            with cache.replacing(page, "w", encoding="utf-8") as f:  # as mapping.save_map writes it
                f.write(map_page({**meta, "name": name}))
        meta["name"] = name  # the key keeps its place in the dict, so in the file
        with cache.replacing(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def save_results(run_path: str, lines, groups, meta: Dict, on_lines=lambda n, file: None,
                 files: tuple = RESULT_FILES):
    """Write lines.csv, lines.geojson, ATTRIBUTION.txt and run.json for a run (`files`: only
    those, in that order; the search writes only ATTRIBUTION.txt and run.json, linestore.export a
    line file from the store): the lines (a
    helpers.LineTable) group by group (mapping.Groups).

    The line files are written together, LINES_CHUNK rows at a time, never all rows at once;
    on_lines(n, file) reports progress after each chunk, then run.json with n=0.
    """
    want_csv, want_geojson = "lines.csv" in files, "lines.geojson" in files
    if want_csv or want_geojson:
        label = ", ".join(name for name in ("lines.csv", "lines.geojson") if name in files)
        # lines.geojson: the same text as json.dump of the whole collection, written in chunks of features
        with contextlib.ExitStack() as stack:
            table = geojson = None
            if want_csv:
                table = stack.enter_context(open(os.path.join(run_path, "lines.csv"), "w", newline="",
                                                 encoding="utf-8-sig"))
                table.write(",".join(fields_of(lines)) + "\r\n")  # csv.writer's header: no name needs quotes
            if want_geojson:
                geojson = stack.enter_context(open(os.path.join(run_path, "lines.geojson"), "w", encoding="utf-8"))
                geojson.write('{"type": "FeatureCollection", "features": [')
            at, n = rep_positions(groups), len(groups.members)
            for start in range(0, len(lines), LINES_CHUNK):
                part = row_order(groups, min(start, n), min(start + LINES_CHUNK, n), at)
                rows, features = _rows(lines, *part, csv=want_csv, geojson=want_geojson)
                if table is not None:
                    table.write(rows)
                if geojson is not None:
                    geojson.write((", " if start else "") + features)
                on_lines(len(part[0]), label)
            if geojson is not None:
                geojson.write('], "findaline": ' + _JSON.encode(public_meta(meta)) + "}")

    if "ATTRIBUTION.txt" in files:
        with open(os.path.join(run_path, "ATTRIBUTION.txt"), "w", encoding="utf-8") as f:
            f.write(attribution_text(meta))
    if "run.json" in files:  # whole or not at all (cache.replacing): since store wave 4 it marks a run saved
        with cache.replacing(os.path.join(run_path, "run.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        on_lines(0, "run.json")


def _local_time(created: str) -> str:
    """A run's time (UTC) as this computer's local time, "2026-10-31 07:17"."""
    try:
        return datetime.fromisoformat(created).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return created[:16].replace("T", " ")


# The pauses of a reader of a saved run's run.json (read_meta: every product reader but run_state and the local
# app's static /runs: list_runs, update.changed_runs, the readers handed a run, rename_run's too) whose open of
# a run.json Windows refuses (PermissionError): the file is held for a moment after cache.replacing moved it to its
# name, new or replacing one, while another process or thread writes it. Measured on a loaded PC, 2026-11-24, with a
# reader that opens the file as it appears: refused at 1 816 of 3 000 new files, each read 7 ms after its first
# refusal at the median, 29 ms at the longest; a run.json replaced in place 3 000 times, 13 to 15 ms at the median,
# 204 ms at the longest (docs/known-bugs.md). 1.58 s in all here: over fifty times a new file's longest, about 8
# times a replacement's, for a slower machine. On every other system a refusal is a fault of the folder: no pause,
# the error at once
READ_PAUSES = (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8) if os.name == "nt" else ()


def read_meta(path: str) -> Dict:
    """A run's run.json for a reader that goes through the runs folder, and so can meet a run at the moment it is
    saved (list_runs; update.changed_runs, the command `cache status`; also rename_run, the user's answer 10 of
    2026-11-25), opened again after each of READ_PAUSES while Windows refuses it: two compute slots ending together,
    one listing the runs (write_index, under the runs lock) at the moment the other's run.json appeared (written
    outside the lock), ended that search as failed, its run saved. After the last pause the PermissionError is
    raised; any other error at once. The readers handed a run read through it too (web.profile_problem, has_store
    and take_export; the quick lane's tasks, jobs.export_bytes, linestore.export; findaline.app_holds), so a
    run.json replaced in place is waited for as a new one is; it may sleep, so never on the web's event loop."""
    for pause in (*READ_PAUSES, None):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except PermissionError:
            if pause is None:
                raise
            time.sleep(pause)


def list_runs(runs_dir: str, only: Optional[Iterable[str]] = None) -> List[Dict]:
    """All saved runs (or those of `only`, ids), newest first."""
    runs = []
    if os.path.isdir(runs_dir):
        for run_id in os.listdir(runs_dir) if only is None else set(only):
            if run_id.startswith((".", "_")):  # no run: the viewer, the lock, a folder being removed (park_run)
                continue
            path = os.path.join(runs_dir, run_id, "run.json")
            if os.path.isfile(path):
                run = read_meta(path)
                run["created"] = cache.utc_iso(run.get("created")) or ""  # without an offset before 2026-10-31
                run["has_map"] = os.path.isfile(os.path.join(runs_dir, run_id, "map.html"))
                # Lines another map can show (Compare): its store's lines (linestore.LINES_FILE)
                run["has_lines"] = os.path.isfile(os.path.join(runs_dir, run_id, "lines.arrow"))
                runs.append(run)
    return sorted(runs, key=lambda r: r["created"], reverse=True)


def params_summary(meta: Dict) -> str:
    p = meta["params"]
    nmpt = f"NMPT {p['nmpt']}" if p["nmpt"] else "no NMPT"
    if p.get("area"):
        a = p["area"]
        names = a.get("names") or {}  # an OSM object's name by its field (search._run_params): shown for its id
        where = (a["area"] if a["area"] == "drawn area" else
                 f"area {os.path.basename(a['area']) if _is_file(a['area']) else osm.area_text(a['area'], names.get('area'))}") + (f" ±{a['buffer']:g} m" if a["area"] in ("coast", "cliffs") else "") \
            + (f" within {osm.area_text(a['within'], names.get('within'))}" if a.get("within") else "")
    else:
        where = f"radius {p['radius']:g} m"
    text = (f"{where}, {p['resolution']:g} m grid, slope ≥{p['slope_threshold']:g}°, "
            f"{p['min_length']:g}–{p['max_length']:g} m, {nmpt}")
    if "source" in meta:
        text = f"{meta['source']['name']}, {text}"
    if "max_anchor_diff" in p:
        text += f", Δh ≤{p['max_anchor_diff']:g}% / {p['max_anchor_diff_m']:g} m"
    limits = [f"{text}{p[key]:g}{unit}" for key, text, unit in (
        ("min_elevation", "anchors ≥", " m a.s.l."), ("max_elevation", "anchors ≤", " m a.s.l."),
        ("min_height", "height ≥", " m"), ("min_mean_height", "mean height ≥", " m"),
        ("min_high_share", f"≥{p.get('high_above', 20):g} m high over ≥", "%"),
        ("max_wall_angle", "wall angle ≤", "°"), ("min_prominence", "an anchor prominent ≥", " m"),
        ("min_prominence_both", "both anchors prominent ≥", " m"), ("min_drop", "drop ≥", " m"))
        if p.get(key) is not None]
    if limits:
        text += ", " + ", ".join(limits)
    if p.get("model") == "sag":
        r = p["rigging"]
        text += (f", sag model ({r['pretension']:g} kN, {r['stretch']:g}%, {r['webbing_weight']:g} g/m, "
                 f"{r['athlete_mass']:g} kg, fall {r['fall_zone']:g} m)")
    if p.get("end_zone"):
        text += f", no-fall zone {p['end_zone']:g} m at the ends"
    if p.get("anchor_lift"):
        text += f", A-frames {p['anchor_lift']:g} m"
    if p.get("same_line_side"):
        text += f", one line per pair of {p['same_line_side']:g} m anchor squares"
    return text


def _bbox(run: Dict) -> Optional[List[float]]:
    """(west, south, east, north) of a run's search area."""
    area = run.get("area") or {}
    if area.get("type") == "polygon":
        from shapely.geometry import shape
        return list(shape(area["geometry"]).bounds)
    if area.get("type") == "circle":
        dlat = area["radius"] / 111320
        dlon = dlat / max(math.cos(math.radians(area["lat"])), 0.01)
        return [area["lon"] - dlon, area["lat"] - dlat, area["lon"] + dlon, area["lat"] + dlat]
    return None


def _listed(run: Dict) -> Dict:
    """A run as runs.js lists it: without the data files, their credits, the area outline and its
    terrain, its shore and where its terrain came from (all in the run's head: its store), without the record of the
    data read (without_identity), with its box."""
    listed = without_identity({k: v for k, v in without_paths(run).items()  # the area's outline never walked
                               if k not in ("data", "area", "attribution", "terrain", "shore", "terrain_sources")})
    listed["bbox"] = _bbox(run)
    return listed


RUNNING = "a tiled search still running"
BEING_SAVED = "being saved: no run.json"
NEWER = "made by a newer Find-a-Line"
UNREADABLE_META = "its run.json cannot be read"
CANNOT_READ = "cannot read now"
REMOVING = "_removing-"  # a run folder renamed for its removal (park_run): no run any more, its bytes still there
REMOVING_AGE = 3600  # s: the worker's housekeeping finishes a parked folder this old (a removal stopped meanwhile)
VIEW_FAILED = "view_columns_failed"  # run.json's key: the run's view columns failed at saving (a current run)


def old_runs(runs_dir: str) -> Dict[str, list]:
    """The runs of a runs folder sorted for `findaline.py runs remove-old` (docs/line-volume/spec-store.md 2.2): "old"
    (a dict per run: id, created, lines, bytes, unreadable) are the folders with run.json and no store of today
    (linestore.store_state: missing, old or unreadable, the last marked "unreadable"; a store of today's format
    without the view's columns is old unless run.json says its view columns failed at saving, VIEW_FAILED: such a run
    was saved by today's code and opens in today's page); "current" the ids of the runs with today's store;
    "skipped" (id, reason): a folder without run.json (being saved: save_run writes it last), a tiled search whose
    progress.json says "running", a store of a newer Find-a-Line, a run.json that cannot be read, a store that cannot
    be read now (a file held, a disk error: never taken for a broken one); "removing" the names of folders a removal
    left behind (REMOVING: renamed, not deleted yet). Folders starting with "." or "_" (the viewer, the lock) are no
    runs. Reads only: the caller holds cache.runs_lock. linestore (pyarrow) is imported here, never by importing runs
    (the web process imports runs)."""
    found = {"old": [], "current": [], "skipped": [], "removing": []}
    if not os.path.isdir(runs_dir):
        return found
    for entry in sorted(os.scandir(runs_dir), key=lambda e: e.name):
        if entry.name.startswith(REMOVING) and entry.is_dir(follow_symlinks=False):
            found["removing"].append(entry.name)
            continue
        if not entry.is_dir() or entry.name.startswith((".", "_")):
            continue
        state, meta = run_state(entry.path)
        if state == "current":
            found["current"].append(entry.name)
        elif state in ("old", "unreadable"):
            found["old"].append({"id": entry.name, "created": cache.utc_iso(meta.get("created")) or "",
                                 "lines": int((meta.get("summary") or {}).get("lines") or 0),
                                 "bytes": folder_bytes(entry.path), "unreadable": state == "unreadable"})
        else:
            found["skipped"].append((entry.name, state))
    return found


def run_state(folder: str) -> tuple:
    """(state, run.json) of a run folder for old_runs: "current", "old", "unreadable" (a store that is no Arrow file
    of ours: old too), or the reason it is skipped (BEING_SAVED, RUNNING, UNREADABLE_META, NEWER, CANNOT_READ); the
    run.json read ({} without one). Also the recheck of a run right before its removal (findaline.py runs_main)."""
    import linestore
    meta_path = os.path.join(folder, "run.json")
    if not os.path.isfile(meta_path):
        return BEING_SAVED, {}
    try:
        with open(os.path.join(folder, "progress.json"), encoding="utf-8") as f:
            running = json.load(f).get("status") == "running"
    except (OSError, ValueError, AttributeError):
        running = False
    if running:
        return RUNNING, {}
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        int((meta.get("summary") or {}).get("lines") or 0)
    except OSError:
        return CANNOT_READ, {}
    except (ValueError, TypeError, AttributeError):
        return UNREADABLE_META, {}
    state = linestore.store_state(folder)
    if state == "no_view":
        state = "current" if meta.get(VIEW_FAILED) else "old"
    elif state == "missing":
        state = "old"
    return {"current": "current", "old": "old", "unreadable": "unreadable", "newer": NEWER,
            "cannot_read": CANNOT_READ}[state], meta


def park_run(runs_dir: str, run_id: str) -> Optional[str]:
    """Rename a run's folder to REMOVING + its id, the first step of its removal (Jobs.delete_run, findaline.py
    runs remove-old), under cache.runs_lock (the caller's): one rename on the same volume, so a rename that fails (a
    file of the run held open on Windows) raises OSError and changes nothing, and a removal stopped later leaves no
    half run: the renamed folder is no run (list_runs, adopt_runs, old_runs skip "_"), and the next remove-old
    finishes it (Jobs.finish_removals, also the worker's housekeeping after REMOVING_AGE). The renamed folder's
    time is set to now (its age: how long ago it was parked). Returns the renamed folder's path, None when the run
    has no folder."""
    folder = os.path.join(runs_dir, run_id)
    if not os.path.isdir(folder):
        return None
    parked = os.path.join(runs_dir, REMOVING + run_id)
    if os.path.lexists(parked):  # a removal of the same id stopped before: finished first
        finish_removal(parked)
    os.rename(folder, parked)
    if not (os.path.islink(parked) or (hasattr(os.path, "isjunction") and os.path.isjunction(parked))):
        with contextlib.suppress(OSError):  # a link's own time cannot be set everywhere: left as it is
            os.utime(parked)
    return parked


def finish_removal(parked: Optional[str]):
    """Delete a folder park_run renamed (raises OSError when a file in it cannot be deleted now: the folder stays,
    with what is left, for the next remove-old). A symbolic link or junction is removed itself, never followed."""
    if not parked or not os.path.lexists(parked):
        return
    if os.path.islink(parked) or (hasattr(os.path, "isjunction") and os.path.isjunction(parked)):
        if os.name == "nt":  # a link to a folder (a symbolic link or a junction) is removed as a folder there
            os.rmdir(parked)
        else:
            os.unlink(parked)
        return
    import shutil
    shutil.rmtree(parked)


def write_index(runs_dir: str):
    """Rewrite runs.js (used by the maps and the local app) from the saved runs. One process at a
    time (cache.runs_lock), so of two runs saved at once the later lists both."""
    with cache.runs_lock(runs_dir):
        _write_index(runs_dir)


def _write_index(runs_dir: str):
    runs = list_runs(runs_dir)
    # Written whole, then moved over the old file: a map or the app never reads half a list
    with cache.replacing(os.path.join(runs_dir, "runs.js"), "w", encoding="utf-8") as f:
        f.write("window.FINDALINE_RUNS = ")
        json.dump([_listed(r) for r in runs], f, ensure_ascii=False)
        f.write(";\n")
