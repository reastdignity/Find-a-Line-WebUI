import type { GeoJSON } from "geojson";
import type { Favourite, FavouriteFolder } from "../favourites";
import { detailMessage, errorText, type ErrorInfo } from "../i18n";
import type { Credit } from "../types";

// Requests to the local server (web.py). Changing requests carry the session token
// of the page, which a foreign website cannot read or set.

export interface Field {
  name: string;
  type: "number" | "integer" | "boolean" | "text" | "choice";
  choices: string[] | null;
  default: unknown;
  help: string;
  group: string;
  optional: boolean;
  min: number | null;  // the site's limits (web.schema), null: none
  max: number | null;
  min_factor: number | null;  // group_distance: at least this many times the grid size (web.schema)
  label: string;       // a short human label (params.LABELS)
  unit: string;        // "m", "%", "°", ... or ""
  topic: string | null;  // the topic of the new form (params.TOPICS)
  choice_labels: Record<string, string> | null;  // labels of the choices (the sources: their names)
}

/** A goal of the form ("preset": params.PRESETS, web.presets): its values of the eleven GOAL_FIELDS. */
export interface Preset {
  id: string;
  label: string;
  values: Record<string, unknown> | null;  // null: "custom", the values stay as they are
  available: boolean;                      // false: a value is outside the user's bounds
  reason: string | null;
}

/** A saved rig of the user (/api/rigs): its name and the seven values of params.RIG_FIELDS. */
export interface SavedRig { id: number; name: string; values: Record<string, number> }

/** /api/schema: the fields, the form's topics and the presets. */
export interface Schema {
  fields: Field[];
  topics: Record<string, string>;
  presets: Preset[];
}

/** One quota of /api/usage: what is used (null: not counted) and the quota (null: none). */
export interface UsageItem { used: number | null; limit: number | null }
export interface Usage {
  limited: boolean;
  hours: number;
  /** mpx: millions of pixels (km² / resolution², so km² at 1 m), the quota of the area searched. */
  usage: Record<"mpx" | "km2" | "download_mb" | "nominatim" | "jobs_day" | "jobs_active" | "runs_gb", UsageItem>;
  /** The limits of one search (null each: none). */
  search?: {area_km2: number | null; radius_m: number | null; max_length_m: number | null; bbox_km: number | null;
            /** Millions of cells of the box around an area (absent from an older server). */
            box_mpx?: number | null};
  /** The area of the user's finished searches (absent from an older server). */
  area?: AreaUsage;
  /** The account's country (ISO 3166-1 alpha-2, lower case; from the browser's time zone), null when not known or locally. */
  country?: string | null;
}

/** /api/usage `area`: the km² and the number of all the user's finished searches with an area, and the
 *  [finished (ISO, UTC), km²] of those finished in the last 30 days, oldest first. */
export interface AreaUsage {
  total_km2: number;
  searches: number;
  recent: [string, number][];
}

export interface Estimate {
  messages: ([string, string] | [string, string, ErrorInfo])[];  // [kind, text, its code (jobs._message)]
  /** Always empty, and not read here: sent for a page loaded before 2026-12-02, whose bundle spreads it (jobs.py). */
  reasons?: string[];
  download_mb: number;   // whole MB
  at_least: boolean;     // download_mb is a lower bound (search.Estimate.at_least): "at least", not "about"
  work_gb: number;
  /** The form shows work_gb: it passes the command line's bound (search.CONFIRM_DISK_GB) and the app is no public site. */
  disk_shown: boolean;
  source: string;
  tiles: number;
  resolution: number;
  km2: number | null;
  area: GeoJSON;     // the area that will be searched
}

