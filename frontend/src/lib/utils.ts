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
