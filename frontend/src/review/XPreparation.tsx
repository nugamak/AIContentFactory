import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";
import type { PreparationBinding } from "./PublicationPreparation";

type Props = PreparationBinding & { slug: string; path: string; itemId: string; editId: string; artifactId: string };
type Receipt = PreparationBinding & {
  content_item_id: string; edit_version_id: string; artifact_id: string; job_id: string;
  manifest_sha256: string; user_id: string; text: string;
  operator_window_available?: boolean;
};

export function XPreparation(props: Props) {
  const { lang } = useI18n();
  const ru = lang === "ru";
  const [user, setUser] = useState("");
  const [text, setText] = useState("");
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [windowNotice, setWindowNotice] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  async function prepare() {
    if (active.current || receipt) return;
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError("");
    const { editId, artifactId, rights_version, sha256, decision_id } = props;
    const body = { edit_version_id: editId, artifact_id: artifactId, rights_version, sha256, decision_id, user_id: user, text };
    try {
      const row = await api<Receipt>(props.path + "/x-preparation", "POST", body, {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(30_000)]),
      });
      if (controller.signal.aborted) return;
      if (!row || row.content_item_id !== props.itemId || row.edit_version_id !== editId ||
          row.artifact_id !== artifactId || row.rights_version !== rights_version || row.sha256 !== sha256 ||
          row.decision_id !== decision_id || row.user_id !== user || row.text !== text ||
          !/^[0-9A-HJKMNP-TV-Z]{26}$/.test(row.job_id) || !/^[a-f0-9]{64}$/.test(row.manifest_sha256)) {
        throw new Error("Unverified reservation");
      }
      setReceipt(row);
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiError && e.code === "X_ATTEMPT_EXISTS") {
        setError(ru ? "Для этого ролика и получателя уже есть задание с другими параметрами. Проверьте очередь."
          : "This clip and destination already have a job with different details. Check the queue.");
      } else if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
        setError(ru ? "Проверьте выбранный master, права и параметры задания." : "Check the selected master, rights and job details.");
      } else {
        setError(ru ? "Сохранение не подтверждено. Проверьте очередь или повторите с теми же данными."
          : "Reservation unconfirmed. Check the queue or try again with the same details.");
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }
  async function openWindow() {
    if (!receipt?.operator_window_available || active.current) return;
    const control = new AbortController();
    active.current = control;
    setPending(true);
    setWindowNotice("");
    try {
      const reply = await api<{job_id:string; manifest_sha256:string; window_requested:boolean}>(
        props.path + "/x-preparation/" + receipt.job_id + "/operator-window", "POST",
        {manifest_sha256:receipt.manifest_sha256}, {signal:AbortSignal.any([control.signal, AbortSignal.timeout(30_000)])});
      if (control.signal.aborted) return;
      if (!reply.window_requested || reply.job_id !== receipt.job_id || reply.manifest_sha256 !== receipt.manifest_sha256)
        throw new Error("Unconfirmed handoff");
      setWindowNotice(ru ? "Продолжите в отдельном окне Windows. Там вы проверите расходы и подтвердите точный пост."
        : "Continue in the Windows window to review charges and confirm the exact post.");
    } catch (e) {
      if (!control.signal.aborted) setWindowNotice(e instanceof ApiError && e.code === "X_OPERATOR_WINDOW_OPEN"
        ? (ru ? "Окно оператора уже открыто." : "An operator window is already open.")
        : (ru ? "Открытие окна не подтверждено. Проверьте окна Windows и состояние задания в очереди."
          : "Window opening is unconfirmed. Check your Windows desktop and the job in Queue."));
    } finally { active.current = null; if (!control.signal.aborted) setPending(false); }
  }
  return <details>
    <summary>{ru ? "Подготовить публикацию в X" : "Prepare an X post"}</summary>
    <p>{ru ? "В очередь попадёт выбранный master. Для отправки оператор отдельно подтверждает аккаунт и расходы."
      : "Queue the selected master. Sending requires separate operator confirmation of the account and cost."}</p>
    <label className="review-field">{ru ? "Числовой ID получателя в X" : "Destination X user ID"}
      <input inputMode="numeric" value={user} disabled={pending || !!receipt} onChange={e => setUser(e.target.value)}/></label>
    <label className="review-field">{ru ? "Текст публикации (до 120 символов)" : "Post text (up to 120 characters)"}
      <textarea value={text} disabled={pending || !!receipt} onChange={e => setText(e.target.value)}/></label>
    <Button disabled={pending || !!receipt || !/^[1-9][0-9]{0,18}$/.test(user) || !text.trim() ||
      Array.from(text).length > 120} onClick={() => void prepare()}>{ru ? "Подготовить задание X" : "Reserve X job"}</Button>
    <p role="status" style={{ overflowWrap: "anywhere" }}>{pending ? (ru ? "Подготовка…" : "Preparing…") : error ||
      (receipt && <>{ru ? "Задание X" : "X job"} <code>{receipt.job_id}</code> · {ru ? "Манифест" : "Manifest"} <code>{receipt.manifest_sha256}</code></>)}</p>
    {(receipt || error) && <Link to={"/queue?account=" + encodeURIComponent(props.slug)}>
      {ru ? "Открыть очередь аккаунта" : "Open account queue"}</Link>}
    {receipt?.operator_window_available && <div>
      <Button disabled={pending} onClick={() => void openWindow()}>
        {ru ? "Открыть окно подтверждения X в Windows" : "Open Windows X confirmation window"}</Button>
      <p role="status">{windowNotice}</p>
    </div>}
  </details>;
}
