/**
 * The market brief, showing exactly what the assessment asks for: summary,
 * insights (confidence + postings behind each), recommendations, one hiring
 * outlook with a reason, run notes, and the brief as JSON and Markdown. A plain
 * snapshot table shows the three analysed dimensions (demand, pay, skills).
 * Every number comes straight from the validated brief JSON.
 */
import * as Collapsible from "@radix-ui/react-collapsible";
import { AlertTriangle, ChevronDown, Download, RotateCcw } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Insight, MarketBrief } from "../api/types";
import { cn, money, pct, shortDate } from "../lib/utils";
import { ConfidencePill } from "./ConfidencePill";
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

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <tr className="border-b border-border/60 last:border-0">
      <th scope="row" className="py-2 pr-4 text-left font-normal text-muted">
        {label}
      </th>
      <td className="num py-2 text-ink">{children}</td>
    </tr>
  );
}

const CATEGORY: Record<Insight["category"], string> = {
  demand: "Demand",
  compensation: "Pay",
  skills: "Skills",
  competition: "Competition",
};

export function Dossier({ brief, threadId }: { brief: MarketBrief; threadId: string }) {
  const s = brief.stats;
  const sal = s.salary;
  const cur = sal?.currency ?? "USD";
  const rn = brief.run_notes;
  const thin = thinEvidenceReason(brief);
  const empty = s.relevant_count === 0;
  // An API outage must not be reported as "no jobs found".
  const searchFailed =
    empty && rn.postings_fetched === 0 && rn.errors.some((e) => e.startsWith("search_jobs"));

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
          <section aria-labelledby="sec-insights">
            <SectionTitle n={2} id="sec-insights">
              Insights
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
                  <span className="num mt-auto text-xs text-muted">
                    Based on {ins.postings_behind} postings
                  </span>
                </li>
              ))}
            </ul>
          </section>

          <section aria-labelledby="sec-snapshot">
            <SectionTitle n={3} id="sec-snapshot">
              Market snapshot
            </SectionTitle>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="card p-4">
                <h3 className="mb-2 font-medium text-ink">Demand</h3>
                <table className="w-full text-sm">
                  <tbody>
                    <Row label="Relevant postings">{s.relevant_count}</Row>
                    <Row label="Posted last 7 / 14 / 30 days">
                      {pct(s.recency.share_7d)} / {pct(s.recency.share_14d)} / {pct(s.recency.share_30d)}
                    </Row>
                    <Row label="Distinct employers">{s.distinct_employers}</Row>
                    {s.top_employers.slice(0, 5).map((e) => (
                      <Row key={e.name} label={e.name}>
                        {e.count}
                      </Row>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card p-4">
                <h3 className="mb-2 font-medium text-ink">Pay (annual, {cur})</h3>
                <table className="w-full text-sm">
                  <tbody>
                    <Row label="Median">{sal?.sufficient ? money(sal.median, cur) : "Insufficient data"}</Row>
                    <Row label="Middle 50%">
                      {sal?.sufficient
                        ? `${money(sal.p25, cur)}–${money(sal.p75, cur)}`
                        : "Insufficient data"}
                    </Row>
                    <Row label="Postings disclosing pay">{pct(sal?.disclosure_share ?? 0)}</Row>
                    <Row label="Disclosed salaries used">{sal?.n_disclosed ?? 0}</Row>
                    <Row label="Adzuna estimates excluded">{sal?.n_predicted_excluded ?? 0}</Row>
                  </tbody>
                </table>
              </div>
              <div className="card p-4">
                <h3 className="mb-2 font-medium text-ink">Top skills (postings)</h3>
                <table className="w-full text-sm">
                  <tbody>
                    {brief.top_skills.slice(0, 8).map((k) => (
                      <Row key={k.skill} label={k.skill}>
                        {k.posting_count} ({pct(k.share)})
                      </Row>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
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
            <ul className="space-y-1 text-sm text-ink md:col-span-3">
              {brief.recommendations.jd_tips.map((t) => (
                <li key={t}>— {t}</li>
              ))}
            </ul>
          )}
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

      <nav aria-label="Brief actions" className="flex flex-wrap gap-2 border-t border-border pt-6">
        {(["json", "md"] as const).map((ext) => (
          <a
            key={ext}
            href={api.downloadUrl(threadId, ext)}
            download
            className="inline-flex h-10 items-center gap-2 rounded-[10px] border border-border bg-surface px-4 text-sm text-ink hover:bg-surface-2"
          >
            <Download size={14} aria-hidden />
            {ext === "md" ? "Markdown" : "JSON"}
          </a>
        ))}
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
    </article>
  );
}
