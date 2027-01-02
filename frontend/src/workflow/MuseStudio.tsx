import { useLayoutEffect, useRef, useState } from "react";
import { ArrowLeft, Clock3, Server, Workflow } from "lucide-react";
import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { notifyLaunch } from "../api/jobUpdates";
import { api, ApiError } from "../api/client";
import { Badge, Button, ButtonLink, Callout, Card } from "../components/primitives";
import { useI18n } from "../i18n";
import { MuseMaster, museRoot as root, museStudio as studio, validDigest, validDoc, validMuseProvider, validUlid,
  museDocumentKey, verifiedMaster, type MuseResult } from "./MuseResult";
import { MuseMetaOffer, metaEstimate, validOffer, type MetaOffer } from "./MuseMetaOffer";
import { ServerIdentity, ServerProfileForm, useConnectMuse, validServer, type ServerProfile } from "./ServerProfile";
import { accountPath, useCurrentAccount } from "../layout/AccountContext";
import { ResultLink } from "./ExportTarget";
import "./export.css";

type List = {
  account_id: string; mode: "MOCK"; connected: boolean;
  servers?: ServerProfile[];
  plans: { id: string; prompt: string; server_id?: string; external?: boolean }[];
};
type PollWait = {
  reason: "PENDING" | "HTTP_429" | "HTTP_503" | "READ_FAILED" | "RESUMING";
  content: boolean;
  timing: "SCHEDULED" | "DUE" | "NO_POLL" | "EXPIRED";
  next_poll_at: string | null;
  deadline_at: string | null;
};
type Plan = MuseResult & {
  prompt: string; scenario: string; sha256: string;
  blocking_reason?: "SOURCE_CONFLICT" | "OPERATION_CONFLICT" | "PROVIDER_REJECTED" | "MEDIA_INVALID" | "DELIVERY_UNVERIFIED" | null;
  external_offer?: MetaOffer;
  poll_wait?: PollWait | null;
  recheck?: { eligible: boolean; available_at: string | null } | null;
  operation_id?: string | null; source_sha256?: string | null;
  counts?: { create: number; status: number; content: number };
};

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
    {wait.timing === "NO_POLL" && wait.deadline_at && <div>
      {ru ? "До конца ожидания новых проверок не будет. Срок истекает " :
        "No more checks before the waiting period ends at "}{time(wait.deadline_at)}
    </div>}
    {wait.timing === "EXPIRED" && <div>{ru ? "Время ожидания истекло. Новых проверок не будет." :
      "The waiting period has ended. No further checks are scheduled."}</div>}
  </Callout>;
}

function RunProgress({ row }: { row: Plan }) {
  const { lang, t } = useI18n();
  const ru = lang === "ru";
  if (row.state === "COMPLETED") return null; // Only the verified master below can announce readiness.
  if (row.state === "CANCELLED") return <strong>{ru ? "Задание отменено" : "Job cancelled"}</strong>;
  if (row.state === "FAILED" || row.state === "DEAD_LETTER") {
    return <div className="stack-sm">
      <strong>{t.enums.jobState[row.state]}</strong>
      <small translate="no">{row.phase} · {row.state}</small>
    </div>;
  }
  if (row.phase === "POLLING" && row.poll_wait) return <PollNotice wait={row.poll_wait} />;
  if (row.phase === "MASTER") return <strong>{ru ? "Подготовка мастера для Review" : "Preparing the master for Review"}</strong>;
  if (row.phase === "WAIT_RESTART") return <strong>{ru ? "Нужен перезапуск" : "Restart required"}</strong>;
  if (row.phase === "SUBMITTING") return <strong>{row.mode === "META" ?
    (ru ? "Отправляем запрос в Meta" : "Sending request to Meta") :
    (ru ? "Отправляем запрос симулятору" : "Sending request to the simulator")}</strong>;
  return <strong>{(row.state && t.enums.jobState[row.state]) || (ru ? "Статус уточняется" : "Checking status")}</strong>;
}

function localTime(iso: string, locale: string) {
  return <time dateTime={iso}>{new Date(iso).toLocaleString(locale, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "shortOffset",
  })}</time>;
}

