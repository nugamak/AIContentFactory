import { NavLink } from "react-router-dom";
import { useSystemStatus } from "../api/hooks";
import { useI18n } from "../i18n";
import { NAV } from "./nav";

export function Sidebar({ open, onNavigate }: { open: boolean; onNavigate: () => void }) {
  const status = useSystemStatus();
  const { t, f } = useI18n();
  const version = status.data?.version;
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
        {NAV.map((section) => (
          <div className="sidebar__group" key={section.group}>
            <div className="sidebar__group-label eyebrow">{t.nav.groups[section.group]}</div>
            <ul>
              {section.items.map(({ to, key, icon: Icon, soon }) => {
                const phase = soon === undefined ? null : soon === 0 ? t.common.aLaterPhase : f(t.common.phase, { n: soon });
                return (
                  <li key={to}>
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
          </div>
        ))}
      </nav>
    </aside>
  );
}
