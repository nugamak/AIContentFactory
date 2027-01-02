import { expect, test } from "@playwright/test";
import { fixtureResponses } from "./fixtures/review-r409";
import type { Graph } from "../src/workflow/graph";

test.use({ viewport: { width: 1440, height: 900 }, serviceWorkers: "block", reducedMotion: "reduce" });

const studio = "/a/gaming/workflow-studio";
const root = "/api/accounts/gaming";
const endpoint = root + "/studio/video-workflows";
const id = "a".repeat(36), doc = "b".repeat(36), sha256 = "c".repeat(64), job = "1".repeat(26);
const target = studio + "?view=video&workflow=" + id;
const timezone = "Asia/Tashkent", local = "2099-12-30T19:58";
const prompt = "A paper boat under a bridge";
const muse = { id: "muse", model: "muse-video-2.0", provider: "meta-muse-mock",
  mode: "MOCK", origin: null, capability_sha256: "1".repeat(64) };
const server = { id: "d".repeat(36), model: "lab/boat", provider: "server-video-mock",
  mode: "MOCK", origin: "https://one.example.invalid", capability_sha256: "2".repeat(64) };
const other = { ...server, id: "e".repeat(36), origin: "https://two.example.invalid", capability_sha256: "3".repeat(64) };

function videoFixtures(language: string) {
  const fixtures = fixtureResponses();
  const account = { slug: "gaming", name: "Gaming", status: "ACTIVE", id: "fixture-account" };
  fixtures["/api/ui/preferences"] = { language };
  fixtures["/api/accounts"] = [account];
  fixtures["/api/autopilot/accounts"] = { schema: "factory.control/1", paused: false, next_after: null,
    checked_at: "2026-12-30T11:00:00Z", items: [{ ...account, permissions: { read: true, bulk: false, publish: false },
      jobs: [], errors: [], slots: [], social_profiles: [], daily_goal: 0 }] };
  fixtures["/api/providers"] = { gateway: { state: "NOT_CONNECTED" }, routing_mode: { mode: "LOCAL" } };
  fixtures[root + "/social"] = { mode: "MOCK", connections: [] };
  fixtures[root + "/social/autopilot"] = { daily: null, session: { workers: [], paused: false, cycle: false } };
  fixtures["/api/queue/jobs"] = { jobs: [], pipeline: [] };
  const workflows: object[] = [];
  fixtures[endpoint] = { schema: "studio.video-catalog/1", account_id: account.id, timezone,
    connections: [muse, other, server], workflows };
  return {fixtures, account, workflows};
}

for (const [language,move] of [["ru",false],["en",false],["en",true]] as const) {
  test("Video workflow · keyboard from Providers to the first simulator prompt · "+language+(move?" · keep focus":""), async ({page})=>{
    const ru=language==="ru";
    const accounts=await (await page.request.get("/api/accounts")).json();
    const account=accounts.find((a:{slug:string})=>a.slug==="gaming");
    const path=root+"/studio/muse";
    const posts:string[]=[];
    let connected=false,release!:()=>void;
    const pending=new Promise<void>(resolve=>{release=resolve});
    await page.setViewportSize({width:320,height:900});
    await page.addInitScript(lang=>localStorage.setItem("aicf.lang",lang),language);
    await page.route("**/api/**",async route=>{
      const req=route.request(), key=new URL(req.url()).pathname;
      if(req.method()!=="GET"){
        posts.push(req.method()+" "+key);
        if(key!==path+"/connect")return route.abort();
        await pending;
        connected=true;
        return ru ? route.abort("connectionreset") : route.fulfill({json:{}});
      }
      if(key===path)return route.fulfill({json:{account_id:account.id,mode:"MOCK",connected,plans:[]}});
      if(key==="/api/ui/preferences")return route.fulfill({json:{language}});
      return route.continue();
    });
    await page.goto("/");
    await page.locator('.studio-start a[href="/providers"]').press("Enter");
    await page.getByRole("link",{name:"Muse · Gaming",exact:true}).press("Enter");
    const button=page.getByRole("button",{name:ru?"Подключить имитацию":"Connect simulator"});
    const accountField=page.locator("main .export-heading select");
    const prompt=page.getByLabel(ru?"Описание нового теста":"New test prompt",{exact:true});
    await button.press("Enter");
    await expect(button).toBeDisabled();
    if(move)await accountField.focus();
    release();
    await expect(prompt).toBeEditable();
    if(move){
      await expect(accountField).toBeFocused();
      expect(posts).toEqual(["POST "+path+"/connect"]);
      return;
    }
    await expect(prompt).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(accountField).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(page.locator("main nav a").last()).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator(".wf-intro button").filter({hasText:"MOCK"})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.goto(studio+"?view=muse");
    await expect(prompt).toBeVisible();
    await expect(prompt).not.toBeFocused();
    expect(posts).toEqual(["POST "+path+"/connect"]);
  });
}

