import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE replaced dialogue requires both consents and a failed automated edit retries locally", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const entry = daily + "/entries/entry";
  const media = "/api/accounts/gaming/creative-library/references";
  const video = "a".repeat(64), packet = "b".repeat(64), caption = "The bench is ready.";
  const writes: {path:string;body:unknown}[] = [];
  let state = {job_id:null as string|null,state:"NOT_STARTED",error_code:null as string|null};
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-11",stage:"PLANNED",plan_name:"Mira",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === entry+"/assembly-options") return route.fulfill({json:{packet_sha256:packet,shots:[{number:1,scene_id:"scene",
      direction_sha256:packet,prompt:"Workshop",saved_dialogue:caption,options:[{digest:video,role:"returned_take",media:"video"}]}]}});
    if (path === media && req.method() === "POST") {
      return route.fulfill({json:{digest:createHash("sha256").update(req.postDataBuffer()!).digest("hex")}});
    }
    if (path === entry+"/approved-episode" && req.method() === "POST") {
      writes.push({path,body:req.postDataJSON()});
      state = {job_id:"failed",state:"FAILED",error_code:"CUT_DIALOGUE_TOO_LONG"};
      return route.fulfill({json:{job_id:"episode",assembly_job_id:state.job_id}});
    }
    if (path === entry+"/assembly") {
      if (req.method() === "POST") {
        writes.push({path,body:req.postDataJSON()});
        state = {job_id:"local-retry",state:"QUEUED",error_code:null};
      }
      return route.fulfill({json:state});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  await page.getByLabel("Shot 1",{exact:true}).selectOption(video);
  await page.getByText("Selected take dialogue",{exact:true}).click();
  const input = page.getByLabel("Dialogue WAV",{exact:true});
  const original = Buffer.from("original");
  const replacement = Buffer.from("replacement");
  await input.setInputFiles({name:"line.wav",mimeType:"audio/wav",buffer:original});
  await page.getByLabel("Dialogue rights basis").fill("Original local recording");
  await page.getByLabel("Caption during dialogue").fill(caption);
  const local = page.getByRole("checkbox",{name:/I have permission to edit/});
  const whole = page.getByRole("checkbox",{name:/I confirm rights to the whole video/});
  const automatic = page.getByRole("button",{name:"Assemble and send to Review"});
  await local.check();
  await whole.check();
  await expect(automatic).toBeEnabled();
  await input.setInputFiles({name:"line.wav",mimeType:"audio/wav",buffer:replacement});
  await expect(local).not.toBeChecked();
  await expect(whole).not.toBeChecked();
  await local.check();
  await expect(automatic).toHaveCount(0);
  expect(writes).toEqual([]);
  await whole.check();
  await automatic.click();
  await expect(page.getByRole("alert").filter({hasText:"A recording is longer than its shot"})).toBeVisible();
  const errorCode = page.getByText("CUT_DIALOGUE_TOO_LONG",{exact:true});
  await expect(errorCode).toBeHidden();
  await page.getByText("Error code",{exact:true}).click();
  await expect(errorCode).toBeVisible();
  await expect(page.getByText(/Retry the local edit\. When it is ready/)).toBeVisible();
  await expect(whole).toHaveCount(0);
  await page.getByRole("button",{name:"Retry the local edit",exact:true}).click();
  const digest = createHash("sha256").update(replacement).digest("hex");
  await expect.poll(()=>writes).toMatchObject([
    {path:entry+"/approved-episode",body:{rights_confirmed:true,lines:[{digest,caption}]}},
    {path:entry+"/assembly",body:{previous_job_id:"failed",lines:[{digest,caption}]}},
  ]);
});

for (const lang of ["en", "ru"]) {
  test("FIXTURE Daily explains caption failures without retrying " + lang, async ({page}) => {
    const fixtures = fixtureResponses(), social = "/api/accounts/gaming/social";
    fixtures["/api/ui/preferences"] = {language:lang};
    fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
    const writes: string[] = [];
    let error = "CUT_CAPTION_PATH_TOO_LONG";
    await page.route("**/api/**", route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (req.method() !== "GET") writes.push(path);
      if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
      if (path === social+"/daily") return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
        entries:[{id:"entry",day:"2026-12-11",stage:"PLANNED",plan_name:"Mira",candidate_runs:[]}] }});
      if (path === social+"/daily/episodes") return route.fulfill({json:{episodes:[]}});
      if (path === social+"/daily/entries/entry/assembly-options") return route.fulfill({json:{packet_sha256:"a".repeat(64),shots:[]}});
      if (path === social+"/daily/entries/entry/assembly") return route.fulfill({json:{job_id:"failed",state:"FAILED",error_code:error}});
      return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
    });
    await page.addInitScript(l => localStorage.setItem("aicf.lang", l), lang);
    await page.setViewportSize({width:390,height:844});
    const en = lang === "en";
    for (const [code, explanation] of [
      ["CUT_CAPTION_PATH_TOO_LONG", en ? "Use a shorter path" : "более короткий путь"],
      ["CUT_CAPTION_FONT_INVALID", en ? "Restore the font" : "Восстановите шрифт"],
    ]) {
      error = code;
      await page.goto("/a/gaming/daily");
      await page.getByText(en ? "Edit a video from references" : "Собрать ролик из референсов",{exact:true}).press("Enter");
      await expect(page.getByRole("alert").filter({hasText:explanation})).toBeVisible();
      await expect(page.getByText(code,{exact:true})).toBeHidden();
    }
    expect(writes).toEqual([]);
  });
}
