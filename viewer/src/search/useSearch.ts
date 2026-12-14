// The state of a new search in the new interfaces: where (four modes), the two tabs (Basic: a goal and the
// rig in use; Advanced: every parameter, its goal cards and the dots of the values that differ from Basic's),
// the live estimate and the start. useSearch() holds it, so a shell can show the panel (SearchPanel) and the
// estimate with the start (EstimateBar) in different places; useUsage() is the user's use of the quotas
// (/api/usage). The request is built by app/request.ts, Basic's values by basic.ts.
// The two area pickers ("Named OSM area", "Limit to": NameBox) hold a typed text and a committed one; only the
// committed text reaches the request, so typing asks no estimate (the user's D12, map-start). A pick also keeps its
// match's OpenStreetMap type and id: while the committed text is the picked name the request names that object
// ("osm:relation/7118334:Malta", app/request.ts objectSpec; the user's choice of 2026-12-13, "The object's OSM id"),
// and every other commit drops it (a typed name is searched as typed); a pick of another object under the same name
// is a commit too (the country of Malta, then its island: both "Malta"). A pick, leaving the
// field, Enter on a box, "Use the map view", the "Sea cliffs" goal's limit and Start commit, and a commit asks the
// estimate at once (P12 a; other changes wait DEBOUNCE_MS). While a picker holds a typed text not yet left the bar
// says what to do, the outline is hidden and the size word counts no area (P4 a, P5 a); Start uses that text (P11 a).
// The map moves (app/placeMoves.ts) to a pick at once, to a typed box at once, and to a name committed without a pick
// once, when its estimate answers with its outline (D7; the fit-once rule: never again for that name, never after a
// refusal, a pause or no answer, never after the user's own move or "Go to a place": P13 a). An edit (Edit & run
// again) of a named area or limit fits its first estimate; of a box, the box at once.

import type { FeatureCollection } from "geojson";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { api, ApiError, type Estimate, type Field, type Place as Match, type Preset, type Schema, type SearchRequest,
  type Usage } from "../app/api";
import { countAreas } from "../app/areas";
import { COUNTRY_EVENT } from "../app/timeZone";
import { readAreaFile } from "../app/files";
import type { Mode, PlaceMap } from "../app/PlaceMap";
import { dropWaitingFit, fitArea, fitBox, FIT_MAX_ZOOM, watchUserMoves } from "../app/placeMoves";
import { areaValue, boxOf, buildRequest, fromRequest, refOf, sameRef, valueProblem, withinValue, withValue, type AreaFile,
  type OsmRef, type Place } from "../app/request";
import { t } from "../i18n";
import {
  basicGoalOf, basicProblem, basicRequestValues, basicValues, BASIC_RADIUS, cellValues, changedOf, defaultsOf, GOAL_FIELDS,
  matchGoal,
  notInBasic, openingTab, same, whereForGoal, type CoastKind, type Tab, type Values, type WhereMode, type WhereState,
} from "./basic";
import type { ListState } from "./NameBox";
import type { RigsState } from "./useRigs";

export type SearchMode = WhereMode;
export type AreaKind = "draw" | "osm";       // the Area mode: drawn on the map, or a named OSM area
export type { CoastKind, Tab };               // the Along cliffs mode; the form's tabs
export type PickerField = "osm" | "within";   // the two area pickers: Named OSM area, Limit to

/** The key fields under the presets (the presets set the first three). */
export const KEY_FIELDS = ["min_length", "max_length", "max_anchor_diff_m", "source"];

export const DEBOUNCE_MS = 800;   // the estimate is asked for this long after the last change
export const RETRY_MS = 20_000;   // an estimate refused by the rate (429) is asked again once, after this

export type EstimateStatus =
  | "incomplete"   // the place is not complete yet (message: what is missing)
  | "waiting"      // a change; asked for after DEBOUNCE_MS
  | "loading"      // asked for
  | "ready"        // estimate
  | "paused"       // too many estimates (429): asked again once after RETRY_MS
  | "refused"      // the server refused the request (a value over the limits, a bad area): no start
  | "unavailable"; // no answer (no worker, busy, offline): the search can still be started

export interface EstimateState {
  status: EstimateStatus;
  estimate: Estimate | null;
  message: string;
  retrying: boolean;  // paused, and the one retry is still to come
  retry(): void;      // ask again now (a button)
}

