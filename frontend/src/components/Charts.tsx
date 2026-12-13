/**
 * Brief charts. Colours come from the design tokens: Recharts writes SVG
 * attributes, where var(--x) does not resolve, so useTokens() reads the
 * computed values and recomputes them when the theme changes.
 * Every chart has a title, a one-line takeaway and a "View data" table.
 */
import { useMemo, useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Posting, SalaryStats, SkillCount } from "../api/types";
import { compactMoney, money, pct } from "../lib/utils";
import { useTheme } from "../theme/ThemeProvider";

function useTokens() {
  const { resolved } = useTheme();
  return useMemo(() => {
    const cs = getComputedStyle(document.documentElement);
    const v = (n: string) => cs.getPropertyValue(n).trim() || "#888";
    // The theme is part of the value: CSS variables change when it does.
    return {
      theme: resolved,
      ink: v("--ink"),
      muted: v("--muted"),
      border: v("--border"),
      surface: v("--surface"),
      signal: v("--signal"),
      teal: v("--teal"),
      surface2: v("--surface-2"),
    };
  }, [resolved]);
}

function ChartCard({
  title,
  takeaway,
  table,
  children,
  id,
}: {
  title: string;
  takeaway: string;
  table: { head: string[]; rows: (string | number)[][] };
  children: ReactNode;
  id: string;
}) {
  const [showData, setShowData] = useState(false);
  return (
    <figure className="card flex flex-col p-4" aria-labelledby={`${id}-t`}>
      <div className="mb-2 flex items-start justify-between gap-3">
        <div>
          <h3 id={`${id}-t`} className="font-display text-lg text-ink">
            {title}
          </h3>
          <figcaption className="text-sm text-muted">{takeaway}</figcaption>
        </div>
        <button
          type="button"
          onClick={() => setShowData((s) => !s)}
          aria-expanded={showData}
          className="no-print shrink-0 rounded-lg px-2 py-1 text-xs text-muted underline-offset-2 hover:text-ink hover:underline"
        >
          {showData ? "View chart" : "View data"}
        </button>
      </div>
      {showData ? (
        <div className="max-h-72 overflow-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                {table.head.map((h) => (
                  <th
                    key={h}
                    scope="col"
                    className="border-b border-border py-1.5 text-left text-xs font-medium uppercase tracking-wide text-muted"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i} className="border-b border-border/60">
                  {r.map((c, j) => (
                    <td key={j} className={j > 0 ? "num py-1.5 text-ink" : "py-1.5 text-ink"}>
                      {c}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div
          role="img"
          aria-label={`${title}. ${takeaway} Use "View data" for the full table.`}
          className="min-h-0"
        >
          {children}
        </div>
      )}
    </figure>
  );
}

const axisTick = (fill: string) => ({ fill, fontSize: 11, fontFamily: "var(--font-mono)" });

export function SalaryChart({ salary }: { salary: SalaryStats }) {
  const t = useTokens();
  const points = salary.values.map((v, i) => ({ x: v, y: ((i * 37) % 17) / 17 }));
  const cur = salary.currency;
  return (
    <ChartCard
      id="salary"
      title="Salary (employer-disclosed, annual)"
      takeaway={
        salary.sufficient
          ? `Middle 50% earn ${money(salary.p25, cur)}–${money(salary.p75, cur)}; median ${money(salary.median, cur)} (n = ${salary.n_disclosed}).`
          : `Only ${salary.n_disclosed} employer-disclosed salaries: not enough for a reliable band.`
      }
      table={{
        head: ["Posting", `Annual ${cur}`],
        rows: salary.values.map((v, i) => [`#${i + 1}`, money(v, cur)]),
      }}
    >
      <div className="h-44">
        <ResponsiveContainer>
          <ScatterChart accessibilityLayer={false} margin={{ top: 22, right: 18, bottom: 4, left: 4 }}>
            <XAxis
              type="number"
              dataKey="x"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(v) => compactMoney(v, cur)}
              tick={axisTick(t.muted)}
              stroke={t.border}
            />
            <YAxis type="number" dataKey="y" hide domain={[-0.2, 1.2]} />
            <Scatter data={points} fill={t.teal} fillOpacity={0.7} />
            {salary.sufficient &&
              (["p25", "median", "p75"] as const).map((k) => (
                <ReferenceLine
                  key={k}
                  x={salary[k] ?? 0}
                  stroke={k === "median" ? t.signal : t.ink}
                  strokeDasharray={k === "median" ? undefined : "4 3"}
                  label={{ value: k === "median" ? "median" : k, position: "top", fill: t.ink, fontSize: 11 }}
                />
              ))}
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

/** Hover card for a skill bar: counts plus the spelling variants merged into it. */
function SkillTooltip({ active, payload }: { active?: boolean; payload?: readonly { payload?: unknown }[] }) {
  const s = active ? (payload?.[0]?.payload as (SkillCount & { pctShare: number }) | undefined) : undefined;
  if (!s) return null;
  return (
    <div className="card px-3 py-2 text-xs">
      <p className="font-medium text-ink">{s.skill}</p>
      <p className="num text-muted">
        {s.posting_count} postings · {s.pctShare}%
      </p>
      {s.variants_merged.length > 0 && (
        <p className="text-muted">
          {s.skill} ← {s.variants_merged.join(", ")}
        </p>
      )}
    </div>
  );
}

export function SkillsChart({ skills }: { skills: SkillCount[] }) {
  const t = useTokens();
  const data = skills.slice(0, 12).map((s) => ({ ...s, pctShare: Math.round(s.share * 1000) / 10 }));
  const top = data[0];
  return (
    <ChartCard
      id="skills"
      title="Top skills"
      takeaway={
        top
          ? `${top.skill} leads, in ${top.posting_count} postings (${pct(top.share)}).`
          : "No skills extracted."
      }
      table={{
        head: ["Skill", "Postings", "Share", "Merged variants"],
        rows: skills.map((s) => [
          s.skill,
          s.posting_count,
          pct(s.share, 1),
          s.variants_merged.join(", ") || "—",
        ]),
      }}
    >
      <div style={{ height: Math.max(160, data.length * 26 + 20) }}>
        <ResponsiveContainer>
          <BarChart
            accessibilityLayer={false}
            data={data}
            layout="vertical"
            margin={{ top: 0, right: 40, bottom: 0, left: 0 }}
          >
            <CartesianGrid horizontal={false} stroke={t.border} />
            <XAxis type="number" dataKey="pctShare" unit="%" tick={axisTick(t.muted)} stroke={t.border} />
            <YAxis
              type="category"
              dataKey="skill"
              width={150}
              tick={{ fill: t.ink, fontSize: 12 }}
              stroke={t.border}
            />
            <Tooltip cursor={{ fill: t.surface2 }} content={SkillTooltip} />
            <Bar dataKey="pctShare" fill={t.teal} radius={[0, 4, 4, 0]} isAnimationActive={false}>
              <LabelList dataKey="posting_count" position="right" fill={t.ink} fontSize={11} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

export function EmployersChart({
  employers,
  total,
}: {
  employers: { name: string; count: number }[];
  total: number;
}) {
  const t = useTokens();
  const top = employers[0];
  return (
    <ChartCard
      id="employers"
      title="Top employers"
      takeaway={top ? `${top.name} posts most, with ${top.count} of ${total} postings.` : "No employer data."}
      table={{ head: ["Employer", "Postings"], rows: employers.map((e) => [e.name, e.count]) }}
    >
      <div style={{ height: Math.max(140, employers.length * 26 + 20) }}>
        <ResponsiveContainer>
          <BarChart
            accessibilityLayer={false}
            data={employers}
            layout="vertical"
            margin={{ top: 0, right: 30, bottom: 0, left: 0 }}
          >
            <XAxis type="number" allowDecimals={false} tick={axisTick(t.muted)} stroke={t.border} />
            <YAxis
              type="category"
              dataKey="name"
              width={150}
              tick={{ fill: t.ink, fontSize: 12 }}
              stroke={t.border}
            />
            <Bar dataKey="count" fill={t.signal} radius={[0, 4, 4, 0]} isAnimationActive={false}>
              <LabelList dataKey="count" position="right" fill={t.ink} fontSize={11} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}

function weeklyCounts(postings: Posting[]): { week: string; count: number }[] {
  const buckets = new Map<string, number>();
  for (const p of postings) {
    if (!p.created) continue;
    const d = new Date(p.created);
    if (Number.isNaN(d.getTime())) continue;
    const monday = new Date(
      Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - ((d.getUTCDay() + 6) % 7)),
    );
    const key = monday.toISOString().slice(0, 10);
    buckets.set(key, (buckets.get(key) ?? 0) + 1);
  }
  return [...buckets.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([week, count]) => ({ week, count }));
}

export function RecencyChart({ postings }: { postings: Posting[] }) {
  const t = useTokens();
  const data = weeklyCounts(postings);
  const latest = data[data.length - 1];
  return (
    <ChartCard
      id="recency"
      title="Postings by week"
      takeaway={latest ? `${latest.count} postings in the week of ${latest.week}.` : "No dated postings."}
      table={{ head: ["Week starting", "Postings"], rows: data.map((d) => [d.week, d.count]) }}
    >
      <div className="h-44">
        <ResponsiveContainer>
          <BarChart
            accessibilityLayer={false}
            data={data}
            margin={{ top: 16, right: 8, bottom: 0, left: -18 }}
          >
            <XAxis
              dataKey="week"
              tickFormatter={(w: string) => w.slice(5)}
              tick={axisTick(t.muted)}
              stroke={t.border}
            />
            <YAxis allowDecimals={false} tick={axisTick(t.muted)} stroke={t.border} />
            <Bar dataKey="count" fill={t.teal} radius={[4, 4, 0, 0]} isAnimationActive={false}>
              <LabelList dataKey="count" position="top" fill={t.ink} fontSize={11} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
