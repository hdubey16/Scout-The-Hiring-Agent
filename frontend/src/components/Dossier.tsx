/**
 * The brief as a field dossier: header + stamp, thin-evidence banner, summary,
 * KPI tiles, charts, insight cards (with evidence drawer), recommendations,
 * run notes and actions. Numbers come straight from the validated brief JSON.
 */
import * as Collapsible from "@radix-ui/react-collapsible";
import { AlertTriangle, ChevronDown, Copy, Download, FileSearch, Printer, RotateCcw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { api } from "../api/client";
import type { Insight, MarketBrief, Posting } from "../api/types";
import { cn, money, pct, shortDate } from "../lib/utils";
import { EmployersChart, RecencyChart, SalaryChart, SkillsChart } from "./Charts";
import { ConfidencePill } from "./ConfidencePill";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { OutlookStamp } from "./OutlookStamp";
import { EmptyState } from "./States";
import { Button, SectionTitle } from "./ui";

function thinEvidenceReason(b: MarketBrief): string | null {
  const s = b.stats;
  if (b.run_notes.broadening_steps.length > 0)
    return `The search had to be broadened (${b.run_notes.broadening_steps.length} step${b.run_notes.broadening_steps.length > 1 ? "s" : ""}), so some evidence comes from outside the original request.`;
  if (s.relevant_count > 0 && s.relevant_count < 30)
    return `Only ${s.relevant_count} relevant postings were found, so treat every figure as indicative.`;
  if (s.salary && !s.salary.sufficient)
    return `Only ${s.salary.n_disclosed} postings disclose pay, so there is no reliable salary band.`;
  return null;
}

function buildJdOpener(b: MarketBrief): string {
  const r = b.recommendations;
  const band =
    r.salary_band?.low != null && r.salary_band.high != null
      ? ` The role pays ${money(r.salary_band.low, r.salary_band.currency)}–${money(r.salary_band.high, r.salary_band.currency)} a year.`
      : "";
  const skills = r.lead_skills.length
    ? ` You'll bring strong ${r.lead_skills.slice(0, 4).join(", ")} skills.`
    : "";
  return `We're hiring a ${r.job_title} in ${b.request.location}.${skills}${band}`;
}

function KpiTile({
  label,
  value,
  sub,
  n,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  n?: ReactNode;
}) {
  return (
    <div className="card flex min-w-0 flex-col justify-between p-4">
      <p className="text-[11px] font-medium uppercase tracking-wide text-muted">{label}</p>
      <p
        className={cn(
          "num mt-2 break-words leading-tight text-ink",
          typeof value === "string" && value.length > 12 ? "text-lg" : "text-2xl",
        )}
      >
        {value}
      </p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
      {n != null && <p className="num mt-2 text-[11px] text-muted">n = {n}</p>}
    </div>
  );
}

function NotesSection({
  title,
  count,
  children,
  defaultOpen,
}: {
  title: string;
  count: number;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(!!defaultOpen);
  return (
    <Collapsible.Root open={open} onOpenChange={setOpen} className="border-b border-border last:border-0">
      <Collapsible.Trigger className="flex w-full items-center justify-between py-3 text-left">
        <span className="font-medium text-ink">
          {title} <span className="num text-sm text-muted">({count})</span>
        </span>
        <ChevronDown
          size={16}
          aria-hidden
          className={cn("text-muted transition-transform", open && "rotate-180")}
        />
      </Collapsible.Trigger>
      <Collapsible.Content className="pb-4 text-sm text-ink">{children}</Collapsible.Content>
    </Collapsible.Root>
  );
}

const CATEGORY: Record<Insight["category"], string> = {
  demand: "Demand",
  compensation: "Pay",
  skills: "Skills",
  competition: "Competition",
};

export function Dossier({
  brief,
  postings,
  threadId,
}: {
  brief: MarketBrief;
  postings: Posting[];
  threadId: string;
}) {
  const [evidence, setEvidence] = useState<Insight | null>(null);
  const s = brief.stats;
  const sal = s.salary;
  const cur = sal?.currency ?? "USD";
  const rn = brief.run_notes;
  const thin = thinEvidenceReason(brief);
  const empty = s.relevant_count === 0;
  // An API outage must not be reported as "no jobs found".
  const searchFailed =
    empty && rn.postings_fetched === 0 && rn.errors.some((e) => e.startsWith("search_jobs"));

  async function copyOpener() {
    try {
      await navigator.clipboard.writeText(buildJdOpener(brief));
      toast.success("JD opener copied");
    } catch {
      toast.error("Copy failed. Select the text manually.");
    }
  }

  return (
    <article className="space-y-10" aria-labelledby="brief-title" data-testid="dossier">
      <header className="flex flex-col gap-6 border-b border-border pb-8 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <p className="smallcaps text-sm font-semibold text-signal">Talent market brief</p>
          <h1 id="brief-title" className="mt-1 font-display text-4xl leading-tight text-ink md:text-5xl">
            {brief.request.role}, <span className="italic">{brief.request.location}</span>
          </h1>
          <p className="num mt-3 text-xs text-muted">
            {shortDate(rn.generated_at)} · {rn.postings_analysed} postings analysed · data: {rn.data_source} ·
            model: {rn.model_used}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-start gap-3 md:items-end">
          <OutlookStamp label={brief.hiring_outlook.label} />
          <p className="max-w-xs text-sm text-muted md:text-right">{brief.hiring_outlook.reason}</p>
        </div>
      </header>

      {thin && !empty && (
        <div
          role="note"
          className="flex items-start gap-3 rounded-xl border border-competitive/60 bg-surface px-4 py-3"
          data-testid="thin-banner"
        >
          <AlertTriangle size={18} className="mt-0.5 shrink-0 text-competitive" aria-hidden />
          <p className="text-sm text-ink">
            <span className="font-semibold text-competitive">Thin evidence.</span> {thin}
          </p>
        </div>
      )}

      <section aria-labelledby="sec-summary">
        <SectionTitle n={1} id="sec-summary">
          Summary
        </SectionTitle>
        <p className="max-w-3xl font-display text-xl leading-relaxed text-ink md:text-2xl">{brief.summary}</p>
      </section>

      {empty ? (
        <EmptyState
          title={searchFailed ? "The job search failed" : "No postings found"}
          actions={
            <Link to="/">
              <Button variant="primary">Scout another role</Button>
            </Link>
          }
        >
          <p>
            {searchFailed
              ? "Every call to the job search API failed, so no postings could be retrieved. See Errors in the run notes."
              : `The scout searched ${rn.fetch_attempts} round${rn.fetch_attempts === 1 ? "" : "s"} and found no relevant postings, so no statistics are shown.`}
          </p>
          {brief.recommendations.next_steps.length > 0 && (
            <ul className="mt-3 space-y-1 text-left">
              {brief.recommendations.next_steps.map((n) => (
                <li key={n}>· {n}</li>
              ))}
            </ul>
          )}
        </EmptyState>
      ) : (
        <>
          <section aria-labelledby="sec-snapshot">
            <SectionTitle n={2} id="sec-snapshot">
              Market snapshot
            </SectionTitle>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
              <KpiTile
                label="Relevant postings"
                value={s.relevant_count}
                sub={
                  s.adzuna_total_count != null ? (
                    <>
                      of <span className="num">{s.adzuna_total_count.toLocaleString("en-US")}</span>{" "}
                      market-wide
                    </>
                  ) : undefined
                }
                n={s.total_unique}
              />
              <KpiTile
                label="Median salary"
                value={sal?.sufficient ? money(sal.median, cur) : "Insufficient data"}
                sub={sal?.sufficient ? `annual, ${cur}` : "need 5+ disclosed"}
                n={sal?.n_disclosed ?? 0}
              />
              <KpiTile
                label="Middle 50%"
                value={
                  sal?.sufficient ? `${money(sal.p25, cur)}–${money(sal.p75, cur)}` : "Insufficient data"
                }
                n={sal?.n_disclosed ?? 0}
              />
              <KpiTile
                label="Pay disclosure"
                value={pct(sal?.disclosure_share ?? 0)}
                sub={sal ? `${sal.n_predicted_excluded} estimates excluded` : undefined}
                n={s.relevant_count}
              />
              <KpiTile label="Posted last 14 days" value={pct(s.recency.share_14d)} n={s.relevant_count} />
            </div>
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              {sal && sal.values.length > 0 && <SalaryChart salary={sal} />}
              <SkillsChart skills={brief.top_skills} />
              <EmployersChart employers={s.top_employers} total={s.relevant_count} />
              <RecencyChart postings={postings} />
            </div>
          </section>

          <section aria-labelledby="sec-insights">
            <SectionTitle n={3} id="sec-insights">
              Key insights
            </SectionTitle>
            {brief.insights.length === 0 && (
              <p className="text-sm text-muted">No insight passed validation for this run.</p>
            )}
            <ul className="grid gap-3 md:grid-cols-2">
              {brief.insights.map((ins, i) => (
                <li key={i} className="card flex flex-col gap-3 p-4" data-testid="insight">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-surface-2 px-2 py-0.5 text-[11px] font-medium uppercase tracking-wide text-muted">
                      {CATEGORY[ins.category]}
                    </span>
                    <ConfidencePill level={ins.confidence} />
                  </div>
                  <p className="text-ink">{ins.text}</p>
                  <p className="text-xs text-muted">{ins.confidence_reason}</p>
                  <div className="mt-auto flex items-center justify-between">
                    <span className="num text-xs text-muted">Based on {ins.postings_behind} postings</span>
                    {ins.evidence_posting_ids.length > 0 && (
                      <Button size="sm" variant="ghost" onClick={() => setEvidence(ins)} className="no-print">
                        <FileSearch size={14} aria-hidden />
                        Show evidence
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section aria-labelledby="sec-recs">
        <SectionTitle n={empty ? 2 : 4} id="sec-recs">
          Recommendations
        </SectionTitle>
        <div className="card grid gap-6 p-5 md:grid-cols-3">
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Suggested job title</p>
            <p className="mt-1 font-display text-xl text-ink">{brief.recommendations.job_title}</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Salary band</p>
            {brief.recommendations.salary_band?.low != null ? (
              <p className="num mt-1 text-lg text-ink">
                {money(brief.recommendations.salary_band.low, cur)}–
                {money(brief.recommendations.salary_band.high, cur)}
              </p>
            ) : (
              <p className="mt-1 text-ink">Not enough data</p>
            )}
            <p className="mt-0.5 text-xs text-muted">
              {brief.recommendations.salary_band?.basis ?? "No salary data."}
            </p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Lead the JD with</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {brief.recommendations.lead_skills.length ? (
                brief.recommendations.lead_skills.map((k) => (
                  <span key={k} className="rounded-full border border-teal/50 px-2.5 py-0.5 text-sm text-ink">
                    {k}
                  </span>
                ))
              ) : (
                <span className="text-sm text-muted">No skills to recommend.</span>
              )}
            </div>
          </div>
          {brief.recommendations.jd_tips.length > 0 && (
            <ul className="space-y-1 text-sm text-ink md:col-span-2">
              {brief.recommendations.jd_tips.map((t) => (
                <li key={t}>— {t}</li>
              ))}
            </ul>
          )}
          <div className="md:col-span-3 md:justify-self-end">
            <Button onClick={() => void copyOpener()} className="no-print">
              <Copy size={14} aria-hidden />
              Copy JD opener
            </Button>
          </div>
        </div>
      </section>

      <section aria-labelledby="sec-notes">
        <SectionTitle n={empty ? 3 : 5} id="sec-notes">
          Run notes
        </SectionTitle>
        <div className="card px-5">
          <dl className="num grid grid-cols-2 gap-3 border-b border-border py-4 text-sm sm:grid-cols-5">
            {[
              ["Fetched", rn.postings_fetched],
              ["Unique", rn.postings_unique],
              ["Relevant", rn.postings_relevant],
              ["Analysed", rn.postings_analysed],
              ["Fetch rounds", rn.fetch_attempts],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="font-sans text-[11px] uppercase tracking-wide text-muted">{k}</dt>
                <dd className="text-lg text-ink">{v}</dd>
              </div>
            ))}
          </dl>
          <NotesSection title="Questions and answers" count={rn.questions_and_answers.length} defaultOpen>
            {rn.questions_and_answers.length === 0 ? (
              <p className="text-muted">The request was clear; no questions were asked.</p>
            ) : (
              <ul className="space-y-2">
                {rn.questions_and_answers.map((q, i) => (
                  <li key={i}>
                    <span className="text-muted">Round {q.round}:</span> {q.question}{" "}
                    <span className="text-signal">→ {q.answer}</span>
                  </li>
                ))}
              </ul>
            )}
          </NotesSection>
          <NotesSection
            title="Broadening steps"
            count={rn.broadening_steps.length}
            defaultOpen={rn.broadening_steps.length > 0}
          >
            {rn.broadening_steps.length === 0 ? (
              <p className="text-muted">No broadening was needed.</p>
            ) : (
              <ol className="list-decimal space-y-1 pl-5">
                {rn.broadening_steps.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ol>
            )}
          </NotesSection>
          <NotesSection title="Assumptions" count={rn.assumptions.length} defaultOpen>
            {rn.assumptions.length === 0 ? (
              <p className="text-muted">None.</p>
            ) : (
              <ul className="list-disc space-y-1 pl-5">
                {rn.assumptions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            )}
          </NotesSection>
          <NotesSection title="Errors and retries" count={rn.errors.length}>
            {rn.errors.length === 0 ? (
              <p className="text-muted">None.</p>
            ) : (
              <ul className="num list-disc space-y-1 pl-5 text-xs">
                {rn.errors.map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            )}
          </NotesSection>
        </div>
      </section>

      <nav aria-label="Brief actions" className="no-print flex flex-wrap gap-2 border-t border-border pt-6">
        {(["json", "md", "csv"] as const).map((ext) => (
          <a
            key={ext}
            href={api.downloadUrl(threadId, ext)}
            download
            className="inline-flex h-10 items-center gap-2 rounded-[10px] border border-border bg-surface px-4 text-sm text-ink hover:bg-surface-2"
          >
            <Download size={14} aria-hidden />
            {ext === "md" ? "Markdown" : ext.toUpperCase()}
          </a>
        ))}
        <Button onClick={() => window.print()}>
          <Printer size={14} aria-hidden />
          Print / Save as PDF
        </Button>
        <Link to="/" className="ml-auto">
          <Button variant="primary">
            <RotateCcw size={14} aria-hidden />
            Scout another role
          </Button>
        </Link>
      </nav>

      <section
        aria-label="How to read confidence"
        className="rounded-xl border border-dashed border-border p-4 text-xs text-muted"
      >
        <p className="mb-1 font-semibold uppercase tracking-wide">How to read confidence</p>
        <p>
          <ConfidencePill level="High" /> 50+ postings (pay: also 30+ disclosed salaries, tight spread) ·{" "}
          <ConfidencePill level="Medium" /> 15–49 postings or dispersed evidence ·{" "}
          <ConfidencePill level="Low" /> under 15 postings, thin pay data, or a broadened search. Adzuna shows
          open postings (demand), not candidate supply.
        </p>
      </section>

      <EvidenceDrawer
        insight={evidence}
        postings={postings}
        currency={cur}
        open={evidence !== null}
        onOpenChange={(o) => !o && setEvidence(null)}
      />
    </article>
  );
}
