import { ArrowDown, ArrowUp, ExternalLink, Search } from "lucide-react";
import { useMemo, useState } from "react";
import type { Posting } from "../api/types";
import { money, shortDate } from "../lib/utils";
import { Button, inputClass } from "./ui";

type SortKey = "title" | "company" | "location" | "created" | "salary";
const PAGE = 25;

const salaryValue = (p: Posting) => {
  if (p.salary_min && p.salary_max) return (p.salary_min + p.salary_max) / 2;
  return p.salary_min ?? p.salary_max ?? -1;
};

/** Searchable, sortable, paginated table of every relevant posting. */
export function PostingsTable({ postings, currency }: { postings: Posting[]; currency: string }) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "created", dir: -1 });
  const [page, setPage] = useState(0);

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const filtered = needle
      ? postings.filter((p) => `${p.title} ${p.company} ${p.location}`.toLowerCase().includes(needle))
      : postings;
    const val = (p: Posting): string | number =>
      sort.key === "salary"
        ? salaryValue(p)
        : sort.key === "created"
          ? (p.created ?? "")
          : p[sort.key].toLowerCase();
    return [...filtered].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * sort.dir);
  }, [postings, q, sort]);

  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const current = rows.slice(page * PAGE, page * PAGE + PAGE);
  const header = (key: SortKey, label: string) => {
    const active = sort.key === key;
    return (
      <th
        scope="col"
        aria-sort={active ? (sort.dir === 1 ? "ascending" : "descending") : "none"}
        className="border-b border-border py-2 pr-3 text-left text-xs font-medium uppercase tracking-wide text-muted"
      >
        <button
          type="button"
          className="inline-flex items-center gap-1 hover:text-ink"
          onClick={() => {
            setSort({ key, dir: active ? (sort.dir === 1 ? -1 : 1) : 1 });
            setPage(0);
          }}
        >
          {label}
          {active &&
            (sort.dir === 1 ? <ArrowUp size={12} aria-hidden /> : <ArrowDown size={12} aria-hidden />)}
        </button>
      </th>
    );
  };

  return (
    <section aria-label="Relevant postings" className="card p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full max-w-xs">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <label htmlFor="posting-search" className="sr-only">
            Search postings
          </label>
          <input
            id="posting-search"
            className={`${inputClass} pl-9`}
            placeholder="Search title, company, place"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(0);
            }}
          />
        </div>
        <p className="text-sm text-muted">
          <span className="num">{rows.length}</span> postings
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-sm">
          <thead>
            <tr>
              {header("title", "Title")}
              {header("company", "Company")}
              {header("location", "Location")}
              {header("created", "Posted")}
              {header("salary", "Salary")}
              <th
                scope="col"
                className="border-b border-border py-2 text-left text-xs font-medium uppercase tracking-wide text-muted"
              >
                Link
              </th>
            </tr>
          </thead>
          <tbody>
            {current.map((p) => (
              <tr key={p.id} className="border-b border-border/60 align-top hover:bg-surface-2/60">
                <td className="py-2 pr-3 text-ink">{p.title}</td>
                <td className="py-2 pr-3 text-ink">{p.company}</td>
                <td className="py-2 pr-3 text-muted">{p.location}</td>
                <td className="num py-2 pr-3 text-muted">{shortDate(p.created)}</td>
                <td className="num py-2 pr-3 text-ink">
                  {p.salary_min || p.salary_max ? (
                    money(salaryValue(p), currency)
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                  {p.salary_is_predicted && (
                    <span className="ml-1.5 rounded border border-border px-1 py-px font-sans text-[10px] uppercase text-muted">
                      estimated
                    </span>
                  )}
                </td>
                <td className="py-2">
                  {p.url && (
                    <a
                      href={p.url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="inline-flex text-signal"
                      aria-label={`Open ${p.title} on Adzuna (new tab)`}
                    >
                      <ExternalLink size={15} aria-hidden />
                    </a>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <nav aria-label="Pagination" className="mt-3 flex items-center justify-end gap-2 text-sm">
          <Button size="sm" onClick={() => setPage((p) => Math.max(0, p - 1))} disabled={page === 0}>
            Previous
          </Button>
          <span className="num text-muted">
            {page + 1} / {pages}
          </span>
          <Button
            size="sm"
            onClick={() => setPage((p) => Math.min(pages - 1, p + 1))}
            disabled={page >= pages - 1}
          >
            Next
          </Button>
        </nav>
      )}
    </section>
  );
}
