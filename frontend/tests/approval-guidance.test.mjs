import { test } from "node:test";
import assert from "node:assert/strict";
import { approvalGuidance, masterApproval } from "../src/review/approvalGuidance.ts";

const ready = { busy:false, conflict:false, queryError:false, reviewable:true, changed:false,
  invalidRange:false, approval:"none", ready:true, renderState:"READY", masterSelected:true,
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

test("approval follows the saved subject, including when the current render changes without an edit", () => {
  const decision = { decision: "APPROVED", edit_version_id: "v1", subject_artifact_id: "first" };
  const render = { state: "READY", artifact_id: "first", edit_version_id: "v1" };
  const item = { item_version: 8, current_edit_version_id: "v1", review_state: "APPROVED", decision, approval_render: render };
  const replacement = { ...render, artifact_id: "second" };
  assert.equal(masterApproval(item, render, 8, "v1"), "current");
  assert.equal(masterApproval(item, replacement, 8, "v1"), "unknown");
  item.approval_render = replacement;
  assert.equal(masterApproval(item, render, 8, "v1"), "unknown");
  assert.equal(masterApproval(item, replacement, 8, "v1"), "previous");
  assert.equal(masterApproval(item, replacement, 9, "v1"), "unknown");
  assert.equal(masterApproval(item, replacement, 8, "v2"), "unknown");
  assert.equal(masterApproval(item, { ...render, edit_version_id: "v2" }, 8, "v1"), "unknown");
  assert.equal(masterApproval(item, undefined, 8, "v1"), "unknown");
  for (const subject_artifact_id of [undefined, null, " ", 5]) {
    const row = { ...item, decision: { ...decision, subject_artifact_id } };
    assert.equal(masterApproval(row, replacement, 8, "v1"), "unknown");
  }
  assert.equal(approvalGuidance({ ...ready, approval: "unknown" }), "approvalUnconfirmed");
  assert.equal(approvalGuidance({ ...ready, approval: "current" }), "approvalAlready");
  assert.equal(approvalGuidance({ ...ready, approval: "previous", played: false }), "approvalPlay");
});
