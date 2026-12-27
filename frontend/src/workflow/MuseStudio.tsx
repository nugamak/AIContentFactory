import { useState } from "react";
import { Clock3 } from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { Badge, Button, ButtonLink, Callout, Card } from "../components/primitives";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";

type List = { connected: boolean; plans: { id: string; prompt: string }[] };
type PollWait = {
  reason: "PENDING" | "HTTP_429" | "HTTP_503" | "READ_FAILED" | "RESUMING";
  content: boolean;
  timing: "SCHEDULED" | "DUE" | "NO_POLL" | "EXPIRED";
  next_poll_at: string | null;
  deadline_at: string;
};
type Plan = {
  prompt: string; scenario: string; sha256: string; job_id: string | null;
  poll_wait?: PollWait | null;
  recheck?: { eligible: boolean; available_at: string | null } | null;
  phase?: string; state?: string; operation_id?: string; source_sha256?: string;
  counts?: { create: number; status: number; content: number };
  review?: { run_id: string; item_id: string; edit_version_id: string };
  master?: { id: string; sha256: string };
};
const root = (slug: string) => "/api/accounts/" + encodeURIComponent(slug) + "/studio/muse";
const studio = (slug: string) => accountPath(slug, "workflow-studio") + "?view=muse";

function PollNotice({ wait }: { wait: PollWait }) {
  const { lang, locale } = useI18n();
  const ru = lang === "ru";
  const reason = {
    PENDING: ru ? "Видео ещё готовится" : "Video is still processing",
    HTTP_429: ru ? "Слишком много запросов (429)" : "Too many requests (429)",
    HTTP_503: ru ? "Сервис временно недоступен (503)" : "Service temporarily unavailable (503)",
    READ_FAILED: ru ? "Не удалось получить ответ" : "Could not read the response",
    RESUMING: ru ? "Возобновляем проверку" : "Resuming status checks",
  }[wait.reason];
  const time = (iso: string) => localTime(iso, locale);
  return <Callout tone={wait.reason === "PENDING" ? "info" : "warn"} icon={<Clock3 aria-hidden />}>
    <strong>{reason}</strong>
    {wait.content && <div>{ru ? "Скачивание MP4 приостановлено." : "MP4 download paused."}</div>}
    {wait.timing === "SCHEDULED" && wait.next_poll_at && <div>
      {ru ? "Следующая проверка не раньше " : "Next check no earlier than "}{time(wait.next_poll_at)}
    </div>}
    {wait.timing === "DUE" && wait.next_poll_at && <div>
      {ru ? "Проверка ждёт своей очереди с " : "Check due since "}{time(wait.next_poll_at)}
    </div>}
    {wait.timing === "NO_POLL" && <div>
      {ru ? "До конца ожидания новых проверок не будет. Срок истекает " :
        "No more checks before the waiting period ends at "}{time(wait.deadline_at)}
    </div>}
    {wait.timing === "EXPIRED" && <div>{ru ? "Время ожидания истекло. Новых проверок не будет." :
      "The waiting period has ended. No further checks are scheduled."}</div>}
  </Callout>;
}

function localTime(iso: string, locale: string) {
  return <time dateTime={iso}>{new Date(iso).toLocaleString(locale, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "shortOffset",
  })}</time>;
}

export function MuseConnection() {
  const { accounts } = useCurrentAccount();
  const { lang } = useI18n();
  return <Card title="Muse Video 2" meta={<Badge tone="warn">MOCK · $0</Badge>}>
    <p>{lang === "ru" ? "Проверка без ключа и подключения к Meta. Выберите аккаунт для настройки в Workflow Studio."
      : "Offline rehearsal without a key or a Meta account. Choose an account to set up in Workflow Studio."}</p>
    <div className="row wrap">{accounts.filter(a => a.status === "ACTIVE").map(a =>
      <ButtonLink key={a.id} to={studio(a.slug)}>Muse · {a.name}</ButtonLink>)}</div>
  </Card>;
}

