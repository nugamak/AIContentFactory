import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "./socialTools";

interface ProposalStatus {
  job_id: string | null;
  state: string;
  packet_sha256: string;
  model_available: boolean;
  unavailable_reason: string | null;
  error_code: string | null;
  proposal: {
    account_slug: string;
    plan_id: string;
    plan_version: number;
    entry_id: string;
    packet_sha256: string;
    shots: { scene: string; action: string; dialogue: string }[];
  } | null;
}

const pending = new Set(["QUEUED", "LEASED", "RUNNING", "WAITING_RESOURCE", "RETRY_SCHEDULED"]);
const failed = new Set(["FAILED", "DEAD_LETTER", "CANCELLED"]);

export function DailyScriptProposal({root, slug}: {root:string; slug:string}) {
  const t = useLocalCopy();
  const [open, setOpen] = useState(false);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{t("Локальный автор сценария", "Local script writer")}</summary>
    {open && <ScriptForm key={root} root={root} slug={slug}/>}
  </details>;
}

function ScriptForm({root, slug}: {root:string; slug:string}) {
  const t = useLocalCopy();
  const queryClient = useQueryClient();
  const controller = useRef<AbortController | null>(null);
  const endpoint = root + "/script-proposal";
  const key = ["daily-script", root];
  const query = useQuery({queryKey: key, retry: false,
    queryFn: ({signal}) => api<ProposalStatus>(endpoint, "GET", undefined, {signal}),
    refetchInterval: q => pending.has(q.state.data?.state ?? "") ? 2000 : false});
  useEffect(() => () => controller.current?.abort(), []);
  const request = useMutation({retry:false,
    mutationFn: async ({data, signal}: {data:ProposalStatus; signal:AbortSignal}) =>
      api<ProposalStatus>(endpoint, "POST", {
        packet_sha256: data.packet_sha256,
        ...(failed.has(data.state) ? {previous_job_id:data.job_id} : {}),
      }, {signal}),
    onSuccess: (data, input) => {
      if (!input.signal.aborted) queryClient.setQueryData(key, data);
    },
    onSettled: async (_response, error, input) => {
      try {
        if (error && !input.signal.aborted) await query.refetch();
      } finally { controller.current = null; }
    }});
  const data = query.data;
  const waiting = pending.has(data?.state ?? "");
  const proposal = !query.isError && data?.state === "COMPLETED" && data.proposal?.account_slug === slug
    && data.proposal.packet_sha256 === data.packet_sha256 ? data.proposal : null;
  const reason = data?.unavailable_reason;
  const unavailable = reason === "SCRIPT_SINGLE_CAST_RU_THREE_SHOTS_REQUIRED" || reason === "SCRIPT_FICTIONAL_CHARACTER_REQUIRED"
    ? t("Нужна русская раскадровка из трёх сцен по 5 секунд с одним вымышленным героем.",
        "Use a Russian storyboard with three five-second shots and one fictional character.")
    : reason === "SCRIPT_GPU_DISABLED" ? t("GPU-воркер отключён в локальных настройках.", "The GPU worker is disabled in local settings.")
    : t("Закреплённая локальная модель или её среда недоступна.", "The pinned local model or its runtime is unavailable.");

  return <section className="stack-sm" aria-label={t("Предложение сценария", "Script proposal")}>
    {proposal && data?.job_id ? <>
      <ol>{proposal.shots.map((shot, index) =>
        <li key={index}><strong>{shot.scene}</strong> {shot.action} <q>{shot.dialogue}</q></li>)}</ol>
      <Link to={accountPath(slug, "creative-library") + "?" + new URLSearchParams({
        plan:proposal.plan_id, version:String(proposal.plan_version), entry:proposal.entry_id, job:data.job_id,
      })}>{t("Рассмотреть в раскадровке", "Review in storyboard")}</Link>
    </> : <Button disabled={!data?.model_available || waiting || request.isPending || query.isError || data?.state === "COMPLETED"}
      onClick={() => {
        if (controller.current || !data) return;
        controller.current = new AbortController();
        request.mutate({data, signal:controller.current.signal});
      }}>{failed.has(data?.state ?? "") ? t("Повторить подготовку сценария", "Retry script proposal")
        : t("Предложить сценарий локально", "Suggest a script locally")}</Button>}
    {waiting && <p role="status">{data?.state === "RUNNING" ? t("Модель готовит сценарий.", "The model is drafting the script.")
      : t("Задание ожидает локальный GPU.", "The job is waiting for the local GPU.")}</p>}
    {reason && !proposal && <p>{unavailable} <code>{reason}</code></p>}
    {data?.error_code && data.error_code !== reason && <p role="alert">{t("Предложение недоступно.", "The proposal is unavailable.")} <code>{data.error_code}</code></p>}
    {(request.error || query.error) && <p role="alert">{errorMessage(request.error ?? query.error)}</p>}
    {query.isError && <Button variant="ghost" onClick={() => void query.refetch()}>{t("Обновить состояние", "Refresh status")}</Button>}
  </section>;
}
