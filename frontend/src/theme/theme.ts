/**
 * Theme state helpers: read/write the saved mode (System | Light | Dark),
 * resolve it against the OS preference, and apply it to <html>.
 * Storage access is wrapped in try/catch: private windows and blocked site
 * data must fall back to System instead of crashing.
 * The inline script in index.html repeats resolve+apply before first paint.
 */
export type ThemeMode = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";
export const STORAGE_KEY = "scout-theme";

export function readMode(): ThemeMode {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return v === "light" || v === "dark" || v === "system" ? v : "system";
  } catch {
    return "system";
  }
}

export function writeMode(mode: ThemeMode): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    /* storage unavailable: the choice lasts for this page only */
  }
}

export function systemPrefersDark(): boolean {
  return typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function resolveTheme(mode: ThemeMode): ResolvedTheme {
  if (mode === "system") return systemPrefersDark() ? "dark" : "light";
  return mode;
}

export function applyTheme(resolved: ResolvedTheme, animate = false): void {
  const root = document.documentElement;
  if (animate && !prefersReducedMotion()) {
    root.classList.add("theme-transition");
    window.setTimeout(() => root.classList.remove("theme-transition"), 260);
  }
  root.classList.toggle("dark", resolved === "dark");
  root.style.colorScheme = resolved;
}
