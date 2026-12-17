import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const checkEpisode = (dedicated: boolean, withReference = false, changeProfile = false, linked = false, withLook = false) => async ({ page }: { page: Page }) => {
  const language = withReference ? "ru" : "en";
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = { language };
  fixtures["/api/accounts"] = [{ slug: "gaming", name: "Gaming", id: "one", status: "ACTIVE" }];
  const root = "/api/accounts/gaming/social";
  const request = root + "/daily/episodes";
  const savedStoryboard = "/api/accounts/gaming/creative-library/documents/plan/plan";
  const starts: unknown[] = [];
  const prepared: unknown[] = [];
  let templateReads = 0;
  let profile = { version: 3, enabled: true, timezone: "UTC", local_time: "08:00", plan_id: "plan",
    plan_version: 2, topics: [], automation: { rights: "OWN", evidence: "Test", captions: true, partner_banner: null },
  };
  let releaseStart: () => void = () => {};
  const start = new Promise<void>(resolve => { releaseStart = resolve; });
  let state = "RUNNING";
  let reason: string | null = null;
  await page.route("**/api/**", route => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    if (path === savedStoryboard && url.searchParams.get("version") === "2") {
      if (++templateReads === 1 && withReference) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ json: { version: 2, payload: { document: {
        plan: { name: "Workshop lighting", ratio: "9:16", language: "ru" }, duration_s: 15,
        character: { payload: { person: "fictional" } },
        shots: [0,5,10].map((start_s, index)=>({ start_s, end_s: start_s+5, operation: "direct",
          references: withReference && index === 1 ? [{ role: "character" }] : [],
        })),
      } } } });
    }
    if (path === root + "/daily") {
      return route.fulfill({ json: { timezone: "UTC", source_runs: [], entries: [], profile,
        plan_options: [{ id: "plan", version: 2, name: "Workshop lighting", duration_s: 15 }],
      } });
    }
    if (path === root + "/daily/profile" && req.method() === "PUT") {
      profile = { ...profile, automation: req.postDataJSON().automation, topics: req.postDataJSON().topics, version: 4 };
      return route.fulfill({ json: profile });
    }
    if (path === root + "/daily/prepare" && req.method() === "POST") {
      prepared.push(req.postDataJSON());
      return route.fulfill({ json: { id: "entry" } });
    }
    if (path === request && req.method() === "POST") {
      starts.push(req.postDataJSON());
      return start.then(() => route.fulfill({ json: { job_id: "episode" } }));
    }
    if (path === request) {
      return route.fulfill({ json: { episodes: starts.length ? [{ job_id: "episode", entry_id: "entry", state, reason,
        ...(withLook ? { appearance: { version: "wan-appearance/1", description: "Golden balloon" } } : {}),
        scenes: { a: "COMPLETED", b: "RUNNING", c: "QUEUED" },
        progress: state !== "COMPLETED" ? { phase: "SCENES" } : {
          phase: "READY", review: { run_id: "run", item_id: "item" }, master: "master",
        } }] : [] } });
    }
    if (path === root) {
      return route.fulfill({ json: { mode: "MOCK", timezone: "UTC", providers: [], connections: [],
        jobs: [], existing: [], masters: [] } });
    }
    return route.fulfill(path in fixtures ? { json: fixtures[path] } : { status: 404, json: {} });
  });
  if (withReference) await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript((lang)=>localStorage.setItem("aicf.lang", lang), language);
  await page.goto(dedicated ? "/a/gaming/daily" : "/a/gaming/social");
  if (!dedicated) await page.getByText("Profile, assignments and Review handoff", { exact: true }).click();
  const daily = dedicated ? page.getByRole("main") : page.getByRole("region", { name: "Daily production", exact: true });
  if (withReference) {
    const launch = daily.getByRole("button", { name: "Создать выпуск", exact: true });
    await expect(launch).toBeDisabled();
    const retry = daily.getByRole("button", { name: "Повторить загрузку раскадровки" });
    await retry.focus();
    await page.keyboard.press("Enter");
    await expect(launch).toHaveAccessibleDescription(/Wan в автоматическом Daily принимает только текст/);
    await expect(launch).toBeDisabled();
    await expect(daily.getByText(/выключите автоматическую сборку в профиле/)).toBeVisible();
    await expect(daily.getByText(/Выберите дату и создайте первый выпуск/)).toHaveCount(0);

    const auto = daily.getByRole("checkbox", { name: "Автоматически собирать выпуск до Review" });
    await daily.getByRole("link", { name: "К настройке автоматической сборки" }).focus();
    await page.keyboard.press("Enter");
    await expect(auto).toBeFocused();
    await page.keyboard.press("Space");
    await daily.getByRole("button", { name: "Сохранить профиль", exact: true }).click();
    await expect(daily.getByLabel("Задание к запуску")).toContainText("Выбираете при сборке");
    await daily.getByLabel("Дата задания · UTC").fill("2026-12-11");
    await daily.getByRole("button", { name: "Подготовить задание", exact: true }).click();
    await expect.poll(()=>prepared).toEqual([{ day: "2026-12-11", expected_version: 4 }]);
    expect(starts).toHaveLength(0);
    return;
  }
  await expect(daily.getByRole("checkbox", { name: "Build the episode automatically through Review" })).toBeChecked();
  if (dedicated) {
    const launch = daily.getByLabel("Episode to launch");
    await expect(launch).toContainText("Workshop lighting · v2");
    await expect(launch).toContainText("9:16 · 15 s");
    await expect(launch).toContainText("Local ComfyUI · Wan");
  }
  const quality = daily.getByLabel("Wan profile for all scenes");
  await expect(quality).toHaveValue("wan-gguf-144x256/1");
  if (linked) {
    await quality.selectOption("wan-linked/1");
    const save = daily.getByRole("button", { name: "Save profile", exact: true });
    await expect(save).toBeDisabled();
    await expect(daily.getByText("Enter at least one episode topic.")).toBeVisible();
    await daily.locator("#daily-topics").fill("Лиса на лесной тропе");
    const sent = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/daily/profile"));
    await save.click();
    expect((await sent).postDataJSON()).toMatchObject({
      topics: ["Лиса на лесной тропе"], automation: {continuity: "wan-linked/1", wan_profile: "wan-gguf-288x512/1"}
    });
    await expect(daily.getByLabel("Episode to launch")).toContainText("288 × 512");
    await page.reload();
    await expect(quality).toHaveValue("wan-linked/1");
    await expect(daily.locator("#daily-topics")).toHaveValue("Лиса на лесной тропе");
    await quality.selectOption("wan-linked/2");
    await daily.getByText("Reproducing a Qwen script").click();
    const seed = daily.locator("#daily-writer-seed");
    await expect(seed).toHaveValue("");
    await seed.fill("2147483648");
    await expect(save).toBeDisabled();
    await seed.fill("0");
    const updated = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/daily/profile"));
    await save.click();
    expect((await updated).postDataJSON().automation).toMatchObject({continuity:"wan-linked/2", writer_seed:0});
    await expect(save).toBeDisabled();
    await page.reload();
    await expect(quality).toHaveValue("wan-linked/2");
    await expect(seed).toHaveValue("0");
    await quality.selectOption("wan-linked/3");
    await expect(daily.getByText(/Pronunciation hints affect only the Denis voice/)).toBeVisible();
    const moving = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/daily/profile"));
    await save.click();
    expect((await moving).postDataJSON().automation).toMatchObject({
      continuity:"wan-linked/3", writer_seed:0, wan_profile:"wan-gguf-288x512/1"
    });
    await expect(save).toBeDisabled();
    await page.reload();
    await expect(quality).toHaveValue("wan-linked/3");
    await expect(seed).toHaveValue("0");
    await expect(daily.locator("#daily-look")).toHaveCount(0);
    await quality.selectOption("wan-linked/4");
    await expect(daily.getByText(/Piper checks each line before video generation/)).toBeVisible();
    const smooth = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/daily/profile"));
    await save.click();
    expect((await smooth).postDataJSON().automation).toMatchObject({
      continuity:"wan-linked/4", writer_seed:0, wan_profile:"wan-gguf-288x512/1"
    });
    await expect(save).toBeDisabled();
    await page.reload();
    await expect(quality).toHaveValue("wan-linked/4");
    if (withLook) {
      const field = daily.getByLabel("Appearance for this episode (optional)");
      const create = daily.getByRole("button", { name: "Create episode", exact: true });
      await field.fill("Лиса");
      await expect(create).toBeDisabled();
      await daily.getByLabel("Production day · UTC").fill("2026-12-16");
      await expect(field).toHaveValue("");
      await field.fill(" Golden  balloon ");
      await create.click();
      releaseStart();
      await expect(daily.getByText("Appearance · Golden balloon")).toBeVisible();
      expect(starts).toEqual([{day:"2026-12-16", expected_version:4, appearance:"Golden balloon"}]);
      expect(profile.automation).not.toHaveProperty("appearance");
      await page.reload();
      await expect(field).toHaveValue("");
      await expect(daily.getByText("Appearance · Golden balloon")).toBeVisible();
      return;
    }
    await expect(seed).toHaveValue("0");
    await quality.selectOption("wan-linked/1");
    await expect(seed).toHaveCount(0);
    const reverted = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/daily/profile"));
    await save.click();
    expect((await reverted).postDataJSON().automation).not.toHaveProperty("writer_seed");
    expect(starts).toHaveLength(0);
    return;
  }
  if (changeProfile) {
    await quality.selectOption("wan-gguf-288x512/1");
    await expect(daily.getByLabel("Episode to launch")).toContainText("144 × 256");
    await daily.getByRole("button", { name: "Save profile", exact: true }).click();
    await expect(daily.getByLabel("Episode to launch")).toContainText("288 × 512");
    await page.reload();
    await expect(quality).toHaveValue("wan-gguf-288x512/1");
    expect(starts).toHaveLength(0);
    return;
  }
  await daily.getByLabel("Production day · UTC").fill("2026-12-11");
  const button = daily.getByRole("button", { name: "Create episode", exact: true });
  try {
    await button.focus();
    await page.keyboard.press("Enter");
    await expect(button).toBeDisabled();
    await page.keyboard.press("Enter");
    await expect.poll(() => starts.length).toBe(1);
    expect(starts).toEqual([{ day: "2026-12-11", expected_version: 3 }]);
  } finally {
    releaseStart();
  }
  const link = daily.getByRole("link", { name: "Open episode in Review", exact: true });
  await expect(daily.getByText("Technically verified shots 1 / 3")).toBeVisible();
  await expect(daily.getByRole("link", { name: "Open job queue" })).toHaveAttribute("href", "/queue?account=gaming");
  await expect(link).toHaveCount(0);
  if (dedicated) {
    state = "WAITING_RESOURCE";
    reason = "EPISODE_LOCAL_GPU_REQUIRED";
    await expect(daily.getByText(/Waiting for a GPU\. Check the GPU worker/)).toBeVisible();
    await expect(link).toHaveCount(0);
    reason = null;
  }
  state = "COMPLETED";
  await expect(link).toHaveAttribute("href", "/a/gaming/review?run=run&clip=item");
};

test("FIXTURE Social Hub Daily starts one episode and links its exact Review item", checkEpisode(false));
test("FIXTURE the dedicated Daily page starts one episode and links its exact Review item", checkEpisode(true));
test("FIXTURE a storyboard with references guides the operator to manual assembly", checkEpisode(true, true));

test("Daily pins the selected local Wan preset only on save and restores it", checkEpisode(true, false, true));

test("FIXTURE Daily pins an optional appearance only to the launched episode", checkEpisode(true, false, false, true, true));

test("Daily linked schedule requires a topic and persists without manual start", checkEpisode(true, false, false, true));
