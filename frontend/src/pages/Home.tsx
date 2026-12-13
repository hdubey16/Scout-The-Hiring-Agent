import * as Collapsible from "@radix-ui/react-collapsible";
import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { ArrowRight, ChevronDown, Clock } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { OutlookStamp } from "../components/OutlookStamp";
import { ErrorCard, SetupNotice } from "../components/States";
import { Button, Chip, Label, Skeleton, Switch, inputClass } from "../components/ui";
import { readRecent, saveRecent } from "../lib/recent";
import { cn, shortDate } from "../lib/utils";

const EXAMPLES = [
  "Data Analyst, Bangalore",
  "Engineer, Texas",
  "Registered Nurse, London",
  "React Developer, Remote India",
];
const selectClass = `${inputClass} appearance-none bg-[length:16px] bg-[right_10px_center] bg-no-repeat pr-9 [background-image:var(--chevron)]`;

export function Home() {
  const navigate = useNavigate();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const [text, setText] = useState("");
  const [seniority, setSeniority] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [currency, setCurrency] = useState("");
  const [approve, setApprove] = useState(false);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recent = readRecent();

  async function start(e?: FormEvent) {
    e?.preventDefault();
    const request = text.trim();
    if (request.length < 3) {
      setError("Type a role and a location, e.g. “Data Analyst, Bangalore”.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { thread_id } = await api.createRun({
        request,
        seniority: seniority || null,
        work_mode: workMode || null,
        currency: currency.trim() ? currency.trim().toUpperCase() : null,
        plan_approval: approve,
      });
      const [role, location] = request.split(",").map((s) => s.trim());
      saveRecent({
        thread_id,
        role: role || request,
        location: location ?? "",
        outlook: null,
        date: new Date().toISOString(),
      });
      navigate(`/scout/${thread_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the scout.");
      setBusy(false);
    }
  }

  const notReady = health.data && !health.data.ok;

  return (
    <div className="mx-auto max-w-3xl px-4 pb-20 pt-14 sm:px-6 md:pt-24">
      <motion.h1
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3 }}
        className="font-display text-4xl leading-[1.08] tracking-tight text-ink sm:text-6xl"
      >
        Who are you hiring, <span className="italic text-signal">and where?</span>
      </motion.h1>
      <p className="mt-4 max-w-xl text-base text-muted">
        Scout reads live job postings, asks if anything is unclear, and hands you an evidence-backed market
        brief: demand, pay, skills and how hard the role is to fill.
      </p>

      {health.isError && (
        <div className="mt-8">
          <ErrorCard
            offline
            title="Can't reach the Scout server"
            message="Start the backend (see README: How to run) and try again."
            onRetry={() => void health.refetch()}
          />
        </div>
      )}
      {notReady && (
        <div className="mt-8">
          <SetupNotice problems={health.data!.problems} />
        </div>
      )}

      <form onSubmit={start} className="mt-10" aria-label="New scout">
        <label htmlFor="request" className="sr-only">
          Role and location
        </label>
        <div className="card flex flex-col gap-2 p-2 sm:flex-row">
          <input
            id="request"
            value={text}
            onChange={(e) => setText(e.target.value)}
            autoFocus
            placeholder="e.g. Data Analyst, Bangalore"
            maxLength={300}
            className="h-14 flex-1 rounded-[10px] bg-transparent px-4 text-lg text-ink placeholder:text-muted focus:outline-none"
          />
          <Button type="submit" variant="primary" size="lg" disabled={busy || !!notReady || health.isError}>
            {busy ? "Starting…" : "Start scouting"} <ArrowRight size={18} aria-hidden />
          </Button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2" aria-label="Examples">
          {EXAMPLES.map((ex) => (
            <Chip key={ex} selected={text === ex} onClick={() => setText(ex)}>
              {ex}
            </Chip>
          ))}
        </div>
        {error && (
          <p role="alert" className="mt-3 text-sm text-hard">
            {error}
          </p>
        )}

        <Collapsible.Root open={detailsOpen} onOpenChange={setDetailsOpen} className="mt-6">
          <Collapsible.Trigger className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
            Details{" "}
            <ChevronDown
              size={15}
              aria-hidden
              className={cn("transition-transform", detailsOpen && "rotate-180")}
            />
          </Collapsible.Trigger>
          <Collapsible.Content className="card mt-3 grid gap-4 p-4 sm:grid-cols-3">
            <div>
              <Label htmlFor="seniority">Seniority</Label>
              <select
                id="seniority"
                className={selectClass}
                value={seniority}
                onChange={(e) => setSeniority(e.target.value)}
              >
                <option value="">Any</option>
                {["intern", "junior", "mid", "senior", "lead"].map((s) => (
                  <option key={s} value={s}>
                    {s[0].toUpperCase() + s.slice(1)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label htmlFor="work-mode">Work mode</Label>
              <select
                id="work-mode"
                className={selectClass}
                value={workMode}
                onChange={(e) => setWorkMode(e.target.value)}
              >
                <option value="">Any</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="on-site">On-site</option>
              </select>
            </div>
            <div>
              <Label htmlFor="currency">Currency</Label>
              <input
                id="currency"
                className={inputClass}
                value={currency}
                maxLength={3}
                placeholder="e.g. USD"
                onChange={(e) => setCurrency(e.target.value.replace(/[^a-zA-Z]/g, ""))}
              />
            </div>
            <div className="sm:col-span-3">
              <Switch
                id="plan-approval"
                checked={approve}
                onChange={setApprove}
                label="Let me approve the search plan"
              />
            </div>
          </Collapsible.Content>
        </Collapsible.Root>
      </form>

      <section aria-labelledby="recent-title" className="mt-14">
        <h2
          id="recent-title"
          className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted"
        >
          <Clock size={14} aria-hidden /> Recent scouts
        </h2>
        {health.isLoading && <Skeleton className="h-16" />}
        {recent.length === 0 ? (
          <p className="text-sm text-muted">Your recent briefs will appear here.</p>
        ) : (
          <ul className="card divide-y divide-border">
            {recent.map((r) => (
              <li key={r.thread_id}>
                <Link
                  to={`/scout/${r.thread_id}`}
                  className="flex items-center gap-4 px-4 py-3 hover:bg-surface-2"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-ink">{r.role}</p>
                    <p className="truncate text-sm text-muted">{r.location || "—"}</p>
                  </div>
                  {r.outlook ? (
                    <OutlookStamp label={r.outlook} size="sm" animate={false} />
                  ) : (
                    <span className="text-xs text-muted">in progress</span>
                  )}
                  <time className="num hidden text-xs text-muted sm:block" dateTime={r.date}>
                    {shortDate(r.date)}
                  </time>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
