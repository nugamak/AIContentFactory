import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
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
