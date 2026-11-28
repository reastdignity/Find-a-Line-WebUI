"""The two area pickers of the new search's Where ("Named OSM area", "Limit to"; map-start's Part B) in Playwright, on
the real local server with /api/place, /api/estimate and /api/jobs stubbed in the page (the pattern of test_shell_c's
place box): Enter lists the areas (/api/place with "areas": true), a pick fits the map to its box and puts the full
name in the field and the request; no estimate is asked while typing or while the list is open, leaving the field asks
one at once (the 0.8 s pause stays for the other changes), Start right after typing sends the typed name; a typed name
moves the map once, when its estimate answers, and never on a later estimate, after a pan, after "Go to a place" or
after a refusal; a box in "Limit to" fits at once by Enter and by Tab, "Use the map view" moves nothing; Edit & run
again of a named area fits on its first estimate, of a box when the form opens; the keys and the ARIA; the bar's lines
T5, T12, T14 and their touch twins; on the iPhone 13 (WebKit) and the Pixel 7 (Chromium) every list (both pickers and
"Go to a place") opens 4 px above its field, and the rows in sight above an on-screen keyboard of the mock-up's height
are counted; the list keeps that place after a scroll and when fixed's frame is shifted (the user's iPhone with its
keyboard up), and its cap reads the visible top from `visualViewport.pageTop`.

Every wait is an event with a deadline; the checks that nothing happens (no estimate, no move) wait past the estimate's
pause or for the estimate's answer. The map's moves are counted by Leaflet's `movestart` (a fit fires it at once).
The start view is pinned at Żabi Koń through `findaline.map.view` (map-start's contract) in the init script."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_web import CSP_STUB, EDGE, WAIT, _playwright, _server  # noqa: E402
import start_view  # noqa: E402  (tools/, on the path through test_web: the pin of the place map's first view)

pytestmark = pytest.mark.skipif(not _playwright(), reason="needs Playwright (group ui)")

DESKTOP = {"viewport": {"width": 1400, "height": 900}}
# The start view pinned to Żabi Koń (tools/start_view.py) and the intros away
PIN = start_view.SCRIPT + ("try { localStorage.setItem('findaline.intro.search', 'seen');"
                           " localStorage.setItem('findaline.layer.coverage', '0'); } catch (e) {}")
KEYBOARD = {"iPhone 13": 291, "Pixel 7": 280}  # px of the page an on-screen keyboard takes (the mock-up's, F4)
T = {k: v for k, v in json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                  "locales", "en.json"), encoding="utf-8")).items()
     if k.startswith(("ui.search.name_", "ui.search.no_area", "error.need_osm_name", "ui.search.osm_placeholder",
                      "hint.area_name.help", "field.within.help", "ui.search.looking_up"))}

GOZO_BOX = [35.98, 14.18, 36.09, 14.35]
# The areas a name lists (the server's osm.areas: only areas, the kind as Nominatim's addresstype)
AREAS = {
    "jura": [
        {"name": "Jura, Bourgogne-Franche-Comté, France", "lat": 46.73, "lon": 5.72, "bbox": [46.26, 5.25, 47.31, 6.21],
         "type": "administrative", "addresstype": "county", "osm_type": "relation", "osm_id": 7460},
        {"name": "Jura, Schweiz/Suisse/Svizzera/Svizra", "lat": 47.35, "lon": 7.16, "bbox": [47.15, 6.84, 47.5, 7.56],
         "type": "administrative", "addresstype": "state", "osm_type": "relation", "osm_id": 1697},
        {"name": "Jura, Argyll and Bute, Alba / Scotland, United Kingdom", "lat": 55.95, "lon": -5.92,
         "bbox": [55.81, -6.17, 56.15, -5.68], "type": "island", "addresstype": "island", "osm_type": "relation",
         "osm_id": 3427},
        {"name": "Parc naturel régional du Haut-Jura, France", "lat": 46.4, "lon": 5.9, "bbox": [46.1, 5.7, 46.7, 6.1],
         "type": "protected_area", "addresstype": "protected_area", "osm_type": "relation", "osm_id": 11},
        {"name": "Jura", "lat": 47.69, "lon": 17.63, "bbox": [47.6, 17.5, 47.8, 17.8], "type": "administrative",
         "addresstype": "", "osm_type": "relation", "osm_id": 2156}],
    "gozo": [{"name": "Għawdex, Malta", "lat": 36.04, "lon": 14.24, "bbox": GOZO_BOX, "type": "island",
              "addresstype": "island", "osm_type": "relation", "osm_id": 9353903}],
}


def _square(s, w, n, e):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


# The estimate's outline of a name (far from the start, so a fit is a move); a box's is the box itself
OUTLINES = {"Gozo": _square(*GOZO_BOX), "Comino": _square(36.0, 14.31, 36.02, 14.35),
            "Flaky": _square(36.4, 14.0, 36.5, 14.2), "Għawdex, Malta": _square(35.5, 13.5, 36.6, 15.0),
            "Jura, Schweiz/Suisse/Svizzera/Svizra": _square(46.5, 6.0, 48.5, 8.5)}  # beyond the pick's box

STUBS = CSP_STUB + """
window.EventSource = class { constructor(url) { this.url = url; } close() {} };
window.AREAS = %(areas)s;
window.OUTLINES = %(outlines)s;
window.PLACE_ASKS = []; window.ESTIMATES = []; window.JOBS = [];
window.HOLD = false;            // estimates wait for release() while true
window.PLACE_MS = 50;           // the lookup's answer time
window.ESTIMATE_MS = 80;        // the estimate's answer time
window.ANSWERED_ANIMATING = []; // at each estimate's answer: whether Leaflet was animating a zoom
window.REFUSE_ONCE = new Set(); // names whose first estimate is refused (400)
const held = [];
window.release = () => { window.HOLD = false; held.splice(0).forEach((go) => go()); };
const answer = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
const later = (make, ms) => new Promise((done) => {
  const go = () => setTimeout(() => { ANSWERED_ANIMATING.push(!!window.FINDALINE_PLACE.map._animatingZoom); done(make()); }, ms);
  if (window.HOLD) held.push(go); else go(); });
