import { expect, test, type Page } from "@playwright/test";
import { useLanguage } from "./lang";

const api = "/api/accounts/gaming/studio/muse";
const muse = "/a/gaming/workflow-studio?view=muse";
const server = muse + "&server=1";
const doc = "a".repeat(36);
const target = server + "&doc=" + doc;
const scope = { account_id: "A", mode: "MOCK", connected: false };
const profile = { id: "b".repeat(36), mode: "MOCK", origin: "https://studio.example.invalid:8443", model: "lab/my-video.1" };
const other = { ...profile, id: "c".repeat(36), model: "lab/other" };
const plan = { ...scope, id: doc, server: profile, prompt: "Offline take", scenario: "normal", sha256: "1".repeat(64) };
const task = {
  id: "1".repeat(26), account_id: "A", stage: "creative.studio.muse_mock", resource_class: "CPU",
  state: "COMPLETED", attempts: 1, max_attempts: 4, result: null, last_error: null,
  created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z",
};
const review = { run_id: "2".repeat(26), item_id: "3".repeat(26), edit_version_id: "4".repeat(26) };
const master = { id: "5".repeat(26), sha256: "6".repeat(64) };
const ready = { ...plan, job_id: task.id, phase: "READY", state: task.state, review, master };

async function setup(page: Page, lang: "ru" | "en") {
  await useLanguage(page, lang);
  await page.route("**/api/accounts", r => r.fulfill({ json: [
    { id: "A", name: "Gaming", slug: "gaming", status: "ACTIVE" },
    { id: "B", name: "Food", slug: "food", status: "ACTIVE" },
  ] }));
  await page.route("**/api/accounts/food/studio/muse", r => r.fulfill({
    json: { ...scope, account_id: "B", plans: [], servers: [] },
  }));
  await page.route("**/api/queue/jobs?*", r => r.fulfill({ json: { jobs: [task] } }));
}

