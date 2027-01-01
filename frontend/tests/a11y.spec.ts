import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

for (const view of ["ask", "systems", "history", "activity"] as const) {
  test(`axe: ${view} has no violations`, async ({ page }) => {
    await page.goto(`/#${view}`);
    await page.waitForTimeout(1000);
    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations).toEqual([]);
  });
}
