import { expect, test, type Page } from "@playwright/test";
import { useLanguage } from "../e2e/lang";
import type { EditView, ReviewRun } from "../src/review/types";

test.use({ actionTimeout: 10_000 });
test.beforeEach(async ({ page }) => {
  await useLanguage(page, "en");
  await page.route("https://**/*", route => route.abort());
});
async function openClip(page: Page, index = 1) {
  const { runs } = await (await page.request.get("/api/accounts/gaming/review/inbox")).json() as { runs: ReviewRun[] };
  const run = runs.find(r => r.title.includes("Owned synthetic talk"))!;
  expect(run).toBeTruthy();
  const item = run.items[index]!;
  const path = `/api/accounts/gaming/content-items/${item.id}`;
  await page.goto(`/a/gaming/review?run=${run.id}&clip=${item.id}`);
  await expect(page.locator(".review-range-controls select").first()).toBeVisible();
  return { run, item, path };
}

test("transcript has one Tab entry, deliberate selection, visible boundaries and stable focus", async ({ page }) => {
  await openClip(page);
  await expect(page.getByLabel("Clip status", {exact:true})).toBeHidden();
  const words = page.getByRole("listbox", { name: "Transcript & cut", exact: true });
  expect(await words.getByRole("option").count()).toBeGreaterThan(200);
  await expect(words.locator('[tabindex="0"]')).toHaveCount(1);
  const first = Number(await page.getByLabel("First word", { exact: true }).inputValue());
  await page.getByLabel("Find a word", { exact: true }).press("Tab");
  await expect(words.locator(`[data-word-index="${first}"]`)).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(words.locator(`[data-word-index="${first + 1}"]`)).toBeFocused();
  await expect(words.locator('[aria-selected="true"]')).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(words.locator(`[data-word-index="${first + 1}"]`)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Space");
  await expect(words.locator(`[data-word-index="${first + 2}"]`)).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Set start at selected word", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue(String(first + 2));
  await expect(words.locator(`[data-word-index="${first + 2}"]`)).toHaveClass(/is-first-word/);
  await expect(words.locator(".is-last-word")).toHaveCount(1);
  await page.getByLabel("Find a word", { exact: true }).press("Tab");
  await expect(words.locator(`[data-word-index="${first + 2}"]`)).toBeFocused();
  await page.keyboard.press("End");
  await expect(words.getByRole("option").last()).toBeFocused();
  expect(await words.evaluate(el => el.scrollTop)).toBeGreaterThan(0);
  await page.keyboard.press("Home");
  await expect(words.getByRole("option").first()).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await expect(words.getByRole("option").first()).toBeFocused();
  await words.locator(`[data-word-index="${first + 3}"]`).click();
  await expect(words.locator(`[data-word-index="${first + 3}"]`)).toHaveAttribute("tabindex", "0");
  await expect(words.locator('[aria-selected="true"]')).toHaveCount(1);
});

test("1000-word synthetic edit window preserves a single entry and search/end navigation without mutations", async ({ page }) => {
  const { path } = await openClip(page);
  const actual = await (await page.request.get(`${path}/edit`)).json() as EditView;
  let mutations = 0;
  page.on("request", r => { if (r.method() === "POST" && r.url().includes("/content-items/")) mutations++; });
  await page.route(`**${path}/edit`, route => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
    ...actual, word_count: 1000, words: Array.from({ length: 1000 }, (_, index) => ({ index, text: "word" + String(index).padStart(4, "0"), start_us: index * 100000, end_us: (index + 1) * 100000 })),
  }) }));
  await page.reload();
  const words = page.getByRole("listbox", { name: "Transcript & cut", exact: true });
  await expect(words.getByRole("option")).toHaveCount(1000);
  await expect(words.locator('[tabindex="0"]')).toHaveCount(1);
  await page.getByLabel("Find a word", { exact: true }).fill("word0999");
  await page.getByLabel("Find a word", { exact: true }).press("Enter");
  await expect(words.getByRole("option").last()).toBeFocused();
  await expect(words.getByRole("option").last()).toHaveAttribute("aria-setsize", "1000");
  await page.keyboard.press("Home");
  await expect(words.getByRole("option").first()).toBeFocused();
  expect(mutations).toBe(0);
});

