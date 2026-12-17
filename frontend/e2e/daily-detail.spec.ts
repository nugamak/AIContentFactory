import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

for (const withProp of [false, true]) {
test("FIXTURE Daily take needs renewed consent and retains the profile · " + (withProp ? "owned prop" : "text"), async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const root = daily + "/entries/entry/assembly";
  const packet = "b".repeat(64);
  const writes: unknown[] = [];
  const prompt = "Blue cup\nBy the window\nKeep <handle> on the right";
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-13",stage:"PLANNED",plan_name:"Tea",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === root+"-options") return route.fulfill({json:{packet_sha256:packet,shots:[
      {number:1,scene_id:"scene",direction_sha256:packet,prompt:"Tea",options:[]}],history:[]}});
    if (path === root && req.method() === "GET") return route.fulfill({json:{job_id:null,state:null}});
    if (path === root+"/comfy") {
      if (req.method() === "POST") writes.push(req.postDataJSON());
      return route.fulfill({json:{eligible:true,configured:true,...(withProp ? {prop_sha256:"f".repeat(64)} : {}),...(writes.length ?
        {job_id:"job",prompt_id:"one",state:"QUEUED",profile:"wan-gguf-288x512/1"} :
        {detail_free_mb:3840,job_id:null,...(withProp ? {prop_prompt:prompt} : {})})}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.setViewportSize({width:390,height:844});
  const open = async () => {
    await page.getByText("Edit a video from references",{exact:true}).click();
    await page.getByText("Generate a take",{exact:true}).press("Enter");
  };
  await page.goto("/a/gaming/daily");
  await open();
  const choice = page.getByLabel("Take detail");
  await expect(choice).toHaveValue("quick");
  const heading = page.getByText("Prompt for Wan", {exact:true});
  if (withProp) {
    await expect(heading).toBeVisible();
    await expect(page.getByText("Keep <handle>")).toHaveJSProperty("textContent", prompt);
    await expect(page.getByText(/Separate camera, lighting/)).toBeVisible();
  } else await expect(heading).toHaveCount(0);
  expect(writes).toEqual([]);
  await page.getByLabel("Permission for editing").fill("Fictional cup");
  const consent = page.getByRole("checkbox",{name:/I hold the rights to generate/});
  await consent.check();
  await choice.selectOption("detail");
  await expect(page.getByText(/3840 MB/)).toBeVisible();
  const submit = page.getByRole("button",{name:"Queue generation"});
  await expect(consent).not.toBeChecked();
  await expect(submit).toBeDisabled();
  await consent.check();
  if (withProp) {
    await expect(submit).toBeDisabled();
    await page.getByLabel(/I own this object image/).check();
    await expect(consent).not.toBeChecked();
    await consent.check();
  }
  await submit.press("Enter");
  await expect(page.getByText(/288 × 512/)).toBeVisible();
  await page.reload();
  await open();
  await expect(page.getByText(/288 × 512/)).toBeVisible();
  await expect(submit).toHaveCount(0);
  await expect(heading).toHaveCount(0);
  if (withProp) await expect(page.getByText("f".repeat(64),{exact:true})).toBeVisible();
  expect(writes).toEqual([{packet_sha256:packet,scene_id:"scene",provider:"COMFYUI_LOCAL",
    ...(withProp ? {prop_sha256:"f".repeat(64)} : {}),profile:"wan-gguf-288x512/1",rights:"OWN",evidence:"Fictional cup",confirmed:true}]);
});
}

test("FIXTURE local motion requires fresh consent on the exact artwork and text", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const root = daily + "/entries/entry/assembly";
  const packet = "b".repeat(64);
  const writes: unknown[] = [];
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-13",stage:"PLANNED",plan_name:"Tea",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === root+"-options") return route.fulfill({json:{packet_sha256:packet,shots:[],history:[],
      motion:{recipe:"paper-current/2",prop_sha256:packet,available:true,voice:"piper-denis-ru/1",
        moves:[{shot:1,direction:1,close:false,from:[50,280,50],to:[80,256,50]}]}}});
    if (path === root && req.method() === "GET") return route.fulfill({json:{job_id:null,state:"NOT_STARTED"}});
    if (path === daily+"/entries/entry/motion-episode" && req.method() === "POST") {
      writes.push(req.postDataJSON());
      return route.fulfill({json:{job_id:"guided-123"}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.setViewportSize({width:390,height:844});
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  const button = page.getByRole("button",{name:"Generate moving episode"});
  await expect(button).toBeDisabled();
  const origin = page.getByLabel("Origin of artwork and text");
  await origin.fill("My artwork");
  const consent = page.getByLabel(/I own the artwork/);
  await consent.check();
  await origin.fill("My artwork and text");
  await expect(button).toBeDisabled();
  await consent.check();
  await button.click();
  await expect(page.getByText("guided-123")).toBeVisible();
  expect(writes).toEqual([{packet_sha256:packet,prop_sha256:packet,recipe:"paper-current/2",
    confirmed:true,rights_confirmed:true,evidence:"My artwork and text"}]);
});
