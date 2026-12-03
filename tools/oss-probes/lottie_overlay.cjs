// Offline qualification of the pinned Canvas player with one Factory-authored shape.
const {createHash} = require("node:crypto");
const {readFileSync, writeFileSync} = require("node:fs");
const {chromium} = require("../../frontend/node_modules/playwright");
const assert = require("node:assert/strict");

async function main() {
  const [playerPath, receiptPath] = process.argv.slice(2);
  const player = readFileSync(playerPath);
  const blob = createHash("sha1").update("blob " + player.length + "\0").update(player).digest("hex");
  assert.equal(blob, "fa75959a43b8af63da3a4700bc7c98261831ab5c");
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
  try {
    const page = await browser.newPage({deviceScaleFactor:1});
    const requests = [];
    await page.route(/https?:/, route => {
      requests.push(route.request().url());
      return route.abort();
    });
    await page.setContent('<div id="overlay" style="width:160px;height:90px"></div>');
    await page.addScriptTag({content: player.toString("utf8")});
    async function renderFrames(readback) {
      const fixed = k => ({a:0, k});
      const surface=document.createElement("canvas");
      surface.width=160;surface.height=90;
      const destination=readback?{rendererSettings:{context:surface.getContext("2d",{willReadFrequently:true}),dpr:1}}
        :{container:document.getElementById("overlay"),rendererSettings:{dpr:1}};
      const position = {a:1, k:[
        {t:0, s:[4,32,0], e:[142,32,0], i:{x:[1],y:[1]}, o:{x:[0],y:[0]}},
        {t:47, s:[142,32,0]}
      ]};
      const animation = lottie.loadAnimation({...destination,
        renderer:"canvas", autoplay:false, loop:false,
        animationData:{v:"5.12.2",fr:24,ip:0,op:48,w:160,h:90,assets:[],layers:[
          {ty:1,ind:1,nm:"Factory marker",ip:0,op:48,st:0,sr:1,sw:12,sh:16,sc:"#36b57a",
            ks:{p:position,a:fixed([0,0,0]),s:fixed([100,100,100]),r:fixed(0),o:fixed(100)}}
        ]}});
      if (!animation.isLoaded) await new Promise(resolve=>animation.addEventListener("DOMLoaded",resolve));
      const canvas = readback?surface:document.querySelector("canvas");
      const ctx = canvas.getContext("2d");
      function sample(frame) {
        animation.goToAndStop(frame,true);
        const rgba=ctx.getImageData(0,0,canvas.width,canvas.height).data;
        let left=canvas.width, right=-1, alpha=0, opaque=0;
        for(let i=3;i<rgba.length;i+=4){
          if(rgba[i]===0)continue;
          const x=((i-3)/4)%canvas.width;
          left=Math.min(left,x);right=Math.max(right,x);alpha+=rgba[i];
          if(rgba[i]===255)opaque++;
        }
        return {frame,left,right,alpha,opaque,corner_alpha:rgba[3],pixels:canvas.toDataURL()};
      }
      const frames=Array.from({length:48},(_,frame)=>sample(frame));
      const differences=frames.slice().reverse().flatMap(saved=>{
        const again=sample(saved.frame);
        return again.pixels===saved.pixels?[]:[{frame:saved.frame,first:saved.left,again:again.left,
          firstAlpha:saved.alpha,againAlpha:again.alpha}];
      });
      animation.destroy();
      return {frames,differences};
    }
    const defaultCanvas=await page.evaluate(renderFrames,false);
    const result=await page.evaluate(renderFrames,true);
    const fresh=await page.evaluate(renderFrames,true);
    assert.equal(requests.length,0);
    assert.ok(result.frames.every((f,i)=>f.pixels===fresh.frames[i].pixels),"fresh forward replay");
    assert.deepEqual(result.differences,[],"readback context reverse replay");
    const {frames}=result;
    assert.equal(frames[0].left,4);
    assert.equal(frames[47].right,153);
    assert.ok(frames.every((f,i)=>f.corner_alpha===0 && f.opaque>=160 && (!i || f.left>frames[i-1].left)));
    const measurements=frames.map(({pixels,...frame})=>({...frame,
      png_sha256:createHash("sha256").update(Buffer.from(pixels.split(",")[1],"base64")).digest("hex")}));
    writeFileSync(receiptPath,JSON.stringify({repository:"airbnb/lottie-web",
      revision:"bede03d25d232826e0c9dca1733d542d8a7754fb",player_blob:blob,
      browser:browser.version(),size:[160,90],fps:24,external_requests:requests.length,
      fresh_forward_identical:true,reverse_seek_identical:result.differences.length===0,
      readback_context:"willReadFrequently=true",default_reverse_seek_differences:defaultCanvas.differences,
      reverse_seek_differences:result.differences,frames:measurements},null,2)+"\n");
    console.log("48 frames, transparent corners and fresh forward replay verified;",
      result.differences.length,"reverse-seek differences");
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
