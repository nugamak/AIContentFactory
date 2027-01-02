import { expect, test, type Page } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";

test.use({ viewport: { width: 1440, height: 900 }, serviceWorkers: "block", reducedMotion: "reduce" });
const path = "/a/gaming/workflow-studio";
const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true });
const selectAccount = (p: Page) => p.locator(".wf-top select");
const menu = (p: Page) => button(p, "Workflow actions").click();
const check = (p: Page) => button(p, "Check").click();
const dismiss = (p: Page) => p.keyboard.press("Escape");
const start = (p: Page, key: string) => p.locator('[data-template="' + key + '"]').click();

test.beforeEach(async ({ page }) => {
  const fixtures = fixtureResponses();
  fixtures["/api/accounts"] = ["gaming", "food"].map((slug) => ({
    slug,
    id: "test-" + slug,
    name: slug,
    status: "ACTIVE",
  }));
  fixtures["/api/accounts/food/review/inbox"] = { runs: [] };
  fixtures["/api/queue/jobs"] = {
    jobs: [
      { account_id: "test-food", id: "private-job", stage: "Other account", state: "RUNNING" },
      { account_id: "test-gaming", id: "own-job", stage: "Local stage", state: "COMPLETED" },
    ],
    pipeline: [],
  };
  fixtures["/api/providers"] = { gateway: { state: "NOT_CONNECTED" }, routing_mode: { mode: "LOCAL" } };
  for (const slug of ["gaming", "food"]) {
    const root = "/api/accounts/" + slug;
    fixtures[root + "/social"] = { mode: "MOCK", connections: [] };
    fixtures[root + "/social/autopilot"] = {
      daily: null,
      session: { workers: [], paused: true, cycle: false },
    };
  }
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    const r = route.request(),
      url = new URL(r.url());
    if (r.method() !== "GET" || url.origin !== new URL(test.info().project.use.baseURL!).origin) {
      errors.push(r.method() + " " + url.pathname);
      return route.abort();
    }
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (!(url.pathname in fixtures)) {
      errors.push(url.pathname);
      return route.abort();
    }
    return route.fulfill({ json: fixtures[url.pathname] });
  });
  await page.goto(path);
  await expect(page.locator(".wf-intro")).toBeVisible();
  test.info().annotations.push({ type: "fixture", description: "Read-only Factory responses" });
  audits.set(page, errors);
});
const audits = new WeakMap<Page, string[]>();
test("media cards keep mouse pan, node drag, port drag and Fit View distinct", async ({page:p})=>{
  await button(p,"Blank board").click();
  for(const name of ["Brief","Script"]){
    await button(p,"Nodes").click();
    await p.getByLabel("Node search").fill(name);
    await p.locator(".wf-picker [draggable=true]").first().press("Enter");
  }
  await button(p,"Professional").click();
  await button(p,"Fit view").click();
  await expect(p.locator(".react-flow__minimap")).toBeVisible();
  const brief=p.locator(".wf-tile[data-kind=idea]");
  const script=p.locator(".wf-tile[data-kind=script]");
  const transform=()=>p.locator(".react-flow__viewport").evaluate(el=>(el as HTMLElement).style.transform);
  await expect(brief).toBeInViewport();
  await expect(script).toBeInViewport();
  const drag=async(x:number,y:number,dx:number,dy:number)=>{
    await p.mouse.move(x,y);await p.mouse.down();
    await p.mouse.move(x+dx,y+dy,{steps:10});await p.mouse.up();
  };
  const blank=await p.locator(".react-flow__pane").evaluate(el=>{
    const b=el.getBoundingClientRect();
    for(let y=b.top+105;y<b.bottom-80;y+=20)for(let x=b.left+30;x<b.right-100;x+=20){
      if(document.elementFromPoint(x,y)===el)return {x,y};
    }
    throw Error("No empty canvas");
  });
  const a=await transform();
  await drag(blank.x,blank.y,45,20);
  await expect.poll(transform).not.toBe(a);
  const b=await transform();
  const start=(await brief.boundingBox())!;
  await drag(start.x+35,start.y+40,0,45);
  await expect.poll(async()=> (await brief.boundingBox())!.y).toBeGreaterThan(start.y+25);
  expect(await transform()).toBe(b);
  const source=(await brief.locator(".source").boundingBox())!;
  const target=(await script.locator(".target").boundingBox())!;
  await drag(source.x+source.width/2,source.y+source.height/2,target.x-source.x,target.y-source.y);
  await expect(p.locator(".react-flow__edge .wf-runtime-edge")).toHaveCount(1);
  expect(await transform()).toBe(b);
  await p.mouse.move(blank.x,blank.y);
  await p.mouse.wheel(0,-120);
  await expect.poll(transform).not.toBe(b);
  await button(p,"Fit view").click();
  await expect(script).toBeInViewport();
});

