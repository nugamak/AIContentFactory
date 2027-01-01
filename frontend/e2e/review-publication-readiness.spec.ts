import { readFile } from "node:fs/promises";
import { expect, test, type Page, type Route } from "@playwright/test";
import type { ReviewRun } from "../src/review/types";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

async function setup(page: Page, respond: (route: Route) => Promise<void>, language = "en",
                     prepare?: (route: Route, path: string) => Promise<void>) {
  const data = fixtureResponses();
  const f = reviewFixture();
  const run = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0];
  const item = run.items[0];
  data[f.path + "/edit"] = { ...f.edit, source: { id: "source-A", name: "demo.mp4" } };
  const editId = f.edit.version!.id;
  item.review_state = "APPROVED";
  item.decision = { decision: "APPROVED", edit_version_id: editId, subject_artifact_id: "master-A", decided_at: "2026-11-01T00:00:00Z", reason_code: null, note: null };
  run.counts.new--; run.counts.approved++;
  const render = { state: "READY" as const, edit_version_id: editId, artifact_id: "master-A" };
  item.approval_render = render;
  data[f.path + "/approval-render"] = { approval_render: render, item_version: 1 };
  data["/api/ui/preferences"] = { language };
  const posts: { path: string; body: unknown; guard: string | undefined }[] = [];
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  await page.route(url => url.pathname.startsWith("/api/"), async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() === "POST") {
      posts.push({ path, body: req.postDataJSON(), guard: req.headers()["x-factory-request"] });
      if (path === f.path + "/publication-readiness") return respond(route);
    }
    if (prepare && (path.endsWith("/youtube-channels") || path.includes("/publication-preparations/") || path.endsWith("/x-preparation") || path.endsWith("/operator-window"))) {
      return prepare(route, path);
    }
    if (path.includes("/approval-renders/")) return route.fulfill({ status: 204 });
    return path in data ? route.fulfill({ json: data[path] }) : route.fulfill({ status: 404 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + item.id);
  const ru = language === "ru";
  const check = page.getByRole("button", { name: ru ? "Проверить готовность к публикации" : "Check publication readiness" });
  const selectMaster = page.getByRole("button", { name: ru ? "Текущий master" : "Current master", exact: true });
  await expect(selectMaster).toBeEnabled();
  await expect(check).toHaveCount(0);
  await selectMaster.click();
  return { check, render, posts, f };
}

for (const language of ["ru", "en"]) {
  test("FIXTURE explicit readiness verifies only the selected master by keyboard (" + language + ")", async ({ page }) => {
    const f = reviewFixture();
    let respond!: (value: void) => void;
    const gate = new Promise<void>(resolve => { respond = resolve; });
    const { check, posts } = await setup(page, async route => {
      await gate;
      await route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "master-A", ...binding } });
    }, language);
    await check.focus();
    await page.keyboard.press("Enter");
    await expect(check).toBeDisabled();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Space");
    await expect.poll(() => posts.length).toBe(1);
    respond();
    await expect(page.getByRole("status").filter({ hasText: language === "ru" ? "На момент проверки" : "At the time of this check" })).toBeVisible();
    await expect(check).toBeFocused();
    expect(posts).toEqual([{ path: f.path + "/publication-readiness", body: { edit_version_id: f.edit.version!.id, artifact_id: "master-A" }, guard: "1" }]);
  });
}

test("FIXTURE rights failure, wrong master and connection failure never grant readiness", async ({ page }) => {
  const f = reviewFixture();
  let attempt = 0;
  const { check, posts } = await setup(page, async route => {
    switch (++attempt) {
      case 1: return route.fulfill({ status: 409, json: { detail: { code: "RIGHTS_UNKNOWN", message: "fixture" } } });
      case 2: return route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "other", ...binding } });
      default: return route.abort("failed");
    }
  });
  for (const message of ["Source rights could not be confirmed", "Could not check publication readiness", "Could not check publication readiness"]) {
    await check.click();
    await expect(check).toBeEnabled();
    await expect(page.getByRole("status").filter({ hasText: message })).toBeVisible();
  }
  expect(posts).toHaveLength(3);
  await expect(page.getByText("At the time of this check", { exact: false })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Discard draft & reload" })).toHaveCount(0);
});

