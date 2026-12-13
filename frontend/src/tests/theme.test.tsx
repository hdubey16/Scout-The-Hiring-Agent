import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readMode, resolveTheme, STORAGE_KEY, writeMode } from "../theme/theme";
import { ThemeProvider, useTheme } from "../theme/ThemeProvider";

function mockMatchMedia(dark: boolean) {
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({
    matches: q.includes("dark") ? dark : false,
    media: q,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

/** Execute the literal inline script from index.html (the no-flash guard). */
function runInlineScript() {
  const html = readFileSync(resolve(__dirname, "../../index.html"), "utf8");
  const src = html.match(/<script id="theme-init">([\s\S]*?)<\/script>/)![1];
  new Function(src)();
}

afterEach(() => vi.restoreAllMocks());

describe("theme storage", () => {
  it("persists and reads the mode", () => {
    writeMode("dark");
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("dark");
    expect(readMode()).toBe("dark");
  });

  it("falls back to system when storage throws or holds junk", () => {
    window.localStorage.setItem(STORAGE_KEY, "purple");
    expect(readMode()).toBe("system");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(readMode()).toBe("system");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => writeMode("light")).not.toThrow();
  });

  it("resolves system against the OS preference", () => {
    mockMatchMedia(true);
    expect(resolveTheme("system")).toBe("dark");
    mockMatchMedia(false);
    expect(resolveTheme("system")).toBe("light");
    expect(resolveTheme("dark")).toBe("dark");
  });
});

describe("no-flash inline script", () => {
  it("applies the saved dark theme before React mounts", () => {
    mockMatchMedia(false);
    window.localStorage.setItem(STORAGE_KEY, "dark");
    runInlineScript();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(document.documentElement.style.colorScheme).toBe("dark");
  });

  it("follows the OS when the mode is system", () => {
    mockMatchMedia(true);
    runInlineScript();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("survives blocked storage", () => {
    mockMatchMedia(false);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => runInlineScript()).not.toThrow();
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});

function Probe() {
  const { mode, resolved, setMode } = useTheme();
  return (
    <div>
      <span data-testid="state">
        {mode}/{resolved}
      </span>
      <button onClick={() => setMode("dark")}>dark</button>
      <button onClick={() => setMode("light")}>light</button>
    </div>
  );
}

describe("ThemeProvider", () => {
  it("switches, applies the class and persists the choice", async () => {
    mockMatchMedia(false);
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    );
    expect(screen.getByTestId("state")).toHaveTextContent("system/light");
    await act(async () => userEvent.click(screen.getByText("dark")));
    expect(screen.getByTestId("state")).toHaveTextContent("dark/dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(window.localStorage.getItem(STORAGE_KEY)).toBe("dark");
    await act(async () => userEvent.click(screen.getByText("light")));
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});
