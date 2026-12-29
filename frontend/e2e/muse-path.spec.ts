import { expect, test, type Page } from "@playwright/test";
import { useLanguage } from "./lang";

const doc = "a".repeat(36);
const job = "1".repeat(26);
const view = "/a/gaming/workflow-studio?view=muse";
const target = view + "&doc=" + doc;
const api = "/api/accounts/gaming/studio/muse";
const master = { id: "5".repeat(26), sha256: "6".repeat(64) };
const review = { run_id: "2".repeat(26), item_id: "3".repeat(26), edit_version_id: "4".repeat(26) };
const ready = {
  account_id: "A", mode: "MOCK", id: doc, version: 1, prompt: "Night test", scenario: "normal",
  sha256: "1".repeat(64), job_id: job, state: "COMPLETED", phase: "READY", review, master,
};
const accounts = [
  { id: "A", name: "Gaming", slug: "gaming", status: "ACTIVE" },
  { id: "B", name: "Food", slug: "food", status: "ACTIVE" },
  { id: "C", name: "All Studio", slug: "all", status: "ACTIVE" },
];
const task = {
  id: job, account_id: "A", stage: "creative.studio.muse_mock", resource_class: "CPU",
  state: "COMPLETED", attempts: 1, max_attempts: 4, result: null, last_error: null,
  created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z",
};

async function setup(page: Page, lang: "ru" | "en") {
  await useLanguage(page, lang);
  await page.route("**/api/accounts", r => r.fulfill({ json: accounts }));
  await page.route("**/api/queue/jobs?*", r => r.fulfill({ json: { jobs: [task] } }));
  await page.route("**" + api, r => r.fulfill({ json: { account_id: "A", mode: "MOCK", connected: true, plans: [] } }));
}

for (const lang of ["ru", "en"] as const) {
  test("Muse · verify the exact Queue return after reload · " + lang, async ({ page }) => {
    await setup(page, lang);
    const methods: string[] = [];
    let answer: object = ready;
    await page.route("**" + api + "/*", r => {
      methods.push(r.request().method());
      return r.fulfill({ json: answer });
    });
    await page.setViewportSize({ width: 320, height: 820 });
    await page.goto(target);
    const open = page.getByRole("link", { name: /Открыть мастер в Review|Open master in Review/ });
    await expect(open).toBeVisible();
    await page.getByRole("link", { name: /Queue ·/ }).press("Enter");
    await expect(page).toHaveURL("/queue?account=gaming&job=" + job + "&museDoc=" + doc);
    await page.reload();
    const details = page.locator(".queue-job-details");
    await expect(details.getByRole("link", { name: /Сохранённый тест|Saved test/ })).toHaveAttribute("href", target);
    await expect(open).toHaveAttribute("href", "/a/gaming/review?run=" + review.run_id +
      "&clip=" + review.item_id + "&exportEdit=" + review.edit_version_id + "&exportMaster=" + master.id);
    await expect(details.locator("a[download]")).toHaveAttribute("href",
      "/api/accounts/gaming/content-items/" + review.item_id + "/approval-renders/" + master.id);
    await open.scrollIntoViewIfNeeded();
    await expect(open).toBeInViewport({ ratio: 0.99 });

    for (const change of [{ account_id: "B" }, { id: "b".repeat(36) }, { job_id: "7".repeat(26) }]) {
      answer = { ...ready, ...change };
      await page.reload();
      await expect(details.getByRole("alert")).toBeVisible();
      await expect(details.locator("a[href*='doc='], a[download], a[href*='exportMaster']")).toHaveCount(0);
    }
    answer = { ...ready, state: "CANCELLED" };
    await page.reload();
    await expect(details.getByRole("link", { name: /Сохранённый тест|Saved test/ })).toBeVisible();
    await expect(open).toHaveCount(0);
    await page.locator("main select.acct-select__control").selectOption("food");
    await expect(page).toHaveURL("/queue?account=food");
    await expect(details).toHaveCount(0);
    expect(methods.every(m => m === "GET")).toBe(true);
  });
}

