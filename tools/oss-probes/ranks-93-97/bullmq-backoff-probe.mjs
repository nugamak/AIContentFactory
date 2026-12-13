import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';
import path from 'node:path';

const require=createRequire(import.meta.url);
const ts=require(path.resolve(process.argv[2]));
const source=readFileSync('bullmq-backoffs.ts');
const transpiled=ts.transpileModule(source.toString('utf8'),{
  compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}
});
const out=path.resolve('bullmq-backoffs-build.mjs');
writeFileSync(out,transpiled.outputText);
const {Backoffs}=await import(pathToFileURL(out));
const fixed=Backoffs.builtinStrategies.fixed(3000,0.5);
const exp=Backoffs.builtinStrategies.exponential(1000,0);
const random=Math.random;
let minimum, maximum;
try {
  Math.random=()=>0;
  minimum=fixed();
  Math.random=()=>0.99999;
  maximum=fixed();
} finally {
  Math.random=random;
}
const exponential=[0,1,2,3,7].map(n=>exp(n));
const zero=Backoffs.normalize(0);
assert.deepEqual(exponential,[500,1000,2000,4000,64000]);
assert.deepEqual([minimum,maximum],[1500,2999]);
assert.deepEqual(zero,{type:'fixed',delay:0});
assert.throws(()=>Backoffs.calculate({type:'not-configured'},1,new Error('control'),{}),/Unknown backoff/);
console.log(JSON.stringify({os:process.platform,node:process.version,typescript:ts.version,
  sourceSha256:createHash('sha256').update(source).digest('hex'),
  exponential,attempts:[0,1,2,3,7],fixedJitterBounds:[minimum,maximum],zero,redisStarted:false},null,2));
