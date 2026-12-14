import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { useLocalCopy } from "./socialTools";
import { detailProfile } from "./wanProfile";

type Props = {root: string; slug: string; packet: string; scene: string; disabled: boolean; attached: (sha: string) => void};

type State = {profile?: string | null; detail_free_mb?: number; configured: boolean; eligible: boolean; job_id: string | null; state: string | null;
  phase: string | null; prompt_id: string | null; take_sha256: string | null; reason: string | null};

export function DailyComfyTake(props: Props) {
  const t = useLocalCopy();
  const [opened, setOpened] = useState(false);
  return <details onToggle={event => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{t("Сгенерировать дубль", "Generate a take")}</summary>
    {opened && <ComfyForm {...props}/>}
  </details>;
}

function ComfyForm({root, slug, packet, scene, disabled, attached}: Props) {
  const t = useLocalCopy();
  const [detail, setDetail] = useState(false);
  const [rights, setRights] = useState("OWN");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const path = root + "/assembly/comfy";
  const job = useQuery({queryKey: ["daily-comfy", root, packet, scene], retry: false,
    queryFn: ({signal}) => api<State>(path + "?" + new URLSearchParams({packet_sha256:packet, scene_id:scene}),
      "GET", undefined, {signal}),
    refetchInterval: query => ["QUEUED", "LEASED", "RUNNING", "WAITING_RESOURCE", "RETRY_SCHEDULED"]
      .includes(query.state.data?.state ?? "") ? 3000 : false});
  const {refetch} = job;
  const submit = useMutation({retry:false, mutationFn: () => api<State>(path, "POST", {
    packet_sha256:packet, scene_id:scene, provider:"COMFYUI_LOCAL",
    ...(detail ? {profile:detailProfile} : {}), rights, evidence:evidence.trim(), confirmed,
  }), onSettled: () => refetch()});
  const row = job.data;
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
      <p>{t("ID ComfyUI", "ComfyUI ID")} <code>{row.prompt_id}</code></p>
      {row.reason && <small>{row.reason}</small>}
      <Link to={"/queue?" + new URLSearchParams({account:slug, job:row.job_id})}>
        {t("Открыть это задание в очереди", "Open this job in Queue")}
      </Link>
      {ready && <button type="button" disabled={disabled} onClick={() => attached(ready)}>
        {t("Выбрать дубль для сборки", "Use this take in the edit")}</button>}
    </>}
    {row && !row.job_id && (!row.eligible ? <p>{t("Для этой сцены доступен импорт готового дубля.",
      "This shot supports importing a finished take.")}</p> : !row.configured ? <p>{t(
      "Для генерации настройте локальный ComfyUI и GPU-воркер Factory.", "Configure local ComfyUI and the Factory GPU worker to generate.")}</p> :
      <fieldset disabled={disabled || submit.isPending || job.isError}>
        <legend>{t("Исполнитель", "Provider")}</legend>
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
        <label>{t("Основание для использования в монтаже", "Permission for editing")}
          <input value={evidence} maxLength={300} onChange={event => { setEvidence(event.target.value); setConfirmed(false); }}/></label>
        <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)}/>
          {t(" Подтверждаю право на локальную генерацию и монтаж вымышленного дубля.",
             " I hold the rights to generate and edit this fictional take locally.")}</label>
        <button type="button" disabled={!confirmed || !evidence.trim() || submit.isPending}
          onClick={() => submit.mutate()}>{t("Поставить генерацию в очередь", "Queue generation")}</button>
      </fieldset>)}
    {job.isError && <button type="button" onClick={() => void refetch()}>{t("Обновить статус", "Refresh status")}</button>}
  </div>;
}
