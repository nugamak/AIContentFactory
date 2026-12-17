import { chromium, expect } from "@playwright/test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
const url = new URL("./out/Team-Studio.html", import.meta.url).href;
const out = fileURLToPath(new URL("./out/", import.meta.url));
const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined, headless: true });
const errors = [];
try {
  for (const lang of ["ru", "en"])
    for (const [width, height] of [
      [1440, 900],
      [1024, 768],
      [390, 844],
    ]) {
      const p = await browser.newPage({
        viewport: { width, height },
        reducedMotion: "reduce",
        serviceWorkers: "block",
      });
      p.setDefaultTimeout(5000);
      p.on("pageerror", (err) => errors.push(err.message));
      await p.route("**/*", (route) => {
        const u = new URL(route.request().url());
        if (["file:", "data:", "blob:"].includes(u.protocol)) return route.continue();
        errors.push(u.protocol);
        return route.abort();
      });
      const click = async (selector) => p.locator(selector).first().click();
      const close = () => p.keyboard.press("Escape");
      const docs = () =>
        p.evaluate(() =>
          Object.keys(localStorage)
            .filter((k) => k.startsWith("acf.team."))
            .map((k) => JSON.parse(localStorage[k]))
            .map((s) => s.items.find((x) => x.draft.uid === s.current)),
        );
      const snap = async (label) => {
        await p.evaluate(() => document.fonts.ready);
        await p.mouse.move(1, 1);
        const layout = await p.evaluate(() =>
          Math.max(
            ...Array.from(
              document.querySelectorAll("html,.top,dialog,.body,.directorFlow,.dirTimeline,.dirStrip"),
            ).map((el) => el.scrollWidth - el.clientWidth),
          ),
        );
        assert(layout <= 1, label + " overflow " + width + " " + layout);
        await p.screenshot({ path: out + "director-" + lang + "-" + label + "-" + width + ".png" });
      };
      await p.goto(url);
      if (lang === "en") {
        await p.evaluate(() => {
          localStorage.setItem("lab.language", "en");
          localStorage.setItem("lab.account", "food");
        });
        await p.reload();
      }
      await p.locator(".top .copilotKey").press("Enter");
      await snap("entry");
      await p.locator("[data-director]").press("Enter");
      await expect(p.locator(".directorFlow h3")).toBeFocused();
      // A custom brief starts empty. Typing a name must not collapse shared fields.
      await p.locator("[data-idea]").fill(lang === "ru" ? "Тест карандаша" : "Pencil test");
      await p.locator("[data-goal]").fill(lang === "ru" ? "Сравнить штрихи" : "Compare strokes");
      await click("[data-next=brief]");
      await p.locator("[data-shared=actor]").pressSequentially("Alex");
      await expect(p.locator("[data-shared=actor]")).toHaveValue("Alex");
      await expect(p.locator("[data-shared=actor]")).toBeFocused();
      await expect(p.locator("[data-next=edit]")).toBeDisabled();
      await close();
      await p.locator(".top .copilotKey").press("Enter");
      await click("[data-director]");
      await click("[data-mira]");
      await snap("idea");
      const original = await p.locator("[data-source]").inputValue();
      await click("[data-next=brief]");
      await click('[data-shot="1"]');
      await p.locator(".directorFlow").evaluate((el) => (el.closest(".body").scrollTop = 0));
      await snap("editor");
      await click(".dirPrompt summary");
      const note = p.locator(".dirPrompt p");
      await note.scrollIntoViewIfNeeded();
      await snap("prompt");
      await click('[data-shot="2"]');
      const end = lang === "en" ? "It was right here!" : "Вот ты где, шестерёнка!";
      const dialogue = p.locator("[data-field=dialogue]");
      await dialogue.fill("");
      await expect(p.locator("[data-next=edit]")).toBeDisabled();
      await dialogue.fill(end);
      await click(".dirAudio summary");
      await p
        .locator("[data-field=pronunciation]")
        .fill(lang === "en" ? "Pause before here" : "Пауза перед последним словом");
      await expect(p.locator(".dirOriginal p")).toHaveText(original);
      await click(".dirMeta button");
      await click("[data-next=brief]");
      await click('[data-shot="2"]');
      await expect(dialogue).toHaveValue(end);
      await expect(p.locator("[data-field=pronunciation]")).toHaveValue(
        lang === "en" ? "Pause before here" : "Пауза перед последним словом",
      );
      await click("[data-next=edit]");
      await snap("proposal");
      assert.equal((await docs()).length, 0);
      await expect(p.locator("[data-next=check]")).toHaveCount(0);
      await click("[data-next=proposal]");
      await expect(p.locator(".dirCheck")).toContainText("NEEDS_SETUP");
      await p.locator("[data-next=check]").scrollIntoViewIfNeeded();
      await snap("check");
      assert.equal((await docs()).length, 0);
      await click(".dirMeta button");
      await expect(p.locator("[data-next=check]")).toHaveCount(0);
      await click("[data-next=edit]");
      await click("[data-next=proposal]");
      await click("[data-next=check]");
      await expect(p.locator(".topic")).toBeVisible();
      const [doc] = await docs();
      assert.equal(doc.draft.direction.shots[2].dialogue, end);
      assert.equal(doc.draft.direction.brief.source, original);
      assert.equal(doc.versions.length, 2);
      assert(!doc.draft.nodes.script.output.includes(end));
      await click(".top .checkDraft");
      await click("[data-handoff] summary");
      await expect(p.locator("[data-handoff]")).toContainText("Creative Library");
      await snap("handoff");
      await close();
      await p.reload();
      await click("[data-view=pro]");
      await expect(p.locator(".tile")).toHaveCount(10);
      await p.waitForTimeout(380);
      await snap("workflow");
      await click(".top .copilotKey");
      await click("[data-director]");
      await click('[data-shot="2"]');
      await expect(dialogue).toHaveValue(end);
      await close();
      await expect(p.locator(".top .copilotKey")).toBeFocused();
      await click(".top .copilotKey");
      await click('[data-example="5"]');
      await click("[data-validate]");
      await click("[data-confirm]");
      await expect(p.locator(".top select")).toHaveValue(lang === "ru" ? "food" : "gaming");
      const records = await docs();
      assert.equal(records.length, 2);
      const copy = records.find((x) => x.draft.uid !== doc.draft.uid);
      assert(!copy.draft.direction && !copy.draft.brief && !copy.versions.length);
      assert.deepEqual(copy.draft.edges, doc.draft.edges);
      await p.close();
      console.log(lang, width, "passed");
    }
  assert.deepEqual(errors, []);
  console.log("Browser", browser.version(), "no remote requests");
} finally {
  await browser.close();
}
