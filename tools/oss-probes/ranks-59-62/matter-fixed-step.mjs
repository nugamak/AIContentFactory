import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import Matter from 'matter-js';

assert.equal(Matter.version, '0.20.0');
const {Engine, Bodies, Composite} = Matter;
const delta = 1000 / 60;

function replay(frames) {
  const engine = Engine.create({enableSleeping: true});
  const floor = Bodies.rectangle(0, 100, 400, 20, {isStatic: true});
  const overlay = Bodies.rectangle(0, 0, 20, 20, {restitution: 0.2});
  Composite.add(engine.world, [floor, overlay]);
  const keys = new Map();
  for (let frame = 0; frame <= frames; frame++) {
    if ([0, 30, 60, 120, 180].includes(frame)) {
      keys.set(frame, [overlay.position.x, overlay.position.y, overlay.angle, overlay.isSleeping]);
    }
    if (frame < frames) Engine.update(engine, delta);
  }
  return Object.fromEntries(keys);
}

const started = performance.now();
const sequential = replay(180);
assert.deepEqual(sequential, replay(180));
const seek = [120,30,60];
for (const frame of seek) assert.deepEqual(replay(frame)[frame],sequential[frame]);
assert.equal(sequential[180][3], true);
assert.ok(Math.abs(sequential[180][1] - 80) < 0.1);
console.log(JSON.stringify({os:process.platform,node:process.version,matter:Matter.version,
  buildSha256:createHash('sha256').update(readFileSync(new URL('./node_modules/matter-js/build/matter.js',import.meta.url))).digest('hex'),
  fixedDeltaMs:delta,sequential,backwardAndForwardByReplay:seek,
  elapsedMs:Number((performance.now()-started).toFixed(3)),renderStarted:false},null,2));