test("Queue · account named all cannot reuse the global list", async ({ page }) => {
  await setup(page, "en");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/queue/jobs?*account=all*", async r => {
    await gate;
    await r.fulfill({ json: { jobs: [] } });
  });
  await page.goto("/queue");
  await expect(page.locator(".queue-job-table")).toContainText(task.stage);
  await page.locator("main select.acct-select__control").selectOption("all");
  await expect(page).toHaveURL("/queue?account=all");
  try {
    await expect(page.locator(".queue-job-table")).toHaveCount(0);
  } finally {
    release();
  }
  await page.locator("main select.acct-select__control").selectOption("");
  await expect(page.locator(".queue-job-table")).toContainText(task.stage);
});

test("Queue · no document lookup from an unscoped link, a malformed pin or a foreign job", async ({ page }) => {
  await setup(page, "en");
  const calls: string[] = [];
  await page.route("**/studio/muse/**", r => {
    calls.push(r.request().url());
    return r.fulfill({ json: ready });
  });
  for (const suffix of ["", "&museDoc=../login", "&museDoc=" + doc + "&account=food"]) {
    await page.goto("/queue?job=" + job + (suffix.includes("food") ? "" : "&account=gaming") + suffix);
    const details = page.locator(".queue-job-details");
    await expect(details.getByRole("link", { name: "All account tests" })).toHaveAttribute("href", view);
    await expect(details.locator("a[href*='doc='], a[download]")).toHaveCount(0);
  }
  expect(calls).toEqual([]);
});

for (const lang of ["ru", "en"] as const) {
  test("Muse · refresh a failed read and block a conflicting source · " + lang, async ({ page }) => {
    await setup(page, lang);
    const calls: string[] = [];
    await page.route("**" + api + "/*", r => {
      calls.push(r.request().method());
      if (calls.length === 1) return r.fulfill({ status: 503, json: {} });
      return r.fulfill({ json: { ...ready, operation_id: "video_test", phase: "CHECK_REQUIRED",
        state: "FAILED", review: null, master: null, blocking_reason: "SOURCE_CONFLICT" } });
    });
    await page.goto(target);
    await page.getByRole("button", { name: /Обновить состояние|Refresh state/ }).press("Enter");
    await expect(page.getByRole("alert")).toContainText(lang === "ru" ? "права на исходник" : "source rights");
    await expect(page.getByRole("button", { name: /Проверить сохранённый ID|Check saved ID|Запустить тест|Start test/ })).toHaveCount(0);
    await expect(page.locator("a[download]")).toHaveCount(0);
    expect(calls).toEqual(["GET", "GET"]);
  });

  test("Muse · reconcile a lost run reply by reading the saved version · " + lang, async ({ page }) => {
    await setup(page, lang);
    const calls: string[] = [];
    await page.route("**" + api + "/**", r => {
      calls.push(r.request().method());
      if (r.request().method() === "POST") return r.abort();
      if (calls.length === 3) return r.fulfill({ status: 503, json: {} });
      return r.fulfill({ json: calls.length > 3 ? ready :
        { ...ready, state: null, job_id: null, phase: null, review: null, master: null } });
    });
    await page.goto(target);
    const start = page.getByRole("button", { name: /Запустить тест|Start test/ });
    await start.press("Enter");
    await page.getByRole("button", { name: /Обновить состояние|Refresh state/ }).click();
    await expect(page.locator("a[download]")).toBeVisible();
    await expect(start).toHaveCount(0);
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(calls).toEqual(["GET", "POST", "GET", "GET"]);
  });
}