/** What a search asks of its estimate besides the request (useSearch's pickers; read as they are at the change). */
export interface EstimateOptions {
  /** This render's change of the request is a commit: it is asked at once, not after DEBOUNCE_MS (the user's P12 a). */
  immediate?: boolean;
  /** While true an answer's area is not drawn (a picker holds a typed text: P4 a). */
  previewHidden?: {current: boolean};
  /** Each answer of a request: the estimate, or null when it was refused, paused or not answered. */
  onAnswer?(request: SearchRequest, estimate: Estimate | null): void;
}

/** The estimate of a request, asked for DEBOUNCE_MS after its last change (at once after a commit:
 *  `options.immediate`); an answer to an older request is dropped (and its fetch aborted, so the server forgets
 *  its task). The area it will search is drawn on `place` (the preview) while the estimate is current. A state of
 *  another request (in the render of a change, before its effect) reads as waiting: a refusal of the name before
 *  never turns Start off for the new one. */
export function useEstimate(request: SearchRequest | string, place: PlaceMap | null,
                            options: EstimateOptions = {}): EstimateState {
  const key = typeof request === "string" ? "" : JSON.stringify(request);
  // `for`: the key of the request the state is of
  const [state, setState] = useState<Omit<EstimateState, "retry"> & {for: string}>(
    {status: "incomplete", estimate: null, message: "", retrying: false, for: ""});
  const asking = useRef("");  // the key of the request asked for (the newest generation's)
  const generation = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const current = useRef(request);
  current.current = request;
  const opts = useRef(options);
  opts.current = options;

  const load = useCallback((asked: number, retried: boolean) => {
    const r = current.current, of = asking.current;
    if (asked !== generation.current || typeof r === "string") return;
    controller.current?.abort();
    const mine = new AbortController();
    controller.current = mine;
    setState({status: "loading", estimate: null, message: "", retrying: false, for: of});
    api.estimate(r, mine.signal).then((estimate) => {
      if (asked !== generation.current) return;
      setState({status: "ready", estimate, message: "", retrying: false, for: of});
      if (!opts.current.previewHidden?.current) place?.showPreview(estimate.area);
      opts.current.onAnswer?.(r, estimate);
    }, (e: Error) => {
      if (asked !== generation.current || mine.signal.aborted) return;
      opts.current.onAnswer?.(r, null);
      const code = e instanceof ApiError ? e.status : 0;
      if (code === 429) {
        setState({status: "paused", estimate: null, message: e.message, retrying: !retried, for: of});
        if (!retried) timer.current = setTimeout(() => load(asked, true), RETRY_MS);
      } else if (code >= 400 && code < 500) {
        setState({status: "refused", estimate: null, message: e.message, retrying: false, for: of});
      } else {
        setState({status: "unavailable", estimate: null, message: e.message, retrying: false, for: of});
      }
    });
  }, [place]);

  useEffect(() => {
    const asked = ++generation.current;
    asking.current = key;
    controller.current?.abort();
    controller.current = null;
    place?.showPreview(null);
    if (!key) {
      setState({status: "incomplete", estimate: null, message: "", retrying: false, for: key});
      return;
    }
    const now = !!opts.current.immediate;  // a commit: at once (P12 a)
    setState({status: now ? "loading" : "waiting", estimate: null, message: "", retrying: false, for: key});
    timer.current = setTimeout(() => load(asked, false), now ? 0 : DEBOUNCE_MS);
    return () => clearTimeout(timer.current);
  }, [key, place]);

  useEffect(() => () => { generation.current++; controller.current?.abort(); }, []);

  const retry = () => {
    clearTimeout(timer.current);
    load(generation.current, true);
  };
  const {for: of, ...mine} = state;
  const shown = of === key ? mine : {status: key ? "waiting" as const : "incomplete" as const, estimate: null, message: "",
                                     retrying: false};
  return {...shown, message: typeof request === "string" ? request : shown.message, retry};
}

export interface UsageState {
  usage: Usage | null;
  error: string;
  refresh(): void;
}

/** The user's use of the quotas and the quotas (/api/usage), asked for once, on refresh() and when the
 *  server has taken the browser's time zone (the account's country, app/timeZone.ts). */
export function useUsage(): UsageState {
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState("");
  const refresh = useCallback(() => {
    api.usage().then((u) => { setUsage(u); setError(""); }, (e) => setError(e.message));
  }, []);
  useEffect(() => {
    refresh();
    window.addEventListener(COUNTRY_EVENT, refresh);
    return () => window.removeEventListener(COUNTRY_EVENT, refresh);
  }, [refresh]);
  return {usage, error, refresh};
}

