import { motion } from "framer-motion";
import { Map as MapIcon, Plus } from "lucide-react";
import { useState, type KeyboardEvent } from "react";
import type { SearchPlan } from "../api/types";
import { Button, Chip, Label, Segmented, Slider, inputClass } from "./ui";

/** Client-side check that mirrors the backend SearchPlan schema limits. */
export function validatePlan(p: SearchPlan): string[] {
  const errs: string[] = [];
  if (p.title_variants.length < 1) errs.push("Add at least one title variant.");
  if (p.title_variants.length > 8) errs.push("Use at most 8 title variants.");
  if (p.max_days_old < 1 || p.max_days_old > 365) errs.push("Date range must be 1–365 days.");
  if (p.target_postings < 10 || p.target_postings > 600) errs.push("Target must be 10–600 postings.");
  return errs;
}

function ChipInput({
  id,
  label,
  values,
  onChange,
}: {
  id: string;
  label: string;
  values: string[];
  onChange: (v: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  };
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <div className="flex flex-wrap items-center gap-2">
        {values.map((v) => (
          <Chip key={v} onRemove={() => onChange(values.filter((x) => x !== v))}>
            {v}
          </Chip>
        ))}
        <span className="inline-flex items-center gap-1">
          <input
            id={id}
            className={`${inputClass} h-8 w-40`}
            value={draft}
            placeholder="Add…"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e: KeyboardEvent) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
          />
          <Button type="button" size="sm" variant="ghost" onClick={add} aria-label={`Add to ${label}`}>
            <Plus size={14} aria-hidden />
          </Button>
        </span>
      </div>
    </div>
  );
}

const DAYS = [7, 14, 30, 60] as const;

export function PlanEditor({
  plan,
  onApprove,
}: {
  plan: SearchPlan;
  onApprove: (edits: Partial<SearchPlan> | undefined) => Promise<void> | void;
}) {
  const [draft, setDraft] = useState<SearchPlan>(plan);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const errors = validatePlan(draft);
  const changed = JSON.stringify(draft) !== JSON.stringify(plan);
  const set = <K extends keyof SearchPlan>(k: K, v: SearchPlan[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const dayValue = (
    DAYS.find((d) => d === draft.max_days_old) ?? 30
  ).toString() as `${(typeof DAYS)[number]}`;

  async function approve() {
    if (errors.length) return;
    setBusy(true);
    setError(null);
    try {
      const edits = changed
        ? {
            title_variants: draft.title_variants,
            where: draft.where,
            max_days_old: draft.max_days_old,
            target_postings: draft.target_postings,
            include_keywords: draft.include_keywords,
            exclude_keywords: draft.exclude_keywords,
          }
        : undefined;
      await onApprove(edits);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not approve the plan.");
      setBusy(false);
    }
  }

  return (
    <motion.section
      aria-labelledby="plan-title"
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.22 }}
      className="card border-competitive/60 p-5"
      data-testid="plan-editor"
    >
      <div className="mb-4 flex items-start gap-3">
        <MapIcon className="mt-0.5 text-competitive" size={20} aria-hidden />
        <div>
          <h2 id="plan-title" className="font-display text-xl text-ink">
            Approve the search plan
          </h2>
          <p className="text-sm text-muted">{plan.rationale}</p>
        </div>
      </div>
      <div className="space-y-5">
        <ChipInput
          id="plan-variants"
          label="Title variants"
          values={draft.title_variants}
          onChange={(v) => set("title_variants", v)}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="plan-where">Location</Label>
            <input
              id="plan-where"
              className={inputClass}
              value={draft.where}
              onChange={(e) => set("where", e.target.value)}
            />
            <p className="mt-1 text-xs text-muted">
              Country: <span className="num">{draft.country.toUpperCase()}</span> (fixed)
            </p>
          </div>
          <div>
            <span className="mb-1.5 block text-xs font-medium uppercase tracking-wide text-muted">
              Date range
            </span>
            <Segmented
              label="Date range"
              value={dayValue}
              options={DAYS.map((d) => ({ value: `${d}` as typeof dayValue, label: `${d}d` }))}
              onChange={(v) => set("max_days_old", Number(v))}
            />
          </div>
        </div>
        <div>
          <span className="mb-2 flex justify-between text-xs font-medium uppercase tracking-wide text-muted">
            Target postings <span className="num normal-case text-ink">{draft.target_postings}</span>
          </span>
          <Slider
            label="Target postings"
            value={draft.target_postings}
            min={10}
            max={600}
            step={10}
            onChange={(v) => set("target_postings", v)}
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <ChipInput
            id="plan-include"
            label="Include keywords"
            values={draft.include_keywords}
            onChange={(v) => set("include_keywords", v)}
          />
          <ChipInput
            id="plan-exclude"
            label="Exclude keywords"
            values={draft.exclude_keywords}
            onChange={(v) => set("exclude_keywords", v)}
          />
        </div>
        {(errors.length > 0 || error) && (
          <ul role="alert" className="space-y-1 text-sm text-hard">
            {[...errors, ...(error ? [error] : [])].map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
        <div className="flex gap-3">
          <Button variant="primary" onClick={() => void approve()} disabled={busy || errors.length > 0}>
            Approve and fetch
          </Button>
          <Button variant="ghost" onClick={() => setDraft(plan)} disabled={busy || !changed}>
            Reset
          </Button>
        </div>
      </div>
    </motion.section>
  );
}
