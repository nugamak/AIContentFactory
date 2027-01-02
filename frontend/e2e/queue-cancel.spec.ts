import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

const id = "01K00000000000000000000001";
const cancelPath = "/api/queue/jobs/" + id + "/cancel";

async function queue(page: Page, language: "en" | "ru", outcome: "ok" | "lost" | "missed" | "rejected" = "ok", owner: "gaming" | "food" = "gaming") {
  const data = fixtureResponses();
  data["/api/ui/preferences"] = { language };
  data["/api/accounts"] = [
    { id: "fixture-account", slug: "gaming", name: "Gaming", status: "ACTIVE" },
    { id: "another-account", slug: "food", name: "Food", status: "ACTIVE" },
  ];
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  const accountId = owner === "gaming" ? "fixture-account" : "another-account";
  const job = {
    id, stage: "creative.studio.muse_mock", resource_class: "CPU", state: "WAITING_RESOURCE",
    account_id: accountId, attempts: 1, max_attempts: 4, result: null, last_error: null,
    created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z",
  };
  const writes: string[] = [];
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/**", async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() !== "GET") {
      writes.push(req.method() + " " + path);
      if (req.method() === "POST" && path === cancelPath) {
        await pending;
        if (outcome === "missed") return route.abort("failed");
        if (outcome === "rejected") return route.fulfill({ status: 409, json: { detail: { code: "JOB_CHANGED" } } });
        job.state = "CANCELLED";
        if (outcome === "lost") return route.abort("failed");
        return route.fulfill({ json: { cancelled: true, job: job.state } });
      }
    } else if (path === "/api/queue/jobs") {
      const different = new URL(req.url()).searchParams.get("account") !== owner;
      const other = { ...job, id: "01K00000000000000000000002", account_id: "another-account", state: "QUEUED" };
      return route.fulfill({ json: { jobs: [different ? other : job] } });
    } else if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto("/queue?account=" + owner + "&job=" + id);
  const cancel = page.getByRole("button", { name: language === "ru" ? "Отменить" : "Cancel", exact: true });
  const group = page.getByRole("group", { name: language === "ru" ? "Отменить задачу?" : "Cancel job?" });
  const confirm = group.getByRole("button", { name: language === "ru" ? "Отменить" : "Cancel job" });
  await expect(cancel).toBeEnabled();
  return { writes, release, cancel, group, confirm, snapshot: { ...job } };
}

for (const language of ["ru", "en"] as const) {
  const ru = language === "ru";
  for (const action of ["self-test", "retry"] as const) {
    test(`Queue · offline recovery after lost ${action} response · ${language}`, async ({ page }) => {
      const data = fixtureResponses();
      data["/api/ui/preferences"] = { language };
      await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
      await page.setViewportSize({ width: 320, height: 820 });
      const diagnostic = action === "self-test";
      const target = diagnostic ? "/api/queue/diagnostics" : "/api/queue/jobs/" + id + "/retry";
      const job = {
        id, stage: "diag.sleep", resource_class: "CPU", state: "FAILED", account_id: null,
        attempts: 1, max_attempts: 3, result: null, last_error: null,
        created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z",
      };
      const writes: string[] = [];
      await page.route("**/api/**", async route => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        if (request.method() !== "GET") {
          writes.push(request.method() + " " + path);
          // The write committed, but the client never received an ID or acknowledgement.
          if (path === target && request.method() === "POST") job.state = "QUEUED";
          return route.abort("failed");
        }
        if (path === "/api/queue/jobs") return route.fulfill({ json: { jobs: diagnostic && job.state === "FAILED" ? [] : [job] } });
        if (path in data) return route.fulfill({ json: data[path] });
        return route.fulfill({ status: 404, json: {} });
      });
      await page.goto("/queue");
      if (diagnostic) {
        await page.getByRole("button", { name: ru ? "Поставить задачу самопроверки" : "Queue a self-test job" }).press("Enter");
        await page.getByRole("dialog").getByRole("button", { name: ru ? "Поставить" : "Queue job", exact: true }).press("Enter");
      } else {
        await page.locator(".queue-job-table").getByRole("button", { name: ru ? "Повторить" : "Retry", exact: true }).press("Enter");
      }
      const notice = page.locator(".toasts").getByRole("alert");
      await expect(notice).toBeVisible();
      await expect(notice).not.toContainText(/factory serve|API is not reachable|Не поставлено|Not queued/i);
      await expect(notice).toContainText(ru ? "Нет подтверждения" : "not confirmed");
      await expect(notice).toContainText(ru ? /проверьте.*очеред/i : /check.*queue/i);
      await expect(page.locator('.queue-job-table [title="QUEUED"]')).toHaveCount(1);
      await expect(page.locator(".toasts").getByRole("status")).toHaveCount(0);
      expect(writes).toEqual(["POST " + target]);
    });
  }

  test("Queue · dismiss returns focus without confirming a held key · " + language, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 820 });
    const { cancel, confirm, group, writes, release } = await queue(page, language);
    release();
    const pane = page.locator(".queue-job-table");
    const fits = () => pane.evaluate(el => el.scrollWidth <= el.clientWidth + 1);
    await expect.poll(fits).toBe(true);
    await cancel.focus();
    await page.keyboard.down("Enter");
    await expect(confirm).toBeFocused();
    await expect.poll(fits).toBe(true);
    await page.keyboard.down("Enter");
    await page.keyboard.up("Enter");
    await expect(confirm).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(cancel).toBeFocused();
    await page.keyboard.press("Enter");
    await group.getByRole("button", { name: ru ? "Оставить" : "Keep" }).press("Enter");
    await expect(cancel).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(confirm).toBeFocused();
    const show = page.getByRole("button", { name: ru ? "Показать очередь" : "Show queue", exact: true });
    await show.focus();
    await page.keyboard.press("Escape");
    await expect(group).toHaveCount(0);
    await expect(show).toBeFocused();
    expect(writes).toEqual([]);
  });

  test("Queue · a pending cancel stays locked across a list remount · " + language, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 820 });
    const { cancel, confirm, writes, release } = await queue(page, language);
    try {
      await cancel.press("Enter");
      await confirm.press("Enter");
      await expect.poll(() => writes.length).toBe(1);
      await expect(cancel).toBeDisabled();
      await page.getByRole("button", { name: ru ? "Показать очередь" : "Show queue", exact: true }).press("Enter");
      await expect(page).not.toHaveURL(/job=/);
      await expect(cancel).toBeDisabled();
    } finally { release(); }
    await expect(page.locator("tbody")).toContainText(ru ? "Отменена" : "Cancelled");
    await expect(cancel).toHaveCount(0);
    const notice = page.getByRole("status").filter({ hasText: ru ? "Задача отменена" : "Job cancelled" });
    await expect(notice).toHaveCount(1);
    expect(writes).toEqual(["POST " + cancelPath]);
  });
}

for (const language of ["ru", "en"] as const) {
  const ru = language === "ru";
  for (const outcome of ["lost", "missed"] as const) {
    test("Queue · confirm a cancellation only from a fresh row · " + language + " · " + outcome, async ({ page }) => {
      const { cancel, confirm, writes, release } = await queue(page, language, outcome);
      try {
        await cancel.press("Enter");
        await confirm.press("Enter");
        await expect(cancel).toBeDisabled();
        if (ru) await page.getByRole("button", { name: "Показать очередь", exact: true }).press("Enter");
      } finally { release(); }
      const notice = page.locator(".toasts");
      if (outcome === "lost") {
        await expect(page.locator("tbody")).toContainText(ru ? "Отменена" : "Cancelled");
        await expect(cancel).toHaveCount(0);
        await expect(notice.getByRole("status")).toContainText(ru ? "Задача отменена" : "Job cancelled");
        await expect(notice.getByRole("alert")).toHaveCount(0);
      } else {
        await expect(notice.getByRole("alert")).toContainText(ru ? "Проверьте статус задачи в очереди" : "Check the job status in the queue");
        await expect(notice.getByRole("status")).toHaveCount(0);
        await expect(cancel).toBeEnabled();
      }
      await expect(notice).not.toContainText("factory serve");
      expect(writes).toEqual(["POST " + cancelPath]);
    });
  }
}

for (const mismatch of ["account", "job", "unavailable"] as const) {
  test("Queue · no cancellation confirmation from an unrelated or failed read · " + mismatch, async ({ page }) => {
    const { cancel, confirm, writes, snapshot, release } = await queue(page, "en", "lost");
    await cancel.press("Enter");
    await confirm.press("Enter");
    await expect(cancel).toBeDisabled();
    await page.route("**/api/queue/jobs?*", route => {
      if (mismatch === "unavailable") return route.fulfill({ status: 403, json: {} });
      const changed = mismatch === "account" ? { account_id: "another-account" } : { id: "2".repeat(26) };
      return route.fulfill({ json: { jobs: [{ ...snapshot, ...changed, state: "CANCELLED" }] } });
    });
    release();
    await expect(page.locator(".toasts").getByRole("alert")).toContainText("Cancellation not confirmed");
    await expect(page.locator(".toasts").getByRole("status")).toHaveCount(0);
    await expect(page.locator('.queue-job-table [title="CANCELLED"]')).toHaveCount(0);
    const details = page.locator(".queue-job-details");
    if (mismatch === "account") {
      await expect(details).toContainText("Food");
      await expect(details.getByRole("link", { name: "All account tests" })).toHaveAttribute("href", "/a/food/workflow-studio?view=muse");
      await expect(details.locator('a[href*="doc="], a[download], a[href*="review"], button, [title="CANCELLED"]')).toHaveCount(0);
    } else await expect(details).toHaveCount(0);
    expect(writes).toEqual(["POST " + cancelPath]);
  });
}

