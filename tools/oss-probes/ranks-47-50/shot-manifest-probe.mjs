import assert from "node:assert/strict";
import { manifestKey, groupUnits } from "./manifest.ts";

function Unit() {}
const original = {
  name: "Synthetic advert", fps: 30, width: 640, height: 360, total: 60,
  shots: [
    { id: "opening", cardId: "product", from: 0, duration: 30, component: Unit, props: { caption: "fixture" } },
    { id: "ending", cardId: "product", from: 30, duration: 30, component: Unit },
  ],
  sfx: [{ src: "fixture.wav", from: 4, duration: 3, volume: 1 }],
};
const changed = { ...original, shots: [
  { ...original.shots[0], duration: 29 },
  { ...original.shots[1], from: 29, duration: 31 },
] };
const baseline = manifestKey(original), afterEdit = manifestKey(changed);
assert.notEqual(baseline, afterEdit);
assert.equal(manifestKey({ ...original, revision: "fixed" }), manifestKey({ ...changed, revision: "fixed" }));
const groupIds = original.shots.map(shot => groupUnits(original).get(shot));
assert.equal(groupIds[0], groupIds[1]);
assert.ok(groupIds[0]);
console.log(JSON.stringify({ platform: process.platform, node: process.version, baseline, afterEdit,
  fixed_revision_masks_timing_edit: true, shared_card_group: groupIds[0], media_rendered: false }, null, 2));
