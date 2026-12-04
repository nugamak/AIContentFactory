import { expect, test } from "@playwright/test";
import type { Job } from "../src/api/types";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

test("FIXTURE reopen the exact prepared post without writing or starting OAuth", async ({page}) => {
  const data = fixtureResponses();
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  data["/api/ui/preferences"] = {language:"en"};
  const id = "01K00000000000000000000001", run = "01K00000000000000000000002", item = "01K00000000000000000000003";
  const job = {id, stage:"s3.x.publish", resource_class:"PUB", pipeline_step:"publish", state:"QUEUED",
    result:{prepared_item_id:item}, account_id:"fixture-account", pipeline_id:run, priority:0,
    attempts:0, max_attempts:3, created_at:"2026-12-04T00:00:00Z", next_attempt_at:"2026-12-04T00:00:00Z"};
  const path = "/api/accounts/gaming/content-items/" + item + "/x-preparation/" + id;
  const reads: string[] = [], writes: string[] = [];
  let observedRun = item;
  await page.route("**/api/**", route => {
    const url = new URL(route.request().url()).pathname;
    if (route.request().method() !== "GET") {writes.push(url);return route.fulfill({status:403,json:{}});}
    if (url === "/api/queue/jobs") return route.fulfill({json:{jobs:[job],pipeline:["publish"]}});
    if (url === path) {
      reads.push(url);
      return route.fulfill({json:{job_id:id, content_item_id:item, run_id:observedRun, manifest_sha256:"a".repeat(64),
        sha256:"b".repeat(64), user_id:"1900000000000000543", text:"Exact reserved text", operator_window_available:true}});
    }
    return route.fulfill(url in data ? {json:data[url]} : {status:404,json:{}});
  });
  await page.goto("/queue?account=gaming");
  await page.getByRole("button",{name:new RegExp(id)}).click();
  expect(reads).toEqual([]);
  const view = page.getByRole("button",{name:"View prepared X post"});
  await view.focus();await view.press("Enter");
  await expect(page.getByText("The reservation could not be verified.",{exact:false})).toBeVisible();
  await expect(page.getByRole("button",{name:"Open Windows X confirmation window"})).toHaveCount(0);
  observedRun = run;
  await view.click();
  const section = page.getByRole("region",{name:"Prepared X post"});
  await expect(section).toContainText("Exact reserved text");
  await expect(section.getByRole("link")).toHaveAttribute("href", "/a/gaming/review?run=" + run + "&clip=" + item);
  await expect(section.getByRole("button",{name:"Open Windows X confirmation window"})).toBeVisible();
  expect(reads).toEqual([path,path]);expect(writes).toEqual([]);
});

for (const language of ["ru", "en"] as const) {
  test(`FIXTURE X Queue shows only the current attempt's confirmed receipt · ${language}`, async ({ context, page }) => {
    await page.setViewportSize({ width: language === "ru" ? 390 : 1280, height: 900 });
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language };
    const id = "1900000000000000543";  // Must survive above Number.MAX_SAFE_INTEGER.
    const receipt = { phase: "POST_CONFIRMED", post_id: id };
    const cases = [
      { state: "COMPLETED", result: receipt, label: "confirmed" },
      { state: "PUBLISH_STATUS_UNKNOWN", result: receipt, label: "unknown" },
      { state: "PUBLISH_STATUS_UNKNOWN", result: { inflight: "POST" }, label: "unknown" },
      { state: "PUBLISH_STATUS_UNKNOWN", result: { inflight: "APPEND" }, label: "media" },
      { state: "COMPLETED", result: { phase: "POST_CONFIRMED", post_id: "broken" }, label: "unknown" },
      { state: "COMPLETED", result: { phase: "POST_INTENT", post_id: id }, label: "unknown" },
      { state: "WAITING_APPROVAL", result: null, label: "missing" },
      { state: "FAILED", result: null, label: "missing" },
    ] as const;
    const jobs: Job[] = cases.map((item, index) => ({
      id: "01K0000000000000000000000" + index, stage: "s3.x.publish", pipeline_step: "publish", resource_class: "PUB",
      state: item.state, result: item.result, account_id: "fixture-account", priority: 0,
      attempts: 1, max_attempts: 1, pipeline_id: null, lease_owner: null, error_class: null, last_error: null,
      started_at: null, finished_at: null, heartbeat_at: null, next_attempt_at: "2026-11-27T00:00:00Z",
      created_at: "2026-11-27T00:00:00Z", updated_at: "2026-11-27T00:00:00Z",
    }));
    const calls: string[] = [];
    await context.route(url => !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname), route => {
      calls.push(route.request().method() + " external");
      return route.abort();
    });
    await page.route("**/api/**", route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (req.method() === "GET" && path === "/api/queue/jobs") return route.fulfill({ json: { jobs, pipeline: ["publish"] } });
      if (req.method() === "GET" && path in data) return route.fulfill({ json: data[path] });
      calls.push(req.method() + " " + path);
      return route.fulfill({ status: 418, json: {} });
    });
    const messages = language === "ru" ? { confirmed: "X подтвердил создание", unknown: "Результат неясен",
      media: "попытка остановилась до отправки поста", missing: "пока нет подтверждённого ID" }
      : { confirmed: "X confirmed this post", unknown: "result is uncertain",
        media: "attempt stopped before sending a post", missing: "No confirmed X post ID" };
    await page.goto("/queue");
    for (const [i, item] of cases.entries()) {
      const toggle = page.getByRole("button", { name: new RegExp(jobs[i].id) });
      await toggle.focus();
      await toggle.press("Enter");
      const details = page.getByRole("row").filter({ has: page.getByText(jobs[i].id, { exact: true }) });
      await expect(details.getByRole("status")).toContainText(messages[item.label]);
      await expect(details.getByText(id, { exact: true })).toHaveCount(item.label === "confirmed" ? 1 : 0);
      await expect(toggle).toBeFocused();
      if (item.label === "confirmed") {
        await expect(details.getByRole("link", { name: id, exact: true })).toHaveAttribute("href", "https://x.com/i/web/status/" + id);
      } else {
        await expect(details.getByRole("link")).toHaveCount(0);
      }
    }
    await expect(page.getByRole("button", { name: /^(Retry|Повторить|Cancel|Отменить)$/ })).toHaveCount(0);
    expect(calls).toEqual([]);
  });
}
