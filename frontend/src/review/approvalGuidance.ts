import type { RenderStatus } from "./types";

// Presentation only: never grants permission or changes the exact-master guards.
export function approvalGuidance(s: {
  busy: boolean; conflict: boolean; queryError: boolean; reviewable: boolean;
  changed: boolean; invalidRange: boolean; alreadyApproved: boolean;
  ready: boolean; renderState?: RenderStatus["state"];
  masterSelected: boolean; viewingMaster: boolean; played: boolean; mediaFailed: boolean;
}) {
  if (s.busy) return "approvalBusy";
  if (s.conflict) return "approvalConflict";
  if (s.queryError) return "approvalReadError";
  if (!s.reviewable) return "approvalUnavailable";
  if (s.changed) return s.invalidRange ? "approvalInvalidRange" : "approvalSave";
  if (s.alreadyApproved) return "approvalAlready";
  if (!s.ready) {
    if (!s.renderState) return "approvalChecking";
    if (s.renderState === "NOT_STARTED") return "approvalRender";
    if (["QUEUED", "RUNNING", "RETRYING"].includes(s.renderState)) return "approvalWait";
    if (s.renderState === "READY") return "approvalUnconfirmed";
    return "approvalRenderProblem";
  }
  // A failed source preview does not prevent explicitly selecting a ready master.
  if (!s.masterSelected || !s.viewingMaster) return "approvalSelect";
  if (s.mediaFailed) return "approvalMediaError";
  if (!s.played) return "approvalPlay";
  return "approvalReady";
}
