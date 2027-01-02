import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("four original briefs bind one owned prop and leave the plan for explicit Daily assignment", async ({page}) => {
  test.setTimeout(60_000);
  const root = "/api/accounts/food/creative-library";
  const headers = {"X-Factory-Request":"1"};
  const language = (language: string) => page.request.put("/api/ui/preferences", {headers, data:{language}});
  expect((await language("en")).ok()).toBe(true);
  try {
    const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAkAAAAQCAIAAABLKsIUAAAAE0lEQVR4nGMwK7yCCzGMyg16OQA9xtUxofVp/gAAAABJRU5ErkJggg==", "base64");
    const upload = await page.request.post(root + "/references?media=image&rights=OWN", {headers, data:png});
    expect(upload.ok()).toBe(true);
    const {digest} = await upload.json();
    const art = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAABIAAAAgCAIAAACQHr+mAAAACXBIWXMAAAABAAAAAQBPJcTWAAAALUlEQVR4nGP8t+8EA+mAhQw9DKPasIDRkMQAo0GCAUaDBAOMBgkGGA0SBnQAAP+8AwJL0njzAAAAAElFTkSuQmCC","base64");
    const layout = await page.request.post(root + "/references?media=image&rights=OWN", {headers,data:art});
    expect(layout.ok()).toBe(true);
    const style = (await layout.json()).digest;
    const [subject, restricted] = [randomUUID(), randomUUID()];
    for (const id of [subject, restricted]) {
      const row = await page.request.put(root + "/characters/" + id + "?expected=0", {headers, data:{
        name: "Prop " + id.slice(0,8), person:"fictional", traits:{},
        references:[{role:"prop", media:"image", rights:"OWN", digest,
          evidence:"Local drawing for the test", exclusions:id===subject?"":"No advertising"},
          {role:"style", media:"image", rights:"OWN", digest:style, evidence:"Original layout"}],
      }});
      expect(row.ok()).toBe(true);
    }
    const writes: string[] = [];
    page.on("request", r => {
      if (r.method()==="POST" && r.url().includes("/social/daily")) writes.push(r.url());
    });
    const field = (name:string) => page.getByRole("combobox",{name,exact:true});
    await page.goto("/a/food/creative-library");
    await page.getByRole("navigation",{name:"Library sections"}).getByRole("button",{name:"Storyboard"}).click();
    await page.getByRole("button",{name:"New storyboard"}).click();
    await field("Workflow template").selectOption("source.excerpt");
    await page.getByText("Production guide", {exact:false}).click();
    await expect(page.getByText(/existing transcript/)).toBeVisible();
    await expect(page.getByRole("link",{name:"Choose a clip in Review"})).toHaveAttribute("href","/a/food/review");
    await expect(page.getByRole("button",{name:"Draft three shots"})).toHaveCount(0);
    for (const [kind,angle,line] of [["sponsor","ugc","Ad. Here is a cover sketch."],
      ["creator","lesson","There is almost no margin on the left."],["creator","story","It started with just one drawing."]]) {
      await field("Workflow template").selectOption("original."+kind);
      await field("Story angle").selectOption(angle!);
      await expect(field("Opening line").locator("option:checked")).toHaveText(line!);
    }
    for (const kind of ["own", "sponsor", "affiliate", "creator"]) {
      await page.getByRole("button",{name:"New storyboard"}).click();
      if(kind==="creator"){
        await expect(page.getByLabel("Main action",{exact:true})).toHaveValue("Put the page on a support.");
        await page.getByRole("dialog").getByRole("button",{name:"Discard changes"}).press("Enter");
      }
      await field("Workflow template").selectOption("original." + kind);
      const goal = page.getByLabel("Video goal");
      await goal.fill("x".repeat(100));
      await expect(page.getByText(/goal has reached 100/)).toBeVisible();
      await goal.fill("Blue ceramic cup");
      await field("Subject card").selectOption(subject);
      const prop = field("One prop across all shots");
      const draft = page.getByRole("button",{name:"Draft three shots"});
      await expect(prop.locator("option")).toHaveCount(2);
      await expect(page.getByText("Wan can change the shape", {exact:false})).toBeVisible();
      await prop.selectOption({index:1});
      await field("Subject card").selectOption(restricted);
      await expect(prop.locator("option")).toHaveCount(1);
      await expect(draft).toBeDisabled();
      await field("Subject card").selectOption(subject);
      await expect(prop.locator("option")).toHaveCount(2);
      await expect(draft).toBeDisabled();
      await prop.selectOption({index:1});
      if (kind === "own") {
        await expect(field("Story angle").locator("option")).toHaveCount(5);
        const panel = page.locator("details").filter({hasText:"Shot layouts from this card"});
        await panel.locator("summary").click();
        const layout = panel.locator("select").nth(1);
        await layout.selectOption({index:1});
        await field("Story angle").selectOption("comparison");
        await expect(layout).toHaveValue("");
        await layout.selectOption({index:1});
      }
      await field("Opening line").selectOption("1");
      const opening = await field("Opening line").locator("option:checked").innerText();
      await page.setViewportSize({width:390,height:900});
      expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await draft.click();
      const saved = page.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
      await page.getByRole("button",{name:"Freeze storyboard"}).click();
      const result = await saved;
      expect(result.ok()).toBe(true);
      const {id,version,payload:{document:doc,sha256}} = await result.json();
      expect(doc.plan.character).toEqual({id:subject,version:1});
      expect(doc.plan.workflow).toBeNull();
      expect(doc.plan.goal).toBe("Blue ceramic cup");
      expect(doc.plan.shots[0].dialogue).toBe(opening);
      if (kind === "creator") expect(doc.plan.shots[1].dialogue).toBe("What do you notice up close?");
      expect(doc.shots).toHaveLength(3);
      for (const [i,s] of doc.shots.entries()) {
        expect(s.operation).toBe("direct");
        expect(s.end_s-s.start_s).toBe(5);
        const hasLayout = i === 1 && kind === "own";
        expect(s.references).toHaveLength(hasLayout ? 2 : 1);
        if (hasLayout) expect(s.references[1]).toMatchObject({role:"style", digest:style});
        expect(s.references[0].digest).toBe(digest);
      }
      expect(doc.publication_authorized).toBe(false);
      expect(doc.external_calls).toBe(false);
      const stored = await page.request.get(root + "/documents/plan/" + id + "?version=" + version);
      expect((await stored.json()).payload.document.plan).toEqual(doc.plan);
      await expect(page.getByRole("region",{name:"One-off assignment"})).toBeVisible();
      const download = async () => {
        const panel = page.locator("details").filter({hasText:"Episode brief"});
        if (!(await panel.getByRole("button").isVisible())) await panel.locator("summary").click();
        const getFile = page.waitForEvent("download");
        await panel.getByRole("button", {name:"Download episode brief"}).click();
        return JSON.parse(await readFile(await (await getFile).path(), "utf8"));
      };
      const brief = await download();
      expect(brief).toMatchObject({schema:"kadrdeck.original-recipe.v1", account_slug:"food",
        plan_id:id, plan_version:version, plan_sha256:sha256, prop_sha256:digest,
        angle:kind === "own" ? "comparison" : kind, review_master:null, publication_authorized:false});
      expect(brief.shots.map((s:{scene_id:string}) => s.scene_id)).toEqual(doc.plan.shots.map((s:{scene_id:string})=>s.scene_id));
      expect(brief.shots.map((s:{layout_sha256:string|null})=>s.layout_sha256)).toEqual([null,kind === "own" ? style : null,null]);
      expect(brief.shots.map((s:{start_s:number}) => s.start_s)).toEqual([0,5,10]);
      if (kind === "affiliate") {
        // An edited CTA belongs only to its new revision, even when the artwork is unchanged.
        const last = page.getByRole("button", {name:"Shot 3 · 5s", exact:true});
        const line = page.getByLabel("Dialogue and voice", {exact:true});
        await last.click();
        await expect(line).toHaveValue(doc.plan.shots[2].dialogue);
        const change = "Compare the handle with the product card.";
        await line.fill(change);
        const next = page.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes(root+"/plans/"+id));
        await page.getByRole("button",{name:"Freeze storyboard"}).click();
        const edited = await next;
        expect(edited.ok()).toBe(true);
        const revision = await edited.json();
        expect(revision.version).toBe(version+1);
        const expected = structuredClone(doc.plan);
        expected.shots[2].dialogue = change;
        expect(revision.payload.document.plan).toEqual(expected);
        expect(revision.payload.document.publication_authorized).toBe(false);
        await expect(field("Version")).toHaveValue(String(version+1));
        expect(await download()).toMatchObject({plan_version:version+1, plan_sha256:revision.payload.sha256,
          metadata_draft:{closing_line:change}});
        await field("Version").selectOption(String(version));
        await expect(field("Version")).toHaveValue(String(version));
        await last.click();
        await expect(line).toHaveValue(doc.plan.shots[2].dialogue);
        expect(await download()).toEqual(brief);
        await page.getByLabel("Main action", {exact:true}).fill("Put the page on a support.");
        await expect(page.getByText("Download episode brief")).toHaveCount(0);
      }
    }
    expect(writes).toEqual([]);
  } finally { await language("ru"); }
});