/** Whether an estimate fits the user's daily quotas (Mpx, km², downloads): null without quotas or estimate.
 *  `area`: the km² of the search (the estimate's, or a circle's), null when not known before it runs.
 *  The Mpx quota (km² / resolution²) is shown as km² at the search's resolution. */
export function withinLimits(usage: Usage | null, estimate: Estimate | null,
                             area: number | null = estimate?.km2 ?? null): {ok: boolean; text: string} | null {
  if (!usage || !estimate || !usage.limited) return null;
  const {mpx, km2, download_mb} = usage.usage;
  const scale = estimate.resolution ** 2;  // km² of one Mpx at this resolution
  const atRes = ` ${t("ui.usage.at_res", {res: fmt(estimate.resolution)})}`;
  const pixels = mpx?.limit != null && mpx.used !== null && area !== null
    ? {used: mpx.used * scale, limit: mpx.limit * scale, area} : null;
  if (pixels && pixels.used + pixels.area > pixels.limit) {
    return {ok: false, text: t("ui.usage.over", {used: fmt(pixels.used), limit: fmt(pixels.limit), unit: atRes,
                                                  needs: fmt(pixels.area)})};
  }
  if (km2.limit !== null && km2.used !== null && area !== null) {
    if (km2.used + area > km2.limit) {
      return {ok: false, text: t("ui.usage.over", {used: fmt(km2.used), limit: fmt(km2.limit), unit: " km²",
                                                    needs: fmt(area)})};
    }
  }
  if (download_mb.limit !== null && download_mb.used !== null &&
      download_mb.used + estimate.download_mb > download_mb.limit) {
    return {ok: false, text: t("ui.usage.over_download", {used: fmt(download_mb.used), limit: fmt(download_mb.limit)})};
  }
  if (pixels) {
    return {ok: true, text: t("ui.usage.within", {used: fmt(pixels.used + pixels.area), limit: fmt(pixels.limit), unit: atRes})};
  }
  if (km2.limit !== null && km2.used !== null && area !== null) {
    return {ok: true, text: t("ui.usage.within", {used: fmt(km2.used + area), limit: fmt(km2.limit), unit: " km²"})};
  }
  return {ok: true, text: t("ui.usage.within_all")};
}

/** A number for the panel: two significant decimals below 10, one below 100, none above. */
export function fmt(value: number): string {
  const digits = Math.abs(value) < 10 ? 2 : Math.abs(value) < 100 ? 1 : 0;
  return String(+value.toFixed(digits));
}

export interface SearchOptions {
  place: PlaceMap;
  schema: Schema;
  rigs: RigsState;                 // the saved rigs and the rig in use (loaded: the tab of a request to edit needs it)
  onStarted(jobId: string): void;
  initial?: SearchRequest | null;  // a search to edit and run again (or a cell's of the highline layer)
  cell?: boolean;                  // `initial` is a cell's of the highline layer: the form's access mark on (cellValues)
}

/** What going back to Basic would lose: the dialog's list (fields, in Advanced's values) and the goal it resets to. */
export interface ReturnAsk { fields: string[]; goal: string }

