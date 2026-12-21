import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("three original briefs bind one owned prop and leave the plan for explicit Daily assignment", async ({page}) => {
  const root = "/api/accounts/food/creative-library";
  const headers = {"X-Factory-Request":"1"};
  const language = (language: string) => page.request.put("/api/ui/preferences", {headers, data:{language}});
  expect((await language("en")).ok()).toBe(true);
  try {
    const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAkAAAAQCAIAAABLKsIUAAAAE0lEQVR4nGMwK7yCCzGMyg16OQA9xtUxofVp/gAAAABJRU5ErkJggg==", "base64");
    const upload = await page.request.post(root + "/references?media=image&rights=OWN", {headers, data:png});
    expect(upload.ok()).toBe(true);
    const {digest} = await upload.json();
    const [subject, restricted] = [randomUUID(), randomUUID()];
    for (const id of [subject, restricted]) {
      const row = await page.request.put(root + "/characters/" + id + "?expected=0", {headers, data:{
        name: "Prop " + id.slice(0,8), person:"fictional", traits:{},
        references:[{role:"prop", media:"image", rights:"OWN", digest,
          evidence:"Local drawing for the test", exclusions:id===subject?"":"No advertising"}],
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
    for (const kind of ["own", "affiliate", "creator"]) {
      await page.getByRole("button",{name:"New storyboard"}).click();
      await field("Workflow template").selectOption("original." + kind);
      await page.getByLabel("Video goal").fill("Blue ceramic cup");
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
      await field("Opening line").selectOption("1");
      const opening = await field("Opening line").locator("option:checked").innerText();
      await page.setViewportSize({width:390,height:900});
      expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await draft.click();
      const saved = page.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
      await page.getByRole("button",{name:"Freeze storyboard"}).click();
      const result = await saved;
      expect(result.ok()).toBe(true);
      const {id,version,payload:{document:doc}} = await result.json();
      expect(doc.plan.character).toEqual({id:subject,version:1});
      expect(doc.plan.workflow).toBeNull();
      expect(doc.plan.goal).toBe("Blue ceramic cup");
      expect(doc.plan.shots[0].dialogue).toBe(opening);
      if (kind === "creator") expect(doc.plan.shots[1].dialogue).toBe("What do you notice up close?");
      expect(doc.shots).toHaveLength(3);
      for (const s of doc.shots) {
        expect(s.operation).toBe("direct");
        expect(s.end_s-s.start_s).toBe(5);
        expect(s.references).toHaveLength(1);
        expect(s.references[0].digest).toBe(digest);
      }
      expect(doc.publication_authorized).toBe(false);
      expect(doc.external_calls).toBe(false);
      const stored = await page.request.get(root + "/documents/plan/" + id + "?version=" + version);
      expect((await stored.json()).payload.document.plan).toEqual(doc.plan);
      await expect(page.getByRole("region",{name:"One-off assignment"})).toBeVisible();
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
        await field("Version").selectOption(String(version));
        await expect(field("Version")).toHaveValue(String(version));
        await last.click();
        await expect(line).toHaveValue(doc.plan.shots[2].dialogue);
      }
    }
    expect(writes).toEqual([]);
  } finally { await language("ru"); }
});
