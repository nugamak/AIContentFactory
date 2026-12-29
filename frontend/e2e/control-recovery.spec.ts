import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

const snapshot = {
  schema: "factory.control/1", checked_at: "2026-12-27T00:00:00Z", paused: false, next_after: null,
};
const profile = (slug: string, name: string) => ({
  slug, name, permissions: {read:true}, jobs:[], slots:[], social_profiles:[], daily_goal:0,
  errors:[{job_id:"test-"+slug, stage:"render", state:"FAILED"}],
});

for (const [width, lang] of [[320,"ru"], [1440,"en"]] as const) {
  test("Control Center recovers a complete snapshot after a failed poll · "+lang, async ({page})=>{
    await useLanguage(page, lang);
    await page.setViewportSize({width,height:800});
    await page.clock.install();
    const reads: string[] = [], writes: string[] = [];
    let pass = 0;
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route("**/api/**", async route=>{
      const req=route.request(), url=new URL(req.url());
      if (req.method()!=="GET") { writes.push(url.pathname); return route.abort(); }
      if (url.pathname !== "/api/autopilot/accounts") return route.continue();
      const cursor = url.searchParams.get("after") ?? "";
      reads.push(cursor);
      if (!cursor) {
        pass++;
        const items = Array.from({length:20}, (_,i)=>{
          const id = "a"+String(i).padStart(2,"0");
          return profile(id, (pass===2 ? "Partial " : "Studio ")+id);
        });
        return route.fulfill({json:{...snapshot, items, next_after:"a19"}});
      }
      if (pass===2) return route.fulfill({status:403, json:{detail:"PRIVATE_ERROR"}});
      if (pass===3) await pending;
      const item = pass===1 ? profile("food","Studio Food") : profile("gaming","Studio Gaming");
      return route.fulfill({json:{...snapshot, items:[item]}});
    });
    await page.goto("/?control=1");
    const center=page.locator(".kd-control"), input=center.locator(".kd-filters input");
    const monitor=center.locator("header button").last();
    const rows=center.locator(".kd-rows"), articles=rows.locator("article");
    await expect(articles).toHaveCount(21);
    await monitor.click();
    await input.fill("studio");
    await center.locator(".kd-filters select").selectOption("4");
    await center.locator(".kd-filters button").last().click();
    await expect(center).toContainText("Studio Food");
    // This row survives the permission change. Its draft selection must not.
    const kept=articles.filter({hasText:"Studio a19"});
    await kept.locator("input").check();
    await kept.locator(".kd-line button").press("Enter");
    await expect(kept.locator(".kd-line button")).toHaveAttribute("aria-expanded","true");
    const offset=await rows.evaluate(el=>el.scrollTop);
    expect(offset).toBeGreaterThan(0);

    await page.clock.fastForward(20500);
    const retry=center.getByRole("button",{name:lang==="ru"?"Повторить":"Try again"});
    await expect(retry).toBeFocused();
    await expect(center.getByRole("alert")).toContainText(/права доступа|access/);
    await expect(center).not.toContainText(/PRIVATE_ERROR|Partial|Studio Food/);
    await expect(articles).toHaveCount(0);
    await page.clock.fastForward(41000);
    expect(reads).toEqual(["","a19","","a19"]);

    await page.keyboard.press("Enter");
    await expect(center.getByRole("status")).toContainText(/Загружаем|Reloading/);
    await expect(retry).toBeDisabled();
    await page.keyboard.press("Enter");
    await expect.poll(()=>reads.length).toBe(6);
    await expect(articles).toHaveCount(0);
    release();
    await expect(input).toBeFocused();
    await expect(input).toHaveValue("studio");
    await expect(monitor).toHaveAttribute("aria-pressed","true");
    await expect(center.locator(".kd-filters select")).toHaveValue("4");
    await expect(center.locator(".kd-filters button").last()).toHaveAttribute("aria-pressed","true");
    await expect(articles).toHaveCount(21);
    await expect(center).toContainText("Studio Gaming");
    await expect(center).not.toContainText(/Studio Food|Partial/);
    await expect(center.locator("fieldset, input:checked, [aria-expanded=true]")).toHaveCount(0);
    expect(await rows.evaluate(el=>el.scrollTop)).toBeGreaterThan(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    expect(reads).toEqual(["","a19","","a19","","a19"]);
    await page.clock.fastForward(20500);
    await expect.poll(()=>reads).toEqual(["","a19","","a19","","a19","","a19"]);
    expect(writes).toEqual([]);
  });
}

test("Control Center keeps retry focus across a second error and respects focus elsewhere", async ({page})=>{
  await useLanguage(page, "en");
  await page.clock.install();
  let attempt=0;
  let release!: () => void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/autopilot/accounts**",async route=>{
    attempt++;
    if (attempt===1) return route.abort("connectionfailed");
    if (attempt===2) return route.fulfill({json:{...snapshot, items:[], next_after:"orphan"}});
    await pending;
    return route.fulfill({json:{...snapshot, items:[profile("food","Studio Food")]}});
  });
  await page.goto("/?control=1");
  const center=page.locator(".kd-control"), retry=center.getByRole("button",{name:"Try again"});
  await expect(center.getByRole("alert")).toContainText("Check your connection");
  await expect(center.getByRole("link")).toHaveAttribute("href","/accounts");
  await retry.focus();
  await page.keyboard.down("Enter");
  await expect(center.getByRole("alert")).toContainText("full account list");
  await expect(retry).toBeFocused();
  // Holding Enter past a fast second failure must not trigger another read.
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");
  await page.clock.fastForward(1000);
  await expect(retry).toBeEnabled();
  expect(attempt).toBe(2);
  await page.keyboard.press("Space");
  await expect(retry).toBeDisabled();
  const close=page.getByRole("link",{name:"Close Control Center",exact:true});
  await close.focus();
  release();
  await expect(center.locator("article")).toHaveCount(1);
  await expect(close).toBeFocused();
  expect(attempt).toBe(3);
});

test("Control Center does not reopen account videos after retrying a failed refresh", async ({page})=>{
  await useLanguage(page, "en");
  await page.clock.install();
  let reads=0, previews=0;
  await page.route("**/api/autopilot/accounts**",route=>{
    if (++reads===2) return route.fulfill({status:503,json:{}});
    return route.fulfill({json:{...snapshot, items:[profile("food","Studio Food")]}});
  });
  await page.route("**/api/accounts/food/social/ready-videos",route=>{
    previews++;
    return route.fulfill({json:{account_slug:"food",timezone:"UTC",destinations:[]}});
  });
  await page.goto("/?control=1");
  const center=page.locator(".kd-control");
  const videos=center.getByRole("button",{name:"Ready videos · Studio Food"});
  await videos.press("Enter");
  await expect(center.locator(".destinations")).toContainText("No videos assigned");
  const close=page.getByRole("link",{name:"Close Control Center",exact:true});
  await close.focus();
  await page.clock.fastForward(20500);
  const retry=center.getByRole("button",{name:"Try again"});
  await expect(retry).toBeVisible();
  await expect(center.getByRole("alert")).toContainText("temporarily unavailable");
  await expect(close).toBeFocused();
  await expect(center.locator(".destinations")).toHaveCount(0);
  await retry.press("Enter");
  await expect(videos).toHaveAttribute("aria-expanded","false");
  await expect(center.locator(".destinations")).toHaveCount(0);
  expect(previews).toBe(1);
});
