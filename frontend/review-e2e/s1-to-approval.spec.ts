import { expect, test, type Page, type Response } from "@playwright/test";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { useLanguage } from "../e2e/lang";
import type { EditView, History, RenderStatus, ReviewRun } from "../src/review/types";

test.use({ actionTimeout: 100_000 });

const source = process.env.S22B_AUTHORIZED_SOURCE;
const evidence = process.env.S22B_EVIDENCE_DIR;
const resumeId = process.env.S22B_RESUME_RUN_ID;
const runs = "/api/accounts/gaming/pipeline-runs";
const jobs = "/api/queue/jobs?account=gaming&limit=100";
const mutation = (page: Page, path: string, method = "POST") =>
  page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === method, { timeout: 100_000 });

async function json<T>(page: Page, path: string) {
  const response = await page.request.get(path);
  expect(response.ok(), path).toBeTruthy();
  return await response.json() as T;
}

async function readJobs(page: Page, runId: string, stage: string) {
  const data = await json<{ jobs: { id: string; stage: string; pipeline_id: string }[] }>(page, jobs);
  return data.jobs.filter(job => job.pipeline_id === runId && job.stage === stage);
}

async function replay(page: Page, response: Response) {
  const original = response.request();
  const key = original.headers()["idempotency-key"];
  const result = await page.request.post(original.url(), {
    headers: { "X-Factory-Request": "1", ...(key ? { "Idempotency-Key": key } : {}) },
    data: original.postDataJSON(),
  });
  expect(result.ok(), new URL(original.url()).pathname + " replay").toBeTruthy();
  return { status: result.status(), data: await result.json() };
}

