import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clapperboard, ListOrdered, Play, RefreshCw } from "lucide-react";
import { Link, useLocation, useNavigationType } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { Account } from "../api/types";
import { Button, ButtonLink } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { useLocalCopy } from "../pages/socialTools";
import type { RenderStatus } from "../review/types";
import { exportOrigin } from "../review/ExportOrigin";
import { allowed, matchesTrace, runExport, sendWhole, useExportTools, useExportTrace, type EditPin, type Execution } from "./exportRun";

import { RunMap } from "./RunMap";
import { exportFrame } from "./executionFrame";
import { CopyGraph } from "./GraphBinding";

type Props={account:Account; path:string; pin:EditPin; locked:boolean};
type Receipt={sha256:string; size_bytes:number; workflow:EditPin; audio:"silent_aac"|"recorded_narration"|"take_dialogue_mix"};
type Verified={artifact:string;item:string;edit:string;url:string};
type ReportMaster=(media:Verified|undefined)=>void;
type Review=NonNullable<Execution["review"]>;

// Keep only the last trip in this tab. The same account can have multiple
// history entries with different exports and two distinct queue jobs.
let departure: { key: string; to: string } | undefined;
function ResultLink(props: React.ComponentProps<typeof ButtonLink>) {
  const { key } = useLocation();
  const back = useNavigationType() === "POP";
  return <ButtonLink {...props} onClick={e => {
    if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey)
      departure = { key, to: props.to };
  }} ref={link => {
    if (!link || !back || departure?.key !== key || departure.to !== props.to) return;
    departure = undefined;
    if (document.activeElement === document.body || document.activeElement?.id === "main")
      link.focus();
  }}/>;
}
const receiptKey=(assembly:string,pin:EditPin,job:string)=>["studio-receipt",assembly,pin.sha256,job];
const renderKey=(slug:string,review:Review)=>["studio-render",slug,review.item_id,review.edit_version_id];

