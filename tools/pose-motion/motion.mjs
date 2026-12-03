import { Bone, Quaternion, Skeleton, Vector3 } from 'three';
import { retarget } from 'three/addons/utils/SkeletonUtils.js';

const axis = new Vector3(0, 0, 1);
export const fps = 24;
const point = p => Array.isArray(p) && p.length === 2 &&
  p.every(n => Number.isFinite(n) && Math.abs(n) <= 1_000_000);
const length = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);
const angle = (a, b) => Math.atan2(b[1] - a[1], b[0] - a[0]);

export function layerTimeline(track, sequence, frameCount) {
  if (!Array.isArray(track?.sequence) || track.sequence.length !== sequence.length ||
      !sequence.every((pose, i) => pose === track.sequence[i])) {
    throw Error('Layer track must name the same pose sequence as the motion');
  }
  if (!Array.isArray(track.changes) || track.changes[0]?.key !== 0) {
    throw Error('Layer track must start at key 0');
  }
  let previous = -1;
  return track.changes.map(change => {
    const { key, order } = change ?? {};
    if (!Number.isInteger(key) || key <= previous || key >= sequence.length) {
      throw Error('Layer keys must increase within the pose sequence');
    }
    if (!Array.isArray(order) || order.length !== 3 ||
        !['left', 'torso', 'right'].every(part => order.includes(part))) {
      throw Error('Specify left, torso and right once each in back-to-front order');
    }
    previous = key;
    return { frame: Math.ceil(key * (frameCount - 1) / (sequence.length - 1)), order };
  });
}

function bone(parent, name, x, y) {
  const b = new Bone();
  b.name = name;
  b.position.set(x, y, 0);
  parent?.add(b);
  return b;
}

function makeSkeleton(prefix, arms) {
  const root = bone(null, prefix + 'Root', 0, 0);
  const chains = arms.map(({ shoulder, upper, lower }, side) => {
    const upperArm = bone(root, prefix + 'Upper' + side, ...shoulder);
    const forearm = bone(upperArm, prefix + 'Lower' + side, upper, 0);
    const hand = bone(forearm, prefix + 'Hand' + side, lower, 0);
    return [upperArm, forearm, hand];
  });
  root.updateMatrixWorld(true);
  return { root, chains, skeleton: new Skeleton([root, ...chains.flat()]) };
}

function poseRotations(arms) {
  if (!Array.isArray(arms) || arms.length !== 2) throw Error('Each pose must have two arms');
  return arms.map(chain => {
    if (!Array.isArray(chain) || chain.length !== 3 || !chain.every(point)) {
      throw Error('Each arm needs three finite XY landmarks');
    }
    const [s, e, h] = chain;
    if (length(s, e) < 0.001 || length(e, h) < 0.001) throw Error('Zero-length source bone');
    const upper = angle(s, e);
    return [upper, angle(e, h) - upper].map(a => new Quaternion().setFromAxisAngle(axis, a));
  });
}

export function transfer(poses, sequence, rig, seconds) {
  if (![5, 15].includes(seconds)) throw Error('Choose a 5 or 15 second clip');
  if (!Array.isArray(sequence) || sequence.length < 2 || sequence.length > seconds * fps) {
    throw Error('Choose between two key poses and one key pose per frame');
  }
  const poseTable = (poses.authoring ?? poses).shoulder_elbow_hand;
  const keyframes = sequence.map(name => {
    if (!poseTable || !Object.hasOwn(poseTable, name)) throw Error('Unknown source pose: ' + name);
    return poseRotations(poseTable[name]);
  });
  if (!Array.isArray(rig.canvas) || rig.canvas.length !== 2 ||
      !rig.canvas.every(n => Number.isInteger(n) && n >= 64 && n <= 2048 && n % 2 === 0)) {
    throw Error('Canvas dimensions must be even integers from 64 to 2048');
  }
  if (!Array.isArray(rig.arms) || rig.arms.length !== 2 ||
      !rig.arms.every(a => point(a?.shoulder) && [a.upper, a.lower].every(n => Number.isFinite(n) && n > 0 && n <= 2048))) {
    throw Error('Target rig needs two shoulder anchors and positive upper/lower arm lengths');
  }
  const source = makeSkeleton('source', poseTable[sequence[0]].map(([shoulder, elbow, hand]) =>
    ({ shoulder, upper: length(shoulder, elbow), lower: length(elbow, hand) })));
  const target = makeSkeleton('target', rig.arms);
  const names = Object.fromEntries(target.skeleton.bones.map((b, i) => [b.name, source.skeleton.bones[i].name]));
  const options = { names, hip: source.root.name, preserveBonePositions: true };
  const count = seconds * fps;
  const frames = [];
  for (let i = 0; i < count; ++i) {
    const t = i * (keyframes.length - 1) / (count - 1);
    const k = Math.min(Math.floor(t), keyframes.length - 2);
    const fraction = t - k;
    for (const [side, chain] of source.chains.entries()) {
      for (let joint = 0; joint < 2; ++joint) {
        chain[joint].quaternion.slerpQuaternions(keyframes[k][side][joint], keyframes[k + 1][side][joint], fraction);
      }
    }
    source.root.updateMatrixWorld(true);
    retarget(target.skeleton, source.skeleton, options);
    // SkeletonUtils restores local offsets after its matrix pass for a bare Skeleton.
    target.root.updateMatrixWorld(true);
    frames.push(target.chains.map(chain => chain.map(b => {
      const { x, y } = b.getWorldPosition(new Vector3());
      // Canonical pixel precision avoids exposing platform math-library roundoff.
      return [Number(x.toFixed(6)), Number(y.toFixed(6))];
    })));
  }
  return frames;
}
