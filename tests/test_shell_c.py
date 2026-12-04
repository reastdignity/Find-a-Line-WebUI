"""C, the app's interface (?ui=c, the default; viewer/src/app/c), in headless Edge, offline: home with the
searches as cards and their mini maps, the focused new search, the three-column result, favourites, the hash's
pages with Back and Forward, phones, and the public site signed in; no CSP violations anywhere. More of it in
test_shell_c_flows.py."""

import json
import os
import shutil
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runs as rn  # noqa: E402
import web  # noqa: E402

pytest.importorskip("httpx2")
from fastapi.testclient import TestClient  # noqa: E402

from test_public import ACCOUNTS, FakeProviders, RUN_A, clip_run, copy_run, session_of  # noqa: E402,F401
from test_web import CSP_STUB, EDGE, LOCAL, TOKEN, _result_of, _server, _violations  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "tools"))
import today_page  # noqa: E402  (the pin of today's page)
from browser_hosts import edge_offline  # noqa: E402

BIG = "2026-10-27_100000_Big_00000000000000b1"     # the clip's run: about 27,000 lines, its mini map skips them
SMALL = "2026-10-28_120000_Small_00000000000000c1"  # its first lines only: the mini map draws them
SMALL_LINES = 300

# Before the app: an event stream the test feeds (pushEvent), a fixed estimate, a clipboard that records
C_STUBS = CSP_STUB + """
window.EVENT_SOURCES = [];
window.EventSource = class { constructor(url) { this.url = url; EVENT_SOURCES.push(this); } close() {} };
window.pushEvent = (event) => EVENT_SOURCES.forEach((s) => s.onmessage && s.onmessage({data: JSON.stringify(event)}));
window.ESTIMATES = [];
window.COPIED = [];
Object.defineProperty(navigator, "clipboard", {value: {writeText: (text) => { COPIED.push(text); return Promise.resolve(); }}});
const realFetch = window.fetch;
window.PLACES = [];
window.fetch = (url, init) => {
  if (String(url).startsWith("/api/place")) {  // the place box: two places, the second a point
    PLACES.push(JSON.parse(init.body).q);
    return Promise.resolve(new Response(JSON.stringify({places: [
      {name: "Kraków, Polska", lat: 50.06, lon: 19.94, bbox: [49.97, 19.79, 50.13, 20.22], type: "city"},
      {name: "Giewont, Polska", lat: 49.2508, lon: 19.9339, bbox: null, type: "peak"}]}),
      {headers: {"content-type": "application/json"}}));
  }
  if (!String(url).startsWith("/api/estimate")) return realFetch(url, init);
  ESTIMATES.push(JSON.parse(init.body));
  return new Promise((resolve) => setTimeout(() => resolve(new Response(JSON.stringify({source: "test", resolution: 1,
    km2: null, tiles: 1, download_mb: 3, work_gb: 0, reasons: [], messages: [], area: null}),
    {headers: {"content-type": "application/json"}})), 50));
};
"""

# Helpers of the scripts (before each): steps run one after another, the result goes into <pre id="result">
HELPERS = """
const result = {};
let finished = false;
const done = () => { if (finished) return; finished = true; const out = document.createElement("pre"); out.id = "result"; out.textContent = JSON.stringify(result);
                     document.body.appendChild(out); };
const $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
const text = (s) => ($(s) || {}).textContent || "";
const button = (label) => $$("button, a").find((b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label);
const later = (then, ms = 300) => setTimeout(then, ms);
let step = "";
window.addEventListener("error", (e) => { result.error = step + ": " + e.message + " " + (e.error && e.error.stack || "").slice(0, 600); done(); });
const wait = (ok, then, tries = 150) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 200)
                                                  : (result.timeout = step + " @ " + location.hash + " | " + $$("[data-thumb]").map((t) => t.dataset.thumb).join()
                                                     + " | " + text(".c-error"), done());
const card = (attr, id) => $(`.c-card[data-${attr}="${id}"]`);
const run = (steps) => {
  const names = Object.keys(steps);
  const go = (k) => { if (k >= names.length) return done(); step = names[k]; steps[step](() => go(k + 1)); };
  go(0);
};
const overflow = () => document.documentElement.scrollWidth > innerWidth
  || $$(".c-main, .c-main *").some((e) => e.getBoundingClientRect().right > innerWidth + 1 && getComputedStyle(e).position !== "fixed"
                                       && !e.closest(".leaflet-container, .u-sheet .r-table, .r-pop"));
"""


def _store_files(folder):
    """The tables of a run's store (lines.arrow, profiles.arrow) and the metadata `findaline` of lines.arrow."""
    import pyarrow as pa
    import linestore
    tables = []
    for name in linestore.FILES:
        with pa.OSFile(os.path.join(str(folder), name), "rb") as f:
            tables.append(pa.ipc.open_file(f).read_all())
    return tables, json.loads(tables[0].schema.metadata[linestore.META_KEY])


