import * as Dialog from "@radix-ui/react-dialog";
import { ExternalLink, X } from "lucide-react";
import type { Insight, Posting } from "../api/types";
import { money, shortDate } from "../lib/utils";

function salaryText(p: Posting, currency: string): string {
  if (!p.salary_min && !p.salary_max) return "No salary listed";
  const range =
    p.salary_min && p.salary_max && p.salary_min !== p.salary_max
      ? `${money(p.salary_min, currency)}–${money(p.salary_max, currency)}`
      : money(p.salary_min ?? p.salary_max, currency);
  return p.salary_is_predicted ? `${range} (Adzuna estimate)` : range;
}

/** Side drawer listing the postings an insight rests on. */
export function EvidenceDrawer({
  insight,
  postings,
  currency,
  open,
  onOpenChange,
}: {
  insight: Insight | null;
  postings: Posting[];
  currency: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const byId = new Map(postings.map((p) => [p.id, p]));
  const items = (insight?.evidence_posting_ids ?? []).map((id) => byId.get(id)).filter(Boolean) as Posting[];
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[1px]" />
        <Dialog.Content className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-border bg-surface shadow-card focus:outline-none">
          <div className="flex items-start justify-between gap-3 border-b border-border p-5">
            <div>
              <Dialog.Title className="font-display text-xl text-ink">Evidence</Dialog.Title>
              <Dialog.Description className="mt-1 text-sm text-muted">{insight?.text}</Dialog.Description>
            </div>
            <Dialog.Close
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-ink"
              aria-label="Close evidence"
            >
              <X size={18} aria-hidden />
            </Dialog.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-5">
            <p className="mb-3 text-xs text-muted">
              Showing <span className="num">{items.length}</span> example postings of{" "}
              <span className="num">{insight?.postings_behind ?? 0}</span> behind this insight.
            </p>
            {items.length === 0 && (
              <p className="text-sm text-muted">No example postings were attached to this insight.</p>
            )}
            <ul className="space-y-3">
              {items.map((p) => (
                <li key={p.id} className="rounded-xl border border-border p-3">
                  <p className="font-medium text-ink">{p.title}</p>
                  <p className="text-sm text-muted">
                    {p.company} · {p.location}
                  </p>
                  <p className="num mt-1 text-xs text-muted">
                    {shortDate(p.created)} · {salaryText(p, currency)}
                  </p>
                  {p.url && (
                    <a
                      href={p.url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="mt-2 inline-flex items-center gap-1 text-sm text-signal underline-offset-2 hover:underline"
                    >
                      View on Adzuna <ExternalLink size={13} aria-hidden />
                      <span className="sr-only">(opens in a new tab)</span>
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
