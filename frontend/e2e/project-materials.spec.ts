import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test("project materials follow the exact storyboard, reference bindings and shot edits", async ({page}) => {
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
    await page.goto("/a/food/creative-library?formats=1");
    await page.getByRole("navigation",{name:"Library sections"}).getByRole("button",{name:"Storyboard"}).click();
    await page.getByRole("button",{name:"New storyboard"}).click();
    await field("Workflow template").selectOption("original.own");
    await page.getByLabel("Video goal").fill("Blue ceramic cup");
    await field("Subject card").selectOption(subject);
    await field("One prop across all shots").selectOption({index:1});
    await page.getByRole("button",{name:"Draft three shots"}).click();
    const materials = page.locator(".kd-materials");
    await materials.locator("summary").focus();
    await page.keyboard.press("Enter");
    await expect(materials).toContainText("Prop " + subject.slice(0,8) + " · v1");
    const prop = materials.locator(".kd-source").filter({hasText:digest.slice(0,10)});
    await expect(prop).toContainText("Shots 1, 2, 3");
    await expect(prop).toContainText("OWN");
    await expect(materials).not.toContainText("No advertising");
    await page.getByRole("button",{name:"Freeze storyboard"}).click();
    await expect(materials.locator("summary")).toContainText("v1");
    await materials.locator("button").nth(1).click();
    await page.getByLabel("Main action", {exact:true}).fill("Put the page on a support.");
    await expect(materials.locator('[role=status]')).toHaveText("After edits, check shots 2 · relative to v1");
    await page.setViewportSize({width:320,height:820});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect(writes).toEqual([]);
  } finally { await language("ru"); }
});
