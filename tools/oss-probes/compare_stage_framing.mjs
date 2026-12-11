import assert from "node:assert/strict";
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";
import {PerspectiveCamera, Vector3} from "../pose-motion/node_modules/three/build/three.module.js";
import {horizontalFraming} from "../../frontend/src/creative/stageFraming.ts";

const source = process.argv[2];
assert.ok(source, "Pass the pinned upstream Scene rig.ts");
const {vfov, SENSOR_H} = await import(pathToFileURL(resolve(source)));
assert.equal(SENSOR_H, 20.25);

function referenceCamera(camera, target, aspect, verticalFov) {
  const result = new PerspectiveCamera(verticalFov, aspect, 0.001, 100);
  result.position.set(camera.x, 0, camera.z);
  result.lookAt(target.x, 0, target.z);
  result.updateMatrixWorld(true);
  return result;
}

function project(camera, point) {
  const position = new Vector3(point.x, 0, point.z);
  const depth = -position.clone().applyMatrix4(camera.matrixWorldInverse).z;
  if (depth <= 1e-9) return "behind";
  return Math.abs(position.project(camera).x) <= 1 + 1e-9 ? "inside" : "outside";
}

const placements = [
  [{x: 0, z: 3}, {x: 2, z: -2}],
  [{x: 2, z: 2}, {x: 2, z: -2}],
  [{x: 0, z: -4}, {x: 0, z: 4}],
  [{x: -4, z: -4}, {x: 4, z: 4}],
  [{x: 4, z: -4}, {x: -4, z: 4}],
  [{x: -3, z: 1}, {x: 4, z: 1}],
  [{x: 4, z: 4}, {x: -4, z: -4}],
];
const grid = Array.from({length: 81}, (_, index) => ({x: index % 9 - 4, z: Math.floor(index / 9) - 4}));
const lenses = [1, 24, 50, 85, 1000];
const cases = [
  {ratio: "16:9", aspect: 16 / 9, gateHeight: 20.25},
  {ratio: "9:16", aspect: 9 / 16, gateHeight: 24},
  {ratio: "1:1", aspect: 1, gateHeight: 24},
];
const results = [];

for (const {ratio, aspect, gateHeight} of cases) {
  let compared = 0;
  let sceneGateDisagreements = 0;
  for (const [camera, target] of placements) {
    for (const lens of lenses) {
      const framing = horizontalFraming(camera, target, ratio, lens);
      const sceneCamera = referenceCamera(camera, target, aspect, vfov(lens));
      const vertical = 2 * Math.atan(gateHeight / (2 * lens)) * 180 / Math.PI;
      const fittedCamera = referenceCamera(camera, target, aspect, vertical);
      for (const point of grid) {
        const status = framing.position(point);
        assert.equal(status, project(fittedCamera, point), JSON.stringify({ratio, lens, camera, target, point}));
        sceneGateDisagreements += Number(status !== project(sceneCamera, point));
        compared++;
      }
      for (const [side, point] of [[-1, framing.left], [1, framing.right]]) {
        const projected = new Vector3(point.x, 0, point.z).project(fittedCamera);
        assert.ok(Math.abs(projected.x - side) < 1e-9);
      }
    }
  }
  results.push({ratio, compared, sceneGateDisagreements, projectionEdgesChecked: placements.length * lenses.length * 2});
}

const camera = {x: 0, z: 4};
const farTarget = {x: 0, z: -4};
const wide = horizontalFraming(camera, farTarget, "16:9", 50);
assert.equal(wide.position(farTarget), "inside");
assert.equal(wide.position({x: 1.44, z: 0}), "inside");
assert.equal(wide.position({x: 1.44001, z: 0}), "outside");
assert.equal(wide.position(camera), "behind");
assert.ok(wide.left.z < farTarget.z && wide.right.z < farTarget.z);
assert.equal(horizontalFraming(camera, farTarget, "adaptive", 50), null);
assert.equal(horizontalFraming(camera, farTarget, "16:9", undefined), null);
assert.equal(horizontalFraming(camera, camera, "16:9", 50), null);
console.log(JSON.stringify({results, longShotDistanceMetres: 8}, null, 2));
