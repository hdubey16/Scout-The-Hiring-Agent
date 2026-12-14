/**
 * Step 4's three dimensions, exactly as the backend computed them from the postings
 * (the UI computes nothing): demand & volume, compensation, skills.
 */
import type { ReactNode } from "react";
import type { MarketBrief } from "../api/types";
import { money } from "../lib/utils";

const pct = (x: number) => `${Math.round(x * 100)}%`;

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="card p-4">
      <h3 className="mb-2 text-[11px] font-medium uppercase tracking-wide text-muted">{title}</h3>
      <div className="space-y-1 text-sm text-ink">{children}</div>
    </div>
  );
}

export function MarketSnapshot({ brief }: { brief: MarketBrief }) {
  const s = brief.stats;
  const sal = s.salary;
  return (
    <div className="mb-4 grid gap-3 md:grid-cols-3" data-testid="market-snapshot">
      <Block title="Demand & volume">
        <p className="num">
          <strong>{s.relevant_count}</strong> relevant postings
        </p>
        <p className="num">
          Posted in last 7 / 14 / 30 days: {pct(s.recency.share_7d)} / {pct(s.recency.share_14d)} /{" "}
          {pct(s.recency.share_30d)}
        </p>
        {s.top_employers.length > 0 && (
          <ul className="num pt-1" aria-label="Top hiring employers">
            {s.top_employers.slice(0, 5).map((e) => (
              <li key={e.name} className="flex justify-between gap-2">
                <span className="truncate">{e.name}</span>
                <span className="text-muted">{e.count}</span>
              </li>
            ))}
          </ul>
        )}
      </Block>
      <Block title="Compensation">
        {sal && sal.median != null ? (
          <>
            <p className="num">
              Median <strong>{money(sal.median, sal.currency)}</strong> ({sal.period})
            </p>
            {sal.p25 != null && sal.p75 != null && (
              <p className="num">
                Middle 50%: {money(sal.p25, sal.currency)}–{money(sal.p75, sal.currency)}
              </p>
            )}
          </>
        ) : (
          <p className="text-muted">Not enough salary data for a range.</p>
        )}
        {sal?.source_currency && sal.fx_rate != null && (
          <p className="text-xs text-muted" data-testid="fx-note">
            Converted from {sal.source_currency} at 1 {sal.source_currency} = {sal.fx_rate} {sal.currency}{" "}
            (approximate reference rate; see Run notes).
          </p>
        )}
        <p className="num">
          Pay disclosed: {pct(sal?.disclosure_share ?? 0)} ({sal?.n_disclosed ?? 0} postings)
        </p>
      </Block>
      <Block title="Skills (counted once per posting)">
        {brief.top_skills.length ? (
          <ul className="num">
            {brief.top_skills.slice(0, 8).map((k) => (
              <li key={k.skill} className="flex justify-between gap-2">
                <span className="truncate">
                  {k.skill}
                  {k.variants_merged.length > 0 && (
                    <span className="text-muted"> (merged: {k.variants_merged.join(", ")})</span>
                  )}
                </span>
                <span className="shrink-0 text-muted">
                  {k.posting_count} · {pct(k.share)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted">No skills extracted.</p>
        )}
      </Block>
    </div>
  );
}
