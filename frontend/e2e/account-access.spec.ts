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
