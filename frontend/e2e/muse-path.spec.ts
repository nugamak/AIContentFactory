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
const offer = { model: "muse-video-2.0", duration: 15, ratio: "9:16", resolution: "720p",
  estimate_micros: 1_200_000, currency: "USD", enabled: true, request_sha256: "8".repeat(64) };
const meta = { ...ready, mode: "META", id: "b".repeat(36), job_id: "7".repeat(26), sha256: "2".repeat(64),
  estimate_micros: offer.estimate_micros, actual_micros: null, operation_id: "op_123",
  master: { id: "8".repeat(26), sha256: "9".repeat(64) } };

for (const lang of ["ru", "en"] as const) {
  test("Muse · private draft returns to the verified account only · " + lang, async ({ page }) => {
    await setup(page, lang);
    const writes: string[] = [];
    let refuse = false;
    await page.route("**/api/accounts/*/studio/muse", route => {
      const req = route.request();
      if (req.method() !== "GET") { writes.push(req.method()); return route.abort(); }
      const gaming = req.url().endsWith(api);
      return gaming && refuse ? route.fulfill({ status: 403, json: {} }) :
        route.fulfill({ json: { account_id: gaming ? "A" : "B", mode: "MOCK", connected: true, plans: [] } });
    });
    await page.goto(view);
    const change = page.locator(".muse-studio .export-heading select");
    const prompt = page.locator(".muse-studio textarea");
    const scenario = page.locator(".muse-studio .card select");
    await prompt.fill("Gaming in progress");
    await scenario.selectOption("restart");
    await change.selectOption("food");
    await expect(prompt).toHaveValue("");
    await expect(scenario).toHaveValue("normal");
    await prompt.fill("Food in progress");
    refuse = true;
    await change.selectOption("gaming");
    await expect(page.locator(".muse-studio [role=alert]")).toBeVisible();
    await expect(prompt).toHaveCount(0);
    refuse = false;
    await page.getByRole("button", { name: lang === "ru" ? "Обновить состояние" : "Refresh state" }).press("Enter");
    await expect(prompt).toHaveValue("Gaming in progress");
    await expect(scenario).toHaveValue("restart");
    await change.selectOption("food");
    await expect(prompt).toHaveValue("Food in progress");
    await page.reload();
    await expect(prompt).toHaveValue("");
    expect(writes).toEqual([]);
  });

  test("Muse · one Tab from confirmed save to explicit test · " + lang, async ({ page }) => {
    await setup(page, lang);
    await page.setViewportSize({ width: 320, height: 700 });
    const writes: string[] = [];
    await page.route("**" + api + "**", route => {
      const req = route.request(), path = new URL(req.url()).pathname;
      if (req.method() !== "GET") {
        writes.push(path);
        return route.fulfill({ json: { id: doc, payload: { account_id: "A" } } });
      }
      return route.fulfill({ json: path === api ? { account_id: "A", mode: "MOCK", connected: true, plans: [] } :
        { account_id: "A", mode: "MOCK", id: doc, prompt: ready.prompt, scenario: "normal", sha256: ready.sha256, job_id: null } });
    });
    await page.goto(view);
    const prompt = page.locator(".muse-studio textarea");
    await prompt.fill(ready.prompt);
    await page.getByRole("button", { name: lang === "ru" ? "Сохранить версию" : "Save version" }).press("Enter");
    await expect(page).toHaveURL(target);
    const start = page.getByRole("button", { name: lang === "ru" ? "Запустить тест" : "Start test" });
    await expect(start).toBeEnabled();
    await expect(page.locator(".muse-studio [aria-live=polite] > p").first()).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(start).toBeFocused();
    await page.goBack();
    await expect(prompt).toHaveValue("");
    expect(writes).toEqual([api]);
  });
}

