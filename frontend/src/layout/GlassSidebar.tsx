import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { forwardRef, useLayoutEffect, useRef } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useSystemStatus } from "../api/hooks";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "./AccountContext";
import { KadrMark, Wordmark } from "../brand/KadrDeck";
import { QuickAccounts, designPreview, useGlassLens } from "./QuickAccounts";
import { FACTORY_NAV } from "./nav";

export type GlassSidebarProps = {
  open: boolean;
  collapsed: boolean;
  onNavigate: () => void;
  onClose: () => void;
  onToggleCollapse: () => void;
};

// The dock owns both destinations so there is only one current link per page.
const factoryItems = FACTORY_NAV.filter(item => item.key !== "accounts" && item.key !== "settings");
const accountsRoute = FACTORY_NAV.find(item => item.key === "accounts")!;
const settingsRoute = FACTORY_NAV.find(item => item.key === "settings")!;

function MenuItems({ onNavigate }: { onNavigate: () => void }) {
  const { t } = useI18n();
  return (
    <ul className="glass-sidebar__items">
      {factoryItems.map(({ to, key, icon: Icon }) => (
        <li key={key}>
          <NavLink
            to={to}
            end={to === "/"}
            aria-label={t.nav.items[key]}
            title={t.nav.items[key]}
            className={({ isActive }) => `nav-link glass-sidebar__link${isActive ? " is-active" : ""}`}
            onClick={onNavigate}
          >
            <span className="glass-sidebar__icon"><Icon aria-hidden="true" /></span>
            <span className="glass-sidebar__link-label">{t.nav.items[key]}</span>
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

export const GlassSidebar = forwardRef<HTMLElement, GlassSidebarProps>(
  function GlassSidebar({ open, collapsed, onNavigate, onClose, onToggleCollapse }, ref) {
    const { t } = useI18n();
    const { accounts, target } = useCurrentAccount();
    const status = useSystemStatus();
    const version = status.data?.version;
    const accountName = accounts.find((a) => a.slug === target)?.name;
    const collapseLabel = collapsed ? t.nav.expandSidebar : t.nav.collapseSidebar;
    const nav = useRef<HTMLElement>(null);
    const { pathname } = useLocation();
    useGlassLens(nav, pathname, ".glass-sidebar__items");

    // Reveal the current section without moving focus or scrolling the page behind the drawer.
    useLayoutEffect(() => {
      const rail = nav.current;
      const link = rail?.querySelector<HTMLElement>('[aria-current="page"]');
      if (!rail || !link || !rail.clientHeight) return;
      const box = rail.getBoundingClientRect();
      const active = link.getBoundingClientRect();
      if (active.top < box.top + 10 || active.bottom > box.bottom - 10) {
        const group = link.closest(".glass-sidebar__group")?.getBoundingClientRect();
        const offset = group && group.height <= box.height - 16
          ? group.top - 10 : active.top - (box.height - active.height) / 2;
        rail.scrollTop += offset - box.top;
      }
    }, [pathname, open, collapsed, t]);

    return (
      <aside
        ref={ref}
        id="studio-navigation"
        className={`sidebar factory-glass-sidebar${open ? " is-open" : ""}${collapsed ? " is-collapsed" : " is-expanded"}`}
        aria-label={t.nav.main}
      >
        <div className="glass-sidebar__brand">
          <span className="glass-sidebar__brandmark"><KadrMark /></span>
          <span className="glass-sidebar__brandname">
            <Wordmark />
            <small>{version ? `v${version}` : t.nav.controlCenter}</small>
          </span>
          <button type="button" className="glass-sidebar__close" aria-label={t.nav.close} onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </div>

        <button
          className="glass-sidebar__expand"
          type="button"
          aria-label={collapseLabel}
          aria-expanded={!collapsed}
          aria-controls="glass-navigation-links"
          title={collapseLabel}
          onClick={onToggleCollapse}
        >
          {collapsed ? <ChevronRight aria-hidden="true" /> : <ChevronLeft aria-hidden="true" />}
        </button>

        <nav ref={nav} id="glass-navigation-links" className="glass-sidebar__nav" aria-label={t.nav.main}>
          <div className="glass-sidebar__group">
            <div className="sidebar__group-label glass-sidebar__group-label">{t.nav.groups.factory}</div>
            <MenuItems onNavigate={onNavigate} />
          </div>
        </nav>

        <div className="glass-sidebar__footer">
          {designPreview ? <QuickAccounts onNavigate={onNavigate} /> :
          <NavLink to={accountsRoute.to} className="glass-sidebar__account-link"
            aria-label={accountName ? `${t.nav.items.accounts} · ${accountName}` : t.nav.items.accounts}
            title={accountName ? `${t.nav.items.accounts} · ${accountName}` : t.nav.items.accounts} onClick={onNavigate}>
            <span className="glass-sidebar__avatar" aria-hidden="true">{accountName ? Array.from(accountName)[0]?.toUpperCase() : <accountsRoute.icon />}</span>
            <span className="glass-sidebar__account-copy">
              <strong>{accountName || t.nav.items.accounts}</strong>
              {accountName && <small>{t.nav.items.accounts}</small>}
            </span>
          </NavLink>}
          <NavLink to={settingsRoute.to} aria-label={t.nav.items.settings} title={t.nav.items.settings}
            className={({ isActive }) => `nav-link glass-sidebar__link glass-sidebar__settings${isActive ? " is-active" : ""}`}
            onClick={onNavigate}
          >
            <span className="glass-sidebar__icon"><settingsRoute.icon aria-hidden="true" /></span>
            <span className="glass-sidebar__link-label">{t.nav.items.settings}</span>
          </NavLink>
        </div>
      </aside>
    );
  }
);
