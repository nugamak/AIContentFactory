import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {join, resolve} from "node:path";
import {platform, release} from "node:os";
import {Script} from "node:vm";
import {pathToFileURL} from "node:url";

const [folder,tsFile] = process.argv.slice(2);
const root = resolve(folder);
const compiler = (await import(pathToFileURL(resolve(tsFile)))).default;
const checksum = f => createHash("sha256").update(readFileSync(join(root,f))).digest("hex");
const source = f => readFileSync(join(root,f),"utf-8");
const plain = data => JSON.parse(JSON.stringify(data));
let tick = 0;
class Clock { static now() { return tick; } }
function instantiate(code, deps = {}) {
  const script = compiler.transpileModule(code, {
    compilerOptions:{module:compiler.ModuleKind.CommonJS,target:compiler.ScriptTarget.ES2022}
  }).outputText;
  const exports = {};
  new Script(script).runInNewContext({
    exports, Date:Clock,
    require: module => {
      if (!(module in deps)) throw new Error("Unapproved fixture import: "+module);
      return deps[module];
    },
  });
  return exports;
}
function write(name,files,data) {
  const result = {
    hashes:Object.fromEntries(files.map(f=>[f,checksum(f)])),
    platform:platform()+" "+release(), node:process.version,
    typescript:compiler.version,...data,
  };
  writeFileSync(join(root,name+"-result.json"),JSON.stringify(result,null,2));
  process.stdout.write(JSON.stringify(result)+"\n");
}

const interval = instantiate(source("comfySafetyPoll.ts"));
const {readComfyPromptWithSafetyPoll:poll} = instantiate(
  source("readComfyPromptWithSafetyPoll.ts"),{"./comfySafetyPoll":interval}
);
const {getUnfinishedQueuePositions:positions} = instantiate(source("queuePosition.ts"));
let httpReads = 0;
const calls = [];
const monitor = {
  livePrompt:()=>({phase:"running"}),
  resetConnection:()=>calls.push("reset"),
  forget:id=>calls.push("forget:"+id)
};
const params = {
  monitor,promptId:"authored",lastStatusCheckAt:10_000,
  readOverHttp:async()=>{httpReads++; return {state:"finished"};},
};
tick=39_999;
const before=plain(await poll(params));
tick=40_000;
const due=plain(await poll(params));
assert.deepEqual(before,{result:{state:"running"},statusCheckedAt:null});
assert.deepEqual(due,{result:{state:"finished"},statusCheckedAt:40_000});
assert.equal(httpReads,1);
assert.deepEqual(calls,["reset","forget:authored"]);
const ready=plain([...positions([
  {id:"running",status:"INPROGRESS"},
  {id:"done",status:"COMPLETE"},
  {id:"waiting",status:"PENDING"},
])]);
assert.deepEqual(ready,[["running",0],["waiting",1]]);
write("mago",["queuePosition.ts","readComfyPromptWithSafetyPoll.ts","comfySafetyPoll.ts"],
  {before,due,httpReads,calls,queuePositions:ready});

const cameraFile = source("camera.ts");
const cameraAST = compiler.createSourceFile("camera.ts",cameraFile,compiler.ScriptTarget.ES2022,true);
const selected = cameraAST.statements.filter(node =>
  (compiler.isFunctionDeclaration(node) && node.name.text==="dof") ||
  (compiler.isVariableStatement(node) && node.declarationList.declarations.some(d =>
    ["SENSOR_W","COC","PIC_W"].includes(d.name.getText(cameraAST))
  ))
);
assert.equal(selected.length,4);
const {dof} = instantiate(selected.map(node=>node.getText(cameraAST)).join("\n"));
const setup = dof(50,4,4);
const distant = dof(50,4,25);
const invalidAperture=dof(50,0,4);
assert.ok(Math.abs(setup.hyperfocal-20.8833333333333)<1e-10);
assert.ok(setup.near<4 && setup.far>4 && distant.far===Infinity);
assert.ok(Number.isNaN(invalidAperture.near));
write("camera",["camera.ts"],{
  fifty_mm_f4_focus_4_m:setup,distant_far_infinite:distant.far===Infinity,
  zero_stop_near_is_nan:Number.isNaN(invalidAperture.near),
});
