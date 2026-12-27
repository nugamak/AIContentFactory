import assert from "node:assert/strict";
import { test } from "node:test";
import { follow, idleClock, length, pose } from "../../../src/guide/motion.mjs";

function series(showcase) {
  let seed = 101;
  const clock = idleClock(showcase, () => ((seed = (seed * 16807) % 2147483647) / 2147483647));
  let last = "", t = 0;
  const times = { spin: 0, wave: 0, look: 0, wink: 0 };
  for (let i = 0; i < 500; i++) {
    assert.ok(clock.next - t >= 3 && clock.next - t <= 7);
    t = clock.next;
    assert.equal(clock.choose(t - .01), undefined);
    const action = clock.choose(t);
    if (action === "blink" || action === "double") continue;
    assert.notEqual(action, last);
    assert.ok(t - times[action] >= { spin: 120, wave: 50, look: 16, wink: 20 }[action]);
    times[action] = t;
    last = action;
  }
  return times;
}
test("a fresh quiet period has no overdue gestures and respects per-gesture cooldowns", () => {
  assert.equal(series(false).spin, 0);
  assert.ok(Object.values(series(true)).every(t => t > 0));
  assert.deepEqual(series(true), series(true));
});

test("wink has one shutter, greeting has two complete wrist swings", () => {
  const wink = pose("wink", .49);
  assert.ok(wink.left < .1 && wink.right === 1);
  const swings = Array.from({length: 80}, (_, i) => pose("wave", i / 30).wrist)
    .filter(x => Math.abs(x) > .3).map(Math.sign);
  assert.ok(swings.filter((x,i) => x !== swings[i-1]).length >= 4);
});

test("one-shots release the controls and a turn can yield to another action", () => {
  for (const [clip, end] of Object.entries(length)) {
    const final = pose(clip, end);
    assert.ok(Math.abs(final.turn - (clip === "spin" ? 2 * Math.PI : 0)) < .001);
    for (const key of ["x","y","tilt","lift","wave","wrist","point","press","nod","left","right"])
      assert.equal(Math.abs(final[key]), pose("track", 0)[key], clip + " / " + key);
  }
  const behind = pose("spin", 1.7).turn;
  const first = follow(behind, 0, .033, 9);
  assert.ok(Math.abs(first - behind) < 1);
  assert.ok(Math.abs(Math.cos(follow(first, 0, .7, 9)) - 1) < .001);
});
