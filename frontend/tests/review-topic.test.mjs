import assert from "node:assert/strict";
import test from "node:test";
import { topicMatches } from "../src/review/topicMatches.ts";

function clip(id, rank) {
  return { id, rank, label: "Not counted", item_version: 3, current_edit_version_id: null };
}
function edit(id, words) {
  return { item_id: id, item_version: 3, version: null,
    range: { first_word: 1, last_word: 3, start_us: 100, end_us: 400 },
    words: words.map((text, index) => ({ index, text, start_us: index * 100, end_us: (index + 1) * 100 })) };
}

test("distinct query words before native rank, stable ties, case and edge punctuation", () => {
  const clips = [clip("a", 1), clip("b", 2), clip("c", 3)];
  const edits = [edit("a", ["skip", "Robot", "ROBOT", "robot"]), edit("b", ["skip", "и", "«РОБОТ»", "Robot."]),
    edit("c", ["skip", "robotics", "«Робот»"])];
  assert.deepEqual(topicMatches("робот robot robot", clips, edits), { incomplete: false, hits: [
    { id: "b", version: 3, rank: 2, start: 200, words: ["робот", "robot"] },
    { id: "a", version: 3, rank: 1, start: 100, words: ["robot"] },
    { id: "c", version: 3, rank: 3, start: 200, words: ["робот"] },
  ] });
});

test("exclude label, adjacent context, partial words and untimed or out-of-range ASR", () => {
  const e = edit("a", ["robot", "robotics", "robot", "robot", "robot"]);
  e.words[2].end_us = e.words[2].start_us;
  e.words[3].end_us++;
  assert.deepEqual(topicMatches("robot counted", [clip("a", 1)], [e]), { incomplete: false, hits: [] });
});

test("incomplete or stale evidence is distinct from a checked miss", () => {
  const e = edit("a", ["ignore", "robot"]);
  for (const bad of [undefined, { ...e, item_id: "b" }, { ...e, item_version: 2 }, { ...e, version: { id: "old" } }]) {
    assert.deepEqual(topicMatches("robot", [clip("a", 1)], [bad]), { incomplete: true, hits: [] });
  }
});
