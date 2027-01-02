import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const root="/api/accounts/gaming/social/daily", assembly=root+"/entries/edition/assembly";
const path=assembly+"/workflow", studio="/a/gaming/workflow-studio?view=exports";
const pin={tool_id:"daily.finalize",connection_id:"ffmpeg-aac96",version:1,sha256:"c".repeat(64),
  source_job_id:"original",source_sha256:"d".repeat(64),audio_kbps:96,capability_sha256:"e".repeat(64)};
const selected=studio+"&entry=edition&version=1&sha256="+pin.sha256;
const review={run_id:"fixture-run",item_id:"fixture-clip-0",edit_version_id:"fixture-v1-0"};
const master="/a/gaming/review?run=fixture-run&clip=fixture-clip-0&exportEdit=fixture-v1-0&exportMaster=master1";

async function setup(page:Page, graphMode=false, lang="en") {
  const data=fixtureResponses();
  data["/api/ui/preferences"]={language:lang};
  const accounts=["gaming","food"].map(slug=>({slug,name:slug,id:slug+"-account",niche:"Studio",platforms:[],daily_target:1,produced_today:0,discovery:{mode:"MANUAL"},status:"ACTIVE"}));
  data["/api/accounts"]=accounts;
  const control={schema:"factory.control/1",checked_at:"2026-12-17T17:00:00Z",paused:false,next_after:null,
    items:accounts.map(a=>({...a,permissions:{read:true,bulk:false,publish:false},jobs:[],errors:[],slots:[],social_profiles:[],
      workflow_id:"other-story",version_id:85,workflow_sha256:"a".repeat(64),daily_goal:0}))};
  data["/api/autopilot/accounts"]=control;
  data[root]={entries:[{id:"edition",plan_name:"Boat",day:"2026-12-17",slot:1,run_id:"wrong-latest"}]};
  data["/api/accounts/food/social/daily"]={entries:[]};
  const item="/api/accounts/gaming/content-items/"+review.item_id;
  const render={state:"READY",edit_version_id:review.edit_version_id,artifact_id:"master1"};
  data[item+"/approval-render"]={approval_render:render,item_version:1};
  const inbox=data["/api/accounts/gaming/review/inbox"] as any;
  Object.assign(inbox.runs[0].items[0],{kind:"WHOLE_COMPOSITION",approval_render:render});
  const tool={...pin,readiness:"READY",external_calls:false,cost:{external_cost_micros:0,currency:"USD",unit:"run"}};
  data["/api/accounts/gaming/connections/tools"]={schema:"factory.tools/1",tools:[tool]};
  data[path]={versions:[{...pin,version:2,sha256:"f".repeat(64)},pin]};
  if(graphMode)data[path]={versions:[],sources:[{job_id:"original",sha256:pin.source_sha256,audio:"recorded_narration"}]};
  const output={sha256:"1".repeat(64),size_bytes:1500};
  const run={schema:"factory.run/1",account_slug:"gaming",account_id:accounts[0]!.id,
    workflow_id:"edition",node_id:pin.tool_id,...pin,attempts:0,run_id:null as string|null,state:"NOT_STARTED",
    output:null as typeof output|null,review:null as typeof review|null};
  const complete=()=>Object.assign(run,{attempts:1,run_id:"saved-job",state:"COMPLETED",output});
  const receipt={workflow:pin,...output,audio:"recorded_narration"};
  const posts:string[]=[], errors:string[]=[];
  page.on("pageerror",e=>{errors.push(e.message);console.error(e.message);});
  await page.addInitScript(language=>localStorage.setItem("aicf.lang",language),lang);
  await page.route("**/api/**",async route=>{
    const req=route.request(), url=new URL(req.url()), p=url.pathname;
    if(req.method()!=="GET") {
      posts.push(p);
      if(graphMode && p===path){
        const body=req.postDataJSON();
        expect(body).toMatchObject({confirmed:true,expected_version:0,source_job_id:"original",
          source_sha256:pin.source_sha256,capability_sha256:pin.capability_sha256,max_external_cost_usd_micros:0});
        expect(body.graph.nodes.map((n:{kind:string})=>n.kind)).toEqual(["assembly","finalize","review"]);
        expect(body.graph.edges).toHaveLength(2);
        // Stored node order need not match the execution order.
        const dataForView = {...body.graph, nodes: [...body.graph.nodes].reverse()};
        const saved={...pin,graph:{data:dataForView,audio_intent:"AUDIBLE"}};
        Object.assign(data[path]!,{versions:[saved]});
        return route.fulfill({json:saved});
      }
      if(p===path+"/run"){
        if(graphMode){
          expect(req.postDataJSON()).toEqual({version:1,sha256:pin.sha256,confirmed:true,max_external_cost_usd_micros:0,
            review:{audio_intent:"AUDIBLE",rights_confirmed:true}});
          complete();
          Object.assign(run,{review,graph_run:{job_id:"parent",state:"WAITING_RESOURCE",phase:"MASTER",master:null}});
          return route.abort();
        }
        expect(req.postDataJSON()).toEqual({version:1,sha256:pin.sha256,confirmed:true,max_external_cost_usd_micros:0});
        complete();
        // Simulate an accepted run whose response never arrived.
        return route.abort();
      }
      if(p===assembly+"/review"){
        expect(req.postDataJSON()).toEqual({job_id:"saved-job",sha256:output.sha256,audio_intent:"AUDIBLE",rights_confirmed:true});
        run.review=review;return route.fulfill({json:review});
      }
      return route.abort();
    }
    if(p===path+"/run"){
      expect(url.searchParams.get("sha256")).toBe(pin.sha256);
      expect(url.searchParams.get("version")).toBe("1");
      return route.fulfill({json:run});
    }
    if(p===assembly){
      expect(url.searchParams.get("job_id")).toBe("saved-job");
      return route.fulfill({json:{job_id:"saved-job",state:"COMPLETED",receipt}});
    }
    return route.fulfill(p in data?{json:data[p]}:{status:404,json:{}});
  });
  return {accounts,control,posts,run,complete,render,tool,receipt,errors};
}

for(const lang of ["ru","en"]) {
  test(`FIXTURE export version keeps the current account visible on narrow screens (${lang})`,async({page})=>{
    const {accounts,posts}=await setup(page,false,lang);
    accounts[0]!.name="Gaming RU";
    await page.setViewportSize({width:390,height:844});
    await page.goto(selected);
    const studio=page.locator("main.export-studio");
    const row=studio.locator(".export-version-line");
    const name=row.locator("bdi");
    await studio.getByRole("checkbox").press("Space");
    await page.keyboard.press("Tab");
    await expect(studio.getByRole("button",{name:lang==="ru"?"Запустить версию":"Run version"})).toBeFocused();
    await expect(name).toHaveText("Gaming RU");
    await expect(row).toContainText("v1 · FFmpeg · AAC 96 kb/s");
    await expect(row).toBeInViewport({ratio:1});

    await page.setViewportSize({width:761,height:844});
    await expect(name).toBeHidden();
    await page.setViewportSize({width:760,height:844});
    await expect(name).toBeVisible();
    await studio.getByRole("combobox",{name:lang==="ru"?"Аккаунт":"Account",exact:true}).press("End");
    await expect(page).toHaveURL("/a/food/workflow-studio?view=exports");
    await expect(row).toHaveCount(0);
    expect(posts).toEqual([]);
  });
}

