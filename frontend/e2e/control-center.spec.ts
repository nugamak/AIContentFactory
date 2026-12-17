import { type Page, expect, test } from "@playwright/test";
import { useLanguage } from "./lang";
import { stubThumbnails } from "./thumbs";

const errors: string[] = [];

// These flows are written against the English UI; i18n.spec.ts covers Russian.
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

test("the account is in the URL and switching keeps the sub-page", async ({ page }) => {
  await page.goto("/a/gaming/discovery");
  await expect(page.locator(".account-head").getByText("Gaming", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Current account")).toHaveCount(1);          // one selector, nowhere else
  await pickAccount(page, "Food");
  await expect(page).toHaveURL(/\/a\/food\/discovery$/);
  await expect(page.locator(".account-head").getByText("Food", { exact: true })).toBeVisible();
});

test("whole-factory pages show All accounts and account links come back", async ({ page }) => {
  await page.goto("/queue");
  const selector = page.getByLabel("Current account");
  await expect(selector).toHaveValue("");
  await expect(selector.locator("option:checked")).toHaveText("All accounts");
  await selector.selectOption({ label: "Gaming" });
  await expect(page).toHaveURL(/\/a\/gaming\/overview$/);
  await page.getByLabel("Current account").selectOption("");
  await expect(page).toHaveURL(/\/$/);
});

test("links from before the account URLs still arrive", async ({ page }) => {
  for (const [from, to] of [
    ["/accounts/gaming", /\/a\/gaming\/overview$/],
    ["/accounts/food/schedule", /\/a\/food\/schedule$/],
    ["/discovery?account=food", /\/a\/food\/discovery$/],
    ["/branding?account=gaming", /\/a\/gaming\/branding$/],
    ["/content", /\/a\/\w+\/content$/],
  ] as const) {
    await page.goto(from);
    await expect(page).toHaveURL(to);
    await expect(page.locator("h1").first()).toBeVisible();
  }
});

test("unfinished sections are hidden until the owner asks for them", async ({ page }) => {
  await page.goto("/a/gaming/overview");
  const nav = page.getByRole("navigation", { name: "This account" });
  await expect(nav.getByRole("link", { name: "Content Planner" })).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Discovery", exact: true })).toBeVisible();

  await page.goto("/settings");
  await page.getByRole("radiogroup", { name: "Upcoming sections" }).getByLabel("On").check();
  await page.goto("/a/gaming/overview");
  await nav.getByRole("link", { name: "Content Planner" }).click();
  await expect(page).toHaveURL(/\/a\/gaming\/planner$/);
  await expect(page.getByRole("heading", { name: "Content Planner", level: 1 })).toBeVisible();

  await page.goto("/settings");
  await page.getByRole("radiogroup", { name: "Upcoming sections" }).getByLabel("Off").check();
  await expect(nav.getByRole("link", { name: "Content Planner" })).toHaveCount(0);
  await page.goto("/a/gaming/planner");                                    // the route is kept either way
  await expect(page.getByRole("heading", { name: "Content Planner", level: 1 })).toBeVisible();
});

test("an unknown account or section gets a clear answer, not a guess", async ({ page }) => {
  await page.goto("/a/gaming/overview");
  await expect(page.getByLabel("Current account")).toHaveValue("gaming");   // now the remembered account
  for (const path of ["/a/nope/overview", "/a/nope/branding", "/a/nope/discovery"]) {
    await page.goto(path);
    await expect(page.getByText('No account called "nope"')).toBeVisible();
    await expect(page.getByLabel("Current account")).toHaveValue("");
  }
  const nav = page.getByRole("complementary", { name: "Main navigation" });
  await nav.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(nav.getByText("Gaming", { exact: true })).toBeVisible();   // a bad link does not replace it
  await page.goto("/a/gaming/analitycs");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await page.goto("/a/food/content/demo-1");                                // a Gaming clip under Food
  await expect(page.getByText("Clip not found")).toBeVisible();
});

test("a Queue link with an account only ever asks for that account", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => r.url().includes("/api/queue/jobs") && asked.push(r.url()));
  // Food: discovery.spec.ts runs discovery jobs for Gaming only.
  await page.goto("/queue?account=food");
  await expect(page.getByLabel("Filter by account")).toHaveValue("food");
  await expect(page.getByText("No jobs here")).toBeVisible();
  expect(asked.length).toBeGreaterThan(0);
  expect(asked.every((u) => new URL(u).searchParams.get("account") === "food")).toBe(true);
});

test("branding shows the account in the URL only", async ({ page }) => {
  await page.goto("/a/food/branding");
  await expect(page.locator(".account-head").getByText("Food", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Food" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Gaming" })).toHaveCount(0);
});

test("the sidebar separates this account from the whole factory", async ({ page }) => {
  await page.goto("/a/food/overview");
  const nav = page.getByRole("complementary", { name: "Main navigation" });
  await nav.getByRole("button", { name: "Expand sidebar" }).click();
  await expect(nav.getByText("This account")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "This account" }).getByRole("link")).toHaveCount(11);
  await expect(nav.getByText("Food", { exact: true })).toBeVisible();
  await expect(nav.getByText("Whole factory")).toBeVisible();
});

test("gaming defaults to auto discovery and a topic is optional and temporary", async ({ page }) => {
  await page.goto("/a/gaming/discovery?view=settings");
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
  await expect(active.getByRole("button", { name: "End now" })).toHaveCount(0);
  await expect(active.getByText("Auto discovery", { exact: true })).toBeVisible();
});

