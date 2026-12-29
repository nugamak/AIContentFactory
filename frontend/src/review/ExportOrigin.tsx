import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "../api/client";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import type { Execution } from "../workflow/exportRun";

export type Origin = Pick<Execution, "account_slug" | "workflow_id" | "version" | "sha256" | "run_id"> & {
  handoff?: string;
  before?: string | null;
};

export function exportOrigin({ account_slug, workflow_id, version, sha256, run_id, graph_run }: Execution, before?: string | null) {
  return { dailyExport: { account_slug, workflow_id, version, sha256, run_id, handoff: graph_run?.job_id, before } };
}

export function validOrigin(hint: Origin | undefined, slug: string): hint is Origin {
  return !!hint && hint.account_slug === slug &&
    typeof hint.workflow_id === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(hint.workflow_id) &&
    Number.isSafeInteger(hint.version) && hint.version > 0 &&
    typeof hint.sha256 === "string" && /^[a-f0-9]{64}$/.test(hint.sha256) &&
    typeof hint.run_id === "string" && !!hint.run_id;
}

// History is a lookup hint only. A pasted Review link, episode or Muse run has
// no export context. Never infer the export number from the current edit.
export function ExportOrigin({ run, item, edit, master, editNo }: {
  run: string; item: string; edit: string; master: string; editNo: number;
}) {
  const { account } = useCurrentAccount();
  const { lang } = useI18n();
  const hint: Origin | undefined = useLocation().state?.dailyExport;
  if (!account || !validOrigin(hint, account.slug)) return null;
  return <VerifiedOrigin hint={hint} accountId={account.id} run={run} item={item}
    edit={edit} master={master} editNo={editNo} ru={lang === "ru"}/>;
}

export function useExportOrigin(hint: Origin, accountId: string, scope: string[]) {
  const { account_slug, workflow_id, version, sha256, run_id } = hint;
  const path = "/api/accounts/" + encodeURIComponent(account_slug) +
    "/social/daily/entries/" + encodeURIComponent(workflow_id) + "/assembly/workflow/run";
  const query = new URLSearchParams({ version: String(version), sha256 });
  return useQuery({
    queryKey: ["review-export", accountId, path, version, sha256, run_id, ...scope],
    queryFn: ({ signal }) => api<Execution | null>(path + "?" + query, "GET", undefined, { signal }),
    retry: false, gcTime: 0, refetchOnWindowFocus: false,
  });
}

export function matchesOrigin(r: Execution | null | undefined, hint: Origin, accountId: string): r is Execution {
  return !!r && r.schema === "factory.run/1" && r.node_id === "daily.finalize" &&
    r.account_slug === hint.account_slug && r.account_id === accountId && r.workflow_id === hint.workflow_id &&
    r.version === hint.version && r.sha256 === hint.sha256 && r.run_id === hint.run_id && r.state === "COMPLETED" &&
    (hint.handoff === undefined || r.graph_run?.job_id === hint.handoff);
}

function VerifiedOrigin({ hint, accountId, run, item, edit, master, editNo, ru }: {
  hint: Origin; accountId: string; run: string; item: string; edit: string;
  master: string; editNo: number; ru: boolean;
}) {
  const trace = useExportOrigin(hint, accountId, [run, item, edit, master]);
  const r = trace.data;
  if (!trace.isSuccess || !matchesOrigin(r, hint, accountId) ||
      r.review?.run_id !== run || r.review.item_id !== item || r.review.edit_version_id !== edit ||
      (r.graph_run && (r.graph_run.state !== "COMPLETED" || r.graph_run.phase !== "READY" ||
        r.graph_run.master !== master))) return null;
  return <p className="review-export-origin">
    <strong>{ru ? "Экспорт" : "Export"} v{r.version}</strong>
    <span>{ru ? "Монтаж" : "Edit"} v{editNo}</span>
  </p>;
}
