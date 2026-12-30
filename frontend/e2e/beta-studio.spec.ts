import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

for (const language of ["en", "ru"] as const) {
  for (const width of [320, 390, 768, 1440]) {
    test(`beta studio controls and key routes at ${width}px in ${language}`, async ({ page }) => {
      test.setTimeout(60_000);
      const t = (en: string, ru: string) => language === "en" ? en : ru;
      const errors: string[] = [];
      page.on("pageerror", error => errors.push(error.message));
      await page.setViewportSize({ width, height: 900 });
      await page.route("**/api/ui/preferences", route => route.fulfill({ json: { language } }));
      const demo = fixtureResponses();
      await page.route("**/api/accounts/gaming/review/inbox", route => route.fulfill({
        json: demo["/api/accounts/gaming/review/inbox"],
      }));
      await page.route("**/api/accounts/gaming/content-items/fixture-clip-0/**", route => {
        const path = new URL(route.request().url()).pathname;
        return path in demo ? route.fulfill({ json: demo[path] }) : route.fallback();
      });

      const fits = async () => {
        await expect(page.locator("main h1")).toBeVisible();
        await expect(page.locator("html")).toHaveAttribute("lang", language);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      };

      await page.goto("/");
      await fits();
      const start = page.getByRole("region", { name: t("Start production", "Начните работу") });
      await expect(start).toContainText(t("Production account", "Рабочий аккаунт"));
      await expect(start.getByRole("link", { name: t("Daily production", "Ежедневные выпуски") })).toHaveAttribute("href", /^\/a\/[^/]+\/daily$/);

      await start.locator('a[href="/accounts"]').press("Enter");
      await expect(page).toHaveURL("/accounts");
      await fits();
      const setup = page.getByText(t("How to add an account", "Как добавить аккаунт"), { exact: true });
      await setup.focus();
      await page.keyboard.press("Enter");
      await expect(page.locator(".studio-setup-guide")).toHaveAttribute("open", "");

      const guide = page.locator("#setup");
      await expect(guide).toContainText("Factory.exe");
      await expect(guide.getByText(/factory\.cmd db seed/)).toBeHidden();
      await page.keyboard.press("Tab");
      const providers = guide.locator('a[href="/providers"]');
      await expect(providers).toBeFocused();
      await providers.press("Enter");
      await expect(page).toHaveURL("/providers");
      const video = page.getByRole("group", { name: t("Video connections", "Видеоподключения") });
      await expect(video).toContainText("MOCK");
      for (const slug of ["food", "gaming"]) {
        const url = "/a/" + slug + "/workflow-studio?view=muse";
        await expect(video.locator(`a[href="${url}"]`)).toBeVisible();
        await expect(video.locator(`a[href="${url}&server=1"]`)).toBeVisible();
      }
      const links = page.getByRole("navigation", { name: t("Connection setup", "Настройка подключения") });
      await expect(links).toBeVisible();
      await fits();
      const local = links.locator('a[href="#provider-local"]');
      expect(await local.evaluate(link => {
        const badge = link.querySelector(".badge")!;
        return badge.getBoundingClientRect().right <= link.getBoundingClientRect().right;
      })).toBe(true);
      await local.focus();
      await page.keyboard.press("Enter");
      await expect(page).toHaveURL(/#provider-local$/);
      await expect(page.locator("#provider-local")).toBeFocused();

      await page.goto("/a/gaming/daily");
      await fits();
      await expect(page.getByLabel(t("Saved schedule", "Сохранённое расписание"))).toBeVisible();
      await expect(page.getByLabel(t("Storyboard version", "Версия раскадровки"), { exact: true })).toBeVisible();

      await page.goto("/a/gaming/review?run=fixture-run&clip=fixture-clip-0");
      await fits();
      await expect(page.locator(".review-player-panel")).toBeVisible();
      expect(errors).toEqual([]);
    });
  }
}
