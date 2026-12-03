import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";
import { socialCopy } from "../src/pages/socialCopy";

test.use({ serviceWorkers: "block" });
test("FIXTURE late permission response stays with the account that requested it", async ({ page }) => {
  const data = fixtureResponses(), x = socialCopy.en;
  data["/api/ui/preferences"] = { language: "en" };
  data["/api/accounts"] = [{ id: "first", slug: "gaming", name: "First", status: "ACTIVE" },
    { id: "second", slug: "food", name: "Second", status: "ACTIVE" }];
  const hub = { mode: "MOCK", timezone: "UTC", providers: [{ platform: "X", required_scopes: ["tweet.write"],
    live_gate: "fixture", external_id_example: "42" }], connections: [], masters: [], jobs: [], existing: [] };
  let notify!: () => void, release!: () => void;
  const started = new Promise<void>(resolve => { notify = resolve; });
  const delay = new Promise<void>(resolve => { release = resolve; });
  const writes: string[] = [];
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() === "GET" && /^\/api\/accounts\/(gaming|food)\/social$/.test(path)) return route.fulfill({ json: hub });
    if (req.method() === "GET" && path in data) return route.fulfill({ json: data[path] });
    if (req.method() === "PUT" && path.endsWith("/social/connections")) {
      writes.push(path); notify(); await delay; return route.fulfill({ json: { id: "old-grant" } });
    }
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto("/a/gaming/social");
  await page.getByLabel(x.external).fill("42");
  await page.getByLabel(x.name, { exact: true }).fill("Only in first account");
  await page.getByRole("button", { name: x.grant }).press("Enter");
  await started;
  await page.getByRole("combobox", { name: "Current account", exact: true }).selectOption("food");
  await expect(page).toHaveURL(/\/a\/food\/social$/);
  const finished = page.waitForResponse(r => r.request().method() === "PUT" && r.url().endsWith("/gaming/social/connections"));
  release(); await finished;
  await expect(page.getByLabel(x.name, { exact: true })).toHaveValue("");
  await expect(page.getByText(x.none)).toBeVisible();
  await expect(page.getByText(x.saved)).toHaveCount(0);
  expect(writes).toEqual(["/api/accounts/gaming/social/connections"]);
});

for (const lang of ["ru", "en"] as const) {
  test("FIXTURE stale approval and permissions keep captions, unknown receipts never enable resending · " + lang, async ({ page, context, baseURL }) => {
    const x = socialCopy[lang], data = fixtureResponses();
    const writes: string[] = [];
    await page.setViewportSize({ width: lang === "ru" ? 360 : 820, height: 900 });
    await page.addInitScript(v => localStorage.setItem("aicf.lang", v), lang);
    data["/api/ui/preferences"] = { language: lang };
    const connection = { id: "fixture-link", platform: "X", external_id: "42", label: "Fixture X",
      auth_state: "MOCK_GRANTED", scopes: ["tweet.write"], version: 1 };
    const master = { item_id: "item", edit_id: "edit", decision_id: "old", artifact_id: "master",
      sha256: "a".repeat(64), rights_version: 1, label: "Fixture master", duration_us: 15_000_000 };
    const hub = { mode: "MOCK", timezone: "UTC", connections: [connection], providers: [
      { platform: "X", required_scopes: ["tweet.write"], live_gate: "Fixture", external_id_example: "42" }],
      masters: [master], existing: [], jobs: [{ id: "unknown", platform: "X", mode: "MOCK", connection_id: connection.id,
        external_id: "42", item_id: "item", text: "uncertain attempt", scheduled_at: "2026-11-27T10:00:00Z",
        state: "PUBLISH_STATUS_UNKNOWN", post_id: "foreign", cost_usd: "0", events: [{ kind: "UNKNOWN", at: "2026-11-27T10:00:00Z" }] }] };
    const base = hub.jobs[0];
    const failed = ["SOCIAL_GRANT_CHANGED", "SOCIAL_MOCK_QUOTA_EXHAUSTED", "SOCIAL_APPROVAL_OR_RIGHTS_CHANGED", "private-error"];
    const jobs = [...hub.jobs, ...failed.map((error, i) => ({ ...base, id: "failed-" + i, state: "FAILED", error,
      text: "Failed " + i, events: [{ kind: i === 3 ? "REFUSED" : "SCHEDULED", at: "2026-11-27T10:00:00Z" }] }))];
    await context.route(url => url.origin !== new URL(baseURL!).origin, route => {
      writes.push("external"); return route.abort();
    });
    await page.route("**/api/**", route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (request.method() !== "GET") { writes.push(path); return route.fulfill({ status: 405, json: {} }); }
      if (path === "/api/accounts/gaming/social") return route.fulfill({ json: { ...hub, jobs } });
      return route.fulfill(path in data ? { json: data[path] } : { status: 404, json: {} });
    });
    await page.goto("/a/gaming/social");
    const form = page.getByRole("region", { name: x.compose, exact: true });
    const calendar = page.getByRole("region", { name: x.calendar });
    await expect(calendar.getByText(x.reason)).toBeVisible();
    for (const code of failed.slice(0, 3)) await expect(calendar.getByText(x.errors[code as keyof typeof x.errors])).toBeVisible();
    await expect(calendar.getByText(x.refused)).toBeVisible();
    await expect(calendar.getByText("private-error")).toHaveCount(0);
    await expect(calendar.getByRole("button", { name: x.simulate })).toHaveCount(0);
    await expect(calendar.getByText("foreign")).toHaveCount(0);
    await form.getByLabel(x.master).selectOption(master.artifact_id);
    await form.getByRole("checkbox", { name: "X · Fixture X" }).check();
    await form.getByLabel(x.caption + " · " + connection.label).fill("preserve my caption");
    await form.getByLabel(x.when, { exact: false }).fill("2027-01-01T11:30");
    await expect(form.getByRole("button", { name: x.plan })).toBeEnabled();
    master.rights_version++;
    await page.getByRole("button", { name: x.reload, exact: true }).press("Enter");
    await expect(form.getByText(x.masterChanged)).toBeVisible();
    await expect(form.getByLabel(x.caption + " · " + connection.label)).toHaveValue("preserve my caption");
    await expect(form.getByRole("button", { name: x.plan })).toBeDisabled();
    await form.getByLabel(x.master).selectOption(master.artifact_id);
    connection.version++;
    connection.auth_state = "MOCK_REVOKED";
    await page.getByRole("button", { name: x.reload, exact: true }).press("Enter");
    await expect(form.getByText(x.targetChanged)).toBeVisible();
    await expect(form.getByText("Fixture X · preserve my caption")).toBeVisible();
    await expect(form.getByRole("button", { name: x.plan })).toBeDisabled();
    connection.auth_state = "MOCK_GRANTED";
    connection.version++;
    await page.getByRole("button", { name: x.reload, exact: true }).press("Enter");
    await form.getByRole("checkbox", { name: "X · Fixture X" }).check();
    await expect(form.getByLabel(x.caption + " · " + connection.label)).toHaveValue("preserve my caption");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
    expect(writes).toEqual([]);
  });
}
