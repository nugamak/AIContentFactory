import { useRef } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import type { Job } from "../api/types";
import { useCurrentAccount, accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";
import { matchesOrigin, useExportOrigin, validOrigin, type Origin } from "../review/ExportOrigin";
import { CheckAgain, Checking, ResultLink, ReviewTarget } from "../workflow/ExportTarget";

export function isDailyExport(stage: string) {
  return stage === "creative.daily.assembly" || stage === "creative.daily.export_review";
}

// A stage and a job ID alone cannot identify a Review record. Only the exact
// Queue visit from a saved export can carry a lookup hint. Never read result IDs.
export function DailyJobResult({job, slug}: {job: Job; slug?: string}) {
  const hint: Origin | undefined = useLocation().state?.dailyExport;
  const [params] = useSearchParams();
  const { accountsStatus } = useCurrentAccount();
  const t = useLocalCopy();
  if (!job.account_id || !slug || accountsStatus !== "success" || !validOrigin(hint, slug) ||
      params.getAll("account").length !== 1 || params.get("account") !== slug ||
      params.getAll("job").length !== 1 || params.get("job") !== job.id ||
      (job.stage === "creative.daily.assembly" ? hint.run_id : hint.handoff) !== job.id)
    return <span className="faint">{t("Проверьте сборку в Daily или Workflow Studio.",
      "Check the edit in Daily or Workflow Studio.")}</span>;

  return <ConfirmedExport hint={hint} accountId={job.account_id} job={job}/>;
}

function ConfirmedExport({hint, accountId, job}: {hint: Origin; accountId: string; job: Job}) {
  const t = useLocalCopy();
  const trace = useExportOrigin(hint, accountId, ["queue", job.stage, job.id]);
  const retry = useRef(false);
  if (trace.isPending) return <Checking/>;
  const run = trace.data;
  if (!trace.isSuccess || !matchesOrigin(run, hint, accountId) ||
      (!!run.graph_run !== !!hint.handoff) ||
      (job.stage === "creative.daily.export_review" && run.graph_run?.state !== "COMPLETED"))
    return <div className="stack">
      <span role="alert">{t("Не удалось подтвердить экспорт для этого задания.",
        "Could not verify the export for this job.")}</span>
      <div><CheckAgain busy={trace.isFetching} retry={retry} check={()=>trace.refetch({cancelRefetch:false})}/></div>
    </div>;

  const query = new URLSearchParams({view:"exports",entry:run.workflow_id,version:String(run.version),sha256:run.sha256});
  if (typeof hint.before === "string" && hint.before) query.set("before", hint.before);
  const graph = run.graph_run;
  const ready = !graph || (graph.state === "COMPLETED" && graph.phase === "READY" && !!graph.master);
  const review = ready && run.output ? run.review : null;
  return <div className="queue-export">
    <strong>{t("Экспорт","Export")} v{run.version}</strong>
    {review ?
      <ReviewTarget slug={run.account_slug} review={review} origin={run}
        expected={graph?.master ?? undefined} queueRetry={retry}/> :
      <span className="faint">{t("Проверьте передачу в Review в Workflow Studio.",
        "Check the Review handoff in Workflow Studio.")}</span>}
    <ResultLink retry={review ? undefined : retry} variant="ghost" to={accountPath(run.account_slug,"workflow-studio")+"?"+query}>
      Workflow Studio · v{run.version}
    </ResultLink>
  </div>;
}
