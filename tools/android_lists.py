"""
The lookup lists of the new search with Android's real on-screen keyboard (map-start, the iPhone's fix checked on
Android, 2026-11-28): Chrome on an Android emulator, driven through its DevTools over adb (Playwright's
`connect_over_cdp`) and by real taps and keys (`adb shell input`), so the keyboard is Gboard's and Chrome moves the
page for it as on a phone. Run by hand:

    python tools/android_lists.py [--port 8799] [--out <folder>] [--at 0.85] [--fields place,osm,within]

Before it runs:
- the Android SDK's platform-tools (ANDROID_HOME, else %LOCALAPPDATA%/Android/Sdk);
- one emulator (or a phone with USB debugging) with Chrome past its first-run screens;
- the local app on --port (`findaline.py web --no-browser --port 8799 --data-dir <scratch>`).

Start the emulator under the test lock, since it takes four cores. Give it 4 GB: with the AVD's default 2 GB Chrome
closed by itself and adb went offline.

    test_lock.py run --owner android --memory 7 -- <sdk>/emulator/emulator.exe -avd <name> -no-window \
        -no-boot-anim -no-audio -gpu swiftshader_indirect -memory 4096 -cores 4

`adb emu kill` stops it.

The tool links the app's port into the phone (`adb reverse`: http://localhost:<port> there, a secure context) and
DevTools out of it (`adb forward` to Chrome's `chrome_devtools_remote`). For each field ("Go to a place", "Named OSM
area", "Limit to") it:
1. pins the place map's start (tools/start_view.py) and loads the new search;
2. scrolls the form so the field's row ends at --at of the page's height;
3. taps the field for real. The screen's pixels come from a calibrating tap on a cover laid over the page, which
   nothing under it receives;
4. types the name on the keyboard (adb's `input text` takes ASCII only) and presses Enter;
5. once the lookup has answered, reads the page's numbers (innerHeight, the visual viewport's height, pageTop and
   offsetTop, scrollY), the list against what is in sight (`LIST_IN_SIGHT`, which tests/test_name_pickers.py
   imports) and takes a screenshot.

The lookups go to Nominatim through the app's worker like any other lookup, cached in its data folder. It prints a
JSON report and one line for each field. It exits 1 when:
- the keyboard was not up;
- a list is not under its field in the form's flow;
- the form's scroll breaks NameBox's rule (`follows_rule`, also tests/test_name_pickers.py's).

Measured on 2026-11-28 (Pixel 7 AVD, Android 16, Chrome 133, Gboard):
- Chrome moves the visual viewport as iOS Safari does: innerHeight unchanged, pageTop and offsetTop the keyboard's
  312 px (360 px with the autofill strip);
- every row was in sight: "Krakow" 2 of 2, "Jura" 5 of 5 in both pickers.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Optional, Tuple

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))

import start_view  # noqa: E402

DEVTOOLS_PORT = 9222
FIELDS = {  # field: (its input, how its block is opened (radio labels), the name typed)
    "place": (".s-placebox input", (), "Krakow"),
    "osm": (".s-where .s-namebox:not(.s-within) input", ("Area", "Named OSM area"), "Jura"),
    "within": (".s-where .s-within input", ("Cliffs",), "Jura"),
}
LIST = ".s-placebox-list [role=option]"
INTRO = ("try { localStorage.setItem('findaline.intro.search', 'seen');"
         " localStorage.setItem('findaline.layer.coverage', '0'); } catch (e) {}")
READY = "() => !!window.FINDALINE_PLACE && !!document.querySelector('.s-panel .s-where')"
LOOKED_UP = "(t) => ![...document.querySelectorAll('.s-hint')].some((p) => p.textContent === t)"
# The open list against its field and against the form's part in sight (the form's box cut by the visual viewport),
# and its rows wholly in sight; tests/test_name_pickers.py asks the same of its stubbed keyboard
LIST_IN_SIGHT = """(sel) => {
  const view = window.visualViewport, form = document.querySelector('.c-form'), list = document.querySelector('.s-placebox-list');
  const row = document.querySelector(sel).closest('.s-name-row').getBoundingClientRect(), l = list.getBoundingClientRect();
  const f = form.getBoundingClientRect(), seen = document.documentElement.getBoundingClientRect().top + view.pageTop;
  const top = Math.max(f.top, seen), bottom = Math.min(f.bottom, seen + view.height);
  const rows = [...list.querySelectorAll('[role=option]')].map((li) => li.getBoundingClientRect());
  return {rows: rows.length, inSight: rows.filter((r) => r.top >= top - 0.5 && r.bottom <= bottom + 0.5).length,
          position: getComputedStyle(list).position, under: l.top - row.bottom, rowTop: row.top - top,
          room: bottom - (l.bottom + 8), scrolled: form.scrollTop}; }"""
VIEWPORT = """() => { const v = window.visualViewport, form = document.querySelector('.c-form');
  return {innerHeight, clientHeight: document.documentElement.clientHeight, scrollY, vvHeight: v.height,
          vvPageTop: v.pageTop, vvOffsetTop: v.offsetTop, rootTop: document.documentElement.getBoundingClientRect().top,
          dpr: devicePixelRatio, formScroll: form ? form.scrollTop : null,
          active: document.activeElement ? document.activeElement.tagName : null}; }"""
# The form scrolled so the field's row ends at `at` of the page's height; the input's middle, CSS px of the page
PLACE_ROW = """([sel, at]) => {
  const form = document.querySelector('.c-form'), row = document.querySelector(sel).closest('.s-name-row');
  form.scrollTop += row.getBoundingClientRect().bottom - innerHeight * at;
  const r = row.getBoundingClientRect(), input = document.querySelector(sel).getBoundingClientRect();
  return {rowBottom: r.bottom, x: input.left + input.width / 2, y: input.top + input.height / 2,
          scrolled: form.scrollTop}; }"""
# A cover over the whole page takes the calibrating tap, so nothing under it (the map, a control) receives it
COVER = """() => { window.__touch = null; const c = document.createElement('div');
  c.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:transparent';
  c.addEventListener('touchstart', (e) => { e.preventDefault(); const t = e.touches[0];
    window.__touch = {x: t.clientX, y: t.clientY}; setTimeout(() => c.remove(), 300); }, {once: true, passive: false});
  document.body.appendChild(c); }"""


def follows_rule(c: dict) -> bool:
    """NameBox's scroll: the list's foot 8 px above the foot of what is in sight, or the field's row at the top of it
    with the list cut; never the field's top out of sight (1 px: WebKit keeps a scroll offset in whole pixels; 1.5 px
    for the foot, which adds the list's own fraction)."""
    return c["rowTop"] >= -1 and (abs(c["room"]) <= 1.5 or (abs(c["rowTop"]) < 1 and c["room"] < 0))


