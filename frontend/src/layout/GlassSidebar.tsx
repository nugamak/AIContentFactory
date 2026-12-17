import { CalendarRange, ChevronLeft, ChevronRight, PanelsTopLeft, ScanFace, WandSparkles, X } from "lucide-react";
import { forwardRef, useLayoutEffect, useRef } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useSystemStatus } from "../api/hooks";
import { useI18n } from "../i18n";
import { useShowUpcoming } from "../lib/useUpcoming";
import { accountPath, useCurrentAccount } from "./AccountContext";
import { KadrMark, Wordmark } from "../brand/KadrDeck";
import { ACCOUNT_NAV, FACTORY_NAV, type NavItem } from "./nav";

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
// Some labelled routes share a glyph. They need a distinct silhouette in the compact rail.
const railIcons: Partial<Record<NavItem["key"], NavItem["icon"]>> = {
  avatarStudio: ScanFace, planner: CalendarRange, generators: WandSparkles, templates: PanelsTopLeft,
};

function MenuItems({
  items,
  href,
  onNavigate,
}: {
  items: NavItem[];
  href: (item: NavItem) => string;
  onNavigate: () => void;
}) {
  const { t, f } = useI18n();
  return (
    <ul className="glass-sidebar__items">
      {items.map((item) => {
        const Icon = railIcons[item.key] ?? item.icon;
        const to = href(item);
        const phase = item.soon === undefined ? null : item.soon === 0
          ? t.common.aLaterPhase
          : f(t.common.phase, { n: item.soon });
        const name = t.nav.items[item.key];
        return (
          <li key={`${item.key}-${to}`}>
            <NavLink
              to={to}
              end={to === "/"}
              aria-label={phase ? `${name} · ${t.nav.soon}` : name}
              title={phase ? `${name} · ${f(t.nav.soonTip, { phase })}` : name}
              className={({ isActive }) =>
                `nav-link glass-sidebar__link${isActive ? " is-active" : ""}${phase ? " is-soon" : ""}`
              }
              onClick={onNavigate}
            >
              <span className="glass-sidebar__icon"><Icon aria-hidden="true" /></span>
              <span className="glass-sidebar__link-label">{name}</span>
              {phase && (
                <span className="nav-link__soon glass-sidebar__soon mono" title={f(t.nav.soonTip, { phase })}>
                  {t.nav.soon}
                </span>
              )}
            </NavLink>
          </li>
        );
      })}
    </ul>
  );
}

export const GlassSidebar = forwardRef<HTMLElement, GlassSidebarProps>(
  function GlassSidebar({ open, collapsed, onNavigate, onClose, onToggleCollapse }, ref) {
    const { t } = useI18n();
    const { accounts, target } = useCurrentAccount();
    const [upcoming] = useShowUpcoming();
    const status = useSystemStatus();
    const version = status.data?.version;
    const accountName = accounts.find((a) => a.slug === target)?.name;
    const accountItems = upcoming ? ACCOUNT_NAV : ACCOUNT_NAV.filter((i) => i.soon === undefined);
    const collapseLabel = collapsed ? t.nav.expandSidebar : t.nav.collapseSidebar;
    const nav = useRef<HTMLElement>(null);
    const { pathname } = useLocation();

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
    }, [pathname, target, upcoming, open, collapsed, t]);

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
            <MenuItems items={factoryItems} href={(item) => item.to} onNavigate={onNavigate} />
          </div>
          {target && (
            <div className="glass-sidebar__group">
              <div className="sidebar__group-label glass-sidebar__group-label">{t.nav.groups.account}</div>
              <MenuItems items={accountItems} href={(item) => accountPath(target, item.to)} onNavigate={onNavigate} />
            </div>
          )}
        </nav>

        <div className="glass-sidebar__footer">
          <NavLink to={accountsRoute.to} className="glass-sidebar__account-link"
            aria-label={accountName ? `${t.nav.items.accounts} · ${accountName}` : t.nav.items.accounts}
            title={accountName ? `${t.nav.items.accounts} · ${accountName}` : t.nav.items.accounts} onClick={onNavigate}>
            <span className="glass-sidebar__avatar" aria-hidden="true">{accountName ? Array.from(accountName)[0]?.toUpperCase() : <accountsRoute.icon />}</span>
            <span className="glass-sidebar__account-copy">
              <strong>{accountName || t.nav.items.accounts}</strong>
              {accountName && <small>{t.nav.items.accounts}</small>}
            </span>
          </NavLink>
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