test("Video workflow · unknown current mock model keeps verified history readable only", async ({page, baseURL}) => {
  const { fixtures, account, workflows } = videoFixtures("en");
  const summary = { id, doc, sha256, flow_id:"flow", revision:1, connection_id:"muse", prompt };
  const changed = { ...muse, model:"unrecognized-offline-model", capability_sha256:"6".repeat(64) };
  workflows.push(summary, {...summary, id:"d".repeat(36), doc:"e".repeat(36), prompt:"Second"});
  fixtures[endpoint] = { schema:"studio.video-catalog/1", account_id:account.id, timezone,
    connections:[changed, server], workflows };
  fixtures[endpoint+"/"+id] = { ...summary, account_id:account.id, connection:muse, timezone, job_id:job,
    local_at:null, scheduled_at:null, graph:{flow_id:"flow", revision:1, nodes:[{kind:"idea", note:prompt}]} };
  const master = "7".repeat(26);
  fixtures[root+"/studio/muse/"+doc] = { id:doc, job_id:job, account_id:account.id, mode:"MOCK",
    state:"COMPLETED", phase:"READY", master:{id:master,sha256:"8".repeat(64)},
    review:{run_id:"4".repeat(26),item_id:"5".repeat(26),edit_version_id:"6".repeat(26)} };
  const writes:string[] = [];
  await page.addInitScript(() => localStorage.setItem("aicf.lang","en"));
  await page.route("**/*",route=>{
    const req=route.request(), url=new URL(req.url());
    if (url.origin===new URL(baseURL!).origin && req.method()==="GET") {
      if (!url.pathname.startsWith("/api/")) return route.continue();
      if (url.pathname in fixtures) return route.fulfill({json:fixtures[url.pathname]});
    }
    writes.push(req.method()+" "+url.pathname);
    return route.abort();
  });
  const list=studio+"?view=video", view=page.locator("main.video-workflows");
  await page.goto(list);
  const open=view.locator('a[href="'+target+'"]');
  await expect(open).toBeVisible();
  await expect(view.getByRole("checkbox")).toHaveCount(2);
  await expect(view.getByRole("checkbox").first()).toBeDisabled();
  await expect(view).not.toContainText(changed.model);
  await open.press("Enter");
  await expect(view.locator("a[download]")).toHaveAttribute("href",root+"/content-items/"+"5".repeat(26)+"/approval-renders/"+master);
  await expect(view.getByText("Run now",{exact:true})).toHaveCount(0);
  // A changed origin is an invalid connection, not a simulator version mismatch.
  fixtures[endpoint] = { schema:"studio.video-catalog/1", account_id:account.id, timezone,
    connections:[{...changed, origin:"https://example.invalid"}], workflows };
  await page.goto(list);
  await expect(view.getByRole("button",{name:"Refresh list"})).toBeVisible();
  await expect(open).toHaveCount(0);
  expect(writes).toEqual([]);
});

for (const { language, scheduled, connection } of [
  { language: "ru", scheduled: false, connection: muse },
  { language: "en", scheduled: true, connection: server },
] as const) {
  const ru = language === "ru";
  test(scheduled ? "Video workflow · same model on two servers, schedule and recover a lost reply through GET" :
    "Video workflow · confirm Muse and reopen the saved job in Russian", async ({ page, baseURL }) => {
    const {fixtures, account, workflows} = videoFixtures(language);

    const errors: string[] = [], posts: string[] = [];
    let reads = 0;
    page.on("pageerror", e => errors.push(e.message));
    await page.addInitScript(lang => localStorage.setItem("aicf.lang", lang), language);
    await page.route("**/*", route => {
      const req = route.request(), url = new URL(req.url()), path = url.pathname;
      if (url.origin === new URL(baseURL!).origin) {
        if (req.method() === "GET") {
          if (!path.startsWith("/api/")) return route.continue();
          if (path === endpoint + "/" + id) reads++;
          if (path in fixtures) return route.fulfill({ json: fixtures[path] });
        }
        if (req.method() === "POST") {
          posts.push(path);
          if (path === endpoint) {
            const body = req.postDataJSON();
            const graph: Graph & { flow_id: string; revision: number } = body.graph;
            expect(body).toEqual({ graph, connection_id: connection.id, capability_sha256: connection.capability_sha256 });
            expect(graph.flow_id).toBeTruthy();
            expect(graph.revision).toBe(1);
            expect(graph.nodes.map(n => [n.kind, n.note, n.setting])).toEqual([
              ["idea", prompt, ""], ["generate", "", ""], ["review", "", ""],
            ]);
            expect(graph.edges).toEqual(graph.nodes.slice(1).map((n, i) => ({ source: graph.nodes[i]!.id, target: n.id })));
            const summary = { id, doc, sha256, flow_id: graph.flow_id, revision: graph.revision, connection_id: connection.id, prompt };
            workflows.push(summary);
            const detail = { ...summary, account_id: account.id, timezone, graph, connection,
              job_id: null, scheduled_at: null, local_at: null };
            fixtures[endpoint + "/" + id] = detail;
            return route.fulfill({ json: detail });
          }
          if (path === endpoint + "/" + id + "/run") {
            expect(req.postDataJSON()).toEqual({ sha256, confirmed: true, max_cost_micros: 0,
              ...(scheduled ? { local_at: local, timezone } : {}) });
            const saved = fixtures[endpoint + "/" + id] as object;
            const detail = { ...saved, job_id: job, local_at: scheduled ? local : null,
              scheduled_at: scheduled ? "2099-12-30T14:58:00+00:00" : null };
            fixtures[endpoint + "/" + id] = detail;
            fixtures["/api/queue/jobs"] = { jobs: [{ id: job, account_id: account.id, stage: "creative.studio.muse_mock",
              resource_class: "CPU", state: "QUEUED", attempts: 0, max_attempts: 4, result: null, last_error: null,
              created_at: "2026-12-30T11:00:00Z", updated_at: "2026-12-30T11:00:00Z" }], pipeline: [] };
            fixtures[root + "/studio/muse/" + doc] = { id: doc, account_id: account.id, job_id: job,
              mode: "MOCK", state: "QUEUED", server: connection.origin ? connection : undefined };
            // The queue accepted the request. Only its response was lost.
            return scheduled ? route.abort("connectionreset") : route.fulfill({ json: detail });
          }
        }
      }
      errors.push(req.method() + " " + req.url());
      return route.abort();
    });

    const button = (name: string) => page.getByRole("button", { name, exact: true });
    await page.goto(studio);
    await button(ru ? "Видео по тексту · MOCK" : "Text to video · MOCK").click();
    await page.locator('.wf-tile[data-kind="idea"]').click();
    await page.getByLabel(ru ? "О чём видео?" : "What is your video about?").fill(prompt);
    await button(ru ? "Проверить" : "Check").click();
    const select = page.getByRole("combobox", { name: ru ? "Подключение и модель" : "Connection and model" });
    const model = connection.model + " · " + (connection.origin ?? "Muse");
    await expect(select.getByRole("option", { name: other.model + " · " + other.origin })).toHaveCount(1);
    await select.selectOption({ label: model });
    await button(ru ? "Сохранить видеосхему" : "Save video workflow").click();
    await page.getByRole("link", { name: ru ? "Открыть сохранённую версию" : "Open saved version" }).press("Enter");
    await expect(page).toHaveURL(target);
    // React Router can update the URL before the editor and its textarea unmount.
    // Wait for the saved version, then assert both values on that version only.
    await expect(page.locator("#workflow-main")).toHaveCount(0);
    const savedView = page.locator("main.export-studio");
    await expect(savedView.getByRole("heading", { name: prompt, exact: true })).toBeVisible();
    await expect(savedView.getByText(model, { exact: true })).toBeVisible();
    if (scheduled) {
      await page.setViewportSize({width:320,height:740});
      await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
    }
    const consent = page.getByLabel(ru ? "Подтверждаю один запуск MOCK" : "I confirm one MOCK run");
    if (scheduled) {
      await consent.check();
      await page.getByLabel("Schedule for later").check();
      await expect(consent).toBeDisabled();
      await page.getByLabel("Start time").fill(local);
      await expect(consent).not.toBeChecked();
    }
    const run = button(scheduled ? "Schedule run" : "Запустить сейчас");
    const launchActions = page.getByRole("button", { name: /^(Schedule run|Run now|Запланировать|Запустить сейчас)$/ });
    await expect(run).toBeDisabled();
    expect(posts).toEqual([endpoint]);
    await consent.check();
    await run.click();
    const open = page.getByRole("link", { name: ru ? "Открыть задание" : "Open job" });
    if (scheduled) {
      const status = button("Check status");
      await expect(status).toBeVisible();
      await expect(launchActions).toHaveCount(0);
      await expect(open).toHaveCount(0);
      const before = reads;
      await status.press("Enter");
      await expect(open).toBeVisible();
      expect(reads).toBe(before + 1);
    }
    const queue = "/queue?account=gaming&job=" + job + "&museDoc=" + doc;
    await expect(open).toHaveAttribute("href", queue);
    await page.getByRole("link", { name: ru ? "Все видеосхемы" : "All video workflows" }).press("Enter");
    const version = page.getByRole("link", { name: (ru ? "Открыть версию" : "Open version") + " · " + sha256.slice(0, 12) });
    await expect(version).toHaveAttribute("href", target);
    await version.press("Enter");
    await expect(open).toHaveAttribute("href", queue);
    await page.reload();
    await expect(open).toHaveAttribute("href", queue);
    if (scheduled) await expect(page.getByText("Earliest start " + local.replace("T", " ") + " · " + timezone)).toBeVisible();
    await expect(launchActions).toHaveCount(0);
    await expect(consent).toHaveCount(0);
    if (scheduled) {
      await page.setViewportSize({width:1440,height:900});
      // Restore just the board in a fresh browser shelf. Never import the accepted job or consent.
      await page.evaluate(()=>localStorage.removeItem("factory.workflow.preview.v1.fixture-account"));
      await button("Open a copy in the builder").click();
      await expect(page).toHaveURL(studio+"?view=board");
      await page.locator('.wf-tile[data-kind="idea"]').click();
      await expect(page.getByLabel("What is your video about?")).toHaveValue(prompt);
      await button("Check").click();
      await expect(select).toHaveValue("");
      await expect(button("Save video workflow")).toBeDisabled();
      await page.goto(target);
      await expect(open).toHaveAttribute("href", queue);
    }
    await open.press("Enter");
    await expect(page).toHaveURL(queue);
    await expect(page.getByRole("link", { name: ru ? "Сохранённый тест" : "Saved test" }))
      .toHaveAttribute("href", studio + "?view=muse" + (connection.origin ? "&server=1" : "") + "&doc=" + doc);
    expect(posts).toEqual([endpoint, endpoint + "/" + id + "/run"]);
    expect(errors).toEqual([]);
  });
}

