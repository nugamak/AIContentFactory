import { test, expect } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { randomUUID } from "node:crypto";

test("offline creative library binds an immutable character version to a three-shot plan", async ({page,context,baseURL})=>{
  await context.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await context.grantPermissions(["clipboard-read","clipboard-write"]);
  expect((await page.request.put("/api/ui/preferences",{headers:{"X-Factory-Request":"1"},data:{language:"en"}})).ok()).toBe(true);
  const outbound:string[]=[];
  await context.route(/^https?:\/\//,async route=>{
    if (new URL(route.request().url()).origin!==new URL(baseURL!).origin){outbound.push(route.request().url());await route.abort();}
    else await route.fallback();
  });
  await page.goto("/a/gaming/content");
  await expect(page.locator("html")).toHaveAttribute("lang","en");
  const entry=page.getByRole("main").getByRole("link",{name:/Creative Library|Библиотека создания видео/});
  await expect(entry).toBeVisible();await entry.click();
  const nav=page.getByRole("navigation",{name:/Library sections|Разделы библиотеки/});
  await expect(nav.getByRole("button")).toHaveCount(8);
  const search=page.getByRole("searchbox");await search.fill("doesnotexist");
  await expect(page.getByText(/No cards match|нет карточек/)).toBeVisible();await search.fill("dolly");
  const capture=process.env.CREATIVE_EVIDENCE_DIR;
  if(capture)await mkdir(capture,{recursive:true});
  for(const width of [1280,820,390,360]){
    await page.setViewportSize({width,height:900});await search.focus();await expect(search).toBeFocused();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    if(capture)await page.screenshot({path:path.join(capture,"catalog-"+width+".png")});
  }
  const title="Aya "+Date.now();
  await nav.getByRole("button",{name:/Characters|Персонажи/}).press("Enter");
  await page.getByLabel(/Character name|Имя персонажа/).fill(title);
  await page.getByText(/Eyes and eyelids|Глаза и веки/,{exact:true}).click();
  await page.getByLabel(/Iris pattern|Рисунок радужки/).fill("UNKNOWN");
  await page.getByRole("button",{name:/Save character version|Сохранить версию персонажа/}).click();
  await expect(page.getByText(/v1 · Identity Locked/)).toBeVisible();
  await nav.getByRole("button",{name:/Workflow presets|Процессы/}).click();
  await page.getByRole("button",{name:/Apply three scenes|Применить три сцены/}).click();
  await page.getByLabel(/Video title|Название ролика/).fill("A local test video");
  await page.getByRole("button",{name:/Freeze storyboard|Сохранить раскадровку/}).click();
  await expect(page.getByRole("heading",{name:/Prompt preview|Предпросмотр промпта/})).toBeVisible();
  await expect(page.locator(".creative-studio pre")).toHaveCount(3);
  if(capture)await page.screenshot({path:path.join(capture,"storyboard-360.png")});
  await page.getByRole("button",{name:"Copy prompt",exact:true}).click();
  expect(await page.evaluate(()=>navigator.clipboard.readText())).toContain(title);
  const download=page.waitForEvent("download");await page.getByRole("button",{name:/Export JSON|Экспорт JSON/}).click();
  expect((await download).suggestedFilename()).toMatch(/^storyboard-[a-f0-9]{12}\.json$/);
  const comparison = page.getByRole("region", {name:"Revision comparison"});
  await expect(comparison).toHaveCount(0);
  await page.getByRole("button", {name:/^Shot 2 ·/}).click();
  await page.getByLabel("Dialogue and voice").fill("Bring the mechanism into view.");
  await page.getByRole("button", {name:"Compile prompt"}).click();
  await expect(comparison.getByRole("listitem")).toHaveCount(1);
  await expect(comparison.getByRole("listitem")).toContainText("Shot 2");
  await expect(comparison.getByRole("listitem")).toContainText("dialogue");
  await page.getByRole("combobox", {name:"Resolution", exact:true}).selectOption("1080p");
  await page.getByRole("button", {name:"Compile prompt"}).click();
  await expect(comparison).toContainText("resolution 720p → 1080p");
  const titleField=page.getByLabel("Video title");
  await titleField.fill("Draft kept on conflict");
  await page.route("**/creative-library/plans/*",route=>route.fulfill({status:409,json:{detail:{code:"STALE_VERSION",message:"Version conflict"}}}));
  await page.getByRole("button",{name:"Freeze storyboard"}).click();
  await expect(page.getByRole("alert")).toContainText("Your draft is still open");
  await expect(titleField).toHaveValue("Draft kept on conflict");
  expect((await page.request.put("/api/ui/preferences",{headers:{"X-Factory-Request":"1"},data:{language:"ru"}})).ok()).toBe(true);
  await page.reload();
  await expect(page.getByRole("heading",{name:"Библиотека создания видео"})).toBeVisible();
  expect(outbound).toEqual([]);
});

