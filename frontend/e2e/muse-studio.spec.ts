import { test, expect } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
  test("Offline Muse · opening an uncertain run never dispatches · " + language, async ({ page }) => {
    await useLanguage(page, language);
    const methods: string[] = [];
    const id = "a".repeat(36);
    await page.route("**/api/accounts/gaming/studio/muse**", route => {
      const request = route.request();
      methods.push(request.method());
      return route.fulfill({ json: request.url().endsWith("/" + id) ?
        { id, version: 1, prompt: "Offline test", scenario: "lost", sha256: "1".repeat(64),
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
    expect(methods.length).toBeGreaterThan(1);
    expect(methods.every(m => m === "GET")).toBe(true);
  });
}
