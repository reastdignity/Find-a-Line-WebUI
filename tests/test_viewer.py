"""The viewer (viewer/src, TypeScript) against Python: the sag estimator and the
grouping must give the same results, and viewer/dist must be built from the sources.

Needs Node and `npm install` in viewer/; skipped without them.
"""

import json
import math
import os
import random
import re
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWER = os.path.join(REPO, "viewer")
sys.path.insert(0, REPO)
import helpers  # noqa: E402
import mapping  # noqa: E402
import sag  # noqa: E402
import web  # noqa: E402

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not os.path.isdir(os.path.join(VIEWER, "node_modules", "esbuild")),
    reason="needs Node and `npm install` in viewer/")


# The modules whose units read made-up rows (data.js's, lines.js's): bundled with the tests' rows reader
# (viewer/test/rows.ts: toLine, lineColumns, runData; the page reads a run from its store alone since store wave 4)
ROW_ENTRIES = {"types": "test/types_rows.ts", "result/model": "test/model_rows.ts"}


def run_ts(tmp_path, module: str, script: str, bundles=None):
    """Bundle viewer/src/<module>.ts for Node and run script with it as `m`; returns its JSON output.
    bundles: more modules bundled beside it ({name: module}: <tmp_path>/<name>.cjs)."""
    bundle = tmp_path / f"{module}.cjs"
    for name, source in [(module, module), *(bundles or {}).items()]:
        out = tmp_path / f"{name}.cjs"
        entry = ROW_ENTRIES.get(source, f"src/{source}.ts")
        subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: ['{entry}'], bundle: true, "
                                      f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(out))}}})"],
                       cwd=VIEWER, check=True)
    path = tmp_path / f"{module}-test.cjs"
    path.write_text(f"const m = require({json.dumps(str(bundle))});\n{script}", encoding="utf-8")
    result = subprocess.run(["node", str(path)], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


CASES = [(30, 0), (100, 0), (300, -40), (1000, 0), (100, 100)]


def test_sag_matches_python(tmp_path):
    rig = sag.Rigging()
    rigging = {"pretension": rig.pretension, "stretch": rig.stretch, "webbing_weight": rig.webbing_weight,
               "athlete_mass": rig.athlete_mass, "fall_zone": rig.fall_zone}
    found = run_ts(tmp_path, "sag", f"""
const out = {json.dumps(CASES)}.map(([span, dh]) => {{
  const e = m.estimate(span, dh, {json.dumps(rigging)});
  return {{L0: e.L0, sag: e.sag, unloaded: e.unloaded, athlete: e.athlete(span * 0.3).sag}};
}});
console.log(JSON.stringify(out));""")
    for (span, dh), ts in zip(CASES, found):
        L0, _ = sag.unstretched(span, dh, rig)
        _, envelope = sag.envelope(span, dh, rig)
        athlete = sag.loaded(span, dh, rig, span * 0.3, L0)["sag"]
        assert ts["L0"] == pytest.approx(L0, abs=1e-6)
        assert ts["sag"] == pytest.approx(envelope.tolist(), abs=1e-6)
        unloaded = [v for p in sag.unloaded_curve(span, dh, rig) for v in p]
        assert [v for p in ts["unloaded"] for v in p] == pytest.approx(unloaded, abs=1e-6)
        assert ts["athlete"] == pytest.approx(athlete, abs=1e-6)


@pytest.mark.parametrize("tied", [False, True], ids=["values", "ties"])
def test_grouping_matches_python(tmp_path, tied):
    """groupLines and mapping.group_lines give the same groups for lines in the same order. With ties
    (clearance and length from a few values, as an end zone with A-frames makes them, the lines in
    search._fixed_order's order: the order a run's data.js hands the browser) too: lines that rank the
    same keep their order in both."""
    random.seed(1)
    results = []
    for _ in range(2000):  # clusters of similar lines, some over trees
        x, y = random.choice([(0, 0), (30, 5), (500, 500), (-40, 70)])
        x1, y1 = x + random.uniform(-25, 25), y + random.uniform(-25, 25)
        length, clearance = round(random.uniform(80, 130), 1), round(random.uniform(0, 20), 2)
        if tied:
            length, clearance = random.choice([90.0, 100.5, 120.0]), random.choice([0.5, 1.25, 2.0])
        results.append({"a1_xy": (x1, y1), "a2_xy": (x1 + 100 + random.uniform(-25, 25), y1 + random.uniform(-25, 25)),
                        "length": length, "clearance": clearance, "over_obstacles": random.random() < 0.3,
                        "height_max": random.choice([10.0, 20.0, round(random.uniform(5, 60), 2)])})
    if tied:  # search._fixed_order: best clearance, longest, then the anchors (northing down, easting up)
        results.sort(key=lambda r: (-r["clearance"], -r["length"], -r["a1_xy"][1], r["a1_xy"][0], -r["a2_xy"][1],
                                    r["a2_xy"][0]))
    lines = [{"x1": r["a1_xy"][0], "y1": r["a1_xy"][1], "x2": r["a2_xy"][0], "y2": r["a2_xy"][1],
              "len": r["length"], "clr": r["clearance"], "over": r["over_obstacles"], "hmax": r["height_max"], "k": k}
             for k, r in enumerate(results)]
    for distance, by in ((20, "clearance"), (7, "longest"), (15, "height")):
        groups = mapping.group_lines(helpers.LineTable.from_rows(results), distance, by)
        python = [[int(rep)] + groups.of(g).tolist() for g, rep in enumerate(groups.rep)]
        ts = run_ts(tmp_path, "grouping", f"""
const lines = {json.dumps(lines)};
console.log(JSON.stringify(m.groupLines(lines, {distance}, {json.dumps(by)})
  .map((g) => [g.rep.k].concat(g.members.map((x) => x.k)))));""")
        assert ts == python


AREA_SPECS = os.path.join(REPO, "tests", "osm_area_specs.json")
READ_SPEC = """const read = (s) => s === null ? null : "name" in s ? {name: s.name}
  : {osm_type: s.ref.osmType, osm_id: s.ref.osmId, label: s.label};
const relation = (osmId) => ({osmType: "relation", osmId});"""


def test_area_specs_match_python(tmp_path):
    """The page's reader of an area spec (app/request.ts areaSpec) and osm.area_spec read every case of
    tests/osm_area_specs.json alike (a name or one object by its type and id: the user's choice of 2026-12-13, "The
    object's OSM id"). A pick's request (objectSpec) keeps its type and id whole and shortens a long label to
    params.MAX_AREA_TEXT code points (AREA_TEXT_MAX), so the server takes it and reads the same object back; a
    request of before (a name, a box) is built and read back byte for byte as before; "Search again" (fromRequest)
    puts a pick's label into the field and keeps its id, so the request comes back the same."""
    import osm
    import params as pm
    from settings import Limits
    cases = json.load(open(AREA_SPECS, encoding="utf-8"))["cases"]
    long = "Ħal Far 𝔸, " * 30
    found = run_ts(tmp_path, "app/request", READ_SPEC + f"""
const cases = {json.dumps(cases)};
const again = (params) => m.buildRequest(m.fromRequest({{params, geometry: null}}, {{}}), {{}}, null, null).params;
const shown = (params) => {{ const p = m.fromRequest({{params, geometry: null}}, {{}});
  return [p.osmName, p.osmRef ?? null, p.within, p.withinRef ?? null]; }};
console.log(JSON.stringify({{
  specs: cases.map(([text]) => read(m.areaSpec(text))), max: m.AREA_TEXT_MAX,
  built: [m.objectSpec(relation(7118334), " Malta "), m.objectSpec(relation(7118334), {json.dumps(long)}),
          m.objectSpec({{osmType: "way", osmId: 5}}, "  ")],
  values: [m.areaValue(" Gozo "), m.areaValue("Malta", relation(7118334)), m.withinValue("Gozo"),
           m.withinValue("36,14,37,15"), m.withinValue("osm: Gozo"), m.withinValue("Malta", relation(365307))],
  refs: [m.refOf({{osm_type: "relation", osm_id: 7118334}}), m.refOf({{osm_type: "relation"}}),
         m.refOf({{osm_type: "area", osm_id: 5}}), m.refOf({{osm_type: "node", osm_id: 1e16}}),
         m.refOf({{osm_type: "way", osm_id: 2.5}})],
  same: [m.sameRef(relation(1), relation(1)), m.sameRef(relation(1), relation(2)), m.sameRef(null, undefined),
         m.sameRef(relation(1), null)],
  again: [again({{area: "osm:relation/7118334:Malta"}}), again({{area: "osm:relation/7118334"}}),
          again({{area: "cliffs", within: "osm:relation/9353903:Għawdex, Malta"}}), again({{area: "osm:Gozo"}}),
          again({{area: "cliffs", within: "osm:Gozo"}}), again({{area: "cliffs", within: "osm: Gozo"}}),
          again({{area: "cliffs", within: "36.0,14.15,36.1,14.35"}})],
  shown: [shown({{area: "osm:relation/7118334:Malta"}}), shown({{area: "cliffs", within: "osm:relation/7118334:Malta"}}),
          shown({{area: "osm:Gozo"}}), shown({{area: "cliffs", within: "osm:relation/7118334"}})],
}}));""")
    assert found["specs"] == [expected for _, expected in cases]
    assert found["max"] == pm.MAX_AREA_TEXT
    short, cut, bare = found["built"]
    assert short == "osm:relation/7118334:Malta" and bare == "osm:way/5"
    spec = osm.area_spec(cut)
    assert len(cut) == pm.MAX_AREA_TEXT and (spec.osm_type, spec.osm_id) == ("relation", 7118334), cut
    assert spec.label.endswith("…") and long.startswith(spec.label[:-1]), spec.label
    assert web.check_request({"params": {"area": cut}}, Limits.load(public=True))["params"]["area"] == cut
    assert found["values"] == ["osm:Gozo", "osm:relation/7118334:Malta", "osm:Gozo", "36,14,37,15", "osm: Gozo",
                               "osm:relation/365307:Malta"]
    assert found["refs"] == [{"osmType": "relation", "osmId": 7118334}, None, None, None, None]
    assert found["same"] == [True, False, True, False]
    assert [{k: p[k] for k in ("area", "within") if k in p} for p in found["again"]] == [
        {"area": "osm:relation/7118334:Malta"}, {"area": "osm:relation/7118334"},
        {"area": "cliffs", "within": "osm:relation/9353903:Għawdex, Malta"}, {"area": "osm:Gozo"},
        {"area": "cliffs", "within": "osm:Gozo"}, {"area": "cliffs", "within": "osm: Gozo"},
        {"area": "cliffs", "within": "36.0,14.15,36.1,14.35"}]
    island = {"osmType": "relation", "osmId": 7118334}
    assert found["shown"] == [["Malta", island, "", None], ["", None, "Malta", island], ["Gozo", None, "", None],
                              ["", None, "relation/7118334", None]]


def test_list_sorting(tmp_path):
    """The list of lines: both directions, unknown values (null, NaN) last in both, ties in their order."""
    found = run_ts(tmp_path, "list", """
const rows = [[5, 1], [null, 2], [7, 3], [NaN, 4], [5, 5], [1, 6]]
  .map(([clrN, k]) => ({line: {clrN, k}, n: 1}));
const key = m.sortKey("clrN");
console.log(JSON.stringify([true, false].map((desc) => m.sortRows(rows, key, desc).map((r) => r.line.k))));""")
    assert found == [[3, 1, 5, 6, 2, 4], [6, 1, 5, 3, 2, 4]]


def test_list_kept_under_a_new_key(tmp_path):
    """The list's state is kept under findaline.list.v2: a sorting kept under the old key (by clearance, smallest
    first) does not decide the new list's order, its "in view" and "unfolded" are taken over; the new key, once
    written, is read as it is."""
    found = run_ts(tmp_path, "list", """
const store = new Map();
globalThis.localStorage = {getItem: (k) => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
                           removeItem: (k) => store.delete(k)};
const out = {none: [m.savedList(), m.hasSavedList()]};
store.set("findaline.list", JSON.stringify({sort: "clr", desc: false, inView: true, open: true}));
out.old = [m.savedList(), m.hasSavedList()];
m.saveList({sort: "len", desc: false, inView: false, open: true});
out.saved = [m.savedList(), m.hasSavedList(), JSON.parse(store.get("findaline.list")).sort];
console.log(JSON.stringify(out));""")
    defaults = {"sort": "hmean", "desc": True, "inView": False, "open": False}
    assert found["none"] == [defaults, False]
    assert found["old"] == [{**defaults, "inView": True, "open": True}, False]
    assert found["saved"] == [{"sort": "len", "desc": False, "inView": False, "open": True}, True, "clr"]


def test_best_by_mean_tight_mark_and_rigging_classes(tmp_path):
    """A spot's order by mean height: ties by clearance, then length, then the row; a line without a known mean
    height last. The tight mark: under 1 m, its clearance rounded down (0.99 m reads "0.9"), 1.0 m not marked; its
    words with and without the A-frames. The rigging classes of the "Why so many?" box and their filters (lines
    without the values pass)."""
    found = run_ts(tmp_path, "tight", """
const model = require(require("path").join(__dirname, "model.cjs"));
const f = require(require("path").join(__dirname, "filters.cjs"));
const L = (k, hmean, clr, len) => ({k, hmean, clr, len});
const lines = [L(0, 20, 3, 100), L(1, NaN, 9, 300), L(2, 25, 1, 50), L(3, 25, 2, 40), L(4, 25, 2, 60), L(5, null, 9, 9),
               L(6, 20, 3, 100)];
const order = lines.slice().sort(model.byMean((l) => l.k)).map((l) => l.k);
const tight = [0.99, 1.0, 0.3, 0.05, 0, 1.04, 12.345].map((c) => [m.isTight(c), m.clearanceText(c)]);
const words = [m.tightKey(2), m.tightKey(0), m.tightKey(undefined), m.tightLine(0.87, 2), m.tightLine(0.87, null)];
const need = (lift_needed, lift_no_zone) => ({lift_needed, lift_no_zone});
const rigged = [need(0, 0), need(0, 1.5), need(0.5, 2.5), need(undefined, undefined), need(null, null)];
const pass = (hide) => rigged.map((l) => f.passes({...l, len: 1, clr: 1, clrN: null, e1: 0, e2: 0, pct1: null, pct2: null,
                                                  hmax: 1, hmean: 1, highPct: 1, angle1: 0, angle2: 0, prom1: 1, prom2: 1,
                                                  drop1: 1, drop2: 1, water: 0, filled: 0}, {...f.NO_FILTERS, ...hide}));
console.log(JSON.stringify({order, tight, words, classes: rigged.map(f.needClass), all: pass({}),
                            noLift: pass({hideNeedLift: true}), noneOrZone: pass({hideNeedNone: true, hideNeedZone: true}),
                            active: f.active({...f.NO_FILTERS, hideNeedZone: true})}));""",
                   bundles={"model": "result/model", "filters": "filters"})
    assert found["order"] == [4, 3, 2, 0, 6, 1, 5]
    assert found["tight"] == [[True, "0.9"], [False, "1.0"], [True, "0.3"], [True, "0.0"], [True, "0.0"],
                              [False, "1.0"], [False, "12.3"]]
    assert found["words"] == ["Tight: under 1 m clear at the tightest point, with the 2 m A-frames up.",
                              "Tight: under 1 m clear at the tightest point.",
                              "Tight: under 1 m clear at the tightest point.",
                              "Tight: 0.8 m clear at its tightest point, with the 2 m A-frames up.",
                              "Tight: 0.8 m clear at its tightest point."]
    assert found["classes"] == [0, 1, 2, None, None]
    assert found["all"] == [True] * 5 and found["noLift"] == [True, True, False, True, True]
    assert found["noneOrZone"] == [False, False, True, True, True] and found["active"] == 1


# The Basic search form (docs/line-volume/spec-search.md 1.2): its rules in search/basic.ts against params
STARTING_RIG = {"pretension": 2.5, "stretch": 5, "webbing_weight": 70, "athlete_mass": 80, "fall_zone": 6,
                "end_zone": 5, "anchor_lift": 0}
SAVED_RIG = {"pretension": 3.5, "stretch": 4, "webbing_weight": 60, "athlete_mass": 75, "fall_zone": 5,
             "end_zone": 3, "anchor_lift": 2}


def _form_schema():
    """The form's goals and fields as /api/schema gives them (no limits), and the defaults of its fields (Where's
    left out, as basic.defaultsOf)."""
    import params as pm
    fields = web.schema()
    place = {"lat", "lon", "northing", "easting", "area", "buffer", "within", "radius", "name"}
    defaults = {f["name"]: f["default"] for f in fields if f["name"] not in place}
    return web.presets(), fields, defaults, pm


def test_basic_requests_of_every_goal_and_rig(tmp_path):
    """Each goal × the starting rig and a saved rig gives the request of spec-search 1.2 exactly, every value
    explicit (a stored request keeps its meaning when a default moves): the goal's eleven fields (its value or the
    default; a field without a value, a None default, stays out), model "sag", the rig's seven values,
    same_line_square 5 and the access mark on (the web form's default; SearchParams' own stays off); they resolve
    to the goal's values, every other field to its default, and the request validates as SearchParams. 'Sea
    cliffs' sends no wall angle. A goal field the site does not allow (left out of the schema) stays out, and so
    does the access mark (Basic still starts); a field Basic must send that the site does not allow is Basic's
    problem (basicProblem), in the server's words."""
    presets, fields, defaults, pm = _form_schema()
    by_name = {f["name"]: f for f in fields}
    no_high = {k: v for k, v in defaults.items() if k != "high_above"}
    no_access = {k: v for k, v in defaults.items() if k != "access"}  # a site whose limits leave the mark out
    assert defaults["access"] is False and pm.SearchParams(lat=50.1, lon=19.7).access is False  # the command line's
    no_lift = {k: v for k, v in by_name.items() if k != "anchor_lift"}
    formula_only = {**by_name, "model": {**by_name["model"], "choices": ["formula"]}}
    no_mark = {**by_name, "nmpt": {**by_name["nmpt"], "choices": ["reject", "off"]}}  # a site forbidding nmpt=mark
    found = run_ts(tmp_path, "search/basic", f"""
const presets = {json.dumps(presets)}, defaults = {json.dumps(defaults)};
const out = {{}};
for (const p of presets.filter((p) => p.values)) for (const [name, rig] of [["starting", m.STARTING_RIG], ["saved", {json.dumps(SAVED_RIG)}]])
  out[p.id + "/" + name] = m.basicRequestValues(p, rig, defaults);
out.fields = m.GOAL_FIELDS; out.rig = m.RIG_FIELDS; out.starting = m.STARTING_RIG;
out.noHigh = m.basicRequestValues(presets[0], m.STARTING_RIG, {json.dumps(no_high)});
out.noAccess = [m.basicRequestValues(presets[0], m.STARTING_RIG, {json.dumps(no_access)}),
                m.basicProblem({json.dumps({k: v for k, v in by_name.items() if k != "access"})},
                               m.basicRequestValues(presets[0], m.STARTING_RIG, {json.dumps(no_access)})),
                m.basicValues(presets[0], m.STARTING_RIG, {json.dumps(no_access)}).access === undefined,
                m.basicValues(presets[0], m.STARTING_RIG, defaults).access];
out.problems = [m.basicProblem({json.dumps(by_name)}), m.basicProblem({json.dumps(no_lift)}), m.basicProblem({json.dumps(formula_only)})];
const sent = (id) => m.basicRequestValues(presets.find((p) => p.id === id), m.STARTING_RIG, defaults);
out.noMark = [m.basicProblem({json.dumps(no_mark)}, sent("best")), m.basicProblem({json.dumps(no_mark)}, sent("first")),
              m.basicProblem({json.dumps(by_name)}, sent("best"))];
console.log(JSON.stringify(out));""")
    assert found["fields"] == list(pm.GOAL_FIELDS) and found["rig"] == list(pm.RIG_FIELDS)
    assert found["starting"] == STARTING_RIG
    goals = {g: v for g, v in pm.PRESETS.items() if v is not None}
    assert len([k for k in found if "/" in k and "noHigh" not in k]) == 2 * len(goals) == 10
    for goal in goals:
        for name, rig in (("starting", STARTING_RIG), ("saved", SAVED_RIG)):
            request = found[f"{goal}/{name}"]
            expected = {**{k: v for k, v in pm.preset_values(goal).items() if v is not None}, "model": "sag", **rig,
                        "same_line_square": 5, "access": True}
            assert request == expected, (goal, name)
            p = pm.SearchParams(lat=50.1, lon=19.7, **request)
            assert {k: getattr(p, k) for k in pm.GOAL_FIELDS} == pm.preset_values(goal), (goal, name)
            assert p.access is True, (goal, name)
            others = set(defaults) - set(pm.GOAL_FIELDS) - set(pm.RIG_FIELDS) - {"model", "same_line_square", "access"}
            assert all(getattr(p, k) == defaults[k] for k in others), (goal, name)
    assert "max_wall_angle" not in found["sea/starting"] and found["sea/saved"]["min_drop"] == 30
    assert found["first/starting"]["nmpt"] == "reject" and set(found["everything/starting"]) == {
        "min_length", "max_length", "max_anchor_diff_m", "max_anchor_diff", "nmpt", "high_above",
        "model", "same_line_square", "access", *pm.RIG_FIELDS}
    assert found["best/starting"]["min_length"] == 30 and found["best/starting"]["nmpt"] == "mark"
    assert "high_above" not in found["noHigh"] and found["noHigh"]["max_anchor_diff"] == 5
    assert "access" not in found["noAccess"][0] and found["noAccess"][0]["same_line_square"] == 5
    assert found["noAccess"][1:] == ["", True, True]
    assert found["problems"] == ["", "A-frame height cannot be changed on this site.",
                                 'Clearance model: "Sag estimate" cannot be used on this site.']
    # a goal's default choice sent explicitly, which the site forbids: Basic's problem, Start disabled
    assert found["noMark"] == ['Trees and buildings: "Mark in orange" cannot be used on this site.', "", ""]


def test_basic_match_goal_and_what_basic_cannot_show(tmp_path):
    """matchGoal (all eleven goal fields), notInBasic (every field against Basic's values of a goal and the rig),
    basicGoalOf and openingTab ("Edit & run again": Basic when a job's request fits a goal and the rig in use, else
    Advanced; a job made before the form has no same_line_square, a Basic job made before the access mark no
    "access": Advanced, with a dot on the mark), the dots and "reset" of Advanced."""
    presets, fields, defaults, pm = _form_schema()
    found = run_ts(tmp_path, "search/basic", f"""
const presets = {json.dumps(presets)}, defaults = {json.dumps(defaults)}, saved = {json.dumps(SAVED_RIG)};
const goal = (id) => presets.find((p) => p.id === id);
const resolved = (changed) => ({{...defaults, ...changed}});
const basic = (id, rig) => m.basicRequestValues(goal(id), rig, defaults);
const changed = (id, rig) => m.changedOf(m.basicValues(goal(id), rig, defaults), defaults);
const out = {{}};
out.match = ["best", "long", "first", "sea", "everything"].map((id) => m.matchGoal(resolved(basic(id, saved)), presets, defaults));
out.matchNone = m.matchGoal(resolved({{min_length: 30, max_length: 150, max_anchor_diff_m: 10}}), presets, defaults);
out.seaWithAngle = m.matchGoal(resolved({{...basic("sea", saved), max_wall_angle: 30}}), presets, defaults);
out.fits = m.basicGoalOf(resolved(basic("long", saved)), presets, saved, defaults);
out.otherRig = m.basicGoalOf(resolved(basic("long", saved)), presets, m.STARTING_RIG, defaults);
out.notIn = m.notInBasic(resolved({{...basic("best", saved), pretension: 4, min_drop: 50, source: "eu-dem"}}), goal("best"), saved, defaults);
out.notInRig = m.notInBasic(resolved(basic("best", saved)), goal("best"), m.STARTING_RIG, defaults);
// "Edit & run again": a Basic job's request (its values changed from the defaults, as fromRequest keeps them)
out.newSearch = m.openingTab(null, presets, saved, defaults);
out.basicJob = m.openingTab(changed("first", saved), presets, saved, defaults);
out.explicitJob = m.openingTab(basic("first", saved), presets, saved, defaults);  // stored with its defaults too
out.basicJobStarting = m.openingTab(changed("everything", m.STARTING_RIG), presets, m.STARTING_RIG, defaults);
out.oldJob = m.openingTab({{max_length: 300, max_anchor_diff_m: 10, model: "sag", end_zone: 5}}, presets, m.STARTING_RIG, defaults);
out.oldGoalless = m.openingTab({{max_length: 150, max_anchor_diff_m: 10}}, presets, m.STARTING_RIG, defaults);
out.anotherRig = m.openingTab(changed("sea", saved), presets, m.STARTING_RIG, defaults);
out.withName = m.openingTab(changed("best", saved), presets, saved, defaults);
out.extra = m.openingTab({{...changed("best", saved), group_by: "longest"}}, presets, saved, defaults);
const older = {{...changed("first", saved)}};
delete older.access;  // a Basic job stored before the access mark
// the highline layer's "Search a cell": the cell's values with the form's mark on (where the site has the field)
const cell = {{resolution: 2, max_length: 100, model: "sag"}}, noMark = Object.fromEntries(Object.entries(defaults).filter(([k]) => k !== "access"));
out.cell = [m.cellValues(cell, defaults), m.cellValues({{...cell, access: false}}, defaults), m.cellValues(cell, noMark),
            m.openingTab(m.cellValues(cell, defaults), presets, saved, defaults).tab,
            m.differing(resolved(m.cellValues(cell, defaults)), m.basicValues(goal("best"), saved, defaults)).includes("access")];
out.beforeAccess = [m.openingTab(older, presets, saved, defaults), m.notInBasic(resolved(older), goal("first"), saved, defaults),
                    m.differing(resolved(older), m.basicValues(goal("first"), saved, defaults)), changed("first", saved).access];
// Advanced's dots and "reset"
const base = m.basicValues(goal("long"), saved, defaults);
const adv = {{...changed("long", saved), pretension: 4, min_height: null, source: "eu-dem"}};
out.dots = m.differing(resolved(adv), base);
let reset = m.withBasicValue(adv, "pretension", base, defaults);
reset = m.withBasicValue(reset, "min_height", base, defaults);
reset = m.withBasicValue(reset, "source", base, defaults);
out.reset = [reset, m.differing(resolved(reset), base), JSON.stringify(reset) === JSON.stringify(changed("long", saved))];
console.log(JSON.stringify(out));""")
    assert found["match"] == ["best", "long", "first", "sea", "everything"]
    assert found["matchNone"] is None and found["seaWithAngle"] is None
    assert found["fits"] == "long" and found["otherRig"] is None
    assert sorted(found["notIn"]) == ["min_drop", "pretension", "source"]
    assert sorted(found["notInRig"]) == sorted(k for k in pm.RIG_FIELDS if SAVED_RIG[k] != STARTING_RIG[k])
    assert found["newSearch"] == {"tab": "basic", "goal": "best"}
    assert found["basicJob"] == found["explicitJob"] == {"tab": "basic", "goal": "first"}
    assert found["basicJobStarting"] == {"tab": "basic", "goal": "everything"}
    assert found["oldJob"] == {"tab": "advanced", "goal": "best"}  # the goal's values, but no square rule
    assert found["oldGoalless"] == {"tab": "advanced", "goal": "best"}  # no goal fits: the first
    assert found["anotherRig"] == {"tab": "advanced", "goal": "sea"}  # the rig in use changed since
    assert found["withName"] == {"tab": "basic", "goal": "best"}
    assert found["extra"] == {"tab": "advanced", "goal": "best"}
    assert found["beforeAccess"] == [{"tab": "advanced", "goal": "first"}, ["access"], ["access"], True]
    cell = {"resolution": 2, "max_length": 100, "model": "sag"}
    assert found["cell"] == [{**cell, "access": True}, {**cell, "access": False}, cell, "advanced", False]
    assert sorted(found["dots"]) == ["min_height", "pretension", "source"]
    assert found["reset"][1] == [] and found["reset"][2] is True


def test_basic_receipt_size_word_and_rigs(tmp_path):
    """The receipt (spec-search 1.2, the accepted mock-up's parts) of each goal with the starting and a saved rig, a
    rig changed for one search, "N more settings" (the square rule at 5 covered), the name; the phone's short
    line; the size word of every state; the rig's words, names, checks; the rig in use kept per browser; where "Sea
    cliffs" moves Where and back."""
    from settings import Limits
    presets, fields, defaults, pm = _form_schema()
    public = {f["name"]: f for f in web.schema(Limits.load(public=True))}  # end_zone at most 5 m, anchor_lift 2 m
    found = run_ts(tmp_path, "search/basic", f"""
const presets = {json.dumps(presets)}, defaults = {json.dumps(defaults)}, saved = {json.dumps(SAVED_RIG)};
const byName = Object.fromEntries({json.dumps(fields)}.map((f) => [f.name, f])), pub = {json.dumps(public)};
const goal = (id) => presets.find((p) => p.id === id);
const all = (id, rig, extra = {{}}) => ({{...m.basicValues(goal(id), rig, defaults), ...extra}});
const mine = {{id: 7, name: "My rig", values: saved}};
const texts = (values, inUse, name = "") => m.receiptParts(values, defaults, inUse, name)
  .map((p) => p.text + (p.tail ? "[" + p.tail + "]" : "") + (p.wide ? "*" : "") + "→" + p.field);
const out = {{}};
out.best = texts(all("best", m.STARTING_RIG), null);
out.long = texts(all("long", saved), mine);
out.first = texts(all("first", saved), mine);
out.sea = texts(all("sea", saved), mine, "Il-Bahrija");
out.forOne = texts(all("best", saved, {{pretension: 4}}), mine);
out.more = texts(all("everything", m.STARTING_RIG, {{same_line_square: 7, source: "eu-dem", nmpt: "off"}}), null);
out.formula = texts(all("best", m.STARTING_RIG, {{model: "formula"}}), null);
out.unmarked = texts(all("best", m.STARTING_RIG, {{access: false}}), null);
// an estimate that says the search is too wide for the access grid (its note's code): the part says so
const part = (p) => p.text + "[" + p.tail + "]→" + p.field;
out.skipped = [m.receiptParts(all("best", m.STARTING_RIG), defaults, null, "", true).map(part).pop(),
               m.receiptParts(all("best", m.STARTING_RIG, {{access: false}}), defaults, null, "", true).length,
               m.accessSkipped([["warning", "x"], ["warning", "y", {{code: "access_skipped", params: {{need: 7.7, have: 4.6}}}}]]),
               m.accessSkipped([["warning", "x"], ["warning", "y", {{code: "coast_fallback"}}]]), m.accessSkipped([]),
               m.accessSkipped(undefined), m.ACCESS_SKIPPED];
out.short = [m.receiptShort(all("long", saved), "Long and exposed", mine), m.receiptShort(all("best", saved, {{pretension: 4}}), null, mine)];
const size = (values, km2) => {{ const s = m.sizeOf(values, km2); return [s.word, s.level, s.causes.join(", "), Object.keys(s).length]; }};
out.size = [size(all("best", m.STARTING_RIG), 0.79), size(all("best", saved), 0.79), size(all("best", saved, {{model: "formula", end_zone: 0, anchor_lift: 0}}), 0.79),
            size(all("best", m.STARTING_RIG, {{end_zone: 0}}), 0.79), size(all("best", m.STARTING_RIG, {{end_zone: 0}}), 12.6),
            size(all("everything", m.STARTING_RIG), 50), size(all("best", m.STARTING_RIG, {{model: "formula"}}), 4), size(all("long", saved), null)];
out.summary = [m.rigSummary(m.STARTING_RIG), m.rigSummary(saved, false, ", "), m.rigDetail(m.STARTING_RIG)];
const rigs = [{{id: 1, name: "My rig", values: saved}}, {{id: 2, name: "Rig 2", values: saved}}, {{id: 5, name: "Łódź", values: saved}}];
out.names = [m.nextRigName([]), m.nextRigName(rigs), m.nextRigName(rigs.slice(0, 1)), m.nameTaken(rigs, "  MY   rig "),
             m.nameTaken(rigs, "my rig", 1), m.nameTaken(rigs, "Łódź".normalize("NFD")), m.cleanName("  a\\t b  ")];
out.problems = [m.rigProblem(saved), m.rigProblem({{...saved, end_zone: 21}}), m.rigProblem({{...saved, anchor_lift: -1}}),
                m.rigProblem({{...saved, pretension: 0}}), m.rigProblem({{...saved, athlete_mass: -5}}), m.rigProblem({{...saved, fall_zone: NaN}})];
out.words = [m.valueText(byName.pretension, 4), m.valueText(byName.min_drop, 50), m.valueText(byName.nmpt, "off"),
             m.valueText(byName.min_height, null), m.valueText(byName.no_html, true), m.valueText(byName.max_wall_angle, 30),
             m.valueText(byName.same_line_square, 0), m.valueText(byName.same_line_square, 7)];
// the site's bounds of a rig (the public site: 5 m and 2 m) in the search's words; without them SearchParams'
out.site = [m.rigProblem({{...saved, end_zone: 10}}, pub), m.rigProblem({{...saved, anchor_lift: 2.5}}, pub),
            m.rigProblem({{...saved, end_zone: 10, anchor_lift: 3}}, byName), m.rigProblem({{...saved, end_zone: 21}}, pub),
            m.rigMax("end_zone", pub), m.rigMax("anchor_lift", pub), m.rigMax("end_zone", byName), m.rigMax("anchor_lift"),
            m.rigMax("pretension", pub) ?? null];
const store = new Map();
globalThis.localStorage = {{getItem: (k) => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
                            removeItem: (k) => store.delete(k)}};
const kept = [m.storedRigId()];
m.storeRigId(5); kept.push(m.storedRigId(), m.rigInUse(rigs, m.storedRigId()).id, m.rigInUse(rigs, 99).id, m.rigInUse([], 5));
m.storeRigId(null); kept.push(m.storedRigId(), store.size);
globalThis.localStorage = {{getItem: () => {{ throw new Error("blocked"); }}, setItem: () => {{ throw new Error("blocked"); }}}};
m.storeRigId(3); kept.push(m.storedRigId());
out.kept = kept;
const view = "50.15,19.75,50.16,19.76";  // the map view, S,W,N,E
const w = (mode, coastKind = "cliffs", before = null) => ({{mode, coastKind, buffer: 40, within: "", before}});
const sea = m.whereForGoal("sea", w("point"), view);
const area = {{mode: "area", coastKind: "cliffs", buffer: 250, within: "", before: null}};
const typed = {{mode: "cliffs", coastKind: "cliffs", buffer: 60, within: "osm:Gozo", before: null}};
const typedSea = m.whereForGoal("sea", typed, view);
out.where = [sea, m.whereForGoal("best", sea), m.whereForGoal("long", m.whereForGoal("sea", sea, view)),
             m.whereForGoal("sea", w("cliffs", "coast"), view), m.whereForGoal("best", {{...sea, mode: "area", before: null}}),
             m.whereForGoal("best", w("file")), m.whereForGoal("best", m.whereForGoal("sea", area, view)),
             typedSea, m.whereForGoal("first", typedSea)];
console.log(JSON.stringify(out));""")
    # the mark's part: "access marked", on a desktop ", no line filtered out" after it (the part's tail)
    marked = "access marked[, no line filtered out]→access"
    assert found["best"] == ["30–300 m→min_length", "anchors within 10 m of height→max_anchor_diff_m",
                             "trees marked*→nmpt", "Rig: sag, no-fall zone 5 m, no A-frames→end_zone", marked]
    assert found["unmarked"] == found["best"][:-1]  # the mark off (Advanced): no part, and no "1 more setting"
    # too wide for the access grid: "access not marked", on a desktop ": area too wide"; with the mark off no part
    assert found["skipped"] == ["access not marked[: area too wide]→access", len(found["best"]) - 1, True, False, False,
                                False, "access_skipped"]
    assert found["long"] == ["100–600 m→min_length", "anchors within 30 m of height→max_anchor_diff_m",
                             "trees marked*→nmpt", "30 m high or more→min_height",
                             "50 % of the line above 20 m→min_high_share",
                             "My rig: sag, no-fall zone 3 m, A-frames 2 m→end_zone", marked]
    assert found["first"][2] == "clear of trees→nmpt" and found["first"][0] == "15–60 m→min_length"
    assert found["sea"][3:] == ["30 m of drop below both anchors→min_drop",
                                "My rig: sag, no-fall zone 3 m, A-frames 2 m→end_zone", marked,
                                "named “Il-Bahrija”→name"]
    assert found["forOne"][-2:] == ["Rig for this search: sag, no-fall zone 3 m, A-frames 2 m→end_zone", marked]
    assert found["more"][2] == "trees not checked→nmpt" and found["more"][-2:] == [marked, "2 more settings→more"]  # G5: no "+ "
    assert found["formula"][-2] == "Rig: simple formula, no-fall zone 5 m, no A-frames→model"
    assert found["short"] == ["Long and exposed · 100–600 m · My rig", "Custom · 30–300 m · Rig for this search"]
    # (3: the word, the level and the causes; the "Lighter" hint is gone, the user's 2026-11-15 "2. ok c")
    assert found["size"] == [["Heavy", 2, "sag, no-fall zone 5 m", 3],
                             ["Very heavy", 3, "sag, no-fall zone 3 m, A-frames 2 m", 3],
                             ["Light", 0, "", 3],
                             ["Heavier", 1, "sag", 3],
                             ["Heavy", 2, "sag, an area of 12.6 km²", 3],
                             ["Very heavy", 3, "sag, no-fall zone 5 m, lines up to 1000 m", 3],
                             ["Heavy", 2, "no-fall zone 5 m, an area of 4 km²", 3],  # the formula: no sag step
                             ["Very heavy", 3, "sag, no-fall zone 3 m, A-frames 2 m", 3]]
    assert found["summary"] == ["sag, no-fall zone 5 m, no A-frames", "simple formula, no-fall zone 3 m, A-frames 2 m",
                                "2.5 kN pretension, 5 % stretch at 10 kN, 70 g/m webbing, athlete 80 kg, 6 m leash fall space"]
    assert found["names"] == ["My rig", "Rig 3", "Rig 2", True, False, True, "a b"]
    assert found["problems"] == ["", "No-fall zone at the ends is 0 to 20 m.", "A-frame height is 0 to 3 m.",
                                 "Pretension must be more than 0.", "Athlete mass cannot be less than 0.",
                                 "Leash fall space: enter a number."]
    assert found["words"] == ["Pretension 4 kN", "Drop below both anchors 50 m", "Trees and buildings: Do not check",
                              "Highest point above the ground: default", "Skip the interactive map: yes",
                              "Angle to the wall 30°", "One line per pair of anchor squares: off",
                              "One line per pair of anchor squares 7 m"]
    assert found["site"] == ["No-fall zone at the ends: at most 5 m on this site.",
                             "A-frame height: at most 2 m on this site.", "", "No-fall zone at the ends is 0 to 20 m.",
                             5, 2, 20, 3, None]
    assert found["kept"] == [None, 5, 5, 1, None, None, 0, None]
    # "Sea cliffs" switches to the coast, 100 m, and an empty limit takes the map view (the user's 2026-11-15 "3 b")
    view = "50.15,19.75,50.16,19.76"
    sea = {"mode": "cliffs", "coastKind": "coast", "buffer": 100, "within": view,
           "before": {"mode": "point", "coastKind": "cliffs", "buffer": 40, "within": ""}}
    assert found["where"][0] == sea
    # another goal brings the mode, the kind, the band and the limit back
    point = {"mode": "point", "coastKind": "cliffs", "buffer": 40, "within": "", "before": None}
    assert found["where"][1] == point and found["where"][2] == point
    # already on the coast: no switch, so no limit filled and nothing remembered
    assert found["where"][3] == {"mode": "cliffs", "coastKind": "coast", "buffer": 100, "within": "", "before": None}
    assert found["where"][4]["mode"] == "area"  # a mode chosen by hand: nothing to bring back
    assert found["where"][5] == {"mode": "file", "coastKind": "cliffs", "buffer": 40, "within": "", "before": None}
    assert found["where"][6] == {"mode": "area", "coastKind": "cliffs", "buffer": 250, "within": "", "before": None}
    # a limit the user gave stays, and comes back with the mode
    assert found["where"][7]["within"] == "osm:Gozo" and found["where"][7]["coastKind"] == "coast"
    assert found["where"][8] == {"mode": "cliffs", "coastKind": "cliffs", "buffer": 60, "within": "osm:Gozo", "before": None}


def test_favourites_export(tmp_path):
    """The export of favourite lines: lines.csv's column names, text quoted and kept from being read as
    a formula, unknown values empty (CSV) or null (GeoJSON), the anchors as a LineString."""
    found = run_ts(tmp_path, "favourites", """
const f = {run_id: "r1", run_name: "=cmd \\"x\\", y", run_created: "", created: "", line: "50.1,19.7,50.2,19.8",
           data: {len: 120.5, clr: 1.2, clrN: null, e1: 330, e2: 328.5, over: true, water: 0, filled: 0, hmax: 15,
                  hmean: null, highPct: 0, angle1: 12, angle2: null, prom1: 3, prom2: null, drop1: 30, drop2: null}};
const line = m.favouriteLine(f), lines = [{line, runId: f.run_id, runName: f.run_name}];
console.log(JSON.stringify({csv: m.favouritesCsv(lines), geojson: JSON.parse(m.favouritesGeoJSON(lines)),
                            data: m.favouriteData(line)}));""")
    head, row = found["csv"].split("\r\n")[:2]
    assert head.split(",")[:5] == ["run_id", "run_name", "folder", "length_m", "clearance_m"]
    assert row.startswith('"r1","\'=cmd ""x"", y","",120.5,1.2,,true,0,0,15,,0,50.1,19.7,330,12,3,30,50.2,19.8,328.5,,,')
    feature = found["geojson"]["features"][0]
    assert feature["geometry"] == {"type": "LineString", "coordinates": [[19.7, 50.1], [19.8, 50.2]]}
    assert feature["properties"]["height_mean_m"] is None and feature["properties"]["over_trees_buildings"] is True
    assert found["data"]["hmean"] is None and found["data"]["len"] == 120.5  # back as the server keeps it


def test_to_line_with_and_without_ends(tmp_path):
    """toLine reads rows of data.js and lines.js of a run without the end zone (the rows of before) and of a
    run with it (the A-frame heights its head's "ends" names before the profile), by that list or by
    END_VALUES without it; favouriteData sends the heights only for a line that has them (a favourite of
    before keeps its values) and favouriteLine reads them back, null when missing. A run made with the square
    rule names "stands_for" last in "ends" (alone, or after the A-frame heights): the line's count, never sent
    with a favourite."""
    base = [50.1, 19.7, 50.2, 19.8, 1.0, 2.0, 3.0, 4.0, 120.5, 1.25, None, 330.0, 328.5, False, 0.0, 0.0, 15.0,
            9.5, 20.0, 12.0, 30.0, 3.1, None, 30.0, None]
    profile = {"d": [0, 120.5], "z": [330, 328.5], "min": [60, 1.25], "water_m": 0, "filled_m": 0}
    found = run_ts(tmp_path, "favourites", f"""
const t = require({json.dumps(str(tmp_path / "types.cjs"))});
const base = {json.dumps(base)}, profile = {json.dumps(profile)};
const pick = (l) => [l.len, l.drop2, l.lift_needed, l.lift_no_zone, l.prof && l.prof.min];
const rows = [base.concat([profile]), base.concat([null]), base, base.concat([0.75, 3.5, profile]),
              base.concat([0.75, 3.5, null]), base.concat([0, 1.5])];
const lines = rows.map((row) => t.toLine(row));
const swapped = t.toLine(base.concat([0.75, 3.5]), undefined, null, ["lift_no_zone", "lift_needed"]);
const plain = m.favouriteData(lines[0]), ends = m.favouriteData(lines[3]);
const back = m.favouriteLine({{run_id: "r", run_name: "", run_created: "", created: "", folder_id: null,
                               line: "50.1,19.7,50.2,19.8", data: ends}});
const old = m.favouriteLine({{run_id: "r", run_name: "", run_created: "", created: "", folder_id: null,
                              line: "50.1,19.7,50.2,19.8", data: plain}});
const count = (row, names) => {{ const l = t.toLine(row, undefined, null, names); return [l.stands_for, l.lift_needed, l.prof && l.prof.min]; }};
const counted = [count(base.concat([37, profile]), ["stands_for"]), count(base.concat([37]), ["stands_for"]),
                 count(base.concat([0.75, 3.5, 1, null]), ["lift_needed", "lift_no_zone", "stands_for"]),
                 count(base.concat([profile]), ["stands_for"]), [lines[3].stands_for]];
const kept = m.favouriteData(t.toLine(base.concat([37, profile]), undefined, null, ["stands_for"]));
console.log(JSON.stringify({{lines: lines.map(pick), swapped: pick(swapped), plain: Object.keys(plain),
                            ends: [ends.lift_needed, ends.lift_no_zone], back: pick(back), old: pick(old),
                            names: t.END_VALUES, counted, kept: Object.keys(kept), column: t.STANDS_FOR}}));""",
                   bundles={"types": "types"})
    assert found["lines"] == [[120.5, None, None, None, [60, 1.25]], [120.5, None, None, None, None],
                              [120.5, None, None, None, None], [120.5, None, 0.75, 3.5, [60, 1.25]],
                              [120.5, None, 0.75, 3.5, None], [120.5, None, 0, 1.5, None]]
    assert found["swapped"] == [120.5, None, 3.5, 0.75, None]
    assert "lift_needed" not in found["plain"] and found["ends"] == [0.75, 3.5]
    assert found["back"] == [120.5, None, 0.75, 3.5, None] and found["old"] == [120.5, None, None, None, None]
    assert found["names"] == list(helpers.END_VALUES)
    assert found["counted"] == [[37, None, [60, 1.25]], [37, None, None], [1, 0.75, None], [None, None, [60, 1.25]],
                                [None]]
    import runs
    assert found["column"] == runs.STANDS_FOR and found["kept"] == found["plain"]


def test_run_being_saved(tmp_path):
    """The new shells hide a listed run that its unfinished job is still saving (run.json is written before
    the map, and the job gets its run_id only when done): no map yet and made after the job was queued."""
    found = run_ts(tmp_path, "app/jobStatus", """
const job = (status, created, run_id = null) => ({status, created, run_id});
const run = (has_map, created) => ({has_map, created});
const running = [job("computing", "2026-10-29T07:50:00")];
console.log(JSON.stringify([
  m.beingSaved(run(false, "2026-10-29T07:58:00"), running),                     // being saved: hidden
  m.beingSaved(run(true, "2026-10-29T07:58:00"), running),                      // its map is written
  m.beingSaved(run(false, "2026-10-29T07:40:00"), running),                     // older than the job
  m.beingSaved(run(false, "2026-10-29T07:58:00"), [job("done", "2026-10-29T07:50:00", "r")]),
  m.beingSaved(run(false, "2026-10-29T07:58:00"), [job("failed", "2026-10-29T07:50:00")]),
]));""")
    assert found == [True, False, False, False, False]


def test_bundle_is_built_from_sources(tmp_path):
    """viewer/dist is committed: rebuild it (cd viewer; npm run build) after changing viewer/src."""
    subprocess.run(["node", "build.mjs", "--out", str(tmp_path)], cwd=VIEWER, check=True)
    for name in os.listdir(os.path.join(VIEWER, "dist")):
        with open(os.path.join(VIEWER, "dist", name), "rb") as a, open(tmp_path / name, "rb") as b:
            assert a.read() == b.read(), f"viewer/dist/{name} is out of date: run `npm run build` in viewer/"


def test_ortho_attribution_url(tmp_path):
    """The run's head (mapping.map_head: its store's) names the orthophoto's attribution link when its service has
    one (layers.ts makes the attribution a link to it), and leaves the field out otherwise, as in the maps of before."""
    from types import SimpleNamespace

    from shapely.geometry import Point

    class Area:
        center = (50.0, 19.1)

        @staticmethod
        def shape_wgs84():
            return Point(19.1, 50.0).buffer(0.01)

    run = {"id": "r", "name": "r", "created": "2026-11-01T10:00:00+00:00"}
    found = []
    for url in ("https://example.org/terms", None):
        service = SimpleNamespace(name="Ortho", url=None, layer="", attribution="© Test", base_url="https://x/{z}",
                                  base_max_zoom=18, **({"attribution_url": url} if url else {}))
        folder = tmp_path / ("with" if url else "without")
        folder.mkdir()
        found.append(mapping.map_head(Area, str(folder / "map.html"), run, "EPSG:2180", ortho_service=service)["ortho"])
    assert found[0]["attribution_url"] == "https://example.org/terms" and found[0]["attribution"] == "© Test"
    assert "attribution_url" not in found[1]


@pytest.fixture(scope="module")
def clip_data(tmp_path_factory):
    """data.js of a run of the Żabi Koń clip with the surface model (clear lines and lines over trees),
    computed once, offline: (its JSON text, the value). Other modules import this fixture alone."""
    path = _clip_folder(tmp_path_factory, "clip") / "data.js"
    text = path.read_text(encoding="utf-8").partition(" = ")[2].rstrip().rstrip(";")
    return text, json.loads(text)


def _js_number(v) -> str:
    """A number as JavaScript's String() writes it (the anchors in keys.lineCoords)."""
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def _key(row) -> str:
    """keys.lineCoords of a data.js row."""
    return ",".join(_js_number(v) for v in row[:4])


def _python_groups(rows, distance, by, keep=lambda r: True):
    """mapping.group_lines over the data.js rows that `keep` passes, as lists of the members' keys."""
    kept = [r for r in rows if keep(r)]
    groups = mapping.group_lines(helpers.LineTable.from_rows([
        {"a1_xy": (r[4], r[5]), "a2_xy": (r[6], r[7]), "length": r[8], "clearance": r[9], "over_obstacles": r[13],
         "height_max": r[16]} for r in kept]), distance, by)
    return [[_key(kept[k]) for k in groups.of(g).tolist()] for g in range(len(groups))]


# Run with model.ts bundled as `m`: the model over a run's data (argv[2]) with a fake server
def test_folder_tree(tmp_path):
    """folders.ts: children by name, paths, depth and height, the moves jobs.Jobs.change_folder allows (not into
    itself or its own folders, not where it is, not deeper than FOLDER_DEPTH_MAX), counts with the folders inside."""
    found = run_ts(tmp_path, "folders", """
const f = (id, parent_id, name) => ({id, parent_id, name, created: ""});
const t = new m.FolderTree([f(1, null, "trips"), f(2, 1, "Tatras"), f(3, 2, "West"), f(4, null, "Alps"), f(5, 99, "lost")]);
const chain = new m.FolderTree(Array.from({length: 8}, (_, k) => f(k + 1, k ? k : null, "L" + (k + 1))));
const extra = new m.FolderTree([...chain.byId.values(), f(20, null, "x")]);
console.log(JSON.stringify({
  top: t.children(null).map((x) => x.name), path: t.path(3), depth: [t.depth(null), t.depth(3)], height: t.height(1),
  subtree: t.subtree(1).sort(), moves: [t.canMove(1, 3), t.canMove(1, 1), t.canMove(2, 1), t.canMove(2, 4), t.canMove(2, null)],
  deep: [chain.canAdd(8), chain.canAdd(7), extra.canMove(20, 8), extra.canMove(20, 7)],
  flat: t.flat().map(({folder, depth}) => folder.name + depth),
  counts: [...t.counts([{folder_id: 3}, {folder_id: 2}, {folder_id: null}, {folder_id: 42}]).entries()],
}));""")
    assert found["top"] == ["Alps", "lost", "trips"] and found["path"] == "trips / Tatras / West"
    assert found["depth"] == [0, 3] and found["height"] == 3 and found["subtree"] == [1, 2, 3]
    assert found["moves"] == [False, False, False, True, True]
    assert found["deep"] == [False, True, False, True]
    assert found["flat"] == ["Alps1", "lost1", "trips1", "Tatras2", "West3"]
    assert {k: v for k, v in found["counts"]} == {None: 4, 1: 2, 2: 2, 3: 1}


MODEL_SCRIPT = r"""
const data = JSON.parse(require("fs").readFileSync(process.argv[2], "utf-8"));
const keys = (g) => g.members.map((l) => [l.lat1, l.lon1, l.lat2, l.lon2].join(","));
const tick = () => new Promise((r) => setTimeout(r, 0));
const out = {};
(async () => {
  let favourites = [], refuse = false;
  const api = {loadFavourites: async () => favourites,
               saveFavourite: async () => { if (refuse) throw new Error("refused"); },
               profile: async () => ({d: [0, 1], z: [1, 2], min: [0, 3], water_m: 0, filled_m: 0})};
  let model = new m.ResultModel(data, {favourites: true, api});
  let notified = 0;
  model.subscribe(() => notified++);
  await tick();
  out.groups = model.groups.map(keys);
  out.rows = model.rows.map((r) => keys(r.group)[0]);
  out.rowLen = model.rows.map((r) => r.line.len);
  out.shown = model.shown;
  out.ranges = {len: model.ranges.len, group: model.ranges.group, favourites: model.ranges.favourites};
  // "Highest on average" (the default): a spot shows its highest line on average and orders its lines so; the
  // stepper walks them in that order and the 3D view's `also` are the first 20 of them
  const line = (l) => [l.lat1, l.lon1, l.lat2, l.lon2].join(",");
  out.by = model.state.by;
  out.list = model.list;
  out.shownLines = model.groups.map((g) => line(model.shownOf(g)));
  out.ordered = model.groups.map((g) => model.membersOf(g).map(line));
  out.rowsShown = model.rows.map((r) => line(r.line));
  const biggest = model.groups.reduce((a, g) => g.members.length > a.members.length ? g : a);
  model.select(biggest);
  const stepped = [line(model.selected.line)];
  for (let k = 1; k < Math.min(5, biggest.members.length); k++) {
    model.choose(biggest, model.membersOf(biggest)[model.variantIndex() + 1]);
    stepped.push(line(model.selected.line));
  }
  out.stepped = stepped;
  out.also = {biggest: biggest.members.length, of: model.alsoOf(model.membersOf(biggest)[0]).map(line),
              first: model.membersOf(biggest).slice(1, 21).map(line)};
  model.select(null);
  model = new m.ResultModel(data, {favourites: true, api});  // nothing chosen
  model.subscribe(() => notified++);
  // The other choices show the grouping's representative, in the grouping's order
  model.setState({...model.state, by: "clearance"});
  out.byClearance = {shown: model.groups.map((g) => model.shownOf(g) === g.rep).every(Boolean),
                     ordered: model.groups.every((g) => model.membersOf(g) === g.members)};
  model.setState({...model.state, by: "longest", distance: 7});
  out.longest = model.groups.map(keys);
  model.setState({...model.state, by: m.BY_MEAN, distance: data.distance});
  model.setList({...model.list, sort: "clr", desc: false});
  out.byClr = model.rows.map((r) => r.line.clr);
  model.setList({...model.list, sort: "len", desc: true});
  // Filters before grouping, the group size after it
  const lenMin = out.rowLen[Math.floor(out.rowLen.length / 2)];
  model.setFilters({...model.filters, lenMin});
  out.filtered = model.groups.map(keys);
  model.setFilters({...m.NO_FILTERS, groupMin: 3});
  out.groupMin = model.groups.map(keys);
  model.clearFilters();
  model.setState({...model.state, showOver: false});
  out.clearOnly = model.groups.map(keys);
  model.setState({...model.state, showOver: true, group: false});
  out.ungrouped = model.baseRows.map((r) => keys(r.group)[0]);  // the map's order
  model.setState({...model.state, group: true});
  // next / prev walk the rows
  const walk = [];
  model.next(); walk.push(model.position);
  model.next(); walk.push(model.position);
  model.prev(); walk.push(model.position);
  walk.push(model.prev(), model.position);
  out.walk = walk;
  out.first = model.selected.group === model.rows[0].group;
  // Choosing a line of a group keeps the groups; the selection follows it
  const big = model.rows.findIndex((r) => r.n >= 3);
  const group = model.rows[big].group, before = JSON.stringify(model.groups.map(keys));
  model.select(group);
  const third = model.membersOf(group)[2];
  model.choose(group, third);
  out.choose = {same: JSON.stringify(model.groups.map(keys)) === before, variant: model.variantIndex(),
                selected: model.selected.line === third, row: model.rows[big].line === third};
  // A link to a line: found, chosen and selected in its group; hidden by filters: a note, its action clears them
  const multi = model.groups.filter((g) => g.members.length > 1)[1];
  const linked = model.membersOf(multi)[1], link = "#line=" + model.lineLink(linked);
  model.select(null);
  const found = model.openLinked(link);
  out.link = {found: found === linked, selected: model.selected.line === linked, variant: model.variantIndex(),
              unknown: model.openLinked("#line=1,2,3,4"), unknownNote: model.note.text};
  model.setFilters({...model.filters, lenMin: linked.len + 0.5});
  out.hidden = {found: model.openLinked(link), note: model.note.text};
  model.note.onAction();
  out.hidden.after = model.selected.line === linked && model.filters.lenMin === null;
  // Favourites: the favourite of a group is shown, "only favourites", a refused change rolled back
  favourites = [model.lineLink(model.groups.find((g) => g.members.length > 1).members[1])];
  model = new m.ResultModel(data, {favourites: true, api});  // its own lines
  await tick();
  const fav = model.linkedLine(favourites[0]);
  const g0 = model.groupOf(fav);
  out.fav = {on: model.favouritesOn, shown: model.shownOf(g0) === fav, isFav: model.isFavourite(fav),
             asFav: model.shownAsFavourite(g0)};
  model.setFilters({...model.filters, favOnly: true});
  out.favOnly = model.groups.map(keys);
  model.setFilters({...model.filters, favOnly: false});
  const other = model.groups.find((g) => !g.members.includes(fav)).rep;
  refuse = true;
  const saving = model.toggleFavourite(other);
  out.optimistic = model.isFavourite(other);
  await saving;
  out.rolledBack = {fav: model.isFavourite(other), note: model.note.text};
  refuse = false;
  await model.toggleFavourite(fav);
  out.unmarked = {fav: model.isFavourite(fav), stillShown: model.shownOf(model.groupOf(fav)) === fav};
  // A profile closed with × comes back when the spot is selected again
  model.select(model.rows[0].group);
  model.closeProfile();
  out.profileClosed = [model.profileClosed];
  model.select(model.rows[0].group);
  out.profileClosed.push(model.profileClosed);
  // Folders: where a favourite is, a new folder, a line marked into it, a favourite moved to the top level
  const changes = [], made = [];
  const folderApi = {...api,
    loadFavourites: async () => ({lines: [favourites[0]], in: {[favourites[0]]: 5},
                                  folders: [{id: 5, parent_id: null, name: "Trips", created: ""}]}),
    saveFavourite: async (run, l, on, folder) => { changes.push(["save", on, folder ?? null]); },
    moveFavourite: async (run, line, folder) => { changes.push(["move", folder]); },
    addFolder: async (name, parent) => { made.push([name, parent]); return 9; }};
  model = new m.ResultModel(data, {favourites: true, api: folderApi});
  await tick();
  const inTrips = model.linkedLine(favourites[0]);
  const plain = model.groups.find((g) => !g.members.includes(inTrips)).rep;
  out.folders = {of: model.folderOf(inTrips), path: model.tree.path(5), plain: model.folderOf(plain) === undefined};
  const nine = await model.newFolder(" Later ", 5);
  await model.saveTo(plain, nine);
  await model.saveTo(inTrips, null);
  out.folders.after = {made, changes, plain: model.folderOf(plain), trips: model.folderOf(inTrips),
                       path: model.tree.path(9)};
  // Profiles: saved ones as they are, others from the server
  const noProfile = Array.from({length: model.count}, (_, k) => model.lineAt(k)).find((l) => !l.prof);
  out.profile = noProfile ? (await model.profile(noProfile)).min[1] : null;
  out.notified = notified;
  console.log(JSON.stringify(out));
})();
"""


def test_result_model(tmp_path, clip_data):
    """result/model.ts on a real run: its groups and rows (Python's grouping,
    clear groups first), filters before grouping and the group size after, next/prev, choosing a variant,
    links to lines, favourites (shown in their group, only favourites, a refused change rolled back)."""
    text, data = clip_data
    rows = data["lines"]
    assert any(r[13] for r in rows) and not all(r[13] for r in rows)  # clear lines and lines over trees
    data_path = tmp_path / "data.json"
    data_path.write_text(text, encoding="utf-8")
    bundle = tmp_path / "model.cjs"
    subprocess.run(["node", "-e", "require('esbuild').buildSync({entryPoints: ['test/model_rows.ts'], bundle: true, "
                                  f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}}})"],
                   cwd=VIEWER, check=True)
    script = tmp_path / "model-test.cjs"
    script.write_text(f"const m = require({json.dumps(str(bundle))});\n{MODEL_SCRIPT}", encoding="utf-8")
    result = subprocess.run(["node", str(script), str(data_path)], capture_output=True, text=True,
                            encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    distance, by = data["distance"], data["by"]
    groups = _python_groups(rows, distance, by)
    assert out["groups"] == groups  # the spots are Python's grouping
    # A spot's lines by mean height (not known: last), then clearance, length, the row in the run
    at = {_key(r): k for k, r in enumerate(rows)}
    finite = lambda v: v is not None and math.isfinite(v)  # noqa: E731
    rank = lambda key: (0, -rows[at[key]][17]) if finite(rows[at[key]][17]) else (1, 0)  # noqa: E731
    by_mean = [sorted(g, key=lambda key: (*rank(key), -rows[at[key]][9], -rows[at[key]][8], at[key])) for g in groups]
    assert out["by"] == "mean" and out["ordered"] == by_mean
    assert out["shownLines"] == [g[0] for g in by_mean] != [g[0] for g in groups]  # not the representative
    # The list sorted by the shown line's mean height (the default), stable: equal values keep the groups' order
    assert out["list"] == {"sort": "hmean", "desc": True, "inView": False, "open": False}
    order = sorted(range(len(groups)), key=lambda k: rank(by_mean[k][0]))
    assert out["rows"] == [groups[k][0] for k in order] and out["rowsShown"] == [by_mean[k][0] for k in order]
    biggest = max(by_mean, key=len)  # the first of the largest
    assert out["stepped"] == biggest[:min(5, len(biggest))] and len(biggest) > 2
    assert out["also"] == {"biggest": len(biggest), "of": biggest[1:21], "first": biggest[1:21]}
    assert out["byClearance"] == {"shown": True, "ordered": True}
    assert out["shown"] == {"spots": len(groups), "lines": len(rows)}
    length = {_key(r): r[8] for r in rows}
    assert out["ranges"] == {"len": {"min": min(length.values()), "max": max(length.values())},
                             "group": {"min": 1, "max": max(len(g) for g in groups)}, "favourites": True}
    assert out["longest"] == _python_groups(rows, 7, "longest")
    assert out["byClr"] == sorted(out["byClr"])
    len_min = out["rowLen"][len(out["rowLen"]) // 2]
    assert out["filtered"] == _python_groups(rows, distance, by, lambda r: r[8] >= len_min) != groups
    assert out["groupMin"] == [g for g in groups if len(g) >= 3] and out["groupMin"]
    assert out["clearOnly"] == _python_groups(rows, distance, by, lambda r: not r[13])
    assert out["ungrouped"] == [_key(r) for r in rows if not r[13]] + [_key(r) for r in rows if r[13]]
    assert out["walk"] == [0, 1, 0, False, 0] and out["first"]
    assert out["choose"] == {"same": True, "variant": 2, "selected": True, "row": True}
    assert out["link"] == {"found": True, "selected": True, "variant": 1, "unknown": None,
                           "unknownNote": "The line of the link is not in this run."}
    assert out["hidden"] == {"found": None, "note": "The line of the link is hidden by the filters.", "after": True}
    assert out["fav"] == {"on": True, "shown": True, "isFav": True, "asFav": True}
    assert len(out["favOnly"]) == 1 and len(out["favOnly"][0]) == 1
    assert out["optimistic"] is True
    assert out["rolledBack"] == {"fav": False, "note": "The favourite was not saved: refused"}
    assert out["unmarked"] == {"fav": False, "stillShown": True}
    assert out["profileClosed"] == [True, False]
    assert out["folders"] == {"of": 5, "path": "Trips", "plain": True,
                              "after": {"made": [[" Later ", 5]], "changes": [["save", True, 9], ["move", None]],
                                        "plain": 9, "trips": None, "path": "Trips / Later"}}
    assert out["profile"] in (None, 3)
    assert out["notified"] > 10


def _rank_reference(h, z: float) -> int:
    """The percentile rank of height z in histogram h, as Python reads it: floor(100 * the share of the
    land at or below z's bin), in integers."""
    import numpy as np
    import hypsometry as hy
    k = int(np.clip((int(np.rint(z * 100)) - hy.LOW_CM) // hy.BIN_CM, 0, hy.BINS - 1))
    return int(h.counts[:k + 1].sum()) * 100 // h.n


def test_percentile_rank_matches_python(tmp_path):
    """types.ts percentileRank on the quantiles of hypsometry.statistics gives exactly Python's rank of a
    height in the histogram: random heights in centimetres with a plateau, heights below the lowest and above
    the highest, and each quantile and 1 cm either side of it."""
    import numpy as np
    import hypsometry as hy
    rng = random.Random(7)
    cm = [rng.randint(41_234, 128_765) for _ in range(5000)] + [80_000] * 3000 + [41_230, 128_770]
    heights = np.array(cm, np.float64) / 100
    h = hy.land_histogram(heights[None, :], np.ones((1, heights.size), bool))  # a grid of one row
    q = hy.statistics(h, 1.0)["quantiles"]
    zs = [c / 100 for c in rng.sample(cm, 300)] + [0.0, 412.0, 1287.71, 1300.0, 800.0, 799.99, 800.01]
    zs += [v + d for v in q for d in (-0.01, 0.0, 0.01)]
    found = run_ts(tmp_path, "types", f"""
const q = {json.dumps(q)};
console.log(JSON.stringify({json.dumps(zs)}.map((z) => m.percentileRank(z, q))));""")
    assert found == [_rank_reference(h, z) for z in zs]
    assert found[300] == 0 and found[303] == 100 and min(found) == 0 and max(found) == 100


FILTER_SCRIPT = r"""
const data = JSON.parse(require("fs").readFileSync(process.argv[2], "utf-8"));
const terrain = data.terrain;
const upper = (l) => Math.max(l.e1, l.e2);
const out = {};
const api = {loadFavourites: async () => [], saveFavourite: async () => {},
             profile: async () => ({d: [0, 5, 10], z: [terrain.quantiles[62] + 0.05, 1, terrain.quantiles[5]],
                                    min: [5, 3], water_m: 0, filled_m: 0})};
(async () => {
  const model = new m.ResultModel(data, {favourites: false, api, profiles: true});
  const lines = (m) => Array.from({length: m.count}, (_, k) => m.lineAt(k));
  out.pct = lines(model).map((l) => [l.pct1, l.pct2]);
  out.ranges = {elevHigh: model.ranges.elevHigh, pct: model.ranges.pct};
  const elevMax = lines(model).map(upper).sort((a, b) => a - b)[Math.floor(model.count / 2)];
  model.setFilters({...m.NO_FILTERS, elevMax});
  out.elevMax = {value: elevMax, shown: model.shown.lines, uppers: model.groups.flatMap((g) => g.members.map(upper))};
  model.setFilters({...m.NO_FILTERS, pctMin: 30});
  out.pctMin = model.shown.lines;
  model.setFilters({...m.NO_FILTERS, pctMax: 70});
  out.pctMax = model.shown.lines;
  // Another run without terrain statistics: its lines pass a percentile filter
  model.setFilters({...m.NO_FILTERS, pctMin: 30});
  model.addRun({id: "other", name: "Other", created: "2026-11-01T00:00:00+00:00", description: ""},
               {crs: data.crs, area: data.area, lines: data.lines.map((r) => r.slice(0, 25))});
  const other = model.others.get("other");
  out.withOther = {shown: model.shown.lines,
                   otherPct: Array.from({length: other.count}, (_, k) => model.lineAt(other.start + k)).map((l) => [l.pct1, l.pct2])};
  // A measured line: its ends' ranks with the run's terrain, null without
  const measured = await model.measure([49, 19], [49.001, 19.001]);
  out.measured = [measured.pct1, measured.pct2];
  const p = await api.profile();
  const bare = m.measuredLine([49, 19], [49.001, 19.001], p);
  out.bare = [bare.pct1, bare.pct2];
  // A run saved without the statistics
  const old = {...data};
  delete old.terrain;
  const oldModel = new m.ResultModel(old, {favourites: false, api});
  out.old = {pct: lines(oldModel).map((l) => [l.pct1, l.pct2]), range: oldModel.ranges.pct};
  oldModel.setFilters({...m.NO_FILTERS, pctMin: 30, pctMax: 40});
  out.old.shown = oldModel.shown.lines;
  // The details of a line
  const line = {...model.lineAt(0), pct1: 62, pct2: null};
  out.facts = m.lineFacts(line, 10).filter(([k]) => k.startsWith("Anchor ")).map(([, v]) => v);
  out.ordinals = [1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 62, 100, 111, 0].map(m.ordinal);
  console.log(JSON.stringify(out));
})();
"""


def test_elevation_and_percentile_filters(tmp_path, clip_data):
    """filters.ts and result/model.ts: the upper anchor's bound, the anchors' percentiles in the run's area
    (types.ts percentileRank of data.js `terrain`), lines of a run without the statistics (another run shown, a
    run saved before them) passing a percentile filter, a measured line's percentiles, and lineFacts' text."""
    import numpy as np
    import hypsometry as hy
    _, data = clip_data
    rows = data["lines"]
    # The run's terrain from its anchors' heights: percentiles spread over the lines
    heights = np.array([r[11] for r in rows] + [r[12] for r in rows], np.float64)
    h = hy.land_histogram(heights[None, :], np.ones((1, heights.size), bool))  # a grid of one row
    data = {**data, "terrain": hy.statistics(h, 1.0)}
    data_path = tmp_path / "data.json"
    data_path.write_text(json.dumps(data), encoding="utf-8")
    entry = tmp_path / "entry.ts"
    src = os.path.join(VIEWER, "src").replace("\\", "/")
    entry.write_text(f'export * from "{src}/../test/model_rows";\nexport {{ lineFacts, ordinal }} from '
                     f'"{src}/result/view/LineDetails";\n', encoding="utf-8")
    bundle = tmp_path / "filters.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: [{json.dumps(str(entry))}], "
                                  "bundle: true, format: 'cjs', platform: 'node', "
                                  "loader: {'.png': 'dataurl', '.svg': 'text', '.woff2': 'empty'}, "  # fonts: not in Node
                                  f"outfile: {json.dumps(str(bundle))}}})"], cwd=VIEWER, check=True)
    script = tmp_path / "filters-test.cjs"
    # LineDetails' imports read the page's meta tags when loaded
    script.write_text("globalThis.document = {querySelector: () => null};\n"
                      f"const m = require({json.dumps(str(bundle))});\n{FILTER_SCRIPT}", encoding="utf-8")
    result = subprocess.run(["node", str(script), str(data_path)], capture_output=True, text=True,
                            encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    pct = [[_rank_reference(h, r[11]), _rank_reference(h, r[12])] for r in rows]
    assert out["pct"] == pct and len({p for pair in pct for p in pair}) > 10
    uppers = [max(r[11], r[12]) for r in rows]
    assert out["ranges"] == {"elevHigh": {"min": min(uppers), "max": max(uppers)},
                             "pct": {"min": min(map(min, pct)), "max": max(map(max, pct))}}
    elev = out["elevMax"]
    assert elev["shown"] == sum(u <= elev["value"] for u in uppers) < len(rows)
    assert sorted(elev["uppers"]) == sorted(u for u in uppers if u <= elev["value"])
    assert out["pctMin"] == sum(min(p) >= 30 for p in pct) < len(rows)
    assert out["pctMax"] == sum(max(p) <= 70 for p in pct) < len(rows)
    assert out["withOther"] == {"shown": out["pctMin"] + len(rows), "otherPct": [[None, None]] * len(rows)}
    q = data["terrain"]["quantiles"]
    assert out["measured"] == [_rank_reference(h, q[62] + 0.05), _rank_reference(h, q[5])] and out["measured"][0] >= 62
    assert out["bare"] == [None, None]
    assert out["old"] == {"pct": [[None, None]] * len(rows), "range": None, "shown": len(rows)}
    assert out["facts"][0].endswith(f" · {rows[0][11]:.1f} m (62nd percentile)")
    assert out["facts"][1].endswith(f" · {rows[0][12]:.1f} m (percentile not known)")
    assert out["ordinals"] == ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "62nd",
                               "100th", "111th", "0th"]


# Columns in the page (docs/line-volume/spec-store.md 1.2, store wave 1): the bundle of types, keys, filters, grouping
# and the model, for the scripts below
def _columns_bundle(tmp_path):
    entry = tmp_path / "columns_entry.ts"
    src = os.path.join(VIEWER, "src").replace("\\", "/")
    entry.write_text(f'export * from "{src}/../test/model_rows";\n'
                     f'export {{ lineCoords }} from "{src}/keys";\nexport {{ groupLines }} from "{src}/grouping";\n'
                     f'export {{ formatValue, sortKey, sortRows }} from "{src}/list";\n'
                     f'export {{ passes, range, needClass, liftNeed, dh, lowerAnchor, upperAnchor, wallAngle, prominence, '
                     f'drop }} from "{src}/filters";\n', encoding="utf-8")
    bundle = tmp_path / "columns.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: [{json.dumps(str(entry))}], "
                                  "bundle: true, format: 'cjs', platform: 'node', "
                                  f"outfile: {json.dumps(str(bundle))}}})"], cwd=VIEWER, check=True)
    return bundle


