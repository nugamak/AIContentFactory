import { type Page, expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

const errors: string[] = [];

// These flows are written against the English UI; i18n.spec.ts covers Russian.
test.beforeEach(async ({ page }) => {
  errors.length = 0;
  await useLanguage(page, "en");
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
});

test.afterEach(() => {
  expect(errors, "browser console errors").toEqual([]);
});

async function pickAccount(page: Page, name: string) {
  await page.getByLabel("Current account").selectOption({ label: name });
}

test("dashboard shows live state and both accounts", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Right now" })).toBeVisible();
  await expect(page.getByText(/Factory is (running|idle|stopped|degraded)/)).toBeVisible();
  const accounts = page.getByRole("region", { name: "Accounts" });
  await expect(accounts.getByText("Gaming", { exact: true })).toBeVisible();
  await expect(accounts.getByText("Food", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Machine telemetry")).toBeVisible();
});

test("account switching drives the discovery page", async ({ page }) => {
  await page.goto("/discovery");
  await pickAccount(page, "Gaming");
  await expect(page.getByText("Account · Gaming")).toBeVisible();
  await pickAccount(page, "Food");
  await expect(page.getByText("Account · Food")).toBeVisible();
});

test("gaming defaults to auto discovery and a topic is optional and temporary", async ({ page }) => {
  await page.goto("/discovery?account=gaming");
  const modes = page.getByRole("radiogroup", { name: "Discovery mode" });
  await expect(modes.getByLabel(/Auto discovery/)).toBeChecked();
  await expect(page.getByLabel("Topic", { exact: true })).toHaveCount(0);            // no topic field until asked for

  await modes.getByLabel(/Specific topic/).check();
  await page.getByLabel("Topic", { exact: true }).fill("GTA 6");
  await page.getByRole("radiogroup", { name: "Duration" }).getByText("24 hours").click();
  await page.getByRole("button", { name: "Set topic" }).click();
  await expect(page.getByText("Topic set: GTA 6")).toBeVisible();
  const active = page.getByRole("region", { name: "Active now" });
  await expect(active.getByText("GTA 6")).toBeVisible();
  await expect(active.getByText("Specific topic")).toBeVisible();

  await active.getByRole("button", { name: "End now" }).click();
  await active.getByRole("button", { name: "End", exact: true }).click();
  await expect(active.getByText("Auto discovery")).toBeVisible();
});

test("discovery settings are saved as a new config version", async ({ page }) => {
  await page.goto("/discovery?account=food");
  const version = await page.getByRole("region", { name: "Active now" }).locator(".card__meta").innerText();
  const freshness = page.getByRole("radiogroup", { name: "Freshness" });
  const target = (await freshness.getByLabel("3 days").isChecked()) ? "30 days" : "3 days";
  await freshness.getByText(target).click();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Discovery settings saved")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("radiogroup", { name: "Freshness" }).getByLabel(target)).toBeChecked();
  await expect(page.getByRole("region", { name: "Active now" }).locator(".card__meta")).not.toHaveText(version);
});

test("manual search is a one-time request", async ({ page }) => {
  await page.goto("/discovery?account=gaming");
  await page.getByRole("radiogroup", { name: "Discovery mode" }).getByLabel(/Manual search/).check();
  await page.getByLabel("What do you want the factory to find?").fill("Find recent completed streams with funny moments.");
  await page.getByRole("button", { name: "Save for next run" }).click();
  await expect(page.getByText("Request saved for the next run")).toBeVisible();
  const active = page.getByRole("region", { name: "Active now" });
  await expect(active.getByText("One-time request")).toBeVisible();
  await active.getByRole("button", { name: "End now" }).click();
  await active.getByRole("button", { name: "End", exact: true }).click();
  await expect(active.getByText("Auto discovery")).toBeVisible();
});

test("queue reflects the backend and accepts a self-test", async ({ page }) => {
  await page.goto("/queue");
  await expect(page.getByRole("list", { name: "Open jobs per pipeline stage" })).toBeVisible();
  await page.getByRole("button", { name: "Queue a self-test job" }).click();
  await page.getByRole("radiogroup", { name: "Diagnostic kind" }).getByText("No-op").click();
  await page.getByRole("button", { name: "Queue job" }).click();
  await expect(page.getByText("Self-test queued")).toBeVisible();
  await expect(page.locator("tbody").getByText("diag.noop").first()).toBeVisible();
});

test("emergency stop engages and releases", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Emergency stop" }).click();
  await page.getByRole("button", { name: "Stop now" }).click();
  await expect(page.getByText("Factory stopped")).toBeVisible();
  await page.getByRole("button", { name: "Release stop" }).click();
  await expect(page.getByText("Factory released")).toBeVisible();
});

test("content library and inspector foundations", async ({ page }) => {
  await page.goto("/content");
  await page.getByRole("button", { name: /demo clips/ }).click();
  await expect(page.getByText("Demo data.", { exact: false })).toBeVisible();
  await page.getByRole("link", { name: /impossible jump/ }).click();
  await expect(page.getByRole("radiogroup", { name: "Safe zone overlay" })).toBeVisible();
  await page.getByRole("tab", { name: "Quality Gate" }).click();
  await expect(page.getByText("Subtitle sync")).toBeVisible();
  await page.goto("/content");
  await page.getByRole("button", { name: "Hide demo clips" }).click();
  await expect(page.getByText("No clips yet")).toBeVisible();
});

test("every section opens without errors", async ({ page }) => {
  for (const path of ["/accounts", "/accounts/gaming/schedule", "/workers", "/branding", "/connections", "/providers", "/costs", "/logs", "/security", "/settings", "/analytics", "/nope"]) {
    await page.goto(path);
    await expect(page.locator("h1").first()).toBeVisible();
  }
});

test.describe("mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("navigation drawer opens and closes", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("complementary", { name: "Main navigation" })).not.toBeInViewport();
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("link", { name: "Queue", exact: true }).click();
    await expect(page).toHaveURL(/\/queue$/);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
