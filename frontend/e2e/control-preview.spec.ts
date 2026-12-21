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