test("FIXTURE a late readiness reply cannot follow a replacement master", async ({ page }) => {
  const f = reviewFixture();
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const { check, render, posts } = await setup(page, async route => {
    await gate;
    await route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "master-A", ...binding } });
  });
  await check.click();
  await expect.poll(() => posts.length).toBe(1);
  render.artifact_id = "master-B";
  await expect(check).toHaveCount(0);
  release();
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(page.locator(".review-approval-guidance")).toContainText("previous master");
  await expect(check).toHaveCount(0);
  await expect(page.getByText("At the time of this check", { exact: false })).toHaveCount(0);
  expect(posts).toHaveLength(1);
});

const channel = { id: "connection-A", channel_id: "UC" + "a".repeat(22), selected: true };
const sha256 = "c".repeat(64);
const binding = { decision_id: "decision-A", rights_version: 3, rights_class: "LICENSED", source_artifact_id: "source-A", sha256 };

for (const language of ["ru", "en"]) {
  test("FIXTURE exact approved clip enters the native X queue only on request (" + language + ")", async ({ page }) => {
    const f = reviewFixture();
    const ru = language === "ru";
    const ready = { ...binding, rights_class: "OWN", ready: true, content_item_id: f.item.id,
      edit_version_id: f.edit.version!.id, artifact_id: "master-A" };
    const { check, posts } = await setup(page, route => route.fulfill({ json: ready }), language, async (route, path) => {
      if (path.endsWith("/youtube-channels")) return route.fulfill({ json: { channels: [] } });
      if (path.endsWith("/operator-window")) return route.fulfill({json:{job_id:"01J00000000000000000000011",
        manifest_sha256:"d".repeat(64),window_requested:true}});
      return route.fulfill({ json: { ...ready, user_id: "123", text: "Original", job_id: "01J00000000000000000000011", manifest_sha256: "d".repeat(64), operator_window_available:true } });
    });
    await check.click();
    await page.getByText(ru ? "Подготовить публикацию в X" : "Prepare an X post", { exact: true }).click();
    const reserve = page.getByRole("button", { name: ru ? "Подготовить задание X" : "Reserve X job" });
    await expect(reserve).toBeDisabled();
    await page.getByLabel(ru ? "Числовой ID получателя в X" : "Destination X user ID").fill("123");
    await page.getByLabel(ru ? /Текст публикации/ : /Post text/).fill("Original");
    await reserve.dblclick();
    await expect(page.getByRole("link", { name: ru ? "Открыть очередь аккаунта" : "Open account queue" })).toHaveAttribute("href", "/queue?account=gaming");
    await expect(reserve).toBeDisabled();
    expect(posts.filter(p => p.path.endsWith("/x-preparation"))).toEqual([{path:f.path + "/x-preparation", guard:"1",
      body:{edit_version_id:ready.edit_version_id,artifact_id:ready.artifact_id,rights_version:3,sha256,decision_id:binding.decision_id,user_id:"123",text:"Original"}}]);
    expect(posts.filter(p => p.path.endsWith("/operator-window"))).toHaveLength(0);
    await page.getByRole("button",{name:ru ? "Открыть окно подтверждения X в Windows" : "Open Windows X confirmation window"}).click();
    await expect(page.getByText(ru ? /Продолжите в отдельном окне Windows/ : /Continue in the Windows window/)).toBeVisible();
    expect(posts.filter(p => p.path.endsWith("/operator-window"))).toEqual([{path:f.path +
      "/x-preparation/01J00000000000000000000011/operator-window",guard:"1",body:{manifest_sha256:"d".repeat(64)}}]);
  });
}

