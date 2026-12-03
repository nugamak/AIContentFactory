import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("render selected shots locally and transfer only the verified result to Ingest", async ({page,baseURL}) => {
  const spec = process.env.DAILY_ASSEMBLY_FIXTURE;
  test.skip(!spec || !baseURL || new URL(baseURL).hostname !== "127.0.0.1",
    "Requires the local licensed artwork fixture and an isolated Factory CPU worker.");
  test.setTimeout(150_000);
  const fixture = JSON.parse(await readFile(spec!, "utf8"));
  const outside: string[] = [];
  await page.route(url => url.origin !== new URL(baseURL!).origin, route => {
    outside.push(route.request().url());
    return route.abort();
  });
  await page.request.put("/api/ui/preferences", {headers:{"X-Factory-Request":"1"},data:{language:"en"}});
  await page.goto("/a/"+fixture.slug+"/social");
  const daily = page.getByRole("region",{name:"Daily production",exact:true});
  await daily.getByText("Profile, assignments and Review handoff",{exact:true}).click();
  const editor = daily.getByText("Edit a video from references",{exact:true});
  await editor.click();
  const render = daily.getByRole("button",{name:"Render 15-second video"});
  await expect(render).toBeDisabled();
  for (const [i,digest] of fixture.choices.entries()) {
    await daily.getByLabel("Shot "+(i+1),{exact:true}).selectOption(String(digest));
  }
  for (const shot of fixture.push_in_shots ?? []) {
    await daily.getByRole("checkbox",{name:`Zoom in on shot ${shot} (1.25×)`,exact:true}).check();
  }
  await editor.click();
  await editor.click();
  await expect(daily.getByLabel("Shot 1",{exact:true})).toHaveValue(fixture.choices[0]);
  await daily.getByLabel("Narration recording (optional WAV)").setInputFiles(fixture.wav);
  await daily.getByLabel("Narration rights").selectOption("LICENSED");
  await daily.getByLabel("Basis for using this recording").fill(fixture.evidence);
  await expect(render).toBeDisabled();
  await daily.getByLabel("I have permission to edit the selected material locally.").check();
  const queued = page.waitForResponse(r=>r.url().endsWith("/assembly")&&r.request().method()==="POST");
  await render.click();
  const response = await queued;
  expect(response.ok(),await response.text()).toBeTruthy();
  const {job_id} = await response.json();
  expect(job_id).toBeTruthy();
  const receiptLink = daily.getByRole("link",{name:"Edit receipt"});
  await expect(receiptLink).toBeVisible({timeout:90_000});
  const receiptUrl = (await receiptLink.getAttribute("href"))!;
  expect(new URL(receiptUrl,baseURL).searchParams.get("job_id")).toBe(job_id);
  const receipt = await (await page.request.get(receiptUrl)).json();
  expect(receipt).toMatchObject({entry_id:fixture.entry,account_slug:fixture.slug,packet_sha256:fixture.packet_sha256});
  expect(receipt.frames.filter((f:{camera_effect?:string})=>f.camera_effect==="push_in_2d")
    .map((f:{shot:number})=>f.shot)).toEqual(fixture.push_in_shots ?? []);
  const videoLink = (await daily.getByRole("link",{name:"Download video"}).getAttribute("href"))!;
  const video = await page.request.get(videoLink);
  expect(video.ok()).toBeTruthy();
  const master = await video.body();
  expect(createHash("sha256").update(master).digest("hex")).toBe(receipt.sha256);
  expect(receipt.frames.map((frame:{sha256:string}) => frame.sha256)).toEqual(fixture.choices);
  expect(receipt.narration.sha256).toBe(createHash("sha256").update(await readFile(fixture.wav)).digest("hex"));
  await writeFile(test.info().outputPath("daily.mp4"), master);
  await writeFile(test.info().outputPath("receipt.json"), JSON.stringify(receipt));
  // A slow download must leave a file selected meanwhile in Ingest intact.
  const transfer = daily.getByRole("button",{name:"Use in Ingest"});
  const uploadSummary = daily.getByText("Import a finished video for this assignment",{exact:true});
  await uploadSummary.click();
  let resume!:()=>void;
  const paused = new Promise<void>(resolve=>{resume=resolve;});
  let seen!:()=>void;
  const started = new Promise<void>(resolve=>{seen=resolve;});
  const address = new URL(videoLink,baseURL).href;
  await page.route(address, async route=>{seen();await paused;await route.fulfill({response:video}).catch(()=>{});});
  await transfer.click();
  await started;
  const picker = daily.getByLabel("Choose a video file");
  await picker.setInputFiles({name:"operator-selection.mp4",mimeType:"video/mp4",buffer:Buffer.from("local selection")});
  await expect(transfer).toHaveCount(0);
  resume();
  await page.unroute(address);
  await expect(picker).toHaveValue(/operator-selection\.mp4$/);
  await expect(daily.getByText(receipt.sha256,{exact:true})).toHaveCount(0);
  await picker.setInputFiles([]);
  await transfer.click();
  await expect(daily.getByText(receipt.sha256,{exact:true})).toBeVisible();
  const upload = daily.getByRole("button",{name:"Upload video",exact:true});
  await expect(upload).toBeEnabled();
  await expect(daily.getByRole("button",{name:"Start S1 processing"})).toHaveCount(0);
  const snapshot = await (await page.request.get("/api/accounts/"+fixture.slug+"/social/daily")).json();
  expect(snapshot.entries.find((e:{id:string})=>e.id===fixture.entry)).toMatchObject({run_id:null,master:null});
  expect(outside).toEqual([]);
});
