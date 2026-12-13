import {readFile} from "node:fs/promises";
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";

const [core, fixture] = process.argv.slice(2);
if (!core || !fixture) throw new Error("Usage: node three_camera_coverage.mjs THREE_CORE_MJS OPTICS_JSON");
const {PerspectiveCamera, Vector2, Vector3, REVISION} = await import(pathToFileURL(resolve(core)).href);
const cases = JSON.parse(await readFile(fixture, "utf8"));
let maximumGateError = 0;
let maximumAngleError = 0;
const measurements = [];
for (const {ratio, focal, gate, angles} of cases) {
  const [width, height] = ratio.split(":").map(Number);
  const camera = new PerspectiveCamera(2 * Math.atan(gate[1] / (2 * focal)) * 180 / Math.PI, width / height);
  const min = new Vector2();
  const max = new Vector2();
  camera.getViewBounds(focal, min, max);
  maximumGateError = Math.max(maximumGateError, Math.abs((max.x - min.x) - gate[0]), Math.abs((max.y - min.y) - gate[1]));
  maximumAngleError = Math.max(maximumAngleError,
    Math.abs(2 * Math.atan(max.x / focal) * 180 / Math.PI - angles[0]),
    Math.abs(2 * Math.atan(max.y / focal) * 180 / Math.PI - angles[1]));
}
for (const [ratio, gateHeight] of [["16:9",20.25],["9:16",24]]) {
  const [width,height] = ratio.split(":").map(Number);
  const camera = new PerspectiveCamera(2 * Math.atan(gateHeight / (2 * 89)) * 180 / Math.PI, width/height);
  camera.position.set(0,0,4);
  camera.lookAt(0,0,-3.8);
  camera.updateMatrixWorld(true);
  for (const [name, point] of [["Mira", new Vector3(0,0,-3.8)],["Lamp",new Vector3(.6,0,-3.8)]]) {
    const ndc = point.project(camera);
    measurements.push({ratio,name,depth_m:7.8,ndc_x:ndc.x,inside:Math.abs(ndc.x)<=1});
  }
}
if (maximumGateError > 1e-10 || maximumAngleError > .005 ||
    measurements.map(m => m.inside).join(",") !== "true,true,true,false") process.exitCode = 1;
console.log(JSON.stringify({version:REVISION,cases:cases.length,maximumGateError,maximumAngleError,measurements},null,2));
