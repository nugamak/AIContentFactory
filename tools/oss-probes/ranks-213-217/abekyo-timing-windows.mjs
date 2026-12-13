import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join,resolve} from "node:path";
import {platform,release} from "node:os";
import {pathToFileURL} from "node:url";
const root=resolve(process.argv[2]);
const path=join(root,"timeline.ts");
const {computeClipFrameSpans,computeTotalFrames,timelineToAudioOffset}=await import(pathToFileURL(path));
const clips=[{duration:.55},{duration:.55},{duration:.55}];
const segments=computeClipFrameSpans(clips,30);
assert.deepEqual(segments,[
  {startFrame:0,durationInFrames:17},
  {startFrame:17,durationInFrames:16},
  {startFrame:33,durationInFrames:17},
]);
assert.equal(computeTotalFrames(clips,30),50);
const zero=computeClipFrameSpans([{duration:0}],30);
assert.equal(zero[0].durationInFrames,90);
assert.equal(timelineToAudioOffset(2),2.4);
const result={source_sha256:createHash("sha256").update(readFileSync(path)).digest("hex"),
  platform:platform()+" "+release(),node:process.version,
  segments,surviving_frames:50,zero_duration_fallback_frames:90,audio_input_seconds_for_timeline_2s:2.4};
writeFileSync(join(root,"abekyo-result.json"),JSON.stringify(result,null,2));
process.stdout.write(JSON.stringify(result)+"\n");
