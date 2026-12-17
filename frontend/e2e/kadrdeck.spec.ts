import { expect, test } from "@playwright/test";

for (const language of ["en", "ru"]) {
  test(`KadrDeck has a single accessible name and stays still with reduced motion (${language})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(`/landing?lang=${language}`);
    await expect(page).toHaveTitle(/^KadrDeck · /);
    const home = page.locator("header").getByRole("link", { name: "KadrDeck", exact: true });
    await expect(home).toHaveAttribute("href", "#top");
    await expect(home.locator("img")).toHaveCount(2);
    await home.locator("img").evaluateAll(images => Promise.all(images.map(img => (img as HTMLImageElement).decode())));
    expect(await home.evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
    for (const width of [320, 390, 1024, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      const type = await home.locator(".kd-type").boundingBox();
      expect(type?.width).toBeGreaterThan(100);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    }
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    await expect(home).toBeFocused();
    expect(await home.evaluate(el => el.matches(":focus-visible") && getComputedStyle(el).outlineStyle !== "none")).toBe(true);
  });
}

test("only the public header can play a one-shot reveal", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/landing?lang=en");
  const mark = page.locator("header .kd-lockup");
  await expect(mark).toBeVisible();
  expect(await mark.evaluate(el => {
    const shine = getComputedStyle(el.querySelector(".kd-shine")!, "::after");
    const type = getComputedStyle(el.querySelector(".kd-type")!);
    return [shine.animationName, shine.animationIterationCount, type.animationName, type.animationIterationCount];
  })).toEqual(["kd-spotlight", "1", "kd-rise", "1"]);
  await expect(page.locator("footer .kd-shine")).toHaveCount(0);
  await expect.poll(() => mark.evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
  await page.goto("/");
  await expect(page).toHaveTitle("KadrDeck");
  const sidebar = page.locator("#studio-navigation");
  const symbol = sidebar.getByRole("img", { name: "KadrDeck", exact: true });
  await expect(symbol).toBeVisible();
  await expect(sidebar.locator(".kd-type")).toBeHidden();
  await sidebar.locator(".glass-sidebar__expand").press("Enter");
  await expect(symbol).toBeVisible();
  await expect(sidebar.locator(".kd-type")).toBeVisible();
  const brand = sidebar.locator(".glass-sidebar__brand");
  expect(await brand.evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
});