const realFetch = window.fetch;
window.fetch = (url, init) => {
  const u = String(url);
  if (u.startsWith("/api/place")) {
    const body = JSON.parse(init.body);
    PLACE_ASKS.push(body);
    const list = body.areas ? (AREAS[body.q.toLowerCase()] || [])  // "Go to a place": five places, the first Kraków
      : ["Kraków, Polska", "Kraków, Gmina X", "Krakow am See, Deutschland", "Kraków Street, USA", "Krakowiany, Polska"]
        .map((name, i) => ({name, lat: 50.06 - i, lon: 19.94 + i, bbox: [49.97 - i, 19.79 + i, 50.13 - i, 20.22 + i], type: "city"}));
    return new Promise((done) => setTimeout(() => done(answer({places: list})), window.PLACE_MS));
  }
  if (u.startsWith("/api/estimate")) {
    const body = JSON.parse(init.body), p = body.params;
    ESTIMATES.push({at: performance.now(), params: p});
    const named = (v) => typeof v === "string" && v.startsWith("osm:") ? v.slice(4) : null;
    const name = named(p.area) || named(p.within);
    if (name && REFUSE_ONCE.has(name)) {
      REFUSE_ONCE.delete(name);
      return later(() => answer({detail: {message: "OpenStreetMap has no area by the name " + name + ". Check the name or use another one.",
                                          code: "osm_not_found", params: {name}}}, 400), window.ESTIMATE_MS);
    }
    let area = name ? (OUTLINES[name] || null) : null;
    if (!name && typeof p.within === "string") {
      const [s, w, n, e] = p.within.split(",").map(Number);
      area = {type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]]};
    }
    return later(() => answer({source: "test", resolution: 1, km2: 12, tiles: 1, download_mb: 3, work_gb: 0,
                               reasons: [], messages: [], area}), window.ESTIMATE_MS);
  }
  if (u === "/api/jobs" && init && init.method === "POST") {
    JOBS.push(JSON.parse(init.body));
    return Promise.resolve(answer({id: "picked"}));
  }
  const edit = u.match(/^\\/api\\/jobs\\/(edit-[a-z]+)$/);
  if (edit) {
    const request = edit[1] === "edit-osm" ? {params: {area: "osm:Gozo"}, geometry: null}
      : edit[1] === "edit-limit" ? {params: {area: "cliffs", within: "osm:Gozo"}, geometry: null}
      : edit[1] === "edit-spaced" ? {params: {area: "cliffs", within: "osm: Gozo"}, geometry: null}
      : {params: {area: "cliffs", within: "36.0,14.15,36.1,14.35"}, geometry: null};
    return Promise.resolve(answer({id: edit[1], title: "Edited", status: "done", request}));
  }
  return realFetch(url, init);
};
""" % {"areas": json.dumps(AREAS), "outlines": json.dumps(OUTLINES)}

# The map's moves (Leaflet's movestart: a fit fires it at once) and the map's view
MOVES = ("() => { window.MOVES = 0; window.ENDS = 0; const m = window.FINDALINE_PLACE.map;"
         " m.on('movestart', () => window.MOVES++); m.on('moveend', () => window.ENDS++); }")
# A move's end: Leaflet drops a fit asked while its zoom animation runs, so a later move is looked for only after it
SETTLED = "(n) => window.ENDS > n && !window.FINDALINE_PLACE.map._animatingZoom"
VIEW = """() => { const m = window.FINDALINE_PLACE.map, c = m.getCenter(), b = m.getBounds();
  return {lat: c.lat, lon: c.lng, zoom: m.getZoom(), box: [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()],
          moves: window.MOVES}; }"""
BAR = """() => { const bar = document.querySelector('.s-bar');
  return {estimate: bar.dataset.estimate, problem: (bar.querySelector('.s-receipt .s-problem, .s-sum .u-grow') || {}).textContent || '',
          start: !bar.querySelector('.s-start').disabled}; }"""
# The estimate's outline drawn on the map (PlaceMap's preview layer) and the bar's km² (P4 a: neither while typing)
SHOWN = """() => [window.FINDALINE_PLACE.preview.getLayers().length > 0, !!document.querySelector('.s-bar .s-stat-area'),
  window.FINDALINE_SEARCH.km2]"""
OUTLINE = "(shown) => (window.FINDALINE_PLACE.preview.getLayers().length > 0) === shown"
OSM = ".s-where .s-namebox:not(.s-within) input"
WITHIN = ".s-where .s-within input"
LIST = ".s-placebox-list [role=option]"
AT_ONCE = 700  # ms from a commit to its estimate's request: under DEBOUNCE_MS (800), with room for a loaded run


def _inside(box, target, slack=1e-6):
    """Whether the map's view box [S, W, N, E] holds the target box."""
    return (box[0] <= target[0] + slack and box[1] <= target[1] + slack and box[2] >= target[2] - slack
            and box[3] >= target[3] - slack)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The app's page with the stubs on a real server over an empty data folder: (playwright, the server's address,
    the page's path)."""
    from playwright.sync_api import sync_playwright
    from test_shell_c import stub_page
    data = tmp_path_factory.mktemp("pickers")
    path = stub_page(data, "pickers", stubs=STUBS)
    with _server(data) as port, sync_playwright() as p:
        yield p, f"http://127.0.0.1:{port}", path


@pytest.fixture(scope="module")
def edge(site):
    if not os.path.exists(EDGE):
        pytest.skip("needs Microsoft Edge")
    browser = site[0].chromium.launch(channel="msedge", headless=True)
    try:
        yield browser
    finally:
        browser.close()


def _open(site, browser, hash_="#new", context=DESKTOP, mode=None):
    """A fresh page of the new search (or `hash_`), the start pinned, the moves counted; `mode`: "osm" (Area → Named
    OSM area) or "cliffs" (Along cliffs)."""
    p, base, path = site
    ctx = browser.new_context(reduced_motion="reduce", **context)
    ctx.add_init_script(PIN)
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)[:300]))
    page.goto(f"{base}/{path}?ui=c{hash_}")
    page.wait_for_function("() => !!window.FINDALINE_PLACE && !!document.querySelector('.s-panel .s-where')",
                           timeout=WAIT)
    page.evaluate(MOVES)
    if mode == "osm":
        page.click(".s-where [role=radio]:text-is('Area')")
        page.click(".s-where [role=radio]:text-is('Named OSM area')")
        page.wait_for_selector(OSM, timeout=WAIT)
    elif mode == "cliffs":  # "Cliffs" on a phone
        page.click(".s-where [role=radio]:text-is('%s')" % ("Cliffs" if page.evaluate("() => innerWidth < 768")
                                                             else "Along cliffs"))
        page.wait_for_selector(WITHIN, timeout=WAIT)
    return page


def _estimates(page) -> list:
    return page.evaluate("() => ESTIMATES.map((e) => ({at: e.at, params: e.params}))")


def _wait_estimates(page, n: int):
    page.wait_for_function("(n) => ESTIMATES.length >= n", arg=n, timeout=WAIT)


def _ready(page):
    page.wait_for_function("() => document.querySelector('.s-bar')?.dataset.estimate === 'ready'", timeout=WAIT)


def _quiet(page, ms: int = 1200):
    """Past the estimate's pause (DEBOUNCE_MS 800): a change that asks an estimate has asked it by now."""
    page.wait_for_timeout(ms)


