import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";
import type { ReviewRun } from "../src/review/types";

// Shell regression fixtures only: no Factory server, media, workers or providers.
test.use({ viewport: { width: 1440, height: 900 }, serviceWorkers: "block" });

const reviewUrl = "/a/gaming/review?run=studio-empty";
const accountPaths = ["overview", "workspace", "daily", "autopilot", "discovery", "creative-library", "avatar", "review", "content", "social", "branding"];
const factoryPaths = ["/", "/queue", "/providers", "/connections", "/workers", "/costs", "/logs", "/security"];
const dockPaths = ["/accounts", "/settings"];
const expectedPaths = [...factoryPaths, ...dockPaths];
const scopedPaths = (slug: string) => accountPaths.map(path => `/a/${slug}/${path}`);

async function shellFixture(page: Page, language: "en" | "ru" = "en") {
  const data = fixtureResponses();
  const runs: ReviewRun[] = ["studio-empty", "studio-second"].map(id => ({
    id, title: `FIXTURE ${id}`, state: "COMPLETED", finished_at: "2026-11-13T00:00:00Z",
    counts: { items: 0, reviewable: 0, new: 0, approved: 0, rejected: 0 }, items: [],
  }));
  data["/api/ui/preferences"] = { language };
  data["/api/accounts"] = [
    { id: "studio-gaming", slug: "gaming", name: "FIXTURE Gaming", status: "ACTIVE" },
    { id: "studio-food", slug: "food", name: "FIXTURE Food", status: "ACTIVE" },
  ];
  data["/api/accounts/gaming/review/inbox"] = { runs };
  data["/api/accounts/food/review/inbox"] = { runs };
  data["/api/queue/jobs"] = { jobs: [], pipeline: [] };
  for (const slug of ["gaming", "food"]) {
    const first = slug === "gaming";
    data["/api/accounts/" + slug + "/social/autopilot"] = {
      active: true, timezone: "UTC",
      session: { workers: ["CPU", "NET"], paused: false, cycle: false, discovery: true, simulation: false },
      searches: first ? [{ name: "Original Gaming", time: "07:15" }] : [],
      daily: { enabled: true, automatic: true, time: "08:00", timezone: "UTC", plan_version: first ? 2 : 1, next: null },
      review: first ? { count: 1, run: "studio-second", item: "clip99" } : { count: 0, run: null, item: null },
      social: { destinations: 4, waiting: 0, next: null, confirmed: first ? 4 : 0 },
      attention: first ? [{ id: "job99", state: "PUBLISH_STATUS_UNKNOWN", stage: "s3.mock" }] : [],
    };
  }
  const audit = { mutations: [] as string[], unexpected: [] as string[], errors: [] as string[] };
  page.on("pageerror", error => audit.errors.push(error.message));
  await page.addInitScript(lang => {
    localStorage.setItem("aicf.lang", lang);
    localStorage.setItem("aicf.upcoming", "0");
  }, language);
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== new URL(test.info().project.use.baseURL!).origin) {
      audit.unexpected.push("Non-fixture origin");
      return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (request.method() !== "GET") {
      audit.mutations.push(request.method() + " " + url.pathname);
      return route.fulfill({ status: 418, json: { detail: "Unexpected fixture mutation" } });
    }
    if (url.pathname in data) return route.fulfill({ json: data[url.pathname] });
    audit.unexpected.push(request.method() + " " + url.pathname);
    return route.fulfill({ status: 418, json: { detail: "Unexpected fixture request" } });
  });
  return audit;
}

function readOnly(audit: Awaited<ReturnType<typeof shellFixture>>) {
  expect(audit.mutations).toEqual([]);
  expect(audit.unexpected).toEqual([]);
  expect(audit.errors).toEqual([]);
}

