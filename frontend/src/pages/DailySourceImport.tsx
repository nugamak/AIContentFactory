import { useEffect, useRef, useState } from "react";
import { Button } from "../components/primitives";
import { StartRun } from "../ingest/StartRun";
import { useLocalCopy } from "./socialTools";

interface Source { runId: string; digest: string }

function remembered(key: string): Source | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (typeof value?.runId === "string" && /^[0-9A-HJKMNP-TV-Z]{26}$/.test(value.runId)
        && typeof value.digest === "string" && /^[0-9a-f]{64}$/.test(value.digest)) return value;
  } catch { /* The regular run selector remains available when storage is unavailable. */ }
  return null;
}

export function DailySourceImport({slug, entry, busy, bind, prepared, clipMinimum, onOccupied, onClearPrepared}: {
  slug: string; entry: string; busy: boolean; bind: (runId: string, digest: string) => void;
  prepared?: {file: File; sha256: string};
  clipMinimum?: number | null;
  onOccupied: (occupied: boolean) => void;
  onClearPrepared: () => void;
}) {
  const t = useLocalCopy();
  const key = "aicf.daily-source:" + slug + ":" + entry;
  const [source, setSource] = useState(() => remembered(key));
  const [open, setOpen] = useState(!!prepared);
  const [visited, setVisited] = useState(!!prepared);
  const [hasFile, setHasFile] = useState(false);
  const summary = useRef<HTMLElement>(null);
  useEffect(() => { onOccupied(!!source || hasFile); }, [onOccupied, source, hasFile]);
  useEffect(() => { if(prepared) summary.current?.focus(); }, [prepared]);

  function onStarted(runId: string, digest: string) {
    const selected = {runId, digest};
    try { sessionStorage.setItem(key, JSON.stringify(selected)); } catch { /* Optional recovery. */ }
    setSource(selected);
  }

  return <details open={open} onToggle={event => {setOpen(event.currentTarget.open); if(event.currentTarget.open)setVisited(true);}}>
    <summary ref={summary}>{t("Импортировать готовое видео для задания", "Import a finished video for this assignment")}</summary>
    {visited && (source ? <div className="stack-sm">
      <p role="status">{t("Прогон создан", "Run created")} · <code>{source.runId}</code></p>
      <p>SHA-256 · <code>{source.digest}</code></p>
      <Button disabled={busy} onClick={() => bind(source.runId, source.digest)}>
        {t("Привязать этот исходник к заданию", "Use this source for the assignment")}</Button>
    </div> : <>
      <p>{t("S1 ищет фрагменты с речью. Для короткого видео или видео без речи клипов может не быть.",
        "S1 selects clips from speech. A short video or one without speech may produce no clips.")} {clipMinimum != null &&
        t(`Сейчас минимальная длительность фрагмента — ${clipMinimum/1000} с.`, `The current minimum clip length is ${clipMinimum/1000} s.`)}
        {prepared && clipMinimum != null && clipMinimum > 15000 && t(
          " Этот 15-секундный монтаж короче указанного порога. Сохраните его целиком через «Скачать видео».",
          " This 15-second edit is shorter than that limit. Use “Download video” to keep it whole.")}</p>
      <StartRun key={key} slug={slug} assignment={{id: entry, prepared, onStarted, onClearPrepared, onFileSelected:setHasFile}}/>
    </>)}
  </details>;
}
