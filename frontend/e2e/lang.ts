import type { Page } from "@playwright/test";

/** Sets the installation's UI language (stored by the backend) before the page loads. */
export async function useLanguage(page: Page, lang: "ru" | "en") {
  const res = await page.request.put("/api/ui/preferences", {
    headers: { "X-Factory-Request": "1" },
    data: { language: lang },
  });
  if (!res.ok()) throw new Error(`could not set UI language: ${res.status()}`);
  await page.addInitScript((l) => window.localStorage.setItem("aicf.lang", l), lang);
}