test("FIXTURE long export account names wrap without hiding the version",async({page})=>{
  const {accounts}=await setup(page);
  const name="GamingStudio".repeat(4);
  accounts[0]!.name=name;
  await page.setViewportSize({width:320,height:640});
  await page.goto(selected);
  const row=page.locator(".export-version-line");
  await expect(row.locator("bdi")).toHaveText(name);
  await expect(row).toContainText("v1 · FFmpeg");
  await row.scrollIntoViewIfNeeded();
  await expect(row).toBeInViewport({ratio:1});
  expect(await row.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
});

test("FIXTURE control → explicit saved version, lost reply, exact Queue and Review",async({page})=>{
  const {posts,errors}=await setup(page);
  await page.goto("/");
  await page.getByRole("link",{name:"Control Center",exact:true}).click();
  await page.getByRole("link",{name:"Workflow Studio · gaming"}).click();
  await expect(page).toHaveURL(studio);
  await page.getByRole("combobox",{name:"Entry",exact:true}).selectOption("edition");
  await page.getByRole("combobox",{name:"Saved version",exact:true}).selectOption("1");
  await expect(page).toHaveURL(selected);
  const launch=page.getByRole("button",{name:"Run version"});
  await expect(launch).toBeDisabled();
  await page.getByLabel(/I hold the rights/).check();
  await launch.click();
  const queue=page.getByRole("link",{name:/Open export job/});
  await expect(queue).toHaveAttribute("href","/queue?account=gaming&job=saved-job");
  await expect(launch).toHaveCount(0);
  const send=page.getByRole("button",{name:"Send whole video to Review"});
  await expect(send).toBeDisabled();
  await page.getByLabel(/I confirm rights/).check();
  await send.click();
  const link=page.getByRole("link",{name:"Open master in Review"});
  await expect(link).toHaveAttribute("href",master);
  await page.reload();
  await expect(link).toHaveAttribute("href",master);
  await expect(send).toHaveCount(0);
  await page.getByRole("combobox",{name:"Account",exact:true}).selectOption("food");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=exports");
  await expect(queue).toHaveCount(0);
  await expect(link).toHaveCount(0);
  expect(posts).toEqual([path+"/run",assembly+"/review"]);
  expect(errors).toEqual([]);
});

for(const lang of ["ru","en"]) for(const width of [390,1440]) {
  test(`FIXTURE changed export source gives a keyboard route to the exact Daily entry (${lang}, ${width})`,async({page})=>{
    await page.setViewportSize({width,height:width===390?844:960});
    const {posts,errors}=await setup(page,false,lang);
    await page.route("**"+path+"/run",async route=>{
      if(route.request().method()!=="POST")return route.fallback();
      posts.push(path+"/run");
      return route.fulfill({status:409,json:{detail:{code:"CUT_OUTPUT_CHANGED",message:"CUT_OUTPUT_CHANGED"}}});
    });
    await page.goto(selected);
    const studio=page.locator("main.export-studio");
    const consent=studio.getByRole("checkbox");
    const launch=studio.getByRole("button",{name:lang==="ru"?"Запустить версию":"Run version"});
    await consent.press("Space");
    await page.keyboard.press("Tab");
    await expect(launch).toBeFocused();
    await page.keyboard.press("Enter");
    const alert=studio.getByRole("alert");
    await expect(alert).toContainText(lang==="ru"?"Запуск не принят. Исходная сборка изменилась или недоступна.":
      "Run not accepted. The source edit has changed or is unavailable.");
    await expect(alert.locator("code")).toHaveText("CUT_OUTPUT_CHANGED");
    await expect(alert).toBeFocused();
    await expect(alert).toBeInViewport({ratio:1});
    await expect(consent).not.toBeChecked();
    await expect(launch).toBeDisabled();
    await page.keyboard.press("Tab");
    const daily=alert.getByRole("link",{name:lang==="ru"?"Откройте выпуск в Daily":"Open the entry in Daily"});
    await expect(daily).toBeFocused();
    await expect(daily).toHaveAttribute("href","/a/gaming/daily?entry=edition");
    expect(posts).toEqual([path+"/run"]);
    expect(errors).toEqual([]);
  });
}

test("FIXTURE delayed export refusal respects focus moved to another control", async ({page}) => {
  const {posts, errors} = await setup(page, false, "en");
  let reply!: () => void;
  const gate = new Promise<void>(resolve => { reply = resolve; });
  await page.route("**"+path+"/run", async route => {
    if (route.request().method() !== "POST") return route.fallback();
    posts.push(path+"/run");
    await gate;
    return route.fulfill({status:409,json:{detail:{code:"CUT_OUTPUT_CHANGED",message:"CUT_OUTPUT_CHANGED"}}});
  });
  await page.goto(selected);
  const studio = page.locator("main.export-studio");
  const entry = studio.getByRole("combobox",{name:"Entry",exact:true});
  await studio.getByRole("checkbox").press("Space");
  await studio.getByRole("button",{name:"Run version"}).press("Enter");
  await expect.poll(() => posts.length).toBe(1);
  await entry.focus();
  await expect(entry).toBeFocused();
  reply();
  const alert = studio.getByRole("alert");
  await expect(alert.locator("code")).toHaveText("CUT_OUTPUT_CHANGED");
  await expect(entry).toBeFocused();
  await expect(studio.getByRole("checkbox")).not.toBeChecked();
  expect(posts).toEqual([path+"/run"]);
  expect(errors).toEqual([]);
});

test("FIXTURE stale or ambiguous selection, cross-account trace and paid connection fail closed",async({page})=>{
  const {posts,tool,run,control,errors}=await setup(page);
  for(const url of [selected.replace(pin.sha256,"f".repeat(64)),selected+"&version=1",studio+"&entry=edition&version=1"]){
    await page.goto(url);await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByRole("button",{name:"Run version"})).toHaveCount(0);
  }
  run.account_id="food-account";
  await page.goto(selected);
  await expect(page.getByText(/could not be verified against/)).toBeVisible();
  run.account_id="gaming-account";
  tool.cost.external_cost_micros=1;
  await page.reload();
  await expect(page.getByText(/Local connection unavailable/)).toBeVisible();
  tool.cost.external_cost_micros=0;
  control.paused=true;
  await page.reload();
  await expect(page.getByText(/Paused. Cannot start/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Run version"})).toBeDisabled();
  await expect(page.getByLabel(/I hold the rights/)).toBeDisabled();
  expect(posts).toEqual([]);
  expect(errors).toEqual([]);
});

for(const lang of ["en","ru"]) test(`FIXTURE status refresh rechecks the local FFmpeg connection before launch (${lang})`,async({page})=>{
  const {posts,errors,tool}=await setup(page,false,lang);
  const ru=lang==="ru";
  await page.setViewportSize({width:ru?320:1440,height:840});
  const host=page.locator(".export-studio");
  const refresh=host.getByRole("button",{name:ru?"Обновить статус":"Refresh status",exact:true});
  const consent=host.getByRole("checkbox");
  const start=host.getByRole("button",{name:ru?"Запустить версию":"Run version",exact:true});
  const alert=host.getByRole("alert");
  const tools="/api/accounts/gaming/connections/tools";
  const reads:string[]=[];
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  let hold=false;
  await page.route("**/api/**",async route=>{
    const req=route.request(), url=new URL(req.url());
    if(req.method()==="GET" && (url.pathname.endsWith("/connections/tools") || url.pathname===path+"/run")){
      reads.push(url.pathname);
      if(hold && url.pathname===tools)await gate;
    }
    return route.fallback();
  });
  tool.readiness="UNAVAILABLE";
  await page.goto(selected);
  await expect(alert).toContainText(ru?"Локальное подключение недоступно":"Local connection unavailable");
  await expect(start).toHaveCount(0);

  // The catalog request itself succeeded. Restoring FFmpeg must not require a page reload.
  tool.readiness="READY";
  await refresh.press("Enter");
  await expect(consent).toBeEnabled();
  await expect(consent).not.toBeChecked();
  await expect(refresh).toBeFocused();
  await consent.press("Space");
  await expect(start).toBeEnabled();
  hold=true;
  tool.cost.external_cost_micros=1;
  try {
    await refresh.focus();
    await page.keyboard.down("Enter");
    await page.keyboard.down("Enter");
    await page.keyboard.up("Enter");
    await expect.poll(()=>reads.length).toBe(6);
    await expect(host.locator('button[aria-busy="true"]')).toBeFocused();
    await expect(start).toBeDisabled();
    await expect(consent).toBeDisabled();
  } finally {release();}
  await expect(alert).toBeVisible();
  await expect(start).toHaveCount(0);
  await expect(consent).toHaveCount(0);
  await expect(refresh).toBeFocused();

  tool.cost.external_cost_micros=0;
  await refresh.press("Enter");
  await expect(consent).toBeEnabled();
  await expect(consent).not.toBeChecked();
  await expect(start).toBeDisabled();
  await expect(page).toHaveURL(selected);
  expect(reads).toEqual(Array(4).fill([path+"/run",tools]).flat());
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  expect([...posts,...errors]).toEqual([]);
});

for(const lang of ["en","ru"]) test(`FIXTURE status refresh recovers only failed export reads (${lang})`,async({page})=>{
  const {posts,complete,run,errors}=await setup(page,false,lang);
  const ru=lang==="ru";
  await page.setViewportSize({width:ru?390:1440,height:840});
  const tools="/api/accounts/gaming/connections/tools";
  const approval="/api/accounts/gaming/content-items/"+review.item_id+"/approval-render";
  const calls:string[]=[];
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/**",async route=>{
    const req=route.request(), url=new URL(req.url());
    if(req.method()==="GET" && [tools,assembly,approval].includes(url.pathname)){
      const first=!calls.includes(url.pathname);
      calls.push(url.pathname);
      if(first)return route.fulfill({status:503,json:{detail:"PRIVATE_ERROR"}});
      if(url.pathname===assembly)await pending;
    }
    return route.fallback();
  });
  const host=page.locator(".export-studio");
  const alert=host.getByRole("alert");
  const refresh=host.getByRole("button",{name:ru?"Обновить статус":"Refresh status",exact:true});
  await page.goto(selected);
  await expect(alert).toContainText(ru?"Не удалось проверить FFmpeg":"Could not check FFmpeg");
  await refresh.press("Enter");
  await expect(host.getByRole("checkbox")).not.toBeChecked();
  await expect(refresh).toBeFocused();
  complete();
  run.review=review;
  await refresh.press("Enter");
  await expect(alert).toContainText(ru?"Не удалось загрузить данные сборки":"Could not load edit details");
  await page.keyboard.down("Enter");
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");
  await expect.poll(()=>calls.length).toBe(4);
  await expect(host.locator('button[aria-busy="true"]')).toBeFocused();
  release();
  await expect(alert).toContainText(ru?"Не удалось загрузить статус мастера":"Could not load the Review master status");
  await expect(host).not.toContainText("PRIVATE_ERROR");
  const target=host.locator('a[href^="/a/gaming/review?"]');
  await expect(target).toHaveCount(0);
  await refresh.press("Enter");
  await expect(target).toHaveAttribute("href",master);
  await expect(refresh).toBeFocused();
  await expect(page).toHaveURL(selected);
  expect(calls).toEqual([tools,tools,assembly,assembly,approval,approval]);
  expect([...posts,...errors]).toEqual([]);
});

for(const lang of ["ru","en"]) test(`FIXTURE Review confirms the exact export independently from the edit (${lang})`,async({page})=>{
  const {posts,complete,run,receipt,errors}=await setup(page,false,lang);
  complete();
  run.review=review;
  const job="01K00000000000000000000001";
  const version={...pin,version:2,sha256:"f".repeat(64)};
  const url=studio+"&entry=edition&version=2&sha256="+version.sha256;
  await page.route("**"+path+"/run?*",route=>{
    expect(route.request().method()).toBe("GET");
    expect(new URL(route.request().url()).search).toBe("?version=2&sha256="+version.sha256);
    return route.fulfill({json:{...run,...version,run_id:job}});
  });
  await page.route("**"+assembly+"?job_id="+job,route=>route.fulfill({
    json:{job_id:job,state:"COMPLETED",receipt:{...receipt,workflow:version}}
  }));
  await page.route("**/api/queue/jobs?*",route=>route.fulfill({json:{jobs:[{
    id:job,stage:"creative.daily.assembly",account_id:run.account_id,resource_class:"CPU",
    state:"COMPLETED",attempts:1,max_attempts:4,created_at:"2026-12-01T12:00:00Z",
    updated_at:"2026-12-01T12:00:00Z",result:null,last_error:null
  }]}}));
  await page.setViewportSize({width:320,height:820});
  // Keep the synthetic player loading. Real MP4 playback belongs to the installed test.
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/approval-renders/master1",async route=>{await pending;await route.abort();});
  try {
    await page.goto(url);
    const queue=page.locator('a[href="/queue?account=gaming&job='+job+'"]');
    const link=page.locator('a[href^="/a/gaming/review?"]');
    await queue.press("Enter");
    const details=page.locator(".queue-job-details");
    await expect(details).toContainText(job);
    const pane=page.locator(".queue-job-table");
    await expect(pane.locator('[title="COMPLETED"]')).toBeInViewport();
    await expect(pane).toContainText(lang==="ru"?"Сборка Daily":"Daily assembly");
    expect(await pane.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
    await expect(details).toContainText("Workflow Studio");
    await expect(details).not.toContainText(lang==="ru"?"Результата пока нет":"No result yet");
    await page.goBack();
    await expect(queue).toBeFocused();
    await link.press("Enter");
    await expect(page).toHaveURL(master);
    const origin=page.locator(".review-export-origin");
    await expect(origin).toContainText(lang==="ru"?"Экспорт v2":"Export v2");
    await expect(origin).toContainText(lang==="ru"?"Монтаж v1":"Edit v1");
    await expect(page.locator(".review-run select")).toHaveValue(review.run_id);
    const viewing=page.locator(".review-playback-context > p:not(.review-export-origin)");
    const download=page.locator(".review-playback-context a[download]");
    await expect(viewing).toBeFocused();
    await expect(viewing).toBeInViewport();
    await page.keyboard.press("Tab");
    await expect(download).toBeFocused();
    await expect(download).toHaveAttribute("href", /\/approval-renders\/master1$/);
    await page.goBack();
    await expect(link).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(origin).toBeVisible();
    await page.reload();
    await expect(origin).toBeVisible();
    await expect(viewing).not.toBeFocused();
    await expect(download).not.toBeFocused();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
    // The history hint is not authoritative. A different item cannot inherit this label.
    run.review={...review,item_id:"other-item"};
    const read=page.waitForResponse(r=>new URL(r.url()).pathname===path+"/run");
    await page.reload();
    await read;
    await expect(page.locator(".review-playback-context")).toBeVisible();
    await expect(origin).toHaveCount(0);
    await page.goto(master);
    await expect(page.locator(".review-player-panel video")).toBeVisible();
    await expect(origin).toHaveCount(0);
    expect(posts).toEqual([]);
    expect(errors).toEqual([]);
  } finally {release();}
});

