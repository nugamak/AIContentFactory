import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { fixtureResponses } from "./fixtures/review-r409";
import { shot, type Person, type Revision, type Summary } from "../src/creative/types";

test.use({ reducedMotion:"reduce", serviceWorkers:"block" });

const root = "/api/accounts/gaming/creative-library";
const people = (page:Page) => page.locator("section.creative-panel");
const capture = process.env.KD_PERSON_CAPTURE;
const library = (documents:Summary[]) => ({
  schema:1, cards:[], groups:[], origins:{}, profiles:{structured_previs:{}}, documents,
});

// Keep the successful write and the following failed read independently observable.
async function fixture(page:Page, language:"ru"|"en") {
  const data = fixtureResponses();
  data["/api/ui/preferences"] = {language};
  data["/api/accounts"] = ["gaming","food"].map(slug=>({id:"test-"+slug,slug,name:slug,status:"ACTIVE"}));
  data["/api/accounts/food/creative-library"] = library([]);
  const writes:string[] = [], problems:string[] = [];
  let actor:Revision<Person>|undefined, reads=0;
  const origin=new URL(test.info().project.use.baseURL!).origin;
  page.on("pageerror",error=>problems.push(error.message));
  await page.addInitScript(lang=>localStorage.setItem("aicf.lang",lang),language);
  await page.route("**/*",route=>{
    const request=route.request(), url=new URL(request.url()), key=url.pathname;
    if(url.origin!==origin) {problems.push("unexpected origin");return route.abort();}
    if(!key.startsWith("/api/")) return route.continue();
    if(request.method()!=="GET") {
      writes.push(request.method()+" "+key+url.search);
      if(request.method()!=="PUT" || !key.startsWith(root+"/characters/")) return route.abort();
      actor={id:key.split("/").at(-1)!,version:Number(url.searchParams.get("expected"))+1,
        sha256:"a".repeat(64),payload:request.postDataJSON()};
      return route.fulfill({json:actor});
    }
    if(key===root) {
      reads++;
      if(reads===2) return route.fulfill({status:503,json:{detail:"PRIVATE_READ_DETAIL"}});
      return route.fulfill({json:library(actor?[{kind:"character",id:actor.id,name:actor.payload.name,version:actor.version}]:[])});
    }
    if(actor && key===root+"/documents/character/"+actor.id) return route.fulfill({json:actor});
    if(key in data) return route.fulfill({json:data[key]});
    problems.push(key);
    return route.fulfill({status:418,json:{}});
  });
  return {writes,problems,get actor(){return actor!;},get reads(){return reads;}};
}