export function MuseStudio({ slug, name, doc }: { slug: string; name: string; doc: string | null }) {
  const { lang, locale } = useI18n();
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  const navigate = useNavigate();
  const [prompt, setPrompt] = useState("");
  const [scenario, setScenario] = useState("normal");
  const base = root(slug);
  const target = base + "/" + encodeURIComponent(doc ?? "");
  const plans = useQuery({ queryKey: ["muse", slug],
    queryFn: ({ signal }) => api<List>(base, "GET", undefined, { signal }), retry: false });
  const active = useQuery({ queryKey: ["muse", slug, doc], enabled: !!doc, retry: false,
    queryFn: ({ signal }) => api<Plan>(target, "GET", undefined, { signal }),
    refetchInterval: q => {
      const row = q.state.data;
      return row?.job_id && !["COMPLETED","FAILED","CANCELLED","DEAD_LETTER"].includes(row.state ?? "") ? 2500 : false;
    } });
  const connect = useMutation({ mutationFn: () => api(base + "/connect", "POST"), onSuccess: () => plans.refetch() });
  const save = useMutation({ mutationFn: () => api<{id:string}>(base, "POST", { prompt, scenario }),
    onSuccess: data => { void plans.refetch(); navigate(studio(slug) + "&doc=" + data.id); } });
  const start = useMutation({ mutationFn: (sha256: string) => api(target + "/run", "POST", { sha256, confirmed: true }),
    onSettled: () => active.refetch() });
  const recheck = useMutation({ retry: false,
    mutationFn: ({ sha256, job_id, operation_id }: Plan) => api(target + "/recheck", "POST",
      { sha256, job_id, operation_id, confirmed: true }),
    onSettled: () => active.refetch() });
  const row = active.data;
  const options = [
    ["normal", t("Обычный запуск", "Normal run")],
    ["restart", t("Перезапуск после сохранения ID", "Restart after saving the ID")],
    ["lost", t("Потеря ответа до получения ID", "Lose the response before the ID")],
  ];
  const error = plans.error ?? active.error ?? connect.error ?? save.error ?? start.error;
  const review = row?.review, master = row?.master;
  return <div className="stack" style={{ maxWidth: 860, overflowWrap: "anywhere" }}>
    <Card title={"Workflow Studio · " + name} meta={<Badge tone="warn">MOCK · $0</Badge>}>
      <div className="stack">
        <strong>Muse Video 2 → Queue → Review</strong>
        <span>{t("Имитация без сети. Вместо видео по описанию получится цветовой тест со звуком. 15 секунд, 720 × 1280.",
          "Offline simulation. The result is a colour test with sound, independent of the prompt. 15 seconds, 720 × 1280.")}</span>
        {error && <p role="alert">{save.error ? t("Для каждого режима используйте отдельное описание. Проверьте сохранённые версии.",
          "Use a different prompt for each scenario. Check saved versions.") : error.message}</p>}
        {plans.data && !plans.data.connected && <div><Button variant="primary" disabled={connect.isPending}
          onClick={() => connect.mutate()}>{t("Подключить имитацию", "Connect simulator")}</Button></div>}
        {plans.data?.connected && !doc && <>
          <label className="stack">{t("Описание нового теста", "New test prompt")}
            <textarea className="input" rows={3} maxLength={240} value={prompt} onChange={e => setPrompt(e.target.value)} />
          </label>
          <label className="stack">{t("Сценарий проверки", "Test scenario")}
            <select className="input" value={scenario} onChange={e => setScenario(e.target.value)}>
              {options.map(([id,label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <div><Button disabled={!prompt.trim() || save.isPending} variant="primary" onClick={() => save.mutate()}>
            {t("Сохранить версию", "Save version")}</Button></div>
        </>}
        {doc && <div><ButtonLink to={studio(slug)}>{t("Все тесты аккаунта", "All account tests")}</ButtonLink></div>}
      </div>
    </Card>
    {row && <Card title={"v1 · " + row.prompt} meta={options.find(([id]) => id === row.scenario)?.[1]}>
      <div className="stack" aria-live="polite">
        <small>SHA-256 · {row.sha256}</small>
        {!row.job_id ? <>
          <p>{t("Запуск подтверждает использование собственного тестового сигнала для локальной проверки.",
            "Starting confirms the use of the locally generated test signal for this rehearsal.")}</p>
          <div><Button variant="primary" disabled={start.isPending || active.isError} onClick={() => start.mutate(row.sha256)}>
            {t("Запустить тест", "Start test")}</Button></div>
        </> : <>
          {row.phase === "POLLING" && row.poll_wait && !active.isError
            ? <PollNotice wait={row.poll_wait} />
            : <strong>{row.phase} · {row.state}</strong>}
          <div><ButtonLink to={"/queue?" + new URLSearchParams({ account: slug, job: row.job_id })}>
            Queue · {row.job_id}</ButtonLink></div>
          {row.operation_id && <code>{row.operation_id}</code>}
          {row.counts && <span>POST × {row.counts.create} · GET {t("статус","status")} × {row.counts.status} · GET MP4 × {row.counts.content}</span>}
          {row.phase === "WAIT_RESTART" && <p>{t("ID сохранён. Закройте окно приложения KadrDeck, снова откройте Factory.exe и выберите этот тест. Очередь продолжит работу автоматически.",
            "ID saved. Close the KadrDeck desktop window, reopen Factory.exe and select this test. The queue resumes automatically.")}</p>}
          {row.phase === "OUTCOME_UNKNOWN" && <p role="alert">{t("Ответ потерян. Операция могла начаться. Повторная отправка заблокирована. Нужна сверка у провайдера.",
            "The response was lost. The operation may have started. Resubmission is blocked pending reconciliation.")}</p>}
          {row.phase === "CHECK_REQUIRED" && row.operation_id && !active.isError && <div className="stack">
            {row.recheck ? <>
              <span>{t("Время ожидания истекло. Повторной отправки не будет.",
                "The wait expired. The request will not be resubmitted.")}</span>
              {row.recheck.eligible ? <div>
                <p>{t("Проверка выполнится один раз. Если видео готово, MP4 поступит в Review.",
                  "This checks once. If the video is ready, the MP4 will go to Review.")}</p>
                <Button disabled={recheck.isPending} onClick={() => recheck.mutate(row)}>
                  {t("Проверить сохранённый ID", "Check saved ID")}</Button>
              </div> : row.recheck.available_at ? <div>
                {t("Проверка доступна не раньше ", "Check available no earlier than ")}
                {localTime(row.recheck.available_at, locale)}{" "}
                <Button disabled={active.isFetching} onClick={() => void active.refetch()}>
                  {t("Обновить состояние", "Refresh state")}</Button>
              </div> : <span>{t("Срок ограничения неизвестен. Проверка заблокирована.",
                "The provider delay is unknown. Checking is blocked.")}</span>}
              {recheck.isError && <span role="alert">{t("Не удалось подтвердить проверку. Обновите состояние задания.",
                "Could not confirm the check. Refresh the job state.")}</span>}
            </> : <span>{t("Автоматические проверки остановлены. Повторная отправка заблокирована.",
              "Automatic checks stopped. Resubmission is blocked.")}</span>}
          </div>}
          {["RECHECK_QUEUED", "RECHECK_STARTED"].includes(row.phase ?? "") &&
            <p>{t("Проверяем сохранённый ID без новой генерации.", "Checking the saved ID without a new generation.")}</p>}
          {row.source_sha256 && <small>{t("Исходник","Source")} SHA-256 · {row.source_sha256}</small>}
          {review && master && <>
            <small>Review SHA-256 · {master.sha256}</small>
            <div className="row wrap">
              <ButtonLink variant="primary" to={accountPath(slug,"review") + "?" + new URLSearchParams({
                run: review.run_id, clip: review.item_id, exportEdit: review.edit_version_id, exportMaster: master.id,
              })}>{t("Открыть мастер в Review", "Open master in Review")}</ButtonLink>
              <a className="btn" download={master.id + ".mp4"}
                href={"/api/accounts/"+encodeURIComponent(slug)+"/content-items/"+review.item_id+"/approval-renders/"+master.id}>
                {t("Скачать MP4", "Download MP4")}</a>
            </div>
          </>}
        </>}
      </div>
    </Card>}
    {!doc && !!plans.data?.plans.length && <Card title={t("Сохранённые версии", "Saved versions")}>
      <div className="stack">{plans.data.plans.map(p =>
        <a key={p.id} href={studio(slug)+"&doc="+p.id}>{p.prompt}</a>)}</div>
    </Card>}
  </div>;
}