def _run_node(tmp_path, bundle, script: str, *args):
    path = tmp_path / "columns-test.cjs"
    path.write_text(f"const m = require({json.dumps(str(bundle))});\n{script}", encoding="utf-8")
    result = subprocess.run(["node", str(path), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                            timeout=300)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


COLUMNS_SCRIPT = r"""
const data = JSON.parse(require("fs").readFileSync(process.argv[2], "utf-8"));
// Every Line value from the columns is the very value of toLine of its row (Object.is: -0, NaN and null too), the
// cursor reads the same, and keys.lineCoords gives the same key
function compare(rows, terrain, ends) {
  const cols = m.lineColumns(rows, terrain, ends), bad = [], cursor = new m.LineCursor(cols);
  rows.forEach((row, i) => {
    const want = m.toLine(row, undefined, terrain, ends), got = m.lineAt(cols, i);
    if (JSON.stringify(Object.keys(got)) !== JSON.stringify(Object.keys(want))) bad.push([i, "keys"]);
    cursor.i = i;
    for (const k of Object.keys(want)) {
      // a row of before 2026-10-27 has its profile where hmax is now: toLine reads that object, the columns NaN
      const expected = k === "hmax" && want[k] !== null && typeof want[k] === "object" ? NaN : want[k];
      if (!Object.is(got[k], expected)) bad.push([i, k, String(want[k]), String(got[k])]);
      if (k !== "prof" && k !== "run" && !Object.is(cursor[k], expected)) bad.push([i, "cursor " + k, String(want[k]), String(cursor[k])]);
    }
    if (m.lineCoords(got) !== m.lineCoords(want) || m.lineCoords(cursor) !== m.lineCoords(want)) bad.push([i, "coords"]);
  });
  const types = {};
  for (const [k, v] of Object.entries(cols)) if (v && v.values) types[k] = v.values.constructor.name;
  return {bad: bad.slice(0, 20), n: rows.length, length: cols.length, types};
}
const out = {clip: compare(data.lines, data.terrain, data.ends)};
// Hard values: null, -0, NaN, Infinity, more decimals than map_rows writes, a value too large for 32 bits (the column
// then holds doubles from that row on, the rows before read back as they were); rows of lines.js (no profile), with a
// null profile, the end values named by "ends" in either order, the square rule's count
const base = [50.1234567, 19.7654321, 50.2, -0.0000001, 1.5, 2.25, 3.125, 4, 120.5, 1.25, null, 330.12, 328.5, false,
              0, 0, 15, 9.5, 20, 12, 30, 3.1, null, 30, null];
const profile = {d: [0, 120.5], z: [330, 328.5], min: [60, 1.25], water_m: 0, filled_m: 0};
const set = (row, k, v) => { const r = row.slice(); r[k] = v; return r; };
const hard = [
  base.concat([profile]), set(base, 10, -0).concat([null]), set(set(base, 10, 0), 17, NaN).concat([null]),
  set(base, 19, NaN).concat([profile]), set(set(base, 21, -0), 23, 0).concat([null]), set(base, 10, 2.5).concat([null]),
  set(base, 11, 330.123).concat([null]), set(base, 14, 1e12).concat([null]), set(base, 17, Infinity).concat([null]),
  set(base, 0, 50.12345678).concat([null]), set(base, 10, -0).concat([null]), set(base, 22, NaN).concat([null]),
  set(base, 13, true).concat([profile]), set(base, 18, 100).concat([null]), set(base, 24, -12.5).concat([null]),
];
out.hard = compare(hard, null, ["lift_needed", "lift_no_zone"]);
const terrain = {mean: 330, km2: 1, quantiles: Array.from({length: 101}, (_, p) => 320 + p / 5)};
const ended = [base.concat([0.75, 3.5, profile]), base.concat([0, -0, null]), base.concat([null, 1.5]), base.concat([1.25, 2.5, 37]),
               base.concat([0.5]), base, base.concat([profile])];
out.ends = compare(ended, terrain, ["lift_needed", "lift_no_zone"]);
out.swapped = compare(ended, terrain, ["lift_no_zone", "lift_needed"]);
out.counted = compare([base.concat([37, profile]), base.concat([37]), base.concat([0.75, 3.5, 1, null]), base.concat([profile])],
                      null, ["lift_needed", "lift_no_zone", "stands_for"]);
out.alone = compare([base.concat([37, profile]), base.concat([1])], null, ["stands_for"]);
out.empty = compare([], null, undefined);
// Rows of runs saved before 2026-10-27: 16 values (lines.js) or 16 and the profile (data.js), nothing from hmax on
const old = base.slice(0, 16);
out.short = compare([old.concat([profile]), old.concat([null]), old, set(old, 10, -0).concat([profile]),
                     old.concat([profile]).slice(0, 15)], terrain, undefined);
out.shortValues = (() => { const c = m.lineColumns([old.concat([profile])], null, undefined), l = m.lineAt(c, 0);
                           return [l.hmax, l.hmean === undefined, l.angle1 === undefined, l.prom1 === undefined, l.prof]; })();
// The integer columns narrow to what holds the values; the grouping's values stay doubles
const narrow = m.lineColumns([set(base, 18, 100).concat([null]), set(base, 18, 0).concat([null])], null, []);
out.narrow = {highPct: narrow.highPct.values.constructor.name, e1: narrow.e1.values.constructor.name,
              len: narrow.len.values.constructor.name, lat1: narrow.lat1.values.constructor.name};
console.log(JSON.stringify(out));
"""


def test_columns_give_the_rows_values(tmp_path, clip_data):
    """types.ts lineColumns / lineAt / LineCursor: every value of every line of the clip's run, and of rows with the
    hard values (null, -0, NaN, Infinity, more decimals, a value too large for an integer column, rows with and without
    a profile, the end values named in either order, the square rule's count), reads back from the columns as toLine
    reads it from the row (Object.is), and keys.lineCoords (the favourites' and links' key) is the same."""
    text, data = clip_data
    data_path = tmp_path / "data.json"
    data_path.write_text(text, encoding="utf-8")
    out = _run_node(tmp_path, _columns_bundle(tmp_path), COLUMNS_SCRIPT, data_path)
    for case in ("clip", "hard", "ends", "swapped", "counted", "alone", "empty", "short"):
        assert out[case]["bad"] == [], (case, out[case]["bad"])
    assert out["clip"]["n"] == out["clip"]["length"] == len(data["lines"]) > 100
    assert out["empty"]["length"] == 0
    types = out["clip"]["types"]
    for name in ("x1", "y1", "x2", "y2", "len", "clr", "hmax"):  # values used for grouping: unrounded
        assert types[name] == "Float64Array", name
    assert types["lat1"] == types["lon2"] == "Int32Array" and types["highPct"] in ("Int16Array", "Int8Array")
    assert out["hard"]["types"]["e1"] == out["hard"]["types"]["water"] == out["hard"]["types"]["lat1"] == "Float64Array"
    assert out["narrow"] == {"highPct": "Int16Array", "e1": "Int32Array", "len": "Float64Array", "lat1": "Int32Array"}
    assert out["shortValues"] == [None, True, True, True, None]  # hmax NaN (JSON null), the rest undefined, no profile


OLD_RUN_SCRIPT = r"""
const data = JSON.parse(require("fs").readFileSync(process.argv[2], "utf-8"));
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const model = new m.ResultModel(data, {favourites: false, api});
// today's way: a Line of every row, as main read them (values past a short row's end undefined)
const objects = data.lines.map((r) => m.toLine(r, undefined, data.terrain, data.ends));
const key = (l) => m.lineCoords(l);
const count = (f) => objects.filter((l) => m.passes(l, {...m.NO_FILTERS, ...f}, data.lift)).length;
const shown = (f) => { model.setFilters({...m.NO_FILTERS, ...f}); return model.shown.lines; };
const out = {
  list: ["angle", "highPct", "hmean", "prom", "drop", "hmax"].map((k) => m.formatValue(m.sortKey(k), model.rows[0])),
  ranges: {angle: model.ranges.angle, highPct: model.ranges.highPct, hmean: model.ranges.hmean, prom: model.ranges.prom,
           drop: model.ranges.drop, hmax: model.ranges.hmax},
  counts: [{angleMax: 45}, {highPctMin: 0}, {meanMin: 0}, {heightMin: 0}, {promMin: 0}, {dropMin: 0}, {lenMin: 0}]
    .map((f) => [shown(f), count(f)]),
};
model.setFilters({...m.NO_FILTERS});
for (const by of ["clearance", "height", "longest"]) {
  model.setState({...model.state, by});
  out[by] = JSON.stringify(model.groups.map((g) => g.members.map(key)))
    === JSON.stringify(m.groupLines(objects, data.distance, by).map((g) => g.members.map(key)));
}
out.n = objects.length;
console.log(JSON.stringify(out));
"""


def test_old_runs_from_columns(tmp_path, clip_data):
    """A run saved before 2026-10-27 (rows of 16 values and the profile, nothing from the webbing's height on) opens
    from columns as main showed it from the rows: the list shows "–" for the values it lacks, the filters offer no
    range of them, a limit on them gives main's counts (none passes), and the spots of every rank are main's."""
    text, data = clip_data
    old = {k: v for k, v in data.items() if k not in ("terrain", "shore", "ends", "end_zone", "lift", "square", "found")}
    old["lines"] = [row[:16] + [row[-1]] for row in data["lines"]]
    data_path = tmp_path / "data.json"
    data_path.write_text(json.dumps(old), encoding="utf-8")
    out = _run_node(tmp_path, _columns_bundle(tmp_path), OLD_RUN_SCRIPT, data_path)
    assert out["list"] == ["–"] * 6
    assert out["ranges"] == {"angle": None, "highPct": None, "hmean": None, "prom": None, "drop": None, "hmax": None}
    for got, want in out["counts"]:
        assert got == want
    assert out["counts"][0] == [0, 0] and out["counts"][1] == [0, 0] and out["counts"][-1] == [out["n"], out["n"]]
    assert out["clearance"] and out["height"] and out["longest"]


BY_MEAN_SCRIPT = r"""
// Made-up lines with ties of the mean height, the clearance and the length and with unknown means (NaN, null):
// under "Highest on average" (the default) each spot's shown line, its lines' order and the rows' order from the
// columns against main's way (Line objects: the best by byMean with the row in the run, the members sorted by it)
const rows = [];
let seed = 11;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pick = (values) => values[Math.floor(rnd() * values.length)];
for (let i = 0; i < 3000; i++) {
  const cx = (i % 12) * 300, x1 = cx + rnd() * 40, y1 = rnd() * 40, x2 = x1 + 120 + rnd() * 40, y2 = y1 + rnd() * 40;
  const ll = (x, y) => [Number((50 + y / 111000).toFixed(7)), Number((19 + x / 71000).toFixed(7))];
  const [lat1, lon1] = ll(x1, y1), [lat2, lon2] = ll(x2, y2);
  rows.push([lat1, lon1, lat2, lon2, x1, y1, x2, y2, pick([120, 130, 140]), pick([1.5, 2, 2.5]), null, 300, 301, i % 9 === 0,
             0, 0, 20, pick([25.5, 25.5, 30, 12.25, NaN, null]), 50, 10, 10, null, null, null, null, null]);
}
const data = {run: {id: "r", name: "r", created: "", description: ""}, center: [50, 19], area: null, crs: "EPSG:2180",
              ortho: null, distance: 20, by: "clearance", model: "sag", rigging: {}, slope: 0, leash_fall: 0, high_above: 20,
              max_zoom: 19, lines: rows};
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const model = new m.ResultModel(data, {favourites: false, api});
const objects = rows.map((r) => m.toLine(r)), row = new Map(objects.map((l, k) => [l, k]));
const compare = m.byMean((l) => row.get(l)), key = (l) => m.lineCoords(l);
const groups = m.groupLines(objects, data.distance, data.by);
const best = groups.map((g) => g.members.length < 2 ? g.rep : g.members.reduce((a, b) => compare(b, a) < 0 ? b : a));
const order = groups.map((g) => g.members.length < 2 ? g.members : g.members.slice().sort(compare));
const baseRows = groups.map((g, k) => ({line: best[k], n: g.members.length, group: g}))
  .sort((a, b) => +a.group.rep.over - +b.group.rep.over);
const sorted = m.sortRows(baseRows, m.sortKey(model.list.sort), model.list.desc).map((r) => key(r.line));
const out = {
  by: model.state.by, spots: [model.groups.length, groups.length],
  several: groups.filter((g) => g.members.length > 1).length,
  shown: JSON.stringify(model.groups.map((g) => key(model.shownOf(g)))) === JSON.stringify(best.map(key)),
  order: JSON.stringify(model.groups.map((g) => model.membersOf(g).map(key))) === JSON.stringify(order.map((o) => o.map(key))),
  rows: JSON.stringify(model.rows.map((r) => key(r.line))) === JSON.stringify(sorted),
  notRep: best.some((l, k) => l !== groups[k].rep),
  unknown: objects.filter((l) => !Number.isFinite(l.hmean)).length,
};
console.log(JSON.stringify(out));
"""


def test_by_mean_from_columns_as_from_rows(tmp_path):
    """"Highest on average" (the default "Show per spot") from the columns as main's from Line objects, on made-up
    lines with ties of the mean height, clearance and length and with unknown means: every spot's shown line, its
    lines' order (the stepper, the unfolded row, `&also=`) and the rows' order are equal."""
    out = _run_node(tmp_path, _columns_bundle(tmp_path), BY_MEAN_SCRIPT)
    assert out["by"] == "mean" and out["spots"][0] == out["spots"][1] and out["several"] > 50
    assert out["unknown"] > 500 and out["notRep"]
    assert out["shown"] and out["order"] and out["rows"]


MODEL_COLUMNS_SCRIPT = r"""
const data = JSON.parse(require("fs").readFileSync(process.argv[2], "utf-8"));
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const model = new m.ResultModel(data, {favourites: false, api});
const out = {made: [model.madeLines, model.groups.length, model.count, model.data.columns.length]};
// The reference: today's way, a Line object of every row, filtered and grouped as objects
const objects = data.lines.map((r) => m.toLine(r, undefined, data.terrain, data.ends));
const key = (l) => m.lineCoords(l);
const mid = (f) => { const v = objects.map(f).filter((x) => x !== null && !Number.isNaN(x)).sort((a, b) => a - b); return v[Math.floor(v.length / 2)]; };
const cases = {
  none: {}, lenMin: {lenMin: mid((l) => l.len)}, lenMax: {lenMax: mid((l) => l.len)}, clrMin: {clrMin: mid((l) => l.clr)},
  clrNMin: {clrNMin: mid((l) => l.clrN)}, dhMax: {dhMax: mid(m.dh)}, elevMin: {elevMin: mid(m.lowerAnchor)},
  elevMax: {elevMax: mid(m.upperAnchor)}, pctMin: {pctMin: 30}, pctMax: {pctMax: 70}, heightMin: {heightMin: mid((l) => l.hmax)},
  meanMin: {meanMin: mid((l) => l.hmean)}, highPctMin: {highPctMin: mid((l) => l.highPct)}, angleMax: {angleMax: mid(m.wallAngle)},
  promMin: {promMin: mid((l) => m.prominence(l, Math.max))}, promBothMin: {promBothMin: mid((l) => m.prominence(l, Math.min))},
  dropMin: {dropMin: mid(m.drop)}, water: {water: "water"}, land: {water: "land"}, hideFilled: {hideFilled: true},
  liftMax: {liftMax: 1}, liftNoZone: {liftMax: 1, liftNoZone: true}, hideNeedLift: {hideNeedLift: true},
  hideNeedNone: {hideNeedNone: true, hideNeedZone: true}, groupMin: {groupMin: 3},
};
out.cases = {};
for (const [name, set] of Object.entries(cases)) {
  const f = {...m.NO_FILTERS, ...set};
  model.setFilters(f);
  const passing = objects.filter((l) => m.passes(l, f, data.lift));
  let groups = m.groupLines(passing, data.distance, data.by);
  if (f.groupMin !== null) groups = groups.filter((g) => g.members.length >= f.groupMin);
  const want = {shown: {spots: groups.length, lines: groups.reduce((n, g) => n + g.members.length, 0)},
                groups: groups.map((g) => [key(g.rep)].concat(g.members.map(key)))};
  const got = {shown: model.shown, groups: model.groups.map((g) => [key(g.rep)].concat(g.members.map(key)))};
  out.cases[name] = {same: JSON.stringify(got) === JSON.stringify(want), lines: got.shown.lines, total: objects.length};
}
model.setFilters({...m.NO_FILTERS});
// Ungrouped: every line its own spot, clear ones first, in their order
model.setState({...model.state, group: false});
const ungrouped = objects.filter((l) => !l.over).concat(objects.filter((l) => l.over)).map(key);
out.ungrouped = JSON.stringify(model.baseRows.map((r) => key(r.line))) === JSON.stringify(ungrouped);
model.setState({...model.state, group: true});
// The filters' ranges, the rigging classes and the A-frame counts against the objects'
const r = (f) => m.range(objects, f), both = (a, b) => a && b ? {min: Math.min(a.min, b.min), max: Math.max(a.max, b.max)} : a || b;
const finite = (v) => isFinite(v) ? v : null;
const want = {len: r((l) => l.len), clr: r((l) => l.clr), clrN: r((l) => l.clrN), dh: r(m.dh), elev: r(m.lowerAnchor),
              elevHigh: r(m.upperAnchor), pct: both(r((l) => l.pct1), r((l) => l.pct2)), hmax: r((l) => l.hmax),
              hmean: r((l) => l.hmean), highPct: r((l) => l.highPct), angle: r(m.wallAngle),
              prom: r((l) => finite(m.prominence(l, Math.max))), drop: r((l) => finite(m.drop(l))),
              water: objects.some((l) => l.water > 0), filled: objects.some((l) => l.filled > 0)};
const got = Object.fromEntries(Object.keys(want).map((k) => [k, model.ranges[k]]));
out.ranges = {same: JSON.stringify(got) === JSON.stringify(want), got};
const needs = [0, 0, 0];
objects.forEach((l) => { const k = m.needClass(l); if (k !== null) needs[k]++; });
out.needs = [model.needCounts(), needs];
out.liftCount = [[model.liftCount(1, false), model.liftCount(0.5, true)],
                 [objects.filter((l) => { const v = m.liftNeed(l, false); return v === null || v <= 1 + 1e-9; }).length,
                  objects.filter((l) => { const v = m.liftNeed(l, true); return v === null || v <= 0.5 + 1e-9; }).length]];
out.liftRange = model.ranges.lift;
out.found = [model.count, model.total, model.nClean + model.nOver];
// Another run in another coordinate system (Compare): grouped with this run's in a local plane around this run, as
// others.inLocalPlane did before (its arithmetic here), the groups holding each run's own lines; removed and shown
// again, the same groups
const other = {crs: "EPSG:other", area: data.area, terrain: null, ends: data.ends,
               lines: data.lines.slice(0, 400).map((r) => { const s = r.slice(0, -1); s[1] += 0.00001; s[3] += 0.00001; return s; })};
const info = {id: "other", name: "Other", created: "", description: ""};
const runKey = (l) => (l.run ? l.run.info.id : "this") + "|" + key(l);
const referenceGroups = () => {
  const run = {info, color: "#000"}, theirs = other.lines.map((r) => m.toLine(r, run, null, other.ends));
  const all = objects.concat(theirs), [lat0, lon0] = data.center;
  const k = Math.PI / 180 * 6371008.8, c = Math.cos(lat0 * Math.PI / 180);
  const planar = all.map((l) => ({...l, x1: (l.lon1 - lon0) * k * c, y1: (l.lat1 - lat0) * k,
                                  x2: (l.lon2 - lon0) * k * c, y2: (l.lat2 - lat0) * k}));
  const back = new Map(planar.map((p, i) => [p, all[i]]));
  return m.groupLines(planar, data.distance, data.by).map((g) => [g.rep, ...g.members].map((x) => runKey(back.get(x))));
};
const groupsNow = () => model.groups.map((g) => [g.rep, ...g.members].map(runKey));
model.addRun(info, other);
const wanted = JSON.stringify(referenceGroups()), first = JSON.stringify(groupsNow());
out.otherCrs = {same: first === wanted, total: model.total, spots: model.groups.length,
                mixed: model.groups.some((g) => g.members.some((l) => l.run) && g.members.some((l) => !l.run))};
model.removeRun("other");
out.removed = {total: model.total, others: model.others.size,
               same: JSON.stringify(model.groups.map((g) => [g.rep, ...g.members].map(runKey)))
                 === JSON.stringify(m.groupLines(objects, data.distance, data.by).map((g) => [g.rep, ...g.members].map(runKey)))};
model.addRun(info, other);
out.again = {same: JSON.stringify(groupsNow()) === wanted, start: model.others.get("other").start,
             groupAt: Array.from(model.groupAt.values()).reduce((n, a) => n + a.length, 0)};
// A run of no lines shares its start index with the next run shown: removing that one removes it, not the empty one
model.removeRun("other");
model.addRun({...info, id: "empty"}, {...other, lines: []});
model.addRun(info, other);
model.removeRun("other");
out.empty = {others: [...model.others.keys()], total: model.total, lines: model.shown.lines};
model.removeRun("empty");
out.emptyGone = {others: model.others.size, total: model.total};
console.log(JSON.stringify(out));
"""


def test_model_from_columns_as_from_rows(tmp_path, clip_data):
    """result/model.ts on columns against today's way (a Line of every row, filtered by filters.passes and grouped by
    groupLines as objects) on the clip's run with the end values and the square rule's count added: the same spots
    with the same lines (keys.lineCoords) and the same counts for every filter, without grouping, the same ranges,
    rigging classes and A-frame counts; a Line is made only for each spot's shown line when the model is built."""
    text, data = clip_data
    rng = random.Random(3)
    lines = []
    for row in data["lines"]:  # A-frame heights (with the zone at most without it) and a count before the profile
        needed = rng.choice([0, 0, 0.5, 1.25, 3.0])
        lines.append(row[:-1] + [needed, needed + rng.choice([0, 0, 1.5]), rng.randint(1, 40), row[-1]])
    run = {**data, "end_zone": 5, "lift": 2, "square": 5, "found": sum(r[-2] for r in lines),
           "ends": ["lift_needed", "lift_no_zone", "stands_for"], "lines": lines}
    data_path = tmp_path / "data.json"
    data_path.write_text(json.dumps(run), encoding="utf-8")
    out = _run_node(tmp_path, _columns_bundle(tmp_path), MODEL_COLUMNS_SCRIPT, data_path)
    made, spots, count, columns = out["made"]
    assert made == spots < count == columns == len(lines)
    for name, case in out["cases"].items():
        assert case["same"], name
    assert out["cases"]["none"]["lines"] == len(lines)
    trivial = {name: c["lines"] for name, c in out["cases"].items() if not 0 < c["lines"] < len(lines)}
    # the clip has no water, no filled gaps, no terrain statistics, and its median less prominent anchor is 0 m (all pass)
    assert set(trivial) <= {"none", "water", "land", "hideFilled", "pctMin", "pctMax", "promBothMin"}, trivial
    assert out["ungrouped"] is True
    assert out["ranges"]["same"], out["ranges"]["got"]
    assert out["needs"][0] == out["needs"][1] and sum(out["needs"][0]) == len(lines)
    assert out["liftCount"][0] == out["liftCount"][1]
    assert out["liftRange"] == {"lift": 2, "zone": 5, "needed": 3.0, "noZone": 4.5}
    assert out["found"] == [len(lines), len(lines), len(lines)]
    assert out["otherCrs"]["same"] and out["otherCrs"]["total"] == len(lines) + 400 and out["otherCrs"]["mixed"]
    assert out["removed"] == {"total": len(lines), "others": 0, "same": True}
    # an index is never given twice; the groups' index arrays are the lines shown, whatever was shown before
    assert out["again"] == {"same": True, "start": len(lines) + 400, "groupAt": len(lines) + 400}
    assert out["empty"] == {"others": ["empty"], "total": len(lines), "lines": len(lines)}
    assert out["emptyGone"] == {"others": 0, "total": len(lines)}


def _store_bundle(tmp_path):
    """The columns' bundle (_columns_bundle) with result/load.ts's store reader."""
    entry = tmp_path / "store_entry.ts"
    src = os.path.join(VIEWER, "src").replace("\\", "/")
    entry.write_text(f'export * from "{src}/../test/model_rows";\n'
                     f'export {{ lineCoords }} from "{src}/keys";\nexport {{ groupLines }} from "{src}/grouping";\n'
                     f'export {{ passes, range, dh, lowerAnchor, upperAnchor, wallAngle, prominence, drop }} '
                     f'from "{src}/filters";\n'
                     f'export {{ readStore, storedProfiles, storeOf, parseLoose, loadOtherRun, loadRun, loadRunLines, '
                     f'NewerStore, '
                     f'StoreFailed, TooLarge, STORE_FORMAT }} '
                     f'from "{src}/result/load";\n', encoding="utf-8")
    bundle = tmp_path / "store.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: [{json.dumps(str(entry))}], "
                                  "bundle: true, format: 'cjs', platform: 'node', "
                                  f"outfile: {json.dumps(str(bundle))}}})"], cwd=VIEWER, check=True)
    return bundle