def adb_path() -> str:
    sdk = os.environ.get("ANDROID_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")
    path = os.path.join(sdk, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
    if not os.path.isfile(path):
        raise SystemExit(f"no adb at {path}: install the SDK's platform-tools or set ANDROID_HOME")
    return path


def adb(*args: str, tries: int = 4) -> bytes:
    """An adb command's output, the command again after `wait-for-device` when the emulator was offline for a moment
    (a busy host)."""
    for _ in range(tries):
        result = subprocess.run([adb_path(), *args], capture_output=True)
        if result.returncode == 0:
            return result.stdout
        subprocess.run([adb_path(), "wait-for-device"], timeout=120)
        time.sleep(2)
    raise SystemExit(f"adb {' '.join(args)} failed {tries} times")


def screen_size(text: str) -> Tuple[int, int]:
    """`adb shell wm size`'s answer as (width, height) in pixels: the override when there is one."""
    sizes = dict(re.findall(r"(Physical|Override) size: (\d+x\d+)", text))
    width, height = (sizes.get("Override") or sizes["Physical"]).split("x")
    return int(width), int(height)


def device_point(x: float, y: float, top: float, dpr: float) -> Tuple[int, int]:
    """The screen's pixel under a point of the page (CSS px of the layout viewport), `top` the page's top on the
    screen in CSS px (the status bar and Chrome's toolbar)."""
    return round(x * dpr), round((y + top) * dpr)


def keyboard_shown() -> bool:
    return b"mInputShown=true" in adb("shell", "dumpsys", "input_method")


def _load(page, url: str) -> None:
    """The new search, its start pinned (tools/start_view.py) and the intro away, loaded afresh."""
    if not page.url.startswith(url.split("#")[0]):
        page.goto(url)
    page.evaluate("() => { " + start_view.SCRIPT + INTRO + " }")
    page.goto(url)
    page.reload()
    page.wait_for_function(READY, timeout=60000)


def check_field(page, field: str, at: float, out: Optional[str], url: str, looking_up: str) -> dict:
    sel, opens, name = FIELDS[field]
    _load(page, url)
    for label in opens:
        page.click(f".s-where [role=radio]:text-is('{label}')")
    page.wait_for_selector(sel, timeout=30000)
    width, height = screen_size(adb("shell", "wm", "size").decode())
    page.evaluate(COVER)
    adb("shell", "input", "tap", str(width // 2), str(height // 2))
    page.wait_for_function("() => !!window.__touch", timeout=10000)
    touch, dpr = page.evaluate("() => window.__touch"), page.evaluate("devicePixelRatio")
    top = height // 2 / dpr - touch["y"]
    time.sleep(0.5)
    placed = page.evaluate(PLACE_ROW, [sel, at])
    before = page.evaluate(VIEWPORT)
    adb("shell", "input", "tap", *map(str, device_point(placed["x"], placed["y"], top, dpr)))
    time.sleep(1.5)
    focused, keyboard = page.evaluate(VIEWPORT), keyboard_shown()
    adb("shell", "input", "text", name)
    time.sleep(0.5)
    adb("shell", "input", "keyevent", "66")  # Enter
    page.wait_for_selector(LIST, timeout=60000)
    page.wait_for_function(LOOKED_UP, arg=looking_up, timeout=60000)
    time.sleep(1.5)  # the form's scroll and Chrome's own moves settle
    report = {"name": name, "top": round(top, 1), "placed": placed, "before": before, "focused": focused,
              "keyboard": keyboard and keyboard_shown(), "listed": page.evaluate(VIEWPORT),
              "sight": page.evaluate(LIST_IN_SIGHT, sel)}
    if out:
        report["shot"] = os.path.join(out, f"{field}-{at}.png")
        png = adb("exec-out", "screencap", "-p")  # whole before it is written: a retry never appends to a part
        with open(report["shot"], "wb") as f:
            f.write(png)
    adb("shell", "input", "keyevent", "4")  # back: the keyboard down
    time.sleep(0.5)
    return report


def failures(report: dict) -> list:
    """What breaks the rule in a field's report: the keyboard not up, the list not under its field in the flow, the
    form's scroll."""
    s = report["sight"]
    found = [] if report["keyboard"] else ["the keyboard was not up"]
    if s["position"] != "static" or s["under"] < 0:
        found.append(f"the list is not under its field in the flow ({s['position']}, {s['under']:.1f} px)")
    if not follows_rule(s):
        found.append(f"the form's scroll breaks the rule (row top {s['rowTop']:.1f}, room {s['room']:.1f})")
    return found


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip(),
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--port", type=int, default=8799, help="the local app's port on this PC (default 8799)")
    a.add_argument("--out", help="a folder for the screenshots (none without it)")
    a.add_argument("--at", type=float, default=0.85,
                   help="where the field's row ends before the tap, a share of the page's height (default 0.85)")
    a.add_argument("--fields", default=",".join(FIELDS), help=f"which fields, of {', '.join(FIELDS)}")
    args = a.parse_args(argv)
    fields = [f for f in args.fields.split(",") if f]
    if not fields or any(f not in FIELDS for f in fields):
        a.error(f"--fields takes {', '.join(FIELDS)}")
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        looking_up = json.load(f)["ui.search.looking_up"]
    adb_path()      # no SDK: its message, before Playwright (the `ui` group, which a plain `uv sync` and CI leave out)
    from playwright.sync_api import sync_playwright

    adb("reverse", f"tcp:{args.port}", f"tcp:{args.port}")
    adb("forward", f"tcp:{DEVTOOLS_PORT}", "localabstract:chrome_devtools_remote")
    url = f"http://localhost:{args.port}/#new"
    reports = {}
    with sync_playwright() as p:
        # never browser.close(): it would close the phone's Chrome
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{DEVTOOLS_PORT}")
        pages = [pg for c in browser.contexts for pg in c.pages]
        if not pages:
            raise SystemExit("no tab in the phone's Chrome: open one (adb shell am start -a "
                             f"android.intent.action.VIEW -d http://localhost:{args.port}/ com.android.chrome)")
        page = pages[0]
        for field in fields:
            reports[field] = check_field(page, field, args.at, args.out, url, looking_up)
    print(json.dumps(reports, indent=1))
    bad = 0
    for field, r in reports.items():
        s, problems = r["sight"], failures(r)
        bad += bool(problems)
        seen = r["listed"]  # with the list open: Chrome's own move after the tap may come later than a second
        print(f"{field}: rows in sight {s['inSight']} of {s['rows']}; the page panned {seen['vvPageTop']:.0f}"
              f" px, the visual viewport {seen['vvHeight']:.0f} of {seen['innerHeight']} px"
              + ("; " + "; ".join(problems) if problems else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    from progress import utf8_output
    utf8_output()
    sys.exit(main())
