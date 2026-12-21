import { useState } from "react";
import { Link } from "react-router-dom";
import type { JobState } from "../api/types";
import { useI18n } from "../i18n";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

interface Tool {
  tool_id:string; connection_id:string; display_name:string; capability_sha256:string;
  readiness:string; external_calls:boolean; cost?:{currency:string;unit:string;external_cost_micros:number|null};
}
export interface EditPin {
  version:number; sha256:string; source_job_id:string; source_sha256:string;
  connection_id:string; capability_sha256:string; audio_kbps:number;
}
interface Execution {
  schema:string; account_slug:string; workflow_id:string;
  version:number; sha256:string; node_id:string; connection_id:string;
  source_job_id:string; source_sha256:string; run_id:string|null; attempts:number;
  state:JobState|"NOT_STARTED"; error_code:string|null;
  output:{sha256:string;size_bytes:number}|null;
  review:{run_id:string;item_id:string;edit_version_id:string}|null;
}

function SavedRun({path,slug,pin}:{path:string;slug:string;pin:EditPin}) {
  const t=useLocalCopy();
  const {t:messages}=useI18n();
  const query=new URLSearchParams({version:String(pin.version),sha256:pin.sha256});
  const trace=useQuery({
    queryKey:["daily-export-trace",path,pin.version,pin.sha256],retry:false,gcTime:0,staleTime:0,
    queryFn:({signal})=>api<Execution>(path+"/run?"+query,"GET",undefined,{signal}),
    refetchInterval:q=>q.state.data?.run_id && !q.state.error &&
      ["QUEUED","LEASED","RUNNING","WAITING_RESOURCE","RETRY_SCHEDULED"].includes(q.state.data.state) ? 5000 : false,
  });
  const result=trace.data;
  if(trace.isFetching && !result)return <p role="status">{t("Ищем сохранённое задание…","Finding the saved job…")}</p>;
  if(trace.isError || !result || result.schema!=="factory.run/1" || result.node_id!=="daily.finalize"
     || result.account_slug!==slug || !path.endsWith("/entries/"+encodeURIComponent(result.workflow_id)+"/assembly/workflow")
     || result.sha256!==pin.sha256 || result.version!==pin.version || result.connection_id!==pin.connection_id
     || result.source_job_id!==pin.source_job_id || result.source_sha256!==pin.source_sha256)
    return <p role="alert">{t("Не удалось сверить задание. Обновите сведения о версии.",
      "Could not verify the job. Refresh the version details.")}</p>;
  if(!result.run_id || result.state==="NOT_STARTED")
    return <p className="muted">{t("Версия сохранена. Запусков пока нет.","Version saved. No runs yet.")}</p>;
  const target=result.state==="COMPLETED" && result.output && !trace.isFetching && result.review;
  return <div className="stack-sm">
    <div>{messages.enums.jobState[result.state]} · {t("Попыток","Attempts")} {result.attempts}</div>
    <Link to={"/queue?"+new URLSearchParams({account:slug,job:result.run_id})}>
      {t("Открыть задание экспорта","Open export job")} v{pin.version}
    </Link>
    {target && <Link to={"/a/"+encodeURIComponent(slug)+"/review?"+
      new URLSearchParams({run:target.run_id,clip:target.item_id})}>
      {t("Открыть сохранённую версию в Review","Open saved version in Review")} · v{pin.version}
    </Link>}
    {result.error_code && <code translate="no">{result.error_code}</code>}
  </div>;
}

interface Props {
  slug:string; root:string; job:string; sha:string; pin?:EditPin; disabled:boolean;
  onJob:(id:string)=>void;
}

export function DailyEditWorkflow(props:Props) {
  const t=useLocalCopy();
  const [open,setOpen]=useState(false);
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{t("Версии экспорта · локальный звук","Export versions · local audio")}</summary>
    {open && <Editor {...props}/>}
  </details>;
}

