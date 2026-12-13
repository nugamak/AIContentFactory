import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir, platform, release} from "node:os";
import {join, resolve} from "node:path";
import {spawnSync} from "node:child_process";
import {pathToFileURL} from "node:url";

const dir = resolve(process.argv[2]);
const sha = p => createHash("sha256").update(readFileSync(join(dir,p))).digest("hex");
function receipt(name,data) {
  const value = {...data, platform:platform()+" "+release(),node:process.version};
  writeFileSync(join(dir,name+"-result.json"),JSON.stringify(value,null,2));
  process.stdout.write(JSON.stringify(value)+"\n");
}

const volume = "volume-db.ts";
const {linearToDb,dbToLinear} = await import(pathToFileURL(join(dir,volume)));
const inputs = [0,.001,.5,1,2];
const db = inputs.map(linearToDb);
const restored = db.map(dbToLinear);
assert.equal(db[0],db[1]);
assert.equal(db[3],0);
assert.equal(db[4],6);
assert.equal(restored[0],0); assert.equal(restored[1],0);
assert.ok(Math.abs(restored[4]-1.9952623149688795)<1e-14);
receipt("twick",{source_sha256:sha(volume),inputs,db,restored,
  zero_and_floor_use_same_db:db[0]===db[1]});

const script = "word-timings.mjs";
const folder = mkdtempSync(join(tmpdir(),"factory-launch-"));
try {
  const transcript = join(folder,"Реплики.json");
  const table = join(folder,"Cue marks.json");
  writeFileSync(transcript,JSON.stringify({duration:2,segments:[{words:[
    {word:"Demo",start:.125,end:.4},{text:"кадр",from:.66,to:.93},{w:"pause",start:1.02},
    {w:"end",start:1.75,end:1.1},
  ]}]}));
  const output = spawnSync(process.execPath,[join(dir,script),"--out",table,
    "--transcript",transcript,"--id","take1"],{encoding:"utf8",timeout:10_000});
  assert.equal(output.status,0,output.stderr);
  const words = JSON.parse(readFileSync(table,"utf-8")).take1.words;
  assert.deepEqual(words,[
    {w:"Demo",start:.125,end:.4},{w:"кадр",start:.66,end:.93},{w:"pause",start:1.02,end:null},
    {w:"end",start:1.75,end:1.1},
  ]);
  receipt("launch",{source_sha256:sha(script),word_timings:words,
    expected_times_preserved:true,missing_end_retained:true,reversed_interval_retained:true});
} finally {
  rmSync(folder,{recursive:true,force:true});
}
