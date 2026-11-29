"""
The place map's time-zone table: the main city of every IANA time zone, for the map's first view on a first visit
(viewer/src/app/startView.ts: the browser's zone, `Intl.DateTimeFormat().resolvedOptions().timeZone`, at zoom 6).

Reads the installed tzdata package (a dependency of the project already; the standard library otherwise): the
coordinates of `zoneinfo/zone.tab` (ISO 6709, `+DDMM+DDDMM` or `+DDMMSS+DDDMMSS`: Europe/Warsaw `+5215+02100` is 52.25,
21.0), and the links of its `tzdata.zi` to those zones (the old names browsers still give: Asia/Calcutta, Europe/Kiev),
except the names of OWN_ZONE: CLDR's spellings (what Chromium's and Edge's Intl report) whose tzdata link leads to the
zone they were merged into, in another country (Africa/Asmera to Nairobi), each placed at its own country's zone.tab
zone instead. A zone of no place (UTC, Etc/GMT+1) is not in the table: the map opens at the whole world.

Writes viewer/src/app/zonePlaces.json, `{zone: [lat, lon]}` rounded to 0.01 degrees, one zone per line in sorted order,
LF line endings (.gitattributes keeps them): one byte form on every system. tests/test_zone_places.py compares it
with a fresh table, so it fails after a tzdata upgrade until this is run again:

    uv run tools/zone_places.py

Then rebuild viewer/dist (`cd viewer; node build.mjs`: the table is bundled into app.js).
"""

import json
import os
import re
from importlib import resources

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "viewer", "src", "app", "zonePlaces.json")
# ISO 6709 as zone.tab writes it: sign, degrees, minutes, optional seconds; latitude then longitude
_COORDS = re.compile(r"^([+-])(\d{2})(\d{2})(\d{2})?([+-])(\d{3})(\d{2})(\d{2})?$")
# CLDR's spelling -> the zone.tab zone of its own place: names a browser reports (Edge's Intl.supportedValuesOf, or a
# CLDR alias of one) whose tzdata link leads to the zone they were merged into, in another country (tzdata.zi:
# Africa/Asmera -> Africa/Nairobi, Kenya). tests/test_zone_places.py checks every name Edge reports against ICU's
# country of it.
OWN_ZONE = {
    "Africa/Asmera": "Africa/Asmara",             # Eritrea, not Nairobi (Kenya)
    "America/Coral_Harbour": "America/Atikokan",  # Canada, not Panama
    "Pacific/Ponape": "Pacific/Pohnpei",          # Micronesia, not Guadalcanal (Solomon Islands)
    "Pacific/Truk": "Pacific/Chuuk",              # Micronesia, not Port Moresby (Papua New Guinea)
    "Pacific/Yap": "Pacific/Chuuk",               # Micronesia (zone.tab: "Chuuk/Truk, Yap"), not Port Moresby
}


def degrees(text: str) -> tuple:
    """(lat, lon) in degrees of an ISO 6709 pair of zone.tab, rounded to 0.01 (`+5215+02100` -> (52.25, 21.0))."""
    found = _COORDS.match(text)
    if not found:
        raise ValueError(f"not an ISO 6709 pair of zone.tab: {text!r}")
    lat_sign, lat_d, lat_m, lat_s, lon_sign, lon_d, lon_m, lon_s = found.groups()

    def value(sign, d, m, s):
        v = int(d) + int(m) / 60 + int(s or 0) / 3600
        return round(-v if sign == "-" else v, 2) + 0.0  # + 0.0: no "-0.0"

    return value(lat_sign, lat_d, lat_m, lat_s), value(lon_sign, lon_d, lon_m, lon_s)


def _zone_tab() -> dict:
    """zone.tab's zone -> its (lat, lon)."""
    places = {}
    for line in resources.files("tzdata").joinpath("zoneinfo", "zone.tab").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            _, coords, zone = line.split("\t")[:3]
            places[zone] = degrees(coords)
    return places


def sources() -> dict:
    """{name: the zone.tab zone whose place it takes}: zone.tab's zones themselves, the links of tzdata.zi whose target
    is one of them (a name of zone.tab keeps its own place), and OWN_ZONE's names at their own zone."""
    zones = _zone_tab()
    found = {zone: zone for zone in zones}
    for line in resources.files("tzdata").joinpath("zoneinfo", "tzdata.zi").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "L" and parts[1] in zones:  # L <target> <link>
            found.setdefault(parts[2], parts[1])
    for name, zone in OWN_ZONE.items():
        if zone not in zones:
            raise ValueError(f"OWN_ZONE: {zone} is not a zone of zone.tab")
        found[name] = zone
    return found


def table() -> dict:
    """{name: (lat, lon)} of the installed tzdata: each name of `sources` at its zone.tab zone's place."""
    zones = _zone_tab()
    return {name: zones[zone] for name, zone in sources().items()}


def text(places: dict) -> str:
    """The JSON file's text: one zone per line, in sorted order, LF."""
    rows = [f"  {json.dumps(zone)}: [{json.dumps(lat)}, {json.dumps(lon)}]"
            for zone, (lat, lon) in sorted(places.items())]
    return "{\n" + ",\n".join(rows) + "\n}\n"


def main():
    places = table()
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text(places))
    print(f"{OUT}: {len(places)} zones")


if __name__ == "__main__":
    import sys
    for stream in (sys.stdout, sys.stderr):  # UTF-8 when redirected (progress.utf8_output, inline: stdlib only)
        stream.reconfigure(encoding="utf-8", errors="replace")
    main()