export interface Job {
  id: string;
  created: string;
  status: "queued" | "downloading" | "ready" | "computing" | "done" | "failed" | "cancelled";
  title: string;
  run_id: string | null;
  error: string | null;
  error_info?: ErrorInfo | null;  // the code of the error (jobs.sqlite error_info): its text in the page's language
  held?: ErrorInfo | null;  // a ready job held for memory (jobs.Jobs.hold): its note; null once it computes
  finished: string | null;
  user_id?: number | null;  // the owner (an administrator sees every job)
  removed_at?: string | null;  // removed by its owner (jobs.sqlite removed_at): only an administrator's list has it
  run_gone?: boolean;  // finished, but its run is gone (deleted): only an administrator's list has it (Jobs.all)
  own?: boolean;       // the user may edit, run again and remove it (web.py owns); unknown for a job of an event
}

export interface JobEvent {
  seq: number;
  job: string;
  kind: "status" | "info" | "warning" | "progress";
  data: any;
}

export interface RunListed {
  id: string;
  name: string;
  created: string;
  description: string;
  summary: {lines: number; spots: number};
  has_map: boolean;
  shared: boolean;   // has a share link (the public site)
  own: boolean;      // the user's own run (else a demo run of someone else)
  demo: boolean;     // a demo run: its map is open to everyone (the public site)
  bytes: number | null;  // its size as stored (run.json's store.bytes: its store's two files); null: saved without it
}

/** The admin tab (the public site): users, every run, the server. */
export interface AdminUser {
  id: number; provider: string; subject: string; name: string; status: "pending" | "approved" | "blocked";
  admin: boolean; unlimited: boolean; created: string | null; last_login: string | null; sessions: number;
}
export interface AdminRun {
  run_id: string; user_id: number | null; visibility: "private" | "demo"; bytes: number; created: string;
  shared: boolean; name: string | null; has_map: boolean;
}
/** A problem report as the admin page lists it (web.py /api/admin/reports). */
export interface AdminReport {
  id: number; user_id: number | null; user_name: string | null; created: string; category: string; text: string;
  status: "open" | "done"; run_name: string | null;
  context: {page?: string; ui?: string; run?: string; line?: string; viewport?: string; user_agent?: string};
}
export interface AdminStatus {
  workers: {id: string; pid: number; host: string; started: string}[];
  free_gb: number; free_gb_min: number | null; queue: number; queue_max: number | null;
}

export interface OsmRegion { id: string; name: string; depth: number; downloaded: boolean }
export interface OsmExtract { id: string; mb: number; data: string | null; checked: string | null }
export interface OsmState { regions: OsmRegion[]; extracts: OsmExtract[] }

/** A length band of a country's highline layer (cube.json's "bands", countcube.py / country.py). */
export interface CountryBand { name: string; lengths: [number, number]; resolution: number; model: string;
                               slope_threshold: number; core_m: number; layer: boolean; tiles: number; done: number;
                               seconds: number; params: Record<string, unknown> }
/** How a dimension of the cube is binned and filtered (countcube.KINDS): a floor passes at or above its edge, a
 *  "below" under it, an "at_most" at most it (its bins (e_k-1, e_k], one more than its edges). */
export type DimensionKind = "floor" | "below" | "at_most";
/** The lines (or spots) across the borders of a cube (cube.json's totals.border): owned (the first anchor by
 *  (lon, lat) in the country) and partner (beyond it, counted from this country's data). */
export interface BorderTotals { owned: number; partner: number }
/** /api/countries: a country's counter cube v2 (cube.json without "config" and "origin"; countcube.build): cells of
 *  `cell_deg` degrees (30″) on one global lattice, `edges` of the length and of every dimension of `kinds`,
 *  `neighbours` the cube ids of its partner indices 1-6, `profile` the layer profile's hash (R7: absent before it),
 *  `neighbours_sha256` the sha256 of the neighbours' territories its border tiles were counted with
 *  (neighbours.geojson; null for a study area, absent in cubes built before the territories);
 *  `study`: a study area, a box of a country (cubes built before 2026-11-05 have no such field: none was one). */
export interface CountryCube { id: string; name: string; crs: string; study?: boolean; version?: number; cell_deg: number;
                               levels: number[]; clusters_per_cell?: number; bounds_wgs84: [number, number, number, number];
                               edges: Record<string, number[]>; kinds: Record<string, DimensionKind>;
                               neighbours?: string[]; profile?: string | null; neighbours_sha256?: string | null;
                               bands: CountryBand[]; dsm: boolean; water: boolean; partial: boolean;
                               totals: {lines: number; spots: number; border?: {lines: BorderTotals; spots: BorderTotals}};
                               built: string; credits: Credit[]; notes: string[] }
