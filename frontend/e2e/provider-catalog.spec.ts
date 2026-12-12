import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
  test(`gateway key instructions fit the screen and return keyboard focus · ${language}`, async ({ page }) => {
    await useLanguage(page, language);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/providers");
    const name = language === "ru" ? "Добавить API-ключ провайдера" : "Add the provider API key";
    const trigger = page.getByRole("button", { name });
    const panel = page.getByRole("dialog", { name });
    await trigger.press("Enter");
    await expect(panel).toBeVisible();
    for (const width of [390, 320, 768, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      const fits = await panel.evaluate(element => {
        const { left, right } = element.getBoundingClientRect();
        return left >= 0 && right <= document.documentElement.clientWidth && element.scrollWidth <= element.clientWidth;
      });
      expect.soft(fits, `gateway key dialog at ${width}px`).toBe(true);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.keyboard.press("Tab");
    await expect(panel.getByRole("button", { name: language === "ru" ? "Закрыть" : "Dismiss" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(panel).toBeHidden();
    await expect(trigger).toBeFocused();
    await trigger.press("Enter");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(trigger).toBeFocused();
  });

  test(`inspect local and gateway catalogs on demand · ${language}`, async ({ page }) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    const calls: string[] = [];
    await page.route("**/api/providers/*/model-catalog", async route => {
      const request = route.request();
      expect(request.method()).toBe("POST");
      expect(request.headers()["x-factory-request"]).toBe("1");
      calls.push(new URL(request.url()).pathname);
      await route.fulfill({ json: request.url().includes("/ollama/")
        ? { state: "LISTED", models: ["local:small"], total: 1 } : { state: "ACCESS_DENIED" } });
    });
    await page.goto("/providers");
    const local = page.getByRole("button", { name: ru ? "Проверить модели Ollama" : "Check Ollama models" });
    await expect(local).toBeVisible();
    expect(calls).toEqual([]);
    await local.press("Enter");
    await expect(page.getByText(ru ? "Моделей в каталоге: 1." : "Models in catalog: 1.")).toBeVisible();
    await page.locator("summary").filter({hasText: ru ? "Названия моделей" : "Model names"}).click();
    await expect(page.getByText("local:small", {exact:true})).toBeVisible();
    await page.getByRole("button", {name:ru ? "Проверить каталог шлюза" : "Check gateway catalog"}).click();
    await expect(page.getByText(ru ? "Сервис отказал в доступе к каталогу." : "The service denied access to the catalog.")).toBeVisible();
    expect(calls).toEqual(["/api/providers/ollama/model-catalog", "/api/providers/anymodel/model-catalog"]);
  });
}
