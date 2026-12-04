import { randomUUID } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "@playwright/test";

test("export the selected frozen shot as a native local ComfyUI request", async ({page}) => {
  const root = "/api/accounts/gaming/creative-library", headers = {"X-Factory-Request":"1"};
  const actor = randomUUID(), plan = randomUUID(), scene = randomUUID();
  await page.request.put("/api/ui/preferences", {headers, data:{language:"en"}});
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  const character = await page.request.put(`${root}/characters/${actor}?expected=0`, {headers,
    data:{name:"Mira", person:"fictional", traits:{}}});
  expect(character.ok()).toBe(true);
  const settings = {recipe:"recipe.video_shot", camera:"camera.static", light:"light.soft_window",
    style:"style.natural_documentary", duration:5};
  const goal = "Show a red paper lantern glowing on a wooden studio table.";
  const stored = await page.request.put(`${root}/plans/${plan}?expected=0`, {headers, data:{
    name:"Lantern camera test", goal, character:{id:actor, version:1}, ratio:"9:16", language:"en", profile:"ark25",
    shots:[{...settings,scene_id:scene,scene:"Dark studio",action:"A red paper lantern rocks gently."},
      {...settings,scene:"Workshop",action:"A hand opens the curtain."},
      {...settings,scene:"Exterior",action:"Show the doorway.",recipe:"recipe.character_closeup"}],
  }});
  expect(stored.ok()).toBe(true);
  const frozen = (await stored.json()).payload;
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  await page.getByLabel("Saved storyboards").selectOption(plan);
  const controls = page.getByRole("button",{name:"Download local ComfyUI request · 5 s"});
  await expect(controls).toHaveCount(2);
  const wait = page.waitForEvent("download");
  await controls.first().click();
  const download = await wait;
  const body = JSON.parse(await readFile((await download.path())!, "utf8"));
  expect(body.prompt_id).toMatch(/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
  expect(download.suggestedFilename()).toBe(`comfy-shot-1-v1-${body.prompt_id}.json`);
  const notice = page.getByRole("status").filter({hasText:"Attempt ID in the JSON"});
  await expect(notice).toContainText(body.prompt_id);
  await expect(notice).toContainText("check ComfyUI history");
  expect(body.prompt["11"].inputs.filename_prefix).toBe(`factory/${frozen.sha256.slice(0,12)}-shot-1-${body.prompt_id}`);
  expect(body.extra_data.factory_shot).toEqual({scene_id:scene,plan_id:plan,plan_version:1,plan_sha256:frozen.sha256});
  expect(body.prompt["4"].inputs.text).toBe(goal+"\n"+frozen.document.shots[0].prompt);
  expect(body.prompt["6"].inputs).toMatchObject({width:144,height:256,length:25});
  expect(body.prompt["10"].inputs.fps).toBe(5);
  if (process.env.COMFY_EVIDENCE_DIR) {
    await mkdir(process.env.COMFY_EVIDENCE_DIR,{recursive:true});
    await download.saveAs(path.join(process.env.COMFY_EVIDENCE_DIR,download.suggestedFilename()));
  }
  const next = page.waitForEvent("download");
  await controls.first().click();
  const repeat = JSON.parse(await readFile((await (await next).path())!, "utf8"));
  expect(repeat.prompt_id).not.toBe(body.prompt_id);
  await expect(notice).toContainText(repeat.prompt_id);
  await expect(notice).not.toContainText(body.prompt_id);
  expect(repeat.extra_data.factory_shot).toEqual(body.extra_data.factory_shot);
  expect(repeat.prompt["8"].inputs.seed).toBe(body.prompt["8"].inputs.seed);
  await page.getByLabel("Main action").fill("Unsaved replacement");
  await expect(controls).toHaveCount(0);
});
