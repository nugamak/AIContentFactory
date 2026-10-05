import { ArrowRight, Cloud, Cpu, KeyRound, Laptop, PlugZap, Route, ShieldCheck, Undo2 } from "lucide-react";
import { errorMessage } from "../api/client";
import { useProviders, useSetRoleModel, useSetRouting } from "../api/hooks";
import type { ProvidersResponse, RoutingMode } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { Popover } from "../components/Popover";
import { Badge, Button, Callout, Card, Chip, Segmented, SkeletonRows, Tooltip } from "../components/primitives";
import { Fill, QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { useI18n } from "../i18n";
import type { Tone } from "../lib/format";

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
          <Popover label={x.configureTitle} align="end" triggerClassName="btn" trigger={<><KeyRound /> {x.configure}</>}>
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
          <Tooltip content={x.testTip} align="end">
            <Button icon={<PlugZap />} disabled>
              {x.testConnection}
            </Button>
          </Tooltip>
        </div>
      </div>
    </Card>
  );
}

function Routing({ p }: { p: ProvidersResponse }) {
  const { t, f } = useI18n();
  const x = t.providers;
  const toast = useToast();
  const setMode = useSetRouting();
  const setRole = useSetRoleModel();
  const mode = p.routing_mode.mode;
  const localMode = p.routing_mode.local_modes.includes(mode);
  const byId = new Map(p.roles.models.map((m) => [m.id, m]));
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
          const options = p.roles.models.filter((m) => m.capabilities.includes(r.required_capability) || m.id === r.model);
          const known = byId.get(r.model);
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
                  aria-label={f(x.modelFor, { role: t.enums.role[r.role] })}
                  value={r.model}
                  translate="no"
                  disabled={setRole.isPending}
                  onChange={(e) =>
                    setRole.mutate(
                      { role: r.role, model: e.target.value },
                      {
                        onSuccess: () => toast("ok", f(x.roleSaved, { role: t.enums.role[r.role], model: byId.get(e.target.value)?.label ?? e.target.value })),
                        onError: (err) => toast("error", x.roleNotSaved, errorMessage(err)),
                      },
                    )
                  }
                >
                  {!known && <option value={r.model}>{r.model}</option>}
                  {options.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
                <span className="mono faint role-row__id" title={r.model} translate="no">{r.model}</span>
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

export function Providers() {
  const { t } = useI18n();
  const x = t.providers;
  const providers = useProviders();
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <QueryView query={providers} loading={<Card><SkeletonRows rows={8} /></Card>}>
        {(p) => (
          <div className="stack">
            <Gateway p={p} />
            <Routing p={p} />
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
              <Card title={x.local} icon={<Laptop />} flush>
                <p className="faint" style={{ padding: "12px var(--s-4) 0", fontSize: "var(--fs-xs)" }}>{x.localText}</p>
                {p.local.map((l) => (
                  <div key={l.id} className="provider-row">
                    <span className="grow" style={{ fontWeight: 600 }} translate="no">{l.name}</span>
                    <Badge tone="neutral">{t.enums.connState[l.state]}</Badge>
                  </div>
                ))}
              </Card>
            </div>
            {!p.paid_calls_enabled && <Callout icon={<ShieldCheck />}>{x.paidOff}</Callout>}
          </div>
        )}
      </QueryView>
    </>
  );
}