for (const [reason, override] of Object.entries({
  "missing approval": { decision_id: undefined },
  "invalid digest": { sha256: "invalid" },
  "unknown rights": { rights_class: "UNKNOWN" },
  "missing rights version": { rights_version: undefined },
  "missing source": { source_artifact_id: undefined },
  "another source": { source_artifact_id: "source-B" },
})) {
  test("FIXTURE incomplete publication evidence cannot announce readiness: " + reason, async ({ page }) => {
    const f = reviewFixture();
    let destinations = 0;
    const { check, posts } = await setup(page, route => route.fulfill({ json: {
      ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "master-A",
      ...binding, ...override,
    } }), "en", route => {
      destinations++;
      return route.fulfill({ json: { channels: [channel] } });
    });
    await check.press("Enter");
    await expect(page.getByRole("status").filter({ hasText: "Could not check publication readiness" })).toBeVisible();
    await expect(page.getByText("At the time of this check", { exact: false })).toHaveCount(0);
    await expect(check).toBeFocused();
    expect(posts).toHaveLength(1);
    expect(destinations).toBe(0);
  });
}

async function prepareFixture(page: Page, respond: (route: Route) => Promise<void>, language = "en") {
  const f = reviewFixture();
  const ready = { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id,
    artifact_id: "master-A", ...binding };
  const receipt = { ...ready, state: "PREPARED", id: "preparation-A", connection_id: channel.id, generation: 1 };
  const result = await setup(page, route => route.fulfill({ json: ready }), language, (route, path) => {
    if (path.endsWith("/youtube-channels")) return route.fulfill({ json: { channels: [channel] } });
    expect(path).toBe(f.path + "/versions/" + ready.edit_version_id + "/publication-preparations/" + channel.id);
    return respond(route);
  });
  await result.check.click();
  return { ...result, receipt };
}

const missing = { status: 404, json: { detail: { code: "PUBLICATION_NOT_FOUND", message: "fixture" } } };

for (const [language, width] of [["en", 1280], ["ru", 820], ["ru", 390], ["en", 360]] as const) {
  test("FIXTURE explicitly prepare the exact channel and retain keyboard focus " + language + " " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    let writes = 0;
    let release!: () => void;
    const hold = new Promise<void>(resolve => { release = resolve; });
    const result = await prepareFixture(page, async route => {
      if (route.request().method() === "GET") return route.fulfill(missing);
      expect(route.request().method()).toBe("PUT");
      expect(route.request().headers()["x-factory-request"]).toBe("1");
      expect(route.request().postDataJSON()).toEqual({
        artifact_id: "master-A", decision_id: binding.decision_id, rights_version: 3, expected_generation: 0,
      });
      writes++;
      await hold;
      return route.fulfill({ json: result.receipt });
    }, language);
    const action = page.getByRole("button", { name: language === "ru" ? "Подготовить для этого канала" : "Prepare for this channel" });
    await expect(action).toBeEnabled();
    expect(writes).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await action.focus();
    await page.keyboard.press("Enter");
    await expect.poll(() => writes).toBe(1);
    await page.keyboard.press("Space");
    release();
    await expect(page.getByRole("status").filter({ hasText: language === "ru" ? "подготовлено локально" : "Prepared locally" })).toBeVisible();
    await expect(action).toBeFocused();
    await expect(action).toBeDisabled();
    expect(writes).toBe(1);
    expect(result.posts).toHaveLength(1);
  });
}

test("FIXTURE uncertain PUT reads the durable receipt before any further action", async ({ page }) => {
  let writes = 0, reads = 0;
  const context = await prepareFixture(page, async route => {
    if (route.request().method() === "GET") {
      reads++;
      return writes ? route.fulfill({ json: context.receipt }) : route.fulfill(missing);
    }
    writes++;
    return route.abort("failed");
  });
  const prepare = page.getByRole("button", { name: "Prepare for this channel" });
  await prepare.click();
  const inspect = page.getByRole("button", { name: "Read local preparation again" });
  await expect(inspect).toBeFocused();
  await expect(page.getByRole("status").filter({ hasText: "result could not be confirmed" })).toBeVisible();
  expect(reads).toBe(1);
  await inspect.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Prepared locally" })).toBeVisible();
  await expect(prepare).toBeFocused();
  expect({ reads, writes }).toEqual({ reads: 2, writes: 1 });
});

