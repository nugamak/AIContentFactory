import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const [playwright,edge]=process.argv.slice(2);
const {chromium}=await import(pathToFileURL(playwright));
const moduleSource=readFileSync(path.resolve('node_modules/tweakpane/dist/tweakpane.js'));
const browser=await chromium.launch({executablePath:edge,headless:true});
try {
  const page=await browser.newPage();
  const externalRequests=[];
  await page.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.hostname==='factory-tweak-fixture.invalid'){
      if(url.pathname==='/tweakpane.js') return route.fulfill({contentType:'text/javascript',body:moduleSource});
      return route.fulfill({contentType:'text/html',body:'<!doctype html><title>Factory distance fixture</title><div id="mount"></div><button id="leave">Leave field</button>'});
    }
    externalRequests.push(url.href);
    return route.abort();
  });
  await page.goto('https://factory-tweak-fixture.invalid/');
  await page.evaluate(async () => {
    const {Pane}=await import('/tweakpane.js');
    const data={distance:0};
    const events=[];
    const pane=new Pane({container:document.querySelector('#mount')});
    const control=pane.addBinding(data,'distance',{min:-4,max:4,step:.1,label:'Stage distance'});
    control.on('change',ev=>events.push({value:ev.value,last:ev.last}));
    window.testState={data,events,pane};
  });
  const input=page.locator('#mount input').last();
  await input.focus();
  await input.press('ArrowUp');
  const arrowState=await page.evaluate(()=>window.testState.data.distance);
  await input.fill('7.3');
  await page.locator('#leave').click();
  const state=await page.evaluate(({data,events})=>({value:data.distance,events}),await page.evaluate(()=>({
    data:window.testState.data,events:window.testState.events,
  })));
  const inputHasUserLabel=await input.getAttribute('aria-label'); const controlSnapshot=await input.ariaSnapshot();
  assert.equal(arrowState,.1);
  assert.equal(state.value,4);
  assert.deepEqual(externalRequests,[]);
  console.log(JSON.stringify({os:process.platform,edge:browser.version(),
    moduleSha256:createHash('sha256').update(moduleSource).digest('hex'),
    arrowState,state,inputHasUserLabel,controlSnapshot,externalRequests},null,2));
} finally {
  await browser.close();
}