test("the minimap selects one node and pans without changing manual zoom or the draft", async ({page}) => {
  await start(page, "story");
  await button(page, "Professional").click();
  const map = page.getByRole("img", {name: "Workflow minimap"});
  const draft = () => page.evaluate(() => localStorage.getItem("factory.workflow.preview.v1.test-gaming"));
  const saved = await draft();
  const camera = page.locator(".wf-camera button").nth(1);
  await camera.click();
  await expect(camera).toHaveText("100%");
  await button(page, "Zoom in").click();
  await expect(camera).toHaveText("120%");
  await map.locator(".react-flow__minimap-node").last().click();
  await expect(page.locator(".wf-tile.picked small")).toHaveText("07");
  await expect(page.locator(".wf-tile.picked")).toBeInViewport({ratio: .95});
  await expect(camera).toHaveText("120%");
  const transform = () => page.locator(".react-flow__viewport").evaluate(el => getComputedStyle(el).transform);
  const old = await transform();
  await map.click({ position: { x: 10, y: 10 } });
  await expect.poll(transform).not.toBe(old);
  await expect(camera).toHaveText("120%");
  await expect(page.locator(".wf-tile.picked small")).toHaveText("07");
  expect(await draft()).toBe(saved);
});

test("inspector follows a folded connection without editing the graph or resetting zoom", async ({page}) => {
  await page.clock.install({time: new Date("2026-01-01T10:00:00Z")});
  await start(page, "story");
  await button(page, "Professional").click();
  await button(page, "Group").click();
  await page.locator("dialog select").last().selectOption({index: 1});
  // Hold the automatic fit until the user has chosen the camera position.
  await page.clock.pauseAt(new Date("2026-01-01T10:01:00Z"));
  await button(page, "Fold group").click();
  const nodes = page.locator(".react-flow__node");
  await expect(nodes).toHaveCount(6);
  const camera = page.locator(".wf-camera button").nth(1);
  await camera.click();
  // Two animation frames for the explicit zoom, still before the 60 ms refit.
  await page.clock.runFor(32);
  await expect(camera).toHaveText("100%");
  await page.clock.runFor(250);
  await page.clock.resume();
  await expect(camera).toHaveText("100%");
  await button(page, "Zoom in").click();
  await expect(camera).toHaveText("120%");
  const draft = () => page.evaluate(() => localStorage.getItem("factory.workflow.preview.v1.test-gaming"));
  const saved = await draft();
  const panel = page.locator(".wf-inspect");
  await panel.getByRole("button", {name: "Next · Script"}).press("Enter");
  await expect(panel.locator("h2")).toHaveText("Script");
  await expect(nodes).toHaveCount(7);
  await expect(page.locator(".wf-tile.picked small")).toHaveText("02");
  await expect(page.locator(".wf-tile.picked")).toBeInViewport({ratio: .95});
  await expect(panel.locator("h2")).toBeFocused();
  await panel.getByRole("button", {name: "← Brief"}).press("Enter");
  await expect(panel.locator("h2")).toHaveText("Brief");
  await expect(panel.locator("h2")).toBeFocused();
  await expect(page.locator(".wf-tile.picked small")).toHaveText("01");
  await expect(page.locator(".wf-tile.picked")).toBeInViewport({ratio: .95});
  await expect(camera).toHaveText("120%");
  // A real resize should still refit the expanded graph.
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(camera).not.toHaveText("120%");
  await expect(nodes.first()).toBeInViewport({ratio: .95});
  await expect(nodes.last()).toBeInViewport({ratio: .95});
  expect(await draft()).toBe(saved);
});

