import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const ts=createRequire(import.meta.url)(path.resolve(process.argv[2]));
const source=readFileSync('locally-runtime-folder.ts');
const tree=ts.createSourceFile('locally-runtime-folder.ts',source.toString('utf8'),ts.ScriptTarget.Latest,true);
const names=new Set(['normalized','runtimeFolderClash','canMoveRuntime']);
const moduleSource=tree.statements.filter(node=>ts.isFunctionDeclaration(node)&&names.has(node.name?.text))
  .map(node=>node.getText(tree)).join('\n');
const code=ts.transpileModule(moduleSource,{compilerOptions:{module:ts.ModuleKind.ES2022,target:ts.ScriptTarget.ES2022}});
const pathOut=path.resolve('locally-runtime-folder-build.mjs');
writeFileSync(pathOut,code.outputText);
const probe=await import(pathToFileURL(pathOut));
const model=String.raw`C:\Factory\models`;
const cases=[
  ['c:/factory/Models/',true],
  ['C:/Factory/models/voices',true],
  ['C:/Factory/models-old/voices',false],
  ['C:/Factory/runtime/../models/voices',false],
];
for(const [input,expected] of cases) assert.equal(probe.runtimeFolderClash(input,model),expected);
assert.equal(probe.canMoveRuntime([{installed:true,atTarget:false}],null),false);
assert.equal(probe.canMoveRuntime([{installed:true,atTarget:false}],'D:/runtime'),true);
console.log(JSON.stringify({os:process.platform,node:process.version,typescript:ts.version,
  sourceSha256:createHash('sha256').update(source).digest('hex'),model,cases,pathsComparedLexically:true,
  filesystemAccessPerformed:false},null,2));