for (const lang of ["ru", "en"] as const) {
  test("Studio · ID conflict, confirmed server rejection and invalid video survive reload · " + lang, async ({ page }) => {
    await setup(page, lang);
    const ru = lang === "ru";
    const methods: string[] = [];
    const failed = { ...plan, job_id: task.id, state: "FAILED", last_error: "private fixture detail" };
    const conflict = { ...failed, phase: "OUTCOME_UNKNOWN", blocking_reason: "OPERATION_CONFLICT" };
    const rejection = { ...failed, phase: "CHECK_REQUIRED", blocking_reason: "PROVIDER_REJECTED", operation_id: "video_saved" };
    const invalid = { ...rejection, blocking_reason: "MEDIA_INVALID" };
    let answer: object = conflict;
    await page.route("**" + api + "/**", r => {
      methods.push(r.request().method());
      return r.fulfill({ json: answer });
    });
    const notice = page.getByRole("alert");
    const blocked = ru ? "Повторная отправка заблокирована." : "Resubmission is blocked.";
    const ambiguous = ru ? "Не удалось однозначно связать ID операции с заданием." :
      "The operation ID could not be matched to a single job.";
    const refused = ru ? "Симулятор сервера отклонил запрос." : "The server simulator rejected the request.";
    const mismatch = ru ? "Полученное видео не прошло проверку. Мастер не создан." :
      "The received video failed validation. No master was created.";
    for (const [data, message] of [[conflict, ambiguous], [rejection, refused], [invalid, mismatch],
      [{ ...invalid, server: undefined }, mismatch]] as const) {
      answer = data;
      await page.goto(target);
      await expect(notice).toHaveText(message + " " + blocked);
      await page.reload();
      await expect(notice).toHaveText(message + " " + blocked);
      await expect(page.getByRole("link", { name: "Queue · " + task.id })).toBeVisible();
      await expect(page.locator("main")).not.toContainText(/private fixture detail|Automatic checks stopped|Автоматические проверки остановлены/);
      await expect(page.getByRole("button", { name: /Запустить тест|Start test|Проверить сохранённый ID|Check saved ID/ })).toHaveCount(0);
      await expect(page.locator("a[download], a[href*='exportMaster']")).toHaveCount(0);
    }
    // A legacy record or a Muse receipt cannot confirm rejection by the server simulator.
    for (const extra of [{ blocking_reason: undefined }, { server: undefined }]) {
      answer = { ...rejection, ...extra };
      await page.reload();
      await expect(page.getByText(/Automatic checks stopped|Автоматические проверки остановлены/)).toBeVisible();
      await expect(notice).toHaveCount(0);
    }
    expect(methods.length).toBeGreaterThanOrEqual(6);
    expect(methods.every(method => method === "GET")).toBe(true);
  });

  test("My server · reopen the right saved test from Studio with identical prompts · " + lang, async ({ page }) => {
    await setup(page, lang);
    await page.setViewportSize({ width: 320, height: 844 });
    const ru = lang === "ru";
    const alternative = { ...other, model: profile.model, origin: "https://second.example.invalid" };
    const otherDoc = "d".repeat(36);
    const calls: string[] = [];
    const external: string[] = [];
    await page.route("https://*.example.invalid*/**", r => { external.push(r.request().url()); return r.abort(); });
    await page.route("**" + api + "**", r => {
      const request = r.request();
      const path = new URL(request.url()).pathname;
      calls.push(request.method() + " " + path);
      if (path === api + "/" + doc) return r.fulfill({ json: ready });
      if (path !== api) return r.abort();
      return r.fulfill({ json: { ...scope, servers: [alternative, profile], plans: [
        { id: otherDoc, prompt: plan.prompt, server_id: alternative.id },
        { id: doc, prompt: plan.prompt, server_id: profile.id },
        { id: "e".repeat(36), prompt: "Muse only" },
        { id: "f".repeat(36), prompt: "Missing profile", server_id: "1".repeat(36) },
      ] } });
    });

    await page.goto(target);
    await expect(page.locator("a[download]")).toBeVisible();
    await page.locator(".muse-studio nav").getByRole("link", { name: "Workflow Studio" }).press("Enter");
    const home = page.locator(".wf-intro");
    const go = home.getByRole("link", { name: ru ? "Мой сервер · MOCK" : "My server · MOCK" });
    await expect(home.getByRole("link", { name: "Muse Video 2 · MOCK" })).toHaveAttribute("href", "?view=muse");
    await expect(go).toHaveAttribute("href", "?view=muse&server=1");
    await go.press("Enter");
    await expect(page).toHaveURL(server);
    const saved = page.getByRole("link", { name: plan.prompt + " " + profile.model + " · " + profile.origin, exact: true });
    await expect(saved).toHaveAttribute("href", target);
    await page.reload();
    await page.getByRole("combobox", { name: /Профиль сервера|Server profile/ }).selectOption(alternative.id);
    await expect(page.getByRole("link", { name: plan.prompt + " " + alternative.model + " · " + alternative.origin, exact: true }))
      .toHaveAttribute("href", server + "&doc=" + otherDoc);
    await expect(page.getByRole("link", { name: "Missing profile" }))
      .toContainText(ru ? "Профиль отсутствует в списке" : "Profile not listed");
    await expect(page.getByText("Muse only")).toHaveCount(0);
    await saved.press("Enter");
    await expect(page).toHaveURL(target);
    await expect(page.locator("a[download]")).toBeVisible();
    await expect(page.locator(".muse-studio")).toContainText(profile.origin);
    await expect(page.locator(".muse-studio")).not.toContainText(alternative.origin);
    expect(calls).toEqual(["GET " + api + "/" + doc, "GET " + api, "GET " + api, "GET " + api + "/" + doc]);
    expect(external).toEqual([]);
  });

  test("My server · offline profile through Queue to the exact Review master · " + lang, async ({ page }) => {
    await setup(page, lang);
    const ru = lang === "ru";
    const label = ru ? "Мой сервер" : "My server";
    const posts: unknown[] = [];
    const external: string[] = [];
    await page.route("https://*.example.invalid*/**", r => { external.push(r.request().url()); return r.abort(); });
    await page.route("**" + api + "**", r => {
      const request = r.request();
      const path = new URL(request.url()).pathname;
      if (request.method() === "POST") {
        posts.push([path, request.postDataJSON()]);
        if (path === api + "/server") return r.fulfill({ json: { account_id: "A", server: profile } });
        if (path === api) return r.fulfill({ json: { id: doc, payload: { account_id: "A", server_id: profile.id } } });
        return r.fulfill({ json: { job_id: task.id } });
      }
      if (path === api + "/" + doc)
        return r.fulfill({ json: posts.length === 3 ? ready : { ...plan, job_id: null } });
      return r.fulfill({ json: { ...scope, servers: posts.length ? [other, profile] : [],
        plans: [{ id: "d".repeat(36), prompt: "Muse only" },
          ...(posts.length >= 2 ? [{ id: doc, prompt: plan.prompt, server_id: profile.id }] : [])] } });
    });
    await page.goto("/providers");
    await page.getByRole("link", { name: label + " · Gaming" }).click();
    await expect(page).toHaveURL(server);
    await expect(page.getByRole("heading", { name: label })).toBeVisible();
    const rehearsal = page.getByText(ru ? /без сети и ключей/ : /Offline simulation without keys/);
    await expect(rehearsal).toBeVisible();
    await expect(rehearsal).toContainText(ru ? /Исходник .*720 × 1280.*мастер в Review .*1080 × 1920/ :
      /source .*720 × 1280.*master in Review .*1080 × 1920/);
    const address = page.getByRole("textbox", { name: /Адрес сервера|Server address/ });
    const model = page.getByRole("textbox", { name: /ID модели|Model ID/ });
    const create = page.getByRole("button", { name: /Сохранить профиль|Save profile/ });
    await expect(address).toHaveValue("https://video.example.invalid");
    await expect(model).toHaveValue("demo/video-v1");
    for (const bad of ["http://studio.example.invalid", "https://127.0x1", "https://user@studio.example.invalid", profile.origin + "/api", profile.origin + "?k=test"]) {
      await address.fill(bad);
      await expect(create).toBeDisabled();
    }
    await address.fill(profile.origin);
    await model.fill("../other");
    await expect(create).toBeDisabled();
    await model.fill(profile.model);
    await create.press("Enter");
    const picker = page.getByRole("combobox", { name: /Профиль сервера|Server profile/ });
    await expect(picker).toHaveValue(profile.id);
    await picker.selectOption(other.id);
    await expect(page.getByText(other.model, { exact: true })).toBeVisible();
    await picker.selectOption(profile.id);
    await page.getByRole("textbox", { name: /Описание нового теста|New test prompt/ }).fill(plan.prompt);
    await page.getByRole("button", { name: /Сохранить версию|Save version/ }).click();
    await expect(page).toHaveURL(target);
    await page.getByRole("button", { name: /Запустить тест|Start test/ }).click();
    await page.getByRole("link", { name: /Queue ·/ }).click();
    await page.reload();
    const details = page.locator(".queue-job-details");
    await expect(details).toContainText(label + " · MOCK");
    await expect(details).toContainText(profile.origin);
    await expect(details).toContainText(profile.model);
    await expect(details.locator("a[href*='exportMaster']")).toHaveAttribute("href", "/a/gaming/review?run=" + review.run_id +
      "&clip=" + review.item_id + "&exportEdit=" + review.edit_version_id + "&exportMaster=" + master.id);
    const back = details.getByRole("link", { name: /Сохранённый тест|Saved test/ });
    await expect(back).toHaveAttribute("href", target);
    await back.click();
    await expect(page.getByText(profile.origin, { exact: true })).toBeVisible();
    await page.getByRole("link", { name: /Тесты сервера|Server tests/ }).click();
    await expect(page.getByRole("link", { name: plan.prompt })).toHaveAttribute("href", target);
    await expect(page.getByText("Muse only")).toHaveCount(0);
    await page.goto(muse);
    await expect(page.getByRole("link", { name: "Muse only" })).toBeVisible();
    await expect(page.getByText(plan.prompt)).toHaveCount(0);
    expect(posts).toEqual([
      [api + "/server", { origin: profile.origin, model: profile.model }],
      [api, { prompt: plan.prompt, scenario: plan.scenario, server_id: profile.id }],
      [api + "/" + doc + "/run", { sha256: plan.sha256, confirmed: true }],
    ]);
    expect(external).toEqual([]);
  });
}

