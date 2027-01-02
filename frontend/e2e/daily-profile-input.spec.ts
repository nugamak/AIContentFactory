import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

async function setup(page: Page, language: "en" | "ru") {
  const fixtures = fixtureResponses();
  const writes: string[] = [];
  fixtures["/api/ui/preferences"] = { language };
  fixtures["/api/accounts"] = [
    { id: "one", slug: "gaming", name: "Gaming", status: "ACTIVE" },
    { id: "two", slug: "food", name: "Food", status: "ACTIVE" },
  ];
  for (const slug of ["gaming", "food"]) {
    const root = "/api/accounts/" + slug;
    fixtures[root + "/social"] = { mode: "MOCK", timezone: "UTC", providers: [],
      connections: [], jobs: [], existing: [], masters: [] };
    fixtures[root + "/social/daily"] = { timezone: "UTC", entries: [], source_runs: [],
      plan_options: [{ id: "plan", version: 2, name: "Story", duration_s: 15 }],
      profile: { version: 3, timezone: "UTC", enabled: false, automation: null,
        plan_id: "plan", plan_version: 2, local_time: "08:00", topics: ["Saved " + slug] } };
    fixtures[root + "/social/daily/episodes"] = { episodes: [] };
    fixtures[root + "/creative-library/documents/plan/plan"] = { version: 2, payload: { document: {
      plan: { language: "ru", ratio: "9:16", name: "Story" }, duration_s: 15,
    } } };
  }
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(req.method() + " " + path);
    return req.method() === "GET" && path in fixtures ? route.fulfill({ json: fixtures[path] })
      : route.fulfill({ status: 404, json: {} });
  });
  return { writes, topics: page.locator("#daily-topics"), hour: page.locator("#daily-hour") };
}

test("FIXTURE Social keeps Daily topics and time on collapse without restoring permissions", async ({ page }) => {
  const { writes, topics, hour } = await setup(page, "en");
  await page.goto("/a/gaming/social");
  const toggle = page.getByText("Profile, assignments and Review handoff", { exact: true });
  const enabled = page.getByLabel("Enable daily assignments", { exact: true });
  const automatic = page.locator("#daily-automatic");
  const evidence = page.getByLabel("Permission for local episode production", { exact: true });
  await toggle.press("Enter");
  await expect(topics).toHaveValue("Saved gaming");
  await topics.fill("First idea\nSecond idea");
  await hour.fill("10:45");
  await enabled.check();
  await automatic.check();
  await page.getByLabel("Editing rights").selectOption("LICENSED");
  await evidence.fill("Unsaved permission");
  await toggle.press("Enter");
  await expect(topics).toHaveCount(0);
  await toggle.press("Enter");
  await expect(automatic).not.toBeChecked();
  await expect(enabled).not.toBeChecked();
  await expect(topics).toHaveValue("First idea\nSecond idea");
  await expect(hour).toHaveValue("10:45");
  await automatic.check();
  await expect(page.getByLabel("Editing rights")).toHaveValue("OWN");
  await expect(evidence).toHaveValue("");
  expect(writes).toEqual([]);
});

test("FIXTURE Daily isolates unsaved profile input on account switches and forgets it on reload", async ({ page }) => {
  const { writes, topics, hour } = await setup(page, "ru");
  const account = page.getByRole("combobox", { name: "Текущий аккаунт", exact: true });
  await page.goto("/a/gaming/daily");
  await expect(topics).toHaveValue("Saved gaming");
  await topics.fill("Новая игра");
  await hour.fill("11:30");
  await account.selectOption("food");
  await expect(page).toHaveURL(/\/a\/food\/daily$/);
  await expect(topics).toHaveValue("Saved food");
  await expect(hour).toHaveValue("08:00");
  await topics.fill("Новый рецепт");
  await hour.fill("15:15");
  await account.selectOption("gaming");
  await expect(page).toHaveURL(/\/a\/gaming\/daily$/);
  await expect(topics).toHaveValue("Новая игра");
  await expect(hour).toHaveValue("11:30");
  await account.selectOption("food");
  await expect(topics).toHaveValue("Новый рецепт");
  await expect(hour).toHaveValue("15:15");
  await page.reload();
  await expect(topics).toHaveValue("Saved food");
  await expect(hour).toHaveValue("08:00");
  expect(writes).toEqual([]);
});

test("FIXTURE recheck Daily access before restoring input and skip a replaced profile", async ({ page }) => {
  const { writes, topics, hour } = await setup(page, "en");
  await page.goto("/a/gaming/social");
  const toggle = page.getByText("Profile, assignments and Review handoff", { exact: true });
  const daily = "**/api/accounts/gaming/social/daily";
  await toggle.press("Enter");
  await topics.fill("Unsaved gaming");
  await hour.fill("10:45");
  await toggle.press("Enter");
  await expect(topics).toHaveCount(0);

  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  await page.route(daily, async route => {
    await held;
    await route.fulfill({ status: 403, json: { detail: "Denied" } });
  }, { times: 1 });
  const read = page.waitForRequest(daily);
  await toggle.press("Enter");
  try {
    await read;
    await expect(topics).toHaveCount(0);
  } finally { release(); }
  await page.getByRole("button", { name: "Try again", exact: true }).click();
  await expect(topics).toHaveValue("Unsaved gaming");
  await expect(hour).toHaveValue("10:45");
  await toggle.press("Enter");
  await expect(topics).toHaveCount(0);
  await page.route(daily, route => route.fulfill({ json: {
    timezone: "UTC", entries: [], source_runs: [], plan_options: [],
    profile: { version: 4, timezone: "UTC", enabled: false, automation: null,
      plan_id: "plan", plan_version: 2, local_time: "09:15", topics: ["New revision"] },
  } }));
  await toggle.press("Enter");
  await expect(topics).toHaveValue("New revision");
  await expect(hour).toHaveValue("09:15");
  expect(writes).toEqual([]);
});
