import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

for (const lang of ["ru", "en"] as const) {
  test("First launch · wait for the worker heartbeat without starting another supervisor · " + lang, async ({ page }) => {
    const ru = lang === "ru";
    await useLanguage(page, lang);
    await page.setViewportSize({ width: ru ? 320 : 1440, height: 900 });
    let online = false;
    const writes: string[] = [];
    await page.route("**/api/**", route => {
      if (route.request().method() === "GET") return route.fallback();
      writes.push(route.request().method());
      return route.abort();
    });
    await page.route("**/api/system/status", route => route.fulfill({ json: {
      version: "fixture", overall: online ? "RUNNING" : "IDLE", checked_at: new Date().toISOString(),
      kill_switch: { engaged: false }, supervisor_running: online, workers_live: Number(online),
      jobs: { active: 0, waiting: ru ? 2 : 0, dead_letter: 0, failed: 0, completed: 0, by_state: {} },
      notices: online ? [] : [{ code: "SUPERVISOR_OFF", level: "info", params: {}, title: "Test", detail: "factory supervise" }],
    } }));
    await page.route("**/api/workers", route => route.fulfill({ json: {
      live: [], recent: [], expected_slots: ["CPU0"], gpu_locks: [], gpu_enabled: false, gpu_lock_name: "test",
    } }));
    await page.goto("/");
    const now = page.locator(".now__state");
    await expect(now).toBeVisible();
    await expect(now).toContainText("Factory.exe");
    await expect(now).not.toContainText("factory supervise");
    if (ru) await expect(now).toContainText("2");
    const bell = page.getByRole("button", { name: ru ? /Уведомления/ : /Notifications/ });
    await bell.press("Enter");
    await expect(page.locator(".notice__detail")).toContainText("Factory.exe");
    await expect(page.locator(".notices")).not.toContainText("factory supervise");
    await page.keyboard.press("Escape");
    online = true;
    await expect(now).toContainText(ru ? "Воркеров в сети" : "worker(s) online", { timeout: 10000 });
    await expect(now).not.toContainText("Factory.exe");
    online = false;
    await page.locator('a[href="/workers"]').last().press("Enter");
    const help = page.locator("main .callout").filter({ hasText: "Factory.exe" });
    await expect(help).toBeVisible();
    await expect(page.getByText(ru ? "Работа на GPU отключена в настройках." : "GPU work is disabled in settings.")).toBeVisible();
    await expect(page.getByText(ru ? /Следующая GPU-задача/ : /The next GPU job/)).toHaveCount(0);
    await expect(help.locator("code")).toBeHidden();
    await help.locator("summary").press("Enter");
    await expect(help.locator("code")).toBeVisible();
    await expect(help.locator("code")).toHaveText(".\\factory.cmd supervise");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
    await help.getByRole("link").press("Enter");
    await expect(page).toHaveURL("/logs");
    expect(writes).toEqual([]);
  });
}