def _store_head(lines, ends: bool, square: bool, nan_mean: bool = False) -> dict:
    """A head of mapping.map_head's keys for made-up lines (the A-frames' and the square rule's keys by
    mapping._ends), with terrain statistics (their mean NaN with nan_mean: Python's json writes NaN)."""
    params = {**({"end_zone": 5, "anchor_lift": 2} if ends else {}), **({"same_line_side": 5} if square else {})}
    run = {"params": params, "summary": {"found": int(lines.columns["stands_for"].sum()) if square else 0}}
    return {"run": {"id": "r", "name": "Żabi Koń „ß”", "created": "2026-11-15T10:00:00+00:00", "description": ""},
            "center": [49.2, 19.9], "area": {"type": "Polygon", "coordinates": [[[19.9, 49.2], [19.91, 49.2],
                                                                                  [19.91, 49.21], [19.9, 49.2]]]},
            "crs": "EPSG:2180", "ortho": None, "attribution": [], "distance": 20, "by": "clearance", "model": "sag",
            "rigging": {"pretension": 2.0, "stretch": 5.0, "webbing_weight": 60.0, "athlete_mass": 75.0,
                        "fall_zone": 6.0},
            "slope": 0.15, "leash_fall": 6, **mapping._ends(run), "high_above": 20, "max_zoom": 19,
            "terrain": {"mean": float("nan") if nan_mean else 412.5,
                        "quantiles": [round(-50 + 4.5 * p, 1) for p in range(101)], "km2": 1.5},
            "shore": None}


def _store_and_script(folder, lines, head) -> dict:
    """lines.arrow and profiles.arrow (linestore.write) and data.js (tests/old_scripts.py, the frozen writer of
    before store wave 4's item 5: the rows the tests read into columns) of one LineTable in `folder`; returns
    run.json's block "store"."""
    import linestore
    import old_scripts
    folder.mkdir(parents=True, exist_ok=True)
    block = linestore.write(str(folder), lines, head)
    heads = (old_scripts._script_head("window.FINDALINE_RUN", {**head, "lines": None}),
             old_scripts._script_head("window.X", {"lines": None}))
    old_scripts.write_map_scripts(lines, str(folder), heads, files=("data.js",))
    return block


@pytest.fixture(scope="module")
def store_cases(tmp_path_factory, clip_folder):
    """Runs of one LineTable each as a store and as data.js (folder by name): the hard floats of test_linestore
    (halfway cases, NaN, nulls, -0.0 in every integer column, -0.0 rows) plain, with the A-frames' columns, with the
    square rule's count and with both; one without a surface model (clrN missing everywhere, profiles without `s`);
    one whose values no int32 holds (float64 columns: e1 and prom1 at 3.4e38 and missing, hmean infinite; int64: e2
    at 10^8 m; uint64: a count beyond uint32); a run of no lines; and the clip's own run (store and data.js as the
    search wrote them)."""
    import numpy as np
    import linestore
    from test_linestore import _hard_lines, _profiles
    root = tmp_path_factory.mktemp("stores")
    rng = np.random.default_rng(7)
    n = 3000
    cases = {}
    for name, ends, square in (("plain", False, False), ("zone", True, False), ("square", False, True),
                               ("both", True, True)):
        lines = _hard_lines(n, ends, square, rng)
        lines.profiles = _profiles(n, rng)
        _store_and_script(root / name, lines, _store_head(lines, ends, square, nan_mean=name == "plain"))
        cases[name] = root / name
    lines = _hard_lines(n, False, False, rng)
    lines.columns["clearance_nmpt"][:] = np.nan
    bare = _profiles(n, rng)
    lines.profiles = {k: p for k, p in bare.items() if not isinstance(p, dict) and p.batch.s is None}
    _store_and_script(root / "nosurface", lines, _store_head(lines, False, False))
    cases["nosurface"] = root / "nosurface"
    lines = _hard_lines(n, True, True, rng)
    lines.profiles = _profiles(n, rng)
    lines.columns["elev_a1"][:3] = 3.4028234663852886e38
    lines.columns["prom1"][:3], lines.columns["prom1"][3:6] = 3.4028234663852886e38, np.nan
    lines.columns["height_mean"][7] = np.inf
    lines.columns["elev_a2"][:4] = [1e8, -1e8, 123456789.25, -0.001]
    lines.columns["stands_for"][:2] = [2 ** 40, 3]
    _store_and_script(root / "wide", lines, _store_head(lines, True, True))
    cases["wide"] = root / "wide"
    lines = _hard_lines(n, False, False, rng).take(np.zeros(0, dtype=np.int64))
    _store_and_script(root / "empty", lines, _store_head(lines, False, False))
    cases["empty"] = root / "empty"
    cases["clip"] = clip_folder
    assert all((folder / linestore.LINES_FILE).is_file() and (folder / "data.js").is_file() for folder in cases.values())
    return cases


STORE_SCRIPT = r"""
const fs = require("fs");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
// A file's bytes in an ArrayBuffer of their own, as an XHR gives them (a Buffer of Node's pool may start unaligned)
const bytes = (p) => { const b = fs.readFileSync(p), ab = new ArrayBuffer(b.length); new Uint8Array(ab).set(b); return ab; };
// data.js evaluated as the script it is (NaN, Infinity: JSON.parse refuses them)
const script = (p) => { const window = {}; new Function("window", fs.readFileSync(p, "utf-8"))(window); return window.FINDALINE_RUN; };
// Object.is for numbers (-0, NaN), the same keys (undefined ones left out), deeply
function same(a, b) {
  if (typeof a === "number" || typeof b === "number") return Object.is(a, b);
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return a === b;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = (o) => Object.keys(o).filter((k) => o[k] !== undefined).sort();
  if (JSON.stringify(keys(a)) !== JSON.stringify(keys(b))) return false;
  return keys(a).every((k) => same(a[k], b[k]));
}
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const key = (l) => m.lineCoords(l);
// Python's reading of each store (linestore.read): a store column's values by its name, NaN, ±Infinity and -0 as text
const reference = JSON.parse(fs.readFileSync(process.argv[3], "utf-8"));
const decode = (v) => v === "NaN" ? NaN : v === "Infinity" ? Infinity : v === "-Infinity" ? -Infinity : v === "-0" ? -0 : v;
const out = {};
for (const [name, folder] of Object.entries(cases)) {
  const linesBytes = bytes(folder + "/lines.arrow");
  const store = m.readStore(linesBytes, bytes(folder + "/profiles.arrow"));
  const data = script(folder + "/data.js"), cols = store.columns, bad = [], cursor = new m.LineCursor(cols);
  // every value the page reads is Python's (null where data.js wrote null for a missing value: NULL_WHEN_MISSING)
  const python = [];
  for (const [column, values] of Object.entries(reference[name])) {
    values.forEach((v, i) => {
      let want = decode(v);
      if (column === "over") want = want === true || want === 1;
      else if (m.NULL_WHEN_MISSING.includes(column) && Number.isNaN(want)) want = null;
      const got = m.lineAt(cols, i)[column];
      if (!Object.is(got, want)) python.push([i, column, String(want), String(got)]);
    });
  }
  // The view's keys (view B1: sectors, box, lengths) are in a new run's store only, not in its data.js, and so are
  // the view's columns as the reader hands them on (`view`, step 3b: test_view_columns.py says what it holds)
  const {columns, sectors, box, lengths, view, ...head} = store, {lines, ...want} = data;
  data.lines.forEach((row, i) => {
    const expected = m.toLine(row, undefined, data.terrain, data.ends), got = m.lineAt(cols, i);
    if (JSON.stringify(Object.keys(got)) !== JSON.stringify(Object.keys(expected))) bad.push([i, "keys"]);
    cursor.i = i;
    for (const k of Object.keys(expected)) {
      if (k === "prof") { if (!same(got.prof, expected.prof)) bad.push([i, "prof", JSON.stringify(expected.prof), JSON.stringify(got.prof)]); continue; }
      if (!Object.is(got[k], expected[k])) bad.push([i, k, String(expected[k]), String(got[k])]);
      if (k !== "run" && !Object.is(cursor[k], expected[k])) bad.push([i, "cursor " + k, String(expected[k]), String(cursor[k])]);
    }
    if (key(got) !== key(expected) || key(cursor) !== key(expected)) bad.push([i, "coords"]);
  });
  const types = {};
  for (const [k, v] of Object.entries(cols)) if (v && v.values) types[k] = v.values.constructor.name;
  // Without a copy: the columns are views of the downloaded bytes (only int64/uint64 ones are copied)
  const shared = Object.entries(cols).filter(([, v]) => v && v.values && v.values.length && v.values.buffer === linesBytes)
    .map(([k]) => k).concat(cols.over.buffer === linesBytes ? ["over"] : []);
  out[name] = {bad: bad.slice(0, 20), python: python.slice(0, 20), columns: Object.keys(reference[name]).length,
               n: data.lines.length, length: cols.length, head: same(head, want), types, shared,
               profiles: data.lines.filter((r) => r[r.length - 1] !== null && typeof r[r.length - 1] === "object").length};
  if (!data.lines.length) continue;
  // The page's model on the store and on data.js's rows (the columns of wave 1): the same spots, lines and counts
  // under every filter and every grouping, the same ranges
  const fromStore = new m.ResultModel(store, {favourites: false, api}), fromRows = new m.ResultModel(data, {favourites: false, api});
  const objects = data.lines.map((r) => m.toLine(r, undefined, data.terrain, data.ends));
  const mid = (f) => { const v = objects.map(f).filter((x) => x !== null && !Number.isNaN(x)).sort((a, b) => a - b); return v[Math.floor(v.length / 2)]; };
  // C1's 25 cases (test_model_from_columns_as_from_rows)
  const filters = {
    none: {}, lenMin: {lenMin: mid((l) => l.len)}, lenMax: {lenMax: mid((l) => l.len)}, clrMin: {clrMin: mid((l) => l.clr)},
    clrNMin: {clrNMin: mid((l) => l.clrN)}, dhMax: {dhMax: mid(m.dh)}, elevMin: {elevMin: mid(m.lowerAnchor)},
    elevMax: {elevMax: mid(m.upperAnchor)}, pctMin: {pctMin: 30}, pctMax: {pctMax: 70},
    heightMin: {heightMin: mid((l) => l.hmax)}, meanMin: {meanMin: mid((l) => l.hmean)},
    highPctMin: {highPctMin: mid((l) => l.highPct)}, angleMax: {angleMax: mid(m.wallAngle)},
    promMin: {promMin: mid((l) => m.prominence(l, Math.max))}, promBothMin: {promBothMin: mid((l) => m.prominence(l, Math.min))},
    dropMin: {dropMin: mid(m.drop)}, water: {water: "water"}, land: {water: "land"}, hideFilled: {hideFilled: true},
    liftMax: {liftMax: 1}, liftNoZone: {liftMax: 1, liftNoZone: true}, hideNeedLift: {hideNeedLift: true},
    hideNeedNone: {hideNeedNone: true, hideNeedZone: true}, groupMin: {groupMin: 3},
  };
  const state = (model) => JSON.stringify({shown: model.shown, count: model.count, groups: model.groups.map((g) => [key(g.rep)].concat(g.members.map(key)))});
  const differ = [];
  for (const [f, set] of Object.entries(filters)) {
    fromStore.setFilters({...m.NO_FILTERS, ...set});
    fromRows.setFilters({...m.NO_FILTERS, ...set});
    if (state(fromStore) !== state(fromRows)) differ.push(f);
  }
  fromStore.setFilters({...m.NO_FILTERS});
  fromRows.setFilters({...m.NO_FILTERS});
  for (const by of ["clearance", "height", "longest"]) {
    fromStore.setState({...fromStore.state, by});
    fromRows.setState({...fromRows.state, by});
    if (state(fromStore) !== state(fromRows)) differ.push(by);
  }
  if (JSON.stringify(fromStore.ranges) !== JSON.stringify(fromRows.ranges)) differ.push("ranges");
  out[name].model = {differ, cases: Object.keys(filters).length, spots: fromStore.groups.length, lines: fromStore.shown.lines};
}
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def clip_folder(tmp_path_factory):
    """The run folder of the Żabi Koń clip's run of clip_data (its own copy): data.js and the store the search
    wrote."""
    return _clip_folder(tmp_path_factory, "clipstore")


def _clip_folder(tmp_path_factory, name: str):
    """A copy of the folder of clip_data's run (the search runs once per session) with its data.js and lines.js
    beside its store, as the search wrote them before store wave 4 (tests/old_scripts.py): the rows these tests read
    into columns (viewer/test/rows.ts) as the reference of the page's store reader."""
    import clip_runs
    import old_scripts
    tests_data = os.path.join(REPO, "tests", "data")
    data = clip_runs.data_copy(tmp_path_factory, name, [
        "--elevation-file", os.path.join(tests_data, "zabi_kon_nmt.tif"),
        "--surface-file", os.path.join(tests_data, "zabi_kon_nmpt.tif"), "--northing", "254608",
        "--easting", "553966", "--radius", "150", "--water", "off", "--fill-gaps", "off", "--no-plot", "--yes",
        "--ortho", "never"])
    folder = next((data / "runs").glob("*/run.json")).parent
    if not (folder / "data.js").is_file():
        old_scripts.write_scripts(folder)
    return folder


