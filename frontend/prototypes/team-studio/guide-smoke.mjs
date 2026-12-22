import { chromium, expect } from "@playwright/test";

const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined });
const url = new URL("./out/Team-Studio.html", import.meta.url);
const network = [];
try {
  for (const [width, language] of [[1440, "ru"], [1024, "en"], [390, "en"], [320, "ru"]]) {
    const page = await browser.newPage({ viewport: { width, height: 900 }, reducedMotion: "no-preference" });
    await page.route(/^https?:/, route => {
      network.push(route.request().method());
      return route.abort();
    });
    await page.addInitScript(lang => localStorage.setItem("lab.language", lang), language);
    await page.goto(url.href + "?view=home&robot=demo");
    const guide = page.getByRole("button", { name: "KadrDeck · AI Copilot" });
    await expect(guide).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    if (width >= 1024) {
      const tools = page.getByRole("group", { name: "Factory Orbit" });
      for (const label of ["Copilot", language === "ru" ? "Модели" : "Models"]) {
        const tool = tools.getByRole("button", { name: label, exact: true });
        const bounds = await tool.boundingBox();
        await tool.hover();
        await expect(page.getByRole("dialog")).toHaveCount(0);
        expect(await tool.boundingBox()).toEqual(bounds);
        await tool.click();
        await expect(page.locator(label === "Copilot" ? "dialog.ai" : "dialog.models")).toBeVisible();
        await page.keyboard.press("Escape");
      }
    }
    await page.emulateMedia({ reducedMotion: "reduce" });
    await guide.hover();
    await expect.poll(() => guide.evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
    await guide.press("Enter");
    await expect(page.locator(".conversation")).toBeVisible();
    await page.keyboard.press("Escape");
    await page.locator(".orbitToggle").click();
    await expect(guide).toHaveCount(0);
    await page.close();
  }
  expect(network).toEqual([]);
} finally {
  await browser.close();
}
