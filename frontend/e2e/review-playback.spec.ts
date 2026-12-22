import { expect, test } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

function pcmFixture() {
  const media = Buffer.alloc(44 + 16000);
  media.write("RIFF"); media.writeUInt32LE(media.length - 8, 4); media.write("WAVEfmt ", 8);
  media.writeUInt32LE(16, 16); media.writeUInt16LE(1, 20); media.writeUInt16LE(1, 22);
  media.writeUInt32LE(8000, 24); media.writeUInt32LE(16000, 28);
  media.writeUInt16LE(2, 32); media.writeUInt16LE(16, 34);
  media.write("data", 36); media.writeUInt32LE(media.length - 44, 40);
  return media;
}

// Deterministic browser counter fixture. Does not measure decoder performance.
test("FIXTURE a master can be rechecked after presentation losses without changing Review", async ({ page }) => {
  const f = reviewFixture(), data = fixtureResponses(), writes: string[] = [];
  // Valid silent PCM for a stable media node. Only the presentation counter/events are simulated.
  const media = pcmFixture();
  let artifact = "exact";
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(req.method());
    if (path === f.path + "/approval-render") {
      return route.fulfill({ json: { item_version: 1, approval_render: {
        state: "READY", edit_version_id: f.edit.version!.id, artifact_id: artifact,
      } } });
    }
    if (path.startsWith(f.path + "/approval-renders/")) return route.fulfill({ contentType: "audio/wav", body: media });
    if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  const select = page.getByRole("button", { name: "Current master", exact: true });
  const replay = page.getByRole("button", { name: "Replay from start at 0.5×" });
  await select.click();
  const player = page.locator(".review-video video");
  await player.evaluate((v: HTMLVideoElement) => {
    let count = 10;
    Object.defineProperties(v, {
      paused: { get: () => false }, ended: { get: () => true },
      getVideoPlaybackQuality: { configurable: true, value: () => ({ droppedVideoFrames: count }) },
      play: { configurable: true, value: async () => { v.dispatchEvent(new Event("play")); } },
    });
    v.addEventListener("test-drop", () => { count += 3; });
  });
  const emit = async (...events: string[]) => player.evaluate((v, events) => {
    for (const name of events) v.dispatchEvent(new Event(name));
  }, events);
  await emit("play", "test-drop", "seeked", "ended");
  await expect(replay).toHaveCount(0);
  await emit("play", "test-drop", "ended");
  await expect(page.getByText(/browser dropped 3 frames/)).toBeVisible();
  await expect(player).toHaveJSProperty("playbackRate", 1);
  await replay.click();
  await expect(player).toHaveJSProperty("playbackRate", 0.5);
  await expect(player).toHaveAttribute("src", f.path + "/approval-renders/exact");
  await emit("ended");
  await expect(player).toHaveJSProperty("playbackRate", 1);
  await expect(replay).toHaveCount(0);
  await emit("play", "test-drop", "ended");
  await replay.click();
  await page.getByRole("button", { name: "Restore previous speed" }).click();
  await expect(player).toHaveJSProperty("playbackRate", 1);
  await emit("play", "test-drop", "ended");
  await player.evaluate(v => Object.defineProperty(v, "play", { value: async () => { throw Error("blocked"); } }));
  await replay.click();
  await expect(page.getByText("Replay using the player controls.")).toBeVisible();
  await expect(player).toHaveJSProperty("playbackRate", 1);
  await player.evaluate(v => Object.defineProperty(v, "getVideoPlaybackQuality", { value: undefined }));
  await emit("play", "ended");
  await expect(replay).toHaveCount(0);
  await player.evaluate(v => {
    let count = 0;
    Object.defineProperty(v, "getVideoPlaybackQuality", { value: () => ({ droppedVideoFrames: count++ }) });
  });
  await emit("play", "ended");
  await expect(replay).toBeVisible();
  artifact = "replacement";
  await expect(replay).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve master", exact: true })).toBeDisabled();
  await select.click();
  await expect(replay).toHaveCount(0);
  expect(writes).toEqual([]);
});

test("FIXTURE silent inspection keeps the original download and requires original playback", async ({ page }) => {
  const f = reviewFixture(), data = fixtureResponses(), writes: string[] = [];
  const original = f.path + "/approval-renders/exact";
  const media = pcmFixture();
  let fail = false, calls = 0;
  let delay: Promise<void> | undefined;
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(req.method());
    if (path === f.path + "/approval-render") {
      return route.fulfill({ json: { item_version: 1, approval_render: {
        state: "READY", edit_version_id: f.edit.version!.id, artifact_id: "exact",
      } } });
    }
    if (path === original + "/silent-preview") {
      calls++;
      await delay;
      if (fail) return route.fulfill({ status: 422 });
    }
    if (path.startsWith(original)) {
      // A seekable media response, matching the desktop HTTP reader.
      const start = /^bytes=(\d+)-/.exec(req.headers().range ?? "");
      const from = Number(start?.[1] ?? 0);
      return route.fulfill({ contentType: "audio/wav", body: media.subarray(from), status: start ? 206 : 200,
        headers: { "Accept-Ranges": "bytes", ...(start ? { "Content-Range": `bytes ${from}-${media.length - 1}/${media.length}` } : {}) } });
    }
    if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  const enter = page.getByRole("button", { name: "Smooth silent preview" });
  const approve = page.getByRole("button", { name: "Approve master", exact: true });
  const player = page.locator(".review-video video");
  await expect(enter).toHaveCount(0);
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(player).toHaveJSProperty("duration", 1);
  expect(calls).toBe(0);
  await player.evaluate((v: HTMLVideoElement) => {
    v.currentTime = 0.4; v.volume = 0.23; v.dispatchEvent(new Event("playing"));
  });
  await expect(player).toHaveJSProperty("currentTime", 0.4);
  await expect(approve).toBeEnabled();
  await enter.click();
  await expect(player).toHaveAttribute("src", original + "/silent-preview");
  await expect(player).toHaveJSProperty("muted", true);
  await expect(player).toHaveJSProperty("currentTime", 0.4);
  await player.evaluate((v: HTMLVideoElement) => { v.currentTime = 0.7; v.dispatchEvent(new Event("playing")); });
  await expect(approve).toBeDisabled();
  await expect(page.locator("a[download^=master]")).toHaveAttribute("href", original);
  await page.getByRole("button", { name: "Return to master" }).click();
  await expect(player).toHaveJSProperty("currentTime", 0.7);
  await expect(player).toHaveJSProperty("volume", 0.23);
  await expect(player).toHaveJSProperty("muted", false);
  await expect(player).toHaveJSProperty("paused", true);
  await expect(approve).toBeDisabled();
  // Return before the silent response has even sent metadata.
  let release!: () => void;
  delay = new Promise<void>(resolve => { release = resolve; });
  await enter.click();
  await page.getByRole("button", { name: "Return to master" }).click();
  release();
  await expect(player).toHaveAttribute("src", original);
  await expect(player).toHaveJSProperty("currentTime", 0.7);
  await expect(approve).toBeDisabled();
  fail = true;
  await enter.click();
  await expect(page.getByText(/Silent preview unavailable/)).toBeVisible();
  await expect(player).toHaveAttribute("src", original);
  await expect(player).toHaveJSProperty("currentTime", 0.7);
  await expect(approve).toBeDisabled();
  expect(writes).toEqual([]);
});
