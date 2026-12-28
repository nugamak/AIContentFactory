import { test, expect } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("Workspace requires two confirmations and pins the exact account revision", async ({page})=>{
  const data=fixtureResponses();
  data["/api/ui/preferences"]={language:"en"};
  data["/api/accounts"]=["gaming","food"].map(slug=>({slug,name:slug,id:slug,status:"ACTIVE"}));
  const root="/api/accounts/food", library=root+"/creative-library", daily=root+"/social/daily";
  const actor={id:"479e9cf2-50f7-44b9-993f-149231d6dfd0",version:2,name:"Original actor",kind:"character"};
  const writes:string[]=[];
  const digest="5".repeat(64);
  const writer=daily+"/entries/only-this-entry/script-proposal";
  const packet="8".repeat(64);
  const writerVisits:string[]=[];
  let release!:()=>void;
  const saving=new Promise<void>(resolve=>{release=resolve});
  let saved:{id:string;version:number;payload:unknown}|undefined;
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.route("**/api/**",route=>{
    const req=route.request(), url=new URL(req.url()), path=url.pathname;
    const respond=(json:unknown)=>route.fulfill({json});
    if(req.method()!=="GET") writes.push(req.method()+" "+path);
    if(req.method()==="PUT"&&path.startsWith(library+"/plans/")){
      const body=req.postDataJSON();
      expect(body.character).toEqual({id:actor.id,version:2});
      expect(body.shots.map((s:{duration:number})=>s.duration)).toEqual([5,5,5]);
      expect(url.searchParams.get("expected")).toBe("0");
      saved={id:path.split("/").at(-1)!,version:1,payload:{sha256:digest,document:{plan:body,duration_s:15}}};
      return saving.then(()=>respond(saved));
    }
    if(path===library)return respond({documents:[actor]});
    if(path==="/api/accounts/gaming/creative-library")return respond({documents:[]});
    if(path===library+"/documents/plan/"+saved?.id)return respond(saved);
    if(path===daily)return respond({profile:null,timezone:"UTC"});
    if(path===writer){
      writerVisits.push(req.method());
      const common={packet_sha256:packet,model_available:true};
      if(req.method()==="GET")return respond({...common,state:"READY",job_id:null});
      expect(req.postDataJSON()).toEqual({packet_sha256:packet});
      return respond({...common,state:"COMPLETED",job_id:"only-this-draft",proposal:{
        account_slug:"food",entry_id:"only-this-entry",packet_sha256:packet,
        plan_id:saved!.id,plan_version:1,shots:[{scene:"1",action:"Steam",dialogue:"Чай готов."}],
      }});
    }
    if(path===daily+"/assignment"){
      expect(req.postDataJSON()).toEqual({day:"2027-01-03",plan_id:saved!.id,plan_version:1,timezone:"UTC",confirmed:true,plan_sha256:digest});
      return respond({id:"only-this-entry"});
    }
    return path in data?respond(data[path]):route.fulfill({status:404,json:{}});
  });
  await page.goto("/a/food/workspace");
  const activity=page.locator("[data-kd-thinking]");
  await expect(activity).toHaveAttribute("data-kd-thinking","idle");
  await page.locator('input[type="file"]').setInputFiles({name:"long.txt",mimeType:"text/plain",buffer:Buffer.alloc(4097)});
  await expect(activity).toHaveAttribute("data-kd-thinking","error");
  await expect(activity).toHaveAttribute("data-motion","still");
  await page.locator('input[type="file"]').setInputFiles({name:"brief.txt",mimeType:"text/plain",buffer:Buffer.from("Tea\nSteam\nMint\nCup")});
  await page.getByRole("button",{name:"Plan video"}).press("Enter");
  await expect(activity).toHaveText("Project draft");
  await expect(page.getByLabel("Action 2",{exact:true})).toHaveValue("Mint");
  const save=page.getByRole("button",{name:"Confirm and save project"});
  await expect(save).toBeDisabled();
  await page.getByLabel("Character revision").selectOption(actor.id+"@2");
  expect(writes).toEqual([]);
  await save.press("Enter");
  try {
    await expect(activity).toHaveText("Saving project…");
    await expect(save).toBeDisabled();
    await expect(page.getByText("Project saved",{exact:false})).toHaveCount(0);
  } finally {release()}
  await expect(activity).toHaveText("Project saved · v1");
  await expect(activity).toHaveAttribute("data-motion","still");
  await page.getByLabel(/Production date/).fill("2027-01-03");
  expect(writes).toEqual(["PUT "+library+"/plans/"+saved?.id]);
  await page.getByRole("button",{name:"Confirm Daily assignment"}).click();
  await expect(page.getByRole("link",{name:"Open Daily assignment"})).toHaveAttribute("href","/a/food/daily?entry=only-this-entry");
  expect(writes).toEqual(["PUT "+library+"/plans/"+saved?.id,"POST "+daily+"/assignment"]);
  expect(writerVisits).toEqual([]);
  await page.getByText("Local script writer",{exact:true}).press("Enter");
  const generate=page.getByRole("button",{name:"Suggest a script locally"});
  await expect(generate).toBeEnabled();
  expect(writerVisits).toEqual(["GET"]);
  await generate.press("Enter");
  await expect(page.getByRole("link",{name:"Review in storyboard"})).toHaveAttribute("href",
    "/a/food/creative-library?plan="+saved?.id+"&version=1&entry=only-this-entry&job=only-this-draft");
  expect(writerVisits).toEqual(["GET","POST"]);
  expect(writes.at(-1)).toBe("POST "+writer);
  await page.goto("/a/gaming/workspace");
  await expect(page.getByLabel("Task for Factory Agent")).toHaveValue("");
  await expect(activity).toHaveText("Copilot");
  await expect(page.getByText("Original actor",{exact:false})).toHaveCount(0);
});

