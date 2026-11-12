import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

// Browser fixture acceptance only. All APIs are fulfilled in-process; never a live Factory.
test.use({ viewport: { width: 1440, height: 1000 }, serviceWorkers: "block" });
const fixture = reviewFixture();
const draftKey = "aicf.review-draft:gaming:" + fixture.item.id;
const conflict = (page: Page) => page.getByRole("alert").filter({ hasText: "This clip changed elsewhere." });
const save = (page: Page) => page.getByRole("button", { name: "Save new version", exact: true });

async function setup(page: Page, outcome: { code?: string; success?: boolean; detail?: unknown } = {}) {
  const data = fixtureResponses();
  const failedReads = new Set<string>();
  const requests: { method: string; path: string; body?: unknown; key?: string }[] = [];
  const unexpected: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== new URL(test.info().project.use.baseURL!).origin) {
      unexpected.push("Non-fixture origin"); return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const method = request.method();
    requests.push({ method, path: url.pathname, ...(method === "POST" ? {
      body: request.postDataJSON(), key: request.headers()["idempotency-key"] } : {}) });
    const reply = (status: number, body: unknown) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (method === "GET" && failedReads.has(url.pathname)) return reply(503, { detail: { message: "FIXTURE: temporary read failure." } });
    if (method === "GET" && url.pathname in data) return reply(200, data[url.pathname]);
    if (method === "POST" && [fixture.path + "/edit/versions", fixture.path + "/approval-render", fixture.path + "/review"].includes(url.pathname)) {
      if (!outcome.success) return reply(409, { detail: outcome.detail ?? { ...(outcome.code ? { code: outcome.code } : {}),
        message: "FIXTURE: operation could not be completed." } });
      const body = request.postDataJSON();
      const edit = structuredClone(fixture.edit);
      const version = { ...fixture.edit.version!, id: "fixture-v2", version_no: 2,
        based_on_version_id: fixture.edit.version!.id, framing: body.framing_policy,
        range: { ...fixture.edit.range, first_word: body.first_word, last_word: body.last_word,
          start_us: body.first_word * 500_000, end_us: (body.last_word + 1) * 500_000,
          duration_us: (body.last_word - body.first_word + 1) * 500_000 } };
      Object.assign(edit, { version, range: version.range, framing: version.framing, based_on_version_id: version.id, item_version: 2 });
      data[fixture.path + "/edit"] = edit;
      data[fixture.path + "/edit/versions"] = { ...fixture.history, item_version: 2,
        versions: [{ ...fixture.history.versions[0], is_current: false }, { ...version, reviews: [] }] };
      data[fixture.path + "/approval-render"] = { item_version: 2, approval_render: { state: "NOT_STARTED", edit_version_id: version.id } };
      const inbox = data["/api/accounts/gaming/review/inbox"] as { runs: { items: typeof fixture.item[] }[] };
      Object.assign(inbox.runs[0]!.items[0]!, { item_version: 2, current_edit_version_id: version.id,
        edit: { ...fixture.item.edit, range: version.range, framing: version.framing, version_no: 2 } });
      return reply(200, { version });
    }
    unexpected.push(method + " " + url.pathname);
    return reply(418, { detail: "Unexpected fixture request" });
  });
  // Install before the app creates polling timers, so advancing the clock exercises them.
  await page.clock.install();
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + fixture.item.id);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
  await expect(page.getByRole("button", { name: "Render master", exact: true })).toBeEnabled();
  // Freeze polling after initial load; any extra read caused by the mutation is now observable.
  await page.clock.pauseAt(new Date(Date.now() + 100));
  return { requests, unexpected, errors, data, failedReads };
}

async function draft(page: Page) {
  await page.getByLabel("First word", { exact: true }).selectOption("1");
  await page.getByLabel("Last word", { exact: true }).selectOption("6");
  await page.getByLabel("Framing", { exact: true }).selectOption("FIT_BLUR");
  await expect(save(page)).toBeEnabled();
  await expect.poll(() => page.evaluate(key => sessionStorage.getItem(key), draftKey)).toContain('"first":1');
}

