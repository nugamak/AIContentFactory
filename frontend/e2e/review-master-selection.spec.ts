import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { expect, test } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";

test("FIXTURE a replaced master requires an explicit new selection", async ({ page }) => {
  const fixture = reviewFixture();
  const data = fixtureResponses();
  const requests: string[] = [];
  let artifact = "original-master";
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === fixture.path + "/approval-render") {
      return route.fulfill({ json: { item_version: 1, approval_render: {
        state: "READY", edit_version_id: fixture.edit.version!.id, artifact_id: artifact,
      } } });
    }
    if (path.startsWith(fixture.path + "/approval-renders/")) {
      requests.push(path.split("/").at(-1)!);
      return route.fulfill({ status: 204 });
    }
    if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/a/gaming/review?run=fixture-run&clip=" + fixture.item.id);
  const master = page.getByRole("button", { name: "Current master", exact: true });
  const approve = page.getByRole("button", { name: "Approve master", exact: true });
  const download = page.getByRole("link", { name: /Download master/ });
  await expect(download).toHaveCount(0);
  await master.click();
  await expect.poll(() => requests).toEqual(["original-master"]);
  artifact = "replacement-master";
  await expect(page.getByText("The selected master is no longer current.", { exact: false })).toBeVisible();
  await expect(approve).toBeDisabled();
  await expect(download).toHaveCount(0);
  expect(requests).toEqual(["original-master"]);
  await master.click();
  await expect.poll(() => requests).toEqual(["original-master", "replacement-master"]);
  await expect(approve).toBeDisabled();
});

test("FIXTURE downloading the selected Review master does not approve it", async ({ page, baseURL }) => {
  const fixture = reviewFixture(), data = fixtureResponses();
  const url = fixture.path + "/approval-renders/exact-file";
  // Chromium can send a native download outside the page's route interception.
  // Keep the entire fixture on its own loopback origin, including that GET.
  const bytes = Buffer.from("selected master");
  const writes: string[] = [];
  const server = createServer((req, res) => {
    if (req.method !== "GET") writes.push(req.url ?? "");
    if (req.url !== url) return res.writeHead(404).end();
    res.writeHead(200, { "Content-Type": "video/mp4" }).end(bytes);
  });
  await new Promise<void>((resolve, reject) =>
    server.once("error", reject).listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Missing test port");
  const origin = "http://127.0.0.1:" + address.port;
  let release!: () => void;
  const paused = new Promise<void>(resolve => { release = resolve; });
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route(origin + "/**", async route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (!path.startsWith("/api/")) {
      const current = new URL(req.url());
      // Fetch the app shell and static assets as the fixture server. Forwarding the
      // browser's unrelated test Origin to the real API host is correctly forbidden.
      const response = await page.request.get(new URL(path + current.search, baseURL).href);
      expect(response.ok(), path).toBeTruthy();
      return route.fulfill({ response });
    }
    if (req.method() !== "GET") writes.push(path);
    if (path === fixture.path + "/approval-render") {
      return route.fulfill({ json: { item_version: 1, approval_render: {
        state: "READY", edit_version_id: fixture.edit.version!.id, artifact_id: "exact-file",
      } } });
    }
    if (path === url) {
      if (req.resourceType() === "media") { await paused; return route.abort(); }
      return route.fulfill({ contentType:"video/mp4", body: bytes });
    }
    return route.fulfill(path in data ? {json:data[path]} : {status:404});
  });
  try {
    await page.goto(origin + "/a/gaming/review?run=fixture-run&clip=" + fixture.item.id);
    await page.getByRole("button", {name:"Current master", exact:true}).click();
    const link = page.getByRole("link", {name:/Download master/});
    await expect(link).toHaveAttribute("href", url);
    const [download] = await Promise.all([page.waitForEvent("download"), link.press("Enter")]);
    expect(download.suggestedFilename()).toBe(`master-v${fixture.edit.version!.version_no}-exact-file.mp4`);
    expect(await download.failure()).toBeNull();
    expect(await readFile(await download.path())).toEqual(bytes);
    expect(writes).toEqual([]);
    await expect(page.getByRole("button", {name:"Approve master",exact:true})).toBeDisabled();
  } finally {
    release();
    server.close();
    server.closeAllConnections();
  }
});
