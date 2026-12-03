import { expect, test, type Page, type Route } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

const sourceId = "01KBC96ETMFT5EGE3DVQ7A6SQZ";
const initial = { source_artifact_id: sourceId, class: "UNKNOWN", version: 2, basis: null, evidence_note: null };
const body = { class: "LICENSED", expected_rights_version: 2, basis: "Local permission", evidence_note: "Synthetic receipt" };

async function fixture(page: Page, respond: (route: Route) => Promise<void>, lang = "en") {
  const f = reviewFixture();
  const data = fixtureResponses();
  data[f.path + "/edit"] = { ...f.edit, source: { id: sourceId, name: "studio-demo.mp4" } };
  data["/api/ui/preferences"] = { language: lang };
  await page.addInitScript(language => localStorage.setItem("aicf.lang", language), lang);
  const requests: string[] = [];
  await page.route(url => url.pathname.startsWith("/api/"), route => {
    const path = new URL(route.request().url()).pathname;
    if (path.includes("/source-artifacts/")) {
      expect(path).toBe("/api/accounts/gaming/source-artifacts/" + sourceId + "/rights");
      requests.push(route.request().method());
      return respond(route);
    }
    if (route.request().method() !== "GET") requests.push(route.request().method() + " " + path);
    return path in data ? route.fulfill({ json: data[path] }) : route.fulfill({ status: 404 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  const ru = lang === "ru";
  const read = page.getByRole("button", { name: ru ? "Посмотреть текущие права на исходник" : "Read current source rights" });
  const save = page.getByRole("button", { name: ru ? "Сохранить права на исходник" : "Save source rights" });
  await expect(read).toBeVisible();
  expect(requests).toEqual([]);
  return { requests, read, save, group: page.getByRole("group", { name: ru ? "Изменить права на исходник" : "Update rights for this source" }) };
}

for (const [lang, width] of [["ru", 360], ["en", 1280]] as const) {
  test("FIXTURE operator confirms a single source with evidence by keyboard " + lang, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const { requests, read, save, group } = await fixture(page, async route => {
      if (route.request().method() === "GET") return route.fulfill({ json: initial });
      expect(route.request().headers()["x-factory-request"]).toBe("1");
      expect(route.request().postDataJSON()).toEqual(body);
      return route.fulfill({ json: { ...initial, ...body, version: 3 } });
    }, lang);
    await read.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("studio-demo.mp4", { exact: true })).toBeVisible();
    await expect(read).toBeFocused();
    const confirm = group.getByRole("checkbox");
    await group.getByRole("combobox").selectOption("LICENSED");
    await group.getByRole("textbox").nth(0).fill(body.basis);
    await expect(confirm).toBeDisabled();
    await group.getByRole("textbox").nth(1).fill(body.evidence_note);
    await confirm.focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("Tab");
    await expect(save).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("status").filter({ hasText: lang === "ru" ? "Права сохранены" : "Source rights saved" })).toBeVisible();
    await expect(save).toBeFocused();
    await page.keyboard.press("Enter");
    expect(requests).toEqual(["GET", "PUT"]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

test("FIXTURE conflicting and uncertain source updates retain the draft and require a fresh read", async ({ page }) => {
  let reads = 0, writes = 0;
  const { requests, read, save, group } = await fixture(page, async route => {
    if (route.request().method() === "GET") {
      reads++;
      return route.fulfill({ json: { ...initial, version: reads === 1 ? 2 : 3 } });
    }
    writes++;
    expect(route.request().postDataJSON().expected_rights_version).toBe(writes === 1 ? 2 : 3);
    if (writes === 1) return route.fulfill({ status: 409, json: { detail: { code: "RIGHTS_VERSION_CONFLICT" } } });
    return route.abort("failed");
  });
  await read.click();
  await group.getByRole("combobox").selectOption("OWN");
  const basis = group.getByRole("textbox").first();
  await basis.fill("Kept through conflict");
  const confirm = group.getByRole("checkbox");
  await confirm.check();
  await save.click();
  await expect(page.getByRole("status").filter({ hasText: "The source rights changed" })).toBeVisible();
  await expect(basis).toHaveValue("Kept through conflict");
  await expect(save).toBeDisabled();
  await expect(confirm).toBeDisabled();
  await read.click();
  await expect(confirm).not.toBeChecked();
  await expect(basis).toHaveValue("Kept through conflict");
  await confirm.check();
  await save.click();
  await expect(page.getByRole("status").filter({ hasText: "save result is uncertain" })).toBeVisible();
  await expect(save).toBeDisabled();
  await expect(basis).toHaveValue("Kept through conflict");
  expect(requests).toEqual(["GET", "PUT", "GET", "PUT"]);
});

test("FIXTURE a record for another source cannot open the attestation form", async ({ page }) => {
  const { requests, read, save } = await fixture(page, route => route.fulfill({ json: { ...initial, source_artifact_id: "other" } }));
  await read.click();
  await expect(page.getByRole("status").filter({ hasText: "Could not read the current record" })).toBeVisible();
  await expect(save).toHaveCount(0);
  expect(requests).toEqual(["GET"]);
});

test("FIXTURE long evidence fits mobile and the operator can verify the exact source ID", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 810 });
  const note = "e".repeat(2000);
  const { read, requests } = await fixture(page, route => route.fulfill({ json: {
    ...initial, class: "LICENSED", basis: "Fixture", evidence_note: note,
  } }));
  await read.click();
  await expect(page.getByText(note, { exact: false })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const identity = page.getByText("Source ID", { exact: true });
  await identity.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(sourceId, { exact: true })).toBeVisible();
  expect(requests).toEqual(["GET"]);
});
