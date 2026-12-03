/** Compare Factory's native speech sidecars with the pinned OpenScene serializer (Node 24). */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, rmdir, unlink, writeFile } from "node:fs/promises";
import { stripTypeScriptTypes } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [source, take] = process.argv.slice(2);
if (!source || !take) throw new Error("Provide the upstream module directory and a generated speech directory");
const pins = {
  subtitleDelivery: "723081b9c89b3fe4f9621aa5a1b07017fa796831",
  captionStyle: "b325d74016e42fbaa806ba4624c4a9012025d13e",
  timelineValidationPrimitives: "b1d9e032ea47ceff8b7a973ed3fcd736c8e423ae",
  titleTypography: "62da000aee1187ffb38619064769a1a5d2505baf",
};

function milliseconds(time) {
  const [hours, minutes, seconds, fraction] = time.split(/[:.]/).map(Number);
  return ((hours * 60 + minutes) * 60 + seconds) * 1000 + fraction;
}

const temp = await mkdtemp(join(tmpdir(), "factory-openscene-sidecars-"));
const staged = [];
try {
  for (const [name, pin] of Object.entries(pins)) {
    const raw = await readFile(join(source, name + ".ts"));
    const digest = createHash("sha1").update("blob " + raw.length + "\0").update(raw).digest("hex");
    assert.equal(digest, pin);
    // The pinned TS sources have extensionless local imports. Give Node explicit ESM paths.
    const js = stripTypeScriptTypes(raw.toString("utf8")).replace(/from '(\.\/\w+)'/g, "from '$1.mjs'");
    const module = join(temp, name + ".mjs");
    await writeFile(module, js, { flag: "wx" });
    staged.push(module);
  }
  const { createSubtitleSidecar } = await import(pathToFileURL(join(temp, "subtitleDelivery.mjs")));
  const report = {};
  const receipt = JSON.parse(await readFile(join(take, "receipt.json"), "utf8"));
  for (const [id, info] of Object.entries(receipt.samples)) {
    assert.match(id, /^(line|en-[1-5])$/);
    const vtt = await readFile(join(take, id + ".vtt"), "utf8");
    const srt = await readFile(join(take, id + ".srt"), "utf8");
    for (const [value, pin] of [[vtt, info.vtt_sha256], [srt, info.srt_sha256]]) {
      assert.equal(createHash("sha256").update(value).digest("hex"), pin);
    }
    const [header, ...blocks] = vtt.trimEnd().split("\n\n");
    assert.equal(header, "WEBVTT");
    const titles = blocks.map((block, index) => {
      const [range, text] = block.split("\n");
      const [start, end] = range.split(" --> ").map(milliseconds);
      return {id: "imported-subtitle-" + index, text: text.replaceAll("&lt;","<").replaceAll("&gt;",">").replaceAll("&amp;","&"),
              timelineStartMs: start, timelineEndMs: end};
    }).reverse();
    titles.push({ id: "manual-title", text: "Manual title", timelineStartMs: 0, timelineEndMs: 1000 });
    // Corpus fixtures contain plain text; the literal-markup case below exercises the deliberate difference.
    for (const [format, bytes] of [["srt", srt], ["vtt", vtt]]) {
      const file = createSubtitleSidecar({titles}, format);
      assert.equal(file.cueCount, blocks.length);
      assert.equal(file.contents, bytes);
    }
    report[id] = blocks.length;
  }
  const literal = [{id:"imported-subtitle-1",text:"A & <i>B</i>",timelineStartMs:20,timelineEndMs:100}];
  assert.ok(createSubtitleSidecar({titles:literal},"srt").contents.includes("<i>B</i>"));
  assert.throws(() => createSubtitleSidecar({titles:[{...literal[0], timelineEndMs:20}]},"srt"));
  console.log(JSON.stringify({cue_counts:report, literal_srt_markup:"upstream retains tags", zero_length:"rejected"}));
} finally {
  for (const file of staged) await unlink(file);
  await rmdir(temp);
}