def python_reference(cases: dict, tmp_path):
    """Python's reading of each case's store (linestore.read, Q5-3: the page's reference since store wave 4's item 5)
    as a JSON file for STORE_SCRIPT: {case: {the store's column: its values}}, NaN, ±Infinity and -0 as text."""
    import math
    import linestore

    def text(v):
        v = v.item() if hasattr(v, "item") else v
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v) or (v == 0 and math.copysign(1, v) < 0)):
            return "NaN" if math.isnan(v) else "-0" if v == 0 else ("Infinity" if v > 0 else "-Infinity")
        return v
    reference = {}
    for name, folder in cases.items():
        lines, _ = linestore.read(str(folder), profiles=False)
        reference[name] = {}
        for store_name, column, index, _, _ in linestore.COLUMNS:
            if column in lines.columns:
                values = lines.columns[column] if index is None else lines.columns[column][:, index]
                reference[name][store_name] = [text(v) for v in values]
    path = tmp_path / "reference.json"
    path.write_text(json.dumps(reference), encoding="utf-8")
    return path


def test_store_gives_the_rows_values(tmp_path, store_cases):
    """result/load.ts readStore: a run's store (lines.arrow, profiles.arrow) gives every value Python's reading of it
    gives (linestore.read: the reference since store wave 4's item 5, Q5-3), and every Line value, the profile
    and the head data.js of the same lines gives (Object.is: -0, NaN, null as data.js shows them: clrN, prom, drop
    null, hmean, highPct, angles NaN), the same keys.lineCoords (favourites, links), the columns as views of the
    downloaded bytes; the page's model on it gives data.js's spots, lines and counts under every filter and
    grouping, and its ranges: for the hard floats, the A-frames' columns, the square rule's count, a run without a
    surface model, values no int32 holds (float64, int64, uint64 columns), no lines, and the clip's run. Its data.js
    is made from the store (tests/old_runs.py), so the store's fidelity to the search is held by test_linestore's
    test_store_round_trip_of_the_clip (the in-memory clip reference), test_store_round_trip and
    test_units.py::test_saved_text_as_before."""
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps({name: str(folder).replace("\\", "/") for name, folder in store_cases.items()}),
                          encoding="utf-8")
    out = _run_node(tmp_path, _store_bundle(tmp_path), STORE_SCRIPT, cases_path, python_reference(store_cases, tmp_path))
    for name, case in out.items():
        assert case["python"] == [] and case["columns"] >= 25, (name, case["python"])
        assert case["bad"] == [], (name, case["bad"])
        assert case["head"], name
        assert case["n"] == case["length"], name
        if case["n"]:
            assert case["model"]["differ"] == [] and case["model"]["cases"] == 25, (name, case["model"])
            assert case["model"]["lines"] == case["n"], name
    assert out["empty"]["n"] == 0 and out["clip"]["n"] > 100 and out["clip"]["profiles"] > 10
    for name in ("plain", "zone", "square", "both", "nosurface", "wide"):
        assert out[name]["n"] == 3000 and out[name]["profiles"] > 500, name
    # the hard floats' -0.0 rows (negative_zero) and the nulls are read from the store, not from a copy
    for name in ("plain", "both", "clip"):
        types, shared = out[name]["types"], out[name]["shared"]
        assert types["x1"] == types["len"] == types["hmax"] == "Float64Array" and types["lat1"] == "Int32Array", name
        assert {"x1", "y1", "len", "clr", "hmax", "lat1", "lon2", "e1", "hmean", "over"} <= set(shared), (name, shared)
    assert out["both"]["types"]["stands_for"] == "Uint32Array"
    wide = out["wide"]["types"]
    assert wide["e1"] == wide["prom1"] == wide["hmean"] == "Float64Array"  # no integer holds them: float64 in the store
    assert wide["e2"] == wide["stands_for"] == "Float64Array"  # int64 and uint64: copied into doubles
    assert "e2" not in out["wide"]["shared"] and "e1" in out["wide"]["shared"]


NEWER_SCRIPT = r"""
const fs = require("fs");
const [linesPath, profilesPath] = process.argv.slice(2);
const bytes = (p) => { const b = fs.readFileSync(p), ab = new ArrayBuffer(b.length); new Uint8Array(ab).set(b); return ab; };
const out = {format: m.STORE_FORMAT};
try { m.readStore(bytes(linesPath), null); out.lines = "read"; } catch (e) { out.lines = [e.name, e.message]; }
try { m.storedProfiles(bytes(profilesPath)); out.profiles = "read"; } catch (e) { out.profiles = [e.name, e.message]; }
out.loose = m.parseLoose('{"a":NaN,"b":[Infinity,-Infinity,1.5],"c":"NaN and Infinity","d":"q\\"NaN"}');
out.looseText = [Number.isNaN(out.loose.a), out.loose.b[0], out.loose.b[1], out.loose.c, out.loose.d];
console.log(JSON.stringify({...out, loose: undefined}));
"""


def test_store_of_a_newer_format_is_refused(tmp_path, store_cases):
    """A store whose metadata says a higher format than the page reads (linestore.FORMAT + 1) is refused with
    the text "made by a newer Find-a-Line" (locales/en.json ui.result.newer_store), lines.arrow and profiles.arrow
    alike; a head with NaN or Infinity (Python's json writes them) is read as data.js's script reads it."""
    import pyarrow as pa
    import linestore
    paths = []
    for name in linestore.FILES:
        with pa.OSFile(str(store_cases["plain"] / name), "rb") as f:
            table = pa.ipc.open_file(f).read_all()
        meta = json.loads(table.schema.metadata[linestore.META_KEY])
        meta["format"] = linestore.FORMAT + 1
        table = table.replace_schema_metadata({linestore.META_KEY: json.dumps(meta).encode("utf-8")})
        path = tmp_path / name
        linestore._write_file(str(path), table)
        paths.append(path)
    out = _run_node(tmp_path, _store_bundle(tmp_path), NEWER_SCRIPT, *paths)
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        text = json.load(f)["ui.result.newer_store"]
    assert "made by a newer Find-a-Line" in text
    assert out["format"] == linestore.FORMAT
    assert out["lines"] == ["NewerStore", text] and out["profiles"] == ["NewerStore", text]
    assert out["looseText"] == [True, None, None, "NaN and Infinity", 'q"NaN']  # JSON.stringify writes ±Infinity as null


LOAD_PATHS_SCRIPT = r"""
const fs = require("fs");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
// A made-up XMLHttpRequest serving the cases' files (http://test/runs/<case>/<file>) with web.SIZE_HEADER; `gone`
// answers 404, `nothing` answers 200 with a null response (an ArrayBuffer the browser could not allocate), `broken`
// answers 500
const asked = [], gone = new Set(), nothing = new Set(), broken = new Set();
class FakeXHR {
  static HEADERS_RECEIVED = 2;
  open(method, url) { this.url = url; }
  setRequestHeader() {}
  getResponseHeader(name) { return name.toLowerCase() === "x-findaline-bytes" ? String(this.size) : null; }
  send() {
    asked.push(this.url.replace("http://test", ""));
    const [, run, file] = /\/runs\/([^/]+)\/([^/]+)$/.exec(this.url), path = cases[run] + "/" + file;
    setTimeout(() => {
      const b = fs.existsSync(path) && !gone.has(file) ? fs.readFileSync(path) : null;
      this.status = broken.has(file) ? 500 : b ? 200 : 404;
      const ab = new ArrayBuffer(b ? b.length : 0);
      if (b) new Uint8Array(ab).set(b);
      this.response = nothing.has(file) ? null : this.responseType === "text" ? (b ? b.toString("utf-8") : "") : ab;
      this.size = ab.byteLength;
      this.readyState = 2;
      this.onreadystatechange && this.onreadystatechange();
      this.onprogress && this.onprogress({loaded: ab.byteLength});
      this.onload({loaded: ab.byteLength});
    });
  }
}
globalThis.window = globalThis;
globalThis.XMLHttpRequest = FakeXHR;
globalThis.location = {protocol: "http:", href: "http://test/app/", origin: "http://test"};
globalThis.requestAnimationFrame = (f) => setTimeout(f, 0);
const block = {format: 1, lines: 0, bytes: 0, sha256: ""};
const info = (id, store) => ({id, name: id, created: "", description: "", ...(store ? {store} : {})});
// the page's list of runs (map.html's ../runs.js): every case listed with its block but "wide" (listed without it),
// "older" with a newer format
window.FINDALINE_RUNS = Object.keys(cases).filter((id) => id !== "older").map((id) => info(id, id === "wide" ? null : block))
  .concat([info("older", {...block, format: m.STORE_FORMAT + 1})]);
// the console's warnings (StoreFailed's detail: load.ts writes it once for every failed load)
const warned = [];
console.warn = (...args) => warned.push(args.join(" "));
const outcome = async (f) => {
  asked.splice(0);
  warned.splice(0);
  try { const d = await f(); return {ok: d.columns.length, asked: asked.splice(0), warned: warned.splice(0)}; }
  catch (e) { return {error: e.name, message: e.message, asked: asked.splice(0), warned: warned.splice(0)}; }
};
(async () => {
  const out = {};
  out.store = await outcome(() => m.loadRun("zone"));
  out.withoutBlock = await outcome(() => m.loadRun("wide"));  // listed without the block: its store asked for all the same
  gone.add("lines.arrow");
  out.linesGone = await outcome(() => m.loadRun("square"));  // a listed store whose lines.arrow is missing: no data.js
  out.compareGone = await outcome(() => m.loadOtherRun(info("square", block), "/runs/"));
  out.thumbGone = await outcome(() => m.loadRunLines("square", undefined, "/runs/"));  // a mini map's, unlisted
  gone.clear();
  gone.add("profiles.arrow");
  out.profilesGone = await outcome(() => m.loadRun("both"));
  gone.clear();
  nothing.add("lines.arrow");
  out.nullBody = await outcome(() => m.loadRun("plain"));    // the body's ArrayBuffer not allocated: too large
  nothing.clear();
  broken.add("lines.arrow");
  out.serverError = await outcome(() => m.loadRun("nosurface"));
  broken.clear();
  out.newer = await outcome(() => m.loadRun("older"));       // a newer store: refused
  out.texts = {tooLarge: new m.TooLarge().message, newer: new m.NewerStore().message};
  console.log(JSON.stringify(out));
})();
"""


def test_store_failures_and_fallbacks(tmp_path, store_cases):
    """load.ts over http with a made-up XMLHttpRequest: a run whose listed store is read asks for lines.arrow and
    profiles.arrow only, and so does a run listed without the block; a missing lines.arrow or profiles.arrow (404) is
    a StoreFailed (Compare's too) with no other file asked for (store wave 4's item 5: no data.js, no lines.js); a 200
    with a null response (the browser could not allocate the body) is TooLarge with its text; a server error is a
    StoreFailed; a newer format is refused without any download. A StoreFailed (a run's own, Compare's, a mini map's:
    loadRunLines) shows the catalogue's words and writes its detail to the console once."""
    cases = {name: str(folder).replace("\\", "/") for name, folder in store_cases.items()}
    cases["older"] = cases["plain"]
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps(cases), encoding="utf-8")
    out = _run_node(tmp_path, _store_bundle(tmp_path), LOAD_PATHS_SCRIPT, cases_path)
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        words = json.load(f)["ui.result.store_failed"]
    assert out["store"] == {"ok": 3000, "asked": ["/runs/zone/lines.arrow", "/runs/zone/profiles.arrow"], "warned": []}
    assert out["withoutBlock"] == {"ok": 3000, "asked": ["/runs/wide/lines.arrow", "/runs/wide/profiles.arrow"],
                                   "warned": []}
    # every failed store load writes its detail to the console once (load.ts StoreFailed): the run's own, Compare's,
    # a mini map's; the page shows the catalogue's words (the message)
    for name, run, why in (("linesGone", "square", "404"), ("compareGone", "square", "404"),
                           ("thumbGone", "square", "404"), ("profilesGone", "both", "404"),
                           ("serverError", "nosurface", "500")):
        assert out[name]["warned"] == [f"could not load the store of the run {run} ({why})"], (name, out[name])
        assert out[name]["message"] == words, (name, out[name])
    assert out["thumbGone"]["error"] == "StoreFailed" and out["thumbGone"]["asked"] == ["/runs/square/lines.arrow"]
    assert out["nullBody"]["warned"] == [] and out["newer"]["warned"] == []
    assert out["linesGone"]["error"] == "StoreFailed", out
    assert out["linesGone"]["asked"] == ["/runs/square/lines.arrow", "/runs/square/profiles.arrow"], out
    assert out["compareGone"]["error"] == "StoreFailed" and out["compareGone"]["asked"] == ["/runs/square/lines.arrow"]
    assert out["profilesGone"]["error"] == "StoreFailed", out
    assert out["profilesGone"]["asked"] == ["/runs/both/lines.arrow", "/runs/both/profiles.arrow"], out
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        too_large = json.load(f)["ui.result.too_large"]
    assert too_large == out["texts"]["tooLarge"] == "This result is too large for this browser."
    assert out["nullBody"]["error"] == "TooLarge" and out["nullBody"]["message"] == out["texts"]["tooLarge"]
    assert out["nullBody"]["asked"] == ["/runs/plain/lines.arrow", "/runs/plain/profiles.arrow"], out
    assert out["serverError"]["error"] == "StoreFailed", out
    assert out["serverError"]["asked"] == ["/runs/nosurface/lines.arrow", "/runs/nosurface/profiles.arrow"], out
    assert out["newer"] == {"error": "NewerStore", "message": out["texts"]["newer"], "asked": [], "warned": []}


COMPARE_GROUPS_SCRIPT = r"""
const fs = require("fs");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
const bytes = (p) => { const b = fs.readFileSync(p), ab = new ArrayBuffer(b.length); new Uint8Array(ab).set(b); return ab; };
const script = (p) => { const window = {}; new Function("window", fs.readFileSync(p, "utf-8"))(window); return window.FINDALINE_RUN; };
// lines.js: data.js's rows without the profile, with the head's values Compare reads
const rowsOf = (data) => ({crs: data.crs, area: data.area, terrain: data.terrain, ends: data.ends,
                           lines: data.lines.map((r) => r.slice(0, -1))});
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const info = (id) => ({id, name: id, created: "", description: ""});
const runKey = (l) => (l.run ? l.run.info.id : "this") + "|" + m.lineCoords(l);
const groupsOf = (model) => JSON.stringify(model.groups.map((g) => [g.rep, ...g.members].map(runKey)));
const here = script(cases.square + "/data.js");
// the other run as Compare reads it from its store (loadOtherRun: lines.arrow only) and, for the reference, its rows
const fromStore = m.readStore(bytes(cases.zone + "/lines.arrow"), null), fromRows = rowsOf(script(cases.zone + "/data.js"));
const model = new m.ResultModel(here, {favourites: false, api}), reference = new m.ResultModel(here, {favourites: false, api});
model.addRun(info("zone"), fromStore);
reference.addRun(info("zone"), fromRows);
const out = {total: [model.total, reference.total], same: groupsOf(model) === groupsOf(reference)};
model.removeRun("zone");
out.removed = groupsOf(model) === groupsOf(new m.ResultModel(here, {favourites: false, api}));
model.addRun(info("zone"), fromStore);  // ticked off and on again
out.again = groupsOf(model) === groupsOf(reference);
console.log(JSON.stringify(out));
"""


def test_compare_from_a_store_groups_as_from_its_rows(tmp_path, store_cases):
    """Compare's other run read from its store (the columns of lines.arrow, no profiles, as loadOtherRun gives them to
    model.addRun) gives the spots and lines it gives from its rows (lines.js); ticked off, this run's spots alone;
    ticked on again, the same spots."""
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(json.dumps({name: str(folder).replace("\\", "/") for name, folder in store_cases.items()}),
                          encoding="utf-8")
    out = _run_node(tmp_path, _store_bundle(tmp_path), COMPARE_GROUPS_SCRIPT, cases_path)
    assert out["total"] == [6000, 6000] and out["same"], out
    assert out["removed"] and out["again"], out


WHICH_FILE_SCRIPT = r"""
// runs.js as the server has it now (`listed`), loaded by a made-up script tag; each load counted
let listed = [], loads = [];
globalThis.window = globalThis;
globalThis.location = {protocol: "http:", href: "http://test/app/", origin: "http://test"};
globalThis.document = {
  createElement: () => ({remove() {}}),
  head: {appendChild(script) { setTimeout(() => { loads.push(script.src); window.FINDALINE_RUNS = listed; script.onload(); }); }},
};
const block = {format: 1, lines: 5, bytes: 100, sha256: "0123456789abcdef"};
const run = (id, store) => ({id, name: id, created: "", description: "", ...(store ? {store} : {})});
(async () => {
  const out = {};
  const ask = async (name, folder) => { loads = []; out[name] = {store: await m.storeOf(folder), loads: loads.slice()}; };
  listed = [run("a", block), run("b")];
  await ask("withStore", "/runs/a/");          // the list loaded once: its block
  await ask("without", "/runs/b/");            // the list the page has, without the block: its store asked for directly
  listed = [run("a", block), run("b"), run("new id", block)];
  await ask("savedSince", "/runs/new%20id/");  // not in the page's list: its store asked for, no list again
  await ask("unlisted", "../x/");             // another user's run (an administrator): the same
  await ask("shareLink", "/s/AbCdEf0123456789/");  // a share link: its runs.js lists no runs, none asked for
  window.FINDALINE_RUNS = [run("own", block)];    // map.html's own ../runs.js, loaded before the bundle
  await ask("ownList", "/runs/own/");
  console.log(JSON.stringify(out));
})();
"""


def test_which_file_a_run_is_read_from(tmp_path):
    """load.ts storeOf, by the run's folder (store wave 4's item 5: no data.js): a run is read from the store its entry
    in the page's list of runs (beside its folder) names with run.json's block "store"; a run listed without it, a run
    the list does not name (saved since the page loaded it, another user's run an administrator opens) and a share
    link (/s/<token>/: its runs.js lists no runs) get the probe: the store's files asked for directly
    (tests/test_store_share.py). The list is loaded once at most: the list the page has (map.html's own runs.js) is
    used as it is, and no list is read again for a run it lacks; a share link asks for none."""
    out = _run_node(tmp_path, _store_bundle(tmp_path), WHICH_FILE_SCRIPT)
    block = {"format": 1, "lines": 5, "bytes": 100, "sha256": "0123456789abcdef"}
    probe = {"format": 1, "lines": 0, "bytes": 0, "sha256": ""}
    assert out["withStore"] == {"store": block, "loads": ["http://test/runs/runs.js"]}
    assert out["without"] == {"store": probe, "loads": []}
    assert out["savedSince"] == {"store": probe, "loads": []}
    assert out["unlisted"] == {"store": probe, "loads": []}
    assert out["shareLink"] == {"store": probe, "loads": []}
    assert out["ownList"] == {"store": block, "loads": []}


PRUNE_SCRIPT = r"""
// 60 000 made-up lines in a few clusters: without grouping every line is a spot and gets its Line; grouped again,
// the Lines nothing shows are dropped (prune), and the chosen and selected line stays the same object
const rows = [], n = 60000;
let seed = 7;
const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
for (let i = 0; i < n; i++) {
  const cx = (i % 6) * 500, x1 = cx + rnd() * 30, y1 = rnd() * 30, x2 = x1 + 100 + rnd() * 30, y2 = y1 + rnd() * 30;
  const ll = (x, y) => [Number((50 + y / 111000).toFixed(7)), Number((19 + x / 71000).toFixed(7))];
  const [lat1, lon1] = ll(x1, y1), [lat2, lon2] = ll(x2, y2);
  rows.push([lat1, lon1, lat2, lon2, x1, y1, x2, y2, Math.hypot(x2 - x1, y2 - y1), rnd() * 20, null, 300, 301, i % 7 === 0,
             0, 0, 20, Math.round(rnd() * 2000) / 100, 50, 10, 10, null, null, null, null, null]);
}
const data = {run: {id: "r", name: "r", created: "", description: ""}, center: [50, 19], area: null, crs: "EPSG:2180",
              ortho: null, distance: 20, by: "clearance", model: "sag", rigging: {}, slope: 0, leash_fall: 0, high_above: 20,
              max_zoom: 19, lines: rows};
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const model = new m.ResultModel(data, {favourites: false, api});
const out = {spots: model.groups.length, madeGrouped: model.madeLines};
model.setState({...model.state, group: false});
out.ungrouped = {spots: model.groups.length, kept: model.made.size};
const group = model.rows[3].group, line = model.lineAt(group.repAt + 0);
model.setState({...model.state, group: true});
const spot = model.groupOf(line), other = model.membersOf(spot).find((l) => l !== model.shownOf(spot));
model.select(other);  // chosen in its spot, and selected
const before = {chosen: model.selected.line === other};
model.setState({...model.state, group: false});
model.setState({...model.state, group: true});
out.regrouped = {kept: model.made.size, spots: model.groups.length, selected: model.selected && model.selected.line === other,
                 shown: model.shownOf(model.groupOf(other)) === other, before};
console.log(JSON.stringify(out));
"""


def test_made_lines_dropped_after_regrouping(tmp_path):
    """ResultModel's Lines: 60 000 lines without grouping get one each (every line is a spot); grouped again, those
    nothing shows are dropped (prune: over PRUNE_MIN and more than twice the rows), while the chosen and selected
    line stays the same object, shown in its spot."""
    out = _run_node(tmp_path, _columns_bundle(tmp_path), PRUNE_SCRIPT)
    assert out["madeGrouped"] == out["spots"] < 1000
    assert out["ungrouped"] == {"spots": 60000, "kept": 60000}
    regrouped = out["regrouped"]
    assert regrouped["before"] == {"chosen": True} and regrouped["selected"] and regrouped["shown"]
    assert regrouped["spots"] == out["spots"] and regrouped["kept"] <= 2 * out["spots"] + 2


EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_result_map_in_edge(tmp_path, clip_data, clip_folder):
    """result/ResultMap and loadRun in headless Edge, on a test page of a run served by the app (its CSP):
    the run downloaded and parsed, lines drawn, a selection with its variants, a click on a variant shows it,
    measuring (two clicks, Esc cancels), onMove, and destroy() leaves the map without a layer of it."""
    import re
    import test_web  # the app on a real server, its CSP stubs
    text, data = clip_data
    run_id = data["run"]["id"]
    folder = tmp_path / "runs" / run_id
    folder.mkdir(parents=True)
    import linestore
    for name in linestore.FILES:  # the run's store: not in a list of runs, so loadRun asks for its files directly
        shutil.copyfile(clip_folder / name, folder / name)
    subprocess.run(["node", "-e", "require('esbuild').buildSync({entryPoints: ['test/resultmap_page.ts'], "
                                  "bundle: true, format: 'iife', target: 'es2020', "
                                  "loader: {'.png': 'dataurl', '.svg': 'text'}, "
                                  f"outdir: {json.dumps(str(folder))}}})"], cwd=VIEWER, check=True)
    (folder / "csp_stub.js").write_text(test_web.CSP_STUB, encoding="utf-8")
    (folder / "resultmap_test.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="resultmap_page.css">'
        '<script src="csp_stub.js"></script></head><body><script src="resultmap_page.js"></script></body></html>',
        encoding="utf-8")
    dom = test_web._edge_page(tmp_path, f"runs/{run_id}/resultmap_test.html")
    found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert found, dom[-2000:]
    out = json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))
    assert "error" not in out, out["error"]
    assert out["load"] == {"failed": True, "lines": len(data["lines"]), "cached": True}
    assert out["drawn"] > 0 and out["selectedLayers"] > out["drawn"]
    assert out["clicked"] == ["variant"] and out["variantShown"] is True
    assert out["measured"] is True and out["escaped"] is True and out["moves"] == 1
    assert out["after"] == 0
    # The uncertain shore (shoreLayer.ts): one overlay, the control with the metres while the segment is in view
    assert out["shore"]["overlays"] == 1 and out["shore"]["shown"] is True
    assert "90 m: the sea" in out["shore"]["text"] and "0 m: the foot" in out["shore"]["text"]
    assert out["shore"]["help"] == [True, True, "true"]  # the explanation closed at first, opened by the "?"
    assert out["shoreAway"] is True
    # The coarser terrain (coarserLayer.ts): its overlay and box, hidden away or with the overlay off, fit shows it
    coarse = out["coarse"]
    assert coarse["overlays"] == ["Coarser terrain"] and coarse["shown"] is True and coarse["pattern"] is True
    assert "about 0.40 km²: 10 m data (Coarse)" in coarse["text"] and coarse["none"] is True
    assert out["coarseOff"] is True and out["coarseAway"] is True
    assert out["coarseFit"] == {"back": True, "holds": True, "shown": True}
    assert test_web._violations(dom) == []


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_shore_chip_in_edge(tmp_path):
    """shoreLayer.ts with the app's CSS in headless Edge: on the phone layout (under 768 px) the control starts
    folded into a chip (the kinds' swatches, "Uncertain shore", the total in view), unfolds into the box and folds
    again from its title, stays unfolded across a map move, hides with no shore in view, and the opened box with
    its "?" text keeps within the map (scrolling inside); from 768 px up the box as before, no chip, also kept
    within the map."""
    import re
    import test_web  # the app on a real server, its CSP stubs
    folder = tmp_path / "runs" / "shore-test"
    folder.mkdir(parents=True)
    subprocess.run(["node", "-e", "require('esbuild').buildSync({entryPoints: ['test/shore_page.ts'], "
                                  "bundle: true, format: 'iife', target: 'es2020', "
                                  "loader: {'.png': 'dataurl', '.woff2': 'empty', '.woff': 'empty'}, "
                                  f"outdir: {json.dumps(str(folder))}}})"], cwd=VIEWER, check=True)
    (folder / "csp_stub.js").write_text(test_web.CSP_STUB, encoding="utf-8")
    (folder / "shore_test.html").write_text(
        '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<link rel="stylesheet" href="shore_page.css"><script src="csp_stub.js"></script></head>'
        '<body><script src="shore_page.js"></script></body></html>', encoding="utf-8")

    def page(size: str, profile: str) -> dict:
        dom = test_web._edge_page(tmp_path, "runs/shore-test/shore_test.html", size=size, profile=profile)
        found = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
        assert found, dom[-2000:]
        out = json.loads(found.group(1).replace("&quot;", '"').replace("&amp;", "&"))
        assert "error" not in out, out["error"]
        assert test_web._violations(dom) == []
        return out

    phone = page("600,900", "edge-phone")
    assert phone["phone"] is True
    assert phone["totals"] == ["3.0 km", "820 m", "999 m", "1.0 km", "1.0 km"]
    closed = {"holder": True, "chip": True, "box": False, "fold": False, "title": False}
    opened = {"holder": True, "chip": False, "box": True, "fold": True, "title": False}
    start = phone["start"]
    assert {k: start[k] for k in closed} == closed  # every map starts folded
    assert start["text"] == "Uncertain shore3.0 km" and start["swatches"] == ["surface", "sea"]
    assert start["label"] == "Uncertain shore in view, 3.0 km. Show the details" and start["expanded"] == "false"
    unfolded = phone["unfolded"]
    assert {k: unfolded[k] for k in opened} == opened and unfolded["expanded"] == "true" and unfolded["focus"] is True
    assert "1200 m: the foot of the cliff" in unfolded["text"] and "1800 m: the sea" in unfolded["text"]
    moved = phone["moved"]  # still unfolded, its metres updated, the chip's total and swatches too
    assert {k: moved[k] for k in opened} == opened and "0 m: the foot" in moved["text"]
    assert moved["chipText"] == "Uncertain shore1.8 km" and moved["swatches"] == ["sea"]
    hint = phone["help"]  # the "?" text inside the box, the box above the scale, within the map
    # the scale's corner raised 180 px (shore_page.ts): the box too short for the help, which scrolls inside, up under
    # the title (shoreLayer.ts `fit` and the help's onclick)
    assert hint["open"] is True and hint["overflow"] == "auto"
    assert hint["bottom"] <= hint["scaleTop"] <= hint["mapBottom"]
    assert hint["scrolls"] is True and hint["textUp"] is True and hint["titleTop"] <= 1, hint
    # a bottom corner raised without a map event (corners.ts above the sheet): the opened box ends above it
    assert phone["raised"]["bottom"] <= phone["raised"]["cornerTop"] < hint["scaleTop"]
    folded = phone["folded"]
    assert {k: folded[k] for k in closed} == closed and folded["expanded"] == "false" and folded["focus"] is True
    assert folded["helpClosed"] is True
    assert phone["away"]["holder"] is False and not phone["away"]["chip"] and not phone["away"]["box"]
    assert phone["back"] == closed

    desktop = page("1000,900", "edge-desktop")  # from 768 px up: the box, always open, no chip, no fold button
    assert desktop["phone"] is False
    always = {"holder": True, "chip": False, "box": True, "fold": False, "title": True}
    for step in ("start", "unfolded", "moved", "folded", "back"):
        assert {k: desktop[step][k] for k in always} == always, step
    hint = desktop["help"]  # within the map too (a desktop's map in a low window is short)
    assert hint["overflow"] == "auto" and hint["bottom"] <= hint["scaleTop"] <= hint["mapBottom"]
    # it scrolls too; whether the help comes up under the title there is not checked (the phone's case is, above)
    assert hint["scrolls"] is True and hint["titleTop"] <= 1, hint
    assert desktop["raised"]["bottom"] <= desktop["raised"]["cornerTop"] < hint["scaleTop"]  # a card raised it
    assert desktop["away"]["holder"] is False


def test_messages_match_python(tmp_path):
    """messages.py formats the catalogue as the page's i18next does: interpolation (numbers, values not
    given stay as {{name}}, spaces in the braces) and plural forms (_zero, _one, _other), the key for an unknown one."""
    import messages
    samples = {"lines_one": "{{count}} line in {{place}}", "lines_other": "{{count}} lines in {{place}}",
               "lines_zero": "no lines", "area": "The area is {{ km2 }} km², limit {{max}} km².",
               "plain": "Spot {{n}}"}
    cases = [("lines", {"count": 1, "place": "Gozo"}), ("lines", {"count": 3, "place": "Gozo"}),
             ("lines", {"count": 0}), ("lines", {"count": 1.5, "place": "x"}), ("area", {"km2": 51.25, "max": 50.0}),
             ("plain", {}), ("plain", {"n": "<b>"}), ("unknown.key", {"n": 1}), ("ui.view3d.length", {"m": "12.5"})]
    found = run_ts(tmp_path, "i18n", f"""
const own = m.translator({json.dumps(samples)});
console.log(JSON.stringify({json.dumps(cases)}.map(([key, params]) =>
  key.startsWith("ui.") ? m.t(key, params) : own(key, params))));""")
    python = [messages.text(key, **params) if key.startswith("ui.") else messages.render(samples, key, **params)
              for key, params in cases]
    assert found == python
    assert python[:3] == ["1 line in Gozo", "3 lines in Gozo", "no lines"] and python[5] == "Spot {{n}}"
    assert python[4] == "The area is 51.25 km², limit 50 km²." and python[6] == "Spot <b>"  # Preact escapes


def test_times_in_the_viewers_zone(tmp_path):
    """time.ts shows the server's UTC times in the viewer's time zone (Warsaw here: CET, CEST in
    summer), times without an offset (stored before UTC) as the viewer's local time, and compares
    them as moments."""
    found = run_ts(tmp_path, "time", """
process.env.TZ = "Europe/Warsaw";
console.log(JSON.stringify([
  m.when("2026-10-31T06:17:52+00:00"), m.when("2026-07-01T23:30:00+00:00"), m.day("2026-07-01T23:30:00+00:00"),
  m.when("2026-10-31T06:17:52"), m.when("2026-10-31 06:17:52"), m.when(null, "never"), m.when("soon"),
  m.timeOf("2026-10-31T07:17:52+01:00") === m.timeOf("2026-10-31T06:17:52+00:00"), m.timeOf(undefined)]));""")
    assert found == ["31 Oct 2026, 07:17", "2 Jul 2026, 01:30", "2026-07-02",
                     "31 Oct 2026, 06:17", "31 Oct 2026, 06:17", "never", "soon",
                     True, 0]


def test_error_texts_match_python(tmp_path):
    """The page renders a coded error as the server writes its web text (i18n.ts errorText and
    detailMessage, the text of app/api.ts ApiError): the field's label, plural forms, the server's
    message for a code it does not know, and a plain text as it is."""
    import messages
    details = [messages.UserError.web("positive", field="radius").detail(),
               messages.UserError.web("at_most", field="max_length", max="2000 m").detail(),
               messages.Note("x", "coast_pieces_left_out", count=1, near=200, far=400, lat=1, lon=2).info(),
               {"message": "A newer server's text", "code": "no_such_code", "params": {}},
               "a plain text", None]
    # a refusal for too many lines with its advice (values whole and not), and one stored before the advice
    advice = [{"key": "same_line_square", "value": 5}, {"key": "formula"},
              {"key": "anchor_diff_half", "value": 2.5, "percent": 2}, {"key": "slope", "value": 55.0}]
    refusals = [messages.UserError.web("too_many_lines_early", n=9, max=5, advice=advice).detail(),
                messages.UserError.web("too_many_lines", n=9, max=5).detail()]
    found = run_ts(tmp_path, "i18n", f"""
console.log(JSON.stringify({json.dumps(details + refusals)}.map((d) => m.detailMessage(d, "fallback"))));""")
    assert found[:6] == ["Search radius must be more than 0.", "Longest line: at most 2000 m on this site.",
                         messages.Note("x", "coast_pieces_left_out", count=1, near=200, far=400, lat=1, lon=2).web_text(),
                         "A newer server's text", "a plain text", "fallback"]
    assert found[2].startswith("1 part of the coast is 200–400 m")
    assert found[6:] == [r["message"] for r in refusals], found[6:]
    assert "to 2.5 m and Anchor height difference, % of length to 2 %; Anchor steepness to 55°." in found[6]
    assert "the strongest first: One line per pair of anchor squares to 5 m; Clearance model" in found[6]