for (const action of ["run", "recheck"] as const) for (const failed of [false, true]) {
  const outcome = failed ? "failed response" : "confirmed";
  test("My server · lock a saved test through re-entry and reconciliation · " + action + " · " + outcome, async ({ page }) => {
    if (failed) await page.clock.install();
    await setup(page, "en");
    const profile = { id: "b".repeat(36), mode: "MOCK", origin: "https://studio.example.invalid:8443", model: "lab/my-video.1" };
    const other = "c".repeat(36);
    const server = view + "&server=1";
    const pins = action === "run" ? {} : { job_id: job, operation_id: "video_saved" };
    const writes: unknown[] = [];
    let releasePost!: () => void, releaseRead!: () => void;
    const posting = new Promise<void>(resolve => { releasePost = resolve; });
    const reading = new Promise<void>(resolve => { releaseRead = resolve; });
    let replied = false, verifying = false, readsAfterReply = 0;
    await page.route("**/api/accounts/*/studio/muse**", async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() !== "GET") {
        writes.push([request.method(), path, request.postDataJSON()]);
        await posting;
        replied = true;
        if (failed) return route.fulfill({ status: 503, json: { detail: "PRIVATE_FAILURE" } });
        return route.fulfill({ json: { job_id: job } });
      }
      const food = path.startsWith("/api/accounts/food/");
      const scope = { account_id: food ? "B" : "A", mode: "MOCK" };
      const plans = [{ id: doc, prompt: food ? "Food test" : ready.prompt, server_id: profile.id },
        { id: other, prompt: "Another test", server_id: profile.id }];
      if (path.endsWith("/muse")) return route.fulfill({ json: { ...scope, connected: false, servers: [profile], plans } });
      if (replied && path === api + "/" + doc) {
        readsAfterReply++;
        verifying = true;
        await reading;
        if (!failed) return route.fulfill({ json: { ...ready, server: profile } });
      }
      const plan = plans.find(p => path.endsWith("/" + p.id))!;
      return route.fulfill({ json: { ...scope, ...plan, server: profile, scenario: "normal", sha256: ready.sha256,
        job_id: null, ...pins, ...(action === "recheck" && { state: "FAILED", phase: "CHECK_REQUIRED",
          recheck: { eligible: true, available_at: null } }) } });
    });

    await page.goto(server + "&doc=" + doc);
    const button = page.getByRole("button", { name: action === "run" ? "Start test" : "Check saved ID" });
    const account = page.getByRole("combobox", { name: "Account", exact: true });
    const open = (name: string) => page.getByRole("link", { name }).press("Enter");
    try {
      await button.press("Enter");
      await expect.poll(() => writes.length).toBe(1);
      await account.selectOption("food");
      await open("Food test");
      await expect(button).toBeEnabled();
      await account.selectOption("gaming");
      await open("Another test");
      await expect(button).toBeEnabled();
      await open("Server tests");
      await open(ready.prompt);
      await expect(page).toHaveURL(server + "&doc=" + doc);
      await expect(button).toBeVisible();
      const progress = page.getByText("Waiting for confirmation. No need to retry.");
      await expect(progress).toBeVisible();
      // Try a second native activation without Playwright waiting for the POST to finish.
      const locked = await button.isDisabled();
      await button.evaluate(el => (el as HTMLButtonElement).click());
      releasePost();
      await expect.poll(() => verifying).toBe(true);
      await expect(progress).toBeVisible();
      await expect(button).toBeDisabled();
      expect(locked).toBe(true);
    } finally { releasePost(); releaseRead(); }
    await expect(page.getByText("Waiting for confirmation. No need to retry.")).toHaveCount(0);
    if (failed) {
      const notice = page.getByText("Action not confirmed. Refresh the state before trying again.");
      await expect(notice).toBeVisible();
      await expect(button).toBeDisabled();
      await expect(page.getByText("PRIVATE_FAILURE")).toHaveCount(0);
      // An unobserved mutation expires after five minutes. Its removal must not silently unlock a retry.
      const accountsRead = page.waitForResponse(r => new URL(r.url()).pathname === "/api/accounts");
      await page.clock.fastForward(6 * 60 * 1000);
      await accountsRead;
      await expect(notice).toBeVisible();
      await expect(button).toBeDisabled();
      await button.evaluate(el => (el as HTMLButtonElement).click());
      const reads = readsAfterReply;
      await page.getByRole("button", { name: "Refresh state" }).press("Enter");
      await expect.poll(() => readsAfterReply).toBe(reads + 1);
      await expect(button).toBeEnabled();
      await expect(notice).toHaveCount(0);
      await open("Server tests");
      await open(ready.prompt);
      await expect(button).toBeEnabled();
      await expect(notice).toHaveCount(0);
    } else {
      await expect(button).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Queue · " + job })).toHaveAttribute("href",
        "/queue?account=gaming&job=" + job + "&museDoc=" + doc);
    }
    expect(writes).toEqual([["POST", api + "/" + doc + "/" + action, { sha256: ready.sha256, ...pins, confirmed: true }]]);
  });
}

