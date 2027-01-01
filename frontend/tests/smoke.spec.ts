import { expect, test } from "@playwright/test";

test("hero loads with the InferAI design", async ({ page }) => {
  await page.goto("/#ask");
  await expect(page.getByRole("heading", { name: /Talk to your infrastructure/i })).toBeVisible();
  await expect(page.getByText("Built for Fly.io Hack-mas")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Ask a question" })).toBeVisible();
  await expect(page.getByText("Read-only. VoiceOps observes; it does not change your systems.")).toBeVisible();
});

test("empty workspace shows the Connect GitHub state", async ({ page }) => {
  // Desktop and mobile projects share one test backend; another test may
  // have loaded samples first, so reset to the empty workspace here.
  await page.request.delete("/api/samples");
  await page.goto("/#ask");
  await expect(page.getByText("Connect GitHub to see your systems")).toBeVisible();
  await expect(page.getByRole("button", { name: "Connect GitHub" }).first()).toBeVisible();
});

test("sample data loads, a question is cited, and Why shows the verbatim source", async ({ page }) => {
  await page.request.delete("/api/samples");
  await page.goto("/#ask");
  await page.getByRole("button", { name: "Try the sample data" }).click();
  await expect(page.getByText("Sample data loaded")).toBeVisible();
  await page.locator("#question-input").fill("What changed recently?");
  await page.getByRole("button", { name: /^Send$/ }).click();
  await expect(page.getByText("Checkout is twice as fast")).toBeVisible();
  await expect(page.getByText("Cited", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Source 1/ }).click();
  await expect(page.getByRole("dialog")).toContainText("Checkout is twice as fast after the cart is rebuilt");
  await page.keyboard.press("Escape");
});

test("health question runs a fresh check", async ({ page }) => {
  await page.goto("/#ask");
  // Samples may already be loaded by an earlier test; the API call is idempotent.
  await page.request.post("/api/samples");
  await page.locator("#question-input").fill("Is the Sample Site up right now?");
  await page.getByRole("button", { name: /^Send$/ }).click();
  await expect(page.getByText(/Yes, Sample Site is up/)).toBeVisible({ timeout: 20000 });
});

test("insufficient evidence refusal is exact", async ({ page }) => {
  await page.goto("/#ask");
  await page.locator("#question-input").fill("What is the capital of France?");
  await page.getByRole("button", { name: /^Send$/ }).click();
  await expect(
    page.getByText("I couldn't find sufficient evidence in your connected systems to answer that question."),
  ).toBeVisible();
});

test("all four views are reachable and browser back works", async ({ page }) => {
  await page.goto("/#ask");
  for (const [label, heading] of [
    ["Systems", "Your systems"],
    ["History", "History"],
    ["Activity", "Activity"],
  ] as const) {
    await page.getByRole("button", { name: label, exact: true }).first().click();
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  }
  await page.goBack();
  await expect(page.getByRole("heading", { name: "History" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Your systems" })).toBeVisible();
});

test("the removed Integrations view is gone", async ({ page }) => {
  await page.goto("/#ask");
  await expect(
    page.getByRole("button", { name: "Integrations", exact: true }),
  ).toHaveCount(0);
  // A stale #integrations deep link falls back to Ask, not an
  // Integrations screen.
  await page.goto("/#integrations");
  await expect(
    page.getByRole("heading", { name: /Talk to your infrastructure/i }),
  ).toBeVisible();
  await expect(page.getByText("Connect GitHub in the Fly.io dashboard")).toHaveCount(0);
});

test("command palette opens and navigates", async ({ page }) => {
  await page.goto("/#ask");
  await page.waitForLoadState("networkidle");
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByPlaceholder("Type a command or search…").fill("Systems");
  await page.getByRole("option", { name: "Go to Systems" }).click();
  await expect(page.getByRole("heading", { name: "Your systems" })).toBeVisible();
});

test("no horizontal overflow on a 390px viewport", async ({ page }) => {
  await page.goto("/#ask");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
});
