import { expect, test, type APIResponse } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { useLanguage } from "../e2e/lang";

const wav = process.env.AVATAR_ACCEPTANCE_WAV;
const speechText = process.env.AVATAR_ACCEPTANCE_TEXT;
const voice = process.env.AVATAR_ACCEPTANCE_VOICE ?? "espeak-en-us/1";
const evidence = process.env.AVATAR_ACCEPTANCE_EVIDENCE;
const account = "/api/accounts/gaming";
const avatar = account + "/avatar";
const social = account + "/social";
const headers = { "X-Factory-Request": "1" };

async function json(response: APIResponse) {
  expect(response.ok(), (await response.text()).slice(0, 900)).toBe(true);
  return response.json();
}

test("actual 15-second Mark take through OpenEdit, exact approval and local social simulation", async ({ page, baseURL }) => {
  test.skip((!wav && !speechText) || !evidence, "Requires authorised speech and an isolated Factory with real Mark/OpenEdit workers.");
  test.setTimeout(9 * 60_000);
  const origin = new URL(baseURL!).origin;
  expect(new URL(origin).hostname).toBe("127.0.0.1");
  const outside: string[] = [];
  await page.context().route("**/*", route => {
    const target = new URL(route.request().url());
    if (target.origin === origin) return route.continue();
    outside.push(target.origin);
    return route.abort();
  });
  const record: Record<string, unknown> = {};
  async function save() {
    await writeFile(join(evidence!, "avatar-browser.json"), JSON.stringify(record, null, 2));
  }
  await useLanguage(page, "en");
  await page.setViewportSize({ width: 1280, height: 900 });
  const tavi = process.env.AVATAR_ACCEPTANCE_RIG === "tavi/1";
  const label = tavi ? "Tavi" : "Mira";
  let character: string;
  if (tavi) {
    await page.goto("/a/gaming/creative-library");
    await page.getByRole("navigation", { name: "Library sections" }).getByRole("button", { name: "Characters" }).click();
    await page.getByLabel("Character name").fill("Tavi acceptance");
    await page.getByLabel("Local avatar rig").selectOption("tavi/1");
    if (speechText) await page.getByLabel("Local voice").selectOption(voice, { timeout: 10_000 });
    await page.getByText("Eyes and eyelids", { exact: true }).click();
    await page.getByLabel("Iris pattern").fill("Amber lenses, narrow vertical pupils");
    const saveBible = page.waitForResponse(r => r.url().includes("/creative-library/characters/") && r.request().method() === "PUT");
    await page.getByRole("button", { name: "Save character version" }).click();
    const saved = await saveBible;
    expect(saved.ok(), await saved.text()).toBe(true);
    character = new URL(saved.url()).pathname.split("/").at(-1)!;
    await expect(page.getByText("v1 · Identity Locked")).toBeVisible();
    record.character = { id: character, version: 1, rig: "tavi/1", traits: saved.request().postDataJSON().traits };
  } else {
    character = randomUUID();
    await json(await page.request.put(account + "/creative-library/characters/" + character + "?expected=0", {
      headers, data: { name: "Mira acceptance", person: "fictional", traits: { iris_pattern: "green" },
        ...(speechText ? { avatar_voice: voice } : {}) },
    }));
  }
  try {
    await page.goto("/a/gaming/content");
    await page.getByRole("link", { name: "Avatar Studio", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Avatar Studio", exact: true })).toBeVisible();
    await page.getByRole("combobox", { name: "Character", exact: true }).selectOption(character);
    if (speechText) {
      await page.getByLabel("Speech source").selectOption("text");
      await page.getByLabel("Speech text").fill(speechText);
      const prepared = page.waitForResponse(r => r.url().endsWith(avatar + "/speech"));
      await page.getByRole("button", { name: "Generate WAV" }).click();
      const response = await prepared;
      expect(response.status(), await response.text()).toBe(200);
      expect(response.headers()["content-type"]).toBe("audio/wav");
      const audio = await response.body();
      const sha256 = createHash("sha256").update(audio).digest("hex");
      await writeFile(join(evidence!, "speech.wav"), audio);
      record.speech = { voice, sha256, bytes: audio.length };
      await expect(page.getByRole("link", { name: "Download WAV" })).toBeVisible();
    } else {
      await page.getByLabel("Speech recording").setInputFiles(wav!);
    }
    await page.getByRole("textbox", { name: "Basis for use" }).fill("Owner-authorised original synthetic Factory test speech");
    const generate = page.getByRole("button", { name: "Generate video" });
    await expect(generate).toBeDisabled();
    await page.getByRole("checkbox", { name: /I have permission/ }).check();
    await expect(generate).toBeEnabled();
    await page.screenshot({ path: join(evidence!, "avatar-input-en-1280.png"), fullPage: true });

    const generated = page.waitForResponse(r => r.url().endsWith(avatar + "/jobs") && r.request().method() === "POST");
    await generate.click();
    const enqueue = await generated;
    expect(enqueue.status(), await enqueue.text()).toBe(202);
    if (speechText) expect(enqueue.request().postDataJSON().audio_sha256).toBe((record.speech as { sha256: string }).sha256);
    const start = await enqueue.json();
    const job = avatar + "/jobs/" + start.job_id;
    const duplicate = await json(await page.request.post(avatar + "/jobs", { headers, data: enqueue.request().postDataJSON() }));
    expect(duplicate).toEqual({ job_id: start.job_id, replayed: true });
    record.generation = { job: start.job_id, duplicate };
    await save();
    await expect(page.getByRole("status").filter({ hasText: "Video ready" })).toBeVisible({ timeout: 175_000 });
    const data = await json(await page.request.get(avatar));
    const take = data.jobs.find((entry: { id: string }) => entry.id === start.job_id);
    expect(take).toMatchObject({ state: "COMPLETED", seconds: 15, profile: "standard", metrics: { cuda_heavy: true, output_frames: 450 } });
    if (tavi) {
      expect(take.metrics).toMatchObject({ rig: "tavi/1", rig_sha256: expect.stringMatching(/^[a-f0-9]{64}$/),
        map_sha256: expect.stringMatching(/^[a-f0-9]{64}$/) });
    }
    const source = await page.request.get(job + "/video", { headers: { Range: "bytes=0-1023" } });
    expect(source.status()).toBe(206);
    expect(source.headers().etag).toBe('"' + take.sha256 + '"');
    expect((await page.request.get(job.replace("/gaming/", "/food/") + "/video")).status()).toBe(404);
    record.generation = { take, duplicate };
    const sourceBytes = await (await page.request.get(job + "/video")).body();
    expect(createHash("sha256").update(sourceBytes).digest("hex")).toBe(take.sha256);
    await writeFile(join(evidence!, label.toLowerCase() + "-avatar-source.mp4"), sourceBytes);
    await page.screenshot({ path: join(evidence!, "avatar-generated-en-1280.png"), fullPage: true });
    await save();

    const send = page.waitForResponse(r => r.url().endsWith(job + "/review") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Send to OpenEdit and Review" }).click();
    const handed = await send;
    expect(handed.ok(), await handed.text()).toBe(true);
    const link = await handed.json();
    expect(await json(await page.request.post(job + "/review", { headers, data: { sha256: take.sha256 } })))
      .toMatchObject({ run_id: link.run_id, item_id: link.item_id, replayed: true });
    const review = account + "/content-items/" + link.item_id;
    await page.getByRole("link", { name: "Open video in Review" }).click();
    await expect(page).toHaveURL(new RegExp("/a/gaming/review\\?run=" + link.run_id + "&clip=" + link.item_id));
    const render = page.getByRole("button", { name: "Render master", exact: true });
    const admit = page.waitForResponse(r => r.url().endsWith(review + "/approval-render") && r.request().method() === "POST");
    await render.click();
    const admitted = await admit;
    expect(admitted.ok(), await admitted.text()).toBe(true);
    const request = await admitted.json();
    record.openedit = { link, request };
    await save();
    const master = page.getByRole("button", { name: "Current master", exact: true });
    await expect(master).toBeEnabled({ timeout: 300_000 });
    const { approval_render: ready } = await json(await page.request.get(review + "/approval-render"));
    expect(ready).toMatchObject({ state: "READY", edit_version_id: link.edit_version_id });
    const mediaPath = review + "/approval-renders/" + ready.artifact_id;
    const media = await page.request.get(mediaPath);
    expect(media.ok()).toBe(true);
    const bytes = await media.body();
    const hash = createHash("sha256").update(bytes).digest("hex");
    expect(media.headers().etag).toBe('"' + hash + '"');
    expect(hash).not.toBe(take.sha256);
    await writeFile(join(evidence!, label.toLowerCase() + "-avatar-master-15s.mp4"), bytes);
    const approve = page.getByRole("button", { name: "Approve master", exact: true });
    await expect(approve).toBeDisabled();
    await master.click();
    const video = page.locator(".review-video video");
    await expect(video).toHaveAttribute("src", mediaPath);
    await expect(approve).toBeDisabled();
    await video.evaluate((element: HTMLVideoElement) => element.play());
    await expect(approve).toBeEnabled();
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.duration)).toBeCloseTo(15, 2);
    await expect.poll(() => video.evaluate((element: HTMLVideoElement) => element.ended), { timeout: 25_000 }).toBe(true);
    const approval = page.waitForResponse(r => r.url().endsWith(review + "/review") && r.request().method() === "POST");
    await approve.click();
    const decision = await approval;
    expect(decision.ok(), await decision.text()).toBe(true);
    expect(decision.request().postDataJSON()).toMatchObject({ decision: "APPROVED",
      edit_version_id: ready.edit_version_id, subject_artifact_id: ready.artifact_id });
    expect((await decision.json()).item.review_state).toBe("APPROVED");
    record.openedit = { link, ready, sha256: hash, playedToEnd: true, decision: decision.request().postDataJSON() };
    await page.screenshot({ path: join(evidence!, "avatar-approved-en-1280.png"), fullPage: true });
    await save();

    const hub = await json(await page.request.get(social));
    const choice = hub.masters.find((entry: { artifact_id: string }) => entry.artifact_id === ready.artifact_id);
    expect(choice).toMatchObject({ item_id: link.item_id, edit_id: link.edit_version_id, sha256: hash, duration_us: 15_000_000 });
    const provider = hub.providers.find((entry: { platform: string }) => entry.platform === "X");
    const connection = await json(await page.request.put(social + "/connections", { headers, data: {
      platform: "X", external_id: "302604", label: "Avatar offline destination", scopes: provider.required_scopes,
    } }));
    await page.goto("/a/gaming/social");
    await page.getByLabel("Approved master").selectOption(ready.artifact_id);
    await page.getByRole("checkbox", { name: "X · Avatar offline destination" }).check();
    await page.getByLabel("Post text · Avatar offline destination").fill("Synthetic " + label + " mock acceptance");
    const parts = new Intl.DateTimeFormat("sv-SE", { timeZone: hub.timezone, year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date()).replace(" ", "T");
    await page.locator("#social-time").fill(parts);
    const plan = page.waitForResponse(r => r.url().endsWith(social + "/plans") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Schedule local simulation" }).click();
    const result = await plan;
    expect(result.ok(), await result.text()).toBe(true);
    const scheduled = await result.json();
    expect(scheduled.jobs).toHaveLength(1);
    expect(result.request().postDataJSON()).toMatchObject({ targets: [{ connection_id: connection.id }],
      master: { edit_id: link.edit_version_id, artifact_id: ready.artifact_id, sha256: hash } });
    expect(await json(await page.request.post(social + "/plans", { headers, data: result.request().postDataJSON() }))).toEqual(scheduled);
    const simulated = await json(await page.request.post(social + "/jobs/" + scheduled.jobs[0] + "/simulate", { headers, data: {} }));
    expect(simulated.state).toBe("COMPLETED");
    record.social = { scheduled, simulated, binding: result.request().postDataJSON().master };
    expect(outside).toEqual([]);
  } finally {
    record.outsideRequests = outside;
    await save();
  }
});
