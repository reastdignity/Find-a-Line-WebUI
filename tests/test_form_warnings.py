"""The search form's bar writes its warnings out (the user's "1-10 ok" of 2026-12-02; search/SearchPanel.tsx
EstimateBar, search/search.css): on a desktop the sentences above the bar's line and facts, two shown and a link for
the rest; on a phone a count's row that unfolds the bar, the same list at the top; the download and the working disk
as facts; a screen reader's copy said once; the last warnings kept while the next estimate is asked for. The new search (#new of C) in Playwright's Edge over the app's page with
test_web's stubs, the estimate and the usage answered in the page (window.TEST_ESTIMATE, window.TEST_USAGE). Every wait
is an event with a deadline; a finger's taps keep test_shell_c_view_map's spacing."""

import json
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

import ui_shots  # noqa: E402
from test_shell_c_search_page import LONG_NAME, LONG_VALUES, TOUCH, _page  # noqa: E402
from test_shell_c_view_map import _tap, _tap_on  # noqa: E402
from test_web import CSP_STUB, EDGE, POINT_JS, QUEUE_FULL, WAIT, _playwright, _ready, _search_page, _server  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(),
                                reason="needs Microsoft Edge and Playwright (group ui)")

DESKTOP = {"viewport": {"width": 1280, "height": 900}}
NARROW_DESKTOP = {"viewport": {"width": 768, "height": 700}}  # the narrowest window with the form's column (AppC DESKTOP)
IPHONE = {"viewport": {"width": 390, "height": 664}, **TOUCH}  # tools/ui_shots.py's iPhone 13: the least room
PIXEL = {"viewport": {"width": 412, "height": 839}, **TOUCH}  # its Pixel 7
SMALL_ANDROID = {"viewport": {"width": 360, "height": 640}, **TOUCH}
SIDE_PHONE = {"viewport": {"width": 667, "height": 375}, **TOUCH}
PHONES = (("iphone", IPHONE), ("pixel", PIXEL))

# No event stream; /api/estimate answered with window.TEST_ESTIMATE (each request's body kept) after window.TEST_DELAY
# ms (50), or refused with the status window.TEST_FAIL when it is set (400: refused; 503: no answer); /api/usage with
# window.TEST_USAGE when it is set ("fail": no answer, so the form has no usage)
STUBS = CSP_STUB + """
window.EventSource = class { constructor() {} close() {} };
window.ESTIMATES = [];
const realFetch = window.fetch;
const answer = (body) => new Response(JSON.stringify(body), {headers: {"content-type": "application/json"}});
window.fetch = (url, init) => {
  const path = new URL(String(url), location.href).pathname;
  if (path === "/api/usage" && window.TEST_USAGE) {
    return window.TEST_USAGE === "fail" ? Promise.reject(new TypeError("no usage")) : Promise.resolve(answer(window.TEST_USAGE));
  }
  if (path !== "/api/estimate") return realFetch(url, init);
  ESTIMATES.push(JSON.parse(init.body));
  const body = window.TEST_ESTIMATE, fail = window.TEST_FAIL;
  const made = fail ? new Response(JSON.stringify({detail: "refused for the test"}), {status: fail, headers: {"content-type": "application/json"}})
    : answer(body);
  return new Promise((resolve) => setTimeout(() => resolve(made), window.TEST_DELAY || 50));
};
"""
# /api/usage of a user with the site's limits (jobs.Jobs.usage), nothing used yet
LIMITED = {"limited": True, "hours": 24, "usage": {
    "mpx": {"used": 0, "limit": 2500}, "km2": {"used": 0, "limit": 5000}, "download_mb": {"used": 0, "limit": 20000},
    "nominatim": {"used": 0, "limit": 100}, "jobs_day": {"used": 0, "limit": 20}, "jobs_active": {"used": 0, "limit": 2},
    "runs_gb": {"used": 0, "limit": 5}}, "search": {"area_km2": 100, "radius_m": 5000, "max_length_m": 1000, "bbox_km": 50,
                                                 "box_mpx": 190}}
NB = chr(0xA0)  # the no-break space between a number and its unit
LONG_WORD = "AK_" + "KenaiPeninsulaBorough_Lidar_2018_D18A_" * 2 + "x" * 10  # 89 characters without a space


def estimate(warnings: int = 0, download_mb: int = 0, survey: str = ui_shots.FORM_SURVEY, **more) -> dict:
    """An answer of /api/estimate (tools/ui_shots.py form_estimate: the notes with their codes, `reasons` as a server
    of before sent them) with `download_mb` MB to download."""
    return {**ui_shots.form_estimate(warnings, survey, **more), "download_mb": download_mb}


def sentences(found: dict) -> list:
    """The warnings' sentences of an answer, as the catalogue words them."""
    return [text for kind, text, _ in found["messages"] if kind == "warning"]


def before(found: dict, usage=None) -> str:
    return f"window.TEST_ESTIMATE = {json.dumps(found)}; window.TEST_USAGE = {json.dumps(usage)};"


# What the bar shows: the visible sentences and their boxes, the link, the count's row, the summary row, the bar's
# line, the facts (each stat's parts), the copy a screen reader hears, the whole text, the page's width
BAR_JS = """() => {
  const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const rect = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const bar = $('.s-bar'), list = $('.s-bar .s-warnings'), more = $('.s-bar .s-warn-more'), count = $('.s-bar .s-count');
  const sum = $('.s-bar .s-sum:not(.s-count)'), line = $('.s-bar .s-bar-line'), receipt = $('.s-bar .s-receipt');
  const warnings = $$('.s-bar .s-warning').filter(shown), start = $('.s-bar .s-start');
  const stat = (e) => shown(e) ? {parts: [...e.children].map((c) => c.textContent), box: rect(e), cls: e.className} : null;
  const style = (e, ...names) => { const c = getComputedStyle(e); return names.map((n) => c[n]); };
  const root = getComputedStyle($('.ui'));
  return {estimate: bar.dataset.estimate, open: bar.classList.contains('s-open'), bar: rect(bar),
    sentences: warnings.map((e) => e.querySelector('span').textContent), boxes: warnings.map(rect),
    icons: warnings.map((e) => { const i = e.querySelector('svg'); return i ? [i.getAttribute('aria-hidden'), getComputedStyle(i).color,
                                 i.querySelector('path')?.getAttribute('d')] : null; }),
    look: warnings.length ? style(warnings[0], 'fontSize', 'lineHeight', 'color', 'maxWidth', 'overflowWrap', 'borderTopWidth',
                                  'backgroundColor') : null,
    tokens: {ink: root.getPropertyValue('--ink').trim(), warn: root.getPropertyValue('--warn').trim()},
    list: shown(list) ? rect(list) : null,
    more: shown(more) ? {text: more.textContent.trim(), expanded: more.getAttribute('aria-expanded'), box: rect(more), cls: more.className} : null,
    count: shown(count) ? {text: count.innerText.trim(), expanded: count.getAttribute('aria-expanded'), box: rect(count),
                           color: getComputedStyle(count).color, title: count.title,
                           icons: [...count.querySelectorAll('svg')].map((i) => [i.getAttribute('aria-hidden'), i.querySelector('path').getAttribute('d')])} : null,
    counts: $$('.s-bar .s-count').length,
    sum: shown(sum) ? {expanded: sum.getAttribute('aria-expanded'), box: rect(sum), text: sum.innerText.trim()} : null,
    line: shown(line) ? {text: line.textContent, box: rect(line)} : null,
    receipt: shown(receipt) ? rect(receipt) : null,
    stats: $$('.s-bar .s-stat').map(stat).filter(Boolean),
    download: stat($('.s-bar .s-stat-download')), disk: stat($('.s-bar .s-stat-disk')), source: stat($('.s-bar .s-stat-source')),
    size: shown($('.s-bar .s-size')) ? rect($('.s-bar .s-size')) : null,
    change: shown($('.s-bar .s-change')) ? rect($('.s-bar .s-change')) : null,
    start: rect(start), text: bar.innerText,
    said: $$('.s-bar .s-said').map((e) => e.textContent.trim()),
    live: $$('.s-bar [aria-live]').map((e) => [e.tagName, e.className, e.getAttribute('aria-live'), shown(e)]),
    focus: document.activeElement ? document.activeElement.className : null,
    page: [document.documentElement.scrollWidth, innerWidth, innerHeight]}; }"""
# The bar's own children (tag and classes), in the DOM's order
CHILDREN_JS = "() => [...document.querySelector('.s-bar').children].map((e) => e.tagName.toLowerCase() + '.' + e.className.trim().split(/\\s+/).join('.'))"
# "Start search" whole inside the viewport and what a tap at its middle reaches; the unfolded part's scroller
START_JS = """() => { const s = document.querySelector('.s-start').getBoundingClientRect(), x = (s.left + s.right) / 2, y = (s.top + s.bottom) / 2;
  const box = document.querySelector('.s-bar .s-unfolded'), b = box ? box.getBoundingClientRect() : null;
  return {start: [s.left, s.top, s.right, s.bottom], viewport: [innerWidth, innerHeight], middle: [x, y],
          reaches: !!document.elementFromPoint(x, y)?.closest('.s-start'),
          box: box ? [b.top, b.bottom, box.scrollHeight, box.clientHeight, getComputedStyle(box).overflowY] : null}; }"""


def rgb(colour: str) -> str:
    """A token's "#rrggbb" as getComputedStyle writes a colour."""
    r, g, b = (int(colour[k:k + 2], 16) for k in (1, 3, 5))
    return f"rgb({r}, {g}, {b})"


def _form(browser, port, context: dict, found: dict, usage=None):
    """The new search with the centre set and its estimate (`found`) ready."""
    page = _page(browser, port, context, before(found, usage))
    page.evaluate(POINT_JS)
    _ready(page)
    return page


