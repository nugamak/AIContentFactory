import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {poseImagePath,poseThumbPath,recipeBackup,uploadedReferences} from './pose-recipe-images.ts';

const samePose={id:'factory-owned-demo', 原图:'img/factory-demo.png', 缩略图:'thumbs/factory-demo.jpg'};
assert.equal(poseImagePath(samePose,true),'img/depth/factory-demo.webp');
assert.equal(poseThumbPath(samePose,true),'thumbs/depth/factory-demo.webp');
assert.equal(poseImagePath(samePose,false),samePose.原图);
const uploads=uploadedReferences('Factory authored','blob:factory-authored',1280,720,24);
assert.equal(poseImagePath(uploads.pose,true),'blob:factory-authored');
assert.equal(uploads.portrait.id,uploads.pose.id);
const backup=recipeBackup({portrait:uploads.portrait,costume:uploads.costume,
  pose:uploads.pose,extraImages:['blob:additional'],workflowImages:{a:'blob:workflow'}});
assert.deepEqual(backup,{portrait:null,costume:null,pose:null,extraImages:[],workflowImages:{}});
console.log(JSON.stringify({os:process.platform,node:process.version,
  sourceSha256:createHash('sha256').update(readFileSync(new URL('./pose-recipe-images.ts',import.meta.url))).digest('hex'),
  canonicalId:samePose.id,standardPath:poseImagePath(samePose,false),depthPath:poseImagePath(samePose,true),
  ownedUploadPreservedByDisplay:poseImagePath(uploads.pose,true)==='blob:factory-authored',
  backupDroppedOwnedUpload:backup.pose===null,backupDroppedExternalSlots:!backup.extraImages.length,
  mediaLoaded:false},null,2));