test("FIXTURE mismatched destination and an unavailable endpoint never enable preparation", async ({ page }) => {
  let reads = 0, writes = 0;
  await prepareFixture(page, async route => {
    if (route.request().method() !== "GET") writes++;
    if (++reads === 1) return route.fulfill({ status: 404, json: { detail: "not found" } });
    if (reads === 2) return route.fulfill({ json: { state: "PREPARED", connection_id: "other-channel" } });
    const f = reviewFixture();
    return route.fulfill({ json: { id: "incomplete-receipt", state: "PREPARED", connection_id: channel.id,
      edit_version_id: f.edit.version!.id, content_item_id: f.item.id, generation: 3 } });
  });
  const inspect = page.getByRole("button", { name: "Read local preparation again" });
  await expect(inspect).toBeVisible();
  await inspect.click();
  await expect.poll(() => reads).toBe(2);
  await inspect.click();
  await expect.poll(() => reads).toBe(3);
  await expect(inspect).toBeVisible();
  await expect(page.getByRole("button", { name: "Prepare for this channel" })).toHaveCount(0);
  expect(writes).toBe(0);
});

test("FIXTURE refreshing an older preparation uses its generation and never silently retries a conflict", async ({ page }) => {
  const f = reviewFixture();
  let writes = 0;
  await prepareFixture(page, async route => {
    if (route.request().method() === "GET") return route.fulfill({ json: {
      id: "local", state: "PREPARED", generation: 4, content_item_id: f.item.id,
      edit_version_id: f.edit.version!.id, connection_id: channel.id, decision_id: "older-decision",
      artifact_id: "old-master", rights_version: 1, sha256: "0".repeat(64),
    } });
    writes++;
    expect(route.request().postDataJSON()).toEqual({ artifact_id: "master-A", decision_id: binding.decision_id,
      rights_version: 3, expected_generation: 4 });
    return route.fulfill({ status: 409, json: { detail: { code: "CHANNEL_SELECTION_CHANGED", message: "fixture" } } });
  });
  const refresh = page.getByRole("button", { name: "Update local preparation" });
  await refresh.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "destination changed" })).toBeVisible();
  await expect(refresh).toBeDisabled();
  await expect(refresh).toBeFocused();
  await page.keyboard.press("Enter");
  expect(writes).toBe(1);
});

test("FIXTURE a pending preparation cannot confirm a replacement master", async ({ page }) => {
  let writes = 0;
  let release!: () => void;
  const hold = new Promise<void>(resolve => { release = resolve; });
  const context = await prepareFixture(page, async route => {
    if (route.request().method() === "GET") return route.fulfill(missing);
    writes++;
    await hold;
    return route.fulfill({ json: context.receipt });
  });
  await page.getByRole("button", { name: "Prepare for this channel" }).click();
  await expect.poll(() => writes).toBe(1);
  context.render.artifact_id = "replacement-master";
  await expect(context.check).toHaveCount(0);
  release();
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(page.locator(".review-approval-guidance")).toContainText("previous master");
  await expect(context.check).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Prepare for this channel" })).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Prepared locally" })).toHaveCount(0);
  expect(writes).toBe(1);
});


async function openPackage(page: Page, respond: (route: Route, receipt: Record<string, unknown>) => Promise<void>,
                           language = "en", marked = false) {
  const f = reviewFixture();
  const ready = { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id,
    artifact_id: "master-A", ...binding };
  const receipt = { ...ready, state: "PREPARED", id: "preparation-A", connection_id: channel.id, generation: 2 };
  const path = f.path + "/versions/" + ready.edit_version_id + "/publication-preparations/" + channel.id;
  const context = await setup(page, route => route.fulfill({ json: ready }), language, async (route, url) => {
    if (url.endsWith("/youtube-channels")) return route.fulfill({ json: { channels: [channel] } });
    if (url === path) {
      expect(route.request().method()).toBe("GET");
      return route.fulfill({ json: receipt });
    }
    if (marked) {
      const confirmation = url === path + "/youtube-marker-confirmation";
      if (!confirmation) expect([path + "/youtube-marker-preview", path + "/youtube-confirmation-export"]).toContain(url);
      expect(route.request().method()).toBe(confirmation ? "PUT" : "POST");
    } else {
      expect(url).toBe(path + "/youtube-package-preview");
      expect(route.request().method()).toBe("POST");
    }
    expect(route.request().headers()["x-factory-request"]).toBe("1");
    return respond(route, receipt);
  });
  await context.check.click();
  const toggle = page.getByText(language === "ru" ? "Предпросмотр метаданных YouTube" : "YouTube metadata preview", { exact: true });
  await toggle.focus();
  await page.keyboard.press("Enter");
  return context;
}

