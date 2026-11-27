"""The place map's time-zone table (viewer/src/app/zonePlaces.json, tools/zone_places.py): the committed file is the
installed tzdata's, byte for byte, so it fails after a tzdata upgrade until the tool is run again; both coordinate
forms of zone.tab, an old name through a link, and no place for a zone of none (the map opens at the world)."""

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import zone_places  # noqa: E402


def test_tool_needs_the_standard_library_only():
    """tools/zone_places.py imports the standard library only, its `__main__` block too (tzdata is read as a package's
    files, never imported): it runs before `uv sync --group ...` and without the project's modules."""
    import ast
    with open(os.path.join(REPO, "tools", "zone_places.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    imported = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
    assert imported and imported <= set(sys.stdlib_module_names), sorted(imported - set(sys.stdlib_module_names))


def test_committed_table_is_tzdata():
    """zonePlaces.json is a fresh table of the installed tzdata, in its one byte form (LF, sorted)."""
    with open(zone_places.OUT, "rb") as f:
        committed = f.read()
    fresh = zone_places.text(zone_places.table()).encode("utf-8")
    assert committed == fresh, "run `uv run tools/zone_places.py` after a tzdata upgrade, then rebuild viewer/dist"
    assert b"\r" not in committed


def test_both_coordinate_forms():
    """zone.tab's two ISO 6709 forms, each read as degrees and rounded to 0.01."""
    assert zone_places.degrees("+5215+02100") == (52.25, 21.0)  # Europe/Warsaw: DDMM
    assert zone_places.degrees("+404251-0740023") == (40.71, -74.01)  # America/New_York: DDMMSS
    assert zone_places.degrees("-3352+15113") == (-33.87, 151.22)  # Australia/Sydney: south and east
    assert zone_places.degrees("+513030-0000731") == (51.51, -0.13)  # Europe/London
    places = zone_places.table()
    assert places["Europe/Warsaw"] == (52.25, 21.0)
    assert places["America/New_York"] == (40.71, -74.01)
    for bad in ("+5215", "5215+02100", "+5215+0210", "+52150+021000"):
        try:
            zone_places.degrees(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} read as a pair")


def _countries() -> dict:
    """zone.tab's zone -> its country code."""
    from importlib import resources
    rows = resources.files("tzdata").joinpath("zoneinfo", "zone.tab").read_text(encoding="utf-8").splitlines()
    return {row.split("\t")[2]: row.split("\t")[0] for row in rows if row and not row.startswith("#")}


def test_old_names_through_links():
    """The old names browsers still give (Chromium's ICU: Asia/Calcutta, Europe/Kiev) have their zone's place; CLDR's
    spellings whose tzdata link leads to a zone merged into another country's land in their own country (OWN_ZONE)."""
    places, sources, countries = zone_places.table(), zone_places.sources(), _countries()
    assert places["Asia/Calcutta"] == places["Asia/Kolkata"]
    assert places["Europe/Kiev"] == places["Europe/Kyiv"]
    assert places["US/Eastern"] == places["America/New_York"]
    # a name of zone.tab that tzdata.zi makes a link (Europe/Amsterdam -> Europe/Brussels) keeps its own place
    assert places["Europe/Amsterdam"] != places["Europe/Brussels"]
    own = {"Africa/Asmera": ("Africa/Asmara", "ER", "Africa/Nairobi"),
           "America/Coral_Harbour": ("America/Atikokan", "CA", "America/Panama"),
           "Pacific/Truk": ("Pacific/Chuuk", "FM", "Pacific/Port_Moresby"),
           "Pacific/Yap": ("Pacific/Chuuk", "FM", "Pacific/Port_Moresby"),
           "Pacific/Ponape": ("Pacific/Pohnpei", "FM", "Pacific/Guadalcanal")}
    for name, (zone, country, merged_into) in own.items():
        assert sources[name] == zone and countries[zone] == country, name
        assert places[name] == places[zone] != places[merged_into], name
    assert zone_places.OWN_ZONE == {name: zone for name, (zone, _, _) in own.items()}


def test_every_zone_edge_reports_lands_in_its_country():
    """Every zone name Edge reports (Intl.supportedValuesOf: CLDR's spellings) is in the table, at a zone.tab zone of the
    country ICU gives that name (Intl.Locale's getTimeZones per region of tzdata's iso3166.tab).

    It reads the installed Edge's time-zone data (its ICU), which Edge's own updates change: a zone Edge adds or
    reassigns can fail it with no change of code. Then look at OWN_ZONE (and run the tool after a tzdata upgrade)."""
    from importlib import resources
    from test_web import EDGE, _playwright
    if not os.path.exists(EDGE) or not _playwright():
        import pytest
        pytest.skip("needs Microsoft Edge and Playwright (group ui)")
    from playwright.sync_api import sync_playwright
    rows = resources.files("tzdata").joinpath("zoneinfo", "iso3166.tab").read_text(encoding="utf-8").splitlines()
    codes = sorted({row.split("\t")[0] for row in rows if row and not row.startswith("#")})
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            found = browser.new_page().evaluate("""(codes) => { const region = {};
                for (const code of codes) for (const zone of new Intl.Locale('und-' + code).getTimeZones?.() ?? [])
                  (region[zone] = region[zone] || []).push(code);
                return {zones: Intl.supportedValuesOf('timeZone'), region}; }""", codes)
        finally:
            browser.close()
    sources, countries = zone_places.sources(), _countries()
    assert len(found["zones"]) > 400, len(found["zones"])
    assert [z for z in found["zones"] if z not in sources] == []
    wrong = {z: (sources[z], countries[sources[z]], found["region"].get(z)) for z in found["zones"]
             if [countries[sources[z]]] != found["region"].get(z)}
    assert wrong == {}, wrong


def test_no_place_for_zones_of_none():
    """UTC and the Etc zones have no place: the map opens at the whole world."""
    with open(zone_places.OUT, encoding="utf-8") as f:
        committed = json.load(f)
    for zone in ("UTC", "Etc/UTC", "Etc/GMT", "Etc/GMT+1", "Etc/GMT-14", "GMT", "Factory"):
        assert zone not in committed
    assert all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in committed.values())
    assert committed["Europe/Warsaw"] == [52.25, 21.0]
