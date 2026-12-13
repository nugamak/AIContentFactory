import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp, writeFile, readFile, rm, rmdir} from 'node:fs/promises';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {formatSrtTimestamp, parseSrt, validateSrtFile} from './opencreator-srt.ts';

const directory = await mkdtemp(join(tmpdir(), 'factory-srt-'));
const path = join(directory, 'контроль субтитров.srt');
try {
  const cue1 = '1\r\n00:00:00,125 --> 00:00:01,000\r\nТихий голос';
  const cue2 = '2\r\n00:00:01.000 --> 00:00:02.500\r\nNext line';
  const joined = (a,b) => a + '\r\n\r\n' + b + '\r\n';
  await writeFile(path, '\uFEFF' + joined(cue1,cue2), 'utf8');
  const normal = await validateSrtFile(path);
  assert.deepEqual(normal.map(x=>[x.startMs,x.endMs,x.text]),[[125,1000,'Тихий голос'],[1000,2500,'Next line']]);
  const overlap = cue2.replace('01.000','00.999');
  assert.throws(()=>parseSrt(joined(cue1,overlap)),/timeline 2/);
  assert.equal(parseSrt(joined(cue1,overlap),{allowOverlaps:true})[1].startMs,999);
  const duplicate = parseSrt(joined(cue1,cue2.replace(/^2/,'1'))).map(x=>x.index);
  assert.deepEqual(duplicate,[1,1]);
  await writeFile(path, Buffer.from([0xc3,0x28]));
  await assert.rejects(validateSrtFile(path),/encoded data/i);
  assert.equal(formatSrtTimestamp(2500),'00:00:02,500');
  const source = await readFile(new URL('./opencreator-srt.ts',import.meta.url));
  console.log(JSON.stringify({os:process.platform,node:process.version,
    sourceSha256:createHash('sha256').update(source).digest('hex'),
    normal,overlapAcceptedOnlyByExplicitFlag:true,duplicateIndicesAccepted:duplicate,
    rejectsBadUtf8:true,pathHasCyrillic:true},null,2));
} finally {
  await rm(path,{force:true});
  await rmdir(directory);
}
