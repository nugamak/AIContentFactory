import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { JobState } from "../api/types";
import { useLocalCopy } from "../pages/socialTools";
import { socialPath } from "../pages/socialTypes";
import type { Shot } from "./types";
import { SceneSkill, sameSkill, type SkillPin } from "./SceneSkill";
import "./proposal.css";

type Initial = {mode:"initial"; character_id:string; character_version:number};
type Edit = {mode:"scene"; plan_id:string; plan_version:number; plan_sha256:string; scene_id:string};
type Source = Initial | Edit;
type Prompt = {source:Source; instruction:string; skill?:SkillPin; previous_job_id?:string};
type Lines = Pick<Shot,"scene"|"action"|"dialogue">;
interface Job {
  state:JobState|"NOT_STARTED"; job_id:string|null; source_current?:boolean; model_available:boolean; unavailable_reason:string|null;
  request?:Prompt; error_code?:string;
  proposal?:{shots:Lines[]; proposal_sha256:string; model_sha256:string};
}
interface Props {
  slug:string;
  source:Source|null;
  brief?:string;
  original?:Lines;
  apply:(lines:Lines[], prompt:Prompt)=>void;
}
const active=(job?:Job)=>job?.state==="QUEUED" || job?.state==="LEASED" || job?.state==="RUNNING" ||
  job?.state==="WAITING_RESOURCE" || job?.state==="RETRY_SCHEDULED";
function sameTarget(a:Source, b:Source) {
  if (a.mode==="initial") return b.mode==="initial" && a.character_id===b.character_id && a.character_version===b.character_version;
  return b.mode==="scene" && a.plan_id===b.plan_id && a.plan_version===b.plan_version &&
    a.plan_sha256===b.plan_sha256 && a.scene_id===b.scene_id;
}

