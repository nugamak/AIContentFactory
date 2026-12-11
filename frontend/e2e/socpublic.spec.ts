import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ serviceWorkers: "block" });

for (const language of ["ru", "en"] as const) {
  test("FIXTURE Socpublic observes and saves a local draft without placing an order · " + language, async ({ page, context }) => {
    const ru = language === "ru";
    const root = "/api/accounts/gaming/social";
    const fixtureKey = "socpublic-fixture-key";
    const post = { job_id: "fixture-publish", post_id: "23501", url: "https://x.com/i/web/status/23501",
      edit_id: "fixture-edit", artifact_id: "fixture-artifact", sha256: "a".repeat(64) };
    const data = fixtureResponses();
    data["/api/ui/preferences"] = { language };
    data[root] = { mode: "MOCK", timezone: "UTC", providers: [], connections: [], masters: [], jobs: [], existing: [],
      socpublic_enabled: true };
    let connected = false;
    let draft: { post: typeof post; cap_rub: string } | null = null;
    const writes: string[] = [];
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
    await context.route("https://socpublic.com/**", route => route.fulfill({ contentType: "text/html", body: "<title>Fixture</title>" }));
    await page.route("**/api/**", async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (request.method() === "GET" && path in data) return route.fulfill({ json: data[path] });
      if (request.method() === "GET" && path === root + "/socpublic") {
        return route.fulfill({ json: { connection: connected ? "KEY_STORED" : "NO_KEY", posts: [post], draft } });
      }
      if (request.method() !== "GET") writes.push(request.method() + " " + path);
      if (request.method() === "PUT" && path === root + "/socpublic/credential") {
        expect(request.postDataJSON()).toEqual({ key: fixtureKey });
        connected = true;
        return route.fulfill({ json: { connection: "KEY_STORED" } });
      }
      if (request.method() === "POST" && path === root + "/socpublic/inspect") {
        expect(request.postDataJSON()).toEqual({ order_id: "23501" });
        return route.fulfill({ json: { connection: "READ_VERIFIED", balance_rub: "145.25",
          services: [{ id: "100", name: "Fixture", category: "Test", rate_per_1000_rub: "1300", min: 1, max: 100 }],
          order: { id: "23501", state: "IN_PROGRESS", remaining_executions: "64", per_execution_rub: "1.95" } } });
      }
      if (request.method() === "PUT" && path === root + "/socpublic/draft") {
        expect(request.postDataJSON()).toEqual({ job_id: post.job_id, cap_rub: "125.50" });
        draft = { post, cap_rub: "125.50" };
        return route.fulfill({ json: draft });
      }
      return route.fulfill({ status: 404, json: {} });
    });

    await page.setViewportSize({ width: ru ? 360 : 820, height: 900 });
    await page.goto("/a/gaming/social");
    const link = page.getByRole("link", { name: ru ? "Создать аккаунт Socpublic" : "Create a Socpublic account" });
    const key = page.getByLabel(ru ? "API-ключ Socpublic" : "Socpublic API key", { exact: true });
    const cap = page.getByLabel(ru ? "Плановый лимит, RUB (необязательно)" : "Planning cap, RUB (optional)", { exact: true });
    await key.fill(fixtureKey);
    await cap.fill("125.50");
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", /\bsponsored\b/);
    await expect(page.getByText(ru ? "Партнёрская ссылка" : "Affiliate link", { exact: true })).toBeVisible();
    const popupOpened = context.waitForEvent("page");
    await link.press("Enter");
    const popup = await popupOpened;
    await popup.waitForURL("https://socpublic.com/?i=8564818&slide=3");
    await popup.close();
    await expect(cap).toHaveValue("125.50");
    await expect(key).toHaveValue(fixtureKey);
    expect(writes).toEqual([]);

    await page.getByRole("button", { name: ru ? "Сохранить ключ" : "Save key" }).press("Enter");
    await expect(key).toHaveValue("");
    await page.getByLabel(ru ? "ID существующего заказа (необязательно)" : "Existing order ID (optional)").fill("23501");
    await page.getByRole("button", { name: ru ? "Проверить соединение и прочитать данные" : "Verify connection and read data" }).press("Enter");
    await expect(page.getByText("145.25 RUB")).toBeVisible();
    await expect(page.getByText(/1\.95 RUB/)).toBeVisible();
    await page.getByLabel(ru ? "Подтверждённый пост X" : "Confirmed X post").selectOption(post.job_id);
    await page.getByRole("button", { name: ru ? "Сохранить черновик" : "Save draft" }).press("Enter");
    await expect(page.getByRole("link", { name: "X #23501" })).toHaveAttribute("href", post.url);
    for (const width of ru ? [360, 390] : [820, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(link).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
    await page.reload();
    await expect(page.getByRole("link", { name: "X #23501" })).toHaveAttribute("href", post.url);
    await expect(cap).toHaveValue("125.50");
    await expect(key).toHaveValue("");
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain(fixtureKey);
    expect(writes).toEqual(["PUT " + root + "/socpublic/credential", "POST " + root + "/socpublic/inspect",
      "PUT " + root + "/socpublic/draft"]);
  });
}
