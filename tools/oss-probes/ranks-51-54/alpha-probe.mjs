import assert from "node:assert/strict";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [playwright, edge] = process.argv.slice(2);
const { chromium } = await import(pathToFileURL(resolve(playwright)).href);
const browser = await chromium.launch({ executablePath: edge, headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 360, height: 240 }, deviceScaleFactor: 2, locale: "ru-RU" });
  const external = [];
  await page.route(/https?:/, route => {
    external.push(route.request().url());
    return route.abort();
  });
  await page.setContent("<!doctype html><meta charset=utf-8><title>Fixture</title>");
  await page.addScriptTag({ path: "node_modules/p5/lib/p5.min.js" });
  const result = await page.evaluate(() => new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("p5 fixture did not finish")), 5000);
    new window.p5(p => {
      p.setup = async () => {
        try {
          p.noCanvas();
          p.noLoop();
          const g = p.createGraphics(12, 8);
          g.pixelDensity(1);
          g.clear();
          g.noStroke();
          g.fill(255, 24, 90, 128);
          g.rect(2, 2, 4, 3);
          const canvas = g.elt ?? g.canvas;
          const before = g.drawingContext.getImageData(0, 0, canvas.width, canvas.height).data;
          const image = new Image();
          image.src = canvas.toDataURL("image/png");
          await image.decode();
          const target = document.createElement("canvas");
          target.width = image.width;
          target.height = image.height;
          const context = target.getContext("2d");
          context.drawImage(image, 0, 0);
          const after = context.getImageData(0, 0, target.width, target.height).data;
          const alphas = Array.from(before).filter((_, i) => i % 4 === 3);
          clearTimeout(timer);
          resolve({
            browserDeviceScale: window.devicePixelRatio, width: target.width, height: target.height,
            definedAlphaPixels: alphas.filter(a => a === 128).length,
            clearPixels: alphas.filter(a => a === 0).length,
            pngRoundTripMatches: before.every((v, i) => v === after[i]),
          });
          p.remove();
        } catch (error) {
          clearTimeout(timer);
          reject(error);
        }
      };
    });
  }));
  assert.deepEqual(result, { browserDeviceScale: 2, width: 12, height: 8,
    definedAlphaPixels: 12, clearPixels: 84, pngRoundTripMatches: true });
  assert.deepEqual(external, ["https://cdn.jsdelivr.net/npm/p5@2.4.0/translations/ru-RU/extracted.json"]);
  console.log(JSON.stringify({ browser: browser.version(), ...result, blockedExternalRequests: external }, null, 2));
} finally {
  await browser.close();
}
