import type { Page } from "@playwright/test";

// 1x1 transparent PNG. Thumbnails are official i.ytimg.com URLs from the
// discovery fixture; tests never fetch them from the internet.
const PIXEL = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=", "base64");

export async function stubThumbnails(page: Page) {
  await page.route("https://i.ytimg.com/**", (route) => route.fulfill({ status: 200, contentType: "image/png", body: PIXEL }));
}
