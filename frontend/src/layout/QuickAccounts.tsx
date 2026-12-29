import { useControl } from "./control";
import { controlStages } from "./controlStages";
import { CircleAlert, ChevronUp, Layers, Plus, Search, Star, Users } from "lucide-react";
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useI18n } from "../i18n";
import { accountSwitchPath, useCurrentAccount } from "./AccountContext";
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
  const { accounts, account, target, accountsStatus } = useCurrentAccount();
  const unavailable = accountsStatus === "error";
  const [open, show] = useState(false);
  const [group, setGroup] = useState(false);
  const [favorites, setFavorites] = useState(pinned);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const { key } = useLocation();

  useEffect(() => { show(false); }, [key]);
  useLayoutEffect(() => {
    if (!open) return;
    const outside = (e: Event) => { if (!root.current?.contains(e.target as Node)) show(false); };
    const breakpoint = matchMedia("(max-width: 960px)");
    const dismiss = () => show(false);
    breakpoint.addEventListener("change", dismiss);
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      breakpoint.removeEventListener("change", dismiss);
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);

  function togglePin(slug: string) {
    const next = favorites.includes(slug) ? favorites.filter(f => f !== slug) : [...favorites, slug];
    setFavorites(next);
    try { localStorage.setItem(pins, JSON.stringify(next)); } catch { /* session only */ }
  }

  const dismiss = () => {
    show(false);
    button.current?.focus();
  };
  const action = unavailable ? t.nav.items.accounts : account ? (lang === "ru" ? "Сменить аккаунт" : "Switch account") :
    (lang === "ru" ? "Выбрать аккаунт" : "Choose account");
  const name = unavailable ? (lang === "ru" ? "Список недоступен" : "List unavailable") :
    accounts.find(a => a.slug === target)?.name || t.topbar.allAccounts;
  const label = action + " · " + name;
  return <div ref={root} className="kd-switch" onKeyDown={e => {
    if (open && e.key === "Escape") {
      e.stopPropagation();
      e.preventDefault();
      dismiss();
    }
  }}>
    <button className="glass-sidebar__account-link" type="button" ref={button} aria-label={label} title={label}
      aria-expanded={open} aria-controls={open ? "kd-accounts" : undefined} onClick={() => show(!open)}>
      <span className="glass-sidebar__avatar" aria-hidden>{!unavailable && target ? Array.from(name)[0]?.toUpperCase() : <Users size={18}/>}</span>
      <span className="glass-sidebar__account-copy"><strong>{name}</strong><small>{action}</small></span>
      <ChevronUp size={16} aria-hidden/>
    </button>
    {open && <AccountPicker group={group} toggleGroup={() => setGroup(!group)} favorites={favorites} togglePin={togglePin}
      dismiss={dismiss} go={() => { show(false); onNavigate(); }}/>}
  </div>;
}

