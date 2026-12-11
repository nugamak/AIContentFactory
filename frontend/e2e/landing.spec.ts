import { expect, test } from "@playwright/test";

for (const language of ["en", "ru"] as const) {
  for (const width of [1440, 768, 390, 320]) {
    test(`landing ${language} at ${width}px works without a studio API`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ reducedMotion: "reduce" });
      const apiCalls: string[] = [];
      await page.route("**/api/**", route => {
        apiCalls.push(route.request().url());
        return route.abort();
      });
      await page.goto(`/landing?lang=${language}`);
      await expect(page.locator("html")).toHaveAttribute("lang", language);
      await expect(page.locator("h1")).toContainText(language === "en" ? "From first idea" : "От идеи");
      await expect(page.locator("h1 span")).toHaveText(language === "en" ? "to final cut." : "до финального кадра.");
      const asset = page.locator("figure img");
      await expect.poll(() => asset.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      await expect(page.getByRole("heading", { name: language === "en" ? "Run Daily on a schedule" : "Запускайте Daily по расписанию" })).toBeVisible();
      const fullSize = page.getByRole("link", { name: language === "en" ? "Open full-size preview" : "Открыть скриншот целиком" });
      await expect(fullSize).toHaveAttribute("href", /review-preview/);
      await page.keyboard.press("Tab");
      await expect(page.locator(".skip-link")).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.locator("main")).toBeFocused();
      await page.locator("#faq summary").first().focus();
      await page.keyboard.press("Enter");
      await expect(page.locator("#faq details").first()).toHaveAttribute("open", "");
      await page.getByRole("link", { name: language === "en" ? "RU" : "EN", exact: true }).click();
      await expect(page.locator("html")).toHaveAttribute("lang", language === "en" ? "ru" : "en");
      expect(apiCalls).toEqual([]);
    });
  }
}

test("the English landing opens the existing Factory and its Daily route", async ({ page }) => {
  await page.route("**/api/ui/preferences", route => route.fulfill({ json: { language: "en" } }));
  await page.goto("/landing?lang=en");
  await page.locator("main").getByRole("link", { name: "Open Factory" }).first().click();
  await expect(page).toHaveURL(/\/$/);
  const start = page.getByRole("region", { name: "Start production" });
  await start.getByRole("link", { name: "Daily production" }).click();
  const path = new URL(page.url()).pathname;
  expect(path).toMatch(/^\/a\/[^/]+\/daily$/);
  await expect(page.getByRole("heading", { name: "Daily production", exact: true })).toBeVisible();
  await expect(page.getByLabel("Storyboard version", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Prepare assignment" })).toBeVisible();
  await expect(page.locator("#studio-navigation").getByRole("link", { name: "Daily production" })).toHaveAttribute("aria-current", "page");
});

test("the Discovery tabs keep selection and focus in sync with keyboard navigation", async ({ page }) => {
  await page.goto("/a/gaming/discovery");
  const tabs = page.getByRole("tab");
  await expect(tabs).toHaveCount(3);
  await tabs.nth(0).focus();
  await page.keyboard.press("ArrowRight");
  await expect(tabs.nth(1)).toBeFocused();
  await expect(tabs.nth(1)).toHaveAttribute("aria-selected", "true");
  await expect(tabs.nth(0)).toHaveAttribute("tabindex", "-1");
  await page.keyboard.press("End");
  await expect(tabs.nth(2)).toBeFocused();
  await expect(tabs.nth(2)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowRight");
  await expect(tabs.nth(0)).toBeFocused();
  await expect(tabs.nth(0)).toHaveAttribute("aria-selected", "true");
});
