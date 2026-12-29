import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

// Synthetic DTO/media acceptance, not a real Factory pipeline or Narrator acceptance.
// Valid silent PCM supplies a deterministic media resource; no private video is used.
const media = Buffer.alloc(44 + 16000 * 2 * 10);
media.write("RIFF", 0); media.writeUInt32LE(media.length - 8, 4); media.write("WAVEfmt ", 8);
media.writeUInt32LE(16, 16); media.writeUInt16LE(1, 20); media.writeUInt16LE(1, 22);
media.writeUInt32LE(16000, 24); media.writeUInt32LE(32000, 28);
media.writeUInt16LE(2, 32); media.writeUInt16LE(16, 34);
media.write("data", 36); media.writeUInt32LE(media.length - 44, 40);
const f = reviewFixture();
const approve = (page: Page) => page.getByRole("button", { name: "Approve master", exact: true });
const hint = (page: Page) => page.locator(".review-approval-guidance");

for (const outcome of ["ru", "en", "replaced", "denied"]) {
  test("FIXTURE retry an exact master after a media failure · " + outcome, async ({ page }) => {
    const ru = outcome === "ru";
    await page.setViewportSize({ width: ru ? 320 : 1440, height: 900 });
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language: ru ? "ru" : "en" };
    const inbox = data["/api/accounts/gaming/review/inbox"] as { runs: { items: unknown[] }[] };
    const render = { state: "READY", artifact_id: "original", edit_version_id: f.edit.version!.id };
    inbox.runs[0]!.items[0] = { ...f.item, kind: "WHOLE_COMPOSITION", approval_render: render };
    const url = "/a/gaming/review?run=fixture-run&clip=" + f.item.id +
      "&exportEdit=" + f.edit.version!.id + "&exportMaster=original";
    const src = f.path + "/approval-renders/original";
    const writes: string[] = [], sources: string[] = [];
    let checking = false, checks = 0, release!: () => void;
    const gate = new Promise<void>(resolve => { release = resolve; });
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), ru ? "ru" : "en");
    await page.route("**/api/**", async route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (req.method() !== "GET") { writes.push(path); return route.abort(); }
      if (path === f.path + "/approval-render") {
        if (checking) {
          checks++;
          await gate;
          if (outcome === "denied") return route.fulfill({ status: 403, json: {} });
          if (outcome === "replaced") render.artifact_id = "other";
        }
        return route.fulfill({ json: { item_version: 1, approval_render: render } });
      }
      if (path.startsWith(f.path + "/approval-renders/")) {
        sources.push(path);
        return route.fulfill(sources.length === 1 ? { status: 503 } : { contentType: "audio/wav", body: media });
      }
      return route.fulfill(path in data ? { json: data[path] } : { status: 404 });
    });
    await page.goto(url);
    const player = page.locator(".review-video video");
    const retry = page.getByRole("button", { name: ru ? "Загрузить снова" : "Retry loading", exact: true });
    const decision = page.getByRole("button", { name: ru ? "Одобрить master" : "Approve master", exact: true });
    const download = page.locator(".review-player-panel a[download]");
    await expect(page.locator(".review-video__empty")).toBeVisible();
    await expect(download).toHaveCount(0);
    await expect(decision).toBeDisabled();
    await expect(retry).toBeVisible();
    checking = true;
    try {
      await retry.press("Enter");
      await expect.poll(() => checks).toBeGreaterThan(0);
      await retry.press("Enter");
      await expect(retry).toBeDisabled();
      expect(sources).toEqual([src]);
    } finally { release(); }
    if (outcome === "denied" || outcome === "replaced") {
      await expect(page.getByText(/selected edit or master is unavailable/)).toBeVisible();
      await expect(player).toHaveCount(0);
      await expect(download).toHaveCount(0);
      expect(sources).toEqual([src]);
    } else {
      await expect(player).toBeFocused();
      await expect(player).toHaveAttribute("src", src);
      await expect(download).toHaveAttribute("href", src);
      await expect(decision).toBeDisabled();
      await player.evaluate(v => (v as HTMLVideoElement).play());
      await expect(decision).toBeEnabled();
      await player.dispatchEvent("error");
      await expect(retry).toBeFocused();
      await expect(decision).toBeDisabled();
      await retry.press("Space");
      await expect(player).toBeFocused();
      await expect(decision).toBeDisabled();
      await expect.poll(() => sources).toEqual([src, src, src]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
    expect(new URL(page.url()).search).toBe(url.slice(url.indexOf("?")));
    expect(writes).toEqual([]);
  });
}