test("FIXTURE autopilot keeps exact links inside the selected account and never submits", async ({ page }) => {
  const audit = await shellFixture(page, "ru");
  await page.goto(reviewUrl);
  await page.locator('.account-head a[href="/a/gaming/autopilot"]').click();
  await expect(page.getByText("07:15 · Original Gaming")).toBeVisible();
  await expect(page.getByText("Локальные квитанции · 4")).toBeVisible();
  await expect(page.getByRole("link", { name: "Открыть последний клип" })).toHaveAttribute(
    "href", "/a/gaming/review?run=studio-second&clip=clip99");
  await expect(page.getByRole("link", { name: "Детали задания" })).toHaveAttribute(
    "href", "/queue?account=gaming&job=job99");
  await page.getByRole("combobox", { name: "Текущий аккаунт", exact: true }).selectOption("food");
  await expect(page).toHaveURL(/\/a\/food\/autopilot$/);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByText("Локальные квитанции · 0")).toBeVisible();
  await expect(page.getByText("07:15 · Original Gaming")).toHaveCount(0);
  await expect(page.locator('a[href*="clip99"],a[href*="job99"]')).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  readOnly(audit);
});

for (const language of ["en", "ru"] as const) {
  test(`FIXTURE studio preserves account/factory routes and labels (${language})`, async ({ page }) => {
    const audit = await shellFixture(page, language);
    await page.goto(reviewUrl);
    const nav = page.locator("#studio-navigation");
    await expect(nav.getByRole("link")).toHaveCount(expectedPaths.length);
    expect(await nav.getByRole("link").evaluateAll(nodes => nodes.map(node => node.getAttribute("href")))).toEqual(expectedPaths);
    const tools = page.locator(".account-head nav");
    await expect(nav.locator('[aria-current="page"]')).toHaveCount(0);
    await expect(tools.getByRole("link")).toHaveCount(accountPaths.length);
    const paths = () => tools.getByRole("link").evaluateAll(nodes => nodes.map(node => node.getAttribute("href")));
    expect(await paths()).toEqual(scopedPaths("gaming"));
    await expect(tools.locator('[aria-current="page"]')).toHaveAttribute("href", "/a/gaming/review");
    await nav.getByRole("button", { name: language === "en" ? "Expand sidebar" : "Развернуть боковую панель" }).click();
    const groups = nav.locator(".sidebar__group-label");
    await expect(groups).toHaveText(language === "en" ? ["Whole factory"] : ["Вся фабрика"]);
    await expect(groups.first()).toBeVisible();
    await expect(tools).toHaveAccessibleName(language === "en" ? "This account" : "Текущий аккаунт");
    await expect(tools.getByRole("link", { name: language === "en" ? "Review studio" : "Студия клипов", exact: true })).toBeVisible();
    await expect(nav.locator(".is-soon")).toHaveCount(0);

    const account = page.getByRole("combobox", { name: language === "en" ? "Current account" : "Текущий аккаунт", exact: true });
    await account.selectOption("food");
    await expect(page).toHaveURL(/\/a\/food\/review$/);
    // History can update before React commits the new account rail.
    // AppShell focuses main after the route has rendered.
    await expect(page.locator("main")).toBeFocused();
    expect(await paths()).toEqual(scopedPaths("food"));
    await expect(account).toHaveValue("food");
    await expect(tools.locator('[aria-current="page"]')).toHaveAttribute("href", "/a/food/review");
    readOnly(audit);
  });
}