test("compact inspector keeps the keyboard on the destination step", async ({page}) => {
  await page.setViewportSize({width:320,height:820});
  await page.evaluate(() => localStorage.setItem("wf.lang", "ru"));
  await page.reload();
  await start(page, "story");
  const inspector = page.locator("dialog .wf-inspect");
  await inspector.getByRole("button", {name: "Далее · Сценарий"}).press("Enter");
  await expect(inspector.locator("h2")).toHaveText("Сценарий");
  await expect(inspector.locator("h2")).toBeFocused();
  await expect(inspector.locator("h2")).toBeInViewport();
  await page.keyboard.press("Tab");
  await expect(inspector.locator("textarea")).toBeFocused();
  await dismiss(page);
  await expect(page.locator("dialog")).toHaveCount(0);
});

test("folded groups keep board numbers and reveal the exact step on a keyboard jump", async ({page}) => {
  await start(page, "story");
  await button(page, "Professional").click();
  await button(page, "Group").click();
  await page.locator("dialog select").last().selectOption({index: 1});
  await button(page, "Fold group").click();
  const nodes = page.locator(".react-flow__node");
  await expect(nodes).toHaveCount(6);
  await expect(nodes.nth(1)).toHaveAccessibleName("3 · Shots");
  await button(page, "Nodes").press("Enter");
  const field = page.getByLabel("Node search");
  await field.fill("02");
  await field.press("Tab");
  await page.keyboard.press("Enter");
  await expect(nodes).toHaveCount(7);
  await expect(page.locator(".wf-tile.picked small")).toHaveText("02");
  await expect(page.locator(".wf-tile.picked")).toBeInViewport({ratio: .95});
});

for (const language of ["ru", "en"]) for (const count of [100, 500]) {
  test(language + " fits a tall draft and finds a repeated step by number without adding a node · " + count, async ({page}) => {
    if (count === 500) await page.setViewportSize({width: 1280, height: 720});
    const ru = language === "ru";
    const key = "factory.workflow.preview.v1.test-gaming";
    const saved = await page.evaluate(({key, language, count}) => {
      localStorage.setItem("wf.mode", "pro");
      localStorage.setItem("wf.lang", language);
      // Same row spacing as Arrange nodes. This is a local layout, not a runnable graph.
      const nodes = Array.from({length: count}, (_, i) => ({
        id: "node-" + i, kind: "script", position: {x: 0, y: i * 248}, note: "", setting: "",
      }));
      const flow = {id: "long", name: "Long", updated: new Date().toISOString(), preset: "blank",
        archived: false, versions: [], graph: { nodes, edges: [], group: [] }};
      const draft = JSON.stringify({current: flow.id, items: [flow]});
      localStorage.setItem(key, draft);
      return draft;
    }, {key, language, count});
    await page.goto(path + "?view=board");
    await button(page, ru ? "Вместить схему" : "Fit view").click();
    const nodes = page.locator(".react-flow__node");
    await expect(nodes).toHaveCount(count);
    await expect.poll(() => nodes.evaluateAll(items => {
      const canvas = items[0].closest(".react-flow")!.getBoundingClientRect();
      return items.filter(item => {
        const box = item.getBoundingClientRect();
        return box.top >= canvas.top && box.bottom <= canvas.bottom;
      }).length;
    })).toBe(count);
    await expect(nodes.first()).toBeInViewport({ratio: .95});
    await expect(nodes.last()).toBeInViewport({ratio: .95});
    const picker = button(page, ru ? "Узлы" : "Nodes");
    await picker.press("Enter");
    const search = page.getByLabel(ru ? "Поиск узлов" : "Node search");
    const results = page.locator(".wf-picker button");
    const title = ru ? "Сценарий" : "Script";
    await search.fill(title);
    await expect(results.first()).toHaveAccessibleName("01 " + title);
    await search.fill((ru ? "№ " : "#") + count);
    await expect(results).toHaveCount(1);
    await expect(results).toHaveAccessibleName(count + " " + title);
    await search.press("Enter");
    await expect(picker).toBeFocused();
    await expect(page.locator(".wf-tile.picked small")).toHaveText(String(count));
    await expect(page.locator(".wf-tile.picked")).toBeInViewport({ratio: .95});
    await expect(page.locator(".wf-camera button").nth(1)).toHaveText("100%");
    expect(await page.evaluate(k => localStorage.getItem(k), key)).toBe(saved);
  });
}

