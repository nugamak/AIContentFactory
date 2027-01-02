import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const digest = "a".repeat(64);
const pin = {id:"plan",version:2,sha256:digest};
const doc = {
  schema:"daily-story/1",account_id:"id-p099",profile_version:3,output:"LOCAL_REVIEW",
  max_external_cost_usd_micros:0, steps:["idea","script","frames","video","voice","edit","review"],
  plan:{id:"plan",name:"Studio sequence",version:1},video:"wan-gguf-288x512/1",voice:"piper-denis-ru/1",
  topics:["hidden topic"],
};

async function monitor(page: Page, lang: string, width: number, withSchedule=false) {
  const data = fixtureResponses();
  const accounts = Array.from({length:100},(_,i)=>{
    const slug = "p"+String(i).padStart(3,"0");
    return {slug,id:"id-"+slug,name:"Studio "+slug,niche:"Video",platforms:[],daily_target:1,
      produced_today:0,discovery:{mode:"MANUAL"},status:"ACTIVE"};
  });
  const requests: string[] = [], writes: string[] = [];
  const snapshot = {digest};
  data["/api/accounts"]=accounts;
  data["/api/ui/preferences"]={language:lang};
  await page.route("**/api/**",route=>{
    const req=route.request(), url=new URL(req.url()), path=url.pathname;
    if(req.method()!=="GET") {writes.push(path);return route.abort();}
    if(path==="/api/autopilot/accounts"){
      const start=accounts.findIndex(a=>a.slug===url.searchParams.get("after"))+1;
      const items=accounts.slice(start,start+20).map(a=>({...a,permissions:{read:true},
        jobs:[],errors:[],slots:[],daily_goal:0,social_profiles:[],profile_version:3,
        ...(withSchedule && ["p000","p001","p002","p003"].includes(a.slug) ? {
          status:a.slug==="p002" ? "PAUSED" : "ACTIVE",enabled:a.slug!=="p003",timezone:"UTC",
          slots:[{slot:1,time:"10:00",state:"CANCELLED",next:null},...(a.slug==="p001" ?
            [{slot:2,time:"11:00",state:"QUEUED",next:"2031-05-01T11:00:00Z"}] : [])],
          next_run_at:a.slug==="p001" ? "2031-05-01T11:00:00Z" : null,
          daily_goal:a.slug==="p001" ? 2 : a.slug==="p003" ? 0 : 1,
          spend:a.slug==="p001" ? 0 : null,budget_remaining:null,currency:a.slug==="p001"?"USD":null,
        } : {}),
        workflow_id:"plan",version_id:2,workflow_sha256:a.slug==="p000" ? null : snapshot.digest}));
      return route.fulfill({json:{schema:"factory.control/1",checked_at:new Date().toISOString(),
        items,next_after:start+20>=accounts.length ? null : items.at(-1)!.slug,paused:false}});
    }
    if(path.endsWith("/story-workflow")){
      requests.push(path);
      return route.fulfill({json:{current:pin,document:doc}});
    }
    return route.fulfill(path in data ? {json:data[path]} : {status:404,json:{}});
  });
  await page.setViewportSize({width,height:width<500 ? 780 : 960});
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.addInitScript(l=>localStorage.setItem("aicf.lang",l),lang);
  await page.goto("/?control=1");
  const center=page.locator(".kd-control");
  await expect(center.locator("article")).toHaveCount(100);
  const toggle=(slug:string)=>center.locator(".kd-line button").filter({hasText:slug});
  return {center,toggle,requests,writes,snapshot};
}