for(const lang of ["ru","en"]) test(`FIXTURE Daily job opens just its confirmed Review master (${lang})`,async({page})=>{
  const {posts,complete,run,render,errors}=await setup(page,false,lang);
  complete();
  run.review=review;
  const job=run.run_id!;
  const queueUrl="/queue?account=gaming&job="+job;
  const target=page.locator('a[href="'+queueUrl+'"]');
  // The fixture only has metadata. A missing MP4 correctly hides the label in Review.
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve});
  await page.route("**/approval-renders/master1",async route=>{await pending;await route.abort();});
  const details=page.locator(".queue-job-details");
  const open=details.locator('a[href^="/a/gaming/review?"]');
  let checks=0;
  let fail=false;
  let hold=false;
  let reply!:()=>void;
  const pendingFailure=new Promise<void>(resolve=>{reply=resolve;});
  await page.route("**"+path+"/run?*",async route=>{
    expect(route.request().method()).toBe("GET");
    checks++;
    if(hold)await pendingFailure;
    return route.fulfill(fail ? {status:503,json:{}} : {json:run});
  });
  const queued={id:job,stage:"creative.daily.assembly",account_id:run.account_id,resource_class:"CPU",
    state:"COMPLETED",attempts:1,max_attempts:4,created_at:"2026-12-01T12:00:00Z",
    updated_at:"2026-12-01T12:00:00Z",result:null,last_error:null};
  await page.route("**/api/queue/jobs?*",route=>route.fulfill({json:{jobs:[queued]}}));
  await page.setViewportSize({width:lang==="ru"?320:1440,height:840});
  await page.goto(selected);
  await expect(page.locator('a[href="'+master+'"]')).toBeVisible();
  fail=true;
  await target.press("Enter");
  await expect(details.getByRole("alert")).toBeVisible();
  await expect(open).toHaveCount(0);
  const retry=details.getByRole("button",{name:lang==="ru"?"Проверить ещё раз":"Check again"});
  const failedChecks=checks;
  // Seeing a GET start does not mean its 503 has reached the page. Wait for
  // the pending state before checking focus on the newly mounted retry.
  hold=true;
  try {
    await retry.press("Enter");
    await expect.poll(()=>checks).toBe(failedChecks+1);
    await expect(details.getByText(lang==="ru"?"Проверяем версию…":"Checking version…")).toBeVisible();
    await expect(open).toHaveCount(0);
    await page.keyboard.press("Enter");
    expect(checks).toBe(failedChecks+1);
  } finally {hold=false;reply();}
  await expect(retry).toBeFocused();
  await expect(retry).toBeEnabled();
  fail=false;
  await retry.press("Enter");
  await expect(open).toHaveAttribute("href",master);
  expect(checks).toBe(failedChecks+2);
  await expect(open).toBeFocused();
  await expect(details.getByRole("link",{name:/Workflow Studio/})).toHaveAttribute("href",selected);
  await open.press("Enter");
  await expect(page).toHaveURL(master);
  try {
    await expect(page.locator(".review-export-origin")).toContainText(lang==="ru"?"Экспорт v1":"Export v1");
    await page.goBack();
  } finally {release();}
  await expect(open).toBeFocused();
  await page.goBack();
  await expect(target).toBeFocused();
  await target.press("Enter");
  await expect(open).toHaveAttribute("href",master);
  // Reload preserves the pin, but starts a fresh tab-local keyboard history.
  await page.reload();
  await expect(open).toHaveAttribute("href",master);

  await page.route("**/approval-render",route=>route.fulfill({status:503,json:{}}),{times:1});
  await page.reload();
  await expect(details.getByRole("alert")).toContainText(lang==="ru"?"мастера":"master");
  await expect(open).toHaveCount(0);
  await retry.press("Enter");
  await expect(open).toBeFocused();
  await expect(open).toHaveAttribute("href",master);

  // Decline a replaced edit, a different job or account, and an unpinned Queue URL.
  render.edit_version_id="other-edit";
  await page.reload();
  await expect(details.getByRole("alert")).toBeVisible();
  await expect(open).toHaveCount(0);
  render.edit_version_id=review.edit_version_id;
  run.run_id="other-job";
  await page.reload();
  await expect(details.getByRole("alert")).toBeVisible();
  await expect(open).toHaveCount(0);
  run.run_id=job;
  const last=checks;
  queued.account_id="food-account";
  await page.reload();
  await expect(details).toContainText("Workflow Studio");
  await expect(open).toHaveCount(0);
  expect(checks).toBe(last);
  queued.account_id=run.account_id;
  // Navigating to the current URL is a reload in Chromium and retains history state.
  await page.goto("/queue");
  await page.goto(queueUrl);
  await expect(details).toContainText("Workflow Studio");
  await expect(open).toHaveCount(0);
  expect(checks).toBe(last);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE completed version rejects mismatched receipt and replaced master",async({page})=>{
  const {posts,complete,run,receipt,render,errors}=await setup(page);
  complete();
  run.review=review;
  receipt.sha256="0".repeat(64);
  await page.goto(selected);
  await expect(page.getByText("Edit not verified.")).toBeVisible();
  await expect(page.getByRole("link",{name:"Open master in Review"})).toHaveCount(0);
  render.artifact_id="different";
  await page.goto(master);
  await expect(page.getByText(/The selected edit or master is unavailable/)).toBeVisible();
  await expect(page.locator("video")).toHaveCount(0);
  expect(posts).toEqual([]);
  expect(errors).toEqual([]);
});

