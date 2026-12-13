import { test, expect } from "@playwright/test";

for (const [locale, width] of [["ru", 320], ["en", 1366]] as const) {
  test("Workspace recovers from empty skill filters · " + locale, async ({ page }) => {
    const ru = locale === "ru";
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), locale);
    await page.route("**/api/ui/preferences", route => route.fulfill({ json: { language: locale } }));
    await page.setViewportSize({ width, height: 820 });
    const accountWrites: string[] = [];
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET" && path.startsWith("/api/accounts/")) accountWrites.push(path);
    });
    await page.goto("/a/food/workspace?tab=skills");

    const desk = page.locator(".workdesk");
    const search = desk.getByRole("searchbox", { name: ru ? "Поиск сценариев" : "Search skills" });
    const video = desk.getByRole("button", { name: ru ? "Видео" : "Video", exact: true });
    const all = desk.getByRole("button", { name: ru ? "Все" : "All", exact: true });
    await video.press("Enter");
    await search.fill(ru ? "Озвучка" : "Scene narration");
    await expect(desk.getByRole("status")).toContainText(ru ? "Нет совпадений" : "No matches");
    await expect(desk.getByRole("article")).toHaveCount(0);

    await desk.getByRole("button", { name: ru ? "Сбросить фильтры" : "Reset filters" }).press("Enter");
    await expect(search).toHaveValue("");
    await expect(search).toBeFocused();
    await expect(all).toHaveAttribute("aria-pressed", "true");
    await expect(desk.getByRole("article")).toHaveCount(6);
    await expect(desk.getByRole("status")).toHaveCount(0);
    const card = desk.getByRole("link", { name: ru ? /Вертикальный ролик/ : /Vertical short/ });
    await card.press("Enter");
    await expect(desk.getByRole("textbox", { name: /Factory Agent/ })).toHaveValue(
      ru ? "Утренняя чашка чая" : "A morning cup of tea",
    );
    expect(accountWrites).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}
