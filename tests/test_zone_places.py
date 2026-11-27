"""The place map's time-zone table (viewer/src/app/zonePlaces.json, tools/zone_places.py): the committed file is the
installed tzdata's, byte for byte, so it fails after a tzdata upgrade until the tool is run again; both coordinate
forms of zone.tab, an old name through a link, and no place for a zone of none (the map opens at the world)."""

import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import zone_places  # noqa: E402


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


def test_old_names_through_links():
    """The old names browsers still give (Chromium's ICU: Asia/Calcutta, Europe/Kiev) have their zone's place."""
    places = zone_places.table()
    assert places["Asia/Calcutta"] == places["Asia/Kolkata"]
    assert places["Europe/Kiev"] == places["Europe/Kyiv"]
    assert places["US/Eastern"] == places["America/New_York"]
    # a name of zone.tab that tzdata.zi makes a link (Europe/Amsterdam -> Europe/Brussels) keeps its own place
    assert places["Europe/Amsterdam"] != places["Europe/Brussels"]


def test_no_place_for_zones_of_none():
    """UTC and the Etc zones have no place: the map opens at the whole world."""
    with open(zone_places.OUT, encoding="utf-8") as f:
        committed = json.load(f)
    for zone in ("UTC", "Etc/UTC", "Etc/GMT", "Etc/GMT+1", "Etc/GMT-14", "GMT", "Factory"):
        assert zone not in committed
    assert all(-90 <= lat <= 90 and -180 <= lon <= 180 for lat, lon in committed.values())
    assert committed["Europe/Warsaw"] == [52.25, 21.0]
