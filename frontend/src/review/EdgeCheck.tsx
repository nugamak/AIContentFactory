import { useState, type ReactNode } from "react";
import { api } from "../api/client";
import { Button } from "../components/primitives";
import { time, type EditView, type Range } from "./types";

type Finding = {
  edge: "start" | "end";
  original_us: number;
  word_index: number | null;
  reason: "WORD_INTERVAL" | "ACTIVE_GAP";
  alternatives: Required<Pick<Range, "start_us" | "end_us" | "first_word" | "last_word">>[];
};
type Report = Pick<EditView, "item_id" | "item_version" | "range"> & {
  edit_version_id: string | null;
  time_domain: "SOURCE";
  findings: Finding[];
};

export function EdgeCheck({ path, edit, ru, cue }: {
  path: string; edit: EditView; ru: boolean; cue: (us: number, label: string) => ReactNode;
}) {
  const [result, setResult] = useState<Report | "pending" | "error" | null>(null);
  const reason = {
    WORD_INTERVAL: ru ? "Граница внутри таймкода слова." : "The cut falls inside a timed word.",
    ACTIVE_GAP: ru ? "Между таймкодами слов есть звук и признак речи. Возможен обрыв."
      : "Sustained sound in a speech region between word timestamps. Speech may be cut.",
  };
  async function check() {
    setResult("pending");
    try {
      const report = await api<Report>(path + "/edit/boundary-check?expected_item_version=" + edit.item_version, "GET");
      const same = report.item_id === edit.item_id && report.item_version === edit.item_version &&
        report.edit_version_id === (edit.version?.id ?? null) && report.time_domain === "SOURCE" &&
        report.range.start_us === edit.range.start_us && report.range.end_us === edit.range.end_us &&
        report.range.first_word === edit.range.first_word && report.range.last_word === edit.range.last_word;
      setResult(same ? report : "error");
    } catch { setResult("error"); }
  }
  function save(report: Report) {
    const findings = report.findings.map(f => ({ ...f, explanation: reason[f.reason] }));
    const link = document.createElement("a");
    link.download = "boundary-check-" + edit.item_id + "-v" + edit.item_version + ".json";
    link.href = URL.createObjectURL(new Blob([JSON.stringify({ ...report, findings }, null, 2)], { type: "application/json" }));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  }
  return <div aria-live="polite">
    <Button variant="ghost" disabled={result === "pending"} onClick={() => void check()}>
      {result === "pending" ? (ru ? "Проверка…" : "Checking…") : (ru ? "Проверить речь на границах" : "Check speech at cuts")}
    </Button>
    {result === "error" && <p className="review-muted">{ru ? "Проверка недоступна. Обновите версию и проверьте наличие аудио."
      : "Check unavailable. Refresh the edit and check the analysis audio."}</p>}
    {result && typeof result === "object" && <>
      {!result.findings.length && <p>{ru ? "Совпадений нет. Прослушайте стыки." : "No flags. Listen to the cuts."}</p>}
      {result.findings.map(f => {
        const opening = f.edge === "start";
        return <div key={f.edge} className="review-alert">
          <strong>{opening ? (ru ? "Начало" : "Start") : (ru ? "Конец" : "End")} · {time(f.original_us)}</strong>
          <p>{reason[f.reason]} {edit.words.find(w => w.index === f.word_index)?.text}</p>
          {cue(f.original_us, ru ? "К месту в превью" : "Cue preview")}
          {f.alternatives.length ? <>
            <p>{ru ? "Слово в списке → тихая граница с отступом. Проверьте смысл и звук перед ручной правкой."
              : "Word in the list → quiet cut with padding. Check meaning and audio before editing manually."}</p>
            <ul>{f.alternatives.map(a => {
              const index = opening ? a.first_word : a.last_word;
              const word = edit.words.find(w => w.index === index);
              return word && <li key={index}>{time(opening ? word.start_us : word.end_us)} · {word.text}
                {" → "}<strong>{time(opening ? a.start_us : a.end_us)}</strong></li>;
            })}</ul>
          </> : <p>{ru ? "Рядом нет подходящей альтернативы." : "No nearby alternative found."}</p>}
        </div>;
      })}
      <Button variant="ghost" onClick={() => save(result)}>{ru ? "Скачать отчёт JSON" : "Download report JSON"}</Button>
    </>}
  </div>;
}
