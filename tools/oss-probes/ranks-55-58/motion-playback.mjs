import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {PlaybackStatus} from './node_modules/@motion-canvas/core/lib/app/PlaybackStatus.js';

const fps = 30_000 / 1_001, clock = {fps, frame: 300, speed: 1.5};
const status = new PlaybackStatus(clock);
const start = 1.001, end = 2.002;
const cases = [0, start - 1e-8, start, start + 1e-8, end, end + 1e-8];
const thresholds = cases.map(seconds => status.secondsToFrames(seconds));
assert.deepEqual(thresholds, [0, 30, 30, 31, 60, 61]);
assert.equal(status.time, 10.01);
const after = status.deltaTime;
assert.ok(Math.abs(after - 0.05005) < 1e-12);
const started = performance.now();
const unstable = [];
for (let frame = 0; frame <= 18000; frame++) {
  const reentered = status.secondsToFrames(status.framesToSeconds(frame));
  if (reentered !== frame) unstable.push([frame, reentered]);
}
assert.ok(unstable.length > 0);
const implementation = readFileSync(new URL('./node_modules/@motion-canvas/core/lib/app/PlaybackStatus.js', import.meta.url));
const pkg = JSON.parse(readFileSync(new URL('./node_modules/@motion-canvas/core/package.json', import.meta.url)));
assert.equal(pkg.version, '3.17.2');
console.log(JSON.stringify({os:process.platform,node:process.version,package:pkg.version,
  sha256:createHash('sha256').update(implementation).digest('hex'),
  fps:'30000/1001',cases,thresholds,playbackTime:status.time,deltaAt1_5x:after,
  framesChecked:18001,roundTripDriftCount:unstable.length,firstDrifts:unstable.slice(0,8),
  durationMs:Number((performance.now()-started).toFixed(3)),playerStarted:false},null,2));