for (const [language, connection] of [["ru", muse], ["en", server]] as const) {
  test("Video workflow · first offline connection keeps the checked board · " + language, async ({page, baseURL}) => {
    const {fixtures, account} = videoFixtures(language);
    const ru = language==="ru";
    const setup = root+"/studio/muse/"+(ru ? "connect" : "server");
    const catalog = fixtures[endpoint] as {connections:object[]};
    catalog.connections = [];
    const posts:string[] = [], unexpected:string[] = [];
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    let checks=0;
    await page.setViewportSize({width:ru ? 1440 : 320, height:880});
    await page.addInitScript(lang => localStorage.setItem("aicf.lang",lang), language);
    await page.route("**/*",async route=>{
      const req=route.request(), url=new URL(req.url()), path=url.pathname;
      if (url.origin===new URL(baseURL!).origin) {
        if (req.method()==="GET") {
          if (!path.startsWith("/api/")) return route.continue();
          if (path===endpoint && catalog.connections.length && ++checks===1)
            return ru ? route.fulfill({status:503,json:{detail:"Unavailable"}})
              : route.fulfill({json:{...catalog,account_id:"foreign"}});
          if (path in fixtures) return route.fulfill({json:fixtures[path]});
        }
        if (req.method()==="POST") {
          posts.push(path);
          if (path===setup) {
            if (!ru) await pending;
            catalog.connections=[connection];
            // Muse accepted the connection but lost its reply. Recover through the catalog only.
            if (ru) return route.abort("connectionreset");
            expect(req.postDataJSON()).toEqual({origin:server.origin,model:server.model});
            return route.fulfill({json:{account_id:account.id,server}});
          }
          if (path===endpoint) {
            const {graph,connection_id,capability_sha256}=req.postDataJSON();
            expect(connection_id).toBe(connection.id);
            expect(capability_sha256).toBe(connection.capability_sha256);
            expect(graph.nodes[0].note).toBe(prompt);
            expect(graph.revision).toBe(ru ? 1 : 2);
            return route.fulfill({json:{id,doc,sha256,flow_id:graph.flow_id,revision:graph.revision,connection_id,
              prompt,account_id:account.id,timezone,graph,connection,job_id:null,scheduled_at:null,local_at:null}});
          }
        }
      }
      unexpected.push(req.method()+" "+path);
      return route.abort();
    });
    const button=(name:string)=>page.getByRole("button",{name,exact:true});
    await page.goto(studio);
    await button(ru?"Видео по тексту · MOCK":"Text to video · MOCK").click();
    if (ru) await page.locator('.wf-tile[data-kind="idea"]').click();
    else await button("1. Brief Open").click();
    await page.getByLabel(ru?"О чём видео?":"What is your video about?").fill(prompt);
    if (!ru) await page.keyboard.press("Escape");
    await button(ru?"Проверить":"Check").click();
    const modal=page.getByRole("dialog");
    const choose=modal.getByRole("combobox",{name:ru?"Подключение и модель":"Connection and model"});
    const save=button(ru?"Сохранить видеосхему":"Save video workflow");
    await expect(modal).toContainText("Gaming · gaming · v1");
    await expect(modal).toContainText(ru?"Нет подключённых моделей":"No models connected");
    await expect(choose).toHaveCount(0);
    await expect(save).toHaveCount(0);
    expect(posts).toEqual([]);
    if (ru) await button("Подключить имитацию Muse").press("Enter");
    else {
      await button("Add server profile").press("Enter");
      await button("Back").press("Enter");
      await expect(button("Add server profile")).toBeFocused();
      await button("Add server profile").press("Enter");
      await modal.getByLabel("Server address",{exact:true}).fill(server.origin);
      await modal.getByLabel("Model ID",{exact:true}).fill(server.model);
      expect(await modal.evaluate(el=>el.scrollWidth-el.clientWidth)).toBe(0);
      try {
        await button("Save profile").press("Enter");
        await expect.poll(()=>posts).toEqual([setup]);
        await page.keyboard.press("Escape");
        await button("Check").press("Enter");
        await expect(modal).toContainText("Gaming · gaming · v2");
        await expect(button("Add server profile")).toBeDisabled();
        await expect(button("Connect Muse simulator")).toBeDisabled();
      } finally { release(); }
    }
    await expect(modal.getByRole("alert")).toBeVisible();
    await expect(choose).toHaveCount(0);
    await expect(save).toHaveCount(0);
    expect(posts).toEqual([setup]);
    await button(ru?"Обновить список моделей":"Refresh model list").press("Enter");
    await expect(choose).toBeFocused();
    await expect(choose).toHaveValue("");
    await expect(save).toBeDisabled();
    expect(checks).toBe(2);
    await choose.selectOption(connection.capability_sha256);
    if (!ru) {
      await expect(modal.getByText(server.origin,{exact:true})).toBeVisible();
      expect(await modal.evaluate(el=>el.scrollWidth-el.clientWidth)).toBe(0);
    }
    await save.press("Enter");
    await expect(modal.getByRole("link",{name:ru?"Открыть сохранённую версию":"Open saved version"}))
      .toHaveAttribute("href",target);
    expect(posts).toEqual([setup,endpoint]);
    expect(unexpected).toEqual([]);
  });

  test("Video workflow · single saved result requires a fresh matching receipt · " + language, async ({page, baseURL}) => {
    const {fixtures, account} = videoFixtures(language);
    const ru = language === "ru";
    const run = "4".repeat(26), item = "5".repeat(26), edit = "6".repeat(26), master = "7".repeat(26);
    const flow_id = "flow", revision = 1;
    fixtures[endpoint + "/" + id] = { id, doc, sha256, flow_id, revision, connection_id:connection.id,
      account_id:account.id, prompt, connection, timezone, job_id:job, local_at:null, scheduled_at:null,
      graph:{flow_id, revision, nodes:[{kind:"idea", note:prompt}]} };
    const ready = { id:doc, job_id:job, account_id:account.id, mode:"MOCK", state:"COMPLETED", phase:"READY",
      server:connection.origin ? connection : undefined, master:{id:master, sha256:"8".repeat(64)},
      review:{run_id:run, item_id:item, edit_version_id:edit} };
    const unexpected:string[] = [];
    // Hold the first refresh of a ready master until the keyboard checks finish.
    let reads = 0;
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.setViewportSize({width:ru ? 320 : 1440, height:880});
    await page.addInitScript(lang => localStorage.setItem("aicf.lang",lang), language);
    await page.route("**/*", async route => {
      const req = route.request(), url = new URL(req.url()), path = url.pathname;
      if (url.origin === new URL(baseURL!).origin && req.method() === "GET") {
        if (!path.startsWith("/api/")) return route.continue();
        if (path === root + "/studio/muse/" + doc) {
          reads++;
          if (reads === 1) return route.fulfill({json:{...ready, state:"QUEUED", phase:"QUEUED", review:null, master:null}});
          if (reads === 3) {
            await pending;
            return route.fulfill({status:503, json:{detail:"Unavailable"}});
          }
          if (reads === 5) {
            const mismatch = ru ? {account_id:"foreign"} : {server:other};
            return route.fulfill({json:{...ready, ...mismatch}});
          }
          return route.fulfill({json:ready});
        }
        if (path in fixtures) return route.fulfill({json:fixtures[path]});
      }
      unexpected.push(req.method()+" "+path);
      return route.abort();
    });
    await page.goto(target);
    const view = page.locator("main.video-workflows");
    const refresh = view.getByRole("button", {name:ru ? "Обновить статус" : "Refresh status"});
    const review = view.getByRole("link", {name:ru ? "Открыть мастер в Review" : "Open master in Review"});
    const download = view.locator("a[download]");
    const actions = view.locator('a[href*="exportMaster="], a[download]');
    await expect(view.getByText(ru ? "В очереди" : "Queued", {exact:true})).toBeVisible();
    await expect(actions).toHaveCount(0);
    await refresh.press("Enter");
    await expect(review).toHaveAttribute("href", "/a/gaming/review?run="+run+"&clip="+item+"&exportEdit="+edit+"&exportMaster="+master);
    await expect(download).toHaveAttribute("href", root+"/content-items/"+item+"/approval-renders/"+master);
    await expect(view).toContainText(ready.master.sha256);
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
    await refresh.press("Enter");
    try {
      await expect(refresh).toHaveAttribute("aria-busy","true");
      await expect(refresh).toBeFocused();
      await expect(actions).toHaveCount(0);
      await page.keyboard.press("Enter");
    } finally { release(); }
    const error = view.getByRole("alert");
    await expect(error).toBeVisible();
    await expect(actions).toHaveCount(0);
    await expect(refresh).toBeFocused();
    expect(reads).toBe(3);
    await page.keyboard.press("Enter");
    await expect(review).toBeVisible();
    expect(reads).toBe(4);
    // A successful HTTP response with a mismatched identity must revoke the links too.
    await refresh.press("Enter");
    await expect(error).toBeVisible();
    expect(reads).toBe(5);
    await expect(actions).toHaveCount(0);
    await expect(view.getByRole("link", {name:ru ? "Открыть задание" : "Open job"}))
      .toHaveAttribute("href", "/queue?account=gaming&job="+job+"&museDoc="+doc);
    await refresh.press("Enter");
    await expect(review).toBeVisible();
    expect(reads).toBe(6);
    expect(unexpected).toEqual([]);
  });

  test("Video workflow · reopen only a verified earlier rehearsal · " + language, async ({page, baseURL}) => {
    const {fixtures, account} = videoFixtures(language);
    const ru = language==="ru", detailUrl = root + "/studio/muse/" + doc;
    const posts:string[] = [], unexpected:string[] = [];
    let reads=0;
    await page.addInitScript(lang => localStorage.setItem("aicf.lang",lang), language);
    await page.route("**/*",route=>{
      const req=route.request(), url=new URL(req.url()), path=url.pathname;
      if (url.origin===new URL(baseURL!).origin) {
        if (req.method()==="POST" && path===endpoint) {
          const {graph,capability_sha256}=req.postDataJSON();
          posts.push(path);
          return route.fulfill({status:409,json:{detail:{
            code:"VIDEO_EXISTING_REHEARSAL", account_id:posts.length===1 ? "foreign" : account.id,
            doc, doc_sha256:sha256, capability_sha256, flow_id:graph.flow_id, revision:graph.revision,
          }}});
        }
        if (req.method()==="GET") {
          if (!path.startsWith("/api/")) return route.continue();
          if (path===detailUrl) {
            reads++;
            const prior={id:doc, account_id:account.id, mode:"MOCK", scenario:ru?"lost":"restart",
              prompt, version:1, sha256, server:ru?undefined:server, job_id:job};
            if (reads===1) return route.fulfill({json:ru ? {...prior,prompt:"Unrelated"} : {...prior,server:other}});
            if (reads===2) return route.fulfill({json:{...prior,sha256:"8".repeat(64)}});
            return route.fulfill({json:prior});
          }
          if (path in fixtures) return route.fulfill({json:fixtures[path]});
        }
      }
      unexpected.push(req.method()+" "+path);
      return route.abort();
    });
    const button=(name:string)=>page.getByRole("button",{name,exact:true});
    await page.goto(studio);
    await button(ru?"Видео по тексту · MOCK":"Text to video · MOCK").click();
    await page.locator('.wf-tile[data-kind="idea"]').click();
    await page.getByLabel(ru?"О чём видео?":"What is your video about?").fill(prompt);
    await button(ru?"Проверить":"Check").click();
    const select=page.getByRole("combobox",{name:ru?"Подключение и модель":"Connection and model"});
    const save=button(ru?"Сохранить видеосхему":"Save video workflow");
    const link=page.getByRole("link",{name:ru?"Открыть прежний тест в Studio":"Open earlier test in Studio"});
    const failure=page.getByText(ru?/^Сохранение не подтверждено/:/^Save not confirmed/);
    await select.selectOption(connection.capability_sha256);
    for (const expected of [0,1,2]) {
      await save.click();
      await expect(failure).toBeVisible();
      await expect(link).toHaveCount(0);
      expect(reads).toBe(expected);
      await select.selectOption(other.capability_sha256);
      await expect(failure).toHaveCount(0);
      await select.selectOption(connection.capability_sha256);
    }
    await save.click();
    await expect(link).toHaveAttribute("href",studio+"?view=muse"+(ru?"":"&server=1")+"&doc="+doc);
    await select.selectOption(other.capability_sha256);
    await expect(link).toHaveCount(0);
    expect(reads).toBe(3);
    expect(posts).toEqual([endpoint,endpoint,endpoint,endpoint]);
    expect(unexpected).toEqual([]);
  });
}