test("FIXTURE board → durable graph, consent, exact master only and read-only recovery",async({page})=>{
  const {posts,run,render,errors}=await setup(page,true);
  await page.goto("/a/gaming/workflow-studio");
  await page.getByRole("button",{name:"Daily → Review graph"}).click();
  await page.getByRole("button",{name:"Check",exact:true}).click();
  await page.getByLabel("Daily entry").selectOption("edition");
  await page.getByLabel("Source edit").selectOption("original");
  const save=page.getByRole("button",{name:"Save graph to account"});
  await expect(save).toBeDisabled();
  await page.getByLabel(/I confirm rights to the selected/).check();
  await save.click();
  await page.getByRole("link",{name:"Open saved graph"}).click();
  await expect(page).toHaveURL(selected);
  await page.getByLabel(/I hold the rights/).check();
  const launch=page.getByRole("button",{name:"Run graph to Review"});
  await expect(launch).toBeDisabled();
  await page.getByLabel(/I confirm rights to the whole/).check();
  await launch.click();
  await expect(page.getByRole("link",{name:/Review handoff job/})).toHaveAttribute("href","/queue?account=gaming&job=parent");
  await expect(page.getByRole("status").filter({hasText:"Export · Completed"})).toBeVisible();
  await expect(page.getByRole("status").filter({hasText:"Review · Waiting resource · Master render"})).toBeVisible();
  const open=page.getByRole("link",{name:"Open master in Review"});
  await expect(open).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Send whole video to Review"})).toHaveCount(0);
  Object.assign(run,{graph_run:{job_id:"parent",state:"COMPLETED",phase:"READY",master:"master1"}});
  render.artifact_id="unrelated";
  await page.reload();
  await expect(page.getByText("Review version could not be verified.")).toBeVisible();
  await expect(open).toHaveCount(0);
  const show=page.getByRole("button",{name:"Show run graph"});
  const map=page.locator("dialog.wf-run-map");
  await show.press("Enter");
  await expect(map.locator(".wf-tile")).toHaveCount(3);
  await expect(map.locator(".wf-edit-tools, .wf-add, input[type=file]")).toHaveCount(0);
  for (const [i,kind] of ["assembly","finalize","review"].entries()) {
    const tile = map.locator(".wf-tile").nth(i);
    await expect(tile).toHaveAttribute("data-kind", kind);
    await expect(tile.locator("small").first()).toHaveText("0" + (i + 1));
  }
  await expect(map.locator(".wf-media")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(show).toBeFocused();
  render.artifact_id="master1";
  await page.reload();
  await expect(open).toHaveAttribute("href",master);
  await page.setViewportSize({width:390,height:844});
  await show.press("Enter");
  await expect(map).toContainText("gaming · v1");
  await expect(map.locator('[data-kind="review"]')).toHaveAttribute("data-state","done");
  await expect(map.locator('[data-kind="review"] a')).toHaveAttribute("href","/queue?account=gaming&job=parent");
  await expect(map.getByRole("button",{name:"Play · Master · v1"})).toBeVisible();
  await expect(map.getByRole("button",{name:"Play · Master · v1"})).toBeInViewport();
  await expect(map.locator(".wf-canvas")).toHaveAttribute("data-portrait","true");
  await expect(map.locator("video,.wf-signal,[data-handoff]")).toHaveCount(0);
  await page.route("**/api/queue/jobs?*",route=>route.fulfill({json:{jobs:[{
    id:"parent",stage:"creative.daily.export_review",account_id:run.account_id,resource_class:"CPU",
    state:"COMPLETED",attempts:2,max_attempts:4,created_at:"2026-12-01T12:00:00Z",
    updated_at:"2026-12-01T12:00:00Z",result:{phase:"READY",master:"untrusted"},last_error:null
  }]}}));
  await map.locator('[data-kind="review"] a').press("Enter");
  const task=page.locator(".queue-job-table");
  await expect(task).toContainText("Daily export");
  await expect(task).not.toContainText("untrusted");
  await expect(task.getByRole("link",{name:"Open master in Review"})).toHaveAttribute("href",master);
  expect(await task.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.goBack();
  const handoff=page.getByRole("link",{name:"Review handoff job v1"});
  await expect(handoff).toBeFocused();
  await handoff.press("Enter");
  await expect(task.getByRole("link",{name:"Open master in Review"})).toHaveAttribute("href",master);
  Object.assign(run,{graph_run:{job_id:"another-job",state:"COMPLETED",phase:"READY",master:"master1"}});
  await page.reload();
  await expect(task.getByRole("alert")).toBeVisible();
  await expect(task.locator('a[href*="/review?"]')).toHaveCount(0);
  Object.assign(run,{graph_run:{job_id:"parent",state:"COMPLETED",phase:"READY",master:"master1"}});
  await page.goBack();
  await page.setViewportSize({width:1440,height:900});
  await page.getByRole("button",{name:"Open a copy in the builder"}).click();
  await expect(page.getByRole("button",{name:"Check",exact:true})).toBeVisible();
  expect(posts).toEqual([path,path+"/run"]);
  expect(errors).toEqual([]);
});

for (const scheduled of [false,true]) test("FIXTURE topic graph pins the account and opens only the bound master after a lost response "+(scheduled?"(scheduled)":"(now)"),async({page})=>{
  const {control,posts,render,errors}=await setup(page);
  const a=control.items[0]!;
  const route=root+"/story-workflow/graphs";
  const topic="Лиса на лесной тропе";
  const plan={name:"Winter",id:"plan",version:4,sha256:"8".repeat(64)};
  const history={account_id:a.id,timezone:"UTC",profile_version:0,plans:[plan],versions:[] as object[]};
  let saved:Record<string,unknown>={}, started=false,ready=false;
  await page.route("**/story-workflow/graphs**",async r=>{
    const req=r.request(),url=new URL(req.url());
    if(req.method()==="POST"){
      posts.push(url.pathname);
      const b=req.postDataJSON();
      if(url.pathname===route) {
        expect(b).toMatchObject({plan_id:plan.id,plan_version:4,plan_sha256:plan.sha256,expected_version:0,max_external_cost_usd_micros:0});
        expect(b.graph.nodes.map((n:{kind:string})=>n.kind)).toEqual(["idea","script","frames","video","voice","edit","review"]);
        expect(b.graph.nodes[0].note).toBe(topic);
        expect(b.graph.nodes[1].setting).toBe("2");
        expect(b.graph.nodes[3].setting).toBe("1");
        saved={id:b.graph.flow_id,version:1,sha256:pin.sha256};
        const v={...saved,graph:b.graph,account_id:a.id,topic,plan,day:b.day,timezone:"UTC",voice:"piper-denis-ru/1"};
        history.versions.push(v);
        return r.fulfill({json:v});
      }
      expect(url.pathname).toBe(route+(scheduled?"/schedule":"/run"));
      expect(b).toEqual({...(scheduled?{local_time:"13:20"}:{}),pin:saved,confirmed:true,rights_confirmed:true,max_external_cost_usd_micros:0});
      started=true;
      return r.abort();
    }
    if(url.pathname===route) return r.fulfill({json:history});
    expect(url.searchParams.get("id")).toBe(saved.id);
    expect(url.searchParams.get("sha256")).toBe(pin.sha256);
    return r.fulfill({json:{schema:"studio-episode-run/1",account_id:a.id,slug:"gaming",pin:saved,
      local_session:true,state:"NOT_STARTED",children:[],job_id:null,...(scheduled && started && !ready ?
        {state:"QUEUED",awaiting_time:true,scheduled_at:"2026-12-21T13:20:00+00:00",local_time:"13:20",job_id:"topic-job",entry_id:"edition"}
        : started && !ready ? {state:"WAITING_RESOURCE",phase:"SCENES",reason:"EPISODE_WAITING_SCENES",job_id:"topic-job",entry_id:"edition"} : started?{state:"COMPLETED",phase:"READY",
        job_id:"topic-job",entry_id:"edition",recordings:3,master:"master1",master_sha256:"6".repeat(64),review}:{})}});
  });
  await page.goto("/a/gaming/workflow-studio");
  await page.getByRole("button",{name:"Episode from topic"}).click();
  await page.locator('.wf-tile[data-kind="idea"]').click();
  await page.getByLabel("What is your video about?").fill(topic);
  await page.getByRole("button",{name:"Check",exact:true}).click();
  const plans=page.getByLabel("Daily plan");
  await plans.selectOption({index:1});
  await expect(page.getByText("Winter · v4 · 888888888888",{exact:true})).toBeVisible();
  expect(await plans.evaluate(el=>{
    const css=getComputedStyle(el);
    return el.clientHeight-parseFloat(css.paddingTop)-parseFloat(css.paddingBottom)>=parseFloat(css.fontSize);
  })).toBe(true);
  await page.getByRole("button",{name:"Save episode"}).click();
  await page.getByRole("link",{name:"Open episode"}).click();
  const launch=page.getByRole("button",{name:"Run to Review"});
  await expect(launch).toBeDisabled();
  await page.getByRole("checkbox",{name:/confirm rights/}).check();
  if(scheduled){
    await page.getByLabel("Schedule a start time").check();
    const later=page.getByRole("button",{name:"Schedule episode"});
    const consent=page.getByRole("checkbox",{name:/confirm rights/});
    await expect(consent).not.toBeChecked();
    await expect(later).toBeDisabled();
    await page.getByLabel("Start time",{exact:true}).fill("12:30");
    await consent.check();
    await page.getByLabel("Start time",{exact:true}).fill("13:20");
    await expect(later).toBeDisabled();
    await consent.check();
    await later.click();
    await expect(page.getByText("Scheduled.",{exact:false})).toBeVisible();
    await page.reload();
    await expect(page.getByText(/13:20 · UTC/)).toBeVisible();
    await expect(later).toHaveCount(0);
  }else await launch.click();
  await expect(page.getByRole("link",{name:"Open job in Queue"})).toHaveAttribute("href","/queue?account=gaming&job=topic-job");
  if (!scheduled) await expect(page.getByText(/Wan video takes/)).toBeVisible();
  await expect(page.getByText(/EPISODE_WAITING_/)).toHaveCount(0);
  ready=true;
  await page.reload();
  const link=page.getByRole("link",{name:"Open master in Review"});
  await expect(link).toHaveAttribute("href",master);
  await page.reload();
  await expect(link).toHaveAttribute("href",master);
  render.artifact_id="different";
  await page.reload();
  await expect(page.getByText("Review version could not be verified.")).toBeVisible();
  await expect(link).toHaveCount(0);
  expect(posts).toEqual([route,route+(scheduled?"/schedule":"/run")]);
  expect(errors).toEqual([]);
});

for (const lang of ["ru","en"]) {
  test("FIXTURE retry reads the chosen export once without running it · "+lang, async ({page})=>{
    const {complete,run,posts,errors}=await setup(page,false,lang);
    complete();
    run.review=review;
    await page.setViewportSize({width:lang==="ru"?320:1440,height:844});
    const target=selected+"&before=2026-12-18";
    let versions=0, traces=0;
    let resume!:()=>void;
    const pending=new Promise<void>(resolve=>{resume=resolve;});
    await page.route("**/api/**",async route=>{
      const url=new URL(route.request().url());
      if (url.pathname===root) expect(url.searchParams.get("before")).toBe("2026-12-18");
      if (url.pathname===path) {
        if (++versions===1) return route.fulfill({status:503,json:{detail:"PRIVATE_ERROR"}});
        await pending;
      }
      if (url.pathname===path+"/run") traces++;
      return route.fallback();
    });
    await page.goto(target);
    const host=page.locator(".export-studio");
    const retry=host.getByRole("button",{name:lang==="ru"?"Повторить":"Try again"});
    await expect(host.getByRole("alert")).toContainText(/загрузить версии|load export versions/);
    await expect(host).not.toContainText(/SHA-256|PRIVATE_ERROR/);
    await retry.press("Enter");
    await expect(retry).toBeDisabled();
    await page.keyboard.press("Enter");
    await expect.poll(()=>versions).toBe(2);
    expect(traces).toBe(0);
    await expect(host.locator(".export-meta")).toHaveCount(0);
    resume();
    const version=host.getByRole("combobox").last();
    await expect(version).toHaveValue("1");
    await expect(version).toBeFocused();
    await expect(host.locator('a[href^="/a/gaming/review?"]')).toHaveAttribute("href",master);
    await expect(host.locator('a[href^="/queue?"]')).toHaveAttribute("href","/queue?account=gaming&job=saved-job");
    await expect(page).toHaveURL(target);
    expect([versions,traces]).toEqual([2,1]);
    expect([...posts,...errors]).toEqual([]);
  });
}

test("FIXTURE failed access poll drops cached entries and rechecks membership before showing a pin",async({page})=>{
  const {posts,errors}=await setup(page);
  await page.clock.install();
  let snapshots=0,entries=0,versions=0;
  let resume!:()=>void;
  const pending=new Promise<void>(resolve=>{resume=resolve;});
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if (url.pathname==="/api/autopilot/accounts" && ++snapshots===2)
      return route.fulfill({status:503,json:{}});
    if (url.pathname===root && ++entries>1) {
      await pending;
      return route.fulfill({json:{entries:[]}});
    }
    if (url.pathname===path) versions++;
    return route.fallback();
  });
  await page.goto(selected);
  const host=page.locator(".export-studio");
  await expect(host.getByRole("button",{name:"Run version"})).toBeVisible();
  await host.getByLabel("Saved version").focus();
  await page.clock.fastForward(20500);
  const retry=host.getByRole("button",{name:"Try again"});
  await expect(retry).toBeFocused();
  await expect(host).not.toContainText("Boat");
  await page.keyboard.press("Space");
  await expect.poll(()=>entries).toBe(2);
  await expect(host.getByRole("combobox",{name:"Account",exact:true})).toBeFocused();
  await expect(host).not.toContainText("Boat");
  await expect(host.locator(".export-meta")).toHaveCount(0);
  resume();
  await expect(host.getByRole("alert")).toContainText("Entry unavailable");
  expect([snapshots,entries,versions]).toEqual([3,2,1]);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE switch accounts while retrying a denied Daily read",async({page})=>{
  const {posts,errors}=await setup(page);
  let entries=0,versions=0;
  let resume!:()=>void;
  const pending=new Promise<void>(resolve=>{resume=resolve;});
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if (url.pathname===root) {
      if (++entries===1) return route.fulfill({status:403,json:{detail:"PRIVATE_ERROR"}});
      await pending;
    }
    if (url.pathname===path) versions++;
    return route.fallback();
  });
  await page.goto(selected);
  const host=page.locator(".export-studio");
  await expect(host.getByRole("alert")).toContainText("Check your access");
  await expect(host).not.toContainText(/PRIVATE_ERROR|SHA-256/);
  await host.getByRole("button",{name:"Try again"}).press("Enter");
  await expect.poll(()=>entries).toBe(2);
  await host.getByRole("combobox",{name:"Account",exact:true}).selectOption("food");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=exports");
  resume();
  await expect(host).toContainText("Prepare an entry");
  await expect(host).not.toContainText(/Boat|PRIVATE_ERROR/);
  expect(versions).toBe(0);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE malformed history, then a different digest, never read the run", async ({page})=>{
  const {posts,errors}=await setup(page);
  let versions=0,traces=0;
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if (url.pathname===path) {
      const wrong={...pin,sha256:"e".repeat(64)};
      return route.fulfill({json:{versions:++versions===1?[pin,pin]:[wrong]}});
    }
    if (url.pathname===path+"/run") traces++;
    return route.fallback();
  });
  await page.goto(selected);
  const host=page.locator(".export-studio");
  await expect(host.getByRole("alert")).toContainText("incomplete data");
  await host.getByRole("button",{name:"Try again"}).press("Enter");
  await expect(host.getByRole("alert")).toContainText("SHA-256 mismatch");
  await expect(host.getByRole("button",{name:"Try again"})).toHaveCount(0);
  await expect(host.getByLabel("Saved version")).toHaveValue("");
  await expect(page).toHaveURL(selected);
  expect(traces).toBe(0);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE reset ambiguous export and keep focus moved during a retry",async({page})=>{
  const {posts,errors}=await setup(page);
  let entries=0,versions=0;
  let resume!:()=>void;
  const wait=new Promise<void>(resolve=>{resume=resolve;});
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if (url.pathname===root) {
      if (++entries===1) return route.fulfill({status:404,json:{}});
      await wait;
    }
    if (url.pathname===path) versions++;
    return route.fallback();
  });
  await page.goto(selected+"&entry=other");
  const host=page.locator(".export-studio");
  await expect(host.getByRole("alert")).toContainText("Check the export link");
  expect(entries).toBe(0);
  await host.getByRole("link",{name:"Choose an entry"}).press("Enter");
  await expect(page).toHaveURL(studio);
  await expect(host.getByRole("alert")).toContainText("Data unavailable");
  await host.getByRole("button",{name:"Try again"}).focus();
  await page.keyboard.down("Enter");
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");
  await expect.poll(()=>entries).toBe(2);
  const account=host.getByRole("combobox",{name:"Account",exact:true});
  await account.focus();
  resume();
  await expect(host.getByRole("combobox",{name:"Entry",exact:true})).toHaveValue("");
  await expect(account).toBeFocused();
  expect([entries,versions]).toEqual([2,0]);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE rejected date leads to recent entries without selecting a version",async({page})=>{
  const {posts,errors}=await setup(page);
  const dates:(string|null)[]=[];
  let versions=0;
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if (url.pathname===root) {
      const before=url.searchParams.get("before");
      dates.push(before);
      if (before) return route.fulfill({status:422,json:{detail:"PRIVATE_ERROR"}});
    }
    if (url.pathname===path) versions++;
    return route.fallback();
  });
  await page.goto(selected+"&before=bad");
  const host=page.locator(".export-studio");
  await expect(host.getByRole("alert")).toContainText("Check the date");
  await expect(host).not.toContainText(/PRIVATE_ERROR|SHA-256/);
  await host.getByRole("link",{name:"Recent entries"}).press("Enter");
  await expect(page).toHaveURL(studio);
  await expect(host).toContainText("Boat");
  await expect(host.getByRole("combobox",{name:"Entry",exact:true})).toHaveValue("");
  expect(dates).toEqual(["bad",null]);
  expect(versions).toBe(0);
  expect([...posts,...errors]).toEqual([]);
});

