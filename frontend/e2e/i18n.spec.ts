import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";
import { stubThumbnails } from "./thumbs";

const errors: string[] = [];

test.beforeEach(async ({ page }) => {
  errors.length = 0;
  await stubThumbnails(page);
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
});

test.afterEach(async ({ page }) => {
  expect(errors, "browser console errors").toEqual([]);
  await useLanguage(page, "ru"); // leave the installation default behind
});

test("Russian is the interface language and the page says so", async ({ page }) => {
  await useLanguage(page, "ru");
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  const nav = page.getByRole("complementary", { name: "Главное меню" });
  await expect(nav.getByRole("link", { name: "Обзор фабрики", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Очередь", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Прямо сейчас" })).toBeVisible();
});

test("a fresh browser follows the backend language, not a stale cache", async ({ page, request }) => {
  await useLanguage(page, "ru");
  await page.addInitScript(() => window.localStorage.setItem("aicf.lang", "en"));
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Настройки", level: 1 })).toBeVisible();
  expect((await (await request.get("/api/ui/preferences")).json()).language).toBe("ru");
});

test("language switch persists across reloads", async ({ page, request }) => {
  await useLanguage(page, "ru");
  await page.goto("/settings");
  await page.getByRole("radiogroup", { name: "Язык интерфейса" }).getByLabel("English").check();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await expect.poll(async () => (await (await request.get("/api/ui/preferences")).json()).language).toBe("en");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await page.getByRole("radiogroup", { name: "Interface language" }).getByLabel("Русский").check();
  await expect(page.getByRole("heading", { name: "Настройки", level: 1 })).toBeVisible();
  await expect.poll(async () => (await (await request.get("/api/ui/preferences")).json()).language).toBe("ru");
});

test("source language is content, not interface language", async ({ page, request }) => {
  await useLanguage(page, "ru");
  const pick = async () => {
    const a = await (await request.get("/api/accounts/gaming")).json();
    return { language: a.language, discovery: a.discovery };
  };
  const before = await pick();
  await page.goto("/a/gaming/discovery?view=settings");
  const select = page.getByLabel("Язык источников");
  await expect(select).toHaveValue("en");
  await expect(select.locator("option:checked")).toHaveText("English");
  expect(before.discovery.languages).toEqual(["en"]);
  expect(await pick()).toEqual(before);
});

test("canonical values stay canonical while the UI shows Russian labels", async ({ page, request }) => {
  await useLanguage(page, "ru");
  await page.goto("/a/gaming/discovery?view=settings");
  await expect(page.getByRole("radiogroup", { name: "Режим поиска" }).getByLabel(/Автоматический поиск/)).toBeChecked();
  const raw = JSON.stringify((await (await request.get("/api/accounts/gaming")).json()).discovery);
  expect(raw).toContain("AUTO_DISCOVERY");
  expect(raw).not.toContain("Автоматический");
});

test("discovery is live in Russian, with no placeholder actions left", async ({ page }) => {
  await useLanguage(page, "ru");
  await page.goto("/a/gaming/discovery");
  const tabs = page.getByRole("tablist", { name: "Разделы поиска" });
  await expect(tabs.getByRole("tab", { name: "Результаты" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("region", { name: "Состояние поиска" })).toBeVisible();
  await tabs.getByRole("tab", { name: "Профили" }).click();
  await expect(page).toHaveURL(/view=profiles/);
  await expect(page.getByRole("button", { name: "Новый профиль" })).toBeEnabled();
  for (const name of ["Найти сейчас", "Тестовый запуск", "Запустить автопилот"]) {
    await expect(page.getByRole("button", { name })).toHaveCount(0);
  }
});

// Content that must be on screen before a page is measured, where its width once broke the layout.
const ready: Record<string, string> = {
  "/providers": ".paid-ai code", // the long CLI command in the paid-AI card
};

test.describe("Russian at phone width", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("no horizontal overflow on the main sections", async ({ page }) => {
    await useLanguage(page, "ru");
    // 360 as well as 390: font metrics differ between machines by a few px.
    for (const width of [390, 360]) {
      await page.setViewportSize({ width, height: 844 });
      for (const path of ["/", "/a/gaming/overview", "/a/gaming/discovery", "/a/gaming/discovery?view=profiles", "/a/gaming/discovery?view=settings", "/a/gaming/content", "/a/gaming/branding", "/queue", "/workers", "/providers", "/costs", "/logs", "/security", "/settings"]) {
        await page.goto(path);
        await expect(page.locator("h1").first()).toBeVisible();
        // Measure the rendered page, not its loading skeleton: the header shows before the data does.
        await expect(page.locator("main .skeleton")).toHaveCount(0);
        if (ready[path]) await expect(page.locator(ready[path])).toBeVisible();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${path} at ${width}px`).toBeLessThanOrEqual(0);
      }
    }
  });
});

test.describe("English at phone width", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the AI providers page has no horizontal overflow", async ({ page }) => {
    await useLanguage(page, "en");
    for (const width of [390, 360]) {
      await page.setViewportSize({ width, height: 844 });
      await page.goto("/providers");
      await expect(page.locator("h1").first()).toBeVisible();
      await expect(page.locator("main .skeleton")).toHaveCount(0);
      await expect(page.locator(ready["/providers"])).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `/providers at ${width}px`).toBeLessThanOrEqual(0);
    }
  });
});