test("selection does not imply execution, local media stays in this session",async({page:p})=>{
  await start(p,"story");
  const tile=p.locator('.wf-tile[data-kind="video"]');
  await tile.click();
  await expect(tile).toHaveAttribute("data-state","unknown");
  await expect(p.locator(".wf-signal,[data-handoff]")).toHaveCount(0);
  await p.locator(".wf-local summary").click();
  await p.locator(".wf-local input").setInputFiles({name:"broken.png",mimeType:"image/png",buffer:Buffer.from("unsupported")});
  await expect(tile).toContainText("Media unavailable");
  await expect(tile).toContainText("Local preview");
  await p.locator(".wf-local input").setInputFiles({name:"clip.wav",mimeType:"audio/wav",buffer:Buffer.from("local")});
  await expect(tile.locator("audio")).toHaveAttribute("preload","none");
  await p.reload();
  await expect(p.locator(".wf-media")).toHaveCount(0);
});
test.afterEach(async ({ page }) => {
  expect(audits.get(page)).toEqual([]);
});

test("check the brief, inspect real destinations, separate runs from graph checks", async ({ page: p }) => {
  await start(p, "story");
  await check(p);
  await expect(p.getByRole("dialog")).toContainText("Enter a brief");
  await dismiss(p);
  await p.locator(".wf-inspect textarea").fill("A paper boat");
  await check(p);
  await expect(p.locator("dialog a").first()).toHaveAttribute("href", "/a/gaming/workspace?tab=agent");
  await expect(p.locator("dialog a[download]")).toHaveAttribute(
    "href",
    "data:text/plain;charset=utf-8,A%20paper%20boat",
  );
  await button(p, "View history").click();
  await expect(p.locator(".wf-history")).toContainText("Local stage");
  await expect(p.locator(".wf-history")).not.toContainText("Other account");
  await button(p, "Editor").click();
  await p.locator("[data-kind=video]").click();
  await expect(p.locator(".wf-inspect")).toContainText("NOT_CONNECTED");
  await expect(p.locator(".wf-inspect a").last()).toHaveAttribute("href", "/a/gaming/daily");
  await p.locator("[data-kind=review]").click();
  await button(p, "Account results").click();
  await expect(p.locator(".wf-shelf a").first()).toHaveAttribute(
    "href",
    "/a/gaming/review?run=fixture-run&clip=fixture-clip-0",
  );
  await expect(p.locator(".wf-shelf video")).toHaveCount(0);
});

test("copy layout only, switch accounts, restore a checkpoint, duplicate and unarchive", async ({
  page: p,
}) => {
  await start(p, "story");
  const input = p.locator(".wf-inspect textarea");
  await input.fill("Game concept");
  await button(p, "Save version").click();
  await input.fill("Second concept");
  await menu(p);
  await button(p, "Copy to account").click();
  await button(p, "Create copy").click();
  await expect(selectAccount(p)).toHaveValue("food");
  await expect(input).toHaveValue("");
  await expect(p.locator(".wf-tile")).toHaveCount(7);
  await input.fill("Food concept");
  await selectAccount(p).selectOption("gaming");
  await expect(input).toHaveValue("Second concept");
  await p.reload();
  await expect(input).toHaveValue("Second concept");
  await button(p, "Versions").click();
  await p.locator("dialog button").filter({ hasText: "Restore" }).first().click();
  await expect(input).toHaveValue("Game concept");
  await menu(p);
  await button(p, "Rename").click();
  await p.locator("dialog input").fill("First story");
  await button(p, "Save").click();
  await menu(p);
  await button(p, "Duplicate").click();
  await expect(p.locator(".wf-toolbar h1")).toHaveText("First story · copy");
  await expect(input).toHaveValue("Game concept");
  await menu(p);
  await button(p, "Archive").click();
  await p.locator(".wf-row").click();
  await expect(input).toHaveValue("Game concept");
  await selectAccount(p).selectOption("food");
  await expect(input).toHaveValue("Food concept");
});

