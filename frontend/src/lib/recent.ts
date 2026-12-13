/** "Recent scouts" list in localStorage (per browser; wrapped in try/catch). */
import type { OutlookLabel } from "../api/types";

export interface RecentScout {
  thread_id: string;
  role: string;
  location: string;
  outlook: OutlookLabel | null;
  date: string;
}

const KEY = "scout-recent";
const MAX = 8;

export function readRecent(): RecentScout[] {
  try {
    const raw = window.localStorage.getItem(KEY);
    const list = raw ? (JSON.parse(raw) as RecentScout[]) : [];
    return Array.isArray(list) ? list.filter((r) => r && typeof r.thread_id === "string") : [];
  } catch {
    return [];
  }
}

export function saveRecent(entry: RecentScout): void {
  try {
    const list = [entry, ...readRecent().filter((r) => r.thread_id !== entry.thread_id)].slice(0, MAX);
    window.localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* storage unavailable: recents are a convenience only */
  }
}
