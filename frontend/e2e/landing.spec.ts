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
      await expect(page.locator("h1")).toContainText(language === "en" ? "From idea" : "От идеи");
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

test("the mobile menu, path selection and Review detail work from the keyboard", async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const unexpected: string[] = [];
  page.on("pageerror", error => unexpected.push(error.message));
  page.on("response", response => { if (response.status() >= 400) unexpected.push(response.url()); });
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.origin !== new URL(baseURL!).origin || /^\/(api\/|landing\/media\/)/.test(url.pathname)) {
      unexpected.push(request.url());
    }
  });
  await page.goto("/landing?lang=en");
  await expect(page.getByRole("heading", { name: "From idea to final cut." })).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  await menu.press("Enter");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Features" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await menu.press("Space");
  await page.getByRole("navigation").getByRole("link", { name: "Examples" }).press("Enter");
  await expect(page).toHaveURL(/#examples$/);
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  const detail = page.getByRole("button", { name: "Inspect the Review screen" });
  await detail.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("S1 preview");
  await expect(dialog.getByRole("button", { name: "Close" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(detail).toBeFocused();

  const lineArt = page.getByRole("button", { name: "Show line art" });
  await lineArt.press("Enter");
  await page.getByRole("button", { name: "Show full artwork", pressed: true }).press("Space");
  await expect(lineArt).toHaveAttribute("aria-pressed", "false");
  await page.getByRole("tab").first().press("ArrowRight");
  const shorts = page.getByRole("tab", { name: /Shorts/ });
  await expect(shorts).toBeFocused();
  await expect(shorts).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toContainText("permission");
  await expect(page.locator("#workflow")).toContainText("Transcribe speech");
  await page.locator("#workflow li button").last().press("Enter");
  await expect(page.locator("#ms-stage")).toContainText("04 / 04");
  await shorts.press("Home");
  await expect(page.locator("#workflow")).toContainText("Piper");
  await expect(page.locator("#ms-stage")).toContainText("01 / 04");
  expect(unexpected).toEqual([]);
});

test("scrolling updates the workflow in both directions without locking the page", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/landing?lang=ru");
  await page.locator("main").getByRole("link", { name: "Как это работает" }).click();
  await expect(page).toHaveURL(/#workflow$/);
  const buttons = page.locator("#workflow li button");
  for (const index of [0, 1, 2, 3, 2, 1, 0]) {
    const button = buttons.nth(index);
    await button.evaluate(node => node.scrollIntoView({ block: "center" }));
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator("#ms-stage")).toContainText("0" + (index + 1) + " / 04");
  }
});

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
