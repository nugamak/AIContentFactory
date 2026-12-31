import { expect, test, type Page } from "@playwright/test";
import { useLanguage } from "./lang";

// The two accounts, empty Daily and episode lists come from the test installation.
// The control snapshot and optional Queue job are synthetic.
async function monitor(page: Page, count: number, task?:{id:string;account_id:string}) {
  let allow = true;
  const writes: string[] = [], errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/api/**", route => {
    const req = route.request(), url = new URL(req.url());
    if (req.method() !== "GET") { writes.push(url.pathname); return route.abort(); }
    if (task && url.pathname==="/api/queue/jobs" && url.searchParams.get("job_id")===task.id) {
      return route.fulfill({json:{jobs:[{...task,stage:"creative.daily.assembly",resource_class:"CPU",
        state:"RUNNING",attempts:1,max_attempts:4,created_at:"2026-12-01T12:00:00Z",
        updated_at:"2026-12-01T12:00:00Z",result:null,last_error:null}]}});
    }
    if (url.pathname !== "/api/autopilot/accounts") return route.continue();
    const cursor = url.searchParams.get("after");
    const start = cursor ? Number(cursor.slice(1)) + 1 : 0;
    const items = Array.from({length: Math.min(count-start, 20)}, (_, index) => {
      const n = index + start;
      const slug = n === count-1 ? "gaming" : n === count-2 ? "food" : "p"+String(n).padStart(3,"0");
      return { slug, name:"Studio "+slug, permissions:{read:allow || slug !== "gaming"},
        status:"ACTIVE", daily_goal:0, slots:[], social_profiles:[],
        jobs:slug==="gaming" && task ? [{job_id:task.id, stage:"creative.daily.assembly", state:"RUNNING"}] : [],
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
    finish:()=>{task=undefined;},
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

async function openTask(page:Page) {
  const accounts=await (await page.request.get("/api/accounts")).json();
  const task={id:"01JABCDEF0123456789ABCDEFG",account_id:accounts.find((a:{slug:string})=>a.slug==="gaming").id};
  const view=await monitor(page,10,task);
  const {center,input}=view;
  const layout=center.locator("header button").last();
  const group=center.locator(".kd-filters select"), buttons=center.locator(".kd-filters button");
  await page.goto("/?control=1");
  // Collapsed panels have no aria-controls target until the user opens them.
  await expect(center.getByRole("button",{name:/^(Ready videos|Готовые видео) · Studio gaming$/})).toBeVisible();
  await layout.press("Enter");
  await input.fill("gaming");
  await group.selectOption("4");
  await buttons.first().press("Enter");
  await buttons.last().press("Enter");
  const toggle=center.getByRole("button",{name:/^Studio gaming\b/});
  await expect(toggle).toHaveAttribute("aria-expanded","false");
  await toggle.press("Enter");
  await expect(toggle).toHaveAttribute("aria-controls","control-details-gaming");
  const link=center.locator('.kd-task[href$="'+task.id+'"]');
  await expect(center.locator(".kd-task")).toHaveCount(2);
  await link.press("Enter");
  await expect(page).toHaveURL("/queue?account=gaming&job="+task.id);
  await expect(page.locator(".queue-job-details")).toContainText(task.id);
  return {...view,link,layout,group,buttons,toggle};
}

for (const [width,lang] of [[320,"ru"],[1440,"en"]] as const) {
  test("Queue Back restores the exact task after a fresh read · "+lang,async({page})=>{
    await page.setViewportSize({width,height:820});
    await useLanguage(page,lang);
    const {center,input,link,layout,group,buttons,toggle,audit}=await openTask(page);
    await page.goBack();
    await expect(link).toBeFocused();
    await expect(link).toBeInViewport();
    await expect(input).toHaveValue("gaming");
    await expect(group).toHaveValue("4");
    for (const control of [buttons.first(),buttons.last(),layout]) await expect(control).toHaveAttribute("aria-pressed","true");
    await expect(center.locator(".kd-videos,video,input:checked")).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(toggle).toBeFocused();
    await expect(toggle).toHaveAttribute("aria-expanded","false");
    await page.reload();
    await expect(input).toHaveValue("");
    await expect(center.locator(".kd-inspect")).toHaveCount(0);
    audit();
  });
}

test("A job missing on return never opens another task",async({page})=>{
  const {center,input,finish,audit}=await openTask(page);
  finish();
  await page.goBack();
  await expect(input).toBeFocused();
  await expect(input).toHaveValue("gaming");
  await expect(center.locator(".kd-inspect,.kd-task")).toHaveCount(0);
  audit();
});

for (const changed of ["permission","identity"]) {
  test("Queue Back drops details after a change of "+changed,async({page})=>{
    const {center,input,deny,audit}=await openTask(page);
    if(changed==="permission") deny();
    else await page.route("**/api/accounts",async route=>{
      const accounts=await (await route.fetch()).json();
      accounts.find((a:{slug:string})=>a.slug==="gaming").name="Replacement profile";
      accounts.find((a:{slug:string})=>a.slug==="gaming").id="different-id";
      await route.fulfill({json:accounts});
    });
    await page.goBack();
    if(changed==="permission") await expect(center.getByRole("alert")).toBeVisible();
    else {
      await expect(page.locator(".acct-select__control option[value=gaming]").first()).toHaveText("Replacement profile");
      await expect(input).toHaveValue("");
    }
    await expect(center.locator(".kd-inspect,.kd-task,.kd-videos")).toHaveCount(0);
    audit();
  });
}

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

