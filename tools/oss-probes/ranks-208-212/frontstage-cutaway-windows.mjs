import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join,resolve} from "node:path";
import {platform,release} from "node:os";
import {pathToFileURL} from "node:url";
const root=resolve(process.argv[2]);
const load=f=>import(pathToFileURL(join(root,f)));
function write(name,f,data) {
  const result={sha256:createHash("sha256").update(readFileSync(join(root,f))).digest("hex"),
    platform:platform()+" "+release(),node:process.version,...data};
  writeFileSync(join(root,name+"-result.json"),JSON.stringify(result,null,2));
  process.stdout.write(JSON.stringify(result)+"\n");
}
const tc="source-timecode.ts";
const {parseTimecodeTag}=await load(tc);
const rate=30000/1001;
const labels=["00:00:59;28","00:01:00;00","00:01:00;02","00:10:00;00"];
const frames=labels.map(tag=>parseTimecodeTag(tag,rate)?.frame??null);
assert.deepEqual(frames,[1798,1798,1800,17982]);
write("frontstage",tc,{rate,labels,frames,dropped_label_duplicates_previous_frame:true});
const color="interpolate.ts";
const {parseHexColor,lerpColor,interpolate}=await load(color);
const midpoint=lerpColor("#ff000000","#0000ffff",.5);
assert.equal(midpoint,"#80008080");
assert.equal(parseHexColor("red"),null);
assert.equal(interpolate("fit","fill",.499),"fit");
assert.equal(interpolate("fit","fill",.5),"fill");
const rgb=parseHexColor(midpoint);
const overBlack=[rgb.r,rgb.g,rgb.b].map(n=>Math.round(n*rgb.a));
assert.deepEqual(overBlack,[64,0,64]);
write("cutaway",color,{midpoint_srgb_hex:midpoint,demonstration_over_black_rgb:overBlack,
  midpoint_discrete_switch:"fill",named_color_rejected:true});
