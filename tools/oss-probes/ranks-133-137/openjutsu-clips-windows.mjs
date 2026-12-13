import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {platform, release} from "node:os";
import {join, resolve} from "node:path";
import {pathToFileURL} from "node:url";

const folder = resolve(process.argv[2]);
const source = join(folder, "clips.ts");
const {clipCount, clipStarts} = await import(pathToFileURL(source));
const good = {count: clipCount(10,4), starts: clipStarts(10,4)};
const short = {count: clipCount(4/24,4), starts: clipStarts(4/24,4)};
assert.deepEqual(good, {count: 4, starts: [0, 51, 102, 153]});
assert.deepEqual(short, {count: 0, starts: [0]});
const result = {
  source_sha256: createHash("sha256").update(readFileSync(source)).digest("hex"),
  platform: platform() + " " + release(), node: process.version,
  ten_seconds_at_24_fps: good, below_minimum_four_frames: short,
};
writeFileSync(join(folder, "clips-result.json"), JSON.stringify(result, null, 2));
process.stdout.write(JSON.stringify(result) + "\n");