for (const [language, connection] of [["ru", muse], ["en", server]] as const) {
  test("Video workflow · follow an active job without resubmitting · " + language, async ({page, baseURL}) => {
    const {fixtures, account} = videoFixtures(language);
    const ru = language==="ru", flow_id = "flow", revision = 1;
    const run = "4".repeat(26), item = "5".repeat(26), edit = "6".repeat(26), master = "7".repeat(26);
    fixtures[endpoint+"/"+id] = {id, doc, sha256, flow_id, revision, connection_id:connection.id,
      account_id:account.id, prompt, connection, timezone, job_id:job,
      local_at:ru ? null : local, scheduled_at:ru ? null : "2099-12-30T14:58:00Z",
      graph:{flow_id, revision, nodes:[{kind:"idea", note:prompt}]}};
    const receipt = {id:doc, job_id:job, account_id:account.id, mode:"MOCK",
      server:connection.origin ? connection : undefined};
    const completed = {...receipt, state:"COMPLETED", phase:"READY", master:{id:master,sha256:"8".repeat(64)},
      review:{run_id:run,item_id:item,edit_version_id:edit}};
    let reads = 0, release!: () => void;
    const delayed = new Promise<void>(resolve => { release = resolve; });
    const unexpected: string[] = [];
    await page.setViewportSize({width:ru ? 320 : 1440,height:840});
    await page.clock.install({time:new Date("2099-12-30T14:53:00Z")});
    await page.addInitScript(lang=>localStorage.setItem("aicf.lang",lang),language);
    await page.route("**/*",async route=>{
      const req = route.request(), url = new URL(req.url()), path = url.pathname;
      if (url.origin===new URL(baseURL!).origin && req.method()==="GET") {
        if (!path.startsWith("/api/")) return route.continue();
        if (path===root+"/studio/muse/"+doc) {
          reads++;
          if (reads===1) return route.fulfill({json:{...receipt,state:"QUEUED",phase:"QUEUED"}});
          if (reads===2) {
            await delayed;
            return route.fulfill({json:{...receipt,state:"RUNNING",phase:"MASTER"}});
          }
          if (!ru && reads===3) return route.fulfill({status:503,json:{detail:"Unavailable"}});
          if (!ru && reads===4) return route.fulfill({json:{...completed,server:other}});
          return route.fulfill({json:completed});
        }
        if (path in fixtures) return route.fulfill({json:fixtures[path]});
      }
      unexpected.push(req.method()+" "+path);
      return route.abort();
    });
    await page.goto(target);
    const view = page.locator("main.video-workflows");
    const button = view.getByRole("button",{name:ru ? "Обновить статус" : "Refresh status"});
    const queued = view.getByText(ru ? "В очереди" : "Queued",{exact:true});
    const links = view.locator('a[href*="exportMaster="], a[download]');
    await expect(queued).toBeVisible();
    const automatic = view.getByText(ru ? "Статус обновляется автоматически" : "Status updates automatically");
    await expect(automatic).toBeVisible();
    await button.focus();
    if (ru) {
      await page.evaluate(()=>{
        Object.defineProperty(document,"visibilityState",{configurable:true,value:"hidden"});
        document.dispatchEvent(new Event("visibilitychange"));
      });
      await page.clock.fastForward(15000);
      expect(reads).toBe(1);
      await page.evaluate(()=>{
        Reflect.deleteProperty(document,"visibilityState");
        document.dispatchEvent(new Event("visibilitychange"));
      });
    } else {
      // A future job does not need the fast cadence of work already in progress.
      await page.clock.fastForward(15000);
      expect(reads).toBe(1);
    }
    try {
      await page.clock.fastForward(ru ? 4000 : 300000);
      await expect(button).toHaveAttribute("aria-busy","true");
      await expect(queued).toBeVisible();
      await page.keyboard.press("Enter");
      await page.clock.fastForward(7000);
      expect(reads).toBe(2);
      await expect(links).toHaveCount(0);
    } finally { release(); }
    await expect(view.locator('[title="RUNNING"]')).toBeVisible();
    await expect(button).toBeFocused();
    await page.clock.fastForward(4000);
    if (!ru) {
      for (const n of [3,4]) {
        await expect.poll(()=>reads).toBe(n);
        await expect(view.getByRole("alert")).toBeVisible();
        await expect(automatic).toHaveCount(0);
        await expect(button).toHaveAttribute("aria-busy","false");
        await expect(links).toHaveCount(0);
        await page.clock.fastForward(15000);
        expect(reads).toBe(n);
        await page.keyboard.press("Enter");
      }
    }
    await expect(view.locator('a[download]')).toHaveAttribute("href",root+"/content-items/"+item+"/approval-renders/"+master);
    await expect(view.locator('a[href*="exportMaster="]')).toHaveAttribute("href",
      "/a/gaming/review?run="+run+"&clip="+item+"&exportEdit="+edit+"&exportMaster="+master);
    await expect(automatic).toHaveCount(0);
    await expect(button).toBeFocused();
    await page.clock.fastForward(15000);
    expect(reads).toBe(ru ? 3 : 5);
    expect(unexpected).toEqual([]);
  });
}

