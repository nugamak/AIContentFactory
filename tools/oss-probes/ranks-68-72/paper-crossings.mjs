import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import paper from 'paper/dist/paper-core.js';

assert.equal(paper.version, '0.12.18');
paper.setup([800,600]);
const horizontal = new paper.Path.Line({from:[10,20], to:[110,20], insert:false});
const vertical = new paper.Path.Line({from:[60,0], to:[60,100], insert:false});
const disjoint = new paper.Path.Line({from:[120,0], to:[120,100], insert:false});
const contact = new paper.Path.Line({from:[110,20], to:[110,100], insert:false});
const started=performance.now();
const at = (item) => horizontal.getIntersections(item).map(({point})=>[point.x,point.y]);
const crossings=at(vertical);
const misses=at(disjoint);
const endpoint=at(contact);
assert.deepEqual(crossings,[[60,20]]);
assert.deepEqual(misses,[]);
assert.deepEqual(endpoint,[[110,20]]);
console.log(JSON.stringify({os:process.platform,node:process.version,paper:paper.version,
  packageSha256:createHash('sha256').update(readFileSync(new URL('./node_modules/paper/dist/paper-core.js',import.meta.url))).digest('hex'),
  crossings,misses,endpoint,elapsedMs:Number((performance.now()-started).toFixed(3)),browserStarted:false},null,2));