const episodes="/a/gaming/workflow-studio?view=episodes";
const graphs=root+"/story-workflow/graphs";
const episodePin={id:"morning",version:2,sha256:"8".repeat(64)};
const episodeUrl=episodes+"&id=morning&version=2&sha256="+episodePin.sha256;
const episode={...episodePin,account_id:"gaming-account",day:"2026-12-30",timezone:"UTC",topic:"Северный лес",
  graph:{revision:7,flow_id:episodePin.id},voice:"piper-denis-ru/1",
  plan:{name:"Winter",id:"story",version:3,sha256:"b".repeat(64)}};
const episodeList={account_id:episode.account_id,timezone:"UTC",profile_version:0,plans:[episode.plan],
  versions:[{...episode,version:3,sha256:"a".repeat(64),topic:"Новый план"},episode]};
const finished={schema:"studio-episode-run/1",account_id:episode.account_id,slug:"gaming",pin:episodePin,
  state:"COMPLETED",phase:"READY",local_session:true,job_id:"episode-job",entry_id:"edition",children:[],
  review,master:"master1",master_sha256:"6".repeat(64)};

test("FIXTURE Back from Queue restores the selected parent or child in a saved episode", async ({page})=>{
  const {posts, errors} = await setup(page);
  const child = {job_id:"script-job",scene_id:null,state:"COMPLETED",attempts:1};
  await page.route("**/api/**",route=>{
    const req=route.request(), url=new URL(req.url());
    if(req.method()!=="GET")return route.fallback();
    if(url.pathname===graphs)return route.fulfill({json:episodeList});
    if(url.pathname===graphs+"/run")return route.fulfill({json:{...finished,children:[child]}});
    if(url.pathname==="/api/queue/jobs")return route.fulfill({json:{jobs:[]}});
    return route.fallback();
  });
  await page.goto(episodeUrl);
  for(const id of [finished.job_id,child.job_id]){
    const queue="/queue?account=gaming&job="+id;
    const link=page.locator(`.export-studio a[href="${queue}"]`);
    await link.press("Enter");
    await expect(page).toHaveURL(queue);
    await expect(page.locator("main select.acct-select__control")).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(episodeUrl);
    await expect(link).toBeFocused();
  }
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE Back from the graph check refreshes the pinned episode", async ({ page }) => {
  const {posts, errors} = await setup(page);
  let histories = 0;
  await page.route("**/api/**", route => {
    const req = route.request(), url = new URL(req.url());
    if (req.method() !== "GET") return route.fallback();
    if (url.pathname === graphs) {
      histories++;
      return route.fulfill({ json: episodeList });
    }
    if (url.pathname === graphs + "/run") return route.fulfill({ json: finished });
    return route.fallback();
  });
  await page.goto(episodeUrl);
  const title = page.locator(".export-studio").getByRole("heading", { name: episode.topic });
  await expect(title).toBeVisible();
  await page.locator(".export-studio").getByRole("link", { name: "Workflow Studio", exact: true }).click();
  await page.getByRole("button", { name: "Episode from topic" }).click();
  await page.locator('.wf-tile[data-kind="idea"]').click();
  await page.getByLabel("What is your video about?").fill(episode.topic);
  await page.getByRole("button", { name: "Check", exact: true }).click();
  await expect(page.getByLabel("Daily plan")).toBeVisible();
  const prior = histories;
  await page.goBack();
  await expect(page).toHaveURL(episodeUrl);
  await expect(title).toBeVisible();
  expect(histories).toBeGreaterThan(prior);
  expect(posts).toEqual([]);
  expect(errors).toEqual([]);
});

