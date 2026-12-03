import { expect, test } from "@playwright/test";
import { useLanguage } from "./lang";

const copy = {
  ru: { verify: "Подтвердить канал", recheck: "Проверить доступ ещё раз", ok: "Доступ к каналу для чтения подтверждён.",
    revoked: "Авторизация Google больше не действует.", account: "Текущий аккаунт" },
  en: { verify: "Verify channel", recheck: "Check access again", ok: "Read-only channel access confirmed.",
    revoked: "Google authorization is no longer valid.", account: "Current account" },
};

for (const lang of ["ru", "en"] as const) {
  test(`daily channel quota preserves the verified destination (${lang}, API fixture)`, async ({ page }) => {
    let checks = 0;
    await page.route("**/api/accounts/gaming/youtube-channels", route => route.fulfill({ json: {
      channels: [{ id: "one", channel_id: "UC" + "a".repeat(22), selected: true, authorization: "IDENTITY_VERIFIED" }],
    } }));
    await page.route("**/youtube-channels/one/verification", route => {
      checks++;
      return route.fulfill({ status: 429, json: { detail: { code: "CHANNEL_QUOTA_EXHAUSTED" } } });
    });
    await useLanguage(page, lang);
    await page.goto("/a/gaming/platforms");
    const recheck = page.getByRole("button", { name: copy[lang].recheck });
    await recheck.press("Enter");
    await expect(page.getByRole("alert")).toContainText(lang === "ru" ? "Дневной лимит" : "daily YouTube allowance");
    await expect(recheck).toBeFocused();
    await expect(recheck).toBeEnabled();
    expect(checks).toBe(1);
  });

  test(`selected channel verification and late replies stay scoped (${lang}, API fixture)`, async ({ page }) => {
    const x = copy[lang];
    const external: string[] = [];
    let verified = false, checks = 0;
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => { release = resolve; });
    await page.route(/^https?:\/\//, (route) => {
      if (["localhost", "127.0.0.1"].includes(new URL(route.request().url()).hostname)) return route.continue();
      external.push(route.request().url());
      return route.abort();
    });
    await page.route("**/api/accounts/*/youtube-channels", (route) => {
      const gaming = route.request().url().includes("/gaming/");
      return route.fulfill({ json: { channels: gaming ? [{ id: "one", channel_id: "UC" + "a".repeat(22),
        selected: true, authorization: verified ? "IDENTITY_VERIFIED" : "AUTH_REQUIRED" }] : [] } });
    });
    await page.route("**/youtube-channels/one/verification", async (route) => {
      expect(route.request().method()).toBe("POST");
      expect(route.request().headers()["x-factory-request"]).toBe("1");
      checks++;
      if (checks === 3) await delayed;
      if (checks === 2) {
        verified = false;
        return route.fulfill({ status: 409, json: { detail: { code: "REAUTH_REQUIRED" } } });
      }
      verified = true;
      return route.fulfill({ json: { id: "one", channel_id: "UC" + "a".repeat(22),
        selected: true, authorization: "IDENTITY_VERIFIED" } });
    });
    await useLanguage(page, lang);
    await page.goto("/a/gaming/platforms");
    const button = page.getByRole("button", { name: x.verify, exact: true });
    await button.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("status").filter({ hasText: x.ok })).toBeVisible();
    const recheck = page.getByRole("button", { name: x.recheck });
    await expect(recheck).toBeFocused();
    await recheck.press("Enter");
    await expect(page.getByRole("alert")).toContainText(x.revoked);
    await button.focus();
    await button.press("Enter");
    await expect(button).toHaveAttribute("aria-disabled", "true");
    await page.keyboard.press("Enter");
    await page.getByRole("combobox", { name: x.account }).selectOption({ label: "Food" });
    await expect(page).toHaveURL(/\/a\/food\/platforms$/);
    const completed = page.waitForResponse((r) => r.url().endsWith("/one/verification"));
    release();
    await completed;
    await expect(page.getByText(x.ok)).toHaveCount(0);
    await expect(page.getByRole("button", { name: x.recheck })).toHaveCount(0);
    expect(checks).toBe(3);
    expect(external).toEqual([]);
  });
}

for (const mismatch of ["connection", "channel", "selection", "authorization", "refreshed-state"] as const) {
  test("a verification reply must match the selected channel and refreshed authorization: " + mismatch, async ({ page }) => {
    const current = { id: "one", channel_id: "UC" + "a".repeat(22), selected: true, authorization: "AUTH_REQUIRED" };
    let posts = 0;
    await page.route("**/api/accounts/gaming/youtube-channels", route => route.fulfill({
      json: { channels: [{ ...current, authorization: posts && mismatch !== "refreshed-state" ? "IDENTITY_VERIFIED" : "AUTH_REQUIRED" }] },
    }));
    await page.route("**/api/accounts/gaming/youtube-channels/one/verification", route => {
      expect(route.request().method()).toBe("POST");
      posts++;
      return route.fulfill({ json: { ...current,
        id: mismatch === "connection" ? "different" : current.id,
        channel_id: mismatch === "channel" ? "UC" + "b".repeat(22) : current.channel_id,
        selected: mismatch !== "selection",
        authorization: mismatch === "authorization" ? "AUTH_REQUIRED" : "IDENTITY_VERIFIED",
      } });
    });
    await useLanguage(page, "en");
    await page.goto("/a/gaming/platforms");
    await page.getByRole("button", { name: copy.en.verify, exact: true }).press("Enter");
    await expect(page.getByRole("alert").filter({ hasText: "Could not confirm" })).toBeVisible();
    await expect(page.getByText(copy.en.ok, { exact: true })).toHaveCount(0);
    expect(posts).toBe(1);
  });
}

test("a failed status refresh cannot confirm a recheck from a cached verified badge", async ({ page }) => {
  const row = { id: "one", channel_id: "UC" + "a".repeat(22), selected: true, authorization: "IDENTITY_VERIFIED" };
  let checked = false;
  await page.route("**/api/accounts/gaming/youtube-channels", route => checked
    ? route.fulfill({ status: 503, json: { detail: "fixture" } })
    : route.fulfill({ json: { channels: [row] } }));
  await page.route("**/api/accounts/gaming/youtube-channels/one/verification", route => {
    checked = true;
    return route.fulfill({ json: row });
  });
  await useLanguage(page, "en");
  await page.goto("/a/gaming/platforms");
  await page.getByRole("button", { name: copy.en.recheck }).press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "Could not confirm" })).toBeVisible();
  await expect(page.getByText(copy.en.ok, { exact: true })).toHaveCount(0);
});
