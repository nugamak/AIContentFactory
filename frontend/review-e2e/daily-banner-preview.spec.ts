import {createHash} from "node:crypto";
import {readFile, writeFile} from "node:fs/promises";
import {expect, test} from "@playwright/test";

test("restore the exact Daily banner and seek its animation both ways", async ({page,baseURL}) => {
  const fixture = process.env.DAILY_BANNER_PREVIEW_FIXTURE;
  test.skip(!fixture || !baseURL || new URL(baseURL).hostname !== "127.0.0.1",
    "Requires an isolated Daily database with an authored animated assembly.");
  const {slug, entry_id, job_id, png_sha256, master_sha256, dimensions} = JSON.parse(await readFile(fixture!, "utf8"));
  const origin = new URL(baseURL!).origin;
  await page.route(url => url.origin !== origin, route => route.abort());
  await page.request.put("/api/ui/preferences", {headers:{"X-Factory-Request":"1"},data:{language:"en"}});

  const url = `/a/${slug}/daily?entry=${entry_id}`;
  const assembly = `/api/accounts/${slug}/social/daily/entries/${entry_id}/assembly`;
  const entry = page.locator(`#daily-entry-${entry_id}`);
  const layer = entry.locator(".daily-banner-motion");
  const frameBox = layer.locator(".daily-banner-motion-frame");
  const slider = layer.getByRole("slider",{name:"Banner preview frame"});
  async function restore() {
    await entry.getByText("Edit a video from references",{exact:true}).click();
    await entry.getByLabel("Restore selections from an edit").selectOption(job_id);
    await expect(layer.getByText("Banner layer preview")).toBeVisible();
    await expect(layer.getByRole("img",{name:"Selected banner"})).toHaveAttribute("src",
      assembly+"/banner.png?job_id="+job_id);
    await expect.poll(() => layer.getByRole("img").evaluate((img:HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  }

  await page.goto(url);
  await restore();
  const png = await page.request.get(assembly+"/banner.png?job_id="+job_id);
  expect(png.ok()).toBe(true);
  expect(createHash("sha256").update(await png.body()).digest("hex")).toBe(png_sha256);
  const readMaster = () => page.request.get(assembly+"/video?job_id="+job_id);
  const before = await readMaster();
  expect(before.ok()).toBe(true);
  expect(createHash("sha256").update(await before.body()).digest("hex")).toBe(master_sha256);

  const measure = () => frameBox.evaluate(box => {
    const rect = box.getBoundingClientRect();
    const overlay = box.firstElementChild!;
    return {
      frame: Number(box.getAttribute("data-preview-frame")),
      y: (overlay.getBoundingClientRect().top - rect.top - box.clientTop)/box.clientHeight,
      alpha: Number(getComputedStyle(overlay).opacity),
      ratio: box.clientWidth/box.clientHeight,
    };
  });

  async function seek(frame:number) {
    await slider.evaluate((input:HTMLInputElement, frame) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value")!.set!.call(input, String(frame));
      input.dispatchEvent(new Event("input",{bubbles:true}));
    }, frame);
    await expect(frameBox).toHaveAttribute("data-preview-frame",String(frame));
  }

  const evidence = [];
  for (const [frame, alpha] of [[95,0],[96,0],[102,.5],[120,1],[143,4/48],[144,0],[102,.5]]) {
    await seek(frame);
    const got = await measure();
    expect(got.alpha).toBeCloseTo(alpha,5);
    expect(got.ratio).toBeCloseTo(dimensions[0]/dimensions[1],2);
    if (frame >= 96 && frame < 144) expect(got.y).toBeCloseTo(1/12+(1-(frame-96)/48)/24,2);
    evidence.push(got);
  }

  await seek(120);
  await slider.press("ArrowLeft");
  await expect(frameBox).toHaveAttribute("data-preview-frame","119");
  await seek(96);
  await layer.getByRole("button",{name:"Play",exact:true}).click();
  await expect.poll(async () => (await measure()).frame).toBeGreaterThan(96);
  await layer.getByRole("button",{name:"Pause",exact:true}).click();
  const paused = (await measure()).frame;
  await expect(frameBox).toHaveAttribute("data-preview-frame",String(paused));

  await page.reload();
  await restore();
  expect((await measure()).alpha).toBe(1);
  await layer.screenshot({path:test.info().outputPath("daily-banner-preview.png")});
  await writeFile(test.info().outputPath("preview-frames.json"),JSON.stringify({job_id, png_sha256, master_sha256, evidence},null,2));
  const after = await readMaster();
  expect(after.ok()).toBe(true);
  expect(createHash("sha256").update(await after.body()).digest("hex")).toBe(master_sha256);
});
