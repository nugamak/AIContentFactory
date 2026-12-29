import { test, expect } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { useLanguage } from "./lang";

for (const lang of ["ru", "en"] as const) {
  test("Daily timing explains the handoff and never edits a saved shot · " + lang, async ({page}, testInfo) => {
    const ru = lang === "ru";
    await useLanguage(page, lang);
    const root = "/api/accounts/food/creative-library", actor = randomUUID();
    expect((await page.request.put(root+"/characters/"+actor+"?expected=0", {
      headers: {"X-Factory-Request":"1"}, data:{name:"Lina", person:"fictional", traits:{iris_pattern:"UNKNOWN"}},
    })).ok()).toBe(true);
    const writes: string[] = [];
    page.on("request", r => {
      if (r.method() !== "GET" && r.url().includes("/api/accounts/")) writes.push(r.method());
    });
    const button = (name:string) => page.getByRole("button",{name,exact:true});
    await page.setViewportSize({width:ru ? 320 : 1440,height:940});
    await page.goto("/a/food/creative-library");
    await button(ru?"Раскадровка":"Storyboard").click();
    await page.getByLabel(ru?"Шаблон по задаче":"Workflow template").selectOption("workflow.wf_tech_explainer_15s");
    await button(ru?"Начать с шаблона":"Start from template").press("Enter");
    await page.getByRole("combobox",{name:ru?"Персонаж и версия":"Character and version",exact:true}).selectOption(actor);
    await page.getByRole("button",{name:/^(Кадр|Shot) 2 ·/}).press("Enter");
    const duration = page.getByRole("spinbutton",{name:ru?"Длительность, с":"Duration, s",exact:true});
    const save = button(ru?"Сохранить раскадровку":"Freeze storyboard");
    const hint = page.locator(".creative-timing");
    const daily = page.getByRole("link",{name:ru?"Открыть Daily для запуска":"Open Daily to launch"});
    await expect(hint).toContainText("5–10");
    await duration.fill("0");
    await expect(save).toBeDisabled();
    await expect(hint).toContainText("60");
    await duration.fill("6");
    await expect(hint).toContainText("5–11");
    await expect(hint).toContainText(ru?"сократите план на 1 с":"shorten the plan by 1 s");
    expect(writes).toEqual([]);
    const persist = async () => {
      const result = page.waitForResponse(r => r.url().includes(root+"/plans/") && r.request().method()==="PUT");
      await save.press("Enter");
      const response = await result;
      expect(response.ok()).toBe(true);
      return response.json();
    };
    const first = await persist();
    expect(first.payload.document.duration_s).toBe(16);
    await expect(daily).toHaveCount(0);
    await expect(page.locator(".creative-prompt")).toContainText(ru?"Для Daily нужен план на 15 с":"Daily requires a 15 s storyboard");
    await hint.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}));
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({path:testInfo.outputPath("timing-"+lang+".png")});
    await duration.fill("4");
    await expect(hint).toContainText(ru?"добавьте 1 с":"add 1 s");
    await duration.fill("6");
    await button(ru?"Переместить раньше":"Move earlier").press("Enter");
    await expect(hint).toContainText("0–6");
    await page.getByRole("button",{name:/^(Кадр|Shot) 2 ·/}).press("Enter");
    await duration.fill("4");
    await expect(hint).toContainText("6–10");
    await expect(hint).toContainText(ru?"сохраните раскадровку":"Freeze this storyboard");
    expect(writes).toEqual(["PUT"]);
    await expect(daily).toHaveCount(0);
    const second = await persist();
    expect(second.payload.document.duration_s).toBe(15);
    await expect(daily).toHaveAttribute("href","/a/food/daily?template="+first.id+"&version=2&plan_sha256="+second.payload.sha256);
    expect(await (await page.request.get(root+"/documents/plan/"+first.id+"?version=1")).json()).toEqual(first);
    expect(writes).toEqual(["PUT","PUT"]);
  });
}
