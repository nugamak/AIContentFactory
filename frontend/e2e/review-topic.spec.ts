import { expect, test } from "@playwright/test";
import { fixtureResponses, reviewFixture } from "./fixtures/review-r409";
import type { EditView, ReviewRun } from "../src/review/types";

test("FIXTURE topic matches stay in the saved range and navigate without editing", async ({ page }) => {
  const data = fixtureResponses();
  const run = (data["/api/accounts/gaming/review/inbox"] as { runs: ReviewRun[] }).runs[0]!;
  run.local_topic = "Robot city";
  run.items.forEach((item, index) => {
    item.preview = { available: true, artifact_id: "preview-" + index };
    const edit = data[reviewFixture(index).path + "/edit"] as EditView;
    edit.words[index === 0 ? 10 : 2]!.text = "ROBOT!";
    if (index === 2) edit.words[3]!.text = "city";
  });
  const writes: string[] = [];
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", route => {
    const req = route.request(), path = new URL(req.url()).pathname;
    if (req.method() !== "GET") writes.push(path);
    if (path in data) return route.fulfill({ json: data[path] });
    return route.fulfill({ status: 204 });
  });
  await page.goto("/a/gaming/review?run=fixture-run");
  await page.getByText("Find clips by Discovery topic · Robot city").click();
  const panel = page.locator(".review-topics");
  const hits = panel.getByRole("button");
  await expect(hits).toHaveText(["#3 · robot, city · 00:01.000", "#2 · robot · 00:01.000"]);
  await hits.first().click();
  await expect(page).toHaveURL(/clip=fixture-clip-2/);
  const input = panel.getByRole("searchbox");
  await input.fill("outside");
  await expect(panel.getByRole("status")).toContainText("No matching timed words");
  await expect(page.locator(".review-clip")).toHaveCount(3);
  await input.fill("robot");
  await page.getByLabel("First word", { exact: true }).selectOption("1");
  await hits.first().click();
  await expect(page).toHaveURL(/clip=fixture-clip-2/);
  expect(writes).toEqual([]);
});
