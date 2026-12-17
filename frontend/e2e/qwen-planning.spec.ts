import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

for(const saved of [false,true]) test("draft from the local queue, resume and refine only one shot on an exact revision"+
  (saved?" with a versioned skill":""),async ({page})=>{
  const root="/api/accounts/gaming/creative-library", endpoint="/api/accounts/gaming/social/daily/plan-proposal";
  const headers={"X-Factory-Request":"1"}, actor=randomUUID();
  await page.request.put("/api/ui/preferences",{headers,data:{language:"en"}});
  expect((await page.request.put(root+"/characters/"+actor+"?expected=0",{headers,
    data:{name:"Draft actor "+actor.slice(0,8),person:"fictional",traits:{iris_pattern:"UNKNOWN"}}})).ok()).toBe(true);
  const shots=["Берёт чашку","Наливает чай","Добавляет мяту"].map(action=>({action,scene:"Стол",dialogue:"Чай готов."}));
  const change={scene:"Кухня",action:"Наливает воду",dialogue:"Пахнет мятой."};
  const calls:string[]=[];
  let pin:unknown;
  let stale=false;
  const responses=new Map<string,unknown>();
  await page.route("**"+endpoint+"*",route=>{
    const req=route.request(), url=new URL(req.url());
    const job=url.searchParams.get("job_id");
    if(req.method()==="GET")return route.fulfill({json:job?{...(responses.get(job) as object),source_current:!stale}:{state:"NOT_STARTED",model_available:true}});
    const request=req.postDataJSON();
    calls.push(request.source.mode);
    pin=request.skill;
    const id="01M9QNS6DAQCDVT97AD13MSYR"+calls.length;
    const updated={request,state:"COMPLETED",job_id:id,model_available:true,proposal:{
      shots:request.source.mode==="scene"?[change]:shots,proposal_sha256:"6".repeat(64),model_sha256:"a".repeat(64)}};
    responses.set(id,updated);
    return route.fulfill({json:updated});
  });
  const button=(name:string)=>page.getByRole("button",{name,exact:true});
  await page.goto("/a/gaming/workspace");
  await page.getByLabel("Task for Factory Agent").fill("Чай");
  await page.getByLabel("Character for Qwen").selectOption(actor+"@1");
  await button("Draft with Qwen").press("Enter");
  await expect(button("Open Qwen draft")).toBeEnabled();
  await page.reload();
  await page.getByLabel("Character for Qwen").selectOption(actor+"@1");
  await button("Open Qwen draft").click();
  await expect(page.getByLabel("Line 2",{exact:true})).toHaveValue(shots[1]!.dialogue);
  const saving=()=>page.waitForResponse(r=>r.request().method()==="PUT"&&r.url().includes(root+"/plans/"));
  const first=saving();
  await button("Confirm and save project").click();
  const v1=await (await first).json();
  await page.getByRole("link",{name:"Edit revision"}).click();
  await page.getByRole("button",{name:/^Shot 2 ·/}).click();
  await page.getByText("Refine shot 2 · Qwen",{exact:true}).click();
  await page.getByLabel("How should this shot change?").fill("Добавь воду");
  let skill:{id:string;version:number;sha256:string}|undefined;
  if(saved){
    await page.getByText("Scene editor skill",{exact:true}).click();
    const purpose=page.getByLabel("Skill purpose");
    await expect(purpose).toBeEnabled();
    await purpose.fill("Детали "+[...actor.slice(0,8)].map(c=>String.fromCharCode(1072+parseInt(c,16))).join(""));
    const saveSkill=page.waitForResponse(r=>r.request().method()==="PUT"&&r.url().endsWith("/scene-skill"));
    await page.getByRole("button",{name:/^Save skill v/}).click();
    skill=await (await saveSkill).json();
    await page.getByLabel("How should this shot change?").fill("Другое");
    await button("Use instruction v"+skill.version).press("Enter");
    await expect(page.getByLabel("How should this shot change?")).toHaveValue("Добавь воду");
    expect(calls).toEqual(["initial"]);
  }
  await button("Refine shot with Qwen").click();
  const diff=page.getByTestId("director-shot-diff");
  await expect(diff).toContainText("Compared with revision v1");
  expect(pin).toEqual(skill?{id:skill.id,version:skill.version,sha256:skill.sha256}:undefined);
  await expect(diff).toContainText(shots[1]!.action);
  await expect(diff).toContainText(change.action);
  await expect(diff).not.toContainText(shots[0]!.action);
  const replace=button("Replace only this shot in the draft");
  stale=true;
  await replace.click();
  await expect(page.getByText(/A newer revision exists/)).toBeVisible();
  await expect(replace).toBeDisabled();
  await expect(page.getByLabel("Dialogue and voice",{exact:true})).toHaveValue(shots[1]!.dialogue);
  // Reopen the fixture with a valid source and check the successful path.
  stale=false;
  await page.getByRole("button",{name:/^Shot 1 ·/}).click();
  await page.getByRole("button",{name:/^Shot 2 ·/}).click();
  await page.getByText("Refine shot 2 · Qwen",{exact:true}).click();
  await replace.click();
  await expect(page.getByLabel("Dialogue and voice",{exact:true})).toHaveValue(change.dialogue);
  const second=saving();
  await button("Freeze storyboard").click();
  const v2=await (await second).json();
  expect(v2.version).toBe(2);
  const original=v1.payload.document.plan.shots;
  expect(v2.payload.document.plan.shots).toEqual([original[0],{...original[1],...change},original[2]]);
  expect(await (await page.request.get(root+"/documents/plan/"+v1.id+"?version=1")).json()).toEqual(v1);
  expect(calls).toEqual(["initial","scene"]);
});