def test_enter_lists_areas_and_a_pick_fits(site, edge):
    """Typing asks nothing (no lookup, no estimate); Enter asks /api/place for the areas; the list shows each area's
    first part and its kind first (underscores as spaces, none when not given), with the place box's ARIA (combobox,
    listbox named "Areas by that name", options, aria-activedescendant moved by the arrows); the open list asks no
    estimate and the bar says T12; ↓ and Enter pick the second area: the field takes its full name, the map fits its
    box at once, the estimate is asked at once with that name, and its outline (beyond the view) moves nothing (P10 a);
    Esc closes a list."""
    page = _open(site, edge, mode="osm")
    before = len(_estimates(page))
    page.click(OSM)
    page.keyboard.type("Jura", delay=40)
    _quiet(page)
    assert page.evaluate("() => PLACE_ASKS.length") == 0 and len(_estimates(page)) == before
    page.keyboard.press("Enter")
    page.wait_for_selector(LIST, timeout=WAIT)
    asked = page.evaluate("() => PLACE_ASKS")
    rows = page.evaluate("""() => [...document.querySelectorAll('.s-placebox-list [role=option]')].map((li) =>
        [li.querySelector('b').textContent, li.querySelector('.u-small').textContent, li.getAttribute('aria-selected')])""")
    aria = page.evaluate("""(sel) => { const i = document.querySelector(sel), l = document.getElementById(i.getAttribute('aria-controls'));
        return [i.getAttribute('role'), i.getAttribute('aria-expanded'), i.getAttribute('aria-activedescendant'), l.getAttribute('role'),
                l.getAttribute('aria-label'), i.getAttribute('enterkeyhint'), i.getAttribute('type'), i.placeholder]; }""", OSM)
    bar_open = page.evaluate(BAR)
    _quiet(page)
    assert len(_estimates(page)) == before  # the open list asks no estimate
    page.keyboard.press("ArrowUp")  # from the first row up: the last
    wrapped = page.evaluate("(sel) => document.querySelector(sel).getAttribute('aria-activedescendant')", OSM)
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")  # 4, 3, 4, 0, 1
    active = page.evaluate("(sel) => document.querySelector(sel).getAttribute('aria-activedescendant')", OSM)
    view0 = page.evaluate(VIEW)
    page.keyboard.press("Enter")
    page.wait_for_function("(sel) => document.querySelector(sel).getAttribute('aria-expanded') === 'false'", arg=OSM,
                           timeout=WAIT)
    picked_at = page.evaluate("() => performance.now()")
    field = page.input_value(OSM)
    _wait_estimates(page, before + 1)
    first = _estimates(page)[before]
    view1 = page.evaluate(VIEW)
    _ready(page)
    view2 = page.evaluate(VIEW)
    # Esc closes an open list (and leaves the text)
    page.fill(OSM, "Gozo")
    page.keyboard.press("Enter")
    page.wait_for_selector(LIST, timeout=WAIT)
    page.keyboard.press("Escape")
    page.wait_for_selector(LIST, state="detached", timeout=WAIT)
    escaped = page.input_value(OSM)
    errors = page.errors
    page.context.close()
    assert asked == [{"q": "Jura", "areas": True}], asked
    assert rows == [["Jura", "county · Bourgogne-Franche-Comté, France", "true"],
                    ["Jura", "state · Schweiz/Suisse/Svizzera/Svizra", "false"],
                    ["Jura", "island · Argyll and Bute, Alba / Scotland, United Kingdom", "false"],
                    ["Parc naturel régional du Haut-Jura", "protected area · France", "false"],
                    ["Jura", "", "false"]], rows
    combobox, expanded, descendant, listbox, name, hint, kind, placeholder = aria
    assert (combobox, expanded, listbox, name, hint, kind) == ("combobox", "true", "listbox", "Areas by that name",
                                                              "search", "text"), aria
    assert descendant.endswith("-0") and active.endswith("-1") and placeholder == T["ui.search.osm_placeholder"], aria
    assert wrapped.endswith("-4"), wrapped
    assert bar_open == {"estimate": "incomplete", "problem": T["ui.search.name_listed"], "start": True}, bar_open
    assert field == "Jura, Schweiz/Suisse/Svizzera/Svizra"
    assert first["params"]["area"] == "osm:Jura, Schweiz/Suisse/Svizzera/Svizra", first
    assert first["at"] - picked_at < AT_ONCE, (first["at"], picked_at)  # at once, not after the 0.8 s pause
    assert view1["moves"] == view0["moves"] + 1 and _inside(view1["box"], [47.15, 6.84, 47.5, 7.56]), (view0, view1)
    assert view2["moves"] == view1["moves"], (view1, view2)  # the outline beyond the view: no second move
    assert escaped == "Gozo" and errors == [], (escaped, errors)


def test_typed_name_commit_and_one_fit(site, edge):
    """A name typed and not picked: no estimate while typing (the bar says T5 and Start stays on: P11 a), leaving the
    field (Tab) asks the estimate at once with the typed name; its answer moves the map once, to the outline; a later
    estimate of the same name after a change of the settings (asked after the 0.8 s pause) moves nothing."""
    page = _open(site, edge, mode="osm")
    before = len(_estimates(page))
    page.click(OSM)
    page.keyboard.type("Gozo", delay=40)
    _quiet(page)
    typed = page.evaluate(BAR)
    asked_typing = len(_estimates(page)) - before
    view0 = page.evaluate(VIEW)
    left_at = page.evaluate("() => performance.now()")
    page.keyboard.press("Tab")
    _wait_estimates(page, before + 1)
    first = _estimates(page)[before]
    _ready(page)
    view1 = page.evaluate(VIEW)
    # Elsewhere by a script (no user's move): a later estimate of the same name must not bring the map back
    page.evaluate("() => window.FINDALINE_PLACE.map.setView([50.0, 20.0], 10, {animate: false})")
    view2 = page.evaluate(VIEW)
    changed_at = page.evaluate("() => performance.now()")
    page.click(".s-card[data-goal=long]")
    _wait_estimates(page, before + 2)
    second = _estimates(page)[before + 1]
    _ready(page)
    view3 = page.evaluate(VIEW)
    errors = page.errors
    page.context.close()
    assert typed == {"estimate": "incomplete", "problem": T["ui.search.name_typed"], "start": True}, typed
    assert asked_typing == 0
    assert first["params"]["area"] == "osm:Gozo" and first["at"] - left_at < AT_ONCE, (first, left_at)
    assert view1["moves"] == view0["moves"] + 1 and _inside(view1["box"], GOZO_BOX), (view0, view1)
    assert second["params"]["area"] == "osm:Gozo" and second["at"] - changed_at >= 700, (second, changed_at)
    assert view3["moves"] == view2["moves"] and abs(view3["lat"] - 50.0) < 1e-6, (view2, view3)
    assert errors == []


