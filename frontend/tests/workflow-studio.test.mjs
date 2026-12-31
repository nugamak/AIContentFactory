import { test } from "node:test";
import assert from "node:assert/strict";
import {
  copyFlow,
  create,
  keyFor,
  link,
  localEpisode,
  mayConnect,
  parseShelf,
  projectStory,
  restore,
  snapshot,
  step,
  types,
  validate,
  videoGraph,
  without,
  words,
} from "../src/workflow/graph.ts";

const t = words("en");
test("recover partial work, reject dangling references or damaged versions", () => {
  const flow = snapshot(create("story", t));
  flow.graph.edges.pop();
  const data = () => JSON.stringify({ items: [flow] });
  assert.equal(parseShelf(data()).items.length, 1);
  flow.versions[0].graph.edges[0].target = "missing";
  assert.throws(() => parseShelf(data()));
  flow.versions = [];
  flow.graph.nodes[0].position.x = { private: "file-id" };
  assert.throws(() => parseShelf(data()));
});
for (const preset of types)
  test(preset + " has one path to human review", () => {
    const { graph: g } = create(preset, t);
    g.nodes[0].note = "An idea";
    assert.deepEqual(validate(g, t), []);
    assert.equal(g.nodes.at(-1).kind, "review");
    assert.ok(validate(without(g, g.nodes[1].id), t).length);
  });
test("validate the Agent handoff against the topic and three actions limit", () => {
  const { graph: g } = create("story", t);
  for (const text of ["x".repeat(101), "a\nb\nc\nd\ne"]) {
    g.nodes[0].note = text;
    assert.equal(validate(g, t).length, 1);
  }
  g.nodes[0].note = "a\nb\nc\nd";
  assert.deepEqual(validate(g, t), []);
});
test("the checked graph decides the brief limit without rewriting the draft", () => {
  const video = videoGraph(t).graph;
  video.nodes[0].note = "x".repeat(240);
  assert.deepEqual(validate(video, t, true), []);
  video.nodes[0].note += "!";
  assert.match(validate(video, t, true)[0], /240/);
  assert.equal(video.nodes[0].note.length, 241);
  const episode = localEpisode(t).graph;
  episode.nodes[0].note = "Я".repeat(100);
  assert.deepEqual(validate(episode, t, true), []);
  episode.nodes[0].note = "Тема\nДействие";
  assert.match(validate(episode, t, true)[0], /Russian topic/);
  assert.deepEqual(validate(episode, t), []); // Offline Agent still accepts actions.
  episode.nodes.find(n => n.kind === "script").setting = "0";
  assert.deepEqual(validate(episode, t, true), []);
});
test("reject self, missing, occupied, incompatible and duplicate ports", () => {
  const { graph: g } = create("story", t);
  const [a, b, c] = g.nodes.map((n) => n.id);
  const base = { ...g, edges: [] };
  const again = step("script", { x: 1, y: 2 });
  const valid = link(base, a, b);
  for (const [x, y] of [
    [a, a],
    [a, c],
    [c, a],
    [a, "oops"],
    [a, b],
    [a, again.id],
  ]) {
    assert.equal(mayConnect({ ...valid, nodes: [...g.nodes, again] }, x, y), false);
  }
  assert.equal(valid.edges.length, 1);
  assert.equal(link(valid, a, b), valid);
  assert.ok(validate({ ...valid, edges: [...valid.edges, { source: c, target: a }] }, t).length);
});
test("cross-account copy reconstructs a new allowlisted graph", () => {
  const original = create("story", t);
  original.name = "private";
  original.graph.nodes[0].note = "private";
  original.graph.nodes[1].setting = "private";
  original.graph.nodes[1].position.extra = "private";
  original.graph.nodes[4].media = { rights: "private", artifact: "private" };
  original.graph.nodes[6].decision = "private";
  original.graph.edges[1].secret = "private";
  original.graph.group = original.graph.nodes.slice(1, 3).map((n) => n.id);
  const flow = snapshot(original, ["private"]);
  const copy = copyFlow(flow, false, t);
  assert.equal(JSON.stringify(copy).includes("private"), false);
  assert.notEqual(copy.id, flow.id);
  assert.equal(copy.versions.length, 0);
  assert.equal(copy.graph.group.length, 2);
  assert.equal(copy.graph.edges.length, 6);
  assert.ok(copy.graph.nodes.every((n) => !flow.graph.nodes.some((m) => m.id === n.id)));
  assert.deepEqual(validate(copy.graph, t), ["Enter a brief"]);
  assert.equal(copyFlow(flow, true, t).graph.nodes[0].note, "private");
  assert.notEqual(keyFor("a"), keyFor("b"));
});
test("restoring a version retains the newer draft as a separate checkpoint", () => {
  const flow = snapshot(create("story", t));
  flow.graph.nodes[0].note = "current";
  const result = restore(flow, flow.versions[0]);
  assert.equal(result.versions[1].graph.nodes[0].note, "current");
  assert.equal(result.graph.nodes[0].note, "");
  result.graph.nodes[0].note = "edit";
  assert.equal(result.versions[0].graph.nodes[0].note, "");
});

test("project one checked story by edges and reject unsupported edits without leaking notes", () => {
  const flow = create("story",t);
  const g = flow.graph;
  g.nodes[0].note = "Forest\nBalloon";
  g.nodes.reverse();
  const valid = { steps: ["idea","script","frames","video","voice","edit","review"], topics: ["Forest","Balloon"] };
  assert.deepEqual(projectStory(g,t),valid);
  assert.equal(projectStory(copyFlow(flow,false,t).graph,t),null);
  assert.equal(projectStory({...g,edges:g.edges.slice(1)},t),null);
  assert.equal(projectStory(create("render",t).graph,t),null);
  g.nodes[1].note = "not a command";
  assert.equal(projectStory(g,t),null);
  g.nodes[1].note = "";
  g.nodes[1].setting = "1";
  assert.equal(projectStory(g,t),null);
  g.nodes[1].setting = "";
  g.nodes.at(-1).note = "Forest\nForest";
  assert.equal(projectStory(g,t),null);
});
