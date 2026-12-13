import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {join,resolve} from "node:path";
import {platform,release} from "node:os";
import {Script} from "node:vm";
import {pathToFileURL} from "node:url";

const [folder,tsFile]=process.argv.slice(2);
const root=resolve(folder);
const compiler=(await import(pathToFileURL(resolve(tsFile)))).default;
function write(name, file,data) {
  const result={sha256:createHash("sha256").update(readFileSync(join(root,file))).digest("hex"),
    node:process.version,platform:platform()+" "+release(),...data};
  writeFileSync(join(root,name+"-result.json"),JSON.stringify(result,null,2));
  process.stdout.write(JSON.stringify(result)+"\n");
}
const captions="caption-utils.ts";
const {getWordChunk,getWordState}=await import(pathToFileURL(join(root,captions)));
const words=[{word:"Первый",start:0,end:1},{word:"second",start:.7,end:1.05}];
const observed=[.7,.9,1,1.02,1.36].map(time=>({
  time,shown:getWordChunk(words,time,1).chunkStart,secondState:getWordState(words[1],time)
}));
assert.deepEqual(observed.map(x=>x.shown),[0,0,0,1,2]);
assert.deepEqual(observed.map(x=>x.secondState),["active","active","active","active","spoken"]);
write("captions",captions,{observed,overlap_holds_prior_chunk_seconds:.3});

const openFieldFile="openfield-comfy.ts";
const openFieldText=readFileSync(join(root,openFieldFile),"utf-8");
const tree=compiler.createSourceFile(openFieldFile,openFieldText,compiler.ScriptTarget.ES2022,true);
const status=tree.statements.find(x=>compiler.isFunctionDeclaration(x)&&x.name?.text==="getStatus");
assert.ok(status);
const code=compiler.transpileModule(status.getText(tree),{
  compilerOptions:{module:compiler.ModuleKind.CommonJS,target:compiler.ScriptTarget.ES2022}
}).outputText;
let free=1e9;
let promptFails=false;
const calls=[];
const fakeFetch=async url=>{
  calls.push(url);
  if(url.endsWith("/prompt")) {
    if(promptFails) throw new Error("fixture unavailable");
    return {ok:true,json:async()=>({exec_info:{queue_remaining:0}})};
  }
  return {ok:true,json:async()=>({
    system:{comfyui_version:"fixture"},devices:[{
      name:"cuda:0 Fixture GPU : cudaMallocAsync",vram_free:free,vram_total:8e9
    }]
  })};
};
const exports={};
new Script(code).runInNewContext({exports,COMFY:"http://local.invalid",fetch:fakeFetch,AbortSignal});
const near=await exports.getStatus();
free=0;
const zero=await exports.getStatus();
promptFails=true;
const missing=await exports.getStatus();
assert.equal(near.gpu,"Fixture GPU");
assert.equal(near.otherGpuProcess,true);
assert.equal(zero.otherGpuProcess,0);
assert.equal(zero.vramFreeGb,undefined);
assert.equal(missing.up,true);
assert.equal(missing.queueRemaining,undefined);
assert.equal(calls.length,6);
write("openfield",openFieldFile,{one_gb:near,zero_bytes:zero,no_prompt_result:missing,fixture_fetches:calls.length});
