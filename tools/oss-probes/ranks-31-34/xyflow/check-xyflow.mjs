import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { extname, join, relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [playwright, edge] = process.argv.slice(2);
const { chromium } = await import(pathToFileURL(resolve(playwright)).href);
const dist = resolve("dist");
const kind = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" };
const server = createServer(async (request, response) => {
  const pathname = new URL(request.url, "http://127.0.0.1").pathname;
  const file = join(dist, pathname === "/" ? "index.html" : pathname);
  try {
    assert.ok(!relative(dist, file).startsWith(".."));
    response.setHeader("Content-Type", kind[extname(file)] ?? "application/octet-stream");
    response.end(await readFile(file));
  } catch {
    response.writeHead(404).end();
  }
});
await new Promise(ready => server.listen(0, "127.0.0.1", ready));
const url = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ executablePath: edge, headless: true });
try {
  const results = [];
  for (const width of [320, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 700 } });
    const unexpected = [];
    await page.route("**/*", route => {
      if (new URL(route.request().url()).origin === url) return route.continue();
      unexpected.push(route.request().url());
      return route.abort();
    });
    await page.goto(url);
    const node = page.getByLabel("Проверка", { exact: true });
    await node.waitFor();
    assert.equal(await page.locator(".react-flow__node[tabindex='0']").count(), 3);
    assert.equal(await page.locator(".react-flow__edge[tabindex='0']").count(), 2);
    assert.equal(await page.getByText("Выберите карточку клавишей Enter.", { exact: true }).count(), 1);
    const before = await node.boundingBox();
    assert.ok(before && before.x > width, JSON.stringify(before));
    for (let i = 0; i < 10 && !(await node.evaluate(el => el === document.activeElement)); i++) {
      await page.keyboard.press("Tab");
    }
    assert.ok(await node.evaluate(el => el === document.activeElement && el.matches(":focus-visible")));
    await page.waitForFunction(w => {
      const box = document.querySelector('[aria-label="Проверка"]')?.getBoundingClientRect();
      return box && box.left >= -1 && box.right <= w + 1;
    }, width, { timeout: 5000 });
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.querySelector('[aria-label="Проверка"]')?.classList.contains("selected"));
    const bounds = await node.boundingBox();
    assert.ok(bounds && bounds.x >= -1 && bounds.x + bounds.width <= width + 1);
    const positions = () => page.locator("#positions").textContent().then(JSON.parse);
    const original = await positions();
    await page.keyboard.press("ArrowRight");
    assert.deepEqual(await positions(), original);
    await page.getByRole("button", { name: "Изменить расположение" }).click();
    await node.focus();
    await page.keyboard.press("Enter");
    if (!(await node.getAttribute("class"))?.includes("selected")) await page.keyboard.press("Enter");
    await page.keyboard.press("ArrowRight");
    await page.waitForFunction(start => JSON.parse(document.getElementById("positions").textContent).review.x > start, original.review.x);
    const dx = (await positions()).review.x - original.review.x;
    const fit = await page.evaluate(w => window.flowFit(w, 420), width);
    assert.ok(fit.zoom > 0 && fit.zoom * 1330 <= width);
    assert.deepEqual(unexpected, []);
    results.push({ width, keyboardNodes: 3, keyboardEdges: 2, focusedNodePannedIntoView: true, readOnlyArrowMoves: 0, editableArrowDelta: dx, fitZoom: fit.zoom, offOriginRequests: 0 });
    await page.close();
  }
  console.log(JSON.stringify({ node: process.version, browser: browser.version(), results }, null, 2));
} finally {
  await browser.close();
  await new Promise(resolve => server.close(resolve));
}
