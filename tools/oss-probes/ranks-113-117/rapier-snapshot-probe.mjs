import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {performance} from 'node:perf_hooks';
import RAPIER from '@dimforge/rapier2d-compat';

await RAPIER.init();
const world = new RAPIER.World({x:0,y:-9.81});
world.timestep = 1/60;
const block = world.createRigidBody(RAPIER.RigidBodyDesc.dynamic().setTranslation(0,3));
world.createCollider(RAPIER.ColliderDesc.cuboid(.2,.2),block);
const floor = world.createRigidBody(RAPIER.RigidBodyDesc.fixed().setTranslation(0,-.2));
world.createCollider(RAPIER.ColliderDesc.cuboid(5,.2),floor);
const started=performance.now();
for(let frame=0;frame<55;frame++) world.step();
const position55=block.translation();
const snapshot=world.takeSnapshot();
const restored=RAPIER.World.restoreSnapshot(snapshot);
const restoredBlock=restored.getRigidBody(block.handle);
assert.deepEqual(restoredBlock.translation(),position55);
for(let frame=55;frame<180;frame++) { world.step(); restored.step(); }
const samples=[world.getRigidBody(block.handle),restoredBlock].map(body=>({
   position:body.translation(),rotation:body.rotation(),sleeping:body.isSleeping(),
}));
assert.deepEqual(samples[0],samples[1]);
console.log(JSON.stringify({os:process.platform,node:process.version,rapier:RAPIER.version(),
   frameTimeSeconds:1/60,snapshotStartFrame:55,finalFrame:180,
   snapshotBytes:snapshot.length,snapshotSha256:createHash('sha256').update(snapshot).digest('hex'),
   originalAndRestored:samples,elapsedMs:Number((performance.now()-started).toFixed(3)),rendererStarted:false},null,2));
restored.free();
world.free();
