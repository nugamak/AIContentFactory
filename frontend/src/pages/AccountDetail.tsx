import type { ReactNode } from "react";
import { ArrowRight, CalendarDays, Compass, Pause, Play, ShieldCheck, Wallet } from "lucide-react";
import { useEffect } from "react";
import { NavLink, useParams } from "react-router-dom";
import { useCurrentAccount } from "../layout/AccountContext";
import { errorMessage } from "../api/client";
import { useAccount, useConnections, useSetAccountStatus } from "../api/hooks";
import type { Account } from "../api/types";
import { brandingProfile } from "../components/AccountCard";
import { BrandPreview } from "./Branding";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, ButtonLink, Callout, Card, PlatformMark, SkeletonRows } from "../components/primitives";
import { ComingSoon, EmptyState, ErrorState } from "../components/states";
import { useToast } from "../components/Toast";
import { LANGUAGE_LABEL, MODE_LABEL, SCOPE_LABEL, SOURCE_LABEL, stateLabel, usd } from "../lib/format";

const TABS = [
  ["overview", "Overview"],
  ["discovery", "Discovery"],
  ["platforms", "Platforms"],
  ["branding", "Branding"],
  ["templates", "Templates"],
  ["schedule", "Schedule"],
  ["budget", "Budget"],
  ["content", "Content"],
  ["analytics", "Analytics"],
  ["settings", "Settings"],
] as const;

type Tab = (typeof TABS)[number][0];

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
  return (
    <div className="grid grid-2">
      <Card title="Identity">
        <Kv
          rows={[
            ["Niche", a.niche],
            ["Language", LANGUAGE_LABEL[a.language] ?? a.language],
            ["Time zone", <span className="mono">{a.timezone}</span>],
            ["Daily target", <span className="mono">{a.daily_target} Shorts</span>],
            ["Review", a.approval_mode === "REVIEW" ? "Every clip is approved by you before publishing" : a.approval_mode],
          ]}
        />
      </Card>
      <Card title="Discovery" actions={<ButtonLink to={`/discovery?account=${a.slug}`} size="sm" variant="ghost" icon={<ArrowRight />}>Edit</ButtonLink>}>
        <Kv
          rows={[
            ["Mode", <span className="row">{MODE_LABEL[a.discovery.mode]}{a.discovery.mode === "AUTO_DISCOVERY" && <Badge tone="accent">On</Badge>}</span>],
            ["Topic", a.discovery.optional_topic ?? <span className="faint">None — not required</span>],
            ["Sources", a.discovery.source_types.map((s) => SOURCE_LABEL[s]).join(", ")],
            ["Freshness", `Last ${a.discovery.freshness_days} days`],
            ["Candidates", <span className="mono">{a.discovery.candidate_limit}</span>],
          ]}
        />
      </Card>
      <Card title="Configuration" meta={`v${a.config_version}`}>
        <Kv
          rows={[
            ...a.sources.map((s): [string, ReactNode] => [s.level.toLowerCase(), <span className="mono">v{s.version} · {s.entity_id.slice(-8)}</span>]),
            ["Hash", <span className="mono faint">{a.config_hash.slice(0, 16)}…</span>],
          ]}
        />
      </Card>
      <Card title="Branding" actions={<ButtonLink to={`/branding?account=${a.slug}`} size="sm" variant="ghost" icon={<ArrowRight />}>Open</ButtonLink>}>
        <Kv
          rows={[
            ["Profile", brandingProfile(a)],
            ["Font", a.branding.font],
            ["Subtitles", a.subtitles.enabled ? `${a.subtitles.style}${a.subtitles.karaoke ? " · karaoke" : ""}` : "Off"],
          ]}
        />
      </Card>
    </div>
  );
}

function Platforms({ a }: { a: Account }) {
  const connections = useConnections();
  return (
    <Card flush title="Publishing platforms">
      {a.platforms.map((p) => {
        const c = connections.data?.find((x) => x.id === p);
        return (
          <div key={p} className="list-row">
            <PlatformMark platform={p} withLabel />
            <span className="grow" />
            <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>
              {c?.phase ? `OAuth in Phase ${c.phase}` : ""}
            </span>
            <Badge tone="neutral">{c ? stateLabel(c.state) : "Not connected"}</Badge>
          </div>
        );
      })}
    </Card>
  );
}

function Schedule({ a }: { a: Account }) {
  return (
    <Card title="Publishing schedule" icon={<CalendarDays />} meta={a.timezone}>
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
            ["Missed slots", a.publishing.catch_up_policy === "QUEUE_ONE" ? "Queue one, never a backlog at once" : stateLabel(a.publishing.catch_up_policy)],
            ["Catch-up per day", <span className="mono">{a.publishing.max_catch_up_per_day}</span>],
          ]}
        />
        <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>Times are in the account time zone. The scheduler starts working in Phase 5.</p>
      </div>
    </Card>
  );
}

