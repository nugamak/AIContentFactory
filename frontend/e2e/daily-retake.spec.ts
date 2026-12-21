import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE a linked middle retake needs local consent, explicit selection and a fresh audio binding", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social", daily=social+"/daily", root=daily+"/entries/entry/assembly";
  const packet = "a".repeat(64), alternate="b".repeat(64), offer="c".repeat(64);
  const old = ["1","2","3"].map(n=>n.repeat(64));
  const line = {scene_id:"s2",visual_sha256:old[1],push_in:false,caption:"A leaf!",
    digest:"e".repeat(64),rights:"OWN",evidence:"Owned dialogue"};
  const original = {
    job_id:"baseline", current_entry:true, narration:null, cadence:"wan-5-to-24/1",
    takes:Object.fromEntries(old.map((digest,i)=>["s"+(i+1),{digest,push_in:false,line:i===1?line:null}])),
  };
  const writes:unknown[]=[];
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (path===social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path===daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-17",stage:"PLANNED",plan_name:"Boat",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path===daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path===root+"-options") return route.fulfill({json:{packet_sha256:packet,history:[original],
      shots:old.map((digest,i)=>({number:i+1,scene_id:"s"+(i+1),direction_sha256:packet,prompt:"Boat",
        options:[{digest,role:"returned_take",media:"video"},...(i===1 && writes.length ?
          [{digest:alternate,role:"returned_take",media:"video",retake_of_sha256:digest}]:[])]}))}});
    if (req.method()==="POST") writes.push([path, req.postDataJSON()]);
    if (path===root+"/comfy/retake") return route.fulfill({json:{job_id:"new"}});
    if (path===root+"/comfy") return route.fulfill({json:{job_id:"old",state:"COMPLETED",phase:"ATTACHED",
      take_sha256:old[1],retake:{enabled:true,offer,original_seed:71,seed:81,prompt:"Boat",
        ...(writes.length?{state:"COMPLETED",job_id:"new",phase:"ATTACHED",take_sha256:alternate}:{})}}});
    if (path===root) return route.fulfill({json:{job_id:"baseline",state:"COMPLETED"}});
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  await page.getByLabel("Restore selections from an edit").selectOption("baseline");
  await page.getByText("Generate a take",{exact:true}).nth(1).click();
  const panel = page.getByTestId("wan-retake");
  await expect(panel).toContainText("71 → 81");
  const generate = panel.getByRole("button",{name:"Generate alternate shot 2"});
  await expect(generate).toBeDisabled();
  await panel.getByRole("checkbox").check();
  await generate.click();
  const apply = panel.getByRole("button",{name:/Select the alternate take/});
  await expect(apply).toBeVisible();
  expect(writes).toEqual([[root+"/comfy/retake",{scene_id:"s2",packet_sha256:packet,confirmed:true,offer}]]);
  await expect(page.getByTestId("wan-binding")).toHaveCount(0);
  const permission=page.getByRole("checkbox",{name:/I have permission to edit/});
  await permission.check();
  await apply.click();
  await expect(permission).not.toBeChecked();
  const rebind = page.getByRole("button",{name:/Rebind saved dialogue and caption/});
  await expect(rebind).toContainText(line.caption);
  await permission.check();
  await rebind.click();
  await expect(permission).not.toBeChecked();
  await permission.check();
  await page.getByRole("button",{name:"Render 15-second video"}).click();
  await expect.poll(()=>writes.length).toBe(2);
  expect(writes[1]).toEqual([root,expect.objectContaining({cadence:original.cadence,
    choices:[old[0],alternate,old[2]],lines:[{...line,visual_sha256:alternate}]})]);
});
