import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE reopens a Daily edition, saves layer changes and hands off its exact master", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming",name:"Gaming",id:"one",status:"ACTIVE"}];
  const social = "/api/accounts/gaming/social";
  const daily = social + "/daily";
  const root = daily + "/entries/entry/assembly";
  const shot = "a".repeat(64), packet = "b".repeat(64), sha = "c".repeat(64);
  const line = {scene_id:"scene",visual_sha256:shot,push_in:false,caption:"The bench is ready.",
    digest:"e".repeat(64),rights:"OWN",evidence:"Owned dialogue"};
  const original = {
    job_id:"baseline", current_entry:true, narration:null,
    takes:{scene:{digest:shot,push_in:false,line}},
    partner_banner:{digest:"d".repeat(64), rights:"LICENSED", evidence:"Licensed partner PNG", start_s:4, end_s:6},
  };
  const revised = {
    ...original, job_id:"revision", caption_position:"middle",
    partner_banner:{...original.partner_banner,start_s:7,end_s:9,width_percent:30,motion:"slide-fade-v1",color_recipe:"review-sdr-v1"},
  };
  let latest = original;
  const writes: unknown[] = [];
  const handoffs: unknown[] = [];
  await page.route("**/api/**", route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    if (path === social) return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],masters:[]}});
    if (path === daily) return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-12-12",stage:"PLANNED",plan_name:"Mira",plan_version:1,scenario:"Workshop",
        candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    if (path === daily+"/episodes") return route.fulfill({json:{episodes:[]}});
    if (path === root+"-options") return route.fulfill({json:{packet_sha256:packet,shots:[{number:1,scene_id:"scene",
      direction_sha256:packet,prompt:"Workshop",saved_dialogue:line.caption,
      options:[{digest:shot,role:"returned_take",media:"video"}]}],
      history:latest === original ? [original] : [revised,original]}});
    if (path === root) {
      if (request.method() === "POST") {
        writes.push(request.postDataJSON());
        latest = revised;
      }
      const version = url.searchParams.get("job_id") === original.job_id ? original : latest;
      return route.fulfill({json:{job_id:version.job_id,state:"COMPLETED",
        receipt:{sha256:sha,size_bytes:42,audio:"take_dialogue_mix",partner_banner:version.partner_banner,
          frames:[{scene_id:"scene",shot:1,sha256:shot}],
          segments:[{job_id:version.job_id,read_from_job:null,action:"encode",scene_id:"scene",sha256:sha,source_sha256:shot}]}}});
    }
    if (path === root+"/review") {
      handoffs.push(request.postDataJSON());
      return route.fulfill({json:{run_id:"run",item_id:"exact-master"}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await page.goto("/a/gaming/daily");
  await page.getByText("Edit a video from references",{exact:true}).click();
  const version = page.getByLabel("Restore selections from an edit");
  const start = page.getByLabel("Show from second");
  const end = page.getByLabel("Hide at second");
  const position = page.getByLabel("Dialogue caption position");
  const width = page.getByLabel("Maximum banner width (%)");
  const motion = page.getByLabel("Banner motion");
  const local = page.getByRole("checkbox",{name:/I have permission to edit/});
  const move = page.getByRole("slider",{name:"Move banner (s)"});
  await version.selectOption(original.job_id);
  await expect(start).toHaveValue("4");
  await expect(end).toHaveValue("6");
  await expect(width).toHaveValue("60");
  await expect(position).toHaveValue("bottom");
  await expect(motion).toHaveValue("");
  await expect(page.getByRole("checkbox",{name:/want to send it to Review after assembly/})).toHaveCount(0);

  const caption = page.getByLabel("Caption during dialogue");
  const estimate = page.getByTestId("edit-impact");
  await local.check();
  await page.getByText("Selected take dialogue",{exact:true}).click();
  await caption.fill("The bench is ready!");
  await expect(local).not.toBeChecked();
  await expect(estimate).toContainText("Captions changed in shots 1.");
  await expect(estimate).toContainText("External cost USD 0");
  await position.selectOption("middle");
  await expect(estimate).toHaveCount(0);
  await position.selectOption("bottom");
  await expect(estimate).toBeVisible();
  await caption.fill(line.caption);
  await expect(estimate).toHaveCount(0);
  expect(writes).toEqual([]);

  async function changeLayers() {
    await move.press("ArrowRight");
    await move.press("ArrowRight");
    await move.press("ArrowRight");
    await expect(start).toHaveValue("7");
    await expect(end).toHaveValue("9");
    await width.fill("30");
    await motion.selectOption("slide-fade-v1");
    await position.selectOption("middle");
  }
  await local.check();
  await changeLayers();
  await expect(local).not.toBeChecked();
  await page.getByRole("button",{name:"Undo layer changes"}).click();
  await expect(start).toHaveValue("4");
  await expect(end).toHaveValue("6");
  await expect(width).toHaveValue("60");
  await expect(position).toHaveValue("bottom");
  await expect(motion).toHaveValue("");
  expect(writes).toEqual([]);
  await changeLayers();
  await local.check();
  await page.getByRole("button",{name:"Render 15-second video"}).click();
  await expect.poll(()=>writes).toMatchObject([
    {choices:[shot],lines:[line],caption_position:"middle",partner_banner:revised.partner_banner},
  ]);
  const download = page.getByRole("link",{name:"Download video"});
  const preview = page.getByLabel("Completed edit preview");
  await expect(download).toHaveAttribute("href",root+"/video?job_id=revision");
  await page.getByText("Play the completed edit",{exact:true}).click();
  await expect(preview).toHaveAttribute("src",root+"/video?job_id=revision&inline=true");
  await expect(page.getByTestId("edit-segments")).toContainText("encoded 1");
  await page.getByRole("checkbox",{name:/I confirm rights to the whole video/}).check();
  await page.getByRole("button",{name:"Send whole video to Review"}).click();
  await expect.poll(()=>handoffs).toEqual([{job_id:"revision",sha256:sha,rights_confirmed:true,audio_intent:"AUDIBLE"}]);
  await expect(page.getByRole("link",{name:"Open whole video in Review"})).toHaveAttribute("href","/a/gaming/review?run=run&clip=exact-master");

  await page.reload();
  await page.getByText("Edit a video from references",{exact:true}).click();
  await version.selectOption(revised.job_id);
  await expect(start).toHaveValue("7");
  await expect(end).toHaveValue("9");
  await expect(width).toHaveValue("30");
  await expect(position).toHaveValue("middle");
  await expect(motion).toHaveValue("slide-fade-v1");
  await version.selectOption(original.job_id);
  await expect(download).toHaveAttribute("href",root+"/video?job_id=baseline");
  await expect(start).toHaveValue("4");
  await expect(motion).toHaveValue("");
  await expect(end).toHaveValue("6");
});
