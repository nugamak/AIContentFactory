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
      await expect(studio).toHaveCount(0);
      await expect(page.getByText("FIXTURE raw technical detail")).toHaveCount(0);
      await expect(page.getByRole("button", { name: /^(Retry|Повторить)$/ })).toHaveCount(0);
      job.state = "COMPLETED";
      job.result = { state: "UPLOAD_ACCEPTED", publication_id: "01K00000000000000000000002", video_id: "invalid" };
      await expect(status).toContainText(language === "en" ? "without a confirmed YouTube video ID" : "нет подтверждённого идентификатора", {timeout: 15000});
      await expect(studio).toHaveCount(0);
      job.result.video_id = "abcdefghijk";
      await expect(status).toContainText(language === "en" ? "Public visibility has yet to be verified" : "Публичная видимость ещё не проверена", {timeout: 15000});
      await expect(status.getByText("abcdefghijk")).toBeVisible();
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
