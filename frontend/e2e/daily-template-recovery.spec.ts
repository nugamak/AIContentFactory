import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

const root = "/api/accounts/gaming/social";
const day = "2026-03-19";
const pin = { plan_id: "72a8a99d-c492-4143-8db0-316f254dec6f", plan_version: 2, plan_sha256: "a".repeat(64) };
const entry = {
  ...pin, id: "assignment", day, stage: "PLANNED", plan_name: "Workshop",
  brief: { launch_origin: "LOCAL_TEMPLATE", cast: [], shots: [] },
};

for (const language of ["ru", "en"] as const) {
  for (const mode of ["lost reply", "not delivered", "back while pending"] as const) {
    const delivered = mode === "lost reply";
    const status = delivered ? 403 : 503;
    test(`Daily template ${language}: ${mode}`, async ({ page }) => {
      const ru = language === "ru";
      if (ru) await page.setViewportSize({ width: 320, height: 760 });
      const fixtures = fixtureResponses();
      fixtures["/api/ui/preferences"] = { language };
      fixtures["/api/accounts"] = [{ slug: "gaming", name: "Gaming", id: "one", status: "ACTIVE" }];
      fixtures[root] = { mode: "MOCK", timezone: "UTC", providers: [], connections: [], jobs: [], existing: [], masters: [] };
      const posts: unknown[] = [];
      const reads: string[] = [];
      let saved = false;
      let release!: () => void;
      const wait = new Promise<void>(resolve => { release = resolve; });
      await page.route("**/api/**", async route => {
        const request = route.request();
        const { pathname, searchParams } = new URL(request.url());
        if (pathname === root + "/daily") {
          return route.fulfill({ json: { timezone: "UTC", profile: null, entries: saved ? [entry] : [], plan_options: [] } });
        }
        if (pathname === root + "/daily/template-preflight") {
          const selectedDay = searchParams.get("day")!;
          reads.push(selectedDay);
          if (reads.length === 2 && mode !== "back while pending") return route.fulfill({ status, json: { detail: "Internal failure" } });
          return route.fulfill({ json: {
            day: selectedDay,
            plan: { id: pin.plan_id, version: 2, sha256: pin.plan_sha256, name: "Workshop", ratio: "9:16",
              duration_s: 15, shot_count: 3, template: { id: "workshop", version: 1 } },
            provider: { id: "ffmpeg-local", resource: "CPU", readiness: "FILES_FOUND" },
            cost: { provider_charge_micros: 0, external_calls: false }, blocker: null,
            preflight_sha256: reads.length === 1 ? "b".repeat(64) : "c".repeat(64),
            entry: selectedDay === "2026-03-21" ? { ...entry, day: selectedDay, plan_version: 1 }
              : selectedDay === day && saved ? entry : null,
          } });
        }
        if (pathname === root + "/daily/template-prepare" && request.method() === "POST") {
          posts.push(request.postDataJSON());
          if (mode === "back while pending") {
            await wait;
            saved = true;
            return route.fulfill({ json: entry });
          }
          saved = delivered || posts.length > 1;
          return posts.length === 1 ? route.abort("connectionreset") : route.fulfill({ json: entry });
        }
        return route.fulfill(pathname in fixtures ? { json: fixtures[pathname] } : { status: 404, json: {} });
      });
      await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
      await page.goto(`/a/gaming/daily?template=${pin.plan_id}&version=2&plan_sha256=${pin.plan_sha256}&day=${day}`);
      const date = page.getByLabel(ru ? /Дата задания шаблона/ : /Template assignment date/);
      const checked = page.getByLabel(ru ? "Проверенная версия плана" : "Checked storyboard version");
      const prepare = page.getByRole("button", { name: ru ? "Подготовить задание из шаблона" : "Prepare template assignment" });
      const check = page.getByRole("button", { name: ru ? "Проверить ещё раз" : "Check again" });
      const open = page.getByRole("link", { name: ru ? "Открыть задание шаблона" : "Open template assignment" });
      const row = page.locator("#daily-entry-assignment");
      await expect(checked).toContainText("Workshop · v2");
      await prepare.focus();
      await page.keyboard.press("Enter");
      if (mode === "back while pending") {
        try {
          await expect.poll(() => posts.length).toBe(1);
          await expect(prepare).toBeDisabled();
          await expect(date).toBeDisabled();
          await page.getByRole("link", { name: ru ? "Открыть обычный Daily" : "Open the Daily workspace" }).press("Enter");
          await expect(page).toHaveURL("/a/gaming/daily");
          // The URL changes before React commits the workspace. Back must exercise a new observer.
          await expect(page.locator(".social-daily > .social-grid")).toBeVisible();
          await expect(date).toHaveCount(0);
          await page.goBack();
          await expect(date).toBeVisible();
          await expect(page.getByText(ru ? "Подготовка задания…" : "Preparing assignment…")).toBeVisible();
          await expect(prepare).toHaveCount(0);
          await expect(date).toBeDisabled();
          expect(reads).toEqual([day]);
        } finally { release(); }
        await expect(open).toBeVisible();
        await expect(row).toContainText(day);
        expect(posts).toHaveLength(1);
        return;
      }
      await expect(check).toBeVisible();
      expect(await prepare.count()).toBe(0);
      await expect(check).toBeFocused();
      await expect(page.getByRole("alert")).not.toContainText("factory serve");
      expect(posts).toEqual([{ ...pin, day, preflight_sha256: "b".repeat(64) }]);
      expect(reads).toEqual([day]);

      await page.keyboard.press("Enter");
      await expect(page.getByRole("alert")).toContainText(ru ? /Не удалось проверить/ : /Could not check/);
      await expect(checked).toHaveCount(0);
      await expect(open).toHaveCount(0);
      await expect(row).toHaveCount(0);
      await expect(prepare).toHaveCount(0);
      await expect(check).toBeFocused();
      expect(posts).toHaveLength(1);
      await page.keyboard.press("Enter");
      if (!delivered) {
        await expect(prepare).toBeFocused();
        expect(posts).toHaveLength(1);
        await page.keyboard.press("Enter");
      }
      await expect(open).toBeFocused();
      await expect(open).toHaveAttribute("href", "#daily-entry-assignment");
      await expect(row).toContainText(day);
      expect(reads).toEqual([day, day, day]);
      if (!delivered) expect(posts[1]).toEqual({ ...pin, day, preflight_sha256: "c".repeat(64) });
      await date.focus();
      await date.fill("2026-03-20");
      await expect(prepare).toBeEnabled();
      await expect(date).toBeFocused();
      await expect(date).toHaveValue("2026-03-20");
      await expect(row).toHaveCount(0);
      await expect(open).toHaveCount(0);
      await date.fill("2026-03-21");
      await expect(page.getByRole("alert")).toContainText(ru ? /Не удалось проверить/ : /Could not check/);
      await expect(checked).toHaveCount(0);
      await expect(row).toHaveCount(0);
      await expect(open).toHaveCount(0);
      await expect(prepare).toHaveCount(0);
      expect(posts).toHaveLength(delivered ? 1 : 2);
    });
  }
}

