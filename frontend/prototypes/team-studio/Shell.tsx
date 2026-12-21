import { KadrMark, Wordmark } from "../../src/brand/KadrDeck";
import React, { useState } from "react";
import {
  Activity,
  Sparkles,
  Layers,
  Bell,
  ChevronDown,
  ChevronRight,
  Ellipsis,
  Film,
  Gauge,
  History,
  House,
  LayoutList,
  Menu,
  Network,
  OctagonX,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Radio,
  Search,
  Settings2,
  ShieldAlert,
  UserRound,
  UsersRound,
  Workflow,
  X,
  PencilLine,
  Scan,
  ArrowUpRight,
  Unlink2,
  Check,
} from "lucide-react";
import { Poster } from "../../src/workflow/Posters";
import { Home, guide } from "./Catalog";
import { crew, roles, children, visible, recipeTitle, inputs, type Id } from "./graph";
import { useStudio } from "./context";
import { alarmJobs } from "./data";
import { useInput } from "./Composer";
import { Canvas } from "./Canvas";

export function Rail({
  wide,
  toggle,
  phone = false,
}: {
  wide: boolean;
  toggle: () => void;
  phone?: boolean;
}) {
  const { t, show, online, board, landing } = useStudio();
  const links = [
    { icon: House, title: t("Главная", "Home"), page: "home" },
    { icon: Workflow, title: t("Конструктор", "Builder"), page: null },
    { icon: Film, title: t("Мои видео", "My videos"), page: "videos" },
    { icon: Radio, title: t("Публикации", "Publishing"), page: "publish" },
    { icon: UsersRound, title: t("Аккаунты", "Accounts"), page: "account" },
  ] as const;
  return (
    <aside className={"rail " + (wide ? "expanded" : "folded")}>
      <button className="brand" onClick={() => board(true)} aria-label="KadrDeck">
        <KadrMark />
        <strong><Wordmark/></strong>
      </button>
      <nav aria-label={t("Разделы", "Sections")}>
        {links.map(({ icon: Icon, title, page }) => (
          <button
            key={title}
            title={title}
            aria-label={title}
            aria-current={(landing ? page === "home" : !page) ? "page" : undefined}
            onClick={() => {
              if (page === "home" || !page) board(page === "home");
              else show(page);
              if (!page) document.querySelector<HTMLElement>(".scroll")?.scrollTo(0, 0);
            }}
          >
            <Icon />
            <span>{title}</span>
          </button>
        ))}
      </nav>
      <hr />
      <button
        title={t("Система", "System")}
        aria-label={t("Система", "System")}
        onClick={() => show("tools")}
      >
        <Settings2 />
        <span>{t("Система", "System")}</span>
      </button>
      <div className="push" />
      {online && (
        <a
          href="/"
          title={t("Штатная Factory", "Original Factory")}
          aria-label={t("Штатная Factory", "Original Factory")}
          target="_blank"
          rel="noreferrer"
        >
          <ArrowUpRight />
          <span>{t("Штатная Factory", "Original Factory")}</span>
        </a>
      )}
      <button
        data-rail
        aria-label={t(wide ? "Свернуть меню" : "Раскрыть меню", wide ? "Collapse sidebar" : "Expand sidebar")}
        aria-expanded={wide}
        onClick={toggle}
      >
        {phone ? <X /> : wide ? <PanelLeftClose /> : <PanelLeftOpen />}
        <span>{t(phone ? "Закрыть" : "Свернуть", phone ? "Close" : "Collapse")}</span>
      </button>
    </aside>
  );
}
export function AccountButton() {
  const { confirmChange } = useInput();
  const { a, accounts, t, switchTo, failed } = useStudio();
  return (
    <label className="account" title={a.name}>
      <span className={"monogram " + (a.slug === "food" ? "mint" : "")}>{a.name[0]}</span>
      <b>
        {a.name} <i>{a.language.toUpperCase()}</i>
      </b>
      <ChevronDown />
      <select
        value={a.slug}
        disabled={failed}
        aria-label={t("Контент-аккаунт", "Content account")}
        onChange={(e) => {
          if (e.target.value !== a.slug && confirmChange()) switchTo(e.target.value);
        }}
      >
        {accounts.map((z) => (
          <option key={z.id} value={z.slug}>
            {z.name} · {z.language.toUpperCase()}
          </option>
        ))}
      </select>
    </label>
  );
}
export function StopButton() {
  const { f, t, show } = useStudio();
  const label = t("Аварийная остановка", "Emergency stop");
  return (
    <button className="stop" aria-label={label} title={label} onClick={() => show("stop")}>
      <OctagonX />
      <span>{f.status?.kill_switch.engaged ? t("Пауза", "Held") : t("Стоп", "Stop")}</span>
    </button>
  );
}
function Header() {
  const { a, f, t, show, flow, failed, checkpoint, ask } = useStudio();
  const alarm = alarmJobs(f).length + (f.status?.notices.length ?? 0);
  const meter = f.tel?.cpu.available ? Math.round(f.tel.cpu.percent) + "%" : "—";
  const gpu =
    f.tel?.gpu.available && f.tel.gpu.utilization_pct != null
      ? Math.round(f.tel.gpu.utilization_pct) + "%"
      : "—";
  const work = (
    <button
      className="docAction"
      aria-label={t("Меню процесса", "Workflow menu")}
      onClick={() => show("files")}
    >
      <span>
        <b title={flow.draft.name}>{flow.draft.name}</b>
        <small>
          {failed ? <ShieldAlert /> : <Check />}
          {failed
            ? t("Только в памяти", "In memory")
            : localData()
              ? t("Сохранено локально", "Saved locally")
              : t("Локальный черновик", "Local draft")}
        </small>
      </span>
      <ChevronDown />
    </button>
  );
  function localData() {
    try {
      return !!localStorage.getItem("acf.team.ux.v2/" + encodeURIComponent(a.id));
    } catch {
      return false;
    }
  }
  const run = (
    <div className="actions">
      <button
        className="circle checkDraft"
        aria-label={t("Проверить процесс", "Check workflow")}
        disabled={failed}
        title={t("Проверить процесс", "Check workflow")}
        onClick={() => checkpoint("check")}
      >
        <Scan />
        <span>{t("Проверить", "Check")}</span>
      </button>
      <button
        className="circle history"
        title={t("История запусков", "Run history")}
        aria-label={t("История запусков", "Run history")}
        onClick={() => show("runs")}
      >
        <History />
        <span>{t("Запуски", "Runs")}</span>
      </button>
      <button
        className="action"
        disabled={failed}
        title={t("Проверить и подготовить выпуск", "Check and prepare episode")}
        onClick={() => show("handoff")}
      >
        <Play fill="currentColor" />
        {t("Запуск", "Run")}
      </button>
    </div>
  );
  const system = (
    <div className="system">
      <button
        className="circle met"
        style={{ "--cpu": meter === "—" ? "0%" : meter } as React.CSSProperties}
        title={t("Ресурсы компьютера", "Computer resources") + " · CPU " + meter + " · GPU " + gpu}
        aria-label={t("Ресурсы компьютера", "Computer resources") + " · CPU " + meter + " · GPU " + gpu}
        onClick={() => show("resources")}
      >
        <Activity />
        <span>
          CPU {meter}
          <br />
          GPU {gpu}
        </span>
      </button>
      <button
        className="copilotKey"
        aria-label="Factory AI Copilot"
        title="Factory AI Copilot · DEMO"
        onClick={() => ask()}
      >
        <Sparkles />
        <b>AI</b>
      </button>
      <button
        className="circle alerts"
        title={t("Уведомления", "Notifications")}
        aria-label={t("Уведомления", "Notifications")}
        onClick={() => show("events")}
      >
        <Bell />
        {alarm > 0 && <em>{alarm}</em>}
      </button>
      <button
        className="circle profile"
        title={t("Меню пользователя", "User menu")}
        aria-label={t("Меню пользователя", "User menu")}
        onClick={() => show("settings")}
      >
        <UserRound />
      </button>
      <StopButton />
    </div>
  );
  const search = (
    <button
      className="circle search"
      aria-label={t("Глобальный поиск", "Global search")}
      title={t("Поиск · Ctrl K", "Search · Ctrl K")}
      onClick={() => show("search")}
    >
      <Search />
      <span>{t("Поиск по студии", "Search the studio")}</span>
      <kbd>Ctrl K</kbd>
    </button>
  );
  const account = (
    <div className="identity">
      <button className="burger" aria-label={t("Открыть меню", "Open menu")} onClick={() => show("menu")}>
        <Menu />
      </button>
      <AccountButton />
    </div>
  );
  return (
    <header className="top unified">
      {account}
      {work}
      {search}
      {run}
      {system}
    </header>
  );
}
function Art() {
  return (
    <div className="poster" aria-hidden>
      <div className="orb" />
      <div className="echo c3" />
      <div className="echo c2" />
      <div className="echo c1" />
      <div className="filmstrip">
        <div className="image">
          <Poster kind="story" />
        </div>
        <div className="filmRight">
          <Poster kind="story" />
        </div>
      </div>
      <div className="hud">
        <span>01</span>
        <i />
        <span>02</span>
        <i />
        <span>03</span>
      </div>
    </div>
  );
}
function Brief() {
  const { t, flow, show } = useStudio(),
    d = flow.draft;
  return (
    <section className="brief">
      <div className="eyebrow">
        <span />
        DEMO · {t("Шаблон", "Template")} v1 · {(d.language ?? "").toUpperCase()}{" "}
        {d.cadence === "daily" && t("Ежедневно · план", "Daily · plan")}
      </div>
      <h1>{recipeTitle(d.recipe ?? "team", t)}</h1>
      <p>{guide(d.recipe ?? "team", t)}</p>
      <button aria-label={t("Задать тему", "Set topic")} className="topic" onClick={() => show("brief")}>
        <PencilLine />
        <span className={d.brief ? "has" : ""}>
          {d.brief || t("О чём будет выпуск?", "What is this episode about?")}
        </span>
        <ChevronRight />
      </button>
      <Art />
    </section>
  );
}
function Phases() {
  const { t, flow, edit } = useStudio(),
    spec = crew(t),
    members = visible(flow.draft);
  const groups: { title: string; items: Id[] }[] = [
    {
      title: t("Замысел и источники", "Brief & sources"),
      items: ["research", "product", "clip", "source", "hook", "script", "asr"],
    },
    {
      title: t("Производство", "Production"),
      items: [
        "art",
        "footage",
        "video",
        "scene",
        "camera",
        "blend",
        "actor",
        "voice",
        "recut",
        "cut",
        "captions",
        "edit",
      ],
    },
    {
      title: t("Проверка и выпуск", "Review & delivery"),
      items: ["manager", "rights", "review", "publish", "analyst"],
    },
  ];
  return (
    <div className="phases">
      {groups.map((g) => {
        const list = members.filter((k) => g.items.includes(k));
        if (!list.length) return null;
        return (
          <details key={g.title} open>
            <summary>
              {g.title}
              <small>{list.length}</small>
            </summary>
            {list.map((id) => {
              const r = spec[id],
                Icon = r.icon;
              const lost = inputs[id].some(
                (p) => !flow.draft.edges.some((w) => w.port === p && w.target === id),
              );
              return (
                <button key={id} className="phaseStep" data-role={id} onClick={() => edit(id)}>
                  <Icon style={{ color: r.tone }} />
                  <span>
                    <b>{r.node}</b>
                    <small>
                      {lost ? t("Восстановите обязательный вход", "Reconnect required input") : r.about}
                    </small>
                  </span>
                  <ChevronRight />
                </button>
              );
            })}
          </details>
        );
      })}
    </div>
  );
}
function Stages() {
  const { t, flow, edit } = useStudio(),
    all = crew(t),
    d = flow.draft;
  if ((d.recipe && d.recipe !== "team") || d.blender) return <Phases />;
  return (
    <div className="stages">
      {[0, 1].map((col) => (
        <section key={col} className="list">
          <header>
            <span>
              {col
                ? t("Сборка и контроль", "Finishing & control")
                : t("Подготовка и съёмка", "Planning & footage")}
            </span>
            <small>{col ? "06 – 10" : "01 – 05"}</small>
          </header>
          {roles.slice(col * 5, col * 5 + 5).map((id, i) => {
            const r = all[id],
              Icon = r.icon,
              idx = i + 1 + col * 5;
            const lost = children(id).some((k) => inputs[k].some((p) => !d.edges.some((e) => e.port === p)));
            return (
              <button
                key={id}
                data-role={id}
                className="row"
                style={{ "--tone": r.tone } as React.CSSProperties}
                onClick={() => edit(id)}
              >
                <small>{String(idx).padStart(2, "0")}</small>
                <i className="glyph">
                  <Icon />
                </i>
                <span>
                  <b>{r.title}</b>
                  <span>
                    {lost ? t("Восстановите обязательную связь", "Reconnect required input") : r.about}
                  </span>
                </span>
                {lost ? <Unlink2 className="warn" /> : <ChevronRight />}
              </button>
            );
          })}
        </section>
      ))}
    </div>
  );
}
function ViewBar() {
  const { t, pro, setMode, show, node, test, failed, checkpoint } = useStudio();
  return (
    <div className="viewbar">
      <h2>
        {pro && <i className="demo">DEMO</i>}
        {pro ? t("Схема выпуска", "Workflow graph") : t("Этапы выпуска", "Episode stages")}
      </h2>
      <div className="checks">
        <button
          aria-label={t("Проверить граф", "Preflight")}
          title={t("Проверить граф", "Preflight")}
          disabled={failed}
          onClick={() => checkpoint("check")}
        >
          <Scan />
          <span>{t("Проверка", "Preflight")}</span>
        </button>
        <button
          aria-label={t("Тест узла", "Test node")}
          title={t("Тест узла", "Test node")}
          onClick={() => test(node)}
        >
          <Gauge />
          <span>{t("Тест узла", "Test node")}</span>
        </button>
      </div>
      <div className="switch" aria-label={t("Представление", "View")} role="group">
        <button
          data-view="simple"
          onClick={() => {
            show(null);
            setMode(false);
          }}
          aria-pressed={!pro}
        >
          <LayoutList />
          {t("Простой", "Simple")}
        </button>
        <button data-view="pro" onClick={() => setMode(true)} aria-pressed={pro}>
          <Network />
          {t("Профессиональный", "Professional")}
        </button>
      </div>
      <button
        className="more"
        title={t("Действия процесса", "Workflow actions")}
        aria-label={t("Действия процесса", "Workflow actions")}
        onClick={() => show("files")}
      >
        <Ellipsis />
      </button>
    </div>
  );
}
export function Shell() {
  const { t, f, s, flow, online, failed, variant, pro, show, edit, update, announce, landing } = useStudio();
  const [groups, group] = useState(false);
  const [wide, toggle] = useState(() => new URLSearchParams(location.search).get("rail") === "open");
  const d = flow.draft;
  return (
    <>
      <a className="skip" href="#content">
        {t("К содержимому", "Skip to content")}
      </a>
      <Rail wide={wide} toggle={() => toggle(!wide)} />
      <div className="work">
        <Header />
        {failed && (
          <div className="warning" role="alert">
            {t(
              "Хранилище недоступно или изменено. Новые правки только в памяти.",
              "Storage unavailable or changed in another tab. Edits are in memory.",
            )}
            <a
              download="team-drafts.json"
              href={"data:application/json," + encodeURIComponent(JSON.stringify(s))}
            >
              {t("Скачать копию", "Download backup")}
            </a>
          </div>
        )}
        {f.status?.kill_switch.engaged && (
          <div className="warning" role="status">
            {t("Остановка включена на тестовом стенде", "Test system stopped")}
          </div>
        )}
        <main
          className={"scroll" + (!landing && pro ? " pro" : "")}
          id="content"
          key={d.uid + pro + String(landing)}
          tabIndex={-1}
        >
          <div className="workspace">
            {landing ? (
              <Home />
            ) : (
              <>
                {!pro && <Brief />}
                <ViewBar />
                {!pro ? (
                  <Stages />
                ) : (
                  <>
                    <div className="graphhelp">
                      <button onClick={() => show("search")}>
                        <Search />
                        {t("Узлы и шаблоны", "Nodes & templates")}
                      </button>
                      <button className="groupToggle" aria-expanded={groups} onClick={() => group(!groups)}>
                        <Layers />
                        {t("Этапы", "Groups")}
                      </button>
                      <button onClick={() => show("brief")}>
                        <PencilLine />
                        {d.brief || t("Задать тему", "Set topic")}
                      </button>
                    </div>
                    <div className="graphlayout">
                      {groups && (
                        <aside className="phaseAside">
                          <Phases />
                        </aside>
                      )}
                      <Canvas
                        d={d}
                        f={f}
                        t={t}
                        edit={edit}
                        update={update}
                        bad={() => announce(t("Выберите совместимый вход", "Choose a compatible input"))}
                      />
                      <div id="dock" />
                    </div>
                    <div className="nodeList">
                      {visible(d).map((k) => (
                        <button key={k} onClick={() => edit(k)}>
                          {crew(t)[k].node}
                          <ChevronRight />
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </>
            )}
            <footer>
              <span>
                <span className="dot" />
                {online ? t("Тестовая Factory", "Test Factory") : t("Офлайн-демо", "Offline demo")}
              </span>
              <span>{t("Без автопубликации", "Automatic publishing off")}</span>
              <button onClick={() => show("settings")}>
                {t("Шапка", "Top bar")} {variant} <Settings2 />
              </button>
            </footer>
          </div>
        </main>
      </div>
    </>
  );
}
