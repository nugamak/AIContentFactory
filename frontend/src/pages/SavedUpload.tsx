import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { Button } from "../components/primitives";
import { useLocalCopy } from "./socialTools";

type Snapshot = {
  job_id: string; total_bytes: number; pinned: boolean; stopped: boolean | null;
  acknowledged: number | null; dispatched_end: number | null; missing_operations: string[];
  quota_day: string; time_zone: string;
  upload_bucket: { used: number; factory_allowance: number; provider_exhausted: boolean } | null;
};

export function SavedUpload({account, job}: {account: string; job: string}) {
  const t = useLocalCopy();
  const read = useQuery({queryKey:["saved-transfer", account, job], retry:false, enabled:false, gcTime:0,
    queryFn:({signal}) => api<Snapshot>(
      "/api/accounts/" + encodeURIComponent(account) + "/queue/jobs/" + encodeURIComponent(job) + "/youtube-transfer",
      "GET", undefined, {signal})});
  const data = read.data;
  const bucket = data?.upload_bucket;
  return <div className="stack-sm">
    <div><Button size="sm" disabled={read.isFetching} onClick={() => void read.refetch()}>
      {t("Проверить локальный журнал загрузки", "Check local upload journal")}</Button></div>
    <div aria-live="polite">
      {read.isFetching ? t("Читаем журнал…", "Reading journal…") :
       read.isError || (data && data.job_id !== job) ? t("Обновите очередь. Журнал недоступен.", "Refresh Queue. Journal unavailable.") :
       data && <>
        {data.acknowledged !== null && data.dispatched_end !== null && data.dispatched_end <= data.total_bytes ?
          <p>{t("Подтверждено байт", "Acknowledged bytes")} {data.acknowledged} / {data.total_bytes}.
            {" "}{t("Могло быть отправлено до", "Possibly sent up to")} {data.dispatched_end}.</p> :
          <p>{t("Нет достоверного диапазона.", "No reliable byte range.")}</p>}
        {(!data.pinned || data.stopped !== false) &&
          <p>{t("Сессия не закреплена или передача остановлена.", "Session not pinned or transfer stopped.")}</p>}
        {bucket && <p>{t("Начатые загрузки по журналу Factory", "Upload starts in the Factory ledger")} · {data.quota_day} {data.time_zone}
          {" · "}{bucket.used} / {bucket.factory_allowance}
          {bucket.provider_exhausted && t(" · квота исчерпана", " · quota exhausted")}</p>}
        {!!data.missing_operations.length && <p>{t("Продолжение заблокировано. Не задан учёт квоты для ",
          "Continuation blocked. Missing quota rules for ")}{data.missing_operations.join(", ")}.</p>}
        <p>{t("Это локальная запись. Перед продолжением сверьте исходную сессию с YouTube. Не создавайте новую загрузку.",
          "Local record only. Reconcile the original session with YouTube before continuing. Do not start a new upload.")}</p>
      </>}
    </div>
  </div>;
}
