import { chromium, expect } from "@playwright/test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { mkdirSync, writeFileSync } from "node:fs";
const url = new URL("./out/Team-Studio.html", import.meta.url).href;
const out = fileURLToPath(new URL("./out/", import.meta.url));
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: process.env.STUDIO_BROWSER || undefined, headless: true });
try {
  const requests = [];
  const p = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    serviceWorkers: "block",
    reducedMotion: "reduce",
  });
  const shot = async (label) => {
    await p.evaluate(() => document.fonts.ready);
    await p.screenshot({ path: out + label + ".png" });
  };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  p.on("pageerror", (err) => requests.push(err.message));
  await p.route("**/*", (route) => {
    const protocol = new URL(route.request().url()).protocol;
    if (["blob:", "file:", "data:"].includes(protocol)) return route.continue();
    requests.push(protocol);
    return route.abort();
  });

  const b = (name) => p.getByRole("button", { name, exact: true });
  const press = (sel) => p.locator(sel).first().click();
  const close = () => p.keyboard.press("Escape");
  await p.goto(url);
  await p.locator(".launchpad").waitFor();
  await shot("start-local");
  for (const k of ["story", "shorts", "product"]) {
    await press("[data-template=" + k + "]");
    await expect(p.locator(".phases details")).toHaveCount(3);
    await press(".brand");
  }
  const prompt = p.locator(".launchpad textarea");
  await prompt.fill("Собери Workflow для ежедневных Shorts про автомобили");
  await prompt.press("Enter");
  await expect(p.locator("[data-confirm]")).toHaveCount(0);
  await press("[data-validate]");
  await expect(p.locator(".checkResult")).toContainText("NEEDS_SETUP");
  await press("[data-confirm]");
  await expect(p.locator(".topic")).toContainText("автомобили");
  await press(".top .copilotKey");
  await press('[data-example="2"]');
  await press("[data-validate]");
  await press("[data-confirm]");
  await expect(p.locator("[data-role=blend]")).toHaveCount(1);
  await p.reload();
  await expect(p.locator("[data-role=blend]")).toHaveCount(1);
  await press(".docAction");
  await press("[data-undo]");
  await expect(p.locator("[data-role=blend]")).toHaveCount(0);
  await expect(p.locator("[data-role=video]")).toHaveCount(1);
  await press(".brand");
  await press(".quickLinks button");
  await p.locator(".wf.board").waitFor();
  await shot("original-blank");
  await press(".returnTeam");
  await press("dialog [data-template=team]");
  await expect(p.locator(".row")).toHaveCount(10);
  await press(".actions .action");
  await expect(p.locator(".readiness")).toContainText("UNAVAILABLE");
  await close();
  await press(".top .stop");
  await expect(p.locator("dialog .action:enabled")).toHaveCount(0);
  await close();
  await press(".top .profile");
  await p.getByRole("button", { name: /Язык интерфейса/ }).click();
  await close();
  await press(".docAction");
  await b("Rename").click();
  await p
    .locator("dialog input")
    .fill("A very long workflow name to check truncation on mobile and desktop · 001");
  await b("Save").click();
  await expect(p.locator(".docAction")).toContainText("Saved locally");
  await press(".topic");
  await p.locator("dialog textarea").fill("A single long topic to preserve across accounts");
  await close();
  const sizes = [];
  for (const [w, h] of [
    [1440, 900],
    [1024, 768],
    [390, 844],
    [320, 730],
  ]) {
    await p.setViewportSize({ width: w, height: h });
    for (const v of ["A", "B"]) {
      await press(".top .profile");
      await press("[data-set=" + v + "]");
      await wait(100);
      const check = async (label) => {
        const dim = await p.evaluate(() => {
          const ui = document.querySelectorAll(".top button, .top .account");
          const boxes = [...ui].filter((i) => i.offsetWidth).map((i) => i.getBoundingClientRect());
          const collisions = boxes.some((a, i) =>
            boxes
              .slice(i + 1)
              .some(
                (b) =>
                  Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
                  Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1,
              ),
          );
          return {
            overflow: Math.max(
              ...[
                document.documentElement,
                ...document.querySelectorAll(".top,.scroll,.viewbar,.panel .body"),
              ].map((e) => e.scrollWidth - e.clientWidth),
            ),
            collisions,
            animations: document.getAnimations().length,
          };
        });
        sizes.push({ w, v, label, ...dim });
        assert(dim.overflow <= 1 && !dim.collisions && !dim.animations, JSON.stringify(sizes.at(-1)));
      };
      await check("closed");
      if (w !== 320) await shot("en-" + v + "-" + w);
      if (w <= 390) {
        await p.locator(".burger").press("Enter");
        await p.locator("dialog.menu").waitFor();
        await press(".drawer .stop");
        await expect(p.locator("dialog.stop")).toBeVisible();
        await close();
      } else {
        await press("[data-rail]");
        await check("open");
        await press("[data-rail]");
      }
      await press("[data-view=pro]");
      await expect(p.locator(".tile")).toHaveCount(12);
      await wait(250);
      await check("board");
      if (w === 1440 && v === "A") {
        const viewport = p.locator(".react-flow__viewport");
        await p.locator(".canvas").hover({ position: { x: 50, y: 45 } });
        await expect(viewport).toHaveCSS("will-change", "transform");
        await expect(p.locator(".tile").first()).toHaveCSS("will-change", "auto");
        await p.mouse.move(1, 1);
        await expect(viewport).toHaveCSS("will-change", "auto");
      }
      await p.locator(".react-flow__node").first().press("Enter");
      await expect(p.locator(".docked,dialog.node")).toContainText("Researcher");
      await close();
      await press("[data-view=simple]");
    }
  }
  await p.setViewportSize({ width: 390, height: 844 });
  await press(".top .history");
  await expect(p.locator("dialog")).toContainText("Queue unavailable");
  await close();
  await p.locator(".top select").selectOption("food");
  await expect(p.locator(".launchpad")).toBeVisible();
  await expect(p.locator(".launchpad")).not.toContainText("A single");
  if (await p.locator("dialog").count()) await close();
  await p.locator(".top select").selectOption("gaming");
  await expect(p.locator(".topic")).toContainText("A single");
  await p.reload();
  await expect(p.locator(".topic")).toContainText("A single");
  await p.evaluate(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: "acf.team.ux.v2/offline-0" }));
  });
  await expect(p.locator(".top select")).toBeDisabled();
  await expect(p.locator(".warning a")).toHaveCount(1);
  await shot("conflict");

  assert.deepEqual(requests, []);
  writeFileSync(out + "geometry.json", JSON.stringify(sizes, null, 2));
  console.log("Offline layouts:", sizes.length);
} finally {
  await browser.close();
}