def test_coded_text_takes_the_servers_reading(tmp_path):
    """A coded message whose info names the reading the server chose (`key`: the public site's wording of a note,
    with that reading's params) is worded by that key (i18n.ts errorText, and detailMessage through it): the public
    reading of "access_skipped" shows no memory figure and no placeholder; without `key` the code's own text with
    its params, as before; a key this page's catalogue lacks (a page older than its server; the info then has that
    reading's params, none) gives the server's own text, never the code's text with empty placeholders. ApiError.of
    keeps the key in its `info`, so an error worded again from it reads the same."""
    import messages
    params = {"need": 7.7, "have": 4.6}
    infos = [{"code": "access_skipped", "params": params},
             {"code": "access_skipped", "key": "error.access_skipped_public", "params": {}},
             {"code": "access_skipped", "key": "error.no_such_reading", "params": {}},  # as the server sends a reading
             {"code": "no_such_code", "key": "error.no_such_reading", "params": {}},
             {"code": "access_skipped", "key": "error.access_skipped", "params": params}]
    found = run_ts(tmp_path, "i18n", f"""
const infos = {json.dumps(infos)};
console.log(JSON.stringify({{text: infos.map((i) => m.errorText(i, "the server's text")),
                            detail: infos.map((i) => m.detailMessage({{...i, message: "the server's text"}}, "fallback"))}}));""")
    local, public = messages.text("error.access_skipped", **params), messages.text("error.access_skipped_public")
    # a reading this page's catalogue lacks: the server's own text of it (the code's text would show "{{need}}")
    assert found["text"] == found["detail"] == [local, public, "the server's text", "the server's text", local]
    assert not any("{{" in text for text in found["text"])
    assert "GiB" in local and "7.7" in local
    assert not re.search(r"\d|GiB|\{\{", public) and public.startswith("The anchors' access will not be marked"), public
    # the server's own infos of the note (messages.Coded.info, and as a detail: the public one has the key and no
    # params): the page words each as the server's web text
    note = messages.Note("cli text", "access_skipped", **params)
    real = [note.info(), note.info(public=True), {"message": note.web_text(), **note.info()},
            {"message": note.web_text(public=True), **note.info(public=True)}]  # as an error answer's detail
    assert real[1] == {"code": "access_skipped", "key": "error.access_skipped_public", "params": {}} and "key" not in real[0]
    worded = run_ts(tmp_path, "i18n", f"""
const [info, publicInfo, detail, publicDetail] = {json.dumps(real)};
console.log(JSON.stringify([m.errorText(info), m.errorText(publicInfo), m.detailMessage(detail, "x"), m.detailMessage(publicDetail, "x")]));""")
    assert worded == [note.web_text(), note.web_text(public=True)] * 2 == [local, public] * 2
    # app/api.ts ApiError.of: the error of an answer's detail keeps the reading's key in its info, so a place that
    # words it again from there (BasicPane's rig errors; jobError does the same from a job's error_info) reads the same
    bundle, script = tmp_path / "api.cjs", tmp_path / "api-test.cjs"
    subprocess.run(["node", "-e", "require('esbuild').buildSync({entryPoints: ['src/app/api.ts'], bundle: true, "
                                  f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}}})"],
                   cwd=VIEWER, check=True)
    lines = ["globalThis.document = {querySelector: () => null};",  # the page's token is read at import
             f"const m = require({json.dumps(str(bundle))});",
             f"const details = {json.dumps(real[2:] + ['a plain text'])};"]
    script.write_text(chr(10).join(lines) + """
console.log(JSON.stringify(details.map((d) => { const e = m.ApiError.of(d, 400, "fallback");
  return [e.message, e.info, e.info ? m.jobError({error: "stored text", error_info: e.info}) : null]; })));""",
                      encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    errors = json.loads(result.stdout)
    assert errors[0] == [local, {"code": "access_skipped", "params": params}, local]
    assert errors[1] == [public, {"code": "access_skipped", "params": {}, "key": "error.access_skipped_public"}, public]
    assert errors[2] == ["a plain text", None, None]


def test_your_limits_name_the_box(tmp_path):
    """"Your limits" (search/SearchIntro.tsx limitLines, from /api/usage `search`): with the public limits the line of
    one search ends with the box around an area, its cells (written as the refusal writes its limit: 190, 190.5) and
    the sides of a square box at 1 and 2 m; without `box_mpx` (null, or absent from an older server) that sentence is
    left out."""
    from settings import PUBLIC
    bundle, script = tmp_path / "intro.cjs", tmp_path / "intro-test.cjs"
    # the map's libraries (through useSearch's fmt) need a browser at import: empty modules here, as the kit's assets
    build = ("require('esbuild').build({entryPoints: ['src/search/SearchIntro.tsx'], bundle: true, format: 'cjs', "
             "platform: 'node', logLevel: 'error', loader: {'.svg': 'empty', '.woff2': 'empty', '.css': 'empty'}, "
             f"outfile: {json.dumps(str(bundle))}, plugins: [{{name: 'no-map', setup(b) {{"
             "b.onResolve({filter: /^(leaflet|@geoman-io)/}, (a) => ({path: a.path, namespace: 'no-map'}));"
             "b.onLoad({filter: /.*/, namespace: 'no-map'}, () => ({contents: 'module.exports = {};'}));"
             "}}]}).catch(() => process.exit(1));")
    subprocess.run(["node", "-e", build], cwd=VIEWER, check=True)
    quota = {"used": None, "limit": None}
    usage = {"limited": True, "hours": 24, "usage": {k: quota for k in ("mpx", "km2", "download_mb", "nominatim",
                                                                         "jobs_day", "jobs_active", "runs_gb")},
             "search": {"area_km2": PUBLIC["area_km2_max"], "radius_m": PUBLIC["radius_max"],
                        "max_length_m": PUBLIC["max_length_max"], "bbox_km": PUBLIC["bbox_km_max"],
                        "box_mpx": PUBLIC["box_mpx_max"]}}
    without = {**usage, "search": {k: v for k, v in usage["search"].items() if k != "box_mpx"}}
    null = {**usage, "search": {**usage["search"], "box_mpx": None}}
    fractional = {**usage, "search": {**usage["search"], "box_mpx": 190.5}}  # written as the refusal writes its limit
    script.write_text(f"""globalThis.document = {{querySelector: () => null}};
const m = require({json.dumps(str(bundle))});
console.log(JSON.stringify([...{json.dumps([usage, without, null, fractional])}.map((u) => m.limitLines(u)[0]),
                            m.side(4, 1), m.side(190, 2), m.side(200.5, 1)]));""", encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    with_box, without_box, null_box, fractional_box, small, wide, exact = json.loads(result.stdout)
    bbox = "The whole search fits in a box of 75 km on each side."
    box = ("The box around an area has up to 550 million cells: about 23.5 km on each side at a Grid size of 1 m, "
           "46.9 km at 2 m.")
    assert with_box.endswith(bbox + " " + box), with_box
    assert without_box.endswith(bbox) and null_box.endswith(bbox), (without_box, null_box)
    assert fractional_box.endswith(bbox + " The box around an area has up to 190.5 million cells: about 13.8 km on "
                                          "each side at a Grid size of 1 m, 27.6 km at 2 m."), fractional_box
    assert (small, wide, exact) == ("2", "27.6", "14.2")  # 200.5: the square root of the exact cells


def test_waiting_line_of_a_held_search(tmp_path):
    """The line under a waiting search's name on Home's card (app/c/Home.tsx stateOf takes it from app/useJobs.ts
    waitingLine): a ready job held for memory reads its note (the coded `held` of jobs.Jobs.all and of Jobs.hold's
    status event, jobs.HELD), a ready one without a note "data ready, waiting to compute", one whose note has a code
    this catalogue lacks reads as any ready one (never the bare key), a queued one "waiting in the queue"."""
    import jobs as jb
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        catalogue = json.load(f)
    with open(os.path.join(VIEWER, "src", "app", "c", "Home.tsx"), encoding="utf-8") as f:
        assert 'p.state === "running" ? p.label : waitingLine(job)' in f.read()  # stateOf's line of a waiting card
    bundle, script = tmp_path / "useJobs.cjs", tmp_path / "useJobs-test.cjs"
    subprocess.run(["node", "-e", "require('esbuild').buildSync({entryPoints: ['src/app/useJobs.ts'], bundle: true, "
                                  f"format: 'cjs', platform: 'node', outfile: {json.dumps(str(bundle))}}})"],
                   cwd=VIEWER, check=True)
    cases = [("ready", jb.HELD.info(public=True)), ("ready", jb.HELD.info()), ("ready", None), ("ready", "absent"),
             ("ready", {"code": "no_such_note", "params": {}}), ("queued", None), ("queued", jb.HELD.info())]
    jobs = [{"id": "j", "created": "", "status": status, "title": "t", "run_id": None, "error": None, "finished": None,
             **({} if held == "absent" else {"held": held})} for status, held in cases]
    script.write_text("globalThis.document = {querySelector: () => null};\n"  # api.ts reads the page's meta tags
                      f"const m = require({json.dumps(str(bundle))});\n"
                      f"console.log(JSON.stringify({json.dumps(jobs)}.map(m.waitingLine)));", encoding="utf-8")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", check=True)
    note, ready, queued = catalogue["error.memory_wait"], catalogue["ui.jobs.ready"], catalogue["ui.card.queued"]
    assert note == "Waiting for other searches to finish. It starts by itself."
    assert json.loads(result.stdout) == [note, note, ready, ready, ready, queued, queued]


def test_public_readings_take_no_params():
    """A public reading of a coded text ("error.<code>_public" in the catalogue) has no placeholder: the server
    sends its info without params (messages.Coded.info(public=True)), so a "{{…}}" in it would reach the page
    unfilled."""
    with open(os.path.join(REPO, "locales", "en.json"), encoding="utf-8") as f:
        catalogue = json.load(f)
    readings = {key: text for key, text in catalogue.items() if key.endswith("_public")}
    assert "error.access_skipped_public" in readings
    assert {key: text for key, text in readings.items() if "{{" in text} == {}


def test_area_searched_by_local_day(tmp_path):
    """searched.ts: the finished searches of /api/usage `area` grouped by the viewer's day (Warsaw here: a UTC
    time before midnight is the next day there), 30 days ending today across the clock change of 25 Oct,
    today's km², the numbers for people and the country's name."""
    found = run_ts(tmp_path, "app/searched", """
process.env.TZ = "Europe/Warsaw";
const now = new Date("2026-10-31T12:00:00+00:00");
const area = {total_km2: 1234.567, searches: 4, recent: [
  ["2026-10-01T10:00:00+00:00", 5],          // 31 days ago: not on the chart
  ["2026-10-25T00:30:00+00:00", 2.5],        // the day of the clock change
  ["2026-10-30T23:30:00+00:00", 0.07],       // 31 Oct in Warsaw: today
  ["2026-10-31T09:00:00+00:00", 12.25]]};
const days = m.daysOf(area, now);
console.log(JSON.stringify([days.length, days[0].key, days[29].key, new Set(days.map((d) => d.key)).size,
  days.filter((d) => d.searches).map((d) => [d.key, d.km2, d.searches]), m.todayKm2(area, now),
  [0.004, 0.07, 3.14159, 12.25, 99.96, 1234.567, 48300].map(m.km2Text), m.countText(1234), m.countryName("pl")]));""")
    assert found == [30, "2026-10-02", "2026-10-31", 30, [["2026-10-25", 2.5, 1], ["2026-10-31", 12.32, 2]], 12.32,
                     ["< 0.01", "0.07", "3.14", "12.3", "100", "1,235", "48,300"], "1,234", "Poland"]


PATCH = os.path.join(REPO, "tests", "data", "patch_zabi_kon")


def test_patch_decoder(tmp_path):
    """view3d/decode.ts against the recorded patch (tests/data/make_patch_fixture.py, docs/3d-view-contract.md
    "Body"): a whole answer (uint32 LE N, UTF-8 meta, the deflated heights) through DecompressionStream gives
    the int16 values of `values_sha256` and the samples' heights; inflated bytes decode alone; a grid of
    257 samples (step 2) is padded to 513 with no data."""
    with open(PATCH + ".json", encoding="utf-8") as f:
        fixture = json.load(f)
    found = run_ts(tmp_path, "view3d/decode", f"""
const fs = require("fs"), zlib = require("zlib"), crypto = require("crypto");
const fx = {json.dumps(fixture)}, body = fs.readFileSync({json.dumps(PATCH + ".bin")});
const meta = Buffer.from(JSON.stringify({{width: fx.width, height: fx.height, base_dm: fx.base_dm, step: 1,
                                          attribution: "Główny Urząd Geodezji"}}), "utf-8");
const head = Buffer.alloc(4); head.writeUInt32LE(meta.length);
const answer = Buffer.concat([head, meta, body]);
const sha = (v) => crypto.createHash("sha256").update(Buffer.from(v.buffer, v.byteOffset, v.byteLength)).digest("hex");
// The same with the shore's kinds after the heights (search.encode_shore): a few samples of each kind
const kinds = Buffer.alloc(fx.width * fx.height); kinds[5 * fx.width + 7] = 1; kinds[9 * fx.width + 2] = 2;
const shoreBlock = zlib.deflateSync(kinds);
const meta2 = Buffer.from(JSON.stringify({{width: fx.width, height: fx.height, base_dm: fx.base_dm, step: 1,
                                           shore_bytes: shoreBlock.length}}), "utf-8");
const head2 = Buffer.alloc(4); head2.writeUInt32LE(meta2.length);
const answer2 = Buffer.concat([head2, meta2, body, shoreBlock]);
(async () => {{
  const p = await m.decodePatch(answer.buffer.slice(answer.byteOffset, answer.byteOffset + answer.length));
  const p2 = await m.decodePatch(answer2.buffer.slice(answer2.byteOffset, answer2.byteOffset + answer2.length));
  const shore = {{plain: p.shore === undefined, sha: sha(p2.values), kinds: [p2.shore[5 * fx.width + 7], p2.shore[9 * fx.width + 2],
                 p2.shore.reduce((n, k) => n + (k ? 1 : 0), 0)]}};
  const alone = m.decodeValues(new Uint8Array(zlib.inflateSync(body)), fx.width, fx.height);
  const at = (r, c) => {{ const h = p.heights[r * p.cols + c]; return Number.isNaN(h) ? null : Math.round(h * 10) / 10; }};
  const small = m.toHeights(new Int16Array(257 * 257).fill(5), 257, 257, 100);
  console.log(JSON.stringify({{sha: sha(p.values), alone: sha(alone), attribution: p.meta.attribution, shore,
    size: [p.cols, p.rows], samples: fx.samples.map(([r, c]) => at(r, c)),
    small: [small.cols, small.rows, small.heights[0], small.heights[256 * 513 + 256], Number.isNaN(small.heights[257]),
            Number.isNaN(small.heights[257 * 513])],
    padded: [1, 513, 514, 1025, 1026].map(m.paddedSize)}}));
}})();""")
    assert found["sha"] == fixture["values_sha256"] and found["alone"] == fixture["values_sha256"]
    assert found["attribution"] == "Główny Urząd Geodezji" and found["size"] == [513, 513]
    assert found["samples"] == [h for _, _, h in fixture["samples"]]
    assert found["small"] == [513, 513, 10.5, 10.5, True, True]
    assert found["padded"] == [513, 513, 1025, 1025, 1537]
    assert found["shore"] == {"plain": True, "sha": fixture["values_sha256"], "kinds": [1, 2, 2]}


def test_shore_in_view(tmp_path):
    """shore.ts: a segment's box, the metres of each kind among the segments a view's box reaches."""
    segments = [{"kind": "surface", "px": 50, "m": 120, "ring": [[14.24, 36.01], [14.25, 36.01], [14.25, 36.02], [14.24, 36.01]]},
                {"kind": "sea", "px": 10, "m": 30, "ring": [[14.30, 36.05], [14.31, 36.05], [14.31, 36.06], [14.30, 36.05]]},
                {"kind": "sea", "px": 5, "m": 15, "ring": [[14.245, 36.015], [14.246, 36.015], [14.246, 36.016], [14.245, 36.015]]}]
    found = run_ts(tmp_path, "shore", f"""
const shore = {{rim_min: 5, segments: {json.dumps(segments)}, totals: {{}}}};
console.log(JSON.stringify({{
  box: m.segmentBox(shore.segments[0]),
  all: m.metresInView(shore, {{south: 36.0, west: 14.2, north: 36.1, east: 14.4}}),
  first: m.metresInView(shore, {{south: 36.0, west: 14.2, north: 36.012, east: 14.242}}),
  touching: m.metresInView(shore, {{south: 36.02, west: 14.25, north: 36.03, east: 14.26}}),
  none: m.metresInView(shore, {{south: 35.9, west: 14.0, north: 35.95, east: 14.1}}),
  has: [m.hasShore(shore), m.hasShore(null), m.hasShore({{rim_min: 5, segments: [], totals: {{}}}})]}}));""")
    assert found["box"] == {"south": 36.01, "west": 14.24, "north": 36.02, "east": 14.25}
    assert found["all"] == {"surface": 120, "sea": 45}
    assert found["first"] == {"surface": 120, "sea": 0}
    assert found["touching"] == {"surface": 120, "sea": 0}  # a box touching at its corner counts
    assert found["none"] == {"surface": 0, "sea": 0}
    assert found["has"] == [True, False, False]


def test_coarser_in_view(tmp_path):
    """coarser.ts: a region's box, the km² of each fallback among the regions a view's box reaches, the warning from
    FALLBACK_WARN_SHARE (search's), the shares as text (search's info line's percentages)."""
    import search
    sources = {"land_km2": 2.0, "fallback_share": 0.3, "totals": {"fallback_km2": 0.6, "listed_km2": 0.55},
               "layers": [{"role": "source", "name": "Own", "resolution": 1.0, "share": 0.65},
                          {"role": "neighbour", "name": "Next", "resolution": None, "share": 0.05},
                          {"role": "fallback", "name": "Coarse", "resolution": 5.0, "share": 0.2},
                          {"role": "fallback", "name": "Coarser", "resolution": 10.0, "share": 0.1}],
               "regions": [{"layer": 2, "km2": 0.4, "rings": [[[14.24, 36.01], [14.25, 36.01], [14.25, 36.02], [14.24, 36.01]],
                                                             [[14.244, 36.012], [14.246, 36.012], [14.246, 36.014], [14.244, 36.012]]]},
                           {"layer": 3, "km2": 0.15, "rings": [[[14.30, 36.05], [14.31, 36.05], [14.31, 36.06], [14.30, 36.05]]]}]}
    found = run_ts(tmp_path, "coarser", f"""
const s = {json.dumps(sources)};
const low = {{...s, fallback_share: 0.0999}}, edge = {{...s, fallback_share: 0.1}};
console.log(JSON.stringify({{
  box: m.regionBox(s.regions[0]), all: m.regionsBox(s), empty: m.regionsBox({{...s, regions: []}}),
  every: m.km2InView(s, {{south: 36.0, west: 14.2, north: 36.1, east: 14.4}}),
  first: m.km2InView(s, {{south: 36.0, west: 14.2, north: 36.012, east: 14.242}}),
  none: m.km2InView(s, {{south: 35.9, west: 14.0, north: 35.95, east: 14.1}}),
  has: [m.hasCoarser(s), m.hasCoarser(null), m.hasCoarser({{...s, regions: []}})],
  warns: [m.warns(s), m.warns(low), m.warns(edge), m.warns(undefined)], limit: m.FALLBACK_WARN_SHARE,
  shares: m.sharesText(s), pct: [m.percent(0.9764), m.percent(1), m.percent(0.0236), m.percent(0)],
  km2: [m.km2Text(0.4), m.km2Text(0.0186), m.km2Text(0.0004)]}}));""")
    assert found["box"] == {"south": 36.01, "west": 14.24, "north": 36.02, "east": 14.25}  # the outline, not its hole
    assert found["all"] == {"south": 36.01, "west": 14.24, "north": 36.06, "east": 14.31} and found["empty"] is None
    assert found["every"] == [0, 0, 0.4, 0.15] and found["first"] == [0, 0, 0.4, 0] and found["none"] == [0, 0, 0, 0]
    assert found["has"] == [True, False, False]
    assert found["warns"] == [True, False, True, False] and found["limit"] == search.FALLBACK_WARN_SHARE
    assert found["shares"] == "65 % Own (1 m); 5 % Next; 20 % Coarse (5 m); 10 % Coarser (10 m)"
    assert found["pct"] == ["97.6", "100", "2.4", "0"]
    assert found["km2"] == ["0.40", "0.019", "under 0.001"]


def test_shore_hatching_and_walls(tmp_path):
    """view3d/shore.ts: the shore's samples as rectangles of a chunk's texture (within the chunk's bounds only),
    the detector of walls from the heights (a sample at the sea's level next to one WALL_DROP higher) and its
    agreement with the data's kinds."""
    found = run_ts(tmp_path, "view3d/shore", """
const width = 6, height = 4, kinds = new Uint8Array(width * height);
kinds[1 * width + 2] = 1; kinds[2 * width + 4] = 2; kinds[3 * width + 0] = 2;
// A grid of 1 m samples at the equator, lon = x·1e-5 ..., so world pixels are easy to reason about
const meta = {width, height, left: 100, top: 200, res: 1, affine: [0, 1e-5, 0, 0, 0, 1e-5]};
const plan = {z: 20, px0: 0, py0: 0, width: 4096, height: 4096};
const all = m.shoreCells(kinds, meta, plan, {x0: 100, y0: 196, x1: 106, y1: 200});
const part = m.shoreCells(kinds, meta, plan, {x0: 100, y0: 198, x1: 103, y1: 200});
const heights = new Float32Array([50, 50, 50, 50, 50, 50,
                                  50, 45, 50, 9, 50, 50,
                                  0, 0, 0, 0, 0, 50,
                                  0, 0, NaN, 0, 0, 0]);
const walls = m.detectWalls(heights, width, height, 10);
console.log(JSON.stringify({all: all.map((c) => [c.kind, c.w > 0 && c.h > 0, Math.round(c.x), Math.round(c.y)]),
  part: part.map((c) => c.kind), within: [m.shoreWithin(kinds, meta, {x0: 100, y0: 198, x1: 103, y1: 200}),
  m.shoreWithin(kinds, meta, {x0: 103, y0: 199, x1: 106, y1: 200})],
  walls: Array.from(walls), agreement: m.agreement(walls, kinds), drop: m.WALL_DROP}));""")
    assert [c[0] for c in found["all"]] == [1, 2, 2] and all(c[1] for c in found["all"])
    # Row 1 is above row 2 on the canvas (y down); sample 2 of row 1 lies left of sample 5 of row 2
    assert found["all"][0][3] < found["all"][1][3] and found["all"][0][2] < found["all"][1][2]
    assert found["part"] == [1] and found["within"] == [True, False]
    # The detector: the 0 m samples with a neighbour 10 m or more higher are walls (the 9 m one is not enough by
    # itself, but its row's 50 m samples reach diagonally); a 0 m sample among 0 m samples is not
    assert found["walls"][12:18] == [2, 2, 2, 2, 2, 0]
    assert found["walls"][18:] == [0, 0, 0, 0, 2, 2]
    assert found["agreement"] == {"detected": 7, "data": 3, "both": 1} and found["drop"] == 10

    """view3d/geometry.ts: the webbing from sag.ts between the anchors (its ends at the anchors, a level line's
    lowest point in the middle, the walker's start at the envelope's largest sag, as sag.py), the scene's axes,
    the walk's stepping, the affine and Web Mercator."""
    rig = sag.Rigging()
    rigging = {"pretension": rig.pretension, "stretch": rig.stretch, "webbing_weight": rig.webbing_weight,
               "athlete_mass": rig.athlete_mass, "fall_zone": rig.fall_zone}
    cases = [[{"x": 100.5, "y": 200.5, "h": 350.0}, {"x": 220.5, "y": 290.5, "h": 350.0}],
             [{"x": -10.5, "y": 0.5, "h": 410.25}, {"x": 290.5, "y": -399.5, "h": 380.0}]]
    found = run_ts(tmp_path, "view3d/geometry", f"""
const out = {json.dumps(cases)}.map((a) => {{
  const w = m.webbing(a, {json.dumps(rigging)}), u = w.unloaded, low = u.reduce((k, p, i) => p[2] < u[k][2] ? i : k, 0);
  const at = m.loadedAt(w, a, w.start.s);
  return {{span: w.span, dh: w.dh, first: u[0], last: u[u.length - 1], low: u[low], start: w.start, sag: at.sag,
          walker: at.walker, curveEnd: at.points[at.points.length - 1]}};
}});
const o = m.originOf({{left: 1000, top: 5000, width: 513, height: 513, res: 2, base_dm: 2896}});
console.log(JSON.stringify({{out, o, scene: m.toScene(o, 1513, 4487, 300), xy: m.sampleXY({{left: 1000, top: 5000, res: 2}}, 0, 3),
  walk: [m.walkStep(10, 0.5, 100, 4, 1, false), m.walkStep(99, 1, 100, 1, 1, false), m.walkStep(0.5, 1, 100, 1, -1, false),
         m.walkStep(10, 0.5, 100, 4, 1, true)],
  lonLat: m.lonLat([19, 1e-5, 0, 50, 0, 1e-5], 100, 200), merc: m.mercator(180, 0)}}));""")
    for a, ts in zip(cases, found["out"]):
        p, q = a
        span, dh = ((q["x"] - p["x"]) ** 2 + (q["y"] - p["y"]) ** 2) ** 0.5, p["h"] - q["h"]
        assert ts["span"] == pytest.approx(span) and ts["dh"] == pytest.approx(dh)
        assert ts["first"] == pytest.approx([p["x"], p["y"], p["h"]], abs=1e-6)
        assert ts["last"] == pytest.approx([q["x"], q["y"], q["h"]], abs=1e-6)
        assert ts["curveEnd"] == pytest.approx([q["x"], q["y"], q["h"]], abs=1e-6)
        f, envelope = sag.envelope(span, dh, rig)
        k = int(envelope.argmax())
        assert ts["start"]["sag"] == pytest.approx(envelope[k], abs=1e-6)
        at = int(round(ts["start"]["s"] / span * (len(f) - 1)))  # a level line has two equal largest sags
        assert ts["start"]["s"] == pytest.approx(f[at] * span, abs=1e-9)
        assert envelope[at] == pytest.approx(envelope[k], abs=1e-6)
        assert ts["sag"] == pytest.approx(envelope[k], abs=1e-6)
        t = ts["start"]["s"] / span
        assert ts["walker"][2] == pytest.approx(p["h"] - dh * t - envelope[k], abs=1e-6)
    level = found["out"][0]
    assert level["low"][:2] == pytest.approx([160.5, 245.5], abs=1e-6)  # the middle of the span
    assert abs(level["start"]["s"] - level["span"] / 2) <= level["span"] / 41 / 2 + 1e-9
    assert found["o"] == {"cx": 1513, "cy": 4487, "h0": 289.6}
    assert found["scene"] == pytest.approx([0, 10.4, 0]) and found["xy"] == [1007, 4999]
    assert found["walk"] == [{"s": 12, "done": False}, {"s": 100, "done": True}, {"s": 0, "done": True},
                             {"s": 10, "done": True}]
    assert found["lonLat"] == pytest.approx([19.001, 50.002])
    assert found["merc"] == pytest.approx([20037508.342789244, 0], abs=1e-6)


def test_view3d_page_request(tmp_path):
    """view3d/page.ts: the hash's run and line, the level (?level= over the pointer), the patch's step and the way
    back to the app's run page."""
    found = run_ts(tmp_path, "view3d/page", """
const line = "50.1559508,19.7562722,50.1561234,19.7571234";
const hash = "#run=" + encodeURIComponent("2026-11-01_12-00_Żabi Koń_ab12") + "&line=" + encodeURIComponent(line);
const pages = [m.parsePage("", hash, false), m.parsePage("", hash, true), m.parsePage("?level=full", hash, true),
               m.parsePage("?level=phone", hash, false), m.parsePage("", "#run=x&line=1,2,3", false),
               m.parsePage("", "#run=x&line=1,2,3,abc", false)];
console.log(JSON.stringify({pages, urls: pages.slice(0, 2).map(m.patchUrl), back: m.backUrl(pages[0])}));""")
    pages = found["pages"]
    assert pages[0] == {"run": "2026-11-01_12-00_Żabi Koń_ab12", "line": "50.1559508,19.7562722,50.1561234,19.7571234",
                        "level": "full", "also": []}
    assert [p["level"] for p in pages[:4]] == ["full", "phone", "full", "phone"]
    assert pages[4]["line"] is None and pages[5]["line"] is None
    run = "2026-11-01_12-00_%C5%BBabi%20Ko%C5%84_ab12"
    assert found["urls"] == [f"/api/patch?run={run}&line=50.1559508%2C19.7562722%2C50.1561234%2C19.7571234&step=1",
                             f"/api/patch?run={run}&line=50.1559508%2C19.7562722%2C50.1561234%2C19.7571234&step=2"]
    assert found["back"] == f"/#run={run}&line=50.1559508%2C19.7562722%2C50.1561234%2C19.7571234"


# A grid of 2 x 2 chunks (900 x 700 samples of data padded to 1025 with no data, a hole of no data inside) and a
# line from sample (200, 100) to (600, 700) across three of them: the checks of view3d/terrain.ts' meshes
TERRAIN_SCRIPT = """
const CH = 512, cols = 1025, rows = 1025, width = 900, height = 700;
const heights = new Float32Array(cols * rows).fill(NaN);
const hole = (i, j) => i >= 300 && i < 340 && j >= 600 && j < 650;
for (let i = 0; i < height; i++) for (let j = 0; j < width; j++) {
  if (!hole(i, j)) heights[i * cols + j] = 300 + 20 * Math.sin(i / 37) + 15 * Math.cos(j / 23) + ((i * 7919 + j * 104729) % 13) / 6.5;
}
const meta = {left: 1000, top: 5000, res: 1, width, height, base_dm: 2800,
  anchors: [{x: 1100.5, y: 4799.5, h: heights[200 * cols + 100]}, {x: 1700.5, y: 4399.5, h: heights[600 * cols + 700]}]};
const patch = {meta, heights, cols, rows};
const origin = {cx: 1450, cy: 4650, h0: 280};
const forced = m.forcedSamples(patch);
const out = {chunks: [], footprintMissing: 0, badTriangles: 0, skirtBad: 0, skirtOuter: 0, skirts: 0, empty: []};
const inside = (ci, cj, i, j) => i >= ci * CH && i <= ci * CH + CH && j >= cj * CH && j <= cj * CH + CH;
const counts = {};
for (const error of [5, 0.25]) {
  let total = 0;
  for (let ci = 0; ci < 2; ci++) for (let cj = 0; cj < 2; cj++) {
    const tile = m.chunkTile(patch, ci, cj, forced.all, origin.h0);
    if (!tile) { if (error === 5) out.empty.push([ci, cj]); continue; }
    const c = m.chunkMesh(patch, origin, ci, cj, tile, error, forced.line);
    total += c.positions.length / 3;
    if (error !== 5) continue;
    const verts = new Set(Array.from(c.samples.subarray(0, c.surfaceVertices)));
    for (const [i, j] of forced.line) if (inside(ci, cj, i, j) && !verts.has(i * cols + j)) out.footprintMissing++;
    const rc = (v) => [Math.floor(c.samples[v] / cols), c.samples[v] % cols];
    for (let t = 0; t < c.surfaceIndices; t += 3) {
      const [a, b, d] = [c.indices[t], c.indices[t + 1], c.indices[t + 2]].map(rc);
      const area = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
      const s = Math.sign(area(a, b, d));
      for (let i = Math.min(a[0], b[0], d[0]); i <= Math.max(a[0], b[0], d[0]); i++)
        for (let j = Math.min(a[1], b[1], d[1]); j <= Math.max(a[1], b[1], d[1]); j++) {
          const p = [i, j];
          if (s * area(a, b, p) >= 0 && s * area(b, d, p) >= 0 && s * area(d, a, p) >= 0 && Number.isNaN(heights[i * cols + j]))
            out.badTriangles++;
        }
    }
    for (let v = c.surfaceVertices; v < c.positions.length / 3; v++) {
      out.skirts++;
      const [i, j] = rc(v), top = heights[i * cols + j] - origin.h0 - m.skirtDepth(error);
      if (Math.abs(c.positions[3 * v + 1] - top) > 1e-3) out.skirtBad++;
      if (!(i === CH || j === CH)) out.skirtOuter++;  // only along the edges between chunks
    }
    out.chunks.push([ci, cj, c.hasLine, c.surfaceVertices > 0, c.positions.length / 3 > c.surfaceVertices]);
  }
  counts[error] = total;
}
out.coarser = counts[5] < counts[0.25];
const built = m.buildTerrain(patch, origin, 0.25, 20000);
out.budget = [built.vertices <= 20000, built.maxError > 0.25, built.chunks.length];
out.cells = [m.footprint({left: 0, top: 0, res: 1}, {x: 0.5, y: -0.5}, {x: 2.5, y: -2.5}),
             m.footprint({left: 0, top: 0, res: 1}, {x: 0.5, y: -0.5}, {x: 3.5, y: -0.5}),
             m.footprint({left: 0, top: 0, res: 2}, {x: 1, y: -1}, {x: 4.9, y: -2.2})];
out.anchors = meta.anchors.map((a) => forced.line.some(([i, j]) => meta.left + j + 0.5 === a.x && meta.top - i - 0.5 === a.y));
console.log(JSON.stringify(out));
"""


def test_view3d_terrain_chunks(tmp_path):
    """view3d/terrain.ts: every chunk with data meshed (one without data left out), the anchors' samples and
    every sample of the line's footprint vertices of the chunks holding them, no triangle over no data (the
    padding and a hole) even in a coarse mesh, skirts only along the edges between chunks and their depth below,
    the error raised until a budget holds, the footprint's cells (a corner crossed touches both cells)."""
    found = run_ts(tmp_path, "view3d/terrain", TERRAIN_SCRIPT)
    assert found["empty"] == []  # chunk (1, 0) holds rows 512 to 699 of data
    assert found["anchors"] == [True, True]
    assert found["footprintMissing"] == 0 and found["badTriangles"] == 0
    assert found["skirts"] > 0 and found["skirtBad"] == 0 and found["skirtOuter"] == 0
    chunks = {(ci, cj): rest for ci, cj, *rest in found["chunks"]}
    assert chunks[(0, 0)] == [True, True, True] and chunks[(0, 1)] == [True, True, True]
    assert chunks[(1, 1)] == [True, True, True] and chunks[(1, 0)][0] is False
    assert found["coarser"] and found["budget"][:2] == [True, True]
    assert found["cells"][0] == [[0, 0], [0, 1], [1, 0], [1, 1], [1, 2], [2, 1], [2, 2]]
    assert found["cells"][1] == [[0, 0], [0, 1], [0, 2], [0, 3]]
    assert found["cells"][2] == [[0, 0], [0, 1], [0, 2], [1, 2]]  # 2 m cells: v reaches 1 only at u = 2.125


def test_view3d_terrain_of_the_recorded_patch(tmp_path):
    """The recorded patch (513 x 513 of the clip at 1 m, its last 16 x 16 samples no data) as one chunk within
    the budgets of the desktop and the phone, its anchors (tests/test_patch.py's line) vertices."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_patch_fixture",
                                                  os.path.join(REPO, "tests", "data", "make_patch_fixture.py"))
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    with open(PATCH + ".json", encoding="utf-8") as f:
        recorded = json.load(f)
    with open(PATCH + ".bin", "rb") as f:
        heights = fixture.decode(f.read(), 513, 513, recorded["base_dm"]).astype("<f4")
    path = tmp_path / "heights.f32"
    path.write_bytes(heights.tobytes())
    found = run_ts(tmp_path, "view3d/terrain", f"""
const buf = require("fs").readFileSync({json.dumps(str(path))});
const heights = new Float32Array(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length));
const h = (i, j) => heights[i * 513 + j];
const meta = {{left: 553665.5, top: 254908.5, res: 1, width: 513, height: 513, base_dm: {recorded["base_dm"]},
  anchors: [{{x: 553665.5 + 206.5, y: 254908.5 - 256.5, h: h(256, 206)}}, {{x: 553665.5 + 306.5, y: 254908.5 - 256.5, h: h(256, 306)}}]}};
const patch = {{meta, heights, cols: 513, rows: 513}}, origin = {{cx: 553665.5 + 256.5, cy: 254908.5 - 256.5, h0: meta.base_dm / 10}};
const out = {{}};
for (const [name, error, budget] of [["full", 0.25, 300000], ["phone", 1.5, 130000]]) {{
  const t0 = Date.now(), built = m.buildTerrain(patch, origin, error, budget), c = built.chunks[0];
  const verts = new Set(Array.from(c.samples.subarray(0, c.surfaceVertices)));
  out[name] = {{vertices: built.vertices, triangles: c.indices.length / 3, error: built.maxError, chunks: built.chunks.length,
    anchors: [256 * 513 + 206, 256 * 513 + 306].map((k) => verts.has(k)), ms: Date.now() - t0, hasLine: c.hasLine}};
}}
console.log(JSON.stringify(out));""")
    print(found)
    for level, budget in (("full", 300000), ("phone", 130000)):
        f = found[level]
        assert f["chunks"] == 1 and f["vertices"] <= budget and f["anchors"] == [True, True] and f["hasLine"]
    assert found["full"]["vertices"] > found["phone"]["vertices"]


def test_view3d_walker_on_the_webbing(tmp_path):
    """view3d/webbing.ts: the walker's feet on the loaded webbing (sag.ts) at s, below the chord by the sag, the
    curve of 61 points from anchor to anchor, the yaw along the line, the segment buffer, the readout's values."""
    import math
    rig = sag.Rigging()
    rigging = {"pretension": rig.pretension, "stretch": rig.stretch, "webbing_weight": rig.webbing_weight,
               "athlete_mass": rig.athlete_mass, "fall_zone": rig.fall_zone}
    anchors = [{"x": 100.5, "y": 200.5, "h": 350.0}, {"x": 220.5, "y": 200.5, "h": 340.0}]
    found = run_ts(tmp_path, "view3d/webbing", f"""
const a = {json.dumps(anchors)}, w = m.webbing(a, {json.dumps(rigging)});
const near = (p, pts) => Math.min(...pts.slice(1).map((q, k) => {{
  const o = pts[k], d = [q[0] - o[0], q[1] - o[1], q[2] - o[2]], v = [p[0] - o[0], p[1] - o[1], p[2] - o[2]];
  const t = Math.max(0, Math.min(1, (v[0] * d[0] + v[1] * d[1] + v[2] * d[2]) / (d[0] ** 2 + d[1] ** 2 + d[2] ** 2)));
  return Math.hypot(v[0] - t * d[0], v[1] - t * d[1], v[2] - t * d[2]);
}}));
const poses = [w.start.s, 10, 60, 119].map((s) => {{
  const p = m.walkerPose(w, a, s);
  return {{s, at: p.at, sag: p.sag, n: p.points.length, first: p.points[0], last: p.points[p.points.length - 1],
          near: near(p.at, p.points), yaw: p.yaw}};
}});
const buf = new Float32Array(60 * 6), pts = m.resample(w.unloaded);
m.writeSegments(pts, {{cx: 100, cy: 200, h0: 300}}, buf);
console.log(JSON.stringify({{poses, start: w.start, span: w.span, n: pts.length, seg: Array.from(buf.slice(0, 9)), p1: pts[1],
  readout: m.readoutOf({{d: [0, 50, 120.2], z: [1, 2, 3], min: [50, 7.25], min_nmpt: [40, -0.5], water_m: 0, filled_m: 0}}),
  clear: m.readoutOf({{d: [0, 120.2], z: [1, 3], min: [50, 7.25], min_nmpt: null, water_m: 0, filled_m: 0}}).overTrees,
  text: m.metres(7.26)}}));""")
    span = found["span"]
    assert span == pytest.approx(120)
    for pose in found["poses"]:
        t = pose["s"] / span
        assert pose["n"] == 61 and pose["first"] == pytest.approx([100.5, 200.5, 350.0], abs=1e-6)
        assert pose["last"] == pytest.approx([220.5, 200.5, 340.0], abs=1e-6)
        assert pose["at"][:2] == pytest.approx([100.5 + 120 * t, 200.5], abs=1e-6)
        assert pose["at"][2] == pytest.approx(350.0 - 10 * t - pose["sag"], abs=1e-6)
        assert pose["near"] < 0.05  # standing on the drawn curve
        assert pose["yaw"] == pytest.approx(math.pi / 2)  # its front (+Z) turned east, along the line
    start = found["poses"][0]
    _, envelope = sag.envelope(span, 10.0, rig)
    assert start["sag"] == pytest.approx(envelope.max(), abs=1e-6) and found["start"]["s"] == start["s"]
    assert found["n"] == 61
    p1 = [found["p1"][0] - 100, found["p1"][2] - 300, -(found["p1"][1] - 200)]  # in the scene's axes
    assert found["seg"] == pytest.approx([0.5, 50, -0.5, *p1, *p1], abs=1e-3)
    assert found["readout"] == {"length": 120.2, "clearance": 7.25, "overTrees": True,
                                 "verdict": "terrain_only"} and found["clear"] is False
    assert found["text"] == "7.3"


def test_view3d_interaction(tmp_path):
    """view3d/interact.ts: the walker dragged to the point of the span nearest the pointer's ray, the walk's start,
    the pin's threshold, the moved line for /api/profile and the queue of its requests (300 ms after a release,
    one in flight, a release during it waiting and only the newest sent, answers of older or cancelled keys
    dropped)."""
    found = run_ts(tmp_path, "view3d/interact", """
const near = [
  m.nearestOnSegment([30, 50, 100], [0, -0.6, -0.8], [0, 0, 0], [100, 0, 0]),  // looking down at x = 30
  m.nearestOnSegment([-50, 10, 0], [1, 0, 0], [0, 0, 0], [100, 0, 0]),       // along the line: its near end
  m.nearestOnSegment([500, 10, 0], [1, 0, 0], [0, 0, 0], [100, 0, 0]),       // past the far end
  m.nearestOnSegment([70, 10, 10], [0, 0.6, 0.8], [0, 0, 0], [100, 0, 0]),   // pointing away: the nearest point
  m.nearestOnSegment([0, 0, 0], [0, 0, 1], [5, 0, 0], [5, 0, 0]),            // no span
];
let now = 0, timers = [], calls = [], answers = [], resolvers = {};
const clock = {setTimeout(fn, ms) { const h = {at: now + ms, fn}; timers.push(h); return h; },
               clearTimeout(h) { timers = timers.filter((x) => x !== h); }};
const advance = (ms) => { now += ms; for (const h of timers.filter((x) => x.at <= now)) { timers = timers.filter((x) => x !== h); h.fn(); } };
const q = m.profileQueue((key) => { calls.push(key); return new Promise((ok, no) => { resolvers[key] = {ok, no}; }); },
                         (o) => answers.push(o.key + ("value" in o ? ":" + o.value : ":error")), 300, clock);
const tick = () => new Promise((r) => setTimeout(r, 0));
(async () => {
  const log = [];
  q.push("a"); advance(200); q.push("b"); advance(299); log.push(calls.slice());  // debounced: nothing yet
  advance(1); log.push(calls.slice());                                             // b sent
  q.push("c"); advance(300); q.push("d"); advance(300); log.push(calls.slice());    // in flight: c, d wait
  resolvers.b.ok(1); await tick(); log.push(calls.slice(), answers.slice());        // b dropped, d sent (not c)
  resolvers.d.ok(2); await tick(); log.push(answers.slice());
  q.push("e"); advance(300); q.cancel(); resolvers.e.ok(3); await tick(); log.push(answers.slice(), q.sent);
  q.push("f"); advance(300); resolvers.f.no(new Error("429")); await tick(); log.push(answers.slice());
  console.log(JSON.stringify({near, log, walk: [m.walkFrom(12, 100), m.walkFrom(100, 100), m.walkFrom(-1, 100)],
    pin: [m.pinShown(6), m.pinShown(19.9), m.pinShown(20), m.pinShown(Infinity)], below: m.PIN_BELOW_PX,
    line: m.lineParam([19.75627221, 50.15595081], [19.7, 50.2])}));
})();""")
    near = found["near"]
    assert near[0] == pytest.approx(0.3) and near[1] == 0 and near[2] == 1
    assert near[3] == pytest.approx(0.7) and near[4] == 0
    log = found["log"]
    assert log[0] == [] and log[1] == ["b"] and log[2] == ["b"]
    assert log[3] == ["b", "d"] and log[4] == []
    assert log[5] == ["d:2"]
    assert log[6] == ["d:2"] and log[7] == 3  # e sent, its answer dropped
    assert log[8] == ["d:2", "f:error"]
    assert found["walk"] == [12, 0, 0]
    assert found["pin"] == [True, True, False, False] and found["below"] == 20
    assert found["line"] == "50.1559508,19.7562722,50.2000000,19.7000000"


def test_view3d_pin_placement(tmp_path):
    """view3d/interact.ts pinPlacement (round 2, point 1): the pin's tip 14 px above the unloaded webbing at the
    walker's place along the walker's own up on the screen, or 3 px over the head when that is higher (or the
    webbing's point is missing); the leader from the head to the tip; segmentBox turns two points into an element
    of a length and a rotation; webbing.ts unloadedAt: the unloaded curve's point at the walker's x and y."""
    rig = sag.Rigging()
    rigging = {"pretension": rig.pretension, "stretch": rig.stretch, "webbing_weight": rig.webbing_weight,
               "athlete_mass": rig.athlete_mass, "fall_zone": rig.fall_zone}
    anchors = [{"x": 100.5, "y": 200.5, "h": 350.0}, {"x": 220.5, "y": 200.5, "h": 340.0}]
    found = run_ts(tmp_path, "view3d/webbing", f"""
const a = {json.dumps(anchors)}, w = m.webbing(a, {json.dumps(rigging)});
const at = (s) => m.unloadedAt(w, a, s);
console.log(JSON.stringify({{
  ends: [at(0), at(w.span), at(-5), at(w.span + 5)], mid: at(60), chord: 350 - 10 * 60 / 120,
  along: [1, 17, 40, 77, 100].map(at),
  none: m.unloadedAt({{...w, estimate: {{...w.estimate, unloaded: []}}}}, a, 10)}}));""")
    start, end = found["ends"][0], found["ends"][1]
    assert start == pytest.approx([100.5, 200.5, 350.0], abs=1e-6)
    assert end == pytest.approx([220.5, 200.5, 340.0], abs=1e-6)
    assert found["ends"][2] == start and found["ends"][3] == end  # clamped to the span
    mid = found["mid"]
    assert mid[:2] == pytest.approx([160.5, 200.5], abs=1e-6)
    assert 0 < found["chord"] - mid[2] < 10  # below the chord by the unloaded webbing's sag
    for p, s in zip(found["along"], [1, 17, 40, 77, 100]):
        assert p[0] == pytest.approx(100.5 + s, abs=1e-6) and p[1] == pytest.approx(200.5)
    assert found["none"] is None
    found = run_ts(tmp_path, "view3d/interact", """
const feet = {x: 100, y: 200}, head = {x: 100, y: 184};
const P = (webbing, f = feet, h = head) => m.pinPlacement(f, h, webbing);
console.log(JSON.stringify({
  lift: [m.PIN_LIFT_PX, m.PIN_HEAD_GAP_PX],
  over: P({x: 100, y: 190}),                  // the webbing below the head: 14 px over it
  high: P({x: 100, y: 170}),                  // the webbing above the head: still 14 px over the webbing
  low: P({x: 100, y: 200}),                   // the webbing at the feet: 14 px over it is under the head's own
  missing: P(null),
  tilted: P({x: 3, y: -2}, {x: 0, y: 0}, {x: 3, y: -4}),  // the walker's up (0.6, -0.8)
  upsideDown: P(null, {x: 10, y: 10}, {x: 10, y: 14}),
  flat: P(null, {x: 10, y: 10}, {x: 10, y: 10}),
  boxes: [m.segmentBox({x: 0, y: 10}, {x: 0, y: 0}), m.segmentBox({x: 10, y: 0}, {x: 0, y: 0}),
          m.segmentBox({x: -3, y: 4}, {x: 0, y: 0}), m.segmentBox({x: 5, y: 5}, {x: 5, y: 5})],
}));""")
    assert found["lift"] == [14, 3]
    assert found["over"]["tip"] == {"x": 100, "y": 176}  # 190 - 14: higher than 184 - 3
    assert found["over"]["leader"] == {"from": {"x": 100, "y": 184}, "to": {"x": 100, "y": 176}}
    assert found["high"]["tip"] == {"x": 100, "y": 156}
    assert found["low"]["tip"] == {"x": 100, "y": 181}  # 3 px over the head
    assert found["low"]["leader"]["from"] == {"x": 100, "y": 184}
    assert found["missing"]["tip"] == {"x": 100, "y": 181}
    tip = found["tilted"]["tip"]
    assert (tip["x"], tip["y"]) == pytest.approx((3 + 0.6 * 14, -2 - 0.8 * 14))
    assert found["upsideDown"]["tip"]["y"] == pytest.approx(11)  # up is towards the top of the screen
    assert found["flat"]["tip"] == {"x": 10, "y": 7}
    down, right, back, none = found["boxes"]
    assert down["length"] == 10 and down["angle"] == pytest.approx(0)
    assert right["length"] == 10 and right["angle"] == pytest.approx(-math.pi / 2)  # +y turned counter-clockwise onto +x
    assert back["length"] == 5 and back["angle"] == pytest.approx(math.atan2(3, 4))
    assert none == {"length": 0, "angle": 0}


def test_view3d_credits_box(tmp_path):
    """view3d/scene.ts creditsBox (round 2, point 6): the data credits behind their button at every width, open at
    the start from 768 px up and folded under it unless the user chose before ("open"/"folded" in the browser's
    storage under findaline.view3d.credits, written on each click); a storage that throws changes nothing but the
    memory; the imagery's credits stay out of the fold; the focus returns to the new button."""
    found = run_ts(tmp_path, "view3d/scene", r"""
const make = (stored, wide, broken = false) => {
  const written = [];
  const store = broken ? {getItem() { throw new Error("denied"); }, setItem() { throw new Error("denied"); }}
                       : {getItem: (k) => (k === m.CREDITS_KEY ? stored : null), setItem: (k, v) => written.push([k, v])};
  let focused = 0, handler = null;
  const box = {innerHTML: "", hidden: null, classList: {toggle(c, on) { box.hidden = on; }},
               addEventListener(type, fn) { if (type === "click") handler = fn; },
               querySelector(sel) { return sel === ".u-credits-toggle" ? {focus() { focused++; }} : null; }};
  const credits = m.creditsBox(box, store, () => wide);
  credits.set("data", "<b>Data</b>", 1);
  credits.set("imagery", "<i>Imagery</i>", 2);
  const state = () => ({
    open: /class="u-credits u-open"/.test(box.innerHTML), expanded: (box.innerHTML.match(/aria-expanded="(\w+)"/) || [])[1],
    imageryOutside: /<span class="v3-credit"><i>Imagery<\/i><\/span>/.test(box.innerHTML),
    button: /<button type="button" class="u-credits-toggle"/.test(box.innerHTML)});
  const click = () => handler({target: {closest: (sel) => (sel === ".u-credits-toggle" ? {} : null)}});
  const other = () => handler({target: {closest: () => null}});
  return {box, written, state, click, other, focused: () => focused};
};
const out = {};
let c = make(null, true);
out.wide = c.state(); c.click(); out.wideClicked = [c.state(), c.written.slice(), c.focused()];
c.other(); out.otherClick = [c.written.length, c.focused()];
c = make(null, false);
out.narrow = c.state(); c.click(); out.narrowClicked = [c.state(), c.written.slice()]; c.click(); out.narrowAgain = [c.state(), c.written.slice(-1)];
out.chosen = [make("folded", true).state().open, make("open", false).state().open, make("junk", true).state().open, make("junk", false).state().open];
c = make(null, true, true);
out.broken = c.state(); c.click(); out.brokenClicked = c.state();
console.log(JSON.stringify(out));""")
    assert found["wide"] == {"open": True, "expanded": "true", "imageryOutside": True, "button": True}
    assert found["wideClicked"][0]["open"] is False and found["wideClicked"][0]["expanded"] == "false"
    assert found["wideClicked"][1] == [["findaline.view3d.credits", "folded"]] and found["wideClicked"][2] == 1
    assert found["otherClick"] == [1, 1]  # a click elsewhere in the box changes nothing
    assert found["narrow"] == {"open": False, "expanded": "false", "imageryOutside": True, "button": True}
    assert found["narrowClicked"][0]["open"] is True
    assert found["narrowClicked"][1] == [["findaline.view3d.credits", "open"]]
    assert found["narrowAgain"][0]["open"] is False and found["narrowAgain"][1] == [["findaline.view3d.credits", "folded"]]
    assert found["chosen"] == [False, True, True, False]  # a stored choice wins; anything else: by the width
    assert found["broken"]["open"] is True and found["brokenClicked"]["open"] is False  # storage denied: still works


def test_view3d_imagery_counts_in_the_pill(tmp_path):
    """view3d/imagery.ts (round 2, point 2): the tiles loaded are counted in the stage's activity pill (entry
    "imagery": "Imagery 3 of 12" and the fraction), no more often than COUNT_MS and ending at all of them; the entry
    is cleared when the loading ends, when Shaded or Edges replaces it, and on dispose; a kind started over another
    keeps one entry."""
    from test_view3d_tiles import AFFINE, CX, CY, FAKE_DOM, GEOPORTAL
    ax, ay = CX - 100, CY + 50
    meta = {"left": CX - 768.5, "top": CY + 768.5, "width": 1537, "height": 1537, "res": 1, "affine": AFFINE,
            "anchors": [{"x": ax, "y": ay, "h": 400}, {"x": ax + 80, "y": ay, "h": 395}],
            "ortho": {**GEOPORTAL, "cache": "../../cache/orthophoto/poland/wm256"}, "attribution": None}
    bounds = [{"x0": ax - 60, "y0": ay - 60, "x1": ax + 140, "y1": ay + 60},
              {"x0": CX + 600, "y0": CY + 600, "x1": CX + 900, "y1": CY + 900}]
    found = run_ts(tmp_path, "view3d/imagery", f"""
const META = {json.dumps(meta)}, BOUNDS = {json.dumps(bounds)};
{FAKE_DOM}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {{
  const im = m.createImagery(scene, {{runId: "r1", esriKey: "key"}});
  await im.set("ortho");
  const loaded = activity.splice(0);
  await im.set("esri");
  const second = activity.splice(0);
  im.set("ortho");             // not awaited ...
  await wait(0);
  const mid = activity.splice(0);
  await im.set("shaded");      // ... replaced by Shaded before it ends
  await wait(20);
  const replaced = activity.splice(0);
  await im.set("ortho");
  activity.splice(0);
  im.dispose();
  console.log(JSON.stringify({{loaded, second, mid, replaced, disposed: activity.splice(0),
                              toolbar: toolbar.children[0].children.map((c) => c.className)}}));
}})();""")
    loaded = found["loaded"]
    sets = [e for e in loaded if e[0] == "set"]
    assert sets and loaded[-1] == ["clear", "imagery"] and all(e[1] == "imagery" for e in loaded)
    total = int(re.search(r" of (\d+)$", sets[0][2]).group(1))
    assert total > 3 and sets[0][2] == f"Imagery 0 of {total}" and sets[0][3] == 0
    assert sets[-1][2] == f"Imagery {total} of {total}" and sets[-1][3] == 1  # all of them, whatever the throttle
    fractions = [e[3] for e in sets]
    assert fractions == sorted(fractions) and len(sets) < total  # at most every COUNT_MS: fewer than the tiles
    assert [e[0] for e in found["second"]][-1] == "clear" and found["second"][0][0] == "set"
    assert found["mid"] and found["mid"][-1][0] == "set"
    assert found["replaced"] == [["clear", "imagery"]]  # the stopped loading adds nothing after the clear
    assert found["disposed"] == [["clear", "imagery"]]
    assert "u-small v3-imagery-status" not in found["toolbar"]


def test_view3d_imagery_says_what_failed(tmp_path):
    """view3d/imagery.ts: tiles that could not be loaded are named in a notice of the activity pill with "Try
    again" (their number, or that the service does not answer); a service failing REFUSED_AFTER times in a row is
    not asked for its other tiles; a chunk none of whose tiles came is shaded, not a flat picture; the notice goes
    when a loading succeeds and when Shaded is chosen."""
    from test_view3d_tiles import AFFINE, CX, CY, FAKE_DOM
    ax, ay = CX - 100, CY + 50
    meta = {"left": CX - 768.5, "top": CY + 768.5, "width": 1537, "height": 1537, "res": 1, "affine": AFFINE,
            "anchors": [{"x": ax, "y": ay, "h": 400}, {"x": ax + 80, "y": ay, "h": 395}], "ortho": None,
            "attribution": None}
    bounds = [{"x0": ax - 300, "y0": ay - 300, "x1": ax + 300, "y1": ay + 300},
              {"x0": CX + 300, "y0": CY + 300, "x1": CX + 760, "y1": CY + 760}]
    found = run_ts(tmp_path, "view3d/imagery", f"""
const META = {json.dumps(meta)}, BOUNDS = {json.dumps(bounds)};
{FAKE_DOM}
// Esri's tiles (one image a tile): all refused, one tile failing, or all answered
let mode = "refuse", bad = null;
const base = (v) => v.replace(/[?&]_fal3d=[^&]*/, "");
global.Image = class {{
  set src(v) {{
    this._src = v; if (!v) return;
    loads.push(v);
    if (mode === "one" && bad === null) bad = base(v);
    const fails = mode === "refuse" || (mode === "one" && base(v) === bad);
    setTimeout(() => (fails ? this.onerror : this.onload)?.(), 1);
  }}
  get src() {{ return this._src; }}
}};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
// the pill's notice of the failed tiles (the activity's entry "imagery-failed"): what it says last, or "cleared"
const state = () => {{
  const log = activity.splice(0), mine = log.filter((e) => e[1] === "imagery-failed").at(-1) || null;
  return {{notice: mine && mine[0] === "notice" ? mine.slice(2) : mine && "cleared", loads: loads.splice(0).length,
          total: Number((log.find((e) => e[0] === "set") || [0, 0, " of 0"])[2].split(" of ")[1]),
          last: [0, 1].map((k) => (textures.filter((x) => x[0] === k).at(-1) || [k, "none"])[1])}};
}};
(async () => {{
  const im = m.createImagery(scene, {{runId: "r1", esriKey: "key"}});
  await im.set("esri");
  const out = {{refusedAfter: m.REFUSED_AFTER, refused: state()}};
  mode = "one";
  await im.set("esri");
  out.one = state();
  mode = "refuse";
  await im.set("esri");
  state();
  mode = "ok";
  scene.noticeAction.onClick();  // Try again: the loading it starts ends with the clear of the pill's count
  for (const t0 = Date.now(); !activity.some((e) => e[0] === "clear" && e[1] === "imagery") && Date.now() - t0 < 10000;) await wait(5);
  out.again = state();
  mode = "one"; bad = null;
  await im.set("esri");
  await im.set("shaded");
  out.shaded = state();
  console.log(JSON.stringify(out));
}})();""")
    refused, total = found["refused"], found["refused"]["total"]
    assert total > 2 * found["refusedAfter"], found  # enough tiles for the refusal to save requests
    assert refused["notice"] == ["The imagery service does not answer: the terrain is shaded where its tiles are missing.",
                                 "Try again"]
    # the failures in a row and what was in flight beside them (six at a time), each asked twice, and the six of
    # the loading the page began by itself: fewer requests than one a tile
    assert refused["loads"] <= 2 * (found["refusedAfter"] + 2 * 6) + 6 < total, found
    assert refused["last"] == [None, None]  # shaded chunks, no flat picture of the terrain's colour
    one = found["one"]
    assert one["notice"] == [f"1 of {total} imagery tiles could not be loaded.", "Try again"]
    assert one["loads"] == total + 1 and any(t for t in one["last"])  # the one tile asked twice; its chunk keeps its picture
    again = found["again"]
    assert again["notice"] == "cleared" and again["loads"] == total and all(again["last"])
    assert found["shaded"]["notice"] == "cleared"  # Shaded shows no failed tiles of the kind before


def test_view3d_verdict(tmp_path):
    """view3d/webbing.ts: a line's verdict from its profile (fits; over the terrain only when the surface model's
    clearance is ≤ 0; does not fit when the terrain's is below 0, whatever the surface's), its colour token and
    the readout's text with the minus sign kept."""
    found = run_ts(tmp_path, "view3d/webbing", """
const p = (min, nmpt) => ({d: [0, 100], z: [1, 2], min: [50, min], min_nmpt: nmpt === null ? null : [40, nmpt], water_m: 0, filled_m: 0});
const cases = [p(3, null), p(3, 1), p(3, 0), p(3, -0.5), p(0, null), p(0, -1), p(-0.01, null), p(-2.8, 5), p(-2.8, -3)];
console.log(JSON.stringify({verdicts: cases.map((c) => m.verdictOf(c)), colours: cases.map((c) => m.VERDICT_COLOUR[m.verdictOf(c)]),
  readout: m.readoutOf(p(-2.8, -3)), text: m.metres(-2.84)}));""")
    assert found["verdicts"] == ["fits", "fits", "terrain_only", "terrain_only", "fits", "terrain_only", "no_fit",
                                 "no_fit", "no_fit"]
    assert found["colours"][:4] == ["--clear", "--clear", "--trees", "--trees"] and found["colours"][-1] == "--bad"
    assert found["readout"] == {"length": 100, "clearance": -2.8, "overTrees": False, "verdict": "no_fit"}
    assert found["text"] == "-2.8"


def test_view3d_walker_views(tmp_path):
    """view3d/look.ts (docs/3d-view-contract.md, "Wave F"): the cameras of the walker's eyes (1.6 m over the feet,
    along the gaze) and of behind the walker (5 m back from its chest along the gaze, so above it when looking
    down), the walker's yaw turning both, the pitch clamped per view; a drag's turn (eyes: grabbing the world, a
    drag over the stage's height turns by the field of view; behind: as the orbit turns, π a height); the phone's
    heading and pitch from DeviceOrientationEvent's angles (portrait and landscape, the screen's angle needed to
    hold the heading when the phone tilts, steady when it points down), the gaze's offset from it (turning right
    turns the view right, across ±π) and the dead band of the sensors' noise."""
    found = run_ts(tmp_path, "view3d/look", """
const r = (v) => v === null ? null : Array.isArray(v) ? v.map(r) : (typeof v === "object" && v !== null ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, r(x)])) : Math.round(v * 1e6) / 1e6);
const feet = [10, 2, -5];
const look = (a, angle) => { const l = m.deviceLook(...a, angle); return l && r(l); };
console.log(JSON.stringify(r({
  eyes: m.cameraPose("eyes", {feet, yaw: 0}, {yaw: 0, pitch: 0}),
  eyesTurned: m.cameraPose("eyes", {feet, yaw: Math.PI / 2}, {yaw: 0, pitch: 0}),
  eyesLeft: m.cameraPose("eyes", {feet, yaw: 0}, {yaw: Math.PI / 2, pitch: 0}),
  eyesUp: m.cameraPose("eyes", {feet, yaw: 0}, {yaw: 0, pitch: 3}),
  behind: m.cameraPose("behind", {feet, yaw: 0}, m.VIEW_SPECS.behind.start),
  behindLow: m.cameraPose("behind", {feet, yaw: 0}, {yaw: 0, pitch: 1}),
  starts: [m.VIEW_SPECS.eyes.start, m.VIEW_SPECS.behind.start], fovs: [m.VIEW_SPECS.eyes.fov, m.VIEW_SPECS.behind.fov],
  dragEyes: m.dragGaze("eyes", {yaw: 0, pitch: 0}, 100, 50, 700),
  dragEyesDown: m.dragGaze("eyes", {yaw: 0, pitch: 0}, 0, 1e6, 700),
  dragBehind: m.dragGaze("behind", {yaw: 0, pitch: -0.3}, 100, -50, 700),
  dragBehindUp: m.dragGaze("behind", {yaw: 0, pitch: -0.3}, 0, -1e6, 700),
  north: look([0, 90, 0], 0), east: look([-90, 90, 0], 0), up: look([0, 120, 0], 0),
  landscape: look([0, 0, -90], 90), landscapeDown: look([0, 0, -60], 90), landscapeAsPortrait: look([0, 0, -60], 0),
  flat: look([0, 0, 0], 0), flatTurned: look([-90, 0, 0], 0), none: m.deviceLook(null, 90, 0, 0),
  right: m.motionOffset({heading: 0, pitch: 0.1}, {heading: 0.5, pitch: 0.3}),
  across: m.motionOffset({heading: 3.0, pitch: 0}, {heading: -3.0, pitch: 0}),
  moved: [m.gazeMoved({yaw: 0, pitch: 0}, {yaw: 0.001, pitch: -0.001}), m.gazeMoved({yaw: 0, pitch: 0}, {yaw: 0.01, pitch: 0}),
          m.gazeMoved({yaw: 3.14159, pitch: 0}, {yaw: -3.14159, pitch: 0})],
})));""")
    approx = lambda v: pytest.approx(v, abs=1e-6)  # noqa: E731
    assert found["eyes"] == {"position": [10, 3.6, -5], "target": approx([10, 3.6, -4])}
    assert found["eyesTurned"]["target"] == approx([11, 3.6, -5])   # the walker's yaw turns the gaze
    assert found["eyesLeft"]["target"] == approx([11, 3.6, -5])     # facing +Z (south), a yaw of +π/2 is east: left
    assert found["eyesUp"]["target"][1] == approx(3.6 + math.sin(1.45))  # clamped, never upside down
    c, s = math.cos(0.3), math.sin(0.3)
    assert found["behind"] == {"position": approx([10, 3.2 + 5 * s, -5 - 5 * c]), "target": [10, 3.2, -5]}
    assert found["behindLow"]["position"][1] == approx(3.2 - 5 * math.sin(0.25))  # at most 0.25 rad from below
    assert found["starts"] == [{"yaw": 0, "pitch": -0.2}, {"yaw": 0, "pitch": -0.3}] and found["fovs"] == [60, 60]
    k = math.radians(60) / 700
    assert found["dragEyes"] == {"yaw": approx(100 * k), "pitch": approx(50 * k)}
    assert found["dragEyesDown"]["pitch"] == 1.45
    assert found["dragBehind"] == {"yaw": approx(-100 * math.pi / 700), "pitch": approx(-0.3 + 50 * math.pi / 700)}
    assert found["dragBehindUp"]["pitch"] == 0.25
    assert found["north"] == {"heading": 0, "pitch": 0}
    assert found["east"] == {"heading": approx(math.pi / 2), "pitch": 0}   # turned right
    assert found["up"] == {"heading": 0, "pitch": approx(math.pi / 6)}      # tilted up
    assert found["landscape"] == {"heading": approx(math.pi / 2), "pitch": 0}
    assert found["landscapeDown"] == {"heading": approx(math.pi / 2), "pitch": approx(-math.pi / 6)}
    assert abs(found["landscapeAsPortrait"]["heading"] - math.pi / 2) > 0.3  # the screen's angle is needed
    assert found["flat"] == {"heading": 0, "pitch": approx(-math.pi / 2)}  # pointing down: the screen's up
    assert found["flatTurned"]["heading"] == approx(math.pi / 2) and found["none"] is None
    assert found["right"] == {"yaw": -0.5, "pitch": approx(0.2)}
    assert found["across"]["yaw"] == approx(-(2 * math.pi - 6.0))
    assert found["moved"] == [False, True, False]


def test_view3d_walker_zoom(tmp_path):
    """view3d/look.ts (docs/3d-view-contract.md, "Wave F2"): the eyes' vertical angle from the horizontal one and
    the canvas's aspect (60° wide on a desktop and on an upright phone), the zoom's range (eyes about 110° to ×8 of
    60°, behind 1.5 to 30 m), the buttons' steps onto the grid of √2 and their clamps, the wheel's and the pinch's
    factors, the indicator's text, the camera behind at the zoom's distance and a drag's turn given by the view."""
    found = run_ts(tmp_path, "view3d/look", """
const r = (v) => v === null ? null : Array.isArray(v) ? v.map(r) : (typeof v === "object" && v !== null ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, r(x)])) : (typeof v === "number" ? Math.round(v * 1e6) / 1e6 : v));
const steps = (view, z, dir, n) => { const out = []; for (let i = 0; i < n; i++) { z = m.zoomStep(view, z, dir); out.push(z); } return out; };
console.log(JSON.stringify(r({
  vDesktop: m.verticalFov(60, 1.5), vPhone: m.verticalFov(60, 390 / 600), vSquare: m.verticalFov(90, 1), vBad: m.verticalFov(60, 0),
  camEyes: m.cameraFov("eyes", 1, 2), camEyes2: m.cameraFov("eyes", 2, 1), camBehind: m.cameraFov("behind", 3, 0.5),
  eyesRange: m.zoomRange("eyes"), behindRange: m.zoomRange("behind"),
  angles: [m.eyesAngle(1), m.eyesAngle(m.zoomRange("eyes")[0]), m.eyesAngle(8)],
  distances: [m.behindDistance(1), ...m.zoomRange("behind").map(m.behindDistance)],
  eyesIn: steps("eyes", 1, 1, 8), eyesOut: steps("eyes", 1, -1, 4), behindIn: steps("behind", 1, 1, 5),
  behindOut: steps("behind", 1, -1, 7), fromBetween: [m.zoomStep("eyes", 1.2, 1), m.zoomStep("eyes", 1.2, -1)],
  clamps: [m.zoomBy("eyes", 4, 10), m.zoomBy("eyes", 1, 0.01), m.zoomBy("behind", 1, 1.5), m.clampZoom("eyes", NaN)],
  wheel: [m.wheelFactor(-100), m.wheelFactor(100), m.wheelFactor(3, 1), m.wheelFactor(1e6), m.wheelFactor(0), m.wheelFactor(NaN)],
  pinch: [m.pinchFactor([0, 0, 100, 0], [0, 0, 200, 0]), m.pinchFactor([10, 10, 10, 70], [0, 0, 0, 30]),
          m.pinchFactor([5, 5, 5, 5], [0, 0, 50, 0])],
  labels: [m.zoomLabel("eyes", 1), m.zoomLabel("eyes", Math.SQRT2), m.zoomLabel("eyes", 2), m.zoomLabel("eyes", 0.5),
           m.zoomLabel("eyes", 8), m.zoomLabel("behind", 1), m.zoomLabel("behind", Math.SQRT2), m.zoomLabel("behind", 5 / 14.14),
           m.zoomLabel("behind", 5 / 30)],
  behindPose: m.cameraPose("behind", {feet: [0, 0, 0], yaw: 0}, {yaw: 0, pitch: 0}, 12),
  dragTurn: m.dragGaze("eyes", {yaw: 0, pitch: 0}, 70, 0, 700, 0.1),
})));""")
    approx = lambda v: pytest.approx(v, abs=1e-5)  # noqa: E731
    v = lambda h, a: math.degrees(2 * math.atan(math.tan(math.radians(h) / 2) / a))  # noqa: E731
    assert found["vDesktop"] == approx(v(60, 1.5)) and found["vPhone"] == approx(v(60, 0.65))
    assert found["vPhone"] > 60 > found["vDesktop"]  # an upright phone: taller than wide
    assert found["vSquare"] == approx(90) and found["vBad"] == approx(60)
    assert found["camEyes"] == approx(v(60, 2))
    assert found["camEyes2"] == approx(2 * math.degrees(math.atan(math.tan(math.radians(30)) / 2)))
    assert found["camBehind"] == 60  # behind the walker: a vertical angle, whatever the zoom
    t30 = math.tan(math.radians(30))
    assert found["eyesRange"] == approx([t30 / math.tan(math.radians(55)), 8])
    assert found["behindRange"] == approx([5 / 30, 5 / 1.5])
    assert found["angles"][0] == approx(60) and found["angles"][1] == approx(110)
    assert 8 < found["angles"][2] < 8.5  # ×8: about 8°
    assert found["distances"] == approx([5, 30, 1.5])
    s2 = math.sqrt(2)
    assert found["eyesIn"] == approx([s2, 2, 2 * s2, 4, 4 * s2, 8, 8, 8])  # clamped at ×8
    assert found["eyesOut"] == approx([1 / s2, 0.5, found["eyesRange"][0], found["eyesRange"][0]])
    assert found["behindIn"] == approx([s2, 2, 2 * s2, 5 / 1.5, 5 / 1.5])  # nearest 1.5 m
    assert [5 / z for z in found["behindOut"]] == pytest.approx([5 * s2, 10, 10 * s2, 20, 20 * s2, 30, 30], rel=1e-4)
    assert found["fromBetween"] == approx([s2, 1])  # onto the grid
    assert found["clamps"] == approx([8, found["eyesRange"][0], 1.5, 1])
    w = found["wheel"]
    assert w[0] == approx(math.exp(0.2)) and w[1] == approx(math.exp(-0.2)) and w[2] == approx(math.exp(-0.096))
    assert w[3] == approx(math.exp(-1)) and w[4] == 1 and w[5] == 1
    assert found["pinch"] == approx([2, 0.5, 1])
    assert found["labels"] == ["1", "1.4", "2", "0.5", "8", "5", "3.5", "14", "30"]
    assert found["behindPose"] == {"position": approx([0, 1.2, -12]), "target": [0, 1.2, 0]}
    assert found["dragTurn"] == {"yaw": approx(0.01), "pitch": 0}


def test_view3d_feature_edges(tmp_path):
    """view3d/edges.ts: the mesh's feature edges (an edge two faces share, turning by at least the angle; never
    an edge of one face, a degenerate face or the index entries past the surface's: the skirts), and the pass's
    sampling step (the pixel ratio, 1 to 2: lines one CSS pixel wide)."""
    found = run_ts(tmp_path, "view3d/edges", """
// two faces folded along the edge A-B (A = vertex 0, B = vertex 1) by phi degrees, a skirt face after them
const fold = (phi) => {
  const r = phi * Math.PI / 180;
  return [0, 0, 0,  0, 0, 1,  1, 0, 0,  -Math.cos(r), Math.sin(r), 0,  0, -5, 0];
};
const faces = [0, 1, 2,  0, 3, 1,  0, 2, 4];
// two vertical faces (walls: y is up) meeting along the vertical edge A-B, folded by phi degrees
const wall = (phi) => {
  const r = phi * Math.PI / 180;
  return [0, 0, 0,  0, 1, 0,  1, 0, 0,  -Math.cos(r), 0, Math.sin(r),  0, -5, 0];
};
console.log(JSON.stringify({
  flat: m.featureEdges(fold(0), faces, 6).length, at20: m.featureEdges(fold(20), faces, 6).length,
  at20fine: Array.from(m.featureEdges(fold(20), faces, 6, 10)), at90: Array.from(m.featureEdges(fold(90), faces, 6)),
  skirt: m.featureEdges(fold(0), faces, 9).length / 6, degenerate: m.featureEdges([0, 0, 0, 1, 0, 0, 2, 0, 0, 0, 0, 1], [0, 1, 2, 0, 1, 3], 6).length,
  wall: m.featureEdges(wall(60), faces.slice(0, 6), 6).length,
  wallOnly: Array.from(m.featureEdges(wall(60), faces.slice(0, 6), 6, undefined, "only")),
  wallIn: m.featureEdges(wall(60), faces.slice(0, 6), 6, undefined, "in").length,
  ledgeOnly: m.featureEdges(fold(90), faces, 6, undefined, "only").length,
  angle: m.FEATURE_ANGLE, wallSlope: m.WALL_SLOPE, wallOpacity: m.WALL_OPACITY, silhouette: m.SILHOUETTE, crease: m.CREASE, strength: m.CREASE_STRENGTH,
  steps: [0.5, 1, 1.5, 2, 3, NaN].map(m.sampleStep), layer: m.TERRAIN_LAYER}));""")
    assert found["flat"] == 0 and found["at20"] == 0
    for segment in (found["at20fine"], found["at90"]):  # the edge A-B, either way round
        assert sorted([segment[:3], segment[3:]]) == [[0, 0, 0], [0, 0, 1]]
    assert found["skirt"] == 1  # past the surface: the skirt face turns by 90° from the first along A-C
    assert found["degenerate"] == 0
    # the edges between two faces of a wall apart (drawn at 35%: they crawled as the camera turned); a wall meeting
    # flat ground is no wall edge (at90 above: the first face flat, the second vertical)
    assert found["wall"] == 0 and found["wallIn"] == 6 and found["ledgeOnly"] == 0
    assert sorted([found["wallOnly"][:3], found["wallOnly"][3:]]) == [[0, 0, 0], [0, 1, 0]]
    assert found["wallSlope"] == 65 and found["wallOpacity"] == 0.35
    # the user's variant M of the prototype (docs/3d-view-contract.md, "Wave E")
    assert found["angle"] == 28 and found["silhouette"] == [0.012, 0.035] and found["crease"] == [0.1, 0.28]
    assert found["strength"] == 0.75 and found["layer"] == 1
    assert found["steps"] == [1, 1, 1.5, 2, 2, 1]


def test_view3d_imagery_edges(tmp_path):
    """view3d/imagery.ts with the "Edges" look on a fake scene that can draw it: the fourth kind after Shaded, no
    imagery credit, the scene's look switched on and off with the kind, the listeners told; without imagery the
    control offers Shaded and Edges with the note that there is none."""
    from test_view3d_tiles import AFFINE, CX, CY, FAKE_DOM, GEOPORTAL
    ax, ay = CX - 100, CY + 50
    meta = {"left": CX - 768.5, "top": CY + 768.5, "width": 1537, "height": 1537, "res": 1, "affine": AFFINE,
            "anchors": [{"x": ax, "y": ay, "h": 400}, {"x": ax + 80, "y": ay, "h": 395}],
            "ortho": {**GEOPORTAL, "cache": None}, "attribution": None}
    bounds = [{"x0": ax - 60, "y0": ay - 60, "x1": ax + 140, "y1": ay + 60},
              {"x0": CX + 600, "y0": CY + 600, "x1": CX + 900, "y1": CY + 900}]
    found = run_ts(tmp_path, "view3d/imagery", f"""
const META = {json.dumps(meta)}, BOUNDS = {json.dumps(bounds)};
{FAKE_DOM}
const looks = [], kinds = [];
scene.edgesSupported = true;
scene.setEdges = (on) => looks.push(on);
(async () => {{
  const im = m.createImagery(scene, {{runId: "r1", esriKey: null}});
  im.onChange((k) => kinds.push(k));
  const seg = toolbar.children[0].children[0];
  await new Promise((r) => setTimeout(r, 50));
  textures.splice(0);
  const out = {{available: im.available, buttons: seg.children.map((b) => b.textContent),
               notes: toolbar.children[0].children.length, first: looks.splice(0)}};
  await im.set("edges");
  out.edges = {{textures: textures.splice(0), imagery: credits.imagery || null, looks: looks.splice(0),
               checked: seg.children.map((b) => b.attrs["aria-checked"]), current: im.current,
               select: toolbar.children[0].children[1].value}};
  await im.set("shaded");
  out.shaded = {{looks: looks.splice(0)}};
  await im.set("edges");
  await im.set("ortho");
  out.ortho = {{looks: looks.splice(0), imagery: !!credits.imagery}};
  out.kinds = kinds;
  im.dispose();
  const bare = m.createImagery({{...scene, toolbar: new El("div"), meta: {{...META, ortho: null}}}}, {{runId: "r1", esriKey: null}});
  out.bare = {{available: bare.available}};
  console.log(JSON.stringify(out));
}})();""")
    assert found["available"] == ["ortho", "shaded", "edges"]
    assert found["buttons"] == ["Orthophoto", "Shaded", "Edges"]
    assert found["notes"] == 2  # the control and its select: there is imagery, no note; the count is in the pill
    assert found["first"] == [False]  # the orthophoto first: the look off
    edges = found["edges"]
    assert edges["current"] == "edges" and edges["imagery"] is None and edges["looks"] == [True]
    assert edges["textures"] == [[0, None, None], [1, None, None]]
    assert edges["checked"] == ["false", "false", "true"] and edges["select"] == "edges"  # the select in sync
    assert found["shaded"]["looks"] == [False]
    assert found["ortho"]["looks"] == [True, False] and found["ortho"]["imagery"]
    assert found["kinds"] == ["edges", "shaded", "edges", "ortho"]
    assert found["bare"]["available"] == ["shaded", "edges"]


def test_view3d_imagery_edges_note(tmp_path):
    """Without imagery but with the "Edges" look: the control (Shaded, Edges) and the note that there is none."""
    from test_view3d_tiles import EQUATOR, FAKE_DOM
    meta = {"left": 0, "top": 513, "width": 513, "height": 513, "res": 1, "affine": EQUATOR,
            "anchors": [{"x": 100, "y": 100, "h": 1}, {"x": 200, "y": 100, "h": 1}], "ortho": None, "attribution": None}
    found = run_ts(tmp_path, "view3d/imagery", f"""
const META = {json.dumps(meta)}, BOUNDS = [{{x0: 0, y0: 0, x1: 513, y1: 513}}, {{x0: 0, y0: 0, x1: 513, y1: 513}}];
{FAKE_DOM}
scene.edgesSupported = true;
scene.setEdges = () => {{}};
const im = m.createImagery(scene, {{runId: "r", esriKey: null}});
const row = toolbar.children[0];
console.log(JSON.stringify({{available: im.available, texts: row.children.map((c) => [c.className, c.textContent || null]),
                            buttons: row.children[0].children.map((b) => b.textContent)}}));""")
    assert found["available"] == ["shaded", "edges"]
    assert found["texts"] == [["u-seg", None], ["u-input v3-select", None],
                              ["u-small v3-imagery-note", "No imagery for this result: the terrain is shaded."]]
    assert found["buttons"] == ["Shaded", "Edges"]


def test_body_sized(tmp_path):
    """download.ts: the bytes a body will read, web.SIZE_HEADER first, Content-Length only when nothing compressed the
    body (a run's store's files: web.SIZED_FILES)."""
    sizes = run_ts(tmp_path, "download", r"""
const size = (h) => m.bodySize((name) => new Headers(h).get(name));
console.log(JSON.stringify({
  header: size({"x-findaline-bytes": "1000", "content-length": "300", "content-encoding": "gzip"}),
  length: size({"content-length": "300"}),
  gzip: size({"content-length": "300", "content-encoding": "gzip"}),
  none: size({}),
  name: m.SIZE_HEADER,
}));""")
    assert sizes == {"header": 1000, "length": 300, "gzip": None, "none": None, "name": web.SIZE_HEADER}


def _quarry():
    with open(os.path.join(REPO, "tests", "data", "profile_quarry.json"), encoding="utf-8") as f:
        return json.load(f)


def test_end_zone_rule_matches_python(tmp_path):
    """endzone.ts: zoneSteps is helpers.zone_steps (the same integer arithmetic), inZone at a DDA step's distance is
    the step's test (but for a rounding on the zone's edge), the rule's limit (formula) is max_safe_elevation raised by the lift and by the fall allowance
    in the zone (helpers.zone_offsets), liftChoices, and riggingNeed from a found line's values or a profile's."""
    rng = random.Random(4)
    cases = []
    for _ in range(3000):
        steps = rng.randint(2, 3000)
        length = steps * rng.choice([1.0, 2 ** 0.5, 1 + rng.random() * 0.42]) * rng.choice([0.5, 1, 2])
        cases.append([steps, length, rng.choice([0.0, 5.0, 10.0, 20.0, rng.random() * 50, length / 4]),
                      rng.choice([0.25, 0.5, 0.0, rng.random() * 0.5])])
    quarry = _quarry()
    found = run_ts(tmp_path, "endzone", f"""
const cases = {json.dumps(cases)}, q = {json.dumps(quarry)};
const kz = cases.map(([s, l, z, c]) => m.zoneSteps(s, l, z, c));
// inZone at a step's distance and the step's own test: they differ only on the zone's edge, by a rounding
const agree = cases.every(([s, l, z, c], n) => {{
  const zone = m.zoneMetres(l, z, c);
  for (let k = 1; k < s; k++) {{
    if (m.inZone(k * l / s, l, zone) === m.stepInZone(k, s, kz[n])) continue;
    if (Math.abs(Math.min(k, s - k) * l / s - zone) > 1e-9 * l) return false;
  }}
  return true;
}});
const rule = {{model: "formula", slope: 0.15, leashFall: 6, fall: 3, zone: m.zoneMetres(q.len, 5)}};
const lim = m.limits(q.len, q.e1 + 2, q.e2 + 2, rule, null);
const line = {{lift_needed: 0.4, lift_no_zone: 4.8}};
const profile = {{d: q.d, z: q.z, min: [3, 1.6], lift: 2, zone: 5, water_m: 0, filled_m: 0}};
console.log(JSON.stringify({{kz, agree,
  limit: q.d.map((d) => lim.limitAt(d)), strict: q.d.map((d) => lim.strict(d)),
  choices: [m.liftChoices(2), m.liftChoices(1.2), m.liftChoices(0.3)],
  saved: m.riggingNeed(line, null, rule), fromProfile: m.riggingNeed({{}}, profile, rule),
  none: m.riggingNeed({{}}, {{d: [0, 1], z: [1, 1], min: [0, 1], water_m: 0, filled_m: 0}}, rule),
  short: [m.shortMetres(2), m.shortMetres(1.5), m.shortMetres(0.25)]}}));""")
    assert found["kz"] == [helpers.zone_steps(*c) for c in cases]
    assert found["agree"] is True
    t = [d / quarry["len"] for d in quarry["d"]]
    for k, d in enumerate(quarry["d"]):
        strict = float(helpers.max_safe_elevation(t[k], quarry["len"], quarry["e1"], quarry["e2"])) + 2
        assert found["strict"][k] == pytest.approx(strict, abs=1e-9)
        zone = min(d, quarry["len"] - d) < 5
        assert found["limit"][k] == pytest.approx(strict + (helpers.LEASH_FALL if zone else 0), abs=1e-9)
    assert found["choices"] == [[0, 0.5, 1, 1.5, 2], [0, 0.5, 1, 1.2], [0, 0.3]]
    assert found["saved"] == {"needed": 0.4, "noZone": 4.8}
    # the need with the zone is the lift less the rule's smallest clearance; without it the smallest strict margin
    margins = [float(helpers.max_safe_elevation(t[k], quarry["len"], quarry["z"][0], quarry["z"][-1])) - z
               for k, z in enumerate(quarry["z"]) if 0 < k < len(quarry["z"]) - 1]
    assert found["fromProfile"]["needed"] == pytest.approx(0.4)
    assert found["fromProfile"]["noZone"] == pytest.approx(max(0.4, -min(margins)))
    assert found["none"] is None and found["short"] == ["2", "1.5", "0.3"]


LABEL_CASES = r"""
const out = [];
for (const [lift, endZone] of [[2, 5], [0, 0], [2, 0], [0, 5]]) for (const W of [360, 600, 1100]) for (const H of [120, 170, 250]) {
  const e1 = q.e1 + lift, e2 = q.e2 + lift, zone = E.zoneMetres(q.len, endZone);
  const rule = {model: "formula", slope: 0.15, leashFall: 6, fall: 3, zone};
  const lim = E.limits(q.len, e1, e2, rule, null);
  let min = null, high = null;
  for (let i = 1; i < q.d.length - 1; i++) {
    const c = lim.limitAt(q.d[i]) - q.z[i], h = lim.strict(q.d[i]) + 6 - q.z[i];
    if (!min || c < min[1]) min = [q.d[i], c];
    if (!high || h > high[1]) high = [q.d[i], h];
  }
  const values = q.z.concat([e1, e2, q.e1, q.e2]);
  for (let k = 0; k <= 40; k++) values.push(lim.limitAt(q.len * k / 40));
  const frame = m.chartFrame(W, H, q.len, values, false);
  const marks = {len: q.len,
    anchors: [{d: 0, ground: q.e1, post: lift, text: "A1 " + q.e1.toFixed(1) + " m" + (lift ? " +" + lift : "")},
              {d: q.len, ground: q.e2, post: lift, text: "A2 " + q.e2.toFixed(1) + " m" + (lift ? " +" + lift : "")}],
    aframe: lift ? [["A-frame " + lift + " m", lift + " m"], ["A-frame " + lift + " m", lift + " m"]] : undefined,
    min: {d: min[0], top: lim.limitAt(min[0]), bottom: lim.limitAt(min[0]) - min[1], at: "below",
          texts: ["min. clearance " + min[1].toFixed(1) + " m"]},
    highest: {d: high[0], top: lim.strict(high[0]) + 6, bottom: lim.strict(high[0]) + 6 - high[1], at: "middle",
              texts: ["highest " + high[1].toFixed(0) + " m above terrain", "highest " + high[1].toFixed(0) + " m"]},
    zone: zone ? {metres: zone, texts: ["no-fall zone " + endZone + " m", "zone " + endZone + " m"]} : null};
  const width = (text, bold) => L.estimateWidth(text, bold);
  const specs = m.labelSpecs(frame, marks, width);
  const placed = m.chartLabels(frame, marks, width);
  const bold = new Set(["anchor1", "anchor2"]);
  const boxes = placed.map((p) => L.boxOf(p.x, p.y, width(p.text, bold.has(p.id)), p.anchor));
  let overlaps = 0;
  for (let a = 0; a < boxes.length; a++) for (let b = a + 1; b < boxes.length; b++) if (L.intersects(boxes[a], boxes[b])) overlaps++;
  const bounds = m.labelBounds(frame);
  const outside = boxes.filter((b) => b.left < bounds.left || b.right > bounds.right || b.top < bounds.top || b.bottom > bounds.bottom).length;
  out.push({lift, endZone, W, H, specs: specs.map((s) => s.id), placed: placed.map((p) => p.id + ":" + p.text), overlaps, outside});
}
// the layout alone: a label with no room left is dropped, a higher priority wins the place, a short text is taken
const bounds = {left: 0, top: 0, right: 100, bottom: 30};
const spec = (id, priority, texts, x, y) => ({id, priority, texts: texts.map((t) => ({text: t, width: t.length * 6})),
                                             x, anchor: "start", y, yMin: y, yMax: y});
const crowd = L.layoutLabels([spec("low", 5, ["aaaaaaaaaa"], 0, 15), spec("high", 1, ["bbbbbbbbbb"], 10, 15),
                              spec("short", 3, ["cccccccccccccccc", "cc"], 80, 15)], bounds);
console.log(JSON.stringify({out, crowd}));
"""


def test_profile_labels_do_not_overlap(tmp_path):
    """The profile chart's labels (profilechart.ts with labels.ts' layout) on the quarry line of the mock-up, on
    A-frames of 2 m with a no-fall zone of 5 m and without either, at the 3D card's and the result's widths (360,
    600 and 1100 px) and heights: no two label boxes intersect, every box is inside the chart, the anchors' and the
    smallest clearance's labels are always there; the layout leaves out what cannot fit and keeps priorities."""
    quarry = _quarry()
    head = (f"const L = require({json.dumps(str(tmp_path / 'labels.cjs'))}), "
            f"E = require({json.dumps(str(tmp_path / 'endzone.cjs'))});\nconst q = {json.dumps(quarry)};\n")
    found = run_ts(tmp_path, "profilechart", head + LABEL_CASES, bundles={"labels": "labels", "endzone": "endzone"})
    for case in found["out"]:
        assert case["overlaps"] == 0 and case["outside"] == 0, case
        ids = [p.split(":")[0] for p in case["placed"]]
        assert {"anchor1", "anchor2", "min"} <= set(ids), case
        if case["lift"]:
            assert "aframe1" in case["specs"] and "aframe2" in case["specs"]
        if case["endZone"]:
            assert "zone1" in case["specs"]
    # at the result's desktop width everything fits
    wide = [c for c in found["out"] if c["W"] == 1100 and c["H"] >= 170]
    assert all(len(c["placed"]) == len(c["specs"]) for c in wide), wide
    assert [(q["id"], q["text"]) for q in found["crowd"]] == [("high", "bbbbbbbbbb"), ("short", "cc")]


def _access_bundle(tmp_path):
    """The store's bundle (_store_bundle) with the access mark's module (access.tsx), the favourites and the list's
    table of the result page."""
    entry = tmp_path / "access_entry.ts"
    src = os.path.join(VIEWER, "src").replace("\\", "/")
    entry.write_text(f'export * from "{src}/../test/model_rows";\n'
                     f'export {{ lineCoords }} from "{src}/keys";\n'
                     f'export {{ readStore }} from "{src}/result/load";\n'
                     f'export * from "{src}/access";\n'
                     f'export {{ favouriteData, favouriteLine }} from "{src}/favourites";\n'
                     f'export {{ ACCESS_SIGNS }} from "{src}/ui/icons";\n'
                     f'export {{ t }} from "{src}/i18n";\n', encoding="utf-8")
    bundle = tmp_path / "access.cjs"
    subprocess.run(["node", "-e", f"require('esbuild').buildSync({{entryPoints: [{json.dumps(str(entry))}], "
                                  "bundle: true, format: 'cjs', platform: 'node', loader: {'.svg': 'text'}, "
                                  f"outfile: {json.dumps(str(bundle))}}})"], cwd=VIEWER, check=True)
    return bundle


ACCESS_SCRIPT = r"""
const fs = require("fs");
const cases = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
const bytes = (p) => { const b = fs.readFileSync(p), ab = new ArrayBuffer(b.length); new Uint8Array(ab).set(b); return ab; };
const script = (p) => { const window = {}; new Function("window", fs.readFileSync(p, "utf-8"))(window); return window.FINDALINE_RUN; };
const api = {loadFavourites: async () => [], saveFavourite: async () => {}, profile: async () => { throw new Error("no"); }};
const out = {};
const loaded = {};
for (const [name, c] of Object.entries(cases)) {
  const store = m.readStore(bytes(c.folder + "/lines.arrow"), bytes(c.folder + "/profiles.arrow"));
  const data = script(c.folder + "/data.js"), rowCols = m.lineColumns(data.lines, data.terrain, data.ends);
  loaded[name] = {store, data};
  // each anchor's mark of every line: the store's, data.js's rows read into columns, toLine of the row, the cursor on
  // both: all the value the search saved (c.access: [access1, access2] as lists; null: a run without the mark)
  const bad = [], fromStore = new m.LineCursor(store.columns), fromRows = new m.LineCursor(rowCols);
  data.lines.forEach((row, i) => {
    const want = c.access ? [c.access[0][i], c.access[1][i]] : [null, null];
    fromStore.i = fromRows.i = i;
    const line = m.toLine(row, undefined, data.terrain, data.ends), a = m.lineAt(store.columns, i), b = m.lineAt(rowCols, i);
    const got = {toLine: [line.access1, line.access2], store: [a.access1, a.access2], rows: [b.access1, b.access2],
                 storeCursor: [fromStore.access1, fromStore.access2], rowsCursor: [fromRows.access1, fromRows.access2]};
    for (const [k, v] of Object.entries(got)) if (v[0] !== want[0] || v[1] !== want[1]) bad.push([i, k, want, v]);
    if (m.hasAccess(a) !== !!c.access) bad.push([i, "hasAccess"]);
  });
  const model = new m.ResultModel(store, {favourites: false, api}), plain = new m.ResultModel(data, {favourites: false, api});
  out[name] = {bad: bad.slice(0, 10), n: data.lines.length, ends: data.ends ?? null, has: [model.hasAccess, plain.hasAccess],
               types: [store.columns.access1.values.constructor.name, rowCols.access1.values.constructor.name]};
}
// Compare: a run without the mark with a marked one beside it, and the other way round: the list has the column
// (hasAccess), the unmarked run's lines read null (the row's "–"), the marked run's their states; ticked off again,
// the run alone
const info = {id: "other", name: "other", created: "", description: ""};
const states = (model, from, to) => { const seen = new Set(); for (let i = from; i < to; i++) { const l = model.lineAt(i); seen.add(String(l.access1)); seen.add(String(l.access2)); } return [...seen].sort(); };
const n = loaded.plain.data.lines.length;
const mixed = new m.ResultModel(loaded.plain.store, {favourites: false, api});
const before = mixed.hasAccess;
mixed.addRun(info, loaded.marked.store);
out.compare = {before, with: mixed.hasAccess, own: states(mixed, 0, n), other: states(mixed, n, n + 200), total: mixed.total};
mixed.removeRun("other");
out.compare.after = mixed.hasAccess;
const marked = new m.ResultModel(loaded.marked.data, {favourites: false, api});
// its lines.js (the rows without their profiles, the head's "ends"): the other run as a page from disk loads it
marked.addRun(info, {crs: loaded.plain.data.crs, area: loaded.plain.data.area, terrain: loaded.plain.data.terrain,
                     ends: loaded.plain.data.ends, lines: loaded.plain.data.lines.map((r) => r.slice(0, -1))});
out.compareMarked = {with: marked.hasAccess, own: states(marked, 0, 200), other: states(marked, n, n + 200)};
// The mark's pieces: the states, their words (the catalogue), the pair of a row, the map's mark, the signs
const line = (a1, a2) => ({access1: a1, access2: a2});
const pair = (l) => { const v = m.AccessPair({line: l}); const kids = [].concat(v.props.children);
  return {cls: v.props.class, text: typeof kids[0] === "string" ? kids[0] : null,
          dots: kids.filter((k) => k && typeof k === "object").map((k) => k.props.state === undefined ? [k.props.class, [].concat(k.props.children)[0]]
            : [k.props.state, k.props.label])}; };
const mark = m.AccessMark({state: 2}), svg = m.accessMarkSvg(0, 'Anchor 2: hard "access" <b>');
out.pieces = {
  states: [m.ACCESS_HARD, m.ACCESS_CANNOT_TELL, m.ACCESS_EASY, m.ACCESS, m.ACCESS_STATES],
  state: [0, 1, 2, 3, -1, null, undefined, NaN, 1.5].map((v) => m.accessState(v)),
  words: [0, 1, 2].map((s) => m.accessWord(s)),
  pairs: [pair(line(2, 0)), pair(line(null, null)), pair(line(undefined, undefined)), pair(line(1, null))],
  mark: [mark.type, mark.props.class, mark.props.role, mark.props["aria-label"], mark.props.viewBox,
         mark.props.dangerouslySetInnerHTML.__html.includes('class="ac-f"')],
  svg, signs: Object.keys(m.ACCESS_SIGNS).map(Number).sort(),
  // the "–" of a line without the mark, and of one anchor without it: a name a screen reader reads
  none: [m.AccessPair({line: line(null, null)}), [].concat(m.AccessPair({line: line(1, null)}).props.children)[1]]
    .map((v) => [v.props.role, v.props["aria-label"], [].concat(v.props.children)[0]]),
  noStyle: [svg, ...Object.values(m.ACCESS_SIGNS)].every((s) => !/style\s*=|<style|<script|\son\w+=/i.test(s)),
  mapMark: m.MAP_MARK,
};
// A favourite of a marked line carries its marks (web.FavouriteLine's optional values); one of a line without them
// sends none (the values of before)
const fav = (data) => m.favouriteLine({run_id: "r", run_name: "", run_created: "", created: "", folder_id: null, line: "50.1,19.7,50.2,19.8", data});
const first = m.lineAt(loaded.marked.store.columns, 0), bare = m.lineAt(loaded.plain.store.columns, 0);
const sent = m.favouriteData({...first, access1: 2, access2: 0}), sentBare = m.favouriteData(bare);
out.favourite = {sent: [sent.access1, sent.access2], back: [fav(sent).access1, fav(sent).access2],
                 bareKeys: Object.keys(sentBare).filter((k) => k.startsWith("access")),
                 bareBack: [fav(sentBare).access1, fav(sentBare).access2],
                 unknown: Object.keys(m.favouriteData({...bare, access1: 7, access2: NaN})).filter((k) => k.startsWith("access")),
                 data: sent};
out.texts = Object.fromEntries(["ui.access.legend", "ui.access.title", "ui.access.about", "ui.access.easy", "ui.access.cannot_tell",
  "ui.access.hard", "ui.access.easy_means", "ui.access.cannot_tell_means", "ui.access.hard_means", "ui.access.help",
  "ui.access.none", "ui.list.col.anchors", "basic.access.label", "basic.access.note", "basic.receipt.access",
  "basic.receipt.access_wide"].map((k) => [k, m.t(k)]).concat([["anchor", m.t("ui.access.anchor", {n: 2})],
  ["anchor_state", m.t("ui.access.anchor_state", {n: 1, state: m.accessWord(1)})]]));
console.log(JSON.stringify(out));
"""


def test_access_marks_from_rows_and_store(tmp_path):
    """The access mark on the page (access.tsx, types.ts): each anchor's mark of a run made with --access reads the
    same from data.js's rows (toLine, lineColumns) and from the store (readStore: its two uint8 columns as they are),
    for the mark alone and with the A-frame heights and the square rule's count around it in "ends", and is the
    value the search saved; a run without the columns reads null everywhere and its model has no column
    (hasAccess), as before. Compare mixing both: the list has the column, the unmarked run's lines read null (the
    row's "–"). The mark's pieces (the states, the row's pair, the map's mark without any style attribute), a
    favourite carrying the marks as web.FavouriteLine takes them, and the catalogue's texts."""
    import numpy as np
    from test_linestore import _hard_lines, _profiles
    rng = np.random.default_rng(11)
    n, cases = 600, {}
    for name, ends, square, access in (("marked", False, False, True), ("all", True, True, True),
                                       ("plain", False, False, False)):
        lines = _hard_lines(n, ends, square, rng, access=access)
        lines.profiles = _profiles(n, rng)
        head = _store_head(lines, ends, square)
        if access:  # the heads' "ends" as mapping._ends gives them for a run with the mark
            params = {**({"end_zone": 5, "anchor_lift": 2} if ends else {}), "access": True,
                      **({"same_line_side": 5} if square else {})}
            head = {**head, **mapping._ends({"params": params, "summary": {"found": head.get("found", 0)}})}
        _store_and_script(tmp_path / name, lines, head)
        cases[name] = {"folder": str(tmp_path / name).replace("\\", "/"),
                       "access": [lines.columns[k].tolist() for k in ("access1", "access2")] if access else None}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    out = _run_node(tmp_path, _access_bundle(tmp_path), ACCESS_SCRIPT, path)
    import runs
    for name, ends in (("marked", ["access1", "access2"]),
                       ("all", ["lift_needed", "lift_no_zone", "access1", "access2", "stands_for"]), ("plain", None)):
        case = out[name]
        assert case["bad"] == [] and case["n"] == n, (name, case["bad"])
        assert case["ends"] == ends, name
        assert case["has"] == [name != "plain"] * 2, name
    assert out["marked"]["types"] == ["Uint8Array", "Int8Array"]  # the store's own array; the rows' narrowest
    assert set(sum(cases["marked"]["access"], [])) == {0, 1, 2}  # the three states are in the made-up run
    # Compare
    assert out["compare"] == {"before": False, "with": True, "own": ["null"], "other": ["0", "1", "2"],
                              "total": 2 * n, "after": False}
    assert out["compareMarked"] == {"with": True, "own": ["0", "1", "2"], "other": ["null"]}
    # the pieces
    pieces = out["pieces"]
    assert pieces["states"] == [0, 1, 2, list(runs.ACCESS), [2, 1, 0]]
    assert pieces["state"] == [0, 1, 2, None, None, None, None, None, None]
    assert pieces["words"] == ["hard access", "cannot tell", "easy access"]
    assert pieces["pairs"][0] == {"cls": "ac-pair", "text": None,
                                  "dots": [[2, "Anchor 1: easy access"], [0, "Anchor 2: hard access"]]}
    assert pieces["pairs"][1] == pieces["pairs"][2] == {"cls": "ac-none", "text": "–", "dots": []}
    assert pieces["pairs"][3]["dots"] == [[1, "Anchor 1: cannot tell"], ["ac-none", "–"]]
    assert pieces["mark"] == ["svg", "ac ac-2", "img", "easy access", "0 0 16 16", True]
    assert 'class="ac-map ac-0"' in pieces["svg"] and 'width="24"' in pieces["svg"] and pieces["mapMark"] == 24
    assert 'aria-label="Anchor 2: hard &quot;access&quot; &lt;b&gt;"' in pieces["svg"]
    assert pieces["noStyle"] and pieces["signs"] == [0, 1, 2]  # a sign for every state, no style attribute
    assert pieces["none"] == [["img", "No mark: this line's run was made without it", "–"],
                              ["img", "Anchor 2: no mark", "–"]]
    # a favourite
    favourite = out["favourite"]
    assert favourite["sent"] == favourite["back"] == [2, 0]
    assert favourite["bareKeys"] == [] and favourite["bareBack"] == [None, None] and favourite["unknown"] == []
    kept = web.FavouriteLine.model_validate(favourite["data"])
    assert (kept.access1, kept.access2) == (2, 0)
    # the texts: the three states' names, the mock-up's sentences (accepted 2026-11-15), "athlete" never "walker"
    texts = out["texts"]
    assert [texts[k] for k in ("ui.access.easy", "ui.access.cannot_tell", "ui.access.hard")] == [
        "easy access", "cannot tell", "hard access"]
    assert texts["ui.access.legend"] == texts["ui.list.col.anchors"] == "Anchors"
    assert texts["ui.access.title"] == texts["basic.access.label"] == "Reaching the anchors"
    assert texts["basic.access.note"] == "The result marks anchors you can walk to. No line is filtered out."
    assert texts["basic.receipt.access"] + texts["basic.receipt.access_wide"] == "access marked, no line filtered out"
    assert texts["ui.access.hard_means"].startswith("no walk reaches the anchor, even over steep ground.")
    # the help within R10 (the user's answer of 2026-11-21, step 3d G5): its amber sentence went into the amber row
    assert "paths, fences, private land or trees" in texts["ui.access.help"]
    assert texts["ui.access.cannot_tell_means"].endswith("the data end nearby: often on alpine walls.")
    assert texts["anchor"] == "Anchor 2" and texts["anchor_state"] == "Anchor 1: cannot tell"
    assert not any(word in text.lower() for text in texts.values() for word in ("walker", "slackliner"))
    assert all(text and not text.startswith(("ui.", "basic.")) for text in texts.values())  # every key is in the catalogue


# ---- Contrast of the interface's colours (WCAG 2's formula, AA: 4.5:1 for text) -------------------------------------

def _css_blocks(path: str) -> dict:
    """The custom properties of each block of a CSS file that sets some ({selector: {name: value}}), comments out."""
    text = re.sub(r"/\*.*?\*/", "", open(path, encoding="utf-8").read(), flags=re.S)
    blocks = {}
    for selector, body in re.findall(r"([^{};]+)\{([^{}]*--[^{}]*)\}", text):
        found = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+?)\s*(?:;|$)", body))
        if found:
            blocks.setdefault(" ".join(selector.split()), {}).update(found)
    return blocks


