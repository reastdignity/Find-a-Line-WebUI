// The place map's moves for the search panel's two area pickers (map-start, Part B; docs/code-map/viewer.md): a fit
// to a picked match's box, to a typed box or to the estimate's outline, and the signal of the user's own moves, which
// drops a move still waiting for an estimate (useSearch's fit-once rule). Every move is Leaflet's fit, as "Go to a
// place" moves (the user's P7 b: no fly), up to zoom 15, with the mock-up's room around it (24 px on the desktop, 12 px
// on a phone). A fit asked while Leaflet animates a zoom (whose setView then returns without moving) waits for that
// animation's end, unless the user moves the map meanwhile (watchUserMoves' signals drop it: the user's own move wins).
// They take the Leaflet map (PlaceMap's `map`), so the search code calls no `L` itself; PlaceMap.ts is the start view's
// and the drawing's.

import type { GeoJSON } from "geojson";
import L from "leaflet";
import { DESKTOP } from "../ui/components";

export const FIT_MAX_ZOOM = 15;  // as "Go to a place" (PlaceBox)
/** px around a fitted box, clear of the map's frame: the mock-up's 24 on the desktop, 12 on a phone (NewSearch's not
 *  wide). */
export const fitPadding = () => typeof matchMedia === "function" && !matchMedia(DESKTOP).matches ? 12 : 24;

/** The fit of each map waiting for its zoom animation's end (one: a newer fit replaces it). */
const waiting = new WeakMap<L.Map, () => void>();

/** Drops the map's fit waiting for a zoom's end, if any: the user moved the map meanwhile. */
export function dropWaitingFit(map: L.Map) {
  const go = waiting.get(map);
  if (!go) return;
  waiting.delete(map);
  map.off("zoomend", go);
}

/** Fits the map to these bounds, now or, while a zoom animation runs (Leaflet's `_animatingZoom`: its setView would
 *  drop the move), at that animation's end, unless the user moves the map before it (dropWaitingFit). */
function fit(map: L.Map, bounds: L.LatLngBoundsExpression) {
  const now = () => map.fitBounds(bounds, {maxZoom: FIT_MAX_ZOOM, padding: [fitPadding(), fitPadding()]});
  dropWaitingFit(map);
  if (!(map as unknown as {_animatingZoom?: boolean})._animatingZoom) { now(); return; }
  const go = () => { waiting.delete(map); map.off("zoomend", go); now(); };
  waiting.set(map, go);
  map.on("zoomend", go);
}

/** Fits the map to a box S, W, N, E (degrees). */
export function fitBox(map: L.Map, s: number, w: number, n: number, e: number) {
  fit(map, [[s, w], [n, e]]);
}

/** Fits the map to an outline (the estimate's area); false when it has no extent (nothing to fit). */
export function fitArea(map: L.Map, area: GeoJSON): boolean {
  const bounds = L.geoJSON(area as any).getBounds();
  if (!bounds.isValid()) return false;
  fit(map, bounds);
  return true;
}

/** The keys that move Leaflet's map from its container (its keyboard handler: the arrows, + and -). */
const MOVE_KEYS = /^(Arrow(Up|Down|Left|Right)|\+|-|=|_)$/;

/** Calls `onMove` on each of the user's own moves of the map: a drag (Leaflet's dragstart), the wheel, the arrow, +
 *  and - keys on the map, a zoom button, a double click, a box zoom (Shift and a drag), a two-finger touch; each also
 *  drops a fit waiting for a zoom's end (dropWaitingFit). A programmatic move (a fit) fires none of them. Returns the
 *  function that stops listening. */
export function watchUserMoves(map: L.Map, moved: () => void): () => void {
  const onMove = () => { dropWaitingFit(map); moved(); };
  const box = map.getContainer();
  const wheel = () => onMove();
  const key = (e: KeyboardEvent) => { if (MOVE_KEYS.test(e.key)) onMove(); };
  const zoom = (e: MouseEvent) => { if ((e.target as Element | null)?.closest?.(".leaflet-control-zoom")) onMove(); };
  const pinch = (e: TouchEvent) => { if (e.touches.length > 1) onMove(); };
  map.on("dragstart", onMove);
  map.on("dblclick", onMove);
  map.on("boxzoomend", onMove);
  box.addEventListener("wheel", wheel, {passive: true});
  box.addEventListener("keydown", key);
  box.addEventListener("click", zoom, true);
  box.addEventListener("touchstart", pinch, {passive: true});
  return () => {
    map.off("dragstart", onMove);
    map.off("dblclick", onMove);
    map.off("boxzoomend", onMove);
    box.removeEventListener("wheel", wheel);
    box.removeEventListener("keydown", key);
    box.removeEventListener("click", zoom, true);
    box.removeEventListener("touchstart", pinch);
  };
}
