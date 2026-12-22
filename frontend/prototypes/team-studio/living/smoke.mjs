import assert from "node:assert/strict";
import { chromium, expect } from "@playwright/test";

const url = new URL("../out/Living.html?view=home&robot=demo", import.meta.url);
const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined });
const failures = [];
async function page(width, language, disabled = false) {
  const p = await browser.newPage({ viewport: {width, height: width < 600 ? 844 : 930}, hasTouch: width < 600 });
  p.setDefaultTimeout(6000);
  p.on("pageerror", e => failures.push(e.message));
  await p.route(/^https?:/, route => {
    failures.push("network attempted");
    return route.abort();
  });
  await p.addInitScript(({language, disabled})=>{
    localStorage.setItem("lab.language",language);
    if (disabled) {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function(kind,...args) {
        return kind.startsWith("webgl") ? null : original.call(this,kind,...args);
      };
    }
  },{language,disabled});
  await p.goto(url.href);
  await p.locator(".kd-lab").waitFor();
  return p;
}

try {
  for (const [width, language] of [[1440,"ru"], [1024,"en"], [390,"ru"], [320,"en"]]) {
    const p = await page(width, language);
    try {
      const bot = p.getByRole("button",{name:"KadrDeck · AI Copilot"});
      const canvas = bot.locator("canvas");
      const mode = p.locator(".kd-lab select").first();
      const clip = p.locator(".kd-lab select").nth(1);
      const play = p.locator(".kd-lab button").first();
      const ready = () => expect(canvas).toHaveAttribute("data-frames", /[1-9]/);
      // Check every observable DOM handoff, including the time before useEffect runs.
      const coverage = await bot.evaluateHandle(button => {
        const samples = [];
        const sample = () => {
          const c = button.querySelector("canvas");
          const visible = el => getComputedStyle(el).visibility === "visible";
          samples.push({ svg:visible(button.querySelector("svg")),
            frame:!!c && Number(c.dataset.frames) > 0 && visible(c),
            off:!!button.querySelector(".kd-off") });
        };
        const observer = new MutationObserver(sample);
        observer.observe(button, { childList:true, attributes:true, subtree:true,
          attributeFilter:["data-ready","data-guide"] });
        sample();
        return () => { observer.disconnect(); return samples; };
      });
      const open = async key => {
        if (key) await bot.press(key);
        else if (width < 600) await bot.tap();
        else await bot.click();
        await expect(p.locator(".conversation")).toHaveCount(1);
        await expect(canvas).toHaveCount(0);
        await p.keyboard.press("Escape");
        await expect(p.locator(".conversation")).toHaveCount(0);
      };
      await ready();
      assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth <= innerWidth), true);
      assert.ok(await bot.evaluate(el=>{
        const r=el.getBoundingClientRect();
        return document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===el;
      }));
      if (width >= 1024) {
        for (const button of await p.locator(".satellites button").all()) {
          const box = await button.boundingBox();
          await button.hover();
          await expect(canvas).toHaveAttribute("data-gesture","point");
          assert.deepEqual(await button.boundingBox(),box);
        }
        await mode.selectOption("showcase");
        await ready();
        const enlarge = p.locator(".kd-lab button").nth(1);
        const original = await bot.boundingBox();
        await enlarge.click();
        await expect.poll(async () => (await bot.boundingBox()).width).toBeGreaterThan(original.width);
        for (const degrees of ["45","90","180","0"])
          await p.locator(".kd-lab select").nth(2).selectOption(degrees);
        await enlarge.click();
        await expect(p.locator(".conversation")).toHaveCount(0);
        await clip.selectOption("spin");
        await play.press("Enter");
        await expect(canvas).toHaveAttribute("data-gesture","spin");
        await p.waitForTimeout(780);
        await open();
        await ready();
        await expect(canvas).not.toHaveAttribute("data-gesture", /intro|spin/);
        for (const gesture of ["idle","error","wave"]) {
          await clip.selectOption(gesture);
          await play.click();
          await expect(canvas).toHaveAttribute("data-gesture",gesture);
        }
        // Moving focus away from the play button also emits a descendant blur.
        await play.focus();
        const title = await p.locator(".lead h1").boundingBox();
        await p.mouse.move(title.x + 5, title.y + 5);
        await p.mouse.down();
        await p.mouse.move(title.x + 74, title.y + 8, {steps: 6});
        await expect(canvas).toHaveAttribute("data-gesture","rest");
        const held = await canvas.getAttribute("data-frames");
        await p.waitForTimeout(300);
        assert.equal(await canvas.getAttribute("data-frames"), held);
        await p.mouse.up();
        await p.locator(".lead textarea").first().focus();
        await expect(canvas).toHaveAttribute("data-gesture","rest");
        const frames = await canvas.getAttribute("data-frames");
        await p.waitForTimeout(350);
        assert.equal(await canvas.getAttribute("data-frames"), frames);
        await p.keyboard.press("Tab");
        const busy = p.locator(".kd-lab button").last();
        const gl = await canvas.evaluateHandle(el=>el.getContext("webgl2"));
        await busy.click();
        await expect(canvas).toHaveCount(0);
        await expect.poll(()=>gl.evaluate(g=>g.isContextLost())).toBe(true);
        await gl.dispose();
        await busy.click();
        await ready();
        // Inject browser visibility events without accessing any other windows.
        await p.evaluate(()=>{
          Object.defineProperty(document,"hidden",{value:true,configurable:true});
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await expect(canvas).toHaveCount(0);
        await p.evaluate(()=>{
          delete document.hidden;
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await ready();
        await p.locator(".orbit").evaluate(el=>el.style.transform="translateY(-200vh)");
        await expect(canvas).toHaveCount(0);
        await p.locator(".orbit").evaluate(el=>el.style.removeProperty("transform"));
        await ready();
      }
      await open();
      await ready();
      await p.emulateMedia({reducedMotion:"reduce"});
      await expect(canvas).toHaveCount(0);
      await open("Enter");
      await p.emulateMedia({reducedMotion:"no-preference"});
      await ready();
      for (const value of ["economy","reduced","off"]) {
        await mode.selectOption(value);
        await expect(canvas).toHaveCount(0);
        if (value !== "off") await expect(bot.locator("svg")).toBeVisible();
        await open("Space");
      }
      await mode.selectOption("auto");
      await ready();
      const swaps = await coverage.evaluate(finish => finish());
      await coverage.dispose();
      assert.ok(swaps.some(s => s.frame) && swaps.some(s => s.svg) && swaps.some(s => s.off));
      for (const s of swaps) {
        assert.equal(Number(s.svg) + Number(s.frame) + Number(s.off), 1, JSON.stringify(s));
      }
      await p.locator(".orbitToggle").click();
      await expect(bot).toHaveCount(0);
      await p.locator(".orbitToggle").click();
      await ready();
      await canvas.evaluate(el=>el.getContext("webgl2").getExtension("WEBGL_lose_context").loseContext());
      await expect(canvas).toHaveCount(0);
      await expect(bot.locator("svg")).toBeVisible();
      await open("Enter");
      console.log(width,language,"ok");
    } finally { await p.close(); }
  }
  const p = await page(1440,"en",true);
  await expect(p.locator(".kd-lab strong")).toContainText("WebGL unavailable");
  await p.locator(".kd-bot").click();
  await p.locator(".conversation").waitFor();
  await p.close();
  const guarded = await page(1440,"ru");
  await guarded.goto(url.href.replace("robot=demo","robot=on"));
  await expect(guarded.locator(".kd-bot")).toHaveAttribute("data-guide","svg");
  await expect(guarded.locator("canvas,.kd-lab")).toHaveCount(0);
  await guarded.close();
  assert.deepEqual(failures,[]);
  console.log("WebGL unavailable, offline and page errors checked");
} finally {
  await browser.close();
}
