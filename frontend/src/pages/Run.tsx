import * as Tabs from "@radix-ui/react-tabs";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence } from "framer-motion";
import { Square, Wifi, WifiOff } from "lucide-react";
import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useRunStream } from "../api/useRunStream";
import { ClarifyCard } from "../components/ClarifyCard";
import { Counters } from "../components/Counters";
import { Dossier } from "../components/Dossier";
import { GraphMap, GraphStepper } from "../components/GraphMap";
import { MissionLog } from "../components/MissionLog";
import { PlanEditor } from "../components/PlanEditor";
import { PostingsTable } from "../components/PostingsTable";
import { BriefSkeleton, ErrorCard, RunSkeleton } from "../components/States";
import { Button, Skeleton } from "../components/ui";
import { saveRecent } from "../lib/recent";
import { cn } from "../lib/utils";

const STATUS_TEXT = {
  loading: "Loading",
  running: "Mission in progress",
  paused: "Waiting for you",
  done: "Complete",
  error: "Stopped",
};

export function RunPage() {
  const { threadId = "" } = useParams();
  const run = useRunStream(threadId);
  const graph = useQuery({ queryKey: ["graph"], queryFn: api.graph, staleTime: Infinity });
  const { state, snapshot } = run;
  const brief = snapshot?.brief ?? null;

  useEffect(() => {
    if (brief) {
      saveRecent({
        thread_id: threadId,
        role: brief.request.role,
        location: brief.request.location,
        outlook: brief.hiring_outlook.label,
        date: brief.run_notes.generated_at,
      });
    }
  }, [brief, threadId]);

  if (run.loadError && !snapshot) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16">
        <ErrorCard
          title="We couldn't open this scout"
          message={run.loadError}
          onRetry={() => void run.refresh()}
        />
        <p className="mt-4 text-sm">
          <Link to="/" className="text-signal underline">
            Start a new scout
          </Link>
        </p>
      </div>
    );
  }

  const mission = (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <div className="flex min-h-0 flex-col gap-4">
        <AnimatePresence>
          {state.status === "paused" && state.pause?.type === "clarify" && (
            <ClarifyCard
              key={`clarify-${state.pause.round}`}
              questions={state.pause.questions}
              round={state.pause.round}
              onSubmit={(answers) =>
                state.pause?.type === "clarify"
                  ? run.answer(state.pause.questions, answers, state.pause.round)
                  : undefined
              }
            />
          )}
          {state.status === "paused" && state.pause?.type === "approve_plan" && (
            <PlanEditor key="plan" plan={state.pause.plan} onApprove={(edits) => run.approvePlan(edits)} />
          )}
        </AnimatePresence>
        {state.status === "error" && (
          <ErrorCard
            title="The run stopped"
            message={state.error ?? "Something went wrong."}
            onRetry={() => void run.retry()}
          />
        )}
        <MissionLog entries={state.log} className="max-h-[420px] min-h-[180px] lg:h-[560px] lg:max-h-none" />
      </div>
      {/* On phones, progress (counters + stepper) comes before the log. */}
      <div className="order-first flex min-w-0 flex-col gap-3 lg:order-none">
        <Counters counters={state.counters} />
        <div className="md:hidden">
          <GraphStepper state={state} />
        </div>
        <section
          aria-label="Live graph map"
          className="card relative hidden h-[640px] overflow-hidden md:block"
        >
          {graph.data ? (
            <GraphMap graph={graph.data} state={state} />
          ) : (
            <Skeleton className="h-full rounded-none" />
          )}
          <div className="pointer-events-none absolute bottom-3 left-3 flex gap-3 text-[11px] text-muted">
            <span className="flex items-center gap-1">
              <svg width="22" height="4" aria-hidden>
                <line x1="0" y1="2" x2="22" y2="2" stroke="var(--muted)" strokeDasharray="4 3" />
              </svg>
              conditional edge
            </span>
            <span className="flex items-center gap-1">
              <svg width="22" height="4" aria-hidden>
                <line x1="0" y1="2" x2="22" y2="2" stroke="var(--signal)" strokeWidth="2" />
              </svg>
              travelled
            </span>
          </div>
        </section>
        <p className="sr-only" aria-live="polite">
          {state.active.length ? `Now running: ${state.active.join(", ")}` : ""}
        </p>
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-7xl px-4 pb-20 pt-8 sm:px-6">
      <div className="no-print mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="smallcaps text-sm font-semibold text-signal">{STATUS_TEXT[state.status]}</p>
          <h1 className="truncate font-display text-2xl text-ink md:text-3xl">
            {snapshot?.raw_request ?? "Loading…"}
          </h1>
        </div>
        <div className="flex items-center gap-3">
          {state.status === "running" && (
            <span
              className={cn(
                "flex items-center gap-1.5 text-xs",
                state.connection === "reconnecting" ? "text-competitive" : "text-muted",
              )}
              role="status"
            >
              {state.connection === "reconnecting" ? (
                <WifiOff size={14} aria-hidden />
              ) : (
                <Wifi size={14} aria-hidden />
              )}
              {state.connection === "reconnecting" ? "Reconnecting…" : "Live"}
            </span>
          )}
          {state.status === "running" && (
            <Button size="sm" onClick={() => void run.cancel()}>
              <Square size={12} aria-hidden />
              Cancel
            </Button>
          )}
        </div>
      </div>

      {state.status === "loading" ? (
        <RunSkeleton />
      ) : state.status === "done" ? (
        brief ? (
          <Tabs.Root defaultValue="brief">
            <Tabs.List
              aria-label="Brief views"
              className="no-print mb-8 inline-flex gap-1 rounded-xl border border-border bg-surface p-1"
            >
              {[
                ["brief", "Brief"],
                ["postings", `Postings (${snapshot?.postings.length ?? 0})`],
                ["mission", "Mission log"],
              ].map(([v, l]) => (
                <Tabs.Trigger
                  key={v}
                  value={v}
                  className="rounded-lg px-4 py-1.5 text-sm text-muted data-[state=active]:bg-signal data-[state=active]:text-signal-ink"
                >
                  {l}
                </Tabs.Trigger>
              ))}
            </Tabs.List>
            <Tabs.Content value="brief">
              <Dossier brief={brief} postings={snapshot?.postings ?? []} threadId={threadId} />
            </Tabs.Content>
            <Tabs.Content value="postings">
              <PostingsTable
                postings={snapshot?.postings ?? []}
                currency={brief.stats.salary?.currency ?? "USD"}
              />
            </Tabs.Content>
            <Tabs.Content value="mission">{mission}</Tabs.Content>
          </Tabs.Root>
        ) : (
          <BriefSkeleton />
        )
      ) : (
        mission
      )}
    </div>
  );
}