for(const [lang,width] of [["ru",320],["en",1366]] as const) {
  test("Copilot animates only visible pending work · "+lang, async ({page})=>{
    const ru=lang==="ru";
    await page.emulateMedia({reducedMotion:"no-preference"});
    await page.setViewportSize({width,height:820});
    await page.addInitScript(locale=>localStorage.setItem("aicf.lang",locale),lang);
    await page.route("**/api/ui/preferences",route=>route.fulfill({json:{language:lang}}));
    let release!:()=>void;
    const waiting=new Promise<void>(resolve=>{release=resolve});
    let reads=0;
    await page.route("**/api/accounts/food/creative-library",async route=>{
      reads++;
      await waiting;
      return route.fulfill({status:503,json:{message:"Library offline"}});
    });
    await page.goto("/a/food/workspace?tab=agent");
    const status=page.locator("[data-kd-thinking]");
    const motion=(mode:string)=>expect(status).toHaveAttribute("data-motion",mode);
    const sphere=status.locator("svg g");
    try {
      await expect(status).toHaveText(ru?"Загрузка библиотеки…":"Loading library…");
      await expect(status).toHaveAttribute("role","status");
      await motion("active");
      await expect(sphere).toHaveAttribute("transform",/rotate/);
      await page.emulateMedia({reducedMotion:"reduce"});
      await motion("still");
      await expect(sphere).not.toHaveAttribute("transform",/rotate/);
      await page.emulateMedia({reducedMotion:"no-preference"});
      await motion("active");
      const tab=(name:string)=>page.locator(".desk-tabs").getByRole("link",{name});
      await tab(ru?"Сценарии":"Skills").press("Enter");
      await expect(status).toBeHidden();
      await motion("still");
      await tab("Factory Agent").press("Enter");
      await status.scrollIntoViewIfNeeded();
      await motion("active");
    } finally {release()}
    await expect(status).toHaveText(ru?"Ошибка загрузки библиотеки":"Library unavailable");
    await motion("still");
    expect(reads).toBe(1);
  });

  test("Workspace keeps a draft across tools but isolates accounts · "+lang, async ({page,baseURL})=>{
    const ru=lang==="ru";
    await page.emulateMedia({reducedMotion:"reduce"});
    await page.setViewportSize({width,height:820});
    await page.addInitScript(locale=>localStorage.setItem("aicf.lang",locale),lang);
    const blocked:string[]=[];
    await page.route(/.*/, route=>{
      const request=route.request(),u=new URL(request.url());
      if (u.origin!==new URL(baseURL!).origin || request.method()!=="GET") {
        blocked.push(u.pathname);
        return route.abort();
      }
      if(u.pathname==="/api/ui/preferences")return route.fulfill({json:{language:lang}});
      return route.continue();
    });
    await page.goto("/a/food/workspace?tab=skills");
    const desk=page.locator(".workdesk");
    const template=desk.getByRole("link",{name:ru?/Вертикальный ролик/:/Vertical short/});
    await template.press("Enter");
    const brief=desk.getByRole("textbox",{name:/Factory Agent/});
    await expect(brief).toHaveValue(ru?"Утренняя чашка чая":"A morning cup of tea");
    await brief.fill("Food project");
    await desk.getByRole("link",{name:ru?"Проверить модели":"Check models"}).press("Enter");
    await expect(desk.getByRole("heading",{name:"FFmpeg"})).toBeVisible();
    await desk.getByRole("link",{name:"Factory Agent"}).press("Enter");
    await expect(brief).toHaveValue("Food project");
    await desk.getByRole("button",{name:ru?"Составить план":"Plan video"}).press("Enter");
    await expect(desk.getByRole("heading",{name:"Food project"})).toBeFocused();
    const action=desk.getByLabel(ru?"Действие 2":"Action 2",{exact:true});
    await action.fill("Mint");
    await desk.getByRole("link",{name:ru?"Проекты":"Projects"}).press("Enter");
    await expect(action).toBeHidden();
    await desk.getByRole("link",{name:"Factory Agent"}).press("Enter");
    await expect(action).toHaveValue("Mint");
    await desk.getByRole("button",{name:ru?"Вернуться к запросу":"Back to brief"}).press("Enter");
    await expect(brief).toBeFocused();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.goto("/a/gaming/workspace");
    await expect(brief).toHaveValue("");
    await expect(desk.getByText("Mint")).toHaveCount(0);
    expect(blocked).toEqual([]);
  });
}