test("authorized video through browser S1, exact master, and approval with replay and stale draft", async ({ page, baseURL }) => {
  test.skip(!source || !evidence || !baseURL, "Set the isolated real-media acceptance environment explicitly.");
  test.setTimeout(26 * 60_000);
  const origin = new URL(baseURL!).origin;
  expect(new URL(origin).hostname).toBe("127.0.0.1");

  const record: Record<string, unknown> = resumeId
    ? JSON.parse(await readFile(join(evidence!, "BROWSER_EVIDENCE.json"), "utf8")) : {};
  if (resumeId) expect(record.start).toMatchObject({ runId: resumeId, initial: 201, replay: 200 });
  const saveEvidence = () => writeFile(join(evidence!, "BROWSER_EVIDENCE.json"), JSON.stringify(record, null, 2));
  const screenshot = (name: string) => page.screenshot({ path: join(evidence!, name + ".png"), fullPage: true });
  const outsideRequests: string[] = [];
  const setup = async (tab: Page) => {
    await useLanguage(tab, "en");
    await tab.setViewportSize({ width: 1440, height: 1000 });
    tab.on("request", request => {
      const target = new URL(request.url());
      if (target.origin !== origin) outsideRequests.push(target.origin);
    });
  };
  await setup(page);
  try {
    let runId: string;
    if (resumeId) {
      runId = resumeId;
      await page.addInitScript(id => sessionStorage.setItem("aicf.s1-run:gaming", id), resumeId);
      await page.goto("/a/gaming/overview");
    } else {
      await page.goto("/a/gaming/overview");
    await page.getByLabel("Choose a video file").setInputFiles(source!);
    const reserved = mutation(page, runs + "/uploads");
    await page.getByRole("button", { name: "Upload video" }).click();
    const reservation = await reserved;
    expect(reservation.status()).toBe(201);
    const uploadId = (await reservation.json()).upload_id;
    await page.getByLabel("Source rights").selectOption("LICENSED");
    await page.getByLabel("Basis for use").fill("Owner confirmed permission for this local test.");
    await page.getByLabel("Evidence or licence note").fill("Prior explicit F2/F3 authorization for this file.");
    const start = page.getByRole("button", { name: "Start S1 processing" });
    await expect(start).toBeDisabled();
    await page.getByRole("checkbox", { name: "I confirm these rights for this run." }).check();
    await screenshot("01-upload-and-rights");

    const finalized = mutation(page, runs);
    await start.click();
    const startResult = await finalized;
    expect(startResult.status(), "initial S1 start").toBe(201);
    const started = await startResult.json();
    runId = started.id as string;
    expect(startResult.request().postDataJSON().upload_id).toBe(uploadId);
    const finalizeReplay = await replay(page, startResult);
    expect(finalizeReplay.status).toBe(200);
    expect(finalizeReplay.data).toMatchObject({ id: runId, replayed: true });
    const entry = await readJobs(page, runId, "s1.prepare");
    expect(entry).toHaveLength(1);
    expect(await page.evaluate(() => sessionStorage.getItem("aicf.s1-run:gaming"))).toBe(runId);
    record.start = { uploadId, runId, initial: startResult.status(), replay: finalizeReplay.status, prepareJob: entry[0].id };
    await saveEvidence();
    await expect(page.getByRole("heading", { name: "S1 processing" })).toBeVisible();
    await screenshot("02-s1-status");
    }

    const review = page.getByRole("link", { name: "Open this run in Review" });
    await expect(review).toHaveAttribute("href", "/a/gaming/review?run=" + runId, { timeout: 20 * 60_000 });
    const result = await json<ReviewRun>(page, runs + "/" + runId + "/review");
    expect(result.state).toBe("COMPLETED");
    const clip = result.items.find(i => i.reviewable && i.preview.available);
    expect(clip).toBeTruthy();
    const path = "/api/accounts/gaming/content-items/" + clip!.id;
    await review.click();
    await expect(page).toHaveURL(/\/a\/gaming\/review\?run=/);
    await page.locator(".review-clips").getByRole("button").filter({ hasText: clip!.label }).click();
    await expect(page.getByLabel("First word", { exact: true })).toBeVisible();
    const clipUrl = page.url();
    const seed = await json<EditView>(page, path + "/edit");
    const firstWord = page.getByLabel("First word", { exact: true });
    const lastWord = page.getByLabel("Last word", { exact: true });
    const shorter = String(seed.range.last_word - 1);
    expect(seed.range.last_word - seed.range.first_word).toBeGreaterThan(3);
    await lastWord.selectOption(shorter);
    record.completed = { state: result.state, counts: result.counts, clipId: clip!.id, previewArtifactId: clip!.preview.artifact_id };
    await screenshot("03-review-edit");
    await saveEvidence();

    const second = await page.context().newPage();
    await setup(second);
    try {
      await second.goto(clipUrl);
      const later = String(seed.range.first_word + 1);
      await second.getByLabel("First word", { exact: true }).selectOption(later);
      const competing = mutation(second, path + "/edit/versions");
      await second.getByRole("button", { name: "Save new version", exact: true }).click();
      const committed = await competing;
      expect(committed.ok(), "other tab saved a competing version").toBeTruthy();
      const other = await committed.json();
      await expect(page.getByText("This clip changed elsewhere.", { exact: false })).toBeVisible({ timeout: 16_000 });
      await expect(lastWord).toHaveValue(shorter);
      await expect(page.getByRole("button", { name: "Save new version", exact: true })).toBeDisabled();
      await expect(page.getByRole("button", { name: "Render master", exact: true })).toBeDisabled();
      expect(await page.evaluate(key => JSON.parse(sessionStorage.getItem(key) ?? "{}").last,
        "aicf.review-draft:gaming:" + clip!.id)).toBe(Number(shorter));
      const refused = await page.request.post(path + "/edit/versions", {
        headers: { "X-Factory-Request": "1", "Idempotency-Key": "browser-stale-" + seed.item_version },
        data: { ...committed.request().postDataJSON(), last_word: Number(shorter), expected_item_version: seed.item_version },
      });
      expect(refused.status()).toBe(409);
      expect((await refused.json()).detail.code).toBe("STALE_VERSION");
      await screenshot("04-stale-draft-preserved");
      await page.getByRole("button", { name: "Discard draft & reload", exact: true }).click();
      await expect(firstWord).toHaveValue(later);
      await expect(lastWord).toHaveValue(String(seed.range.last_word));
      record.conflict = { status: 409, code: "STALE_VERSION", draftLastWord: Number(shorter), reloadedVersion: other.version.id };
    } finally {
      await second.close();
    }

    await lastWord.selectOption(shorter);
    const saved = mutation(page, path + "/edit/versions");
    await page.getByRole("button", { name: "Save new version", exact: true }).click();
    const savedResponse = await saved;
    expect(savedResponse.ok(), "current draft saved").toBeTruthy();
    const savedData = await savedResponse.json();
    const versionId = savedData.version.id as string;
    const beforeReplay = await json<History>(page, path + "/edit/versions");
    const versionReplay = await replay(page, savedResponse);
    expect(versionReplay.data).toMatchObject({ replayed: true, version: { id: versionId } });
    expect(await json<History>(page, path + "/edit/versions")).toEqual(beforeReplay);
    expect(beforeReplay.versions.find(v => v.is_current)?.range.last_word).toBe(Number(shorter));
    record.saved = { id: versionId, number: savedData.version.version_no, versions: beforeReplay.versions.length, replay: true };
    await screenshot("05-version-saved");
    await saveEvidence();

    const renderButton = page.getByRole("button", { name: "Render master", exact: true });
    await expect(renderButton).toBeEnabled();
    const render = mutation(page, path + "/approval-render");
    await renderButton.click();
    const renderResponse = await render;
    expect(renderResponse.ok(), "render requested").toBeTruthy();
    expect(renderResponse.request().postDataJSON()).toEqual({ edit_version_id: versionId });
    const renderInitial = await renderResponse.json();
    const renderReplay = await replay(page, renderResponse);
    expect(renderReplay.data.approval_render.edit_version_id).toBe(versionId);
    const renderJobs = (await json<{ jobs: { id: string; stage: string; pipeline_id: string }[] }>(page, jobs))
      .jobs.filter(j => j.pipeline_id === runId && j.stage === "s2.approval_render");
    expect(renderJobs).toHaveLength(1);

    const master = page.getByRole("button", { name: "Current master", exact: true });
    await expect(master).toBeEnabled({ timeout: 180_000 });
    const { approval_render: ready } = await json<{ approval_render: RenderStatus }>(page, path + "/approval-render");
    expect(ready).toMatchObject({ state: "READY", edit_version_id: versionId });
    expect(ready.artifact_id).toBeTruthy();
    const artifactPath = path + "/approval-renders/" + ready.artifact_id;
    const partial = await page.request.get(artifactPath, { headers: { Range: "bytes=0-1023" } });
    expect(partial.status()).toBe(206);
    expect(partial.headers().etag).toMatch(/^"[0-9a-f]{64}"$/);
    const approve = page.getByRole("button", { name: "Approve master", exact: true });
    await expect(approve).toBeDisabled();
    await master.click();
    const video = page.locator(".review-video video");
    await expect(video).toHaveAttribute("src", artifactPath);
    await expect(approve).toBeDisabled();
    await video.evaluate((element: HTMLVideoElement) => element.play());
    await expect(approve).toBeEnabled();
    await screenshot("06-current-master");
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.ended), { timeout: 120_000 }).toBe(true);
    record.master = { versionId, artifactId: ready.artifact_id, etag: partial.headers().etag, playedToEnd: true,
      initial: renderInitial.approval_render.state, replay: renderReplay.data.approval_render.state, jobId: renderJobs[0].id };
    await saveEvidence();

    const approval = mutation(page, path + "/review");
    await approve.click();
    const approved = await approval;
    expect(approved.ok(), "master approval").toBeTruthy();
    expect(approved.request().postDataJSON()).toMatchObject({
      decision: "APPROVED", edit_version_id: versionId, subject_artifact_id: ready.artifact_id,
    });
    const approvedData = await approved.json();
    expect(approvedData.item.review_state).toBe("APPROVED");
    const approvalReplay = await replay(page, approved);
    expect(approvalReplay.data.replayed).toBe(true);
    expect(approvalReplay.data.item.item_version).toBe(approvedData.item.item_version);
    const history = await json<History>(page, path + "/edit/versions");
    expect(history.versions.find(v => v.id === versionId)?.reviews.map(v => v.decision)).toEqual(["APPROVED"]);
    expect(await readJobs(page, runId, "s1.prepare")).toHaveLength(1);
    await expect(page.locator(".review-current-decision")).toContainText("Approved");
    record.approval = { itemVersion: approvedData.item.item_version, request: approved.request().postDataJSON(),
      projection: approvedData.item.review_state, replay: true, approvalRowsInHistory: 1 };
    await screenshot("07-approved");
    expect(outsideRequests).toEqual([]);
  } finally {
    await saveEvidence();
  }
});
