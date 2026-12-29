import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { LayoutGrid, List, Star } from "lucide-react";
import { exportFile, type Card, type Language, type Message } from "./types";

const detailLabels:Record<string,string>={category:"Категория",direction:"Направление",duration:"Длительность",easing:"Ход движения",end_pose:"Финал",framing:"Композиция",lens_mm:"Объектив, мм",pace:"Темп",start_pose:"Начало",support:"Поддержка",target:"Объект",mode:"Режим",operation:"Операция",scope:"Область применения",contrast:"Контраст",shadows:"Тени",temperature:"Температура",lighting:"Освещение",motion:"Движение",palette:"Палитра",texture:"Фактура",type:"Тип",cameras:"Камеры",recipe:"Рецепт",style:"Стиль",input_schema:"Контракт ввода",requires:"Реквизиты сцены",output:"Результат",compatibility:"Совместимость"};

const labels: Record<string, [string, string]> = {
  "Pan/Tilt": ["Панорама и наклон", "Pan and tilt"], "Dolly/Track": ["Движение камеры", "Dolly and track"],
  "Drone/Crane": ["Дрон и кран", "Drone and crane"], "Human Camera": ["С рук", "Handheld"],
  "Physical Moves": ["Перемещения", "Physical moves"], Specials: ["Особые приёмы", "Specials"],
  "Zoom/Lens": ["Зум и оптика", "Zoom and lens"], "close-up": ["Крупный план", "Close-up"],
  "macro insert": ["Макродеталь", "Macro insert"], "medium close-up": ["Средне-крупный план", "Medium close-up"],
  "medium shot": ["Средний план", "Medium shot"], "medium wide": ["Средне-общий план", "Medium wide"],
  overhead: ["Сверху", "Overhead"], wide: ["Общий план", "Wide"],
  animation: ["Анимация", "Animation"], direction: ["Постановка", "Direction"],
  documentary: ["Документальный", "Documentary"], explainer: ["Объяснение", "Explainer"],
  lifestyle: ["Лайфстайл", "Lifestyle"], pixel_art: ["Пиксельная графика", "Pixel art"],
  portrait: ["Портрет", "Portrait"], product: ["Предметная съёмка", "Product"], tech: ["Технологии", "Tech"],
  analysis: ["Анализ", "Analysis"], direct: ["Постановка", "Direct"], image: ["Изображение", "Image"],
  plan: ["План", "Plan"], still: ["Статичный кадр", "Still"], storyboard: ["Раскадровка", "Storyboard"],
  video: ["Видео", "Video"], video_edit: ["Монтаж", "Video editing"],
  "factory-original": ["Авторские", "Factory originals"], v1: ["Подборка v1", "Collection v1"],
};

const group = (card: Card) => String(card.details.category ?? card.details.mode ?? card.provenance);
const categoryName = (id: string, lang: Language) => labels[id]?.[lang === "ru" ? 0 : 1] ?? id;
const pin = (card: Card) => card.id + "@" + card.version;
const details = (card: Card) => Object.entries(card.details).filter(([k]) => !["slots","exclusions"].includes(k));
const fieldName = (k: string, lang: Language) => lang === "ru" ? (detailLabels[k] ?? k) : k.replaceAll("_"," ");

function matches(card: Card, tokens: string[]) {
  const cat = group(card);
  const fields = [card.name.ru, card.name.en, card.text.ru, card.text.en, card.id, cat,
    categoryName(cat, "ru"), categoryName(cat, "en"),
    ...details(card).map(([,v]) => v)];
  const text = fields.join(" ").toLowerCase();
  return tokens.every(word => text.includes(word));
}

function loadStars(key: string | null, cards: Card[]) {
  if (key) try {
    const saved: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (Array.isArray(saved)) {
      const known = new Set(cards.map(pin));
      return new Set<string>(saved.filter((id): id is string => typeof id === "string" && known.has(id)));
    }
  } catch { /* Local storage is optional. */ }
  return new Set<string>();
}