export function MuseConnection() {
  const { accounts } = useCurrentAccount();
  const { lang } = useI18n();
  const active = accounts.filter(a => a.status === "ACTIVE");
  const serverLabel = lang === "ru" ? "Мой сервер" : "My server";
  const badge = <Badge tone="warn">MOCK · $0</Badge>;
  if (!active.length) return <Card title={"Muse Video 2 · " + serverLabel} meta={badge}>
    <div className="stack-sm">
      <p>{lang === "ru" ? "Для локальной проверки нужен активный аккаунт." : "An active account is required for the offline test."}</p>
      <div><ButtonLink to="/accounts">{lang === "ru" ? "Аккаунты" : "Accounts"}</ButtonLink></div>
    </div>
  </Card>;
  return <div className="grid grid-2">
    <Card title="Muse Video 2" meta={badge}>
      <p>{lang === "ru" ? "Проверка без ключа и подключения к Meta. Выберите аккаунт для настройки в Workflow Studio."
        : "Offline rehearsal without a key or a Meta account. Choose an account to set up in Workflow Studio."}</p>
      <div className="row wrap">{active.map(a =>
        <ButtonLink key={a.id} to={studio(a.slug)}>Muse · {a.name}</ButtonLink>)}</div>
    </Card>
    <Card title={serverLabel} icon={<Server aria-hidden />} meta={badge}>
      <p>{lang === "ru" ? "Сохраните адрес и ID видеомодели. Локальный тест пройдёт без ключа, обращения к серверу и генерации."
        : "Save the address and video model ID. The offline test uses no key, makes no server requests and runs no model."}</p>
      <div className="row wrap">{active.map(a =>
        <ButtonLink key={a.id} to={studio(a.slug, true)}>{serverLabel} · {a.name}</ButtonLink>)}</div>
    </Card>
  </div>;
}

type TestInput = { prompt: string; scenario: string };

function NewTest({ inputKey, promptBox, busy, options, onEdit, onSave }: {
  inputKey: string[]; promptBox: React.RefObject<HTMLTextAreaElement | null>; busy: boolean;
  options: string[][]; onEdit: () => void; onSave: (input: TestInput, keyboard: boolean) => void;
}) {
  const { lang } = useI18n();
  const client = useQueryClient();
  const [input, setInput] = useState(() => client.getQueryData<TestInput & { uncertain?: boolean }>(inputKey) ??
    { prompt: "", scenario: "normal" });
  function edit(change: Partial<TestInput>) {
    const next = { ...input, ...change, uncertain: false };
    setInput(next);
    client.setQueryData(inputKey, next);
    onEdit();
  }
  return <>
    {input.uncertain && <p role="alert">{lang === "ru" ? "Сохранение не подтверждено. Проверьте список версий." :
      "Save not confirmed. Check saved versions."}</p>}
    <label className="stack">{lang === "ru" ? "Описание нового теста" : "New test prompt"}
      <textarea ref={promptBox} className="input" rows={3} maxLength={240} value={input.prompt}
        disabled={busy} onChange={e => edit({ prompt: e.target.value })} />
    </label>
    <label className="stack">{lang === "ru" ? "Сценарий проверки" : "Test scenario"}
      <select className="input" value={input.scenario} disabled={busy} onChange={e => edit({ scenario: e.target.value })}>
        {options.map(([id,label]) => <option key={id} value={id}>{label}</option>)}
      </select>
    </label>
    <p className="muted">{lang === "ru" ? "Сохраните версию. На следующем экране запустите тест и дождитесь ссылки на Review." :
      "Save the version, then start the test on the next screen and wait for the Review link."}</p>
    <div><Button disabled={!input.prompt.trim() || busy} variant="primary" onClick={e => onSave(input, e.detail === 0)}>
      {lang === "ru" ? "Сохранить версию" : "Save version"}</Button></div>
  </>;
}