async function setup(page: Page, state = "READY", mismatch = false) {
  const data = fixtureResponses();
  let artifact = "fixture-master";
  let failRead = false;
  const writes: { path: string; body: unknown }[] = [];
  const unexpected: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== "http://127.0.0.1:4191" && url.origin !== new URL(test.info().project.use.baseURL!).origin) {
      unexpected.push("external"); return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (request.method() !== "GET") {
      writes.push({ path: url.pathname, body: request.postDataJSON() });
      return route.fulfill({ status: 409, json: { detail: { code: "STALE_VERSION", message: "FIXTURE stale version" } } });
    }
    if (url.pathname === f.path + "/approval-render") return route.fulfill({ status: failRead ? 503 : 200, json: failRead
      ? { detail: { message: "FIXTURE read failure" } }
      : { item_version: mismatch ? 2 : 1, approval_render: { state, edit_version_id: f.edit.version!.id, artifact_id: state === "READY" ? artifact : null } } });
    if (url.pathname.startsWith(f.path + "/approval-renders/")) return route.fulfill({ contentType: "audio/wav", body: media });
    if (url.pathname in data) return route.fulfill({ json: data[url.pathname] });
    unexpected.push(request.method() + " " + url.pathname); return route.fulfill({ status: 418 });
  });
  await page.clock.install();
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
  // The browser clock may run ahead of the runner while virtual timers execute.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  return { writes, unexpected, errors, data, replaceMaster() { artifact = "replacement-master"; }, failRead() { failRead = true; } };
}

test("FIXTURE explains the next step next to Approve", async ({ page }, info) => {
  const audit = await setup(page);
  await page.screenshot({ path: info.outputPath("approval-before-or-after.png"), fullPage: true });
  await expect(hint(page)).toContainText("Select Current master");
  await expect(approve(page)).toBeDisabled();
  await expect(approve(page)).toHaveAccessibleDescription(/Select Current master/);
  await expect(hint(page)).toContainText("Saved version: v1");
  await expect(hint(page)).toContainText("Viewing: S1 preview");
  expect(audit.writes).toEqual([]); expect(audit.unexpected).toEqual([]); expect(audit.errors).toEqual([]);
});

for (const [state, expected] of [
  ["NOT_STARTED", "Render master"], ["QUEUED", "Wait"], ["RUNNING", "Wait"], ["RETRYING", "Wait"],
  ["FAILED", "diagnostic"], ["CANCELLED", "diagnostic"], ["UNAVAILABLE", "diagnostic"],
] as const) test("FIXTURE explains render " + state, async ({ page }) => {
  const audit = await setup(page, state);
  await expect(hint(page)).toContainText(expected);
  await expect(approve(page)).toBeDisabled();
  await page.clock.runFor(6500);
  expect(audit.writes).toEqual([]); expect(audit.unexpected).toEqual([]);
});

test("FIXTURE never claims a mismatched READY artifact can be viewed or approved", async ({ page }) => {
  const audit = await setup(page, "READY", true);
  await expect(hint(page)).toContainText("cannot be confirmed");
  await expect(approve(page)).toBeDisabled();
  await expect(page.getByRole("button", { name: "Current master", exact: true })).toBeDisabled();
  expect(audit.writes).toEqual([]);
});

