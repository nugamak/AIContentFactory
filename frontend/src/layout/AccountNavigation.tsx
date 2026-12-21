import { useGlassLens } from "./QuickAccounts";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useSetAccountStatus } from "../api/hooks";
import type { Account } from "../api/types";
import { Badge, Button } from "../components/primitives";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import { useShowUpcoming } from "../lib/useUpcoming";
import { accountPath, useCurrentAccount } from "./AccountContext";
import { ACCOUNT_NAV, MANAGEMENT_TABS } from "./nav";
import "../styles/account-navigation.css";

type RailProps = { label: string; current: string; nested?: boolean; children: ReactNode };

// Keep native links, touch scrolling and Back/Forward. Only the local strip should move.
export function AccountRail({ label, current, nested, children }: RailProps) {
  const { t } = useI18n();
  const viewport = useRef<HTMLDivElement>(null);
  useGlassLens(viewport, current, ".account-rail__items");
  const [overflow, setOverflow] = useState(false);

  const page = useRef({ first: 0, last: 0 });

  // Fit whole labels at rest, including after a font, locale or sidebar change.
  const align = (index: number, backwards = false) => {
    const rail = viewport.current!;
    const links = Array.from(rail.querySelectorAll("a"));
    if (!links.length) return;
    const available = rail.parentElement!.clientWidth - 2 * ((rail.previousElementSibling as HTMLElement | null)?.offsetWidth ?? 0);
    const start = (i: number) => links[i]!.offsetLeft;
    const end = (i: number) => start(i) + links[i]!.offsetWidth;
    let first = (index + links.length) % links.length;
    let last = first;
    if (!backwards) while (last + 1 < links.length && end(last + 1) - start(first) <= available) last++;
    while (first && end(last) - start(first - 1) <= available) first--;
    while (last + 1 < links.length && end(last + 1) - start(first) <= available) last++;
    page.current = { first, last };
    rail.style.maxWidth = `${end(last) - start(first)}px`;
    rail.scrollLeft = start(first);
  };

  useLayoutEffect(() => {
    const rail = viewport.current!;
    const items = rail.firstElementChild!;
    const update = () => {
      const links = Array.from(items.querySelectorAll("a"));
      setOverflow(items.scrollWidth > rail.parentElement!.clientWidth);
      const selected = links.findIndex(a => a.matches("[aria-current]"));
      align(Math.max(0, selected));
    };
    // Only settle a user scroll. Browser scrolling to a link before a pointer
    // click must not shift that link between pointerdown and pointerup.
    let scrolling = false;
    const markScroll = () => { scrolling = true; };
    const wheel = (event: WheelEvent) => { if (event.deltaX || event.shiftKey) markScroll(); };
    const settle = () => {
      if (!scrolling) return;
      scrolling = false;
      const links = Array.from(items.querySelectorAll("a"));
      const target = links.findIndex(link => link.offsetLeft + link.offsetWidth / 2 > rail.scrollLeft);
      if (target >= 0 && Math.abs(links[target]!.offsetLeft - rail.scrollLeft) > 1) align(target);
    };
    const observer = new ResizeObserver(update);
    observer.observe(rail.parentElement!);
    observer.observe(items);
    rail.addEventListener("wheel", wheel, { passive: true });
    rail.addEventListener("touchmove", markScroll, { passive: true });
    rail.addEventListener("scrollend", settle);
    update();
    return () => {
      observer.disconnect();
      rail.removeEventListener("wheel", wheel);
      rail.removeEventListener("touchmove", markScroll);
      rail.removeEventListener("scrollend", settle);
    };
  }, [current, t, overflow]);

  return (
    <nav className={nested ? "account-rail account-rail--tabs" : "account-rail"} aria-label={label}>
      {overflow && <Button size="sm" variant="ghost" iconOnly icon={<ChevronLeft />} onClick={() => align(page.current.first - 1, true)}>
        {t.nav.previousSections}
      </Button>}
      <div className="account-rail__viewport" ref={viewport}>
        <div className="account-rail__items" onFocus={event => {
          if (!event.target.matches(":focus-visible")) return;
          const index = Array.from(event.currentTarget.children).indexOf(event.target);
          if (index >= 0 && (index < page.current.first || index > page.current.last)) align(index);
        }} onKeyDown={event => {
          if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
          const links = Array.from(event.currentTarget.querySelectorAll("a"));
          const i = links.indexOf(event.target as HTMLAnchorElement);
          if (i < 0) return;
          const index = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: links.length - 1 }[event.key];
          if (index === undefined) return;
          event.preventDefault();
          links[(index + links.length) % links.length]?.focus();
        }}>{children}</div>
      </div>
      {overflow && <Button size="sm" variant="ghost" iconOnly icon={<ChevronRight />} onClick={() => align(page.current.last + 1)}>
        {t.nav.nextSections}
      </Button>}
    </nav>
  );
}

function ManagementAction({ account: a }: { account: Account }) {
  const { t } = useI18n();
  const setStatus = useSetAccountStatus();
  const toast = useToast();
  const paused = a.status === "PAUSED";
  return (
    <Button
      size="sm"
      variant={paused ? "primary" : "default"}
      icon={paused ? <Play /> : <Pause />}
      disabled={setStatus.isPending}
      onClick={() => setStatus.mutate({ slug: a.slug, status: paused ? "ACTIVE" : "PAUSED" }, {
        onError: (e) => toast("error", t.account.statusNotChanged, errorMessage(e)),
      })}
    >
      {paused ? t.accounts.resume : t.accounts.pause}
    </Button>
  );
}

export function AccountNavigation({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const { section } = useCurrentAccount();
  const [upcoming] = useShowUpcoming();
  const management = MANAGEMENT_TABS.some(tab => tab === section);
  const current = management ? "overview" : section;
  const Title = management ? "h1" : "strong";
  return (
    <header className={management ? "account-head is-management" : "account-head"}>
      <div className="account-head__title">
        <Link to="/accounts">{t.nav.items.accounts}</Link>
        <span aria-hidden="true">/</span>
        <Title>{account.name}</Title>
        <Badge tone={account.status === "PAUSED" ? "warn" : "ok"}>{t.enums.accountStatus[account.status]}</Badge>
        {management && <ManagementAction account={account} />}
      </div>
      <AccountRail label={t.nav.groups.account} current={current}>
        {ACCOUNT_NAV.filter(item => upcoming || item.soon === undefined).map(({ key, to, icon: Icon, soon }) => {
          const phase = soon === undefined ? null : soon === 0 ? t.common.aLaterPhase : f(t.common.phase, { n: soon });
          const name = key === "overview" ? t.nav.management : t.nav.items[key];
          return (
            <Link key={key} to={accountPath(account.slug, to)}
              className={phase ? "account-tool is-soon" : "account-tool"}
              aria-current={current === to ? "page" : undefined}
              title={phase ? f(t.nav.soonTip, { phase }) : undefined}>
              <Icon size={16} aria-hidden="true" />
              {name}
              {phase && <span className="nav-link__soon">{t.nav.soon}</span>}
            </Link>
          );
        })}
      </AccountRail>
    </header>
  );
}
