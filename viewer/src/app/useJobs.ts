// The list of the user's jobs: listed once (api.jobs), then kept up to date by
// the event stream (subscribe, applyEvent), with whether a worker runs. jobProgress() reads a job's
// state as one step, one bar and one label, for the cards of the searches.
// (Named useJobs.ts, not jobs.ts: on Windows "./Jobs" would resolve to jobs.ts.)

import { useCallback, useEffect, useRef, useState } from "preact/hooks";
import { api, subscribe, type Job, type JobEvent } from "./api";
import { beingSaved, FINISHED } from "./jobStatus";
import { errorText, t } from "../i18n";

export interface Bar {
  bar: string;
  stage: string;
  count: number;
  total: number;
  unit: string;
  extra: Record<string, unknown>;
  done: boolean;
  step?: string;
}

export interface JobView extends Job {
  step: string;                // e.g. "Tile 3/15 · Step 3/5: evaluating anchor pairs"
  bars: Record<string, Bar>;   // "Download", "Compute"
  log: JobEvent[];             // messages seen since the page was opened
}

export { beingSaved };
const LOG_KEEP = 500;  // messages kept per job

const fresh = (job: Job): JobView => ({...job, bars: {}, log: [], step: ""});

/** A job event applied to the list of jobs. */
export function applyEvent(jobs: JobView[], event: JobEvent): JobView[] {
  let found = jobs.some((j) => j.id === event.job);
  if (!found && event.kind === "status") {  // a new job (from this or another page)
    jobs = [{id: event.job, created: event.data.created || "", status: event.data.status,
             title: event.data.title || event.job, run_id: null, error: null, finished: null, bars: {}, log: [],
             step: ""},
            ...jobs];
    found = true;
  }
  return jobs.map((job) => {
    if (job.id !== event.job) return job;
    if (event.kind === "status") {
      const next = {...job, ...event.data};
      if (event.data.status === "downloading" || event.data.status === "computing") { next.bars = {}; next.step = ""; }
      return next;
    }
    if (event.kind === "progress") {
      const bar = event.data as Bar;
      const step = bar.step ?? job.step;
      return bar.bar ? {...job, step, bars: {...job.bars, [bar.bar]: bar}} : {...job, step};
    }
    return {...job, log: job.log.concat([event]).slice(-LOG_KEEP)};
  });
}

/** A new listing merged into the list: the jobs keep their progress and messages seen so far. */
function merge(current: JobView[], listed: Job[]): JobView[] {
  const known = new Map(current.map((j) => [j.id, j]));
  return listed.map((job) => {
    const view = known.get(job.id);
    return view ? {...view, ...job} : fresh(job);
  });
}

export interface JobsState {
  jobs: JobView[];
  worker: boolean;     // whether a worker runs the searches
  error: string;
  active: number;      // jobs waiting or running
  /** Lists the jobs again (e.g. after starting one, when the event stream may lag); whether it could. */
  refresh(): Promise<boolean>;
}

/** The user's jobs, kept up to date by the event stream. */
export function useJobs(): JobsState {
  const [jobs, setJobs] = useState<JobView[]>([]);
  const [worker, setWorker] = useState(true);
  const [error, setError] = useState("");

  const refresh = useCallback(() => api.jobs().then(({jobs: listed, worker: alive}) => {
    setJobs((current) => merge(current, listed));
    setWorker(alive);
    return true;
  }, (e) => { setError(e.message); return false; }), []);

  // A status event of a job the list does not hold (started in another tab) brings it without what only the
  // listing says (`own`): the list is asked for once more, at most one such listing at a time
  const known = useRef(new Set<string>());
  const asking = useRef(false);
  useEffect(() => { known.current = new Set(jobs.map((j) => j.id)); }, [jobs]);

  useEffect(() => {
    let stop = () => {};
    let closed = false;
    api.jobs().then(({jobs: listed, seq, worker: alive}) => {
      if (closed) return;
      setJobs(listed.map(fresh));
      setWorker(alive);
      stop = subscribe(seq, (event) => {
        setJobs((current) => applyEvent(current, event));
        if (event.kind === "status" && !known.current.has(event.job)) {
          known.current.add(event.job);
          if (!asking.current) {
            asking.current = true;
            refresh().finally(() => { asking.current = false; });
          }
        }
      }, setWorker);
    }, (e) => setError(e.message));
    return () => { closed = true; stop(); };
  }, []);

  const active = jobs.filter((j) => !FINISHED.includes(j.status)).length;
  return {jobs, worker, error, active, refresh};
}

