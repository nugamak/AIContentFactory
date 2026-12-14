import { useState } from "react";
import type { ResultItem } from "../../api/types";
import { useI18n } from "../../i18n";
import { RunProgress } from "../../ingest/RunProgress";

export function OriginalTransfer({ item, slug }: {item: ResultItem; slug: string}) {
  const {lang} = useI18n();
  const t = (ru:string, en:string) => lang === "ru" ? ru : en;
  const [expanded, setExpanded] = useState(false);
  const job = item.original;
  const fallback = t("Загрузите разрешённый файл в обзоре аккаунта или используйте ссылку как ориентир для своего сценария.",
    "Upload a permitted file in the account overview or use the link as a reference for an original script.");
  if (!job) return <details className="src__why">
    <summary>{t("Как получить оригинал?", "How can I get the original?")}</summary>
    <p>{t("Есть оригинал на сервере правообладателя? В окне запуска Factory выберите «Discovery · оригинал для Shorts», укажите этот ID и обновите результаты после подтверждения.", "For a file on the rights holder’s server, open Discovery · оригинал для Shorts in the Factory launcher, select this ID and refresh the results after confirmation.")} <code>{item.source.external_id}</code></p>
    <p>{t("Для этого результата нет задания на получение разрешённого оригинала. С YouTube скачивания нет.",
          "No permitted original transfer is registered for this match. Factory does not download the YouTube video.")} {fallback}</p>
  </details>;
  const production = job.production;
  const reason = job.error_code ?? "";
  const failed = ["CANCELLED","FAILED","DEAD_LETTER"].includes(job.state);
  const label = job.duplicate ? t("Файл уже есть. Повторная нарезка не запущена.", "File already present. No second clipping run.")
    : job.pipeline_id ? t("Оригинал проверен. Передан на нарезку.", "Original verified and sent for clipping.")
    : job.state === "CANCELLED" ? t("Получение отменено.", "Transfer cancelled.")
    : failed ? reason === "ORIGINAL_NOT_AVAILABLE" ? t("Файл недоступен у поставщика. Уточните адрес у владельца.", "File unavailable at the provider. Check the source with its owner.")
      : reason.startsWith("DISK_") ? t("Освободите место на диске.", "Free up disk space.")
      : reason === "ORIGINAL_PERMISSION_CHANGED" ? t("Изменились права или профиль. Сверьте разрешение.", "Check the changed permission or profile.")
      : reason === "MODEL_NOT_PREPARED" ? t("Нет подготовленной модели распознавания.", "Local transcription model is missing.")
      : reason === "ORIGINAL_DURATION_LIMIT" ? t("Длительность вне разрешённого диапазона.", "Duration outside the allowed range.")
      : reason.endsWith("MISMATCH") ? t("Размер или SHA-256 не совпадает. Сверьте исходник.", "File size or SHA-256 differs. Check the original.")
      : t("Не удалось получить оригинал. Проверьте доступ и формат файла.", "Original unavailable. Check access and file format.")
    : job.state === "RETRY_SCHEDULED" ? t("Повтор запланирован", "Transfer retry scheduled")
    : job.state === "RUNNING" ? t("Получаем оригинал", "Fetching original") : t("В очереди на получение оригинала", "Original transfer queued");
  return <div className="src__why">
    <p>{label} <a href={"/queue?account="+encodeURIComponent(slug)+"&job="+encodeURIComponent(job.job_id)}>
      {t("Открыть задание", "Open transfer job")}</a></p>
    {failed && <p>{fallback}</p>}
    {production?.state === "PROCESSING" && <p>{t("Подбираем фрагмент для мастера.", "Selecting a clip for the master.")}</p>}
    {production?.state === "MANUAL" && <p>{t("Автовыбор пропущен. Проверьте варианты и версии вручную.",
      "Automatic selection skipped. Check the suggestions and versions manually.")}</p>}
    {production?.state === "BLOCKED" && <p>{t("Автосборка остановлена. Проверьте права и задание.",
      "Automatic preparation stopped. Check the grant and job.")} {production.job_id && <a
      href={"/queue?account="+encodeURIComponent(slug)+"&job="+encodeURIComponent(production.job_id)}>{t("Подробности", "Details")}</a>}</p>}
    {production?.clip_id && job.pipeline_id && <p>
      {t("Сборка запрошена. Решение остаётся за вами.", "Render requested. The decision is yours.")} <a
      href={"/a/"+encodeURIComponent(slug)+"/review?run="+encodeURIComponent(job.pipeline_id)+"&clip="+encodeURIComponent(production.clip_id)}>
        {t("Открыть выбранный клип в Review", "Open selected clip in Review")}</a>
    </p>}
    {job.pipeline_id && <details onToggle={event => setExpanded(event.currentTarget.open)}>
      <summary>{t("Ход нарезки и Review", "Clipping progress and Review")}</summary>
      <p>{t("Разрешение на нарезку не даёт права на публикацию.", "Clipping permission does not cover publication.")}</p>
      {expanded && <RunProgress key={job.pipeline_id} slug={slug} runId={job.pipeline_id}/>}
    </details>}
  </div>;
}
