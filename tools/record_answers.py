"""Record small real answers of the index services once, for the offline tests of the indexes
(tests/test_parts.py, served by tests/http_server.py).

    uv run tools/record_answers.py                    # every recipe
    uv run tools/record_answers.py stac-swisstopo     # one
    uv run tools/record_answers.py wfs-geoportal --lat 49.0 --lon 22.75

A recipe asks a layer of the catalogue for the index of one 0.25° tile, as `cache update`
does (`update_index_tile` on an empty cache: the index is asked, nothing is downloaded),
and saves every answer of the service in tests/data/recorded/<interface>/<case>/:
answers.json (the requests in order: method, URL, status, type, body file), the bodies
(gzipped above 64 kB) and expected.json, the index answer the code wrote for them. The
tests serve the answers again and the code must write expected.json byte for byte.
An error recipe asks a layer that does not exist (YEARS) and records the service's error
answer instead: no expected.json, the exception raised in answers.json ("raises").
Chosen tiles lie at the edge of the data, so the answers stay small. Requests go one at
a time (a WFS listing's year layers too, which a search asks in parallel: the tests compare
those as a set) with the app's User-Agent (cache.http_headers()). The licences of the
answers are in tests/data/recorded/README.md.
"""

import argparse
import datetime
import gzip
import json
import mimetypes
import os
import shutil
import sys
import tempfile
from urllib.parse import urlsplit

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sources as src  # noqa: E402

OUT = os.path.join(ROOT, "tests", "data", "recorded")
GZIP_ABOVE = 64_000

# recipe: (interface, case, source, layer, lat, lon of the 0.25° tile's south-west corner)
RECIPES = {
    "wfs-geoportal": ("wfs", "geoportal-nmt", "geoportal", "nmt", 54.75, 18.5),
    "stac-swisstopo": ("stac", "swisstopo-swissalti3d", "swisstopo", "nmt", 47.75, 8.5),
    "stac-lgln": ("stac", "lgln-dgm1", "lower_saxony", "nmt", 52.75, 11.5),
    "tnm-1m": ("tnm", "dem1m", "usa", "nmt", 48.75, -95.25),
    "tnm-ifsar": ("tnm", "ifsar5m", "alaska_ifsar", "nmt", 59.75, -141.0),
    # USGS's OPR DEMs (tnm.OprBlocks) at the Oregon cove (docs/usa-data.md): one survey of 0.5 m UTM tiles; with an
    # extract of WESM (wesm.csv: the header and the rows of the answer's surveys, recorded apart: _wesm_extract)
    "tnm-opr": ("tnm", "opr", "usa_opr", "nmt", 44.75, -124.25),
    "wfs-geoportal-error": ("wfs", "geoportal-error", "geoportal", "nmt", 54.75, 18.5),
    # LidarBC (British Columbia): its FeatureServer (layers 6 and 5), then the bucket listed under the sheets it names
    "arcgis-lidarbc": ("arcgis", "lidarbc-dem", "british_columbia", "nmt", 48.25, -124.5),
    # Sardinia: its WFS of the coastal lidar's tiles (GeoJSON, footprints in EPSG:32632) over Cala Gonone
    "wfs-sardinia": ("wfs", "sardinia-dtm", "sardinia", "nmt", 40.25, 9.5),
    # Mexico: INEGI's JSON of one sheet per request (InegiSheets: no 0.25° tile), the sheet at the point (El Potrero
    # Chico, G14C15B2) and its western neighbour
    "inegi-mexico": ("inegi", "mexico-dtm", "mexico", "nmt", 25.95, -100.473),
    # Tuscany: the cartoteca's WFS of the lidar sheets (GML, footprints in EPSG:3003) at the Umbrian border by
    # Cortona: surveys of both owners, 1 m and 2 m, sheets of more than one survey
    "wfs-tuscany": ("wfs", "tuscany-lidar", "tuscany", "nmt", 43.0, 12.0),
    # USGS's 1 m DEM files the TNM index does not list (sources/layers/tnmbucket.py): the bucket's listing of two
    # projects and the index over their boxes (BUCKET1M); no 0.25° tile (the corner is the first box's), its own test
    # (tests/test_usa_unlisted.py)
    "bucket1m-usgs": ("bucket1m", "usgs-1m", "usa", "nmt", 39.9, -111.2),
}
# The projects of the bucket and the boxes of the index (west, south, east, north) the recipe bucket1m-usgs asks, in
# the list's order: one whose single unlisted file has a name without a zone that its listed files give, and one the
# index does not list at all (its names carry the zone); no header read (GDAL's requests are not recorded). One
# request at a time, so answers.json is in the order the test asks again
BUCKET1M = {"projects": ["ME_Umbagog_2016", "UT_StrawberryRiver_2019"],
            "regions": [[-111.2, 39.9, -110.85, 40.15], [-68.5, 45.65, -67.95, 46.25]]}
