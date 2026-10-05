import { NavLink } from "react-router-dom";
import { useSystemStatus } from "../api/hooks";
import { useI18n } from "../i18n";
import { useShowUpcoming } from "../lib/useUpcoming";
import { accountPath, useCurrentAccount } from "./AccountContext";
import { ACCOUNT_NAV, FACTORY_NAV, type NavItem } from "./nav";

function Items({ items, href, onNavigate }: { items: NavItem[]; href: (item: NavItem) => string; onNavigate: () => void }) {
  const { t, f } = useI18n();
  return (
    <ul>
      {items.map((item) => {
        const { key, icon: Icon, soon } = item;
        const phase = soon === undefined ? null : soon === 0 ? t.common.aLaterPhase : f(t.common.phase, { n: soon });
        const to = href(item);
        return (
          <li key={key}>
            <NavLink
              to={to}
              end={to === "/"}
              className={({ isActive }) => `nav-link${isActive ? " is-active" : ""}${soon !== undefined ? " is-soon" : ""}`}
              onClick={onNavigate}
              title={t.nav.items[key]}
            >
              <Icon aria-hidden />
              <span className="truncate">{t.nav.items[key]}</span>
              {phase && (
                <span className="nav-link__soon mono" title={f(t.nav.soonTip, { phase })}>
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

export function Sidebar({ open, onNavigate }: { open: boolean; onNavigate: () => void }) {
  const status = useSystemStatus();
  const { t } = useI18n();
  const { accounts, target } = useCurrentAccount();
  const [upcoming] = useShowUpcoming();
  const version = status.data?.version;
  const accountName = accounts.find((a) => a.slug === target)?.name;
  const accountItems = upcoming ? ACCOUNT_NAV : ACCOUNT_NAV.filter((i) => i.soon === undefined);

  return (
    <aside className={`sidebar${open ? " is-open" : ""}`} aria-label={t.nav.main}>
      <div className="sidebar__brand">
        <span className="brand-mark" aria-hidden>
          <svg viewBox="0 0 32 32" width="22" height="22">
            <rect width="32" height="32" rx="8" fill="#1a1c24" />
            <path d="M9 21.5V10.5h3.2l3.8 6.3 3.8-6.3H23v11h-2.8v-6.6l-3.3 5.3h-1.8l-3.3-5.3v6.6z" fill="#9aa2ff" />
          </svg>
        </span>
        <div className="sidebar__brand-text">
          <span className="sidebar__product">{t.nav.product}</span>
          <span className="sidebar__version mono">{version ? `v${version}` : t.nav.controlCenter}</span>
        </div>
      </div>
      <nav className="sidebar__nav">
        {target && (
          <div className="sidebar__group">
            <div className="sidebar__group-label eyebrow">
              {t.nav.groups.account}
              {accountName && <span className="sidebar__scope truncate">{accountName}</span>}
            </div>
            <Items items={accountItems} href={(i) => accountPath(target, i.to)} onNavigate={onNavigate} />
          </div>
        )}
        <div className="sidebar__group">
          <div className="sidebar__group-label eyebrow">{t.nav.groups.factory}</div>
          <Items items={FACTORY_NAV} href={(i) => i.to} onNavigate={onNavigate} />
        </div>
      </nav>
    </aside>
  );
}