test("FIXTURE preserves draft and focus, prioritizes invalid range and conflict, no automatic writes", async ({ page }) => {
  const audit = await setup(page);
  const first = page.getByLabel("First word", { exact: true });
  await first.focus(); await first.selectOption("1");
  await expect(hint(page)).toContainText("Save new version");
  await expect(first).toBeFocused();
  await first.selectOption("12");
  await expect(hint(page)).toContainText("Adjust the first and last words");
  await first.selectOption("1");
  await page.getByRole("button", { name: "Save new version", exact: true }).click();
  await expect(hint(page)).toContainText("draft is preserved");
  await expect(page.locator(".review-alert--error")).toBeFocused();
  await expect(first).toHaveValue("1");
  await page.clock.runFor(6500);
  expect(audit.writes).toHaveLength(1);
  expect(audit.writes[0]!.path).toBe(f.path + "/edit/versions");
  await expect(hint(page)).not.toHaveAttribute("role", "alert");
  expect(audit.errors).toEqual([]);
});

test("FIXTURE playback identity remains exact; read/media errors and replacement stay blocked", async ({ page }) => {
  const audit = await setup(page);
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  // Actual playback of the in-memory silent fixture exercises the existing onPlaying gate.
  await expect(hint(page)).toContainText("Play the selected master");
  await page.locator("video").evaluate(video => (video as HTMLVideoElement).play());
  await expect(approve(page)).toBeEnabled();
  await expect(hint(page)).toContainText("ready for your decision");
  await expect(hint(page)).toContainText("Viewing: Current master · v1");
  await expect(page.locator(".review-render-status")).toHaveText("Master render complete.");
  await expect(page.locator(".review-player-hint")).toHaveText("Master of the current saved version.");
  const download = page.getByRole("link", { name: /Download master/ });
  await expect(download).toBeVisible();
  await page.getByRole("button", { name: "S1 preview", exact: true }).click();
  await expect(approve(page)).toBeDisabled();
  await expect(hint(page)).toContainText("Select Current master");
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await page.locator("video").dispatchEvent("error");
  await expect(hint(page)).toContainText("could not be loaded");
  await expect(download).toHaveCount(0);
  await expect(page.locator(".review-player-hint")).toHaveCount(0);
  await expect(approve(page)).toBeDisabled();
  audit.replaceMaster(); await page.clock.runFor(2200);
  await expect(hint(page)).toContainText("Select Current master");
  await expect(hint(page)).toContainText("No current master selected");
  await expect(page.locator(".review-player-hint")).toHaveCount(0);
  audit.failRead();
  const failed = page.waitForResponse(response => new URL(response.url()).pathname === f.path + "/approval-render" && response.status() === 503);
  await page.clock.runFor(4500);
  await (await failed).finished();
  // Let React Query publish the completed failed response under the paused clock.
  await page.clock.runFor(100);
  await expect(hint(page)).toContainText("Try again");
  await expect(approve(page)).toBeDisabled();
  expect(audit.writes).toEqual([]); expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
});

test("FIXTURE explicit approval submits only the selected version and artifact once", async ({ page }) => {
  const audit = await setup(page);
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(hint(page)).toContainText("Play the selected master");
  await page.locator("video").evaluate(video => (video as HTMLVideoElement).play());
  await expect(approve(page)).toBeEnabled();
  await approve(page).click();
  await expect(hint(page)).toContainText("draft is preserved");
  await expect(approve(page)).toBeDisabled();
  await page.clock.runFor(6500);
  expect(audit.writes).toEqual([{ path: f.path + "/review", body: {
    decision: "APPROVED", expected_item_version: 1, edit_version_id: f.edit.version!.id,
    subject_artifact_id: "fixture-master",
  } }]);
  expect(audit.errors).toEqual([]); expect(audit.unexpected).toEqual([]);
});

test("FIXTURE an existing decision does not invite repeat approval", async ({ page }) => {
  const audit = await setup(page);
  const inbox = audit.data["/api/accounts/gaming/review/inbox"] as { runs: { items: typeof f.item[] }[] };
  inbox.runs[0]!.items[0]!.review_state = "APPROVED";
  await page.clock.runFor(3500);
  await expect(hint(page)).toContainText("already has an approval");
  await expect(approve(page)).toBeDisabled();
  expect(audit.writes).toEqual([]);
});

