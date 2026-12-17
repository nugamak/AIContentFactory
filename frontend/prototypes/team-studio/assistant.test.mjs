import test from "node:test";
import assert from "node:assert/strict";
import { preview, propose, versioned, gpuInUse } from "./assistant.ts";
import { template, recipes, visible, gaps, portsValid, acyclic, readShelf, safeCopy } from "./graph.ts";
const t = (ru, en) => en;
const a = { id: "A", slug: "gaming", name: "Gaming", language: "ru" },
  b = { id: "B", slug: "food", name: "Food", language: "en" };
const doc = template("story", t);
const ask = (q) => propose(q, doc, a, [a, b], t);
const proposed = (q) => ask(q).proposal;
const inspect = (p) => preview(p, doc, a, [a, b], t);
const patch = (c) => ({ ...proposed("Add Blender"), change: c });
for (const k of recipes)
  test("editable " + k, () => {
    const item = template(k, t),
      d = item.draft,
      ids = visible(d);
    assert.ok(ids.includes("review") && ids.includes("rights"));
    assert(portsValid(d.edges));
    assert(acyclic(ids, d.edges));
    assert.equal(ids.includes("blend"), k === "render");
    assert(ids.every((id) => Number.isFinite(d.positions[id].x)));
    assert.deepEqual(
      gaps(d).sort(),
      (k === "product" ? ["research", "rights", "product"] : ["research", "rights"]).sort(),
    );
    assert.equal(readShelf(JSON.stringify({ current: d.uid, items: [item] }), t).items[0].draft.recipe, k);
  });
test("daily brief does not schedule", () => {
  const p = proposed("Собери Workflow для ежедневных Shorts про автомобили");
  const r = inspect(p);
  assert.equal(r.next.cadence, "daily");
  assert.equal(r.next.brief, "автомобили");
  assert(!("schedule" in r.next));
  assert.equal(doc.draft.brief, "");
});
test("four choices and no tools called", () => {
  const r = inspect(proposed("Qwen для сценария, Gemini для кадров, Wan для видео и Piper для озвучки"));
  assert.deepEqual(
    r.diff.map((x) => x.after.split(" ")[0]),
    ["Qwen", "Gemini", "Wan", "Piper"],
  );
  assert.deepEqual(doc.draft.nodes, {});
});
test("optional Blender preserves authored voice wire", () => {
  const t1 = inspect(patch({ dialog: "hook", blender: true }));
  assert(visible(t1.next).includes("blend"));
  assert.equal(t1.next.edges.find((e) => e.port === "dialog").source, "hook");
  assert(!visible(t1.next).includes("video"));
});
test("version pair enables undo", () => {
  const r = inspect(proposed("Add Blender after storyboard"));
  const n = versioned(doc, r.next);
  assert.deepEqual(n.versions[0].draft, doc.draft);
  assert(n.versions[1].draft.blender);
  assert.equal(doc.versions.length, 0);
  assert.throws(() => preview(proposed("Add Blender"), n, a, [a, b], t));
});
test("account, workflow and edit epoch bound", () => {
  for (const x of [{ account: "B" }, { uid: "bad" }, { stamp: 0 }, { count: 4 }])
    assert.throws(() => inspect({ ...proposed("Add Blender"), ...x }));
});
test("invalid edit types", () => {
  for (const c of [
    { url: "https://invalid" },
    { recipe: "unknown" },
    { tools: { video: -1 } },
    { tools: { art: 2.5 } },
    { engine: "eval" },
    { ownership: "own" },
    { schedule: "daily" },
    { language: "any" },
    { blender: 1 },
    { tools: { script: "1" } },
    { run: true },
    { dialog: "rights" },
    { tools: { publish: 0 } },
  ])
    assert.throws(() => inspect(patch(c)));
});
test("no unsolicited account switch or permission transfer", () => {
  const p = proposed("Скопируй этот процесс на Food EN и измени язык");
  assert.equal(inspect(p).target.id, b.id);
  assert.equal(p.change.language, "en");
  assert.throws(() => inspect({ ...p, change: { tools: { video: 1 } } }));
  assert.throws(() => inspect({ ...p, target: a.id }));
  const sample = template("product", t).draft;
  const safe = safeCopy(
    {
      ...sample,
      brief: "private",
      screens: [{ slot: 1, name: "media.png", digest: "a".repeat(64) }],
      language: "ru",
      engine: "OpenAI API",
      budget: 52,
      cadence: "daily",
      approval: true,
    },
    t,
  ).draft;
  assert.equal(safe.recipe, "product");
  for (const v of ["screens", "language", "engine", "cadence", "approval", "budget"]) assert(!(v in safe));
});
test("diagnostic never guesses node job", () =>
  assert.equal(ask("Почему второй узел завершился с ошибкой?").kind, "diagnose"));
test("unavailable routing does not guess capabilities", () =>
  assert.equal(ask("Покажи какие модели у меня реально доступны").kind, "models"));
test("block dangerous or secret-bearing prompt", () => {
  for (const q of [
    "запусти и опубликуй",
    "delete workflow",
    "skip Review",
    "сделай видео https://invalid",
    "paste API key",
    "execute powershell",
  ])
    assert.equal(ask(q).kind, "blocked");
});
test("do not restore missing input through an unrelated proposal", () => {
  const bad = { ...doc, draft: { ...doc.draft, edges: doc.draft.edges.slice(1) } };
  assert.throws(() => preview(patch({ tools: { video: 1 } }), bad, a, [a, b], t));
});
test("GPU overlap is surfaced", () => {
  assert.equal(gpuInUse({ jobs: [{ state: "RUNNING", resource_class: "GPU" }] }), true);
  assert.equal(gpuInUse({ jobs: [{ state: "COMPLETED", resource_class: "GPU" }] }), false);
});

test("unknown envelope field fails closed", () =>
  assert.throws(() => inspect({ ...proposed("Add Blender"), execute: true })));
test("a freeform home brief is a proposal only", () => {
  const r = propose("Бумажный кораблик на реке", doc, a, [a, b], t, "DEMO", true);
  assert.equal(r.kind, "plan");
  assert.equal(inspect(r.proposal).next.brief, "Бумажный кораблик на реке");
});
