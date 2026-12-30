import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

for (const [width, lang, layout] of [[320,"ru",0],[390,"en",1],[1024,"ru",2],[1440,"en",0]] as const) {
  test("Control Center · one account preview on demand · "+width, async ({page})=>{
    const ru=lang==="ru";
    const data=fixtureResponses();
    const accounts=Array.from({length:100},(_,i)=>{
      const slug="p"+String(i).padStart(3,"0");
      return {slug,id:"id-"+slug,name:"Studio "+slug,niche:"News",platforms:[],daily_target:1,
        produced_today:0,discovery:{mode:"MANUAL"},status:"ACTIVE"};
    });
    data["/api/accounts"]=accounts;
    data["/api/ui/preferences"]={language:lang};
    const requests:string[]=[], writes:string[]=[], media:string[]=[];
    await page.route("**/api/**",route=>{
      const req=route.request(), url=new URL(req.url()), path=url.pathname;
      if(req.method()!=="GET") {writes.push(path);return route.abort();}
      if(path==="/api/autopilot/accounts"){
        const start=accounts.findIndex(a=>a.slug===url.searchParams.get("after"))+1;
        const items=accounts.slice(start,start+20).map(a=>({...a,permissions:{read:true},
          jobs:[],errors:[],slots:[],daily_goal:0,social_profiles:[]}));
        return route.fulfill({json:{schema:"factory.control/1",checked_at:"2026-12-27T00:00:00Z",
          items,next_after:start+20<accounts.length?items.at(-1)?.slug:null,paused:false}});
      }
      if(path.endsWith("/social/ready-videos")){
        requests.push(path);
        // Same payload for both requests. Only p099 is allowed to see it.
        const video={run_id:"run",item_id:"item",artifact_id:"master",sha256:"f".repeat(64),available:true,
          label:"Evening",ready_at:"2026-12-22T09:30:00Z",item_kind:"WHOLE_COMPOSITION",review_state:"APPROVED",
          poster_url:null,delivery:{mode:"MOCK",state:"COMPLETED"}};
        return route.fulfill({json:{account_slug:"p099",timezone:"UTC",destinations:[{
          id:"dest",external_id:"test",label:"News",platform:"YOUTUBE",auth_state:"MOCK_GRANTED",
          videos:[3,2,1].map(n=>({...video,edit_id:"edit-"+n,edit_version_no:n}))}]}});
      }
      if(path.includes("/approval-renders/")) media.push(path);
      return route.fulfill(path in data?{json:data[path]}:{status:404,json:{}});
    });
    await page.setViewportSize({width,height:width<500?760:960});
    await page.emulateMedia({reducedMotion:"reduce"});
    await page.addInitScript(l=>localStorage.setItem("aicf.lang",l),lang);
    await page.goto("/?control=1");
    const center=page.locator(".kd-control");
    const views=center.locator(":scope > header button");
    await expect(center.locator("article")).toHaveCount(100);
    await views.nth(layout).click();
    const label=ru?"Готовые видео":"Ready videos";
    const button=center.getByRole("button",{name:label+" · Studio p099"});
    await expect(button).toBeVisible();
    expect(requests).toEqual([]);
    await button.press("Enter");
    const cards=center.locator(".dest-video");
    await expect(cards.first()).toBeInViewport({ratio:0.6});
    await expect(cards).toHaveCount(3);
    await expect(cards.first()).toContainText(ru?"Тест":"Test");
    await expect(cards.first()).not.toContainText(/Опубликовано|Published/);
    expect(requests).toEqual(["/api/accounts/p099/social/ready-videos"]);
    expect(media).toEqual([]);
    const filter=center.locator(".kd-filters input");
    await filter.fill("p09");
    await views.nth((layout+1)%3).click();
    await expect(filter).toHaveValue("p09");
    await expect(button).toHaveAttribute("aria-expanded","true");
    await cards.last().press("Space");
    const viewer=center.locator(".dest-viewer");
    await expect(viewer).toBeFocused();
    await expect(viewer.locator(".dest-context strong")).toHaveText("Studio p099 · v1");
    await expect(viewer.getByRole("link",{name:"Review"})).toBeInViewport();
    await expect(cards.first()).toBeHidden();
    await expect(viewer.getByRole("link",{name:"Review"})).toHaveAttribute("href",
      "/a/p099/review?run=run&clip=item&exportEdit=edit-1&exportMaster=master");
    await expect.poll(()=>media[0]).toBe("/api/accounts/p099/content-items/item/approval-renders/master");
    await page.keyboard.press("Escape");
    await expect(cards.last()).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
    await expect(center.locator(".kd-videos")).toHaveCount(0);
    await button.press("Enter");
    await cards.first().press("Enter");
    await center.getByRole("button",{name:label+" · Studio p098"}).click();
    await expect(center.locator(".destinations")).toContainText(ru?"Данные назначений недоступны":"Destinations unavailable");
    await expect(cards).toHaveCount(0);
    await expect(viewer).toHaveCount(0);
    expect(requests.at(-1)).toBe("/api/accounts/p098/social/ready-videos");
    // A delayed retry belongs to p098 only. Opening p099 must cancel it
    // without restoring the previous player or stealing keyboard focus.
    let release!:()=>void;
    const hold=new Promise<void>(resolve=>{release=resolve;});
    const endpoint="**/api/accounts/p098/social/ready-videos";
    await page.route(endpoint,async route=>{
      await hold;
      await route.fulfill({status:403,json:{}}).catch(()=>{});
    });
    const retry=center.getByRole("button",{name:ru?"Повторить":"Try again"});
    const pending=page.waitForRequest(endpoint);
    try {
      await retry.press("Enter");
      const request=await pending;
      expect(request.method()).toBe("GET");
      const cancelled=page.waitForEvent("requestfailed",{predicate:r=>r===request,timeout:5000});
      await button.press("Enter");
      await cancelled;
    } finally {release();}
    await expect(button).toBeFocused();
    await expect(cards.first()).toBeVisible();
    await expect(viewer).toHaveCount(0);
    await expect(retry).toHaveCount(0);
    expect(await center.locator(".kd-rows").evaluate(e=>e.scrollWidth-e.clientWidth)).toBe(0);
    expect(writes).toEqual([]);
  });
}
