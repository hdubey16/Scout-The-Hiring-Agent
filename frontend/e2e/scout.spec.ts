/**
 * End-to-end: start "Engineer, Texas" -> clarify card -> answer -> brief with an
 * outlook stamp, in both themes, against the real API (fake LLM + fake Adzuna).
 */
import { expect, test } from "@playwright/test";

const SHOTS = "../docs/screenshots";

for (const scheme of ["light", "dark"] as const) {
  test(`clarify, resume and brief (${scheme})`, async ({ page }) => {
    const consoleProblems: string[] = [];
    page.on("console", (m) => {
      if (m.type() === "error" || m.type() === "warning") consoleProblems.push(`${m.type()}: ${m.text()}`);
    });
    page.on("pageerror", (e) => consoleProblems.push(`pageerror: ${e.message}`));
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/");
    await expect(page.locator("html")).toHaveClass(scheme === "dark" ? /dark/ : /^(?!.*dark).*$/);

    await page.getByLabel("Role and location").fill("Engineer, Texas");
    await page.getByRole("button", { name: /Start scouting/ }).click();

    const card = page.getByTestId("clarify-card");
    await expect(card).toBeVisible({ timeout: 30_000 });
    await expect(card).toContainText("Question round 1 of 2");
    const threadUrl = page.url();

    await card.getByRole("button", { name: "software", exact: true }).click();
    const inputs = card.locator("input");
    await inputs.nth(1).fill("Whole state");
    await card.getByRole("button", { name: "Continue" }).click();

    const stamp = page.getByTestId("outlook-stamp").first();
    await expect(stamp).toBeVisible({ timeout: 60_000 });
    expect(page.url()).toBe(threadUrl); // same thread, resumed
    await expect(page.getByTestId("dossier")).toContainText("Software Engineer");
    await expect(page.getByText("Questions and answers")).toBeVisible();
    await expect(page.getByTestId("insight").first()).toBeVisible();
    // Every download link returns the real file for this run.
    for (const [name, check] of [
      ["JSON", (t: string) => JSON.parse(t).hiring_outlook.label],
      ["Markdown", (t: string) => t.startsWith("# Talent Market Brief")],
      ["CSV", (t: string) => t.split("\n")[0].startsWith("id,title,company")],
    ] as const) {
      const href = await page.getByRole("link", { name }).getAttribute("href");
      const res = await page.request.get(href!);
      expect(res.status(), name).toBe(200);
      expect(check(await res.text()), name).toBeTruthy();
    }
    await page.waitForTimeout(400); // let the stamp animation settle
    await page.screenshot({ path: `${SHOTS}/e2e-brief-${scheme}.png`, fullPage: true });
    expect(consoleProblems, "browser console must be clean").toEqual([]);
  });
}

test("refresh while paused restores the clarify card", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Role and location").fill("Engineer, Texas");
  await page.getByRole("button", { name: /Start scouting/ }).click();
  await expect(page.getByTestId("clarify-card")).toBeVisible({ timeout: 30_000 });
  await page.reload();
  await expect(page.getByTestId("clarify-card")).toBeVisible({ timeout: 15_000 });
});
