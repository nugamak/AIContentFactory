import { chromium, expect } from "@playwright/test";
import assert from "node:assert/strict";
const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined, headless: true });
const url = new URL("./out/Team-Studio.html", import.meta.url).href;
try {
  const p = await browser.newPage({ reducedMotion: "reduce", serviceWorkers: "block" });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.route("**/*", (route) => {
    const protocol = new URL(route.request().url()).protocol;
    if (["blob:", "file:", "data:"].includes(protocol)) return route.continue();
    errors.push(protocol);
    return route.abort();
  });
  const ai = p.locator(".top .copilotKey"),
    panel = p.locator("dialog"),
    area = panel.locator("textarea");
  const home = p.locator(".launchpad textarea");
  const close = () => p.keyboard.press("Escape");
  const check = async () => {
    expect(
      await p.evaluate(() =>
        Array.from(document.querySelectorAll("html,.scroll,.composer,dialog .body"))
          .filter((e) => e.clientWidth > 0 && e.scrollWidth - e.clientWidth > 1)
          .map((e) => [e.className, e.scrollWidth - e.clientWidth]),
      ),
    ).toEqual([]);
  };
  await p.goto(url);
  const buffer = await p.screenshot({ clip: { x: 0, y: 0, width: 16, height: 16 } });
  for (const lang of ["en", "ru"])
    for (const width of [1440, 1024, 390, 320]) {
      console.log(lang, width);
      await p.setViewportSize({ width, height: width > 1100 ? 900 : width > 500 ? 768 : 812 });
      await p.evaluate((lang) => {
        localStorage.clear();
        localStorage.setItem("lab.language", lang);
      }, lang);
      await p.reload();
      await expect(home).toBeVisible();
      await expect(p.locator(".production")).toHaveCount(0);
      await check();
      await home.fill("Paper boat");
      await ai.press("Enter");
      await expect(area).toHaveValue("Paper boat");
      await expect(area).toBeFocused();
      expect(
        await panel
          .locator("[data-send] span")
          .evaluate((e) => e.getClientRects().length <= 1 && e.clientHeight < 30),
      ).toBe(true);
      await p.keyboard.press("Tab");
      expect(
        await p.evaluate(() => {
          const e = document.activeElement;
          return e.matches(":focus-visible") && getComputedStyle(e).outlineStyle !== "none";
        }),
      ).toBe(true);
      const file = panel.locator("input[type=file]");
      const image = { name: "private-preview-item.png", mimeType: "image/png", buffer };
      await file.setInputFiles({ ...image, buffer: Buffer.from("bad") });
      await expect(panel.locator(".composer [role=status]")).toContainText(
        lang === "en" ? "match" : "совпадает",
      );
      await expect(area).toHaveValue("Paper boat");
      await file.setInputFiles(image);
      await expect.poll(() => panel.locator("img").evaluateAll((els) => els[0]?.naturalWidth)).toBe(16);
      await area.press("Escape");
      await expect(panel.locator("img")).toHaveCount(0);
      await file.setInputFiles({
        name: "notes.pdf",
        mimeType: "application/pdf",
        buffer: Buffer.from("%PDF-1.0"),
      });
      await expect(panel.locator(".localFiles")).toContainText(lang === "en" ? "details" : "сведения");
      await expect(panel.locator("iframe,embed,object")).toHaveCount(0);
      await panel.locator(".options").click();
      await expect(panel.locator("[data-model] option")).toHaveCount(1);
      await expect(panel.locator(".composeTools option:disabled")).toHaveCount(2);
      await check();
      await area.press("Escape");
      await close();
      await close();
      await expect(ai).toBeFocused();
      await expect(home).toHaveValue("Paper boat");
      expect(await p.evaluate(() => JSON.stringify(localStorage))).not.toContain("private-preview-item");
      p.once("dialog", (d) => d.dismiss());
      await p.locator(".top .account select").selectOption("food");
      await expect(p.locator(".top .account select")).toHaveValue("gaming");
      await ai.press("Enter");
      await area.fill("Publish now");
      await area.press("Enter");
      await expect(panel.locator("[data-confirm]")).toHaveCount(0);
      await panel.locator("[data-revise]").click();
      await expect(area).toHaveValue("Publish now");
      await panel.locator(".options").click();
      p.once("dialog", (d) => d.accept());
      await panel.locator("[data-owner]").selectOption("food");
      await expect(p.locator(".top .account select")).toHaveValue("food");
      await ai.press("Enter");
      await expect(area).toHaveValue("");
      await expect(panel.locator(".localFiles")).toHaveCount(0);
      await panel.locator(".composeTools select").selectOption("workflow");
      await area.fill("Product demo");
      await area.press("Enter");
      await panel.locator("[data-validate]").click();
      await panel.locator("[data-confirm]").click();
      await expect(p.locator(".topic")).toContainText("Product demo");
      await check();
    }
  await ai.press("Enter");
  await area.fill("Add Blender");
  await area.press("Enter");
  await panel.locator("[data-validate]").click();
  await p.evaluate(() => {
    const set = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      if (k.startsWith("acf.team.")) throw new Error("Quota exceeded");
      set.call(this, k, v);
    };
  });
  await panel.locator("[data-confirm]").click();
  await expect(panel.locator(".conversation [role=alert]")).toBeVisible();
  await panel.locator("[data-revise]").click();
  await expect(area).toHaveValue("Add Blender");
  assert.deepEqual(errors, []);
  console.log("Composer passed", browser.version());
} finally {
  await browser.close();
}