@pytest.mark.parametrize("cancel", ["pan", "wheel", "key", "zoom button", "double click", "box zoom", "go to a place",
                                    "refusal"])
def test_waiting_move_dropped(site, edge, cancel):
    """The move to a typed name's outline waits for its estimate; the user's own move before the answer drops it: a
    real drag, the wheel, an arrow key on the map, a zoom button, a double click, a box zoom (Shift and a drag), "Go to
    a place" (P13 a); and so does a refusal: the later estimate that answers with the outline (after a change of the
    settings) moves nothing."""
    page = _open(site, edge, mode="osm")
    name = {"go to a place": "Comino", "refusal": "Flaky"}.get(cancel, "Gozo")
    if cancel == "refusal":
        page.evaluate("(name) => REFUSE_ONCE.add(name)", name)
    else:
        page.evaluate("() => { window.HOLD = true; }")  # the answer waits until the user's move is made
    before = len(_estimates(page))
    page.fill(OSM, name)
    page.keyboard.press("Tab")
    _wait_estimates(page, before + 1)
    box = page.locator(".c-newmap").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    ends = page.evaluate("() => window.ENDS")
    if cancel in ("pan", "box zoom"):
        if cancel == "box zoom":
            page.keyboard.down("Shift")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 60, y + 40, steps=6)
        page.mouse.move(x + 120, y + 80, steps=6)
        page.mouse.up()
        if cancel == "box zoom":
            page.keyboard.up("Shift")
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    elif cancel == "wheel":
        page.mouse.move(x, y)
        page.mouse.wheel(0, -300)
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    elif cancel == "key":
        page.focus(".c-newmap")
        page.keyboard.press("ArrowLeft")
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    elif cancel == "zoom button":
        page.click(".c-newmap .leaflet-control-zoom-in")
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    elif cancel == "double click":
        page.mouse.dblclick(x, y)
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    elif cancel == "go to a place":
        page.fill(".s-placebox input", "Kraków")
        page.keyboard.press("Enter")
        page.wait_for_selector(LIST, timeout=WAIT)
        ends = page.evaluate("() => window.ENDS")
        page.keyboard.press("Enter")
        page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
        assert page.evaluate("() => window.FINDALINE_PLACE.map.getBounds().contains([50.06, 19.94])")
    else:
        page.wait_for_function("() => document.querySelector('.s-bar')?.dataset.estimate === 'refused'", timeout=WAIT)
        page.evaluate("() => { window.HOLD = true; }")
        page.click(".s-card[data-goal=long]")  # a change of the settings: the same name, now answered
        _wait_estimates(page, before + 2)
    view0 = page.evaluate(VIEW)
    page.evaluate("() => window.release()")
    _ready(page)
    view1 = page.evaluate(VIEW)
    errors = page.errors
    page.context.close()
    assert view1["moves"] == view0["moves"], (cancel, view0, view1)
    assert errors == []


@pytest.mark.parametrize("how", ["leave", "type"])
def test_a_lookup_on_its_way_is_dropped(site, edge, how):
    """A lookup still on its way when the field is left (Tab) or its text changed opens no list: no list under a field
    without the focus, none for a text no longer there."""
    page = _open(site, edge, mode="osm")
    page.evaluate("() => { window.PLACE_MS = 600; }")
    page.fill(OSM, "Jura")
    page.keyboard.press("Enter")
    page.wait_for_selector(".s-namebox [role=status]:text-is('%s')" % T["ui.search.looking_up"], timeout=WAIT)
    if how == "leave":
        page.keyboard.press("Tab")
    else:
        page.keyboard.type("x")
    page.wait_for_function("() => PLACE_ASKS.length === 1", timeout=WAIT)
    page.wait_for_timeout(1200)  # past the answer (600 ms): a list would be open by now
    state = page.evaluate("""(sel) => [document.querySelectorAll('.s-placebox-list [role=option]').length,
        document.querySelector(sel).getAttribute('aria-expanded'), !!document.querySelector('.s-namebox [role=status]')]""",
                          OSM)
    page.context.close()
    assert state == [0, "false", False], (how, state)


# Whether Leaflet animated a zoom at each Enter (recorded at the keydown, before the page handles it)
ENTER_ANIMATING = """() => { window.ENTER_ANIMATING = []; document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') window.ENTER_ANIMATING.push(!!window.FINDALINE_PLACE.map._animatingZoom); }, true); }"""


@pytest.mark.parametrize("what", ["pick", "box", "outline"])
def test_a_fit_asked_while_the_map_zooms(site, edge, what):
    """A fit asked while Leaflet animates a zoom (here a scripted zoom: no user's move) is not lost: a pick, a typed box
    and a typed name's outline all bring the map there once the animation ends. Each case checks that its Enter (or the
    estimate's answer) came while the zoom ran."""
    page = _open(site, edge, mode="cliffs" if what == "box" else "osm")
    page.evaluate(ENTER_ANIMATING)
    zoom = "() => { window.FINDALINE_PLACE.map.zoomIn(); }"
    animating = "() => !!window.FINDALINE_PLACE.map._animatingZoom"
    if what in ("pick", "box"):
        if what == "pick":
            page.fill(OSM, "Jura")
            page.keyboard.press("Enter")
            page.wait_for_selector(LIST, timeout=WAIT)
            target = [46.26, 5.25, 47.31, 6.21]
        else:
            page.fill(WITHIN, "36.0,14.15,36.1,14.35")
            target = [36.0, 14.15, 36.1, 14.35]
        page.evaluate(zoom)
        page.wait_for_function(animating, timeout=WAIT)
        page.keyboard.press("Enter")
        during = page.evaluate("() => window.ENTER_ANIMATING")
    else:
        page.evaluate("() => { window.HOLD = true; window.ESTIMATE_MS = 0; }")
        page.fill(OSM, "Gozo")
        page.keyboard.press("Tab")
        page.wait_for_function("() => ESTIMATES.length > 0", timeout=WAIT)
        page.evaluate(zoom)
        page.wait_for_function(animating, timeout=WAIT)
        page.evaluate("() => window.release()")
        page.wait_for_function("() => ANSWERED_ANIMATING.length > 0", timeout=WAIT)
        during = page.evaluate("() => ANSWERED_ANIMATING")
        target = GOZO_BOX
    assert during[-1] is True, (what, during)  # the pick, the box or the answer came while the zoom ran
    page.wait_for_function("(t) => { const b = window.FINDALINE_PLACE.map.getBounds();"
                           " return b.contains([t[0], t[1]]) && b.contains([t[2], t[3]]); }", arg=target, timeout=5000)
    page.context.close()


