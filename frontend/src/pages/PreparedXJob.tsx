import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import { XOperatorWindow } from "../review/XOperatorWindow";

type Receipt = {job_id: string; content_item_id: string; manifest_sha256: string;
  user_id: string; text: string; sha256: string; run_id: string; operator_window_available: boolean};

export function PreparedXJob({slug, run, item, job}: {slug:string; run:string; item:string; job:string}) {
  const ru = useI18n().lang === "ru";
  const path = "/api/accounts/" + encodeURIComponent(slug) + "/content-items/" + encodeURIComponent(item);
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [state, setState] = useState<"idle" | "reading" | "unavailable">("idle");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  async function read() {
    if (active.current) return;
    const ctl = new AbortController();
    active.current = ctl; setState("reading");
    try {
      const row = await api<Receipt>(path + "/x-preparation/" + encodeURIComponent(job), "GET", undefined,
        {signal: AbortSignal.any([ctl.signal, AbortSignal.timeout(30_000)])});
      if (ctl.signal.aborted) return;
      if (!row || row.job_id !== job || row.content_item_id !== item || row.run_id !== run
          || !/^[0-9a-f]{64}$/.test(row.manifest_sha256) || !/^[0-9a-f]{64}$/.test(row.sha256)
          || typeof row.user_id !== "string" || !/^[1-9][0-9]{0,18}$/.test(row.user_id)
          || typeof row.text !== "string" || !row.text.trim()) {
        throw new Error("Unverified reservation");
      }
      setReceipt(row); setState("idle");
    } catch {
      if (!ctl.signal.aborted) {setReceipt(null); setState("unavailable");}
    } finally {active.current = null;}
  }
  if (!receipt) return <div>
    <Button disabled={state === "reading"} onClick={() => void read()}>
      {ru ? "Посмотреть подготовленную публикацию X" : "View prepared X post"}</Button>
    {state === "unavailable" && <p role="status">{ru ? "Не удалось подтвердить задание. Проверьте очередь и Review."
      : "The reservation could not be verified. Check Queue and Review."}</p>}
  </div>;
  return <section aria-label={ru ? "Подготовленная публикация X" : "Prepared X post"} className="stack-sm">
    <span>{ru ? "Аккаунт X" : "X account"} · {receipt.user_id}</span><p>{receipt.text}</p>
    <span style={{overflowWrap:"anywhere"}}>Master SHA-256 · <code>{receipt.sha256}</code></span>
    <Link to={"/a/" + encodeURIComponent(slug) + "/review?" + new URLSearchParams({run,clip:item})}>
      {ru ? "Открыть ролик в Review" : "Open clip in Review"}</Link>
    {receipt.operator_window_available === true && <XOperatorWindow path={path} job={job} manifest={receipt.manifest_sha256}/>}
  </section>;
}
