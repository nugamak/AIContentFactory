import { test, expect } from "@playwright/test";

test("visual cues preview only on the current draft and preserve the original text", async ({ page }) => {
  const language = (language: string) => page.request.put("/api/ui/preferences", {
    headers: {"X-Factory-Request":"1"}, data:{language},
  });
  expect((await language("en")).ok()).toBe(true);
  try {
    await page.goto("/a/food/creative-library?formats=1");
    await page.getByRole("navigation",{name:"Library sections"}).getByRole("button",{name:"Storyboard"}).click();
    await page.getByRole("button",{name:"New storyboard"}).click();
    await page.getByText("Advanced shot settings",{exact:true}).press("Enter");
    const camera = page.getByLabel("Custom camera direction", {exact:true});
    const light = page.getByLabel("Custom lighting",{exact:true});
    await camera.fill("Follow the mug");
    const panel = page.locator(".kd-guides");
    const choose = (name:string) => panel.getByRole("button",{name,exact:true});
    const apply = choose("Apply to draft");
    const writes: string[] = [];
    page.on("request", r => {
      if (r.method() !== "GET" && /creative-library|daily|queue/.test(r.url())) writes.push(r.url());
    });
    await panel.locator("summary").press("Enter");
    await choose("Push in").press("Space");
    await choose("From left").click();
    await expect(camera).toHaveValue("Follow the mug");
    await expect(panel).toContainText("Follow the mug → Follow the mug · Push in");
    await choose("Clear selection").click();
    await expect(apply).toBeDisabled();
    await choose("Wide shot").click();
    await camera.fill("x".repeat(999));
    await expect(apply).toBeDisabled();
    await choose("Close-up").click();
    await expect(apply).toBeDisabled();
    await expect(panel).toContainText("Shorten the text");
    await camera.fill("Follow the mug");
    await choose("Close-up").click();
    await choose("Window light").press("Enter");
    await apply.click();
    await expect(camera).toHaveValue("Follow the mug · Close-up");
    await expect(light).toHaveValue("Window light");
    await choose("Close-up").click();
    await expect(apply).toBeDisabled();
    await page.getByRole("button",{name:"Add shot"}).click();
    await expect(camera).toHaveValue("");
    await page.getByRole("combobox",{name:"Styles",exact:true}).selectOption({index:1});
    await panel.locator("summary").press("Enter");
    await panel.locator("input").check();
    await expect(panel).toContainText("Shot 1 ·");
    await apply.click();
    await expect(panel.locator("input")).toHaveCount(0);
    await page.setViewportSize({width:320,height:820});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect(writes).toEqual([]);
  } finally { await language("ru"); }
});
