"""The search form's bar writes its warnings out (the user's "1-10 ok" of 2026-12-02; search/SearchPanel.tsx
EstimateBar, search/search.css): on a desktop the sentences above the bar's line and facts, two shown and a link for
the rest; on a phone a count's row that unfolds the bar, every sentence at the top; the download and the working disk
as facts; a screen reader's copy said once. The new search (#new of C) in Playwright's Edge over the app's page with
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

# No event stream; /api/estimate answered with window.TEST_ESTIMATE (each request's body kept), /api/usage with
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
  const body = window.TEST_ESTIMATE;
  return new Promise((resolve) => setTimeout(() => resolve(answer(body)), 50));
};
"""
# /api/usage of a user with the site's limits (jobs.Jobs.usage), nothing used yet
LIMITED = {"limited": True, "hours": 24, "usage": {
    "mpx": {"used": 0, "limit": 2500}, "km2": {"used": 0, "limit": 5000}, "download_mb": {"used": 0, "limit": 20000},
    "nominatim": {"used": 0, "limit": 100}, "jobs_day": {"used": 0, "limit": 20}, "jobs_active": {"used": 0, "limit": 2},
    "runs_gb": {"used": 0, "limit": 5}}, "search": {"area_km2": 100, "radius_m": 5000, "max_length_m": 1000, "bbox_km": 50,
                                                 "box_mpx": 190}}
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


