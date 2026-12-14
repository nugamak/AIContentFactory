import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Props = {
  root: string; packet: string; scene: string; direction: string; disabled: boolean;
  refresh: () => Promise<unknown>; imported: {digest: string}[];
};
type Check = {discovery_only: boolean; observation: null | {
  job_id: string; model: string; prediction: string; plan_version: number; state: string;
  phase: string | null; reason: string | null; take_sha256: string | null;
}};
const active = (state?: string) => !!state && !["COMPLETED","FAILED","DEAD_LETTER","CANCELLED"].includes(state);

export function DailyPrediction(props: Props) {
  const t = useLocalCopy();
  const [open, setOpen] = useState(false);
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{t("Получить готовый дубль Replicate", "Retrieve a Replicate take")}</summary>
    {open && <Form {...props}/>}
  </details>;
}

function Form({root, packet, scene, direction, disabled, refresh, imported}: Props) {
  const t = useLocalCopy();
  const [prediction, setPrediction] = useState<string>();
  const [model, setModel] = useState<string>();
  const [rights, setRights] = useState("LICENSED");
  const [evidence, setEvidence] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const last = useRef("");
  const path = root + "/assembly/prediction";
  const status = useQuery({queryKey:["prediction", root, packet, scene], retry:false,
    queryFn:({signal}) => api<Check>(path + "?" + new URLSearchParams({packet_sha256:packet, scene_id:scene}),
      "GET", undefined, {signal}),
    refetchInterval: q => active(q.state.data?.observation?.state) ? 2500 : false});
  const row = status.data?.observation;
  const id = prediction ?? row?.prediction ?? "";
  const name = model ?? row?.model ?? "";
  const submit = useMutation({retry:false, mutationFn:() => api<Check>(path, "POST", {
    packet_sha256:packet, scene_id:scene, direction_sha256:direction, prediction:id.trim(), model:name.trim(),
    rights, evidence:evidence.trim(), confirmed, previous:row?.job_id ?? null,
  }), onSettled: async () => { setConfirmed(false); await status.refetch(); }});
  const digest = row?.take_sha256;
  useEffect(() => {
    if (digest && last.current !== digest) { last.current = digest; void refresh(); }
  }, [digest, refresh]);
  const available = !!digest && imported.some(o => o.digest === digest);
  const busy = active(row?.state);
  const valid = /^[a-z0-9]{1,64}$/.test(id.trim()) && /^[A-Za-z0-9_.-]{1,80}\/[A-Za-z0-9_.-]{1,80}$/.test(name.trim());
  return <div className="stack-sm">
    <p>{t("Только существующее задание с точным текстом этой сцены. Нужен NET-воркер. Одна проверка скачивает готовый MP4 до 4 МиБ с начала. Новая генерация не запускается.",
      "Use an existing prediction with this exact shot prompt. Requires a NET worker. One check downloads a ready MP4 up to 4 MiB from the start. No new generation.")}</p>
    <p className="faint">{t(
      "В Windows обычный ярлык запускает только CPU. Для сетевой проверки закройте студию и выберите Discovery в Factory.exe. Продолжатся сетевые задачи всех аккаунтов.",
      "On Windows the regular shortcut starts CPU only. For a network check, close the studio and select Discovery in Factory.exe. Network jobs for all accounts will resume.",
    )}</p>
    {row && <div role="status">
      <p>{row.model} · {row.prediction} · v{row.plan_version} · {row.state}</p>
      {busy ? t("Ожидаем результат проверки в очереди.", "Waiting for the queued check.") :
       row.phase === "PENDING" ? t("Провайдер ещё работает. Проверьте позже.", "Still processing at the provider. Check again later.") :
       available ? t("Дубль доступен в списке этой сцены.", "Take available in this shot’s list.") :
       digest ? t("Запрос завершён. Проверьте доступность дубля в списке.", "Check completed. Verify availability in the shot list.") :
       t("Дубль не получен.", "Take not retrieved.")}
      {row.reason === "RESULT_SHORTER_PATH_REQUIRED" && <p>{t("Сократите путь к папке данных Factory.", "Use a shorter Factory data path.")}</p>}
      {row.reason === "PREDICTION_PROMPT_MISMATCH" && <p>{t("Текст задания отличается от текста сцены.", "The input prompt does not match this shot.")}</p>}
      {row.reason === "RESULT_SIZE_INVALID" && <p>{t("Проверьте размер файла. Предел 4 МиБ.", "Check file size. The limit is 4 MiB.")}</p>}
      {row.reason && <code> {row.reason}</code>}
      {digest && <p><code>{digest}</code></p>}
    </div>}
    {(status.error || submit.error) && <p role="alert">{errorMessage(status.error ?? submit.error)}</p>}
    <Button variant="ghost" disabled={status.isFetching} onClick={() => void status.refetch()}>
      {t("Обновить локальный статус", "Refresh local status")}</Button>
    {status.data?.discovery_only && <p role="status">{t(
      "В режиме Discovery доступен только локальный статус. Для получения дубля нужен отдельный запуск с NET-воркером.",
      "Discovery mode only shows local status. Retrieval requires a separate session with a general NET worker.")}</p>}
    <fieldset className="stack-sm" disabled={disabled || status.data?.discovery_only || busy || status.isError || !status.data || submit.isPending}>
      <legend>Replicate</legend>
      <label>Prediction ID<input value={id} maxLength={64} onChange={e => { setPrediction(e.target.value); setConfirmed(false); }}/></label>
      <label>{t("Модель", "Model")}<input placeholder="owner/model" value={name} maxLength={161}
        onChange={e => { setModel(e.target.value); setConfirmed(false); }}/></label>
      <label>{t("Права на результат", "Result rights")}<select value={rights}
        onChange={e => {setRights(e.target.value); setConfirmed(false);}}><option>LICENSED</option><option>OWN</option></select></label>
      <label>{t("Основание для импорта", "Import permission")}<input maxLength={300} value={evidence}
        onChange={e => {setEvidence(e.target.value); setConfirmed(false);}}/></label>
      <label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>
        {t(" Подтверждаю принадлежность задания этому аккаунту, право на монтаж и отсутствие реальных людей в кадре.",
          " I confirm the prediction belongs to this account, I may edit it and no real people appear.")}</label>
      <Button disabled={!confirmed || !valid || !evidence.trim() || (!!digest && row?.prediction === id.trim())}
        onClick={() => submit.mutate()}>{t("Проверить и получить дубль", "Check and retrieve take")}</Button>
    </fieldset>
  </div>;
}
