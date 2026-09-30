import { NavLink } from "react-router-dom";
import { useSystemStatus } from "../api/hooks";
import { NAV } from "./nav";

export function Sidebar({ open, onNavigate }: { open: boolean; onNavigate: () => void }) {
  const status = useSystemStatus();
  const version = status.data?.version;
  return (
    <aside className={`sidebar${open ? " is-open" : ""}`} aria-label="Main navigation">
      <div className="sidebar__brand">
        <span className="brand-mark" aria-hidden>
          <svg viewBox="0 0 32 32" width="22" height="22">
            <rect width="32" height="32" rx="8" fill="#1a1c24" />
            <path d="M9 21.5V10.5h3.2l3.8 6.3 3.8-6.3H23v11h-2.8v-6.6l-3.3 5.3h-1.8l-3.3-5.3v6.6z" fill="#9aa2ff" />
          </svg>
        </span>
        <div className="sidebar__brand-text">
          <span className="sidebar__product">Content Factory</span>
          <span className="sidebar__version mono">{version ? `v${version}` : "control center"}</span>
        </div>
      </div>
      <nav className="sidebar__nav">
        {NAV.map((section) => (
          <div className="sidebar__group" key={section.group}>
            <div className="sidebar__group-label eyebrow">{section.group}</div>
            <ul>
              {section.items.map(({ to, label, icon: Icon, soon }) => (
                <li key={to}>
                  <NavLink
                    to={to}
                    end={to === "/"}
                    className={({ isActive }) => `nav-link${isActive ? " is-active" : ""}${soon ? " is-soon" : ""}`}
                    onClick={onNavigate}
                  >
                    <Icon aria-hidden />
                    <span className="truncate">{label}</span>
                    {soon && (
                      <span className="nav-link__soon mono" title={`Arrives in ${soon}`}>
                        soon
                      </span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </aside>
  );
}
