import { test, expect } from "@playwright/test";

test("account picker preserves section but not a record, query or fragment", async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900});
  await page.goto("/a/food/content?design=1&record=external#private");
  const button = page.locator(".kd-switch > button");
  await button.click();
  const search = page.locator("#kd-accounts input");
  await expect(search).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await button.click();
  await search.fill("gaming");
  const target = page.locator(".kd-profile a");
  await expect(target).toHaveAttribute("href","/a/gaming/content");
  await target.press("Enter");
  await expect(page).toHaveURL(/\/a\/gaming\/content$/);
  await page.reload();
  await expect(button).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/food\/content\?.*#private/);
});

for (const size of [10,40,100]) {
  test("read-only projection and stable filter, " + size + " accounts", async ({page})=>{
    const pages: string[] = [];
    const changes: string[] = [];
    await page.route("**/api/autopilot/accounts**", route=>{
      const request=route.request();
      if(request.method()!=="GET") { changes.push(request.method()); return route.abort(); }
      const params=new URL(request.url()).searchParams;
      const after=params.get("after");
      pages.push(after ?? "");
      const start=after ? Number(after.slice(1))+1 : 0;
      const slug=(i:number)=>"p"+String(i).padStart(3,"0");
      const items=Array.from({length:Math.min(size-start,20)},(_,k)=>{
        const id=slug(start+k);
        return {slug:id,name:"Fixture "+id,status:"ACTIVE",jobs:[],slots:[],daily_goal:0,
          enabled:false,social_profiles:[{platform:"TikTok",kind:"MOCK",count:2}],
          errors:k?[]:[{stage:"video",state:"FAILED",job_id:"test-"+id}],
          permissions:{read:true,bulk:false,publish:false},confirmed_deliveries:null,masters_ready:null,
          workflow_id:"daily-story",version_id:4,run_id:null,node_id:null};
      });
      return route.fulfill({json:{schema:"factory.control/1",checked_at:new Date().toISOString(),items,
        next_after:start+20>=size?null:slug(start+19),paused:false}});
    });
    await page.goto("/?design=1");
    const panel=page.locator(".kd-control");
    await expect(panel.locator("article")).toHaveCount(size);
    expect(pages).toHaveLength(Math.ceil(size/20));
    const input=panel.locator(".kd-filters input");
    await input.fill("p000");
    await panel.locator("header button").last().click();
    await expect(panel.locator("article")).toHaveCount(1);
    await expect(input).toHaveValue("p000");
    await panel.locator("article button").click();
    await expect(panel.locator(".kd-task")).toHaveAttribute("href","/queue?account=p000&job=test-p000");
    await expect(panel.locator(".kd-line")).toContainText("0 / — / —");
    await panel.locator("input[type=checkbox]").check();
    await panel.locator("fieldset select").selectOption({index:3});
    await panel.locator("fieldset button").first().click();
    await expect(panel.locator("fieldset small")).toContainText(/denied|нет разрешения/);
    expect(changes).toEqual([]);
  });
}

test("do not display partial data when pagination cannot continue",async({page})=>{
  await page.route("**/api/autopilot/accounts**",route=>route.fulfill({json:{
    schema:"factory.control/1",checked_at:new Date().toISOString(),paused:false,items:[],next_after:"orphan",
  }}));
  await page.goto("/?design=1");
  await expect(page.getByText(/Диспетчерская недоступна|Monitor unavailable/)).toBeVisible();
  await expect(page.locator(".kd-control article")).toHaveCount(0);
});

for (const [lang, width] of [["ru", 320], ["en", 1440]] as const) {
  test("Attention and work share a read-only account snapshot · " + lang, async ({page}) => {
    const ru = lang === "ru";
    await page.setViewportSize({width, height: 844});
    await page.emulateMedia({reducedMotion: "reduce"});
    await page.addInitScript(l => localStorage.setItem("aicf.lang", l), lang);
    await page.route("**/api/ui/preferences", r => r.fulfill({json: {language: lang}}));
    const waiting = {stage: "render", state: "WAITING_RESOURCE", job_id: "wait"};
    const active = {stage: "render", state: "RUNNING", job_id: "other"};
    const approval = {stage: "s3.daily.preview", state: "WAITING_APPROVAL", job_id: "approval"};
    const unknown = {stage: "publish", state: "PUBLISH_STATUS_UNKNOWN", job_id: "verify"};
    const row = {status:"ACTIVE", slots:[], social_profiles:[], permissions:{read:true}, daily_goal:0};
    const methods: string[] = [];
    await page.route("**/api/autopilot/accounts**", route => {
      methods.push(route.request().method());
      return route.fulfill({json: {
        schema:"factory.control/1", paused:true, checked_at:new Date().toISOString(), next_after:null,
        items:[
          {...row, slug:"food", name:"Food", errors:[waiting], jobs:[waiting, active]},
          {...row, slug:"gaming", name:"Gaming", errors:[unknown, approval], jobs:[]},
        ],
      }});
    });
    await page.goto("/?control=1");
    const center = page.locator(".kd-control");
    const articles = center.locator("article");
    await expect(articles).toHaveCount(2);
    const wait = ru ? "Ждёт ресурс" : "Waiting resource";
    const run = ru ? "Выполняется" : "Running";
    const verify = ru ? "Статус неизвестен" : "Publish unknown";
    const confirm = ru ? "Ждёт одобрения" : "Waiting approval";
    await expect(articles.first().locator(".kd-state")).toContainText(wait);
    await expect(articles.last().locator(".kd-state")).toContainText(verify);
    await center.locator("header button").last().press("Enter");
    await expect(articles.first().locator(".kd-chain small")).toHaveText([wait, run]);
    await expect(articles.last().locator(".kd-chain small")).toHaveText([verify, confirm]);
    await expect(articles.last().locator(".kd-chain")).toContainText(ru ? "Превью Daily" : "Daily preview");
    await articles.first().locator(".kd-line button").press("Enter");
    const tasks = center.locator(".kd-task");
    await expect(tasks).toHaveCount(2);
    await expect(tasks.first()).toHaveAttribute("href", "/queue?account=food&job=wait");
    await expect(tasks.last()).toHaveAttribute("href", "/queue?account=food&job=other");
    const filter = center.locator(".kd-filters input");
    for (const term of [confirm, "WAITING_APPROVAL"]) {
      await filter.fill(term);
      await expect(articles).toHaveCount(1);
      await expect(articles).toContainText("Gaming");
    }
    if (width === 320) await page.locator(".topbar__menu").press("Enter");
    const toggle = page.locator(".kd-switch > button");
    await toggle.press("Enter");
    const panel = page.locator("#kd-accounts");
    const input = panel.locator("input");
    await expect(input).toBeFocused();
    const food = panel.locator(".kd-profile a").filter({hasText:"Food"});
    const gaming = panel.locator(".kd-profile a").filter({hasText:"Gaming"});
    await expect(food.locator("small").filter({hasText:wait})).toHaveCount(1);
    await expect(food).toContainText(run);
    await expect(food).not.toContainText(verify);
    await expect(gaming).toContainText(verify);
    await expect(gaming).not.toContainText(wait);
    await expect(panel.locator("footer")).toContainText(ru ? "Общая пауза" : "Factory paused");
    await input.fill("gaming");
    await expect(panel.locator(".kd-profile")).toHaveCount(1);
    await input.press("Escape");
    await expect(toggle).toBeFocused();
    expect(methods).toEqual(["GET"]);
  });
}