test("Queue · a refused cancel unlocks the unchanged job after reading its status", async ({ page }) => {
  const { cancel, confirm, writes, release } = await queue(page, "ru", "rejected");
  await cancel.press("Enter");
  await confirm.press("Enter");
  await page.getByRole("button", { name: "Показать очередь", exact: true }).press("Enter");
  await expect(cancel).toBeDisabled();
  release();
  await expect(page.getByRole("alert").filter({ hasText: "Нет подтверждения отмены" })).toBeVisible();
  await expect(cancel).toBeEnabled();
  await expect(page.locator("tbody")).not.toContainText("Отменена");
  expect(writes).toEqual(["POST " + cancelPath]);
});

test("Queue · a delayed outcome stays with its account", async ({ page }) => {
  const { cancel, confirm, writes, release } = await queue(page, "en");
  const account = page.getByRole("combobox", { name: "Filter by account" });
  try {
    await cancel.press("Enter");
    await confirm.press("Enter");
    await expect(cancel).toBeDisabled();
    await account.selectOption("food");
    await expect(page.locator("tbody")).toContainText("Food");
    await expect(cancel).toBeEnabled();
    const refresh = page.waitForResponse(r => r.url().includes("/api/queue/jobs?") && r.url().includes("account=food"));
    release();
    await refresh;
  } finally { release(); }
  await expect(page.getByRole("status").filter({ hasText: "Job cancelled" })).toHaveCount(0);
  await account.selectOption("gaming");
  await expect(page.locator("tbody")).toContainText("Cancelled");
  await expect(page.getByRole("status").filter({ hasText: "Job cancelled" })).toHaveCount(0);
  expect(writes).toEqual(["POST " + cancelPath]);
});

