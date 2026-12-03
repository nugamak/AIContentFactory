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


for (const lang of ["ru", "en"] as const) test("Word correction survives a stale version and reload · " + lang, async ({ page }) => {
  const f = reviewFixture();
  const data = fixtureResponses();
  const ru = lang === "ru";
  const text = ru ? "Фабрика" : "Factory";
  const writes: { path: string; body: Record<string, unknown> }[] = [];
  const checkboxName = ru ? "Обычные субтитры · Inter" : "Plain captions · Inter";
  const wordLabel = ru ? "Текст выбранного слова в субтитрах" : "Caption text for selected word";
  await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), lang);
  await page.route("**/api/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() === "GET") return route.fulfill({ json: path === "/api/ui/preferences" ? { language: lang } : data[path] });
    writes.push({ path, body: req.postDataJSON() });
    data[f.path + "/edit"] = { ...f.edit, item_version: 2 };
    return route.fulfill({ status: 409, json: { detail: { code: "STALE_VERSION", message: "Fixture stale version" } } });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  await page.getByRole("checkbox", { name: checkboxName }).check();
  const source = page.getByRole("option", { name: "fixture-word-2", exact: true });
  await source.focus();
  await page.keyboard.press("Enter");
  const input = page.getByRole("textbox", { name: wordLabel });
  const save = page.getByRole("button", { name: ru ? "Сохранить новую версию" : "Save new version", exact: true });
  await expect(input).toHaveValue("fixture-word-2");
  await input.fill("");
  await expect(input).toHaveAttribute("aria-invalid", "true");
  await expect(save).toBeDisabled();
  await input.fill(text);
  await page.getByRole("button", { name: ru ? "Вернуть исходное слово" : "Use original word" }).click();
  await expect(input).toHaveValue("fixture-word-2");
  await input.fill(text);
  await expect(source).toHaveText("fixture-word-2");
  expect(writes).toHaveLength(0);
  await save.click();
  await expect(input).toBeDisabled();
  await expect(input).toHaveValue(text);
  await expect(save).toBeDisabled();
  await page.reload();
  await source.click();
  await expect(input).toBeDisabled();
  await expect(input).toHaveValue(text);
  expect(writes).toEqual([{ path: f.path + "/edit/versions", body: {
    captions_enabled: true, caption_overrides: { "2": text }, expected_item_version: 1,
    based_on_version_id: f.edit.version!.id, first_word: 0, last_word: 9, framing_policy: "CENTER",
  } }]);
});

test("Restoring an earlier caption version sends its own word corrections", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const f = reviewFixture();
  const data = fixtureResponses();
  const style = { id: "captions/default@1", family: "Inter", font_sha256: "b".repeat(64) };
  const earlier = { ...f.history.versions[0], captions: { enabled: true, style, overrides: { "2": "earlier" } }, is_current: false };
  const current = { ...earlier, id: "fixture-current", version_no: 2, is_current: true,
    captions: { enabled: true, style, overrides: { "2": "later" } } };
  data[f.path + "/edit"] = { ...f.edit, item_version: 2, version: current, based_on_version_id: current.id, captions: current.captions };
  data[f.path + "/edit/versions"] = { item_version: 2, versions: [earlier, current] };
  const writes: unknown[] = [];
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === f.path + "/edit/versions/" + earlier.id + "/captions.srt" && req.method() === "GET") {
      return route.fulfill({ status: 409, json: { detail: { code: "TRANSCRIPT_CHANGED", message: "Transcript unavailable" } } });
    }
    if (req.method() === "GET") return route.fulfill({ json: data[path] });
    expect(path).toBe(f.path + "/edit/versions");
    writes.push(req.postDataJSON());
    return route.fulfill({ json: { version: { ...earlier, id: "fixture-restored" }, item_version: 3 } });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  await page.getByRole("tab", { name: /History/i }).click();
  await page.getByRole("button", { name: "Download subtitles (SRT) · v1" }).click();
  await expect(page.locator(".review-alert--error")).toContainText("Transcript unavailable");
  expect(writes).toEqual([]);
  await page.getByRole("button", { name: "Restore as new version" }).click();
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0]).toMatchObject({ based_on_version_id: current.id, caption_overrides: { "2": "earlier" } });
});
