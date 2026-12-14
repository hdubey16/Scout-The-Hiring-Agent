/** The LangGraph graph panel. Loaded lazily: React Flow + dagre stay out of the home page bundle. */
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { RunState } from "../api/runReducer";
import { GraphMap, GraphStepper } from "./GraphMap";
import { Skeleton } from "./ui";

/** The compiled LangGraph, lit up by this run's events (map on desktop, stepper on phones). */
export function AgentGraph({ state, title }: { state: RunState; title: string }) {
  const graph = useQuery({ queryKey: ["graph"], queryFn: api.graph, staleTime: Infinity });
  return (
    <section aria-label="LangGraph graph" className="flex min-w-0 flex-col gap-2">
      <h2 className="text-[11px] font-medium uppercase tracking-wide text-muted">{title}</h2>
      <div className="md:hidden">
        <GraphStepper state={state} />
      </div>
      <div className="card relative hidden h-[640px] overflow-hidden md:block" data-testid="graph-map">
        {graph.data ? (
          <GraphMap graph={graph.data} state={state} />
        ) : graph.isError ? (
          <p className="p-4 text-sm text-muted">The graph could not be loaded.</p>
        ) : (
          <Skeleton className="h-full rounded-none" />
        )}
        <div className="pointer-events-none absolute bottom-3 left-3 flex gap-3 text-[11px] text-muted">
          <span className="flex items-center gap-1">
            <svg width="22" height="4" aria-hidden>
              <line x1="0" y1="2" x2="22" y2="2" stroke="var(--muted)" strokeDasharray="4 3" />
            </svg>
            conditional edge (routing decision)
          </span>
          <span className="flex items-center gap-1">
            <svg width="22" height="4" aria-hidden>
              <line x1="0" y1="2" x2="22" y2="2" stroke="var(--signal)" strokeWidth="2" />
            </svg>
            travelled
          </span>
        </div>
      </div>
      <p className="sr-only" aria-live="polite">
        {state.active.length ? `Now running: ${state.active.join(", ")}` : ""}
      </p>
    </section>
  );
}