def _write_store(folder, lines, profiles, meta) -> dict:
    """A store's two tables written into `folder` (lines.arrow with the metadata `meta`) as linestore writes them;
    run.json's block "store" of it."""
    import hashlib
    import linestore
    lines = lines.replace_schema_metadata({linestore.META_KEY: json.dumps(meta, ensure_ascii=False).encode("utf-8")})
    paths = [os.path.join(str(folder), name) for name in linestore.FILES]
    for path, table in zip(paths, (lines, profiles)):
        linestore._write_file(path, table)
    with open(paths[0], "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()[:16]
    return {"format": linestore.FORMAT, "lines": lines.num_rows, "bytes": sum(os.path.getsize(p) for p in paths),
            "sha256": sha}


def drop_store(data_dir, run_id: str):
    """The run as one saved before the store (2026-11-15), as old runs are until `findaline.py runs remove-old`
    removes them: no lines.arrow, profiles.arrow or run.json's block "store" (tests/old_runs.py); runs.js written
    again. The page reads no other file of a run since store wave 4's item 5: such a run shows that it could not be
    loaded."""
    import old_runs
    runs = os.path.join(str(data_dir), "runs")
    old_runs.drop_store(os.path.join(runs, run_id))
    rn.write_index(runs)


def small_copy(data_dir, run_id: str, lines: int = SMALL_LINES, small: str = SMALL, name: str = "Small run") -> str:
    """A copy of a run with its first `lines` lines only (SMALL): its store when the run has one (the rows and their
    profiles cut, the head's run renamed); runs.js written again."""
    runs = os.path.join(str(data_dir), "runs")
    src, dst = os.path.join(runs, run_id), os.path.join(runs, small)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.arrow"))
    renamed = {"id": small, "name": name, "created": "2026-10-28T12:00:00"}
    with open(os.path.join(dst, "run.json"), encoding="utf-8") as f:
        meta = json.load(f)
    meta.update(id=small, name=name, created="2026-10-28T12:00:00")
    meta["summary"] = {**meta.get("summary", {}), "lines": lines, "spots": 12}
    if meta.get("store"):
        import pyarrow.compute as pc
        (rows, profiles), store_meta = _store_files(src)
        store_meta["head"]["run"].update(renamed)
        store_meta["negative_zero"] = {k: [r for r in v if r < lines] for k, v in store_meta["negative_zero"].items()}
        meta["store"] = _write_store(dst, rows.slice(0, lines),
                                     profiles.filter(pc.less(profiles.column("row"), lines)), store_meta)
    with open(os.path.join(dst, "run.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f)
    rn.write_index(runs)
    return small


def stub_page(data_dir, folder: str, script: str = "", stubs: str = C_STUBS, today: bool = False) -> str:
    """The app's page in runs/<folder>/index.html with the stubs before and the script after the app; `today`: today's
    result page pinned first in the stubs (tools/today_page.py: a test of today's page, whatever VIEW_DEFAULT is)."""
    path = os.path.join(str(data_dir), "runs", folder)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "stubs.js"), "w", encoding="utf-8") as f:
        f.write((today_page.SCRIPT if today else "") + stubs)
    with open(os.path.join(path, "test.js"), "w", encoding="utf-8") as f:
        f.write(HELPERS + script if script else "")
    app = web.create_app(str(data_dir), token=TOKEN, start_scheduler=False)
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/").text
    with open(os.path.join(path, "index.html"), "w", encoding="utf-8") as f:
        f.write(page.replace('<script src="/app/app.js"></script>',
                             '<script src="stubs.js"></script><script src="/app/app.js"></script>'
                             '<script src="test.js"></script>'))
    return f"runs/{folder}/index.html"


def _edge(port: int, page: str, profile, size: str = "1280,800") -> dict:
    import subprocess
    dom = subprocess.run(
        [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={profile}", "--no-first-run", *edge_offline(), f"--window-size={size}",
         "--virtual-time-budget=90000", "--dump-dom", f"http://127.0.0.1:{port}/{page}"],
        capture_output=True, text=True, encoding="utf-8", timeout=240).stdout
    result = _result_of(dom)
    result["csp"] = _violations(dom)
    return result


@pytest.fixture(scope="module")
def big_clip(tmp_path_factory):
    """The folder of a run of the Żabi Koń clip with its surface model (the sag model with the fall zone of 3 m,
    the default until 2026-11-14: about 27,000 lines), computed once, offline."""
    import clip_runs  # the search once per session, this module's own copy
    data = os.path.join(REPO, "tests", "data")
    folder = clip_runs.data_copy(tmp_path_factory, "c-clip", [
        "--elevation-file", os.path.join(data, "zabi_kon_nmt.tif"),
        "--surface-file", os.path.join(data, "zabi_kon_nmpt.tif"), "--northing", "254608", "--easting", "553966",
        "--radius", "150", "--model", "sag", "--fall-zone", "3", "--water", "off", "--fill-gaps", "off",
        "--no-plot", "--yes", "--ortho", "never"])
    runs = folder / "runs"
    return next(runs / d for d in os.listdir(runs) if (runs / d / "run.json").is_file())


def copy_clip(clip, data_dir, run_id: str, name: str):
    """copy_run (the store's head under the new id), the viewer installed for its map.html (as save_run's map does)
    and runs.js written."""
    import mapping
    folder = copy_run(clip, data_dir, run_id, name)
    mapping.install_viewer(str(data_dir / "runs"))
    rn.write_index(str(data_dir / "runs"))
    return folder


@pytest.fixture
def data(tmp_path, big_clip):
    """A data folder with the clip's run (BIG, more lines than a mini map draws) and its small copy (SMALL), both
    saved since store wave 4 (their store, no text files): Home's mini map draws SMALL from its lines.arrow."""
    folder = tmp_path / "data"
    copy_clip(big_clip, folder, BIG, "Big run")
    small_copy(folder, BIG)
    return folder


DESKTOP_SCRIPT = """
const BIG = "%(big)s", SMALL = "%(small)s", POINT = {lat: 50.1559508, lng: 19.7562722};
let job = "";
run({
  home(next) { wait(() => card("run", SMALL) && card("run", BIG) && $(".c-trip, .c-trip-empty"), () => {
    result.cards = $$(".c-card").map((c) => c.dataset.run || c.dataset.job);
    result.noWorker = !!$(".c-no-worker");
    result.example = ($(".c-example") || {dataset: {}}).dataset.run;
    next();
  }); },
  thumbs(next) { wait(() => card("run", SMALL).querySelector("[data-thumb=lines]")
                       && card("run", BIG).querySelector("[data-thumb=outline]"), () => {
    const small = card("run", SMALL).querySelector(".c-thumb"), big = card("run", BIG).querySelector(".c-thumb");
    result.smallThumb = [small.dataset.thumb, Number(small.dataset.lines), small.querySelectorAll("path.c-thumb-line").length];
    result.bigThumb = [big.dataset.thumb, Number(big.dataset.lines), text(`.c-card[data-run="${BIG}"] .c-thumb-label`)];
    // the files of each run the page asked for (resource timing, 404s too): BIG's lines never, SMALL's store's lines
    const asked = (id) => performance.getEntriesByType("resource").map((e) => new URL(e.name).pathname)
      .filter((p) => p.startsWith("/runs/" + encodeURIComponent(id) + "/")).map((p) => p.split("/").pop());
    result.bigLinesLoaded = asked(BIG).filter((f) => /\\.arrow$|^(data|lines)\\.js$/.test(f));
    result.smallLinesLoaded = asked(SMALL).filter((f) => /\\.arrow$|^(data|lines)\\.js$/.test(f));
    next();
  }); },
  newSearch(next) {
    $(".c-new").click();
    wait(() => window.FINDALINE_PLACE && $(".s-panel") && $(".c-bar .s-start"), () => {
      result.newPage = [location.hash, text(".s-card.u-on b"), $(".c-bar .s-start").disabled];
      window.FINDALINE_PLACE.map.fire("click", {latlng: POINT});
      wait(() => $(".c-bar .s-bar").dataset.estimate === "ready", () => {
        result.ready = [$(".c-bar .s-bar").dataset.estimate, $(".c-bar .s-start").disabled, ESTIMATES.length];
        $(".c-bar .s-start").click();
        wait(() => location.hash === "#home" && $(".c-card-new"), () => {
          job = $(".c-card-new").dataset.job;
          result.started = [job, $(".c-card-new").dataset.status, history.length];
          next();
        });
      });
    });
  },
  progress(next) {
    pushEvent({seq: 1000001, job, kind: "status", data: {status: "computing"}});
    pushEvent({seq: 1000002, job, kind: "progress", data: {bar: "Compute", stage: "", count: 5, total: 10, unit: "",
      extra: {}, done: false, step: "Step 3/5: evaluating anchor pairs"}});
    wait(() => card("job", job).dataset.status === "running", () => {
      result.running = [text(`.c-card[data-job="${job}"] .u-st`), !!card("job", job).querySelector(".u-prog")];
      pushEvent({seq: 1000003, job, kind: "status", data: {status: "done", run_id: SMALL}});
      wait(() => card("job", job).dataset.status === "done" && card("job", job).dataset.run === SMALL, () => {
        result.done = [text(`.c-card[data-job="${job}"] .c-card-meta`), $$(`.c-card[data-run="${SMALL}"]`).length];
        next();
      });
    });
  },
  open(next) {
    card("job", job).querySelector("a.c-card-open").click();
    wait(() => $(".c-col-list .r-rows .r-row") && $(".c-col-map .leaflet-container") && window.FINDALINE_RESULT, () => {
      result.columns = [!!$(".c-col-list .r-summary"), !!$(".c-col-list .r-filters"), text(".c-col-details .c-pick"),
                        location.hash, text(".r-col.r-on"), !!button("Edit & run again"), text(".c-run-name")];
      const model = window.FINDALINE_RESULT.model;
      result.sorted = model.rows.slice(0, 5).every((r, k, all) => k === 0 || all[k - 1].line.hmean >= r.line.hmean);
      next();
    });
  },
  select(next) {
    $$(".c-col-list .r-rows > .r-spot > .r-row")[0].click();
    wait(() => $(".c-col-details .r-dtitle") && $(".r-card .fal-profile-title"), () => {
      const model = window.FINDALINE_RESULT.model;
      result.selected = [text(".c-col-details .r-eyebrow"), text(".r-card .fal-profile-title"),
                         decodeURIComponent(location.hash) === `#run=${SMALL}&line=${model.lineLink(model.selected.line)}`];
      button("Next spot").click();
      later(() => {
        result.stepped = [text(".c-col-details .r-eyebrow"), model.position];
        result.secondLine = model.lineLink(model.selected.line);
        next();
      });
    });
  },
  filter(next) {
    const model = window.FINDALINE_RESULT.model, before = model.shown.spots;
    button("Clearance").click();
    wait(() => $(".r-editor input[type=number]"), () => {
      const input = $(".r-editor input[type=number]");
      input.value = "1000";
      input.dispatchEvent(new Event("change", {bubbles: true}));
      later(() => {
        result.filtered = [before, model.shown.spots, $$(".u-chip.u-on").map((c) => c.textContent.trim())];
        button("Remove the clearance filter").click();
        later(() => {
          result.cleared = model.shown.spots;
          if (!model.selected) { $$(".c-col-list .r-rows > .r-spot > .r-row")[1].click(); }
          next();
        });
      });
    });
  },
  favourite(next) {
    const model = window.FINDALINE_RESULT.model;
    wait(() => $(".c-col-details .r-fav"), () => {
    $(".c-col-details .r-fav").click();  // its folders: the top level
    later(() => $(".r-pop .r-folder").click());
    const saved = () => fetch("/api/favourites").then((r) => r.json());
    const until = (tries) => saved().then((body) => body.favourites.length || !tries ? body : new Promise((r) =>
      later(() => r(until(tries - 1)))));
    until(30).then((body) => {
      result.favourite = [body.favourites.length, body.favourites[0] && body.favourites[0].line === model.lineLink(model.selected.line)];
      result.favLine = model.lineLink(model.selected.line);
      next();
    });
    });
  },
  copy(next) {
    $(".c-col-details .r-copy").click();
    later(() => { result.copied = COPIED[0] || ""; next(); });
  },
  goHome(next) {
    button("Home").click();
    wait(() => location.hash === "#home" && $(".c-fav"), () => {
      result.aside = [$$(".c-fav").length, $(".c-fav-open").getAttribute("href")];
      next();
    });
  },
  back(next) {
    history.back();
    wait(() => location.hash.startsWith("#run=") && $(".c-col-details .r-dtitle"), () => {
      const model = window.FINDALINE_RESULT.model;
      result.back = [decodeURIComponent(location.hash), model.lineLink(model.selected.line)];
      history.forward();
      wait(() => location.hash === "#home" && $(".c-cards"), () => {
        result.forward = location.hash;
        next();
      });
    });
  },
  link(next) {
    // the copied link has no ?ui=, so it would load the page again (and this script with it): its hash only
    result.copiedPage = COPIED[0].split("#")[0] === location.origin + location.pathname;
    location.hash = COPIED[0].slice(COPIED[0].indexOf("#"));
    wait(() => $(".c-col-details .r-dtitle") && window.FINDALINE_RESULT, () => {
      const model = window.FINDALINE_RESULT.model;
      result.linked = model.lineLink(model.selected.line);
      next();
    });
  },
  edit(next) {
    window.FINDALINE_SEARCH = null;  // the first new search's
    button("Edit & run again").click();
    wait(() => location.hash.startsWith("#new&edit=") && $(".c-subtitle") && window.FINDALINE_SEARCH && window.FINDALINE_SEARCH.point, () => {
      result.edit = [location.hash, window.FINDALINE_SEARCH.point, $(".c-subtitle").textContent];
      next();
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_desktop(data, tmp_path):
    """Home: the runs as cards, the small run's mini map with its lines, the big one's box only (its lines.js not
    loaded); New search starts with "The best lines here", Start is enabled after the estimate and returns home
    with the new card highlighted, which runs (progress) and turns done with its run; the card opens the
    result in three columns sorted by mean height, a row selects its line (details, the profile in its card over the
    map, the hash),
    ‹ › and a filter chip; a favourite shows in home's aside; Back and Forward; the copied link (without ?ui=)
    opens the line; Edit & run again opens the form with the job's request; no CSP violations."""
    import urllib.parse
    page = stub_page(data, "ctest", DESKTOP_SCRIPT % {"big": BIG, "small": SMALL}, today=True)
    with _server(data) as port:
        r = _edge(port, page + "?ui=c", tmp_path / "edge")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert set(r["cards"]) == {SMALL, BIG} and r["noWorker"] and r["example"] in (SMALL, BIG), r
    assert r["smallThumb"] == ["lines", SMALL_LINES, r["smallThumb"][2]] and r["smallThumb"][2] >= 1, r
    assert r["bigThumb"][:2] == ["outline", 0] and int(r["bigThumb"][2].split()[0].replace(",", "")) > 3000, r
    assert r["bigLinesLoaded"] == [] and r["smallLinesLoaded"] == ["lines.arrow"], r
    assert r["newPage"] == ["#new", "The best lines here", True], r
    assert r["ready"][0] == "ready" and r["ready"][1] is False and r["ready"][2] >= 1, r
    assert r["started"][0] and r["started"][1] == "waiting", r
    assert r["running"][0].startswith("Running ") and r["running"][0].endswith("%") and r["running"][1], r
    assert r["done"][1] == 1 and "spots" in r["done"][0], r
    columns = r["columns"]
    assert columns[0] and columns[1] and columns[2].startswith("Select a line"), r
    assert columns[3] == f"#run={SMALL}" and columns[4].startswith("Mean height") and columns[5], r
    assert columns[6] == "Small run" and r["sorted"], r
    assert r["selected"][0].startswith("Spot 1 of ") and r["selected"][1].startswith("Profile") and r["selected"][2], r
    assert r["stepped"][0].startswith("Spot 2 of ") and r["stepped"][1] == 1, r
    before, after, chips = r["filtered"]
    assert after < before and any(c.startswith("Clearance ≥") for c in chips) and r["cleared"] == before, r
    assert r["favourite"] == [1, True], r
    assert r["copied"].endswith(f"#run={SMALL}&line=" + urllib.parse.quote(r["favLine"], safe="")), r
    assert "ui=" not in r["copied"] and r["copiedPage"], r  # the reader's interface opens it
    assert r["aside"][0] == 1 and r["aside"][1].startswith(f"#run={SMALL}&line="), r
    assert r["back"][0] == f"#run={SMALL}&line={r['favLine']}" and r["back"][1] == r["favLine"], r
    assert r["forward"] == "#home" and r["linked"] == r["favLine"], r
    assert r["edit"][0].startswith("#new&edit=") and r["edit"][2] == "Edit & run again", r
    assert [round(v, 5) for v in r["edit"][1]] == [50.15595, 19.75627], r
    assert r["csp"] == []


PHONE_SCRIPT = """
const SMALL = "%(small)s";
run({
  home(next) { wait(() => card("run", SMALL) && $(".u-bnav") && $(".c-card [data-thumb=lines]"), () => {
    const cards = $$(".c-card").map((c) => c.getBoundingClientRect());
    result.home = {width: innerWidth, nav: $$(".u-bnav-item").map((b) => b.textContent.trim()),
                   newWidth: Math.round($(".c-new").getBoundingClientRect().width),
                   main: Math.round($(".c-home-main").getBoundingClientRect().width),
                   stacked: cards.every((c, k) => k === 0 || c.top >= cards[k - 1].bottom - 1),
                   thumb: Math.round($(".c-card-thumb").getBoundingClientRect().width), overflow: overflow()};
    next();
  }); },
  favourites(next) {
    $$(".u-bnav-item")[1].click();
    wait(() => location.hash === "#favourites" && $(".c-favs-page"), () => {
      result.favourites = [$(".u-bnav-item.u-on").textContent.trim(), overflow()];
      $$(".u-bnav-item")[2].click();
      wait(() => location.hash === "#account" && $(".c-account"), () => {
        result.account = [text(".c-account-links"), overflow()];
        next();
      });
    });
  },
  newSearch(next) {
    location.hash = "#home";
    wait(() => $(".c-new"), () => {
      $(".c-new").click();
      wait(() => $(".c-bar .s-start") && $(".s-panel"), () => {
        const bar = $(".c-bar").getBoundingClientRect(), form = $(".c-form");
        result.newSearch = {bar: Math.round(bar.bottom) === innerHeight, scrolls: form.scrollHeight > form.clientHeight,
                            nav: !!$(".u-bnav"), overflow: overflow()};
        next();
      });
    });
  },
  result(next) {
    location.hash = "#run=" + SMALL;
    wait(() => $(".u-sheet .r-rows .r-row") && window.FINDALINE_RESULT, () => {
      result.sheet = [!!$(".u-sheet"), !!$(".c-col-list"), !!$(".u-bnav"), overflow(), !!$(".c-phone-top .c-pill")];
      $$(".u-sheet .r-rows > .r-spot > .r-row")[0].click();
      wait(() => $(".u-sheet-head .r-eyebrow"), () => {
        result.peek = text(".u-sheet-head .r-eyebrow");
        button("Next spot").click();
        later(() => {
          result.stepped = text(".u-sheet-head .r-eyebrow");
          result.after = overflow();
          next();
        });
      });
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_phone(data, tmp_path):
    """Below 768 px: home's cards stack with small mini maps, "New search" is full width, the bottom navigation
    leads to Favourites and the account (no links to other interfaces); the new search's bar stays at the bottom
    under the scrolling form; the result is a map with a sheet ("Spot k of N", ‹ ›) under a top bar, without the
    bottom navigation; a line's link opened directly shows its spot in the sheet's peek; a selected line leaves the
    sheet at half the map, at full it stays below the top bar, whose Home returns; nothing wider than the window;
    no CSP violations."""
    import urllib.parse
    page = stub_page(data, "cphone", PHONE_SCRIPT % {"small": SMALL}, today=True)
    with _server(data) as port:
        r = _edge(port, page + "?ui=c", tmp_path / "edge-phone", size="500,900")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    home = r["home"]
    assert home["width"] < 768 and home["nav"] == ["Home", "Favourites", "Account"], r
    assert home["newWidth"] == home["main"] and home["stacked"] and home["thumb"] < 140 and not home["overflow"], r
    assert r["favourites"] == ["Favourites", False], r
    assert "Try interface" not in r["account"][0] and "Old interface" not in r["account"][0] and not r["account"][1], r
    assert r["newSearch"] == {"bar": True, "scrolls": True, "nav": False, "overflow": False}, r
    assert r["sheet"] == [True, False, False, False, True], r
    assert r["peek"].startswith("Spot 1 of ") and r["stepped"].startswith("Spot 2 of ") and not r["after"], r
    assert r["csp"] == []
    # A line's link opened directly: its spot in the sheet's peek with ‹ ›; the sheet's heights; Home
    line = first_line(data, SMALL)
    page = stub_page(data, "cphonelink", PHONE_LINK_SCRIPT % {"line": line}, today=True)
    link = f"#run={urllib.parse.quote(SMALL, safe='')}&line={urllib.parse.quote(line, safe='')}"
    with _server(data) as port:
        r = _edge(port, page + "?ui=c" + link, tmp_path / "edge-phone-link", size="500,900")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert r["linked"] and r["peek"].startswith("Spot ") and r["stepped"] != r["peek"] and not r["overflow"], r
    half, full = r["half"], r["full"]
    assert "u-half" in half["snap"] and half["height"] <= half["inner"] / 2 + 1, r  # a selected line keeps it half
    assert "u-full" in full["snap"] and full["inner"] - full["height"] >= full["bar"], r  # under the top bar
    assert r["home"] == "#home", r
    assert r["csp"] == []


def first_line(data_dir, run_id: str) -> str:
    """The link of the run's first line (keys.ts lineCoords: its anchors joined) from its store (the int32 of 1e-7
    degree: the doubles of data.js's 7-decimal text before store wave 4)."""
    import linestore
    folder = os.path.join(str(data_dir), "runs", run_id)
    lines, _ = linestore.read(folder, profiles=False)
    return ",".join(str(v) for v in [*lines.columns["anchor1"][0].tolist(), *lines.columns["anchor2"][0].tolist()])


PHONE_LINK_SCRIPT = """
const LINE = "%(line)s";
const model = () => window.FINDALINE_RESULT && window.FINDALINE_RESULT.model;
// the other lines of the selected line's spot, as the 3D view's link hands them over (&also=, at most 20)
const alsoOf = (m) => { const keys = m.alsoOf(m.selected.line, 20).map((l) => m.lineLink(l));
                        return keys.length ? "&also=" + encodeURIComponent(keys.join(";")) : ""; };
run({
  linked(next) { wait(() => model() && model().selected && $(".u-sheet-head .r-eyebrow"), () => {
    result.linked = model().lineLink(model().selected.line) === LINE;
    result.peek = text(".u-sheet-head .r-eyebrow");
    result.overflow = overflow();
    next();
  }); },
  heights(next) {
    // From the sheet's style (headless Edge does not run the transition): half the map, full under the top bar
    const sheet = () => ({snap: $(".u-sheet").className, height: parseFloat($(".u-sheet").style.height), inner: innerHeight,
                          bar: $(".c-phone-top").getBoundingClientRect().bottom});
    result.half = sheet();
    $(".u-sheet-handle").click();
    later(() => { result.full = sheet(); $(".u-sheet-handle").click(); later(next); });
  },
  step(next) {
    const m = model();  // the linked line's spot may be the last one: then back
    button(m.position < m.rows.length - 1 ? "Next spot" : "Previous spot").click();
    later(() => {
      result.stepped = text(".u-sheet-head .r-eyebrow");
      button("Home").click();
      wait(() => location.hash === "#home" && $(".u-bnav"), () => { result.home = location.hash; next(); });
    });
  },
});
"""


# The 3D view's moved anchors (or a favourite saved there) as a link into the run: a line outside its lines is
# measured by the server (stubbed here: a profile of 80 m) and shown as a measured profile, the link kept in the hash
OUTSIDE = "49.5,19.1,49.5004,19.1005"
OUTSIDE_STUBS = C_STUBS + """
window.PROFILE_ASKS = [];
const beforeProfile = window.fetch;
window.fetch = (url, init) => {
  if (!String(url).startsWith("/api/profile")) return beforeProfile(url, init);
  PROFILE_ASKS.push(decodeURIComponent(String(url).split("line=")[1]));
  return Promise.resolve(new Response(JSON.stringify({d: [0, 20, 40, 60, 80], z: [300, 296, 292, 296, 301], min: [40, 7.5],
    water_m: 0, filled_m: 0}), {headers: {"content-type": "application/json"}}));
};
"""
OUTSIDE_SCRIPT = """
run({
  measured(next) {
    wait(() => $(".r-dock .fal-profile-chart svg"), () => {
      const model = window.FINDALINE_RESULT.model;
      result.bar = text(".r-dock-bar > b");
      result.title = text(".fal-profile-title");
      result.asked = PROFILE_ASKS;
      result.link = model.measuredLink;
      result.note = model.note;
      result.selected = !!model.selected;
      result.hash = decodeURIComponent(location.hash);
      next();
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_link_outside_the_run(data, tmp_path):
    """A link to a line that is not among the run's (#run=…&line=…, as the 3D view's moved anchors give it) is
    measured as two clicked points are: the profile asked for, the dock showing it as measured, no note, and the
    link kept in the address."""
    import urllib.parse
    page = stub_page(data, "coutside", OUTSIDE_SCRIPT, OUTSIDE_STUBS, today=True)
    link = f"#run={urllib.parse.quote(SMALL, safe='')}&line={urllib.parse.quote(OUTSIDE, safe='')}"
    with _server(data) as port:
        r = _edge(port, page + "?ui=c" + link, tmp_path / "edge-outside")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert r["bar"] == "Measured profile" and r["title"].startswith("Measured: 80 m, from A1 at 300.0 m to A2 at 301.0 m"), r
    assert r["asked"] == ["49.5000000,19.1000000,49.5004000,19.1005000"], r
    assert r["link"] == OUTSIDE and r["note"] is None and r["selected"] is False, r
    assert r["hash"] == f"#run={SMALL}&line={OUTSIDE}", r
    assert r["csp"] == []


# A body the browser cannot hold: the XHR's response of lines.arrow null although its bytes came (an ArrayBuffer the
# browser could not allocate; result/load.ts TooLarge), and every script loading a data.js recorded (none may come)
TOO_LARGE_STUBS = C_STUBS + r"""
window.DATA_SCRIPTS = [];
new MutationObserver((changes) => changes.forEach((c) => c.addedNodes.forEach((n) => {
  if (n.tagName === "SCRIPT" && /data\.js/.test(n.src || "")) DATA_SCRIPTS.push(n.src);
}))).observe(document.documentElement, {childList: true, subtree: true});
const realOpen = XMLHttpRequest.prototype.open;
const realResponse = Object.getOwnPropertyDescriptor(XMLHttpRequest.prototype, "response");
XMLHttpRequest.prototype.open = function (method, url) { this.lines = /lines\.arrow$/.test(String(url)); return realOpen.apply(this, arguments); };
Object.defineProperty(XMLHttpRequest.prototype, "response",
                      {configurable: true, get() { return this.lines ? null : realResponse.get.call(this); }});
