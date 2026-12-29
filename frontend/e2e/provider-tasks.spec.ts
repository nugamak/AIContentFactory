import { test, expect } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
  test(`Tool cards mirror the selected task without a probe · ${language}`, async ({page}, testInfo) => {
    await useLanguage(page, language);
    const ru = language === "ru";
    const calls: string[] = [];
    await page.route("**/api/providers/**", route => {
      calls.push(route.request().url());
      return route.abort();
    });
    await page.setViewportSize({width: 320, height: 900});
    await page.goto("/providers");
    const panel = page.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"});
    const task = panel.getByRole("combobox");
    const picker = panel.locator("details");
    const selected = picker.locator("button[aria-pressed=true]");
    await expect(selected).toHaveCount(0);
    await picker.locator("summary").press("Enter");
    await expect(selected).toContainText("Piper");
    await selected.press("ArrowRight");
    await expect(task).toHaveValue("script");
    await expect(selected).toBeFocused();
    await selected.press("End");
    await expect(selected).toBeFocused();
    await expect(selected).toBeInViewport({ratio: 0.9});
    await selected.press("Home");
    await expect(task).toHaveValue("voice");
    await task.selectOption("BULK_FILTER");
    await expect(selected).toContainText(ru ? "Проверьте подключение шлюза" : "Check gateway connection");
    await expect(panel).toContainText(ru ? "Платные запросы выключены" : "Paid calls off");
    await expect(selected).toBeInViewport({ratio: 0.9});
    for (const width of [1440,320]) {
      await page.setViewportSize({width, height:900});
      expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
      await expect(selected).toBeInViewport({ratio: 0.9});
      await panel.screenshot({path:testInfo.outputPath(`tools-${language}-${width}.png`)});
    }
    await picker.locator("summary").press("Space");
    await expect(selected).toHaveCount(0);
    await expect(task).toHaveValue("BULK_FILTER");
    expect(calls).toEqual([]);
  });

  test(`Daily tool checks require an explicit action and stay separate from paid routing · ${language}`, async ({page}) => {
    await useLanguage(page, language);
    const ru = language === "ru";
    const calls: string[] = [];
    await page.route("**/api/providers/**", async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      calls.push(path);
      expect(request.method()).toBe("POST");
      expect(request.headers()["x-factory-request"]).toBe("1");
      expect(request.postData()).toBeNull();
      if (path.endsWith("/voice")) return route.fulfill({ json: { voices: {
        "piper-denis-ru/1": "VERIFIED", "piper-joe-en-us/1": "CHANGED",
      } } });
      if (path.endsWith("/video")) return route.fulfill({ json: { state: "UNREACHABLE", free_mb_required: 3584 } });
      if (path.endsWith("/script")) return route.fulfill({ json: { state: "GPU_DISABLED" } });
      return route.fulfill({ status: 503, json: {} });
    });
    await page.goto("/providers");
    const panel = page.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"});
    const task = panel.getByRole("combobox");
    const probe = panel.getByRole("button", {name:ru ? "Проверить без генерации" : "Check without generation"});
    const status = panel.getByRole("status");
    await expect(task).toHaveValue("voice");
    expect(calls).toEqual([]);
    await probe.press("Enter");
    await expect(status).toContainText("SHA-256");
    await expect(status).toContainText(ru ? "Файлы изменились" : "Files changed");
    await task.selectOption("video");
    await expect(status).toBeEmpty();
    await probe.click();
    await expect(status).toContainText("3584 MiB");
    await expect(status).toContainText(ru ? "очередь ComfyUI недоступна" : "Could not read the ComfyUI queue", {ignoreCase:true});
    await task.selectOption("script");
    await probe.click();
    await expect(status).toContainText(ru ? "GPU-воркер выключен" : "GPU worker disabled");
    await task.selectOption("edit");
    await probe.click();
    await expect(status).toContainText(ru ? "Не удалось проверить" : "Check unavailable");
    await task.selectOption("BULK_FILTER");
    await expect(probe).toHaveCount(0);
    await expect(panel).toContainText(ru ? "Подходит по каталогу" : "Catalog match");
    await expect(panel).toContainText(ru ? "Тариф неизвестен" : "Rate unknown");
    await expect(panel).toContainText(ru ? "Лимит за день" : "Daily cap");
    for (const width of [320, 390, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    }
    await panel.getByRole("link",{name:ru ? "Выбрать модель" : "Choose model",exact:true}).press("Enter");
    await expect(page.locator("#role-BULK_FILTER")).toBeFocused();
    expect(calls).toEqual(["voice","video","script","edit"].map(s => "/api/providers/daily-check/" + s));
  });
}
