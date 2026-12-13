/**
 * Captures every screen in both themes into docs/screenshots/ for visual review
 * and the README. Not an assertion-heavy test; it fails only if a screen breaks.
 */
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "../docs/screenshots";
const settle = (page: Page) => page.waitForTimeout(500);

async function start(page: Page, text: string, approve = false) {
  await page.goto("/");
  await page.getByLabel("Role and location").fill(text);
  if (approve) {
    await page.getByRole("button", { name: /Details/ }).click();
    await page.getByRole("switch").click();
  }
  await page.getByRole("button", { name: /Start scouting/ }).click();
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    test.beforeEach(async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
    });

    test("home", async ({ page }) => {
      await page.goto("/");
      await page.getByRole("button", { name: /Details/ }).click();
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/home-${scheme}.png` });
    });

    test("mission + clarify + brief + postings", async ({ page }) => {
      await start(page, "Engineer, Texas");
      await expect(page.getByTestId("clarify-card")).toBeVisible({ timeout: 30_000 });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/clarify-${scheme}.png` });
      const card = page.getByTestId("clarify-card");
      await card.getByRole("button", { name: "software", exact: true }).click();
      await card.locator("input").nth(1).fill("Whole state");
      await card.getByRole("button", { name: "Continue" }).click();
      await page.waitForTimeout(1500);
      await page.screenshot({ path: `${SHOTS}/mission-${scheme}.png` });
      await expect(page.getByTestId("dossier")).toBeVisible({ timeout: 60_000 });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/brief-${scheme}.png`, fullPage: true });
      await page
        .getByTestId("insight")
        .first()
        .getByRole("button", { name: /Show evidence/ })
        .click();
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/evidence-${scheme}.png` });
      await page.keyboard.press("Escape");
      await page.getByRole("tab", { name: /Postings/ }).click();
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/postings-${scheme}.png` });
    });

    test("plan approval", async ({ page }) => {
      await start(page, "Data Analyst, Bangalore", true);
      await expect(page.getByTestId("plan-editor")).toBeVisible({ timeout: 30_000 });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/plan-${scheme}.png` });
    });

    test("zero postings", async ({ page }) => {
      await start(page, "Nowhere Role, Pune");
      await expect(page.getByTestId("empty-state")).toBeVisible({ timeout: 60_000 });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/empty-${scheme}.png`, fullPage: true });
    });

    test("backend unreachable", async ({ page }) => {
      await page.route("**/api/health", (r) => r.abort());
      await page.goto("/");
      await expect(page.getByTestId("error-card")).toBeVisible();
      await page.screenshot({ path: `${SHOTS}/error-${scheme}.png` });
    });

    test("mobile run", async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 812 });
      await start(page, "Engineer, Texas");
      await expect(page.getByTestId("clarify-card")).toBeVisible({ timeout: 30_000 });
      await settle(page);
      await page.screenshot({ path: `${SHOTS}/mobile-clarify-${scheme}.png`, fullPage: true });
    });
  });
}