"""

TOO_LARGE_SCRIPT = """
run({
  // the text shown after the download's measure is due (load.ts: the check comes right after the download), and the
  // error announced (role="alert")
  shown(next) { wait(() => text(".c-result-wait .c-error"), () => {
    result.text = text(".c-result-wait .c-error");
    result.alert = ($(".c-result-wait .c-error") || {getAttribute: () => null}).getAttribute("role");
    result.scripts = DATA_SCRIPTS.slice();
    result.model = !!window.FINDALINE_RESULT;
    next();
  }); },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_too_large(data, tmp_path):
    """A run whose store's body the browser cannot hold over http (a null ArrayBuffer; result/load.ts TooLarge):
    the app's result page and the run's map.html show "This result is too large for this browser." and load no
    data.js; no CSP violations."""
    import mapping
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        words = json.load(f)["ui.result.too_large"]
    page = stub_page(data, "ctoolarge", TOO_LARGE_SCRIPT, TOO_LARGE_STUBS, today=True)
    folder = data / "runs" / SMALL  # its own map.html, the stubs first
    mapping.install_viewer(str(data / "runs"))
    (folder / "toolarge_stubs.js").write_text(today_page.SCRIPT + TOO_LARGE_STUBS, encoding="utf-8")
    (folder / "toolarge_test.js").write_text(HELPERS + TOO_LARGE_SCRIPT, encoding="utf-8")
    html = (folder / "map.html").read_text(encoding="utf-8")
    (folder / "toolarge.html").write_text(
        html.replace("<head>", '<head><script src="toolarge_stubs.js"></script>')
            .replace("</body>", '<script src="toolarge_test.js"></script></body>'), encoding="utf-8")
    with _server(data) as port:
        app = _edge(port, page + "?ui=c#run=" + SMALL, tmp_path / "edge-app")
        own = _edge(port, f"runs/{SMALL}/toolarge.html", tmp_path / "edge-map")
    for r in (app, own):
        assert "timeout" not in r and "error" not in r, json.dumps(r)
        assert r["text"] == words and r["scripts"] == [] and r["model"] is False and r["alert"] == "alert", r
        assert r["csp"] == []


OLD = "2026-10-29_120000_Old_00000000000000d1"  # SMALL's lines in a run without a store (an old run)
RUN_DATA = ("lines.arrow", "profiles.arrow", "data.js", "lines.js")  # the files of a run's lines

# The files of a run the page asked for (its resource timing), the lines and spots shown, the downloads' measures
WHICH_FILE_JS = """
const files = (id) => performance.getEntriesByType("resource").map((e) => new URL(e.name).pathname)
  .filter((p) => p.startsWith("/runs/" + encodeURIComponent(id) + "/")).map((p) => p.split("/").pop());
const model = () => window.FINDALINE_RESULT && window.FINDALINE_RESULT.model;
const credited = () => text(".leaflet-control-attribution").includes("FABDEM");
const shown = (id) => ({files: files(id), lines: model().total, spots: model().groups.length,
                        first: model().lineLink(model().lineAt(0)), credits: text(".leaflet-control-attribution"),
                        downloads: performance.getEntriesByName("fal:run:download").map((e) => e.detail && e.detail.store === true)});
"""

WHICH_FILE_SCRIPT = WHICH_FILE_JS + """
const SMALL = "%(small)s", OLD = "%(old)s";
run({
  // the credits come with the map (after the rows): waited for too
  store(next) { wait(() => model() && model().runId === SMALL && $(".c-col-list .r-rows .r-row") && credited(), () => {
    result.store = shown(SMALL);
    location.hash = "#run=" + OLD;
    next();
  }); },
  old(next) { wait(() => text(".c-result-wait .c-error"), () => {
    result.old = {files: files(OLD), text: text(".c-result-wait .c-error"), model: !!(model() && model().runId === OLD)};
    next();
  }); },
});
"""

MAP_STORE_SCRIPT = WHICH_FILE_JS + """
run({
  map(next) { wait(() => model() && $(".r-rows .r-row") && credited(), () => { result.map = shown("%(small)s"); next(); }); },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_store_or_none(data, tmp_path):
    """Which file a run is read from over http (result/load.ts storeOf): a run with a store (run.json's block
    "store" in runs.js) from lines.arrow and profiles.arrow, in the app and in its own map.html, the same lines,
    spots, first line and the store's head (the credits); a run without one (an old run until `runs remove-old`
    removes it) asks for its store's files directly and shows that its data could not be loaded
    (ui.result.store_failed), no data.js or lines.js asked for (store wave 4's item 5); no CSP violations."""
    small_copy(data, BIG, small=OLD)
    drop_store(data, OLD)
    add_credits(data, SMALL)
    page = stub_page(data, "cwhich", WHICH_FILE_SCRIPT % {"small": SMALL, "old": OLD}, today=True)
    folder = data / "runs" / SMALL  # its own map.html with the test after it
    mapping_html = (folder / "map.html").read_text(encoding="utf-8")
    (folder / "which_stubs.js").write_text(today_page.SCRIPT + C_STUBS, encoding="utf-8")
    (folder / "which_test.js").write_text(HELPERS + MAP_STORE_SCRIPT % {"small": SMALL}, encoding="utf-8")
    (folder / "which.html").write_text(
        mapping_html.replace("<head>", '<head><script src="which_stubs.js"></script>')
                    .replace("</body>", '<script src="which_test.js"></script></body>'), encoding="utf-8")
    import mapping
    mapping.install_viewer(str(data / "runs"))
    with _server(data) as port:
        r = _edge(port, page + f"?ui=c#run={SMALL}", tmp_path / "edge-which")
        own = _edge(port, f"runs/{SMALL}/which.html", tmp_path / "edge-which-map")
    for found in (r, own):
        assert "timeout" not in found and "error" not in found, json.dumps(found)
        assert found["csp"] == []
    store, old, map_ = r["store"], r["old"], own["map"]
    for got in (store, map_):
        assert sorted(f for f in got["files"] if f in RUN_DATA) == ["lines.arrow", "profiles.arrow"], got
        assert got["downloads"] == [True], got
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        words = json.load(f)["ui.result.store_failed"]
    assert {**old, "files": sorted(old["files"])} == {"files": ["lines.arrow", "profiles.arrow"], "text": words,
                                                       "model": False}, old
    assert store["lines"] == map_["lines"] == SMALL_LINES
    assert store["spots"] == map_["spots"] and store["first"] == map_["first"]
    for got in (store, map_):
        assert "FABDEM V1-2 © University of Bristol" in got["credits"], got


COMPARED = "2026-10-30_120000_Compared_00000000000000e1"  # SMALL's lines again, with a store, for Compare

COMPARE_SCRIPT = WHICH_FILE_JS + """
const SMALL = "%(small)s", COMPARED = "%(compared)s", OLD = "%(old)s";
run({
  open(next) { wait(() => model() && model().runId === SMALL && $(".c-col-list .r-rows .r-row"), () => {
    button("Compare").click();
    wait(() => $$(".r-other").length >= 1, () => {
      result.listed = $$(".r-other").map((o) => o.textContent.split(" · ")[0]);
      $$(".r-other").filter((o) => /Compared run/.test(o.textContent)).forEach((o) => o.querySelector("input").click());
      next();
    });
  }); },
  shown(next) { wait(() => model().others.size === 1 && !$$(".r-other").some((o) => /loading/.test(o.textContent)), () => {
    result.others = Object.fromEntries([...model().others.values()].map((o) => [o.info.id, o.count]));
    result.files = {compared: files(COMPARED), old: files(OLD), small: files(SMALL)};
    result.total = model().total;
    result.mixed = model().groups.some((g) => g.members.some((l) => l.run && l.run.info.id === COMPARED)
                                           && g.members.some((l) => !l.run));
    next();
  }); },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_compare_from_the_store(data, tmp_path):
    """Compare in the app's result (RunActions, the page's own path): another run with a store is read from its
    lines.arrow (no profiles.arrow, no lines.js), shown with this run, every line of it, grouped together; a run
    without a store (has_lines false: no lines.arrow) is not offered, nothing of it asked for (store wave 4's item 5);
    no CSP violations."""
    small_copy(data, BIG, small=COMPARED, name="Compared run")
    small_copy(data, BIG, small=OLD, name="Old run")
    drop_store(data, OLD)
    page = stub_page(data, "ccompare", COMPARE_SCRIPT % {"small": SMALL, "compared": COMPARED, "old": OLD}, today=True)
    with _server(data) as port:
        r = _edge(port, page + f"?ui=c#run={SMALL}", tmp_path / "edge-compare")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert "Compared run" in r["listed"] and "Old run" not in r["listed"], r
    assert r["others"] == {COMPARED: SMALL_LINES}, r
    assert [f for f in r["files"]["compared"] if f in RUN_DATA] == ["lines.arrow"], r
    assert r["files"]["old"] == [], r
    assert sorted(f for f in r["files"]["small"] if f in RUN_DATA) == ["lines.arrow", "profiles.arrow"], r
    assert r["total"] == 2 * SMALL_LINES and r["mixed"], r
    assert r["csp"] == []


NEWER = "2026-10-31_120000_Newer_00000000000000f1"    # a store of a newer format
BROKEN = "2026-10-31_130000_Broken_00000000000000f2"  # a store whose lines.arrow is not an Arrow file

MAP_ERROR_SCRIPT = """
run({
  shown(next) { wait(() => text(".c-result-wait .c-error"), () => {
    result.text = text(".c-result-wait .c-error");
    result.model = !!window.FINDALINE_RESULT;
    next();
  }); },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_map_says_why_a_store_failed(data, tmp_path):
    """A run's own map.html over http shows a store's failure in its own words: a store of a newer format
    "made by a newer Find-a-Line" (ui.result.newer_store), a store that cannot be read ui.result.store_failed;
    neither blames data.js; no CSP violations."""
    import mapping
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        words = json.load(f)
    small_copy(data, BIG, small=NEWER, name="Newer run")
    small_copy(data, BIG, small=BROKEN, name="Broken run")
    path = data / "runs" / NEWER / "run.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta["store"]["format"] += 1
    path.write_text(json.dumps(meta), encoding="utf-8")
    (data / "runs" / BROKEN / "lines.arrow").write_bytes(b"not an Arrow file " * 100)
    rn.write_index(str(data / "runs"))
    mapping.install_viewer(str(data / "runs"))
    for run_id in (NEWER, BROKEN):
        folder = data / "runs" / run_id
        (folder / "why_stubs.js").write_text(today_page.SCRIPT + C_STUBS, encoding="utf-8")
        (folder / "why_test.js").write_text(HELPERS + MAP_ERROR_SCRIPT, encoding="utf-8")
        html = (folder / "map.html").read_text(encoding="utf-8")
        (folder / "why.html").write_text(html.replace("<head>", '<head><script src="why_stubs.js"></script>')
                                         .replace("</body>", '<script src="why_test.js"></script></body>'),
                                         encoding="utf-8")
    with _server(data) as port:
        newer = _edge(port, f"runs/{NEWER}/why.html", tmp_path / "edge-newer")
        broken = _edge(port, f"runs/{BROKEN}/why.html", tmp_path / "edge-broken")
    for r in (newer, broken):
        assert "timeout" not in r and "error" not in r, json.dumps(r)
        assert r["model"] is False and "data.js" not in r["text"] and r["csp"] == [], r
    assert newer["text"] == words["ui.result.newer_store"], newer
    assert broken["text"] == words["ui.result.store_failed"], broken


def add_credits(data_dir, run_id: str):
    """The run's store's head with the credits of a source (a run of an elevation file has none)."""
    folder = os.path.join(str(data_dir), "runs", run_id)
    data = {"attribution": [{"data": "FABDEM V1-2", "attribution": "FABDEM V1-2 © University of Bristol",
                             "licence": "CC BY-NC-SA 4.0", "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
                             "notice": ""}]}
    with open(os.path.join(folder, "run.json"), encoding="utf-8") as f:
        meta = json.load(f)
    if meta.get("store"):
        (rows, profiles), store_meta = _store_files(folder)
        store_meta["head"]["attribution"] = data["attribution"]
        meta["store"] = _write_store(folder, rows, profiles, store_meta)
        with open(os.path.join(folder, "run.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
        rn.write_index(os.path.join(str(data_dir), "runs"))


# The map of a result: the points of its lines, what lies at a point, a click there as a browser sends it
MAP_JS = """
const model = () => window.FINDALINE_RESULT && window.FINDALINE_RESULT.model;
// the other lines of the selected line's spot, as the 3D view's link hands them over (&also=, at most 20)
const alsoOf = (m) => { const keys = m.alsoOf(m.selected.line, 20).map((l) => m.lineLink(l));
                        return keys.length ? "&also=" + encodeURIComponent(keys.join(";")) : ""; };
const map = () => window.FINDALINE_MAP, view = () => window.FINDALINE_RESULT.view;
const box = () => map().getContainer().getBoundingClientRect();
const point = (lat, lon) => map().layerPointToContainerPoint(map().project([lat, lon]).subtract(map().getPixelOrigin()));
const drawn = () => {
  const m = model(), sel = m.selected && m.selected.group, out = [];
  m.groups.forEach((g) => (g === sel ? g.members : [m.shownOf(g)]).forEach((l) => out.push({l, g})));
  return out;
};
const free = (p) => {
  const el = document.elementFromPoint(box().left + p.x, box().top + p.y);
  return !!el && el.tagName === "CANVAS" && !!el.closest(".leaflet-overlay-pane");
};
const click = (p) => {
  const x = box().left + p.x, y = box().top + p.y;
  document.elementFromPoint(x, y).dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true, clientX: x, clientY: y, view: window}));
};
const selectedIs = (g) => !!model().selected && model().selected.group === g;
/** The spot a row of the choice names ("Spot k": the list's k-th row): the click's own order of two spots about as
 *  near may differ from `crowded`'s by a fraction of a pixel. */
const spotOf = (row) => model().rows[+row.textContent.match(/Spot (\\d+)/)[1] - 1].group;
/** Zoomed out, a point where several spots lie about as near (in the map's free part): [the point, the spots near it]. */
const crowded = (zoom) => {
  map().setZoom(zoom, {animate: false});
  for (const {l} of drawn()) {
    const p = point((l.lat1 + l.lat2) / 2, (l.lon1 + l.lon2) / 2), q = {x: Math.round(p.x), y: Math.round(p.y)};
    if (!free(q)) continue;
    const near = view().near(map().containerPointToLatLng([q.x, q.y]), 8);
    if (near.length > 1 && near[1].px <= near[0].px + 3) return [q, near];
  }
  return [null, []];
};
"""

EXTRAS_SCRIPT = MAP_JS + """
const SMALL = "%(small)s";
const rect = (s) => $(s).getBoundingClientRect();
run({
  open(next) { wait(() => model() && map() && $(".c-col-list .r-rows .r-row") && $(".u-credits"), () => {
    result.zoom = map().getZoom();
    result.credits = {text: text(".leaflet-control-attribution"), toggle: getComputedStyle($(".u-credits-toggle")).display,
                      links: $$(".leaflet-control-attribution a").map((a) => a.getAttribute("href"))};
    result.actions = $$(".c-result-top .r-actions > *").map((b) => b.textContent.trim());
    next();
  }); },
  card(next) {
    $$(".c-col-list .r-rows > .r-spot > .r-row")[0].click();
    // once the card's new size was observed, the attribution and the scale above it
    const above = () => rect(".leaflet-bottom.leaflet-right").bottom <= rect(".r-card").top + 1;
    const settled = (then, tries = 25) => above() || !tries ? then() : later(() => settled(then, tries - 1), 200);
    wait(() => $(".r-card .fal-profile-title") && $(".c-col-details .r-dtitle"), () => settled(() => {
      const col = rect(".c-col-map"), card = rect(".r-card"), m = model();
      result.card = {inDetails: !!$(".c-col-details .r-dock"),
                     insets: [card.left - col.left, col.right - card.right, col.bottom - card.bottom].map(Math.round),
                     attributionAbove: rect(".leaflet-bottom.leaflet-right").bottom <= card.top + 1,
                     scaleAbove: rect(".leaflet-bottom.leaflet-left").bottom <= card.top + 1};
      result.view3d = [($(".c-col-details .r-view3d") || {getAttribute: () => ""}).getAttribute("href"),
                       "/view3d#run=" + encodeURIComponent(SMALL) + "&line=" + encodeURIComponent(m.lineLink(m.selected.line)) +
                         alsoOf(m)];
      next();
    }));
  },
  choose(next) {
    model().select(null);
    later(() => {
      const [at, near] = crowded(result.zoom - 2);
      result.crowd = !!at;
      click(at);
      later(() => {
        const rows = $$(".r-choose [role=option]"), panel = rect(".r-choose"), col = rect(".c-col-map");
        result.list = [rows.length, !$(".r-choose-dock"), panel.left >= col.left && panel.right <= col.right
                       && panel.top >= col.top && panel.bottom <= col.bottom, !!document.activeElement.closest(".r-choose")];
        const wanted = spotOf(rows[1]);
        rows[1].click();
        later(() => { result.chosen = [selectedIs(wanted) && near.slice(0, 2).some((c) => c.group === wanted),
                                       !$(".r-choose")]; next(); });
      });
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_result_extras(data, tmp_path):
    """C's result on a desktop: the run's data credits in the map's attribution (not folded on a desktop) with
    the link to ATTRIBUTION.txt; the profile in a card over the bottom of the map (12 px from its edges, not in the
    details), the attribution and the scale above it; the line's 3D view; where spots lie about as near, a click
    lists them next to it within the map, and a row selects its spot; no CSP violations."""
    add_credits(data, SMALL)
    page = stub_page(data, "cextras", EXTRAS_SCRIPT % {"small": SMALL}, today=True)
    with _server(data) as port:
        r = _edge(port, page + f"?ui=c#run={SMALL}", tmp_path / "edge-extras")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert "FABDEM V1-2 © University of Bristol" in r["credits"]["text"] and r["credits"]["toggle"] == "none", r
    assert f"/runs/{SMALL}/ATTRIBUTION.txt" in r["credits"]["links"], r
    assert "Compare" in r["actions"], r
    assert r["card"] == {"inDetails": False, "insets": [12, 12, 12], "attributionAbove": True, "scaleAbove": True}, r
    assert r["view3d"][0] == r["view3d"][1], r
    assert r["crowd"] and r["list"][0] >= 2 and r["list"][1:] == [True, True, True], r
    assert r["chosen"] == [True, True], r
    assert r["csp"] == []


# The layout of C's result on a desktop (result/view/ResultColumns, ProfileCard, layout.ts): keys, pointer events and
# clicks dispatched as a browser sends them, the kept layout read from localStorage
LAYOUT_JS = MAP_JS + """
window.addEventListener("unhandledrejection", (e) => { result.error = step + ": " + (e.reason && e.reason.stack || e.reason); done(); });
const pause = (ms = 300) => new Promise((resolve) => setTimeout(resolve, ms));
const until = (ok) => new Promise((resolve) => wait(ok, resolve));
const rect = (s) => $(s).getBoundingClientRect();
const kept = () => JSON.parse(localStorage.getItem("findaline.layout") || "null");
const sep = (side) => $(`.c-col-${side} > .c-split`), rail = (side) => $(`.c-col-${side} > .c-rail`);
const aria = (el) => ["valuenow", "valuemin", "valuemax"].map((a) => Number(el.getAttribute("aria-" + a)));
const width = (side) => $(`.c-col-${side}`).offsetWidth;
const key = (el, k, shift = false) => el.dispatchEvent(new KeyboardEvent("keydown", {key: k, shiftKey: shift, bubbles: true, cancelable: true}));
const pointer = (el, type, x, y) => el.dispatchEvent(new PointerEvent(type, {bubbles: true, cancelable: true, pointerId: 1,
  pointerType: "mouse", button: 0, buttons: type === "pointerup" ? 0 : 1, clientX: x, clientY: y}));
/** A drag of `el` by dx, dy: the layout kept while the pointer is down, then once released. */
const drag = async (el, dx, dy) => {
  const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + Math.min(r.height / 2, 40);
  pointer(el, "pointerdown", x, y);
  pointer(el, "pointermove", x + dx / 2, y + dy / 2);
  pointer(el, "pointermove", x + dx, y + dy);
  await pause();
  const during = kept();
  pointer(el, "pointerup", x + dx, y + dy);
  await pause();
  return during;
};
const dblclick = (el) => el.dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
const shown = (s) => !!$(s) && $(s).getClientRects().length > 0;  // drawn: neither it nor a parent hidden
const credits = () => ({toggle: shown(".u-credits-toggle"), credits: shown(".u-credits")});
const corners = () => ({attribution: $(".leaflet-bottom.leaflet-right").style.bottom, scale: $(".leaflet-bottom.leaflet-left").style.bottom});
/** The selected line's anchors in the map's part the card leaves free. */
const inFree = () => {
  const l = model().selected.line, size = map().getSize(), card = $(".r-card") ? $(".r-card").offsetHeight + 12 : 0;
  return [point(l.lat1, l.lon1), point(l.lat2, l.lon2)].every((p) => p.x >= 0 && p.x <= size.x && p.y >= 0 && p.y <= size.y - card);
};
"""

LAYOUT_SCRIPT = LAYOUT_JS + """
const ROWS = () => $$(".c-col-list .r-rows > .r-spot > .r-row");
const first = sessionStorage.getItem("layout-test");
run(first ? {
  // After the reload: the layout kept
  async reloaded(next) {
    Object.assign(result, JSON.parse(first));
    await until(() => model() && map() && $(".r-card") && $(".c-col-list > .c-rail"));
    await pause(600);
    const col = rect(".c-col-map"), card = rect(".r-card");
    result.reloaded = {list: $(".c-col-list").className, details: width("details"), card: Math.round(card.height),
                       left: Math.round(card.left - col.left), kept: kept()};
    next();
  },
} : {
  async open(next) {
    await until(() => model() && map() && ROWS().length && sep("list") && sep("details") && $(".u-credits"));
    result.start = {cols: $(".c-cols").clientWidth, list: width("list"), details: width("details"), listAria: aria(sep("list")), detailsAria: aria(sep("details")),
                    kept: kept(), tabInSeparator: !!sep("list").querySelector("button"),
                    tabs: [$(".c-col-list > .c-col-tab").getAttribute("aria-label"), $(".c-col-details > .c-col-tab").getAttribute("aria-label")],
                    credits: credits()};
    next();
  },
  async listEdge(next) {
    key(sep("list"), "ArrowRight");
    await pause();
    key(sep("list"), "ArrowRight", true);
    await pause();
    result.listKeys = {width: width("list"), aria: aria(sep("list")), kept: kept().list.w};
    key(sep("list"), "Home");
    await pause();
    result.listHome = width("list");
    key(sep("list"), "End");
    await pause();
    result.listEnd = width("list");
    dblclick(sep("list"));
    await pause();
    result.listReset = [width("list"), kept().list.w];
    const during = await drag(sep("list"), 40, 0);
    result.listDrag = {width: width("list"), during: during.list.w, kept: kept().list.w};
    dblclick(sep("list"));
    await pause();
    next();
  },
  async detailsEdge(next) {
    key(sep("details"), "ArrowLeft");
    await pause();
    result.detailsKey = [width("details"), kept().details.w];
    const during = await drag(sep("details"), -30, 0);
    result.detailsDrag = {width: width("details"), during: during.details.w, kept: kept().details.w};
    dblclick(sep("details"));
    await pause();
    result.detailsReset = [width("details"), kept().details.w];
    next();
  },
  async collapse(next) {
    $(".c-col-list > .c-col-tab").click();  // the tab
    await pause();
    result.listRail = {collapsed: $(".c-col-list").className, width: width("list"), focus: document.activeElement === rail("list"),
                       label: text(".c-col-list > .c-rail .c-rail-text"), auto: !!$(".c-col-list .c-rail-auto"),
                       kept: kept().list.open, mapWidth: $(".c-col-map").offsetWidth};
    rail("list").click();  // the rail
    await pause();
    result.listOpen = {open: !$(".c-col-list.c-collapsed"), focus: document.activeElement === sep("list"), kept: kept().list.open};
    key(sep("details"), "Enter");  // Enter on the edge
    await pause();
    result.detailsRail = {collapsed: !!$(".c-col-details.c-collapsed"), focus: document.activeElement === rail("details"),
                          label: text(".c-col-details > .c-rail .c-rail-text"), kept: kept().details.open};
    next();
  },
  async select(next) {
    // The details collapsed: selecting only changes its rail's label
    const before = map().getCenter();
    ROWS()[0].click();
    await until(() => $(".r-card .fal-profile-title") && $(".r-card .fal-profile-chart"));
    await pause(1500);
    result.selected = {label: text(".c-col-details > .c-rail .c-rail-text"), collapsed: !!$(".c-col-details.c-collapsed"),
                       len: Math.round(model().selected.line.len), free: inFree(), moved: !map().getCenter().equals(before)};
    rail("details").click();
    await pause();
    result.detailsOpen = {open: !$(".c-col-details.c-collapsed"), focus: document.activeElement === sep("details"),
                          kept: kept().details.open, title: !!$(".c-col-details .r-dtitle")};
    next();
  },
  async card(next) {
    await pause();
    const col = rect(".c-col-map"), card = rect(".r-card"), top = $(".r-card .r-card-top");
    // compact: no head row, the facts in the bar, the legend and the 1:1 scale under "Rigging and layers"
    result.compact = {head: !!$(".r-card .fal-profile-head"), title: text(".r-card .fal-profile-title"),
                      facts: text(".r-card .r-facts"), factsTitle: $(".r-card .r-facts").getAttribute("title"),
                      legend: shown(".r-card .fal-profile-legend"), scale: shown(".r-card .fal-scale"),
                      footer: getComputedStyle($(".r-card .fal-profile-readout")).whiteSpace};
    $(".r-card .r-dock-bar .u-chip").click();
    await pause();
    const scaleBefore = text(".r-card .fal-scale");
    $(".r-card .fal-scale").click();
    await pause();
    result.rigging = {legend: shown(".r-card .fal-profile-legend"), scale: shown(".r-card .fal-scale"),
                      toggled: [scaleBefore, text(".r-card .fal-scale")], inControls: !!$(".r-card .fal-profile-controls .fal-key .fal-scale")};
    $(".r-card .fal-scale").click();
    $(".r-card .r-dock-bar .u-chip").click();
    await pause();
    result.card = {insets: [card.left - col.left, col.right - card.right, col.bottom - card.bottom].map(Math.round),
                   parent: $(".r-card").parentElement.className, height: Math.round(card.height), aria: aria(top),
                   mapHeight: $(".c-col-map").clientHeight,
                   attributionAbove: rect(".leaflet-bottom.leaflet-right").bottom <= card.top + 1,
                   scaleAbove: rect(".leaflet-bottom.leaflet-left").bottom <= card.top + 1, credits: credits()};
    $(".u-credits-toggle").click();
    await until(() => $(".u-credits-toggle").getAttribute("aria-expanded") === "true");
    result.creditsOpen = credits();
    $(".u-credits-toggle").click();
    await until(() => $(".u-credits-toggle").getAttribute("aria-expanded") === "false");
    result.creditsFolded = credits();
    next();
  },
  async cardHeight(next) {
    const top = () => $(".r-card .r-card-top");
    key(top(), "Home");
    await pause();
    result.cardHome = {height: $(".r-card").offsetHeight, kept: kept().profile.h, aria: aria(top()),
                       chart: $(".r-card .fal-profile-chart").clientHeight};
    key(top(), "ArrowUp");
    await pause();
    result.cardUp = {height: $(".r-card").offsetHeight, kept: kept().profile.h};
    const during = await drag(top(), 0, -40);
    result.cardDrag = {height: $(".r-card").offsetHeight, during: during.profile.h, kept: kept().profile.h};
    next();
  },
  async cardWidth(next) {
    const left = () => $(".r-card .r-card-l"), mapWidth = $(".c-col-map").clientWidth;
    key(left(), "ArrowRight");
    await pause();
    result.cardKey = {left: Math.round(rect(".r-card").left - rect(".c-col-map").left), kept: [kept().profile.l, kept().profile.r]};
    key(left(), "Home");  // the narrowest: clear of the scale, still under the attribution
    await pause();
    result.cardNarrow = {width: $(".r-card").offsetWidth, left: kept().profile.l, mapWidth, corners: corners()};
    key(left(), "End");
    await pause();
    result.cardWide = {width: $(".r-card").offsetWidth, corners: corners()};
    next();
  },
  async cardFold(next) {
    $(".r-card .r-fold").click();
    await pause();
    result.folded = {folded: $(".r-card").classList.contains("r-card-folded"), kept: kept().profile.folded,
                     height: $(".r-card").offsetHeight};
    $(".r-card .r-fold").click();
    await pause();
    result.unfolded = [$(".r-card").classList.contains("r-card-folded"), kept().profile.folded];
    button("Close the profile").click();
    await pause();
    // the scale and the credits (the whole data credits on a desktop): [the credits run under the scale's corner, the
    // gap between them, px]
    const sb = $(".leaflet-control-scale").getBoundingClientRect(), ab = $(".leaflet-control-attribution").getBoundingClientRect();
    result.closed = {card: !!$(".r-card"), again: !!$(".c-col-details .r-reprofile"), credits: credits(), corners: corners(),
                     under: [ab.left < sb.right, Math.round(ab.top - sb.bottom)]};
    $(".c-col-details .r-reprofile").click();
    await until(() => $(".r-card"));
    result.reopened = {card: !!$(".r-card"), credits: credits()};
    next();
  },
  async keep(next) {
    // A layout to find again after the reload: the list collapsed, wider details, a taller and narrower card
    $(".c-col-list > .c-col-tab").click();
    await pause();
    key(sep("details"), "ArrowLeft", true);
    await pause();
    key($(".r-card .r-card-top"), "ArrowUp", true);
    await pause();
    key($(".r-card .r-card-l"), "ArrowRight", true);
    await pause();
    result.beforeReload = kept();
    sessionStorage.setItem("layout-test", JSON.stringify(result));
    location.reload();
  },
});
"""

NARROW_SCRIPT = LAYOUT_JS + """
run({
  async forced(next) {
    await until(() => model() && map() && $$(".c-col-list .r-rows .r-row").length && rail("details"));
    result.forced = {details: $(".c-col-details").className, auto: text(".c-col-details .c-rail-auto"),
                     list: [!$(".c-col-list.c-collapsed"), width("list")], kept: kept()};
    rail("details").click();  // expanded: the list collapses instead
    await pause();
    result.preferred = {details: [!$(".c-col-details.c-collapsed"), width("details")], list: $(".c-col-list").className,
                        auto: !!$(".c-col-list .c-rail-auto"), focus: document.activeElement === sep("details"), kept: kept()};
    next();
  },
  async low(next) {
    // A map lower than 420 px: the card opens folded; unfolded, resized and narrowed there for the page only
    const before = localStorage.getItem("findaline.layout");
    model().select(model().groups[0]);
    await until(() => $(".r-card"));
    await pause();
    result.low = {folded: $(".r-card").classList.contains("r-card-folded"), mapHeight: $(".c-col-map").clientHeight,
                  credits: credits()};
    $(".r-card .r-fold").click();
    await pause();
    result.lowUnfolded = !$(".r-card").classList.contains("r-card-folded");
    key($(".r-card .r-card-top"), "Home");
    await pause();
    await drag($(".r-card .r-card-top"), 0, -20);
    key($(".r-card .r-card-l"), "ArrowRight");
    await pause();
    result.lowKept = {same: localStorage.getItem("findaline.layout") === before,
                      left: Math.round(rect(".r-card").left - rect(".c-col-map").left)};
    next();
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_layout(data, tmp_path):
    """The layout of C's result on a desktop: each panel's edge dragged and moved by keys (±16, Shift ±64, Home, End,
    a double click the default), kept when a drag ends; the tab beside the edge, Enter on it and the rail collapse and
    expand a panel (the focus to the rail, then the edge), the rails' labels; a selection leaves the collapsed details
    collapsed; the profile's card in the map's column (12 px from its edges, the selected line in the part it leaves
    free, the corners above it only where it covers them, the data credits folded behind their button while it is
    shown; compact: no head row, the line's facts in its bar, the legend and the 1:1 scale under "Rigging and
    layers"), its height (Home: its content's least height, below 200 px) and edges by keys and the pointer, folded, closed by × and
    back by "Profile"; the layout found again after a reload. A narrow window collapses the details with an "auto"
    mark, never kept, and expanding them collapses the list; in a low map the card opens folded and nothing changed
    there is kept. No CSP violations."""
    add_credits(data, SMALL)
    page = stub_page(data, "clayout", LAYOUT_SCRIPT, today=True)
    narrow = stub_page(data, "cnarrow", NARROW_SCRIPT, today=True)
    with _server(data) as port:
        r = _edge(port, page + f"?ui=c#run={SMALL}", tmp_path / "edge-layout", size="1400,900")
        n = _edge(port, narrow + f"?ui=c#run={SMALL}", tmp_path / "edge-narrow", size="900,460")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    start = r["start"]
    assert (start["list"], start["details"]) == (372, 380) and start["kept"] is None, r
    cols = start["cols"]  # the window less what the shell takes beside the result
    list_max, details_max = min(560, cols - 360 - 380), min(600, cols - 360 - 372)
    assert start["listAria"] == [372, 260, list_max] and start["detailsAria"] == [380, 300, details_max], r
    assert not start["tabInSeparator"] and start["tabs"] == ["Collapse the list", "Collapse the details"], r
    assert start["credits"] == {"toggle": False, "credits": True}, r  # no card: unfolded
    # The list's edge: keys, Home and End, a double click, the pointer (kept when released)
    assert r["listKeys"] == {"width": 452, "aria": [452, 260, list_max], "kept": 452}, r
    assert (r["listHome"], r["listEnd"], r["listReset"]) == (260, list_max, [372, 372]), r
    assert r["listDrag"] == {"width": 412, "during": 372, "kept": 412}, r
    assert r["detailsKey"] == [396, 396] and r["detailsDrag"] == {"width": 426, "during": 396, "kept": 426}, r
    assert r["detailsReset"] == [380, 380], r
    # Collapsed and expanded: the tab, the rail, Enter
    lr = r["listRail"]
    assert "c-collapsed" in lr["collapsed"] and "c-forced" not in lr["collapsed"] and lr["width"] == 36, r
    assert lr["focus"] and lr["label"] == f"Lines · {SMALL_LINES}" and not lr["auto"] and lr["kept"] is False, r
    assert lr["mapWidth"] == cols - 36 - 380, r
    assert r["listOpen"] == {"open": True, "focus": True, "kept": True}, r
    assert r["detailsRail"] == {"collapsed": True, "focus": True, "label": "Line details", "kept": False}, r
    sel = r["selected"]
    assert sel["collapsed"] and sel["label"] == f"Spot 1 of {sel['label'].split(' of ')[1].split(' ')[0]} · {sel['len']} m", r
    assert sel["free"], r
    assert r["detailsOpen"] == {"open": True, "focus": True, "kept": True, "title": True}, r
    # The card
    card = r["card"]
    assert card["insets"] == [12, 12, 12] and "c-col-map" in card["parent"] and "c-card-on" in card["parent"], r
    assert card["attributionAbove"] and card["scaleAbove"], r
    assert card["aria"][0] == card["height"] and card["aria"][1] >= 160 and card["aria"][2] == round(0.7 * card["mapHeight"]), r
    assert card["credits"] == {"toggle": True, "credits": False}, r  # folded while the card is shown
    assert r["creditsOpen"] == {"toggle": True, "credits": True} and r["creditsFolded"] == card["credits"], r
    compact = r["compact"]
    assert not compact["head"] and compact["title"].startswith("Profile: ") and compact["facts"].startswith("min. clearance: "), r
    assert compact["factsTitle"] == compact["title"] and compact["title"].split("min. clearance ")[-1] == compact["facts"].split("; ")[0].split("min. clearance: ")[-1], r
    # the readout wraps (the user's "8 b", 2026-11-17: no ellipsis; was one cut line)
    assert not compact["legend"] and not compact["scale"] and compact["footer"] == "normal", r
    rig = r["rigging"]
    assert rig["legend"] and rig["scale"] and rig["inControls"], r
    assert rig["toggled"][0].startswith("1:1 scale") and rig["toggled"][1] == "Auto scale", r
    home = r["cardHome"]
    assert home["height"] == home["kept"] == home["aria"][1] == card["aria"][1] and 119 <= home["chart"] <= 121, r
    # the compact card's least height at 1400 × 900: 235 px since the facts take a row of their own and the readout
    # wraps (the user's "8 b"; under 200 px before)
    assert home["height"] < 250, home
    assert r["cardUp"] == {"height": home["height"] + 16, "kept": home["height"] + 16}, r
    assert r["cardDrag"] == {"height": home["height"] + 56, "during": home["height"] + 16, "kept": home["height"] + 56}, r
    assert r["cardKey"] == {"left": 28, "kept": [28, 12]}, r
    narrow = r["cardNarrow"]
    assert narrow["width"] == 360 and narrow["left"] == narrow["mapWidth"] - 12 - 360, r
    assert narrow["corners"]["scale"] == "" and narrow["corners"]["attribution"] != "", r  # the scale clear of the card
    assert r["cardWide"]["width"] == narrow["mapWidth"] - 24 and "" not in r["cardWide"]["corners"].values(), r
    assert r["folded"]["folded"] and r["folded"]["kept"] is True and r["folded"]["height"] < 80, r
    assert r["unfolded"] == [False, False], r
    closed = {**r["closed"]}
    under, gap = closed.pop("under")
    assert closed == {"card": False, "again": True, "credits": {"toggle": False, "credits": True},
                      "corners": {"attribution": "", "scale": closed["corners"]["scale"]}}, r
    # the card gone, the corners in Leaflet's places; the credits wrap under the scale's corner: the scale right
    # above them (report defect 7)
    assert under, r  # in this layout the unfolded credits run under the scale's corner
    assert closed["corners"]["scale"].endswith("px") and 0 <= gap <= 10, r
    assert r["reopened"] == {"card": True, "credits": {"toggle": True, "credits": False}}, r
    # Found again after the reload
    kept = r["beforeReload"]
    assert kept["list"]["open"] is False and kept["details"]["w"] == 444 and kept["profile"]["l"] == 76, r
    again = r["reloaded"]
    assert "c-collapsed" in again["list"] and again["details"] == 444 and again["kept"] == kept, r
    assert again["card"] == kept["profile"]["h"] and again["left"] == 76, r
    assert r["csp"] == []
    # A narrow window: the details collapsed by it, not kept; expanding them collapses the list
    assert "timeout" not in n and "error" not in n, json.dumps(n)
    forced = n["forced"]
    assert "c-collapsed" in forced["details"] and "c-forced" in forced["details"] and forced["auto"] == "auto", n
    assert forced["list"] == [True, 372] and forced["kept"] is None, n
    preferred = n["preferred"]
    assert preferred["details"] == [True, 380] and "c-forced" in preferred["list"] and preferred["auto"], n
    assert preferred["focus"] and preferred["kept"]["list"]["open"] is True, n  # the forced collapse is not kept
    # A low map: folded at once; nothing done there is kept
    assert n["low"]["folded"] and n["low"]["mapHeight"] < 420 and n["low"]["credits"] == {"toggle": True, "credits": False}, n
    assert n["lowUnfolded"] and n["lowKept"]["same"] and n["lowKept"]["left"] == 28, n
    assert n["csp"] == []


PHONE_EXTRAS_SCRIPT = MAP_JS + """
const SMALL = "%(small)s";
run({
  open(next) { wait(() => model() && map() && $(".u-sheet .r-rows .r-row") && $(".u-credits-toggle"), () => {
    result.zoom = map().getZoom();
    result.actions = $$(".c-phone-top .r-actions button").map((b) => b.getAttribute("aria-label") || b.textContent.trim());
    result.credits = {toggle: getComputedStyle($(".u-credits-toggle")).display, label: text(".u-credits-toggle"),
                      folded: getComputedStyle($(".u-credits")).display};
    next();
  }); },
  choose(next) {
    const [at, near] = crowded(result.zoom - 2);
    result.crowd = !!at;
    click(at);
    later(() => {
      const panel = $(".r-choose");
      result.list = [$$(".r-choose [role=option]").length, !!panel && panel.classList.contains("r-choose-dock")];
      const wanted = spotOf($$(".r-choose [role=option]")[1]);
      $$(".r-choose [role=option]")[1].click();
      later(() => { result.chosen = [selectedIs(wanted) && near.slice(0, 2).some((c) => c.group === wanted),
                                     !$(".r-choose")]; next(); });
    });
  },
  view3d(next) {
    wait(() => $(".u-sheet .r-view3d"), () => {
      const m = model();
      result.view3d = [$(".u-sheet .r-view3d").getAttribute("href"),
                       "/view3d#run=" + encodeURIComponent(SMALL) + "&line=" + encodeURIComponent(m.lineLink(m.selected.line)) +
                         alsoOf(m)];
      next();
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_phone_extras(data, tmp_path):
    """C's result on a phone: no Compare in the top bar (Measure, Download; Share on the
    public site), the data credits folded behind their "Data credits" button, the choice of near spots docked over
    the sheet, the line's 3D view in the sheet; no CSP violations."""
    add_credits(data, SMALL)
    page = stub_page(data, "cphonex", PHONE_EXTRAS_SCRIPT % {"small": SMALL}, today=True)
    with _server(data) as port:
        r = _edge(port, page + f"?ui=c#run={SMALL}", tmp_path / "edge-phonex", size="500,900")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert "Compare" not in r["actions"] and any(a.startswith("Measure") for a in r["actions"]), r
    assert "Download" in r["actions"], r  # Share: on the public site only
    assert r["credits"]["toggle"] != "none" and r["credits"]["label"] == "Data credits", r
    assert r["credits"]["folded"] == "none", r
    assert r["crowd"] and r["list"][0] >= 2 and r["list"][1], r
    assert r["chosen"] == [True, True], r
    assert r["view3d"][0] == r["view3d"][1], r
    assert r["csp"] == []


PUBLIC_SCRIPT = """
const RUN = "%(run)s", ADMIN = %(admin)s;
const typeIn = (el, value) => { el.value = value; el.dispatchEvent(new Event("input", {bubbles: true})); };
/** Send a report from the dialog that is open: its kind, its text; then the dialog closed. */
const report = (kind, words, then) => wait(() => $("dialog.n-report[open] .u-seg") && !$("dialog.n-report textarea").value
                                           && text("dialog.n-report .n-attached").includes("the page"), () => {
  const sent = {attached: text("dialog.n-report .n-attached")};
  $$("dialog.n-report .u-seg button").find((b) => b.textContent === kind).click();
  later(() => {
    typeIn($("dialog.n-report textarea"), words);
    later(() => {
      $("dialog.n-report button[type=submit]").click();
      wait(() => text("dialog.n-report h2") === "Thank you", () => {
        button("Close").click();
        later(() => { sent.closed = !$("dialog.n-report[open]"); then(sent); });
      });
    });
  });
});
run({
  notice(next) {
    // The beta notice after the sign-in, once: the cookie of the sign-in is gone after it
    wait(() => $("dialog.n-beta[open]"), () => {
      result.notice = {title: text("dialog.n-beta h2"), main: text("dialog.n-beta .n-warn").includes("break of the main"),
                       links: $$("dialog.n-beta .n-ways a").map((a) => a.getAttribute("href"))};
      button("Understood").click();
      later(() => {
        result.notice.closed = !$("dialog.n-beta[open]");
        result.notice.cookie = document.cookie.includes("findaline-welcome");
        next();
      });
    });
  },
  home(next) { wait(() => (ADMIN || card("run", RUN)) && $(".c-account-btn") && $(".c-cards, .c-empty"), () => {
    result.cards = $$(".c-card").map((c) => c.dataset.run);
    $(".c-account-btn").click();
    later(() => {
      result.account = text(".c-account-links");
      result.name = text(".c-account-who b");
      $(".c-account-btn").click();
      next();
    });
  }); },
  admin(next) {
    if (!ADMIN) return next();
    location.hash = "#admin";
    wait(() => $$(".c-admin .u-panel-head h2").length > 3, () => {
      result.admin = $$(".c-admin .u-panel-head h2").map((h) => h.textContent);
      result.reports = $$(".c-report").map((r) => [r.querySelector(".u-badge").textContent,
                                                    r.querySelector(".c-report-text").textContent,
                                                    !!r.querySelector(".c-report-context a"),
                                                    !!r.querySelector(".c-report-agent")]);
      const done = (fn) => wait(() => !$(".r-spin"), fn);
      if (result.reports.length) {
        $(".c-report .c-admin-tools button").click();  // Done
        wait(() => $(".c-report-done"), () => {
          $$(".c-report")[0].querySelectorAll(".c-admin-tools button")[1].click();  // Delete…
          later(() => {
            $(".c-report-delete").click();
            wait(() => $$(".c-report").length === result.reports.length - 1, () => {
              result.reportsAfter = $$(".c-report").length;
              location.hash = "#osm";
              wait(() => $$(".c-osm > p, .c-osm .c-admin-row").length > 1, () => { location.hash = "#home"; next(); });
            });
          });
        });
        return;
      }
      location.hash = "#osm";  // the extracts' own page, beside its map
      wait(() => $$(".c-osm > p, .c-osm .c-admin-row").length > 1, () => {  // the intro and the regions
        result.osm = $$(".c-osm h2").map((h) => h.textContent);
        location.hash = "#home";
        wait(() => $(".c-cards, .c-empty"), next);
      });
    });
  },
  reports(next) {
    if (ADMIN) return next();
    // Report a problem: from the account menu, then from a line of the run (its run and line sent with it)
    later(() => $(".c-account-btn").click());  // (after the menu closed by the step before was drawn)
    wait(() => button("Report a problem…"), () => {  // "…": it opens a dialog (step 3d G5, the user's answer of 2026-11-21)
      button("Report a problem…").click();
      report("Interface", "The map does not move.", (fromMenu) => {
        result.fromMenu = fromMenu;
        location.hash = "#run=" + RUN;
        wait(() => $(".r-rows .r-row"), () => {
          $(".r-rows .r-row").click();
          wait(() => button("Report this line"), () => {
            button("Report this line").click();
            report("Water level", "The river is 2 m too high here.", (fromLine) => {
              result.fromLine = fromLine;
              location.hash = "#home";
              wait(() => card("run", RUN), next);
            });
          });
        });
      });
    });
  },
  share(next) {
    if (ADMIN) return next();
    card("run", RUN).querySelector(".c-card-menu").click();
    later(() => {
      result.menu = $$(`.c-card[data-run="${RUN}"] .c-menu-item`).map((m) => m.textContent.trim());
      button("Share…").click();
      later(() => {
        button("Make a link").click();
        wait(() => $(".c-card-panel .r-linkfield input"), () => {
          result.link = $(".c-card-panel .r-linkfield input").value;
          result.shared = card("run", RUN).dataset.status;
          next();
        });
      });
    });
  },
  resultShare(next) {
    if (ADMIN) return next();
    // The result's Share (the run is shared by the card already: a new link)
    location.hash = "#run=" + RUN;
    const share = () => $$(".c-result-top .r-actions button").find((b) => b.textContent.trim() === "Share");
    wait(() => $(".r-rows .r-row") && share(), () => {
      result.actions = $$(".c-result-top .r-actions > * button").map((b) => b.textContent.trim()).filter(Boolean);
      share().click();
      wait(() => button("New link"), () => {
        button("New link").click();
        wait(() => $(".r-share .r-linkfield input"), () => {
          result.resultLink = $(".r-share .r-linkfield input").value;
          location.hash = "#home";
          wait(() => card("run", RUN), next);
        });
      });
    });
  },
  remove(next) {
    if (ADMIN) return next();
    card("run", RUN).querySelector(".c-card-menu").click();
    later(() => {
      button("Delete…").click();
      wait(() => $(".c-confirm"), () => {
        result.confirm = text(".c-confirm span");
        $(".c-confirm-delete").click();
        wait(() => !card("run", RUN), () => { result.deleted = true; next(); });
      });
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_public(tmp_path, clip_run, monkeypatch):
    """The public site, signed in through a fake GitHub: a user's own run as a card whose menu shares it (a link
    shown once), the result's actions (Measure, Compare, Share, Download) with Share making a new link, and the
    card's menu deleting it after an in-page confirmation; the account menu has the user, privacy and about,
    no Admin; an administrator's has Admin, whose page embeds the old admin panel; no CSP violations."""
    import re
    import socket
    import threading

    import uvicorn
    from fastapi import Request
    from fastapi.responses import RedirectResponse
    from starlette.staticfiles import StaticFiles

    import accounts as ac
    from jobs import Jobs
    from settings import AccountSettings, PublicSettings
    for key, value in ACCOUNTS.items():
        monkeypatch.setenv(key, value)
    account_settings = AccountSettings.load()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    site = f"http://localhost:{port}"
    providers = FakeProviders(site)
    monkeypatch.setitem(ac.CLIENTS["github"].register, "authorize_url", f"{site}/test-provider/authorize")
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "stubs.js").write_text(today_page.SCRIPT + C_STUBS, encoding="utf-8")  # today's page pinned
    script = tmp_path / "script"  # the check depends on who signs in: written before each sign-in
    script.mkdir()
    monkeypatch.setattr(web, "APP_HTML", web.APP_HTML.replace(
        '<script src="/app/app.js"></script>',
        '<script src="/test/stubs.js"></script><script src="/app/app.js"></script><script src="/check/check.js"></script>'))
    data = tmp_path / "data"
    data.mkdir()
    (data / "cache" / "osm").mkdir(parents=True)  # the admin panel's OSM part: no Geofabrik regions
    (data / "cache" / "osm" / "geofabrik-index.json").write_text(json.dumps({"features": []}))
    copy_clip(clip_run, data, RUN_A, "A's run")
    user_id, _, _ = session_of(data, account_settings, "a")
    Jobs(str(data)).add_run(RUN_A, user_id, 1)

    settings = PublicSettings(public_url=site, trusted_proxy="127.0.0.1", contact="admin@example.org")
    app = web.create_app(str(data), public=settings, accounts=account_settings, oauth_transport=providers.transport)
    signing_in = [{"id": 11, "login": "a"}]

    @app.get("/test-provider/authorize")
    def authorize(request: Request):  # the provider's page: the user agrees at once
        return RedirectResponse(providers.authorize(str(request.url), signing_in[0]), 302)
    app.mount("/test", StaticFiles(directory=str(stubs)))
    app.mount("/check", StaticFiles(directory=str(script)))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    def signed_in(who: dict, admin: bool, profile: str) -> dict:
        import subprocess
        signing_in[0] = who
        (script / "check.js").write_text(HELPERS + PUBLIC_SCRIPT % {"run": RUN_A, "admin": json.dumps(admin)},
                                         encoding="utf-8")
        dom = subprocess.run(
            [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / profile}", "--no-first-run",
             *edge_offline(), "--window-size=1280,800", "--virtual-time-budget=60000", "--dump-dom",
             f"{site}/login/github?next=" + "/%3Fui%3Dc"],
            capture_output=True, text=True, encoding="utf-8", timeout=240).stdout
        found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
        assert found, dom[-3000:]
        r = _result_of(dom)
        r["csp"] = _violations(dom)
        return r

    try:
        while not server.started:
            time.sleep(0.1)
        r = signed_in({"id": 11, "login": "a"}, False, "edge-a")
        assert "timeout" not in r and "error" not in r, json.dumps(r)
        assert r["notice"] == {"title": "An early beta", "main": True, "closed": True, "cookie": False,
                               "links": ["https://github.com/reastdignity/Find-a-Line/issues/new/choose",
                                         "mailto:admin@example.org"]}, r
        assert r["cards"] == [RUN_A] and r["name"] == "a", r
        assert "Admin" not in r["account"] and "Privacy" in r["account"] and "About" in r["account"], r
        assert "Report a problem" in r["account"], r
        assert r["fromMenu"]["closed"] and "the window's size" in r["fromMenu"]["attached"], r
        assert "the run and the line" in r["fromLine"]["attached"] and r["fromLine"]["closed"], r
        sent = Jobs(str(data)).reports()
        assert [(s["category"], s["context"].get("line") is not None, bool(s["context"]["user_agent"])) for s in sent] ==             [("water", True, True), ("interface", False, True)], sent
        # ("Rename…" after "Share…": line volume's round 7)
        assert r["menu"] == ["Open the result", "Share…", "Rename…", "Report a problem…", "Delete…"], r
        assert r["link"].startswith(f"{site}/s/") and r["shared"] == "shared", r
        assert r["actions"][:4] == ["Measure", "Compare", "Share", "Download"], r
        assert r["resultLink"].startswith(f"{site}/s/") and r["resultLink"] != r["link"], r
        assert r["confirm"].startswith("Delete “A's run”") and r["deleted"], r
        assert not (data / "runs" / RUN_A).exists()
        assert r["csp"] == []
        r = signed_in({"id": 1, "login": "admin"}, True, "edge-admin")
        assert "timeout" not in r and "error" not in r, json.dumps(r)
        assert "Admin" in r["account"] and r["name"] == "admin", r
        assert {"Server", "Users", "All searches", "Runs", "OpenStreetMap extracts"} <= set(r["admin"]), r
        assert "Problem reports (2 open)" in r["admin"], r
        assert r["reports"] == [["water level", "The river is 2 m too high here.", False, True],
                                ["interface", "The map does not move.", False, True]], r  # the run is deleted
        assert r["reportsAfter"] == 1, r
        assert r["csp"] == []
    finally:
        server.should_exit = True
        thread.join(10)


# The result's "Length" editor open with a long value typed: the boxes of its × and of the first row's number and unit
EDITOR_JS = """() => {
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  return {x: box(document.querySelector('.r-editor .r-editor-x')),
          rows: [...document.querySelectorAll('.r-editor > .r-limit')].map((row) =>
            [box(row.querySelector('.r-num')), box(row.querySelector('.r-limit-val > .u-small'))])};
}"""
# The result map's scale and credits: their boxes, and whether the credits run under the scale's corner
CORNERS_JS = """() => { const m = document.querySelector('.leaflet-container'), box = (s) => {
  const r = m.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const scale = box('.leaflet-control-scale'), attribution = box('.leaflet-control-attribution');
  return {scale, attribution, under: attribution[0] < scale[2] && scale[0] < attribution[2]}; }"""
# Settled: the source's credits shown, and the scale right above them where they run under it, else clear of them
CORNERS_SETTLED = """() => { const m = document.querySelector('.leaflet-container');
  const a = m.querySelector('.leaflet-control-attribution'), s = m.querySelector('.leaflet-control-scale').getBoundingClientRect(),
    c = a.getBoundingClientRect(), under = c.left < s.right && s.left < c.right;
  return /FABDEM/.test(a.textContent) && (under ? c.top - s.bottom >= 0 && c.top - s.bottom <= 10
                                                : true); }"""  # side by side: apart by themselves
SORTED_JS = """() => [document.querySelectorAll('.r-col[aria-sort]').length,
  document.querySelector('.r-col.r-on')?.textContent, document.querySelector('.r-sort').value]"""
ZOOM_JS = "(by) => window.FINDALINE_MAP.setZoom(window.FINDALINE_MAP.getZoom() + by, {animate: false})"


def _playwright() -> bool:
    import importlib.util
    return importlib.util.find_spec("playwright") is not None


def _corners(page, wait: int = 30000) -> dict:
    """The corners once settled (the observers' frame after a change)."""
    page.wait_for_function(CORNERS_SETTLED, timeout=wait)
    return page.evaluate(CORNERS_JS)


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_shell_c_filter_editor_and_sorted_column(data, tmp_path):
    """The result in Playwright's Edge with a source's credits, which wrap under the scale's corner (report defects 5,
    7 and 13): the scale right above the credits on a desktop (the map column is narrow), after a zoom out and in
    (the scale's width changes), on a phone with the sheet at full height (the corners in Leaflet's places), and on a
    narrow window widened to a desktop (the sheet's corners undone, the card's taken over); the "Length" editor's ×
    on neither row's number or unit, the two rows' fields in one column (desktop, and a touch phone with its larger
    ×); the sorted column says its order in its name, largest first and after a click smallest first, with no
    aria-sort, which a button may not carry."""
    from playwright.sync_api import sync_playwright
    add_credits(data, SMALL)  # a source's credits: the credits wrap
    page_path = stub_page(data, "cplay", today=True)
    from test_web import DESKTOP, PHONE
    r = {}
    with _server(data) as port, sync_playwright() as p:
        url = f"http://127.0.0.1:{port}/{page_path}#run={SMALL}"
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            for kind, context in (("desktop", DESKTOP), ("phone", PHONE)):
                page = browser.new_page(**context)
                page.goto(url)
                page.wait_for_selector(".r-filters", timeout=30000)
                if kind == "phone":  # the sheet at full height: the corners back in Leaflet's places
                    page.focus(".u-sheet-handle")
                    page.keyboard.press("ArrowUp")  # half (its start) to full
                    page.wait_for_selector(".u-sheet.u-full", timeout=30000)
                r[f"{kind}_corners"] = _corners(page)
                if kind == "desktop":
                    for name, by in (("out", -3), ("in", 3)):
                        page.evaluate(ZOOM_JS, by)
                        r[f"zoom_{name}"] = _corners(page)
                page.locator(".r-filters button", has_text="Length").first.click()
                page.wait_for_selector(".r-editor .r-editor-x", timeout=30000)
                r[f"{kind}_editor"] = page.evaluate(EDITOR_JS)
                r[f"{kind}_sorted"] = page.evaluate(SORTED_JS)
                if kind == "desktop":
                    page.click(".r-dir")
                    page.wait_for_function("() => document.querySelector('.r-col.r-on')?.textContent.includes('smallest')",
                                           timeout=30000)
                    r["ascending"] = page.evaluate(SORTED_JS)
                page.close()
            # a narrow window (the phone layout with its sheet) widened to a desktop's
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.goto(url)
            page.wait_for_selector(".u-sheet", timeout=30000)
            r["narrow"] = _corners(page)
            page.set_viewport_size({"width": 1280, "height": 900})
            page.wait_for_selector(".u-sheet", state="detached", timeout=30000)
            r["widened"] = _corners(page)
            page.close()
        finally:
            browser.close()

    def meet(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    for kind in ("desktop", "phone"):
        editor = r[f"{kind}_editor"]
        assert len(editor["rows"]) == 2, editor  # Length from, Length to
        assert not any(meet(editor["x"], b) for row in editor["rows"] for b in row), (kind, editor)
        (num1, unit1), (num2, unit2) = editor["rows"]
        assert (num1[0], num1[2], unit1[2]) == (num2[0], num2[2], unit2[2]), (kind, editor)  # one column
        count, name, sort = r[f"{kind}_sorted"]
        assert count == 0 and sort == "hmean", r
        assert name.startswith("Mean height") and name.endswith(", sorted largest first"), r
    assert r["phone_editor"]["x"][2] - r["phone_editor"]["x"][0] == 44, r  # a touch screen's × (the kit's close: R2)
    assert r["ascending"][0] == 0 and r["ascending"][1].endswith(", sorted smallest first"), r
    # the credits run under the scale's corner in every one of these layouts: the scale right above them
    for name in ("desktop_corners", "zoom_out", "zoom_in", "phone_corners", "narrow", "widened"):
        found = r[name]
        assert found["under"] and 0 <= found["attribution"][1] - found["scale"][3] <= 10, (name, found)


CANCELLED_SCRIPT = """
const J = %(jobs)s;
const chip = (id) => card("job", id).querySelector(".u-st");
const menuItems = (id) => $$(`.c-card[data-job="${id}"] .c-menu-item`).map((m) => m.textContent.trim());
const item = (id, label) => $$(`.c-card[data-job="${id}"] .c-menu-item`).find((m) => m.textContent.trim() === label);
const openMenu = (id, then) => { card("job", id).querySelector(".c-card-menu").click(); wait(() => menuItems(id).length, then); };
const inside = (root, s) => (root.querySelector(s) || {}).textContent || "";
run({
  home(next) { wait(() => card("job", J.waiting) && card("job", J.running) && card("job", J.failed), () => {
    const of = (id) => ({status: card("job", id).dataset.status, chip: text(`.c-card[data-job="${id}"] .u-st`),
                         chipClass: chip(id).className, meta: text(`.c-card[data-job="${id}"] .c-card-meta`),
                         colour: getComputedStyle(chip(id)).color, background: getComputedStyle(chip(id)).backgroundColor});
    result.cards = {waiting: of(J.waiting), running: of(J.running), failed: of(J.failed)};
    result.gone = [!!card("job", J.removed), !!card("job", J.deleted)];
    next();
  }); },
  failedMenu(next) { openMenu(J.failed, () => {
    result.failedMenu = menuItems(J.failed);
    card("job", J.failed).querySelector(".c-card-menu").click();
    wait(() => !menuItems(J.failed).length, next);
  }); },
  oldAsk(next) { openMenu(J.old, () => {
    item(J.old, "Remove…").click();
    wait(() => $(`.c-card[data-job="${J.old}"] .c-remove-ask`), () => {
      result.oldAsk = text(`.c-card[data-job="${J.old}"] .c-remove-ask span`);
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      wait(() => !$(".c-remove-ask"), next);
    });
  }); },
  othersMenu(next) { openMenu(J.others, () => {  // another user's cancelled search: not this user's to remove
    result.othersMenu = [card("job", J.others).dataset.status, menuItems(J.others)];
    card("job", J.others).querySelector(".c-card-menu").click();
    wait(() => !menuItems(J.others).length, next);
  }); },
  keepIt(next) { openMenu(J.waiting, () => {
    result.waitingMenu = menuItems(J.waiting);
    const remove = item(J.waiting, "Remove…");
    result.itemTag = [remove.tagName, remove.getAttribute("role")];
    remove.focus();
    remove.click();
    const ask = () => $(".c-remove-ask");
    wait(() => ask() && document.activeElement && document.activeElement.closest(".c-remove-ask"), () => {
      result.ask = [text(".c-remove-ask span"), ask().getAttribute("role"), ask().getAttribute("aria-label"),
                    document.activeElement.textContent.trim(), $$(".c-remove-ask button").map((b) => b.textContent.trim())];
      // the panel's own grey, not Delete…'s (the failure's) red
      result.askBackground = [getComputedStyle(ask()).backgroundColor, getComputedStyle(chip(J.failed)).backgroundColor];
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      wait(() => !ask(), () => { result.kept = !!card("job", J.waiting); next(); });
    });
  }); },
  remove(next) { openMenu(J.waiting, () => {
    result.order = $$(".c-cards > .c-card").map((c) => c.dataset.job || c.dataset.run);
    item(J.waiting, "Remove…").click();
    wait(() => $(".c-confirm-remove"), () => {
      $(".c-confirm-remove").click();
      // the card goes, and the focus to the card that took its place (not the page's start)
      wait(() => !card("job", J.waiting) && document.activeElement.closest(".c-card"), () => {
        result.focusAfter = document.activeElement.closest(".c-card").dataset.job;
        fetch("/api/jobs").then((r) => r.json()).then((body) => {
          result.removed = body.jobs.filter((j) => j.removed_at).map((j) => j.id).sort();
          result.runGone = body.jobs.filter((j) => j.run_gone).map((j) => j.id);
          result.left = [!!card("job", J.running), !!card("job", J.failed)];
          next();
        });
      });
    });
  }); },
  // a search started and cancelled in another tab: the page learns of it by its status event alone (no `own`),
  // lists the jobs once more and offers Remove… on it
  fromEvent(next) {
    const headers = {"content-type": "application/json",
                     "x-findaline-token": $("meta[name=findaline-token]").content};
    let listed = 0;  // the page's listings of the jobs from now on
    const pageFetch = window.fetch;
    window.fetch = (url, init) => pageFetch(url, init).then((answer) => {
      if (/\\/api\\/jobs$/.test(String(url)) && !(init && init.method && init.method !== "GET")) listed++;
      return answer;
    });
    fetch("/api/jobs", {method: "POST", headers, body: JSON.stringify(
      {params: {name: "Another tab", radius: 300}, geometry: {type: "Point", coordinates: [14.2, 36.0]}})})
      .then((r) => r.json()).then(({id}) => fetch("/api/jobs/" + id, {method: "DELETE", headers}).then(() => {
        pushEvent({seq: 9000001, job: id, kind: "status", data: {status: "cancelled", title: "Another tab",
                                                                   created: new Date().toISOString()}});
        wait(() => card("job", id) && listed > 0, () => openMenu(id, () => {
          result.fromEvent = menuItems(id);
          next();
        }));
      }));
  },
});
"""

# The admin page is the public site's: the page told its user is an administrator (the server's admin endpoints
# answer the local app with errors, which the page shows; its list of searches is the jobs' list)
ADMIN_STUBS = C_STUBS + """
const meta = document.querySelector("meta[name=findaline-user]") || document.head.appendChild(document.createElement("meta"));
meta.name = "findaline-user";
meta.content = JSON.stringify({name: "Admin", provider: "github", status: "approved", admin: true});
"""

ADMIN_SCRIPT = """
const inside = (root, s) => (root.querySelector(s) || {}).textContent || "";
// a removed search's mark: the status chip's component (.u-st) at the status chip's own size, or null without a mark
const sameChip = (row) => { const mark = row.querySelector(".c-admin-removed .u-st"), status = row.querySelector(".u-st");
  return mark ? getComputedStyle(mark).fontSize === getComputedStyle(status).fontSize : null; };
run({
  admin(next) {
    location.hash = "#admin";
    wait(() => $$(".c-admin-job").length >= 5, () => {
      result.admin = $$(".c-admin-job").map((row) => [inside(row, "b"), inside(row, ".u-st"),
                                                      row.querySelector(".u-st").className, inside(row, ".c-admin-removed"),
                                                      sameChip(row)]);
      next();
    });
  },
});
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shell_c_cancelled_search(tmp_path):
    """Home: a search cancelled while waiting and one cancelled while running show the quiet state "cancelled" (the
    grey of a waiting search, not the failure's colour or warn mark; the word as text), a failed one stays a failure;
    a cancelled card's menu has Edit & run again and Remove… (a button, by keyboard too; not on another user's
    card), which asks first in the panel's grey, not Delete…'s red (the focus on "Keep it", Escape keeps it) and
    removes the card; a removed search and one whose run was deleted (or is gone by hand) show no card;
    the admin page lists them all, the removed ones marked "removed" as text; no CSP violations."""
    import re

    import cache
    from jobs import Jobs
    DATE = r"\d{1,2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2}"  # time.ts when(): "17 Nov 2026, 09:12"
    data = tmp_path / "data"
    (data / "runs").mkdir(parents=True)
    jobs = Jobs(str(data))
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    ids = {name: jobs.add(request, title) for name, title in (
        ("failed", "Failed search"), ("deleted", "Saved search"), ("removed", "Removed search"),
        ("running", "Cancelled while running"), ("waiting", "Cancelled while waiting"))}
    ids["others"] = jobs.add(request, "Another user's search", 7)  # listed to the local app's administrator, not own
    assert jobs.request_cancel(ids["others"])
    ids["old"] = jobs.add(request, "Cancelled two days ago")
    assert jobs.request_cancel(ids["old"])
    with jobs._db() as db:  # started two days ago: the question's words the same
        db.execute("UPDATE jobs SET created = ? WHERE id = ?", (cache.now_iso(ago=2 * 86400), ids["old"]))
    gone = "2026-11-01_100000_Gone_0000000000000001"
    jobs.set(ids["failed"], "failed", error="the server stopped")
    jobs.set(ids["deleted"], "done", run_id=gone)  # its run deleted by hand (no folder): gone, not marked
    assert jobs.request_cancel(ids["removed"]) and jobs.remove(ids["removed"])
    jobs.set(ids["running"], "computing")
    jobs.set(ids["running"], "cancelled", when=("computing",))  # as the worker does after cancel_requested
    assert jobs.request_cancel(ids["waiting"])
    page = stub_page(data, "ccancelled", CANCELLED_SCRIPT % {"jobs": json.dumps(ids)}, today=True)
    admin_page = stub_page(data, "ccancelled-admin", ADMIN_SCRIPT, ADMIN_STUBS, today=True)
    with _server(data) as port:
        r = _edge(port, page + "?ui=c", tmp_path / "edge-cancelled")
        r_admin = _edge(port, admin_page + "?ui=c", tmp_path / "edge-cancelled-admin")
    assert "timeout" not in r and "error" not in r, json.dumps(r)
    assert "timeout" not in r_admin and "error" not in r_admin, json.dumps(r_admin)
    r["admin"] = r_admin["admin"]
    for name in ("waiting", "running"):
        found = r["cards"][name]
        assert found["status"] == "cancelled" and found["chip"] == "Cancelled", r
        assert re.fullmatch(DATE, found["meta"]), r  # the chip says "cancelled" once: under the name the date only
        assert "u-cancelled" in found["chipClass"] and "u-failed" not in found["chipClass"], r
        assert (found["colour"], found["background"]) != (r["cards"]["failed"]["colour"],
                                                         r["cards"]["failed"]["background"]), r
    failed = r["cards"]["failed"]
    assert failed["status"] == "failed" and failed["chip"] == "Failed" and "u-failed" in failed["chipClass"], r
    assert re.fullmatch("the server stopped · " + DATE, failed["meta"]), r
    assert r["gone"] == [False, False], r
    assert r["failedMenu"] == ["Edit & run again"], r
    assert r["othersMenu"] == ["cancelled", ["Edit & run again"]], r  # not own: no Remove…
    assert r["waitingMenu"] == ["Edit & run again", "Remove…"] and r["itemTag"] == ["BUTTON", "menuitem"], r
    # the user's words (2026-11-17); the local app has no daily limit of searches: never "It still counts ..."
    asked = "Remove “{}” from your searches? It was cancelled, so it has no result."
    assert r["ask"] == [asked.format("Cancelled while waiting"), "alertdialog", "Remove the search", "Keep it",
                        ["Remove", "Keep it"]], r
    assert r["oldAsk"] == asked.format("Cancelled two days ago"), r
    assert r["kept"] is True and r["askBackground"][0] != r["askBackground"][1], r
    assert r["removed"] == sorted([ids["waiting"], ids["removed"]]) and r["runGone"] == [ids["deleted"]], r
    order = r["order"]  # the cards before the removal (created in one second: their order is the server's)
    at = order.index(ids["waiting"])
    took = order[at + 1] if at + 1 < len(order) else order[at - 1]
    assert r["left"] == [True, True] and r["focusAfter"] == took, r  # the card that took its place
    assert r["fromEvent"] == ["Edit & run again", "Remove…"], r  # listed again once: own known
    admin = {row[0]: row for row in r["admin"]}
    assert admin["Removed search"][1] == "cancelled" and admin["Removed search"][3] == "removed", r
    assert [row[4] for row in r["admin"] if row[3]] == [True, True, True], r  # the marks: status chips, same size
    assert "u-cancelled" in admin["Removed search"][2] and admin["Cancelled while waiting"][3] == "removed", r
    assert admin["Saved search"][3] == "run deleted" and admin["Failed search"][3] == "", r
    assert admin["Cancelled while running"][3] == "" and "u-cancelled" in admin["Cancelled while running"][2], r
    assert "u-failed" in admin["Failed search"][2], r
    assert r["csp"] == [] and r_admin["csp"] == []


# The open question of a card: its box (buttons included), the visible band of the page between the top bar and the
# bottom bar, and whether the focus is in the question
QUESTION_JS = """(job) => {
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const ask = document.querySelector(`.c-card[data-job="${job}"] .c-remove-ask`);
  return {ask: box(ask), buttons: [...ask.querySelectorAll("button")].map(box),
          top: document.querySelector(".c-top").getBoundingClientRect().bottom,
          bottom: document.querySelector(".u-bnav").getBoundingClientRect().top,
          focused: ask.contains(document.activeElement) ? document.activeElement.textContent.trim() : null};
}"""


@pytest.mark.skipif(not _playwright(), reason="needs Playwright with Chromium and WebKit (group ui)")
@pytest.mark.parametrize("device, engine", [("iPhone 13", "webkit"), ("Pixel 7", "chromium")])
def test_shell_c_remove_question_on_phones(tmp_path, device, engine):
    """On both phones (Playwright's profiles: WebKit's iPhone, Chromium's Pixel) Remove…'s question of a cancelled
    card at the end of a long list opens wholly in view, its buttons (the focused "Keep it" among them) between the
    top bar and the bottom bar, and the card's mini map keeps its size (the question takes a row of its own)."""
    from playwright.sync_api import sync_playwright

    from jobs import Jobs
    data = tmp_path / "data"
    (data / "runs").mkdir(parents=True)
    jobs = Jobs(str(data))
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    for k in range(3):
        jobs.set(jobs.add(request, f"Failed {k}"), "failed", error="the server stopped")
    target = jobs.add(request, "Cancelled")  # a card in the middle of the list
    assert jobs.request_cancel(target)
    for k in range(3, 6):
        jobs.set(jobs.add(request, f"Failed {k}"), "failed", error="the server stopped")
    page_path = stub_page(data, "cphones", today=True)
    with _server(data) as port, sync_playwright() as p:
        kind = getattr(p, engine)
        if not os.path.exists(kind.executable_path):
            pytest.skip(f"Playwright's {engine} is not installed")
        browser = kind.launch()
        try:
            page = browser.new_context(**p.devices[device]).new_page()
            page.goto(f"http://127.0.0.1:{port}/{page_path}?ui=c")
            card = page.locator(f'.c-card[data-job="{target}"]')
            card.wait_for(timeout=30000)
            # the card's foot just above the bottom bar (as a card low on the screen is), its menu and its item
            # pressed where they are (no scrolling by the test)
            page.evaluate("""(job) => { const card = document.querySelector(`.c-card[data-job="${job}"]`);
              const bar = document.querySelector(".u-bnav").getBoundingClientRect().top;
              document.querySelector(".c-main").scrollTop += card.getBoundingClientRect().bottom - (bar - 8);
              card.querySelector(".c-card-menu").click(); }""", target)
            page.wait_for_selector(f'.c-card[data-job="{target}"] .c-menu-item', timeout=30000)
            thumb = card.locator(".c-card-thumb").bounding_box()
            page.evaluate("""(job) => [...document.querySelectorAll(`.c-card[data-job="${job}"] .c-menu-item`)]
              .find((m) => m.textContent.trim() === "Remove…").click()""", target)
            page.wait_for_function("(job) => document.querySelector(`.c-card[data-job=\"${job}\"] .c-remove-ask`)"
                                   "?.contains(document.activeElement)", arg=target, timeout=30000)
            found = page.evaluate(QUESTION_JS, target)
            after = card.locator(".c-card-thumb").bounding_box()
        finally:
            browser.close()
    assert found["focused"] == "Keep it", found
    for left, top, right, bottom in [found["ask"], *found["buttons"]]:
        assert found["top"] <= top and bottom <= found["bottom"], found  # under the top bar, above the bottom bar
    assert (round(after["width"]), round(after["height"])) == (round(thumb["width"]), round(thumb["height"])), \
        (thumb, after)


# What has the focus: the card it is in (its job or run) or the heading's text
FOCUS_JS = """() => { const e = document.activeElement, card = e && e.closest(".c-card");
  return card ? {card: card.dataset.job || card.dataset.run} : {heading: e && e.matches("h1") ? e.textContent : null}; }"""


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_shell_c_public_remove_and_delete(tmp_path, clip_run, monkeypatch):
    """The public site in Playwright's Edge, signed in through a fake GitHub. An administrator's Home lists every
    user's searches: Remove… on their own cancelled card, not on another user's. A user's "Delete…" of a run their
    search made takes the search's card away without a reload, and the focus goes to the card that took its place;
    removing the last card puts the focus on "Your searches". Remove…'s question says "It still counts toward your
    daily limit of searches." only when true: to a user with the site's limits for a search of today, not for one
    two days old, nor to an administrator (no daily limit)."""
    import socket
    import threading

    import uvicorn
    from fastapi import Request
    from fastapi.responses import RedirectResponse
    from playwright.sync_api import sync_playwright

    import accounts as ac
    import cache
    from jobs import Jobs
    from settings import AccountSettings, PublicSettings
    for key, value in ACCOUNTS.items():
        monkeypatch.setenv(key, value)
    account_settings = AccountSettings.load()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    site = f"http://localhost:{port}"
    providers = FakeProviders(site)
    monkeypatch.setitem(ac.CLIENTS["github"].register, "authorize_url", f"{site}/test-provider/authorize")
    data = tmp_path / "data"
    data.mkdir()
    copy_clip(clip_run, data, RUN_A, "A's run")
    a_id, _, _ = session_of(data, account_settings, "a")
    admin_id, _, _ = session_of(data, account_settings, "admin")
    jobs = Jobs(str(data))
    jobs.add_run(RUN_A, a_id, 1)
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    saved = jobs.add(request, "A's saved search", a_id)
    jobs.set(saved, "done", run_id=RUN_A)
    a_cancelled = jobs.add(request, "A's cancelled search", a_id)
    admin_cancelled = jobs.add(request, "Admin's cancelled search", admin_id)
    a_old = jobs.add(request, "A's old cancelled search", a_id)
    assert jobs.request_cancel(a_cancelled) and jobs.request_cancel(admin_cancelled) and jobs.request_cancel(a_old)
    with jobs._db() as db:  # started two days ago: out of the day's window
        db.execute("UPDATE jobs SET created = ? WHERE id = ?", (cache.now_iso(ago=2 * 86400), a_old))

    settings = PublicSettings(public_url=site, trusted_proxy="127.0.0.1", contact="admin@example.org")
    # a daily limit of searches set here: the public site's default has none since 35893807, and Remove…'s note is
    # shown only under one
    from settings import Limits
    limits = Limits.load(True).model_copy(update={"jobs_day_max": 10})
    app = web.create_app(str(data), public=settings, limits=limits, accounts=account_settings,
                         oauth_transport=providers.transport)
    signing_in = [{"id": 11, "login": "a"}]

    @app.get("/test-provider/authorize")
    def authorize(request: Request):  # the provider's page: the user agrees at once
        return RedirectResponse(providers.authorize(str(request.url), signing_in[0]), 302)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    r = {}

    def menu(page, job: str) -> list:
        """A card's menu opened, its items. Returned once the focus is in it: the Popover registers its Escape
        listener in the effect that moves the focus there (after the paint), so an Escape before that is lost and
        the next press of the button closes the menu again (18 of 20 tries, C:\\fal\\ux3-cancelled\\menu_race.py)."""
        page.locator(f'.c-card[data-job="{job}"] .c-card-menu').click()
        items = page.locator(f'.c-card[data-job="{job}"] .c-menu-item')
        items.first.wait_for(timeout=30000)
        page.wait_for_function("(job) => !!document.activeElement?.closest(`.c-card[data-job=\"${job}\"] .r-pop`)",
                               arg=job, timeout=30000)
        return [t.strip() for t in items.all_text_contents()]

    def close_menu(page, job: str):
        page.keyboard.press("Escape")
        page.locator(f'.c-card[data-job="{job}"] .c-menu-item').first.wait_for(state="detached", timeout=30000)

    def asked(page, job: str, remove: bool = False) -> str:
        """Remove…'s question of a card (its text), then kept ("Keep it") or confirmed."""
        menu(page, job)
        page.get_by_role("menuitem", name="Remove…").click()
        ask = page.locator(f'.c-card[data-job="{job}"] .c-remove-ask')
        text = ask.locator("span").first.text_content()
        if remove:
            page.locator(f'.c-card[data-job="{job}"] .c-confirm-remove').click()
            page.locator(f'.c-card[data-job="{job}"]').wait_for(state="detached", timeout=30000)
        else:
            ask.get_by_role("button", name="Keep it").click()
            ask.wait_for(state="detached", timeout=30000)
        return text

    try:
        deadline = time.monotonic() + 30  # a port taken between the bind's close and uvicorn's: fail, not hang
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started, "the public site did not start"
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            try:
                def signed_in(who: dict):
                    signing_in[0] = who
                    context = browser.new_context(viewport={"width": 1280, "height": 800})
                    context.add_init_script(C_STUBS)
                    page = context.new_page()
                    page.goto(f"{site}/login/github?next=" + "/%3Fui%3Dc")
                    page.wait_for_selector(".c-cards", timeout=30000)
                    page.wait_for_selector(".c-usage", timeout=30000)  # the usage loaded: who has a daily limit
                    if page.locator("dialog.n-beta[open]").count():  # the beta notice after a sign-in: closed
                        page.keyboard.press("Escape")
                        page.wait_for_function("() => !document.querySelector('dialog.n-beta[open]')", timeout=30000)
                    return context, page

                context, page = signed_in({"id": 1, "login": "admin"})
                page.wait_for_selector(f'.c-card[data-job="{a_cancelled}"]', timeout=30000)
                r["admin_theirs"] = menu(page, a_cancelled)
                close_menu(page, a_cancelled)
                r["admin_own"] = menu(page, admin_cancelled)
                close_menu(page, admin_cancelled)
                r["admin_ask"] = asked(page, admin_cancelled)  # an administrator has no daily limit
                context.close()

                context, page = signed_in({"id": 11, "login": "a"})
                saved_card = page.locator(f'.c-card[data-job="{saved}"]')
                saved_card.wait_for(timeout=30000)
                r["a_ask"] = asked(page, a_cancelled)  # a user with the site's limits, a search of today
                r["a_old_ask"] = asked(page, a_old, remove=True)  # two days old: it no longer counts
                r["cards"] = page.eval_on_selector_all(".c-cards > .c-card", "(cs) => cs.map((c) => c.dataset.job)")
                menu(page, saved)
                page.get_by_role("menuitem", name="Delete…").click()
                page.locator(".c-confirm-delete").click()
                saved_card.wait_for(state="detached", timeout=30000)  # no reload: the job's card goes with its run
                page.wait_for_function("() => document.activeElement && document.activeElement !== document.body",
                                       timeout=30000)
                r["after_delete"] = [page.evaluate(FOCUS_JS), page.url]
                menu(page, a_cancelled)
                page.get_by_role("menuitem", name="Remove…").click()
                page.locator(".c-confirm-remove").click()
                page.locator(".c-card").first.wait_for(state="detached", timeout=30000)
                page.wait_for_function("() => document.activeElement && document.activeElement !== document.body",
                                       timeout=30000)
                r["after_remove"] = page.evaluate(FOCUS_JS)
                context.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
    assert "Remove…" not in r["admin_theirs"] and "Edit & run again" in r["admin_theirs"], r
    assert "Remove…" in r["admin_own"], r
    # "It still counts ..." only when true: a daily limit and a search of the day's window (the user's words)
    short = "Remove “{}” from your searches? It was cancelled, so it has no result."
    assert r["a_ask"] == short.format("A's cancelled search") + " It still counts toward your daily limit of searches.", r
    assert r["a_old_ask"] == short.format("A's old cancelled search"), r
    assert r["admin_ask"] == short.format("Admin's cancelled search"), r
    assert sorted(r["cards"]) == sorted([saved, a_cancelled]), r
    assert r["after_delete"][0] == {"card": a_cancelled} and r["after_delete"][1].endswith("/?ui=c"), r
    assert r["after_remove"] == {"heading": "Your searches"}, r
    assert not (data / "runs" / RUN_A).exists() and jobs.get(saved)["status"] == "done"


# The admin page's checkbox rows: per row with a checkbox, the label's box, its words' box, the box of every other
# control of its tools' row, and whether the label holds its input (the row is the input's target only then)
ADMIN_ROWS_JS = """() => [...document.querySelectorAll('.c-admin-row .c-check')].map((l) => {
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const range = document.createRange(); range.selectNodeContents(l);
  return {name: l.closest('.c-admin-row').querySelector('.c-admin-head b').textContent, label: box(l),
          words: ((w) => [w.left, w.top, w.right, w.bottom])([...range.getClientRects()].pop()), holds: !!l.querySelector('input[type=checkbox]'),
          pad: parseFloat(getComputedStyle(l).paddingTop) || 0,
          checked: l.querySelector('input').checked,
          others: [...l.parentElement.children].filter((c) => c !== l).map((c) => [c.textContent.trim(), ...box(c)])}; })"""
# The focused element's text (a button's words)
FOCUS_TEXT_JS = "() => document.activeElement?.textContent?.trim()"
# Waits (at most 5 s) until the focus is on a button with these words: the focus moves in an effect after the paint
FOCUS_ON_JS = "(words) => document.activeElement?.textContent?.trim() === words"


def focused(page, words: str) -> str:
    """The focused element's words once they are `words` (at most 5 s), or whatever has the focus then."""
    try:
        page.wait_for_function(FOCUS_ON_JS, arg=words, timeout=5000)
    except Exception:
        pass
    return page.evaluate(FOCUS_TEXT_JS)[:40]


# An icon's look as drawn: its box, its viewBox and path, and the computed fill, stroke and stroke width
ICON_JS = """(svg) => { const s = getComputedStyle(svg), r = svg.getBoundingClientRect();
  return {w: r.width, h: r.height, viewBox: svg.getAttribute('viewBox'), d: svg.querySelector('path').getAttribute('d'),
          fill: s.fill, strokeWidth: s.strokeWidth, cls: svg.getAttribute('class'),
          sameColour: s.stroke === getComputedStyle(svg.parentElement).color}; }"""


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_admin_block_asks_and_checkbox_apart(tmp_path, clip_run, monkeypatch):
    """The admin page on the public site in Playwright's Edge (step 3c, group D's fix round; the user's "Both",
    2026-11-19). On a touch screen each checkbox ("Without limits", the Runs row's "Demo") stands on a line of its own
    under its row's buttons, and a finger's tap beside it (6 px above and under its line, the line's end) presses no
    button: no user's status or sessions change, no question opens, the page stays; a tap on its words ticks it. With
    a mouse it stays in its row. "Block…" and "Unblock…" ask first: "Keep" leaves the user as they were, the second
    press acts; while a question is open its row shows only its two buttons, the focus is on "Keep", and "Keep" or
    Escape puts it back on the button that asked (a report's "Delete…" alike). The sign-in page's "Open map" draws
    the arrow the kit's "next" icon draws (the Runs row's "Open")."""
    import socket
    import threading

    import uvicorn
    from fastapi import Request
    from fastapi.responses import RedirectResponse
    from playwright.sync_api import sync_playwright

    import accounts as ac
    from jobs import Jobs
    from settings import AccountSettings, PublicSettings
    for key, value in ACCOUNTS.items():
        monkeypatch.setenv(key, value)
    account_settings = AccountSettings.load()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    site = f"http://localhost:{port}"
    providers = FakeProviders(site)
    monkeypatch.setitem(ac.CLIENTS["github"].register, "authorize_url", f"{site}/test-provider/authorize")
    data = tmp_path / "data"
    data.mkdir()
    copy_clip(clip_run, data, RUN_A, "A's run")
    users = ac.Accounts(str(data), account_settings)
    made = {}
    for subject, name, status, session in (("41", "pending one", "pending", True), ("42", "approved one", "approved", True),
                                           ("43", "blocked one", "blocked", False), ("44", "quiet one", "approved", False)):
        user = users.sign_in("github", subject, name)
        users.set_status(user.id, status)
        if session:
            users.new_session(user.id)
        made[name] = user.id
    jobs = Jobs(str(data))
    jobs.add_run(RUN_A, None, 1)
    jobs.set_visibility(RUN_A, "demo")
    jobs.add_report(made["pending one"], "water", "The lake is too high.", {})

    def state() -> dict:  # every user's status and sessions, by id
        return {u["id"]: (u["status"], u["sessions"]) for u in users.listing()}

    settings = PublicSettings(public_url=site, trusted_proxy="127.0.0.1", contact="admin@example.org")
    app = web.create_app(str(data), public=settings, accounts=account_settings, oauth_transport=providers.transport)

    @app.get("/test-provider/authorize")
    def authorize(request: Request):  # the provider's page: the administrator agrees at once
        return RedirectResponse(providers.authorize(str(request.url), {"id": 1, "login": "admin"}), 302)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    r = {"beside": [], "words": [], "pad": []}
    try:
        deadline = time.monotonic() + 30
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started, "the public site did not start"
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            try:
                def admin_page(**options):
                    context = browser.new_context(**options)
                    context.add_init_script(C_STUBS)
                    page = context.new_page()
                    page.goto(f"{site}/login/github?next=" + "/%3Fui%3Dc")
                    page.wait_for_selector(".c-cards, .c-empty", timeout=30000)
                    if page.locator("dialog.n-beta[open]").count():
                        page.keyboard.press("Escape")
                        page.wait_for_function("() => !document.querySelector('dialog.n-beta[open]')", timeout=30000)
                    page.evaluate("location.hash = '#admin'")
                    page.wait_for_function("() => document.querySelectorAll('.c-admin-row .c-check').length >= 5",
                                           timeout=30000)
                    return context, page

                # a phone: the checkbox on its own line, taps beside it press nothing
                context, page = admin_page(viewport={"width": 390, "height": 664}, device_scale_factor=3,
                                           is_mobile=True, has_touch=True)
                rows = page.evaluate(ADMIN_ROWS_JS)
                r["phone_rows"] = rows
                for i, row in enumerate(rows):
                    page.evaluate(f"document.querySelectorAll('.c-admin-row .c-check')[{i}].scrollIntoView({{block: 'center'}})")
                    row = page.evaluate(ADMIN_ROWS_JS)[i]
                    left, top, right, bottom = row["label"]
                    x = (row["words"][0] + row["words"][2]) / 2
                    line = top + row["pad"]  # the line's top as drawn: the target reaches higher, up to the buttons
                    buttons = (row["others"][-1][2] + row["others"][-1][4]) / 2  # the buttons' middle
                    for where, point in (("above", (x, line - 6)), ("under", (x, bottom + 6)),
                                         ("end", (right - 4, (line + bottom) / 2)), ("right of buttons", (right - 4, buttons))):
                        before = state()
                        page.touchscreen.tap(*point)
                        page.wait_for_timeout(700)
                        asked = page.locator(".c-user-block, .c-user-unblock").count()
                        stayed = page.url.endswith("#admin")
                        ticked = stayed and page.evaluate(ADMIN_ROWS_JS)[i]["checked"] != row["checked"]
                        r["beside"].append([row["name"], where, state() == before, asked, stayed, ticked])
                        if ticked:  # put back (the line's end is the label's: it ticks)
                            page.evaluate(f"document.querySelectorAll('.c-admin-row .c-check input')[{i}].click()")
                            page.wait_for_function(f"() => document.querySelectorAll('.c-admin-row .c-check input')[{i}]"
                                                   f".checked === {str(row['checked']).lower()}", timeout=30000)
                            page.wait_for_timeout(700)
                        if asked:
                            page.get_by_role("button", name="Keep").click()
                        if not page.url.endswith("#admin"):
                            page.evaluate("location.hash = '#admin'")
                            page.wait_for_function("() => document.querySelectorAll('.c-admin-row .c-check').length >= 5")
                # a tap on the words of the quiet user's "Without limits" ticks it (and again: unticks)
                quiet = next(i for i, row in enumerate(rows) if row["name"] == "quiet one")
                for _ in range(2):
                    page.evaluate(f"document.querySelectorAll('.c-admin-row .c-check')[{quiet}].scrollIntoView({{block: 'center'}})")
                    words = page.evaluate(ADMIN_ROWS_JS)[quiet]["words"]
                    page.touchscreen.tap((words[0] + words[2]) / 2, (words[1] + words[3]) / 2)
                    page.wait_for_timeout(700)
                    r["words"].append(next(u["unlimited"] for u in users.listing() if u["id"] == made["quiet one"]))
                # Block's question open: a tap 8 px after "Keep" and 8 px before "Block them" lands on the pad around
                # them (no request, the question stays open), not on a button by the touch adjustment
                approved = page.locator(".c-admin-row", has_text="approved one")
                approved.get_by_role("button", name="Block…").scroll_into_view_if_needed()
                approved.get_by_role("button", name="Block…").tap()
                focused(page, "Keep")
                act, keep = approved.locator(".c-user-block").bounding_box(), approved.locator(".c-ask-keep").bounding_box()
                for where, point in (("after Keep", (keep["x"] + keep["width"] + 8, keep["y"] + keep["height"] / 2)),
                                     ("before the act", (act["x"] - 8, act["y"] + act["height"] / 2))):
                    before = state()
                    page.touchscreen.tap(*point)
                    page.wait_for_timeout(700)
                    r["pad"].append([where, state() == before, page.locator(".c-ask").count()])
                context.close()

                # a desktop: the checkbox in its row; Block… and Unblock… ask first
                context, page = admin_page(viewport={"width": 1280, "height": 800})
                r["desk_rows"] = page.evaluate(ADMIN_ROWS_JS)
                approved = page.locator(".c-admin-row", has_text="approved one")
                approved.get_by_role("button", name="Block…").click()
                r["asked"] = approved.locator(".c-user-block").text_content()
                r["after_ask"] = state()[made["approved one"]]
                r["ask_row"] = [approved.locator(".c-admin-tools button").all_text_contents(),
                                approved.locator(".c-admin-tools .c-check").count(), focused(page, "Keep")]
                approved.get_by_role("button", name="Keep").click()
                approved.get_by_role("button", name="Block…").wait_for(timeout=30000)
                r["after_keep"] = state()[made["approved one"]]
                r["focus_keep"] = focused(page, "Block…")
                approved.get_by_role("button", name="Block…").click()
                r["focus_open"] = focused(page, "Keep")  # the question took the focus: Escape reaches it
                page.keyboard.press("Escape")  # as "Keep"
                approved.get_by_role("button", name="Block…").wait_for(timeout=30000)
                r["after_escape"] = [state()[made["approved one"]], focused(page, "Block…")]
                report = page.locator(".c-report")
                report.get_by_role("button", name="Delete…").click()
                r["delete_row"] = [report.locator(".c-admin-tools button").all_text_contents(), focused(page, "Keep")]
                page.keyboard.press("Escape")
                report.get_by_role("button", name="Delete…").wait_for(timeout=30000)
                r["delete_escape"] = [report.count(), focused(page, "Delete…")]
                approved.get_by_role("button", name="Block…").click()
                approved.locator(".c-user-block").click()
                page.wait_for_function("() => [...document.querySelectorAll('.c-admin-row')].some((row) => "
                                       "row.textContent.includes('approved one') && row.textContent.includes('Unblock…'))",
                                       timeout=30000)
                r["blocked"] = state()[made["approved one"]]
                blocked = page.locator(".c-admin-row", has_text="blocked one")
                blocked.get_by_role("button", name="Unblock…").click()
                r["unblock_asked"] = blocked.locator(".c-user-unblock").text_content()
                blocked.get_by_role("button", name="Keep").click()
                r["unblock_keep"] = state()[made["blocked one"]]
                blocked.get_by_role("button", name="Unblock…").click()
                blocked.locator(".c-user-unblock").click()
                page.wait_for_function("() => [...document.querySelectorAll('.c-admin-row')].some((row) => "
                                       "row.textContent.includes('blocked one') && row.textContent.includes('Block…'))",
                                       timeout=30000)
                r["unblocked"] = state()[made["blocked one"]]
                r["kit_icon"] = page.locator(".c-admin-row", has_text="A's run").locator("a.u-btn svg").evaluate(ICON_JS)
                context.close()

                # the sign-in page, a visitor: the example card's arrow
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                page = context.new_page()
                page.goto(f"{site}/")
                r["card_icon"] = page.locator(".p-open svg").evaluate(ICON_JS)
                r["card_text"] = page.locator(".p-open").text_content()
                context.close()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
    assert len(r["phone_rows"]) == 5 and all(row["holds"] for row in r["phone_rows"] + r["desk_rows"]), r
    for row in r["phone_rows"]:  # its own line, under every other control of its row
        assert all(row["label"][1] >= other[4] for other in row["others"]), row
    assert all(beside[2:5] == [True, 0, True] for beside in r["beside"]), r["beside"]
    assert all(beside[5] for beside in r["beside"] if beside[1] == "end"), r["beside"]  # the line is the label's
    assert r["words"] == [True, False], r
    assert r["pad"] == [["after Keep", True, 1], ["before the act", True, 1]], r["pad"]
    for row in r["desk_rows"]:  # a mouse: in the row, beside its buttons
        assert any(other[2] <= row["label"][1] + 24 and row["label"][3] >= other[2] for other in row["others"]), row
    assert r["asked"] == "Block them" and r["after_ask"] == r["after_keep"] == ("approved", 1), r
    # while it asks the row holds only the question; the focus on "Keep", back on "Block…" after Keep or Escape
    assert r["ask_row"] == [["Block them", "Keep"], 0, "Keep"], r
    assert r["focus_keep"] == "Block…" and r["focus_open"] == "Keep" and r["after_escape"] == [("approved", 1), "Block…"], r
    assert r["delete_row"] == [["Delete it", "Keep"], "Keep"] and r["delete_escape"] == [1, "Delete…"], r
    assert r["blocked"][0] == "blocked", r
    assert r["unblock_asked"] == "Unblock them" and r["unblock_keep"] == ("blocked", 0) and r["unblocked"][0] == "approved", r
    kit, card = r["kit_icon"], r["card_icon"]
    assert r["card_text"] == "Open map", r
    assert (card["cls"], card["viewBox"], card["d"], card["fill"], card["strokeWidth"]) == \
        (kit["cls"], kit["viewBox"], kit["d"], kit["fill"], kit["strokeWidth"]) and card["sameColour"], r
    assert (card["w"], card["h"]) == (16, 16) and card["fill"] == "none", r


# The phone's sheet: the head's shadow and the boxes of the head and the body
SHEET_JS = """() => { const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const head = document.querySelector('.u-sheet .u-sheet-head'), body = document.querySelector('.u-sheet .u-sheet-body');
  return {shadow: getComputedStyle(head).boxShadow, head: box(head), body: box(body), top: body.scrollTop}; }"""
# The result's profile card: every leaf of its bar and readout whose text is wider than its box, the chart's height,
# and the boxes of the card, the scale and the credits
CARD_JS = """() => { const card = document.querySelector('.r-card'), box = (e) => { const r = e.getBoundingClientRect();
  return [r.left, r.top, r.right, r.bottom]; };
  const cut = [...card.querySelectorAll('.r-dock-bar *, .fal-profile-readout')]
    .filter((e) => e.children.length === 0 && !e.closest('.u-sr') && e.textContent.trim() && e.getClientRects().length
                   && e.scrollWidth > e.clientWidth + 1)  // .u-sr: for screen readers only, 1 px by design
    .map((e) => [e.className, e.textContent.trim()]);
  const m = document.querySelector('.leaflet-container');
  return {cut, chart: Math.round(card.querySelector('.fal-profile-chart').getBoundingClientRect().height), card: box(card),
          scale: box(m.querySelector('.leaflet-control-scale')), credits: box(m.querySelector('.leaflet-control-attribution')),
          facts: card.querySelector('.r-facts')?.textContent}; }"""


# The card under a moving cursor: for each place along the chart (a share of its width) the boxes of the card, its
# chart and its readout, and any leaf of its bar or readout cut short; two frames after each move
STEADY_JS = """async () => { const card = document.querySelector('.r-card'), hover = card.querySelector('.fal-hover');
  const frame = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const box = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); };
  const out = [];
  for (const at of [null, 0.02, 0.1, 0.25, 0.4, 0.6, 0.8, 0.95]) {
    const r = hover.getBoundingClientRect();
    hover.dispatchEvent(at === null ? new MouseEvent('mouseleave', {bubbles: true})
      : new MouseEvent('mousemove', {clientX: r.left + r.width * at, clientY: r.top + 5, bubbles: true}));
    await frame();
    const cut = [...card.querySelectorAll('.r-dock-bar *, .fal-profile-readout *')]
      .filter((e) => e.children.length === 0 && !e.closest('.u-sr') && e.textContent.trim() && e.getClientRects().length
                     && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent.trim());
    const readout = card.querySelector('.fal-profile-readout'), text = readout.querySelector('.fal-readout-text') || readout;
    out.push({at, card: box(card), chart: box(card.querySelector('.fal-profile-chart')), readout: box(readout),
              inside: text.getBoundingClientRect().bottom <= readout.getBoundingClientRect().bottom + 1, cut,
              text: text.textContent.slice(0, 40)});
  }
  hover.dispatchEvent(new MouseEvent('mouseleave', {bubbles: true}));
  return out; }"""


@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason="needs Microsoft Edge and Playwright (group ui)")
def test_shell_c_sheet_shadow_and_card_text(data, tmp_path):
    """The user's choices "6 b" and "8 b" (report defects 6 and 8) in Playwright's Edge. On a touch phone the sheet's
    head carries a shadow once its body is scrolled and none at the top, and neither box moves. On a desktop the
    profile card's bar and readout show their whole text (the facts on a row of their own, the readout wrapping),
    with the summary and with the long readout under the cursor, for the first line and the longest spot's; the chart
    keeps at least 120 px; the scale and the credits stay clear of the card (useCornersAboveCard); the card, its chart
    and its readout keep their boxes while the cursor moves over the chart, at the default width and at the card's
    narrowest and lowest (code review 3 F1: the readout grew a line and the chart jumped under the pointer)."""
    import urllib.parse
    from playwright.sync_api import sync_playwright
    from test_web import PHONE
    add_credits(data, SMALL)
    page_path = stub_page(data, "csheet", today=True)
    line = urllib.parse.quote(first_line(data, SMALL), safe="")
    r = {}
    with _server(data) as port, sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(**PHONE)
            page.goto(f"http://127.0.0.1:{port}/{page_path}#run={SMALL}&line={line}")
            # the head of the address's line (its title), not the run's summary, which the head shows for a render
            # or two before the line is selected (32 px against the line's 52: a read then failed under load)
            page.wait_for_selector(".u-sheet .u-sheet-head .r-dtitle", timeout=30000)
            r["top"] = page.evaluate(SHEET_JS)
            page.evaluate("() => { document.querySelector('.u-sheet .u-sheet-body').scrollTop = 120; }")
            page.wait_for_function("() => getComputedStyle(document.querySelector('.u-sheet .u-sheet-head')).boxShadow !== 'none'",
                                   timeout=30000)
            r["scrolled"] = page.evaluate(SHEET_JS)
            page.evaluate("() => { document.querySelector('.u-sheet .u-sheet-body').scrollTop = 0; }")
            page.wait_for_function("() => getComputedStyle(document.querySelector('.u-sheet .u-sheet-head')).boxShadow === 'none'",
                                   timeout=30000)
            r["back"] = page.evaluate(SHEET_JS)
            page.close()
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.goto(f"http://127.0.0.1:{port}/{page_path}#run={SMALL}")
            page.wait_for_selector(".r-rows .r-spot > .r-row", timeout=30000)
            for which in ("first", "longest"):
                if which == "longest":  # the list by length, longest first; its first spot
                    page.locator(".r-head .r-col", has_text="Length").click()
                    page.wait_for_function("() => document.querySelector('.r-sort').value === 'len'", timeout=30000)
                    if "smallest" in page.locator(".r-col.r-on").text_content():
                        page.click(".r-dir")
                page.click(".r-rows .r-spot:first-child > .r-row")
                page.wait_for_selector(".r-card .fal-profile-chart svg", timeout=30000)
                page.wait_for_function("() => /FABDEM/.test(document.querySelector('.leaflet-control-attribution').textContent)",
                                       timeout=30000)
                r[f"{which}_summary"] = page.evaluate(CARD_JS)
                page.evaluate("""() => { const h = document.querySelector('.r-card .fal-hover'), b = h.getBoundingClientRect();
                    h.dispatchEvent(new MouseEvent('mousemove', {clientX: b.left + b.width * 0.4, clientY: b.top + 5, bubbles: true})); }""")
                page.wait_for_function("() => / m from A1;?/.test(document.querySelector('.r-card .fal-profile-readout').textContent)",
                                       timeout=30000)
                r[f"{which}_cursor"] = page.evaluate(CARD_JS)
                page.evaluate("() => document.querySelector('.r-card .fal-hover').dispatchEvent(new MouseEvent('mouseleave', {bubbles: true}))")
            # the longest spot's card under a moving cursor at the default width, then at its narrowest and lowest
            r["steady_default"] = page.evaluate(STEADY_JS)
            for edge in (".r-card .r-card-l", ".r-card .r-card-top"):
                page.focus(edge)
                page.keyboard.press("Home")
            page.wait_for_function(f"() => document.querySelector('.r-card').getBoundingClientRect().width < "
                                   f"{r['steady_default'][0]['card'][2] - r['steady_default'][0]['card'][0] - 50}", timeout=30000)
            r["steady_narrow"] = page.evaluate(STEADY_JS)
            page.close()
        finally:
            browser.close()
    print({k: (v.get("chart"), v.get("cut"), v.get("shadow")) if isinstance(v, dict) else v for k, v in r.items()})
    assert r["top"]["shadow"] == "none" and r["back"]["shadow"] == "none" and r["scrolled"]["shadow"] != "none", r
    assert r["scrolled"]["top"] > 0 and r["top"]["head"] == r["scrolled"]["head"] == r["back"]["head"], r
    assert r["top"]["body"] == r["scrolled"]["body"] == r["back"]["body"], r

    def meet(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    assert r["first_summary"]["facts"] != r["longest_summary"]["facts"], r  # two lines
    # the card, its chart and its readout keep their boxes while the cursor moves, at the default width and the
    # narrowest; the readout's text stays inside its box and nothing is cut
    for name in ("steady_default", "steady_narrow"):
        states = r[name]
        assert len({(tuple(s["card"]), tuple(s["chart"]), tuple(s["readout"])) for s in states}) == 1, (name, states)
        assert all(s["inside"] and s["cut"] == [] for s in states), (name, states)
        assert any(" from A1" in s["text"] for s in states), (name, states)  # the cursor's readouts were shown
    narrow, wide = r["steady_narrow"][0]["card"], r["steady_default"][0]["card"]
    assert narrow[2] - narrow[0] < wide[2] - wide[0] - 50, (narrow, wide)
    for name in ("first_summary", "first_cursor", "longest_summary", "longest_cursor"):
        found = r[name]
        assert found["cut"] == [] and found["chart"] >= 120, (name, found)
        assert not meet(found["card"], found["scale"]) and not meet(found["card"], found["credits"]), (name, found)