test("Muse · late save cannot switch accounts or transfer a draft", async ({ page }) => {
  await setup(page, "en");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let saves = 0;
  await page.route("**" + api, async r => {
    if (r.request().method() === "GET") return r.fulfill({json: { account_id: "A", mode: "MOCK", connected: true, plans: [] }});
    saves++;
    await gate;
    await r.fulfill({ json: { id: doc, payload: { account_id: "A" } } });
  });
  await page.route("**/api/accounts/food/studio/muse", r => r.fulfill({json: { account_id: "B", mode: "MOCK", connected: true, plans: []}}));
  await page.goto(view);
  const input = page.getByRole("textbox", { name: "New test prompt" });
  await input.fill("Gaming only");
  const save = page.getByRole("button", { name: "Save version" });
  await save.press("Enter");
  await expect(save).toBeDisabled();
  const response = page.waitForResponse(r => r.url().endsWith(api) && r.request().method() === "POST");
  try {
    await page.getByRole("combobox", { name: "Account", exact: true }).press("ArrowDown");
    await expect(page).toHaveURL("/a/food/workflow-studio?view=muse");
    await expect(input).toHaveValue("");
  } finally { release(); }
  await (await response).finished();
  await input.fill("Food only");
  await expect(input).toHaveValue("Food only");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=muse");
  expect(saves).toBe(1);
});

test("Muse · switching from a pinned run keeps only the mode", async ({ page }) => {
  await setup(page, "ru");
  await page.route("**" + api + "/*", r => r.fulfill({ json: ready }));
  const requests: string[] = [];
  await page.route("**/api/accounts/food/studio/muse**", r => {
    requests.push(r.request().method() + " " + new URL(r.request().url()).pathname);
    return r.fulfill({json: { account_id: "B", mode: "MOCK", connected: false, plans: [] }});
  });
  await page.goto(target);
  await expect(page.locator("a[download]")).toBeVisible();
  await page.getByRole("combobox", { name: "Аккаунт", exact: true }).press("ArrowDown");
  await expect(page.getByRole("button", { name: "Подключить имитацию" })).toBeVisible();
  await expect(page.locator("a[download]")).toHaveCount(0);
  expect(requests).toEqual(["GET /api/accounts/food/studio/muse"]);
});

test("Muse · a first deferred read has no deadline and no new submission", async ({ page }) => {
  await setup(page, "en");
  const calls: string[] = [];
  await page.route("**" + api + "/*", r => {
    calls.push(r.request().method());
    return r.fulfill({ json: { ...ready, phase: "POLLING", state: "RETRY_SCHEDULED",
      review: null, master: null, poll_wait: { reason: "READ_FAILED", timing: "SCHEDULED",
        next_poll_at: "2030-01-10T23:11:12Z", deadline_at: null, content: false } } });
  });
  await page.goto(target);
  await expect(page.locator(".callout")).toContainText("Could not read the response");
  await expect(page.locator("time")).toHaveAttribute("datetime", "2030-01-10T23:11:12Z");
  await expect(page.locator("a[download]")).toHaveCount(0);
  expect(calls.every(m => m === "GET")).toBe(true);
});

test("Muse · lost save retains the prompt and refreshes the list without resubmitting", async ({ page }) => {
  await setup(page, "en");
  let saved = 0;
  await page.route("**" + api, r => {
    if (r.request().method() === "POST") { saved++; return r.abort(); }
    return r.fulfill({ json: { account_id: "A", mode: "MOCK", connected: true, plans: saved ? [{ id: doc, prompt: ready.prompt }] : [] } });
  });
  await page.goto(view);
  const input = page.getByRole("textbox", { name: "New test prompt" });
  await input.fill(ready.prompt);
  await page.getByRole("button", { name: "Save version" }).press("Enter");
  await expect(page.getByRole("alert")).toContainText("Save not confirmed");
  await expect(page.getByRole("link", { name: ready.prompt })).toHaveAttribute("href", target);
  await expect(input).toHaveValue(ready.prompt);
  expect(saved).toBe(1);
});

