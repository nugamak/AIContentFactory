import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {TextSplitterStream,split} from './kokoro-splitter.mjs';

const ru='Доктор Иванов живёт в г. Москве. Далее — новая сцена.';
const en='Dr. Smith lives in St. Louis. Next scene, ready!';
const controls={ru:split(ru), en:split(en), mixed:split('Число 12.5. Now a second scene.'), terminal:split('Финал без знака')};
assert.ok(controls.ru.length && controls.en.length);
const make=(chunks)=>{
  const splitter=new TextSplitterStream();
  for(const chunk of chunks) splitter.push(chunk);
  splitter.close();
  return [...splitter];
};
const chunks=['Dr.',' Smith lives in St','. Louis.',' Next sce','ne, ready!'];
const streamed=make(chunks);
assert.deepEqual(streamed,controls.en);
assert.deepEqual(controls.terminal,['Финал без знака']);
assert.equal(controls.en.at(-1),'Next scene, ready!');
const splitRussianAfterAbbreviation=controls.ru.some(line=>line.endsWith(' г.'));
console.log(JSON.stringify({os:process.platform,node:process.version,
  sourceSha256:createHash('sha256').update(readFileSync(new URL('./kokoro-splitter.mjs',import.meta.url))).digest('hex'),
  controls,splitRussianAfterAbbreviation,streamed,modelsLoaded:false,phonemizerStarted:false},null,2));