def _luminance(colour: str) -> float:
    """The relative luminance of a #rrggbb colour."""
    channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    """WCAG 2's contrast ratio of two #rrggbb colours (1 to 21)."""
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


TOKENS_CSS = os.path.join(VIEWER, "src", "ui", "tokens.css")


def _dark_blocks(blocks: dict, under: str = "") -> list:
    """The dark theme's blocks of _css_blocks: the one that follows the system and the one set by data-theme (of the
    root .ui, or with `under` those of that descendant)."""
    return [v for k, v in blocks.items() if ('data-theme="dark"' in k or 'not([data-theme="light"])' in k)
            and (k.endswith(under) if under else k.endswith(")") or k.endswith("]"))]


def _themes() -> dict:
    """The tokens of the light theme and of the dark one (ui/tokens.css: .ui, then the dark block that follows the
    system and the one set by data-theme, which must agree)."""
    blocks = _css_blocks(TOKENS_CSS)
    dark = _dark_blocks(blocks)
    assert len(dark) == 2 and dark[0] == dark[1], "the two dark blocks of tokens.css differ"
    return {"light": blocks[".ui"], "dark": {**blocks[".ui"], **dark[0]}}


# The app's surfaces (the pilot's of 2026-11-18, app-wide since step 3c): the ground (the page, side panels), raised
# (cards, over the map, the sheet), inset (tiles, the segmented track), a row under the mouse, the selected row
SURFACES = ("--bg", "--surface", "--surface-2", "--hover", "--accent-soft")


