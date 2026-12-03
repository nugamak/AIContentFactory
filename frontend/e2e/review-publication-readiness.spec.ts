import { expect, test, type Page, type Route } from "@playwright/test";
import type { ReviewRun } from "../src/review/types";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

async function setup(page: Page, respond: (route: Route) => Promise<void>, language = "en") {
  const data = fixtureResponses();
  const f = reviewFixture();
  const run = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0];
  const item = run.items[0];
  const editId = f.edit.version!.id;
  item.review_state = "APPROVED";
  item.decision = { decision: "APPROVED", edit_version_id: editId, decided_at: "2026-11-01T00:00:00Z", reason_code: null, note: null };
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
      await route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "master-A" } });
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
      case 2: return route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "other" } });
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
    await route.fulfill({ json: { ready: true, content_item_id: f.item.id, edit_version_id: f.edit.version!.id, artifact_id: "master-A" } });
  });
  await check.click();
  await expect.poll(() => posts.length).toBe(1);
  render.artifact_id = "master-B";
  await expect(check).toHaveCount(0);
  release();
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(check).toBeEnabled();
  await expect(page.getByText("At the time of this check", { exact: false })).toHaveCount(0);
  expect(posts).toHaveLength(1);
});
