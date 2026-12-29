import test from "node:test";
import assert from "node:assert/strict";
import { accepts, exportFrame, transfers, wireKey } from "../src/workflow/executionFrame.ts";

const data={flow_id:"A",revision:4,group:[],
  nodes:["assembly","finalize","review"].map((kind,i)=>({id:String(i),kind,position:{x:i*250,y:0}})),
  edges:[{source:"0",target:"1"},{source:"1",target:"2"}]};
const pin={version:3,sha256:"c".repeat(64),source_sha256:"d".repeat(64),source_job_id:"original",graph:{data}};
const run={version:3,sha256:pin.sha256,account_id:"gaming",account_slug:"gaming",state:"RUNNING",attempts:1,
  run_id:"job",graph_run:{phase:"ASSEMBLY",state:"WAITING_RESOURCE",job_id:"whole",attempts:1}};
const frame=(overrides={},time=100)=>exportFrame(pin,{...run,...overrides},time,(_,en)=>en,{},{url:"master"});
const ready={state:"COMPLETED",output:{},review:{},graph_run:{...run.graph_run,phase:"READY",state:"COMPLETED"}};
const outgoing=wireKey("1","2");

test("closed topology and exact pin required, no inference from adjacent jobs",()=>{
  assert.equal(frame({version:4}),undefined);
  assert.equal(frame({sha256:"x"}),undefined);
  const broken={...pin,graph:{data:{...data,edges:[data.edges[0],data.edges[0]]}}};
  assert.equal(exportFrame(broken,run,10),undefined);
  assert.equal(frame().stages[0].phase,"reused");
  assert.equal(frame().stages[1].href,"/queue?account=gaming&job=job");
  assert.equal(frame().wires[wireKey("0","1")].phase,"running");
  assert.equal(frame().wires[outgoing].phase,"waiting");
  assert.equal(frame({state:"LEASED"}).stages[1].phase,"leased");
  assert.equal(frame({state:"CANCELLED"}).stages[1].phase,"cancelled");
  assert.equal(frame({state:"FAILED"}).stages[2].phase,"waiting");
  assert.equal(frame({state:"WAITING_RESOURCE"}).stages[1].phase,"waiting");
  assert.equal(frame({...ready,review:null}).stages[2].media,undefined);
  assert.equal(frame(ready).stages[2].media.url,"master");
});
test("no transfer on initial hydration, stale data, reconnect, retry or a different run",()=>{
  const a=frame(), b=frame(ready,200);
  assert.deepEqual(transfers(a,b),[outgoing]);
  assert.deepEqual(transfers(b,frame(ready,300)),[]);
  assert.equal(accepts(b,a),false);
  assert.equal(accepts(b,frame({attempts:0},300)),false);
  for(const old of [undefined,{...a,stale:true},{...a,updated:-20000},frame({attempts:2}),frame({account_id:"food"}),frame({run_id:"other"})]){
    assert.deepEqual(transfers(old,b),[]);
  }
  assert.deepEqual(transfers(a,{...b,stale:true}),[]);
  assert.deepEqual(transfers(a,frame({...ready,review:null},300)),[]);
});