// A receipt already on the wire can arrive after another tab has cancelled this exact job.
for (const scenario of ["visible lost reply","return","first receipt"]) test("Video workflow · cross-tab cancellation · "+scenario, async ({page,context})=>{
  const hidden=scenario==="return";
  const hold=scenario==="first receipt" ? 1 : 2;
  const {fixtures,account}=videoFixtures("en");
  const task={id:job,stage:"creative.studio.muse_mock",resource_class:"CPU",state:"QUEUED",account_id:account.id,
    attempts:0,max_attempts:4,result:null,last_error:null,created_at:"2026-12-01T12:00:00Z",updated_at:"2026-12-01T12:00:00Z"};
  fixtures[endpoint+"/"+id]={id,doc,sha256,flow_id:"flow",revision:1,connection_id:muse.id,
    account_id:account.id,prompt,connection:muse,timezone,job_id:job,local_at:local,scheduled_at:"2099-12-30T14:58:00Z",
    graph:{flow_id:"flow",revision:1,nodes:[{kind:"idea",note:prompt}]}};
  const queue=await context.newPage();
  const cancel="/api/queue/jobs/"+job+"/cancel";
  const writes:string[]=[], reads:string[]=[];
  let release!:()=>void;
  const delayed=new Promise<void>(resolve=>{release=resolve;});
  await context.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await context.route("**/api/**",async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(req.method()!=="GET") {
      writes.push(req.method()+" "+path);
      if(path===cancel && req.method()==="POST"){
        task.state="CANCELLED";
        return scenario==="visible lost reply" ? route.abort("connectionreset") : route.fulfill({json:{cancelled:true,job:task.state}});
      }
      return route.abort();
    }
    if(path==="/api/queue/jobs") return route.fulfill({json:{jobs:[task],pipeline:[]}});
    if(path===root+"/studio/muse/"+doc){
      const state=task.state;
      reads.push(state);
      if(reads.length===hold) await delayed;
      return route.fulfill({json:{id:doc,job_id:job,account_id:account.id,mode:"MOCK",phase:"QUEUED",state}});
    }
    return route.fulfill(path in fixtures ? {json:fixtures[path]} : {status:404,json:{}});
  });
  const visibility=async (state:"visible"|"hidden")=>page.evaluate(s=>{
    Object.defineProperty(document,"visibilityState",{configurable:true,value:s});
    document.dispatchEvent(new Event("visibilitychange"));
  },state);
  await page.goto(target);
  const view=page.locator("main.video-workflows");
  const refresh=view.getByRole("button",{name:"Refresh status"});
  try {
    if(hold===2) {
      await expect(view.locator('[title="QUEUED"]')).toBeVisible();
      await refresh.press("Enter");
    }
    await expect.poll(()=>reads.length).toBe(hold);
    if(hidden) await visibility("hidden");
    await queue.goto("/queue?account=gaming&job="+job);
    await queue.getByRole("button",{name:"Cancel",exact:true}).press("Enter");
    await queue.getByRole("group",{name:"Cancel job?"}).getByRole("button",{name:"Cancel job"}).press("Enter");
    await expect(queue.getByRole("status").filter({hasText:"Job cancelled"})).toBeVisible();
    if(hidden) {
      expect(reads).toEqual(["QUEUED","QUEUED"]);
      await visibility("visible");
    }
    // A replacement GET must win even while the old response is still withheld.
    await expect(view.locator('[title="CANCELLED"]')).toBeVisible();
  } finally { release(); }
  await visibility("hidden");
  await visibility("visible");
  await expect(refresh).toHaveAttribute("aria-busy","false");
  await expect(view.locator('[title="CANCELLED"]')).toBeVisible();
  await expect(view.locator('a[href*="exportMaster="],a[download]')).toHaveCount(0);
  expect(reads).toEqual([...Array(hold).fill("QUEUED"),"CANCELLED"]);
  expect(writes).toEqual(["POST "+cancel]);
});

