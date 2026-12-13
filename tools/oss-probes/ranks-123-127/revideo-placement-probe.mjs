import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const ts=createRequire(import.meta.url)(path.resolve(process.argv[2]));
const source=readFileSync('upstream-generate-audio.ts');
const tree=ts.createSourceFile('upstream-generate-audio.ts',source.toString('utf8'),ts.ScriptTarget.Latest,true);
const names=new Set(['getAssetPlacement','calculateAtempoFilters']);
const code=tree.statements.filter(node=>ts.isFunctionDeclaration(node)&&names.has(node.name?.text))
  .map(node=>node.getText(tree)).join('\n')+'\nexport {getAssetPlacement,calculateAtempoFilters};\n';
const job=ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}});
const pathOut=path.resolve('revideo-placement-build.mjs');
writeFileSync(pathOut,job.outputText);
const probe=await import(pathToFileURL(pathOut));
const a={key:'fixture-tone',src:'synthetic.wav',type:'audio',playbackRate:1,volume:1,currentTime:1};
const continuous=probe.getAssetPlacement([[a],[{...a,currentTime:1.04}]]);
const discontinuous=probe.getAssetPlacement([[a],[],[{...a,currentTime:1.08}]]);
const single=probe.getAssetPlacement([[a]]);
assert.equal(continuous[0].duration,2);
assert.equal(discontinuous.length,1);
assert.equal(discontinuous[0].duration,3);
assert.equal(single[0].duration,1);
assert.equal(single[0].durationInSeconds,0);
const speed={
  slow:probe.calculateAtempoFilters(.125),
  fast:probe.calculateAtempoFilters(128),
};
assert.deepEqual(speed.slow,['atempo=0.5','atempo=0.5','atempo=0.5']);
assert.deepEqual(speed.fast,['atempo=100.0','atempo=1.28']);
console.log(JSON.stringify({os:process.platform,node:process.version,typescript:ts.version,
  sourceSha256:createHash('sha256').update(source).digest('hex'),
  appearancesForGappedKey:[0,2],continuous,discontinuous,single,speed,ffmpegStarted:false},null,2));