export interface SearchState {
  place: PlaceMap;
  schema: Schema;
  byName: Record<string, Field>;
  tab: Tab;
  filled: boolean;                     // Advanced's values came from Basic ("Filled from Basic"), not from a request
  /** To Advanced, filled with Basic's values when it comes from Basic; `field`: open and focus it ("more": More
   *  settings, "name": the search's name). */
  toAdvanced(field?: string): void;
  /** To Basic: silently when the values fit a goal and the rig in use (null), else what the dialog lists. */
  toBasic(): ReturnAsk | null;
  /** Back to Basic with Basic's values of `goal` (the dialog's "Reset them to Basic's values"). */
  resetToBasic(goal: string): void;
  focus: {field: string; n: number} | null;  // a field Advanced is asked to open and focus
  goal: string;                        // Basic's goal (Advanced's dots compare with it)
  goalOf(id: string): Preset | undefined;
  chooseGoal(id: string): void;        // a goal card of Basic
  rigs: RigsState;
  defaults: Values;                    // every field's default (but Where's)
  base: Values;                        // Basic's values now (the goal and the rig in use), every field
  resolved: Values;                    // every field's value now
  differs(name: string): boolean;      // Advanced's dot: the value differs from Basic's
  mode: SearchMode;
  setMode(mode: SearchMode): void;
  seaBefore: WhereState["before"];     // the mode "Sea cliffs" replaced (another goal brings it back)
  areaKind: AreaKind;
  setAreaKind(kind: AreaKind): void;
  coastKind: CoastKind;
  setCoastKind(kind: CoastKind): void;
  point: [number, number] | null;
  radius: number;
  setRadius(radius: number): void;
  buffer: number;
  setBuffer(buffer: number): void;
  osmName: string;                     // the two pickers' committed texts: only they reach the request
  within: string;
  osmText: string;                     // the texts in the pickers' fields (typed and not yet left, or the committed)
  withinText: string;
  setText(field: PickerField, text: string): void;   // typing in a picker: no estimate is asked (D12)
  commit(field: PickerField): void;    // the field left, or Enter on a box: its text becomes the request's (at once)
  pick(field: PickerField, match: Match): void;      // a match of a picker's list: in the field, the map goes there
  takeMapView(): void;                 // "Use the map view": Limit to is the visible map (the map stays)
  placeMoved(): void;                  // "Go to a place" moved the map: a waiting move is dropped (P13 a)
  setList(field: PickerField, state: ListState): void;  // what a picker shows under its field (the bar's line)
  held: "typed" | "emptied" | null;    // the active picker holds a text not yet left: a changed one, or none
  list: ListState;                     // the active picker's list
  name: string;
  setName(name: string): void;
  file: AreaFile | null;
  fileKey: number;                     // a new (empty) file input after clearing
  readFile(input: HTMLInputElement): Promise<void>;
  shapes: number;                      // drawn shapes or shapes of the file
  areas: number;                       // separate areas of them (overlapping or touching shapes are one)
  values: Record<string, unknown>;     // the parameters changed from their defaults (Basic's: the goal's and the rig's)
  value(name: string): unknown;        // a parameter's value (its default when unchanged)
  setValue(name: string, value: unknown): void;     // Advanced's
  setValues(values: Record<string, unknown>): void; // Advanced's
  problems: Record<string, string>;    // values outside the site's bounds, by field
  preset: string;                      // the goal card of Advanced the values match ("custom" if none)
  applyPreset(id: string): void;       // a goal card of Advanced: its eleven fields and Basic's goal
  request: SearchRequest | string;     // the request, or what is missing
  estimate: EstimateState;
  km2: number | null;                  // the area of the search: the estimate's, or a circle's (π r²)
  canStart: boolean;
  busy: boolean;
  error: string;                       // of the start
  start(): Promise<void>;
  clear(): void;                       // the place (point, drawn areas, file, names); the parameters stay
}

/** A picker's pick: the object of its match and the name it committed. */
type Pick = OsmRef & {name: string};

/** The place mode of the map (PlaceMap) for a mode of the panel. */
function mapMode(mode: SearchMode, areaKind: AreaKind): Mode {
  return mode === "point" ? "point" : mode === "file" ? "file" : mode === "area" && areaKind === "draw" ? "draw"
    : "preset";
}

/** The key of the fit-once rule for a picker's text and pick: the place the request names ("area:osm:<name>",
 *  "area:osm:<type>/<id>:<label>", "within:<osm:name, object or box>", by the functions buildRequest takes), so a
 *  change of the settings keeps it. */
export function placeKey(field: PickerField, text: string, ref?: OsmRef | null): string {
  return field === "osm" ? `area:${areaValue(text, ref)}` : `within:${withinValue(text, ref)}`;
}

/** placeKey of the place a request names (null: a point, a drawn area, a file). */
export function placeKeyOf(request: SearchRequest): string | null {
  const {area, within} = request.params;
  if (typeof area === "string" && area.startsWith("osm:")) return `area:${area}`;
  return typeof within === "string" && within ? `within:${within}` : null;
}

