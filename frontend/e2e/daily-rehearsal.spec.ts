import { test, expect } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test("FIXTURE Daily opts into two Review-only slots, persists them, and opts out explicitly", async ({page}) => {
  const fixtures = fixtureResponses();
  fixtures["/api/ui/preferences"] = {language:"en"};
  fixtures["/api/accounts"] = [{slug:"gaming", name:"Gaming", id:"one", status:"ACTIVE"}];
  const root = "/api/accounts/gaming/social";
  const writes: string[] = [];
  let profile = {enabled:true, version:3, timezone:"UTC", local_time:"08:00", plan_id:"plan",
    plan_version:2, topics:["Balloon"], automation:{rights:"OWN", evidence:"Test", captions:true, partner_banner:null}};
  await page.route("**/api/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const ok = (json:unknown) => route.fulfill({json});
    if (req.method() !== "GET") {
      writes.push(path);
      if (path !== root+"/daily/profile" || req.method() !== "PUT") return route.abort();
      profile = {...profile, ...req.postDataJSON(), version:profile.version+1};
      return ok(profile);
    }
    if (path === root+"/daily") return ok({profile, timezone:"UTC", entries:[], source_runs:[],
      plan_options:[{id:"plan", version:2, name:"My story", duration_s:15}]});
    if (path === root+"/daily/episodes") return ok({episodes:[]});
    if (path === root) return ok({mode:"MOCK", timezone:"UTC", providers:[], connections:[], jobs:[], existing:[], masters:[]});
    if (path.endsWith("/creative-library/documents/plan/plan")) return ok({version:2, payload:{document:{
      plan:{language:"ru",ratio:"9:16",name:"My story"}, duration_s:15, character:{payload:{person:"fictional"}},
      shots:[0,5,10].map(start_s=>({start_s, end_s:start_s+5, operation:"direct", references:[]})),
    }}});
    return path in fixtures ? ok(fixtures[path]) : route.fulfill({status:404,json:{}});
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto("/a/gaming/daily");
  const strategy = page.getByLabel("Monetization", {exact:true});
  const second = page.locator("#daily-second-hour");
  const save = page.getByRole("button", {name:"Save profile",exact:true});
  const topics = page.locator("#daily-topics");
  await expect(strategy).toHaveValue("");
  await expect(second).toHaveCount(0);
  await strategy.selectOption("VK_ADBLOGGER_OZON");
  await expect(page.locator("#daily-wan")).toHaveValue("wan-linked/4");
  await expect(save).toBeDisabled();
  await topics.fill("Balloon\nBAL-LOON!");
  await expect(save).toBeDisabled();
  await topics.fill("Balloon\nFox");
  await second.fill("07:00");
  await expect(save).toBeDisabled();
  await second.fill("18:00");
  const update = () => page.waitForRequest(r=>r.method()==="PUT" && r.url().endsWith("/daily/profile"));
  const [first] = await Promise.all([update(),save.click()]);
  expect(first.postDataJSON()).toMatchObject({expected_version:3,second_local_time:"18:00",
    automation:{monetization:{kind:"AFFILIATE",program:"VK_ADBLOGGER_OZON",mode:"LOCAL_REHEARSAL"}}});
  await expect(save).toBeDisabled();
  await page.reload();
  await expect(second).toHaveValue("18:00");
  await expect(page.getByText(/Publishing is blocked/)).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await strategy.selectOption("");
  const [last] = await Promise.all([update(),save.click()]);
  expect(last.postDataJSON().second_local_time).toBeNull();
  expect(last.postDataJSON().automation).not.toHaveProperty("monetization");
  await expect(second).toHaveCount(0);
  expect(writes).toEqual([root+"/daily/profile",root+"/daily/profile"]);
});
