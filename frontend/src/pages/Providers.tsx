import { useCallback, useRef } from "react";
import { useIsFetching, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Cloud, Cpu, KeyRound, Laptop, RotateCcw, Route, ShieldCheck, Undo2, Wallet, Search } from "lucide-react";
import { MuseConnection } from "../workflow/MuseStudio";
import { TaskSetup } from "../components/TaskSetup";
import { ModelCatalog } from "../components/ModelCatalog";
import { ApiError, errorMessage } from "../api/client";
import { keys, useProviders, useSetPaidAI, useSetRoleModel, useSetRouting } from "../api/hooks";
import type { ProvidersResponse, RoutingMode } from "../api/types";
import { ConfirmButton } from "../components/ConfirmButton";
import { PageHeader } from "../components/PageHeader";
import { Popover } from "../components/Popover";
import { Badge, Button, Callout, Card, Chip, Segmented, SkeletonRows } from "../components/primitives";
import { Fill, QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import { useCurrentAccount } from "../layout/AccountContext";
import { money, type Tone } from "../lib/format";

const CREDENTIAL_TONE: Record<ProvidersResponse["gateway"]["credential"], Tone> = {
  KEYRING: "ok",
  ENVIRONMENT: "ok",
  NONE: "neutral",
  UNAVAILABLE: "warn",
};

function Gateway({ p }: { p: ProvidersResponse }) {
  const { t } = useI18n();
  const x = t.providers;
  const g = p.gateway;
  const code = (s: string) => <code className="code" translate="no">{s}</code>;
  return (
    <Card title={x.cloud} icon={<Cloud />}>
      <div className="gateway">
        <div className="gateway__main">
          <div className="row wrap">
            <span className="gateway__name" translate="no">{g.name}</span>
            <Badge tone="accent" dot={false}>{x.primaryGateway}</Badge>
            <Badge tone="neutral" title={g.state}>{t.enums.connState[g.state]}</Badge>
          </div>
          <dl className="kv" style={{ marginTop: 12 }}>
            <dt>{x.baseUrl}</dt>
            <dd className="mono" translate="no">{g.base_url}</dd>
            <dt>{x.credential}</dt>
            <dd>
              <span className="row wrap gateway__cred">
                <Badge tone={CREDENTIAL_TONE[g.credential]} title={g.credential}>{t.enums.credential[g.credential]}</Badge>
                <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.credentialDetail[g.credential]}</span>
              </span>
            </dd>
          </dl>
        </div>
        <div className="btn-row gateway__actions">
          <Popover label={x.configureTitle} align="start" triggerClassName="btn" trigger={<><KeyRound /> {x.configure}</>}>
            {(close) => (
              <div className="stop-panel">
                <div className="stop-panel__title">{x.configureTitle}</div>
                <p className="faint">{x.configureText}</p>
                <pre className="code-block" translate="no">.\factory.cmd ai set-key</pre>
                <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>
                  <Fill text={x.configureBaseUrl} values={{ var: code("ANYMODEL_BASE_URL") }} />
                </p>
                <div className="btn-row" style={{ justifyContent: "flex-end" }}>
                  <Button size="sm" onClick={close}>{t.common.dismiss}</Button>
                </div>
              </div>
            )}
          </Popover>
          <ModelCatalog provider="anymodel" />
        </div>
      </div>
    </Card>
  );
}

const ref = (provider: string, model: string) => JSON.stringify([provider, model]);

