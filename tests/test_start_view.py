"""The place map's first view (viewer/src/app/startView.ts, PlaceMap; the user's picks D3, D4, D8-D11 of 2026-11-26):
the view this browser kept last (localStorage "findaline.map.view", kept on every `moveend` of every place map), else
the main city of the browser's time zone at zoom 6 (zonePlaces.json), else the whole world at zoom 2.

- Node units of startView.ts: the kept view validated, the order of the start, both coordinate forms and a link through
  the bundled table, a zone of no place, storage and Intl that throw, the kept text always one the page takes again;
- the pin helper (tools/start_view.py): its key and JSON are what the page reads as Żabi Koń at zoom 13;
- the pages, unpinned, in Playwright's Edge over the app's page with test_shell_c's stubs on a real server: fresh
  contexts in three time zones; a moved map kept for the next new search and the OSM page, which keeps its own moves;
  the highline layer keeps its view and still opens at its own (the country, or the address's view); Edit & run again
  of a point and of a drawn area moves as before with a kept zoom of 6; storage blocked; a click on a copy of the
  world gives a longitude within ±180.

Run from PowerShell (headless Edge prints nothing from Git Bash: .claude/rules/browser-tests.md)."""

import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools"))
import start_view  # noqa: E402
from test_viewer import VIEWER, run_ts  # noqa: E402
from test_web import EDGE, WAIT, _playwright, _server  # noqa: E402

node = pytest.mark.skipif(shutil.which("node") is None or not os.path.isdir(os.path.join(VIEWER, "node_modules", "esbuild")),
                          reason="needs Node and `npm install` in viewer/")
browser_test = pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(),
                                  reason="needs Microsoft Edge and Playwright (group ui)")

# Storage that throws at every access, and a time zone the test chooses (Intl stubbed), for the Node units
STORAGE = """
const stored = {};
const memory = {getItem: (k) => k in stored ? stored[k] : null, setItem: (k, v) => { stored[k] = String(v); }};
const blocked = {getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); }};
const RealDTF = Intl.DateTimeFormat;
const zoneIs = (zone) => { Intl.DateTimeFormat = function () { return {resolvedOptions: () => ({timeZone: zone})}; }; };
const zoneThrows = () => { Intl.DateTimeFormat = function () { throw new Error("no Intl"); }; };
const fakeMap = (lat, lng, zoom) => { const on = {}; return {on: (e, f) => { on[e] = f; }, fire: (e) => on[e] && on[e](),
  getCenter: () => ({lat, lng}), getZoom: () => zoom}; };
"""


@node
def test_kept_view_validated(tmp_path):
    """parseKept: finite numbers, |lat| <= 85, the longitude wrapped into [-180, 180), zoom 1-21 (a fractional one
    kept); anything else (NaN, out of range, broken JSON, a missing field, a string number) is null."""
    good = ['{"lat": 50.1559508, "lon": 19.7562722, "zoom": 13}', '{"lat": -85, "lon": 180, "zoom": 1}',
            '{"lat": 46, "lon": 370, "zoom": 12.5}', '{"lat": 0, "lon": -540, "zoom": 21, "extra": 1}']
    bad = ['{"lat": NaN, "lon": 1, "zoom": 3}', '{"lat": 85.01, "lon": 1, "zoom": 3}', '{"lat": 1, "lon": 1, "zoom": 0}',
           '{"lat": 1, "lon": 1, "zoom": 21.5}', '{"lat": 1, "lon": 1}', '{"lat": "1", "lon": 1, "zoom": 3}',
           '{"lat": 1, "lon": 1e999, "zoom": 3}', '{"lat": 1, "lon": null, "zoom": 3}', '[1, 2, 3]', '"text"', '42',
           'null', '{lat: 1}', '{"lat": 1, "lon": 2, "zoom": 3', '', None]
    found = run_ts(tmp_path, "app/startView", f"""
console.log(JSON.stringify({{good: {json.dumps(good)}.map(m.parseKept), bad: {json.dumps(bad)}.map(m.parseKept),
  wrap: [180, -180, 179.5, 190, -190, 360, 725].map(m.wrapLon)}}));""")
    assert found["good"] == [{"center": [50.1559508, 19.7562722], "zoom": 13}, {"center": [-85, -180], "zoom": 1},
                             {"center": [46, 10], "zoom": 12.5}, {"center": [0, -180], "zoom": 21}]
    assert found["bad"] == [None] * len(bad)
    assert found["wrap"] == [-180, -180, 179.5, -170, 170, 0, 5]