interface Props {
  lang: Language;
  t: Message;
  busy: boolean;
  shotNumber: number;
  accountId?: string;
  cards: Card[];
  tab: string;
  onApply: (card: Card) => void;
}

const initial = {search: "", category: "", selected: "", favorites: false};

export function CreativeCatalog({lang, t, busy, accountId, cards, tab, shotNumber, onApply}: Props) {
  const storage = accountId ? "factory:creative:cards:" + accountId : null;
  const [stars, setStars] = useState(() => loadStars(storage, cards));
  const [sessionOnly, setSessionOnly] = useState(false);
  const [filters, setFilters] = useState<Record<string, typeof initial>>({});
  const current = filters[tab] ?? initial;
  const update = (patch: Partial<typeof initial>) =>
    setFilters(prev => ({...prev, [tab]: {...(prev[tab] ?? initial), ...patch}}));
  const [compact, setCompact] = useState(false);
  const find = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const starFilter = useRef<HTMLButtonElement>(null);
  const rows = cards.filter(c => c.kind === tab);
  const categories = [...new Set(rows.map(group))];
  const tokens = current.search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const visible = rows.filter(c => (!current.category || group(c) === current.category) &&
    (!current.favorites || stars.has(pin(c))) && (!tokens.length || matches(c, tokens)));
  const card = visible.find(c => pin(c) === current.selected) ?? visible[0];

  useEffect(() => {
    const box = list.current;
    const node = box?.querySelector("button[aria-pressed=true]");
    if (!box || !node) return;
    // Keep the selected row in view inside the list, without scrolling the whole page.
    const reveal = () => {
      const view = box.getBoundingClientRect(), selected = node.getBoundingClientRect();
      if (selected.top < view.top || selected.bottom > view.bottom) box.scrollTop += selected.top - view.top - 5;
    };
    const observer = new ResizeObserver(reveal);
    observer.observe(box);
    return () => observer.disconnect();
  }, [card, compact, current.search, current.category, current.favorites, lang]);

  function toggle(row: Card) {
    const next = new Set(stars);
    const id = pin(row);
    if (!next.delete(id)) next.add(id);
    else if (current.favorites) starFilter.current?.focus();
    setStars(next);
    try {
      if (storage) localStorage.setItem(storage, JSON.stringify([...next]));
      setSessionOnly(!storage);
    } catch { setSessionOnly(true); }
  }

  function move(e: KeyboardEvent<HTMLButtonElement>, i: number) {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !list.current) return;
    if (!["Home", "End", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    const columns = getComputedStyle(list.current).gridTemplateColumns.split(" ").length;
    const target: Record<string, number> = {Home: 0, End: visible.length - 1, ArrowLeft: i - 1,
      ArrowRight: i + 1, ArrowUp: i - columns, ArrowDown: i + columns};
    const next = target[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const item = visible[next];
    if (item) {
      update({selected: pin(item)});
      list.current.querySelectorAll("button")[next]?.focus();
    }
  }

  if (!rows.length) return null;
  return <section className="creative-catalog" aria-label={t("Каталог карточек","Card catalog")}>
    <div>
      <div className="creative-filters">
        <label>{t("Поиск карточек","Find cards")}
          <input ref={find} type="search" value={current.search} placeholder={t("Название или параметр","Name or setting")}
            onChange={e => update({search: e.target.value})}/>
        </label>
        <label>{t("Категория","Category")}
          <select value={current.category} onChange={e => update({category: e.target.value})}>
            <option value="">{t("Все","All")}</option>
            {categories.map(c => <option key={c} value={c}>{categoryName(c,lang)}</option>)}
          </select>
        </label>
      </div>
      <div className="catalog-tools">
        <button ref={starFilter} type="button" aria-pressed={current.favorites}
          aria-label={t("Только избранные","Favorites only")} onClick={() => update({favorites: !current.favorites})}>
          <Star aria-hidden size={16}/>{t("Избранное","Favorites")}
        </button>
        <span aria-live="polite">{t("Найдено","Results")} · {visible.length}</span>
        <button type="button" aria-label={t("Сетка","Grid")} aria-pressed={!compact} onClick={() => setCompact(false)}><LayoutGrid aria-hidden size={17}/></button>
        <button type="button" aria-label={t("Список","List")} aria-pressed={compact} onClick={() => setCompact(true)}><List aria-hidden size={17}/></button>
      </div>
      <ul ref={list} aria-label={t("Каталог","Catalog")} className={compact ? "catalog-list" : "catalog-grid"}>
        {visible.map((row,i) => <li key={pin(row)}>
          <button type="button" aria-pressed={row === card} tabIndex={row === card ? 0 : -1}
            onKeyDown={e => move(e,i)} onClick={() => update({selected: pin(row)})}>
            <strong>{row.name[lang]}</strong>
            <small>{categoryName(group(row),lang)}
              {typeof row.details.lens_mm === "number" && " · " + row.details.lens_mm + t(" мм"," mm")}
              {stars.has(pin(row)) && <Star size={14} fill="currentColor" aria-label={t("В избранном","Saved")}/>}
            </small>
          </button>
        </li>)}
      </ul>
      {!card && <>
        <p role="status">{t("По вашему запросу нет карточек.","No cards match your search.")}</p>
        <button type="button" onClick={() => {update(initial); find.current?.focus();}}>{t("Сбросить фильтры","Reset filters")}</button>
      </>}
      {sessionOnly && <p role="status">{t("Избранное доступно до закрытия страницы.","Favorites are only available on this page.")}</p>}
    </div>

    {card && <article>
      <div className="catalog-heading">
        <h2 aria-live="polite">{card.name[lang]}</h2>
        <button type="button" aria-pressed={stars.has(pin(card))} aria-label={t("В избранное","Add to favorites")}
          title={stars.has(pin(card)) ? t("Убрать из избранного","Remove from favorites") : t("В избранное","Add to favorites")}
          onClick={() => toggle(card)}>
          <Star aria-hidden size={18} fill={stars.has(pin(card)) ? "currentColor" : "none"}/>
        </button>
      </div>
      <p>{card.text[lang]}</p>
      <p className="catalog-note">{t("Текстовое превью. Видеопример отсутствует.","Text preview. No rendered sample.")}</p>
      <div className="catalog-actions">
        <button type="button" disabled={busy} className="creative-primary" onClick={() => onApply(card)}>
          {card.kind === "workflow" ? t("Применить три сцены","Apply three scenes") : t("Применить к кадру","Apply to shot")}
        </button>
        <button type="button" onClick={() => exportFile(card.id+".json",card)}>{t("Экспорт карточки","Export card")}</button>
      </div>
      <p className="catalog-note">{card.kind === "workflow"
        ? t("Три сцены заменят текущие кадры черновика.","Three scenes will replace the current draft shots.")
        : t(`Черновик · кадр ${shotNumber}`,`Draft · shot ${shotNumber}`)}</p>
      <dl>
        <div><dt>{t("Происхождение","Origin")}</dt>
        <dd>{card.provenance} · v{card.version} · {card.provenance === "factory-original"
          ? t("Авторская карточка Factory","Factory original")
          : t("Исходная карточка владельца для Factory","Owner-supplied Factory seed")}</dd></div>
        {details(card).map(([k,v]) =>
          <div key={k}>
            <dt>{fieldName(k,lang)}</dt>
            <dd>{k === "category" || k === "mode" ? categoryName(String(v),lang) : Array.isArray(v) ? v.join(", ") : String(v)}</dd>
          </div>)}
      </dl>
    </article>}
  </section>;
}