@pytest.mark.parametrize("move", [True, False])
def test_a_waiting_fit_and_the_users_move(site, edge, move):
    """A fit waiting for a zoom's end (a typed name's outline answered during a scripted zoom) is dropped when the user
    moves the map before that end (← on the map: the user's own move wins), and still runs without such a move."""
    page = _open(site, edge, mode="osm")
    page.evaluate("() => { window.HOLD = true; window.ESTIMATE_MS = 0; }")
    page.fill(OSM, "Gozo")
    page.keyboard.press("Tab")
    page.wait_for_function("() => ESTIMATES.length > 0", timeout=WAIT)
    page.focus(".c-newmap")
    page.evaluate("""() => { const m = window.FINDALINE_PLACE.map; window.KEY_ANIMATING = [];
      m.getContainer().addEventListener('keydown', (e) => KEY_ANIMATING.push(!!m._animatingZoom), true); m.zoomIn(); }""")
    page.wait_for_function("() => !!window.FINDALINE_PLACE.map._animatingZoom", timeout=WAIT)
    page.evaluate("() => window.release()")
    # the answer handled (its fit asked: waiting for the zoom's end) before the user's move
    page.wait_for_function("() => document.querySelector('.s-bar')?.dataset.estimate === 'ready'", timeout=WAIT)
    if move:
        page.keyboard.press("ArrowLeft")
    answered = page.evaluate("() => ANSWERED_ANIMATING")
    keyed = page.evaluate("() => KEY_ANIMATING")
    page.wait_for_function("() => !window.FINDALINE_PLACE.map._animatingZoom", timeout=WAIT)
    page.wait_for_timeout(1000)  # a fit run at the zoom's end has moved the map by now
    view = page.evaluate(VIEW)
    page.context.close()
    assert answered[-1] is True, answered  # the outline's fit was asked while the zoom ran: it waited
    if move:
        assert keyed == [True], keyed  # the user's move came while the fit waited
        assert not _inside(view["box"], GOZO_BOX), view
    else:
        assert _inside(view["box"], GOZO_BOX), view


def test_the_phone_list_back_under_the_field(site, edge):
    """A list opened above its field in the phone's layout (a narrow window) lies under the field again, without the
    phone's placement, once the window is wide enough for the desktop's layout."""
    page = _open(site, edge, mode="osm", context={"viewport": {"width": 700, "height": 800}})
    page.fill(OSM, "Jura")
    page.keyboard.press("Enter")
    page.wait_for_selector(".s-placebox-list.s-up", timeout=WAIT)
    page.set_viewport_size({"width": 1400, "height": 900})
    page.wait_for_selector(".s-placebox-list:not(.s-up)", timeout=WAIT)
    found = page.evaluate("""() => { const l = document.querySelector('.s-placebox-list'), f = document.querySelector('.c-form');
      return {style: l.getAttribute('style') || '', width: l.getBoundingClientRect().width, column: f.getBoundingClientRect().width,
              below: l.getBoundingClientRect().top >= document.querySelector('.s-namebox .s-name-row').getBoundingClientRect().bottom}; }""")
    page.context.close()
    assert found["style"].strip() == "" and found["width"] <= found["column"] and found["below"], found


def test_phone_list_keeps_its_least_height(site):
    """On a phone a list opened above its field keeps at least the mock-up's 96 px when little room is left above the
    field (the visual viewport's top just over it, as when a phone scrolls the page for its keyboard)."""
    p = site[0]
    browser = p.chromium.launch()
    try:
        context = {k: v for k, v in p.devices["Pixel 7"].items() if k != "default_browser_type"}
        page = _open(site, browser, mode="osm", context=context)
        page.fill(OSM, "Jura")
        # the visible top 40 px over the field: NameBox reads it as the document's rect plus `pageTop`
        page.evaluate("""(sel) => { const top = document.querySelector(sel).closest('.s-name-row').getBoundingClientRect().top;
          Object.defineProperty(window.visualViewport, 'pageTop',
            {get: () => top - 40 - document.documentElement.getBoundingClientRect().top, configurable: true}); }""", OSM)
        page.keyboard.press("Enter")
        page.wait_for_selector(".s-placebox-list.s-up", timeout=WAIT)
        found = page.evaluate("""() => { const l = document.querySelector('.s-placebox-list');
          return {height: l.getBoundingClientRect().height, cap: parseFloat(l.style.maxHeight)}; }""")
        page.context.close()
    finally:
        browser.close()
    assert found["height"] >= 96 and found["cap"] == 96, found  # the cap at its floor: the stub was read


PLACED = """(sel) => { const l = document.querySelector('.s-placebox-list').getBoundingClientRect();
  const r = document.querySelector(sel).closest('.s-name-row').getBoundingClientRect();
  return {gap: r.top - l.bottom, left: l.left - r.left, width: l.width - r.width}; }"""


def test_phone_list_placed_where_fixed_lands(site):
    """The list opened above its field stands GAP (4 px) over the field's row by the rects: again after the form
    scrolls under it (the document's scroll listener), and when the offsets of `position: fixed` are not counted from
    the viewport, as with iOS Safari's keyboard up (map-start's phone check: the list stood about the keyboard's pan too
    high). A transform on the field's box makes it the list's containing block in Chromium, so a placement from
    `clientHeight` lands elsewhere; a measured one does not."""
    p = site[0]
    browser = p.chromium.launch()
    found = {}
    try:
        context = {k: v for k, v in p.devices["Pixel 7"].items() if k != "default_browser_type"}
        page = _open(site, browser, mode="osm", context=context)
        page.fill(OSM, "Jura")
        page.keyboard.press("Enter")
        page.wait_for_selector(".s-placebox-list.s-up", timeout=WAIT)
        found["opened"] = page.evaluate(PLACED, OSM)
        found["scrolled"] = page.evaluate("""() => { const f = document.querySelector('.c-form');
          f.style.paddingBottom = '600px'; const before = f.scrollTop; f.scrollTop += 30; return f.scrollTop - before; }""")
        page.wait_for_function(f"(sel) => Math.abs(({PLACED})(sel).gap - 4) < 0.5", arg=OSM, timeout=WAIT)
        found["after scroll"] = page.evaluate(PLACED, OSM)
        page.keyboard.press("Escape")
        page.wait_for_selector(".s-placebox-list", state="detached", timeout=WAIT)
        page.evaluate("(sel) => { document.querySelector(sel).closest('.s-namebox').style.transform = 'translateZ(0)'; }",
                      OSM)
        page.keyboard.press("Enter")
        page.wait_for_selector(".s-placebox-list.s-up", timeout=WAIT)
        found["shifted frame"] = page.evaluate(PLACED, OSM)
        page.context.close()
    finally:
        browser.close()
    assert found["scrolled"] == 30, found
    for k in ("opened", "after scroll", "shifted frame"):
        c = found[k]
        assert abs(c["gap"] - 4) < 0.5 and abs(c["left"]) < 0.5 and abs(c["width"]) < 0.5, (k, found)


