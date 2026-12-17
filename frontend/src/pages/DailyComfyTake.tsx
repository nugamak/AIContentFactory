import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { useLocalCopy } from "./socialTools";
import { detailProfile } from "./wanProfile";

type Props = {root: string; slug: string; packet: string; scene: string; disabled: boolean; attached: (sha: string) => void};

type Retake = Omit<State, "retake"> & {
  offer:string; enabled:boolean; original_seed:number; seed:number; prompt:string;
};
type State = {retake?: Retake; prop_sha256?: string; profile?: string | null; detail_free_mb?: number; configured: boolean; eligible: boolean; job_id: string | null; state: string | null;
  phase: string | null; prompt_id: string | null; take_sha256: string | null; reason: string | null};

export function DailyComfyTake(props: Props) {
  const t = useLocalCopy();
  const [opened, setOpened] = useState(false);
  return <details onToggle={event => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{t("Сгенерировать дубль", "Generate a take")}</summary>
    {opened && <ComfyForm {...props}/>}
  </details>;
}

function MiddleVariant({root,slug,packet,scene,disabled,attached,variant,refresh}: Props & {
  variant:Retake; refresh:()=>void;
}) {
  const t = useLocalCopy();
  const [confirmed, setConfirmed] = useState(false);
  const submit = useMutation({retry:false, mutationFn: () => api<State>(root+"/assembly/comfy/retake","POST",
    {packet_sha256:packet, scene_id:scene, offer:variant.offer, confirmed}), onSettled:refresh});
  const ready = variant.state==="COMPLETED" && variant.phase==="ATTACHED" && variant.take_sha256;
  return <section className="stack-sm" data-testid="wan-retake">
    <strong>{t("Другой дубль второй сцены","Alternate second take")}</strong>
    <p>{t("Тот же сценарий. Wan использует кадры первой сцены и последний кадр прежней второй. Третий дубль сохранит прежнюю привязку. Проверьте стык на 10-й секунде.",
      "Same script. Wan uses frames from shot one and the original ending of shot two. Shot three retains its original sources. Check the cut at 10 seconds.")}</p>
    <small>Wan · 288 × 512 · 5 s · GPU · 0 USD · seed {variant.original_seed} → {variant.seed}</small>
    <details><summary>{t("Текст для Wan","Wan prompt")}</summary><p>{variant.prompt}</p></details>
    {variant.job_id ? <>
      <Link to={"/queue?"+new URLSearchParams({account:slug, job:variant.job_id})}>
        {t("Новый дубль в очереди","Alternate in Queue")}
      </Link>
      {ready ? <button type="button" disabled={disabled} onClick={()=>attached(ready)}>
        {t("Выбрать новый дубль","Select the alternate take")} · {ready.slice(0,12)}
      </button> : <p role="status">{variant.state} · {variant.reason ?? variant.phase}
        {variant.phase==="OUTCOME_UNKNOWN" && t(" Проверяем ответ по ID. Не отправляйте повторно.",
          " Checking the response by ID. Do not resubmit.")}</p>}
    </> : variant.enabled ? <fieldset disabled={disabled || submit.isPending}>
      <label><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/>
        {t("Подтверждаю права на эти кадры и разрешаю один новый дубль на локальной GPU.",
          "I confirm rights to these frames and allow one alternate take on the local GPU.")}</label>
      <button type="button" disabled={!confirmed} onClick={()=>submit.mutate()}>
        {t("Создать новый дубль сцены 2","Generate alternate shot 2")}
      </button>
    </fieldset> : <p>{t("Для нового дубля откройте Factory с исходным профилем «Локальная GPU».",
      "Open Factory with the original Local GPU profile to generate another take.")}</p>}
    {submit.error && <p role="alert">{errorMessage(submit.error)}</p>}
  </section>;
}

function ComfyForm({root, slug, packet, scene, disabled, attached}: Props) {
  const t = useLocalCopy();
  const [allowedProp, setAllowedProp] = useState<string>();
  const [detail, setDetail] = useState(false);
  const [rights, setRights] = useState("OWN");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const path = root + "/assembly/comfy";
  const job = useQuery({queryKey: ["daily-comfy", root, packet, scene], retry: false,
    queryFn: ({signal}) => api<State>(path + "?" + new URLSearchParams({packet_sha256:packet, scene_id:scene}),
      "GET", undefined, {signal}),
    refetchInterval: query => ["QUEUED", "LEASED", "RUNNING", "WAITING_RESOURCE", "RETRY_SCHEDULED"]
      .some(state=>state===query.state.data?.state || state===query.state.data?.retake?.state) ? 3000 : false});
  const {refetch} = job;
  const submit = useMutation({retry:false, mutationFn: () => api<State>(path, "POST", {
    packet_sha256:packet, scene_id:scene, provider:"COMFYUI_LOCAL",
    ...(job.data?.prop_sha256 && allowedProp === job.data.prop_sha256 ? {prop_sha256:allowedProp} : {}),
    ...(detail ? {profile:detailProfile} : {}), rights, evidence:evidence.trim(), confirmed,
  }), onSettled: () => refetch()});
  const row = job.data;
  const prop = row?.prop_sha256;
  const phase = row?.phase;
  const state = row?.state;
  const ready = phase === "ATTACHED" && row?.take_sha256;
  let status = t("Задание ещё не создано.", "No job has been queued.");
  if (state === "CANCELLED" && !ready) status = t("Ожидание отменено в Factory. Удалённая задача могла продолжиться.",
    "Waiting was cancelled in Factory. The provider may still finish its task.");
  else if (ready) status = t("Проверенный дубль добавлен к этой сцене.", "The verified take is attached to this shot.");
  else if (["FAILED", "DEAD_LETTER"].includes(state ?? "")) status = t("Дубль не прикреплён. Проверьте очередь и ComfyUI.",
    "No take was attached. Check Queue and ComfyUI.");
  else if (phase === "VERIFYING") status = t("Проверяем MP4.", "Verifying the MP4.");
  else if (phase === "RUNNING_REMOTE") status = t("ComfyUI выполняет задачу.", "ComfyUI is running the task.");
  else if (phase === "QUEUED_REMOTE" || phase === "ACCEPTED") status = t("ComfyUI принял задачу.", "ComfyUI accepted the task.");
  else if (phase === "SUBMITTING" || phase === "OUTCOME_UNKNOWN") status = t(
    "Проверяем исход отправки по ID. Повторной генерации не будет.", "Checking the submission by ID. Factory will not send it again.");
  else if (state === "WAITING_RESOURCE") status = t("Ожидание GPU или локального исполнителя.", "Waiting for GPU or the local service.");
  else if (row?.job_id) status = t("В очереди Factory.", "Queued in Factory.");

  return <div className="stack-sm">
    {job.isPending && <p role="status">{t("Читаем состояние задачи…", "Reading job status…")}</p>}
    {(job.error || submit.error) && <p role="alert">{errorMessage(job.error ?? submit.error)}</p>}
    {row?.job_id && <><p role="status">{status}</p>
      <p>ComfyUI · Wan · {row.profile === detailProfile ? "288 × 512" : "144 × 256"} · 5 s</p>
      {prop && <p>{t("Предмет · PNG", "Object · PNG")} <code style={{overflowWrap:"anywhere"}}>{prop}</code></p>}
      <p>{t("ID ComfyUI", "ComfyUI ID")} <code>{row.prompt_id}</code></p>
      {row.reason && <small>{row.reason}</small>}
      <Link to={"/queue?" + new URLSearchParams({account:slug, job:row.job_id})}>
        {t("Открыть это задание в очереди", "Open this job in Queue")}
      </Link>
      {ready && <button type="button" disabled={disabled} onClick={() => attached(ready)}>
        {t("Выбрать дубль для сборки", "Use this take in the edit")}</button>}
    </>}
    {row?.retake && <MiddleVariant key={row.retake.offer} {...{root,slug,packet,scene,disabled,attached}}
      variant={row.retake} refresh={()=>{void refetch();}}/>}
    {row && !row.job_id && (!row.eligible ? <p>{t("Для этой сцены доступен импорт готового дубля.",
      "This shot supports importing a finished take.")}</p> : !row.configured ? <p>{t(
      "Для генерации настройте локальный ComfyUI и GPU-воркер Factory.", "Configure local ComfyUI and the Factory GPU worker to generate.")}</p> :
      <fieldset disabled={disabled || submit.isPending || job.isError}>
        <legend>{t("Исполнитель", "Provider")}</legend>
        {prop && <div className="stack-sm">
          <strong>{t("Предмет из плана", "Object from the plan")}</strong>
          <small>{t("Wan возьмёт предмет с PNG и использует цель плана, место и действие сцены. Черты лица и реплика в запрос не войдут. Точное движение не гарантируется.",
            "Wan uses the PNG, plan goal, location and shot action. Facial traits and dialogue are omitted. Motion can vary.")}</small>
          <code style={{overflowWrap:"anywhere"}}>{prop}</code>
          <label><input type="checkbox" checked={allowedProp === prop} onChange={event => {
            setAllowedProp(event.target.checked ? prop : undefined); setConfirmed(false);
          }}/>{t(" Это мой рисунок предмета без реальных людей. Разрешаю использовать его в локальном Wan.",
            " I own this object image. It depicts no real people. Use it with local Wan.")}</label>
        </div>}
        <label>{t("Детализация дубля", "Take detail")} <select value={detail ? "detail" : "quick"}
          onChange={event => { setDetail(event.target.value === "detail"); setConfirmed(false); }}>
          <option value="quick">{t("Быстро · 144 × 256", "Fast · 144 × 256")}</option>
          {row.detail_free_mb && <option value="detail">{t("Детальнее · 288 × 512", "More detail · 288 × 512")}</option>}
        </select></label>
        <small>ComfyUI · Wan · 5 s · 5 fps</small>
        {detail && <small>{t(`Генерация займёт больше времени. Нужно ${row.detail_free_mb} МБ свободной видеопамяти.`,
          `Generation takes longer. Requires ${row.detail_free_mb} MB of free GPU memory.`)}</small>}
        <label>{t("Права на дубль", "Take rights")} <select value={rights} onChange={event => {
          setRights(event.target.value); setConfirmed(false);
        }}><option value="OWN">{t("Собственный", "Owned")}</option><option value="LICENSED">{t("По лицензии", "Licensed")}</option></select></label>
        <label>{t("Основание для использования дубля Wan в монтаже", "Permission for editing this Wan take")}
          <input value={evidence} maxLength={300} onChange={event => { setEvidence(event.target.value); setConfirmed(false); }}/></label>
        <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)}/>
          {t(" Подтверждаю право на локальную генерацию и монтаж вымышленного дубля.",
             " I hold the rights to generate and edit this fictional take locally.")}</label>
        <button type="button" disabled={!confirmed || !evidence.trim() || submit.isPending || (!!prop && prop !== allowedProp)}
          onClick={() => submit.mutate()}>{t("Поставить генерацию в очередь", "Queue generation")}</button>
      </fieldset>)}
    {job.isError && <button type="button" onClick={() => void refetch()}>{t("Обновить статус", "Refresh status")}</button>}
  </div>;
}
