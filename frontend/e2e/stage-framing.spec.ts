import {test, expect} from "@playwright/test";
import {randomUUID} from "node:crypto";

test("the stage reports an off-axis marker after switching crop and reopening the saved shot", async ({page}) => {
  const root="/api/accounts/gaming/creative-library";
  const headers={"X-Factory-Request":"1"};
  const [id,partner]=[randomUUID(),randomUUID()];
  await page.request.put("/api/ui/preferences",{headers,data:{language:"en"}});
  for(const [actor,name] of [[id,"Mira"],[partner,"Tavi"]]) {
    expect((await page.request.put(root+"/characters/"+actor+"?expected=0",{
      headers,data:{name,person:"fictional",traits:{}},
    })).ok()).toBe(true);
  }
  await page.goto("/a/gaming/creative-library");
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  await page.getByLabel("Video title").fill("Lamp framing");
  await page.getByLabel("Video goal").fill("Keep the lamp visible");
  await page.getByLabel("Character and version").selectOption(id);
  await page.getByRole("combobox",{name:"Second character",exact:true}).selectOption(partner);
  await page.getByLabel("Location",{exact:true}).fill("Workshop");
  await page.getByLabel("Main action",{exact:true}).fill("Mira finds the lamp");
  await page.getByLabel("Output profile").selectOption("structured_previs");
  const advanced=page.getByText("Advanced shot settings",{exact:true});
  await advanced.press("Enter");
  await page.getByLabel("Focal length, mm").fill("89");
  await page.getByLabel(/Calculate field of view/).check();
  await page.getByRole("button",{name:"Add stage placement"}).click();

  const stage=page.getByRole("group",{name:"Stage placement"});
  async function place(marker:string,x:string,z:string) {
    await stage.getByLabel("Move marker").selectOption(marker);
    await stage.getByLabel("X metres").fill(x);
    await stage.getByLabel("Z metres").fill(z);
  }
  await place("camera","0","4");
  await place("primary","0","-3.8");
  await place("secondary","-0.1","-3.8");
  await place("prop","0.6","-3.8");
  const hint=stage.getByRole("status");
  const sector=stage.locator("svg polygon");
  const withinGuide=(x:number,z:number)=>sector.evaluate((polygon,point)=>{
    return (polygon as SVGPolygonElement).isPointInFill(new DOMPoint(200+45*point.x,200+45*point.z));
  },{x,z});
  const ratio=page.getByLabel("Aspect ratio");
  await ratio.selectOption("16:9");
  await expect(hint).toBeEmpty();
  expect(await withinGuide(0,-3.8)).toBe(true);
  expect(await withinGuide(0.6,-3.8)).toBe(true);
  await ratio.selectOption("9:16");
  await expect(hint).toContainText("Lamp");
  expect(await withinGuide(0,-3.8)).toBe(true);
  expect(await withinGuide(0.6,-3.8)).toBe(false);
  await stage.getByLabel("Camera focus").selectOption("prop");
  await expect(hint).toContainText("Primary character");
  await expect(hint).not.toContainText("Lamp");
  await stage.getByLabel("Camera focus").selectOption("secondary");
  await expect(hint).toContainText("Lamp");
  await expect(hint).not.toContainText("Primary character");
  await stage.getByLabel("Camera focus").selectOption("primary");
  await ratio.selectOption("adaptive");
  await expect(hint).toBeEmpty();
  await expect(sector).toHaveCount(0);
  await ratio.selectOption("9:16");
  const response=page.waitForResponse(r=>r.request().method()==="PUT" && r.url().includes(root+"/plans/"));
  await page.getByRole("button",{name:"Freeze storyboard"}).click();
  const saved=await response;
  expect(saved.ok()).toBe(true);
  const {id:planId}=await saved.json();
  await page.reload();
  await page.getByRole("button",{name:"Storyboard",exact:true}).click();
  await page.getByLabel("Saved storyboards").selectOption(planId);
  await expect(ratio).toHaveValue("9:16");
  await advanced.press("Enter");
  await expect(hint).toContainText("Lamp");
  expect(await withinGuide(0,-3.8)).toBe(true);
  expect(await withinGuide(0.6,-3.8)).toBe(false);
});
