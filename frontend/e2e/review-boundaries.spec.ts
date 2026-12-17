import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";
import type { ReviewRun } from "../src/review/types";

// Synthetic DTO acceptance only. No Factory server, private media or worker is used.
test.use({ serviceWorkers: "block" });
function cueAudio() {
  const pcm = Buffer.alloc(40_000, 128); // Five seconds of unsigned 8-bit PCM at 8 kHz.
  const header = Buffer.alloc(44);
  header.write("RIFF");
  header.writeUInt32LE(36 + pcm.length, 4);
  header.write("WAVEfmt ", 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(8000, 24);
  header.writeUInt32LE(8000, 28);
  header.writeUInt16LE(1, 32);
  header.writeUInt16LE(8, 34);
  header.write("data", 36);
  header.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([header, pcm]);
}
async function setup(page: Page, language: "en" | "ru" = "en", seed = false, untimed: number[] = [],
  durations: Record<number, number> = {}, media = false, lines: Record<number,string> = {}) {
  const f = reviewFixture();
  const data = fixtureResponses();
  const currentRange = { ...f.edit.range, first_word: 3, last_word: 8,
    start_us: 1_250_000, end_us: 4_750_000, duration_us: 3_500_000 };
  const version = { ...f.edit.version!, id: "fixture-v2", version_no: 2, range: currentRange };
  const words = f.edit.words.map(original => {
    const w = { ...original, text:lines[original.index] ?? original.text };
    const duration = untimed.includes(w.index) ? 0 : durations[w.index];
    return duration === undefined ? w : { ...w, end_us: w.start_us + duration };
  });
  const edit = { ...f.edit, words, item_version: 2, range: currentRange, version,
    based_on_version_id: version.id };
  data[f.path + "/edit"] = seed ? { ...f.edit, words, persisted: false, version: null, based_on_version_id: null } : edit;
  data[f.path + "/edit/versions"] = seed ? { ...f.history, versions: [] } : { ...f.history, item_version: 2,
    versions: [{ ...f.history.versions[0]!, is_current: false }, { ...version, reviews: [] }] };
  const item = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0]!.items[0]!;
  Object.assign(item, { item_version: seed ? 1 : 2, current_edit_version_id: seed ? null : version.id,
    edit: seed ? { ...f.item.edit, persisted: false, version_no: null } : { ...f.item.edit, range: currentRange, version_no: 2 } });
  if (media) item.preview = { available: true, artifact_id: "fixture-preview" };
  const audio = media ? cueAudio() : null;
  data["/api/ui/preferences"] = { language };
  let artifact = "fixture-master-v2";
  data[f.path + "/approval-render"] = { item_version: seed ? 1 : 2, approval_render: seed
    ? { state: "NOT_STARTED", edit_version_id: null }
    : { state: "READY", edit_version_id: version.id, artifact_id: artifact } };
  const audit = { mutations: [] as string[], unexpected: [] as string[], errors: [] as string[] };
  page.on("pageerror", error => audit.errors.push(error.message));
  await page.addInitScript(lang => { localStorage.setItem("aicf.lang", lang); localStorage.setItem("aicf.upcoming", "0"); }, language);
  await page.route("**/*", async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== new URL(test.info().project.use.baseURL!).origin) { audit.unexpected.push("external"); return route.abort(); }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (request.method() !== "GET") {
      audit.mutations.push(request.method() + " " + url.pathname);
      return route.fulfill({ status: 409, json: { detail: { code: "STALE_VERSION", message: "FIXTURE conflict" } } });
    }
    if (audio && (url.pathname === f.path + "/preview" || url.pathname.startsWith(f.path + "/approval-renders/"))) {
      const range = /^bytes=(\d+)-(\d*)$/.exec(request.headers()["range"] ?? "");
      if (!range) return route.fulfill({ contentType: "audio/wav", headers:{"Accept-Ranges":"bytes"}, body:audio });
      const start = Number(range[1]);
      const end = range[2] ? Math.min(Number(range[2]),audio.length-1) : audio.length-1;
      return route.fulfill({status:206,contentType:"audio/wav",headers:{
        "Accept-Ranges":"bytes","Content-Range":`bytes ${start}-${end}/${audio.length}`,
      },body:audio.subarray(start,end+1)});
    }
    if (url.pathname.startsWith(f.path + "/approval-renders/")) return route.fulfill({ status: 204 });
    if (url.pathname in data) return route.fulfill({ json: data[url.pathname] });
    audit.unexpected.push(url.pathname); return route.fulfill({ status: 418 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + f.item.id);
  await expect(page.getByLabel(language === "ru" ? "Первое слово" : "First word", { exact: true })).toHaveValue(seed ? "0" : "3");
  return { audit, data, f, replaceMaster() {
    artifact = "fixture-replacement";
    data[f.path + "/approval-render"] = { item_version: 2, approval_render: { state: "READY", edit_version_id: version.id, artifact_id: artifact } };
  } };
}
function readOnly(audit: Awaited<ReturnType<typeof setup>>["audit"]) {
  expect(audit.mutations).toEqual([]); expect(audit.unexpected).toEqual([]); expect(audit.errors).toEqual([]);
}
test("FIXTURE a cross-clip topic click seeks once in the original preview, without seeking a master", async ({ page }) => {
  const { audit, data, f } = await setup(page, "en", false, [], {}, true);
  const run = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0]!;
  run.local_topic = "Ocean";
  (data[f.path + "/edit"] as typeof f.edit).words[6]!.text = "ocean!";
  await page.locator(".review-clip").nth(1).click();
  await expect(page).toHaveURL(/clip=fixture-clip-1/);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("0");
  await page.locator(".review-topics summary").click();
  await page.getByRole("button", { name: "#1 · ocean · 00:03.000" }).click();
  const video = page.locator("video");
  await expect(video).toHaveAttribute("src", f.path + "/preview");
  // v2 starts at 1.25s. The S1 preview still starts at 0, plus 500 ms of pre-roll.
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeCloseTo(2.5, 2);
  expect(await video.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true);
  await expect(page.getByLabel("First word", { exact: true })).toHaveValue("3");
  readOnly(audit);
});

