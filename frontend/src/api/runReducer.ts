/**
 * Pure state machine for a run, fed by SSE events and snapshots.
 *
 * Why a reducer: the stream can reconnect and replay, and a page refresh
 * restores from a snapshot. Events carry increasing ids, so anything with
 * id <= lastId is ignored: duplicates are harmless. Being pure, it is unit
 * tested without a browser or server.
 */
import type { Counters, Pause, QA, RunEvent, RunStatus, Snapshot } from "./types";

type Connection = "connecting" | "open" | "reconnecting" | "closed";

export interface LogEntry {
  id: string;
  ts?: string;
  kind: "step" | "progress" | "pause" | "answer" | "error" | "done";
  text: string;
  node?: string;
}

export interface RunState {
  status: RunStatus | "loading";
  lastId: number;
  log: LogEntry[];
  active: string[];
  done: string[];
  travelled: string[]; // "source->target"
  visits: Record<string, number>;
  counters: Counters;
  pause: Pause | null;
  answered: QA[];
  error: string | null;
  connection: Connection;
  lastNode: string | null;
}

const emptyCounters: Counters = {
  fetched: 0,
  unique: 0,
  relevant: 0,
  batches_done: 0,
  batches_total: 0,
};

export const initialRunState: RunState = {
  status: "loading",
  lastId: 0,
  log: [],
  active: [],
  done: [],
  travelled: [],
  visits: {},
  counters: emptyCounters,
  pause: null,
  answered: [],
  error: null,
  connection: "connecting",
  lastNode: null,
};

export type RunAction =
  | { type: "event"; event: RunEvent }
  | { type: "snapshot"; snapshot: Snapshot }
  | { type: "answered"; qa: QA[] }
  | { type: "resumed" }
  | { type: "connection"; connection: Connection };

const uniq = (xs: string[]) => Array.from(new Set(xs));

function edge(from: string | null, to: string): string[] {
  return from && from !== to ? [`${from}->${to}`] : [];
}

function applyEvent(s: RunState, e: RunEvent): RunState {
  if (e.id <= s.lastId) return s; // duplicate from a replay
  const next: RunState = { ...s, lastId: e.id };
  switch (e.type) {
    case "node_start": {
      const visits = { ...s.visits, [e.node]: (s.visits[e.node] ?? 0) + 1 };
      return {
        ...next,
        status: "running",
        active: uniq([...s.active, e.node]),
        visits,
        travelled: uniq([...s.travelled, ...edge(s.lastNode, e.node)]),
        lastNode: e.node === "analyze_batch" ? s.lastNode : e.node,
      };
    }
    case "node_end": {
      const active = s.active.filter((n) => n !== e.node || e.node === "analyze_batch");
      const stillBatching =
        e.node === "analyze_batch" && s.counters.batches_done + 1 < s.counters.batches_total;
      return {
        ...next,
        active: stillBatching ? active : active.filter((n) => n !== e.node),
        done: e.paused ? s.done : uniq([...s.done, e.node]),
        lastNode: e.node,
        // A paused node's end is announced by the interrupt entry instead.
        log: e.paused
          ? s.log
          : [...s.log, { id: `e${e.id}`, ts: e.ts, kind: "step", text: e.label, node: e.node }],
      };
    }
    case "progress":
      // Run status is a plain step list: only failed searches are surfaced from progress.
      return e.error
        ? { ...next, log: [...s.log, { id: `e${e.id}`, ts: e.ts, kind: "error", text: e.message }] }
        : next;
    case "counters": {
      const { fetched, unique, relevant, batches_done, batches_total } = e;
      return { ...next, counters: { fetched, unique, relevant, batches_done, batches_total } };
    }
    case "interrupt":
      return {
        ...next,
        status: "paused",
        pause: e.pause,
        active: [],
        log: [
          ...s.log,
          {
            id: `e${e.id}`,
            ts: e.ts,
            kind: "pause",
            text:
              e.pause.type === "clarify"
                ? "Need a quick clarification"
                : "Waiting for you to approve the search plan",
          },
        ],
      };
    case "brief_ready":
      return {
        ...next,
        log: [
          ...s.log,
          { id: `e${e.id}`, ts: e.ts, kind: "done", text: `Brief ready: outlook ${e.outlook}` },
        ],
      };
    case "done":
      return { ...next, status: "done", active: [], pause: null };
    case "error":
      return {
        ...next,
        status: "error",
        active: [],
        error: e.message,
        log: [...s.log, { id: `e${e.id}`, ts: e.ts, kind: "error", text: e.message }],
      };
  }
}

export function runReducer(s: RunState, a: RunAction): RunState {
  switch (a.type) {
    case "event":
      return applyEvent(s, a.event);
    case "snapshot": {
      const snap = a.snapshot;
      const done = uniq([...s.done, ...snap.visited]);
      const travelled = s.travelled.length
        ? s.travelled
        : snap.visited.slice(1).map((n, i) => `${snap.visited[i]}->${n}`);
      return {
        ...s,
        status: snap.status,
        pause: snap.interrupt,
        counters: snap.counters,
        error: snap.error,
        done,
        travelled,
        answered: snap.clarifications,
        active: snap.status === "running" ? s.active : [],
      };
    }
    case "answered":
      return {
        ...s,
        answered: [...s.answered, ...a.qa],
        log: [
          ...s.log,
          ...a.qa.map((q, i) => ({
            id: `qa${s.answered.length + i}`,
            kind: "answer" as const,
            text: `${q.question} → ${q.answer || "(skipped: use best guess)"}`,
          })),
        ],
      };
    case "resumed":
      return { ...s, status: "running", pause: null, error: null };
    case "connection":
      return { ...s, connection: a.connection };
  }
}