test("Muse · private draft never follows a different server profile", async ({ page }) => {
  await setup(page, "en");
  const profiles = ["b", "c"].map(k => ({ id: k.repeat(36), mode: "MOCK", origin: "https://studio.example.invalid", model: "lab/" + k }));
  await page.route("**" + api, r => r.fulfill({ json: { account_id: "A", mode: "MOCK", connected: false, servers: profiles, plans: [] } }));
  await page.goto(view + "&server=1");
  const select = page.getByRole("combobox", { name: "Server profile" });
  const prompt = page.locator(".muse-studio textarea");
  await select.selectOption(profiles[0].id);
  await prompt.fill("For model B only");
  await select.selectOption(profiles[1].id);
  await expect(prompt).toHaveValue("");
  await select.selectOption(profiles[0].id);
  await expect(prompt).toHaveValue("For model B only");
});

for (const lost of [false, true]) test("Muse · a pending save survives return · " + (lost ? "lost reply" : "saved"), async ({ page }) => {
  await setup(page, "en");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let saves = 0, committed = false, checks = 0;
  await page.route("**/api/accounts/*/studio/muse", async route => {
    const req = route.request();
    if (req.method() !== "GET") {
      saves++;
      await gate;
      committed = true;
      if (lost) return route.abort();
      return route.fulfill({ json: { id: doc, payload: { account_id: "A" } } });
    }
    const account_id = req.url().endsWith(api) ? "A" : "B";
    const current = account_id === "A" && committed;
    if (current) checks++;
    return route.fulfill({ json: { account_id, mode: "MOCK", connected: true,
      plans: current ? [{ id: doc, prompt: ready.prompt }] : [] } });
  });
  const switchTo = page.locator(".muse-studio .export-heading select");
  const save = page.getByRole("button", { name: "Save version" });
  const prompt = page.locator(".muse-studio textarea");
  await page.goto(view);
  try {
    await prompt.fill(ready.prompt);
    await save.press("Enter");
    await expect.poll(() => saves).toBe(1);
    await switchTo.selectOption("food");
    await prompt.fill("Food draft");
    await switchTo.selectOption("gaming");
    await expect(page.getByText("Waiting for save confirmation…")).toBeVisible();
    await expect(save).toHaveCount(0);
  } finally { release(); }
  await expect(page.getByRole("link", { name: ready.prompt })).toHaveAttribute("href", target);
  await expect(prompt).toHaveValue(lost ? ready.prompt : "");
  if (lost) await expect(page.getByRole("alert")).toContainText("Save not confirmed");
  expect(checks).toBe(1);
  await expect(page).toHaveURL(view);
  await switchTo.selectOption("food");
  await expect(prompt).toHaveValue("Food draft");
  expect(saves).toBe(1);
});

async function setup(page: Page, lang: "ru" | "en") {
  await useLanguage(page, lang);
  await page.route("**/api/accounts", r => r.fulfill({ json: accounts }));
  await page.route("**/api/queue/jobs?*", r => r.fulfill({ json: { jobs: [task] } }));
  await page.route("**" + api, r => r.fulfill({ json: { account_id: "A", mode: "MOCK", connected: true, plans: [] } }));
}

