import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { expect, test } from "@playwright/test";

test("download historical and corrected captions while keeping an unsaved word", async ({ page, baseURL }) => {
  const receipt = process.env.REVIEW_SRT_FIXTURE;
  test.skip(!receipt || !baseURL || new URL(baseURL).hostname !== "127.0.0.1",
    "Requires the local Tavi acceptance database and master.");
  const fixture = JSON.parse(await readFile(receipt!, "utf8"));
  await page.request.put("/api/ui/preferences", { headers: { "X-Factory-Request": "1" }, data: { language: "ru" } });
  await page.goto(`/a/gaming/review?run=${fixture.run}&clip=${fixture.item}`);
  await page.locator('.review-transcript [data-word-index="13"]').click();
  const word = page.getByRole("textbox", { name: "Текст выбранного слова в субтитрах" });
  await expect(word).toHaveValue("wink");
  await word.fill("черновик");
  for (const [number, id] of [[2, fixture.previous], [3, fixture.version]] as const) {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: `Скачать субтитры (SRT) · v${number}`, exact: true }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`captions-v${number}-${id}.srt`);
    const bytes = await readFile((await download.path())!);
    expect(bytes.equals(await readFile(join(dirname(receipt!), `v${number}.srt`)))).toBe(true);
    await expect(word).toHaveValue("черновик");
  }
  const master = await page.request.get(fixture.master);
  expect(master.ok()).toBe(true);
  expect(createHash("sha256").update(await master.body()).digest("hex")).toBe(fixture.master_sha256);
});
