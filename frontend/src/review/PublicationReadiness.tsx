import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { currentRights } from "../ingest/types";
import { Button } from "../components/primitives";
import type { reviewCopy } from "./messages";
import { PublicationPreparation, type PreparationBinding } from "./PublicationPreparation";
import { XPreparation } from "./XPreparation";

type Result = "readinessPending" | "readinessPassed" | "readinessRights" | "readinessChanged" | "readinessFailed";
type Reply = { ready: boolean; content_item_id: string; edit_version_id: string; artifact_id: string;
  source_artifact_id: string; rights_class: string } & Partial<PreparationBinding>;

function failure(error: unknown): Result {
  const code = error instanceof ApiError ? error.code : null;
  if (code?.startsWith("RIGHTS_")) return "readinessRights";
  switch (code) {
    case "VERSION_SUPERSEDED":
    case "APPROVAL_REQUIRED":
    case "APPROVAL_MISMATCH":
    case "SOURCE_MISMATCH":
    case "RENDER_MISMATCH":
    case "RENDER_UNAVAILABLE":
    case "READINESS_CHANGED":
      return "readinessChanged";
    default:
      return "readinessFailed";
  }
}

export function PublicationReadiness({ slug, accountPath, path, itemId, editId, artifactId, sourceId, c }: {
  slug: string; accountPath: string; path: string; itemId: string; editId: string; artifactId: string; sourceId?: string; c: ReturnType<typeof reviewCopy>;
}) {
  const request = useRef<AbortController | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [binding, setBinding] = useState<(PreparationBinding & { rightsClass: string }) | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function check() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBinding(null);
    setResult("readinessPending");
    try {
      const reply = await api<Reply>(`${path}/publication-readiness`, "POST",
        { edit_version_id: editId, artifact_id: artifactId }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      const rights = currentRights({ class: reply?.rights_class, version: reply?.rights_version });
      if (reply?.ready !== true || reply.content_item_id !== itemId || reply.edit_version_id !== editId ||
          reply.artifact_id !== artifactId || typeof reply.source_artifact_id !== "string" || !reply.source_artifact_id.trim() ||
          (sourceId !== undefined && reply.source_artifact_id !== sourceId) || !rights || rights.class === "UNKNOWN" ||
          !Number.isSafeInteger(rights.version) || typeof reply.decision_id !== "string" || !reply.decision_id.trim() ||
          typeof reply.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(reply.sha256)) {
        setResult("readinessFailed");
        return;
      }
      setBinding({ decision_id: reply.decision_id, rights_version: rights.version, sha256: reply.sha256, rightsClass: rights.class });
      setResult("readinessPassed");
    } catch (error) {
      if (!controller.signal.aborted) setResult(failure(error));
    } finally {
      request.current = null;
    }
  }

  return <div>
    <Button aria-disabled={result === "readinessPending"} onClick={() => void check()}>{c.readinessCheck}</Button>
    <p role="status" aria-atomic="true" className="review-muted">{result && c[result]}</p>
    {binding && <PublicationPreparation accountPath={accountPath} path={path} itemId={itemId} editId={editId}
      artifactId={artifactId} binding={binding} c={c} />}
    {binding?.rightsClass === "OWN" && <XPreparation slug={slug} path={path} itemId={itemId} editId={editId}
      artifactId={artifactId} {...binding} />}
  </div>;
}
