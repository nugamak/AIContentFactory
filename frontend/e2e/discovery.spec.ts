import { type APIRequestContext, type Page, expect, test } from "@playwright/test";
import { useLanguage } from "./lang";
import { stubThumbnails } from "./thumbs";

/*
 * Phase 5 discovery against the committed YouTube fixture
 * (FACTORY_YOUTUBE_FIXTURE_FILE) and the mock AI provider
 * (FACTORY_AI_MOCK_ENABLED=true), with a NET worker running. Nothing here
 * reaches YouTube or spends money; fixture searches count against the
 * Factory's own daily allowance only.
 */

const errors: string[] = [];
const HEADERS = { "X-Factory-Request": "1" };

test.beforeEach(async ({ page }) => {
  errors.length = 0;
  await useLanguage(page, "en");
  await stubThumbnails(page);
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
});

test.afterEach(() => {
  expect(errors, "browser console errors").toEqual([]);
});

async function routeRanking(request: APIRequestContext, to: "mock" | "default") {
  const data = to === "mock" ? { model: "mock-chat", provider: "mock" } : { model: null };
  // Setup and cleanup can straddle the local server's idle connection timeout.
  const res = await request.put("/api/providers/roles/BULK_FILTER", {
    headers: { ...HEADERS, Connection: "close" },
    data,
  });
  expect(res.ok(), await res.text()).toBeTruthy();
}

async function createProfile(page: Page, name: string, queries: string) {
  await page.goto("/a/gaming/discovery?view=profiles");
  await page.getByRole("button", { name: "New profile" }).click();
  const form = page.getByRole("form", { name: "New profile" });
  await form.getByLabel("Name", { exact: true }).fill(name);
  await form.getByLabel("Search queries").fill(queries);
  await form.getByRole("button", { name: "Create profile" }).click();
  await expect(page.getByText("Profile created")).toBeVisible();
  return page.getByRole("region", { name, exact: true });
}

async function deleteProfile(page: Page, name: string) {
  await page.goto("/a/gaming/discovery?view=profiles");
  const card = page.getByRole("region", { name, exact: true });
  await card.getByRole("button", { name: "Delete", exact: true }).click();
  await card.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("Profile deleted")).toBeVisible();
  await expect(page.getByRole("region", { name, exact: true })).toHaveCount(0);
}

test("an account without profiles says how to start", async ({ page }) => {
  await page.goto("/a/food/discovery");
  await expect(page.getByRole("region", { name: "Discovery status" }).getByText("Test fixture")).toBeVisible();
  await page.getByRole("button", { name: "Create a profile" }).click();
  await expect(page).toHaveURL(/\/a\/food\/discovery\?view=profiles$/);
  const form = page.getByRole("form", { name: "New profile" });
  await expect(form.getByLabel("Search queries")).toHaveValue("Cooking / Food");   // seeded from the account niche
  await form.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("No discovery profile yet")).toBeVisible();
});

test("a profile runs on the fixture and explains every result", async ({ page, request }) => {
  const name = `E2E run ${Date.now()}`;
  await routeRanking(request, "mock");
  try {
    const card = await createProfile(page, name, "gaming");
    await card.getByRole("button", { name: `Run now · ${name}` }).click();
    await expect(page).toHaveURL(/\/a\/gaming\/discovery\?run=/);
    await expect(page.getByTitle("COMPLETED")).toBeVisible({ timeout: 25_000 });

    const results = page.getByRole("region", { name: "Results" });
    const items = results.getByRole("article");
    await expect(items).toHaveCount(6);
    // Rights stay UNKNOWN on every source (spec §32, AN-5).
    await expect(results.getByText("Rights unknown")).toHaveCount(6);
    // Route A: levels and reasons, never a numeric score or a virality percentage.
    await expect(results.getByText(/\d+\s*\/\s*100\b|\d+(\.\d+)?\s*%/)).toHaveCount(0);
    await expect(results.getByText("Channel outlier: High").first()).toBeVisible();
    // Velocity compares like-aged uploads only; the fixture has them for two channels, not the third.
    await expect(results.getByText("Velocity: High").first()).toBeVisible();
    await expect(results.getByText(/uploads are of a similar age/).first()).toBeAttached();

    // A YouTube title is text, never HTML.
    await expect(results.getByRole("link", { name: "<img src=x onerror=alert(1)> funny gaming moments" })).toBeVisible();
    await expect(page.locator('img[src="x"]')).toHaveCount(0);

    const first = items.first();
    await first.getByText("Why found · Why ranked").click();
    await expect(first.getByText(/Query “gaming” · page 1, position \d/)).toBeVisible();
    await expect(first.getByRole("listitem").filter({ hasText: /AI note, from metadata/ })).toBeVisible();
    await expect(first.getByText("Kept as evidence; it is not a clearance.", { exact: false })).toBeVisible();

    await page.getByText("Filtered out (1)").click();
    await expect(page.getByText("Live or not aired yet.")).toBeVisible();
    await page.getByText("Unavailable (1)").click();
    await expect(page.getByText("YouTube no longer returns this video. It may be deleted, private or blocked.")).toBeVisible();

    await expect(page.getByRole("region", { name: "Discovery status" }).getByText(/^\d+ of 100$/)).toBeVisible();
  } finally {
    await routeRanking(request, "default");
    await deleteProfile(page, name);
  }
});

