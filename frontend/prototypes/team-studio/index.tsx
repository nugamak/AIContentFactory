import { Replay } from "./Navigator";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "../../src/styles/tokens.css";
import "../../src/styles/base.css";
import { get, live, offline, useFeed, type Profile } from "./data";
import {
  add,
  template,
  visible,
  safeCopy,
  shelfKey,
  readShelf,
  gaps,
  type Shelf,
  type Text,
  type Id,
  type Draft,
} from "./graph";
import { Ctx, type Studio, type Layer } from "./context";
import { WorkflowStudio } from "../../src/workflow/WorkflowStudio";
import { create as createClassic, insert, keyFor, readShelf as readClassic } from "../../src/workflow/graph";
import { Shell } from "./Shell";
import { Panels } from "./Panels";
import "./studio.css";
import "./copilot.css";
import { ComposerScope } from "./Composer";
import "./composer.css";
import { preview, versioned, type Proposal } from "./assistant";

const opts = new URLSearchParams(location.search);
function read(k: string) {
  try {
    return localStorage.getItem(k);
  } catch {
    return null;
  }
}
function save(k: string, v: string) {
  try {
    localStorage.setItem(k, v);
    return true;
  } catch {
    return false;
  }
}
function App() {
  const [accounts, list] = useState<Profile[] | null>(live ? null : offline),
    [target, switchTo] = useState(() => {
      const account = opts.get("account");
      return !live && offline.some(a => a.slug === account) ? account! : read("lab.account") ?? "gaming";
    });
  const [en, lang] = useState(() => (opts.get("lang") ?? read("lab.language")) === "en");
  const t: Text = (ru, enText) => (en ? enText : ru);
  const [variant, setV] = useState<"A" | "B">(() =>
    (opts.get("bar") ?? read("lab.bar")) === "B" ? "B" : "A",
  );
  const [pro, setP] = useState(() => (opts.get("view") ?? read("lab.mode")) === "pro");
  useEffect(() => {
    if (!live) return;
    const ctl = new AbortController();
    void get<Profile[]>("accounts", ctl.signal).then((data) => {
      if (!ctl.signal.aborted) list(data ?? []);
    });
    return () => ctl.abort();
  }, []);
  if (!accounts)
    return <p className="loading">{t("Читаем аккаунты Factory…", "Loading Factory accounts…")}</p>;
  const a = accounts.find((a) => a.slug === target) ?? accounts[0];
  if (!a)
    return (
      <main className="loading">
        <h1>{t("Аккаунты недоступны", "Accounts unavailable")}</h1>
        <button onClick={() => location.reload()}>{t("Обновить", "Retry")}</button>
      </main>
    );
  return (
    <Session
      key={a.id}
      base={{
        accounts,
        a,
        t,
        en,
        pro,
        variant,
        online: live,
        switchTo: (slug) => {
          save("lab.account", slug);
          switchTo(slug);
        },
        setVariant: (v) => {
          save("lab.bar", v);
          setV(v);
        },
        setMode: (v) => {
          save("lab.mode", v ? "pro" : "simple");
          setP(v);
        },
        toggleLang: () => {
          save("lab.language", en ? "ru" : "en");
          lang(!en);
        },
      }}
    />
  );
}
function Session({
  base,
}: {
  base: Pick<
    Studio,
    | "a"
    | "accounts"
    | "t"
    | "en"
    | "pro"
    | "variant"
    | "online"
    | "switchTo"
    | "setMode"
    | "setVariant"
    | "toggleLang"
  >;
}) {
  const { a, t, variant } = base;
  const { data: f, reload } = useFeed(a);
  const key = shelfKey(a.id);
  const [initial] = useState(() => {
    try {
      const raw = localStorage.getItem(key);
      return { raw, s: readShelf(raw, t), failed: false };
    } catch {
      return { raw: null, s: readShelf(null, t), failed: true };
    }
  });
  const expected = useRef(initial.raw);
  const [s, set] = useState<Shelf>(initial.s),
    [failed, fail] = useState(initial.failed);
  const [suggestion, suggest] = useState<"shorts" | "product" | null>(() => {
    const next = opts.get("suggest");
    return !live && (next === "product" || next === "shorts") ? next : null;
  });
  const [legacy, openLegacy] = useState(false);
  const [landing, home] = useState(() => opts.get("view") === "home" || (!initial.raw && !opts.has("view")));
  const [modal, show] = useState<Layer | null>(null),
    [node, choose] = useState<Id>("research"),
    [seed, prompt] = useState("");
  const board = (atHome = false) => {
    home(atHome);
    show(null);
    requestAnimationFrame(() =>
      document.querySelector<HTMLElement>("#content")?.focus({ preventScroll: true }),
    );
  };
  const [files, retain] = useState<Record<string, string>>({});
  const revision = useRef(0);
  const [message, announce] = useState("");
  const flow = s.items.find((x) => x.draft.uid === s.current)!;
  const d = flow.draft;
  useEffect(() => {
    revision.current++;
    return () => {
      revision.current++;
    };
  }, [d]);
  async function attachMedia(slot: number, file?: File) {
    const keep = d.screens?.filter((x) => x.slot !== slot) ?? [];
    if (!file) {
      update({ screens: keep });
      return;
    }
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 8 * 1024 * 1024)
      throw Error(t("Нужен PNG, JPEG или WebP до 8 МБ", "Expected PNG, JPEG or WebP up to 8 MB"));
    const at = revision.current;
    const buf = await file.arrayBuffer();
    const bitmap = await createImageBitmap(file);
    bitmap.close();
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", buf)), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join("");
    if (revision.current !== at) throw Error(t("Черновик изменился", "Draft changed"));
    const url = URL.createObjectURL(file);
    retain((old) => ({ ...old, [digest]: url }));
    update({ screens: [...keep, { slot, digest, name: file.name.slice(0, 200) }] });
  }
  const urls = useRef(new Set<string>());
  useEffect(() => {
    for (const url of Object.values(files)) urls.current.add(url);
  }, [files]);
  useEffect(
    () => () => {
      for (const url of urls.current) URL.revokeObjectURL(url);
    },
    [],
  );
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => announce(""), 3000);
    return () => clearTimeout(timer);
  }, [message]);
  useEffect(() => {
    function guard(e: BeforeUnloadEvent) {
      if (failed) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    function changed(e: StorageEvent) {
      if (!e.key || e.key === key) fail(true);
    }
    function keys(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        show("search");
      }
    }
    window.addEventListener("storage", changed);
    window.addEventListener("beforeunload", guard);
    window.addEventListener("keydown", keys);
    return () => {
      window.removeEventListener("storage", changed);
      window.removeEventListener("beforeunload", guard);
      window.removeEventListener("keydown", keys);
    };
  }, [key, failed]);
  function store(next: Shelf, requireSave = false) {
    const raw = JSON.stringify(next);
    const ok = !failed && expected.current === read(key) && save(key, raw);
    if (ok) expected.current = raw;
    else fail(true);
    if (ok || (!requireSave && next.current === s.current)) set(next);
    return ok;
  }
  function write(x: typeof flow, requireSave = false) {
    return store({ ...s, items: s.items.map((v) => (v.draft.uid === s.current ? x : v)) }, requireSave);
  }
  function update(delta: Partial<Draft>) {
    write({ ...flow, draft: { ...d, ...delta, stamp: Math.max(Date.now(), d.stamp + 1) } });
  }
  function checkpoint(kind: "save" | "check", restore?: Draft) {
    const next = {
      draft: restore ? { ...structuredClone(restore), archived: false, stamp: Date.now() } : d,
      versions: [
        ...flow.versions,
        { draft: structuredClone(d), time: Date.now(), kind, issues: kind === "check" ? gaps(d) : [] },
      ],
    };
    if (write(next)) {
      show(kind === "check" ? "start" : null);
      if (kind === "save")
        announce(
          restore ? t("Версия восстановлена", "Version restored") : t("Версия сохранена", "Version saved"),
        );
    }
  }
  function copy(dest: Profile, language?: "ru" | "en") {
    if (failed || !base.accounts.find((x) => x.id === dest.id) || dest.id === a.id) return;
    try {
      const k = shelfKey(dest.id),
        raw = localStorage.getItem(k);
      const existing = raw === null ? { current: "", items: [] } : readShelf(raw, t);
      const clean = safeCopy(d, t);
      if (language) clean.draft.language = language;
      const data = JSON.stringify(add(existing, clean));
      if (raw !== localStorage.getItem(k) || !save(k, data)) throw Error();
      base.switchTo(dest.slug);
      return true;
    } catch {
      announce(t("Копия не создана. Проверьте хранилище.", "Copy failed. Check local storage."));
    }
  }
  function start(recipe: import("./graph").Recipe) {
    if (failed) return;
    const newDoc = template(recipe, t);
    const shelf = expected.current === null ? { current: "", items: [] } : s;
    if (store(add(shelf, newDoc))) {
      choose(visible(newDoc.draft)[0]!);
      base.setMode(false);
      board();
    }
  }
  function apply(p: Proposal) {
    if (failed || expected.current !== read(key))
      throw Error(t("Черновик изменился в другом окне.", "Draft changed in another window."));
    const { next, target } = preview(p, flow, a, base.accounts, t);
    if (target) {
      if (!copy(target, p.change.language)) throw Error(t("Копия не создана.", "Copy failed."));
      return;
    }
    if ((landing || p.change.direction) && p.change.recipe) {
      const source = template(p.change.recipe, t);
      const added = versioned(source, { ...next, uid: source.draft.uid });
      if (store(add(expected.current === null ? { current: "", items: [] } : s, added), true)) {
        choose(visible(next)[0]!);
        base.setMode(false);
        board();
        announce(
          t(
            "Создан отдельный черновик. Версии доступны в меню процесса.",
            "New draft created. See versions in the workflow menu.",
          ),
        );
      } else throw Error(t("Не удалось сохранить черновик.", "Could not save draft."));
      return;
    }
    if (write(versioned(flow, next), true)) {
      choose(visible(next)[0]!);
      board();
      announce(
        t(
          "Сохранена версия. Отмена доступна в меню процесса.",
          "Saved a version. Undo via the workflow menu.",
        ),
      );
    } else throw Error(t("Не удалось сохранить версию.", "Could not save version."));
  }
  function openExisting(k: "story" | "cut" | "blank" | "saved") {
    if (failed) return;
    try {
      if (k !== "saved") {
        const old = readClassic(a.id);
        if (!save(keyFor(a.id), JSON.stringify(insert(old, createClassic(k, t))))) throw Error();
      }
      if (location.protocol === "file:") location.replace(k === "saved" ? "#home" : "#board");
      else {
        const url = new URL(location.href);
        url.searchParams.set("view", k === "saved" ? "home" : "board");
        history.replaceState(null, "", url);
      }
      show(null);
      openLegacy(true);
    } catch {
      announce(
        t(
          "Процесс недоступен. Проверьте локальное хранилище.",
          "Unable to open workflow. Check local storage.",
        ),
      );
    }
  }
  if (legacy)
    return (
      <div className="classicStudio">
        <button
          className="returnTeam"
          onClick={() => {
            openLegacy(false);
            show("home");
          }}
        >
          ← {t("К шаблонам Factory", "Back to Factory templates")}
        </button>
        <WorkflowStudio
          key={a.id}
          feed={{
            account: a,
            accounts: base.accounts,
            live: live,
            counts: f.activity,
            providers: f.providers,
            runs: f.runs,
            hub: f.hub,
            session: f.session,
            jobs: f.jobs,
          }}
          initialLanguage={base.en ? "en" : "ru"}
          switchTo={base.switchTo}
        />
      </div>
    );
  const api: Studio = {
    ...base,
    landing,
    board,
    start,
    seed,
    apply,
    files,
    attachMedia,
    ask: (q) => {
      prompt(q ?? "");
      show("ai");
    },
    openExisting,
    test: (id) => {
      choose(id);
      show("test");
    },
    flow,
    s,
    f,
    node: visible(d).includes(node) ? node : visible(d)[0]!,
    failed,
    modal,
    show,
    update,
    store,
    copy,
    reload,
    announce,
    checkpoint,
    edit: (n) => {
      choose(n);
      show("node");
    },
  };
  return (
    <Ctx.Provider value={api}>
      <ComposerScope key={d.uid}>
        <div className={"lab bar" + variant} lang={base.en ? "en" : "ru"}>
          <Shell />
          {suggestion && !modal && <aside className="toast" aria-label="KadrDeck">
            <p>{a.slug} · {suggestion === "product" ? t("Демо продукта","Product demo") : "Shorts"}</p>
            <p>{t("Отдельный черновик без чужих файлов или прав.","A new draft without shared files or rights.")}</p>
            <button type="button" onClick={() => { start(suggestion); suggest(null); }}>{t("Создать черновик","Create draft")}</button>
            <button type="button" onClick={() => suggest(null)}>{t("Отмена","Cancel")}</button>
          </aside>}
          {modal && <Panels key={modal} />}
          <div role="status" className={message ? "toast" : "sr"}>
            {message}
          </div>
        </div>
      </ComposerScope>
    </Ctx.Provider>
  );
}
createRoot(document.getElementById("root")!).render(opts.has("replay") ? <Replay params={opts}/> : <App />);
