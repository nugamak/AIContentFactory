import { useEffect, useRef, useState } from "react";
import { ApiError, errorMessage } from "../api/client";
import { Button, ButtonLink } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import type { ReviewRun } from "../review/types";
import { readRunJobs, readRunReview } from "./api";
import type { RunJob } from "./types";

const POLL_MS = 8_000;
const WAIT_MS = 20 * 60_000;
const READ_MS = 15_000;

export function RunProgress({ slug, runId }: { slug: string; runId: string }) {
  const { t } = useI18n();
  const c = t.ingest;
  const [cycle, setCycle] = useState(0);
  const [paused, setPaused] = useState(false);
  const [review, setReview] = useState<ReviewRun | null>(null);
  const [jobs, setJobs] = useState<RunJob[]>([]);
  const [issue, setIssue] = useState("");
  const statusNode = useRef<HTMLDivElement>(null);
  const focusAfterResume = useRef(false);

  useEffect(() => {
    if (focusAfterResume.current) {
      focusAfterResume.current = false;
      statusNode.current?.focus({ preventScroll: true });
    }
  }, [cycle]);

  useEffect(() => {
    const scope = new AbortController();
    const deadline = Date.now() + WAIT_MS;
    let timer: number | undefined;

    async function poll() {
      const signal = AbortSignal.any([scope.signal, AbortSignal.timeout(Math.min(READ_MS, Math.max(1, deadline - Date.now())))]);
      const [run, queue] = await Promise.allSettled([readRunReview(slug, runId, signal), readRunJobs(slug, runId, signal)]);
      if (scope.signal.aborted) return;
      if (run.status === "fulfilled" && run.value.id === runId && run.value.state === "COMPLETED") {
        setReview(run.value);
        setIssue("");
        return;
      }
      setJobs(queue.status === "fulfilled" ? queue.value : []);
      if (run.status === "rejected" && (!(run.reason instanceof ApiError) || run.reason.code !== "RUN_NOT_REVIEWABLE")) {
        setIssue(errorMessage(run.reason));
        if (run.reason instanceof ApiError && run.reason.status === 404) {
          setPaused(true);
          return;
        }
      } else {
        setIssue(queue.status === "rejected" ? errorMessage(queue.reason) : "");
      }
      const remaining = deadline - Date.now();
      if (remaining <= 0) setPaused(true);
      else timer = window.setTimeout(() => void poll(), Math.min(POLL_MS, remaining));
    }

    void poll();
    return () => { scope.abort(); window.clearTimeout(timer); };
  }, [slug, runId, cycle]);

  return <section className="stack-sm" aria-label={c.processing}>
    <h3>{c.processing}</h3>
    <div ref={statusNode} role="status" aria-label={c.processing} aria-live="polite" aria-atomic="true" tabIndex={-1}>
      <p>{review ? (review.counts.reviewable > 0 ? c.completed : c.noReviewable)
        : paused ? c.waitPaused : c.notConfirmed}</p>
    </div>
    {issue && !review && <p role="alert">{c.statusUnavailable} {issue}</p>}
    {!review && jobs.length > 0 && <div>
      <p>{c.observedJobs}</p>
      <ul>{jobs.slice(0, 6).map(job => <li key={job.id}>{job.stage} · {job.state}</li>)}</ul>
    </div>}
    <div className="row wrap">
      {review
        ? <ButtonLink variant="primary" to={`${accountPath(slug, "review")}?run=${encodeURIComponent(runId)}`}>{review.counts.reviewable > 0 ? c.openReview : c.openResult}</ButtonLink>
        : <ButtonLink variant="ghost" to={`/queue?account=${encodeURIComponent(slug)}`}>{c.openQueue}</ButtonLink>}
      {paused && !review && <Button onClick={() => { focusAfterResume.current = true; setPaused(false); setIssue(""); setCycle(x => x + 1); }}>{c.checkAgain}</Button>}
    </div>
  </section>;
}
