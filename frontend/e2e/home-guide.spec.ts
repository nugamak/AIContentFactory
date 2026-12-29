import { expect, test, type Page } from "@playwright/test";

const probe = "/api/workers?gpu_only=true";
const robot = (page: Page) => page.locator(".home-guide .kd-bot");
const toggle = (page: Page) => page.locator(".studio-start [role=switch]");

for (const [lang, width] of [["ru", 320], ["en", 1440]] as const) {
  test("Home shortcuts drop the cached account when access is lost · " + lang, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.clock.install();
    const writes: string[] = [];
    let denied = false;
    page.on("request", req => { if (req.method() !== "GET") writes.push(req.method()); });
    await page.route("**/api/accounts", route => denied
      ? route.fulfill({ status: 403, json: { detail: "PRIVATE_ERROR" } })
      : route.continue());
    await home(page, lang);
    const section = page.locator(".studio-start");
    const accounts = section.locator('a[href="/accounts"]');
    const review = section.locator('a[href="/a/gaming/review"]');
    const providers = section.locator('a[href="/providers"]');
    await toggle(page).press("Space");
    await expect(robot(page)).toHaveAccessibleName(/gaming/i);
    await (lang === "ru" ? robot(page) : review).focus();
    denied = true;
    await page.clock.fastForward(10_300);
    await expect(section.locator('a[href^="/a/"]')).toHaveCount(0);
    await expect(section).not.toContainText(/gaming|PRIVATE_ERROR/i);
    await expect(robot(page)).toHaveCount(0);
    await expect(section.getByRole("alert")).toBeVisible();
    await expect(accounts).toBeFocused();
    await expect(toggle(page)).toBeChecked();
    await providers.focus();
    denied = false;
    await page.clock.fastForward(10_300);
    await expect(review).toBeVisible();
    await expect(robot(page)).toHaveAccessibleName(/gaming/i);
    await expect(providers).toBeFocused();
    expect(writes).toEqual([]);
  });
}

async function home(page: Page, language: string) {
  await page.route("**/api/ui/preferences", route => route.fulfill({ json: { language } }));
  await page.addInitScript(() => localStorage.setItem("aicf.account", "gaming"));
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("lang", language);
  await expect(page.locator(".studio-start__account strong")).toHaveText(/gaming/i);
}

for (const [lang, width] of [["ru", 320], ["en", 390], ["ru", 1024], ["en", 1440]] as const) {
  test(`Copilot is opt-in and keyboard accessible at ${width}px (${lang})`, async ({ page }) => {
    const requests: string[] = [];
    page.on("request", r => {
      if (r.url().endsWith(probe) || /\/director-[^/]+\.js/.test(r.url()) || r.method() !== "GET") requests.push(r.url());
    });
    await page.setViewportSize({ width, height: 900 });
    await home(page, lang);
    const option = toggle(page);
    await expect(option).toHaveAccessibleName(lang === "ru" ? "Робот Copilot" : "Copilot robot");
    await expect(option).not.toBeChecked();
    await expect(robot(page)).toHaveCount(0);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await option.press("Space");
    await expect(option).toBeChecked();
    await expect(robot(page).locator("svg")).toBeVisible();
    await expect(robot(page)).toHaveAccessibleName(/Copilot.*gaming/i);
    await expect(robot(page).locator("canvas")).toHaveCount(0);
    await page.keyboard.press("Tab");
    await expect(robot(page)).toBeFocused();
    expect(await robot(page).evaluate(e => getComputedStyle(e).outlineStyle)).not.toBe("none");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await page.reload();
    await expect(robot(page)).toHaveAccessibleName(/Copilot.*gaming/i);
    await robot(page).press("Enter");
    await expect(page).toHaveURL(/\/a\/gaming\/workspace\?tab=agent$/);
    await expect(page.locator(".desk-agent")).toBeVisible();
    await page.goBack();
    await toggle(page).press("Enter");
    await expect(robot(page)).toHaveCount(0);
    await page.reload();
    await expect(option).not.toBeChecked();
    expect(requests).toEqual([]);
  });
}

