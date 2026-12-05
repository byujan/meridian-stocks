/**
 * Research and portfolio runs, kept outside any page so they survive navigation.
 *
 * The backend runs each one as a background job; this store follows its event stream and keeps every
 * event, so a page can unmount and remount and still show full progress. After a reload, `syncRuns`
 * reattaches to runs the server still has going.
 */
import { useSyncExternalStore } from "react";
import { getJSON, streamEvents, type RunEvent, type RunSummary } from "./api";
import { notifyMemosChanged } from "./hooks/useDocumentTitle";

export interface RunState {
  id: string;
  kind: RunSummary["kind"];
  params: RunSummary["params"];
  events: RunEvent[];
  status: "running" | "done" | "error";
  /** When the run started (ms since epoch), so elapsed time survives remounts. */
  startedAt: number;
  /** Set when the stream itself failed (network, 4xx), as opposed to an error event from the run. */
  error?: string;
}

let runs: RunState[] = [];
const listeners = new Set<() => void>();
const controllers = new Map<string, AbortController>();

function emit() { listeners.forEach((l) => l()); }
function patch(id: string, fn: (r: RunState) => RunState) {
  runs = runs.map((r) => (r.id === id ? fn(r) : r));
  emit();
}

const isTerminal = (kind: RunState["kind"], ev: RunEvent) =>
  kind === "research" ? ev.type === "memo" || ev.type === "error" : ev.type === "portfolio_summary";

/** Follow a run's stream until it ends; reconnect from the last event if the connection drops. */
async function follow(id: string, first?: Promise<void>) {
  const ctrl = new AbortController();
  controllers.set(id, ctrl);
  const onEvent = (ev: RunEvent) => patch(id, (r) => ({ ...r, events: [...r.events, ev] }));
  let attempts = 0;
  for (;;) {
    try {
      if (first) { await first; first = undefined; }
      else {
        const after = runs.find((r) => r.id === id)?.events.length ?? 0;
        await streamEvents<RunEvent>(`/api/runs/${id}/events?after=${after}`, undefined, onEvent, ctrl.signal);
      }
      break; // the server closes the stream when the run finishes
    } catch (err) {
      if (ctrl.signal.aborted) return;
      const msg = err instanceof Error ? err.message : String(err);
      if (++attempts > 3 || /not found/i.test(msg)) { patch(id, (r) => ({ ...r, status: "error", error: msg })); return; }
      await new Promise((ok) => setTimeout(ok, 1000 * attempts));
    }
  }
  controllers.delete(id);
  patch(id, (r) => {
    const last = r.events[r.events.length - 1];
    const ok = last && isTerminal(r.kind, last) && last.type !== "error";
    return { ...r, status: ok ? "done" : "error" };
  });
  notifyMemosChanged();
}

/** Start a run. Resolves with its id once the server accepts it; rejects with the server's message if it doesn't. */
export function startRun(kind: RunState["kind"], path: string, body: Record<string, unknown>, params: RunState["params"]): Promise<string> {
  return new Promise((resolve, reject) => {
    let id = "";
    const buffered: RunEvent[] = [];
    // `first` is assigned before onResponse can fire (fetch always resolves asynchronously).
    const first: Promise<void> = streamEvents<RunEvent>(path, body, (ev) => {
      if (id) patch(id, (r) => ({ ...r, events: [...r.events, ev] }));
      else buffered.push(ev);
    }, undefined, (res) => {
      id = res.headers.get("X-Run-Id") ?? `local-${Date.now()}`;
      runs = [{ id, kind, params, events: buffered, status: "running", startedAt: Date.now() }, ...runs];
      emit();
      resolve(id);
      void follow(id, first); // from here on `follow` owns the stream and reconnects if it drops
    });
    first.catch((err) => { if (!id) reject(err); });
  });
}

/** After a page load, pick up runs the server is still working on. */
export async function syncRuns() {
  let list: RunSummary[];
  try { list = await getJSON<RunSummary[]>("/api/runs"); } catch { return; }
  for (const s of list) {
    if (s.status !== "running" || runs.some((r) => r.id === s.id) || (s.kind !== "research" && s.kind !== "portfolio")) continue;
    runs = [...runs, { id: s.id, kind: s.kind, params: s.params, events: [], status: "running", startedAt: Date.parse(s.created_at) || Date.now() }];
    emit();
    void follow(s.id);
  }
}

/** Forget a finished run, e.g. after its memo has been opened. */
export function dismissRun(id: string) {
  runs = runs.filter((r) => r.id !== id || r.status === "running");
  emit();
}

/** Stop following everything (sign-out). The server-side runs are unaffected. */
export function clearRuns() {
  controllers.forEach((c) => c.abort());
  controllers.clear();
  runs = [];
  emit();
}

const STAGE_LABEL: Record<string, string> = {
  gather: "Gathering data", sentiment: "Scoring news", analysts: "Analyst reviews",
  "analyst:news": "Analyst reviews", "analyst:fundamentals": "Analyst reviews", "analyst:strategy": "Analyst reviews",
  lead: "Lead analyst", "lead:tool": "Lead analyst", verifier: "Fact check",
};
export const stageLabel = (step?: string) => (step && STAGE_LABEL[step]) || "Working";

/** The latest stage each ticker has reached, from a run's step events. */
export function stagesByTicker(events: RunEvent[]): Record<string, string> {
  const out: Record<string, string> = {};
  for (const ev of events) if (ev.type === "step" && ev.ticker) out[ev.ticker] = stageLabel(ev.step);
  return out;
}

function subscribe(l: () => void) { listeners.add(l); return () => { listeners.delete(l); }; }
export function useRuns(): RunState[] { return useSyncExternalStore(subscribe, () => runs); }
