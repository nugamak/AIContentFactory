import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { layerTimeline, transfer } from './motion.mjs';

const json = path => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const poses = json('../../docs/oss/OWNED_POSE_REFERENCE_RESULTS.json').authoring;
const rig = json('./demo-rig.json');
const distance = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1]);

test('layer changes start on the first frame at or after their authored key', () => {
  const track = json('./fixtures/beacon-depth.json');
  for (const [count, expected] of [[120,[0,34,68]], [360,[0,103,206]]]) {
    const spans = layerTimeline(track, track.sequence, count);
    assert.deepEqual(spans.map(span => span.frame), expected);
    assert.deepEqual(spans.map(span => span.order), track.changes.map(change => change.order));
  }
  assert.throws(() => layerTimeline(track, track.sequence.toReversed(), 120), /same pose sequence/);
  for (const changes of [[], [track.changes[1]], [...track.changes, track.changes[1]],
    [...track.changes, {key: 8, order: track.changes[0].order}], [{key: 0, order: ['left','right','left']}]]) {
    assert.throws(() => layerTimeline({...track, changes}, track.sequence, 120), /Layer|order/);
  }
});

test('preserves target shoulders and bone lengths while transferring source directions', () => {
  const frames = transfer(poses, ['rest','wave'], rig, 5);
  assert.equal(frames.length,120);
  for (const [index, arms] of frames.entries()) {
    for (const [side, [shoulder, elbow, hand]] of arms.entries()) {
      assert.deepEqual(shoulder, rig.arms[side].shoulder);
      assert.ok(Math.abs(distance(shoulder, elbow) - rig.arms[side].upper) < 0.000002);
      assert.ok(Math.abs(distance(elbow, hand) - rig.arms[side].lower) < 0.000002);
      if (index) assert.ok(distance(hand, frames[index-1][side][2]) < 4);
    }
    assert.deepEqual(arms[1], frames[0][1]);
  }
  for (const [frame, name] of [[frames[0],'rest'], [frames.at(-1),'wave']]) {
    for (const [side, source] of poses.shoulder_elbow_hand[name].entries()) {
      for (let bone = 0; bone < 2; ++bone) {
        const from = source[bone], to = source[bone+1];
        const start = frame[side][bone], end = frame[side][bone+1];
        const length = bone ? rig.arms[side].lower : rig.arms[side].upper;
        const expected = from.map((v, axis) => start[axis] + (to[axis]-v)*length/distance(from,to));
        assert.ok(distance(expected,end) < 0.000002);
      }
    }
  }
  assert.ok(distance(frames[0][0][2],frames.at(-1)[0][2]) > 120);
});

test('round trip lands back on the authored start and repeats deterministically at 15 seconds', () => {
  const keys = ['rest','wave','present','rest'];
  const frames = transfer(poses, keys, rig, 15);
  assert.equal(frames.length,360);
  assert.deepEqual(frames[0], frames.at(-1));
  assert.deepEqual(transfer(poses, keys, rig, 15), frames);
});

test('rejects missing poses, degenerate bones and invalid target geometry', () => {
  assert.throws(() => transfer(poses, ['rest','unknown'], rig, 5), /Unknown source pose/);
  const bad = structuredClone(poses);
  bad.shoulder_elbow_hand.rest[0][1] = bad.shoulder_elbow_hand.rest[0][0];
  assert.throws(() => transfer(bad, ['rest','wave'], rig, 5), /Zero-length/);
  assert.throws(() => transfer(poses, ['rest','wave'], {...rig, canvas:[321,320]}, 5), /Canvas/);
  assert.throws(() => transfer(poses, ['rest','wave'], {...rig, arms:[]}, 5), /Target rig/);
});
