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
  await master.click();
  await expect.poll(() => requests).toEqual(["original-master"]);
  artifact = "replacement-master";
  await expect(page.getByText("The selected master is no longer current.", { exact: false })).toBeVisible();
  await expect(approve).toBeDisabled();
  expect(requests).toEqual(["original-master"]);
  await master.click();
  await expect.poll(() => requests).toEqual(["original-master", "replacement-master"]);
  await expect(approve).toBeDisabled();
});