// The opaque pointer is only for resuming the UI. The server verifies the owner and frozen inputs.
export function QwenProposal({slug,source,brief,original,apply}:Props) {
  const t=useLocalCopy(), cache=useQueryClient();
  const editing=source?.mode==="scene";
  const storage="factory.plan."+slug+"."+(editing?source.plan_sha256+"."+source.scene_id:"new");
  const [id,setId]=useState(()=>localStorage.getItem(storage)??"");
  const [skill,setSkill]=useState<SkillPin>();
  const [change,setChange]=useState("");
  const endpoint=socialPath(slug)+"/daily/plan-proposal";
  const key=(value:string)=>["plan-proposal",slug,value] as const;
  const query=useQuery({
    queryKey:key(id), retry:false, queryFn:({signal})=>api<Job>(endpoint+(id?"?job_id="+encodeURIComponent(id):""),"GET",undefined,{signal}),
    refetchInterval:q=>active(q.state.data)?1800:false,
  });
  const start=useMutation({retry:false,mutationFn:(body:Prompt)=>api<Job>(endpoint,"POST",body),
    onSuccess:data=>{
      if(!data.job_id)return;
      cache.setQueryData(key(data.job_id),data);
      localStorage.setItem(storage,data.job_id);
      setId(data.job_id);
    }});
  const job=query.data, request=job?.request, proposal=job?.proposal;
  const target=!!source && !!request && sameTarget(source,request.source);
  const instruction=(brief??change).trim();
  const exact=target && instruction===request?.instruction && sameSkill(skill,request?.skill);
  const failed=!!job && ["FAILED","DEAD_LETTER","CANCELLED"].includes(job.state);
  const check=useMutation({retry:false,mutationFn:(value:string)=>
    api<Job>(endpoint+"?job_id="+encodeURIComponent(value),"GET")});
  const busy=start.isPending||active(job)||check.isPending;
  const superseded=editing && target && job?.source_current===false;
  const staleInput=superseded && (!request?.skill || sameSkill(skill,request.skill));
  const problem=start.error??query.error;
  const code=problem instanceof ApiError?problem.code:job?.error_code??job?.unavailable_reason;
  const usable=job?.state==="COMPLETED" && job.job_id===id && proposal && request &&
    proposal.shots.length===(editing?1:3) && target;
  function submit(){
    if(!source || busy || staleInput || !instruction)return;
    check.reset();
    const retry=failed&&exact&&id;
    start.mutate({source,instruction,...(skill?{skill}:{}),...(retry?{previous_job_id:id}:{})});
  }
  function confirm() {
    if (!usable || !source || busy || superseded || (!!instruction && !exact)) return;
    if (!editing) return apply(proposal.shots,request);
    // Component-scoped callbacks are discarded if the editor changes account,
    // revision or selected shot while the recheck is in flight.
    check.mutate(id,{onSuccess:fresh=>{
      if(fresh.job_id!==id || fresh.state!=="COMPLETED" || !fresh.request ||
         !sameTarget(source,fresh.request.source) || !sameSkill(request.skill,fresh.request.skill) ||
         fresh.request.instruction!==request.instruction ||
         fresh.proposal?.proposal_sha256!==proposal.proposal_sha256)return;
      if(fresh.source_current!==true)return;
      apply(proposal.shots,request);
    }});
  }
  return <section className="plan-proposal" aria-label={t("Предложение Qwen","Qwen proposal")}>
    {editing && <label>{t("Как изменить эту сцену?","How should this shot change?")}
      <textarea className="input" rows={2} maxLength={406} value={change} disabled={busy}
        placeholder={t("Например, покажи предмет крупнее и сократи реплику","For example, show the object closer and shorten the line")}
        onChange={e=>{setSkill(undefined);setChange(e.target.value);start.reset();}}/></label>}
    {editing && <SceneSkill slug={slug} instruction={instruction} disabled={busy}
      select={(pin,text)=>{setSkill(pin);setChange(text);start.reset();}}/>}
    {skill && <p>{t("Выбран навык","Selected skill")} v{skill.version} · {skill.sha256.slice(0,12)}</p>}
    <p>{t("Qwen3 8B · локальная GPU · текст на русском · расходы API 0","Qwen3 8B · local GPU · Russian script · zero API cost")}</p>
    <div className="agent-bar">
      <button type="button" className="btn btn--primary" onClick={submit}
        disabled={!source||!instruction||busy||staleInput||!job?.model_available||query.isError||!!(usable&&exact)}>
        {failed&&exact?t("Повторить запрос Qwen","Retry Qwen"):editing?t("Уточнить сцену с Qwen","Refine shot with Qwen"):t("Запросить план у Qwen","Draft with Qwen")}
      </button>
      {check.isPending && <span role="status">{t("Проверяем права и версию…","Checking rights and revision…")}</span>}
      {busy&&!check.isPending&&!query.isError&&<span role="status">{
        job?.state==="RUNNING"?t("Qwen пишет…","Qwen is writing…"):
        job?.state==="WAITING_RESOURCE"?t("Ожидаем ресурсы для Qwen…","Waiting for resources for Qwen…"):
        job?.state==="RETRY_SCHEDULED"?t("Очередь повторит задание автоматически.","The queue will retry this job automatically."):
        t("Ожидаем локальную GPU…","Waiting for the local GPU…")}</span>}
    </div>
    {(query.isError || (!busy&&(problem||failed||(!job?.model_available&&!proposal&&!query.isLoading))))&&<div role="alert">
      {query.isError&&id?t("Не удалось обновить статус задания Qwen.","Could not refresh the Qwen job status."):
       code==="SCRIPT_SOURCE_SUPERSEDED"?t("Откройте последнюю версию раскадровки.","Open the latest storyboard revision."):
       code==="SCRIPT_FICTIONAL_CHARACTER_REQUIRED"?t("Выберите вымышленного персонажа.","Choose a fictional character."):
       code==="SCRIPT_REPEATS_STORYBOARD"?t("Модель повторила исходник. Уточните задачу.","The model repeated the original. Refine the request."):
       code==="SCRIPT_GPU_DISABLED"||code?.startsWith("SCRIPT_RUNTIME")||code==="SCRIPT_MODEL_MISSING_OR_SIZE"
        ?t("Qwen недоступен. Проверьте локальную модель и GPU.","Qwen is unavailable. Check the local model and GPU."):
       t("Предложение не получено. Проверьте задание или измените запрос.","Proposal unavailable. Check the job or revise the request.")}
      {code&&<small> · {code}</small>}
      <button type="button" className="btn" disabled={query.isFetching} onClick={()=>{start.reset();void query.refetch();}}>{t("Проверить ещё раз","Check again")}</button>
      {query.isError&&id&&!busy&&<button type="button" className="btn" onClick={()=>{localStorage.removeItem(storage);setId("");}}>{t("Закрыть ссылку на задачу","Dismiss job link")}</button>}
    </div>}
    {!busy&&job?.state==="COMPLETED"&&request&&!target&&!editing&&<p>{t("Сохранён ответ для другой версии персонажа. Выберите её для просмотра.","A result is available for a different character revision. Select it to view.")}
      {" · "}{request.source.mode==="initial"&&request.source.character_id.slice(0,8)}</p>}
    {!busy&&usable&&!problem&&<div>
      <p role="status">{t("Ответ Qwen","Qwen response")} · {request.instruction}</p>
      {source?.mode==="scene" && original && proposal.shots[0] ?
        <div data-testid="director-shot-diff">
          <p>{t("Сравнение с версией","Compared with revision")} v{source.plan_version} · {source.plan_sha256.slice(0,12)}</p>
          <dl>{(["scene","action","dialogue"] as const).map(field=>{
            const before=original[field], after=proposal.shots[0]![field];
            if (before===after) return null;
            return <div key={field}>
              <dt><strong>{field==="scene"?t("Место","Setting"):field==="action"?t("Действие","Action"):t("Реплика","Line")}</strong></dt>
              <dd>{t("Сейчас","Current")} · {before||"—"}</dd>
              <dd>{t("Предложение","Proposed")} · {after||"—"}</dd>
            </div>;
          })}</dl>
          <p>{t("Изменится только текст выбранной сцены в черновике. Камера, свет и длительность сохранятся. Видео и голос потребуют отдельного запуска.",
                "Only this shot’s draft text changes. Camera, light and timing stay fixed. Video and voice need a separate run.")}</p>
        </div> :
        <ol>{proposal.shots.map((line,i)=><li key={i}><strong>{line.scene}</strong> · {line.action}<br/>{line.dialogue}</li>)}</ol>}
      {(superseded||check.data?.source_current===false) ?
        <p role="alert">{t("Уже есть новая версия. Откройте её и запросите новое предложение.",
                         "A newer revision exists. Open it and request a new proposal.")}</p> :
        (check.isError || check.isSuccess) && <p role="alert">{t("Не удалось подтвердить версию или права. Откройте раскадровку заново.",
          "The revision or rights could not be verified. Reopen the storyboard.")}</p>}
      <button type="button" className="btn" disabled={superseded||check.data?.source_current===false||!!instruction&&!exact} onClick={confirm}>
        {editing?t("Заменить только эту сцену в черновике","Replace only this shot in the draft"):t("Открыть черновик Qwen","Open Qwen draft")}
      </button>
      {!!instruction&&!exact&&<p>{t("Вы изменили запрос. Создайте новое предложение или верните прежний текст.","Your request has changed. Request a new suggestion or restore the original text.")}</p>}
      <details><summary>{t("Происхождение предложения","Proposal provenance")}</summary>
        {request.skill && <p>{t("Навык","Skill")} v{request.skill.version} · {request.skill.sha256}</p>}
        <p>Job · {id}</p><p>SHA-256 · {proposal.proposal_sha256}</p><p>GGUF · {proposal.model_sha256}</p></details>
    </div>}
  </section>;
}
