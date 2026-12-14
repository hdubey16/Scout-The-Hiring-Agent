import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { ErrorCard, SetupNotice } from "../components/States";
import { Button, Chip, Label, Switch, inputClass } from "../components/ui";

const EXAMPLES: [string, string][] = [
  ["Data Analyst", "Bangalore"],
  ["Engineer", "Texas"],
];
const selectClass = `${inputClass} appearance-none bg-[length:16px] bg-[right_10px_center] bg-no-repeat pr-9 [background-image:var(--chevron)]`;

/** Step 1 of the brief: a role and location, plus optional seniority, work mode and currency. */
export function Home() {
  const navigate = useNavigate();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [seniority, setSeniority] = useState("");
  const [workMode, setWorkMode] = useState("");
  const [currency, setCurrency] = useState("");
  const [approve, setApprove] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(e?: FormEvent) {
    e?.preventDefault();
    if (!role.trim() || !location.trim()) {
      setError("Enter both a role and a location.");
      return;
    }
    // The API takes one request string; the agent's intake node parses it.
    const request = `${role.trim()}, ${location.trim()}`;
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
      navigate(`/scout/${thread_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the scout.");
      setBusy(false);
    }
  }

  const notReady = health.data && !health.data.ok;

  return (
    <div className="mx-auto max-w-3xl px-4 pb-20 pt-14 sm:px-6 md:pt-20">
      <h1 className="font-display text-4xl leading-[1.08] tracking-tight text-ink sm:text-5xl">
        Talent Market Scout
      </h1>
      <p className="mt-4 text-base text-muted">Enter a role and a location to get a market brief.</p>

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

      <form onSubmit={start} className="card mt-10 space-y-5 p-5" aria-label="New scout">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <Label htmlFor="role">
              Role{" "}
              <span className="text-hard" aria-hidden>
                *
              </span>
            </Label>
            <input
              id="role"
              required
              className={inputClass}
              value={role}
              onChange={(e) => setRole(e.target.value)}
              autoFocus
              placeholder="e.g. Data Analyst"
              maxLength={150}
            />
          </div>
          <div>
            <Label htmlFor="location">
              Location{" "}
              <span className="text-hard" aria-hidden>
                *
              </span>
            </Label>
            <input
              id="location"
              required
              className={inputClass}
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Bangalore"
              maxLength={140}
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-2" aria-label="Examples">
          {EXAMPLES.map(([r, l]) => (
            <Chip
              key={r}
              selected={role === r && location === l}
              onClick={() => {
                setRole(r);
                setLocation(l);
              }}
            >
              {r}, {l}
            </Chip>
          ))}
        </div>

        <div className="grid gap-4 border-t border-border pt-4 sm:grid-cols-3">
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
              label="Let me approve the search plan before fetching"
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border pt-4">
          {error && (
            <p role="alert" className="mr-auto text-sm text-hard">
              {error}
            </p>
          )}
          <Button type="submit" variant="primary" disabled={busy || !!notReady || health.isError}>
            {busy ? "Starting…" : "Start scouting"} <ArrowRight size={16} aria-hidden />
          </Button>
        </div>
      </form>
    </div>
  );
}
