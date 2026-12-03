import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import { Button, Field } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Choice = {digest:string; role:string; media:string};
interface Options { packet_sha256:string; shots:{number:number;options:Choice[]}[] }
interface Receipt { sha256:string; size_bytes:number; audio:"silent_aac"|"recorded_narration" }
interface Assembly { job_id:string|null; state:string|null; receipt?:Receipt|null; error_code?:string|null }
export interface PreparedSource {file:File; sha256:string}
interface Props { root:string; slug:string; onUse:(source:PreparedSource)=>void; canUse:boolean }
const active = (state?: string | null) => !!state && ["QUEUED","LEASED","RUNNING","WAITING_RESOURCE","RETRY_SCHEDULED"].includes(state);
const retryable = (state?: string | null) => !!state && ["FAILED","CANCELLED","DEAD_LETTER"].includes(state);

export function DailyAssembly(props: Props) {
  const t=useLocalCopy(), [visited,setVisited]=useState(false);
  return <details onToggle={e=>{if(e.currentTarget.open)setVisited(true);}}>
    <summary>{t("Собрать ролик из референсов","Edit a video from references")}</summary>
    {visited && <AssemblyForm {...props}/>}
  </details>;
}

function AssemblyForm({root,slug,onUse,canUse}:Props) {
  const t=useLocalCopy(), form=useId(), lock=useRef(false);
  const options=useQuery({queryKey:["daily-cut-options",root],retry:false,
    queryFn:({signal})=>api<Options>(root+"/assembly-options","GET",undefined,{signal})});
  const job=useQuery({queryKey:["daily-cut",root],retry:false,
    queryFn:({signal})=>api<Assembly>(root+"/assembly","GET",undefined,{signal}),
    refetchInterval:q=>active(q.state.data?.state)?2000:false});
  const [choices,setChoices]=useState<Record<number,string>>({});
  const [pushIn,setPushIn]=useState<Record<number,boolean>>({});
  const [wav,setWav]=useState<File|null>(null), [rights,setRights]=useState<"OWN"|"LICENSED">("OWN");
  const [evidence,setEvidence]=useState(""), [confirmed,setConfirmed]=useState(false);
  const [importing,setImporting]=useState(false), [problem,setProblem]=useState("");
  const [rightsForJob,setRightsForJob]=useState<string|null>(null);
  const reviewLock=useRef(false);
  const transfer=useRef<AbortController|null>(null);
  const submitting=useRef<AbortController|null>(null);
  const mayUse=useRef(canUse);
  useLayoutEffect(()=>{
    mayUse.current=canUse;
    if(!canUse && transfer.current){transfer.current.abort();setImporting(false);}
  },[canUse]);
  useEffect(()=>()=>{transfer.current?.abort();submitting.current?.abort();},[]);
  const shots=options.data?.shots??[];
  const selected=shots.map(s=>choices[s.number]);
  const complete=shots.length>0 && shots.every(s=>s.options.some(o=>o.digest===choices[s.number]));
  const submit=useMutation({retry:false,mutationFn:async()=>{
    const data=options.data;
    if(!data || !complete || !confirmed || (wav && !evidence.trim())) throw new Error(t("Проверьте выбор кадров и права.","Check your selected media and rights."));
    const control=new AbortController(); submitting.current=control;
    let narration;
    if(wav) {
      const reference=await api<{digest:string}>(`/api/accounts/${encodeURIComponent(slug)}/creative-library/references?media=audio&rights=${rights}`,
        "POST",undefined,{raw:wav,signal:control.signal});
      narration={digest:reference.digest,rights,evidence:evidence.trim()};
    }
    await api(root+"/assembly","POST",{packet_sha256:data.packet_sha256,choices:selected,confirmed:true,
      push_in_shots:data.shots.filter(s=>pushIn[s.number] && s.options.some(o=>o.digest===choices[s.number] && o.media==="image")).map(s=>s.number),
      ...(retryable(job.data?.state)?{previous_job_id:job.data?.job_id}:{}),
      ...(narration?{narration}:{})},{signal:control.signal});
  },onSettled:async()=>{try {if(!submitting.current?.signal.aborted)await job.refetch();} finally {submitting.current=null;lock.current=false;}}});
  const record=job.data, running=active(record?.state);
  const disabled=submit.isPending||running||job.isError||!record;
  const receipt=record?.receipt;
  const ready=record?.state==="COMPLETED" && !!record.job_id && !!receipt;
  const url=(kind:string)=>root+"/assembly/"+kind+"?job_id="+encodeURIComponent(record?.job_id??"");
  const review = useMutation({retry:false,mutationFn:async()=>{
    if(!ready || !receipt || !record.job_id || rightsForJob!==record.job_id) throw new Error(t("Подтвердите права.","Confirm your rights."));
    return api<{run_id:string;item_id:string}>(root+"/assembly/review","POST",{
      job_id:record.job_id,sha256:receipt.sha256,rights_confirmed:true,
      audio_intent:receipt.audio==="silent_aac"?"INTENTIONAL_SILENCE":"AUDIBLE",
    });
  },onSettled:()=>{reviewLock.current=false;}});
  async function useCut() {
    if(transfer.current||!ready||!receipt)return;
    const control=new AbortController(); transfer.current=control; setImporting(true); setProblem("");
    try {
      const result=await fetch(url("video"),{signal:AbortSignal.any([control.signal,AbortSignal.timeout(120_000)]),cache:"no-store"});
      if(!result.ok)throw new Error(t("Сборка больше не доступна.","This edit is no longer available."));
      const bytes=await result.arrayBuffer();
      const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
      if(bytes.byteLength!==receipt.size_bytes||hash!==receipt.sha256)throw new Error(t("Файл отличается от квитанции.","The file differs from its receipt."));
      if(mayUse.current && !control.signal.aborted) onUse({file:new File([bytes],"reference-cut.mp4",{type:"video/mp4"}),sha256:hash});
    } catch(e) {if(!control.signal.aborted)setProblem(errorMessage(e));}
    finally{transfer.current=null;if(!control.signal.aborted)setImporting(false);}
  }
  return <div className="stack-sm">
    <p>{t("Для каждой сцены выберите своё изображение или видео. Локальный монтаж использует тайминг раскадровки.","Choose an image or video you can use for each shot. The local edit follows the storyboard timing.")}</p>
    {options.isLoading && <span role="status">{t("Загрузка кадров…","Loading shot sources…")}</span>}
    {options.error && <p role="alert">{errorMessage(options.error)}</p>}
    {shots.map(shot=><Field key={shot.number} htmlFor={form+"-"+shot.number} label={t("Сцена","Shot")+" "+shot.number}>
      <select className="input" id={form+"-"+shot.number} disabled={disabled||!shot.options.length}
        value={choices[shot.number]??""} onChange={e=>{
          setChoices({...choices,[shot.number]:e.target.value});setPushIn({...pushIn,[shot.number]:false});setConfirmed(false);
        }}>
        <option value="">{shot.options.length?t("Выберите кадр","Choose a source"):t("Нет подходящего референса","No eligible reference")}</option>
        {shot.options.map(o=><option key={o.digest} value={o.digest}>{o.role} · {o.media} · {o.digest.slice(0,12)}</option>)}
      </select>
      {shot.options.some(o=>o.digest===choices[shot.number] && o.media==="image") &&
        <label><input type="checkbox" checked={!!pushIn[shot.number]} disabled={disabled}
          onChange={e=>{setPushIn({...pushIn,[shot.number]:e.target.checked});setConfirmed(false);}}/>
          {" "}{t(`Плавно приблизить изображение в сцене ${shot.number} (1,25×)`,`Zoom in on shot ${shot.number} (1.25×)`)}</label>}
    </Field>)}
    {shots.some(s=>!s.options.length) && <p>{t("Для будущего задания сохраните в Creative Library версию раскадровки с подходящим референсом для каждой сцены.",
      "For a new assignment, save a storyboard version in Creative Library with an eligible reference for every shot.")}</p>}
    <label className="field">{t("Запись диктора (WAV, необязательно)","Narration recording (optional WAV)")}
      <input type="file" accept=".wav,audio/wav" disabled={disabled} onChange={e=>{
        const file=e.currentTarget.files?.[0]??null;setConfirmed(false);setProblem("");
        if(file && file.size>4*1024*1024){e.currentTarget.value="";setWav(null);setProblem(t("WAV должен быть не более 4 МиБ.","WAV must be at most 4 MiB."));}
        else setWav(file);
      }}/></label>
    {wav && <><label>{t("Права на озвучку","Narration rights")}
      <select className="input" value={rights} disabled={disabled} onChange={e=>{setRights(e.target.value as typeof rights);setConfirmed(false);}}>
        <option value="OWN">{t("Собственная запись","Owned recording")}</option><option value="LICENSED">{t("По лицензии","Licensed recording")}</option></select></label>
      <label>{t("Основание использования записи","Basis for using this recording")}
        <input className="input" maxLength={100} value={evidence} disabled={disabled} onChange={e=>{setEvidence(e.target.value);setConfirmed(false);}}/></label></>}
    <label><input type="checkbox" checked={confirmed} disabled={disabled||!complete}
      onChange={e=>setConfirmed(e.target.checked)}/>{t(" Разрешаю локальный монтаж выбранных материалов."," I have permission to edit the selected material locally.")}</label>
    <div><Button disabled={disabled||!complete||!confirmed||!!(wav&&!evidence.trim())} onClick={()=>{
      if(lock.current)return;lock.current=true;submit.mutate();
    }}>{retryable(record?.state)?t("Повторить локальную сборку","Retry the local edit"):t("Собрать 15-секундное видео","Render 15-second video")}</Button></div>
    {record?.state && <p role="status">{t("Состояние сборки","Edit status")} · {record.state} {record.error_code}</p>}
    {(submit.error||job.error) && <p role="alert">{errorMessage(submit.error??job.error)}</p>}
    {(job.isError||options.isError) && <Button variant="ghost" onClick={()=>{void job.refetch();void options.refetch();}}>
      {t("Обновить сведения","Refresh details")}</Button>}
    {problem && <p role="alert">{problem}</p>}
    {ready && <div className="btn-row">
      <a download href={url("video")}>{t("Скачать видео","Download video")}</a>
      <a download href={url("receipt")}>{t("Квитанция сборки","Edit receipt")}</a>
      {canUse && <Button disabled={importing} onClick={()=>void useCut()}>{t("Использовать в Ingest","Use in Ingest")}</Button>}
    </div>}
    {ready && canUse && !review.data && <div className="stack-sm">
      <label><input type="checkbox" checked={rightsForJob===record.job_id} disabled={review.isPending}
        onChange={event=>setRightsForJob(event.target.checked?record.job_id:null)}/>
        {" "}{receipt.audio==="silent_aac"
          ?t("Подтверждаю права на весь ролик и намеренную тишину.","I confirm rights to the whole video and that the silence is intentional.")
          :t("Подтверждаю права на весь ролик, включая звуковую дорожку.","I confirm rights to the whole video, including its audio track.")}</label>
      <div><Button disabled={review.isPending||rightsForJob!==record.job_id} onClick={()=>{
        if(reviewLock.current)return;
        reviewLock.current=true;
        review.mutate();
      }}>{t("Весь ролик в Review","Send whole video to Review")}</Button></div>
    </div>}
    {review.error && <p role="alert">{errorMessage(review.error)}</p>}
    {review.data && <Link to={"/a/"+encodeURIComponent(slug)+"/review?run="+review.data.run_id+"&clip="+review.data.item_id}>
      {t("Открыть весь ролик в Review","Open whole video in Review")}</Link>}
  </div>;
}
