// Run after build.mjs. The same HTML contains the recipe canvas and the custom board.
import { chromium, expect } from "@playwright/test";
import assert from "node:assert/strict";

const url = new URL("./out/Team-Studio.html", import.meta.url).href;
const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined });
const pane = ".react-flow__pane";
const node = ".react-flow__node";
const camera = ".camera, .wf-camera";
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const near = (a, b) => assert(Math.abs(a - b) < 1.6, `${a} != ${b}`);

async function view(p) {
  return p.locator(".react-flow__viewport").evaluate((el) => {
    const m = new DOMMatrix(getComputedStyle(el).transform);
    return [m.e, m.f, m.a];
  });
}
async function point(locator) {
  const box = await locator.boundingBox();
  assert(box);
  return [box.x + box.width / 2, box.y + box.height / 2];
}
async function background(p) {
  return p.locator(pane).evaluate((el) => {
    const b = el.getBoundingClientRect();
    for (let y = Math.max(0, b.top) + 16; y < Math.min(b.bottom, innerHeight) - 60; y += 14)
      for (let x = b.left + 18; x < b.right - 65; x += 16)
        if (document.elementFromPoint(x, y) === el) return [Math.round(x), Math.round(y)];
    throw Error("No free background");
  });
}
async function drag(p, from, to, during) {
  await p.mouse.move(...from);
  await p.mouse.down();
  await p.mouse.move(...to, { steps: 9 });
  if (during) await during();
  await p.mouse.up();
}
async function fit(p) {
  await p.locator(camera).locator("button").nth(3).click();
  await expect.poll(() => p.locator(pane).evaluate((el) => {
    const b = el.getBoundingClientRect();
    return [...document.querySelectorAll(".react-flow__node")].every((n) => {
      const r = n.getBoundingClientRect();
      const top = document.querySelector(".scroll.pro")?.getBoundingClientRect().top ?? 0;
      return r.top >= top - 1 && r.bottom <= innerHeight + 1 && r.left >= b.left - 1 && r.right <= b.right + 1 && r.top >= b.top - 1 && r.bottom <= b.bottom + 1;
    });
  })).toBe(true);
}
async function touchPan(p) {
  const cdp = await p.context().newCDPSession(p);
  const [x, y] = await background(p);
  const [left, top, z] = await view(p);
  const send = (type, touchPoints) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints });
  await send("touchStart", [{ x, y }]);
  for (let i = 1; i <= 8; i++) await send("touchMove", [{ x: x + i * 6, y: y + i * 4 }]);
  await send("touchEnd", []);
  const moved = await view(p);
  near(moved[0], left + 48);
  near(moved[1], top + 32);
  near(moved[2], z);
  const pair = (gap) => [{ x, y, id: 1 }, { x: x + gap, y, id: 2 }];
  await send("touchStart", pair(25));
  for (let i = 1; i <= 6; i++) await send("touchMove", pair(25 + i * 5));
  await send("touchEnd", []);
  await expect.poll(async () => (await view(p))[2]).toBeGreaterThan(z);
  await cdp.detach();
  await fit(p);
}

async function navigate(p) {
  const cursor = () => p.locator(pane).evaluate((el) => getComputedStyle(el, "::before").cursor);
  const [x, y] = await background(p);
  assert.equal(await cursor(), "grab");
  const [left, top, zoom] = await view(p);
  await drag(p, [x, y], [x + 56, y + 34], async () => expect.poll(cursor).toBe("grabbing"));
  await expect.poll(cursor).toBe("grab");
  const [dx, dy, z] = await view(p);
  near(dx, left + 56);
  near(dy, top + 34);
  assert.equal(zoom, z);
  const b = await p.locator(pane).boundingBox();
  await p.mouse.move(x, y);
  await p.mouse.wheel(0, -100);
  await expect.poll(async () => (await view(p))[2]).toBeGreaterThan(z);
  const [a, c, k] = await view(p);
  near(a, x - b.x - (x - b.x - dx) * k / z);
  near(c, y - b.y - (y - b.y - dy) * k / z);
  const [u, v] = await background(p);
  await drag(p, [u, v], [u + 42, v + 24]);
  const afterZoom = await view(p);
  near(afterZoom[0], a + 42);
  near(afterZoom[1], c + 24);
  await p.mouse.move(...(await background(p)));
  await p.mouse.wheel(0, 100);
  await expect.poll(async () => (await view(p))[2]).toBeLessThan(k);
  await delay(190); // Let the wheel gesture end before switching input modes.
  await p.mouse.click(...(await background(p)));
  await p.keyboard.down("Space");
  const wheel = await view(p);
  await p.mouse.wheel(16, 24);
  await expect.poll(async () => (await view(p))[0]).toBeLessThan(wheel[0]);
  assert.equal((await view(p))[2], wheel[2]);
  await p.keyboard.up("Space");
  await fit(p);
  const card = p.locator(node).first();
  await card.scrollIntoViewIfNeeded();
  await p.mouse.click(...(await background(p)));
  const origin = await point(card);
  const before = await view(p);
  await p.keyboard.down("Space");
  await drag(p, origin, [origin[0] - 25, origin[1] - 21]);
  await p.keyboard.up("Space");
  const moved = await view(p);
  near(moved[0], before[0] - 25);
  near(moved[1], before[1] - 21);
  await fit(p);
  await card.scrollIntoViewIfNeeded();
  const initial = await view(p);
  const [cx, cy] = await point(card);
  await drag(p, [cx, cy], [cx + 23, cy + 14]);
  const final = await point(card);
  // React Flow consumes the first few pixels as a drag threshold.
  assert(Math.abs(final[0] - cx - 23) < 5);
  assert(Math.abs(final[1] - cy - 14) < 5);
  assert.deepEqual(await view(p), initial);
}