test("no results and a failed run are shown in plain words", async ({ page }) => {
  const name = `E2E states ${Date.now()}`;
  const card = await createProfile(page, name, "nothing here");
  try {
    await card.getByRole("button", { name: `Run now · ${name}` }).click();
    await expect(page.getByText("Nothing passed the filters")).toBeVisible({ timeout: 25_000 });

    // The fixture answers this query like YouTube answers a rejected key.
    await page.goto("/a/gaming/discovery?view=profiles");
    await card.getByRole("button", { name: "Edit", exact: true }).click();
    const form = page.getByRole("form", { name: `Edit ${name}` });
    await form.getByLabel("Search queries").fill("bad key test");
    await form.getByRole("button", { name: "Save profile" }).click();
    await expect(page.getByText("Profile saved")).toBeVisible();
    await card.getByRole("button", { name: `Run now · ${name}` }).click();
    await expect(page.getByRole("alert").getByText("YouTube rejected the API key.")).toBeVisible({ timeout: 25_000 });
    await expect(page.getByText(/Traceback|Exception|keyInvalid/)).toHaveCount(0);
    // A failed run did not filter anything out: it is not told as "nothing passed the filters".
    await expect(page.getByText("No results", { exact: true })).toBeVisible();
    await expect(page.getByText("Nothing passed the filters")).toHaveCount(0);
  } finally {
    await deleteProfile(page, name);
  }
});

test("a paused profile cannot run", async ({ page }) => {
  const name = `E2E pause ${Date.now()}`;
  const card = await createProfile(page, name, "speedrun");
  try {
    await card.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(page.getByText("Profile paused")).toBeVisible();
    await expect(card.getByRole("button", { name: `Run now · ${name}` })).toBeDisabled();
    await card.getByRole("button", { name: "Resume", exact: true }).click();
    await expect(card.getByRole("button", { name: `Run now · ${name}` })).toBeEnabled();
  } finally {
    await deleteProfile(page, name);
  }
});

test.describe("responsive", () => {
  test("discovery fits 1280, 820, 390 and 360 px", async ({ page, request }) => {
    const name = `E2E width ${Date.now()}`;
    await routeRanking(request, "mock");
    try {
      const card = await createProfile(page, name, "gaming");
      await card.getByRole("button", { name: `Run now · ${name}` }).click();
      await expect(page.getByRole("region", { name: "Results" }).getByRole("article").first()).toBeVisible({ timeout: 25_000 });
      const url = page.url();
      for (const width of [1280, 820, 390, 360]) {
        await page.setViewportSize({ width, height: 900 });
        for (const path of [url, "/a/gaming/discovery?view=profiles", "/a/gaming/discovery?view=settings"]) {
          await page.goto(path);
          await expect(page.locator("h1").first()).toBeVisible();
          await expect(page.getByRole("tabpanel")).toBeVisible();
          if (path === url) await expect(page.getByRole("article").first()).toBeVisible();
          const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
          expect(overflow, `${path} at ${width}px`).toBeLessThanOrEqual(0);
        }
      }
    } finally {
      await page.setViewportSize({ width: 1280, height: 900 });
      await routeRanking(request, "default");
      await deleteProfile(page, name);
    }
  });
});

test("AI roles route to a provider instance and paid AI stays off until a person turns it on", async ({ page }) => {
  await page.goto("/providers");
  const bulk = page.getByLabel("Model for Bulk filter");
  await bulk.selectOption({ label: "Mock chat (deterministic)" });
  await expect(page.getByText("mock: mock-chat")).toBeVisible();
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(page.getByText("mock: mock-chat")).toHaveCount(0);

  const paid = page.getByRole("region", { name: "Paid AI" });
  await expect(paid.getByText("Off", { exact: true })).toBeVisible();
  await paid.getByRole("button", { name: "Turn on with beta caps" }).click();
  await paid.getByRole("button", { name: "Turn on with beta caps" }).click();
  await expect(page.getByText("Paid AI is on")).toBeVisible();
  await expect(paid.getByText("$2.00 a day · $20.00 a month")).toBeVisible();
  await paid.getByRole("button", { name: "Turn off" }).click();
  await paid.getByRole("button", { name: "Turn off" }).click();
  await expect(paid.getByText("Off", { exact: true })).toBeVisible();
});
