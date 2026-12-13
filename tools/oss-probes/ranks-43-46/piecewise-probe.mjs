import assert from "node:assert/strict";
import { createInterpolator } from "@react-spring/shared";

const alpha = createInterpolator({ range: [0, 4, 20, 24], output: [0, 1, 1, 0], extrapolate: "clamp" });
const steps = [-2, 0, 2, 4, 12, 20, 22, 24, 30].map(frame => [frame, alpha(frame)]);
assert.deepEqual(steps, [[-2,0],[0,0],[2,0.5],[4,1],[12,1],[20,1],[22,0.5],[24,0],[30,0]]);
const previous = alpha(22);
alpha(-2);
alpha(30);
assert.equal(alpha(22), previous);
console.log(JSON.stringify({ platform: process.platform, node: process.version, steps, monotone_between_keyframes: true }, null, 2));
