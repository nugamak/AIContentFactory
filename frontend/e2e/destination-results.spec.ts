import { expect, test, type Page, type Route } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

async function open(page: Page, width: number, lang: string, wrongAccount=false, variants=false,
  ready?: (route: Route, data: unknown) => Promise<void>) {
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
    item_kind:"WHOLE_COMPOSITION",review_state:"APPROVED",poster_url:null,delivery:{mode:"MOCK",state:"COMPLETED"}});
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
  if(variants) {
    const current={...first,edit_id:"edit-3",edit_version_no:3,width:1080,height:1920,format:"mp4",
      project:{kind:"DAILY",id:"ep&x",title:"City lights"},review_state:"APPROVED",
      delivery:{mode:"MOCK",state:"QUEUED",job_id:"attempt-3"}};
    const previous={...current,edit_id:"edit-2",edit_version_no:2,review_state:"REJECTED",
      ready_at:"2026-12-21T09:30:00Z",delivery:{mode:"MOCK",state:"FAILED"}};
    const bad={...video("bad",20),edit_version_no:0,width:null,height:null,
      project:{kind:"RUN",id:"elsewhere",title:"Other project"},review_state:"NEW",
      delivery:{mode:"MOCK",state:"CONFIRMED",confirmed_at:"2026-12-22T11:00:00Z"}};
    const run={...current,item_kind:"CLIP_EDIT",project:{kind:"RUN",id:"run",title:"Run title"},review_state:null,
      delivery:{mode:"LIVE",state:"CONFIRMED",confirmed_at:null}};
    const post={...video("live",18),width:1920,height:1080,
      delivery:{mode:"LIVE",state:"CONFIRMED",confirmed_at:"2026-12-21T05:30:00Z"}};
    fixtures["/api/accounts/gaming/social/ready-videos"]={account_slug:"gaming",timezone:"Europe/Moscow",
      destinations:[channel("Alpha",[previous,current,current,bad]),channel("Beta",[run,post]),
        channel("Clips",[{...run,review_state:"APPROVED",delivery:{mode:"MOCK",state:"SCHEDULED",
          scheduled_at:"2026-12-24T11:35:00Z",job_id:"target"}}])]};
  }
  await page.route("**/api/**",route=>{
    const req=route.request(), path=new URL(req.url()).pathname;
    if(req.method()!=="GET") writes.push(path);
    if(path.includes("/approval-renders/")) reads.push(path);
    if(ready && path.endsWith("/social/ready-videos"))return ready(route,fixtures[path]);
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
    // Narrow layouts may scroll the whole page to bring the target into view.
    // Compare placement within the row, independent of the viewport offset.
    const placement=()=>card.evaluate(el=>{
      const box=el.getBoundingClientRect(), row=el.parentElement!.getBoundingClientRect();
      return [box.x-row.x,box.y-row.y,box.width,box.height];
    });
    await card.scrollIntoViewIfNeeded();
    await page.evaluate(()=>document.fonts.ready);
    const initial=await placement();
    await card.hover();
    expect(await placement()).toEqual(initial);
    expect(reads).toEqual([]);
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

for (const [width,lang] of [[320,"ru"],[1440,"en"]] as const) {
  test("FIXTURE retry just the ready videos read with the keyboard · "+lang, async ({page})=>{
    let calls=0, release!:()=>void;
    const hold=new Promise<void>(resolve=>{release=resolve;});
    const {reads,writes}=await open(page,width,lang,false,false,async(route,data)=>{
      if(++calls===1)return route.fulfill({status:503,json:{}});
      await hold;
      return route.fulfill({json:data});
    });
    const host=page.locator(".destinations");
    const retry=host.getByRole("button",{name:lang==="ru"?"Повторить":"Try again"});
    try {
      await expect(retry).toBeVisible();
      expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
      await retry.press("Enter");
      await expect(retry).toHaveAttribute("aria-busy","true");
      await page.keyboard.press("Enter");
      await expect(retry).toBeFocused();
      if(lang==="en")await host.locator("header a").focus();
    } finally {release();}
    await expect(host.locator(".dest-video").first()).toBeVisible();
    await expect(lang==="ru"?host.locator(".dest-content"):host.locator("header a")).toBeFocused();
    expect(calls).toBe(2);
    expect(reads).toEqual([]);
    expect(writes).toEqual([]);
  });
}

test("FIXTURE a denied refresh removes the exact preview and never auto-reopens it",async({page})=>{
  await page.clock.install();
  let calls=0;
  const {reads,writes}=await open(page,1440,"en",false,true,(route,data)=>
    ++calls===2?route.fulfill({status:403,json:{}}):route.fulfill({json:data}));
  const host=page.locator(".destinations");
  const card=host.locator(".dest-video").nth(1);
  await card.press("Enter");
  const review=host.locator('.dest-links a[href*="exportEdit=edit-2"]');
  await expect(review).toBeVisible();
  await expect.poll(()=>reads.length).toBeGreaterThan(0);
  await review.focus();
  await page.clock.fastForward(30_500);
  const retry=host.getByRole("button",{name:"Try again"});
  await expect(retry).toBeFocused();
  await expect(host.getByRole("alert")).toContainText("Check your access");
  await expect(host.locator(".dest-video,.dest-viewer")).toHaveCount(0);
  const before=reads.length;
  await retry.press("Enter");
  await expect(host.locator(".dest-content")).toBeFocused();
  await expect(card).toHaveAttribute("aria-expanded","false");
  await expect(host.locator(".dest-viewer")).toHaveCount(0);
  expect(reads).toHaveLength(before);
  expect(calls).toBe(3);
  await card.press("Enter");
  await expect(review).toHaveAttribute("href",
    "/a/gaming/review?run=run&clip=item-first&exportEdit=edit-2&exportMaster=first");
  expect(writes).toEqual([]);
});

for (const lang of ["ru","en"]) {
  test("FIXTURE edit variants stay distinct, Review and publication stay independent "+lang,async({page})=>{
    const ru=lang==="ru";
    const {writes,reads}=await open(page,1440,lang,false,true);
    const row=page.locator(".dest-row").first();
    const [current,previous,foreign]=[0,1,2].map(i=>row.locator(".dest-video").nth(i));
    await expect(row.locator(".dest-video")).toHaveCount(3);
    await expect(current.locator(".dest-spec")).toContainText("v3");
    await expect(current.locator(".dest-spec")).toContainText("9:16");
    await expect(current.locator(".dest-spec")).toContainText("MP4");
    await expect(current.locator(".dest-project")).toContainText("City lights");
    await expect(current).toContainText(ru?"Одобрено":"Approved");
    await expect(current).toContainText(ru?"Тест · В очереди":"Test · Queued");
    await expect(previous.locator(".dest-spec")).toContainText("v2");
    await expect(previous.locator(".dest-spec")).toContainText("9:16");
    await expect(previous).toContainText(ru?"Отклонено":"Rejected");
    await expect(previous).toContainText(ru?"Сбой публикации":"Delivery failed");
    await expect(foreign).not.toContainText("Other project");
    await expect(foreign).toContainText(ru?"Без решения":"Undecided");
    await expect(foreign).not.toContainText(/9:16|16:9|v0/);
    await expect(row).not.toContainText(/Опубликовано|Published/);
    expect(reads).toEqual([]);

    await current.press("Enter");
    const viewer=row.locator(".dest-viewer");
    await expect(viewer).toContainText("1080 × 1920");
    await expect(viewer).toContainText("MP4");
    await expect(viewer.getByRole("link",{name:"City lights"})).toHaveAttribute("href","/a/gaming/daily?entry=ep%26x");
    await expect(viewer.getByRole("link",{name:"Review"})).toHaveAttribute("href",
      "/a/gaming/review?run=run&clip=item-first&exportEdit=edit-3&exportMaster=first");
    await expect(viewer.getByRole("link",{name:ru?"Публикации":"Publications"})).toHaveAttribute("href",
      "/a/gaming/social#social-job-attempt-3");
    await previous.press("Enter");
    await expect(viewer).toContainText("v2");
    await expect(viewer).not.toContainText(ru?"Одобрено":"Approved");
    await expect(viewer.getByRole("link",{name:"Review"})).toHaveAttribute("href",
      "/a/gaming/review?run=run&clip=item-first&exportEdit=edit-2&exportMaster=first");
    await page.keyboard.press("Escape");
    await expect(previous).toBeFocused();
    await foreign.press("Space");
    await expect(viewer.locator("dl a")).toHaveCount(0);
    expect(writes).toEqual([]);
  });
}

test("FIXTURE never project an unconfirmed post or incomplete data as approval",async({page})=>{
  const {writes,reads}=await open(page,1024,"en",false,true);
  const channel=page.locator(".dest-row").nth(1);
  const card=channel.locator(".dest-video").first();
  await expect(card).toContainText("Unknown");
  await expect(card).not.toContainText(/Approved|Published/);
  await expect(channel.locator(".dest-video").nth(1)).toContainText("Published");
  await expect(channel.locator(".dest-video").nth(1)).toContainText("16:9");
  await card.press("Enter");
  await expect(channel.locator(".dest-details")).toContainText("Run title");
  await expect(channel.locator('a[href*="review"]')).toHaveCount(0);
  await expect.poll(()=>reads[0]).toBe("/api/accounts/gaming/content-items/item-first/approval-renders/first");
  await expect(channel.locator(".dest-viewer")).toContainText("File unavailable");
  const clips=page.locator(".dest-row").nth(2);
  await clips.locator(".dest-video").press("Enter");
  await expect(clips).toContainText("Test · Scheduled");
  await expect(clips.getByRole("link",{name:"Current clip in Review"})).toHaveAttribute("href",
    "/a/gaming/review?run=run&clip=item-first");
  expect(writes).toEqual([]);
});
