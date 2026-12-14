import { expect, test } from "@playwright/test";
import type { Job } from "../src/api/types";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

test("FIXTURE cancelling a running submission reports the actual queue outcome", async ({ page }) => {
  const data = fixtureResponses();
  data["/api/ui/preferences"] = { language: "en" };
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  const id = "01K00000000000000000000001";
  const job: Job = {
    id, stage: "s3.youtube.upload", pipeline_step: "publish", resource_class: "PUB", state: "RUNNING",
    attempts: 1, max_attempts: 4, priority: 0, account_id: "fixture-account", pipeline_id: null,
    lease_owner: null, last_error: null, result: null, error_class: null, started_at: null,
    finished_at: null, heartbeat_at: null, created_at: "2026-11-20T00:00:00Z",
    updated_at: "2026-11-20T00:00:00Z", next_attempt_at: "2026-11-20T00:00:00Z",
  };
  const writes: string[] = [];
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET") {
      writes.push(request.method() + " " + path);
      if (request.method() === "POST" && path === `/api/queue/jobs/${id}/cancel`) {
        job.state = "PUBLISH_STATUS_UNKNOWN";
        return route.fulfill({ json: { cancelled: false, job: job.state } });
      }
    } else if (path === "/api/queue/jobs") {
      return route.fulfill({ json: { jobs: [job], pipeline: ["publish"] } });
    } else if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto("/queue");
  await page.getByRole("button", { name: "Cancel", exact: true }).press("Enter");
  await page.getByRole("button", { name: "Cancel job", exact: true }).press("Enter");
  const notice = page.getByRole("status").filter({ hasText: "Not cancelled" });
  await expect(notice).toContainText("Another upload is blocked");
  await expect(page.getByText("Job cancelled", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retry", exact: true })).toHaveCount(0);
  expect(writes).toEqual([`POST /api/queue/jobs/${id}/cancel`]);
});

for (const language of ["en", "ru"] as const) {
  for (const width of [1280, 820, 390, 360]) {
    test("FIXTURE " + language + " queue preserves focus and reports upload evidence at " + width, async ({ page, context }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
      const data = fixtureResponses();
      data["/api/ui/preferences"] = { language };
      const job: Job = {
        id: "01K00000000000000000000001", stage: "s3.youtube.upload", pipeline_step: "publish",
        state: "PUBLISH_STATUS_UNKNOWN", resource_class: "PUB", attempts: 1, max_attempts: 4, priority: 0,
        account_id: "fixture-account", pipeline_id: null, lease_owner: null, last_error: "FIXTURE raw technical detail",
        result: null, error_class: null, started_at: null, finished_at: null, heartbeat_at: null,
        created_at: "2026-11-20T00:00:00Z", updated_at: "2026-11-20T00:00:00Z", next_attempt_at: "2026-11-20T00:00:00Z",
      };
      let inspections = 0;
      const unexpected: string[] = [];
      const studioVisits: { url: string; referrer?: string }[] = [];
      await context.route("https://studio.youtube.com/**", route => {
        const request = route.request();
        studioVisits.push({ url: request.url(), referrer: request.headers()["referer"] });
        return route.fulfill({ contentType: "text/html", body: "<title>Fixture Studio</title>" });
      });
      await page.route("**/api/**", route => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        if (request.method() === "GET") {
          if (path === "/api/accounts/gaming/queue/jobs/" + job.id + "/youtube-transfer") {
            inspections++;
            return route.fulfill({ json: {job_id:job.id, pinned:true, acknowledged:0, dispatched_end:262144,
              total_bytes:300000, stopped:false, missing_operations:["resumable.status","resumable.chunk"],
              quota_day:"2026-12-13", time_zone:"America/Los_Angeles",
              upload_bucket:{used:1, factory_allowance:100, provider_exhausted:false}} });
          }
          if (path === "/api/queue/jobs") return route.fulfill({ json: { jobs: [job], pipeline: ["publish"] } });
          if (path in data) return route.fulfill({ json: data[path] });
        }
        unexpected.push(request.method() + " " + path);
        return route.fulfill({ status: 418, json: {} });
      });
      await page.goto("/queue");
      const toggle = page.getByRole("button", { name: new RegExp(job.id) });
      await toggle.focus();
      await page.keyboard.press("Enter");
      await expect(toggle).toHaveAttribute("aria-expanded", "true");
      const status = page.getByRole("row").getByRole("status").filter({ has: page.locator("p") });
      const studio = page.getByRole("link", { name: language === "en"
        ? "Open video in YouTube Studio (new tab)" : "Открыть видео в YouTube Studio (в новой вкладке)" });
      await expect(status).toContainText(language === "en" ? "Another upload is blocked" : "Повторная отправка остановлена");
      await expect(status).toContainText(language === "en" ? "No check result is recorded" : "нет сохранённого результата сверки");
      await expect(studio).toHaveCount(0);
      await expect(page.getByText("FIXTURE raw technical detail")).toHaveCount(0);
      await expect(page.getByRole("button", { name: /^(Retry|Повторить)$/ })).toHaveCount(0);
      expect(inspections).toBe(0);
      const journal = page.getByRole("button", {name:language === "en" ?
        "Check local upload journal" : "Проверить локальный журнал загрузки"});
      await journal.click();
      await expect(page.getByText(/resumable.status, resumable.chunk/)).toBeVisible();
      await expect(page.getByText(/0 \/ 300000.*262144/)).toBeVisible();
      expect(inspections).toBe(1);
      await toggle.focus();
      job.state = "COMPLETED";
      job.upload_observation = { outcome: "VIDEO_CONFIRMED", video_id: "oldVideo_ID" };
      job.result = { state: "UPLOAD_ACCEPTED", publication_id: "01K00000000000000000000002", video_id: "invalid" };
      await expect(status).toContainText(language === "en" ? "without a confirmed YouTube video ID" : "нет подтверждённого идентификатора", {timeout: 15000});
      await expect(journal).toHaveCount(0);
      await expect(studio).toHaveCount(0);
      job.result.video_id = "abcdefghijk";
      await expect(status).toContainText(language === "en" ? "does not confirm public visibility" : "не подтверждает публичную видимость", {timeout: 15000});
      await expect(status.getByText("abcdefghijk")).toBeVisible();
      await expect(status.getByText("oldVideo_ID")).toHaveCount(0);
      await expect(toggle).toBeFocused();
      const expectedUrl = "https://studio.youtube.com/video/abcdefghijk/edit";
      await expect(studio).toHaveAttribute("href", expectedUrl);
      await expect(studio).toBeVisible();
      expect(studioVisits).toEqual([]);
      if (language === "ru" && width === 390) {
        await studio.focus();
        const opened = page.waitForEvent("popup");
        await studio.press("Enter");
        const tab = await opened;
        await expect(tab).toHaveTitle("Fixture Studio");
        expect(await tab.evaluate(() => window.opener === null)).toBe(true);
        expect(studioVisits).toEqual([{ url: expectedUrl, referrer: undefined }]);
        await tab.close();
        await expect(page).toHaveURL(/\/queue$/);
        await expect(status.getByText("abcdefghijk")).toBeVisible();
        await toggle.focus();
      }
      await page.keyboard.press("Space");
      await expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(unexpected).toEqual([]);
    });
  }
}

