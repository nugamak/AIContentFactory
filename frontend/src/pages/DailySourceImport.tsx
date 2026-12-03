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

export function DailySourceImport({slug, entry, busy, bind, prepared, onOccupied, onClearPrepared}: {
  slug: string; entry: string; busy: boolean; bind: (runId: string, digest: string) => void;
  prepared?: {file: File; sha256: string};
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
      <p>{t("Выберите готовый файл и укажите права. S1 ищет клипы по речи. Для видео без речи список может быть пуст.",
        "Choose the finished file and confirm its rights. S1 finds clips from speech. A silent video may yield an empty list.")}</p>
      <StartRun key={key} slug={slug} assignment={{id: entry, prepared, onStarted, onClearPrepared, onFileSelected:setHasFile}}/>
    </>)}
  </details>;
}
