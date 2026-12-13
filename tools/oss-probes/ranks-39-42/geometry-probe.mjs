import assert from "node:assert/strict";
import { markupBox } from "./kit/audit.mjs";

const angle = Math.PI / 6;
const rotate = ([x, y]) => [
  x * Math.cos(angle) - y * Math.sin(angle),
  x * Math.sin(angle) + y * Math.cos(angle),
];
const bounds = points => [
  Math.min(...points.map(p => p[0])), Math.min(...points.map(p => p[1])),
  Math.max(...points.map(p => p[0])), Math.max(...points.map(p => p[1])),
];
const results = [
  ["rotated plate",
    '<rect width="12" height="6" transform="rotate(30)"/>',
    bounds([[0, 0], [12, 0], [12, 6], [0, 6]].map(rotate))],
  ["nested affine ellipse",
    '<g transform="translate(5,-2) scale(2,.5)"><ellipse cx="2" cy="4" rx="3" ry="2"/></g>',
    [3, -1, 15, 1]],
  ["transformed clip",
    '<defs><clipPath id="window"><rect x="2" y="3" width="12" height="6"/></clipPath></defs><g transform="rotate(30)" clip-path="url(#window)"><rect x="-100" y="-100" width="200" height="200"/></g>',
    bounds([[2, 3], [14, 3], [14, 9], [2, 9]].map(rotate))],
].map(([fixture, svg, expected]) => {
  const box = markupBox(svg);
  assert.ok(Array.isArray(box), fixture);
  const maxAbsoluteError = Math.max(...box.map((value, i) => Math.abs(value - expected[i])));
  assert.ok(maxAbsoluteError < 1e-8, fixture + ": " + maxAbsoluteError);
  return { fixture, box, maxAbsoluteError };
});
console.log(JSON.stringify({ platform: process.platform, node: process.version, results }, null, 2));
