import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ viewport: { width: 1440, height: 900 }, serviceWorkers: "block", reducedMotion: "reduce" });

async function accounts(page: Page, language: "ru" | "en", size: number, denied = false) {
  const data = fixtureResponses();
  const profiles = Array.from({ length: size }, (_, i) => {
    const slug = i === 0 ? "food" : i === 1 ? "gaming" : "p" + String(i).padStart(3, "0");
    const name = i === 1 ? "Zeta " + "Длинное название ".repeat(9) + "Studio" : slug;
    return { id: "fixture-" + slug, slug, name, status: "ACTIVE", niche: i % 2 ? "Clips" : "Recipes" };
  });
  data["/api/ui/preferences"] = { language };
  data["/api/accounts"] = profiles;
  data["/api/queue/jobs"] = { jobs: [], pipeline: [] };
  for (const slug of ["food", "gaming"]) {
    const root = "/api/accounts/" + slug;
    data[root + "/creative-library"] = { documents: [{ id: slug + "-only", version: 1, name: slug, kind: "plan" }] };
    data[root + "/social/daily/episodes"] = { episodes: [] };
    data[root + "/review/inbox"] = { runs: [] };
  }

  const problems: string[] = [], cursors: string[] = [];
  const origin = new URL(test.info().project.use.baseURL!).origin;
  page.on("pageerror", error => problems.push(error.message));
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  await page.route("**/*", route => {
    const request = route.request(), url = new URL(request.url());
    const path = url.pathname;
    if (url.origin !== origin || request.method() !== "GET") {
      problems.push(request.method() + " " + path);
      return route.abort();
    }
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/accounts" && denied) return route.fulfill({ status: 403, json: { detail: "Denied" } });
    if (path === "/api/autopilot/accounts") {
      const after = url.searchParams.get("after") ?? "";
      cursors.push(after);
      const start = after ? profiles.findIndex(p => p.slug === after) + 1 : 0;
      const items = profiles.slice(start, start + 20).map(p => ({
        ...p, jobs: p.slug === "food" ? [{job_id:"only-food", stage:"render", state:"QUEUED"}] : [],
        errors: [], slots: [], social_profiles: [], permissions: { read: true, bulk: false, publish: false },
      }));
      return route.fulfill({ json: {
        schema: "factory.control/1", paused: false, checked_at: new Date().toISOString(), items,
        next_after: start + items.length < profiles.length ? items.at(-1)?.slug : null,
      } });
    }
    if (path in data) return route.fulfill({ json: data[path] });
    problems.push(path);
    return route.fulfill({ status: 418, json: { detail: "Unexpected fixture request" } });
  });
  return { problems, cursors, profiles };
}