export function ExportExecution({account, path, pin, locked}:Props) {
  const {slug} = account;
  const t = useLocalCopy();
  const {t:messages} = useI18n();
  const trace = useExportTrace(path,pin);
  const result = trace.data;
  const refresh = () => trace.refetch();
  const [submitted,setSubmitted] = useState<{job_id:string;review_job_id?:string}>();
  const [master,reportMaster]=useState<Verified>();
  const progress=result?.graph_run;
  const fresh = !!result && matchesTrace(result,path,slug,pin) && result.account_id===account.id &&
    (result.state==="NOT_STARTED" ? result.run_id===null && !result.output && !result.review : !!result.run_id) &&
    (result.run_id && pin.graph ? !!progress?.job_id && progress.job_id!==result.run_id : !progress) &&
    (!submitted || (submitted.job_id===result.run_id && submitted.review_job_id===progress?.job_id));
  const preview=!trace.isError && master && master.artifact===progress?.master &&
    master.item===result?.review?.item_id && master.edit===result.review.edit_version_id
      ? {url:master.url,video:true,version:pin.version,origin:"final" as const} : undefined;
  const frame=fresh ? exportFrame(pin,result,trace.dataUpdatedAt,t,messages.enums.jobState,preview) : undefined;
  const client=useQueryClient();
  const [reading,setReading]=useState(false);
  const busy=reading || trace.isFetching;
  // The trace, receipt and render are independent reads. An unchanged trace
  // does not remount a failed child query. Never retry a submission here.
  const refreshStatus=async()=>{
    if(busy)return;
    setReading(true);
    try {
      const current=await trace.refetch({cancelRefetch:false});
      const next=current.data;
      if(!fresh || trace.isError || !current.isSuccess || !next || !matchesTrace(next,path,slug,pin) ||
        next.account_id!==account.id || next.run_id!==result.run_id || next.state!==result.state)return;
      const reads: string[][]=[];
      if(result.state==="NOT_STARTED")reads.push(["edit-tools",slug]);
      if(result.run_id && result.state==="COMPLETED"){
        reads.push(receiptKey(path.slice(0,-"/workflow".length),pin,result.run_id));
        if(result.review && next.review?.item_id===result.review.item_id &&
          next.review.edit_version_id===result.review.edit_version_id)reads.push(renderKey(slug,result.review));
      }
      await Promise.all(reads.map(queryKey=>
        client.refetchQueries({queryKey,exact:true,type:"active",predicate:q=>q.state.status==="error"},
          {cancelRefetch:false})));
    } finally {setReading(false);}
  };
  return <>
    <div className="export-meta">
      <strong className="export-version-line">
        <span className="export-account-name">
          <span className="visually-hidden">{t("Аккаунт","Account")} </span>
          <bdi>{account.name}</bdi> ·{" "}
        </span>v{pin.version} · FFmpeg · AAC {pin.audio_kbps} kb/s
      </strong>
      {pin.graph && fresh && !trace.isError && <>
        <p>Daily → FFmpeg → Review · {t("граф","graph")} v{pin.graph.data.revision}</p>
        <CopyGraph pin={pin} account={account} t={t}/>
      </>}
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
        <p role="status">{progress && t("Экспорт · ","Export · ")}{messages.enums.jobState[result.state]} · {t("Попыток","Attempts")} {result.attempts}</p>
        <ResultLink icon={<ListOrdered />} to={"/queue?"+new URLSearchParams({account:slug,job:result.run_id})}>
          {t("Открыть задание экспорта","Open export job")} v{pin.version}
        </ResultLink>
        {progress && <>
          <p role="status">Review · {messages.enums.jobState[progress.state]} · {
            progress.phase==="ASSEMBLY" ? t("Сборка","Edit") :
            progress.phase==="MASTER" ? t("Создание мастера","Master render") : t("Мастер","Master")}</p>
          <ResultLink icon={<ListOrdered />} to={"/queue?"+new URLSearchParams({account:slug,job:progress.job_id})}>
            {t("Задание передачи в Review","Review handoff job")} v{pin.version}
          </ResultLink>
        </>}
        {result.error_code && <code role="alert">{result.error_code}</code>}
        {result.state==="COMPLETED" && (result.output ?
          <Completed report={reportMaster} key={result.run_id} path={path} result={result} locked={locked || trace.isFetching}
            pin={pin} refresh={refresh}/> :
          <p role="alert">{t("Нет проверенной квитанции.","No verified receipt.")}</p>)}
      </> :
      <Start account={account} path={path} pin={pin} locked={locked || trace.isFetching}
        dailyHref={accountPath(slug,"daily")+"?entry="+encodeURIComponent(result.workflow_id)}
        onRun={setSubmitted} refresh={refresh}/>}
    <Button icon={<RefreshCw />} variant="ghost" aria-disabled={busy} aria-busy={reading}
      onKeyDown={e=>{ if(e.key==="Enter" && e.repeat)e.preventDefault(); }} onClick={()=>void refreshStatus()}>
      {reading ? t("Обновляем статус…","Refreshing status…") : t("Обновить статус","Refresh status")}
    </Button>
    {pin.graph && frame && <RunMap title={account.name+" · v"+pin.version+" · "+pin.sha256.slice(0,10)}
      t={t} graph={pin.graph.data} frame={frame} offline={trace.isError}/>}
  </>;
}

function Checking() {
  const t = useLocalCopy();
  return <p role="status">{t("Проверяем версию…","Checking version…")}</p>;
}

