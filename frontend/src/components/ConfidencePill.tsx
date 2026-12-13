import type { Confidence } from "../api/types";

/**
 * Confidence as shape + text, never colour alone:
 * High = filled circle, Medium = half-filled, Low = outline.
 */
export function ConfidencePill({ level }: { level: Confidence }) {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-0.5 text-xs font-medium text-ink"
      data-testid="confidence-pill"
      data-level={level}
    >
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden className="text-teal">
        <circle cx="5" cy="5" r="4" fill="none" stroke="currentColor" strokeWidth="1.5" />
        {level === "High" && <circle cx="5" cy="5" r="4" fill="currentColor" />}
        {level === "Medium" && <path d="M5 1 A4 4 0 0 0 5 9 Z" fill="currentColor" />}
      </svg>
      {level} confidence
    </span>
  );
}