# The year layers a WFS recipe asks instead of those of the capabilities (none: GetFeature only)
YEARS = {"wfs-geoportal-error": ["gugik:SkorowidzNMT1900"]}


def _extension(content_type: str) -> str:
    kind = content_type.split(";")[0].strip()
    if "json" in kind:
        return ".json"
    if "xml" in kind or "gml" in kind:
        return ".xml"
    return mimetypes.guess_extension(kind) or ".bin"


def record(recipe: str, lat: float, lon: float, out: str = OUT) -> str:
    interface, case, sid, kind, _, _ = RECIPES[recipe]
    layer = src.members_of(getattr(src.SOURCES[sid], kind))[0]  # a stack: its first member (usa: the 1 m DEM)
    folder = os.path.join(out, interface, case)
    answers = []
    original = requests.Session.send  # every request of requests and pystac-client passes it

    def recording(session, prepared, **kwargs):
        response = original(session, prepared, **kwargs)
        n = len(answers) + 1
        content_type = response.headers.get("content-type", "")
        body, name = response.content, f"{n:03d}{_extension(content_type)}"
        if len(body) > GZIP_ABOVE:
            body, name = gzip.compress(body, mtime=0), name + ".gz"
        with open(os.path.join(folder, name), "wb") as f:
            f.write(body)
        answers.append({"method": prepared.method, "url": prepared.url, "status": response.status_code,
                        "content_type": content_type, "body": name})
        return response

    if os.path.isdir(folder):
        shutil.rmtree(folder)
    os.makedirs(folder)
    cache_dir = tempfile.mkdtemp(prefix="record-")
    case = {"source": sid, "layer": kind, "lat": lat, "lon": lon}
    years, raises = YEARS.get(recipe), None
    if years:
        case["years"] = years
        layer = with_years(layer, years)
    listing = getattr(layer.index, "listing", None)
    if hasattr(listing, "threads"):  # a WFS listing's year layers one after another: answers.json in their order
        listing.threads = 1
    requests.Session.send = recording
    if interface == "bucket1m":
        try:
            case.update(BUCKET1M)
            expected = _bucket1m(cache_dir)
        finally:
            requests.Session.send = original
        with open(os.path.join(folder, "expected.json"), "wb") as f:
            f.write(expected)
        raises = "-"  # done: no 0.25° tile below
    elif isinstance(layer, src.InegiSheets):
        try:
            case["sheets"], expected = _inegi_sheets(layer, cache_dir, lat, lon)
        finally:
            requests.Session.send = original
        with open(os.path.join(folder, "expected.json"), "wb") as f:
            f.write(expected)
        raises = "-"  # done: no 0.25° tile below
    try:
        if raises is None:
            layer.update_index_tile(cache_dir, lat, lon)
    except requests.RequestException as e:
        if not years:
            raise
        raises = type(e).__name__
    finally:
        requests.Session.send = original
    if raises == "-":
        raises = None
    elif raises is None:
        with open(layer.index_path(cache_dir, lat, lon), "rb") as f:
            expected = f.read()
        with open(os.path.join(folder, "expected.json"), "wb") as f:
            f.write(expected)
    shutil.rmtree(cache_dir, ignore_errors=True)
    if recipe == "tnm-opr" and raises is None:
        _wesm_extract(folder, expected)
    hosts = sorted({"{0.scheme}://{0.netloc}".format(urlsplit(a["url"])) for a in answers})
    with open(os.path.join(folder, "answers.json"), "w", encoding="utf-8") as f:
        json.dump({"recipe": recipe, "recorded": datetime.date.today().isoformat(),
                   "case": case, **({"raises": raises} if raises else {}),
                   "hosts": hosts, "answers": answers}, f, indent=1)
        f.write("\n")
    size = sum(os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder))
    if raises:
        result = f"raised {raises}"
    else:  # expected exists only when nothing was raised
        listed = json.loads(expected)
        result = f"{len(listed['sheets'] if 'sheets' in listed else listed.get('items', listed))} listed"
    return f"{recipe}: {len(answers)} answers, {result}, {size / 1e3:.0f} kB"


