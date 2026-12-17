import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE keeps the PNG colour recipe opt-in, restorable and off mixed edits", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const root = daily + "/entries/entry/assembly";
  const png = "a".repeat(64), packet = "b".repeat(64), take = "c".repeat(64);
  const old = {job_id:"base",current_entry:true,narration:null,takes:{scene:{digest:png,push_in:false,line:null}}};
  const revised = {...old,job_id:"current",png_color_recipe:"png-bt709/1"};
  const writes: unknown[] = [];
  await page.route("**/api/**", route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-17",stage:"PLANNED",plan_name:"Cup",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === root+"-options") return route.fulfill({json:{packet_sha256:packet,png_color_choices:[png],
      shots:[{number:1,scene_id:"scene",prompt:"Cup",options:[
        {digest:png,role:"prop",media:"image"},{digest:take,role:"returned_take",media:"video"}]}],history:[revised,old]}});
    if (path === root) {
      if (request.method()==="POST") writes.push(request.postDataJSON());
      return route.fulfill({json:{state:"NOT_STARTED",job_id:null}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  const version = page.getByLabel("Restore selections from an edit");
  const colour = page.getByLabel(/Match PNG colours/);
  const consent = page.getByLabel(/I have permission to edit/);
  const render = page.getByRole("button",{name:"Render 15-second video"});
  await version.selectOption("current");
  await expect(colour).toBeChecked();
  await version.selectOption("base");
  await expect(colour).not.toBeChecked();
  await consent.check();
  await colour.check();
  await expect(consent).not.toBeChecked();
  await page.getByRole("button",{name:"Undo layer changes"}).click();
  await expect(colour).not.toBeChecked();
  await colour.check();
  await consent.check();
  await render.click();
  await expect.poll(()=>writes).toMatchObject([{choices:[png],png_color_recipe:"png-bt709/1"}]);
  await page.getByRole("combobox",{name:"Shot 1",exact:true}).selectOption(take);
  await expect(colour).toHaveCount(0);
  await consent.check();
  await render.click();
  await expect.poll(()=>writes.length).toBe(2);
  expect(writes[1]).not.toHaveProperty("png_color_recipe");
});
