import { CalendarDays, Compass, Palette, Pause, Play } from "lucide-react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useSetAccountStatus } from "../api/hooks";
import type { Account } from "../api/types";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { Badge, Button, ButtonLink, PlatformMark } from "./primitives";
import { useToast } from "./Toast";

export function useBrandingProfile() {
  const { t, f } = useI18n();
  return (account: Account) => (account.branding.enabled ? f(t.accounts.brandingDefault, { name: account.name }) : t.accounts.brandingOff);
}

export function AccountCard({ account }: { account: Account }) {
  const { t, f } = useI18n();
  const brandingProfile = useBrandingProfile();
  const setStatus = useSetAccountStatus();
  const toast = useToast();
  const d = account.discovery;
  const paused = account.status === "PAUSED";
  const override = account.overrides[0];
  const progress = account.daily_target > 0 ? account.produced_today / account.daily_target : 0;

  const toggle = () =>
    setStatus.mutate(
      { slug: account.slug, status: paused ? "ACTIVE" : "PAUSED" },
      {
        onSuccess: (a) => toast("ok", f(a.status === "PAUSED" ? t.accounts.paused : t.accounts.resumed, { name: a.name })),
        onError: (e) => toast("error", t.accounts.statusFailed, errorMessage(e)),
      },
    );

  return (
    <article className="acct card" aria-label={f(t.accounts.card, { name: account.name })}>
      <header className="acct__head">
        <div className="acct__avatar" aria-hidden>
          {account.name.slice(0, 1)}
        </div>
        <div className="grow">
          <Link to={accountPath(account.slug)} className="acct__name">
            {account.name}
          </Link>
          <div className="faint acct__niche truncate">{account.niche}</div>
        </div>
        <Badge tone={paused ? "warn" : "ok"} title={account.status}>
          {t.enums.accountStatus[account.status]}
        </Badge>
      </header>

      <div className="acct__mode">
        <span className="eyebrow">{t.accounts.discovery}</span>
        <div className="acct__mode-row">
          <span className={`acct__mode-name${d.mode === "AUTO_DISCOVERY" ? " is-auto" : ""}`}>{t.enums.mode[d.mode]}</span>
          {d.mode === "AUTO_DISCOVERY" ? (
            <Badge tone="accent">{t.common.on}</Badge>
          ) : override ? (
            <span className="faint acct__override truncate" title={override.topic ?? override.instruction ?? ""}>
              {override.topic ?? t.accounts.oneTimeRequest} · {t.enums.scope[override.scope]}
            </span>
          ) : null}
        </div>
      </div>

      <dl className="acct__facts">
        <div>
          <dt>{t.accounts.today}</dt>
          <dd>
            <span className="mono">
              {account.produced_today} / {account.daily_target}
            </span>{" "}
            <span className="faint">{t.accounts.shorts}</span>
            <span className="acct__bar" aria-hidden>
              <span style={{ width: `${Math.min(100, progress * 100)}%` }} />
            </span>
          </dd>
        </div>
        <div>
          <dt>{t.accounts.platforms}</dt>
          <dd className="row">
            {account.platforms.map((p) => (
              <PlatformMark key={p} platform={p} />
            ))}
          </dd>
        </div>
        <div>
          <dt>{t.accounts.branding}</dt>
          <dd>{brandingProfile(account)}</dd>
        </div>
        <div>
          <dt>{t.accounts.review}</dt>
          <dd>{t.enums.approvalShort[account.approval_mode]}</dd>
        </div>
      </dl>

      <footer className="acct__actions">
        <ButtonLink to={accountPath(account.slug)} size="sm">
          {t.common.open}
        </ButtonLink>
        <ButtonLink to={accountPath(account.slug, "daily")} size="sm" icon={<CalendarDays />}>
          {t.nav.items.daily}
        </ButtonLink>
        <ButtonLink to={accountPath(account.slug, "discovery")} size="sm" icon={<Compass />}>
          {t.accounts.discovery}
        </ButtonLink>
        <ButtonLink to={accountPath(account.slug, "branding")} size="sm" variant="ghost" icon={<Palette />}>
          {t.accounts.branding}
        </ButtonLink>
        <span className="grow" />
        <Button
          size="sm"
          variant={paused ? "primary" : "ghost"}
          icon={paused ? <Play /> : <Pause />}
          onClick={toggle}
          disabled={setStatus.isPending}
          title={paused ? t.accounts.resumeTip : t.accounts.pauseTip}
        >
          {paused ? t.accounts.resume : t.accounts.pause}
        </Button>
      </footer>
    </article>
  );
}
