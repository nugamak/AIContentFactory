import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("an owned reference becomes an editable and reopenable storyboard", async ({page}) => {
  const fixture = process.env.FACTORY_REFERENCE_VIDEO_FIXTURE;
  test.skip(!fixture, "Set FACTORY_REFERENCE_VIDEO_FIXTURE to the CFR or VFR four-shot control and start a CPU worker");
  test.setTimeout(60_000);
  const headers = {"X-Factory-Request":"1"};
  const root = "/api/accounts/gaming/creative-library";
  const actor = randomUUID();
  expect((await page.request.put("/api/ui/preferences", {headers, data:{language:"en"}})).ok()).toBe(true);
  expect((await page.request.put(root + "/characters/" + actor + "?expected=0", {
    headers, data:{name:"Reference Test Actor", person:"fictional", traits:{}},
  })).ok()).toBe(true);
  await page.goto("/a/gaming/creative-library");
  const nav = page.getByRole("navigation", {name:"Library sections"});
  await nav.getByRole("button", {name:"References", exact:true}).click();
  await page.getByLabel("Reference video (MP4)").setInputFiles(fixture!);
  await page.getByLabel("Analysis rights").selectOption("OWN");
  await page.getByLabel("Source or permission evidence").fill("Owned reference control");
  await page.getByRole("button", {name:"Find shot boundaries"}).click();

  const suggested = page.getByRole("button", {name:/^Frame 27 ·/});
  const replacement = page.getByRole("button", {name:/^Frame 28 ·/});
  await expect(suggested).toHaveAttribute("aria-pressed", "true", {timeout: 30_000});
  await expect.poll(() => replacement.locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
  await suggested.click();
  await replacement.click();
  await expect(replacement).toHaveAttribute("aria-pressed", "true");
  if (process.env.FACTORY_REFERENCE_FRAMES_PNG) {
    await page.screenshot({path:process.env.FACTORY_REFERENCE_FRAMES_PNG, fullPage:true});
  }
  await page.getByLabel("Character for the draft").selectOption(actor);
  await page.getByRole("button", {name:"Open draft in storyboard"}).click();
  await expect(page.getByLabel("Video title")).toHaveValue("Reference video draft");
  await page.getByRole("button", {name:/^Shot 2 ·/}).click();
  await expect(page.getByText(/^Source range/)).toContainText("frames 28–57");
  await page.getByLabel("Main action").fill("Compare the panel controls");
  const persisted = page.waitForResponse(response => response.request().method() === "PUT" &&
    response.url().includes("/creative-library/plans/") && response.ok());
  await page.getByRole("button", {name:"Freeze storyboard"}).click();
  const revision = await (await persisted).json();
  const saved = revision.payload.document.plan.shots[1];
  expect(saved.action).toBe("Compare the panel controls");
  expect(saved.reference_source.start_frame).toBe(28);
  expect(saved.reference_source.start_us).toBe(1_167_833);

  await page.reload();
  await nav.getByRole("button", {name:"Storyboard", exact:true}).click();
  await page.getByLabel("Saved storyboards").selectOption(revision.id);
  await page.getByRole("button", {name:/^Shot 2 ·/}).click();
  await expect(page.getByLabel("Main action")).toHaveValue("Compare the panel controls");
  await expect(page.getByText(/^Source range/)).toContainText("frames 28–57");
  if (process.env.FACTORY_REFERENCE_PLAN_PNG) {
    await page.screenshot({path:process.env.FACTORY_REFERENCE_PLAN_PNG, fullPage:true});
  }
});