for(const lang of ["ru","en"] as const) {
  test("FIXTURE character save survives a failed library refresh · "+lang, async ({page})=>{
    const t=(ru:string,en:string)=>lang==="ru"?ru:en;
    const log=await fixture(page,lang);
    const width=lang==="ru"?1440:320;
    await page.setViewportSize({width,height:960});
    await page.goto("/a/gaming/creative-library?tab=character");
    const panel=people(page);
    const name=t("Лира","Lyra");
    const selected=panel.getByLabel(t("Сохранённые персонажи","Saved characters"));
    const voice=panel.getByLabel(t("Локальный голос","Local voice"));
    await panel.getByLabel(t("Имя персонажа","Character name")).fill(name);
    await voice.selectOption("piper-denis-ru/1");
    const save=panel.getByRole("button",{name:t("Сохранить версию персонажа","Save character version")});
    const refresh=page.waitForResponse(r=>r.status()===503 && r.url().endsWith(root));
    await save.press("Enter");
    await refresh;
    await expect(selected).toBeEnabled();
    await expect(save).toBeDisabled();
    if(capture) {
      await page.evaluate(()=>document.fonts.ready);
      await panel.screenshot({path:path.join(capture,lang+"-character.png")});
    }
    await expect(selected).toHaveValue(log.actor.id);
    await expect(panel).not.toContainText(/PRIVATE_READ_DETAIL|Draft retained|Черновик сохранён/);
    const retry=panel.getByRole("button",{name:t("Обновить список","Refresh list")});
    await expect(retry).toBeFocused();
    await expect(voice).toHaveValue("piper-denis-ru/1");
    const nav=page.locator(".creative-studio nav");
    await nav.getByRole("button",{name:t("Раскадровка","Storyboard"),exact:true}).press("Enter");
    const lead=page.getByRole("combobox",{name:t("Персонаж и версия","Character and version"),exact:true});
    if(capture) await page.locator(".creative-grid").filter({has:lead}).screenshot({path:path.join(capture,lang+"-board.png")});
    await expect(lead).toHaveValue(log.actor.id);
    await expect(page.getByLabel(t("Версия основного персонажа","Primary character version"))).toHaveValue("1");
    await nav.getByRole("button",{name:t("Персонажи","Characters"),exact:true}).press("Enter");
    await expect(panel.getByRole("status")).toContainText("v1");
    await retry.press("Enter");
    await expect(selected).toBeFocused();
    await expect(selected).toHaveValue(log.actor.id);
    await expect(retry).toHaveCount(0);
    expect(log.writes).toEqual(["PUT "+root+"/characters/"+log.actor.id+"?expected=0"]);
    expect(log.reads).toBe(3);
    expect(log.problems).toEqual([]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
  });
}

for(const lang of ["ru","en"] as const) for(const kind of ["character","storyboard"] as const) {
  test("FIXTURE library text on return · "+kind+" · "+lang, async ({page})=>{
    const t=(ru:string,en:string)=>lang==="ru"?ru:en;
    const log=await fixture(page,lang);
    let denied=false;
    await page.route("**/api/content",route=>route.fulfill({json:{items:[],tracking_available:false}}));
    await page.route("**"+root,route=>denied
      ? route.fulfill({status:403,json:{detail:{code:"ACCOUNT_NOT_FOUND",message:"Denied"}}})
      : route.fulfill({json:library([])}));
    await page.setViewportSize({width:lang==="ru"?320:1366,height:840});
    const initial="/a/gaming/creative-library?tab=character";
    await page.goto(initial);
    const studio=page.locator(".creative-studio");
    const switcher=page.locator(".acct-select__control");
    const character=kind==="character";
    const section=studio.locator("nav").getByRole("button",{name:character
      ?t("Персонажи","Characters"):t("Раскадровка","Storyboard"),exact:true});
    const field=studio.getByLabel(character?t("Имя персонажа","Character name"):t("Название ролика","Video title"),{exact:true});
    async function show(slug:"gaming"|"food") {
      await expect(studio.locator(":scope > header")).toContainText(slug);
      await expect(section).toBeEnabled();
      await section.press("Enter");
      await expect(section).toHaveAttribute("aria-current","page");
      await expect(field).toBeVisible();
    }
    const goal=studio.getByLabel(t("Цель ролика","Video goal"),{exact:true});
    const details=people(page).locator("details").filter({has:page.locator("input[type=file]")});
    const evidence=details.getByLabel(t("Основание прав","Rights evidence"));
    const file=details.locator("input[type=file]");
    await show("gaming");
    await field.fill("Gaming text");
    if(character) {
      await details.locator("summary").press("Enter");
      await evidence.fill("Gaming evidence");
      await file.setInputFiles({name:"gaming.png",mimeType:"image/png",buffer:Buffer.from("fixture")});
    } else await goal.fill("Gaming goal");
    await studio.getByRole("link",{name:/Контент аккаунта|Account content/}).press("Enter");
    await expect(page).toHaveURL("/a/gaming/content");
    // pushState precedes the router commit. Back must reopen the library,
    // not cancel the departure while the original inputs are still mounted.
    await expect(studio).toHaveCount(0);
    await expect(page.locator('a.btn[href="/a/gaming/creative-library"]')).toBeVisible();
    const [read]=await Promise.all([
      page.waitForResponse(r=>new URL(r.url()).pathname===root && r.request().method()==="GET"),
      page.goBack(),
    ]);
    expect(read.status()).toBe(200);
    await expect(page).toHaveURL(initial);
    await show("gaming");
    await expect(field).toHaveValue("Gaming text");
    if(character) {
      await expect(people(page).getByRole("status")).toContainText(
        t("Восстановлено только имя нового персонажа","Only the new character’s name was restored"));
      await expect(evidence).toHaveValue("");
      await expect(file).toHaveValue("");
      expect(await file.evaluate((el:HTMLInputElement)=>el.files?.length)).toBe(0);
    } else await expect(goal).toHaveValue("Gaming goal");
    await switcher.selectOption("food");
    await expect(page).toHaveURL("/a/food/creative-library");
    await show("food");
    await expect(field).toHaveValue("");
    await field.fill("Food text");
    denied=true;
    await switcher.selectOption("gaming");
    const retry=studio.getByRole("button",{name:t("Повторить чтение","Reload library")});
    await expect(retry).toBeVisible();
    await expect(field).toHaveCount(0);
    denied=false;
    // Keep the access check pending. No cached input may appear in this gap.
    let release!:()=>void;
    const pending=new Promise<void>(resolve=>{release=resolve});
    await page.route("**"+root,async route=>{
      await pending;
      await route.fallback();
    },{times:1});
    try {
      await retry.press("Enter");
      await expect(section).toBeDisabled();
      await expect(field).toHaveCount(0);
    } finally {release();}
    await show("gaming");
    await expect(field).toHaveValue("Gaming text");
    await switcher.selectOption("food");
    await expect(page).toHaveURL("/a/food/creative-library");
    await show("food");
    await expect(field).toHaveValue("Food text");
    await page.reload();
    await show("food");
    await expect(field).toHaveValue("");
    expect(log.writes).toEqual([]);
    expect(log.problems).toEqual([]);
  });
}

test("FIXTURE library text on return excludes real identities and a different output profile", async ({page})=>{
  const log=await fixture(page,"en");
  const base=library([]);
  await page.route("**"+root,route=>route.fulfill({json:{
    ...base,profiles:{...base.profiles,alternate:{model:"Test profile"}},
  }}));
  const initial="/a/gaming/creative-library?tab=character";
  await page.goto(initial);
  const name=people(page).getByLabel("Character name");
  const type=people(page).getByLabel("Identity type");
  await name.fill("Synthetic name");
  await type.selectOption("real");
  await expect(name).toHaveValue("Synthetic name");
  const board=page.locator(".creative-studio nav").getByRole("button",{name:"Storyboard",exact:true});
  await board.press("Enter");
  const title=page.getByLabel("Video title",{exact:true});
  const profile=page.getByRole("combobox",{name:"Output profile",exact:true});
  await title.fill("Specific to the alternate profile");
  await profile.selectOption("alternate");
  await expect(title).toHaveValue("Specific to the alternate profile");
  await page.locator(".acct-select__control").selectOption("food");
  await expect(page).toHaveURL("/a/food/creative-library");
  await expect(page.locator(".creative-studio > header")).toContainText("food");
  await page.goBack();
  await expect(page).toHaveURL(initial);
  await expect(type).toHaveValue("fictional");
  await expect(name).toHaveValue("");
  await board.press("Enter");
  await expect(profile).toHaveValue("structured_previs");
  await expect(title).toHaveValue("");
  expect(log.writes).toEqual([]);
  expect(log.problems).toEqual([]);
});

for(const action of ["discard","real"] as const) {
  test("FIXTURE library text on return after pinned storyboard · "+action, async ({page})=>{
    const log=await fixture(page,"en");
    const actor={kind:"character",id:"a3674823-d8af-450d-a6aa-35d941ce5252",name:"Saved actor",version:1} as const;
    const board={kind:"plan",id:"27f85f47-ce23-4d27-9940-5ffafdf1929b",name:"Saved board",version:2} as const;
    const plan={name:board.name,goal:"Introduce the actor",character:{id:actor.id,version:actor.version},
      second_character:null,workflow:null,ratio:"9:16",resolution:"720p",language:"en",profile:"structured_previs",
      captions:"unspecified",music:"unspecified",shots:[shot("Park","Walking")]};
    await page.route("**"+root,route=>route.fulfill({json:library([actor,board])}));
    await page.route("**"+root+"/documents/character/"+actor.id+"?version=1",route=>route.fulfill({json:{
      id:actor.id,version:1,sha256:"a".repeat(64),payload:{name:actor.name,person:"fictional",consent:null,references:[],traits:{}},
    }}));
    await page.route("**"+root+"/documents/plan/"+board.id,route=>route.fulfill({json:{
      id:board.id,version:2,payload:{sha256:"b".repeat(64),document:{plan,duration_s:5,shots:[]}},
    }}));
    const initial="/a/gaming/creative-library?tab=character";
    await page.goto(initial);
    const panel=people(page);
    const name=panel.getByLabel("Character name");
    const type=panel.getByLabel("Identity type");
    const nav=page.locator(".creative-studio nav");
    const characters=nav.getByRole("button",{name:"Characters",exact:true});
    await name.fill("Old synthetic name");
    await nav.getByRole("button",{name:"Storyboard",exact:true}).press("Enter");
    await page.getByRole("combobox",{name:"Saved storyboards",exact:true}).selectOption(board.id);
    await expect(page).toHaveURL(initial+"&plan="+board.id+"&version=2");
    await expect(page.getByRole("combobox",{name:"Output profile",exact:true})).toHaveValue("structured_previs");
    await characters.press("Enter");
    await expect(name).toHaveValue("Old synthetic name");
    if(action==="discard") {
      await panel.getByRole("button",{name:"Create character",exact:true}).press("Enter");
      await page.getByRole("dialog").getByRole("button",{name:"Discard changes"}).press("Enter");
      await expect(name).toHaveValue("");
    }else{
      await type.selectOption("real");
      await expect(type).toHaveValue("real");
    }
    const account=page.locator(".acct-select__control");
    await account.selectOption("food");
    await expect(page).toHaveURL("/a/food/creative-library");
    await expect(page.locator(".creative-studio > header")).toContainText("food");
    await account.selectOption("gaming");
    await expect(page).toHaveURL("/a/gaming/creative-library");
    await characters.press("Enter");
    await expect(type).toHaveValue("fictional");
    await expect(name).toHaveValue("");
    expect(log.writes).toEqual([]);
    expect(log.problems).toEqual([]);
  });
}

async function setup(page:Page) {
  const log=await fixture(page,"en");
  await page.goto("/a/gaming/creative-library?tab=character");
  const panel=people(page);
  await panel.getByLabel("Character name").fill("Gaming character");
  return {log,save:panel.getByRole("button",{name:"Save character version"})};
}

test("FIXTURE a denied refresh closes the library until a fresh authorized read", async ({page})=>{
  const {log,save}=await setup(page);
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  const denied={status:403,json:{detail:{message:"PRIVATE_READ_DETAIL"}}};
  await page.route("**"+root,async route=>{await pending;await route.fulfill(denied);},{times:1});
  await page.route("**"+root+"/documents/character/*",route=>route.fulfill(denied),{times:1});
  await save.press("Enter");
  const alert=page.locator(".creative-studio").getByRole("alert");
  await expect(alert).toBeVisible();
  await expect(alert).not.toContainText("PRIVATE_READ_DETAIL");
  await expect(alert).toContainText("Check your account access");
  release();
  await expect(alert).toContainText("Character v1 saved.");
  await expect(alert).toContainText("Check your account access");
  await expect(alert).not.toContainText("PRIVATE_READ_DETAIL");
  await expect(people(page)).toHaveCount(0);
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  const lead=page.getByRole("combobox",{name:"Character and version",exact:true});
  await expect(lead).toHaveCount(0);
  await page.route("**"+root,route=>route.fulfill({json:library([
    {kind:"character",id:log.actor.id,name:log.actor.payload.name,version:1},
  ])}),{times:1});
  await page.getByRole("button",{name:"Reload library"}).press("Enter");
  await expect(lead).toHaveValue(log.actor.id);
  expect(log.writes).toHaveLength(1);
  expect(log.problems).toEqual([]);
});

test("FIXTURE a newer character summary never relabels a locked revision or repins the storyboard", async ({page})=>{
  const {log,save}=await setup(page);
  const panel=people(page);
  await panel.getByLabel("Local voice").selectOption("piper-denis-ru/1");
  await save.press("Enter");
  const retry=panel.getByRole("button",{name:"Refresh list"});
  await expect(retry).toBeVisible();
  await page.route("**"+root,route=>route.fulfill({json:library([
    {kind:"character",id:log.actor.id,name:"Newer name",version:2},
  ])}),{times:1});
  await retry.press("Enter");
  const picker=panel.getByLabel("Saved characters");
  await expect(picker).toBeEnabled();
  await expect(picker.locator("option:checked")).toHaveText("Gaming character · v1");
  await expect(panel.getByLabel("Character name")).toHaveValue("Gaming character");
  await expect(panel.getByLabel("Local voice")).toHaveValue("piper-denis-ru/1");
  await expect(save).toBeDisabled();
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  const lead=page.getByRole("combobox",{name:"Character and version",exact:true});
  const version=page.getByRole("combobox",{name:"Primary character version"});
  await expect(lead).toHaveValue(log.actor.id);
  await expect(lead.locator("option:checked")).toHaveText("Gaming character");
  await expect(version).toHaveValue("1");
  await expect(version.locator("option")).toHaveCount(2);
  expect(log.writes).toHaveLength(1);
  expect(log.problems).toEqual([]);
});

test("FIXTURE a write conflict retains the draft and does not offer a read as a save",async ({page})=>{
  const {log,save}=await setup(page);
  await page.route("**/creative-library/characters/*",route=>route.fulfill({
    status:409,json:{detail:{code:"STALE_VERSION",message:"PRIVATE_WRITE_DETAIL"}},
  }));
  await save.press("Enter");
  await expect(people(page).getByRole("status")).toContainText("Draft retained.");
  await expect(people(page).getByLabel("Character name")).toHaveValue("Gaming character");
  await expect(save).toBeEnabled();
  await expect(people(page).getByRole("button",{name:"Refresh list"})).toHaveCount(0);
  expect(log.reads).toBe(1);
  expect(log.problems).toEqual([]);
});

test("FIXTURE switching accounts cancels an outstanding character list refresh",async ({page})=>{
  const {log,save}=await setup(page);
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**"+root,async route=>{ await pending; await route.fulfill({json:library([])}); });
  const requested=page.waitForRequest(r=>r.url().endsWith(root));
  const cancelled=page.waitForEvent("requestfailed",r=>r.url().endsWith(root));
  await save.press("Enter");
  await requested;
  // BrowserRouter updates the URL before committing the new account.
  // Hold the old response through that commit so the test observes a request
  // still in flight at unmount, not one that raced to completion.
  const next=page.waitForRequest(r=>r.url().endsWith("/api/accounts/food/creative-library"));
  try{
    await page.locator(".acct-select__control").selectOption("food");
    await expect(page).toHaveURL("/a/food/creative-library");
    await next;
  }finally{release();}
  await cancelled;
  await page.locator(".creative-studio nav").getByRole("button",{name:"Characters",exact:true}).click();
  await expect(people(page).getByLabel("Character name")).toHaveValue("");
  await expect(people(page)).not.toContainText("Gaming character");
  expect(log.writes).toHaveLength(1);
  expect(log.problems).toEqual([]);
});

test("FIXTURE a delayed character save updates the picker without changing a new draft",async ({page})=>{
  const {log,save}=await setup(page);
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/creative-library/characters/*",async route=>{await pending;await route.fallback();});
  const sent=page.waitForRequest("**/creative-library/characters/*");
  await save.press("Enter");
  await sent;
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  const fresh=page.getByRole("button",{name:"New storyboard"});
  await fresh.press("Enter");
  release();
  const lead=page.getByRole("combobox",{name:"Character and version",exact:true});
  await expect(lead.getByRole("option",{name:"Gaming character"})).toBeAttached();
  await expect(lead).toHaveValue("");
  await expect(fresh).toBeFocused();
  expect(log.writes).toHaveLength(1);
  expect(log.problems).toEqual([]);
});

for(const uncertain of [false,true]) test("FIXTURE a denied storyboard refresh hides and then restores only the local new character"+
    (uncertain?" · unconfirmed save":""),async ({page})=>{
  const {log,save}=await setup(page);
  await save.press("Enter");
  const panel=people(page);
  await panel.getByRole("button",{name:"Refresh list"}).press("Enter");
  await expect(panel.getByLabel("Saved characters")).toHaveValue(log.actor.id);
  await panel.getByRole("button",{name:"Create character"}).click();
  await panel.getByLabel("Character name").fill("Second draft");
  await panel.getByLabel("Local voice").selectOption("piper-denis-ru/1");

  let unconfirmedPath="";
  if(uncertain){
    await page.route("**/creative-library/characters/*",route=>{
      const url=new URL(route.request().url());
      unconfirmedPath=url.pathname+url.search;
      return route.abort("connectionreset");
    },{times:1});
    await save.press("Enter");
    await expect(panel.getByRole("button",{name:"Check version · v1"})).toBeVisible();
  }
  let plan:Summary|undefined;
  await page.route("**/creative-library/plans/*",route=>{
    const req=route.request(), url=new URL(req.url()), draft=req.postDataJSON();
    const id=url.pathname.split("/").at(-1)!;
    plan={kind:"plan",id,name:draft.name,version:1};
    log.writes.push(req.method()+" "+url.pathname+url.search);
    return route.fulfill({json:{id,version:1,payload:{sha256:"b".repeat(64),
      document:{plan:draft,shots:[],duration_s:5}}}});
  });
  const denied={status:403,json:{detail:"PRIVATE_READ_DETAIL"}};
  await page.route("**"+root,route=>route.fulfill(denied),{times:2});
  const nav=page.locator(".creative-studio nav");
  await nav.getByRole("button",{name:"Storyboard",exact:true}).click();
  await page.getByLabel("Video title").fill("Other draft");
  await page.getByLabel("Video goal").fill("Show product");
  await page.getByLabel("Location",{exact:true}).fill("Shop");
  await page.getByLabel("Main action").fill("Present product");
  await page.getByRole("button",{name:"Freeze storyboard"}).press("Enter");
  const reload=page.getByRole("button",{name:"Reload library"});
  await expect(reload).toBeVisible();
  await expect(panel).toHaveCount(0);
  const retry=page.waitForResponse(r=>r.status()===403 && r.url().endsWith(root));
  await reload.click();
  await retry;
  await expect(reload).toBeVisible();
  await expect(panel).toHaveCount(0);
  await expect(page.locator(".creative-studio")).not.toContainText("PRIVATE_READ_DETAIL");

  await page.route("**"+root,route=>route.fulfill({json:library([
    {kind:"character",id:log.actor.id,name:log.actor.payload.name,version:1},plan!,
  ])}),{times:1});
  await reload.click();
  await expect(page.getByLabel("Saved storyboards")).toHaveValue(plan!.id);
  await nav.getByRole("button",{name:"Characters",exact:true}).click();
  await expect(panel.getByLabel("Saved characters")).toHaveValue("");
  await expect(panel.getByLabel("Character name")).toHaveValue("Second draft");
  await expect(panel.getByLabel("Local voice")).toHaveValue("piper-denis-ru/1");
  if(uncertain){
    await expect(save).toBeDisabled();
    const id=unconfirmedPath.split("?")[0]!.split("/").at(-1)!;
    expect(id).not.toBe(log.actor.id);
    const lookup=root+"/documents/character/"+id+"?version=1";
    await page.route("**"+lookup,route=>route.fulfill({status:404,json:{detail:{code:"DOCUMENT_NOT_FOUND",message:"Missing"}}}));
    await panel.getByRole("button",{name:"Check version · v1"}).press("Enter");
    await expect(save).toBeEnabled();
  }
  await page.locator(".acct-select__control").selectOption("food");
  await expect(page).toHaveURL("/a/food/creative-library");
  await nav.getByRole("button",{name:"Characters",exact:true}).click();
  await expect(panel.getByLabel("Character name")).toHaveValue("");
  expect(log.writes).toEqual(["PUT "+root+"/characters/"+log.actor.id+"?expected=0","PUT "+root+"/plans/"+plan!.id+"?expected=0"]);
  expect(log.problems).toEqual([]);
});

test("FIXTURE a newer storyboard save supersedes a pending character list read",async ({page})=>{
  const {log,save}=await setup(page);
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  let plan:Summary|undefined;
  await page.route("**"+root,async route=>{
    if(!plan) {
      await pending;
      return route.fulfill({status:403,json:{detail:"OUTDATED_ERROR"}});
    }
    return route.fulfill({json:library([
      {kind:"character",id:log.actor.id,name:log.actor.payload.name,version:1},plan,
    ])});
  });
  await page.route("**/creative-library/plans/*",route=>{
    const request=route.request(), url=new URL(request.url()), draft=request.postDataJSON();
    const id=url.pathname.split("/").at(-1)!;
    plan={kind:"plan",id,name:draft.name,version:1};
    log.writes.push(request.method()+" "+url.pathname+url.search);
    return route.fulfill({json:{id,version:1,payload:{sha256:"b".repeat(64),
      document:{plan:draft,shots:[],duration_s:5}}}});
  });
  const requested=page.waitForRequest(r=>r.url().endsWith(root));
  const cancelled=page.waitForEvent("requestfailed",r=>r.url().endsWith(root));
  await save.press("Enter");
  await requested;
  await page.getByRole("button",{name:"Storyboard",exact:true}).press("Enter");
  await page.getByLabel("Video title").fill("Fresh board");
  await page.getByLabel("Video goal").fill("Show product");
  await page.getByLabel("Location",{exact:true}).fill("Shop");
  await page.getByLabel("Main action").fill("Present product");
  await page.getByRole("button",{name:"Freeze storyboard"}).press("Enter");
  const picker=page.getByRole("combobox",{name:"Saved storyboards"});
  await expect(picker).toBeEnabled();
  await expect(picker).toHaveValue(/.+/);
  release();
  await cancelled;
  await expect(picker).toHaveValue(plan!.id);
  await expect(page.getByRole("combobox",{name:"Character and version",exact:true})).toHaveValue(log.actor.id);
  await expect(page.locator(".creative-studio [role=alert]")).toHaveCount(0);
  expect(log.writes).toEqual(["PUT "+root+"/characters/"+log.actor.id+"?expected=0","PUT "+root+"/plans/"+plan!.id+"?expected=0"]);
  expect(log.problems).toEqual([]);
});

for (const lang of ["ru","en"] as const) {
  test("Character · file selection requires binding or clearing before save · "+lang, async ({page})=>{
    const t=(ru:string,en:string)=>lang==="ru"?ru:en;
    const log=await fixture(page,lang);
    const uploads:string[]=[];
    const digest="d".repeat(64);
    await page.route("**/creative-library/references?**",route=>{
      const req=route.request(), url=new URL(req.url());
      uploads.push(req.method()+" "+url.pathname+url.search);
      return uploads.length===1 ? route.fulfill({status:503,json:{detail:"PRIVATE_UPLOAD_DETAIL"}})
        : route.fulfill({json:{digest}});
    });
    const width=lang==="ru"?1440:320;
    await page.setViewportSize({width,height:960});
    await page.goto("/a/gaming/creative-library?tab=character");
    const panel=people(page);
    const summary=panel.locator("summary").filter({hasText:t("Референсы и права","References and rights")});
    const save=panel.getByRole("button",{name:t("Сохранить версию персонажа","Save character version")});
    const name=panel.getByLabel(t("Имя персонажа","Character name"));
    const picker=panel.getByLabel(t("Локальный файл","Local file"));
    const bind=panel.getByRole("button",{name:t("Привязать файл","Bind reference")});
    const clear=panel.getByRole("button",{name:t("Снять выбор файла","Clear file selection")});
    const sample={name:"front-"+"reference".repeat(6)+".png",mimeType:"image/png",buffer:Buffer.from("fixture")};
    await name.fill("Lyra");
    await summary.press("Enter");
    await picker.setInputFiles(sample);
    await summary.press("Enter");
    await expect(picker).not.toBeVisible();
    await expect(save).toBeDisabled();
    await expect(panel.getByText(sample.name,{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await clear.press("Enter");
    await expect(summary).toBeFocused();
    await expect(save).toBeEnabled();
    await expect(name).toHaveValue("Lyra");
    await summary.press("Enter");
    await expect(picker).toHaveValue("");
    await picker.setInputFiles(sample);
    await expect(bind).toBeDisabled();
    await panel.getByLabel(t("Основание прав","Rights evidence")).fill("Fixture");
    expect([uploads,log.writes]).toEqual([[],[]]);
    await bind.press("Enter");
    await expect(panel.getByRole("status")).toContainText(t("Не удалось привязать файл","Could not bind the file"));
    await expect(panel).not.toContainText("PRIVATE_UPLOAD_DETAIL");
    await expect(save).toBeDisabled();
    await bind.press("Enter");
    await expect(save).toBeEnabled();
    await expect(clear).toHaveCount(0);
    await expect(picker).toHaveValue("");
    expect(uploads).toEqual(Array(2).fill("POST "+root+"/references?media=image&rights=OWN"));
    await picker.setInputFiles({...sample,name:"another.png"});
    await clear.press("Enter");
    await save.press("Enter");
    await expect.poll(()=>log.writes.length).toBe(1);
    expect(log.actor.payload.references).toEqual([expect.objectContaining({role:"front",digest,evidence:"Fixture"})]);
    expect(log.problems).toEqual([]);
  });
}

for(const lang of ["ru","en"] as const) {
  test("FIXTURE keep or discard a character draft · "+lang, async ({page})=>{
    const t=(ru:string,en:string)=>lang==="ru"?ru:en;
    const log=await fixture(page,lang);
    await page.setViewportSize({width:lang==="ru"?320:1440,height:850});
    await page.goto("/a/gaming/creative-library?tab=character");
    const panel=people(page), name=panel.getByLabel(t("Имя персонажа","Character name"));
    const action=(ru:string,en:string)=>panel.getByRole("button",{name:t(ru,en),exact:true});
    const create=action("Создать персонажа","Create character");
    const select=panel.getByLabel(t("Сохранённые персонажи","Saved characters"));
    await name.fill("Lead");
    await action("Сохранить версию персонажа","Save character version").click();
    await expect(select).toHaveValue(log.actor.id);
    await create.click();
    await name.fill("Unfinished");
    const dialog=page.getByRole("dialog"), keep=dialog.getByRole("button").first(), discard=dialog.getByRole("button").last();
    await create.press("Enter");
    await expect(keep).toBeFocused();
    await keep.press("Escape");
    await expect(create).toBeFocused();
    await expect(name).toHaveValue("Unfinished");
    const reads=log.reads;
    await select.selectOption(log.actor.id);
    await expect(keep).toBeFocused();
    await keep.press("Enter");
    await expect(select).toBeFocused();
    await expect(name).toHaveValue("Unfinished");
    await expect(select).toHaveValue("");
    expect(log.reads).toBe(reads);
    await select.selectOption(log.actor.id);
    await discard.press("Enter");
    await expect(name).toHaveValue("Lead");
    await action("Новая версия персонажа","New character version").click();
    await panel.locator("summary").filter({hasText:t("Референсы и права","References and rights")}).click();
    const file=panel.getByLabel(t("Локальный файл","Local file"));
    await file.setInputFiles({name:"local.png",mimeType:"image/png",buffer:Buffer.from("fixture")});
    await create.click();
    await keep.click();
    await expect(file).toHaveValue(/local.png$/);
    await create.click();
    await discard.click();
    await expect(name).toHaveValue("");
    await expect(dialog).toHaveCount(0);
    expect(log.writes).toHaveLength(1);
    expect(log.problems).toEqual([]);
  });
}

for(const result of ["recorded","missing","different","denied"] as const) {
  test("FIXTURE character acknowledgement · "+result,async({page})=>{
    const {log,save}=await setup(page);
    const panel=people(page), field=panel.getByLabel("Character name");
    let puts=0, reads=0, id="", attempt:Person;
    await field.fill("  Lead  ");
    await page.route("**"+root+"/characters/**",route=>{
      puts++;
      id=new URL(route.request().url()).pathname.split("/").at(-1)!;
      attempt=route.request().postDataJSON();
      return result==="different"?route.fulfill({body:"{"}):route.abort();
    });
    await page.route("**"+root+"/documents/character/**",route=>{
      expect(route.request().method()).toBe("GET");
      const url=new URL(route.request().url());
      expect(url.pathname+url.search).toBe(root+"/documents/character/"+id+"?version=1");
      reads++;
      if(result==="missing"||result==="denied")return route.fulfill({status:404,
        json:{detail:{code:result==="missing"?"DOCUMENT_NOT_FOUND":"ACCOUNT_NOT_FOUND",message:"PRIVATE"}}});
      return route.fulfill({json:{id,version:1,sha256:"e".repeat(64),payload:{...attempt,name:"Lead",
        traits:result==="different"?{iris_pattern:"green"}:{}}}});
    });
    await save.press("Enter");
    const verify=panel.getByRole("button",{name:/Check version/});
    await expect(verify).toBeFocused();
    await expect(save).toBeDisabled();
    await expect(panel.getByRole("status")).not.toContainText("factory serve");
    expect(reads).toBe(0);
    await page.keyboard.down("Enter");await page.keyboard.down("Enter");await page.keyboard.up("Enter");
    if(result==="recorded"){
      await expect(panel.getByRole("status")).toContainText("Character v1 saved");
      await expect(field).toHaveValue("Lead");
      await expect(field).toBeDisabled();
    }else{
      await expect(panel.getByRole("status")).toContainText(result==="different"?"differs":result==="missing"?"not found":"Could not check");
      await expect(field).toHaveValue("  Lead  ");
      if(result==="denied")await expect(save).toBeDisabled();
      else await expect(save).toBeEnabled();
    }
    await expect(panel).not.toContainText("PRIVATE");
    expect(puts).toBe(1);expect(reads).toBe(1);expect(log.problems).toEqual([]);
  });
}

for(const lang of ["ru","en"] as const) test("FIXTURE storyboard replacement preserves work on a failed read · "+lang,async({page})=>{
  const log=await fixture(page,lang);
  const t=(ru:string,en:string)=>lang==="ru"?ru:en;
  const id="9d1571e1-be21-48f5-986b-75fcf2d10b3e";
  let reads=0;
  await page.route("**"+root,route=>route.fulfill({json:library([{id,kind:"plan",name:"Sample",version:2}])}));
  await page.route("**"+root+"/documents/plan/"+id,route=>{
    reads++;return route.fulfill({status:503,json:{detail:"unavailable"}});
  });
  await page.setViewportSize({width:320,height:820});
  await page.goto("/a/gaming/creative-library");
  await page.locator(".creative-studio nav").getByRole("button",{name:t("Раскадровка","Storyboard"),exact:true}).press("Enter");
  const title=page.getByLabel(t("Название ролика","Video title"),{exact:true});
  const saved=page.getByLabel(t("Сохранённые раскадровки","Saved storyboards"));
  const create=page.getByRole("button",{name:t("Новая раскадровка","New storyboard")});
  const dialog=page.getByRole("dialog");
  const discard=dialog.getByRole("button",{name:t("Отбросить изменения","Discard changes")});
  await title.fill("First draft");
  await saved.selectOption(id);
  await expect(dialog).toBeVisible();
  expect(reads).toBe(0);
  await discard.press("Enter");
  await expect(page.locator(".creative-studio [role=alert]")).toBeVisible();
  await expect(saved).toHaveValue("");
  await expect(title).toHaveValue("First draft");
  await create.press("Enter");
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(create).toBeFocused();
  await expect(title).toHaveValue("First draft");
  await create.press("Enter");
  await discard.press("Enter");
  await expect(title).toHaveValue("");
  expect(reads).toBe(1);
  expect(log.writes).toEqual([]);
  expect(log.problems).toEqual([]);
});
