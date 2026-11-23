import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import type { reviewCopy } from "./messages";
import { PublicationPreparation, type PreparationBinding } from "./PublicationPreparation";

type Result = "readinessPending" | "readinessPassed" | "readinessRights" | "readinessChanged" | "readinessFailed";
type Reply = { ready: boolean; content_item_id: string; edit_version_id: string; artifact_id: string } & Partial<PreparationBinding>;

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

export function PublicationReadiness({ accountPath, path, itemId, editId, artifactId, c }: {
  accountPath: string; path: string; itemId: string; editId: string; artifactId: string; c: ReturnType<typeof reviewCopy>;
}) {
  const request = useRef<AbortController | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [binding, setBinding] = useState<PreparationBinding | null>(null);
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
      const matches = reply?.ready === true && reply.content_item_id === itemId &&
        reply.edit_version_id === editId && reply.artifact_id === artifactId;
      if (matches && typeof reply.decision_id === "string" && reply.decision_id &&
          typeof reply.rights_version === "number" && Number.isSafeInteger(reply.rights_version) && reply.rights_version > 0 &&
          typeof reply.sha256 === "string" && /^[a-f0-9]{64}$/.test(reply.sha256)) {
        setBinding({ decision_id: reply.decision_id, rights_version: reply.rights_version, sha256: reply.sha256 });
      }
      setResult(matches ? "readinessPassed" : "readinessFailed");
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
  </div>;
}