for (const width of [1280, 820, 390, 360]) test("FIXTURE guidance layout and keyboard at " + width, async ({ page }, info) => {
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const audit = await setup(page);
  await expect(hint(page)).toBeVisible();
  await expect(approve(page)).toBeDisabled();
  const save = page.getByRole("button", { name: "Render master", exact: true });
  // Disabled actions retain native semantics; the visible explanation is separately readable.
  await page.getByRole("button", { name: "Reject clip", exact: true }).focus();
  await page.keyboard.press("Tab");
  await expect(approve(page)).not.toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await hint(page).evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0);
  await page.screenshot({ path: info.outputPath(`approval-${width}.png`), fullPage: true });
  await expect(save).toBeDisabled();
  expect(audit.writes).toEqual([]); expect(audit.errors).toEqual([]);
});

test("FIXTURE local offer comparison expires and never authorizes or sends terms", async ({ page }) => {
  const audit = await setup(page);
  const panel = page.locator(".review-offer");
  const download = page.getByRole("button", { name: "Download JSON report" });
  const calls: unknown[] = [];
  let rights = 1;
  await page.route("**/offer-check", route => {
    calls.push(route.request().postDataJSON());
    return route.fulfill({ json: { scope: "LOCAL_REVIEW", checked_at: "2026-01-01T10:00:00Z", binding: {
      account_id: "fixture-account", content_item_id: f.item.id, item_version: 1, edit_version_id: f.edit.version!.id,
      source_artifact_id: "fixture-source", source_sha256: "1".repeat(64), edit_payload_sha256: "2".repeat(64),
      artifact_id: "fixture-master", sha256: "3".repeat(64), rights_class: "OWN", rights_version: rights,
      origin: { method: "CLIP" },
    } } });
  });
  await expect(panel).toHaveCount(0);
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await panel.locator("summary").click();
  await panel.getByRole("button", { name: "Check master and rights" }).click();
  await expect(panel).toContainText("3".repeat(64));
  const link = "https://shop.example.org/x?value=A%20B";
  const expiry = await page.evaluate(() => {
    const d = new Date(Date.now() + 120000);
    return new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  });
  for (const [label, value] of [
    ["Program or sponsor", "Demo"], ["Channel and placement", "Video"], ["Issued offer ID", "024"],
    ["Brief offer ID", "024"], ["Document and evidence for claims", "specimen-99"],
    ["Earliest expiry of rights or offer, local time", expiry], ["Issued link", link],
    ["Link in proposed copy", link.replace("%20", "+")],
  ]) await panel.getByLabel(label).fill(value);
  const attest = async () => { for (const box of await panel.getByRole("checkbox").all()) await box.check(); };
  const compare = panel.getByRole("button", { name: "Compare offer and link" });
  await attest();
  await compare.click();
  await expect(panel).toContainText("The links differ");
  await expect(download).toHaveCount(0);
  expect(calls).toHaveLength(1);
  await panel.getByLabel("Link in proposed copy").fill(link);
  await expect(panel.getByRole("checkbox").first()).not.toBeChecked();
  await attest();
  await compare.click();
  await expect(download).toBeVisible();
  await expect(approve(page)).toBeDisabled();
  await page.clock.fastForward(125000);
  await expect(download).toHaveCount(0);
  await expect(panel).toContainText("earliest valid expiry");
  await panel.getByLabel("Earliest expiry").fill("2099-01-01T00:00");
  await attest();
  rights++;
  await compare.click();
  await expect(panel).toContainText("Reopen this result");
  await expect(download).toHaveCount(0);
  expect(calls).toEqual(Array(3).fill({ edit_version_id: f.edit.version!.id, artifact_id: "fixture-master", expected_item_version: 1 }));
  expect(audit.writes).toEqual([]); expect(audit.unexpected).toEqual([]); expect(audit.errors).toEqual([]);
});
