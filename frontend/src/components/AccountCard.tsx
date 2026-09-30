import { Compass, Palette, Pause, Play } from "lucide-react";
import { Link } from "react-router-dom";
import { useSetAccountStatus } from "../api/hooks";
import type { Account } from "../api/types";
import { errorMessage } from "../api/client";
import { MODE_LABEL, SCOPE_LABEL } from "../lib/format";
import { Badge, Button, ButtonLink, PlatformMark } from "./primitives";
import { useToast } from "./Toast";

export function brandingProfile(account: Account): string {
  return account.branding.enabled ? `${account.name} default` : "Branding off";
}

export function AccountCard({ account }: { account: Account }) {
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
        onSuccess: (a) => toast("ok", a.status === "PAUSED" ? `${a.name} paused` : `${a.name} resumed`),
        onError: (e) => toast("error", "Could not change the account status", errorMessage(e)),
      },
    );

  return (
    <article className="acct card" aria-label={`${account.name} account`}>
      <header className="acct__head">
        <div className="acct__avatar" aria-hidden>
          {account.name.slice(0, 1)}
        </div>
        <div className="grow">
          <Link to={`/accounts/${account.slug}`} className="acct__name">
            {account.name}
          </Link>
          <div className="faint acct__niche truncate">{account.niche}</div>
        </div>
        <Badge tone={paused ? "warn" : "ok"}>{paused ? "Paused" : "Ready"}</Badge>
      </header>

      <div className="acct__mode">
        <span className="eyebrow">Discovery</span>
        <div className="acct__mode-row">
          <span className={`acct__mode-name${d.mode === "AUTO_DISCOVERY" ? " is-auto" : ""}`}>{MODE_LABEL[d.mode]}</span>
          {d.mode === "AUTO_DISCOVERY" ? (
            <Badge tone="accent">On</Badge>
          ) : override ? (
            <span className="faint acct__override truncate">
              {override.topic ?? "One-time request"} · {SCOPE_LABEL[override.scope]}
            </span>
          ) : null}
        </div>
      </div>

      <dl className="acct__facts">
        <div>
          <dt>Today</dt>
          <dd>
            <span className="mono">
              {account.produced_today} / {account.daily_target}
            </span>{" "}
            <span className="faint">Shorts</span>
            <span className="acct__bar" aria-hidden>
              <span style={{ width: `${Math.min(100, progress * 100)}%` }} />
            </span>
          </dd>
        </div>
        <div>
          <dt>Platforms</dt>
          <dd className="row">
            {account.platforms.map((p) => (
              <PlatformMark key={p} platform={p} />
            ))}
          </dd>
        </div>
        <div>
          <dt>Branding</dt>
          <dd className="truncate">{brandingProfile(account)}</dd>
        </div>
        <div>
          <dt>Review</dt>
          <dd>{account.approval_mode === "REVIEW" ? "Manual review" : account.approval_mode.toLowerCase()}</dd>
        </div>
      </dl>

      <footer className="acct__actions">
        <ButtonLink to={`/accounts/${account.slug}`} size="sm">
          Open
        </ButtonLink>
        <ButtonLink to={`/discovery?account=${account.slug}`} size="sm" icon={<Compass />}>
          Discovery
        </ButtonLink>
        <ButtonLink to={`/branding?account=${account.slug}`} size="sm" variant="ghost" icon={<Palette />}>
          Branding
        </ButtonLink>
        <span className="grow" />
        <Button
          size="sm"
          variant={paused ? "primary" : "ghost"}
          icon={paused ? <Play /> : <Pause />}
          onClick={toggle}
          disabled={setStatus.isPending}
          title={paused ? "Allow this account to run again" : "Stop new work for this account"}
        >
          {paused ? "Resume" : "Pause"}
        </Button>
      </footer>
    </article>
  );
}
