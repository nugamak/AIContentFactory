import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE saves the local export, rechecks permission and reopens its exact job", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const root = daily + "/entries/entry/assembly";
  const shot = "a".repeat(64), packet = "b".repeat(64), sha = "c".repeat(64);
  const catalog="/api/accounts/gaming/connections/tools";
  const tool={tool_id:"daily.finalize",connection_id:"ffmpeg-aac96",display_name:"FFmpeg · AAC 96 kb/s",
    readiness:"READY",external_calls:false,capability_sha256:"6".repeat(64),
    cost:{currency:"USD",unit:"run",external_cost_micros:0}};
  const version={version:1,sha256:"8".repeat(64),connection_id:tool.connection_id,tool_id:tool.tool_id,
    source_job_id:"baseline",source_sha256:sha,capability_sha256:tool.capability_sha256,audio_kbps:96};
  let saved=false,changed=false,unrelated=false;
  const newer={...version,version:2,sha256:"4".repeat(64)};
  const posts:unknown[]=[];
  await page.route("**/api/**", route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-12",stage:"PLANNED",plan_name:"Mira",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if(path===root+"-options")return route.fulfill({json:{packet_sha256:packet,shots:[{
      number:1,scene_id:"scene",direction_sha256:packet,prompt:"Workshop",options:[{digest:shot,role:"front",media:"image"}]}]}});
    if(path===catalog)return route.fulfill({json:{schema:"factory.tools/1",tools:[
      changed?{...tool,capability_sha256:"9".repeat(64)}:tool,
      {...tool,connection_id:"unknown",display_name:"No quote",cost:null}]}});
    if(path===root+"/workflow" && request.method()==="GET")
      return route.fulfill({json:{versions:changed?[newer,version]:saved?[version]:[]}});
    if(path===root+"/workflow/run" && request.method()==="GET"){
      const selected=url.searchParams.get("version")==="1"?version:newer;
      if(url.searchParams.get("sha256")!==selected.sha256)return route.fulfill({status:409,json:{}});
      const v=selected.version;
      const ran=posts.length>1;
      return route.fulfill({json:{...selected,schema:"factory.run/1",node_id:"daily.finalize",
        account_slug:"gaming",workflow_id:"entry",sha256:unrelated?"0".repeat(64):selected.sha256,
        state:ran?"COMPLETED":"NOT_STARTED",run_id:ran?"job-"+v:null,attempts:ran?1:0,
        output:ran?{sha256:"f".repeat(64),size_bytes:42}:null,
        review:ran?{run_id:"run-"+v,item_id:"item-"+v,edit_version_id:"edit-"+v}:null}});
    }
    if(request.method()==="POST"){
      posts.push(request.postDataJSON());
      if(path===root+"/workflow"){saved=true;return route.fulfill({json:version});}
      if(path===root+"/workflow/run")return route.fulfill({json:{job_id:"export",state:"QUEUED"}});
    }
    if(path===root){
      const exported=url.searchParams.get("job_id")==="export";
      return route.fulfill({json:{job_id:exported?"export":"baseline",state:"COMPLETED",
        receipt:{sha256:exported?"f".repeat(64):sha,size_bytes:42,audio:"silent_aac",workflow:exported?version:undefined}}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  const open=async()=>{
    await page.goto("/a/gaming/daily");
    await page.getByText("Edit a video from references",{exact:true}).click();
    await page.getByText("Export versions · local audio",{exact:true}).click();
  };
  await open();
  const select=page.getByLabel("Export connection");
  const rights=page.getByLabel(/I hold the rights to this version/);
  const run=page.getByRole("button",{name:"Run version"});
  await expect(select.locator("option[value=unknown]")).toHaveJSProperty("disabled",true);
  await select.selectOption(tool.connection_id);
  const save=page.getByRole("button",{name:"Save export version"});
  await expect(save).toBeDisabled();
  await rights.check();
  await save.click();
  await expect(run).toBeVisible();
  await expect(page.getByText("Version saved. No runs yet.")).toBeVisible();
  await expect(rights).not.toBeChecked();
  const confirm={confirmed:true,max_external_cost_usd_micros:0};
  expect(posts).toEqual([{...confirm,source_job_id:"baseline",source_sha256:sha,
    connection_id:tool.connection_id,capability_sha256:tool.capability_sha256,expected_version:0}]);
  await page.reload();
  await open();
  await page.getByRole("combobox",{name:"Export version",exact:true}).selectOption("1");
  await expect(run).toBeDisabled();
  await rights.check();
  await run.click();
  await expect(page.getByText("Export version v1 · AAC 96 kb/s")).toBeVisible();
  expect(posts).toHaveLength(2);
  expect(posts[1]).toEqual({...confirm,version:1,sha256:version.sha256});
  changed=true;
  await page.getByText("Export versions · local audio",{exact:true}).click();
  await expect(page.getByText(/The connection is unavailable or has changed/)).toBeVisible();
  await page.reload();
  await open();
  const pick=page.getByRole("combobox",{name:"Export version",exact:true});
  const review=page.getByRole("link",{name:/Open saved version in Review/});
  for(const v of [2,1]){
    await pick.selectOption(String(v));
    await expect(review).toHaveAttribute("href","/a/gaming/review?run=run-"+v+"&clip=item-"+v);
    await expect(page.getByRole("link",{name:/Open export job/}))
      .toHaveAttribute("href","/queue?account=gaming&job=job-"+v);
  }
  unrelated=true;
  await pick.selectOption("2");
  await expect(page.getByText(/Could not verify the job/)).toBeVisible();
  await expect(review).toHaveCount(0);
  await expect(run).toBeDisabled();
  expect(posts).toHaveLength(2);
});
