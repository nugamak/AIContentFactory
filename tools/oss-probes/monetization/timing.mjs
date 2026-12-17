// Run isolated arithmetic only. No package installation, Remotion import or network access.
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync} from "node:fs";
import {stripTypeScriptTypes} from "node:module";
import {join} from "node:path";
import {runInNewContext} from "node:vm";

function checked(root, path, digest) {
  const bytes = readFileSync(join(root, path));
  assert.equal(createHash("sha256").update(bytes).digest("hex"), digest);
  return bytes.toString("utf8");
}

function evaluate(source, expression) {
  const js = stripTypeScriptTypes(source.replace(/^export /gm, ""));
  return runInNewContext(js + "\n" + expression, {}, {
    timeout: 500, contextCodeGeneration: {strings: false, wasm: false},
  });
}

const page = checked(process.argv[2], "src/ProductIntro.tsx",
  "44fd027b46949ee5c7170298bffe92198242c0acbbfeeb30e126868cbbf7ebe7");
const pure = page.slice(page.indexOf("const FPS ="), page.indexOf("const readableTextColor"));
const formats = evaluate(pure, `["portrait", "landscape"].map(format =>
  calculateProductIntroMetadata({props:{format}}))`);
assert.equal(JSON.stringify(formats.map(m => [m.width, m.height, m.fps, m.durationInFrames])),
  "[[1080,1920,30,450],[1920,1080,30,450]]");

const loop = checked(process.argv[3], "templates/src/Loop/loop.ts",
  "06722bf3919b7d05789d8332eb9c6897a650910f3fc7fd6e81c283ceaa284421");
const result = evaluate(loop, `(() => {
  const c = makeCycle([90,90,90,90,90]);
  return {indices:[-1,0,89,90,449,450].map(f => locate(c,f).m),
    soundFrames:loopSounds([{frame:444,src:"fixture",volume:1}],0,450,12).map(s => s.frame)};
})()`);
assert.equal(String(result.indices), "4,0,0,1,4,0");
assert.equal(String(result.soundFrames), "-6,444");
console.log(JSON.stringify({formats, ...result}));
