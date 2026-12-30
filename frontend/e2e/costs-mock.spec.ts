import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

for (const lang of ["ru", "en"] as const) {
  test("Costs · distinguish recorded tests from requests and preserve the ledger · " + lang, async ({ page }) => {
    await useLanguage(page, lang);
    const ru = lang === "ru";
    await page.setViewportSize({ width: ru ? 320 : 390, height: 900 });
    const usd = (amount_micros: number) => [{ amount_micros, currency: "USD" }];
    const base = { failed_calls: 0, pending_calls: 0, unknown_outcome_calls: 0, unknown_cost_calls: 0, input_tokens: 0, output_tokens: 0 };
    const studio = { ...base, role: "STUDIO_MUSE_MOCK", model: "test-model-" + "x".repeat(55), spent: usd(0), calls: 22, pending_calls: 2 };
    // Same model on a different contract. Neither its name nor a zero amount proves a MOCK.
    const real = { ...base, role: "STUDIO_META_VIDEO", model: studio.model, spent: usd(123450), calls: 1 };
    const daily = { ...base, role: "DAILY_VIDEO", model: "daily", spent: usd(0), calls: 3, failed_calls: 3 };
    const other = { ...base, role: "PRIMARY_ANALYSIS", model: "text", spent: null, calls: 1, unknown_cost_calls: 1 };
    const writes: string[] = [];
    let mixed = true;
    await page.route("**/api/costs", route => {
      if (route.request().method() !== "GET") { writes.push(route.request().method()); return route.abort(); }
      const today = mixed
        ? { ...base, calls: 27, spent: real.spent, unknown_cost_calls: 1, pending_calls: 2, unknown_outcome_calls: 1,
            failed_calls: 3, by_role: [{ ...real, unknown_outcome_calls: 1 }, studio, other, daily] }
        : { ...base, calls: 1, spent: usd(0), by_role: [{ ...real, spent: usd(0) }] };
      const accounts = [{ slug: "food", name: "Food", budgets: { per_job_usd: 0, daily_usd: 1, monthly_usd: 20 } }];
      return route.fulfill({ json: { accounts, paid_calls_enabled: false,
        today: { ...today, time_zone: "UTC", day_start: "2026-12-30T00:00:00Z", recent: [] } } });
    });
    await page.goto("/costs");
    const metrics = page.locator("main .metric-strip");
    await expect(metrics).toContainText("$0.12345");
    const count = metrics.locator(".metric").nth(1);
    await expect(count.locator(".metric__value")).toHaveText("27");
    const failures = metrics.locator(".metric").nth(2);
    await expect(failures).toContainText(ru ? "Подтверждённые ошибки" : "Confirmed failures");
    await expect(failures.locator(".metric__value")).toHaveText("3");
    const unresolved = page.locator("main .cost-outcomes");
    await expect(unresolved).toContainText(ru ? "Незавершённые записи — 2" : "Unfinished records · 2");
    await expect(unresolved).toContainText(ru ? "Исход неизвестен — 1" : "Unknown outcome · 1");
    await expect(count.locator(".metric__hint")).toContainText(/MOCK.*22/);
    await expect(metrics).toContainText(ru ? "Неполные данные" : "Partial");
    const rows = page.locator("main table").first().locator("tbody tr");
    await expect(rows.first()).toContainText(ru ? "Видео Meta" : "Meta video");
    await expect(rows.nth(3)).toContainText(ru ? "Видео Daily" : "Daily video");
    await expect(rows.nth(1)).toContainText("MOCK");
    await expect(rows.nth(1)).toContainText("$0.00");
    await expect(rows.nth(2).locator("td").last()).toHaveText("—");
    await expect(page.getByRole("columnheader", { name: ru ? "Последняя модель" : "Latest model" })).toBeVisible();
    const tables = page.locator("main .table-wrap");
    await expect(tables).toHaveCount(2);
    for (const width of [ru ? 320 : 390, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
      expect(await tables.evaluateAll(wraps => wraps.every(w => w.scrollWidth <= w.clientWidth + 1))).toBe(true);
    }
    await expect(page.getByRole("cell", { name: "Food" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
    mixed = false;
    await page.reload();
    await expect(count.locator(".metric__value")).toHaveText("1");
    await expect(unresolved).toHaveCount(0);
    await expect(count).not.toContainText("MOCK");
    await expect(rows.first()).not.toContainText("MOCK");
    await expect(metrics).toContainText("$0.00");
    expect(writes).toEqual([]);
  });
}
