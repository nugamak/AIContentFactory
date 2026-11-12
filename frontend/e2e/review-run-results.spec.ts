import { expect, test, type Page } from "@playwright/test";
import type { Account } from "../src/api/types";
import type { ReviewRun } from "../src/review/types";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

// Synthetic browser fixtures only. No live Factory, media, workers or provider calls.
test.use({ viewport: { width: 1440, height: 1000 }, serviceWorkers: "block" });
const inboxPath = "/api/accounts/gaming/review/inbox";
const runPath = (id: string) => "/api/accounts/gaming/pipeline-runs/" + id + "/review";
const reviewUrl = (id: string) => "/a/gaming/review?run=" + id;
const missingText = "This run or clip is not in this account's inbox.";
const emptySummary = "S1 completed. No clips were created in this run.";
const blockedSummary = "S1 completed. None of the clips in this run are currently available for review.";

function resultRun(id: string, blocked = false): ReviewRun {
  const items = blocked ? [0, 1].map(index => ({ ...reviewFixture(index).item, run_id: id,
    reviewable: false, label: `FIXTURE unavailable clip ${index + 1}`,
    technical_check: { state: index === 0 ? "FAIL" : "PASS", reasons: index === 0 ? ["FIXTURE_AUDIO_TOO_SHORT"] : [] },
  })) : [];
  return { id, title: "FIXTURE result " + id, state: "COMPLETED", finished_at: "2026-11-12T00:00:00Z",
    counts: { items: items.length, reviewable: 0, new: 0, approved: 0, rejected: 0 }, items };
}

const account: Account = {
  id: "fixture-account", slug: "gaming", name: "FIXTURE account", status: "ACTIVE", config_version: 1,
  niche: "Fixture", language: "en", timezone: "UTC", platforms: [], daily_target: 0, produced_today: 0,
  approval_mode: "REVIEW", config_hash: "a".repeat(64), sources: [], overrides: [], ai: {},
  discovery: { mode: "AUTO_DISCOVERY", base_mode: "AUTO_DISCOVERY", optional_topic: null, keywords: [],
    negative_keywords: [], languages: ["en"], freshness_days: 1, source_types: ["LOCAL_FILE"], query_intents: [],
    candidate_limit: 1, ranking_profile: "fixture", moment_profile: "fixture", schedule: null },
  branding: { enabled: false, watermark_asset: null, watermark_position: "bottom_right", watermark_opacity: 0,
    font: "Fixture", intro_asset: null, outro_asset: null },
  subtitles: { enabled: false, style: "fixture", karaoke: false, max_words_per_line: 3 },
  publishing: { slots: [], catch_up_policy: "SKIP", max_catch_up_per_day: 0 },
  budgets: { per_job_usd: 0, daily_usd: 0, monthly_usd: 0 },
};

async function fixture(page: Page, runs: ReviewRun[], rememberedRun?: string) {
  const data = fixtureResponses();
  data[inboxPath] = { runs };
  data["/api/accounts"] = [account];
  data["/api/accounts/gaming"] = account;
  data["/api/queue/jobs"] = { jobs: [], pipeline: [] };
  const requests: { method: string; path: string; search: string }[] = [];
  const unexpected: string[] = [];
  const errors: string[] = [];
  const control = { inboxStatus: 200, runStatus: 200, runBody: runs.find(run => run.id === rememberedRun) as unknown };
  page.on("pageerror", error => errors.push(error.message));
  await page.addInitScript(id => {
    localStorage.setItem("aicf.lang", "en");
    if (id) sessionStorage.setItem("aicf.s1-run:gaming", id);
  }, rememberedRun);
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== new URL(test.info().project.use.baseURL!).origin) {
      unexpected.push("Non-fixture origin"); return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const method = request.method();
    requests.push({ method, path: url.pathname, search: url.search });
    if (method !== "GET") {
      unexpected.push(method + " " + url.pathname); return route.fulfill({ status: 418, json: { detail: "Unexpected mutation" } });
    }
    if (url.pathname === "/api/queue/jobs") expect(url.searchParams.get("account")).toBe("gaming");
    if (url.pathname === inboxPath && control.inboxStatus !== 200) {
      return route.fulfill({ status: control.inboxStatus, json: { detail: "FIXTURE inbox read failed" } });
    }
    if (rememberedRun && url.pathname === runPath(rememberedRun)) {
      return route.fulfill({ status: control.runStatus, json: control.runBody });
    }
    if (url.pathname in data) return route.fulfill({ json: data[url.pathname] });
    unexpected.push(method + " " + url.pathname);
    return route.fulfill({ status: 418, json: { detail: "Unexpected fixture request" } });
  });
  return { data, control, requests, unexpected, errors };
}