CHANGE_JS = """([found, delay, fail]) => { window.TEST_ESTIMATE = found; window.TEST_DELAY = delay; window.TEST_FAIL = fail;
  window.FINDALINE_SEARCH.setRadius(window.FINDALINE_SEARCH.radius + 50); }"""


def _again(page, found: dict, fail: int = 0, state: str = "ready"):
    """Another estimate for a changed request (the radius: no part of the summary): waits until it is ready (or, with
    `fail`, the status the server refuses with, in the `state` that makes)."""
    asked = page.evaluate("() => ESTIMATES.length")
    page.evaluate(CHANGE_JS, [found, 50, fail])
    page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === '{state}'",
                           timeout=WAIT)


def _asking(page, found: dict) -> int:
    """The request changed and its estimate asked for, the answer (`found`) held back: returns once the bar says
    "loading"; `_answered` then waits for the answer."""
    asked = page.evaluate("() => ESTIMATES.length")
    page.evaluate(CHANGE_JS, [found, 1500, 0])
    page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === 'loading'",
                           timeout=WAIT)
    return asked


def _answered(page):
    page.wait_for_function("() => document.querySelector('.s-bar').dataset.estimate === 'ready'", timeout=WAIT)


def renumbered(found: dict, need: float) -> dict:
    """`found` with another number in its fourth warning (the access mark's memory, which moves with the area)."""
    import messages
    params = {"need": need, "have": 4.6}
    notes = [*found["messages"][:3], ["warning", messages.text("error.access_skipped", **params), {"code": "access_skipped", "params": params}]]
    return {**found, "messages": notes}


def _browser(p):
    return p.chromium.launch(channel="msedge", headless=True)