test("mobile portrait player, modes and primary actions survive narrow/dynamic viewports", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openClip(page);
  const tabs = page.getByRole("tablist", { name: "Review workspace", exact: true });
  for (const viewport of [{width:390,height:844},{width:360,height:800},{width:820,height:900},{width:360,height:560}]) {
    await page.setViewportSize(viewport);
    await expect(page.getByLabel("Clip status", {exact:true})).toBeVisible();
    await tabs.getByRole("tab", { name: "Preview", exact: true }).click();
    await expect(page.getByLabel("First word", { exact: true })).toBeHidden();
    const geometry = await page.locator(".review-video").boundingBox();
    expect(geometry).toBeTruthy();
    expect(Math.abs(geometry!.width / geometry!.height - 9 / 16)).toBeLessThan(.015);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    await tabs.getByRole("tab", { name: "Edit cut", exact: true }).click();
    await expect(page.getByLabel("First word", { exact: true })).toBeVisible();
    const controls = page.locator(".review-actionbar button");
    for (const button of await controls.all()) expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    const rail = await page.locator(".review-actionbar").boundingBox();
    expect(rail!.y).toBeGreaterThanOrEqual(50);
    expect(rail!.y + rail!.height).toBeLessThan(viewport.height);
    const stage = await page.locator(".review-stage").boundingBox();
    expect(stage!.y).toBeGreaterThanOrEqual(rail!.y + rail!.height - 1);
    await tabs.getByRole("tab", { name: "History", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Version history", exact: true })).toBeVisible();
    await expect(page.locator(".review-stage")).toBeHidden();
    expect(await page.locator("video").evaluate((v: HTMLVideoElement) => v.paused)).toBeTruthy();
    await tabs.getByRole("tab", { name: "Preview", exact: true }).press("ArrowRight");
    await expect(tabs.getByRole("tab", { name: "Edit cut", exact: true })).toBeFocused();
  }
  await page.getByRole("button", { name: /Choose clip/ }).click();
  await expect(page.getByRole("complementary", { name: "Clips", exact: true })).toBeVisible();
});

test("mobile action errors receive visible focus and reject Other explains required comment", async ({ page }) => {
  await page.setViewportSize({width:390,height:844});
  const { path } = await openClip(page);
  await page.getByRole("button", {name:"Reject clip",exact:true}).click();
  await page.getByLabel("Rejection reason", {exact:true}).selectOption("OTHER");
  await expect(page.getByText("A comment is required when the reason is Other.", {exact:true})).toBeVisible();
  await expect(page.getByLabel("Note (up to 500 characters)", {exact:true})).toHaveAttribute("aria-describedby", /required/);
  await expect(page.getByRole("button", {name:"Confirm rejection",exact:true})).toBeDisabled();
  await page.getByRole("button", {name:"Cancel",exact:true}).click();
  let calls = 0;
  await page.route(`**${path}/edit/versions`, async route => {
    if (route.request().method() !== "POST") return route.continue();
    calls++;
    await route.fulfill({status:422,contentType:"application/json",body:JSON.stringify({detail:{code:"INVALID_EDIT_RANGE",message:"Synthetic action failure"}})});
  });
  const first = Number(await page.getByLabel("First word", {exact:true}).inputValue());
  await page.getByLabel("Last word", {exact:true}).selectOption(String(first + 5));
  const framing = await page.getByLabel("Framing", {exact:true}).inputValue();
  await page.getByLabel("Framing", {exact:true}).selectOption(framing === "CENTER" ? "FIT_BLUR" : "CENTER");
  await page.getByRole("button", {name:"Save new version",exact:true}).click();
  const error = page.getByRole("alert").filter({hasText:"Synthetic action failure"});
  await expect(error).toBeFocused();
  const rail = await page.locator(".review-actionbar").boundingBox();
  const rect = await error.boundingBox();
  expect(rect!.y).toBeGreaterThanOrEqual(rail!.y + rail!.height);
  expect(rect!.y + rect!.height).toBeLessThanOrEqual(844);
  expect(calls).toBe(1);
});

test("render notices follow queued/running/failure state and retain diagnostic codes", async ({ page }) => {
  const {path} = await openClip(page);
  const actual = await (await page.request.get(`${path}/approval-render`)).json();
  let state = "QUEUED";
  await page.route(`**${path}/approval-render`, route => {
    if (route.request().method() !== "GET") return route.continue();
    return route.fulfill({status:200,contentType:"application/json",body:JSON.stringify({...actual,approval_render:{state,edit_version_id:actual.approval_render.edit_version_id,...(state==="FAILED"?{failure:{code:"QA_FAILED",reasons:["BLACK_OUTPUT"]}}:{})}})});
  });
  await page.reload();
  await expect(page.getByText("Waiting for a CPU worker. This status updates automatically.", {exact:true})).toBeVisible();
  state = "RUNNING";
  await expect(page.getByText("Rendering the current saved cut. Keep editing after this operation finishes.", {exact:true})).toBeVisible();
  await expect(page.getByText("Waiting for a CPU worker. This status updates automatically.", {exact:true})).toHaveCount(0);
  state = "FAILED";
  await expect(page.getByText("The master is unavailable. Read the diagnostic and check the queue before requesting again.", {exact:true})).toBeVisible();
  await page.getByText("Technical details: QA_FAILED", {exact:true}).click();
  await expect(page.getByText("BLACK_OUTPUT", {exact:true})).toBeVisible();
});

test("Library presents real account candidates and masters separately from unfinished asset listing", async ({ page }) => {
  const { runs } = await (await page.request.get("/api/accounts/gaming/review/inbox")).json() as {runs:ReviewRun[]};
  const items = runs.flatMap(r => r.items);
  await page.goto("/a/gaming/content");
  // The semantic dl is selected structurally because HTML dl has no uniform implicit ARIA role.
  const dl = page.locator(".review-library-counts");
  await expect(dl.locator("div").filter({has:page.getByText("Candidate clips",{exact:true})}).locator("dd")).toHaveText(String(items.length));
  await expect(dl.locator("div").filter({has:page.getByText("Approved clips",{exact:true})}).locator("dd")).toHaveText(String(items.filter(i=>i.review_state==="APPROVED").length));
  await expect(dl.locator("div").filter({has:page.getByText("Ready masters",{exact:true})}).locator("dd")).toHaveText(String(items.filter(i=>i.approval_render.state==="READY").length));
  await expect(page.getByText("No finished assets listed",{exact:true})).toBeVisible();
  await expect(page.getByText("Candidates and working masters live in Review. This Library does not yet list exported assets.",{exact:true})).toBeVisible();
  await page.getByRole("link",{name:"Open Review",exact:true}).click();
  await expect(page).toHaveURL(/\/a\/gaming\/review$/);
  await page.goto("/a/food/content");
  await expect(page.locator(".review-library-counts dd")).toHaveText(["0","0","0","0"]);
});

test("Russian boundaries/errors and version review timestamps use supported data", async ({page}) => {
  await useLanguage(page,"ru");
  await openClip(page,0);
  const first = Number(await page.getByLabel("Первое слово",{exact:true}).inputValue());
  await page.getByLabel("Последнее слово",{exact:true}).selectOption(String(first));
  await page.getByLabel("Первое слово",{exact:true}).selectOption(String(first+1));
  await expect(page.getByText("Начало должно быть раньше конца или совпадать с ним. Измените одну из границ.",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Сохранить новую версию",exact:true})).toBeDisabled();
  await page.getByRole("button",{name:"Сбросить черновик и обновить",exact:true}).click();
  await page.getByRole("button",{name:"Отклонить клип",exact:true}).click();
  await page.getByLabel("Причина отклонения",{exact:true}).selectOption("OTHER");
  await page.getByLabel("Комментарий (до 500 символов)",{exact:true}).fill("Synthetic owned fixture: Russian history verification.");
  await page.getByRole("button",{name:"Подтвердить отклонение",exact:true}).click();
  await expect(page.getByText("Клип отклонён.",{exact:true})).toBeVisible();
  await expect(page.locator(".review-history-decision time").first()).toBeVisible();
  expect(await page.locator(".review-history-decision time").first().getAttribute("datetime")).toBeTruthy();
  expect(await page.locator(".review-reasons").innerText()).not.toMatch(/Good short-form|Comfortable|DURATION_FIT/);
});

test("draft warning reconciles after real save and remote version changes retire old success", async ({page}) => {
  const {path} = await openClip(page);
  const first = Number(await page.getByLabel("First word", {exact:true}).inputValue());
  await page.getByLabel("Last word", {exact:true}).selectOption(String(first+5));
  const frame = await page.getByLabel("Framing", {exact:true}).inputValue();
  await page.getByLabel("Framing", {exact:true}).selectOption(frame==="CENTER"?"FIT_BLUR":"CENTER");
  await page.getByRole("button", {name:"Next clip",exact:true}).click();
  await expect(page.getByText("Save or discard your draft before changing clips or runs.",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Save new version",exact:true}).click();
  await expect(page.locator(".review-message")).toContainText("Version saved.");
  await expect(page.getByText("Save or discard your draft before changing clips or runs.",{exact:true})).toHaveCount(0);
  const current = await (await page.request.get(`${path}/edit`)).json() as EditView;
  const response = await page.request.post(`${path}/edit/versions`,{headers:{"X-Factory-Request":"1","Idempotency-Key":crypto.randomUUID()},data:{
    expected_item_version:current.item_version,based_on_version_id:current.based_on_version_id,first_word:first+1,last_word:first+6,framing_policy:current.framing,
  }});
  expect(response.ok(),await response.text()).toBeTruthy();
  await expect(page.getByText(/This clip changed elsewhere/)).toBeVisible();
  await expect(page.locator(".review-message")).toHaveCount(0);
});
