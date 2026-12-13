import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join, resolve} from "node:path";
import {pathToFileURL} from "node:url";
import {platform, release} from "node:os";

const root = resolve(process.argv[2]);
const path = join(root, "motion-util.mjs");
const {keyed, rng, prog} = await import(pathToFileURL(path));
const keys = [[0,[10,20]],[2,[30,60]]];
assert.deepEqual(keyed(keys, 1), [20,40]);
assert.deepEqual(keyed(keys, 2.5), [30,60]);
assert.deepEqual(keyed(keys, 1), [20,40]);
const same = prog(2, 2, 2);
assert.equal(Number.isNaN(same), true);
const rng1 = rng(123);
const rng2 = rng(123);
const samples = Array.from({length: 4}, () => rng1());
assert.deepEqual(samples, Array.from({length: 4}, () => rng2()));
const result = {
  source_sha256: createHash("sha256").update(readFileSync(path)).digest("hex"),
  platform: platform() + " " + release(), node: process.version,
  before_and_after_seek_middle: [20,40], identical_seed_samples: samples,
  zero_duration_on_boundary_is_nan: true,
};
writeFileSync(join(root, "motion-result.json"), JSON.stringify(result, null, 2));
process.stdout.write(JSON.stringify(result) + "\n");
