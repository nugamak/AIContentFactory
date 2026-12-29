import { expect, test, type Page } from "@playwright/test";
import { useLanguage } from "./lang";

// Only the account snapshot is synthetic. The two accounts, empty Daily and
// episode lists come from the standard test installation.
async function monitor(page: Page, count: number) {
  let allow = true;
  const writes: string[] = [], errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/api/**", route => {
    const req = route.request(), url = new URL(req.url());
    if (req.method() !== "GET") { writes.push(url.pathname); return route.abort(); }
    if (url.pathname !== "/api/autopilot/accounts") return route.continue();
    const cursor = url.searchParams.get("after");
    const start = cursor ? Number(cursor.slice(1)) + 1 : 0;
    const items = Array.from({length: Math.min(count-start, 20)}, (_, index) => {
      const n = index + start;
      const slug = n === count-1 ? "gaming" : n === count-2 ? "food" : "p"+String(n).padStart(3,"0");
      return { slug, name:"Studio "+slug, permissions:{read:allow || slug !== "gaming"},
        status:"ACTIVE", daily_goal:0, slots:[], social_profiles:[], jobs:[],
        errors:[{job_id:"error-"+slug, stage:"render", state:"FAILED"}] };
    });
    return route.fulfill({ json:{schema:"factory.control/1",checked_at:new Date().toISOString(),
      items, paused:false, next_after:start+20>=count ? null : items.at(-1)?.slug} });
  });
  const center=page.locator(".kd-control");
  return {
    center, input:center.locator(".kd-filters input"),
    row:center.locator('a[href="/a/gaming/workflow-studio?view=exports"]'),
    studio:page.locator(".export-studio"), deny:()=>{allow=false;}, grant:()=>{allow=true;},
    audit:()=>expect([...writes,...errors]).toEqual([]),
  };
}

for (const [width,lang,count] of [[320,"ru",10],[390,"en",40],[1440,"ru",100]] as const) {
  test("Return from Studio restores the account rail without actions · "+count, async ({page})=>{
    await page.setViewportSize({width,height:820});
    await useLanguage(page,lang);
    const {center,input,row,studio,audit}=await monitor(page,count);
    await page.goto("/?control=1");
    const list=center.locator(".kd-rows"), layout=center.locator("header button").last();
    const group=center.locator(".kd-filters select"), buttons=center.locator(".kd-filters button");
    await expect(list.locator("article")).toHaveCount(count);
    await layout.press("Enter");
    await input.fill("Studio");
    await group.selectOption("4");
    await buttons.first().press("Enter");
    await buttons.last().press("Enter");
    const article=center.locator("article").filter({has:page.locator('a[href*="/gaming/workflow-studio"]')});
    await article.locator('input[type="checkbox"]').check();
    await row.focus();
    await row.scrollIntoViewIfNeeded();
    const offset=await list.evaluate(node=>node.scrollTop);
    expect(offset).toBeGreaterThan(0);
    await row.press("Enter");
    await expect(page).toHaveURL("/a/gaming/workflow-studio?view=exports");
    await expect(studio.locator(".export-grid")).toBeVisible();
    if(count===40) await page.goBack();
    else {
      await studio.locator('a[href$="?view=episodes"]').press("Enter");
      await expect(page).toHaveURL("/a/gaming/workflow-studio?view=episodes");
      await studio.locator('a[href="/?control=1"]').press("Enter");
    }
    await expect(row).toBeFocused();
    await expect(row).toBeInViewport();
    await expect(input).toHaveValue("Studio");
    await expect(group).toHaveValue("4");
    await expect(buttons.first()).toHaveText("↓");
    await expect(buttons.first()).toHaveAttribute("aria-pressed","true");
    await expect(buttons.last()).toHaveAttribute("aria-pressed","true");
    await expect(layout).toHaveAttribute("aria-pressed","true");
    await expect(center.locator("fieldset")).toHaveCount(0);
    await expect(center.locator("input:checked")).toHaveCount(0);
    expect(Math.abs(await list.evaluate(node=>node.scrollTop)-offset)).toBeLessThan(3);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    await expect(page).toHaveURL("/?control=1");
    await page.reload();
    await expect(input).toHaveValue("");
    audit();
  });
}

test("A different account does not inherit the previous search",async({page})=>{
  const {input,row,studio,audit}=await monitor(page,10);
  await page.goto("/?control=1");
  await input.fill("gaming");
  await row.press("Enter");
  await studio.locator(".export-heading select").selectOption("food");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=exports");
  await studio.locator('a[href="/?control=1"]').press("Enter");
  await expect(input).toHaveValue("");
  await expect(row).not.toBeFocused();
  audit();
});

test("A changed permission drops the bookmark on return",async({page})=>{
  const {center,input,row,studio,deny,grant,audit}=await monitor(page,10);
  await page.clock.install();
  await page.goto("/?control=1");
  await input.fill("gaming");
  await row.press("Enter");
  await expect(studio.locator(".export-grid")).toBeVisible();
  deny();
  await page.clock.fastForward(20500);
  await expect(studio.getByRole("alert")).toBeVisible();
  await studio.locator('a[href="/?control=1"]').press("Enter");
  // controlPages rejects the entire snapshot if even one row is unreadable.
  await expect(center.getByRole("alert")).toBeVisible();
  await expect(center.locator("article")).toHaveCount(0);
  await expect(input).toHaveCount(0);
  grant();
  await center.getByRole("button").press("Enter");
  await expect(input).toHaveValue("");
  await expect(center.locator("article")).toHaveCount(10);
  await expect(row).not.toBeFocused();
  audit();
});
