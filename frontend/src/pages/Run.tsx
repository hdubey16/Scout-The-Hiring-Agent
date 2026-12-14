import { AnimatePresence } from "framer-motion";
import { lazy, Suspense } from "react";
import { Link, useParams } from "react-router-dom";
import { useRunStream } from "../api/useRunStream";
import { ClarifyCard } from "../components/ClarifyCard";
import { Dossier } from "../components/Dossier";
import { PlanEditor } from "../components/PlanEditor";
import { BriefSkeleton, ErrorCard, RunSkeleton } from "../components/States";
import { Skeleton } from "../components/ui";

const AgentGraph = lazy(() => import("../components/AgentGraph").then((m) => ({ default: m.AgentGraph })));

const STATUS_TEXT = {
  loading: "Loading",
  running: "Working…",
  paused: "Waiting for your answer",
  done: "Brief ready",
  error: "Stopped",
};

/** One run: progress and the pauses while it works, then the brief. */
export function RunPage() {
  const { threadId = "" } = useParams();
  const run = useRunStream(threadId);
  const { state, snapshot } = run;
  const brief = snapshot?.brief ?? null;
  const currentStep = [...state.log].reverse().find((e) => e.kind === "step")?.text;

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

  return (
    <div className="mx-auto max-w-6xl px-4 pb-20 pt-8 sm:px-6">
      <div className="mb-6">
        <p className="smallcaps text-sm font-semibold text-signal" role="status">
          {STATUS_TEXT[state.status]}
          {state.status === "running" && currentStep && ` · ${currentStep}`}
        </p>
        <h1 className="truncate font-display text-2xl text-ink md:text-3xl">
          {snapshot?.raw_request ?? "Loading…"}
        </h1>
      </div>

      {state.status === "loading" ? (
        <RunSkeleton />
      ) : state.status === "done" ? (
        <div className="flex flex-col gap-12">
          {brief ? <Dossier brief={brief} threadId={threadId} /> : <BriefSkeleton />}
          <Suspense fallback={<Skeleton className="h-[640px]" />}>
            <AgentGraph state={state} title="LangGraph graph · the path this run took" />
          </Suspense>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <div className="flex min-w-0 flex-col gap-4">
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
                <PlanEditor
                  key="plan"
                  plan={state.pause.plan}
                  onApprove={(edits) => run.approvePlan(edits)}
                />
              )}
            </AnimatePresence>
            {state.status === "error" && (
              <ErrorCard
                title="The run stopped"
                message={state.error ?? "Something went wrong."}
                onRetry={() => void run.retry()}
              />
            )}
            {state.status === "running" && (
              <p className="text-sm text-muted">
                The agent is working. The graph shows which node is running now.
              </p>
            )}
          </div>
          <Suspense fallback={<Skeleton className="h-[640px]" />}>
            <AgentGraph state={state} title="LangGraph graph · live" />
          </Suspense>
        </div>
      )}
    </div>
  );
}