export interface JobProgress {
  state: "running" | "waiting" | "done" | "failed" | "cancelled";  // the kit's StatusChip
  label: string;           // the status in words
  step: string;            // the current step ("Step 3/5: evaluating anchor pairs", "Tile 2/4 · ..."), or ""
  fraction: number | null; // 0..1 of the whole job; null while unknown
  finished: boolean;
}

/** The line under a waiting search's name on its card (Home's stateOf): a ready one held for memory says why (its
 *  note, jobs.Jobs.hold; a code this catalogue lacks reads as any ready one), a ready one "data ready, waiting to
 *  compute", a queued one "waiting in the queue". */
export function waitingLine(job: Job): string {
  if (job.status !== "ready") return t("ui.card.queued");
  const ready = t("ui.jobs.ready");
  return job.held ? errorText(job.held, ready) : ready;
}

const share = (bar: Bar | undefined) => !bar ? 0 : bar.total ? Math.min(1, bar.count / bar.total) : bar.done ? 1 : 0;

/** A job's progress as one step, one bar and one label: the download (its bar), then the computing
 *  (its tiles and the five steps of each, the current step by its bar). The estimate of the lines before
 *  the pairs (search.py: "Step 3/5: estimating the lines" of one grid, "Estimate, tile 2/9 · Step 2/5: ..."
 *  of a tiled area, steps 2 and 3 of each tile) is a phase of its own: its bar runs from 0 to 1 over its
 *  tiles, then the search's own steps start theirs. */
export function jobProgress(job: JobView): JobProgress {
  const finished = FINISHED.includes(job.status);
  const state = job.status === "done" || job.status === "failed" || job.status === "cancelled" ? job.status
    : job.status === "downloading" || job.status === "computing" ? "running" : "waiting";
  let fraction: number | null = null;
  if (job.status === "done") fraction = 1;
  else if (job.status === "downloading") {
    const bar = job.bars.Download;
    fraction = bar && bar.total ? share(bar) : null;
  } else if (job.status === "computing") {
    const estimate = /^Estimate, tile (\d+)\/(\d+) · Step (\d+)\/|^Step \d+\/\d+: estimating the lines$/.exec(job.step);
    const tile = /Tile (\d+)\/(\d+)/.exec(job.step);
    const step = /Step (\d+)\/(\d+)/.exec(job.step);
    if (estimate) {
      const [t, tiles] = estimate[1] ? [Number(estimate[1]), Number(estimate[2])] : [1, 1];
      const part = estimate[1] ? Math.max(0, Math.min(1, Number(estimate[3]) - 2)) : 0;  // a tile's step 2, 3
      fraction = Math.min(1, ((t - 1) + (part + share(job.bars.Compute)) / (estimate[1] ? 2 : 1)) / tiles);
    } else if (step) {
      const [n, steps] = [Number(step[1]), Number(step[2])];
      const [t, tiles] = tile ? [Number(tile[1]), Number(tile[2])] : [1, 1];
      fraction = Math.min(1, ((t - 1) + (n - 1 + share(job.bars.Compute)) / steps) / tiles);
    }
  } else if (job.status === "ready") fraction = 0;
  // the status of the job in words: ui.jobs.<status>
  return {state, label: t(`ui.jobs.${job.status}`), step: finished ? "" : job.step, fraction, finished};
}