for (const [language, stopped] of [["ru", false], ["en", false], ["ru", true], ["en", true]] as const) {
  test(`FIXTURE header keeps queue, status and resource controls separate (${language}, stopped=${stopped})`, async ({ page }) => {
    const audit = await shellFixture(page, language);
    const status = fixtureResponses()["/api/system/status"] as object;
    await page.route("**/api/system/status", route => route.fulfill({ json: {
      ...status, overall: stopped ? "STOPPED" : "RUNNING",
      kill_switch: { engaged: stopped, reason: null, cancel_active: false },
      jobs: { active: stopped ? 0 : 21, waiting: 4000, by_state: {} },
    } }));
    await page.route("**/api/system/telemetry", route => route.fulfill({ json: {
      cpu: { available: true, percent: 99, cores: 12 },
      ram: { available: true, used_gb: 18.4, total_gb: 32, percent: 58 },
      gpu: { available: true, name: "Test", used_mb: 3072, total_mb: 6144, utilization_pct: 95 },
      disk: { available: true, total_gb: 512, free_gb: 201, warning_gb: 10 },
    } }));
    await page.goto(reviewUrl);
    const bar = page.locator(".topbar");
    await expect(page.locator("html")).toHaveAttribute("lang", language);
    await expect(bar.locator(stopped ? ":scope > .btn--primary" : ".stop-btn")).toBeVisible();
    await expect(bar.locator(".jobs-pill")).toBeVisible();
    await expect(bar.locator(".rail__value").first()).toHaveText("99%");
    await page.evaluate(() => document.fonts.ready);
    for (const width of [320, 360, 390, 521, 575, 576, 640, 641, 820, 1101, 1200, 1241, 1280, 1361, 1366, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      const collisions = await bar.evaluate(header => {
        const limits = header.getBoundingClientRect();
        const controls = Array.from(header.querySelectorAll(
          ":scope > button, .acct-select, .topbar__status .badge, .jobs-pill, :scope > .rail, .popover > button"
        )).map(item => item.getBoundingClientRect()).filter(rect => rect.width);
        return controls.filter((box, i) => box.left < limits.left || box.right > limits.right ||
          box.top < limits.top || box.bottom > limits.bottom ||
          controls.slice(i + 1).some(b => box.right > b.left && b.right > box.left && box.top < b.bottom && b.top < box.bottom)
        ).length;
      });
      expect(collisions, `header at ${width}px`).toBe(0);
    }
    await page.setViewportSize({ width: 320, height: 640 });
    const button = bar.locator(".rail-compact > button");
    await button.press("Enter");
    const panel = bar.getByRole("dialog");
    await expect(panel).toBeVisible();
    await expect(panel.locator(".rail__value")).toHaveCount(5);
    await expect.poll(() => panel.evaluate(el => el.getBoundingClientRect().left)).toBeGreaterThanOrEqual(0);
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();

    const account = bar.locator("select.acct-select__control");
    await expect(account).toHaveValue("gaming");
    await account.press("ArrowDown");
    await expect(page).toHaveURL(/\/a\/food\/review$/);
    // The router can update history before React commits the controlled select and moves focus.
    await expect(account).toHaveValue("food");
    await expect(page.locator("main")).toBeFocused();
    await account.press("ArrowUp");
    await expect(page).toHaveURL(/\/a\/gaming\/review$/);

    await expect(account).toHaveValue("gaming");
    await expect(page.locator("main")).toBeFocused();

    // A native select can clip its value even when its outer box fits the grid.
    await page.goto("/queue");
    await expect(account.locator("option:checked")).toHaveText(language === "ru" ? "Все аккаунты" : "All accounts");
    await page.evaluate(() => document.fonts.ready);
    const fits = await account.evaluate((el: HTMLSelectElement) => {
      const style = getComputedStyle(el);
      const text = document.createElement("span");
      text.style.cssText = "position:fixed;visibility:hidden;white-space:pre";
      text.style.font = style.font;
      text.style.letterSpacing = style.letterSpacing;
      text.textContent = el.selectedOptions[0]!.text;
      document.body.append(text);
      const width = text.getBoundingClientRect().width;
      text.remove();
      return width <= el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    });
    expect(fits, "Full account label at 320px").toBe(true);
    await bar.locator(".topbar__menu").press("Tab");
    await expect(account).toBeFocused();
    await account.press("Tab");
    await expect(button).toBeFocused();
    readOnly(audit);
  });
}

test("FIXTURE mobile drawer contains keyboard focus and restores it on dismissal", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  const nav = page.locator("#studio-navigation");
  const menu = page.locator(".topbar__menu");
  const close = page.getByRole("button", { name: "Close navigation", exact: true });
  await expect(nav).toBeHidden();
  await expect(nav.getByRole("link")).toHaveCount(0);
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await expect(menu).toHaveAttribute("aria-controls", "studio-navigation");
  await page.getByRole("link", { name: "Skip to content" }).focus();
  await page.keyboard.press("Tab");
  await expect(menu).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(menu).toHaveAttribute("aria-expanded", "true");
  await expect(nav.getByRole("link")).toHaveCount(expectedPaths.length);
  await expect(close).toBeFocused();
  await expect(page.locator(".shell__main")).toHaveAttribute("inert", "");
  await page.keyboard.press("Shift+Tab");
  await expect(nav.locator('a[href="/settings"]')).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(close).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
  await expect(menu).toBeFocused();
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");

  await menu.click();
  await close.click();
  await expect(menu).toBeFocused();
  await menu.click();
  await page.locator(".scrim").click({ position: { x: 380, y: 400 } });
  await expect(menu).toBeFocused();
  await expect(nav).toBeHidden();

  await menu.click();
  await nav.locator('a[href="/queue"]').click();
  await expect(page).toHaveURL(/\/queue$/);
  await expect(page.locator("main")).toBeFocused();
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await expect(nav).toBeHidden();
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
  readOnly(audit);
});

