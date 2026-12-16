import { Copilot } from "./Copilot";
import { Gallery, Screens } from "./Catalog";
import { NodeTest, Readiness, Templates } from "./Checks";
import { createPortal } from "react-dom";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowUpRight,
  Archive,
  Check,
  ChevronRight,
  Copy,
  Download,
  Network,
  OctagonX,
  PencilLine,
  ShieldCheck,
  Unlink,
  UserRound,
  X,
} from "lucide-react";
import { library } from "../../src/workflow/feed";
import {
  add,
  attach,
  children,
  crew,
  fresh,
  gaps,
  getSetting,
  inputs,
  visible,
  outputs,
  parent,
  portNames,
  txt,
  type Id,
  type Doc,
  type Draft,
  type Setting,
} from "./graph";
import { alarmJobs, clipUrl, halt, jobUrl, masterUrl, pathFor, statusLine, summary } from "./data";
import { useStudio, type Layer } from "./context";
import { AccountButton, Rail, StopButton } from "./Shell";
export function Panels() {
  const { t, modal, show, node, flow, pro, ask } = useStudio();
  const titles: Record<Layer, string> = {
    ai: "Factory AI Copilot",
    models: t("Каталог моделей", "Model catalog"),
    test: t("Тест узла", "Test node"),
    menu: t("Меню", "Menu"),
    home: t("Мои процессы", "My workflows"),
    files: flow.draft.name,
    search: t("Поиск по студии", "Search the studio"),
    settings: t("Меню пользователя", "User menu"),
    events: t("Уведомления", "Notifications"),
    runs: t("История запусков", "Run history"),
    stop: t("Аварийная остановка", "Emergency stop"),
    account: t("Аккаунты", "Accounts"),
    copy: t("Копировать в аккаунт", "Copy to account"),
    rename: t("Название процесса", "Workflow name"),
    videos: t("Мои видео", "My videos"),
    tools: t("Система и инструменты", "System & tools"),
    publish: t("Публикации", "Publishing"),
    resources: t("Ресурсы компьютера", "Computer resources"),
    handoff: t("Подготовить запуск", "Prepare to run"),
    start: t("Проверить процесс", "Check workflow"),
    node: crew(t)[parent(node)].title,
    rights: t("Права на исходники", "Source rights"),
    brief: t("Тема выпуска", "Episode topic"),
    versions: t("Версии процесса", "Workflow versions"),
  };
  const ref = useRef<HTMLDialogElement>(null);
  const [wide, setWide] = useState(() => matchMedia("(min-width:1150px)").matches);
  const dock = pro && wide && modal === "node" ? document.getElementById("dock") : null;
  useEffect(() => {
    const media = matchMedia("(min-width:1150px)"),
      update = () => setWide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useLayoutEffect(() => {
    const trigger = document.activeElement;
    if (dock) {
      const close = () => show(null);
      function escape(e: KeyboardEvent) {
        if (e.key === "Escape" && !e.defaultPrevented && !(e.target instanceof HTMLSelectElement)) close();
      }
      window.addEventListener("keydown", escape);
      const field = dock.querySelector<HTMLButtonElement>(".dialogHead button");
      field?.focus({ preventScroll: true });
      return () => {
        window.removeEventListener("keydown", escape);
        if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
      };
    }
    const el = ref.current!;
    el.showModal();
    el.querySelector<HTMLElement>("[data-first]")?.focus();
    return () => {
      el.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, [dock]);
  useEffect(() => {
    if (modal !== "menu") return;
    const mq = matchMedia("(min-width:761px)");
    const close = () => {
      if (mq.matches) show(null);
    };
    mq.addEventListener("change", close);
    return () => mq.removeEventListener("change", close);
  }, [modal]);
  if (dock)
    return createPortal(
      <aside className="docked" aria-label={titles.node}>
        <div className="dialogHead">
          <h2>{titles.node}</h2>
          <button className="circle" aria-label={t("Закрыть", "Close")} onClick={() => show(null)}>
            <X />
          </button>
        </div>
        <div className="body" key={node}>
          <Page />
        </div>
      </aside>,
      dock,
    );
  const menu = modal === "menu";
  return (
    <dialog
      ref={ref}
      aria-label={titles[modal!]}
      className={"panel " + modal}
      onCancel={(e) => {
        e.preventDefault();
        show(null);
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) show(null);
      }}
    >
      {menu ? (
        <div
          className="drawer"
          onClick={(e) => {
            if (e.target === e.currentTarget) show(null);
          }}
        >
          <Rail phone wide toggle={() => show(null)} />
          <StopButton />
        </div>
      ) : (
        <div className="inside">
          <div className="dialogHead">
            <h2>{titles[modal!]}</h2>
            {modal !== "ai" && modal !== "stop" && (
              <button className="dialogAI" aria-label="Factory AI Copilot" onClick={() => ask()}>
                AI
              </button>
            )}
            <button className="circle" aria-label={t("Закрыть", "Close")} onClick={() => show(null)}>
              <X />
            </button>
          </div>
          <div className="body">
            <Page />
          </div>
        </div>
      )}
    </dialog>
  );
}
function External({ to, children }: { to: string; children: ReactNode }) {
  const { online, a, t } = useStudio();
  if (!online)
    return (
      <span className="ext disabled">
        {children} · {t("Нужна Factory", "Requires Factory")}
      </span>
    );
  return (
    <a className="ext" href={pathFor(a, to)} rel="noreferrer" target="_blank">
      {children}
      <ArrowUpRight />
    </a>
  );
}
function Note({ children }: { children: ReactNode }) {
  return (
    <div className="note">
      <ShieldCheck />
      {children}
    </div>
  );
}
function Data({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="datum">
      <span>{k}</span>
      <b>{v ?? "—"}</b>
    </div>
  );
}
function LinkButton({
  page,
  children,
  disabled = false,
}: {
  page: Layer;
  children: ReactNode;
  disabled?: boolean;
}) {
  const { show } = useStudio();
  return (
    <button className="link" disabled={disabled} onClick={() => show(page)}>
      {children}
      <ChevronRight />
    </button>
  );
}
function hasStoredDraft(id: string) {
  try {
    return !!localStorage.getItem("acf.team.ux.v2/" + encodeURIComponent(id));
  } catch {
    return true;
  }
}
function Page() {
  const {
    t,
    a,
    accounts,
    flow,
    s,
    modal,
    show,
    f,
    node,
    failed,
    edit,
    store,
    update,
    checkpoint,
    copy,
    variant,
    setVariant,
    en,
    toggleLang,
    board,
  } = useStudio();
  const d = flow.draft;
  const [name, setName] = useState(d.name),
    [dest, select] = useState(accounts.find((x) => x.id !== a.id)?.id ?? "");
  const [archived, archive] = useState(false);
  const date = (n: number) =>
    new Date(n).toLocaleString(en ? "en-GB" : "ru-RU", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  function open(doc: Doc) {
    if (
      store({
        ...s,
        current: doc.draft.uid,
        items: s.items.map((x) => (x === doc ? { ...x, draft: { ...x.draft, archived: false } } : x)),
      })
    )
      board();
  }
  function create(duplicate = false) {
    const next = fresh(t);
    if (duplicate)
      next.draft = {
        ...structuredClone(d),
        uid: next.draft.uid,
        name: d.name + t(" · копия", " · copy"),
        stamp: Date.now(),
      };
    const first =
      s.items.length === 1 &&
      !flow.versions.length &&
      !d.brief &&
      !d.ownership &&
      d.name === fresh(t).draft.name &&
      !Object.keys(d.nodes).length &&
      d.edges.length === 12;
    if (store(add(!duplicate && first && !hasStoredDraft(a.id) ? { current: "", items: [] } : s, next)))
      board();
  }
  switch (modal) {
    case "ai":
      return <Copilot />;
    case "models":
      return <Gallery />;
    case "test":
      return <NodeTest key={node} />;
    case "node":
      return <Inspector key={node} />;
    case "search":
    case "tools":
      return <Finder />;
    case "stop":
      return <Emergency />;
    case "videos":
      return <Videos />;
    case "resources":
      return <Resources />;
    case "events":
      return <Events />;
    case "runs":
      return (
        <>
          <h3>
            {a.name} · {t("Задания Factory", "Factory jobs")}
          </h3>
          <p>
            {t(
              "До 50 последних заданий аккаунта. Запуски этого черновика не отслеживаются сервером.",
              "Up to 50 recent account jobs. This draft has no server run association.",
            )}
          </p>
          <Jobs />
          <h3>
            {t("Локальные проверки", "Local checks")} · {d.name}
          </h3>
          {!flow.versions.some((x) => x.kind === "check") && (
            <p>{t("Проверок пока нет.", "No checks yet.")}</p>
          )}
          {[...flow.versions]
            .reverse()
            .filter((x) => x.kind === "check")
            .map((x) => (
              <Data
                key={x.time}
                k={date(x.time)}
                v={
                  x.issues.length
                    ? t("Нужно исправить ", "Issues ") + x.issues.length
                    : t("Схема проверена", "Graph checked")
                }
              />
            ))}
          <LinkButton page="videos">{t("Результаты аккаунта", "Account results")}</LinkButton>
          <LinkButton page="versions">{t("Версии схемы", "Graph versions")}</LinkButton>
        </>
      );
    case "account":
      return (
        <>
          <AccountButton />
          <Data k={t("Язык контента", "Content language")} v={a.language} />
          <Data k={t("Часовой пояс", "Time zone")} v={a.timezone} />
          {accounts
            .filter((z) => z.id !== a.id)
            .map((z) => (
              <Data
                key={z.id}
                k={z.name + " · " + t("в работе из 100 последних", "active in last 100")}
                v={f.activity ? (f.activity[z.id] ?? 0) : null}
              />
            ))}
          <Schedule />
          <Data k={t("Шлюз моделей", "Model gateway")} v={f.providers?.gateway.state} />
          <Data k={t("Режим публикаций", "Publishing mode")} v={f.hub?.mode} />
          <p>
            {t(
              "Профили моделей сохранены в процессах этого аккаунта. Направление задач проверяется в Factory.",
              "Model preferences belong to this account's workflows. Confirm routing in Factory.",
            )}
          </p>
          <External to="overview">{t("Открыть аккаунт", "Open account")}</External>
          <External to="daily">Daily</External>
          <LinkButton page="copy" disabled={failed || accounts.length < 2}>
            {t("Копировать в аккаунт", "Copy to account")}
          </LinkButton>
        </>
      );
    case "brief":
      return (
        <>
          <label>
            {t("О чём видео?", "What is the episode about?")}
            <textarea
              data-first
              rows={3}
              value={d.brief}
              maxLength={100}
              placeholder={t(
                "Например, как бумажный кораблик находит путь к морю",
                "How a paper boat finds its way to the sea",
              )}
              onChange={(e) => update({ brief: e.target.value.replace(/[\n\r]+/g, " ") })}
            />
          </label>
          <small>
            {d.brief.length} / 100 · {t("Тема для Factory Agent", "Topic for Factory Agent")}
          </small>
          <Rights />
          {d.recipe === "product" && <Screens />}
          <button className="action" disabled={!d.brief.trim()} onClick={() => show(null)}>
            {t("К этапам", "Back to stages")}
          </button>
          {visible(d).includes("script") && (
            <button className="secondary" onClick={() => edit("script")}>
              {t("Добавить действия трёх сцен", "Add three scene actions")}
            </button>
          )}
        </>
      );
    case "handoff":
    case "start": {
      const missing = gaps(d);
      return (
        <>
          <h3>
            {a.name} · {d.name}
          </h3>
          <span>{d.brief || t("Тема не задана", "No topic yet")}</span>
          <Note>
            {t(
              "Это локальная проверка. Ничего не поставлено в очередь. Перенос в Factory Agent выполняет автор.",
              "This is a local check. No jobs submitted. The author transfers the brief to Factory Agent.",
            )}
          </Note>
          {d.direction && (
            <details className="dirOriginal" data-handoff>
              <summary>AI Director · {t("Передача по этапам", "Manual handoff")}</summary>
              <p>
                {t(
                  "Снимок режиссёрского плана хранится в этом черновике. Последующие изменения графа требуют сверки с ним.",
                  "This draft includes a snapshot of the direction. Compare later workflow edits against it.",
                )}
              </p>
              <ol>
                <li>
                  {t(
                    "В TXT для Agent входят только тема и три действия. Сверьте реплики и камеру с планом в Copilot.",
                    "Agent TXT includes the topic and actions only. Check dialogue and camera against the Copilot plan.",
                  )}
                </li>
                <li>
                  {t(
                    "В Creative Library выберите персонажа и права, внесите параметры кадров. Соберите промпт и сохраните версию.",
                    "Choose the character and rights in Creative Library and enter the shot details. Compile and freeze a revision.",
                  )}
                </li>
                <li>
                  {t(
                    "Для сохранённой раскадровки проверьте назначение Daily. В Review сверьте точную версию мастера, стыки, звук и субтитры.",
                    "Check the frozen plan in Daily. Verify the exact master, cuts, audio and captions in Review.",
                  )}
                </li>
              </ol>
              <External to="creative-library">Creative Library</External>
            </details>
          )}
          {missing.map((k) => (
            <button
              className="link issue"
              key={k}
              onClick={() => (k === "research" ? show("brief") : edit(k))}
            >
              {k === "product"
                ? t("Приложить снимок продукта", "Attach product screen")
                : k === "research"
                  ? t("Заполнить тему", "Enter topic")
                  : k === "rights"
                    ? t("Проверить основание и связь прав", "Check rights evidence and link")
                    : k === "script"
                      ? t(
                          "Проверьте вход и до 3 строк по 100 знаков",
                          "Check the input and up to 3 lines of 100 characters",
                        )
                      : crew(t)[k].title + t(" · восстановить вход", " · reconnect input")}
              <ChevronRight />
            </button>
          ))}
          {modal === "handoff" && (
            <Note>
              {t(
                "Запуск графа недоступен. Передайте задание вручную. В Factory ещё раз проверьте аккаунт и исходники.",
                "Graph execution unavailable. Hand off manually and verify the account and sources again in Factory.",
              )}
            </Note>
          )}
          {modal === "handoff" && (
            <External
              to={visible(d).includes("script") ? "daily" : d.recipe === "publish" ? "review" : "overview"}
            >
              {visible(d).includes("script")
                ? t("Настроить в Daily", "Set up in Daily")
                : d.recipe === "publish"
                  ? t("Выбрать версию в Review", "Choose version in Review")
                  : t("Открыть исходники", "Open sources")}
            </External>
          )}
          <Readiness />
          {modal === "start" && (
            <LinkButton page="handoff">{t("Подготовить передачу", "Prepare handoff")}</LinkButton>
          )}
          {modal === "handoff" && !missing.length && visible(d).includes("script") && (
            <>
              <label>
                {t("Задание для шаблона без ИИ", "Brief for the no-AI template")}
                <textarea readOnly rows={4} value={txt(d)} onFocus={(e) => e.target.select()} />
              </label>
              <a
                className="action"
                download="factory-team.txt"
                href={"data:text/plain;charset=utf-8," + encodeURIComponent(txt(d))}
              >
                <Download />
                {t("Скачать TXT для Agent", "Download TXT for Agent")}
              </a>
              <External to="workspace?tab=agent">{t("Открыть Factory Agent", "Open Factory Agent")}</External>
              <p>
                {t(
                  "В Agent выберите TXT, затем «Составить план по шаблону · без ИИ». Модели и материалы нужно настроить в Daily отдельно.",
                  "Choose TXT in Agent, then Plan video from template · no AI. Confirm models and footage separately in Daily.",
                )}
              </p>
            </>
          )}
          <LinkButton page="runs">{t("Открыть историю", "Open history")}</LinkButton>
        </>
      );
    }
    case "home":
      return (
        <>
          <AccountButton />
          <Templates create={() => create()} />
          {hasStoredDraft(a.id) && (
            <>
              <button className="secondary" aria-pressed={archived} onClick={() => archive(!archived)}>
                {archived ? t("Активные процессы", "Active workflows") : t("Архив", "Archive")}
              </button>
              {!s.items.some((x) => x.draft.archived === archived) && (
                <p>{t("Архив пуст", "Archive is empty")}</p>
              )}
              {s.items
                .filter((x) => x.draft.archived === archived)
                .map((x) => (
                  <button className="link" key={x.draft.uid} onClick={() => open(x)}>
                    {archived ? t("Вернуть · ", "Restore · ") : ""}
                    {x.draft.name} <small>{date(x.draft.stamp)}</small>
                    <ChevronRight />
                  </button>
                ))}
            </>
          )}
          <p>
            {t(
              "Процессы и версии сохраняются в этом браузере для выбранного аккаунта.",
              "Workflows and versions stay in this browser under the selected account.",
            )}
          </p>
        </>
      );
    case "files":
      return (
        <>
          {flow.versions.at(-1)?.origin === "copilot" && flow.versions.at(-2) && (
            <button
              data-undo
              className="link"
              disabled={failed}
              onClick={() => checkpoint("save", flow.versions.at(-2)!.draft)}
            >
              {t("Вернуть версию до Copilot", "Restore pre-Copilot version")}
            </button>
          )}
          <LinkButton page="home">{t("Все процессы", "All workflows")}</LinkButton>
          <LinkButton page="rename">{t("Переименовать", "Rename")}</LinkButton>
          <button className="link" onClick={() => create(true)}>
            {t("Дублировать", "Duplicate")}
            <Copy />
          </button>
          <LinkButton page="copy" disabled={failed || accounts.length < 2}>
            {t("Копировать в аккаунт", "Copy to account")}
          </LinkButton>
          <LinkButton page="versions">{t("Версии процесса", "Workflow versions")}</LinkButton>
          <button
            className="link"
            disabled={failed}
            onClick={() => {
              checkpoint("save");
            }}
          >
            {t("Сохранить версию", "Save version")}
            <Check />
          </button>
          <button
            className="link"
            onClick={() => {
              const others = s.items.map((x) =>
                x === flow ? { ...x, draft: { ...x.draft, archived: true } } : x,
              );
              const current = others.find((x) => !x.draft.archived) ?? fresh(t);
              if (!others.includes(current)) others.unshift(current);
              if (store({ current: current.draft.uid, items: others })) show("home");
            }}
          >
            {t("В архив", "Archive")}
            <Archive />
          </button>
        </>
      );
    case "rename":
      return (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) {
              update({ name: name.trim() });
              show(null);
            }
          }}
        >
          <label>
            {t("Название", "Name")}
            <input data-first value={name} onChange={(e) => setName(e.target.value)} maxLength={72} />
          </label>
          <button className="action" disabled={!name.trim()}>
            {t("Сохранить", "Save")}
          </button>
        </form>
      );
    case "versions":
      return (
        <>
          <button className="action" disabled={failed} onClick={() => checkpoint("save")}>
            {t("Сохранить версию", "Save version")}
          </button>
          <p>
            {t("Восстановление сначала сохранит текущий черновик.", "Restore first saves the current draft.")}
          </p>
          {[...flow.versions].reverse().map((v, i) => (
            <button className="link" key={i} disabled={failed} onClick={() => checkpoint("save", v.draft)}>
              v{flow.versions.length - i} · {v.origin === "copilot" ? "AI · DEMO · " : ""}
              {date(v.time)}
              <span>{t("Вернуть", "Restore")}</span>
            </button>
          ))}
        </>
      );
    case "copy":
      return (
        <>
          <h3>
            {d.name} · {a.name}
          </h3>
          <label>
            {t("Аккаунт назначения", "Destination account")}
            <select value={dest} onChange={(e) => select(e.target.value)}>
              {accounts
                .filter((x) => x.id !== a.id)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.name}
                  </option>
                ))}
            </select>
          </label>
          <p>
            {t(
              "Новый процесс получит те же узлы, связи и расположение. В нём будут исходные подсказки шаблона.",
              "The new workflow keeps the nodes, wiring and layout with default prompts.",
            )}
          </p>
          <Note>
            {t(
              "Тема, ваши промпты, модели, медиа, ключи, расписание, права, решения Review и доступ к публикации остаются в исходном аккаунте.",
              "Topic, prompts, models, media, keys, schedule, rights, Review decisions and publishing access stay in the original account.",
            )}
          </Note>
          <button
            className="action"
            disabled={failed || !dest}
            onClick={() => copy(accounts.find((x) => x.id === dest)!)}
          >
            {t("Создать копию", "Create copy")}
          </button>
        </>
      );
    case "publish":
      return <Publishing />;
    case "settings":
      return (
        <>
          <h3>
            <UserRound /> {t("Локальный оператор", "Local operator")}
          </h3>
          <p>
            {t(
              "Настройки интерфейса на этом устройстве. Контент-аккаунт выбирается отдельно в шапке.",
              "Interface preferences on this device. Choose the content account separately in the header.",
            )}
          </p>
          <h3>{t("Верхняя панель", "Header layout")}</h3>
          <div className="switch">
            {(["A", "B"] as const).map((v) => (
              <button
                key={v}
                data-set={v}
                aria-pressed={v === variant}
                onClick={() => {
                  setVariant(v);
                  show(null);
                }}
              >
                {v} · {v === "A" ? t("Компактная", "Compact") : t("Два ряда", "Two rows")}
              </button>
            ))}
          </div>
          <button className="link" onClick={toggleLang}>
            {t("Язык интерфейса", "Interface language")}
            <b>{en ? "English → RU" : "Русский → EN"}</b>
          </button>
          <LinkButton page="account">{t("Контент-аккаунты", "Content accounts")}</LinkButton>
          <LinkButton page="versions">{t("Версии процесса", "Workflow versions")}</LinkButton>
          <External to="/settings">{t("Настройки Factory", "Factory settings")}</External>
        </>
      );
    default:
      return null;
  }
}

