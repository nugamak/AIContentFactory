import { ArrowRight, CalendarDays, Compass, Pause, Play, ShieldCheck, Wallet } from "lucide-react";
import { type ReactNode, useEffect } from "react";
import { NavLink, useParams } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useAccount, useConnections, useSetAccountStatus } from "../api/hooks";
import type { Account } from "../api/types";
import { useBrandingProfile } from "../components/AccountCard";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, ButtonLink, Callout, Card, PlatformMark, SkeletonRows } from "../components/primitives";
import { ComingSoon, EmptyState, ErrorState } from "../components/states";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import { CONTENT_LANGUAGE, usd } from "../lib/format";
import { BrandPreview } from "./Branding";

const TABS = ["overview", "discovery", "platforms", "branding", "templates", "schedule", "budget", "content", "analytics", "settings"] as const;
type Tab = (typeof TABS)[number];

function Kv({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="kv">
      {rows.map(([k, v]) => (
        <div key={k} style={{ display: "contents" }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Overview({ a }: { a: Account }) {
  const { t, f } = useI18n();
  const brandingProfile = useBrandingProfile();
  const x = t.account;
  return (
    <div className="grid grid-2">
      <Card title={x.identity}>
        <Kv
          rows={[
            [x.niche, a.niche],
            [x.contentLanguage, <span translate="no">{CONTENT_LANGUAGE[a.language] ?? a.language}</span>],
            [x.timeZone, <span className="mono">{a.timezone}</span>],
            [x.dailyTarget, <span className="mono">{f(x.shortsN, { n: a.daily_target })}</span>],
            [x.review, t.enums.approval[a.approval_mode]],
          ]}
        />
      </Card>
      <Card title={t.accounts.discovery} actions={<ButtonLink to={`/discovery?account=${a.slug}`} size="sm" variant="ghost" icon={<ArrowRight />}>{x.edit}</ButtonLink>}>
        <Kv
          rows={[
            [x.mode, <span className="row wrap">{t.enums.mode[a.discovery.mode]}{a.discovery.mode === "AUTO_DISCOVERY" && <Badge tone="accent">{t.common.on}</Badge>}</span>],
            [x.topic, a.discovery.optional_topic ?? <span className="faint">{x.topicNone}</span>],
            [x.sources, a.discovery.source_types.map((s) => t.enums.source[s]).join(", ")],
            [x.freshness, f(x.lastNDays, { n: a.discovery.freshness_days })],
            [x.candidates, <span className="mono">{a.discovery.candidate_limit}</span>],
          ]}
        />
      </Card>
      <Card title={x.configuration} meta={`v${a.config_version}`}>
        <Kv
          rows={[
            ...a.sources.map((s): [string, ReactNode] => [s.level, <span className="mono">v{s.version} · {s.entity_id.slice(-8)}</span>]),
            [x.hash, <span className="mono faint">{a.config_hash.slice(0, 16)}…</span>],
          ]}
        />
      </Card>
      <Card title={t.accounts.branding} actions={<ButtonLink to={`/branding?account=${a.slug}`} size="sm" variant="ghost" icon={<ArrowRight />}>{t.common.open}</ButtonLink>}>
        <Kv
          rows={[
            [x.profile, brandingProfile(a)],
            [x.font, a.branding.font],
            [x.subtitles, a.subtitles.enabled ? `${a.subtitles.style}${a.subtitles.karaoke ? ` · ${x.karaoke}` : ""}` : t.common.off],
          ]}
        />
      </Card>
    </div>
  );
}

function Platforms({ a }: { a: Account }) {
  const { t, f } = useI18n();
  const connections = useConnections();
  return (
    <Card flush title={t.account.publishingPlatforms}>
      {a.platforms.map((p) => {
        const c = connections.data?.find((x) => x.id === p);
        return (
          <div key={p} className="list-row">
            <PlatformMark platform={p} withLabel />
            <span className="grow" />
            <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              {c?.phase ? f(t.account.oauthIn, { n: c.phase }) : ""}
            </span>
            <Badge tone="neutral">{t.enums.connState[c?.state ?? "NOT_CONNECTED"]}</Badge>
          </div>
        );
      })}
    </Card>
  );
}

function Schedule({ a }: { a: Account }) {
  const { t } = useI18n();
  const x = t.account;
  return (
    <Card title={x.schedule} icon={<CalendarDays />} meta={a.timezone}>
      <div className="stack">
        <div className="chip-list">
          {a.publishing.slots.map((slot) => (
            <span key={slot} className="chip mono">
              {slot.slice(0, 5)}
            </span>
          ))}
        </div>
        <Kv
          rows={[
            [x.missedSlots, t.enums.catchUp[a.publishing.catch_up_policy as keyof typeof t.enums.catchUp] ?? a.publishing.catch_up_policy],
            [x.catchUpPerDay, <span className="mono">{a.publishing.max_catch_up_per_day}</span>],
          ]}
        />
        <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.scheduleNote}</p>
      </div>
    </Card>
  );
}

function Budget({ a }: { a: Account }) {
  const { t } = useI18n();
  const x = t.account;
  const off = a.budgets.daily_usd === 0 && a.budgets.monthly_usd === 0 && a.budgets.per_job_usd === 0;
  return (
    <Card title={x.budget} icon={<Wallet />}>
      <div className="stack">
        <Kv
          rows={[
            [x.perJob, <span className="mono">{usd(a.budgets.per_job_usd)}</span>],
            [x.perDay, <span className="mono">{usd(a.budgets.daily_usd)}</span>],
            [x.perMonth, <span className="mono">{usd(a.budgets.monthly_usd)}</span>],
          ]}
        />
        {off && <Callout icon={<ShieldCheck />}>{x.budgetOff}</Callout>}
      </div>
    </Card>
  );
}

function SettingsTab({ a }: { a: Account }) {
  const { t } = useI18n();
  return (
    <div className="grid grid-2">
      <Card title={t.account.aiRoles}>
        <Kv rows={Object.entries(a.ai).map(([role, target]): [string, ReactNode] => [role, <span className="mono">{target}</span>])} />
      </Card>
      <Card title={t.account.rights} icon={<ShieldCheck />}>
        <Callout icon={<ShieldCheck />}>{t.account.rightsText}</Callout>
      </Card>
    </div>
  );
}

export function AccountDetail() {
  const { t, f } = useI18n();
  const brandingProfile = useBrandingProfile();
  const { slug = "", tab = "overview" } = useParams();
  const query = useAccount(slug);
  const setStatus = useSetAccountStatus();
  const toast = useToast();
  const { setSlug } = useCurrentAccount();
  const found = query.isSuccess;

  useEffect(() => {
    if (found) setSlug(slug); // the page you are on is the account you work in
  }, [found, slug, setSlug]);

  if (query.isPending) return <Card><SkeletonRows rows={8} /></Card>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const a = query.data;
  const x = t.account;
  const paused = a.status === "PAUSED";
  const current: Tab = (TABS as readonly string[]).includes(tab) ? (tab as Tab) : "overview";
  const override = a.overrides[0];

  return (
    <>
      <PageHeader
        eyebrow={x.eyebrow}
        title={
          <span className="row" style={{ gap: 12 }}>
            {a.name}
            <Badge tone={paused ? "warn" : "ok"}>{t.enums.accountStatus[a.status]}</Badge>
          </span>
        }
        description={`${a.niche} · ${t.enums.mode[a.discovery.mode]}${override ? ` · ${override.topic ?? t.accounts.oneTimeRequest} (${t.enums.scope[override.scope]})` : ""}`}
        actions={
          <>
            <ButtonLink to={`/discovery?account=${a.slug}`} icon={<Compass />}>
              {t.accounts.discovery}
            </ButtonLink>
            <Button
              variant={paused ? "primary" : "default"}
              icon={paused ? <Play /> : <Pause />}
              disabled={setStatus.isPending}
              onClick={() =>
                setStatus.mutate({ slug: a.slug, status: paused ? "ACTIVE" : "PAUSED" }, { onError: (e) => toast("error", x.statusNotChanged, errorMessage(e)) })
              }
            >
              {paused ? t.accounts.resume : t.accounts.pause}
            </Button>
          </>
        }
      />
      <nav className="tabs" aria-label={f(x.sections, { name: a.name })}>
        {TABS.map((key) => (
          <NavLink key={key} to={`/accounts/${a.slug}/${key}`} className={() => `tab${current === key ? " active" : ""}`} aria-current={current === key ? "page" : undefined}>
            {x.tabs[key]}
          </NavLink>
        ))}
      </nav>
      {current === "overview" && <Overview a={a} />}
      {current === "discovery" && (
        <Card title={t.accounts.discovery}>
          <div className="stack">
            <p className="muted">{f(x.discoveryText, { name: a.name, mode: t.enums.mode[a.discovery.mode] })}</p>
            <div>
              <ButtonLink to={`/discovery?account=${a.slug}`} variant="primary" icon={<Compass />}>
                {x.openDiscovery}
              </ButtonLink>
            </div>
          </div>
        </Card>
      )}
      {current === "platforms" && <Platforms a={a} />}
      {current === "branding" && (
        <Card title={t.accounts.branding}>
          <div className="row wrap" style={{ gap: 24, alignItems: "flex-start" }}>
            <BrandPreview account={a} />
            <Kv
              rows={[
                [x.profile, brandingProfile(a)],
                [x.watermark, a.branding.watermark_asset ?? x.notUploaded],
                [x.position, <span className="mono">{a.branding.watermark_position}</span>],
                [x.font, a.branding.font],
              ]}
            />
          </div>
        </Card>
      )}
      {current === "templates" && <ComingSoon title={x.templatesTitle} phase={f(t.common.phase, { n: 11 })} />}
      {current === "schedule" && <Schedule a={a} />}
      {current === "budget" && <Budget a={a} />}
      {current === "content" && <EmptyState title={f(x.noContent, { name: a.name })}>{x.noContentText}</EmptyState>}
      {current === "analytics" && <ComingSoon title={x.analyticsTitle} phase={f(t.common.phase, { n: 13 })} />}
      {current === "settings" && <SettingsTab a={a} />}
    </>
  );
}