async function largeBoard(p, count) {
  await p.goto(url);
  await p.locator(".launchpad").waitFor();
  await p.evaluate((count) => {
    const cycle = ["idea", "script", "frames", "video", "voice", "edit", "review"];
    const nodes = Array.from({ length: count }, (_, i) => ({
      id: "s" + i, kind: cycle[i % cycle.length], note: "", setting: "",
      position: { x: (i % 4) * 260, y: Math.floor(i / 4) * 248 },
    }));
    const item = {
      id: "wide", preset: "story", name: `${count} nodes`, archived: false,
      updated: new Date().toISOString(), versions: [], graph: { nodes, edges: [], group: [] },
    };
    localStorage.setItem("factory.workflow.preview.v1.offline-0", JSON.stringify({ current: item.id, items: [item] }));
    localStorage.setItem("wf.mode", "pro");
  }, count);
  await p.locator(".quickLinks button").first().click();
  await p.locator(".wf-project-name button").first().click();
  await p.locator(".wf-row").filter({ hasText: `${count} nodes` }).click();
  await expect(p.locator(node)).toHaveCount(count);
  await p.locator('.wf-camera [title="100%"]').click();
  await fit(p);
  await expect(p.locator(node)).toHaveCount(count);
}

try {
  for (const width of [320, 390, 760, 1024, 1440]) {
    const p = await browser.newPage({
      viewport: { width, height: width === 320 ? 568 : width === 390 ? 844 : width === 1024 ? 768 : 900 },
      hasTouch: width <= 760,
      reducedMotion: "reduce",
    });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.setDefaultTimeout(5000);
    await p.addInitScript((lang) => localStorage.setItem("lab.language", lang), width === 760 || width === 1440 ? "en" : "ru");
    await p.goto(url);
    await p.locator("[data-template=story]").first().click();
    await p.locator("[data-view=pro]").click();
    await p.locator(node).first().waitFor();
    await delay(240); // Wait for the debounced initial resize fit.
    const draft = () => p.evaluate(() => JSON.parse(localStorage.getItem("acf.team.ux.v2/offline-0")).items[0].draft);
    const pos = width <= 760 ? "phone" : "positions";
    const original = (await draft())[pos]?.research;
    await navigate(p);
    const saved = (await draft())[pos].research;
    assert.notDeepEqual(saved, original);
    await p.reload();
    await p.locator(node).first().waitFor();
    await delay(240);
    assert.deepEqual((await draft())[pos].research, saved);
    assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (width <= 760) {
      await fit(p);
      await touchPan(p);
    }
    console.log("recipe", width, await view(p));
    if (width > 760) {
      const port = (id, kind) => p.locator(`[data-node="${id}"] .${kind}[data-handleid=dialog]`);
      const before = await view(p);
      await drag(p, await point(port("hook", "source")), await point(port("voice", "target")));
      await expect.poll(async () => (await draft()).edges.find((w) => w.port === "dialog")?.source).toBe("hook");
      assert.deepEqual(await view(p), before);
      await p.locator(".brand").click();
      await p.locator(".quickLinks button").first().click();
      await p.locator(".wf.board").waitFor();
      for (const i of [0, 1]) {
        await p.locator(".wf-add").click();
        await p.locator(".wf-picker [draggable]").nth(i).click();
      }
      await delay(220);
      await navigate(p);
      const start = await view(p);
      await drag(p, await point(p.locator("[data-kind=idea] .source")), await point(p.locator("[data-kind=script] .target")));
      await expect(p.locator(".react-flow__edge")).toHaveCount(1);
      assert.deepEqual(await view(p), start);
      const sample = await browser.newPage({ viewport: p.viewportSize(), reducedMotion: "reduce" });
      sample.on("pageerror", (e) => errors.push(e.message));
      await largeBoard(sample,50);
      const larger = await browser.newPage({ viewport: p.viewportSize(), reducedMotion: "reduce" });
      await largeBoard(larger,100);
      await larger.close();
      await sample.close();
      console.log("custom board + Fit 50/100", width, start);
    }
    assert.deepEqual(errors, []);
    await p.close();
  }
} finally {
  await browser.close();
}