def test_limit_to_looks_up_a_text_that_is_no_box(site, edge):
    """Enter in "Limit to" on a text of numbers that is no valid box ("12,3") looks it up, as any name (the mock-up's
    rule); only a valid S,W,N,E commits at once."""
    page = _open(site, edge, mode="cliffs")
    page.fill(WITHIN, "12,3")
    page.keyboard.press("Enter")
    page.wait_for_function("() => PLACE_ASKS.length === 1", timeout=WAIT)
    asked = page.evaluate("() => PLACE_ASKS[0]")
    page.context.close()
    assert asked == {"q": "12,3", "areas": True}, asked


# The padding of a fit (the mock-up's: 24 px on the desktop, 12 on a phone): a flat box `delta` px wider than the map less
# the expected padding on both sides, at zoom 12; 4 px narrower it fits at 12 (the padding is at most the expected),
# 4 px wider at 11 (at least the expected). The bundle exposes no `L`: the bounds go as an array
PADDED_BOX = """([pad, delta]) => { const m = window.FINDALINE_PLACE.map, size = m.getSize(), z = 12, c = m.project(m.getCenter(), z);
  const half = (size.x - 2 * pad + delta) / 2, sw = m.unproject([c.x - half, c.y + 5], z), ne = m.unproject([c.x + half, c.y - 5], z);
  return {box: [sw.lat, sw.lng, ne.lat, ne.lng].map((v) => v.toFixed(7)).join(','),
          zoom: m.getBoundsZoom([[sw.lat, sw.lng], [ne.lat, ne.lng]], false, [2 * pad, 2 * pad])}; }"""


@pytest.mark.parametrize("device", [None, "Pixel 7"])
def test_fit_padding(site, edge, device):
    """A box's fit (as a pick's) leaves the mock-up's room around it, no more and no less: 24 px on the desktop, 12 px on
    a phone."""
    p = site[0]
    context = DESKTOP if device is None else {k: v for k, v in p.devices[device].items() if k != "default_browser_type"}
    browser = edge if device is None else p.chromium.launch()
    pad, found = 24 if device is None else 12, []
    try:
        page = _open(site, browser, mode="cliffs", context=context)
        for delta in (-4, 4):
            made = page.evaluate(PADDED_BOX, [pad, delta])
            moves = page.evaluate("() => window.MOVES")
            page.fill(WITHIN, made["box"])
            page.keyboard.press("Enter")
            page.wait_for_function("(n) => window.MOVES > n && !window.FINDALINE_PLACE.map._animatingZoom", arg=moves,
                                   timeout=WAIT)
            found.append([made["zoom"], page.evaluate("() => window.FINDALINE_PLACE.map.getZoom()")])
        page.context.close()
    finally:
        if device is not None:
            browser.close()
    assert found == [[12, 12], [11, 11]], (device, found)  # [the zoom with the expected padding, the fit's]


def test_sea_cliffs_limit_at_once_and_no_move(site, edge):
    """The "Sea cliffs" goal takes the visible map as Limit to: a commit, so its estimate is asked at once (under the
    0.8 s pause), and the map does not move."""
    page = _open(site, edge)
    before = len(_estimates(page))
    view0 = page.evaluate(VIEW)
    clicked_at = page.evaluate("() => performance.now()")
    page.click(".s-card[data-goal=sea]")
    _wait_estimates(page, before + 1)
    first = _estimates(page)[before]
    _ready(page)
    view1 = page.evaluate(VIEW)
    page.context.close()
    assert first["params"]["area"] == "coast" and len(first["params"]["within"].split(",")) == 4, first
    assert first["at"] - clicked_at < AT_ONCE, (first, clicked_at)
    assert view1["moves"] == view0["moves"], (view0, view1)


def test_clear_forgets_the_fit(site, edge):
    """"Clear the place" also forgets the fit-once state: a picked name typed again after it moves the map to its
    outline once more."""
    page = _open(site, edge, mode="osm")
    page.fill(OSM, "Gozo")
    page.keyboard.press("Enter")
    page.wait_for_selector(LIST, timeout=WAIT)
    page.keyboard.press("Enter")  # the island picked: "Għawdex, Malta", the map at its box
    _ready(page)
    page.click("button:text-is('Clear the place')")
    page.evaluate("() => window.FINDALINE_PLACE.map.setView([50.0, 20.0], 10, {animate: false})")
    view0 = page.evaluate(VIEW)
    page.fill(OSM, "Għawdex, Malta")
    ends = page.evaluate("() => window.ENDS")
    page.keyboard.press("Tab")
    page.wait_for_function("(n) => window.MOVES > n", arg=view0["moves"], timeout=5000)
    page.wait_for_function(SETTLED, arg=ends, timeout=WAIT)
    view1 = page.evaluate(VIEW)
    page.context.close()
    assert _inside(view1["box"], [35.5, 13.5, 36.6, 15.0]), (view0, view1)


def test_start_right_after_typing_sends_the_typed_name(site, edge):
    """Start pressed while the field still holds a changed name (no blur first, as an iPhone's tap can come) sends
    that name, never the one committed before (P11 a)."""
    page = _open(site, edge, mode="osm")
    page.fill(OSM, "Gozo")
    page.keyboard.press("Tab")
    _ready(page)
    page.fill(OSM, "Comino")
    enabled = page.evaluate(BAR)["start"]
    page.evaluate("() => document.querySelector('.s-bar .s-start').click()")
    page.wait_for_function("() => JOBS.length === 1", timeout=WAIT)
    job = page.evaluate("() => JOBS[0]")
    page.context.close()
    assert enabled is True
    assert job["params"]["area"] == "osm:Comino", job


def _start_after_refusal(page, press) -> dict:
    """A name refused (its estimate a 400), another typed and Start pressed for real at once (`press`: the field's blur
    commits it first, before the new estimate's effect has run): the search starts with the new name."""
    page.evaluate("() => REFUSE_ONCE.add('Flaky')")
    page.fill(OSM, "Flaky")
    page.keyboard.press("Tab")
    page.wait_for_function("() => document.querySelector('.s-bar')?.dataset.estimate === 'refused'", timeout=WAIT)
    refused = page.evaluate(BAR)
    page.fill(OSM, "Comino")
    press(".s-bar .s-start")
    page.wait_for_function("() => JOBS.length === 1", timeout=WAIT)
    return {"refused": refused, "job": page.evaluate("() => JOBS[0]")}


def test_start_after_a_refusal(site, edge):
    """After a refusal Start is off; a new name typed and Start clicked at once starts the search with that name (the
    refusal belongs to the name before)."""
    page = _open(site, edge, mode="osm")
    found = _start_after_refusal(page, page.click)
    page.context.close()
    assert found["refused"]["start"] is False and found["refused"]["estimate"] == "refused", found
    assert found["job"]["params"]["area"] == "osm:Comino", found


