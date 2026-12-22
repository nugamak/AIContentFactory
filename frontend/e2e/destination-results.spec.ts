import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

async function open(page: Page, width: number, lang: string, wrongAccount=false) {
  const fixtures = fixtureResponses();
  const reads: string[] = [], writes: string[] = [];
  fixtures["/api/ui/preferences"] = {language:lang};
  const account = {slug:"gaming",id:"a",name:"Gaming RU",niche:"DEMO",status:"ACTIVE",overrides:[],
    platforms:["YOUTUBE"],discovery:{mode:"AUTO_DISCOVERY"},daily_target:1,produced_today:0,
    branding:{enabled:false},approval_mode:"REVIEW"};
  fixtures["/api/accounts"] = [account];
  fixtures["/api/autopilot/accounts"] = {schema:"factory.control/1",next_after:null,checked_at:"2026-12-22T00:00:00Z",
    paused:false,items:[{...account,permissions:{read:true},jobs:[],slots:[],social_profiles:[],
      errors:[{job_id:"last",stage:"creative.daily.assembly",state:"FAILED"}]}]};
  const video = (id:string,day:number) => ({artifact_id:id,run_id:"run",item_id:"item-"+id,edit_id:"edit-"+id,
    sha256:"e".repeat(64),label:"Film "+id,available:true,ready_at:"2026-12-"+day+"T09:30:00Z",duration_us:7200000,
    poster_url:null,delivery:{mode:"MOCK",state:"COMPLETED"}});
  const first = video("first",22);
  const channel = (id:string,videos:unknown[])=>({id,external_id:"@"+id,label:id,platform:"YOUTUBE",auth_state:"MOCK_GRANTED",videos});
  fixtures["/api/accounts/gaming/social/ready-videos"] = {
    account_slug:wrongAccount?"other":"gaming",timezone:"Europe/Moscow",
    destinations:[
      channel("Alpha",[video("older",17),video("sorted",19),first,first,
        {...video("missing",21),available:false}]),
      channel("Beta",[{...first,delivery:{mode:"MOCK",state:"FAILED"}}]),
      channel("Empty",[])
    ]};
  await page.route("**/api/**",route=>{
    const req=route.request(), path=new URL(req.url()).pathname;
    if(req.method()!=="GET") writes.push(path);
    if(path.includes("/approval-renders/")) reads.push(path);
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(l=>localStorage.setItem("aicf.lang",l),lang);
  await page.setViewportSize({width,height:900});
  await page.goto("/accounts");
  return {reads,writes};
}

for(const [width,lang,count] of [[1440,"ru",3],[1024,"en",2],[390,"ru",2],[320,"en",2]] as const) {
  test("FIXTURE destination-bound results "+lang+" "+width,async({page})=>{
    const {reads,writes}=await open(page,width,lang);
    const rows=page.locator(".dest-row"), alpha=rows.first(), beta=rows.nth(1);
    await expect(rows).toHaveCount(3);
    expect(await alpha.locator(".platform-mark__glyph").evaluate(el=>el.scrollHeight<=el.clientHeight)).toBe(true);
    await expect(page.locator(".dest-task a")).toHaveAttribute("href","/queue?account=gaming&job=last");
    await expect(alpha.locator("button:visible")).toHaveCount(count);
    await expect(alpha.locator(".dest-video strong")).toHaveText(["Film first","Film missing","Film sorted"]);
    await expect(beta).toContainText("Film first");
    await expect(beta).toContainText(lang==="en"?"Delivery failed":"Сбой публикации");
    await expect(rows.last()).toContainText(lang==="en"?"No ready videos":"Пока нет готовых видео");
    await expect(alpha).not.toContainText(/Published|Опубликовано/);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
    expect(reads).toEqual([]);
    const card=alpha.locator("button").first();
    await card.press("Enter");
    await expect(alpha.getByRole("link",{name:"Review"})).toHaveAttribute("href",
      "/a/gaming/review?run=run&clip=item-first&exportEdit=edit-first&exportMaster=first");
    await expect.poll(()=>reads.length).toBeGreaterThan(0);
    expect(reads.every(r=>r==="/api/accounts/gaming/content-items/item-first/approval-renders/first")).toBe(true);
    await page.keyboard.press("Escape");
    await expect(card).toBeFocused();
    await alpha.locator("button").nth(1).press("Space");
    await expect(alpha.locator(".dest-viewer")).toContainText(lang==="en"?"File unavailable":"Файл недоступен");
    await expect(page.locator("video")).toHaveCount(0);
    expect(writes).toEqual([]);
  });
}

test("FIXTURE foreign profile summary is never rendered",async({page})=>{
  const {reads}=await open(page,390,"en",true);
  await expect(page.getByText("Destinations unavailable")).toBeVisible();
  await expect(page.locator(".dest-video")).toHaveCount(0);
  expect(reads).toEqual([]);
});
