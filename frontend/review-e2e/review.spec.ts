import { expect, test } from "@playwright/test";
import { useLanguage } from "../e2e/lang";
import type { ReviewRun } from "../src/review/types";

test.use({ actionTimeout: 10_000 });
const HEADERS = { "X-Factory-Request": "1" };
test.beforeEach(async ({ page }) => {
  await useLanguage(page, "en");
  // Product data and media are real local API responses. External images are unnecessary.
  await page.route("https://**/*", route => route.abort());
});
async function firstClip(page: import("@playwright/test").Page, index = 0) {
  const response = await page.request.get("/api/accounts/gaming/review/inbox");
  expect(response.ok()).toBeTruthy();
  const { runs } = await response.json() as { runs: ReviewRun[] };
  const run = runs.find(r => r.title.includes("Owned synthetic talk"));
  expect(run, "start scripts/start-review-ui.ps1 for the isolated real API fixture").toBeTruthy();
  const item = run!.items[index]!;
  await page.goto(`/a/gaming/review?run=${run!.id}&clip=${item.id}`);
  await expect(page.locator(".review-range-controls select").first()).toBeVisible();
  return { run: run!, item, path: `/api/accounts/gaming/content-items/${item.id}` };
}


async function expectSaved(page: import("@playwright/test").Page, path: string) {
  const status = await (await page.request.get(`${path}/approval-render`)).json();
  const message = status.approval_render.state === "READY" ? "Version saved. A matching master is already available." : "Version saved. Render the master to see your changes.";
  await expect(page.getByText(message, { exact: true })).toBeVisible();
}

