import { expect, test } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

for (const lang of ["en", "ru"] as const) test("Caption draft and explicit save · " + lang, async ({ page }) => {
  const f = reviewFixture();
  const data = fixtureResponses();
  const writes: Record<string, unknown>[] = [];
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), lang);
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() !== "GET") {
      expect(path).toBe(f.path + "/edit/versions");
      writes.push(route.request().postDataJSON());
      return route.fulfill({ status: 422, json: { detail: { code: "CAPTION_PRESET_UNKNOWN", message: "Unknown preset" } } });
    }
    return route.fulfill({ json: path === "/api/ui/preferences" ? { language: lang } : data[path] });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  const checkbox = page.getByRole("checkbox", { name: lang === "en" ? "Plain captions · Inter" : "Обычные субтитры · Inter" });
  await expect(checkbox).not.toBeChecked();
  await checkbox.focus();
  await page.keyboard.press("Space");
  await expect(checkbox).toBeFocused();
  await expect(checkbox).toBeChecked();
  expect(writes).toHaveLength(0);
  await page.getByRole("button", { name: lang === "en" ? "Save new version" : "Сохранить новую версию", exact: true }).click();
  await expect(page.locator(".review-alert--error")).toContainText(lang === "en" ? "supported Inter preset" : "стиля Inter");
  await expect(checkbox).toBeChecked();
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({ captions_enabled: true, based_on_version_id: f.edit.version!.id });
});

test("Saved caption version requests its own master only on an explicit render", async ({ page }) => {
  const f = reviewFixture();
  const data = fixtureResponses();
  const writes: string[] = [];
  const next = { ...f.edit.version!, id: "fixture-v2", version_no: 2, based_on_version_id: f.edit.version!.id,
    captions: { enabled: true, style: { id: "captions/default@1", family: "Inter", font_sha256: "b".repeat(64) } } };
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() === "GET") return route.fulfill({ json: data[path] });
    writes.push(path);
    if (path === f.path + "/edit/versions") {
      expect(req.postDataJSON()).toMatchObject({ captions_enabled: true, based_on_version_id: f.edit.version!.id });
      data[f.path + "/edit"] = { ...f.edit, version: next, based_on_version_id: next.id, item_version: 2, captions: next.captions };
      data[path] = { ...f.history, item_version: 2, versions: [
        { ...f.history.versions[0], is_current: false }, { ...next, reviews: [] }] };
      data[f.path + "/approval-render"] = { item_version: 2, approval_render: { state: "NOT_STARTED", edit_version_id: next.id } };
      return route.fulfill({ json: { version: next, item_version: 2, replayed: false } });
    }
    expect(path).toBe(f.path + "/approval-render");
    expect(req.postDataJSON()).toEqual({ edit_version_id: next.id });
    data[path] = { item_version: 2, approval_render: { state: "READY", artifact_id: "master-v2", edit_version_id: next.id } };
    return route.fulfill({ json: data[path] });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  const checkbox = page.getByRole("checkbox", { name: "Plain captions · Inter" });
  const render = page.getByRole("button", { name: "Render master", exact: true });
  const approve = page.getByRole("button", { name: "Approve master", exact: true });
  await checkbox.check();
  await expect(render).toBeDisabled();
  await page.getByRole("button", { name: "Save new version" }).click();
  await expect(render).toBeEnabled();
  await expect(checkbox).toBeChecked();
  await expect(approve).toBeDisabled();
  expect(writes).toEqual([f.path + "/edit/versions"]);
  await render.click();
  await expect(page.getByRole("button", { name: "Current master", exact: true })).toBeEnabled();
  await expect(approve).toBeDisabled();
  expect(writes).toEqual([f.path + "/edit/versions", f.path + "/approval-render"]);
});