function Routing({ p }: { p: ProvidersResponse }) {
  const { t, f } = useI18n();
  const x = t.providers;
  const toast = useToast();
  const setMode = useSetRouting();
  const setRole = useSetRoleModel();
  const mode = p.routing_mode.mode;
  const localMode = p.routing_mode.local_modes.includes(mode);
  // A model is (provider instance, opaque ID); the pair is the option value.
  const byKey = new Map(p.roles.models.map((m) => [ref(m.provider, m.id), m]));
  const code = (s: string) => <code className="code" translate="no">{s}</code>;

  return (
    <Card title={x.routing} icon={<Route />} flush>
      <div className="form-section">
        <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>
          <Fill text={x.routingText} values={{ file: code("configs\\ai_routing.toml") }} />
        </p>
        <div className="stack-sm">
          <span className="field__label">{x.mode}</span>
          <Segmented
            name="routing"
            label={x.mode}
            value={mode}
            options={p.routing_mode.modes.map((m) => ({ value: m, label: t.enums.routingMode[m] }))}
            onChange={(next: RoutingMode) =>
              setMode.mutate(next, {
                onSuccess: () => toast("ok", x.modeSaved, t.enums.routingText[next]),
                onError: (e) => toast("error", x.modeNotSaved, errorMessage(e)),
              })
            }
          />
          <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{t.enums.routingText[mode]}</span>
          {localMode && !p.routing_mode.local_configured && <Callout tone="warn">{x.noLocalWarning}</Callout>}
        </div>
      </div>
      <div className="role-list">
        {p.roles.roles.map((r) => {
          const usable = new Set(p.roles.providers.filter((pr) => pr.available).map((pr) => pr.id));
          const options = p.roles.models.filter((m) => (usable.has(m.provider) && m.capabilities.includes(r.required_capability)) || (m.provider === r.provider && m.id === r.model));
          const known = byKey.get(ref(r.provider, r.model));
          const groups = p.roles.providers.filter((pr) => options.some((m) => m.provider === pr.id));
          const label = (provider: string, model: string) => byKey.get(ref(provider, model))?.label ?? model;
          return (
            <div key={r.role} className="role-row">
              <div className="role-row__role">
                <div className="row wrap">
                  <span className="role-row__name">{t.enums.role[r.role]}</span>
                  {r.required_capability !== "text" && <Chip>{f(x.needs, { cap: t.enums.capability[r.required_capability] })}</Chip>}
                  {r.overridden && <Badge tone="warn" dot={false}>{x.changed}</Badge>}
                </div>
                <div className="faint role-row__text">{t.enums.roleText[r.role]}</div>
              </div>
              <div className="role-row__model">
                <select
                  className="select"
                  id={`role-${r.role}`}
                  aria-label={f(x.modelFor, { role: t.enums.role[r.role] })}
                  value={ref(r.provider, r.model)}
                  translate="no"
                  disabled={setRole.isPending}
                  onChange={(e) => {
                    const [provider, model] = JSON.parse(e.target.value) as [string, string];
                    setRole.mutate(
                      { role: r.role, model, provider },
                      {
                        onSuccess: () => toast("ok", f(x.roleSaved, { role: t.enums.role[r.role], model: label(provider, model) })),
                        onError: (err) => toast("error", x.roleNotSaved, errorMessage(err)),
                      },
                    );
                  }}
                >
                  {!known && <option value={ref(r.provider, r.model)}>{r.model}</option>}
                  {groups.map((g) => (
                    <optgroup key={g.id} label={g.available ? g.label : `${g.label} (${x.notAvailable})`}>
                      {options
                        .filter((m) => m.provider === g.id)
                        .map((m) => (
                          <option key={m.id} value={ref(m.provider, m.id)}>
                            {m.label}
                          </option>
                        ))}
                    </optgroup>
                  ))}
                </select>
                <span className="mono faint role-row__id" title={`${r.provider}: ${r.model}`} translate="no">
                  {r.provider}: {r.model}
                </span>
              </div>
              <div className="role-row__reset">
                {r.overridden && (
                  <Button size="sm" variant="ghost" icon={<Undo2 />} onClick={() => setRole.mutate({ role: r.role, model: null })}>
                    {x.reset}
                  </Button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

/** FA-BUDGET: off with caps 0 by default; a person turns it on, and the switch is audited. */
function PaidAI({ p }: { p: ProvidersResponse }) {
  const { t, f } = useI18n();
  const x = t.providers.paid;
  const toast = useToast();
  const set = useSetPaidAI();
  const { policy, usage, beta_caps } = p.paid_ai;
  const caps = { daily: money([beta_caps.daily]), monthly: money([beta_caps.monthly]) };
  const change = (enabled: boolean) =>
    set.mutate(
      enabled
        ? { enabled, daily_cap_micros: beta_caps.daily.amount_micros, monthly_cap_micros: beta_caps.monthly.amount_micros }
        : { enabled, daily_cap_micros: policy.daily_cap.amount_micros, monthly_cap_micros: policy.monthly_cap.amount_micros },
      {
        onSuccess: () => toast("ok", enabled ? x.turnedOn : x.turnedOff),
        onError: (err) => toast("error", x.notChanged, errorMessage(err)),
      },
    );
  return (
    <Card title={x.title} icon={<Wallet />} meta={<Badge tone={policy.enabled ? "warn" : "neutral"}>{policy.enabled ? x.on : x.off}</Badge>}>
      <div className="paid-ai">
        <div className="stack-sm grow">
          <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>
            {policy.enabled ? x.onText : x.offText}
          </p>
          <dl className="kv">
            <dt>{x.caps}</dt>
            <dd className="mono">{f(x.capsValue, { daily: money([policy.daily_cap]), monthly: money([policy.monthly_cap]) })}</dd>
            <dt>{x.spent}</dt>
            <dd className="mono">{f(x.spentValue, { today: money([usage.today]), month: money([usage.this_month]) })}</dd>
          </dl>
          <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>
            {f(x.window, { tz: policy.time_zone })} <Fill text={x.otherCaps} values={{ cmd: <code className="code code--wrap" translate="no">.\factory.cmd ai paid on --daily-usd 1 --monthly-usd 10</code> }} />
          </span>
        </div>
        <div className="btn-row">
          {policy.enabled ? (
            <ConfirmButton prompt={x.turnOffPrompt} confirmLabel={x.turnOff} variant="default" size="md" disabled={set.isPending} onConfirm={() => change(false)}>
              {x.turnOff}
            </ConfirmButton>
          ) : (
            <ConfirmButton prompt={f(x.turnOnPrompt, caps)} confirmLabel={x.turnOn} variant="default" size="md" disabled={set.isPending} onConfirm={() => change(true)}>
              {x.turnOn}
            </ConfirmButton>
          )}
        </div>
      </div>
    </Card>
  );
}

/** The discovery data source: key state and today's quota, whole factory. */
function YouTubeCard({ p }: { p: ProvidersResponse }) {
  const { t, f, lang } = useI18n();
  const x = t.providers.youtube;
  const yt = p.youtube;
  const s = yt.quota.buckets.SEARCH;
  const u = yt.quota.buckets.DEFAULT;
  return (
    <Card title={x.title} icon={<Search />} meta={<Badge tone={yt.ready ? (yt.credential === "FIXTURE" ? "demo" : "ok") : "warn"} title={yt.credential}>{t.discovery.status.credential[yt.credential]}</Badge>}>
      <div className="stack-sm">
        <p className="muted" style={{ fontSize: "var(--fs-sm)" }}>{x.text}</p>
        <dl className="kv">
          <dt>{x.searches}</dt>
          <dd className="mono">{f(x.ofValue, { used: s.used, allowance: s.factory_allowance })}</dd>
          <dt>{x.units}</dt>
          <dd className="mono">{f(x.ofValue, { used: u.used, allowance: u.factory_allowance })}</dd>
        </dl>
        <span className="faint" style={{ fontSize: "var(--fs-xs)" }}>{f(x.quotaDay, { day: yt.quota.quota_day, tz: yt.quota.time_zone, checked: yt.quota.facts_version })}</span>
        {!yt.ready && <div>
          <p className="faint">{lang === "ru" ? "Только при запуске из исходников" : "Only when running from source"}</p>
          <pre className="code-block" translate="no">.\factory.cmd youtube set-key</pre>
        </div>}
      </div>
    </Card>
  );
}

function Consensus() {
  const { t } = useI18n();
  const x = t.providers;
  const stages: [string, number][] = [
    [x.funnelIn, 100],
    [t.enums.role.BULK_FILTER, 30],
    [t.enums.role.SECOND_FILTER, 15],
    [t.enums.role.PRIMARY_ANALYSIS, 5],
    [t.enums.role.FINAL_REVIEW, 3],
  ];
  return (
    <Card title={x.consensus} icon={<Cpu />} meta={x.consensusMeta}>
      <div className="stack">
        <div className="funnel" aria-label={x.consensus}>
          {stages.map(([label, n], i) => (
            <div key={label} className="funnel__stage">
              <div className="row" style={{ gap: 6 }}>
                {i > 0 && <ArrowRight size={14} className="faint" />}
                <span className="funnel__num">{n}</span>
              </div>
              <div className="faint" style={{ fontSize: "var(--fs-xs)" }}>{label}</div>
            </div>
          ))}
        </div>
        <p className="faint" style={{ fontSize: "var(--fs-xs)" }}>{x.funnelNote}</p>
        <Callout icon={<ShieldCheck />}>{x.safetyNote}</Callout>
      </div>
    </Card>
  );
}

// AccountProvider owns polling. Never offer a previously active account after a failed refresh.
function VideoConnections() {
  const { t, lang } = useI18n();
  const { accountsStatus } = useCurrentAccount();
  const client = useQueryClient();
  const filter = { queryKey: keys.accounts, exact: true };
  const fetching = useIsFetching(filter) > 0;
  const ready = accountsStatus === "success";
  const ru = lang === "ru";
  const label = ru ? "Видеоподключения" : "Video connections";
  const retry = useRef<HTMLButtonElement>(null);
  const restore = useRef(false);
  const region = useCallback((node: HTMLDivElement | null) => {
    if (!node) return;
    if (restore.current && document.activeElement === document.body) {
      // Land on the group, never on a different account's link.
      (retry.current ?? node).focus();
    }
    return () => { restore.current = node.contains(document.activeElement); };
  }, []);
  if (ready) return <div key="ready" role="group" aria-label={label} tabIndex={-1} ref={region}>
    <MuseConnection />
  </div>;

  const state = client.getQueryState(keys.accounts);
  const paused = state?.fetchStatus === "paused";
  const denied = state?.error instanceof ApiError && [401, 403].includes(state.error.status);
  const busy = fetching || paused || accountsStatus === "pending";
  return <div key="unavailable" ref={region}>
    <Card title={label}>
      <div className="stack-sm">
        <div role={busy ? "status" : "alert"}>
          {paused ? (ru ? "Ждём подключения к сети." : "Waiting for a network connection.")
            : busy ? (ru ? "Загружаем аккаунты…" : "Loading accounts…")
            : denied ? (ru ? "Список аккаунтов недоступен. Проверьте права доступа." : "Account list unavailable. Check your access.")
            : (ru ? "Не удалось загрузить список аккаунтов." : "Could not load the account list.")}
        </div>
        <div className="row wrap">
          <Button size="sm" ref={retry} icon={<RotateCcw />} aria-disabled={busy}
            onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
            onClick={() => { if (!busy) void client.refetchQueries(filter, { cancelRefetch: false }); }}>
            {t.common.tryAgain}
          </Button>
          <span className="muted">{ru ? "Подбор инструментов доступен ниже." : "You can still choose tools below."}</span>
        </div>
      </div>
    </Card>
  </div>;
}

export function Providers() {
  const { t, lang } = useI18n();
  const { accountsStatus } = useCurrentAccount();
  const copy = (ru: string, en: string) => lang === "ru" ? ru : en;
  const x = t.providers;
  const providers = useProviders();
  const restore = useRef(false);
  const retryTarget = useCallback((node: HTMLElement | null) => {
    if (!node) return;
    if (restore.current && document.activeElement === document.body) node.focus();
    restore.current = false;
    return () => { restore.current = node.contains(document.activeElement); };
  }, []);
  if (providers.isError || (providers.isPending && providers.isPaused)) {
    const status = providers.error instanceof ApiError ? providers.error.status : 0;
    const busy = providers.isFetching || providers.isPaused;
    // The local MOCK links need a verified account, not the tool catalogue.
    // Only keep them on a temporary gateway error. Denials must hide all links.
    const showVideo = accountsStatus === "success" && [502, 503, 504].includes(status);
    return <>
      <PageHeader title={x.title} description={x.description} />
      <div className="stack providers-page">
        <Card>
          <div className="stack-sm">
            <div role={busy ? "status" : "alert"}>
              {providers.isPaused ? copy("Ждём подключения к сети.", "Waiting for a network connection.")
                : busy ? copy("Загружаем инструменты…", "Loading tools…")
                : [401, 403].includes(status) ? copy("Инструменты недоступны. Проверьте права доступа.", "Tools unavailable. Check your access.")
                : copy("Не удалось загрузить список инструментов.", "Could not load the list of tools.")}
            </div>
            <div>
              <Button size="sm" ref={retryTarget} icon={<RotateCcw />} aria-disabled={busy}
                onKeyDown={e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); }}
                onClick={() => { if (!busy) void providers.refetch({ cancelRefetch: false }); }}>
                {t.common.tryAgain}
              </Button>
            </div>
          </div>
        </Card>
        {showVideo && <VideoConnections />}
      </div>
    </>;
  }
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <QueryView query={providers} loading={<Card><SkeletonRows rows={8} /></Card>}>
        {(p) => (
          <div className="stack providers-page">
            <VideoConnections />
            <nav ref={retryTarget} tabIndex={-1} className="studio-setup-links" aria-label={copy("Настройка подключения", "Connection setup")}>
              <a className="studio-setup-link" href="#provider-local">
                <strong>{copy("Локальные инструменты", "Local tools")}</strong>
                <Badge tone={p.routing_mode.local_configured ? "ok" : "neutral"}>
                  {p.routing_mode.local_configured ? copy("Чат настроен", "Chat routing set")
                    : copy("Проверить для Daily", "Check for Daily")}
                </Badge>
              </a>
              <a className="studio-setup-link" href="#provider-gateway">
                <strong>{p.gateway.name}</strong>
                <Badge tone={p.gateway.state === "CONNECTED" ? "ok" : "neutral"}>
                  {t.enums.connState[p.gateway.state]}
                </Badge>
              </a>
              <a className="studio-setup-link" href="#provider-youtube">
                <strong>{x.youtube.title}</strong>
                <Badge tone={p.youtube.ready ? (p.youtube.credential === "FIXTURE" ? "demo" : "ok") : "warn"}>
                  {t.discovery.status.credential[p.youtube.credential]}
                </Badge>
              </a>
            </nav>
            <div id="provider-local" tabIndex={-1}><TaskSetup p={p} /></div>
            <div id="provider-gateway" tabIndex={-1}><Gateway p={p} /></div>
            <Routing p={p} />
            <div className="grid grid-2">
              <PaidAI p={p} />
              <div id="provider-youtube" tabIndex={-1}><YouTubeCard p={p} /></div>
            </div>
            <Consensus />
            <div className="grid grid-2">
              <Card title={x.direct} icon={<Cloud />} meta={x.futureOptional} flush>
                <p className="faint" style={{ padding: "12px var(--s-4) 0", fontSize: "var(--fs-xs)" }}>{x.directText}</p>
                {p.direct.map((d) => (
                  <div key={d.id} className="provider-row">
                    <span className="grow" style={{ fontWeight: 600 }} translate="no">{d.name}</span>
                    <Badge tone="neutral" dot={false}>{x.futureOptional}</Badge>
                  </div>
                ))}
              </Card>
              <div><Card title={copy("Локальные чат-модели", "Local chat models")} icon={<Laptop />} flush>
                <p className="faint" style={{ padding: "12px var(--s-4) 0", fontSize: "var(--fs-xs)" }}>{x.localText}</p>
                {p.local.map((l) => (
                  <div key={l.id} className="provider-row">
                    <span className="grow" style={{ fontWeight: 600 }} translate="no">{l.name}</span>
                    <Badge tone="neutral">{t.enums.connState[l.state]}</Badge>
                  </div>
                ))}
                <div className="form-section">
                  <ModelCatalog provider="ollama" />
                  <p className="muted">{copy(
                    "Настройка ролей чата и проверка локальных инструментов Daily выполняются отдельно.",
                    "Chat routing and local Daily tool checks are independent.",
                  )}</p>
                </div>
              </Card></div>
            </div>
          </div>
        )}
      </QueryView>
    </>
  );
}