@node
def test_start_order_and_the_table(tmp_path):
    """startView: the kept view, else the zone's city at zoom 6, else the world at zoom 2 ([35, 10]); zoneView through
    the bundled table: zone.tab's DDMM form (Warsaw) and its DDMMSS form (New York), an old name through a link
    (Asia/Calcutta, Europe/Kiev), and no place for UTC, Etc/GMT+1, an unknown name or an object's own keys."""
    found = run_ts(tmp_path, "app/startView", """
const kept = m.parseKept('{"lat": 46.5, "lon": 7.9, "zoom": 11}');
const zones = ["Europe/Warsaw", "America/New_York", "Asia/Calcutta", "Asia/Kolkata", "Europe/Kiev", "UTC", "Etc/GMT+1",
               "Nowhere/City", "", "constructor", "__proto__", "toString"];
console.log(JSON.stringify({
  zones: zones.map((z) => m.zoneView(z)),
  order: [m.startView(kept, "Europe/Warsaw"), m.startView(null, "Europe/Warsaw"), m.startView(null, "UTC"),
          m.startView(null, ""), m.startView(null, null)],
  own: m.zoneView("Here/There", {"Here/There": [1.5, -2.5]}), key: m.VIEW_KEY, zoneZoom: m.ZONE_ZOOM, world: m.WORLD}));""")
    six = lambda lat, lon: {"center": [lat, lon], "zoom": 6}  # noqa: E731
    world = {"center": [35, 10], "zoom": 2}
    assert found["zones"] == [six(52.25, 21.0), six(40.71, -74.01), six(22.53, 88.37), six(22.53, 88.37),
                              six(50.43, 30.52)] + [None] * 7
    assert found["order"] == [{"center": [46.5, 7.9], "zoom": 11}, six(52.25, 21.0), world, world, world]
    assert found["own"] == six(1.5, -2.5) and found["zoneZoom"] == 6 and found["world"] == world
    assert found["key"] == start_view.KEY


@node
def test_storage_and_intl_that_throw(tmp_path):
    """firstView reads the storage and the zone at each call: a kept view wins; with storage that throws the zone's
    city (or the world when the zone is UTC or Intl throws); keepView writes at a move's `moveend` (after a
    `movestart`: a resize's pan fires none) a text parseKept takes again (latitude and zoom held in range, the
    longitude wrapped), never after the map's `unload`, and throws nothing when the storage does."""
    found = run_ts(tmp_path, "app/startView", STORAGE + """
const out = {};
globalThis.localStorage = memory;
zoneIs("America/New_York");
out.empty = m.firstView();
stored[m.VIEW_KEY] = '{"lat": 47.1, "lon": 11.2, "zoom": 9}';
out.kept = m.firstView();
stored[m.VIEW_KEY] = 'not json';
out.broken = m.firstView();
globalThis.localStorage = blocked;
out.blocked = [m.keptView(), m.firstView()];
zoneIs("UTC");
out.blockedUtc = m.firstView();
zoneThrows();
out.noIntl = [m.browserZone(), m.firstView()];
delete globalThis.localStorage;
out.noStorage = m.firstView();
Intl.DateTimeFormat = RealDTF;
globalThis.localStorage = memory;
const map = fakeMap(86, 370, 0);
m.keepView(map);
map.fire("movestart");
map.fire("moveend");
out.written = stored[m.VIEW_KEY];
out.readBack = m.parseKept(out.written);
const plain = fakeMap(50.5, -1.25, 7.5);
m.keepView(plain);
delete stored[m.VIEW_KEY];
plain.fire("moveend");  // a resize's pan: moveend without movestart
out.settle = stored[m.VIEW_KEY] ?? null;
plain.fire("movestart");
plain.fire("moveend");
out.plain = m.parseKept(stored[m.VIEW_KEY]);
delete stored[m.VIEW_KEY];
plain.fire("moveend");  // the same move's moveend once more (a late one): nothing
out.again = stored[m.VIEW_KEY] ?? null;
globalThis.localStorage = blocked;
let threw = false;
try { plain.fire("movestart"); plain.fire("moveend"); } catch (e) { threw = true; }
out.blockedWrite = threw;
globalThis.localStorage = memory;
const gone = fakeMap(10, 10, 5);
gone.getCenter = () => { throw new TypeError("the map is removed"); };
m.keepView(gone);
gone.fire("movestart");
gone.fire("unload");
threw = false;
try { gone.fire("moveend"); } catch (e) { threw = true; }
out.afterUnload = [threw, stored[m.VIEW_KEY] ?? null];
// each guard alone: a map that still answers after its unload keeps nothing (`gone`); a getCenter that throws with no
// unload throws nothing out of the handler (the try)
const answering = fakeMap(20, 20, 5);
m.keepView(answering);
answering.fire("movestart");
answering.fire("unload");
answering.fire("moveend");
out.answeringAfterUnload = stored[m.VIEW_KEY] ?? null;
const broken = fakeMap(30, 30, 5);
broken.getCenter = () => { throw new TypeError("no panes"); };
m.keepView(broken);
broken.fire("movestart");
threw = false;
try { broken.fire("moveend"); } catch (e) { threw = true; }
out.throwingCentre = [threw, stored[m.VIEW_KEY] ?? null];
// a moveend while the move still runs (a resize inside an animated pan) neither writes nor ends it: the move's own end
// (its animation over) is kept
const panning = fakeMap(40, 40, 7);
m.keepView(panning);
panning.fire("movestart");
panning._panAnim = {_inProgress: true};
panning.fire("moveend");
out.midPan = stored[m.VIEW_KEY] ?? null;
panning._panAnim._inProgress = false;
panning.getCenter = () => ({lat: 41, lng: 42});
panning.fire("moveend");
out.panEnd = m.parseKept(stored[m.VIEW_KEY]);
delete stored[m.VIEW_KEY];
const zooming = fakeMap(45, 45, 8);
m.keepView(zooming);
zooming.fire("movestart");
zooming._animatingZoom = true;
zooming.fire("moveend");
zooming.dragging = {moving: () => true};
zooming._animatingZoom = false;
zooming.fire("moveend");
out.midZoomOrDrag = stored[m.VIEW_KEY] ?? null;
zooming.dragging = {moving: () => false};
zooming.fire("moveend");
out.dragEnd = m.parseKept(stored[m.VIEW_KEY]);
console.log(JSON.stringify(out));""")
    assert found["empty"] == {"center": [40.71, -74.01], "zoom": 6}
    assert found["kept"] == {"center": [47.1, 11.2], "zoom": 9}
    assert found["broken"] == {"center": [40.71, -74.01], "zoom": 6}
    assert found["blocked"] == [None, {"center": [40.71, -74.01], "zoom": 6}]
    assert found["blockedUtc"] == {"center": [35, 10], "zoom": 2}
    assert found["noIntl"] == ["", {"center": [35, 10], "zoom": 2}]
    assert found["noStorage"] == {"center": [35, 10], "zoom": 2}
    assert json.loads(found["written"]) == {"lat": 85, "lon": 10, "zoom": 1}
    assert found["readBack"] == {"center": [85, 10], "zoom": 1}
    assert found["plain"] == {"center": [50.5, -1.25], "zoom": 7.5}
    assert found["settle"] is None and found["again"] is None  # only a move (movestart, then moveend) is kept
    assert found["blockedWrite"] is False
    assert found["afterUnload"] == [False, None]  # never after the map's unload (a late, debounced moveend)
    assert found["answeringAfterUnload"] is None  # `gone` alone: a map that still answers keeps nothing after unload
    assert found["throwingCentre"] == [False, None]  # the try alone: a throwing getCenter throws nothing out
    assert found["midPan"] is None and found["panEnd"] == {"center": [41, 42], "zoom": 7}  # the pan's own end kept
    assert found["midZoomOrDrag"] is None and found["dragEnd"] == {"center": [45, 45], "zoom": 8}