for (const language of ["ru", "en"]) {
  test("Video workflow · resume a pending schedule · "+language, async ({page})=>{
    const ru = language==="ru";
    const {fixtures, account, workflows} = videoFixtures(language);
    const summary = {id, doc, sha256, flow_id:"flow", revision:1, connection_id:muse.id, prompt};
    // Two saved workflows with the same input can refer to the same Studio document.
    const copy = {...summary,id:"e".repeat(36),sha256:"f".repeat(64),revision:2};
    const reopen = ru ? summary : copy;
    workflows.push(summary,copy);
    const path = endpoint+"/"+id;
    const saved = {...summary, account_id:account.id, connection:muse, timezone, job_id:null,
      scheduled_at:null, local_at:null, graph:{flow_id:"flow", revision:1, nodes:[{kind:"idea",note:prompt}]}};
    const scheduled = {...saved, job_id:job, local_at:local, scheduled_at:"2099-12-30T14:58:00Z"};
    const posts:unknown[] = [];
    let release!:()=>void, deliver!:()=>void, reads=0, accepted=false;
    const request = new Promise<void>(resolve=>{release=resolve;});
    const oldRead = new Promise<void>(resolve=>{deliver=resolve;});
    await page.addInitScript(lang=>localStorage.setItem("aicf.lang",lang),language);
    await page.route("**/api/**",async route=>{
      const req=route.request(), url=new URL(req.url()).pathname;
      if (req.method()==="POST" && url===path+"/run") {
        posts.push(req.postDataJSON());
        await request;
        accepted=true;
        fixtures[root+"/studio/muse/"+doc]={id:doc, account_id:account.id, job_id:job, mode:"MOCK", state:"QUEUED"};
        return ru ? route.fulfill({json:scheduled}) : route.abort("connectionreset");
      }
      if (req.method()!=="GET") return route.abort();
      if (url===path || url===endpoint+"/"+copy.id) {
        const row = url===path ? summary : copy;
        const json={...(accepted ? scheduled : saved),...row,graph:{...saved.graph,revision:row.revision}};
        if (++reads===2 && !ru) await oldRead;
        return route.fulfill({json});
      }
      return route.fulfill(url in fixtures ? {json:fixtures[url]} : {status:404,json:{}});
    });
    try {
      await page.goto(target);
      await page.getByLabel(ru ? "Назначить время" : "Schedule for later").check();
      await page.getByLabel(ru ? "Время запуска" : "Start time").fill(local);
      const consent=page.getByLabel(ru ? "Подтверждаю один запуск MOCK" : "I confirm one MOCK run");
      await consent.check();
      await page.getByRole("button",{name:ru ? "Запланировать" : "Schedule run",exact:true}).press("Enter");
      await expect.poll(()=>posts.length).toBe(1);
      await page.getByRole("link",{name:ru ? "Все видеосхемы" : "All video workflows"}).press("Enter");
      await page.getByRole("link",{name:(ru ? "Открыть версию" : "Open version")+" · "+reopen.sha256.slice(0,12)}).press("Enter");
      await expect(page).toHaveURL(studio+"?view=video&workflow="+reopen.id);
      await expect.poll(()=>reads).toBe(2);
      if (ru) {
        await expect(page.getByText(prompt,{exact:true})).toBeVisible();
        await expect(consent).toHaveCount(0);
        await expect(page.getByText(/Ждём подтверждения/)).toBeVisible();
      }
      const lost = !ru && page.waitForEvent("requestfailed",req=>req.url().endsWith(path+"/run"));
      release();
      if (lost) await lost;
      deliver();
      await expect(page.getByRole("link",{name:ru ? "Открыть задание" : "Open job"}))
        .toHaveAttribute("href","/queue?account=gaming&job="+job+"&museDoc="+doc);
      await expect(page.getByText(local.replace("T"," ")+" · "+timezone,{exact:false})).toBeVisible();
      await expect(consent).toHaveCount(0);
      expect(reads).toBe(3);
      expect(posts).toEqual([{sha256,confirmed:true,max_cost_micros:0,local_at:local,timezone}]);
    } finally { release(); deliver(); }
  });
}

