import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

for (const language of ["en", "ru"] as const) test("OpenEdit settings create a separate review version · " + language, async ({ page }) => {
  const fixture = reviewFixture();
  const data = fixtureResponses();
  const editPath = fixture.path + "/edit";
  const captions = { enabled: true as const, style: { id: "captions/default@1", family: "Inter", font_sha256: "f".repeat(64) } };
  data[editPath] = { ...fixture.edit, openedit_available: true, captions };
  const writes: string[] = [];
  const languageIsRussian = language === "ru";
  const t = (ru: string, en: string) => languageIsRussian ? ru : en;
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
  await page.route("**/api/**", async route => {
    const req = route.request();
    const url = new URL(req.url()).pathname;
    if (req.method() === "GET") return route.fulfill({ json: url === "/api/ui/preferences" ? { language } : data[url] });
    writes.push(url);
    if (url === editPath + "/versions") {
      const expected = { quality: "high", preset: "compact", safe_zone: "tiktok" };
      expect(req.postDataJSON()).toMatchObject({ openedit: expected, based_on_version_id: fixture.edit.version!.id });
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      const version = { ...fixture.edit.version!, id: "openedit-version", version_no: 2, openedit: expected, captions };
      data[editPath] = { ...fixture.edit, openedit_available: true, item_version: 2, version,
        based_on_version_id: version.id, captions };
      data[fixture.path + "/approval-render"] = { item_version: 2, approval_render: { state: "NOT_STARTED", edit_version_id: version.id } };
      return route.fulfill({ json: { version, item_version: 2 } });
    }
    expect(url).toBe(fixture.path + "/approval-render");
    expect(req.postDataJSON()).toEqual({ edit_version_id: "openedit-version" });
    data[url] = { item_version: 2, approval_render: { state: "READY", artifact_id: "openedit-master", edit_version_id: "openedit-version" } };
    return route.fulfill({ json: data[url] });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + fixture.item.id);
  const enable = page.getByRole("checkbox", { name: t("Анимированные субтитры OpenEdit", "OpenEdit animated captions") });
  await expect(enable).not.toBeChecked();
  await enable.press("Space");
  await expect(enable).toBeFocused();
  await page.getByLabel(t("Качество OpenEdit", "OpenEdit quality")).selectOption("high");
  await page.getByLabel(t("Вид субтитров", "Caption style")).selectOption("compact");
  const zone = page.getByLabel(t("Зона расположения субтитров", "Caption safe zone"));
  await zone.selectOption("tiktok");
  const capture = process.env.AICF_OPENEDIT_BROWSER_DIR;
  if (capture) await mkdir(capture, { recursive: true });
  for (const width of [1280, 820, 390, 360]) {
    await page.setViewportSize({ width, height: 900 });
    await zone.focus();
    await expect(zone).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (capture) await page.screenshot({path: path.join(capture, "openedit-" + language + "-" + width + ".png")});
  }
  expect(writes).toEqual([]);
  const render = page.getByRole("button", { name: t("Создать master", "Render master"), exact: true });
  await expect(render).toBeDisabled();
  await page.getByRole("button", { name: t("Сохранить новую версию", "Save new version"), exact: true }).click();
  await expect(render).toBeEnabled();
  await expect(zone).toHaveValue("tiktok");
  expect(writes).toEqual([editPath + "/versions"]);
  await render.click();
  await expect(page.getByRole("button", { name: t("Одобрить master", "Approve master"), exact: true })).toBeDisabled();
  expect(writes).toEqual([editPath + "/versions", fixture.path + "/approval-render"]);
});
