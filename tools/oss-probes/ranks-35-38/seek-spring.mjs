import assert from "node:assert/strict";
import { spring } from "motion";

const generator = spring({ keyframes: [0, 1], duration: 800, bounce: 0.15, velocity: 0 });
const at = ms => ({ ...generator.next(ms) });
const frames = [0, 3, 6, 12, 18, 24].map(frame => {
  const ms = (1000 * frame) / 30;
  const sample = at(ms);
  return { frame, ms, progress: Number(sample.value.toFixed(7)), done: sample.done };
});
assert.equal(frames[0].progress, 0);
assert.deepEqual(frames[frames.length - 1], { frame: 24, ms: 800, progress: 1, done: true });
const before = at(600);
at(100);
at(1000);
assert.deepEqual(at(600), before);
assert.notEqual(frames[3].progress, 0.5);
const samples = Array.from({ length: 25 }, (_, frame) => at((1000 * frame) / 30).value);
console.log(JSON.stringify({
  platform: process.platform, node: process.version, fps: 30, duration_ms: 800, frames,
  min_progress: Math.min(...samples), max_progress: Math.max(...samples),
  repeated_600_ms_matches_after_reverse_and_end: true,
}, null, 2));