@node
def test_pin_helper_is_what_the_page_reads(tmp_path):
    """tools/start_view.py: SCRIPT run before the page leaves under KEY a JSON the page reads as Żabi Koń at zoom 13
    (the key and the shape of startView.ts); with storage that throws it throws nothing."""
    assert start_view.VIEW == {"lat": 50.1559508, "lon": 19.7562722, "zoom": 13}
    found = run_ts(tmp_path, "app/startView", STORAGE + f"""
globalThis.localStorage = memory;
{start_view.SCRIPT}
const read = m.keptView();
globalThis.localStorage = blocked;
let threw = false;
try {{ {start_view.SCRIPT} }} catch (e) {{ threw = true; }}
console.log(JSON.stringify({{read, keys: Object.keys(stored), threw}}));""")
    assert found == {"read": {"center": [50.1559508, 19.7562722], "zoom": 13}, "keys": [start_view.KEY], "threw": False}


# ---- The pages, unpinned ---------------------------------------------------------------------------------------------

POINT_JOB = {"params": {"lat": 49.2, "lon": 20.07, "radius": 1000}, "geometry": None}
DRAWN_JOB = {"params": {}, "geometry": {"type": "Polygon", "coordinates": [[[19.95, 49.22], [20.0, 49.22], [20.0, 49.25],
                                                                            [19.95, 49.25], [19.95, 49.22]]]}}
VIEW = "() => { const m = window.FINDALINE_PLACE.map, c = m.getCenter(); return [c.lat, c.lng, m.getZoom()]; }"
KEPT = "() => { try { return localStorage.getItem('findaline.map.view'); } catch (e) { return 'blocked'; } }"
BLOCKED = "Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }});"
NO_OSM = json.dumps({"regions": [], "extracts": []})
# The place map at its box's size (Leaflet keeps the size it last read until invalidateSize), and two frames drawn
SIZED = """() => { const p = window.FINDALINE_PLACE; if (!p) return false; const s = p.map.getSize(), c = p.map.getContainer();
  return c.clientWidth > 0 && s.x === c.clientWidth && s.y === c.clientHeight; }"""
FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))"
# Once the place map is built, a 1 px transparent border on its right and bottom (the CSSOM, which the CSP allows): its
# size settles after the build, and an odd size becomes even (window.BUILT: the size it was built at)
FLIP = """new MutationObserver(() => { const m = document.querySelector('.c-newmap.leaflet-container');
  if (!m || m.dataset.flip) return; m.dataset.flip = '1'; window.BUILT = [m.clientWidth, m.clientHeight];
  m.style.borderRight = m.style.borderBottom = '1px solid transparent'; })
  .observe(document, {childList: true, subtree: true, attributes: true, attributeFilter: ['class']});"""
