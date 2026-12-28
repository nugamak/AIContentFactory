import {test} from "node:test";
import assert from "node:assert/strict";
import {folderRows,asset,link,localFile,restore,rearrange,showcase} from "../src/creative/reels.ts";
import {privateStudy,snap} from "../prototypes/reels/private.ts";
const label={ru:"Кадр",en:"Shot"};
const film={title:label,category:label,id:"c01",origin:"LICENSED_DEMO",author:"Example",license:"https://example.org/terms",
  source:"https://example.org/source",preview:"preview/a.mp4",poster:"poster/b.webp",ratio:"wide",seconds:5,
  posterHash:"5".repeat(64),previewHash:"6".repeat(64),evidence:"reviewed",disabled:false,publicDisplay:true,landing_approved:true};
test("an explicit reviewed bundle is required",()=>{
  assert.equal(showcase([film,film]).length,1);
  assert.equal(showcase(null).length,0);
  for(const field of Object.keys(film)) assert.deepEqual(showcase([{...film,[field]:null}]),[],field);
  for(const flag of [{publicDisplay:1},{disabled:true},{origin:"REFERENCE_ONLY"},{license:"x"},{id:"../bad"},{seconds:-1}])
    assert.deepEqual(showcase([{...film,...flag}]),[]);
  assert.equal(showcase(Array.from({length:15},(_,i)=>({...film,id:"c"+i}))).length,8);
});
test("local review cannot substitute for release approval or display rights", () => {
  const local = Array.from({length: 15}, (_, i) => ({...film, id: "local-" + i, landing_approved: false}));
  assert.equal(showcase(local, "local-review").length, 12);
  assert.deepEqual(showcase(local), []);
  const {landing_approved, ...olderPack} = film;
  assert.deepEqual(showcase([olderPack]), []);
  assert.deepEqual(showcase([olderPack], "local-review"), [olderPack]);
  assert.deepEqual(showcase([{...film, landing_approved: "true"}]), []);
  for (const invalid of [{publicDisplay: false}, {origin: "REFERENCE_ONLY"}, {posterHash: ""}, {disabled: true}]) {
    assert.deepEqual(showcase([{...film, ...invalid}], "local-review"), []);
  }
});
test("no remote media, path traversal or active links",()=>{
  for (const value of ["../a.mp4","javascript:hi.mp4","a/b/c.mp4","//a.mp4","https://e.test/a.mp4","a%2fb.mp4","a.mp4?b","file:c.mp4"])
    assert.equal(asset(value,"mp4"),false);
  for(const value of ["javascript:alert(1)","http://test.com","https://name:secret@example.com","data:,hello"])assert.equal(link(value),undefined);
});
test("user edits cannot grant publication, rebind a recipe or load a video URL",()=>{
  const edited={...film,id:"user-"+crypto.randomUUID(),recipe:"story.demo"};
  const [first,second]=restore([edited,{...film,author:"Spoof"}],[film]);
  assert.equal(first.origin,"REFERENCE_ONLY");assert.equal(first.recipe,undefined);assert.equal(first.preview,undefined);
  assert.equal(second.author,film.author);assert.deepEqual(showcase([first,second]),[]);
  assert.throws(()=>restore([film,film],[film])); assert.throws(()=>restore([film],[]));
});
test("move and local file restrictions",()=>{
  assert.deepEqual(rearrange([1,2],0,1),[2,1]);
  assert.deepEqual(rearrange([1,2],0,-1),[1,2]);
  const file={size:12,type:"video/mp4",name:"video.mp4"};
  assert.equal(localFile(file),true);
  for(const changes of [{size:0},{size:200000000},{type:"text/html"},{name:"file.svg"}])
    assert.equal(localFile({...file,...changes}),false);
});
test("a private pack is always reference-only and cannot bind an unknown recipe",async()=>{
  const entry={...film,recipe:"story.unrelated"};
  const files=[
    {webkitRelativePath:"Pack/Collection.json",size:500,text:async()=>JSON.stringify([entry])},
    {webkitRelativePath:"Pack/preview/a.mp4",size:1234,type:"video/mp4",name:"a.mp4"},
    {webkitRelativePath:"Pack/poster/b.webp",size:123,type:"image/webp",name:"b.webp"},
  ];
  const [clip]=await folderRows(files,["story.demo"],file=>"blob:"+file.name);
  assert.equal(clip.recipe,undefined);
  assert.equal(clip.ratio,"wide");
  assert.equal(clip.publicDisplay,false);
  assert.equal(clip.origin,"REFERENCE_ONLY");
  entry.preview="../x.mp4";
  await assert.rejects(folderRows(files,[],()=>""),/entry/);
});


