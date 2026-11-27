import { expect, test } from "@playwright/test";
import { socialCopy } from "../src/pages/socialCopy";

// Run only on the isolated, seeded instance from the acceptance harness.
test.use({ serviceWorkers: "block" });
for (const lang of ["ru", "en"] as const) {
  test("Social workspace uses the local API and stores separate destination receipts · " + lang, async ({ page, context, baseURL }) => {
    test.setTimeout(75_000);
    const artifact = process.env.SOCIAL_UAT_ARTIFACT;
    test.skip(!artifact || !baseURL || new URL(baseURL).hostname !== "127.0.0.1", "Requires the isolated synthetic master.");
    const x = socialCopy[lang];
    const origin = new URL(baseURL!).origin;
    const external: string[] = [];
    await context.route(url => url.origin !== origin, route => { external.push(route.request().url()); return route.abort(); });
    const pref = await page.request.put("/api/ui/preferences", { headers: { "X-Factory-Request": "1" }, data: { language: lang } });
    expect(pref.ok()).toBeTruthy();
    await page.addInitScript(language => localStorage.setItem("aicf.lang", language), lang);
    await page.setViewportSize({ width: lang === "ru" ? 390 : 1280, height: 900 });
    const apiPath = "/api/accounts/gaming/social";
    await page.goto("/connections");
    const accounts = page.getByLabel(x.account, { exact: true });
    await expect(accounts.locator("option")).toHaveCount(10);
    await accounts.selectOption("gaming");
    await page.getByRole("link", { name: x.open }).press("Enter");
    await expect(page).toHaveURL(/\/a\/gaming\/social$/);
    const dest = page.getByRole("region", { name: x.connections, exact: true });
    const form = page.getByRole("region", { name: x.compose, exact: true });
    const config = [
      { platform: "X", id: lang === "ru" ? "145641831" : "145641832", label: "X " + lang, text: "Synthetic " + lang + " X" },
      { platform: "YOUTUBE", id: "UC" + (lang === "ru" ? "a" : "b").repeat(22), label: "YT " + lang, text: "Synthetic " + lang + " YouTube" },
      { platform: "INSTAGRAM", id: lang === "ru" ? "17841400000000001" : "17841400000000002", label: "IG " + lang, text: "Synthetic " + lang + " Instagram" },
      { platform: "TIKTOK", id: "fixture-open-id-" + lang, label: "TT " + lang, text: "Synthetic " + lang + " TikTok" },
    ];
    for (const c of config) {
      await dest.getByLabel(x.platform).selectOption(c.platform);
      await dest.getByLabel(x.external).fill(c.id);
      await dest.getByLabel(x.name, { exact: true }).fill(c.label);
      await dest.getByRole("button", { name: x.grant }).press("Enter");
      await expect(form.getByRole("checkbox", { name: c.platform + " · " + c.label })).toBeVisible();
    }
    await form.getByLabel(x.master).selectOption(artifact!);
    await expect(form.getByText(process.env.SOCIAL_UAT_SHA!, { exact: true })).toBeVisible();
    for (const c of config) {
      await form.getByRole("checkbox", { name: c.platform + " · " + c.label }).check();
      await form.getByLabel(x.caption + " · " + c.label).fill(c.text);
    }
    const view = await (await page.request.get(apiPath)).json();
    const now = new Intl.DateTimeFormat("sv-SE", { timeZone: view.timezone, dateStyle: "short", timeStyle: "short" })
      .format(new Date()).replace(" ", "T");
    await form.getByLabel(x.when, { exact: false }).fill(now);
    const submitted = page.waitForResponse(res => res.url().endsWith(apiPath + "/plans") && res.request().method() === "POST");
    await form.getByRole("button", { name: x.plan }).press("Enter");
    const response = await submitted;
    expect(response.ok(), await response.text()).toBeTruthy();
    const jobs: { jobs: string[] } = await response.json();
    expect(jobs.jobs).toHaveLength(config.length);
    const calendar = page.getByRole("region", { name: x.calendar });
    const posted = calendar.locator("li").filter({ has: page.getByText(config[0].text, { exact: true }) });
    const stopped = calendar.locator("li").filter({ has: page.getByText(config[1].text, { exact: true }) });
    await posted.getByRole("button", { name: x.simulate }).press("Enter");
    await expect(posted).toContainText(x.receipt);
    await expect(posted.locator("code").filter({ hasText: /^mock:X:/ })).toBeVisible();
    await stopped.getByRole("button", { name: x.cancel, exact: true }).press("Enter");
    await expect(stopped).toContainText(x.states.CANCELLED);
    await expect(stopped.getByRole("button", { name: x.simulate })).toHaveCount(0);
    await page.reload();
    await expect(posted.locator("code").filter({ hasText: /^mock:X:/ })).toBeVisible();
    await expect(stopped).toContainText(x.states.CANCELLED);
    for (const c of config) await expect(calendar.getByText(c.text, { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
    const actual = await (await page.request.get(apiPath)).json();
    const saved = actual.jobs.filter((j: { id: string }) => jobs.jobs.includes(j.id));
    expect(saved).toHaveLength(config.length);
    expect(saved.map((j: { text: string }) => j.text).sort()).toEqual(config.map(c => c.text).sort());
    expect(saved.every((j: {mode: string; cost_usd: string}) => j.mode === "MOCK" && j.cost_usd === "0")).toBeTruthy();
    await page.goto("/a/food/social");
    await expect(page.getByText(x.emptyCalendar)).toBeVisible();
    await expect(page.getByText(config[0].text, { exact: true })).toHaveCount(0);
    await expect(page.getByRole("option", { name: new RegExp(artifact!.slice(-8)) })).toHaveCount(0);
    expect(external).toEqual([]);
  });
}