test("GPU reservation suspends the real canvas and returns to a new one", async ({ page }) => {
  test.setTimeout(45000);
  let busy = true;
  let polls = 0;
  await page.route("**/api/workers?gpu_only=true", route => {
    polls++;
    return route.fulfill({json: {
      gpu_lock_name: "test", gpu_locks: [{lock_name: "test", state: "AVAILABLE"}], gpu_reserved: busy,
    }});
  });
  const telemetry = await (await page.request.get("/api/system/telemetry")).json();
  telemetry.gpu = {available: true, name: "Test", utilization_pct: 10, total_mb: 6144, used_mb: 500};
  await page.route("**/api/system/telemetry", route => route.fulfill({ json: telemetry }));
  await home(page, "ru");
  await toggle(page).click();
  const button = robot(page);
  const svg = button.locator("svg");
  const drawn = button.locator("canvas[data-ready]");
  await expect.poll(() => polls).toBeGreaterThan(1);
  await expect(svg).toBeVisible();
  await expect(button.locator("canvas")).toHaveCount(0);
  await page.setViewportSize({ width: 1180, height: 500 });
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await expect(button).not.toBeInViewport();
  await page.waitForTimeout(300);
  const hiddenCount = polls;
  await page.waitForTimeout(650);
  expect(polls).toBe(hiddenCount);
  await button.scrollIntoViewIfNeeded();
  await expect.poll(() => polls).toBeGreaterThan(hiddenCount);
  const supported = await page.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return !!gl;
  });
  test.skip(!supported, "Hardware or software WebGL2 required for the canvas assertions");
  busy = false;
  await expect(drawn).toBeVisible({timeout:15000});
  const old = await drawn.elementHandle();
  await button.evaluate(el => {
    const track = () => {
      const shown = (selector: string) => {
        const node = el.querySelector(selector);
        return node && getComputedStyle(node).visibility === "visible";
      };
      if (!shown("svg") && !shown("canvas[data-ready]")) el.setAttribute("data-gap", "true");
    };
    new MutationObserver(track).observe(el, {childList:true, attributeFilter:["data-ready"], subtree:true});
  });
  busy = true;
  await expect(svg).toBeVisible();
  await expect(button.locator("canvas")).toHaveCount(0);
  await expect.poll(() => old!.evaluate(el => (el as HTMLCanvasElement).getContext("webgl2")?.isContextLost())).toBe(true);
  await old!.dispose();
  busy = false;
  await expect(drawn).toBeVisible();
  await expect(svg).toHaveCSS("visibility", "hidden");
  await expect(button).not.toHaveAttribute("data-gap", "true");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(svg).toBeVisible();
  await expect(button.locator("canvas")).toHaveCount(0);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(drawn).toBeVisible();
  await toggle(page).click();
  await expect(button).toHaveCount(0);
  await page.waitForTimeout(100);
  const before = polls;
  await page.waitForTimeout(650);
  expect(polls).toBe(before);
});

test("a missing GPU snapshot never authorizes WebGL and the shortcut still works", async ({ page }) => {
  let polls = 0;
  await page.route("**/api/workers?gpu_only=true", route => { polls++; return route.fulfill({json:{}}); });
  await home(page, "en");
  await toggle(page).click();
  await expect.poll(() => polls).toBeGreaterThan(0);
  await expect(robot(page).locator("canvas")).toHaveCount(0);
  await robot(page).locator(".home-guide__caption").click();
  await expect(page).toHaveURL(/\/a\/gaming\/workspace\?tab=agent$/);
});
test("WebGL failure preserves the SVG shortcut without retrying the context", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      value(this: HTMLCanvasElement, kind: string, ...args: unknown[]) {
        if (kind.startsWith("webgl")) return null;
        return Reflect.apply(original, this, [kind, ...args]);
      },
    });
  });
  const telemetry = await (await page.request.get("/api/system/telemetry")).json();
  telemetry.gpu = {available: true, name: "Test", utilization_pct: 10, total_mb: 6144, used_mb: 500};
  await page.route("**/api/system/telemetry", route => route.fulfill({ json: telemetry }));
  let polls = 0;
  await page.route("**/api/workers?gpu_only=true", route => {
    polls++;
    return route.fulfill({json: {gpu_lock_name: "test", gpu_locks: [], gpu_reserved: false}});
  });
  await home(page, "en");
  const loaded = page.waitForResponse(/\/director-[^/]+\.js/);
  await toggle(page).click();
  await loaded;
  await expect(robot(page)).toHaveAttribute("data-quiet", "true");
  await expect(robot(page).locator("svg")).toBeVisible();
  await expect(robot(page).locator("canvas")).toHaveCount(0);
  const stopped = polls;
  await page.waitForTimeout(650);
  expect(polls).toBe(stopped);
  await robot(page).press("Space");
  await expect(page).toHaveURL(/\/a\/gaming\/workspace\?tab=agent$/);
});
