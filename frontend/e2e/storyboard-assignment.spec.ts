import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("a draft must be frozen again before a separate Daily confirmation", async ({page})=>{
  const root="/api/accounts/gaming/creative-library", daily="/api/accounts/gaming/social/daily";
  const headers={"X-Factory-Request":"1"};
  const actor=randomUUID(), id=randomUUID();
  await page.request.put("/api/ui/preferences",{headers,data:{language:"en"}});
  expect((await page.request.put(root+"/characters/"+actor+"?expected=0",{headers,
    data:{name:"Storyboard actor "+actor.slice(0,8),person:"fictional",traits:{iris_pattern:'UNKNOWN'}}})).ok()).toBe(true);
  const shots=[1,2,3].map(i=>({scene_id:randomUUID(),duration:5,scene:"Studio",action:"Turn "+i,
    camera:"camera.dolly_in",light:"light.soft_window",style:"style.natural_documentary",recipe:"recipe.video_shot"}));
  const created=await page.request.put(root+"/plans/"+id+"?expected=0",{headers,data:{
    name:"On the table",goal:"Show mint",character:{id:actor,version:1},profile:"structured_previs",ratio:"9:16",language:"ru",shots}});
  expect(created.ok()).toBe(true);
  const writes:unknown[]=[];
  await page.route("**"+daily,route=>route.fulfill({json:{timezone:"UTC",profile:null}}));
  await page.route("**"+daily+"/assignment",route=>{
    writes.push(route.request().postDataJSON());
    return route.fulfill({json:{id:"new-episode"}});
  });
  const url="/a/gaming/creative-library?plan="+id+"&version=";
  await page.goto(url+"1");
  const confirm=page.getByRole("button",{name:"Confirm Daily assignment"});
  await expect(confirm).toBeDisabled();
  await page.getByLabel("Dialogue and voice",{exact:true}).fill("Вот свежая мята.");
  await expect(confirm).toHaveCount(0);
  const saving=page.waitForResponse(r=>r.request().method()==="PUT"&&r.url().includes("/plans/"+id+"?expected=1"));
  await page.getByRole("button",{name:"Freeze storyboard"}).press("Enter");
  const v2=await (await saving).json();
  expect(v2.version).toBe(2);
  await expect(page).toHaveURL(url+"2");
  await page.reload();
  await expect(page.getByLabel("Dialogue and voice",{exact:true})).toHaveValue("Вот свежая мята.");
  await page.getByLabel(/Production date/).fill("2027-01-21");
  expect(writes).toEqual([]);
  await confirm.press("Enter");
  await expect(page.getByRole("link",{name:"Open Daily assignment"})).toHaveAttribute("href","/a/gaming/daily?entry=new-episode");
  expect(writes).toEqual([{plan_id:id,plan_version:2,plan_sha256:v2.payload.sha256,day:"2027-01-21",timezone:"UTC",confirmed:true}]);
  expect(await (await page.request.get(root+"/documents/plan/"+id+"?version=1")).json()).toEqual(await created.json());
});
