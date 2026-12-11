import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { Button, Card, Field } from "../components/primitives";
import { useLocalCopy } from "./socialTools";
import { socialPath } from "./socialTypes";

const REGISTRATION_URL = "https://socpublic.com/?i=8564818&slide=3";

interface Posted {
  job_id: string;
  post_id: string;
  url: string;
  edit_id: string;
  artifact_id: string;
  sha256: string;
}

interface Draft {
  post: Posted;
  cap_rub: string | null;
  total_cost_rub: null;
  spent_rub: null;
  remaining_budget_rub: null;
}

interface LocalState {
  connection: "KEY_STORED" | "NO_KEY" | "VAULT_UNAVAILABLE";
  posts: Posted[];
  draft: Draft | null;
}

interface Observation {
  balance_rub: string;
  services: { id: string; name: string; category: string; min: number; max: number; rate_per_1000_rub: string }[];
  order: { id: string; state: string; remaining_executions: string; per_execution_rub: string } | null;
}

export function SocpublicCard({ slug }: { slug: string }) {
  const t = useLocalCopy();
  const base = socialPath(slug) + "/socpublic";
  const local = useQuery({ queryKey: ["socpublic", slug], retry: false,
    queryFn: ({ signal }) => api<LocalState>(base, "GET", undefined, { signal }) });
  const credential = useRef<HTMLInputElement>(null);
  const sectionId = useId();
  const locked = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [orderId, setOrderId] = useState("");
  const [observed, setObserved] = useState<Observation | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [cap, setCap] = useState<string | null>(null);
  const draft = local.data?.draft;
  const postId = selected ?? draft?.post.job_id ?? "";
  const disabled = busy || local.isPending || local.isError;

  const errors: Record<string, string> = {
    SOCPUBLIC_PROVIDER_REFUSED: t("Socpublic отклонил запрос. Проверьте ключ и разрешённый исходящий IP с активным Happ.",
      "Socpublic refused the request. Check the key and the allowed outbound IP while Happ is active."),
    SOCPUBLIC_INVALID_KEY: t("Проверьте формат API-ключа.", "Check the API key format."),
    SOCPUBLIC_TIMEOUT: t("Socpublic не ответил вовремя. Проверку можно запустить вручную.", "Socpublic timed out. You can try the read again manually."),
    SOCPUBLIC_REPLY_UNVERIFIED: t("Ответ Socpublic не соответствует проверяемому формату.", "The Socpublic response could not be validated."),
    SOCPUBLIC_POST_REQUIRED: t("Выберите подтверждённый пост этого аккаунта.", "Select a confirmed post from this account."),
    SOCPUBLIC_VAULT_UNAVAILABLE: t("Диспетчер учётных данных Windows недоступен.", "Windows Credential Manager is unavailable."),
    SOCPUBLIC_NO_KEY: t("Сначала сохраните API-ключ.", "Save an API key first."),
  };
  const statusLabels: Record<string, string> = {
    PENDING: t("Ожидает", "Pending"), IN_PROGRESS: t("В работе", "In progress"),
    PROCESSING: t("Обрабатывается", "Processing"), COMPLETED: t("Завершён", "Completed"),
    PARTIAL: t("Частично выполнен", "Partially completed"), CANCELED: t("Остановлен", "Canceled"),
  };

  async function run(action: () => Promise<void>) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await action();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.code : null;
      setError((code && errors[code]) || t("Запрос не выполнен. Проверьте параметры и доступность сервиса.",
        "The request failed. Check the inputs and service availability."));
    } finally {
      setBusy(false);
      locked.current = false;
    }
  }

  function saveCredential(event: FormEvent) {
    event.preventDefault();
    const input = credential.current;
    if (!input?.value || locked.current) return;
    const key = input.value;
    input.value = "";
    void run(async () => {
      setObserved(null);
      await api(base + "/credential", "PUT", { key });
      await local.refetch();
      setNotice(t("Ключ сохранён. Соединение ещё не проверено.", "Key saved. Connection has yet to be verified."));
    });
  }

  return <Card title="Socpublic"><div className="stack">
    <p>{t("Подключение для чтения и локальные черновики продвижения.", "Read-only connection and local promotion drafts.")}</p>
    <div className="row wrap">
      <a className="btn" href={REGISTRATION_URL} target="_blank" rel="noopener noreferrer sponsored"
        aria-describedby={sectionId + "-affiliate"}>
        {t("Создать аккаунт Socpublic", "Create a Socpublic account")}
      </a>
      <span id={sectionId + "-affiliate"}>{t("Партнёрская ссылка", "Affiliate link")}</span>
    </div>
    <p>{t("Для существующего аккаунта сохраните API-ключ. В кабинете Socpublic разрешите исходящий IP Factory при активном Happ.",
      "For an existing account, save your API key. Allow Factory’s outbound IP with Happ active in the Socpublic account.")}</p>
    {local.isPending && <p role="status">{t("Загрузка настроек Socpublic…", "Loading Socpublic settings…")}</p>}
    {local.isError && <p role="alert">{t("Настройки Socpublic недоступны.", "Socpublic settings are unavailable.")}{" "}
      <Button onClick={() => void local.refetch()}>{t("Обновить настройки", "Reload settings")}</Button></p>}
    {local.data?.connection === "VAULT_UNAVAILABLE"
      ? <p>{errors.SOCPUBLIC_VAULT_UNAVAILABLE}</p>
      : <form className="stack" aria-labelledby={sectionId + "-connection"} onSubmit={saveCredential}>
        <h3 id={sectionId + "-connection"}>{t("Подключение", "Connection")}</h3>
        <Field htmlFor={sectionId + "-key"} label={t("API-ключ Socpublic", "Socpublic API key")}>
          <input id={sectionId + "-key"} ref={credential} type="password" autoComplete="off"
            minLength={16} maxLength={256} required />
        </Field>
        <div className="btn-row">
          <Button type="submit" disabled={disabled}>{t("Сохранить ключ", "Save key")}</Button>
          {local.data?.connection === "KEY_STORED" && <Button disabled={busy} onClick={() => void run(async () => {
            setObserved(null);
            await api(base + "/credential", "DELETE");
            await local.refetch();
            setNotice(t("Ключ удалён.", "Key removed."));
          })}>{t("Удалить ключ", "Remove key")}</Button>}
        </div>
      </form>}
    {local.data?.connection === "KEY_STORED" && <form className="stack" aria-labelledby={sectionId + "-reads"} onSubmit={event => {
      event.preventDefault();
      void run(async () => {
        setObserved(null);
        const result = await api<Observation>(base + "/inspect", "POST", { order_id: orderId || null });
        setObserved(result);
        setNotice(t("Чтение Socpublic подтверждено.", "Socpublic read verified."));
      });
    }}>
      <h3 id={sectionId + "-reads"}>{t("Баланс и заказы", "Balance and orders")}</h3>
      {!observed && <p>{t("Ключ сохранён. Соединение ещё не проверено.", "Key saved. Connection has yet to be verified.")}</p>}
      <Field htmlFor={sectionId + "-order"} label={t("ID существующего заказа (необязательно)", "Existing order ID (optional)")}>
        <input id={sectionId + "-order"} value={orderId} onChange={event => setOrderId(event.target.value)} inputMode="numeric"
          pattern="[1-9][0-9]{0,18}" maxLength={19} />
      </Field>
      <div><Button type="submit" disabled={disabled}>{t("Проверить соединение и прочитать данные", "Verify connection and read data")}</Button></div>
    </form>}
    <div role="status" aria-atomic="true">{busy ? t("Запрос выполняется…", "Request in progress…") : notice}</div>
    <div role="alert">{error}</div>
    {observed && <div className="stack">
      <p>{t("Рекламный баланс Socpublic", "Socpublic advertising balance")} · <strong>{observed.balance_rub} RUB</strong></p>
      <details>
        <summary>{t("Каталог услуг", "Service catalog")} ({observed.services.length})</summary>
        <p>{t("Ставки приведены за 1000 выполнений без комиссии. Они не показывают полную стоимость.",
          "Rates are per 1,000 executions, before commission. They do not show the total cost.")}</p>
        <ul className="social-list">{observed.services.map(service => <li key={service.id}>
          <strong>{service.name}</strong> · {service.category} · #{service.id}
          <div>{service.rate_per_1000_rub} RUB · {t("Количество", "Quantity")} {service.min}–{service.max}</div>
        </li>)}</ul>
      </details>
      {observed.order && <details open>
        <summary>{t("Платный заказ Socpublic", "Paid Socpublic order")} #{observed.order.id}</summary>
        <p>{statusLabels[observed.order.state] ?? t("Статус неизвестен", "Unknown status")} ·{" "}
          {t("Осталось выполнений", "Executions remaining")} {observed.order.remaining_executions} ·{" "}
          {observed.order.per_execution_rub} RUB {t("за выполнение", "per execution")}</p>
        <p>{t("Фактический расход, остаток бюджета и связь заказа с постом не подтверждены.",
          "Actual spend, remaining budget, and the order’s post are unverified.")}</p>
      </details>}
    </div>}
    <h3 id={sectionId + "-draft"}>{t("Черновик продвижения", "Promotion draft")}</h3>
    {local.data && local.data.posts.length === 0 && <p>{t("Для черновика нужна подтверждённая публикация X этого аккаунта.",
      "A draft needs a confirmed X publication from this account.")}</p>}
    {local.data && local.data.posts.length > 0 && <form className="stack" aria-labelledby={sectionId + "-draft"} onSubmit={event => {
      event.preventDefault();
      void run(async () => {
        await api<Draft>(base + "/draft", "PUT", { job_id: postId, cap_rub: (cap ?? draft?.cap_rub) || null });
        await local.refetch();
        setNotice(t("Черновик сохранён локально.", "Draft saved locally."));
      });
    }}>
      <Field htmlFor={sectionId + "-post"} label={t("Подтверждённый пост X", "Confirmed X post")}>
        <select id={sectionId + "-post"} value={postId} onChange={event => setSelected(event.target.value)} required>
          <option value="">{t("Выберите пост", "Choose a post")}</option>
          {local.data.posts.map(post => <option key={post.job_id} value={post.job_id}>{post.url}</option>)}
        </select>
      </Field>
      <Field htmlFor={sectionId + "-cap"} label={t("Плановый лимит, RUB (необязательно)", "Planning cap, RUB (optional)")}>
        <input id={sectionId + "-cap"} inputMode="decimal" pattern="(0|[1-9][0-9]{0,11})([.][0-9]{1,2})?" maxLength={15}
          value={cap ?? draft?.cap_rub ?? ""} onChange={event => setCap(event.target.value)} />
      </Field>
      <div><Button type="submit" disabled={disabled || !postId}>{t("Сохранить черновик", "Save draft")}</Button></div>
    </form>}
    {draft && <p>{t("Сохранённый пост", "Saved post")} ·{" "}
      <a href={draft.post.url} target="_blank" rel="noopener noreferrer">X #{draft.post.post_id}</a>
      {draft.cap_rub && <> · {t("Плановый лимит", "Planning cap")} {draft.cap_rub} RUB</>}
    </p>}
    <p>{t("Полная стоимость не подтверждена. Factory не отправляет и не останавливает заказы Socpublic.",
      "The total cost is unverified. Factory does not submit or stop Socpublic orders.")}</p>
  </div></Card>;
}