for (const lang of ["ru", "en"] as const) {
  test("Muse · full saved prompt before starting a narrow test · " + lang, async ({ page }) => {
    await setup(page, lang);
    await page.setViewportSize({ width: lang === "ru" ? 320 : 390, height: 844 });
    const prompt = (lang === "ru" ? "Видео про зимний лес · вариант " : "Winter forest · cut ") + "A".repeat(72) + "02";
    await page.route("**" + api + "/" + doc, route => route.fulfill({ json: {
      ...ready, prompt, job_id: null, phase: null, state: null, review: null, master: null,
    } }));
    await page.goto(target);
    const start = page.getByRole("button", { name: lang === "ru" ? "Запустить тест" : "Start test" });
    await expect(start).toBeEnabled();
    await expect(page.getByText(lang === "ru" ? /Исходник .*720 × 1280.*мастер в Review .*1080 × 1920/ :
      /source .*720 × 1280.*master in Review .*1080 × 1920/)).toBeVisible();
    const title = page.getByRole("heading", { name: "v1 · " + prompt, exact: true }).getByText(prompt);
    await expect(title).toBeVisible();
    expect(await title.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  });
}

test("Muse · separate Meta consent pins one paid request and Queue verifies the new master", async ({ page }) => {
  await setup(page, "en");
  await page.setViewportSize({ width: 320, height: 820 });
  let enabled = false, delivered = false;
  const posts: unknown[] = [];
  await page.route("**" + api + "/**", r => {
    const req = r.request(), path = new URL(req.url()).pathname;
    if (req.method() === "POST") {
      posts.push([path, req.postDataJSON()]);
      return r.fulfill({ json: { id: meta.id, account_id: meta.account_id, job_id: meta.job_id } });
    }
    if (path === api + "/" + doc) return r.fulfill({ json: { ...ready, external_offer: { ...offer, enabled } } });
    return r.fulfill({ json: delivered ? meta : { ...meta, state: "FAILED", phase: "CHECK_REQUIRED",
      blocking_reason: "DELIVERY_UNVERIFIED", recheck: { eligible: true }, master: null } });
  });
  await page.route("**/api/queue/jobs?*", r => r.fulfill({ json: { jobs: [
    { ...task, stage: "creative.studio.muse", id: meta.job_id, state: delivered ? "COMPLETED" : "FAILED" },
  ] } }));
  await page.goto(target);
  const send = page.getByRole("button", { name: /Send to Meta.*\$1\.20/ });
  await expect(page.getByText(/External generation is disabled/)).toBeVisible();
  await page.getByText("Meta request SHA-256").click();
  await expect(page.locator("details code")).toHaveText(offer.request_sha256);
  await expect(send).toHaveCount(0);
  enabled = true;
  await page.reload();
  await expect(send).toBeDisabled();
  await page.getByRole("checkbox", { name: /one paid generation/ }).check();
  expect(posts).toHaveLength(0);
  await send.click();
  await expect(page).toHaveURL(view + "&doc=" + meta.id);
  await expect(page.getByRole("alert")).toContainText("could not be verified for Review");
  await expect(page.locator("main")).toContainText("Actual charge unconfirmed");
  await expect(page.locator("main")).not.toContainText("MOCK");
  await expect(page.locator("a[download], a[href*='exportMaster']")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Check saved ID|Start test/ })).toHaveCount(0);
  await page.getByRole("link", { name: /Queue ·/ }).click();
  const details = page.locator(".queue-job-details");
  await expect(details.getByRole("link", { name: "Meta request" })).toHaveAttribute("href", view + "&doc=" + meta.id);
  const table = page.locator(".queue-job-table");
  await expect(table.getByRole("button", { name: /Retry/ })).toHaveCount(0);
  await expect(table).not.toContainText("MOCK");
  await expect.poll(() => table.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  delivered = true;
  await page.reload();
  await expect(details.locator("a[download]")).toHaveAttribute("href",
    "/api/accounts/gaming/content-items/" + review.item_id + "/approval-renders/" + meta.master.id);
  await expect(details.locator("a[href*='exportMaster']")).toHaveAttribute("href", new RegExp("exportMaster=" + meta.master.id + "$"));
  await expect.poll(() => table.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  expect(posts).toEqual([[api + "/" + doc + "/meta", {
    sha256: ready.sha256, request_sha256: offer.request_sha256, confirmed: true,
  }]]);
});

test("Muse · wait for the in-flight rehearsal before offering a separate Meta request", async ({ page }) => {
  await setup(page, "en");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const posts: string[] = [];
  await page.route("**" + api + "**", async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") {
      posts.push(path);
      await gate;
      return route.fulfill({ json: { job_id: job } });
    }
    if (path === api) return route.fulfill({ json: { account_id: "A", mode: "MOCK", connected: true,
      plans: [{ id: doc, prompt: ready.prompt }] } });
    return route.fulfill({ json: posts.length ? { ...ready, external_offer: offer } :
      { ...ready, job_id: null, state: null, phase: null, master: null, review: null } });
  });
  const consent = page.getByRole("checkbox", { name: /one paid generation/ });
  const send = page.getByRole("button", { name: /Send to Meta/ });
  try {
    await page.goto(target);
    await page.getByRole("button", { name: "Start test" }).press("Enter");
    await expect.poll(() => posts.length).toBe(1);
    await page.getByRole("link", { name: "All account tests" }).press("Enter");
    await page.getByRole("link", { name: ready.prompt, exact: true }).press("Enter");
    await expect(page.getByText("Waiting for confirmation. No need to retry.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Queue · " + job })).toBeVisible();
    await expect(consent).toHaveCount(0);
    await expect(send).toHaveCount(0);
  } finally { release(); }
  await expect(consent).toBeVisible();
  await expect(consent).not.toBeChecked();
  await expect(send).toBeDisabled();
  expect(posts).toEqual([api + "/" + doc + "/run"]);
});