for (const language of ["en", "ru"] as const) {
  test(`FIXTURE warning seeks only the source preview at saved and draft points (${language})`, async ({page}) => {
    const ru = language === "ru";
    await page.setViewportSize({width:ru ? 390 : 1280,height:900});
    const {audit,f} = await setup(page, language, false, [3,7,10,11], {6:10_600_000}, true);
    const video = page.locator("video");
    const saved = page.locator(".review-saved-cut");
    const draft = page.locator(".review-draft-cut");
    const master = page.getByRole("button",{name:ru ? "Текущий master" : "Current master",exact:true});
    const preview = page.getByRole("button",{name:ru ? "Превью S1" : "S1 preview",exact:true});
    const approval = page.getByRole("button",{name:ru ? "Одобрить master" : "Approve master",exact:true});
    const last = page.getByLabel(ru ? "Последнее слово" : "Last word",{exact:true});

    async function expectSourceAt(seconds: number) {
      await expect(video).toHaveAttribute("src",f.path+"/preview");
      await expect.poll(() => video.evaluate((v:HTMLVideoElement) => v.currentTime)).toBeCloseTo(seconds,2);
      await expect.poll(() => video.evaluate((v:HTMLVideoElement) => v.paused)).toBe(true);
      await expect(approval).toBeDisabled();
      await expect(page.locator(".review-seek-notice")).toContainText(ru ? "Предпросмотр предложения открыт" : "Suggestion preview is positioned");
    }
    await master.click();
    await expect(video).toHaveAttribute("src",f.path+"/approval-renders/fixture-master-v2");
    await saved.getByRole("button",{name:ru ? "К началу в предпросмотре" : "Go to opening in preview"}).press("Enter");
    await expectSourceAt(1);
    if (ru) await page.getByRole("tab",{name:"Границы",exact:true}).click();
    await saved.getByRole("button",{name:ru ? "К слову в предпросмотре" : "Go to word in preview"}).click();
    await expectSourceAt(2.5);
    if (ru) await page.getByRole("tab",{name:"Границы",exact:true}).click();
    await last.selectOption("7");
    await draft.getByRole("button",{name:ru ? "К концу в предпросмотре" : "Go to ending in preview"}).click();
    await expectSourceAt(3);
    if (ru) await page.getByRole("tab",{name:"Границы",exact:true}).click();
    await last.selectOption("10"); // Exactly the end of the source preview.
    await draft.getByRole("button",{name:ru ? "К концу в предпросмотре" : "Go to ending in preview"}).click();
    await expectSourceAt(4.5);
    if (ru) await page.getByRole("tab",{name:"Границы",exact:true}).click();
    await last.selectOption("11");
    await expect(draft.getByRole("button",{name:ru ? "К концу в предпросмотре" : "Go to ending in preview"})).toHaveCount(0);
    await expect(saved).toContainText("v2");
    await expect(preview).toHaveAttribute("aria-pressed","true");
    readOnly(audit);
  });

  test(`FIXTURE advisory long word follows the selected cut (${language})`, async ({ page }) => {
    const ru = language === "ru";
    await page.setViewportSize({ width: ru ? 390 : 1280, height: 900 });
    const { audit } = await setup(page, language, false, [], { 6: ru ? 8_000_000 : 10_600_000, 7: 2_480_000 });
    const first = page.getByLabel(ru ? "Первое слово" : "First word", { exact: true });
    const last = page.getByLabel(ru ? "Последнее слово" : "Last word", { exact: true });
    const saved = page.locator(".review-saved-cut");
    const draft = page.locator(".review-draft-cut");
    const message = ru ? "У слова в расшифровке необычно длинный интервал." : "A transcript word has an unusually long timestamp.";
    const times = ru ? "00:03.000 → 00:11.000" : "00:03.000 → 00:13.600";

    await expect(saved).toContainText(message);
    await expect(saved).toContainText(times);
    await expect(first).toHaveAttribute("aria-describedby", /saved-long-word/);
    await last.selectOption("7");
    await expect(draft).toContainText(times);
    await expect(last).toHaveAttribute("aria-describedby", /draft-long-word/);
    await expect(page.getByRole("button", { name: ru ? "Сохранить новую версию" : "Save new version", exact: true })).toBeEnabled();
    await first.selectOption("7");
    await last.selectOption("8");
    await expect(draft).not.toContainText(message);
    await expect(first).not.toHaveAttribute("aria-describedby", /long-word/);
    await expect(saved).toContainText(times);
    readOnly(audit);
  });

  test(`FIXTURE zero-duration warnings follow the saved and draft boundaries (${language})`, async ({ page }, info) => {
    const ru = language === "ru";
    const originalFirst = ru ? 0 : 3;
    const { audit } = await setup(page, language, ru, [originalFirst, 7]);
    const first = page.getByLabel(ru ? "Первое слово" : "First word", { exact: true });
    const last = page.getByLabel(ru ? "Последнее слово" : "Last word", { exact: true });
    const saved = page.locator(".review-saved-cut");
    const draft = page.locator(".review-draft-cut");
    const startWarning = ru ? "У первого слова нулевая длительность." : "The first transcript word has zero duration.";
    const endWarning = ru ? "У последнего слова нулевая длительность." : "The last transcript word has zero duration.";
    const bothWarning = ru ? "У слов на обеих границах нулевая длительность." : "Both boundary words have zero duration.";

    await expect(saved).toContainText(startWarning);
    await expect(first).toHaveAttribute("aria-describedby", /saved-boundary-warning/);
    await first.selectOption("4");
    await expect(saved).toContainText(startWarning);
    await expect(draft.locator(".review-alert")).toHaveCount(0);
    await expect(first).not.toHaveAttribute("aria-describedby", /saved-boundary-warning/);
    await last.selectOption("7");
    await expect(draft).toContainText(endWarning);
    await expect(last).toHaveAttribute("aria-describedby", /draft-boundary-warning/);
    await first.selectOption(String(originalFirst));
    await expect(draft).toContainText(bothWarning);
    await expect(page.getByRole("button", { name: ru ? "Сохранить новую версию" : "Save new version", exact: true })).toBeEnabled();
    await page.locator(".review-cut-context").screenshot({ path: info.outputPath("untimed-cut-boundaries.png") });
    readOnly(audit);
  });
}

