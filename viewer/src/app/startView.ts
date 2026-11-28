// The place map's first view (PlaceMap; the user's picks D3, D4, D8-D11 of 2026-11-26): the view this browser kept
// last (localStorage `findaline.map.view`, written by every place map at the end of every move), else the main city of
// the browser's IANA time zone at zoom 6 (zonePlaces.json: generated from tzdata by tools/zone_places.py, bundled; no
// request), else the whole world at zoom 2, centred as the coverage map. Only this module reads and writes the key;
// tests and tools pin it to Żabi Koń through tools/start_view.py. With storage blocked the map opens at the zone or
// the world and nothing is kept. Pure functions beside the two that touch the browser: Node tests bundle it
// (tests/test_start_view.py), so nothing here imports Leaflet's code (its type only).

import type L from "leaflet";
import ZONES from "./zonePlaces.json";

/** The browser's key of the remembered view: JSON {"lat", "lon", "zoom"} (tools/start_view.py KEY). */
export const VIEW_KEY = "findaline.map.view";
/** The zoom of the time zone's city (D8, "6: the country"). */
export const ZONE_ZOOM = 6;
/** A zone of no place (UTC, Etc/GMT+1, an unknown name): the whole world (D10), as the coverage map opens. */
export const WORLD: View = {center: [35, 10], zoom: 2};
const LAT_MAX = 85;
const ZOOM_MIN = 1;
const ZOOM_MAX = 21;

export type View = {center: [number, number]; zoom: number};
export type ZoneTable = Record<string, readonly number[]>;
const TABLE = ZONES as ZoneTable;

/** A longitude in [-180, 180) (a click or a pan on a copy of the world gives one beyond); one already there as it is
 *  (the arithmetic would add a float's noise). */
export function wrapLon(lon: number): number {
  return lon >= -180 && lon < 180 ? lon : ((lon + 180) % 360 + 360) % 360 - 180;
}

const finite = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The kept view from its stored text, validated (finite numbers, |lat| <= 85, the longitude wrapped, zoom 1-21,
 *  a fractional zoom kept); anything else, or nothing, is null. */
export function parseKept(text: string | null | undefined): View | null {
  if (!text) return null;
  let value: any;
  try { value = JSON.parse(text); } catch { return null; }
  if (!value || typeof value !== "object") return null;
  const {lat, lon, zoom} = value;
  if (!finite(lat) || !finite(lon) || !finite(zoom)) return null;
  if (Math.abs(lat) > LAT_MAX || zoom < ZOOM_MIN || zoom > ZOOM_MAX) return null;
  return {center: [lat, wrapLon(lon)], zoom};
}

/** The text kept for a centre and zoom: always one parseKept takes (the latitude and zoom held in its ranges, the
 *  longitude wrapped). */
export function keptText(lat: number, lon: number, zoom: number): string {
  const held = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v));
  return JSON.stringify({lat: held(lat, -LAT_MAX, LAT_MAX), lon: wrapLon(lon), zoom: held(zoom, ZOOM_MIN, ZOOM_MAX)});
}

/** The main city of a time zone at ZONE_ZOOM, null for a zone the table lacks. */
export function zoneView(zone: string | null | undefined, table: ZoneTable = TABLE): View | null {
  const place = zone && Object.prototype.hasOwnProperty.call(table, zone) ? table[zone] : null;
  return place && finite(place[0]) && finite(place[1]) ? {center: [place[0], place[1]], zoom: ZONE_ZOOM} : null;
}

/** The first view: the kept one, else the zone's city, else the world. */
export function startView(kept: View | null, zone: string | null | undefined, table: ZoneTable = TABLE): View {
  return kept ?? zoneView(zone, table) ?? {center: [...WORLD.center], zoom: WORLD.zoom};
}

/** The browser's IANA time zone ("" when it gives none). */
export function browserZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
}

/** The view kept in this browser, null when none or the storage is blocked (the access itself can throw). */
export function keptView(): View | null {
  try { return parseKept(localStorage.getItem(VIEW_KEY)); } catch { return null; }
}

/** A new place map's first view, read at each construction. */
export function firstView(): View {
  return startView(keptView(), browserZone());
}

/** A move of Leaflet 1.9.4 still running: its pan animation, its zoom animation, a drag under the pointer. Each flag is
 *  cleared before that move's own `moveend` (PosAnimation `_complete`, `_onZoomTransitionEnd`, Draggable
 *  `finishDrag`); a drag's inertia is a pan animation. */
export function stillMoving(map: object): boolean {
  const m = map as {_panAnim?: {_inProgress?: boolean}; _animatingZoom?: boolean; dragging?: {moving?: () => boolean}};
  return !!(m._panAnim?._inProgress || m._animatingZoom || m.dragging?.moving?.());
}

/** Keeps the map's view at the end of every move (a user's and a programmatic one: an edit's fit, the layer's
 *  country), written at once: no timer that a reload would lose. Only a `moveend` after a `movestart` is a move:
 *  invalidateSize's pan (the map's size settling) fires none, so a settle keeps nothing (it would creep a pixel per
 *  load where the size changes by an odd number). A `moveend` while a move still runs (a resize inside an animated
 *  pan, a zoom's animation or a drag: `stillMoving`) neither writes nor ends the move, so the move's own end is kept.
 *  Nothing after the map's `unload` (Leaflet's debounced moveend of a resize comes after remove()), and a `getCenter`
 *  that throws (a map whose panes are gone) throws nothing out of the handler. */
export function keepView(map: Pick<L.Map, "on" | "getCenter" | "getZoom">) {
  let moving = false;
  let gone = false;
  map.on("movestart", () => { moving = true; });
  map.on("unload", () => { gone = true; });
  map.on("moveend", () => {
    if (!moving || gone || stillMoving(map)) return;
    moving = false;
    try {
      const c = map.getCenter();
      localStorage.setItem(VIEW_KEY, keptText(c.lat, c.lng, map.getZoom()));
    } catch { /* not kept */ }
  });
}
