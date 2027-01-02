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
    const url = "/a/food/creative-library?plan="+plan+"&version=";
    await expect(page).toHaveURL(url+"1");
    const shot = (n:number) => materials.getByRole("button").nth(n-1);
    const selectShot = async (n:number) => {
      // The pinned URL can change before the library refresh unlocks the editor.
      const button = shot(n);
      await expect(button).toBeEnabled();
      await button.press("Enter");
      await expect(button).toHaveAttribute("aria-pressed","true");
    };
    await selectShot(2);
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
    await selectShot(3);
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
    await page.goto(url+"1");
    await expect(summary).toContainText("v1");
    await summary.press("Enter");
    await expect(materials).toContainText(product+" · v1");
    await expect(prop).toContainText(shots+"1, 2, 3");
    await expect(materials).not.toContainText(restriction);

    // Apply a style to the second shot only. Saving must not jump to the first shot.
    const version = field(t("Версия","Version"));
    const styleSelect = page.locator('.creative-panel select:has(option[value="style.titles"])');
    await selectShot(2);
    const initialStyle = await styleSelect.inputValue();
    expect(initialStyle).not.toBe("style.titles");
    await page.getByRole("navigation",{name:t("Разделы библиотеки","Library sections")})
      .getByRole("button",{name:t("Стили","Styles"),exact:true}).press("Enter");
    const catalog = page.getByRole("region",{name:t("Каталог карточек","Card catalog")});
    await catalog.getByRole("searchbox").fill("style.titles");
    await catalog.getByRole("button",{name:t("Применить к кадру","Apply to shot")}).press("Enter");
    await expect(styleSelect).toBeFocused();
    await expect(styleSelect).toHaveValue("style.titles");
    await expect(impact).toHaveCount(0); // The materials section is closed after returning to the editor.
    await summary.press("Enter");
    await expect(impact).toHaveText(t("После правок проверьте кадры 2 · относительно v1","After edits, check shots 2 · relative to v1"));
    const reads:string[] = [];
    page.on("request", r => {
      const request = new URL(r.url());
      if (request.pathname===root+"/documents/plan/"+plan) reads.push(request.search);
    });
    const saves:string[]=[];
    page.on("request",r=>{
      if(r.method()==="PUT" && new URL(r.url()).pathname===root+"/plans/"+plan)saves.push(r.url());
    });
    await page.route("**"+root,route=>route.fulfill({status:503,json:{detail:"unavailable"}}),{times:1});
    await page.getByRole("button",{name:t("Сохранить раскадровку","Freeze storyboard")}).press("Enter");
    await expect(page).toHaveURL(url+"2");
    await expect(version).toBeEnabled();
    await expect(page.getByRole("alert")).toContainText(t("Раскадровка v2 сохранена. Список не обновился","Storyboard v2 saved. The list did not update"));
    await expect(version).toHaveValue("2");
    await expect(saved.locator("option:checked")).toContainText(" · v2");
    await expect(shot(2)).toHaveAttribute("aria-pressed","true");
    await expect(styleSelect).toHaveValue("style.titles");
    // The Daily assignment independently verifies the newly saved revision.
    // The editor must not fetch it again, which would reset the selected shot.
    await expect(page.locator(".desk-assignment strong")).toContainText(" · v2");
    expect(reads).toEqual(["?version=2"]);
    const voice = page.getByLabel(t("Реплика и голос","Dialogue and voice"),{exact:true});
    const oldVoice = await voice.inputValue();
    await voice.fill("Extra dialogue");
    await version.focus();
    await version.selectOption("1");
    const prompt = page.getByRole("dialog");
    await expect(prompt.getByRole("button",{name:t("Продолжить редактирование","Keep editing")})).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(version).toBeFocused();
    await expect(version).toHaveValue("2");
    await expect(page).toHaveURL(url+"2");
    await expect(shot(2)).toHaveAttribute("aria-pressed","true");
    await expect(voice).toHaveValue("Extra dialogue");
    await expect(styleSelect).toHaveValue("style.titles");
    expect(reads).toEqual(["?version=2"]);
    await voice.fill(oldVoice);
    await version.focus();
    await version.selectOption("1");
    await expect(page).toHaveURL(url+"1");
    await expect(version).toBeFocused();
    await expect(saved.locator("option:checked")).toContainText(" · v1");
    // The assignment may already have v1 cached, depending on its age.
    expect(reads[1]).toBe("?version=1");
    expect(reads.filter(r=>r==="?version=2")).toHaveLength(1);
    await page.reload();
    await expect(version).toHaveValue("1");
    await summary.press("Enter");
    await selectShot(2);
    await expect(styleSelect).toHaveValue(initialStyle);
    const newBoard=page.getByRole("button",{name:t("Новая раскадровка","New storyboard")});
    await newBoard.press("Enter");
    await expect(page).toHaveURL("/a/food/creative-library");
    await expect(newBoard).toBeEnabled();
    await expect(newBoard).toBeFocused();
    await saved.selectOption(plan);
    await expect(page).toHaveURL(url+"2");
    await expect(version).toHaveValue("2");
    await summary.press("Enter");
    await selectShot(2);
    await expect(styleSelect).toHaveValue("style.titles");
    // Choose the saved board as soon as the blank editor accepts input.
    // A normal Playwright action can miss the interval between history.replaceState
    // and BrowserRouter committing its transition to the unpinned URL.
    const readsBefore=reads.filter(search=>!search).length;
    await saved.evaluate((node,id)=>{
      const picker=node as HTMLSelectElement;
      const observer=new MutationObserver(()=>{
        if (picker.value || picker.matches(":disabled")) return;
        observer.disconnect();
        picker.focus();
        picker.value=id;
        picker.dispatchEvent(new Event("input",{bubbles:true}));
        picker.dispatchEvent(new Event("change",{bubbles:true}));
      });
      observer.observe(picker.closest("fieldset")!,{subtree:true,childList:true,attributes:true});
    },plan);
    await newBoard.press("Enter");
    await expect.poll(()=>reads.filter(search=>!search).length).toBe(readsBefore+1);
    await expect(page).toHaveURL(url+"2");
    await expect(version).toHaveValue("2");
    await expect(saved).toBeFocused();
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(saves).toHaveLength(1);
    // Let a real v1 response arrive only after the user has left Food.
    let release!:()=>void;
    const hold=new Promise<void>(resolve=>{release=resolve});
    let started!:()=>void;
    const ready=new Promise<void>(resolve=>{started=resolve});
    await page.route(u=>u.pathname===root+"/documents/plan/"+plan && u.search==="?version=1",async route=>{
      const response=await route.fetch();
      started();
      await hold;
      await route.fulfill({response});
    },{times:1});
    await version.selectOption("1");
    await ready;
    await field(t("Текущий аккаунт","Current account")).selectOption("gaming");
    await expect(page).toHaveURL("/a/gaming/creative-library");
    release();
    await board.click();
    await expect(materials).toHaveJSProperty("open",false);
    await field(t("Персонаж и версия","Character and version")).selectOption(subject);
    await summary.press("Enter");
    await expect(prop).toContainText("LICENSED");
    await expect(prop).toContainText(restriction);
    await expect(materials).not.toContainText(product);
    await expect(materials).not.toContainText("OWN");
    await expect(layoutSource).toHaveCount(0);
    await expect(page).toHaveURL("/a/gaming/creative-library");
    expect(saves).toHaveLength(1);
    expect(writes).toEqual([]);
  } finally { expect((await language(previous)).ok()).toBe(true); }
});
