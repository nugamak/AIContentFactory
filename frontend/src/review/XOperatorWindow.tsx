import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";

export function XOperatorWindow({path, job, manifest}: {path: string; job: string; manifest: string}) {
  const ru = useI18n().lang === "ru";
  const active = useRef<AbortController | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  useEffect(() => () => active.current?.abort(), []);

  async function openWindow() {
    if (active.current) return;
    const control = new AbortController();
    active.current = control;
    setPending(true);
    setNotice("");
    try {
      const reply = await api<{job_id:string; manifest_sha256:string; window_requested:boolean}>(
        path + "/x-preparation/" + job + "/operator-window", "POST",
        {manifest_sha256:manifest}, {signal:AbortSignal.any([control.signal, AbortSignal.timeout(30_000)])});
      if (control.signal.aborted) return;
      if (!reply.window_requested || reply.job_id !== job || reply.manifest_sha256 !== manifest)
        throw new Error("Unconfirmed handoff");
      setNotice(ru ? "Продолжите в отдельном окне Windows. Там вы проверите расходы и подтвердите точный пост."
        : "Continue in the Windows window to review charges and confirm the exact post.");
    } catch (e) {
      if (!control.signal.aborted) setNotice(e instanceof ApiError && e.code === "X_OPERATOR_WINDOW_OPEN"
        ? (ru ? "Окно оператора уже открыто." : "An operator window is already open.")
        : (ru ? "Открытие окна не подтверждено. Проверьте окна Windows и состояние задания в очереди."
          : "Window opening is unconfirmed. Check your Windows desktop and the job in Queue."));
    } finally { active.current = null; if (!control.signal.aborted) setPending(false); }
  }
  return <div>
    <Button disabled={pending} onClick={() => void openWindow()}>
      {ru ? "Открыть окно подтверждения X в Windows" : "Open Windows X confirmation window"}</Button>
    <p role="status">{notice}</p>
  </div>;
}