for (const lang of ["ru", "en"]) {
  test("FIXTURE confirms only the displayed marked description by keyboard " + lang, async ({ page }) => {
    const ru = lang === "ru";
    await page.setViewportSize({ width: ru ? 390 : 360, height: 844 });
    const marker = "aicf:f7ae63d4c7814c1b9a2aba6f900d9778";
    const title = "Клип / Demo";
    const text = "  Один 🎬\nTwo  ";
    const description = text + "\n" + marker;
    const video = { snippet: { title, description }, status: { privacyStatus: "private" } };
    const methods: string[] = [];
    let saved = false;
    let boundReceipt: Record<string, unknown> | undefined;
    let finish!: () => void;
    const release = new Promise<void>(r => { finish = r; });
    await openPackage(page, async (route, receipt) => {
      const req = route.request();
      methods.push(req.method());
      if (new URL(req.url()).pathname.endsWith("/youtube-confirmation-export")) {
        expect(saved).toBe(true);
        expect(req.postDataJSON()).toEqual({ title, description, expected_generation: 2, marker });
        boundReceipt = receipt;
        return route.fulfill({ json: { confirmed: true, marker, receipt, video } });
      }
      if (req.method() === "PUT") {
        expect(req.postDataJSON()).toEqual({ title, description, expected_generation: 2, marker, expected_current: null });
        await release;
        saved = true;
        return route.fulfill({ json: { confirmed: true, marker, receipt, video } });
      }
      expect(req.postDataJSON()).toEqual({ title, description: text, expected_generation: 2 });
      return route.fulfill({ json: { local_preview: true, marker, current_marker: saved ? marker : null, receipt, video } });
    }, lang, true);
    await page.getByRole("textbox", { name: ru ? "Название видео" : "Video title", exact: true }).fill(title);
    const draft = page.getByRole("textbox", { name: ru ? "Описание" : "Description", exact: true });
    await draft.fill(text);
    const option = page.getByRole("checkbox", {name: ru ? /видимый маркер/ : /visible recovery marker/});
    await option.focus();
    await page.keyboard.press("Space");
    const check = page.getByRole("button", { name: ru ? "Проверить закрытый предпросмотр" : "Check private preview" });
    await check.press("Enter");
    const display = page.getByRole("textbox", {name: ru ? "Итоговое описание с маркером восстановления" : "Final description with recovery marker"});
    await expect(display).toHaveValue(description);
    await expect(display).toHaveAttribute("readonly", "");
    const confirm = page.getByRole("button", {name: ru ? "Подтвердить именно это описание" : "Confirm this exact description"});
    const download = page.getByRole("button", {name: ru ? "Скачать подтверждение JSON" : "Download confirmation JSON"});
    await expect(download).toHaveCount(0);
    await confirm.press("Enter");
    await expect(confirm).toBeDisabled();
    await page.keyboard.press("Space");
    finish();
    const notice = page.getByRole("status").filter({hasText: ru ? "подтверждён локально" : "confirmed locally"});
    await expect(notice).toBeVisible();
    await expect(confirm).toBeFocused();
    expect(methods).toEqual(["POST", "PUT"]);
    const next = page.waitForEvent("download");
    await download.press("Enter");
    const file = await next;
    expect(file.suggestedFilename()).toBe("youtube-private-cccccccccccc-v2.json");
    expect(JSON.parse(await readFile(await file.path(), "utf8"))).toEqual({confirmed:true, marker, receipt:boundReceipt, video});
    await check.press("Enter");
    await expect(download).toBeVisible();
    await draft.fill(text + "!");
    await expect(download).toHaveCount(0);
    await expect(display).toHaveCount(0);
    await expect(confirm).toHaveCount(0);
    await expect(notice).toHaveCount(0);
    await expect(draft).toHaveValue(text + "!");
    expect(methods).toEqual(["POST", "PUT", "POST", "POST"]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

for (const language of ["ru", "en"]) {
  test("FIXTURE private package previews explicit declarations by keyboard " + language, async ({ page }) => {
    const ru = language === "ru";
    await page.setViewportSize({ width: ru ? 390 : 360, height: 900 });
    let release!: () => void;
    const hold = new Promise<void>(resolve => { release = resolve; });
    const context = await openPackage(page, async (route, receipt) => {
      const body = route.request().postDataJSON();
      expect(body).toEqual({ title: "Клип 🎬", description: "English", expected_generation: 2, made_for_kids: false });
      await hold;
      return route.fulfill({ json: { local_preview: true, receipt, video: {
        snippet: { title: body.title, description: body.description },
        status: { privacyStatus: "private", selfDeclaredMadeForKids: false },
      } } });
    }, language);
    const title = page.getByRole("textbox", { name: ru ? "Название видео" : "Video title", exact: true });
    await title.fill("Клип 🎬");
    await page.getByRole("textbox", { name: ru ? "Описание" : "Description", exact: true }).fill("English");
    await page.getByRole("combobox", { name: ru ? "Видео для детей" : "Made for kids" }).selectOption("no");
    const check = page.getByRole("button", { name: ru ? "Проверить закрытый предпросмотр" : "Check private preview" });
    await check.focus();
    await page.keyboard.press("Enter");
    await expect(check).toBeDisabled();
    await page.keyboard.press("Space");
    await expect.poll(() => context.posts.length).toBe(2);
    release();
    const ready = page.getByRole("status").filter({ hasText: ru ? "Доступ: закрытый" : "Visibility: Private" });
    await expect(ready).toBeVisible();
    await expect(check).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await title.fill("Другая версия");
    await expect(ready).toHaveCount(0);
    expect(context.posts).toHaveLength(2);
  });
}

test("FIXTURE rejects a stale or mismatched package and keeps operator text", async ({ page }) => {
  let replies = 0;
  const context = await openPackage(page, async (route, receipt) => {
    replies++;
    if (replies === 1) return route.fulfill({ status: 409, json: { detail: { code: "PREPARATION_CHANGED", message: "fixture" } } });
    return route.fulfill({ json: { local_preview: true, receipt: { ...receipt, sha256: "d".repeat(64) },
      video: { snippet: { title: "Draft", description: "" }, status: { privacyStatus: "private" } } } });
  });
  const title = page.getByRole("textbox", { name: "Video title", exact: true });
  await title.fill("Draft");
  const check = page.getByRole("button", { name: "Check private preview" });
  await check.click();
  await expect(page.getByRole("status").filter({ hasText: "approval, rights or destination changed" })).toBeVisible();
  await expect(title).toHaveValue("Draft");
  await check.click();
  await expect(page.getByRole("status").filter({ hasText: "Could not verify this preview" })).toBeVisible();
  await expect(title).toHaveValue("Draft");
  await expect(page.getByRole("status").filter({ hasText: "Visibility: Private" })).toHaveCount(0);
  await title.fill("Wrong<title");
  await check.click();
  await expect(page.getByRole("status").filter({ hasText: "Neither field allows" })).toBeVisible();
  expect(replies).toBe(2);
  expect(context.posts).toHaveLength(3);
});

test("FIXTURE editing metadata during a check discards the late preview", async ({ page }) => {
  let finish!: () => void;
  const hold = new Promise<void>(resolve => { finish = resolve; });
  let delivered!: () => void;
  const delivery = new Promise<void>(resolve => { delivered = resolve; });
  const context = await openPackage(page, async (route, receipt) => {
    await hold;
    try {
      await route.fulfill({ json: { local_preview: true, receipt, video: {
        snippet: { title: "Earlier", description: "" }, status: { privacyStatus: "private" },
      } } });
    } finally { delivered(); }
  });
  const title = page.getByRole("textbox", { name: "Video title", exact: true });
  const check = page.getByRole("button", { name: "Check private preview" });
  await title.fill("Earlier");
  await check.click();
  await expect(check).toBeDisabled();
  await title.fill("Updated");
  await expect(check).toBeEnabled();
  finish();
  await delivery;
  await expect(title).toHaveValue("Updated");
  await expect(page.getByRole("status").filter({ hasText: "Visibility: Private" })).toHaveCount(0);
  expect(context.posts).toHaveLength(2);
});