test("real video → word cut → version → FFmpeg master → approve/reject/undo/history", async ({ page }) => {
  test.setTimeout(150_000);
  const { path } = await firstClip(page);
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const original = await page.locator(".review-source-range").innerText();
  const video = page.locator("video");
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThanOrEqual(1);
  const ranged = await page.request.get(`${path}/preview`, { headers: { Range: "bytes=0-1023" } });
  expect(ranged.status()).toBe(206);
  await expect(page.getByRole("button", { name: "Approve master", exact: true })).toBeDisabled();
  const first = Number(await page.getByLabel("First word", { exact: true }).inputValue());
  await page.getByLabel("Last word", { exact: true }).selectOption(String(first + 5));
  await page.getByLabel("Framing", { exact: true }).selectOption((await page.getByLabel("Framing", { exact: true }).inputValue()) === "CENTER" ? "FIT_BLUR" : "CENTER");
  const save = page.waitForResponse(r => r.url().endsWith("/edit/versions") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Save new version", exact: true }).click();
  const saved = await save;
  expect(saved.ok(), await saved.text()).toBeTruthy();
  expect(saved.request().headers()["idempotency-key"]).toMatch(/^[a-zA-Z0-9_-]{8,64}$/);
  await expectSaved(page, path);
  expect(await page.locator(".review-source-range").innerText()).toBe(original);
  const edit = await (await page.request.get(`${path}/edit`)).json();
  expect(edit.range.last_word).toBe(first + 5);
  const renderStatus = await (await page.request.get(`${path}/approval-render`)).json();
  if (renderStatus.approval_render.state !== "READY") {
    const rendering = page.waitForResponse(r => r.url().endsWith("/approval-render") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Render master", exact: true }).click();
    expect((await rendering).ok()).toBeTruthy();
  } else {
    expect(renderStatus.approval_render.edit_version_id).toBe(edit.version.id);
    expect(renderStatus.approval_render.artifact_id).toBeTruthy();
  }
  await expect(page.getByRole("button", { name: "Current master", exact: true })).toBeEnabled({ timeout: 110_000 });
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect.poll(() => page.locator("video").evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThanOrEqual(1);
  await page.locator("video").evaluate(async (v: HTMLVideoElement) => { v.muted = true; await v.play(); });
  await expect(page.getByRole("button", { name: "Approve master", exact: true })).toBeEnabled();
  const approval = page.waitForResponse(r => r.url().endsWith("/review") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Approve master", exact: true }).click();
  const approved = await approval;
  expect(approved.ok(), await approved.text()).toBeTruthy();
  expect(approved.request().postDataJSON().subject_artifact_id).toBeTruthy();
  await expect(page.getByText("Current master approved.", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 1600, height: 1100 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: "../data/review-ui/screenshots/review-desktop.png", fullPage: false });
  await page.getByRole("button", { name: "Clear decision", exact: true }).click();
  await expect(page.locator(".review-message").filter({ hasText: "Decision cleared." })).toBeVisible();
  await page.getByRole("button", { name: "Reject clip", exact: true }).click();
  await page.getByLabel("Rejection reason", { exact: true }).selectOption("OTHER");
  await expect(page.getByRole("button", { name: "Confirm rejection", exact: true })).toBeDisabled();
  await page.getByLabel("Note (up to 500 characters)", { exact: true }).fill("Owned fixture: verifying a real rejection.");
  await page.getByRole("button", { name: "Confirm rejection", exact: true }).click();
  await expect(page.getByText("Clip rejected.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Clear decision", exact: true }).click();
  await expect(page.locator(".review-message").filter({ hasText: "Decision cleared." })).toBeVisible();
  const versionsBefore = await (await page.request.get(`${path}/edit/versions`)).json();
  const restoring = page.waitForResponse(r => r.url().endsWith("/edit/versions") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Restore as new version", exact: true }).last().click();
  const restored = await restoring;
  expect(restored.ok(), await restored.text()).toBeTruthy();
  await expectSaved(page, path);
  const versionsAfter = await (await page.request.get(`${path}/edit/versions`)).json();
  expect(versionsAfter.versions.length).toBe(versionsBefore.versions.length + 1);
  expect(versionsAfter.versions.at(-1).range.start_us).toBe(versionsBefore.versions[0].range.start_us);
  expect(errors).toEqual([]);
});

test("account switch drops foreign selection and recovers only the matching account draft", async ({ page }) => {
  const { run, item } = await firstClip(page, 1);
  const first = Number(await page.getByLabel("First word", { exact: true }).inputValue());
  await page.getByLabel("First word", { exact: true }).selectOption(String(first + 1));
  await page.getByRole("combobox", { name: "Current account", exact: true }).selectOption("food");
  await expect(page).toHaveURL(/\/a\/food\/review$/);
  await expect(page.getByText("Your next great clip starts here", { exact: true })).toBeVisible();
  await expect(page.getByLabel("First word", { exact: true })).toHaveCount(0);
  const foreign = await page.request.get(`/api/accounts/food/content-items/${item.id}/edit`);
  expect(foreign.status()).toBe(404);
  await page.goto(`/a/gaming/review?run=${run.id}&clip=${item.id}`);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue(String(first + 1));
  await page.getByRole("button", { name: "Discard draft & reload", exact: true }).click();
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue(String(first));
});

test("a real concurrent edit preserves the draft and blocks stale decisions", async ({ page }) => {
  const { path } = await firstClip(page, 2);
  const before = await (await page.request.get(`${path}/edit`)).json();
  const first = before.range.first_word;
  await page.getByLabel("First word", { exact: true }).selectOption(String(first + 1));
  const change = await page.request.post(`${path}/edit/versions`, { headers: { ...HEADERS, "Idempotency-Key": crypto.randomUUID() }, data: {
    expected_item_version: before.item_version, based_on_version_id: before.based_on_version_id,
    first_word: first, last_word: first + 6, framing_policy: "CENTER",
  } });
  expect(change.ok(), await change.text()).toBeTruthy();
  await expect(page.getByText(/This clip changed elsewhere/)).toBeVisible();
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue(String(first + 1));
  await expect(page.getByRole("button", { name: "Save new version", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Reject clip", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Discard draft & reload", exact: true }).click();
  await expect(page.getByLabel("Framing", { exact: true })).toHaveValue("CENTER");
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue(String(first));
});

test("mutation failure is shown without automatic resubmission", async ({ page }) => {
  const { path } = await firstClip(page, 1);
  let requests = 0;
  await page.route(`**${path}/edit/versions`, async route => {
    if (route.request().method() !== "POST") return route.continue();
    requests++;
    await route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: { code: "STALE_VERSION", message: "Synthetic conflict injection" } }) });
  });
  const first = Number(await page.getByLabel("First word", { exact: true }).inputValue());
  await page.getByLabel("Last word", { exact: true }).selectOption(String(first + 4));
  await page.getByRole("button", { name: "Save new version", exact: true }).click();
  await expect(page.getByText("Synthetic conflict injection", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Save new version", exact: true })).toBeDisabled();
  expect(requests).toBe(1);
});

test("unknown links, offline inbox, Russian and mobile states", async ({ page }) => {
  await page.goto("/a/gaming/review?run=00000000000000000000000000");
  await expect(page.getByText("This run or clip is not in this account's inbox.", { exact: true })).toBeVisible();
  await useLanguage(page, "ru");
  await page.setViewportSize({ width: 390, height: 844 });
  await firstClip(page, 1);
  await expect(page.getByRole("heading", { name: "Студия Review", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
  await page.screenshot({ path: "../data/review-ui/screenshots/review-mobile.png", fullPage: true });
  await page.route("**/api/accounts/gaming/review/inbox", route => route.abort());
  await page.reload();
  await expect(page.getByRole("button", { name: "Повторить", exact: true })).toBeVisible();
});
