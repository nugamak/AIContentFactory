import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("local production directions and finished video reach the selected daily assignment", async ({ page, baseURL }) => {
  const file = process.env.DAILY_UAT_SOURCE;
  const entryId = process.env.DAILY_UAT_ENTRY;
  const rights = process.env.DAILY_UAT_RIGHTS, basis = process.env.DAILY_UAT_BASIS, evidence = process.env.DAILY_UAT_EVIDENCE;
  test.skip(!file || !entryId || !basis || !["OWN","LICENSED"].includes(rights??"") ||
    (rights==="LICENSED" && !evidence) || !baseURL || new URL(baseURL).hostname !== "127.0.0.1",
    "Requires an isolated local account, assignment and documented source rights.");
  test.setTimeout(120_000);
  const digest = createHash("sha256").update(await readFile(file!)).digest("hex");
  const forbidden: string[] = [];
  await page.route(url => url.origin !== new URL(baseURL!).origin, route => {
    forbidden.push(route.request().url());
    return route.abort();
  });
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.request.put("/api/ui/preferences", {headers: {"X-Factory-Request": "1"}, data: {language: "en"}});
  await page.goto("/a/gaming/social");
  const daily = page.getByRole("region", { name: "Daily production", exact: true });
  const panel = daily.getByText("Profile, assignments and Review handoff", {exact: true});
  const upload = daily.getByText("Import a finished video for this assignment", {exact: true});
  await panel.click();
  const getPacket = daily.getByRole("link", {name: "Download production directions (JSON)"});
  const packet = await page.request.get((await getPacket.getAttribute("href"))!);
  expect(await packet.json()).toMatchObject({entry_id: entryId, duration_s: 15, publication_authorized: false});
  await upload.click();
  await daily.getByLabel("Choose a video file").setInputFiles(file!);
  await daily.getByRole("button", {name: "Upload video", exact: true}).click();
  await daily.getByLabel("Source rights").selectOption(rights!);
  await daily.getByLabel("Basis for use").fill(basis!);
  if(rights==="LICENSED") await daily.getByLabel("Evidence or licence note").fill(evidence!);
  const start = daily.getByRole("button", {name: "Start S1 processing"});
  await expect(start).toBeDisabled();
  await daily.getByLabel("I confirm these rights for this run.").check();
  const created = page.waitForResponse(r => r.url().endsWith("/gaming/pipeline-runs") && r.request().method() === "POST");
  await start.click();
  const response = await created;
  expect(response.ok(), await response.text()).toBeTruthy();
  const {id} = await response.json();
  await expect(daily.getByText(digest, {exact: true})).toBeVisible();
  const root = "/api/accounts/gaming/social/daily";
  const current = async () => (await (await page.request.get(root)).json()).entries.find((e: {id:string}) => e.id === entryId);
  expect((await current()).run_id).toBeNull();
  await page.reload();
  await panel.click();
  await upload.click();
  await expect(daily.getByText(id, {exact: true})).toBeVisible();
  const bound = page.waitForResponse(r => r.url().endsWith("/bind-run") && r.request().method() === "POST");
  await daily.getByRole("button", {name: "Use this source for the assignment"}).click();
  expect((await bound).ok()).toBeTruthy();
  await daily.getByText("S1 run result",{exact:true}).click();
  await expect(daily.getByText(id,{exact:true})).toBeVisible();
  await expect(daily.getByRole("link",{name:"Open this run in Review"})).toHaveCount(0);
  expect(await current()).toMatchObject({run_id: id, source_sha256: digest, source_mode: "OPERATOR", master: null});
  expect(forbidden).toEqual([]);
});