function Budget({ a }: { a: Account }) {
  const off = a.budgets.daily_usd === 0 && a.budgets.monthly_usd === 0 && a.budgets.per_job_usd === 0;
  return (
    <Card title="Budget" icon={<Wallet />}>
      <div className="stack">
        <Kv
          rows={[
            ["Per job", <span className="mono">{usd(a.budgets.per_job_usd)}</span>],
            ["Per day", <span className="mono">{usd(a.budgets.daily_usd)}</span>],
            ["Per month", <span className="mono">{usd(a.budgets.monthly_usd)}</span>],
          ]}
        />
        {off && (
          <Callout icon={<ShieldCheck />}>
            All limits are <strong>$0</strong>, so paid AI calls are disabled and every role uses the free mock provider (AN-7).
          </Callout>
        )}
      </div>
    </Card>
  );
}

function SettingsTab({ a }: { a: Account }) {
  return (
    <div className="grid grid-2">
      <Card title="AI roles">
        <Kv rows={Object.entries(a.ai).map(([role, target]): [string, ReactNode] => [role.replace("_", " "), <span className="mono">{target}</span>])} />
      </Card>
      <Card title="Rights and review" icon={<ShieldCheck />}>
        <Callout icon={<ShieldCheck />}>
          Clips with <strong>unknown rights</strong> are never published automatically. They wait for your approval in review (AN-5).
        </Callout>
      </Card>
    </div>
  );
}

export function AccountDetail() {
  const { slug = "", tab = "overview" } = useParams();
  const query = useAccount(slug);
  const setStatus = useSetAccountStatus();
  const toast = useToast();
  const { setSlug } = useCurrentAccount();
  const found = query.isSuccess;

  useEffect(() => {
    if (found) setSlug(slug);   // the page you are on is the account you work in
  }, [found, slug, setSlug]);

  if (query.isPending) return <Card><SkeletonRows rows={8} /></Card>;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const a = query.data;
  const paused = a.status === "PAUSED";
  const current = (TABS.some(([k]) => k === tab) ? tab : "overview") as Tab;

  return (
    <>
      <PageHeader
        eyebrow="Account"
        title={
          <span className="row" style={{ gap: 12 }}>
            {a.name}
            <Badge tone={paused ? "warn" : "ok"}>{paused ? "Paused" : "Ready"}</Badge>
          </span>
        }
        description={`${a.niche} · ${MODE_LABEL[a.discovery.mode]}${a.overrides[0] ? ` · ${a.overrides[0].topic ?? "one-time request"} (${SCOPE_LABEL[a.overrides[0].scope].toLowerCase()})` : ""}`}
        actions={
          <>
            <ButtonLink to={`/discovery?account=${a.slug}`} icon={<Compass />}>
              Discovery
            </ButtonLink>
            <Button
              variant={paused ? "primary" : "default"}
              icon={paused ? <Play /> : <Pause />}
              disabled={setStatus.isPending}
              onClick={() =>
                setStatus.mutate(
                  { slug: a.slug, status: paused ? "ACTIVE" : "PAUSED" },
                  { onError: (e) => toast("error", "Status not changed", errorMessage(e)) },
                )
              }
            >
              {paused ? "Resume" : "Pause"}
            </Button>
          </>
        }
      />
      <nav className="tabs" aria-label={`${a.name} sections`}>
        {TABS.map(([key, label]) => (
          <NavLink key={key} to={`/accounts/${a.slug}/${key}`} className={() => `tab${current === key ? " active" : ""}`} aria-current={current === key ? "page" : undefined}>
            {label}
          </NavLink>
        ))}
      </nav>
      {current === "overview" && <Overview a={a} />}
      {current === "discovery" && (
        <Card title="Discovery">
          <div className="stack">
            <p className="muted">
              {a.name} is on <strong style={{ color: "var(--text)" }}>{MODE_LABEL[a.discovery.mode]}</strong>. A specific topic is optional and always temporary.
            </p>
            <div>
              <ButtonLink to={`/discovery?account=${a.slug}`} variant="primary" icon={<Compass />}>
                Open discovery settings
              </ButtonLink>
            </div>
          </div>
        </Card>
      )}
      {current === "platforms" && <Platforms a={a} />}
      {current === "branding" && (
        <Card title="Branding">
          <div className="row wrap" style={{ gap: 24, alignItems: "flex-start" }}>
            <BrandPreview account={a} />
            <Kv rows={[["Profile", brandingProfile(a)], ["Watermark", a.branding.watermark_asset ?? "Not uploaded"], ["Position", a.branding.watermark_position.replace("_", " ")], ["Font", a.branding.font]]} />
          </div>
        </Card>
      )}
      {current === "templates" && <ComingSoon title="Hook, subtitle and layout templates" phase="Phase 11" />}
      {current === "schedule" && <Schedule a={a} />}
      {current === "budget" && <Budget a={a} />}
      {current === "content" && (
        <EmptyState title={`No content for ${a.name} yet`}>
          Clips appear here once the rendering pipeline produces them (Phases 8–10).
        </EmptyState>
      )}
      {current === "analytics" && <ComingSoon title="Per-account performance" phase="Phase 13" />}
      {current === "settings" && <SettingsTab a={a} />}
    </>
  );
}
