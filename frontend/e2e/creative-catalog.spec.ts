import { test, expect } from "@playwright/test";

test.use({viewport:{width:1440,height:960}, reducedMotion:"reduce"});

for (const lang of ["ru","en"]) test(`creative card search, favorite and exact shot setting (${lang})`, async ({page}) => {
  const t = (ru:string,en:string) => lang==="ru" ? ru : en;
  const previous = (await (await page.request.get("/api/ui/preferences")).json()).language;
  const language = (language: string) => page.request.put("/api/ui/preferences", {
    headers:{"X-Factory-Request":"1"}, data:{language}
  });
  expect((await language(lang)).ok()).toBe(true);
  try {
    await page.addInitScript(locale => localStorage.setItem("aicf.lang",locale), lang);
    const writes:string[] = [];
    page.on("request", r => {
      if (new URL(r.url()).pathname.startsWith("/api/") && r.method()!=="GET") writes.push(r.url());
    });
    const gaming = "/a/gaming/creative-library";
    await page.goto(gaming);
    const catalog = page.getByRole("region",{name:t("Каталог карточек","Card catalog")});
    const nav = page.getByRole("navigation",{name:t("Разделы библиотеки","Library sections")});
    const styles = nav.getByRole("button",{name:t("Стили","Styles"),exact:true});
    const button = (name:string) => catalog.getByRole("button",{name,exact:true});
    const search = catalog.getByRole("searchbox");
    const category = catalog.getByRole("combobox");
    const results = catalog.getByRole("list").getByRole("button");
    const heading = catalog.getByRole("heading");
    const star = button(t("В избранное","Add to favorites"));
    const favorites = button(t("Только избранные","Favorites only"));
    const title = t("Моушн-графика","Motion graphics");
    const setting = page.locator('.creative-panel select:has(option[value="style.titles"])');

    // Navigate the real catalog without tabbing through every card.
    await results.first().press("ArrowRight");
    await expect(results.nth(1)).toBeFocused();
    await results.nth(1).press("Home");
    await expect(results.first()).toBeFocused();
    await search.fill("35 dolly");
    await category.selectOption("Dolly/Track");
    await expect(results.filter({hasText:t("Физический наезд камеры","Dolly In")}).first()).toBeVisible();

    await styles.press("Enter");
    await expect(search).toHaveValue("");
    await expect(category).toHaveValue("");
    await results.first().press("End");
    const last = results.last();
    await expect(last).toBeFocused();
    await expect(last).toHaveAttribute("aria-pressed","true");
    await page.setViewportSize({width:320,height:900});
    await expect.poll(() => last.evaluate(el => {
      const row = el.getBoundingClientRect(), box = el.closest("ul")!.getBoundingClientRect();
      return row.top >= box.top && row.bottom <= box.bottom;
    })).toBe(true);
    await button(t("Список","List")).press("Enter");
    await expect(button(t("Список","List"))).toHaveAttribute("aria-pressed","true");
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await button(t("Сетка","Grid")).press("Enter");

    // A field named "motion" is not a match for the title "Motion graphics".
    await search.fill("motion graphics");
    await expect(results).toHaveCount(1);
    await expect(heading).toHaveText(title);
    // The title and texture live in different fields. Combine both with a category.
    await search.fill(t("vector моушн","motion vector"));
    await category.selectOption("animation");
    await expect(results).toHaveCount(0);
    await category.selectOption("direction");
    await expect(results).toHaveCount(1);
    await expect(heading).toHaveText(title);
    await star.press("Enter");
    await favorites.press("Enter");
    await expect(star).toHaveAttribute("aria-pressed","true");
    await button(t("Применить к кадру","Apply to shot")).press("Enter");
    await expect(setting).toHaveValue("style.titles");
    await expect(setting).toBeFocused();
    await nav.getByRole("button",{name:t("Камера","Camera"),exact:true}).press("Enter");
    await expect(search).toHaveValue("35 dolly");
    await expect(category).toHaveValue("Dolly/Track");
    await styles.press("Enter");
    await expect(category).toHaveValue("direction");
    await expect(favorites).toHaveAttribute("aria-pressed","true");
    await expect(heading).toHaveText(title);

    // Keep only favorites across reloads. They must be private to the account.
    await page.goto("/a/food/creative-library");
    await styles.press("Enter");
    await favorites.press("Enter");
    await expect(results).toHaveCount(0);
    await page.goto(gaming);
    await styles.press("Enter");
    await favorites.press("Enter");
    await expect(results).toHaveCount(1);
    await expect(heading).toHaveText(title);
    await star.press("Enter");
    await expect(favorites).toBeFocused();
    await expect(results).toHaveCount(0);
    await button(t("Сбросить фильтры","Reset filters")).press("Enter");
    await expect(search).toBeFocused();
    await expect(results.first()).toBeVisible();
    expect(writes).toEqual([]);
  } finally {
    expect((await language(previous)).ok()).toBe(true);
  }
});