for (const [width, lang] of [[320,"ru"],[1440,"en"]] as const) {
  test("Control Center · exact saved story on demand · "+width,async({page})=>{
    const {center,toggle,requests,writes}=await monitor(page,lang,width);
    await toggle("p000").press("Enter");
    await expect(center.locator(".kd-inspect")).toContainText(/Не удалось проверить|not verified/);
    expect(requests).toEqual([]);
    const button=toggle("p099");
    await button.press("Space");
    const story=center.getByRole("region",{name:/^(Сохранённая схема|Saved workflow) · Studio p099$/});
    await expect(story.locator("li")).toHaveCount(7);
    await expect(story.locator("strong")).toBeInViewport();
    await expect(story).toContainText("Daily v2");
    await expect(story).toContainText("Studio sequence v1");
    await expect(story).toContainText(lang==="ru" ? "Профиль v3" : "Profile v3");
    await expect(story).not.toContainText("hidden topic");
    await expect(center.locator(".kd-inspect a[href$='/daily']")).toHaveAttribute("href","/a/p099/daily");
    expect(await story.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
    await story.locator("summary").press("Enter");
    await expect(story.getByText("SHA-256 · "+digest)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(button).toBeFocused();
    await expect(story).toHaveCount(0);
    expect(requests).toEqual(["/api/accounts/p099/social/daily/story-workflow"]);
    // Same plan, version and digest, but a response for the wrong account.
    await toggle("p098").press("Enter");
    await expect(center.locator(".kd-inspect [role=status]")).toContainText(/не совпадает|mismatch/);
    await expect(center).not.toContainText("Studio sequence");
    expect(writes).toEqual([]);
  });
}

test("Control Center · drop the old story when the snapshot changes",async({page})=>{
  await page.clock.install();
  const {center,toggle,snapshot,requests,writes}=await monitor(page,"en",1280);
  await toggle("p099").press("Enter");
  await expect(center.locator(".kd-story")).toBeVisible();
  snapshot.digest=digest.slice(0,63)+"b";
  await page.clock.fastForward(21000);
  await expect(center.locator(".kd-inspect")).toContainText("Binding mismatch");
  await expect(center.locator(".kd-story")).toHaveCount(0);
  expect(requests).toHaveLength(2);
  expect(writes).toEqual([]);
});

test("Control Center · no draft, stale profile, unknown lane or failed check shown as saved",async({page})=>{
  const {center,toggle}=await monitor(page,"en",1280);
  const cases=[
    {current:null,document:doc},
    {current:{...pin,version:3},document:doc},
    {current:pin,document:{...doc,profile_version:4}},
    {current:pin,document:{...doc,steps:[...doc.steps].reverse()}},
    null,
  ];
  await page.route("**/daily/story-workflow",route=>{
    const json=cases.shift();
    return route.fulfill(json ? {json} : {status:409,json:{}});
  });
  const button=toggle("p099");
  while(cases.length){
    await button.press("Enter");
    await expect(center.locator(".kd-inspect")).toContainText(/Binding mismatch|Could not verify/);
    await expect(center.locator(".kd-story")).toHaveCount(0);
    await button.press("Enter");
  }
});

test("Control Center · abort a pending read when switching accounts",async({page})=>{
  const {center,toggle}=await monitor(page,"en",1280);
  let release!: () => void;
  const waiting = new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/p099/social/daily/story-workflow",async route=>{
    await waiting;
    await route.fulfill({json:{current:pin,document:doc}});
  });
  const aborted=page.waitForEvent("requestfailed",req=>req.url().endsWith("/p099/social/daily/story-workflow"));
  await toggle("p099").press("Enter");
  await expect(center.locator(".kd-inspect")).toContainText("Checking");
  await toggle("p098").press("Enter");
  await expect(center.locator(".kd-inspect")).toContainText("Binding mismatch");
  release();
  await aborted;
  await expect(center).not.toContainText("Studio sequence");
});

test("Control Center · drop account details on a denied profile refresh", async ({page})=>{
  await page.clock.install();
  const {center,toggle,requests,writes}=await monitor(page,"en",1280);
  const selector=page.locator(".acct-select__control");
  await toggle("p099").press("Enter");
  await expect(center.locator(".kd-story")).toContainText("Studio sequence");
  // Control rows remain readable, but the account list no longer confirms identity.
  await page.route("**/api/accounts",route=>route.fulfill({status:403,json:{}}),{times:1});
  await page.clock.fastForward(10_300);
  await expect(selector).toBeDisabled();
  await expect(center.locator(".kd-story")).toHaveCount(0);
  await expect(center.getByRole("button",{name:"Ready videos · Studio p099"})).toHaveCount(0);
  await toggle("p098").press("Enter");
  await expect(center.locator(".kd-inspect")).toContainText("Daily workflow not verified");
  await page.clock.fastForward(10_300);
  await expect(selector).toBeEnabled();
  await expect(center.locator(".kd-story")).toHaveCount(0);
  expect(requests).toEqual(["/api/accounts/p099/social/daily/story-workflow"]);
  await toggle("p099").press("Enter");
  await expect(center.locator(".kd-story")).toContainText("Studio sequence");
  expect(requests).toEqual(Array(2).fill("/api/accounts/p099/social/daily/story-workflow"));
  expect(writes).toEqual([]);
});

for (const [width,lang] of [[320,"ru"],[1440,"en"]] as const){
  test("Control Center · cancelled Daily slot with a second time and pause · "+lang,async({page})=>{
    const ru=lang==="ru";
    const {center,toggle,writes}=await monitor(page,lang,width,true);
    const attention=center.getByRole("button",{name:ru?"Внимание · 3":"Attention · 3"});
    const row=(id:string)=>center.locator("article").filter({hasText:"Studio "+id});
    await attention.press("Enter");
    await expect(center.locator("article")).toHaveCount(3);
    await expect(row("p003")).toHaveCount(0);
    await expect(row("p000").locator(".kd-state")).toContainText(ru?"слот отменён":"slot cancelled");
    await expect(row("p002").locator(".kd-state")).toContainText(ru?"Пауза":"Paused");
    await expect(row("p001").locator(".kd-line")).toContainText("UTC");
    await toggle("p000").press("Enter");
    await expect(center.locator(".kd-inspect")).toContainText(ru?"Расходы / остаток · Нет данных":"Spent / remaining · Unknown");
    await expect(center.locator(".kd-inspect")).toContainText(ru?"Daily 10:00 · Отменена":"Daily 10:00 · Cancelled");
    await toggle("p001").press("Enter");
    await expect(center.locator(".kd-inspect")).toContainText("0 USD / —");
    await expect(center.locator(".kd-inspect")).toContainText(ru?"Daily 11:00 · В очереди":"Daily 11:00 · Queued");
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    expect(writes).toEqual([]);
  });
}
