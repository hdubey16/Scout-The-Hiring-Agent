/**
 * WCAG AA contrast for every text/background token pair, in both themes.
 * Parses src/theme/tokens.css (the single source of colours), so changing a
 * token re-checks it automatically. Body text needs 4.5:1; UI/large 3:1.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(__dirname, "../theme/tokens.css"), "utf8");

function block(selector: string): Record<string, string> {
  const m = css.match(new RegExp(`${selector.replace(".", "\\.")}\\s*\\{([\\s\\S]*?)\\}`));
  const out: Record<string, string> = {};
  for (const [, k, v] of m![1].matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) out[k] = v;
  return out;
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function ratio(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const BACKGROUNDS = ["bg", "surface", "surface-2"];
const TEXT = ["ink", "muted", "signal", "teal", "favourable", "competitive", "hard"];

for (const [name, selector] of [
  ["light", ":root"],
  ["dark", ".dark"],
] as const) {
  describe(`${name} theme`, () => {
    const t = block(selector);
    for (const fg of TEXT) {
      for (const bg of BACKGROUNDS) {
        it(`${fg} on ${bg} >= 4.5`, () => {
          expect(ratio(t[fg], t[bg])).toBeGreaterThanOrEqual(4.5);
        });
      }
    }
    it("signal-ink on signal (primary button) >= 4.5", () => {
      expect(ratio(t["signal-ink"], t.signal)).toBeGreaterThanOrEqual(4.5);
    });
    it("focus ring (signal) on bg >= 3", () => {
      expect(ratio(t.signal, t.bg)).toBeGreaterThanOrEqual(3);
    });
  });
}