CELL = {"params": {"min_length": 20, "max_length": 100, "resolution": 2.0},
        "geometry": {"type": "Polygon", "coordinates": [[[19.75, 50.15], [19.77, 50.15], [19.77, 50.16], [19.75, 50.16],
                                                         [19.75, 50.15]]]}}


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """A data folder with test_country_web's sample cube (Slovakia) and two finished searches to edit (a point, a drawn
    area) on a real server, the app's page with test_shell_c's stubs less the pin, and Playwright's Edge: (browser,
    the page's address, the jobs' ids, the cube's bounds)."""
    if not os.path.exists(EDGE) or not _playwright():
        pytest.skip("needs Microsoft Edge and Playwright (group ui)")
    from playwright.sync_api import sync_playwright
    from jobs import Jobs
    from test_country_web import sample_cube
    from test_shell_c import C_STUBS, stub_page
    stubs = C_STUBS.replace(start_view.SCRIPT, "")
    assert stubs != C_STUBS and start_view.KEY not in stubs  # the stubs pin it: these pages open unpinned
    data = tmp_path_factory.mktemp("start")
    sample_cube(data)
    jobs = Jobs(str(data))
    ids = {"point": jobs.add(POINT_JOB, "a point", None), "drawn": jobs.add(DRAWN_JOB, "a drawn area", None)}
    path = stub_page(data, "startview", stubs=stubs)
    with open(os.path.join(str(data), "countries", "slovakia", "cube", "cube.json"), encoding="utf-8") as f:
        bounds = json.load(f)["bounds_wgs84"]
    with _server(data) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            yield browser, f"http://127.0.0.1:{port}/{path}?ui=c", ids, bounds
        finally:
            browser.close()


def _context(site, zone: str = "Europe/Warsaw", script: str = "", **extra):
    """A fresh context in time zone `zone` (`script` run before the page's), the OSM page's lookup answered with none."""
    browser = site[0]
    ctx = browser.new_context(**{"viewport": {"width": 1400, "height": 900}, **extra}, timezone_id=zone,
                              reduced_motion="reduce")
    if script:
        ctx.add_init_script(script)
    ctx.route("**/api/osm?*", lambda route: route.fulfill(status=200, content_type="application/json", body=NO_OSM))
    return ctx


def _open(ctx, site, hash_: str):
    """A new page of the context at the app's `hash_`, once its place map is there; its page errors in `page.errors`."""
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)[:300]))
    page.goto(site[1] + hash_)
    page.wait_for_function("() => !!window.FINDALINE_PLACE && !!window.FINDALINE_PLACE.map.getContainer().clientWidth",
                           timeout=WAIT)
    return page


def _near(view, lat: float, lon: float, zoom: float, within: float = 0.02) -> bool:
    return abs(view[0] - lat) <= within and abs(view[1] - lon) <= within and view[2] == zoom


def _move(page, lat: float, lon: float, zoom: int):
    """The map moved (a programmatic move, as a fit), and kept: waits for the key to hold the new view. Away first: a
    setView to the view the map already shows is no move (no movestart), and keeps nothing."""
    page.evaluate(f"""() => {{ const m = window.FINDALINE_PLACE.map;
        m.setView([{lat}, {lon} + 1], {zoom}, {{animate: false}}); m.setView([{lat}, {lon}], {zoom}, {{animate: false}}); }}""")
    page.wait_for_function(f"""() => {{ const k = JSON.parse(localStorage.getItem('findaline.map.view') || 'null');
        return !!k && Math.abs(k.lat - {lat}) < 0.02 && Math.abs(k.lon - {lon}) < 0.02 && k.zoom === {zoom}; }}""",
                           timeout=WAIT)


@browser_test
def test_first_visit_opens_at_the_time_zone(site):
    """A fresh browser opens the new search at its time zone's city at zoom 6 (Warsaw, New York), and at the whole
    world at zoom 2 for a zone of no place (UTC)."""
    found = {}
    for zone in ("Europe/Warsaw", "America/New_York", "UTC"):
        ctx = _context(site, zone)
        try:
            page = _open(ctx, site, "#new")
            found[zone] = [page.evaluate("() => Intl.DateTimeFormat().resolvedOptions().timeZone"),
                           page.evaluate(VIEW), page.errors]
        finally:
            ctx.close()
    assert found["Europe/Warsaw"][0] == "Europe/Warsaw" and _near(found["Europe/Warsaw"][1], 52.25, 21.0, 6), found
    assert _near(found["America/New_York"][1], 40.71, -74.01, 6), found
    # at zoom 2 a pixel is 0.35 degrees: the map's size settling moves the centre by a pixel's fraction
    assert found["UTC"][0] in ("UTC", "Etc/UTC") and _near(found["UTC"][1], 35, 10, 2, within=0.7), found
    assert all(not errors for _, _, errors in found.values()), found