test("FIXTURE open drawer releases background and focus when resized to desktop", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  await expect(page.getByRole("button", { name: "Close navigation", exact: true })).toBeFocused();
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(page.locator(".scrim")).toHaveCount(0);
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
  await expect(page.locator("main")).toBeFocused();
  await expect(page.locator("#studio-navigation").getByRole("link")).toHaveCount(expectedPaths.length);
  await expect(page.locator(".topbar__menu")).toBeHidden();
  await page.locator('#studio-navigation a[href="/settings"]').focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("combobox", { name: "Current account", exact: true })).toBeFocused();
  await page.locator('#studio-navigation a[href="/settings"]').focus();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator("#studio-navigation")).toBeHidden();
  await expect(page.locator(".topbar__menu")).toBeFocused();
  readOnly(audit);
});

test("FIXTURE desktop sidebar keyboard focus survives repeated breakpoints without announcements", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  const announcement = page.locator("[data-run-announcement]");
  await expect(announcement).toContainText("FIXTURE studio-empty");
  await announcement.evaluate(node => {
    node.setAttribute("data-focus-fixture", "same-node");
    node.setAttribute("data-focus-mutations", "0");
    new MutationObserver(records => {
      node.setAttribute("data-focus-mutations", String(Number(node.getAttribute("data-focus-mutations")) + records.length));
    }).observe(node, { childList: true, characterData: true, subtree: true });
  });
  const menu = page.locator(".topbar__menu");
  const settings = page.locator('#studio-navigation a[href="/settings"]');
  for (const width of [390, 820, 360, 960]) {
    // Arrive in the desktop navigation by keyboard, not just locator.focus().
    await page.getByRole("combobox", { name: "Current account", exact: true }).focus();
    await page.keyboard.press("Shift+Tab");
    await expect(settings).toBeFocused();
    await page.setViewportSize({ width, height: 844 });
    await expect(menu).toBeFocused();
    await expect(menu).toHaveAttribute("aria-expanded", "false");
    await expect(page.locator("#studio-navigation")).toBeHidden();
    await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
    await page.keyboard.press("Enter");
    await expect(menu).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByRole("button", { name: "Close navigation", exact: true })).toBeFocused();
    await expect(page.locator("#studio-navigation").getByRole("link")).toHaveCount(expectedPaths.length);
    await page.keyboard.press("Shift+Tab");
    await expect(settings).toBeFocused();
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(page.locator("main")).toBeFocused();
    await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
    await expect(page.locator(".scrim")).toHaveCount(0);
    await expect(menu).toHaveAttribute("aria-expanded", "false");
    await expect(announcement).toHaveAttribute("data-focus-fixture", "same-node");
    await expect(announcement).toHaveAttribute("data-focus-mutations", "0");
    expect(await announcement.evaluate(node => node.closest("main, [inert]") === null)).toBe(true);
    await expect(page).toHaveURL(/\/a\/gaming\/review\?run=studio-empty$/);
    await expect(page.getByLabel("Source run", { exact: true })).toHaveValue("studio-empty");
  }
  await settings.focus();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(menu).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("restored-menu-focus-390.png") });
  readOnly(audit);
});

