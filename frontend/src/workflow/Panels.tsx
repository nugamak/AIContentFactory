import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { onlyPlayer } from "./MediaPreview";
import {
  ArrowDown,
  ArrowUpRight,
  Check,
  ChevronRight,
  CircleAlert,
  Link2,
  ListVideo,
  Plug,
  Search,
  ShieldCheck,
  Trash2,
  Unlink,
  X,
} from "lucide-react";
import { choices, icons } from "./Board";
import { library, readiness, route, tools, type Feed } from "./feed";
import {
  briefRule,
  kinds,
  mayConnect,
  ports,
  titles,
  type Flow,
  type Graph,
  type Kind,
  type Step,
  type Text,
} from "./graph";

export function Modal({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    const trigger = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      className="wf-modal"
      aria-labelledby="wf-dialog-title"
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <header>
          <h2 id="wf-dialog-title">{title}</h2>
          <button aria-label="Закрыть / Close" onClick={close}>
            <X />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
export type Context = { feed: Feed; t: Text };
export function External({ feed, path, children }: { feed: Feed; path: string; children: ReactNode }) {
  const href = route(feed, path);
  return href ? (
    <a className="wf-ext" href={href}>
      {children}
      <ArrowUpRight />
    </a>
  ) : (
    <span className="wf-ext muted" aria-disabled="true">
      {children} · {href ?? "Factory"}
    </span>
  );
}
export function Tools({ feed, t }: Context) {
  const [q, set] = useState("");
  const lists = library(t).map((group) => ({
    ...group,
    items: group.items.filter(([path, label]) =>
      (label + " " + path).toLowerCase().includes(q.trim().toLowerCase()),
    ),
  }));
  return (
    <>
      <label className="wf-search">
        <Search />
        <input
          aria-label={t("Поиск разделов", "Find tools")}
          value={q}
          placeholder={t("Редактор, очередь, бюджет…", "Editor, queue, budget…")}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      {!lists.some((g) => g.items.length > 0) && <p>{t("Раздел не найден", "No matches")}</p>}
      {lists.map((g) =>
        g.items.length ? (
          <details open className="wf-toolbox" key={g.name + q}>
            <summary>{g.name}</summary>
            <div className="wf-catalog">
              {g.items.map(([path, label]) => (
                <External key={path} feed={feed} path={path}>
                  {label}
                </External>
              ))}
            </div>
          </details>
        ) : null,
      )}
    </>
  );
}
export function VideoShelf({ feed: f, t }: Context) {
  const [id, pick] = useState("");
  const items = f.runs?.flatMap((r) => r.items.filter((item) => item.run_id === r.id));
  const item = items?.find((i) => i.id === id) ?? items?.[0];
  const render = item?.approval_render;
  const artifact =
    render?.state === "READY" &&
    render.edit_version_id &&
    render.edit_version_id === item?.current_edit_version_id
      ? render.artifact_id
      : null;
  const clip = item ? "review?" + new URLSearchParams({ run: item.run_id, clip: item.id }) : "review";
  return (
    <section className="wf-shelf">
      <p>
        {t("Результаты аккаунта", "Account results")} · {f.account.name}
      </p>
      {!items ? (
        <p>{t("Данные Review недоступны.", "Review data unavailable.")}</p>
      ) : !item ? (
        <p>{t("В Review пока нет клипов.", "No clips in Review yet.")}</p>
      ) : (
        <>
          {items.length > 1 && (
            <label>
              {t("Клип", "Clip")}
              <select value={item.id} onChange={(e) => pick(e.target.value)}>
                {items.map((i) => (
                  <option value={i.id} key={i.id}>
                    {i.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <h3>{item.label}</h3>
          {artifact && f.live && !item.rights.blocked ? (
            <video
              key={artifact}
              controls
              playsInline
              preload="metadata"
              aria-label="Master"
              src={
                "/api/accounts/" +
                encodeURIComponent(f.account.slug) +
                "/content-items/" +
                encodeURIComponent(item.id) +
                "/approval-renders/" +
                encodeURIComponent(artifact)
              }
            />
          ) : (
            <p>
              {item.rights.blocked
                ? t("Ограничение прав", "Rights blocked")
                : t("Проверьте доступность master в Review.", "Check master availability in Review.")}
            </p>
          )}
          <small>
            {item.review_state} · {item.rights.class} ·{" "}
            {artifact ? "Master " + artifact.slice(-8) : render?.state}
          </small>
        </>
      )}
      <External feed={f} path={clip}>
        {item
          ? t("Открыть этот клип в Review", "Open this clip in Review")
          : t("Открыть Review", "Open Review")}
      </External>
      <External feed={f} path="content">
        {t("Библиотека видео", "Video library")}
      </External>
      <p>
        {t(
          "Просмотр здесь не засчитывается как одобрение. Решение принимается в Review для текущей версии.",
          "Watching here never authorizes a master. Decide on the current version in Review.",
        )}
      </p>
    </section>
  );
}
export function AccountInfo({ feed: f, t }: Context) {
  const a = f.account,
    day = f.session?.daily;
  return (
    <div className="wf-stack">
      <div className="wf-rows">
        {[
          [t("Аккаунт", "Account"), a.name + " · " + a.status],
          [t("Язык контента", "Content language"), a.language],
          [t("Часовой пояс", "Time zone"), a.timezone],
          [t("Лимит в день, USD", "Daily cap, USD"), a.budgets?.daily_usd ?? "—"],
          [
            "Daily",
            day
              ? day.time + " · " + (day.enabled ? t("включено", "on") : t("выключено", "off"))
              : f.session
                ? t("Нет профиля", "No profile")
                : "—",
          ],
          [t("Провайдер", "Gateway"), f.providers?.gateway.state ?? "—"],
          [t("Публикации", "Publishing"), f.hub?.mode ?? "—"],
        ].map(([key, v]) => (
          <p key={key}>
            <span>{key}</span>
            <b>{v}</b>
          </p>
        ))}
      </div>
      <External feed={f} path="overview">
        {t("Настройки аккаунта", "Account details")}
      </External>
      <External feed={f} path="/accounts">
        {t("Все аккаунты", "All accounts")}
      </External>
    </div>
  );
}
export function Publishing({ feed: f, t }: Context) {
  return (
    <div className="wf-stack">
      <h3>
        {f.account.name} · {f.hub?.mode ?? t("Статус неизвестен", "Unknown status")}
      </h3>
      <p>
        {t(
          "Публикация из конструктора отключена. Для каждого назначения нужны собственные права и подтверждение в Factory.",
          "Publishing from the canvas is disabled. Each destination requires its own permissions and confirmation in Factory.",
        )}
      </p>
      {f.hub?.connections.map((c) => (
        <p key={c.id}>
          {c.platform} · {c.label} · {c.auth_state}
        </p>
      ))}
      {f.hub && !f.hub.connections.length && <p>{t("Нет назначений", "No destinations")}</p>}
      <External feed={f} path="social">
        Social Hub
      </External>
      <External feed={f} path="/connections">
        {t("Подключения", "Connections")}
      </External>
    </div>
  );
}
export function Activity({ feed: f, t }: Context) {
  return (
    <section className="wf-activity">
      <h3>{t("Активные задания", "Active jobs")}</h3>
      {f.accounts.map((a) => (
        <div key={a.id}>
          <span className="wf-avatar">{a.name.slice(0, 1)}</span>
          <strong>{a.name}</strong>
          <span>{f.counts ? (f.counts[a.id] ?? 0) : "—"}</span>
        </div>
      ))}
      <p>{t("По последним 100 заданиям. Только просмотр.", "Among the last 100 jobs. Read only.")}</p>
    </section>
  );
}
export function History({ feed: f, t, flow }: Context & { flow: Flow }) {
  return (
    <div className="wf-history">
      <section>
        <h2>
          {t("Запуски аккаунта", "Account runs")} · {f.account.name}
        </h2>
        <p>
          {t(
            "Фактические задания Factory. Черновики доски не связаны с этими запусками.",
            "Actual Factory jobs. Board drafts are not associated with these runs.",
          )}
        </p>
        {!f.jobs ? (
          <p>{t("Очередь недоступна", "Queue unavailable")}</p>
        ) : !f.jobs.length ? (
          <p>{t("Заданий пока нет.", "No jobs yet.")}</p>
        ) : (
          f.jobs.map((j) => (
            <details key={j.id}>
              <summary>
                <span>{j.stage}</span>
                <code>{j.state}</code>
              </summary>
              <p>
                {j.resource_class} · {j.id} · {j.created_at}
              </p>
              <p>
                {j.error_class ?? j.pipeline_step} · {t("Попытки", "Attempts")} {j.attempts}/{j.max_attempts}
              </p>
              <External
                feed={f}
                path={"/queue?" + new URLSearchParams({ account: f.account.slug, job: j.id })}
              >
                {t("Диагностика задания", "Job diagnostics")}
              </External>
            </details>
          ))
        )}
        <h3>
          {t("Локальные проверки схемы", "Local graph checks")} · {flow.name}
        </h3>
        {!flow.versions.some((v) => v.check) && <p>{t("Ещё не проверяли.", "No checks yet.")}</p>}
        {flow.versions
          .filter((v) => v.check)
          .reverse()
          .map((v) => (
            <details key={v.number}>
              <summary>
                v{v.number} · {v.date.slice(0, 16).replace("T", " ")} UTC{" "}
                <code>{v.check!.length || "OK"}</code>
              </summary>
              <p>
                {v.check!.join(" · ") ||
                  t("Структура корректна. Заданий не создано.", "Valid structure. No jobs submitted.")}
              </p>
            </details>
          ))}
      </section>
      <aside>
        <Activity feed={f} t={t} />
        <VideoShelf feed={f} t={t} />
      </aside>
    </div>
  );
}
type InspectorProps = Context & {
  episodes: boolean;
  heading: React.Ref<HTMLHeadingElement>;
  preview?: import("./Board").LocalPreview;
  previewFile: (file?: File) => void;
  graph: Graph;
  item: Step;
  pro: boolean;
  change: (n: Step) => void;
  select: (id: string) => void;
  connect: (source: string, target: string) => void;
  disconnect: (source: string) => void;
  remove: () => void;
  videos: () => void;
};
export function Inspector({
  episodes,
  item: n,
  heading,
  graph: g,
  feed,
  t,
  pro,
  select,
  change,
  connect,
  disconnect,
  remove,
  videos,
  preview,
  previewFile,
}: InspectorProps) {
  const hintId = useId();
  const rule = n.kind === "idea" ? briefRule(g, episodes) : null;
  const over = rule && n.note.length > rule.limit;
  const names = titles(t),
    options = choices(n.kind, t),
    Icon = icons[n.kind];
  const next = g.edges.find((e) => e.source === n.id)?.target;
  const prev = g.edges.find((e) => e.target === n.id)?.source;
  const available = g.nodes.filter((m) => mayConnect(g, n.id, m.id));
  return (
    <div className="wf-inspect">
      <header>
        <span className="wf-icon">
          <Icon />
        </span>
        <div>
          <small>
            {t("Узел", "Step")} {g.nodes.indexOf(n) + 1}
          </small>
          <h2 ref={heading} tabIndex={-1}>{names[n.kind]}</h2>
        </div>
      </header>
      {!["review", "assembly", "finalize", "generate"].includes(n.kind) && (
        <label>
          {n.kind === "idea"
            ? t("О чём видео?", "What is your video about?")
            : t("Заметка к этапу", "Step note")}
          <textarea
            aria-describedby={n.kind === "idea" ? hintId : undefined}
            aria-invalid={over || undefined}
            maxLength={n.kind === "idea" ? 406 : 1200}
            rows={n.kind === "idea" ? 4 : 2}
            value={n.note}
            placeholder={
              n.kind === "idea"
                ? t("Например, путешествие бумажного кораблика…", "A paper boat on a journey…")
                : t("Что важно учесть?", "What matters here?")
            }
            onChange={(e) => change({ ...n, note: e.target.value })}
          />
        </label>
      )}
      {options.length > 0 && (
        <label>
          {n.kind === "video" ? t("Профиль модели", "Model profile") : t("Параметры", "Options")}
          <select value={n.setting || "0"} onChange={(e) => change({ ...n, setting: e.target.value })}>
            {options.map((opt, i) => (
              <option value={i} key={opt}>
                {opt}
              </option>
            ))}
          </select>
        </label>
      )}
      {n.kind !== "review" && (
        <details className="wf-local" onPlayCapture={e=>onlyPlayer(e.target as HTMLMediaElement)}>
          <summary>{t("Своё превью", "Local preview")}</summary>
          <p>
            {t(
              "До 100 МБ. Только для просмотра на этой доске. Файл не загружается на сервер и не участвует в запуске.",
              "Up to 100 MB. Preview on this board only. The file is never uploaded or used in a run.",
            )}
          </p>
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,audio/wav,audio/x-wav,audio/mpeg,audio/ogg"
            aria-label={t("Выберите файл", "Choose file")}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) previewFile(file);
              e.target.value = "";
            }}
          />
          {preview && (
            <>
              {preview.audio ? <audio controls preload="none" src={preview.url}/> : preview.video ? (
                <video controls muted playsInline preload="none" poster={preview.poster} src={preview.url} />
              ) : (
                <img src={preview.url} alt={t("Превью", "Preview")} />
              )}
              <button onClick={() => previewFile()}>{t("Убрать превью", "Remove preview")}</button>
            </>
          )}
        </details>
      )}
      <div className="wf-note">
        {n.kind === "review" ? <ShieldCheck /> : <CircleAlert />}
        <p id={hintId}>
          {rule?.mode === "video" ? t("Описание видео для MOCK. После проверки выберите модель.",
            "Video description for MOCK. Choose a model after checking the board.")
            : rule?.mode === "episode" ? t("Одна тема на русском в одну строку. Заполните только этот узел.",
              "One Russian topic on a single line. Fill in this step only.")
            : readiness(n.kind, feed, t)}
          {rule && <><br/><strong>{n.note.length} / {rule.limit} {t("знаков", "characters")}</strong>
            {over && <span role="alert"> · {t("Сократите текст", "Shorten the text")}</span>}</>}
        </p>
      </div>
      {n.kind === "video" && (
        <>
          <small>
            {t("Шлюз", "Gateway")} · {feed.providers?.gateway.state ?? t("Не проверен", "Unknown")}
          </small>
          <External feed={feed} path="/providers">
            {t("Проверить провайдеры", "Inspect providers")}
          </External>
        </>
      )}
      {n.kind === "review" ? (
        <button className="plain" onClick={videos}>
          <ListVideo />
          {t("Результаты аккаунта", "Account results")}
        </button>
      ) : (
        <External feed={feed} path={tools[n.kind]}>
          {t("Открыть редактор Factory", "Open Factory editor")}
        </External>
      )}
      {pro && (
        <section>
          <h3>
            <Plug size={15} />
            {t("Связи", "Connections")}
          </h3>
          <p>
            {ports[n.kind][0] || "—"} → {ports[n.kind][1] || "—"}
          </p>
          {[prev, next].map((id, i) =>
            id ? (
              <div className="wf-wire" key={id}>
                <button onClick={() => select(id)}>
                  {i === 0 ? "←" : "→"} {names[g.nodes.find((s) => s.id === id)!.kind]}
                </button>
                <button
                  aria-label={t("Разорвать связь", "Disconnect") + " " + (i + 1)}
                  onClick={() => disconnect(i === 0 ? id : n.id)}
                >
                  <Unlink />
                </button>
              </div>
            ) : null,
          )}
          {!next && ports[n.kind][1] && (
            <label>
              {t("Соединить с", "Connect to")}
              <select value="" disabled={!available.length} onChange={(e) => connect(n.id, e.target.value)}>
                <option value="">
                  {available.length
                    ? t("Выберите узел", "Choose step")
                    : t("Нет подходящих входов", "No compatible inputs")}
                </option>
                {available.map((m) => (
                  <option value={m.id} key={m.id}>
                    {g.nodes.indexOf(m) + 1} · {names[m.kind]}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button className="wf-delete" onClick={remove}>
            <Trash2 />
            {t("Удалить узел", "Delete node")}
          </button>
        </section>
      )}
      {next && (
        <button className="plain" onClick={() => select(next)}>
          {t("Далее", "Next")} · {names[g.nodes.find((s) => s.id === next)!.kind]}
          <ChevronRight />
        </button>
      )}
      {n.kind === "review" && <small>{t("Автопубликация выключена", "Automatic publishing off")}</small>}
    </div>
  );
}
export function Compact({
  graph: g,
  t,
  add,
  select,
}: {
  graph: Graph;
  t: Text;
  add: (k: Kind) => void;
  select: (id: string) => void;
}) {
  return (
    <div className="wf-compact">
      <label>
        {t("Добавить узел", "Add node")}
        <select value="" onChange={(e) => add(e.target.value as Kind)}>
          <option value="" disabled>
            {t("Выберите этап", "Select a step")}
          </option>
          {kinds.map((k) => (
            <option key={k} value={k}>
              {titles(t)[k]}
            </option>
          ))}
        </select>
      </label>
      {!g.nodes.length && <p>{t("Добавьте первый этап сверху.", "Add a first step above.")}</p>}
      {g.nodes.map((n, i) => {
        const Icon = icons[n.kind],
          out = g.edges.find((e) => e.source === n.id)?.target;
        return (
          <div key={n.id}>
            <button onClick={() => select(n.id)}>
              <span className="wf-icon">
                <Icon />
              </span>
              <span>
                <strong>
                  {i + 1}. {titles(t)[n.kind]}
                </strong>
                <small>{n.note || choices(n.kind, t)[Number(n.setting)] || t("Открыть", "Open")}</small>
              </span>
              <ChevronRight />
            </button>
            {out ? (
              <small>
                <ArrowDown />
                {titles(t)[g.nodes.find((m) => m.id === out)!.kind]}
              </small>
            ) : ports[n.kind][1] ? (
              <small>
                <Link2 />
                {t("Нет выхода", "No output")}
              </small>
            ) : (
              <small>
                <Check />
                Review
              </small>
            )}
          </div>
        );
      })}
    </div>
  );
}
