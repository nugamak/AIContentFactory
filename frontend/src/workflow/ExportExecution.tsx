import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Clapperboard, ListOrdered, Play, RefreshCw } from "lucide-react";
import { api, errorMessage } from "../api/client";
import type { Account } from "../api/types";
import { Button, ButtonLink } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import type { RenderStatus } from "../review/types";
import { allowed, matchesTrace, runExport, sendWhole, useExportTools, useExportTrace, type EditPin, type Execution } from "./exportRun";

type Props={account:Account; path:string; pin:EditPin; locked:boolean};
type Receipt={sha256:string; size_bytes:number; workflow:EditPin; audio:"silent_aac"|"recorded_narration"|"take_dialogue_mix"};
type Review=NonNullable<Execution["review"]>;

export function ExportExecution({account, path, pin, locked}:Props) {
  const {slug} = account;
  const t = useLocalCopy();
  const {t:messages} = useI18n();
  const trace = useExportTrace(path,pin);
  const result = trace.data;
  const refresh = () => trace.refetch();
  const [submitted,setSubmitted] = useState<string>();
  const fresh = !!result && matchesTrace(result,path,slug,pin) && result.account_id===account.id &&
    (result.state==="NOT_STARTED" ? result.run_id===null && !result.output && !result.review : !!result.run_id) &&
    (!submitted || submitted===result.run_id);
  return <>
    <div className="export-meta">
      <strong>v{pin.version} · FFmpeg · AAC {pin.audio_kbps} kb/s</strong>
      <p>{t("Локальный экспорт · без публикации","Local export · no publishing")}</p>
      <details>
        <summary>{t("Версия и исходная сборка","Version and source edit")}</summary>
        <code>SHA-256 · {pin.sha256}</code>
        <code>{pin.source_job_id} · {pin.source_sha256}</code>
      </details>
    </div>
    {trace.isPending ? <Checking/> : trace.isError || !fresh ?
      <p role="alert">{t("Не удалось сверить задание с этой версией. Обновите статус.",
        "The job could not be verified against this version. Refresh its status.")}</p> :
      result.run_id && result.state!=="NOT_STARTED" ? <>
        <p role="status">{messages.enums.jobState[result.state]} · {t("Попыток","Attempts")} {result.attempts}</p>
        <ButtonLink icon={<ListOrdered />} to={"/queue?"+new URLSearchParams({account:slug,job:result.run_id})}>
          {t("Открыть задание экспорта","Open export job")} v{pin.version}
        </ButtonLink>
        {result.error_code && <code role="alert">{result.error_code}</code>}
        {result.state==="COMPLETED" && (result.output ?
          <Completed key={result.run_id} path={path} result={result} locked={locked || trace.isFetching}
            pin={pin} refresh={refresh}/> :
          <p role="alert">{t("Нет проверенной квитанции.","No verified receipt.")}</p>)}
      </> :
      <Start account={account} path={path} pin={pin} locked={locked || trace.isFetching}
        onRun={setSubmitted} refresh={refresh}/>}
    <Button icon={<RefreshCw />} variant="ghost" disabled={trace.isFetching} onClick={()=>void refresh()}>
      {t("Обновить статус","Refresh status")}
    </Button>
  </>;
}

function Checking() {
  const t = useLocalCopy();
  return <p role="status">{t("Проверяем версию…","Checking version…")}</p>;
}

