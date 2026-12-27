import { test, expect } from "@playwright/test";
import { useLanguage } from "./lang";

test.use({ timezoneId: "Asia/Yekaterinburg" });

async function gamingScope(page: import("@playwright/test").Page) {
  const accounts: { id: string; slug: string }[] = await (await page.request.get("/api/accounts")).json();
  return { account_id: accounts.find(a => a.slug === "gaming")!.id, mode: "MOCK" };
}

for (const language of ["ru", "en"] as const) {
  test("Offline Muse · opening an uncertain run never dispatches · " + language, async ({ page }) => {
    await useLanguage(page, language);
    const scope = await gamingScope(page);
    const methods: string[] = [];
    const id = "a".repeat(36);
    await page.route("**/api/accounts/gaming/studio/muse**", route => {
      const request = route.request();
      methods.push(request.method());
      return route.fulfill({ json: request.url().endsWith("/" + id) ?
        { ...scope, id, version: 1, prompt: "Offline test", scenario: "lost", sha256: "1".repeat(64),
          job_id: "01H".padEnd(26, "1"), state: "FAILED", phase: "OUTCOME_UNKNOWN",
          counts: { create: 1, status: 0, content: 0 } } :
        { plans: [{ id, prompt: "Offline test" }], connected: true, mode: "MOCK" } });
    });
    await page.goto("/providers");
    await page.locator('a[href="/a/gaming/workflow-studio?view=muse"]').first().click();
    await page.getByRole("link", { name: "Offline test", exact: true }).click();
    const warning = page.getByText(/Повторная отправка заблокирована|Resubmission is blocked/);
    await expect(warning).toBeVisible();
    await page.reload();
    await expect(warning).toBeVisible();
    await expect(page.getByRole("button", { name: /Запустить тест|Start test/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Проверить сохранённый ID|Check saved ID/ })).toHaveCount(0);
    expect(methods.length).toBeGreaterThan(1);
    expect(methods.every(m => m === "GET")).toBe(true);
  });

  test("Offline Muse · recheck needs an explicit action on the saved operation · " + language, async ({ page }) => {
    await useLanguage(page, language);
    const scope = await gamingScope(page);
    const id = "c".repeat(36);
    const pins = { job_id: "1".repeat(26), operation_id: "video_saved", sha256: "2".repeat(64) };
    const posts: unknown[] = [];
    let eligible = false;
    const after = "2030-01-10T23:11:12+00:00";
    await page.route("**/api/accounts/gaming/studio/muse**", route => {
      const request = route.request();
      if (request.method() === "POST") {
        posts.push([new URL(request.url()).pathname, request.postDataJSON()]);
        return route.fulfill({ json: { job_id: pins.job_id } });
      }
      return route.fulfill({ json: request.url().endsWith("/" + id) ?
        { ...scope, id, version: 1, prompt: "Time out", scenario: "normal", ...pins,
          state: posts.length ? "QUEUED" : "FAILED", phase: posts.length ? "RECHECK_QUEUED" : "CHECK_REQUIRED",
          recheck: posts.length ? null : { eligible, available_at: after } } :
        { plans: [], connected: true, mode: "MOCK" } });
    });
    await page.goto("/a/gaming/workflow-studio?view=muse&doc=" + id);
    const check = page.getByRole("button", { name: /Проверить сохранённый ID|Check saved ID/ });
    await expect(page.locator("time[datetime='" + after + "']")).toBeVisible();
    await expect(check).toHaveCount(0);
    eligible = true;
    await page.getByRole("button", { name: /Обновить состояние|Refresh state/ }).click();
    await expect(check).toBeVisible();
    await page.reload();
    await expect(check).toBeVisible();
    expect(posts).toHaveLength(0);
    await check.click();
    await expect(page.getByText(/Проверяем сохранённый ID|Checking the saved ID/)).toBeVisible();
    await expect(check).toHaveCount(0);
    expect(posts).toEqual([["/api/accounts/gaming/studio/muse/" + id + "/recheck", { ...pins, confirmed: true }]]);
  });

  test("Offline Muse · polling notices survive reload and stop at the deadline · " + language, async ({ page }) => {
    await useLanguage(page, language);
    const scope = await gamingScope(page);
    const ru = language === "ru";
    const id = "b".repeat(36);
    const methods: string[] = [];
    const next = "2030-01-10T23:06:07+00:00";
    const deadline = "2030-01-10T23:11:12+00:00";
    const wait = { reason: "HTTP_429", timing: "SCHEDULED", content: false,
      next_poll_at: next as string | null, deadline_at: deadline };
    let done = false;
    await page.route("**/api/accounts/gaming/studio/muse**", route => {
      methods.push(route.request().method());
      return route.fulfill({ json: route.request().url().endsWith("/" + id) ?
        { ...scope, id, version: 1, prompt: "Wait test", scenario: "normal", sha256: "1".repeat(64),
          job_id: "01H".padEnd(26, "1"), operation_id: "video_saved", state: done ? "FAILED" : "WAITING_RESOURCE",
          phase: done ? "CHECK_REQUIRED" : "POLLING", poll_wait: done ? null : wait } :
        { plans: [{ id, prompt: "Wait test" }], connected: true, mode: "MOCK" } });
    });
    await page.goto("/a/gaming/workflow-studio?view=muse&doc=" + id);
    const notice = page.locator(".callout").filter({ hasText: /429|503/ });
    await expect(notice).toContainText(ru ? "Слишком много запросов (429)" : "Too many requests (429)");
    await expect(notice).toContainText(ru ? "не раньше" : "no earlier than");
    await expect(notice.locator("time")).toHaveAttribute("datetime", next);
    await expect(notice.locator("time")).toContainText("04:06:07");
    await expect(notice.locator("time")).toContainText("GMT+5");
    await page.reload();
    await expect(notice.locator("time")).toHaveAttribute("datetime", next);
    await expect(page.getByText("video_saved", { exact: true })).toBeVisible();
    wait.reason = "HTTP_503";
    wait.content = true;
    wait.timing = "DUE";
    await expect(notice).toContainText(ru ? "Сервис временно недоступен (503)" : "Service temporarily unavailable (503)");
    await expect(notice).toContainText(ru ? "Скачивание MP4" : "MP4 download");
    await expect(notice).toContainText(ru ? "ждёт своей очереди" : "Check due since");
    wait.timing = "NO_POLL";
    wait.next_poll_at = null;
    await page.reload();
    await expect(notice).toContainText(ru ? "новых проверок не будет" : "No more checks");
    await expect(notice.locator("time")).toHaveAttribute("datetime", deadline);
    wait.timing = "EXPIRED";
    await page.reload();
    await expect(notice).toContainText(ru ? "Время ожидания истекло" : "waiting period has ended");
    await expect(notice.locator("time")).toHaveCount(0);
    done = true;
    await page.reload();
    await expect(page.getByText("CHECK_REQUIRED · FAILED")).toBeVisible();
    await expect(notice).toHaveCount(0);
    expect(methods.every(method => method === "GET")).toBe(true);
  });
}
