import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

test.use({ hasTouch: true, viewport: { width: 390, height: 900 } });

async function stageFixture(page: Page) {
  const root = "/api/accounts/gaming/creative-library";
  const headers = { "X-Factory-Request": "1" };
  expect((await page.request.put("/api/ui/preferences", { headers, data: { language: "en" } })).ok()).toBe(true);
  const character = randomUUID();
  expect((await page.request.put(`${root}/characters/${character}?expected=0`, { headers,
    data: { name: "Stage fixture", person: "fictional", traits: {} },
  })).ok()).toBe(true);
  const plan = randomUUID();
  const stage = { primary: { x: -1, z: -1 }, prop: { x: 1, z: 0 }, prop_name: "Lamp",
    camera: { x: 0, z: 3 }, focus: "primary" };
  const response = await page.request.put(`${root}/plans/${plan}?expected=0`, { headers, data: {
    name: "Stage touch fixture", goal: "Place the camera", character: { id: character, version: 1 },
    ratio: "9:16", profile: "structured_previs", language: "en", shots: [{
      recipe: "recipe.video_shot", scene: "Studio", action: "Turn", duration: 5,
      camera: "camera.dolly_in", light: "light.soft_window", style: "style.natural_documentary", stage,
    }],
  } });
  expect(response.ok(), await response.text()).toBe(true);
  return { root, plan, stage };
}

test("ShotPlan touch selects a nearby marker without moving the previous selection", async ({ page }) => {
  const { root, plan, stage } = await stageFixture(page);
  await page.goto(`/a/gaming/creative-library?plan=${plan}&version=1`);
  await page.getByText("Advanced shot settings", { exact: true }).click();
  const map = page.getByLabel("Stage plan from above");
  const selection = page.getByLabel("Move marker");
  const x = page.getByLabel("X metres"), z = page.getByLabel("Z metres");
  await expect(selection).toHaveValue("primary");
  await map.scrollIntoViewIfNeeded();
  const camera = (await map.locator('[data-marker="camera"] circle').boundingBox())!;
  expect(camera.height / 2).toBeLessThan(10);
  const nearby = { x: camera.x + camera.width / 2, y: camera.y + camera.height / 2 + 10 };
  expect(await map.evaluate((svg, { x, y }) => svg.contains(document.elementFromPoint(x, y)), nearby)).toBe(true);
  await page.touchscreen.tap(nearby.x, nearby.y);
  await expect(selection).toHaveValue("camera");
  await expect(x).toHaveValue("0");
  await expect(z).toHaveValue("3");
  await selection.selectOption("primary");
  await expect(x).toHaveValue("-1");
  await expect(z).toHaveValue("-1");

  const grid = (await map.boundingBox())!;
  await page.touchscreen.tap(grid.x + grid.width * .725, grid.y + grid.height * .275);
  await expect(x).toHaveValue("2");
  await expect(z).toHaveValue("-2");
  const save = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes(`${root}/plans/${plan}`));
  await page.getByRole("button", { name: "Freeze storyboard" }).click();
  const frozen = await save;
  expect(frozen.ok()).toBe(true);
  expect((await frozen.json()).payload.document.plan.shots[0].stage).toMatchObject({
    ...stage, primary: { x: 2, z: -2 },
  });
  await page.goto(`/a/gaming/creative-library?plan=${plan}&version=2`);
  await page.getByText("Advanced shot settings", { exact: true }).click();
  await expect(x).toHaveValue("2");
  await expect(z).toHaveValue("-2");

  await selection.selectOption("prop");
  await x.fill("2.2");
  await z.fill("-2");
  await map.scrollIntoViewIfNeeded();
  const primary = (await map.locator('[data-marker="primary"] circle').boundingBox())!;
  // The prop's widened hit area overlaps the visible primary marker at this scale.
  await page.touchscreen.tap(primary.x + primary.width / 2, primary.y + primary.height / 2);
  await expect(selection).toHaveValue("primary");
  await expect(x).toHaveValue("2");
  await expect(z).toHaveValue("-2");
});

test("ShotPlan keyboard moves only the focused marker and retains both versions", async ({ page }) => {
  const { root, plan, stage } = await stageFixture(page);
  await page.goto(`/a/gaming/creative-library?plan=${plan}&version=1`);
  await page.getByText("Advanced shot settings", { exact: true }).click();

  const map = page.getByLabel("Stage plan from above");
  const selection = page.getByLabel("Move marker");
  const lamp = map.getByRole("group", { name: "Lamp" });
  await selection.focus();
  await page.keyboard.press("Tab");
  await expect(map.getByRole("group", { name: "Primary character" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(lamp).toBeFocused();
  await expect(selection).toHaveValue("prop");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowUp");
  await expect(page.getByLabel("X metres")).toHaveValue("1.1");
  await expect(page.getByLabel("Z metres")).toHaveValue("-0.1");

  const save = page.waitForResponse(r => r.request().method() === "PUT" && r.url().includes(`${root}/plans/${plan}`));
  await page.getByRole("button", { name: "Freeze storyboard" }).click();
  const frozen = await save;
  expect(frozen.ok()).toBe(true);
  expect((await frozen.json()).payload.document.plan.shots[0].stage).toEqual({ ...stage, secondary: null, prop: { x: 1.1, z: -0.1 } });
  for (const [version, x, z] of [[1, "1", "0"], [2, "1.1", "-0.1"]] as const) {
    await page.goto(`/a/gaming/creative-library?plan=${plan}&version=${version}`);
    await page.getByText("Advanced shot settings", { exact: true }).click();
    await selection.selectOption("prop");
    await expect(page.getByLabel("X metres")).toHaveValue(x);
    await expect(page.getByLabel("Z metres")).toHaveValue(z);
  }
});