for (const code of [undefined, "STALE_VERSION", "RENDER_UNAVAILABLE"]) {
  test("FIXTURE read retry preserves draft and save identity: " + (code ?? "unsaved"), async ({ page }, testInfo) => {
    const audit = await setup(page, { code });
    await draft(page);
    if (code) {
      await save(page).click();
      await expect(page.locator(".review-alert--error")).toBeVisible();
    }
    const stored = await page.evaluate(key => sessionStorage.getItem(key), draftKey);
    const mutationsBefore = audit.requests.filter(r => r.method !== "GET");
    audit.failedReads.add(fixture.path + "/approval-render");
    const failed = page.waitForResponse(response => new URL(response.url()).pathname === fixture.path + "/approval-render" && response.status() === 503);
    await page.clock.runFor(2500);
    await (await failed).finished();
    await page.clock.runFor(100);
    const retry = page.getByRole("button", { name: "Try again", exact: true });
    await expect(retry).toBeVisible();
    await expect(save(page)).toBeDisabled();
    audit.failedReads.clear();
    const recovered = page.waitForResponse(response => new URL(response.url()).pathname === fixture.path + "/approval-render" && response.status() === 200);
    await retry.click();
    await (await recovered).finished();
    // React Query batches read notifications via timers, including under the paused fixture clock.
    await page.clock.runFor(100);
    await expect(retry).toHaveCount(0);
    // Include later polling: a successful read must never silently discard a draft.
    await page.clock.runFor(6500);
    await expect(page.getByLabel("First word", { exact: true })).toHaveValue("1");
    await expect(page.getByLabel("Last word", { exact: true })).toHaveValue("6");
    await expect(page.getByLabel("Framing", { exact: true })).toHaveValue("FIT_BLUR");
    expect(await page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBe(stored);
    await expect(conflict(page)).toHaveCount(code === "STALE_VERSION" ? 1 : 0);
    await expect(save(page)).toBeEnabled({ enabled: code !== "STALE_VERSION" });
    expect(audit.requests.filter(r => r.method !== "GET")).toEqual(mutationsBefore);
    if (code === "RENDER_UNAVAILABLE") {
      // A separate user click repeating the same body retains its idempotency key.
      await save(page).click();
      await expect(page.locator(".review-alert--error")).toBeVisible();
      const mutations = audit.requests.filter(r => r.method !== "GET");
      expect(mutations).toHaveLength(2);
      expect(mutations[1]).toEqual(mutations[0]);
    }
    expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
    await testInfo.attach("fixture-requests", { body: JSON.stringify(audit.requests), contentType: "application/json" });
    if (!code) await page.screenshot({ path: testInfo.outputPath("draft-after-read-retry.png"), fullPage: true });
  });
}

const cases = [
  { name: "STALE_VERSION", code: "STALE_VERSION", isConflict: true },
  { name: "VERSION_SUPERSEDED", code: "VERSION_SUPERSEDED", isConflict: true },
  { name: "RENDER_UNAVAILABLE", code: "RENDER_UNAVAILABLE", isConflict: false },
  { name: "RENDER_MISMATCH", code: "RENDER_MISMATCH", isConflict: false },
  { name: "RENDER_CHANGED", code: "RENDER_CHANGED", isConflict: false },
  { name: "IDEMPOTENCY_KEY_REUSED", code: "IDEMPOTENCY_KEY_REUSED", isConflict: false },
  { name: "unknown code", code: "FUTURE_ERROR", isConflict: false },
  { name: "no code", isConflict: false },
  { name: "free text resembling conflict", detail: "STALE_VERSION: a newer version exists", isConflict: false },
];
for (const row of cases) {
  test("FIXTURE save 409: " + row.name, async ({ page }, testInfo) => {
    const audit = await setup(page, row);
    await draft(page);
    const stored = await page.evaluate(key => sessionStorage.getItem(key), draftKey);
    const before = audit.requests.length;
    await save(page).click();
    await expect(page.locator(".review-alert--error")).toBeVisible();
    await expect(page.locator(".review-alert--error")).toBeFocused();
    await expect(page.locator(".review-alert--error")).toHaveText("detail" in row ? row.detail! : "FIXTURE: operation could not be completed.");
    await expect(conflict(page)).toHaveCount(row.isConflict ? 1 : 0);
    await expect(save(page)).toBeEnabled({ enabled: !row.isConflict });
    await expect(page.getByLabel("First word", { exact: true })).toHaveValue("1");
    await expect(page.getByLabel("Last word", { exact: true })).toHaveValue("6");
    await expect(page.getByLabel("Framing", { exact: true })).toHaveValue("FIT_BLUR");
    expect(await page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBe(stored);
    expect(audit.requests.slice(before).map(r => [r.method, r.path])).toEqual([["POST", fixture.path + "/edit/versions"]]);
    // Existing polling may continue, but it must neither retry mutations nor reset the draft.
    const beforePolling = audit.requests.length;
    await page.clock.runFor(6500);
    await expect.poll(() => audit.requests.slice(beforePolling).some(r => r.method === "GET" && r.path === fixture.path + "/edit")).toBe(true);
    expect(audit.requests.filter(r => r.method !== "GET")).toHaveLength(1);
    expect(await page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBe(stored);
    await expect(conflict(page)).toHaveCount(row.isConflict ? 1 : 0);
    expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
    await testInfo.attach("fixture-requests", { body: JSON.stringify(audit.requests), contentType: "application/json" });
    if (row.name === "RENDER_UNAVAILABLE") await page.screenshot({ path: testInfo.outputPath("artifact-409-desktop.png"), fullPage: true });
    if (row.isConflict) {
      await page.getByRole("button", { name: "Discard draft & reload", exact: true }).click();
      await expect(conflict(page)).toHaveCount(0);
      await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
      await expect.poll(() => page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBeNull();
      expect(audit.requests.filter(r => r.method !== "GET")).toHaveLength(1);
    }
  });
}

for (const operation of ["render", "review"] as const) {
  test("FIXTURE artifact 409 during " + operation + " preserves editable state and note", async ({ page }) => {
    const audit = await setup(page, { code: "RENDER_UNAVAILABLE" });
    await page.getByRole("button", { name: "Reject clip", exact: true }).click();
    await page.getByLabel("Rejection reason", { exact: true }).selectOption("OTHER");
    await page.getByLabel("Note (up to 500 characters)", { exact: true }).fill("FIXTURE: keep this note.");
    const before = audit.requests.length;
    await page.getByRole("button", { name: operation === "render" ? "Render master" : "Confirm rejection", exact: true }).click();
    await expect(page.locator(".review-alert--error")).toBeVisible();
    await expect(conflict(page)).toHaveCount(0);
    await expect(page.getByLabel("First word", { exact: true })).toBeEnabled();
    await expect(page.getByLabel("Note (up to 500 characters)", { exact: true })).toHaveValue("FIXTURE: keep this note.");
    expect(audit.requests.slice(before).map(r => [r.method, r.path])).toEqual([["POST", fixture.path + (operation === "render" ? "/approval-render" : "/review")]]);
    await page.clock.runFor(6500);
    expect(audit.requests.filter(r => r.method !== "GET")).toHaveLength(1);
    expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
  });
}

test("FIXTURE successful save keeps saved values and clears only the saved draft", async ({ page }) => {
  const audit = await setup(page, { success: true });
  await draft(page); await save(page).click();
  await expect(page.locator(".review-message")).toContainText("Version saved.");
  await expect(conflict(page)).toHaveCount(0);
  await expect(page.locator(".review-alert--error")).toHaveCount(0);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("1");
  await expect(page.getByLabel("Last word", { exact: true })).toHaveValue("6");
  await expect(page.getByLabel("Framing", { exact: true })).toHaveValue("FIT_BLUR");
  await expect(save(page)).toBeDisabled();
  await expect(page.getByRole("button", { name: "Render master", exact: true })).toBeEnabled();
  await expect.poll(() => page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBeNull();
  await page.clock.runFor(6500);
  const mutations = audit.requests.filter(r => r.method !== "GET");
  expect(mutations).toHaveLength(1);
  expect(mutations[0]!.body).toEqual({ expected_item_version: 1, based_on_version_id: fixture.edit.version!.id,
    first_word: 1, last_word: 6, framing_policy: "FIT_BLUR" });
  expect(mutations[0]!.key).toMatch(/^[a-zA-Z0-9_-]{8,64}$/);
  expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
});

test("FIXTURE polled item-version change still preserves and locks the draft", async ({ page }) => {
  const audit = await setup(page);
  await draft(page);
  audit.data[fixture.path + "/edit"] = { ...fixture.edit, item_version: 2 };
  await page.clock.runFor(3500);
  await expect(conflict(page)).toHaveCount(1);
  await expect(save(page)).toBeDisabled();
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("1");
  expect(audit.requests.filter(r => r.method !== "GET")).toHaveLength(0);
  expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
});

test("FIXTURE mobile artifact 409 does not trap draft editing", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const audit = await setup(page, { code: "RENDER_CHANGED" });
  await draft(page); await save(page).click();
  await expect(page.locator(".review-alert--error")).toBeVisible();
  await expect(conflict(page)).toHaveCount(0);
  await expect(save(page)).toBeEnabled();
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("1");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.clock.runFor(6500);
  expect(audit.requests.filter(r => r.method !== "GET")).toHaveLength(1);
  expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath("artifact-409-mobile.png"), fullPage: true });
});
