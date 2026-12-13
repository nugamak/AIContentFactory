import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import {performance} from 'node:perf_hooks';
import {composite,createFrame,createFx} from './src/core/fx.js';
import * as snow from './src/fx/weather/snow.js';

const [w,h]=snow.meta.size;
const [ox,oy]=snow.meta.origin;
const compute = (time,seed,layer) => {
  const dst = createFrame(w,h,-ox,-oy);
  const instance = createFx(snow,{seed});
  instance.update(time);
  instance.draw(dst,layer);
  const rgba = composite(dst,new Uint8ClampedArray(w*h*4));
  const alpha = {clear:0,semi:0,opaque:0};
  for(let offset=3;offset<rgba.length;offset+=4) {
    const sample=rgba[offset];
    alpha[sample===0?'clear':sample===255?'opaque':'semi']++;
  }
  return {time,seed,layer,alpha,sha256:createHash('sha256').update(rgba).digest('hex')};
};

const started=performance.now();
const frames = [[0,6,'front'],[6,6,'front'],[12,6,'front'],[6,7,'front'],[6,6,'back']]
  .map(args=>compute(...args));
assert.equal(frames[0].sha256,frames[2].sha256);
assert.equal(frames[1].sha256,compute(6,6,'front').sha256);
assert.notEqual(frames[1].sha256,frames[3].sha256);
assert.ok(frames[1].alpha.clear > 0 && frames[1].alpha.semi > 0);
assert.notDeepEqual(frames[1].alpha,frames[4].alpha);
const loaded=[...readdirSync(new URL('./src/core/',import.meta.url)).filter(p=>p.endsWith('.js')).sort().map(p=>'src/core/'+p),
  'src/fx/weather/_lib.js','src/fx/weather/snow.js'];
const sourceSha256=Object.fromEntries(loaded.map(p=>[p,createHash('sha256').update(readFileSync(new URL(p,import.meta.url))).digest('hex')]));
console.log(JSON.stringify({os:process.platform,node:process.version,width:w,height:h,duration:snow.meta.duration,
  alphaChannels:frames,sourceSha256,elapsedMs:Number((performance.now()-started).toFixed(3)),galleryStarted:false},null,2));