test("FIXTURE resize never takes editor focus or changes its draft account run and live region", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const audit = await shellFixture(page);
  const original = fixtureResponses();
  await page.route("**/api/accounts/gaming/review/inbox", route =>
    route.fulfill({ json: original["/api/accounts/gaming/review/inbox"] }));
  await page.goto("/a/gaming/review?run=fixture-run");
  const first = page.getByLabel("First word", { exact: true });
  await expect(first).toHaveValue("0");
  await first.selectOption("1");
  await expect(page.getByRole("button", { name: "Save new version", exact: true })).toBeEnabled();
  const search = page.getByRole("searchbox", { name: "Find a word", exact: true });
  await search.fill("fixture-word-2");
  const announcement = page.locator("[data-run-announcement]");
  // Populated Review does not emit a run-result announcement.
  await expect(announcement).toBeEmpty();
  const announcementText = await announcement.textContent();
  await announcement.evaluate(node => node.setAttribute("data-focus-fixture", "same-editor-node"));
  const draft = await page.evaluate(() => JSON.stringify(Object.entries(sessionStorage).sort()));
  const storedDraft = await page.evaluate(() => sessionStorage.getItem("aicf.review-draft:gaming:fixture-clip-0"));
  expect(JSON.parse(storedDraft ?? "null")).toMatchObject({ first: 1, last: 9 });
  for (const control of [first, search, page.getByRole("combobox", { name: "Current account", exact: true })]) {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.locator('#studio-navigation a[href="/settings"]').focus();
    await control.focus(); // clear any previous sidebar ownership
    await expect(control).toBeFocused();
    for (const width of [390, 820, 360, 1280]) {
      await page.setViewportSize({ width, height: 844 });
      await expect(control).toBeFocused();
      await expect(control).toBeVisible();
      await expect(first).toHaveValue("1");
      await expect(search).toHaveValue("fixture-word-2");
      await expect(page.getByRole("combobox", { name: "Current account", exact: true })).toHaveValue("gaming");
      await expect(page.getByLabel("Source run", { exact: true })).toHaveValue("fixture-run");
      await expect(page).toHaveURL(/\/a\/gaming\/review\?run=fixture-run$/);
      expect(await page.evaluate(() => JSON.stringify(Object.entries(sessionStorage).sort()))).toBe(draft);
      await expect(announcement).toHaveAttribute("data-focus-fixture", "same-editor-node");
      await expect(announcement).toHaveAttribute("role", "status");
      await expect(announcement).toHaveAttribute("aria-live", "polite");
      await expect(announcement).toHaveAttribute("aria-atomic", "true");
      await expect(announcement).toHaveText(announcementText!);
      await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
      await expect(page.locator(".topbar__menu")).toHaveAttribute("aria-expanded", "false");
      await expect(page.locator(".review-approval-guidance")).toContainText("unsaved");
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await search.focus();
  await page.screenshot({ path: testInfo.outputPath("preserved-editor-draft-focus-390.png"), fullPage: true });
  readOnly(audit);
});

test("FIXTURE deliberately blurred desktop navigation does not restore stale focus on resize", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  const settings = page.locator('#studio-navigation a[href="/settings"]');
  await settings.focus();
  await expect(settings).toBeFocused();
  await settings.evaluate(node => (node as HTMLElement).blur());
  await expect(page.locator("body")).toBeFocused();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".topbar__menu")).toBeVisible();
  await expect(page.locator("body")).toBeFocused();
  readOnly(audit);
});

