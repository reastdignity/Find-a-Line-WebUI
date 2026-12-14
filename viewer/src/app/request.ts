// The request of a new search from the place and the parameters, for the search panel (search/).
// Pure functions, no Preact.

import type { FeatureCollection } from "geojson";
import type { Field, SearchRequest } from "./api";
import type { Mode } from "./PlaceMap";
import { quantity, t } from "../i18n";

/** Fields set by the "Where" part of the form, not in the parameter groups. */
export const PLACE_FIELDS = new Set(["lat", "lon", "northing", "easting", "area", "buffer", "within", "radius", "name"]);

/** Where a search goes. */
export interface Place {
  mode: Mode;
  point: [number, number] | null;
  radius: number;
  buffer: number;
  preset: string;     // with mode "preset": "cliffs", "coast" or "osm" (a named OSM area)
  osmName: string;
  within: string;
  name: string;
  osmRef?: OsmRef | null;     // the object a pick put into osmName (its text is the label), else a name
  withinRef?: OsmRef | null;  // the same for within
}

/** An OpenStreetMap object of a picker's list (osm.areas' osm_type and osm_id). A request names a picked object by its
 *  type and id beside its name, "osm:relation/7118334:Malta": the worker looks that object up and never searches the
 *  name again (the country of Malta and its island share the full name "Malta"); the name is a label for people. */
export interface OsmRef { osmType: "node" | "way" | "relation"; osmId: number }

/** params.MAX_AREA_TEXT: characters (code points) of an OSM area's text in a request; a pick's label is shortened to
 *  fit, its id never. */
export const AREA_TEXT_MAX = 200;
// osm.py's _OBJECT: the whole text after "osm:" (stripped) is "<type>/<id>" or "<type>/<id>:<label>", the id without a
// leading zero and of at most 15 digits (exact in a number)
const OBJECT = /^(node|way|relation)\/([1-9][0-9]{0,14})(?::([\s\S]*))?$/;
// Python's str.strip(): its whitespace (str.isspace), not trim()'s (which takes U+FEFF and leaves U+001C-U+001F, U+0085)
const SPACE = "[\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
const STRIP = new RegExp(`^${SPACE}+|${SPACE}+$`, "g");
const strip = (text: string) => text.replace(STRIP, "");

/** An area spec of a request as osm.area_spec reads it (both read tests/osm_area_specs.json): null without "osm:",
 *  {name} for a name searched as typed, {ref, label} for an object (label null without one). The page's one reader of
 *  the spec. */
export function areaSpec(text: string): {name: string} | {ref: OsmRef; label: string | null} | null {
  if (!text.startsWith("osm:")) return null;
  const rest = strip(text.slice(4));
  const found = OBJECT.exec(rest);
  if (!found) return {name: rest};
  return {ref: {osmType: found[1] as OsmRef["osmType"], osmId: Number(found[2])}, label: strip(found[3] ?? "") || null};
}

/** The object of a picker's match, or null when the match has no OSM type and id the request can carry. */
export function refOf(match: {osm_type?: string; osm_id?: number}): OsmRef | null {
  const id = match.osm_id;
  return (match.osm_type === "node" || match.osm_type === "way" || match.osm_type === "relation")
    && typeof id === "number" && Number.isInteger(id) && OBJECT.test(`${match.osm_type}/${id}`)
    ? {osmType: match.osm_type, osmId: id} : null;
}

/** Whether two picks name the same object. */
export const sameRef = (a: OsmRef | null | undefined, b: OsmRef | null | undefined) =>
  (a ?? null) === (b ?? null) || (!!a && !!b && a.osmType === b.osmType && a.osmId === b.osmId);

/** The request's text of a picked object with its name as the label, "osm:<type>/<id>:<label>": the label (stripped
 *  as Python strips) shortened to fit AREA_TEXT_MAX code points (Python's len) with "…" at its end; the type and id
 *  never cut. */
export function objectSpec(ref: OsmRef, name: string): string {
  const head = `osm:${ref.osmType}/${ref.osmId}`;
  const label = strip(name);
  if (!label) return head;
  const room = AREA_TEXT_MAX - Array.from(head).length - 1;
  const points = Array.from(label);
  return `${head}:${points.length <= room ? label : strip(points.slice(0, room - 1).join("")) + "…"}`;
}

/** The request's area of "Named OSM area": a picked object by its id (objectSpec), else the name as typed. */
export const areaValue = (text: string, ref?: OsmRef | null) => ref ? objectSpec(ref, text) : "osm:" + text.trim();

/** An area file read in the browser (files.ts). */
export interface AreaFile { name: string; areas: FeatureCollection }

/** The starting state of a form from a job's request ("edit"): the place and the changed values. */
export function fromRequest(request: SearchRequest | null | undefined, byName: Record<string, Field>):
    Place & {values: Record<string, unknown>} {
  const p = (request?.params || {}) as Record<string, any>;
  const values: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(p)) {
    if (!PLACE_FIELDS.has(key) && byName[key] && value !== byName[key].default) values[key] = value;
  }
  const area = (p.area as string | undefined) || "";
  const osm = areaSpec(area), within = withinPick((p.within as string) || "");
  return {
    mode: (request?.geometry ? "draw" : area ? "preset" : "point") as Mode,
    point: p.lat !== undefined && p.lat !== null ? [p.lat, p.lon] as [number, number] : null,
    radius: Number(p.radius ?? byName.radius?.default ?? 1000),
    buffer: Number(p.buffer ?? byName.buffer?.default ?? 100),
    preset: osm ? "osm" : area || "cliffs",
    // a picked object: its label in the field and its id kept (the request again byte for byte); a name as it was
    osmName: !osm ? "" : "ref" in osm && osm.label ? osm.label : area.slice(4),
    osmRef: osm && "ref" in osm && osm.label ? osm.ref : null,
    within: within.text,
    withinRef: within.ref,
    name: (p.name as string) || "",
    values,
  };
}