for(const hidden of [false,true]) test("Video workflow · sibling tabs reread a launch and disarm the queue"+
    (hidden?" after return":""),async ({page,context})=>{
  const {fixtures,account}=videoFixtures("en");
  const path=endpoint+"/"+id, cancel="/api/queue/jobs/"+job+"/cancel";
  const opening=hidden?null:await context.newPage();
  let delayed=false, deliver!:()=>void;
  const emptyDetail=new Promise<void>(resolve=>{deliver=resolve;});
  const version={id,doc,sha256,flow_id:"flow",revision:1,connection_id:muse.id,prompt,account_id:account.id,
    connection:muse,timezone,graph:{flow_id:"flow",revision:1,nodes:[{kind:"idea",note:prompt}]}};
  const task={id:job,stage:"creative.studio.muse_mock",resource_class:"CPU",state:"QUEUED",account_id:account.id,
    attempts:0,max_attempts:4,result:null,last_error:null,created_at:"2026-12-01T12:00:00Z",updated_at:"2026-12-01T12:00:00Z"};
  const writes:string[]=[];
  let launched=false, hold=false, held=false;
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await context.addInitScript(()=>localStorage.setItem("aicf.lang","en"));
  await context.route("**/api/**",async route=>{
    const req=route.request(), url=new URL(req.url()).pathname;
    if(req.method()!=="GET"){
      writes.push(req.method()+" "+url);
      if(url===path+"/run")launched=true;
      else if(url===cancel)task.state="CANCELLED";
      else return route.abort();
      return route.abort("connectionreset");
    }
    if(url===path && !delayed && req.frame().page()===opening){
      delayed=true;
      await emptyDetail;
      return route.fulfill({json:{...version,job_id:null,local_at:null,scheduled_at:null}});
    }
    if(url===path)return route.fulfill({json:{...version,job_id:launched?job:null,local_at:launched?local:null,
      scheduled_at:launched?"2099-12-30T14:58:00Z":null}});
    if(url===root+"/studio/muse/"+doc)return route.fulfill({json:{id:doc,job_id:job,account_id:account.id,mode:"MOCK",phase:"QUEUED",state:task.state}});
    if(url==="/api/queue/jobs"){
      const snapshot={...task};
      if(hold && !held && req.frame().page()===page){held=true;await pending;}
      return route.fulfill({json:{jobs:[snapshot],pipeline:[]}});
    }
    return route.fulfill(url in fixtures?{json:fixtures[url]}:{status:404,json:{}});
  });
  const peer=await context.newPage();
  await page.goto(target);
  await expect(page.getByLabel("I confirm one MOCK run")).toBeVisible();
  if(opening){
    await opening.goto(target);
    await expect.poll(()=>delayed).toBe(true);
  }
  await peer.goto(target);
  await peer.getByLabel("Schedule for later").check();
  await peer.getByLabel("Start time").fill(local);
  await peer.getByLabel("I confirm one MOCK run").check();
  await peer.getByRole("button",{name:"Schedule run",exact:true}).press("Enter");
  await expect(page.getByLabel("I confirm one MOCK run")).toHaveCount(0);
  const jobLink=page.getByRole("link",{name:"Open job"});
  await expect(jobLink).toHaveAttribute("href","/queue?account=gaming&job="+job+"&museDoc="+doc);
  deliver();
  if(opening){
    await expect(opening.getByRole("link",{name:"Open job"})).toHaveAttribute("href","/queue?account=gaming&job="+job+"&museDoc="+doc);
    await opening.close();
  }
  await jobLink.click();
  await peer.goto("/queue?account=gaming&job="+job);
  const cancelButton=(p:typeof page)=>p.getByRole("button",{name:"Cancel",exact:true});
  await expect(cancelButton(page)).toBeEnabled();
  hold=true;
  try{
    await expect.poll(()=>held).toBe(true);
    await cancelButton(page).press("Enter");
    await expect(page.getByRole("group",{name:"Cancel job?"})).toBeVisible();
    if(hidden)await page.evaluate(()=>{
      Object.defineProperty(document,"visibilityState",{configurable:true,value:"hidden"});
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await cancelButton(peer).press("Enter");
    await peer.getByRole("group",{name:"Cancel job?"}).getByRole("button",{name:"Cancel job"}).press("Enter");
    if(hidden){
      await expect(page.getByRole("group",{name:"Cancel job?"})).toHaveCount(0);
      await page.evaluate(()=>{
        Reflect.deleteProperty(document,"visibilityState");
        document.dispatchEvent(new Event("visibilitychange"));
      });
    }
    await expect(page.locator('tbody > tr:has(button[aria-expanded]) [title="CANCELLED"]')).toBeVisible();
    await expect(page.getByRole("group",{name:"Cancel job?"})).toHaveCount(0);
  }finally{release();}
  expect(writes).toEqual(["POST "+path+"/run","POST "+cancel]);
});

for (const burst of [false, true]) test("Video workflow · launch during a repeated empty read" +
    (burst ? " bounds the checks" : " returns the queued job"), async ({page}) => {
  const {fixtures, account} = videoFixtures("en");
  const path = endpoint + "/" + id;
  const version = {id, doc, sha256, flow_id:"flow", revision:1, connection_id:muse.id, prompt, account_id:account.id,
    connection:muse, timezone, graph:{flow_id:"flow", revision:1, nodes:[{kind:"idea", note:prompt}]}};
  const writes:string[] = [];
  let reads = 0, launched = false;
  const gates = Array.from({length:burst ? 3 : 2}, () => {
    let release!: () => void;
    const wait = new Promise<void>(resolve => { release = resolve; });
    return {wait, release};
  });
  await page.addInitScript(() => localStorage.setItem("aicf.lang", "en"));
  await page.route("**/api/**", async route => {
    const req = route.request(), url = new URL(req.url()).pathname;
    if (req.method() !== "GET") {
      writes.push(req.method() + " " + url);
      return route.abort();
    }
    if (url === path) {
      const snapshot = {...version, job_id:launched ? job : null, local_at:launched ? local : null,
        scheduled_at:launched ? "2099-12-30T14:58:00Z" : null};
      await gates[reads++]?.wait;
      return route.fulfill({json:snapshot});
    }
    if (url === root + "/studio/muse/" + doc) return route.fulfill({json:{
      id:doc, job_id:job, account_id:account.id, mode:"MOCK", phase:"QUEUED", state:"QUEUED"}});
    return route.fulfill(url in fixtures ? {json:fixtures[url]} : {status:404,json:{}});
  });
  try {
    await page.goto(target);
    for (const [i, gate] of gates.entries()) {
      await expect.poll(() => reads).toBe(i + 1);
      // A different launch wakes the initial read. Our launch then races its confirmation.
      launched = !burst && i === 1;
      await page.evaluate(async ([accountId, documentId]) => {
        for (const key of [documentId, ""]) {
          const name = "kadrdeck:launch:" + JSON.stringify([accountId, key]);
          const sender = new BroadcastChannel(name), last = new BroadcastChannel(name);
          // Wait for delivery to this later listener before releasing the stale GET.
          await new Promise<void>(resolve => {
            last.onmessage = () => resolve();
            sender.postMessage("sibling-hint");
          });
          last.close();
          sender.close();
        }
      }, [account.id, i === 0 ? "f".repeat(36) : doc]);
      gate.release();
    }
    if (burst) {
      await expect(page.getByText("Could not verify the saved version.")).toBeVisible();
      await expect(page.getByLabel("I confirm one MOCK run")).toHaveCount(0);
      expect(reads).toBe(3);
      launched = true;
      await page.getByRole("button",{name:"Check status",exact:true}).click();
    }
    await expect(page.getByRole("link",{name:"Open job"})).toHaveAttribute("href",
      "/queue?account=gaming&job=" + job + "&museDoc=" + doc);
    await expect(page.getByLabel("I confirm one MOCK run")).toHaveCount(0);
    expect(reads).toBe(gates.length + 1);
    expect(writes).toEqual([]);
  } finally { for (const gate of gates) gate.release(); }
});