test("FIXTURE browser Back and Forward close the drawer and focus main after inert is removed", async ({ page }) => {
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  await page.locator('#studio-navigation a[href="/queue"]').click();
  await expect(page).toHaveURL(/\/queue$/);
  await page.setViewportSize({ width: 390, height: 844 });
  const menu = page.locator(".topbar__menu");
  await menu.click();
  await expect(page.locator(".shell__main")).toHaveAttribute("inert", "");
  await page.goBack();
  await expect(page).toHaveURL(/\/a\/gaming\/review\?run=studio-empty$/);
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
  await expect(page.locator("#studio-navigation")).toBeHidden();
  await expect(page.locator("main")).toBeFocused();
  await menu.click();
  await expect(page.locator(".shell__main")).toHaveAttribute("inert", "");
  await page.goForward();
  await expect(page).toHaveURL(/\/queue$/);
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
  await expect(page.locator("#studio-navigation")).toBeHidden();
  await expect(page.locator("main")).toBeFocused();
  readOnly(audit);
});

test("FIXTURE announcer DOM survives drawer and SPA transitions; query selection retains focus", async ({ page }) => {
  const audit = await shellFixture(page);
  await page.goto(reviewUrl);
  const announcement = page.locator("[data-run-announcement]");
  await expect(announcement).toContainText("FIXTURE studio-empty");
  await announcement.evaluate(node => node.setAttribute("data-fixture-same-node", "original"));
  await expect(announcement).toHaveAttribute("role", "status");
  await expect(announcement).toHaveAttribute("aria-live", "polite");
  await expect(announcement).toHaveAttribute("aria-atomic", "true");
  expect(await announcement.evaluate(node => node.closest("main, [inert]") === null)).toBe(true);
  const run = page.getByLabel("Source run", { exact: true });
  await run.focus();
  await run.selectOption("studio-second");
  await expect(run).toBeFocused();
  await expect(announcement).toContainText("FIXTURE studio-second");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open navigation", exact: true }).click();
  expect(await announcement.evaluate(node => node.closest("main, [inert]") === null)).toBe(true);
  await page.locator('#studio-navigation a[href="/queue"]').click();
  await expect(page.locator("main")).toBeFocused();
  await expect(page.locator(".account-head")).toHaveCount(0);
  await page.goBack();
  await expect(page.locator('.account-head a[aria-current="page"]')).toHaveAttribute("href", "/a/gaming/review");
  await expect(page.locator("main")).toBeFocused();
  await expect(announcement).toHaveCount(1);
  await expect(announcement).toHaveAttribute("data-fixture-same-node", "original");
  readOnly(audit);
});