for (const lost of [false, true]) test("The template card rechecks the master · " + (lost ? "lost binding response" : "after binding"), async ({ page }) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = { language: "en" };
  fixtures["/api/accounts"] = [{ slug: "gaming", name: "Gaming", id: "one", status: "ACTIVE" }];
  const master = { item_id: "clip", edit_id: "v1", decision_id: "d1", artifact_id: "m1", sha256: "d".repeat(64), rights_version: 1 };
  const writes: unknown[] = [];
  let reads = 0;
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") {
      writes.push([req.method(),path,req.postDataJSON()]);
      return lost ? route.abort("connectionreset") : route.fulfill({ json: {} });
    }
    const row = { ...entry, run_id: "run", stage: writes.length ? "MASTER_BOUND" : "IN_REVIEW", master: writes.length ? master : null };
    if (path === root) return route.fulfill({ json: { mode: "MOCK", timezone: "UTC", providers: [], connections: [],
      jobs: [], existing: [], masters: [{ ...master, run_id: "run", label: "Approved cut", duration_us: 15000000, rights_class: "OWN" }] } });
    if (path === root + "/daily") return route.fulfill({ json: { timezone: "UTC", profile: null, entries: [row], plan_options: [], source_runs: [] } });
    if (path === root + "/daily/template-preflight") {
      reads++;
      return route.fulfill({ json: { day, entry: row,
        plan: { id: pin.plan_id, version: 2, sha256: pin.plan_sha256, name: "Workshop", ratio: "9:16",
          duration_s: 15, shot_count: 3, template: { id: "workshop", version: 1 } },
        provider: { id: "ffmpeg-local", resource: "CPU", readiness: "FILES_FOUND" },
        cost: { provider_charge_micros: 0, external_calls: false }, blocker: null, preflight_sha256: "b".repeat(64) } });
    }
    return route.fulfill(path in fixtures ? { json: fixtures[path] } : { status: 404, json: {} });
  });
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.goto(`/a/gaming/daily?template=${pin.plan_id}&version=2&plan_sha256=${pin.plan_sha256}&day=${day}`);
  const card = page.locator("#daily-entry-assignment");
  const select = card.getByLabel("Approved master for this run");
  await select.selectOption({ index: 1 });
  await card.getByRole("button", { name: "Bind approved master" }).press("Enter");
  await expect(card).toContainText("Review decision pinned");
  await expect(select).toHaveCount(0);
  await expect(card.getByText(master.sha256, { exact: true })).toBeVisible();
  if (lost) await expect(page.getByRole("alert")).toContainText("Binding was not confirmed");
  expect(reads).toBe(2);
  expect(writes).toEqual([["POST", root + "/daily/entries/assignment/bind-master", master]]);
});