for (const language of ["en", "ru"] as const) {
  test("FIXTURE shows the reconciliation beside its original upload attempt · " + language, async ({ page, context }) => {
    await page.setViewportSize({ width: language === "ru" ? 390 : 1280, height: 900 });
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language };
    const video = "foundVid_01";
    const cases = [
      { observation: { outcome: "VIDEO_CONFIRMED", video_id: video }, en: "found this attempt’s video", ru: "видео из этой попытки есть на YouTube" },
      { observation: { outcome: "NO_EVIDENCE" }, en: "without finding a matching video", ru: "Совпадений не найдено" },
      { observation: { outcome: "INDETERMINATE" }, en: "could not determine", ru: "не удалось установить" },
      { observation: { outcome: "VIDEO_CONFIRMED", video_id: "../invalid/id" }, en: "could not determine", ru: "не удалось установить" },
      { observation: null, en: "No check result is recorded", ru: "нет сохранённого результата сверки" },
    ] as const;
    const jobs: Job[] = cases.map((entry, index) => ({
      id: "01K0000000000000000000000" + index, stage: "s3.youtube.upload", pipeline_step: "publish",
      state: "PUBLISH_STATUS_UNKNOWN", resource_class: "PUB", attempts: 1, max_attempts: 4, priority: 0,
      account_id: "fixture-account", pipeline_id: null, lease_owner: null, error_class: null, last_error: null,
      result: null, upload_observation: entry.observation, started_at: null, finished_at: null, heartbeat_at: null,
      created_at: "2026-11-20T00:00:00Z", updated_at: "2026-11-20T00:00:00Z", next_attempt_at: "2026-11-20T00:00:00Z",
    }));
    const unexpected: string[] = [];
    await context.route(url => !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), route => {
      unexpected.push("external " + new URL(route.request().url()).hostname);
      return route.abort();
    });
    await page.route("**/api/**", route => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      if (req.method() === "GET" && path === "/api/queue/jobs") return route.fulfill({ json: { jobs, pipeline: ["publish"] } });
      if (req.method() === "GET" && path in data) return route.fulfill({ json: data[path] });
      unexpected.push(req.method() + " " + path);
      return route.fulfill({ status: 418, json: {} });
    });
    await page.goto("/queue");
    const summaries = language === "en"
      ? ["Video found", "No match found", "Check inconclusive", "Check inconclusive"]
      : ["Видео найдено", "Совпадений не найдено", "Результат неясен", "Результат неясен"];
    for (const [index, entry] of cases.entries()) {
      const toggle = page.getByRole("button", { name: new RegExp(jobs[index].id) });
      const row = page.getByRole("row").filter({ has: toggle });
      if (index < summaries.length) await expect(row.getByText(summaries[index], { exact: true })).toBeVisible();
      else for (const summary of summaries) await expect(row.getByText(summary, { exact: true })).toHaveCount(0);
      await toggle.focus();
      await toggle.press("Enter");
      await expect(toggle).toHaveAttribute("aria-expanded", "true");
      const details = page.getByRole("row").filter({ has: page.getByText(jobs[index].id, { exact: true }) });
      const status = details.getByRole("status");
      await expect(status).toContainText(entry[language]);
      await expect(status).toContainText(language === "en" ? "Another upload is blocked" : "Повторная отправка остановлена");
      await expect(status.getByText(video, { exact: true })).toHaveCount(index === 0 ? 1 : 0);
      await expect(status.getByText("../invalid/id", { exact: true })).toHaveCount(0);
      if (index === 0) {
        for (const width of [360, 390]) {
          await page.setViewportSize({ width, height: 900 });
          // A block can be "visible" while its actual text is clipped by a scrolling table.
          const bounds = await status.evaluate(element => {
            const pane = element.closest(".table-wrap") as HTMLElement;
            const clip = pane.getBoundingClientRect();
            const range = document.createRange();
            const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
            const rects: DOMRect[] = [];
            while (walker.nextNode()) {
              range.selectNodeContents(walker.currentNode);
              rects.push(...range.getClientRects());
            }
            return { scroll: pane.scrollLeft, left: Math.min(...rects.map(r => r.left)),
              right: Math.max(...rects.map(r => r.right)), clipLeft: Math.max(0, clip.left),
              clipRight: Math.min(document.documentElement.clientWidth, clip.right) };
          });
          expect(bounds.scroll).toBe(0);
          expect(bounds.left).toBeGreaterThanOrEqual(bounds.clipLeft - 1);
          expect(bounds.right).toBeLessThanOrEqual(bounds.clipRight + 1);
          await expect(toggle).toBeFocused();
        }
      }
      await expect(details.getByRole("link")).toHaveCount(0);
      // Only a local journal read is offered. No retry, upload or settlement.
      await expect(details.getByRole("button")).toHaveCount(1);
      await expect(details.getByRole("button")).toHaveAccessibleName(language === "en" ?
        "Check local upload journal" : "Проверить локальный журнал загрузки");
      await expect(toggle).toBeFocused();
    }
    await expect(page.getByRole("button", { name: /^(Retry|Повторить)$/ })).toHaveCount(0);
    expect(unexpected).toEqual([]);
  });

  test("FIXTURE explicitly checks the receipt's video once and clears stale visibility · " + language, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language };
    const publication = "01K00000000000000000000002";
    const video = "abcdefghijk";
    const job: Job = {
      id: "01K00000000000000000000001", stage: "s3.youtube.upload", pipeline_step: "publish",
      state: "COMPLETED", resource_class: "PUB", attempts: 1, max_attempts: 4, priority: 0,
      account_id: "fixture-account", pipeline_id: null, lease_owner: null, last_error: null,
      result: { state: "UPLOAD_ACCEPTED", publication_id: publication, video_id: video },
      error_class: null, started_at: null, finished_at: null, heartbeat_at: null,
      created_at: "2026-11-20T00:00:00Z", updated_at: "2026-11-20T00:00:00Z", next_attempt_at: "2026-11-20T00:00:00Z",
    };
    let release!: () => void;
    const hold = new Promise<void>(resolve => { release = resolve; });
    const calls: string[] = [];
    const unexpected: string[] = [];
    let privateCheck = "MATCHED";
    let privacy = "private";
    let upload = "processed";
    let readId = video;
    let quota = false;
    await page.route("**/api/**", async route => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      if (req.method() === "GET" && path === "/api/queue/jobs") return route.fulfill({ json: { jobs: [job], pipeline: ["publish"] } });
      if (req.method() === "GET" && path in data) return route.fulfill({ json: data[path] });
      if (req.method() === "POST" && path === `/api/accounts/gaming/publications/${publication}/visibility`) {
        calls.push(req.postDataJSON().expected_video_id);
        await hold;
        if (quota) return route.fulfill({ status: 429, json: { detail: { code: "CHANNEL_QUOTA_EXHAUSTED" } } });
        return route.fulfill({ json: { video_id: readId, channel_id: "UC" + "a".repeat(22), state: "OBSERVED",
          checked_at: "2026-11-23T12:00:00Z", privacy, upload_status: upload,
          local_master: { artifact_id: "local-take", sha256: "f".repeat(64), generation: 1 },
          private_check: privateCheck } });
      }
      unexpected.push(req.method() + " " + path);
      return route.fulfill({ status: 418, json: {} });
    });
    await page.goto("/queue");
    await page.getByRole("button", { name: new RegExp(job.id) }).press("Enter");
    const check = page.getByRole("button", { name: language === "en" ? "Check visibility on YouTube" : "Проверить видимость на YouTube" });
    const message = (en: string, ru: string) => page.getByRole("status").filter({ hasText: language === "en" ? en : ru });
    await expect(check).toBeVisible();
    expect(calls).toEqual([]);
    await check.press("Enter");
    await expect(check).toHaveAttribute("aria-disabled", "true");
    await check.press("Enter");
    release();
    await expect(message("Processed and private", "Доступ ограничен")).toBeVisible();
    expect(calls).toEqual([video]);
    await expect(check).toBeFocused();
    const matched = message("No publication is scheduled", "Публикация не запланирована");
    await expect(matched).toContainText("f".repeat(64));
    privateCheck = "SCHEDULED";
    await check.press("Enter");
    await expect(message("Check the schedule", "проверьте расписание")).toBeVisible();
    await expect(matched).toHaveCount(0);
    privateCheck = "METADATA_CHANGED";
    await check.press("Enter");
    await expect(message("marked description differs", "описание с меткой отличается")).toBeVisible();
    privateCheck = "UNCONFIRMED";
    privacy = "public";
    upload = "uploaded";
    await check.press("Enter");
    await expect(message("Processing has yet", "Обработка ещё не подтверждена")).toBeVisible();
    const isPublic = message("Processed and public", "обработано и общедоступно");
    await expect(isPublic).toHaveCount(0);
    upload = "processed";
    await check.press("Enter");
    await expect(isPublic).toBeVisible();
    readId = "wrongVideo1";
    await check.press("Enter");
    await expect(message("Could not check", "Не удалось проверить")).toBeVisible();
    await expect(isPublic).toHaveCount(0);
    quota = true;
    await check.press("Enter");
    await expect(message("quota is exhausted", "Исчерпана квота")).toBeVisible();
    expect(calls).toEqual(Array(7).fill(video));
    expect(unexpected).toEqual([]);
  });
}