test("Muse · unavailable document cannot expose cached master links", async ({ page }) => {
  await setup(page, "en");
  let reads = 0;
  await page.route("**" + api + "/*", r => ++reads === 1 ? r.fulfill({ json: ready }) :
    r.fulfill({ status: 409, json: { detail: { code: "MUSE_MASTER_CHANGED" } } }));
  await page.goto(target);
  await expect(page.locator("a[download]")).toBeVisible();
  await page.getByRole("link", { name: "All account tests" }).click();
  await expect(page.getByRole("textbox", { name: "New test prompt" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("alert")).toContainText("saved data changed");
  await expect(page.locator("a[download], a[href*='exportMaster']")).toHaveCount(0);
});

for (const language of ["ru", "en"] as const) {
  test("Muse · localized progress distinguishes a source from a finished master · " + language, async ({ page }) => {
    await setup(page, language);
    const ru = language === "ru";
    let state = "QUEUED", phase = "QUEUED";
    const methods: string[] = [];
    await page.route("**" + api + "/*", r => {
      methods.push(r.request().method());
      return r.fulfill({ json: { ...ready, state, phase, review: phase === "MASTER" ? review : null,
        master: null, operation_id: "saved-op", recheck: phase === "CHECK_REQUIRED" ? { eligible: true } : null } });
    });
    await page.setViewportSize({ width: 320, height: 820 });
    await page.goto(target);
    const live = page.locator("main [aria-live='polite']");
    await expect(live).toContainText(ru ? "В очереди" : "Queued");
    await expect(live).not.toContainText("QUEUED · QUEUED");
    phase = "MASTER";
    state = "WAITING_RESOURCE";
    await page.reload();
    await expect(live).toContainText(ru ? "Подготовка мастера" : "Preparing the master");
    await expect(page.locator("a[download]")).toHaveCount(0);
    state = "CANCELLED";
    await page.reload();
    await expect(live).toContainText(ru ? "отменено" : "cancelled");
    await expect(live).not.toContainText(ru ? "Подготовка мастера" : "Preparing the master");
    await expect(page.locator("a[download]")).toHaveCount(0);
    // Even a stale eligibility flag must not revive a cancelled operation.
    phase = "CHECK_REQUIRED";
    await page.reload();
    await expect(live).toContainText(ru ? "Автоматические проверки остановлены" : "Automatic checks stopped");
    await expect(live.getByRole("button")).toHaveCount(0);
    state = "COMPLETED";
    phase = "READY";
    await page.reload();
    await expect(live).toContainText(ru ? "Мастер не подтверждён" : "Master not verified");
    await expect(page.locator("a[download], a[href*='exportMaster']")).toHaveCount(0);
    expect(methods.every(m => m === "GET")).toBe(true);
  });
}

test("Muse · ignore an account or mode mismatch before rendering a saved prompt", async ({ page }) => {
  await setup(page, "en");
  const scopes = [
    { account_id: "B", mode: "MOCK" },
    { account_id: "A", mode: "LIVE" },
    { account_id: "A", mode: "MOCK" },
  ];
  let finishSecond!: () => void;
  const secondRead = new Promise<void>(resolve => { finishSecond = resolve; });
  const methods: string[] = [];
  await page.route("**" + api, async r => {
    const scope = scopes[methods.length];
    methods.push(r.request().method());
    if (methods.length === 2) await secondRead;
    return r.fulfill({ json: { ...scope, connected: true, plans: [{ id: doc, prompt: ready.prompt }] } });
  });
  await page.goto(view);
  const retry = page.getByRole("button", { name: "Refresh state" });
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByText(ready.prompt)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save version" })).toHaveCount(0);
  // Starting the request does not mean React has replaced the first error.
  try {
    await retry.press("Enter");
    await expect.poll(() => methods.length).toBe(2);
    await expect(page.locator("main [role=status]")).toHaveText("Loading…");
  } finally { finishSecond(); }
  await expect(page.getByRole("alert")).toContainText("saved data changed");
  await expect(retry).toBeEnabled();
  await expect(page.getByText(ready.prompt)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Save version" })).toHaveCount(0);
  await retry.press("Enter");
  await expect(page.getByRole("link", { name: ready.prompt })).toHaveAttribute("href", target);
  expect(methods).toEqual(["GET", "GET", "GET"]);
});