function Start({account,path,pin,locked,onRun,refresh}:Props & {onRun:(job:string)=>void; refresh:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  const connections = useExportTools(account.slug);
  const tool = connections.data?.schema==="factory.tools/1" && connections.data.tools.find(c=>
    c.tool_id==="daily.finalize" && c.connection_id===pin.connection_id && c.capability_sha256===pin.capability_sha256);
  if(connections.isPending)return <Checking/>;
  if(connections.isError || !tool || !allowed(tool))
    return <p role="alert">{t("Локальное подключение недоступно или изменилось. Проверьте FFmpeg в Daily.",
      "Local connection unavailable or changed. Check FFmpeg in Daily.")}</p>;
  return <><p>{t("CPU · внешние расходы 0 USD","CPU · external cost USD 0")}</p>
    <Confirm disabled={locked || connections.isFetching}
    label={t("У меня есть права на исходные материалы этой версии.","I hold the rights to this version’s source media.")}
    action={t("Запустить версию","Run version")} refresh={refresh}
    submit={async()=>{const job=await runExport(path,pin);onRun(job.job_id);}}/></>;
}

function Confirm({label,action,submit,refresh,disabled}:{disabled:boolean;label:string;action:string;submit:()=>Promise<void>;refresh:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  const [consent,setConsent] = useState(false);
  const lock = useRef(false);
  const mutation = useMutation({mutationFn:submit,retry:false,onSettled:async()=>{
    setConsent(false);
    try { await refresh(); } finally { lock.current=false; }
  }});
  return <>
    <label className="export-consent"><input type="checkbox" checked={consent} disabled={disabled || mutation.isPending}
      onChange={e=>setConsent(e.target.checked)}/> {label}</label>
    <Button variant="primary" icon={<Play />} disabled={disabled || mutation.isPending || !consent} onClick={()=>{
      if(!lock.current && !disabled && consent){lock.current=true; mutation.mutate();}
    }}>{mutation.isPending ? t("Проверяем…","Checking…") : action}</Button>
    {mutation.error && <p role="alert">{errorMessage(mutation.error)}</p>}
  </>;
}

function Completed({path,pin,result,locked,refresh}:{path:string;pin:EditPin;result:Execution;locked:boolean;refresh:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  const job=result.run_id!;
  const assembly=path.slice(0,-"/workflow".length);
  const search=new URLSearchParams({job_id:job});
  const check=useQuery({queryKey:["studio-receipt",assembly,pin.sha256,job],gcTime:0,retry:false,
    queryFn:({signal})=>api<{job_id:string;state:string;receipt:Receipt|null}>(assembly+"?"+search,"GET",undefined,{signal})});
  const data=check.data, receipt=data?.receipt;
  if(check.isPending)return <Checking/>;
  if(check.isError || !data || data.job_id!==job || data.state!=="COMPLETED" || !receipt ||
     receipt.workflow?.version!==pin.version || receipt.workflow.sha256!==pin.sha256 ||
     receipt.workflow.connection_id!==pin.connection_id || receipt.workflow.capability_sha256!==pin.capability_sha256 ||
     receipt.workflow.source_job_id!==pin.source_job_id || receipt.workflow.source_sha256!==pin.source_sha256 ||
     receipt.sha256!==result.output?.sha256 || receipt.size_bytes!==result.output.size_bytes ||
     !["silent_aac","recorded_narration","take_dialogue_mix"].includes(receipt.audio))
    return <p role="alert">{t("Сборка не подтверждена.","Edit not verified.")}</p>;
  return <>
    <details>
      <summary>{t("Проверить сборку до Review","Check the edit before Review")}</summary>
      <video controls playsInline preload="none" src={assembly+"/video?"+search+"&inline=true"}/>
      <code>SHA-256 · {receipt.sha256}</code>
    </details>
    {result.review ?
      <ReviewTarget slug={result.account_slug} review={result.review}/> :
      <Confirm key={receipt.sha256} disabled={locked || check.isFetching} refresh={refresh}
        label={receipt.audio==="silent_aac" ?
          t("Подтверждаю права на весь ролик и намеренную тишину.","I confirm rights to the whole video and that the silence is intentional.") :
          t("Подтверждаю права на весь ролик, включая звуковую дорожку.","I confirm rights to the whole video, including its audio track.")}
        action={t("Весь ролик в Review","Send whole video to Review")}
        submit={async()=>{await sendWhole(assembly,job,receipt);}}/>}
  </>;
}

function ReviewTarget({slug,review}:{slug:string;review:Review}) {
  const t = useLocalCopy();
  const path = "/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+encodeURIComponent(review.item_id);
  const master = useQuery({queryKey:["studio-render",slug,review.item_id,review.edit_version_id],gcTime:0,retry:false,
    queryFn:({signal})=>api<{approval_render:RenderStatus}>(path+"/approval-render","GET",undefined,{signal}),
    refetchInterval:q=>["QUEUED","RUNNING","RETRYING"].includes(q.state.data?.approval_render.state??"") ? 4000 : false});
  const status=master.data?.approval_render;
  if(master.isPending)return <Checking/>;
  if(master.isError || !status || !review.run_id || !review.item_id || !review.edit_version_id ||
    (status.edit_version_id && status.edit_version_id!==review.edit_version_id) ||
    (status.state==="READY" && (!status.artifact_id || status.edit_version_id!==review.edit_version_id)))
    return <p role="alert">{t("Не удалось подтвердить версию Review.","Review version could not be verified.")}</p>;
  const target=new URLSearchParams({run:review.run_id, clip:review.item_id, exportEdit:review.edit_version_id});
  if(status.state==="READY")target.set("exportMaster",status.artifact_id!);
  return <ButtonLink icon={<Clapperboard />} to={accountPath(slug,"review")+"?"+target}>
    {status.state==="READY" ? t("Открыть мастер в Review","Open master in Review") : t("Открыть выпуск в Review","Open entry in Review")}
  </ButtonLink>;
}