def _inegi_sheets(layer, cache_dir: str, lat: float, lon: float):
    """The sheets of an InegiSheets layer at a point and west of it asked (InegiIndex.answer); (their names, the
    cached answers as one JSON {sheet: items}, as the test reads them back)."""
    from sources.layers.inegi import inegi_sheet
    (w, h), (x0, y0) = layer.index.cell, layer.index.origin
    i, j = int((lon - x0) // w), int((lat - y0) // h)
    names = [inegi_sheet(i, j), inegi_sheet(i - 1, j)]
    found = {}
    for name in names:
        layer.index.answer(cache_dir, name, "all")
        with open(layer.index.answer_path(cache_dir, name), encoding="utf-8") as f:
            found[name] = json.load(f)
    return names, json.dumps(found, sort_keys=True).encode()


def _bucket1m(cache_dir: str) -> bytes:
    """The list of the unlisted 1 m files of BUCKET1M's projects and boxes, made as a renewal makes it
    (tnmbucket.make_unlisted); its items as JSON, one a line, as the test reads them back."""
    from sources.layers import tnmbucket
    out = os.path.join(cache_dir, "unlisted.json")
    tnmbucket.make_unlisted(cache_dir, out=out, regions=[tuple(box) for box in BUCKET1M["regions"]],
                            projects=BUCKET1M["projects"], log=lambda text: None, at_once=1)
    items, _ = tnmbucket.read_list(out)
    return ('{"items": [\n' + ",\n".join(json.dumps(item) for item in items) + "\n]}\n").encode()


def _wesm_extract(folder: str, expected: bytes):
    """wesm.csv beside an OPR case: WESM's header and the rows whose sourcedem_link holds a file of the answer (one
    request, not part of the cassette: the index's test asks only the index), read by tests/test_opr.py. A tool path
    run by hand only (it needs the network), with no test of its own: checked by recording the case (2026-11-27, one
    row) and by test_recorded_answer_with_wesm reading what it wrote."""
    import csv
    import io

    import cache
    from sources.layers import oprsurveys
    response = requests.get(oprsurveys.WESM_URL, headers=cache.http_headers(), timeout=120)
    response.raise_for_status()
    text = response.content.decode("utf-8-sig")
    wesm = oprsurveys.Wesm(oprsurveys.parse_wesm(text))
    names = {wesm.survey_of(item["url"])["workunit"] for item in json.loads(expected)["sheets"]
             if wesm.survey_of(item["url"])}
    reader = csv.reader(io.StringIO(text))
    header = next(reader)
    rows = [row for row in reader if row and row[header.index("workunit")] in names]
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([header] + rows)
    with open(os.path.join(folder, "wesm.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(out.getvalue())


def with_years(layer, years):
    """A copy of a WFS sheet layer that asks these year layers and not the capabilities."""
    copy = src.SheetTiles(layer.description, layer.index_url, layer.prefix, layer.folder, layer.native_res,
                          layer.min_res)
    copy.index.listing._years = list(years)
    return copy


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("recipes", nargs="*", help=f"of {', '.join(RECIPES)} (default: all)")
    parser.add_argument("--lat", type=float, help="the tile's south-west corner instead of the recipe's")
    parser.add_argument("--lon", type=float)
    parser.add_argument("--out", default=OUT)
    args = parser.parse_args()
    unknown = set(args.recipes) - set(RECIPES)
    if unknown:
        parser.error(f"no recipe {', '.join(sorted(unknown))}")
    for recipe in args.recipes or list(RECIPES):
        lat = args.lat if args.lat is not None else RECIPES[recipe][4]
        lon = args.lon if args.lon is not None else RECIPES[recipe][5]
        print(record(recipe, lat, lon, args.out))


if __name__ == "__main__":
    from progress import utf8_output
    utf8_output()  # redirected output in UTF-8, not the Windows code page (no "²" there)
    main()