for (const [width,lang] of [[320,"ru"],[390,"en"],[1440,"ru"]] as const) {
  test("Saved video workflows return to the same filtered account · "+width,async({page})=>{
    await page.setViewportSize({width,height:820});
    await useLanguage(page,lang);
    const {row,input,studio,audit}=await monitor(page,10);
    const accounts=await (await page.request.get("/api/accounts")).json();
    const account=accounts.find((a:{slug:string})=>a.slug==="gaming");
    const path="/a/gaming/workflow-studio?view=video";
    const workflows=["a","b"].map(key=>({id:key.repeat(36),sha256:key.repeat(64),doc:key.repeat(36),
      flow_id:"flow-"+key,revision:1,connection_id:"muse",prompt:"Saved "+key}));
    await page.route("**/gaming/studio/video-workflows**",route=>{
      if(route.request().method()!=="GET")return route.fallback();
      // Even if detail access expires the way back must remain available.
      if(!route.request().url().endsWith("/video-workflows")) return route.fulfill({status:403,json:{}});
      return route.fulfill({json:{schema:"studio.video-catalog/1",account_id:account.id,timezone:"UTC",
        workflows,connections:[{id:"muse",mode:"MOCK",provider:"meta-muse-mock",model:"muse-video-2.0",
          origin:null,capability_sha256:"f".repeat(64)}]}});
    });
    await page.goto("/?control=1");
    await input.fill("gaming");
    await row.press("Enter");
    await expect(page).toHaveURL("/a/gaming/workflow-studio?view=exports");
    const link=studio.getByRole("link",{name:lang==="ru"?"Сохранённые видеосхемы":"Saved video workflows",exact:true});
    await expect(link).toHaveAttribute("href",path);
    await link.press("Enter");
    await expect(page).toHaveURL(path);
    await expect(studio.locator('a[href*="&workflow="]')).toHaveCount(2);
    if(width===390) {
      for (const checkbox of await studio.getByRole("checkbox").all()) await checkbox.press("Space");
      await studio.getByRole("link",{name:"Plan videos"}).press("Enter");
      await expect(page).toHaveURL(path+workflows.map(w=>"&plan="+w.id+"."+w.sha256).join(""));
      await studio.getByRole("link",{name:"All video workflows"}).press("Enter");
      await expect(page).toHaveURL(path);
    }
    await studio.locator('a[href*="&workflow="]').last().press("Enter");
    await expect(page).toHaveURL(path+"&workflow="+workflows[1].id);
    await expect(studio.locator('a[href$="?view=exports"]')).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    await studio.locator('a[href="/?control=1"]').press("Enter");
    await expect(row).toBeFocused();
    await expect(row).toBeInViewport();
    await expect(input).toHaveValue("gaming");
    audit();
  });
}
