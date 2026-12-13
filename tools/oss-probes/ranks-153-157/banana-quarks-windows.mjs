import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join, resolve} from "node:path";
import {spawnSync} from "node:child_process";
import {pathToFileURL} from "node:url";
import {platform, release} from "node:os";

const root = resolve(process.argv[2]);
const sha = p => createHash("sha256").update(readFileSync(join(root, p))).digest("hex");

function write(name, details) {
  const result = {platform: platform() + " " + release(), node: process.version, ...details};
  writeFileSync(join(root, name + "-result.json"), JSON.stringify(result, null, 2));
  process.stdout.write(JSON.stringify(result) + "\n");
}

const test = "banana/electron/tests/recovery.test.cjs";
const output = spawnSync(process.execPath, ["--test", "--test-reporter=tap", join(root, test)], {
  cwd: root, encoding: "utf8", timeout: 60_000,
});
if (output.status !== 0) throw new Error(output.stdout + output.stderr);
const count = name => Number(output.stdout.match(new RegExp("^# " + name + " (\\d+)$", "m"))?.[1]);
assert.equal(count("pass"), 10);
assert.equal(count("skipped"), 1);
const files = ["banana/electron/lib/recovery.cjs", "banana/electron/lib/files.cjs", test];
write("banana", {
  sha256: Object.fromEntries(files.map(p => [p, sha(p)])),
  tests: count("tests"), pass: count("pass"), skipped: count("skipped"),
  testLabels: output.stdout.split("\n").filter(l => /^ok /.test(l)),
});

const {Bezier} = await import(pathToFileURL(join(root, "Bezier.ts")));
const curve = new Bezier(0, 0, 1, 1);
const samples = [0.25, 0.5, 0.75].map(t => ({
  t, evaluated: curve.genValue(t), splitBoundary: curve.split(t).left.genValue(1),
}));
assert.deepEqual(samples.map(x => x.evaluated), [0.15625, 0.5, 0.84375]);
assert.deepEqual(samples.map(x => x.splitBoundary), [0.84375, 0.5, 0.15625]);
write("quarks", {source_sha256: sha("Bezier.ts"), samples});