def test_desktop_writes_the_warnings_out(tmp_path):
    """A desktop (1280 x 900): the warnings' sentences word for word in the estimate's order, each a plain line (no
    box, no ground) with the kit's warn icon in --warn (decoration: aria-hidden) and its words in --ink at 13 px on
    lines of 20 px, at most 84 characters wide; one and two written out with no link; with three and four the first
    two and the link "Show 1 more warning" / "Show 2 more warnings" (the kit's .u-link, aria-expanded), which opens the
    rest in place ("Show fewer") and closes them; no count of warnings anywhere in the bar; the answer's `reasons`
    (a server of before) never drawn. Without the change: no sentence is drawn (the bar says "N warnings")."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for n in (1, 2, 3, 4):
                found = estimate(n, 310, work_gb=6.2)  # `reasons`: the area's line and the disk's
                page = _form(browser, port, DESKTOP, found)
                r[n] = page.evaluate(BAR_JS)
                if n >= 3:
                    page.click(".s-warn-more")
                    page.wait_for_function(f"() => document.querySelectorAll('.s-bar .s-warning').length === {n}", timeout=WAIT)
                    r[n, "opened"] = page.evaluate(BAR_JS)
                    page.click(".s-warn-more")
                    page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 2", timeout=WAIT)
                    r[n, "closed"] = page.evaluate(BAR_JS)
                r[n, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    for n in (1, 2, 3, 4):
        found, said = r[n], sentences(estimate(n))
        assert found["sentences"] == said[:2] and r[n, "errors"] == [], (n, found)
        assert found["counts"] == 0 and not re.search(r"\d+ warnings?\b|\(s\)", found["text"]), (n, found["text"])
        assert "working grids" not in found["text"] and "tile(s)" not in found["text"] and "min)" not in found["text"], (n, found["text"])
        size, line_height, colour, max_width, wrap, border, ground = found["look"]
        assert (size, line_height, wrap, border) == ("13px", "20px", "anywhere", "0px"), (n, found["look"])
        assert colour == rgb(found["tokens"]["ink"]) and ground == "rgba(0, 0, 0, 0)", (n, found["look"], found["tokens"])
        assert max_width.endswith("px") and all(b[2] - b[0] <= float(max_width[:-2]) + 0.5 for b in found["boxes"]), (n, found)
        assert float(max_width[:-2]) < 84 * 9, (n, max_width)  # 84ch of a 13 px text: under 9 px a character
        assert found["icons"] == [["true", rgb(found["tokens"]["warn"]), "M12 4l9 16H3z"]] * min(n, 2), (n, found["icons"])
        if n <= 2:
            assert found["more"] is None, (n, found)
            continue
        rest = n - 2
        assert found["more"]["text"] == ("Show 1 more warning" if rest == 1 else f"Show {rest} more warnings"), (n, found["more"])
        assert found["more"]["expanded"] == "false" and "u-link" in found["more"]["cls"].split(), (n, found["more"])
        opened, closed = r[n, "opened"], r[n, "closed"]
        assert opened["sentences"] == said and opened["more"]["text"] == "Show fewer" and opened["more"]["expanded"] == "true", (n, opened)
        assert closed["sentences"] == said[:2] and closed["more"] == found["more"], (n, closed)
    # the first sentence of four names the survey as the catalogue does
    assert r[4]["sentences"][0] == (f"USGS's lidar survey {ui_shots.FORM_SURVEY} could not be read today, so this search uses "
                                    "the 5 m radar model. Try again tomorrow for lidar."), r[4]["sentences"]


def test_desktop_list_folds_again_for_another_set(tmp_path):
    """The opened list (four warnings) stays open when the same warnings come again with another estimate, also with
    another number inside one of them (the access mark's GiB: the fold goes by the warnings' codes, not their words);
    it is folded once the set of warnings changes (three: two shown, "Show 1 more warning"), and stays folded back at
    the four; opened again, an estimate without warnings between two equal sets folds it. Without the change: no link
    to open."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    four, three, none = estimate(4, 310), estimate(3, 310), estimate(0, 310)
    moved = renumbered(four, 7.9)
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, DESKTOP, four)
            page.click(".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            _again(page, four)
            r["same"] = page.evaluate(BAR_JS)
            _again(page, moved)
            r["moved"] = page.evaluate(BAR_JS)
            _again(page, three)
            r["other"] = page.evaluate(BAR_JS)
            _again(page, four)
            r["back"] = page.evaluate(BAR_JS)
            page.click(".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            _again(page, none)
            r["none"] = page.evaluate(BAR_JS)
            _again(page, four)
            r["after_none"] = page.evaluate(BAR_JS)
            r["errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    assert r["same"]["sentences"] == sentences(four) and r["same"]["more"]["text"] == "Show fewer", r["same"]
    assert r["moved"]["sentences"] == sentences(moved) and "7.9 GiB" in r["moved"]["sentences"][3], r["moved"]
    assert r["moved"]["more"]["text"] == "Show fewer" and r["moved"]["more"]["expanded"] == "true", r["moved"]
    assert r["other"]["sentences"] == sentences(three)[:2] and r["other"]["more"]["text"] == "Show 1 more warning", r["other"]
    assert r["other"]["more"]["expanded"] == "false", r["other"]
    assert r["back"]["sentences"] == sentences(four)[:2] and r["back"]["more"]["text"] == "Show 2 more warnings", r["back"]
    assert r["back"]["more"]["expanded"] == "false", r["back"]
    assert r["none"]["sentences"] == [] and r["none"]["more"] is None, r["none"]
    assert r["after_none"]["sentences"] == sentences(four)[:2] and r["after_none"]["more"]["expanded"] == "false", r["after_none"]
    assert r["errors"] == [], r


def test_order_in_the_bar(tmp_path):
    """Warnings first, then the bar's line (the daily limit's words of a user with limits), then the facts and Start,
    on a desktop; the limit's line no longer carries a count. Without the change: no list above the line."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, DESKTOP, estimate(2, 310), LIMITED)
            page.wait_for_selector(".s-bar .s-bar-line", timeout=WAIT)  # the usage has come
            found = page.evaluate(BAR_JS)
            children = page.evaluate(CHILDREN_JS)
            errors = page.errors
            page.context.close()
        finally:
            browser.close()
    assert found["sentences"] == sentences(estimate(2)) and errors == [], found
    assert found["line"]["text"] == "Within your daily limit (12.4 of 62500 km² at 5 m)", found["line"]
    assert found["list"][3] <= found["line"]["box"][1] + 0.5 and found["line"]["box"][3] <= found["size"][1] + 0.5, found
    assert found["line"]["box"][3] <= found["start"][1] + 0.5 and found["list"][1] >= found["bar"][1], found
    assert children[0] == "ul.s-warnings", children  # first in the DOM too: read first


def test_cost_facts(tmp_path):
    """The download fact: absent at 0 MB; "about 310 MB" with the label "to download" from 1 MB on (number and unit
    joined by a no-break space), "at least 310 MB" where the estimate knows a lower bound; it stands after the tiles.
    The disk fact "6.2 GB" with "of disk while it runs": by the estimate's flag alone (`disk_shown`: the bound and the
    site are the server's): shown with it whatever the usage says (no limits, limits, not known), absent without it
    also for a user without limits (a public site's administrator). No minutes, no folder. Without the change: none
    of the two facts exists."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    local = estimate(0, 310, work_gb=6.2, public=False)
    cases = {"none": (estimate(0, 0), None), "one": (estimate(0, 1), None), "about": (estimate(0, 310), None),
             "least": (estimate(0, 310, at_least=True), None),
             "disk": (local, None), "under": (estimate(0, 310, work_gb=3.9, public=False), None),
             "public": (estimate(0, 310, work_gb=6.2), None),  # over the bound on a public site, a user without limits
             "limited": (local, LIMITED), "unknown": (local, "fail")}
    assert local["disk_shown"] is True and cases["public"][0]["disk_shown"] is False and cases["under"][0]["disk_shown"] is False
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, (found, usage) in cases.items():
                page = _form(browser, port, DESKTOP, found, usage)
                if name == "limited":
                    page.wait_for_selector(".s-bar .s-bar-line", timeout=WAIT)
                elif usage is None:  # the local app's usage: no limits
                    page.wait_for_function("() => fetch('/api/usage').then((r) => r.json()).then((u) => u.limited === false)", timeout=WAIT)
                    page.wait_for_function("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))",
                                           timeout=WAIT)
                r[name] = page.evaluate(BAR_JS)
                r[name, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    assert all(r[name, "errors"] == [] for name in cases), r
    assert r["none"]["download"] is None and r["none"]["disk"] is None, r["none"]
    assert r["one"]["download"]["parts"] == [f"about 1{NB}MB", "to download"], r["one"]
    assert r["about"]["download"]["parts"] == [f"about 310{NB}MB", "to download"] and r["about"]["disk"] is None, r["about"]
    assert r["least"]["download"]["parts"] == [f"at least 310{NB}MB", "to download"], r["least"]
    disk = [f"6.2{NB}GB", "of disk while it runs"]
    assert r["disk"]["disk"]["parts"] == r["limited"]["disk"]["parts"] == r["unknown"]["disk"]["parts"] == disk, r
    assert r["under"]["disk"] is None and r["public"]["disk"] is None, r
    assert r["limited"]["download"]["parts"] == [f"about 310{NB}MB", "to download"], r["limited"]
    # beside the tiles: the source, the tiles, the download, the disk, in one row
    stats = [s["parts"] for s in r["disk"]["stats"]]
    assert stats[-3:] == [["4", "tiles"], [f"about 310{NB}MB", "to download"], disk], stats
    tops = {round(s["box"][1]) for s in r["disk"]["stats"][-3:]}
    assert len(tops) == 1, r["disk"]["stats"]
    # "Start search" at the bar's right edge (its 24 px), also on a row of its own under the facts and the summary
    assert r["disk"]["start"][1] >= r["disk"]["stats"][-1]["box"][3] and r["none"]["start"][1] < r["none"]["stats"][-1]["box"][3], r
    assert all(abs(r[name]["bar"][2] - 24 - r[name]["start"][2]) <= 0.5 for name in cases), {n: r[n]["start"] for n in cases}
    for name in cases:
        assert "min" not in " ".join(sum((s["parts"] for s in r[name]["stats"]), [])), (name, r[name]["stats"])
        assert "working grids" not in r[name]["text"] and "folder" not in r[name]["text"], (name, r[name]["text"])


BOX_JS = """() => { const box = document.querySelector('.s-bar .s-unfolded'), b = box.getBoundingClientRect();
  return {top: b.top, bottom: b.bottom, scrollHeight: box.scrollHeight, clientHeight: box.clientHeight, scrollTop: box.scrollTop}; }"""


@pytest.mark.parametrize("device,context", PHONES, ids=[d for d, _ in PHONES])
def test_phone_count_row_and_unfolded_bar(tmp_path, device, context):
    """A phone, folded: with one to four warnings a row of its own above the summary row: at least 44 px high, the warn
    icon and "1 warning" / "N warnings" in --warn, the summary row's chevron, aria-expanded "false", the summary row's
    title; no sentence shows and the bar is that row higher than without a warning. A tap on it unfolds the bar: the
    list at the top with one sentence (the user's answer of 2026-12-03: "A phone writes the first warning and "Show 3
    more warnings""): the first sentence whole and, with two to four, the link "Show 1 more warning" / "Show N more
    warnings" (a finger's target, 44 px), then the summary, the source with the download fact and "Change settings"
    (what lies under the box's edge at rest: test_phone_rest_state); the count's row is gone, the focus on the summary
    row (expanded). The link opens the rest ("Show fewer") and closes them; the summary row folds the bar, and with it
    the list: unfolded again, one is written. The page never scrolls sideways. Without the change: two sentences."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    shown = "(n) => document.querySelectorAll('.s-bar .s-warning').length === n"
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, context, estimate(0, 310))
            r[0] = page.evaluate(BAR_JS)
            page.context.close()
            for n in (1, 2, 3, 4):
                page = _form(browser, port, context, estimate(n, 310))
                r[n] = page.evaluate(BAR_JS)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[n, "open"], r[n, "box"] = page.evaluate(BAR_JS), page.evaluate(BOX_JS)
                if n >= 2:
                    _tap_on(page, ".s-warn-more")
                    page.wait_for_function(shown, arg=n, timeout=WAIT)
                    r[n, "more"] = page.evaluate(BAR_JS)
                    _tap_on(page, ".s-warn-more")
                    page.wait_for_function(shown, arg=1, timeout=WAIT)
                    r[n, "fewer"] = page.evaluate(BAR_JS)
                    _tap_on(page, ".s-warn-more")
                    page.wait_for_function(shown, arg=n, timeout=WAIT)
                _tap_on(page, ".s-sum:not(.s-count)")
                page.wait_for_function("() => !document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[n, "folded"] = page.evaluate(BAR_JS)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[n, "again"] = page.evaluate(BAR_JS)
                r[n, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    plain = r[0]
    assert plain["count"] is None and plain["sentences"] == [] and plain["download"] is None, plain
    for n in (1, 2, 3, 4):
        folded, opened, again, said = r[n], r[n, "open"], r[n, "folded"], sentences(estimate(n))
        count = folded["count"]
        assert count["text"] == ("1 warning" if n == 1 else f"{n} warnings") and count["expanded"] == "false", (n, count)
        assert count["box"][3] - count["box"][1] >= 43.5 and count["color"] == rgb(folded["tokens"]["warn"]), (n, count)
        assert count["icons"] == [["true", "M12 4l9 16H3z"], ["true", "M9 5l7 7-7 7"]], (n, count)  # warn, the chevron
        assert count["title"] == "Show what this search will do", (n, count)
        assert count["box"][3] <= folded["sum"]["box"][1] + 0.5 and folded["sentences"] == [] and not folded["open"], (n, folded)
        height = lambda found: found["bar"][3] - found["bar"][1]  # noqa: E731
        assert abs(height(folded) - height(plain) - (count["box"][3] - count["box"][1])) <= 0.5, (n, height(folded), height(plain))
        assert folded["line"] is None and folded["download"] is None and folded["more"] is None, (n, folded)
        # unfolded: one sentence whole at the top and the link; the summary, the source with the download, the button
        assert opened["sentences"] == said[:1] and opened["count"] is None, (n, opened)
        assert opened["sum"]["expanded"] == "true" and "s-sum" in opened["focus"].split() and "s-count" not in opened["focus"], (n, opened)
        assert all(b[0] >= opened["bar"][0] and b[2] <= opened["bar"][2] + 0.5 for b in opened["boxes"]), (n, opened)
        assert opened["boxes"][0][1] >= opened["bar"][1] and opened["list"][3] <= opened["receipt"][1] + 0.5, (n, opened)
        assert opened["receipt"][3] <= opened["source"]["box"][1] + 0.5, (n, opened)
        assert opened["download"]["parts"] == [f"about 310{NB}MB", "to download"], (n, opened)
        box = r[n, "box"]
        if box["scrollHeight"] - box["clientHeight"] <= 0:  # nothing under the box's edge: every part inside the box
            assert opened["download"]["box"][3] <= box["bottom"] + 0.5, (n, box, opened)
        assert opened["change"] and opened["change"][1] >= box["bottom"] - 0.5 and opened["change"][3] <= opened["sum"]["box"][1] + 0.5, (n, opened)
        s, (_, w, h) = opened["start"], opened["page"]
        assert s[0] >= 0 and s[2] <= w and s[3] <= h, (n, opened)
        if n == 1:
            assert opened["more"] is None, (n, opened)
        else:
            rest, link = n - 1, opened["more"]
            assert link["text"] == ("Show 1 more warning" if rest == 1 else f"Show {rest} more warnings"), (n, link)
            assert link["expanded"] == "false" and "u-link" in link["cls"].split() and link["box"][3] - link["box"][1] >= 43.5, (n, link)
            assert link["box"][1] >= opened["boxes"][0][3] - 0.5 and link["box"][3] <= opened["receipt"][1] + 0.5, (n, opened)
            more, fewer = r[n, "more"], r[n, "fewer"]
            assert more["sentences"] == said and more["more"]["text"] == "Show fewer" and more["more"]["expanded"] == "true", (n, more)
            assert fewer["sentences"] == said[:1] and fewer["more"]["text"] == link["text"], (n, fewer)
            # folded with the rest opened, then unfolded again: the list is folded too
            assert r[n, "again"]["sentences"] == said[:1] and r[n, "again"]["more"]["expanded"] == "false", (n, r[n, "again"])
        assert again["count"] == count and again["sentences"] == [] and again["sum"]["expanded"] == "false", (n, again)
        assert all(found["page"][0] <= found["page"][1] for found in (folded, opened, again)) and r[n, "errors"] == [], (n, r)


def test_start_stays_on_the_screen(tmp_path):
    """The phone's unfolded bar at its fullest (four warnings, the first with a 40-character survey name, the rest
    opened by the link; the daily limit's line; the download fact; the longest summary the form makes) at 390 x 664,
    412 x 839, 360 x 640 and on its side (667 x 375): "Start search" lies whole inside the viewport and a tap at its
    middle reaches it; the sentences and the summary scroll together inside their box (search.css: the room under the
    top bar and the map), which ends above Start; scrolled to its end, the summary's last line shows. A keyboard
    reaches the link in the box (from the summary row one step back) and scrolls the box with its arrows; the box
    holds that control and is no Tab stop of its own. After a refused start, whose error takes a row of the bar,
    Start is still whole on the upright phones (on the one held sideways it ends at the screen's edge). Without the change: no such box."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    found = estimate(4, 310, ui_shots.FORM_SURVEY_LONG, at_least=True)
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for size, context in (("390x664", IPHONE), ("412x839", PIXEL), ("360x640", SMALL_ANDROID), ("667x375", SIDE_PHONE)):
                page = _form(browser, port, context, found, LIMITED)
                _tap_on(page, ".s-tabs [data-tab=advanced]")
                page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'advanced'", timeout=WAIT)
                asked = page.evaluate("() => ESTIMATES.length")
                page.evaluate("(values) => { for (const [k, v] of Object.entries(values)) window.FINDALINE_SEARCH.setValue(k, v); }", LONG_VALUES)
                page.fill(".s-pane input[placeholder='from OpenStreetMap']", LONG_NAME)
                page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === 'ready' "
                                       f"&& window.FINDALINE_SEARCH.request.params?.name === {json.dumps(LONG_NAME)}", timeout=WAIT)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                page.evaluate("() => document.querySelector('.s-bar .s-warn-more').scrollIntoView({block: 'center'})")
                _tap_on(page, ".s-warn-more")
                page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
                page.evaluate("() => { document.querySelector('.s-bar .s-unfolded').scrollTop = 0; }")
                r[size] = page.evaluate(START_JS)
                r[size, "bar"] = page.evaluate(BAR_JS)
                # a keyboard: from the summary row one step back is the link, whose arrows scroll the box; the box holds
                # that control, so it is no Tab stop of its own (no group, no name)
                page.focus(".s-bar .s-sum:not(.s-count)")
                page.keyboard.press("Shift+Tab")
                r[size, "link"] = page.evaluate("() => document.activeElement.className")
                page.evaluate("() => { document.querySelector('.s-bar .s-unfolded').scrollTop = 0; }")
                r[size, "box"] = page.evaluate("""() => { const b = document.querySelector('.s-bar .s-unfolded');
                    return [b.getAttribute('tabindex'), b.getAttribute('role'), b.getAttribute('aria-labelledby')]; }""")
                for _ in range(3):
                    page.keyboard.press("ArrowDown")
                page.wait_for_function("() => document.querySelector('.s-bar .s-unfolded').scrollTop > 0", timeout=WAIT)
                r[size, "end"] = page.evaluate("""() => { const box = document.querySelector('.s-bar .s-unfolded');
                    box.scrollTop = box.scrollHeight; const b = box.getBoundingClientRect(), t = document.querySelector('.s-bar .s-receipt').getBoundingClientRect();
                    return [t.bottom, b.bottom, box.scrollTop]; }""")
                # a refused start: its error takes a row of the bar, and Start is still whole on an upright phone
                page.route("**/api/jobs", lambda route: route.fulfill(status=409, content_type="application/json", body=json.dumps(QUEUE_FULL))
                           if route.request.method == "POST" else route.continue_())
                _tap(page, *page.evaluate(START_JS)["middle"])
                page.wait_for_selector(".s-bar-error", timeout=WAIT)
                r[size, "refused"] = page.evaluate(START_JS)
                r[size, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    for size in ("390x664", "412x839", "360x640", "667x375"):
        s, (w, h) = r[size, "refused"]["start"], r[size, "refused"]["viewport"]
        # (on its side the box is at its least height and Start ends at the screen's very edge: 0.3 px under it)
        assert s[1] >= 0 and s[3] <= h + (0.5 if size == "667x375" else 0) and r[size, "refused"]["reaches"], (size, r[size, "refused"])
    for size in ("390x664", "412x839", "360x640", "667x375"):
        at, bar = r[size], r[size, "bar"]
        s, (w, h) = at["start"], at["viewport"]
        assert s[0] >= 0 and s[1] >= 0 and s[2] <= w and s[3] <= h and at["reaches"], (size, at)
        top, bottom, height, room, overflow = at["box"]
        assert bottom <= s[1] + 0.5 and top >= 0 and overflow == "auto" and height > room, (size, at)
        assert bar["line"]["text"].startswith("Within your daily limit") and bar["download"]["parts"][0] == f"at least 310{NB}MB", (size, bar)
        assert bar["page"][0] <= bar["page"][1], (size, bar["page"])
        assert "s-warn-more" in r[size, "link"].split(), (size, r[size, "link"])
        assert r[size, "box"] == [None, None, None], (size, r[size, "box"])
        receipt_bottom, box_bottom, scrolled = r[size, "end"]
        assert receipt_bottom <= box_bottom + 1 and scrolled > 0 and r[size, "errors"] == [], (size, r[size, "end"])
    print("the fullest bar: " + json.dumps({k: r[k] for k in ("390x664", "412x839", "360x640", "667x375")}))
    print("after a refused start: " + json.dumps({k: [r[k, "refused"]["start"], r[k, "refused"]["viewport"]]
                                                  for k in ("390x664", "412x839", "360x640", "667x375")}))


@pytest.mark.parametrize("word", [ui_shots.FORM_SURVEY_LONG, LONG_WORD], ids=["40-characters", "89-characters"])
def test_a_long_name_stays_inside_the_bar(tmp_path, word):
    """A survey name without a space (the 40 characters of a real name; 89, made up, which no line of the bar holds)
    wraps inside its line: at the narrowest window with the form's column (768 px) and on a phone of 360 px, unfolded,
    no sentence leaves the bar and neither the bar nor the page scrolls sideways. Without the change: no sentence."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    found = estimate(2, 310, word)
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, context in (("desktop", NARROW_DESKTOP), ("phone", SMALL_ANDROID)):
                page = _form(browser, port, context, found)
                if name == "phone":
                    _tap_on(page, ".s-count")
                    page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[name] = page.evaluate(BAR_JS)
                r[name, "scroll"] = page.evaluate("() => { const b = document.querySelector('.s-bar'); return [b.scrollWidth, b.clientWidth]; }")
                page.context.close()
        finally:
            browser.close()
    for name in ("desktop", "phone"):
        shown, bar = r[name], r[name]["bar"]
        written = sentences(found) if name == "desktop" else sentences(found)[:1]  # a phone writes one, then the link
        assert shown["sentences"] == written and word in shown["sentences"][0], (name, shown)
        assert all(b[0] >= bar[0] and b[2] <= bar[2] + 0.5 for b in shown["boxes"]), (name, shown["boxes"], bar)
        assert r[name, "scroll"][0] <= r[name, "scroll"][1] and shown["page"][0] <= shown["page"][1], (name, r[name, "scroll"], shown["page"])
    if word == LONG_WORD:  # it cannot stand on one line: it wrapped
        assert all(r[name]["boxes"][0][3] - r[name]["boxes"][0][1] >= 59.5 for name in ("desktop", "phone")), r  # three lines or more


# The bar's children with no warning and nothing to download: as before the warnings were written out (a guard: it
# holds before the change too), but for the desktop's copy for a screen reader (a region that must stand before its
# words come)
PLAIN_PHONE = ["button.s-sum", "p.u-sr", "div.s-size", "div.s-stat.s-stat-area", "div.s-stat.s-stat-source", "p.s-receipt",
               "button.u-btn.s-change", "button.u-btn.u-pri.u-lg.s-start"]
PLAIN_DESKTOP = ["p.u-sr", "div.s-size", "div.s-stat.s-stat-area", "div.s-stat.s-stat-source", "p.s-receipt",
                 "button.u-btn.u-pri.u-lg.s-start"]


def test_no_warning_the_bar_as_before(tmp_path):
    """No warning and nothing to download: a phone's bar has the children it had (no list, no row of the count, no
    box around the summary), folded under 110 px, its line "<goal> · <lengths> · <rig>"; a desktop's bar the same
    children plus the empty region a screen reader listens to, 72 px high, no line of its own."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, context in (("desktop", DESKTOP), *PHONES):
                page = _form(browser, port, context, {**estimate(0, 0), "tiles": 1, "reasons": []})  # as a point search here
                r[name] = page.evaluate(BAR_JS)
                r[name, "children"] = page.evaluate(CHILDREN_JS)
                page.context.close()
        finally:
            browser.close()
    assert r["desktop", "children"] == PLAIN_DESKTOP, r["desktop", "children"]
    assert r["desktop"]["bar"][3] - r["desktop"]["bar"][1] == 72 and r["desktop"]["line"] is None, r["desktop"]
    assert r["desktop"]["said"] == [] and r["desktop"]["sentences"] == [], r["desktop"]
    for name, _ in PHONES:
        assert r[name, "children"] == PLAIN_PHONE, (name, r[name, "children"])
        found = r[name]
        assert found["bar"][3] - found["bar"][1] < 110 and found["count"] is None and found["sentences"] == [], (name, found)
        assert found["sum"]["text"] == "The best lines here · 30–300 m · Rig" and found["sum"]["expanded"] == "false", (name, found)


def test_warnings_are_said_once(tmp_path):
    """A screen reader's copy: a polite region that stands in the bar before any warning comes holds every sentence
    of the estimate (all four where the desktop shows two and the phone none), each a node of its own; the visible
    list is no live region. Another estimate with the same warnings changes nothing in the region (said once: the copy
    stays while the next estimate is asked for, and so does the summary's "access not marked"); another set changes
    it; none empties it. Without the change: no copy (the count's line was not announced at all)."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    first, other, none = estimate(4, 310), estimate(3, 310), estimate(0, 310)
    watch = """() => { window.SAID = []; const region = document.querySelector('.s-bar [aria-live=polite].u-sr');
      new MutationObserver((list) => window.SAID.push(...list.map((m) => m.type))).observe(region, {childList: true, subtree: true, characterData: true}); }"""
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, context in (("desktop", DESKTOP), ("phone", IPHONE)):
                page = _page(browser, port, context, before(first))
                r[name, "early"] = page.evaluate("() => !!document.querySelector('.s-bar [aria-live=polite].u-sr')")  # before any estimate
                page.evaluate(POINT_JS)
                _ready(page)
                r[name, "shown"] = page.evaluate(BAR_JS)
                page.evaluate(watch)
                _again(page, first)
                r[name, "same"] = [page.evaluate("() => window.SAID.length"), page.evaluate(BAR_JS)["said"]]
                _again(page, other)
                r[name, "other"] = [page.evaluate("() => window.SAID.length"), page.evaluate(BAR_JS)["said"]]
                _again(page, none)
                r[name, "none"] = page.evaluate(BAR_JS)["said"]
                r[name, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    for name in ("desktop", "phone"):
        shown = r[name, "shown"]
        assert r[name, "early"] and shown["said"] == sentences(first) and r[name, "errors"] == [], (name, shown)
        assert len(shown["sentences"]) == (2 if name == "desktop" else 0), (name, shown)
        # the regions of the bar: the copy (and, on a desktop, the summary as before); the visible list is none
        assert all("s-warnings" not in cls and "s-warning" not in cls for _, cls, _, _ in shown["live"]), (name, shown["live"])
        assert r[name, "same"] == [0, sentences(first)], (name, r[name, "same"])
        assert r[name, "other"][0] > 0 and r[name, "other"][1] == sentences(other), (name, r[name, "other"])
        assert r[name, "none"] == [], (name, r[name, "none"])


HELD_JS = """() => { const $$ = (s) => [...document.querySelectorAll(s)], bar = document.querySelector('.s-bar').getBoundingClientRect();
  const map = document.querySelector('.c-placemap').getBoundingClientRect();
  return {estimate: document.querySelector('.s-bar').dataset.estimate, height: bar.height, mapBottom: map.bottom,
          sentences: $$('.s-bar .s-warning span').map((e) => e.textContent), marks: $$('.s-bar .s-warning').map((e) => e.dataset.mark ?? null),
          list: document.querySelector('.s-bar .s-warnings')?.dataset.mark ?? null, said: $$('.s-bar .s-said').length,
          receipt: document.querySelector('.s-bar .s-receipt').innerText}; }"""
MARK_JS = """() => { document.querySelector('.s-bar .s-warnings').dataset.mark = 'list';
  document.querySelectorAll('.s-bar .s-warning').forEach((e, i) => { e.dataset.mark = String(i); }); }"""


@pytest.mark.parametrize("size", [(1280, 900), (1024, 768)], ids=["1280x900", "1024x768"])
def test_warnings_stay_while_the_next_estimate_is_asked_for(tmp_path, size):
    """While the next estimate is asked for (the radius changed: "loading", its answer held back) the last estimate's
    warnings stay drawn: the same list and the same lines (the nodes marked before the change), the summary's "access
    not marked" too, so the bar keeps its height and the map its bottom edge from "ready" over "loading" to "ready"
    (1280 x 900 and 1024 x 768; an estimate with nothing to download: a download fact is a row's width of its own).
    They go when the next answer has no warning, when the estimate is refused (400), when no answer comes (503), when
    it is paused (429: too many estimates) and when the request is incomplete (the place cleared). Without the change: the list left at every change and the
    bar jumped by its height."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    # (a circle's estimate with a source as short as "Estimating…": the facts' own row keeps its width while asking)
    plain = {"source": "test", "tiles": 1, "km2": None, "resolution": 1}
    found, none = {**estimate(4, 0), **plain}, {**estimate(0, 0), **plain}
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, {"viewport": {"width": size[0], "height": size[1]}}, found)
            page.evaluate(MARK_JS)
            r["ready"] = page.evaluate(HELD_JS)
            _asking(page, found)
            r["loading"] = page.evaluate(HELD_JS)
            _answered(page)
            r["again"] = page.evaluate(HELD_JS)
            _again(page, none)
            r["none"] = page.evaluate(HELD_JS)
            _again(page, found)
            _again(page, found, fail=400, state="refused")
            r["refused"] = page.evaluate(HELD_JS)
            _again(page, found)
            _again(page, found, fail=503, state="unavailable")
            r["unavailable"] = page.evaluate(HELD_JS)
            _again(page, found)
            _again(page, found, fail=429, state="paused")
            r["paused"] = page.evaluate(HELD_JS)
            _again(page, found)
            r["back"] = page.evaluate(HELD_JS)
            page.evaluate("() => window.FINDALINE_SEARCH.clear()")
            page.wait_for_function("() => document.querySelector('.s-bar').dataset.estimate === 'incomplete'", timeout=WAIT)
            r["incomplete"] = page.evaluate(HELD_JS)
            r["errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    ready, loading, again = r["ready"], r["loading"], r["again"]
    assert ready["sentences"] == sentences(found)[:2] and ready["marks"] == ["0", "1"] and ready["said"] == 4, ready
    assert loading["estimate"] == "loading" and loading["sentences"] == ready["sentences"], loading
    assert loading["marks"] == ["0", "1"] and loading["list"] == "list" and loading["said"] == 4, loading  # the same nodes
    assert again["marks"] == ["0", "1"] and again["list"] == "list" and again["sentences"] == ready["sentences"], again
    assert "access not marked" in ready["receipt"] and loading["receipt"] == ready["receipt"] == again["receipt"], r
    assert ready["height"] == loading["height"] == again["height"], (ready["height"], loading["height"], again["height"])
    assert ready["mapBottom"] == loading["mapBottom"] == again["mapBottom"], r
    for name in ("none", "refused", "unavailable", "paused", "incomplete"):
        assert r[name]["sentences"] == [] and r[name]["list"] is None and r[name]["said"] == 0, (name, r[name])
    assert r["back"]["sentences"] == ready["sentences"] and r["errors"] == [], r
    print("the bar's height at %dx%d: " % size + json.dumps({k: [r[k]["height"], r[k]["mapBottom"]] for k in ("ready", "loading", "again", "none")}))


def test_phone_box_keeps_its_place_while_asking(tmp_path):
    """A phone's unfolded bar with the rest of four warnings opened and its box scrolled: while the next estimate is
    asked for and when it comes with the same warnings, the box is the same element (marked before), still scrolled
    where it was, the list still open; scrolled to its end, it stays there while asking (the facts' row keeps its
    room: the code review's N2 saw it clamped from 176 to 153 px). Folded while asking, the bar is as high as folded and
    ready.
    Without the change: the box was made again at every change, at its top."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    found = estimate(4, 310, ui_shots.FORM_SURVEY_LONG)
    state = """() => { const box = document.querySelector('.s-bar .s-unfolded');
      return box ? [box.dataset.mark ?? null, box.scrollTop, document.querySelectorAll('.s-bar .s-warning').length,
                    document.querySelector('.s-bar .s-warn-more')?.textContent.trim(), document.querySelector('.s-bar').dataset.estimate,
                    box.scrollHeight - box.clientHeight] : null; }"""
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, IPHONE, found)
            _tap_on(page, ".s-count")
            page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
            page.evaluate("() => document.querySelector('.s-bar .s-warn-more').scrollIntoView({block: 'center'})")
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            page.evaluate("() => { const box = document.querySelector('.s-bar .s-unfolded'); box.dataset.mark = 'box'; box.scrollTop = 30; }")
            r["ready"] = page.evaluate(state)
            _asking(page, found)
            r["loading"] = page.evaluate(state)
            _answered(page)
            r["again"] = page.evaluate(state)
            # scrolled to its end: the facts' row keeps its room while asking, so the box keeps its scroll height
            page.evaluate("() => { const box = document.querySelector('.s-bar .s-unfolded'); box.scrollTop = box.scrollHeight; }")
            r["end"] = page.evaluate(state)
            _asking(page, found)
            r["end loading"] = page.evaluate(state)
            _answered(page)
            # folded while asking: the folded bar is as high as when it is folded and ready (the facts' room is in
            # the box, folded away)
            asked = page.evaluate("() => ESTIMATES.length")
            page.evaluate(CHANGE_JS, [found, 4000, 0])
            page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === 'loading'", timeout=WAIT)
            r["rooms"] = page.evaluate("() => document.querySelectorAll('.s-bar .s-room').length")
            _tap_on(page, ".s-sum:not(.s-count)")
            page.wait_for_function("() => !document.querySelector('.s-bar.s-open')", timeout=WAIT)
            height = "() => [document.querySelector('.s-bar').dataset.estimate, document.querySelector('.s-bar').getBoundingClientRect().height]"
            r["folded"] = page.evaluate(height)
            _answered(page)
            r["folded ready"] = page.evaluate(height)
            r["errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    assert r["ready"][:4] == ["box", 30, 4, "Show fewer"] and r["ready"][5] > 60, r  # it scrolls well past 30 px
    assert r["loading"][:5] == ["box", 30, 4, "Show fewer", "loading"], r
    assert r["again"][:5] == ["box", 30, 4, "Show fewer", "ready"] and r["errors"] == [], r
    assert r["end"][1] > 60 and r["end loading"][4] == "loading" and abs(r["end loading"][1] - r["end"][1]) <= 1, r
    assert r["rooms"] == 3 and r["folded"][0] == "loading" and abs(r["folded"][1] - r["folded ready"][1]) <= 0.5, r


# The rest state of a phone's unfolded bar (the user's answer of 2026-12-03: "A phone writes the first warning and
# "Show 3 more warnings" ... on a 360 px phone a little may still lie below, so the box's lower edge fades softly
# whenever more lies under it"): px of the box's content under its lower edge, measured, by "<size> <survey name>
# <daily limit's line> <warnings>" (0: all of it in sight). "plain": the survey name of ui_shots' pictures (21
# characters), "long": its 40-character one; "limit": a user with the site's limits (the line "Within your daily
# limit" stands in the box), "none": without limits. Measured in Edge on 2026-12-03 (fix round 2): all of it in sight
# but where named here: the limit's line by 3 px on the iPhone 13 and by 19 px at 360 x 640 under the long name with
# the link; held sideways the link, the summary and the facts (one sentence fits).
REST_SIZES = (("412x839", PIXEL), ("390x664", IPHONE), ("360x640", SMALL_ANDROID))
REST_STATES = [(size, context, name, limit, n) for size, context in REST_SIZES for name in ("plain", "long")
               for limit in ("none", "limit") for n in (1, 2, 4)]
REST_STATES += [("667x375", SIDE_PHONE, "plain", limit, 2) for limit in ("none", "limit")]
REST_HIDDEN = {**{f"{size} {name} {limit} {n}": 0 for size, _, name, limit, n in REST_STATES},
               "390x664 long limit 2": 3, "390x664 long limit 4": 3, "360x640 long limit 2": 19, "360x640 long limit 4": 19,
               "667x375 plain none 2": 94, "667x375 plain limit 2": 113}
# The parts of the unfolded bar (each [top, bottom], null where it is not drawn), its box and whether its fade shows
REST_JS = """() => { const box = document.querySelector('.s-bar .s-unfolded'), b = box.getBoundingClientRect();
  const of = (s) => { const e = document.querySelector('.s-bar ' + s); if (!e || !e.getClientRects().length) return null;
                      const r = e.getBoundingClientRect(); return [r.top, r.bottom]; };
  const start = document.querySelector('.s-start').getBoundingClientRect(), change = document.querySelector('.s-change').getBoundingClientRect();
  const fade = getComputedStyle(box, '::after');
  return {box: [b.top, b.bottom, box.scrollHeight, box.clientHeight, box.scrollTop],
          sentences: [...document.querySelectorAll('.s-bar .s-warning')].map((e) => { const r = e.getBoundingClientRect(); return [r.top, r.bottom]; }),
          link: of('.s-warn-more'), linkText: document.querySelector('.s-bar .s-warn-more')?.textContent.trim() ?? null,
          summary: of('.s-receipt'), source: of('.s-stat-source'), download: of('.s-stat-download'), line: of('.s-unfolded .s-bar-line'),
          fade: box.classList.contains('s-below') && fade.display === 'block', fadeHeight: fade.height,
          change: [change.top, change.bottom], start: [start.top, start.bottom], viewport: innerHeight}; }"""


def _rest(browser, port, context: dict, found: dict, usage=None):
    """A phone's bar unfolded by its count's row (with `usage`: the daily limit's line come); the page."""
    page = _form(browser, port, context, found, usage)
    if usage:
        page.wait_for_selector(".s-bar .s-bar-line", state="attached", timeout=WAIT)
    _tap_on(page, ".s-count")
    page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
    page.wait_for_function("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))", timeout=WAIT)
    return page


def test_phone_rest_state(tmp_path):
    """A phone's unfolded bar at rest, at 412 x 839, 390 x 664 and 360 x 640, with the pictures' survey name and with
    its 40-character one, with and without the daily limit's line, with one, two and four warnings, and on a phone
    held sideways (667 x 375) with two: the first sentence written out whole and in sight, with two and four the link
    "Show 1 more warning" / "Show 3 more warnings" under it, whole in sight upright (held sideways the box holds the
    one sentence and the link lies under its edge; with one warning, no link); "Change settings" under
    the box and "Start search" on the screen; the box's content under its lower edge is REST_HIDDEN's (measured,
    1 px either way), and the fade shows exactly when there is some; where there is none the summary, the source, the
    download and the limit's line are all in the box's sight. The printed table names what lies under the edge.
    Without the change: two sentences are written (the box scrolls by more, and no fade)."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    surveys = {"plain": ui_shots.FORM_SURVEY, "long": ui_shots.FORM_SURVEY_LONG}
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for size, context, name, limit, n in REST_STATES:
                page = _rest(browser, port, context, estimate(n, 310, surveys[name]), LIMITED if limit == "limit" else None)
                r[f"{size} {name} {limit} {n}"] = page.evaluate(REST_JS)
                r[f"{size} {name} {limit} {n}", "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    measured = {}
    for key in (k for k in r if isinstance(k, str)):
        top, bottom, height, room, _ = r[key]["box"]
        measured[key] = [max(0, round(height - room)),
                         [part for part in ("link", "summary", "source", "download", "line") if r[key][part] and r[key][part][1] > bottom + 0.5]]
    print("the rest state: " + json.dumps(measured))
    for key, (hidden, under) in measured.items():
        at, n = r[key], int(key.split()[-1])
        top, bottom = at["box"][:2]
        assert r[key, "errors"] == [] and len(at["sentences"]) == 1, (key, at)
        assert all(t >= top - 0.5 and b <= bottom + 0.5 for t, b in at["sentences"]), (key, at)
        if n == 1:
            assert at["link"] is None, (key, at)
        else:
            assert at["linkText"] == ("Show 1 more warning" if n == 2 else f"Show {n - 1} more warnings"), (key, at)
            if not key.startswith("667x375"):  # held sideways the box holds one sentence: the link lies under its edge
                assert at["link"][1] <= bottom + 0.5, (key, at)  # the link whole in sight
        assert at["change"][0] >= bottom - 0.5 and at["start"][1] <= at["viewport"] + 0.5, (key, at)
        assert at["fade"] == (hidden > 0) and at["fadeHeight"] == "24px", (key, at)
        if hidden == 0:
            assert under == [], (key, measured[key], at)
    assert {key: hidden for key, (hidden, _) in measured.items() if abs(hidden - REST_HIDDEN.get(key, -9)) > 1} == {}, measured


# The fade of a box (`selector`): drawn ([its class, its ::after shown]), its look, and what lies under the box's edge
FADE_JS = """(selector) => { const box = document.querySelector(selector), after = getComputedStyle(box, '::after'), b = box.getBoundingClientRect();
  return {fade: box.classList.contains('s-below') && after.display === 'block', image: after.backgroundImage, press: after.pointerEvents,
          position: after.position, height: after.height, under: Math.round(box.scrollHeight - box.clientHeight - box.scrollTop),
          scrollHeight: box.scrollHeight, top: b.top, bottom: b.bottom}; }"""
FRAMES = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))"


def _fade(page, selector: str = ".s-bar .s-unfolded") -> dict:
    page.wait_for_function(FRAMES, timeout=WAIT)
    return page.evaluate(FADE_JS, selector)


def _scroll_box(page, top: str, selector: str = ".s-bar .s-unfolded") -> dict:
    """The box scrolled to `top` (a script's expression of `box`), as a finger's scroll ends: its scroll event."""
    page.evaluate(f"() => {{ const box = document.querySelector('{selector}'); box.scrollTop = {top}; }}")
    return _fade(page, selector)


def test_fade_follows_more_below(tmp_path):
    """The lower edge of a phone's box fades exactly while more of its content lies under that edge (the user's answer
    of 2026-12-03: "the box's lower edge fades softly whenever more lies under it"): four warnings on the iPhone, the
    rest opened (more below: the fade), scrolled to the end (none), back to the top (the fade), the list folded by
    another estimate's set of warnings and one warning (whatever lies below then), and the screen made taller (all of
    it in sight: none). The fade: 24 px, sticky at the edge, a gradient to the bar's ground, taking no press and no
    room (the box's scroll height is the same without it); a finger's tap at the lowest visible line, under the fade,
    reaches the link there. With forced colours no gradient is drawn (the content is cut by the edge). The summary
    that scrolls by itself (no warning, a long summary on a phone held sideways) fades the same way. Without the
    change: no fade anywhere."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    four, three, one = (estimate(n, 310, ui_shots.FORM_SURVEY_LONG) for n in (4, 3, 1))
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _rest(browser, port, IPHONE, four)
            r["rest"] = _fade(page)
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            r["more"] = _scroll_box(page, "0")
            r["end"] = _scroll_box(page, "box.scrollHeight")
            r["top"] = _scroll_box(page, "0")
            # no room taken: the box's scroll height without the fade
            r["room"] = page.evaluate("""() => { const box = document.querySelector('.s-bar .s-unfolded'), with_ = box.scrollHeight;
                box.classList.remove('s-below'); const without = box.scrollHeight; box.classList.add('s-below'); return [with_, without]; }""")
            # the link "Show fewer" under the fade: a tap at its middle reaches it (and folds the list)
            r["under"] = page.evaluate("""() => { const box = document.querySelector('.s-bar .s-unfolded'), link = box.querySelector('.s-warn-more');
                const at = link.getBoundingClientRect(), b = box.getBoundingClientRect();
                box.scrollTop += (at.top + at.bottom) / 2 - (b.bottom - 8);
                const now = link.getBoundingClientRect(), x = (now.left + now.right) / 2, y = (now.top + now.bottom) / 2;
                return {x, y, edge: b.bottom, hit: !!document.elementFromPoint(x, y)?.closest('.s-warn-more')}; }""")
            r["under", "fade"] = _fade(page)
            _tap(page, r["under"]["x"], r["under"]["y"])
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 1", timeout=WAIT)
            r["tapped"] = page.evaluate("() => document.querySelector('.s-bar .s-warn-more').getAttribute('aria-expanded')")
            # opened again, then another set of warnings folds the list; then one warning
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            _scroll_box(page, "0")
            _again(page, three)
            r["three"] = _fade(page)
            _again(page, one)
            r["one"] = _fade(page)
            _again(page, four)
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            r["before turn"] = _scroll_box(page, "0")
            page.set_viewport_size({"width": 390, "height": 1200})
            page.wait_for_function("() => !document.querySelector('.s-bar .s-unfolded').classList.contains('s-below')", timeout=WAIT)
            r["tall"] = _fade(page)
            r["errors"] = page.errors
            page.context.close()
            # forced colours: the gradient is not drawn
            page = _rest(browser, port, {**IPHONE, "forced_colors": "active"}, four)
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            r["forced"] = _scroll_box(page, "0")
            page.context.close()
            # the summary alone (no warning), long, on a phone held sideways: it scrolls by itself, and fades
            page = _form(browser, port, SIDE_PHONE, estimate(0, 310))
            _tap_on(page, ".s-tabs [data-tab=advanced]")
            page.wait_for_function("() => window.FINDALINE_SEARCH.tab === 'advanced'", timeout=WAIT)
            asked = page.evaluate("() => ESTIMATES.length")
            page.evaluate("(values) => { for (const [k, v] of Object.entries(values)) window.FINDALINE_SEARCH.setValue(k, v); }", LONG_VALUES)
            page.fill(".s-pane input[placeholder='from OpenStreetMap']", LONG_NAME)
            page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === 'ready'", timeout=WAIT)
            _tap_on(page, ".s-sum")
            page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
            r["summary"] = _scroll_box(page, "0", ".s-bar .s-receipt")
            r["summary end"] = _scroll_box(page, "box.scrollHeight", ".s-bar .s-receipt")
            r["summary errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    for name in ("rest", "three", "one", "before turn", "tall", "summary", "summary end"):
        assert r[name]["fade"] == (r[name]["under"] > 0), (name, r[name])
    assert r["more"]["fade"] and r["more"]["under"] > 24 and not r["end"]["fade"] and r["end"]["under"] <= 1 and r["top"]["fade"], r
    assert r["before turn"]["fade"] and not r["tall"]["fade"] and r["tall"]["under"] <= 1, r
    look = r["more"]
    assert (look["height"], look["press"], look["position"]) == ("24px", "none", "sticky") and "linear-gradient" in look["image"], look
    assert r["room"][0] == r["room"][1], r["room"]
    assert r["under"]["hit"] and r["under"]["y"] > r["under"]["edge"] - 24 and r["under", "fade"]["fade"] and r["tapped"] == "false", r
    assert r["forced"]["image"] == "none" and r["forced"]["under"] > 0, r["forced"]
    assert r["summary"]["fade"] and not r["summary end"]["fade"], (r["summary"], r["summary end"])
    assert r["errors"] == [] and r["summary errors"] == [], r
    print("the fade: " + json.dumps({k: [r[k]["fade"], r[k]["under"]] for k in ("rest", "more", "end", "top", "three", "one", "tall", "summary")}))


def test_phone_link_kept_in_sight(tmp_path):
    """After "Show 3 more warnings" on a phone the link it became ("Show fewer") stays in sight inside the box, above
    the fade (the design review's B: it moved under the box's edge); "Show fewer" pressed with the box scrolled to its
    end keeps "Show 3 more warnings" in sight too. Only the box scrolls: the page and the form's column stay where
    they were. Without the change: the link lies under the box's edge after the first press."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    sight = """() => { const box = document.querySelector('.s-bar .s-unfolded'), link = box.querySelector('.s-warn-more');
      const b = box.getBoundingClientRect(), l = link.getBoundingClientRect();
      return {box: [b.top, b.bottom], link: [l.top, l.bottom], text: link.textContent.trim(), scrolled: box.scrollTop,
              page: document.scrollingElement.scrollTop, form: document.querySelector('.c-form').scrollTop}; }"""
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for size, context in (("390x664", IPHONE), ("360x640", SMALL_ANDROID)):
                page = _rest(browser, port, context, estimate(4, 310, ui_shots.FORM_SURVEY_LONG))
                r[size, "rest"] = page.evaluate(sight)
                _tap_on(page, ".s-warn-more")
                page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
                page.wait_for_function(FRAMES, timeout=WAIT)
                r[size, "more"] = page.evaluate(sight)
                page.evaluate("() => { const box = document.querySelector('.s-bar .s-unfolded'); box.scrollTop = box.scrollHeight; }")
                _tap_on(page, ".s-warn-more")
                page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 1", timeout=WAIT)
                page.wait_for_function(FRAMES, timeout=WAIT)
                r[size, "fewer"] = page.evaluate(sight)
                r[size, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    for size in ("390x664", "360x640"):
        rest, more, fewer = r[size, "rest"], r[size, "more"], r[size, "fewer"]
        assert more["text"] == "Show fewer" and fewer["text"] == "Show 3 more warnings", r
        for at in (more, fewer):
            assert at["link"][0] >= at["box"][0] - 0.5 and at["link"][1] <= at["box"][1] - 24 + 0.5, (size, at)
            assert (at["page"], at["form"]) == (rest["page"], rest["form"]), (size, rest, at)
        assert more["scrolled"] > 0 and r[size, "errors"] == [], (size, more)


def test_box_tab_stop_only_when_needed(tmp_path):
    """A phone's box is a Tab stop of its own only while it scrolls and holds no control (axe-core's
    scrollable-region-focusable; the design review's 6, the code review's N2): with one warning on a phone held
    sideways (it scrolls, no link) a group named by what it holds, the count's words and the summary row's
    ("1 warning The best lines here · …"), reached by Shift+Tab from the summary row, its ring drawn, its arrows
    scrolling it; with one warning on the Pixel (it does not scroll) and with four on the iPhone (the link is in
    it) no stop, no group, no name. Without the change: a stop named "N warnings" in all three."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    attrs = """() => { const b = document.querySelector('.s-bar .s-unfolded');
      const name = (b.getAttribute('aria-labelledby') || '').split(' ').filter(Boolean).map((id) => document.getElementById(id).textContent).join(' ');
      return [b.getAttribute('tabindex'), b.getAttribute('role'), name, b.scrollHeight - b.clientHeight > 1]; }"""
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, context, n in (("side", SIDE_PHONE, 1), ("pixel", PIXEL, 1), ("iphone", IPHONE, 4)):
                page = _rest(browser, port, context, estimate(n, 310))
                r[name] = page.evaluate(attrs)
                if name == "side":
                    page.focus(".s-bar .s-sum:not(.s-count)")
                    page.keyboard.press("Shift+Tab")
                    r["focus"] = page.evaluate("() => [document.activeElement.className, getComputedStyle(document.activeElement).boxShadow !== 'none']")
                    page.keyboard.press("ArrowDown")
                    page.wait_for_function("() => document.querySelector('.s-bar .s-unfolded').scrollTop > 0", timeout=WAIT)
                    r["kept"] = page.evaluate(attrs)  # scrolled, focused: still the stop
                r[name, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    assert r["side"][:2] == ["0", "group"] and r["side"][3], r["side"]
    assert r["side"][2] == "1 warning The best lines here · 30–300 m · Rig", r["side"]
    assert r["focus"][0].split()[0] == "s-unfolded" and r["focus"][1], r["focus"]  # the box, its ring drawn
    assert r["kept"][:3] == r["side"][:3], r["kept"]
    assert r["pixel"] == [None, None, "", False] and r["iphone"][:3] == [None, None, ""], r
    assert all(r[name, "errors"] == [] for name in ("side", "pixel", "iphone")), r


# The form's column above a phone's bar: hidden or not, the strip that would show (the bar's top less the column's),
# its first row as laid out (the tabs' bottom from the column's top), the map's lower edge, the bar's top, the
# column's controls a keyboard or a finger could reach, and what a tap in the strip's middle meets
STRIP_JS = """() => { const column = document.querySelector('.c-form'), c = column.getBoundingClientRect();
  const bar = document.querySelector('.s-bar').getBoundingClientRect(), tabs = document.querySelector('.c-form .s-tabs').getBoundingClientRect();
  const controls = [...column.querySelectorAll('button, input, select, a[href], [tabindex]')].filter((e) => e.getClientRects().length
    && getComputedStyle(e).visibility === 'visible');
  const y = (c.top + bar.top) / 2, hit = bar.top - c.top > 1 ? document.elementFromPoint(c.left + c.width / 2, y) : null;
  return {hidden: getComputedStyle(column).visibility === 'hidden', strip: bar.top - c.top, row: tabs.bottom - c.top + column.scrollTop,
          map: document.querySelector('.c-placemap').getBoundingClientRect().bottom, bar: bar.top, controls: controls.length,
          hit: hit ? !!hit.closest('.c-form') : null, cls: document.querySelector('.s-bar').className}; }"""
# The element a keyboard reaches by Shift+Tab from `selector`, and whether it lies in the form's column
BACK_JS = """() => { const a = document.activeElement; return [a.className, !!a.closest('.c-form')]; }"""
# The map's lower edge and the bar's top with the column hidden and, for a moment, shown (the class taken off)
PLACES_JS = """() => { const bar = document.querySelector('.s-bar'), at = () => [document.querySelector('.c-placemap').getBoundingClientRect().bottom,
  bar.getBoundingClientRect().top]; const hidden = at(); bar.classList.remove('s-hides-form'); const shown = at();
  bar.classList.add('s-hides-form'); return [hidden, shown]; }"""


def test_form_strip_hidden_when_thinner_than_tabs(tmp_path):
    """While a phone's bar is unfolded, the form's column is hidden whenever less than its first row (the tabs) would
    show above the bar (the user's answer of 2026-12-03, "Hide a strip too thin for the tabs"): the iPhone 13 with one
    sentence and the link (a strip of about 12 to 32 px), the iPhone after a refused start with the rest opened, and a
    phone held sideways: hidden, none of its controls reachable (a Shift+Tab from the bar's first control leaves the
    column out; a tap in the strip meets no part of it), the map and the bar where they were. The Pixel with four
    warnings (the tabs and the heading above the bar): shown, as before. Folding the bar brings the column back, and
    a Shift+Tab from the count's row reaches its last control. Without the change: the column is never hidden."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, context, n in (("iphone", IPHONE, 4), ("pixel", PIXEL, 4), ("side", SIDE_PHONE, 2)):
                page = _form(browser, port, context, estimate(n, 310))
                r[name, "folded"] = page.evaluate(STRIP_JS)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                page.wait_for_function(FRAMES, timeout=WAIT)
                r[name] = page.evaluate(STRIP_JS)
                r[name, "places"] = page.evaluate(PLACES_JS)
                if name == "iphone":
                    page.focus(".s-bar .s-warn-more")
                    page.keyboard.press("Shift+Tab")
                    r["back hidden"] = page.evaluate(BACK_JS)
                    _tap_on(page, ".s-sum:not(.s-count)")
                    page.wait_for_function("() => !document.querySelector('.s-bar.s-open')", timeout=WAIT)
                    page.wait_for_function(FRAMES, timeout=WAIT)
                    r["iphone", "again"] = page.evaluate(STRIP_JS)
                    page.focus(".s-bar .s-count")
                    page.keyboard.press("Shift+Tab")
                    r["back shown"] = page.evaluate(BACK_JS)
                r[name, "errors"] = page.errors
                page.context.close()
            # a refused start with the rest opened (the error's row: about 21 px of the tabs before)
            page = _rest(browser, port, IPHONE, estimate(4, 310, ui_shots.FORM_SURVEY_LONG))
            _tap_on(page, ".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            page.route("**/api/jobs", lambda route: route.fulfill(status=409, content_type="application/json", body=json.dumps(QUEUE_FULL))
                       if route.request.method == "POST" else route.continue_())
            _tap(page, *page.evaluate(START_JS)["middle"])
            page.wait_for_selector(".s-bar-error", timeout=WAIT)
            page.wait_for_function(FRAMES, timeout=WAIT)
            r["refused"] = page.evaluate(STRIP_JS)
            r["refused", "errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    for name in ("iphone", "side", "refused"):
        at = r[name]
        assert at["hidden"] and at["strip"] < at["row"] and at["controls"] == 0 and at["hit"] in (None, False), (name, at)
        assert "s-hides-form" in at["cls"].split() and r[name, "errors"] == [], (name, at)
    for name in ("iphone", "side"):  # hiding moves neither the map nor the bar
        assert r[name, "places"][0] == r[name, "places"][1] and not r[name, "folded"]["hidden"], (name, r[name, "places"], r[name, "folded"])
    pixel = r["pixel"]
    assert not pixel["hidden"] and pixel["strip"] >= pixel["row"] and pixel["controls"] > 0, pixel
    assert not r["back hidden"][1], r["back hidden"]
    again = r["iphone", "again"]
    assert not again["hidden"] and again["controls"] > 0 and r["back shown"][1], (again, r["back shown"])
    print("the strip: " + json.dumps({k: [r[k]["hidden"], round(r[k]["strip"], 1), round(r[k]["row"], 1)] for k in ("iphone", "pixel", "side", "refused")}))


HOLD_JS = """() => { const bar = document.querySelector('.s-bar'), map = document.querySelector('.c-placemap').getBoundingClientRect();
  const first = document.querySelector('.s-bar .s-warning'), start = document.querySelector('.s-bar .s-start').getBoundingClientRect();
  return {estimate: bar.dataset.estimate, mapBottom: map.bottom, height: bar.getBoundingClientRect().height, minHeight: bar.style.minHeight,
          first: first ? first.getBoundingClientRect().top : null, start: start.top, rooms: document.querySelectorAll('.s-bar .s-room').length,
          facts: [...document.querySelectorAll('.s-bar .s-stat-source')].map((e) => e.textContent),
          sentences: document.querySelectorAll('.s-bar .s-warning').length}; }"""
# The code review's table (2026-12-03, T2): an estimate with two warnings and no facts of its own (source "test", one
# tile, nothing to download), two warnings with 4 tiles and 310 MB, no warning with 4 tiles and 310 MB; and the second
# for a user with the site's limits (the daily limit's line, which needs an estimate)
HOLD_CASES = {"two, no facts": ({**estimate(2, 0), "source": "test", "tiles": 1, "km2": None, "resolution": 1}, None),
              "two, 4 tiles, 310 MB": (estimate(2, 310), None), "none, 4 tiles, 310 MB": (estimate(0, 310), None),
              "two, 4 tiles, 310 MB, limits": (estimate(2, 310), LIMITED)}


@pytest.mark.parametrize("size", [(1280, 900), (1024, 768)], ids=["1280x900", "1024x768"])
def test_bar_keeps_its_height_while_asking(tmp_path, size):
    """Neither the map's lower edge nor "Start search" moves from "ready" over "loading" to "ready" (the next estimate
    held back), for the code review's three estimates and one with the daily limit's line: while waiting, the facts
    keep the room they had (empty boxes of their sizes, "Estimating…" in the first: no stale fact) and so does the
    limit's line (an empty line of its height); the first warning stays where it was; the bar has no min-height of
    its own. After a refusal, and after a pause (429, whose kept warnings go), the next wait keeps no room
    ("Estimating…" alone). Without the change: the map's edge moved by 33 to 56 px (round 1), Start by 45 to 57 px
    (round 2)."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, (found, usage) in HOLD_CASES.items():
                page = _form(browser, port, {"viewport": {"width": size[0], "height": size[1]}}, found, usage)
                if usage:
                    page.wait_for_selector(".s-bar .s-bar-line", timeout=WAIT)  # the usage has come
                r[name, "ready"] = page.evaluate(HOLD_JS)
                _asking(page, found)
                r[name, "loading"] = page.evaluate(HOLD_JS)
                _answered(page)
                r[name, "again"] = page.evaluate(HOLD_JS)
                _again(page, found, fail=400, state="refused")
                r[name, "refused"] = page.evaluate(HOLD_JS)
                _asking(page, found)
                r[name, "after refused"] = page.evaluate(HOLD_JS)
                _answered(page)
                _again(page, found, fail=429, state="paused")
                r[name, "paused"] = page.evaluate(HOLD_JS)
                _asking(page, found)
                r[name, "after paused"] = page.evaluate(HOLD_JS)
                r[name, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    table = {}
    for name, (found, usage) in HOLD_CASES.items():
        ready, loading, again = r[name, "ready"], r[name, "loading"], r[name, "again"]
        table[name] = [ready["mapBottom"], loading["mapBottom"], again["mapBottom"], ready["start"], loading["start"], again["start"]]
        assert loading["estimate"] == "loading" and loading["rooms"] == len(ready["facts"]) + (1 if usage else 0), (name, ready, loading)
        assert abs(loading["mapBottom"] - ready["mapBottom"]) <= 0.5 and abs(again["mapBottom"] - ready["mapBottom"]) <= 0.5, (name, table[name])
        assert abs(loading["start"] - ready["start"]) <= 0.5 and abs(again["start"] - ready["start"]) <= 0.5, (name, table[name])
        assert loading["first"] == ready["first"] and loading["sentences"] == ready["sentences"], (name, ready, loading)
        assert loading["facts"] == ["Estimating…"] + [""] * (len(ready["facts"]) - 1), (name, loading["facts"])  # no stale fact
        assert "" == ready["minHeight"] == loading["minHeight"] and again["rooms"] == 0, (name, loading, again)
        for state in ("after refused", "after paused"):
            assert r[name, state]["estimate"] == "loading" and r[name, state]["rooms"] == 0, (name, state, r[name, state])
            assert r[name, state]["facts"] == ["Estimating…"], (name, state, r[name, state])
        assert r[name, "paused"]["sentences"] == 0 and r[name, "errors"] == [], (name, r[name, "paused"])
    print("at %dx%d: the map's lower edge (ready, loading, ready); Start's top (ready, loading, ready): " % size + json.dumps(table))


OVER = {**LIMITED, "usage": {**LIMITED["usage"], "mpx": {"used": 2500, "limit": 2500}}}  # the day's area used up


def test_phone_limit_line_with_warnings(tmp_path):
    """A user with limits, two warnings, on a phone. Folded: the daily limit's "Within your daily limit" line is put
    away (as without warnings), the count's row shows; unfolded it stands in the box, under the facts. Over the limit
    the line shows folded too, in the warning colour, beside the count's row. (Before, a warning kept the "within"
    line in the folded bar, with the count in it.)"""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    found = estimate(2, 310)
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            for name, usage in (("within", LIMITED), ("over", OVER)):
                page = _form(browser, port, IPHONE, found, usage)
                page.wait_for_selector(".s-bar .s-bar-line", state="attached", timeout=WAIT)  # the usage has come
                r[name] = page.evaluate(BAR_JS)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[name, "open"], r[name, "box"] = page.evaluate(BAR_JS), page.evaluate(BOX_JS)
                r[name, "colour"] = page.evaluate("() => getComputedStyle(document.querySelector('.s-bar .s-bar-line')).color")
                page.context.close()
        finally:
            browser.close()
    within, opened, box = r["within"], r["within", "open"], r["within", "box"]
    assert within["line"] is None and within["count"]["text"] == "2 warnings", within
    assert opened["line"]["text"] == "Within your daily limit (12.4 of 62500 km² at 5 m)", opened["line"]
    assert opened["line"]["box"][1] >= opened["download"]["box"][3] - 0.5 and opened["line"]["box"][3] <= box["bottom"] + 0.5, (opened, box)
    over = r["over"]
    assert over["line"]["text"].startswith("Over your daily limit") and over["count"]["text"] == "2 warnings", over
    assert r["over", "colour"] == rgb(over["tokens"]["warn"]) and r["over", "open"]["line"]["text"] == over["line"]["text"], r

