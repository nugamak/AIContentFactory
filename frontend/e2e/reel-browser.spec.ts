import { test,expect } from "@playwright/test";

test("local catalog picks a specific angle without a generation, download or upload",async ({page})=>{
  const writes:string[] = [];
  page.on("request",r=>{if(r.method()==="POST" && r.url().includes("creative-library"))writes.push(r.url())});
  await page.goto("/a/food/creative-library?formats=1");
  const browser=page.locator(".kd-reels");
  await expect(browser.locator(".kr-cards button")).toHaveCount(12);
  await browser.locator('[data-id="story.ugc"]').click();
  await browser.locator(".kr-use").click();
  await expect(page.locator("select:has(option[value='original.sponsor'])")).toHaveValue("original.sponsor");
  await expect(page.locator("select:has(option[value='ugc'])")).toHaveValue("ugc");
  expect(writes).toEqual([]);
});

test("source pointer is inert and local collection edits are per account",async({page})=>{
  const remote:string[]=[];
  page.on("request",r=>{if (r.url().includes("example.org"))remote.push(r.url())});
  await page.goto("/a/food/creative-library?formats=1");
  await page.locator(".kd-reels header button").click();
  const add=page.locator(".kr-manager button").first();
  const input=page.locator(".kr-manager input[type=url]");
  await input.fill("javascript:alert(1)");
  await add.click();
  await expect(page.locator(".kd-reels [role=status]")).toContainText("HTTPS");
  await input.fill("https://example.org/source");
  await add.click();
  await expect(page.locator(".kr-info code")).toContainText("example.org");
  await expect(page.locator(".kr-cards button")).toHaveCount(13);
  await page.locator(".kr-actions button").nth(1).click();
  await expect(page.locator(".kr-cards button").nth(1)).toHaveAttribute("data-id",/^user-/);
  await page.locator(".kr-actions button").nth(3).click();
  await expect(page.locator(".kr-cards button")).toHaveCount(12);
  expect(remote).toEqual([]);
});
