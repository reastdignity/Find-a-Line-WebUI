"""
The place map's first view pinned, for the tests and tools that open a page with it (the new search, Edit & run again,
Search a cell, the OSM page, the highline layer, the kit's search page). The map opens at the view this browser kept
last (localStorage "findaline.map.view", viewer/src/app/startView.ts), else at the city of the browser's time zone at
zoom 6, else at the whole world at zoom 2: a fresh browser profile opens at Warsaw on one machine and at the world on
CI. A test or tool pins it to Żabi Koń at zoom 13 through this one helper, so it opens where every test and screenshot
opened before the remembered view (`PlaceMap`'s old `START`) on every machine.

- KEY: the page's key (startView.ts VIEW_KEY), JSON {"lat", "lon", "zoom"};
- VIEW: Żabi Koń at zoom 13 as that JSON;
- SCRIPT: an init script that leaves VIEW under KEY (Playwright's `add_init_script`, or a test page's stub script, which
  runs before app.js); with storage blocked it does nothing, and the map opens at the zone or the world.

The pin runs at every load of the document, so a map moved in a test opens at Żabi Koń again after a reload; a hash
change inside one document keeps the moved view (the user's D9). tests/test_start_view.py checks that the page reads
this JSON as Żabi Koń at zoom 13; its own tests of the start open unpinned.
"""

import json

KEY = "findaline.map.view"  # viewer/src/app/startView.ts VIEW_KEY
VIEW = {"lat": 50.1559508, "lon": 19.7562722, "zoom": 13}  # Żabi Koń, the map's start before the remembered view
SCRIPT = f"try {{ localStorage.setItem({json.dumps(KEY)}, {json.dumps(json.dumps(VIEW))}); }} catch (e) {{}}\n"
