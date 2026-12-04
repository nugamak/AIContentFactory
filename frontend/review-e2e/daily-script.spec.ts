import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("a local script changes only the three shot texts after an explicit save",async({page,baseURL})=>{
  const file=process.env.DAILY_SCRIPT_TEST_PROPOSAL;
  test.skip(!file||!baseURL||new URL(baseURL).hostname!=="127.0.0.1","Needs an isolated local daily script and its source database.");
  const raw=await readFile(file!);
  const draft=JSON.parse(raw.toString("utf8"));
  const root="/api/accounts/"+draft.account_slug+"/creative-library";
  const revision=root+"/documents/plan/"+draft.plan_id;
  const saved=async()=>await(await page.request.get(revision)).json();
  const original=await saved();
  expect(original.version).toBe(draft.plan_version);
  let saves=0;
  page.on("request",r=>{if(r.method()==="PUT"&&r.url().includes(root+"/plans/"))saves++;});
  await page.request.put("/api/ui/preferences",{headers:{"X-Factory-Request":"1"},data:{language:"en"}});
  await page.goto("/a/"+draft.account_slug+"/creative-library");
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  await page.getByLabel("Saved storyboards").selectOption(draft.plan_id);
  await page.getByText("Import local script",{exact:true}).click();
  const picker=page.getByLabel("Local suggestion (JSON)");
  const damaged={...draft,shots:draft.shots.map((s:{action:string})=>({...s,action:"Открывает другую дверь"}))};
  await picker.setInputFiles({name:"changed.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(damaged))});
  await expect(page.getByRole("alert")).toContainText("does not match");
  await picker.setInputFiles(file!);
  const apply=page.getByRole("button",{name:"Apply three scenes to the draft"});
  await expect(apply).toBeVisible();
  expect(await saved()).toEqual(original);
  await apply.click();
  await expect(page.getByLabel("Main action")).toHaveValue(draft.shots[0].action);
  expect(saves).toBe(0);
  const store=page.waitForResponse(r=>r.request().method()==="PUT"&&r.url().includes("/plans/"+draft.plan_id));
  await page.getByRole("button",{name:"Freeze storyboard"}).click();
  expect((await store).ok()).toBeTruthy();
  const after=await saved();
  expect(after.version).toBe(original.version+1);
  const source=original.payload.document.plan;
  const expected=source.shots.map((s:{scene_id?:string},i:number)=>({...s,
    scene_id:s.scene_id??`legacy:${draft.plan_id}:${original.version}:${i+1}`,
    scene:draft.shots[i].scene.trim(),action:draft.shots[i].action.trim(),dialogue:draft.shots[i].dialogue.trim()}));
  expect(after.payload.document.plan).toEqual({...source,shots:expected});
  expect((await (await page.request.get(revision+"?version="+original.version)).json())).toEqual(original);
  expect(saves).toBe(1);
});
