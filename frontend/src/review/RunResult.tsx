import { Badge, ButtonLink, Card } from "../components/primitives";
import { accountPath } from "../layout/AccountContext";
import type { reviewCopy } from "./messages";
import type { ReviewRun } from "./types";

export function RunResult({ run, slug, c }: { run: ReviewRun; slug: string; c: ReturnType<typeof reviewCopy> }) {
  return <Card title={c.runResult}>
    <div className="stack-sm">
      <strong>{run.title || run.id}</strong>
      <p className="mono">{c.runId}: {run.id}</p>
      <p>{c.runCompleted} {run.counts.items === 0 ? c.runNoClips : c.runNoReviewable}</p>
      <p>{c.createdClips}: {run.counts.items}</p>
      {run.items.length > 0 && <ul className="stack-sm">
        {run.items.map(item => <li key={item.id}>
          <h3>{item.label || `${c.clips} ${item.rank}`}</h3>
          <p>{c.unavailable}</p>
          <p>{c.qa}: <Badge tone={item.technical_check.state === "PASS" ? "ok" : "warn"}>{item.technical_check.state}</Badge></p>
          <p>{item.preview.available ? c.previewAvailable : c.previewUnavailable}</p>
          {item.technical_check.reasons.length > 0
            ? <ul>{item.technical_check.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
            : <p className="review-muted">{c.noDiagnostic}</p>}
        </li>)}
      </ul>}
      <div className="row wrap">
        <ButtonLink variant="primary" to={accountPath(slug, "overview")}>{c.chooseSource}</ButtonLink>
        <ButtonLink to={`/queue?account=${encodeURIComponent(slug)}`}>{c.accountQueue}</ButtonLink>
      </div>
      <p className="review-muted">{c.queueScope}</p>
    </div>
  </Card>;
}
