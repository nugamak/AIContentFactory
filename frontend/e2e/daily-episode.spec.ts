import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const checkEpisode = (dedicated: boolean) => async ({ page }: { page: Page }) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = { language: "en" };
  fixtures["/api/accounts"] = [{ slug: "gaming", name: "Gaming", id: "one", status: "ACTIVE" }];
  const root = "/api/accounts/gaming/social";
  const request = root + "/daily/episodes";
  const savedStoryboard = "/api/accounts/gaming/creative-library/documents/plan/plan";
  const starts: unknown[] = [];
  let releaseStart: () => void = () => {};
  const start = new Promise<void>(resolve => { releaseStart = resolve; });
  let state = "RUNNING";
  let reason: string | null = null;
  await page.route("**/api/**", route => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    if (path === savedStoryboard && url.searchParams.get("version") === "2") {
      return route.fulfill({ json: { version: 2, payload: { document: {
        plan: { name: "Workshop lighting", ratio: "9:16" }, duration_s: 15,
      } } } });
    }
    if (path === root + "/daily") {
      return route.fulfill({ json: { timezone: "UTC", source_runs: [], entries: [], plan_options: [],
        profile: { version: 3, enabled: true, timezone: "UTC", local_time: "08:00", plan_id: "plan",
          plan_version: 2, topics: [], automation: { rights: "OWN", evidence: "Test", captions: true, partner_banner: null } },
      } });
    }
    if (path === request && req.method() === "POST") {
      starts.push(req.postDataJSON());
      return start.then(() => route.fulfill({ json: { job_id: "episode" } }));
    }
    if (path === request) {
      return route.fulfill({ json: { episodes: starts.length ? [{ job_id: "episode", entry_id: "entry", state, reason,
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
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.goto(dedicated ? "/a/gaming/daily" : "/a/gaming/social");
  if (!dedicated) await page.getByText("Profile, assignments and Review handoff", { exact: true }).click();
  const daily = dedicated ? page.getByRole("main") : page.getByRole("region", { name: "Daily production", exact: true });
  await expect(daily.getByRole("checkbox", { name: "Build the episode automatically through Review" })).toBeChecked();
  if (dedicated) {
    const launch = daily.getByLabel("Episode to launch");
    await expect(launch).toContainText("Workshop lighting · v2");
    await expect(launch).toContainText("9:16 · 15 s");
    await expect(launch).toContainText("Local ComfyUI · Wan");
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
