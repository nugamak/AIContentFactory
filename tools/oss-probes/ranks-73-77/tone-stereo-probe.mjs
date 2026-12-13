import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';

const [playwright, edge] = process.argv.slice(2);
const {chromium} = await import(pathToFileURL(playwright));
const script = path.resolve('node_modules/tone/build/Tone.js');
const browser = await chromium.launch({executablePath:edge,headless:true});
try {
  const page = await browser.newPage();
  const attemptedRequests = [];
  await page.route('**/*', route => {
    attemptedRequests.push(route.request().url());
    return route.abort();
  });
  await page.setContent('<title>Author-owned offline stereo cue</title>');
  await page.addScriptTag({path:script});
  const evidence = await page.evaluate(async () => {
    async function render(mode) {
      const rate = 48000, scheduled = [];
      const decoded = await Tone.Offline(context => {
        const sample = context.createBuffer(2, 32, rate);
        sample.getChannelData(0)[0] = 1;
        sample.getChannelData(1)[4] = .25;
        const shared = mode === 'shared' ? new Tone.Player(sample).toDestination() : null;
        for (const target of [0.125, 0.25]) {
          const player = shared ?? new Tone.Player(sample).toDestination();
          if (mode === 'direct') {
            player.start(target);
          } else {
            context.transport.schedule(time=>{
              scheduled.push({requested:target,actual:time});
              player.start(time);
            },target);
          }
        }
        if (mode !== 'direct') context.transport.start(0);
      }, 0.5, 2, rate);
      const samples = Array.from({length:decoded.numberOfChannels}, (_,index) => Array.from(
        decoded.getChannelData(index).entries()).filter(pair=>Math.abs(pair[1])>1e-6));
      return {scheduled,samples};
    }
    const a=await render('transport'), b=await render('transport');
    return {tone:Tone.version, direct:await render('direct'), shared:await render('shared'),
      transport:a, transportRepeat:JSON.stringify(a)===JSON.stringify(b)};
  });
  console.log(JSON.stringify({os:process.platform,edge:browser.version(),
    scriptSha256:createHash('sha256').update(readFileSync(script)).digest('hex'),sampleRate:48000,
    durationSeconds:.5,attemptedRequests,...evidence},null,2));
  assert.equal(evidence.tone,'15.1.22');
  assert.deepEqual(evidence.direct.samples,[[[6000,1],[12000,1]],[[6004,.25],[12004,.25]]]);
  assert.equal(evidence.transportRepeat,true);
  assert.deepEqual(attemptedRequests,[]);
} finally {
  await browser.close();
}
