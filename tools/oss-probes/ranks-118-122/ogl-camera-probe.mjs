import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {Camera,Vec3} from 'ogl';

const meta=JSON.parse(readFileSync('./node_modules/ogl/package.json'));
assert.equal(meta.version,'1.0.11');
const cam=new Camera(null,{fov:48,aspect:16/9,near:.1,far:100});
cam.position.set(0,2,6);
cam.lookAt([0,0,0]);
cam.updateMatrixWorld();
const original=new Vec3(1,.5,-.5);
const projection=original.clone();
const returnedCamera=cam.project(projection)===cam;
const landscape=[...projection];
cam.unproject(projection); const reconstructed=projection;
const error=Math.hypot(reconstructed[0]-original[0],reconstructed[1]-original[1],reconstructed[2]-original[2]);
cam.perspective({aspect:9/16});
cam.updateMatrixWorld();
const portraitVector=original.clone(); cam.project(portraitVector); const portrait=[...portraitVector];
assert.ok(error<1e-10);
assert.ok(Math.abs(portrait[0])>Math.abs(landscape[0]));
assert.equal(returnedCamera,true);
console.log(JSON.stringify({os:process.platform,node:process.version,ogl:meta.version,
  packageCameraSha256:createHash('sha256').update(readFileSync('./node_modules/ogl/src/core/Camera.js')).digest('hex'),
  input:[...original],landscape,portrait,reconstructed:[...reconstructed],distanceError:error,
  projectionMutatedArgument:true, returnedCamera,rendererStarted:false},null,2));
