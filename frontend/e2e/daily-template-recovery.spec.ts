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

for (const scenario of ["saved", "lost reply", "lost replacement", "not delivered", "other decision", "other rights", "read denied", "date return"] as const)
test("The template card rechecks the master · " + scenario, async ({ page }) => {
  const ru = scenario === "lost replacement" || scenario === "other rights" || scenario === "read denied";
  const language = ru ? "ru" : "en";
  await page.setViewportSize({ width: ru ? 320 : 1440, height: 900 });
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = { language };
  fixtures["/api/accounts"] = [{ slug: "gaming", name: "Gaming", id: "one", status: "ACTIVE" }];
  const master = { item_id: "clip", edit_id: "v1", decision_id: "d1", artifact_id: "m1", sha256: "d".repeat(64), rights_version: 1 };
  const previous = { ...master, decision_id: "d0" };
  const approved = { ...master, run_id: "run", label: "Approved cut", duration_us: 15000000, rights_class: "OWN" };
  const alternate = { ...approved, item_id: "clip2", artifact_id: "m2", decision_id: "d2", label: "Second cut" };
  const replacement = scenario === "lost replacement";
  const saved = scenario === "not delivered" ? null
    : scenario === "other decision" ? previous
    : scenario === "other rights" ? { ...master, rights_version: 2 } : master;
  const writes: unknown[] = [];
  let reads = 0;
  let deliver!: () => void, releaseRead!: () => void;
  const pendingWrite = new Promise<void>(resolve => { deliver = resolve; });
  const pendingRead = new Promise<void>(resolve => { releaseRead = resolve; });
  let committed = false;
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") {
      writes.push([req.method(),path,req.postDataJSON()]);
      if (scenario === "date return") return pendingWrite.then(() => {
        committed = true;
        return route.abort("connectionreset");
      });
      return scenario === "saved" ? route.fulfill({ json: {} }) : route.abort("connectionreset");
    }
    const pinned = scenario === "date return" ? (committed ? master : null) : writes.length ? saved : replacement ? previous : null;
    const row = { ...entry, run_id: "run", stage: pinned ? "MASTER_BOUND" : "IN_REVIEW", master: pinned };
    if (path === root) return route.fulfill({ json: { mode: "MOCK", timezone: "UTC", providers: [], connections: [],
      jobs: [], existing: [], masters: [approved, { ...alternate, decision_id: undefined, label: "Incomplete cut" },
        ...(scenario === "date return" ? [alternate] : [])] } });
    // History and template snapshots are independent. Never infer the template pin from the list.
    if (path === root + "/daily") return route.fulfill({ json: { timezone: "UTC", profile: null,
      entries: writes.length ? [{ ...row, stage: "MASTER_BOUND", master }] : [], plan_options: [], source_runs: [] } });
    if (path === root + "/daily/template-preflight") {
      reads++;
      if (scenario === "read denied" && reads === 2) return route.fulfill({ status: 403, json: {} });
      const currentDay = new URL(req.url()).searchParams.get("day");
      const response = { json: { day: currentDay, entry: currentDay === day ? row : null,
        plan: { id: pin.plan_id, version: 2, sha256: pin.plan_sha256, name: "Workshop", ratio: "9:16",
          duration_s: 15, shot_count: 3, template: { id: "workshop", version: 1 } },
        provider: { id: "ffmpeg-local", resource: "CPU", readiness: "FILES_FOUND" },
        cost: { provider_charge_micros: 0, external_calls: false }, blocker: null, preflight_sha256: "b".repeat(64) } };
      if (scenario === "date return" && reads === 3) return pendingRead.then(() => route.fulfill(response));
      return route.fulfill(response);
    }
    return route.fulfill(path in fixtures ? { json: fixtures[path] } : { status: 404, json: {} });
  });
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  await page.goto(`/a/gaming/daily?template=${pin.plan_id}&version=2&plan_sha256=${pin.plan_sha256}&day=${day}`);
  const card = page.locator("#daily-entry-assignment");
  const select = card.getByLabel(ru ? "Одобренный мастер этого прогона" : "Approved master for this run");
  await expect(select.getByRole("option", { name: /Approved cut/ })).toHaveCount(1);
  await expect(select.getByRole("option", { name: /Incomplete cut/ })).toHaveCount(0);
  await select.selectOption({ index: 1 });
  const bind = replacement ? "Заменить закреплённый мастер" : ru ? "Привязать одобренный мастер" : "Bind approved master";
  await card.getByRole("button", { name: bind }).press("Enter");
  const alert = page.locator(".social-daily").getByRole("alert");
  if (scenario === "date return") {
    try {
      await expect.poll(() => writes.length).toBe(1);
      const date = page.getByLabel(/Template assignment date/);
      await date.fill("2026-03-20");
      await expect(page.getByRole("button", { name: "Prepare template assignment" })).toBeVisible();
      await date.fill(day);
      await expect.poll(() => reads).toBe(3);
      deliver();
      // The pending read started before the write and has no cached entry to match by id.
      await expect.poll(() => reads).toBe(4);
    } finally { deliver(); releaseRead(); }
  }
  if (scenario === "read denied") {
    await expect(alert).toContainText("Не удалось проверить");
    await expect(card).toHaveCount(0);
    await page.getByRole("button", { name: "Проверить ещё раз" }).press("Enter");
  }
  if (saved) {
    await expect(card).toContainText(ru ? "Сохранено решение Review" : "Review decision pinned");
    await expect(card.getByText(master.sha256, { exact: true })).toBeVisible();
  }
  if (saved === master) {
    if (scenario !== "date return") await expect(select).toHaveCount(0);
    const confirmed = card.getByRole("status").filter({
      hasText: ru ? "Выбранный мастер закреплён" : "Selected master pinned",
    });
    if (scenario !== "saved") await expect(confirmed).toBeVisible();
    await expect(alert).toHaveCount(0);
    if (scenario === "date return") {
      await select.selectOption({ index: 1 });
      await expect(confirmed).toHaveCount(0);
      await expect(card.getByRole("button", { name: "Replace pinned master" })).toBeEnabled();
    }
  } else {
    await expect(alert).toContainText(!saved ? "Binding was not confirmed" : ru ? "Сохранённые данные отличаются" : "The saved details differ");
    await expect(select).toBeVisible();
    await expect(card.getByRole("button", { name: /мастер|master/i })).toBeDisabled();
  }
  expect(reads).toBe(scenario === "read denied" ? 3 : scenario === "date return" ? 4 : 2);
  expect(writes).toEqual([["POST", root + "/daily/entries/assignment/bind-master",
    replacement ? { ...master, expected_previous: previous } : master]]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