test("FIXTURE studio geometry keeps navigation and controls reachable at desktop and narrow widths", async ({ page }, testInfo) => {
  const audit = await shellFixture(page, "ru");
  await page.goto(reviewUrl);
  for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 800], [960, 640], [390, 844], [320, 640]]) {
    await page.setViewportSize({ width, height });
    const nav = page.locator("#studio-navigation");
    if (width <= 960) {
      await page.locator(".topbar__menu").click();
      // A partially visible link can intersect the viewport while the drawer is still sliding.
      await expect(nav).toHaveCSS("transform", "none");
    }
    await expect(nav.getByRole("link")).toHaveCount(expectedPaths.length);
    const last = nav.locator('a[href="/settings"]');
    await last.scrollIntoViewIfNeeded();
    await last.focus();
    await expect(last).toBeInViewport();
    const bounds = await last.boundingBox();
    expect(bounds).not.toBeNull();
    expect(bounds!.x).toBeGreaterThanOrEqual(2);
    expect(bounds!.x + bounds!.width + 2).toBeLessThanOrEqual(width);
    if (width <= 960) {
      expect(bounds!.height).toBeGreaterThanOrEqual(44);
      await page.keyboard.press("Escape");
      await expect(page.locator(".topbar__menu")).toBeFocused();
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${width}px document overflow`).toBeLessThanOrEqual(0);
    for (const selector of [".acct-select", ".stop-btn"]) {
      const control = page.locator(selector);
      await expect(control).toBeVisible();
      const box = await control.boundingBox();
      expect(box!.x, `${width}px ${selector} left edge`).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width, `${width}px ${selector} right edge`).toBeLessThanOrEqual(width);
    }
    if (width === 1440 || width === 390) await page.screenshot({ path: testInfo.outputPath(`studio-shell-${width}.png`), fullPage: true });
  }
  readOnly(audit);
});

test("FIXTURE graphite navigation contrast and Review screenshots", async ({ page }, testInfo) => {
  const audit = await shellFixture(page, "ru");
  const original = fixtureResponses();
  await page.route("**/api/accounts/gaming/review/inbox", route => route.fulfill({ json: original["/api/accounts/gaming/review/inbox"] }));
  await page.goto("/a/gaming/review?run=fixture-run");
  await expect(page.getByRole("heading", { name: "FIXTURE: isolated Review conflict 0", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Развернуть боковую панель" }).click();
  const contrast = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d")!;
    const luminance = (pixel: Uint8ClampedArray) => {
      const rgb = Array.from(pixel).slice(0, 3).map(v => {
        const c = v / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return rgb[0]! * 0.2126 + rgb[1]! * 0.7152 + rgb[2]! * 0.0722;
    };
    const base = getComputedStyle(document.querySelector(".sidebar")!).backgroundColor;
    return [".nav-link:not(.is-active)", ".account-tool[aria-current]", ".sidebar__group-label"].map(selector => {
      const style = getComputedStyle(document.querySelector(selector)!);
      ctx.fillStyle = base; ctx.fillRect(0, 0, 1, 1);
      ctx.fillStyle = style.backgroundColor; ctx.fillRect(0, 0, 1, 1);
      const bg = luminance(ctx.getImageData(0, 0, 1, 1).data);
      ctx.fillStyle = style.color; ctx.fillRect(0, 0, 1, 1);
      const fg = luminance(ctx.getImageData(0, 0, 1, 1).data);
      return { selector, ratio: (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05) };
    });
  });
  for (const sample of contrast) expect(sample.ratio, sample.selector).toBeGreaterThanOrEqual(4.5);
  await testInfo.attach("navigation-contrast", { body: JSON.stringify(contrast, null, 2), contentType: "application/json" });
  await page.screenshot({ path: testInfo.outputPath("review-desktop.png"), fullPage: false });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Открыть меню", exact: true }).click();
  await expect(page.getByRole("button", { name: "Закрыть меню", exact: true })).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("review-mobile-menu.png") });
  await page.keyboard.press("Escape");
  await expect(page.locator(".topbar__menu")).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("review-mobile.png") });
  readOnly(audit);
});

for (const language of ["en", "ru"] as const) {
  test(`FIXTURE glass rail preserves destinations, account scope and focus (${language})`, async ({ page }) => {
    const audit = await shellFixture(page, language);
    await page.goto(reviewUrl);
    const nav = page.locator("#studio-navigation");
    const toggle = nav.locator(".glass-sidebar__expand");
    const links = nav.getByRole("link");
    const current = page.locator('.account-head a[aria-current="page"]');
    const paths = () => links.evaluateAll(nodes => nodes.map(n => n.getAttribute("href")).sort());
    await expect(links).toHaveCount(expectedPaths.length);
    expect(await paths()).toEqual([...expectedPaths].sort());
    await expect(current).toHaveAttribute("href", "/a/gaming/review");
    await expect(current).toBeInViewport({ ratio: 1 });
    await expect(toggle).toHaveAccessibleName(language === "ru" ? "Развернуть боковую панель" : "Expand sidebar");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(nav.locator(".glass-sidebar__link-label").first()).toBeHidden();
    await toggle.focus();
    await page.keyboard.press("Space");
    await expect(toggle).toBeFocused();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(toggle).toHaveAccessibleName(language === "ru" ? "Свернуть боковую панель" : "Collapse sidebar");
    await expect(current).toHaveText(language === "ru" ? "Студия клипов" : "Review studio");
    await page.locator(".acct-select__control").selectOption("food");
    await expect(page).toHaveURL(/\/a\/food\/review$/);
    expect(await paths()).toEqual([...expectedPaths].sort());
    await expect(current).toHaveAttribute("href", "/a/food/review");
    await expect(nav.locator(".glass-sidebar__account-link")).toContainText("FIXTURE Food");
    await expect(page.locator("main")).toBeFocused();
    await toggle.press("Enter");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await page.keyboard.press("Tab");
    await expect(links.first()).toBeFocused();
    await expect(links.first().locator(".glass-sidebar__link-label")).toBeInViewport({ ratio: 1 });
    await nav.locator('a[href="/queue"]').press("Enter");
    await expect(page).toHaveURL(/\/queue$/);
    await expect(current).toHaveCount(0);
    await expect(nav.locator('a[aria-current="page"]')).toHaveAttribute("href", "/queue");
    await expect(page.locator("main")).toBeFocused();
    expect(await paths()).toEqual([...expectedPaths].sort());
    readOnly(audit);
  });
}

test("FIXTURE glass drawer keeps labels, keyboard wrap and focus across breakpoints", async ({ page }) => {
  const audit = await shellFixture(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(reviewUrl);
  const nav = page.locator("#studio-navigation");
  const menu = page.locator(".topbar__menu");
  const close = nav.getByRole("button", { name: "Close navigation" });
  const toggle = nav.locator(".glass-sidebar__expand");
  const last = nav.locator('a[href="/settings"]');
  await toggle.focus();
  for (const width of [960, 390, 320]) {
    await page.setViewportSize({ width, height: width <= 390 ? 700 : 640 });
    await expect(nav).toBeHidden();
    await expect(menu).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(close).toBeFocused();
    await expect(toggle).toBeHidden();
    await expect(nav.locator(".glass-sidebar__link-label").first()).toBeVisible();
    await expect(page.locator(".shell__main")).toHaveAttribute("inert", "");
    await expect(nav).toHaveCSS("transition-duration", "0s");
    await page.keyboard.press("Shift+Tab");
    await expect(last).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(close).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(menu).toBeFocused();
    await expect(nav).toBeHidden();
  }
  await menu.click();
  await page.locator(".scrim").click({ position: { x: 310, y: 380 } });
  await expect(menu).toBeFocused();
  await menu.click();
  await nav.locator('a[href="/queue"]').click();
  await expect(nav).toBeHidden();
  await expect(page.locator("main")).toBeFocused();
  await expect(page.locator(".shell__main")).not.toHaveAttribute("inert");
  await menu.click();
  await page.setViewportSize({ width: 1024, height: 768 });
  await expect(page.locator(".scrim")).toHaveCount(0);
  await expect(page.locator("main")).toBeFocused();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  await expect(nav.getByText("Review studio", { exact: true })).toHaveCount(0);
  await expect(page.locator(".account-head")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1024);
  readOnly(audit);
});

test("FIXTURE account rail follows upcoming sections and handles an empty account list", async ({ page }) => {
  const audit = await shellFixture(page, "ru");
  await page.goto(reviewUrl);
  const nav = page.locator("#studio-navigation");
  await expect(nav.locator(".is-soon")).toHaveCount(0);
  await page.evaluate(() => {
    localStorage.setItem("aicf.upcoming", "1");
    window.dispatchEvent(new Event("aicf.upcoming.changed"));
  });
  const tools = page.locator(".account-head");
  await expect(tools.locator(".is-soon")).toHaveCount(7);
  const planner = tools.locator('a[href="/a/gaming/planner"]');
  await expect(planner).toHaveAccessibleName(/Контент-план.*скоро/);
  await nav.locator(".glass-sidebar__expand").click();
  await expect(planner.locator(".nav-link__soon")).toBeVisible();
  await page.route("**/api/accounts", route => route.fulfill({ json: [] }));
  await page.goto("/queue");
  await expect(nav.getByRole("link")).toHaveCount(factoryPaths.length + dockPaths.length);
  await expect(nav.locator('a[href="/accounts"]')).toHaveAccessibleName("Аккаунты");
  await expect(page.locator(".topbar .acct-select__control")).toBeDisabled();
  readOnly(audit);
});
