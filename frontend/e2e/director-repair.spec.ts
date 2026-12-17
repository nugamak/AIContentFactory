import { expect, test } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("director reconciles only ignored shot cues and refuses stale drafts", async ({page})=>{
  const root="/api/accounts/gaming/creative-library", headers={"X-Factory-Request":"1"};
  const actor=randomUUID(), id=randomUUID();
  expect((await page.request.put("/api/ui/preferences",{headers,data:{language:"en"}})).ok()).toBe(true);
  const save=(version:number,data:unknown)=>page.request.put(root+"/plans/"+id+"?expected="+version,{headers,data});
  const person=await page.request.put(root+"/characters/"+actor+"?expected=0",{
    headers,data:{name:"Illustrator",person:"fictional",traits:{iris_pattern:"gold"}},
  });
  expect(person.ok()).toBe(true);
  const base={scene:"Studio",camera:"camera.static",light:"light.soft_window",style:"style.natural_documentary",
    recipe:"recipe.video_shot",duration:5};
  const data={name:"Workshop",goal:"Draw a flower",profile:"structured_previs",language:"en",ratio:"9:16",character:{id:actor,version:1},
    director:{enabled:true},shots:[
      {...base,action:"Mix paint",director:{axis:"left",light_source:"window",light_side:"right",world_anchor:"shelf"}},
      {...base,action:"Open the jar",duration:2,dialogue:"Open",director:{
        continues_scene:true,axis:"right",light_source:"lamp",light_side:"left",world_anchor:"other shelf",
        move_cue:"lifting the lid",hold_after_line:true,focal_subject:"brush"}},
      {...base,action:"Trace a petal",director:{continues_scene:true}},
    ]};
  const frozen=await save(0,data);
  expect(frozen.ok()).toBe(true);
  const v1=await frozen.json();
  expect(v1.payload.document.shots[1].warnings).toHaveLength(5);
  const endpoints:string[]=[];
  page.on("request",r=>{if(r.method()!=="GET")endpoints.push(new URL(r.url()).pathname);});
  const open=async(version:number)=>{
    await page.goto("/a/gaming/creative-library?plan="+id+"&version="+version);
    await page.getByRole("button",{name:/^Shot 2 ·/}).click();
    await page.getByText("Reconcile shot cues 2",{exact:true}).press("Enter");
    await expect(page.getByText("Camera trigger · lifting the lid → Remove trigger")).toBeVisible();
    await expect(page.getByText("Lighting · lamp · left → Inherit from the previous shot")).toBeVisible();
  };
  const button=page.getByRole("button",{name:"Check and fix draft"});
  await open(1);
  expect((await save(1,{...data,name:"Second draft"})).ok()).toBe(true);
  await button.click();
  await expect(page.getByText(/No change applied/)).toBeVisible();
  await open(2);
  await button.click();
  await expect(page.getByText("Check the draft and save a new revision.")).toBeVisible();
  expect(endpoints).toEqual([root+"/preview",root+"/preview"]);
  const [response]=await Promise.all([
    page.waitForResponse(r=>r.request().method()==="PUT" && r.url().endsWith("/plans/"+id+"?expected=2")),
    page.getByRole("button",{name:"Freeze storyboard"}).click(),
  ]);
  const v3=await response.json();
  expect(v3.version).toBe(3);
  const shots=v3.payload.document.shots;
  expect(shots[1].warnings).toEqual([]);
  expect(shots.map((s:{prompt:string})=>s.prompt)).toEqual(v1.payload.document.shots.map((s:{prompt:string})=>s.prompt));
  expect(v3.payload.document.plan.shots[1].director).toMatchObject({
    axis:null,light_side:null,light_source:null,move_cue:null,world_anchor:null,
    continues_scene:true,focal_subject:"brush",hold_after_line:false,
  });
  expect(await (await page.request.get(root+"/documents/plan/"+id+"?version=1")).json()).toEqual(v1);
  expect(endpoints).toEqual([root+"/preview",root+"/preview",root+"/plans/"+id]);
});