def _again(page, found: dict):
    """Another estimate for a changed request (the radius: no part of the summary): waits until it is ready."""
    asked = page.evaluate("() => ESTIMATES.length")
    page.evaluate("(found) => { window.TEST_ESTIMATE = found; window.FINDALINE_SEARCH.setRadius(window.FINDALINE_SEARCH.radius + 50); }", found)
    page.wait_for_function(f"() => ESTIMATES.length > {asked} && document.querySelector('.s-bar').dataset.estimate === 'ready'",
                           timeout=WAIT)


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
    """The opened list (four warnings) stays open when the same warnings come again with another estimate, and is
    folded again once the set of warnings changes (three: two shown, "Show 1 more warning"); back to the four, folded.
    Without the change: no link to open."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    four, three = estimate(4, 310), estimate(3, 310)
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, DESKTOP, four)
            page.click(".s-warn-more")
            page.wait_for_function("() => document.querySelectorAll('.s-bar .s-warning').length === 4", timeout=WAIT)
            _again(page, four)
            r["same"] = page.evaluate(BAR_JS)
            _again(page, three)
            r["other"] = page.evaluate(BAR_JS)
            _again(page, four)
            r["back"] = page.evaluate(BAR_JS)
            r["errors"] = page.errors
            page.context.close()
        finally:
            browser.close()
    assert r["same"]["sentences"] == sentences(four) and r["same"]["more"]["text"] == "Show fewer", r["same"]
    assert r["other"]["sentences"] == sentences(three)[:2] and r["other"]["more"]["text"] == "Show 1 more warning", r["other"]
    assert r["other"]["more"]["expanded"] == "false", r["other"]
    assert r["back"]["sentences"] == sentences(four)[:2] and r["back"]["more"]["text"] == "Show 2 more warnings", r["back"]
    assert r["back"]["more"]["expanded"] == "false", r["back"]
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
    The disk fact "6.2 GB" with "of disk while it runs": only for a user without limits whose estimate says the working
    disk passes the bound (`disk_over`): absent under the bound, absent for a user with limits, absent while the usage
    is not known. No minutes, no folder. Without the change: none of the two facts exists."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    cases = {"none": (estimate(0, 0), None), "one": (estimate(0, 1), None), "about": (estimate(0, 310), None),
             "least": (estimate(0, 310, at_least=True), None),
             "disk": (estimate(0, 310, work_gb=6.2), None), "under": (estimate(0, 310, work_gb=3.9), None),
             "limited": (estimate(0, 310, work_gb=6.2), LIMITED), "unknown": (estimate(0, 310, work_gb=6.2), "fail")}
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
    assert r["one"]["download"]["parts"] == ["about 1\u00a0MB", "to download"], r["one"]
    assert r["about"]["download"]["parts"] == ["about 310\u00a0MB", "to download"] and r["about"]["disk"] is None, r["about"]
    assert r["least"]["download"]["parts"] == ["at least 310\u00a0MB", "to download"], r["least"]
    assert r["disk"]["disk"]["parts"] == ["6.2\u00a0GB", "of disk while it runs"], r["disk"]
    assert r["under"]["disk"] is None and r["limited"]["disk"] is None and r["unknown"]["disk"] is None, r
    assert r["limited"]["download"]["parts"] == ["about 310\u00a0MB", "to download"], r["limited"]
    # beside the tiles: the source, the tiles, the download, the disk, in one row
    stats = [s["parts"] for s in r["disk"]["stats"]]
    assert stats[-3:] == [["4", "tiles"], ["about 310\u00a0MB", "to download"], ["6.2\u00a0GB", "of disk while it runs"]], stats
    tops = {round(s["box"][1]) for s in r["disk"]["stats"][-3:]}
    assert len(tops) == 1, r["disk"]["stats"]
    # "Start search" at the bar's right edge (its 24 px), also on a row of its own under the facts and the summary
    assert r["disk"]["start"][1] >= r["disk"]["stats"][-1]["box"][3] and r["none"]["start"][1] < r["none"]["stats"][-1]["box"][3], r
    assert all(abs(r[name]["bar"][2] - 24 - r[name]["start"][2]) <= 0.5 for name in cases), {n: r[n]["start"] for n in cases}
    for name in cases:
        assert "min" not in " ".join(sum((s["parts"] for s in r[name]["stats"]), [])), (name, r[name]["stats"])
        assert "working grids" not in r[name]["text"] and "folder" not in r[name]["text"], (name, r[name]["text"])


@pytest.mark.parametrize("device,context", PHONES, ids=[d for d, _ in PHONES])
def test_phone_count_row_and_unfolded_bar(tmp_path, device, context):
    """A phone, folded: with one, two and four warnings a row of its own above the summary row: at least 44 px high,
    the warn icon and "1 warning" / "N warnings" in --warn, the summary row's chevron, aria-expanded "false", the
    summary row's title; no sentence shows and the bar is that row higher than without a warning. A tap on it unfolds
    the bar: every sentence in order at the top, none cut, then the summary, then the source with the download fact and
    "Change settings"; the count's row is gone, the focus on the summary row (expanded), which folds the bar again. The
    page never scrolls sideways. Without the change: no row of the count, no sentence."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    r = {}
    with _server(tmp_path) as port, sync_playwright() as p:
        browser = _browser(p)
        try:
            page = _form(browser, port, context, estimate(0, 310))
            r[0] = page.evaluate(BAR_JS)
            page.context.close()
            for n in (1, 2, 4):
                page = _form(browser, port, context, estimate(n, 310))
                r[n] = page.evaluate(BAR_JS)
                _tap_on(page, ".s-count")
                page.wait_for_function("() => document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[n, "open"] = page.evaluate(BAR_JS)
                _tap_on(page, ".s-sum:not(.s-count)")
                page.wait_for_function("() => !document.querySelector('.s-bar.s-open')", timeout=WAIT)
                r[n, "folded"] = page.evaluate(BAR_JS)
                r[n, "errors"] = page.errors
                page.context.close()
        finally:
            browser.close()
    plain = r[0]
    assert plain["count"] is None and plain["sentences"] == [] and plain["download"] is None, plain
    for n in (1, 2, 4):
        folded, opened, again, said = r[n], r[n, "open"], r[n, "folded"], sentences(estimate(n))
        count = folded["count"]
        assert count["text"] == ("1 warning" if n == 1 else f"{n} warnings") and count["expanded"] == "false", (n, count)
        assert count["box"][3] - count["box"][1] >= 43.5 and count["color"] == rgb(folded["tokens"]["warn"]), (n, count)
        assert count["icons"] == [["true", "M12 4l9 16H3z"], ["true", "M9 5l7 7-7 7"]], (n, count)  # warn, the chevron
        assert count["title"] == "Show what this search will do", (n, count)
        assert count["box"][3] <= folded["sum"]["box"][1] + 0.5 and folded["sentences"] == [] and not folded["open"], (n, folded)
        height = lambda found: found["bar"][3] - found["bar"][1]  # noqa: E731
        assert abs(height(folded) - height(plain) - (count["box"][3] - count["box"][1])) <= 0.5, (n, height(folded), height(plain))
        assert folded["line"] is None and folded["download"] is None, (n, folded)
        # unfolded: every sentence, whole, at the top; then the summary, the source with the download fact, the button
        assert opened["sentences"] == said and opened["count"] is None and opened["more"] is None, (n, opened)
        assert opened["sum"]["expanded"] == "true" and "s-sum" in opened["focus"].split() and "s-count" not in opened["focus"], (n, opened)
        assert all(b[0] >= opened["bar"][0] and b[2] <= opened["bar"][2] + 0.5 for b in opened["boxes"]), (n, opened)
        assert opened["boxes"][0][1] >= opened["bar"][1] and opened["list"][3] <= opened["receipt"][1] + 0.5, (n, opened)
        assert opened["receipt"][3] <= opened["source"]["box"][1] + 0.5, (n, opened)
        assert opened["download"]["parts"] == ["about 310\u00a0MB", "to download"], (n, opened)
        # (four sentences are more than an iPhone's room: the facts are then further down the box that scrolls)
        assert opened["download"]["box"][1] >= opened["receipt"][3] - 0.5, (n, opened)
        assert opened["change"] and opened["change"][3] <= opened["sum"]["box"][1] + 0.5, (n, opened)
        assert opened["change"][1] >= min(opened["download"]["box"][3], opened["sum"]["box"][1] - 44) - 0.5, (n, opened)
        s, (_, w, h) = opened["start"], opened["page"]
        assert s[0] >= 0 and s[2] <= w and s[3] <= h, (n, opened)
        assert again["count"] == count and again["sentences"] == [] and again["sum"]["expanded"] == "false", (n, again)
        assert all(found["page"][0] <= found["page"][1] for found in (folded, opened, again)) and r[n, "errors"] == [], (n, r)


def test_start_stays_on_the_screen(tmp_path):
    """The phone's unfolded bar at its fullest (four warnings, the first with a 40-character survey name; the daily
    limit's line; the download fact; the longest summary the form makes) at 390 x 664, 412 x 839, 360 x 640 and on its
    side (667 x 375): "Start search" lies whole inside the viewport and a tap at its middle reaches it; the sentences
    and the summary scroll together inside their box (search.css: the room under the top bar and the map), which ends
    above Start; scrolled to its end, the summary's last line shows. A keyboard reaches the box (a group named by the
    count's words, with the focus ring) and scrolls it. After a refused start, whose error takes a row of the bar,
    Start is still whole on the upright phones. Without the change: no such box."""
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
                r[size] = page.evaluate(START_JS)
                r[size, "bar"] = page.evaluate(BAR_JS)
                # a keyboard: from the summary row (the tap's focus) one step back is the box, whose arrows scroll it
                page.keyboard.press("Shift+Tab")
                r[size, "box"] = page.evaluate("""() => { const a = document.activeElement;
                    return [a.className, a.getAttribute('role'), document.getElementById(a.getAttribute('aria-labelledby'))?.textContent,
                            getComputedStyle(a).boxShadow !== 'none']; }""")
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
    for size in ("390x664", "412x839", "360x640"):  # (on its side a phone has no room for that row: Start's foot is cut)
        s, (w, h) = r[size, "refused"]["start"], r[size, "refused"]["viewport"]
        assert s[1] >= 0 and s[3] <= h and r[size, "refused"]["reaches"], (size, r[size, "refused"])
    for size in ("390x664", "412x839", "360x640", "667x375"):
        at, bar = r[size], r[size, "bar"]
        s, (w, h) = at["start"], at["viewport"]
        assert s[0] >= 0 and s[1] >= 0 and s[2] <= w and s[3] <= h and at["reaches"], (size, at)
        top, bottom, height, room, overflow = at["box"]
        assert bottom <= s[1] + 0.5 and top >= 0 and overflow == "auto" and height > room, (size, at)
        assert bar["line"]["text"].startswith("Within your daily limit") and bar["download"]["parts"][0] == "at least 310\u00a0MB", (size, bar)
        assert bar["page"][0] <= bar["page"][1], (size, bar["page"])
        assert r[size, "box"] == ["s-unfolded", "group", "4 warnings", True], (size, r[size, "box"])
        receipt_bottom, box_bottom, scrolled = r[size, "end"]
        assert receipt_bottom <= box_bottom + 1 and scrolled > 0 and r[size, "errors"] == [], (size, r[size, "end"])
    print("the fullest bar: " + json.dumps({k: r[k] for k in ("390x664", "412x839", "360x640", "667x375")}))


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
        assert shown["sentences"] == sentences(found) and word in shown["sentences"][0], (name, shown)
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
    of the estimate (all three where the desktop shows two and the phone none), each a node of its own; the visible
    list is no live region. Another estimate with the same warnings changes nothing in the region (said once: the copy
    stays while the next estimate is asked for); another set changes it; none empties it. (Three, not four: the
    fourth, the access mark left out, changes the summary's own words while an estimate is asked for, as before.)
    Without the change: no copy (the count's line was not announced at all)."""
    from playwright.sync_api import sync_playwright
    _search_page(tmp_path, "", stubs=STUBS, folder_name="basictest")
    first, other, none = estimate(3, 310), estimate(2, 310), estimate(0, 310)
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
