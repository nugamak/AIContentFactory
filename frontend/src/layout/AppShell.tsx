import { useCallback, useEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { useI18n } from "../i18n";
import { RunAnnouncementProvider } from "../components/RunAnnouncement";
import { Sidebar } from "./Sidebar";
import { GlassSidebar } from "./GlassSidebar";
import { TopBar } from "./TopBar";
import "../styles/graphite-studio.css";
import "../styles/glass-sidebar.css";

export function AppShell() {
  const { t } = useI18n();
  const [navOpen, setNavOpen] = useState(false);
  // The preview is scoped to this shell. Keep actual route and account URLs intact.
  const [glass] = useState(() => new URLSearchParams(window.location.search).get("sidebar") === "glass");
  const [collapsed, setCollapsed] = useState(true);
  const Navigation = glass ? GlassSidebar : Sidebar;
  const menuRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const focusMainAfterClose = useRef(false);
  const restoreNavFocus = useRef(false);
  const closeNav = useCallback(() => {
    restoreNavFocus.current = true;
    setNavOpen(false);
  }, []);
  const location = useLocation();
  const previousPath = useRef(location.pathname);

  useEffect(() => {
    setNavOpen(false);
    if (previousPath.current === location.pathname) return;
    previousPath.current = location.pathname;
    // Wait for inert to clear if navigation came from browser Back/Forward.
    focusMainAfterClose.current = true;
    restoreNavFocus.current = false;
    window.scrollTo(0, 0);
  }, [location.pathname]);

  useEffect(() => {
    if (!navOpen && focusMainAfterClose.current) {
      focusMainAfterClose.current = false;
      document.getElementById("main")?.focus({ preventScroll: true });
    }
  }, [location.pathname, navOpen]);

  useEffect(() => {
    if (!navOpen) {
      if (restoreNavFocus.current) {
        restoreNavFocus.current = false;
        const target = window.matchMedia("(max-width: 960px)").matches ? menuRef.current : document.getElementById("main");
        target?.focus({ preventScroll: true });
      }
      return;
    }
    sidebarRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closeNav();
      }
      if (e.key !== "Tab") return;
      const stops = sidebarRef.current?.querySelectorAll<HTMLElement>("button:not(:disabled), a[href]");
      const first = stops?.[0];
      const last = stops?.[stops.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [closeNav, navOpen]);

  useEffect(() => {
    // Keep the CSS breakpoint and focus lifecycle in sync on resize/zoom.
    const narrow = window.matchMedia("(max-width: 960px)");
    let desktopNavFocused = !narrow.matches && sidebarRef.current?.contains(document.activeElement) === true;
    const onFocusIn = (event: FocusEvent) => {
      desktopNavFocused = !narrow.matches && event.target instanceof Node && sidebarRef.current?.contains(event.target) === true;
    };
    const onFocusOut = (event: FocusEvent) => {
      // CSS can blur the desktop link before matchMedia's change event. Keep
      // ownership only for that narrow-layout blur, not an explicit focus move.
      if (!narrow.matches || event.relatedTarget) desktopNavFocused = false;
    };
    const onWindowBlur = () => { desktopNavFocused = false; };
    const onChange = () => {
      if (!narrow.matches && navOpen) closeNav();
      else if (narrow.matches && !navOpen && desktopNavFocused && document.hasFocus()
        && (document.activeElement === document.body || sidebarRef.current?.contains(document.activeElement))) {
        menuRef.current?.focus({ preventScroll: true });
      }
      desktopNavFocused = false;
    };
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", onFocusOut);
    window.addEventListener("blur", onWindowBlur);
    narrow.addEventListener("change", onChange);
    return () => {
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", onFocusOut);
      window.removeEventListener("blur", onWindowBlur);
      narrow.removeEventListener("change", onChange);
    };
  }, [closeNav, navOpen]);

  return (
    <RunAnnouncementProvider><div className={`shell studio-shell${glass ? " glass-shell" : ""}`}>
      <a href="#main" className="skip-link" inert={navOpen}>
        {t.nav.skip}
      </a>
      <Navigation
        ref={sidebarRef}
        open={navOpen}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed(value => !value)}
        onClose={closeNav}
        onNavigate={() => {
          if (navOpen) focusMainAfterClose.current = true;
          setNavOpen(false);
        }}
      />
      {navOpen && <div className="scrim" onClick={closeNav} aria-hidden />}
      <div className="shell__main" inert={navOpen}>
        <TopBar onMenu={() => setNavOpen(true)} menuOpen={navOpen} menuRef={menuRef} />
        <main id="main" className="content" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div></RunAnnouncementProvider>
  );
}
