import { test, expect } from "@playwright/test";

for (const [locale, width] of [["ru", 320], ["en", 1366]] as const) {
  test("Checking access preserves the account's unsaved scene · " + locale, async ({ page }) => {
    const ru = locale === "ru";
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), locale);
    await page.route("**/api/ui/preferences", route => route.fulfill({ json: { language: locale } }));
    await page.setViewportSize({ width, height: 820 });
    await page.goto("/a/food/workspace");

    const desk = page.locator(".workdesk").first();
    const brief = desk.getByRole("textbox", { name: /Factory Agent/ });
    await brief.fill("Tea\nSteam\nMint\nCup");
    await desk.getByRole("button", { name: ru ? "Составить план" : "Plan video" }).press("Enter");
    const action = desk.getByLabel(ru ? "Действие 2" : "Action 2", { exact: true });
    await action.fill("Mint and steam");
    const plan = desk.getByRole("link", { name: ru ? "Личный кабинет" : "My plan" });
    await plan.press("Enter");
    await expect(page).toHaveURL(/\?tab=access$/);
    await page.goBack();
    await expect(action).toHaveValue("Mint and steam");
    await plan.press("Enter");

    const access = page.locator(".desk-account");
    const check = access.getByRole("button", { name: ru ? "Проверить подписку" : "Check subscription" });
    await expect(check).toBeEnabled();
    await expect(access.getByRole("button", {
      name: ru ? "Оформить на сайте" : "Subscribe on the website",
    })).toBeDisabled();
    await page.route("**/access-demo/status", route => route.abort(), { times: 1 });
    await check.press("Enter");
    await expect(access.getByRole("status")).toContainText(ru ? "Сервер Factory недоступен" : "Factory is offline");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

    await desk.getByRole("link", { name: "Factory Agent", exact: true }).press("Enter");
    await expect(action).toHaveValue("Mint and steam");
    await page.goto("/a/gaming/workspace");
    await expect(brief).toHaveValue("");
    await expect(action).toHaveCount(0);
  });
}