test("Muse · lost Meta response survives reload without a second send", async ({ page }) => {
  await setup(page, "ru");
  let posts = 0;
  await page.route("**" + api + "/**", r => {
    if (r.request().method() === "POST") { posts++; return r.abort(); }
    return r.fulfill({ json: { ...ready, external_offer: offer } });
  });
  await page.route("**" + api, r => r.fulfill({ json: { account_id: "A", mode: "MOCK", connected: true,
    plans: [{ id: doc, prompt: ready.prompt }, { id: meta.id, prompt: ready.prompt, external: true }] } }));
  await page.goto(target);
  await page.getByRole("checkbox", { name: /одного платного запуска/ }).check();
  await page.getByRole("button", { name: /Отправить в Meta.*1,20/ }).press("Enter");
  const warning = page.getByRole("alert").filter({ hasText: "Повторная отправка заблокирована" });
  await expect(warning).toBeVisible();
  await page.reload();
  await expect(warning).toBeVisible();
  await expect(page.getByRole("button", { name: /Отправить в Meta/ })).toHaveCount(0);
  await warning.getByRole("link").click();
  await expect(page.getByRole("link", { name: "Meta · " + ready.prompt })).toHaveAttribute("href", view + "&doc=" + meta.id);
  expect(posts).toBe(1);
});

for (const lang of ["ru", "en"] as const) {
  test("Muse · Back restores the exact job, master and document links · " + lang, async ({ page }) => {
    await setup(page, lang);
    await page.setViewportSize({ width: lang === "ru" ? 320 : 1440, height: 840 });
    const writes: string[] = [];
    await page.route("**/api/**", route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (request.method() !== "GET") {
        writes.push(path);
        return route.abort();
      }
      if (path === api + "/" + doc) return route.fulfill({ json: ready });
      if (path.endsWith("/review/inbox")) return route.fulfill({ json: { runs: [] } });
      return route.fallback();
    });
    const queue = "/queue?account=gaming&job=" + job + "&museDoc=" + doc;
    const exact = "/a/gaming/review?run=" + review.run_id + "&clip=" + review.item_id +
      "&exportEdit=" + review.edit_version_id + "&exportMaster=" + master.id;
    const fromStudio = page.locator(`main a[href="${queue}"]`);
    const details = page.locator(".queue-job-details");
    const masterLink = details.locator(`a[href="${exact}"]`);
    const saved = details.locator(`a[href="${target}"]`);
    await page.goto(target);
    await fromStudio.press("Enter");
    await masterLink.press("Enter");
    await expect(page).toHaveURL(exact);
    await expect(details).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL(queue);
    await expect(masterLink).toBeFocused();
    await page.goBack();
    await expect(page).toHaveURL(target);
    await expect(fromStudio).toBeFocused();
    await fromStudio.press("Enter");
    await saved.press("Enter");
    await expect(fromStudio).toBeVisible();
    await page.goBack();
    await expect(saved).toBeFocused();
    expect(writes).toEqual([]);
  });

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
