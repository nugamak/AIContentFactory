import {expect, test, type Page} from "@playwright/test";
import {writeFile} from "node:fs/promises";
import {join} from "node:path";
import {useLanguage} from "../e2e/lang";
import type {EditView, RenderStatus, ReviewRun, Version} from "../src/review/types";

const root="/api/accounts/gaming";
const evidence=process.env.SHORTS_EVIDENCE_DIR;

async function get<T>(page: Page, path: string): Promise<T> {
  const response=await page.request.get(path);
  expect(response.ok(),path).toBeTruthy();
  return response.json();
}

for (const language of ["RU","EN"]) {
  test(`${language} recording produces several retimed vertical masters in Review`, async ({page,baseURL}) => {
    const source=process.env[`SHORTS_SOURCE_${language}`];
    test.skip(!source || !evidence, "Requires the isolated real-recording acceptance fixture");
    test.setTimeout(20*60_000);
    expect(new URL(baseURL!).hostname).toBe("127.0.0.1");
    await useLanguage(page,"en");
    await page.setViewportSize({width:1400,height:1000});
    const origin=new URL(baseURL!).origin;
    await page.route(/^https?:\/\//, route =>
      new URL(route.request().url()).origin===origin ? route.fallback() : route.abort());
    let runId=process.env[`SHORTS_RESUME_${language}`];
    if (!runId) {
      await page.goto("/a/gaming/overview");
      await page.getByLabel("Choose a video file").setInputFiles(source!);
      await page.getByRole("button",{name:"Upload video"}).click();
      await page.getByLabel("Source rights").selectOption("LICENSED");
      await page.getByLabel("Basis for use").fill("LibriVox public-domain recording with original Factory test video.");
      await page.getByLabel("Evidence or licence note").fill("Recording provenance and hashes in the controlled OSS proof.");
      await page.getByRole("checkbox",{name:"I confirm these rights for this run."}).check();
      const start=page.waitForResponse(r=>r.request().method()==="POST" && new URL(r.url()).pathname===root+"/pipeline-runs");
      await page.getByRole("button",{name:"Start S1 processing"}).click();
      const response=await start;
      expect(response.status()).toBe(201);
      runId=(await response.json()).id;
      await writeFile(join(evidence!,`${language}-run.json`),JSON.stringify({runId}));
      const open=page.getByRole("link",{name:"Open this run in Review"});
      await expect(open).toHaveAttribute("href",`/a/gaming/review?run=${runId}`,{timeout:12*60_000});
      await open.click();
    }

    const result=await get<ReviewRun>(page,`${root}/pipeline-runs/${runId}/review`);
    const clips=result.items.filter(item=>item.reviewable && item.preview.available).slice(0,2);
    expect(clips).toHaveLength(2);
    const receipts=[];
    for (const clip of clips) {
      const path=`${root}/content-items/${clip.id}`;
      await page.goto(`/a/gaming/review?run=${runId}&clip=${clip.id}`);
      const seed=await get<EditView>(page,path+"/edit");
      let version=seed.version;
      if (!version?.pause_cuts || !version.captions.enabled) {
        await page.getByRole("checkbox",{name:"Shorten long pauses"}).check();
        if (!seed.captions.enabled) await page.getByRole("checkbox",{name:"Plain captions · Inter"}).check();
        const save=page.waitForResponse(r=>r.request().method()==="POST" && new URL(r.url()).pathname===path+"/edit/versions");
        await page.getByRole("button",{name:"Save new version",exact:true}).click();
        const response=await save;
        expect(response.ok()).toBeTruthy();
        version=(await response.json() as {version:Version}).version;
      }
      expect(version.range).toEqual(seed.range);
      expect(version.pause_cuts).toBeTruthy();
      const saved=await get<EditView>(page,path+"/edit");
      const current=await get<{approval_render:RenderStatus}>(page,path+"/approval-render");
      if (!["READY","QUEUED","RUNNING","RETRYING"].includes(current.approval_render.state)) {
        const rendered=page.waitForResponse(r=>r.request().method()==="POST" && new URL(r.url()).pathname===path+"/approval-render");
        await page.getByRole("button",{name:"Render master",exact:true}).click();
        expect((await rendered).ok()).toBeTruthy();
      }
      const master=page.getByRole("button",{name:"Current master",exact:true});
      await expect(master).toBeEnabled({timeout:180_000});
      const status=await get<{approval_render:RenderStatus}>(page,path+"/approval-render");
      expect(status.approval_render.edit_version_id).toBe(version.id);
      await master.click();
      const video=page.locator(".review-video video");
      await expect.poll(()=>video.evaluate((v: HTMLVideoElement)=>v.videoWidth)).toBe(1080);
      const metadata=await video.evaluate((v: HTMLVideoElement)=>({width:v.videoWidth,height:v.videoHeight,duration:v.duration}));
      expect(metadata.height).toBe(1920);
      expect(Math.abs(metadata.duration*1e6-version.pause_cuts!.output_duration_us)).toBeLessThan(160_000);
      await video.evaluate((v: HTMLVideoElement)=>{ v.muted=true; return v.play(); });
      await expect.poll(()=>video.evaluate((v: HTMLVideoElement)=>v.currentTime)).toBeGreaterThan(0.15);
      await video.evaluate((v: HTMLVideoElement)=>v.pause());
      const artifactPath=await video.getAttribute("src");
      const artifact=await page.request.get(artifactPath!,{headers:{Range:"bytes=0-63"}});
      expect(artifact.status()).toBe(206);
      const srt=await page.request.get(`${path}/edit/versions/${version.id}/captions.srt`);
      expect(srt.ok()).toBeTruthy();
      const text=await srt.text();
      expect(text).toMatch(language==="RU"?/[А-Яа-яЁё]/:/[A-Za-z]/);
      expect(saved.pause_cuts?.count).toBe(version.pause_cuts!.count);
      await writeFile(join(evidence!,`${language}-${clip.id}.srt`),text);
      await page.screenshot({path:join(evidence!,`${language}-${clip.id}.png`)});
      receipts.push({item:clip.id,version:version.id,digest:version.payload_sha256,
        preview:clip.preview.artifact_id,sourceDurationUs:seed.range.duration_us,
        plan:version.pause_cuts,master:status.approval_render.artifact_id,etag:artifact.headers().etag,metadata});
      await writeFile(join(evidence!,`${language}-result.json`),JSON.stringify({runId,counts:result.counts,clips:receipts},null,2));
    }
    expect(receipts.some(row=>row.plan!.count>0),"At least one regular selection should shorten a pause").toBe(true);
  });
}
