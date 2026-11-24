import { useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { useFmt } from "../lib/format";

type Observation = {
  video_id: string;
  state: "OBSERVED" | "UNKNOWN";
  checked_at: string;
  privacy: "public" | "unlisted" | "private" | null;
  upload_status: "processed" | "uploaded" | "failed" | "rejected" | "deleted" | null;
};

export function PublicationVisibility({ account, publication, video }: { account: string; publication: string; video: string }) {
  const { t } = useI18n();
  const x = t.queue.visibility;
  const fmt = useFmt();
  const running = useRef(false);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<Observation | null>(null);
  const [problem, setProblem] = useState<"auth" | "quota" | "changed" | "unavailable" | null>(null);
  async function check() {
    if (running.current) return;
    running.current = true;
    setPending(true);
    setResult(null);
    setProblem(null);
    try {
      const observation = await api<Observation>(
        `/api/accounts/${encodeURIComponent(account)}/publications/${encodeURIComponent(publication)}/visibility`,
        "POST", { expected_video_id: video },
      );
      if (observation.video_id !== video || !Number.isFinite(Date.parse(observation.checked_at))) {
        setProblem("unavailable");
      } else {
        setResult(observation);
      }
    } catch (error) {
      const code = error instanceof ApiError ? error.code : null;
      if (code === "CHANNEL_QUOTA_EXHAUSTED") setProblem("quota");
      else if (code === "AUTH_REQUIRED" || code === "REAUTH_REQUIRED" || code === "SCOPE_MISMATCH") setProblem("auth");
      else if (code === "CHANNEL_SELECTION_CHANGED" || code === "RECEIPT_CHANGED") setProblem("changed");
      else setProblem("unavailable");
    } finally {
      running.current = false;
      setPending(false);
    }
  }
  let message = x.unknown;
  if (result?.state === "OBSERVED") {
    const phase = result.upload_status;
    if (phase === "processed") {
      if (result.privacy === "public" || result.privacy === "unlisted" || result.privacy === "private") {
        message = x[result.privacy];
      }
    } else if (phase === "uploaded" || phase === "failed" || phase === "rejected" || phase === "deleted") {
      message = x[phase];
    }
  }
  return (
    <div className="stack-sm">
      <div><Button size="sm" aria-disabled={pending} onClick={check}>{x.check}</Button></div>
      <div role="status" aria-atomic="true">
        {pending ? x.checking : problem ? x[problem] : result ? (
          <p>{message} <time dateTime={result.checked_at}>{fmt.dateTime(result.checked_at)}</time></p>
        ) : null}
      </div>
    </div>
  );
}
