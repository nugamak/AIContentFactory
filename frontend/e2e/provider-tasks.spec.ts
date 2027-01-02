import { test, expect } from "@playwright/test";
import type { ProvidersResponse } from "../src/api/types";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) {
  test(`Providers · offline recovery keeps verified video links on 503 only · ${language}`, async ({page}) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    await page.setViewportSize({width:320, height:900});
    let status = 503;
    const writes: string[] = [];
    await page.route("**/api/**", async route => {
      const req = route.request();
      const path = new URL(req.url()).pathname;
      if (req.method() !== "GET") {
        writes.push(req.method() + " " + path);
        return route.abort();
      }
      if (path === "/api/accounts") return route.fulfill({json:[{id:"fixture-account", slug:"gaming", name:"Gaming", status:"ACTIVE"}]});
      if (path === "/api/providers" && status !== 200) return route.fulfill({status, json:{detail:"PRIVATE_DO_NOT_RENDER"}});
      return route.continue();
    });
    await page.goto("/providers");
    const main = page.locator("main");
    const retry = main.getByRole("button", {name:ru ? "Повторить" : "Try again", exact:true});
    const muse = main.getByRole("link", {name:"Muse · Gaming"});
    const server = main.getByRole("link", {name:(ru ? "Мой сервер" : "My server") + " · Gaming"});
    const tools = main.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"});
    await expect(retry).toBeVisible({timeout:10000});
    await expect(muse).toHaveAttribute("href", "/a/gaming/workflow-studio?view=muse");
    await expect(server).toHaveAttribute("href", "/a/gaming/workflow-studio?view=muse&server=1");
    await expect(tools).toHaveCount(0);
    await expect(main).not.toContainText(/PRIVATE_DO_NOT_RENDER|factory serve|скриптом|startup script/i);
    status = 403;
    await retry.press("Enter");
    await expect(main).toContainText(ru ? "Проверьте права доступа" : "Check your access");
    await expect(main.locator('a[href*="view=muse"]')).toHaveCount(0);
    await expect(main).not.toContainText(/Gaming|PRIVATE_DO_NOT_RENDER/);
    await expect(tools).toHaveCount(0);
    status = 200;
    await retry.press("Enter");
    await expect(tools.getByRole("combobox")).toBeEnabled();
    await expect(muse).toBeVisible();
    await expect(server).toBeVisible();
    expect(writes).toEqual([]);
  });

  test(`Video connections distinguish a denied account list from an empty one · ${language}`, async ({page}) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    let reads = 0;
    let resume!: () => void;
    const waiting = new Promise<void>(resolve => { resume = resolve; });
    await page.route("**/api/accounts", async route => {
      if (++reads === 1) return route.fulfill({status:403, json:{detail:"PRIVATE_DO_NOT_RENDER"}});
      await waiting;
      return route.fulfill({json:[]});
    });
    await page.goto("/providers");
    const region = page.getByRole("region", {name:ru ? "Видеоподключения" : "Video connections"});
    const empty = ru ? "нужен активный аккаунт" : "An active account is required";
    await expect(region.getByRole("alert")).toContainText(ru ? "Проверьте права доступа" : "Check your access");
    await expect(page.locator("main")).not.toContainText(empty);
    await region.getByRole("button").press("Enter");
    await expect(region.getByRole("status")).toContainText(ru ? "Загружаем аккаунты" : "Loading accounts");
    const task = page.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"}).getByRole("combobox");
    await task.focus();
    resume();
    await expect(page.locator("main")).toContainText(empty);
    await expect(task).toBeFocused();
    expect(reads).toBe(2);
  });

  test(`Video connections drop stale links on access loss, then restore only permitted accounts · ${language}`, async ({page}) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    await page.setViewportSize({width:320, height:900});
    await page.clock.install();
    let reads = 0;
    let resume!: () => void;
    const waiting = new Promise<void>(resolve => { resume = resolve; });
    const writes: string[] = [];
    await page.route("**/api/**", async route => {
      const request = route.request();
      if (request.method() !== "GET") {
        writes.push(request.method());
        return route.abort();
      }
      if (new URL(request.url()).pathname !== "/api/accounts") return route.continue();
      const n = ++reads;
      if (n === 2) return route.fulfill({status:403, json:{detail:"PRIVATE_DO_NOT_RENDER"}});
      if (n >= 3) await waiting;
      const name = n === 1 ? "Gaming" : "Food";
      return route.fulfill({json:[{id:name, slug:name.toLowerCase(), name, status:"ACTIVE"}]});
    });
    await page.goto("/providers");
    const main = page.locator("main");
    const task = main.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"}).getByRole("combobox");
    await task.selectOption("BULK_FILTER");
    const label = ru ? "Мой сервер" : "My server";
    await main.getByRole("link", {name:label + " · Gaming"}).focus();
    await page.clock.fastForward(10300);
    const retry = main.getByRole("button", {name:ru ? "Повторить" : "Try again", exact:true});
    await expect(retry).toBeFocused();
    await expect(main).toContainText(ru ? "Проверьте права доступа" : "Check your access");
    await expect(main).not.toContainText(/Gaming|PRIVATE_DO_NOT_RENDER/);
    await page.keyboard.down("Enter");
    await page.keyboard.down("Enter");
    await page.keyboard.up("Enter");
    await expect(retry).toHaveAttribute("aria-disabled", "true");
    await expect.poll(() => reads).toBe(3);
    await expect(main).not.toContainText("Gaming");
    resume();
    await expect(main.getByRole("group", {name:ru ? "Видеоподключения" : "Video connections"})).toBeFocused();
    await expect(main.getByRole("link", {name:label + " · Food"})).toHaveAttribute("href", "/a/food/workflow-studio?view=muse&server=1");
    await expect(main.getByRole("link", {name:"Muse · Food"})).toHaveAttribute("href", "/a/food/workflow-studio?view=muse");
    await expect(main).not.toContainText("Gaming");
    await expect(task).toHaveValue("BULK_FILTER");
    expect(reads).toBe(3);
    expect(writes).toEqual([]);
  });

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

  test(`Tool cards separate key, rate and budget without calling a model · ${language}`, async ({page}) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    await page.setViewportSize({width:320, height:900});
    const providers: ProvidersResponse = await (await page.request.get("/api/providers")).json();
    const role = providers.roles.roles.find(r => r.role === "BULK_FILTER")!;
    const model = providers.roles.models.find(m => m.id === role.model && m.provider === role.provider)!;
    expect(role.provider).toBe(providers.gateway.id);
    const blocked: string[] = [];
    await page.route("**/api/**", route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET") {
        blocked.push(path);
        return route.abort();
      }
      if (path === "/api/providers") return route.fulfill({json:providers});
      return route.continue();
    });
    const panel = page.getByRole("region", {name:ru ? "Подбор по задаче" : "Choose by task"});
    const selected = panel.locator("button[aria-pressed=true]");
    const status = panel.locator(".kd-model-status");
    const check = async (credential: ProvidersResponse["gateway"]["credential"], key: string, cost: string) => {
      providers.gateway.credential = credential;
      await page.goto("/providers");
      await panel.locator("summary").press("Enter");
      await panel.getByRole("combobox").selectOption("BULK_FILTER");
      for (const target of [selected,status]) {
        await expect(target).toContainText(key);
        await expect(target).toContainText(cost);
      }
      expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    };
    const off = ru ? "Платные запросы выключены" : "Paid calls off";
    await check("NONE", ru ? "Нет API-ключа" : "No API key", off);
    await expect(panel).toContainText(ru ? "Без оплаты API" : "without API charges");
    await check("UNAVAILABLE", ru ? "Хранилище ключей недоступно" : "Key store unavailable", off);
    // Only the intercepted view changes. Real settings, credentials and budgets are untouched.
    const {policy,usage} = providers.paid_ai;
    providers.paid_calls_enabled = policy.enabled = true;
    policy.daily_cap.amount_micros = 1000000;
    policy.monthly_cap.amount_micros = 2000000;
    await check("KEYRING", ru ? "Ключ сохранён, доступ не проверен" : "Key saved, access unverified",
      ru ? "Нужен тариф в USD" : "USD rate required");
    model.priced = true;
    model.tariff = {currency:"USD", input:200000, output:300000};
    usage.today.amount_micros = usage.this_month.amount_micros = policy.daily_cap.amount_micros;
    await check("ENVIRONMENT", ru ? "Ключ из окружения" : "Key from environment",
      ru ? "Дневной лимит исчерпан" : "Daily cap reached");
    await panel.getByRole("link", {name:ru ? "К проверке шлюза" : "Go to gateway check"}).press("Enter");
    await expect(page.locator("#provider-gateway")).toBeFocused();
    expect(blocked).toEqual([]);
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
