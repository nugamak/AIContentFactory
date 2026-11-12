import { useEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { useI18n } from "../i18n";
import { RunAnnouncementProvider } from "../components/RunAnnouncement";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

export function AppShell() {
  const { t } = useI18n();
  const [navOpen, setNavOpen] = useState(false);
  const location = useLocation();
  const previousPath = useRef(location.pathname);

  useEffect(() => {
    setNavOpen(false);
    if (previousPath.current === location.pathname) return;
    previousPath.current = location.pathname;
    // Move focus to the new page for keyboard and screen-reader users.
    document.getElementById("main")?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [location.pathname]);

  useEffect(() => {
    if (!navOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setNavOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  return (
    <RunAnnouncementProvider><div className="shell">
      <a href="#main" className="skip-link">
        {t.nav.skip}
      </a>
      <Sidebar open={navOpen} onNavigate={() => setNavOpen(false)} />
      {navOpen && <div className="scrim" onClick={() => setNavOpen(false)} aria-hidden />}
      <div className="shell__main">
        <TopBar onMenu={() => setNavOpen(true)} />
        <main id="main" className="content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div></RunAnnouncementProvider>
  );
}
