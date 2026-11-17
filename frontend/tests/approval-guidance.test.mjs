import { test } from "node:test";
import assert from "node:assert/strict";
import { approvalGuidance } from "../src/review/approvalGuidance.ts";

const ready = { busy:false, conflict:false, queryError:false, reviewable:true, changed:false,
  invalidRange:false, alreadyApproved:false, ready:true, renderState:"READY", masterSelected:true,
  viewingMaster:true, played:true, mediaFailed:false };

test("unconfirmed reads/conflict take precedence over cached ready/playback and draft saving advice", () => {
  assert.equal(approvalGuidance({...ready, queryError:true, changed:true}), "approvalReadError");
  assert.equal(approvalGuidance({...ready, conflict:true, changed:true}), "approvalConflict");
  assert.equal(approvalGuidance({...ready, busy:true, conflict:true}), "approvalBusy");
  assert.equal(approvalGuidance({...ready, reviewable:false}), "approvalUnavailable");
});

test("initial status does not claim rendering or failure; unsaved original cut is not forced to save a duplicate", () => {
  assert.equal(approvalGuidance({...ready, ready:false, renderState:undefined}), "approvalChecking");
  assert.equal(approvalGuidance({...ready, ready:false, renderState:"NOT_STARTED"}), "approvalRender");
});

test("source preview failure points to explicit master selection, but failed selected master never invites approval", () => {
  assert.equal(approvalGuidance({...ready, viewingMaster:false, mediaFailed:true}), "approvalSelect");
  assert.equal(approvalGuidance({...ready, mediaFailed:true}), "approvalMediaError");
  assert.equal(approvalGuidance({...ready, masterSelected:false}), "approvalSelect");
  assert.equal(approvalGuidance(ready), "approvalReady");
});
