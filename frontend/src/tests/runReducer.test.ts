import { describe, expect, it } from "vitest";
import { initialRunState, runReducer, type RunState } from "../api/runReducer";
import type { RunEvent, Snapshot } from "../api/types";

const ev = (e: RunEvent) => ({ type: "event" as const, event: e });
const feed = (events: RunEvent[], start: RunState = initialRunState) =>
  events.reduce((s, e) => runReducer(s, ev(e)), start);

const STREAM: RunEvent[] = [
  { id: 1, type: "node_start", node: "intake", label: "Read request" },
  {
    id: 2,
    type: "node_end",
    node: "intake",
    label: "Read request",
    summary: "Read your request",
    duration_ms: 5,
    paused: false,
  },
  { id: 3, type: "node_start", node: "clarify", label: "Ask you" },
  { id: 4, type: "interrupt", pause: { type: "clarify", questions: ["Which kind?"], round: 1 } },
  {
    id: 5,
    type: "node_end",
    node: "clarify",
    label: "Ask you",
    summary: "Waiting",
    duration_ms: 1,
    paused: true,
  },
];

describe("runReducer", () => {
  it("tracks active, done, travelled edges and the pause", () => {
    const s = feed(STREAM);
    expect(s.status).toBe("paused");
    expect(s.pause).toEqual({ type: "clarify", questions: ["Which kind?"], round: 1 });
    expect(s.done).toEqual(["intake"]); // paused node is not "done"
    expect(s.travelled).toContain("intake->clarify");
    expect(s.visits.clarify).toBe(1);
    expect(s.log.map((l) => l.text)).toEqual(["Read request", "Need a quick clarification"]); // step names, no stats
    expect(s.lastId).toBe(5);
  });

  it("ignores duplicate events from a replayed stream", () => {
    const once = feed(STREAM);
    const twice = feed(STREAM, once);
    expect(twice).toBe(once); // identity: nothing changed
  });

  it("resumes after a reconnect from Last-Event-ID without duplicating the log", () => {
    let s = feed(STREAM);
    s = runReducer(s, { type: "resumed" });
    expect(s.status).toBe("running");
    s = feed(
      [
        ...STREAM.slice(3), // overlap replayed by the server
        { id: 6, type: "node_start", node: "intake", label: "Read request" },
        { id: 7, type: "counters", fetched: 50, unique: 48, relevant: 40, batches_done: 0, batches_total: 0 },
        { id: 8, type: "progress", message: "Fetched page 1 for 'Software Engineer': 50 results, 48 new" },
        { id: 9, type: "brief_ready", outlook: "Competitive", summary: "x" },
        { id: 10, type: "done" },
      ],
      s,
    );
    expect(s.status).toBe("done");
    expect(s.counters.relevant).toBe(40);
    expect(s.visits.intake).toBe(2); // loop clarify -> intake counted
    expect(s.log.filter((l) => l.text === "Need a quick clarification")).toHaveLength(1);
  });

  it("restores from a snapshot after refresh", () => {
    const snap = {
      thread_id: "t",
      status: "paused",
      error: null,
      raw_request: "Engineer, Texas",
      plan_approval: false,
      interrupt: { type: "clarify", questions: ["Q?"], round: 1 },
      counters: { fetched: 0, unique: 0, relevant: 0, batches_done: 0, batches_total: 0 },
      visited: ["intake"],
      clarifications: [],
      broaden_log: [],
      brief: null,
      postings: [],
      last_event_id: 4,
    } satisfies Snapshot;
    const s = runReducer(initialRunState, { type: "snapshot", snapshot: snap });
    expect(s.status).toBe("paused");
    expect(s.pause?.type).toBe("clarify");
    expect(s.done).toEqual(["intake"]);
  });

  it("records errors as recoverable state with the log kept", () => {
    const s = feed([
      ...STREAM.slice(0, 2),
      { id: 3, type: "error", message: "Search agent failed: timeout", recoverable: true },
    ]);
    expect(s.status).toBe("error");
    expect(s.error).toContain("timeout");
    expect(s.log).toHaveLength(2);
  });

  it("counts parallel batches without losing the active node early", () => {
    let s = feed([
      { id: 1, type: "counters", fetched: 0, unique: 0, relevant: 0, batches_done: 0, batches_total: 2 },
    ]);
    s = feed(
      [
        { id: 2, type: "node_start", node: "analyze_batch", label: "Extract skills" },
        { id: 3, type: "node_start", node: "analyze_batch", label: "Extract skills" },
        {
          id: 4,
          type: "node_end",
          node: "analyze_batch",
          label: "Extract skills",
          summary: "Batch 1",
          duration_ms: 3,
          paused: false,
        },
      ],
      s,
    );
    expect(s.active).toContain("analyze_batch");
  });
});