def test_contrast_of_contrast_helper():
    """The helper gives WCAG's numbers: black on white 21, a colour on itself 1, #767676 on white about 4.54."""
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert contrast("#6c7a73", "#6c7a73") == pytest.approx(1)
    assert contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)


def test_secondary_text_contrast():
    """The secondary text (--muted) reads at 4.5:1 or more on the page (--bg), the cards (--surface), the second
    surface (--surface-2), a row under the mouse (--hover) and the selected row (--accent-soft; a spot's label "1.1"
    there is --muted) in both themes (axe's color-contrast, report defect 1: 3.83:1 on --surface-2 before); so do the
    state colours on the fills their texts stand on."""
    for theme, tokens in _themes().items():
        for ground in SURFACES:
            assert contrast(tokens["--muted"], tokens[ground]) >= 4.5, (theme, ground, tokens["--muted"], tokens[ground])
        # the states' texts (step 3c, group A): a status chip and a size word on its soft fill, an error or a warning
        # line on the ground, a card or a hovered row. Not on --surface-2: --ok is 4.43 there in the light theme, and
        # no text in --ok stands on it (ui.css .u-st.u-done and search.css .sz-0 on --ok-soft, profile.css on --surface)
        for state in ("ok", "warn", "bad"):
            for ground in ("--bg", "--surface", "--hover", f"--{state}-soft"):
                assert contrast(tokens[f"--{state}"], tokens[ground]) >= 4.5, (theme, state, ground)
        for state in ("warn", "bad"):
            assert contrast(tokens[f"--{state}"], tokens["--surface-2"]) >= 4.5, (theme, state)
    # the selected fill (--accent-soft) takes --ink-2 for its secondary text where the app drew grey on it before the
    # neutrals moved (--muted was 4.46 light and 3.79 dark there: the accent-soft check of the pilot, 2026-11-18)
    for theme, tokens in _themes().items():
        assert contrast(tokens["--ink-2"], tokens["--accent-soft"]) >= 4.5, theme
    for path, rule in ((("app", "c", "c.css"), ".ui .c-tree-row.u-on .u-small, .ui .c-drop-over .u-small { color: var(--ink-2); }"),
                       (("result", "view", "result.css"), ".ui .r-row.r-sel .r-muted { color: var(--ink-2); }"),
                       # the table's selected row; no `td::before` since step 3c, group C (a phone's list is rows of
                       # buttons, AreaList.tsx, whose grey words are --ink-2 always: .cov-rdet, .cov-rparent)
                       (("coverage", "page", "page.css"), ".cov .cov-row-on .cov-muted { color: var(--ink-2); }"),
                       (("search", "search.css"), ".ui .s-placebox-list li.u-on .u-small, .ui .s-placebox-list li:hover .u-small { color: var(--ink-2); }")):
        with open(os.path.join(VIEWER, "src", *path), encoding="utf-8") as f:
            assert rule in f.read(), (path, rule)