for (const language of ["en", "ru"] as const) for (const width of [1280, 820, 390, 360]) {
  test(`FIXTURE boundary context preserves saved cut, draft, focus and source at ${width} (${language})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    const { audit, f } = await setup(page, language);
    const first = page.getByLabel(language === "ru" ? "Первое слово" : "First word", { exact: true });
    const last = page.getByLabel(language === "ru" ? "Последнее слово" : "Last word", { exact: true });
    const context = page.getByRole("region", { name: language === "ru" ? "Границы клипа" : "Cut boundaries", exact: true });
    const saved = context.locator(".review-saved-cut");
    const draft = context.locator(".review-draft-cut");
    const playback = page.getByRole("region", { name: language === "ru" ? "Источник воспроизведения" : "Playback source", exact: true });
    await expect(saved).toContainText("v2");
    await expect(saved).toContainText("00:01.250");
    await expect(saved).toContainText("00:04.750");
    await expect(saved).toContainText("00:03.500");
    await expect(playback).toContainText("00:00.000 → 00:05.000");
    await expect(draft).toHaveCount(0);
    await first.focus();
    await first.selectOption("4"); await last.selectOption("7"); await last.focus();
    await expect(last).toBeFocused();
    await expect(draft).toContainText("00:02.000");
    await expect(draft).toContainText("00:04.000");
    await expect(draft).toContainText("≈ 00:02.000");
    await expect(saved).toContainText("00:01.250");
    await expect(playback).toContainText("00:00.000 → 00:05.000");
    const draftKey = "aicf.review-draft:gaming:" + f.item.id;
    await expect.poll(() => page.evaluate(key => sessionStorage.getItem(key), draftKey)).toContain('"first":4');
    const stored = await page.evaluate(key => sessionStorage.getItem(key), draftKey);
    await page.setViewportSize({ width: width === 1280 ? 390 : 1280, height: 900 });
    await expect(last).toBeFocused();
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(key => sessionStorage.getItem(key), draftKey)).toBe(stored);
    await expect(page).toHaveURL(/a\/gaming\/review\?run=fixture-run&clip=fixture-clip-0$/);
    await expect(first).toHaveAttribute("aria-describedby", /boundary-help/);
    expect(await context.evaluate(el => !!el.closest('[aria-live], [role="status"], [role="alert"]'))).toBe(false);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const size = await first.evaluate(el => parseFloat(getComputedStyle(el).fontSize));
    expect(size).toBeGreaterThanOrEqual(13);
    await context.scrollIntoViewIfNeeded();
    await page.screenshot({ path: info.outputPath(`boundaries-${language}-${width}.png`), fullPage: true });
    readOnly(audit);
  });
}
test("FIXTURE invalid draft and version conflict never present an authoritative new cut", async ({ page }) => {
  const { audit, f } = await setup(page);
  const first = page.getByLabel("First word", { exact: true });
  await first.selectOption("10");
  await expect(page.locator(".review-draft-cut")).toContainText("—");
  await expect(page.getByRole("button", { name: "Save new version", exact: true })).toBeDisabled();
  await first.selectOption("4");
  const key = "aicf.review-draft:gaming:" + f.item.id;
  await expect.poll(() => page.evaluate(k => sessionStorage.getItem(k), key)).toContain('"first":4');
  const stored = await page.evaluate(k => sessionStorage.getItem(k), key);
  await page.getByRole("button", { name: "Save new version", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "This clip changed elsewhere." })).toBeVisible();
  await expect(first).toHaveValue("4");
  await expect(page.locator(".review-saved-cut")).toContainText("00:01.250");
  expect(await page.evaluate(k => sessionStorage.getItem(k), key)).toBe(stored);
  expect(audit.mutations).toEqual(["POST " + f.path + "/edit/versions"]);
  expect(audit.unexpected).toEqual([]); expect(audit.errors).toEqual([]);
});
test("FIXTURE virtual seed is not labelled as a saved version", async ({ page }) => {
  const { audit } = await setup(page, "en", true);
  const saved = page.locator(".review-saved-cut");
  await expect(saved).toContainText("Initial cut");
  await expect(saved).not.toContainText("Saved cut");
  await expect(saved).not.toContainText("v1");
  readOnly(audit);
});
test("FIXTURE playback range requires explicitly selected current master", async ({ page }) => {
  const control = await setup(page);
  const playback = page.getByRole("region", { name: "Playback source", exact: true });
  await page.getByRole("button", { name: "Current master", exact: true }).click();
  await expect(playback).toContainText("Current master · v2");
  await expect(playback).toContainText("00:01.250 → 00:04.750");
  control.replaceMaster();
  await expect(playback).toContainText("No current master selected");
  await expect(playback).not.toContainText("00:01.250");
  await expect(page.getByRole("button", { name: "Approve master", exact: true })).toBeDisabled();
  readOnly(control.audit);
});


test("FIXTURE successful save replaces the estimate with API boundaries and keeps the S1 preview", async ({ page }) => {
  const { audit, data, f } = await setup(page);
  let saves = 0;
  await page.route("**" + f.path + "/edit/versions", async route => {
    if (route.request().method() !== "POST") return route.fallback();
    saves++;
    const body = route.request().postDataJSON();
    expect(body).toMatchObject({ expected_item_version: 2, based_on_version_id: "fixture-v2", first_word: 4, last_word: 7 });
    const range = { ...f.edit.range, first_word: 4, last_word: 7, start_us: 1_750_000, end_us: 4_250_000, duration_us: 2_500_000 };
    const version = { ...f.edit.version!, id: "fixture-v3", version_no: 3, range, based_on_version_id: "fixture-v2" };
    data[f.path + "/edit"] = { ...f.edit, item_version: 3, range, version, based_on_version_id: version.id };
    const history = data[f.path + "/edit/versions"] as typeof f.history;
    data[f.path + "/edit/versions"] = { ...history, item_version: 3,
      versions: [...history.versions.map(v => ({ ...v, is_current: false })), { ...version, reviews: [] }] };
    data[f.path + "/approval-render"] = { item_version: 3, approval_render: { state: "NOT_STARTED", edit_version_id: version.id } };
    const item = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0]!.items[0]!;
    Object.assign(item, { item_version: 3, current_edit_version_id: version.id,
      edit: { ...item.edit, range, version_no: 3 } });
    return route.fulfill({ json: { version } });
  });
  await page.getByLabel("First word", { exact: true }).selectOption("4");
  await page.getByLabel("Last word", { exact: true }).selectOption("7");
  await expect(page.locator(".review-draft-cut")).toContainText("≈ 00:02.000");
  await page.getByRole("button", { name: "Save new version", exact: true }).click();
  await expect(page.locator(".review-saved-cut")).toContainText("v3");
  await expect(page.locator(".review-saved-cut")).toContainText("00:01.750");
  await expect(page.locator(".review-saved-cut")).toContainText("00:04.250");
  await expect(page.locator(".review-saved-cut")).toContainText("00:02.500");
  await expect(page.locator(".review-draft-cut")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Playback source", exact: true })).toContainText("00:00.000 → 00:05.000");
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("aicf.review-draft:gaming:fixture-clip-0"))).toBeNull();
  expect(saves).toBe(1);
  readOnly(audit); // The one explicitly handled save above is the only permitted mutation.
});

for (const language of ["ru","en"] as const) {
  test(`FIXTURE exact phrase sends only the selected source time, then proposes a draft (${language})`, async ({page}) => {
    const ru=language==="ru";
    const [a,b] = ru ? ["Вот,", "контур."] as const : ["Right,", "here."] as const;
    const {audit,f}=await setup(page,language,false,[],{},true,{1:a,2:b,6:a,7:b,11:a,12:b});
    const find=page.getByRole("searchbox",{name:ru?"Найти слово":"Find a word",exact:true});
    const first=page.getByLabel(ru?"Первое слово":"First word",{exact:true});
    const last=page.getByLabel(ru?"Последнее слово":"Last word",{exact:true});
    const btn=(name:string)=>page.getByRole("button",{name,exact:true});
    const cue=btn(ru?"К началу фразы в исходном превью":"Cue original at match");
    const next=btn(ru?"Следующее совпадение":"Next match");
    const stage=btn(ru?"Задать границы по фразе":"Use phrase as draft range");
    await btn(ru?"Текущий master":"Current master").click();
    await find.fill(ru?"вот контур":"right here");
    await expect(page.locator(".review-transcript mark")).toHaveCount(2);
    await next.click();
    await expect(page.getByText(/2 \/ 3 · .*00:03.000/)).toBeVisible();
    await cue.click();
    const media=page.locator("video");
    await expect(media).toHaveAttribute("src",f.path+"/preview");
    await expect.poll(()=>media.evaluate((v:HTMLVideoElement)=>v.currentTime)).toBeCloseTo(3,2);
    expect(await media.evaluate((v:HTMLVideoElement)=>v.paused)).toBe(true);
    await expect(first).toHaveValue("3");
    await expect(last).toHaveValue("8");
    await stage.click();
    await expect(first).toHaveValue("6");
    await expect(last).toHaveValue("7");
    await next.click();
    await expect(cue).toBeDisabled();
    await expect(btn(ru?"Сохранить новую версию":"Save new version")).toBeEnabled();
    await expect(btn(ru?"Одобрить master":"Approve master")).toBeDisabled();
    readOnly(audit);
  });
}

test("FIXTURE overlapping words keep manual choice and no automatic cut",async({page})=>{
  const {audit}=await setup(page,"en",false,[],{4:600000},true,{4:"take",5:"care"});
  await page.getByLabel("Find a word",{exact:true}).fill("take care");
  await expect(page.getByText(/Overlapping times/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Use phrase as draft range"})).toBeDisabled();
  await expect(page.getByRole("button",{name:"Cue original at match"})).toBeEnabled();
  readOnly(audit);
});
