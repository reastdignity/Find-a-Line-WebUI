"""
The place map's time-zone table: the main city of every IANA time zone, for the map's first view on a first visit
(viewer/src/app/startView.ts: the browser's zone, `Intl.DateTimeFormat().resolvedOptions().timeZone`, at zoom 6).

Reads the installed tzdata package (a dependency of the project already): the coordinates of `zoneinfo/zone.tab`
(ISO 6709, `+DDMM+DDDMM` or `+DDMMSS+DDDMMSS`: Europe/Warsaw `+5215+02100` is 52.25, 21.0), and the links of its
`tzdata.zi` to those zones, as `accounts._zones` takes them (the old names browsers still give: Asia/Calcutta,
Europe/Kiev). A zone of no place (UTC, Etc/GMT+1) is not in the table: the map opens at the whole world.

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


def table() -> dict:
    """{zone: (lat, lon)} of the installed tzdata: zone.tab's rows, then the links of tzdata.zi whose target is one
    of them (a name of zone.tab keeps its own place)."""
    folder = resources.files("tzdata").joinpath("zoneinfo")
    places = {}
    for line in folder.joinpath("zone.tab").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            _, coords, zone = line.split("\t")[:3]
            places[zone] = degrees(coords)
    for line in folder.joinpath("tzdata.zi").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "L" and parts[1] in places:  # L <target> <link>
            places.setdefault(parts[2], places[parts[1]])
    return places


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
    sys.path.insert(0, HERE)
    from progress import utf8_output
    utf8_output()  # redirected output in UTF-8, not the Windows code page (a path may hold any letter)
    main()
