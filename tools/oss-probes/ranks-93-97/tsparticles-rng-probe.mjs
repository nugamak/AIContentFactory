import assert from 'node:assert/strict';
import {getRandom,getRandomFn,getRangeValue,setRandom} from '@tsparticles/engine';
import {readFileSync} from 'node:fs';

const packageVersion=JSON.parse(readFileSync('./node_modules/@tsparticles/engine/package.json')).version;
assert.equal(packageVersion,'4.4.0');
const prior=getRandomFn();
let lower, upper, afterGlobalChange, fixedRange;
try {
  setRandom(()=>0.25);
  lower=getRangeValue({min:10,max:20});
  fixedRange=getRangeValue({min:5,max:5});
  const readFromFirstConsumer=()=>getRandom();
  setRandom(()=>0.75);
  upper=getRangeValue({min:10,max:20});
  afterGlobalChange=readFromFirstConsumer();
} finally {
  setRandom(prior);
}
assert.deepEqual([lower,upper,afterGlobalChange],[12.5,17.5,0.75]);
assert.equal(getRandomFn(),prior);
console.log(JSON.stringify({os:process.platform,node:process.version,packageVersion,lower,upper,
  fixedRange,afterGlobalChange,restored:true,rendererStarted:false},null,2));