function Rights() {
  const { t, flow, update } = useStudio(),
    d = flow.draft;
  return (
    <fieldset>
      <legend>{t("Права на исходники", "Source rights")}</legend>
      <label>
        {t("Основание", "Basis")}
        <select
          value={d.ownership}
          onChange={(e) => update({ ownership: e.target.value as Draft["ownership"], proof: "" })}
        >
          <option value="">{t("Выберите основание", "Choose basis")}</option>
          <option value="own">{t("Собственный материал", "Own material")}</option>
          <option value="license">{t("Лицензия", "License")}</option>
        </select>
      </label>
      {d.ownership && (
        <label>
          {t("Где проверить основание?", "Where is the evidence?")}
          <input
            value={d.proof}
            placeholder={t("Название проекта или лицензии", "Project or license reference")}
            maxLength={150}
            onChange={(e) => update({ proof: e.target.value })}
          />
        </label>
      )}
      <p>
        {t(
          "Это пометка для проверки. Право на материал подтверждается отдельно в Factory.",
          "Planning note only. Factory checks actual usage rights separately.",
        )}
      </p>
    </fieldset>
  );
}
function Inspector() {
  const { node: id, flow, t, test, edit, f, show, update, pro } = useStudio(),
    d = flow.draft;
  const all = crew(t),
    r = all[id],
    s = getSetting(d, id, all),
    Icon = r.icon,
    peers = children(parent(id)).filter((k) => visible(d).includes(k));
  const save = (change: Partial<Setting>) =>
    update({ nodes: { ...d.nodes, [id]: { tool: s.tool, format: s.format, ...d.nodes[id], ...change } } });
  const helper = statusLine(id, s.tool, f, t);
  const canAuthor = [
    "scene",
    "camera",
    "actor",
    "product",
    "recut",
    "captions",
    "research",
    "hook",
    "script",
    "art",
    "video",
    "edit",
    "voice",
    "publish",
  ].includes(id);
  const [advanced, set] = useState(pro);
  return (
    <>
      {peers.length > 1 && (
        <div className="switch">
          {peers.map((k) => (
            <button key={k} aria-pressed={id === k} onClick={() => edit(k)}>
              {all[k].node}
            </button>
          ))}
        </div>
      )}
      <h3 style={{ color: r.tone }}>
        <Icon /> {r.node}
      </h3>
      {inputs[id].length > 0 && (
        <div className="incoming">
          {inputs[id].map((p) => {
            const src = d.edges.find((e) => e.port === p && e.target === id)?.source;
            const text = src && (d.nodes[src]?.output || (src === "research" ? d.brief : ""));
            return (
              <div key={p}>
                <small>
                  {t("Вход", "Input")} · {src ? all[src].node : t("Нет связи", "Not connected")}
                </small>
                {text && <p>{text}</p>}
              </div>
            );
          })}
        </div>
      )}
      <p>{r.about}</p>
      {["scene", "camera", "blend"].includes(id) && (
        <Note>
          {t(
            "UNAVAILABLE · автоматического исполнителя нет. В Daily можно получить OTIOZ с отдельными дорожками. MP4 из Blender импортируется вручную.",
            "UNAVAILABLE · no automatic executor. Daily offers OTIOZ with separate audio. Import the Blender MP4 manually.",
          )}
        </Note>
      )}
      {id === "art" && s.tool === 2 && (
        <Note>
          {t(
            "Gemini · только пожелание. Генератор кадров не подключён.",
            "Gemini · preference only. Frame generator unavailable.",
          )}
        </Note>
      )}
      {pro && (
        <>
          <small>
            {t(
              "Результат узла отсутствует · серверный запуск не привязан",
              "No node result · no server run association",
            )}
          </small>
          <button className="link" onClick={() => show("runs")}>
            {t("Задания и ошибки аккаунта", "Account jobs and errors")}
            <ChevronRight />
          </button>
        </>
      )}
      {pro && (
        <small>
          {t("Условие", "Condition")} ·{" "}
          {id === "review"
            ? t("подтверждены права и есть текущая версия", "verified rights and a current version")
            : id === "publish"
              ? t("только черновик, отправка заблокирована", "draft only, delivery blocked")
              : id === "edit"
                ? t("нужны и дубли, и голос", "both takes and voice required")
                : id === "voice"
                  ? t("реплики из сценария или хука", "dialogue from script or hook")
                  : inputs[id].length
                    ? t("все входы обязательны", "all inputs required")
                    : t("укажите тему", "enter a topic")}
        </small>
      )}
      {id === "research" && (
        <button className="link" onClick={() => show("brief")}>
          {d.brief || t("Задать тему", "Set topic")}
          <PencilLine />
        </button>
      )}
      {id === "product" && <Screens />}
      {id === "clip" && <LinkButton page="videos">{t("Мастера аккаунта", "Account masters")}</LinkButton>}
      {id === "rights" && <Rights />}
      {id === "manager" && (
        <>
          <Schedule />
          <Jobs limit={3} />
        </>
      )}
      {id === "analyst" && <Metrics byStage={s.format === 1} />}
      {id === "review" && (
        <>
          <Note>
            {t(
              "Проверка прав и одобрение конкретного master выполняются человеком в штатном Review. Показаны результаты аккаунта, связь с этим черновиком не установлена.",
              "The operator checks rights and approves an exact master in Review. Account results are independent of this draft.",
            )}
          </Note>
          <details className="inspectClip">
            <summary>{t("Просмотреть результат аккаунта", "Preview account result")}</summary>
            <Videos compact />
          </details>
          <LinkButton page="videos">{t("Выбрать master", "Choose master")}</LinkButton>
          <button className="link" onClick={() => test("review")}>
            {t("Речь и связность кадров · проверить файл", "Speech & continuity · inspect file")}
            <ChevronRight />
          </button>
        </>
      )}
      {id === "publish" && <Publishing />}
      <label>
        {t("Модель или сервис", "Model or service")}
        <select
          value={s.tool}
          disabled={r.tools.length === 1}
          onChange={(e) => save({ tool: Number(e.target.value) })}
        >
          {r.tools.map((tool, i) => (
            <option value={i} key={i}>
              {tool}
            </option>
          ))}
        </select>
      </label>
      {helper && <small>{helper}</small>}
      {["video", "script", "hook", "voice"].includes(id) && (
        <div className="statusLine">
          {t(
            "Выбор в плане. Доступность проверит Factory.",
            "Plan preference. Verify availability in Factory.",
          )}{" "}
          {t("Шлюз", "Gateway")} · {f.providers?.gateway.state ?? t("нет данных", "unknown")}
        </div>
      )}
      {canAuthor && (
        <label>
          {t("Промпт или инструкция", "Prompt or instruction")}
          <textarea
            rows={3}
            value={s.prompt}
            onChange={(e) => save({ prompt: e.target.value })}
            maxLength={1500}
          />
        </label>
      )}
      <label>
        {t("Выход", "Output")}
        <select
          disabled={r.formats.length === 1}
          value={s.format}
          onChange={(e) => save({ format: Number(e.target.value) })}
        >
          {r.formats.map((fmt, i) => (
            <option value={i} key={i}>
              {fmt}
            </option>
          ))}
        </select>
      </label>
      {canAuthor && (
        <label>
          {id === "script"
            ? t("Действия сцен · до трёх строк", "Scene actions · up to three lines")
            : t("Мой вариант результата", "My proposed output")}
          <textarea
            rows={3}
            maxLength={id === "script" ? 302 : 1000}
            placeholder={
              id === "script"
                ? t(
                    "По одному действию на строку, до 100 знаков",
                    "One action per line, up to 100 characters",
                  )
                : t("Текст автора. Не запускает модель.", "Author input. No model call.")
            }
            value={s.output}
            onChange={(e) => save({ output: e.target.value })}
          />
        </label>
      )}
      <button className="secondary" onClick={() => test(id)}>
        {t("Тест узла", "Test node")}
      </button>
      <button className="link" aria-expanded={advanced} onClick={() => set(!advanced)}>
        <Network />
        {t("Входы и связи", "Inputs & wiring")}
        <span>{advanced ? "−" : "+"}</span>
      </button>
      {advanced && <Wires id={id} />}
      {!["manager", "publish"].includes(id) && (
        <External to={r.path}>{t("Открыть инструмент Factory", "Open Factory tool")}</External>
      )}
      <button className="secondary" onClick={() => show(null)}>
        {t("Готово", "Done")}
      </button>
    </>
  );
}
function Wires({ id }: { id: Id }) {
  const { flow, t, edit, update } = useStudio(),
    all = crew(t),
    d = flow.draft,
    names = portNames(t);
  return (
    <section className="wires">
      {inputs[id].map((p) => {
        const from = d.edges.find((e) => e.target === id && p === e.port)?.source;
        const sources = visible(d).filter((k) => outputs[k].includes(p));
        return (
          <label key={p}>
            {t("Вход", "Input")} · {names[p]}
            <select
              data-port={p}
              value={from ?? ""}
              onChange={(e) => {
                const src = e.target.value as Id;
                update({ edges: src ? attach(d.edges, src, id, p) : d.edges.filter((e) => e.port !== p) });
              }}
            >
              <option value="">{t("Нет связи", "Disconnected")}</option>
              {sources.map((k) => (
                <option key={k} value={k}>
                  {all[k].node}
                </option>
              ))}
            </select>
          </label>
        );
      })}
      {!inputs[id].length && <p>{t("Входом служит тема выпуска.", "The episode topic is the input.")}</p>}
      {outputs[id].map((p) => {
        const wire = d.edges.find((e) => e.port === p && e.source === id),
          target = visible(d).find((k) => inputs[k].includes(p));
        if (!target) return null;
        return (
          <div key={p}>
            <small>
              {t("Выход", "Output")} · {names[p]}
            </small>
            {wire ? (
              <div className="wire">
                <button onClick={() => edit(target)}>→ {all[target].node}</button>
                <button
                  aria-label={t("Разорвать связь", "Disconnect") + " · " + names[p]}
                  onClick={() => update({ edges: d.edges.filter((e) => e !== wire) })}
                >
                  <Unlink />
                </button>
              </div>
            ) : (
              <button className="link" onClick={() => update({ edges: attach(d.edges, id, target, p) })}>
                {d.edges.some((e) => e.port === p)
                  ? t("Заменить источник", "Replace source")
                  : t("Подключить", "Connect")}{" "}
                → {all[target].node}
              </button>
            )}
          </div>
        );
      })}
      {id === "review" && (
        <p>
          {t(
            "Линия описывает условие. Соединение не даёт разрешения на публикацию.",
            "A wire describes a condition. Wiring never grants publishing access.",
          )}
        </p>
      )}
    </section>
  );
}
function Schedule() {
  const { f, t, a } = useStudio(),
    day = f.session?.daily;
  return (
    <Data
      k={t("Расписание Daily", "Daily schedule")}
      v={
        day
          ? day.time + " · " + (day.timezone || a.timezone) + (day.enabled ? "" : t(" · выключено", " · off"))
          : f.session
            ? t("Нет профиля", "No profile")
            : null
      }
    />
  );
}
function Jobs({ limit = 50 }: { limit?: number }) {
  const { t, f, a } = useStudio();
  return (
    <section className="block">
      {!f.jobs ? (
        <p>{t("Данные очереди недоступны.", "Queue unavailable.")}</p>
      ) : !f.jobs.length ? (
        <p>{t("В очереди аккаунта заданий нет.", "No jobs for this account.")}</p>
      ) : (
        f.jobs.slice(0, limit).map((j) => (
          <details key={j.id}>
            <summary>
              <span>{j.stage}</span>
              <small>{j.state}</small>
            </summary>
            <p>
              {j.id}
              <br />
              {j.created_at} · {j.resource_class}
              <br />
              {t("Попытки", "Attempts")} {j.attempts}/{j.max_attempts} {j.error_class ?? ""}
            </p>
            <External to={jobUrl(j) + "&account=" + encodeURIComponent(a.slug)}>
              {t("Диагностика", "Diagnostics")}
            </External>
          </details>
        ))
      )}
      <External to="/queue">
        {t("Очередь", "Queue")} · {a.name}
      </External>
    </section>
  );
}
function Metrics({ byStage }: { byStage: boolean }) {
  const { f, t, a } = useStudio();
  const groups = new Map<string, number>();
  for (const j of f.jobs ?? []) {
    const key = byStage ? j.stage : j.state;
    groups.set(key, (groups.get(key) ?? 0) + 1);
  }
  return (
    <section className="block metrics">
      <strong>
        {a.name} · {summary(f, t)}
      </strong>
      {Array.from(groups).map(([k, n]) => (
        <div key={k}>
          <Data k={k} v={n} />
          <progress max={f.jobs!.length} value={n} />
        </div>
      ))}
      <p>
        {t(
          "До 50 последних заданий аккаунта. Данных о просмотрах и удержании нет.",
          "Up to 50 recent account jobs. Views and retention unavailable.",
        )}
      </p>
      <LinkButton page="runs">{t("История запусков", "Run history")}</LinkButton>
    </section>
  );
}
function Videos({ compact = false }: { compact?: boolean }) {
  const { f, a, t } = useStudio(),
    [id, pick] = useState("");
  const clip = f.clips?.find((c) => c.id === id) ?? f.clips?.[0];
  const url = clip && masterUrl(a, clip);
  return (
    <>
      <h3>{a.name}</h3>
      {!f.clips ? (
        <p>{t("Данные Review недоступны.", "Review unavailable.")}</p>
      ) : !clip ? (
        <p>{t("Клипов в Review нет.", "Review is empty.")}</p>
      ) : (
        <>
          {f.clips.length > 1 && (
            <label>
              {t("Клип", "Clip")}
              <select value={clip.id} onChange={(e) => pick(e.target.value)}>
                {f.clips.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <b>{clip.label}</b>
          {url ? (
            <video
              key={url}
              controls
              playsInline
              preload={compact ? "none" : "metadata"}
              src={url}
              aria-label="Master"
            />
          ) : (
            <p>
              {clip.rights.blocked
                ? t("Ограничение прав", "Rights blocked")
                : t("Нет актуального master", "No current master")}
            </p>
          )}
          <Data k={t("Права", "Rights")} v={clip.rights.class} />
          <Data k="Review" v={clip.review_state} />
          <External to={clipUrl(clip)}>{t("Этот клип в Review", "This clip in Review")}</External>
        </>
      )}
      <Note>
        {t(
          "Результаты аккаунта не привязаны к этому черновику. Просмотр здесь не засчитывается как одобрение.",
          "Account results are independent of this draft. Watching here never grants approval.",
        )}
      </Note>
      <External to="content">{t("Библиотека видео", "Video library")}</External>
    </>
  );
}
function Publishing() {
  const { t, f, a } = useStudio();
  return (
    <>
      <Data k={a.name + " · Social Hub"} v={f.hub?.mode} />
      {f.hub?.connections.map((c) => (
        <Data key={c.id} k={c.label} v={c.auth_state} />
      ))}
      <Note>
        {t(
          "Отправка из студии отключена. Нужны подтверждённые права, актуальное решение Review и отдельный доступ к площадке.",
          "Sending is disabled. Verified rights, current Review approval and platform access are required.",
        )}
      </Note>
      <External to="social">Social Hub</External>
    </>
  );
}

function Finder() {
  const { a, s, t, f, modal, edit, store, show, failed, flow, board } = useStudio(),
    [q, search] = useState("");
  const match = (v: string) => v.toLowerCase().includes(q.trim().toLowerCase());
  const tools = modal === "tools",
    all = crew(t);
  const items = library(t)
    .flatMap((g) => g.items)
    .filter(([u, v]) => match(u + " " + v));
  const nodes = visible(flow.draft).filter((k) => match(k + " " + all[k].title + " " + all[k].node));
  const docs = s.items.filter((x) => !x.draft.archived && match(x.draft.name));
  const jobs = f.jobs?.filter((x) => match(x.stage + " " + x.id + " " + x.state)) ?? [];
  const clips = f.clips?.filter((c) => match(c.label + " " + c.id)) ?? [];
  return (
    <>
      <label>
        {tools
          ? t("Каталог Factory", "Factory tools")
          : t("Доступные данные", "Available data") + " · " + a.name}
        <input
          type="search"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.preventDefault();
              show(null);
            }
          }}
          data-first
          placeholder={t("Роль, процесс, инструмент, ID задания", "Role, workflow, tool or job ID")}
          value={q}
          onChange={(e) => search(e.target.value)}
        />
      </label>
      {!tools && (
        <>
          {!!nodes.length && <h3>{t("Узлы", "Nodes")}</h3>}
          {nodes.map((k) => (
            <button className="link" key={k} onClick={() => edit(k)}>
              {all[k].title} · {all[k].node}
              <ChevronRight />
            </button>
          ))}
          <Templates
            query={q}
            create={() => {
              if (store(add(s, fresh(t)))) show(null);
            }}
          />
          {!!docs.length && <h3>{t("Процессы", "Workflows")}</h3>}
          {docs.map((doc) => (
            <button
              className="link"
              key={doc.draft.uid}
              disabled={failed}
              onClick={() => {
                if (store({ ...s, current: doc.draft.uid })) board();
              }}
            >
              {doc.draft.name}
              <ChevronRight />
            </button>
          ))}
          {!!jobs.length && <h3>{t("Задания", "Jobs")}</h3>}
          {jobs.map((j) => (
            <External key={j.id} to={jobUrl(j) + "&account=" + encodeURIComponent(a.slug)}>
              {j.stage} · {j.state}
            </External>
          ))}
          {!!clips.length && <h3>Review</h3>}
          {clips.map((c) => (
            <External key={c.id} to={clipUrl(c)}>
              {c.label}
            </External>
          ))}
        </>
      )}
      {!!items.length && <h3>{t("Инструменты", "Tools")}</h3>}
      {items.map(([path, label]) => (
        <External key={path} to={path}>
          {label}
        </External>
      ))}
      {tools && !items.length && <p>{t("Совпадений нет", "No matches")}</p>}
    </>
  );
}
function Events() {
  const { t, f, reload, a } = useStudio();
  const warnings = alarmJobs(f);
  return (
    <>
      <h3>{a.name}</h3>
      {!f.jobs ? (
        <p>{t("Нет связи с очередью.", "Queue unavailable.")}</p>
      ) : !warnings.length ? (
        <p>
          {t(
            "Среди последних 50 заданий нет ошибок и ожиданий, требующих внимания.",
            "No alerts among the last 50 jobs.",
          )}
        </p>
      ) : (
        warnings.map((j) => (
          <External key={j.id} to={jobUrl(j) + "&account=" + encodeURIComponent(a.slug)}>
            {j.stage + " · " + j.state + " " + (j.error_class ?? "")}
          </External>
        ))
      )}
      <h3>{t("Система", "System")}</h3>
      {f.status ? (
        f.status.notices.length ? (
          f.status.notices.map((n, i) => (
            <div className="block" key={i}>
              <strong>
                {n.code === "SUPERVISOR_OFF"
                  ? t("Диспетчер не запущен", "Supervisor off")
                  : n.title || n.code}
              </strong>
              <small>{n.code}</small>
            </div>
          ))
        ) : (
          <p>{t("Нет уведомлений", "No notices")}</p>
        )
      ) : (
        <p>{t("Нет данных.", "No data.")}</p>
      )}
      <button className="secondary" onClick={reload}>
        {t("Обновить", "Refresh")}
      </button>
      <LinkButton page="runs">{t("Все задания", "All jobs")}</LinkButton>
    </>
  );
}
function Resources() {
  const { t, f, reload } = useStudio(),
    r = f.tel;
  return (
    <>
      <p>
        {t(
          "Показатели всей машины. Обновление каждые 15 секунд в активном окне.",
          "Machine-wide readings. Refreshes every 15 seconds in the active window.",
        )}
      </p>
      <Data k="CPU" v={r?.cpu.available ? Math.round(r.cpu.percent) + "%" : null} />
      <Data
        k="RAM"
        v={r?.ram.available ? r.ram.used_gb.toFixed(1) + " / " + r.ram.total_gb.toFixed(1) + " GB" : null}
      />
      <Data
        k="GPU"
        v={
          r?.gpu.available
            ? r.gpu.name + " · " + (r.gpu.utilization_pct === null ? "—" : r.gpu.utilization_pct + "%")
            : null
        }
      />
      <Data k="VRAM" v={r?.gpu.available ? r.gpu.used_mb + " / " + r.gpu.total_mb + " MB" : null} />
      <Data
        k={t("Свободно на диске", "Free disk")}
        v={r?.disk.available ? r.disk.free_gb.toFixed(1) + " GB" : null}
      />
      <Data k={t("Воркеры", "Workers")} v={f.status?.workers_live} />
      <button className="secondary" onClick={reload}>
        {t("Обновить", "Refresh")}
      </button>
      <External to="/workers">{t("Состояние воркеров", "Worker status")}</External>
    </>
  );
}
function Emergency() {
  const { t, online, f, reload, show } = useStudio();
  const [waiting, busy] = useState(false),
    [error, fail] = useState(false),
    [confirmed, done] = useState<boolean | null>(null);
  const stopped = f.status?.kill_switch.engaged;
  async function change() {
    if (stopped === undefined || waiting || !online) return;
    busy(true);
    fail(false);
    try {
      const state = await halt(!stopped);
      done(state.kill_switch.engaged);
    } catch {
      fail(true);
    } finally {
      busy(false);
      reload();
    }
  }
  return (
    <>
      <h3>
        <OctagonX />
        {online ? t("Только тестовая Factory", "Test Factory only") : t("Офлайн-демо", "Offline demo")}
      </h3>
      <p>
        {t(
          "Действие относится ко всем аккаунтам изолированного стенда. Оно запрещает выдачу новых заданий, без отмены текущих. Рабочая Factory управляется отдельно.",
          "Affects all accounts of the isolated instance. It prevents new work without cancelling existing jobs. The production instance is separate.",
        )}
      </p>
      {confirmed !== null ? (
        <div className="block" role="status">
          {confirmed
            ? t("Стенд подтвердил остановку", "Stop confirmed by test server")
            : t("Стенд подтвердил снятие остановки", "Test server confirmed release")}
        </div>
      ) : stopped === undefined ? (
        <p>
          {t(
            "Связи со стендом нет. Для реальной остановки откройте «Стоп» в работающей Factory.",
            "Test server unavailable. Use Stop in the active Factory for real operations.",
          )}
        </p>
      ) : (
        <button className="critical" disabled={waiting} onClick={change}>
          {waiting
            ? t("Ожидание ответа…", "Waiting…")
            : stopped
              ? t("Снять остановку на стенде", "Release test stop")
              : t("Остановить тестовый стенд", "Stop test instance")}
        </button>
      )}
      {error && (
        <p role="alert">
          {t("Нет подтверждения. Проверьте текущее состояние.", "No confirmation. Check current status.")}
        </p>
      )}
      <button className="secondary" data-first onClick={() => show(null)}>
        {t("Закрыть", "Close")}
      </button>
    </>
  );
}
