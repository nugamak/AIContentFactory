import { useControl } from "./control";
import { ChevronUp, Plus, Search, Star, Users } from "lucide-react";
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAccounts } from "../api/hooks";
import { useI18n } from "../i18n";
import { accountPath, useCurrentAccount } from "./AccountContext";
import { ACCOUNT_NAV, MANAGEMENT_TABS } from "./nav";
import "./quick.css";

export const designPreview = (() => {
  const flag = new URLSearchParams(location.search).get("design");
  try {
    if (flag === "1" || flag === "0") sessionStorage.setItem("kd.preview", flag);
    return sessionStorage.getItem("kd.preview") === "1";
  } catch { return flag === "1"; }
})();
if (designPreview) document.documentElement.dataset.kd = "preview";

// Only the decorative layer moves. Layout, focus and scroll offsets belong to the links.
export function useGlassLens(root: RefObject<HTMLElement | null>, key: string, selector: string) {
  const previous = useRef<{ x: number; y: number; width: number; height: number } | null>(null);
  useLayoutEffect(() => {
    if (!designPreview) return;
    const link = root.current?.querySelector<HTMLElement>(selector + ' [aria-current="page"]');
    const before = previous.current;
    if (!link) { previous.current = null; return; }
    const x = link.offsetLeft, y = link.offsetTop, width = link.offsetWidth, height = link.offsetHeight;
    previous.current = { x, y, width, height };
    if (!before || !width || !height || !before.width || !before.height || document.hidden ||
        matchMedia("(prefers-reduced-motion: reduce)").matches || !link.animate) return;
    const transform = "translate(" + (before.x-x) + "px," + (before.y-y) + "px) scale(" + before.width/width + "," + before.height/height + ")";
    const move = link.animate([{ transform }, { transform: "none" }], {
      pseudoElement: "::before", duration: 205, easing: "cubic-bezier(.2,.8,.25,1)",
    });
    return () => move.cancel();
  }, [root, key, selector]);
}

const pins = "kd.pins.1";
function pinned(): string[] {
  try {
    const list: unknown = JSON.parse(localStorage.getItem(pins) || "[]");
    return Array.isArray(list) ? list.filter(x => typeof x === "string") : [];
  } catch { return []; }
}

export function QuickAccounts({ onNavigate }: { onNavigate: () => void }) {
  const { t, lang } = useI18n();
  const ru = lang === "ru";
  const { accounts, slug, section, target } = useCurrentAccount();
  const { isPending, isError } = useAccounts();
  const [open, show] = useState(false);
  const control = useControl(open);
  const [filter, search] = useState("");
  const [favorites, setFavorites] = useState(pinned);
  const [group, setGroup] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const { key } = useLocation();
  useEffect(() => { show(false); search(""); }, [key]);
  useLayoutEffect(() => {
    if (!open) return;
    input.current?.focus();
    const outside = (e: Event) => { if (!root.current?.contains(e.target as Node)) show(false); };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);
  const name = accounts.find(a => a.slug === target)?.name;
  const safe = ACCOUNT_NAV.some(v => v.to === section && v.soon == null) ||
    MANAGEMENT_TABS.some(v => v === section) ? section : "overview";
  const status = { ACTIVE: ru ? "Активен" : "Active", PAUSED: ru ? "На паузе" : "Paused", ARCHIVED: ru ? "Архив" : "Archived" };
  const subset = accounts.filter(a => [a.slug,a.name,a.niche].join(" ").toLowerCase().includes(filter.trim().toLowerCase()));
  const title = (a: typeof accounts[number]) => favorites.includes(a.slug) ?
    (ru ? "Избранное" : "Favorites") : group ? a.niche || "—" : t.nav.items.accounts;
  subset.sort((a,b) => Number(favorites.includes(b.slug))-Number(favorites.includes(a.slug)) ||
    title(a).localeCompare(title(b)) || a.name.localeCompare(b.name));
  const go = () => { show(false); onNavigate(); };
  return <div ref={root} className="kd-switch" onKeyDown={e => {
    if (open && e.key === "Escape") { e.stopPropagation(); show(false); button.current?.focus(); }
  }}>
    <button className="glass-sidebar__account-link" type="button" ref={button} aria-label={t.nav.items.accounts}
      aria-expanded={open} aria-controls={open ? "kd-accounts" : undefined} onClick={() => { search(""); show(!open); }}>
      <span className="glass-sidebar__avatar">{name ? Array.from(name)[0] : <Users size={18}/>}</span>
      <span className="glass-sidebar__account-copy"><strong>{t.nav.items.accounts}</strong><small>{name}</small></span>
      <ChevronUp size={16} aria-hidden="true"/>
    </button>
    {open && <section id="kd-accounts" aria-label={t.nav.items.accounts}>
      <label><Search size={16}/><input ref={input} value={filter} onChange={e => search(e.target.value)}
        placeholder={ru ? "Найти аккаунт" : "Find account"} aria-label={ru ? "Найти аккаунт" : "Find account"}/></label>
      <button type="button" aria-pressed={group} onClick={() => setGroup(!group)}>{ru ? "По нишам" : "Group by niche"} · {subset.length}</button>
      <div className="kd-list">
        {isError ? (ru ? "Список недоступен" : "List unavailable") : isPending ? "…" :
        !subset.length ? (ru ? "Нет совпадений" : "No results") : subset.map((a,i) =>
          <div key={a.slug}>
            {(!i || title(subset[i-1]!) !== title(a)) && <small>{title(a)}</small>}
            <div className="kd-profile">
              <Link to={accountPath(a.slug,safe)} onClick={go} aria-current={a.slug === slug ? "true" : undefined}>
                <span aria-hidden="true">{Array.from(a.name)[0]}</span><div><strong title={a.name}>{a.name}</strong>
                <small>{status[a.status] ?? "—"} · {a.slug} {control.data?.items.get(a.slug)?.jobs[0]?.stage}</small></div>
              </Link>
              <button type="button" aria-pressed={favorites.includes(a.slug)}
                aria-label={(ru ? "В избранное · " : "Favorite · ") + a.name} onClick={() => {
                  const next = favorites.includes(a.slug) ? favorites.filter(f => f !== a.slug) : [...favorites,a.slug];
                  setFavorites(next);
                  try { localStorage.setItem(pins,JSON.stringify(next)); } catch { /* session only */ }
                }}><Star size={15}/></button>
            </div>
          </div>)}
      </div>
      <footer><Link to="/accounts" onClick={go}>{ru ? "Все аккаунты" : "All accounts"}</Link>
        <Link to="/accounts#setup" onClick={go}><Plus size={14}/>{ru ? "Добавить" : "Add"}</Link></footer>
    </section>}
  </div>;
}
