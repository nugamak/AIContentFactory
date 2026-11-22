import { randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

const copy = {
  en: { field: "YouTube channel ID", add: "Save channel", pick: "Select", chosen: "Selected",
    auth: "Authorization required", account: "Current account" },
  ru: { field: "ID канала YouTube", add: "Сохранить канал", pick: "Выбрать", chosen: "Выбран",
    auth: "Требуется авторизация", account: "Текущий аккаунт" },
} as const;

for (const lang of ["ru", "en"] as const) {
  test(`local YouTube channel selection survives reload and account switching (${lang})`, async ({ page }) => {
    const x = copy[lang];
    const ids = [0, 1].map(() => "UC" + randomBytes(16).toString("base64url"));
    const external: string[] = [];
    await page.route(/^https?:\/\//, async (route) => {
      if (["localhost", "127.0.0.1"].includes(new URL(route.request().url()).hostname)) return route.continue();
      external.push(route.request().url());
      return route.abort();
    });
    await useLanguage(page, lang);
    await page.goto("/a/gaming/platforms");
    const row = (id: string) => page.getByRole("listitem").filter({ hasText: id });
    for (const id of ids) {
      await page.getByLabel(x.field, { exact: true }).fill(id);
      await page.getByRole("button", { name: x.add, exact: true }).click();
      await expect(row(id).getByText(x.auth)).toBeVisible();
    }
    const choice = row(ids[1]).getByRole("button", { name: x.pick + " " + ids[1] });
    await choice.focus();
    await choice.press("Enter");
    await expect(choice).toHaveAttribute("aria-pressed", "true");
    await expect(choice).toBeFocused();
    await expect(row(ids[1]).getByText(x.chosen, { exact: true })).toBeVisible();
    await page.reload();
    await expect(row(ids[1]).getByText(x.chosen, { exact: true })).toBeVisible();
    await expect(row(ids[0]).getByRole("button")).toHaveAttribute("aria-pressed", "false");
    for (const width of [1280, 820, 390, 360]) {
      await page.setViewportSize({ width, height: 900 });
      const field = page.getByLabel(x.field, { exact: true });
      const rect = await field.boundingBox();
      expect(rect).toBeTruthy();
      expect(rect!.x).toBeGreaterThanOrEqual(0);
      expect(rect!.x + rect!.width).toBeLessThanOrEqual(width);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    await page.setViewportSize({ width: 1280, height: 900 });
    const switcher = page.getByRole("combobox", { name: x.account, exact: true });
    const [food] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/api/accounts/food/youtube-channels") && r.request().method() === "GET"),
      switcher.selectOption({ label: "Food" }),
    ]);
    expect(food.ok()).toBe(true);
    expect((await food.json()).channels.map((ch: { channel_id: string }) => ch.channel_id)).not.toContain(ids[1]);
    await expect(page).toHaveURL(/\/a\/food\/platforms$/);
    await expect(page.getByLabel(x.field, { exact: true })).toBeVisible();
    await expect(page.getByText(ids[1], { exact: true })).toHaveCount(0);
    await switcher.selectOption({ label: "Gaming" });
    await expect(row(ids[1]).getByText(x.chosen, { exact: true })).toBeVisible();
    expect(external).toEqual([]);
  });
}
