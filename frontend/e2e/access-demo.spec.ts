import { test, expect } from "@playwright/test";

test("Desktop sandbox verifies access with the live local server, without unlocking payment", async ({page})=>{
  await page.addInitScript(()=>{
    localStorage.setItem("aicf.lang", "en");
    localStorage.setItem("subscription", "paid");
  });
  await page.route("**/api/ui/preferences",route=>route.fulfill({json:{language:"en"}}));
  await page.setViewportSize({width:320,height:820});
  await page.goto("/access?paid=true");
  const section=page.locator(".desk-account");
  const login=section.getByRole("button",{name:"Test sign-in"});
  const refresh=section.getByRole("button",{name:"Check subscription"});
  const checkout=section.getByRole("button",{name:"Subscribe on the website"});
  await expect(login).toBeEnabled();
  await expect(checkout).toBeDisabled();
  await login.press("Enter");
  await expect(section.getByText("Trial plan")).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.reload();
  await expect(section.getByText("Trial plan")).toBeVisible();
  const status=page.waitForResponse(r=>r.url().endsWith("/access-demo/status")&&r.request().method()==="POST");
  await refresh.press("Enter");
  expect(await (await status).json()).toMatchObject({sandbox:true,credits:0,paid_limit:0,checkout:null});
  await expect(section.getByRole("status")).toContainText("No paid subscription");
  await expect(checkout).toBeDisabled();
  await page.route("**/access-demo/status",r=>r.abort(),{times:1});
  await refresh.click();
  await expect(section.getByRole("status")).toContainText("Factory is offline");
  await expect(section.getByText("Trial plan")).toHaveCount(0);
  await refresh.click();
  await section.getByRole("button",{name:"Sign out"}).click();
  await expect(login).toBeEnabled();
  await expect(checkout).toBeDisabled();
});
