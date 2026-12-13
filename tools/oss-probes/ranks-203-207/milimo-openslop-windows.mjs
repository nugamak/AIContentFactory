import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join,resolve} from "node:path";
import {platform,release} from "node:os";
import {pathToFileURL} from "node:url";
const root=resolve(process.argv[2]);
const sha=file=>createHash("sha256").update(readFileSync(join(root,file))).digest("hex");
function write(name,files,data) {
  const result={sha256:Object.fromEntries(files.map(x=>[x,sha(x)])),
    platform:platform()+" "+release(),node:process.version,...data};
  writeFileSync(join(root,name+"-result.json"),JSON.stringify(result,null,2));
  process.stdout.write(JSON.stringify(result)+"\n");
}
const load=f=>import(pathToFileURL(join(root,f)));
const {cullTimelineClips}=await load("culling.ts");
const {sanitizeKeyframes,opacityAtFrame}=await load("keyframes.ts");
const track=Array.from({length:30000},(_,i)=>({id:i,start:i,end:i+1}));
const visible=cullTimelineClips(track,150000,100,10,20).map(x=>x.id);
assert.deepEqual(visible,Array.from({length:16},(_,i)=>14997+i));
const keys=[{frame:20,opacity:1},{frame:0,opacity:0},{frame:20,opacity:.8}];
assert.deepEqual(sanitizeKeyframes(keys).map(x=>[x.frame,x.opacity]),[[0,0],[20,.8]]);
assert.equal(opacityAtFrame(keys,10),.4);
const bad=opacityAtFrame([{frame:0,opacity:"unknown"},{frame:20,opacity:.8}],10);
assert.ok(Number.isNaN(bad));
write("milimo",["culling.ts","keyframes.ts"],{
  total:track.length,visible,midpoint_alpha:.4,non_numeric_alpha_becomes_nan:true
});
const {tickInterval,buildTicks,subdivision}=await load("timeline-ticks.ts");
const normal=tickInterval(20);
const veryZoomedOut=tickInterval(.08);
assert.equal(normal,5);
assert.equal(veryZoomedOut,600);
assert.deepEqual(buildTicks(11,normal),[0,5,10]);
assert.equal(subdivision(100),20);
write("openslop",["timeline-ticks.ts"],{
  normal_interval_seconds:normal,normal_ticks:[0,5,10],dots_px:20,
  low_zoom_interval_seconds:veryZoomedOut,actual_label_gap_px:veryZoomedOut*.08
});
