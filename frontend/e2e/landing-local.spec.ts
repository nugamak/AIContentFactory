import { test, expect } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

// No real references in the repository. Validate selection, privacy and controls
// with inert files under reduced motion. Decoding is checked in the private kit.
test("a private landing collection stays in this tab across RU/EN and is released on close", async ({page},info) => {
  const folder = info.outputPath("local");
  await mkdir(folder,{recursive:true});
  const docs = Array.from({length:5}, (_,i)=>({
    id:"sample-"+i,category:{ru:"Тест",en:"Test"},title:{ru:"Кадр "+i,en:"Frame "+i},
    ratio:"wide",seconds:5,disabled:false,preview:"demo.mp4",poster:"demo.webp",
    source:"https://example.invalid/reference",origin:"KADRDECK_GENERATED",publicDisplay:true,
  }));
  await writeFile(join(folder,"Collection.json"),JSON.stringify(docs));
  await writeFile(join(folder,"demo.webp"),"placeholder");
  await writeFile(join(folder,"demo.mp4"),"placeholder");
  const calls:string[]=[];
  page.on("request",r=>{
    if(r.method()!=="GET" || r.url().includes("/api/") || r.url().includes("example.invalid"))calls.push(r.url());
  });
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.setViewportSize({width:320,height:844});
  await page.goto("/landing?lang=ru");
  const selection=page.locator(".kd-local");
  const panel=selection.locator(".kdvp-panel");
  await expect(page.locator(".landing-hero + .kd-local + #workflow")).toHaveCount(1);
  await expect(panel).toHaveCount(0);
  const [dialog]=await Promise.all([page.waitForEvent("filechooser"),
    selection.getByRole("button",{name:"Открыть папку"}).press("Enter")]);
  await dialog.setFiles(folder);
  await expect(panel).toHaveCount(5);
  await panel.nth(2).press("ArrowRight");
  await expect(panel.nth(3)).toBeFocused();
  await expect(panel.nth(3)).toHaveAttribute("aria-pressed","true");
  await expect(selection.locator("video[src]")).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320);
  await page.locator(".landing-language [lang=en]").click();
  await expect(panel.nth(3)).toHaveAccessibleName("Test · Frame 3");
  await expect(panel.nth(3)).toHaveAttribute("aria-pressed","true");
  await expect(selection).toContainText("Local viewing only");
  await page.goBack();
  await expect(panel.nth(3)).toHaveAccessibleName("Тест · Кадр 3");
  await panel.nth(3).press("Home");
  await expect(panel.first()).toBeFocused();
  const invalid=info.outputPath("invalid");
  await mkdir(invalid,{recursive:true});
  await writeFile(join(invalid,"Collection.json"),"[]");
  await selection.locator("input").setInputFiles(invalid);
  await expect(selection.getByRole("status")).toContainText("Не удалось");
  await expect(panel).toHaveCount(5);
  await selection.getByRole("button",{name:"Закрыть подборку"}).press("Enter");
  await expect(panel).toHaveCount(0);
  await expect(selection.getByRole("button",{name:"Открыть папку"})).toBeFocused();
  await selection.locator("input").setInputFiles(folder);
  await expect(panel).toHaveCount(5);
  await page.reload();
  await expect(selection).toBeVisible();
  await expect(panel).toHaveCount(0);
  expect(calls).toEqual([]);
});
