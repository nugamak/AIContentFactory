import { useState } from "react";
import { Link } from "react-router-dom";
import { useI18n } from "../i18n";
import { useMutation } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

import { allowed, matchesTrace, runExport, useExportTools, useExportTrace, useExportVersions, type EditPin } from "../workflow/exportRun";
export type { EditPin } from "../workflow/exportRun";

function SavedRun({path,slug,pin}:{path:string;slug:string;pin:EditPin}) {
  const t=useLocalCopy();
  const {t:messages}=useI18n();
  const trace=useExportTrace(path,pin);
  const result=trace.data;
  if(trace.isFetching && !result)return <p role="status">{t("Ищем сохранённое задание…","Finding the saved job…")}</p>;
  if(trace.isError || !result || !matchesTrace(result,path,slug,pin))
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
  const connections=useExportTools(slug);
  const history=useExportVersions(path);
  const versions=history.data?.versions??[];
  const saved=versions.find(v=>v.version===version);
  const source=saved??pin;
  const sourceJob=source?.source_job_id??job;
  const sourceSha=source?.source_sha256??sha;
  const tools=connections.data?.schema==="factory.tools/1"
    ? connections.data.tools.filter(tool=>tool.tool_id==="daily.finalize") : [];
  const tool=tools.find(item=>item.connection_id===(saved?.connection_id??choice));
  const expected=versions[0]?.version??0;
  const identity=JSON.stringify([sourceJob,sourceSha,tool?.capability_sha256,version,saved?.sha256,expected]);
  const blocked=!!saved?.graph || !tool || !allowed(tool) || !!version && (!saved || saved.capability_sha256!==tool.capability_sha256)
    || connections.isFetching || history.isFetching || connections.isError || history.isError || disabled;
  const action=useMutation({retry:false,mutationFn:async()=>{
    if(!tool || blocked || consent!==identity)throw new Error(t("Проверьте версию и права.","Check version and rights."));
    const confirmation={confirmed:true,max_external_cost_usd_micros:0};
    if(saved){
      const result=await runExport(path,saved);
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
    {saved?.graph ? <Link to={"/a/"+encodeURIComponent(slug)+"/workflow-studio?"+new URLSearchParams({
      view:"exports",entry:decodeURIComponent(root.split("/").at(-1)!),version:String(saved.version),sha256:saved.sha256})}>
      {t("Открыть сохранённый граф","Open saved graph")}</Link> : <>
    <label><input type="checkbox" disabled={blocked||busy} checked={consent===identity} onChange={e=>setConsent(e.target.checked?identity:"")}/>
      {t("У меня есть права на исходные материалы этой версии.","I hold the rights to this version’s source media.")}</label>
    <Button disabled={busy||blocked||consent!==identity} onClick={()=>action.mutate()}>
      {action.isPending?t("Проверяем…","Checking…"):version?t("Запустить версию","Run version"):t("Сохранить версию экспорта","Save export version")}
    </Button>
    {version>0 && <p className="muted">{t("Повторный запуск откроет существующее задание.","Running again opens the existing job.")}</p>}</>}
  </div>;
}