def test_limit_to_box_and_map_view(site, edge):
    """Along cliffs' "Limit to": a typed box fits the map at once by Enter (no lookup: P6 a) and by Tab, its estimate
    asked at once; "Use the map view" takes the visible map as the limit (its estimate at once) and moves nothing."""
    page = _open(site, edge, mode="cliffs")
    before = len(_estimates(page))
    view0 = page.evaluate(VIEW)
    page.fill(WITHIN, "36.0,14.15,36.1,14.35")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.MOVES > 0", timeout=WAIT)
    view1 = page.evaluate(VIEW)
    _wait_estimates(page, before + 1)
    by_enter = _estimates(page)[before]
    page.fill(WITHIN, "49.2,19.9,49.3,20.1")
    page.keyboard.press("Tab")
    page.wait_for_function("(n) => window.MOVES > n", arg=view1["moves"], timeout=WAIT)
    view2 = page.evaluate(VIEW)
    _wait_estimates(page, before + 2)
    _ready(page)
    view3 = page.evaluate(VIEW)
    clicked_at = page.evaluate("() => performance.now()")
    page.click(".s-within button:text-is('Use the map view')")
    _wait_estimates(page, before + 3)
    by_view = _estimates(page)[before + 2]
    _ready(page)
    view4 = page.evaluate(VIEW)
    field = page.input_value(WITHIN)
    asked = page.evaluate("() => PLACE_ASKS.length")
    errors = page.errors
    page.context.close()
    assert view1["moves"] == view0["moves"] + 1 and _inside(view1["box"], [36.0, 14.15, 36.1, 14.35]), view1
    assert by_enter["params"]["within"] == "36.0,14.15,36.1,14.35" and asked == 0, (by_enter, asked)
    assert _inside(view2["box"], [49.2, 19.9, 49.3, 20.1]), view2
    assert by_view["params"]["within"] == field and len(field.split(",")) == 4, (by_view, field)
    assert by_view["at"] - clicked_at < AT_ONCE, (by_view, clicked_at)
    assert view4["moves"] == view3["moves"] and (view4["lat"], view4["zoom"]) == (view3["lat"], view3["zoom"]), \
        (view3, view4)
    assert errors == []


@pytest.mark.parametrize("edit", ["edit-osm", "edit-limit", "edit-box"])
def test_edit_and_run_again_fits(site, edge, edit):
    """Edit & run again of a search of a named area or of a named limit starts with its name committed and fits its
    first estimate's outline; of a box as the limit, the map fits the box when the form opens."""
    page = _open(site, edge, hash_=f"#new&edit={edit}")
    page.wait_for_function("() => window.FINDALINE_SEARCH && window.FINDALINE_SEARCH.request.params", timeout=WAIT)
    target = [36.0, 14.15, 36.1, 14.35] if edit == "edit-box" else GOZO_BOX
    page.wait_for_function("(t) => { const b = window.FINDALINE_PLACE.map.getBounds();"
                           " return b.contains([t[0], t[1]]) && b.contains([t[2], t[3]]); }", arg=target, timeout=WAIT)
    _ready(page)
    state = page.evaluate("() => [window.FINDALINE_SEARCH.osmName, window.FINDALINE_SEARCH.within, ESTIMATES.length]")
    sent = page.evaluate("() => ESTIMATES[ESTIMATES.length - 1].params")
    looked = None
    if edit == "edit-limit":  # the name in the field, without "osm:": Enter looks the name up
        page.focus(WITHIN)
        page.keyboard.press("Enter")
        page.wait_for_function("() => PLACE_ASKS.length === 1", timeout=WAIT)
        looked = page.evaluate("() => PLACE_ASKS[0]")
    page.context.close()
    assert state[:2] == {"edit-osm": ["Gozo", ""], "edit-limit": ["", "Gozo"],
                         "edit-box": ["", "36.0,14.15,36.1,14.35"]}[edit], state
    # the request as before, byte for byte (the round trip of the field's text)
    assert {k: sent[k] for k in ("area", "within") if k in sent} == {
        "edit-osm": {"area": "osm:Gozo"}, "edit-limit": {"area": "cliffs", "within": "osm:Gozo"},
        "edit-box": {"area": "cliffs", "within": "36.0,14.15,36.1,14.35"}}[edit], sent
    if edit == "edit-limit":
        assert looked == {"q": "Gozo", "areas": True}, looked


def test_edit_keeps_an_odd_limit_as_it_was(site, edge):
    """A named limit whose name would not come back the same without its "osm:" ("osm: Gozo", a space after the colon)
    stays in the field as it was, and the request sends it byte for byte as before."""
    page = _open(site, edge, hash_="#new&edit=edit-spaced")
    page.wait_for_function("() => window.FINDALINE_SEARCH && ESTIMATES.length > 0", timeout=WAIT)
    found = page.evaluate("(sel) => [document.querySelector(sel).value, ESTIMATES[ESTIMATES.length - 1].params.within]",
                          WITHIN)
    page.context.close()
    assert found == ["osm: Gozo", "osm: Gozo"], found


def _bar_lines(page) -> dict:
    """The bar's line after typing (T5), with the list open (T12), after a lookup that found nothing (T14), and with
    the committed name emptied (what is missing; Start off)."""
    lines = {}
    page.fill(OSM, "Gozo")
    page.keyboard.press("Tab")
    _ready(page)
    lines["shown"] = page.evaluate(SHOWN)
    page.fill(OSM, "Jura")
    lines["typed"] = page.evaluate(BAR)
    page.wait_for_function(OUTLINE, arg=False, timeout=WAIT)  # an effect: after the next frame
    lines["hidden"] = page.evaluate(SHOWN)
    page.fill(OSM, "Gozo")  # back to the committed name and left: the outline and the area come back, no estimate
    asked = page.evaluate("() => ESTIMATES.length")
    page.keyboard.press("Tab")
    page.wait_for_function("() => document.querySelector('.s-bar').dataset.estimate === 'ready'", timeout=WAIT)
    page.wait_for_function(OUTLINE, arg=True, timeout=WAIT)
    lines["back"] = page.evaluate(SHOWN) + [page.evaluate("() => ESTIMATES.length") - asked]
    page.fill(OSM, "Jura")
    page.focus(OSM)
    page.keyboard.press("Enter")
    page.wait_for_selector(LIST, timeout=WAIT)
    lines["listed"] = page.evaluate(BAR)
    page.fill(OSM, "Zzz")
    page.keyboard.press("Enter")
    page.wait_for_selector(".s-namebox [role=status]:text-is('%s')" % T["ui.search.no_area"], timeout=WAIT)
    lines["none"] = page.evaluate(BAR)
    page.fill(OSM, "")
    lines["emptied"] = page.evaluate(BAR)
    return lines


