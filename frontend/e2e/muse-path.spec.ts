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
  await page.route("**" + api, r => r.fulfill({ json: { connected: true, plans: [] } }));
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
