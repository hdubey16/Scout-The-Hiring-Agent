/**
 * The market brief: exactly the five sections the assessment asks for, in order
 * (Summary, Insights, Recommendations, Hiring outlook, Run notes), plus the JSON
 * and Markdown downloads. Values are shown as the backend returns them; the UI
 * computes nothing. (brief.stats / top_skills stay in the JSON for verification.)
 */
import { AlertTriangle, Download } from "lucide-react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { Insight, MarketBrief } from "../api/types";
import { money, shortDate } from "../lib/utils";
import { ConfidencePill } from "./ConfidencePill";
import { OutlookStamp } from "./OutlookStamp";
import { SectionTitle } from "./ui";

const CATEGORY: Record<Insight["category"], string> = {
  demand: "Demand",
  compensation: "Pay",
  skills: "Skills",
  competition: "Competition",
};

function Section({ n, id, title, children }: { n: number; id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id}>
      <SectionTitle n={n} id={id}>
        {title}
      </SectionTitle>
      {children}
    </section>
  );
}

function List({ items, empty }: { items: string[]; empty: string }) {
  return items.length ? (
    <ul className="list-disc space-y-1 pl-5">
      {items.map((x, i) => (
        <li key={i}>{x}</li>
      ))}
    </ul>
  ) : (
    <p className="text-muted">{empty}</p>
  );
}

export function Dossier({ brief, threadId }: { brief: MarketBrief; threadId: string }) {
  const req = brief.request;
  const rec = brief.recommendations;
  const band = rec.salary_band;
  const rn = brief.run_notes;
  const details = [
    req.seniority !== "any" && `seniority: ${req.seniority}`,
    req.work_mode !== "any" && `work mode: ${req.work_mode}`,
    req.currency && `currency: ${req.currency}`,
  ].filter(Boolean);
  // The backend writes "Evidence is thin: ..." as an assumption; show it prominently.
  const thinNotes = rn.assumptions.filter((a) => a.startsWith("Evidence is thin"));
  const otherAssumptions = rn.assumptions.filter((a) => !a.startsWith("Evidence is thin"));

  return (
    <article className="space-y-10" aria-labelledby="brief-title" data-testid="dossier">
      <header className="border-b border-border pb-6">
        <p className="smallcaps text-sm font-semibold text-signal">Talent market brief</p>
        <h1 id="brief-title" className="mt-1 font-display text-4xl leading-tight text-ink md:text-5xl">
          {req.role}, <span className="italic">{req.location}</span>
        </h1>
        {details.length > 0 && <p className="mt-2 text-sm text-muted">{details.join(" · ")}</p>}
      </header>

      <Section n={1} id="sec-summary" title="Summary">
        <p className="max-w-3xl font-display text-xl leading-relaxed text-ink md:text-2xl">{brief.summary}</p>
      </Section>

      <Section n={2} id="sec-insights" title="Insights">
        {brief.insights.length === 0 ? (
          <p className="text-sm text-muted">
            No insights for this run: there was not enough evidence (see Summary and Run notes).
          </p>
        ) : (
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
                <p className="num mt-auto text-xs text-muted">
                  Based on {ins.postings_behind} postings
                  {ins.evidence_posting_ids.length > 0 &&
                    ` · evidence: ${ins.evidence_posting_ids.join(", ")}`}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Section>

      <Section n={3} id="sec-recs" title="Recommendations">
        <div className="card grid gap-6 p-5 md:grid-cols-3">
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Suggested job title</p>
            <p className="mt-1 font-display text-xl text-ink">{rec.job_title}</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Salary band</p>
            {band?.low != null && band.high != null ? (
              <p className="num mt-1 text-lg text-ink">
                {money(band.low, band.currency)}–{money(band.high, band.currency)} ({band.period})
              </p>
            ) : (
              <p className="mt-1 text-ink">Not enough data</p>
            )}
            <p className="mt-0.5 text-xs text-muted">{band?.basis ?? "No salary data."}</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-muted">Lead the job description with</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {rec.lead_skills.length ? (
                rec.lead_skills.map((k) => (
                  <span key={k} className="rounded-full border border-teal/50 px-2.5 py-0.5 text-sm text-ink">
                    {k}
                  </span>
                ))
              ) : (
                <span className="text-sm text-muted">No skills to recommend.</span>
              )}
            </div>
          </div>
          {(rec.jd_tips.length > 0 || rec.next_steps.length > 0) && (
            <div className="space-y-1 text-sm text-ink md:col-span-3">
              {rec.jd_tips.map((t) => (
                <p key={t}>Tip: {t}</p>
              ))}
              {rec.next_steps.map((t) => (
                <p key={t}>Next step: {t}</p>
              ))}
            </div>
          )}
        </div>
      </Section>

      <Section n={4} id="sec-outlook" title="Hiring outlook">
        <div className="card flex flex-col items-start gap-4 p-5 sm:flex-row sm:items-center">
          <OutlookStamp label={brief.hiring_outlook.label} />
          <p className="text-ink">{brief.hiring_outlook.reason}</p>
        </div>
      </Section>

      <Section n={5} id="sec-notes" title="Run notes">
        <div className="card space-y-5 p-5 text-sm text-ink">
          {thinNotes.map((t) => (
            <p
              key={t}
              role="note"
              data-testid="thin-note"
              className="flex items-start gap-2 rounded-lg border border-competitive/60 px-3 py-2"
            >
              <AlertTriangle size={16} className="mt-0.5 shrink-0 text-competitive" aria-hidden />
              {t}
            </p>
          ))}
          <div>
            <h3 className="mb-1 font-medium">Questions and answers</h3>
            {rn.questions_and_answers.length === 0 ? (
              <p className="text-muted">The request was clear; no questions were asked.</p>
            ) : (
              <ul className="space-y-1">
                {rn.questions_and_answers.map((q, i) => (
                  <li key={i}>
                    <span className="text-muted">Round {q.round}:</span> {q.question}{" "}
                    <span className="text-signal">→ {q.answer}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <dl className="num grid grid-cols-2 gap-3 sm:grid-cols-6">
            {[
              ["Fetched", rn.postings_fetched],
              ["Unique", rn.postings_unique],
              ["Relevant", rn.postings_relevant],
              ["Analysed", rn.postings_analysed],
              ["Batches", rn.batches_run],
              ["Fetch rounds", rn.fetch_attempts],
            ].map(([k, v]) => (
              <div key={k}>
                <dt className="font-sans text-[11px] uppercase tracking-wide text-muted">{k}</dt>
                <dd className="text-lg">{v}</dd>
              </div>
            ))}
          </dl>
          <div>
            <h3 className="mb-1 font-medium">Broadening steps</h3>
            <List items={rn.broadening_steps} empty="No broadening was needed." />
          </div>
          <div>
            <h3 className="mb-1 font-medium">Assumptions</h3>
            <List items={otherAssumptions} empty="None." />
          </div>
          <div>
            <h3 className="mb-1 font-medium">Errors and retries</h3>
            <List items={rn.errors} empty="None." />
          </div>
          <p className="num text-xs text-muted">
            Data: {rn.data_source} · model: {rn.model_used} · generated {shortDate(rn.generated_at)}
          </p>
        </div>
      </Section>

      <nav aria-label="Brief downloads" className="flex flex-wrap gap-2 border-t border-border pt-6">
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
      </nav>
    </article>
  );
}
