import type { RenderStatus, ReviewItem } from "./types";

// The clip keeps its decision when the render is replaced, even for byte-identical replacements.
export function masterApproval(item: ReviewItem, render: RenderStatus | undefined,
                               itemVersion: number | undefined, editId: string | null) {
  if (item.review_state !== "APPROVED") return "none";
  const decision = item.decision;
  if (!editId || itemVersion !== item.item_version || editId !== item.current_edit_version_id ||
      decision?.decision !== "APPROVED" || decision.edit_version_id !== editId ||
      typeof decision.subject_artifact_id !== "string" || !decision.subject_artifact_id.trim() ||
      render?.state !== "READY" || typeof render.artifact_id !== "string" || !render.artifact_id.trim() ||
      render.edit_version_id !== editId || item.approval_render?.state !== "READY" ||
      item.approval_render.edit_version_id !== editId ||
      item.approval_render.artifact_id !== render.artifact_id) return "unknown";
  return decision.subject_artifact_id === render.artifact_id ? "current" : "previous";
}

// Presentation only: never grants permission or changes the exact-master guards.
export function approvalGuidance(s: {
  busy: boolean; conflict: boolean; queryError: boolean; reviewable: boolean;
  changed: boolean; invalidRange: boolean; approval: ReturnType<typeof masterApproval>;
  ready: boolean; renderState?: RenderStatus["state"];
  masterSelected: boolean; viewingMaster: boolean; played: boolean; mediaFailed: boolean;
}) {
  if (s.busy) return "approvalBusy";
  if (s.conflict) return "approvalConflict";
  if (s.queryError) return "approvalReadError";
  if (!s.reviewable) return "approvalUnavailable";
  if (s.changed) return s.invalidRange ? "approvalInvalidRange" : "approvalSave";
  if (s.approval === "current") return "approvalAlready";
  if (!s.ready) {
    if (!s.renderState) return "approvalChecking";
    if (s.renderState === "NOT_STARTED") return "approvalRender";
    if (["QUEUED", "RUNNING", "RETRYING"].includes(s.renderState)) return "approvalWait";
    if (s.renderState === "READY") return "approvalUnconfirmed";
    return "approvalRenderProblem";
  }
  if (s.approval === "unknown") return "approvalUnconfirmed";
  // A failed source preview does not prevent explicitly selecting a ready master.
  if (!s.masterSelected || !s.viewingMaster) return "approvalSelect";
  if (s.mediaFailed) return "approvalMediaError";
  if (!s.played) return "approvalPlay";
  return "approvalReady";
}
