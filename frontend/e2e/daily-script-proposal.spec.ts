import {expect, test} from "@playwright/test";
import {fixtureResponses} from "./fixtures/review-r409";

test("FIXTURE request one local proposal and review its exact job in the storyboard", async ({page}) => {
  const data = fixtureResponses();
  data["/api/ui/preferences"] = {language:"en"};
  data["/api/accounts"] = [{slug:"gaming", name:"Gaming", id:"one", status:"ACTIVE"}];
  const root = "/api/accounts/gaming/social";
  const packet = "b".repeat(64);
  const writes: {path:string; body:unknown}[] = [];
  let submitted = false, checked = 0;
  const card = {job_id:null, state:"NOT_STARTED", packet_sha256:packet, model_available:true,
    model:"fixture only", unavailable_reason:null, error_code:null, proposal:null};
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (path === root+"/daily/entries/entry/script-proposal") {
      if (req.method() === "POST") {
        submitted = true;
        writes.push({path, body:req.postDataJSON()});
        return route.fulfill({json:{...card, job_id:"job", state:"QUEUED"}});
      }
      checked++;
      if (!submitted) return route.fulfill({json:card});
      return route.fulfill({json:{...card, job_id:"job", state:"COMPLETED", proposal:{
        account_slug:"gaming", entry_id:"entry", plan_id:"plan", plan_version:3, packet_sha256:packet,
        shots:[{scene:"Сад", action:"Герой шагает", dialogue:"Начнём"}]}}});
    }
    if (req.method() !== "GET") {
      writes.push({path, body:null}); return route.fulfill({status:400,json:{}});
    }
    if (path === root) return route.fulfill({json:{mode:"MOCK", timezone:"UTC", providers:[], connections:[],
      jobs:[],existing:[],masters:[]}});
    if (path === root+"/daily") return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-11-27",stage:"PLANNED",plan_name:"Story",plan_version:3,
        scenario:"Fixture",candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    return route.fulfill(path in data ? {json:data[path]} : {status:404,json:{}});
  });
  await page.addInitScript(() => localStorage.setItem("aicf.lang","en"));
  await page.goto("/a/gaming/social");
  const daily = page.getByRole("region",{name:"Daily production",exact:true});
  await daily.getByText("Profile, assignments and Review handoff",{exact:true}).click();
  expect(checked).toBe(0);
  await daily.getByText("Local script writer",{exact:true}).press("Enter");
  expect(writes).toEqual([]);
  const request = daily.getByRole("button",{name:"Suggest a script locally"});
  await expect(request).toBeEnabled();
  await request.press("Enter");
  const link = daily.getByRole("link",{name:"Review in storyboard"});
  await expect(link).toHaveAttribute("href","/a/gaming/creative-library?plan=plan&version=3&entry=entry&job=job");
  await expect(daily.getByText("Сад",{exact:true})).toBeVisible();
  expect(writes).toEqual([{path:root+"/daily/entries/entry/script-proposal",body:{packet_sha256:packet}}]);
});