function Editor({root,slug,job,sha,pin,disabled,onJob}:Props) {
  const t=useLocalCopy();
  const path=root+"/assembly/workflow";
  const [version,setVersion]=useState(pin?.version??0);
  const [choice,setChoice]=useState("");
  const [consent,setConsent]=useState("");
  const connections=useQuery({queryKey:["edit-tools",slug],retry:false,staleTime:0,refetchOnMount:"always",
    queryFn:({signal})=>api<{schema:string;tools:Tool[]}>("/api/accounts/"+encodeURIComponent(slug)+"/connections/tools","GET",undefined,{signal})});
  const history=useQuery({queryKey:["edit-revisions",path],retry:false,staleTime:0,refetchOnMount:"always",
    queryFn:({signal})=>api<{versions:EditPin[]}>(path,"GET",undefined,{signal})});
  const versions=history.data?.versions??[];
  const saved=versions.find(v=>v.version===version);
  const source=saved??pin;
  const sourceJob=source?.source_job_id??job;
  const sourceSha=source?.source_sha256??sha;
  const tools=connections.data?.schema==="factory.tools/1"
    ? connections.data.tools.filter(tool=>tool.tool_id==="daily.finalize") : [];
  const allowed=(item:Tool)=>item.readiness==="READY" && item.external_calls===false &&
    item.cost?.currency==="USD" && item.cost.unit==="run" && item.cost.external_cost_micros===0;
  const tool=tools.find(item=>item.connection_id===(saved?.connection_id??choice));
  const expected=versions[0]?.version??0;
  const identity=JSON.stringify([sourceJob,sourceSha,tool?.capability_sha256,version,saved?.sha256,expected]);
  const blocked=!tool || !allowed(tool) || !!version && (!saved || saved.capability_sha256!==tool.capability_sha256)
    || connections.isFetching || history.isFetching || connections.isError || history.isError || disabled;
  const action=useMutation({retry:false,mutationFn:async()=>{
    if(!tool || blocked || consent!==identity)throw new Error(t("Проверьте версию и права.","Check version and rights."));
    const confirmation={confirmed:true,max_external_cost_usd_micros:0};
    if(saved){
      const result=await api<{job_id:string}>(path+"/run","POST",{...confirmation,version,sha256:saved.sha256});
      onJob(result.job_id);
    } else {
      const result=await api<EditPin>(path,"POST",{...confirmation,connection_id:tool.connection_id,
        capability_sha256:tool.capability_sha256,source_job_id:sourceJob,source_sha256:sourceSha,expected_version:expected});
      await history.refetch();
      setVersion(result.version);
    }
  },onSettled:()=>setConsent("")});
  const busy=disabled||action.isPending;
  const problem=connections.error??history.error??action.error;
  function reset(){setConsent("");action.reset();}
  return <div className="stack-sm">
    <p>{t("Фиксированный план без ИИ. Сохранённые сцены и звук → FFmpeg → сборка для Review.",
      "Fixed plan without AI. Saved shots and sound → FFmpeg → edit for Review.")}</p>
    <p className="muted">{t("Несохранённые правки не войдут в экспорт. Новая версия потребует отдельной проверки.",
      "Unsaved edits are excluded. Review each new version separately.")}</p>
    <label>{t("Версия экспорта","Export version")}
      <select className="input" value={version} disabled={busy} onChange={e=>{reset();setVersion(Number(e.target.value));setChoice("");}}>
        <option value={0}>{t("Новая из этой сборки","New from this edit")}</option>
        {versions.map(v=><option key={v.version} value={v.version}>v{v.version} · AAC {v.audio_kbps} · {v.source_sha256.slice(0,10)}</option>)}
      </select>
    </label>
    {saved && !history.isError && !history.isFetching && <SavedRun path={path} slug={slug} pin={saved}/>}
    <details><summary>{t("Исходная сборка","Source edit")} · {sourceSha.slice(0,12)}</summary>
      <code style={{overflowWrap:"anywhere"}}>{sourceJob} · {sourceSha}</code>
    </details>
    <label>{t("Исполнитель экспорта","Export connection")}
      <select className="input" value={saved?.connection_id??choice} disabled={busy||!!version}
        onChange={e=>{reset();setChoice(e.target.value);}}>
        <option value="">{t("Выберите подключение","Choose a connection")}</option>
        {tools.map(item=><option key={item.connection_id} value={item.connection_id} disabled={!allowed(item)}>
          {item.display_name}{allowed(item)?"":t(" · недоступно"," · unavailable")}</option>)}
      </select>
    </label>
    {(connections.isLoading||history.isLoading) && <p role="status">{t("Проверяем инструменты…","Checking tools…")}</p>}
    {problem && <p role="alert">{errorMessage(problem)}</p>}
    {!connections.isFetching && (!tools.some(allowed) || !!version && !history.isFetching &&
        (!saved || !tool || !allowed(tool) || saved.capability_sha256!==tool.capability_sha256)) &&
      <p role="alert">{t("Подключение недоступно или изменилось. Проверьте FFmpeg и сохраните новую версию.",
        "The connection is unavailable or has changed. Check FFmpeg and save a new version.")}</p>}
    <Button variant="ghost" disabled={busy} onClick={()=>{reset();void connections.refetch();void history.refetch();}}>
      {t("Обновить версии и подключения","Refresh versions and connections")}
    </Button>
    {tool && allowed(tool) && <p>{t("Локальная CPU · внешние расходы 0 USD · без публикации",
      "Local CPU · external cost 0 USD · no publishing")}</p>}
    <label><input type="checkbox" disabled={blocked||busy} checked={consent===identity} onChange={e=>setConsent(e.target.checked?identity:"")}/>
      {t("У меня есть права на исходные материалы этой версии.","I hold the rights to this version’s source media.")}</label>
    <Button disabled={busy||blocked||consent!==identity} onClick={()=>action.mutate()}>
      {action.isPending?t("Проверяем…","Checking…"):version?t("Запустить версию","Run version"):t("Сохранить версию экспорта","Save export version")}
    </Button>
    {version>0 && <p className="muted">{t("Повторный запуск откроет существующее задание.","Running again opens the existing job.")}</p>}
  </div>;
}
