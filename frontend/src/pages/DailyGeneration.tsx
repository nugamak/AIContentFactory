import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Props = {
  root: string; packet: string; scene: string; direction: string; prompt: string;
  disabled: boolean; refresh: () => Promise<unknown>; imported: {digest: string}[];
};
type Offer = {
  model: string; estimate: {amount_micros: number; currency: string}; request_sha256: string;
  blocked: string | null; phase: string | null; state: string | null; job_id: string | null;
  prediction: string | null; digest: string | null; reserved_micros: number | null;
};
function active(row?: Offer) {
  return row?.state && !["COMPLETED","FAILED","DEAD_LETTER","CANCELLED"].includes(row.state);
}

export function DailyGeneration(props: Props) {
  const [open, setOpen] = useState(false);
  const t = useLocalCopy();
  return <details onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{t("Новый дубль Wan через Replicate · платно", "New Wan take via Replicate · paid")}</summary>
    {open && <Form {...props}/>}
  </details>;
}

function Form({root, packet, scene, direction, prompt, disabled, refresh, imported}: Props) {
  const t = useLocalCopy();
  const path = root + "/assembly/generation";
  const [evidence, setEvidence] = useState("");
  const [consent, setConsent] = useState("");
  const seen = useRef("");
  const status = useQuery({queryKey:["generation", root, packet, scene, direction], retry:false,
    queryFn:({signal}) => api<Offer>(path + "?" + new URLSearchParams({packet_sha256:packet, scene_id:scene}),
      "GET", undefined, {signal}), refetchInterval:q => active(q.state.data) ? 2500 : false});
  const offer = status.data;
  const submit = useMutation({retry:false, mutationFn:() => api<Offer>(path, "POST", {
    packet_sha256:packet, scene_id:scene, direction_sha256:direction, request_sha256:consent,
    rights:"LICENSED", evidence:evidence.trim(), confirmed:true,
  }), onSettled: async () => { setConsent(""); await status.refetch(); }});
  const digest = offer?.digest;
  useEffect(() => {
    if (digest && seen.current !== digest) { seen.current = digest; void refresh(); }
  }, [digest, refresh]);
  if (!offer || status.error) return <p role="status">{status.error
    ? t("Для Wan нужна пятисекундная сцена 9:16 или 16:9. Проверьте доступ к плану.", "Wan requires a five-second 9:16 or 16:9 shot. Check plan access.")
    : t("Проверяем разрешения…", "Checking permissions…")}</p>;
  const amount = (offer.estimate.amount_micros / 1e6).toFixed(2) + " " + offer.estimate.currency;
  return <div className="stack-sm">
    <p>{offer.model} · 480p · 16 fps · {t("оценка за сцену", "estimated per shot")} {amount}</p>
    <p>{t("Внешний сервис получит только текст выше. Референсы, речь и файлы не отправляются. Результат до 4 МиБ.",
      "Only the prompt above goes to the provider. No images, speech or files. Result limit 4 MiB.")}</p>
    <details><summary>{t("Код запроса для разрешения", "Request hash for authorization")}</summary>
      <code style={{overflowWrap:"anywhere"}}>{offer.request_sha256}</code></details>
    {offer.job_id ? <div role="status">
      <p>{offer.state} · {offer.job_id}{offer.prediction && " · Replicate " + offer.prediction}</p>
      {offer.reserved_micros != null && <p>{t("Резерв", "Reservation")} {amount} · {t("списание не подтверждено", "charge unverified")}</p>}
      {digest ? (imported.some(i => i.digest === digest) ? t("Дубль добавлен к этой сцене.", "Take added to this shot.")
          : t("Проверьте доступ к сохранённому дублю.", "Check access to the saved take.")) :
        offer.phase === "OUTCOME_UNKNOWN" ? t("Ответ о создании не подтверждён. Не повторяйте заказ. Сверьте историю Replicate.",
          "Creation unconfirmed. Do not resubmit. Reconcile with Replicate history.") :
        active(offer) ? t("Ожидаем исполнителя или результат.", "Waiting for worker or result.") :
        t("Дубль не получен. Проверьте очередь и историю провайдера.", "No take received. Check Queue and provider history.")}
    </div> : offer.blocked ? <p role="status">{offer.blocked === "SESSION_DISABLED" || offer.blocked === "OWNER_PERMIT_REQUIRED"
      ? t("Запуск закрыт. Нужно отдельное разрешение владельца на эту сцену и сеанс генерации в Factory.exe.",
        "Creation disabled. This shot requires owner authorization and a generation session in Factory.exe.")
      : t("Проверьте разрешение платного ИИ и лимиты расходов.", "Check paid AI and budget limits.")} ({offer.blocked})</p> :
    <fieldset className="stack-sm" disabled={disabled || submit.isPending || status.isFetching}>
      <legend>{t("Заказать один дубль", "Order one take")}</legend>
      <label>{t("Основание лицензии и прав на монтаж", "License and editing evidence")}
        <input maxLength={300} value={evidence} onChange={e => {setEvidence(e.target.value); setConsent("");}}/></label>
      <label><input type="checkbox" checked={consent === offer.request_sha256}
        onChange={e => setConsent(e.target.checked ? offer.request_sha256 : "")}/>
        {t(" Разрешаю передачу этого текста и платную генерацию. Персонажи вымышлены, у меня есть права на монтаж.",
           " I authorize sending this prompt and paying for generation. The cast is fictional and I have editing rights.")}</label>
      <Button disabled={!prompt.trim() || !evidence.trim() || consent !== offer.request_sha256}
        onClick={() => submit.mutate()}>{t("Заказать дубль", "Order take")} · {amount}</Button>
    </fieldset>}
    {submit.error && <p role="alert">{errorMessage(submit.error)}</p>}
    <Button variant="ghost" disabled={status.isFetching} onClick={() => void status.refetch()}>
      {t("Проверить состояние заказа", "Refresh order status")}</Button>
  </div>;
}