for(const lang of ["ru","en"]) test("FIXTURE episode history and master recover in place · "+lang,async({page})=>{
  const {posts,errors}=await setup(page,false,lang);
  const ru=lang==="ru";
  await page.setViewportSize({width:ru?320:1440,height:844});
  let lists=0,traces=0,masters=0;
  let resume!:()=>void;
  const hold=new Promise<void>(ok=>{resume=ok;});
  await page.route("**/api/**",async route=>{
    const req=route.request(), url=new URL(req.url());
    if(req.method()!=="GET")return route.fallback();
    if(url.pathname===graphs){
      if(++lists===1)return route.fulfill({status:503,json:{detail:"PRIVATE_ERROR"}});
      await hold;
      return route.fulfill({json:episodeList});
    }
    if(url.pathname===graphs+"/run"){
      expect(url.search).toBe(episodeUrl.slice(episodeUrl.indexOf("&id=")).replace("&","?"));
      if(++traces===1)return route.fulfill({status:502,json:{detail:"PRIVATE_ERROR"}});
      return route.fulfill({json:finished});
    }
    if(url.pathname.endsWith("/approval-render") && ++masters===1)return route.fulfill({status:503,json:{}});
    return route.fallback();
  });
  await page.goto(episodeUrl);
  const main=page.locator(".export-studio");
  const retry=main.getByRole("button",{name:ru?"Повторить":"Try again",exact:true});
  await expect(main.getByRole("alert")).toContainText(/загрузить выпуски из темы|load episodes from topics/);
  await expect(main).not.toContainText(/PRIVATE_ERROR|Северный лес|Новый план/);
  await retry.press("Enter");
  await expect(retry).toBeDisabled();
  await page.keyboard.press("Enter");
  await expect.poll(()=>lists).toBe(2);
  expect(traces).toBe(0);
  resume();
  const heading=main.getByRole("heading",{name:episode.topic});
  await expect(heading).toBeVisible();
  await expect(main.getByRole("alert")).toContainText(/проверить состояние выпуска|check episode status/);
  await expect(main).not.toContainText(/PRIVATE_ERROR|Новый план/);
  await expect(main.getByRole("link",{name:/Queue/})).toHaveCount(0);
  await retry.press("Enter");
  const again=main.getByRole("button",{name:ru?"Проверить ещё раз":"Check again"});
  await expect(again).toBeVisible();
  await expect(main.getByRole("link",{name:/Queue/})).toHaveAttribute("href","/queue?account=gaming&job=episode-job");
  await again.press("Enter");
  const link=main.locator('a[href^="/a/gaming/review?"]');
  await expect(link).toHaveAttribute("href",master);
  await expect(link).toBeFocused();
  await expect(page).toHaveURL(episodeUrl);
  expect([lists,traces,masters]).toEqual([2,2,2]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE episode access recovery discards an old pin before the fresh read",async({page})=>{
  const {posts,errors}=await setup(page);
  await page.clock.install();
  let snapshots=0,lists=0,traces=0;
  let resume!:()=>void;
  const hold=new Promise<void>(ok=>{resume=ok;});
  await page.route("**/api/**",async route=>{
    const url=new URL(route.request().url());
    if(route.request().method()!=="GET")return route.fallback();
    if(url.pathname==="/api/autopilot/accounts" && ++snapshots===2)
      return route.fulfill({status:403,json:{detail:"PRIVATE_ERROR"}});
    if(url.pathname===graphs){
      if(++lists===1)return route.fulfill({json:episodeList});
      await hold;
      return route.fulfill({json:{...episodeList,versions:[episodeList.versions[0]]}});
    }
    if(url.pathname===graphs+"/run"){traces++;return route.fulfill({json:finished});}
    return route.fallback();
  });
  await page.goto(episodeUrl);
  const main=page.locator(".export-studio");
  const link=main.getByRole("link",{name:"Open master in Review"});
  await expect(link).toBeVisible();
  await link.focus();
  await page.clock.fastForward(20500);
  const retry=main.getByRole("button",{name:"Try again"});
  await expect(retry).toBeFocused();
  await expect(main.getByRole("alert")).toContainText("Check your access");
  await retry.press("Enter");
  await expect.poll(()=>lists).toBe(2);
  await expect(main).not.toContainText(/PRIVATE_ERROR|Северный лес|Новый план|Queue/);
  await expect(link).toHaveCount(0);
  resume();
  await expect(main.getByRole("alert")).toContainText("Account or version unavailable");
  await expect(main).not.toContainText(/Северный лес|Новый план/);
  expect(traces).toBe(1);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE incomplete or foreign episode history cannot select a different revision",async({page})=>{
  const {posts,errors}=await setup(page);
  let reads=0, traces=0;
  let sendIncomplete!:()=>void;
  const secondResponse=new Promise<void>(ok=>{sendIncomplete=ok;});
  let resume!:()=>void;
  const hold=new Promise<void>(ok=>{resume=ok;});
  await page.route("**/story-workflow/graphs**",async route=>{
    const url=new URL(route.request().url());
    if(route.request().method()!=="GET")return route.fallback();
    if(url.pathname!==graphs){traces++;return route.abort();}
    reads++;
    if(reads===1)return route.fulfill({json:{...episodeList,versions:[{...episode,account_id:"food-account"}]}});
    if(reads===2){
      await secondResponse;
      return route.fulfill({json:{...episodeList,versions:[{...episode,plan:null}]}});
    }
    if(reads===3)await hold;
    return route.fulfill({json:episodeList});
  });
  await page.goto(episodes);
  const main=page.locator(".export-studio");
  const retry=main.getByRole("button",{name:"Try again"});
  const alert=main.getByRole("alert");
  await expect(alert).toContainText("incomplete data");
  await expect(main).not.toContainText(episode.topic);
  await retry.press("Enter");
  await expect.poll(()=>reads).toBe(2);
  // Both replies produce the same alert. Wait for the busy state so we can't
  // mistake the first alert for the response to the retry.
  await expect(retry).toBeDisabled();
  await expect(main.getByRole("status")).toContainText("Refreshing data");
  await retry.press("Enter");
  expect(reads).toBe(2);
  sendIncomplete();
  await expect(alert).toContainText("incomplete data");
  await expect(retry).toBeEnabled();
  await retry.press("Enter");
  await expect.poll(()=>reads).toBe(3);
  const back=main.getByRole("link",{name:"Control Center"});
  await back.focus();
  resume();
  await expect(main.getByRole("link",{name:/Северный лес/})).toBeVisible();
  await expect(back).toBeFocused();
  for(const url of [episodeUrl+"&id=morning",episodeUrl.replace(episodePin.sha256,"a".repeat(64))]){
    await page.goto(url);
    await expect(alert).toHaveText("Account or version unavailable.");
    await expect(main).not.toContainText(/Северный лес|Новый план/);
  }
  expect(traces).toBe(0);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE board retry preserves the topic without saving or starting an episode",async({page})=>{
  const {posts,errors}=await setup(page);
  let reads=0;
  await page.route("**/story-workflow/graphs",async route=>{
    if(route.request().method()!=="GET")return route.fallback();
    return ++reads===1 ? route.fulfill({status:503,json:{detail:"PRIVATE_ERROR"}}) : route.fulfill({json:episodeList});
  });
  await page.goto("/a/gaming/workflow-studio");
  await page.getByRole("button",{name:"Episode from topic"}).click();
  await page.locator('.wf-tile[data-kind="idea"]').click();
  await page.getByLabel("What is your video about?").fill(episode.topic);
  await page.getByRole("button",{name:"Check",exact:true}).click();
  await expect(page.getByText("Could not load episodes from topics")).toBeVisible();
  await page.getByRole("button",{name:"Try again"}).press("Enter");
  await expect(page.getByLabel("Daily plan")).toBeVisible();
  await expect(page.getByText("gaming · "+episode.topic,{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Save episode"})).toBeDisabled();
  expect(reads).toBe(2);
  expect([...posts,...errors]).toEqual([]);
});

test("FIXTURE episode keeps day conflict guidance and retries a partial completion without a new launch",async({page})=>{
  const {posts,errors}=await setup(page);
  let reads=0;
  await page.route("**/story-workflow/graphs**",async route=>{
    if(route.request().method()!=="GET")return route.fallback();
    if(new URL(route.request().url()).pathname===graphs)return route.fulfill({json:episodeList});
    if(++reads===1)return route.fulfill({status:409,json:{detail:{code:"DAILY_DAY_ALREADY_PINNED",message:"PRIVATE_ERROR"}}});
    if(reads===2)return route.fulfill({json:{...finished,review:null}});
    return route.fulfill({json:finished});
  });
  await page.goto(episodeUrl);
  const main=page.locator(".export-studio");
  const again=main.getByRole("button",{name:"Try again"});
  const link=main.getByRole("link",{name:"Open master in Review"});
  await expect(main.getByRole("alert")).toContainText("Another entry owns this day");
  await again.press("Enter");
  await expect(main.getByRole("alert")).toContainText("Could not check episode status");
  await expect(link).toHaveCount(0);
  await expect(main.getByRole("button",{name:"Run to Review"})).toHaveCount(0);
  await again.press("Enter");
  await expect(link).toHaveAttribute("href",master);
  expect(reads).toBe(3);
  expect([...posts,...errors]).toEqual([]);
});
