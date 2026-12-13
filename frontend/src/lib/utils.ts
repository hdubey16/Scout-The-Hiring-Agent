import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

const SYMBOL: Record<string, string> = { USD: "$", GBP: "£", EUR: "€", INR: "₹" };

/** "₹12,40,000"-style output is avoided on purpose: one grouping style everywhere. */
export function money(value: number | null | undefined, currency: string): string {
  if (value == null) return "n/a";
  const sym = SYMBOL[currency];
  const n = Math.round(value).toLocaleString("en-US");
  return sym ? `${sym}${n}` : `${currency} ${n}`;
}

export function compactMoney(value: number, currency: string): string {
  const sym = SYMBOL[currency] ?? "";
  const abs = Math.abs(value);
  const txt =
    abs >= 1e6 ? `${(value / 1e6).toFixed(1)}M` : abs >= 1e3 ? `${Math.round(value / 1e3)}k` : `${value}`;
  return `${sym}${txt}`;
}

export function pct(share: number | null | undefined, digits = 0): string {
  return share == null ? "n/a" : `${(share * 100).toFixed(digits)}%`;
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "n/a"
    : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export function clockTime(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** Extract example options from a question like "Which kind: software, civil, or other?" */
export function questionOptions(question: string): string[] {
  const m = question.match(/:\s*([^?]+)\??\s*$/) ?? question.match(/\(([^)]+)\)/);
  if (!m) return [];
  const parts = m[1]
    .split(/,|\bor\b/i)
    .map((s) =>
      s
        .trim()
        .replace(/^(e\.g\.|eg)\s*/i, "")
        .replace(/[.?]$/, ""),
    )
    .filter((s) => s.length > 0 && s.length <= 30);
  return parts.length >= 2 ? Array.from(new Set(parts)) : [];
}
