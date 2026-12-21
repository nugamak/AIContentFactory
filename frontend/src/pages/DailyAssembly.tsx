import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, ApiError, downloadEditSource, errorMessage } from "../api/client";
import type { JobState } from "../api/types";
import { Button, Field } from "../components/primitives";
import { useI18n } from "../i18n";
import { useLocalCopy } from "./socialTools";
import { socialPath } from "./socialTypes";
import { DailyPartnerBanner, validBanner, type BannerDraft, type BannerGrant } from "./DailyPartnerBanner";
import { DailyReturnedTake } from "./DailyReturnedTake";
import { DailyEditWorkflow, type EditPin } from "./DailyEditWorkflow";
import { DailyMotion, type MotionOffer } from "./DailyMotion";
import { DailyComfyTake } from "./DailyComfyTake";
import { DailyShotVoice, type SavedSpeech } from "./DailyShotVoice";
import { LocalEditPreflight, readyLocalEdit, type LocalEditQuote } from "./DailyTemplateLaunch";

type Choice = {digest:string; retake_of_sha256?:string; role:string; media:string; provider?:string; grant_sha256?:string};
type Grant = {digest:string; rights:"OWN"|"LICENSED"; evidence:string};
type TakeLine = Grant & {scene_id:string;visual_sha256:string;push_in:boolean;caption:string};
type LineDraft = {file?:File; grant?:Grant;rights:"OWN"|"LICENSED";evidence:string;caption:string};
type CaptionPosition = "top"|"middle"|"bottom";
interface Edition {job_id:string; cadence?:"wan-5-to-24/1"; entry_id?:string; current_entry?:boolean; narration:Grant|null; partner_banner?:BannerGrant;
  caption_position?:CaptionPosition; takes:Record<string,{digest:string;push_in:boolean;line:TakeLine|null}>}
interface Options { packet_sha256:string; motion?:MotionOffer; dimensions?:[number,number]; source_timeline_available?:boolean; template_preflight?:LocalEditQuote;
  shots:{number:number;scene_id:string;direction_sha256:string;prompt:string;options:Choice[];
  speech?:SavedSpeech;saved_dialogue?:string}[];history?:Edition[] }
interface Segment {
  scene_id:string; action:"reuse"|"encode"; job_id:string; read_from_job:string|null; sha256:string; source_sha256:string
}
interface Receipt {
  workflow?:EditPin;
  frames?:{scene_id:string;shot:number;sha256:string}[];
  segments?:Segment[]; sha256:string; size_bytes:number; audio:"silent_aac"|"recorded_narration"|"take_dialogue_mix";
  partner_banner?:{sha256:string;start_s:number;end_s:number} }
interface Assembly { job_id:string|null; state:JobState|"NOT_STARTED"|null; receipt?:Receipt|null; error_code?:string|null }
export interface PreparedSource {file:File; sha256:string}
interface Props { root:string; slug:string; onUse:(source:PreparedSource)=>void; canUse:boolean;canReview:boolean; localTemplate?:boolean }
const active = (state?: string | null) => !!state && ["QUEUED","LEASED","RUNNING","WAITING_RESOURCE","RETRY_SCHEDULED"].includes(state);
const retryable = (state?: string | null) => !!state && ["FAILED","CANCELLED","DEAD_LETTER"].includes(state);

// Compare with the restored edition, never with the latest job for this account.
// This is an edit estimate. Only the worker can verify the encoder and cached bytes.
function changedCaptions(
  saved:Edition, shots:Options["shots"], choices:Record<string,string>, pushIn:Record<string,boolean>,
  lines:Record<string,LineDraft>, bed:Grant|null, banner:BannerDraft|null, position:CaptionPosition,
) {
  if (!saved.current_entry || saved.narration?.digest !== bed?.digest ||
      (saved.caption_position ?? "bottom") !== position || banner?.file) return null;
  const before = saved.partner_banner;
  if (Boolean(before) !== Boolean(banner) ||
      (["digest","rights","evidence","start_s","end_s","motion","width_percent","color_recipe"] as const)
        .some(field => before?.[field] !== banner?.[field])) return null;
  const changed:number[] = [];
  for (const {scene_id:id,number} of shots) {
    const take = saved.takes[id], line = lines[id];
    if (!take || take.digest !== choices[id] || take.push_in !== !!pushIn[id] ||
        line?.file || !!line !== !!take.line || line?.grant?.digest !== take.line?.digest ||
        line?.rights !== take.line?.rights || line?.evidence !== take.line?.evidence) return null;
    if (line?.caption !== take.line?.caption) changed.push(number);
  }
  return changed;
}