function readOnly(audit: Awaited<ReturnType<typeof fixture>>) {
  expect(audit.requests.filter(request => request.method !== "GET")).toEqual([]);
  expect(audit.requests.filter(request => request.path.includes("/content-items/"))).toEqual([]);
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
}

for (const blocked of [false, true]) {
  test("FIXTURE direct run result: " + (blocked ? "items exist but none reviewable" : "no items"), async ({ page }, testInfo) => {
    const run = resultRun(blocked ? "run-blocked" : "run-empty", blocked);
    const audit = await fixture(page, [resultRun("another-run"), run]);
    await page.goto(reviewUrl(run.id));
    const result = page.getByRole("region", { name: "Run result", exact: true });
    const status = page.locator("[data-run-announcement]");
    await expect(result).toBeVisible();
    await expect(result).toContainText(run.title);
    await expect(result).toContainText(run.id);
    await expect(status).toHaveText(`${run.title}. ${blocked ? blockedSummary : emptySummary}`);
    await expect(status).toHaveAttribute("aria-live", "polite");
    await expect(status).toHaveAttribute("aria-atomic", "true");
    await expect(page.getByLabel("Source run", { exact: true })).toHaveValue(run.id);
    await expect(page.getByText("No clips match this filter.", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Save new version", exact: true })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Choose another source", exact: true })).toHaveAttribute("href", "/a/gaming/overview");
    await expect(page.getByRole("link", { name: "Open account queue", exact: true })).toHaveAttribute("href", "/queue?account=gaming");
    await expect(page.locator("body")).toBeFocused();
    if (blocked) {
      await expect(result.getByText("FIXTURE_AUDIO_TOO_SHORT", { exact: true })).toBeVisible();
      await expect(result.getByText("Preview unavailable", { exact: true })).toHaveCount(2);
      await expect(result.getByText("FIXTURE unavailable clip 2", { exact: true })).toBeVisible();
    }
    readOnly(audit);
    await page.screenshot({ path: testInfo.outputPath(blocked ? "unavailable-clips-result.png" : "empty-run-result.png"), fullPage: true });
  });
}