/** A new search: the state of the panel, its request, the live estimate and the start. */
export function useSearch({place, schema, rigs, onStarted, initial, cell}: SearchOptions): SearchState {
  const byName = useMemo(() => Object.fromEntries(schema.fields.map((f) => [f.name, f])), [schema]);
  const defaults = useMemo(() => defaultsOf(byName), [byName]);
  const presets = schema.presets;
  const goalOf = (id: string) => presets.find((p) => p.id === id);
  const start0 = useMemo(() => {
    const found = fromRequest(initial, byName);
    const values = initial && cell ? cellValues(found.values, defaults) : found.values;
    return {...found, values, radius: initial ? found.radius : BASIC_RADIUS,
            ...openingTab(initial ? values : null, presets, rigs.values, defaults)};
  }, []);
  const [tab, setTab] = useState<Tab>(start0.tab);
  const [filled, setFilled] = useState(false);  // Advanced's values came from Basic (not a request opened there)
  const [goal, setGoal] = useState(start0.goal);
  const [focus, setFocus] = useState<{field: string; n: number} | null>(null);
  const [where, setWhere] = useState<WhereState>({
    mode: start0.mode === "point" ? "point" : start0.mode === "file" ? "file"
      : start0.mode === "draw" || start0.preset === "osm" ? "area" : "cliffs",
    coastKind: start0.preset === "coast" ? "coast" : "cliffs", buffer: start0.buffer, within: start0.within,
    before: null});
  const {mode, coastKind, buffer, within} = where;
  // A mode or kind chosen by hand forgets what "Sea cliffs" replaced (choosing the coast keeps it)
  const setMode = (m: SearchMode) => setWhere((w) => ({...w, mode: m, before: null}));
  const setCoastKind = (k: CoastKind) => setWhere((w) => ({...w, coastKind: k, before: k === "coast" ? w.before : null}));
  const setBuffer = (b: number) => setWhere((w) => ({...w, buffer: b}));
  const setWithin = (text: string) => setWhere((w) => ({...w, within: text}));
  const [areaKind, setAreaKind] = useState<AreaKind>(start0.mode === "preset" && start0.preset === "osm" ? "osm" : "draw");
  const [point, setPoint] = useState(start0.point);
  const [radius, setRadius] = useState(start0.radius);
  const [osmName, setOsmName] = useState(start0.osmName);
  // The pickers' typed texts (null: the field shows its committed text), read by start() through `typedNow`, which a
  // keystroke sets at once (a Start pressed before that keystroke's render reads it), and what they list
  const [typed, setTyped] = useState<Record<PickerField, string | null>>({osm: null, within: null});
  const typedNow = useRef(typed);
  const [lists, setLists] = useState<Record<PickerField, ListState>>({osm: "", within: ""});
  // The pickers' picks: the object a pick committed with its name (an edit's from its request), dropped by every other
  // commit; it names the request's place only while the committed text is that name (pickOf). `picksNow` as typedNow
  const [picks, setPicks] = useState<Record<PickerField, Pick | null>>({
    osm: start0.osmRef ? {...start0.osmRef, name: start0.osmName} : null,
    within: start0.withinRef ? {...start0.withinRef, name: start0.within} : null});
  const picksNow = useRef(picks);
  const pickBefore = useRef<Pick | null>(null);  // Limit to's pick when "Sea cliffs" replaced it (beside where.before)
  // Commits (each asks its estimate at once: useEstimate's `immediate`) and those an estimate's change has used: after
  // each render the commits made before it are used, so a commit that changes no request leaves nothing behind
  const commits = useRef(0), used = useRef(0);
  // The fit-once rule (placeKey): the place the map last went to, the name whose estimate is to move it (an edit's
  // named area or limit from the start: its first estimate fits)
  const fitted = useRef<string | null>(null);
  const pending = useRef<string | null>(!initial || start0.mode !== "preset" ? null
    : start0.preset === "osm" ? (start0.osmName.trim() ? placeKey("osm", start0.osmName, start0.osmRef) : null)
    : start0.within.trim() && !boxOf(start0.within) ? placeKey("within", start0.within, start0.withinRef) : null);
  const [name, setName] = useState(start0.name);
  const [file, setFile] = useState<AreaFile | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [drawn, setDrawn] = useState(0);  // changes when the drawn areas change
  // Advanced's values (changed from the defaults); Basic's follow from its goal and the rig in use
  const [advValues, setAdvValues] = useState<Record<string, unknown>>(start0.tab === "advanced" ? start0.values : {});
  const [custom, setCustom] = useState(false);  // "Custom" chosen while the values match a goal
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const base = useMemo(() => basicValues(goalOf(goal), rigs.values, defaults), [goal, rigs.values, defaults, presets]);
  const basicChanged = useMemo(() => changedOf(base, defaults), [base, defaults]);
  const values = tab === "basic" ? basicChanged : advValues;
  const resolved = useMemo(() => ({...defaults, ...values}), [defaults, values]);

  // These three from the first render, not after the first frame (useEffect), in this order: a click on the map right
  // after the panel appears must not be lost, as with AppC's hashchange (.claude/rules/browser-tests.md), and must
  // meet the form's mode and an edit's first view, not the map's (a centre the map then leaves, a marker over Area).
  // An edit's fit there first takes the map's size: the form's bar came in this commit, its ResizeObserver tells later
  useLayoutEffect(() => {
    place.onPoint = (lat, lon) => setPoint([lat, lon]);
    place.onDrawn = () => setDrawn((n) => n + 1);
  }, [place]);
  useLayoutEffect(() => place.setMode(mapMode(mode, areaKind)), [place, mode, areaKind]);
  useLayoutEffect(() => {  // a search to edit: its drawn or uploaded area becomes editable on the map
    const box = initial && start0.mode === "preset" && start0.preset !== "osm" ? boxOf(start0.within) : null;
    if (initial?.geometry || box) place.map.invalidateSize();  // only a fit needs it (a centre stays at a later settle)
    if (initial?.geometry) place.loadDrawn(initial.geometry);
    if (start0.point) place.map.setView(start0.point, Math.max(place.map.getZoom(), 14));
    if (box) {  // a limit given as a box: the map goes to it when the form opens
      fitted.current = placeKey("within", start0.within);
      fitBox(place.map, ...box);
    }
  }, [place, initial]);
  // The user's own move of the map (a drag, the wheel, keys, a zoom button, a double click, a pinch) drops a move
  // still waiting for an estimate
  useEffect(() => watchUserMoves(place.map, () => { pending.current = null; }), [place]);
  useEffect(() => { if (point) place.setPoint(point[0], point[1], radius); }, [place, point, radius]);
  useEffect(() => setError(""), [mode, areaKind, coastKind, point, radius, buffer, osmName, within, picks, file, drawn,
                                 values]);

  const drawnAreas = useMemo((): FeatureCollection | null => place.drawnAreas(), [place, drawn]);
  const collection = mode === "area" && areaKind === "draw" ? drawnAreas : mode === "file" ? file?.areas ?? null : null;
  const areas = useMemo(() => countAreas(collection, buffer), [collection, buffer]);
  const shapes = collection?.features.length || 0;

  const value = (key: string) => key in values ? values[key] : byName[key]?.default;
  const problems = useMemo(() => {
    const found: Record<string, string> = {};
    for (const [key, v] of Object.entries(values)) {
      const problem = byName[key] ? valueProblem(byName[key], v) : "";
      if (problem) found[key] = problem;
    }
    const low = Number(value("min_length")), high = Number(value("max_length"));
    if (!(low > 0 && low < high)) found.min_length = t("error.length_range");
    return found;
  }, [values, byName]);

  const matching = matchGoal(resolved, presets, defaults);
  const preset = custom || !matching ? (presets.some((p) => p.id === "custom") ? "custom" : "") : matching;
  /** A goal moves Where for "Sea cliffs" (and back for another goal). The limit "Sea cliffs" takes is the visible map,
   *  a commit (its estimate at once) that moves nothing. */
  const whereFor = (id: string) => {
    const next = whereForGoal(id, where, place.viewBox());
    setWhere(next);
    // Limit to's pick goes with its text: "Sea cliffs" keeps it beside the text it remembers (`before`), another goal
    // puts both back; a limit a goal sets (the map view) has none
    const restoring = !!where.before && !next.before;
    if (!where.before && next.before) pickBefore.current = picksNow.current.within;
    const pick = restoring ? pickBefore.current : next.within === where.within ? picksNow.current.within : null;
    if (restoring) pickBefore.current = null;
    if (next.within !== where.within || pick !== picksNow.current.within) {
      dropTyped("within");
      setPick("within", pick);
      pending.current = null;
      fitted.current = placeKey("within", next.within, pick);
      if (id === "sea") commits.current++;
    }
  };
  const applyPreset = (id: string) => {
    const chosen = goalOf(id);
    if (!chosen || !chosen.available) return;
    if (!chosen.values) { setCustom(true); return; }
    setCustom(false);
    setGoal(id);
    setAdvValues((now) => {
      let next = now;
      for (const key of GOAL_FIELDS) {
        if (byName[key]) next = withValue(next, byName[key], key in chosen.values! ? chosen.values![key] : byName[key].default);
      }
      return next;
    });
    whereFor(id);
  };
  const chooseGoal = (id: string) => {
    const chosen = goalOf(id);
    if (!chosen?.values || !chosen.available) return;
    setGoal(id);
    setCustom(false);
    whereFor(id);
  };

  const toAdvanced = (field?: string) => {
    if (tab === "basic") { setAdvValues(basicChanged); setCustom(false); setFilled(true); }
    setTab("advanced");
    if (field) setFocus((f) => ({field, n: (f?.n ?? 0) + 1}));
  };
  const toBasic = (): ReturnAsk | null => {
    if (tab === "basic") return null;
    const fits = basicGoalOf(resolved, presets, rigs.values, defaults);
    if (fits) {
      setGoal(fits);
      setCustom(false);
      setTab("basic");
      return null;
    }
    const at = matching ?? goal;
    return {goal: at, fields: notInBasic(resolved, goalOf(at), rigs.values, defaults)};
  };
  const resetToBasic = (id: string) => {
    setGoal(id);
    setCustom(false);
    setTab("basic");
  };

  // ---- the two area pickers
  const field: PickerField | null = mode === "area" && areaKind === "osm" ? "osm" : mode === "cliffs" ? "within" : null;
  const committedOf = (f: PickerField) => f === "osm" ? osmName : within;
  const textOf = (f: PickerField) => typed[f] ?? committedOf(f);
  const heldText = field ? textOf(field) : "", heldCommitted = field ? committedOf(field) : "";
  const held = !field ? null : heldText !== heldCommitted && heldText.trim() ? "typed"
    : !heldText.trim() && heldCommitted.trim() ? "emptied" : null;
  const setText = (f: PickerField, text: string) => {
    typedNow.current = {...typedNow.current, [f]: text};
    setTyped(typedNow.current);
  };
  const dropTyped = (f: PickerField) => {
    if (typedNow.current[f] === null) return;
    typedNow.current = {...typedNow.current, [f]: null};
    setTyped(typedNow.current);
  };
  const setPick = (f: PickerField, pick: Pick | null) => {
    if (picksNow.current[f] === pick) return;
    picksNow.current = {...picksNow.current, [f]: pick};
    setPicks(picksNow.current);
  };
  /** The object a picker's text names in the request: its pick while that text is the committed one and the pick's
   *  name, else none (a name searched as typed). */
  const pickOf = (f: PickerField, text: string): OsmRef | null => {
    const p = picks[f];
    return p && text === committedOf(f) && text === p.name ? p : null;
  };
  /** The field's text becomes the request's (the estimate at once when it changes it). `ref`: a pick's object (null:
   *  a pick of a match without one); undefined for any other commit, which drops the field's pick. A pick of
   *  another object under the committed name changes the request too. */
  const setCommitted = (f: PickerField, text: string, ref?: OsmRef | null) => {
    dropTyped(f);
    const was = picksNow.current[f];
    if (text === committedOf(f) && (ref === undefined || sameRef(ref, was && was.name === text ? was : null))) return;
    commits.current++;
    setPick(f, ref ? {osmType: ref.osmType, osmId: ref.osmId, name: text} : null);
    if (f === "osm") setOsmName(text); else setWithin(text);
  };
  const commit = (f: PickerField) => {
    const text = typedNow.current[f];
    if (text === null || text === committedOf(f)) { dropTyped(f); return; }
    setCommitted(f, text);
    const key = placeKey(f, text), box = f === "within" ? boxOf(text) : null;
    if (box) {  // a box: the map fits it at once, no lookup
      pending.current = null;
      fitted.current = key;
      fitBox(place.map, ...box);
    } else if (text.trim()) {  // a name left without a pick: the map follows its estimate's outline once
      if (fitted.current !== key) pending.current = key;
    } else pending.current = null;
  };
  const pick = (f: PickerField, match: Match) => {
    const ref = refOf(match);
    setCommitted(f, match.name, ref);  // the match's full name (D5) in the field, its type and id in the request
    pending.current = null;
    fitted.current = placeKey(f, match.name, ref);  // its outline brings no second move (P10 a)
    if (match.bbox) fitBox(place.map, ...match.bbox);
    else place.map.setView([match.lat, match.lon], FIT_MAX_ZOOM);
  };
  const takeMapView = () => {
    const view = place.viewBox();
    setCommitted("within", view);
    pending.current = null;
    fitted.current = placeKey("within", view);
  };
  const setList = (f: PickerField, state: ListState) => setLists((l) => l[f] === state ? l : {...l, [f]: state});

  /** The request with these two texts of the pickers (each with its pick while it is the committed text), or what is
   *  missing. */
  const requestOf = (osmText: string, withinText: string): SearchRequest | string => {
    const placed: Place = {mode: mapMode(mode, areaKind), point, radius, buffer,
                           preset: mode === "area" ? "osm" : coastKind, osmName: osmText,
                           within: mode === "cliffs" ? withinText : "", name,
                           osmRef: pickOf("osm", osmText), withinRef: pickOf("within", withinText)};
    // Basic sends the goal's fields, the model, the rig's seven values and the square rule also at their defaults;
    // a site whose limits leave one of the last out cannot take it
    const sent = tab === "basic" ? basicRequestValues(goalOf(goal), rigs.values, defaults) : values;
    const blocked = tab === "basic" ? basicProblem(byName, sent) : "";
    if (blocked) return blocked;
    const built = buildRequest(placed, sent, drawnAreas, file);
    if (typeof built === "string") return built;
    const wrong = Object.entries(problems);
    if (wrong.length) {
      return [t("error.check_settings"), ...wrong.map(([, p]) => p)].join(" ");
    }
    return built;
  };
  const request = useMemo(() => requestOf(osmName, within),
    [mode, areaKind, coastKind, point, radius, buffer, osmName, within, picks, name, values, drawnAreas, file, problems,
     tab, goal, rigs.values, defaults, byName]);

  // The estimate: a commit asks it at once; its answer moves the map when a name waits for it (the fit-once rule)
  const previewHidden = useRef(false);
  previewHidden.current = held !== null;  // P4 a: the outline goes while a picker holds a text not yet left
  const answered = (r: SearchRequest, found: Estimate | null) => {
    const key = placeKeyOf(r);
    if (pending.current === null || pending.current !== key) return;
    pending.current = null;  // one answer only: a refusal, a pause or no answer drops the move
    if (found?.area && fitted.current !== key && fitArea(place.map, found.area)) fitted.current = key;
  };
  const made = commits.current;
  const estimate = useEstimate(request, place, {immediate: made > used.current, previewHidden, onAnswer: answered});
  useEffect(() => { used.current = Math.max(used.current, made); });  // after useEstimate's effect
  useEffect(() => {  // the outline goes while a text is typed, and comes back with the estimate of the request
    if (held) place.showPreview(null);
    else if (estimate.status === "ready") place.showPreview(estimate.estimate?.area ?? null);
  }, [held !== null, estimate.estimate]);
  // While a picker holds a typed text Start uses it (P11 a): the request of that text decides
  const typedRequest = held === "typed" && field
    ? requestOf(field === "osm" ? heldText : osmName, field === "within" ? heldText : within) : null;
  const canStart = !busy && (held === "typed" ? typeof typedRequest !== "string"
    : held === null && typeof request !== "string" && estimate.status !== "refused");
  // The worker charges a circle as π r² (jobs.charge_area); the estimate gives km² for areas only; none of an old
  // area while a picker holds a text not yet left (P4 a)
  const km2 = held ? null
    : estimate.estimate?.km2 ?? (mode === "point" && point ? Math.PI * radius * radius / 1e6 : null);

  const clear = () => {
    place.clear();
    setPoint(null);
    setFile(null);
    setFileKey((k) => k + 1);
    setOsmName("");
    setWithin("");
    typedNow.current = {osm: null, within: null};
    setTyped(typedNow.current);
    picksNow.current = {osm: null, within: null};
    setPicks(picksNow.current);
    pending.current = fitted.current = null;
    setName("");
  };

  const start = async () => {
    if (busy) return;
    let sent = request;
    const draft = field ? typedNow.current[field] : null;
    if (field && draft !== null && draft !== committedOf(field)) {  // Start reads the field: its text, never the last
      sent = requestOf(field === "osm" ? draft : osmName, field === "within" ? draft : within);
      setCommitted(field, draft);
    }
    if (typeof sent === "string") return;
    setBusy(true);
    setError("");
    try {
      const {id} = await api.start(sent);
      onStarted(id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const readFile = async (input: HTMLInputElement) => {
    const chosen = input.files?.[0];
    if (!chosen) return;
    try {
      const read = await readAreaFile(chosen);
      setFile({name: chosen.name, areas: read});
      place.showFile(read);
    } catch (e) {
      setError((e as Error).message);
      setFile(null);
      place.showFile(null);
    }
  };

  return {
    place, schema, byName, tab, filled, toAdvanced, toBasic, resetToBasic, focus, goal, goalOf, chooseGoal, rigs, defaults,
    base, resolved,
    differs: (key) => key in base && !same(resolved[key], base[key]),  // basic.differing, per field
    mode, setMode, seaBefore: where.before, areaKind, setAreaKind, coastKind, setCoastKind, point, radius, setRadius,
    buffer, setBuffer, osmName, within, osmText: textOf("osm"), withinText: textOf("within"), setText, commit, pick,
    takeMapView, placeMoved: () => { pending.current = null; dropWaitingFit(place.map); }, setList, held, list: field ? lists[field] : "",
    name, setName, file, fileKey, readFile, shapes, areas,
    values, value, setValue: (key, v) => { if (byName[key]) setAdvValues((now) => withValue(now, byName[key], v)); },
    setValues: setAdvValues, problems, preset, applyPreset, request, estimate, km2, canStart, busy, error, start, clear,
  };
}
