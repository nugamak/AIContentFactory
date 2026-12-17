import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE compare only a bound prop, then stage a replacement without submitting", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social", daily = social + "/daily", root = daily + "/entries/entry/assembly";
  const packet = "a".repeat(64), grant = "b".repeat(64), prop = "c".repeat(64), take = "d".repeat(64);
  const scene = "stable:second", returned = {role:"returned_take", media:"video", digest:take, grant_sha256:grant};
  const source = {role:"prop", media:"image", digest:prop};
  const shots = [
    {number:1, scene_id:"another", options:[source,returned]},
    {number:2, scene_id:scene, options:[source,{...returned,source_prop_sha256:prop}]},
  ];
  const history = [{job_id:"saved",current_entry:true,narration:null,takes:{
    another:{digest:take,push_in:false,line:null},
    [scene]:{digest:take,push_in:false,line:{digest:"e".repeat(64),caption:"Original",rights:"OWN",evidence:"Owned"}},
  }}];
  // Owned synthetic pixels. Chromium CI need not support H.264. Two WebM frames from
  // ffmpeg -f lavfi -i color=blue:size=32x48:rate=5 -frames:v 2 -c:v libvpx-vp9 -fflags +bitexact -flags:v +bitexact -an test.webm
  const video = Buffer.from(
    "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAHdEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhB" +
    "ZUrmtTrIHGTbuMU6uEElTDZ1OsggEiTbuMU6uEHFO7a1OsggHH7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" +
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmoCrXsYMPQk" +
    "BNgIRMYXZmV0GETGF2ZkSJiEB5AAAAAAAAFlSua9euAQAAAAAAAE7XgQFzxYgAAAAAAAAAAZyBACK1nIN1bmSIgQCGhVZfVlA5" +
    "g4EBI+ODhAvrwgDgkLCBILqBMJqBAlWwhFW5gQFV7oEA7AEAAAAAAAACAAASVMNn1HNz0WPAi2PFiAAAAAAAAAABZ8icRaOHRU" +
    "5DT0RFUkSHj0xhdmMgbGlidnB4LXZwOWfIoUWjiERVUkFUSU9ORIeTMDA6MDA6MDAuNDAwMDAwMDAwAB9DtnXH54EAo62BAACA" +
    "gkmDQgAB8AL2ADgkHBhKAAAwYAAABZ///f6cD/////1HYL////V8AACjk4EAyACGAECSnABQAAADIAAAC3QcU7trkbuPs4EAt4" +
    "r3gQHxggF78IED", "base64");
  const pixel = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=","base64");
  const reads: string[] = [], writes: string[] = [];
  let withdrawn = false;
  await page.route("**/api/**",route=>{
    const req = route.request(), url = new URL(req.url()), path = url.pathname;
    if (req.method()!=="GET") {writes.push(path);return route.abort();}
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-17",stage:"PLANNED",plan_name:"Cup",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === root+"-options") return route.fulfill({json:{packet_sha256:packet,shots,history}});
    if (path === root) return route.fulfill({json:{job_id:null,state:null}});
    if (path.startsWith(root+"/returned-takes/compare/")) {
      reads.push(path);
      expect(Object.fromEntries(url.searchParams)).toEqual({packet_sha256:packet,scene_id:scene,grant_sha256:grant,take_sha256:take,prop_sha256:prop});
      if (withdrawn) return route.fulfill({status:404});
      return path.endsWith("/prop")
        ? route.fulfill({contentType:"image/png",body:pixel})
        : route.fulfill({contentType:"video/webm",status:206,headers:{"Content-Range":"bytes 0-"+(video.length-1)+"/"+video.length},body:video});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.setViewportSize({width:390,height:844});
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  const restore = page.getByLabel("Restore selections from an edit");
  await restore.selectOption("saved");
  const consent = page.getByLabel(/I have permission to edit the selected material/);
  await consent.check();
  await expect(page.locator('input[value="Original"]')).toHaveCount(1);
  const compare = page.getByText("Compare take with source PNG",{exact:true});
  await expect(compare).toHaveCount(1);
  expect(reads).toEqual([]);
  await compare.click();
  const use = page.getByRole("button",{name:"Use source PNG"});
  await expect(use).toBeDisabled();
  await page.getByLabel(/Detach this take/).check();
  await expect(use).toBeEnabled();
  await use.click();
  await expect(consent).not.toBeChecked();
  const shot = (n:number) => page.getByRole("combobox",{name:"Shot "+n,exact:true});
  await expect(shot(1)).toHaveValue(take);
  await expect(shot(2)).toHaveValue(prop);
  await expect(compare).toHaveCount(0);
  await expect(page.locator('input[value="Original"]')).toHaveCount(0);
  withdrawn=true;
  await shot(2).selectOption(take);
  await compare.click();
  await expect(page.getByText(/Could not load the pair/)).toBeVisible();
  await expect(use).toHaveCount(0);
  await expect(shot(2)).toHaveValue(take);
  expect(writes).toEqual([]);
});