export function MuseStudio({ slug, name, doc, serverMode }: {
  slug: string; name: string; doc: string | null; serverMode: boolean;
}) {
  const { lang, locale } = useI18n();
  const t = (ru: string, en: string) => lang === "ru" ? ru : en;
  const { accounts, account } = useCurrentAccount();
  const navigate = useNavigate();
  const client = useQueryClient();
  const location = useLocation();
  const navigation = useNavigationType();
  const focusSaved = useRef(!!doc && navigation === "PUSH" && location.state?.savedTest === doc);
  const reviewStart = useRef<HTMLParagraphElement>(null);
  const [serverId, setServerId] = useState<string | null>(null);
  const base = root(slug);
  const target = base + "/" + encodeURIComponent(doc ?? "");
  const plans = useQuery({ queryKey: ["muse", slug], enabled: !doc, refetchOnMount: "always",
    retry: false,
    queryFn: async ({ signal }) => {
      const data = await api<List>(base, "GET", undefined, { signal });
      if (data.account_id !== account?.id || data.mode !== "MOCK" ||
          (data.servers !== undefined && (!Array.isArray(data.servers) || !data.servers.every(validServer))))
        throw new ApiError(409, "MUSE_WORKFLOW_CHANGED", "MUSE_WORKFLOW_CHANGED");
      return data;
    } });
  const documentKey = museDocumentKey(slug, account?.id, doc);
  const active = useQuery({ queryKey: documentKey, enabled: !!doc && validDoc(doc), retry: false,
    refetchOnMount: "always",
    queryFn: async ({ signal }) => {
      const row = await api<Plan>(target, "GET", undefined, { signal });
      if (row.id !== doc || row.account_id !== account?.id || !validMuseProvider(row))
        throw new ApiError(409, "MUSE_WORKFLOW_CHANGED", "MUSE_WORKFLOW_CHANGED");
      return row;
    },
    refetchInterval: q => {
      const row = q.state.data;
      return row?.job_id && !["COMPLETED","FAILED","CANCELLED","DEAD_LETTER"].includes(row.state ?? "") ? 2500 : false;
    } });
  const connect = useConnectMuse(base, () => plans.refetch());
  const row = active.isSuccess && active.isFetchedAfterMount ? active.data : undefined;
  const list = plans.isSuccess && plans.isFetchedAfterMount ? plans.data : undefined;
  const promptBox = useRef<HTMLTextAreaElement>(null);
  const focusAfterConnect = useRef(false);
  useLayoutEffect(() => {
    if (!focusAfterConnect.current || connect.isPending || plans.isFetching) return;
    focusAfterConnect.current = false;
    // The local read verifies the account even when the POST reply was lost.
    // Leave focus alone if the user moved on while waiting.
    if (list?.connected && document.activeElement === document.body) promptBox.current?.focus();
  }, [connect.isPending, plans.isFetching, list?.connected]);
  // The URL selects a workspace, but a saved document always describes its own provider.
  const server = row ? !!row.server : serverMode;
  const external = row?.mode === "META";
  const offer = row?.mode === "MOCK" && !server && row.scenario === "normal" && validUlid(row.job_id) &&
    validDigest(row.sha256) && verifiedMaster(row) && validOffer(row.external_offer) ? row.external_offer : undefined;
  const servers = list?.servers ?? [];
  const selected = servers.find(s => s.id === serverId) ?? (serverId === null && servers.length === 1 ? servers[0] : undefined);
  const history = list?.plans.filter(p => validDoc(p.id) && (p.server_id != null) === server) ?? [];
  // Only a freshly verified list can mount the form. Never share prompts between profiles.
  const inputKey = ["muse-input", slug, account?.id ?? "", server ? "server" : "muse",
    server ? selected?.id ?? "" : "", server ? selected?.model ?? "" : ""];
  const saveKey = ["save", ...inputKey];
  const saving = useIsMutating({ mutationKey: saveKey, exact: true }) > 0;
  const onForm = useRef(false);
  useLayoutEffect(() => {
    onForm.current = true;
    return () => { onForm.current = false; };
  }, []);
  const save = useMutation({
    mutationKey: saveKey, retry: false,
    mutationFn: async ({ prompt, scenario }: TestInput) => {
      const profile = server ? selected?.id : undefined;
      if (server && !profile) throw new Error("SERVER_PROFILE_MISSING");
      const saved = await api<{ id: string; payload: { account_id: string; server_id?: string } }>(
        base, "POST", { prompt, scenario, server_id: profile });
      if (!validDoc(saved.id) || saved.payload?.account_id !== account?.id || saved.payload.server_id !== profile)
        throw new ApiError(409, "MUSE_WORKFLOW_CHANGED", "MUSE_WORKFLOW_CHANGED");
      return saved;
    },
    onSuccess: () => client.removeQueries({ queryKey: inputKey, exact: true }),
    onSettled: async (_, error, input) => {
      if (!error && onForm.current) return; // Normal success opens the exact saved version.
      if (error && !onForm.current) client.setQueryData(inputKey, { ...input, uncertain: true });
      // Returning before the POST settles can start a list read that predates the save.
      const filter = { queryKey: ["muse", slug], exact: true };
      await client.cancelQueries(filter);
      await client.invalidateQueries(filter);
    },
  });
  // The cache follows the write. Navigation belongs only to the still-mounted form.
  const saveHere = (input: TestInput, keyboard: boolean) => {
    if (client.isMutating({ mutationKey: saveKey, exact: true })) return;
    save.mutate(input, {
      onSuccess: saved => navigate(studio(slug, server) + "&doc=" + saved.id,
        { state: keyboard ? { savedTest: saved.id } : null }),
    });
  };
  useLayoutEffect(() => {
    if (!focusSaved.current || !row) return;
    focusSaved.current = false;
    if (row.mode === "MOCK" && !row.job_id && document.visibilityState === "visible" &&
        (document.activeElement === document.body || document.activeElement?.id === "main"))
      reviewStart.current?.focus();
  }, [row]);
  // A return via the saved list mounts a new form while the previous POST may still be pending.
  const action = {
    mutationKey: documentKey, retry: false,
    onSettled: async () => {
      if (account?.id && doc) notifyLaunch(account.id, doc);
      // Discard any read started before the write, including when its reply was lost.
      const filter = { queryKey: documentKey, exact: true };
      await client.cancelQueries(filter);
      await client.invalidateQueries(filter);
    },
  };
  const pending = useIsMutating({ mutationKey: documentKey, exact: true }) > 0;
  // Keep the request that was in flight at entry, even after its cache entry expires.
  // useIsMutating above notifies this keyed form when the request settles.
  const [resuming, setResuming] = useState(() => client.getMutationCache().find({
    mutationKey: documentKey, exact: true, status: "pending",
  }));
  const busy = pending || active.fetchStatus !== "idle";
  const submit = (send: () => void) => {
    if (!client.isMutating({ mutationKey: documentKey })) send();
  };
  const start = useMutation({ ...action, meta: { intent: "run" },
    mutationFn: (sha256: string) => api(target + "/run", "POST", { sha256, confirmed: true }) });
  const recheck = useMutation({ ...action, meta: { intent: "recheck" },
    mutationFn: ({ sha256, job_id, operation_id }: Plan) => api(target + "/recheck", "POST",
      { sha256, job_id, operation_id, confirmed: true }) });
  const stopped = ["COMPLETED", "FAILED", "CANCELLED", "DEAD_LETTER"].includes(row?.state ?? "");
  const conflict = row?.phase === "CHECK_REQUIRED" && row.state === "FAILED" && row.blocking_reason === "SOURCE_CONFLICT";
  const idConflict = row?.phase === "OUTCOME_UNKNOWN" && row.state === "FAILED" && !row.operation_id &&
    row.blocking_reason === "OPERATION_CONFLICT";
  const rejected = row?.phase === "CHECK_REQUIRED" && row.state === "FAILED" && !!row.server && !!row.operation_id &&
    row.blocking_reason === "PROVIDER_REJECTED";
  const invalidMedia = row?.phase === "CHECK_REQUIRED" && row.state === "FAILED" && !!row.operation_id &&
    row.blocking_reason === "MEDIA_INVALID";
  const unverified = external && row.phase === "CHECK_REQUIRED" && row.blocking_reason === "DELIVERY_UNVERIFIED";
  const options = [
    ["normal", t("Обычный запуск", "Normal run")],
    ["restart", t("Перезапуск после сохранения ID", "Restart after saving the ID")],
    ["lost", t("Потеря ответа до получения ID", "Lose the response before the ID")],
  ];
  const current = doc ? active : plans;
  const sending = connect.isPending || save.isPending || pending;
  const invalid = !!doc && !validDoc(doc);
  const startError = start.error ?? (resuming?.meta?.intent === "run" && resuming.state.error);
  const recheckError = recheck.error ?? (resuming?.meta?.intent === "recheck" && resuming.state.error);
  const error = current.error ?? (doc ? (!row?.job_id && startError) ||
    (row?.phase === "CHECK_REQUIRED" && !rejected && !invalidMedia && recheckError) : save.error ?? (!list?.connected && connect.error));
  const code = error instanceof ApiError ? error.code : null;
  const recover = () => {
    setResuming(undefined);
    start.reset();
    recheck.reset();
    save.reset();
    connect.reset();
    void current.refetch();
  };
  const problem = () => {
    if (invalid || code === "MUSE_WORKFLOW_MISSING") return t("Версия не найдена в этом аккаунте.", "Version not found for this account.");
    if (code === "SERVER_PROFILE_MISSING" || code === "SERVER_PROFILE_CHANGED")
      return t("Не удалось подтвердить профиль сервера для этого аккаунта.", "Could not verify the server profile for this account.");
    if (code === "STALE_VERSION") return t("Описание уже занято. Откройте сохранённую версию или измените описание.",
      "This prompt is already in use. Open the saved version or change the prompt.");
    if (code === "MUSE_FFMPEG_REQUIRED") return t("Для локального теста нужен FFmpeg. Проверьте установку.",
      "The offline test requires FFmpeg. Check the installation.");
    if (code === "MUSE_START_BLOCKED") return t("Запуск заблокирован. Проверьте версию и состояние очереди.",
      "Start blocked. Check the saved version and queue status.");
    if (code === "SOCIAL_ACCOUNT_INACTIVE") return t("Выберите активный аккаунт.", "Choose an active account.");
    if (error instanceof ApiError && error.status === 409)
      return t("Данные изменились. Обновите состояние перед открытием результата.",
        "The saved data changed. Refresh the state before opening the result.");
    if (current.isError) return t("Не удалось получить состояние. Обновление не запускает задание.",
      "Could not read the state. Refreshing will not start a job.");
    if (save.isError) return t("Сохранение не подтверждено. Проверьте список версий.",
      "Save not confirmed. Check saved versions.");
    return t("Действие не подтверждено. Обновите состояние перед повтором.",
      "Action not confirmed. Refresh the state before trying again.");
  };
  return <main className="export-studio muse-studio">
    <nav>
      <Link to="/providers"><ArrowLeft size={16}/> {t("Провайдеры", "Providers")}</Link>
      <Link to={accountPath(slug, "workflow-studio")}><Workflow size={16}/> Workflow Studio</Link>
    </nav>
    <div className="export-heading">
      <div><h1>{server ? t("Мой сервер", "My server") : "Muse Video 2"}</h1><p>Workflow Studio → Queue → Review</p></div>
      <label>{t("Аккаунт", "Account")}
        <select className="input" value={slug} onChange={e => navigate(studio(e.target.value, server))}>
          {accounts.filter(a => a.slug === slug || a.status === "ACTIVE").map(a =>
            <option key={a.id} value={a.slug}>{a.name} · {a.slug}</option>)}
        </select>
      </label>
    </div>
    <div className="stack">
      <Card title={name} meta={(!doc || row) && <Badge tone="warn">{external ? "Meta · Muse Video 2" : "MOCK · $0"}</Badge>}>
        <div className="stack">
          {external ? <span>{t("Запрос в Meta. Оценка ", "Meta request. Estimate ")}{metaEstimate(locale)}.
            {t(" Фактическая сумма не подтверждена.", " Actual charge unconfirmed.")}</span> :
          (!doc || row) && <span>{server ? t("Локальная имитация без сети и ключей. Модель не запускается.",
            "Offline simulation without keys. No model runs.") :
            t("Имитация без сети. Описание не влияет на видео.", "Offline simulation. The prompt does not affect the video.")}{" "}
            {t("Исходник — цветовой тест со звуком, 15 секунд, 720 × 1280. После успешной сборки мастер в Review — 1080 × 1920.",
              "The source is a 15-second colour test with sound at 720 × 1280. After rendering, the master in Review is 1080 × 1920.")}</span>}
          {(invalid || error) && <div className="stack-sm">
            <span role="alert">{problem()}</span>
            {!invalid && <div><Button disabled={current.isFetching || sending} onClick={recover}>
              {t("Обновить состояние", "Refresh state")}</Button></div>}
          </div>}
          {!invalid && !error && !row && !list && <span role="status">{t("Загружаем версию…", "Loading…")}</span>}
          {!doc && list && !server && !list.connected && <div><Button variant="primary" disabled={connect.isPending}
            onClick={event => {
              focusAfterConnect.current = event.detail === 0;
              connect.mutate();
            }}>{t("Подключить имитацию", "Connect simulator")}</Button></div>}
          {!doc && list && server && <>
            {servers.length > 0 && <label>{t("Профиль сервера", "Server profile")}
              <select className="input" value={selected?.id ?? (serverId === "" ? "" : "choose")}
                disabled={save.isPending} onChange={e => { setServerId(e.target.value); save.reset(); }}>
                <option disabled value="choose">{t("Выберите профиль", "Choose a profile")}</option>
                {servers.map(s => <option key={s.id} value={s.id}>{s.model} · {s.origin}</option>)}
                <option value="">{t("+ Новый профиль", "+ New profile")}</option>
              </select>
            </label>}
            {(servers.length === 0 || serverId === "") && <ServerProfileForm base={base} accountId={list.account_id}
              saved={setServerId} refresh={() => void plans.refetch()} />}
            {selected && <ServerIdentity server={selected} />}
          </>}
          {!doc && (server ? selected : list?.connected) && (saving && !save.isPending ?
            <p role="status">{t("Ждём подтверждения сохранения…", "Waiting for save confirmation…")}</p> :
            <NewTest key={JSON.stringify(inputKey)} inputKey={inputKey} promptBox={promptBox} busy={save.isPending}
              options={options} onEdit={() => { if (save.isError) save.reset(); }} onSave={saveHere} />)}
          {doc && <div><ButtonLink to={studio(slug, server)}>{external || !row ? t("Сохранённые версии", "Saved versions") :
            server ? t("Тесты сервера", "Server tests") :
            t("Все тесты аккаунта", "All account tests")}</ButtonLink></div>}
        </div>
      </Card>
      {row && <Card title={"v1 · " + row.prompt} meta={external ? "Meta" :
        offer ? "MOCK" : options.find(([id]) => id === row.scenario)?.[1]}>
        <div className="stack" aria-live="polite">
          {row.server && <ServerIdentity server={row.server} />}
          {pending && <p role="status">{t("Ждём подтверждения. Повторять действие не нужно.",
            "Waiting for confirmation. No need to retry.")}</p>}
          {!row.job_id ? <>
            <p tabIndex={-1} ref={reviewStart}>{t("Запуск подтверждает использование собственного тестового сигнала для локальной проверки.",
              "Starting confirms the use of the locally generated test signal for this rehearsal.")}</p>
            <div><Button variant="primary" disabled={busy || !!startError}
              onClick={() => submit(() => start.mutate(row.sha256))}>
              {t("Запустить тест", "Start test")}</Button></div>
          </> : <>
            <RunProgress row={row} />
            <MuseMaster slug={slug} row={row} />
            <div><ResultLink to={"/queue?" + new URLSearchParams({ account: slug, job: row.job_id, museDoc: doc! })}>
              Queue · {row.job_id}</ResultLink></div>
            {row.operation_id && <code>{row.operation_id}</code>}
            {row.phase === "WAIT_RESTART" && !stopped && <p>{t("ID сохранён. Закройте окно приложения KadrDeck, снова откройте Factory.exe и выберите этот тест. Очередь продолжит работу автоматически.",
              "ID saved. Close the KadrDeck desktop window, reopen Factory.exe and select this test. The queue resumes automatically.")}</p>}
            {idConflict && <p role="alert">{t(
              "Не удалось однозначно связать ID операции с заданием. Повторная отправка заблокирована.",
              "The operation ID could not be matched to a single job. Resubmission is blocked.")}</p>}
            {!idConflict && row.phase === "OUTCOME_UNKNOWN" && <p role="alert">{row.server ?
              t("ID операции не подтверждён. Повторная отправка заблокирована. Обращений к вашему серверу не было.",
                "The operation ID is unconfirmed. Resubmission is blocked. Your server was never contacted.") :
              t("ID операции не подтверждён. Операция могла начаться. Повторная отправка заблокирована до сверки.",
                "The operation ID is unconfirmed. The operation may have started. Resubmission is blocked pending reconciliation.")}</p>}
            {conflict && <p role="alert">{t(
              "Файл уже есть в этом аккаунте. Проверьте происхождение и права на исходник. Мастер для этого задания не создан.",
              "This file already exists in this account. Check its origin and source rights. No master was created for this job.")}</p>}
            {rejected && <p role="alert">{t(
              "Симулятор сервера отклонил запрос. Повторная отправка заблокирована.",
              "The server simulator rejected the request. Resubmission is blocked.")}</p>}
            {invalidMedia && <p role="alert">{t(
              "Полученное видео не прошло проверку. Мастер не создан. Повторная отправка заблокирована.",
              "The received video failed validation. No master was created. Resubmission is blocked.")}</p>}
            {unverified && <p role="alert">{t(
              "Не удалось подтвердить файл от Meta для Review. Повторная отправка заблокирована.",
              "The file from Meta could not be verified for Review. Resubmission is blocked.")}</p>}
            {!unverified && !conflict && !rejected && !invalidMedia && row.phase === "CHECK_REQUIRED" && row.operation_id && <div className="stack">
              {!external && row.state === "FAILED" && row.recheck ? <>
                <span>{t("Время ожидания истекло. Повторной отправки не будет.",
                  "The wait expired. The request will not be resubmitted.")}</span>
                {row.recheck.eligible ? <div>
                  <p>{t("Проверка выполнится один раз. Если видео готово, MP4 поступит в Review.",
                    "This checks once. If the video is ready, the MP4 will go to Review.")}</p>
                  <Button disabled={busy || !!recheckError} onClick={() => submit(() => recheck.mutate(row))}>
                    {t("Проверить сохранённый ID", "Check saved ID")}</Button>
                </div> : row.recheck.available_at ? <div>
                  {t("Проверка доступна не раньше ", "Check available no earlier than ")}
                  {localTime(row.recheck.available_at, locale)}{" "}
                  {!error && <Button disabled={busy} onClick={() => void active.refetch()}>
                    {t("Обновить состояние", "Refresh state")}</Button>}
                </div> : <span>{t("Срок ограничения неизвестен. Проверка заблокирована.",
                  "The provider delay is unknown. Checking is blocked.")}</span>}
              </> : <span>{t("Автоматические проверки остановлены. Повторная отправка заблокирована.",
                "Automatic checks stopped. Resubmission is blocked.")}</span>}
            </div>}
            {!stopped && ["RECHECK_QUEUED", "RECHECK_STARTED"].includes(row.phase ?? "") &&
              <p>{t("Проверяем сохранённый ID без новой генерации.", "Checking the saved ID without a new generation.")}</p>}
          </>}
          <small>SHA-256 · {row.sha256}</small>
          {row.source_sha256 && <small>{t("Исходник","Source")} SHA-256 · {row.source_sha256}</small>}
          {row.counts && <small>POST × {row.counts.create} · GET {t("статус","status")} × {row.counts.status} · GET MP4 × {row.counts.content}</small>}
        </div>
      </Card>}
      {row && offer && !pending && <MuseMetaOffer key={[row.sha256, offer.request_sha256, offer.enabled].join(":")}
        slug={slug} source={row} offer={offer} refreshing={active.isFetching} />}
      {!doc && history.length > 0 && <Card title={t("Сохранённые версии", "Saved versions")}>
        <div className="stack">{history.map(p => {
          // Identical prompts can belong to different profiles. Include the saved
          // profile in the link name, independently of the new-test picker.
          const pinned = servers.find(s => s.id === p.server_id);
          return <Link key={p.id} to={studio(slug, server) + "&doc=" + p.id}>
            <span>{p.external && "Meta · "}{p.prompt}</span>
            {server && <div className="field__hint">{pinned ?
              <span translate="no">{pinned.model} · {pinned.origin}</span> :
              t("Профиль отсутствует в списке", "Profile not listed")}</div>}
          </Link>;
        })}</div>
      </Card>}
    </div>
  </main>;
}
