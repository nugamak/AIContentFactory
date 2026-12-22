import { test, expect } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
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

  test(`Local advice refreshes on demand and stays scoped to the task · ${language}`, async ({page}) => {
    await useLanguage(page, language);
    await page.setViewportSize({width:320, height:900});
    let checks = 0;
    await page.route("**/api/providers/daily-check/script", async route => {
      expect(route.request().method()).toBe("POST");
      const busy = ++checks === 2;
      return route.fulfill({ json: { state: "FILES_FOUND", advice: {
        sample: {
          checked_at: "2026-12-22T12:38:46Z", gpu: "Test GPU", total_mib: 6144,
          free_mib: busy ? 612 : 5404, margin_mib: 512, room_mib: busy ? 100 : 4892,
          ram_available_mib: 15000, windows_commit_available_mib: busy ? null : 5476, occupancy: busy ? "BUSY" : "NO_ACTIVE_JOB",
        },
        profiles: [{ id: "factory-local-qwen3", verdict: busy ? "LIMITED" : "UNKNOWN",
          reason: busy ? "OCCUPIED" : "WORKSPACE", threshold_mib: null,
          context_tokens: 2048, quantization: "Q4_K_M", weights_bytes: 4669552000,
          kv_estimate_bytes: 576 * 1024**2, reference_commit_mib: 5910 }],
      } } });
    });
    const ru = language === "ru";
    await page.goto("/providers");
    const panel = page.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"});
    const task = panel.getByRole("combobox");
    const check = panel.getByRole("button", {name:ru ? "Проверить без генерации" : "Check without generation"});
    const status = panel.getByRole("status");
    await task.selectOption("script");
    expect(checks).toBe(0);
    await check.press("Enter");
    await expect(status).toContainText(ru ? "Недостаточно данных" : "Insufficient data");
    for (const value of ["Test GPU","4892 MiB","Q4_K_M","2048","576","5029.2 MiB","llama.cpp","Ollama"]) {
      await expect(status).toContainText(value);
    }
    await expect(status.locator("time")).toHaveAttribute("datetime", "2026-12-22T12:38:46Z");
    await expect(status).toContainText("5476 MiB");
    await expect(status).toContainText("5910 MiB");
    await expect(status).toContainText(ru ? "Освободите память" : "Free some memory");
    expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await check.click();
    await expect(status).not.toContainText("5476 MiB");
    await expect(status).toContainText(ru ? "GPU занята" : "GPU busy");
    await expect(status).toContainText("100 MiB");
    await expect(status).not.toContainText("4892 MiB");
    await task.selectOption("video");
    await expect(status).toBeEmpty();
    expect(checks).toBe(2);
  });
}