test("local landing limits object URLs to explicitly enabled wide previews and keeps them private",async()=>{
  const values = [ {...film,id:"portrait",ratio:"portrait"}, {...film,id:"hidden",disabled:true},
    {...film,id:"unspecified",disabled:undefined}, ...Array.from({length:6},(_,i)=>({...film,id:"reel-"+i})) ];
  const files=[
    {webkitRelativePath:"Pack/Collection.json",size:500,text:async()=>JSON.stringify(values)},
    {webkitRelativePath:"Pack/preview/a.mp4",size:1234,type:"video/mp4",name:"a.mp4"},
    {webkitRelativePath:"Pack/poster/b.webp",size:123,type:"image/webp",name:"b.webp"},
  ];
  let count=0;
  const local=await folderRows(files,[],()=>"blob:local-"+(++count),"wide-preview");
  assert.deepEqual(local.map(r=>r.id),["reel-0","reel-1","reel-2","reel-3","reel-4"]);
  assert.equal(count,10);
  assert.ok(local.every(r=>r.origin==="REFERENCE_ONLY" && !r.publicDisplay && !r.landing_approved && !r.recipe));
  assert.deepEqual(showcase(local),[]);
  assert.equal((await folderRows(files,[],()=>"blob:library")).length,values.length);
});

test("an offline design study strips bindings and grants no public rights", () => {
  const rows = ["a","b","c"].map(id => ({
    ...film,id,ratio:"portrait",recipe:id,origin:"REFERENCE_ONLY",publicDisplay:false,landing_approved:false,
    note:{...label,private:"extra"},extra:"extra"
  }));
  const order = ["c","b","a"];
  const {collection,arc} = privateStudy(rows,order);
  assert.deepEqual(arc.map(row => row.id),order);
  const wides = rows.map(r => ({...r, ratio:"wide"}));
  const cinema = privateStudy(wides, order, "wide");
  assert.deepEqual(cinema.arc.map(r => r.id), order);
  assert.deepEqual(showcase(cinema.arc, "local-review"), []);
  assert.throws(() => privateStudy(rows, order, "wide"));
  assert.throws(() => privateStudy([{...wides[0],landing_approved:true},...wides.slice(1)],order,"wide"));
  assert.deepEqual(collection[0].note,label);
  for (const key of ["recipe","source","license","author","extra"]) assert.equal(arc[0][key],undefined);
  assert.deepEqual(showcase(collection),[]);
  assert.deepEqual(showcase(arc,"local-review"),[]);
  for (const patch of [{disabled:true},{landing_approved:true},{publicDisplay:true},{origin:"LICENSED_DEMO"},
    {preview:"../external.mp4"},{posterHash:"x"},{title:{...label,en:"C:/private"}},
    {ratio:"wide"},{id:"b"}]) {
    assert.throws(() => privateStudy([{...rows[0],...patch},...rows.slice(1)],order));
  }
  for(const ids of [["a","a","a"],["a","b","absent"],[],order.slice(1)]) {
    assert.throws(() => privateStudy(rows,ids));
  }
});

test("distance and bounded velocity settle the arc by at most two cards", () => {
  assert.equal(snap(7,0,254),0);
  assert.equal(snap(-142,0,254),-1);
  assert.equal(snap(78,.5,254),1);
  assert.equal(snap(900,40,254),2);
  assert.equal(snap(-900,-40,254),-2);
});
