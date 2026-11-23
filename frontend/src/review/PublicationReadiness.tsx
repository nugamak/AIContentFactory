import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import type { reviewCopy } from "./messages";

type Result = "readinessPending" | "readinessPassed" | "readinessRights" | "readinessChanged" | "readinessFailed";
type Reply = { ready: boolean; content_item_id: string; edit_version_id: string; artifact_id: string };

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

export function PublicationReadiness({ path, itemId, editId, artifactId, c }: {
  path: string; itemId: string; editId: string; artifactId: string; c: ReturnType<typeof reviewCopy>;
}) {
  const request = useRef<AbortController | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function check() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setResult("readinessPending");
    try {
      const reply = await api<Reply>(`${path}/publication-readiness`, "POST",
        { edit_version_id: editId, artifact_id: artifactId }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      const matches = reply?.ready === true && reply.content_item_id === itemId &&
        reply.edit_version_id === editId && reply.artifact_id === artifactId;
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
  </div>;
}
