import { expect, test } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const root = "/api/accounts/gaming/creative-library";
const headers = { "X-Factory-Request": "1" };
const sha256 = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

test("a frozen workflow template produces a downloadable Review master", async ({ page, context, baseURL }, run) => {
  const fixture = process.env.FACTORY_TEMPLATE_FIXTURE_DIR;
  test.skip(!fixture, "Requires local test media, FFmpeg and a running CPU worker");
  test.setTimeout(150_000);
  const evidence = process.env.FACTORY_TEMPLATE_EVIDENCE_DIR ?? run.outputDir;
  await mkdir(evidence, { recursive: true });
  const outbound: string[] = [];
  await context.route(/^https?:\/\//, async (route) => {
    if (new URL(route.request().url()).origin === new URL(baseURL!).origin) await route.fallback();
    else {
      outbound.push(route.request().url());
      await route.abort();
    }
  });
  expect((await page.request.put("/api/ui/preferences", { headers, data: { language: "en" } })).ok()).toBe(true);
  const references = [];
  for (const role of ["front", "three_quarter", "profile"]) {
    const bytes = await readFile(path.join(fixture!, role + ".png"));
    const upload = await page.request.post(root + "/references?media=image&rights=OWN", { headers, data: bytes });
    expect(upload.ok(), await upload.text()).toBe(true);
    references.push({ role, digest: sha256(bytes), media: "image", rights: "OWN", evidence: "Synthetic local fixture" });
  }
  const title = "Local template review " + Date.now();
  const actorId = randomUUID();
  const actor = await page.request.put(root + "/characters/" + actorId + "?expected=0", {
    headers, data: { name: title, person: "fictional", traits: {}, references },
  });
  expect(actor.ok(), await actor.text()).toBe(true);

  await page.goto("/a/gaming/content");
  // The account navigation also lives inside main. Use the action on the Content page.
  const library = page.getByRole("main").getByRole("link", { name: "Creative Library", exact: true })
    .and(page.locator("a.btn"));
  await expect(library).toHaveAttribute("href", "/a/gaming/creative-library");
  await library.click();
  await page.getByRole("button", { name: "Storyboard", exact: true }).click();
  await page.getByLabel("Workflow template").selectOption("workflow.wf_tech_explainer_15s");
  await page.getByRole("button", { name: "Start from template" }).click();
  await page.getByLabel("Video title").fill(title);
  await page.getByRole("combobox", { name: "Character and version", exact: true }).selectOption(actorId);
  await page.getByRole("combobox", { name: "Resolution", exact: true }).selectOption("480p");
  await page.getByRole("button", { name: "Freeze storyboard" }).click();
  await page.getByRole("link", { name: "Open Daily to launch" }).click();
  await page.getByLabel(/Template assignment date/).fill("2026-03-19");

  const checked = page.getByLabel("Checked storyboard version");
  await expect(checked).toContainText(`${title} · v1`);
  await expect(checked).toContainText("9:16 · 15 s · 3");
  await expect(page.getByLabel("Provider and cost").first()).toContainText("Local FFmpeg · CPU");
  await expect(page.getByLabel("Provider and cost").first()).toContainText("0 · no external calls");
  await page.screenshot({ path: path.join(evidence, "template-check.png") });
  await page.getByRole("button", { name: "Prepare template assignment" }).click();
  await expect(page.getByRole("link", { name: "Open template assignment" })).toBeVisible();
  await page.reload();
  await page.getByRole("link", { name: "Open template assignment" }).click();
  const entry = page.locator("[id^=daily-entry-]").filter({ hasText: title });
  await entry.getByText("Edit a video from references", { exact: true }).click();
  for (const [index, reference] of references.entries()) {
    await entry.getByRole("combobox", { name: `Shot ${index + 1}`, exact: true }).selectOption(reference.digest);
  }
  const render = entry.getByRole("button", { name: "Render 15-second video" });
  await expect(render).toBeDisabled();
  await entry.getByRole("checkbox", { name: /permission to edit the selected material/ }).check();
  await render.click();
  await expect(entry.getByRole("link", { name: "Edit receipt" })).toBeVisible({ timeout: 55_000 });
  const receiptResponse = await page.request.get((await entry.getByRole("link", { name: "Edit receipt" }).getAttribute("href"))!);
  expect(receiptResponse.ok()).toBe(true);
  const receipt = await receiptResponse.json();
  await entry.getByRole("checkbox", { name: /silence is intentional/ }).check();
  await entry.getByRole("button", { name: "Send whole video to Review" }).click();
  await entry.getByRole("link", { name: "Open whole video in Review" }).click();
  const item = new URL(page.url()).searchParams.get("clip");
  expect(item).toBeTruthy();
  await page.getByRole("button", { name: "Render master", exact: true }).click();
  const current = page.getByRole("button", { name: "Current master", exact: true });
  await expect(current).toBeEnabled({ timeout: 55_000 });
  await current.click();
  const player = page.locator("video[aria-label='Clip preview']");
  await player.evaluate(async (video: HTMLVideoElement) => { video.muted = true; await video.play(); });
  await expect.poll(() => player.evaluate((video: HTMLVideoElement) => video.duration)).toBeCloseTo(15, 2);
  await expect(page.getByRole("button", { name: "Approve master", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: "Approve master", exact: true }).click();
  await expect(page.getByText("Current master approved.")).toBeVisible();
  const href = page.getByRole("link", { name: /Download master.*MP4/ });
  const masterPath = path.join(evidence, "review-master.mp4");
  const download = page.waitForEvent("download");
  await href.click();
  await (await download).saveAs(masterPath);
  const master = await readFile(masterPath);
  const statusResponse = await page.request.get(`/api/accounts/gaming/content-items/${item}/approval-render`);
  const { approval_render } = await statusResponse.json();
  await expect(href).toHaveAttribute("href", new RegExp(approval_render.artifact_id + "$"));
  const response = await page.request.get((await href.getAttribute("href"))!);
  const digest = sha256(master);
  expect(response.headers().etag).toBe(`"${digest}"`);
  expect(outbound).toEqual([]);
  await page.screenshot({ path: path.join(evidence, "template-review.png") });
  await writeFile(path.join(evidence, "template-receipt.json"), JSON.stringify({
    review_item: item, receipt, approval_render, mp4_sha256: digest, mp4_size_bytes: master.length, outbound,
  }, null, 2));
});
