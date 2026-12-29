import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";

test.use({viewport:{width:1440,height:960}, reducedMotion:"reduce"});

for (const lang of ["ru","en"]) test(`project materials follow the exact storyboard and account (${lang})`, async ({page}, testInfo) => {
  test.setTimeout(60_000);
  const t = (ru:string,en:string) => lang==="ru" ? ru : en;
  const root = "/api/accounts/food/creative-library";
  const other = "/api/accounts/gaming/creative-library";
  const headers = {"X-Factory-Request":"1"};
  const language = (language: string) => page.request.put("/api/ui/preferences", {headers, data:{language}});
  const previous = (await (await page.request.get("/api/ui/preferences")).json()).language;
  expect((await language(lang)).ok()).toBe(true);
  try {
    const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAkAAAAQCAIAAABLKsIUAAAAE0lEQVR4nGMwK7yCCzGMyg16OQA9xtUxofVp/gAAAABJRU5ErkJggg==", "base64");
    const upload = await page.request.post(root + "/references?media=image&rights=OWN", {headers, data:png});
    expect(upload.ok()).toBe(true);
    const {digest} = await upload.json();
    const art = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAABIAAAAgCAIAAACQHr+mAAAACXBIWXMAAAABAAAAAQBPJcTWAAAALUlEQVR4nGP8t+8EA+mAhQw9DKPasIDRkMQAo0GCAUaDBAOMBgkGGA0SBnQAAP+8AwJL0njzAAAAAElFTkSuQmCC","base64");
    const layout = await page.request.post(root + "/references?media=image&rights=OWN", {headers,data:art});
    expect(layout.ok()).toBe(true);
    const style = (await layout.json()).digest;
    const subject = randomUUID();
    const product = t("Синяя чашка", "Blue cup");
    const restriction = t("Без рекламы", "No advertising");
    // Same character ID, version, role and bytes in a different account. Rights remain independent.
    const copy = await page.request.post(other + "/references?media=image&rights=LICENSED", {headers,data:png});
    expect(copy.ok()).toBe(true);
    expect((await copy.json()).digest).toBe(digest);
    const otherActor = await page.request.put(other+"/characters/"+subject+"?expected=0", {headers, data:{
      name:"Gaming", person:"fictional", traits:{}, references:[
        {role:"prop", media:"image", rights:"LICENSED", digest, evidence:"Test fixture", exclusions:restriction}],
    }});
    expect(otherActor.ok()).toBe(true);
    const saveActor = async (version:number) => {
      const row = await page.request.put(root + "/characters/" + subject + "?expected="+version, {headers, data:{
        name: product, person:"fictional", traits:{},
        references:[{role:"prop", media:"image", rights:"OWN", digest,
          evidence:"Local drawing for the test", exclusions:version?restriction:""},
          {role:"style", media:"image", rights:"OWN", digest:style, evidence:"Original layout"}],
      }});
      expect(row.ok()).toBe(true);
    };
    await saveActor(0);
    const writes: string[] = [];
    page.on("request", r => {
      if (r.method()==="POST" && r.url().includes("/social/daily")) writes.push(r.url());
    });
    const field = (name:string) => page.getByRole("combobox",{name,exact:true});
    const board = page.getByRole("navigation",{name:t("Разделы библиотеки","Library sections")})
      .getByRole("button",{name:t("Раскадровка","Storyboard"), exact:true});
    await page.goto("/a/food/creative-library");
    await board.click();
    await page.getByRole("button",{name:t("Новая раскадровка","New storyboard")}).click();
    await field(t("Шаблон по задаче","Workflow template")).selectOption("original.own");
    await page.getByLabel(t("Цель ролика","Video goal")).fill(t("Показать фактуру глазури", "Show the glaze texture"));
    await field(t("Карточка с предметом","Subject card")).selectOption(subject);
    await field(t("Один предмет на три сцены","One prop across all shots")).selectOption({index:1});
    await page.getByRole("button",{name:t("Создать три сцены","Draft three shots")}).click();
    const materials = page.locator(".kd-materials");
    const summary = materials.locator("summary");
    await expect(summary).toContainText(t("Материалы проекта","Project materials"));
    await expect(materials).toHaveJSProperty("open", false);
    await summary.press("Enter");
    await expect(materials).toContainText(product + " · v1");
    const prop = materials.locator(".kd-source").filter({hasText:digest.slice(0,10)});
    const layoutSource = materials.locator(".kd-source").filter({hasText:style.slice(0,10)});
    const shots = t("Кадры ","Shots ");
    await expect(prop).toContainText(shots+"1, 2, 3");
    await expect(layoutSource).toContainText(shots+"—");
    await expect(prop).toContainText("OWN");
    await expect(materials).not.toContainText(restriction);
    await page.getByRole("button",{name:t("Сохранить раскадровку","Freeze storyboard")}).click();
    await expect(summary).toContainText("v1");
    const saved = field(t("Сохранённые раскадровки","Saved storyboards"));
    await expect(saved).toHaveValue(/.+/);
    const plan = await saved.inputValue();
    const shot = (n:number) => materials.getByRole("button").nth(n-1);
    await shot(2).press("Enter");
    const action = page.getByLabel(t("Главное действие","Main action"), {exact:true});
    const original = await action.inputValue();
    await action.fill(t("Повернуть чашку к свету.", "Turn the cup towards the light."));
    const impact = materials.getByRole("status");
    await expect(impact).toHaveText(t("После правок проверьте кадры 2 · относительно v1","After edits, check shots 2 · relative to v1"));
    for (const width of [1440,320]) {
      await page.setViewportSize({width,height:width===320?820:960});
      await page.evaluate(()=>document.fonts.ready);
      await materials.evaluate(el=>{
        el.scrollIntoView({block:"start",behavior:"instant"});
        const top = document.querySelector(".topbar")?.getBoundingClientRect().bottom ?? 0;
        window.scrollBy({top:el.getBoundingClientRect().top - top - 12, behavior:"instant"});
      });
      expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      // A two-digit scene number must not split into a vertical stack at 320px.
      expect(await materials.locator(".kd-shot-list b").evaluateAll(numbers =>
        numbers.length === 3 && numbers.every(el => {
          const range = document.createRange();
          range.selectNodeContents(el);
          return range.getClientRects().length === 1;
        }))).toBe(true);
      await page.screenshot({path:testInfo.outputPath(`materials-${lang}-${width}.png`), animations:"disabled"});
    }
    await action.fill(original);
    await shot(3).press("Enter");
    await page.getByRole("button",{name:t("Убрать кадр","Remove shot")}).click();
    await expect(impact).toHaveText(t("Убраны кадры из версии v1 · 3","Removed shots from v1 · 3"));
    await expect(prop).toContainText(shots+"1, 2");
    await page.getByText(t("Профессиональные настройки кадра","Advanced shot settings"),{exact:true}).press("Enter");
    await page.getByRole("checkbox",{name:product+" · prop · "+digest.slice(0,8),exact:true}).uncheck();
    await expect(prop).toContainText(shots+"2");
    await page.getByRole("button",{name:t("Использовать референсы выбранных персонажей","Use selected characters’ references")}).click();
    await expect(layoutSource).toContainText(shots+"1");
    await expect(prop).toContainText(shots+"1, 2");
    await page.setViewportSize({width:1440,height:960});
    await saveActor(1);
    await page.goto("/a/food/creative-library?plan="+plan+"&version=1");
    await expect(summary).toContainText("v1");
    await summary.press("Enter");
    await expect(materials).toContainText(product+" · v1");
    await expect(prop).toContainText(shots+"1, 2, 3");
    await expect(materials).not.toContainText(restriction);
    await field(t("Текущий аккаунт","Current account")).selectOption("gaming");
    await expect(page).toHaveURL("/a/gaming/creative-library");
    await board.click();
    await expect(materials).toHaveJSProperty("open",false);
    await field(t("Персонаж и версия","Character and version")).selectOption(subject);
    await summary.press("Enter");
    await expect(prop).toContainText("LICENSED");
    await expect(prop).toContainText(restriction);
    await expect(materials).not.toContainText(product);
    await expect(materials).not.toContainText("OWN");
    await expect(layoutSource).toHaveCount(0);
    expect(writes).toEqual([]);
  } finally { expect((await language(previous)).ok()).toBe(true); }
});