test("a second storyboard can reuse exact character revisions after the appearance changes", async ({page}) => {
  await page.request.put("/api/ui/preferences", {headers: {"X-Factory-Request":"1"}, data: {language:"en"}});
  const root = "/api/accounts/gaming/creative-library";
  const primary = randomUUID(), secondary = randomUUID();
  for (const [id, name] of [[primary, "Lead"], [secondary, "Partner"]] as const) {
    for (const [index, trait] of ["amber rings", "gray flecks"].entries()) {
      const response = await page.request.put(root + "/characters/" + id + "?expected=" + index, {
        headers: {"X-Factory-Request":"1"},
        data: {name, person:"fictional", traits:{iris_pattern:trait}},
      });
      expect(response.ok()).toBe(true);
    }
  }
  await page.goto("/a/gaming/creative-library");
  const nav = page.getByRole("navigation", {name:"Library sections"});
  const board = nav.getByRole("button", {name:"Storyboard"});
  await board.click();
  const choice = (name:string) => page.getByRole("combobox", {name, exact:true});
  const lead = choice("Character and version");
  const leadVersion = choice("Primary character version");
  const partnerVersion = choice("Second character version");
  await nav.getByRole("button", {name:"Characters",exact:true}).click();
  await choice("Saved characters").selectOption(secondary);
  await expect(page.getByLabel("Character name")).toHaveValue("Partner");
  await board.click();
  await expect(lead).toHaveValue("");
  await lead.selectOption(primary);
  await expect(leadVersion).toHaveValue("2");
  await leadVersion.selectOption("1");
  await choice("Second character").selectOption(secondary);
  await partnerVersion.selectOption("1");
  await expect(lead.locator(`option[value="${secondary}"]`)).toHaveJSProperty("disabled", true);
  await expect(choice("Second character").locator(`option[value="${primary}"]`)).toHaveJSProperty("disabled", true);
  await nav.getByRole("button", {name:"Characters",exact:true}).click();
  await choice("Saved characters").selectOption(primary);
  await expect(page.getByLabel("Character name")).toHaveValue("Lead");
  await board.click();
  await expect(lead).toHaveValue(primary);
  await expect(leadVersion).toHaveValue("1");
  await expect(partnerVersion).toHaveValue("1");
  await page.getByLabel("Video title").fill("First storyboard");
  await page.getByLabel("Video goal").fill("Compare the two characters");
  await page.getByLabel("Location",{exact:true}).fill("Studio");
  await page.getByLabel("Main action",{exact:true}).fill("The actors face the camera");
  const freeze = page.getByRole("button", {name:"Freeze storyboard"});
  const saved = page.waitForResponse(r => r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
  await freeze.click();
  const first = await (await saved).json();
  expect(first.payload.document.plan.character).toEqual({id:primary,version:1});
  expect(first.payload.document.plan.second_character).toEqual({id:secondary,version:1});
  expect(first.payload.document.plan.shots[0].bindings).toBeNull();
  const prompt = page.locator(".creative-studio pre");
  await expect(prompt).toContainText("amber rings");
  await expect(prompt).not.toContainText("gray flecks");
  await page.getByRole("button", {name:"New storyboard"}).click();
  await lead.selectOption(primary);
  await leadVersion.selectOption("1");
  await page.getByLabel("Video title").fill("Another storyboard");
  await page.getByLabel("Video goal").fill("Reuse the saved appearance");
  await page.getByLabel("Location",{exact:true}).fill("Garden");
  await page.getByLabel("Main action",{exact:true}).fill("The lead walks");
  const savedAgain = page.waitForResponse(r => r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
  await freeze.click();
  const second = await (await savedAgain).json();
  expect(second.id).not.toBe(first.id);
  expect(second.payload.document.character.sha256).toBe(first.payload.document.character.sha256);
  await expect(prompt).toContainText("amber rings");
  await leadVersion.selectOption("2");
  await expect(prompt).toHaveCount(0);
  await page.getByRole("button",{name:"Compile prompt"}).click();
  await expect(prompt).toContainText("gray flecks");
  await expect(prompt).not.toContainText("amber rings");
});

test("switching character versions preserves eligible explicit shot references only", async ({page}) => {
  const root = "/api/accounts/gaming/creative-library";
  const headers = {"X-Factory-Request":"1"};
  await page.request.put("/api/ui/preferences", {headers, data:{language:"en"}});
  const image = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3WQAAAAASUVORK5CYII=", "base64");
  const media = await page.request.post(root+"/references?media=image&rights=OWN", {headers,data:image});
  expect(media.ok()).toBe(true);
  const {digest} = await media.json();
  const a = randomUUID(), b = randomUUID();
  const saveActor = async (id:string,name:string,expected:number,roles:string[]) => {
    const references = roles.map(role => ({role, digest, rights:"OWN", evidence:"Test fixture"}));
    const saved = await page.request.put(root+"/characters/"+id+"?expected="+expected, {
      headers, data:{name, person:"fictional", traits:{}, references},
    });
    expect(saved.ok()).toBe(true);
  };
  await saveActor(a,"First actor",0,["front","profile","expression"]);
  await saveActor(a,"First actor",1,["front","prop"]);
  await saveActor(b,"Other actor",0,["front"]);
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  const select = (name:string) => page.getByRole("combobox",{name,exact:true});
  await select("Character and version").selectOption(a);
  await select("Primary character version").selectOption("1");
  await select("Second character").selectOption(b);
  const ref = (actor:string,role:string) => page.getByRole("checkbox",{name:actor+" · "+role+" · "+digest.slice(0,8),exact:true});
  await expect(ref("Other actor","front")).toBeChecked();
  await ref("First actor","expression").uncheck();
  const revisionUrl = new URL(root+"/documents/character/"+a, page.url());
  revisionUrl.searchParams.set("version","2");
  await page.route(revisionUrl.href, route => route.fulfill({status:503, json:{detail:"Temporarily unavailable"}}), {times:1});
  await select("Primary character version").selectOption("2");
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(select("Primary character version")).toHaveValue("1");
  await expect(ref("First actor","profile")).toBeChecked();
  await select("Primary character version").selectOption("2");
  await expect(ref("First actor","prop")).not.toBeChecked();
  await expect(ref("First actor","front")).toBeChecked();
  await expect(ref("Other actor","front")).toBeChecked();
  await expect(ref("First actor","profile")).toHaveCount(0);
  await expect(page.getByText("Unavailable character references were removed from the shots. Review the selection.")).toBeVisible();
  await page.getByLabel("Video title").fill("Pinned references");
  await page.getByLabel("Video goal").fill("Preserve the chosen references");
  await page.getByLabel("Location",{exact:true}).fill("Studio");
  await page.getByLabel("Main action",{exact:true}).fill("Two actors meet");
  const response = page.waitForResponse(r => r.url().endsWith(root+"/preview"));
  await page.getByRole("button",{name:"Compile prompt"}).click();
  const preview = await response;
  expect(preview.ok()).toBe(true);
  const {document} = await preview.json();
  expect(document.plan.shots[0].bindings.sort()).toEqual([a+":front:"+digest,b+":front:"+digest].sort());
  await ref("First actor","front").uncheck();
  await ref("Other actor","front").uncheck();
  await select("Primary character version").selectOption("1");
  await expect(ref("First actor","profile")).not.toBeChecked();
  const emptyPreview = page.waitForResponse(r => r.url().endsWith(root+"/preview"));
  await page.getByRole("button",{name:"Compile prompt"}).click();
  const cleared = await (await emptyPreview).json();
  expect(cleared.document.plan.shots[0].bindings).toEqual([]);
});

test("a delayed character save cannot fill the lead of a different storyboard", async ({page}) => {
  await page.request.put("/api/ui/preferences", {headers:{"X-Factory-Request":"1"},data:{language:"en"}});
  await page.goto("/a/gaming/creative-library");
  const nav = page.getByRole("navigation", {name:"Library sections"});
  await nav.getByRole("button",{name:"Characters",exact:true}).click();
  await page.getByLabel("Character name").fill("Delayed save");
  let resume = () => {};
  const hold = new Promise<void>(resolve => {resume = resolve});
  const endpoint = "**/creative-library/characters/*";
  await page.route(endpoint, async route => {await hold; await route.continue()});
  const sent = page.waitForRequest(endpoint);
  await page.getByRole("button",{name:"Save character version"}).click();
  await sent;
  const board = nav.getByRole("button",{name:"Storyboard"});
  await board.click();
  await page.getByRole("button",{name:"New storyboard"}).click();
  const response = page.waitForResponse(endpoint);
  resume();
  expect((await response).ok()).toBe(true);
  const lead = page.getByRole("combobox",{name:"Character and version",exact:true});
  await expect(lead.getByRole("option",{name:"Delayed save"})).toBeAttached();
  await expect(lead).toHaveValue("");
});

test("camera duration suggestions follow the selected move and preserve the author's timing", async ({page}) => {
  await page.request.put("/api/ui/preferences", {headers:{"X-Factory-Request":"1"},data:{language:"en"}});
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  const camera=page.getByRole("combobox",{name:"Camera",exact:true});
  const duration=page.getByRole("spinbutton",{name:"Duration, s",exact:true});
  await duration.fill("9");
  for(const [id,range] of [["camera.static","4–6"],["camera.crash_zoom_in","2–3"],["camera.orbit_clockwise","6–10"]]){
    await camera.selectOption(id);
    await expect(page.getByText("Suggested camera move duration "+range+" s.",{exact:false})).toBeVisible();
    await expect(duration).toHaveValue("9");
  }
  await expect(page.getByRole("link",{name:"CC BY 4.0",exact:true})).toHaveAttribute("href","https://creativecommons.org/licenses/by/4.0/");
  await camera.selectOption("camera.cam_top_down_product");
  await expect(page.getByText("Suggested camera move duration",{exact:false})).toHaveCount(0);
  await expect(duration).toHaveValue("9");
});

test("stage placement survives dragging, revision comparison and reopening either take", async ({page}) => {
  const root = "/api/accounts/gaming/creative-library";
  const headers = {"X-Factory-Request": "1"};
  await page.request.put("/api/ui/preferences", {headers, data: {language: "en"}});
  const actors = [randomUUID(), randomUUID()];
  for (const [i,id] of actors.entries()) {
    expect((await page.request.put(root + "/characters/" + id + "?expected=0", {
      headers, data: {name: ["Mira","Tavi"][i], person: "fictional", traits: {}}
    })).ok()).toBe(true);
  }
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button", {name: "Storyboard", exact: true}).click();
  await page.getByLabel("Video title").fill("Lamp rehearsal");
  await page.getByLabel("Video goal").fill("Find the lamp");
  await page.getByLabel("Character and version").selectOption(actors[0]);
  await page.getByRole("combobox",{name:"Second character",exact:true}).selectOption(actors[1]);
  await page.getByLabel("Location", {exact:true}).fill("Workshop");
  await page.getByLabel("Main action", {exact:true}).fill("Tavi finds the lamp");
  await page.getByRole("button", {name:"Add stage placement"}).click();
  const map=page.getByLabel("Stage plan from above");
  const heading=page.getByRole("spinbutton",{name:"Facing, °",exact:true});
  const moveMarker=page.getByLabel("Move marker");
  const primaryArrow=map.locator('[data-marker="primary"] path[data-facing]');
  const secondaryArrow=map.locator('[data-marker="secondary"] path[data-facing]');
  await expect(primaryArrow).toHaveCount(0);
  await heading.fill("0");
  await expect(primaryArrow).toHaveAttribute("data-facing","0");
  await moveMarker.selectOption("secondary");
  await heading.fill("180");
  await page.getByLabel("Z metres").fill("-1.9");
  await expect(heading).toHaveValue("180");
  await page.getByLabel("Z metres").fill("-2");
  await expect(secondaryArrow).toHaveAttribute("data-facing","180");
  await page.getByLabel("Camera focus").selectOption("secondary");
  const aspect = page.getByRole("combobox", {name:"Aspect ratio", exact:true});
  const framing = page.getByRole("list", {name:"Horizontal framing of markers"});
  const primary = framing.getByRole("listitem").filter({hasText:"Primary character"});
  const lamp = framing.getByRole("listitem").filter({hasText:"Lamp"});
  await expect(framing).toHaveCount(0);
  await page.getByLabel("Focal length, mm", {exact:true}).fill("24");
  await page.getByRole("checkbox", {name:/Calculate field of view/}).check();
  await aspect.selectOption("16:9");
  await expect(primary).toHaveText("Primary character · Within horizontal frame");
  await aspect.selectOption("9:16");
  await expect(primary).toHaveText("Primary character · Outside side boundary");
  await aspect.selectOption("adaptive");
  await expect(framing).toHaveCount(0);
  await aspect.selectOption("16:9");
  await page.getByLabel("Move marker").selectOption("prop");
  await page.getByLabel("Z metres").fill("4");
  await expect(lamp).toHaveText("Lamp · At or behind camera");
  await page.getByLabel("Z metres").fill("0");
  await expect(lamp).toHaveText("Lamp · Within horizontal frame");
  async function freeze() {
    const response=page.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
    await page.getByRole("button",{name:"Freeze storyboard"}).click();
    const saved=await response;
    expect(saved.ok()).toBe(true);
    return saved.json();
  }
  const first=await freeze();
  expect(first.payload.document.shots[0].prompt).toContain("Mira faces the camera.");
  expect(first.payload.document.shots[0].prompt).toContain("Tavi has their back to the camera.");
  await map.scrollIntoViewIfNeeded();
  const camera=await map.locator('[data-marker="camera"] circle').boundingBox();
  const bounds=await map.boundingBox();
  if(!camera || !bounds)throw new Error("Stage markers must be visible");
  await page.mouse.move(camera.x+camera.width/2,camera.y+camera.height/2);
  await page.mouse.down();
  await page.mouse.move(bounds.x+bounds.width*0.725,bounds.y+bounds.height/2,{steps:5});
  await page.mouse.up();
  await expect(page.getByLabel("Move marker")).toHaveValue("camera");
  await expect(page.getByLabel("X metres")).toHaveValue("2");
  await page.getByLabel("Z metres").fill("2");
  await moveMarker.selectOption("primary");
  await heading.fill("90");
  await moveMarker.selectOption("camera");
  await page.getByRole("button",{name:"Compile prompt"}).click();
  await expect(page.getByRole("region",{name:"Revision comparison"})).toContainText("stage placement");
  const next=await freeze();
  expect(next.payload.document.shots[0].stage_plan.yaw_deg).toBe(0);
  expect(next.payload.document.shots[0].prompt).toContain("Mira is side-on to the camera.");
  expect(first.payload.sha256).not.toBe(next.payload.sha256);
  for(const [version,x,status,facing] of [["1","0","Within horizontal frame","0"],["2","2","Outside side boundary","90"]]) {
    await page.getByRole("combobox",{name:"Version",exact:true}).selectOption(version);
    await expect(page.getByLabel("X metres")).toHaveValue(x);
    await expect(primary).toHaveText("Primary character · "+status);
    await expect(primaryArrow).toHaveAttribute("data-facing",facing);
    await expect(secondaryArrow).toHaveAttribute("data-facing","180");
  }
  await moveMarker.selectOption("primary");
  await heading.fill("");
  await expect(primaryArrow).toHaveCount(0);
  await expect(secondaryArrow).toHaveAttribute("data-facing","180");
  await heading.fill("90");
  await expect(primaryArrow).toHaveAttribute("data-facing","90");
  if(process.env.CREATIVE_EVIDENCE_DIR){
    await mkdir(process.env.CREATIVE_EVIDENCE_DIR,{recursive:true});
    const stage = page.getByRole("group",{name:"Stage placement",exact:true});
    await page.setViewportSize({width:1280,height:1100});
    await stage.evaluate(element=>element.scrollIntoView({block:"center"}));
    await stage.screenshot({path:path.join(process.env.CREATIVE_EVIDENCE_DIR,"stage-revision-2.png")});
  }
});

test("director cues are optional, keyboard-operable and saved with the storyboard", async ({page}) => {
  const root = "/api/accounts/gaming/creative-library";
  const headers = {"X-Factory-Request": "1"};
  await page.request.put("/api/ui/preferences", {headers, data: {language: "en"}});
  const id = randomUUID();
  expect((await page.request.put(root + "/characters/" + id + "?expected=0", {
    headers, data: {name: "Director rehearsal", person: "fictional", traits: {iris_pattern: "amber rings"}},
  })).ok()).toBe(true);
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button", {name: "Storyboard", exact: true}).click();
  await page.getByLabel("Video title").fill("Director rehearsal");
  await page.getByLabel("Video goal").fill("Show the build in progress");
  await page.getByLabel("Character and version").selectOption(id);
  await page.getByLabel("Location", {exact: true}).fill("Workshop");
  await page.getByLabel("Main action", {exact: true}).fill("Mira opens the case");
  const summary = page.getByText("Director cues", {exact: true});
  await summary.press("Enter");
  const enable = page.getByRole("checkbox", {name: "Apply cues to storyboard"});
  await expect(enable).not.toBeChecked();
  await enable.press("Space");
  await expect(enable).toBeFocused();
  await page.getByLabel("Camera move trigger").fill("the latch releases");
  await page.getByLabel("Cue strength").selectOption("strong");
  await page.getByLabel("Key light source").fill("desk lamp");
  await page.getByLabel("Key light side").selectOption("right");
  const capture = process.env.CREATIVE_EVIDENCE_DIR;
  if (capture) await mkdir(capture, {recursive: true});
  for (const width of [1280, 820, 390, 360]) {
    await page.setViewportSize({width, height: 900});
    await page.getByLabel("Camera move trigger").focus();
    await expect(page.getByLabel("Camera move trigger")).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (capture) await page.screenshot({path: path.join(capture, "director-" + width + ".png")});
  }
  const saved = page.waitForResponse(response => response.request().method() === "PUT" && response.url().includes(root + "/plans/"));
  await page.getByRole("button", {name: "Freeze storyboard"}).click();
  const frozen = await (await saved).json();
  expect(frozen.payload.document.plan.character).toEqual({id, version: 1});
  expect(frozen.payload.document.shots[0].director.mode).toBe("PLANNING_TEXT");
  await expect(page.locator(".creative-studio pre")).toContainText("the latch releases");
  await expect(page.locator(".creative-studio pre")).toContainText("desk lamp on the right");
  await enable.press("Space");
  await page.getByRole("button", {name: "Compile prompt"}).click();
  await expect(page.locator(".creative-studio pre")).not.toContainText("the latch releases");
  await expect(page.locator(".creative-studio pre")).not.toContainText("desk lamp on the right");
  await enable.press("Space");
  await expect(page.getByLabel("Camera move trigger")).toHaveValue("the latch releases");
  await expect(page.getByLabel("Cue strength")).toHaveValue("strong");
});
