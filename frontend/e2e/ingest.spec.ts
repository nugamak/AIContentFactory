import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

const api = "/api/accounts/gaming/pipeline-runs";
const file = { name: "fixture.mp4", mimeType: "video/mp4", buffer: Buffer.from("synthetic HTTP test") };

test("FIXTURE an outstanding Gaming run read cannot populate the Food account", async ({ page }) => {
  await useLanguage(page, "en");
  await page.addInitScript(() => sessionStorage.setItem("aicf.s1-run:gaming", "run-old"));
  let started!: () => void;
  let release!: () => void;
  let delivered!: () => void;
  const inFlight = new Promise<void>(resolve => { started = resolve; });
  const waiting = new Promise<void>(resolve => { release = resolve; });
  const returned = new Promise<void>(resolve => { delivered = resolve; });
  await page.route("**" + api + "/run-old/review", async route => {
    started();
    await waiting;
    try {
      await route.fulfill({ json: { id: "run-old", state: "COMPLETED", counts: { reviewable: 1 } } });
    } catch {
      // The old screen is allowed to abort its request.
    } finally { delivered(); }
  });
  await page.goto("/a/gaming/overview");
  await inFlight;
  await page.getByLabel("Current account").selectOption({ label: "Food" });
  await expect(page).toHaveURL(/\/a\/food\/overview$/);
  release();
  await returned;
  await expect(page.getByRole("heading", { name: "S1 processing" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open this run in Review" })).toHaveCount(0);
  expect(await page.evaluate(() => sessionStorage.getItem("aicf.s1-run:food"))).toBeNull();
});

test("FIXTURE a network timeout remains unconfirmed and automatic observation is bounded", async ({ page }) => {
  await useLanguage(page, "en");
  await page.clock.install();
  await page.addInitScript(() => sessionStorage.setItem("aicf.s1-run:gaming", "run-timeout"));
  let checks = 0;
  await page.route("**" + api + "/run-timeout/review", route => {
    checks++;
    return route.fulfill({ status: 504, json: { detail: "Synthetic gateway timeout" } });
  });
  await page.goto("/a/gaming/overview");
  await expect(page.getByText("Completion is not confirmed.", { exact: false })).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "Could not verify the latest status." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open this run in Review" })).toHaveCount(0);
  await page.clock.fastForward(20 * 60_000 + 8_000);
  await expect(page.locator("[data-run-progress]").getByText("Status checks have paused. Completion has not been confirmed.", { exact: true })).toBeVisible();
  const settled = checks;
  await page.clock.fastForward(60_000);
  expect(checks).toBe(settled);
  await expect(page.getByRole("button", { name: "Check status again" })).toBeEnabled();
});


test("FIXTURE upload and explicit start replay keep the same body and key; only completed run opens Review", async ({ page }) => {
  await useLanguage(page, "en");
  const attempts: { body: unknown; key: string }[] = [];
  let reserves = 0;
  let transfers = 0;
  let complete = false;
  await page.route(url => url.pathname.startsWith(api), async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === api + "/uploads") {
      reserves++;
      expect(request.postDataJSON()).toEqual({ name: file.name, size: file.buffer.length });
      return route.fulfill({ status: 201, json: { upload_id: "upload-1" } });
    }
    if (path === api + "/uploads/upload-1") {
      transfers++;
      expect(request.headers()["content-type"]).toBe("application/octet-stream");
      expect(request.headers()["x-factory-request"]).toBe("1");
      expect(request.postDataBuffer()).toEqual(file.buffer);
      return route.fulfill({ json: { upload_id: "upload-1", duplicate: null } });
    }
    if (path === api) {
      expect(request.method()).toBe("POST");
      const key = request.headers()["idempotency-key"];
      expect(key).toMatch(/^[a-zA-Z0-9_-]{8,64}$/);
      attempts.push({ body: request.postDataJSON(), key });
      if (attempts.length === 1) return route.abort("failed");
      return route.fulfill({ json: { id: "run-1", state: "QUEUED", replayed: true } });
    }
    expect(path).toBe(api + "/run-1/review");
    if (!complete) return route.fulfill({ status: 409, json: { detail: { code: "RUN_NOT_REVIEWABLE", message: "Not reviewable" } } });
    return route.fulfill({ json: { id: "run-1", state: "COMPLETED", counts: { reviewable: 0 }, items: [] } });
  });
  await page.goto("/a/gaming/overview");
  await page.getByLabel("Choose a video file").setInputFiles(file);
  const upload = page.getByRole("button", { name: "Upload video" });
  await upload.evaluate(button => { button.click(); button.click(); });
  const start = page.getByRole("button", { name: "Start S1 processing" });
  await expect(start).toBeDisabled();
  await page.getByLabel("Instagram post or reel link").fill("https://www.instagram.com/reel/Fixture_001/");
  await page.getByLabel("Source rights").selectOption("LICENSED");
  await page.getByLabel("Basis for use").fill("Local fixture permission");
  await page.getByLabel("Evidence or licence note").fill("Synthetic test");
  await expect(start).toBeDisabled();
  await page.getByRole("checkbox", { name: "I confirm these rights for this run." }).check();
  await start.evaluate(button => { button.click(); button.click(); });
  const repeat = page.getByRole("button", { name: "Repeat the same start request" });
  await expect(repeat).toBeEnabled();
  expect(attempts).toHaveLength(1);
  await repeat.click();
  await expect(page.getByText("Completion is not confirmed.", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open this run in Review" })).toHaveCount(0);
  expect(reserves).toBe(1);
  expect(transfers).toBe(1);
  expect(attempts).toHaveLength(2);
  expect(attempts[1]).toEqual(attempts[0]);
  expect(attempts[0].body).toMatchObject({ instagram_url: "https://www.instagram.com/reel/Fixture_001/" });
  expect(await page.evaluate(() => sessionStorage.getItem("aicf.s1-run:gaming"))).toBe("run-1");
  complete = true;
  await expect(page.locator("[data-run-progress]").getByText("S1 completed. This run has no clips eligible for review.", { exact: true })).toBeVisible({ timeout: 14_000 });
  await expect(page.getByRole("link", { name: "View run result" })).toHaveAttribute("href", "/a/gaming/review?run=run-1");
});

test("FIXTURE stale duplicate rights require fresh confirmation and a different operation key", async ({ page }) => {
  await useLanguage(page, "en");
  const attempts: { body: unknown; key: string }[] = [];
  await page.route(url => url.pathname.startsWith(api), route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === api + "/uploads") return route.fulfill({ status: 201, json: { upload_id: "upload-2" } });
    if (path === api + "/uploads/upload-2") return route.fulfill({ json: {
      upload_id: "upload-2", duplicate: { current_rights: { class: "OWN", version: 1 } },
    } });
    if (path !== api) return route.fulfill({ status: 409, json: { detail: { code: "RUN_NOT_REVIEWABLE" } } });
    attempts.push({ body: request.postDataJSON(), key: request.headers()["idempotency-key"] });
    if (attempts.length === 1) return route.fulfill({ status: 409, json: { detail: {
      code: "RIGHTS_VERSION_CONFLICT", message: "The rights changed", current_rights: { class: "LICENSED", version: 2 },
    } } });
    return route.fulfill({ status: 201, json: { id: "run-2", state: "QUEUED" } });
  });
  await page.goto("/a/gaming/overview");
  await page.getByLabel("Choose a video file").setInputFiles(file);
  await page.getByRole("button", { name: "Upload video" }).click();
  const checkbox = page.getByRole("checkbox", { name: "I confirm these rights for this run." });
  const start = page.getByRole("button", { name: "Start S1 processing" });
  await checkbox.check();
  await start.click();
  await expect(page.getByText("Licensed · v2", { exact: false })).toBeVisible();
  await expect(checkbox).not.toBeChecked();
  await expect(start).toBeDisabled();
  expect(attempts).toHaveLength(1);
  await checkbox.check();
  await start.click();
  await expect(page.getByRole("heading", { name: "S1 processing" })).toBeVisible();
  expect(attempts.map(x => x.body)).toEqual([
    { upload_id: "upload-2", rights: { confirm_current: true, expected_rights_version: 1 } },
    { upload_id: "upload-2", rights: { confirm_current: true, expected_rights_version: 2 } },
  ]);
  expect(attempts[0].key).not.toBe(attempts[1].key);
});


test("FIXTURE check a copied result before uploading, clear the hit on change and submit only a clean link", async ({ page }) => {
  await useLanguage(page, "en");
  const calls: string[] = [];
  const starts: unknown[] = [];
  await page.route(url => url.pathname.startsWith(api), route => {
    const url = new URL(route.request().url());
    const path = url.pathname.slice(api.length);
    calls.push(path + url.search);
    if (path === "/youtube-originals/Ab3_567-901") return route.fulfill({ json: { linked: true, original_run_id: "first" } });
    if (path === "/youtube-originals/Ab3_567-902") return route.fulfill({ json: { linked: false, original_run_id: null } });
    if (path === "/first/review") return route.fulfill({ json: { id: "first", state: "COMPLETED", counts: { reviewable: 1 } } });
    if (path === "/uploads") return route.fulfill({ json: { upload_id: "fresh" } });
    if (path === "/uploads/fresh") return route.fulfill({ json: { duplicate: null } });
    if (!path) starts.push(route.request().postDataJSON());
    return route.fulfill({ status: 409, json: { detail: { code: "YOUTUBE_ORIGINAL_LINKED", original_run_id: "other" } } });
  });
  await page.goto("/a/gaming/overview");
  const input = page.getByLabel("YouTube video or Instagram");
  const lookup = page.getByRole("button", { name: "Check for an existing original" });
  const watch = "https://www.youtube.com/watch?v=Ab3_567-90";
  await input.fill(watch + "1&pp=abc&v=Ab3_567-902");
  await expect(lookup).toHaveCount(0);
  await input.fill(watch + "1&pp=" + "a".repeat(150) + "%3D");
  await lookup.click();
  await page.getByRole("button", { name: "Show the original run without processing again" }).click();
  const review = page.getByRole("link", { name: "Open this run in Review" });
  await expect(review).toHaveAttribute("href", "/a/gaming/review?run=first");
  await page.getByLabel("Choose a video file").setInputFiles(file);
  const upload = page.getByRole("button", { name: "Upload video" });
  await expect(upload).toBeDisabled();
  expect(calls[0]).toBe("/youtube-originals/Ab3_567-901");
  expect(calls).not.toContain("/uploads");
  await input.fill(watch + "2&pp=ignored");
  await expect(review).toHaveCount(0);
  await lookup.click();
  await expect(page.getByText(/No original linked/)).toBeVisible();
  await upload.click();
  await page.getByLabel("Source rights").selectOption("OWN");
  await page.getByLabel("Basis for use").fill("Test fixture");
  await page.getByRole("checkbox", { name: "I confirm these rights for this run." }).check();
  await page.getByRole("button", { name: "Start S1 processing" }).click();
  await expect(page.getByText(/No new processing started/)).toBeVisible();
  expect(starts).toHaveLength(1);
  expect(starts[0]).toMatchObject({ youtube_url: watch + "2" });
  expect(JSON.stringify([calls, starts])).not.toContain("pp=");
});

test("FIXTURE external YouTube search and the declared link stay separate from a provider call", async ({ page }) => {
  await useLanguage(page, "en");
  const starts: unknown[] = [];
  await page.route(url => url.pathname.startsWith(api), route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === api + "/uploads") return route.fulfill({ json: { upload_id: "upload-yt" } });
    if (path === api + "/uploads/upload-yt") return route.fulfill({ json: { upload_id: "upload-yt", duplicate: null } });
    if (path === api && req.method() === "POST") starts.push(req.postDataJSON());
    if (path === api + "/earlier/review") {
      return route.fulfill({ json: { id: "earlier", state: "COMPLETED", counts: { reviewable: 5 } } });
    }
    return route.fulfill({ status: 409, json: { detail: { code: "YOUTUBE_ORIGINAL_LINKED", original_run_id: "earlier" } } });
  });
  await page.goto("/a/gaming/overview");
  await page.getByText("Find a video on YouTube", { exact: true }).click();
  const topic = page.getByLabel("Search topic");
  await expect(page.getByRole("link", { name: "Search YouTube in a new tab" })).toHaveCount(0);
  await topic.fill("Drawing & music");
  await expect(page.getByRole("link", { name: "Search YouTube in a new tab" }))
    .toHaveAttribute("href", "https://www.youtube.com/results?search_query=Drawing%20%26%20music");
  await page.getByLabel("Choose a video file").setInputFiles(file);
  await page.getByRole("button", { name: "Upload video" }).click();
  const link = "https://youtu.be/Ab3_567-901";
  await page.getByLabel("YouTube video or Instagram").fill(link);
  await page.getByLabel("Source rights").selectOption("OWN");
  await page.getByLabel("Basis for use").fill("Test fixture");
  const check = page.getByRole("checkbox", { name: "I confirm these rights for this run." });
  await check.check();
  await topic.fill("Новая тема");
  await expect(check).not.toBeChecked();
  await check.check();
  await page.getByRole("button", { name: "Start S1 processing" }).click();
  await expect.poll(() => starts.length).toBe(1);
  expect(starts[0]).toMatchObject({ youtube_url: link, youtube_topic: "Новая тема" });
  expect(starts[0]).not.toHaveProperty("instagram_url");
  await expect(page.getByText(/No new processing started/)).toBeVisible();
  await page.getByRole("button", { name: "Show the original run without processing again" }).click();
  await expect(page.getByRole("link", { name: "Open this run in Review" })).toHaveAttribute("href", "/a/gaming/review?run=earlier");
  await page.getByLabel("YouTube video or Instagram").fill("https://youtu.be/Ab3_567-902");
  await expect(page.getByRole("button", { name: "Show the original run without processing again" })).toHaveCount(0);
  expect(starts).toHaveLength(1);
});