def _helps(page) -> list:
    """The "?" texts of Named OSM area and of Limit to (the page left in Named OSM area)."""
    tip = "(sel) => document.querySelector(sel).closest('.u-field').querySelector('[role=tooltip]').textContent"
    out = [page.evaluate(tip, OSM)]
    page.click(".s-where [role=radio]:text-is('%s')" % ("Cliffs" if page.evaluate("() => innerWidth < 768") else "Along cliffs"))
    page.wait_for_selector(WITHIN, timeout=WAIT)
    out.append(page.evaluate(tip, WITHIN))
    page.click(".s-where [role=radio]:text-is('Area')")
    page.wait_for_selector(OSM, timeout=WAIT)
    return out


def test_bar_lines(site, edge):
    """The bar's lines on a desktop: T5, T12, T14, and once the field is emptied "Type the name…" with Start off; while
    a changed name is not yet left the outline and the area go (P4 a) and come back when the field is left with the
    committed name, without a new estimate."""
    page = _open(site, edge, mode="osm")
    lines = _bar_lines(page)
    helps = _helps(page)
    page.context.close()
    assert helps == [T["hint.area_name.help"], T["field.within.help"]], helps
    assert lines["shown"] == [True, True, 12], lines
    assert lines["hidden"] == [False, False, None], lines
    assert lines["back"] == [True, True, 12, 0], lines
    assert lines["typed"] == {"estimate": "incomplete", "problem": T["ui.search.name_typed"], "start": True}, lines
    assert lines["listed"]["problem"] == T["ui.search.name_listed"], lines
    assert lines["none"]["problem"] == T["ui.search.name_none"], lines
    assert lines["emptied"] == {"estimate": "incomplete", "problem": T["error.need_osm_name"], "start": False}, lines


# The rows of the open list wholly in sight above an on-screen keyboard of `kbd` px at the page's foot, the field just
# above it (as a phone scrolls a focused field), and under the page's top bar
PLACE_FIELD = """([sel, kbd]) => {
  const form = document.querySelector('.c-form'), input = document.querySelector(sel);
  const page = document.documentElement.clientHeight, top = page - kbd;
  form.style.paddingBottom = kbd + 'px';  // the room a keyboard makes (the page scrolls the field above it)
  form.scrollTop += input.getBoundingClientRect().bottom - (top - 8);
  return input.getBoundingClientRect().bottom; }"""
ROWS_IN_SIGHT = """([sel, kbd]) => {
  const page = document.documentElement.clientHeight, top = page - kbd;
  const list = document.querySelector('.s-placebox-list'), input = document.querySelector(sel);
  const row = input.closest('.s-name-row').getBoundingClientRect(), l = list.getBoundingClientRect();
  const bar = document.querySelector('.c-subtop').getBoundingClientRect().bottom;
  const rows = [...list.querySelectorAll('[role=option]')].map((li) => li.getBoundingClientRect());
  return {rows: rows.length, inSight: rows.filter((r) => r.top >= bar - 0.5 && r.bottom <= top + 0.5).length,
          fixed: getComputedStyle(list).position, up: list.classList.contains('s-up'),
          above: l.bottom <= row.top + 0.5, gap: row.top - l.bottom, underBar: l.top >= bar - 0.5}; }"""


@pytest.mark.parametrize("device, engine", [("iPhone 13", "webkit"), ("Pixel 7", "chromium")])
def test_phone_lists_open_above_the_field(site, device, engine, capsys):
    """P9 c on both phones (Playwright's profiles): the list of "Go to a place", of "Named OSM area" and of "Limit to"
    opens above its field, over the map, under the page's top bar; with the field just above an on-screen keyboard of
    the mock-up's height (Playwright draws none) the rows wholly in sight are counted (reported; all of them expected).
    The bar's lines are the touch twins (T6, T13, T15); a tap on Start after a refusal starts with the new name."""
    p, base, path = site
    kind = getattr(p, engine)
    if not os.path.exists(kind.executable_path):
        pytest.skip(f"Playwright's {engine} is not installed")
    browser = kind.launch()
    counts = {}
    try:
        context = {k: v for k, v in p.devices[device].items() if k != "default_browser_type"}
        page = _open(site, browser, context=context, mode="osm")
        kbd = KEYBOARD[device]
        for name, sel, q in (("Go to a place", ".s-placebox input", "Kraków"), ("Named OSM area", OSM, "Jura")):
            page.evaluate(PLACE_FIELD, [sel, kbd])
            page.fill(sel, q)
            page.focus(sel)
            page.keyboard.press("Enter")
            page.wait_for_selector(LIST, timeout=WAIT)
            counts[name] = page.evaluate(ROWS_IN_SIGHT, [sel, kbd])
            page.keyboard.press("Escape")
            page.wait_for_selector(LIST, state="detached", timeout=WAIT)
        lines = _bar_lines(page)
        helps = _helps(page)
        page.click(".s-where [role=radio]:text-is('Cliffs')")
        page.wait_for_selector(WITHIN, timeout=WAIT)
        page.evaluate(PLACE_FIELD, [WITHIN, kbd])
        page.fill(WITHIN, "Jura")
        page.focus(WITHIN)
        page.keyboard.press("Enter")
        page.wait_for_selector(LIST, timeout=WAIT)
        counts["Limit to"] = page.evaluate(ROWS_IN_SIGHT, [WITHIN, kbd])
        placeholder = page.get_attribute(OSM if page.query_selector(OSM) else WITHIN, "placeholder")
        errors = [e for e in page.errors if "ResizeObserver loop" not in e]
        page.context.close()
        page = _open(site, browser, context=context, mode="osm")
        tapped = _start_after_refusal(page, page.tap)
        page.context.close()
    finally:
        browser.close()
    with capsys.disabled():
        print(f"\n{device}: rows in sight above a {KEYBOARD[device]} px keyboard: "
              + ", ".join(f"{k} {v['inSight']} of {v['rows']}" for k, v in counts.items()))
    for name, c in counts.items():
        assert c["up"] and c["fixed"] == "fixed" and c["above"] and c["underBar"], (device, name, c)
        assert abs(c["gap"] - 4) < 0.5, (device, name, c)  # GAP over the field's row, in both engines
        assert c["inSight"] == c["rows"], (device, name, c)
    assert lines["typed"]["problem"] == T["ui.search.name_typed_touch"], lines
    assert lines["listed"]["problem"] == T["ui.search.name_listed_touch"], lines
    assert lines["none"]["problem"] == T["ui.search.name_none_touch"], lines
    assert placeholder == T["ui.search.osm_placeholder_touch"] and errors == [], (placeholder, errors)
    assert tapped["job"]["params"]["area"] == "osm:Comino", tapped
    assert helps == [T["hint.area_name.help_touch"], T["field.within.help_touch"]], helps
