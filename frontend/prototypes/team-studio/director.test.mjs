import test from "node:test";
import assert from "node:assert/strict";
import { example, isDirection, project, storyboard, suggest, visual } from "./director.ts";
import { template, readShelf, safeCopy, txt } from "./graph.ts";
import { preview, versioned } from "./assistant.ts";
const t = (ru) => ru;
const a = { id: "account-A", name: "Gaming", slug: "gaming", language: "ru" };
const doc = template("team", t);
const draft = () => storyboard(example("ru"));
const pointer = { id: crypto.randomUUID(), version: 2 };
const request = (direction) => ({
  account: a.id,
  uid: doc.draft.uid,
  stamp: doc.draft.stamp,
  count: 0,
  change: { direction, recipe: "story", brief: direction.brief.idea },
});
const inspect = (p) => preview(p, doc, a, [a], t);

for (const locale of ["ru", "en"]) {
  test(locale + " projects three linked five-second scenes, with stable IDs", () => {
    const p = storyboard(example(locale)),
      plan = project(p, pointer);
    assert.equal(plan.profile, "structured_previs");
    assert.equal(plan.language, locale);
    assert.equal(plan.workflow, null);
    assert.deepEqual(
      plan.shots.map((s) => s.duration),
      [5, 5, 5],
    );
    assert.deepEqual(
      plan.shots.map((s) => s.director.continues_scene),
      [false, true, true],
    );
    assert.deepEqual(
      plan.shots.map((s) => s.scene_id),
      p.shots.map((x) => x.id),
    );
    assert.equal(plan.shots[2].start_pose, plan.shots[1].end_state);
    assert.deepEqual(project(p, pointer), plan);
  });
}

test("source, spoken text, visual instructions and phonetics remain distinct", () => {
  const p = draft(),
    original = p.brief.source,
    before = visual(p, 2);
  p.shots[2].dialogue = "Я нашла её!";
  p.shots[2].pronunciation = "ONLY_TTS";
  p.shots[2].sound = "ONLY_SOUND";
  const projection = project(p, pointer);
  assert.equal(p.brief.source, original);
  assert.equal(projection.shots[2].dialogue, "Я нашла её!");
  assert.equal(visual(p, 2), before);
  assert(!JSON.stringify(projection).includes("ONLY_"));
  const proposed = inspect(request(p));
  assert.equal(txt(proposed.next).split("\n").length, 4);
  assert(!txt(proposed.next).includes("ONLY_"));
  assert(!txt(proposed.next).includes("Я нашла её!"));
});
test("changes propagate across the transition, never across other dialogue", () => {
  const p = draft(),
    base = project(p, pointer);
  p.shots[1].end = "Справа видна деталь";
  const updated = project(p, pointer);
  assert.equal(updated.shots[2].start_pose, p.shots[1].end);
  assert.equal(updated.shots[2].dialogue, base.shots[2].dialogue);
  assert.deepEqual(updated.shots[0], base.shots[0]);
});
test("unknown brief stays a scaffold until the author supplies specifics", () => {
  const brief = { ...example("ru"), idea: "Как рисовать пастелью", source: "Исходник без разбивки" };
  const proposed = storyboard(brief);
  assert.equal(suggest(brief.idea), "show");
  assert.equal(proposed.brief.source, brief.source);
  assert.equal(proposed.shots[0].dialogue, "");
  assert.equal(proposed.actor, "");
  assert(!isDirection(proposed));
  assert.throws(() => inspect(request(proposed)));
});
test("reject malformed links, scope expansion, invalid counts and extra fields", () => {
  for (const bad of [
    (p) => p.shots.pop(),
    (p) => (p.shots[1].scene = "На улице"),
    (p) => (p.shots[1].dialogue = "слово ".repeat(13)),
    (p) => (p.shots[1].id = p.shots[0].id),
    (p) => (p.shots[0].camera = "custom"),
    (p) => (p.shots[1].action = ""),
    (p) => (p.shots[0].duration = 12),
    (p) => (p.publish = true),
    (p) => (p.brief.source = "https://invalid"),
    (p) => (p.brief.permissions = ["paid"]),
    (p) => (p.anchor = ""),
    (p) => (p.brief.goal = "x".repeat(101)),
  ]) {
    const p = draft();
    bad(p);
    assert(!isDirection(p));
    assert.throws(() => inspect(request(p)));
  }
  for (const pointer of [
    { id: "", version: 1 },
    { id: crypto.randomUUID(), version: 0 },
  ])
    assert.throws(() => project(draft(), pointer));
});
test("planning never edits the current version and stale targets are rejected", () => {
  const p = request(draft()),
    old = structuredClone(doc),
    res = inspect(p);
  assert(res.missing.includes("rights"));
  assert.deepEqual(doc, old);
  assert.throws(() => inspect({ ...p, account: "another" }));
  assert.throws(() => inspect({ ...p, stamp: 0 }));
  for (const change of [
    { recipe: "product" },
    { cadence: "daily" },
    { language: "ru" },
    { tools: { video: 1 } },
    { brief: "changed" },
  ])
    assert.throws(() => inspect({ ...p, change: { ...p.change, ...change } }));
});
test("save and undo preserve authorship, copy strips the whole plan", () => {
  const result = inspect(request(draft())),
    saved = versioned(doc, result.next);
  assert.deepEqual(saved.versions[0].draft, doc.draft);
  const shelf = JSON.stringify({ current: saved.draft.uid, items: [saved] });
  const restored = readShelf(shelf, t).items[0].draft;
  assert.deepEqual(restored.direction, result.next.direction);
  const clean = safeCopy(restored, t);
  assert.equal(clean.draft.direction, undefined);
  assert.equal(clean.draft.brief, "");
  assert.deepEqual(clean.draft.nodes, {});
  assert.deepEqual(clean.versions, []);
  assert(!JSON.stringify(clean).includes("Мира"));
  assert.deepEqual(clean.draft.edges, restored.edges);
});