@browser_test
def test_moved_view_kept_for_the_new_search_and_the_osm_page(site):
    """A moved map is kept: the new search opens at it after a reload, the OSM page (#osm; the local app is an
    administrator) opens at it and looks up its centre, and a move there is kept for the next new search."""
    ctx = _context(site)
    try:
        page = _open(ctx, site, "#new")
        _move(page, 47.05, 11.35, 9)
        page.reload()
        page.wait_for_function("() => !!window.FINDALINE_PLACE", timeout=WAIT)
        reloaded = page.evaluate(VIEW)
        kept = json.loads(page.evaluate(KEPT))
        osm = _open(ctx, site, "#osm")
        osm.wait_for_function("() => /\\d/.test(document.querySelector('.c-osm .c-admin-tools .u-mono')?.textContent || '')",
                              timeout=WAIT)
        at_osm = osm.evaluate(VIEW)
        where = osm.text_content(".c-osm .c-admin-tools .u-mono")
        _move(osm, 45.83, 6.86, 10)
        again = _open(ctx, site, "#new").evaluate(VIEW)
        errors = page.errors + osm.errors
    finally:
        ctx.close()
    assert _near(reloaded, 47.05, 11.35, 9), reloaded
    assert set(kept) == {"lat", "lon", "zoom"} and kept["zoom"] == 9, kept
    assert _near(at_osm, 47.05, 11.35, 9), at_osm
    lat, lon = (float(v) for v in where.split(","))
    assert abs(lat - 47.05) < 0.02 and abs(lon - 11.35) < 0.02, where
    assert _near(again, 45.83, 6.86, 10), again
    assert errors == [], errors


@browser_test
@pytest.mark.parametrize("device", ["desktop", "phone"])
def test_kept_view_holds_over_reloads(site, device):
    """The kept view does not creep from load to load: a map whose size settles after it was built (here forced: a
    1 px border once it is built, odd sizes made even) pans by the difference of the rounded half sizes, a `moveend`
    with no `movestart`, which keeps nothing. The kept text after each of six reloads is the move's, to the byte, on a
    desktop and a phone's frame."""
    extra = {"viewport": {"width": 1401, "height": 901}} if device == "desktop" else {
        "viewport": {"width": 391, "height": 665}, "device_scale_factor": 3, "is_mobile": True, "has_touch": True}
    browser = site[0]
    ctx = browser.new_context(**extra, timezone_id="Europe/Warsaw", reduced_motion="reduce")
    ctx.add_init_script(FLIP)
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_function(SIZED, timeout=WAIT)
        _move(page, 47.05, 11.35, 9)
        moved = page.evaluate(KEPT)
        kept, sizes = [], []
        for _ in range(6):
            page.reload()
            page.wait_for_function(SIZED, timeout=WAIT)  # its ResizeObserver's invalidateSize done
            page.evaluate(FRAMES)
            kept.append(page.evaluate(KEPT))
            sizes.append(page.evaluate("() => [window.BUILT, [window.FINDALINE_PLACE.map.getSize().x, "
                                       "window.FINDALINE_PLACE.map.getSize().y]]"))
        errors = page.errors
    finally:
        ctx.close()
    assert all(built != settled for built, settled in sizes), sizes  # the size did settle after the build
    assert kept == [moved] * 6, (moved, kept)
    assert errors == [], errors


@browser_test
def test_resize_then_leaving_the_map_throws_nothing(site):
    """A window resized (Leaflet's own handler: invalidateSize with its moveend 200 ms later) and the map left at once
    (Home: NewSearch removes the map): the late moveend keeps nothing and throws nothing."""
    ctx = _context(site)
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_function(SIZED, timeout=WAIT)
        _move(page, 47.05, 11.35, 9)
        moved = page.evaluate(KEPT)
        page.set_viewport_size({"width": 1301, "height": 857})
        page.evaluate(FRAMES)  # Leaflet's resize handler ran (its frame), its moveend waits 200 ms
        page.evaluate("() => { location.hash = '#home'; }")
        page.wait_for_function("() => !document.querySelector('.c-placemap')", timeout=WAIT)
        page.evaluate("() => new Promise((done) => setTimeout(done, 600))")  # past the late moveend
        kept, errors = page.evaluate(KEPT), page.errors
    finally:
        ctx.close()
    assert errors == [], errors
    assert kept == moved, (moved, kept)


@browser_test
def test_resize_inside_an_animated_pan_keeps_its_end(site):
    """A resize inside an animated pan (the ResizeObserver's invalidateSize: a moveend with no movestart, while the pan
    runs) neither writes nor ends the move: the kept view is the pan's own end, the map's final centre."""
    ctx = _context(site)
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_function(SIZED, timeout=WAIT)
        _move(page, 47.05, 11.35, 9)
        during = page.evaluate("""async () => { const m = window.FINDALINE_PLACE.map, c = m.getContainer();
            m.panBy([300, 0]);  // an animated pan (a same-zoom fit, an arrow key, a drag's inertia)
            await new Promise((done) => m._panAnim.once('step', done));  // its first frame: the pan runs
            const running = !!m._panAnim._inProgress;
            c.style.borderRight = '2px solid transparent';  // the map 2 px narrower in the pan's middle
            m.invalidateSize();  // as the ResizeObserver
            return running; }""")
        page.wait_for_function("() => !window.FINDALINE_PLACE.map._panAnim._inProgress", timeout=WAIT)
        page.evaluate(FRAMES)
        final, kept, errors = page.evaluate(VIEW), json.loads(page.evaluate(KEPT)), page.errors
    finally:
        ctx.close()
    assert during, "the resize did not land inside the pan"
    assert abs(final[1] - 11.35) > 0.01, final  # the pan moved the map
    assert [kept["lat"], kept["lon"], kept["zoom"]] == final, (kept, final)
    assert errors == [], errors