/** Limit to's text and pick of a request's --within: a picked object's label and its id (an object without a label: the
 *  text after "osm:", which reads as that object again), else withinText's. */
function withinPick(within: string): {text: string; ref: OsmRef | null} {
  const spec = areaSpec(within);
  return spec && "ref" in spec && spec.label ? {text: spec.label, ref: spec.ref} : {text: withinText(within), ref: null};
}

/** Limit to's text of a request's --within: a name without its "osm:" (Enter looks the name up), where withinValue
 *  gives the same value back (the request stays byte for byte as it was); else as it is. */
export function withinText(within: string): string {
  const spec = areaSpec(within);
  const text = spec ? within.slice(4) : "";
  return spec && withinValue(text) === within ? text : within;
}

/** --within as the server takes it: a picked object by its id (objectSpec), an OSM name gets "osm:", a box S,W,N,E
 *  stays. */
export function withinValue(text: string, ref?: OsmRef | null): string {
  if (ref) return objectSpec(ref, text);
  const trimmed = text.trim();
  return trimmed.startsWith("osm:") || /^[-\d.,\s]+$/.test(text) ? trimmed : "osm:" + trimmed;
}

/** Whether "Limit to"'s text reads as a box (withinValue keeps it as one, not as a name): Enter commits it with no
 *  lookup (the user's P6 a). */
export const readsAsBox = (text: string) => text.trim() !== "" && !withinValue(text).startsWith("osm:");

/** A box S,W,N,E (degrees) of "Limit to"'s text as area.box_bounds takes it (-90 <= S < N <= 90, -180 <= W < E <=
 *  180), or null: a name, or a text that reads as a box but is none (the estimate then says what is wrong). */
export function boxOf(text: string): [number, number, number, number] | null {
  if (!readsAsBox(text)) return null;
  const parts = text.split(",");
  if (parts.length !== 4 || parts.some((v) => v.trim() === "")) return null;
  const [s, w, n, e] = parts.map(Number);
  return -90 <= s && s < n && n <= 90 && -180 <= w && w < e && e <= 180 ? [s, w, n, e] : null;
}

/** The request of a search, or what is missing (a message). `drawn`: the drawn areas of the map. */
export function buildRequest(place: Place, values: Record<string, unknown>, drawn: FeatureCollection | null,
                             file: AreaFile | null): SearchRequest | string {
  const params: Record<string, unknown> = {...values};
  if (place.name.trim()) params.name = place.name.trim();
  let geometry = null;
  if (place.mode === "point") {
    if (!place.point) {  // "tap the map" on a touch screen (ui/components.tsx TOUCH)
      return typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches ? t("error.no_centre_touch")
        : t("error.no_centre");
    }
    Object.assign(params, {lat: place.point[0], lon: place.point[1], radius: place.radius});
  } else if (place.mode === "draw") {
    geometry = drawn;
    if (!geometry) return t("error.need_drawing");
    params.buffer = place.buffer;
  } else if (place.mode === "file") {
    if (!file) return t("error.need_file");
    geometry = file.areas;
    params.buffer = place.buffer;
  } else {
    if (place.preset === "osm") {
      if (!place.osmName.trim()) return t("error.need_osm_name");
      params.area = areaValue(place.osmName, place.osmRef);
    } else {
      if (!place.within.trim()) return t("error.within_missing");
      params.area = place.preset;
    }
    params.buffer = place.buffer;
    if (place.within.trim()) params.within = withinValue(place.within, place.withinRef);
  }
  return {params, geometry};
}

/** The value of a field from the text of its input: empty is the default (null for an optional field). */
export function parseValue(field: Field, text: string): unknown {
  const value = text.trim();
  const numeric = field.type === "number" || field.type === "integer";
  return value === "" ? (field.optional ? null : field.default) : numeric ? Number(value) : value;
}

/** The changed values with one more: a value equal to the default is not kept. */
export function withValue(values: Record<string, unknown>, field: Field, value: unknown): Record<string, unknown> {
  const next = {...values};
  if (value === field.default) delete next[field.name]; else next[field.name] = value;
  return next;
}

/** What is wrong with a value under the field's bounds (the site's limits), or "": the texts of the
 *  server's errors (error.not_a_number, error.at_least, ...), with the field's label. */
export function valueProblem(field: Field, value: unknown): string {
  if (value === null || value === undefined || typeof value !== "number") return "";
  const label = field.label || field.name;
  if (Number.isNaN(value)) return t("error.not_a_number", {label});
  if (field.type === "integer" && !Number.isInteger(value)) return t("error.not_whole_number", {label});
  if (field.min !== null && value < field.min) return t("error.at_least", {label, min: quantity(field.name, field.min)});
  if (field.max !== null && value > field.max) return t("error.at_most", {label, max: quantity(field.name, field.max)});
  return "";
}