test("discovery settings are saved as a new config version", async ({ page }) => {
  await page.goto("/a/food/discovery?view=settings");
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
  await page.setViewportSize({ width: 360, height: 900 });
  await page.goto("/a/gaming/discovery?view=settings");
  await page.getByRole("radiogroup", { name: "Discovery mode" }).getByLabel(/Manual search/).check();
  const example = page.getByRole("button", { name: "Completed streams from the last 3 days with big reactions" });
  await expect(example).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await example.click();
  const instruction = page.getByLabel("What do you want the factory to find?");
  await expect(instruction).toHaveValue("Completed streams from the last 3 days with big reactions");
  await instruction.fill("Find recent completed streams with funny moments.");
  await page.getByRole("button", { name: "Save for next run" }).click();
  await expect(page.getByText("Request saved for the next run")).toBeVisible();
  const active = page.getByRole("region", { name: "Active now" });
  await expect(active.getByText("One-time request")).toBeVisible();
  await active.getByRole("button", { name: "End now" }).click();
  await active.getByRole("button", { name: "End", exact: true }).click();
  await expect(active.getByRole("button", { name: "End now" })).toHaveCount(0);
  await expect(active.getByText("Auto discovery", { exact: true })).toBeVisible();
});

test("queue reflects the backend and accepts a self-test", async ({ page }) => {
  await page.goto("/queue");
  await expect(page.getByRole("list", { name: "Open jobs per pipeline stage" })).toBeVisible();
  await page.getByRole("button", { name: "Queue a self-test job" }).click();
  await page.getByRole("radiogroup", { name: "Diagnostic kind" }).getByText("No-op").click();
  const receipt = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/queue/diagnostics" && response.request().method() === "POST");
  await page.getByRole("button", { name: "Queue job" }).click();
  const { job_id: jobId } = await (await receipt).json() as { job_id: string };
  await expect(page.getByText("Self-test queued")).toBeVisible();
  const row = page.locator("tbody tr", { hasText: "diag.noop" }).first();
  await expect(row).toBeVisible();
  await expect(row.getByText("Factory")).toBeVisible();                     // a job of no account

  await page.getByLabel("Filter by account").selectOption({ label: "Food" });
  await expect(page).toHaveURL(/account=food/);
  await expect(page.getByText("No jobs here")).toBeVisible();
  await page.getByLabel("Filter by account").selectOption("");
  await expect(page.locator("tbody").getByText("diag.noop").first()).toBeVisible();

  await page.goto("/queue?job=" + jobId);
  const expandedJob = page.locator("tbody dd").getByText(jobId, { exact: true });
  await expect(expandedJob).toBeVisible();
  await expect(page.getByRole("list", { name: "Open jobs per pipeline stage" })).toHaveCount(0);
  await page.reload();
  await expect(expandedJob).toBeVisible();
  await expect(page.locator("tbody").getByText("diag.noop", { exact: true })).toHaveCount(1);
  await page.getByRole("button", { name: "Show queue", exact: true }).click();
  await expect(page).toHaveURL(/\/queue$/);
  await expect(page.getByRole("list", { name: "Open jobs per pipeline stage" })).toBeVisible();

  await page.goto("/queue?account=food&job=" + jobId);
  await expect(page.getByText("This job is unavailable in the selected queue")).toBeVisible();
  await expect(expandedJob).toHaveCount(0);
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
  await page.goto("/a/gaming/content");
  await page.getByRole("button", { name: /demo clips/ }).click();
  await expect(page.getByText("Demo data.", { exact: false })).toBeVisible();
  await page.getByRole("link", { name: /impossible jump/ }).click();
  await expect(page.getByRole("radiogroup", { name: "Safe zone overlay" })).toBeVisible();
  await page.getByRole("tab", { name: "Quality Gate" }).click();
  await expect(page.getByText("Subtitle sync")).toBeVisible();
  await page.goto("/a/gaming/content");
  await page.getByRole("button", { name: "Hide demo clips" }).click();
  await expect(page.getByText("No finished assets listed")).toBeVisible();
});

test("every section opens without errors", async ({ page }) => {
  for (const path of ["/accounts", "/a/gaming/overview", "/a/gaming/platforms", "/a/gaming/schedule", "/a/gaming/budget", "/a/gaming/settings", "/a/food/branding", "/queue", "/workers", "/connections", "/providers", "/costs", "/logs", "/security", "/settings", "/a/gaming/analytics", "/nope"]) {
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


test("management stays selected across the five tabs and keeps the URL account on keyboard navigation", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/a/food/overview");
  const rail = page.getByRole("navigation", { name: "This account" });
  const tabs = page.locator(".account-rail--tabs");
  await expect(tabs.getByRole("link")).toHaveCount(5);
  for (const section of ["platforms", "schedule", "budget", "settings", "overview"]) {
    const link = tabs.locator(`a[href="/a/food/${section}"]`);
    await link.press("Enter");
    await expect(link).toHaveAttribute("aria-current", "page");
    await expect(link).toBeInViewport({ ratio: 0.99 });
    await expect(rail.getByRole("link", { name: "Management" })).toHaveAttribute("aria-current", "page");
  }
  await rail.getByRole("link").first().press("End");
  await expect(rail.getByRole("link").last()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/a\/food\/branding$/);
  await expect(tabs).toHaveCount(0);
  await pickAccount(page, "Gaming");
  await expect(page).toHaveURL(/\/a\/gaming\/branding$/);
  await expect(rail.locator('a[href^="/a/food/"]')).toHaveCount(0);
  await page.goBack();
  await page.reload();
  await expect(rail.locator("[aria-current]")).toHaveAttribute("href", "/a/food/branding");
  await expect(rail.locator("[aria-current]")).toBeInViewport({ ratio: 0.99 });
  await expect(page.locator("body")).toHaveJSProperty("scrollWidth", 320);
});
