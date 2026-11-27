"""The two area pickers of the new search's Where ("Named OSM area", "Limit to"; map-start's Part B) in Playwright, on
the real local server with /api/place, /api/estimate and /api/jobs stubbed in the page (the pattern of test_shell_c's
place box): Enter lists the areas (/api/place with "areas": true), a pick fits the map to its box and puts the full
name in the field and the request; no estimate is asked while typing or while the list is open, leaving the field asks
one at once (the 0.8 s pause stays for the other changes), Start right after typing sends the typed name; a typed name
moves the map once, when its estimate answers, and never on a later estimate, after a pan, after "Go to a place" or
after a refusal; a box in "Limit to" fits at once by Enter and by Tab, "Use the map view" moves nothing; Edit & run
again of a named area fits on its first estimate, of a box when the form opens; the keys and the ARIA; the bar's lines
T5, T12, T14 and their touch twins; on the iPhone 13 (WebKit) and the Pixel 7 (Chromium) every list (both pickers and
"Go to a place") opens above its field, and the rows in sight above an on-screen keyboard of the mock-up's height are
counted.

Every wait is an event with a deadline; the checks that nothing happens (no estimate, no move) wait past the estimate's
pause or for the estimate's answer. The map's moves are counted by Leaflet's `movestart` (a fit fires it at once).
The start view is pinned at Żabi Koń through `findaline.map.view` (map-start's contract) in the init script."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_web import CSP_STUB, EDGE, WAIT, _playwright, _server  # noqa: E402

pytestmark = pytest.mark.skipif(not _playwright(), reason="needs Playwright (group ui)")

DESKTOP = {"viewport": {"width": 1400, "height": 900}}
# The start view (map-start's contract: W-A's tools/start_view.py takes this over at the merge) and the intros away
PIN = ("try { localStorage.setItem('findaline.map.view', JSON.stringify({lat: 50.1559508, lon: 19.7562722, zoom: 13}));"
       " localStorage.setItem('findaline.intro.search', 'seen'); localStorage.setItem('findaline.layer.coverage', '0');"
       " } catch (e) {}")
KEYBOARD = {"iPhone 13": 291, "Pixel 7": 280}  # px of the page an on-screen keyboard takes (the mock-up's, F4)
T = {k: v for k, v in json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                  "locales", "en.json"), encoding="utf-8")).items()
     if k.startswith(("ui.search.name_", "ui.search.no_area", "error.need_osm_name", "ui.search.osm_placeholder"))}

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
window.REFUSE_ONCE = new Set(); // names whose first estimate is refused (400)
const held = [];
window.release = () => { window.HOLD = false; held.splice(0).forEach((go) => go()); };
const answer = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"content-type": "application/json"}});
const later = (make, ms) => new Promise((done) => { const go = () => setTimeout(() => done(make()), ms); if (window.HOLD) held.push(go); else go(); });
const realFetch = window.fetch;
window.fetch = (url, init) => {
  const u = String(url);
  if (u.startsWith("/api/place")) {
    const body = JSON.parse(init.body);
    PLACE_ASKS.push(body);
    const list = body.areas ? (AREAS[body.q.toLowerCase()] || [])  // "Go to a place": five places, the first Kraków
      : ["Kraków, Polska", "Kraków, Gmina X", "Krakow am See, Deutschland", "Kraków Street, USA", "Krakowiany, Polska"]
        .map((name, i) => ({name, lat: 50.06 - i, lon: 19.94 + i, bbox: [49.97 - i, 19.79 + i, 50.13 - i, 20.22 + i], type: "city"}));
    return new Promise((done) => setTimeout(() => done(answer({places: list})), 50));
  }
  if (u.startsWith("/api/estimate")) {
    const body = JSON.parse(init.body), p = body.params;
    ESTIMATES.push({at: performance.now(), params: p});
    const named = (v) => typeof v === "string" && v.startsWith("osm:") ? v.slice(4) : null;
    const name = named(p.area) || named(p.within);
    if (name && REFUSE_ONCE.has(name)) {
      REFUSE_ONCE.delete(name);
      return later(() => answer({detail: {message: "OpenStreetMap has no area by the name " + name + ". Check the name or use another one.",
                                          code: "osm_not_found", params: {name}}}, 400), 80);
    }
    let area = name ? (OUTLINES[name] || null) : null;
    if (!name && typeof p.within === "string") {
      const [s, w, n, e] = p.within.split(",").map(Number);
      area = {type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]]};
    }
    return later(() => answer({source: "test", resolution: 1, km2: 12, tiles: 1, download_mb: 3, work_gb: 0,
                               reasons: [], messages: [], area}), 80);
  }
  if (u === "/api/jobs" && init && init.method === "POST") {
    JOBS.push(JSON.parse(init.body));
    return Promise.resolve(answer({id: "picked"}));
  }
  const edit = u.match(/^\\/api\\/jobs\\/(edit-[a-z]+)$/);
  if (edit) {
    const request = edit[1] === "edit-osm" ? {params: {area: "osm:Gozo"}, geometry: null}
      : edit[1] === "edit-limit" ? {params: {area: "cliffs", within: "osm:Gozo"}, geometry: null}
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
    elif mode == "cliffs":
        page.click(".s-where [role=radio]:text-is('Along cliffs')")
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
    page.keyboard.press("ArrowDown")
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


@pytest.mark.parametrize("cancel", ["pan", "go to a place", "refusal"])
def test_waiting_move_dropped(site, edge, cancel):
    """The move to a typed name's outline waits for its estimate; the user's own pan (a real drag) or "Go to a place"
    (P13 a) before the answer drops it, and so does a refusal: the later estimate that answers with the outline (after
    a change of the settings) moves nothing."""
    page = _open(site, edge, mode="osm")
    name = {"pan": "Gozo", "go to a place": "Comino", "refusal": "Flaky"}[cancel]
    if cancel == "refusal":
        page.evaluate("(name) => REFUSE_ONCE.add(name)", name)
    else:
        page.evaluate("() => { window.HOLD = true; }")  # the answer waits until the user's move is made
    before = len(_estimates(page))
    page.fill(OSM, name)
    page.keyboard.press("Tab")
    _wait_estimates(page, before + 1)
    if cancel == "pan":
        box = page.locator(".c-newmap").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 60, y + 40, steps=6)
        page.mouse.move(x + 120, y + 80, steps=6)
        page.mouse.up()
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
    page.context.close()
    assert state[:2] == {"edit-osm": ["Gozo", ""], "edit-limit": ["", "osm:Gozo"],
                         "edit-box": ["", "36.0,14.15,36.1,14.35"]}[edit], state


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


def test_bar_lines(site, edge):
    """The bar's lines on a desktop: T5, T12, T14, and once the field is emptied "Type the name…" with Start off; while
    a changed name is not yet left the outline and the area go (P4 a) and come back when the field is left with the
    committed name, without a new estimate."""
    page = _open(site, edge, mode="osm")
    lines = _bar_lines(page)
    page.context.close()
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
          above: l.bottom <= row.top + 0.5, underBar: l.top >= bar - 0.5}; }"""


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
        assert c["inSight"] == c["rows"], (device, name, c)
    assert lines["typed"]["problem"] == T["ui.search.name_typed_touch"], lines
    assert lines["listed"]["problem"] == T["ui.search.name_listed_touch"], lines
    assert lines["none"]["problem"] == T["ui.search.name_none_touch"], lines
    assert placeholder == T["ui.search.osm_placeholder_touch"] and errors == [], (placeholder, errors)
    assert tapped["job"]["params"]["area"] == "osm:Comino", tapped
