import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Check, Eye, EyeOff, Film, LayoutGrid, List, Pause, Play, Search, Star, Trash2 } from "lucide-react";
import { recipes, recipeCard, sourceCard, type RecipeCard } from "./recipes";
import type { Message } from "./types";
import { folderRows, link, localFile, rearrange, restore, type Reel } from "./reels";
import "./reels.css";
import { FolderUpdate, SetDetail, usePromptSets, type StudioImport } from "./PromptSets";

interface Props {
  lang: "ru" | "en";
  slug: string;
  supplied: Reel[];
  initialId?: string;
  studio?: StudioImport;
  onUse?: (r: RecipeCard) => void;
  onBuild?: (r: RecipeCard) => void;
}
const names = {
  OWN_PRODUCT: ["Свой продукт", "Product"], SPONSORSHIP:["Реклама", "Sponsored"],
  AFFILIATE:["Партнёрский", "Affiliate"], PLATFORM_REVENUE:["Авторский", "Creator"],
} as const;

export function FormatBrowser({ lang, slug, supplied, studio, initialId = "", onUse, onBuild }: Props) {
  const t: Message = (ru, en) => lang === "ru" ? ru : en;
  const cards = [...recipes(t).map(r => recipeCard(r,t)), sourceCard(t)];
  const [rows,setRows] = useState<Reel[]>(() => [
    ...supplied, ...cards.filter(c => !supplied.some(r => r.recipe === c.id)).map(c => ({
      id: c.id, recipe:c.id, title: {ru:c.name,en:c.name}, category:{ru:names[c.category][0],en:names[c.category][1]},
      origin:"REFERENCE_ONLY" as const, ratio:"portrait" as const, seconds:c.resources.durationSeconds ?? 0,
    })),
  ]);
  const source=usePromptSets(studio);
  const [kind,pickKind]=useState("");
  const [q,query] = useState("");
  const [filter,choose] = useState(initialId.startsWith("set-")?"sets":"all");
  const [topic,chooseTopic] = useState("");
  const [compact,showList] = useState(false);
  const grid = useRef<HTMLDivElement>(null);
  const detail = useRef<HTMLElement>(null);
  const [pick,select] = useState(initialId);
  const faveKey="factory:sets:"+slug;
  const [favorites,star] = useState<string[]>(()=>{
    if(!studio)return [];
    try {const ids:unknown=JSON.parse(localStorage.getItem(faveKey)||"[]");
      if(Array.isArray(ids))return ids.filter((id:unknown):id is string=>typeof id==="string"&&id.startsWith("set-"));
    } catch { /* private browsing */ }
    return [];
  });
  useEffect(()=>{if(studio)try{localStorage.setItem(faveKey,JSON.stringify(favorites.filter(id=>id.startsWith("set-"))))}catch{/* optional */}},[favorites,faveKey,studio]);
  const [manager,manage] = useState(false);
  const [message,tell] = useState("");
  const [url,setUrl] = useState("");
  const [label,setLabel] = useState("");
  const [playing,play] = useState("");
  const player = useRef<HTMLVideoElement>(null);
  const owned = useRef(new Set<string>());
  const ru = lang === "ru";
  const recipe = (r: Reel) => cards.find(c => c.id === r.recipe);
  const title = (r: Reel) => recipe(r)?.name ?? r.title[lang];
  const category = (r: Reel) => {
    const c = recipe(r);
    return c ? names[c.category][ru ? 0 : 1] : r.category[lang];
  };
  const group = (r: Reel) => recipe(r)?.category ?? r.category.en;
  const allRows=filter==="sets" ? source.rows : filter==="star" ? [...source.rows,...rows] : rows;
  const meta=(r:Reel)=>r.id.startsWith("set-")?source.data?.items.find(s=>"set-"+s.id===r.id):undefined;
  const filtered = allRows.filter(r => (filter!=="sets"||!kind|| (kind==="check"?meta(r)?.link!=="consistent":meta(r)?.roles.includes(kind))) && (manager || !r.disabled) &&
    (filter === "all" || (filter === "star" ? favorites.includes(r.id) :
      filter === "plan" ? !!recipe(r) : filter === "own" ? r.id.startsWith("user-") : !recipe(r))) &&
    [title(r),category(r),r.author,r.id,meta(r)?.name,meta(r)?.tags].join(" ").toLowerCase().includes(q.trim().toLowerCase()));
  const topics = new Map(filtered.map(r => [group(r),category(r)] as const));
  const visible = filtered.filter(r => !topic || !topics.has(topic) || group(r) === topic);
  const active = visible.find(r => r.id === pick) ?? visible[0];
  const selectedSet=active&&meta(active);
  const card = active && recipe(active);
  const pos = active ? rows.indexOf(active) : -1;
  useEffect(() => {
    const list = grid.current;
    const selected = list?.querySelector("button[aria-pressed=true]");
    if (!selected || !list || list.scrollHeight <= list.clientHeight) return;
    const rect = selected.getBoundingClientRect(), box = list.getBoundingClientRect();
    if (rect.y < box.y || rect.bottom > box.bottom) list.scrollTop += rect.y - box.y - 6;
  }, [active?.id, compact]);
  const mounted = useRef(true);
  const localPack = useRef<Reel[]>([]);
  async function loadFolder(files: File[]) {
    const staged = new Set<string>();
    const createUrl = (file: File) => {
      const url = URL.createObjectURL(file);
      staged.add(url);
      return url;
    };
    try {
      const pack = await folderRows(files,cards.map(c => c.id),createUrl);
      if (!mounted.current || !pack.length) throw Error();
      const ids = new Set(pack.map(r => r.id));
      for (const r of localPack.current) release(r);
      localPack.current = pack;
      for (const url of staged) owned.current.add(url);
      setRows(old => [...pack,...old.filter(r => !ids.has(r.id) && (r.recipe || r.id.startsWith("user-")))]);
      play(""); select(""); choose("all"); chooseTopic(""); query(""); manage(false);
      tell(t("Локальная подборка открыта без разрешений на публикацию.","Private pack opened without publishing rights."));
    } catch {
      for (const url of staged) URL.revokeObjectURL(url);
      tell(t("Проверьте Collection.json, MP4 и WebP.", "Check Collection.json, MP4 and WebP."));
    }
  }
  const current = playing && playing === active?.id && active.preview ? active : undefined;
  useEffect(() => {
    mounted.current = true;
    const urls = owned.current;
    return () => { mounted.current = false; for (const u of urls) URL.revokeObjectURL(u); };
  }, []);
  useEffect(() => {
    const v = player.current;
    if (!v) return;
    const watch = new IntersectionObserver(entries => {
      if (!entries[0]?.isIntersecting) play("");
    });
    const pause = () => { if (document.hidden) play(""); };
    watch.observe(v);
    document.addEventListener("visibilitychange",pause);
    return () => { v.pause(); watch.disconnect(); document.removeEventListener("visibilitychange",pause); };
  }, [current]);
  function release(r: Reel) {
    for (const u of [r.preview,r.poster]) if (u && owned.current.delete(u)) URL.revokeObjectURL(u);
  }
  function change(action: "remove" | "disable" | "up" | "down") {
    if (!active) return;
    play("");
    select(active.id);
    if (action === "remove") {
      release(active);
      setRows(rows.filter(r => r !== active));
    } else if (action === "disable") setRows(rows.map(r => r !== active ? r : {...r,disabled:!r.disabled}));
    else setRows(rearrange(rows,pos,action === "up" ? -1 : 1));
  }
  function add(file?: File, replace?: Reel) {
    if (!replace && rows.length >= 200) return tell(t("Не более 200 записей.", "Limit of 200 items."));
    if (file && !localFile(file)) return tell(t("Выберите MP4 или WebM до 100 МБ.", "Use an MP4 or WebM up to 100 MB."));
    const source = file ? undefined : link(url);
    if (!file && !source) return tell(t("Укажите ссылку HTTPS без данных входа.", "Use HTTPS without credentials."));
    const name = (label.trim() || file?.name || source!).slice(0,120);
    const preview = file && URL.createObjectURL(file);
    if (preview) owned.current.add(preview);
    const row: Reel = {
      id:replace?.id ?? "user-" + crypto.randomUUID(), title:{ru:name,en:name}, category:{ru:"Мои материалы",en:"My references"},
      ratio:"portrait", origin:"REFERENCE_ONLY", source, preview, seconds:0, publicDisplay:false,
    };
    if (replace) release(replace);
    setRows(replace ? rows.map(r => r === replace ? row : r) : [row,...rows]);
    play(""); select(row.id); query(""); choose("all"); chooseTopic(""); tell(""); setUrl(""); setLabel("");
  }
  function save() {
    const out = {version:1, account:slug, favorites:favorites.filter(id=>!id.startsWith("set-")), rows:rows.map(({id,title,source,disabled}) => ({id,title,source,disabled}))};
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(out,null,2)],{type:"application/json"}));
    a.download = "kadrdeck-" + slug + "-collection.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href),1000);
  }
  async function load(file: File) {
    try {
      if (file.size > 200000) throw Error();
      const saved = JSON.parse(await file.text());
      if (saved.account !== slug || saved.version !== 1 || !Array.isArray(saved.favorites)) throw Error();
      const next = restore(saved.rows, [...supplied,...localPack.current, ...rows.filter(r => r.recipe)]);
      rows.filter(r => r.id.startsWith("user-")).forEach(release);
      setRows(next); star([...favorites.filter(id=>id.startsWith("set-")),...next.filter(r => saved.favorites.includes(r.id)).map(r => r.id)]);
      query(""); choose("all"); chooseTopic(""); select(""); play(""); tell(t("Список открыт. Локальные файлы выберите заново.","List opened. Reattach local files."));
    } catch { tell(t("Проверьте файл и аккаунт. Список сохранён.", "Check file and account. Current list retained.")); }
  }
  return <section className="kd-reels" aria-label={t("Видеоформаты","Video formats")}>
    <header><div><small>{slug} &nbsp; / &nbsp; {t("Подборка редакции","Editorial picks")}</small>
      <h2>{t("Видеоформаты","Video formats")}</h2></div>
      <button type="button" aria-expanded={manager} onClick={() => {play(""); manage(!manager);}}>{manager ? t("Готово","Done") : t("Моя коллекция","My collection")}</button>
    </header>
    {studio && <FolderUpdate state={source} t={t}/>}
    {manager && <div className="kr-manager">
      <p>{t("Только локальный просмотр. Соблюдайте права. Ссылки не загружаются. В JSON сохраняется список без видео и разрешений.",
        "Local preview only. Check rights. Links are never fetched. JSON saves the list without files or permissions.")}</p>
      <label>{t("Название","Name")}<input value={label} maxLength={100} onChange={e => setLabel(e.target.value)}/></label>
      <label>{t("Источник","Source")}<input type="url" placeholder="https://" value={url} onChange={e => setUrl(e.target.value)}/></label>
      <button type="button" onClick={() => add()}>{t("Добавить ссылку","Add link")}</button>
      <label>{t("Добавить видео","Add video")}<input type="file" accept="video/mp4,video/webm" onChange={e => {
        if (e.target.files?.[0]) add(e.target.files[0]); e.target.value="";
      }}/></label>
      {supplied.length === 0 && <label>{t("Открыть папку примеров","Open example folder")}
        <input type="file" multiple ref={node=>{node?.setAttribute("webkitdirectory","");}} onChange={event=>{
          if(event.target.files?.length) void loadFolder(Array.from(event.target.files));
          event.target.value="";
        }}/>
      </label>}
      <button type="button" onClick={save}>{t("Сохранить список","Save list")}</button>
      <label>{t("Открыть список","Load list")}<input type="file" accept=".json" onChange={e => {
        if (e.target.files?.[0]) void load(e.target.files[0]); e.target.value="";
      }}/></label></div>}
    <div role="status">{message}</div>
    <div className="kr-filters"><label><Search/><input type="search" aria-label={t("Найти формат","Find format")}
      placeholder={t("Название или категория","Name or category")} value={q} onChange={e => {play(""); query(e.target.value);chooseTopic("");}}/></label>
      {Object.entries({...(source.rows.length?{sets:t("Наборы","Prompt sets")}:{ }),all:source.rows.length?t("Форматы","Formats"):t("Все","All"),plan:t("Сценарии","Scripts"),inspiration:t("Вдохновение","Inspiration"),
        star:t("Избранное","Favorites"),own:t("Мои","Mine")}).map(([id,name]) =>
        <button key={id} type="button" aria-pressed={filter === id} onClick={() => {play("");choose(id);chooseTopic("");}}>{name}</button>)}
    </div>
    <div className="kr-toolbar">
      {filter==="sets"&&<select aria-label={t("Тип","Type")} value={kind} onChange={e=>{pickKind(e.target.value);play("");chooseTopic("")}}>
        {Object.entries({"":t("Все типы","All types"),prompt:t("Промпты","Prompts"),design:t("Дизайн","Design"),video:t("Видео","Video"),image:t("Изображения","Images"),settings:t("Параметры","Settings"),source:t("Источники","Sources"),check:t("Уточнить","Review links")}).map(([k,v])=><option key={k} value={k}>{v}</option>)}
      </select>}
      <select aria-label={t("Категория","Category")} value={topics.has(topic) ? topic : ""}
        onChange={e => {play("");chooseTopic(e.target.value);}}>
        <option value="">{t("Все категории","All categories")}</option>
        {Array.from(topics, ([id,value]) => <option key={id} value={id}>{value}</option>)}
      </select>
      <small aria-live="polite">{t("Найдено","Results")} · {visible.length}</small>
      <button type="button" aria-label={t("Сетка","Grid")} aria-pressed={!compact} onClick={() => showList(false)}><LayoutGrid/></button>
      <button type="button" aria-label={t("Список","List")} aria-pressed={compact} onClick={() => showList(true)}><List/></button>
    </div>
    <div className="kr-layout">
      <div ref={grid} className={"kr-cards" + (compact ? " kr-list" : "")}>
        {visible.map(r => <button key={r.id} type="button" aria-pressed={active === r} data-id={r.id} data-shape={r.ratio}
          onClick={() => {
            select(r.id);play("");tell("");
            if (grid.current && grid.current.parentElement!.clientWidth <= 670) {
              requestAnimationFrame(() => detail.current?.scrollIntoView({block:"nearest",behavior:"instant"}));
            }
          }}>
          <span className="kr-poster">{r.poster ? <img alt="" src={r.poster} loading="lazy"/> :
            <span><Film/>{r.recipe === "source.excerpt" ? "Review" : t("Без постера","No poster")}</span>}
            <i>{r.disabled ? t("Скрыто","Hidden") : r.seconds ? (meta(r)?Number(r.seconds.toFixed(1)):Math.ceil(r.seconds))+(ru ? " с" : " s") : "—"}</i>
            {favorites.includes(r.id) && <Star/>}</span>
          <strong>{title(r)}</strong><small>{category(r)}</small>
        </button>)}
        {!active && <p>{t("Нет совпадений. Смените фильтр или запрос.","No matches. Change the filter or search.")}</p>}
      </div>
      {active && <aside ref={detail} key={active.id} onPlayCapture={event=>{
        for(const v of event.currentTarget.querySelectorAll("video")) if(v!==event.target)v.pause();
      }}>
        <div className="kr-view">
          {current ? <video key={current.preview} ref={player} src={current.preview} controls autoPlay muted playsInline
            aria-label={title(active)} poster={current.poster} preload="none"
            onError={() => {play("");tell(t("Не удалось открыть файл.","Cannot play this file."));}}/> :
            active.poster ? <img src={active.poster} alt=""/> : <Film/>}
          {active.preview && <button type="button" onClick={() => play(current ? "" : active.id)}
            aria-label={current ? t("Остановить","Stop") : t("Смотреть пример","Play example")}>{current ? <Pause/> : <Play/>}</button>}
        </div>
        <div className="kr-info">
          <small>{card ? t("Редактируемый план","Editable plan") : t("Вдохновение","Inspiration")} · {active.origin === "REFERENCE_ONLY" ?
            t("Справочно","Reference only") : active.origin === "LICENSED_DEMO" ? t("По лицензии","Licensed demo") : t("KadrDeck · локально","KadrDeck · local")}</small>
          <h3>{title(active)}</h3>
          {selectedSet && studio ? <SetDetail key={selectedSet.id+":"+selectedSet.version} row={selectedSet} lang={lang} studio={studio} stop={()=>play("")} reload={source.reload}/> : card ? <>
            <p>{card.inputs} {card.capability}</p>
            <p>{t("Меняются","Editable")} · {card.open.section === "review" ? t("границы и текст","trim and text") :
              t("предмет, кадры, голос, текст и стиль","subject, shots, voice, text and style")}</p>
            <p>{card.resources.ratio} · {card.resources.localEngine} · {t("Стоимость неизвестна","Cost unknown")}</p>
            <details><summary>{t("Шаги и права","Steps and rights")}</summary><p>{card.process} {card.rights}</p></details>
            {onUse && !active.disabled && <button className="kr-use" type="button" onClick={() => onUse(card)}>
              <Check/>{card.open.section === "review" ? t("Выбрать клип в Review","Choose in Review") : t("Использовать шаблон","Use template")}</button>}
            {onBuild && <button type="button" onClick={() => onBuild(card)}>{t("Открыть в конструкторе","Open in builder")}</button>}
          </> : <>
            {active.note && <p className="kr-note">{active.note[lang]}</p>}
            {(active.author || active.evidence) && <p>{active.author} {active.evidence}</p>}
            <p>{t("Анализ, перенос параметров и запуск не подключены.","Analysis, parameter transfer and execution are unavailable.")}</p>
            {active.source && <details><summary>{t("Ссылка на источник","Source link")}</summary><code>{active.source}</code></details>}
          </>}
          <button type="button" aria-pressed={favorites.includes(active.id)} onClick={() => star(favorites.includes(active.id) ?
            favorites.filter(k => k !== active.id) : [...favorites,active.id])}><Star/>{favorites.includes(active.id) ? t("В избранном","Saved") : t("В избранное","Favorite")}</button>
          {manager && !selectedSet && <div className="kr-actions">
            <button type="button" aria-label={t("Выше","Move up")} disabled={pos===0} onClick={() => change("up")}><ArrowUp/></button>
            <button type="button" aria-label={t("Ниже","Move down")} disabled={pos===rows.length-1} onClick={() => change("down")}><ArrowDown/></button>
            <button type="button" aria-label={active.disabled ? t("Показать","Enable") : t("Скрыть","Disable")} onClick={() => change("disable")}>{active.disabled ? <Eye/> : <EyeOff/>}</button>
            {active.id.startsWith("user-") && <>
              <button type="button" aria-label={t("Убрать из списка","Remove from list")} onClick={() => change("remove")}><Trash2/></button>
              <label>{t("Заменить файл","Replace file")}<input type="file" accept="video/mp4,video/webm" onChange={e=>{
                if(e.target.files?.[0]) add(e.target.files[0],active);e.target.value="";
              }}/></label>
            </>}
          </div>}
        </div>
      </aside>}
    </div>
  </section>;
}
