import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { readPoster } from "./MediaPreview";
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Boxes,
  Check,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  Clapperboard,
  Copy,
  Ellipsis,
  ExternalLink,
  Film,
  GitFork,
  House,
  Layers3,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Plus,
  Radio,
  Save,
  Settings2,
  Share2,
  Users,
  Workflow,
  ListVideo as ListVideoIcon,
  ChevronRight,
  History as Clock,
} from "lucide-react";
import { Board, type LocalPreview } from "./Board";
import {
  AccountInfo,
  Activity,
  Compact,
  External,
  History,
  Inspector,
  Modal,
  Publishing,
  Tools,
  VideoShelf,
} from "./Panels";
import { Poster } from "./Posters";
import {
  chain,
  copyFlow,
  create,
  dailyGraph,
  videoGraph,
  localEpisode,
  insert,
  ports,
  keyFor,
  link,
  position,
  readShelf,
  restore,
  projectStory,
  snapshot,
  stamp,
  step,
  templates,
  templateTitles,
  titles,
  types,
  validate,
  without,
  words,
  type Flow,
  type Graph,
  type Kind,
  type Lang,
  type Point,
  type Shelf,
  type Template,
  type Text,
} from "./graph";
import { readiness, type Feed } from "./feed";
import "./studio.css";

type View = "home" | "board" | "runs";
type Panel =
  | "tools"
  | "accounts"
  | "publish"
  | "videos"
  | "rename"
  | "copy"
  | "menu"
  | "versions"
  | "check"
  | "choose"
  | "step"
  | "group"
  | "nav"
  | "activity";
type Props = {
  feed: Feed;
  initialLanguage: Lang;
  switchTo: (slug: string) => void;
  episodeBinding?: (input: import("./GraphBinding").CheckedGraph) => ReactNode;
  videoBinding?: (input: import("./GraphBinding").CheckedGraph) => ReactNode;
  graphBinding?: (input: import("./GraphBinding").CheckedGraph) => ReactNode;
  storyBinding?: (input: import("./StoryBinding").CheckedStory) => ReactNode;
};
const currentView = (): View => {
  const v =
    location.protocol === "file:" ? location.hash.slice(1) : new URLSearchParams(location.search).get("view");
  return v === "board" || v === "runs" ? v : "home";
};
function startShelf(id: string) {
  try {
    return readShelf(id);
  } catch {
    return null;
  }
}
function saveLocal(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}
function loadLocal(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function useNarrow(query: string) {
  const [small, set] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const size = matchMedia(query);
    const update = () => set(size.matches);
    size.addEventListener("change", update);
    return () => size.removeEventListener("change", update);
  }, [query]);
  return small;
}
function Templates({ t, start }: { t: Text; start: (k: Template) => void }) {
  const hints = {
    story: t("От темы и трёх сцен до монтажа", "From an idea and three shots to a cut"),
    cut: t("Из исходника с правами и речью", "From licensed footage with speech"),
    render: t("Внешний рендер и импорт MP4", "External render and MP4 import"),
  };
  return (
    <div className="wf-templates">
      {types.map((k, i) => {
        const Icon = [Clapperboard, Film, Boxes][i]!;
        return (
          <button key={k} className="wf-template" data-template={k} onClick={() => start(k)}>
            <div className="wf-art">
              <Poster kind={k} />
              <span>
                <Icon size={20} />
              </span>
              <small>
                {templates[k].length} {t("этапов", "steps")}
              </small>
            </div>
            <div>
              <h3>{templateTitles(t)[k]}</h3>
              <p>{hints[k]}</p>
              <ArrowUpRight />
            </div>
          </button>
        );
      })}
    </div>
  );
}

