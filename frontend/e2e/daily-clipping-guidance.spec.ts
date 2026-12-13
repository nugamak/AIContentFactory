import {expect, test} from "@playwright/test";
import {createHash} from "node:crypto";
import {fixtureResponses} from "./fixtures/review-r409";

test.use({serviceWorkers:"block"});
for (const en of [true, false]) {
  const lang = en ? "en" : "ru";
  test("FIXTURE Daily separates the current clipping profile from the failed run's result " + lang, async ({page}) => {
    const data = fixtureResponses(), social = "/api/accounts/gaming/social";
    data["/api/ui/preferences"] = {language:lang};
    data["/api/accounts"] = [{slug:"gaming", name:"Gaming", id:"fixture", status:"ACTIVE"}];
    const entry = {day:"2026-11-27", character_name:"Cast", scenario:"Local", master:null, candidate_runs:[],
      job_id:null, job_state:null, preview_sha256:null};
    const failed = {id:"run-without-clips", state:"FAILED", outcome_code:"NO_ELIGIBLE_CANDIDATES",clip_min_ms:12500};
    const bytes = Buffer.from("isolated UI transfer fixture");
    const render = social+"/daily/entries/b/assembly", job = "fixture-edit";
    const writes: string[] = [];
    const bundleGets: string[] = [];
    const timelineGets: string[] = [];
    await page.route("**/api/**", route => {
      const req=route.request(), path=new URL(req.url()).pathname;
      if (req.method() !== "GET") {writes.push(req.method()+" "+path); return route.fulfill({status:403,json:{}});}
      if (path===social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
      if (path===render+"-options") return route.fulfill({json:{packet_sha256:"a".repeat(64),shots:[],
        source_timeline_available:true}});
      if (path===render) return route.fulfill({json:{job_id:job,state:"COMPLETED",
        receipt:{sha256:createHash("sha256").update(bytes).digest("hex"),size_bytes:bytes.byteLength,
                 audio:en?"take_dialogue_mix":"silent_aac"}}});
      if (path===render+"/video" && new URL(req.url()).searchParams.get("job_id")===job) {
        return route.fulfill({contentType:"video/mp4", body:bytes});
      }
      if (path===render+"/edit-source.zip" && new URL(req.url()).searchParams.get("job_id")===job) {
        bundleGets.push(req.url());
        if (bundleGets.length === 2) return route.fulfill({status:409,json:{detail:{code:"CUT_REFERENCE_PERMISSION_REQUIRED"}}});
        return route.fulfill({contentType:"application/zip",headers:{"Content-Disposition":'attachment; filename="edit-source-fixture-edit.zip"'},body:Buffer.from("PK\x05\x06"+"\x00".repeat(18),"binary")});
      }
      if (path===render+"/edit-source.otioz") {
        const params = new URL(req.url()).searchParams;
        timelineGets.push(`${params.get("job_id")}:${params.get("picture") ?? "shared"}`);
        if (params.get("picture") === "shots" && timelineGets.length === 3) {
          return route.fulfill({status:409,json:{detail:{code:"CUT_TIMELINE_SHOT_BOUNDARY"}}});
        }
        return route.fulfill({contentType:"application/zip",body:Buffer.from("PK\x05\x06"+"\x00".repeat(18),"binary")});
      }
      if (path===social+"/daily") return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],current_clip_min_ms:28000,
        entries:[{...entry,id:"a",plan_name:"Bound",stage:"IN_REVIEW",run_id:failed.id,run_result:failed},
                 {...entry,id:"b",plan_name:"New",stage:"PLANNED",run_id:null,run_result:null},
                 {...entry,id:"c",plan_name:"Legacy",stage:"IN_REVIEW",run_id:"legacy",
                   run_result:{...failed,id:"legacy",clip_min_ms:null}}]}});
      return route.fulfill(path in data ? {json:data[path]} : {status:404,json:{}});
    });
    await page.addInitScript(l => localStorage.setItem("aicf.lang",l), lang);
    await page.goto("/a/gaming/social");
    const daily=page.getByRole("region",{name:en?"Daily production":"Ежедневная подготовка",exact:true});
    await daily.getByText(en?"Profile, assignments and Review handoff":"Профиль, задания и передача в Review",{exact:true}).click();
    const bound=daily.getByRole("listitem").filter({hasText:"Bound"});
    await bound.getByText(en?"S1 run result":"Результат прогона S1",{exact:true}).press("Enter");
    await expect(bound.getByText(failed.id,{exact:true})).toBeVisible();
    await expect(bound.getByText("NO_ELIGIBLE_CANDIDATES",{exact:true})).toBeVisible();
    await expect(bound.getByText(/12[,.]5/)).toBeVisible();
    await expect(bound.getByRole("link",{name:/Open this run in Review|Открыть этот прогон в Review/})).toHaveCount(0);
    const legacy=daily.getByRole("listitem").filter({hasText:"Legacy"});
    await legacy.getByText(en?"S1 run result":"Результат прогона S1",{exact:true}).click();
    await expect(legacy.getByText(/28|12[,.]5/)).toHaveCount(0);
    const fresh=daily.getByRole("listitem").filter({hasText:"· New"});
    await fresh.getByText(en?"Import a finished video for this assignment":"Импортировать готовое видео для задания",{exact:true}).click();
    await expect(fresh.getByText(en?/current minimum clip length is 28 s/:/длительность фрагмента — 28 с/)).toBeVisible();
    await fresh.getByText(en?"Edit a video from references":"Собрать ролик из референсов",{exact:true}).click();
    await fresh.getByRole("button",{name:en?"Use in Ingest":"Использовать в Ingest"}).press("Enter");
    await expect(fresh.getByText(en?/15-second edit is shorter/:/15-секундный монтаж короче/)).toBeVisible();
    await expect(fresh.getByRole("link",{name:en?"Download video":"Скачать видео"})).toHaveAttribute("href",render+"/video?job_id="+job);
    const bundle=fresh.getByRole("button",{name:en?"Download editing source bundle (ZIP)":"Скачать комплект для монтажа (ZIP)"});
    const [download]=await Promise.all([page.waitForEvent("download"),bundle.press("Enter")]);
    expect(download.suggestedFilename()).toBe("edit-source-fixture-edit.zip");
    const stream=await download.createReadStream();
    const chunks: Buffer[]=[];
    for await (const chunk of stream!) chunks.push(Buffer.from(chunk));
    expect(Buffer.concat(chunks)).toEqual(Buffer.from("PK\x05\x06"+"\x00".repeat(18),"binary"));
    expect(bundleGets).toHaveLength(1);
    await bundle.press("Enter");
    await expect(fresh.getByRole("alert")).toContainText(en?"Could not download the editing bundle.":"Не удалось скачать комплект.");
    expect(bundleGets).toHaveLength(2);
    const withAudio=fresh.getByRole("button",{name:en?"Download bundle with original WAVs":"Скачать комплект с исходными WAV"});
    const otio=fresh.getByRole("button",{name:en?"Download OTIOZ with separate audio tracks":"Скачать OTIOZ с отдельными дорожками"});
    const shots=fresh.getByRole("button",{name:en?"Download OTIOZ with a video per shot":"Скачать OTIOZ с видео по сценам"});
    const handoff=fresh.getByText(en?"How do I move the edit to Kdenlive?":"Как перенести монтаж в Kdenlive?");
    if (en) {
      await handoff.press("Enter");
      await expect(fresh.getByText(/Factory\.exe/)).toContainText("Перепривязать OTIO");
      await expect(fresh.getByText(/OpenTimelineIO Import/)).toBeVisible();
      const [audioBundle]=await Promise.all([page.waitForEvent("download"),withAudio.press("Enter")]);
      expect(audioBundle.suggestedFilename()).toBe("edit-source-audio-fixture-edit.zip");
      expect(new URL(bundleGets[2]!).searchParams.get("include_audio_sources")).toBe("true");
      expect(new URL(bundleGets[2]!).searchParams.get("job_id")).toBe(job);
      const [sourceTimeline]=await Promise.all([page.waitForEvent("download"),otio.press("Enter")]);
      expect(sourceTimeline.suggestedFilename()).toBe("edit-source-fixture-edit.otioz");
      const [shotTimeline]=await Promise.all([page.waitForEvent("download"),shots.press("Enter")]);
      expect(shotTimeline.suggestedFilename()).toBe("edit-shots-fixture-edit.otioz");
      await shots.press("Enter");
      await expect(fresh.getByRole("alert").filter({hasText:"Download the standard OTIOZ."})).toBeVisible();
      expect(timelineGets).toEqual([`${job}:shared`,`${job}:shots`,`${job}:shots`]);
    } else {
      await expect(handoff).toHaveCount(0);
      await expect(withAudio).toHaveCount(0);
      await expect(otio).toHaveCount(0);
      await expect(shots).toHaveCount(0);
    }
    expect(writes).toEqual([]);
  });
}