// Mount the control snapshot observer only while the picker is visible.
// Closing a picker never cancels a shared request still in use on another screen.
function AccountPicker({ group, toggleGroup, favorites, togglePin, go, dismiss }: {
  group: boolean; toggleGroup: () => void; favorites: string[]; togglePin: (slug: string) => void; go: () => void; dismiss: () => void;
}) {
  const { t, lang } = useI18n();
  const ru = lang === "ru";
  const { accounts, accountsStatus, slug, section } = useCurrentAccount();
  const isError = accountsStatus === "error";
  const control = useControl(!isError && accounts.length > 0);
  const snapshot = !isError && !control.isError ? control.data : undefined;
  const { pathname, search, hash } = useLocation();
  const [filter, setFilter] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { input.current?.focus({ preventScroll: true }); }, []);
  useLayoutEffect(() => {
    // The open picker owns focus. A failed refresh can remove the focused row.
    if (isError && document.activeElement === document.body) input.current?.focus({ preventScroll: true });
  }, [isError]);

  const safe = ACCOUNT_NAV.some(v => v.to === section && v.soon == null) ||
    MANAGEMENT_TABS.some(v => v === section) ? section : "overview";
  const status = { ACTIVE: ru ? "Активен" : "Active", PAUSED: ru ? "На паузе" : "Paused", ARCHIVED: ru ? "Архив" : "Archived" };
  const term = filter.trim().toLowerCase();
  const subset = isError ? [] : accounts.filter(a => [a.slug,a.name,a.niche].join(" ").toLowerCase().includes(term));
  const title = (a: typeof accounts[number]) => favorites.includes(a.slug) ?
    (ru ? "Избранное" : "Favorites") : group ? a.niche || "—" : t.nav.items.accounts;
  subset.sort((a,b) => Number(favorites.includes(b.slug))-Number(favorites.includes(a.slug)) ||
    title(a).localeCompare(title(b)) || a.name.localeCompare(b.name));
  const hasStages = subset.some(a => {
    const row = snapshot?.items.get(a.slug);
    return row && (row.errors.length || row.jobs.length);
  });
  const find = ru ? "Найти аккаунт" : "Find account";
  const empty = isError ? (ru ? "Список недоступен" : "List unavailable") :
    accountsStatus === "pending" ? (ru ? "Загрузка…" : "Loading…") : !accounts.length ? t.topbar.noAccounts :
    (ru ? "Нет совпадений" : "No results");

  return <section id="kd-accounts" aria-label={t.nav.items.accounts} data-short={isError || accounts.length <= 2}
    onKeyDown={e => {
      if (e.nativeEvent.isComposing || !["Enter", "ArrowDown", "ArrowUp"].includes(e.key)) return;
      const fromInput = e.target === input.current;
      if (!fromInput && !(e.target instanceof HTMLAnchorElement && list.current?.contains(e.target))) return;
      const links = list.current?.querySelectorAll("a");
      if (!links?.length) return;
      if (e.key === "Enter") {
        if (fromInput && links.length === 1) links[0]?.click();
        return;
      }
      e.preventDefault();
      const i = Array.from(links).findIndex(a => a === e.target);
      const next = i + (e.key === "ArrowDown" ? 1 : -1);
      (next < 0 ? input.current : links[Math.min(next, links.length - 1)])?.focus();
    }}>
    <label><Search size={16} aria-hidden/><input ref={input} value={filter} onChange={e => setFilter(e.target.value)}
      placeholder={find} aria-label={find}/></label>
    <button type="button" aria-pressed={group} onClick={toggleGroup}>
      <Layers size={15} aria-hidden/>{ru ? "По нишам" : "Group by niche"}<span>{subset.length}</span>
    </button>
    <div className="kd-list" ref={list}>
      {!subset.length ? <p role="status">{empty}</p> : subset.map((a,i) => {
        const current = a.slug === slug;
        const row = snapshot?.items.get(a.slug);
        const stages = row ? controlStages(row, t.enums) : [];
        const attention = stages.find(j => j.attention);
        const job = stages.find(j => !j.attention);
        return <div key={a.slug}>
          {(!i || title(subset[i-1]!) !== title(a)) && <small>{title(a)}</small>}
          <div className="kd-profile">
            <Link to={current ? { pathname, search, hash } : accountSwitchPath(a.slug, safe, search)}
              aria-current={current ? "true" : undefined} onClick={e => {
                if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
                if (!current) return go();
                // Keep the exact master and any in-page state when the account did not change.
                e.preventDefault();
                dismiss();
              }}>
              <span aria-hidden data-status={a.status}>{Array.from(a.name)[0]?.toUpperCase()}</span>
              <div><strong title={a.name}>{a.name}</strong>
                <small>{status[a.status] ?? "—"} · {a.slug}</small>
                {attention && <small className="kd-attention">
                  <CircleAlert size={13} aria-hidden/>{attention.stage} · {attention.state}
                </small>}
                {job && <small>{job.stage} · {job.state}</small>}
              </div>
            </Link>
            <button type="button" aria-pressed={favorites.includes(a.slug)}
              aria-label={(ru ? "В избранное · " : "Favorite · ") + a.name} onClick={() => togglePin(a.slug)}>
              <Star size={16} aria-hidden/>
            </button>
          </div>
        </div>;
      })}
    </div>
    <footer>
      {snapshot && (snapshot.paused || hasStages) && <small className={snapshot.paused ? "kd-attention" : undefined}>
        {snapshot.paused ? (ru ? "Общая пауза" : "Factory paused") + " · " : (ru ? "Этапы на " : "Stages as of ")}
        {new Date(snapshot.checked).toLocaleTimeString(lang)}
      </small>}
      {subset.length > 0 && control.isError && <small>{ru ? "Этапы недоступны" : "Stages unavailable"}</small>}
      <Link to="/accounts" onClick={go}>{t.topbar.allAccounts}</Link>
      <Link to="/accounts#setup" onClick={go}><Plus size={14} aria-hidden/>{ru ? "Как добавить" : "How to add"}</Link>
    </footer>
  </section>;
}