function SegmentSummary({job,receipt}:{job:string;receipt:Receipt}) {
  const t=useLocalCopy();
  const {frames,segments}=receipt;
  if (!frames?.length || !segments || frames.length !== segments.length) return null;
  const reused:number[]=[], encoded:number[]=[];
  for (const [i,frame] of frames.entries()) {
    const row=segments[i];
    if (!row || row.scene_id!==frame.scene_id || row.job_id!==job || row.source_sha256!==frame.sha256 ||
        !/^[0-9a-f]{64}$/.test(row.sha256)) return null;
    if (row.action==="reuse" && row.read_from_job && row.read_from_job!==job) reused.push(frame.shot);
    else if (row.action==="encode" && row.read_from_job===null) encoded.push(frame.shot);
    else return null;
  }
  return <p className="muted" data-testid="edit-segments">
    {t("Видеосегменты сборки","Video segments in this edit")} · {receipt.sha256.slice(0,12)}
    {reused.length>0 && <> · {t("из кэша","reused")} {reused.join(", ")}</>}
    {encoded.length>0 && <> · {t("закодированы","encoded")} {encoded.join(", ")}</>}
  </p>;
}

function EditSourceDownload({path, filename, label}: {path: string; filename: string; label: string}) {
  const t = useLocalCopy();
  const activeRequest = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useLayoutEffect(() => () => activeRequest.current?.abort(), []);
  async function download() {
    if (activeRequest.current) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setBusy(true);
    setProblem("");
    try {
      await downloadEditSource(path, filename,
        AbortSignal.any([controller.signal, AbortSignal.timeout(120_000)]));
    } catch (error) {
      if (!controller.signal.aborted) setProblem(error instanceof ApiError && error.code === "CUT_TIMELINE_SHOT_BOUNDARY"
        ? t("Сборку нельзя точно разделить по сценам. Скачайте обычный OTIOZ.",
            "This edit cannot be split exactly at its shot boundaries. Download the standard OTIOZ.")
        : errorMessage(error));
    } finally {
      activeRequest.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <div>
    <Button variant="ghost" disabled={busy} onClick={() => void download()}>
      {label}
    </Button>
    {problem && <p role="alert">{t("Не удалось скачать комплект.", "Could not download the editing bundle.")} {problem}</p>}
  </div>;
}

export function DailyAssembly(props: Props) {
  const t=useLocalCopy(), [visited,setVisited]=useState(false);
  return <details onToggle={e=>{if(e.currentTarget.open)setVisited(true);}}>
    <summary>{t("Собрать ролик из референсов","Edit a video from references")}</summary>
    {visited && <AssemblyForm key={props.root} {...props}/>}
  </details>;
}

function AssemblyForm({root,slug,onUse,canUse,canReview,localTemplate}:Props) {
  const t=useLocalCopy(), form=useId(), lock=useRef(false);
  const {t:messages}=useI18n();
  const cache=useQueryClient();
  const [observedId,setObservedId]=useState<string|null>(null);
  const options=useQuery({queryKey:["daily-cut-options",root],retry:false,
    queryFn:({signal})=>api<Options>(root+"/assembly-options","GET",undefined,{signal})});
  const job=useQuery({queryKey:["daily-cut",root,observedId],retry:false,
    queryFn:({signal})=>api<Assembly>(root+"/assembly"+(observedId?"?job_id="+encodeURIComponent(observedId):""),"GET",undefined,{signal}),
    refetchInterval:q=>active(q.state.data?.state)?2000:false});
  const [choices,setChoices]=useState<Record<string,string>>({});
  const [pushIn,setPushIn]=useState<Record<string,boolean>>({});
  const [local,setLocal]=useState<Record<string,LineDraft>>({});
  const [bed,setBed]=useState<Grant|null>(null);
  const [banner,setBanner]=useState<BannerDraft|null>(null);
  const [captionPosition,setCaptionPosition]=useState<CaptionPosition>("bottom");
  const [edition,setEdition]=useState("");
  const [inputVersion,setInputVersion]=useState(0);
  const [wav,setWav]=useState<File|null>(null), [rights,setRights]=useState<"OWN"|"LICENSED">("OWN");
  const [evidence,setEvidence]=useState("");
  const [confirmedPacket,setConfirmedPacket]=useState<string|null>(null);
  const [importing,setImporting]=useState(false), [problem,setProblem]=useState("");
  const [rightsForJob,setRightsForJob]=useState<string|null>(null);
  const [reviewConsentPacket,setReviewConsentPacket]=useState<string|null>(null);
  const [queuedThroughReview,setQueuedThroughReview]=useState(false);
  const reviewLock=useRef(false);
  const transfer=useRef<AbortController|null>(null);
  const submitting=useRef<AbortController|null>(null);
  const mayUse=useRef(canUse);
  useLayoutEffect(()=>{
    mayUse.current=canUse;
    if(!canUse && transfer.current){transfer.current.abort();setImporting(false);}
  },[canUse]);
  useEffect(()=>()=>{transfer.current?.abort();submitting.current?.abort();},[]);
  const packet=options.data?.packet_sha256;
  const quote=options.data?.template_preflight;
  const startBlocked=!!localTemplate && (options.isFetching || !readyLocalEdit(quote));
  const confirmed=!!packet && confirmedPacket===packet;
  const sendToReview=!!packet && reviewConsentPacket===packet;
  const record=job.data, running=active(record?.state), manualRetry=retryable(record?.state);
  const savedEdition=options.data?.history?.find(h=>h.job_id===edition);
  const savedBannerUrl = savedEdition?.entry_id && banner?.digest && savedEdition.partner_banner?.digest === banner.digest
    ? socialPath(slug)+"/daily/entries/"+encodeURIComponent(savedEdition.entry_id)+"/assembly/banner.png?job_id="+encodeURIComponent(savedEdition.job_id)
    : undefined;
  const shots=options.data?.shots??[];
  const selected=shots.map(s=>choices[s.scene_id]);
  const complete=shots.length>0 && shots.every(s=>s.options.some(o=>o.digest===choices[s.scene_id]));
  const alternate = shots.find(s => s.number===2 && s.options.some(o =>
    o.digest===choices[s.scene_id] && !!o.retake_of_sha256 && o.retake_of_sha256!==o.digest));
  const savedLine = alternate && savedEdition?.current_entry ? savedEdition.takes[alternate.scene_id]?.line : null;
  const keepCadence=savedEdition?.cadence && complete && shots.every(s=>
    savedEdition.takes[s.scene_id]?.digest===choices[s.scene_id] ||
    (savedEdition.current_entry && s===alternate && !!savedEdition.takes[s.scene_id] &&
      s.options.some(o=>o.digest===choices[s.scene_id] && o.retake_of_sha256===savedEdition.takes[s.scene_id]?.digest))
  ) ? savedEdition.cadence : undefined;
  const captionEdits=savedEdition && complete && !wav && !running && !options.isError && !options.isFetching &&
    !job.isError && record?.job_id===edition && record.receipt
    ? changedCaptions(savedEdition,shots,choices,pushIn,local,bed,banner,captionPosition) : null;
  const canSendAutomatically=!localTemplate && canReview && !savedEdition?.current_entry && complete && !wav && !bed && shots.every(s => {
    const line=local[s.scene_id];
    return s.options.some(o=>o.role==="returned_take" && o.digest===choices[s.scene_id]) &&
      !!s.saved_dialogue && line?.caption.trim()===s.saved_dialogue && !!line.evidence.trim() && !!(line.file || line.grant);
  });
  const automatic=canSendAutomatically && !manualRetry && sendToReview;
  function resetConfirmations() {
    setConfirmedPacket(null);
    setReviewConsentPacket(null);
  }
  function restoreLayers(saved:Edition) {
    setBanner(saved.partner_banner ?? null);
    setCaptionPosition(saved.caption_position ?? "bottom");
    resetConfirmations();
    setRightsForJob(null);
  }
  function restore(value:string) {
    const saved=options.data?.history?.find(h=>h.job_id===value);
    if(!saved)return;
    restoreLayers(saved);
    if(saved.current_entry) {
      setObservedId(saved.job_id);
      setQueuedThroughReview(false);
    }
    setEdition(value);setBed(saved.narration);setWav(null);setInputVersion(v=>v+1);
    const entries=Object.entries(saved.takes);
    setChoices(Object.fromEntries(entries.map(([id,take])=>[id,take.digest])));
    setPushIn(Object.fromEntries(entries.map(([id,take])=>[id,take.push_in])));
    setLocal(Object.fromEntries(entries.flatMap(([id,take])=>take.line?[[id,{...take.line,grant:take.line}]]:[])));
  }
  function lineChange(id:string,patch:Partial<LineDraft>) {
    setLocal(current=>({...current,[id]:{rights:"OWN",evidence:"",caption:"",...current[id],...patch}}));resetConfirmations();
  }
  function clearLine(id:string) {
    setLocal(current=>Object.fromEntries(Object.entries(current).filter(([key])=>key!==id)));resetConfirmations();
  }
  const submit=useMutation({retry:false,mutationFn:async(throughReview:boolean)=>{
    const data=options.data;
    if(!data || startBlocked || !complete || !confirmed || !validBanner(banner) || (wav && !evidence.trim())) throw new Error(t("Проверьте исполнителя, выбор кадров и права.","Check the provider, selected media and rights."));
    const control=new AbortController(); submitting.current=control;
    let narration=bed;
    if(wav) {
      const reference=await api<{digest:string}>(`/api/accounts/${encodeURIComponent(slug)}/creative-library/references?media=audio&rights=${rights}`,
        "POST",undefined,{raw:wav,signal:control.signal});
      narration={digest:reference.digest,rights,evidence:evidence.trim()};
    }
    const lines:TakeLine[]=[];
    for(const shot of shots) {
      const id=shot.scene_id,draft=local[id];
      if(!draft)continue;
      let digest=draft.grant?.digest;
      if(draft.file)digest=(await api<{digest:string}>(`/api/accounts/${encodeURIComponent(slug)}/creative-library/references?media=audio&rights=${draft.rights}`,
        "POST",undefined,{raw:draft.file,signal:control.signal})).digest;
      if(!digest||!draft.evidence.trim())throw new Error(t("Укажите запись и права на реплику.","Select a recording and enter its rights basis."));
      lines.push({scene_id:id,visual_sha256:choices[id]!,push_in:!!pushIn[id],caption:draft.caption,digest,rights:draft.rights,evidence:draft.evidence});
    }
    let partner: BannerGrant | undefined;
    if (banner) {
      const {file, digest: savedDigest, ...grant} = banner;
      const digest = file ? (await api<{digest:string}>(`/api/accounts/${encodeURIComponent(slug)}/creative-library/references?media=image&rights=${grant.rights}`,
        "POST",undefined,{raw:file,signal:control.signal})).digest : savedDigest;
      if (!digest) throw new Error(t("Выберите баннер PNG.", "Choose a banner PNG."));
      partner={...grant,digest};
    }
    const body={packet_sha256:data.packet_sha256,choices:selected,confirmed:true,lines,
      ...(keepCadence ? {cadence:keepCadence} : {}),
      ...(localTemplate && quote ? {preflight_sha256:quote.preflight_sha256} : {}),
      ...(partner ? {partner_banner:partner} : {}),
      ...(captionPosition !== "bottom" ? {caption_position:captionPosition} : {}),
      push_in_shots:data.shots.filter(s=>pushIn[s.scene_id] && s.options.some(o=>o.digest===choices[s.scene_id] && o.media==="image")).map(s=>s.number),
      ...(manualRetry?{previous_job_id:record?.job_id}:{}),
      ...(narration?{narration}:{})};
    if(throughReview) {
      const queued=await api<{assembly_job_id:string}>(root+"/approved-episode","POST",
        {...body,rights_confirmed:true},{signal:control.signal});
      setObservedId(queued.assembly_job_id);
      setQueuedThroughReview(true);
      void cache.invalidateQueries({queryKey:["daily-episodes",socialPath(slug)+"/daily"],exact:true});
    } else {
      const queued=await api<Assembly>(root+"/assembly","POST",body,{signal:control.signal});
      setObservedId(queued.job_id);
      setQueuedThroughReview(false);
    }
  },onSettled:async()=>{try {if(!submitting.current?.signal.aborted)await job.refetch();} finally {submitting.current=null;lock.current=false;}}});
  const {refetch: refreshOptions}=options;
  useEffect(()=>{
    if(record?.state==="COMPLETED")void refreshOptions();
  },[record?.state,record?.job_id,refreshOptions]);
  const disabled=submit.isPending||running||job.isError||!record;
  const receipt=record?.receipt;
  const ready=record?.state==="COMPLETED" && !!record.job_id && !!receipt;
  const assemblyError=submit.error??job.error;
  const staleQuote=assemblyError instanceof ApiError && ["CUT_TEMPLATE_PREFLIGHT_CHANGED","DAILY_TEMPLATE_EDIT_UNAVAILABLE","SOCIAL_FACTORY_STOPPED"].includes(assemblyError.code??"");
  const url=(kind:string)=>root+"/assembly/"+kind+"?job_id="+encodeURIComponent(record?.job_id??"");
  const review = useMutation({retry:false,mutationFn:async()=>{
    if(!ready || !receipt || !record.job_id || rightsForJob!==record.job_id) throw new Error(t("Подтвердите права.","Confirm your rights."));
    const result=await api<{run_id:string;item_id:string}>(root+"/assembly/review","POST",{
      job_id:record.job_id,sha256:receipt.sha256,rights_confirmed:true,
      audio_intent:receipt.audio==="silent_aac"?"INTENTIONAL_SILENCE":"AUDIBLE",
    });
    return {...result,job_id:record.job_id};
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
    {options.data?.motion && <DailyMotion key={options.data.packet_sha256+options.data.motion.prop_sha256}
      root={root} slug={slug} packet={options.data.packet_sha256} offer={options.data.motion} disabled={disabled}/>}
    <p>{t("Для каждой сцены выберите своё изображение или видео. Локальный монтаж использует тайминг раскадровки.","Choose an image or video you can use for each shot. The local edit follows the storyboard timing.")}</p>
    {localTemplate && <div>
      <LocalEditPreflight quote={quote}/>
      <Button variant="ghost" disabled={options.isFetching || submit.isPending} onClick={()=>{submit.reset();void refreshOptions();}}>
        {t("Повторить проверку монтажа","Recheck local edit")}
      </Button>
    </div>}
    {options.isLoading && <span role="status">{t("Загрузка кадров…","Loading shot sources…")}</span>}
    {options.error && <p role="alert">{errorMessage(options.error)}</p>}
    {savedEdition?.cadence && <p className="muted">{keepCadence
      ? t("Сохранено плавное движение внутри сцен (5 → 24 кадр/с).","Smooth motion within each shot is preserved (5 → 24 fps).")
      : t("После замены дубля ручная сборка использует обычную частоту без интерполяции.","Changing a take restores standard manual assembly without interpolation.")}</p>}
    {!!options.data?.history?.length && <label>{t("Восстановить выбор из сборки","Restore selections from an edit")}
      <select value={edition} disabled={disabled} onChange={e=>restore(e.target.value)}><option value="">{t("Выберите сборку","Choose an edit")}</option>
        {options.data.history.map(h=><option key={h.job_id}>{h.job_id}</option>)}</select></label>}
    {shots.map(shot=><Field key={shot.scene_id} htmlFor={form+"-"+shot.number} label={t("Сцена","Shot")+" "+shot.number}>
      <select className="input" id={form+"-"+shot.number} disabled={disabled||!shot.options.length}
        value={choices[shot.scene_id]??""} onChange={e=>{
          setChoices({...choices,[shot.scene_id]:e.target.value});setPushIn({...pushIn,[shot.scene_id]:false});clearLine(shot.scene_id);
        }}>
        <option value="">{shot.options.length?t("Выберите кадр","Choose a source"):t("Нет подходящего референса","No eligible reference")}</option>
        {shot.options.map(o=><option key={o.digest} value={o.digest}>{o.provider ?? o.role} · {o.media} · {o.digest.slice(0,12)}</option>)}
      </select>
      {options.data && shot.direction_sha256 && <DailyReturnedTake key={options.data.packet_sha256 + shot.scene_id}
        root={root} slug={slug} packet={options.data.packet_sha256} scene={shot.scene_id}
        direction={shot.direction_sha256} prompt={shot.prompt} disabled={disabled} refresh={refreshOptions}
        imported={shot.options.filter(o => o.grant_sha256)}/>}
      {!localTemplate && options.data && <DailyComfyTake key={options.data.packet_sha256 + ":comfy:" + shot.scene_id}
        root={root} slug={slug} packet={options.data.packet_sha256} scene={shot.scene_id} disabled={disabled}
        attached={sha => void refreshOptions().then(result => {
          if (!result.data?.shots.find(s => s.scene_id === shot.scene_id)?.options.some(o => o.digest === sha)) return;
          setChoices(current => ({...current, [shot.scene_id]:sha}));
          setPushIn(current => ({...current, [shot.scene_id]:false}));
          clearLine(shot.scene_id);
        })}/>}
      {shot.options.some(o=>o.digest===choices[shot.scene_id] && o.media==="image") &&
        <label><input type="checkbox" checked={!!pushIn[shot.scene_id]} disabled={disabled}
          onChange={e=>{setPushIn({...pushIn,[shot.scene_id]:e.target.checked});clearLine(shot.scene_id);}}/>
          {" "}{t(`Плавно приблизить изображение в сцене ${shot.number} (1,25×)`,`Zoom in on shot ${shot.number} (1.25×)`)}</label>}
      {shot===alternate && <div className="stack-sm" data-testid="wan-binding">
        <p>{t("Сцена 2 заменена. Третий исходный дубль связан с прежним кадром. Проверьте оба стыка и звук в новом Review.",
          "Shot 2 changed. The original third take depends on the earlier frame. Check both cuts and the audio in the new Review.")}</p>
        {savedLine && !local[shot.scene_id] && <button type="button" disabled={disabled}
          onClick={()=>lineChange(shot.scene_id,{...savedLine,grant:savedLine})}>
          {t("Привязать прежнюю реплику и субтитр","Rebind saved dialogue and caption")} · {savedLine.caption} · {savedLine.digest.slice(0,12)}
        </button>}
      </div>}
      {choices[shot.scene_id] && <details key={inputVersion+choices[shot.scene_id]!+!!pushIn[shot.scene_id]}>
        <summary>{t("Реплика выбранного дубля","Selected take dialogue")}</summary>
        {!localTemplate && options.data && shot.speech && <DailyShotVoice root={root} packet={options.data.packet_sha256}
          scene={shot.scene_id} speech={shot.speech} disabled={disabled}
          useLine={file => lineChange(shot.scene_id,{file,grant:undefined,rights:"OWN",evidence:"",caption:""})}/>}
        <input aria-label={t("Реплика WAV","Dialogue WAV")} type="file" accept=".wav" disabled={disabled}
          onChange={e=>{const file=e.target.files?.[0];if(file)lineChange(shot.scene_id,{file,grant:undefined});}}/>
        {local[shot.scene_id] && <><label>{t("Права на реплику","Dialogue rights")}<select disabled={disabled} value={local[shot.scene_id]!.rights}
          onChange={e=>lineChange(shot.scene_id,{rights:e.target.value as Grant["rights"]})}><option>OWN</option><option>LICENSED</option></select></label>
          <label>{t("Основание использования реплики","Dialogue rights basis")}<input disabled={disabled} value={local[shot.scene_id]!.evidence} maxLength={300}
            onChange={e=>lineChange(shot.scene_id,{evidence:e.target.value})}/></label>
          <label>{t("Субтитр на время реплики","Caption during dialogue")}<input disabled={disabled} maxLength={120} value={local[shot.scene_id]!.caption}
            onChange={e=>lineChange(shot.scene_id,{caption:e.target.value})}/></label>
          <button type="button" disabled={disabled} onClick={()=>clearLine(shot.scene_id)}>{t("Убрать реплику","Remove dialogue")}</button></>}
      </details>}
    </Field>)}
    {shots.some(s=>!s.options.length) && <p>{t("Для будущего задания сохраните в Creative Library версию раскадровки с подходящим референсом для каждой сцены.",
      "For a new assignment, save a storyboard version in Creative Library with an eligible reference for every shot.")}</p>}
    <label className="field">{t("Запись диктора (WAV, необязательно)","Narration recording (optional WAV)")}
      <input key={inputVersion} type="file" accept=".wav,audio/wav" disabled={disabled} onChange={e=>{
        const file=e.currentTarget.files?.[0]??null;resetConfirmations();setProblem("");
        if(file && file.size>4*1024*1024){e.currentTarget.value="";setWav(null);setProblem(t("WAV должен быть не более 4 МиБ.","WAV must be at most 4 MiB."));}
        else setWav(file);
      }}/></label>
    {bed && !wav && <button type="button" disabled={disabled} onClick={()=>{setBed(null);resetConfirmations();}}>
      {t("Убрать общий закадровый звук","Remove shared narration")} · {bed.digest.slice(0,12)}</button>}
    {wav && <><label>{t("Права на озвучку","Narration rights")}
      <select className="input" value={rights} disabled={disabled} onChange={e=>{setRights(e.target.value as typeof rights);resetConfirmations();}}>
        <option value="OWN">{t("Собственная запись","Owned recording")}</option><option value="LICENSED">{t("По лицензии","Licensed recording")}</option></select></label>
      <label>{t("Основание использования записи","Basis for using this recording")}
        <input className="input" maxLength={100} value={evidence} disabled={disabled} onChange={e=>{setEvidence(e.target.value);resetConfirmations();}}/></label></>}
    <DailyPartnerBanner key={inputVersion} value={banner} disabled={disabled} editLayers savedBannerUrl={savedBannerUrl}
      dimensions={options.data?.dimensions}
      onChange={next=>{setBanner(next ? {...next, color_recipe:"review-sdr-v1"} : null);resetConfirmations();setRightsForJob(null);}}/>
    <label className="field">{t("Положение субтитров реплик","Dialogue caption position")}
      <select className="input" value={captionPosition} disabled={disabled} onChange={e=>{
        setCaptionPosition(e.target.value as CaptionPosition);resetConfirmations();setRightsForJob(null);
      }}>
        <option value="top">{t("Сверху","Top")}</option><option value="middle">{t("По центру","Middle")}</option>
        <option value="bottom">{t("Снизу","Bottom")}</option>
      </select>
    </label>
    {savedEdition && <div><Button variant="ghost" disabled={disabled} onClick={()=>{
      restoreLayers(savedEdition);
    }}>{t("Отменить правки слоёв","Undo layer changes")}</Button></div>}
    {!!captionEdits?.length && <p className="muted" role="status" data-testid="edit-impact">
      {t("Исправлены субтитры в сценах","Captions changed in shots")} {captionEdits.join(", ")}.{" "}
      {t("Проверим кэш остальных сегментов и пересоберём видео со звуком. Исходные дубли и записи сохранятся. Внешние расходы 0 USD. Для новой версии потребуется Review.",
         "We’ll check the remaining segments for reuse and rebuild the video with audio. Source takes and recordings stay intact. External cost USD 0. The new version needs Review.")}
    </p>}
    <label><input type="checkbox" checked={confirmed} disabled={disabled||!complete||!validBanner(banner)}
      onChange={e=>setConfirmedPacket(e.target.checked?packet??null:null)}/>{t(" Разрешаю локальный монтаж выбранных материалов."," I have permission to edit the selected material locally.")}</label>
    {canSendAutomatically && !manualRetry && <label><input type="checkbox" checked={sendToReview} disabled={disabled}
      onChange={e=>setReviewConsentPacket(e.target.checked?packet??null:null)}/>{t(" Подтверждаю права на весь ролик, включая звук, и хочу передать его в Review после сборки.",
        " I confirm rights to the whole video, including its audio, and want to send it to Review after assembly.")}</label>}
    {manualRetry && record?.error_code==="CUT_DIALOGUE_TOO_LONG" && <p role="alert">
      {t("Одна из реплик длиннее своей сцены. Замените WAV на запись, которая укладывается в длительность сцены.",
        "A recording is longer than its shot. Replace the WAV with a recording that fits the shot duration.")}</p>}
    {manualRetry && record?.error_code==="CUT_CAPTION_PATH_TOO_LONG" && <p role="alert">
      {t("Windows не может открыть шрифт субтитров из-за длинного пути. Для папки данных Factory нужен более короткий путь.",
        "Windows cannot open the caption font because the path is too long. Use a shorter path for the Factory data folder.")}</p>}
    {manualRetry && record?.error_code==="CUT_CAPTION_FONT_INVALID" && <p role="alert">
      {t("Шрифт субтитров Inter не прошёл проверку. Восстановите шрифт из той же версии Factory.",
        "The Inter caption font failed verification. Restore the font from the same version of Factory.")}</p>}
    {manualRetry && <p>{t("Повторите локальную сборку. Когда ролик готов, подтвердите права и отправьте его в Review.",
      "Retry the local edit. When it is ready, confirm rights and send the video to Review.")}</p>}
    <div><Button disabled={disabled||startBlocked||!complete||!confirmed||!validBanner(banner)||!!(wav&&!evidence.trim())} onClick={()=>{
      if(lock.current)return;lock.current=true;submit.mutate(automatic);
    }}>{automatic?t("Собрать и передать в Review","Assemble and send to Review"):
      manualRetry?t("Повторить локальную сборку","Retry the local edit"):t("Собрать 15-секундное видео","Render 15-second video")}</Button></div>
    {queuedThroughReview && !manualRetry && <p role="status">{t("Прогресс сборки и ссылка на мастер появятся в разделе «Автоматические выпуски».",
      "Assembly progress and the master link are in Automatic episodes.")}</p>}
    {record?.state && <p role="status">{t("Состояние сборки","Edit status")} · {record.state==="NOT_STARTED"
      ? t("Не начата","Not started") : messages.enums.jobState[record.state]}</p>}
    {record?.error_code && <details><summary>{t("Код ошибки","Error code")}</summary>
      <code translate="no">{record.error_code}</code></details>}
    {assemblyError && <p role="alert">{staleQuote
      ? t("Проверка монтажа устарела. Проверьте исполнителя и стоимость заново.",
          "The edit check is stale. Check the provider and cost again.") : errorMessage(assemblyError)}</p>}
    {(job.isError||options.isError) && <Button variant="ghost" onClick={()=>{void job.refetch();void options.refetch();}}>
      {t("Обновить сведения","Refresh details")}</Button>}
    {problem && <p role="alert">{problem}</p>}
    {ready && receipt && record.job_id && <>
      {receipt.workflow && <p role="status">{t("Версия экспорта","Export version")} v{receipt.workflow.version} · AAC {receipt.workflow.audio_kbps} kb/s</p>}
      <DailyEditWorkflow key={record.job_id} slug={slug} root={root} job={record.job_id} sha={receipt.sha256}
        pin={receipt.workflow} disabled={disabled||review.isPending||importing} onJob={id=>{
          setObservedId(id);setQueuedThroughReview(false);setRightsForJob(null);resetConfirmations();
          void cache.invalidateQueries({queryKey:["daily-cut",root,id],exact:true});
        }}/>
    </>}
    {ready && receipt && <details key={record.job_id}>
      <summary>{t("Посмотреть готовую сборку", "Play the completed edit")}</summary>
      {record.job_id && <SegmentSummary job={record.job_id} receipt={receipt}/>}
      <p>{receipt.partner_banner
        ? t(`Баннер в готовом видео: ${receipt.partner_banner.start_s}–${receipt.partner_banner.end_s} с.`,
            `Banner in this video: ${receipt.partner_banner.start_s}–${receipt.partner_banner.end_s} s.`)
        : t("В этой сборке нет партнёрского баннера.", "This edit has no partner banner.")}</p>
      <video controls preload="none" style={{maxWidth:"100%",maxHeight:420}}
        aria-label={t("Предпросмотр готовой сборки","Completed edit preview")} src={url("video")+"&inline=true"}/>
    </details>}
    {ready && <div className="btn-row">
      <a download href={url("video")}>{t("Скачать видео","Download video")}</a>
      <a download href={url("receipt")}>{t("Квитанция сборки","Edit receipt")}</a>
      {record.job_id && <EditSourceDownload key={record.job_id} path={url("edit-source.zip")}
        filename={`edit-source-${record.job_id}.zip`}
        label={t("Скачать комплект для монтажа (ZIP)", "Download editing source bundle (ZIP)")}/>}
      {record.job_id && (receipt.audio === "recorded_narration" || receipt.audio === "take_dialogue_mix") && <>
        <EditSourceDownload key={record.job_id+":audio"} path={url("edit-source.zip")+"&include_audio_sources=true"}
          filename={`edit-source-audio-${record.job_id}.zip`}
          label={t("Скачать комплект с исходными WAV", "Download bundle with original WAVs")}/>
        {options.data?.source_timeline_available ? <>
          <EditSourceDownload key={record.job_id+":timeline"} path={url("edit-source.otioz")}
            filename={`edit-source-${record.job_id}.otioz`}
            label={t("Скачать OTIOZ с отдельными дорожками", "Download OTIOZ with separate audio tracks")}/>
          <EditSourceDownload key={record.job_id+":shot-media"} path={url("edit-source.otioz")+"&picture=shots"}
            filename={`edit-shots-${record.job_id}.otioz`}
            label={t("Скачать OTIOZ с видео по сценам", "Download OTIOZ with a video per shot")}/>
          <details className="stack-sm">
            <summary>{t("Как перенести монтаж в Kdenlive?", "How do I move the edit to Kdenlive?")}</summary>
            <p>{t("Скачайте OTIOZ с видео по сценам. В окне Factory.exe выберите «Перенос монтажа · OTIOZ» → «Распаковать OTIOZ». После перемещения папки выберите «Перепривязать OTIO».",
              "Download the OTIOZ with a video per shot. In the Factory.exe window select «Перенос монтажа · OTIOZ» → «Распаковать OTIOZ». If you moved the folder, use «Перепривязать OTIO».")}</p>
            <p>{t("Импортируйте полученный OTIO через OpenTimelineIO Import. Сверьте размер и частоту кадров в настройках проекта с профилем Factory. После экспорта проверьте MP4 в том же окне.",
              "Use OpenTimelineIO Import for the resulting OTIO. Match the project dimensions and frame rate to the Factory profile, then check the exported MP4 in the same window.")}</p>
          </details>
        </>
          : options.data?.source_timeline_available === false && <small>
            {t("Для экспорта OTIOZ нужна опция editing.", "The editing extra enables OTIOZ export.")}
          </small>}
      </>}
      {canUse && <Button disabled={importing} onClick={()=>void useCut()}>{t("Использовать в Ingest","Use in Ingest")}</Button>}
    </div>}
    {ready && canReview && !queuedThroughReview && review.data?.job_id!==record?.job_id && <div className="stack-sm">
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
    {review.data && review.data.job_id===record?.job_id && <Link to={"/a/"+encodeURIComponent(slug)+"/review?run="+review.data.run_id+"&clip="+review.data.item_id}>
      {t("Открыть весь ролик в Review","Open whole video in Review")}</Link>}
  </div>;
}
