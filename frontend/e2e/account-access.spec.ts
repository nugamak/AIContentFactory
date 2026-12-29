import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

for (const language of ["ru", "en"] as const) for (const width of [320, 1440]) {
  test(`Account selectors retain keyboard focus without cached identities after 403 · ${language} · ${width}`, async ({ page }) => {
    const ru = language === "ru";
    const unavailable = ru ? "Список недоступен" : "List unavailable";
    const paused = ru ? "Общая пауза" : "Factory paused";
    await useLanguage(page, language);
    await page.setViewportSize({ width, height: 900 });
    await page.clock.install();
    const writes: string[] = [];
    let reads = 0;
    await page.route("**/api/**", route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET") {
        writes.push(path);
        return route.abort();
      }
      if (path === "/api/accounts" && ++reads % 2 === 0)
        return route.fulfill({ status: 403, json: { detail: "PRIVATE_DO_NOT_RENDER" } });
      if (path === "/api/autopilot/accounts") return route.fulfill({ json: {
        schema: "factory.control/1", paused: true, checked_at: new Date().toISOString(), items: [], next_after: null,
      } });
      return route.continue();
    });

    const original = "/a/food/workspace?tab=projects";
    await page.goto(original);
    const bar = page.locator(".topbar .acct-select");
    const select = bar.locator("select");
    const trigger = page.locator(".kd-switch > button");
    await expect(select).toHaveValue("food");
    await page.evaluate(() => document.fonts.ready);
    await select.focus();
    await page.clock.fastForward(10_300);
    await expect(select).toBeDisabled();
    const alert = page.locator("main").getByRole("alert");
    await expect(alert).toContainText(ru ? "Проверьте права доступа" : "Check your access");
    await expect(alert).not.toContainText("PRIVATE_DO_NOT_RENDER");
    await expect(bar).toBeFocused();
    await expect(bar.locator(".acct-select__avatar")).toHaveCount(0);
    await expect(select).toHaveValue("");
    await expect(select.locator("option")).toHaveText([unavailable]);
    // Measure the selected text itself. A native select can clip inside its own box.
    const fits = await select.evaluate((element: HTMLSelectElement) => {
      const style = getComputedStyle(element);
      const probe = document.createElement("span");
      probe.style.cssText = "position:fixed;visibility:hidden;white-space:pre";
      probe.style.font = style.font;
      probe.style.letterSpacing = style.letterSpacing;
      probe.textContent = element.selectedOptions[0]!.text;
      document.body.append(probe);
      const text = probe.getBoundingClientRect().width;
      probe.remove();
      return text <= element.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    });
    expect(fits).toBe(true);
    await page.clock.fastForward(10_300);
    await expect(select).toBeFocused();
    await expect(select).toHaveValue("food");

    if (width === 320) await page.locator(".topbar__menu").press("Enter");
    await trigger.press("Enter");
    const input = page.locator("#kd-accounts input");
    const footer = page.locator("#kd-accounts footer");
    await expect(footer).toContainText(paused);
    await input.press("ArrowDown");
    await expect(page.locator(".kd-profile a").first()).toBeFocused();
    await page.clock.fastForward(10_300);
    await expect(page.locator(".kd-list")).toHaveText(unavailable);
    await expect(input).toBeFocused();
    await expect(page.locator(".kd-profile")).toHaveCount(0);
    await expect(footer).not.toContainText(paused);
    await expect(trigger).toHaveAttribute("title", new RegExp(unavailable));
    await expect(trigger).not.toHaveAccessibleName(/Food|Gaming|PRIVATE_DO_NOT_RENDER/i);
    await expect(trigger.locator(".glass-sidebar__avatar")).toHaveText("");
    await page.clock.fastForward(10_300);
    await expect(page.locator(".kd-profile a")).toHaveCount(2);
    await expect(input).toBeFocused();
    await expect(trigger).toHaveAccessibleName(/Food/i);
    await expect(page).toHaveURL(original);
    await input.press("Escape");
    await expect(trigger).toBeFocused();
    expect(reads).toBe(5);
    expect(writes).toEqual([]);
  });
}

test("Repeated retries of an account access denial share the in-flight read", async ({ page }) => {
  await useLanguage(page, "en");
  await page.clock.install();
  let reads = 0;
  let resume!: () => void;
  const pending = new Promise<void>(resolve => { resume = resolve; });
  await page.route("**/api/accounts", async route => {
    const n = ++reads;
    if (n === 2) return route.fulfill({ status: 403, json: { detail: "PRIVATE_DO_NOT_RENDER" } });
    if (n >= 3) await pending;
    return route.continue();
  });
  const original = "/a/food/workspace?tab=projects";
  await page.goto(original);
  const select = page.locator(".topbar .acct-select__control");
  await expect(select).toHaveValue("food");
  await page.clock.fastForward(10_300);
  const retry = page.locator("main").getByRole("alert").getByRole("button");
  try {
    await retry.press("Enter");
    await expect.poll(() => reads).toBe(3);
    await retry.press("Enter");
  } finally {
    resume();
  }
  await expect(select).toHaveValue("food");
  await expect(page).toHaveURL(original);
  expect(reads).toBe(3);
});

for (const language of ["ru", "en"] as const) {
  test(`Account scope keeps a denied workflow closed and hides 401 details · ${language}`, async ({ page }) => {
    const ru = language === "ru";
    await useLanguage(page, language);
    await page.setViewportSize({ width: 320, height: 900 });
    const unexpected: string[] = [];
    let reads = 0;
    await page.route("**/api/**", route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET" || path.startsWith("/api/accounts/")) {
        unexpected.push(path);
        return route.abort();
      }
      if (path !== "/api/accounts") return route.continue();
      if (++reads === 1) return route.fulfill({ status: 401, json: { detail: { message: "PRIVATE_DO_NOT_RENDER" } } });
      return route.fulfill({ json: [] });
    });
    const url = "/a/food/workflow-studio?view=muse&server=1";
    await page.goto(url);
    const alert = page.getByRole("alert");
    await expect(alert).toContainText(ru ? "Проверьте права доступа" : "Check your access");
    await expect(page.locator("body")).not.toContainText("PRIVATE_DO_NOT_RENDER");
    await alert.getByRole("button").press("Enter");
    await expect(page.locator('a[href="/accounts"]')).toBeVisible();
    await expect(page).toHaveURL(url);
    expect(reads).toBe(2);
    expect(unexpected).toEqual([]);
  });
}