export function WorkflowStudio({ feed, initialLanguage, switchTo, storyBinding, graphBinding, episodeBinding, videoBinding }: Props) {
  const { account: a, accounts } = feed;
  const [language, setLanguage] = useState<Lang | null>(() =>
    loadLocal("wf.lang") === "en" ? "en" : loadLocal("wf.lang") === "ru" ? "ru" : null,
  );
  const lang = language ?? initialLanguage,
    t = useMemo(()=>words(lang),[lang]);
  const small = useNarrow("(max-width: 760px)");
  const hideRail = useNarrow("(max-width: 960px)");
  const [pro, setPro] = useState(() => loadLocal("wf.mode") === "pro");
  const [raw, setShelf] = useState(() => startShelf(a.id));
  const shelf = raw ?? { items: [] };
  const [initialValue] = useState(() => loadLocal(keyFor(a.id)));
  const stored = useRef<string | null>(initialValue);
  const [failed, fail] = useState(!raw);
  const [screen, setView] = useState<View>(currentView);
  const [panel, show] = useState<Panel | null>(null);
  const [archived, archive] = useState(false);
  const previews = useRef<Record<string, LocalPreview>>({});
  const pending = useRef(new Map<string,()=>void>());
  const [, redraw] = useState(0);
  function release(id?: string) {
    for (const key of id ? [id] : Object.keys(previews.current)) {
      const media = previews.current[key];
      pending.current.get(key)?.();
      pending.current.delete(key);
      if (media) URL.revokeObjectURL(media.url);
      delete previews.current[key];
    }
  }
  useEffect(() => () => release(), []);
  function attach(id: string, file?: File) {
    if (file && !g?.nodes.some(n => n.id === id && n.kind !== "review")) return;
    if (file && (file.size === 0 || file.size > 100 * 1024 * 1024 ||
        !["image/png", "image/jpeg", "image/webp", "video/mp4", "video/webm", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/ogg"].includes(file.type))) {
      notify(t("Выберите PNG, JPEG, WebP, MP4, WebM, WAV, MP3 или OGG до 100 МБ", "Choose PNG, JPEG, WebP, MP4, WebM, WAV, MP3 or OGG up to 100 MB"));
      return;
    }
    release(id);
    if (file) {
      const media = { url: URL.createObjectURL(file), video: file.type.startsWith("video/"), audio:file.type.startsWith("audio/") };
      previews.current[id]=media;
      if(media.video)pending.current.set(id,readPoster(media.url,poster=>{
        if(previews.current[id]!==media)return;
        pending.current.delete(id);
        previews.current[id]={...media,poster};
        redraw(n=>n+1);
      }));
    }
    redraw((n) => n + 1);
  }
  const [notice, notify] = useState("");
  const [slim, slimNav] = useState<boolean | null>(null);
  const [nodeId, selectNode] = useState("");
  const navigateTo = useRef<((id: string) => void) | null>(null);
  const following = useRef<string | null>(null);
  const [fold, foldNodes] = useState(false);
  const [picker, library] = useState(false);
  const [name, rename] = useState("");
  const [target, changeTarget] = useState("");
  const [from, groupFrom] = useState("");
  const [to, groupTo] = useState("");
  const [issues, setIssues] = useState<string[]>([]);
  const flow = shelf.items.find((f) => f.id === shelf.current && !f.archived);
  const view = flow ? screen : "home";
  const minimal = slim ?? view !== "home";
  const g = flow?.graph;
  const item = g?.nodes.find((n) => n.id === nodeId) ?? g?.nodes[0];
  const store = (next: Shelf) => {
    const key = keyFor(a.id);
    const data = JSON.stringify(next);
    if (failed || loadLocal(key) !== stored.current || !saveLocal(key, data)) {
      fail(true);
    } else stored.current = data;
    setShelf(next);
  };
  const write = (value: Flow) =>
    store({ ...shelf, items: shelf.items.map((f) => (f.id === value.id ? value : f)) });
  // A bounded editing history, separate from explicit version snapshots.
  // Never keep object URLs, approvals or files in the document.
  const historyStack = useRef<{past: Graph[]; future: Graph[]}>({past:[],future:[]});
  const resetHistory = () => { historyStack.current = {past:[],future:[]}; };
  const update = (graph: Graph) => {
    if (!flow || graph === flow.graph) return;
    historyStack.current = {past:[...historyStack.current.past.slice(-29),flow.graph],future:[]};
    write({ ...flow, graph, updated: stamp() });
  };
  function travel(action: "past" | "future") {
    if (!flow) return;
    const stack = historyStack.current;
    const graph = stack[action].pop();
    if (!graph) return;
    stack[action === "past" ? "future" : "past"].push(flow.graph);
    for (const id of Object.keys(previews.current)) if (!graph.nodes.some(n => n.id === id)) release(id);
    write({...flow,graph,updated:stamp()});
    foldNodes(false);
    if (!graph.nodes.some(n => n.id === nodeId)) selectNode("");
  }
  function duplicate(ids: string[]) {
    if (!g) return;
    const selected = new Set(ids);
    const source = g.nodes.filter(n => selected.has(n.id));
    if (!source.length) return;
    const pairs = new Map<string,string>();
    const offset = Math.max(...g.nodes.map(n => n.position.y)) - Math.min(...source.map(n => n.position.y)) + 248;
    const nodes = source.map(n => {
      const clone = step(n.kind,{x:n.position.x,y:n.position.y+offset});
      pairs.set(n.id,clone.id);
      return {...clone,note:n.note,setting:n.setting};
    });
    const edges = g.edges.flatMap(e => {
      const from = pairs.get(e.source), to = pairs.get(e.target);
      return from && to ? [{source:from,target:to}] : [];
    });
    update({...g,nodes:[...g.nodes,...nodes],edges:[...g.edges,...edges]});
    choose(nodes[0]!.id);
  }
  function go(next: View) {
    if (next === "home") release();
    setView(next);
    show(null);
    library(false);
    if (location.protocol !== "file:") {
      const url = new URL(location.href);
      if (next === "home") url.searchParams.delete("view");
      else url.searchParams.set("view", next);
      history.replaceState(history.state, "", url);
    } else location.replace("#" + next);
  }
  useEffect(() => {
    if (!notice) return;
    const timeout = setTimeout(() => notify(""), 3200);
    return () => clearTimeout(timeout);
  }, [notice]);
  useEffect(() => {
    const guard = (e: BeforeUnloadEvent) => {
      if (failed) {
        e.preventDefault();
        e.returnValue = true;
      }
    };
    const check = (e: StorageEvent) => {
      if (e.key === keyFor(a.id) || e.key === null) fail(true);
    };
    window.addEventListener("beforeunload", guard);
    window.addEventListener("storage", check);
    return () => {
      window.removeEventListener("beforeunload", guard);
      window.removeEventListener("storage", check);
    };
  }, [a.id, failed]);
  useEffect(() => {
    // Close a mobile overlay only when its layout disappears. A keypress
    // may arrive before the MediaQueryList change event after a resize.
    show((current) => ((!small && current === "step") || (!hideRail && current === "nav") ? null : current));
  }, [small, hideRail]);
  function open(f: Flow, isNew = false) {
    resetHistory();
    release();
    store(
      isNew
        ? insert(shelf, f)
        : { ...shelf, current: f.id, items: shelf.items.map((x) => (x.id === f.id ? f : x)) },
    );
    selectNode("");
    foldNodes(false);
    go("board");
    archive(false);
  }
  const start = (kind: Flow["preset"]) => {
    open(create(kind, t), true);
    if (small && kind === "story") show("step");
  };
  const choose = (id: string) => {
    selectNode(id);
    if (small) show("step");
  };
  function add(k: Kind, point?: Point, after?: string) {
    if (!g) return;
    let pos = point ?? position(g.nodes.length, g.nodes.length + 1);
    while (
      !point &&
      g.nodes.some((n) => Math.abs(n.position.x - pos.x) < 204 && Math.abs(n.position.y - pos.y) < 154)
    )
      pos = { x: pos.x, y: pos.y + 202 };
    const node = step(k, pos);
    const next = { ...g, nodes: [...g.nodes, node] };
    const connected = after ? link(next,after,node.id) : next;
    if (after && connected === next) {
      notify(t("Проверьте типы и занятые входы", "Check types and occupied inputs"));
      return;
    }
    update(connected);
    foldNodes(false);
    library(false);
    choose(node.id);
  }
  function connect(src: string, dst: string) {
    if (!g) return;
    const next = link(g, src, dst);
    if (next === g) notify(t("Проверьте типы и занятые входы", "Check types and occupied inputs"));
    else update(next);
  }
  function save(check: boolean) {
    if (!flow) return;
    const errors = check ? validate(flow.graph, t, feed.live && !!episodeBinding) : undefined;
    write(snapshot(flow, errors));
    library(false);
    if (errors) {
      setIssues(errors);
      show("check");
    } else notify(t("Создана локальная версия", "Created a local version"));
  }
  function transfer() {
    const dest = accounts.find((b) => b.slug === target);
    if (!flow || !dest || dest.id === a.id || failed) return;
    try {
      const data = insert(readShelf(dest.id), copyFlow(flow, false, t));
      if (!saveLocal(keyFor(dest.id), JSON.stringify(data))) throw Error();
      show(null);
      switchTo(dest.slug);
    } catch {
      notify(t("Не удалось сохранить копию. Исходник сохранён.", "Could not save copy. Original retained."));
    }
  }
  const profile = (
    <label className="wf-profile">
      <span className="wf-avatar">{a.name[0]}</span>
      <span>{a.name}</span>
      <ChevronDown />
      <select
        aria-label={t("Текущий аккаунт", "Current account")}
        disabled={failed}
        value={a.slug}
        onChange={(e) => switchTo(e.target.value)}
      >
        {accounts.map((b) => (
          <option key={b.id} value={b.slug}>
            {b.name}
          </option>
        ))}
      </select>
    </label>
  );
  const mode = (
    <div className="wf-mode" role="group" aria-label={t("Режим", "Mode")}>
      {[t("Простой", "Simple"), t("Профессиональный", "Professional")].map((s, i) => (
        <button
          key={s}
          aria-pressed={pro === !!i}
          onClick={() => {
            setPro(!!i);
            saveLocal("wf.mode", i ? "pro" : "simple");
          }}
        >
          {s}
        </button>
      ))}
    </div>
  );
  const navItems = [
    { Icon: House, label: t("Главная", "Home"), act: () => go("home"), active: view === "home" },
    {
      Icon: Workflow,
      label: t("Конструктор", "Builder"),
      act: () => (flow ? go("board") : show("choose")),
      active: view !== "home",
    },
    { Icon: ListVideoIcon, label: t("Мои видео", "My videos"), act: () => show("videos") },
    { Icon: Radio, label: t("Публикации", "Publishing"), act: () => show("publish") },
    { Icon: Users, label: t("Аккаунты", "Accounts"), act: () => show("accounts") },
  ];
  const nav = (
    <nav aria-label={t("Меню студии", "Studio navigation")}>
      {navItems.map(({ Icon, label, active, act }) => (
        <button
          key={label}
          aria-current={active ? "page" : undefined}
          aria-label={label}
          title={label}
          onClick={act}
        >
          <Icon />
          <span>{label}</span>
        </button>
      ))}
      <hr />
      <button
        title={t("Система", "System")}
        aria-label={t("Система", "System")}
        aria-expanded={panel === "tools"}
        onClick={() => show("tools")}
      >
        <Settings2 />
        <span>{t("Система", "System")}</span>
        <ChevronRight />
      </button>
    </nav>
  );
  const inspector =
    g && item ? (
      <Inspector
        episodes={feed.live && !!episodeBinding}
        feed={feed}
        t={t}
        pro={pro || small || flow?.preset === "blank"}
        graph={g}
        item={item}
        heading={heading => {
          if (heading && following.current === item.id) {
            following.current = null;
            heading.focus();
          }
        }}
        select={id => {
          following.current = id;
          if (navigateTo.current) navigateTo.current(id);
          else choose(id);
        }}
        preview={previews.current[item.id]}
        previewFile={(file) => attach(item.id, file)}
        change={(next) => update({ ...g, nodes: g.nodes.map((n) => (n.id === next.id ? next : n)) })}
        connect={connect}
        videos={() => show("videos")}
        disconnect={(id) => {
          update({ ...g, edges: g.edges.filter((e) => e.source !== id), group: [] });
          foldNodes(false);
        }}
        remove={() => {
          release(item.id);
          update(without(g, item.id));
          show(null);
          selectNode("");
          foldNodes(false);
        }}
      />
    ) : null;
  const controls = (
    <div className="wf-actions">
      <button
        title={t("Версии", "Versions")}
        aria-label={t("Версии", "Versions")}
        onClick={() => show("versions")}
      >
        <Clock />
      </button>
      <button
        title={t("Сохранить версию", "Save version")}
        aria-label={t("Сохранить версию", "Save version")}
        disabled={failed}
        onClick={() => save(false)}
      >
        <Save />
      </button>
      <button className="hot" disabled={failed} onClick={() => save(true)}>
        <CircleCheck />
        {t("Проверить", "Check")}
      </button>
    </div>
  );
  const filtered = shelf.items
    .filter((f) => f.archived === archived)
    .sort((a, b) => b.updated.localeCompare(a.updated));
  const heading = t("Новый процесс", "New workflow");
  const blank = (
    <button className="plain" onClick={() => start("blank")}>
      <Plus />
      {t("Пустая доска", "Blank board")}
    </button>
  );
  const title: Record<Panel, string> = {
    nav: t("Навигация", "Navigation"),
    tools: t("Система и все инструменты", "System and all tools"),
    accounts: t("Аккаунты", "Accounts"),
    publish: t("Публикации", "Publishing"),
    videos: t("Мои видео", "My videos"),
    activity: t("Активность", "Activity"),
    rename: t("Название процесса", "Workflow name"),
    copy: t("Копировать в аккаунт", "Copy to account"),
    menu: flow?.name ?? heading,
    versions: t("История версий", "Version history"),
    check: t("Проверка схемы", "Graph check"),
    choose: heading,
    step: t("Настройки узла", "Node settings"),
    group: t("Группа узлов", "Node group"),
  };
  const groupSteps = g ? chain(g, from) : [];
  const dialog = (): ReactNode => {
    switch (panel) {
      case "nav":
        return (
          <>
            {nav}
            {small && mode}
            {feed.live && (
              <External path="/" feed={feed}>
                {t("На главную KadrDeck", "KadrDeck home")}
              </External>
            )}
          </>
        );
      case "tools":
        return <Tools feed={feed} t={t} />;
      case "videos":
        return <VideoShelf feed={feed} t={t} />;
      case "publish":
        return <Publishing feed={feed} t={t} />;
      case "accounts":
        return (
          <>
            {profile}
            <AccountInfo feed={feed} t={t} />
          </>
        );
      case "activity":
        return <Activity feed={feed} t={t} />;
      case "choose":
        return (
          <>
            <Templates start={start} t={t} />
            {blank}
          </>
        );
      case "step":
        return inspector;
    }
    if (!flow || !g) return null;
    switch (panel) {
      case "menu":
        return (
          <div className="wf-stack">
            <button onClick={() => show("choose")}>
              <Plus />
              {heading}
            </button>
            <button
              onClick={() => {
                rename(flow.name);
                show("rename");
              }}
            >
              <Pencil />
              {t("Переименовать", "Rename")}
            </button>
            <button onClick={() => open(copyFlow(flow, true, t), true)}>
              <Copy />
              {t("Дублировать", "Duplicate")}
            </button>
            <button
              disabled={accounts.length < 2 || failed}
              onClick={() => {
                changeTarget(accounts.find((b) => b.id !== a.id)!.slug);
                show("copy");
              }}
            >
              <Share2 />
              {title.copy}
            </button>
            <button onClick={() => show("versions")}>
              <Clock />
              {title.versions}
            </button>
            <button
              onClick={() => {
                write({ ...flow, archived: true });
                go("home");
                archive(true);
              }}
            >
              <Archive />
              {t("В архив", "Archive")}
            </button>
          </div>
        );
      case "rename":
        return (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!name.trim()) return;
              write({ ...flow, name: name.trim(), updated: stamp() });
              show(null);
            }}
          >
            <label>
              {t("Название", "Name")}
              <input autoFocus maxLength={76} value={name} onChange={(e) => rename(e.target.value)} />
            </label>
            <button className="hot" disabled={!name.trim()}>
              <Check />
              {t("Сохранить", "Save")}
            </button>
          </form>
        );
      case "copy":
        return (
          <div className="wf-stack">
            <p>
              {flow.name} · {a.name}
            </p>
            <label>
              {t("Аккаунт назначения", "Destination account")}
              <select value={target} onChange={(e) => changeTarget(e.target.value)}>
                {accounts
                  .filter((b) => b.id !== a.id)
                  .map((b) => (
                    <option value={b.slug} key={b.id}>
                      {b.name}
                    </option>
                  ))}
              </select>
            </label>
            <p>
              {t(
                "Скопируются только типы узлов, связи, группы и расположение. Новый черновик откроется в выбранном аккаунте.",
                "Only node types, links, groups and layout are copied. The new draft opens in the destination account.",
              )}
            </p>
            <div className="wf-note">
              <CircleAlert />
              <p>
                {t(
                  "Тексты, модели, медиа, ключи API, права, решения Review и доступ к публикации не переносятся.",
                  "Text, models, media, API keys, rights, Review decisions and publishing access stay behind.",
                )}
              </p>
            </div>
            <button className="hot" onClick={transfer}>
              <Copy />
              {t("Создать копию", "Create copy")}
            </button>
          </div>
        );
      case "versions":
        return (
          <div className="wf-stack">
            <p>
              {t(
                "Только в этом браузере. Восстановление сначала сохранит текущую схему.",
                "Local to this browser. Restoration first checkpoints the current draft.",
              )}
            </p>
            <button
              disabled={failed}
              onClick={() => {
                save(false);
                show(null);
              }}
            >
              <Save />
              {t("Сохранить версию", "Save version")}
            </button>
            {[...flow.versions].reverse().map((v) => (
              <button
                disabled={failed}
                key={v.number}
                onClick={() => {
                  release();
                  resetHistory();
                  write(restore(flow, v));
                  selectNode("");
                  foldNodes(false);
                  go("board");
                }}
              >
                <ArchiveRestore />v{v.number} · {v.date.slice(0, 16).replace("T", " ")} UTC ·{" "}
                {t("Восстановить", "Restore")}
              </button>
            ))}
          </div>
        );
      case "check": {
        const first = g.nodes.find((n) => !ports[n.kind][0]);
        const path = first?.kind === "idea" ? "workspace?tab=agent" : "overview";
        const last = flow.versions.at(-1);
        const dailyLane = first?.kind === "assembly" && feed.live && !!graphBinding;
        const checked = last && last.check?.length === 0 && !failed && JSON.stringify(last.graph) === JSON.stringify(g)
          && !g.nodes.some(n => previews.current[n.id]);
        const lane = checked ? projectStory(last.graph, t) : null;
        if (!issues.length && feed.live && videoBinding && g.nodes.some(n => n.kind === "generate")) {
          return checked && last ? videoBinding({graph:last.graph,revision:last.number,flowId:flow.id,t,
            fresh:()=>!failed && loadLocal(keyFor(a.id)) === stored.current}) :
            <p role="alert">{t("Сохраните изменения и проверьте граф без локальных превью.",
                               "Save changes and check the graph without local previews.")}</p>;
        }
        if (!issues.length && first?.kind === "idea" && feed.live && episodeBinding &&
            g.nodes.some(n => n.kind === "script" && n.setting === "2")) {
          return checked && last ? episodeBinding({graph:last.graph,revision:last.number,flowId:flow.id,t,
            fresh:()=>!failed && loadLocal(keyFor(a.id)) === stored.current}) :
            <p role="alert">{t("Сохраните изменения и проверьте граф без локальных превью.",
                               "Save changes and check the graph without local previews.")}</p>;
        }
        const detail = g.nodes.find((n) => ["video", "source", "scene"].includes(n.kind));
        return (
          <div className="wf-stack">
            <h3>
              {issues.length
                ? t("Исправьте схему", "Check the following")
                : t("Связи корректны", "Valid connections")}
            </h3>
            {issues.map((s, i) => (
              <p key={i}>{s}</p>
            ))}
            {dailyLane ? (!issues.length && (checked && last && flow ?
              graphBinding({graph:last.graph, revision:last.number, flowId:flow.id, t,
                fresh:()=>!failed && loadLocal(keyFor(a.id)) === stored.current}) :
              <p role="alert">{t("Сохраните изменения и проверьте граф без локальных превью.",
                "Save your changes and validate without local previews.")}</p>)) :
            <p>
              {t(
                "Проверка локальная. Задание не создано. Тексты и параметры нужно перенести в редактор вручную.",
                "Local check only. No job submitted. Enter the text and settings manually in the editor.",
              )}
            </p>}
            {detail && (
              <div className="wf-note">
                <CircleAlert />
                <p>{readiness(detail.kind, feed, t)}</p>
              </div>
            )}
            {!issues.length && first?.kind === "idea" && (
              <label>
                {t(
                  "Вставьте тему в Factory Agent или выберите TXT",
                  "Paste this brief into Factory Agent or choose TXT",
                )}
                <textarea rows={3} readOnly value={first.note} onFocus={(e) => e.currentTarget.select()} />
              </label>
            )}
            {!issues.length && !dailyLane && (
              <External path={path} feed={feed}>
                {path === "overview"
                  ? t("К импорту с правами", "Open licensed import")
                  : t("Открыть Factory Agent", "Open Factory Agent")}
              </External>
            )}
            {feed.live && storyBinding && !issues.length && first?.kind === "idea" && (
              lane && last ? storyBinding({lane, revision: last.number, t,
                fresh: () => !failed && loadLocal(keyFor(a.id)) === stored.current})
                : <p>{t(
                  "Для связки с Daily укажите 2–4 темы по одной на строку. Нужна базовая схема без локальных файлов и дополнительных настроек или заметок.",
                  "To connect Daily, enter 2–4 topics, one per line. Use the default story without local files, extra settings or notes.")}</p>
            )}
            {!issues.length && first?.kind === "idea" && (
              <a
                className="wf-ext"
                download="factory-brief.txt"
                href={"data:text/plain;charset=utf-8," + encodeURIComponent(first.note)}
              >
                {t("Скачать тему для импорта · TXT", "Download brief for import · TXT")}
              </a>
            )}
            <button onClick={() => go("runs")}>
              <Clock />
              {t("Открыть историю", "View history")}
            </button>
          </div>
        );
      }
      case "group":
        return (
          <div className="wf-stack">
            <p>
              {t(
                "Сверните последовательные этапы в одну карточку. Связи сохраняются.",
                "Fold consecutive steps into one card without changing the links.",
              )}
            </p>
            <label>
              {t("От", "From")}
              <select
                value={from}
                onChange={(e) => {
                  groupFrom(e.target.value);
                  groupTo("");
                }}
              >
                {g.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {titles(t)[n.kind]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("До", "Through")}
              <select value={to} onChange={(e) => groupTo(e.target.value)}>
                <option value="">{t("Выберите конец цепочки", "Choose last node")}</option>
                {groupSteps.slice(1).map((n) => (
                  <option key={n.id} value={n.id}>
                    {titles(t)[n.kind]}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="hot"
              disabled={!to}
              onClick={() => {
                update({
                  ...g,
                  group: groupSteps.slice(0, groupSteps.findIndex((n) => n.id === to) + 1).map((n) => n.id),
                });
                foldNodes(true);
                show(null);
              }}
            >
              {t("Свернуть группу", "Fold group")}
            </button>
            {!!g.group.length && (
              <button
                onClick={() => {
                  update({ ...g, group: [] });
                  foldNodes(false);
                  show(null);
                }}
              >
                {t("Разгруппировать", "Ungroup")}
              </button>
            )}
          </div>
        );
    }
  };
  return (
    <div className={"wf" + (minimal ? " slim" : "") + (view === "board" ? " board" : "")} lang={lang}>
      <a className="wf-skip" href="#workflow-main">
        {t("К содержимому", "Skip to content")}
      </a>
      <aside className="wf-rail">
        <button className="wf-mark" onClick={() => go("home")} aria-label="Factory">
          <i>
            <Film />
          </i>
          <strong>FACTORY</strong>
        </button>
        {nav}
        <button
          className="wf-nav-toggle"
          title={t("Размер меню", "Toggle sidebar")}
          aria-label={t("Размер меню", "Toggle sidebar")}
          onClick={() => slimNav(!minimal)}
        >
          {minimal ? <PanelLeftOpen /> : <PanelLeftClose />}
          <span>{t("Свернуть", "Collapse")}</span>
        </button>
        {feed.live && (
          <a
            href="/"
            title={t("На главную KadrDeck", "KadrDeck home")}
            aria-label={t("На главную KadrDeck", "KadrDeck home")}
          >
            <ExternalLink />
            <span>{t("На главную KadrDeck", "KadrDeck home")}</span>
          </a>
        )}
      </aside>
      <div className="wf-work">
        <header className="wf-top">
          <button className="wf-burger" aria-label={t("Меню", "Menu")} onClick={() => show("nav")}>
            <Menu />
          </button>
          {profile}
          <span className="wf-tag">
            {feed.live ? t("Конструктор", "Builder") : t("Офлайн-демо", "Offline demo")}
          </span>
          <div className="wf-spacer" />
          {mode}
          <button title={title.activity} aria-label={title.activity} onClick={() => show("activity")}>
            <Radio />
            {feed.counts ? Object.values(feed.counts).reduce((x, y) => x + y, 0) : "—"}
          </button>
          <button
            onClick={() => {
              const val = lang === "ru" ? "en" : "ru";
              setLanguage(val);
              saveLocal("wf.lang", val);
            }}
          >
            {lang === "ru" ? "EN" : "RU"}
          </button>
        </header>
        {failed && (
          <div role="alert" className="wf-alert">
            {t(
              "Хранилище недоступно или изменено в другой вкладке. Изменения только в памяти. Сохраните копию перед выходом.",
              "Storage unavailable or changed in another tab. Edits are in memory. Back up before leaving.",
            )}
            <a
              download="workflow-backup.json"
              href={"data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(shelf))}
            >
              {t("Скачать черновики", "Download drafts")}
            </a>
          </div>
        )}
        <main id="workflow-main" tabIndex={-1}>
          {view === "home" || !flow || !g ? (
            <div className="wf-home">
              <section className="wf-intro">
                <div>
                  <div className="wf-eyebrow">
                    <i />
                    {t("Студия видео", "Video studio")}
                  </div>
                  <h1>{t("Что создадим?", "What will you create?")}</h1>
                  <p>
                    {feed.live && videoBinding ? t(
                      failed
                        ? "Черновики сейчас только в памяти. Сохранённые видеосхемы доступны в аккаунте."
                        : "Черновики хранятся в этом браузере. Сохранённые видеосхемы привязаны к аккаунту.",
                      failed
                        ? "Drafts are in memory only. Saved video workflows are available in your account."
                        : "Drafts stay in this browser. Saved video workflows belong to this account.",
                    ) : t(
                      "Выберите задачу или соберите процесс с нуля.",
                      "Choose a task or build a workflow from scratch.",
                    )}
                  </p>
                </div>
                <div className="stack-sm">
                  {feed.live && videoBinding && <>
                    <button className="hot" disabled={failed} onClick={()=>open(videoGraph(t),true)}>
                      {t("Видео по тексту · MOCK", "Text to video · MOCK")}
                    </button>
                    <a className="btn" href="?view=video">{t("Сохранённые видеосхемы", "Saved video workflows")}</a>
                  </>}
                  {feed.live && episodeBinding && <>
                    <button className="hot" disabled={failed} onClick={()=>open(localEpisode(t),true)}>
                      {t("Выпуск из темы","Episode from topic")}
                    </button>
                    <a className="btn" href="?view=episodes">{t("Мои выпуски","Saved episodes")}</a>
                  </>}
                  {feed.live && graphBinding && <button className="hot" disabled={failed} onClick={()=>open(dailyGraph(t),true)}>
                    {t("Граф Daily → Review","Daily → Review graph")}
                  </button>}
                  {feed.live && <>
                    <a className="btn" href="?view=muse">Muse Video 2 · MOCK</a>
                    <a className="btn" href="?view=muse&amp;server=1">{t("Мой сервер", "My server")} · MOCK</a>
                  </>}
                  {feed.live && <a className="btn" href="?view=exports">{t("Сохранённые экспорты Daily", "Saved Daily exports")}</a>}
                  {blank}
                </div>
              </section>
              <Templates start={start} t={t} />
              <div className="wf-lower">
                <section className="wf-projects">
                  <header>
                    <h2>{t("Мои процессы", "My workflows")}</h2>
                    <button onClick={() => archive(!archived)} aria-pressed={archived}>
                      <Archive />
                      {archived ? t("Активные", "Active") : t("Архив", "Archive")}
                    </button>
                  </header>
                  {!filtered.length ? (
                    <div className="wf-nothing">
                      <div>
                        <span>
                          <GitFork />
                        </span>
                        <span>
                          <Layers3 />
                        </span>
                        <span>
                          <Check />
                        </span>
                      </div>
                      <h3>
                        {archived
                          ? t("Архив пуст", "Archive is empty")
                          : t("Здесь появятся ваши процессы", "Your workflows will appear here")}
                      </h3>
                      <p>
                        {t(
                          "Черновики сохраняются в этом браузере для аккаунта ",
                          "Drafts stay in this browser for ",
                        )}
                        {a.name}.
                      </p>
                    </div>
                  ) : (
                    filtered.map((f) => (
                      <button
                        className="wf-row"
                        key={f.id}
                        onClick={() => (archived ? open({ ...f, archived: false }) : open(f))}
                      >
                        <span className="wf-icon">
                          <Workflow />
                        </span>
                        <span>
                          <strong>{f.name}</strong>
                          <small>
                            {f.graph.nodes.length} {t("узл.", "steps")} ·{" "}
                            {f.versions.length ? "v" + f.versions.length : t("Черновик", "Draft")}
                          </small>
                        </span>
                        {archived ? (
                          <>
                            <ArchiveRestore />
                            {t("Вернуть", "Restore")}
                          </>
                        ) : (
                          <ArrowRight />
                        )}
                      </button>
                    ))
                  )}
                </section>
                <Activity feed={feed} t={t} />
              </div>
              <footer>
                {t(
                  "Проверка схемы не запускает генерацию и публикацию.",
                  "Checking a workflow never starts generation or publishing.",
                )}
                <button onClick={() => show("tools")}>
                  {t("Все инструменты", "All tools")}
                  <ArrowUpRight />
                </button>
              </footer>
            </div>
          ) : (
            <>
              <div className="wf-toolbar">
                <div className="wf-project-name">
                  <button aria-label={t("На главную", "Home")} onClick={() => go("home")}>
                    <ArrowLeft />
                  </button>
                  <div>
                    <h1>{flow.name}</h1>
                    <small>
                      {failed ? t("Только в памяти", "Memory only") : t("Локальный черновик", "Local draft")}{" "}
                      · {a.name}
                    </small>
                  </div>
                  <button
                    aria-label={t("Действия процесса", "Workflow actions")}
                    onClick={() => show("menu")}
                  >
                    <Ellipsis />
                  </button>
                </div>
                <div className="wf-tabs">
                  <button aria-pressed={view === "board"} onClick={() => go("board")}>
                    {t("Редактор", "Editor")}
                  </button>
                  <button aria-pressed={view === "runs"} onClick={() => go("runs")}>
                    {t("Запуски", "Runs")}
                  </button>
                </div>
                {controls}
              </div>
              {view === "runs" ? (
                <History flow={flow} feed={feed} t={t} />
              ) : small ? (
                <Compact graph={g} t={t} add={add} select={choose} />
              ) : (
                <div className="wf-stage">
                  <Board
                    key={flow.id}
                    navigateTo={navigateTo}
                    attach={attach}
                    duplicate={duplicate}
                    undo={historyStack.current.past.length ? () => travel("past") : undefined}
                    redo={historyStack.current.future.length ? () => travel("future") : undefined}
                    previews={previews.current}
                    graph={g}
                    selected={item?.id ?? ""}
                    select={choose}
                    update={update}
                    connect={connect}
                    pro={pro}
                    add={add}
                    t={t}
                    library={picker}
                    setLibrary={library}
                    folded={fold}
                    setFolded={foldNodes}
                    group={() => {
                      groupFrom(g.nodes[0]!.id);
                      groupTo("");
                      show("group");
                    }}
                  />
                  {!!item && (
                    <aside key={item.id} className="wf-panel">
                      {inspector}
                    </aside>
                  )}
                </div>
              )}
            </>
          )}
        </main>
      </div>
      {panel && (
        <Modal key={panel} title={title[panel]} close={() => show(null)}>
          {dialog()}
        </Modal>
      )}
      {notice && (
        <div role="status" className="wf-toast">
          {notice}
        </div>
      )}
    </div>
  );
}