/** A part of a cell to draw and divide its count by: the km² and that part, polygons of rings of [lat, lon]. */
export interface CutCell { km2: number; shape: number[][][][] }
/** /api/countries/<id>/cells: the rows with a count, each [i, j, count, lat, lon of SW, SE, NE, NW, side] (side 0 the
 *  country's own lines, 1-7 the partner index of its partner lines: a cell the border cuts may have two rows); `cut`
 *  the parts: "i,j" a side-0 row's part inside the outline, "i,j,out" a partner row's part beyond it (a row without
 *  its key is its whole cell). */
export interface CountryCells { level: number; cell_deg: number; total: number; max: number; cells: number[][];
                                cut: Record<string, CutCell> }
/** /api/countries/<id>/histogram: the counts in view per bin of each dimension, each dimension under every other
 *  filter but its own (length: the 9 bins of edges.length; the others: their bins, then unknown: binsOf), with both
 *  modes' totals and the lines' border split (interior, owned, partner). */
export interface CountryHistogram { level: number; cell_deg: number; total: number; length: number[];
                                    totals?: {lines: number; spots: number};
                                    border?: {interior: number; owned: number; partner: number} }
/** The bins of one dimension of a histogram (absent: none). */
export function binsOf(h: CountryHistogram, dimension: string): number[] {
  const value = (h as unknown as Record<string, unknown>)[dimension];
  return Array.isArray(value) ? value as number[] : [];
}
/** /api/countries/<id>/outline: the country's outline in WGS84 (a Polygon or MultiPolygon), simplified by `tolerance`. */
export interface CountryOutline { tolerance: number; area_km2: number; geometry: GeoJSON }

/** A match of the place box (/api/place, osm.places): bbox [S, W, N, E] or null for a point; a match of the two area
 *  pickers ("areas": true, osm.areas) also has Nominatim's addresstype ("" when not given), OSM type and id. */
export interface Place {
  name: string; lat: number; lon: number; bbox: [number, number, number, number] | null; type: string;
  addresstype?: string; osm_type?: string; osm_id?: number;
}

export interface SearchRequest {
  params: Record<string, unknown>;
  geometry: GeoJSON | null;
}

const token = document.querySelector<HTMLMetaElement>("meta[name=findaline-token]")?.content || "";
/** Whether this page can send changes: it has the token (the app's page; a run's map.html has none, and the
 *  server refuses a change without it). */
export const canChange = token !== "";

/** The signed-in user of the public site (web.py, accounts.User.public, with `layer`: may they open the highline
 *  layer), or {local: true}. */
export interface PageUser { local?: boolean; name?: string; provider?: string; status?: string; admin?: boolean;
                            layer?: boolean }
export const user: PageUser = JSON.parse(
  document.querySelector<HTMLMetaElement>("meta[name=findaline-user]")?.content || "{\"local\": true}");

/** An error answer of the server, with its HTTP status (429: a rate, 503: no worker, ...); a coded one
 *  (web.py error_detail: {message, code, params}) has its text in the page's language and its code. */
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly info: ErrorInfo | null = null) { super(message); }

  /** The error of an answer's detail: a text, or {message, code, params[, key]} (i18n.ts detailMessage); `info`
   *  keeps the reading the server chose (`key`), so a place that words the error again from it takes the same one. */
  static of(detail: unknown, status: number, fallback: string): ApiError {
    const coded = detail as {code?: unknown; params?: Record<string, unknown>; key?: unknown} | null;
    const info: ErrorInfo | null = coded && typeof coded === "object" && typeof coded.code === "string"
      ? {code: coded.code, params: coded.params || {}, ...(typeof coded.key === "string" ? {key: coded.key} : {})} : null;
    return new ApiError(detailMessage(detail, fallback), status, info);
  }
}