function Start({account,path,pin,locked,dailyHref,onRun,refresh}:Props & {dailyHref:string; onRun:(job:{job_id:string;review_job_id?:string})=>void; refresh:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  const connections = useExportTools(account.slug);
  const tool = connections.data?.schema==="factory.tools/1" && connections.data.tools.find(c=>
    c.tool_id==="daily.finalize" && c.connection_id===pin.connection_id && c.capability_sha256===pin.capability_sha256);
  if(connections.isPending)return <Checking/>;
  if(connections.isError)return <p role="alert">{t("Не удалось проверить FFmpeg. Обновите статус. Экспорт не запустится.",
    "Could not check FFmpeg. Refresh the status. This will not start an export.")}</p>;
  if(!tool || !allowed(tool))
    return <p role="alert">{t("Локальное подключение недоступно или изменилось. Проверьте FFmpeg в Daily.",
      "Local connection unavailable or changed. Check FFmpeg in Daily.")}</p>;
  return <><p>{t("CPU · внешние расходы 0 USD","CPU · external cost USD 0")}</p>
    <Confirm disabled={locked || connections.isFetching} dailyHref={dailyHref}
    label={t("У меня есть права на исходные материалы этой версии.","I hold the rights to this version’s source media.")}
    extra={pin.graph && (pin.graph.audio_intent==="INTENTIONAL_SILENCE" ?
      t("Подтверждаю намеренную тишину и права на весь ролик. Создать мастер в Review без одобрения.",
        "I confirm intentional silence and rights to the whole edit. Create a Review master without approval.") :
      t("Подтверждаю права на весь ролик со звуком. Создать мастер в Review без одобрения.",
        "I confirm rights to the whole edit including audio. Create a Review master without approval."))}
    action={pin.graph ? t("Запустить граф до Review","Run graph to Review") : t("Запустить версию","Run version")} refresh={refresh}
    submit={async()=>{onRun(await runExport(path,pin,!!pin.graph));}}/></>;
}

function SourceChanged({dailyHref, trigger}:{dailyHref:string; trigger:React.RefObject<HTMLButtonElement | null>}) {
  const t = useLocalCopy();
  const alert = useRef<HTMLDivElement>(null);
  useEffect(()=>{
    // A fast rejection may arrive before the browser blurs the disabled submit
    // button. Only reclaim its focus, never focus moved to another control.
    const active = document.activeElement;
    if (active === document.body || active === trigger.current) alert.current?.focus();
  },[trigger]);
  return <div ref={alert} role="alert" tabIndex={-1} className="export-source-error">
    <strong>{t("Запуск не принят.","Run not accepted.")}</strong>{" "}
    {t("Исходная сборка изменилась или недоступна.","The source edit has changed or is unavailable.")}{" "}
    <Link to={dailyHref}>{t("Откройте выпуск в Daily","Open the entry in Daily")}</Link>{" "}
    {t("и проверьте сборку.","and check the edit.")}
    <code>CUT_OUTPUT_CHANGED</code>
  </div>;
}

function Confirm({label,extra,action,submit,refresh,disabled,dailyHref}:{extra?:string;disabled:boolean;label:string;action:string;submit:()=>Promise<void>;refresh:()=>Promise<unknown>;dailyHref?:string}) {
  const t = useLocalCopy();
  const [consent,setConsent] = useState(false);
  const [whole,setWhole] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const ready = consent && (!extra || whole);
  const lock = useRef(false);
  const mutation = useMutation({mutationFn:submit,retry:false,onSettled:async()=>{
    setConsent(false);setWhole(false);
    try { await refresh(); } finally { lock.current=false; }
  }});
  return <>
    <label className="export-consent"><input type="checkbox" checked={consent} disabled={disabled || mutation.isPending}
      onChange={e=>setConsent(e.target.checked)}/> {label}</label>
    {extra && <label className="export-consent"><input type="checkbox" checked={whole} disabled={disabled || mutation.isPending}
      onChange={e=>setWhole(e.target.checked)}/> {extra}</label>}
    <Button ref={trigger} variant="primary" icon={<Play />} disabled={disabled || mutation.isPending || !ready} onClick={()=>{
      if(!lock.current && !disabled && ready){lock.current=true; mutation.mutate();}
    }}>{mutation.isPending ? t("Проверяем…","Checking…") : action}</Button>
    {mutation.error && (dailyHref && mutation.error instanceof ApiError &&
      mutation.error.status===409 && mutation.error.code==="CUT_OUTPUT_CHANGED"
      ? <SourceChanged dailyHref={dailyHref} trigger={trigger}/>
      : <p role="alert">{errorMessage(mutation.error)}</p>)}
  </>;
}

function Completed({path,pin,result,locked,refresh,report}:{report:ReportMaster;path:string;pin:EditPin;result:Execution;locked:boolean;refresh:()=>Promise<unknown>}) {
  const t = useLocalCopy();
  const job=result.run_id!;
  const assembly=path.slice(0,-"/workflow".length);
  const search=new URLSearchParams({job_id:job});
  const check=useQuery({queryKey:receiptKey(assembly,pin,job),gcTime:0,retry:false,
    queryFn:({signal})=>api<{job_id:string;state:string;receipt:Receipt|null}>(assembly+"?"+search,"GET",undefined,{signal})});
  const data=check.data, receipt=data?.receipt;
  if(check.isPending)return <Checking/>;
  if(check.isError)return <p role="alert">{t("Не удалось загрузить данные сборки. Обновите статус без повторного запуска.",
    "Could not load edit details. Refresh the status without rerunning the export.")}</p>;
  if(!data || data.job_id!==job || data.state!=="COMPLETED" || !receipt ||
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
    {pin.graph ? (result.graph_run?.state==="COMPLETED" && (
      result.review && result.graph_run.phase==="READY" && result.graph_run.master ?
        <ReviewTarget slug={result.account_slug} review={result.review} origin={result} expected={result.graph_run.master} report={report}/> :
        <p role="alert">{t("Нет точного мастера графа.","The exact graph master is unavailable.")}</p>
    )) : result.review ?
      <ReviewTarget slug={result.account_slug} review={result.review} origin={result}/> :
      <Confirm key={receipt.sha256} disabled={locked || check.isFetching} refresh={refresh}
        label={receipt.audio==="silent_aac" ?
          t("Подтверждаю права на весь ролик и намеренную тишину.","I confirm rights to the whole video and that the silence is intentional.") :
          t("Подтверждаю права на весь ролик, включая звуковую дорожку.","I confirm rights to the whole video, including its audio track.")}
        action={t("Весь ролик в Review","Send whole video to Review")}
        submit={async()=>{await sendWhole(assembly,job,receipt);}}/>}
  </>;
}

export function ReviewTarget({slug,review,expected,report,origin}:{report?:ReportMaster;slug:string;review:Review;expected?:string;origin?:Execution}) {
  const t = useLocalCopy();
  const path = "/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+encodeURIComponent(review.item_id);
  const master = useQuery({queryKey:renderKey(slug,review),gcTime:0,retry:false,
    queryFn:({signal})=>api<{approval_render:RenderStatus}>(path+"/approval-render","GET",undefined,{signal}),
    refetchInterval:q=>["QUEUED","RUNNING","RETRYING"].includes(q.state.data?.approval_render.state??"") ? 4000 : false});
  const status=master.data?.approval_render;
  const mismatch=master.isError || !status || !review.run_id || !review.item_id || !review.edit_version_id ||
    (expected && (status.state!=="READY" || status.artifact_id!==expected)) ||
    (status.edit_version_id && status.edit_version_id!==review.edit_version_id) ||
    (status.state==="READY" && (!status.artifact_id || status.edit_version_id!==review.edit_version_id));
  useEffect(()=>{
    if(!report || !expected || mismatch)return;
    report({artifact:expected,item:review.item_id,edit:review.edit_version_id,
      url:path+"/approval-renders/"+encodeURIComponent(expected)});
    return ()=>report(undefined);
  },[report,expected,mismatch,review.item_id,review.edit_version_id,path]);
  if(master.isPending)return <Checking/>;
  if(master.isError)return <p role="alert">{t("Не удалось загрузить статус мастера Review. Повторите проверку.",
    "Could not load the Review master status. Check again.")}</p>;
  if(mismatch)
    return <p role="alert">{t("Не удалось подтвердить версию Review.","Review version could not be verified.")}</p>;
  const target=new URLSearchParams({run:review.run_id, clip:review.item_id, exportEdit:review.edit_version_id});
  if(status.state==="READY")target.set("exportMaster",status.artifact_id!);
  return <ResultLink icon={<Clapperboard />} to={accountPath(slug,"review")+"?"+target}
    state={origin && status.state==="READY" ? exportOrigin(origin) : undefined}>
    {status.state==="READY" ? t("Открыть мастер в Review","Open master in Review") : t("Открыть выпуск в Review","Open entry in Review")}
  </ResultLink>;
}