for (const nonempty of [false, true]) {
  test("FIXTURE unavailable direct run is explicit with " + (nonempty ? "nonempty" : "empty") + " inbox", async ({ page }) => {
    const audit = await fixture(page, nonempty ? [resultRun("another-run")] : []);
    await page.goto(reviewUrl("absent-run"));
    await expect(page.locator(".state__title").filter({ hasText: missingText })).toBeVisible();
    await expect(page.locator("[data-run-announcement]")).toHaveText(missingText);
    await expect(page.getByText("Run ID: absent-run", { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Open Review", exact: true })).toHaveAttribute("href", "/a/gaming/review");
    await expect(page.getByText("Your next great clip starts here", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Run result", exact: true })).toHaveCount(0);
    await expect(page.locator("body")).toBeFocused();
    expect(new URL(page.url()).searchParams.get("run")).toBe("absent-run");
    readOnly(audit);
  });
}

for (const httpStatus of [500, 503]) test("FIXTURE inbox error " + httpStatus + " is distinct from a missing or completed run", async ({ page }) => {
  const audit = await fixture(page, [resultRun("run-empty")]);
  audit.control.inboxStatus = httpStatus;
  await page.goto(reviewUrl("run-empty"));
  await expect(page.getByRole("alert").filter({ hasText: httpStatus === 503 ? "Factory API is offline" : "FIXTURE inbox read failed" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again", exact: true })).toBeEnabled();
  await expect(page.getByText(missingText, { exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Run result", exact: true })).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "S1 completed." })).toHaveCount(0);
  readOnly(audit);
});

test("FIXTURE zero-result SPA transition preserves account/run and focuses main", async ({ page }) => {
  const run = resultRun("run-empty");
  const audit = await fixture(page, [resultRun("another-run"), run], run.id);
  await page.goto("/a/gaming/overview");
  const progress = page.locator("[data-run-progress]");
  await expect(progress).toContainText("S1 completed.");
  await expect(page.locator("[data-run-announcement]")).toHaveAttribute("aria-live", "polite");
  await expect(page.locator("[data-run-announcement]")).toHaveAttribute("aria-atomic", "true");
  const link = page.getByRole("link", { name: "View run result", exact: true });
  await expect(link).toHaveAttribute("href", reviewUrl(run.id));
  await link.focus(); await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp("/a/gaming/review\\?run=" + run.id + "$"));
  await expect(page.locator("main")).toBeFocused();
  await expect(page.locator("[data-run-announcement]")).toHaveText(`${run.title}. ${emptySummary}`);
  await expect(page.getByLabel("Source run", { exact: true })).toHaveValue(run.id);
  readOnly(audit);
});

test("FIXTURE query-only run selection keeps focus; unchanged polling does not repeat the announcement", async ({ page }) => {
  const empty = resultRun("run-empty");
  const blocked = resultRun("run-blocked", true);
  const audit = await fixture(page, [empty, blocked]);
  await page.clock.install();
  await page.goto(reviewUrl(empty.id));
  const status = page.locator("[data-run-announcement]");
  await expect(status).toHaveText(`${empty.title}. ${emptySummary}`);
  await page.clock.pauseAt(new Date(Date.now() + 100));
  const select = page.getByLabel("Source run", { exact: true });
  await select.focus(); await select.selectOption(blocked.id);
  await page.clock.runFor(200);
  await expect(status).toHaveText(`${blocked.title}. ${blockedSummary}`);
  await expect(select).toBeFocused();
  expect(new URL(page.url()).searchParams.get("run")).toBe(blocked.id);
  await status.evaluate(node => {
    node.setAttribute("data-fixture-text-changes", "0");
    new MutationObserver(records => {
      if (records.some(record => record.type === "characterData" || record.type === "childList")) {
        node.setAttribute("data-fixture-text-changes", String(Number(node.getAttribute("data-fixture-text-changes")) + 1));
      }
    }).observe(node, { childList: true, characterData: true, subtree: true });
  });
  const polled = page.waitForResponse(response => new URL(response.url()).pathname === inboxPath && response.status() === 200);
  await page.clock.runFor(3500);
  await (await polled).finished();
  await page.clock.runFor(200);
  await expect(status).toHaveText(`${blocked.title}. ${blockedSummary}`);
  await expect(status).toHaveAttribute("data-fixture-text-changes", "0");
  await expect(select).toBeFocused();
  readOnly(audit);
});

test("FIXTURE query-only clip selection keeps keyboard focus on the selected clip", async ({ page }) => {
  const run = (fixtureResponses()[inboxPath] as { runs: ReviewRun[] }).runs[0]!;
  const audit = await fixture(page, [run]);
  await page.goto(reviewUrl(run.id));
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
  const item = run.items[1]!;
  const clip = page.getByRole("button").filter({ hasText: item.label });
  await clip.focus(); await page.keyboard.press("Enter");
  await expect(clip).toHaveAttribute("aria-pressed", "true");
  await expect(clip).toBeFocused();
  expect(new URL(page.url()).searchParams.get("run")).toBe(run.id);
  expect(new URL(page.url()).searchParams.get("clip")).toBe(item.id);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
  expect(audit.requests.filter(request => request.method !== "GET")).toEqual([]);
  expect(audit.unexpected).toEqual([]); expect(audit.errors).toEqual([]);
});

for (const ready of [false, true]) {
  test("FIXTURE resumed observation preserves focus and announces " + (ready ? "ready clips" : "zero result"), async ({ page }) => {
    const run = ready ? (fixtureResponses()[inboxPath] as { runs: ReviewRun[] }).runs[0]! : resultRun("run-empty");
    const audit = await fixture(page, [run], run.id);
    audit.control.runStatus = 504;
    audit.control.runBody = { detail: "FIXTURE status read failed" };
    await page.clock.install();
    await page.goto("/a/gaming/overview");
    const status = page.locator("[data-run-progress]");
    await expect(status).toContainText("Completion is not confirmed.");
    const announcement = page.locator("[data-run-announcement]");
    await expect(announcement).toHaveAttribute("aria-live", "polite");
    await expect(announcement).toHaveAttribute("aria-atomic", "true");
    await expect(status).not.toHaveAttribute("aria-live");
    await expect(status).not.toHaveAttribute("aria-label");
    await expect(page.locator("[data-run-problem]")).toContainText("FIXTURE status read failed");
    // Start the final read before the deadline, then deliver its exact fixture
    // cause after it. Jumping first would start a 1 ms read and race body parsing
    // against the real AbortSignal timeout, which Playwright's clock does not fake.
    let readStarted!: () => void;
    let releaseRead!: () => void;
    const pendingRead = new Promise<void>(resolve => { readStarted = resolve; });
    const heldReply = new Promise<void>(resolve => { releaseRead = resolve; });
    await page.route("**" + runPath(run.id), async route => {
      readStarted();
      await heldReply;
      await route.fallback();
    }, { times: 1 });
    const lastRead = page.waitForResponse(response => new URL(response.url()).pathname === runPath(run.id) && response.status() === 504);
    await page.clock.runFor(8100);
    await pendingRead;
    try {
      const now = await page.evaluate(() => Date.now());
      await page.clock.setSystemTime(now + 20 * 60_000 + 8_000);
    } finally { releaseRead(); }
    await (await lastRead).finished();
    await expect(status).toHaveText("Status checks have paused. Completion has not been confirmed.");
    await page.clock.runFor(200);
    await expect(announcement).toHaveText("Status checks have paused. Completion has not been confirmed. Could not verify the latest status. FIXTURE status read failed");
    await expect(page.locator("[data-run-problem][role=alert]")).toHaveCount(0);
    const settled = audit.requests.filter(request => request.path === runPath(run.id)).length;
    await page.clock.fastForward(60_000);
    expect(audit.requests.filter(request => request.path === runPath(run.id))).toHaveLength(settled);
    audit.control.runStatus = 409;
    audit.control.runBody = { detail: { code: "RUN_NOT_REVIEWABLE", message: "FIXTURE not yet reviewable" } };
    const checked = page.waitForResponse(response => new URL(response.url()).pathname === runPath(run.id) && response.status() === 409);
    const again = page.getByRole("button", { name: "Check status again", exact: true });
    await again.focus(); await page.keyboard.press("Enter");
    await (await checked).finished(); await page.clock.runFor(200);
    await expect(status).toBeFocused();
    await expect(status).toContainText("Completion is not confirmed.");
    await expect(announcement).toHaveText("");
    await expect(page.locator("[data-run-problem]")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "View run result", exact: true })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Open this run in Review", exact: true })).toHaveCount(0);
    audit.control.runStatus = 200; audit.control.runBody = run;
    const complete = page.waitForResponse(response => new URL(response.url()).pathname === runPath(run.id) && response.status() === 200);
    await page.clock.runFor(8100); await (await complete).finished(); await page.clock.runFor(200);
    await expect(status).toHaveText(ready ? "S1 completed. Clips are ready for review." : "S1 completed. This run has no clips eligible for review.");
    await expect(status).toBeFocused();
    await expect(page.getByRole("link", { name: ready ? "Open this run in Review" : "View run result", exact: true })).toHaveAttribute("href", reviewUrl(run.id));
    readOnly(audit);
  });
}

test("FIXTURE one pause announcement includes its cause, stays stable, and cancels on navigation", async ({ page }) => {
  const run = resultRun("run-paused");
  const audit = await fixture(page, [run], run.id);
  audit.control.runStatus = 404;
  audit.control.runBody = { detail: "FIXTURE run unavailable" };
  await page.goto("/a/gaming/overview");
  const announcement = page.locator("[data-run-announcement]");
  await expect(announcement).toHaveText("Status checks have paused. Completion has not been confirmed. Could not verify the latest status. FIXTURE run unavailable");
  await expect(announcement).not.toHaveAttribute("aria-label");
  await expect(page.locator("[data-run-problem][role=alert]")).toHaveCount(0);
  await announcement.evaluate(node => {
    node.setAttribute("data-changes", "0");
    new MutationObserver(records => {
      if (records.some(record => record.type === "characterData" || record.type === "childList")) {
        node.setAttribute("data-changes", String(Number(node.getAttribute("data-changes")) + 1));
      }
    }).observe(node, { childList: true, characterData: true, subtree: true });
  });
  await page.clock.install();
  await page.clock.runFor(9000);
  await expect(announcement).toHaveAttribute("data-changes", "0");
  const link = page.locator('a[href="/a/gaming/review"]').first();
  await link.focus(); await link.press("Enter");
  await page.clock.runFor(300);
  await expect(announcement).toHaveText(`${run.title}. ${emptySummary}`);
  await expect(page.locator("main")).toBeFocused();
  readOnly(audit);
});


test("FIXTURE status error has one alert, no polite echo, no poll repeats and no focus theft", async ({ page }) => {
  const run = resultRun("run-error");
  const audit = await fixture(page, [run], run.id);
  audit.control.runStatus = 409;
  audit.control.runBody = { detail: { code: "RUN_NOT_REVIEWABLE", message: "FIXTURE running" } };
  await page.clock.install();
  await page.goto("/a/gaming/overview");
  const error = page.locator("[data-run-error]");
  const announcement = page.locator("[data-run-announcement]");
  await expect(error).toHaveText("");
  await expect(error).toHaveAttribute("role", "alert");
  await expect(error).toHaveAttribute("aria-atomic", "true");
  await error.evaluate(node => {
    node.setAttribute("data-fixture-changes", "0");
    new MutationObserver(records => {
      if (records.some(r => r.type === "characterData" || r.type === "childList")) {
        node.setAttribute("data-fixture-changes", String(Number(node.getAttribute("data-fixture-changes")) + 1));
      }
    }).observe(node, { childList: true, characterData: true, subtree: true });
  });
  const queue = page.getByRole("link", { name: "Open account queue", exact: true });
  await queue.focus();
  audit.control.runStatus = 500;
  audit.control.runBody = { detail: "FIXTURE status unavailable" };
  const fail = page.waitForResponse(r => new URL(r.url()).pathname === runPath(run.id) && r.status() === 500);
  await page.clock.runFor(8200); await (await fail).finished(); await page.clock.runFor(250);
  await expect(error).toHaveText("Could not verify the latest status. FIXTURE status unavailable");
  await expect(announcement).toHaveText("");
  await expect(queue).toBeFocused();
  const originalChanges = await error.getAttribute("data-fixture-changes");
  expect(Number(originalChanges)).toBeGreaterThan(0);
  for (let i = 0; i < 3; i++) {
    const next = page.waitForResponse(r => new URL(r.url()).pathname === runPath(run.id) && r.status() === 500);
    await page.clock.runFor(8200); await (await next).finished(); await page.clock.runFor(250);
  }
  await expect(error).toHaveAttribute("data-fixture-changes", originalChanges!);
  await expect(announcement).toHaveText("");
  await expect(queue).toBeFocused();
  await expect(page.getByRole("link", { name: "View run result", exact: true })).toHaveCount(0);
  audit.control.runStatus = 200; audit.control.runBody = run;
  const done = page.waitForResponse(r => new URL(r.url()).pathname === runPath(run.id) && r.status() === 200);
  await page.clock.runFor(8200); await (await done).finished(); await page.clock.runFor(250);
  await expect(error).toHaveText("");
  await expect(announcement).toContainText("S1 completed.");
  readOnly(audit);
});