def test_view_tokens():
    """The pilot's tokens (2026-11-18, docs/DESIGN.md "The pilot's look"): the accent family in each of the three theme
    blocks of ui/tokens.css (the whole app's), the tight tile's three colours there too, the neutrals in the same
    three blocks (the app's since step 3c: no block of the view's own), and the scales of R5 and R6 as tokens of their steps. Every
    text the view draws reads at 4.5:1 or more on the surfaces it stands on, in both themes (R3), and the graphics a
    person must see at 3:1 (WCAG 1.4.11): the selected row's edge, the tight tile's edge against a tile."""
    blocks = _css_blocks(TOKENS_CSS)
    family = ("--accent", "--accent-ink", "--accent-soft", "--on-accent", "--tight-bg", "--tight-edge", "--tight-ink",
              "--accent-map", "--status-run")
    for name, block in [(".ui", blocks[".ui"])] + [("dark", d) for d in _dark_blocks(blocks)]:
        assert all(n in block for n in family), (name, [n for n in family if n not in block])
        # what is drawn on the map's tiles in the accent takes the light theme's in every theme: the tiles stay light
        assert block["--accent-map"] == blocks[".ui"]["--accent"], name
    # the running status: its own fill (the user's c of 2026-11-18), its ink the accent's
    for theme, tokens in _themes().items():
        assert contrast(tokens["--accent-ink"], tokens["--status-run"]) >= 4.5, theme
    light = blocks[".ui"]
    # the view has no neutrals of its own since step 3c (2026-11-19: the pilot's became the app's), so the ring's 2 px
    # gap (--surface, resolved where --focus is declared) is the same everywhere and is no longer declared again there
    assert not [k for k in blocks if "v-result" in k], [k for k in blocks if "v-result" in k]
    neutrals = ("--bg", "--surface", "--surface-2", "--hover", "--ink", "--ink-2", "--muted", "--rule", "--line", "--shadow")
    for name, block in [(".ui", light)] + [("dark", d) for d in _dark_blocks(blocks)]:
        assert all(n in block for n in neutrals), (name, [n for n in neutrals if n not in block])
    assert light["--value"] == "var(--ink)"
    assert [light[f"--fs-{k}"] for k in range(1, 8)] == ["12px", "13px", "14px", "16px", "20px", "24px", "30px"]
    assert [light[f"--r-{k}"] for k in range(1, 5)] == ["3px", "8px", "14px", "20px"]
    view = _themes()
    texts = {"--ink": SURFACES + ("--tight-bg",), "--ink-2": SURFACES + ("--tight-bg",), "--muted": SURFACES,
             "--accent": ("--bg", "--surface", "--surface-2", "--hover", "--accent-soft"), "--accent-ink": ("--accent-soft",),
             "--on-accent": ("--accent",), "--tight-ink": SURFACES + ("--tight-bg",)}
    for theme, tokens in view.items():
        for text, grounds in texts.items():
            for ground in grounds:
                assert contrast(tokens[text], tokens[ground]) >= 4.5, (theme, text, ground, tokens[text], tokens[ground])
        assert contrast(tokens["--accent"], tokens["--accent-soft"]) >= 3, theme
        assert contrast(tokens["--tight-edge"], tokens["--surface-2"]) >= 3, theme
    # the app's own surfaces with the new accent: links, buttons, chips and segments that are on
    for theme, tokens in _themes().items():
        for ground in SURFACES:
            assert contrast(tokens["--accent"], tokens[ground]) >= 4.5, (theme, ground)
        assert contrast(tokens["--accent-ink"], tokens["--accent-soft"]) >= 4.5 and contrast(tokens["--on-accent"], tokens["--accent"]) >= 4.5, theme


def test_view3d_icons_are_the_kits():
    """view3d/icon.ts keeps copies of the kit's icons it draws (ui/icons.tsx imports the logo's SVG files, which the
    Node tests' bundles of the 3D view's modules cannot load): each copy is the kit's path, character for character."""
    import re
    kit = open(os.path.join(VIEWER, "src", "ui", "icons.tsx"), encoding="utf-8").read()
    copy = open(os.path.join(VIEWER, "src", "view3d", "icon.ts"), encoding="utf-8").read()
    copies = dict(re.findall(r"^  (\w+): '([^']*)',$", copy.split("KIT_ICONS = {")[1].split("}")[0], re.M))
    assert set(copies) == {"close", "info", "sort", "star"}, copies
    for name, path in copies.items():
        assert f"  {name}: '{path}'," in kit, name


def test_3d_view_doc_accent_in_step():
    """docs/3d-view.html (a page of its own, no bundle) copies the accent: its three theme blocks (light, dark by the
    system, dark chosen) hold `ui/tokens.css`'s --accent and --accent-soft (docs/DESIGN.md "The pilot's look", choice 1:
    a switch of the accent edits both), and its keyboard ring is the app's shape, 2 px of the accent 2 px off."""
    with open(os.path.join(REPO, "docs", "3d-view.html"), encoding="utf-8") as f:
        page = f.read()
    blocks = _css_blocks(TOKENS_CSS)
    want = [blocks[".ui"]] + _dark_blocks(blocks)
    for name in ("--accent", "--accent-soft"):
        assert re.findall(rf"{name}:\s*(#[0-9a-fA-F]{{6}})", page) == [b[name] for b in want], name
    assert "outline: 2px solid var(--accent); outline-offset: 2px;" in page


def test_neutrals_copies_in_step():
    """The copies of the app's neutrals outside ui/tokens.css hold its values (step 3c, 2026-11-19: the pilot's neutrals
    app-wide; docs/DESIGN.md "The pilot's look", choice 11: a switch of a neutral edits these too): docs/3d-view.html's
    three theme blocks (its --line is the app's --rule: the page draws only rules and boxes' edges with it), the
    coverage map's palette (the canvas reads no token), the coverage page's body (outside .ui), and the fallbacks of
    `var(--name, #…)` in the CSS and of `cellsLayer.ts`'s ink (the light theme's)."""
    blocks = _css_blocks(TOKENS_CSS)
    light, darks = blocks[".ui"], _dark_blocks(blocks)
    want = [light] + darks
    with open(os.path.join(REPO, "docs", "3d-view.html"), encoding="utf-8") as f:
        page = f.read()
    for name, token in (("--bg", "--bg"), ("--surface", "--surface"), ("--surface-2", "--surface-2"), ("--ink", "--ink"),
                        ("--ink-2", "--ink-2"), ("--muted", "--muted"), ("--line", "--rule")):
        assert re.findall(rf"{name}:\s*(#[0-9a-fA-F]{{6}})", page) == [b[token] for b in want], name
    with open(os.path.join(VIEWER, "src", "coverage", "palette.ts"), encoding="utf-8") as f:
        palette = f.read()
    for theme, tokens, extra in (("light", light, {"tint": "--surface-2"}), ("dark", darks[0], {"edge": "--bg"})):
        row = re.search(rf"\b{theme}: \{{(.*?)\}},", palette, flags=re.S).group(1)
        held = dict(re.findall(r"(\w+): \"(#[0-9a-f]{6})\"", row))
        for key, token in {"bg": "--bg", "surface": "--surface", "surface2": "--surface-2", "ink": "--ink", "ink2": "--ink-2",
                           "muted": "--muted", "line": "--rule", **extra}.items():
            assert held[key] == tokens[token], (theme, key)
    with open(os.path.join(VIEWER, "src", "coverage", "page", "page.css"), encoding="utf-8") as f:
        assert re.findall(r"body\.cov-body \{ background: (#[0-9a-f]{6}); \}", f.read()) == [light["--bg"], darks[0]["--bg"]]
    fallbacks = 0
    for folder, _, names in os.walk(os.path.join(VIEWER, "src")):
        for name in names:
            if name.endswith(".css"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    for token, colour in re.findall(r"var\((--[\w-]+), (#[0-9a-fA-F]{3,6})\)", f.read()):
                        if token in light and light[token].startswith("#") and len(colour) == 7:
                            assert colour == light[token], (name, token, colour)
                            fallbacks += 1
    assert fallbacks >= 5, fallbacks  # app/coverageLayer.css (6 before step 3d G2: its swatch's --line edge went)
    # the dark halo is the dark ground; the profile chart draws no colour of its own (its curves by classes, profile.css
    # colours them from tokens: step 3d G6), its A-frames in the second ink
    assert all(d["--halo"] == d["--bg"] for d in darks)
    with open(os.path.join(VIEWER, "src", "Profile.tsx"), encoding="utf-8") as f:
        assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", f.read())
    assert light["--r-frame"] == "var(--ink-2)"
    with open(os.path.join(VIEWER, "src", "app", "c", "cellsLayer.ts"), encoding="utf-8") as f:
        assert re.findall(r'getPropertyValue\("--ink"\)\.trim\(\) \|\| "(#[0-9a-f]{6})"', f.read()) == [light["--ink"]] * 2


def test_search_form_css_on_the_scales():
    """The search page's forms and the dialogs (search/search.css, app/notices.css) in the pilot's look (step 3c,
    2026-11-19): every font size is a step of R5's scale (a token --fs-*), no label in the monospace or in capitals, no
    character drawn by the CSS as an icon (R9: `content` is empty), every corner a step of R6 (--r-*). And the kit's
    choices that the first-timer's screens rest on (ui/ui.css): a page's section lies on the ground with no box (R8),
    a status chip is not in capitals, a segment and a chip are 44 px on a touch screen (R2)."""
    src = os.path.join(VIEWER, "src")
    for path in (("search", "search.css"), ("app", "notices.css")):
        with open(os.path.join(src, *path), encoding="utf-8") as f:
            text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        for size in re.findall(r"font-size:\s*([^;}]+)", text):
            assert size.strip().startswith("var(--fs-"), (path, size)
        for font in re.findall(r"[{;\s]font:\s*([^;}]+)", text):
            assert "var(--fs-" in font or font.strip() == "inherit", (path, font)
        assert "var(--mono)" not in text and "uppercase" not in text, path
        assert [c for c in re.findall(r"content:\s*\"([^\"]*)\"", text) if c] == [], path
        for radius in re.findall(r"border-radius:\s*([^;}]+)", text):
            assert all(part.startswith("var(--r-") or part == "0" for part in radius.split()), (path, radius)
    with open(os.path.join(src, "ui", "ui.css"), encoding="utf-8") as f:
        kit = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)

    def rule(selector):
        found = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", kit)
        assert found, selector
        return found.group(1)

    ground = rule(".ui .u-panel.u-ground")
    assert "background: none" in ground and "box-shadow: none" in ground and "border-top: 1px solid var(--rule)" in ground
    assert "border:" not in rule(".ui .u-panel ") and "var(--shadow)" in rule(".ui .u-panel ")  # raised: no edge
    assert "uppercase" not in rule(".ui .u-st ") and "var(--mono)" not in rule(".ui .u-st ")
    # the keyboard's ring beside a selected control's own shadow (the design review's F2: one replaced the other)
    assert "var(--focus)" in rule(".ui .u-seg button.u-on:focus-visible")
    with open(os.path.join(src, "search", "search.css"), encoding="utf-8") as f:
        assert ".ui .s-card.u-on:focus-visible { box-shadow: inset 0 0 0 1px var(--accent), var(--focus); }" in f.read()
    assert "@media (pointer: coarse) { .ui .u-seg button { min-height: 44px; } }" in kit
    assert "@media (pointer: coarse) { .ui .u-chip { min-height: 44px;" in kit
    with open(os.path.join(src, "ui", "components.tsx"), encoding="utf-8") as f:
        assert 'cx("u-panel", !raised && "u-ground"' in f.read()  # `raised`: the one over the kit demo's map


def test_admin_and_doc_pages_css():
    """Group D of step 3c (2026-11-19): the admin page's checkbox and its words are one target, 24 px and 44 px on a
    touch screen (R2), its badges start with a capital (as the status chips); the privacy and about pages' text rules
    are scoped to .p-doc (the accepted sign-in page shares pages.css and none of them), their sizes from R5's tokens,
    also inside an @media block. The row is the checkbox's target only while the input sits inside its label
    (AdminC.tsx): every .c-check label holds its checkbox. On a touch screen the checkbox takes a line of its own
    (the user's "Both", 2026-11-19; tests/test_shell_c.py::test_admin_block_asks_and_checkbox_apart taps it)."""
    src = os.path.join(VIEWER, "src")
    with open(os.path.join(src, "app", "c", "c.css"), encoding="utf-8") as f:
        c = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    check = re.search(r"\.ui \.c-check \{([^}]*)\}", c)
    assert check and "min-height: 24px" in check.group(1) and "var(--fs-2)" in check.group(1)
    coarse = {s: b for s, b, m in _css_rules(c) if "pointer: coarse" in m}
    assert "min-height: 44px" in coarse.get(".ui .c-check", ""), coarse
    assert "flex-basis: 100%" in coarse.get(".ui .c-admin-tools > .c-check", ""), coarse
    assert ".ui .c-admin .u-badge::first-letter { text-transform: uppercase; }" in c
    with open(os.path.join(src, "app", "c", "AdminC.tsx"), encoding="utf-8") as f:
        labels = re.findall(r'<label class="c-check">(.*?)</label>', f.read(), flags=re.S)
    assert len(labels) == 2 and all('<input type="checkbox"' in label for label in labels), labels
    with open(os.path.join(src, "ui", "pages.css"), encoding="utf-8") as f:
        pages = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    prose = [(s, b) for s, b, _ in _css_rules(pages) if re.search(r"p-prose|p-facts", s)]
    assert len(prose) >= 5
    for selector, body in prose:
        assert all(part.strip().startswith(".ui .p-doc ") for part in selector.split(",")), selector
        for font in re.findall(r"font(?:-size)?:\s*([^;}]+)", body):
            assert "var(--fs-" in font, (selector, font)
    prose_rule = next(b for s, b, _ in _css_rules(pages) if s == ".ui .p-doc .p-prose")
    assert "overflow-wrap: anywhere" in prose_rule
    # about 75 characters a line (the user, 2026-11-20; DESIGN.md row 57): the whole doc column, centred
    assert "max-width: calc(63ch + 32px)" in next(b for s, b, _ in _css_rules(pages) if s == ".ui .p-page.p-doc")
    assert "justify-content: flex-start" in next(b for s, b, _ in _css_rules(pages) if s == ".ui .p-doc .p-footer")


# ---- The free CSS on the scales and the tokens (step 3d, group G2; docs/DESIGN.md rows 87 to 91) -------------------

# Not free: today's result page's own files (its page goes: result.css, columns.css, ui/sidepanel.css; the result view
# borrows parts of them, put on the kit in their components: step 3d G6). Line volume's round 6's files (result/view's
# own, profile.css) and ui.css's shore and coarser block are checked since G6. The kit's demo pages (?ui=kit,
# ?ui=kit-search: developers' pages) keep their own sizes and spacing; their layers and colours are checked.
NOT_FREE_CSS = ("result/view/result.css", "result/view/columns.css", "ui/sidepanel.css")
NOT_FREE_RULES: tuple = ()  # a rule left out only when each of its selectors names one of these
# The rules of a NOT_FREE_CSS file that are checked all the same: those step 3d G6 wrote (each of their selectors names
# one of these; the scope and code reviews' finding 8: G6's new rules in result.css were outside the test)
FREE_IN_NOT_FREE = {"result/view/result.css": (".r-far", ".r-more-sec > h3", ".r-field-lab", ".r-dock-bar .u-ib.r-fold",
                                                  ".r-folder", ".r-check input", ".r-why-show input", ".r-note-x")}
DEMO_RULES = (".u-gal-", ".u-stub", ".ui.s-kit")
RADIUS_KEPT = {"0", "0px", "50%", "999px", "inherit"}  # none, round and full, written out (R6)
# What is off a scale or the tokens on purpose: (file under viewer/src, the rule's selector, kind, the value; the
# shadows' and colours' without one) -> why. A row no longer needed fails the test as a value put back does.
OFF_THE_SCALES = {
    # font sizes (R5: the --fs-* tokens)
    ("app/base.css", "html, body", "font", "13px"): "outside .ui: no token reaches html and body (Leaflet's rem sizes)",
    ("app/c/c.css", ".ui .c-thumb-credit", "font", "11px"): "a map's credits: R1's named exception (10 px or more)",
    ("coverage/page/page.css", ".cov .leaflet-control-attribution", "font", "11px"): "a map's credits (R1's exception)",
    ("ui/ui.css", ".ui .leaflet-control-attribution", "font", "10px"): "a map's credits on a phone: R1's floor for them",
    ("ui/ui.css", ".ui .u-logo", "font", "22px"): "the logo: a drawing sized by its font size, not text",
    ("ui/pages.css", ".ui .p-doc .p-brand .u-logo", "font", "22px"): "the logo: a drawing",
    ("ui/pages.css", ".ui .p-provider", "font", "14px"): "the sign-in providers' own button guidelines",
    # radii (R6: the --r-* tokens, none, round, full)
    ("ui/pages.css", ".ui .p-provider", "radius", "4px"): "the sign-in providers' own button guidelines",
    # spacing (R7: 0, 4, 8, 12, 16, 24, 32 px)
    ("access.css", ".ui .ac-pair", "space", "3px"): "one mark of two dots, a drawing (as the coverage stars' 2 px)",
    ("app/c/c.css", ".ui .c-layer-hist-bars", "space", "2px"): "between a chart's bars: a drawing's marks",
    ("app/c/c.css", ".ui .c-layer-bar", "space", "1px"): "a bar's fill 1 px in from its button: a drawing's marks",
    ("app/c/c.css", ".ui .c-searched-bars", "space", "2px"): "between a chart's bars: a drawing's marks",
    ("app/notices.css", ".ui .n-warn > .u-ic", "space", "2px"): "the icon centred on the first line: a place, not a gap",
    ("coverage/page/page.css", ".cov .cov-stars", "space", "2px"): "one mark of three stars (DESIGN.md row 63)",
    ("search/search.css", ".ui .s-reset", "space", "14px"): "a 44 px target that keeps the row's height (row 25)",
    ("search/search.css", ".ui .s-reset", "space", "6px"): "the same target, under the word",
    ("search/search.css", ".ui .s-topic-body", "space", "7px"): "7 px and the rule: the middle of the 16 px arrow",
    ("search/search.css", ".ui .s-heavy", "space", "2px"): "a pill 20 px high, as the status chips",
    ("search/search.css", ".ui .s-panel .u-field-name", "space", "20px"): "the room of the \"?\"'s target after it",
    ("ui/pages.css", ".ui .p-provider", "space", "10px"): "the sign-in providers' own button guidelines",
    ("ui/ui.css", ".ui .u-range::-webkit-slider-thumb", "space", "7px"): "the thumb centred on the 4 px track",
    ("ui/ui.css", ".ui .u-range::-webkit-slider-thumb", "space", "11px"): "the touch screen's thumb centred on it",
    ("ui/ui.css", ".ui .u-st", "space", "2px"): "a pill 20 px high: its 16 px line and 2 px",
    ("ui/ui.css", ".ui .leaflet-control-attribution a:focus-visible", "space", "1px"): "the ring clear of the letters "
                                                                                      "inside the credits (row 81)",
    ("ui/ui.css", ".ui .leaflet-control-attribution a:focus-visible", "space", "1.5px"): "the same ring",
    ("ui/ui.css", ".ui .leaflet-control-attribution a:focus-visible", "space", "3px"): "the same ring, given back",
    ("view3d/point.css", ".v3-opt-dot", "space", "9px"): "a dot centred on its point (a mark over the picture)",
    ("view3d/view3d.css", ".v3-handle", "space", "11px"): "a handle centred on its point",
    # shadows that are drawings, not a level (R8; the three elevation tokens are --shadow, --shadow-track, --shadow-up)
    ("app/c/c.css", ".ui .c-card-new", "shadow", ""): "a ring of the accent around a new run's card",
    ("app/c/c.css", ".ui .c-layer-hist-open", "shadow", ""): "a ring of the accent around the open chart",
    ("ui/ui.css", ".ui .u-legend-sw", "shadow", ""): "a legend's swatch: its inset edge of the ink (rows 68, 90)",
    ("app/c/c.css", ".ui .c-layer-bar-fill", "shadow", ""): "a bar's inset edge of the ink (row 68)",
    ("search/search.css", ".ui .s-card.u-on", "shadow", ""): "the selected card's second px of edge",
    ("search/search.css", ".ui .s-card.u-on:focus-visible", "shadow", ""): "that edge beside the keyboard's ring",
    ("ui/ui.css", ".ui .u-sheet.u-scrolled .u-sheet-head", "shadow", ""): "a drawing: a cue that the sheet's body "
                                                                           "scrolls under its head, not a raised surface",
    ("app/coverageLayer.css", ".ui .n-coverage-legend .n-coverage-sw3", "shadow", ""): "the place box's transparent "
        "\"Everywhere else\" drawn by the controls' --line edge, 1.85:1 on the box (the user, 2026-11-22)",
    ("view3d/others.css", ".v3-other", "shadow", ""): "a label over the picture: a lighter drop shadow (35 %, not "
                                                      "--shadow-mark's 45 %: the same pixels kept)",
    ("view3d/others.css", ".v3-other:focus-visible", "shadow", ""): "that label's shadow beside the keyboard's ring",
    ("view3d/point.css", ".v3-point-marker::before", "shadow", ""): "a mark's dark rim (its drop shadow --shadow-mark)",
    ("view3d/point.css", ".v3-opt-dot::before", "shadow", ""): "a dot's dark edge over the picture",
    ("view3d/point.css", ".v3-opt-row.v3-on td:first-child", "shadow", ""): "the selected row's 3 px edge",
    ("view3d/view3d.css", ".v3-handle", "shadow", ""): "a handle's dark rim (its drop shadow --shadow-mark)",
    ("view3d/view3d.css", ".v3-pin", "shadow", ""): "the pin's rim and shadow (turned: the offset points down on "
                                                    "screen, which --shadow-mark cannot)",
    ("view3d/view3d.css", ".v3-leader", "shadow", ""): "the pin's leader: a half-pixel edge",
    # colours outside the tokens: the providers' marks (their guidelines) and the copies a test binds
    ("ui/pages.css", ".ui .p-google", "colour", ""): "Google's button guidelines",
    ("ui/pages.css", ".ui .p-google:hover", "colour", ""): "Google's button guidelines",
    ("ui/pages.css", ".ui .p-github", "colour", ""): "GitHub's mark",
    ("ui/pages.css", ".ui .p-github:hover", "colour", ""): "GitHub's mark",
    ("ui/pages.css", ".ui .p-microsoft", "colour", ""): "Microsoft's button guidelines",
    ("ui/pages.css", ".ui .p-microsoft:hover", "colour", ""): "Microsoft's button guidelines",
    ("coverage/page/page.css", "body.cov-body", "colour", ""): "the page's --bg outside .ui (test_neutrals_copies_in_step)",
    # the result view and the profile (line volume's round 6; checked since step 3d G6)
    ("result/view/mapbar.css", ".ui .v-result .v-map .leaflet-control-attribution, .ui .v-result .v-map .leaflet-control-scale",
     "font", "10px"): "a map's credits and scale: R1's floor for them",
    ("result/view/mapbar.css", ".ui .v-result .v-map.v-compact .u-credits-toggle, .ui .v-result .v-map.c-card-on .u-credits-toggle",
     "space", "3px"): "the credits' pill inside their 14 px line (row 130)",
    ("result/view/mapbar.css", ".ui .v-result .v-map.v-compact .u-credits-toggle, .ui .v-result .v-map.c-card-on .u-credits-toggle",
     "space", "6px"): "the same pill",
    ("result/view/view.css", ".ui .c-col-list .vl-body .vl-main, .ui .c-col-list .vl-body .vl-cols", "space", "1px"):
        "a list under 300 px: its columns' gaps as measured (row 109)",
    ("result/view/view.css", ".ui .vl-starred .vl-main, .ui .vl-cols.vl-starred", "space", "1px"): "the same on touch (row 109)",
    ("result/view/view.css", ".ui .vl-main, .ui .vl-cols", "space", "2px"): "a list under 360 px (row 109)",
    ("result/view/view.css", ".ui .vl-caret", "space", "2px"): "the 16 px icon on the middle of a 20 px line",
    ("result/view/view.css", ".ui .vl-cols > span > .vl-head", "space", "2px"): "a head's words 2 px above its foot (row 126)",
    ("result/view/view.css", ".ui .vl-head-1 .u-ic", "space", "2px"): "the sort mark against its word (row 126)",
    ("result/view/view.css", ".ui .vl-sec > .vl-cols > .vl-cell-acc", "space", "2px"): "on the line of the heads' words",
    ("result/view/view.css", ".ui .vl-sw.vl-sw-fav", "shadow", ""): "a favourite's dash in the map's gold halo, a drawing",
    ("result/view/view.css", ".ui .vl-tile.vl-is-tight", "shadow", ""): "the tight tile's 1 px edge (the pilot's look)",
    ("profile.css", ".ui .r-profile .fal-pill", "space", "1px"): "a pill 20 px high, as the status chips",
    ("profile.css", ".ui .r-profile .fal-need", "space", "2px"): "the need row in the card's least height (4 px moved a card at each line)",
    ("profile.css", ".ui .r-profile .fal-sw-terrain", "shadow", ""): "the terrain swatch's edge in the chart's terrain line",
}


def _free_css() -> list:
    """(the path under viewer/src, a rule of ui_metrics.css_rules) of every free CSS rule (NOT_FREE_* left out)."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import ui_metrics
    out = []
    for folder, _, names in os.walk(os.path.join(VIEWER, "src")):
        for name in sorted(names):
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, os.path.join(VIEWER, "src")).replace(os.sep, "/")
            if not name.endswith(".css") or rel == "ui/tokens.css":
                continue
            checked = FREE_IN_NOT_FREE.get(rel) if rel.startswith(NOT_FREE_CSS) else None
            if rel.startswith(NOT_FREE_CSS) and not checked:
                continue
            with open(path, encoding="utf-8") as f:
                for rule in ui_metrics.css_rules(f.read()):
                    if checked and not all(any(part in sel for part in checked) for sel in rule["selectors"]):
                        continue
                    if not all(any(part in sel for part in NOT_FREE_RULES) for sel in rule["selectors"]):
                        out.append((rel, rule))
    return out


def _off_the_scales() -> dict:
    """{(file, selector, kind, value): [lines]} of every value of the free CSS off R5, R6, R7, the layers' and the
    elevation's tokens or the colour tokens; a colour in a var()'s fallback is the token's copy, checked apart."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import ui_metrics
    found = {}

    def off(rel, rule, kind, value=""):
        found.setdefault((rel, rule["prelude"], kind, value), []).append(rule["line"])
    for rel, rule in _free_css():
        demo = any(part in rule["prelude"] for part in DEMO_RULES)
        for prop, value in rule["decls"]:
            if prop.startswith("--"):
                if ui_metrics.CSS_COLOUR.search(value):
                    off(rel, rule, "colour")
                continue
            if prop == "z-index" and value != "auto" and not re.fullmatch(r"var\(--z-[\w-]+\)", value):
                off(rel, rule, "z", value)
            if prop == "box-shadow" and value != "none" and not all(
                    re.fullmatch(r"var\(--[\w-]+\)", layer) for layer in ui_metrics._split_top(value, ",")):
                off(rel, rule, "shadow")
            # a colour of a shadow belongs to the shadow (checked above); one in a var()'s fallback is a bound copy
            if prop not in ("box-shadow", "text-shadow") and ui_metrics.CSS_COLOUR.search(
                    re.sub(r"var\(--[\w-]+,[^()]*(\([^()]*\))?[^()]*\)", "", value)):
                off(rel, rule, "colour")
            if demo:
                continue
            size = ui_metrics.font_size_of(prop, value)
            if size and re.fullmatch(r"\d*\.?\d+px", size):
                off(rel, rule, "font", size)
            if prop == "border-radius" or re.fullmatch(r"border-(top|bottom)-(left|right)-radius", prop):
                for part in value.replace("/", " ").split():
                    if not part.startswith("var(--r-") and part not in RADIUS_KEPT:
                        off(rel, rule, "radius", part)
            if ui_metrics.SPACING_PROPS.fullmatch(prop):
                for part in value.split():
                    m = re.fullmatch(r"-?(\d*\.?\d+)px", part)
                    if m and float(m.group(1)) <= 32 and float(m.group(1)) not in ui_metrics.R7_STEPS:  # over 32: a layout's
                        off(rel, rule, "space", m.group(1) + "px")
    return found


def test_free_css_on_the_scales():
    """Every font size, radius, spacing, layer, shadow and colour of the free CSS (every file of viewer/src but round 6's
    and today's result page, ui.css's shore block aside) is a step of DESIGN.md's scales or a token of ui/tokens.css
    (R5 --fs-*, R6 --r-*, R7's 4 px grid, the layers --z-*, the elevation --shadow, --shadow-track, --shadow-up), or
    off them for the reason OFF_THE_SCALES names (docs/DESIGN.md rows 87 to 91). A layer is never a number."""
    found = _off_the_scales()
    unnamed = {k: v for k, v in found.items() if k not in OFF_THE_SCALES}
    assert unnamed == {}, unnamed
    assert sorted(set(OFF_THE_SCALES) - set(found)) == [], "a row of OFF_THE_SCALES no longer needed: remove it"
    assert not [k for k in found if k[2] == "z"]  # no exception for a layer


def test_free_css_names_tokens_that_exist():
    """Every var(--name) of the free CSS names a custom property that exists: a token of ui/tokens.css, one a CSS file
    declares, one the code sets by its name, or the coverage palette's --cov-<key> (coverage/palette.ts applyPalette).
    An unknown name (a typo) would make a layer `auto` and a shadow `none` without a sound. And a colour written as a
    var()'s fallback is the token's light value: the coverage layer's copies, the dialogs' scrim (::backdrop takes the
    dialog's custom properties only since Safari 17.4, Chrome 122 and Firefox 120)."""
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import ui_metrics
    src = os.path.join(VIEWER, "src")
    light = _css_blocks(TOKENS_CSS)[".ui"]
    known = {name for block in _css_blocks(TOKENS_CSS).values() for name in block}
    for folder, _, names in os.walk(src):
        for name in names:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                text = f.read()
            if name.endswith(".css"):
                known |= set(re.findall(r"[{;\s](--[\w-]+)\s*:", re.sub(r"/\*.*?\*/", "", text, flags=re.S)))
            elif name.endswith((".ts", ".tsx")):
                known |= set(re.findall(r"[\"'`](--[\w-]+)[\"'`]", text))
    with open(os.path.join(src, "coverage", "palette.ts"), encoding="utf-8") as f:
        palette = re.search(r"\blight: \{(.*?)\},", f.read(), flags=re.S).group(1)
    known |= {"--cov-" + key for key in re.findall(r"(\w+): \"", palette)}
    used, fallbacks = set(), []
    for rel, rule in _free_css():
        for _, value in rule["decls"]:
            used |= {(rel, name) for name in re.findall(r"var\((--[\w-]+)", value)}
            for name, fallback in re.findall(r"var\((--[\w-]+),\s*([^()]*(?:\([^()]*\))?[^()]*)\)", value):
                if ui_metrics.COLOUR.fullmatch(fallback.strip()):
                    fallbacks.append((rel, name, ui_metrics._colour(fallback.strip())))
    assert sorted((rel, name) for rel, name in used if name not in known) == []
    assert {"--z-up", "--z-bar", "--z-head", "--shadow-track", "--shadow-up", "--scrim", "--mark-rim"} <= {n for _, n in used}
    wrong = [(rel, name, colour) for rel, name, colour in fallbacks if colour != ui_metrics._colour(light[name])]
    assert wrong == [], wrong
    assert ("app/notices.css", "--scrim", "rgb(10 15 12 / .45)") in fallbacks


def _css_rules(text: str) -> list:
    """The style rules of a stylesheet without comments, also those inside @media (or any @-block): (selector, body,
    the enclosing @-rules' preludes joined)."""
    rules, stack, start = [], [], 0
    for i, ch in enumerate(text):
        if ch == "{":
            stack.append(text[start:i].strip())
            start = i + 1
        elif ch == "}":
            prelude = stack.pop() if stack else ""
            if not prelude.startswith("@"):
                rules.append((prelude, text[start:i], " ".join(stack)))
            start = i + 1
    return rules


def test_placeholder_contrast():
    """Every text input's placeholder takes its colour from a token (ui/ui.css `.ui ::placeholder`, at full opacity:
    Firefox dims it otherwise) that reads at 4.5:1 or more on the fields' background (--surface, .u-input) in both
    themes (report defect 3: the browser's own grey, 3.75:1 in the dark theme)."""
    text = re.sub(r"/\*.*?\*/", "", open(os.path.join(VIEWER, "src", "ui", "ui.css"), encoding="utf-8").read(), flags=re.S)
    rule = re.search(r"\.ui ::placeholder\s*\{([^}]*)\}", text)
    assert rule, "no placeholder rule in ui.css"
    token = re.search(r"color:\s*var\((--[\w-]+)\)", rule.group(1))
    assert token and re.search(r"opacity:\s*1\s*(;|$)", rule.group(1)), rule.group(1)
    assert re.search(r"\.ui \.u-input\s*\{[^}]*background:\s*var\(--surface\)", text)
    for theme, tokens in _themes().items():
        assert contrast(tokens[token.group(1)], tokens["--surface"]) >= 4.5, (theme, token.group(1))


def test_profile_label_contrast():
    """The profile chart's coloured labels (highest, over trees, min. clearance; profile.css) read at 4.5:1 or more on
    the card's --surface in both themes, each from its own colour per theme, while the curves keep their colours
    (tokens.css --r-envelope, --r-trees, --r-terrain-line, the same in both themes since step 3d G6; report defect 4:
    2.26:1 and 3.96:1 in the dark theme, 4.04:1 and 4.37:1 in the light one)."""
    path = os.path.join(VIEWER, "src", "profile.css")
    blocks = _css_blocks(TOKENS_CSS)  # the labels' colours are tokens since step 3d G6 (DESIGN.md row 135)
    dark = _dark_blocks(blocks)
    names = ("--r-highest-label", "--r-trees-label", "--r-min-label")
    assert len(dark) == 2 and all(d[n] == dark[0][n] for d in dark for n in names)
    light = blocks[".ui"]
    text = open(path, encoding="utf-8").read()
    for cls, name in zip(("highest", "trees", "min"), names):
        assert re.search(rf"\.fal-label-{cls}\s*\{{\s*fill:\s*var\({name}\)", text), cls
    themes = _themes()
    for theme, colours in (("light", light), ("dark", dark[0])):
        for name in names:
            assert contrast(colours[name], themes[theme]["--surface"]) >= 4.5, (theme, name, colours[name])
    assert (light["--r-envelope"], light["--r-trees"], light["--r-terrain-line"]) == ("#6a3d9a", "#3f8f35", "#8a7656")
    assert not any(n in d for d in dark for n in ("--r-envelope", "--r-trees", "--r-terrain-line"))
    for cls, name in (("fal-mark-highest", "--r-envelope"), ("fal-mark-trees", "--r-trees"), ("fal-mark-min", "--r-terrain-line")):
        assert re.search(rf"\.{cls}\s*\{{\s*stroke:\s*var\({name}\)", text), cls


def _mix(a: str, b: str, share: float) -> str:
    """CSS color-mix(in srgb, a share, b) of two #rrggbb colours."""
    channels = [round(int(a[i:i + 2], 16) * share + int(b[i:i + 2], 16) * (1 - share)) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(channels)


def test_view3d_trees_text_contrast():
    """The 3D view's readout over trees (view3d.css --v3-trees-text) reads at 4.5:1 or more on the bar's --surface:
    the line's orange darkened towards the ink in the light theme, the orange itself in the dark one, while --trees
    (the line's colour) stays (report defect 14: 2.65:1 in the light theme)."""
    text = open(os.path.join(VIEWER, "src", "view3d", "view3d.css"), encoding="utf-8").read()
    light = re.search(r"#view3d \{ --v3-trees-text: color-mix\(in srgb, var\(--trees\) (\d+)%, var\(--ink\)\); \}", text)
    assert light and len(re.findall(r"--v3-trees-text: var\(--trees\)", text)) == 2
    assert ".v3-read.v3-trees { color: var(--v3-trees-text); }" in text
    themes = _themes()
    shown = {"light": _mix(themes["light"]["--trees"], themes["light"]["--ink"], int(light.group(1)) / 100),
             "dark": themes["dark"]["--trees"]}
    for theme, colour in shown.items():
        assert contrast(colour, themes[theme]["--surface"]) >= 4.5, (theme, colour)
    assert themes["light"]["--trees"] == "#ef8300" and themes["dark"]["--trees"] == "#ff9f30"


def test_viewer_media_queries_older_webkit():
    """The viewer's CSS asks its media in the old syntax (min-width, max-width), never the range syntax ("width >
    600px"): WebKit before Safari 16.4 (an iPhone kept on iOS 15) knows no range syntax and drops the whole query
    (the code review's N1: it dropped the 3D view's one row held sideways, which keys on a class since: chrome.ts
    oneRow, whose matchMedia asks for the negation of "(max-width: 600px)")."""
    found = []
    for folder, _, names in os.walk(os.path.join(VIEWER, "src")):
        for name in (n for n in names if n.endswith(".css")):
            text = re.sub(r"/\*.*?\*/", "", open(os.path.join(folder, name), encoding="utf-8").read(), flags=re.S)
            found += [(name, query.strip()) for query in re.findall(r"@media([^{]*)\{", text) if re.search("[<>]", query)]
    assert found == [], found
    chrome = open(os.path.join(VIEWER, "src", "view3d", "chrome.ts"), encoding="utf-8").read()
    assert 'narrow: "(max-width: 600px)"' in chrome and "!narrow.matches" in chrome


def test_result_intro_names_the_default_line_of_a_spot():
    """"How to read the result" says which line a spot shows as the page does: by default the highest on average
    (model.ts: the state's `by` starts at BY_MEAN), the others as "Show per spot" offers them (report defect 9: it
    said "the most clearance")."""
    import messages
    model = open(os.path.join(VIEWER, "src", "result", "model.ts"), encoding="utf-8").read()
    assert re.search(r"this\.state = \{group: true, distance: this\.data\.distance, by: BY_MEAN,", model)
    spots = messages.text("intro.result.spots")
    assert "the line that is highest above the ground on average" in spots and "most clearance" in spots, spots
    choices = [messages.text("ui.filter.by_mean"), messages.text("ui.filter.by_height")]
    assert choices == ["Highest on average", "Highest point"] and "<b>Show per spot</b>" in spots, spots