@browser_test
@pytest.mark.parametrize("zone, size", [("UTC", (1920, 1080)), ("Pacific/Fiji", (1400, 900)),
                                        ("Pacific/Auckland", (1920, 1080))])
def test_map_view_box_is_a_box_on_the_globe(site, zone, size):
    """"Use the map view" and "Sea cliffs" take PlaceMap.viewBox: at the world start on a wide screen and at a zoom-6
    start across the antimeridian (Fiji, Auckland) its box is one area.box_bounds takes (the centre moved into
    [-180, 180), both edges held within ±180; a view of 360° or more is -180 to 180)."""
    import area
    ctx = _context(site, zone, viewport={"width": size[0], "height": size[1]})
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_function(SIZED, timeout=WAIT)
        page.wait_for_selector(".s-card[data-goal=sea]", timeout=WAIT)
        view = page.evaluate(VIEW)
        box = page.evaluate("() => window.FINDALINE_PLACE.viewBox()")
        bounds = page.evaluate("() => { const b = window.FINDALINE_PLACE.map.getBounds(); return [b.getWest(), b.getEast()]; }")
        page.click(".s-card[data-goal=sea]")
        page.wait_for_function("() => window.FINDALINE_SEARCH && window.FINDALINE_SEARCH.mode === 'cliffs'", timeout=WAIT)
        limit = page.locator(".s-within input").input_value()
        errors = page.errors
    finally:
        ctx.close()
    assert view[2] == (2 if zone == "UTC" else 6), view
    assert bounds[0] < -180 or bounds[1] > 180, bounds  # the map's own view crosses ±180 here
    south, west, north, east = area.box_bounds(box)  # raises box_range when not a box on the globe
    assert area.box_bounds(limit) == (south, west, north, east), (limit, box)
    if bounds[1] - bounds[0] >= 360:
        assert (west, east) == (-180, 180), box
    else:  # the view's centre moved by whole turns, an edge beyond ±180 held there
        centre = (bounds[0] + bounds[1]) / 2
        turns = round(((centre + 180) % 360 - 180 - centre) / 360)
        assert abs(west - max(-180, bounds[0] + 360 * turns)) < 1e-4 and abs(east - min(180, bounds[1] + 360 * turns)) < 1e-4, (box, bounds)
    assert errors == [], errors


@browser_test
def test_click_after_a_pan_across_the_antimeridian(site):
    """A drag across the antimeridian at zoom 4 jumps back to the main copy of the world (worldCopyJump, as the
    coverage map): a click then sets the marker under the pointer, inside the map's box, at a longitude within ±180."""
    ctx = _context(site, "UTC")
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_selector(".s-panel", timeout=WAIT)
        page.wait_for_function(SIZED, timeout=WAIT)
        _move(page, 0, 170, 4)
        box = page.evaluate("() => { const r = window.FINDALINE_PLACE.map.getContainer().getBoundingClientRect();"
                            " return [r.left, r.top, r.width, r.height]; }")
        y = box[1] + box[3] / 2
        page.mouse.move(box[0] + box[2] - 30, y)
        page.mouse.down()
        page.mouse.move(box[0] + 30, y, steps=25)  # about 880 px west: the view's centre goes about 77° east
        page.mouse.up()
        page.wait_for_function(f"""() => {{ const k = JSON.parse(localStorage.getItem('findaline.map.view') || 'null');
            return !!k && Math.abs(k.lon - 170) > 30; }}""", timeout=WAIT)
        centre = page.evaluate(VIEW)
        page.mouse.click(box[0] + box[2] / 2 + 40, y + 20)
        page.wait_for_function("() => !!window.FINDALINE_PLACE.marker", timeout=WAIT)
        marker = page.evaluate("""() => { const m = window.FINDALINE_PLACE.map, ll = window.FINDALINE_PLACE.marker.getLatLng(),
            p = m.latLngToContainerPoint(ll), s = m.getSize(); return [ll.lat, ll.lng, p.x, p.y, s.x, s.y]; }""")
        errors = page.errors
    finally:
        ctx.close()
    assert -180 <= centre[1] < 180, centre  # jumped back to the main copy
    lat, lng, x, y, width, height = marker
    assert -180 <= lng < 180 and 0 <= x <= width and 0 <= y <= height, marker
    assert abs(x - (width / 2 + 40)) < 3 and abs(y - (height / 2 + 20)) < 3, marker  # under the pointer
    assert errors == [], errors


