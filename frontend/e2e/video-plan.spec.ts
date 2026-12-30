import { test, expect } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const studio = "/a/gaming/workflow-studio?view=video";
const base = "/api/accounts/gaming/studio";
const root = base + "/video-workflows";
const timezone = "Asia/Tashkent";
const account = { slug:"gaming", name:"Gaming", status:"ACTIVE", id:"fixture-account" };
const connection = { id:"muse", model:"muse-video-2.0", provider:"meta-muse-mock",
  mode:"MOCK", origin:null, capability_sha256:"f".repeat(64) };

const brief = "A single origami boat on a calm lake at sunrise. "+ "A".repeat(150);
const rows = [brief, "Train", brief, "Kite", "Leaf"].map((prompt,i)=>{
  const id = (i+1).toString().repeat(36);
  const flow_id = "00000000-0000-0000-0000-"+id.slice(0,12);
  return { id, doc:(i===2?"a":"abcde"[i]!).repeat(36), flow_id, revision:1, sha256:id.padEnd(64,"a"),
    prompt, connection_id:"muse", connection, account_id:account.id, timezone,
    graph:{flow_id,revision:1,nodes:[{kind:"idea",note:prompt}]},
    job_id:null as string|null, scheduled_at:null as string|null, local_at:null as string|null };
});
const param = (i:number) => "&plan="+rows[i]!.id+"."+rows[i]!.sha256;

for (const language of ["en","ru"]) {
  test("Video plan · "+language+" · confirm separate occurrences, recover results and reject alias pins", async ({page,baseURL})=>{
    const ru = language==="ru";
    await page.setViewportSize({width:ru?320:1440,height:875});
    const fixtures = fixtureResponses();
    const versions = structuredClone(rows);
    fixtures["/api/ui/preferences"] = {language};
    fixtures["/api/accounts"] = [account];
    fixtures["/api/autopilot/accounts"] = {schema:"factory.control/1", paused:false, next_after:null,
      checked_at:"2026-12-30T11:00:00Z", items:[{...account,permissions:{read:true,bulk:false,publish:false},
      jobs:[],errors:[],slots:[],social_profiles:[],daily_goal:0}]};
    fixtures[root] = {schema:"studio.video-catalog/1",account_id:account.id,timezone,connections:[connection],workflows:rows};
    let wrong = false;
    const posts:string[] = [], errors:string[] = [];
    const moments = ["2099-12-30T17:15","2099-12-30T17:25"];
    page.on("pageerror", e=>errors.push(e.message));
    await page.addInitScript(lang=>localStorage.setItem("aicf.lang",lang),language);
    await page.route("**/*",route=>{
      const req = route.request(), url = new URL(req.url()), path = url.pathname;
      if (url.origin !== new URL(baseURL!).origin) {errors.push("external"); return route.abort();}
      if (req.method()==="GET") {
        if (!path.startsWith("/api/")) return route.continue();
        if (path in fixtures) return route.fulfill({json:fixtures[path]});
        const entry = versions.find(r=>path===root+"/"+r.id);
        if (entry) return route.fulfill({json:entry});
        const index = versions.findIndex(r=>path===base+"/muse/"+r.doc);
        const v = versions[index];
        if (v?.job_id) return route.fulfill({json:{
          id:v.doc,account_id:account.id,job_id:wrong ? "8".repeat(26) : v.job_id,mode:"MOCK",
          state:"COMPLETED",phase:"READY",review:{run_id:"4".repeat(26),item_id:"5".repeat(26),
            edit_version_id:"6".repeat(26)},master:{id:(index+2).toString().repeat(26),sha256:v.sha256}}});
      }
      if (req.method()==="POST") {
        posts.push(path);
        const index = versions.findIndex(r=>path===root+"/"+r.id+"/run");
        const selected = versions[index];
        if (selected && !selected.job_id && index<2) {
          expect(req.postDataJSON()).toEqual({sha256:selected.sha256,confirmed:true,max_cost_micros:0,
            local_at:moments[index],timezone});
          Object.assign(selected,{job_id:(index+1).toString().repeat(26),local_at:moments[index],
            scheduled_at:index===0?"2099-12-30T12:15:00Z":"2099-12-30T12:25:00Z"});
          return index===1 ? route.abort("connectionreset") : route.fulfill({json:selected});
        }
      }
      errors.push(req.method()+" "+path);
      return route.abort();
    });
    await page.goto(studio);
    const select = page.getByRole("checkbox");
    await expect(select).toHaveCount(5);
    await select.nth(0).check();
    await expect(select.nth(2)).toBeDisabled();
    await select.nth(1).check();
    await select.nth(3).check();
    await expect(select.nth(4)).toBeDisabled();
    await select.nth(3).uncheck();
    await page.getByRole("link",{name:ru?"Составить план":"Plan videos"}).click();
    await expect(page).toHaveURL(studio+param(0)+param(1));
    const time = page.getByLabel(ru?"Время запуска":"Start time");
    const consent = page.getByLabel(ru?"Подтверждаю один запуск MOCK":"I confirm one MOCK run");
    const launch = page.getByRole("button",{name:ru?"Запланировать":"Schedule run",exact:true});
    const review = page.getByRole("link",{name:ru?"Открыть мастер в Review":"Open master in Review"});
    await expect(time).toHaveCount(2);
    const heading = page.getByText(brief,{exact:true});
    await expect(heading).toBeVisible();
    await expect.poll(()=>heading.evaluate(el=>el.scrollWidth-el.clientWidth)).toBe(0);
    expect(posts).toEqual([]);
    await expect(launch.first()).toBeDisabled();
    for (let i=0;i<2;i++) {
      await time.first().fill(moments[i]!);
      await consent.first().check();
      if (!i) await expect(launch.last()).toBeDisabled();
      await launch.first().click();
      if (i===1) await page.getByRole("button",{name:ru?"Проверить статус":"Check status"}).click();
      await expect(review).toHaveCount(i+1);
      await expect(review.nth(i)).toHaveAttribute("href",new RegExp("exportMaster="+(i+2).toString().repeat(26)+"$"));
      await expect(time).toHaveCount(1-i);
    }
    await page.reload();
    await expect(review).toHaveCount(2);
    await expect(launch).toHaveCount(0);
    wrong = true;
    await page.getByRole("button",{name:ru?"Обновить статус":"Refresh status"}).first().click();
    await expect(page.getByText(ru?"Статус не подтверждён.":"Status unverified.")).toBeVisible();
    await expect(review).toHaveCount(1);
    for(const keys of [param(0)+param(2),param(0)+param(0),param(0)+param(1).slice(0,-1)+"b"]) {
      await page.goto(studio+keys);
      await expect(page.getByText(/Versions are unavailable|Версии недоступны/)).toBeVisible();
      await expect(launch).toHaveCount(0);
      await expect(review).toHaveCount(0);
    }
    expect(posts).toEqual(rows.slice(0,2).map(row=>root+"/"+row.id+"/run"));
    expect(errors).toEqual([]);
  });
}
