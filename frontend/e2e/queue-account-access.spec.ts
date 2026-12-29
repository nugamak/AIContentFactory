import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

const gaming = { id: "A", slug: "gaming", name: "Gaming", status: "ACTIVE" };
const food = { id: "B", slug: "food", name: "Food", status: "ACTIVE" };
const doc = "a".repeat(36);
const job = {
  id: "1".repeat(26), account_id: gaming.id, stage: "creative.studio.muse_mock", resource_class: "CPU",
  state: "COMPLETED", attempts: 1, max_attempts: 4, result: null, last_error: null,
  created_at: "2026-12-01T12:00:00Z", updated_at: "2026-12-01T12:00:00Z",
};
const receipt = {
  account_id: gaming.id, mode: "MOCK", id: doc, job_id: job.id, state: job.state, phase: "READY",
  review: { run_id: "2".repeat(26), item_id: "3".repeat(26), edit_version_id: "4".repeat(26) },
  master: { id: "5".repeat(26), sha256: "6".repeat(64) },
};

for (const lang of ["ru", "en"] as const) {
  test("Queue · verify the pinned account again after a denied refresh · " + lang, async ({ page }) => {
    const ru = lang === "ru";
    await page.setViewportSize({ width: ru ? 320 : 1440, height: 900 });
    await page.clock.install();
    await page.addInitScript(language => localStorage.setItem("aicf.lang", language), lang);
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language: lang };
    const unexpected: string[] = [];
    let accounts: (typeof gaming)[] | null = [gaming, food];
    let jobs = 0, reads = 0;
    let recovering = false;
    let accountReadStarted = false;
    let releaseAccounts!: () => void;
    const pendingAccounts = new Promise<void>(resolve => { releaseAccounts = resolve; });
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route("**/api/**", async route => {
      const request = route.request();
      const { pathname, searchParams } = new URL(request.url());
      if (request.method() !== "GET") {
        unexpected.push(request.method() + " " + pathname);
        return route.abort();
      }
      if (pathname === "/api/accounts") {
        if (recovering) {
          accountReadStarted = true;
          await pendingAccounts;
        }
        return route.fulfill(accounts ? { json: accounts } : { status: 403, json: { detail: "PRIVATE_DO_NOT_RENDER" } });
      }
      if (pathname === "/api/queue/jobs") {
        if (searchParams.get("account") !== gaming.slug || searchParams.get("job_id") !== job.id)
          unexpected.push(request.url());
        jobs++;
        return route.fulfill({ json: { jobs: [job] } });
      }
      if (pathname === "/api/accounts/gaming/studio/muse/" + doc) {
        reads++;
        if (recovering) await pending;
        return route.fulfill({ json: receipt });
      }
      if (pathname.startsWith("/api/accounts/")) unexpected.push(pathname);
      return route.fulfill(pathname in data ? { json: data[pathname] } : { status: 404, json: {} });
    });

    const url = "/queue?account=gaming&job=" + job.id + "&museDoc=" + doc;
    await page.goto(url);
    const main = page.locator("main");
    const select = main.getByRole("combobox", { name: ru ? "Фильтр по аккаунту" : "Filter by account" });
    const review = main.locator('a[href^="/a/gaming/review?"]');
    const href = "/a/gaming/review?run=" + receipt.review.run_id + "&clip=" + receipt.review.item_id +
      "&exportEdit=" + receipt.review.edit_version_id + "&exportMaster=" + receipt.master.id;
    const links = main.locator("a[download], a[href*='doc='], a[href*='exportMaster=']");
    await expect(select.locator("option:checked")).toHaveText("Gaming");
    await expect(review).toHaveAttribute("href", href);
    await expect(links).toHaveCount(3);
    await review.focus();

    // Keep serving the same successful jobs response as the account list loses access.
    const initialReads = reads;
    for (const snapshot of [null, [food]]) {
      accounts = snapshot;
      const before = jobs;
      await page.clock.fastForward(10_300);
      await expect.poll(() => jobs).toBeGreaterThan(before);
      if (accounts) {
        await expect(select).toBeEnabled();
        await expect(select.locator("option[value=food]")).toHaveText("Food");
        await expect(select).toBeFocused();
      } else {
        await expect(select).toBeDisabled();
        await expect(select.locator("option")).toHaveCount(1);
        await expect(main.locator("label.acct-select")).toBeFocused();
      }
      await expect(select).toHaveValue("gaming");
      await expect(select.locator("option:checked")).not.toHaveText(ru ? "Все аккаунты" : "All accounts");
      await expect(main.getByRole("alert")).toBeVisible();
      await expect(main).not.toContainText(/Gaming|PRIVATE_DO_NOT_RENDER/);
      await expect(main.locator(".queue-job-table")).toHaveCount(0);
      await expect(links).toHaveCount(0);
      await expect(page).toHaveURL(url);
      expect(reads).toBe(initialReads);
    }

    const other = main.locator(".page-header button");
    await other.focus();
    recovering = true;
    accounts = [food, { ...gaming, name: "Gaming restored" }];
    try {
      await page.clock.fastForward(10_300);
      await expect.poll(() => accountReadStarted).toBe(true);
      await expect(main).not.toContainText("Gaming");
      await expect(links).toHaveCount(0);
      expect(reads).toBe(initialReads);
      releaseAccounts();
      await expect(select.locator("option:checked")).toHaveText("Gaming restored");
      await expect.poll(() => reads).toBeGreaterThan(initialReads);
      await expect(links).toHaveCount(0);
    } finally { releaseAccounts(); release(); }
    await expect(review).toHaveAttribute("href", href);
    await expect(links).toHaveCount(3);
    await expect(other).toBeFocused();
    expect(await main.locator(".queue-job-table").evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await expect(page).toHaveURL(url);
    expect(unexpected).toEqual([]);
  });
}