test("build on a blank board without dragging, then fold, zoom and disconnect", async ({ page: p }) => {
  await button(p, "Blank board").click();
  await check(p);
  await expect(p.locator("dialog")).toContainText("Add a starting node");
  await dismiss(p);
  for (const kind of ["Brief", "Script"]) {
    await button(p, "Nodes").click();
    await p.getByLabel("Node search").fill(kind);
    await p.locator(".wf-picker [draggable=true]").first().press("Enter");
  }
  await p.locator("[data-kind=idea]").click();
  await p.locator(".wf-inspect select").selectOption({ index: 1 });
  await expect(p.locator(".react-flow__edge")).toHaveCount(1);
  await button(p, "Professional").click();
  await button(p, "Group").click();
  await p.locator("dialog select").last().selectOption({ index: 1 });
  await button(p, "Fold group").click();
  await expect(p.locator(".wf-tile")).toHaveCount(1);
  await button(p, "Expand").click();
  await expect(p.locator(".wf-tile")).toHaveCount(2);
  await button(p, "Zoom in").click();
  await button(p, "Fit view").click();
  await button(p, "Disconnect 2").click();
  await expect(p.locator(".react-flow__edge")).toHaveCount(0);
});

test("responsive re-fit, compact input, language, tool search and exit to original URLs", async ({
  page: p,
}) => {
  await start(p, "story");
  await expect(p.locator(".wf-tile")).toHaveCount(7);
  await p.setViewportSize({ width: 1024, height: 768 });
  await expect
    .poll(() =>
      p.locator(".wf-tile").evaluateAll((nodes) =>
        nodes.every((el) => {
          const b = el.getBoundingClientRect(),
            c = el.closest(".wf-canvas")!.getBoundingClientRect();
          return (
            b.width > 0 && b.left >= c.left && b.right <= c.right && b.top >= c.top && b.bottom <= c.bottom
          );
        }),
      ),
    )
    .toBe(true);
  await button(p, "System").press("Enter");
  await dismiss(p);
  await expect(button(p, "System")).toBeFocused();
  await p.setViewportSize({ width: 768, height: 880 });
  await button(p, "Menu").press("Enter");
  await expect(p.locator("dialog nav")).toBeVisible();
  await dismiss(p);
  await expect(button(p, "Menu")).toBeFocused();
  await p.setViewportSize({ width: 390, height: 844 });
  await expect(p.locator(".wf-compact button")).toHaveCount(7);
  await p.locator(".wf-compact button").first().click();
  await p.locator("dialog textarea").fill("Phone");
  await dismiss(p);
  await expect(p.locator(".wf-compact")).toContainText("Phone");
  await button(p, "RU").click();
  await button(p, "Меню").press("Enter");
  await button(p, "Система").click();
  await p.getByLabel("Поиск разделов").fill("daily");
  await expect(p.locator(".wf-toolbox a")).toHaveAttribute("href", "/a/gaming/daily");
  await dismiss(p);
  await expect(p.locator("dialog")).toHaveCount(0);
  expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("newer storage from another tab never gets replaced by a stale session", async ({ page: p }) => {
  await start(p, "cut");
  const key = "factory.workflow.preview.v1.test-gaming";
  await p.evaluate((k) => localStorage.setItem(k, "{broken"), key);
  await p.locator(".wf-inspect textarea").fill("Unsaved work");
  await expect(p.getByRole("alert")).toBeVisible();
  await expect(selectAccount(p)).toBeDisabled();
  await expect(button(p, "Check")).toBeDisabled();
  expect(await p.evaluate((k) => localStorage.getItem(k), key)).toBe("{broken");
  await p.reload();
  await expect(p.getByRole("alert")).toBeVisible();
  expect(await p.evaluate((k) => localStorage.getItem(k), key)).toBe("{broken");
});

for (const key of ["cut", "render"])
  test(key + " keeps the import and permission boundary", async ({ page: p }) => {
    await start(p, key);
    await expect(p.locator(".wf-tile")).toHaveCount(5);
    await check(p);
    await expect(p.locator("dialog a")).toHaveAttribute("href", "/a/gaming/overview");
    await expect(p.locator("dialog")).toContainText(key === "cut" ? "rights" : "No Blender adapter");
  });

test("FIXTURE a checked story binds only a matching Daily quote, never starts a job", async ({page}) => {
  const sha = "a".repeat(64), pin = {id:"plan",version:1,sha256:sha};
  const steps = ["idea","script","frames","video","voice","edit","review"];
  let reads = 0;
  const writes: unknown[] = [];
  await page.route("**/api/accounts/gaming/social/daily/story-workflow", route => {
    const req = route.request();
    if (req.method() === "GET") return route.fulfill({ json: {
      current: null, quote_sha256: sha,
      document: {schema:"daily-story/1",output:"LOCAL_REVIEW",account_id:"test-gaming",profile_version:4,
        steps,topics: ++reads === 1 ? ["Forest","Lake"] : ["Forest","Balloon"],max_external_cost_usd_micros:0,
        plan:{...pin,name:"Two shorts"},product_sha256:sha,voice:"piper-denis-ru/1",video:"wan-gguf-288x512/1",
        times:["08:00","16:00"],timezone:"UTC",banner:{start_s:4,end_s:6}},
    }});
    writes.push(req.postDataJSON());
    return route.fulfill({json:pin});
  });
  await start(page,"story");
  await page.locator(".wf-inspect textarea").fill("Forest\nBalloon");
  await check(page);
  const compare = button(page,"Compare with Daily profile");
  const bind = button(page,"Bind to schedule");
  await compare.click();
  await expect(page.getByText(/The lane or topics differ/)).toBeVisible();
  await expect(bind).toHaveCount(0);
  await compare.click();
  await expect(page.getByText(/Two shorts/)).toBeVisible();
  expect(writes).toEqual([]);
  await bind.click();
  await expect(page.getByText(/Daily template v1/)).toBeVisible();
  await expect(page.getByRole("link",{name:"Open Daily to run"})).toHaveAttribute("href","/a/gaming/daily");
  expect(writes).toEqual([{steps,quote_sha256:sha,confirmed:true,max_external_cost_usd_micros:0}]);
});

test("typed continuation, reversible multi-selection and per-board edit history", async ({page}) => {
  await button(page, "Blank board").click();
  await button(page, "Professional").click();
  const tiles = page.locator(".wf-tile");
  const wires = page.locator(".wf-runtime-edge");
  const undo = button(page, "Undo edit");
  const redo = button(page, "Redo edit");
  await expect(undo).toBeDisabled();
  await button(page,"Nodes").click();
  await page.getByLabel("Node search").fill("Brief");
  await page.locator(".wf-picker [draggable=true]").first().press("Enter");
  await expect(tiles).toHaveCount(1);
  // The new tile is visible at the origin before React Flow measures it and
  // fits the first node. A hover alone can still sample the pre-fit handle.
  const output = tiles.locator(".source");
  const pane = page.locator(".react-flow__pane");
  await expect.poll(async () => {
    const [tile, area] = await Promise.all([tiles.boundingBox(), pane.boundingBox()]);
    return !!tile && !!area && Math.abs(tile.x + tile.width / 2 - area.x - area.width / 2) < 3;
  }, { message: "first node fitted to the center of the canvas" }).toBe(true);
  await output.hover();
  const pos = (await output.boundingBox())!;
  const x = pos.x + pos.width / 2, y = pos.y + pos.height / 2;
  const drop = { x: x + 95, y: y + 85 };
  expect(await pane.evaluate((el, point) => document.elementFromPoint(point.x, point.y) === el, drop)).toBe(true);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(drop.x, drop.y, {steps: 16});
  await expect(page.locator(".react-flow__connection-path")).toBeVisible();
  await page.mouse.up();
  const options = page.locator(".wf-picker button");
  await expect(options).toHaveCount(2);
  await expect(options.filter({hasText:/^Generate · MOCK$/})).toHaveCount(1);
  const script = options.filter({hasText:/^Script$/});
  await expect(script).toHaveCount(1);
  await script.press("Enter");
  await expect(wires).toHaveCount(1);
  await expect(page.locator('.wf-tile[data-kind="script"]')).toHaveCount(1);
  await undo.press("Enter");
  await expect(tiles).toHaveCount(1);
  await expect(wires).toHaveCount(0);
  await redo.press("Enter");
  await expect(tiles).toHaveCount(2);
  await tiles.first().click();
  await tiles.last().click({modifiers:["Shift"]});
  await expect(page.locator(".wf-tile.picked")).toHaveCount(2);
  await button(page, "Duplicate selection").press("Enter");
  await expect(tiles).toHaveCount(4);
  await expect(wires).toHaveCount(2);
  await undo.click();
  await expect(tiles).toHaveCount(2);
  await button(page,"Arrange nodes").press("Enter");
  await expect(redo).toBeDisabled();
  await expect(wires).toHaveCount(1);
  await selectAccount(page).selectOption("food");
  await expect(page.locator(".wf-intro")).toBeVisible();
  await button(page,"Blank board").click();
  await expect(undo).toBeDisabled();
  await expect(redo).toBeDisabled();
  await expect(tiles).toHaveCount(0);
});

test("local file previews cannot become Review results or enter a draft", async ({page}) => {
  await start(page, "story");
  const input = page.locator(".wf-local input");
  const draft = () => page.evaluate(() => localStorage.getItem("factory.workflow.preview.v1.test-gaming"));
  const before = await draft();
  await page.locator('[data-kind="review"]').click();
  await expect(input).toHaveCount(0);
  await page.locator('[data-kind="video"]').click();
  await page.locator(".wf-local summary").click();
  await input.setInputFiles({name:"empty.mp4",mimeType:"video/mp4",buffer:Buffer.alloc(0)});
  await expect(page.getByText(/Choose PNG.*100 MB/)).toBeVisible();
  await expect(page.locator(".wf-media")).toHaveCount(0);
  // A valid 10 ms, 8 kHz mono PCM file. A decoder may discard placeholder bytes.
  const header = Buffer.from("524946467400000057415645666d74201000000001000100401f0000401f0000010008006461746150000000","hex");
  await input.setInputFiles({name:"local.wav",mimeType:"audio/wav",buffer:Buffer.concat([header,Buffer.alloc(80,128)])});
  await expect(page.locator(".wf-media audio")).toHaveCount(1);
  expect(await draft()).toBe(before);
  await button(page, "Professional").click();
  await button(page, "Duplicate selection").click();
  await expect(page.locator('[data-kind="video"]')).toHaveCount(2);
  await expect(page.locator(".wf-media audio")).toHaveCount(1);
  expect(await draft()).not.toContain("blob:");
  await button(page, "Undo edit").click();
  await expect(page.locator('[data-kind="video"]')).toHaveCount(1);
  await page.reload();
  await expect(page.locator(".wf-media")).toHaveCount(0);
});
for (const ru of [false, true]) {
  for (const video of [true, false]) {
    const limit = video ? 240 : 100;
    test("Brief guidance · " + (video ? "MOCK" : "episode") + (ru ? " RU" : " EN"), async ({ page }) => {
      if (ru) await button(page, "RU").click();
      const label = video ? (ru ? "Видео по тексту · MOCK" : "Text to video · MOCK")
        : (ru ? "Выпуск из темы" : "Episode from topic");
      await button(page, label).press("Enter");
      await page.locator('.wf-tile[data-kind="idea"]').click();
      const field = page.getByLabel(ru ? "О чём видео?" : "What is your video about?");
      const hint = video ? (ru ? /описание.*240/i : /description.*240/i)
        : (ru ? /тема на русском.*100/i : /Russian topic.*100/i);
      await expect(field).toHaveAccessibleDescription(hint);
      const text = "Я".repeat(limit);
      await field.fill(text);
      await expect(field).toHaveAccessibleDescription(new RegExp(limit + " / " + limit));
      await expect(field).not.toHaveAttribute("aria-invalid", "true");
      await field.press("End");
      await page.keyboard.insertText("!");
      await expect(field).toHaveValue(text + "!");
      await expect(field).toHaveAttribute("aria-invalid", "true");
      await button(page, ru ? "Проверить" : "Check").press("Enter");
      const dialog = page.getByRole("dialog");
      await expect(dialog).toContainText(String(limit));
      await expect(dialog).not.toContainText(/Factory Agent/);
      await dismiss(page);
      await expect(field).toHaveValue(text + "!");
      await field.fill(text);
      await expect(field).not.toHaveAttribute("aria-invalid", "true");
    });
  }
}

test("the builder separates local drafts from saved account workflows", async ({page}) => {
  await expect(page.locator(".wf-tag")).toHaveText("Builder");
  await expect(page.getByRole("link", { name: "KadrDeck home" })).toHaveAttribute("href", "/");
  await expect(page.locator(".wf-intro")).toContainText("Drafts stay in this browser.");
  await expect(button(page, "Text to video · MOCK")).toBeVisible();
  await page.setViewportSize({width: 320, height: 800});
  await expect(page.locator(".wf-intro")).toContainText("Saved video workflows belong to this account.");
  await expect(page.getByRole("link", { name: "Saved video workflows" })).toHaveAttribute("href", "?view=video");
  await button(page, "Menu").press("Enter");
  await expect(page.getByRole("link", { name: "KadrDeck home" })).toBeVisible();
  expect(audits.get(page)).toEqual([]);
});