/** The text of a job's error: its code's in the page's language, else the stored text. */
export function jobError(job: Pick<Job, "error" | "error_info">): string | null {
  return job.error_info ? errorText(job.error_info, job.error || undefined) : job.error;
}

async function call<T>(method: string, url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const init: RequestInit = {method, headers: {"X-Findaline-Token": token}, signal};
  if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const response = await fetch(url, init);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw ApiError.of(data.detail, response.status, response.statusText);
  return data as T;
}

export const api = {
  schema: () => call<Schema>("GET", "/api/schema"),
  usage: () => call<Usage>("GET", "/api/usage"),
  /** The browser's IANA time zone: the server keeps the account's country from it (the public site). */
  timeZone: (time_zone: string) => call<{country: string | null}>("POST", "/api/me/time-zone", {time_zone}),
  /** `signal` aborts the request: the server forgets its waiting task (a newer one replaces it). */
  estimate: (request: SearchRequest, signal?: AbortSignal) => call<Estimate>("POST", "/api/estimate", request, signal),
  /** The places of a name (the place box), or with `areas` only its areas (the two pickers: osm.areas). */
  places: (q: string, areas = false) => call<{places: Place[]}>("POST", "/api/place", areas ? {q, areas} : {q}),
  start: (request: SearchRequest) => call<{id: string}>("POST", "/api/jobs", request),
  jobs: () => call<{jobs: Job[]; seq: number; worker: boolean}>("GET", "/api/jobs"),
  jobEvents: (id: string) => call<{events: JobEvent[]}>("GET", `/api/jobs/${encodeURIComponent(id)}/events`),
  cancel: (id: string) => call<{ok: boolean}>("DELETE", `/api/jobs/${encodeURIComponent(id)}`),
  job: (id: string) => call<Job & {request: SearchRequest & {osm?: unknown}}>("GET", `/api/jobs/${encodeURIComponent(id)}`),
  again: (id: string) => call<{id: string}>("POST", `/api/jobs/${encodeURIComponent(id)}/again`),
  /** A cancelled job off its owner's list (not `cancel`'s DELETE). */
  removeJob: (id: string) => call<{ok: boolean}>("POST", `/api/jobs/${encodeURIComponent(id)}/remove`),
  runs: () => call<{runs: RunListed[]; public: boolean}>("GET", "/api/runs"),
  share: (id: string) => call<{url: string}>("POST", `/api/runs/${encodeURIComponent(id)}/share`),
  unshare: (id: string) => call<{ok: boolean}>("DELETE", `/api/runs/${encodeURIComponent(id)}/share`),
  /** A run's lines made as a file by the worker (web.py export_run): the address that sends it once. */
  exportRun: (id: string, format: "csv" | "geojson") =>
    call<{url: string}>("POST", `/api/runs/${encodeURIComponent(id)}/export`, {format}),
  deleteRun: (id: string) => call<{ok: boolean}>("DELETE", `/api/runs/${encodeURIComponent(id)}`),
  /** A run's new name (the public site, its owner: web.py rename_run); the answer's `name` is the name as stored
   *  (NFC, runs of spaces one, trimmed), which the page shows. 400: the name refused, 409: the run's files in use. */
  renameRun: (id: string, name: string) => call<{ok: boolean; name: string}>("POST", `/api/runs/${encodeURIComponent(id)}`, {name}),
  report: (body: {category: string; text: string; context: object}) =>
    call<{id: number}>("POST", "/api/reports", body),
  adminReports: () => call<{reports: AdminReport[]}>("GET", "/api/admin/reports"),
  adminReportStatus: (id: number, status: "open" | "done") =>
    call<{ok: boolean}>("POST", `/api/admin/reports/${id}`, {status}),
  adminDeleteReport: (id: number) => call<{ok: boolean}>("DELETE", `/api/admin/reports/${id}`),
  favourites: () => call<{favourites: Favourite[]; folders: FavouriteFolder[]}>("GET", "/api/favourites"),
  moveFavourite: (run: string, line: string, folder: number | null) =>
    call<{ok: boolean}>("POST", `/api/runs/${encodeURIComponent(run)}/favourites/folder`, {line, folder}),
  addFolder: (name: string, parent: number | null) => call<{id: number}>("POST", "/api/favourites/folders", {name, parent}),
  changeFolder: (id: number, change: {name?: string; parent?: number | null}) =>
    call<{ok: boolean}>("POST", `/api/favourites/folders/${id}`, change),
  deleteFolder: (id: number) => call<{folders: number; favourites: number}>("DELETE", `/api/favourites/folders/${id}`),
  unfavourite: (run: string, line: string) =>
    call<{ok: boolean}>("POST", `/api/runs/${encodeURIComponent(run)}/favourites`, {line, favourite: false}),
  /** The user's saved rigs (the Basic form's "Rigged as") and how many one may keep. */
  rigs: () => call<{rigs: SavedRig[]; max: number}>("GET", "/api/rigs"),
  addRig: (name: string, values: Record<string, number>) => call<{id: number}>("POST", "/api/rigs", {name, values}),
  changeRig: (id: number, change: {name?: string; values?: Record<string, number>}) =>
    call<{ok: boolean}>("POST", `/api/rigs/${id}`, change),
  deleteRig: (id: number) => call<{ok: boolean}>("DELETE", `/api/rigs/${id}`),
  osm: (lat: number, lon: number) => call<OsmState>("GET", `/api/osm?lat=${lat}&lon=${lon}`),
  osmJob: (action: "download" | "update", region: string) =>
    call<{id: string}>("POST", "/api/osm", {action, region}),
  logout: () => call<unknown>("POST", "/logout"),
  adminStatus: () => call<AdminStatus>("GET", "/api/admin/status"),
  adminUsers: () => call<{users: AdminUser[]}>("GET", "/api/admin/users"),
  adminSetUser: (id: number, change: {status?: string; unlimited?: boolean}) =>
    call<{ok: boolean}>("POST", `/api/admin/users/${id}`, change),
  adminRevoke: (id: number) => call<{ok: boolean}>("POST", `/api/admin/users/${id}/revoke`),
  adminRuns: () => call<{runs: AdminRun[]}>("GET", "/api/admin/runs"),
  /** The highline layer (where the page's user has `layer`): the countries with a cube, their cells, a cell's search. */
  countries: () => call<{countries: CountryCube[]}>("GET", "/api/countries"),
  countryCells: (id: string, query: Record<string, string>, signal?: AbortSignal) =>
    call<CountryCells>("GET", `/api/countries/${encodeURIComponent(id)}/cells?${new URLSearchParams(query)}`, undefined, signal),
  countryHistogram: (id: string, query: Record<string, string>, signal?: AbortSignal) =>
    call<CountryHistogram>("GET", `/api/countries/${encodeURIComponent(id)}/histogram?${new URLSearchParams(query)}`, undefined, signal),
  countryOutline: (id: string, signal?: AbortSignal) =>
    call<CountryOutline>("GET", `/api/countries/${encodeURIComponent(id)}/outline`, undefined, signal),
  countryRequest: (id: string, band: string, level: number, i: number, j: number) =>
    call<SearchRequest>("GET", `/api/countries/${encodeURIComponent(id)}/request?` +
                               new URLSearchParams({band, level: String(level), i: String(i), j: String(j)})),
  setDemo: (id: string, demo: boolean) => call<{ok: boolean}>("POST", `/api/runs/${encodeURIComponent(id)}/demo`, {demo}),  // answered with the sign-in page
};

/** Events of all jobs after `since` (Server-Sent Events, reconnected by the browser), and whether
 *  a worker runs (sent when the stream starts and when it changes). */
export function subscribe(since: number, onEvent: (event: JobEvent) => void,
                          onWorker: (alive: boolean) => void): () => void {
  const source = new EventSource(`/api/events?since=${since}`);
  source.onmessage = (message) => {
    const event = JSON.parse(message.data);
    if (event.kind === "worker") onWorker(event.data.alive);
    else onEvent(event);
  };
  return () => source.close();
}
