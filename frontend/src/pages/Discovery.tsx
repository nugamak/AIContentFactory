import { Bot, Database, KeyRound, Search } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useDiscovery } from "../api/hooks";
import type { DiscoveryOverview } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { Badge, Callout, Card, SkeletonRows, Tooltip } from "../components/primitives";
import { EmptyState, ErrorState } from "../components/states";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import type { Tone } from "../lib/format";
import { AccountDefaults } from "./discovery/AccountDefaults";
import { Cmd } from "./discovery/common";
import { Profiles } from "./discovery/Profiles";
import { Results } from "./discovery/Results";

const VIEWS = ["results", "profiles", "settings"] as const;
type View = (typeof VIEWS)[number];

const CREDENTIAL_TONE: Record<DiscoveryOverview["youtube"]["credential"], Tone> = {
  FIXTURE: "demo",
  KEYRING: "ok",
  ENVIRONMENT: "ok",
  NONE: "warn",
  UNAVAILABLE: "warn",
};

/** YouTube key, today's quota and AI ranking state, then the two states that block a run. */
function StatusStrip({ overview }: { overview: DiscoveryOverview }) {
  const { t, f } = useI18n();
  const x = t.discovery;
  const st = x.status;
  const yt = overview.youtube;
  const search = yt.quota.buckets.SEARCH;
  const units = yt.quota.buckets.DEFAULT;
  const ai = overview.ai;
  const usedPct = Math.min(100, Math.round((search.used / Math.max(1, search.factory_allowance)) * 100));
  const quotaOut = search.provider_exhausted || search.left <= 0;
  const unitsOut = !quotaOut && (units.provider_exhausted || units.left <= 0); // videos.list and channel reads
  const role = t.enums.role[ai.role];

  return (
    <>
      <section className="disc-status" aria-label={st.label}>
        <div className="disc-stat">
          <span className="eyebrow row" style={{ gap: 6 }}>
            <KeyRound size={12} aria-hidden /> {st.youtube}
          </span>
          {yt.credential === "FIXTURE" ? (
            <Tooltip content={st.fixtureTip}>
              <Badge tone="demo">{st.credential.FIXTURE}</Badge>
            </Tooltip>
          ) : (
            <Badge tone={CREDENTIAL_TONE[yt.credential]} title={yt.credential}>
              {st.credential[yt.credential]}
            </Badge>
          )}
        </div>
        <div className="disc-stat">
          <span className="eyebrow row" style={{ gap: 6 }}>
            <Search size={12} aria-hidden /> {st.searches}
          </span>
          <Tooltip content={f(st.searchesTip, { day: yt.quota.quota_day, tz: yt.quota.time_zone, allowance: search.factory_allowance, google: search.google_default })}>
            <span className="disc-stat__value mono">{f(st.searchesValue, { used: search.used, allowance: search.factory_allowance })}</span>
          </Tooltip>
          <span className="meter" aria-hidden>
            <span className={`meter__fill${quotaOut ? " tone-danger" : usedPct >= 80 ? " tone-warn" : ""}`} style={{ width: `${usedPct}%` }} />
          </span>
          <span className={`disc-stat__sub ${unitsOut ? "disc-stat__sub--out" : "faint"}`}>{f(st.units, { used: units.used, allowance: units.factory_allowance })}</span>
        </div>
        <div className="disc-stat">
          <span className="eyebrow row" style={{ gap: 6 }}>
            <Bot size={12} aria-hidden /> {st.ai}
          </span>
          <Badge tone={ai.state === "READY" ? "ok" : "neutral"} title={ai.state}>
            {st.aiState[ai.state]}
          </Badge>
          <span className="faint disc-stat__sub" translate={ai.state === "READY" ? "no" : undefined}>
            {f(st.aiText[ai.state], { role, model: ai.model ?? "—" })}
          </span>
        </div>
      </section>
      {!yt.ready && (
        <Callout tone="warn" icon={<KeyRound />}>
          <strong>{x.noKey}.</strong> {x.noKeyText} <Cmd>.\factory.cmd youtube set-key</Cmd>
        </Callout>
      )}
      {yt.ready && quotaOut && (
        <Callout tone="warn" icon={<Database />}>
          <strong>{x.quotaOut}.</strong> {search.provider_exhausted ? x.code.PROVIDER_QUOTA_EXHAUSTED : x.quotaOutText}
        </Callout>
      )}
      {yt.ready && unitsOut && (
        <Callout tone="warn" icon={<Database />}>
          <strong>{x.unitsOut}.</strong> {units.provider_exhausted ? x.code.PROVIDER_QUOTA_EXHAUSTED : x.unitsOutText}
        </Callout>
      )}
    </>
  );
}

export function Discovery() {
  const { t, f } = useI18n();
  const x = t.discovery;
  const { accounts, account } = useCurrentAccount(); // the URL names the account (spec §7)
  const [params, setParams] = useSearchParams();
  const requested = params.get("view");
  const view: View = VIEWS.includes(requested as View) ? (requested as View) : "results";
  const runId = params.get("run");
  const [creating, setCreating] = useState(false);
  const overview = useDiscovery(account?.slug ?? "");

  const go = (next: View, run?: string) => {
    const p = new URLSearchParams();
    if (next !== "results") p.set("view", next);
    if (run) p.set("run", run);
    setParams(p);
  };

  if (!account) {
    return (
      <>
        <PageHeader title={x.title} description={x.description} />
        {accounts.length === 0 ? <Card><SkeletonRows rows={6} /></Card> : <EmptyState title={x.pickAccount} />}
      </>
    );
  }

  return (
    <>
      <PageHeader eyebrow={f(x.eyebrow, { name: account.name })} title={x.title} description={x.description} />
      <div className="tabs" role="tablist" aria-label={x.sections} onKeyDown={(event) => {
        const index = VIEWS.indexOf(view);
        const positions: Record<string, number> = { ArrowLeft: (index + VIEWS.length - 1) % VIEWS.length,
          ArrowRight: (index + 1) % VIEWS.length, Home: 0, End: VIEWS.length - 1 };
        const nextIndex = positions[event.key];
        const next = nextIndex === undefined ? undefined : VIEWS[nextIndex];
        if (!next) return;
        event.preventDefault();
        go(next);
        document.getElementById(`disc-tab-${next}`)?.focus();
      }}>
        {VIEWS.map((v) => (
          <button key={v} id={`disc-tab-${v}`} type="button" role="tab" className="tab" aria-selected={view === v} aria-controls="disc-panel"
            tabIndex={view === v ? 0 : -1} onClick={() => go(v)}>
            {x.tabs[v]}
          </button>
        ))}
      </div>
      <div id="disc-panel" role="tabpanel" aria-labelledby={`disc-tab-${view}`} className="stack">
        {view === "settings" ? (
          <AccountDefaults key={account.slug} account={account} />
        ) : overview.isPending ? (
          <Card>
            <SkeletonRows rows={6} />
          </Card>
        ) : overview.isError ? (
          <ErrorState error={overview.error} onRetry={() => void overview.refetch()} />
        ) : (
          <>
            <StatusStrip overview={overview.data} />
            {view === "results" ? (
              <Results
                key={account.slug}
                overview={overview.data}
                runId={runId}
                onShowRun={(id) => go("results", id)}
                onCreateProfile={() => {
                  setCreating(true);
                  go("profiles");
                }}
              />
            ) : (
              <Profiles key={account.slug} overview={overview.data} creating={creating} setCreating={setCreating} onShowRun={(id) => go("results", id)} />
            )}
          </>
        )}
      </div>
    </>
  );
}
