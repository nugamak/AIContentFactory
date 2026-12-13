/* Local comparison against the published PixiJS v8.23.0 browser bundle. */
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { mkdir, readFile, writeFile } = require("node:fs/promises");
const path = require("node:path");
const { gzipSync } = require("node:zlib");

const [bundle, playwrightPath, executablePath, output] = process.argv.slice(2).map(p => path.resolve(p));
if (![bundle, playwrightPath, executablePath, output].every(Boolean)) {
  throw new Error("usage: node pixijs_stage_probe.cjs PIXI_BUNDLE PLAYWRIGHT_DIR EDGE OUTPUT_DIR");
}
const { chromium } = require(playwrightPath);

async function main() {
  await mkdir(output, { recursive: true });
  const contents = await readFile(bundle);
  const launched = await chromium.launch({ executablePath });
  try {
    const context = await launched.newContext({ hasTouch: true, viewport: { width: 450, height: 480 } });
    const requests = [];
    await context.route(/^https?:\/\//, route => { requests.push(route.request().url()); return route.abort(); });
    const cases = [];
    for (const width of [400, 280]) {
      const page = await context.newPage();
      await page.setContent('<main id="stage" style="position:absolute;inset:0 auto auto 0"></main>');
      await page.addScriptTag({ path: bundle });
      const setup = await page.evaluate(async (width) => {
        const { Application, Circle, Container, EventBoundary, Graphics, VERSION } = window.PIXI;
        const app = new Application(), start = performance.now();
        await app.init({ width, height: width, preference: "webgl", autoStart: false, background: 0x182b33 });
        const init_ms = performance.now() - start;
        document.querySelector("#stage").appendChild(app.canvas);
        const scene = new Container({ scale: width / 400 });
        app.stage.addChild(scene);
        const grid = new Graphics();
        for (let i = 0; i < 9; i++) {
          const point = 20 + i * 45;
          grid.moveTo(point, 20).lineTo(point, 380).moveTo(20, point).lineTo(380, point);
        }
        grid.stroke({ color: 0x43606a, width: 1 });
        scene.addChild(grid);
        const marks = Object.entries({ primary: [155, 155], secondary: [290, 110], prop: [245, 200], camera: [200, 335] })
          .map(([label, [x, y]]) => {
            const marker = new Graphics().circle(0, 0, 7).fill(0x8dd7d2);
            marker.label = label;
            marker.position.set(x, y);
            marker.eventMode = "static";
            scene.addChild(marker);
            return marker;
          });
        const hits = [];
        marks.forEach(marker => marker.on("pointertap", () => hits.push(marker.label)));
        app.render();
        const boundary = new EventBoundary(app.stage);
        const x = width / 2, y = width * .8375;
        const standard = [0, 10, 16].map(dy => boundary.hitTest(x, y + dy)?.label ?? null);
        marks.forEach(marker => { marker.hitArea = new Circle(0, 0, 12 * 400 / width); });
        const custom = [0, 10, 16].map(dy => boundary.hitTest(x, y + dy)?.label ?? null);
        const [,,prop,camera] = marks;
        const original = prop.position.clone();
        prop.position.copyFrom(camera.position);
        app.render();
        const stacked = boundary.hitTest(x, y)?.label ?? null;
        prop.position.copyFrom(original);
        app.render();
        window.stageHits = hits;
        const gl = app.renderer.gl;
        const deviceInfo = gl.getExtension("WEBGL_debug_renderer_info");
        return { version: VERSION, init_ms, renderer: app.renderer.name,
          browser_renderer: gl.getParameter(deviceInfo?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER),
          width, standard, custom, stacked,
        };
      }, width);
      await page.touchscreen.tap(width / 2, width * .8375 + 10);
      await page.mouse.click(width / 2, width * .8375 + 10);
      await page.touchscreen.tap(width / 2, width * .8375 + 16);
      const events = await page.evaluate(() => window.stageHits);
      assert.deepEqual(setup.standard, ["camera", null, null]);
      assert.deepEqual(setup.custom, ["camera", "camera", null]);
      assert.equal(setup.stacked, "camera");
      assert.deepEqual(events, ["camera", "camera"]);
      await page.screenshot({ path: path.join(output, `pixi-${width}.png`), clip: { x: 0, y: 0, width, height: width } });
      cases.push({ ...setup, events });
      await page.close();
    }
    assert.deepEqual(requests, []);
    const result = { browser: launched.version(), bundle_sha256: createHash("sha256").update(contents).digest("hex"),
      bundle_bytes: contents.length, bundle_gzip_bytes: gzipSync(contents).length, cases, requests };
    await writeFile(path.join(output, "pixi-results.json"), JSON.stringify(result, null, 2) + "\n");
    process.stdout.write(JSON.stringify(result, null, 2) + "\n");
  } finally {
    await launched.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