for (const [width, size, lang] of [
  [320, 10, "ru"], [390, 40, "en"], [1440, 100, "ru"],
  [320, 10, "en"], [390, 40, "ru"], [1440, 100, "en"],
] as const) {
  test("Standard account switcher · " + size + " accounts · " + width + "px · " + lang, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const { problems, cursors, profiles } = await accounts(page, lang, size);
    const original = "/a/food/workspace?tab=projects&doc=food-only&version=6#private";
    await page.goto(original);
    await expect(page.locator('.desk-row[href*="plan=food-only"]')).toBeVisible();
    const menu = page.locator(".topbar__menu"), rail = page.locator("#studio-navigation");
    const toggle = rail.locator(".kd-switch > button");
    if (width < 960) await menu.press("Enter");
    await expect(rail.locator('a[href="/accounts"]')).toBeVisible();
    expect(cursors).toEqual([]);
    await toggle.press("Enter");
    const picker = page.locator("#kd-accounts"), input = picker.locator("input");
    const links = picker.locator(".kd-profile a");
    await expect(input).toBeFocused();
    await expect(links).toHaveCount(size);
    const expected = ["", ...profiles.filter((_, i) => (i + 1) % 20 === 0 && i < size - 1).map(p => p.slug)];
    await expect.poll(() => cursors.slice()).toEqual(expected);
    await expect(links.first()).toContainText(lang === "ru" ? "Рендер · В очереди" : "Render · Queued");
    await input.press("ArrowDown");
    await expect(links.first()).toBeFocused();
    await page.keyboard.press("ArrowUp");
    await expect(input).toBeFocused();
    if (size > 10) await expect.poll(() => picker.locator(".kd-list").evaluate(el => el.scrollHeight > el.clientHeight)).toBe(true);
    await picker.locator("button[aria-pressed]:not(.kd-list *)").press("Space");
    await expect(picker.getByText("Recipes", { exact: true })).toBeVisible();
    await input.fill("missing-profile");
    await expect(links).toHaveCount(0);
    await input.fill("GAMING");
    await expect(links).toHaveCount(1);
    await expect(links).toContainText(profiles[1]!.name);
    await expect(links).not.toContainText(/Queued|В очереди/);
    await expect(links).toHaveAttribute("href", "/a/gaming/workspace?tab=projects");
    const pin = picker.locator(".kd-profile button");
    await pin.press("Space");
    await expect(pin).toHaveAttribute("aria-pressed", "true");
    await input.fill("");
    await expect(links.first()).toHaveAttribute("href", "/a/gaming/workspace?tab=projects");
    await expect(picker).toBeInViewport({ ratio: 0.99 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    expect(cursors).toEqual(expected);
    await input.press("Escape");
    await expect(toggle).toBeFocused();
    if (width < 960) {
      await page.keyboard.press("Escape");
      await expect(menu).toBeFocused();
      await menu.press("Enter");
    } else await rail.locator(".glass-sidebar__expand").press("Enter");
    await toggle.press("Enter");
    await expect(input).toBeFocused();
    await links.first().press("Enter");
    await expect(page).toHaveURL("/a/gaming/workspace?tab=projects");
    await expect(page.locator('.desk-row[href*="plan=gaming-only"]')).toBeVisible();
    await expect(page.locator('a[href*="food-only"]')).toHaveCount(0);
    await expect(picker).toBeHidden();
    await page.goBack();
    await expect(page).toHaveURL(original);
    await expect(page.locator('.desk-row[href*="plan=food-only"]')).toBeVisible();
    await page.locator(".acct-select__control").selectOption("gaming");
    await expect(page).toHaveURL("/a/gaming/workspace?tab=projects");
    expect(problems).toEqual([]);
  });
}

test("Review switches without the previous account's record or master", async ({ page }) => {
  const { problems } = await accounts(page, "en", 2);
  const original = "/a/food/review?run=one&clip=two&exportEdit=three&exportMaster=four#private";
  await page.goto(original);
  const trigger = page.locator(".kd-switch > button");
  await trigger.press("Enter");
  const current = page.locator('.kd-profile a[aria-current="true"]');
  await expect(current).toHaveAttribute("href", original);
  await current.press("Enter");
  await expect(trigger).toBeFocused();
  await expect(trigger.locator(".glass-sidebar__account-copy")).toBeVisible();
  await expect(page).toHaveURL(original);
  await trigger.press("Enter");
  await page.locator("#kd-accounts input").fill("gaming");
  const link = page.locator(".kd-profile a");
  await expect(link).toHaveAttribute("href", "/a/gaming/review");
  await link.press("Enter");
  await expect(page).toHaveURL("/a/gaming/review");
  await expect(page.locator("main")).toBeFocused();
  expect(problems).toEqual([]);
});

for (const denied of [false, true]) {
  test("No selectable profiles on " + (denied ? "account lookup failure" : "empty account list"), async ({ page }) => {
    const { problems, cursors } = await accounts(page, "en", 0, denied);
    await page.goto("/queue");
    await expect(page.locator('#studio-navigation a[href="/accounts"]')).toBeVisible();
    await page.locator(".kd-switch > button").press("Enter");
    await expect(page.locator(".kd-profile")).toHaveCount(0);
    await expect(page.locator(".kd-list")).toHaveText(denied ? /unavailable|failed/i : /no |empty/i);
    expect(cursors).toEqual([]);
    await expect(page.locator(".topbar .acct-select__control")).toBeDisabled();
    if (!denied) {
      await page.locator('#kd-accounts a[href="/accounts#setup"]').press("Enter");
      await expect(page).toHaveURL("/accounts#setup");
      await expect(page.locator("#setup[open] > summary")).toBeFocused();
      await expect(page.locator("#setup")).toContainText("Factory.exe");
      await expect(page.locator('#setup a[href="/providers"]')).toHaveCount(0);
      await expect(page.getByText(/factory\.cmd db seed/)).toBeHidden();
      await page.locator("#setup details summary").press("Enter");
      await expect(page.getByText(/factory\.cmd db seed/)).toBeVisible();
    }
    expect(problems).toEqual([]);
  });
}

test("A failed stage lookup leaves account search and keyboard switching available", async ({ page }) => {
  const { problems } = await accounts(page, "en", 2);
  await page.route("**/api/autopilot/accounts**", route => route.fulfill({ status: 503, json: {} }));
  await page.goto("/a/gaming/workspace?tab=projects&preset=short#private");
  await page.locator(".kd-switch > button").press("Space");
  await expect(page.locator("#kd-accounts footer")).toContainText("Stages unavailable");
  const input = page.locator("#kd-accounts input");
  await input.fill("Food");
  await input.press("Enter");
  await expect(page).toHaveURL("/a/food/workspace?tab=projects");
  await expect(page.locator('.desk-row[href*="plan=food-only"]')).toBeVisible();
  expect(problems).toEqual([]);
});

test("The full-screen graph carries only its view between seeded accounts", async ({ page }) => {
  const path = "/a/gaming/workflow-studio?view=board&doc=private&job=old&entry=one&version=5&sha256=old#private";
  await page.goto(path);
  const selector = page.locator(".wf-profile select").first();
  await expect(selector).toHaveValue("gaming");
  await selector.selectOption("food");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=board");
  await expect(selector).toHaveValue("food");
  await page.goBack();
  await expect(page).toHaveURL(path);
  await expect(selector).toHaveValue("gaming");
});

test("Landscape picker stays reachable and drops a pending snapshot on close", async ({ page }) => {
  await page.setViewportSize({ width: 740, height: 360 });
  const { problems } = await accounts(page, "ru", 40);
  let release!: () => void;
  const waiting = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/autopilot/accounts**", async route => {
    await waiting;
    await route.abort().catch(() => {});
  });
  await page.goto("/a/food/workspace?tab=projects");
  await page.locator(".topbar__menu").press("Enter");
  const started = page.waitForRequest("**/api/autopilot/accounts**");
  const trigger = page.locator(".kd-switch > button");
  await trigger.press("Enter");
  const request = await started;
  try {
    const picker = page.locator("#kd-accounts");
    await expect(picker).toBeInViewport({ ratio: 0.99 });
    await expect(picker.locator("footer")).toBeInViewport({ ratio: 0.99 });
    const input = picker.locator("input");
    await input.fill("p039");
    await input.press("ArrowDown");
    await expect(picker.locator(".kd-profile a")).toBeFocused();
    await expect(picker.locator(".kd-profile a")).toBeInViewport();
    const cancelled = page.waitForEvent("requestfailed", { predicate: r => r === request, timeout: 5000 });
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
    await cancelled;
  } finally {
    release();
  }
  expect(problems).toEqual([]);
});

test("An account refresh denial disables both selectors until recovery", async ({ page }) => {
  await page.clock.install();
  const { problems } = await accounts(page, "en", 2);
  await page.goto("/a/food/workspace?tab=projects");
  const select = page.locator(".acct-select__control");
  await expect(select).toHaveValue("food");
  await page.route("**/api/accounts", route => route.fulfill({ status: 403, json: { detail: "Denied" } }), { times: 1 });
  await page.clock.fastForward(10_500);
  await expect(select).toBeDisabled();
  await expect(select.locator('option[value="gaming"]')).toHaveCount(0);
  await page.locator(".kd-switch > button").press("Enter");
  await expect(page.locator(".kd-list")).toHaveText("List unavailable");
  await page.clock.fastForward(10_500);
  await expect(select).toBeEnabled();
  await expect(select).toHaveValue("food");
  await expect(page.locator(".kd-profile")).toHaveCount(2);
  expect(problems).toEqual([]);
});