for (const owner of ["gaming", "food"] as const) {
  test("Queue · supersede a first list read started before cancellation · " + owner, async ({ page }) => {
    const { cancel, confirm, release, writes, snapshot } = await queue(page, "en", "ok", owner);
    let releaseStale!: () => void;
    const stale = new Promise<void>(resolve => { releaseStale = resolve; });
    let reads = 0;
    await page.route("**/api/queue/jobs?*", async route => {
      const params = new URL(route.request().url()).searchParams;
      if (params.get("account") !== owner || params.has("job_id") || ++reads > 1) return route.fallback();
      // The first list snapshot predates the POST. Keep it in flight until the new read succeeds.
      await stale;
      await route.fulfill({ json: { jobs: [snapshot] } });
    });
    try {
      await cancel.press("Enter");
      await confirm.press("Enter");
      await expect.poll(() => writes.length).toBe(1);
      await page.getByRole("button", { name: "Show queue", exact: true }).press("Enter");
      await expect.poll(() => reads).toBe(1);
      release();
      await expect(page.locator("tbody")).toContainText("Cancelled");
      expect(reads).toBeGreaterThanOrEqual(2);
    } finally { release(); releaseStale(); }
    await expect(page.getByRole("status").filter({ hasText: "Job cancelled" })).toHaveCount(1);
    await expect(cancel).toHaveCount(0);
    expect(writes).toEqual(["POST " + cancelPath]);
  });
}