@browser_test
def test_tools_pin_the_start(site):
    """The screenshot and walk tools' contexts (ui_shots.pass_context, so ui_metrics too; ui_walks._context, a first
    visit too) open the place map at Żabi Koń, zoom 13, whatever the machine's time zone (on this unpinned page)."""
    import ui_shots
    import ui_walks
    browser, url = site[0], site[1]
    origin = url.split("/runs/")[0]
    found = {}
    for name, (ctx, *_) in (("ui_shots", (ui_shots.pass_context(browser, None, "desktop", "light"),)),
                            ("ui_walks", ui_walks._context(None, {"chromium": browser}, "desktop", "first", None, origin))):
        try:
            found[name] = _open(ctx, site, "#new").evaluate(VIEW)
        finally:
            ctx.close()
    assert all(_near(view, 50.1559508, 19.7562722, 13, within=0.001) for view in found.values()), found


@browser_test
def test_layer_keeps_its_view_and_opens_at_its_own(site):
    """The highline layer opens at its own view (the country's fit; the address's view), not at the kept one, and
    keeps the view it shows for the next new search."""
    _, _, _, (west, south, east, north) = site
    ctx = _context(site)
    try:
        page = _open(ctx, site, "#new")
        _move(page, 38.72, -9.14, 8)  # Lisbon, far from the cube
        layer = _open(ctx, site, "#layer")
        layer.wait_for_function("""() => { const k = JSON.parse(localStorage.getItem('findaline.map.view') || 'null');
            return !!k && Math.abs(k.lat - 38.72) > 1; }""", timeout=WAIT)
        fitted, kept = layer.evaluate(f"() => [({VIEW})(), ({KEPT})()]")  # one moment: the page may still settle
        kept = json.loads(kept)
        addressed = _open(ctx, site, "#layer&view=48.9,19.4,9")
        addressed.wait_for_function("() => Math.abs(window.FINDALINE_PLACE.map.getCenter().lat - 48.9) < 0.02", timeout=WAIT)
        addressed.wait_for_function("""() => { const k = JSON.parse(localStorage.getItem('findaline.map.view') || 'null');
            return !!k && Math.abs(k.lat - 48.9) < 0.02; }""", timeout=WAIT)
        at_address = addressed.evaluate(VIEW)
        after = _open(ctx, site, "#new").evaluate(VIEW)
        errors = page.errors + layer.errors + addressed.errors
    finally:
        ctx.close()
    assert south <= fitted[0] <= north and west <= fitted[1] <= east, (fitted, (west, south, east, north))
    assert abs(kept["lat"] - fitted[0]) < 0.02 and abs(kept["lon"] - fitted[1]) < 0.02 and kept["zoom"] == fitted[2], (kept, fitted)
    assert _near(at_address, 48.9, 19.4, 9), at_address
    assert _near(after, 48.9, 19.4, 9), after  # the layer's view kept for the new search
    assert errors == [], errors


@browser_test
def test_edit_moves_as_before_with_a_kept_zoom_of_six(site):
    """Edit & run again with a kept view at zoom 6 (the time zone's start): a point's search centres the map on its
    point at zoom 14 (useSearch's max(zoom, 14)), a drawn area's fits its outline (loadDrawn)."""
    _, _, ids, _ = site
    ctx = _context(site)
    try:
        page = _open(ctx, site, "#new")
        _move(page, 52.25, 21.0, 6)
        point =_open(ctx, site, f"#new&edit={ids['point']}")
        point.wait_for_function("() => window.FINDALINE_PLACE.map.getZoom() >= 14", timeout=WAIT)
        at_point = point.evaluate(VIEW)
        _move(point, 52.25, 21.0, 6)
        drawn = _open(ctx, site, f"#new&edit={ids['drawn']}")
        drawn.wait_for_function("() => window.FINDALINE_PLACE.map.getZoom() > 10", timeout=WAIT)
        at_drawn = drawn.evaluate(VIEW)
        holds = drawn.evaluate("""() => { const b = window.FINDALINE_PLACE.map.getBounds();
            return [b.getSouth() <= 49.22, b.getWest() <= 19.95, b.getNorth() >= 49.25, b.getEast() >= 20.0]; }""")
        errors = page.errors + point.errors + drawn.errors
    finally:
        ctx.close()
    assert _near(at_point, 49.2, 20.07, 14, within=0.001), at_point
    assert abs(at_drawn[0] - 49.235) < 0.01 and abs(at_drawn[1] - 19.975) < 0.01 and at_drawn[2] > 10, at_drawn
    assert holds == [True] * 4, holds
    assert errors == [], errors