test("My server · a late profile response cannot cross an account switch", async ({ page }) => {
  await setup(page, "en");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  await page.route("**" + api, r => r.fulfill({ json: { ...scope, servers: [], plans: [] } }));
  await page.route("**" + api + "/server", async r => {
    await gate;
    await r.fulfill({ json: { account_id: "A", server: profile } });
  });
  await page.goto(server);
  const address = page.getByRole("textbox", { name: "Server address" });
  await address.fill(profile.origin);
  await page.getByRole("textbox", { name: "Model ID" }).fill(profile.model);
  const response = page.waitForResponse(r => r.url().endsWith(api + "/server"));
  const save = page.getByRole("button", { name: "Save profile" });
  await save.click();
  try {
    await expect(save).toBeDisabled();
    await page.getByRole("combobox", { name: "Account", exact: true }).selectOption("food");
    await expect(page).toHaveURL("/a/food/workflow-studio?view=muse&server=1");
    await expect(address).toHaveValue("https://video.example.invalid");
  } finally { release(); }
  await (await response).finished();
  await expect(page.getByRole("combobox", { name: "Server profile" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Model ID" })).toHaveValue("demo/video-v1");
  await expect(page).toHaveURL("/a/food/workflow-studio?view=muse&server=1");
});

test("My server · a saved document determines the provider and an invalid profile blocks both views", async ({ page }) => {
  await setup(page, "en");
  let answer: object = { ...plan, job_id: task.id, state: "FAILED", phase: "OUTCOME_UNKNOWN" };
  const methods: string[] = [];
  await page.route("**" + api + "/*", r => {
    methods.push(r.request().method());
    return r.fulfill({ json: answer });
  });
  await page.goto(muse + "&doc=" + doc);
  await expect(page.getByRole("alert")).toContainText("Your server was never contacted");
  await expect(page.getByRole("heading", { name: "My server" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Server tests" })).toHaveAttribute("href", server);
  answer = { ...ready, server: { ...profile, mode: "LIVE" } };
  for (const path of [target, "/queue?account=gaming&job=" + task.id + "&museDoc=" + doc]) {
    await page.goto(path);
    await expect(page.locator("main [role=alert]")).toBeVisible();
    await expect(page.locator("main")).not.toContainText(profile.origin);
    await expect(page.locator("a[download], a[href*='exportMaster']")).toHaveCount(0);
  }
  expect(methods.every(method => method === "GET")).toBe(true);
});
