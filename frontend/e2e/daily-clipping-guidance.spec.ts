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
    await page.route("**/api/**", route => {
      const req=route.request(), path=new URL(req.url()).pathname;
      if (req.method() !== "GET") {writes.push(req.method()+" "+path); return route.fulfill({status:403,json:{}});}
      if (path===social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
      if (path===render+"-options") return route.fulfill({json:{packet_sha256:"a".repeat(64),shots:[]}});
      if (path===render) return route.fulfill({json:{job_id:job,state:"COMPLETED",
        receipt:{sha256:createHash("sha256").update(bytes).digest("hex"),size_bytes:bytes.byteLength}}});
      if (path===render+"/video" && new URL(req.url()).searchParams.get("job_id")===job) {
        return route.fulfill({contentType:"video/mp4", body:bytes});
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
    expect(writes).toEqual([]);
  });
}