@browser_test
def test_edit_and_search_a_cell_keep_their_view(site):
    """Edit & run again and Search a cell keep the view they move to (D9): with Lisbon kept, the point's edit keeps its
    point at zoom 14, the drawn area's edit its fit, Search a cell (#new&cell=, its request answered) the cell's fit."""
    _, _, ids, _ = site
    keeps = """([lat, lon, zoom]) => { const k = JSON.parse(localStorage.getItem('findaline.map.view') || 'null');
        return !!k && Math.abs(k.lat - lat) < 0.01 && Math.abs(k.lon - lon) < 0.01 && (zoom ? k.zoom === zoom : k.zoom > 10); }"""
    ctx = _context(site)
    ctx.route("**/api/countries/*/request*", lambda route: route.fulfill(status=200, content_type="application/json",
                                                                        body=json.dumps(CELL)))
    found = {}
    try:
        page = _open(ctx, site, "#new")
        for name, hash_, wanted in (("point", f"#new&edit={ids['point']}", [49.2, 20.07, 14]),
                                    ("drawn", f"#new&edit={ids['drawn']}", [49.235, 19.975, 0]),
                                    ("cell", "#new&cell=slovakia:S:8:3:4", [50.155, 19.76, 0])):
            page.evaluate("() => localStorage.setItem('findaline.map.view', '{\"lat\": 38.72, \"lon\": -9.14, \"zoom\": 8}')")
            edit = _open(ctx, site, hash_)  # opens at Lisbon, then moves (Lisbon kept before each)
            edit.wait_for_function(keeps, arg=wanted, timeout=WAIT)
            found[name] = [json.loads(edit.evaluate(KEPT)), edit.evaluate(VIEW), edit.errors]
            edit.close()
    finally:
        ctx.close()
    for name, (kept, view, errors) in found.items():
        assert abs(kept["lat"] - view[0]) < 0.001 and abs(kept["lon"] - view[1]) < 0.001 and kept["zoom"] == view[2], name
        assert errors == [], (name, errors)


@browser_test
def test_storage_blocked_opens_at_the_zone(site):
    """With the browser's storage blocked the map opens at the time zone's city, a move throws nothing, and the next
    load opens at the zone again (nothing kept)."""
    ctx = _context(site, script=BLOCKED)
    try:
        page = _open(ctx, site, "#new")
        first = page.evaluate(VIEW)
        page.evaluate("() => window.FINDALINE_PLACE.map.setView([47.05, 11.35], 9, {animate: false})")
        page.wait_for_function("() => window.FINDALINE_PLACE.map.getZoom() === 9", timeout=WAIT)
        kept = page.evaluate(KEPT)
        page.reload()
        page.wait_for_function("() => !!window.FINDALINE_PLACE", timeout=WAIT)
        second = page.evaluate(VIEW)
        errors = page.errors
    finally:
        ctx.close()
    assert _near(first, 52.25, 21.0, 6) and _near(second, 52.25, 21.0, 6), (first, second)
    assert kept == "blocked"
    assert errors == [], errors


@browser_test
def test_click_on_a_copy_of_the_world(site):
    """At zoom 2 (a zone of no place) the world repeats: a click on a copy (here east of the antimeridian, at a
    longitude beyond 180 in the map's own coordinates) sets a centre within ±180, which the estimate is asked for."""
    ctx = _context(site, "UTC")
    try:
        page = _open(ctx, site, "#new")
        page.wait_for_function("() => document.querySelector('.s-panel')", timeout=WAIT)
        page.evaluate("() => window.FINDALINE_PLACE.map.setView([20, 180], 2, {animate: false})")
        target = page.evaluate("""() => { const m = window.FINDALINE_PLACE.map, s = m.getSize(),
            r = m.getContainer().getBoundingClientRect(), x = s.x / 2 + 100, y = s.y / 2;
            return [r.left + x, r.top + y, m.containerPointToLatLng([x, y]).lng]; }""")
        page.mouse.click(target[0], target[1])
        page.wait_for_function("() => !!window.FINDALINE_PLACE.marker", timeout=WAIT)
        marker = page.evaluate("() => { const p = window.FINDALINE_PLACE.marker.getLatLng(); return [p.lat, p.lng]; }")
        page.wait_for_function("() => ESTIMATES.some((e) => e.params && e.params.lon !== undefined)", timeout=WAIT)
        asked = page.evaluate("() => ESTIMATES.filter((e) => e.params && e.params.lon !== undefined).map((e) => e.params.lon)")
        # a click fired with a plain {lat, lng}, as the tests and tools fire it (POINT_JS, ui_walks' MAP_CLICK)
        page.evaluate("() => window.FINDALINE_PLACE.map.fire('click', {latlng: {lat: 20, lng: 200}})")
        page.wait_for_function("() => window.FINDALINE_PLACE.marker.getLatLng().lat === 20", timeout=WAIT)
        fired = page.evaluate("() => { const p = window.FINDALINE_PLACE.marker.getLatLng(); return [p.lat, p.lng]; }")
        # one within ±180 stays exact (Leaflet's wrap() would add a float's noise to the request's centre)
        page.evaluate("() => window.FINDALINE_PLACE.map.fire('click', {latlng: {lat: 50.1559508, lng: 19.7562722}})")
        page.wait_for_function("() => window.FINDALINE_PLACE.marker.getLatLng().lat === 50.1559508", timeout=WAIT)
        exact = page.evaluate("() => { const p = window.FINDALINE_PLACE.marker.getLatLng(); return [p.lat, p.lng]; }")
        errors = page.errors
    finally:
        ctx.close()
    assert target[2] > 180, target  # the click lay on a copy
    assert -180 <= marker[1] < 180 and abs(marker[1] - (target[2] - 360)) < 0.5, (marker, target)
    assert fired == [20, -160] and exact == [50.1559508, 19.7562722], (fired, exact)
    assert asked and all(-180 <= lon < 180 for lon in asked), asked
    assert errors == [], errors
