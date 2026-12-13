/**
 * The one SSE hook: snapshot restore + event stream + reconnect with backoff.
 *
 * Protocol (see backend/api/runs.py): a stream covers one leg of a run and the
 * server closes it when the run pauses, finishes or fails. We reopen it after
 * the user answers. If it drops unexpectedly we reconnect with exponential
 * backoff from the last event id, and refetch the snapshot (the checkpointer
 * is the source of truth after a server restart).
 */
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { api } from "./client";
import { initialRunState, runReducer } from "./runReducer";
import type { QA, RunEvent, SearchPlan, Snapshot } from "./types";

const MAX_BACKOFF_MS = 15_000;

export function useRunStream(threadId: string) {
  const [state, dispatch] = useReducer(runReducer, initialRunState);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const lastId = useRef(0);
  const status = useRef<string>("loading");
  const source = useRef<EventSource | null>(null);
  const attempt = useRef(0);
  const timer = useRef<number | null>(null);
  // Self-reference for reconnect timers (a callback can't name itself while being defined).
  const connectRef = useRef<() => void>(() => {});

  const refresh = useCallback(async () => {
    try {
      const snap = await api.snapshot(threadId);
      setSnapshot(snap);
      setLoadError(null);
      status.current = snap.status;
      dispatch({ type: "snapshot", snapshot: snap });
      return snap;
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not load this run.");
      return null;
    }
  }, [threadId]);

  const close = useCallback(() => {
    source.current?.close();
    source.current = null;
    if (timer.current) window.clearTimeout(timer.current);
  }, []);

  const connect = useCallback(() => {
    close();
    dispatch({ type: "connection", connection: attempt.current ? "reconnecting" : "connecting" });
    const es = new EventSource(api.eventsUrl(threadId, lastId.current));
    source.current = es;
    es.onopen = () => {
      attempt.current = 0;
      dispatch({ type: "connection", connection: "open" });
    };
    es.onmessage = (msg) => {
      try {
        const event = JSON.parse(msg.data) as RunEvent;
        // Track position and terminal status here, synchronously: the server closes the
        // stream right after a pause/done/error event, and onerror can fire before React
        // re-renders, so state.status would still say "running".
        lastId.current = Math.max(lastId.current, event.id);
        if (event.type === "interrupt") status.current = "paused";
        else if (event.type === "done") status.current = "done";
        else if (event.type === "error") status.current = "error";
        dispatch({ type: "event", event });
        if (event.type === "brief_ready" || event.type === "done") void refresh();
      } catch {
        /* ignore malformed frames */
      }
    };
    es.onerror = () => {
      es.close();
      if (source.current !== es) return;
      source.current = null;
      // Server closes the stream on pause/done/error: that is not a failure.
      if (["paused", "done", "error"].includes(status.current)) {
        dispatch({ type: "connection", connection: "closed" });
        void refresh();
        return;
      }
      attempt.current += 1;
      const delay = Math.min(MAX_BACKOFF_MS, 500 * 2 ** attempt.current);
      dispatch({ type: "connection", connection: "reconnecting" });
      timer.current = window.setTimeout(async () => {
        const snap = await refresh();
        if (snap && snap.status !== "running") {
          dispatch({ type: "connection", connection: "closed" });
          return;
        }
        connectRef.current();
      }, delay);
    };
  }, [threadId, close, refresh]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const snap = await refresh();
      if (!cancelled && snap) connect(); // replays the buffered log, then goes live
    })();
    return () => {
      cancelled = true;
      close();
    };
  }, [refresh, connect, close]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  const afterAction = useCallback(() => {
    dispatch({ type: "resumed" });
    status.current = "running";
    attempt.current = 0;
    connect();
  }, [connect]);

  return {
    state,
    snapshot,
    loadError,
    refresh,
    answer: async (questions: string[], answers: string[], round: number) => {
      await api.answer(threadId, answers);
      const qa: QA[] = questions.map((q, i) => ({ question: q, answer: answers[i] ?? "", round }));
      dispatch({ type: "answered", qa });
      afterAction();
    },
    approvePlan: async (plan?: Partial<SearchPlan>) => {
      await api.approvePlan(threadId, plan);
      afterAction();
    },
    retry: async () => {
      await api.retry(threadId);
      afterAction();
    },
    cancel: async () => {
      await api.cancel(threadId);
    },
  };
}
